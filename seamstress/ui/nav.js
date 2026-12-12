// E.13 主屏切换：配乐 ⇄ 组排（U3，U3 r2）。圣洁剪沿接缝剪布（分镜 8.1 / 8.2；几何模型 = u0/src/r3.5/gwen35.py 的 state()，
// 节奏按 gate U3 的 Improver 淘汰 ① 与 PM 终审改写）。
// 只用 token（MO.D / MO.E / MO.EC）；全部动效接 motion.js 的共享时钟（__moAdv 可冻结、逐帧推进）；只动 transform / opacity / 线段端点。
// N1（2.0.3）：顶栏切换器删除。鼠标切屏只有一种方向："从左往右"滑（跟手剪开），永远切到另一页；右往左拖不切屏。
// 入口：拖动（跟手）/ 触控板往右扫 / 左缘接缝把手（点击 = 切换）/ 快捷键 Ctrl/⌘+1/2。键盘一律不出剪刀；点击（启动后第一次除外）也不出剪刀。
// 新屏永远从左边被剪开进来（#track.rev，见 setRev）；针织成就整页打开时，任何入口都先瞬时关页面再切（NAV.go 入口）。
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

// 几何常数（不是时长）
const FRAME = 1000 / 60;          // 60fps 的一帧：N1"单帧位移"的测量口径
const OPEN = 30, CHARGE = 42;     // 张角：短剪张到 30°；末剪蓄力张到 42°（比短剪大 40%，Improver 淘汰 ①）
const BITE = .25, OPEN_V = .85, CHARGE_V = .5;   // 下剪速度调制：合拢时 ×1.25"向前咬"，张开时 ×.85，末剪蓄力时 ×.5（Amendment 7 / gate U3 第 4 条）
const STEP_MAX = .39;             // 剪刀单帧位移 / 身长的封顶（硬线 .40，留 .01 余量）：调制峰值超过时按这个削顶，再重新归一

