// 针织成就整页（plan C.8；分镜 r3.1 §2.3 / §2.4；gate U3 → U4 条件 8–13）。
// 导出 window.SW = {open, close, isOpen, openTitle, openAch, state}。
// 数据只读新接口：ach_list / ach_get / ach_champs / ach_champ（#18–#21）、fame_view（反查称号）、hall_of_fame 的
//   ach 摘要与 titles / hidden / party（称号页；#10 的旧兼容字段已在 M4 删除）、
//   hof_game（称号的"那一局"）。
// 规则：颜色、时长、缓动只走 token（:root 的 --*、MO.D、MO.EC）；只动 transform / opacity / stroke-dashoffset；
//   网格内无任何循环动画；动效接 WAAPI 或 MO 共享时钟（__moAdv 可冻结逐帧推进）；页面静止后 MO.activeCount() == 0。
// 虚拟网格：固定卡高 132（行距 144）、列数 = floor((宽 − 48) / 168)、只渲染可视行 ± 2 行、节点池复用（只改徽章 SVG、文字、class）。
{
const W = window;
const lang = () => (typeof LANG !== 'undefined' ? LANG : 'en');
const zh = () => lang() === 'zh';
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = n => (W.MO && MO.D && MO.D[n]) || 0;
const EC = n => (W.MO && MO.EC && MO.EC[n]) || 'ease';
const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const nm = o => (o ? (zh() ? o.zh : o.en) || o.zh || o.en || '' : '');
const ds = o => (o ? (zh() ? o.dzh : o.den) || '' : '');
const NF = {};                       // Intl 格式器只建一次（toLocaleString 每次都新建，滚动时是热点）
// 以秒计的计数项（unit 's'，灰屏 / 控制时长）：进度写成小时（< 1 小时写分钟），和说明同一个单位（gate U4 复审非阻塞）
const qty = (v, unit) => unit !== 's' ? num(v) : v >= 3600 || !v ? t('sw_dur_h', {n: (Math.floor(v / 360) / 10).toLocaleString(lang() === 'zh' ? 'zh-CN' : 'en-US')})
  : t('sw_dur_m', {n: num(Math.floor(v / 60))});
const num = n => { const l = lang() === 'zh' ? 'zh-CN' : 'en-US'; return (NF[l] || (NF[l] = new Intl.NumberFormat(l))).format(Math.round(+n || 0)); };
const date = ts => (ts ? new Date(ts * 1000).toLocaleDateString({zh: 'zh-CN', en: 'en-US', es: 'es', ja: 'ja', ko: 'ko'}[lang()] || 'en-US') : '');
const TIERS = ['silver', 'gold', 'prism'], TIER_RANK = {silver: 0, gold: 1, prism: 2};
const tierName = r => t('rar_' + (TIERS.includes(r) ? r : 'silver'));
// 等级牌（badge.js o.level，右下尺码布标）：「常客」三族（kiwi_tier_silver / gold / prism，每族三档同一档位）和图鉴进度 kiwi_codex（两档）
// 按族里的第几档画 I / II / III——同一族的几档共用一枚字形、同一个档位外形，只靠等级牌分开。其余族不画。
const LEVEL_FAM = /^kiwi_(?:tier_(?:silver|gold|prism)|codex)$/;
const levelFam = f => LEVEL_FAM.test(String(f || '').split('@')[0]);
const levelOf = o => (o && levelFam(o.family) && o.tier >= 1 && o.tier <= 3 ? o.tier : 0);
const KINDS = ['personal', 'team', 'champion', 'titles'];
const PAGE = 120, ROW = 144, CARD_H = 132, COLW = 168, GUTTER = 48, NEW_S = 86400, CACHE_MS = 60000, REVEAL_MAX = 6;
const callApi = (n, a) => (typeof api === 'function' ? api(n, a) : Promise.reject(new Error('api')));

// ---------------------------------------------------------------- 样式（第一次打开时注入）
const CSS = `
.swp{position:absolute;inset:0;z-index:6;display:none;flex-direction:column;background:var(--bg);color:var(--text);overflow:hidden;
  background-image:linear-gradient(var(--bg),var(--bg))}
.swp.on{display:flex}
.swp [hidden]{display:none!important}
/* 整页盖住配乐 / 组排屏时，底下的循环一律暂停（不可见就不动；页面静止后 running 动画数 = 0） */
#screens.sw-open #track,#screens.sw-open #track *,#screens.sw-open #track *::before,#screens.sw-open #track *::after{animation-play-state:paused!important}
.sw-head{display:flex;align-items:center;gap:24px;padding:16px 24px 12px;flex:none}
.sw-tt h2{font-family:var(--display);font-size:var(--fs-3xl);font-weight:var(--fw-semibold);letter-spacing:.2em;white-space:nowrap}
:lang(zh) .sw-tt h2{letter-spacing:.3em}
.sw-tt small{display:block;color:var(--muted);font-size:var(--fs-sm);margin-top:2px}
.sw-counts{display:flex;gap:16px;margin-left:8px}
.sw-cnt{display:flex;flex-direction:column;gap:4px;min-width:96px}
.sw-cnt b{font-size:var(--fs-xl);font-weight:var(--fw-semibold);font-variant-numeric:tabular-nums}.sw-cnt b small{font-size:var(--fs-sm);color:var(--muted);font-weight:var(--fw-medium)}
.sw-cnt span{font-size:var(--fs-sm);color:var(--muted)}
.sw-cnt i{display:block;height:2px;background:repeating-linear-gradient(90deg,var(--chalk) 0 3px,transparent 3px 6px);position:relative}
.sw-cnt i::before{content:"";position:absolute;inset:0 auto 0 0;width:var(--k,0%);background:var(--gwen)}
.sw-hid{display:flex;align-items:center;gap:8px;font-size:var(--fs-md);color:var(--text-2);white-space:nowrap;margin-left:auto}
.sw-hid svg{width:28px;height:12px}
.sw-tiers{display:flex;gap:8px}
.sw-tier{display:flex;align-items:center;gap:6px;height:24px;padding:0 10px;border-radius:999px;border:1px solid var(--line);font-size:var(--fs-sm);color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap}
.sw-tier i{width:8px;height:8px;border-radius:50%;background:var(--metal-silver)}
.sw-tier.t-gold i{background:var(--metal-gold)}.sw-tier.t-prism i{background:var(--metal-prism);box-shadow:inset 0 0 0 1.5px var(--lavender)}
.sw-x{width:32px;height:32px;border-radius:50%;flex:none;color:var(--muted);font-size:var(--fs-xl);display:grid;place-items:center;transition:color var(--d-fast) var(--ease-out),background-color var(--d-fast) var(--ease-out)}
.sw-x:hover{color:var(--text);background:var(--surface-1)}
.swp button:focus-visible,.swp select:focus-visible,.swp input:focus-visible,.swp [tabindex]:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.sw-trow{display:flex;align-items:flex-end;gap:16px;flex:none;padding-right:24px;min-width:0}
.sw-tabs{position:relative;display:flex;gap:4px;padding:0 24px;flex:none}
.sw-trow .sw-tabs{flex:1 1 auto;min-width:0}
/* 海克斯图鉴入口（codex.js 的子页面）：页签行右端的一个去处，不是页签——文字 + 晶片字形 + ›，悬停变亮 */
.sw-cxl{flex:none;display:flex;align-items:center;gap:6px;height:32px;margin-bottom:2px;padding:0 10px;border-radius:var(--r-md);border:1px solid var(--line);
  font-size:var(--fs-md);color:var(--text-2);white-space:nowrap;transition:color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out),background-color var(--d-fast) var(--ease-out)}
.sw-cxl svg{width:16px;height:16px;flex:none;color:var(--metal-prism-lo)}
.sw-cxl b{font-weight:var(--fw-regular);color:var(--muted)}
.sw-cxl:hover{color:var(--text);border-color:var(--line-strong);background:var(--surface-1)}
:lang(zh) .sw-cxl span{letter-spacing:.08em}
.sw-tabs button{position:relative;z-index:1;height:36px;padding:0 16px;font-size:var(--fs-lg);color:var(--muted);transition:color var(--d-fast) var(--ease-out)}
:lang(zh) .sw-tabs button{letter-spacing:.15em}
.sw-tabs button[aria-selected=true]{color:var(--text)}
.sw-tabs button:hover{color:var(--text-2)}
.sw-tabs .patch{position:absolute;left:0;bottom:0;height:36px;border-radius:var(--r-sm) var(--r-sm) 0 0;background:var(--surface-2);
  border-bottom:2px solid var(--gwen-hi);transition:transform var(--d-base) var(--ease-in-out),width var(--d-base) var(--ease-in-out)}
html:not([data-motion=full]) .sw-tabs .patch{transition:none}
.sw-lace{height:8px;flex:none;margin:0 24px;
  background:radial-gradient(circle at 4px 0,var(--lace) 0 1.4px,transparent 1.6px) 0 0/8px 8px repeat-x,
             radial-gradient(circle at 4px 0,transparent 0 3px,color-mix(in srgb,var(--lace) 30%,transparent) 3.2px 3.8px,transparent 4px) 0 0/8px 8px repeat-x;
  border-top:1px solid color-mix(in srgb,var(--lace) 35%,transparent)}
.sw-bar{display:flex;align-items:center;gap:8px;min-height:44px;padding:6px 24px;flex:none;flex-wrap:wrap;row-gap:6px}   /* 一行放不下就折行（任何宽度；品鉴师二次复验：1101–1260 西语溢出、搜索框被挤成短版） */
.sw-q{position:relative;flex:0 1 280px;min-width:max(160px,min(var(--q-need,160px),100%))}   /* 至少放得下完整占位文字（fitPh 写 --q-need） */
.sw-q input{width:100%;height:32px;border-radius:var(--r-md);border:1px solid var(--line-strong);background:var(--surface-1);color:var(--text);
  padding:0 12px;font:inherit;font-size:var(--fs-md);user-select:text;transition:border-color var(--d-fast) var(--ease-out)}
.sw-q input:focus{border-color:var(--gwen-hi);outline:none}
.sw-bar select{height:32px;border-radius:var(--r-md);border:1px solid var(--line-strong);background:var(--surface-1);color:var(--text);font:inherit;font-size:var(--fs-md);padding:0 8px;max-width:240px}
/* 基线 bug #14：≤ 1100 原来把下拉压到 136px（英文「Closest to unloc」被截）、搜索框压到 120px。改成下拉按内容宽、放不下就换成两行 */
@media (max-width:1100px){.sw-q{flex:1 1 200px;min-width:max(180px,min(var(--q-need,180px),100%))}.sw-bar select{max-width:none}}
.sw-tb{display:flex;gap:4px}
.sw-tb button{height:32px;padding:0 10px;border-radius:var(--r-md);border:1px solid var(--line);font-size:var(--fs-sm);color:var(--muted);display:flex;align-items:center;gap:6px;
  transition:color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out),background-color var(--d-fast) var(--ease-out)}
.sw-tb button[aria-pressed=true]{color:var(--text);border-color:var(--gwen-hi);background:var(--surface-2)}
.sw-tb button em,.sw-bar option em{font-style:normal;color:var(--muted);font-variant-numeric:tabular-nums}
.sw-tb button[aria-pressed=true] em{color:var(--muted)}
.sw-tb button i{width:8px;height:8px;border-radius:50%;background:var(--metal-silver)}
.sw-tb button.t-gold i{background:var(--metal-gold)}.sw-tb button.t-prism i{background:var(--metal-prism);box-shadow:inset 0 0 0 1.5px var(--lavender)}
.sw-count{margin-left:auto;font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.sw-body{position:relative;flex:1;min-height:0}
.sw-scroll{position:absolute;inset:0;overflow-y:auto;overflow-x:hidden;padding:8px 0 24px;overscroll-behavior:contain;scrollbar-gutter:stable}   /* PR B2：滚动条宽度固定（--sb），对称排版只量一次 */
.sw-sizer{position:relative;margin:0 24px}
.sw-grid{position:absolute;inset:0 0 auto 0}
.sw-row{position:absolute;left:0;right:0;height:${CARD_H}px;display:flex;gap:0;contain:layout size style}
.sw-grid .sw-card{contain:strict}            /* 固定尺寸：滚动时每张卡的布局 / 绘制只在卡内（C.8 滚动无长任务） */
.sw-card{position:relative;flex:none;height:${CARD_H}px;margin:0 6px;border-radius:var(--r-lg);display:flex;flex-direction:column;align-items:center;gap:4px;padding:8px 8px 0;
  background:var(--surface-1);border:1px solid var(--line);cursor:pointer;transition:background-color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.sw-card:hover{background:var(--surface-2);border-color:var(--line-strong)}
.sw-card:active{transform:scale(.97);transition:transform var(--d-fast) var(--ease-out)}
.sw-card .bdg{--bdg:64px;width:64px;height:64px;flex:none;display:block}
.sw-card .bdg svg{display:block}
.sw-card b{font-size:var(--fs-md);font-weight:var(--fw-semibold);line-height:1.3;text-align:center;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;max-width:100%;word-break:break-word}
.sw-card.lock b{color:var(--text-2);font-weight:var(--fw-medium)}
.sw-card b u{text-decoration:none;box-shadow:inset 0 -2px 0 var(--gwen)}
.sw-card .dots{height:12px;flex:none;margin-top:auto;margin-bottom:8px;display:flex;align-items:center;gap:2px;font-size:var(--fs-xs);color:var(--muted)}
.sw-card .dots svg{display:block}
.sw-card.two b{-webkit-line-clamp:1}
.sw-card.two .dots{height:26px;flex-direction:column;justify-content:center;gap:2px;margin-bottom:6px}
.sw-card.two .dots .r{display:flex;align-items:center;gap:2px;height:12px}
.sw-card.sk{cursor:default;background:var(--surface-1);background-image:repeating-linear-gradient(90deg,color-mix(in srgb,var(--lace) 4%,transparent) 0 1px,transparent 1px 4px),
  repeating-linear-gradient(0deg,color-mix(in srgb,var(--lace) 4%,transparent) 0 1px,transparent 1px 4px)}
.sw-card.sk::before{content:"";width:64px;height:64px;border-radius:50%;border:1.5px dashed var(--line-strong)}
.sw-card.sk::after{content:"";width:60%;height:10px;border-radius:var(--r-sm);background:var(--line)}
.sw-loading .sw-card.sk{visibility:visible}
.sw-card.sk{visibility:hidden}
.sw-msg{position:absolute;left:24px;right:24px;top:40px;display:none;flex-direction:column;align-items:center;gap:12px;text-align:center;color:var(--text-2);font-size:var(--fs-lg);line-height:1.7}
.sw-msg.on{display:flex}
.sw-msg p{max-width:36em}   /* PR B2：整句说明不用 --chalk-font（粉笔字子集 wenkai-subset 只有约 180 个字，句子会一半粉笔字一半黑体）；和图鉴页 .cx-msg 同一规则 */
.sw-msg svg{width:96px;height:96px}
.sw-btn{height:32px;padding:0 16px;border-radius:var(--r-md);border:1px solid var(--gwen);color:var(--text);font-size:var(--fs-md);transition:background-color var(--d-fast) var(--ease-out)}
.sw-btn:hover{background:var(--surface-2)}
.sw-btn.ghost{border-color:var(--line-strong)}
.sw-banner{display:flex;align-items:center;gap:16px;margin:4px calc(30px - var(--sb, 0px)) 12px 30px;padding:12px 16px;border-radius:var(--r-lg);border:1.5px dashed var(--chalk);background:var(--surface-1)}
.sw-banner p{flex:1;color:var(--text-2);font-size:var(--fs-lg);line-height:1.6}
.sw-banner svg{width:48px;height:48px;flex:none}
.sw-plain{padding:0 calc(30px - var(--sb, 0px)) 0 30px}   /* --sb = 滚动条占宽（gridFit 写），右边扣掉它才和左边对称 */
.sw-plain .sw-card{margin:0}
.sw-cgrid{display:grid;grid-template-columns:repeat(auto-fill,156px);gap:12px;justify-content:start}
.sw-cgrid.g21{grid-template-columns:repeat(7,minmax(0,156px))}
.sw-cgrid .sw-card{width:auto;min-width:0}
.sw-sec{display:flex;align-items:baseline;gap:12px;margin:16px 0 12px;font-size:var(--fs-md);color:var(--text-2)}
:lang(zh) .sw-sec{letter-spacing:.15em}
.sw-sec small{color:var(--muted);letter-spacing:0;font-size:var(--fs-sm)}
.sw-chgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:12px}
.sw-ch{display:flex;flex-direction:column;align-items:center;gap:4px;padding:8px 4px;border-radius:var(--r-lg);border:1px solid transparent;cursor:pointer;
  transition:background-color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.sw-ch:hover{background:var(--surface-1);border-color:var(--line)}
.sw-ch b{font-size:var(--fs-md);font-weight:var(--fw-medium);max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sw-ch small{font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums}
.sw-av{position:relative;width:72px;height:72px;flex:none}
.sw-av svg{position:absolute;inset:0}
.sw-av img,.sw-av .ph{position:absolute;inset:8px;width:56px;height:56px;border-radius:50%;object-fit:cover;background:var(--surface-3);display:grid;place-items:center;font-weight:var(--fw-semibold);color:var(--muted)}
.sw-chead{display:flex;align-items:center;gap:16px;margin:4px 0 8px}
.sw-chead .sw-av{width:96px;height:96px}.sw-chead .sw-av img,.sw-chead .sw-av .ph{inset:10px;width:76px;height:76px}
.sw-chead h3{font-size:var(--fs-3xl);font-weight:var(--fw-semibold)}
.sw-chead small{color:var(--muted);font-size:var(--fs-md)}
.sw-back{height:32px;padding:0 12px;border-radius:var(--r-md);color:var(--text-2);font-size:var(--fs-md);border:1px solid var(--line)}
.sw-back:hover{color:var(--text);border-color:var(--line-strong)}
.sw-sealtxt{font-family:var(--chalk-font);font-size:var(--fs-xs);color:var(--chalk);text-align:center;margin-bottom:6px}
/* 详情抽屉（480px；与好友抽屉同尺寸）：translateX 进入，不动 width */
.sw-veil{position:absolute;inset:0;z-index:7;background:color-mix(in srgb,var(--bg-deep) 55%,transparent);opacity:0;pointer-events:none;transition:opacity var(--d-base) var(--ease-out)}
.sw-veil.on{opacity:1;pointer-events:auto}
.sw-detail{position:absolute;top:0;right:0;bottom:0;width:480px;max-width:100%;z-index:8;background:var(--surface-3);border-left:1px solid var(--line-strong);
  display:none;flex-direction:column;box-shadow:-24px 0 48px color-mix(in srgb,var(--bg-deep) 60%,transparent)}
.sw-detail.on{display:flex}
.sw-detail .edge{position:absolute;left:-1px;top:0;width:6px;height:100%;pointer-events:none;overflow:visible}
.sw-dhd{display:flex;align-items:center;justify-content:flex-end;padding:12px 12px 0}
/* 从名人堂称号详情页跳过来：左上角一颗看得见的返回（PM r2 第 11 条：和关闭同一行，左上角） */
.sw-ret{display:inline-flex;align-items:center;gap:6px;height:32px;max-width:calc(100% - 48px);padding:0 12px 0 8px;margin-right:auto;border-radius:var(--r-md);
  border:1px solid var(--line-strong);background:var(--surface-2);color:var(--text);font-size:var(--fs-md);font-weight:var(--fw-semibold);white-space:nowrap;cursor:pointer;
  transition:background-color var(--d-fast) var(--ease-out)}
.sw-ret span{overflow:hidden;text-overflow:ellipsis}
.sw-ret svg{flex:none;width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
@media (hover:hover) and (pointer:fine){.sw-ret:hover{background:var(--surface-3)}}
.sw-ret:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.sw-head > .sw-ret{order:-1;margin-right:12px}
.sw-titles button{display:block;padding:0;border:0;background:none;color:var(--text);font:inherit;text-align:left;cursor:pointer;border-bottom:1px dashed var(--line-strong)}
@media (hover:hover) and (pointer:fine){.sw-titles button:hover{color:var(--gwen-hi)}}
.sw-dbd{flex:1;overflow-y:auto;padding:0 24px 24px;user-select:text}
.sw-dtop{display:flex;flex-direction:column;align-items:center;gap:8px;text-align:center;padding-bottom:16px}
.sw-dtop .bdg{--bdg:160px;width:160px;height:160px;display:block;position:relative}
.sw-dtop h3{font-size:var(--fs-3xl);font-weight:var(--fw-semibold);line-height:1.3}
.sw-dtop p{color:var(--text-2);font-size:var(--fs-lg);line-height:1.6}
.sw-tags{display:flex;gap:6px;justify-content:center;flex-wrap:wrap}
.sw-tag{font-size:var(--fs-sm);padding:2px 8px;border-radius:var(--r-sm);border:1px solid var(--line-strong);color:var(--text-2)}
.sw-dl{border-top:8px solid transparent;border-image:radial-gradient(circle at 4px 0,var(--lace) 0 1.4px,transparent 1.6px) 0 0 100% 0/8px 0 0 0 round}
.sw-kv{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0;font-size:var(--fs-md);color:var(--text-2);border-bottom:1px solid var(--line)}
.sw-kv b{color:var(--text);font-weight:var(--fw-medium);font-variant-numeric:tabular-nums;display:flex;align-items:center;gap:6px}
.sw-kv b span{display:inline-flex;align-items:center;gap:4px}
.sw-prog{height:12px;margin:4px 0 8px}
.sw-fold{margin-top:12px}
.sw-fold summary{cursor:pointer;font-size:var(--fs-md);color:var(--text-2);padding:8px 0;list-style:none;display:flex;align-items:center;gap:8px}
.sw-fold summary::-webkit-details-marker{display:none}
.sw-fold summary::before{content:"";width:6px;height:6px;border-right:1.5px solid var(--muted);border-bottom:1.5px solid var(--muted);transform:rotate(-45deg)}
.sw-fold[open] summary::before{transform:rotate(45deg)}
.sw-lad{display:flex;flex-direction:column}
.sw-lad div{display:flex;align-items:center;gap:12px;padding:4px 0;font-size:var(--fs-md);color:var(--text-2)}
.sw-lad div.cur{color:var(--text)}
.sw-lad div span{font-variant-numeric:tabular-nums;margin-left:auto;color:var(--muted)}
.sw-lad .bdg{--bdg:40px;width:40px;height:40px;display:block}
.sw-first{margin-top:12px;padding:12px;border-radius:var(--r-md);background:var(--surface-1);font-size:var(--fs-md);color:var(--text-2);line-height:1.6}
.sw-first .note{color:var(--chalk)}   /* 粉笔色留着，字体回 --sans（同上）；粉笔字只给子集全覆盖的短批注（.sw-sealtxt「封口 · 再解锁 N 个」，五种语言都在子集里，tests/ui/test_b2_pages.py 核对） */
.sw-first .sw-btn{margin-top:8px}
.sw-btn.sw-cxgo{margin-top:12px}
.sw-slim{display:grid;grid-template-columns:32px 1fr auto;gap:4px 8px;align-items:center;margin-top:8px}
.sw-slim img,.sw-slim .ph{width:28px;height:28px;border-radius:50%;background:var(--surface-3)}
.sw-slim .me{color:var(--gwen-hi)}
.sw-slim span{font-variant-numeric:tabular-nums;color:var(--text-2)}
.sw-slim .tm{grid-column:1/-1;font-size:var(--fs-sm);color:var(--muted);margin-top:6px}
.sw-titles{display:flex;flex-direction:column;gap:4px;margin-top:4px}
.sw-titles button,.sw-titles div{text-align:left;font-size:var(--fs-md);color:var(--text-2);padding:4px 0}
.sw-titles button:hover{color:var(--text)}
/* "那一局"：叠在整页最上层（最多两层，Esc 只关最上层） */
.sw-game{position:absolute;inset:0;z-index:9;background:var(--bg);display:none;flex-direction:column}
.sw-game.on{display:flex}
.sw-game .hd{display:flex;align-items:center;gap:12px;padding:12px 24px}
.sw-game .bd{flex:1;overflow-y:auto;padding:0 24px 24px}
.sw-hid .s{display:none}
@media (max-width:1100px){.sw-hid .f{display:none}.sw-hid .s{display:inline}.sw-hid{gap:6px}.sw-counts{gap:12px}.sw-cnt{min-width:72px}
  .sw-tiers{gap:4px}.sw-tier{padding:0 8px}.sw-head{gap:16px}}
.sw-tb button{white-space:nowrap}
/* WS2：< 960 的视口（页面缩放 / 高 DPI / 浏览器兜底窗口）：头部和筛选栏换行，关闭钮固定在右上，不被挤出窗口 */
@media (max-width:959px){.sw-head{flex-wrap:wrap;row-gap:8px;position:relative;padding-right:64px}.sw-head .sw-x{position:absolute;right:20px;top:14px}
  .sw-hid{margin-left:0}.sw-cnt{min-width:64px}
  .sw-bar{flex-wrap:wrap;height:auto;row-gap:6px;padding-top:6px;padding-bottom:6px}.sw-q{flex:1 1 100%}}
`;

// ---------------------------------------------------------------- 小图形
// 针脚点：已解锁 = --gwen 实心点；"下一级"那一格停着针头（签名 ②）；其余 = 粉笔空针眼。最多 7 格，超出 "+n"。
function dotsSvg(ladder) {
  const L = ladder.slice(0, 7), more = ladder.length - L.length, next = ladder.findIndex(x => !x.got);
  const w = L.length * 12 + (next >= 0 && next < 7 ? 6 : 0);
  let s = `<svg width="${w}" height="12" viewBox="0 0 ${w} 12" aria-hidden="true">`, x = 6;
  L.forEach((r, i) => {
    if (r.got) s += `<circle cx="${x}" cy="6" r="3" fill="var(--gwen)"/>`;
    else if (i === next) {                         // 针头：--silver 针身 + 长针眼 + --mist 针尖
      s += `<g transform="translate(${x - 3} 6)"><path d="M10 0L7 -.9L-1 -1Q-2.4 -1 -2.4 0Q-2.4 1 -1 1L7 .9Z" fill="var(--silver)"/>`
        + `<ellipse cx=".6" cy="0" rx="1.4" ry=".35" fill="var(--bg-deep)"/><circle cx="10" r=".8" fill="var(--mist)"/></g>`;
      x += 6;
    } else s += `<circle cx="${x}" cy="6" r="2.6" fill="none" stroke="var(--chalk)" stroke-width="1" stroke-dasharray="1.6 1.2"/>`;
    x += 12;
  });
  return s + '</svg>' + (more > 0 ? `<span>+${more}</span>` : '');
}
// 人数针脚（组队称号卡的第二行，plan C.8）：每个人数一格 = 数字 + 针脚点（实心 = 已解锁，粉笔空针眼 = 没有）
function sizesSvg(sizes) {
  const w = sizes.length * 22;
  let s = `<svg width="${w}" height="10" viewBox="0 0 ${w} 10" aria-hidden="true">`;
  sizes.forEach((r, i) => {
    const x = i * 22;
    s += `<text x="${x + 5}" y="8.5" text-anchor="middle" font-size="9" font-weight="600" fill="var(--muted)">${r.size}</text>`
      + (r.got ? `<circle cx="${x + 15}" cy="5" r="2.6" fill="var(--gwen)"/>`
        : `<circle cx="${x + 15}" cy="5" r="2.3" fill="none" stroke="var(--chalk)" stroke-width="1" stroke-dasharray="1.6 1.2"/>`);
  });
  return s + '</svg>';
}
// 进度（静止）：已完成 = --gwen 实线，未完成 = 粉笔虚线，当前位置停一个针头（词汇表"进度"）
function progSvg(k, w = 120) {
  const x = Math.max(0, Math.min(1, k)) * (w - 12) + 2;
  return `<svg width="${w}" height="12" viewBox="0 0 ${w} 12" aria-hidden="true"><line x1="2" y1="6" x2="${w - 2}" y2="6" stroke="var(--chalk)" stroke-width="1.2" stroke-dasharray="3 2.4"/>`
    + `<line x1="2" y1="6" x2="${x.toFixed(1)}" y2="6" stroke="var(--gwen)" stroke-width="2"/>`
    + `<g transform="translate(${x.toFixed(1)} 6)"><path d="M10 0L7 -.9L-1 -1Q-2.4 -1 -2.4 0Q-2.4 1 -1 1L7 .9Z" fill="var(--silver)"/><circle cx="10" r=".8" fill="var(--mist)"/></g></svg>`;
}
const LACE_ICON = '<svg viewBox="0 0 28 12" aria-hidden="true"><path d="M1 3H27" stroke="var(--lace)" stroke-width="1.2"/>'
  + [3, 9, 15, 21].map(x => `<path d="M${x} 3a3 3 0 0 0 6 0" fill="none" stroke="var(--lace)" stroke-width="1.2"/><circle cx="${x + 3}" cy="4.6" r=".9" fill="var(--lace)"/>`).join('') + '</svg>';
// 空状态插画：样板纸网格上一颗粉笔画的纽扣裁片
const EMPTY_ART = '<svg viewBox="0 0 96 96" aria-hidden="true"><defs><pattern id="sw-grid" width="12" height="12" patternUnits="userSpaceOnUse"><path d="M12 0H0V12" fill="none" stroke="var(--gwen)" stroke-opacity=".14" stroke-width=".8"/></pattern></defs>'
  + '<rect x="4" y="4" width="88" height="88" rx="10" fill="url(#sw-grid)"/><circle cx="48" cy="48" r="26" fill="none" stroke="var(--chalk)" stroke-width="1.8" stroke-dasharray="5 4" stroke-linecap="round"/>'
  + '<circle cx="40" cy="48" r="3" fill="none" stroke="var(--chalk)" stroke-width="1.5"/><circle cx="56" cy="48" r="3" fill="none" stroke="var(--chalk)" stroke-width="1.5"/></svg>';

// 英雄头像 + 外圈进度环（已解锁 / 可见）；开启专属的英雄外圈多一道 --silver 实线缝（G.1：金色降级，不用金线）
function champAv(c, size = 72) {
  const a = h('div', 'sw-av'), r = 33, C = 2 * Math.PI * r, k = c.visible ? Math.min(1, c.found / c.visible) : 0;
  a.innerHTML = `<svg viewBox="0 0 72 72" aria-hidden="true"><circle cx="36" cy="36" r="${r}" fill="none" stroke="var(--chalk)" stroke-width="1.5" stroke-dasharray="3 2.4"/>`
    + `<circle cx="36" cy="36" r="${r}" fill="none" stroke="var(--gwen)" stroke-width="2.5" stroke-dasharray="${(C * k).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 36 36)"/>`
    + (c.gate && c.gate.open ? `<circle cx="36" cy="36" r="35.4" fill="none" stroke="var(--silver)" stroke-width="1"/>` : '') + '</svg>';
  const ph = h('div', 'ph', (c.name || c.alias || '?').slice(0, 1)); a.append(ph);
  if (c.cid > 0) { const im = new Image(); im.alt = ''; im.onload = () => ph.replaceWith(im); im.src = `/champ/${c.cid}.png`; }
  if (size !== 72) a.style.width = a.style.height = size + 'px';
  return a;
}

// ---------------------------------------------------------------- 状态
const S = {
  open: false, kind: 'personal', q: '', cat: '', tiers: [], status: 'all', sort: 'near', collapse: true,
  total: 0, items: [], facets: null, gen: 0, err: null, loading: false, pending: new Set(),
  cols: 1, focus: 0, champ: null, ctag: '', csort: 'games', hof: null, titles: null, fame: null,
};
const cache = new Map();             // 同一筛选结果在内存里缓存 60 秒
let root = null, els = {}, opener = null, lastCardFocus = null, firstOpenAt = 0, revealDone = false;

function query(off) {
  const q = {kind: S.kind, cat: S.cat || null, tiers: S.tiers.slice(), status: S.status, q: S.q, sort: S.sort,
             collapse: S.collapse, offset: off, limit: PAGE, lang: zh() ? 'zh' : 'en'};
  return q;
}
async function cachedApi(name, a) {
  const key = name + JSON.stringify(a), hit = cache.get(key), now = Date.now();
  if (hit && now - hit.t < CACHE_MS) return hit.data;
  const data = await callApi(name, a);
  cache.set(key, {t: now, data});
  if (cache.size > 200) cache.delete(cache.keys().next().value);
  return data;
}

// ---------------------------------------------------------------- URL hash（#ach?kind=team&tier=prism）
function writeHash() {
  if (!S.open) return;
  const p = new URLSearchParams();
  p.set('kind', S.kind);
  if (S.q) p.set('q', S.q);
  if (S.cat) p.set('cat', S.cat);
  if (S.tiers.length) p.set('tier', S.tiers.join(','));
  if (S.status !== 'all') p.set('status', S.status);
  if (S.sort !== 'near') p.set('sort', S.sort);
  if (!S.collapse) p.set('collapse', '0');
  if (S.champ) p.set('cid', S.champ);
  history.replaceState(null, '', '#ach?' + p.toString());
}
function readHash() {
  const m = /^#ach\??(.*)$/.exec(location.hash || '');
  if (!m) return false;
  const p = new URLSearchParams(m[1]);
  if (KINDS.includes(p.get('kind')) || p.get('kind') === 'all') S.kind = p.get('kind');   // all = 调试用（C.8 的 6000 条滚动），没有 tab
  S.q = p.get('q') || ''; S.cat = p.get('cat') || '';
  S.tiers = (p.get('tier') || '').split(',').filter(x => TIERS.includes(x));
  S.status = ['all', 'got', 'progress', 'locked'].includes(p.get('status')) ? p.get('status') : 'all';
  S.sort = ['near', 'recent', 'tier', 'name'].includes(p.get('sort')) ? p.get('sort') : 'near';
  S.collapse = p.get('collapse') !== '0';
  S.champ = +p.get('cid') || null;
  return true;
}

// ---------------------------------------------------------------- 骨架
function build() {
  const st = h('style'); st.id = 'sw-css'; st.textContent = CSS; document.head.append(st);
  root = h('section', 'swp'); root.id = 'sw';
  root.setAttribute('role', 'dialog'); root.setAttribute('aria-modal', 'true'); root.setAttribute('aria-labelledby', 'sw-h');
  root.innerHTML = `
<div class="sw-head">
  <div class="sw-tt"><h2 id="sw-h"></h2><small></small></div>
  <div class="sw-counts"></div>
  <div class="sw-hid"></div>
  <div class="sw-tiers"></div>
  <button class="sw-x" type="button">✕</button>
</div>
<div class="sw-trow"><div class="sw-tabs" role="tablist"><i class="patch" aria-hidden="true"></i></div><button class="sw-cxl" type="button"><svg viewBox="0 0 512 512" aria-hidden="true"></svg><span></span><b aria-hidden="true">›</b></button></div>
<div class="sw-lace" aria-hidden="true"></div>
<div class="sw-bar">
  <label class="sw-q"><input type="search" autocomplete="off" spellcheck="false"></label>
  <select class="sw-cat"></select>
  <div class="sw-tb" role="group"></div>
  <select class="sw-st"></select>
  <select class="sw-so"></select>
  <span class="sw-count"></span>
</div>
<div class="sr-only sw-live" aria-live="polite"></div>
<div class="sw-body">
  <div class="sw-scroll">
    <div class="sw-banner" hidden></div>
    <div class="sw-sizer"><div class="sw-grid" role="grid"></div></div>
    <div class="sw-plain" hidden></div>
  </div>
  <div class="sw-msg" role="status"></div>
</div>
<div class="sw-veil"></div>
<aside class="sw-detail" role="dialog" aria-modal="true" aria-labelledby="sw-dh"><svg class="edge" aria-hidden="true"></svg><div class="sw-dhd"><button class="sw-x" type="button">✕</button></div><div class="sw-dbd"></div></aside>
<div class="sw-game" role="dialog" aria-modal="true"><div class="hd"><button class="sw-back" type="button"></button><b></b></div><div class="bd"></div></div>`;
  const q = s => root.querySelector(s);
  els = {head: q('.sw-head'), counts: q('.sw-counts'), hid: q('.sw-hid'), tiers: q('.sw-tiers'), x: q('.sw-head .sw-x'), tabs: q('.sw-tabs'),
    patch: q('.sw-tabs .patch'), cxl: q('.sw-cxl'), bar: q('.sw-bar'), qin: q('.sw-q input'), cat: q('.sw-cat'), tb: q('.sw-tb'), st: q('.sw-st'), so: q('.sw-so'),
    count: q('.sw-count'), live: q('.sw-live'), body: q('.sw-body'), scroll: q('.sw-scroll'), banner: q('.sw-banner'), sizer: q('.sw-sizer'),
    grid: q('.sw-grid'), plain: q('.sw-plain'), msg: q('.sw-msg'), veil: q('.sw-veil'), det: q('.sw-detail'), dbd: q('.sw-dbd'),
    dx: q('.sw-detail .sw-x'), edge: q('.sw-detail .edge'), game: q('.sw-game'), gback: q('.sw-game .sw-back'), gtt: q('.sw-game .hd b'), gbd: q('.sw-game .bd')};
  for (const k of KINDS) {
    const b = h('button'); b.type = 'button'; b.setAttribute('role', 'tab'); b.dataset.kind = k;
    b.onclick = () => setKind(k);
    b.onkeydown = e => {                                  // 方向键在 tab 之间移动（不带修饰键，与 nav.js 的 Ctrl/⌘ 快捷键不冲突）
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault(); e.stopPropagation();
      const i = (KINDS.indexOf(k) + (e.key === 'ArrowRight' ? 1 : KINDS.length - 1)) % KINDS.length;
      els.tabs.querySelector(`[data-kind=${KINDS[i]}]`).focus();
    };
    els.tabs.append(b);
  }
  for (const r of TIERS) {
    const b = h('button', 't-' + r); b.type = 'button'; b.dataset.tier = r; b.setAttribute('aria-pressed', 'false');
    b.onclick = () => { const i = S.tiers.indexOf(r); i >= 0 ? S.tiers.splice(i, 1) : S.tiers.push(r); refilter(); };
    els.tb.append(b);
  }
  els.x.onclick = () => close();
  els.cxl.onclick = () => { if (W.CODEX) CODEX.open({from: els.cxl}); };
  els.dx.onclick = () => closeDetail();
  els.veil.onclick = () => closeDetail();
  els.gback.onclick = () => closeGame();
  let deb = 0;
  els.qin.addEventListener('input', () => { clearTimeout(deb); deb = setTimeout(() => { S.q = els.qin.value.trim(); refilter(); }, 120); });   // C.8：120ms 防抖
  els.qin.addEventListener('keydown', e => { if (e.key === 'ArrowDown') { e.preventDefault(); focusCell(S.focus); } });
  els.cat.onchange = () => { S.cat = els.cat.value; refilter(); };
  els.st.onchange = () => { S.status = els.st.value; refilter(); };
  els.so.onchange = () => { if (S.kind === 'champion' && !S.champ) S.csort = els.so.value; else S.sort = els.so.value; refilter(); };
  els.scroll.addEventListener('scroll', () => { if (S.mode === 'grid') vrender(); }, {passive: true});
  els.grid.addEventListener('keydown', gridKey);
  els.grid.addEventListener('click', e => { const c = e.target.closest('.sw-card[data-i]'); if (c) openCell(+c.dataset.i, c); });
  // 卡片悬停光膜（U0 分镜 §2.1 棱彩行）：指针在卡片上横移时，棱彩徽章的薄膜色带跟着 x 偏移 ≤ 1 个色带宽（--d-fast 过渡在 badge.js）；
  // 离开后停在原处，不回弹、不循环。只在 MO.level() == 'full' 且是鼠标时；一个委托监听，不给每张卡绑。
  els.grid.addEventListener('pointermove', e => {
    if (e.pointerType !== 'mouse' || !(W.MO && MO.level && MO.level() === 'full')) return;
    const c = e.target.closest('.sw-card[data-i]');
    if (!c || !c._b || !c._b.classList.contains('t-prism') || !c._b.classList.contains('st-unlocked')) return;
    const r = c.getBoundingClientRect();
    c._b.style.setProperty('--film-x', (((e.clientX - r.left) / r.width - .5) * 24).toFixed(1) + 'px');
  });
  els.grid.addEventListener('focusin', e => { const c = e.target.closest('.sw-card[data-i]'); if (c) S.focus = +c.dataset.i; });
  addEventListener('resize', () => { if (S.open) fitPh(); if (S.open && S.mode === 'grid') { layout(); vrender(); } });
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('focusin', onFocusIn, true);
  const mo = new MutationObserver(onModalClass);
  document.querySelectorAll('.modal').forEach(m => mo.observe(m, {attributes: true, attributeFilter: ['class']}));
  document.addEventListener('i18n:applied', () => { if (S.open) { labels(); renderHead(); renderBanner(); if (S.mode === 'grid') { cells.forEach(c => (c._key = '')); vrender(); if (S.kind !== 'titles') renderBar(); } } });   // 基线 bug #4：横幅、筛选栏也跟语言
  (document.getElementById('screens') || document.body).append(root);
}

function labels() {
  root.querySelector('#sw-h').textContent = t('sw_title');
  root.querySelector('.sw-tt small').textContent = t('sw_sub');
  els.x.setAttribute('aria-label', t('sw_close')); els.dx.setAttribute('aria-label', t('sw_close'));
  els.tabs.setAttribute('aria-label', t('sw_title'));
  const TAB = {personal: t('sw_k_personal'), team: t('sw_k_team'), champion: t('sw_k_champion'), titles: t('sw_k_titles')};
  els.tabs.querySelectorAll('button').forEach(b => { b.textContent = TAB[b.dataset.kind]; });
  const ci = S.kind === 'champion' && !S.champ;
  els.qin.setAttribute('aria-label', t(ci ? 'sw_champ_search' : 'sw_search_ph'));
  if (!phRaf) phRaf = requestAnimationFrame(() => { phRaf = 0; fitPh(); });   // 下一帧再量（量输入框宽度会在打开那一刻强制布局；U4 r3）
  els.tb.setAttribute('aria-label', t('sw_tier_filter'));
  els.cat.setAttribute('aria-label', t('sw_cat_all')); els.st.setAttribute('aria-label', t('sw_status_all')); els.so.setAttribute('aria-label', t('sw_sort'));
  els.gback.textContent = '‹ ' + t('sw_back');
  els.cxl.querySelector('span').textContent = t('cx_title');
  const gid = W.BADGE && BADGE.glyphId ? BADGE.glyphId('kiwi_aug') : null;      // 图鉴的晶片字形（族 kiwi_aug 的占位字形）
  if (gid && !els.cxl.querySelector('use')) els.cxl.querySelector('svg').innerHTML = `<use href="#${gid}" style="color:currentColor"/>`;
  els.grid.setAttribute('aria-label', t('sw_title'));
}

// ---------------------------------------------------------------- 页头计数（hall_of_fame 的 ach 摘要；不读旧字段）
// 占位文字放不下就换短版（gate U4 复审非阻塞：英文 "Search champions (name or English nai"）；完整说明留在 aria-label / title
let phCtx = null, phRaf = 0;
const phMemo = new Map();                       // "文字 | 字体" → 文字宽度：切页签不再每次设 canvas 字体、量字（gate U4 r2：3–5ms）
function fitPh() {
  const q = els.qin, full = q.getAttribute('aria-label') || '', ci = S.kind === 'champion' && !S.champ;
  const cs = getComputedStyle(q), font = `${cs.fontSize} ${cs.fontFamily}`, side = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight) + 4;
  phCtx = phCtx || document.createElement('canvas').getContext('2d');
  const nk = full + '|' + font; let need = phMemo.get(nk);
  if (need === undefined) { phCtx.font = font; need = Math.ceil(phCtx.measureText(full).width); phMemo.set(nk, need); }
  // 品鉴师复验：工具栏一行放不下就折行，搜索框至少放得下完整占位文字，其余控件折到第二行。
  // 框外多出来的 = 盒宽 − 可用宽（边框、内边距、搜索框自带的清除按钮位）；还没排版（宽 0）时不写，等下一次量
  if (q.offsetWidth > 0) q.parentElement.style.setProperty('--q-need', Math.ceil(need + q.offsetWidth - (q.clientWidth - side)) + 'px');
  const room = q.clientWidth - side, over = room > 0 && need > room;     // 写完 --q-need 再量：框可能刚变宽（reviewer 复审：换语言后仍是短版）
  q.placeholder = over ? t(ci ? 'sw_champ_search_s' : 'sw_search_ph_s') : full;
  q.title = full;
}
function renderHead() {
  const a = S.hof && S.hof.ach;
  els.counts.textContent = ''; els.tiers.textContent = ''; els.hid.textContent = '';
  if (!a) return;
  const KN = {personal: t('sw_k_personal'), team: t('sw_k_team'), champion: t('sw_k_champion')};
  for (const k of a.kinds || []) {
    const c = h('div', 'sw-cnt'), b = h('b', null, num(k.found));
    b.append(h('small', null, ' / ' + num(k.total)));
    const bar = h('i'); bar.style.setProperty('--k', (k.total ? 100 * k.found / k.total : 0).toFixed(1) + '%');
    c.append(b, bar, h('span', null, KN[k.id] || '')); els.counts.append(c);
  }
  // ≤ 1100px 换短标签"隐藏 n"（C.8 页头元素不能删，gate U4 复审非阻塞）
  const hf = t('sw_hidden_found', {n: num(a.hidden_found || 0)});
  els.hid.innerHTML = LACE_ICON; els.hid.append(h('span', 'f', hf), h('span', 's', t('sw_hidden_short', {n: num(a.hidden_found || 0)})));
  els.hid.title = hf; els.hid.setAttribute('aria-label', hf);
  for (const r of TIERS) {
    const x = (a.tiers || {})[r] || {found: 0}, c = h('span', 'sw-tier t-' + r);
    c.append(h('i'), document.createTextNode(`${tierName(r)} ${num(x.found)}`)); els.tiers.append(c);
  }
}

