// 配乐屏背景 #flow 的形态（方案：George 2026-12-21 确认；PM 评估 6 条见 seamstress-ui-skill「背景形态与音浪风格」）。
//   - 每种形态都是同一组 7 根线 × NP 个点：flow 流线（2.2 原样的几何）、ripple 涟漪（每拍长出一圈、向外散开淡出）、wrap 缠线（横向绕成一股、慢慢捻）。
//   - 换形态 = 三段式变形，共 --d-hero：0–40% 旧形态竖向压成一条平线 → 40–60% 在这条线上横向滑到新形态的 x → 60–100% 长成新形态。
//     圈和横线拓扑不同，逐点硬插值会打结；三段式保证每一帧要么是某个形态、要么都在同一条水平线上。简化档：--d-lite 交叉淡化，不走位移。
//   - 设置 general.bg_form：auto（默认）= 换歌时按 BPM 挑一种（不重复当前）；同一首放久了（64 小节且 ≥ 90 秒）在小节第一拍再换，
//     歌曲开头 / 结尾 15 秒内不换；只在完整档轮换（简化 / 系统减弱动态 / 关闭都不轮换）。其他值 = 固定那一种。
//   - 颜色只读 token：第 1 根 = 当前场景色（--accent），其余交替 --silver / --muted（不用 --gwen：它只表示"我的 / 正在生效"）。
//   - 不另开循环：只在 index.html 那一个 frame() 里被调用（BGF.draw），冻结时钟 / 门（flowGate）/ 档位都沿用那里。
'use strict';
{
const W = window, TAU = Math.PI * 2, NL = 7, NP = 145;
const ROT_BARS = 64, ROT_SEC = 90, EDGE_SEC = 15;
const BY_BPM = b => b < 100 ? ['flow', 'wrap'] : b < 125 ? ['ripple', 'flow', 'wrap'] : ['ripple', 'wrap'];
const FORMS = ['flow', 'ripple', 'wrap'];
const sstep = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const ease = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;      // 与 --ease-in-out 同形（JS 侧没有 linear()，SKILL §1）
const ms = (k, d) => (W.MO && W.MO.D && W.MO.D[k]) || d;

// 状态：form 当前形态；from 正在变出去的旧形态（null = 没在变）；m0 变形开始的时刻（秒，同 frame() 的 t）
const B = {queue: null, fixR: null, form: 'flow', from: null, m0: 0, mDur: .9, cross: false, ring: 0, lastT: NaN, track: null, bar0: 0, rotAt: 0, pick: '', col: null, colKey: ''};

// ---------- 形态：(k 线号, i 点号, W, H, t, E 响度, P 拍子脉冲) → [x, y, 透明度] ----------
// 形态函数把结果写进 O（x, y, a），不返回数组：每帧 7 × 145 个点（变形时翻倍），不做逐点分配
const O = {x: 0, y: 0, a: 0};
const put = (x, y, a) => { O.x = x; O.y = y; O.a = a; };
const F = {
  flow(k, i, w, h, t, E, P) {        // 2.2 的流线，几何一点不改（PALETTE 换成 token 色是唯一的可见变化）
    const u = i / (NP - 1), base = h * (.55 + .05 * Math.sin(t * .2 + k)), amp = h * (.035 + .06 * E + .03 * P) * (1 - k * .07);
    const y = base + Math.sin(u * 9 + t * (.9 + k * .13) + k * 1.7) * amp + Math.sin(u * 23 - t * (1.7 + k * .2) + k) * amp * .35
      + Math.sin(u * 3.1 + t * .4 + k * 2.3) * amp * .9;
    put(u * w, y, (k === 0 ? .55 : .22) + .25 * E);
  },
  ripple(k, i, w, h, t, E) {          // 压扁的同心圈：每拍从中心长出一圈（一圈走完 = 7 拍），越往外越淡
    const ph = (B.ring + k / NL) % 1, R = Math.hypot(w, h) * .55 * Math.pow(ph, .8);
    const th = Math.PI + i / (NP - 1) * TAU, wob = 1 + .035 * E * Math.sin(6 * th + t * 2 + k);
    const a = Math.pow(1 - ph, 1.4) * sstep(0, .06, ph) * (.55 + .35 * E);
    put(w * .5 + Math.cos(th) * R * wob, h * .6 + Math.sin(th) * R * .42 * wob, a);
  },
  wrap(k, i, w, h, t, E, P) {         // 横向缠成一股：7 根线相位错开绕在一根看不见的横杆上；转到"后面"的那段变暗
    const u = i / (NP - 1), ph = u * TAU * 3.2 - t * .9 + k * TAU / NL, taper = sstep(0, .18, u) * sstep(0, .18, 1 - u);
    const amp = h * (.05 + .07 * E + .02 * P) * (.35 + .65 * taper), depth = .5 + .5 * Math.cos(ph);
    put(u * w, h * (.56 + .03 * Math.sin(u * 2.4 + t * .2)) + Math.sin(ph) * amp, ((k === 0 ? .55 : .22) + .22 * E) * (.35 + .65 * depth));
  }
};

function colors() {
  const de = document.documentElement, key = de.dataset.theme || '';
  if (B.col && B.colKey === key) return B.col;
  const cs = getComputedStyle(de), g = (n, d) => cs.getPropertyValue(n).trim() || d;
  B.colKey = key;
  return (B.col = {silver: g('--silver', '#C7CFDF'), muted: g('--muted', '#9AA6CC'), light: key === 'blue-white'});
}
const setting = () => { const v = W.visPref ? W.visPref('bg_form') : null; return FORMS.includes(v) || v === 'auto' ? v : 'auto'; };
const level = () => (W.MO && W.MO.level ? W.MO.level() : 'full');
const still = () => level() === 'off' || (level() === 'lite' && W.MO && W.MO.flowStill && W.MO.flowStill());

function go(id, t) {                  // 换到 id：完整档三段式，简化档交叉淡化，静止（关闭 / 系统减弱动态）直接换
  if (!F[id] || id === B.form) return;
  const lv = level();
  if (still()) { B.form = id; B.from = null; return; }
  if (B.from) { B.queue = id; return; }     // 变形途中又换：等这一段变完再从它接着变（不从半路跳）
  B.from = B.form; B.form = id; B.m0 = t; B.cross = lv !== 'full';
  B.mDur = (B.cross ? ms('lite', 150) : ms('hero', 900)) / 1000;
}

// 每帧（frame() 里）：先按设置 / 换歌 / 小节决定要不要换形态
function decide(t, a) {
  const want = setting();
  const S = W.MUSIC && W.MUSIC._S, track = S ? (S.playing || '') + '|' + (S.track || '') : '';
  if (want !== 'auto') { B.pick = ''; if (want !== B.form) go(want, t); B.track = track; return; }
  if (B.pick !== 'auto') { B.pick = 'auto'; B.rotAt = t; B.bar0 = a.bar; }        // 刚切回"随歌换"：从现在开始计
  if (track !== B.track) {                                                        // 换歌：按 BPM 挑一种
    const first = B.track === null; B.track = track; B.rotAt = t; B.bar0 = a.bar;
    if (!track) return;
    const opts = BY_BPM(a.bpm || 96).filter(f => f !== B.form);
    if (first && opts.length) { B.form = opts[0]; return; }                       // 启动后第一首：直接是它，不演变形
    if (level() === 'full') go(opts[Math.floor(Math.random() * opts.length)], t);
    return;
  }
  if (level() !== 'full' || !a.downbeat || B.from) return;                        // 只在完整档、小节第一拍（乐句边界）
  if (a.bar - B.bar0 < ROT_BARS || t - B.rotAt < ROT_SEC) return;
  const pos = S ? S.pos + (S.at ? (performance.now() - S.at) / 1000 : 0) : 0, dur = S ? S.dur : 0;
  if (!(dur > 0) || pos < EDGE_SEC || pos > dur - EDGE_SEC) return;               // 歌曲开头 / 结尾 15 秒内不换（不知道时长也不换）
  const opts = BY_BPM(a.bpm || 96).filter(f => f !== B.form);
  if (opts.length) go(opts[Math.floor(Math.random() * opts.length)], t);
  B.rotAt = t; B.bar0 = a.bar;
}

// a = {energy, pulse, accent, bpm, bar（整数小节号）, downbeat（这一帧是不是小节第一拍）, live（时间在走）}
function draw(cx, w, h, t, a, lw) {
  const dt = Number.isFinite(B.lastT) ? Math.max(0, Math.min(.2, t - B.lastT)) : 0; B.lastT = t;
  if (a.live) { decide(t, a); B.ring = (B.ring + dt * (a.bpm || 96) / 60 / NL) % 1; }
  else if (B.fixR == null) {        // 时间不走（关闭档 / 系统减弱动态 / 停下时补的静态帧）：固定形态直接落定，变到一半的直接到终点，不卡在平线上
    const want = setting();
    if (want !== 'auto' && want !== B.form) B.form = want;
    if (B.queue) { B.form = B.queue; B.queue = null; }
    B.from = null;
  }
  const C = colors(), E = a.energy, P = a.pulse, Hc = h * .56;
  let r = B.from ? (B.fixR != null ? B.fixR : Math.min(1, Math.max(0, (t - B.m0) / B.mDur))) : 1;
  if (r >= 1) { B.from = null; if (B.queue) { const q = B.queue; B.queue = null; go(q, t); if (B.from) r = 0; } }      // 排队的接着变：这一帧就从压平段开头画，不先闪一帧终态
  cx.clearRect(0, 0, w, h);
  cx.globalCompositeOperation = C.light ? 'source-over' : 'lighter';
  // 两侧淡出：和 2.2 一样每根线一条横向渐变（0 → 25% 渐显、75% → 100% 渐隐）；按 宽度 + 颜色缓存，不每帧新建（整幅 destination-in 蒙版在软件光栅下更贵）
  const gk = w + '|' + a.accent + '|' + C.silver + '|' + C.muted;
  if (B.gk !== gk) { B.gk = gk; B.grad = [a.accent, C.silver, C.muted].map(c0 => { const g = cx.createLinearGradient(0, 0, w, 0);
    g.addColorStop(0, 'transparent'); g.addColorStop(.25, c0); g.addColorStop(.75, c0); g.addColorStop(1, 'transparent'); return g; }); }
  const col = k => B.grad[k === 0 ? 0 : k % 2 ? 1 : 2];
  const pass = (fa, fb, mode, q, mul) => {
    for (let k = 0; k < NL; k++) {
      cx.beginPath(); let sum = 0;
      for (let i = 0; i < NP; i++) {
        fa(k, i, w, h, t, E, P); let x = O.x, y = O.y, al = O.a;
        if (mode === 1) { y += (Hc - y) * q; al += (.3 - al) * q; }                                   // 压平
        else if (mode === 2) { fb(k, i, w, h, t, E, P); x += (O.x - x) * q; y = Hc; al = .3; }       // 在平线上滑
        else if (mode === 3) { y = Hc + (y - Hc) * q; al = .3 + (al - .3) * q; }                  // 长出来
        sum += al; i ? cx.lineTo(x, y) : cx.moveTo(x, y);
      }
      cx.strokeStyle = col(k); cx.lineWidth = (k === 0 ? 2.4 : 1.2) * lw;
      cx.globalAlpha = Math.max(0, Math.min(1, sum / NP * (C.light ? .6 : 1) * mul));
      cx.stroke();
    }
  };
  const f1 = F[B.form], f0 = B.from && F[B.from];
  if (!f0) pass(f1, null, 0, 1, 1);
  else if (B.cross) { const q = ease(r); pass(f0, null, 0, 1, 1 - q); pass(f1, null, 0, 1, q); }
  else if (r < .4) pass(f0, null, 1, ease(r / .4), 1);
  else if (r < .6) pass(f0, f1, 2, ease((r - .4) / .2), 1);
  else pass(f1, null, 3, ease((r - .6) / .4), 1);
  cx.globalAlpha = 1;
  cx.globalCompositeOperation = 'source-over';
  return !!B.from;
}

// 设置页的小预览：同一套形态函数，画在任意画布上（不改 B 的当前形态）
function preview(cx, w, h, id, t, accent) {
  const C = colors();
  cx.clearRect(0, 0, w, h); cx.globalCompositeOperation = C.light ? 'source-over' : 'lighter';
  const f = F[id] || F[B.form];
  for (let k = 0; k < NL; k++) {
    cx.beginPath(); let sum = 0;
    for (let i = 0; i < NP; i++) { f(k, i, w, h, t, .5, .6); sum += O.a; i ? cx.lineTo(O.x, O.y) : cx.moveTo(O.x, O.y); }
    cx.strokeStyle = k === 0 ? accent : k % 2 ? C.silver : C.muted; cx.lineWidth = k === 0 ? 1.6 : 1;
    cx.globalAlpha = Math.min(1, sum / NP * (C.light ? .8 : 1.3)); cx.stroke();
  }
  cx.globalAlpha = 1; cx.globalCompositeOperation = 'source-over';
}

W.BGF = {draw, preview, FORMS, morphing: () => !!B.from, form: () => B.form, _B: B, _F: F, _go: go,
  // 测试钩子：定格在 from → to 变形的第 r 处（0–1）
  _at(from, to, r) { B.from = from || null; B.form = to; B.cross = false; B.queue = null; B.fixR = r == null ? null : r; }};
}