const screens = $('#screens'), track = $('#track'), probe = $('.shears-probe'), live = $('#nav-live');
if (!screens || !track) throw new Error('nav.js: #screens / #track missing');
const PAGES = ['music', 'party'];
const scr = {music: $('#scr-music'), party: $('#scr-party')};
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
  // 量一次真实轮廓（支点为原点，素材单位）：左右最宽、刃尖最低、蝴蝶结最高，覆盖 0–42° 张角（末剪蓄力到 42°，Amendment 7 / gate U3 第 4 条）。
  // 几何验收"包围盒离视口边 ≥ 12px""刃尖 ≤ 底 − 2"按它算
  const m = sv('svg', {width: 10, height: 10, style: 'position:absolute;left:-9999px;top:0;visibility:hidden'}, document.body);
  const n = shearsNode('big', 200); m.append(n.g);
  const ext = {l: 0, r: 0, t: SH.bowtop, b: SH.bl};
  for (const th of [0, 10, 20, OPEN, 36, CHARGE]) {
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
// U6：名人堂单挑结算的"剪线"复用同一把圣洁剪（24px small 档）；素材还没读到时返回 null（剪线照常，只是没有剪刀）
NAV.shears = px => (SH ? Object.assign(shearsNode('small', px), {open: (n, th) => setOpen(n, th), scale: px / ((SH.bowtop || 0) + (SH.bl || 1))}) : null);
let job = null, switchedOnce = false, gest = null;
const recent = [];                                  // 最近几次切换的时刻（MO.now），"10 秒内第 3 次起降档"
NAV.busy = () => !!job;

// ---------- 几何：分镜 8.1 的模型，量的是 #screens（顶栏下缘 → 底栏上缘） ----------
// 时间轴全部由 token 推出（分镜 0.3）。U3 r2（Improver 淘汰 ① + 让它更好第 3 条）：
//   0ms 剪刀出现并张开（预备）；拉布 0–60ms --ease-in-out（第一帧 ≤ 8px）；
//   40–220ms 3 短剪（每次 --d-snip：合 40% --ease-out 到 0°、开 60% --ease-in-out 到 30°）；
//   220–260ms 末剪蓄力：张到 42°，下剪速度 ×.5；260–300ms 一次合拢到 0°（--ease-out），刃尖到底；
//   300ms 铆钉"咔嚓"（--d-anticip --ease-pop）；340ms 铆钉上叠一次雾环（次要动作，--d-seam 之内收尾）。
const TL = () => ({
  pull: D.anticip,                        // 0–60ms：拉布
  desc0: D.stagger,                       // 40ms：开始下剪（Amendment 7 / gate U0 第 2 条）
  snipEnd: D.stagger + 3 * D.snip,        // 220ms：3 短剪结束
  charge: 2 * D.stagger + 3 * D.snip,     // 260ms：末剪蓄力（--stagger）结束
  desc1: D.stagger + D.cut,               // 300ms：末剪合拢（--stagger）= 刃尖到底
  ring: 2 * D.stagger + D.cut,            // 340ms：雾环（晚 --stagger）
  fade1: D.stagger + D.cut + D.fold,      // 420ms：剪刀淡出完
  track0: D.seam - D.track,               // 240ms：轨道主段起点（--d-track --ease-sew 到 600）
  laceOut: D.seam - D.fold,               // 480ms：蕾丝淡出、新屏把手缝入
  end: D.seam,                            // 600ms
});
const TRAP = .4 * D.snip / D.cut;         // 载波起步加速段占比（24 / 260）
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
const dcross = (g, th) => 4 + (g.bl * g.SC - 4) * (1 - Math.min(th, OPEN) / OPEN);   // 刃交点在支点下方多远（≥ 30° → 4px，合拢 → 刃尖）
function theta(t, T) {                    // 张角（度）
  if (t < T.desc0) return 4 + (OPEN - 4) * seg(t, 0, T.desc0, E.out);                 // 预备：4 → 30
  if (t < T.snipEnd) { const ph = (t - T.desc0) % D.snip, c = .4 * D.snip;          // 短剪：快合慢开，每次都合到 0°（刃尖咬合）
    return ph < c ? OPEN * (1 - seg(ph, 0, c, E.out)) : OPEN * seg(ph, c, D.snip, E.inOut); }
  if (t < T.charge) return OPEN + (CHARGE - OPEN) * seg(t, T.snipEnd, T.charge, E.inOut);   // 末剪蓄力：30 → 42
  if (t < T.desc1) return CHARGE * (1 - seg(t, T.charge, T.desc1, E.out));            // 末剪爆发：42 → 0
  return 0;
}
const closing = (t, T) => (t >= T.desc0 && t < T.snipEnd && (t - T.desc0) % D.snip < .4 * D.snip) || (t >= T.charge && t <= T.desc1);
// 下剪（Improver 淘汰 ① + Amendment 7 / gate U3 第 4 条）：载波 × "合拢时向前咬"调制，0.5ms 积分。
// 载波：起步 --d-snip × .4 的加速段，之后匀速（峰值 = 平均 × ≤ 1.10）；末剪合拢时不减速，刃尖带着速度到底、300ms 停住（"咔"）。
// 调制：合拢 ×(1 + b)、张开 ×(1 − .6b)（b = .25 时即 1.25 / .85）、末剪蓄力 ×.5。b 从 BITE 往下找，取单帧位移 ≤ 身长 STEP_MAX 的最大值：
// 实测（NAV.lastPy.bite，gate U3 r2 交付表）：300ms 到底的平均速度本身已贴近硬线 .40，加上蓄力段 ×.5，b 被压到 0–.01——
// 下剪的速度几乎是匀速的，"咬"的节奏由张角（短剪合到 0°、末剪 42°）承担；硬线优先，不为调制放宽
function descent(g, T) {
  const dt = .5, n = Math.round((T.desc1 - T.desc0) / dt), dist = g.YEND - g.Y0, cap = STEP_MAX * g.sh / FRAME;
  const prof = b => {
    const v = new Float64Array(n); let sum = 0;
    for (let i = 0; i < n; i++) {
      const t = T.desc0 + (i + .5) * dt, u = (t - T.desc0) / (T.desc1 - T.desc0);
      const m = t >= T.snipEnd && t < T.charge ? CHARGE_V : closing(t, T) ? 1 + b : 1 - .6 * b;
      v[i] = (u < TRAP ? u / TRAP : 1) * m; sum += v[i] * dt;
    }
    for (let i = 0; i < n; i++) v[i] *= dist / sum;
    return v;
  };
  let lo = 0, hi = BITE;
  if (Math.max(...prof(hi)) > cap) for (let k = 0; k < 30; k++) { const mid = (lo + hi) / 2; if (Math.max(...prof(mid)) > cap) hi = mid; else lo = mid; }
  else lo = hi;
  const v = prof(lo), cum = new Float64Array(n + 1);
  for (let i = 0; i < n; i++) cum[i + 1] = cum[i] + v[i] * dt;
  const py = t => { if (t <= T.desc0) return g.Y0; if (t >= T.desc1) return g.YEND;
    const x = (t - T.desc0) / dt, i = Math.floor(x); return g.Y0 + lerp(cum[i], cum[Math.min(n, i + 1)], x - i); };
  py.bite = lo; py.vmax = Math.max(...v); py.vmean = dist / (T.desc1 - T.desc0);
  return py;
}
function boundary(t, T, g) {              // 接缝从起点走了多远：拉布（--d-anticip --ease-in-out）→ 匀速蹭 12px → 主段 --d-track --ease-sew
  return g.peek * seg(t, 0, T.pull, E.inOut) + (g.creep - g.peek) * seg(t, T.pull, T.track0) + (g.W - g.creep) * seg(t, T.track0, T.end, E.sew);
}
// 切口只在刃合拢经过之后打开（N2），前沿限速（N6：第一次合拢不跳）。
// U3 r2：短剪每次合到 0°、合拢只占 40%，一次合拢里刃交点会往前跳一整个开合周期的下剪量（≈ 1.2 身长），
// 只靠限速跟不上"切口落后 ≤ .50 身长"这条硬线。所以第一次合拢之后，切口至少跟到"刃交点 − LAG × 身长"：落后永远 ≤ LAG；
// 代价是合拢那一帧切口长得比 .5 身长多（"咔嚓"一下撕开），数值见交付表
const LAG = .45;
const cutStep = (g, c, mx, dt, forced) => Math.min(mx, Math.max(c + g.vmax * dt, forced ? mx - LAG * g.sh : -Infinity));
function cutTable(g, T, py) {
  const tab = []; let mx = g.T, c = g.T;
  const from = T.desc0 + .4 * D.snip;     // 第一次合拢结束 = 剪刀完全显形、切口开始受"落后"约束
  for (let tau = 0; tau <= T.end + D.fold; tau += .5) {
    if (closing(tau, T)) mx = Math.max(mx, py(tau) + dcross(g, theta(tau, T)));
    c = cutStep(g, c, mx, .5, tau >= from); tab.push(c, mx);
  }
  const at = (t, k) => tab[2 * Math.min(tab.length / 2 - 1, Math.max(0, Math.round(t * 2))) + k];
  // PM 终审 N2：任何可见的切口都不超过刃交点。末剪合拢时刃尖离布底 2px（刃不压底栏花边），切口就停在刃尖，
  // 不再像 r1 那样"补到底"（那 2px 在刃尖前面）；布底这 2px 随轨道主段分开，不画切口
  const f = t => Math.min(at(t, 0), at(t, 1), g.B);
  f.raw = t => at(t, 1);                  // 合拢时刃交点到过的最低处（切口最多能到哪；N2 / "切口落后"都按它量）
  return f;
}

// ---------- 画面（.mo-layer 上的一组节点；结束即删） ----------
function lacePath(H, side) {              // 蕾丝：切口上一条头边直线 + 旧布一侧的扇贝（1x 不打孔；分镜 8.1）
  let d = 'M0 0', y = 0;
  while (y < H - .5) { const y2 = Math.min(y + 6, H); d += ` A3 3 0 0 ${side > 0 ? 1 : 0} 0 ${y2.toFixed(1)}`; y = y2; }
  return d;
}
// 切口毛边（Improver"让它更好"第 2 条）：两侧唇边各一排 --silver-lo 短纱线，每 10–14px 一簇 3–4 根，斜着探进切缝。
// 静态（同一个种子），只随切口的裁剪高度露出来，所以毛边永远不超过切口（N2）
function frayPath(H, side) {
  let d = '', y = 3, s = 7;
  const rnd = () => (s = (s * 9301 + 49297) % 233280) / 233280;
  while (y < H - 2) {
    const n = 3 + (rnd() > .5 ? 1 : 0);
    for (let i = 0; i < n && y < H - 2; i++) {
      const len = 1.6 + rnd() * 1.6, dy = 1.2 + rnd() * 1.6;
      d += `M${(side * 1.3).toFixed(2)} ${y.toFixed(2)} L${(side * (1.3 - len)).toFixed(2)} ${(y + dy).toFixed(2)} `;
      y += 1.6 + rnd() * .9;
    }
    y += 6 + rnd() * 4;
  }
  return d;
}
let clipN = 0;
function stage(g, dr, kind) {
  const L = layer(), root = sv('g', {class: 'nav-cut'}, L), id = 'nav-clip-' + (++clipN);
  const cp = sv('clipPath', {id}, root); sv('rect', {x: g.L, y: g.T0, width: g.W, height: g.B0 - g.T0}, cp);
  const body = sv('g', {'clip-path': `url(#${id})`}, root);
  // 切口下方仍是整块布（N2）：旧布的缝份盖住新屏 + 完整的 --silver 平针。拖动提交后它变成"松布"：缝份片随旧布离开、线松成弧线
  const allow = sv('g', {}, body);
  const a1 = sv('rect', {style: 'fill:var(--bg)'}, allow), a2 = sv('rect', {style: 'fill:var(--bg-deep)', opacity: .18}, allow);
  // 松布片：从接缝往外由实到虚（frame review r2：齐边的布片收窄时读成第二道"擦除"的竖边，Planner 也要求崩线不能是齐边）
  const fid = 'nav-flap-' + clipN, fg = sv('linearGradient', {id: fid, x1: dr > 0 ? 0 : 1, x2: dr > 0 ? 1 : 0, y1: 0, y2: 0}, root);
  sv('stop', {offset: 0, style: 'stop-color:var(--bg)', 'stop-opacity': 1}, fg); sv('stop', {offset: .35, style: 'stop-color:var(--bg)', 'stop-opacity': .85}, fg);
  sv('stop', {offset: 1, style: 'stop-color:var(--bg)', 'stop-opacity': 0}, fg);
  const st = sv('line', {style: 'stroke:var(--silver)', 'stroke-width': 1.5, 'stroke-dasharray': '3 2.4', 'stroke-linecap': 'round'}, allow);
  const loose = sv('path', {style: 'stroke:var(--silver);fill:none', 'stroke-width': 1.1, 'stroke-dasharray': '3 2.4', 'stroke-linecap': 'round', opacity: 0}, allow);
  const slit = sv('rect', {width: 2, style: 'fill:var(--bg-deep)'}, body);
  const lid = 'nav-lclip-' + clipN, lcp = sv('clipPath', {id: lid}, root), lrect = sv('rect', {x: -12, y: 0, width: 24, height: 0}, lcp);
  const lace = sv('g', {}, body), laceIn = sv('g', {'clip-path': `url(#${lid})`}, lace);
  sv('path', {d: lacePath(g.H, -dr), style: 'fill:var(--lace);stroke:var(--lace)', 'fill-opacity': .22, 'stroke-opacity': .75, 'stroke-width': .8}, laceIn);
  sv('line', {x1: 0, y1: 0, x2: 0, y2: g.H, style: 'stroke:var(--lace)', 'stroke-width': 1}, laceIn);
  // 切口两唇：毛边 + 新屏一侧 8px 的 --mist 内缘光（.25 → 0），和切口同一个裁剪（不超过切口）
  const lips = sv('g', {'clip-path': `url(#${lid})`}, body);
  const gid = 'nav-glow-' + clipN, lg = sv('linearGradient', {id: gid, x1: dr > 0 ? 0 : 1, x2: dr > 0 ? 1 : 0, y1: 0, y2: 0}, root);
  sv('stop', {offset: 0, style: 'stop-color:var(--mist)', 'stop-opacity': .25}, lg); sv('stop', {offset: 1, style: 'stop-color:var(--mist)', 'stop-opacity': 0}, lg);
  const glow = sv('rect', {x: dr > 0 ? 1 : -9, y: 0, width: 8, height: g.H, fill: `url(#${gid})`}, lips);
  const fray = sv('g', {}, lips);
  sv('path', {d: frayPath(g.H, -dr), style: 'stroke:var(--silver-lo);fill:none', 'stroke-width': .8, 'stroke-linecap': 'round'}, fray);   // 旧布唇
  sv('path', {d: frayPath(g.H, dr), style: 'stroke:var(--silver-lo);fill:none', 'stroke-width': .8, 'stroke-linecap': 'round'}, fray);    // 新布唇
  const needle = sv('g', {opacity: 0}, body);     // 回弹时沿切口往上缝回的针（针尖朝上）
  sv('path', {d: 'M0 0 L-1.1 18 L0 23 L1.1 18 Z', style: 'fill:var(--silver);stroke:var(--silver-lo)', 'stroke-width': .3}, needle);
  sv('ellipse', {cx: 0, cy: 19, rx: .7, ry: 2.6, style: 'fill:var(--bg-deep)'}, needle);
  let sh = null, shG = null;
  if (SH && kind) { sh = shearsNode(kind, g.sh); shG = sv('g', {opacity: 0}, root); shG.append(sh.g); }
  let mist = null;
  return {
    root, sh,
    // s：bx（接缝，相对 #screens）、cut（切口前沿，视口 y）、allow、flap（松布片宽，px；缺省 = 盖到视口边）、loose（0–1 线松开的程度）、
    //    slitTo / slitOp / lace / laceH / lips（毛边与内缘光的透明度）/ glow、sx / py / th / op / rs（剪刀）、needle
    paint(s) {
      const x = g.L + s.bx;
      if (s.allow && s.cut < g.B) {
        const aw = s.flap != null ? s.flap : dr === 1 ? g.L + g.W - x : x - g.L;
        const x0 = dr === 1 ? x : x - aw, x1 = dr === 1 ? x + aw : x;
        const ay = s.cut > g.T + .5 ? s.cut : g.T0;      // 还没下剪：缝份连蕾丝后面那一条也盖住
        for (const r of [a1, a2]) { r.setAttribute('x', x0.toFixed(2)); r.setAttribute('y', ay.toFixed(2)); r.setAttribute('width', Math.max(0, x1 - x0).toFixed(2)); r.setAttribute('height', (g.B0 - ay).toFixed(2)); }
        const y1 = (Math.max(s.cut, g.T) + 1.5).toFixed(2);
        if (s.loose) {                                  // 线已断开：平针松成下垂的弧线，跟着接缝走、慢慢淡掉
          const A = 2.6 * Math.min(1, s.loose * 3), y0 = Math.max(s.cut, g.T) + 1.5;
          let d = `M${x.toFixed(2)} ${y0.toFixed(2)}`;
          for (let y = y0; y < g.B; y += 6) { const y2 = Math.min(y + 6, g.B); d += ` Q${(x - dr * A).toFixed(2)} ${((y + y2) / 2).toFixed(2)} ${x.toFixed(2)} ${y2.toFixed(2)}`; }
          loose.setAttribute('d', d); loose.setAttribute('opacity', (1 - seg(s.loose, .45, 1, E.out)).toFixed(3)); st.setAttribute('opacity', 0);
          a1.style.fill = `url(#${fid})`; a2.setAttribute('opacity', 0);
        } else {
          st.setAttribute('x1', x); st.setAttribute('x2', x); st.setAttribute('y1', y1); st.setAttribute('y2', g.B);
          st.setAttribute('opacity', 1); loose.setAttribute('opacity', 0); a1.style.fill = 'var(--bg)'; a2.setAttribute('opacity', .18);
        }
        allow.setAttribute('opacity', 1);
      } else allow.setAttribute('opacity', 0);
      const y1 = s.slitTo != null ? s.slitTo : s.cut, hh = Math.max(0, y1 - g.T);
      slit.setAttribute('x', (x - 1).toFixed(2)); slit.setAttribute('y', g.T); slit.setAttribute('height', hh.toFixed(2));
      slit.setAttribute('opacity', (s.slitOp != null ? s.slitOp : s.lace).toFixed(3));
      lace.setAttribute('transform', `translate(${(x - dr * 1.5).toFixed(2)} ${g.T})`); lace.setAttribute('opacity', s.lace.toFixed(3));
      lips.setAttribute('transform', `translate(${x.toFixed(2)} ${g.T})`);
      lips.setAttribute('opacity', (s.lips != null ? s.lips : s.lace).toFixed(3));
      glow.setAttribute('opacity', (s.glow || 0).toFixed(3));
      lrect.setAttribute('height', (s.laceH != null ? s.laceH : hh).toFixed(2));
      NAV.lastPaint = {slitTo: g.T + (s.slitOp === 0 ? 0 : hh), clipTo: g.T + (s.laceH != null ? s.laceH : hh), laceOnly: s.laceH != null};
      needle.setAttribute('opacity', s.needle ? 1 : 0);
      if (s.needle) needle.setAttribute('transform', `translate(${x.toFixed(2)} ${y1.toFixed(2)})`);
      if (shG) {
        shG.setAttribute('opacity', s.op.toFixed(3));
        const px = g.L + s.sx;
        if (s.op > 0) { shG.setAttribute('transform', `translate(${px.toFixed(2)} ${s.py.toFixed(2)}) scale(${(s.scale || g.SC).toFixed(4)})`); setOpen(sh, s.th, s.rs || 1); }
        if (mist) mist.style.transform = `translate(${(px - mist.offsetWidth / 2).toFixed(2)}px,${(s.py - mist.offsetHeight / 2).toFixed(2)}px)`;   // 只动 transform
      }
    },
    // 末剪合拢后铆钉上的雾环（"生效那一刻"，只作次要动作；lite / off 不会走到这里）。宿主跟着铆钉走，结束即删
    mist(s, dur) {
      if (mist || !shG || s.op <= 0) return;
      const hs = g.sh * .28;
      mist = document.createElement('div');
      mist.className = 'nav-mist';
      mist.setAttribute('aria-hidden', 'true');
      mist.style.cssText = `position:fixed;width:${hs.toFixed(1)}px;height:${hs.toFixed(1)}px;pointer-events:none;z-index:96;left:0;top:0;transform:translate(${(g.L + s.sx - hs / 2).toFixed(2)}px,${(s.py - hs / 2).toFixed(2)}px)`;
      document.body.append(mist);
      const m = mist;
      MO.mistRing(m, {dur}).then(() => { m.remove(); if (mist === m) mist = null; });
    },
    remove() { root.remove(); if (mist) { mist.remove(); mist = null; } },
  };
}

const trackAt = px => { track.style.transform = `translateX(${(-px).toFixed(2)}px)`; };      // px = 轨道已走过的距离（0 = 配乐）
// 轨道顺序（N1）：静止时配乐在左、组排在右。鼠标转场开始前把旧屏排到右半、新屏排到左半——从配乐出发时反转（#track.rev），
// 同一帧把轨道放到 −一屏宽，画面不变；之后所有转场都是"接缝从左缘往右走"。结束时 settleTrack 排回静止顺序（画面同样不变）
let rev = false;
function setRev(on) { rev = on; track.classList.toggle('rev', on); }
const posOf = (p, W) => ((p === 'party') !== rev ? W : 0);     // 某一屏在当前顺序里的轨道位移
const other = p => (p === 'music' ? 'party' : 'music');
const trackPx = () => { const m = /translateX\((-?[\d.]+)px\)/.exec(track.style.transform);
  if (m) return -parseFloat(m[1]); return posOf(NAV.page, screens.getBoundingClientRect().width); };
function settleTrack() {                  // 静止态用百分比，窗口改大小时不用重算
  setRev(false);
  track.style.transform = NAV.page === 'party' ? 'translateX(-50%)' : '';
  track.style.willChange = ''; screens.scrollLeft = 0;
}
function startLeft(from) {                // 新屏排到左半，轨道停在旧屏上（同一帧，不闪）
  const W = screens.getBoundingClientRect().width;
  setRev(from === 'music'); trackAt(posOf(from, W));
}
// 把手的读屏名 / 悬停提示（N1 第 2 条）：怎么用 + 快捷键；配乐屏把手上挂着"组排未读"线结时，一并说明
let unread = false;
NAV.setUnread = on => { unread = !!on; labelHandles(); };
function labelHandles() {
  for (const p of PAGES) {
    const h = handleOf(p); if (!h) continue;
    const to = h.dataset.to, k = (isMac() ? '⌘' : 'Ctrl+') + (to === 'music' ? '1' : '2');
    let s = tr('nav_handle_to_' + to, {k});
    if (to === 'party' && unread) s = tr('nav_handle_unread', {x: s});
    h.setAttribute('aria-label', s); h.title = s;
  }
}
function setPageAttrs(page) {
  for (const p of PAGES) {
    const on = p === page;
    scr[p].inert = !on; on ? scr[p].removeAttribute('aria-hidden') : scr[p].setAttribute('aria-hidden', 'true');
  }
  labelHandles();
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
  if (!n) {                               // 针：针尖在 (0,0)，针眼在 (0,−23)。线从针眼里出来，所以针眼钉在线头上、针尖朝下领路
    n = sv('g', {class: 'ndl'}, svg);
    sv('path', {d: 'M0 0 L-1.1 -18 L0 -23 L1.1 -18 Z', style: 'fill:var(--silver);stroke:var(--silver-lo)', 'stroke-width': .3}, n);
    sv('ellipse', {cx: 0, cy: -19, rx: .5, ry: 2.2, style: 'fill:var(--bg-deep)'}, n);
  }
  const y = 12 + 96 * E.sew(Math.min(1, k));
  st.setAttribute('y2', y.toFixed(2));
  n.setAttribute('transform', `translate(12 ${(y + 23).toFixed(2)})`);   // Tester 6：针眼 = 线头（r1 偏了 23 个单位）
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
  const a = document.activeElement;
  if (opts && opts.fromHandle) { const h = handleOf(to); if (h) { h.focus({preventScroll: true}); screens.scrollLeft = 0; return; } }   // Tester 10：把手 → 新屏的把手
  if (!a || a === document.body || !document.contains(a) || a.closest('[inert]')) scr[to].focus({preventScroll: true});
  screens.scrollLeft = 0;
}
function finishJob() { if (job) { const j = job; job = null; j.finish(); } }
// 一个转场 = 共享时钟上的一个订阅者；打断时 finish() 直接跳到终态
function runJob(dur, step, done, moves) {
  const t0 = MO.now(); let over = false;
  const j = {finish() { if (over) return; over = true; done(); }, moves: !!moves};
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
  if (how === 'key') return 'fade';                 // 快捷键（含把手上的 Enter、Space）：从不出剪刀
  if (lv === 'lite') return 'lite';
  const now = MO.now(), n = recent.filter(x => now - x < D.navBurst).length;
  if (n >= 2) return 'click';                       // 10 秒内第 3 次起：降到"点把手"那一档（§3.1 高频不演戏）
  if (how === 'drag' || how === 'wheel' || how === 'swipe') return 'full';   // swipe = 针织成就页上的滑动（N1 第 4 条）
  if (how === 'click' && !switchedOnce) return 'full';   // Amendment 7 / gate U3 第 2 条：启动后第一次点击 = 完整剪刀（键盘除外）
  return 'click';
}
NAV.go = (to, how = 'click', opts = {}) => {
  if (!PAGES.includes(to)) return;
  if (gest && gest.claimed) return;                 // Tester 3：拖动中按快捷键 / 横扫一律不理，手势结束前轨道只有一个写者
  // N1 第 1 条（bug）：针织成就整页盖着下层时，任何入口（键盘、把手、滑动、横扫、战报跳转）都先瞬时关页面再切；
  // 目标就是下层当前页时只关页面。转场永远在看得见的下层上播，不在被盖住的下层播半截
  if (window.SW && SW.isOpen()) { finishJob(); SW.close({instant: true}); if (to === NAV.page) return; }
  // Tester 8（SKILL §3.4）：打断一个正在移动轨道的转场时，从当前位置转向，不先跳到终态（r1 会整屏闪一帧）
  const midPx = job && job.moves ? trackPx() : null, midRev = rev;
  finishJob();
  if (to === NAV.page) return;
  const from = NAV.page;
  let tier = tierFor(how);
  const W = screens.getBoundingClientRect().width;
  const mid = midPx != null && Math.abs(midPx - ((from === 'party') !== midRev ? W : 0)) > .5 ? midPx : null;
  if (mid != null && tier === 'full') tier = 'click';    // 布已经剪开一半：反向时不再剪一刀，按点击档从当前位置滑回
  NAV.lastTier = tier;
  commitPage(to, how);
  if (tier === 'off' || !layer()) { settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); return; }
  if (tier === 'fade' || tier === 'lite') { if (mid != null) { setRev(midRev); trackAt(mid); } return fadeSwitch(from, to, tier === 'lite' ? D.lite : D.fast, opts); }
  // finishJob 刚把轨道放到终态：同一帧放回当前位置（和当时的顺序），不闪；否则新屏排到左半，从左往右剪开
  if (mid != null) { setRev(midRev); trackAt(mid); } else startLeft(from);
  const px0 = mid != null ? mid : posOf(from, W), dr = posOf(to, W) > px0 ? 1 : -1;
  if (tier === 'click') return clickSwitch(from, to, dr, opts, px0);
  return fullCut(from, to, dr, opts);
};