// ---------------------------------------------------------------- 筛选栏
function opt(sel, v, label, n) {
  const o = h('option', null, n == null ? label : `${label}  ${num(n)}`); o.value = v; sel.append(o); return o;
}
function renderBar() {
  const champIdx = S.kind === 'champion' && !S.champ, single = S.kind === 'champion' && S.champ;
  els.bar.style.visibility = single ? 'hidden' : '';
  const F = S.facets || {};
  // 分类：个人 / 组队用 hall_of_fame.ach.cats 的名字（后端给 zh / en）；英雄索引 = 定位标签；称号 = 三种称号
  els.cat.textContent = '';
  if (champIdx) {
    opt(els.cat, '', t('sw_tag_all'));
    const TAG = {fighter: t('sw_tag_fighter'), tank: t('sw_tag_tank'), mage: t('sw_tag_mage'), assassin: t('sw_tag_assassin'),
                 marksman: t('sw_tag_marksman'), support: t('sw_tag_support')};
    for (const k in TAG) opt(els.cat, k, TAG[k]);
    els.cat.value = S.ctag;
  } else if (S.kind === 'titles') {
    opt(els.cat, '', t('sw_t_all'));
    const TK = {hidden: t('sw_t_hidden'), party: t('sw_t_party'), normal: t('sw_t_normal')};
    for (const k in TK) opt(els.cat, k, TK[k], (F.cat || {})[k]);
    els.cat.value = S.cat;
  } else {
    opt(els.cat, '', t('sw_cat_all'));
    const cats = ((S.hof && S.hof.ach && S.hof.ach.cats) || []).filter(c => c.kind === S.kind);
    for (const c of cats) opt(els.cat, c.id, nm(c), (F.cat || {})[c.id] || 0);
    els.cat.value = S.cat;
    if (els.cat.value !== S.cat) { S.cat = ''; els.cat.value = ''; }
  }
  els.cat.hidden = S.kind === 'champion' && !champIdx;
  els.tb.hidden = champIdx;
  els.tb.querySelectorAll('button').forEach(b => {
    const r = b.dataset.tier, on = S.tiers.includes(r);
    b.setAttribute('aria-pressed', String(on)); b.textContent = '';
    b.append(h('i'), document.createTextNode(tierName(r)), h('em', null, num(((F.rarity || {})[r]) || 0)));
  });
  els.st.hidden = champIdx; els.st.textContent = '';
  const ST = {all: t('sw_status_all'), got: t('sw_status_got'), progress: t('sw_status_progress'), locked: t('sw_status_locked')};
  for (const k in ST) opt(els.st, k, ST[k], k === 'all' ? null : (F.status || {})[k] || 0);
  els.st.value = S.status;
  els.so.textContent = '';
  if (champIdx) {
    const SO = {games: t('sw_sort_games'), progress: t('sw_sort_progress'), name: t('sw_sort_name')};
    for (const k in SO) opt(els.so, k, SO[k]);
    els.so.value = S.csort;
  } else {
    const SO = {near: t('sw_sort_near'), recent: t('sw_sort_recent'), tier: t('sw_sort_tier'), name: t('sw_sort_name')};
    for (const k in SO) opt(els.so, k, SO[k]);
    els.so.value = S.sort;
  }
  els.qin.value = S.q;
  labels();
}

