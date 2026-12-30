// round9 PR-7：配乐屏「海报」外观的按外观分支的东西（LANDING-PLAN §1.3 / §3.2；定稿 ui-alive/round12-final/poster-final，剪刀 shears-r35-adapt/final）。
// 样子全在 index.html 的 html[data-look="poster"] 规则里；这里只有三样：
//   1. 色块：一张静态 SVG（斜切四边形 + 一道高光 + 两条亮边），垫在 #stage 最底下，随色块盒拉伸（preserveAspectRatio=none，线条 non-scaling-stroke）；
//      颜色全走 CSS（--slab-1/2/3、--mist），SVG 属性里不写颜色。
//   2. 大剪刀：shears.js 的 SHEARS.poster（r35；许可撤销时 NAV_SHEARS 一行换回 r33，这里跟着换）内联一份进 #stage（按主题换色靠 .shp-* 类）。
//      姿势按定稿 NOTES：张角 = 素材的 data-pose-poster（34°）；支点在色块斜边上（r35 y = 色块高 × 187/364、x = 斜边 − 45；r33 y = 104/364、x = 斜边 − 41），
//      整把转「斜边角 − 0.2 × 张角」（r33 是斜边角），缩放 u = 6.1 / 5.9 × 色块高 / 364（1440 稿上色块高 364）。宽 < 800 不画（§3.2）。
//      不动：没有任何动画（剪刀「咔嚓」是 PR-8）；只在色块盒尺寸变了时重算一次位置（ResizeObserver）。
//   3. 波形：STAGE.looks.poster.draw → MUSIC.stageDraw（画法 auto = pbars 竖条；用户手动选过的四种照常）。
// 另外四项挂钩：kicker = 歌名上方的眉标「01 / 03 · 歌单「…」」（定稿；曲号和歌单归到歌名名下，色块眉标只留「正在播放」）；metaMin = 右栏信息行先缩字到 12px、再折两行（stage.js fitText）；fit = 场景大字先缩字、最小到 72px（< 840 宽的 720 档是 48px，§3.2），还放不下再换两行（stage.js fitTitle）；nowAct = 正在放那块上有「暂停 / 继续」（经典功能对照表 C5）。
// 只在 <html data-look="poster"> 时挂上；换外观 / 换回经典时 STAGE.onLook 调 unmount 拿掉。
'use strict';
{
const W = window;
if (W.STAGE) {
  const NS = 'http://www.w3.org/2000/svg';
  // 色块视框 900 × 364 = 1440 稿上的色块（左上 (0,104) → (0,16)、右上 (900,88) → (900,0)、右下 (828,440) → (828,352)、左下 (0,452) → (0,364)）
  const VB = [900, 364], EDGE = [900, 0, 828, 352];
  const SLAB = '<defs><linearGradient id="ps-slab-g" x1="0" y1="0" x2="1" y2="1"><stop class="ps-s1" offset="0"/><stop class="ps-s2" offset=".45"/><stop class="ps-s3" offset="1"/></linearGradient>'
    + '<linearGradient id="ps-sheen-g" x1="0" y1="0" x2="1" y2="0"><stop class="ps-sh" offset="0" stop-opacity="0"/><stop class="ps-sh" offset=".5" stop-opacity=".28"/><stop class="ps-sh" offset="1" stop-opacity="0"/></linearGradient></defs>'
    + '<path class="ps-face" d="M0 16L900 0L828 352L0 364Z" fill="url(#ps-slab-g)"/>'
    + '<path class="ps-sheen" d="M520 9L700 6L628 355L448 358Z" fill="url(#ps-sheen-g)"/>'
    + '<path class="ps-edge ps-e1" d="M900 0L828 352"/><path class="ps-edge ps-e2" d="M0 16L900 0"/>';
  // 剪刀姿势（定稿 NOTES「位置：在 r2 的基础上整把左移 35px」；y 是色块盒里的视框坐标，dx 是 1440 稿上的 px，跟色块高一起缩放）
  const POSE = {r35: {y: 187, dx: -45, u: 6.1, bis: .2}, r33: {y: 104, dx: -41, u: 5.9, bis: 0}};
  // 960 档剪刀往色块里收的 px（PR-7 评审：原来收 32，剪刀离「Lobby」「ロビー」右端只有 ~40px；改收 22、右栏同时右移 10px，
  // 剪刀到场景大字 ≥ 定稿 NOTES 的 65.5 / 69.6px，到歌名仍 ≥ NOTES × 缩放）
  const NARROW_IN = 22;
  const P = {sh: null, el: null, key: '', skey: ''};
  const place = () => {
    const el = P.el; if (!el || !el.psh || !P.sh) return;
    const r = el.pslab.getBoundingClientRect(), sr = el.st.getBoundingClientRect(), w = r.width, h = r.height, g = el.psh.firstElementChild;
    if (!(w > 0) || !(h > 0) || !g) return;
    // 960 档（舞台 < 1200 宽，§3.2「200 宽，半藏在色块斜边后」）：右栏贴着色块（x 64.6% + 10px），剪刀再小一档（× .85）、往色块里收 NARROW_IN px，给歌名留出空
    const narrow = sr.width < 1200, pose = POSE[P.sh.ver] || POSE.r35, sx = w / VB[0], sy = h / VB[1], k = sy * (narrow ? .85 : 1), dx = pose.dx * k - (narrow ? NARROW_IN : 0);
    const [x0, y0, x1, y1] = EDGE, ex = (x0 + (x1 - x0) * pose.y / y1) * sx;
    const edge = Math.atan2((x0 - x1) * sx, (y1 - y0) * sy) * 180 / Math.PI;
    const tr = `translate(${(r.left - sr.left + ex + dx).toFixed(2)} ${(r.top - sr.top + pose.y * sy).toFixed(2)}) rotate(${(edge - pose.bis * P.sh.posePoster).toFixed(2)}) scale(${(pose.u * k).toFixed(4)})`;
    if (tr !== P.key) { P.key = tr; g.setAttribute('transform', tr); }
    placeSnip(r, sr);
  };
  // 720 档（< 800 宽不画大剪刀）：一把 36px 剪线剪刀（定稿 snip36，冠朝上，θ 夹在素材写的 [12, 42] 里，默认起手 θ30）骑在色块斜边上，
  // 支点在斜边 SNIP_Y（视框 y）处、往色块里收 SNIP_DX px，整把顺着斜边转；身长（蝴蝶结顶 → 刃尖）= 36px。宽 ≥ 800 时 CSS 不显示
  const SNIP_Y = 252, SNIP_DX = -18, SNIP_PX = 36;
  const placeSnip = (r, sr) => {
    const el = P.el, s = el && el.psn, g = s && s.firstElementChild; if (!g || !P.sh) return;
    r = r || el.pslab.getBoundingClientRect(); sr = sr || el.st.getBoundingClientRect();
    const sx = r.width / VB[0], sy = r.height / VB[1]; if (!(sx > 0) || !(sy > 0)) return;
    const [x0, y0, x1, y1] = EDGE, ex = (x0 + (x1 - x0) * SNIP_Y / y1) * sx, edge = Math.atan2((x0 - x1) * sx, (y1 - y0) * sy) * 180 / Math.PI;
    // 身长按这一组自己量（素材单位；张到 θ 以后的包围盒高），量不到（还没进文档 / 不显示）就先不摆
    if (!(P.snipH > 0)) { try { P.snipH = g.firstElementChild.getBBox().height; } catch (err) { P.snipH = 0; } }
    if (!(P.snipH > 0)) return;
    const u = SNIP_PX / P.snipH;
    const tr = `translate(${(r.left - sr.left + ex + SNIP_DX).toFixed(2)} ${(r.top - sr.top + SNIP_Y * sy).toFixed(2)}) rotate(${edge.toFixed(2)}) scale(${u.toFixed(4)})`;
    if (tr !== P.skey) { P.skey = tr; g.setAttribute('transform', tr); }
  };
  const snip = el => {
    if (!P.sh || !P.sh.snip36 || !el || el.psn) return;
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('class', 'ps-snip'); s.setAttribute('aria-hidden', 'true'); s.setAttribute('focusable', 'false');
    s.dataset.ver = P.sh.ver;
    const g = document.importNode(P.sh.snip36, true); g.removeAttribute('id');
    const [lo, hi] = P.sh.snip36Theta || [12, 42], th = Math.min(hi, Math.max(lo, P.sh.poseSnip36 || 30));
    s.dataset.theta = th;
    for (const n of g.querySelectorAll('.rot')) n.setAttribute('transform', `rotate(${(th * +n.dataset.k).toFixed(2)})${n.dataset.post ? ' ' + n.dataset.post : ''}`);
    const wrap = document.createElementNS(NS, 'g'); wrap.append(g); s.append(wrap);
    (el.psh || el.pslab).after(s); el.psn = s; P.skey = ''; P.snipH = 0;
    placeSnip();
  };
  const shears = el => {
    if (!P.sh || !P.sh.poster || !el || el.psh) return;
    const s = document.createElementNS(NS, 'svg');
    s.setAttribute('class', 'ps-shears'); s.setAttribute('aria-hidden', 'true'); s.setAttribute('focusable', 'false');
    s.dataset.ver = P.sh.ver;
    const g = document.importNode(P.sh.poster, true); g.removeAttribute('id');
    // 张角：每片刃的 .rot 按自己的系数 data-k 转（同 shears-r35-adapt/src/gen.py）；data-post 是转完再接的变换
    for (const n of g.querySelectorAll('.rot')) n.setAttribute('transform', `rotate(${(P.sh.posePoster * +n.dataset.k).toFixed(2)})${n.dataset.post ? ' ' + n.dataset.post : ''}`);
    const wrap = document.createElementNS(NS, 'g'); wrap.append(g); s.append(wrap);
    el.pslab.after(s); el.psh = s; P.key = '';
    place();
    snip(el);
  };
  const mount = el => {
    if (!el) return;
    P.el = el;
    if (!el.st.querySelector(':scope > .ps-slab')) {
      const s = document.createElementNS(NS, 'svg');
      s.setAttribute('class', 'ps-slab'); s.setAttribute('viewBox', '0 0 ' + VB.join(' ')); s.setAttribute('preserveAspectRatio', 'none');
      s.setAttribute('aria-hidden', 'true'); s.setAttribute('focusable', 'false');
      s.innerHTML = SLAB;
      for (const p of s.querySelectorAll('.ps-edge')) p.setAttribute('vector-effect', 'non-scaling-stroke');
      el.st.prepend(s); el.pslab = s;
      if (W.ResizeObserver) { el.pro = new ResizeObserver(place); el.pro.observe(s); }
    }
    shears(el); snip(el);
  };
  const unmount = el => {
    if (!el) return;
    if (el.pro) { el.pro.disconnect(); el.pro = null; }
    for (const k of ['psh', 'psn', 'pslab']) if (el[k]) { el[k].remove(); el[k] = null; }
    if (P.el === el) { P.el = null; P.key = ''; P.skey = ''; P.snipH = 0; }
  };
  STAGE.looks.poster = {mount, unmount, fit: {k: .55, lines: 2, min: () => (((P.el && P.el.st.clientWidth) || W.innerWidth) < 840 ? 48 : 72),
    // 两行大字的高度上限：到「下一站」最多两行的顶上（.st-ns 的 top 是它底边的位置，往上长；fitTitle 在写下一站之前量，按最多两行留）；
    // 18 = 间距 6 + 西文下伸部分（行高 .92，g / y 伸出行盒）
    maxH: () => (P.el && P.el.ns ? P.el.ns.offsetTop - P.el.name.offsetTop - 2 * (P.el.nsk.offsetHeight || 20) - 18 : 0)}, nowAct: true, metaMin: 12, kicker: true, place,
    draw: (d, o) => (W.MUSIC && MUSIC.stageDraw ? MUSIC.stageDraw(d, o) : false)};
  // 剪刀素材是异步读的（shears.js 的 fetch）：读到时海报已经挂着就补上；读不到 = 没有剪刀，其余照常
  if (W.SHEARS) W.SHEARS.then(sh => { P.sh = sh; if (STAGE.on() && LOOK.cur() === 'poster' && P.el) { shears(P.el); snip(P.el); } }, () => {});
  if (STAGE.on() && LOOK.cur() === 'poster') { mount(STAGE._ST.el); STAGE.commit(); }   // stage.js 已经按首帧的 data-look 建好骨架：补上色块
}
}
