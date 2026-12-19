// SS币（R-007 PR B1，DESIGN-V4 §5 / V4.1：四孔纽扣币 coinSVG）。结构：外圈币边 → 平面币面（不再有珍珠渐变）→ 内圈凸起的纽扣唇 → 四个孔。
// ≥ 28px 再加一圈铣齿边（读起来像货币）和孔之间的一道交叉缝线；14–18px 只留轮廓、内唇和四孔，孔放大一些。
// 孔是真的镂空（币边、币面都是 evenodd 路径，孔里透出币后面的任何底色），深色 / 浅色底都成立，不需要"孔色"token。
// 颜色只来自现有 token：币面 --gold、铣齿 --gold、币边 / 内唇 / 缝线 --gold-lo；蓝白主题页面里（浅底）币面改 --gold-hi（= 原型浅底币面 #E2B456），
// 深蓝骨架（顶栏 / 页脚，蓝白"深蓝岛"把 --gold 指到 --bar-gold）里币面仍是 --gold，币边 / 内唇 / 缝线 = --gold-lo 和 --gold 的混色（≥ 3:1）。见下面 css 末尾。
// 动效（赚币下沉、花币下压、数字滚动、"+N / −N"、飞币）不变；旧版"币 = 线"的两道线和抽线 / 缝线动画随新币形去掉。
{
const NS = 'http://www.w3.org/2000/svg';
const f2 = n => Math.round(n * 100) / 100;
const tr = (k, a) => (typeof t === 'function' ? t(k, a) : k);

// viewBox 0 0 64 64，圆心 32。孔心 (32 ± 6.6, 32 ± 6.6)
const C = 32, HO = 6.6;
const ring = (r, cx = C, cy = C) => `M${f2(cx - r)} ${cy}a${r} ${r} 0 1 0 ${f2(2 * r)} 0a${r} ${r} 0 1 0 ${f2(-2 * r)} 0Z`;
function svg(size = 16) {
  const big = size >= 28, hr = big ? 3.4 : 4.4;
  const holes = [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, y]) => [C + x * HO, C + y * HO]);
  const cut = holes.map(([x, y]) => ring(hr, x, y)).join('');          // evenodd：孔从币边、币面里镂空
  let s = `<path class="cr" fill-rule="evenodd" d="${ring(30)}${cut}"/>`;
  if (big) {                                                          // 铣齿边：60 道短刻线落在币边那一圈上
    let d = '';
    for (let i = 0; i < 60; i++) { const a = i * Math.PI / 30, c = Math.cos(a), n = Math.sin(a);
      d += `M${f2(C + 26.6 * c)} ${f2(C + 26.6 * n)}L${f2(C + 29.4 * c)} ${f2(C + 29.4 * n)}`; }
    s += `<path class="cd" d="${d}" stroke-width=".9" opacity=".35"/>`;
  }
  s += `<path class="cf" fill-rule="evenodd" d="${ring(big ? 25.5 : 24.5)}${cut}"/>`;
  s += `<circle class="cl" cx="${C}" cy="${C}" r="18" fill="none" stroke-width="${big ? 2.4 : 3.4}"/>`;   // 纽扣唇
  if (big) {                                                          // 交叉缝线：孔沿到孔沿（孔是镂空的，线不进孔）
    const k = hr / Math.SQRT2, a = C - HO + k, b = C + HO - k;
    s += `<path class="cx" d="M${f2(a)} ${f2(a)}L${f2(b)} ${f2(b)}M${f2(b)} ${f2(a)}L${f2(a)} ${f2(b)}" stroke-width="2" opacity=".7"/>`;
  }
  return `<svg class="coin-svg" viewBox="0 0 64 64" width="${size}" height="${size}" aria-hidden="true" focusable="false">${s}</svg>`;
}
function el(size = 16, o = {}) {
  const e = document.createElement('span');
  e.className = 'coin c' + size; e.innerHTML = svg(size);
  if (o.label) { e.setAttribute('role', 'img'); e.setAttribute('aria-label', o.label); } else e.setAttribute('aria-hidden', 'true');
  return e;
}

// ---------- 币胶囊：16px 币（V4.1 顶栏 16px）+ 余额（tabular-nums）+ 余额下 --gwen 平针（我的钱）+ 右端燕尾剪口 + "+N / −N" 文字 ----------
const fmt = n => Math.round(n).toLocaleString();
function capsule(balance = 0) {
  const e = document.createElement('span');
  e.className = 'coin-cap';
  e.innerHTML = `${svg(16)}<span class="coin-num">${fmt(balance)}</span><i class="coin-delta" aria-hidden="true"></i><span class="coin-live" aria-live="polite"></span>`;
  e._bal = balance;
  e.setAttribute('role', 'group');
  e.setAttribute('aria-label', `${tr('coin_balance')} ${fmt(balance)}`);
  return e;
}
const parts = cap => ({coin: cap.querySelector('.coin-svg'), num: cap.querySelector('.coin-num'), delta: cap.querySelector('.coin-delta'),
  live: cap.querySelector('.coin-live')});