// ---------------------------------------------------------------- tab（滑动布片 --d-base --ease-in-out）
function placePatch() {
  const b = els.tabs.querySelector(`[data-kind=${S.kind}]`);
  if (!b) return;
  els.patch.style.width = b.offsetWidth + 'px';
  els.patch.style.transform = `translateX(${b.offsetLeft}px)`;
  els.tabs.querySelectorAll('button').forEach(x => {
    const on = x === b; x.setAttribute('aria-selected', String(on)); x.tabIndex = on ? 0 : -1;
  });
}
function setKind(k) {
  if (k === S.kind && !S.champ) return;
  S.kind = k; S.champ = null; S.cat = ''; S.facets = null; S.focus = 0;
  if (k === 'champion') S.q = '';
  placePatch(); refilter(true);
}

// ---------------------------------------------------------------- 加载
function refilter(tabSwitch) {
  S.gen++; S.items = []; S.total = 0; S.pending.clear(); S.err = null; S.focus = Math.min(S.focus, 0);
  els.scroll.scrollTop = 0;
  writeHash(); renderBar();
  if (tabSwitch) fadeBody();
  if (S.kind === 'champion') return S.champ ? loadChamp(S.champ) : loadChamps();
  if (S.kind === 'titles') return loadTitles();
  return loadPage(0, true);
}
let loadingTimer = 0;
function setLoading(on) {
  S.loading = on; clearTimeout(loadingTimer);
  if (on) loadingTimer = setTimeout(() => els.body.classList.toggle('sw-loading', S.loading), 400);   // < 400ms 不显示骨架（Doherty）
  else els.body.classList.remove('sw-loading');
}
async function loadPage(off, first) {
  const gen = S.gen, p = Math.floor(off / PAGE) * PAGE;
  if (S.pending.has(p)) return;
  S.pending.add(p);
  if (first) { setMode('grid'); setLoading(true); showMsg(null); }
  let d;
  try { d = await cachedApi('ach_list', query(p)); }
  catch (e) { if (gen === S.gen) { S.pending.delete(p); setLoading(false); if (first) return showError(e, () => loadPage(0, true)); } return; }
  if (gen !== S.gen) return;                                       // 筛选已经变了：丢掉旧响应（序号）
  S.pending.delete(p);
  if (first) { S.total = d.total || 0; S.facets = d.facets || null; renderBar(); announce(); }
  (d.items || []).forEach((it, i) => { S.items[p + i] = it; });
  setLoading(false);
  if (first) { layout(); vrender(); emptyCheck(); if (!revealDone) queueReveal(); }
  else vrender();
}
function announce() {
  els.count.textContent = t('sw_found_n', {n: num(S.total)});
  els.live.textContent = t('sw_found_n', {n: num(S.total)});
}
function emptyCheck() {
  if (S.total) return showMsg(null);
  const filtered = S.q || S.cat || S.tiers.length || S.status !== 'all';
  if (S.q) return showMsg(t('sw_none'), EMPTY_ART);
  showMsg(t('sw_tab_empty'), EMPTY_ART, filtered ? [t('sw_see_all'), () => { S.q = ''; S.cat = ''; S.tiers = []; S.status = 'all'; refilter(); }] : null);
}
function showMsg(text, art, btn) {
  els.msg.textContent = '';
  els.msg.classList.toggle('on', !!text);
  if (!text) return;
  if (art) els.msg.insertAdjacentHTML('beforeend', art);
  els.msg.append(h('p', null, text));
  if (btn) { const b = h('button', 'sw-btn', btn[0]); b.type = 'button'; b.onclick = btn[1]; els.msg.append(b); }
}
function showError(e, retry) {
  const msg = (e && (e.message || e.code)) || 'error';
  showMsg(t('sw_err', {e: msg}), null, [t('sw_retry'), retry]);
}
function setMode(m) {
  S.mode = m;
  els.sizer.hidden = m !== 'grid'; els.plain.hidden = m === 'grid';
  if (m !== 'grid') { els.count.textContent = ''; }
}

