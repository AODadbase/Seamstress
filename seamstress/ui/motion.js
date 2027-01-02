// 裁缝主题动效（v2 预览里确认过的那几种）：按下扎针、悬停缝一圈、卡片缝边、同步进度缝线、
// 纽扣开关、提示布片、删除剪线、换歌剪开再缝上。全部自绘 SVG，不用任何游戏素材。
// 放在单独文件里，用块作用域，不和 index.html 里的全局名字冲突。
{
// 档位：只问 MO.level()（index.html 里定义，全应用唯一入口；每次调用重新求值）。full 才播这里的动效。
const MO = window.MO = window.MO || {};
// Tester 一般 13（gate U2 → U3 第 1 条）：这里不再定义回退的 MO.level。没有 index.html 的入口 = 没有档位 = 当 off，
// 和 badge.js / coin.js 的 lvl() 同一写法。
const level = () => (MO.level ? MO.level() : 'off');
const full = () => level() === 'full';
const NS = 'http://www.w3.org/2000/svg';
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const q = s => document.querySelector(s);

// ---------- 共用时钟 ----------
// Tester 一般 14（gate U2 → U3 第 1 条）：任务表为空或窗口不可见（document.hidden）时不排 rAF，空闲 CPU 为 0。
// 停着的时候 vt 仍按真实时间走（MO.now() 补上停顿的时长），合并窗口之类的计时不受影响；__moManual 时只由 __moAdv 推进。
// 2026-12-16（George Mac 录屏：剪开后不停、不揭示，一帧跳到新屏）：rAF 回调里 rafId 已清 0，tick 里的任务再 run()（如末剪雾环的 MO.wait）
// 会进 wake()——原来按 !rafId 判断"停着"，把上次真正空闲以来的全部真实时间（整个手势 + 剪，常 > 1s）又加进 vt 一次，转场直接越过终点。
// 现在用 idle 标记：只有真正停过（schedule 判定空闲 / 窗口隐藏）才补停顿时长；tick 中途 run() 不碰 vt / lastT。
// 帧间隔夹在 [0, 50]：WebKit / Chromium 的 rAF 时间戳是"这一帧开始"，可能早于 wake() 里取的 performance.now()，不能让时钟倒退。
let vt = 0, lastT = performance.now(), rafId = 0, idleAt = performance.now(), idle = true;
const tasks = new Set();
const tick = (dt) => { for (const f of [...tasks]) { try { if (f(vt, dt) === false) tasks.delete(f); } catch (e) { tasks.delete(f); console.error(e); } } };
function loop(t) {
  rafId = 0;
  const dt = Math.max(0, Math.min(50, t - lastT)); lastT = Math.max(lastT, t);
  if (!window.__moManual) { vt += dt; tick(dt); }
  schedule();
}
function schedule() {
  if (rafId) return;
  if (!tasks.size || document.hidden) { if (!idle) { idle = true; idleAt = performance.now(); } return; }
  rafId = requestAnimationFrame(loop);
}
function wake() {
  if (rafId || !tasks.size || document.hidden) return;
  if (idle) {                                   // 真的停过：补上停着的这段真实时间，从现在起计帧
    const n = performance.now();
    if (!window.__moManual) vt += n - idleAt;
    idle = false; lastT = n;
  }
  schedule();
}
document.addEventListener('visibilitychange', () => { if (document.hidden) { if (rafId) cancelAnimationFrame(rafId); rafId = 0; if (!idle) { idle = true; idleAt = performance.now(); } } else wake(); });
// 测试用：手动推进时钟
window.__moAdv = async (ms, step = 16) => { for (let i = 0; i < ms; i += step) { vt += step; for (const an of document.getAnimations()) { an.pause(); an.currentTime = (an.currentTime || 0) + step; } tick(step); for (const an of document.getAnimations()) an.pause(); await new Promise(r => setTimeout(r, 0)); } };
const run = f => (tasks.add(f), wake(), f);
MO.now = () => vt + (idle && !window.__moManual ? performance.now() - idleAt : 0);   // 共享时钟的虚拟时间（__moAdv 推进）
MO.activeCount = () => tasks.size;          // F.3：空闲时应为 0（gate U0 / 分镜 0.2）
MO.rafLive = () => !!rafId;                 // Tester 一般 14：空闲时为 false
MO.clockIdle = () => idle;                  // 2026-12-16：共享时钟是否真的停着（只有停着时 MO.now() 才补真实时间）
// cubic-bezier(x1,y1,x2,y2) → k ↦ 进度（与 CSS 同一条曲线；二分求 t）
const bez = (x1, y1, x2, y2) => k => {
  if (k <= 0) return 0; if (k >= 1) return 1;
  let lo = 0, hi = 1, m = .5;
  for (let i = 0; i < 40; i++) { m = (lo + hi) / 2; const x = 3 * (1 - m) ** 2 * m * x1 + 3 * (1 - m) * m * m * x2 + m ** 3; if (x < k) lo = m; else hi = m; }
  return 3 * (1 - m) ** 2 * m * y1 + 3 * (1 - m) * m * m * y2 + m ** 3;
};
const E = {
  lin: k => k,                              // 只给匀速段与物理下落（SKILL §3.2）
  // 与 :root 的 --ease-* 一一对应（SKILL §2.2）。U3 起旧动效 #1–#8 也只用这些名字（原来的 oc / ic / ioc / ios 已删除）
  out: bez(.23, 1, .32, 1), inOut: bez(.77, 0, .175, 1), drawer: bez(.32, .72, 0, 1), emph: bez(.05, .7, .1, 1),
  exit: bez(.3, 0, .8, .15), sew: bez(.6, .1, .3, 1), pop: bez(.3, 1.5, .5, 1),
  link: bez(.65, 0, .35, 1),                // R-007 PR A（V4.1 §7）：卡片到右栏的连线揭开
};
E.spring = E.pop;
// 时长：读 :root 的 --d-* token（分镜 0.3），JS 里不写字面毫秒。MO.D.fast === 140 等。
const D_NAMES = ['anticip', 'snip', 'instant', 'fold', 'fast', 'lite', 'base', 'shake', 'cut', 'pop', 'slow', 'roll', 'ring-sm', 'mist',
  'cloth', 'enter', 'flight', 'ring', 'seam', 'edge', 'hero', 'tfx-prism', 'hold', 'toast', 'toast-act',
  'coin-merge', 'splash', 'wizard-at', 'wheel-gap', 'wheel-cool', 'nav-burst', 'hint', 'reveal-hold', 'reveal', 'seen'];
D_NAMES.push('cutout', 'mode-in', 'mode-out', 'circle-max', 'doherty', 'dblclick');   // 2.2 UI 刷新 A：配乐屏换场景飞线、场景管理模式（剪圈 / 扩开 / 收回）、画圈时间窗
D_NAMES.push('eq-put', 'eq-burst');   // R-004 P1 名人堂换称号
// R-007 PR A（V4.1 §7 冻结；区间拆成具名单值）：MO.D.exitPage / exitBar / exitTitle / enterPage / enterPageDelay / enterTitle /
// enterTitleDelay / link / linkReveal / breath。值只在 :root 的 --d-* 里（这里只登记名字，测试核对两边一一对应）
D_NAMES.push('exit-page', 'exit-bar', 'exit-title', 'enter-page', 'enter-page-delay', 'enter-title', 'enter-title-delay', 'link', 'link-reveal', 'breath');
D_NAMES.push('theme');                    // R-007 PR A（B2）：主题底色交叉淡化 MO.D.theme（--d-theme 360ms；V4.1 的 360 不改 --d-slow）
D_NAMES.push('hd-frame');                 // 名人堂称号详情页：换外框 / 出预览前的停稳时间（MO.D.hdFrame）
const D = {};
const readD = () => {
  const cs = getComputedStyle(document.documentElement);
  const ms = v => { v = (v || '').trim(); const m = /^var\(--d-([a-z-]+)\)$/.exec(v); if (m) return ms(cs.getPropertyValue('--d-' + m[1]));
    return v.endsWith('ms') ? parseFloat(v) : v.endsWith('s') ? parseFloat(v) * 1000 : NaN; };
  for (const n of D_NAMES) D[n.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = ms(cs.getPropertyValue('--d-' + n));
  D.stagger = ms(cs.getPropertyValue('--stagger')); D.staggerCard = ms(cs.getPropertyValue('--stagger-card')); D.idleAfter = ms(cs.getPropertyValue('--idle-after'));
  // WAAPI / CSS 用的缓动字符串，直接取 :root 的 --ease-*（Tester 重要 2：JS 里不再重写 cubic-bezier）
  for (const n of ['out', 'in-out', 'drawer', 'emph', 'exit', 'sew', 'pop', 'spring', 'link'])
    EC[n.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = (cs.getPropertyValue('--ease-' + n) || '').trim() || 'linear';
};
const EC = {};
D_NAMES.push('fan', 'fan-out');          // UI 刷新 2.2 §2（塔罗花色展开 / 收起）：MO.D.fan / MO.D.fanOut
readD();
Object.assign(MO, {E, D, EC, readD, bez});
const tween = (dur, fn, ease = E.inOut) => new Promise(res => { const t0 = MO.now(); run(t => { const k = Math.min(1, (t - t0) / dur); fn(ease(k), k); if (k >= 1) { res(); return false; } }); });
const wait = ms => tween(ms, () => {}, E.lin);
const lerp = (a, b, k) => a + (b - a) * k;
Object.assign(MO, {tween, wait, run});
// ---------- round9 PR-3：配乐屏新外观的动效底座（MOTION-DESIGN §2 第 1–3 条、§5.11、§10；这一版没有任何画面，只有底座和测试钩子）----------
// MO.TL(kind, segs, o)：一个动画 = 一组分段 {t 开始, d 时长, e 缓动（MO.E 里的函数，默认匀速）, fn(eased, k)}，挂在共享时钟上（__moManual / __moAdv 能冻结、逐帧推）。
// - 同一类（kind：scene / song / pp / prev / pick / pickrow / look / entry / press）任何时刻最多一个：新的开始前先 finish() 旧的；
// - finish()：所有分段直接写成终态（fn(1, 1)），删掉登记的节点（o.nodes：针、剪刀、针脚），退订时钟——屏幕上不留半截线头；
// - 首帧规则：时间原点 t0 = 输入时刻 − lead（默认一帧 16.7ms），创建时同步跑一次 step，事件处理函数里就写出第 1 帧，不等 rAF；
// - window.__moLog 记每条时间轴 {kind, t0, input, end, how}（end 相对 t0，how = 'end' 自然走完 / 'finish' 被打断或跳终态），时序测试读它。
// MO.G：音浪门控（§2 第 1 条），转场只写 base（整体高度系数）和 front（重新长出来的前沿 x，0–1）；各外观的画法读它，不另开循环。
const TLS = new Map();
const LOG = window.__moLog = window.__moLog || [];
const LEAD = 16.7;                                        // 一帧（60Hz）；首帧规则的时间轴提前量，不是动画时长
MO.G = {base: 1, front: 1};
MO.LEAD = LEAD;                                           // 只读：时间轴原点比输入早的那一帧（silk_fx 标题平移要让数据帧正好是起点）
function tlStep(x, now) {
  const t = now - x.t0;
  for (const g of x.segs) {
    if (g.k >= 1 || t < g.t) continue;
    const k = g.d > 0 ? Math.min(1, (t - g.t) / g.d) : 1;
    g.k = k; g.fn((g.e || E.lin)(k), k);
  }
  return t < x.end;
}
function tlEnd(x, how) {
  if (x.done) return;
  x.done = true; tasks.delete(x.task); if (TLS.get(x.kind) === x) TLS.delete(x.kind);
  if (how === 'finish') for (const g of x.segs) if (g.k < 1) { g.k = 1; g.fn(1, 1); }
  for (const n of x.nodes) if (n && n.remove) n.remove();
  x.rec.end = Math.round((MO.now() - x.t0) * 10) / 10; x.rec.how = how;
  if (x.onEnd) try { x.onEnd(how); } catch (e) { console.error(e); }
}
MO.TL = (kind, segs, o = {}) => {
  MO.TL.finish(kind);
  const input = o.input != null ? o.input : MO.now(), lead = o.lead != null ? o.lead : LEAD;
  const x = {kind, segs: segs.map(g => Object.assign({}, g, {k: -1})), t0: input - lead, input, nodes: o.nodes || [], onEnd: o.onEnd, done: false};
  x.end = Math.max(0, ...x.segs.map(g => g.t + (g.d || 0)));
  x.rec = {kind, t0: x.t0, input, end: null, how: ''};
  LOG.push(x.rec); if (LOG.length > 200) LOG.splice(0, LOG.length - 200);
  TLS.set(kind, x);
  x.finish = () => tlEnd(x, 'finish');
  if (!tlStep(x, MO.now())) { tlEnd(x, 'end'); return x; }      // 第 1 帧：同步写出
  x.task = run(now => { if (x.done) return false; if (tlStep(x, now)) return; tlEnd(x, 'end'); return false; });
  return x;
};
MO.TL.finish = kind => { const x = TLS.get(kind); if (x) tlEnd(x, 'finish'); };
MO.TL.finishAll = () => { for (const x of [...TLS.values()]) tlEnd(x, 'finish'); };
MO.TL.live = kind => (kind ? TLS.has(kind) : TLS.size > 0);
// 雾环（分镜 G.2）：环带径向渐变，半径 1.42×宿主；full 带 4–6 粒上飘薄雾点，lite 只有环且更淡。
// 用 WAAPI（__moAdv 能逐帧推进），结束即移除节点，不留循环。
MO.mistRing = (host, o = {}) => new Promise(res => {
  if (!host || MO.level() === 'off') return res();
  const lite = o.lite || MO.level() === 'lite';
  // o.grow = [起, 终] 缩放（R203 M1 末剪"炸开"）：前段 ease-out 冲到 55%，之后匀速散开、透明度匀速退（不在峰值上停住）；o.at = 峰值位置；o.peak / o.bold 见下
  // o.size（R203 M1）：调用方已知宿主边长时直接给，不在动画开始那一帧量宿主（强制布局）
  const r = o.size ? null : host.getBoundingClientRect(), side = (o.size || Math.max(r.width, r.height)) * 1.42;   // 半径 = 1.42 × 宿主半径
  const ring = document.createElement('i');
  ring.className = 'mo-mist';
  ring.setAttribute('aria-hidden', 'true');
  ring.style.cssText = `position:absolute;pointer-events:none;left:50%;top:50%;width:${side}px;height:${side}px;margin:${-side / 2}px 0 0 ${-side / 2}px;border-radius:50%;opacity:0;` +
    // U1-fix（Improver §4）：环内完全透明、没有硬边——内缘 --mist 0 → 外晕 --lace .5 → 0 的径向衰减，外缘羽化 ≥ 6px。
    //   r1 在 70% 处从透明直接跳到 --mist，环内露出的底色读成一块深色圆盘（F3-reveal-full #24–#30）。
    (o.bold   // o.bold（R203 M1，剪刀末剪）：内缘更亮更宽、往里多晕开一段（环心仍完全透明，不成实心盘），深色和浅色布上都读得出"一圈"
      ? 'background:radial-gradient(circle closest-side,transparent 0 42%,color-mix(in srgb,var(--mist) 18%,transparent) 54%,color-mix(in srgb,var(--mist) 90%,transparent) 66%,color-mix(in srgb,var(--lace) 70%,transparent) 74%,color-mix(in srgb,var(--lace) 25%,transparent) 87%,transparent 100%)'
      : 'background:radial-gradient(circle closest-side,transparent 0 58%,color-mix(in srgb,var(--mist) 0%,transparent) 62%,color-mix(in srgb,var(--mist) 45%,transparent) 71%,color-mix(in srgb,var(--lace) 50%,transparent) 76%,color-mix(in srgb,var(--lace) 18%,transparent) 87%,transparent 100%)');
  if (!o.size && getComputedStyle(host).position === 'static') host.style.position = 'relative';
  host.append(ring);
  // o.dur（U3 r2）：调用方要求整段（含薄雾点的错开）在这个时长内结束，例如剪刀转场的末剪要在 --d-seam 之内收尾
  const dur = o.dur || (lite ? D.lite : D.mist), peak = lite ? .3 : (o.peak || .55), dk = o.dur ? o.dur / D.mist : 1, gr = o.grow || [.96, 1.04];
  // 整体 linear，缓动放在每段关键帧上（整体用 ease-out 会让 40% 的峰值提前到 ~5% 的时刻；U1 联系表 F3-mist-full r1 #01）。
  // 退场段用 --ease-in-out（Tester 一般 6：ease-out 退场 80ms 就掉到 .05，后面 136ms 看不见，像被掐断）。
  const eo = EC.out, eio = EC.inOut;
  const kf = lite ? [{opacity: 0, easing: eo}, {opacity: peak, offset: .4, easing: eio}, {opacity: 0}]
    : [{opacity: 0, transform: `scale(${gr[0]})`, easing: eo}, {opacity: peak, offset: o.at || .4, transform: `scale(${o.grow ? (gr[0] + .55 * (gr[1] - gr[0])).toFixed(3) : 1})`, easing: o.grow ? 'linear' : eio}, {opacity: 0, transform: `scale(${gr[1]})`}];
  const anims = [ring.animate(kf, {duration: dur, easing: 'linear', fill: 'forwards'})];
  const nodes = [ring];
  if (!lite) {
    const n = 4 + Math.round(Math.random() * 2);
    for (let i = 0; i < n; i++) {
      const m = document.createElement('i'), a = (i / n) * Math.PI * 2 + .4, rr = side * .36;
      m.setAttribute('aria-hidden', 'true');
      m.style.cssText = `position:absolute;pointer-events:none;left:calc(50% + ${Math.cos(a) * rr}px);top:calc(50% + ${Math.sin(a) * rr}px);width:3px;height:3px;margin:-1.5px;border-radius:50%;background:var(--mist);opacity:0`;
      host.append(m); nodes.push(m);
      anims.push(m.animate([{opacity: 0, transform: 'translateY(0)', easing: eo}, {opacity: .7, offset: .35, easing: eo}, {opacity: 0, transform: `translateY(${-4 - (i % 3) * 2}px)`}],
        {duration: dur - i * D.stagger * .5 * (o.dur ? dk : 0), delay: i * D.stagger * .5 * dk, easing: 'linear', fill: 'forwards'}));
    }
  }
  // 结束按共享时钟等（U6：__moAdv 冻结推进时 paused 的 WAAPI 不会 resolve finished，节点会留下）
  MO.wait(Math.max(...anims.map(a => a.effect.getComputedTiming().endTime))).then(() => { nodes.forEach(n => n.remove()); res(); });
});

// ---------- 渐变、图案 ----------
const defs = sv('svg', {width: 0, height: 0, style: 'position:absolute', 'aria-hidden': 'true'});
defs.innerHTML = `<defs>
<linearGradient id="mo-steel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset=".45" stop-color="#c3cad8"/><stop offset="1" stop-color="#5b6478"/></linearGradient>
<linearGradient id="mo-gold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff6d8"/><stop offset=".4" style="stop-color:var(--gold)"/><stop offset="1" style="stop-color:var(--gold-lo)"/></linearGradient>
<linearGradient id="mo-gem" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#d8f6ff"/><stop offset="1" stop-color="#3a8fd8"/></linearGradient>
<radialGradient id="mo-btn" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fff3d6"/><stop offset=".55" style="stop-color:var(--gold)"/><stop offset="1" stop-color="#9c7b37"/></radialGradient>
<pattern id="mo-weave" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#1f2a4c"/><path d="M0 1.5h6M0 4.5h6" stroke="#2a375f" stroke-width="1.2"/><path d="M1.5 0v6M4.5 0v6" stroke="#18213d" stroke-width=".8"/></pattern>
<pattern id="mo-weaveG" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#123a2c"/><path d="M0 1.5h6M0 4.5h6" stroke="#1b5440" stroke-width="1.2"/><path d="M1.5 0v6M4.5 0v6" stroke="#0d2a20" stroke-width=".8"/></pattern>
</defs>`;
document.body.append(defs);
// 全窗口的透明层：针、剪刀、线头都画在这上面
const layer = sv('svg', {class: 'mo-layer'});
document.body.append(layer);
const fitLayer = () => layer.setAttribute('viewBox', `0 0 ${innerWidth} ${innerHeight}`);
addEventListener('resize', fitLayer); fitLayer();

const css = document.createElement('style');
css.textContent = `
.mo-layer{position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:95;overflow:visible}
.mo-ov{position:absolute;pointer-events:none;overflow:visible}
.mo-dimple{position:absolute;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;pointer-events:none;opacity:0;
  background:radial-gradient(circle,rgba(0,0,0,.45),rgba(0,0,0,.15) 35%,rgba(0,0,0,0) 68%)}
#syncbar .pbar.mo{height:34px;background:none;overflow:visible;border-radius:0}
#syncbar .pbar.mo i{display:none}
#syncbar .pbar.mo svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
label.sw.mo-sw,.fr label.sw.mo-sw{width:58px;height:30px}
.sw.mo-sw span{display:none}
.sw.mo-sw svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.sw.mo-sw input:focus-visible~svg{outline:2px solid var(--gwen-hi);outline-offset:2px;border-radius:15px}
.toast.mo{transition:none;opacity:0;display:flex;align-items:center;gap:10px;padding:10px 20px 10px 14px;overflow:visible;
  background-image:repeating-linear-gradient(0deg,rgba(255,255,255,.035) 0 1px,transparent 1px 3px),repeating-linear-gradient(90deg,rgba(255,255,255,.03) 0 1px,transparent 1px 3px)}
.toast.mo .ic{width:16px;height:16px;flex:none}
.toast.mo .sh{position:absolute;left:8%;right:8%;bottom:-10px;height:12px;border-radius:50%;background:rgba(0,0,0,.45);filter:blur(5px);z-index:-1}
`;
document.head.append(css);

// ---------- 金针：针尖在原点，朝 +x ----------
function needle(parent, s = 1) {
  const g = sv('g', {}, parent);
  const shape = `M0 0 L${-8 * s} ${-1.4 * s} L${-30 * s} ${-1.6 * s} Q${-33 * s} ${-1.6 * s} ${-33 * s} 0 Q${-33 * s} ${1.6 * s} ${-30 * s} ${1.6 * s} L${-8 * s} ${1.4 * s}Z`;
  const sh = sv('g', {opacity: .35}, g);
  sv('path', {d: shape, fill: '#000'}, sh);
  const body = sv('g', {}, g);
  sv('path', {d: shape, fill: 'url(#mo-gold)', stroke: '#6b4a14', 'stroke-width': .3 * s}, body);
  sv('ellipse', {cx: -26.5 * s, cy: 0, rx: 3 * s, ry: .55 * s, fill: '#0b1020'}, body);
  sv('path', {d: `M${-33 * s} 0 l${-2.4 * s} ${-2 * s} l${-2.4 * s} ${2 * s} l${2.4 * s} ${2 * s}Z`, fill: 'url(#mo-gem)', stroke: 'var(--gold)', 'stroke-width': .4 * s}, body);
  sv('path', {d: `M${-5 * s} ${-.7 * s} L${-23 * s} ${-.8 * s}`, stroke: '#fff', 'stroke-opacity': .85, 'stroke-width': .5 * s}, body);
  return {g, sh, body, eye: 26.5 * s};
}

// ---------- 缝纫：沿路径一上一下地走 ----------
function sew(svg, d, o) {
  o = Object.assign({dur: D.seam, dash: 8, gap: 5, color: 'var(--gold)', w: 1.8, ns: 1, ease: E.sew}, o);
  const g = sv('g', {}, svg);
  const P = sv('path', {d, fill: 'none'}, g);
  const L = P.getTotalLength(), per = o.dash + o.gap;
  const st = sv('g', {}, g);
  const th = sv('path', {fill: 'none', stroke: o.color, 'stroke-width': o.w * .7, 'stroke-linecap': 'round'}, g);
  const nd = needle(g, o.ns);
  let idx = -1, cur = null, lastEnd = null, stop = false;
  const pt = s => P.getPointAtLength(Math.max(0, Math.min(L, s)));
  const place = (s, depth) => {
    const a = pt(s - 1), b = pt(s + 1), p = pt(s);
    const ang = Math.atan2(b.y - a.y, b.x - a.x);
    nd.g.setAttribute('transform', `translate(${p.x} ${p.y}) rotate(${ang * 180 / Math.PI}) scale(${1 - .5 * depth} ${1 - .08 * depth})`);
    nd.body.setAttribute('opacity', 1 - .35 * depth);
    nd.sh.setAttribute('transform', `translate(${(1 - depth) * 2.5} ${(1 - depth) * 3.5})`);
    return {p, ang};
  };
  const draw = s => {
    if (stop) return;
    const i = Math.floor(s / per), ph = s - i * per;
    if (i !== idx && i * per < L) {
      if (cur) { const f = pt(Math.min(idx * per + o.dash, L)); cur.setAttribute('x2', f.x); cur.setAttribute('y2', f.y); }
      for (let j = idx + 1; j <= i && j * per < L; j++) {
        const a = pt(j * per), f = pt(Math.min(j * per + o.dash, L));
        cur = sv('line', {x1: a.x, y1: a.y, x2: j < i ? f.x : a.x, y2: j < i ? f.y : a.y, stroke: o.color, 'stroke-width': o.w, 'stroke-linecap': 'round'}, st);
      }
      idx = i;
    }
    const up = ph <= o.dash, end = Math.min(i * per + Math.min(ph, o.dash), L);
    const e = pt(end); cur.setAttribute('x2', e.x); cur.setAttribute('y2', e.y); lastEnd = e;
    const depth = up ? 0 : Math.sin(Math.PI * (ph - o.dash) / o.gap);
    const {p, ang} = place(s, depth);
    const ex = p.x - Math.cos(ang) * nd.eye, ey = p.y - Math.sin(ang) * nd.eye;
    const mx = (ex + e.x) / 2 - Math.sin(ang) * 5, my = (ey + e.y) / 2 + Math.cos(ang) * 5;
    const ca = Math.cos(ang), sa = Math.sin(ang), wob = Math.sin(vt / 120) * 2;
    th.setAttribute('d', `M${e.x} ${e.y} Q${mx} ${my} ${ex} ${ey} Q${ex - ca * 10 - sa * (6 + wob)} ${ey - sa * 10 + ca * (6 + wob)} ${ex - ca * 22 - sa * (3 - wob)} ${ey - sa * 22 + ca * (11 + wob)}`);
  };
  draw(0);
  const done = tween(o.dur, k => draw(k * L), o.ease).then(async () => {
    if (stop) return;
    const {p, ang} = place(L, 0);
    sv('circle', {cx: lastEnd.x, cy: lastEnd.y, r: o.w * 1.1, fill: o.color}, st);
    await tween(D.base, k => {      // 针抽出、线头淡出
      nd.g.setAttribute('transform', `translate(${p.x + Math.cos(ang) * 18 * k} ${p.y + Math.sin(ang) * 18 * k - 14 * k}) rotate(${ang * 180 / Math.PI - 30 * k})`);
      nd.g.setAttribute('opacity', 1 - k); th.setAttribute('opacity', .9 * (1 - k));
    }, E.out);
    nd.g.remove(); th.remove();
  });
  return {g, st, done, L, kill() { stop = true; g.remove(); }};
}
async function unpick(h, dur = D.base) {
  const ls = [...h.st.querySelectorAll('line')];
  h.st.querySelectorAll('circle').forEach(d => d.remove());
  await tween(dur, k => {
    const n = ls.length, cut = n * (1 - k);
    ls.forEach((l, i) => {
      if (i >= cut) { l.setAttribute('opacity', 0); return; }
      const f = Math.min(1, cut - i);
      if (l._x2 == null) { l._x2 = +l.getAttribute('x2'); l._y2 = +l.getAttribute('y2'); }
      const x1 = +l.getAttribute('x1'), y1 = +l.getAttribute('y1');
      l.setAttribute('x2', lerp(x1, l._x2, f)); l.setAttribute('y2', lerp(y1, l._y2, f));
    });
  }, E.exit);
  h.g.remove();
}
const rr = (x, y, w, h, r) => { r = Math.max(0, Math.min(r, w / 2, h / 2)); return `M${x + r} ${y} H${x + w - r} Q${x + w} ${y} ${x + w} ${y + r} V${y + h - r} Q${x + w} ${y + h} ${x + w - r} ${y + h} H${x + r} Q${x} ${y + h} ${x} ${y + h - r} V${y + r} Q${x} ${y} ${x + r} ${y}`; };
const radius = e => parseFloat(getComputedStyle(e).borderTopLeftRadius) || 8;
const colorOf = (e, fb) => (getComputedStyle(e).getPropertyValue('--c') || '').trim() || fb;
// U8：颜色走 token（解析成实际值，WAAPI 的 boxShadow 关键帧也能用）
const tok = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

// ---------- 1 按下：针扎一针 ----------
let pid = 0;
// 针、线、十字针都画在按下点的坐标系里（x, y），整组每帧按按钮的当前位置平移：按钮在扎针期间被排版挤动（组排页第一注插入新行、
// 按钮下移 42px）时针跟着按钮走，不会穿过别的内容，也不会落在空白处（gate U5 B3）。按钮被更高的弹窗盖住、被隐藏或移出文档时，
// 针当场收掉（N6：借款确认框弹出时针不能画在遮罩上面）。
const coveredBy = b => [...document.querySelectorAll('.modal.on')].some(m => !m.contains(b));
async function press(b, e) {
  const x = e.clientX, y = e.clientY, id = 'mo-c' + (pid++);
  const A = 118 * Math.PI / 180, ux = Math.cos(A), uy = Math.sin(A), NL = 1.1, EYE = 26.5 * NL;
  const col = colorOf(b, tok('--gold'));
  const g = sv('g', {}, layer);
  const r0 = b.getBoundingClientRect(), ox = x - r0.left, oy = y - r0.top;
  const follow = () => {
    if (!g.isConnected) return false;
    const r = b.isConnected ? b.getBoundingClientRect() : null;
    if (!r || !r.width || !r.height || coveredBy(b)) { g.remove(); return false; }
    const dx = r.left + ox - x, dy = r.top + oy - y;
    g.setAttribute('transform', dx || dy ? `translate(${dx.toFixed(1)} ${dy.toFixed(1)})` : '');
  };
  // 每帧先于下面的 tween 跑（同一个 tick 里按加入顺序执行）：这一帧画出来的针已经在按钮的新位置上
  run(follow);
  const cp = sv('clipPath', {id}, g); const cr = sv('rect', {x: -60, y: -10, width: 60, height: 20}, cp);
  const holder = sv('g', {}, g); const nd = needle(holder, NL); nd.g.setAttribute('clip-path', `url(#${id})`);
  const thread = sv('path', {fill: 'none', stroke: col, 'stroke-width': 1.4, 'stroke-linecap': 'round', opacity: 0}, g);
  const setN = (dist, depth) => {
    const tx = x + ux * (depth - dist), ty = y + uy * (depth - dist);
    holder.setAttribute('transform', `translate(${tx} ${ty}) rotate(${A * 180 / Math.PI})`);
    cr.setAttribute('width', 60 - depth);
    return [tx - ux * EYE, ty - uy * EYE];
  };
  setN(60, 0);
  await tween(D.fast, k => setN(lerp(60, 0, k), 0), E.out);
  // 按钮在扎的那一点陷下去再弹回
  if (b.isConnected) {
    const lx = ox, ly = oy;                       // 相对按钮的扎针点（按钮此刻可能已被挤动）
    const dim = document.createElement('span'); dim.className = 'mo-dimple'; dim.style.left = lx + 'px'; dim.style.top = ly + 'px'; b.append(dim);
    b.style.transformOrigin = `${lx}px ${ly}px`;
    b.animate([{transform: 'none'}, {transform: 'scale(.95) translateY(1px)', offset: .3}, {transform: 'scale(1.012)', offset: .65}, {transform: 'none'}], {duration: D.ring, easing: EC.out});
    dim.animate([{opacity: 0, transform: 'scale(.4)'}, {opacity: 1, transform: 'scale(1)', offset: .3}, {opacity: 0, transform: 'scale(1.3)'}], {duration: D.seam, easing: EC.out}).onfinish = () => dim.remove();
  }
  await tween(D.instant, k => setN(0, 10 * k), E.exit);
  await wait(D.anticip);
  thread.setAttribute('opacity', 1);
  let ex = x, ey = y;
  await tween(D.base, k => {
    [ex, ey] = setN(lerp(0, 40, k), lerp(10, 0, Math.min(1, k * 2.5)));
    thread.setAttribute('d', `M${x} ${y} Q${(x + ex) / 2 + 8} ${(y + ey) / 2 + 3} ${ex} ${ey}`);
  }, E.out);
  holder.animate([{opacity: 1}, {opacity: 0}], {duration: D.base, easing: EC.out, fill: 'forwards'});
  const cross = sv('g', {stroke: col, 'stroke-width': 2, 'stroke-linecap': 'round'}, g);
  const l1 = sv('line', {x1: x - 4, y1: y - 4, x2: x - 4, y2: y - 4}, cross), l2 = sv('line', {x1: x + 4, y1: y - 4, x2: x + 4, y2: y - 4}, cross);
  const sx = ex, sy = ey;
  await tween(D.fast, k => thread.setAttribute('d', `M${x} ${y} Q${lerp((x + sx) / 2 + 8, x, k)} ${lerp((y + sy) / 2 + 3, y, k)} ${lerp(sx, x, k)} ${lerp(sy, y, k)}`), E.exit);
  thread.remove();
  await tween(D.instant, k => { l1.setAttribute('x2', x - 4 + 8 * k); l1.setAttribute('y2', y - 4 + 8 * k); }, E.out);
  await tween(D.instant, k => { l2.setAttribute('x2', x + 4 - 8 * k); l2.setAttribute('y2', y - 4 + 8 * k); }, E.out);
  await wait(D.enter);
  await tween(D.edge, k => cross.setAttribute('opacity', 1 - k), E.inOut);
  g.remove();
}

// ---------- 2 悬停：飞快缝一圈（主要按钮） ----------
function hoverIn(b) {
  if (b._mo) return;
  const W = b.offsetWidth + 12, H = b.offsetHeight + 12;
  if (W < 20 || H < 20) return;
  const o = sv('svg', {class: 'mo-ov', viewBox: `0 0 ${W} ${H}`, style: `left:-6px;top:-6px;width:${W}px;height:${H}px`}, b);
  const h = sew(o, rr(3, 3, W - 6, H - 6, radius(b) + 3), {dur: D.ringSm, color: colorOf(b, tok('--gold')), dash: 5, gap: 4, ns: .5, w: 1.4, ease: E.sew});   // SKILL §4 #2
  b._mo = {o, h};
}
async function hoverOut(b) {
  const m = b._mo; if (!m) return; b._mo = null;
  await m.h.done; await unpick(m.h, D.base); m.o.remove();
}

// ---------- 3 卡片：沿边缝一圈 ----------
function stitchCard(card) {
  if (!card) return;
  card.querySelectorAll(':scope > .mo-ov').forEach(x => x.remove());
  const W = card.offsetWidth, H = card.offsetHeight;
  const o = sv('svg', {class: 'mo-ov', viewBox: `0 0 ${W} ${H}`, style: `left:0;top:0;width:${W}px;height:${H}px;z-index:3`}, card);
  const col = colorOf(card, tok('--gold'));
  const h = sew(o, rr(6, 6, W - 12, H - 12, Math.max(4, radius(card) - 4)), {dur: D.seam, color: col, dash: 8, gap: 5, ns: 1.15, w: 2});   // SKILL §4 #3：--d-seam --ease-sew
  h.done.then(async () => {
    card.animate([{boxShadow: `0 0 0 1px ${col},0 0 0 ${col}`}, {boxShadow: `0 0 0 1px ${col},0 0 34px -4px ${col}`, offset: .35}, {boxShadow: '0 0 0 0 transparent'}], {duration: D.edge, easing: EC.out});
    await wait(D.hold);
    o.animate([{opacity: 1}, {opacity: 0}], {duration: D.seam, easing: EC.out, fill: 'forwards'}).onfinish = () => o.remove();
  });
}

// ---------- 4 同步进度：针的位置就是进度 ----------
function setupProgress() {
  const bar = q('#sync-p') && q('#sync-p').parentElement, box = q('#syncbar');
  if (!bar || !box) return;
  bar.classList.add('mo');
  const s = sv('svg', {}, bar);
  let W = 0, sts, th, nd, idx, cur, lastX, shown, vel, target, on = false, wasOn = false;
  const y0 = 12, bh = 14, sy = y0 + bh / 2, per = 12, dash = 6;
  const build = () => {
    W = bar.clientWidth; s.setAttribute('viewBox', `0 0 ${W} 34`); s.innerHTML = '';
    sv('rect', {x: 0, y: y0 + 2, width: W, height: bh, rx: 4, fill: '#000', opacity: .3}, s);
    sv('rect', {x: 0, y: y0, width: W, height: bh, rx: 4, fill: 'url(#mo-weave)'}, s);
    sv('path', {d: `M3 ${y0 + 2.2} H${W - 3} M3 ${y0 + bh - 2.2} H${W - 3}`, stroke: '#33416d', 'stroke-width': 1, 'stroke-dasharray': '3 3'}, s);
    sts = sv('g', {}, s); th = sv('path', {fill: 'none', stroke: 'var(--dc,#3DDC97)', 'stroke-width': 1.2, 'stroke-linecap': 'round'}, s);
    nd = needle(sv('g', {}, s), 1.15);
    idx = -1; cur = null; lastX = 8;
  };
  const read = () => { const w = parseFloat(q('#sync-p').style.width); return isFinite(w) ? w : 0; };
  // 只在同步条显示时订阅时钟（空闲 MO.activeCount() === 0，分镜 0.2）
  let live = false;
  const wake = () => { if (live || !box.classList.contains('on')) return; live = true; run(tick); };
  new MutationObserver(wake).observe(box, {attributes: true, attributeFilter: ['class']});
  const tick = (t, dt) => {
    on = box.classList.contains('on');
    if (!on) { wasOn = false; live = false; return false; }
    if (!wasOn || bar.clientWidth !== W) { build(); shown = wasOn ? shown : 0; vel = 0; wasOn = true;
      // 宽度变了就把已缝好的针脚直接补上
      const x = 8 + (W - 16) * shown / 100; for (let j = 0; 8 + j * per < x; j++) { const a0 = 8 + j * per; cur = sv('line', {x1: a0, y1: sy, x2: Math.min(a0 + dash, x), y2: sy, stroke: 'var(--dc,#3DDC97)', 'stroke-width': 2, 'stroke-linecap': 'round'}, sts); idx = j; } }
    const ind = bar.classList.contains('ind');
    target = ind ? shown : read();
    if (target < shown - 5) { build(); shown = 0; vel = 0; }
    const a = (target - shown) * 0.00012 - vel * 0.022; vel += a * dt; shown += vel * dt;
    if (Math.abs(target - shown) < .05 && Math.abs(vel) < .0005) { shown = target; vel = 0; }
    const sx = 8 + (W - 16) * Math.min(100, Math.max(0, shown)) / 100;
    const i = Math.floor((sx - 8) / per), ph = (sx - 8) - i * per;
    if (i > idx) { if (cur) cur.setAttribute('x2', 8 + idx * per + dash); for (let j = idx + 1; j <= i; j++) { const a0 = 8 + j * per; cur = sv('line', {x1: a0, y1: sy, x2: a0, y2: sy, stroke: 'var(--dc,#3DDC97)', 'stroke-width': 2, 'stroke-linecap': 'round'}, sts); if (j < i) cur.setAttribute('x2', a0 + dash); } idx = i; }
    const up = ph <= dash;
    if (cur) { const e = 8 + i * per + Math.min(ph, dash); cur.setAttribute('x2', e); lastX = e; }
    const depth = up ? 0 : Math.sin(Math.PI * (ph - dash) / (per - dash));
    // 还在取歌单信息、或者网速卡住时：针停在半空轻轻晃
    const idle = (ind || Math.abs(vel) < .0008) ? Math.sin(t / D.cut) * 1.6 : 0;   // 周期取 --d-cut（加载动画，§3.5 豁免；同步条收起即退订）
    const tipY = y0 - 5 + depth * 13 + idle, ang = -12 + depth * 50;
    nd.g.setAttribute('transform', `translate(${sx} ${tipY}) rotate(${ang})`);
    const r = ang * Math.PI / 180, ex = sx - Math.cos(r) * nd.eye, ey = tipY - Math.sin(r) * nd.eye;
    th.setAttribute('d', `M${lastX} ${sy} Q${(lastX + ex) / 2} ${Math.min(sy, ey) - 4} ${ex} ${ey}`);
  };
  wake();
}

// ---------- 5 开关：滚动的纽扣 ----------
function buttonSwitch(get, set) {
  const l = document.createElement('label'); l.className = 'sw mo-sw';
  const inp = document.createElement('input'); inp.type = 'checkbox'; inp.checked = !!get();
  const s = sv('svg', {viewBox: '0 0 58 30'});
  l.append(inp, document.createElement('span'), s);
  sv('rect', {x: 1, y: 5, width: 56, height: 20, rx: 10, fill: '#000', opacity: .3, transform: 'translate(0 1.5)'}, s);
  sv('rect', {x: 1, y: 5, width: 56, height: 20, rx: 10, fill: 'url(#mo-weave)'}, s);
  const trOn = sv('rect', {x: 1, y: 5, width: 56, height: 20, rx: 10, fill: 'url(#mo-weaveG)', opacity: 0}, s);
  sv('rect', {x: 1.5, y: 5.5, width: 55, height: 19, rx: 9.5, fill: 'none', stroke: 'rgba(255,255,255,.1)'}, s);
  const seam = sv('line', {x1: 12, y1: 15, x2: 12, y2: 15, stroke: 'var(--gold)', 'stroke-width': 1.3, 'stroke-dasharray': '3 2.4', 'stroke-linecap': 'round'}, s);
  const K = sv('g', {}, s);
  sv('circle', {cx: 1, cy: 2, r: 10, fill: '#000', opacity: .35}, K);
  const rot = sv('g', {}, K);
  sv('circle', {r: 10, fill: 'url(#mo-btn)'}, rot);
  sv('circle', {r: 7.6, fill: 'none', stroke: '#9c7b37', 'stroke-width': .8}, rot);
  [[-2.5, -2.5], [2.5, -2.5], [-2.5, 2.5], [2.5, 2.5]].forEach(([x, y]) => sv('circle', {cx: x, cy: y, r: 1.2, fill: '#5d4518'}, rot));
  const x1 = sv('line', {x1: -2.5, y1: -2.5, x2: -2.5, y2: -2.5, stroke: '#7a1f3c', 'stroke-width': 1.2, 'stroke-linecap': 'round'}, rot);
  const x2 = sv('line', {x1: 2.5, y1: -2.5, x2: 2.5, y2: -2.5, stroke: '#7a1f3c', 'stroke-width': 1.2, 'stroke-linecap': 'round'}, rot);
  const L = 12, R = 46;
  let x = inp.checked ? R : L, v = 0, tg = x, sq = 1, gen = 0;
  const cross = k => { const a = Math.min(1, k * 2), b = Math.max(0, k * 2 - 1);
    x1.setAttribute('x2', -2.5 + 5 * a); x1.setAttribute('y2', -2.5 + 5 * a); x2.setAttribute('x2', 2.5 - 5 * b); x2.setAttribute('y2', -2.5 + 5 * b); };
  cross(inp.checked ? 1 : 0);
  let live = false;
  const upd = (t, dt) => {
    if (!l.isConnected && t > 0) { live = false; return false; }
    const a = (tg - x) * 0.00042 - v * 0.036; v += a * dt; x += v * dt;
    if (Math.abs(tg - x) < .02 && Math.abs(v) < .0005) { x = tg; v = 0; }
    const k = (x - L) / (R - L);
    K.setAttribute('transform', `translate(${x} 15) scale(${sq})`);
    rot.setAttribute('transform', `rotate(${(x - L) / 10 * 57.3})`);
    seam.setAttribute('x2', Math.max(L, x - 8)); seam.setAttribute('opacity', Math.min(1, k * 3));
    trOn.setAttribute('opacity', k);
    if (x === tg && v === 0 && sq === 1) { live = false; return false; }   // 停稳就退订（空闲零订阅）
  };
  const wake = () => { if (!live) { live = true; run(upd); } };
  // 2026-12-18（George 2.2.6 真机：开着的开关点一下关掉，纽扣不动，重开设置才对）：upd 停稳就退订，
  // 之后再改 tg 必须重新订阅，否则没人推纽扣。开→关是先抽线、等 D.fast 后才改 tg，那时 upd 早已退订。
  // 所以 tg 只经 aim() 改，改了就 wake()，不靠调用顺序碰巧还订着。
  const aim = v => { tg = v; wake(); };
  upd(0, 0);
  inp.onchange = async () => {
    set(inp.checked); const my = ++gen;
    if (!full()) { x = inp.checked ? R : L; aim(x); cross(inp.checked ? 1 : 0); return; }
    if (inp.checked) {
      cross(0); aim(R);
      await wait(D.base); if (my !== gen) return;          // 纽扣先滚到位（弹簧约 --d-base）
      await tween(D.pop, k => cross(k), E.out); if (my !== gen) return;      // SKILL §4 #5：--d-pop
      await tween(D.base, k => { sq = 1 - .07 * Math.sin(Math.PI * k); wake(); }, E.inOut); sq = 1;
    } else {
      await tween(D.fast, k => cross(1 - k), E.exit); if (my !== gen) return;
      aim(L);
    }
  };
  return l;
}

// ---------- 6 提示：一块布缝上去 ----------
let toastGen = 0;
async function clothToast(msg, err, act) {
  const t = q('#toast'); const my = ++toastGen;
  clearTimeout(t._h);
  t.getAnimations().forEach(a => a.cancel());
  const hint = err === 'hint'; if (hint) err = false;         // 提示（要先做一步）：「i」，不用成功的 ✓（基线 bug #8）
  t.className = 'toast mo' + (err ? ' err' : hint ? ' toast-hint' : '');
  t.innerHTML = '';
  const col = err ? tok('--danger') : tok('--gwen-hi');
  const ic = sv('svg', {class: 'ic', viewBox: '0 0 16 16'});
  ic.innerHTML = err ? `<path d="M8 3v6.2M8 12.2v.6" stroke="${col}" stroke-width="2" stroke-linecap="round"/>` : hint ? `<path d="M8 7.2v5.2M8 3.8v.6" stroke="${col}" stroke-width="2" stroke-linecap="round"/>` : `<path d="M3 8.5l3.2 3L13 4.5" fill="none" stroke="${col}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`;
  const sh = document.createElement('span'); sh.className = 'sh';
  const tx = document.createElement('span'); tx.textContent = msg;
  t.append(sh, ic, tx);
  const ab = act && window.toastActBtn ? toastActBtn(act, t, D.toastAct) : null;   // 按钮到点自己拆掉（index.html，发布阻塞 B1）
  if (ab) t.append(ab);
  if (window.toastDodge) toastDodge(t);                       // 提示别盖住它叫你去点的按钮（index.html）
  const B = 'translateX(-50%)';
  const calm = hint && !!document.querySelector('.modal.on');   // 弹窗上的提示：位置是贴着弹窗内容算好的，进场不摆、不落，只淡入，免得扫过旁边的按钮和文字（品鉴师二次复验）
  t.animate(calm ? [{transform: B, opacity: 0}, {transform: B, opacity: 1}] : [
    {transform: `${B} translateY(-40px) rotate(-3deg)`, opacity: 0, easing: EC.inOut},
    {transform: `${B} translateY(0) rotate(1deg) scaleY(.92) scaleX(1.03)`, opacity: 1, offset: .55, easing: EC.out},
    {transform: `${B} translateY(-3px) rotate(-.4deg) scaleY(1.02) scaleX(.99)`, offset: .78, easing: EC.out},
    {transform: B, opacity: 1}], {duration: calm ? D.base : D.cloth, easing: calm ? EC.out : 'linear', fill: 'forwards'});   // SKILL §4 #6：进 --d-cloth（缓动写在每段上，§2.2）
  sh.animate([{opacity: 0, transform: 'scaleX(.5)'}, {opacity: 1, transform: 'scaleX(1.05)', offset: .6}, {opacity: 1, transform: 'none'}], {duration: D.cloth, easing: EC.out, fill: 'forwards'});
  await wait(D.cloth); if (my !== toastGen) return;
  const W = t.offsetWidth, H = t.offsetHeight;
  const o = sv('svg', {class: 'mo-ov', viewBox: `0 0 ${W} ${H}`, style: `left:0;top:0;width:${W}px;height:${H}px`}, t);
  const h = sew(o, rr(4, 4, W - 8, H - 8, 7), {dur: D.seam, color: col, dash: 6, gap: 4, ns: .65, w: 1.3});
  await h.done;
  // 带动作按钮：从按钮创建起共 --d-toast-act（缝上去的时间也算在内），和后端 5 秒撤销窗口对齐（B1）
  const left = ab ? Math.max(0, ab._end - performance.now()) : 0;
  if (act && act.countdown && left > 0) {             // 撤销布片（U8）：底边一根 --gwen 线随剩余时间收短，到 0 时布片拆下（进度，不是装饰）
    const ln = document.createElement('i'); ln.className = 'ttl'; t.append(ln);
    const k0 = Math.min(1, left / D.toastAct);
    ln.animate([{transform: `scaleX(${k0})`}, {transform: 'scaleX(0)'}], {duration: left, easing: 'linear', fill: 'forwards'});
  }
  await wait(ab ? left : act ? D.toastAct : D.toast); if (my !== toastGen) return;      // 停 --d-toast（带动作按钮：到按钮拆下为止）
  unpick(h, D.base);
  await wait(D.fold); if (my !== toastGen) return;
  t.animate([{transform: B, opacity: 1}, {transform: calm ? B : `${B} translateY(-12px) rotate(1.5deg)`, opacity: 0}], {duration: D.base, easing: EC.exit, fill: 'forwards'});   // 出 --d-base（弹窗上的提示只淡出）
}

// ---------- 7 删除：剪断两头的线 ----------
// U3 补充 / U8：和导航转场、单挑剪线用同一把圣洁剪（shears.js NAV_SHEARS 素材的 small 档，经 NAV.shears）。
// 素材的支点在原点、刃尖朝 +y；这里转成刃尖朝 +x，和下面的旧画法同一坐标约定（open(k) = 每半张角 k°）。素材没读到时退回旧画法
function scissors(parent, s = .8) {
  const sh = window.NAV && NAV.shears ? NAV.shears(44) : null;
  if (sh) {
    const g = sv('g', {}, parent), inner = sv('g', {}, g);
    inner.append(sh.g);
    const bb = sh.g.getBBox(), k = 44 / Math.max(bb.height, 1);       // 和 fame.js snip() 同样按实际轮廓量长度：整把 44px（旧画法 ≈ 51px）
    inner.setAttribute('transform', `rotate(-90) scale(${k.toFixed(3)})`);
    return {g, open: k => sh.open(sh, Math.min(42, k * 1.9))};
  }
  const g = sv('g', {}, parent), inner = sv('g', {transform: `scale(${s})`}, g);
  const mk = sgn => {
    const b = sv('g', {}, inner);
    sv('path', {d: `M-2 ${sgn * -1} L40 ${sgn * -3.2} Q44 ${sgn * -1} 40 ${sgn * 1.2} L-2 ${sgn * 2.4}Z`, fill: 'url(#mo-steel)', stroke: 'var(--gold)', 'stroke-width': .7}, b);
    sv('path', {d: `M0 0 L-7 ${sgn * 6}`, stroke: 'var(--gold)', 'stroke-width': 3.4, 'stroke-linecap': 'round'}, b);
    sv('ellipse', {cx: -13, cy: sgn * 10.5, rx: 7.5, ry: 5.8, fill: 'none', stroke: 'var(--gold)', 'stroke-width': 4.4}, b);
    sv('ellipse', {cx: -13, cy: sgn * 10.5, rx: 7.5, ry: 5.8, fill: 'none', stroke: 'var(--gwen)', 'stroke-width': 2.2}, b);
    return b;
  };
  const a = mk(1), b = mk(-1);
  sv('circle', {r: 2.6, fill: 'url(#mo-gem)', stroke: 'var(--gold)', 'stroke-width': .9}, inner);
  return {g, open: k => { a.setAttribute('transform', `rotate(${-k})`); b.setAttribute('transform', `rotate(${k})`); }};
}
function knot(parent, x, y) {
  const g = sv('g', {transform: `translate(${x} ${y})`}, parent);
  sv('path', {d: 'M-3.5 -3.5 L3.5 3.5 M3.5 -3.5 L-3.5 3.5', stroke: 'var(--gold)', 'stroke-width': 1.6, 'stroke-linecap': 'round'}, g);
  sv('circle', {r: 1.2, fill: 'var(--gold-hi)'}, g);
  return g;
}
function fallBits(x, y) {
  const bits = [-1, 1].map(() => sv('path', {fill: 'none', stroke: 'var(--gold)', 'stroke-width': 1.4, 'stroke-linecap': 'round'}, layer));
  tween(D.seam, k => bits.forEach((b, i) => {
    const sd = i ? 1 : -1, dx = sd * (6 + 16 * k), dy = 60 * k * k - 10 * k, c = sd * 6 * (1 + k);
    b.setAttribute('d', `M${x + dx} ${y + dy} q${c} -3 ${c * .4} ${6 + 4 * k}`); b.setAttribute('opacity', 1 - k);
  }), E.lin).then(() => bits.forEach(b => b.remove()));
}
const collapse = row => row.animate([{height: row.offsetHeight + 'px', marginTop: getComputedStyle(row).marginTop, paddingTop: getComputedStyle(row).paddingTop, paddingBottom: getComputedStyle(row).paddingBottom},
  {height: '0px', marginTop: '0px', paddingTop: '0px', paddingBottom: '0px'}], {duration: D.slow, easing: EC.out, fill: 'forwards'}).finished;
// 带剪刀的完整版：先剪右边、这一行绕左边荡下来，再剪左边、掉下去
async function cutRow(row) {
  if (!row || !row.isConnected) return;
  const r = row.getBoundingClientRect(), ky = r.top + r.height / 2, xl = r.left - 5, xr = r.right + 5;
  const g = sv('g', {}, layer);
  const kL = knot(g, xl, ky), kR = knot(g, xr, ky);
  const sc = scissors(g); sc.g.setAttribute('transform', 'translate(-200 -200)');
  const at = (x, y, op, ang) => { sc.g.setAttribute('transform', `translate(${x} ${y}) rotate(${ang})`); sc.open(op); };
  row.style.transformOrigin = '6px 50%'; row.style.pointerEvents = 'none';
  await wait(D.fold);
  await tween(D.slow, k => at(lerp(xr + 60, xr - 13, k), lerp(ky - 34, ky, k), 22, 180), E.out);
  await tween(D.instant, k => at(xr - 13, ky, lerp(22, 0, k), 180), E.exit);
  kR.remove(); fallBits(xr, ky);
  let ang = 0, om = 0;
  const swing = run((t, dt) => { om += ((6 - ang) * .0004 - om * .011) * dt; ang += om * dt; row.style.transform = `rotate(${ang}deg)`; });
  await tween(D.fold, k => at(xr - 13, ky, lerp(0, 22, k), 180), E.out);
  await tween(D.enter, k => at(lerp(xr - 13, xl + 17, k), lerp(ky, ky - 5, k), 22, lerp(180, 200, k)), E.inOut);
  await tween(D.instant, k => at(xl + 17, ky - 5, lerp(22, 0, k), 200), E.exit);
  kL.remove(); fallBits(xl, ky); tasks.delete(swing);
  const a0 = ang;
  tween(D.base, k => at(lerp(xl + 17, xl - 60, k), lerp(ky - 5, ky - 40, k), lerp(0, 22, k), 200), E.exit).then(() => g.remove());
  await tween(D.ring, k => { row.style.transform = `translateY(${110 * k * k}px) translateX(${10 * k}px) rotate(${a0 + 26 * k}deg)`; row.style.opacity = 1 - k * k; }, E.lin);
  row.style.visibility = 'hidden';
  await collapse(row);
}
// 很多行一起删：剪掉第一行，其余的跟着一节节掉下去
async function cutRows(rows) {
  rows = rows.filter(r => r && r.isConnected);
  if (!rows.length) return;
  const [first, ...rest] = rows;
  const p = cutRow(first);
  await wait(D.enter);
  await Promise.all(rest.slice(0, 40).map(async (row, i) => {
    await wait(Math.min(i, 8) * D.stagger);        // SKILL §5.6：每项 --stagger，最多 8 项后封顶
    row.style.transformOrigin = '6px 50%';
    await tween(D.enter, k => { row.style.transform = `translateY(${90 * k * k}px) rotate(${18 * k}deg)`; row.style.opacity = 1 - k; }, E.lin);
    row.style.visibility = 'hidden'; await collapse(row);
  }));
  await p;
}

// ---------- 接到软件上 ----------
// 钩子一律挂上，每次触发时再问 MO.level()（设置页改档位后立即生效，不用重启）
{
  document.addEventListener('pointerdown', e => {
    if (e.button !== 0 || !full()) return;
    const b = e.target.closest('.btn');
    if (b && !b.disabled) press(b, e);
  }, true);
  document.addEventListener('pointerover', e => {
    const b = e.target.closest('.btn.fill');
    if (b && full() && !b.disabled && !(e.relatedTarget && b.contains(e.relatedTarget)) && getComputedStyle(b).opacity > .5) hoverIn(b);
  });
  document.addEventListener('pointerout', e => {
    const b = e.target.closest('.btn.fill');
    if (b && !(e.relatedTarget && b.contains(e.relatedTarget))) hoverOut(b);
  });
  // 换成裁缝版；不是 full 档时退回 index.html 里的原函数（简化 / 关闭）
  const orig = {stitch: window.stitch, toast: window.toast};
  window.stitch = c => full() ? stitchCard(c) : orig.stitch && orig.stitch(c);
  window.toast = (m, e, a) => full() ? clothToast(m, e, a) : orig.toast(m, e, a);
  window.swCtl = buttonSwitch;
  // 原来按钮上方飞过的小剪刀只留给“停止”；其他按钮已经有扎针了
  const origSnipAt = window.snipAt;
  window.snipAt = (ev, color) => { const b = ev && ev.currentTarget; if (b && /stopMusic/.test(b.getAttribute('onclick') || '')) origSnipAt(ev, color); };
  // 删歌单 / 删选中的歌：先确认，再剪线，再真的删
  window.delPl = async p => {
    if (!await ASK({title: t('delete'), text: t('confirm_delete', {x: p.name}), go: t('delete'), danger: true})) return;
    if (full()) await cutRow(document.querySelector(`#pl-list .row[data-pid="${CSS.escape(p.id)}"]`));
    await api('pl_delete', {id: p.id}); await loadLib(); renderDrawer(); loadMoments();
  };
  window.removeSel = async () => {
    if (!await ASK({title: t('delete'), text: t('confirm_remove_n', {n: sel.size}), go: t('delete'), danger: true})) return;
    if (full()) await cutRows([...sel].map(id => document.querySelector(`#lib-list .row[data-sid="${CSS.escape(id)}"]`)));
    await api('lib_remove_song', {ids: [...sel]}); sel.clear(); await loadLib(); renderDrawer(); loadMoments();
  };
  setupProgress();
}
window.__mo = {cutRow};
}
