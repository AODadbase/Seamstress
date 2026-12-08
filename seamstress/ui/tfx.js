// 名人堂称号 · ID 横幅特效（U6；Amendment 8c；分镜 §6a r3.2 / r3.3，参考实现 u0/src/r3.3/tfx33.js 的移植）。
// 横幅 = 组排页一个成员的整张卡（.pt-mem）；也用在名人堂商店卡片的布样预览上（opt.swatch）。
// TFX.mount(host, id, opt) 按 ui/tfx_map.js 的一条参数建特效层（底布渐变 + 名字区遮罩、纹理、边、家族演员、光、粒子、针），
//   几何按宿主的实际尺寸参数化（参考实现是固定 520 × 80）。mount 永远先 finish 旧动画、去掉 .tfx-play（T10：播放中换称号直接到新静态）。
// TFX.play(host, trigger) 只播一次：加 .tfx-play，全部动画结束后去掉 → 回到静态标志样式（= 最后一帧）。没有任何 infinite、rAF 循环。
//   trigger = 'equip'：由缎带那一端起针、走向名字（gate U0 r3.2 Improver 改进 1），并在缎带蝴蝶结上亮一次雾环；
//   'first'：首次出现，从名字区边缘往外展开，不出雾环（雾环 = 生效）；'hover'：悬停重播（T11：fine pointer、full、300ms 意图、每次进页最多 1 次）。
// 档位只问 MO.level()：lite = 静态标志样式 opacity 0→1 --d-lite；off = 直接静态。时长全部来自 token（--d-seam / --d-hero / --d-tfx-prism）。
// 一形一义（G.5）：特效里不画 --gwen 平针虚线、粉笔虚线、--silver 缝圈、锁定横线、蕾丝外缘、纽扣孔、粉色线结、十字绣、别针。
'use strict';   // 块内函数声明不外泄到全局（index.html 内联脚本也有 tok / h 等名字）
{
const W = window, NS = 'http://www.w3.org/2000/svg';
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const f1 = n => (Math.round(n * 10) / 10).toString();
let UID = 0;
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
// 颜色 token（:root 是唯一来源；SVG 属性里不能写 var()，挂载时读成值）
let TK = null;
function tok() {
  if (TK) return TK;
  const cs = getComputedStyle(document.documentElement), g = n => cs.getPropertyValue('--' + n).trim();
  TK = {mist: g('mist'), lace: g('lace'), lav: g('lavender'), gold: g('gold'), silver: g('silver'), deep: g('bg-deep'), copper: g('tfx-copper'),
    film: [1, 2, 3, 4, 5].map(i => g('prism-' + i))};
  return TK;
}
function entry(id) {
  const M = W.TFX_MAP; if (!M || !M.T[id]) return null;
  const r = M.T[id], o = {id}; M.F.forEach((k, i) => { o[k] = r[i]; }); return o;
}

// ---------------------------------------------------------------- 纹理（SVG pattern，静态；只有 opacity / clip 会动）
function texture(kind, p, id, G, lc) {
  const {W: w, H: h, gx0, gx1} = G, c0 = p[0], c1 = p[1] || p[0], c2 = p[2] || c1, T = tok();
  const pat = (pw, ph, body, rot = 0) => `<pattern id="${id}" width="${pw}" height="${ph}" patternUnits="userSpaceOnUse"${rot ? ` patternTransform="rotate(${rot})"` : ''}>${body}</pattern>`;
  const L = (x1, y1, x2, y2, c, sw = 1, o = 1) => `<line x1="${f1(x1)}" y1="${f1(y1)}" x2="${f1(x2)}" y2="${f1(y2)}" stroke="${c}" stroke-width="${sw}" stroke-opacity="${o}"/>`;
  const Ci = (x, y, r, c, o = 1) => `<circle cx="${f1(x)}" cy="${f1(y)}" r="${r}" fill="${c}" fill-opacity="${o}"/>`;
  const X = {
    dimple: () => pat(7, 7, Ci(3.5, 3.5, 1.3, c1) + Ci(0, 0, 1.3, c1) + Ci(7, 0, 1.3, c1) + Ci(0, 7, 1.3, c1) + Ci(7, 7, 1.3, c1)),
    chalkgrid: () => pat(12, 12, L(0, 0, 12, 0, c1, .8) + L(0, 0, 0, 12, c1, .8)),
    wound: () => pat(4, 3, L(0, 1.5, 4, 1.5, c1, .9)),
    patch: () => pat(60, 40, `<rect x="6" y="6" width="44" height="28" rx="3" fill="${c1}" fill-opacity=".5"/><rect x="9" y="9" width="38" height="22" rx="2" fill="none" stroke="${c0}" stroke-width=".8"/>`),
    pinstripe: () => pat(8, 8, L(0, 0, 0, 8, c1, .8)),
    hemfold: () => pat(w, h, `<rect y="${h - 14}" width="${w}" height="14" fill="${c1}" fill-opacity=".6"/>` + L(0, h - 14, w, h - 14, c0, 1)),
    polka: () => pat(12, 12, Ci(3, 3, 2, c1) + Ci(9, 9, 2, c1)),
    ruler: () => pat(10, h, L(0, h - 10, 0, h, c1, 1) + L(5, h - 6, 5, h, c1, .8)),
    // U6（gate U0 §3.3）：裁缝划粉的三角记号，用题色线（粉笔虚线 = 未拥有，不能用作已拥有称号的常驻纹理）
    chalkmark: () => pat(46, 26, `<path d="M6 10l5 -6 5 6Z M28 22l4 -5 4 5Z" fill="none" stroke="${lc}" stroke-width="1" stroke-linejoin="round"/>`),
    knots: () => pat(28, 24, `<path d="M6 12 c4 -6 10 -6 8 0 c-2 6 4 6 8 0" fill="none" stroke="${c1}" stroke-width="1.2"/>`),
    gingham: () => pat(12, 12, `<rect width="6" height="12" fill="${c0}" fill-opacity=".6"/><rect width="12" height="6" fill="${c1}" fill-opacity=".5"/>`),
    twill: () => pat(6, 6, L(0, 6, 6, 0, c1, 1.2)),
    satin: () => pat(w, h, `<rect width="${w}" height="${h}" fill="url(#${id}-g)"/>`) + `<linearGradient id="${id}-g" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stop-color="${c1}" stop-opacity="0"/><stop offset=".55" stop-color="${c1}" stop-opacity=".9"/><stop offset=".62" stop-color="${T.mist}" stop-opacity=".7"/><stop offset=".7" stop-color="${c1}" stop-opacity="0"/></linearGradient>`,
    denim: () => pat(5, 5, L(0, 5, 5, 0, c1, 1.6) + L(-1, 1, 1, -1, c1, 1.6)),
    velvet: () => pat(3, 3, Ci(1, 1, .7, c1, .8)),
    basket: () => pat(16, 16, `<rect x="1" y="1" width="6" height="14" fill="${c1}" fill-opacity=".6"/><rect x="9" y="1" width="6" height="6" fill="${c0}" fill-opacity=".6"/><rect x="9" y="9" width="6" height="6" fill="${c1}" fill-opacity=".4"/>`),
    lacefield: () => pat(16, 14, `<path d="M0 7 q4 -7 8 0 q4 7 8 0" fill="none" stroke="${c1}" stroke-width=".9"/>` + Ci(8, 3, 1.1, c1) + Ci(0, 11, 1.1, c1) + Ci(16, 11, 1.1, c1)),
    tuft: () => pat(14, 14, `<path d="M7 7 l3 -3 M7 7 l-3 -3 M7 7 v4" stroke="${c1}" stroke-width="1"/>`),
    dartlines: () => pat(w, h, `<path d="M${f1(gx0)} 0 L${f1(gx0 + h * .6)} ${f1(h / 2)} L${f1(gx0)} ${h} M${f1(gx0 + 20)} 0 L${f1(gx0 + 20 + h * .6)} ${f1(h / 2)} L${f1(gx0 + 20)} ${h}" fill="none" stroke="${c1}" stroke-width="1.2"/>`),
    selvedge: () => pat(w, h, `<rect y="${h - 9}" width="${w}" height="9" fill="${c1}" fill-opacity=".6"/>` + Array.from({length: Math.ceil(w / 10)}, (_, i) => Ci(i * 10 + 5, h - 4.5, 1, c0)).join('')),
    weft: () => pat(4, 6, L(0, 2, 4, 2, c1, 1.4)),
    warp: () => pat(6, 4, L(2, 0, 2, 4, c1, 1.4)),
    snow: () => pat(26, 22, Ci(5, 5, 1.1, c1) + Ci(18, 14, .9, c1) + Ci(11, 19, .7, c1)),
    hex: () => pat(18, 31.2, `<path d="M9 0 L18 5.2 L18 15.6 L9 20.8 L0 15.6 L0 5.2Z M9 20.8 V31.2" fill="none" stroke="${c1}" stroke-width="1"/>`),
    chevron: () => pat(16, 12, `<path d="M0 10 L8 2 L16 10" fill="none" stroke="${c1}" stroke-width="1.6"/>`),
    scales: () => pat(12, 10, `<path d="M0 10 a6 6 0 0 1 12 0 M-6 5 a6 6 0 0 1 12 0 M6 5 a6 6 0 0 1 12 0" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    mantle: () => pat(22, h, `<path d="M11 0 C6 ${f1(h * .38)} 16 ${f1(h * .62)} 11 ${h}" fill="none" stroke="${c1}" stroke-width="2.2"/><path d="M2 0 C-1 ${f1(h * .38)} 5 ${f1(h * .62)} 2 ${h}" fill="none" stroke="${c2}" stroke-width="1"/>`),
    drawstring: () => pat(30, h, `<path d="M0 12 q15 6 30 0" fill="none" stroke="${c1}" stroke-width="1.4"/>`),
    gauze: () => pat(8, 8, L(0, 0, 8, 8, c1, .9) + L(8, 0, 0, 8, c1, .9)),
    tulle: () => pat(9, 9, `<circle cx="4.5" cy="4.5" r="2.4" fill="none" stroke="${c1}" stroke-width=".8"/>`),
    darn: () => pat(10, 10, L(0, 3, 10, 3, c1, 1.2) + L(3, 0, 3, 10, c0, 1.2)),
    pips: () => pat(22, 22, Ci(5, 5, 1.6, c1) + Ci(11, 11, 1.6, c1) + Ci(17, 17, 1.6, c1)),
    staff: () => pat(w, h, [0, 1, 2, 3, 4].map(i => L(gx0, h * .2 + i * h * .12, w, h * .2 + i * h * .12, c1, .8)).join('')),
    tarot: () => pat(40, 40, `<path d="M20 6 L23 17 L34 20 L23 23 L20 34 L17 23 L6 20 L17 17Z" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    stars: () => pat(34, 26, Ci(6, 6, .9, c1) + Ci(24, 9, 1.2, c2) + Ci(15, 20, .8, c1) + Ci(30, 22, .7, c1)),
    brocade: () => pat(28, 28, `<path d="M14 2 C20 8 20 20 14 26 C8 20 8 8 14 2Z" fill="none" stroke="${c0}" stroke-width="1.1"/><circle cx="14" cy="14" r="2" fill="${c2}"/>`),
    damask: () => pat(34, 34, `<path d="M17 1 C27 9 27 25 17 33 C7 25 7 9 17 1Z M17 9 C21 13 21 21 17 25 C13 21 13 13 17 9Z" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    satinstitch: () => pat(4, 12, L(0, 12, 4, 0, c1, 1.6)),
    capefold: () => pat(40, h, `<path d="M0 0 C14 ${f1(h * .38)} 26 ${f1(h * .38)} 40 ${h}" fill="none" stroke="${c1}" stroke-width="2"/>`),
    tapestry: () => pat(8, 8, `<rect width="4" height="4" fill="${c0}" fill-opacity=".6"/><rect x="4" y="4" width="4" height="4" fill="${c2}" fill-opacity=".6"/>`),
    quilt: () => pat(20, 20, `<path d="M10 0 L20 10 L10 20 L0 10Z" fill="none" stroke="${c2}" stroke-width="1"/>`),
    rune: () => pat(30, 26, `<path d="M5 20 L10 6 L15 20 M20 6 v14 M20 13 h6" fill="none" stroke="${c1}" stroke-width="1"/>`),
    brushed: () => pat(w, 3, L(0, 1, w, 1, c2, .5)),
    wheat: () => pat(14, 14, `<path d="M2 12 L12 2 M5 9 l-2 -3 M8 6 l-2 -3 M5 9 l3 2 M8 6 l3 2" stroke="${c1}" stroke-width="1"/>`),
    pennant: () => pat(24, h, `<path d="M0 0 L12 16 L24 0" fill="${c1}" fill-opacity=".5"/>`),
    segments5: () => pat(w, h, [0, 1, 2, 3, 4].map(i => `<rect x="${f1(gx0 + i * (w - gx0) / 5)}" y="${h - 5}" width="${f1((w - gx0) / 5 - 2)}" height="5" fill="${p[i % p.length]}"/>`).join('')),
    mosaic: () => pat(20, 20, `<rect x="1" y="1" width="8" height="8" fill="${c0}" fill-opacity=".6"/><rect x="11" y="11" width="8" height="8" fill="${c2}" fill-opacity=".6"/><rect x="11" y="1" width="8" height="8" fill="${c1}" fill-opacity=".4"/>`),
    tartan: () => pat(24, 24, `<rect x="0" y="9" width="24" height="6" fill="${c1}" fill-opacity=".5"/><rect x="9" y="0" width="6" height="24" fill="${c1}" fill-opacity=".5"/>` + L(0, 3, 24, 3, c2, 1) + L(3, 0, 3, 24, c2, 1)),
    plate: () => pat(26, 20, `<rect x="1" y="1" width="24" height="18" rx="2" fill="none" stroke="${c1}" stroke-width="1"/>` + Ci(4, 4, 1, c1) + Ci(22, 4, 1, c1) + Ci(4, 16, 1, c1) + Ci(22, 16, 1, c1)),
    ledger: () => pat(w, 10, L(0, 9, w, 9, c1, .8)),
    paper: () => pat(w, 12, L(0, 11, w, 11, c1, .7) + L(gx0, 0, gx0, 12, c2, .7)),
    wave: () => pat(40, 16, `<path d="M0 8 q10 -8 20 0 q10 8 20 0" fill="none" stroke="${c1}" stroke-width="1.4"/>`),
    veil: () => pat(6, 6, L(0, 0, 6, 0, c1, .6)),
    specimen: () => pat(30, 26, `<rect x="2" y="2" width="26" height="22" rx="2" fill="none" stroke="${c1}" stroke-width="1"/>` + Ci(15, 13, 3, c2, .7)),
    spiral: () => { const cx = (gx0 + w) / 2, cy = h / 2; let d = `M${f1(cx)} ${f1(cy)} m-4 0`; for (let i = 1; i <= 6; i++) d += ` a${4 * i} ${4 * i} 0 1 ${i % 2} ${i % 2 ? 8 * i : -8 * i} 0`; return pat(w, h, `<path d="${d}" fill="none" stroke="${c1}" stroke-width="1.1"/>`); },
    fleece: () => pat(14, 12, `<path d="M2 8 a3 3 0 1 1 5 -2 a3 3 0 1 1 5 2" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    laurel: () => pat(18, 14, `<path d="M2 12 Q9 2 16 12" fill="none" stroke="${c1}" stroke-width="1"/><ellipse cx="6" cy="7" rx="2.4" ry="1.2" transform="rotate(-40 6 7)" fill="${c1}" fill-opacity=".7"/><ellipse cx="12" cy="7" rx="2.4" ry="1.2" transform="rotate(40 12 7)" fill="${c1}" fill-opacity=".7"/>`),
    columns: () => pat(26, h, `<rect x="8" y="${f1(h * .13)}" width="8" height="${f1(h * .74)}" fill="${c1}" fill-opacity=".45"/>` + L(5, h * .13, 19, h * .13, c1, 1.4) + L(5, h * .87, 19, h * .87, c1, 1.4)),
    crenel: () => pat(20, h, `<path d="M0 1 h10 v6 h10" fill="none" stroke="${c1}" stroke-width="1.6"/>`),
    sharkskin: () => pat(4, 4, `<rect width="2" height="2" fill="${c1}" fill-opacity=".7"/><rect x="2" y="2" width="2" height="2" fill="${c2}" fill-opacity=".7"/>`),
    // U6（gate U0 §3.2）：只有颜色区分的 4 条补一种纹理
    ladder: () => pat(10, h, L(0, h * .3, 10, h * .3, c1, .9) + L(0, h * .7, 10, h * .7, c1, .9) + L(5, h * .3, 5, h * .7, c1, .8)),
    looper: () => pat(12, h, `<path d="M0 ${h - 7} c3 -6 9 -6 12 0" fill="none" stroke="${c1}" stroke-width="1"/>`),
    meander: () => pat(64, h, `<path d="M0 ${f1(h * .5)} C16 ${f1(h * .2)} 32 ${f1(h * .8)} 48 ${f1(h * .5)} S64 ${f1(h * .35)} 64 ${f1(h * .5)}" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    lattice: () => pat(16, 16, `<path d="M8 1 L15 8 L8 15 L1 8Z M8 5 L11 8 L8 11 L5 8Z" fill="none" stroke="${c1}" stroke-width=".9"/>`),
  };
  return (X[kind] || (() => pat(6, 6, L(0, 6, 6, 0, c1, 1))))();
}

// ---------------------------------------------------------------- 几何
// 圆角矩形（内缩 i）；from = 'tl' 从左上顺时针（首次出现），'rb' 从缎带那一端（右栏左沿 G.rx 的上缘）逆时针（装备，走向名字）
function rrect(G, i = 0, from = 'tl') {
  const {W: w, H: h, R} = G, r = Math.max(1, R - i);
  if (from === 'rb') {
    const x0 = Math.min(Math.max(G.rx, R + i + 2), w - R - i - 2);
    return `M${f1(x0)} ${i} H${R} A${r} ${r} 0 0 0 ${i} ${R} V${h - R} A${r} ${r} 0 0 0 ${R} ${h - i} H${w - R} A${r} ${r} 0 0 0 ${w - i} ${h - R} V${R} A${r} ${r} 0 0 0 ${w - R} ${i} H${f1(x0)}`;
  }
  return `M${R} ${i} H${w - R} A${r} ${r} 0 0 1 ${w - i} ${R} V${h - R} A${r} ${r} 0 0 1 ${w - R} ${h - i} H${R} A${r} ${r} 0 0 1 ${i} ${h - R} V${R} A${r} ${r} 0 0 1 ${R} ${i}Z`;
}
function ticks(G, i, step, f) {
  let o = '';
  for (let x = G.R + 4; x <= G.W - G.R - 4; x += step) o += f(x, i, 't') + f(x, G.H - i, 'b');
  for (let y = G.R + 4; y <= G.H - G.R - 4; y += step) o += f(i, y, 'l') + f(G.W - i, y, 'r');
  return o;
}
const NRM = {t: [0, 1], b: [0, -1], l: [1, 0], r: [-1, 0]};
// 边（r3.3 T3 / T4：白银档的边永远是连续线，针脚是画在线上的刻痕；线色 = 映射表 line，不用 --gwen、不用浅中性色）。
// U6（gate U0 Improver 改进 2）：档位也用形状区分 —— 白银 = 单轨，黄金 = 双轨（金边 + 题色内线），棱彩 = 膜边。
function edge(kind, G, ids, lc, tier) {
  const T = tok(), S = (d, c, sw, extra = '') => `<path d="${d}" fill="none" stroke="${c}" stroke-width="${sw}" ${extra}/>`;
  const P = (d, c, sw) => `<path d="${d}" fill="none" stroke="${c}" stroke-width="${sw}" stroke-linecap="round"/>`;
  const perp = (x, y, sd) => { const [dx, dy] = NRM[sd]; return `M${f1(x - dx * .9)} ${f1(y - dy * .9)} l${dx * 1.8} ${dy * 1.8} `; };
  const diag = (x, y) => `M${f1(x - 1.3)} ${f1(y - 1.3)} l2.6 2.6 `;
  const zig = y0 => { let s = `M${G.R} ${y0}`; for (let x = G.R + 2, k = 0; x <= G.W - G.R; x += 10, k++) s += ` L${x} ${k % 2 ? y0 : y0 + (y0 < G.H / 2 ? 3.5 : -3.5)}`; return s; };
  switch (kind) {
    case 'backstitch': return S(rrect(G, 2.5), lc, 1) + P(ticks(G, 2.5, 7, perp), lc, .8);
    case 'baste': return S(rrect(G, 2.5), lc, .6, 'stroke-opacity=".55"') + S(rrect(G, 2.5), lc, 1.4, 'stroke-dasharray="11 4 7 5 13 3"');
    case 'whip': case 'overcast': return S(rrect(G, 2.5), lc, 1) + P(ticks(G, 2.5, 5, diag), lc, .9);
    case 'overlock': return `<path d="${zig(2.5)} ${zig(G.H - 2.5)}" fill="none" stroke="${lc}" stroke-width="1"/>` + S(rrect(G, .5), lc, .6, 'stroke-opacity=".5"');
    case 'piped': return tier === 'silver' ? S(rrect(G, .5), lc, 1) : S(rrect(G, .5), lc, 1) + S(rrect(G, 3), lc, .8, 'stroke-opacity=".6"');
    case 'topstitch': return tier === 'silver' ? S(rrect(G, 3), lc, 1) + P(ticks(G, 3, 9, perp), lc, .7) : S(rrect(G, 3), lc, 1) + S(rrect(G, 6), lc, 1);
    case 'invisible': return S(rrect(G, .5), lc, .8, 'stroke-opacity=".7"');
    case 'darn': return S(rrect(G, 2.5), lc, 1) + P(ticks(G, 2.5, 6, (x, y, sd) => { const [dx, dy] = NRM[sd]; return `M${f1(x - dx * 1.5)} ${f1(y - dy * 1.5)} l${dx * 3} ${dy * 3} `; }), lc, .9);
    // 白银单轨：一根长线绕一圈，起针处多走一小段（线头压线头 = "长线不断"），不再画第二圈
    case 'longloop': return tier === 'silver' ? S(rrect(G, 2), lc, 1) + P(`M${G.R + 2} 2 H${G.R + 26}`, lc, 1.6) : S(rrect(G, 2), lc, 1) + S(rrect(G, 5), lc, .8, 'stroke-opacity=".7"');
    case 'selvedge': return S(rrect(G, .5), lc, 1);
    case 'gilt-hair': return S(rrect(G, .5), T.gold, 1);
    case 'gilt': return S(rrect(G, .5), T.gold, 1) + S(rrect(G, 3), lc, .8, 'stroke-opacity=".7"');
    case 'film': return S(rrect(G, .75), `url(#${ids.film})`, 1.5);
    default: return S(rrect(G, .5), lc, 1);
  }
}
// 档位标记：只在边本身不带档位形状时补（黄金 = 金色外轨，棱彩 = 膜边）；白银不补（单轨）
function tierMark(tier, EK, G, ids) {
  const T = tok();
  if (tier === 'gold' && EK !== 'gilt' && EK !== 'gilt-hair') return `<path d="${rrect(G, .5)}" fill="none" stroke="${T.gold}" stroke-width="1"/>`;
  if (tier === 'prism' && EK !== 'film') return `<path d="${rrect(G, .75)}" fill="none" stroke="url(#${ids.film})" stroke-width="1.5"/>`;
  return '';
}

// ---------------------------------------------------------------- 粒子（只在名字区和缎带之间的空列、四周 12px 晕带里生成，向外漂）
function particle(kind, c, x, y, r) {
  const T = tok(); x = f1(x); y = f1(y);
  switch (kind) {
    case 'mote': return `<circle cx="${x}" cy="${y}" r="${f1(1.1 + r * .5)}" fill="${T.mist}"/>`;
    case 'thread': case 'lint': return `<path d="M${x} ${y} q3 -4 7 -1" fill="none" stroke="${c}" stroke-width="1.1" stroke-linecap="round"/>`;
    case 'sequin': return `<circle cx="${x}" cy="${y}" r="1.8" fill="${c}"/><circle cx="${f1(x - .6)}" cy="${f1(y - .6)}" r=".6" fill="${T.mist}"/>`;
    case 'glint': case 'star': return `<path d="M${x} ${f1(y - 3)} L${f1(+x + .8)} ${y} L${x} ${f1(+y + 3)} L${f1(x - .8)} ${y}Z M${f1(x - 3)} ${y} L${x} ${f1(+y + .8)} L${f1(+x + 3)} ${y} L${x} ${f1(y - .8)}Z" fill="${kind === 'star' ? T.mist : c}"/>`;
    case 'spark': case 'streak': return `<line x1="${x}" y1="${y}" x2="${f1(+x + (kind === 'streak' ? 10 : 4))}" y2="${f1(y - (kind === 'streak' ? 0 : 2))}" stroke="${c}" stroke-width="1.3" stroke-linecap="round"/>`;
    case 'snow': return `<circle cx="${x}" cy="${y}" r="1.3" fill="${T.mist}"/>`;
    case 'ember': return `<circle cx="${x}" cy="${y}" r="1.4" fill="${c}"/>`;
    case 'voidmote': return `<circle cx="${x}" cy="${y}" r="1.5" fill="${c}" fill-opacity=".9"/>`;
    case 'bubble': return `<circle cx="${x}" cy="${y}" r="2.6" fill="none" stroke="${c}" stroke-width=".9"/>`;
    case 'clipping': return `<path d="M${x} ${y} q1.2 -1.6 3 -.6" fill="none" stroke="${c}" stroke-width="1" stroke-linecap="round"/>`;
    default: return `<circle cx="${x}" cy="${y}" r="1.2" fill="${c}"/>`;
  }
}
const DRIFT = {snow: [0, 1], ember: [0, -1], voidmote: [0, -1], mote: [0, -1], bubble: [0, -1], lint: [1, 0], spark: [1, -.6], streak: [1, 0], clipping: [0, 1], thread: [.4, 1]};

// 量名字区：整个名字组（头像 + 名字 + "你" / 离线布标 + 角色行）的文字右沿 + 12px（T12：按整组 bbox，含布标）；夹在 30%–60%
function measure(host, opt) {
  const w = host.clientWidth || 300, h = host.clientHeight || 60, hr = host.getBoundingClientRect();
  const R = parseFloat(getComputedStyle(host).borderTopLeftRadius) || 10;
  if (opt.swatch) return {W: w, H: h, R, nz: 0, nzRaw: 0, rx: w, gx0: Math.round(w * .3), gx1: w - 8};
  let right = 0;
  const textRight = el => { const rg = document.createRange(); rg.selectNodeContents(el); const r = rg.getBoundingClientRect(); return r.width ? r.right : el.getBoundingClientRect().right; };
  host.querySelectorAll(opt.nameSel || '.pt-av, .pt-mname > *, .pt-msub').forEach(e => { right = Math.max(right, e.matches('.pt-msub') ? textRight(e) : e.getBoundingClientRect().right); });
  const mr = host.querySelector(opt.rightSel || '.pt-mright');
  const rx = mr && mr.getBoundingClientRect().width ? mr.getBoundingClientRect().left - hr.left : w - 12;
  const nzRaw = right ? right - hr.left + 12 : w * .34;
  const nz = Math.min(w * .6, Math.max(w * .3, nzRaw));
  const gx0 = Math.min(nz + 2, rx - 20), gx1 = Math.max(gx0 + 18, rx - 4);
  return {W: w, H: h, R, nz, nzRaw, rx, gx0, gx1};
}

// ---------------------------------------------------------------- mount
// 卡片尺寸一变（缎带 / 默契进出、换行、窗口缩放）就按新尺寸重建静态层；播放中只记下，播完再重建（不切断动画）
const RO = W.ResizeObserver ? new ResizeObserver(es => es.forEach(e => {
  const host = e.target, g = host._tfx && host._tfx.G; if (!g) return;
  if (Math.abs(host.clientWidth - g.W) < 1 && Math.abs(host.clientHeight - g.H) < 1) return;
  if (host._tfxPlaying) host._tfxStale = true; else mount(host, host._tfx.id, host._tfx.opt);
})) : null;
function watch(host) { if (RO && !host._tfxRO) { host._tfxRO = true; RO.observe(host); } }
function mount(host, id, opt = {}) {
  const t = entry(id);
  stop(host);
  host.querySelectorAll(':scope > .tfx-l').forEach(e => e.remove());
  if (!t) { ['--tfx-grad', '--tfx-nz', '--tfx-w', '--tfx-gx', '--tfx-gc', '--tfx-dur'].forEach(k => host.style.removeProperty(k)); host.classList.remove('tfx'); delete host.dataset.family; delete host.dataset.tier; host._tfx = null; return null; }
  watch(host);
  host._tfxStale = false;
  const T = tok(), G = measure(host, opt), uid = 'tfx' + (++UID), p = t.palette, fam = t.family, tier = t.tier, LC = t.line;
  const ids = {tex: uid + 't', film: uid + 'f', draw: uid + 'd', drawR: uid + 'r', clip: uid + 'c', tz: uid + 'z'};
  host.classList.add('tfx'); host.dataset.family = fam; host.dataset.tier = tier;
  host.style.setProperty('--tfx-grad', t.grad);
  host.style.setProperty('--tfx-nz', f1(G.nz) + 'px');
  host.style.setProperty('--tfx-w', G.W + 'px');
  host.style.setProperty('--tfx-gx', f1(G.gx0) + 'px');
  host.style.setProperty('--tfx-gc', f1((G.gx0 + G.gx1) / 2) + 'px');
  const EK = fam === 'ward' ? (tier === 'gold' ? 'gilt-hair' : tier === 'prism' ? 'film' : 'selvedge') : t.edge;
  const QC = t.edge === 'topstitch' ? T.copper : LC;
  const rnd = rng(t.seed), w = G.W, h = G.H, gc = (G.gx0 + G.gx1) / 2;
  let defs = `<linearGradient id="${ids.film}" x1="0" x2="1">${T.film.map((c, i) => `<stop offset="${i / 4}" stop-color="${c}"/>`).join('')}</linearGradient>`
    + `<clipPath id="${ids.clip}"><path d="${rrect(G, 0)}"/></clipPath>`
    + `<linearGradient id="${ids.tz}g" gradientUnits="userSpaceOnUse" x1="0" x2="${w}" y1="0" y2="0"><stop offset="${f1(G.nz / w)}" stop-color="#fff" stop-opacity="0"/><stop offset="${f1(Math.min(1, (G.nz + w * .18) / w))}" stop-color="#fff"/></linearGradient>`
    + `<mask id="${ids.tz}" maskUnits="userSpaceOnUse" x="-12" y="-12" width="${w + 24}" height="${h + 24}"><rect x="-12" y="-12" width="${w + 24}" height="${h + 24}" fill="url(#${ids.tz}g)"/></mask>`;
  let g = '';
  if (t.tex !== 'none') { defs += texture(t.tex, p, ids.tex, G, LC); g += `<g class="tfx-tex" style="opacity:${t.tex_op}" clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><rect width="${w}" height="${h}" fill="url(#${ids.tex})"/></g>`; }
  // 边：针线 / 圣洁两族由针缝出来（遮罩路径 pathLength 1）；装备时用从缎带那一端起针的路径
  const drawn = fam === 'stitch' || fam === 'hallowed';
  if (drawn) {
    const mk = (mid, from) => `<mask id="${mid}" maskUnits="userSpaceOnUse" x="-12" y="-12" width="${w + 24}" height="${h + 24}"><path class="tfx-draw tfx-draw-${from}" d="${rrect(G, 2, from)}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0" fill="none" stroke="#fff" stroke-width="10"/></mask>`;
    defs += mk(ids.draw, 'tl') + mk(ids.drawR, 'rb');
    const e = edge(EK, G, ids, LC, tier);
    g += `<g class="tfx-edgeL" mask="url(#${ids.draw})">${e}</g><g class="tfx-edgeR" mask="url(#${ids.drawR})">${e}</g>`;
  } else g += `<g class="tfx-edge">${edge(EK, G, ids, LC, tier)}</g>`;
  const tm = tierMark(tier, EK, G, ids); if (tm) g += `<g class="tfx-tier">${tm}</g>`;
  // 守望：绗缝合拢（r3.3 T6）——四边各两段从角缝向中点，内缩 6px，四角各一针斜向固定针；只动 stroke-dashoffset
  if (fam === 'ward') {
    const q = Math.min(6, h * .1), r = Math.max(2, G.R - q), x0 = q, x1 = w - q, y0 = q, y1 = h - q, mx = w / 2, my = h / 2;
    const halves = [`M${x0} ${y0 + r} A${r} ${r} 0 0 1 ${x0 + r} ${y0} H${mx}`, `M${x1} ${y0 + r} A${r} ${r} 0 0 0 ${x1 - r} ${y0} H${mx}`,
      `M${x1 - r} ${y0} A${r} ${r} 0 0 1 ${x1} ${y0 + r} V${my}`, `M${x1 - r} ${y1} A${r} ${r} 0 0 0 ${x1} ${y1 - r} V${my}`,
      `M${x1} ${y1 - r} A${r} ${r} 0 0 1 ${x1 - r} ${y1} H${mx}`, `M${x0} ${y1 - r} A${r} ${r} 0 0 0 ${x0 + r} ${y1} H${mx}`,
      `M${x0 + r} ${y1} A${r} ${r} 0 0 1 ${x0} ${y1 - r} V${my}`, `M${x0 + r} ${y0} A${r} ${r} 0 0 0 ${x0} ${y0 + r} V${my}`];
    g += `<g>` + halves.map(d => `<path class="tfx-quilt" d="${d}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0" fill="none" stroke="${QC}" stroke-width="1"/>`).join('')
      + `<g class="tfx-tack">` + [[x0, y0, 1, 1], [x1, y0, -1, 1], [x1, y1, -1, -1], [x0, y1, 1, -1]].map(([x, y, sx, sy]) => `<path d="M${f1(x - sx * 1.5)} ${f1(y - sy * 1.5)} l${sx * 5} ${sy * 5}" stroke="${QC}" stroke-width="1.2" stroke-linecap="round"/>`).join('') + `</g></g>`;
  }
  // 布纹 / 战旗 / 龙：前沿竖线（梭子 / 旗边 / 吐息线）
  if (fam === 'weave' || fam === 'rally' || fam === 'epic') {
    const fc = fam === 'weave' ? p[1] : p[0];
    g += `<g clip-path="url(#${ids.clip})"><g class="tfx-front"><rect x="-2" y="0" width="3" height="${h}" fill="${fc}"/><rect x="-1" y="0" width="1" height="${h}" fill="${T.mist}" opacity="${fam === 'weave' ? 1 : .7}"/></g></g>`;
  }
  if (fam === 'rally') g += `<g class="tfx-run" style="--run:${w - 50}px"><rect x="10" y="${h - 3}" width="40" height="2" rx="1" fill="${T.mist}"/><rect x="40" y="${h - 3.5}" width="10" height="3" rx="1.5" fill="${p[0]}"/></g>`;
  if (fam === 'fortune') {
    const gl = tier === 'silver' ? LC : T.gold;     // r3.3 T4：白银档不用金
    for (let i = 0; i < 3; i++) { const x = G.nz - 20 + i * 20, run = Math.max(40, w - 16 - x - 20);
      g += `<g class="tfx-glint" style="--k:${(.1 + i * .14).toFixed(2)};--run:${f1(run)}px"><path d="M${f1(x)} -3 L${f1(x + 1)} 0 L${f1(x)} 3 L${f1(x - 1)} 0Z M${f1(x - 3)} 0 L${f1(x)} 1 L${f1(x + 3)} 0 L${f1(x)} -1Z" fill="${gl}"/><rect x="${f1(x - 20)}" y="-.5" width="20" height="1" fill="${gl}" opacity=".6"/></g>`; }
  }
  // 剪锋：静态剪痕 = 两端收尖的透镜形，裁在横幅以内（T1）；闪光只在 --d-snip 里允许溢出到晕带；黄金 / 棱彩加两片剪口唇边（T14）
  if (fam === 'blade') {
    const L = t.light, hw = Math.max(8, Math.min(21, (G.gx1 - G.gx0) / 2));
    const slits = L === 'slit5' ? [0, 1, 2, 3, 4].map(i => { const x = G.gx0 + 4 + i * Math.min(10, (G.gx1 - G.gx0) / 5); return [x + 4, -6, x - 4, h + 6, (.04 + i * .067).toFixed(3)]; })
      : L === 'slitH' ? [[G.gx0, h - 6, w - 12, h - 6, .04]] : [[gc + hw, -8, gc - hw, h + 8, .04]];
    const clampY = (x1, y1, x2, y2) => { const f = y => x1 + (x2 - x1) * (y - y1) / (y2 - y1); return y1 === y2 ? [x1, y1, x2, y2] : [f(2), 2, f(h - 2), h - 2]; };
    const lens = (ax, ay, bx, by, lw, off = 0) => { const n = 14, dx = bx - ax, dy = by - ay, l = Math.hypot(dx, dy), nx = -dy / l, ny = dx / l, A = [], B = [];
      for (let i = 0; i <= n; i++) { const u = i / n, hh = lw / 2 * Math.sin(Math.PI * u) ** .7; A.push(`${f1(ax + dx * u + nx * (hh + off))} ${f1(ay + dy * u + ny * (hh + off))}`); B.push(`${f1(ax + dx * u - nx * (hh - off))} ${f1(ay + dy * u - ny * (hh - off))}`); }
      return `M${A.join(' L')} L${B.reverse().join(' L')}Z`; };
    slits.forEach(([x1, y1, x2, y2, k], j) => {
      const [ax, ay, bx, by] = clampY(x1, y1, x2, y2), mid = `${uid}s${j}`;
      // 闪光溢出只到卡片外 4px（成员卡网格间距 8px，不碰到邻卡）
      const fx = y => (y1 === y2 ? (y < 0 ? x1 : x2) : x1 + (x2 - x1) * (y - y1) / (y2 - y1));
      defs += `<mask id="${mid}" maskUnits="userSpaceOnUse" x="-12" y="-12" width="${w + 24}" height="${h + 24}"><path class="tfx-slit" style="--k:${k};--len:${L === 'slit5' ? .07 : .18}" d="M${f1(ax)} ${f1(ay)} L${f1(bx)} ${f1(by)}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0" stroke="#fff" stroke-width="6" fill="none"/></mask>`;
      g += `<g mask="url(#${mid})"><path class="tfx-cut" d="${lens(ax, ay, bx, by, 1.6)}" fill="${LC}" fill-opacity=".85"/></g>`
        + `<path class="tfx-flash" style="--k:${k}" d="M${f1(fx(-4))} ${f1(y1 === y2 ? y1 : -4)} L${f1(fx(h + 4))} ${f1(y1 === y2 ? y2 : h + 4)}" stroke="${T.mist}" stroke-width="2.4" stroke-linecap="round"/>`;
      if (tier !== 'silver' && j === 0) {
        const nx = -(by - ay), ny = bx - ax, nl = Math.hypot(nx, ny), ux = nx / nl, uy = ny / nl;
        [1, -1].forEach(sd => { g += `<g class="tfx-lip" style="--k:${k};--lx:${f1(ux * sd * 2)}px;--ly:${f1(uy * sd * 2)}px"><path d="${lens(ax, ay, bx, by, 2, sd * 1.2)}" transform="translate(.6 .9)" fill="${T.deep}" fill-opacity=".5"/><path d="${lens(ax, ay, bx, by, 2, sd * 1.2)}" fill="${p[1] || LC}"/></g>`; });
      }
    });
  }
  // 羁绊：2 / 3 / 5 根线从两端沿下缘进来（下缘以内 5px，裁进圆角；T13），在空列下方打一个平结（两段交错的弧，深色，不是圆点）
  if (fam === 'bond') {
    const n = /five|round_table/.test(id) ? 5 : /thousand|convoy/.test(id) ? 3 : 2, kx = gc, ky = h - 9;
    let th = '';
    for (let i = 0; i < n; i++) {
      const left = i % 2 === 0, sy = h - 6 - Math.abs(i - (n - 1) / 2) * 1.6;
      const d = left ? `M0 ${f1(sy)} C${f1(kx * .4)} ${f1(sy + 1)} ${f1(kx * .8)} ${f1(ky + 2)} ${f1(kx)} ${f1(ky)}` : `M${w} ${f1(sy)} C${f1(w - (w - kx) * .4)} ${f1(sy + 1)} ${f1(kx + (w - kx) * .2)} ${f1(ky + 2)} ${f1(kx)} ${f1(ky)}`;
      th += `<path class="tfx-thread" style="--k:${(i * .04).toFixed(2)}" d="${d}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0" fill="none" stroke="${p[i % p.length]}" stroke-width="1.3"/>`;
    }
    g += `<g clip-path="url(#${ids.clip})">${th}</g>`;
    g += `<g class="tfx-knot"><path d="M${f1(kx - 6)} ${f1(ky + 1)} C${f1(kx - 3)} ${f1(ky - 5)} ${f1(kx + 2)} ${f1(ky - 5)} ${f1(kx + 1)} ${f1(ky)} C${f1(kx)} ${f1(ky + 4)} ${f1(kx - 3)} ${f1(ky + 3)} ${f1(kx - 2)} ${f1(ky)}" fill="none" stroke="${t.knot}" stroke-width="1.8" stroke-linecap="round"/>`
      + `<path d="M${f1(kx + 6)} ${f1(ky - 1)} C${f1(kx + 3)} ${f1(ky + 5)} ${f1(kx - 2)} ${f1(ky + 5)} ${f1(kx - 1)} ${f1(ky)} C${f1(kx)} ${f1(ky - 4)} ${f1(kx + 3)} ${f1(ky - 3)} ${f1(kx + 2)} ${f1(ky)}" fill="none" stroke="${t.knot}" stroke-width="1.8" stroke-linecap="round"/></g>`;
  }
  // 秘织：光点沿上方晕带的一条弧依次亮起并连线；夜猫 = 最后一针落到贴布月的月尖上（T5）
  let moon = null;
  if (t.light === 'applique-moon') {
    const r = Math.max(6, Math.min(11, (G.gx1 - G.gx0) / 2 - 2, h * .17)), cx = gc, cy = h / 2 + 2, r2 = r * .84, bx = cx + r * .5, by = cy - r * .41;
    // 两圆交点（外圆 r @ c，内咬 r2 @ b）
    const dx = bx - cx, dy = by - cy, d = Math.hypot(dx, dy), a = (r * r - r2 * r2 + d * d) / (2 * d), hh = Math.sqrt(Math.max(0, r * r - a * a));
    const mx = cx + a * dx / d, my = cy + a * dy / d, P1 = [mx - hh * dy / d, my + hh * dx / d], P2 = [mx + hh * dy / d, my - hh * dx / d];
    const tip = P1[1] < P2[1] ? P1 : P2, oth = tip === P1 ? P2 : P1;
    moon = {tip, d: `M${f1(tip[0])} ${f1(tip[1])} A${f1(r)} ${f1(r)} 0 1 0 ${f1(oth[0])} ${f1(oth[1])} A${f1(r2)} ${f1(r2)} 0 0 1 ${f1(tip[0])} ${f1(tip[1])}Z`, cx, cy, r};
  }
  if (fam === 'arcane' || (fam === 'blade' && t.part === 'star')) {
    const ns = tier === 'silver' ? 4 : tier === 'gold' ? 6 : 8, x0 = Math.max(G.gx0, 12), span = w - 8 - x0;
    const pts = Array.from({length: ns}, (_, i) => { const u = i / (ns - 1); return [x0 + u * span, -3 - 7 * Math.sin(Math.PI * u) - rnd() * 1.5]; });
    const path = moon ? [...pts].reverse().concat([moon.tip]) : pts;
    if (fam === 'arcane') g += `<path class="tfx-cline${moon ? ' keep' : ''}" d="M${path.map(q => f1(q[0]) + ' ' + f1(q[1])).join(' L')}" pathLength="1" stroke-dasharray="1 1" fill="none" stroke="${p[1]}" stroke-width=".8"/>`;
    pts.forEach((q, i) => { g += `<circle class="tfx-star" style="--k:${(.1 + (moon ? ns - 1 - i : i) * .06).toFixed(2)};--kr:${(.1 + (ns - 1 - i) * .06).toFixed(2)}" cx="${f1(q[0])}" cy="${f1(q[1])}" r="1.8" fill="${T.mist}"/>`; });
  }
  // 光
  const Lk = t.light;
  if (Lk === 'sweep' || Lk === 'ring') {
    const film = tier === 'prism', gid = uid + 'w';
    defs += `<linearGradient id="${gid}" x1="0" x2="1"><stop offset="0" stop-color="${film ? T.film[0] : T.mist}" stop-opacity="0"/>${film ? T.film.map((c, i) => `<stop offset="${(.2 + i * .15).toFixed(2)}" stop-color="${c}" stop-opacity=".55"/>`).join('') : `<stop offset=".5" stop-color="${T.mist}" stop-opacity=".5"/>`}<stop offset="1" stop-color="${T.mist}" stop-opacity="0"/></linearGradient>`;
    g += `<g clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><g class="tfx-sweep" style="--k:.5"><rect x="0" y="-20" width="${f1(Math.min(90, w * .28))}" height="${h + 40}" fill="url(#${gid})" transform="skewX(-20)"/></g></g>`;
  }
  if (Lk === 'beam') {     // r3.3 T6：视野 = --mist 窄锥（峰值 .35），没有黄色模糊带
    const gid = uid + 'n';
    defs += `<linearGradient id="${gid}" x1="0" x2="1"><stop offset="0" stop-color="${T.mist}" stop-opacity="0"/><stop offset=".5" stop-color="${T.mist}" stop-opacity=".35"/><stop offset="1" stop-color="${T.mist}" stop-opacity="0"/></linearGradient>`;
    g += `<g clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><g class="tfx-cone"><path d="M40 ${h + 16} L26 -16 L54 -16Z" fill="url(#${gid})"/></g></g>`;
  }
  if (Lk === 'spot' || Lk === 'rays') {
    const gid = uid + 'b';
    defs += `<radialGradient id="${gid}"><stop offset="0" stop-color="${T.mist}" stop-opacity=".55"/><stop offset="1" stop-color="${p[0]}" stop-opacity="0"/></radialGradient>`;
    g += `<g clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><g class="tfx-beam"><ellipse cx="40" cy="${f1(h / 2)}" rx="${Lk === 'spot' ? 40 : 26}" ry="${f1(Lk === 'spot' ? h * .38 : h * .9)}" fill="url(#${gid})"/></g></g>`;
  }
  if (Lk === 'ripple') g += `<circle class="tfx-ripple" cx="${f1(Math.min(w - 20, G.rx + 20))}" cy="${f1(h / 2)}" r="${f1(w * .3)}" fill="none" stroke="${p[0]}" stroke-width="1.4" clip-path="url(#${ids.clip})"/>`;
  if (moon) {
    const tacks = [150, 195, 240].map(a => { const r = a * Math.PI / 180, x = moon.cx + moon.r * Math.cos(r), y = moon.cy + moon.r * Math.sin(r); return `M${f1(x - 1.2 * Math.cos(r))} ${f1(y - 1.2 * Math.sin(r))} l${f1(2.6 * Math.cos(r))} ${f1(2.6 * Math.sin(r))}`; }).join(' ');
    g += `<g><path class="tfx-moonfill" d="${moon.d}" fill="${T.lav}" fill-opacity=".25"/><path class="tfx-moonline" d="${moon.d}" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="0" fill="none" stroke="${T.lav}" stroke-width=".75" stroke-linejoin="round"/>`
      + `<path class="tfx-moontack" d="${tacks}" stroke="${T.lav}" stroke-width=".75" stroke-linecap="round"/></g>`;
  }
  if (Lk === 'beats') for (let i = 0; i < 4; i++) g += `<rect class="tfx-beat" style="--k:${(.1 + i * .2).toFixed(2)}" x="${f1(G.gx0 + 2 + i * 7)}" y="${h - 18}" width="3" height="10" rx="1.5" fill="${p[i % p.length]}"/>`;
  // 圣洁：下缘以内 6px 的蕾丝嵌条（两条头边夹扇贝，整条裁进圆角；T7）
  if (fam === 'hallowed') {
    const y1 = h - 6, y0 = h - 13, x0 = Math.max(0, G.gx0 - 8), n = Math.ceil((w - x0) / 10);
    g += `<g class="tfx-static" clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><path d="M${f1(x0 + 4)} ${y1 - .5} ${Array.from({length: n}, () => 'q5 -5.5 10 0').join(' ')}" fill="${T.lace}" fill-opacity=".10" stroke="${T.lace}" stroke-width=".9"/>`
      + `<path d="M${f1(x0)} ${y0} H${w} M${f1(x0)} ${y1} H${w}" stroke="${T.lace}" stroke-width=".8"/>` + Array.from({length: n}, (_, i) => `<circle cx="${f1(x0 + 9 + i * 10)}" cy="${y1 - 3}" r=".7" fill="${T.lace}"/>`).join('') + `</g>`;
  }
  // 粒子
  const n = t.part_n, kind = t.part;
  for (let i = 0; i < n; i++) {
    const halo = i % 2 === 1, top = rnd() < .5;
    const x = halo ? G.gx0 + 8 + rnd() * Math.max(10, w - G.gx0 - 16) : G.gx0 + rnd() * Math.max(6, G.gx1 - G.gx0);
    const y = halo ? (top ? -3 - rnd() * 5 : h + 3 + rnd() * 5) : (kind === 'snow' ? 6 + rnd() * 8 : 10 + rnd() * (h - 20));
    let dv = DRIFT[kind] || [rnd() - .5, -1]; if (halo && !DRIFT[kind]) dv = [rnd() - .5, top ? -1 : 1];
    const dist = kind === 'clipping' ? 4 : halo ? 5 + rnd() * 5 : 6 + rnd() * 8;
    const col = p[1 + (i % Math.max(1, p.length - 1))] || p[0];
    g += `<g class="tfx-p" style="--k:${(.15 + (i / n) * .4).toFixed(3)};--dx:${f1(dv[0] * dist + (rnd() - .5) * 4)}px;--dy:${f1(dv[1] * dist)}px">${particle(kind, col, x, y, rnd())}</g>`;
  }
  const fr = document.createDocumentFragment();
  const clip = document.createElement('div'); clip.className = 'tfx-l tfx-clip'; clip.setAttribute('aria-hidden', 'true');
  clip.innerHTML = '<div class="tfx-bg"></div><div class="tfx-scrim"></div>';
  const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('class', 'tfx-l tfx-svg'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
  svg.setAttribute('viewBox', `-12 -12 ${w + 24} ${h + 24}`); svg.setAttribute('width', w + 24); svg.setAttribute('height', h + 24);
  svg.innerHTML = `<defs>${defs}</defs>${g}`;
  fr.append(clip, svg);
  if (drawn) {
    ['tl', 'rb'].forEach(from => {
      const nd = document.createElementNS(NS, 'svg'); nd.setAttribute('class', 'tfx-l tfx-needle tfx-needle-' + from); nd.setAttribute('viewBox', '0 0 22 6'); nd.setAttribute('aria-hidden', 'true');
      nd.style.offsetPath = `path('${rrect(G, 2, from)}')`;
      nd.innerHTML = `<path d="M0 3 L16 2 L22 3 L16 4Z" fill="${T.silver}"/><ellipse cx="3.6" cy="3" rx="2" ry=".7" fill="${T.deep}"/><circle cx="21" cy="3" r="1.1" fill="${T.mist}"/>`;
      fr.append(nd);
    });
  }
  host.prepend(fr);
  host._tfx = {id, G, tier, fam, opt};
  return host._tfx;
}

// ---------------------------------------------------------------- 播放（一次）
function stop(host) {
  if (!host) return;
  host.getAnimations({subtree: true}).forEach(an => { if (an.animationName && /^tfx-/.test(an.animationName)) an.finish(); });
  host.classList.remove('tfx-play', 'tfx-equip', 'tfx-fadeonly');
  host._tfxPlaying = false;
}
function play(host, trigger = 'first') {
  if (!host || !host._tfx) return Promise.resolve();
  const lv = lvl();
  if (lv === 'off') return Promise.resolve();
  if (host._tfxPlaying) { if (trigger !== 'equip') return Promise.resolve(); stop(host); }   // 播放中不重入；装备打断首次出现
  if (lv === 'lite' && trigger === 'hover') return Promise.resolve();
  host._tfxPlaying = true;
  host.classList.remove('tfx-play', 'tfx-equip');
  void host.offsetWidth;                                     // 同一帧里重加类：先让样式落到静态
  host.classList.add('tfx-play'); if (trigger === 'equip' && lv === 'full') host.classList.add('tfx-equip');
  if (trigger === 'fade') host.classList.add('tfx-fadeonly');
  const anims = host.getAnimations({subtree: true}).filter(an => an.animationName && /^tfx-/.test(an.animationName));
  if (trigger === 'equip' && lv === 'full' && W.MO && MO.mistRing && host._tfx.opt.bow) {
    // 雾环 = 生效：只在装备那一刻，套在缎带左端的蝴蝶结上（三档都有，§6a.1 第 6 条），在主动作 62% 处
    const bow = host._tfx.opt.bow(); const d = durOf(host);
    if (bow) MO.wait(d * .62).then(() => { if (host._tfxPlaying && bow.isConnected) MO.mistRing(bow); });
  }
  // 结束时刻按共享时钟等（__moAdv 冻结推进时 paused 的动画不会 resolve finished）；token 防止被打断后的旧等待收尾新一次播放
  const tk = host._tfxTok = (host._tfxTok || 0) + 1;
  const end = Math.max(0, ...anims.map(an => { const ct = an.effect && an.effect.getComputedTiming(); return ct ? ct.endTime : 0; }));
  return MO.wait(end + 20).then(() => {
    if (!host._tfxPlaying || host._tfxTok !== tk) return;
    host.classList.remove('tfx-play', 'tfx-equip', 'tfx-fadeonly'); host._tfxPlaying = false;
    if (host._tfxStale && host._tfx) mount(host, host._tfx.id, host._tfx.opt);      // 播放中卡片尺寸变了：播完按新尺寸重建静态
  });
}
function durOf(host) { const d = MO.D; return host.dataset.tier === 'prism' ? d.tfxPrism : host.dataset.tier === 'gold' ? d.hero : d.seam; }
// T11：悬停重播 —— fine pointer、full 档、停留 300ms（--d-slow 量级的意图判断）、每个横幅每次进页最多 1 次、播放中不重入
function bindHover(host) {
  if (host._tfxHover) return;
  host._tfxHover = {n: 0, tok: 0};
  host.addEventListener('pointerenter', e => {
    if (e.pointerType !== 'mouse' || lvl() !== 'full' || !matchMedia('(hover:hover) and (pointer:fine)').matches) return;
    const hv = host._tfxHover; if (hv.n >= 1 || host._tfxPlaying) return;
    const tk = ++hv.tok;
    MO.wait(MO.D.slow).then(() => { if (hv.tok === tk && host.matches(':hover') && !host._tfxPlaying && hv.n < 1) { hv.n++; play(host, 'hover'); } });
  });
  host.addEventListener('pointerleave', () => { host._tfxHover.tok++; });
}
function resetHover(root) { (root || document).querySelectorAll('.tfx').forEach(e => { if (e._tfxHover) e._tfxHover.n = 0; }); }
// 舞台（§6a.1 第 3 条 + PM 裁定 2）：多条横幅同时首次出现 → 按顺序错开 --stagger，棱彩排在最后；整段（最后一条播完）≤ --d-tfx-prism（1.2s）：
// 起播时刻 = min(i × --stagger, 1.2s − 本条时长)，所以棱彩从 0 起播、最后收尾。超过 5 条只淡入（trigger 'fade'）。走 MO 共享时钟。
function stagger(hosts, trigger = 'first') {
  const list = hosts.filter(x => x && x._tfx), D = MO.D;
  const order = [...list.filter(x => x.dataset.tier !== 'prism'), ...list.filter(x => x.dataset.tier === 'prism')];
  const trig = order.length > 5 ? 'fade' : trigger, budget = D.tfxPrism;
  return Promise.all(order.map((x, i) => { const at = Math.max(0, Math.min(i * D.stagger, budget - (trig === 'fade' ? D.lite : durOf(x))));
    return (at ? MO.wait(at) : Promise.resolve()).then(() => x.isConnected && x._tfx ? play(x, trig) : 0); }));
}

const css = document.createElement('style');
css.textContent = `
/* ---------- 静态标志样式（= 每段动画的最后一帧） ---------- */
.tfx{isolation:isolate;background:linear-gradient(var(--surface-1),var(--surface-1)),var(--bg)!important}
.tfx[data-tier=silver]{--tfx-dur:var(--d-seam)}
.tfx[data-tier=gold]{--tfx-dur:var(--d-hero)}
.tfx[data-tier=prism]{--tfx-dur:var(--d-tfx-prism)}
.tfx > :not(.tfx-l){position:relative;z-index:2}
.tfx-l{pointer-events:none}
.tfx-clip{position:absolute;inset:0;border-radius:inherit;overflow:hidden;z-index:0}
.tfx-bg{position:absolute;inset:0;background:var(--tfx-grad);
  -webkit-mask-image:linear-gradient(90deg,rgb(0 0 0/.45) 0 var(--tfx-nz),#000 calc(var(--tfx-nz) + 18%));mask-image:linear-gradient(90deg,rgb(0 0 0/.45) 0 var(--tfx-nz),#000 calc(var(--tfx-nz) + 18%))}
/* 名字区 scrim：--surface-1 55%（逐色验算见 tools/gen_tfx_map.py：名字 ≥ 7:1、角色行 ≥ 4.5:1） */
.tfx-scrim{position:absolute;inset:0;background:linear-gradient(90deg,color-mix(in srgb,var(--surface-1-solid) 55%,transparent) 0 var(--tfx-nz),transparent calc(var(--tfx-nz) + 18%))}
.tfx-svg{position:absolute;left:-12px;top:-12px;overflow:visible;z-index:1}
.tfx-needle{position:absolute;left:0;top:0;width:30px;height:8px;z-index:1;opacity:0;offset-rotate:auto;offset-anchor:80% 50%}
.tfx-edgeR,.tfx-needle-rb{display:none}
.tfx-equip .tfx-edgeR,.tfx-equip .tfx-needle-rb{display:inline}
.tfx-equip .tfx-edgeL,.tfx-equip .tfx-needle-tl{display:none}
/* 播放中才出现的演员：静止时不可见 */
.tfx-needle,.tfx-front,.tfx-run,.tfx-glint,.tfx-flash,.tfx-star,.tfx-cline,.tfx-beat,.tfx-sweep,.tfx-beam,.tfx-cone,.tfx-ripple,.tfx-p,.tfx-lip{opacity:0}
.tfx-p,.tfx-ripple,.tfx-knot{transform-box:fill-box;transform-origin:center}
.tfx-sweep,.tfx-beam,.tfx-cone,.tfx-front,.tfx-run,.tfx-glint{transform-box:view-box}

/* ---------- 播放（一次；首次出现 = 从名字区边缘往外；装备 = 从缎带那一端走向名字） ---------- */
.tfx-play .tfx-bg{animation:tfx-fade calc(var(--tfx-dur)*.6) var(--ease-out) calc(var(--tfx-dur)*.25) both}
.tfx-play[data-family=weave] .tfx-bg,.tfx-play[data-family=rally] .tfx-bg{-webkit-mask-image:linear-gradient(90deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));mask-image:linear-gradient(90deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));animation:tfx-mw-l calc(var(--tfx-dur)*.7) var(--tfx-ease,var(--ease-sew)) 0ms both,tfx-fade calc(var(--tfx-dur)*.2) var(--ease-out) 0ms both}
.tfx-play[data-family=rally]{--tfx-ease:var(--ease-drawer)}
.tfx-play[data-family=epic] .tfx-bg,.tfx-equip[data-family=weave] .tfx-bg,.tfx-equip[data-family=rally] .tfx-bg{-webkit-mask-image:linear-gradient(270deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));mask-image:linear-gradient(270deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));animation:tfx-mw-r calc(var(--tfx-dur)*.65) var(--ease-out) calc(var(--tfx-dur)*.05) both,tfx-fade calc(var(--tfx-dur)*.2) var(--ease-out) calc(var(--tfx-dur)*.05) both}
.tfx-play[data-family=blade] .tfx-bg{animation:tfx-open calc(var(--tfx-dur)*.55) var(--ease-out) calc(var(--tfx-dur)*.2) both}
.tfx-play[data-family=bond] .tfx-bg{-webkit-mask-image:radial-gradient(circle at var(--tfx-gc) 100%,#000 calc(var(--tfx-m) - 32px),transparent var(--tfx-m));mask-image:radial-gradient(circle at var(--tfx-gc) 100%,#000 calc(var(--tfx-m) - 32px),transparent var(--tfx-m));animation:tfx-mknot calc(var(--tfx-dur)*.5) var(--ease-out) calc(var(--tfx-dur)*.45) both}
.tfx-play .tfx-tex{animation:tfx-fade calc(var(--tfx-dur)*.45) var(--ease-out) calc(var(--tfx-dur)*.4) both}
.tfx-play[data-family=weave] .tfx-tex,.tfx-play[data-family=rally] .tfx-tex{animation:tfx-wipe-l calc(var(--tfx-dur)*.7) var(--tfx-ease,var(--ease-sew)) 0ms both}
.tfx-play[data-family=epic] .tfx-tex,.tfx-equip[data-family=weave] .tfx-tex,.tfx-equip[data-family=rally] .tfx-tex{animation:tfx-wipe-r calc(var(--tfx-dur)*.65) var(--ease-out) calc(var(--tfx-dur)*.05) both}
.tfx-play .tfx-edge{animation:tfx-fade calc(var(--tfx-dur)*.35) var(--ease-out) calc(var(--tfx-dur)*.3) both}
.tfx-play .tfx-tier{animation:tfx-fade calc(var(--tfx-dur)*.3) var(--ease-out) calc(var(--tfx-dur)*.6) both}
.tfx-play .tfx-quilt{animation:tfx-draw calc(var(--tfx-dur)*.55) var(--ease-sew) calc(var(--tfx-dur)*.1) both}
.tfx-play .tfx-tack{animation:tfx-fade calc(var(--tfx-dur)*.15) var(--ease-out) calc(var(--tfx-dur)*.62) both}
.tfx-play .tfx-cone{animation:tfx-cone calc(var(--tfx-dur)*.65) var(--ease-sew) calc(var(--tfx-dur)*.1) both}
.tfx-equip .tfx-cone{animation-name:tfx-cone-r}
.tfx-play .tfx-moonline{animation:tfx-draw calc(var(--tfx-dur)*.25) var(--ease-sew) calc(var(--tfx-dur)*.5) both}
.tfx-play .tfx-moonfill,.tfx-play .tfx-moontack{animation:tfx-fade calc(var(--tfx-dur)*.18) var(--ease-out) calc(var(--tfx-dur)*.78) both}
.tfx-play .tfx-static{animation:tfx-fade calc(var(--tfx-dur)*.3) var(--ease-out) calc(var(--tfx-dur)*.55) both}
/* 针线 / 圣洁：边由针缝出来 */
.tfx-play .tfx-draw{animation:tfx-draw calc(var(--tfx-dur)*.8) var(--ease-sew) 0ms both}
.tfx-play .tfx-needle{animation:tfx-needle calc(var(--tfx-dur)*.8) var(--ease-sew) 0ms both,tfx-needle-op calc(var(--tfx-dur)*.88) linear 0ms both}
/* 梭子 / 旗边 / 吐息线 */
.tfx-play .tfx-front{animation:tfx-front-l calc(var(--tfx-dur)*.7) var(--tfx-ease,var(--ease-sew)) 0ms both}
.tfx-play[data-family=epic] .tfx-front,.tfx-equip .tfx-front{animation:tfx-front-r calc(var(--tfx-dur)*.65) var(--ease-out) calc(var(--tfx-dur)*.05) both}
.tfx-play .tfx-run{animation:tfx-run calc(var(--tfx-dur)*.55) var(--ease-drawer) calc(var(--tfx-dur)*.12) both}
.tfx-play .tfx-glint{animation:tfx-run calc(var(--tfx-dur)*.4) var(--ease-out) calc(var(--tfx-dur)*var(--k)) both}
/* 剪锋 */
.tfx-play .tfx-slit{animation:tfx-draw calc(var(--tfx-dur)*var(--len,.18)) var(--ease-out) calc(var(--tfx-dur)*var(--k,.04)) both}
.tfx-play .tfx-flash{animation:tfx-flash var(--d-snip) var(--ease-out) calc(var(--tfx-dur)*var(--k,.04)) both}
.tfx-play .tfx-lip{animation:tfx-lip var(--d-fold) var(--ease-out) calc(var(--tfx-dur)*var(--k,.04) + var(--d-snip)) both}
/* 羁绊 */
.tfx-play .tfx-thread{animation:tfx-draw calc(var(--tfx-dur)*.45) var(--ease-sew) calc(var(--tfx-dur)*var(--k,0)) both}
.tfx-play .tfx-knot{animation:tfx-pop calc(var(--tfx-dur)*.3) var(--ease-pop) calc(var(--tfx-dur)*.45) both}
/* 秘织 */
.tfx-play .tfx-star{animation:tfx-star calc(var(--tfx-dur)*.5) var(--ease-out) calc(var(--tfx-dur)*var(--k)) both}
.tfx-equip .tfx-star{animation-delay:calc(var(--tfx-dur)*var(--kr))}
.tfx-play .tfx-cline{animation:tfx-cline calc(var(--tfx-dur)*.6) var(--ease-out) calc(var(--tfx-dur)*.25) both}
.tfx-play .tfx-cline.keep{animation-delay:calc(var(--tfx-dur)*.2)}
.tfx-play .tfx-beat{animation:tfx-beat calc(var(--tfx-dur)*.2) var(--ease-out) calc(var(--tfx-dur)*var(--k)) both}
/* 光 */
.tfx-play .tfx-sweep{animation:tfx-sweep calc(var(--tfx-dur)*.45) var(--ease-in-out) calc(var(--tfx-dur)*var(--k,.5)) both}
.tfx-equip .tfx-sweep{animation-name:tfx-sweep-r}
.tfx-play .tfx-beam{animation:tfx-beam calc(var(--tfx-dur)*.65) var(--ease-sew) calc(var(--tfx-dur)*.1) both}
.tfx-play .tfx-ripple{animation:tfx-ripple calc(var(--tfx-dur)*.6) var(--ease-out) calc(var(--tfx-dur)*.2) both}
.tfx-play .tfx-p{animation:tfx-p calc(var(--tfx-dur)*.5) var(--ease-out) calc(var(--tfx-dur)*var(--k)) both}

@keyframes tfx-fade{from{opacity:0}}
@keyframes tfx-wipe-l{from{clip-path:inset(0 calc(100% - var(--tfx-nz)) 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes tfx-wipe-r{0%{clip-path:inset(0 0 0 100%)}85%{clip-path:inset(0 0 0 var(--tfx-nz))}100%{clip-path:inset(0 0 0 0)}}
@keyframes tfx-open{from{clip-path:polygon(65% 0,65% 0,57% 100%,57% 100%)}to{clip-path:polygon(-40% 0,140% 0,140% 100%,-40% 100%)}}
/* 底布显现用羽化的遮罩边（28–32px 软边），不用 clip-path 的硬边；--tfx-m 注册成长度才能插值 */
@property --tfx-m{syntax:'<length-percentage>';inherits:false;initial-value:0px}
@keyframes tfx-mw-l{from{--tfx-m:var(--tfx-nz)}to{--tfx-m:calc(100% + 28px)}}
@keyframes tfx-mw-r{0%{--tfx-m:0px}85%{--tfx-m:calc(100% - var(--tfx-nz))}100%{--tfx-m:calc(100% + 28px)}}
@keyframes tfx-mknot{from{--tfx-m:0px}to{--tfx-m:calc(100% + 32px)}}
@keyframes tfx-cone{0%{transform:translateX(-60px);opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(calc(var(--tfx-w) - 20px));opacity:0}}
@keyframes tfx-cone-r{0%{transform:translateX(calc(var(--tfx-w) - 20px));opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(-60px);opacity:0}}
@keyframes tfx-draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes tfx-needle{from{offset-distance:0%}to{offset-distance:100%}}
@keyframes tfx-needle-op{0%{opacity:0}6%{opacity:1}88%{opacity:1}100%{opacity:0}}
@keyframes tfx-front-l{0%{transform:translateX(var(--tfx-nz));opacity:0}8%{opacity:1}85%{opacity:1}100%{transform:translateX(calc(var(--tfx-w) + 1px));opacity:0}}
@keyframes tfx-front-r{0%{transform:translateX(var(--tfx-w));opacity:0}8%{opacity:1}85%{opacity:1}100%{transform:translateX(calc(var(--tfx-nz) + 12px));opacity:0}}
@keyframes tfx-run{0%{transform:translateX(0);opacity:0}15%{opacity:1}80%{opacity:1}100%{transform:translateX(var(--run,300px));opacity:0}}
@keyframes tfx-flash{0%{opacity:0}25%{opacity:1}100%{opacity:0}}
@keyframes tfx-lip{0%{opacity:0;transform:none}35%{opacity:1;transform:translate(var(--lx),var(--ly))}100%{opacity:0;transform:none}}
@keyframes tfx-pop{from{opacity:0;transform:scale(.94)}}
@keyframes tfx-star{0%{opacity:0;transform:scale(.94)}30%{opacity:1;transform:scale(1)}100%{opacity:0}}
@keyframes tfx-cline{0%{opacity:0;stroke-dashoffset:1}50%{opacity:.8;stroke-dashoffset:0}100%{opacity:0;stroke-dashoffset:0}}
@keyframes tfx-beat{0%{opacity:0}30%{opacity:1}100%{opacity:0}}
@keyframes tfx-sweep{0%{transform:translateX(-160px);opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(calc(var(--tfx-w) + 80px));opacity:0}}
@keyframes tfx-sweep-r{0%{transform:translateX(calc(var(--tfx-w) + 80px));opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(-160px);opacity:0}}
@keyframes tfx-beam{0%{transform:translateX(-120px) skewX(-24deg);opacity:0}25%{opacity:.9}75%{opacity:.9}100%{transform:translateX(calc(var(--tfx-w) + 40px)) skewX(-24deg);opacity:0}}
@keyframes tfx-ripple{0%{transform:scale(.3);opacity:0}20%{opacity:.7}100%{transform:scale(1);opacity:0}}
@keyframes tfx-p{0%{transform:translate(0,0);opacity:0}20%{opacity:1}100%{transform:translate(var(--dx),var(--dy));opacity:0}}

/* ---------- 档位（只问 MO.level()，写在 <html data-motion>） ---------- */
html[data-motion=lite] .tfx-play *{animation:none!important}
html[data-motion=lite] .tfx-play .tfx-bg,html[data-motion=lite] .tfx-play .tfx-tex,html[data-motion=lite] .tfx-play .tfx-edge,html[data-motion=lite] .tfx-play .tfx-edgeL,
html[data-motion=lite] .tfx-play .tfx-tier,html[data-motion=lite] .tfx-play .tfx-static,html[data-motion=lite] .tfx-play .tfx-knot,html[data-motion=lite] .tfx-play .tfx-svg > g:not(.tfx-p){animation:tfx-fade var(--d-lite) linear both!important}
/* 超过 5 条同时出现（PM 裁定 2）：只淡入，同 lite */
.tfx-fadeonly *{animation:none!important}
.tfx-fadeonly .tfx-bg,.tfx-fadeonly .tfx-tex,.tfx-fadeonly .tfx-edge,.tfx-fadeonly .tfx-edgeL,.tfx-fadeonly .tfx-tier,.tfx-fadeonly .tfx-static,.tfx-fadeonly .tfx-knot,.tfx-fadeonly .tfx-svg > g:not(.tfx-p){animation:tfx-fade var(--d-lite) linear both!important}
html[data-motion=off] .tfx-play *{animation:none!important}
`;
document.head.append(css);

W.TFX = {mount, play, stop, bindHover, resetHover, stagger, entry, measure};
}