// ---------------------------------------------------------------- 虚拟网格
const rows = new Map(), free = [], cells = new Set();     // cells：所有还挂在行上的卡（行缩短时删掉的卡同步移出，不累积）
// 网格在滚动容器里的起点（banner 在它上面）：layout() 里量一次（那时已经为宽度刷过布局），banner 显隐时作废；
// rAF 里补缓冲行不再读 scrollTop / offsetTop（gate U4 r2 长任务诊断：强制同步布局）
let baseTop = null;
const gridBase = () => (baseTop === null ? (baseTop = els.sizer.offsetTop) : baseTop);
// PR B2（图鉴 QA Q9，成就页同一写法）：卡片网格左右对称。原来 cols / cellW 按 clientWidth（已减掉滚动条）算、余数和滚动条都堆在右边：
// 左 30px、右 42–43px。现在按面板宽（滚动容器 offsetWidth，含滚动条）排：可排宽 = 面板宽 − 2 × GUTTER/2，列宽取整的余数两边平分，
// 右外边距再扣掉滚动条实际占的宽 sb（WebView2 常规滚动条 8px；WKWebView 叠加滚动条 0；scrollbar-gutter:stable 让它不随内容长短变）。
// 结果：每张卡可见的左右边都离面板边 GUTTER/2 + 6 = 30px（和横幅、底栏同一条线），两平台一样。图鉴页（codex.js）共用这一个函数。
function gridFit(scroll, sizer, colw, edge) {
  const P = scroll.offsetWidth, sb = Math.max(0, P - scroll.clientWidth);
  const span = Math.max(colw, P - 2 * edge), cols = Math.max(1, Math.floor(span / colw)), cell = Math.floor(span / cols), r = span - cols * cell;
  scroll.style.setProperty('--sb', sb + 'px');
  sizer.style.marginLeft = edge + Math.floor(r / 2) + 'px';
  sizer.style.marginRight = edge + Math.ceil(r / 2) - sb + 'px';
  return {cols, cell};
}
function layout() {
  const fit = gridFit(els.scroll, els.sizer, COLW, GUTTER / 2);
  baseTop = els.sizer.offsetTop;
  S.cols = fit.cols;
  S.cellW = fit.cell;
  const nrows = Math.ceil(S.total / S.cols);
  els.sizer.style.height = nrows * ROW + 'px';
  els.grid.setAttribute('aria-rowcount', String(nrows));       // 总行数，不是渲染行数（minor 13）
  els.grid.setAttribute('aria-colcount', String(S.cols));
  for (const [r, el] of rows) { el.remove(); rows.delete(r); free.push(el); }
}
function newRow() {
  const r = h('div', 'sw-row'); r.setAttribute('role', 'row'); return r;
}
function newCell() {
  const c = h('div', 'sw-card'); c.setAttribute('role', 'gridcell'); c.tabIndex = -1;
  c._b = h('span', 'bdg'); c._n = h('b'); c._d = h('div', 'dots'); c._d.setAttribute('aria-hidden', 'true');
  c.append(c._b, c._n, c._d); cells.add(c); return c;
}
function vrender() {
  if (S.mode !== 'grid') return;
  const cols = S.cols, nrows = Math.ceil(S.total / cols), st = Math.max(0, els.scroll.scrollTop - gridBase()), vh = els.scroll.clientHeight;
  const top = Math.max(0, Math.floor(st / ROW) - 2), bot = Math.min(nrows - 1, Math.ceil((st + vh) / ROW) + 2);
  win = {top, bot, gen: S.gen, cols};
  const keep = new Set();
  for (let r = top; r <= bot; r++) keep.add(r);
  const fr = Math.floor(S.focus / cols);
  if (root.contains(document.activeElement) && document.activeElement.closest('.sw-card[data-i]') && fr < nrows) keep.add(fr);   // 焦点卡离开可视区不销毁
  for (const [r, el] of rows) if (!keep.has(r)) { rows.delete(r); free.push(el); el.remove(); }
  // 先画可视行；上下各 2 行缓冲放到下一帧（一次性，不是循环）：大跨度跳动（PageDown、拖滚动条）时同步工作量减半
  const vt = Math.floor(st / ROW), vb = Math.ceil((st + vh) / ROW);
  let later = false;
  for (const r of [...keep].sort((a, b) => a - b)) {
    if ((r < vt || r > vb) && !rows.has(r) && r !== fr) { later = true; continue; }
    placeRow(r);
  }
  if (later && !bufRaf) bufRaf = requestAnimationFrame(() => { bufRaf = 0; fillBuffer(); });
  // 预取：可视区下方 2 屏内还没有的数据
  const need = Math.min(S.total, (bot + 1 + Math.ceil(2 * vh / ROW)) * cols);
  for (let i = top * cols; i < need; i += PAGE) {
    const p = Math.floor(i / PAGE) * PAGE;
    if (!S.items[p] && S.kind !== 'titles' && !S.pending.has(p)) loadPage(p);
  }
}
let bufRaf = 0, win = null;
// 缓冲行用上一次 vrender 量好的窗口（不读布局），每帧只补一行，补完为止（gate U4 r2：同一帧补 4 行 ≈ 20 个徽章 SVG）
function fillBuffer() {
  if (S.mode !== 'grid' || !S.open || !win || win.gen !== S.gen || win.cols !== S.cols) return;
  let r = win.top;
  while (r <= win.bot && rows.has(r)) r++;
  if (r > win.bot) return;
  placeRow(r);
  bufRaf = requestAnimationFrame(() => { bufRaf = 0; fillBuffer(); });
}
function placeRow(r) {
  const cols = S.cols;
  let el = rows.get(r);
  if (!el) { el = free.pop() || newRow(); rows.set(r, el); el._r = -1; els.grid.append(el); }
  if (el._r !== r) { el.style.transform = `translateY(${r * ROW}px)`; el._r = r; }
  el.setAttribute('aria-rowindex', String(r + 1));
  const n = Math.min(cols, S.total - r * cols);
  while (el.children.length < n) el.append(newCell());
  while (el.children.length > n) { const x = el.lastChild; if (x._b._rv) x._b._rv(); cells.delete(x); x.remove(); }   // 删掉的卡：亮相跳到终态、移出 cells
  for (let c = 0; c < n; c++) fillCell(el.children[c], r * cols + c);
}
function itemState(o) {
  if (o.sealed) return 'sealed';
  return o.got ? 'unlocked' : 'locked';
}
const isNew = o => o.got && o.t && (Date.now() / 1000 - o.t) < NEW_S;
function cellLabel(o, i) {
  const st = o.got ? t('sw_unlocked') : t('sw_progress', {a: qty(Math.min(o.have || 0, o.need || 0), o.unit), b: qty(o.need || 0, o.unit)});
  return t('sw_cell', {name: nm(o) || t('sw_t_locked'), tier: tierName(o.rarity), state: st, n: num(i + 1), m: num(S.total)})
    + (o.hidden ? ' · ' + t('badge_st_hidden') : '') + (isNew(o) ? ' · ' + t('badge_st_new') : '')
    + (o.sizes && o.sizes.length ? ' · ' + sizesText(o.sizes) : '');
}
function sizesText(sizes) {
  return t('sw_sizes', {list: sizes.map(x => t('sw_size_' + x.size) + (x.got ? ' ✓' : '')).join('、')});
}
function highlight(el, text) {
  el.textContent = '';
  const q = S.q && S.q.toLowerCase(), i = q ? text.toLowerCase().indexOf(q) : -1;
  if (i < 0) { el.textContent = text; return; }
  el.append(text.slice(0, i)); el.append(h('u', null, text.slice(i, i + q.length))); el.append(text.slice(i + q.length));
}
function fillCell(c, i) {
  const o = S.items[i];
  c.style.width = (S.cellW - 12) + 'px';
  c.dataset.i = i; c.tabIndex = i === S.focus ? 0 : -1;
  c.setAttribute('aria-colindex', String(i % S.cols + 1));
  if (!o) {
    if (c._key !== 'sk') { if (c._b._rv) c._b._rv(); c._key = 'sk'; c.className = 'sw-card sk'; c._b.innerHTML = ''; c._n.textContent = ''; c._d.innerHTML = ''; c.setAttribute('aria-label', t('sw_loading')); }
    return;
  }
  const key = o.id + '|' + o.got + '|' + o.have + '|' + levelOf(o) + '|' + (o.sizes ? o.sizes.map(x => +x.got).join('') : '') + '|' + S.q + '|' + lang();
  if (c._key === key) return;
  if (c._b._rv) c._b._rv();                                       // 节点复用：上一张的亮相直接跳到终态
  c._key = key;
  const state = itemState(o);
  c.className = 'sw-card' + (state === 'unlocked' ? '' : ' lock');
  const b = {rarity: o.rarity, state, hidden: !!o.hidden, isNew: isNew(o), family: o.family, cat: o.cat, cid: o.cid, size: 64};
  if (levelOf(o)) b.level = levelOf(o);
  c._b.className = `bdg t-${TIERS.includes(o.rarity) ? o.rarity : 'silver'} st-${state}` + (o.hidden ? ' hid' : '') + (b.isNew ? ' new' : '');
  c._b.replaceChildren(badgeNode(b)); c._bo = b; c._b.style.removeProperty('--film-x');      // 复用节点：光膜回到原位
  highlight(c._n, nm(o) || t('sw_t_locked'));
  const lad = o.ladder || [];
  c.classList.toggle('two', !!(o.sizes && o.sizes.length));
  if (o.sizes && o.sizes.length) {                                // 组队称号：×次数一行 + 人数一行
    const r1 = h('span', 'r'), r2 = h('span', 'r');
    if (lad.length > 1) r1.replaceChildren(...dotsNode(lad)); else r1.textContent = t('sw_times', {n: num(o.need || 1)});
    r2.innerHTML = sizesSvg(o.sizes);
    c._d.replaceChildren(r1, r2);
  } else if (lad.length > 1) c._d.replaceChildren(...dotsNode(lad));
  else if (!o.got && o.need && o.have > 0) c._d.innerHTML = progSvg(o.have / o.need, 72);
  else if (o.count) c._d.textContent = t('sw_times', {n: num(o.count)});
  else c._d.innerHTML = '';
  c.setAttribute('aria-label', cellLabel(o, i));
  c.title = nm(o) ? nm(o) + (ds(o) ? ' — ' + ds(o) : '') : '';
}
// 同一外观的徽章只解析一次 SVG，之后 cloneNode（滚动时比 innerHTML 快 3–4 倍；C.8"滚动无长任务"）
const tpl = new Map();
function badgeNode(b) {
  const k = `${b.rarity}|${b.state}|${b.hidden}|${b.isNew}|${b.family}|${b.cat}|${b.cid}|${b.level || 0}`;
  let n = tpl.get(k);
  if (!n) {
    const w = document.createElement('span'); w.innerHTML = BADGE.svg(b); n = w.firstChild;
    tpl.set(k, n); if (tpl.size > 600) tpl.delete(tpl.keys().next().value);
  }
  return n.cloneNode(true);
}
const dotsTpl = new Map();
function dotsNode(lad) {
  const k = lad.map(x => (x.got ? 1 : 0)).join('');
  let n = dotsTpl.get(k);
  if (!n) { n = document.createElement('span'); n.innerHTML = dotsSvg(lad); dotsTpl.set(k, n); }
  return [...n.cloneNode(true).childNodes];
}
function cellEl(i) { return els.grid.querySelector(`.sw-card[data-i="${i}"]`); }
function focusCell(i, atTop) {
  if (!S.total || S.mode !== 'grid') return;
  i = Math.max(0, Math.min(S.total - 1, i));
  const prev = cellEl(S.focus); if (prev) prev.tabIndex = -1;
  S.focus = i;
  // 刚打开：网格已在顶部渲染好，第一张卡一定在可视区里，不读滚动几何（打开那一刻读 = 强制布局，并进长任务；U4 r3）
  // focus() 也要布局：放到下一帧（和那一帧本来就要做的布局合并），不进 hall_of_fame 回来的那个任务
  if (atTop) { const c = cellEl(i); if (c) { c.tabIndex = 0; requestAnimationFrame(() => { if (S.open && c.isConnected && !root.contains(document.activeElement)) c.focus({preventScroll: true}); }); return; } }
  const r = Math.floor(i / S.cols), base = gridBase(), st = els.scroll.scrollTop - base, vh = els.scroll.clientHeight;
  if (r * ROW < st) els.scroll.scrollTop = base + r * ROW;
  else if ((r + 1) * ROW > st + vh) els.scroll.scrollTop = base + (r + 1) * ROW - vh + 8;
  vrender();
  const c = cellEl(i); if (c) { c.tabIndex = 0; c.focus({preventScroll: true}); }
}
function gridKey(e) {
  if (e.altKey || e.ctrlKey || e.metaKey) return;              // 带修饰键的留给 nav.js（Ctrl/⌘+1/2/3）
  const k = e.key, c = S.cols;
  const mv = {ArrowRight: 1, ArrowLeft: -1, ArrowDown: c, ArrowUp: -c, PageDown: c * 4, PageUp: -c * 4}[k];
  if (mv != null) { e.preventDefault(); focusCell(S.focus + mv); return; }
  if (k === 'Home') { e.preventDefault(); focusCell(0); return; }
  if (k === 'End') { e.preventDefault(); focusCell(S.total - 1); return; }
  if (k === 'Enter' || k === ' ') { const el = e.target.closest('.sw-card[data-i]'); if (el) { e.preventDefault(); openCell(+el.dataset.i, el); } }
}
function openCell(i, el) {
  const o = S.items[i];
  if (!o) return;
  S.focus = i; lastCardFocus = el;
  if (o.kind === 'title') openTitleDetail(o); else openAchDetail(o);
}