// lite / 快捷键：先出后进（分镜 8.1 lite 行；R5 / N14：任何一帧都不叠印）。总长 = --d-lite（lite）或 --d-fast（快捷键）；
// 旧屏 --d-anticip --ease-exit 退场，新屏用剩下的时间 --ease-out 进场。没有位移、没有剪刀；布片直接到位。
// 从半路打断进来时，退场的是当时看得见的画面（轨道停在原处），换场时才放到终态
function fadeSwitch(from, to, total, opts) {
  const a = scr[from], b = scr[to], out = D.anticip;
  a.style.opacity = 1; b.style.opacity = 0;
  let swapped = false;
  const swap = () => { if (swapped) return; swapped = true; settleTrack(); };
  runJob(total, tt => {
    if (tt < out) a.style.opacity = (1 - E.exit(tt / out)).toFixed(3);
    else { swap(); a.style.opacity = ''; b.style.opacity = E.out((tt - out) / (total - out)).toFixed(3); }
  }, () => { swap(); a.style.opacity = ''; b.style.opacity = ''; handleReset(from); handleReset(to); focusAfter(to, opts); });
}

// 点把手（启动后第一次之后；分镜 r3.1 §8.2 + Amendment 7 / gate U3 第 2 条 + PM 终审）、10 秒内第 3 次起、半路反向：没有剪刀。
// 轨道 --d-slow --ease-sew；接缝的旧布一侧带蕾丝，最后 --d-fold 淡出；新把手 --d-fold 缝入。（N1：顶栏布片与线断微动效随切换器删除）
function clickSwitch(from, to, dr, opts, px0) {
  const g = geo(), dur = D.slow, target = posOf(to, g.W);
  const st = stage(g, dr, null);
  track.style.willChange = 'transform';
  handleSew(to, 0);
  const h0 = +(handleOf(from).style.opacity || 1);
  runJob(dur, tt => {
    const k = E.sew(tt / dur), px = lerp(px0, target, k), bx = g.W - px;
    trackAt(px);
    const lace = 1 - seg(tt, dur - D.fold, dur, E.out);
    st.paint({bx, cut: g.B, allow: false, slitTo: g.T, slitOp: 0, lace, laceH: g.H, lips: 0, op: 0});
    handleOf(from).style.opacity = (h0 * (1 - seg(tt, 0, D.anticip, E.out))).toFixed(3);
    handleSew(to, seg(tt, dur - D.fold, dur));
    NAV.lastFrame = {t: tt, bx, track: px / g.W * 100, op: 0, scissors: 0};
  }, () => { st.remove(); settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); }, true);
}

