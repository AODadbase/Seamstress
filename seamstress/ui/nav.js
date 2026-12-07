// E.13 主屏切换：配乐 ⇄ 组排（U3）。圣洁剪沿接缝剪布（分镜 8.1 / 8.2，几何模型 = u0/src/r3.5/gwen35.py 的 state()）。
// 只用 token（MO.D / MO.E / MO.EC）；全部动效接 motion.js 的共享时钟（__moAdv 可冻结、逐帧推进）；只动 transform / opacity / 线段端点。
// 四种方式：拖动（跟手）/ 触控板横扫 / 快捷键 / 切换器与接缝把手。键盘一律不出剪刀。
{
// Amendment 8d：格温剪刀 r3.5（按 Riot 粉丝作品政策登记）。许可被撤销时只改这一行，换回 r3.3 原创后备：
//   const NAV_SHEARS = 'assets/shears/hallowed-shears-r33.svg';
const NAV_SHEARS = 'assets/shears/gwen-scissors-r35.svg';

const MO = window.MO, D = MO.D, E = MO.E;
const NS = 'http://www.w3.org/2000/svg';
const $ = s => document.querySelector(s);
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const lvl = () => (MO.level ? MO.level() : 'off');
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;
const seg = (t, a, b, e = E.lin) => t <= a ? 0 : t >= b ? 1 : e((t - a) / (b - a));
const tr = (k, v) => (typeof t === 'function' ? t(k, v) : k);

const screens = $('#screens'), track = $('#track'), probe = $('.shears-probe'), live = $('#nav-live');
if (!screens || !track) throw new Error('nav.js: #screens / #track missing');
const PAGES = ['music', 'party'];
const scr = {music: $('#scr-music'), party: $('#scr-party')};
const tabs = {music: $('#tab-music'), party: $('#tab-party')};
const patch = $('#navsw .patch');
const handleOf = p => scr[p].querySelector('.seam-handle');
const layer = () => document.querySelector('.mo-layer');

// ---------- 剪刀素材（一个文件三档：lod1 完整 / lod0 ≤ 100px 简化 / small 24px） ----------
let SH = null;
fetch(NAV_SHEARS).then(r => r.ok ? r.text() : Promise.reject(r.status)).then(txt => {
  const doc = new DOMParser().parseFromString(txt, 'image/svg+xml'), root = doc.documentElement;
  const holder = sv('svg', {width: 0, height: 0, 'aria-hidden': 'true', style: 'position:absolute;width:0;height:0;overflow:hidden'});
  holder.append(document.importNode(root.querySelector('defs'), true));
  document.body.append(holder);
  const pre = root.dataset.ver === 'r33' ? 'sh33-' : 'sh35-';
  SH = {ver: root.dataset.ver, bl: +root.dataset.bl, bowtop: +root.dataset.bowtop,
        lod1: holder.querySelector('#' + pre + 'lod1'), lod0: holder.querySelector('#' + pre + 'lod0'), small: holder.querySelector('#' + pre + 'small')};
  // 量一次真实轮廓（支点为原点，素材单位）：左右最宽、刃尖最低、蝴蝶结最高，覆盖 0–30° 张角。几何验收"包围盒离视口边 ≥ 12px""刃尖 ≤ 底 − 2"按它算
  const m = sv('svg', {width: 10, height: 10, style: 'position:absolute;left:-9999px;top:0;visibility:hidden'}, document.body);
  const n = shearsNode('big', 200); m.append(n.g);
  const ext = {l: 0, r: 0, t: SH.bowtop, b: SH.bl};
  for (const th of [0, 10, 20, 30]) {
    setOpen(n, th); const b = n.g.getBBox();
    ext.l = Math.max(ext.l, -b.x); ext.r = Math.max(ext.r, b.x + b.width); ext.t = Math.max(ext.t, -b.y);
    if (th === 0) ext.b = Math.max(ext.b, b.y + b.height);        // 到底时是合拢的：只看 0° 的刃尖
  }
  m.remove(); SH.ext = ext;
}).catch(() => { SH = null; });                    // 素材读不到：转场照常（切口、蕾丝、轨道），只是没有剪刀
const shearsNode = (kind, px) => {
  const src = kind === 'small' ? SH.small : (px <= 100 ? SH.lod0 : SH.lod1);   // gate U1 第 9 条：≤ 100px 用简化版
  const g = src.cloneNode(true); g.removeAttribute('id');
  return {g, rots: [...g.querySelectorAll('.rot')], pivot: g.querySelector('.pivot')};
};
const setOpen = (sh, th, rs = 1) => {      // 两半各绕支点转（r3.5：大环半边 30%、C 环半边 70%，同游戏模型）
  for (const r of sh.rots) r.setAttribute('transform', `rotate(${(th * +r.dataset.k).toFixed(2)})${r.dataset.post ? ' ' + r.dataset.post : ''}`);
  if (sh.pivot) sh.pivot.setAttribute('transform', `scale(${rs.toFixed(3)})`);
};

// ---------- 状态 ----------
const NAV = window.NAV = {page: 'music', block: false};
let job = null, switchedOnce = false;
const recent = [];                                  // 最近几次切换的时刻（MO.now），"10 秒内第 3 次起降档"
NAV.busy = () => !!job;

// ---------- 几何：分镜 8.1 的模型，量的是 #screens（顶栏下缘 → 底栏上缘） ----------
// 时间轴全部由 token 推出（分镜 0.3）：
const TL = () => ({
  appear: D.stagger * .8,                 // 32ms：剪刀出现（比下剪早 1/5 个 --stagger）
  desc0: D.stagger,                       // 40ms：开始下剪（Amendment 7 / gate U0 第 2 条）
  snipEnd: D.stagger + 3 * D.snip,        // 220ms：3 短剪（每次 --d-snip：合 60% / 开 40%）
  desc1: D.stagger + D.cut,               // 300ms：末剪 --d-instant 合拢 = 刃尖到底
  fade1: D.stagger + D.cut + D.fold,      // 420ms：剪刀淡出完
  track0: D.seam - D.track,               // 240ms：轨道主段起点（--d-track --ease-sew 到 600）
  laceOut: D.seam - D.fold,               // 480ms：蕾丝淡出、新屏把手缝入
  end: D.seam,                            // 600ms
});
const TRAP = .4 * D.snip / D.cut;         // 梯形速度的加 / 减速段占比（24 / 260）：峰值 = 平均 × 1.10（N1）
const trap = u => { const r = TRAP, vm = 1 / (1 - r); if (u <= 0) return 0; if (u >= 1) return 1;
  return u < r ? vm * u * u / (2 * r) : u > 1 - r ? 1 - vm * (1 - u) ** 2 / (2 * r) : vm * (r / 2 + (u - r)); };
const hdr = document.querySelector('header'), ftr = document.querySelector('footer');
// 顶栏下缘、底栏上缘的蕾丝花边（header::after 挂出 14px、footer::before 挂出 10px）属于栏，不属于布：剪刀和切口都在两道花边之间
function laceBottom() {
  if (!hdr) return 0;
  const a = getComputedStyle(hdr, '::after'), b = hdr.getBoundingClientRect().bottom;
  return a.position === 'absolute' && a.content !== 'none' ? b - (parseFloat(a.bottom) || 0) : b;
}
function laceTop() {
  if (!ftr) return Infinity;
  const a = getComputedStyle(ftr, '::before'), t = ftr.getBoundingClientRect().top;
  return a.position === 'absolute' && a.content !== 'none' ? t + (parseFloat(a.top) || 0) : t;
}
function geo() {
  const r = screens.getBoundingClientRect(), pr = probe.getBoundingClientRect();
  const sh = pr.height, bl = SH ? SH.bl : 26.47, bt = SH ? SH.bowtop : 31.81, ext = SH && SH.ext ? SH.ext : {l: 0, r: 0, t: bt, b: bl};
  const SC = sh / (bl + bt), T = Math.max(r.top, laceBottom()), B = Math.min(r.bottom, laceTop()), H = B - T;
  const peek = Math.max(pr.width, Math.max(ext.l, ext.r) * SC + 12.5);   // --seam-peek，但保证剪刀包围盒离视口边 ≥ 12px（右手剪不镜像，反向更紧）
  return {L: r.left, T0: r.top, B0: r.bottom, T, W: r.width, H, B, sh, SC, peek, creep: peek + 12, bl, bt,
          Y0: T + ext.t * SC + 2, YEND: B - 2 - ext.b * SC,
          vmax: 2.45 * H / 556};          // 切口前沿限速（px/ms）：556 高的布 2.45，单帧 ≤ 身长 50%（N1 / N6）
}
const dcross = (g, th) => 4 + (g.bl * g.SC - 4) * (1 - th / 30);        // 刃交点在支点下方多远（张角 30° → 4px，合拢 → 刃尖）
function theta(t, T) {                    // 张角（度）：0–40 预备 4→30；3 短剪 30→10→30；末剪 30→0
  if (t < T.desc0) return 4 + 26 * seg(t, 0, T.desc0, E.out);
  if (t < T.snipEnd) { const ph = (t - T.desc0) % D.snip, c = .6 * D.snip;
    return ph < c ? 30 - 20 * seg(ph, 0, c, E.out) : 10 + 20 * seg(ph, c, D.snip, E.out); }
  if (t < T.desc1) return 30 * (1 - seg(t, T.snipEnd, T.desc1, E.sew));
  return 0;
}
const closing = (t, T) => (t >= T.desc0 && t < T.snipEnd && (t - T.desc0) % D.snip < .6 * D.snip) || (t >= T.snipEnd && t <= T.desc1);
function boundary(t, T, g) {              // 接缝从起点走了多远：拉布（--d-anticip）→ 匀速蹭 12px → 主段 --d-track --ease-sew
  return g.peek * seg(t, 0, D.anticip, E.out) + (g.creep - g.peek) * seg(t, D.anticip, T.track0) + (g.W - g.creep) * seg(t, T.track0, T.end, E.sew);
}
// 切口只在刃合拢经过之后打开（N2），前沿限速（N1 / N6）：逐 0.5ms 预算一张表
function cutTable(g, T, py) {
  const tab = []; let mx = g.T, c = g.T;
  for (let tau = 0; tau <= T.end + D.fold; tau += .5) {
    if (closing(tau, T)) mx = Math.max(mx, py(tau) + dcross(g, theta(tau, T)));
    c = Math.min(mx, c + g.vmax * .5); tab.push(c, mx);
  }
  const at = (t, k) => tab[2 * Math.min(tab.length / 2 - 1, Math.max(0, Math.round(t * 2))) + k];
  const end = tab[tab.length - 1];         // 末剪合拢时刃尖到的地方（离底 ≥ 2px）：切口追上它，剩下藏在底栏花边后的一线一起剪断
  const f = t => { const c = at(t, 0); return t >= T.desc1 && c >= Math.min(end, g.B) - 2.5 ? g.B : Math.min(c, g.B); };
  f.raw = t => at(t, 1);                  // 合拢时刃交点到过的最低处（切口最多能到哪；验收量"切口落后"用）
  return f;
}

// ---------- 画面（.mo-layer 上的一组节点；结束即删） ----------
function lacePath(H, side) {              // 蕾丝：切口上一条头边直线 + 旧布一侧的扇贝（1x 不打孔；分镜 8.1）
  let d = 'M0 0', y = 0;
  while (y < H - .5) { const y2 = Math.min(y + 6, H); d += ` A3 3 0 0 ${side > 0 ? 1 : 0} 0 ${y2.toFixed(1)}`; y = y2; }
  return d;
}
let clipN = 0;
function stage(g, dr, kind) {
  const L = layer(), root = sv('g', {class: 'nav-cut'}, L), id = 'nav-clip-' + (++clipN);
  const cp = sv('clipPath', {id}, root); sv('rect', {x: g.L, y: g.T0, width: g.W, height: g.B0 - g.T0}, cp);
  const body = sv('g', {'clip-path': `url(#${id})`}, root);
  const allow = sv('g', {}, body);         // 切口下方仍是整块布：旧布的缝份 + 完整的 --silver 平针（N2）
  const a1 = sv('rect', {style: 'fill:var(--bg)'}, allow), a2 = sv('rect', {style: 'fill:var(--bg-deep)', opacity: .18}, allow);
  const st = sv('line', {style: 'stroke:var(--silver)', 'stroke-width': 1.5, 'stroke-dasharray': '3 2.4', 'stroke-linecap': 'round'}, allow);
  const slit = sv('rect', {width: 2, style: 'fill:var(--bg-deep)'}, body);
  const lid = 'nav-lclip-' + clipN, lcp = sv('clipPath', {id: lid}, root), lrect = sv('rect', {x: -8, y: 0, width: 16, height: 0}, lcp);
  const lace = sv('g', {}, body), laceIn = sv('g', {'clip-path': `url(#${lid})`}, lace);
  sv('path', {d: lacePath(g.H, -dr), style: 'fill:var(--lace);stroke:var(--lace)', 'fill-opacity': .22, 'stroke-opacity': .75, 'stroke-width': .8}, laceIn);
  sv('line', {x1: 0, y1: 0, x2: 0, y2: g.H, style: 'stroke:var(--lace)', 'stroke-width': 1}, laceIn);
  const needle = sv('g', {opacity: 0}, body);     // 回弹时沿切口往上缝回的针（针尖朝上）
  sv('path', {d: 'M0 0 L-1.1 18 L0 23 L1.1 18 Z', style: 'fill:var(--silver);stroke:var(--silver-lo)', 'stroke-width': .3}, needle);
  sv('ellipse', {cx: 0, cy: 19, rx: .7, ry: 2.6, style: 'fill:var(--bg-deep)'}, needle);
  let sh = null, shG = null;
  if (SH && kind) { sh = shearsNode(kind, g.sh); shG = sv('g', {opacity: 0}, root); shG.append(sh.g); }
  return {
    root, sh,
    // st：{bx（接缝，相对 #screens）、cut（切口前沿，视口 y）、allow、slitTo、lace、sx、py、th、op、rs、scale、needle}
    paint(s) {
      const x = g.L + s.bx;
      if (s.allow && s.cut < g.B) {
        const x0 = dr === 1 ? x : g.L, x1 = dr === 1 ? g.L + g.W : x;
        const ay = s.cut > g.T + .5 ? s.cut : g.T0;      // 还没下剪：缝份连蕾丝后面那一条也盖住
        for (const r of [a1, a2]) { r.setAttribute('x', x0.toFixed(2)); r.setAttribute('y', ay.toFixed(2)); r.setAttribute('width', Math.max(0, x1 - x0).toFixed(2)); r.setAttribute('height', (g.B0 - ay).toFixed(2)); }
        st.setAttribute('x1', x); st.setAttribute('x2', x); st.setAttribute('y1', (Math.max(s.cut, g.T) + 1.5).toFixed(2)); st.setAttribute('y2', g.B);
        allow.setAttribute('opacity', 1);
      } else allow.setAttribute('opacity', 0);
      const y1 = s.slitTo != null ? s.slitTo : s.cut, hh = Math.max(0, y1 - g.T);
      slit.setAttribute('x', (x - 1).toFixed(2)); slit.setAttribute('y', g.T); slit.setAttribute('height', hh.toFixed(2));
      slit.setAttribute('opacity', (s.slitOp != null ? s.slitOp : s.lace).toFixed(3));
      lace.setAttribute('transform', `translate(${(x - dr * 1.5).toFixed(2)} ${g.T})`); lace.setAttribute('opacity', s.lace.toFixed(3));
      lrect.setAttribute('height', (s.laceH != null ? s.laceH : hh).toFixed(2));
      needle.setAttribute('opacity', s.needle ? 1 : 0);
      if (s.needle) needle.setAttribute('transform', `translate(${x.toFixed(2)} ${y1.toFixed(2)})`);
      if (shG) {
        shG.setAttribute('opacity', s.op.toFixed(3));
        if (s.op > 0) { shG.setAttribute('transform', `translate(${(g.L + s.sx).toFixed(2)} ${s.py.toFixed(2)}) scale(${(s.scale || g.SC).toFixed(4)})`); setOpen(sh, s.th, s.rs || 1); }
      }
    },
    remove() { root.remove(); },
  };
}

// 切换器布片：实心布片 + 下划线，按进度 p（0 = 配乐、1 = 组排）放在两段之间
function patchAt(p) {
  if (!patch) return;
  const a = tabs.music, b = tabs.party, w0 = a.offsetWidth || 1;
  const x = lerp(a.offsetLeft, b.offsetLeft, p), w = lerp(a.offsetWidth, b.offsetWidth, p);
  patch.style.width = w0 + 'px';
  patch.style.transform = `translateX(${x.toFixed(2)}px) scaleX(${(w / w0).toFixed(4)})`;
}
const trackAt = px => { track.style.transform = `translateX(${(-px).toFixed(2)}px)`; };      // px = 轨道已走过的距离（0 = 配乐）
function settleTrack() {                  // 静止态用百分比，窗口改大小时不用重算
  track.style.transform = NAV.page === 'party' ? 'translateX(-50%)' : '';
  track.style.willChange = ''; screens.scrollLeft = 0;
  patchAt(NAV.page === 'party' ? 1 : 0);
}
function setPageAttrs(page) {
  for (const p of PAGES) {
    const on = p === page;
    scr[p].inert = !on; on ? scr[p].removeAttribute('aria-hidden') : scr[p].setAttribute('aria-hidden', 'true');
    tabs[p].setAttribute('aria-selected', on); tabs[p].tabIndex = on ? 0 : -1;
    tabs[p].title = tr('nav_tab_tip', {x: tr('nav_' + p), k: (isMac() ? '⌘' : 'Ctrl+') + (p === 'music' ? '1' : '2')});
  }
}
const isMac = () => (typeof SET !== 'undefined' && SET && SET.platform === 'darwin') || /Mac/.test(navigator.platform || '');
// 把手：旧屏的淡出、新屏的"针领路从上往下缝入 96px，最后针眼 --d-instant 出现"
function handleReset(p) {
  const h = handleOf(p); if (!h) return;
  h.style.opacity = ''; const st = h.querySelector('.st'), eye = h.querySelectorAll('.eye,.eyeh');
  st.setAttribute('y2', 108); eye.forEach(e => e.style.opacity = ''); h.querySelector('.ndl')?.remove();
}
function handleSew(p, k) {                // k：0 → 1
  const h = handleOf(p); if (!h) return;
  const svg = h.querySelector('svg'), st = h.querySelector('.st');
  let n = h.querySelector('.ndl');
  if (!n) { n = sv('g', {class: 'ndl'}, svg); sv('path', {d: 'M0 0 L-1.1 -18 L0 -23 L1.1 -18 Z', style: 'fill:var(--silver);stroke:var(--silver-lo)', 'stroke-width': .3}, n); }
  const y = 12 + 96 * E.sew(Math.min(1, k));
  st.setAttribute('y2', y.toFixed(2));
  n.setAttribute('transform', `translate(12 ${(y + 23).toFixed(2)}) rotate(180)`);   // 针尖朝下领路
  n.setAttribute('opacity', k > 0 && k < 1 ? 1 : 0);      // 缝入开始前、缝完之后都不露针
  const eo = clamp((k - (1 - D.instant / D.fold)) / (D.instant / D.fold), 0, 1);    // 最后 --d-instant 针眼出现
  h.querySelectorAll('.eye,.eyeh').forEach(e => e.style.opacity = eo);
}

// ---------- 切换 ----------
function announce(to) { if (live) live.textContent = tr('nav_switched', {x: tr('nav_' + to)}); }
function persist(to) {
  if (typeof SET !== 'undefined' && SET && SET.general) SET.general.nav_page = to;
  if (typeof api === 'function') api('settings_save', {general: {nav_page: to}}).catch(() => {});
}
function commitPage(to, how) {
  const from = NAV.page;
  NAV.page = to; switchedOnce = true;
  recent.push(MO.now()); while (recent.length > 4) recent.shift();
  setPageAttrs(to); announce(to); persist(to);
  document.dispatchEvent(new CustomEvent('nav:change', {detail: {page: to, from, how}}));
}
function focusAfter(to, opts) {
  if (opts && opts.fromTab) return;       // 切换器触发：焦点留在切换器
  const a = document.activeElement;
  if (!a || a === document.body || !document.contains(a) || a.closest('[inert]')) scr[to].focus({preventScroll: true});
  screens.scrollLeft = 0;
}
function finishJob() { if (job) { const j = job; job = null; j.finish(); } }
// 一个转场 = 共享时钟上的一个订阅者；打断时 finish() 直接跳到终态
function runJob(dur, step, done) {
  const t0 = MO.now(); let over = false;
  const j = {finish() { if (over) return; over = true; done(); }};
  job = j;
  MO.run(v => {
    if (over) return false;
    const tt = v - t0;
    step(Math.min(tt, dur));
    if (tt >= dur) { over = true; if (job === j) job = null; done(); return false; }
  });
  return j;
}
function tierFor(how) {
  const lv = lvl();
  if (lv === 'off') return 'off';
  if (how === 'key') return 'fade';                 // 快捷键（含切换器 / 把手上的 Enter、Space）：从不出剪刀
  if (lv === 'lite') return 'lite';
  const now = MO.now(), n = recent.filter(x => now - x < D.navBurst).length;
  if (n >= 2) return 'click';                       // 10 秒内第 3 次起：降到"点切换器"那一档（§3.1 高频不演戏）
  if (how === 'drag' || how === 'wheel') return 'full';
  if (how === 'click' && !switchedOnce) return 'full';   // E.13 / gate U2 → U3 条件 7：启动后第一次切换 = 完整剪刀
  return 'click';
}
NAV.go = (to, how = 'click', opts = {}) => {
  if (!PAGES.includes(to)) return;
  finishJob();
  if (to === NAV.page) return;
  const from = NAV.page, dr = to === 'party' ? 1 : -1, tier = tierFor(how);
  NAV.lastTier = tier;
  commitPage(to, how);
  if (tier === 'off' || !layer()) { settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); return; }
  if (tier === 'fade' || tier === 'lite') return fadeSwitch(from, to, tier === 'lite' ? D.lite : D.fast, opts);
  if (tier === 'click') return clickSwitch(from, to, dr, opts);
  return fullCut(from, to, dr, opts);
};

