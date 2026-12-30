// E.13 主屏切换：配乐 ⇄ 组排。WS1（2.0.3，George 2026-12-08 追加，取代 N1 的跟手剪切）：
// 鼠标只有一种切法——在软件左半边起手、从左往右划一道。划过约 48px（以水平为主）后，圣洁剪（r3.5）在**起手点**张开待命，
// 一条裁缝粉笔线跟着指针画出来；拖动中什么都不切。松手时判定"一整道从左到右的划线"（ACCEPT）：不够 → 粉笔淡出、剪刀收起，什么都不发生；
// 够 → 剪刀从起手点沿粉笔线一路剪到终点（BACKLOG-2.2 0-b：3 短剪，第 3 剪张开蓄力到 42°，末剪最狠；圣雾光、线头 / 布屑），
// 停 --d-reveal-hold（缝里露出衬里），布沿剪口分成上下两片退开，露出另一页（cutAlong，剪 480 + 停 80 + 揭示 400 = 960ms）。针织成就整页上同样划：剪开的是整页本身，露出"另一页"（以下层页为基准）。
// 触控板横扫 / 启动后第一次点把手 = 同一刀，沿一条水平粉笔线（synthPath）；之后的点击、键盘、lite = 先退后进（swapSwitch，R-007 PR C）。
// 只用 token（MO.D / MO.E）；全部动效接 motion.js 的共享时钟（__moAdv 可冻结、逐帧推进）；只动 transform / opacity / 线段端点 / clip-path。
{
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
const OPEN = 30, READY = 36, CHARGE = 42;   // 张角：待命 / 短剪张到 30°；划线已经够长 = 36°（"可以剪了"）；末剪蓄力 42°
const ARM = 48;                             // 划过这么远（以水平为主）剪刀和粉笔才出现
// 松手判定（George 2026-12-08）：水平位移 ≥ max(240px, 35% 宽)；竖直偏移（终点，以及整条线离起手高度的最大偏移）≤ 35% 水平位移；
// 整体往右：往回（往左）走过的总路程 ≤ 25% 水平位移——手抖来回划永远不触发
const ACCEPT = {min: 240, frac: .35, slope: .35, back: .25};

const screens = $('#screens'), track = $('#track'), probe = $('.shears-probe'), live = $('#nav-live');
if (!screens || !track) throw new Error('nav.js: #screens / #track missing');
const PAGES = ['music', 'party'];
const scr = {music: $('#scr-music'), party: $('#scr-party')};
const handleOf = p => scr[p].querySelector('.seam-handle');
const layer = () => document.querySelector('.mo-layer');

// ---------- 剪刀素材（shears.js 的 SHEARS：一个文件三档 lod1 完整 / lod0 ≤ 100px 简化 / small 24px） ----------
let SH = null;
(window.SHEARS || Promise.reject()).then(sh => {
  SH = sh;
  // 量一次真实轮廓（支点为原点，素材单位）：左右最宽、刃尖最低、蝴蝶结最高，覆盖 0–42° 张角（末剪蓄力到 42°）
  const m = sv('svg', {width: 10, height: 10, style: 'position:absolute;left:-9999px;top:0;visibility:hidden'}, document.body);
  const n = shearsNode('big', 200); m.append(n.g);
  const ext = {l: 0, r: 0, t: SH.bowtop, b: SH.bl};
  for (const th of [0, 10, 20, OPEN, 36, CHARGE]) {
    setOpen(n, th); const b = n.g.getBBox();
    ext.l = Math.max(ext.l, -b.x); ext.r = Math.max(ext.r, b.x + b.width); ext.t = Math.max(ext.t, -b.y);
    if (th === 0) ext.b = Math.max(ext.b, b.y + b.height);        // 到底时是合拢的：只看 0° 的刃尖
  }
  m.remove(); SH.ext = ext;
}).catch(() => { SH = null; });                    // 素材读不到：转场照常（切口、布、轨道），只是没有剪刀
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
// 2.2 场景管理模式（manage.js）：沿粉笔圈剪一圈用同一把圣洁剪（≤ 100px = lod0 简化版）
NAV.shearsBig = px => (SH ? Object.assign(shearsNode('big', px), {open: (n, th) => setOpen(n, th), scale: px / ((SH.bowtop || 0) + (SH.bl || 1))}) : null);
let job = null, switchedOnce = false, gest = null;
const recent = [];                                  // 最近几次切换的时刻（MO.now），"10 秒内第 3 次起降档"
NAV.busy = () => !!job;

// ---------- 几何：量的是 #screens 里的布（顶栏下缘花边 → 底栏上缘花边） ----------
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
  const r = screens.getBoundingClientRect(), sh = probe.getBoundingClientRect().height;
  const bl = SH ? SH.bl : 26.47, bt = SH ? SH.bowtop : 31.81, ext = SH && SH.ext ? SH.ext : {l: 6, r: 6, t: bt, b: bl};
  const SC = sh / (bl + bt), T = Math.max(r.top, laceBottom()), B = Math.min(r.bottom, laceTop());
  return {L: r.left, R: r.right, T0: r.top, B0: r.bottom, T, B, W: r.width, H: B - T, sh, SC, bl: bl * SC, back: ext.t * SC};
}
const dcross = (g, th) => 4 + (g.bl - 4) * (1 - Math.min(th, OPEN) / OPEN);   // 刃交点在支点前方多远（≥ 30° → 4px，合拢 → 刃尖）

// 粉笔线 = 指针轨迹：夹进布里（花边之间）、3 点滑动平均去掉手抖的毛刺；剪刀按弧长走，切口按弧长长
function pathOf(pts, g) {
  const P = pts.map(([x, y]) => [clamp(x, g.L, g.R), clamp(y, g.T + 6, g.B - 6)]);
  const sm = P.map((p, i) => (i === 0 || i === P.length - 1 ? p : [(P[i - 1][0] + p[0] + P[i + 1][0]) / 3, (P[i - 1][1] + p[1] + P[i + 1][1]) / 3]));
  const S = [0];
  for (let i = 1; i < sm.length; i++) S.push(S[i - 1] + Math.hypot(sm[i][0] - sm[i - 1][0], sm[i][1] - sm[i - 1][1]));
  const len = S[S.length - 1];
  const at = s => {
    s = clamp(s, 0, len); let lo = 0, hi = S.length - 1;
    if (hi === 0) return sm[0].slice();
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (S[m] <= s) lo = m; else hi = m; }
    const k = S[hi] > S[lo] ? (s - S[lo]) / (S[hi] - S[lo]) : 0;
    return [lerp(sm[lo][0], sm[hi][0], k), lerp(sm[lo][1], sm[hi][1], k)];
  };
  const ang = s => { const a = at(s - 12), b = at(s + 12); return b[0] === a[0] && b[1] === a[1] ? 0 : Math.atan2(b[1] - a[1], b[0] - a[0]); };   // 切线（前后各 12px 取向，不跟毛刺抖）
  const d = 'M' + sm.map(p => p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' L');
  return {pts: sm, len, at, ang, d};
}
// 剪刀支点在粉笔线上的起点：就是起手点；只有起手点贴着视口左边、蝴蝶结会出视口时，才沿线往前挪到包围盒离边 ≥ 12px
function pivotStart(P, g) {
  for (let s = 0; s < P.len / 2; s += 4) { const [x] = P.at(s); if (x - g.back * Math.cos(P.ang(s)) >= 12) return s; }
  return P.len / 2;
}
// 松手判定（ACCEPT）；pts 是原始指针轨迹
function verdict(G, W) {
  const [x1, y1] = G.pts[G.pts.length - 1], dx = x1 - G.x0, dy = y1 - G.y0;
  const need = Math.max(ACCEPT.min, ACCEPT.frac * W);
  return {dx, dy, need, dev: G.dev, back: G.back,
          ok: dx >= need && Math.abs(dy) <= ACCEPT.slope * dx && G.dev <= ACCEPT.slope * dx && G.back <= ACCEPT.back * dx};
}

// ---------- 时间轴（全部由 token 推出；BACKLOG-2.2 0-b / ui-skill §4.1：压缩剪、拉长揭示） ----------
// 剪（0–480）：预备：剪刀张到 36°、往回收 6px（--d-anticip --ease-in-out）→ 3 次短剪（每次 2 × --d-snip：合 40% --ease-out 到 0°、开 60% --ease-in-out
// 到 30°；合拢时向前咬 ×1.6、张开时 ×.55）；第 3 次张开蓄力到 42° → 末剪（--d-snip --ease-out）刃尖到终点 → 铆钉"咔嚓"（--d-anticip --ease-pop）
// + 切口亮一次（--d-fold）+ 雾环 + 线头 / 布屑 → 剪刀 --d-fold 淡出（顺着线再滑 10px）。
// 停顿（480–560，--d-reveal-hold）：两片布只分开 --reveal-gap（--d-anticip 内撕开），缝里露出静止的衬里（--lining）。
// 揭示（560–960，--d-reveal）：两片布 --ease-out 上下退开（剪口两端的布最多晚 --d-anticip），衬里不动（视差）、--d-fold 内淡出，
// 新屏 scale(--reveal-scale → 1) --ease-out、--bg-deep 遮罩 opacity --reveal-veil → 0（ui-skill §4.1：.2 → 0；r1 是 .6，新屏发灰太久）。
// （review r1：原来用 --ease-in-out，停顿 80ms 后布又几乎不动 ~100ms、衬里盖到 ~800ms，标题 720–750ms 才可读；改 --ease-out + 衬里 --d-fold 后 640–670ms 可读）
// 输入（§3.4"只作用在看得见的东西上"）：open 前按下 = 跳到终态、这一下不激活任何东西；open 起按在缝里 = 跳到终态并落在新屏上，缝外 = 跳到终态并吞掉。end（960）静止，什么都不留
// 揭示的三个几何 / 透明度 token（:root，不是时长）：停顿时两片布之间的缝（px，6–10）、新屏起始缩放、遮罩起始透明度。每次开剪读一次
const revealTok = () => { const cs = getComputedStyle(document.documentElement), n = (k, d) => { const v = parseFloat(cs.getPropertyValue(k)); return isFinite(v) ? v : d; };
  return {gap: n('--reveal-gap', 10), scale: n('--reveal-scale', 1), veil: n('--reveal-veil', 0)}; };