// 完整剪刀转场（分镜 8.1，≤ --d-seam）：触控板横扫 / 启动后第一次点击 / 针织成就页上的滑动（拖动提交见 dragCommit）。
// N1：调用前 startLeft 已把新屏排到左半，所以 dr = −1：接缝从左缘往右走
function fullCut(from, to, dr, opts) {
  const g = geo(), T = TL(), base = posOf(from, g.W);
  const py = descent(g, T);
  const cut = cutTable(g, T, py);
  const st = stage(g, dr, 'big');
  track.style.willChange = 'transform';
  handleSew(to, 0);
  NAV.lastGeo = g; NAV.lastPy = {vmax: py.vmax, vmean: py.vmean, bite: py.bite};
  runJob(T.end, tt => {
    const sh = boundary(tt, T, g), bx = dr === 1 ? g.W - sh : sh;
    trackAt(base + dr * sh);
    const c = cut(tt), th = theta(tt, T), y = py(tt);
    // 剪刀 0ms 出现（让它更好第 3 条 / R2）。拉布的 60ms 里接缝还没到剪刀的位置：剪刀先停在拉布终点张开等布送进来，之后钉在接缝上（N3）
    const sd = Math.max(sh, g.peek), sx = dr === 1 ? g.W - sd : sd;
    const op = tt < T.desc1 ? seg(tt, 0, D.anticip, E.out) : 1 - seg(tt, T.desc1, T.fade1, E.exit);
    const lace = tt < T.desc0 ? 0 : tt < T.laceOut ? 1 : 1 - seg(tt, T.laceOut, T.end, E.out);
    const glow = tt < T.desc0 ? 0 : 1 - seg(tt, T.track0, T.track0 + D.fold, E.out);    // 内缘光：轨道主段开始时 --d-fold 退掉
    const rs = 1 + .08 * Math.sin(Math.PI * seg(tt, T.desc1, T.desc1 + D.anticip, E.pop));   // 末剪的"咔嚓"落在铆钉上
    const s = {bx, cut: c, allow: tt < T.desc1, slitTo: c, lace, glow, sx, py: y, th, op, rs};
    st.paint(s);
    if (tt >= T.ring) st.mist(s, T.end - T.ring);
    handleOf(from).style.opacity = (1 - seg(tt, 0, D.anticip, E.out)).toFixed(3);
    handleSew(to, seg(tt, T.laceOut, T.end));
    NAV.lastFrame = {t: tt, bx, cut: c, mx: cut.raw(tt), cross: y + dcross(g, th), py: y, th, op, track: sh / g.W * 100, sx,
                     slit: NAV.lastPaint.slitTo, clip: NAV.lastPaint.clipTo, scissors: 1};
  }, () => { st.remove(); settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); }, true);
}

