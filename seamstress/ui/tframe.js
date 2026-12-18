// 名人堂称号外框（BACKLOG-2.2 0-d；visual-language §4.1–4.2、§5 限定借用）。
// 取代横幅里的 SVG pattern 平铺：称号的"出场"是挂在 body 下的一层全屏画框，演一次就收成窗口边缘的静止滚边。
//   第一段（演出，≤ --d-hero）：--bg-deep 遮罩让 UI 退后 → 四边各一条窄布带（≤ 视口短边 8%）从窗外滑进、内侧的线缝过去
//     → 四角角饰落位 → 中央小号名牌（称号名 + 一行信息条，全是真数据）→ 布带退回窗外、只留滚边。中心永远挖空（不画任何纹样）。
//     任意点击 / 按键跳到收尾（--d-base 淡出）。只在装备、名人堂里预览时播；被队友看到、对局事件都不播。
//   第二段（常驻，永远静止）：四边 2px 滚边（按 DPR 对齐到整设备像素）+ 四角 ≤ 24px 角饰，不透明度 ≤ .5，零动画。
// 档位只问 MO.level()：full = 上面整套；lite = 只有名牌与常驻层的 opacity（≤ --d-lite）；off = 直接到常驻 + aria-live 播报。
// 设置 general.title_frame：on = 演出 + 常驻；ribbon = 只留名字旁的缎带（不挂画框）；off = 画框和成员卡横幅都关。
// 只用 transform / opacity / clip-path；时长 MO.D、缓动 MO.EC；颜色 = :root token + 该称号在 tfx_map.js 里的线色。
// 限定借用（§5.1 第 1、7 条）：只有 BORROW 里登记的称号换风格，其余全部是裁缝基础画框。
'use strict';
{
const W = window;
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = () => MO.D, EC = () => MO.EC;
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
// §5.2：2.1.x / 2.2 只落两种借用风格。V1 封面专题 = 收藏向称号；V2 粉线样板 = 精确 / 战术向称号。其他称号一律 base。
const BORROW = {hf_collector: 'cover', hf_crowned: 'cover', hf_seamstress: 'cover',
  hf_buttonhole: 'draft', hf_loom: 'draft', hf_overlock: 'draft', hf_warp: 'draft'};
const SIDES = ['t', 'r', 'b', 'l'];
const OUT = {t: 'translateY(-100%)', r: 'translateX(100%)', b: 'translateY(100%)', l: 'translateX(-100%)'};
const S = {el: null, id: '', rest: '', job: null, live: null};

function mode() { const g = typeof SET !== 'undefined' && SET && SET.general;   // SET 是 index.html 顶层的 let（不在 window 上）
  const m = g && g.title_frame; return m === 'ribbon' || m === 'off' ? m : 'on'; }
function styleOf(id) { return BORROW[id] || 'base'; }

// 角饰（24 × 24，左上角朝向；其他三角用 scale 翻转）：base = 斜裁三角布片（剪口 = 裁掉的一角）+ 一条沿边的明线；
// draft = 打版纸上的两个对位剪口（notch），不画布片。线宽走 --tf-w（整设备像素）。
const CORNER = {
  base: '<path class="pc" d="M0 0H11L0 11Z"/><path class="ln" d="M5 22V5H22"/>',
  cover: '<path class="pc" d="M0 0H11L0 11Z"/><path class="ln" d="M5 22V5H22"/>',
  draft: '<path class="nt" d="M10 0L13 5L16 0M0 10L5 13L0 16"/>',
};

function ensure() {
  if (S.el && S.el.isConnected) return S.el;
  const el = h('div', 'tf'); el.id = 'tframe'; el.setAttribute('aria-hidden', 'true'); el.hidden = true;
  let html = '<div class="tf-show"><div class="tf-veil"></div>';
  SIDES.forEach(s => { html += `<div class="tf-band ${s}"><i class="tf-st"></i>${s === 't' ? '<span class="tf-mast"></span>' : ''}</div>`; });
  html += '<div class="tf-plate"><b class="tf-name"></b><span class="tf-info"></span></div></div>';
  SIDES.forEach(s => { html += `<i class="tf-trim ${s}"></i>`; });
  ['tl', 'tr', 'br', 'bl'].forEach(c => { html += `<svg class="tf-corner ${c}" viewBox="0 0 24 24"></svg>`; });
  el.innerHTML = html;
  document.body.append(el);                    // body 下：不进 #screens（container-type:size + overflow:clip 会裁掉 fixed 后代）
  const live = h('div', 'tf-live'); live.setAttribute('aria-live', 'polite'); document.body.append(live);
  S.el = el; S.live = live;
  return el;
}
// 滚边线宽：2px 换算到整设备像素（DPR 1.25 → 2.4px = 3 个设备像素；不出 0.75px 发丝线）
function lineW() { const r = W.devicePixelRatio || 1; return (Math.max(1, Math.round(2 * r)) / r).toFixed(3) + 'px'; }
function paint(el, id) {
  const t = W.TFX && TFX.entry(id), st = styleOf(id);
  el.dataset.style = st; el.dataset.id = id;
  el.style.setProperty('--tf-line', t ? t.line : 'var(--silver)');
  el.style.setProperty('--tf-cloth', t ? t.palette[0] : 'var(--surface-3)');
  el.style.setProperty('--tf-w', lineW());
  el.querySelectorAll('.tf-corner').forEach(c => { c.innerHTML = CORNER[st]; });
}

function rest(id) {
  if (S.job) { S.job.restId = id || ''; return; }      // 演出中：只改演完后常驻哪个
  const el = ensure();
  S.rest = id || '';
  if (!id || mode() !== 'on') { el.hidden = true; el.className = 'tf'; return; }
  paint(el, id);
  el.className = 'tf rest'; el.hidden = false;
}
function finish(fade) {
  const j = S.job; if (!j) return;
  S.job = null;
  document.removeEventListener('pointerdown', j.skip, true); document.removeEventListener('keydown', j.skip, true);
  const el = S.el, done = () => { el.getAnimations({subtree: true}).forEach(a => a.cancel()); rest(j.restId); };
  if (fade && lvl() !== 'off') {             // 跳过：演出层整体 --d-base 淡出（不从头放、不卡在半路）
    el.getAnimations({subtree: true}).forEach(a => a.pause());
    const sh = el.querySelector('.tf-show');
    sh.animate([{opacity: 1}, {opacity: 0}], {duration: D().base, easing: EC().out, fill: 'forwards'});
    MO.wait(D().base).then(() => { if (!S.job) done(); });
  } else done();
}

// 名牌信息条：调用方给真数据（档位、来源），数字走 --mono（visual-language §2.4）
function info(parts) {
  const box = document.createDocumentFragment();
  parts.filter(Boolean).forEach((p, i) => {
    if (i) box.append(h('span', 'sep', ' · '));
    String(p).split(/(\d[\d,./]*)/).forEach((s, k) => { if (s) box.append(k % 2 ? h('span', 'mono', s) : document.createTextNode(s)); });
  });
  return box;
}

// show(id, o)：o.name 称号名，o.info [信息条各段]，o.rest 演完后常驻哪个称号（预览时 = 当前装备的），o.trigger equip | preview
function show(id, o = {}) {
  if (S.job) finish(false);
  const restId = o.rest !== undefined ? o.rest : id;
  if (mode() !== 'on' || !id) { rest(restId); return Promise.resolve(); }
  const el = ensure(), lv = lvl(), d = D(), ec = EC();
  paint(el, id);
  el.querySelector('.tf-name').textContent = o.name || id;
  el.querySelector('.tf-info').replaceChildren(info(o.info || []));
  const mast = el.querySelector('.tf-mast'); mast.replaceChildren();
  if (S.live) S.live.textContent = o.say || o.name || '';
  if (lv === 'off' || document.hidden) { rest(restId); return Promise.resolve(); }
  el.hidden = false; el.className = 'tf show';
  const total = d.hero, A = [], q = (e, kf, opt) => A.push(e.animate(kf, Object.assign({easing: 'linear', fill: 'backwards'}, opt)));
  const plate = el.querySelector('.tf-plate'), out = total - d.cut;     // 收尾段从 hero − cut 开始，正好在 hero 结束
  if (lv === 'lite') {
    // lite：没有布带和遮罩位移，只有名牌、滚边、角饰的透明度（每段 ≤ --d-lite）
    q(plate, [{opacity: 0}, {opacity: 1, offset: d.lite / total}, {opacity: 1, offset: (total - d.lite) / total}, {opacity: 0}], {duration: total});
    el.querySelectorAll('.tf-trim, .tf-corner').forEach(e => q(e, [{opacity: 0}, {opacity: .5}], {duration: d.lite, delay: total - d.lite}));
  } else {
    // 背景布慢（遮罩 + 布带，--d-enter 进 / --d-cut 退）、名牌中速（--d-slow）、线和角饰快且晚开始（visual-language §2.6）
    q(el.querySelector('.tf-veil'), [{opacity: 0, easing: ec.out}, {opacity: .5, offset: d.slow / total}, {opacity: .5, offset: out / total, easing: ec.out}, {opacity: 0}], {duration: total});
    SIDES.forEach((s, i) => {
      const b = el.querySelector('.tf-band.' + s), k0 = i * d.stagger, inEnd = (k0 + d.enter) / total;
      q(b, [{transform: OUT[s], easing: ec.sew}, {transform: 'none', offset: inEnd}, {transform: 'none', offset: out / total, easing: ec.exit}, {transform: OUT[s]}], {duration: total});
      // 布带内侧那条线"缝过去"：clip-path 从起针端展开（粉线样板 = 匀速画线，每条 ≤ --d-cut）
      const st = b.querySelector('.tf-st'), from = s === 't' || s === 'b' ? 'inset(0 100% 0 0)' : 'inset(0 0 100% 0)';
      const draft = el.dataset.style === 'draft', dur = draft ? d.cut : d.enter - d.fold;
      q(st, [{clipPath: from, easing: draft ? 'linear' : ec.sew}, {clipPath: 'inset(0 0 0 0)'}], {duration: dur, delay: k0 + d.fold, fill: 'both'});
    });
    el.querySelectorAll('.tf-corner').forEach((c, i) => q(c, [{opacity: 0, transform: 'scale(.6)', easing: ec.out}, {opacity: 1, transform: 'none', offset: .4}, {opacity: 1, transform: 'none', offset: .75}, {opacity: .5, transform: 'none'}],
      {duration: out - d.enter + d.cut, delay: d.enter - d.fold + i * d.stagger / 2}));
    q(plate, [{opacity: 0, transform: 'translate(-50%,calc(-50% + 8px))', easing: ec.out}, {opacity: 1, transform: 'translate(-50%,-50%)', offset: d.slow / (out - d.fold)}, {opacity: 1, transform: 'translate(-50%,-50%)'}], {duration: out - d.fold, delay: d.fold});
    q(plate, [{opacity: 1}, {opacity: 0}], {duration: d.cut, delay: out, easing: ec.out, fill: 'forwards'});
    el.querySelectorAll('.tf-trim').forEach(e => q(e, [{opacity: 0}, {opacity: .5}], {duration: d.cut, delay: out, easing: ec.out}));
    if (el.dataset.style === 'cover') {
      // V1 封面专题：顶边布带变成刊名——称号名大字压在顶边、故意出血，逐字（--stagger）缝出
      [...(o.name || '')].forEach((ch, i) => { const s = h('span', null, ch); mast.append(s); q(s, [{opacity: 0, transform: 'translateY(40%)', easing: ec.out}, {opacity: 1, transform: 'none'}], {duration: d.slow, delay: d.fold + i * d.stagger}); });
    }
  }
  const job = {restId, skip: null};
  job.skip = e => { if (e.type === 'keydown' && /^(Shift|Control|Alt|Meta)$/.test(e.key)) return; finish(true); };
  S.job = job;
  document.addEventListener('pointerdown', job.skip, true); document.addEventListener('keydown', job.skip, true);
  // 结束按共享时钟等（__moAdv 冻结推进时 paused 的 WAAPI 不会 resolve finished）
  return MO.wait(total).then(() => { if (S.job === job) finish(false); });
}
// 窗口改 DPR（拖到另一块屏 / 系统缩放）时重算滚边线宽；尺寸本身全是 CSS（vw / vmin），改窗口大小不用重建
W.addEventListener('resize', () => { if (S.el && !S.el.hidden) S.el.style.setProperty('--tf-w', lineW()); });

// 设置改了（保存后 index.html 调 TFRAME.sync()）：画框按新模式重挂；成员卡横幅的开关写在 <html data-tframe>
function sync() {
  document.documentElement.dataset.tframe = mode();
  if (S.job) finish(false); else rest(S.rest);
}

const css = h('style');
css.textContent = `
.tf{position:fixed;inset:0;pointer-events:none;z-index:40;--tf-b:clamp(24px,6vmin,56px);--tf-w:2px;contain:layout style}
.tf[hidden]{display:none}
.tf.show{z-index:85}               /* 只在演出那一下盖过抽屉（装备 / 预览都在名人堂抽屉里点）；常驻回到抽屉之下、toast 之上 */
.tf.rest .tf-show{display:none}
.tf-veil{position:absolute;inset:0;background:var(--bg-deep);opacity:0}
.tf-band{position:absolute;background:color-mix(in srgb,var(--tf-cloth) 30%,var(--surface-3));box-shadow:inset 0 0 0 1px var(--line);transform:${OUT.t};overflow:hidden}
.tf-band.t{left:0;right:0;top:0;height:var(--tf-b)}
.tf-band.b{left:0;right:0;bottom:0;height:var(--tf-b);transform:${OUT.b}}
.tf-band.l{left:0;top:0;bottom:0;width:var(--tf-b);transform:${OUT.l}}
.tf-band.r{right:0;top:0;bottom:0;width:var(--tf-b);transform:${OUT.r}}
/* 布带内侧的缝线是实线（虚线在一形一义里已给"我的"和"未拥有"） */
.tf-st{position:absolute;background:var(--tf-line);height:var(--tf-w);left:0;right:0;clip-path:inset(0 100% 0 0)}
.tf-band.t .tf-st{bottom:6px}.tf-band.b .tf-st{top:6px}
.tf-band.l .tf-st,.tf-band.r .tf-st{top:0;bottom:0;left:auto;right:auto;height:auto;width:var(--tf-w);clip-path:inset(0 0 100% 0)}
.tf-band.l .tf-st{right:6px}.tf-band.r .tf-st{left:6px}
.tf[data-style=draft] .tf-band{background:color-mix(in srgb,var(--bg-deep) 82%,var(--tf-cloth))}
.tf[data-style=draft] .tf-st{background:var(--silver)}
.tf-mast{position:absolute;left:calc(var(--tf-b) + 8px);bottom:-.2em;display:flex;font:900 calc(var(--tf-b) * 1.15)/1 var(--sans);letter-spacing:-.02em;color:var(--text);opacity:.9;white-space:nowrap}
:is(:lang(en),:lang(es)) .tf-mast{font-family:var(--display)}
.tf-mast:empty{display:none}
.tf-plate{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);display:flex;flex-direction:column;align-items:center;gap:8px;max-width:min(560px,80vw);
  padding:16px 28px;border-radius:var(--r-lg);background:var(--surface-3);box-shadow:inset 0 0 0 1px var(--line-strong);opacity:0;text-align:center}
.tf-name{font:800 clamp(22px,5vh,44px)/1.15 var(--sans);letter-spacing:-.01em;color:var(--text);overflow-wrap:anywhere}
.tf-info{font:var(--fw-medium) var(--fs-md)/1.4 var(--sans);color:var(--text-2)}
.tf-info .mono{font-family:var(--mono);font-variant-numeric:tabular-nums}
.tf-trim{position:absolute;background:var(--tf-line);opacity:0}
.tf-trim.t{left:0;right:0;top:0;height:var(--tf-w)}.tf-trim.b{left:0;right:0;bottom:0;height:var(--tf-w)}
.tf-trim.l{left:0;top:0;bottom:0;width:var(--tf-w)}.tf-trim.r{right:0;top:0;bottom:0;width:var(--tf-w)}
.tf-corner{position:absolute;width:24px;height:24px;overflow:visible;opacity:0}
.tf-corner.tl{left:0;top:0}.tf-corner.tr{right:0;top:0;scale:-1 1}.tf-corner.br{right:0;bottom:0;scale:-1 -1}.tf-corner.bl{left:0;bottom:0;scale:1 -1}
/* 无边框窗口：窗口按钮就在那个角上（Windows 右上 / macOS 左上），那一角不放角饰（visual-language §4.2：角饰不压顶栏按钮） */
body.native:has(.wc.win.on) .tf-corner.tr,body.native:has(.wc.mac.on) .tf-corner.tl{display:none}
.tf-corner .pc{fill:var(--tf-line)}
.tf-corner .ln{fill:none;stroke:var(--tf-line);stroke-width:var(--tf-w)}
.tf-corner .nt{fill:none;stroke:var(--silver);stroke-width:var(--tf-w);stroke-linejoin:miter}
.tf[data-style=draft] .tf-trim{background:var(--silver)}
.tf.rest .tf-trim,.tf.rest .tf-corner{opacity:.5}
.tf-live{position:fixed;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
/* 设置"称号外框：关"：成员卡上的称号横幅也关掉（缎带上的称号名仍在，身份信息不丢） */
html[data-tframe=off] #pt .pt-mem > .tfx-l{display:none}
`;
document.head.append(css);

W.TFRAME = {show, rest, sync, mode, finish: () => finish(true), styleOf, _S: S};
document.documentElement.dataset.tframe = mode();
}