function cutTL() {
  const a = D.anticip, c = 2 * D.snip, ph = [{t0: 0, t1: a, th: READY, e: E.inOut, w: 0}];
  let t = a;
  for (let i = 0; i < 3; i++) {
    ph.push({t0: t, t1: t + .4 * c, th: 0, e: E.out, w: 1.6, close: 1});
    ph.push({t0: t + .4 * c, t1: t + c, th: i < 2 ? OPEN : CHARGE, e: E.inOut, w: .55});
    t += c;
  }
  ph.push({t0: t, t1: t + D.snip, th: 0, e: E.out, w: 1.6, close: 1, last: 1});
  const fin = t + D.snip, open = fin + D.revealHold;
  // 雾环（次要动作，晚 --stagger）跟着剪刀和衬里一起收：open + --d-fold 前退完，不压在揭示后半段的新屏上
  return {ph, fin, open, end: open + D.reveal, fade0: fin + a, fade1: fin + a + D.fold, ring: fin + D.stagger, ringEnd: open + D.fold};
}

// ---------- 画面（.mo-layer 上的一组节点；结束即删） ----------
// 粉笔：一道 --lace 的实线（裁缝粉笔划的裁线；不是"未拥有"的粉笔虚线），下面垫一道 --bg-deep 的晕，任何底色上都看得清。
// 切口：--bg-deep 的缝 + 缝里一线圣雾白（--mist）；剪口后面的粉笔被剪掉（dash 只露出切口前方那一段）。
// 分开：两片布的边各带一道投在新页上的影子、一线 --silver-lo 布边、一线圣雾光和毛边。剪刀两半绕支点开合（同 r3.5 游戏模型）
let clipN = 0;
function cutStage(g, kind) {
  const L = layer(), root = sv('g', {class: 'nav-cut'}, L), id = 'nav-glow-' + (++clipN);
  const edges = sv('g', {opacity: 0}, root), ed = {};
  for (const k of ['top', 'bot']) {
    ed[k] = {
      shade: sv('path', {style: 'stroke:var(--bg-deep);fill:none', 'stroke-width': 14, 'stroke-linejoin': 'round', opacity: .42}, edges),
      lit: sv('path', {style: 'stroke:var(--mist);fill:none', 'stroke-width': 7, 'stroke-linejoin': 'round', opacity: 0}, edges),   // M1：剪开的布边带一道圣雾光晕
      rim: sv('path', {style: 'stroke:var(--mist);fill:none', 'stroke-width': 1.2, 'stroke-linejoin': 'round'}, edges),
      line: sv('path', {style: 'stroke:var(--silver-lo);fill:none', 'stroke-width': 1, 'stroke-linejoin': 'round'}, edges),
      fray: sv('path', {style: 'stroke:var(--silver-lo);fill:none', 'stroke-width': .8, 'stroke-linecap': 'round'}, edges),
    };
  }
  const line = (style, w, op) => sv('path', {style: style + ';fill:none', 'stroke-width': w, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: op}, root);
  const halo = line('stroke:var(--bg-deep)', 5, 0), chalk = line('stroke:var(--lace)', 2, 0);
  // M1（R203）：切口光加宽、加亮（7px .15–.7 → 10px .3–.95），末剪时整条线再闪一次（flare，--d-fold 内亮起退掉）
  const flare = line('stroke:var(--mist)', 12, 0);
  const glow = line(`stroke:url(#${id})`, 10, 0), slit = line('stroke:var(--bg-deep)', 2.4, 0), core = line('stroke:var(--mist)', 1.4, 0);
  const lg = sv('linearGradient', {id, gradientUnits: 'userSpaceOnUse'}, root);    // 圣雾光：切口前沿最亮，往后退淡
  sv('stop', {offset: 0, style: 'stop-color:var(--mist)', 'stop-opacity': .3}, lg); sv('stop', {offset: 1, style: 'stop-color:var(--mist)', 'stop-opacity': .95}, lg);
  const bitsG = sv('g', {}, root);
  // 末剪闪光（M1）：铆钉上一团白 → --mist 的径向光，直径 1.5 × 剪刀身长；垫在剪刀下面，剪刀轮廓压在光上更清楚
  let flash = null;
  if (SH && kind) {
    const fid = id + '-f', rg = sv('radialGradient', {id: fid}, root);
    for (const [o, c, a] of [[0, 'text', 1], [.18, 'mist', .85], [.45, 'lace', .32], [1, 'lace', 0]]) sv('stop', {offset: o, style: `stop-color:var(--${c})`, 'stop-opacity': a}, rg);
    flash = sv('circle', {r: (.75 * g.sh).toFixed(1), fill: `url(#${fid})`, opacity: 0}, root);
  }
  let sh = null, shG = null, mist = null, mistHalf = 0, P = null;
  if (SH && kind) { sh = shearsNode(kind, g.sh); shG = sv('g', {opacity: 0}, root); shG.append(sh.g); }
  const st = {
    root, sh,
    get path() { return P; },
    setPath(p) { P = p; for (const e of [halo, chalk, flare, glow, slit, core]) e.setAttribute('d', p.d); },
    // s：chalk（粉笔透明度）、cut（切口长，弧长 px；粉笔只露出它前面的部分）、slit / glow（切口与圣雾光透明度）、
    //    sx / sy / ang（支点视口坐标、朝向弧度）、th、op、rs（剪刀）
    paint(s) {
      const len = P ? P.len : 0, c = clamp(s.cut || 0, 0, len);
      halo.setAttribute('opacity', (.3 * s.chalk).toFixed(3)); chalk.setAttribute('opacity', (.88 * s.chalk).toFixed(3));
      for (const e of [halo, chalk]) { e.setAttribute('stroke-dasharray', `${(len + 1).toFixed(1)} ${(len + 1).toFixed(1)}`); e.setAttribute('stroke-dashoffset', (-c).toFixed(1)); }
      for (const e of [slit, core, glow, flare]) e.setAttribute('stroke-dasharray', `${c.toFixed(1)} ${(len + 20).toFixed(1)}`);
      slit.setAttribute('opacity', c > .5 ? (s.slit ?? 1).toFixed(3) : 0); core.setAttribute('opacity', c > .5 ? Math.min(1, (s.slit ?? 1) + (s.flare || 0)).toFixed(3) : 0);
      glow.setAttribute('opacity', c > .5 ? (s.glow || 0).toFixed(3) : 0);
      flare.setAttribute('opacity', c > .5 ? (.55 * (s.flare || 0)).toFixed(3) : 0);
      if (flash) {
        flash.setAttribute('opacity', (s.flash || 0).toFixed(3));
        if (s.flash > 0) flash.setAttribute('transform', `translate(${s.fx.toFixed(2)} ${s.fy.toFixed(2)}) scale(${(s.fs || 1).toFixed(3)})`);
      }
      if (P && c > .5) { const a = P.at(0), b = P.at(c); lg.setAttribute('x1', a[0]); lg.setAttribute('y1', a[1]); lg.setAttribute('x2', b[0] + .01); lg.setAttribute('y2', b[1]); }
      if (shG) {
        shG.setAttribute('opacity', (s.op || 0).toFixed(3));
        if (s.op > 0) { shG.setAttribute('transform', `translate(${s.sx.toFixed(2)} ${s.sy.toFixed(2)}) rotate(${(s.ang * 180 / Math.PI - 90).toFixed(2)}) scale(${g.SC.toFixed(4)})`); setOpen(sh, s.th, s.rs || 1); }
        if (mist) mist.style.transform = `translate(${(s.sx - mistHalf).toFixed(2)}px,${(s.sy - mistHalf).toFixed(2)}px)`;   // 尺寸建环时就定了：不再每帧读 offsetWidth（强制布局）
      }
      NAV.lastPaint = {cut: c, len, chalkFrom: c, op: s.op || 0};
    },
    // 分开：top / bot = 每列的边（视口 y）；xs = 列的视口 x；k = 分开程度（影子随它退淡）
    edges(xs, top, bot, k, rim, gap) {
      edges.setAttribute('opacity', 1);
      const pl = ys => 'M' + xs.map((x, i) => x.toFixed(1) + ' ' + ys[i].toFixed(1)).join(' L');
      for (const [key, ys, dir] of [['top', top, 1], ['bot', bot, -1]]) {
        const e = ed[key];
        e.line.setAttribute('d', pl(ys));
        e.shade.setAttribute('d', pl(ys.map(y => y + dir * 7))); e.shade.setAttribute('opacity', (.42 * clamp(gap / 28, 0, 1) * (1 - .6 * k)).toFixed(3));   // 缝还窄时影子不压到对面那片布上
        e.rim.setAttribute('d', pl(ys.map(y => y + dir * .6))); e.rim.setAttribute('opacity', rim.toFixed(3));
        e.lit.setAttribute('d', pl(ys.map(y => y - dir * 4))); e.lit.setAttribute('opacity', (.32 * rim).toFixed(3));   // 0-b：光晕整条压在布边里，停顿时的窄缝留给衬里
        let f = '';                                       // 毛边：每列一簇短纱线斜着探进缝里（同一个种子，随边走）
        for (let i = 1; i < xs.length - 1; i++) {
          const h = (i * 7919 + (dir > 0 ? 13 : 71)) % 97 / 97, len = 2 + h * 3.2;
          f += `M${xs[i].toFixed(1)} ${ys[i].toFixed(1)} l${(h * 3 - 1.5).toFixed(1)} ${(dir * len).toFixed(1)} `;
        }
        e.fray.setAttribute('d', f); e.fray.setAttribute('opacity', (1 - .7 * k).toFixed(3));
      }
    },
    // 线头 / 布屑（每帧按发射参数算位置；弧线 = 抛出 + 重力）
    bits(list, t) {
      while (bitsG.childElementCount < list.length) {
        const b = list[bitsG.childElementCount];
        // 布屑：一小片带蕾丝边的布（末剪 ×2 大，M1）；线头：一根弯的纱线（末剪长 12–22px、1.6px 粗）
        if (b.cloth) sv('path', {d: 'M-3 -2 L2.6 -2.6 L3.4 1.6 L-2.2 2.4 Z', transform: `scale(${b.sz.toFixed(2)})`, style: 'fill:var(--lace);fill-opacity:.42;stroke:var(--mist)', 'stroke-width': 1, 'stroke-opacity': .9, 'vector-effect': 'non-scaling-stroke'}, sv('g', {}, bitsG));
        else sv('path', {d: `M0 ${-b.len / 2} Q${(b.len * .16).toFixed(1)} 0 0 ${b.len / 2}`, style: `stroke:${b.col};fill:none`, 'stroke-width': b.w, 'stroke-linecap': 'round'}, sv('g', {}, bitsG));
      }
      list.forEach((b, i) => {
        const n = bitsG.children[i], tau = clamp(t - b.t0, 0, b.life);
        if (t < b.t0) { n.setAttribute('opacity', 0); return; }
        const fly = tau * (1 - .5 * tau / b.life);         // 抛出后匀减速（空气阻力）：起手快、落地前慢，再叠上重力
        const x = b.x + b.vx * fly, y = b.y + b.vy * fly + .5 * b.gy * tau * tau;
        n.setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)}) rotate(${(b.r0 + b.vr * tau).toFixed(1)})`);
        n.setAttribute('opacity', (seg(tau, 0, D.instant / 4, E.out) * (1 - seg(tau, b.life * .55, b.life, E.inOut))).toFixed(3));
      });
    },
    // 末剪合拢后铆钉上的雾环（"生效那一刻"，只作次要动作）。宿主跟着铆钉走，结束即删
    mist(s, dur) {
      if (mist || !shG || s.op <= 0) return;
      const hs = g.sh * .56;                    // M1：雾环直径 = 1.42 × hs ≈ 0.8 × 剪刀身长（原 0.43）
      mistHalf = hs / 2;
      mist = document.createElement('div');
      mist.className = 'nav-mist'; mist.setAttribute('aria-hidden', 'true');
      mist.style.cssText = `position:fixed;width:${hs.toFixed(1)}px;height:${hs.toFixed(1)}px;pointer-events:none;z-index:96;left:0;top:0;transform:translate(${(s.sx - hs / 2).toFixed(2)}px,${(s.sy - hs / 2).toFixed(2)}px)`;
      document.body.append(mist);
      const m = mist;
      MO.mistRing(m, {dur, size: hs, peak: .8, at: .22, bold: true, grow: [.6, 1.3]}).then(() => { m.remove(); if (mist === m) mist = null; });
    },
    remove() { root.remove(); if (mist) { mist.remove(); mist = null; } },
  };
  return st;
}
// 粉笔 / 剪刀独立淡出（lite、降档、键盘入口接手时）：挂共享时钟，结束即删
function fadeStage(st, dur) {
  if (!st) return;
  if (!(dur > 0)) return st.remove();                       // off：瞬时，不留节点
  const t0 = MO.now(), op0 = +(st.root.getAttribute('opacity') || 1);
  MO.run(v => {
    const k = Math.min(1, (v - t0) / dur);
    st.root.setAttribute('opacity', (op0 * (1 - E.out(k))).toFixed(3));
    if (k >= 1) { st.remove(); return false; }
  });
}

// 剪开（cutTL：剪 480 + 停 --d-reveal-hold + 揭示 --d-reveal = 960ms）：剪刀从起手点沿粉笔线剪到终点，布沿剪口分成上下两片退开，露出另一页。
// piece = 被剪的那块布：普通情况是旧屏（新屏同一帧垫到它下面），针织成就整页开着时是整页本身（下层轨道同一帧放到目标页）
function cutAlong(from, to, P, o) {
  const g = o.g || geo(), T = cutTL(), RV = revealTok(), st = o.st || cutStage(g, 'big');
  if (!o.st || !st.path) st.setPath(P);
  const fresh = !o.st;                                     // 横扫 / 第一次点把手：粉笔线和剪刀在预备段里一起出现
  const sw = o.sw ? document.getElementById('sw') : null;
  const sP = pivotStart(P, g), sEnd = Math.max(sP, P.len - g.bl), th0 = o.th != null ? o.th : OPEN;
  // 支点弧长：预备往回收 6px，之后按"合拢 ×1.6 / 张开 ×.55"把剩下的距离分到各段（合拢段 --ease-out，张开段匀速）
  const wsum = T.ph.reduce((s, p) => s + (p.t1 - p.t0) * p.w, 0), knots = [];
  let acc = sP - 6;
  for (const p of T.ph) {
    if (!p.w) { knots.push([p, sP, sP - 6]); continue; }
    const b = acc + (sEnd - sP + 6) * (p.t1 - p.t0) * p.w / wsum; knots.push([p, acc, b]); acc = b;
  }
  const pivot = t => {
    if (t >= T.fin) return sEnd + 10 * seg(t, T.fade0, T.fade1, E.out);          // 末剪后顺着线再滑一点（跟随）
    const [p, a, b] = knots.find(([q]) => t < q.t1) || knots[knots.length - 1];
    return lerp(a, b, (p.close ? E.out : p.w ? E.lin : E.out)(seg(t, p.t0, p.t1)));
  };
  const theta = t => {
    let prev = th0;
    for (const p of T.ph) { if (t < p.t1) return lerp(prev, p.th, p.e(seg(t, p.t0, p.t1))); prev = p.th; }
    return 0;
  };
  const closing = t => T.ph.some(p => p.close && t >= p.t0 && t <= p.t1);
  // 切口（弧长）：只在合拢时长到刃交点（N2：可见切口永远不超过刃交点），1ms 一格预先算好
  const tab = []; let c = 0;
  for (let t = 0; t <= T.end; t++) { if (closing(t)) c = Math.max(c, Math.min(P.len, pivot(t) + dcross(g, theta(t)))); tab.push(c); }
  const cutAt = t => tab[clamp(Math.round(t), 0, tab.length - 1)];
  // 线头 / 布屑：每次合拢结束在切口前沿两侧各一根；末剪（M1：数量、长度都加倍）12 根线头 + 6 片布屑，从刃交点往两侧法线方向炸开、
  // 往前带一点，抛出后匀减速 + 重力落下，寿命到转场结束（end）为止。尺寸随剪刀身长缩放（960 宽 ≈ 0.8、1440 宽 ≈ 1）
  const bits = []; let seed = 7;
  const rnd = () => (seed = (seed * 9301 + 49297) % 233280) / 233280, cols = ['var(--silver)', 'var(--lace)', 'var(--gwen-hi)', 'var(--mist)'];
  const bk = clamp(g.sh / 200, .75, 1.25);
  for (const p of T.ph.filter(q => q.close)) {
    const at = P.at(cutAt(p.t1)), a = P.ang(cutAt(p.t1)), n = p.last ? 18 : 2, life = p.last ? T.end - p.t1 : D.slow;
    for (let i = 0; i < n; i++) {
      const side = i % 2 ? 1 : -1, v = (p.last ? .42 + rnd() * .3 : .1 + rnd() * .08) * (p.last ? bk : 1), spread = (rnd() - .5) * (p.last ? 1.8 : .9);
      const cloth = !!p.last && i >= 12, nk = p.last ? .5 + rnd() : 1;    // 末剪：法线分量也随机，炸成一把扇形而不是两簇
      bits.push({t0: p.t1, life: cloth ? life : life * (.8 + .2 * rnd()), x: at[0], y: at[1],
                 vx: v * (Math.cos(a) * (.35 + spread) - nk * side * Math.sin(a)), vy: v * (Math.sin(a) * (.35 + spread) + nk * side * Math.cos(a)) - .05,
                 gy: cloth ? .0012 : .0009, r0: rnd() * 180, vr: side * (.3 + rnd() * .5) * (p.last ? 1.6 : 1),
                 len: (p.last ? 12 + rnd() * 10 : 6 + rnd() * 5) * (p.last ? bk : 1), w: p.last ? 1.6 : 1.1, sz: 2 * bk, col: cols[i % cols.length], cloth});
    }
  }
  // 分开的剖面：每 12px 一列；剪口范围内沿粉笔线，两端外面按端点高度水平延长；两端外面的布晚一点撕开（离剪口越远越晚，最多 --d-anticip）
  const xs = [], yc = [], dl = [];
  const [xa] = P.pts[0], [xb] = P.pts[P.pts.length - 1], lo = Math.min(xa, xb), hi = Math.max(xa, xb), far = Math.max(1, lo - g.L, g.R - hi);
  for (let x = g.L; x < g.R + 12; x += 12) {
    const xx = Math.min(x, g.R); xs.push(xx);
    let best = P.pts[0], bd = 1e9;
    for (const q of P.pts) { const d = Math.abs(q[0] - xx); if (d < bd) { bd = d; best = q; } }
    yc.push(xx < lo ? P.pts[xa <= xb ? 0 : P.pts.length - 1][1] : xx > hi ? P.pts[xa <= xb ? P.pts.length - 1 : 0][1] : best[1]);
    dl.push(D.anticip * Math.max(0, lo - xx, xx - hi) / far);
  }
  // 被剪的那块布的位置在开剪前量一次（R203：原来在末剪那一帧写完 clip / z-index 后再读，每刀一次强制布局）
  const pieceR = (sw || scr[from]).getBoundingClientRect();
  let under = null;
  const lay = () => {                                     // 末剪合拢那一刻：另一页垫到下面（同一帧，看不见变化）
    if (under) return;
    let piece = sw, other_ = null;
    if (sw) settleTrack();
    else { piece = scr[from]; other_ = scr[to]; other_.style.transform = `translateX(${from === 'music' ? '-100%' : '100%'})`; other_.style.zIndex = 1; other_.style.clipPath = 'inset(50% 0 50% 0)'; piece.style.zIndex = 2; }
    // 0-b：新屏上盖两层——--bg-deep 遮罩 + 静止的衬里（只在缝里看得见：普通情况跟着新屏的 clip-path，整页情况被整页本身挡住）
    const mk = c => { const e = document.createElement('div'); e.className = c; e.setAttribute('aria-hidden', 'true'); scr[to].append(e); return e; };
    under = {piece, other: other_, r: pieceR, veil: mk('nav-veil'), lining: mk('nav-lining'), to: scr[to], tx: other_ ? other_.style.transform + ' ' : ''};
  };
  const unlay = () => {
    if (!under) return;
    under.piece.style.clipPath = ''; under.piece.style.zIndex = '';
    under.to.style.transform = '';                       // 新屏的 translateX（普通情况）/ scale（两种情况）
    if (under.other) { under.other.style.zIndex = ''; under.other.style.clipPath = ''; }
    under.veil.remove(); under.lining.remove();
    under = null;
  };
  // 输入只作用在看得见的东西上（ui-skill §3.4 / §4.1，review r1 #3）：
  //   open 之前（剪 + 停顿，衬里不透明盖着缝）：按在 #screens 任何地方 = 跳到终态，这一下什么都不激活（整次按压连同 click 吞掉，不重放）；
  //   open 起（衬里开始淡出）：按在缝里（命中新屏）= 跳到终态，这一下照常落在新屏上；按在缝外（旧布 / 针织成就整页）= 跳到终态并吞掉
  let live = false;
  const onPress = e => {
    if (job !== cut) return;
    const tg = e.target, inSlit = live && tg instanceof Element && scr[to].contains(tg);
    finishJob();
    if (!inSlit) dropPress(e);
  };
  screens.addEventListener('pointerdown', onPress, true);
  handleSew(to, 0);
  const lastBits = bits.filter(b => b.t0 === T.fin);
  NAV.lastCut = {len: P.len, start: P.at(0), end: P.at(P.len), sP, sEnd, bl: g.bl, sh: g.sh, sw: !!sw, fin: T.fin, open: T.open, end_: T.end,
                 snip: {threads: lastBits.filter(b => !b.cloth).length, cloth: lastBits.filter(b => b.cloth).length, minLen: Math.min(...lastBits.filter(b => !b.cloth).map(b => b.len))}};
  const cut = runJob(T.end, tt => {
    live = tt >= T.open;
    const s = pivot(tt), [x, y] = P.at(s), a = P.ang(s), th = theta(tt), cut = cutAt(tt);
    const op = tt < T.fade0 ? (fresh ? seg(tt, 0, D.anticip, E.out) : 1) : 1 - seg(tt, T.fade0, T.fade1, E.inOut);   // 原地淡出（不离开屏幕）：--ease-in-out，不用 --ease-exit（它会停住再突然消失）
    const rs = 1 + .1 * Math.sin(Math.PI * seg(tt, T.fin, T.fin + D.anticip, E.pop));      // 末剪的"咔嚓"落在铆钉上
    const pulse = T.ph.filter(p => p.close && tt >= p.t1).reduce((m, p) => Math.max(m, (p.last ? 1 : .55) * (1 - seg(tt, p.t1, p.t1 + D.fold, E.out))), 0);
    const glow = tt < T.fin ? .45 + .55 * pulse : (1 - seg(tt, T.fin, T.open, E.out)) * (.45 + .55 * pulse);   // 0-b：停顿结束前退掉，缝里看得见衬里
    const chalk = fresh ? seg(tt, 0, D.anticip, E.out) : 1;
    // M1 末剪：刃合拢的最后一帧铆钉上白光一闪（--d-anticip 内放大、退掉）；整条切口同时亮起，--d-fold 内退掉
    const flash = seg(tt, T.fin - D.anticip / 4, T.fin, E.out) * (1 - seg(tt, T.fin, T.fin + D.anticip, E.inOut));
    const flare = seg(tt, T.fin - D.anticip / 4, T.fin, E.out) * (1 - seg(tt, T.fin, T.fin + D.fold, E.out));   // 剪口亮一次：末剪合拢起 --d-fold（§4.1）
    const sOut = {chalk, cut, slit: 1 - seg(tt, T.fin, T.fin + D.fold, E.out), glow, sx: x, sy: y, ang: a, th, op, rs,
                  flash: flash * op, fx: x, fy: y, fs: .55 + .5 * E.out(seg(tt, T.fin - D.anticip / 4, T.fin + D.anticip)), flare};
    st.paint(sOut);
    st.bits(bits, tt);
    if (tt >= T.ring) st.mist(sOut, T.ringEnd - T.ring);                   // M1 雾环：ring → open + --d-fold（520–680ms），揭示后半段前已收完，不压在新屏上
    let k = 0;
    if (tt >= T.fin) {
      lay();
      const r = under.r, top = [], bot = [], poly = [];
      const span = T.end - T.open - D.anticip;            // 揭示：每列 --d-reveal − --d-anticip（两端最多晚 --d-anticip），到 end 全部退开
      for (let i = 0; i < xs.length; i++) {
        const kk = E.out(seg(tt - T.open - dl[i], 0, span)), pop = RV.gap / 2 * E.out(seg(tt - T.fin - dl[i], 0, D.anticip));
        top.push(yc[i] - pop - (yc[i] - (r.top - 24)) * kk); bot.push(yc[i] + pop + (r.bottom + 24 - yc[i]) * kk);
        k = Math.max(k, kk);
      }
      // 剪下的布：上片 = 剪口以上，下片 = 剪口以下；中间的缝露出下面的页（clip-path，只改裁切，不重排）
      const lx = v => v - r.left, ly = v => v - r.top, pt = (x, y) => `${x.toFixed(1)}px ${y.toFixed(1)}px`, xr = lx(g.R) + 2;
      poly.push(pt(-2, -2), pt(xr, -2));
      for (let i = xs.length - 1; i >= 0; i--) poly.push(pt(i === xs.length - 1 ? xr : lx(xs[i]), ly(top[i])));
      poly.push(pt(-2, ly(top[0])), pt(-2, ly(bot[0])));
      for (let i = 0; i < xs.length; i++) poly.push(pt(i === xs.length - 1 ? xr : lx(xs[i]), ly(bot[i])));
      poly.push(pt(xr, ly(r.bottom) + 2), pt(-2, ly(r.bottom) + 2));
      under.piece.style.clipPath = `polygon(${poly.join(',')})`;
      // 新页只露在缝里（两页的卡片都是半透明布：不裁的话旧页的卡片底下会透出新页的字）
      // 新屏 scale(--reveal-scale → 1)（中心为原点）：clip-path 在缩放前的坐标里，所以缝的多边形按 1 / sc 反算回去，缝的位置和布边严丝合缝
      const sc = lerp(RV.scale, 1, E.out(seg(tt, T.open, T.end))), cx = r.width / 2, cy = r.height / 2;
      under.to.style.transform = `${under.tx}scale(${sc.toFixed(4)})`;
      under.lining.style.transform = `scale(${(1 / sc).toFixed(4)})`;      // 衬里反向缩放：看上去一动不动（视差）
      if (under.other) {
        const gp = [], ux = v => cx + (v - cx) / sc, uy = v => cy + (v - cy) / sc;
        for (let i = 0; i < xs.length; i++) gp.push(pt(ux(i === 0 ? -2 : i === xs.length - 1 ? xr : lx(xs[i])), uy(ly(top[i]))));
        for (let i = xs.length - 1; i >= 0; i--) gp.push(pt(ux(i === 0 ? -2 : i === xs.length - 1 ? xr : lx(xs[i])), uy(ly(bot[i]))));
        under.other.style.clipPath = `polygon(${gp.join(',')})`;
      }
      st.edges(xs, top, bot, k, 1 - seg(tt, T.fin, T.end, E.out), Math.min(...bot.map((b, i) => b - top[i])));
      // 衬里：停顿时不动、不透明；揭示一开始布从它上面退开（视差），--d-fold 内淡出，不挡住缝里的新屏；遮罩 --reveal-veil → 0 跟到 end（新屏从 --bg-deep 里显出）
      under.lining.style.opacity = (1 - seg(tt, T.open, T.open + D.fold, E.out)).toFixed(3);
      under.veil.style.opacity = (RV.veil * (1 - seg(tt, T.open, T.end, E.out))).toFixed(3);
      handleOf(from).style.opacity = (1 - k).toFixed(3);
      handleSew(to, seg(tt, T.end - D.fold, T.end));
    }
    NAV.lastFrame = {t: tt, s, x, y, ang: a, th, op, cut, cross: Math.min(P.len, s + dcross(g, th)), k, clip: !!under, scissors: st.sh ? 1 : 0, bits: bits.filter(b => tt >= b.t0 && tt < b.t0 + b.life).length,
                     flash: sOut.flash, flare};
  }, () => {
    screens.removeEventListener('pointerdown', onPress, true);
    st.remove(); unlay();
    if (sw && window.SW && SW.isOpen()) SW.close({instant: true});
    settleTrack(); handleReset(from); handleReset(to); focusAfter(to, o.opts || {});
  });
}

// 吞掉一整次按压：这次 pointerdown 之后的 mousedown / pointerup / mouseup / click（含右键、双击）都不派发给页面，也不重放到终态的界面上。
// 到 click（或 contextmenu）为止；松手后没有 click（拖出去松手）就在 --d-instant 后撤掉；下一次按下一定是新的按压
function dropPress(e) {
  e.preventDefault(); e.stopImmediatePropagation();
  const kinds = ['mousedown', 'pointerup', 'mouseup', 'click', 'auxclick', 'dblclick', 'contextmenu'];
  let on = true;
  const off = () => { if (!on) return; on = false; for (const k of kinds) removeEventListener(k, eat, true); removeEventListener('pointerdown', off, true); };
  const eat = ev => {
    ev.preventDefault(); ev.stopImmediatePropagation();
    if (ev.type === 'click' || ev.type === 'auxclick' || ev.type === 'contextmenu') off();
    else if (ev.type === 'pointerup') MO.wait(D.instant).then(off);
  };
  for (const k of kinds) addEventListener(k, eat, true);
  addEventListener('pointerdown', off, true);
}

// 松手不算数：粉笔 --d-base 淡出；剪刀先合上（--d-fold --ease-out）、往回收 10px、淡出（--ease-exit）。什么都不切、轨道不动
function retract(G) {
  const st = G.st, P = st.path, g = G.g, s0 = P ? pivotStart(P, g) : 0, th0 = G.th, op0 = G.op;
  const lv = lvl(), dur = lv === 'lite' ? D.lite : D.base;
  NAV.lastTier = 'retract';
  if (lv === 'off') { st.remove(); return; }
  runJob(dur, tt => {
    const [x, y] = P.at(s0), a = P.ang(s0), back = 10 * seg(tt, 0, dur, E.out);
    st.paint({chalk: 1 - seg(tt, 0, dur, E.out), cut: 0, sx: x - back * Math.cos(a), sy: y - back * Math.sin(a), ang: a,
              th: th0 * (1 - seg(tt, 0, D.fold, E.out)), op: op0 * (1 - seg(tt, D.anticip, dur, E.inOut))});   // 同上：原地收起，不出现"停住再突然消失"
  }, () => st.remove());
}

// 轨道顺序（N1）：静止时配乐在左、组排在右。鼠标转场开始前把旧屏排到右半、新屏排到左半——从配乐出发时反转（#track.rev），
// 同一帧把轨道放到 −一屏宽，画面不变；之后所有转场都是"接缝从左缘往右走"。结束时 settleTrack 排回静止顺序（画面同样不变）
let rev = false;
function setRev(on) { rev = on; track.classList.toggle('rev', on); }
const other = p => (p === 'music' ? 'party' : 'music');
function settleTrack() {                  // 静止态用百分比，窗口改大小时不用重算
  setRev(false);
  track.style.transform = NAV.page === 'party' ? 'translateX(-50%)' : '';
  track.style.willChange = ''; screens.scrollLeft = 0;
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
  labelHandles(); tabsTo(page);
}
// ---------- R-007 B1：顶栏页签（配乐 / 组排 = 组排入口，V4.1 顶栏）----------
// 和接缝把手同一条路：点击 = NAV.go(…, 'click')（启动后第一次 = 完整剪刀，之后 = 点击档），键盘 Enter / Space = 'key'（从不出剪刀）。
// 选中 = aria-current="page"。下划线 .hdr-ink 一块布条在两个页签之间滑：只动 transform（--d-base --ease-in-out，SKILL §5.5）；
// lite / off 由全局档位规则去掉位移过渡（瞬时到位）。位置按页签实际宽度量（各语言字宽不同），换语言 / 页签尺寸变 / 字体到位时重量。
// QA M3：原来切页后一帧内下划线就到终点——页签 class 一变，shell.js 的顶栏适配（fitHeader）给 header 加 data-measuring，
// 那条 transition:none!important 把正在滑的过渡掐掉了（现在那条规则不管 .hdr-ink）。另外重量（instant）只在量出来的位置真的变了时才
// transition:none 跳过去：ResizeObserver / i18n 回调在同一两帧里来一次、位置没变就什么都不做。review nit 2：不再挂 window resize（ResizeObserver 已覆盖）。
const tabs = document.getElementById('hdr-tabs');
function tabsTo(page) {
  if (!tabs) return;
  const sw = tabs.classList.contains('is-sw');
  tabs.querySelectorAll('.hdr-tab').forEach(b => { const on = b.dataset.to === page; b.classList.toggle('on', on); on && !sw ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'); });
  inkTo();
}
function inkSpan(b) {
  const r = document.createRange(); r.selectNodeContents(b);
  const g = r.getBoundingClientRect(), br = b.getBoundingClientRect();
  if (!(g.width > 0)) return [b.offsetLeft, b.offsetWidth];
  const ls = parseFloat(getComputedStyle(b).letterSpacing) || 0;     // 字距加在每个字后面：最后一个字后面那截不算
  const w = Math.max(1, Math.round(g.width - Math.max(0, ls)));
  return [Math.round(b.offsetLeft + (g.left - br.left)), w];
}
function inkTo(instant) {
  if (!tabs) return;
  const ink = tabs.querySelector('.hdr-ink'), b = tabs.querySelector('.hdr-tab.on');
  if (!ink || !b || !b.offsetWidth) return;
  // 2.4.1（George 12-21："配乐组排那条线太长"）：下划线只跟字走，不含按钮左右内边距和末字后面的字距（zh 的 letter-spacing .15em）
  const [x, w] = inkSpan(b), key = x + ',' + w;
  if (ink.dataset.at === key) return;                   // 目标没变：别碰（正在滑的过渡照常走完）
  const first = !ink.dataset.at;
  ink.dataset.at = key;
  if (instant || first) ink.style.transition = 'none';
  ink.style.transform = `translateX(${x}px) scaleX(${w})`;
  if (ink.style.transition) { void ink.offsetWidth; ink.style.transition = ''; }
}
NAV.tabsInk = inkTo;
// 基线 bug #5：针织成就整页盖住两屏时，页签都不算当前页（下划线收起、配乐 / 组排不再 aria-current），顶栏「针织成就」按钮算当前页；关掉再还回去
function tabsSw(open) {
  if (!tabs) return;
  tabs.classList.toggle('is-sw', !!open);
  tabs.querySelectorAll('.hdr-tab').forEach(b => { const on = !open && b.dataset.to === NAV.page; on ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'); });
  const sw = document.getElementById('hdr-sw'); if (sw) open ? sw.setAttribute('aria-current', 'page') : sw.removeAttribute('aria-current');
}
NAV.tabsSw = tabsSw;
document.addEventListener('sw:change', e => tabsSw(e.detail && e.detail.open));
if (tabs) {
  tabs.addEventListener('click', e => { const b = e.target.closest('.hdr-tab'); if (b) NAV.go(b.dataset.to, e.detail === 0 ? 'key' : 'click', {y: e.clientY}); });
  document.addEventListener('i18n:applied', () => inkTo(true));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => inkTo(true));
  if (window.ResizeObserver) new ResizeObserver(() => inkTo(true)).observe(tabs);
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
  // BACKLOG-2.2 0-a / ui-skill §4.1：用户亲手划的剪刀手势（拖动 / 横扫 / 针织成就页 swipe）永远是完整剪刀档——
  // 画出粉笔线就是对剪刀的承诺。"10 秒内第 3 次降档"只作用于点击入口；唯一例外是转场中途反向（NAV.go 里处理）
  if (how === 'drag' || how === 'wheel' || how === 'swipe') return 'full';
  const now = MO.now(), burst = recent.filter(x => now - x < D.navBurst).length >= 2;   // 10 秒内第 3 次起（--d-nav-burst）
  if (how === 'click' && !switchedOnce && !burst) return 'full';   // Amendment 7 / gate U3 第 2 条：启动后第一次点击 = 完整剪刀（键盘除外）
  return 'click';                                   // 之后的点击、10 秒内第 3 次起的点击：点把手那一档（§3.1 高频不演戏）
}
NAV.go = (to, how = 'click', opts = {}) => {
  if (!PAGES.includes(to)) return;
  if (gest && gest.claimed) return;                 // Tester 3：拖动中按快捷键 / 横扫一律不理，手势结束前轨道只有一个写者
  let tier = tierFor(how);
  // N1 第 1 条（bug）：针织成就整页盖着下层时，先处理整页；目标就是下层当前页时只关页面。
  // WS1：完整剪刀档的划线 / 横扫剪开的是整页本身——整页留着，剪完再关；其它入口（点击、战报跳转、键盘）先瞬时关页面，转场在看得见的下层上播
  const sw = swOpen() && (how === 'swipe' || how === 'wheel' || how === 'drag') && tier === 'full' && to !== NAV.page;
  if (swOpen() && !sw) { finishJob(); SW.close({instant: true}); if (to === NAV.page) { dropGest(opts); return; } }
  // Tester 8（SKILL §3.4）/ R-007 PR C：打断一次"先退后进"时，从当时看得见的那一屏、当时的透明度接着退（不先跳到终态再从 1 退）
  const midSwap = job && job.swap ? job.swap() : null;
  finishJob();
  if (to === NAV.page) { dropGest(opts); return; }
  const from = NAV.page;
  if (midSwap && tier === 'full') tier = 'click';    // 转场进行中反向：不再剪一刀，按点击档先退后进
  NAV.lastTier = tier;
  // pr6c（丝绸评审 landing-pr6b-motion 必修 2：回到配乐页 100ms 新旧两页半透明叠影）：不出剪刀的档、不是打断，先问新页的外观要怎么进——
  // 'cut' = 硬切（旧屏当帧就没了、新屏当帧完整，新屏自己的进场接着播：丝绸 full 的针）；'seq' = 先退完再进（旧屏 --d-exit-page 退完新屏才开始，两屏从不同时看得见）；
  // '' = 照旧（下面的先退后进）。在提交换页之前问：nav:change 的听众按 NAV.lastEnter 排自己的进场
  const soft = tier === 'fade' || tier === 'lite' || tier === 'click';
  NAV.lastEnter = soft && !midSwap && !G0(opts) && NAV.enterMode ? NAV.enterMode(to, tier) || '' : '';
  commitPage(to, how);
  const G = opts.gest;
  if (tier !== 'full' && G) fadeStage(G.st, tier === 'off' ? 0 : tier === 'click' ? D.fold : D.lite);   // 不出剪刀的档：粉笔线自己淡掉
  if (tier === 'off' || !layer() || NAV.lastEnter === 'cut') { settleTrack(); handleReset(from); handleReset(to); focusAfter(to, opts); return; }
  // R-007 PR C：点击档（第 2 次起的点击、页签）、键盘、lite 一律"先退后进"（swapSwitch）；剪刀档（拖动 / 横扫 / 启动后第一次点击）不变
  if (soft) return swapSwitch(from, to, opts, midSwap ? {oa: midSwap.op[from], ob: midSwap.op[to], xa: midSwap.dx[from], xb: midSwap.dx[to]} : null, NAV.lastEnter === 'seq');
  const g = G && G.g ? G.g : geo();
  return cutAlong(from, to, G && G.st && G.st.path ? G.st.path : synthPath(g, opts.y), {g, st: G && G.st, th: G ? G.th : null, sw, opts});
};
function dropGest(opts) { if (opts.gest) fadeStage(opts.gest.st, D.fold); }
const G0 = opts => !!(opts && opts.gest);              // 手势（划线 / 横扫）进来的：粉笔线还在，照旧走先退后进
// 横扫 / 启动后第一次点把手：没有指针轨迹，沿一条水平粉笔线剪（高度 = 指针高度，缺省布的中线；从左缘起，长 = 布宽 62%，不短于 ACCEPT.min）
function synthPath(g, y) {
  const yy = clamp(y != null ? y : g.T + g.H / 2, g.T + 24, g.B - 24), x0 = g.L + g.back + 16;
  const x1 = Math.min(g.R - 24, Math.max(g.L + .62 * g.W, x0 + ACCEPT.min));
  const pts = []; for (let x = x0; x < x1; x += 8) pts.push([x, yy]); pts.push([x1, yy]);
  return pathOf(pts, g);
}

// R-007 PR C（V4.1 §7，LANDING-PLAN C 节）：切页先退后进。点击档 / 键盘 / lite 都走这里，剪刀档（cutAlong）不变。
//   0 → --d-exit-page：旧屏 --ease-exit 退（opacity → 0；full 另向反方向移 10px）
//   --d-enter-page-delay → +--d-enter-page：新屏 --ease-out 进（opacity 0 → 1；full 另从 16px 外移入）；lite 只有透明度、进场 --d-lite
//   进场开始时旧屏已走完 90 / 110，透明度 ≈ .49；新屏第一次 > .05 时旧屏 < .45——两屏的字从不同时 > .5（tests/ui/test_c_motion.py 逐 16ms 帧量）。
// 轨道一开始就放到终态（静止顺序），旧屏用反向的 translateX(±100%) 留在原处，所以 90–110ms 两屏能同时在视口里；退完 visibility:hidden，收尾清掉行内样式。
//   换位用百分比（= 一屏宽，.screen 是 #track 的 50%）：切页途中改窗口宽度，旧屏跟着轨道一起变，不横移（QA 中-1）。
// 只写 opacity / transform。不加 will-change：1920 宽实测（prC/frames）两整屏提前升层反而更慢（p95 66.7 → 50ms）。
// 打断（Tester 8 / SKILL §3.4，reviewer 阻断 1）：st = 被打断那一刻两屏的透明度 oa（from）/ ob（to）和额外位移 xa / xb。
//   旧屏从 oa 接着退；旧屏当时已不再清晰（oa ≤ .5）时，新屏不归零、不等 delay，从 ob 立刻接着进（两屏仍不会同时 > .5），
//   剩余时长按 1 − ob 缩短、位移从当时的位置收回——两屏可见度不会掉成 0（之前反向时目标屏先清零，整屏空白约 300ms）。
// seq（pr6c，NAV.enterMode 返回 'seq'）：新屏等旧屏退完（--d-exit-page）才开始进——任何一帧只有一屏看得见
function swapSwitch(from, to, opts, st, seq) {
  const a = scr[from], b = scr[to], lite = lvl() === 'lite';
  const dir = to === 'party' ? 1 : -1;
  settleTrack();
  const oa = st ? st.oa : 1, ob = st ? st.ob : 0, xa = st ? st.xa || 0 : 0;
  const cont = !!st && oa <= .5;                     // 旧屏已不再清晰：新屏不等 delay，从当时的透明度接着进
  const out = D.exitPage, full = lite ? D.lite : D.enterPage;
  const delay = cont ? 0 : seq ? out : D.enterPageDelay, b0 = cont ? ob : 0, enter = cont ? Math.max(D.fast, full * (1 - ob)) : full;
  const dxOut = lite ? 0 : -10 * dir, dxIn = lite ? 0 : 16 * dir, xb0 = cont ? (st.xb || 0) : dxIn;
  const off = {[from]: 0, [to]: 0};
  const paint = tt => {
    const ko = E.exit(Math.min(1, tt / out)), ki = b0 + (1 - b0) * E.out(clamp((tt - delay) / enter, 0, 1));
    if (tt < out) { off[from] = xa + dxOut * ko; a.style.visibility = ''; a.style.opacity = (oa * (1 - ko)).toFixed(3); a.style.transform = `translateX(calc(${dir * 100}% + ${off[from].toFixed(2)}px))`; }
    else { a.style.opacity = 0; a.style.visibility = 'hidden'; }
    off[to] = lite ? 0 : xb0 * (1 - E.out(clamp((tt - delay) / enter, 0, 1)));
    b.style.opacity = ki.toFixed(3); b.style.transform = off[to] ? `translateX(${off[to].toFixed(2)}px)` : '';
    NAV.lastFrame = {t: tt, out: +a.style.opacity, in: ki, scissors: 0, cont};
  };
  paint(0);
  const j = runJob(Math.max(out, delay + enter), paint, () => {
    for (const s of [a, b]) { s.style.opacity = ''; s.style.transform = ''; s.style.visibility = ''; }
    handleReset(from); handleReset(to); focusAfter(to, opts);
  });
  j.swap = () => ({op: {[from]: a.style.visibility === 'hidden' ? 0 : +a.style.opacity, [to]: +b.style.opacity}, dx: {...off}});
  return j;
}

// ---------- 划线（鼠标 / 笔 / 触摸） ----------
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
  if (e.button !== 0 || !e.isPrimary || gest || job || dragBlocked(e)) return;   // 转场进行中不接新的划线
  gest = {id: e.pointerId, x0: e.clientX, y0: e.clientY, pts: [[e.clientX, e.clientY]], claimed: false, armed: false, from: NAV.page, sw: swOpen(), back: 0, dev: 0};
});
function claim(e) {                       // 认领：指针捕获、不选字；还没有任何画面（ARM 之前什么都不出现）
  gest.claimed = true;
  try { screens.setPointerCapture(e.pointerId); } catch (_) {}
  screens.classList.add('nav-drag');
  const sel = window.getSelection && getSelection(); if (sel) sel.removeAllRanges();
}
// 划过 ARM：粉笔线出现（已经划过的那一段一次画出），剪刀在起手点张开待命。lite / off / 降档：只有粉笔线，没有剪刀
function arm() {
  const G = gest, lv = lvl();
  G.armed = true; G.g = geo();
  G.tier = lv === 'full' ? tierFor(G.sw ? 'swipe' : 'drag') : lv;
  G.st = cutStage(G.g, G.tier === 'full' ? 'big' : null);
  G.st.setPath(pathOf(G.pts, G.g));
  G.th = 4; G.op = 0; G.ready = false;
  if (lv === 'off') { G.st.paint({chalk: 1, cut: 0, op: 0}); return; }
  // 待命：挂在共享时钟上，直到松手（G.over）。出现 --d-anticip（透明度 + 张角 4° → 30°）；划线够长时张到 36°（"可以剪了"），不够又收回 30°
  const t0 = MO.now(); let tp = t0;
  MO.run(v => {
    if (G.over) return false;
    const dt = v - tp; tp = v;
    const P = G.st.path, s = pivotStart(P, G.g), [x, y] = P.at(s), a = P.ang(Math.min(s, ARM / 2));
    const k = seg(v - t0, 0, D.anticip, E.out);
    G.op = lv === 'full' ? k : 0;
    const want = G.ready ? READY : OPEN;
    G.th = v - t0 < D.anticip ? lerp(4, want, k) : G.th + (want - G.th) * (1 - Math.exp(-dt / (D.fast / 3)));
    G.st.paint({chalk: lv === 'full' ? k : seg(v - t0, 0, D.lite, E.out), cut: 0, sx: x, sy: y, ang: a, th: G.th, op: G.op});
    NAV.lastArm = {x, y, ang: a, th: G.th, op: G.op, s, chalk: G.st.path.len, ready: G.ready, tier: G.tier};
  });
}
function addPoint(G, x, y) {
  const [lx, ly] = G.pts[G.pts.length - 1];
  if (Math.hypot(x - lx, y - ly) < 2) return;
  if (x < lx) G.back += lx - x;                    // 往回（往左）走过的路程：手抖来回划就会攒很多
  G.dev = Math.max(G.dev, Math.abs(y - G.y0));
  G.pts.push([x, y]);
}
screens.addEventListener('pointermove', e => {
  if (!gest || e.pointerId !== gest.id) return;
  const G = gest;
  for (const ev of (e.getCoalescedEvents && e.getCoalescedEvents().length ? e.getCoalescedEvents() : [e])) addPoint(G, ev.clientX, ev.clientY);
  const dx = e.clientX - G.x0, dy = e.clientY - G.y0;
  if (!G.claimed) {
    if (Math.abs(dy) >= 10 && Math.abs(dy) * 1.5 > Math.abs(dx)) { gest = null; return; }   // 先出现纵向 ≥ 10px：交给滚动
    if (dx <= -12) { gest = null; return; }                                                 // 往左起手：不是这个手势
    if (dx >= 12 && dx >= 1.5 * Math.abs(dy)) claim(e); else return;
  }
  if (!G.armed) { if (dx >= ARM && dx >= 1.5 * Math.abs(dy)) arm(); else return; }
  G.st.setPath(pathOf(G.pts, G.g));
  G.ready = verdict(G, G.g.W).ok;
  if (lvl() === 'off') G.st.paint({chalk: 1, cut: 0, op: 0});
});
function endGesture() {
  if (!gest) return;
  const G = gest;
  gest = null;                                     // 先清掉：下面释放指针捕获时同步派发的 lostpointercapture 不再当成"取消"
  try { screens.releasePointerCapture(G.id); } catch (_) {}
  screens.classList.remove('nav-drag');
  if (G.claimed) {                              // 认领过的手势结束后，吞掉这次松手产生的 click（别误点到卡片上）
    const swallow = ev => { ev.stopPropagation(); ev.preventDefault(); };
    window.addEventListener('click', swallow, {capture: true, once: true});
    MO.wait(D.instant).then(() => window.removeEventListener('click', swallow, {capture: true}));
  }
}
function release(e, cancel) {
  if (!gest || e.pointerId !== gest.id) return;
  const G = gest;
  if (!cancel) addPoint(G, e.clientX, e.clientY);
  endGesture();
  if (!G.armed) return;
  G.over = true;
  const v = verdict(G, G.g.W);
  NAV.lastVerdict = v;
  if (cancel || !v.ok) return retract(G);
  NAV.go(other(NAV.page), G.sw ? 'swipe' : 'drag', {gest: G});
}
// 2.2：画圈手势（manage.js）认领时，正在进行的横划要让出来——粉笔淡出、剪刀收起（同松手不算数），什么都不切
NAV.abortSwipe = () => { if (!gest) return false; const G = gest; endGesture(); if (G.armed) { G.over = true; retract(G); } return true; };
screens.addEventListener('pointerup', e => release(e, false));
screens.addEventListener('pointercancel', e => release(e, true));
// R203：按住划到一半切走窗口（Alt-Tab / 最小化 / 切标签页）、或者指针捕获被系统收走：一律按取消处理——粉笔淡出、剪刀收起、什么都不切。
// 否则在别的程序里松手，这个手势会一直挂着，回来后下一次点击的 pointerup 拿它的坐标去判定，可能直接切屏
const abortGesture = () => { if (gest) release({pointerId: gest.id}, true); };
addEventListener('blur', abortGesture);
document.addEventListener('visibilitychange', () => { if (document.hidden) abortGesture(); });
screens.addEventListener('lostpointercapture', e => { if (gest && gest.claimed && e.target === screens && e.pointerId === gest.id) release(e, true); });   // 只认 #screens 自己的捕获（触摸按下时目标元素的隐式捕获会冒泡上来）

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
    NAV.go(other(NAV.page), sw ? 'swipe' : 'wheel', {y: e.clientY});    // 沿指针高度的一道水平粉笔线剪开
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
    h.addEventListener('click', e => NAV.go(h.dataset.to, e.detail === 0 ? 'key' : 'click', {fromHandle: true, y: e.clientY}));
    hoverPeek(h);
  }
}

// 把手悬停"预告剪口"（Improver"让它更好"第 1 条）：离指针最近的 3 针平针往旧布一侧（右）松开 2px，缝里露出 6px 高的一线切缝，
// 新屏一侧（左）内缘一道 --mist 光；进出都是 CSS 过渡（--d-fast --ease-out，高频、可打断）。只在精确指针 + 悬停时出现；
// 预告随 .nav-drag 收起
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
  if (hintEl.isConnected) hintRe();         // 换语言后文字变长：重找位置
}
function showHint() {
  if (hintEl || SET.general.nav_hint_v !== 0) return;
  const el = hintEl = document.createElement('div');
  el.className = 'nav-hint'; el.dataset.noswipe = '';
  el.innerHTML = '<div class="in"><span class="tx" role="status"></span><button type="button" class="ok"></button></div>';
  screens.append(el);
  hintText();                             // 先挂上空的 live region 再写字，读屏才会念
  el.querySelector('.ok').addEventListener('click', hideHint);
  document.addEventListener('nav:change', hideHint);
  if (!placeHint(el)) {                   // 品鉴师复验：哪儿都放不下就先不出（不记「看过」），等窗口改尺寸再试
    el.remove(); hintEl = null; document.removeEventListener('nav:change', hideHint);
    const retry = () => { removeEventListener('resize', retry); MO.wait(D.base).then(() => (hintBlocked() ? hintWhenClear() : showHint())); };   // 正好有弹窗 / 整页开着：等它们关掉再试，不就此放弃
    addEventListener('resize', retry);
    return;
  }
  SET.general.nav_hint_v = 1;             // 真的放出来了才算看过
  if (typeof api === 'function') api('settings_save', {general: {nav_hint_v: 1}}).catch(() => {});
  addEventListener('resize', hintRe); scr[NAV.page].addEventListener('scroll', hintRe, {capture: true, passive: true});
  const lv = lvl(), inn = el.querySelector('.in');
  NAV.lastHint = {level: lv, demo: false};
  if (lv === 'off') return;
  inn.animate(lv === 'full' ? [{opacity: 0, transform: 'translateX(-8px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
              {duration: lv === 'full' ? D.cloth : D.lite, easing: MO.EC.out});
  if (lv === 'full') MO.wait(D.fold).then(() => { if (hintEl === el) hintDemo(); });
}
// 基线 bug #11：布片原来固定在左缘把手旁、垂直居中，正好压在第一列卡片的「试听」和卡片标题上。
// 现在在当前屏里找一块不压卡片、任何可聚焦控件、也不压任何文字的空地（通常是分组标题右边那条虚线上），越靠近把手、越靠近垂直中线越好；
// 窗口改尺寸 / 屏内滚动时重找。卡片整张可点（点空白处开选歌），所以永远不压卡片（品鉴师复验）；
// 屏里和底栏都找不到空地：第一次就不出（不记看过），已经出来的先藏起来，等改尺寸找到空地再露出
// （已经露过面、算看过了；之后不再改尺寸就不会再出——它是一次性提示，接受这一点）。
// 改尺寸 / 滚动：停下 --d-base 后再找一次（滚动中不每帧重算、提示也不跟着跳）；挂共享时钟，__moAdv 可推进
let hintGen = 0;
function hintRe() { const my = ++hintGen; MO.wait(D.base).then(() => { if (my === hintGen && hintEl) placeHint(hintEl); }); }
const HINT_CARD = '.card,.pt-card,.pt-mem,.pt-mkt,.pt-setup,.pt-banner,.fm-card,.hd-card';   // 明确列出，不按类名片段猜（reviewer：会把网格容器也当卡片）     // 卡片类（整张或大部分可点）：配乐卡、组排成员卡、押注卡、盘口……
const HINT_KEEP = HINT_CARD + ',a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"]),[role=button],[role=slider],[role=switch]';
const HINT_HEAD = 'h1,h2,h3,h4,h5';     // 标题按文字本身量（分组标题的盒子横贯整行，右边那条虚线上本来就是留给提示的空地）
const HINT_GAP = 8, HINT_TXT = 6, HINT_LINE = 60;         // 离卡片 / 控件 / 标题至少 8px（PM 裁定的下限），离普通文字 6px；量距离，不只是不相交（品鉴师二次复验）
function placeHint(el) {
  const root = scr[NAV.page], inn = el.querySelector('.in'), foot = document.getElementById('footer'); if (!root || !inn) return;
  if (el.parentElement !== screens) screens.append(el);
  el.style.left = el.style.top = el.style.transform = el.style.maxWidth = ''; el.classList.remove('one-line');
  let w, hh;
  const size = () => { w = inn.offsetWidth; hh = inn.offsetHeight + 6; };      // +6：下缘蕾丝
  const hd = handleOf(NAV.page), sb = screens.getBoundingClientRect(), xmin = Math.max(sb.left + 8, hd ? hd.getBoundingClientRect().right + 16 : sb.left + 56);
  // 不能压、要留距离的框：卡片、可聚焦控件、标题（8px），每一段文字（6px）。屏里的元素按 #screens 裁剪（压在底栏下面的部分看不见，不算）
  const keep = [];
  const add = (r, p, clip) => {
    let t = r.top, b = r.bottom; if (clip) { t = Math.max(t, clip.top); b = Math.min(b, clip.bottom); }
    if (r.width && r.height && b > t) keep.push({left: r.left - p, right: r.right + p, top: t - p, bottom: b + p});
  };
  for (const [scope, clip] of [[root, sb], [foot, null]]) {
    if (!scope) continue;
    scope.querySelectorAll(HINT_KEEP).forEach(e => { if (el.contains(e) || !e.getClientRects().length) return; add(e.getBoundingClientRect(), HINT_GAP, clip); });
    // 标题：标签本身（字 + 小图标）连同右边虚线最实的头 60px 一起避开，留 8px；虚线渐隐的后段算空地（PM 裁定：不能看起来像把标题切断）
    scope.querySelectorAll(HINT_HEAD).forEach(e => { if (el.contains(e) || !e.getClientRects().length) return; const r = document.createRange(); r.selectNodeContents(e);
      const g = r.getBoundingClientRect(), hb = e.getBoundingClientRect(); if (!g.width) return;
      add({left: g.left, right: Math.min(hb.right, g.right + HINT_LINE), top: Math.min(g.top, hb.top), bottom: Math.max(g.bottom, hb.bottom), width: 1, height: 1}, HINT_GAP, clip); });
    const tw = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT, {acceptNode: n => (n.data.trim() && !el.contains(n) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT)});
    const rg = document.createRange();
    for (let n; (n = tw.nextNode());) { rg.selectNodeContents(n); for (const r of rg.getClientRects()) add(r, HINT_TXT, clip); }
  }
  const cy = sb.top + sb.height / 2, clear = (x, y) => !keep.some(r => x < r.right && x + w > r.left && y < r.bottom && y + hh > r.top);
  const spot = host => {
    const box = host.getBoundingClientRect(); let best = null;
    const m = host === screens ? 4 : 0;
    for (let y = box.top + m; y + hh <= box.bottom - m; y += 2)
      for (let x = xmin; x + w <= box.right - 8; x += 16) {
        const sc = (x - xmin) + .5 * Math.abs(y + hh / 2 - cy);
        if (best && sc >= best[2]) break;          // 同一行越往右分越高
        if (clear(x, y)) { best = [x, y, sc]; break; }
      }
    return best && {host, box, x: best[0], y: best[1]};
  };
  // 先在屏里找（见下）→ 底栏（两行 → 排成一行）→ 都没有就不显示
  let got = null;
  // 屏里依次试：原宽度 → 排成一行（矮，常能塞进标题标签右边那条带子；品鉴师三次复验：960 西语）→ 收窄成多行（窄，塞进卡片右边的空白）
  for (const v of ['', 'one-line', '300px', '240px']) {
    el.classList.toggle('one-line', v === 'one-line'); el.style.maxWidth = v.endsWith('px') ? v : ''; size();
    if ((got = spot(screens))) break;
  }
  if (!got) { el.classList.remove('one-line'); el.style.maxWidth = ''; }
  if (!got && foot) { size(); got = spot(foot); }
  if (!got && foot) { el.classList.add('one-line'); size(); got = spot(foot); if (!got) el.classList.remove('one-line'); }
  NAV.lastHintPlace = got ? {x: got.x, y: got.y, w, h: hh, in: got.host.id || 'screens'} : null;
  el.style.visibility = got ? '' : 'hidden';
  if (!got) return false;
  if (got.host !== screens) got.host.append(el);
  el.style.left = (got.x - got.box.left) + 'px'; el.style.top = (got.y - got.box.top) + 'px'; el.style.transform = 'none';
  return true;
}
NAV._placeHint = () => hintEl && placeHint(hintEl);   // 测试量耗时用
function hideHint() {
  const el = hintEl; if (!el) return;
  hintEl = null;
  document.removeEventListener('nav:change', hideHint);
  removeEventListener('resize', hintRe); PAGES.forEach(p => scr[p].removeEventListener('scroll', hintRe, {capture: true}));
  const back = el.contains(document.activeElement);
  const done = () => { el.remove(); if (back) { const h = handleOf(NAV.page); if (h) h.focus({preventScroll: true}); } };
  const lv = lvl();
  if (lv === 'off') return done();
  const dur = lv === 'full' ? D.base : D.lite;      // 出：--d-base（lite --d-lite）--ease-exit，只动透明度；收尾挂共享时钟（__moAdv 可推进）
  el.querySelector('.in').animate([{opacity: 1}, {opacity: 0}], {duration: dur, easing: MO.EC.exit, fill: 'forwards'});
  MO.wait(dur).then(done);
}
// 示意（WS1：和真正的手势一致）：小剪刀在把手右侧的起手点张开待命 → 一道粉笔线从起手点往右画出 96（把手坐标）→
// 剪刀沿粉笔线两短剪（各 --d-cut，合拢 40% 向前咬），切缝只在合拢经过之后变长（N2）→ 停 → 最后 --d-fast 淡出，什么都不留
function hintDemo() {
  const h = handleOf(NAV.page), L = layer();
  if (!h || !L || !SH) return;
  const r = h.querySelector('svg').getBoundingClientRect(), k = r.height / 120;
  // 剪刀身长 = 72（把手坐标，随把手缩放），横着、刃尖朝右；蝴蝶结在支点左边，包围盒离视口左边 ≥ 12px
  const px = 72 * k, sc = px / (SH.bowtop + SH.bl), bl = SH.bl * sc, back = (SH.ext ? SH.ext.t : SH.bowtop) * sc;
  const x0 = Math.max(r.right + 8, back + 12), y0 = r.top + 60 * k, len = 96 * k;
  const grp = sv('g', {class: 'nav-hint-demo', 'aria-hidden': 'true'}, L);
  const ln = (style, w, op) => sv('path', {d: `M${x0.toFixed(1)} ${y0.toFixed(1)} h${len.toFixed(1)}`, style: style + ';fill:none', 'stroke-width': w, 'stroke-linecap': 'round', opacity: op}, grp);
  const halo = ln('stroke:var(--bg-deep)', 4, .3), chalk = ln('stroke:var(--lace)', 1.6, .88), slit = ln('stroke:var(--bg-deep)', 2, 1), core = ln('stroke:var(--mist)', .8, .85);
  const n = shearsNode('big', px), sg = sv('g', {}, grp); sg.append(n.g);      // ≤ 100px → lod0 简化档（gate U1 第 9 条）
  const C0 = D.anticip + D.slow, cl = .4 * D.cut, F0 = D.hint - D.fast, step = (len - bl) / 2;
  let deep = 0;                           // 切缝到过的最远处（相对起手点）：只在刃合拢经过之后变长
  NAV.lastHint.demo = true;
  runHint(D.hint, t => {
    const drawn = len * seg(t, D.anticip, C0, E.out);
    let th, s = 0;
    if (t < D.anticip) th = 4 + (OPEN - 4) * E.out(t / D.anticip);
    else if (t < C0) th = OPEN;
    else if (t < C0 + 2 * D.cut) {
      const i = Math.min(1, Math.floor((t - C0) / D.cut)), ph = t - C0 - i * D.cut;
      s = step * (i + (ph < cl ? E.out(ph / cl) : 1));
      th = ph < cl ? OPEN * (1 - E.out(ph / cl)) : i === 1 ? 0 : OPEN * E.inOut((ph - cl) / (D.cut - cl));   // 第二剪合拢后不再张开
    } else { th = 0; s = 2 * step; }
    const cross = s + 4 + (bl - 4) * (1 - Math.min(th, OPEN) / OPEN);
    if (t >= C0) deep = Math.max(deep, Math.min(cross, s + bl));
    for (const e of [halo, chalk]) { e.setAttribute('stroke-dasharray', `${Math.max(0, drawn - deep).toFixed(1)} ${(len + 1).toFixed(1)}`); e.setAttribute('stroke-dashoffset', (-deep).toFixed(1)); }
    for (const e of [slit, core]) e.setAttribute('stroke-dasharray', `${deep.toFixed(1)} ${(len + 1).toFixed(1)}`);
    for (const [e, v, o] of [[halo, drawn - deep, .3], [chalk, drawn - deep, .88], [slit, deep, 1], [core, deep, .85]]) e.setAttribute('opacity', v > .5 ? o : 0);   // 圆头的零长虚线会画出一个点
    const op = t < D.anticip ? E.out(t / D.anticip) : 1 - seg(t, F0, D.hint, E.exit);
    sg.setAttribute('transform', `translate(${(x0 + s).toFixed(2)} ${y0.toFixed(2)}) rotate(-90) scale(${sc.toFixed(4)})`); setOpen(n, th);
    grp.setAttribute('opacity', op.toFixed(3));
    NAV.lastHintFrame = {t, th, s, cross, deep, drawn, op, x0, back};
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