// lite / 快捷键：先出后进（分镜 8.1 lite 行；R5 / N14：任何一帧都不叠印）。总长 = --d-lite（lite）或 --d-fast（快捷键）；
// 旧屏 --d-anticip --ease-exit 退场，新屏用剩下的时间 --ease-out 进场。没有位移、没有剪刀；布片直接到位。
function fadeSwitch(from, to, total, opts) {
  const a = scr[from], b = scr[to], out = D.anticip;
  patchAt(to === 'party' ? 1 : 0);
  a.style.opacity = 1; b.style.opacity = 0;
  let swapped = false;
  const swap = () => { if (swapped) return; swapped = true; settleTrack(); };
  runJob(total, tt => {
    if (tt < out) a.style.opacity = (1 - E.exit(tt / out)).toFixed(3);
    else { swap(); a.style.opacity = ''; b.style.opacity = E.out((tt - out) / (total - out)).toFixed(3); }
  }, () => { swap(); a.style.opacity = ''; b.style.opacity = ''; handleReset(from); handleReset(to); focusAfter(to, opts); });
}

// 点切换器 / 点把手（分镜 8.2 + gate U2 → U3 条件 7）：布片 --d-slow --ease-out；轨道 --d-slow --ease-sew；
// 接缝的旧布一侧带蕾丝，最后 --d-fold 淡出；一把 ≤ 24px 的小剪刀只在接缝顶端开合一次（不下剪、没有切口线）；新把手 --d-fold 缝入。
function clickSwitch(from, to, dr, opts) {
  const g = geo(), dur = D.slow, base = from === 'party' ? g.W : 0;
  const st = stage(g, dr, 'small');
  const k24 = 1;                            // small 组本身就是 24px 高（u0 scissors_small：s = 1 → 24px）
  track.style.willChange = 'transform';
  handleSew(to, 0);
  runJob(dur, tt => {
    const k = E.sew(tt / dur), px = base + dr * g.W * k;
    trackAt(px);
    patchAt(lerp(from === 'party' ? 1 : 0, to === 'party' ? 1 : 0, E.out(tt / dur)));
    const bx = dr === 1 ? g.W - g.W * k : g.W * k;
    const lace = 1 - seg(tt, dur - D.fold, dur, E.out);
    const th = tt < D.anticip ? 30 * seg(tt, 0, D.anticip, E.out) : 30 * (1 - seg(tt, D.anticip, D.anticip + D.snip, E.sew));
    const op = Math.min(seg(tt, 0, D.anticip, E.out), 1 - seg(tt, dur - D.fold, dur, E.exit));
    st.paint({bx, cut: g.B, allow: false, slitTo: g.T, slitOp: 0, lace, laceH: g.H, sx: clamp(bx, 12, g.W - 12), py: g.T + 14, th, op, scale: k24});
    handleOf(from).style.opacity = (1 - seg(tt, 0, D.anticip, E.out)).toFixed(3);
    handleSew(to, seg(tt, dur - D.fold, dur));
  }, () => { st.remove(); settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); });
}

