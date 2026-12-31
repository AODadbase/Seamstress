// round9 PR-6：配乐屏「丝绸」外观的动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。
//   0. 等回话（pr6d；pr6e 收窄）：会换数据的按下（试听钮 / 换一首 / 播放键）在 pointerdown 那一帧起，只在被点的那张卡 / 那个按钮上等：按下留下的压痕 / 平针 / 平针圈
//      松手后不撤、收紧着等；舞台上的字、丝带、旧旗都不动（pr6e：不再整台压暗）。数据一到（轮询处理的那一个任务里）同一帧整份提交——不再欠着提交。
//   1. 换场景（§5.1）：数据到的那一帧整份提交（旗、波形、字一起换）→ 字的交接见 7.（pr6g；PM 裁定 ②：落定 ≤ 200ms）；
//      针从波形左端起，--d-base（≤ 300ms）--ease-sew 领着新丝带长出来、经过的地方把旧丝带的淡影收掉（MO.G.ghost），再淡出（--d-exit-bar）；
//      大字下面一道平针 scaleX 缝过去（--d-fast）再淡出（--d-fold）；旧旗在提交那一帧整面收掉（pr6e：提交前一点不动），新旗跟着针往右缝出来、同一帧抬起 8px（--d-pop --ease-pop）——
//      任何一帧最多一面旗看得见；两侧幕布最里那条褶线 translateX 收一下再放（8px，--d-cloth --ease-in-out，只动 transform）。
//   2. 同场景换歌：数据到的那一帧换字 → 上移 6px 提亮（--d-fast）；波形同 1 由针缝出来；已播放的那段和标题同一次提交直接写成新歌的位置（pr6c）。
//   3. 节拍（A11）：播放头线结的光跟 --beat（透明度 .85 → 1 + 放大 ≤ 4%，CSS 读，index.html 那一个 rAF 写在 .st-ph 上）+ 线结前那段丝带亮一下
//      （music.js BEAT_A ≤ .15；pr6d：线结后 24px 起、前 300px，前 35% 满亮）；丝带振幅跟 --energy。
//   4. 按下（A13 / B2，功能表 C3 试听）：舞台按钮 = 当帧沉 1px、缩到 .92 / .95 + 平针圈；卡片（名字或试听钮）= 当帧下沉 3px、.98 + 压痕 + 旗顶平针（.sx-pin）；
//      落点针眼凹点 .4 → 1.3 淡出（--d-fast）；松手 --d-fast 回位（会换数据的按下：标记留给 0. 等回话，数据到了交给新状态）。
//      pr6f：沉得更深（卡片 4px + .97，播放键 2px + .90，其余 2px + .93）+ 同一帧「针扎」亮闪（亮边 .sx-flash + 亮针眼，--d-fast 内 1 → 0；lite 只有亮边透明度）。
//   5. 回到配乐页（C10，§5.8 的旗子那一段）：上下两半一起硬切 + 一根针沿波形走一趟（--d-slow --ease-sew，pr6f）：丝带、大字下的平针、组缎带、卡片上沿的平针都跟着同一个前沿；
//      pr6h：卡片按键那一帧就整张在（不缩放、不写 transform / 透明度），针走过只加线（.sx-est），不再一列一列展开。
//   4b. pr6h：会换数据的按下，按下态（沉着 + 亮边留在 .5）一直留到提交 / 等待态接手，提交那一帧起 --d-fast 交给新状态（不再松手就回位、亮边 --d-fast 收到 0 → 提交前空一帧）。
//   6. 开始放歌 / 继续（§3 A2 打结、A2b 起线）：起线 = 针把平线缝成丝带（--d-base），新旗跟着针缝上，线结弹到位（--sx-k）；pr6e：新出现的字 / 字形 / 旗在提交帧直接全亮（不淡入）。
//      打结 = 线结 .75 → 1。pr6f：丝绸里继续和开始放歌一样等后端回话才翻（FX.replyFirst，index.html stopMusic），字形和状态同一帧换。
//   7. 标题区换字（pr6g，PM 12-31 B）：换场景 / 换歌 / 开始放 / 继续提交那一帧，旧字留成满亮的淡影、新字 .3 起，--d-snip / --d-fast 交叉；字号变了两层一起匀速变；
//      眉标里没换字、只是挪了位置的段滑过去。标题区一帧的变化 ≤ .35（pr6f：.87 / .82 / .64）。
//   8. 继续等回话超过 300ms（pr6g，PM 12-31 A）：被按的播放键上出等待态（平针圈 + 沿圈缝的针），失败 = 收掉 + 错误提示、照旧暂停。
// 档位只问 MO.level()：full = 全部；lite = 只有透明度（换字 → 提亮 ≤ --d-lite，旧旗提交那一帧没了、新旗 .5 → 1，按下透明度轻闪；起线提交帧直接是终态），没有针、淡影、平针、幕布、位移，波形在提交那一帧直接换，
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
  const KINDS = ['pend', 'scene', 'song', 'play', 'entry', 'press', 'eye', 'flash', 'release', 'swap', 'nudge0', 'nudge1', 'nudge2', 'wait', 'waitEnd'];
  const finishAll = () => { for (const k of KINDS) MO.TL.finish(k); };
  const FX = W.SILKFX = {on: true, n: {scene: 0, song: 0, play: 0, press: 0, entry: 0, pend: 0}, swaps: []};   // 测试读：各类动效播了几次；on = false 时一律静态换字（测试 / 总开关对照）
  // pr6f（评审 landing-pr6e-motion 第 4 条，4/5：resume 松手那一刻乐观翻成「在放」，play 要等后端回话——同一颗键两种时机）：丝绸里两种都按「回话到了才翻」——
  //   字形（▶ ↔ ❚❚）和状态在后端回话、提交的那一帧一起换。选回话不选 pointerdown：开始放歌放哪首、多长、从哪开始只有后端知道，没法乐观（否则就是假的一套数据），
  //   能对两种都成立的只有「回话那一帧」；按下那一帧的手感交给按下反馈（下沉 + 针扎亮闪 + 等回话的平针圈）。index.html stopMusic 问这里
  FX.replyFirst = () => !!(FX.on && silk());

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
  const gClear = () => { const G = MO.G; G.base = 1; G.front = 1; G.dim = 1; G.ghost = null; G.swell = 1; STAGE.repaint(); };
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
  // 旧旗：pr6e（评审 landing-pr6d-motion 必修 2）起提交前一点都不动，提交那一帧随 data-state 整面没了（不再先抽一截、提交后再接着抽：那就是双高亮）；
  // 新旗缝上：提交那一帧起，一根针（换场景那根，同一形状）沿旗顶的亮杆从左往右走 --d-fast，旗面跟着针 scale X 0 → 1 放出来（原点在左沿），针走到右沿前淡掉；
  // 透明度 .6 → 1（起线：1）。一帧里最多一面旗在画，和波形的针同一个方向。lite 没有 scale / 针：新旗透明度 .5 → 1。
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

  // ---------- 0. 等回话（pr6d 起；pr6e 按评审 landing-pr6d-motion 收窄） ----------
  // 会换数据的按下（卡片的试听钮 = 换场景 / 起线，「换一首」= 换歌，播放键 = 起线 / 打结）在 pointerdown 那一帧起「等回话」：
  //   按下留下的压痕 / 旗顶平针 / 平针圈松手后不撤，收紧着留到数据回来（unpress），数据一到（轮询处理的那一个任务里）同一帧整份提交，标记 --d-fast 交给新状态（handoff）。
  // pr6e（评审 pr6d 必修 3：33–133ms 整个大标题压到 40–50%，3/5 读成网页 loading）：等回话只在被点的那张卡 / 那个按钮上（压痕、平针、平针圈），
  //   舞台上的字、播放键字形、丝带、旧旗一律不动——数据到之前屏上就是原样的旧一套。
  // pr6e（必修 2：33ms 起旧高亮就往右缩、和自己的字脱开）：旧旗在提交以前一点都不动（不压、不抽），提交那一帧整面收掉，新旗在那之后缝上（见 1.）。
  //   --d-hold 内没回话（后端没换 / 出错）：标记 --d-exit-bar 淡掉。lite 的按下没有标记，所以 lite 不等回话。
  // 屏上永远只有一套数据：等回话期间什么都还没提交，提交是同一帧整份换。
  let PEND = null, PRE = null;
  const hi = (c, v) => { if (c) c.style.setProperty('--sx-hi', v.toFixed(3)); };
  const markNodes = M => [M.pin, M.pat, M.ring, M.fl].filter(Boolean);
  // pr6h（评审 landing-pr6f-motion「press 133ms 断了一帧」4/5）：会换数据的按下，亮边不再 --d-fast 收到 0，而是 1 → FL_HOLD 留着（归等回话管），
  //   卡片 / 按钮也不在松手时回位（P.hold），一直沉着到提交（或等待态接手），提交那一帧起 --d-fast 交给新状态——按下态和新状态之间没有空帧
  const FL_HOLD = .5;
  function pend(kind, marks) {
    if (lvl() === 'off' || !shown()) return null;                  // pr6h：lite 也等（只有亮边透明度留着）
    dropPend(); MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('play');
    const d = D(), P = PEND = {kind, marks: marks || {}, taken: false};
    FX.n.pend++;
    MO.TL('pend', [
      {t: 0, d: 0, fn: () => {}},
      {t: d.hold, d: d.exitBar, e: E.out, fn: k => {                    // --d-hold 没回话：标记淡掉
        if (P.taken) return;
        const M = P.marks; op(M.pin, 1 - k); op(M.pat, .7 * (1 - k)); op(M.ring, .9 * (1 - k)); op(M.fl, FL_HOLD * (1 - k));
        if (P.hold) P.hold.put(1 - k);                                   // 沉着等的那张 / 那颗跟着回位
      }},
    ], {onEnd: () => { if (PEND === P) PEND = null; if (!P.taken) { markNodes(P.marks).forEach(n => n.remove()); unhold(P); } }});
    return P;
  }
  const unhold = P => { const H = P && P.hold; if (H) { P.hold = null; H.put(0); H.tg.style.transformOrigin = ''; } };
  function dropPend() { if (PEND) MO.TL.finish('pend'); }
  // 数据到了（提交的那个任务里）：把等回话收下来（按下留下的标记）；没有 = null
  function takePend() { const P = PEND; if (!P) return null; P.taken = true; PEND = null; MO.TL.finish('pend'); return P; }
  // 交接：标记 --d-fast 交给新状态（压痕淡掉、平针圈往按钮里收着淡掉；旗顶平针：sewPin = 由缝新旗的针吃进去，否则淡掉）
  function handoff(P, segs, nodes, sewPin) {
    if (!P) return;
    const M = P.marks, full = lvl() === 'full', H = P.hold, f0 = M.fl ? +(M.fl.style.opacity || 0) : 0; nodes.push(...markNodes(M));
    if (M.ring) M.ring.style.transformOrigin = '50% 50%';
    // pr6h：沉着等的那张 / 那颗（P.hold）从按下的深度 --d-fast 回位——提交那一帧还是按下的样子，之后交给新状态；亮边从留着的 FL_HOLD 淡掉（lite：只有亮边，--d-lite 匀速）
    segs.push({t: 0, d: full ? D().fast : D().lite, e: full ? E.out : E.lin, fn: k => {
      if (M.pat) op(M.pat, .7 * (1 - k));
      if (M.ring) { op(M.ring, .9 * (1 - k)); if (full) tf(M.ring, `scale(${(.94 - .1 * k).toFixed(4)})`); }
      if (M.pin && !sewPin) op(M.pin, 1 - k);
      if (M.fl) op(M.fl, f0 * (1 - k));
      if (H) { H.put(1 - k); if (k >= 1) H.tg.style.transformOrigin = ''; }
    }});
    if (H) P.hold = null;
  }

  // ---------- 1. 换场景 ----------
  // pr6b：屏上任何一帧只有一面「正在放」的旗；旧丝带不塌成平线（淡影 .6，针从左端缝出新丝带、经过的地方把淡影收掉，--d-base ≤ 300ms）；大字下面缝一道平针。
  // pr6d：数据到的那一帧就提交（不再压暗 80ms 再换）。
  // pr6e（评审 landing-pr6d-motion 必修 2：press 150–200ms 大厅卡右侧还残留一块蓝、小龙卡已经高亮；scene 0–33ms 新旧同在）：
  //   旧旗在提交那一帧随 data-state 整面收掉（不再挂 .sx-was 接着抽），新旗从那一帧起跟着针缝上（scale X 0 → 1，透明度 .6 → 1）——任何一帧最多一面旗看得见；
  //   lite：旧旗同样在提交那一帧没了，新旗 .5 → 1（--d-lite，只有透明度）。pr6g：字（眉标 / 大字 / 歌名行）不在这里写，归 7. 换字（旧字淡影 + 新字 .3 起）
  function sceneFx(p, m) {
    const e = ST.el, full = lvl() === 'full', d = D();
    MO.TL.finish('song'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.scene++;
    stW = e.st.clientWidth;
    const nodes = [], segs = [];
    const P = takePend();
    const oldC = (e.cards[p.playing] || {}).c || null;
    let newC = (e.cards[m.playing] || {}).c || null; if (newC === oldC) newC = null;
    const h0 = full ? .6 : .5;
    const pin = P && P.marks.pin, sewPin = !!(full && pin && newC && newC.contains(pin));
    const held = !!(P && P.hold && P.hold.tg === newC);                // pr6h：被按的就是新卡、还沉着：由交接从按下的深度抬回来（不再另起 8px 的抬起，两个写者会跳）
    handoff(P, segs, nodes, sewPin);
    if (oldC) { oldC.style.removeProperty('--sx-hi'); flagClear(oldC); }
    let sewIn = () => {}, th = null;
    hi(newC, h0);
    if (full) {
      if (newC) MO.TL.finish('release');                                // 按下的那张回位直接到终态，抬起 / 缝旗只有这一个写者
      sewIn = flagIn(newC, nodes);
      if (sewPin) pin.style.transformOrigin = '100% 50%';
      th = titleThread(nodes);
    }
    segs.push({t: 0, d: full ? d.fast : d.lite, e: full ? E.out : E.lin, fn: k => hi(newC, h0 + (1 - h0) * k)});
    let folds = [];
    if (full) {
      folds = [...e.st.querySelectorAll('.sk-cur .sk-l1')];
      segs.push(
        {t: 0, d: d.cloth, e: E.inOut, fn: k => { const v = (Math.sin(Math.PI * k) * foldAmp(8)).toFixed(2); folds.forEach(f => f.setAttribute('transform', `translate(${v} 0)`)); }},
        {t: 0, d: d.pop, e: E.pop, fn: k => { if (!held) tf(newC, k >= 1 ? '' : `translateY(${(8 * (1 - k)).toFixed(2)}px)`); }},
        {t: 0, d: d.fast, e: E.out, fn: k => { sewIn(k); if (sewPin) { op(pin, k >= 1 ? 0 : 1); tf(pin, `scaleX(${Math.max(0, 1 - k).toFixed(4)})`); } }},   // 旗顶那道平针被缝新旗的针吃进去
        {t: 0, d: d.fast, e: E.out, fn: k => { if (th) { op(th, .9); tf(th, k >= 1 ? 'scaleX(1)' : `scaleX(${k.toFixed(4)})`); } }},
        {t: d.fast, d: d.fold, e: E.out, fn: k => op(th, .9 * (1 - k))});
      stitchSegs(segs, nodes, 0);
    }
    MO.TL('scene', segs, {nodes, onEnd: () => {
      folds.forEach(f => f.removeAttribute('transform'));
      for (const c of [oldC, newC]) if (c) { c.style.removeProperty('--sx-hi'); flagClear(c); }
      tf(newC, '');
      if (full) gClear();
    }});
  }

  // ---------- 2. 同场景换歌 ----------
  // pr6b：歌名行换字 → 上移 6px 提亮（--d-fast）；波形由针缝出来（淡影 + --d-base）。pr6c：已播放的那段和标题同一次提交直接写成新歌的位置（不倒走）。
  // pr6d：数据到的那一帧就提交。pr6e：按「换一首」不再先把歌名行 / 丝带压暗（等回话只在按钮上），pr6g：歌名行的字归 7. 换字，这里只剩上移 6px 和针
  function songFx() {
    const e = ST.el, full = lvl() === 'full', d = D(), t = e.song;
    MO.TL.finish('scene'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.song++;
    const P = takePend(), nodes = [], segs = [];
    handoff(P, segs, nodes, false);
    if (full) {
      segs.push({t: 0, d: d.fast, e: E.out, fn: k => tf(t, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`)});
      stitchSegs(segs, nodes, 0);
    } else segs.push({t: 0, d: d.lite, fn: () => {}});
    MO.TL('song', segs, {nodes, onEnd: () => { tf(t, ''); if (full) gClear(); }});
  }

  // ---------- 7. 标题区换字（pr6g，PM 12-31 B：评审 landing-pr6e-motion 量到提交那一帧标题区一帧跳 .87（press / scene）、.82（play）、.64（song）） ----------
  // 量过（pr6gtools/probe_title.py）：字号（181px）、大字的盒子、文字框在提交前后都一样，跳的是**字本身**——旧字在提交那一帧整块没了、新字同一帧就到 .76，
  //   标题区一半的像素（旧字的笔画）一帧走完全程；另外眉标是居中的，字一变整条（组标签缎带、「01 / 03」）横着跳 9–43px（第几首晚一两帧才回来，再跳一次）。
  // 现在：提交前（STAGE.fx.hold）把标题区拍下来——眉标按三段（组标签 / 状态 / 第几首）、大字、歌名行、说明（字、颜色、画出来的位置、排版位置、字号）；提交后：
  //   · 字（或按状态换的颜色，比如暂停中歌名的灰）变了 / 没了的：旧字留成一层淡影（.sx-gh：那一块的克隆，样式写死成提交前的，aria-hidden + inert，摆在提交前的位置；
  //     眉标里没变的段在淡影里藏掉），提交那一帧旧字还是满的、新字从 SWAP_A = .3 起；之后旧字 --d-snip 匀速化掉、新字 --d-fast --ease-sew 提亮
  //     （lite：两层同一段 --d-lite 匀速交叉）——提交那一帧最多走 .3，之后每帧 ≤ ~.3。
  //   · 字没变、排版位置挪了的眉标段（居中跟着别的字挪）：full 从画出来的位置 translate 滑到新位置（--d-fast --ease-out）；lite 当换了字（交叉过去）。
  //   · 大字的字号变了（fitTitle 给长场景名缩了字，比如英文 Lobby 181.7px → Matchmaking 154.5px）：full 两层一起变——淡影从旧字号 scale 到新字号，
  //     新字从旧字号 scale 回 1，同一条匀速曲线（--d-fast），任何一帧两层一样大（一帧 ≤ 3.3px）；lite 只有透明度，字号随交叉换。
  //   换场景 / 换歌 / 开始放 / 继续是 'swap'；换字还在走时同一个状态里晚到的数据（新场景的第几首、歌单名）再提交是 'nudge'（同一套规则，接手还在走的段、不跳终态）；
  //   状态变了（暂停）先把换字跳到终态，暂停照旧瞬时。只写透明度 / transform。新旧字同在的只有提交后 --d-snip（60ms；lite --d-lite）：旧的那层一直在褪；
  //   读屏、点按、Tab 只有新的那一套。off：瞬时。换字本身还没有自己的动作（擦除 / 推入），见 MOTION-DESIGN 后续清单。
  const SWAP_A = .3;                                                  // 新字的起点：提交那一帧旧字还满着、盖在上面，标题区这一帧最多走 .3（新字的笔画 × .3）；.5 时 lite 换歌 .37、英文换长场景名 .39
  let SNAP = null, NUDGE = 0;
  const LIVE = [];                                                    // 还在走的换字：{kind, nw, mv, sc}；同一块只归最新的那一段写（接手，不跳终态）
  const rendered = n => !!n && !n.hidden && n.getClientRects().length > 0;
  const units = () => { const e = ST.el; return [e.grp, e.kk, e.ord, e.name, e.song, e.msg]; };
  // 字的颜色也算「换了」：暂停中的歌名是 --text-2，继续那一帧变回白（.stg[data-state=pause] .st-title）——同样整块一帧换，走同一个淡影
  const LOOKP = ['color', '-webkit-text-fill-color', 'background-image', 'display', 'visibility', 'opacity'];
  const look = n => [n, ...n.querySelectorAll('*')].map(x => { const c = getComputedStyle(x); return c.color + c.webkitTextFillColor + (x === n ? '' : c.opacity); }).join('|');
  // 淡影 = 克隆 + 提交前算好的样式写死在行内（提交后舞台的 data-state 变了，按状态写的颜色 / 显隐不能跟着变到新的那一套上）
  function freeze(n) {
    const g = n.cloneNode(true), a = [n, ...n.querySelectorAll('*')], b = [g, ...g.querySelectorAll('*')];
    a.forEach((x, i) => { const c = getComputedStyle(x); for (const k of LOOKP) b[i].style.setProperty(k, c.getPropertyValue(k)); });
    return g;
  }
  const finishSwaps = () => { MO.TL.finish('swap'); for (let i = 0; i < 3; i++) MO.TL.finish('nudge' + i); };
  function snapText(kind) {
    const e = ST.el, sr = e.st.getBoundingClientRect();
    if (kind === 'swap') finishSwaps();
    const box = n => { const r = n.getBoundingClientRect(); return {x: r.left - sr.left, y: r.top - sr.top, w: r.width, h: r.height}; };
    const U = new Map();
    // r = 提交前画出来的位置（含还在滑的位移），l = 排版位置（不含）：排版没变的段不算挪了（还在滑的照旧归原来那一段）
    const lay = n => { const t0 = n.style.transform; if (t0) n.style.transform = ''; const b = box(n); if (t0) n.style.transform = t0; return b; };
    for (const n of units()) if (rendered(n)) U.set(n, {t: n.textContent, c: look(n), r: box(n), l: lay(n), o: +getComputedStyle(n).opacity, fs: parseFloat(getComputedStyle(n).fontSize) || 0});
    // 淡影的底稿：眉标 / 大字 / 歌名行 / 说明四块各自的克隆（眉标整块克隆，里面的三段跟着原来的排版走，「 · 」分隔也在）
    const B = [e.eb, e.name, e.song, e.msg].filter(n => rendered(n) && n.offsetParent === e.st).map(n => ({n, x: n.offsetLeft, y: n.offsetTop, w: n.offsetWidth, h: n.offsetHeight, g: freeze(n)}));
    SNAP = {kind, U, B};
  }
  function swapFx() {
    const e = ST.el, S = SNAP, full = lvl() === 'full', d = D(); SNAP = null;
    if (!S) return;
    // lite 档全局的颜色 / 透明度过渡（index.html :where(html[data-motion=lite]) *）会把「暂停中歌名的灰 → 白」这类按状态换的颜色按真实时间拖 150ms：
    // 标题区的字由这里一套规则管（淡影交叉），先把这次的样式变化结算掉（过渡压掉、结算一次、还回去），量到的就是新的那一套
    const sx = [];
    for (const n of units()) for (const x of [n, ...n.querySelectorAll('*')]) if (!x.style.getPropertyValue('transition')) { x.style.setProperty('transition', 'none', 'important'); sx.push(x); }
    if (sx.length) { void getComputedStyle(e.st).color; sx.forEach(x => { void getComputedStyle(x).color; x.style.removeProperty('transition'); }); }
    const sr = e.st.getBoundingClientRect(), gh = [], nw = [], mv = [];
    const changed = new Set();
    for (const n of units()) {
      const x = S.U.get(n), on = rendered(n);
      if (!x && !on) continue;
      if (!x || !on || n.textContent !== x.t || look(n) !== x.c) { changed.add(n); if (on) nw.push(n); continue; }
      const t0 = n.style.transform; if (t0) n.style.transform = '';                 // 新位置按排版量（不含上一段还在滑的位移）；旧位置是提交前画出来的位置
      const r = n.getBoundingClientRect(), lx = r.left - sr.left, ly = r.top - sr.top, dx = x.r.x - lx, dy = x.r.y - ly;
      if (t0) n.style.transform = t0;
      if (Math.abs(lx - x.l.x) > .5 || Math.abs(ly - x.l.y) > .5) {
        if (full && n.parentNode === e.eb) mv.push([n, dx, dy]);
        else { changed.add(n); nw.push(n); }                          // lite 不写位移：挪了的就当换了字（淡影 + 提亮）
      }
    }
    // 淡影：块里有变了的才留；眉标里没变的段在淡影里藏掉（它自己在新位置上，滑过去）。淡影从旧字当时画出来的透明度起（上一段换字还没提亮完也不跳）
    for (const b of S.B) {
      const kids = b.n === e.eb ? [e.grp, e.kk, e.ord] : [b.n];
      if (!kids.some(k => changed.has(k) && S.U.has(k))) continue;
      const g = b.g;
      if (b.n === e.eb) [...g.children].forEach((c, i) => { if (!(changed.has(kids[i]) && S.U.has(kids[i]))) c.style.visibility = 'hidden'; });
      g.hidden = false;
      for (const c of [g, ...g.querySelectorAll('*')]) { c.removeAttribute('id'); c.removeAttribute('role'); c.removeAttribute('aria-live'); c.removeAttribute('aria-label'); }
      g.classList.add('sx-gh'); g.setAttribute('aria-hidden', 'true'); g.inert = true; g.tabIndex = -1;
      g.style.removeProperty('transition'); g.style.transform = '';
      Object.assign(g.style, {left: b.x + 'px', top: b.y + 'px', width: b.w + 'px', height: b.h + 'px', margin: '0'});
      const o0 = b.n === e.eb ? 1 : (S.U.get(b.n) || {o: 1}).o;
      g._o = o0; g._n = b.n; op(g, o0); e.st.append(g); gh.push(g);
    }
    if (!gh.length && !nw.length && !mv.length) return;
    // 大字的字号变了（fitTitle 给长场景名缩了字）：两层一起变——旧字的淡影从旧字号 scale 到新字号，新字从旧字号 scale 回 1（同一条匀速曲线，--d-fast），
    // 任何一帧两层画出来一样大，大字的大小匀速走过去、没有一帧跳（full；lite 只有透明度，字号随交叉一起换）
    const xs = S.U.get(e.name), fs1 = parseFloat(getComputedStyle(e.name).fontSize) || 0, gn = gh.find(g => g._n === e.name);
    const sc = full && gn && xs && fs1 > 0 && xs.fs > 0 && Math.abs(fs1 / xs.fs - 1) > .005 ? fs1 / xs.fs : 1;
    // 接手：这一段要写的块，从还在走的那几段里拿出来（它们不再写这一块；收尾也不动它）
    for (const L of LIVE) {
      for (const [n] of L.mv) if (nw.includes(n)) tf(n, '');          // 还在滑、这次又换了字：字在新位置上交叉（旧字的淡影留在画出来的地方），位移清掉
      L.nw = L.nw.filter(n => !nw.includes(n));
      L.mv = L.mv.filter(([n]) => !nw.includes(n) && !mv.some(([m]) => m === n));
    }
    const kind = S.kind === 'swap' ? 'swap' : 'nudge' + (NUDGE++ % 3);
    const me = {kind, nw, mv};
    const put = k => {
      for (const [n, dx, dy] of me.mv) tf(n, k >= 1 ? '' : `translate(${(dx * (1 - k)).toFixed(2)}px,${(dy * (1 - k)).toFixed(2)}px)`);
    };
    nw.forEach(n => op(n, SWAP_A)); put(0);
    if (FX.swaps.push({kind, nw: nw.map(n => n.className.split(' ')[0]), mv: mv.map(([n, dx]) => n.className.split(' ')[0] + ':' + dx.toFixed(1)), gh: gh.length, sc: +sc.toFixed(4)}) > 20) FX.swaps.shift();   // 调试读：最近 20 次换字各块怎么走的
    LIVE.push(me);
    MO.TL(kind, [
      // lite：旧字和新字同一段 --d-lite 匀速交叉（没有位移可滑，挪了位置的眉标段也靠这个交叉过去；褪得比亮得快，两层叠着的那几帧会一下塌掉）
      {t: 0, d: full ? d.snip : d.lite, fn: k => gh.forEach(g => op(g, g._o * (1 - k)))},
      {t: 0, d: d.fast, fn: k => { if (sc === 1) return; const z = 1 + (sc - 1) * k; tf(gn, `scale(${z.toFixed(4)})`); tf(e.name, k >= 1 ? '' : `scale(${(z / sc).toFixed(4)})`); }},
      {t: 0, d: full ? d.fast : d.lite, e: full ? E.sew : E.lin, fn: k => { me.nw.forEach(n => op(n, SWAP_A + (1 - SWAP_A) * k)); put(k); }},   // --ease-sew 慢起：旧字褪的那几帧新字不抢着亮（两头加起来一帧不过 .35）
    ], {lead: 0, nodes: gh, onEnd: () => { me.nw.forEach(n => op(n, '')); put(1); if (sc !== 1) tf(e.name, ''); const i = LIVE.indexOf(me); if (i >= 0) LIVE.splice(i, 1); }});
  }

  // 提交前（stage.js commit 调）：pr6d 起从不欠着提交（返回 false）——只在这里认出「换场景 / 换歌」，并在提交改写画布之前把这一帧的旧丝带拍成淡影
  STAGE.fx.hold = (m, p) => {
    PRE = null;
    if (!FX.on || !silk() || lvl() === 'off' || !shown()) return false;
    if (p.playing && m.playing && p.playing !== m.playing) PRE = 'scene';
    else if (p.playing && m.playing === p.playing && p.track && m.track && p.track !== m.track) PRE = 'song';
    if (PRE) MO.TL.finish('entry');                                   // 进场的针还在缝丝带：先到终态（它收尾时会把门控复位），再拍淡影
    if (PRE && lvl() === 'full') ghostOn();
    // pr6g：换场景 / 换歌 / 开始放 / 继续——标题区的字要换：提交前拍下来（见 7.）；换字还在走时晚到的数据（第几首）也拍（nudge）
    if (PRE || (!p.playing && m.playing) || (p.playing && m.playing === p.playing && p.paused && !m.paused)) snapText('swap');
    else if (LIVE.length) {                                           // 换字还在走：同一个状态里晚到的数据（第几首、歌单名）接着走 nudge；状态变了（暂停等）先把换字跳到终态，暂停照旧瞬时
      if (m.playing === p.playing && m.track === p.track && m.state === p.state && !!m.paused === !!p.paused) snapText('nudge'); else finishSwaps();
    }
    return false;
  };

  // ---------- 6. 开始放歌（没在放 → 放）/ 继续（暂停 → 放）：起线 / 打结（MOTION-DESIGN §3 A2、A2b，§5.3） ----------
  // 起线（A2b）：没在放时波形是一根平的线；放起来 = 一根针从左端起，把平线缝成丝带（和换场景同一根针、同一个 --d-base ≤ 300ms，针后的丝带鼓起来、前面还是平线）。
  // pr6e（评审 landing-pr6d-motion 必修 3：150–200ms 图标、副标题、卡片高亮半透明再淡入，4/5 要提交帧直接全亮）：
  //   数据到的那一帧，新出现的字（眉标、歌名行、时间标签、下一首、旗里的字）、播放键字形、旗的透明度都直接是 1（不再从 .25 淡入）；
  //   动的只有：丝带由针从左往右缝出来、新旗跟着针缝上（scale，透明度 1）、线结 .6 → 1 弹到位、歌名行上移 6px。lite = 提交那一帧直接是终态（没有可做的透明度过渡）。
  // 打结（A2，继续）：线结 .75 → 1 弹回（pr6g：眉标「暂停中 → 正在播放」、歌名行灰 → 白归 7. 换字；lite 只有换字的透明度）。继续是乐观的（松手那一刻就提交）：
  //   pr6e（必修 1：resume 回闪「开、关、开」）：后端回话（和乐观状态一样）那一帧什么都不动——这里只在状态真的变了时才被调；
  //   index.html 的 PAUSE_HOLD 改成等到 resume / pause 的回话才开始计时，回话前的旧轮询不会把乐观的「在放」撤回去。
  // off：瞬时（不排时间轴）。
  function playFx(start, m, p) {
    const e = ST.el, full = lvl() === 'full', d = D(), G = MO.G;
    MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('entry');
    const P = takePend();
    const newC = start ? (e.cards[m.playing] || {}).c || null : null;
    if (start && !full) { if (P) { const s0 = [], n0 = []; handoff(P, s0, n0, false); MO.TL('flash', s0, {nodes: n0, lead: 0}); } return; }   // lite 起线提交帧即终态；留着的亮边 --d-lite 淡掉
    FX.n.play++;
    const k0 = start ? .6 : .75, nodes = [], segs = [];
    handoff(P, segs, nodes, false);
    const sewIn = full && newC ? flagIn(newC, nodes) : () => {};
    if (!full) segs.push({t: 0, d: d.lite, fn: () => {}});
    if (full) {
      segs.push({t: 0, d: d.fast, e: E.pop, fn: k => e.ph.style.setProperty('--sx-k', (k0 + (1 - k0) * k).toFixed(3))},
        {t: 0, d: d.fast, e: E.sew, fn: k => sewIn(k)});                 // 旗透明度是 1（不淡入），scale 慢起（--ease-out 的第一帧就缝出近一半，读成一帧弹出）
      if (start) {
        G.ghost = null; G.dim = 1; G.base = 0; G.front = 0; STAGE.repaint();
        segs.push({t: 0, d: d.fast, e: E.out, fn: k => tf(e.song, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`)});
        stitchSegs(segs, nodes, 0, E.lin);                               // 起线的针匀速走：整条丝带都是新长的（没有淡影可收），--ease-sew 中段一帧缝出 1/4 条
      } else if (W.MUSIC && MUSIC.waveWake) {
        // pr6h 继续：丝带在提交这一帧就开始鼓起——柱高先推到活的（waveWake），画出来的高度由 swell 从平静帧 --d-fast --ease-out 缓出（提交帧走 ~1/3，3–4 帧到 90%）
        //   丝带的逐帧画面在 index.html 那一个 rAF 里画，和共享时钟谁先跑不定：补画这一帧用当下的值，再把值推到下一帧的（rAF 先画也不会停一帧）
        MUSIC.waveWake(); G.swell = 0;
        segs.push({t: 0, d: d.fast, fn: (_, k) => { G.swell = k >= 1 ? 1 : E.out(k); STAGE.repaint(); if (k < 1) G.swell = E.out(Math.min(1, k + 1000 / 60 / d.fast)); }});
      }
    }
    MO.TL('play', segs, {nodes, onEnd: () => {
      tf(e.song, '');
      e.ph.style.removeProperty('--sx-k');
      if (G.swell !== 1) { G.swell = 1; STAGE.repaint(); }
      if (newC) flagClear(newC);
      if (full && start) gClear();
    }});
  }
  // 提交之后（stage.js commit 末尾调）：换场景 / 换歌（提交前在 STAGE.fx.hold 认出来的）、开始放 / 继续
  STAGE.fx.commit = (m, p) => {
    const pre = PRE; PRE = null;
    if (!p || !m) { SNAP = null; return; }
    const on = FX.on && silk() && lvl() !== 'off' && shown();
    if (on) swapFx(); else SNAP = null;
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
  // pr6f（评审 landing-pr6e-motion 第 1 条，5/5「按下只有一圈细虚线，没有下压、缩放或亮闪」）：沉得更深（卡片 4px + .97；播放键 2px + .90、换一首等 2px + .93），
  //   再加一下「针扎」的亮闪（见 press）。亮边 .sx-flash：卡片 = 挂在卡上（跟着一起沉）、和压痕同一块大小；舞台按钮 = 贴着按钮的胶囊（fixed，按钮的字形是 textContent，不往按钮里塞节点）
  const S_CARD = .97, DY_CARD = 4, S_PP = .9, S_BTN = .93, DY_BTN = 2;
  function flash(tg, card, r) {
    const n = mk('sx-flash', card ? tg : document.body);
    if (!card) Object.assign(n.style, {left: r.left.toFixed(1) + 'px', top: r.top.toFixed(1) + 'px', width: r.width.toFixed(1) + 'px', height: r.height.toFixed(1) + 'px'});
    else n.classList.add('sx-flc');
    return n;
  }
  const mk = (cls, host) => { const n = document.createElement('i'); n.className = cls; n.setAttribute('aria-hidden', 'true'); n.style.opacity = '0'; host.append(n); return n; };
  function press(b, ev) {
    const L = lvl(), d = D(); if (L === 'off') return;
    FX.n.press++;
    const card = b.closest('.lg-card'), tg = card || b, kind = pendKind(b);
    if (down && down.tg !== tg) unpress();
    const r = tg.getBoundingClientRect(), cx = ev.clientX, cy = ev.clientY;
    const fl = flash(tg, card, r);
    if (L === 'lite') {                                                   // lite：只有透明度——被按的元素轻闪一下 + 亮边 1 → 0（不缩放）；会换数据的：亮边 1 → FL_HOLD 留到提交（pr6h）
      MO.TL('press', [{t: 0, d: d.instant, fn: k => op(tg, 1 - .25 * Math.sin(Math.PI * k))}], {onEnd: () => op(tg, '')});
      const P = kind ? pend(kind, {fl}) : null;
      MO.TL('flash', [{t: 0, d: d.fast, fn: k => { if (!(P && P.taken)) op(fl, P ? 1 - (1 - FL_HOLD) * k * k : 1 - k * k); }}], {nodes: P ? [] : [fl], lead: 0});
      down = null; return;
    }
    if (!card) tg.style.transformOrigin = `${(cx - r.left).toFixed(1)}px ${(cy - r.top).toFixed(1)}px`;
    let pin = null, pat = null, ring = null;
    if (card) {
      pin = mk('sx-pin', card); pin.style.transformOrigin = `${Math.max(0, Math.min(r.width, cx - r.left)).toFixed(1)}px 50%`;
      pat = mk('sx-pat', card);
    } else {
      ring = mk('sx-ring', document.body);
      Object.assign(ring.style, {left: (r.left - 5).toFixed(1) + 'px', top: (r.top - 5).toFixed(1) + 'px', width: (r.width + 10).toFixed(1) + 'px', height: (r.height + 10).toFixed(1) + 'px'});
    }
    const s0 = card ? S_CARD : b.classList.contains('st-pp') ? S_PP : S_BTN, dy = card ? DY_CARD : DY_BTN;
    const put = k => tf(tg, k <= 0 ? '' : `translateY(${(dy * k).toFixed(2)}px) scale(${(1 - (1 - s0) * k).toFixed(4)})`);
    const P = kind ? pend(kind, {pin, pat, ring, fl}) : null;
    down = {tg, put, v: 1, pin, pat, ring, card, P};
    put(1); op(pat, .9); op(ring, .9);                                                               // 当帧沉到底、压痕 / 平针圈就在
    MO.TL('press', [{t: 0, d: d.instant, e: E.out, fn: k => { if (pin && !(P && P.taken)) { op(pin, 1); tf(pin, `scaleX(${(.5 + .5 * k).toFixed(4)})`); } }}]);
    // pr6f：针扎下去那一下——落点一颗亮针眼（白芯 + 十字线头）.6 → 1.6 放开同时 1 → 0 淡掉（透明度按 1 − t²：前两帧还是亮的，后段快收），被按的元素闪一道亮边（1 → 0、往外放 3%）；都在 --d-fast 内走完
    const eye = document.createElement('i'); eye.className = 'sx-eye'; eye.setAttribute('aria-hidden', 'true'); eye.style.left = cx + 'px'; eye.style.top = cy + 'px'; document.body.append(eye);
    op(eye, 1); tf(eye, 'scale(.6)'); op(fl, 1);
    MO.TL('eye', [{t: 0, d: d.fast, e: E.out, fn: (k, r) => { tf(eye, `scale(${(.6 + 1 * k).toFixed(3)})`); op(eye, 1 - r * r); }}], {nodes: [eye], lead: 0});
    MO.TL('flash', [{t: 0, d: d.fast, e: E.out, fn: (k, r) => { if (P && P.taken) return; op(fl, P ? 1 - (1 - FL_HOLD) * r * r : 1 - r * r); tf(fl, `scale(${(1 + .03 * k).toFixed(4)})`); }}], {nodes: P ? [] : [fl], lead: 0});
  }
  function unpress() {
    const x = down; down = null; if (!x) return;
    MO.TL.finish('press');
    const P = x.P, wait = !!(P && PEND === P && !P.taken);                   // 还在等回话：标记留着（归等回话管）
    const marks = [x.pin, x.pat, x.ring].filter(Boolean);
    if (lvl() !== 'full') { x.put(0); x.tg.style.transformOrigin = ''; if (!wait) marks.forEach(n => n.remove()); return; }
    const v0 = x.v || 1, own = !P;                                          // 不等回话的按下：标记归这一段，松手淡掉
    if (wait) P.hold = {put: x.put, tg: x.tg};                              // pr6h：还在等回话——沉着不回位，归等回话管（提交 / 等待态接手时交接，没回话 --d-hold 后回位）
    MO.TL('release', [{t: 0, d: D().fast, e: E.out, fn: k => {
      if (!wait) x.put(v0 * (1 - k));
      if (own) { op(x.pin, 1 - k); op(x.pat, .9 * (1 - k)); op(x.ring, .9 * (1 - k)); }
      else if (PEND === P && !P.taken) { op(x.pat, .9 - .2 * k); tf(x.pat, `scale(${(1 - .03 * k).toFixed(4)})`); tf(x.ring, `scale(${(1 - .06 * k).toFixed(4)})`); }   // 收紧着等
    }}], {lead: 0, nodes: own ? marks : [], onEnd: () => { if (!wait) { x.put(0); x.tg.style.transformOrigin = ''; } }});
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

  // ---------- 8. 继续等回话太久（pr6g，PM 12-31 A：丝绸里继续等后端回话才翻，条件②） ----------
  // 按下那一帧照旧是按下反馈（下沉 + 针扎亮闪 + 平针圈，见 4.）。点下去（click）起 WAIT_MS 回话还没到：只在被按的播放键上出「等待」——
  //   线语言：贴着键的那圈平针（.sx-ring，full 接手按下留下的那一圈，lite / off 新起一圈）上，一根针（换场景那根，同一形状）沿着圈一直缝（一圈 --d-ring，匀速），
  //   舞台不压暗、字和字形都不动（屏上照旧是「暂停」）。lite：只有平针圈 --d-lite 淡入（没有针、没有位移）；off：到点直接出平针圈。
  //   回话到了：等待态 --d-fast 收掉（继续照常提交，见 6.）；请求失败 / 等满 cap：等待态收掉、照旧暂停着，index.html 出一条错误提示（toast）。
  // WAIT_MS = 300（PM 12-31）：没有 300 的 token，按 --d-base + --d-instant 拼（不新加 token）。
  const WAIT_MS = () => D().base + D().instant;
  FX.waitReply = (capMs, onCap) => {
    const e = ST.el; if (!silk() || !e) return {end() {}};
    MO.TL.finish('wait');
    const L = lvl(), d = D(), b = e.pp, st = {on: false, done: false, ring: null, wt: null, nodes: []};
    FX.n.wait = (FX.n.wait || 0) + 1;
    const show = () => {
      if (st.done || st.on) return; st.on = true;
      const r = b.getBoundingClientRect();
      const P = PEND && PEND.kind === 'resume' ? takePend() : null;          // full：接手按下留下的那圈（不再按 --d-hold 淡掉）
      let ring = P ? P.marks.ring || null : null;
      // pr6h：按下留着的亮边、沉着的键交给等待态——--d-fast（lite --d-lite）淡掉 / 回位，不是一帧没了
      if (P) { const s0 = [], n0 = []; handoff({marks: Object.assign({}, P.marks, {ring: null}), hold: P.hold}, s0, n0, false); P.hold = null; MO.TL('waitEnd', s0, {nodes: n0, lead: 0}); }
      st.fromP = !!ring;
      if (!ring) { ring = mk('sx-ring', document.body); Object.assign(ring.style, {left: (r.left - 5).toFixed(1) + 'px', top: (r.top - 5).toFixed(1) + 'px', width: (r.width + 10).toFixed(1) + 'px', height: (r.height + 10).toFixed(1) + 'px'}); }
      ring.classList.add('sx-wr'); st.ring = ring; st.nodes.push(ring);
      if (L === 'full') {
        const wt = mk('sx-wt', document.body); wt.style.left = (r.left + r.width / 2).toFixed(1) + 'px'; wt.style.top = (r.top + r.height / 2).toFixed(1) + 'px';
        const nd = needle(wt); nd.style.opacity = ''; tf(nd, `translate(${(r.width / 2 + 5).toFixed(1)}px,0) rotate(90deg)`);
        st.wt = wt; st.nodes.push(wt); op(wt, 1);
      }
      if (L === 'off') op(ring, .9);
    };
    const segs = [{t: 0, d: 0, fn: () => {}}, {t: WAIT_MS(), d: 0, fn: show}];
    if (L === 'lite') segs.push({t: WAIT_MS(), d: d.lite, fn: k => { if (!st.fromP) op(st.ring, .9 * k); }});
    if (L === 'full') segs.push({t: WAIT_MS(), d: d.fast, e: E.out, fn: k => { op(st.ring, .9); tf(st.ring, `scale(${(.94 + .06 * k).toFixed(4)})`); }},
      {t: WAIT_MS(), d: Math.max(d.ring, capMs - WAIT_MS()), fn: (k, r) => { const a = (r * Math.max(d.ring, capMs - WAIT_MS()) / d.ring) * 360; tf(st.wt, `rotate(${(a % 360).toFixed(1)}deg)`); }});
    else segs.push({t: WAIT_MS(), d: Math.max(0, capMs - WAIT_MS()), fn: () => {}});
    MO.TL('wait', segs, {lead: 0, onEnd: how => {
      if (st.done) return;
      if (how === 'end') { st.done = true; drop(false); if (onCap) onCap(); return; }                  // 等满 cap：当失败
      st.nodes.forEach(n => n.remove()); st.nodes = []; st.on = false;                                 // 被跳终态（离开配乐页 / 窗口藏起来）：等待态直接拿掉，请求照旧等着
    }});
    // 收掉等待态：--d-fast 淡掉（off：直接拿掉）；没出过等待态（回话在 WAIT_MS 内）只撤计时，按下留下的标记照旧归 0. 等回话 / 6. 交接
    function drop(ok) {
      if (!st.on) { if (!ok && PEND && PEND.kind === 'resume') dropPend(); return; }
      const ns = st.nodes, ring = st.ring;
      if (lvl() === 'off') { ns.forEach(n => n.remove()); return; }
      MO.TL('waitEnd', [{t: 0, d: d.fast, e: E.out, fn: k => { op(ring, .9 * (1 - k)); tf(ring, `scale(${(1 - .06 * k).toFixed(4)})`); op(st.wt, 1 - k); }}], {lead: 0, nodes: ns});
    }
    return {end(ok) { if (st.done) return; st.done = true; MO.TL.finish('wait'); drop(ok); }, get waiting() { return st.on && !st.done; }};
  };

  // ---------- 5. 回到配乐页：针沿组缎带走一趟，卡片一张张被挂上（C10） ----------
  // pr6b（评审「整页变亮 + 三栏依次淡入是模板写法」）：下半屏不按序号错开淡入，改成一根针（换场景那根，同一形状）从下半屏左端沿组缎带的高度走到右端；
  //   每组的缎带（.lg-grp::before）跟着针 scaleX 0 → 1 缝出来；针走过一张卡的左沿，那张卡就被挂上：下落 12px → 0、透明度 0 → 1（走过 HANG px 的距离内，--ease-out）。
  //   第 0 帧就是起始态（卡片 0 / −12px、缎带 scaleX 0）。只写 transform / opacity（缎带是伪元素的 scale，经 --sx-rb）
  // pr6c（评审 landing-pr6b-motion 必修 2：100ms 新旧两页半透明叠影；针跑完停在卡片区右边缘外面到 633ms；总长约 833ms）：
  //   ① 切页不再交叉淡化（NAV.enterMode，见下）：full = 硬切——按下那一帧旧页就没了、配乐页整页在（舞台照常），下半屏从起始态开始、针当帧起走；
  //      lite = 先退后进（旧页 --d-exit-page 退完，新页才开始 --d-lite 淡入）：任何一帧只有一页看得见；
  //   ② 针只走到最后一张卡挂好 / 最后一段缎带缝完的那个 x（不到卡片区右缘外面），走 --d-slow（--ease-sew），最后 20% 的路上淡掉——走到头的那一帧正好没了，不停留；
  //   ③ 不再等 --d-enter-page-delay（硬切以后没有要等的旧页）：输入 → 走完 = --d-slow（320ms）
  // pr6f（评审 landing-pr6e-motion 第 2 条，5/5「上半舞台 0ms 整块硬切、下半卡片区是空的，33ms 起第一列半透明浮现——上下割裂、有网页味」）：
  //   上下两半同一帧硬切进来（按键那一帧整页的骨架都在：大字、按钮、列头），然后只有一根针、一趟、从左往右走 --d-slow（--ease-sew）把整页缝上——
  //   针走在波形那根线上（上半）：丝带跟着针从平线缝出来（和起线同一个门控 MO.G）、大字下面那道平针跟着针缝过去；
  //   同一个前沿把下半的组缎带缝出来、把卡片「放下来」：针走过一张卡的左沿，那张卡从缎带上垂下来展开（scaleY 0 → 1，原点在上沿，走过 HANG px，--ease-out）——
  //   不再用透明度（卡片的透明度一直不写）。下半屏的前沿按同一个进度映射到下半屏的左右范围（和波形的左右只差几十 px，看起来是同一道缝）。
  //   针最后 20% 的路上淡掉，走到头那一帧正好没了；输入 → 走完 = --d-slow（320ms ≤ 400）。lite / off 不进这里（lite = 整页只有透明度一起进，off 瞬时）。
  // pr6h（评审 landing-pr6f-motion 第 1 条，5/5：0ms 下半只有第一列、字被纵向压扁（scaleY 展开），第二、三列 133 / 167ms 才出现——读成逐列 stagger）：
  //   卡片不再动：按键那一帧所有卡片整张都在（和上半同一帧硬切进来，不缩放、不写透明度、不写 transform）——字永远是原样的。
  //   针走过时只加线：每张卡的上沿一道平针（.sx-est，--mist 虚线）跟着同一个前沿从卡的左沿缝到右沿（scaleX 0 → 1），组缎带照旧跟着缝；
  //   这几道平针最后 30% 的路上一起淡掉（和大字下那道同一个淡法），走完全部拿掉。缝线是连续的一道前沿（列和列首尾相接），不是一列一列出现。
  const HANG = 120;
  function cardsIn(base) {
    if (!FX.on || !silk() || lvl() !== 'full') return;              // lite 跟着页面淡入、off 瞬时（和经典 sceneCardsIn 同一规则）
    const d = D(), e = ST.el, G = MO.G, cards = [...e.lg.querySelectorAll('.lg-card')]; if (!cards.length) return;
    MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('play');
    FX.n.entry++;
    const grps = [...e.lg.querySelectorAll('.lg-grp')], wr = e.wave.getBoundingClientRect(), ww = Math.max(1, ST.waveW || wr.width);
    const gx = grps.map(g => { const r = g.getBoundingClientRect(); return [g, r.left + 12, Math.max(1, r.width - 20)]; });
    const cr = cards.map(c => { const r = c.getBoundingClientRect(); return [r.left, Math.max(1, r.width)]; });
    // 下半屏前沿的范围：最左那段缎带 / 那张卡的左沿 → 最后一张卡的上沿缝完和最后一段缎带缝完里更远的那个
    const L = Math.min(...cr.map(([x]) => x), ...gx.map(([, x0]) => x0)), R = Math.max(...cr.map(([x, w]) => x + w), ...gx.map(([, x0, w]) => x0 + w));
    const nodes = [], nd = needle(e.wave); nodes.push(nd);
    const sts = cards.map(c => { const n = mk('sx-est', c); tf(n, 'scaleX(0)'); nodes.push(n); return n; });
    const th = titleThread(nodes), tr = th ? [parseFloat(th.style.left) + e.st.getBoundingClientRect().left, Math.max(1, parseFloat(th.style.width))] : null;
    const playingNow = !!(ST.last && ST.last.playing);
    const at = k => {
      const bx = L + k * (R - L), nx = wr.left + k * ww;                // 下半屏的前沿 / 针（波形上）在页面里的 x
      gx.forEach(([g, x0, w]) => { const q = Math.max(0, Math.min(1, (bx - x0) / w)); if (q >= 1) g.style.removeProperty('--sx-rb'); else g.style.setProperty('--sx-rb', `${q.toFixed(4)} 1`); });
      const fo = .9 * Math.max(0, Math.min(1, (1 - k) / .3));          // 卡上沿的平针：跟着前沿缝过去，最后 30% 的路上一起淡掉
      sts.forEach((n, i) => { const q = Math.max(0, Math.min(1, (bx - cr[i][0]) / cr[i][1])); tf(n, `scaleX(${q.toFixed(4)})`); op(n, q > 0 ? fo : 0); });
      if (th) { const q = Math.max(0, Math.min(1, (nx - tr[0]) / tr[1])); tf(th, `scaleX(${q.toFixed(4)})`); op(th, .9 * Math.max(0, Math.min(1, (1 - k) / .3))); }
      if (playingNow) { G.front = k >= 1 ? 1 : Math.min(1, k * (ww + 40) / ww); if (k >= 1) G.base = 1; STAGE.repaint(); }
    };
    const segs = [{t: 0, d: 0, fn: () => {                             // 第 0 帧就是起始态（不闪终态）：卡片整张都在（pr6h），上沿平针 0、缎带 0、丝带是平线
        gx.forEach(([g]) => g.style.setProperty('--sx-rb', '0 1'));
        if (playingNow) { G.ghost = null; G.dim = 1; G.base = 0; G.front = 0; STAGE.repaint(); }
      }},
      {t: base, d: d.slow, e: E.sew, fn: (k, r) => {
        const bob = -3.5 * Math.abs(Math.sin(r * Math.PI * 7)), ang = -12 * Math.cos(r * Math.PI * 7);
        op(nd, k >= 1 ? 0 : Math.min(1, r * 8, (1 - k) / .2)); tf(nd, `translate(${(k * ww).toFixed(1)}px,${bob.toFixed(2)}px) rotate(${ang.toFixed(1)}deg)`);
        at(k);
      }}];
    MO.TL('entry', segs, {nodes, onEnd: () => {
      gx.forEach(([g]) => g.style.removeProperty('--sx-rb'));
      if (playingNow) gClear();
    }});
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