// ---------- 拖动（鼠标 / 笔 / 触摸） ----------
// 不可拖动的起点（E.13 排除表）；把手本身是按钮，但"按住把手拖"是分镜 8.2 的入口，所以单独放行
const NOSWIPE = 'button:not(.seam-handle), a, input, select, textarea, label, [contenteditable]:not([contenteditable=false]), ' +
                '[draggable=true], [role=slider], .tcard, .tslot, .imp, .drawer, header, [data-noswipe]';
NAV.NOSWIPE = NOSWIPE;
// 模态 / 抽屉打开时滑动和横扫整体禁用。针织成就整页（#sw.on）单独处理：页面上可以滑（N1 第 4 条），页面里的详情抽屉 / "那一局"打开时不行
const OVER = '.modal.on, .drawer.open, .pt-dw:not([hidden]), .fm-dw:not([hidden])';   // U5：组排页的抽屉；U6：名人堂抽屉
const swOpen = () => !!(window.SW && SW.isOpen());
const anyOverlay = () => !!document.querySelector(OVER + ', #sw.on');
const swBlocked = () => !!document.querySelector(OVER + ', #sw .sw-detail.on, #sw .sw-game.on');
function selectable(el) {                 // Tester 12：可选文字（user-select:text / all）上横拖是选字，不是切屏；不用等 U5 补 data-noswipe
  for (; el && el !== screens && el instanceof Element; el = el.parentElement) {
    const u = getComputedStyle(el).userSelect || getComputedStyle(el).webkitUserSelect;
    if (u === 'text' || u === 'all') return true;
  }
  return false;
}
function dragBlocked(e) {
  if (NAV.block || (swOpen() ? swBlocked() : anyOverlay())) return true;   // 塔罗拖牌另设 NAV.block
  const tg = e.target, r = screens.getBoundingClientRect();
  if (e.clientX > r.left + r.width / 2) return true;          // N1 第 3 条：只在软件左半边起手
  if (!(tg instanceof Element) || tg.closest(NOSWIPE) || selectable(tg)) return true;
  const sel = window.getSelection && getSelection();
  return !!(sel && sel.toString());                           // 按下时已有选中的文字：不认领
}
screens.addEventListener('pointerdown', e => {
  if (e.button !== 0 || !e.isPrimary || gest || job || dragBlocked(e)) return;   // 转场进行中不接新的拖动（≤ --d-seam）
  gest = {id: e.pointerId, x0: e.clientX, y0: e.clientY, claimed: false, samples: [[MO.now(), e.clientX]], from: NAV.page, sw: swOpen()};
});
function claim(e) {
  gest.claimed = true;
  try { screens.setPointerCapture(e.pointerId); } catch (_) {}
  screens.classList.add('nav-drag');
  const sel = window.getSelection && getSelection(); if (sel) sel.removeAllRanges();
  // 针织成就页上不跟手（N1 第 4 条：不出现被盖住的半截动画），过阈值时直接关页面、播完整转场
  // Tester 2：full 档一律跟手；10 秒内第 3 次起只是"不出剪刀"（表现降到点击档），跟手、轻扫、回弹、橡皮筋照常
  gest.follow = !gest.sw && lvl() === 'full';
  gest.cutting = gest.follow && tierFor('drag') === 'full';
  if (gest.follow) {
    const g = gest.g = geo();
    startLeft(gest.from);                               // 新屏排到左半：往右拖 = 把接缝从左缘拉进来
    gest.dr = -1; gest.base = posOf(gest.from, g.W);
    gest.st = stage(g, -1, gest.cutting ? 'big' : null); gest.mx = g.T; gest.cut = g.T; gest.th = 4; gest.tPrev = MO.now();
    track.style.willChange = 'transform';
  }
}
// 跟手：轨道 = 起点 − dx（不加缓动）；剪刀钉在接缝上（Tester 1），y = 指针 y；张角 = 4° + 26°·|sin(dx/40)|（边拖边剪）；
// 切口只在合拢时前进。剪刀的透明度随接缝被拉进来的距离（0 → --seam-peek）出现，所以贴边时不会半截露在视口外。
// N1：方向固定"从左往右"（dx > 0），往左拖只有橡皮筋，不切屏
function follow(dx, y) {
  const g = gest.g;
  const hOld = handleOf(gest.from);
  if (dx <= 0) {                                       // 往左：橡皮筋 × 0.25，最多 48px，不出剪刀
    const rb = -Math.min(48, -dx * .25);
    trackAt(gest.base - rb); gest.st.paint({bx: 0, cut: g.T, allow: false, slitTo: g.T, lace: 0, op: 0, th: 4, sx: 0, py: g.Y0});
    gest.prog = 0; gest.op = 0; if (hOld) hOld.style.opacity = ''; return;
  }
  const d = Math.min(dx, g.W), bx = d;
  trackAt(gest.base - d);
  gest.prog = d / g.W;
  if (hOld) hOld.style.opacity = (1 - seg(d, 0, g.peek, E.out)).toFixed(3);
  if (!gest.cutting) {                                 // 降档：接缝带蕾丝滑动，没有剪刀、没有切口
    gest.st.paint({bx, cut: g.B, allow: false, slitTo: g.T, slitOp: 0, lace: 1, laceH: g.H, lips: 0, op: 0});
    return;
  }
  const th = 4 + 26 * Math.abs(Math.sin(dx / 40)), py = clamp(y, g.Y0, g.YEND);
  const now = MO.now(), dt = Math.max(1, now - gest.tPrev); gest.tPrev = now;
  if (th < gest.th) gest.mx = Math.max(gest.mx, py + dcross(g, th));
  gest.th = th; gest.cut = cutStep(g, gest.cut, gest.mx, dt, gest.cut > g.T + .5);
  gest.py = py; gest.op = seg(d, 0, g.peek, E.out);
  gest.st.paint({bx, cut: gest.cut, allow: true, slitTo: gest.cut, lace: gest.cut > g.T + .5 ? 1 : 0, glow: gest.cut > g.T + .5 ? 1 : 0,
                 sx: bx, py, th, op: gest.op});
  NAV.lastGeo = g;
  NAV.lastFrame = {t: now, bx, cut: gest.cut, mx: gest.mx, cross: py + dcross(g, th), py, th, op: gest.op, sx: bx,
                   slit: NAV.lastPaint.slitTo, clip: NAV.lastPaint.clipTo, scissors: 1, drag: 1};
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
  if (gest.follow) follow(dx, e.clientY);
  else if (gest.sw && dx >= threshold()) swipeOff();  // 针织成就页：往右过阈值的那一刻就切（N1 第 4 条："立刻"）
  // lite / off：不跟手（这两档没有位移），松手时再按距离或轻扫决定（Tester 9：不再"手指还按着就切屏"）
});
const threshold = () => Math.min(240, .25 * screens.getBoundingClientRect().width);
// 针织成就页上的滑动提交：先结束手势（NAV.go 不接手势进行中的切换），再由 NAV.go 瞬时关页面、以下层页为基准切到另一页（完整剪刀转场）
function swipeOff() { const to = other(NAV.page); endGesture(); NAV.go(to, 'swipe'); }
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
  if (!G.claimed) return;
  // N1 第 3 条：方向固定"从左往右"，永远切到另一页；阈值 / 甩动规则不变
  const ok = dx > 0 && (dx >= threshold() || (v >= .55 && dx >= 40)), to = other(G.from);
  if (!G.follow) { if (ok) NAV.go(G.sw ? other(NAV.page) : to, G.sw ? 'swipe' : 'drag'); return; }    // 针织成就页 / lite / off
  if (ok) dragCommit(G, to, v); else dragBack(G);
}
screens.addEventListener('pointerup', release);
screens.addEventListener('pointercancel', e => { if (gest && e.pointerId === gest.id) { const G = gest; endGesture(); if (G.follow) dragBack(G); } });