// 完整剪刀转场（分镜 8.1，≤ --d-seam）：拖动提交 / 触控板横扫 / 启动后第一次
function fullCut(from, to, dr, opts) {
  const g = geo(), T = TL(), base = from === 'party' ? g.W : 0;
  const py = t => g.Y0 + (g.YEND - g.Y0) * trap(seg(t, T.desc0, T.desc1));
  const cut = cutTable(g, T, py);
  const st = stage(g, dr, 'big');
  track.style.willChange = 'transform';
  handleSew(to, 0);
  NAV.lastGeo = g;
  runJob(T.end, tt => {
    const sh = boundary(tt, T, g), bx = dr === 1 ? g.W - sh : sh;
    trackAt(base + dr * sh);
    patchAt(lerp(from === 'party' ? 1 : 0, to === 'party' ? 1 : 0, seg(tt, 0, D.slow, E.out)));
    const c = cut(tt), th = theta(tt, T), y = py(tt);
    const op = tt < T.appear ? 0 : tt < T.desc1 ? seg(tt, T.appear, T.appear + D.anticip, E.out) : 1 - seg(tt, T.desc1, T.fade1, E.exit);
    const lace = tt < T.desc0 ? 0 : tt < T.laceOut ? 1 : 1 - seg(tt, T.laceOut, T.end, E.out);
    st.paint({bx, cut: c, allow: tt < T.desc1, slitTo: tt < T.desc1 ? c : g.B, lace, sx: bx, py: y, th, op,
              rs: 1 + .08 * Math.sin(Math.PI * seg(tt, T.desc1, T.desc1 + D.anticip, E.out))});   // 末剪的"咔嚓"落在铆钉上
    handleOf(from).style.opacity = (1 - seg(tt, 0, D.anticip, E.out)).toFixed(3);
    handleSew(to, seg(tt, T.laceOut, T.end));
    NAV.lastFrame = {t: tt, bx, cut: c, mx: cut.raw(tt), py: y, th, op, track: sh / g.W * 100, sx: bx};
  }, () => { st.remove(); settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); });
}

