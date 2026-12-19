// 海克斯图鉴（④c-2 后端 aug_codex；PM 2026-12-19：只算收藏、单独一页、只显示已收集数量、不显示表里的总数）。
// 导出 window.CODEX = {open, close, isOpen, layer, state}。
// 位置：针织成就整页（stitchwork.js，#sw）里的一层子页面（同"那一局"一样叠在整页上，z 10），入口在整页页签行右端和
//   「常客 / 图鉴」类成就的详情里。整页的焦点陷阱、Esc、切屏关闭都经 stitchwork.js 的钩子（topLayer / onKey / close）转到这里。
// 数据：aug_codex {season, rarity, offset, limit}，每批 60 条，滚到离底部一屏以内取下一批（滚动加载的新行不做入场）。
// 列表虚拟化：固定卡高 132（行距 144）、列数 = floor((宽 − 48) / 168)、只渲染可视行 ± 2 行、行节点池复用；徽章 SVG 按外观缓存后 cloneNode。
// 条目徽章：badge.js svg(o)，o.img = 本机官方图标 /aug/{id}.png（没有 / 404 → 族 kiwi_aug 的占位字形 seam-spark-crystal），
//   o.level = aug_codex 的 level（对照 levels [5, 25, 100] 已经是 0–3；0 = 还没收集：粉笔裁片 + 去饱和图标 .45，不画等级牌）。
// 动效（V4.1 §7 / R-007 PR A 冻结的具名 token）：进出子页面 = 先退后进——旧内容 --d-exit-page 退，新内容晚 --d-enter-page-delay
//   （退出已走完 3/4 以上）再 --d-enter-page 进；首屏卡片逐张晚 --stagger-card（最多 10 张）。lite 只 opacity（≤ --d-lite）；off 瞬时。
//   换赛季 / 稀有度同样先退后进。只动 transform / opacity；收尾走 MO.wait（共享时钟，__moAdv 可推进），页面静止后没有运行中的动画。
'use strict';
{
const W = window;
const lang = () => (typeof LANG !== 'undefined' ? LANG : 'en');
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = n => (W.MO && MO.D && MO.D[n]) || 0;
const EC = n => (W.MO && MO.EC && MO.EC[n]) || 'ease';
const wait = ms => (W.MO && MO.wait ? MO.wait(ms) : new Promise(r => setTimeout(r, ms)));
const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const NF = {};
const num = n => { const l = {zh: 'zh-CN', ja: 'ja', ko: 'ko', es: 'es'}[lang()] || 'en-US'; return (NF[l] || (NF[l] = new Intl.NumberFormat(l))).format(Math.round(+n || 0)); };
const TIERS = ['silver', 'gold', 'prism'], ROMAN = ['', 'I', 'II', 'III'];
const tierName = r => t('rar_' + (TIERS.includes(r) ? r : 'silver'));
const BATCH = 60, ROW = 144, CARD_H = 132, COLW = 168, GUTTER = 48, CARD_IN = 10, CACHE_MAX = 800;
const callApi = (n, a) => (typeof api === 'function' ? api(n, a) : Promise.reject(new Error('api')));
const iconUrl = id => `/aug/${id}.png`;

// ---------------------------------------------------------------- 样式（第一次打开时注入；只用 token）
const CSS = `
.cxp{position:absolute;inset:0;z-index:10;display:none;flex-direction:column;background:var(--bg);color:var(--text);overflow:hidden}
.cxp.on{display:flex}
.cxp [hidden]{display:none!important}
/* 图鉴进场走完后，底下的整页不画也不进 Tab 顺序（整页是不透明底，盖住的部分不用再画） */
.swp.cx-on > :not(.cxp){visibility:hidden}
.cx-head{display:flex;align-items:center;gap:16px;padding:16px 24px 8px;flex:none;min-width:0}
.cx-back{flex:none;height:32px;padding:0 12px;border-radius:var(--r-md);color:var(--text-2);font-size:var(--fs-md);border:1px solid var(--line);white-space:nowrap;
  transition:color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.cx-back:hover{color:var(--text);border-color:var(--line-strong)}
.cx-tt{flex:1;min-width:0}
.cx-tt h2{font-family:var(--display);font-size:var(--fs-3xl);font-weight:var(--fw-semibold);letter-spacing:.2em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
:lang(zh) .cx-tt h2{letter-spacing:.3em}
:lang(ja) .cx-tt h2,:lang(ko) .cx-tt h2{letter-spacing:.12em}
.cx-tt small{display:block;color:var(--muted);font-size:var(--fs-sm);margin-top:2px}
.cx-got{flex:none;display:flex;align-items:baseline;gap:6px;font-size:var(--fs-md);color:var(--text-2);white-space:nowrap}
.cx-got b{font-size:var(--fs-4xl);font-weight:var(--fw-semibold);color:var(--text);font-variant-numeric:tabular-nums}
.cx-lace{height:8px;flex:none;margin:4px 24px 0;
  background:radial-gradient(circle at 4px 0,var(--lace) 0 1.4px,transparent 1.6px) 0 0/8px 8px repeat-x,
             radial-gradient(circle at 4px 0,transparent 0 3px,color-mix(in srgb,var(--lace) 30%,transparent) 3.2px 3.8px,transparent 4px) 0 0/8px 8px repeat-x;
  border-top:1px solid color-mix(in srgb,var(--lace) 35%,transparent)}
.cx-bar{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap;min-height:44px;padding:6px 24px;flex:none}
.cx-season{display:flex;align-items:center;gap:8px;font-size:var(--fs-md);color:var(--muted);white-space:nowrap}
.cx-season select{height:32px;border-radius:var(--r-md);border:1px solid var(--line-strong);background:var(--surface-1);color:var(--text);font:inherit;font-size:var(--fs-md);padding:0 8px;max-width:180px}
.cx-season select option{background:var(--surface-3);color:var(--text)}
.cx-season output{color:var(--text);font-variant-numeric:tabular-nums}
.cx-rar{display:flex;gap:4px;flex-wrap:wrap}
.cx-rar button{height:32px;padding:0 10px;border-radius:var(--r-md);border:1px solid var(--line);font-size:var(--fs-sm);color:var(--muted);display:flex;align-items:center;gap:6px;white-space:nowrap;
  transition:color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out),background-color var(--d-fast) var(--ease-out)}
.cx-rar button:hover{color:var(--text-2);border-color:var(--line-strong)}
.cx-rar button[aria-checked=true]{color:var(--text);border-color:var(--gwen-hi);background:var(--surface-2)}
.cx-rar button em{font-style:normal;color:var(--muted);font-variant-numeric:tabular-nums}
.cx-rar button i{width:8px;height:8px;border-radius:var(--r-pill);background:var(--metal-silver)}
.cx-rar button.t-gold i{background:var(--metal-gold)}.cx-rar button.t-prism i{background:var(--metal-prism);border:1.5px solid var(--lavender)}
.cx-body{position:relative;flex:1;min-height:0}
.cx-scroll{position:absolute;inset:0;overflow-y:auto;overflow-x:hidden;padding:8px 0 24px;overscroll-behavior:contain;scrollbar-gutter:stable}
.cx-sizer{position:relative;margin:0 24px}
.cx-grid{position:absolute;inset:0 0 auto 0}
.cx-row{position:absolute;left:0;right:0;height:${CARD_H}px;display:flex;contain:layout size style}
.cx-card{position:relative;flex:none;height:${CARD_H}px;margin:0 6px;border-radius:var(--r-lg);display:flex;flex-direction:column;align-items:center;gap:4px;padding:8px 8px 0;
  background:var(--surface-1);border:1px solid var(--line);contain:strict;transition:background-color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.cx-card:hover{background:var(--surface-2);border-color:var(--line-strong)}
.cx-card .bdg{width:64px;height:64px;flex:none;display:block}
.cx-card .bdg svg{display:block}
.cx-card b{font-size:var(--fs-md);font-weight:var(--fw-semibold);text-align:center;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;max-width:100%;word-break:break-word}
.cx-card.lock b{color:var(--text-2);font-weight:var(--fw-medium)}
.cx-m{flex:none;margin-top:auto;margin-bottom:8px;height:12px;display:flex;align-items:center;gap:4px;font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.cx-m svg{display:block;flex:none}
.cx-card.sk{background-image:repeating-linear-gradient(90deg,color-mix(in srgb,var(--lace) 4%,transparent) 0 1px,transparent 1px 4px),
  repeating-linear-gradient(0deg,color-mix(in srgb,var(--lace) 4%,transparent) 0 1px,transparent 1px 4px);visibility:hidden}
.cx-card.sk::before{content:"";width:64px;height:64px;border-radius:var(--r-pill);border:1.5px dashed var(--line-strong)}
.cx-card.sk::after{content:"";width:60%;height:10px;border-radius:var(--r-sm);background:var(--line)}
.cx-busy .cx-card.sk{visibility:visible}
.cxp button:focus-visible,.cxp select:focus-visible,.cx-card:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.cx-msg{position:absolute;left:24px;right:24px;top:40px;display:none;flex-direction:column;align-items:center;gap:12px;text-align:center;color:var(--text-2);font-size:var(--fs-lg)}
.cx-msg.on{display:flex}
.cx-msg p{max-width:36em}   /* 不用 --chalk-font：粉笔字子集（wenkai-subset）只有几百个字，这几句会一半粉笔字一半黑体 */
.cx-msg svg{width:96px;height:96px}
.cx-btn{height:32px;padding:0 16px;border-radius:var(--r-md);border:1px solid var(--gwen);color:var(--text);font-size:var(--fs-md);white-space:nowrap;transition:background-color var(--d-fast) var(--ease-out)}
.cx-btn:hover{background:var(--surface-2)}
.cx-foot{display:flex;align-items:center;justify-content:center;gap:12px;min-height:32px;margin:8px 30px 0;font-size:var(--fs-sm);color:var(--muted);text-align:center}
@media (max-width:1099.98px){.cx-head{gap:12px}.cx-got b{font-size:var(--fs-3xl)}}
`;

// 空状态插画：样板纸网格上一枚粉笔画的海克斯晶片（族 kiwi_aug 的占位字形，没有金属 = 还没收集）
function emptyArt() {
  const g = W.BADGE && BADGE.glyphId ? BADGE.glyphId('kiwi_aug') : null;
  return '<svg viewBox="0 0 96 96" aria-hidden="true"><defs><pattern id="cx-grid" width="12" height="12" patternUnits="userSpaceOnUse"><path d="M12 0H0V12" fill="none" stroke="var(--gwen)" stroke-opacity=".14" stroke-width=".8"/></pattern></defs>'
    + '<rect x="4" y="4" width="88" height="88" rx="10" fill="url(#cx-grid)"/><circle cx="48" cy="48" r="30" fill="none" stroke="var(--chalk)" stroke-width="1.8" stroke-dasharray="5 4" stroke-linecap="round"/>'
    + (g ? `<use href="#${g}" x="31" y="31" width="34" height="34" style="color:var(--chalk)" opacity=".75"/>` : '') + '</svg>';
}
// 进度（静止）：已完成 = --gwen 实线，未完成 = 粉笔虚线，当前位置停一个针头（词汇表"进度"；和成就卡同一画法）
function progSvg(k, w) {
  const x = Math.max(0, Math.min(1, k)) * (w - 12) + 2;
  return `<svg width="${w}" height="12" viewBox="0 0 ${w} 12" aria-hidden="true"><line x1="2" y1="6" x2="${w - 2}" y2="6" stroke="var(--chalk)" stroke-width="1.2" stroke-dasharray="3 2.4"/>`
    + `<line x1="2" y1="6" x2="${x.toFixed(1)}" y2="6" stroke="var(--gwen)" stroke-width="2"/>`
    + `<g transform="translate(${x.toFixed(1)} 6)"><path d="M10 0L7 -.9L-1 -1Q-2.4 -1 -2.4 0Q-2.4 1 -1 1L7 .9Z" fill="var(--silver)"/><circle cx="10" r=".8" fill="var(--mist)"/></g></svg>`;
}

// ---------------------------------------------------------------- 状态
const S = {
  open: false, hold: false, season: null, rarity: '', items: [], total: 0, done: false, data: null, err: null, moreErr: null,
  gen: 0, pend: 0, cols: 1, cellW: COLW, focus: 0, levels: [5, 25, 100],
};
let host = null, root = null, els = {}, opener = null, job = null;

// ---------------------------------------------------------------- 官方图标：只从本机读；没有 / 404 → 占位字形。每个 id 只试一次
const ICON = new Map();                     // id → 1 能用 / -1 不能用 / Promise 正在试
function probeIcon(id) {
  if (ICON.has(id)) return;
  const im = new Image();
  ICON.set(id, new Promise(res => {
    im.onload = () => { ICON.set(id, 1); res(1); };
    im.onerror = () => { ICON.set(id, -1); res(-1); repaintId(id); };   // 404：这张卡换成占位字形
  }));
  im.src = iconUrl(id);
}
const hasIcon = o => !!o.icon && ICON.get(o.id) !== -1;
function repaintId(id) {
  if (!S.open) return;
  els.grid.querySelectorAll('.cx-card[data-i]').forEach(c => { const o = S.items[+c.dataset.i]; if (o && o.id === id) { c._key = ''; fillCell(c, +c.dataset.i); } });
}

// ---------------------------------------------------------------- 骨架
function build() {
  if (!document.getElementById('cx-css')) { const st = h('style'); st.id = 'cx-css'; st.textContent = CSS; document.head.append(st); }
  root = h('section', 'cxp'); root.id = 'cx';
  root.setAttribute('role', 'region'); root.setAttribute('aria-labelledby', 'cx-h');
  root.innerHTML = `
<div class="cx-head">
  <button class="cx-back" type="button"></button>
  <div class="cx-tt"><h2 id="cx-h"></h2><small></small></div>
  <div class="cx-got" aria-live="polite"></div>
</div>
<div class="cx-lace" aria-hidden="true"></div>
<div class="cx-bar">
  <label class="cx-season"><span></span><select></select><output hidden></output></label>
  <div class="cx-rar" role="radiogroup"></div>
</div>
<div class="cx-body">
  <div class="cx-scroll">
    <div class="cx-sizer"><div class="cx-grid" role="list"></div></div>
    <div class="cx-foot" hidden></div>
  </div>
  <div class="cx-msg" role="status"></div>
</div>`;
  const q = s => root.querySelector(s);
  els = {back: q('.cx-back'), h2: q('#cx-h'), sub: q('.cx-tt small'), got: q('.cx-got'), season: q('.cx-season'), seasonL: q('.cx-season span'),
    sel: q('.cx-season select'), one: q('.cx-season output'), rar: q('.cx-rar'), body: q('.cx-body'), scroll: q('.cx-scroll'), sizer: q('.cx-sizer'),
    grid: q('.cx-grid'), foot: q('.cx-foot'), msg: q('.cx-msg')};
  for (const r of ['', ...TIERS]) {
    const b = h('button', r ? 't-' + r : 'all'); b.type = 'button'; b.dataset.r = r; b.setAttribute('role', 'radio');
    b.onclick = () => setRarity(r);
    els.rar.append(b);
  }
  els.rar.addEventListener('keydown', e => {                       // 单选组：方向键在四个之间移动并选中
    const k = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
    if (!k || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault(); e.stopPropagation();
    const bs = [...els.rar.children], i = (bs.indexOf(document.activeElement) + k + bs.length) % bs.length;
    bs[i].focus(); setRarity(bs[i].dataset.r);
  });
  els.back.onclick = () => close();
  els.sel.onchange = () => setSeason(els.sel.value);
  els.scroll.addEventListener('scroll', () => vrender(), {passive: true});
  els.grid.addEventListener('keydown', gridKey);
  els.grid.addEventListener('focusin', e => { const c = e.target.closest('.cx-card[data-i]'); if (c) S.focus = +c.dataset.i; });
  addEventListener('resize', () => { if (S.open) { layout(); vrender(); } });
  document.addEventListener('i18n:applied', () => { if (S.open) { labels(); renderHead(); cells.forEach(c => (c._key = '')); vrender(); renderFoot(); } });
  host.append(root);
}
function labels() {
  els.h2.textContent = t('cx_title');
  const L = S.levels;
  els.sub.textContent = t('cx_sub', {a: num(L[0]), b: num(L[1]), c: num(L[2])});
  els.back.textContent = '‹ ' + t('sw_title'); els.back.setAttribute('aria-label', t('cx_back'));
  els.seasonL.textContent = t('cx_season');
  els.rar.setAttribute('aria-label', t('cx_rar_label'));
  els.grid.setAttribute('aria-label', t('cx_title'));
}
// 页头：只有「已收集 N」（PM：不显示表里的总数）；稀有度按钮上的数字也是该稀有度的已收集数
function renderHead() {
  const d = S.data;
  els.got.textContent = '';
  if (d) {
    const parts = t('cx_got', {n: '\u0000'}).split('\u0000');
    els.got.append(parts[0] || '', h('b', null, num(d.collected || 0)), parts[1] || '');
    els.got.setAttribute('aria-label', t('cx_got', {n: num(d.collected || 0)}));
  }
  const seasons = (d && d.seasons) || [];
  els.season.hidden = !seasons.length;
  const many = seasons.length > 1;
  els.sel.hidden = !many; els.one.hidden = many;
  if (many) {
    els.sel.textContent = '';
    for (const s of seasons) { const o = h('option', null, t('cx_season_n', {s: s.label || s.key})); o.value = s.key; els.sel.append(o); }
    els.sel.value = S.season || '';
  } else if (seasons.length) els.one.textContent = t('cx_season_n', {s: seasons[0].label || seasons[0].key});
  els.rar.hidden = !seasons.length;
  els.rar.querySelectorAll('button').forEach(b => {
    const r = b.dataset.r, on = r === S.rarity;
    b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1;
    b.textContent = '';
    if (!r) { b.textContent = t('cx_rar_all'); b.removeAttribute('aria-label'); return; }
    const n = d && d.counts && d.counts[r] ? d.counts[r][0] || 0 : 0;
    b.append(h('i'), document.createTextNode(tierName(r)), h('em', null, num(n)));
    b.setAttribute('aria-label', `${tierName(r)} · ${t('cx_got', {n: num(n)})}`);
  });
}

// ---------------------------------------------------------------- 加载（每批 60；gen = 当前这组筛选的序号，旧响应丢掉）
let busyTimer = 0;
function setBusy(on) {
  clearTimeout(busyTimer);
  if (on) busyTimer = setTimeout(() => els.body.classList.add('cx-busy'), D('doherty') || 400);   // < 400ms 不出骨架（Doherty）
  else els.body.classList.remove('cx-busy');
}
// 返回本批数据；null = 过时（筛选已经变了）或不用取；{error} = 读取失败（由调用方决定怎么显示）
async function load(reset) {
  if (reset) { S.gen++; S.items = []; S.total = 0; S.done = false; S.err = null; S.moreErr = null; S.pend = 0; }
  const gen = S.gen;
  if (S.pend === gen || S.done) return null;
  S.pend = gen;
  const off = S.items.length;
  setBusy(true);
  let d;
  try { d = await callApi('aug_codex', {season: S.season, rarity: S.rarity || null, offset: off, limit: BATCH}); }
  catch (e) { if (gen !== S.gen) return null; S.pend = 0; setBusy(false); return {error: e || new Error('error')}; }
  if (gen !== S.gen) return null;
  S.pend = 0; setBusy(false);
  S.data = d; S.season = d.season || S.season;
  if (Array.isArray(d.levels) && d.levels.length === 3) S.levels = d.levels;
  const items = d.items || [];
  const at = Number.isFinite(+d.offset) ? +d.offset : off;
  items.forEach((it, i) => { S.items[at + i] = it; });
  S.total = +d.total || 0;
  S.done = !items.length || S.items.length >= S.total;
  return d;
}
// 第一批到了（或失败了）之后整页画一遍
function render(d) {
  if (d && d.error) S.err = d.error;
  labels(); renderHead(); layout(true); vrender(); renderFoot();
  if (S.err) showError(S.err); else emptyCheck();
}
function more() {
  if (S.done || S.pend || S.err || S.moreErr || S.hold) return;
  load(false).then(d => {
    if (!d || !S.open) return;
    if (d.error) S.moreErr = d.error;
    layout(); vrender(); renderFoot();
  });
}
function emptyCheck() {
  if (S.items.length) return showMsg(null);
  if (S.rarity && S.data && (S.data.seasons || []).length)
    return showMsg(t('cx_empty_rar', {r: tierName(S.rarity)}), emptyArt(), [t('cx_show_all'), () => setRarity('')]);
  showMsg(t('cx_empty'), emptyArt(), [t('cx_back'), () => close()]);
}
function showMsg(text, art, btn) {
  els.msg.textContent = '';
  els.msg.classList.toggle('on', !!text);
  if (!text) return;
  if (art) els.msg.insertAdjacentHTML('beforeend', art);
  els.msg.append(h('p', null, text));
  if (btn) { const b = h('button', 'cx-btn', btn[0]); b.type = 'button'; b.onclick = btn[1]; els.msg.append(b); }
}
function showError(e) {
  showMsg(t('cx_err'), null, [t('sw_retry'), () => swap(() => {})]);
  const p = els.msg.querySelector('p'); if (p) p.title = (e && (e.message || e.code)) || '';
}
function renderFoot() {
  const f = els.foot; f.textContent = '';
  if (S.moreErr) {
    f.append(h('span', null, t('cx_err_more')));
    const b = h('button', 'cx-btn', t('sw_retry')); b.type = 'button';
    b.onclick = () => { S.moreErr = null; renderFoot(); layout(); more(); };
    f.append(b);
  } else if (S.done && S.data && S.data.unknown > 0 && S.items.length) f.append(h('span', null, t('cx_unknown', {n: num(S.data.unknown)})));
  f.hidden = !f.childNodes.length;
}

// ---------------------------------------------------------------- 虚拟网格
const rows = new Map(), free = [], cells = [];
let baseTop = 0;
// 没取完 = 末尾多一行骨架（第一批之前两行；> 400ms 才露出来）
const nrows = () => Math.ceil(S.items.length / S.cols) + (S.done || S.err || S.moreErr ? 0 : S.items.length ? 1 : 2);
function layout(force) {
  baseTop = els.sizer.offsetTop;
  const w = els.sizer.clientWidth || (els.scroll.clientWidth - GUTTER), cols = Math.max(1, Math.floor((els.scroll.clientWidth - GUTTER) / COLW));
  const changed = cols !== S.cols || Math.floor(w / cols) !== S.cellW;
  S.cols = cols; S.cellW = Math.floor(w / cols);
  els.sizer.style.height = nrows() * ROW + 'px';
  if (force || changed) for (const [r, el] of rows) { el.remove(); rows.delete(r); free.push(el); }
  if (changed) cells.forEach(c => (c._key = ''));
}
function vrender() {
  if (!S.open || !root || S.hold) return;
  const cols = S.cols, n = nrows(), st = Math.max(0, els.scroll.scrollTop - baseTop), vh = els.scroll.clientHeight;
  if (els.sizer.style.height !== n * ROW + 'px') els.sizer.style.height = n * ROW + 'px';
  const top = Math.max(0, Math.floor(st / ROW) - 2), bot = Math.min(n - 1, Math.ceil((st + vh) / ROW) + 2);
  const keep = new Set();
  for (let r = top; r <= bot; r++) keep.add(r);
  const fr = Math.floor(S.focus / cols);
  if (root.contains(document.activeElement) && document.activeElement.closest('.cx-card[data-i]') && fr < n) keep.add(fr);   // 焦点卡离开可视区不回收
  for (const [r, el] of rows) if (!keep.has(r)) { rows.delete(r); free.push(el); el.remove(); }
  for (const r of [...keep].sort((a, b) => a - b)) placeRow(r);
  // 可视区底边离已取到的末尾不到半屏：取下一批（"滚到底触发"，留半屏余量不让人看到骨架；首屏不满时会连着取，直到铺满）
  if (st + vh >= Math.ceil(S.items.length / cols) * ROW - vh / 2) more();
}
function placeRow(r) {
  const cols = S.cols;
  let el = rows.get(r);
  if (!el) { el = free.pop() || h('div', 'cx-row'); rows.set(r, el); el._r = -1; els.grid.append(el); }
  if (el._r !== r) { el.style.transform = `translateY(${r * ROW}px)`; el._r = r; }
  const last = Math.ceil(S.items.length / cols);
  const n = r < last ? Math.min(cols, S.items.length - r * cols) : cols;     // 骨架行：整行
  while (el.children.length < n) el.append(newCell());
  while (el.children.length > n) el.lastChild.remove();
  for (let c = 0; c < n; c++) fillCell(el.children[c], r * cols + c);
}
function newCell() {
  const c = h('div', 'cx-card'); c.setAttribute('role', 'listitem'); c.tabIndex = -1;
  c._b = h('span', 'bdg'); c._n = h('b'); c._m = h('div', 'cx-m'); c._m.setAttribute('aria-hidden', 'true');
  c.append(c._b, c._n, c._m); cells.push(c); return c;
}
function cellLabel(o) {
  const lv = +o.level || 0, parts = [o.name, tierName(o.rarity), lv ? t('badge_level', {n: ROMAN[lv]}) : t('cx_locked'), t('cx_picks', {n: num(o.n)})];
  if (o.w) parts.push(t('cx_wins', {n: num(o.w)}));
  parts.push(o.next ? t('cx_next', {n: num(o.next - o.n), lv: ROMAN[Math.min(3, lv + 1)]}) : t('cx_max'));
  return parts.join(' · ');
}
function fillCell(c, i) {
  const o = S.items[i];
  c.style.width = (S.cellW - 12) + 'px';
  if (!o) {
    if (c._key !== 'sk') { c._key = 'sk'; c.className = 'cx-card sk'; c.removeAttribute('data-i'); c.tabIndex = -1; c._b.textContent = ''; c._n.textContent = ''; c._m.textContent = '';
      c.setAttribute('aria-hidden', 'true'); c.removeAttribute('aria-label'); c.removeAttribute('title'); }
    return;
  }
  c.dataset.i = i; c.tabIndex = i === S.focus ? 0 : -1;
  if (o.icon) probeIcon(o.id);
  const img = hasIcon(o), lv = Math.max(0, Math.min(3, +o.level || 0));
  const key = `${o.id}|${lv}|${o.n}|${o.w}|${img}|${lang()}`;
  if (c._key === key) return;
  c._key = key;
  c.removeAttribute('aria-hidden');
  c.className = 'cx-card' + (lv ? '' : ' lock');
  const b = {rarity: TIERS.includes(o.rarity) ? o.rarity : 'silver', state: lv ? 'unlocked' : 'locked', family: 'kiwi_aug', cat: 'a_games', size: 64};
  if (lv) b.level = lv;
  if (img) b.img = iconUrl(o.id);
  c._b.className = `bdg t-${b.rarity} st-${b.state}` + (img ? ' img' : '');
  c._b.replaceChildren(badgeNode(b));
  c._n.textContent = o.name || '';
  c._m.innerHTML = o.next ? progSvg(Math.min(1, (o.n || 0) / o.next), 40) : '';
  c._m.append(t('cx_picks', {n: num(o.n)}));
  c.setAttribute('aria-label', cellLabel(o));
  c.title = cellLabel(o);
}
const tpl = new Map();                      // 同一外观的徽章只解析一次 SVG，之后 cloneNode（滚动时比 innerHTML 快 3–4 倍）
function badgeNode(b) {
  const k = `${b.rarity}|${b.state}|${b.level || 0}|${b.img || ''}`;
  let n = tpl.get(k);
  if (!n) {
    const w = document.createElement('span'); w.innerHTML = BADGE.svg(b); n = w.firstChild;
    tpl.set(k, n); if (tpl.size > CACHE_MAX) tpl.delete(tpl.keys().next().value);
  }
  return n.cloneNode(true);
}
function cellEl(i) { return els.grid.querySelector(`.cx-card[data-i="${i}"]`); }
function focusCell(i) {
  if (!S.items.length) return;
  i = Math.max(0, Math.min(S.items.length - 1, i));
  const prev = cellEl(S.focus); if (prev) prev.tabIndex = -1;
  S.focus = i;
  const r = Math.floor(i / S.cols), st = els.scroll.scrollTop - baseTop, vh = els.scroll.clientHeight;
  if (r * ROW < st) els.scroll.scrollTop = baseTop + r * ROW;
  else if ((r + 1) * ROW > st + vh) els.scroll.scrollTop = baseTop + (r + 1) * ROW - vh + 8;
  vrender();
  const c = cellEl(i); if (c) { c.tabIndex = 0; c.focus({preventScroll: true}); }
}
function gridKey(e) {
  if (e.altKey || e.ctrlKey || e.metaKey) return;
  const c = S.cols, mv = {ArrowRight: 1, ArrowLeft: -1, ArrowDown: c, ArrowUp: -c, PageDown: c * 4, PageUp: -c * 4}[e.key];
  if (mv != null) { e.preventDefault(); focusCell(S.focus + mv); return; }
  if (e.key === 'Home') { e.preventDefault(); focusCell(0); return; }
  if (e.key === 'End') { e.preventDefault(); focusCell(S.items.length - 1); }
}

// ---------------------------------------------------------------- 动效（先退后进；job 可被打断：新的过渡先把旧的跳到终态）
function finishJob() { if (job) { const j = job; job = null; j.fin(); } }
function runJob(anims, total, fin) {
  finishJob();
  const j = {anims, done: false, fin: () => { if (j.done) return; j.done = true; anims.forEach(a => a.cancel()); fin(); }};
  job = j;
  wait(total).then(() => { if (job === j) { job = null; j.fin(); } });
}
const swKids = () => (host ? [...host.children].filter(e => e !== root) : []);
function enterPage() {
  const lv = lvl(), kids = swKids();
  if (lv === 'off') { finishJob(); host.classList.add('cx-on'); return; }
  const ex = D('exitPage'), dl = D('enterPageDelay'), en = lv === 'full' ? D('enterPage') : D('lite');
  const anims = kids.map(k => k.animate([{opacity: 1}, {opacity: 0}], {duration: ex, easing: EC('out'), fill: 'forwards'}));
  anims.push(root.animate(lv === 'full' ? [{opacity: 0, transform: 'translateY(12px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: en, delay: dl, easing: EC('out'), fill: 'backwards'}));
  runJob(anims, dl + en, () => host.classList.add('cx-on'));
}
function leavePage(done) {
  const lv = lvl(), kids = swKids();
  host.classList.remove('cx-on');
  if (lv === 'off') { finishJob(); done(); return; }
  const ex = D('exitPage'), dl = D('enterPageDelay'), en = lv === 'full' ? D('enterPage') : D('lite');
  const anims = [root.animate([{opacity: 1}, {opacity: 0}], {duration: ex, easing: EC('out'), fill: 'forwards'})];
  kids.forEach(k => anims.push(k.animate(lv === 'full' ? [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: en, delay: dl, easing: EC('out'), fill: 'backwards'})));
  runJob(anims, dl + en, done);
}
// 首屏卡片入场：前 10 张逐张晚 --stagger-card（只 opacity + 4px），跟在页面进入之后
function cardsIn(delay) {
  if (lvl() !== 'full') return;
  const cs = [...els.grid.querySelectorAll('.cx-card[data-i]')].sort((a, b) => a.dataset.i - b.dataset.i).slice(0, CARD_IN);
  cs.forEach((c, k) => c.animate([{opacity: 0, transform: 'translateY(4px)'}, {opacity: 1, transform: 'none'}],
    {duration: D('enterPage'), delay: delay + k * D('staggerCard'), easing: EC('out'), fill: 'backwards'}));
}
// 换赛季 / 稀有度：列表先退（--d-exit-page），新数据到了而且退出走完 3/4 以上（--d-enter-page-delay）才进
let swapTok = 0;
async function swap(mut) {
  const tok = ++swapTok, lv = lvl();
  mut(); renderHead();                                             // 选中状态立刻变；列表和数字等新数据
  S.hold = true;                                                   // 退出期间不重画列表（旧内容整块淡出）
  els.body.getAnimations().forEach(a => a.cancel());
  const out = lv === 'off' ? null : els.body.animate([{opacity: 1}, {opacity: 0}], {duration: D('exitPage'), easing: EC('out'), fill: 'forwards'});
  const [d] = await Promise.all([load(true), lv === 'off' ? null : wait(D('enterPageDelay'))]);
  if (tok !== swapTok || !S.open) return;
  S.hold = false;
  els.scroll.scrollTop = 0; S.focus = 0;
  render(d);
  if (out) out.cancel();
  if (lv === 'off') return;
  els.body.animate(lv === 'full' ? [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: lv === 'full' ? D('enterPage') : D('lite'), easing: EC('out'), fill: 'backwards'});
}
function setRarity(r) { if (r === S.rarity) return; swap(() => { S.rarity = r; }); }
function setSeason(k) { if (k === S.season) return; swap(() => { S.season = k; }); }

// ---------------------------------------------------------------- 打开 / 关闭
async function open(opts = {}) {
  if (!W.SW || !W.BADGE) return;
  if (!SW.isOpen()) await SW.open();
  if (S.open || !SW.isOpen()) return;
  host = SW.root();
  if (!root || !root.isConnected) build();
  opener = opts.from || document.activeElement;
  S.open = true; S.hold = false; S.focus = 0; swapTok++;
  if (opts.season) S.season = opts.season;
  root.classList.add('on');
  els.body.getAnimations().forEach(a => a.cancel());
  els.scroll.scrollTop = 0;
  const p = load(true);                                            // 先占住这一批（同步记下 pend），再画骨架：骨架行不会再触发取数
  labels(); renderHead(); showMsg(null); layout(true); vrender();
  enterPage();
  els.back.focus({preventScroll: true});
  document.dispatchEvent(new CustomEvent('cx:change', {detail: {open: true}}));
  const d = await p;
  if (!S.open || !d) return;
  render(d);
  if (!d.error) cardsIn(job ? D('enterPageDelay') : 0);
}
function close(opts = {}) {
  if (!S.open) return;
  S.open = false; S.gen++; swapTok++;
  setBusy(false);
  const fin = () => {
    if (S.open) return;
    root.classList.remove('on'); root.getAnimations().forEach(a => a.cancel());
    for (const [r, el] of rows) { el.remove(); rows.delete(r); free.push(el); }
  };
  if (opts.instant) { finishJob(); host.classList.remove('cx-on'); swKids().forEach(k => k.getAnimations().forEach(a => a.cancel())); fin(); }
  else leavePage(fin);
  if (!opts.instant) {
    const back = [opener].find(x => x && x.isConnected && host.contains(x) && !root.contains(x));
    if (back) back.focus({preventScroll: true});
  }
  document.dispatchEvent(new CustomEvent('cx:change', {detail: {open: false}}));
}
W.CODEX = {open, close, isOpen: () => S.open, layer: () => (S.open ? root : null), state: S,
  domCards: () => (root ? root.querySelectorAll('.cx-card').length : 0)};
}