// 松手提交（Improver 淘汰 ③ + PM 终审 N2 裁定）：
// - 轨道：剩余距离 clamp(剩余 / max(速度, 1.2), --d-slow / 2, --d-slow) --ease-out 走完；
// - 剪刀：在松手处原地末剪（蓄力 --stagger 张到 42° → --stagger 合拢到 0°），不再往下走；铆钉"咔嚓"，晚 --stagger 叠雾环；
//   然后 --d-fold 淡出。剪刀一直钉在接缝上，跟着接缝走，不会停在已经离开的布上；
// - 切口：只到末剪的刃交点（刃尖），之后一毫米也不再长（N2 覆盖全部可见切口）；
// - 切口下面剩下的布：线已断开，"松布"——缝份片跟着旧布离开、越收越窄、外缘由实到虚（没有齐边，不是切口），平针松成弧线淡掉。不出现新的切口
function dragCommit(G, to, v) {
  const g = G.g, dr = G.dr, from = G.from, st = G.st, T = TL();
  const d0 = Math.abs(G.prog * g.W), rem = g.W - d0;
  const dur = clamp(rem / Math.max(v, 1.2), D.slow / 2, D.slow);
  const cutting = G.cutting;
  const y0 = G.py != null ? G.py : g.Y0, th0 = G.th || 4;
  const snap0 = D.stagger, snap1 = 2 * D.stagger, ringAt = 3 * D.stagger, fadeEnd = snap1 + D.fold;
  const total = cutting ? Math.max(dur, fadeEnd, ringAt + D.fold) : dur;
  let mx = G.mx, c = G.cut, prevT = 0;
  const thAt = tt => tt < snap0 ? lerp(th0, CHARGE, seg(tt, 0, snap0, E.inOut)) : CHARGE * (1 - seg(tt, snap0, snap1, E.out));
  NAV.page = from;                                  // commitPage 用 from → to
  commitPage(to, 'drag');
  NAV.lastTier = 'drag-commit';
  handleSew(to, 0);
  const h0 = +(handleOf(from).style.opacity || 1);
  runJob(total, tt => {
    const k = E.out(Math.min(1, tt / dur)), d = d0 + rem * k, bx = dr === 1 ? g.W - d : d;
    trackAt(G.base + dr * d);
    handleOf(from).style.opacity = (h0 * (1 - k)).toFixed(3);
    handleSew(to, seg(tt, total - D.fold, total));
    const lace = 1 - seg(tt, total - D.fold, total, E.out);
    if (!cutting) {
      st.paint({bx, cut: g.B, allow: false, slitTo: g.T, slitOp: 0, lace, laceH: g.H, lips: 0, op: 0});
      NAV.lastFrame = {t: tt, bx, track: d / g.W * 100, op: 0, scissors: 0};
      return;
    }
    const th = tt < snap1 ? thAt(tt) : 0;
    if (tt >= snap0 && tt <= snap1) mx = Math.max(mx, y0 + dcross(g, th));     // 只有末剪合拢经过的地方才算剪开
    c = cutStep(g, c, mx, tt - prevT, c > g.T + .5); prevT = tt;
    const op = tt < snap1 ? Math.max(G.op || 0, seg(tt, 0, D.anticip, E.out)) : 1 - seg(tt, snap1, fadeEnd, E.exit);
    const loose = seg(tt, snap1, total);            // 末剪合拢 = 线断：之后缝份片收窄、平针松开
    const flap = d * (1 - E.out(loose));         // 缝份片的宽：松手时盖到视口边（= d），线断后越收越窄，轨道到位时为 0
    const s = {bx, cut: c, allow: true, flap: tt < snap1 ? null : flap, loose: tt < snap1 ? 0 : Math.max(.001, loose), slitTo: c, lace,
               glow: 1 - seg(tt, snap1, snap1 + D.fold, E.out), sx: bx, py: y0, th, op,
               rs: 1 + .08 * Math.sin(Math.PI * seg(tt, snap1, snap1 + D.anticip, E.pop))};
    st.paint(s);
    if (tt >= ringAt) st.mist(s, total - ringAt);
    NAV.lastFrame = {t: tt, bx, cut: c, mx, cross: y0 + dcross(g, th), py: y0, th, op, track: d / g.W * 100, sx: bx,
                     slit: NAV.lastPaint.slitTo, clip: NAV.lastPaint.clipTo, scissors: 1, drag: 1};
  }, () => { st.remove(); settleTrack(); handleReset(from); handleReset(to); focusAfter(to, {}); }, true);
}
// 松手回弹：轨道 --d-base --ease-out 回原位；剪刀 --d-fold 淡出；被剪开的部分由针领路沿切口往上缝回（--d-base）
function dragBack(G) {
  const g = G.g, dr = G.dr, st = G.st, d0 = (G.prog || 0) * g.W, from = G.from;
  const rb0 = trackPx();
  const c0 = G.cut, th0 = G.th, py = G.py != null ? G.py : g.Y0, h0 = +(handleOf(from).style.opacity || 1);
  NAV.lastTier = 'drag-back';
  runJob(D.base, tt => {
    const k = E.out(tt / D.base), px = lerp(rb0, G.base, k), d = d0 * (1 - k), bx = dr === 1 ? g.W - d : d;
    trackAt(px);
    handleOf(from).style.opacity = lerp(h0, 1, k).toFixed(3);
    if (!G.cutting) {
      st.paint({bx, cut: g.B, allow: false, slitTo: g.T, slitOp: 0, lace: 1 - seg(tt, D.base - D.fold, D.base, E.out), laceH: g.H, lips: 0, op: 0});
      return;
    }
    const c = lerp(c0, g.T, E.sew(tt / D.base));
    st.paint({bx, cut: c, allow: true, slitTo: c, lace: (c > g.T + .5 ? 1 : 0) * (1 - seg(tt, D.base - D.fold, D.base, E.out)),
              glow: 1 - seg(tt, 0, D.fold, E.out), sx: bx, py, th: th0, op: (G.op || 0) * (1 - seg(tt, 0, D.fold, E.exit)), needle: c > g.T + 1});   // 橡皮筋时本来就没出剪刀
  }, () => { st.remove(); settleTrack(); handleReset(from); }, true);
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
  // ctrlKey = 捏合缩放；拖动中不理横扫（Tester 3）。针织成就页上同样能扫（N1 第 3、4 条：触控板横扫与滑动同语义）
  if (e.ctrlKey || NAV.block || (swOpen() ? swBlocked() : anyOverlay()) || (gest && gest.claimed)) return;
  let dx = e.deltaX, dy = e.deltaY;
  if (e.deltaMode === 1) { dx *= 16; dy *= 16; }
  if (Math.abs(dx) <= 1.5 * Math.abs(dy)) return;
  const now = MO.now();
  if (now - wCool < D.wheelCool) { wLast = now; return; }                 // 提交后冷却：吞掉惯性尾巴
  if (hScrollable(e.target, dx)) return;
  if (now - wLast > D.wheelGap) wAcc = 0;
  // N1：手指往右扫（内容跟手，deltaX < 0）= 切到另一页；往左扫不切屏，也不抵消已经累计的往右
  wLast = now; if (dx < 0) wAcc += dx;
  if (wAcc <= -100) {
    wAcc = 0; wCool = now;
    const sw = swOpen();
    NAV.go(other(NAV.page), sw ? 'swipe' : 'wheel');                     // 不跟手，直接播转场
  }
}, {passive: true});