// ---------- 拖动（鼠标 / 笔 / 触摸） ----------
// 不可拖动的起点（E.13 排除表）；把手本身是按钮，但"按住把手拖"是分镜 8.2 的入口，所以单独放行
const NOSWIPE = 'button:not(.seam-handle), a, input, select, textarea, label, [contenteditable]:not([contenteditable=false]), ' +
                '[draggable=true], [role=slider], .tcard, .tslot, .imp, .drawer, header, [data-noswipe]';
NAV.NOSWIPE = NOSWIPE;
const anyOverlay = () => !!document.querySelector('.modal.on, .drawer.open');
function dragBlocked(e) {
  if (NAV.block || anyOverlay()) return true;                 // 模态 / 抽屉 / 塔罗打开时整体禁用；塔罗拖牌另设 NAV.block
  const tg = e.target;
  if (!(tg instanceof Element) || tg.closest(NOSWIPE)) return true;
  const sel = window.getSelection && getSelection();
  return !!(sel && sel.toString());                           // 按下时已有选中的文字：不认领
}
let gest = null;
screens.addEventListener('pointerdown', e => {
  if (e.button !== 0 || !e.isPrimary || gest || dragBlocked(e)) return;
  gest = {id: e.pointerId, x0: e.clientX, y0: e.clientY, claimed: false, samples: [[MO.now(), e.clientX]], from: NAV.page};
});
function claim(e) {
  finishJob();
  gest.claimed = true;
  try { screens.setPointerCapture(e.pointerId); } catch (_) {}
  screens.classList.add('nav-drag');
  const sel = window.getSelection && getSelection(); if (sel) sel.removeAllRanges();
  const lv = lvl();
  gest.follow = lv === 'full' && tierFor('drag') === 'full';
  if (gest.follow) {
    const g = gest.g = geo(), dr = gest.from === 'music' ? 1 : -1;
    gest.dr = dr; gest.base = gest.from === 'party' ? g.W : 0;
    gest.st = stage(g, dr, 'big'); gest.mx = g.T; gest.cut = g.T; gest.th = 4; gest.tPrev = MO.now();
    track.style.willChange = 'transform';
  }
}
// 跟手：轨道 = 起点 + dx（不加缓动）；剪刀钉在接缝上，y = 指针 y；张角 = 4° + 26°·|sin(dx/40)|（边拖边剪）；切口只在合拢时前进
function follow(dx, y) {
  const g = gest.g, dr = gest.dr, want = -dr;         // 去组排要往左拖（dx < 0）
  const valid = Math.sign(dx) === want;
  if (!valid) {                                        // 尽头方向：橡皮筋 × 0.25，最多 48px，不出剪刀
    const rb = Math.sign(dx) * Math.min(48, Math.abs(dx) * .25);
    trackAt(gest.base - rb); gest.st.paint({bx: dr === 1 ? g.W : 0, cut: g.T, allow: false, slitTo: g.T, lace: 0, op: 0, th: 4});
    gest.prog = 0; gest.op = 0; return;
  }
  const d = Math.min(Math.abs(dx), g.W), bx = dr === 1 ? g.W - d : d;
  trackAt(gest.base + dr * d);
  const th = 4 + 26 * Math.abs(Math.sin(dx / 40)), py = clamp(y, g.Y0, g.YEND);
  const now = MO.now(), dt = Math.max(1, now - gest.tPrev); gest.tPrev = now;
  if (th < gest.th) gest.mx = Math.max(gest.mx, py + dcross(g, th));
  gest.th = th; gest.cut = Math.min(gest.mx, gest.cut + g.vmax * dt);
  gest.py = py; gest.prog = d / g.W; gest.op = 1;
  patchAt(gest.from === 'music' ? gest.prog : 1 - gest.prog);
  gest.st.paint({bx, cut: gest.cut, allow: true, slitTo: gest.cut, lace: gest.cut > g.T + .5 ? 1 : 0, sx: clamp(bx, 12, g.W - 12), py, th, op: 1});
}
screens.addEventListener('pointermove', e => {
  if (!gest || e.pointerId !== gest.id) return;
  const dx = e.clientX - gest.x0, dy = e.clientY - gest.y0;
  gest.samples.push([MO.now(), e.clientX]);
  while (gest.samples.length > 1 && MO.now() - gest.samples[0][0] > D.flick) gest.samples.shift();
  if (!gest.claimed) {
    if (Math.abs(dy) >= 10 && Math.abs(dy) * 1.5 > Math.abs(dx)) { gest = null; return; }    // 先出现纵向 ≥ 10px：交给滚动
    if (Math.hypot(dx, dy) >= 12 && Math.abs(dx) >= 1.5 * Math.abs(dy)) claim(e); else return;
  }
  if (gest.follow) { follow(dx, e.clientY); return; }
  // lite / off（以及降档）：不跟手，到阈值直接切
  const to = dx < 0 ? 'party' : 'music';
  if (to !== gest.from && Math.abs(dx) >= threshold()) { const g0 = gest; endGesture(); NAV.go(to, 'drag'); g0.done = true; }
});
const threshold = () => Math.min(240, .25 * screens.getBoundingClientRect().width);
// 松手速度（E.13 / Amendment 7 / gate U3 第 3 条，U3 r2 R4）：按松手时刻往前 --d-flick 的窗口算。
// 松手时先补一个样本（松手时刻、松手位置），再丢掉窗口外的样本；手指停住 ≥ --d-flick 后窗口里只剩这一个样本，速度 = 0
function velocity(G, now, x) {
  const s = G.samples; s.push([now, x]);
  const w = s.filter(p => now - p[0] <= D.flick);
  if (w.length < 2) return 0;
  const [t0, x0] = w[0];
  return now > t0 ? Math.abs(x - x0) / (now - t0) : 0;
}
function endGesture() {
  if (!gest) return;
  try { screens.releasePointerCapture(gest.id); } catch (_) {}
  screens.classList.remove('nav-drag');
  if (gest.claimed) {                              // 认领过的手势结束后，吞掉这次松手产生的 click（别误点到卡片上）
    const swallow = ev => { ev.stopPropagation(); ev.preventDefault(); };
    window.addEventListener('click', swallow, {capture: true, once: true});
    MO.wait(D.instant).then(() => window.removeEventListener('click', swallow, {capture: true}));
  }
  gest = null;
}
function release(e) {
  if (!gest || e.pointerId !== gest.id) return;
  const G = gest, dx = e.clientX - G.x0, v = velocity(G, MO.now(), e.clientX);
  endGesture();
  if (!G.claimed || !G.follow) return;
  const to = G.from === 'music' ? 'party' : 'music', valid = Math.sign(dx) === -G.dr;
  const ok = valid && (Math.abs(dx) >= threshold() || (v >= .55 && Math.abs(dx) >= 40));
  if (ok) dragCommit(G, to, v); else dragBack(G);
}
screens.addEventListener('pointerup', release);
screens.addEventListener('pointercancel', e => { if (gest && e.pointerId === gest.id) { const G = gest; endGesture(); if (G.follow) dragBack(G); } });

