// round9 PR-6：配乐屏「丝绸」外观的动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。
//   1. 换场景（§5.1）：大字、歌名行、眉标压暗到 .3（--d-instant），旧丝带跟着暗到淡影（MO.G.dim → .6）→ 同一帧整份提交（stage.js STAGE.release；旗、波形、字一起换）→ 提亮（--d-fast，PM 裁定 ②：落定 ≤ 200ms）；
//      提交那一帧：针从波形左端起，--d-base（≤ 300ms）--ease-sew 领着新丝带长出来、经过的地方把旧丝带的淡影收掉（MO.G.ghost），再淡出（--d-exit-bar）；
//      大字下面一道平针 scaleX 缝过去（--d-fast）再淡出（--d-fold）；新旗从 .6 提亮、同一帧抬起 8px（--d-pop --ease-pop）——屏上任何一帧只有一面旗；
//      两侧幕布最里那条褶线 translateX 收一下再放（8px，--d-cloth --ease-in-out，只动 transform）。（pr6b，评审 landing-pr6-motion）
//   2. 同场景换歌：歌名行压暗 → 换字 → 上移 6px 提亮（--d-fast）；波形同 1 由针缝出来；已播放的那段（播放头、填充、播放键进度环）在 --d-base 内退回新位置。
//   3. 节拍（A11）：播放头线结的光跟 --beat（透明度 .85 → 1 + 放大 ≤ 4%，CSS 读，index.html 那一个 rAF 写在 .st-ph 上）+ 刚缝好的那段丝带亮一下（music.js BEAT_A ≤ .15）；丝带振幅跟 --energy。
//   4. 按下（A13 / B2，功能表 C3 试听）：舞台按钮 = 沉 1px、缩到 .97（--d-instant）；卡片（名字或试听钮）= 整面旗下沉 2px + 旗顶一道平针（.sx-pin），
//      试听钮松手后线留着等换场景接走（≤ --d-hold）；落点针眼凹点 .4 → 1.3 淡出（--d-fast）；松手 --d-fast 回位。
//   5. 回到配乐页（C10，§5.8 的旗子那一段）：一根针沿组缎带走过下半屏（--d-enter --ease-sew），缎带跟着缝出来，针走过的卡片被挂上（下落 12px + 淡入）。
//   6. 开始放歌 / 继续（§3 A2 打结、A2b 起线，PR-6 加）：线结弹到位（--sx-k scale）、平线鼓成丝带（MO.G.base）、新出现的歌名行 / 眉标 .3 → 1，全在 --d-fast 里落定。
// 档位只问 MO.level()：full = 全部；lite = 只有透明度（压暗 → 换字 → 提亮 ≤ --d-lite，新旗 .6 → 1 --d-lite，按下透明度轻闪），没有针、淡影、平针、幕布、位移，波形在提交那一帧直接换，
// 卡片进场跟着页面淡入（和经典同一规则）；off = 全部瞬时（不压暗、不排时间轴，提交照旧立刻写）。
// 全部挂在共享时钟上（MO.TL：冻结时钟 __moManual / __moAdv 能逐帧推；首帧在事件里同步写出）；只写 transform / opacity（丝带门控 MO.G 由已有的那一个 rAF 读）。
// 走完全部清回静态（行内样式清空、节点删掉、门控复位）：最后一帧和静态逐像素一致。
// 总开关 ON：改成 false（或整个文件拿掉）= 退回静态换字（stage.js 不压暗、立刻提交；music.js 的门控恒为 1）。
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
  const KINDS = ['scene', 'song', 'play', 'entry', 'press', 'eye', 'release', 'pin'];
  const finishAll = () => { for (const k of KINDS) MO.TL.finish(k); };
  const FX = W.SILKFX = {on: true, n: {scene: 0, song: 0, play: 0, press: 0, entry: 0}};   // 测试读：各类动效播了几次；on = false 时一律静态换字（测试 / 总开关对照）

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
  function stitchSegs(segs, nodes, t0) {
    const e = ST.el, d = D(), G = MO.G, nd = needle(e.wave); nodes.push(nd);
    segs.push(
      {t: t0, d: d.base, e: E.sew, fn: (k, r) => {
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

  // ---------- 1. 换场景 ----------
  // pr6b（评审 landing-pr6-motion）：屏上任何一帧只有一面「正在放」的旗（旧旗在压暗里照常亮着，提交那一帧换成新旗，新旗从 .6 起、同一帧抬起 8px——不再交叉淡化、也不晚 80ms）；
  // 旧丝带不塌成平线：跟着字一起暗到淡影（.6），提交后针从左端缝出新丝带、经过的地方把淡影收掉（--d-base，≤ 300ms）；大字下面缝一道平针；
  // 点卡片试听时按下那一针留下的线（.sx-pin）在这里交给新旗、跟着提亮淡掉
  function sceneFx(p) {
    const e = ST.el, full = lvl() === 'full', d = D(), G = MO.G;
    MO.TL.finish('song'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.scene++;
    stW = e.st.clientWidth;
    const tx = [e.name, e.song, e.eb];
    const oldC = (e.cards[p.playing] || {}).c || null;
    let newC = null, th = null, pin = null, sewIn = () => {};
    const nodes = [];
    const hi = (c, v) => { if (c) c.style.setProperty('--sx-hi', v.toFixed(3)); };
    const rel = () => {
      if (full) ghostOn();
      STAGE.release();
      const m = ST.last;
      newC = (m && m.playing && (e.cards[m.playing] || {}).c) || null;
      if (newC === oldC) newC = null;                                    // 压暗期间又换回原来的场景：旗不交接
      if (oldC && oldC.dataset.state === 'playing') { flagClear(oldC); oldC.style.removeProperty('--sx-hi'); }   // （旧旗还在：拆了一半的线放回去）
      hi(newC, .6);
      if (full) { if (newC) MO.TL.finish('release'); sewIn = flagIn(newC, nodes); }   // 按下的那张回位直接到终态，抬起 / 缝旗只有这一个写者
      pin = takePin(newC); if (pin) nodes.push(pin);
      if (full) th = titleThread(nodes);
    };
    const segs = [
      {t: 0, d: d.instant, e: E.out, fn: k => {                                                                      // 压暗（最暗 .3，不到 0）；旧丝带跟着暗到淡影
        tx.forEach(n => op(n, 1 - .7 * k));
        if (full) { G.dim = 1 - (1 - GA()) * k; STAGE.repaint(); }
      }},
      // 旧旗拆线（full：旗面往右抽走；lite：透明度 1 → .6），提交那一帧正好收完
      {t: 0, d: d.instant, e: E.lin, fn: k => { if (full) flagOut(oldC, k); else hi(oldC, 1 - .4 * k); }},
      {t: d.instant, d: 0, fn: rel},                                                                                  // 同一帧整份提交（旗、波形、字一起换）
      // 提亮：--d-fast（PM 裁定 ②：落定 ≤ 200ms）；新旗 .6 → 1 同长
      {t: d.instant, d: full ? d.fast : d.lite, e: full ? E.out : E.lin, fn: k => { tx.forEach(n => op(n, .3 + .7 * k)); hi(newC, .6 + .4 * k); }},
    ];
    let folds = [];
    if (full) {
      folds = [...e.st.querySelectorAll('.sk-cur .sk-l1')];
      segs.push(
        {t: 0, d: d.cloth, e: E.inOut, fn: k => { const v = (Math.sin(Math.PI * k) * foldAmp(8)).toFixed(2); folds.forEach(f => f.setAttribute('transform', `translate(${v} 0)`)); }},
        {t: d.instant, d: d.pop, e: E.pop, fn: k => tf(newC, k >= 1 ? '' : `translateY(${(8 * (1 - k)).toFixed(2)}px)`)},   // 新旗在提交那一帧抬起（自己的动作，不另加延迟）
        {t: d.instant, d: d.fast, e: E.out, fn: k => sewIn(k)},                                                                 // 新旗跟着针缝上
        {t: d.instant, d: d.fast, e: E.out, fn: k => { if (th) { op(th, .9); tf(th, k >= 1 ? 'scaleX(1)' : `scaleX(${k.toFixed(4)})`); } if (pin) op(pin, .9 * (1 - k)); }},
        {t: d.instant + d.fast, d: d.fold, e: E.out, fn: k => op(th, .9 * (1 - k))});
      stitchSegs(segs, nodes, d.instant);
    }
    MO.TL('scene', segs, {nodes, onEnd: () => {
      tx.forEach(n => op(n, ''));
      folds.forEach(f => f.removeAttribute('transform'));
      for (const c of [oldC, newC]) if (c) { c.style.removeProperty('--sx-hi'); flagClear(c); }
      tf(newC, '');
      if (full) gClear();
    }});
  }

  // ---------- 2. 同场景换歌 ----------
  // pr6b：歌名行压暗 → 换字 → 上移 6px 提亮（--d-fast，原来 --d-enter：落定 ≈ 330ms，PM 要 ≤ 200ms）；波形和换场景一样由针缝出来（淡影 + --d-base）。
  // pr6c（评审 landing-pr6b-motion 必修 1：提交那一帧标题已是新歌，播放头还在 0:30、卡片「还剩 2:50」，之后进度倒着走回 0:00，和从左往右缝的新波形方向相反）：
  //   已播放的那段（播放头、填充、播放键进度环、时间读数、卡片「还剩」）不再从旧位置「退回」——和标题同一次提交（stage.js commit 的 progress 'text' + 'place'）
  //   直接写成新歌的位置，之后只跟着播放往前走。压暗期间（提交还欠着）进度停在旧的那一套上，和旧标题一起（屏上只有一套数据）
  function songFx() {
    const e = ST.el, full = lvl() === 'full', d = D(), t = e.song, G = MO.G;
    MO.TL.finish('scene'); MO.TL.finish('entry'); MO.TL.finish('play');   // 都写歌名行的透明度：先把换场景 / 起线跳到终态
    FX.n.song++;
    const nodes = [];
    const segs = [
      {t: 0, d: d.instant, e: E.out, fn: k => { op(t, 1 - .7 * k); if (full) { G.dim = 1 - (1 - GA()) * k; STAGE.repaint(); } }},
      {t: d.instant, d: 0, fn: () => { if (full) ghostOn(); STAGE.release(); }},
    ];
    if (full) {
      segs.push(
        {t: d.instant, d: d.fast, e: E.out, fn: k => { op(t, .3 + .7 * k); tf(t, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`); }});   // 新字上移 6px 提亮
      stitchSegs(segs, nodes, d.instant);
    } else segs.push({t: d.instant, d: d.lite, fn: k => op(t, .3 + .7 * k)});
    MO.TL('song', segs, {nodes, onEnd: () => { op(t, ''); tf(t, ''); if (full) gClear(); }});
  }

  // 提交前的判定（stage.js commit 调）：要压暗就开时间轴并返回 true（这次提交欠着，等时间轴里的 release）
  STAGE.fx.hold = (m, p) => {
    if (!FX.on || !silk() || lvl() === 'off' || !shown()) return false;
    if (p.playing && m.playing && p.playing !== m.playing) { sceneFx(p); return true; }
    if (p.playing && m.playing === p.playing && p.track && m.track && p.track !== m.track) { songFx(); return true; }
    return false;
  };

  // ---------- 6. 开始放歌（没在放 → 放）/ 继续（暂停 → 放）：起线 / 打结（MOTION-DESIGN §3 A2、A2b，§5.3） ----------
  // 起线（A2b，2026-12-30 PM：「没在放 → 按播放」原来没有动效）：没在放时波形是一根平的线；放起来 = 线结拉紧、线从这根线上鼓成丝带。
  //   0–140（--d-fast）：播放头线结 .6 → 1 弹到位（--ease-pop，只写线结 / 光两个伪元素的 scale，经 --sx-k；播放头位置照旧是 progress 写的 translate）；
  //   同一段：丝带门控 MO.G.base 0 → 1（--ease-out，平线鼓成丝带，不走针：针领线要 --d-enter，放不进 200ms）；歌名行（刚出现）上移 6px、.3 → 1；
  //   眉标（「没在放」→「正在播放」原地换字）.3 → 1；「正在放」那张卡的垂旗 .6 → 1（--sx-hi，只改伪元素透明度）。换了场景（没在放时停在别的场景）大字也 .3 → 1。
  //   不压暗、不欠提交：数据到了同一帧整份提交，新字从 .3 起（旧的一份那一帧已经不在，§2 第 11 条），时间轴 --d-fast（首帧规则 lead 一帧：输入 → 走完 ≈ 123ms，透明度 ≥ .99 ≈ 67ms）。
  //   按下那一下的反馈（A13 扎一针）在 pointerdown 当帧已经出了；这段跟着后端确认（轮询）来。
  // 打结（A2，继续）：线结 .75 → 1 弹回（--d-fast --ease-pop）+ 眉标（「已暂停」→「正在播放」）.3 → 1。暂停时进度环上没有剪口（A1 剪线是 M-2，不在这个 PR），所以只有线结这一下。
  // lite：只有透明度（眉标 / 歌名行 / 大字 .3 → 1、垂旗 .6 → 1，--d-lite 匀速），没有 scale / 位移 / 门控；off：瞬时（不排时间轴）。
  // 中途再按（暂停 / 停止）：下一次提交时直接跳终态；同类再来一次 = 先 finish 再从头。
  function playFx(start, m, p) {
    const e = ST.el, full = lvl() === 'full', d = D(), G = MO.G;
    MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('entry');
    FX.n.play++;
    const tx = start ? [e.eb, e.song].concat(p.scene !== m.scene ? [e.name] : []) : [e.eb];
    const newC = start ? (e.cards[m.playing] || {}).c || null : null;
    const k0 = start ? .6 : .75, nodes = [];
    const sewIn = full && newC ? flagIn(newC, nodes) : () => {};                                       // pr6c：新旗跟着针缝上（同换场景）
    const segs = [{t: 0, d: full ? d.fast : d.lite, e: full ? E.out : E.lin, fn: k => { tx.forEach(n => op(n, .3 + .7 * k)); if (newC) newC.style.setProperty('--sx-hi', (.6 + .4 * k).toFixed(3)); }}];   // 旗从 .6 起（pr6b：和换场景同一条，第一帧就算「亮着」）
    if (full) {
      segs.push({t: 0, d: d.fast, e: E.pop, fn: k => e.ph.style.setProperty('--sx-k', (k0 + (1 - k0) * k).toFixed(3))},
        {t: 0, d: d.fast, e: E.out, fn: k => sewIn(k)});
      if (start) segs.push({t: 0, d: d.fast, e: E.out, fn: k => {
        tf(e.song, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`);
        G.base = Math.min(1, k); G.front = k >= 1 ? 1 : -1; STAGE.repaint();
      }});
    }
    MO.TL('play', segs, {nodes, onEnd: () => {
      tx.forEach(n => op(n, '')); tf(e.song, '');
      e.ph.style.removeProperty('--sx-k');
      if (newC) { newC.style.removeProperty('--sx-hi'); flagClear(newC); }
      if (full && start) { G.base = 1; G.front = 1; STAGE.repaint(); }
    }});
  }
  // 提交之后（stage.js commit 末尾调，压暗欠着的那次在 release 里提交时也调）：判断是不是「开始放 / 继续」
  STAGE.fx.commit = (m, p) => {
    if (!p || !m) return;
    const on = FX.on && silk() && lvl() !== 'off' && shown();
    const go = !!m.playing && !m.paused;
    if (on && go && !p.playing) return playFx(true, m, p);
    if (on && go && p.playing === m.playing && p.paused) return playFx(false, m, p);
    if (MO.TL.live('play') && !go) MO.TL.finish('play');          // 起线 / 打结中途又暂停、停了：直接终态（暂停本身这一版瞬时）
  };

  // 中途再操作（LANDING-PLAN §5.1「切换中途再点，就先把挂起的提交做完再判断」）：舞台 / 卡片上任何按下或按键，压暗还没走完就先跳到终态
  const flush = () => { if (STAGE.holding()) { MO.TL.finish('scene'); MO.TL.finish('song'); STAGE.release(); } };
  addEventListener('keydown', ev => { if (ST.el && ST.el.root.contains(ev.target)) flush(); }, true);

  // ---------- 4. 按下：扎一针 ----------
  // pr6b（评审硬问题 1「点击后 0–117ms 没有任何反馈，被点的行也没有按下态」）：按在卡片上（名字或试听钮）= 整面旗被针挑住；松手 --d-fast 回位。
  //   按的是试听钮（会换场景）：线留在旗顶（静止，不是循环）等后端——换场景提交那一帧交给新旗、跟着提亮淡掉；--d-hold 内没换成就 --d-exit-bar 淡掉。
  // pr6c（评审 landing-pr6b-motion 必修 3：按下只出一条细虚线、卡片不下沉；播放键、换一首 0–133ms 没变化）：按下那一帧就沉到底，不再在 --d-instant 里慢慢沉
  //   （首帧只有 40% = 0.8px，1440 下看不出）——
  //   卡片 = 整面布被针压下去：下沉 3px、缩到 .98（transform，当帧写满），布面一块 --stage-hi 压痕（.sx-pat，.9），旗顶那道平针（3px 亮青）从落点往两边 .5 → 1（--d-instant）；
  //   舞台按钮 = 线结被按下去：沉 1px、缩到 .92（播放键）/ .95（换一首等），外面一圈 --stage-hi 平针（.sx-ring）当帧就在；
  //   两种都有落点的针眼凹点 .4 → 1.3 淡出（--d-fast）。松手：transform --d-fast 回位，压痕 / 平针圈 --d-fast 淡掉。这些都在后端回话之前（不等轮询）。
  const PRESS = '.st-pp,.st-sw,.st-pb,.st-eb,.st-retry,.lg-act,.lg-name';
  let down = null, PIN = null;
  function dropPin() { if (PIN) MO.TL.finish('pin'); }
  // 换场景提交时调：线在新旗上 = 交给换场景的时间轴（返回节点）；在别的卡上 = 直接收掉
  function takePin(c) {
    const P = PIN; if (!P) return null;
    if (!c || P.c !== c || !c.contains(P.n)) { dropPin(); return null; }
    P.taken = true; MO.TL.finish('pin'); return P.n;
  }
  const mk = (cls, host) => { const n = document.createElement('i'); n.className = cls; n.setAttribute('aria-hidden', 'true'); n.style.opacity = '0'; host.append(n); return n; };
  function press(b, ev) {
    const L = lvl(), d = D(); if (L === 'off') return;
    FX.n.press++;
    const card = b.closest('.lg-card'), tg = card || b;
    if (down && down.tg !== tg) unpress();
    dropPin();
    if (L === 'lite') { MO.TL('press', [{t: 0, d: d.instant, fn: k => op(tg, 1 - .25 * Math.sin(Math.PI * k))}], {onEnd: () => op(tg, '')}); down = null; return; }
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
    down = {tg, put, v: 1, pin, pat, ring, card, act: b.classList.contains('lg-act')};
    put(1); op(pat, .9); op(ring, .9);                                                               // 当帧沉到底、压痕 / 平针圈就在
    MO.TL('press', [{t: 0, d: d.instant, e: E.out, fn: k => { if (pin) { op(pin, 1); tf(pin, `scaleX(${(.5 + .5 * k).toFixed(4)})`); } }}]);
    const eye = document.createElement('i'); eye.className = 'sx-eye'; eye.style.left = cx + 'px'; eye.style.top = cy + 'px'; document.body.append(eye);
    MO.TL('eye', [{t: 0, d: d.fast, e: E.out, fn: k => { tf(eye, `scale(${(.4 + .9 * k).toFixed(3)})`); op(eye, .9 * (1 - k)); }}], {nodes: [eye]});
  }
  function unpress() {
    const x = down; down = null; if (!x) return;
    MO.TL.finish('press');
    if (x.pin) {
      const n = x.pin, c = x.card, wait = x.act && !['playing', 'empty'].includes(c.dataset.state);   // 试听钮：等换场景接线
      const P = PIN = {n, c, taken: false}, d = D();
      MO.TL('pin', [{t: wait ? d.hold : 0, d: wait ? d.exitBar : d.fast, e: E.out, fn: k => { if (!P.taken) op(n, 1 - k); }}],
        {lead: 0, onEnd: () => { if (!P.taken) n.remove(); if (PIN === P) PIN = null; }});
    }
    const marks = [x.pat, x.ring].filter(Boolean);
    if (lvl() !== 'full') { x.put(0); x.tg.style.transformOrigin = ''; marks.forEach(n => n.remove()); return; }
    const v0 = x.v || 1;
    MO.TL('release', [{t: 0, d: D().fast, e: E.out, fn: k => { x.put(v0 * (1 - k)); marks.forEach(n => op(n, .9 * (1 - k))); }}],
      {lead: 0, nodes: marks, onEnd: () => { x.put(0); x.tg.style.transformOrigin = ''; }});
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