// ---------- 键盘 ----------
const inField = el => !!(el && el.closest && el.closest('input, textarea, select, [contenteditable]:not([contenteditable=false]), [role=textbox]'));   // 分镜 0.6 T23（U3 r2 R7）
document.addEventListener('keydown', e => {
  const mod = isMac() ? e.metaKey : e.ctrlKey;
  if (!mod || e.altKey || e.shiftKey || inField(e.target)) return;
  if (document.querySelector('.modal.on')) return;
  let to = null;
  const sw = swOpen();
  if (e.key === 'ArrowLeft' || e.key === '1') to = 'music';
  else if (e.key === 'ArrowRight' || e.key === '2') to = 'party';
  else if (e.key === '3') { e.preventDefault(); if (window.SW && !sw) SW.open(); return; }   // U4：Ctrl/⌘+3 打开针织成就整页（取代 openHof）
  if (!to) return;
  if (sw && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) return;   // 页面里的方向键属于网格（带修饰键也不切屏）
  e.preventDefault();
  NAV.go(to, 'key');                              // 页面打开时：NAV.go 先关页面，再按键盘档切到对应的屏（键盘从不出剪刀）
});
// 接缝把手（N1 第 5 条：可发现的入口）：点击 = 切到另一页（启动后第一次 = 完整剪刀），Enter / Space = 键盘档；悬停预告剪口
for (const p of PAGES) {
  const h = handleOf(p);
  if (h) {
    h.addEventListener('click', e => NAV.go(h.dataset.to, e.detail === 0 ? 'key' : 'click', {fromHandle: true}));
    hoverPeek(h);
  }
}

// 把手悬停"预告剪口"（Improver"让它更好"第 1 条）：离指针最近的 3 针平针往旧布一侧（右）松开 2px，缝里露出 6px 高的一线切缝，
// 新屏一侧（左）内缘一道 --mist 光；进出都是 CSS 过渡（--d-fast --ease-out，高频、可打断）。只在精确指针 + 悬停时出现；
// 拖动开始时剪刀正好落在这一线上（py = 指针 y），预告随 .nav-drag 收起
function hoverPeek(h) {
  const svg = h.querySelector('svg');
  const mid = 'hpk-' + h.dataset.to;
  const defs = sv('defs', {}, svg), mask = sv('mask', {id: mid, maskUnits: 'userSpaceOnUse', x: 0, y: 0, width: 24, height: 120}, defs);
  sv('rect', {x: 0, y: 0, width: 24, height: 120, fill: '#fff'}, mask);
  const gap = sv('rect', {class: 'pk-gap', x: 9, y: 0, width: 6, height: 16.2, fill: '#000'}, mask);
  h.querySelector('.st').setAttribute('mask', `url(#${mid})`);
  const pk = sv('g', {class: 'peek', 'aria-hidden': 'true'}, svg);
  sv('rect', {class: 'pk-slit', x: 10.6, y: -3, width: 1.4, height: 6, rx: .7, style: 'fill:var(--bg-deep)'}, pk);
  sv('rect', {class: 'pk-mist', x: 10.2, y: -3, width: .8, height: 6, rx: .4, style: 'fill:var(--mist)'}, pk);
  const ls = sv('g', {class: 'pk-ls'}, pk);
  for (const dy of [-5.4, 0, 5.4]) sv('path', {d: `M12 ${dy - 1.5} Q13.2 ${dy} 12 ${dy + 1.5}`, style: 'stroke:var(--silver-lo);fill:none', 'stroke-width': 1.5, 'stroke-linecap': 'round'}, ls);
  pk.style.setProperty('--pk-x', '2px');
  const at = y => { const yy = clamp(y, 18, 102); pk.setAttribute('transform', `translate(0 ${yy.toFixed(2)})`); gap.setAttribute('y', (yy - 8.1).toFixed(2)); };
  at(60);
  h.addEventListener('pointermove', e => { const r = svg.getBoundingClientRect(); if (r.height) at((e.clientY - r.top) / r.height * 120); });
}