// 松手提交：剩余距离 clamp(剩余 / max(速度, 1.2), --d-slow / 2, --d-slow) --ease-out 走完；剪刀从当前 y 继续匀速短剪到底，
// 末剪合拢后淡出 --d-fold；蕾丝淡出、新把手缝入 --d-fold
function dragCommit(G, to, v) {
  const g = G.g, dr = G.dr, from = G.from, st = G.st;
  const d0 = Math.abs(G.prog * g.W), rem = g.W - d0;
  const dur = clamp(rem / Math.max(v, 1.2), D.slow / 2, D.slow);
  const y0 = G.py != null ? G.py : g.Y0, desc = D.cut * clamp((g.YEND - y0) / (g.YEND - g.Y0), 0, 1);
  const snipsEnd = desc, fin = desc + D.instant, fadeEnd = fin + D.fold;
  const total = Math.max(dur, fadeEnd);
  let mx = G.mx, c = G.cut, prevT = 0;
  const thAt = tt => {
    if (tt < snipsEnd) { const ph = tt % D.snip, cl = .6 * D.snip; return ph < cl ? 30 - 20 * seg(ph, 0, cl, E.out) : 10 + 20 * seg(ph, cl, D.snip, E.out); }
    return tt < fin ? 30 * (1 - seg(tt, snipsEnd, fin, E.sew)) : 0;
  };
  const closingAt = tt => (tt < snipsEnd && tt % D.snip < .6 * D.snip) || (tt >= snipsEnd && tt <= fin);
  const ver = NAV.page;
  NAV.page = from;                                  // commitPage 用 from → to
  commitPage(to, 'drag');
  NAV.lastTier = 'drag-commit';
  handleSew(to, 0);
  runJob(total, tt => {
    const k = E.out(Math.min(1, tt / dur)), d = d0 + rem * k, bx = dr === 1 ? g.W - d : d;
    trackAt(G.base + dr * d);
    patchAt(from === 'music' ? d / g.W : 1 - d / g.W);
    const y = lerp(y0, g.YEND, Math.min(1, tt / Math.max(1, desc))), th = thAt(tt);
    if (closingAt(tt)) mx = Math.max(mx, y + dcross(g, th));
    c = Math.min(mx, c + g.vmax * (tt - prevT)); prevT = tt;
    const done = tt >= fin && c >= Math.min(mx, g.B) - 2.5;
    const op = 1 - seg(tt, fin, fadeEnd, E.exit);
    const lace = 1 - seg(tt, total - D.fold, total, E.out);
    st.paint({bx, cut: done ? g.B : c, allow: !done, slitTo: done ? g.B : c, lace, sx: clamp(bx, 12, g.W - 12), py: y, th, op,
              rs: 1 + .08 * Math.sin(Math.PI * seg(tt, fin, fin + D.anticip, E.out))});
    handleOf(from).style.opacity = (1 - k).toFixed(3);
    handleSew(to, seg(tt, total - D.fold, total));
  }, () => { st.remove(); settleTrack(); handleReset(from); handleReset(to); focusAfter(to, {}); });
  void ver;
}
// 松手回弹：轨道 --d-base --ease-out 回原位；剪刀 --d-fold 淡出；被剪开的部分由针领路沿切口往上缝回（--d-base）
function dragBack(G) {
  const g = G.g, dr = G.dr, st = G.st, d0 = (G.prog || 0) * g.W, from = G.from;
  const rb0 = (() => { const m = /translateX\((-?[\d.]+)px\)/.exec(track.style.transform); return m ? -parseFloat(m[1]) : G.base; })();
  const c0 = G.cut, th0 = G.th, py = G.py != null ? G.py : g.Y0;
  NAV.lastTier = 'drag-back';
  runJob(D.base, tt => {
    const k = E.out(tt / D.base), px = lerp(rb0, G.base, k), d = d0 * (1 - k), bx = dr === 1 ? g.W - d : d;
    trackAt(px);
    patchAt(from === 'music' ? d / g.W : 1 - d / g.W);
    const c = lerp(c0, g.T, E.sew(tt / D.base));
    st.paint({bx, cut: c, allow: true, slitTo: c, lace: (c > g.T + .5 ? 1 : 0) * (1 - seg(tt, D.base - D.fold, D.base, E.out)),
              sx: clamp(bx, 12, g.W - 12), py, th: th0, op: (G.op || 0) * (1 - seg(tt, 0, D.fold, E.exit)), needle: c > g.T + 1});   // 橡皮筋时本来就没出剪刀
  }, () => { st.remove(); settleTrack(); handleReset(from); });
}

