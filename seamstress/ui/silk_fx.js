// round9 PR-6：配乐屏「丝绸」外观的动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。
//   0. 等回话（pr6d）：会换数据的按下（试听钮 / 换一首 / 播放键）在 pointerdown 那一帧起，把要换掉的字匀速压到还读得出的一档（换场景 / 换歌 .4，起线 .25，继续 .55）、旧旗先抽走一截、
//      旧丝带暗到淡影；按下留下的压痕 / 平针 / 平针圈松手后不撤、收紧着等。数据一到（轮询处理的那一个任务里）同一帧整份提交——不再欠着提交。
//   1. 换场景（§5.1）：数据到的那一帧整份提交（旗、波形、字一起换）→ 字从等回话那一档（系统换 = .55）提亮（--d-fast，PM 裁定 ②：落定 ≤ 200ms）；
//      针从波形左端起，--d-base（≤ 300ms）--ease-sew 领着新丝带长出来、经过的地方把旧丝带的淡影收掉（MO.G.ghost），再淡出（--d-exit-bar）；
//      大字下面一道平针 scaleX 缝过去（--d-fast）再淡出（--d-fold）；旧旗（挂 .sx-was）被缝新旗的同一根针往右抽完、新旗往右放出来、同一帧抬起 8px（--d-pop --ease-pop）——
//      任何一帧最多一面旗 > .5；两侧幕布最里那条褶线 translateX 收一下再放（8px，--d-cloth --ease-in-out，只动 transform）。
//   2. 同场景换歌：数据到的那一帧换字 → 上移 6px 提亮（--d-fast）；波形同 1 由针缝出来；已播放的那段和标题同一次提交直接写成新歌的位置（pr6c）。
//   3. 节拍（A11）：播放头线结的光跟 --beat（透明度 .85 → 1 + 放大 ≤ 4%，CSS 读，index.html 那一个 rAF 写在 .st-ph 上）+ 线结前那段丝带亮一下
//      （music.js BEAT_A ≤ .15；pr6d：线结后 24px 起、前 300px，前 35% 满亮）；丝带振幅跟 --energy。
//   4. 按下（A13 / B2，功能表 C3 试听）：舞台按钮 = 当帧沉 1px、缩到 .92 / .95 + 平针圈；卡片（名字或试听钮）= 当帧下沉 3px、.98 + 压痕 + 旗顶平针（.sx-pin）；
//      落点针眼凹点 .4 → 1.3 淡出（--d-fast）；松手 --d-fast 回位（会换数据的按下：标记留给 0. 等回话，数据到了交给新状态）。
//   5. 回到配乐页（C10，§5.8 的旗子那一段）：硬切 + 一根针沿组缎带走过下半屏（--d-slow --ease-sew），缎带跟着缝出来，针走过的卡片被挂上（下落 12px + 淡入）。
//   6. 开始放歌 / 继续（§3 A2 打结、A2b 起线）：pr6d 起线 = 针把平线缝成丝带（--d-base），新出现的字 / 时间标签 / 旗里的字 / 播放键字形从 .25 起 --ease-sew 提亮，
//      新旗跟着针缝上，线结弹到位（--sx-k）；打结 = 线结 .75 → 1 + 眉标从等回话那一档提亮。任何一块一帧的可见度变化 ≤ .35。
// 档位只问 MO.level()：full = 全部；lite = 只有透明度（等回话压暗 → 换字 → 提亮 ≤ --d-lite，旧旗前一半退完、新旗 .25 → 1，按下透明度轻闪），没有针、淡影、平针、幕布、位移，波形在提交那一帧直接换，
// 卡片进场跟着页面先退完再进（和经典同一规则以外只多了「不叠影」）；off = 全部瞬时（不压暗、不排时间轴，提交照旧立刻写）。
// 全部挂在共享时钟上（MO.TL：冻结时钟 __moManual / __moAdv 能逐帧推；首帧在事件里同步写出）；只写 transform / opacity（丝带门控 MO.G 由已有的那一个 rAF 读）。
// 走完全部清回静态（行内样式清空、节点删掉、门控复位）：最后一帧和静态逐像素一致。
// 总开关 ON：改成 false（或整个文件拿掉）= 退回静态换字（立刻提交、不压暗；music.js 的门控恒为 1）。
'use strict';
{
const ON = true;
const W = window;
if (ON && W.STAGE && W.MO && MO.TL) {
  const ST = STAGE._ST, NS = 'http://www.w3.org/2000/svg';
  const lvl = () => MO.level();
  const silk = () => !!(W.LOOK && LOOK.cur() === 'silk' && STAGE.on() && ST.el);
  const D = () => MO.D, E = MO.E;
  // 时间轴逐帧写透明度：写的时候压掉 lite 档全局的透明度过渡（index.html :where(html[data-motion=lite]) *，否则每帧的值又被 CSS 过渡拖一遍），清回静态时一起拿掉
  const op = (n, v) => {
    if (!n) return;
    // 收尾：先拿掉透明度、在「没有过渡」下结算一次样式，再还回过渡——否则同一任务里的最后一帧（写 1）和收尾会合并成一次样式变化，
    // lite 的全局过渡会从上一帧画出来的值（比如 .86）再淡一遍
    if (v === '') { if (n.style.opacity === '') { n.style.removeProperty('transition'); return; } n.style.opacity = ''; void getComputedStyle(n).opacity; n.style.removeProperty('transition'); return; }
    n.style.setProperty('transition', 'none', 'important'); n.style.opacity = (+v).toFixed(3);
  };
  const tf = (n, v) => { if (n) n.style.transform = v; };
  const shown = () => !document.hidden && (!W.NAV || NAV.page === 'music');
  const KINDS = ['pend', 'scene', 'song', 'play', 'entry', 'press', 'eye', 'release'];
  const finishAll = () => { for (const k of KINDS) MO.TL.finish(k); };
  const FX = W.SILKFX = {on: true, n: {scene: 0, song: 0, play: 0, press: 0, entry: 0, pend: 0}};   // 测试读：各类动效播了几次；on = false 时一律静态换字（测试 / 总开关对照）

  // 幕布最里那条褶线（.sk-l1，左右各一条；右边那条在镜像组里，同一个 translate 就是对称地往里收）。SVG 横向随舞台宽拉伸：8 CSS px 换成视框单位
  let stW = 0;
  const foldAmp = px => px * 1440 / Math.max(1, stW || (ST.el ? ST.el.st.clientWidth : 1440));
  addEventListener('resize', () => { if (ST.el) stW = ST.el.st.clientWidth; });

  // 针：经典缝线上那根针的同一个形状（.nb 针身 / .ne 针眼 / .nt 针尖），放大到约 30px；只写 transform / opacity
  function needle(host) {
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('class', 'sx-nd'); s.setAttribute('viewBox', '0 -2 11.2 4'); s.setAttribute('aria-hidden', 'true'); s.style.opacity = '0';
    s.innerHTML = '<path class="nb" d="M1.7 -1.9 7.2 -1.25 11 0 7.2 1.25 1.7 1.9Q0 1.9 0 0Q0 -1.9 1.7 -1.9Z"/><ellipse class="ne" cx="3.3" cy="0" rx="1.8" ry="1.25"/><circle class="nt" cx="10.1" cy="0" r=".95"/>';
    host.append(s);
    return s;
  }

  // 针走一趟（换场景 / 换歌共用，pr6b）：提交那一帧从波形左端起针，--d-base（≤ 300ms，评审硬问题 4）--ease-sew 领着新丝带长出来，针没走到的地方是旧丝带的淡影（MO.G.ghost）；
  // 走完 --d-exit-bar 淡出。手缝：上下穿布 ±3.5px、±12°，5 个半针
  function stitchSegs(segs, nodes, t0, ease) {
    const e = ST.el, d = D(), G = MO.G, nd = needle(e.wave); nodes.push(nd);
    segs.push(
      {t: t0, d: d.base, e: ease || E.sew, fn: (k, r) => {
        const ww = ST.waveW || 1, x = k * (ww + 40);
        G.front = k >= 1 ? 1 : x / ww;
        if (k >= 1) { G.base = 1; G.ghost = null; }
        const bob = -3.5 * Math.abs(Math.sin(r * Math.PI * 5.5)), ang = -12 * Math.cos(r * Math.PI * 5.5);
        op(nd, 1); tf(nd, `translate(${Math.min(ww, x).toFixed(1)}px,${bob.toFixed(2)}px) rotate(${ang.toFixed(1)}deg)`);
        STAGE.repaint();
      }},
      {t: t0 + d.base, d: d.exitBar, e: E.exit, fn: k => op(nd, 1 - k)});
  }
  // 提交前：把这一帧的旧丝带拍下来当淡影，门控切到「针从左端起」（提交里那一次补画就已经是淡影 + 还没长出来的新丝带）
  const ghostOn = () => { const G = MO.G; G.ghost = W.MUSIC && MUSIC.ribbonSnap ? MUSIC.ribbonSnap() : null; G.base = 0; G.front = 0; G.dim = 1; };
  const gClear = () => { const G = MO.G; G.base = 1; G.front = 1; G.dim = 1; G.ghost = null; STAGE.repaint(); };
  const GA = () => (W.MUSIC && MUSIC.ghostA) || .6;
  // 大字下面缝一道（pr6b，评审「变暗 → 换字 → 变亮是普通网页」）：提交那一帧，一道 --mist 平针（虚线 6 / 4）从字的左端 scaleX 0 → 1（--d-fast --ease-out，和提亮同长），
  // 然后 --d-fold 淡出。量一次字的文字框（提交后、不在提交里），只写 transform / opacity
  function titleThread(nodes) {
    const e = ST.el; if (!e.name.textContent) return null;
    const rg = document.createRange(); rg.selectNodeContents(e.name);
    const r = rg.getBoundingClientRect(), sr = e.st.getBoundingClientRect(); if (!(r.width > 0)) return null;
    const th = document.createElement('i'); th.className = 'sx-th'; th.setAttribute('aria-hidden', 'true');
    // 字形底下 4px（行盒比字高：按字号算，不贴到歌名行上）
    th.style.left = (r.left - sr.left).toFixed(1) + 'px'; th.style.width = r.width.toFixed(1) + 'px';
    th.style.top = ((r.top + r.bottom) / 2 + .46 * (parseFloat(getComputedStyle(e.name).fontSize) || 0) + 4 - sr.top).toFixed(1) + 'px';
    th.style.opacity = '0'; th.style.transform = 'scaleX(0)';
    e.st.append(th); nodes.push(th);
    return th;
  }

  // ---------- 旗的交接（pr6c，评审 landing-pr6b-motion 必修 4：scene / press / play 的高亮都是一帧硬跳过去） ----------
  // 旧旗拆线：压暗那 --d-instant 里，旗面（两层伪元素）从左往右被线抽走——scale X 1 → 0、原点在右沿（--sx-fs / --sx-fo），提交那一帧正好收完、随 data-state 一起没了；
  // 新旗缝上：提交那一帧起，一根针（换场景那根，同一形状）沿旗顶的亮杆从左往右走 --d-fast，旗面跟着针 scale X 0 → 1 放出来（原点在左沿），针走到右沿前淡掉；
  // 透明度照旧 .6 → 1。一帧里最多一面旗在画（旧旗收完才提交、新旗从提交那一帧才放），和波形的针同一个方向。lite 没有 scale / 针：旧旗透明度 1 → .6，新旗 .6 → 1。
  const flagOut = (c, k) => { if (!c) return; c.style.setProperty('--sx-fo', '100% 50%'); c.style.setProperty('--sx-fs', `${Math.max(0, 1 - k).toFixed(4)} 1`); };
  const flagClear = c => { if (c) { c.style.removeProperty('--sx-fs'); c.style.removeProperty('--sx-fo'); } };
  // 新旗：建针（挂在卡上，沿旗顶走）并把旗面收到 0（提交那一帧画出来的就是起点）；返回每帧调的 fn(k)
  function flagIn(c, nodes) {
    if (!c) return () => {};
    const nd = needle(c); nd.classList.add('sx-ndf'); nodes.push(nd);
    const w = c.offsetWidth;
    c.style.setProperty('--sx-fo', '0 50%'); c.style.setProperty('--sx-fs', '0 1');
    return k => {
      if (k >= 1) { flagClear(c); op(nd, 0); return; }
      c.style.setProperty('--sx-fs', `${k.toFixed(4)} 1`);
      op(nd, k < .8 ? 1 : (1 - k) / .2); tf(nd, `translateX(${(k * w).toFixed(1)}px)`);
    };
  }

  // ---------- 0. 等回话（pr6d，评审 landing-pr6c-motion 必修 1 / 2 / 3） ----------
  // pr6c 的毛病：数据 150ms 就回来了，提交却欠着、等压暗（--d-instant）走完到 233ms 才换——旧标题在数据到了以后又多淡了约 83ms（5/5）；
  // 松手（100ms）后压痕就撤了、手上是空的（4/5）；起线在提交那一帧整块弹出（4 票「不行」）。
  // 现在：会换数据的按下（卡片的试听钮 = 换场景 / 起线，「换一首」= 换歌，播放键 = 起线 / 打结）在 pointerdown 那一帧就开始「等回话」——
  //   要换掉的字 --d-instant 压到还读得出的那一档（PEND_A，不到 .3），旧旗先被线抽走一截（scale 1 → .7，lite 透明度 1 → .8），旧丝带暗到淡影；
  //   按下留下的压痕 / 旗顶平针 / 平针圈松手后不撤，收紧着留到数据回来（unpress）；
  //   数据一到（轮询带回、处理的那一个任务里）同一帧整份提交（不再欠着：STAGE.fx.hold 永远返回 false），字从等回话时的那一档接着提亮，
  //   压痕 / 平针交给新旗（换场景：旗顶那道平针被缝新旗的针吃进去），旧旗从抽到的那一截接着抽完。
  //   --d-hold 内没回话（后端没换 / 出错）：--d-exit-bar 退回原样，压痕 / 平针淡掉。系统自己换（没有按下）：数据到的那一帧直接提交，新字从 SYS_A 起提亮。
  // 屏上永远只有一套数据：等回话期间什么都还没提交（旧的一套照旧在、只是压暗），提交是同一帧整份换。
  const PEND_A = {scene: .4, song: .4, play: .25, resume: .55}, SYS_A = .55, IN_A = .25;
  let PEND = null, PRE = null;
  const hi = (c, v) => { if (c) c.style.setProperty('--sx-hi', v.toFixed(3)); };
  const pendTx = kind => { const e = ST.el; return kind === 'scene' ? [e.name, e.song, e.eb] : kind === 'song' ? [e.song] : kind === 'play' ? [e.msg, e.eb] : [e.eb]; };
  const markNodes = M => [M.pin, M.pat, M.ring].filter(Boolean);
  function clearPend(P) {
    P.tx.forEach(n => op(n, '')); if (P.pp) P.pp.style.removeProperty('--sx-pi');
    if (P.oldC) { flagClear(P.oldC); P.oldC.style.removeProperty('--sx-hi'); }
    if (P.wv) { MO.G.dim = 1; STAGE.repaint(); }
    markNodes(P.marks).forEach(n => n.remove());
  }
  function pend(kind, marks) {
    const L = lvl(); if (L === 'off' || !shown()) return null;
    dropPend(); MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('play');
    const e = ST.el, full = L === 'full', d = D(), G = MO.G, m = ST.last;
    const oldC = kind === 'scene' && m && m.playing ? (e.cards[m.playing] || {}).c || null : null;
    const tx = pendTx(kind).filter(Boolean), lo = PEND_A[kind], wv = full && (kind === 'scene' || kind === 'song');
    const pp = kind === 'play' || kind === 'resume' ? e.pp : null;     // 起线 / 打结：播放键里的字形（▶）也跟着压，提交时换成 ❚❚ 从同一档接着亮
    const P = PEND = {kind, a: 1, s: 1, h: 1, oldC, tx, pp, marks: marks || {}, taken: false, wv};
    let k1 = 0;
    const put = k => {                                                   // k：0 = 原样，1 = 等回话的最深处
      P.a = 1 - (1 - lo) * k; tx.forEach(n => op(n, P.a)); if (pp) pp.style.setProperty('--sx-pi', P.a.toFixed(3));
      if (oldC) { if (full) { P.s = 1 - .3 * k; flagOut(oldC, .3 * k); } else { P.h = 1 - .2 * k; hi(oldC, P.h); } }
      if (wv) { G.dim = 1 - (1 - GA()) * k; STAGE.repaint(); }
    };
    FX.n.pend++;
    MO.TL('pend', [
      {t: 0, d: d.instant, e: E.lin, fn: k => { if (!P.taken) { k1 = k; put(k); } }},   // 匀速：按下的反馈已经由压痕 / 平针圈当帧给了，这里不要第一帧就走掉一半（整块一跳）
      {t: d.hold, d: d.exitBar, e: E.out, fn: k => {                    // --d-hold 没回话：退回原样
        if (P.taken) return;
        put(k1 * (1 - k));
        const M = P.marks; op(M.pin, 1 - k); op(M.pat, .7 * (1 - k)); op(M.ring, .9 * (1 - k));
      }},
    ], {onEnd: () => { if (PEND === P) PEND = null; if (!P.taken) clearPend(P); }});
    return P;
  }
  function dropPend() { if (PEND) MO.TL.finish('pend'); }
  // 数据到了（提交的那个任务里）：把等回话收下来。返回它（字压到的那一档 a、旧旗抽到的 s / h、按下留下的标记）；没有 = null
  function takePend() { const P = PEND; if (!P) return null; P.taken = true; PEND = null; MO.TL.finish('pend'); return P; }
  // 交接：等回话里压暗了、但这次动效不接着写的字回到静态；旧旗不是这次要抽的那面就放回去；标记 --d-fast 交给新状态
  //   （压痕淡掉、平针圈往按钮里收着淡掉；旗顶平针：sewPin = 由缝新旗的针吃进去，否则淡掉）
  function handoff(P, segs, nodes, tx, keepFlag, sewPin) {
    if (!P) return;
    P.tx.forEach(n => { if (!tx.includes(n)) op(n, ''); });
    if (P.pp && !tx.includes(P.pp)) P.pp.style.removeProperty('--sx-pi');
    if (P.oldC && !keepFlag) { flagClear(P.oldC); P.oldC.style.removeProperty('--sx-hi'); }
    const M = P.marks; nodes.push(...markNodes(M));
    if (M.ring) M.ring.style.transformOrigin = '50% 50%';
    segs.push({t: 0, d: D().fast, e: E.out, fn: k => {
      if (M.pat) op(M.pat, .7 * (1 - k));
      if (M.ring) { op(M.ring, .9 * (1 - k)); tf(M.ring, `scale(${(.94 - .1 * k).toFixed(4)})`); }
      if (M.pin && !sewPin) op(M.pin, 1 - k);
    }});
  }

  // 卡片里的字（不含动效自己挂的 .sx-* 节点）：新旗缝上时跟着从 IN_A 提亮（评审 pr6c 次要：「还剩 3:20」先于高亮条出现、飘在条外面）
  const cardText = c => (c ? [...c.children].filter(n => !String(n.getAttribute('class') || '').split(' ').some(x => x.startsWith('sx-'))) : []);

  // ---------- 1. 换场景 ----------
  // pr6b：屏上任何一帧只有一面「正在放」的旗；旧丝带不塌成平线（淡影 .6，针从左端缝出新丝带、经过的地方把淡影收掉，--d-base ≤ 300ms）；大字下面缝一道平针。
  // pr6d：数据到的那一帧就提交（不再压暗 80ms 再换）。旧卡在交接里挂 .sx-was（照旧画旗面）：旧旗从等回话时抽到的那一截（系统换 = 整面）
  //   跟着缝新旗的同一根针、同一个 --d-fast 往右抽完，新旗往右放出来——旧 s0 ×（1 − k）、新 k，两面不会同时 > .5，一帧旗面最多变 ≈ .3；
  //   lite：旧旗透明度在前一半 --d-lite 里退完、新旗 .3 → 1（同样不会两面同时 > .5）。字从等回话那一档（系统换 = SYS_A）提亮
  function sceneFx(p, m) {
    const e = ST.el, full = lvl() === 'full', d = D();
    MO.TL.finish('song'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.scene++;
    stW = e.st.clientWidth;
    const tx = [e.name, e.song, e.eb].filter(Boolean), nodes = [], segs = [];
    const P = takePend();
    const oldC = (e.cards[p.playing] || {}).c || null;
    let newC = (e.cards[m.playing] || {}).c || null; if (newC === oldC) newC = null;
    const same = !!(P && oldC && P.oldC === oldC);
    const a0 = P ? P.a : SYS_A, s0 = same ? P.s : 1, h0 = same ? P.h : 1;
    const pin = P && P.marks.pin, sewPin = !!(full && pin && newC && newC.contains(pin));
    handoff(P, segs, nodes, tx, same, sewPin);
    tx.forEach(n => op(n, a0));
    if (oldC) { oldC.classList.add('sx-was'); if (full) { oldC.style.removeProperty('--sx-hi'); flagOut(oldC, 1 - s0); } else hi(oldC, h0); }
    let sewIn = () => {}, th = null;
    if (full) {
      if (newC) MO.TL.finish('release');                                // 按下的那张回位直接到终态，抬起 / 缝旗只有这一个写者
      hi(newC, .6); sewIn = flagIn(newC, nodes);
      if (sewPin) pin.style.transformOrigin = '100% 50%';
      th = titleThread(nodes);
    } else hi(newC, IN_A);
    segs.push({t: 0, d: full ? d.fast : d.lite, e: full ? E.out : E.lin, fn: k => {
      tx.forEach(n => op(n, a0 + (1 - a0) * k));
      if (full) { hi(newC, .6 + .4 * k); flagOut(oldC, 1 - s0 * (1 - k)); }
      else { hi(newC, IN_A + (1 - IN_A) * k); hi(oldC, h0 * Math.max(0, 1 - 2 * k)); }
    }});
    let folds = [];
    if (full) {
      folds = [...e.st.querySelectorAll('.sk-cur .sk-l1')];
      segs.push(
        {t: 0, d: d.cloth, e: E.inOut, fn: k => { const v = (Math.sin(Math.PI * k) * foldAmp(8)).toFixed(2); folds.forEach(f => f.setAttribute('transform', `translate(${v} 0)`)); }},
        {t: 0, d: d.pop, e: E.pop, fn: k => tf(newC, k >= 1 ? '' : `translateY(${(8 * (1 - k)).toFixed(2)}px)`)},
        {t: 0, d: d.fast, e: E.out, fn: k => { sewIn(k); if (sewPin) { op(pin, k >= 1 ? 0 : 1); tf(pin, `scaleX(${Math.max(0, 1 - k).toFixed(4)})`); } }},   // 旗顶那道平针被缝新旗的针吃进去
        {t: 0, d: d.fast, e: E.out, fn: k => { if (th) { op(th, .9); tf(th, k >= 1 ? 'scaleX(1)' : `scaleX(${k.toFixed(4)})`); } }},
        {t: d.fast, d: d.fold, e: E.out, fn: k => op(th, .9 * (1 - k))});
      stitchSegs(segs, nodes, 0);
    }
    MO.TL('scene', segs, {nodes, onEnd: () => {
      tx.forEach(n => op(n, ''));
      folds.forEach(f => f.removeAttribute('transform'));
      for (const c of [oldC, newC]) if (c) { c.style.removeProperty('--sx-hi'); flagClear(c); }
      if (oldC) oldC.classList.remove('sx-was');
      tf(newC, '');
      if (full) gClear();
    }});
  }

  // ---------- 2. 同场景换歌 ----------
  // pr6b：歌名行换字 → 上移 6px 提亮（--d-fast）；波形由针缝出来（淡影 + --d-base）。pr6c：已播放的那段和标题同一次提交直接写成新歌的位置（不倒走）。
  // pr6d：数据到的那一帧就提交（按「换一首」时歌名行在 pointerdown 起已经压到 PEND_A，从那一档接着提亮；系统换歌从 SYS_A）
  function songFx() {
    const e = ST.el, full = lvl() === 'full', d = D(), t = e.song;
    MO.TL.finish('scene'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.song++;
    const P = takePend(), a0 = P ? P.a : SYS_A, nodes = [], segs = [];
    handoff(P, segs, nodes, [t], false, false);
    op(t, a0);
    if (full) {
      segs.push({t: 0, d: d.fast, e: E.out, fn: k => { op(t, a0 + (1 - a0) * k); tf(t, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`); }});
      stitchSegs(segs, nodes, 0);
    } else segs.push({t: 0, d: d.lite, fn: k => op(t, a0 + (1 - a0) * k)});
    MO.TL('song', segs, {nodes, onEnd: () => { op(t, ''); tf(t, ''); if (full) gClear(); }});
  }

  // 提交前（stage.js commit 调）：pr6d 起从不欠着提交（返回 false）——只在这里认出「换场景 / 换歌」，并在提交改写画布之前把这一帧的旧丝带拍成淡影
  STAGE.fx.hold = (m, p) => {
    PRE = null;
    if (!FX.on || !silk() || lvl() === 'off' || !shown()) return false;
    if (p.playing && m.playing && p.playing !== m.playing) PRE = 'scene';
    else if (p.playing && m.playing === p.playing && p.track && m.track && p.track !== m.track) PRE = 'song';
    if (PRE && lvl() === 'full') ghostOn();
    return false;
  };

  // ---------- 6. 开始放歌（没在放 → 放）/ 继续（暂停 → 放）：起线 / 打结（MOTION-DESIGN §3 A2、A2b，§5.3） ----------
  // 起线（A2b）：没在放时波形是一根平的线；放起来 = 一根针从左端起，把平线缝成丝带（和换场景同一根针、同一个 --d-base ≤ 300ms，针后的丝带鼓起来、前面还是平线）。
  // pr6d（评审 landing-pr6c-motion 必修 2：167ms 副标题、波形、状态、卡片高亮同一帧整块弹出，4 票「不行」）：改成连续的交接——
  //   按下播放键（或没在放时点卡片试听）那一帧起等回话：那句「到了这个场景会自动开始…」和眉标压到 .3（--d-instant）；
  //   数据到的那一帧：眉标、新出现的歌名行、时间标签、「下一首」从 .3 起（不从 0 跳到满），--d-fast 提亮，歌名行上移 6px；
  //   丝带不再整条一起鼓起来，由针从左往右缝出来；线结 .6 → 1 弹到位；新旗跟着针缝上（同换场景）；按下留下的平针圈往按钮里收着淡掉。
  // 打结（A2，继续）：线结 .75 → 1 弹回 + 眉标从等回话那一档（.55）提亮。
  // lite：只有透明度（--d-lite 匀速），没有针 / scale / 位移 / 门控；off：瞬时（不排时间轴）。
  function playFx(start, m, p) {
    const e = ST.el, full = lvl() === 'full', d = D(), G = MO.G;
    MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('entry');
    FX.n.play++;
    const P = takePend();
    const newC = start ? (e.cards[m.playing] || {}).c || null : null;
    // 新出现的字：眉标、歌名行、时间标签、「下一首」、「正在放」那张卡里的字（卡片换成两行：名字 / 歌名 · 还剩），都从 IN_A 起
    const tx = (start ? [e.eb, e.song, e.t0, e.tp, e.t1, e.nx, e.ql, e.gl, ...cardText(newC)].concat(p.scene !== m.scene ? [e.name] : []) : [e.eb]).filter(Boolean);
    const a0 = start ? IN_A : P ? P.a : IN_A;
    const k0 = start ? .6 : .75, nodes = [], segs = [];
    handoff(P, segs, nodes, tx, false, false);
    const pi0 = P && P.pp ? P.a : IN_A;
    tx.forEach(n => op(n, a0)); e.pp.style.setProperty('--sx-pi', pi0.toFixed(3));
    const sewIn = full && newC ? flagIn(newC, nodes) : () => {};
    const h0 = full ? .6 : IN_A;
    segs.push({t: 0, d: full ? d.fast : d.lite, e: full ? E.sew : E.lin, fn: k => { tx.forEach(n => op(n, a0 + (1 - a0) * k)); if (newC) hi(newC, h0 + (1 - h0) * k); e.pp.style.setProperty('--sx-pi', (pi0 + (1 - pi0) * k).toFixed(3)); }});   // --ease-sew：慢起（--ease-out 的第一帧就走了约 45%，读成一帧弹出来）
    if (full) {
      segs.push({t: 0, d: d.fast, e: E.pop, fn: k => e.ph.style.setProperty('--sx-k', (k0 + (1 - k0) * k).toFixed(3))},
        {t: 0, d: d.fast, e: E.out, fn: k => sewIn(k)});
      if (start) {
        G.ghost = null; G.dim = 1; G.base = 0; G.front = 0; STAGE.repaint();
        segs.push({t: 0, d: d.fast, e: E.out, fn: k => tf(e.song, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`)});
        stitchSegs(segs, nodes, 0, E.lin);                               // 起线的针匀速走：整条丝带都是新长的（没有淡影可收），--ease-sew 中段一帧缝出 1/4 条
      }
    }
    MO.TL('play', segs, {nodes, onEnd: () => {
      tx.forEach(n => op(n, '')); tf(e.song, '');
      e.ph.style.removeProperty('--sx-k'); e.pp.style.removeProperty('--sx-pi');
      if (newC) { newC.style.removeProperty('--sx-hi'); flagClear(newC); }
      if (full && start) gClear();
    }});
  }
  // 提交之后（stage.js commit 末尾调）：换场景 / 换歌（提交前在 STAGE.fx.hold 认出来的）、开始放 / 继续
  STAGE.fx.commit = (m, p) => {
    const pre = PRE; PRE = null;
    if (!p || !m) return;
    const on = FX.on && silk() && lvl() !== 'off' && shown();
    if (on && pre === 'scene') return sceneFx(p, m);
    if (on && pre === 'song') return songFx();
    const go = !!m.playing && !m.paused;
    if (on && go && !p.playing) return playFx(true, m, p);
    if (on && go && p.playing === m.playing && p.paused) return playFx(false, m, p);
    if (MO.TL.live('play') && !go) MO.TL.finish('play');          // 起线 / 打结中途又暂停、停了：直接终态（暂停本身这一版瞬时）
  };

  // 中途再操作（LANDING-PLAN §5.1）：pr6d 起不再欠着提交，这里只剩防御（别的外观 / 旧路径若还欠着，先做完）
  const flush = () => { if (STAGE.holding()) { MO.TL.finish('scene'); MO.TL.finish('song'); STAGE.release(); } };
  addEventListener('keydown', ev => { if (ST.el && ST.el.root.contains(ev.target)) flush(); }, true);

  // ---------- 4. 按下：扎一针 ----------
  // pr6c：按下那一帧就沉到底——卡片下沉 3px、缩到 .98，布面一块 --stage-hi 压痕（.sx-pat），旗顶一道 3px 亮青平针（.sx-pin）从落点往两边 .5 → 1；
  //   舞台按钮沉 1px、缩到 .92（播放键）/ .95（换一首等），外面一圈 --stage-hi 平针（.sx-ring）；落点针眼凹点 .4 → 1.3 淡出（--d-fast）。
  // pr6d（评审必修 3：松手后底色就撤了，100–233ms 手上是空的）：会换数据的按下（pendKind）同时开始等回话（见 0.）。松手时 transform --d-fast 回位，
  //   压痕 / 平针 / 平针圈不撤：收紧（压痕 .9 → .7、往里收 3%，平针圈收到 .94）留着，数据回来时交给新状态（handoff）；不会换数据的按下松手照旧 --d-fast 淡掉。
  const PRESS = '.st-pp,.st-sw,.st-pb,.st-eb,.st-retry,.lg-act,.lg-name';
  let down = null;
  function pendKind(b) {
    const m = ST.last; if (!m) return '';
    if (b.classList.contains('lg-act')) { const c = b.closest('.lg-card'); return !c || ['playing', 'empty'].includes(c.dataset.state) ? '' : m.playing ? 'scene' : 'play'; }
    if (b.classList.contains('st-sw')) { const q = m.playing && W.MUSIC && MUSIC.queue ? MUSIC.queue() : null; return q && q.list && q.list.length > 1 ? 'song' : ''; }
    if (b.classList.contains('st-pp')) return m.state === 'idle' && m.scene ? 'play' : m.state === 'pause' ? 'resume' : '';
    return '';
  }
  const mk = (cls, host) => { const n = document.createElement('i'); n.className = cls; n.setAttribute('aria-hidden', 'true'); n.style.opacity = '0'; host.append(n); return n; };
  function press(b, ev) {
    const L = lvl(), d = D(); if (L === 'off') return;
    FX.n.press++;
    const card = b.closest('.lg-card'), tg = card || b, kind = pendKind(b);
    if (down && down.tg !== tg) unpress();
    if (L === 'lite') { MO.TL('press', [{t: 0, d: d.instant, fn: k => op(tg, 1 - .25 * Math.sin(Math.PI * k))}], {onEnd: () => op(tg, '')}); down = null; if (kind) pend(kind); return; }
    const r = tg.getBoundingClientRect(), cx = ev.clientX, cy = ev.clientY;
    if (!card) tg.style.transformOrigin = `${(cx - r.left).toFixed(1)}px ${(cy - r.top).toFixed(1)}px`;
    let pin = null, pat = null, ring = null;
    if (card) {
      pin = mk('sx-pin', card); pin.style.transformOrigin = `${Math.max(0, Math.min(r.width, cx - r.left)).toFixed(1)}px 50%`;
      pat = mk('sx-pat', card);
    } else {
      ring = mk('sx-ring', document.body);
      Object.assign(ring.style, {left: (r.left - 5).toFixed(1) + 'px', top: (r.top - 5).toFixed(1) + 'px', width: (r.width + 10).toFixed(1) + 'px', height: (r.height + 10).toFixed(1) + 'px'});
    }
    const s0 = card ? .98 : b.classList.contains('st-pp') ? .92 : .95, dy = card ? 3 : 1;
    const put = k => tf(tg, k <= 0 ? '' : `translateY(${(dy * k).toFixed(2)}px) scale(${(1 - (1 - s0) * k).toFixed(4)})`);
    const P = kind ? pend(kind, {pin, pat, ring}) : null;
    down = {tg, put, v: 1, pin, pat, ring, card, P};
    put(1); op(pat, .9); op(ring, .9);                                                               // 当帧沉到底、压痕 / 平针圈就在
    MO.TL('press', [{t: 0, d: d.instant, e: E.out, fn: k => { if (pin && !(P && P.taken)) { op(pin, 1); tf(pin, `scaleX(${(.5 + .5 * k).toFixed(4)})`); } }}]);
    const eye = document.createElement('i'); eye.className = 'sx-eye'; eye.style.left = cx + 'px'; eye.style.top = cy + 'px'; document.body.append(eye);
    MO.TL('eye', [{t: 0, d: d.fast, e: E.out, fn: k => { tf(eye, `scale(${(.4 + .9 * k).toFixed(3)})`); op(eye, .9 * (1 - k)); }}], {nodes: [eye]});
  }
  function unpress() {
    const x = down; down = null; if (!x) return;
    MO.TL.finish('press');
    const P = x.P, wait = !!(P && PEND === P && !P.taken);                   // 还在等回话：标记留着（归等回话管）
    const marks = [x.pin, x.pat, x.ring].filter(Boolean);
    if (lvl() !== 'full') { x.put(0); x.tg.style.transformOrigin = ''; if (!wait) marks.forEach(n => n.remove()); return; }
    const v0 = x.v || 1, own = !P;                                          // 不等回话的按下：标记归这一段，松手淡掉
    MO.TL('release', [{t: 0, d: D().fast, e: E.out, fn: k => {
      x.put(v0 * (1 - k));
      if (own) { op(x.pin, 1 - k); op(x.pat, .9 * (1 - k)); op(x.ring, .9 * (1 - k)); }
      else if (PEND === P && !P.taken) { op(x.pat, .9 - .2 * k); tf(x.pat, `scale(${(1 - .03 * k).toFixed(4)})`); tf(x.ring, `scale(${(1 - .06 * k).toFixed(4)})`); }   // 收紧着等
    }}], {lead: 0, nodes: own ? marks : [], onEnd: () => { x.put(0); x.tg.style.transformOrigin = ''; }});
  }
  addEventListener('pointerdown', ev => {
    if (!ST.el || !ST.el.root.contains(ev.target)) return;
    flush();
    if (ev.button !== 0 || !FX.on || !silk()) return;
    const b = ev.target.closest(PRESS); if (!b || b.disabled || !ST.el.root.contains(b)) return;
    MO.TL.finish('release');
    press(b, ev);
  }, true);
  for (const t of ['pointerup', 'pointercancel']) addEventListener(t, () => { if (down) unpress(); }, true);

  // ---------- 5. 回到配乐页：针沿组缎带走一趟，卡片一张张被挂上（C10） ----------
  // pr6b（评审「整页变亮 + 三栏依次淡入是模板写法」）：下半屏不按序号错开淡入，改成一根针（换场景那根，同一形状）从下半屏左端沿组缎带的高度走到右端；
  //   每组的缎带（.lg-grp::before）跟着针 scaleX 0 → 1 缝出来；针走过一张卡的左沿，那张卡就被挂上：下落 12px → 0、透明度 0 → 1（走过 HANG px 的距离内，--ease-out）。
  //   第 0 帧就是起始态（卡片 0 / −12px、缎带 scaleX 0）。只写 transform / opacity（缎带是伪元素的 scale，经 --sx-rb）
  // pr6c（评审 landing-pr6b-motion 必修 2：100ms 新旧两页半透明叠影；针跑完停在卡片区右边缘外面到 633ms；总长约 833ms）：
  //   ① 切页不再交叉淡化（NAV.enterMode，见下）：full = 硬切——按下那一帧旧页就没了、配乐页整页在（舞台照常），下半屏从起始态开始、针当帧起走；
  //      lite = 先退后进（旧页 --d-exit-page 退完，新页才开始 --d-lite 淡入）：任何一帧只有一页看得见；
  //   ② 针只走到最后一张卡挂好 / 最后一段缎带缝完的那个 x（不到卡片区右缘外面），走 --d-slow（--ease-sew），最后 20% 的路上淡掉——走到头的那一帧正好没了，不停留；
  //   ③ 不再等 --d-enter-page-delay（硬切以后没有要等的旧页）：输入 → 走完 = --d-slow（320ms）
  const HANG = 120;
  function cardsIn(base) {
    if (!FX.on || !silk() || lvl() !== 'full') return;              // lite 跟着页面淡入、off 瞬时（和经典 sceneCardsIn 同一规则）
    const d = D(), e = ST.el, cards = [...e.lg.querySelectorAll('.lg-card')]; if (!cards.length) return;
    MO.TL.finish('scene');
    FX.n.entry++;
    const lr = e.lg.getBoundingClientRect(), grps = [...e.lg.querySelectorAll('.lg-grp')];
    const gx = grps.map(g => { const r = g.getBoundingClientRect(); return [g, r.left - lr.left + 12, Math.max(1, r.width - 20)]; });
    const cx = cards.map(c => c.getBoundingClientRect().left - lr.left);
    const top = grps.length ? grps[0].getBoundingClientRect().top + 13 : lr.top;
    // 针走到的终点：最后一张卡挂好（左沿 + HANG）和最后一段缎带缝完里更远的那个，不超出下半屏
    const xEnd = Math.min(lr.width, Math.max(...cx.map(x => x + HANG), ...gx.map(([, x0, w]) => x0 + w)));
    // 针挂在下半屏（.lgs，丝绸里是定位祖先）里，跟着切页的位移一起走；几个矩形都在同一个切页位移里，相减就是布局里的距离
    const nd = needle(e.lg); nd.classList.add('sx-ndl');
    nd.style.left = '0px'; nd.style.top = (top - lr.top).toFixed(1) + 'px';
    const at = x => {
      gx.forEach(([g, x0, w]) => { const k = Math.max(0, Math.min(1, (x - x0) / w)); if (k >= 1) g.style.removeProperty('--sx-rb'); else g.style.setProperty('--sx-rb', `${k.toFixed(4)} 1`); });
      cards.forEach((c, i) => { const k = E.out(Math.max(0, Math.min(1, (x - cx[i]) / HANG))); op(c, k >= 1 ? '' : k); tf(c, k >= 1 ? '' : `translateY(${(-12 * (1 - k)).toFixed(2)}px)`); });
    };
    const segs = [{t: 0, d: 0, fn: () => { cards.forEach(c => { op(c, 0); tf(c, 'translateY(-12px)'); }); gx.forEach(([g]) => g.style.setProperty('--sx-rb', '0 1')); }},   // 第 0 帧就是起始态（不闪终态）
      {t: base, d: d.slow, e: E.sew, fn: (k, r) => {
        const x = k * xEnd, bob = -3 * Math.abs(Math.sin(r * Math.PI * 7)), ang = -10 * Math.cos(r * Math.PI * 7);
        op(nd, k >= 1 ? 0 : Math.min(1, r * 8, (1 - k) / .2)); tf(nd, `translate(${x.toFixed(1)}px,${bob.toFixed(2)}px) rotate(${ang.toFixed(1)}deg)`);
        at(x);
      }}];
    MO.TL('entry', segs, {nodes: [nd], onEnd: () => { cards.forEach(c => { op(c, ''); tf(c, ''); }); gx.forEach(([g]) => g.style.removeProperty('--sx-rb')); }});
  }
  // 切页怎么进配乐页（nav.js NAV.go 在提交换页之前问一次，结果记在 NAV.lastEnter）：丝绸 + 动效开着 → full 'cut'（硬切）、lite 'seq'（先退完再进）；其余 = ''（NAV 默认的先退后进）
  if (W.NAV) NAV.enterMode = to => (to === 'music' && FX.on && silk() && lvl() !== 'off' ? (lvl() === 'full' ? 'cut' : 'seq') : '');
  document.addEventListener('nav:change', ev => {
    if (ev.detail && ev.detail.page === 'music' && W.NAV && ['click', 'fade'].includes(NAV.lastTier)) cardsIn(NAV.lastEnter === 'cut' ? 0 : D().enterPageDelay);
    else if (!(ev.detail && ev.detail.page === 'music')) finishAll();   // 离开配乐页：进行中的直接终态
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) { finishAll(); flush(); } });   // 窗口隐藏：进行中的动画直接终态（§3.5）

  // ---------- 3. 节拍：播放头线结挂进 index.html 的 beatEls ----------
  STAGE.beatEls = () => (FX.on && silk() ? [ST.el.ph] : []);
  const lk = STAGE.looks.silk;
  if (lk) {
    const mount = lk.mount, unmount = lk.unmount;
    lk.mount = el => { mount(el); if (typeof W.markActive === 'function') markActive(); };
    lk.unmount = el => { finishAll(); flush(); unmount(el); if (typeof W.markActive === 'function') markActive(); };
    if (silk() && typeof W.markActive === 'function') markActive();
  }
  STAGE.fx.finishAll = () => { finishAll(); flush(); };
}
}
