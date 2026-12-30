// 圣洁剪素材的唯一入口（WS1 / 2.0.3）：主屏切换（nav.js）、单挑剪线（motion.js，经 NAV.shears）、启动画面都从这里取同一把剪刀。
// 在 #splash 之后、其余脚本之前加载：启动画面的剪刀要在 --t-splash-cut（400ms）之前就绪。
// 启动画面只用 WAAPI 的 transform / opacity（合成线程，主线程忙于首屏初始化时也不卡）；剪刀两半是两个 HTML 层，各自绕支点转。
{
// Amendment 8d：格温剪刀 r3.5（按 Riot 粉丝作品政策登记）。许可被撤销时只改这一行，换回 r3.3 原创后备：
//   const NAV_SHEARS = 'assets/shears/hallowed-shears-r33.svg';
const NAV_SHEARS = 'assets/shears/gwen-scissors-r35.svg';

const NS = 'http://www.w3.org/2000/svg';
// SHEARS：Promise<{ver, bl, bowtop, vb, lod1, lod0, small, poster, posePoster, snip36, poseSnip36, snip36Theta}>；素材读不到时 reject（转场照常，只是没有剪刀）
// round9 PR-7：同一个文件里还有海报舞台的大剪刀（#sh35-poster / #sh33-poster，设计 shears-r35-adapt/final）。它不进公共 defs（体积大、只有海报用）：
// poster = 解析出来的那一组（不在文档里），用的人自己 importNode 一份内联进页面（按主题换色靠 CSS 类 .shp-*，SVG 属性里不写 var()：Safari 16.4）。
// 它引用的两张遮罩（#…rg-hi / #…rg-sh）在公共 defs 里；组里自己的遮罩 / 渐变（#…castmask、#…bd*）跟着那一份走，页面上同时只能有一份
window.SHEARS = fetch(NAV_SHEARS).then(r => r.ok ? r.text() : Promise.reject(r.status)).then(txt => {
  const doc = new DOMParser().parseFromString(txt, 'image/svg+xml'), root = doc.documentElement;
  const pre = root.dataset.ver === 'r33' ? 'sh33-' : 'sh35-', poster = doc.getElementById(pre + 'poster'), snip36 = doc.getElementById(pre + 'snip36');
  if (poster) poster.remove();
  if (snip36) snip36.remove();          // 36px 剪线（定稿 final：亮暗两片刃，只用冠朝上、θ12–θ42 的帧）：同海报组，不进公共 defs，用的人自己 importNode
  const holder = document.createElementNS(NS, 'svg');
  for (const [k, v] of Object.entries({width: 0, height: 0, 'aria-hidden': 'true', style: 'position:absolute;width:0;height:0;overflow:hidden'})) holder.setAttribute(k, v);
  holder.append(document.importNode(root.querySelector('defs'), true));
  document.body.append(holder);
  return {ver: root.dataset.ver, bl: +root.dataset.bl, bowtop: +root.dataset.bowtop, vb: root.getAttribute('viewBox').split(/[\s,]+/).map(Number),
          lod1: holder.querySelector('#' + pre + 'lod1'), lod0: holder.querySelector('#' + pre + 'lod0'), small: holder.querySelector('#' + pre + 'small'),
          poster, posePoster: +root.dataset.posePoster || 34,
          snip36, poseSnip36: +root.dataset.poseSnip36 || 30, snip36Theta: [+root.dataset.snip36ThetaMin || 12, +root.dataset.snip36ThetaMax || 42]};
});

// ---------- 启动画面：圣洁剪从上往下剪开幕布（格温 Q 的节奏：4 短剪，第 4 剪张开时蓄力到 42°，末剪最狠） ----------
// 分镜（相对 --t-splash-cut）：0 剪刀从上方落入并张开（--d-anticip）→ 4 次短剪（每次 2 × --d-snip：合 40% --ease-out 到 0°、
// 开 60% --ease-in-out 到 30°；合拢时向前咬 ×1.6，张开时 ×.55）；第 4 次张开蓄力到 42° → 末剪 --d-snip 合拢，刃尖到底 →
// 铆钉"咔嚓"（--d-anticip --ease-pop）+ 圣雾光一闪（--d-mist）+ 线头 / 布屑飞散 → 剪刀 --d-fold 淡出。
// 切口 = 一道圣雾白的光，只在刃合拢经过之后变长（同 nav.js 的 N2：可见切口不超过刃交点）。--t-splash-open 起两片幕布分开
function splashCut(SH) {
  const sp = document.getElementById('splash'), half = sp && sp.querySelector('.half');
  // data-motion 由 index.html 稍后的内联脚本写；在那之前 html:not([data-motion=full]) #splash 是 display:none（量不到剪刀尺寸、
  // 幕布的 CSS 动画也还没开始）——素材先到时等它写上再来（只等一次属性变化，不轮询）
  const html = document.documentElement, mo = html.dataset.motion;
  if (!sp || !sp.isConnected) return;
  if (!mo) { const ob = new MutationObserver(() => { if (html.dataset.motion) { ob.disconnect(); splashCut(SH); } }); ob.observe(html, {attributes: true, attributeFilter: ['data-motion']}); return; }
  if (mo !== 'full') return;
  const ca = half && half.getAnimations()[0];
  if (ca && ca.startTime == null) return ca.ready.then(() => splashCut(SH), () => {});   // 幕布的 CSS 动画还没定下起点：等它，整段对齐同一个零点
  const t0 = ca ? ca.startTime : document.timeline.currentTime;
  const cs = getComputedStyle(document.documentElement), tok = n => cs.getPropertyValue(n).trim();
  const ms = n => { const v = tok(n); return v.endsWith('ms') ? parseFloat(v) : parseFloat(v) * 1000; };
  const A = ms('--d-anticip'), SNIP = ms('--d-snip'), FOLD = ms('--d-fold'), MIST = ms('--d-mist'), SLOW = ms('--d-slow'), ENTER = ms('--d-enter');
  const IN = ms('--t-splash-cut'), OPEN = ms('--t-splash-open');
  const eOut = tok('--ease-out'), eIO = tok('--ease-in-out'), eExit = tok('--ease-exit'), ePop = tok('--ease-pop');
  const W = innerWidth, H = innerHeight, cx = W / 2;
  const cut = sp.querySelector('.cut'), sc = sp.querySelector('.shr');
  // fill：每个元素的第一段用 both（起点前就停在第一帧），之后叠上的段只用 forwards（否则它的第一帧会从零点起盖住前一段）
  const play = (el, kf, dur, delay = 0, fill = 'forwards') => { const a = el.animate(kf, {duration: dur, delay: IN + delay, easing: 'linear', fill}); a.startTime = t0; return a; };
  // 时间轴：每段 [时长, 结束张角, 下剪速度权重, 缓动]
  const C = 2 * SNIP, ph = [[A, 30, 0, eOut]];
  for (let i = 0; i < 4; i++) ph.push([.4 * C, 0, 1.6, eOut], [.6 * C, i < 3 ? 30 : 42, .55, eIO]);
  ph.push([SNIP, 0, 1.6, eOut]);
  const T = ph.reduce((s, p) => s + p[0], 0);                         // 末剪合拢 = 刃尖到底
  const px = sc.getBoundingClientRect().height, k = SH ? px / (SH.bowtop + SH.bl) : 1, bl = SH ? SH.bl * k : px * .45;
  const y0 = SH ? SH.bowtop * k * .5 : 0, y1 = H - 2 - bl, wsum = ph.reduce((s, p) => s + p[0] * p[2], 0);
  const dcross = th => 4 + (bl - 4) * (1 - Math.min(th, 30) / 30);   // 刃交点在支点下方多远
  let t = 0, y = y0, cutY = 0;
  const kTr = [{offset: 0, transform: `translate(${cx}px,${y0 - 16}px)`}], kTh = [{offset: 0, th: 4}], kCut = [{offset: 0, transform: 'scaleY(0)'}];
  const snips = [];
  for (const [d, th1, w, ez] of ph) {
    const y2 = y + (y1 - y0) * d * w / wsum, t2 = t + d;
    kTr[kTr.length - 1].easing = w > 1 ? eOut : w ? 'linear' : eOut;   // 关键帧上的缓动管的是从它开始的那一段
    kTh[kTh.length - 1].easing = ez;
    kTr.push({offset: t2 / T, transform: `translate(${cx}px,${y2.toFixed(2)}px)`});
    kTh.push({offset: t2 / T, th: th1});
    if (th1 === 0) {                                                  // 合拢：切口长到刃尖（只在合拢的这一段里长）
      kCut.push({offset: t / T, transform: `scaleY(${(cutY / H).toFixed(4)})`, easing: eOut});
      cutY = Math.min(H, y2 + dcross(0)); kCut.push({offset: t2 / T, transform: `scaleY(${(cutY / H).toFixed(4)})`});
      snips.push([t2, y2 + dcross(0)]);
    }
    t = t2; y = y2;
  }
  cut.style.opacity = 1;
  play(cut, kCut, T, 0, 'both');
  play(cut, [{opacity: 1, easing: eOut}, {opacity: 0}], FOLD, OPEN - IN);   // 幕布分开时切口的光退掉
  if (SH) {
    // 两半 + 铆钉：三个 HTML 层，各自一份只含自己那一半的 SVG（渐变引用 SHEARS 的公共 defs）
    const [vx, vy, vw, vh] = SH.vb, layer = (keep, cls) => {
      const d = document.createElement('div'); d.className = cls;
      const s = document.createElementNS(NS, 'svg');
      for (const [a, v] of Object.entries({viewBox: SH.vb.join(' '), width: (vw * k).toFixed(2), height: (vh * k).toFixed(2), 'aria-hidden': 'true'})) s.setAttribute(a, v);
      s.style.cssText = `position:absolute;left:${(vx * k).toFixed(2)}px;top:${(vy * k).toFixed(2)}px;overflow:visible`;
      const g = SH.lod1.cloneNode(true); g.removeAttribute('id');
      for (const part of ['.arm-big', '.arm-c', '.pivot']) if (part !== keep) g.querySelectorAll(part).forEach(n => n.remove());
      s.append(g); d.append(s); sc.append(d); return d;
    };
    const big = layer('.arm-big', 'arm'), cee = layer('.arm-c', 'arm'), piv = layer('.pivot', 'arm');
    const kb = +(SH.lod1.querySelector('.arm-big.rot, .arm-big .rot') || {dataset: {k: -.3}}).dataset.k, kc = +(SH.lod1.querySelector('.arm-c.rot, .arm-c .rot') || {dataset: {k: .7}}).dataset.k;
    const rot = kk => kTh.map(f => ({offset: f.offset, transform: `rotate(${(f.th * kk).toFixed(2)}deg)`, easing: f.easing}));
    play(big, rot(kb), T, 0, 'both'); play(cee, rot(kc), T, 0, 'both');
    play(sc, kTr, T, 0, 'both');
    play(sc, [{opacity: 0, easing: eOut}, {opacity: 1}], A, 0, 'both');
    // 末剪：铆钉咔嚓 → 剪刀顺着切口往下滑出、淡出（--ease-exit，真正离开）
    play(piv, [{transform: 'scale(1)', easing: ePop}, {transform: 'scale(1.14)', offset: .5, easing: eOut}, {transform: 'scale(1)'}], A, T);
    play(sc, [{opacity: 1, transform: `translate(${cx}px,${y1.toFixed(2)}px)`, easing: eExit}, {opacity: 0, transform: `translate(${cx}px,${(y1 + 24).toFixed(2)}px)`}], FOLD, T + A);
    // 圣雾光：末剪那一刻在铆钉上亮一次（只动 opacity / scale）
    const mist = document.createElement('div'), m = document.createElement('i');
    mist.className = 'mist'; mist.style.transform = `translate(${cx}px,${y1.toFixed(2)}px)`; mist.append(m); sp.append(mist);
    play(m, [{opacity: 0, transform: 'scale(.55)', easing: eOut}, {opacity: .9, transform: 'scale(1)', offset: .3, easing: eIO}, {opacity: 0, transform: 'scale(1.35)'}], MIST, T, 'both');
  }
  // 线头 / 布屑：每次合拢在刃尖两侧各飞出一根线头（弧线：先上扬再落下）；末剪多飞 5 根线头 + 2 片布屑。只动 transform / opacity
  let seed = 11; const rnd = () => (seed = (seed * 9301 + 49297) % 233280) / 233280;
  const fly = (x, yy, at, n, cloth, life) => {
    for (let i = 0; i < n; i++) {
      const side = i % 2 ? 1 : -1, b = document.createElement('i'); b.className = cloth && i < 2 ? 'bit cloth' : 'bit';
      const dx = side * (14 + rnd() * (cloth ? 46 : 26)), up = -(6 + rnd() * 14), fall = 18 + rnd() * 26, r0 = rnd() * 180, r1 = r0 + side * (90 + rnd() * 160);
      const at0 = `translate(${x.toFixed(1)}px,${yy.toFixed(1)}px) rotate(${r0.toFixed(0)}deg)`;
      b.style.transform = at0; sp.append(b);
      play(b, [{opacity: 0, transform: at0, easing: eOut},
               {opacity: 1, offset: .12, transform: `translate(${(x + dx * .35).toFixed(1)}px,${(yy + up).toFixed(1)}px) rotate(${((r0 + r1) / 2).toFixed(0)}deg)`, easing: 'linear'},
               {opacity: .8, offset: .55, transform: `translate(${(x + dx * .8).toFixed(1)}px,${(yy + up * .4 + fall * .45).toFixed(1)}px) rotate(${r1.toFixed(0)}deg)`, easing: eExit},
               {opacity: 0, transform: `translate(${(x + dx).toFixed(1)}px,${(yy + fall).toFixed(1)}px) rotate(${(r1 + side * 30).toFixed(0)}deg)`}], life, at, 'both');
    }
  };
  snips.forEach(([at, yy], i) => (i < snips.length - 1 ? fly(cx, Math.min(yy, H - 8), at, 2, false, SLOW) : fly(cx, H - 10, at, 7, true, ENTER)));
}
window.SHEARS.then(splashCut, () => splashCut(null)).catch(() => {});   // 启动画面出错只少一把剪刀，不影响应用
}
