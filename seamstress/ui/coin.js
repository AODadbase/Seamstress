// SS币（分镜 C.7 / §3：珍珠银四孔纽扣 + 细金边；币 = 线）。四个尺寸：14 / 18 / 28 / 64。
// 线 = 两道平行的 --bow 线（"="）= 线的库存；赚币 = 缝紧一针（≤ 400ms），花币 = 线被抽走再缝回（≤ 620ms，不画剪刀）。
// 14px 只画四个孔（< 20px 规则）；18px 是胶囊里的币，保留两道 ~0.9px 的线，抽线 / 缝线动画才有东西可动（U1 偏差，见 gates/U1.md）。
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
    + '<radialGradient id="coin-nacre" cx=".7" cy=".75" r=".6"><stop offset="0" style="stop-color:var(--lavender);stop-opacity:.35"/><stop offset="1" style="stop-color:var(--lavender);stop-opacity:0"/></radialGradient>'
    + '</defs>';
  document.body.append(d);
}

// viewBox 0 0 64 64，r = 30；所有几何按 gwen33.coin（r3.3 已批）换算。px = 1 个屏幕像素在 viewBox 里的长度
function svg(size = 18, o = {}) {
  ensureDefs();
  const px = 64 / size, r = 30, c = 32, h = r * .34;
  const hr = Math.max(r * .13, 1.1 * px), rim = Math.max(r * .09, .9 * px);
  const lines = size >= 18 && o.lines !== false;
  const lw = Math.max(r * .16, .9 * px);
  let s = '';
  if (size >= 64) s += `<ellipse cx="${c + 1.5}" cy="${c + 3}" rx="${r}" ry="${r * .96}" fill="var(--bg-deep)" opacity=".35"/>`;   // 线影（落在布上）
  s += `<circle cx="${c}" cy="${c}" r="${r}" fill="url(#coin-pearl)" stroke="var(--gold)" stroke-width="${f2(rim)}"/>`;
  if (size >= 28) s += `<circle cx="${c}" cy="${c}" r="${r}" fill="url(#coin-nacre)"/>`;
  s += `<circle cx="${c}" cy="${c}" r="${f2(r * .74)}" fill="none" stroke="var(--silver-lo)" stroke-width="${f2(Math.max(r * .05, .6 * px))}"/>`;
  if (size >= 64) {                                              // 边缘斜面：左上亮弧、右下暗弧（只在 64）
    const a = (rr, a0, a1) => { const p = x => [c + rr * Math.cos(x * Math.PI / 180), c + rr * Math.sin(x * Math.PI / 180)];
      const [x0, y0] = p(a0), [x1, y1] = p(a1); return `M${f2(x0)} ${f2(y0)}A${rr} ${rr} 0 0 1 ${f2(x1)} ${f2(y1)}`; };
    s += `<path d="${a(r - 2.6, 195, 255)}" fill="none" stroke="var(--mist)" stroke-opacity=".8" stroke-width="1.4" stroke-linecap="round"/>`
      + `<path d="${a(r - 2.6, 15, 75)}" fill="none" stroke="var(--silver-lo)" stroke-opacity=".7" stroke-width="1.4" stroke-linecap="round"/>`;
  }
  for (const [dx, dy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]])
    s += `<circle cx="${f2(c + dx * h)}" cy="${f2(c + dy * h)}" r="${f2(hr)}" fill="var(--bg-deep)"/>`;
  if (lines) {
    // "="：两道平行线，pathLength=1 → 动画只改 stroke-dashoffset（0 = 缝满，1 = 抽空）
    for (const dy of [-1, 1])
      s += `<line class="coin-th coin-th${dy < 0 ? 'a' : 'b'}" x1="${f2(c - h)}" y1="${f2(c + dy * h)}" x2="${f2(c + h)}" y2="${f2(c + dy * h)}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0"`
        + ` stroke="var(--bow)" stroke-width="${f2(lw)}" stroke-linecap="round"/>`;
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
  live: cap.querySelector('.coin-live'), a: cap.querySelector('.coin-tha'), b: cap.querySelector('.coin-thb')});
const lvl = () => (window.MO && MO.level ? MO.level() : 'off');
const D = () => (window.MO && MO.D) || {};
const EASE = {out: 'cubic-bezier(.23,1,.32,1)', sew: 'cubic-bezier(.6,.1,.3,1)', exit: 'cubic-bezier(.3,0,.8,.15)', inOut: 'cubic-bezier(.77,0,.175,1)'};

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
    cap._dt = setTimeout(() => { p.delta.style.opacity = 0; }, d.hold || 1600);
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

