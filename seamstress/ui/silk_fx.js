// round9 PR-6：配乐屏「丝绸」外观的动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。
//   0. 等回话（pr6d；pr6e 收窄）：会换数据的按下（试听钮 / 换一首 / 播放键）在 pointerdown 那一帧起，只在被点的那张卡 / 那个按钮上等：按下留下的压痕 / 平针 / 平针圈
//      松手后不撤、收紧着等；舞台上的字、丝带、旧旗都不动（pr6e：不再整台压暗）。数据一到（轮询处理的那一个任务里）同一帧整份提交——不再欠着提交。
//   1. 换场景（§5.1）：数据到的那一帧整份提交（旗、波形、字一起换）→ 字的交接见 7.（pr6g；PM 裁定 ②：落定 ≤ 200ms）；
//      针从波形左端起，--d-base（≤ 300ms）--ease-sew 领着新丝带提亮（pr6j：丝带一直满亮满高，形状 --d-fast 从旧变新；pr6k：不再描新形状的预告轮廓，屏上只有变形中的这一条；MO.G.lo / x），再淡出（--d-exit-bar）；
//      大字下面一道平针 scaleX 缝过去（--d-fast）再淡出（--d-fold）；旧旗在提交那一帧整面收掉（pr6e：提交前一点不动），新旗跟着针往右缝出来、同一帧抬起 8px（--d-pop --ease-pop）——
//      任何一帧最多一面旗看得见；两侧幕布最里那条褶线 translateX 收一下再放（8px，--d-cloth --ease-in-out，只动 transform）。
//   2. 同场景换歌：数据到的那一帧换字（pr6i：硬切，不上移、不提亮）；波形同 1 由针缝出来；已播放的那段和标题同一次提交直接写成新歌的位置（pr6c）。
//   3. 节拍（A11）：播放头线结的光跟 --beat（透明度 .85 → 1 + 放大 ≤ 4%，CSS 读，index.html 那一个 rAF 写在 .st-ph 上）+ 线结前那段丝带亮一下
//      （music.js BEAT_A ≤ .15；pr6d：线结后 24px 起、前 300px，前 35% 满亮）；丝带振幅跟 --energy。
//   4. 按下（A13 / B2，功能表 C3 试听）：舞台按钮 = 当帧沉 1px、缩到 .92 / .95 + 平针圈；卡片（名字或试听钮）= 当帧下沉 3px、.98 + 压痕 + 旗顶平针（.sx-pin）；
//      落点针眼凹点 .4 → 1.3 淡出（--d-fast）；松手 --d-fast 回位（会换数据的按下：标记留给 0. 等回话，数据到了交给新状态）。
//      pr6f：沉得更深（卡片 4px + .97，播放键 2px + .90，其余 2px + .93）+ 同一帧「针扎」亮闪（亮边 .sx-flash + 亮针眼，--d-fast 内 1 → 0；lite 只有亮边透明度）。
//   5. 回到配乐页（C10，§5.8 的旗子那一段）：上下两半一起硬切 + 一根针沿波形走一趟（--d-slow --ease-sew，pr6f）：丝带、大字下的平针、组缎带、卡片上沿的平针都跟着同一个前沿；
//      pr6h：卡片按键那一帧就整张在（不缩放、不写 transform / 透明度），针走过只加线（.sx-est），不再一列一列展开。pr6i：已有的丝带不清空重扫，针只从上面走过。
//   4b. pr6h：会换数据的按下，按下态（沉着 + 亮边留在 .5）一直留到提交 / 等待态接手，提交那一帧起 --d-fast 交给新状态（不再松手就回位、亮边 --d-fast 收到 0 → 提交前空一帧）。
//   6. 开始放歌 / 继续（§3 A2 打结、A2b 起线）：起线 = 针把平线缝成丝带（--d-base），新旗跟着针缝上，线结弹到位（--sx-k）；pr6e：新出现的字 / 字形 / 旗在提交帧直接全亮（不淡入），pr6i：歌名行也不上移。
//      打结 = 线结 .75 → 1。pr6f：丝绸里继续和开始放歌一样等后端回话才翻（FX.replyFirst，index.html stopMusic），字形和状态同一帧换。
//   7. 标题区换字（pr6i，PM 12-31 终裁 1；替换 pr6g 的淡影交叉）：字一律在数据帧硬切——旧字一帧没了、新字同一帧满亮在终位（字号变了也这一帧到位），
//      任何一帧新旧字不同在、不滑不缩（眉标整条一起硬切）。「一帧 ≤ .35」只管图形。
//   7b.（titleslide，PM 01-02）：full + 换场景时大字多一个 translateX（−offset → 0，--d-fast --ease-out，offset 按字高算、夹在幕线以内，夹过以后 < max(0.15H, 30px) 就不平移），字本身照旧在数据帧硬切。
//   8. 继续等回话超过 300ms（pr6g，PM 12-31 A）：被按的播放键上出等待态（平针圈 + 沿圈缝的针），失败 = 收掉 + 错误提示、照旧暂停。
// 档位只问 MO.level()：full = 全部；lite = 只有透明度（换字硬切，旧旗提交那一帧没了、新旗 .5 → 1，按下透明度轻闪；起线提交帧直接是终态），没有针、淡影、平针、幕布、位移，波形在提交那一帧直接换，
// 卡片进场跟着页面先退完再进（和经典同一规则以外只多了「不叠影」）；off = 全部瞬时（不压暗、不排时间轴，提交照旧立刻写）。
// 全部挂在共享时钟上（MO.TL：冻结时钟 __moManual / __moAdv 能逐帧推；首帧在事件里同步写出）；只写 transform / opacity（丝带门控 MO.G 由已有的那一个 rAF 读）。
// 走完全部清回静态（行内样式清空、节点删掉、门控复位）：最后一帧和静态逐像素一致。
// 总开关 ON：改成 false（或整个文件拿掉）= 退回静态换字（立刻提交、不压暗；music.js 的门控恒为 1）。
'use strict';
{
const ON = true;
// 大字平移进场的总开关（titleslide，PM 01-02）：false = 换场景时大字和 origin/main 一样数据帧硬切（测试 test_silk_title_slide 把它改成 false 对照）
const TITLE_SLIDE = true;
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
  const KINDS = ['pend', 'scene', 'song', 'play', 'entry', 'press', 'eye', 'flash', 'release', 'wait', 'waitEnd'];
  const finishAll = () => { for (const k of KINDS) MO.TL.finish(k); };
  const FX = W.SILKFX = {on: true, n: {scene: 0, song: 0, play: 0, press: 0, entry: 0, pend: 0, swap: 0}};   // 测试读：各类动效播了几次；on = false 时一律静态换字（测试 / 总开关对照）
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

  // 针走一趟（换场景 / 换歌共用，pr6b）：提交那一帧从波形左端起针，--d-base（≤ 300ms，评审硬问题 4）--ease-sew 领着新丝带提亮，pr6j：丝带一直满亮满高（形状 --d-fast 从旧变新，见 morphOn），针只管针后提亮（pr6l：走到右端起 --d-anticip 淡完，见下）；
  // 走完 --d-exit-bar 淡出。手缝：上下穿布 ±3.5px、±12°，5 个半针
  // pr6k（评审 landing-pr6j-motion 遗留 ④）：换场景 / 换歌（G.lo）针后那段提亮的透明度乘 G.hl，淡到静止亮度（不在走完那一帧一步掉回去）。
  // pr6l（评审 landing-pr6k-motion song ①，第三轮：针 / 亮头走到右端以后还挂到 467–483ms——--ease-sew 收尾针几乎不动、再 --d-exit-bar --ease-exit 慢慢淡）：
  //   换场景 / 换歌时针照旧 --d-base --ease-sew 走，但走到右端（x ≥ 波形宽）那一刻起只留 --d-anticip（60ms）：针和亮头匀速淡到 0，
  //   淡完那一帧门控复位、整段结束（不再等 --ease-sew 的尾巴、不再另起 --d-exit-bar）。到右端的时刻按 --ease-sew 反解（这趟开始时量一次波形宽）。
  //   一帧变化：亮头 .85 × (16.7 / 60) ≈ .24、针 ≈ .28（≤ .35）。起线（play，没有 G.lo）照旧。
  // pr6m（评审 landing-pr6l-motion song ①，4/5：亮头到右端「鼓成一团停两帧」——--ease-sew 收尾针几乎不动，亮头挤在右端原地淡）：
  //   换场景 / 换歌的针不再减速：前半段照旧 --ease-sew 起步（慢起、加速），加速到巡航速度 vc 起就匀速一直走，直到针后提亮整段（HEAD_LEN）冲出右边界、
  //   被画布裁掉；vc 按「整段 = --d-base」解出来（这趟开始时量一次波形宽；1440 宽 ≈ 7px/ms，一帧 ≈ 117px）。
  //   亮头在冲出去之前的最后 --d-exit-bar 里边走边淡：hl = (剩下的时间 / --d-exit-bar)²，一帧最多 ≈ .26（≤ .35），先快后慢，到右端时约 .03、再被裁掉——
  //   不停、不在右端原地淡。为什么不是满亮冲出去：亮头一帧走 ≈ 117px、整段 160px，满亮出界一帧就掉一大半（> .35，test_wave_never_flat 收尾 4 帧也会超）；
  //   平方（不是匀速）是为了收尾那几帧已经够暗：亮头压在丝带高的地方亮度能差三倍，匀速淡在 press 上收尾一帧会到 2.9（上限 2.5）。
  //   针在到右端之前的 --d-anticip 里淡完（一帧 ≈ .28）。亮头冲出去的那一帧门控复位、整段结束（数据帧 150ms 起 ≈ 367ms）。
  // titleslide（PM 01-02 批准的例外，SKILL「每帧 ≤ .35 的例外只有一种」）：亮头满亮冲出右边界——被画布边界裁掉属于位置变化，不受 ≤ .35 管；
  //   画布里面的亮度变化照旧受限：亮头的透明度（G.hl）整趟一直是 1，不在画布里面淡。上面「为什么不是满亮冲出去」那段作废（它担心的正是被裁掉的那一截）。
  //   门控复位那一帧，亮头按这一帧的时间已经整段（HEAD_LEN）在右沿外面（Dx = 波形宽 + HEAD_LEN），所以「没了」也是被裁掉，不是在画布里一步掉光。
  const HEAD_LEN = 160;                                                 // music.js 针后提亮那段的长度（160 CSS px）
  function cruise(es, base, S, Dx) {                                   // 沿 --ease-sew 路径（S × es(τ / base)）加速到 vc 后匀速走到 Dx，总长 = base：返回 {t1, x1, vc}
    const n = 240, xs = [], vs = [];
    for (let i = 0; i <= n; i++) xs.push(S * es(i / n));
    for (let i = 0; i < n; i++) vs.push((xs[i + 1] - xs[i]) * n / base);
    const at = vc => { const i = vs.findIndex(v => v >= vc), j = i < 0 ? n : i; return {t1: j * base / n, x1: xs[j], vc}; };
    const len = vc => { const a = at(vc); return a.t1 + Math.max(0, Dx - a.x1) / vc; };
    let lo = Dx / base, hi = Math.max(lo, ...vs);
    for (let k = 0; k < 30; k++) { const m = (lo + hi) / 2; if (len(m) > base) lo = m; else hi = m; }
    return at(hi);
  }
  function stitchSegs(segs, nodes, t0, ease) {
    const e = ST.el, d = D(), G = MO.G, nd = needle(e.wave), es = ease || E.sew; nodes.push(nd);
    const pos = k => { const ww = ST.waveW || 1, x = k * (ww + 40); return {ww, x}; };
    const bob = r => `${(-3.5 * Math.abs(Math.sin(r * Math.PI * 5.5))).toFixed(2)}px) rotate(${(-12 * Math.cos(r * Math.PI * 5.5)).toFixed(1)}deg)`;
    if (G.lo) {
      segs.push({t: t0, d: d.fast, e: E.sew, fn: k => { if (G.lo) { G.x = k; STAGE.repaint(); } }});   // pr6j：旧形状 → 新形状（--ease-sew 慢起，一帧 ≤ .35，见 morphOn）
      const ww = ST.waveW || 1, Dx = ww + HEAD_LEN, tail = d.exitBar, {t1, x1, vc} = cruise(es, d.base, ww + 40, Dx);
      const Tt = t1 + Math.max(0, Dx - x1) / vc, tr = x1 >= ww ? t1 : t1 + (ww - x1) / vc;   // Tt：亮头整段出右边界；tr：针到右端
      segs.push({t: t0, d: Tt, fn: (_, q) => {                          // 匀速时间轴：τ < t1 --ease-sew 起步，τ ≥ t1 匀速 vc（不减速）
        const tau = q * Tt, r = Math.min(1, tau / d.base), x = tau < t1 ? (ww + 40) * es(tau / d.base) : x1 + vc * (tau - t1);
        const cl = v => Math.max(0, Math.min(1, v));
        G.front = x / ww; G.hl = 1;
        if (q >= 1) { G.base = 1; G.front = 1; G.lo = 0; G.x = 1; G.hl = 1; G.ghost = null; }
        op(nd, q >= 1 ? 0 : cl((tr - tau) / tail)); tf(nd, `translate(${Math.min(ww, x).toFixed(1)}px,${bob(r)}`);
        STAGE.repaint();
      }});
      return;
    }
    segs.push(
      {t: t0, d: d.base, e: es, fn: (k, r) => {
        const {ww, x} = pos(k);
        G.front = k >= 1 ? 1 : x / ww;
        if (k >= 1) { G.base = 1; G.lo = 0; G.x = 1; G.hl = 1; G.ghost = null; }
        op(nd, 1); tf(nd, `translate(${Math.min(ww, x).toFixed(1)}px,${bob(r)}`);
        STAGE.repaint();
      }},
      {t: t0 + d.base, d: d.exitBar, e: E.exit, fn: k => op(nd, 1 - k)});
  }
  // 提交前：把这一帧的旧丝带拍下来（ghost），门控切到「针从左端起」。pr6j（评审 landing-pr6i-motion 第 1 条，5/5：数据帧波形塌成一条平线闪一帧）：
  //   丝带不再在针前面收成 0 高、也不再退成 .6 的淡影——一直是满亮、满高的一条，形状 --d-fast --ease-sew 从旧丝带变成新丝带（MO.G.x 0 → 1）；
  //   针照旧从左端走 --d-base，只负责针后那段提亮。
  // pr6k（评审 landing-pr6j-motion song，5/5 读成「第二条波形」）：pr6j 数据帧起另描的那道新形状 .3 轮廓拿掉——G.lo 只是「变形中」的开关（1），屏上任何一帧只有一条丝带
  // pr6o（PM 合并复审，变异 3：这里 G.x 初值 0 → 1 没有测试红）——初值画不到屏上，两个值等价：
  //   morphOn 只在 STAGE.fx.pre 里、lvl() === 'full' 时调；同一次同步的 STAGE.commit 里接着调 fx.commit（on 和 pre 同一组条件，提交不改其中任何一个）→ songFx / sceneFx，
  //   full 下两者都无条件 stitchSegs → MO.TL(...)，MO.TL 建好就同步跑第 1 步（t = LEAD 16.7ms ≥ 变形段的 t = 0），变形段 G.x = --ease-sew(16.7 / --d-fast)；
  //   然后 fx.commit 再 STAGE.repaint(true) 补画。中间读到初值的只有同一个任务里的 commit 自己那次 paint，被最后这次补画盖掉，浏览器不会把它呈现出来。
  //   写 0 只是语义（「变形的起点 = 旧形状」），提交帧画的是第 1 步的 x（test_wave_never_flat_after_data_frame 量提交帧 ≤ .35）
  const morphOn = gh => { const G = MO.G; G.ghost = gh; G.lo = 1; G.x = 0; G.hl = 1; G.base = 0; G.front = 0; G.dim = 1; };
  const gClear = () => { const G = MO.G; G.base = 1; G.front = 1; G.dim = 1; G.lo = 0; G.x = 1; G.hl = 1; G.ghost = null; G.swell = 1; STAGE.repaint(); };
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

  // ---------- 7b. 大字平移进场（titleslide，PM 01-02 裁定；原型 ui-alive/motion/title-proto/v2/，评审 title-proto-v2-motion.md 首选 0.30H） ----------
  // 只在 full + 换场景（sceneFx：按下换场景、系统自己换场景）；换歌、开始放 / 继续、lite / off 照旧数据帧硬切（§7 的合同不变）。
  //   字照旧在数据帧硬切（同一个节点、只有新字，不写透明度 / 遮罩 / 裁切），只多一个 transform：translateX 从 −offset 到 0，--d-fast --ease-out；
  //   时间轴原点比输入早一帧（MO.LEAD），这一段的 t 也往后挪一帧 = 数据帧正好画在 −offset（原型的 lead 0），之后每帧往回走，走完清掉行内 transform。
  //   大字下面那道平针（titleThread）不动：在平移开始之前按静止位置量好。
  // offset = min(SLIDE_K × H, 行框到幕线的余量 − SLIDE_GAP)；夹过以后 < max(SLIDE_MIN × H, SLIDE_MIN_PX) 就不平移（硬切）。
  //   SLIDE_MIN_PX = 30（PM 01-02 追加的下限）：0.15H 不到 30px 时按 30px 算（1440 日文夹到 26px = 硬切）；0.15H 比 30px 大时照旧以 0.15H 为准。
  //   H：大字自己的计算字体在 canvas 上量——有汉字 / 假名 / 谚文时取「口」的字面高（上 + 下），纯拉丁取大写 H 的高（cap height）；不用这串字自己的字墨高（「龙」的尾巴、g 的下伸会让位移跟着名字变）。
  //   余量：大字文字框（Range，同 test_silk_static 的量法）左沿到左边那条最里的幕线（.sk-l1，getScreenCTM 换成屏幕坐标）在文字框上下范围内最右那一点；
  //   SLIDE_GAP = 14 = 舞台内容「幕线 + 14px 留白」（index.html --stx / --sth）。720 档不画幕线：改量到舞台（.stg，overflow-x:clip）左沿。
  // 写在 sceneFx 的时间轴里：打断（再按一张卡 = pend 先 finish('scene')、换歌 / 离开配乐页 / 藏窗口）走同一条 finish，终态 = 清掉 transform。
  const SLIDE_K = .30, SLIDE_MIN = .15, SLIDE_MIN_PX = 30, SLIDE_GAP = 14;
  const CJK = /[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af]/;
  let faceC = null, faceK = '', faceV = 0, curK = '', curV = null;
  function faceH(n) {
    const cs = getComputedStyle(n), font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`, cjk = CJK.test(n.textContent), k = font + '|' + cjk;
    if (k !== faceK) {
      faceC = faceC || document.createElement('canvas').getContext('2d'); faceC.font = font;
      const m = faceC.measureText(cjk ? '\u53e3' : 'H');
      faceK = k; faceV = cjk ? m.actualBoundingBoxAscent + m.actualBoundingBoxDescent : m.actualBoundingBoxAscent;
    }
    return {H: faceV, cjk};
  }
  // 文字框上下范围内、左边那条最里的幕线最右的 x（屏幕坐标）；没有幕线（720 档 display:none）= null。按 CTM + 上下范围缓存（只在换场景时量）
  function curtainX(top, bottom) {
    const p = ST.el.st.querySelector(':scope > .sk-cur > g:not([transform]) > .sk-l1');
    if (!p || getComputedStyle(p).display === 'none') return null;
    const M = p.getScreenCTM(); if (!M) return null;
    const k = [M.a, M.b, M.c, M.d, M.e, M.f, top, bottom].map(v => Math.round(v * 100)).join();
    if (k === curK) return curV;
    let cx = null;
    for (let s = 0, L = p.getTotalLength(); s <= L; s += 2) {
      const q = p.getPointAtLength(s), x = M.a * q.x + M.c * q.y + M.e, y = M.b * q.x + M.d * q.y + M.f;
      if (y >= top - 1 && y <= bottom + 1 && (cx === null || x > cx)) cx = x;
    }
    curK = k; curV = cx;
    return cx;
  }
  // 纯函数（测试直接钉边界）：H、余量 → 位移（0 = 不平移）
  const slideOff = (H, margin) => { const o = Math.min(SLIDE_K * H, margin - SLIDE_GAP); return o >= Math.max(SLIDE_MIN * H, SLIDE_MIN_PX) ? o : 0; };
  FX.slideOff = slideOff;
  function titleSlide(segs) {
    const e = ST.el, n = e.name; FX.lastSlide = null;
    if (!TITLE_SLIDE || !n.textContent) return;
    const rg = document.createRange(); rg.selectNodeContents(n);
    const r = rg.getBoundingClientRect(); if (!(r.width > 0)) return;
    const {H, cjk} = faceH(n), cx = curtainX(r.top, r.bottom);
    const margin = cx !== null ? r.left - cx : r.left - e.st.getBoundingClientRect().left;
    const off = slideOff(H, margin);
    FX.lastSlide = {H: +H.toFixed(2), cjk, margin: +margin.toFixed(2), to: cx !== null ? 'curtain' : 'stage', off: +off.toFixed(2)};
    if (!off) return;
    FX.n.slide = (FX.n.slide || 0) + 1;
    const put = k => tf(n, k >= 1 ? '' : `translateX(${(-off * (1 - k)).toFixed(2)}px)`);
    put(0);                                                               // 数据帧 = −offset（不靠第一步恰好落在这一段的起点上）
    segs.push({t: MO.LEAD, d: D().fast, e: E.out, fn: put});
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
      {t: d.hold, d: d.exitBar, fn: k => { if (!P.taken && P.old) hi(P.old, OLD_HI + (1 - OLD_HI) * k); }},   // pr6k：降了一档的旧旗跟着回满（pr6l：匀速，一帧 ≈ .08）
    ], {onEnd: () => { if (PEND === P) PEND = null; if (!P.taken) { markNodes(P.marks).forEach(n => n.remove()); unhold(P); oldBack(P); } }});
    return P;
  }
  const unhold = P => { const H = P && P.hold; if (H) { P.hold = null; H.put(0); H.tg.style.transformOrigin = ''; } };
  // pr6k（评审 landing-pr6j-motion 遗留 ③，两轮 4/5：press 0–133ms 旧卡的实心旗和新卡按下的亮边同时在，两处都像「正在放」）：
  //   按下换场景的那张卡（pointerdown 那一帧，亮边出现的同一帧），正在放的旧旗降一档到 OLD_HI（只改透明度 --sx-hi：形状、位置、字都不动——
  //   pr6e 必修 2 管的「旧高亮往右缩、和字脱开」不会出现），一直留到提交：提交那一帧旧旗照旧整面收掉；--d-hold 没回话 = 跟着标记 --d-exit-bar 回满。
  //   一帧变化 1 → .65 = .35（图形的上限）。full / lite 一样（只有透明度）
  // pr6l（评审 landing-pr6k-motion ③，PM 同意的方向：.65 还是两张都像被选中）：降到 OLD_HI = .45，分两帧走（pointerdown 那一帧 OLD_MID = .725、下一帧 .45，
  //   一帧变化 .275 ≤ .35）；形状、位置不动，提交那一帧照旧整面收掉，没回话照旧回满
  const OLD_HI = .45, OLD_MID = (1 + OLD_HI) / 2;
  const oldBack = P => { if (P && P.old) { P.old.style.removeProperty('--sx-hi'); P.old = null; } };
  function dropPend() { if (PEND) MO.TL.finish('pend'); }
  // 数据到了（提交的那个任务里）：把等回话收下来（按下留下的标记）；没有 = null
  function takePend() { const P = PEND; if (!P) return null; P.taken = true; PEND = null; MO.TL.finish('pend'); oldBack(P); return P; }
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
  //   lite：旧旗同样在提交那一帧没了，新旗 .5 → 1（--d-lite，只有透明度）。pr6g：字（眉标 / 大字 / 歌名行）不在这里写，归 7. 换字（pr6i：数据帧硬切）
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
      titleSlide(segs);                                                  // 7b.：平针按静止位置量好以后才平移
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
      tf(newC, ''); tf(e.name, '');
      if (full) gClear();
    }});
  }

  // ---------- 2. 同场景换歌 ----------
  // pr6b：歌名行换字 → 上移 6px 提亮（--d-fast）；波形由针缝出来（淡影 + --d-base）。pr6c：已播放的那段和标题同一次提交直接写成新歌的位置（不倒走）。
  // pr6d：数据到的那一帧就提交。pr6e：按「换一首」不再先把歌名行 / 丝带压暗（等回话只在按钮上），pr6g：歌名行的字归 7. 换字，pr6i：这里只剩针（歌名行不再上移）
  function songFx() {
    const full = lvl() === 'full', d = D();
    MO.TL.finish('scene'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.song++;
    const P = takePend(), nodes = [], segs = [];
    handoff(P, segs, nodes, false);
    if (full) stitchSegs(segs, nodes, 0);                              // pr6i：歌名行不再上移（字在数据帧硬切，见 7.），只剩针缝丝带
    else segs.push({t: 0, d: d.lite, fn: () => {}});
    MO.TL('song', segs, {nodes, onEnd: () => { if (full) gClear(); }});
  }

  // ---------- 7. 标题区换字（pr6i，PM 12-31 终裁 1：字在数据帧硬切） ----------
  // 前情：pr6g 为了把提交帧标题区的一帧变化压到 ≤ .35，把旧字留成满亮的淡影（.sx-gh）、新字从 .3 提亮，眉标里没换字的段滑过去——
  //   评审 landing-pr6h-motion 5/5 读成新旧同屏 / 网页式叠化。
  // PM 终裁：「一帧 ≤ .35」只管图形（色块、丝带、卡片、亮度）；字一律在数据帧硬切——提交那一帧屏上只有新的一套字（大字、歌名行、眉标三段、说明），
  //   不留旧字的影子、不从低透明度提亮、不缩放、不位移（英文长场景名 fitTitle 缩字也在这一帧一步到位）。旧字和新字任何一帧不同在。
  //   眉标也整条硬切：pr6i 初版还让「字没换、只是居中挪了」的段滑过去，截图里换了字的「峡谷」已在新位置、没换字的「正在播放」还在旧位置附近，两段叠在一起；
  //   而三段的字都没换时排版不会挪——滑动没有能成立的情形，拿掉。
  // 这里只剩一件事：lite 档全局的颜色 / 透明度过渡（index.html :where(html[data-motion=lite]) *）会把「暂停中歌名的灰 → 白」这类按状态换的颜色
  //   按真实时间拖 150ms——提交时先在没有过渡下结算掉，字的颜色也是硬切。只在会换字的提交（STAGE.fx.pre 认出来的）上做。
  let SNAP = false;
  const units = () => { const e = ST.el; return [e.grp, e.kk, e.ord, e.name, e.song, e.msg]; };
  function swapFx() {
    const e = ST.el; if (!SNAP) return; SNAP = false;
    const sx = [];
    for (const n of units()) for (const x of [n, ...n.querySelectorAll('*')]) if (!x.style.getPropertyValue('transition')) { x.style.setProperty('transition', 'none', 'important'); sx.push(x); }
    if (sx.length) { void getComputedStyle(e.st).color; sx.forEach(x => { void getComputedStyle(x).color; x.style.removeProperty('transition'); }); }
    FX.n.swap = (FX.n.swap || 0) + 1;
  }

  // 提交前（stage.js commit 调）：认出「换场景 / 换歌」，并在提交改写画布之前把这一帧的旧丝带拍下来
  STAGE.fx.pre = (m, p) => {
    PRE = null;
    if (!FX.on || !silk() || lvl() === 'off' || !shown()) return;
    if (p.playing && m.playing && p.playing !== m.playing) PRE = 'scene';
    else if (p.playing && m.playing === p.playing && p.track && m.track && p.track !== m.track) PRE = 'song';
    if (PRE) MO.TL.finish('entry');                                   // 进场的针还在缝丝带：先到终态（它收尾时会把门控复位），再拍淡影
    // pr6o（PM 合并复审：上一次换歌 / 换场景的变形还在跑时又来一次）：先拍屏上正在画的那一条（变形到一半），再把上一趟收掉——
    //   原来上一趟要到 songFx / sceneFx 里 MO.TL('song') 才被 finish，它的终态把门控（lo / x / ghost）复位，第二次换歌就直接硬切成新形状
    if (PRE && lvl() === 'full') { const gh = W.MUSIC && MUSIC.ribbonSnap ? MUSIC.ribbonSnap() : null; MO.TL.finish('song'); MO.TL.finish('scene'); morphOn(gh); }
    // pr6i：换场景 / 换歌 / 开始放 / 继续——标题区的字要换：提交后在没有过渡下结算一次（见 7.，字连颜色一起硬切）
    if (PRE || (!p.playing && m.playing) || (p.playing && m.playing === p.playing && p.paused && !m.paused)) SNAP = true;
  };

  // ---------- 6. 开始放歌（没在放 → 放）/ 继续（暂停 → 放）：起线 / 打结（MOTION-DESIGN §3 A2、A2b，§5.3） ----------
  // 起线（A2b）：没在放时波形是一根平的线；放起来 = 一根针从左端起，把平线缝成丝带（和换场景同一根针、同一个 --d-base ≤ 300ms，针后的丝带鼓起来、前面还是平线）。
  // pr6e（评审 landing-pr6d-motion 必修 3：150–200ms 图标、副标题、卡片高亮半透明再淡入，4/5 要提交帧直接全亮）：
  //   数据到的那一帧，新出现的字（眉标、歌名行、时间标签、下一首、旗里的字）、播放键字形、旗的透明度都直接是 1（不再从 .25 淡入）；
  //   动的只有：丝带由针从左往右缝出来、新旗跟着针缝上（scale，透明度 1）、线结 .6 → 1 弹到位、歌名行上移 6px。lite = 提交那一帧直接是终态（没有可做的透明度过渡）。
  // 打结（A2，继续）：线结 .75 → 1 弹回（pr6g：眉标「暂停中 → 正在播放」、歌名行灰 → 白归 7. 换字；pr6i：数据帧硬切）。继续是乐观的（松手那一刻就提交）：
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
        G.lo = 0; G.ghost = null; G.dim = 1; G.base = 0; G.front = 0; STAGE.repaint();
        stitchSegs(segs, nodes, 0, E.lin);                               // 起线的针匀速走：整条丝带都是新长的（没有淡影可收），--ease-sew 中段一帧缝出 1/4 条
      } else if (W.MUSIC && MUSIC.waveWake) {
        // pr6h 继续：丝带在提交这一帧就开始鼓起——柱高先推到活的（waveWake），画出来的高度由 swell 从平静帧 --d-fast --ease-out 缓出（提交帧走 ~1/3，3–4 帧到 90%）
        //   丝带的逐帧画面在 index.html 那一个 rAF 里画，和共享时钟谁先跑不定：补画这一帧用当下的值，再把值推到下一帧的（rAF 先画也不会停一帧）
        MUSIC.waveWake(); G.swell = 0;
        segs.push({t: 0, d: d.fast, fn: (_, k) => { G.swell = k >= 1 ? 1 : E.out(k); STAGE.repaint(); if (k < 1) G.swell = E.out(Math.min(1, k + 1000 / 60 / d.fast)); }});
      }
    }
    MO.TL('play', segs, {nodes, onEnd: () => {
      e.ph.style.removeProperty('--sx-k');
      if (G.swell !== 1) { G.swell = 1; STAGE.repaint(); }
      if (newC) flagClear(newC);
      if (full && start) gClear();
    }});
  }
  // 提交之后（stage.js commit 末尾调）：换场景 / 换歌（提交前在 STAGE.fx.pre 认出来的）、开始放 / 继续
  STAGE.fx.commit = (m, p) => {
    const pre = PRE; PRE = null;
    if (!p || !m) { SNAP = false; return; }
    const on = FX.on && silk() && lvl() !== 'off' && shown();
    if (on) swapFx(); else SNAP = false;
    if (on && pre === 'scene') { sceneFx(p, m); if (MO.G.lo) STAGE.repaint(true); return; }   // pr6j：提交帧当场按门控画一帧（变形的起点 = 旧形状，见 morphOn）
    if (on && pre === 'song') { songFx(); if (MO.G.lo) STAGE.repaint(true); return; }
    const go = !!m.playing && !m.paused;
    if (on && go && !p.playing) return playFx(true, m, p);
    if (on && go && p.playing === m.playing && p.paused) return playFx(false, m, p);
    if (MO.TL.live('play') && !go) MO.TL.finish('play');          // 起线 / 打结中途又暂停、停了：直接终态（暂停本身这一版瞬时）
  };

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
  // pr6k 遗留 ③：按下换场景（等回话的 kind = 'scene'）那一帧，正在放的旧旗降一档（见 OLD_HI）
  function oldDim(P) {
    if (!P || P.kind !== 'scene' || !ST.last || !ST.last.playing) return;
    const c = (ST.el.cards[ST.last.playing] || {}).c; if (!c || c.dataset.state !== 'playing') return;
    P.old = c; hi(c, OLD_MID);
    MO.run(() => { if (P.old === c && !P.taken && PEND === P) hi(c, OLD_HI); return false; });   // 下一帧（共享时钟的下一拍）到 OLD_HI
  }
  // 针眼放开的起止（28px 的 .sx-eye 按 scale 放大）；按钮里文字（文本节点）的框，没有字 = null
  const EYE_MIN = .6, EYE_MAX = 1.6;
  function labelBox(b) {
    const rg = document.createRange(); rg.selectNodeContents(b);
    const q = [...rg.getClientRects()].filter(x => x.width > 0 && x.height > 0);
    const w = document.createTreeWalker(b, NodeFilter.SHOW_TEXT); let t = false; while (w.nextNode()) if (w.currentNode.data.trim()) { t = true; break; }
    return t && q.length ? {left: Math.min(...q.map(x => x.left))} : null;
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
      oldDim(P);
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
    oldDim(P);
    down = {tg, put, v: 1, pin, pat, ring, card, P};
    put(1); op(pat, .9); op(ring, .9);                                                               // 当帧沉到底、压痕 / 平针圈就在
    MO.TL('press', [{t: 0, d: d.instant, e: E.out, fn: k => { if (pin && !(P && P.taken)) { op(pin, 1); tf(pin, `scaleX(${(.5 + .5 * k).toFixed(4)})`); } }}]);
    // pr6f：针扎下去那一下——落点一颗亮针眼（白芯 + 十字线头）.6 → 1.6 放开同时 1 → 0 淡掉（透明度按 1 − t²：前两帧还是亮的，后段快收），被按的元素闪一道亮边（1 → 0、往外放 3%）；都在 --d-fast 内走完
    // pr6n（评审 landing-pr6m-motion song，累计三轮：17–83ms 按钮里的流光压住了「换一首」三个字）：舞台上带字的按钮，针眼不落在点的地方（点的多半是字），
    //   改扎在按钮起头那一端的平针圈上（竖直居中、圈的左沿；字离边近时再往左让，保证放到最大 EYE_MAX 时针眼的框也碰不到字框）。卡片 / 只有图标的按钮照旧扎在落点
    const lb = card ? null : labelBox(b), ex = lb ? Math.min(r.left - 5, lb.left - 2 - 14 * EYE_MAX) : cx, ey = lb ? r.top + r.height / 2 : cy;
    const eye = document.createElement('i'); eye.className = 'sx-eye'; eye.setAttribute('aria-hidden', 'true'); eye.style.left = ex + 'px'; eye.style.top = ey + 'px'; document.body.append(eye);
    op(eye, 1); tf(eye, `scale(${EYE_MIN})`); op(fl, 1);
    MO.TL('eye', [{t: 0, d: d.fast, e: E.out, fn: (k, r) => { tf(eye, `scale(${(EYE_MIN + (EYE_MAX - EYE_MIN) * k).toFixed(3)})`); op(eye, 1 - r * r); }}], {nodes: [eye], lead: 0});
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
    const d = D(), e = ST.el, cards = [...e.lg.querySelectorAll('.lg-card')]; if (!cards.length) return;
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
    const at = k => {
      const bx = L + k * (R - L), nx = wr.left + k * ww;                // 下半屏的前沿 / 针（波形上）在页面里的 x
      gx.forEach(([g, x0, w]) => { const q = Math.max(0, Math.min(1, (bx - x0) / w)); if (q >= 1) g.style.removeProperty('--sx-rb'); else g.style.setProperty('--sx-rb', `${q.toFixed(4)} 1`); });
      const fo = .9 * Math.max(0, Math.min(1, (1 - k) / .3));          // 卡上沿的平针：跟着前沿缝过去，最后 30% 的路上一起淡掉
      sts.forEach((n, i) => { const q = Math.max(0, Math.min(1, (bx - cr[i][0]) / cr[i][1])); tf(n, `scaleX(${q.toFixed(4)})`); op(n, q > 0 ? fo : 0); });
      if (th) { const q = Math.max(0, Math.min(1, (nx - tr[0]) / tr[1])); tf(th, `scaleX(${q.toFixed(4)})`); op(th, .9 * Math.max(0, Math.min(1, (1 - k) / .3))); }
    };
    // 第 0 帧就是起始态（不闪终态）：卡片整张都在（pr6h），上沿平针 0、缎带 0；pr6i（评审 landing-pr6h-motion 第 2 条，4/5）：丝带不再清成平线重扫——已有的波形 0ms 就在，针只是从上面走过
    const segs = [{t: 0, d: 0, fn: () => gx.forEach(([g]) => g.style.setProperty('--sx-rb', '0 1'))},
      {t: base, d: d.slow, e: E.sew, fn: (k, r) => {
        const bob = -3.5 * Math.abs(Math.sin(r * Math.PI * 7)), ang = -12 * Math.cos(r * Math.PI * 7);
        op(nd, k >= 1 ? 0 : Math.min(1, r * 8, (1 - k) / .2)); tf(nd, `translate(${(k * ww).toFixed(1)}px,${bob.toFixed(2)}px) rotate(${ang.toFixed(1)}deg)`);
        at(k);
      }}];
    MO.TL('entry', segs, {nodes, onEnd: () => gx.forEach(([g]) => g.style.removeProperty('--sx-rb'))});
  }
  // 切页怎么进配乐页（nav.js NAV.go 在提交换页之前问一次，结果记在 NAV.lastEnter）：丝绸 + 动效开着 → full 'cut'（硬切）、lite 'seq'（先退完再进）；其余 = ''（NAV 默认的先退后进）
  if (W.NAV) NAV.enterMode = to => (to === 'music' && FX.on && silk() && lvl() !== 'off' ? (lvl() === 'full' ? 'cut' : 'seq') : '');
  document.addEventListener('nav:change', ev => {
    if (ev.detail && ev.detail.page === 'music' && W.NAV && ['click', 'fade'].includes(NAV.lastTier)) cardsIn(NAV.lastEnter === 'cut' ? 0 : D().enterPageDelay);
    else if (!(ev.detail && ev.detail.page === 'music')) finishAll();   // 离开配乐页：进行中的直接终态
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) finishAll(); });   // 窗口隐藏：进行中的动画直接终态（§3.5）

  // ---------- 3. 节拍：播放头线结挂进 index.html 的 beatEls ----------
  STAGE.beatEls = () => (FX.on && silk() ? [ST.el.ph] : []);
  const lk = STAGE.looks.silk;
  if (lk) {
    const mount = lk.mount, unmount = lk.unmount;
    lk.mount = el => { mount(el); if (typeof W.markActive === 'function') markActive(); };
    lk.unmount = el => { finishAll(); unmount(el); if (typeof W.markActive === 'function') markActive(); };
    if (silk() && typeof W.markActive === 'function') markActive();
  }
  STAGE.fx.finishAll = finishAll;
}
}