// ---------- 一次性提示布片（N1 第 6 条） ----------
// 首次启动或首次升级到 2.0.3 后出现一次（后端 general.nav_hint_v 默认 0；出现那一刻写 1，之后不再出现，设置里没有开关）。
// 分镜：启动画面收起后再等 --d-hold（首次启动的向导 / 整页开着时，等它们关掉）→ 0ms 布片在左缘把手右侧缝上（--d-cloth --ease-out，
// 从左 8px 进来）→ --d-fold 起把手处 --d-hint 的示意：小剪刀张开（--d-anticip）→ 两短剪往下剪出一线切缝（各 --d-cut，合拢 40%）→
// 剪刀连同切缝往右拉开 16px（--d-slow --ease-in-out）→ 停 → 最后 --d-fast 淡出，什么都不留。布片停到点"知道了"或第一次切屏为止。
// lite：布片只淡入（--d-lite），没有示意；off：瞬时出现。示意只播一次，之后没有任何循环（§3.5）
let hintEl = null;
NAV.hintMaybe = () => {
  const g = typeof SET !== 'undefined' && SET && SET.general;
  if (!g || g.nav_hint_v !== 0 || hintEl) return;
  MO.wait(D.splash + D.hold).then(() => (hintBlocked() ? hintWhenClear() : showHint()));
};
const hintBlocked = () => !!document.querySelector('.modal.on') || swOpen();
function hintWhenClear() {                // 向导（.modal）/ 整页开着：等它们关掉再出（只挂观察者，不轮询）
  const go = () => { if (hintBlocked()) return; mo.disconnect(); document.removeEventListener('sw:change', go); showHint(); };
  const mo = new MutationObserver(go);
  document.querySelectorAll('.modal').forEach(m => mo.observe(m, {attributes: true, attributeFilter: ['class']}));
  document.addEventListener('sw:change', go);
}
function hintText() {
  if (!hintEl) return;
  hintEl.querySelector('.tx').textContent = tr('nav_hint', {x: tr('nav_' + other(NAV.page))});
  hintEl.querySelector('.ok').textContent = tr('nav_hint_ok');
}
function showHint() {
  if (hintEl || SET.general.nav_hint_v !== 0) return;
  SET.general.nav_hint_v = 1;
  if (typeof api === 'function') api('settings_save', {general: {nav_hint_v: 1}}).catch(() => {});
  const el = hintEl = document.createElement('div');
  el.className = 'nav-hint'; el.dataset.noswipe = '';
  el.innerHTML = '<div class="in"><span class="tx" role="status"></span><button type="button" class="ok"></button></div>';
  screens.append(el);
  hintText();                             // 先挂上空的 live region 再写字，读屏才会念
  el.querySelector('.ok').addEventListener('click', hideHint);
  document.addEventListener('nav:change', hideHint);
  const lv = lvl(), inn = el.querySelector('.in');
  NAV.lastHint = {level: lv, demo: false};
  if (lv === 'off') return;
  inn.animate(lv === 'full' ? [{opacity: 0, transform: 'translateX(-8px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
              {duration: lv === 'full' ? D.cloth : D.lite, easing: MO.EC.out});
  if (lv === 'full') MO.wait(D.fold).then(() => { if (hintEl === el) hintDemo(); });
}
function hideHint() {
  const el = hintEl; if (!el) return;
  hintEl = null;
  document.removeEventListener('nav:change', hideHint);
  const back = el.contains(document.activeElement);
  const done = () => { el.remove(); if (back) { const h = handleOf(NAV.page); if (h) h.focus({preventScroll: true}); } };
  const lv = lvl();
  if (lv === 'off') return done();
  const dur = lv === 'full' ? D.base : D.lite;      // 出：--d-base（lite --d-lite）--ease-exit，只动透明度；收尾挂共享时钟（__moAdv 可推进）
  el.querySelector('.in').animate([{opacity: 1}, {opacity: 0}], {duration: dur, easing: MO.EC.exit, fill: 'forwards'});
  MO.wait(dur).then(done);
}
// 示意：.mo-layer 上一组节点（小剪刀 + 一线切缝），钉在当前屏把手的平针上；播完即删。切缝永远不超过刃交点（N2）
function hintDemo() {
  const h = handleOf(NAV.page), L = layer();
  if (!h || !L || !SH) return;
  const r = h.querySelector('svg').getBoundingClientRect(), k = r.height / 120;
  // 剪刀身长 = --shears-h 的下限 72（把手坐标，随把手缩放），够看清开合；两剪各往下 16、往右拉开 16
  const px = 72 * k, sc = px / (SH.bowtop + SH.bl), bl = SH.bl * sc, top = r.top;
  const x0 = Math.max(r.left + 12 * k, (SH.ext ? SH.ext.l : 0) * sc + 12);   // 包围盒离视口左边 ≥ 12px（同转场的几何验收）
  const y0 = top + SH.bowtop * sc, step = 16 * k, pull = 16 * k;
  const grp = sv('g', {class: 'nav-hint-demo', 'aria-hidden': 'true'}, L);
  const slit = sv('rect', {width: 2, height: 0, style: 'fill:var(--bg-deep)'}, grp);
  const glow = sv('rect', {width: 1, height: 0, style: 'fill:var(--mist)', opacity: .5}, grp);
  const n = shearsNode('big', px), sg = sv('g', {}, grp); sg.append(n.g);      // ≤ 100px → lod0 简化档（gate U1 第 9 条）
  const T0 = D.anticip, cl = .4 * D.cut, P0 = T0 + 2 * D.cut, P1 = P0 + D.slow, F0 = D.hint - D.fast;
  let deep = y0;                          // 切缝到过的最低处：从剪刀起手的支点开始，只在刃合拢经过之后往下长
  NAV.lastHint.demo = true;
  runHint(D.hint, t => {
    let th, y = y0;
    if (t < T0) th = 4 + (OPEN - 4) * E.out(t / T0);
    else if (t < P0) {
      const i = Math.min(1, Math.floor((t - T0) / D.cut)), ph = t - T0 - i * D.cut;
      y = y0 + step * (i + (ph < cl ? E.out(ph / cl) : 1));
      th = ph < cl ? OPEN * (1 - E.out(ph / cl)) : i === 1 ? 0 : OPEN * E.inOut((ph - cl) / (D.cut - cl));   // 第二剪合拢后不再张开
    } else { th = 0; y = y0 + 2 * step; }
    const cross = y + 1 + (bl - 1) * (1 - Math.min(th, OPEN) / OPEN);
    if (t >= T0) deep = Math.max(deep, Math.min(cross, y + bl));
    const dx = pull * seg(t, P0, P1, E.inOut), op = t < T0 ? E.out(t / T0) : 1 - seg(t, F0, D.hint, E.exit);
    sg.setAttribute('transform', `translate(${(x0 + dx).toFixed(2)} ${y.toFixed(2)}) scale(${sc.toFixed(4)})`); setOpen(n, th);
    for (const [e, w] of [[slit, 2], [glow, 1]]) {
      e.setAttribute('x', (x0 + dx - (e === slit ? w / 2 : w / 2 + 2)).toFixed(2)); e.setAttribute('y', y0.toFixed(2));
      e.setAttribute('height', Math.max(0, deep - y0).toFixed(2));
    }
    grp.setAttribute('opacity', op.toFixed(3));
    NAV.lastHintFrame = {t, th, y, cross, deep, dx, op};
  }, () => grp.remove());
}
function runHint(dur, step, done) {       // 和转场一样挂在共享时钟上（__moAdv 可冻结、逐帧推进），结束即退订
  const t0 = MO.now();
  MO.run(v => { const tt = v - t0; step(Math.min(tt, dur)); if (tt >= dur) { done(); return false; } });
}

// ---------- 启动 ----------
NAV.restore = page => {                    // 启动时回到 nav_page（首次 = 配乐），不播动画、不写回
  finishJob();
  NAV.page = PAGES.includes(page) ? page : 'music';
  setPageAttrs(NAV.page); settleTrack(); PAGES.forEach(handleReset);
};
NAV.restore(typeof SET !== 'undefined' && SET && SET.general ? SET.general.nav_page : 'music');
addEventListener('resize', () => { if (!job && !gest) settleTrack(); });
document.addEventListener('i18n:applied', () => { setPageAttrs(NAV.page); hintText(); });
}
