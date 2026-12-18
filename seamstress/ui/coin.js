// SS币（分镜 C.7 / §3：珍珠四孔纽扣 + 发丝金边；币 = 线）。四个尺寸：14 / 18 / 28 / 64。
// 线 = 两道平行的 --bow 线 = 线的库存；赚币 = 缝紧一针（≤ 400ms），花币 = 线被抽走再缝回（≤ 620ms，不画剪刀）。
// U1-fix 几何（gate U1 Improver §2，SKILL §4 币规则）：孔距 r×.28，整组孔和线旋转 −18°（斜着的两针，不再是排版的"="）；
//   线 = 两股细线：底股 --bow 宽 max(r×.07, .9px)，≥ 28px 叠一股 0.6 的 --gwen-lo 捻纹（dasharray 1.2 .8）+ 0.8 偏移的 --bg-deep .3 投影；
//   线是孔心到孔心的二次曲线，中段下垂 0.8；先画线、再画孔，线头钻进孔里，孔沿 --silver-lo、孔心露一个 --bow 小点；
//   珍珠层（≥ 28px）：两道同心生长纹 + 一条静止的斜向虹彩带（--gwen-hi → --lavender → --mist，.18）；金边降到 0.75px 发丝线。
// 14px 只画四个孔（< 20px 规则）；18px 是胶囊里的币，保留两道 ~0.9px 的线（同样 −18°），抽线 / 缝线动画才有东西可动。
// 颜色只来自 token；时长只来自 MO.D（:root 的 --d-*）；档位只问 MO.level()。不做翻面、扫光、闪金（I8 / I10–I12）。
{
const NS = 'http://www.w3.org/2000/svg';
const SIZES = [14, 18, 28, 64];
const f2 = n => Math.round(n * 100) / 100;
const tr = (k, a) => (typeof t === 'function' ? t(k, a) : k);

function ensureDefs() {
  if (document.getElementById('coin-defs')) return;
  const d = document.createElementNS(NS, 'svg');
  d.id = 'coin-defs'; d.setAttribute('width', 0); d.setAttribute('height', 0); d.setAttribute('aria-hidden', 'true');
  d.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
  // 珍珠：左上 --mist 高光 → --silver → --silver-lo；再叠一层很淡的 --lavender 晕（珍珠的虹彩，静止）
  d.innerHTML = '<defs>'
    + '<radialGradient id="coin-pearl" cx=".36" cy=".3" r=".85"><stop offset="0" style="stop-color:var(--mist)"/><stop offset=".55" style="stop-color:var(--silver)"/><stop offset="1" style="stop-color:var(--silver-lo)"/></radialGradient>'
    + '<linearGradient id="coin-iris" x1="0" y1="0" x2="1" y2="1"><stop offset=".18" style="stop-color:var(--gwen-hi);stop-opacity:0"/>'
    + '<stop offset=".38" style="stop-color:var(--gwen-hi)"/><stop offset=".52" style="stop-color:var(--lavender)"/><stop offset=".66" style="stop-color:var(--mist)"/>'
    + '<stop offset=".84" style="stop-color:var(--mist);stop-opacity:0"/></linearGradient>'
    + '</defs>';
  document.body.append(d);
}

// viewBox 0 0 64 64，r = 30。px = 1 个屏幕像素在 viewBox 里的长度
const TILT = -18 * Math.PI / 180;
function svg(size = 18, o = {}) {
  ensureDefs();
  const px = 64 / size, r = 30, c = 32, h = r * .28;
  const hr = Math.max(r * (size >= 28 ? .115 : .13), 1.1 * px), rim = Math.max(.75 * px, .6);
  const lines = size >= 18 && o.lines !== false, pearl = size >= 28;
  const lw = Math.max(r * .07, .9 * px);
  const rot = (dx, dy) => [f2(c + dx * Math.cos(TILT) - dy * Math.sin(TILT)), f2(c + dx * Math.sin(TILT) + dy * Math.cos(TILT))];
  const holes = [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([dx, dy]) => rot(dx * h, dy * h));
  const arcP = (rr, a0, a1) => { const p = x => [c + rr * Math.cos(x * Math.PI / 180), c + rr * Math.sin(x * Math.PI / 180)];
    const [x0, y0] = p(a0), [x1, y1] = p(a1); return `M${f2(x0)} ${f2(y0)}A${rr} ${rr} 0 0 1 ${f2(x1)} ${f2(y1)}`; };
  let s = '';
  if (size >= 64) s += `<ellipse cx="${c + 1.5}" cy="${c + 3}" rx="${r}" ry="${r * .96}" fill="var(--bg-deep)" opacity=".35"/>`;   // 币影（落在布上）
  s += `<circle cx="${c}" cy="${c}" r="${r}" fill="url(#coin-pearl)" stroke="var(--gold)" stroke-width="${f2(rim)}"/>`;
  if (pearl) {                                                   // 珍珠层：生长纹 + 静止虹彩带
    s += `<circle cx="${c}" cy="${c}" r="${r}" fill="url(#coin-iris)" opacity=".18"/>`
      + `<circle cx="${c}" cy="${c}" r="${f2(r * .55)}" fill="none" stroke="var(--lavender)" stroke-opacity=".12" stroke-width="${f2(Math.max(.8, .5 * px))}"/>`
      + `<circle cx="${c}" cy="${c}" r="${f2(r * .85)}" fill="none" stroke="var(--mist)" stroke-opacity=".18" stroke-width="${f2(Math.max(.8, .5 * px))}"/>`;
  }
  s += `<circle cx="${c}" cy="${c}" r="${f2(r * .74)}" fill="none" stroke="var(--silver-lo)" stroke-width="${f2(Math.max(r * .04, .6 * px))}"/>`;
  if (size >= 28) s += `<path d="${arcP(r * .7, 200, 340)}" fill="none" stroke="var(--silver-lo)" stroke-opacity=".5" stroke-width="${f2(Math.max(1.2, .7 * px))}" stroke-linecap="round"/>`;   // 凹盘上沿内阴影
  if (size >= 64) {                                              // 边缘斜面：左上亮弧、右下暗弧（只在 64）
    s += `<path d="${arcP(r - 2.6, 195, 255)}" fill="none" stroke="var(--mist)" stroke-opacity=".8" stroke-width="1.4" stroke-linecap="round"/>`
      + `<path d="${arcP(r - 2.6, 15, 75)}" fill="none" stroke="var(--silver-lo)" stroke-opacity=".7" stroke-width="1.4" stroke-linecap="round"/>`;
  }
  if (lines) {
    // 两道平行线（上：孔 0→1，下：孔 2→3），孔心到孔心的二次曲线，中段下垂 0.8（转 −18° 后的"下"）。
    // 底股 pathLength=1 → 抽线 / 缝线动画只改 stroke-dashoffset（0 = 缝满，1 = 抽空）；.coin-hl 是赚币时走过的一个针脚亮点（静止时不可见）
    const sag = rot(0, .8), sx = sag[0] - c, sy = sag[1] - c;
    for (const [k, a, b] of [['a', holes[0], holes[1]], ['b', holes[2], holes[3]]]) {
      const mx = f2((a[0] + b[0]) / 2 + 2 * sx), my = f2((a[1] + b[1]) / 2 + 2 * sy), d = `M${a[0]} ${a[1]}Q${mx} ${my} ${b[0]} ${b[1]}`;
      s += `<g class="coin-thg coin-thg${k}">`
        + (pearl ? `<path class="coin-sh" d="${d}" transform="translate(.8 .8)" fill="none" stroke="var(--bg-deep)" stroke-opacity=".3" stroke-width="${f2(lw)}"/>` : '')
        + `<path class="coin-th coin-th${k}" d="${d}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0" fill="none" stroke="var(--bow)" stroke-width="${f2(lw)}"/>`
        + (pearl ? `<path class="coin-tw" d="${d}" fill="none" stroke="var(--gwen-lo)" stroke-width=".6" stroke-dasharray="1.2 .8"/>` : '')
        + `<path class="coin-hl" d="${d}" pathLength="1" stroke-dasharray=".16 1.2" stroke-dashoffset=".16" fill="none" stroke="var(--mist)" stroke-width="${f2(lw * .8)}" stroke-linecap="round" opacity="0"/></g>`;
    }
  }
  // 孔画在线上面：线头钻进孔里（孔沿 --silver-lo 盖住线头，孔心露一个 --bow 小点 = 线从孔里出来）
  for (const [x, y] of holes) {
    s += `<circle cx="${x}" cy="${y}" r="${f2(hr)}" fill="var(--bg-deep)"/>`;
    if (lines && size >= 28) s += `<circle cx="${x}" cy="${y}" r="${f2(hr)}" fill="none" stroke="var(--silver-lo)" stroke-width=".8"/><circle cx="${x}" cy="${y}" r="${f2(hr * .38)}" fill="var(--bow)"/>`;
  }
  return `<svg class="coin-svg" viewBox="0 0 64 64" width="${size}" height="${size}" aria-hidden="true" focusable="false">${s}</svg>`;
}
function el(size = 18, o = {}) {
  const e = document.createElement('span');
  e.className = 'coin c' + size; e.innerHTML = svg(size, o);
  if (o.label) { e.setAttribute('role', 'img'); e.setAttribute('aria-label', o.label); } else e.setAttribute('aria-hidden', 'true');
  return e;
}

// ---------- 币胶囊：18px 币 + 余额（tabular-nums）+ 余额下 --gwen 平针（我的钱）+ 右端燕尾剪口 + "+N / −N" 文字 ----------
const fmt = n => Math.round(n).toLocaleString();
function capsule(balance = 0) {
  const e = document.createElement('span');
  e.className = 'coin-cap';
  e.innerHTML = `${svg(18)}<span class="coin-num">${fmt(balance)}</span><i class="coin-delta" aria-hidden="true"></i><span class="coin-live" aria-live="polite"></span>`;
  e._bal = balance;
  e.setAttribute('role', 'group');
  e.setAttribute('aria-label', `${tr('coin_balance')} ${fmt(balance)}`);
  return e;
}
const parts = cap => ({coin: cap.querySelector('.coin-svg'), num: cap.querySelector('.coin-num'), delta: cap.querySelector('.coin-delta'),
  live: cap.querySelector('.coin-live'), a: cap.querySelector('.coin-tha'), b: cap.querySelector('.coin-thb'),
  ga: cap.querySelector('.coin-thga'), gb: cap.querySelector('.coin-thgb')});
const lvl = () => (window.MO && MO.level ? MO.level() : 'off');
// 时长 / 缓动只来自 :root（MO.D / MO.EC；没有 MO 时直接读 --d-* / --ease-*）。JS 里不写字面毫秒和 cubic-bezier（Tester 重要 2）
const css$ = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const D = () => (window.MO && MO.D) || new Proxy({}, {get: (_, k) => parseFloat(css$('--d-' + String(k).replace(/[A-Z]/g, c => '-' + c.toLowerCase()))) || 0});
const EC = () => (window.MO && MO.EC) || {};
const now = () => (window.MO && MO.now ? MO.now() : 0);             // 共享时钟（冻结时钟时合并窗口也冻结；Tester 一般 13）

// 打断：上一段动画直接跳到终态（数字、线、位置），再开始新的
function settle(cap) {
  (cap._an || []).forEach(a => { try { a.finish(); } catch (_) { a.cancel(); } });
  cap._an = [];
  if (cap._roll) { cap._roll.stop = true; cap._roll = null; }
  const p = parts(cap);
  p.num.textContent = fmt(cap._bal); p.num.style.color = '';
}
function setBalance(cap, n) {
  cap._bal = n;
  cap.setAttribute('aria-label', `${tr('coin_balance')} ${fmt(n)}`);
}
function announce(cap, delta) {
  const p = parts(cap);
  p.live.textContent = `${tr('coin_name')} ${delta > 0 ? '+' : '−'}${fmt(Math.abs(delta))} · ${tr('coin_balance')} ${fmt(cap._bal)}`;
}
// "+N / −N" 文字：opacity 进 → 停 --d-hold → 出 --d-base（lite 进场 --d-lite；off 静态停 --d-hold）
function showDelta(cap, txt, cls, lv) {
  const d = D(), p = parts(cap);
  p.delta.textContent = txt; p.delta.className = 'coin-delta ' + cls;
  if (lv === 'off') {
    p.delta.style.opacity = 1; clearTimeout(cap._dt);
    cap._dt = setTimeout(() => { p.delta.style.opacity = 0; }, d.hold);
    return;
  }
  const inD = lv === 'lite' ? d.lite : d.fast, tot = inD + d.hold + d.base;
  cap._an.push(p.delta.animate([{opacity: 0}, {opacity: 1, offset: inD / tot}, {opacity: 1, offset: (inD + d.hold) / tot}, {opacity: 0}],
    {duration: tot, easing: 'linear', fill: 'none'}));
}
// 数字滚动（--d-roll）：走共用时钟，可被打断
function roll(cap, from, to, dur, color) {
  const p = parts(cap), job = {stop: false};
  cap._disp = from;
  cap._roll = job;
  if (color) p.num.style.color = color;
  return MO.tween(dur, k => { if (!job.stop) { cap._disp = from + (to - from) * k; p.num.textContent = fmt(cap._disp); } }, MO.E.out).then(() => {
    if (job.stop) return;
    p.num.textContent = fmt(to); cap._roll = null;
  });
}

// 赚币：缝紧一针。0 币下沉 1px（--d-anticip）→ 60 上线走过一个针脚亮点（--d-fast --ease-sew）→ 120 下线 → 数字滚动（--d-roll）→ "+N"
// 两道线始终可见（U1-fix，Tester 重要 4：r1 用 fill:backwards 让线在第 0 帧消失，读成"先失去再得到"，和花币的抽线撞形）。
// --d-coin-merge 内连赚合并：累加到同一个 "+N"，数字从当前显示值接着滚，针脚亮点只走一次。
function earn(cap, amount) {
  const lv = lvl(), d = D(), t0 = now();
  const merge = cap._earnAt != null && t0 - cap._earnAt < d.coinMerge;
  const shown = merge ? cap._earnSum + amount : amount;
  const from = cap._bal, fromShown = merge && cap._roll && Number.isFinite(cap._disp) ? cap._disp : from;   // 合并：数字从当前显示值接着滚
  settle(cap);
  setBalance(cap, from + amount);
  cap._earnAt = t0; cap._earnSum = shown;
  announce(cap, shown);
  const p = parts(cap), txt = '+' + fmt(shown);
  p.num.textContent = fmt(fromShown);                            // settle 写的是旧终值；合并时不要往回跳
  if (lv === 'off') { p.num.textContent = fmt(cap._bal); showDelta(cap, txt, 'up', lv); return Promise.resolve(); }
  if (lv === 'lite') {
    p.num.textContent = fmt(cap._bal);
    cap._an.push(p.num.animate([{color: 'var(--ok)'}, {color: 'var(--ok)', offset: .8}, {color: 'var(--text)'}], {duration: d.lite + d.hold, easing: 'linear'}));
    showDelta(cap, txt, 'up', lv); return Promise.resolve();
  }
  // full
  const sink = d.anticip, an = cap._an, ec = EC();
  an.push(p.coin.animate([{transform: 'none', easing: ec.out}, {transform: 'translateY(1px)', offset: sink / (sink + d.fast), easing: ec.out}, {transform: 'none'}],
    {duration: sink + d.fast, easing: 'linear'}));
  if (!merge && p.ga) {
    // 针脚亮点：静止时 opacity 0，动画前后都和静止帧一致（fill:none），第 0 帧不跳
    [p.ga, p.gb].forEach((g, i) => an.push(g.querySelector('.coin-hl').animate([
      {strokeDashoffset: .16, opacity: 0, easing: ec.sew}, {opacity: 1, offset: .2}, {opacity: 1, offset: .8}, {strokeDashoffset: -1, opacity: 0}],
      {duration: d.fast, delay: sink * (i + 1), easing: 'linear', fill: 'none'})));
  }
  showDelta(cap, txt, 'up', lv);
  return roll(cap, fromShown, cap._bal, d.roll, 'var(--ok)').then(() => { if (!cap._roll) p.num.style.color = ''; });
}

// 花币 / 下注：线被抽走再缝回。0 两道线依次抽走（--d-fold --ease-exit，第二道晚 --d-anticip）→ 120 币 translateY(2px) + opacity .7（--d-fast）
// → 数字向下滚（--d-roll，--danger 70%）→ back 两道线重新缝上（--d-base --ease-sew），币回位。
// back = --d-fold + --d-fast + --stagger = 300（U1-fix，Tester 一般 7：r1 的 360 让数字滚完后有 ~200ms 什么都不动）；总长 300 + 220 = 520 ≤ 620。
const JUMP = .001;
function spend(cap, amount) {
  const lv = lvl(), d = D(), from = cap._bal;
  settle(cap);
  cap._earnAt = null;
  setBalance(cap, from - amount);
  announce(cap, -amount);
  const p = parts(cap), txt = '−' + fmt(amount);
  if (lv === 'off') { p.num.textContent = fmt(cap._bal); showDelta(cap, txt, 'down', lv); return Promise.resolve(); }
  if (lv === 'lite') {
    p.num.textContent = fmt(cap._bal);
    cap._an.push(p.num.animate([{color: 'var(--danger)'}, {color: 'var(--danger)', offset: .8}, {color: 'var(--text)'}], {duration: d.lite + d.hold, easing: 'linear'}));
    showDelta(cap, txt, 'down', lv); return Promise.resolve();
  }
  const an = cap._an, ec = EC(), out = d.fold, back = d.fold + d.fast + d.stagger, tot = back + d.base;
  if (p.a) for (const [ln, g, dl] of [[p.a, p.ga, 0], [p.b, p.gb, d.anticip]]) {
    an.push(ln.animate([
      {strokeDashoffset: 0, easing: ec.exit}, {strokeDashoffset: -1, offset: (dl + out) / tot},
      // 抽空段停在 −1，到 back 才跳到 +1（同为"抽空"），再缝回 0。dasharray 周期是 2，−1 → +1 直接插值会经过 0（缝满），
      // 读成线闪回一次（gate U1 复审条件 1）。JUMP 是一帧的偏移量，两帧之间不跨过 0；这一段用 steps(1, end) 精确跳变（Amendment 7 / gate U2 第 9 条）。
      {strokeDashoffset: -1, offset: back / tot - JUMP, easing: 'steps(1, end)'}, {strokeDashoffset: 1, offset: back / tot, easing: ec.sew},
      {strokeDashoffset: 0}], {duration: tot, easing: 'linear'}));
    // 捻纹和投影跟着底股一起被抽走、缝回（只改 opacity）
    g.querySelectorAll('.coin-tw,.coin-sh').forEach(x => an.push(x.animate([
      {opacity: 1, easing: ec.exit}, {opacity: 0, offset: (dl + out) / tot}, {opacity: 0, offset: back / tot, easing: ec.sew}, {opacity: 1}], {duration: tot, easing: 'linear'})));
  }
  an.push(p.coin.animate([
    {transform: 'none', opacity: 1}, {transform: 'none', opacity: 1, offset: d.fold / tot, easing: ec.out},
    {transform: 'translateY(2px)', opacity: .7, offset: (d.fold + d.fast) / tot}, {transform: 'translateY(2px)', opacity: .7, offset: back / tot, easing: ec.sew},
    {transform: 'none', opacity: 1}], {duration: tot, easing: 'linear'}));
  showDelta(cap, txt, 'down', lv);
  return roll(cap, from, cap._bal, d.roll, 'color-mix(in srgb,var(--danger) 70%,var(--text))').then(() => MO.wait(tot - d.roll)).then(() => { if (!cap._roll) p.num.style.color = ''; });
}

// 价值流动的币版（plan C.7"购买名人堂称号 / 单挑赢币"；词汇表"价值流动"）：一枚 size px 币从 from 沿二次贝塞尔弧线
// （控制点在两点上方 lift px）飞到 to，--d-flight --ease-in-out；落点 scale(1→.6) + 淡出 --d-fast。走共享时钟（__moAdv 可推进），
// 结束即移除节点。只在 full 档；lite / off 不飞（数字变化照常由胶囊负责）。
function fly(from, to, o = {}) {
  if (lvl() !== 'full' || !from || !to || !window.MO) return Promise.resolve();
  const c = r => { const b = r.getBoundingClientRect ? r.getBoundingClientRect() : r; return {x: b.left + b.width / 2, y: b.top + b.height / 2}; };
  const a = c(from), b = c(to), size = o.size || 28, d = D(), ec = EC();
  if (!(a.x || a.y) || !(b.x || b.y)) return Promise.resolve();
  const e = el(size); e.classList.add('coin-fly');
  e.style.cssText = `position:fixed;left:0;top:0;z-index:96;pointer-events:none;margin:${-size / 2}px 0 0 ${-size / 2}px;transform:translate(${a.x}px,${a.y}px)`;
  document.body.append(e);
  const cx = (a.x + b.x) / 2, cy = Math.min(a.y, b.y) - (o.lift == null ? 80 : o.lift);
  const at = k => [(1 - k) * (1 - k) * a.x + 2 * (1 - k) * k * cx + k * k * b.x, (1 - k) * (1 - k) * a.y + 2 * (1 - k) * k * cy + k * k * b.y];
  return MO.tween(d.flight, k => { const [x, y] = at(k); e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; }, MO.E.inOut)
    .then(() => { e.animate([{transform: `translate(${b.x}px,${b.y}px) scale(1)`, opacity: 1}, {transform: `translate(${b.x}px,${b.y}px) scale(.6)`, opacity: 0}],
      {duration: d.fast, easing: ec.out || 'linear', fill: 'forwards'}); return MO.wait(d.fast); })      // 结束按共享时钟等（__moAdv 可推进）
    .then(() => e.remove());
}

const css = document.createElement('style');
css.textContent = `
.coin{display:inline-block;flex:none;line-height:0;vertical-align:-.15em}
.coin>svg{display:block;overflow:visible}
.coin-svg{overflow:visible}
.coin-cap{position:relative;isolation:isolate;display:inline-flex;align-items:center;gap:6px;height:calc(var(--cap-half) * 2px);padding:0 18px 0 8px;color:var(--text);
  font:var(--fw-semibold) var(--fs-md)/1 var(--sans);font-variant-numeric:tabular-nums}
/* 燕尾剪口只裁底布（::before / ::after），"+N / −N" 文字在胶囊下方不被裁掉（U1 联系表 F3-coin-spend r1）。
   BACKLOG-2.2 0-c（ui-skill §2.3）：clip-path 会把 inset box-shadow 描边一起裁掉（右边被裁没、燕尾两条斜边从来没有边），
   所以描边 = 两层之差：::before 用描边色、和外形同一个燕尾 polygon；::after 是底布，inset 1px（= 描边宽），燕尾各顶点按斜边法线内缩 1px。
   几何全部由三个数推出（无单位，px）：--cap-notch 燕尾深 8、--cap-half 半高 14（height = 2 × --cap-half）、
   --cap-k = 斜边法线内缩 1px 时的水平位移 = √(notch² + half²) / half = √(8² + 14²) / 14 ≈ 1.152（Safari 16.4 / Chromium 111 没有 CSS sqrt()，改 notch / half 时要一起重算）。
   ::after 自己的坐标里（宽 = 外宽 − 2px）：右上 / 右下顶点 = 100% − (k + notch / half − 1)px ≈ .72px；燕尾尖 = 100% − (notch + k − 1)px ≈ 8.15px。
   描边色 --silver-lo（在 --surface-3 上 ≈ 4.5:1，原 --line-strong 白 16% 不到 1.5:1） */
.coin-cap{--cap-notch:8;--cap-half:14;--cap-k:1.152}
.coin-cap::before,.coin-cap::after{content:"";position:absolute;z-index:-1}
.coin-cap::before{inset:0;background:var(--silver-lo);border-radius:var(--r-sm) 0 0 var(--r-sm);
  clip-path:polygon(0 0,100% 0,calc(100% - var(--cap-notch) * 1px) 50%,100% 100%,0 100%)}
.coin-cap::after{inset:1px;background:linear-gradient(color-mix(in srgb,var(--surface-3) var(--weave-veil,82%),transparent) 0 0),url(assets/tex/weave.png) 0 0/128px,var(--surface-3);background-blend-mode:normal,soft-light,normal;
  border-radius:calc(var(--r-sm) - 1px) 0 0 calc(var(--r-sm) - 1px);
  clip-path:polygon(0 0,calc(100% - (var(--cap-k) + var(--cap-notch) / var(--cap-half) - 1) * 1px) 0,calc(100% - (var(--cap-notch) + var(--cap-k) - 1) * 1px) 50%,calc(100% - (var(--cap-k) + var(--cap-notch) / var(--cap-half) - 1) * 1px) 100%,0 100%)}
.coin-cap .coin-svg{flex:none}
.coin-num{position:relative;min-width:2ch;text-align:right}
.coin-num::after{content:"";position:absolute;left:0;right:0;bottom:-4px;border-bottom:1.5px dashed var(--gwen);opacity:.9}
.coin-delta{position:absolute;right:-2px;top:100%;margin-top:3px;font:var(--fw-semibold) var(--fs-xs)/1 var(--sans);font-style:normal;opacity:0;pointer-events:none;white-space:nowrap}
.coin-delta.up{color:var(--ok)}.coin-delta.down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}   /* −N 在 --surface-2 上 ≥ 4.5（Tester 一般 10） */
.coin-live{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
`;
document.head.append(css);

window.COIN = {svg, el, capsule, earn, spend, settle, fly, SIZES, ensureDefs};
}