// ---------------------------------------------------------------- 解锁亮相（C.8 节流；gate U1 第 7 条）
// 每次打开页面：视野内"新解锁（24 小时内）且没播过"的徽章按档位、其次最新排序；第 1 枚完整亮相，第 2–6 枚只走缝线圈
// （第 k 枚晚 (k − 1) × --stagger），第 7 枚起静态。播过的记进 localStorage（每枚只播一次）。等整页进入（--d-slow）结束再开始：同一时刻只有一个主角。
function seen() { try { return new Set(JSON.parse(localStorage.getItem('sw_seen') || '[]')); } catch (e) { return new Set(); } }
function queueReveal() {
  revealDone = true;
  const S0 = seen(), st = els.scroll.scrollTop - gridBase(), vh = els.scroll.clientHeight;
  const vis = [];
  els.grid.querySelectorAll('.sw-card[data-i]').forEach(c => {
    const i = +c.dataset.i, o = S.items[i], r = Math.floor(i / S.cols);
    if (o && isNew(o) && !S0.has(o.id) && (r + 1) * ROW > st && r * ROW < st + vh) vis.push({c, o});
  });
  if (!vis.length) return;
  vis.sort((a, b) => (TIER_RANK[b.o.rarity] || 0) - (TIER_RANK[a.o.rarity] || 0) || (b.o.t || 0) - (a.o.t || 0));
  vis.forEach(v => S0.add(v.o.id));
  try { localStorage.setItem('sw_seen', JSON.stringify([...S0].slice(-2000))); } catch (e) {}
  const play = vis.slice(0, REVEAL_MAX);
  SW.lastReveal = play.map((v, k) => ({id: v.o.id, mode: k === 0 ? 'full' : 'ring', delay: k * D('stagger')}));
  if (lvl() === 'off' || !W.MO || !MO.wait) return;              // off：直接是终态（网格里本来就画的已解锁）
  // 帧检查 r1：等进入动画的这段时间里它们先画成已解锁、亮相第 0 帧又跳回粉笔（闪一下）。现在一开始就画成粉笔裁片
  const mine = v => v.c._bo && v.c._key && v.c._key.startsWith(v.o.id + '|');
  play.forEach(v => { if (mine(v)) v.c._b.innerHTML = BADGE.svg({...v.c._bo, state: 'locked', hidden: false, isNew: false}); });
  const go = () => {
    play.forEach((v, k) => {
      const run = () => { if (S.open && mine(v)) BADGE.reveal(v.c._b, v.c._bo, {ringOnly: k > 0}); else if (mine(v)) v.c._b.innerHTML = BADGE.svg(v.c._bo); };
      if (k === 0) run(); else MO.wait(k * D('stagger')).then(run);
    });
  };
  MO.wait(lvl() === 'full' ? D('slow') : 0).then(go);
}

