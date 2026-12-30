// round9 PR-6：配乐屏「丝绸」外观的动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。
//   1. 换场景（§5.1）：大字、歌名行、眉标压暗到 .3（--d-instant）→ 同一帧整份提交（stage.js STAGE.release）→ 提亮（--d-fast，PM 裁定 ②：落定 ≤ 200ms）；
//      旧丝带 --d-fold 收成中线，针从波形左端领着新丝带长出来（--d-enter --ease-sew，针后 160px 亮色）再淡出（--d-exit-bar）；
//      两侧幕布最里那条褶线 translateX 收一下再放（8px，--d-cloth --ease-in-out，只动 transform）；垂旗交接：旧旗淡出、新旗淡入（--d-fast，和提亮同长），新旗抬起 8px（--d-pop --ease-pop）。
//   2. 同场景换歌：歌名行压暗 → 换字 → 上移 6px 提亮（--d-enter）；已播放的那段（播放头、填充、播放键进度环）在 --d-base 内退回新位置。
//   3. 节拍（A11）：播放头线结的光跟 --beat（CSS 读，index.html 那一个 rAF 写在 .st-ph 上）；丝带振幅跟 --energy（同一份 waveSim）。
//   4. 按下舞台 / 卡片按钮（A13 / B2，功能表 C3 试听）：扎一针——沉 1px、缩到 .97（--d-instant），落点针眼凹点 .4 → 1.3 淡出（--d-fast）；松手 --d-fast 回位。
//   5. 回到配乐页时卡片逐张挂上（C10，§5.8 的旗子那一段）：下落 12px + 淡入（--d-slow --ease-out，错开 --stagger-card，最多 10 张）。
//   6. 开始放歌 / 继续（§3 A2 打结、A2b 起线，PR-6 加）：线结弹到位（--sx-k scale）、平线鼓成丝带（MO.G.base）、新出现的歌名行 / 眉标 .3 → 1，全在 --d-fast 里落定。
// 档位只问 MO.level()：full = 全部；lite = 只有透明度（压暗 → 换字 → 提亮 ≤ --d-lite，垂旗交叉淡化 --d-lite，按下透明度轻闪），没有针、丝带收放、幕布、位移，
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
  const lerp = (a, b, k) => a + (b - a) * k;
  const shown = () => !document.hidden && (!W.NAV || NAV.page === 'music');
  const KINDS = ['scene', 'song', 'play', 'entry', 'press', 'eye', 'release'];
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

  // ---------- 1. 换场景 ----------
  function sceneFx(p) {
    const e = ST.el, full = lvl() === 'full', d = D();
    MO.TL.finish('song'); MO.TL.finish('entry'); MO.TL.finish('play');
    FX.n.scene++;
    stW = e.st.clientWidth;
    const tx = [e.name, e.song, e.eb];
    const oldC = (e.cards[p.playing] || {}).c || null;
    let newC = null;
    const hi = (c, v) => { if (c) c.style.setProperty('--sx-hi', v.toFixed(3)); };
    const flip = k => { if (oldC && oldC !== newC) hi(oldC, 1 - k); if (newC) hi(newC, k); };
    const rel = () => {
      if (oldC) oldC.classList.add('sx-was');
      STAGE.release();
      const m = ST.last;
      newC = (m && m.playing && (e.cards[m.playing] || {}).c) || null;
      if (newC === oldC && oldC) { oldC.classList.remove('sx-was'); oldC.style.removeProperty('--sx-hi'); newC = null; }   // 压暗期间又换回原来的场景：不交接
      flip(0);
    };
    const segs = [
      {t: 0, d: d.instant, e: E.out, fn: k => tx.forEach(n => op(n, 1 - .7 * k))},                                    // 压暗（最暗 .3，不到 0）
      {t: d.instant, d: 0, fn: rel},                                                                                  // 同一帧整份提交
      // 提亮：--d-fast（PM 裁定 ② 2026-12-30：落定 ≤ 200ms 是硬门槛，原来的 --d-base 实测输入 → 落定 250–280ms）
      {t: d.instant, d: full ? d.fast : d.lite, e: full ? E.out : E.lin, fn: k => tx.forEach(n => op(n, .3 + .7 * k))},
      {t: d.instant, d: full ? d.fast : d.lite, fn: flip},                                                            // 垂旗：旧的淡出、新的淡入（只改伪元素透明度，和提亮同长）
    ];
    const nodes = [];
    let folds = [];
    if (full) {
      const G = MO.G, nd = needle(e.wave); nodes.push(nd);
      folds = [...e.st.querySelectorAll('.sk-cur .sk-l1')];
      segs.push(
        {t: 0, d: d.fold, e: E.exit, fn: k => { G.base = 1 - k; if (G.front >= 1) G.front = -1; STAGE.repaint(); }},          // 旧丝带收成一根中线
        {t: 0, d: d.cloth, e: E.inOut, fn: k => { const v = (Math.sin(Math.PI * k) * foldAmp(8)).toFixed(2); folds.forEach(f => f.setAttribute('transform', `translate(${v} 0)`)); }},
        {t: d.instant, d: d.pop, e: E.pop, fn: k => tf(newC, k >= 1 ? '' : `translateY(${(8 * (1 - k)).toFixed(2)}px)`)},       // 新旗抬起（次要动作）
        {t: d.anticip, d: d.enter, e: E.sew, fn: (k, r) => {                                                         // 针领着新丝带长出来（手缝：上下穿布 ±3.5px、±12°）
          const ww = ST.waveW || 1, x = k * (ww + 40);
          G.front = k >= 1 ? 1 : x / ww;
          if (k >= 1) G.base = 1;
          const bob = -3.5 * Math.abs(Math.sin(r * Math.PI * 9)), ang = -12 * Math.cos(r * Math.PI * 9);
          op(nd, 1); tf(nd, `translate(${Math.min(ww, x).toFixed(1)}px,${bob.toFixed(2)}px) rotate(${ang.toFixed(1)}deg)`);
          STAGE.repaint();
        }},
        {t: d.anticip + d.enter, d: d.exitBar, e: E.exit, fn: k => op(nd, 1 - k)});                                 // 针淡出
    }
    MO.TL('scene', segs, {nodes, onEnd: () => {
      tx.forEach(n => op(n, ''));
      folds.forEach(f => f.removeAttribute('transform'));
      for (const c of [oldC, newC]) if (c) { c.classList.remove('sx-was'); c.style.removeProperty('--sx-hi'); }
      tf(newC, '');
      if (full) { MO.G.base = 1; MO.G.front = 1; STAGE.repaint(); }
    }});
  }

  // ---------- 2. 同场景换歌 ----------
  let RET = null;                                     // 已播放的那段退回：{k0 = 换歌前显示的进度, e = 当前缓动值}
  STAGE.fx.pos = (pos, dur) => (RET && dur > 0 && RET.k0 >= 0 ? lerp(RET.k0, pos / dur, RET.e) * dur : pos);
  function songFx() {
    const e = ST.el, full = lvl() === 'full', d = D(), t = e.song, k0 = ST.k;
    MO.TL.finish('scene'); MO.TL.finish('entry'); MO.TL.finish('play');   // 都写歌名行的透明度：先把换场景 / 起线跳到终态
    FX.n.song++;
    const segs = [
      {t: 0, d: d.instant, e: E.out, fn: k => op(t, 1 - .7 * k)},
      {t: d.instant, d: 0, fn: () => { STAGE.release(); if (full && k0 >= 0) RET = {k0, e: 0}; }},
    ];
    if (full) segs.push(
      {t: d.instant, d: d.enter, e: E.out, fn: k => { op(t, .3 + .7 * k); tf(t, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`); }},   // 新字上移 6px 提亮
      {t: d.instant, d: d.base, e: E.inOut, fn: k => { if (RET) { RET.e = k; if (k >= 1) RET = null; } STAGE.reprogress(); STAGE.repaint(); }});
    else segs.push({t: d.instant, d: d.lite, fn: k => op(t, .3 + .7 * k)});
    MO.TL('song', segs, {onEnd: () => { op(t, ''); tf(t, ''); if (RET) { RET = null; STAGE.reprogress(); } }});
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
  //   眉标（「没在放」→「正在播放」原地换字）.3 → 1；「正在放」那张卡的垂旗 0 → 1（--sx-hi，只改伪元素透明度）。换了场景（没在放时停在别的场景）大字也 .3 → 1。
  //   不压暗、不欠提交：数据到了同一帧整份提交，新字从 .3 起（旧的一份那一帧已经不在，§2 第 11 条），时间轴 --d-fast（首帧规则 lead 一帧：输入 → 走完 ≈ 123ms，透明度 ≥ .99 ≈ 67ms）。
  //   按下那一下的反馈（A13 扎一针）在 pointerdown 当帧已经出了；这段跟着后端确认（轮询）来。
  // 打结（A2，继续）：线结 .75 → 1 弹回（--d-fast --ease-pop）+ 眉标（「已暂停」→「正在播放」）.3 → 1。暂停时进度环上没有剪口（A1 剪线是 M-2，不在这个 PR），所以只有线结这一下。
  // lite：只有透明度（眉标 / 歌名行 / 大字 .3 → 1、垂旗 0 → 1，--d-lite 匀速），没有 scale / 位移 / 门控；off：瞬时（不排时间轴）。
  // 中途再按（暂停 / 停止）：下一次提交时直接跳终态；同类再来一次 = 先 finish 再从头。
  function playFx(start, m, p) {
    const e = ST.el, full = lvl() === 'full', d = D(), G = MO.G;
    MO.TL.finish('scene'); MO.TL.finish('song'); MO.TL.finish('entry');
    FX.n.play++;
    const tx = start ? [e.eb, e.song].concat(p.scene !== m.scene ? [e.name] : []) : [e.eb];
    const newC = start ? (e.cards[m.playing] || {}).c || null : null;
    const k0 = start ? .6 : .75;
    const segs = [{t: 0, d: full ? d.fast : d.lite, e: full ? E.out : E.lin, fn: k => { tx.forEach(n => op(n, .3 + .7 * k)); if (newC) newC.style.setProperty('--sx-hi', k.toFixed(3)); }}];
    if (full) {
      segs.push({t: 0, d: d.fast, e: E.pop, fn: k => e.ph.style.setProperty('--sx-k', (k0 + (1 - k0) * k).toFixed(3))});
      if (start) segs.push({t: 0, d: d.fast, e: E.out, fn: k => {
        tf(e.song, k >= 1 ? '' : `translateY(${(6 * (1 - k)).toFixed(2)}px)`);
        G.base = Math.min(1, k); G.front = k >= 1 ? 1 : -1; STAGE.repaint();
      }});
    }
    MO.TL('play', segs, {onEnd: () => {
      tx.forEach(n => op(n, '')); tf(e.song, '');
      e.ph.style.removeProperty('--sx-k');
      if (newC) newC.style.removeProperty('--sx-hi');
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
  const PRESS = '.st-pp,.st-sw,.st-pb,.st-eb,.st-retry,.lg-act,.lg-name';
  let down = null;
  function press(b, ev) {
    const L = lvl(), d = D(); if (L === 'off') return;
    FX.n.press++;
    const card = b.classList.contains('lg-name') ? b.closest('.lg-card') : null, tg = card || b;
    if (down && down.tg !== tg) unpress();
    if (L === 'lite') { MO.TL('press', [{t: 0, d: d.instant, fn: k => op(tg, 1 - .25 * Math.sin(Math.PI * k))}], {onEnd: () => op(tg, '')}); down = null; return; }
    const r = tg.getBoundingClientRect(), cx = ev.clientX, cy = ev.clientY;
    if (!card) tg.style.transformOrigin = `${(cx - r.left).toFixed(1)}px ${(cy - r.top).toFixed(1)}px`;
    // 按钮 = 沉 1px、缩到 .97；卡片名（整面旗）= 被拽了一下，下沉 2px、不缩放
    const put = k => tf(tg, k <= 0 ? '' : card ? `translateY(${(2 * k).toFixed(2)}px)` : `translateY(${k.toFixed(3)}px) scale(${(1 - .03 * k).toFixed(4)})`);
    down = {tg, put, v: 0};
    MO.TL('press', [{t: 0, d: d.instant, e: E.out, fn: k => { put(k); if (down && down.tg === tg) down.v = k; }}]);
    const eye = document.createElement('i'); eye.className = 'sx-eye'; eye.style.left = cx + 'px'; eye.style.top = cy + 'px'; document.body.append(eye);
    MO.TL('eye', [{t: 0, d: d.fast, e: E.out, fn: k => { tf(eye, `scale(${(.4 + .9 * k).toFixed(3)})`); op(eye, .9 * (1 - k)); }}], {nodes: [eye]});
  }
  function unpress() {
    const x = down; down = null; if (!x) return;
    MO.TL.finish('press');
    if (lvl() !== 'full') { x.put(0); x.tg.style.transformOrigin = ''; return; }
    const v0 = x.v || 1;
    MO.TL('release', [{t: 0, d: D().fast, e: E.out, fn: k => x.put(v0 * (1 - k))}], {lead: 0, onEnd: () => { x.put(0); x.tg.style.transformOrigin = ''; }});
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

  // ---------- 5. 回到配乐页：卡片逐张挂上（C10） ----------
  function cardsIn(base) {
    if (!FX.on || !silk() || lvl() !== 'full') return;              // lite 跟着页面淡入、off 瞬时（和经典 sceneCardsIn 同一规则）
    const d = D(), cards = [...ST.el.lg.querySelectorAll('.lg-card')]; if (!cards.length) return;
    MO.TL.finish('scene');
    FX.n.entry++;
    const segs = [{t: 0, d: 0, fn: () => cards.forEach(c => { op(c, 0); tf(c, 'translateY(-12px)'); })}];   // 第 0 帧就是起始态（不闪终态）
    cards.forEach((c, i) => segs.push({t: base + Math.min(i, 9) * d.staggerCard, d: d.slow, e: E.out,
      fn: k => { op(c, k >= 1 ? '' : k); tf(c, k >= 1 ? '' : `translateY(${(-12 * (1 - k)).toFixed(2)}px)`); }}));
    MO.TL('entry', segs, {onEnd: () => cards.forEach(c => { op(c, ''); tf(c, ''); })});
  }
  document.addEventListener('nav:change', ev => {
    if (ev.detail && ev.detail.page === 'music' && W.NAV && ['click', 'fade'].includes(NAV.lastTier)) cardsIn(D().enterPageDelay);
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