// 赚币：缝紧一针。0 币下沉 1px（--d-anticip）→ 60 上线重缝（--d-fast --ease-sew）→ 120 下线 → 数字滚动（--d-roll）→ "+N"
// 1 秒内连赚合并：累加到同一个 "+N"，数字从当前显示值接着滚，线只重缝一次。
function earn(cap, amount) {
  const lv = lvl(), d = D(), now = performance.now();
  const merge = cap._earnAt && now - cap._earnAt < 1000;
  const shown = merge ? cap._earnSum + amount : amount;
  const from = cap._bal, fromShown = merge && cap._roll && Number.isFinite(cap._disp) ? cap._disp : from;   // 合并：数字从当前显示值接着滚
  settle(cap);
  setBalance(cap, from + amount);
  cap._earnAt = now; cap._earnSum = shown;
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
  const sink = d.anticip, an = cap._an;
  an.push(p.coin.animate([{transform: 'none'}, {transform: 'translateY(1px)', offset: sink / (sink + d.fast)}, {transform: 'none'}],
    {duration: sink + d.fast, easing: EASE.out}));
  if (!merge && p.a) {
    an.push(p.a.animate([{strokeDashoffset: 1}, {strokeDashoffset: 0}], {duration: d.fast, delay: sink, easing: EASE.sew, fill: 'backwards'}));
    an.push(p.b.animate([{strokeDashoffset: 1}, {strokeDashoffset: 0}], {duration: d.fast, delay: sink * 2, easing: EASE.sew, fill: 'backwards'}));
  }
  showDelta(cap, txt, 'up', lv);
  return roll(cap, fromShown, cap._bal, d.roll, 'var(--ok)').then(() => { if (!cap._roll) p.num.style.color = ''; });
}

// 花币 / 下注：线被抽走再缝回。0 两道线依次抽走（--d-fold --ease-exit，第二道晚 --d-anticip）→ 120 币 translateY(2px) + opacity .7（--d-fast）
// → 数字向下滚（--d-roll，--danger 70%）→ 360 两道线重新缝上（--d-base --ease-sew），币回位。总长 360 + 220 = 580 ≤ 620。
function spend(cap, amount) {
  const lv = lvl(), d = D(), from = cap._bal;
  settle(cap);
  cap._earnAt = 0;
  setBalance(cap, from - amount);
  announce(cap, -amount);
  const p = parts(cap), txt = '−' + fmt(amount);
  if (lv === 'off') { p.num.textContent = fmt(cap._bal); showDelta(cap, txt, 'down', lv); return Promise.resolve(); }
  if (lv === 'lite') {
    p.num.textContent = fmt(cap._bal);
    cap._an.push(p.num.animate([{color: 'var(--danger)'}, {color: 'var(--danger)', offset: .8}, {color: 'var(--text)'}], {duration: d.lite + d.hold, easing: 'linear'}));
    showDelta(cap, txt, 'down', lv); return Promise.resolve();
  }
  const an = cap._an, out = d.fold, back = 360, tot = back + d.base;
  if (p.a) for (const [ln, dl] of [[p.a, 0], [p.b, d.anticip]]) {
    an.push(ln.animate([
      {strokeDashoffset: 0, easing: EASE.exit}, {strokeDashoffset: -1, offset: (dl + out) / tot},
      {strokeDashoffset: 1, offset: back / tot, easing: EASE.sew}, {strokeDashoffset: 0}], {duration: tot, delay: 0}));
  }
  an.push(p.coin.animate([
    {transform: 'none', opacity: 1}, {transform: 'none', opacity: 1, offset: d.fold / tot, easing: EASE.out},
    {transform: 'translateY(2px)', opacity: .7, offset: (d.fold + d.fast) / tot}, {transform: 'translateY(2px)', opacity: .7, offset: back / tot, easing: EASE.sew},
    {transform: 'none', opacity: 1}], {duration: tot}));
  showDelta(cap, txt, 'down', lv);
  return roll(cap, from, cap._bal, d.roll, 'color-mix(in srgb,var(--danger) 70%,var(--text))').then(() => MO.wait(tot - d.roll)).then(() => { if (!cap._roll) p.num.style.color = ''; });
}

const css = document.createElement('style');
css.textContent = `
.coin{display:inline-block;flex:none;line-height:0;vertical-align:-.15em}
.coin>svg{display:block;overflow:visible}
.coin-svg{overflow:visible}
.coin-cap{position:relative;isolation:isolate;display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 18px 0 8px;color:var(--text);
  font:600 13px/1 var(--sans);font-variant-numeric:tabular-nums}
/* 燕尾剪口只裁底布（::before），"+N / −N" 文字在胶囊下方不被裁掉（U1 联系表 F3-coin-spend r1） */
.coin-cap::before{content:"";position:absolute;inset:0;z-index:-1;background:var(--surface-3);border-radius:var(--r-sm) 0 0 var(--r-sm);
  clip-path:polygon(0 0,100% 0,calc(100% - 8px) 50%,100% 100%,0 100%)}
.coin-cap .coin-svg{flex:none}
.coin-num{position:relative;min-width:2ch;text-align:right}
.coin-num::after{content:"";position:absolute;left:0;right:0;bottom:-4px;border-bottom:1.5px dashed var(--gwen);opacity:.9}
.coin-delta{position:absolute;right:-2px;top:100%;margin-top:3px;font:600 11px/1 var(--sans);font-style:normal;opacity:0;pointer-events:none;white-space:nowrap}
.coin-delta.up{color:var(--ok)}.coin-delta.down{color:var(--danger)}
.coin-live{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
`;
document.head.append(css);

window.COIN = {svg, el, capsule, earn, spend, settle, SIZES, ensureDefs};
}