// ---------------------------------------------------------------- 英雄（两级）
async function loadChamps() {
  setMode('plain'); showMsg(null); setLoading(true);
  const gen = S.gen; let d;
  try { d = await cachedApi('ach_champs', {q: S.q, tag: S.ctag || null, sort: S.csort}); }
  catch (e) { if (gen === S.gen) { setLoading(false); showError(e, () => refilter()); } return; }
  if (gen !== S.gen) return;
  setLoading(false);
  els.plain.textContent = '';
  const items = d.items || [];
  els.count.textContent = t('sw_found_n', {n: num(items.length)}); els.live.textContent = els.count.textContent;
  if (!items.length) return showMsg(S.q || S.ctag ? t('sw_none') : t('sw_champ_none'), EMPTY_ART);
  const g = h('div', 'sw-chgrid'); g.setAttribute('role', 'list');
  for (const c of items) {
    const b = h('button', 'sw-ch'); b.type = 'button'; b.setAttribute('role', 'listitem');
    b.append(champAv(c), h('b', null, c.name || c.alias), h('small', null, t('sw_champ_count', {a: num(c.found), b: num(c.visible)})));
    b.setAttribute('aria-label', `${c.name || c.alias}, ${t('sw_champ_count', {a: num(c.found), b: num(c.visible)})}`);
    b.onclick = () => { S.champ = c.cid; lastCardFocus = b; S.gen++; writeHash(); renderBar(); loadChamp(c.cid); };
    g.append(b);
  }
  els.plain.append(g);
}
function plainCard(o, onOpen) {
  const c = h('button', 'sw-card'); c.type = 'button';
  const state = itemState(o);
  if (state !== 'unlocked') c.classList.add('lock');
  const b = h('span', `bdg t-${TIERS.includes(o.rarity) ? o.rarity : 'gold'} st-${state}`);
  const bo = {rarity: o.sealed ? 'gold' : o.rarity, state, hidden: !!o.hidden, isNew: isNew(o), family: o.family, cat: o.cat || 'a_champ', cid: o.cid, size: 64};
  b.innerHTML = BADGE.svg(bo);
  const n = h('b', null, o.sealed ? t('badge_st_sealed') : nm(o)), d = h('div', 'dots'); d.setAttribute('aria-hidden', 'true');
  if (o.sealed) { d.className = 'sw-sealtxt'; d.textContent = t('chalk_sealed', {n: num(Math.max(0, (o.need || 0) - (o.have || 0)))}); }
  else if (!o.got && o.need && o.have > 0) d.innerHTML = progSvg(o.have / o.need, 72);
  c.append(b, n, d);
  c.setAttribute('aria-label', o.sealed ? `${t('badge_st_sealed')}, ${d.textContent}` : cellLabel(o, 0).replace(/[，,][^，,]*$/, ''));
  if (!o.sealed && onOpen) c.onclick = () => { lastCardFocus = c; onOpen(o); };
  else c.setAttribute('aria-disabled', 'true');
  return c;
}
async function loadChamp(cid) {
  setMode('plain'); showMsg(null); setLoading(true);
  const gen = S.gen; let d;
  try { d = await cachedApi('ach_champ', {cid}); }
  catch (e) { if (gen === S.gen) { setLoading(false); showError(e, () => loadChamp(cid)); } return; }
  if (gen !== S.gen) return;
  setLoading(false); els.plain.textContent = ''; els.scroll.scrollTop = 0;
  const hd = h('div', 'sw-chead'), back = h('button', 'sw-back', '‹ ' + t('sw_back')); back.type = 'button';
  back.onclick = () => { S.champ = null; S.gen++; writeHash(); renderBar(); loadChamps(); };
  const tt = h('div'); tt.append(h('h3', null, d.name), h('small', null, (d.tags || []).map(x => ({fighter: t('sw_tag_fighter'), tank: t('sw_tag_tank'),
    mage: t('sw_tag_mage'), assassin: t('sw_tag_assassin'), marksman: t('sw_tag_marksman'), support: t('sw_tag_support')})[x] || '').filter(Boolean).join(' · ')));
  const gen21 = d.generic || [];
  hd.append(back, champAv({cid: d.cid, name: d.name, found: gen21.filter(x => x.got).length, visible: gen21.length, gate: {open: !(d.special || []).some(x => x.sealed)}}), tt);
  els.plain.append(hd);
  const sec = (title, list, cls) => {
    const s = h('div', 'sw-sec', title); els.plain.append(s);
    const g = h('div', 'sw-cgrid' + (cls ? ' ' + cls : '')); list.forEach(o => g.append(plainCard(o, openAchDetail))); els.plain.append(g);
  };
  sec(t('sw_champ_generic'), gen21, 'g21');                         // 21 通用 = 三行 × 7（场次胜场 / 战斗 / 多杀）
  if ((d.special || []).length) sec(t('sw_champ_special'), d.special);
  if (d.secret) sec(t('sw_champ_secret'), [d.secret]);           // 彩蛋：已发现才画，否则什么都不画（不留空位）
  back.focus({preventScroll: true});
}

// ---------------------------------------------------------------- 称号（普通 + 已发现的隐藏 + 组队；本地筛选，同一虚拟网格）
function titleItems() {
  const H = S.hof || {}, out = [];
  for (const x of H.hidden || []) out.push({...x, kind: 'title', tk: 'hidden', got: true, hidden: true, family: x.id, cat: 'a_special', rarity: x.rarity || 'gold'});
  for (const x of H.party || []) out.push({...x, kind: 'title', tk: 'party', got: !!x.unlocked, family: x.id, cat: 'a_party', rarity: x.rarity || 'silver',
    zh: x.unlocked ? x.zh : '', en: x.unlocked ? x.en : '', dzh: x.unlocked ? x.dzh : '', den: x.unlocked ? x.den : ''});
  for (const x of H.titles || []) out.push({...x, kind: 'title', tk: 'normal', got: (x.count || 0) > 0, family: x.id, cat: 'a_fight', rarity: 'silver', normal: true});
  return out;
}
async function loadTitles() {
  setMode('grid'); showMsg(null);
  if (!S.hof) { setLoading(true); await loadHof(); setLoading(false); if (!S.hof) return showError({message: t('sw_err_hof')}, () => refilter()); }
  const all = titleItems(), q = S.q.toLowerCase();
  const pre = all.filter(o => !q || [o.zh, o.en, o.dzh, o.den].some(s => s && s.toLowerCase().includes(q)));
  const F = {cat: {}, rarity: {}, status: {}};
  pre.forEach(o => { F.cat[o.tk] = (F.cat[o.tk] || 0) + 1; if (!o.normal) F.rarity[o.rarity] = (F.rarity[o.rarity] || 0) + 1;
    const s = o.got ? 'got' : 'locked'; F.status[s] = (F.status[s] || 0) + 1; });
  let list = pre.filter(o => (!S.cat || o.tk === S.cat) && (!S.tiers.length || (!o.normal && S.tiers.includes(o.rarity)))
    && (S.status === 'all' || (S.status === 'got' ? o.got : S.status === 'locked' ? !o.got : false)));
  const R = TIER_RANK, ft = o => (o.first && o.first.t) || 0;
  const cmp = {near: (a, b) => b.got - a.got || (R[b.rarity] || 0) - (R[a.rarity] || 0), recent: (a, b) => ft(b) - ft(a),
    tier: (a, b) => (R[b.rarity] || 0) - (R[a.rarity] || 0), name: (a, b) => (nm(a) || '￿').localeCompare(nm(b) || '￿', zh() ? 'zh' : 'en')}[S.sort];
  list = list.map((o, i) => [o, i]).sort((a, b) => cmp(a[0], b[0]) || a[1] - b[1]).map(x => x[0]);
  S.items = list; S.total = list.length; S.facets = F;
  renderBar(); announce(); layout(); vrender(); emptyCheck();
}
// 同一时刻只取一次（称号页打开时 open() 和 loadTitles() 都会要；gate U4 复审：取两次 = 两次解析 + 两次页头，叠成一个长任务）
let hofP = null;
function loadHof() { return hofP || (hofP = loadHof1().finally(() => { hofP = null; })); }
async function loadHof1() {
  try { S.hof = await callApi('hall_of_fame'); } catch (e) { S.hof = null; }
  if (S.hof && W.setHof) W.setHof(S.hof);
  renderHead(); renderBanner();
  if (S.kind !== 'titles' && S.mode === 'grid') renderBar();
}
// 全空横幅：每次打开 / 换语言都按当前语言重画（基线 bug #4：缓存了 S.hof 时只重画页头，横幅留着上一种语言）
function renderBanner() {
  if (!(S.hof && S.hof.ach)) return;
  const k = S.hof.ach.kinds || [], found = k.reduce((a, x) => a + (x.found || 0), 0);
  els.banner.hidden = found > 0; baseTop = null;
  if (found) return;
  els.banner.innerHTML = EMPTY_ART.replace('viewBox', 'width="48" height="48" viewBox');
  const p = h('p', null, t('sw_empty_all')), b = h('button', 'sw-btn', t('sw_easiest')); b.type = 'button';
  b.onclick = () => { S.kind = 'personal'; S.champ = null; S.sort = 'near'; S.cat = ''; S.tiers = []; S.status = 'all'; S.q = ''; placePatch(); refilter(true); };
  els.banner.append(p, b);
}