const lvl = () => (window.MO && MO.level ? MO.level() : 'off');
// 时长 / 缓动只来自 :root（MO.D / MO.EC；没有 MO 时直接读 --d-* / --ease-*）。JS 里不写字面毫秒和 cubic-bezier（Tester 重要 2）
const css$ = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const D = () => (window.MO && MO.D) || new Proxy({}, {get: (_, k) => parseFloat(css$('--d-' + String(k).replace(/[A-Z]/g, c => '-' + c.toLowerCase()))) || 0});
const EC = () => (window.MO && MO.EC) || {};
const now = () => (window.MO && MO.now ? MO.now() : 0);             // 共享时钟（冻结时钟时合并窗口也冻结；Tester 一般 13）

// 打断：上一段动画直接跳到终态（数字、位置），再开始新的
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

// 赚币：0 币下沉 1px（--d-anticip）再弹回（--d-fast）→ 数字滚动（--d-roll）→ "+N"（R-007 B1：新币形没有线，针脚亮点随之去掉）
// --d-coin-merge 内连赚合并：累加到同一个 "+N"，数字从当前显示值接着滚。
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
  showDelta(cap, txt, 'up', lv);
  return roll(cap, fromShown, cap._bal, d.roll, 'var(--ok)').then(() => { if (!cap._roll) p.num.style.color = ''; });
}

// 花币 / 下注：--d-fold 后币 translateY(2px) + opacity .7（--d-fast）→ 数字向下滚（--d-roll，--danger 70%）→ back 起币回位（--d-base --ease-sew）。
// back = --d-fold + --d-fast + --stagger = 300；总长 300 + 220 = 520 ≤ 620。（R-007 B1：新币形没有线，旧版的抽线 / 缝回随之去掉）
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
  const an = cap._an, ec = EC(), back = d.fold + d.fast + d.stagger, tot = back + d.base;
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
/* R-007 B1 四孔纽扣币的颜色（只用现有 token）：币面 / 铣齿 --gold，币边 / 内唇 / 缝线 --gold-lo。
   蓝白页面（浅底）币面换 --gold-hi（蓝白表里 = #E2B456，原型浅底币面）；深蓝骨架（顶栏 / 页脚 / 深色浮层，蓝白"深蓝岛"）里 --gold 已指向 --bar-gold，仍用 --gold */
.coin-svg .cr{fill:var(--gold-lo)}.coin-svg .cf{fill:var(--gold)}
.coin-svg .cd{stroke:var(--gold);fill:none}.coin-svg .cl,.coin-svg .cx{stroke:var(--gold-lo);fill:none}
html[data-theme="blue-white"] .coin-svg .cf,html[data-theme="blue-white"] .coin-svg .cd{fill:var(--gold-hi);stroke:var(--gold-hi)}
html[data-theme="blue-white"] .coin-svg .cd{fill:none}
html[data-theme="blue-white"] :is(header,footer,.db-tip,.db-pop) .coin-svg .cf{fill:var(--gold)}
html[data-theme="blue-white"] :is(header,footer,.db-tip,.db-pop) .coin-svg .cd{stroke:var(--gold)}
/* review S-2：蓝白深蓝岛里 --gold-lo（#7A5310）压在 --bar-surface-1（#1B2A4A）上只有 ≈ 2.1:1。不加 token：币边 / 内唇 / 缝线改用
   岛里两个现有金色的混色（--gold-lo 55% + --gold，岛里 --gold = --bar-gold #E2B456）≈ #A97F30，接近 DESIGN-V4 §5 的 #9C7430：
   在 #1B2A4A 上 ≈ 3.9:1、在胶囊底 --bar-surface-3（#263A61）上 ≈ 3.1:1（#9C7430 在胶囊底上只有 2.7:1）。要精确到稿面色值再登记 --bar-gold-lo */
html[data-theme="blue-white"] :is(header,footer,.db-tip,.db-pop) .coin-svg .cr{fill:color-mix(in srgb,var(--gold-lo) 55%,var(--gold))}
html[data-theme="blue-white"] :is(header,footer,.db-tip,.db-pop) .coin-svg :is(.cl,.cx){stroke:color-mix(in srgb,var(--gold-lo) 55%,var(--gold))}
.coin-num{position:relative;min-width:2ch;text-align:right}
.coin-num::after{content:"";position:absolute;left:0;right:0;bottom:-4px;border-bottom:1.5px dashed var(--gwen);opacity:.9}
.coin-delta{position:absolute;right:-2px;top:100%;margin-top:3px;font:var(--fw-semibold) var(--fs-xs)/1 var(--sans);font-style:normal;opacity:0;pointer-events:none;white-space:nowrap}
.coin-delta.up{color:var(--ok)}.coin-delta.down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}   /* −N 在 --surface-2 上 ≥ 4.5（Tester 一般 10） */
.coin-live{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
`;
document.head.append(css);

window.COIN = {el, capsule, earn, spend, fly};
}