// ---------- 触控板横扫 / 横向滚轮 ----------
let wAcc = 0, wLast = -1e9, wCool = -1e9;
function hScrollable(el, dx) {             // 目标在还能往这个方向滚的横向滚动容器里：不处理
  for (; el && el !== screens; el = el.parentElement) {
    if (el.scrollWidth > el.clientWidth + 1) {
      const ox = getComputedStyle(el).overflowX;
      if (ox === 'auto' || ox === 'scroll') {
        if (dx > 0 && el.scrollLeft + el.clientWidth < el.scrollWidth - 1) return true;
        if (dx < 0 && el.scrollLeft > 0) return true;
      }
    }
  }
  return false;
}
screens.addEventListener('wheel', e => {
  if (e.ctrlKey || NAV.block || anyOverlay()) return;                        // ctrlKey = 捏合缩放
  let dx = e.deltaX, dy = e.deltaY;
  if (e.deltaMode === 1) { dx *= 16; dy *= 16; }
  if (Math.abs(dx) <= 1.5 * Math.abs(dy)) return;
  const now = MO.now();
  if (now - wCool < D.wheelCool) { wLast = now; return; }                 // 提交后冷却：吞掉惯性尾巴
  if (hScrollable(e.target, dx)) return;
  if (now - wLast > D.wheelGap) wAcc = 0;
  wLast = now; wAcc += dx;
  if (Math.abs(wAcc) >= 100) {
    const to = wAcc > 0 ? 'party' : 'music'; wAcc = 0; wCool = now;
    if (to !== NAV.page) NAV.go(to, 'wheel');                              // 不跟手，直接播转场
  }
}, {passive: true});