// ---------------------------------------------------------------- 详情抽屉
let detailFor = null, detOpen = false, detTrigger = null;   // detOpen = 逻辑上打开（退出动画期间 .on 还在）；detTrigger = 打开详情前的焦点（Esc 关闭后还给它）
function openDrawer() {
  const d = els.det, on = d.classList.contains('on') && detOpen;
  detOpen = true;
  d.classList.add('on'); els.veil.classList.add('on');
  if (on) return Promise.resolve();
  const lv = lvl();
  d.getAnimations().forEach(a => a.cancel());
  if (lv === 'off') return Promise.resolve();
  if (lv === 'lite') return d.animate([{opacity: 0}, {opacity: 1}], {duration: D('lite'), easing: EC('out')}).finished.catch(() => {});
  // full：抽屉 translateX(100% → 0) --d-slow --ease-drawer；100ms 起针领路沿左缘缝下来（--d-edge）；420ms 主徽章亮一次雾环
  const a = d.animate([{transform: 'translateX(100%)'}, {transform: 'none'}], {duration: D('slow'), easing: EC('drawer')});
  sewEdge();
  return a.finished.catch(() => {});
}
function sewEdge() {
  const svg = els.edge, H = els.det.clientHeight || 600;
  svg.setAttribute('viewBox', `0 0 6 ${H}`); svg.style.height = H + 'px';
  svg.innerHTML = `<line x1="3" y1="0" x2="3" y2="${H}" stroke="var(--silver)" stroke-width="1.2" stroke-dasharray="3 2.4" pathLength="${H}"/>`
    + `<g class="nd"><path d="M0 12L-.9 9L-1 -2Q-1 -3.4 0 -3.4Q1 -3.4 1 -2L.9 9Z" transform="translate(3 0)" fill="var(--silver)"/><circle cx="3" cy="12" r=".9" fill="var(--mist)"/></g>`;
  const ln = svg.querySelector('line'), nd = svg.querySelector('.nd');
  const dl = D('instant') + D('anticip') / 3;                       // ≈ 100ms（分镜："100ms 起"；由 token 拼出）
  ln.animate([{strokeDashoffset: H, clipPath: 'inset(0 0 100% 0)'}, {strokeDashoffset: 0, clipPath: 'inset(0 0 0 0)'}], {duration: D('edge'), delay: dl, easing: EC('sew'), fill: 'backwards'});
  nd.animate([{transform: 'translateY(0)'}, {transform: `translateY(${H - 14}px)`}], {duration: D('edge'), delay: dl, easing: EC('sew'), fill: 'both'});
}
function closeDetail() {
  if (!detOpen) return;
  detOpen = false;
  const d = els.det, fin = () => { if (detOpen) return; d.classList.remove('on'); d.getAnimations().forEach(a => a.cancel()); els.edge.innerHTML = ''; };
  els.veil.classList.remove('on'); detailFor = null;
  const lv = lvl();
  if (lv === 'off') fin();
  else d.animate([{opacity: 1}, {opacity: 0}], {duration: lv === 'lite' ? D('lite') : D('base'), easing: EC('exit'), fill: 'forwards'}).finished.then(fin, fin);
  const back = [detTrigger, lastCardFocus].find(x => x && x.isConnected && root.contains(x) && !els.det.contains(x));
  detTrigger = null;
  if (back) back.focus({preventScroll: true});
  else if (S.mode === 'grid') focusCell(S.focus);
  writeHash();
}
function kv(k, v) { const r = h('div', 'sw-kv'); const b = h('b'); if (v instanceof Node) b.append(v); else b.textContent = v; r.append(h('span', null, k), b); return r; }
function dTop(o, state) {
  const top = h('div', 'sw-dtop');
  const b = BADGE.el({rarity: o.rarity, state, hidden: !!o.hidden, isNew: isNew(o), family: o.family, cat: o.cat, cid: o.cid, size: 160, name: nm(o), level: levelOf(o) || undefined});
  const h3 = h('h3', null, nm(o) || t('sw_t_locked')); h3.id = 'sw-dh';
  const tags = h('div', 'sw-tags'); tags.append(h('span', 'sw-tag', tierName(o.rarity)));
  if (o.hidden) tags.append(h('span', 'sw-tag', t('badge_st_hidden')));
  top.append(b, h3, tags);
  if (ds(o)) top.append(h('p', null, ds(o)));
  return {top, badge: b};
}
async function openAchDetail(o) {
  if (!detOpen) detTrigger = document.activeElement;
  detailFor = o.id; const my = o.id;
  els.dbd.textContent = '';
  const {top} = dTop(o, itemState(o));
  els.dbd.append(top);
  const opened = openDrawer();
  if (lvl() === 'full') Promise.all([opened, MO.wait ? MO.wait(D('enter')) : null]).then(() => {
    const b = els.dbd.querySelector('.sw-dtop .bdg'); if (detailFor === my && b && b.classList.contains('st-unlocked')) MO.mistRing(b); });
  els.dx.focus({preventScroll: true});
  let d;
  try { d = await callApi('ach_get', {id: o.id}); } catch (e) { if (detailFor === my) els.dbd.append(h('div', 'sw-first', t('sw_err', {e: e.message || e.code || 'error'}))); return; }
  if (detailFor !== my) return;
  if (itemState(d) !== itemState(o) || d.hidden !== o.hidden) top.replaceWith(dTop(d, itemState(d)).top);   // 列表里的状态可能已经过时：以 ach_get 为准
  const body = h('div', 'sw-dl');
  if (d.need) {
    const u = d.unit ?? o.unit;                     // ach_get 为准（列表项可能是另一族：hash / 外部打开）
    body.append(kv(t('sw_k_progress'), `${qty(Math.min(d.have, d.need), u)} / ${qty(d.need, u)}`));
    if (!d.got) { const p = h('div', 'sw-prog'); p.innerHTML = progSvg(d.need ? d.have / d.need : 0, 432); body.append(p); }
  }
  if (d.reward) { const c = h('span'); if (W.COIN) c.append(COIN.el(14)); c.append(document.createTextNode(num(d.reward))); body.append(kv(t('sw_reward'), c)); }
  if (d.got && d.t) body.append(kv(t('sw_k_unlocked'), date(d.t)));
  els.dbd.append(body);
  els.dbd.append(firstBlock(d.first, d.got));
  const lad = d.ladder || [];
  if (lad.length > 1) {
    const f = h('details', 'sw-fold'), sm = h('summary', null, t('sw_ladder', {got: num(lad.filter(x => x.got).length), all: num(lad.length)}));
    f.append(sm);
    const L = h('div', 'sw-lad');
    lad.forEach((x, i) => {
      const r = h('div', x.id === d.id ? 'cur' : '');
      r.append(BADGE.el({rarity: x.rarity, state: x.got ? 'unlocked' : 'locked', family: d.family, cat: d.cat, cid: d.cid, size: 40, level: levelFam(d.family) && i < 3 ? i + 1 : undefined}),
        h('b', null, t('sw_tier_n', {n: num(i + 1)})), h('span', null, num(x.need)));
      L.append(r);
    });
    f.append(L); els.dbd.append(f);
  }
  if (d.sizes && d.sizes.length) {                                // 组队称号的人数变体（与卡片第二行同一套针脚）
    const r = h('span', 'sw-sizes'); r.innerHTML = sizesSvg(d.sizes); r.setAttribute('aria-label', sizesText(d.sizes));
    els.dbd.append(kv(t('sw_k_sizes'), r));
  }
  if (/^kiwi_(?:aug|tier_|codex)/.test(String(d.family || '')) && W.CODEX) {      // 「常客 / 图鉴」类成就：去海克斯图鉴看每个海克斯
    const b = h('button', 'sw-btn ghost sw-cxgo', t('cx_open')); b.type = 'button';
    b.onclick = () => { const from = lastCardFocus; closeDetail(); CODEX.open({from: from && from.isConnected ? from : els.cxl}); };
    els.dbd.append(b);
  }
  fameFor(d).then(list => {
    if (detailFor !== my || !list.length) return;
    const s = h('div', 'sw-sec', t('sw_titles_from')), l = h('div', 'sw-titles');
    list.forEach(x => {                              // 点名字 = 打开这个称号的名人堂详情页（PM r2 第 11 条，来回就通了）
      if (!W.FAME || !FAME.showDetail) { l.append(h('div', null, nm(x))); return; }
      const b = h('button', null, nm(x)); b.type = 'button'; b.title = t('hd_open', {t: nm(x)}); b.onclick = () => FAME.showDetail(x.id);
      const d = h('div'); d.append(b); l.append(d);
    });
    els.dbd.append(s, l);
  });
}
// "这枚徽章能解锁的名人堂称号"：反查 fame_view 的解锁条件（family 或 ach id）
async function fameFor(d) {
  if (!S.fame) { try { S.fame = await callApi('fame_view'); } catch (e) { S.fame = {catalog: []}; } }
  const hit = r => (r.kind === 'family' && r.family === d.family) || (r.kind === 'ach' && r.id === d.id);
  return (S.fame.catalog || []).filter(c => (c.req || []).some(r => hit(r) || (r.kind === 'any' && (r.of || []).some(hit))));   // 「任一」组里的也算
}
// 第一次解锁的那一局：非对局解锁（game == 0）/ 记录已清理（pruned）/ 瘦身局（slim：不画伤害、经济、出装）/ 完整局（回顾页）
function firstBlock(f, got) {
  const box = h('div', 'sw-first');
  if (!got) { box.hidden = true; return box; }
  if (!f) { box.append(h('div', 'note', t('sw_first_meta'))); return box; }
  if (f.game === 0) { box.append(h('div', 'note', t('sw_first_meta'))); return box; }
  if (f.pruned || !f.detail) { box.append(h('div', 'note', t('sw_first_pruned'))); return box; }
  const g = f.detail;
  box.append(h('div', null, gameLine(g)));
  if (g.slim) { box.append(h('div', 'note', t('sw_first_slim'))); box.append(slimBoard(g)); return box; }
  const b = h('button', 'sw-btn', t('sw_view_game')); b.type = 'button';
  b.onclick = () => openGame(g, new Set(playersOf(g).filter(p => p.me).map(p => p.name)));
  box.append(b);
  return box;
}
const playersOf = g => (g && g.teams ? g.teams.flatMap(x => x.players || []) : []);
function gameLine(g) {
  const res = g.win ? t('sw_win') : t('sw_loss'), m = Math.floor((g.len || 0) / 60), s = String((g.len || 0) % 60).padStart(2, '0');
  return `${date(g.t)} · ${res}` + (g.len ? ` · ${m}:${s}` : '');
}
function slimBoard(g) {
  const b = h('div', 'sw-slim');
  for (const tm of g.teams || []) {
    b.append(h('div', 'tm', tm.mine ? t('sw_team_us') : t('sw_team_them')));
    for (const p of tm.players || []) {
      const av = h('div', 'ph');
      if (p.cid > 0) { const im = new Image(); im.alt = ''; im.onload = () => av.replaceWith(im); im.src = `/champ/${p.cid}.png`; }
      const n = h('div', p.me ? 'me' : '', p.name + (p.champion ? ' · ' + (W.RECAP && RECAP.names.champ ? RECAP.names.champ(p) : p.champion) : ''));
      b.append(av, n, h('span', null, `${p.k} / ${p.d} / ${p.a}`));
    }
  }
  return b;
}
function openTitleDetail(o) {
  if (!detOpen) detTrigger = document.activeElement;
  detailFor = o.id; const my = o.id;
  els.dbd.textContent = '';
  const {top, badge} = dTop(o, o.got ? 'unlocked' : 'locked');
  if (!o.got) top.querySelector('h3').textContent = t('sw_t_locked');
  els.dbd.append(top);
  const opened = openDrawer();
  if (o.got && lvl() === 'full') Promise.all([opened, MO.wait ? MO.wait(D('enter')) : null]).then(() => { if (detailFor === my && badge.isConnected) MO.mistRing(badge); });
  els.dx.focus({preventScroll: true});
  const body = h('div', 'sw-dl');
  if (!o.got && o.tk === 'party') body.append(kv(t('sw_t_party'), zh() ? o.catzh || '' : o.caten || ''));
  if (o.count) body.append(kv(t('sw_k_times'), t('sw_times', {n: num(o.count)})));
  if (o.first && o.first.t) body.append(kv(t('sw_k_first'), date(o.first.t)));
  els.dbd.append(body);
  if (o.first && o.first.game) {
    const box = h('div', 'sw-first'), mem = o.first.members || [o.first];
    box.append(h('div', null, t('sw_members') + ' · ' + mem.map(m => m.name).filter(Boolean).join('、')));
    const b = h('button', 'sw-btn', t('sw_view_game')); b.type = 'button';
    b.onclick = async () => {
      let g = null; try { g = await callApi('hof_game', {id: o.first.game}); } catch (e) {}
      if (detailFor !== my) return;
      if (!g) { b.replaceWith(h('div', 'note', t('sw_first_pruned'))); return; }
      if (g.slim) { b.replaceWith(slimBoard(g)); return; }
      openGame(g, new Set(mem.map(m => m.name)));
    };
    box.append(b); els.dbd.append(box);
  }
}
// "那一局" = 回顾页（recap.js 的 renderRecap），叠在整页最上层；Esc / 返回只关这一层
async function openGame(g, hl) {
  if (!S.fame) { try { S.fame = await callApi('fame_view'); } catch (e) { S.fame = {catalog: []}; } }
  if (S.fame.catalog && W.setFameCat) W.setFameCat(S.fame.catalog);       // 回顾页页脚"本局生效的称号"用
  els.gbd.textContent = ''; els.gtt.textContent = gameLine(g);
  els.game.classList.add('on');
  if (lvl() !== 'off') els.game.animate([{opacity: 0}, {opacity: 1}], {duration: lvl() === 'full' ? D('base') : D('lite'), easing: EC('out')});
  if (W.renderRecap) W.renderRecap(els.gbd.appendChild(h('div')), g, {highlight: hl});
  els.gback.focus({preventScroll: true});
}
function closeGame() {
  if (!els.game.classList.contains('on')) return false;
  els.game.classList.remove('on'); els.gbd.textContent = '';
  const b = els.dbd.querySelector('.sw-btn'); if (b) b.focus({preventScroll: true});
  return true;
}

// ---------------------------------------------------------------- 打开 / 关闭
function fadeBody() {
  const lv = lvl();
  if (lv === 'off') return;
  els.body.getAnimations().forEach(a => a.cancel());
  els.body.animate(lv === 'full' ? [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: lv === 'full' ? D('base') : D('lite'), easing: EC('out')});
}
// R-007 PR C：整页进出和切页一样"先退后进"（V4.1 §7）。打开：下层轨道 --d-exit-page 退（--ease-exit），整页晚 --d-enter-page-delay
// 再 --d-enter-page 进（full：opacity + translateY 16 → 0，--ease-out；lite：只透明度 --d-lite）；整页进完、已经不透明地盖住下层后，
// 下层的退场填充撤掉（剪刀从整页上剪开时，露出来的下层必须是看得见的）。关闭反过来：整页 --d-exit-page 退，下层晚 --d-enter-page-delay 再进。
let trackAnim = null;
const trackEl = () => document.getElementById('track');
function trackStop() { if (trackAnim) { const a = trackAnim; trackAnim = null; a.cancel(); } }
function enterAnim() {
  const lv = lvl(), tk = trackEl();
  root.getAnimations().forEach(a => a.cancel()); trackStop();
  if (lv === 'off') return;
  const dl = D('enterPageDelay'), en = lv === 'full' ? D('enterPage') : D('lite');
  if (tk) trackAnim = tk.animate([{opacity: 1}, {opacity: 0}], {duration: D('exitPage'), easing: EC('exit'), fill: 'forwards'});
  const a = root.animate(lv === 'full' ? [{opacity: 0, transform: 'translateY(16px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: en, delay: dl, easing: EC('out'), fill: 'backwards'});
  a.finished.then(() => { if (S.open) trackStop(); }, () => {});
}
function cardsIn() {
  if (lvl() !== 'full') return;
  const cs = [...els.grid.querySelectorAll('.sw-card[data-i]')].sort((a, b) => a.dataset.i - b.dataset.i);
  const d0 = D('fold');                                               // 120ms
  cs.forEach((c, k) => c.animate([{opacity: 0}, {opacity: 1}], {duration: D('base'), delay: d0 + Math.min(k, 7) * D('stagger'), easing: EC('out'), fill: 'backwards'}));
}
async function open(opts = {}) {
  if (!root) build();
  if (opts.back) { backTo = opts.back; placeBack(); }
  if (S.open) { if (opts.kind && opts.kind !== S.kind) setKind(opts.kind); return; }
  firstOpenAt = performance.now();
  opener = document.activeElement;
  S.open = true; revealDone = false;
  if (!readHash()) { if (opts.kind) S.kind = opts.kind; }
  root.classList.add('on');
  if (window.NAV && NAV.tabsSw) NAV.tabsSw(true);   // 顶栏当前页立刻换过来，不等数据（基线 bug #5）
  const tk = document.getElementById('track'); if (tk) tk.inert = true;
  if (root.parentElement) root.parentElement.classList.add('sw-open');
  labels(); placePatch(); enterAnim();
  if (!S.hof) loadHof(); else { renderHead(); renderBanner(); }
  await refilter();
  if (S.mode === 'grid') cardsIn();
  SW.tti = performance.now() - firstOpenAt;
  if (!root.contains(document.activeElement)) (S.mode === 'grid' && S.total ? focusCell(0, true) : els.tabs.querySelector('[aria-selected=true]').focus());
  document.dispatchEvent(new CustomEvent('sw:change', {detail: {open: true}}));
}
function close(opts = {}) {
  if (!S.open) return;
  backTo = null; if (root) root.querySelectorAll('.sw-ret').forEach(e => e.remove());
  if (cxLayer()) CODEX.close({instant: true});
  closeGame(); if (els.det.classList.contains('on')) { detOpen = false; els.det.classList.remove('on'); els.veil.classList.remove('on'); detailFor = null; }
  S.open = false; S.gen++;
  cells.forEach(c => { if (c._b._rv) c._b._rv(); });
  const tk = document.getElementById('track'); if (tk) tk.inert = false;
  if (root.parentElement) root.parentElement.classList.remove('sw-open');
  if (/^#ach/.test(location.hash)) history.replaceState(null, '', location.pathname + location.search);
  const fin = () => { if (!S.open) { root.classList.remove('on'); root.getAnimations().forEach(a => a.cancel()); } };
  const lv = opts.instant ? 'off' : lvl();
  // 先退后进（见 enterAnim）：整页从当前透明度 --d-exit-page 退，下层轨道晚 --d-enter-page-delay 再进
  const r0 = +getComputedStyle(root).opacity, trk = trackEl(), k0 = trk ? +getComputedStyle(trk).opacity : 1;
  root.getAnimations().forEach(a => a.cancel()); trackStop();
  if (lv === 'off') fin();
  else {
    root.animate(lv === 'full' ? [{opacity: r0, transform: 'none'}, {opacity: 0, transform: 'translateY(8px)'}] : [{opacity: r0}, {opacity: 0}],
      {duration: D('exitPage'), easing: EC('exit'), fill: 'forwards'}).finished.then(fin, fin);
    // 整页已经完全盖住下层（进场走完）：下层从 0 进；进场途中就关：从下层当时的透明度接着进
    const from = r0 >= .999 ? 0 : k0;
    if (trk && from < 1) trackAnim = trk.animate([{opacity: from}, {opacity: 1}], {duration: lv === 'full' ? D('enterPage') : D('lite'), delay: D('enterPageDelay'), easing: EC('out'), fill: 'backwards'});
  }
  if (!opts.instant && opener && opener.isConnected) opener.focus({preventScroll: true});
  document.dispatchEvent(new CustomEvent('sw:change', {detail: {open: false}}));
}
// 焦点陷阱（gate U4 阻塞 3 / PM 终审 §4）：整页与详情抽屉都是 aria-modal；Tab / Shift+Tab 只在最上层里循环，
// 焦点被点到 / 程序移到最上层之外（底栏、整页下面的歌单）时拉回来。最上层 = "那一局" > 详情抽屉 > 整页。
const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),summary,[tabindex]:not([tabindex="-1"])';
const cxLayer = () => (W.CODEX && CODEX.isOpen() ? CODEX.layer() : null);     // 海克斯图鉴子页面（codex.js）开着 = 它是最上层
function topLayer() { return cxLayer() || (els.game.classList.contains('on') ? els.game : detOpen ? els.det : root); }
function tabbables(layer) {
  return [...layer.querySelectorAll(FOCUSABLE)].filter(el => el.getClientRects().length && !el.closest('[inert],[hidden]')
    && (layer !== root || (!els.det.contains(el) && !els.game.contains(el) && !el.closest('.cxp'))));
}
function trapTab(e, layer = topLayer()) {
  const list = tabbables(layer);
  if (!list.length) { e.preventDefault(); return; }
  const i = list.indexOf(document.activeElement), last = list.length - 1;
  if (i < 0 || (e.shiftKey && i === 0) || (!e.shiftKey && i === last)) {
    e.preventDefault();
    (e.shiftKey ? list[last] : list[0]).focus();
  }
}
// 更高的应用弹窗（设置等 .modal.on）盖在整页上面时，陷阱让位给它：焦点移进弹窗、Tab 在弹窗里循环；弹窗关了再接管（gate U4 r2 阻塞 1）
const topModal = () => { const m = document.querySelectorAll('.modal.on'); return m.length ? m[m.length - 1] : null; };
let preModal = null;
function onModalClass() {
  if (!S.open) return;
  const m = topModal();
  if (m) {
    if (m.contains(document.activeElement)) return;
    if (root.contains(document.activeElement)) preModal = document.activeElement;
    const list = tabbables(m); (list[0] || m).focus({preventScroll: true});
  } else {
    const back = preModal; preModal = null;
    if (root.contains(document.activeElement)) return;
    if (back && back.isConnected && topLayer().contains(back) && back.getClientRects().length) back.focus({preventScroll: true});
    else { const list = tabbables(topLayer()); if (list.length) list[0].focus({preventScroll: true}); }
  }
}
function onFocusIn(e) {
  if (!S.open) return;
  const m = topModal();
  if (m) { if (!m.contains(e.target) && root.contains(e.target)) { const l = tabbables(m); if (l.length) l[0].focus({preventScroll: true}); } return; }
  const layer = topLayer();
  if (layer.contains(e.target)) return;
  const list = tabbables(layer);
  if (list.length) list[0].focus({preventScroll: true});
}
function onKey(e) {
  if (!S.open) return;
  const m = topModal();
  if (m) { if (e.key === 'Tab' && !e.ctrlKey && !e.metaKey && !e.altKey) trapTab(e, m); return; }
  if (e.key === 'Tab' && !e.ctrlKey && !e.metaKey && !e.altKey) return trapTab(e);
  if (e.key === 'Escape') {                                          // Esc 只关最上层（T24）
    e.preventDefault(); e.stopImmediatePropagation();
    if (cxLayer()) return CODEX.close();
    if (closeGame()) return;
    if (detOpen) return closeDetail();
    return close();
  }
  if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|TEXTAREA|SELECT)$/.test((e.target.tagName || ''))
      && !detOpen && !els.game.classList.contains('on') && !cxLayer()) {
    e.preventDefault(); els.qin.focus(); els.qin.select();
  }
}
async function openTitle(id) {
  await open({kind: 'titles'});
  if (S.kind !== 'titles') { setKind('titles'); await loadTitles(); }
  const o = titleItems().find(x => x.id === id);
  if (o && o.got) openTitleDetail(o);
}
// o.back = {label, run?}：从别处（名人堂称号详情页）跳来时，左上角放一颗「‹ 回到…」，点了关掉针织成就回去
let backTo = null;
function retBtn() {
  const b = h('button', 'sw-ret'); b.type = 'button';
  b.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5"/></svg>';
  b.append(h('span', null, backTo.label)); b.title = backTo.label;
  b.onclick = () => close();
  return b;
}
function placeBack() {
  root.querySelectorAll('.sw-ret').forEach(e => e.remove());
  if (!backTo) return;
  const dh = root.querySelector('.sw-dhd'), hd = root.querySelector('.sw-head');
  if (dh) dh.prepend(retBtn());
  if (hd) hd.prepend(retBtn());
}
async function openAch(id, o) {
  backTo = o && o.back ? o.back : null;
  await open();
  placeBack();
  try { const d = await callApi('ach_get', {id}); openAchDetail(d); } catch (e) {}
}
const SW = W.SW = {open, close, isOpen: () => S.open, openTitle, openAch, state: S, gridFit, tti: 0, lastReveal: null, root: () => root,
  badgeCount: () => (root ? root.querySelectorAll('.sw-grid .bdg-svg').length : 0)};
}