// ---------- 键盘 ----------
const inField = el => !!(el && el.closest && el.closest('input, textarea, select, [contenteditable]:not([contenteditable=false]), [role=textbox]'));   // 分镜 0.6 T23（U3 r2 R7）
document.addEventListener('keydown', e => {
  const mod = isMac() ? e.metaKey : e.ctrlKey;
  if (!mod || e.altKey || e.shiftKey || inField(e.target)) return;
  if (document.querySelector('.modal.on')) return;
  let to = null;
  if (e.key === 'ArrowLeft' || e.key === '1') to = 'music';
  else if (e.key === 'ArrowRight' || e.key === '2') to = 'party';
  else if (e.key === '3') { e.preventDefault(); if (typeof openHof === 'function') openHof(); return; }
  if (!to) return;
  e.preventDefault();
  NAV.go(to, 'key');
});
// 切换器：role=tablist，方向键在两段之间移动焦点，Enter / Space 切换（键盘触发 = 'key' 档）
for (const p of PAGES) {
  tabs[p].addEventListener('click', e => NAV.go(p, e.detail === 0 ? 'key' : 'click', {fromTab: true}));
  tabs[p].addEventListener('keydown', e => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const q = e.key === 'Home' ? 'music' : e.key === 'End' ? 'party' : p === 'music' ? 'party' : 'music';
    tabs[q].focus();
  });
  const h = handleOf(p);
  if (h) h.addEventListener('click', e => NAV.go(h.dataset.to, e.detail === 0 ? 'key' : 'click'));
}

// ---------- 启动 ----------
NAV.restore = page => {                    // 启动时回到 nav_page（首次 = 配乐），不播动画、不写回
  finishJob();
  NAV.page = PAGES.includes(page) ? page : 'music';
  setPageAttrs(NAV.page); settleTrack(); PAGES.forEach(handleReset);
};
NAV.restore(typeof SET !== 'undefined' && SET && SET.general ? SET.general.nav_page : 'music');
addEventListener('resize', () => { if (!job && !gest) settleTrack(); });
document.addEventListener('i18n:applied', () => setPageAttrs(NAV.page));
}
