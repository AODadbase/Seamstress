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
    snow: () => pat(26, 22, Ci(5, 5, 1.1, c1) + Ci(18, 14, .9, c1) + Ci(11, 19, .7, c1)),
    hex: () => pat(18, 31.2, `<path d="M9 0 L18 5.2 L18 15.6 L9 20.8 L0 15.6 L0 5.2Z M9 20.8 V31.2" fill="none" stroke="${c1}" stroke-width="1"/>`),
    chevron: () => pat(16, 12, `<path d="M0 10 L8 2 L16 10" fill="none" stroke="${c1}" stroke-width="1.6"/>`),
    scales: () => pat(12, 10, `<path d="M0 10 a6 6 0 0 1 12 0 M-6 5 a6 6 0 0 1 12 0 M6 5 a6 6 0 0 1 12 0" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    mantle: () => pat(22, h, `<path d="M11 0 C6 ${f1(h * .38)} 16 ${f1(h * .62)} 11 ${h}" fill="none" stroke="${c1}" stroke-width="2.2"/><path d="M2 0 C-1 ${f1(h * .38)} 5 ${f1(h * .62)} 2 ${h}" fill="none" stroke="${c2}" stroke-width="1"/>`),
    pips: () => pat(22, 22, Ci(5, 5, 1.6, c1) + Ci(11, 11, 1.6, c1) + Ci(17, 17, 1.6, c1)),
    staff: () => pat(w, h, [0, 1, 2, 3, 4].map(i => L(gx0, h * .2 + i * h * .12, w, h * .2 + i * h * .12, c1, .8)).join('')),
    tarot: () => pat(40, 40, `<path d="M20 6 L23 17 L34 20 L23 23 L20 34 L17 23 L6 20 L17 17Z" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    stars: () => pat(34, 26, Ci(6, 6, .9, c1) + Ci(24, 9, 1.2, c2) + Ci(15, 20, .8, c1) + Ci(30, 22, .7, c1)),
    capefold: () => pat(40, h, `<path d="M0 0 C14 ${f1(h * .38)} 26 ${f1(h * .38)} 40 ${h}" fill="none" stroke="${c1}" stroke-width="2"/>`),
    rune: () => pat(30, 26, `<path d="M5 20 L10 6 L15 20 M20 6 v14 M20 13 h6" fill="none" stroke="${c1}" stroke-width="1"/>`),
    brushed: () => pat(w, 3, L(0, 1, w, 1, c2, .5)),
    wheat: () => pat(14, 14, `<path d="M2 12 L12 2 M5 9 l-2 -3 M8 6 l-2 -3 M5 9 l3 2 M8 6 l3 2" stroke="${c1}" stroke-width="1"/>`),
    pennant: () => pat(24, h, `<path d="M0 0 L12 16 L24 0" fill="${c1}" fill-opacity=".5"/>`),
    segments5: () => pat(w, h, [0, 1, 2, 3, 4].map(i => `<rect x="${f1(gx0 + i * (w - gx0) / 5)}" y="${h - 5}" width="${f1((w - gx0) / 5 - 2)}" height="5" fill="${p[i % p.length]}"/>`).join('')),
    mosaic: () => pat(20, 20, `<rect x="1" y="1" width="8" height="8" fill="${c0}" fill-opacity=".6"/><rect x="11" y="11" width="8" height="8" fill="${c2}" fill-opacity=".6"/><rect x="11" y="1" width="8" height="8" fill="${c1}" fill-opacity=".4"/>`),
    plate: () => pat(26, 20, `<rect x="1" y="1" width="24" height="18" rx="2" fill="none" stroke="${c1}" stroke-width="1"/>` + Ci(4, 4, 1, c1) + Ci(22, 4, 1, c1) + Ci(4, 16, 1, c1) + Ci(22, 16, 1, c1)),
    ledger: () => pat(w, 10, L(0, 9, w, 9, c1, .8)),
    wave: () => pat(40, 16, `<path d="M0 8 q10 -8 20 0 q10 8 20 0" fill="none" stroke="${c1}" stroke-width="1.4"/>`),
    veil: () => pat(6, 6, L(0, 0, 6, 0, c1, .6)),
    specimen: () => pat(30, 26, `<rect x="2" y="2" width="26" height="22" rx="2" fill="none" stroke="${c1}" stroke-width="1"/>` + Ci(15, 13, 3, c2, .7)),
    spiral: () => { const cx = (gx0 + w) / 2, cy = h / 2; let d = `M${f1(cx)} ${f1(cy)} m-4 0`; for (let i = 1; i <= 6; i++) d += ` a${4 * i} ${4 * i} 0 1 ${i % 2} ${i % 2 ? 8 * i : -8 * i} 0`; return pat(w, h, `<path d="${d}" fill="none" stroke="${c1}" stroke-width="1.1"/>`); },
    laurel: () => pat(18, 14, `<path d="M2 12 Q9 2 16 12" fill="none" stroke="${c1}" stroke-width="1"/><ellipse cx="6" cy="7" rx="2.4" ry="1.2" transform="rotate(-40 6 7)" fill="${c1}" fill-opacity=".7"/><ellipse cx="12" cy="7" rx="2.4" ry="1.2" transform="rotate(40 12 7)" fill="${c1}" fill-opacity=".7"/>`),
    columns: () => pat(26, h, `<rect x="8" y="${f1(h * .13)}" width="8" height="${f1(h * .74)}" fill="${c1}" fill-opacity=".45"/>` + L(5, h * .13, 19, h * .13, c1, 1.4) + L(5, h * .87, 19, h * .87, c1, 1.4)),
    crenel: () => pat(20, h, `<path d="M0 1 h10 v6 h10" fill="none" stroke="${c1}" stroke-width="1.6"/>`),
    // WS5（2.0.3 改名后重配）：英雄联盟意象的纹理（峡谷三路、河道、草丛、军阵、护甲、符文……），替换原来的裁缝布纹
    lanes: () => pat(w, h, L(gx0, h * .22, w, h * .22, c1, .9) + L(gx0, h * .8, w, h * .8, c1, .9) + L(gx0, h, w, 0, c1, .9)),
    riftmap: () => pat(w, h, `<path d="M${f1(gx0)} ${f1(h * .1)} C${f1(gx0 + (w - gx0) * .3)} ${f1(h * .7)} ${f1(gx0 + (w - gx0) * .6)} ${f1(h * .2)} ${w} ${f1(h * .9)}" fill="none" stroke="${c1}" stroke-width="2.2"/>` + L(gx0, h * .3, w, h * .3, c1, .6) + L(gx0, h * .72, w, h * .72, c1, .6)),
    temper: () => pat(32, h, `<path d="M0 ${f1(h * .62)} q4 -3 8 0 q4 3 8 0 q4 -3 8 0 q4 3 8 0" fill="none" stroke="${c1}" stroke-width="1"/>` + L(0, h * .62 + 5, 32, h * .62 + 5, c1, .5)),
    flow: () => pat(40, 10, `<path d="M0 5 C10 2 20 8 30 5 S40 4 40 5" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    gust: () => pat(36, 22, `<path d="M2 8 H20 c4 0 4 -5 1 -5 M10 16 H30 c4 0 4 5 1 5" fill="none" stroke="${c1}" stroke-width="1"/>`),
    brush: () => pat(10, h, `<path d="M2 ${h} q1 -8 -1 -14 M5 ${h} q0 -10 2 -16 M8 ${h} q-1 -7 1 -11" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    palisade: () => pat(9, h, `<path d="M2.5 ${h} V${f1(h * .35)} L4.5 ${f1(h * .22)} L6.5 ${f1(h * .35)} V${h}Z" fill="${c1}" fill-opacity=".35" stroke="${c1}" stroke-width=".8"/>`),
    current: () => pat(30, 14, `<path d="M0 4 q7.5 -3 15 0 q7.5 3 15 0 M0 11 q7.5 3 15 0 q7.5 -3 15 0" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    gears: () => pat(26, 26, `<circle cx="13" cy="13" r="6" fill="none" stroke="${c1}" stroke-width="2.4" stroke-dasharray="1.6 1.5"/><circle cx="13" cy="13" r="3.4" fill="none" stroke="${c1}" stroke-width=".8"/>`),
    contours: () => pat(60, h, [.3, .55, .8].map((y, i) => `<path d="M0 ${f1(h * y)} C15 ${f1(h * (y - .18))} ${30 + i * 4} ${f1(h * (y + .14))} 60 ${f1(h * y)}" fill="none" stroke="${c1}" stroke-width=".8"/>`).join('')),
    links: () => pat(20, 12, `<ellipse cx="7" cy="6" rx="4.5" ry="3" fill="none" stroke="${c1}" stroke-width="1"/><ellipse cx="13" cy="6" rx="4.5" ry="3" fill="none" stroke="${c1}" stroke-width="1"/>`),
    arcs: () => pat(30, h, `<path d="M4 ${h - 4} Q14 ${f1(h * .2)} 28 6" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    mail: () => pat(6, 6, `<circle cx="3" cy="3" r="2.4" fill="none" stroke="${c1}" stroke-width=".7"/><circle cx="0" cy="0" r="2.4" fill="none" stroke="${c1}" stroke-width=".7"/><circle cx="6" cy="0" r="2.4" fill="none" stroke="${c1}" stroke-width=".7"/><circle cx="0" cy="6" r="2.4" fill="none" stroke="${c1}" stroke-width=".7"/><circle cx="6" cy="6" r="2.4" fill="none" stroke="${c1}" stroke-width=".7"/>`),
    surge: () => pat(70, 12, L(0, 3, 40, 3, c1, 1) + L(30, 9, 70, 9, c1, .8)),
    ironplate: () => pat(20, 14, `<rect y="1" width="20" height="11" fill="${c1}" fill-opacity=".25"/>` + L(0, 1, 20, 1, c1, 1.2) + Ci(10, 6.5, 1.1, c1)),
    sigil: () => pat(34, 30, `<circle cx="17" cy="15" r="8" fill="none" stroke="${c1}" stroke-width=".9"/><path d="M17 8 L23.1 18.5 H10.9Z" fill="none" stroke="${c1}" stroke-width=".8"/>`),
    chain: () => pat(16, h, [.24, .7].map(y => `<ellipse cx="8" cy="${f1(h * y)}" rx="6" ry="2.6" fill="none" stroke="${c1}" stroke-width="1.1"/>`).join('')),
    rays: () => pat(w, h, Array.from({length: 7}, (_, i) => L(w, 0, gx0 + i * (w - gx0) / 6, h, c1, .8)).join('')),
    cracks: () => pat(48, h, `<path d="M6 0 L10 ${f1(h * .3)} L7 ${f1(h * .5)} L12 ${f1(h * .8)} L10 ${h} M10 ${f1(h * .3)} L16 ${f1(h * .4)}" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    souls: () => pat(24, h, `<path d="M6 ${h} C2 ${f1(h * .6)} 10 ${f1(h * .5)} 6 ${f1(h * .2)}" fill="none" stroke="${c1}" stroke-width=".9"/>` + Ci(6, h * .14, 1.2, c1)),
    slashes: () => pat(14, 12, L(2, 10, 8, 2, c1, 1) + L(8, 12, 13, 5, c1, .8)),
    twinslash: () => pat(22, h, L(2, h, 12, 0, c1, 1) + L(7, h, 17, 0, c1, 1)),
    ridge: () => pat(30, h, `<path d="M0 ${f1(h * .45)} L8 ${f1(h * .2)} L15 ${f1(h * .38)} L22 ${f1(h * .12)} L30 ${f1(h * .45)}" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    leaves: () => pat(18, 16, `<path d="M3 13 C3 7 9 4 14 3 C13 8 9 13 3 13Z" fill="${c1}" fill-opacity=".35" stroke="${c1}" stroke-width=".7"/>`),
    rings: () => pat(w, h, [1, 2, 3, 4, 5, 6].map(i => `<circle cx="${w - 20}" cy="${f1(h / 2)}" r="${i * 12}" fill="none" stroke="${c1}" stroke-width=".8"/>`).join('')),
    shieldwall: () => pat(18, h, `<path d="M3 ${f1(h * .28)} H15 V${f1(h * .55)} Q15 ${f1(h * .72)} 9 ${f1(h * .82)} Q3 ${f1(h * .72)} 3 ${f1(h * .55)}Z" fill="${c1}" fill-opacity=".3" stroke="${c1}" stroke-width=".8"/>`),
    ingots: () => pat(20, 12, `<path d="M3 10 L5 4 H15 L17 10Z" fill="${c1}" fill-opacity=".35" stroke="${c1}" stroke-width=".7"/>`),
    pulse: () => { let d = `M${f1(gx0)} ${f1(h / 2)}`; for (let x = gx0; x + 40 < w; x += 60) d += ` H${f1(x + 24)} l3 -8 l4 16 l3 -8`; return pat(w, h, `<path d="${d} H${w}" fill="none" stroke="${c1}" stroke-width="1"/>`); },
    barrier: () => pat(w, h, [10, 22, 34, 46, 58].map(r => `<path d="M${w} ${f1(h / 2 - r)} A${r} ${r} 0 0 0 ${w} ${f1(h / 2 + r)}" fill="none" stroke="${c1}" stroke-width=".9"/>`).join('')),
    tide: () => pat(30, 16, `<path d="M0 12 C8 4 16 4 20 9 C21 6 18 4 16 6" fill="none" stroke="${c1}" stroke-width="1"/>`),
    starburst: () => pat(40, 30, `<path d="${STAR4(8, 8, 3)} ${STAR4(28, 20, 2)}" fill="${c1}"/>`),
    spears: () => pat(12, h, L(6, h, 6, h * .25, c1, .9) + `<path d="M4.5 ${f1(h * .3)} L6 ${f1(h * .1)} L7.5 ${f1(h * .3)}Z" fill="${c1}"/>`),
    suits: () => pat(30, 28, `<path d="M8 4 L11 8 L8 12 L5 8Z" fill="none" stroke="${c1}" stroke-width=".9"/>` + Ci(22, 17, 1.6, c1) + Ci(20, 20, 1.6, c1) + Ci(24, 20, 1.6, c1) + L(22, 19, 22, 23, c1, .9)),
    blast: () => pat(w, h, Array.from({length: 12}, (_, i) => { const t = i * Math.PI / 6, cx = w - 30, cy = h / 2; return L(cx + Math.cos(t) * 10, cy + Math.sin(t) * 10, cx + Math.cos(t) * 44, cy + Math.sin(t) * 44, c1, .9); }).join('')),
    masonry: () => pat(24, 12, `<path d="M0 .5 H24 M0 6.5 H24 M6 .5 V6.5 M18 6.5 V12.5" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    rivets: () => pat(14, 14, Ci(7, 7, 1.6, c1) + Ci(6.5, 6.5, .5, T.mist, .7)),
    smoke: () => pat(40, h, `<path d="M0 ${f1(h * .7)} C10 ${f1(h * .5)} 14 ${f1(h * .9)} 22 ${f1(h * .6)} S36 ${f1(h * .3)} 40 ${f1(h * .5)}" fill="none" stroke="${c1}" stroke-width="2" stroke-opacity=".6"/><path d="M0 ${f1(h * .3)} C12 ${f1(h * .15)} 26 ${f1(h * .45)} 40 ${f1(h * .25)}" fill="none" stroke="${c2}" stroke-width=".8"/>`),
    warpaint: () => pat(30, h, `<path d="M4 ${f1(h * .8)} L12 ${f1(h * .2)} M9 ${f1(h * .85)} L17 ${f1(h * .25)} M14 ${f1(h * .9)} L22 ${f1(h * .3)}" fill="none" stroke="${c1}" stroke-width="2.2" stroke-opacity=".6" stroke-linecap="round"/>`),
    incline: () => pat(w, h, L(gx0, h - 3, w, 8, c1, 1) + L(gx0, h - 12, w, -1, c1, .6) + L(gx0 + 30, h, w, 17, c1, .6)),
    pentas: () => pat(30, 26, `<path d="${STAR5(8, 8, 3)} ${STAR5(22, 19, 2.4)}" fill="${c1}"/>`),
    filigree: () => pat(32, 20, `<path d="M2 10 C2 4 10 4 10 10 C10 14 6 14 6 11 M30 10 C30 16 22 16 22 10 C22 6 26 6 26 9" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    snips: () => pat(28, h, `<path d="M6 ${f1(h * .3)} q6 4 12 0 M14 ${f1(h * .75)} q6 -4 12 0" fill="none" stroke="${c1}" stroke-width="1.1"/>`),
    ranks: () => pat(10, 9, `<path d="M2 7 a3 3 0 0 1 6 0Z" fill="${c1}" fill-opacity=".35" stroke="${c1}" stroke-width=".6"/>`),
    sprigs: () => pat(22, 18, `<path d="M3 16 C8 12 12 8 19 3" fill="none" stroke="${c1}" stroke-width=".8"/><ellipse cx="8" cy="10" rx="2.6" ry="1.2" transform="rotate(-50 8 10)" fill="${c1}" fill-opacity=".6"/><ellipse cx="15" cy="9" rx="2.6" ry="1.2" transform="rotate(20 15 9)" fill="${c1}" fill-opacity=".6"/>`),
    denticle: () => pat(8, 6, `<path d="M0 5 L4 1 L8 5" fill="none" stroke="${c1}" stroke-width=".9"/>`),
    mist: () => pat(w, h, `<path d="M${f1(gx0)} ${f1(h * .7)} C${f1(gx0 + 40)} ${f1(h * .4)} ${f1(w - 60)} ${f1(h * .95)} ${w} ${f1(h * .45)}" fill="none" stroke="${c1}" stroke-width="3" stroke-opacity=".5"/><path d="M${f1(gx0 + 20)} ${f1(h * .3)} C${f1(gx0 + 70)} ${f1(h * .1)} ${f1(w - 40)} ${f1(h * .6)} ${w} ${f1(h * .2)}" fill="none" stroke="${T.lace}" stroke-width="1.6" stroke-opacity=".45"/>`),
    // U6（gate U0 §3.2）：只有颜色区分的条目补的纹理（长线 / 同心结）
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
    case 'glint': case 'star': return `<path d="M${x} ${f1(y - 3)} L${f1(+x + .8)} ${y} L${x} ${f1(+y + 3)} L${f1(x - .8)} ${y}Z M${f1(x - 3)} ${y} L${x} ${f1(+y + .8)} L${f1(+x + 3)} ${y} L${x} ${f1(y - .8)}Z" fill="${kind === 'star' ? T.mist : c}"/>`;
    case 'spark': case 'streak': return `<line x1="${x}" y1="${y}" x2="${f1(+x + (kind === 'streak' ? 10 : 4))}" y2="${f1(y - (kind === 'streak' ? 0 : 2))}" stroke="${c}" stroke-width="1.3" stroke-linecap="round"/>`;
    case 'snow': return `<circle cx="${x}" cy="${y}" r="1.3" fill="${T.mist}"/>`;
    case 'ember': return `<circle cx="${x}" cy="${y}" r="1.4" fill="${c}"/>`;
    case 'voidmote': return `<circle cx="${x}" cy="${y}" r="1.5" fill="${c}" fill-opacity=".9"/>`;
    case 'leaf': return `<path d="M${x} ${y} q2 -3 5 -2 q-2 3 -5 2Z" fill="${c}"/>`;
    case 'chip': return `<path d="M${x} ${y} l2.4 .8 l-1.2 2Z" fill="${c}"/>`;
    default: return `<circle cx="${x}" cy="${y}" r="1.2" fill="${c}"/>`;
  }
}
const DRIFT = {leaf: [.7, .6], chip: [.5, 1], snow: [0, 1], ember: [0, -1], voidmote: [0, -1], mote: [0, -1], spark: [1, -.6], streak: [1, 0]};

// ---------------------------------------------------------------- 绣章（U6 r2：George 的原话"每个称号一个专属横幅特效"）
// 每个称号一枚：静态 = 一枚贴布绣 / 线迹小图（布片 α ≤ .28 + 线色 0.9px 锁边，不画实心亮色剪贴画），放在名字区和缎带之间的空列；
// 有的再在下摆 / 上缘 / 右侧布面上画一段（绝对坐标）。动作按称号的意思设计（顶针按点阵、线轴绕线、补丁落下锁边……），
// 全部是一次性的；每个动作的最后一帧 = 静态（关键帧终点都是恒等变换 / 不透明 / 画满）。
// 动作词（CSS 见下面 .v-*）：draw 画线 · fade 显现 · pop 轻弹 · drop 落下 · rise 浮起 · sl / sr 从左 / 右滑入 · sd 斜着扎入 · spin 转入 ·
// swing 摆一个来回 · press 按下去 · tilt 歪着落定 · gy / gyt 从下 / 上长出 · gx 从左展开 · flip 翻面 · shake 震一下 · breathe 呼吸一次 ·
// billow 鼓起 · rot 绕支点转（支点 = 组的几何中心，用透明圆 K.pv 把中心放到支点上）。演员（.a，静态不可见）：mv 走一段、dr 漂走。
// 一形一义：不画四孔 / 两孔纽扣（纽扣一律无孔包扣）、不画别针（大头针可以）、不画蝴蝶结、不画十字 X、不画粉色线结、不画 --gwen 平针虚线、不画雾环。
const f2 = n => (Math.round(n * 1000) / 1000).toString();
function kit(G, t, T, rnd) {
  const p = t.palette, LC = t.line;
  const K = {G, w: G.W, h: G.H, LC, pal: p, T, rnd, tier: t.tier, knot: t.knot,
    d0: p[0], d1: p[1] || p[0], d2: p[2] || p[1] || p[0], d3: p[3] || p[2] || p[1] || p[0], d4: p[4] || p[0],
    silver: T.silver, mist: T.mist, lav: T.lav, deep: T.deep, gold: t.tier === 'silver' ? T.copper : T.gold};
  const ex = (k, len, x) => `--k:${f2(k)};--len:${f2(len)};--kr:${f2(Math.max(0, .9 - k - len))}${x ? ';' + x : ''}`;
  const sty = (verb, k, len, x) => verb ? ` class="v v-${verb}" style="${ex(k, len, x)}"` : '';
  K.p = (d, verb, k, len, o = {}) => `<path d="${d}"${sty(verb, k, len, o.ex)} fill="${o.fill || 'none'}"${o.fo != null ? ` fill-opacity="${o.fo}"` : ''} stroke="${o.st || LC}" stroke-width="${o.sw || 1}"${o.so != null ? ` stroke-opacity="${o.so}"` : ''}${verb === 'draw' ? ' pathLength="1" stroke-dasharray="1 1"' : ''} vector-effect="non-scaling-stroke" stroke-linecap="round" stroke-linejoin="round"/>`;
  K.a = (d, verb, k, len, o = {}) => K.p(d, verb, k, len, {fill: o.fill || K.d0, fo: o.fo != null ? o.fo : .28, st: o.st || LC, sw: o.sw || .9, ex: o.ex, so: o.so});
  K.f = (d, verb, k, len, fill, fo = 1, x) => `<path d="${d}"${sty(verb, k, len, x)} fill="${fill}" fill-opacity="${fo}"/>`;
  K.c = (x, y, r, verb, k, len, o = {}) => `<circle cx="${f1(x)}" cy="${f1(y)}" r="${r}"${sty(verb, k, len, o.ex)} fill="${o.fill || (o.st ? 'none' : LC)}"${o.fo != null ? ` fill-opacity="${o.fo}"` : ''}${o.st ? ` stroke="${o.st}" stroke-width="${o.sw || .9}" vector-effect="non-scaling-stroke"` : ''}/>`;
  K.g = (inner, verb, k, len, x) => `<g${sty(verb, k, len, x)}>${inner}</g>`;
  K.at = (x, y, inner, rot = 0, sc = 1) => `<g transform="translate(${f1(x)} ${f1(y)})${rot ? ` rotate(${rot})` : ''}${sc !== 1 ? ` scale(${sc})` : ''}">${inner}</g>`;
  K.pv = r => `<circle r="${r}" fill="none"/>`;                                  // 透明圆：让组的几何中心落在支点上（rot / swing 绕它转）
  K.mv = (inner, ax, ay, bx, by, k, len) => `<g class="a a-mv" style="${ex(k, len, `--ax:${f1(ax)}px;--ay:${f1(ay)}px;--bx:${f1(bx)}px;--by:${f1(by)}px`)}">${inner}</g>`;
  K.dr = (inner, dx, dy, k, len) => `<g class="a a-dr" style="${ex(k, len, `--dx:${f1(dx)}px;--dy:${f1(dy)}px`)}">${inner}</g>`;
  K.needle = () => `<path d="M-9 0 L5 -.9 L9 0 L5 .9Z" fill="${T.silver}"/><ellipse cx="-6.2" cy="0" rx="1.7" ry=".45" fill="${T.deep}"/><circle cx="8.4" cy="0" r=".7" fill="${T.mist}"/>`;
  K.star4 = (x, y, r, fill) => `<path d="M${f1(x)} ${f1(y - r)} L${f1(x + r * .28)} ${f1(y)} L${f1(x)} ${f1(y + r)} L${f1(x - r * .28)} ${f1(y)}Z M${f1(x - r)} ${f1(y)} L${f1(x)} ${f1(y + r * .28)} L${f1(x + r)} ${f1(y)} L${f1(x)} ${f1(y - r * .28)}Z" fill="${fill}"/>`;
  K.btn = (x, y, r, fill) => `<circle cx="${f1(x)}" cy="${f1(y)}" r="${r}" fill="${fill}" fill-opacity=".55" stroke="${LC}" stroke-width=".8" vector-effect="non-scaling-stroke"/><circle cx="${f1(x - r * .25)}" cy="${f1(y - r * .25)}" r="${f2(r * .45)}" fill="none" stroke="${T.mist}" stroke-opacity=".55" stroke-width=".6" vector-effect="non-scaling-stroke"/>`;   // 包扣：无孔（孔 = 币 / 白银徽章）
  K.spool = (x, y, s, fill) => `<g transform="translate(${f1(x)} ${f1(y)}) scale(${s})"><rect x="-2.6" y="-4" width="5.2" height="8" fill="${fill}" fill-opacity=".7"/><path d="M-3.6 -4.4 H3.6 M-3.6 4.4 H3.6" stroke="${LC}" stroke-width="1.4" vector-effect="non-scaling-stroke"/></g>`;
  // 几何：空列（名字区右沿 → 缎带 / 默契块左沿）中心 + 缩放，下摆一道的 y，布面右段的起止
  const c0 = G.col[0], c1 = G.col[1];
  K.cx = (c0 + c1) / 2; K.cy = G.H / 2; K.s = Math.max(.72, Math.min(1.15, (c1 - c0) / 20, (G.H - 14) / 20));
  K.x0 = Math.max(10, G.nz - 24); K.x1 = G.W - 10; K.bot = Math.min(G.H - 4, Math.max(G.tb + 5, G.H - 7)); K.top = 4;
  K.r0 = Math.min(G.W - 40, Math.max(G.nz + 4, K.cx - 10 * K.s));
  K.bx = x => K.cx + (x - 10) * K.s; K.by = y => K.cy + (y - 10) * K.s;          // 绣章框坐标 → 卡片坐标
  return K;
}
const zig = (x0, x1, y, a, step) => { let d = `M${f1(x0)} ${f1(y)}`; for (let x = x0 + step, i = 1; x <= x1; x += step, i++) d += ` L${f1(x)} ${f1(y + (i % 2 ? -a : a))}`; return d; };
const wave = (x0, x1, y, a, per) => { let d = `M${f1(x0)} ${f1(y)}`; for (let x = x0; x < x1; x += per) d += ` q${f1(per / 4)} ${-a} ${f1(per / 2)} 0 q${f1(per / 4)} ${a} ${f1(per / 2)} 0`; return d; };
const HEART = 'M10 17 C3 12 3 6 7 5 C9 4.5 10 6 10 7 C10 6 11 4.5 13 5 C17 6 17 12 10 17Z';
const HEX = (x, y, r) => `M${f1(x)} ${f1(y - r)} L${f1(x + r * .866)} ${f1(y - r / 2)} L${f1(x + r * .866)} ${f1(y + r / 2)} L${f1(x)} ${f1(y + r)} L${f1(x - r * .866)} ${f1(y + r / 2)} L${f1(x - r * .866)} ${f1(y - r / 2)}Z`;
const STAR4 = (x, y, r) => `M${f1(x)} ${f1(y - r)} L${f1(x + r * .28)} ${f1(y)} L${f1(x)} ${f1(y + r)} L${f1(x - r * .28)} ${f1(y)}Z M${f1(x - r)} ${f1(y)} L${f1(x)} ${f1(y + r * .28)} L${f1(x + r)} ${f1(y)} L${f1(x)} ${f1(y - r * .28)}Z`;
const STAR5 = (x, y, r) => 'M' + Array.from({length: 10}, (_, i) => { const a = (i * 36 - 90) * Math.PI / 180, q = i % 2 ? r * .42 : r; return `${f1(x + Math.cos(a) * q)} ${f1(y + Math.sin(a) * q)}`; }).join(' L') + 'Z';
const SHEARS = (K, sc, col) => {            // 小剪刀：两片刃 + 两个指环，支点在 (0,0)；返回 [上刃, 下刃]
  const blade = sg => `<path d="M0 0 L${9 * sc} ${-1.4 * sg * sc} Q${10 * sc} 0 ${9 * sc} ${.4 * sg * sc} L0 ${1.2 * sg * sc}Z" fill="${K.silver}"/><circle cx="${-4 * sc}" cy="${3.4 * sg * sc}" r="${2.3 * sc}" fill="none" stroke="${col}" stroke-width="1.2" vector-effect="non-scaling-stroke"/><path d="M0 0 L${-2.6 * sc} ${2 * sg * sc}" stroke="${col}" stroke-width="1.2" vector-effect="non-scaling-stroke"/>`;
  return [blade(-1) + K.pv(10 * sc), blade(1) + K.pv(10 * sc)];
};
const EMB = {
  // ---------------- 白银 · 起步
  hf_thimble: K => [K.c(10, 10, 7.6, 'ring', .05, .25, {fill: K.d0, fo: .32, st: K.LC, sw: 1}) + K.p('M6 8.4 L10 12.4 L14 8.4', 'draw', .32, .2, {st: K.silver, sw: 1.6}) + K.c(10, 5, .9, 'pop', .5, .15, {fill: K.mist}), ''],
  hf_basting: K => [K.g(K.a('M4.2 16.6 L14.6 5.4 L17.4 2.6 L16 6.2 L5.6 17.6Z', '', 0, 0, {fill: K.silver, fo: .5, sw: .8}) + K.p('M2.4 14 L7.2 18.6', '', 0, 0, {sw: 1.6}) + K.p('M1.6 18.6 L4.6 15.8', '', 0, 0, {st: K.d0, sw: 2}), 'sd', .04, .26, '--dx:-6px;--dy:6px')
    + K.mv(K.star4(0, 0, 2.4, K.mist), 6, 15, 16.4, 3.8, .3, .32) + K.g(K.star4(16.6, 3.4, 2, K.mist), 'pop', .6, .15), ''],
  hf_spool: K => { const helm = (x, y) => `M${f1(x - 2.6)} ${f1(y)} V${f1(y - 2.4)} C${f1(x - 2.6)} ${f1(y - 5.6)} ${f1(x + 2.6)} ${f1(y - 5.6)} ${f1(x + 2.6)} ${f1(y - 2.4)} V${f1(y)}Z`;
    return [K.p('M1 15.6 H19', 'draw', .02, .3, {sw: 1}) + [4, 10, 16].map((x, i) => K.g(K.a(helm(x, 14.6), '', 0, 0, {fill: i === 1 ? K.d1 : K.d0, fo: .5}) + K.p(`M${x - 1.6} 12.2 H${x + 1.6}`, '', 0, 0, {st: K.mist, sw: .8}), 'sl', .1 + i * .12, .22, '--dx:-6px')).join(''),
      K.p(`M${f1(K.r0)} ${f1(K.bot)} H${f1(K.x1)}`, 'draw', .1, .5, {st: K.d1, sw: 1, so: .7}) + K.mv(K.a(helm(0, 0), '', 0, 0, {fill: K.d1, fo: .6}), K.r0, K.bot - 1, K.x1 - 6, K.bot - 1, .25, .6)]; },
  hf_patch: K => [K.p('M2 8 H11 C14 8 14.6 3.4 11.6 3.4 C9.6 3.4 9.2 5.6 10.6 6.2', 'draw', .05, .32, {st: K.d0, sw: 1.4}) + K.p('M2 12 H14 C17.6 12 17.6 17 14.4 17 C12.4 17 12.2 15 13.6 14.5', 'draw', .14, .32, {st: K.d1, sw: 1.4})
    + K.p('M4 15.6 H8.5', 'draw', .3, .15, {sw: 1}) + K.a('M15 2.5 C18.4 1.4 19.4 4.6 16.8 6.8 C15.6 6.2 15 4.6 15 2.5Z', 'tilt', .42, .25, {fill: K.d0, fo: .55}), ''],
  hf_pin: K => [K.g(K.a('M2 15.4 L6.6 11.8 L8.2 14 L3.6 17.6Z', '', 0, 0, {fill: K.d0, fo: .55}) + K.a('M6.9 11.2 L11.6 7.6 L13 9.6 L8.3 13.2Z', '', 0, 0, {fill: K.d1, fo: .45}) + K.a('M11.8 6.8 L16.2 3.4 L17.8 5.8 L13.3 9.2Z', '', 0, 0, {fill: K.d0, fo: .55}), 'gx', .05, .32)
    + K.c(17.3, 4.4, 1.1, 'pop', .42, .15, {fill: K.mist}),
    [0, 1, 2, 3].map(i => { const x = K.r0 + 10 + i * Math.min(20, (K.x1 - K.r0 - 20) / 3), y = K.h - 3;
      return K.p(`M${f1(x)} ${f1(y)} q1 -5 -1.6 -8.4 M${f1(x)} ${f1(y)} q.6 -4 3.4 -6.4 M${f1(x)} ${f1(y)} q-.6 -3 -3.4 -4.6`, 'gy', .2 + i * .08, .2, {st: K.d1, sw: 1}); }).join('')],
  hf_hem: K => [K.p('M1 18.6 H19', 'draw', .02, .15, {sw: .9}) + [4.5, 15.5].map((x, i) => K.g(K.p(`M${x} 18.5 V5.6`, '', 0, 0, {sw: 1.2}) + K.f(`M${x - 1.5} 6 L${x} 1.6 L${x + 1.5} 6Z`, '', 0, 0, K.silver, .9), 'drop', .05 + i * .09, .22)).join('')
    + K.p('M4.5 11 H15.5', 'draw', .35, .25, {st: K.d1, sw: 1.6}),
    K.p(`M${f1(K.r0)} ${f1(K.cy)} H${f1(K.x1)}`, 'draw', .45, .4, {st: K.d1, sw: 1.1, so: .6})],
  hf_button: K => [K.p('M6 18.5 H14', 'draw', .02, .15, {sw: 1}) + K.p('M10 18.5 V10', 'gy', .06, .2, {sw: 1.3}) + K.a('M3.5 7 C7 2.6 13 2.6 16.5 7 C13 11.4 7 11.4 3.5 7Z', 'pop', .22, .25, {fill: K.d0, fo: .45})
    + K.c(10, 7, 1.8, 'pop', .4, .15, {fill: K.d1}),
    K.p(wave(K.r0, K.x1, K.bot - 2, 1.8, 20), 'draw', .2, .55, {st: K.d1, sw: 1.2, so: .7})],
  hf_tape: K => [K.g(K.p('M5 2.6 H15 M5 17.4 H15', '', 0, 0, {sw: 1.4}) + K.a('M6 3 H14 C14 7 11 8.6 10 10 C9 8.6 6 7 6 3Z M6 17 H14 C14 13 11 11.4 10 10 C9 11.4 6 13 6 17Z', '', 0, 0, {fill: K.d1, fo: .2}), 'twirl', .04, .36)
    + K.f('M7.4 16.6 H12.6 C12.2 14.6 10.6 13.4 10 13 C9.4 13.4 7.8 14.6 7.4 16.6Z', 'gy', .45, .3, K.d0, .75) + K.p('M10 10.6 V13', 'fade', .42, .2, {st: K.d0, sw: .8}), ''],
  hf_chalk: K => { const y = Math.min(K.h - 9, K.cy + 8), x0 = K.r0, x1 = K.x1 - 6;
    return [K.c(10, 10, 7.6, 'fade', .02, .2, {fill: K.d0, fo: .25, st: K.LC, sw: .9}) + K.g(K.f('M10 3.4 L11.7 10 L8.3 10Z', '', 0, 0, K.d1, .95) + K.f('M10 16.6 L11.7 10 L8.3 10Z', '', 0, 0, K.silver, .6), 'rot', .1, .4, '--r:-80deg') + K.c(10, 10, .9, 'pop', .3, .15, {fill: K.mist}),
      K.p(`M${f1(x0)} ${f1(y)} C${f1(x0 + 24)} ${f1(y - 10)} ${f1(x1 - 30)} ${f1(y + 6)} ${f1(x1)} ${f1(y - 6)}`, 'draw', .25, .5, {st: K.d1, sw: 1.3}) + K.c(x1, y - 6, 2, 'pop', .72, .15, {fill: K.d1})]; },
  hf_knot: K => [K.a('M1.5 4 H9.5 V10 C9.5 13.5 7.5 15.6 5.5 16.8 C3.5 15.6 1.5 13.5 1.5 10Z', 'sl', .05, .3, {fill: K.d0, fo: .45, ex: '--dx:-6px'}) + K.a('M10.5 4 H18.5 V10 C18.5 13.5 16.5 15.6 14.5 16.8 C12.5 15.6 10.5 13.5 10.5 10Z', 'sr', .05, .3, {fill: K.d1, fo: .45, ex: '--dx:6px'})
    + K.p('M5.5 6.5 V12 M14.5 6.5 V12', 'draw', .4, .2, {sw: 1}), ''],
  hf_lint: K => [K.f('M2.5 15.5 C5.5 6 13 3.6 18.5 5.6 C13 6.2 7.6 9 2.5 15.5Z', 'fade', .12, .2, K.d0, .5) + K.p('M2.5 15.5 C5.5 6 13 3.6 18.5 5.6', 'draw', .05, .22, {st: K.mist, sw: 1.4}),
    [0, 1, 2, 3].map(i => K.dr(K.c(K.r0 + 8 + i * 11, K.cy + 3 + (i % 2) * 4, 1.8, '', 0, 0, {fill: K.d1}), 14, -2, .18, .4)).join('')],
  hf_apron: K => [K.p('M5.5 18 L13 6.6', 'fade', .02, .15, {st: K.d0, sw: 3.2, so: .6}) + K.g(K.p('M10.6 4.6 L15.6 8', '', 0, 0, {sw: 1.4}) + K.p('M13.1 6.3 L15.6 2.4', '', 0, 0, {st: K.silver, sw: 1.6}) + K.c(16, 1.8, 1, '', 0, 0, {fill: K.LC}), 'sd', .15, .3, '--dx:5px;--dy:-7px')
    + K.c(8, 14.2, 1.2, 'pop', .5, .15, {fill: K.d1}), ''],
  // ---------------- 白银 · 条件
  hf_tailor: K => [[0, 1, 2].map(i => K.p(`M4 ${18 - i * 4} L10 ${13 - i * 4} L16 ${18 - i * 4}`, 'draw', .08 + i * .12, .18, {st: i === 2 ? K.silver : K.LC, sw: 1.5})).join('') + K.g(K.star4(10, 2.2, 2.2, K.mist), 'pop', .5, .15),
    K.p(wave(K.r0, K.x1, K.bot - 1, 2.2, 22), 'draw', .2, .6, {st: K.d0, sw: 1.4})],
  hf_shears: K => { const y = K.top + 3, x0 = K.r0, x1 = K.x1 - 4, xt = x0 + (x1 - x0) * .8, bar = (a, b) => `M${f1(a)} ${f1(y)} H${f1(b)} V${f1(y + 3)} H${f1(a)}Z`;
    return [K.g(K.p('M4.5 18.5 L13 3.5', '', 0, 0, {st: K.d1, sw: 1.6}) + K.a('M10.6 3 C14.6 1 19 3 18.4 8.6 C16.8 7.4 14.4 7.2 12.4 8.2Z', '', 0, 0, {fill: K.silver, fo: .55, sw: .8}), 'tilt', .04, .3) + K.p('M1.5 18.6 H11', 'draw', .34, .12, {st: K.d0, sw: 1.4}),
      K.p(bar(x0, x1), 'fade', .05, .15, {sw: .7, so: .7}) + K.f(bar(x0, xt), 'gx', .1, .3, K.d0, .6) + K.dr(K.f(bar(xt, x1), '', 0, 0, K.d0, .6), 0, 6, .42, .3) + K.p(`M${f1(xt)} ${f1(y - 2)} V${f1(y + 5)}`, 'pop', .5, .15, {st: K.mist, sw: 1.3})]; },
  hf_silk: K => [K.a('M2 7.2 H10.5 V3.6 L18 10 L10.5 16.4 V12.8 H2Z', 'sl', .08, .32, {fill: K.d0, fo: .5, ex: '--dx:-10px'}) + K.p('M-2 4.4 H4 M-2 15.6 H4', 'draw', .35, .18, {st: K.d1, sw: 1}), ''],
  hf_denim: K => [K.a('M3 4 C6 5 8 5 10 3.4 C12 5 14 5 17 4 V11 C17 15 13.5 17.2 10 18.2 C6.5 17.2 3 15 3 11Z', 'drop', .05, .28, {fill: K.d1, fo: .45}) + K.p('M10 3.6 V18', 'draw', .28, .2, {sw: .9})
    + [[5.6, 6.4], [14.4, 6.4], [5.6, 12.4], [14.4, 12.4]].map(([x, y], i) => K.c(x, y, 1, 'press', .4 + i * .08, .15, {fill: K.mist})).join(''), ''],
  hf_velvet: K => [K.a('M3 12 C5 11 6 13 7 14 H13 C14 13 15 11 17 12 C16 16 13.6 18.2 10 18.2 C6.4 18.2 4 16 3 12Z', 'rise', .05, .3, {fill: K.d0, fo: .45}) + K.c(10, 6.2, 3.8, 'ring', .3, .3, {fill: K.d1, fo: .25, st: K.LC, sw: 1})
    + K.g(K.star4(10, 6.2, 2, K.mist), 'pop', .55, .15), ''],
  hf_needle: K => [K.g(K.at(8, 10, K.needle()), 'sl', .04, .14, '--dx:-14px') + K.c(18.2, 10, 1.7, 'pop', .2, .2, {fill: K.d0}), ''],
  hf_seam: K => [K.a('M2.5 18 V10 C2.5 5.6 5.4 3 8.4 2.4 L8.8 7 C7 7.4 6.4 8.6 6.4 10 V18Z', 'gy', .05, .25, {fill: K.d0, fo: .4}) + K.a('M17.5 18 V10 C17.5 5.6 14.6 3 11.6 2.4 L11.2 7 C13 7.4 13.6 8.6 13.6 10 V18Z', 'gy', .12, .25, {fill: K.d0, fo: .4})
    + K.a('M8.2 1.2 H11.8 L11.1 7 H8.9Z', 'drop', .45, .22, {fill: K.d1, fo: .75, st: K.mist}), ''],
  hf_loom: K => { const lk = (x, y, r, k) => K.at(x, y, K.p('M-2.8 0 a2.8 1.5 0 1 0 5.6 0 a2.8 1.5 0 1 0 -5.6 0', 'pop', k, .15, {st: K.d1, sw: 1.2}), r);
    return [K.p('M10 2.6 A7.4 7.4 0 1 1 9.99 2.6', 'draw', .04, .35, {sw: 1}) + lk(4.6, 15.4, -45, .35) + lk(8.2, 11.8, 45, .42) + lk(11.8, 8.2, -45, .49) + lk(15.4, 4.6, 45, .56), '']; },
  hf_lace: K => [K.g(K.p('M10 .6 V4.6', '', 0, 0, {sw: 1}) + K.a('M7 5 H13 L14.2 7 V13.6 L12.6 15.8 H7.4 L5.8 13.6 V7Z', '', 0, 0, {fill: K.d0, fo: .35}) + K.c(10, 10.4, 2.4, '', 0, 0, {fill: K.mist, fo: .85})
    + K.p('M5.8 7 H14.2 M5.8 13.6 H14.2', '', 0, 0, {sw: .9}), 'swing', .05, .6, '--o:50% 0%'), ''],
  hf_bobbin: K => [K.g(K.a('M5 6 H15 V14 H5Z', '', 0, 0, {fill: K.d0, fo: .4}) + K.p('M5 8 H15 M5 10 H15 M5 12 H15', '', 0, 0, {st: K.d1, sw: .7}) + K.p('M4 5 V15 M16 5 V15', '', 0, 0, {sw: 1.5}), 'spin', .05, .35),
    K.mv(K.p('M-14 0 H0', '', 0, 0, {st: K.d1, sw: 1.4}), K.bx(18), K.cy, K.x1, K.cy - 4, .3, .3)],
  hf_seam_ripper: K => [K.g(K.a('M5 18.4 V6 H6.6 V3.4 H8.6 V6 H11.4 V3.4 H13.4 V6 H15 V18.4Z', '', 0, 0, {fill: K.d0, fo: .45}) + K.p('M11.2 6 L9.2 9.4 L11.6 12 L9.4 15.2 L10.6 18.4', 'draw', .25, .2, {st: K.mist, sw: 1.1}), 'shake', .45, .25), ''],
  hf_pincushion: K => [K.p('M3.5 18.6 H16.5', 'draw', .02, .15, {sw: 1}) + K.a('M10 18.2 C5.4 16.6 4.6 11.6 7.8 8.2 C8 10.6 9.4 11.2 10 11.2 C9 8 10 4.6 13 2.2 C12.6 6 16.2 8 15.6 12.6 C15.2 16 12.6 18.2 10 18.2Z', 'rise', .08, .35, {fill: K.d0, fo: .45, ex: '--dy:8px'})
    + K.c(10.6, 14.4, 1.3, 'pop', .48, .15, {fill: K.mist}), ''],
  hf_overlock: K => [[[2.5, 7.5, 7.5, 2.5], [9, 9, 15, 3], [3, 15, 9.5, 8.5], [10.5, 16, 17.5, 9], [6, 19, 11, 14], [14, 19.4, 19, 14.4]].map(([a, b, c, d], i) => K.p(`M${a} ${b} L${c} ${d}`, 'draw', .05 + i * .08, .1, {st: i % 2 ? K.mist : K.LC, sw: 1.3})).join(''), ''],
  hf_buttonhole: K => [K.p('M5 8.6 H15 M5 11.4 H15', 'draw', .05, .3, {sw: 1}) + K.p('M6 8.6 v-1 M8 8.6 v-1 M10 8.6 v-1 M12 8.6 v-1 M14 8.6 v-1 M6 11.4 v1 M8 11.4 v1 M10 11.4 v1 M12 11.4 v1 M14 11.4 v1', 'draw', .2, .25, {sw: .7})
    + K.p('M4.6 7.4 V12.6 M15.4 7.4 V12.6', 'pop', .45, .15, {sw: 1.4}) + K.f('M5.5 9.4 H14.5 V10.6 H5.5Z', 'fade', .5, .2, K.mist, .6), ''],
  hf_dart: K => { const dg = `<path d="M-5 5.6 L3.6 -3 L5.8 -5.4 L4.8 -2.2 L-3.8 6.6Z" fill="${K.silver}" fill-opacity=".55" stroke="${K.LC}" stroke-width=".8" vector-effect="non-scaling-stroke"/><path d="M-6.6 3.8 L-2.8 7.6 M-7.2 8.4 L-5.4 6.6" stroke="${K.LC}" stroke-width="1.4" vector-effect="non-scaling-stroke" stroke-linecap="round"/>`;
    return [K.g(K.at(6.4, 10.6, dg), 'sd', .06, .26, '--dx:-6px;--dy:4px') + K.g(K.at(13.6, 9.4, dg), 'sd', .14, .26, '--dx:6px;--dy:-4px'), '']; },
  hf_selvage: K => [K.a('M7 18.4 L8 8 H12 L13 18.4Z', 'gy', .02, .25, {fill: K.d0, fo: .4}) + K.p('M6.4 8 H13.6 M7 8 V5 H13 V8 M10 5 V1.4', 'draw', .2, .25, {sw: 1}) + K.a('M10 1.4 L15.4 2.8 L10 4.2Z', 'billow', .45, .2, {fill: K.d1, fo: .65}), ''],
  hf_weft: K => [[4, 9.5, 15].map((x, i) => K.p(`M${x} 2.5 C${x + 2.4} 7.5 ${x + 2.4} 12.5 ${x} 17.5`, 'draw', .06 + i * .07, .16, {st: i === 1 ? K.mist : K.LC, sw: 1.5})).join(''), ''],
  hf_warp: K => [K.c(12, 9, 6, 'ring', .05, .25, {st: K.LC, sw: 1}) + K.c(12, 9, 2.6, 'ring', .14, .22, {st: K.d1, sw: .9}) + K.p('M12 1.2 V3 M12 15 V16.8 M4.2 9 H6 M18 9 H19.8', 'fade', .25, .15, {sw: 1})
    + K.p('M.5 18 L11 9.8', 'draw', .42, .12, {st: K.mist, sw: 1.1}) + K.c(12, 9, 1, 'pop', .54, .12, {fill: K.mist}), ''],
  hf_lining: K => [K.a('M3.6 2.6 H16.4 V9 C16.4 13.6 13.2 16.6 10 18.2 C6.8 16.6 3.6 13.6 3.6 9Z', 'rise', .05, .3, {fill: K.d0, fo: .45}) + K.p('M3.6 8.2 H16.4', 'draw', .35, .15, {st: K.d1, sw: 1.3}) + K.c(10, 8.2, 1.7, 'pop', .5, .15, {fill: K.d1}), ''],
  hf_snow_stitch: K => { let a = '', x = K.r0, i = 0; while (x < K.x1 - 6) { a += K.p(`M${f1(x)} ${f1(K.bot)} h5`, 'sl', .1 + i * .07, .16, {sw: 1.3, ex: '--dx:-4px'}); x += 9; i++; }
    return [K.p('M10 3 V17 M4 6.5 L16 13.5 M4 13.5 L16 6.5', 'draw', .05, .3, {st: K.d1, sw: .9}) + K.c(10, 10, 1.2, 'pop', .3, .15, {fill: K.mist}), a]; },
  hf_hexknit: K => [K.p(HEX(10, 10, 8), 'draw', .05, .4, {sw: 1}) + K.f(HEX(10, 10, 4.5), 'fade', .45, .2, K.d0, .5) + K.p(HEX(10, 10, 4.5), 'draw', .4, .2, {st: K.d1, sw: .8})
    + `<path class="a a-trace" style="--k:.5;--len:.4;--kr:0" d="${HEX(10, 10, 8)}" pathLength="1" stroke-dasharray=".1 .9" fill="none" stroke="${K.d1}" stroke-width="1.6" vector-effect="non-scaling-stroke" stroke-linecap="round"/>`, ''],
  hf_arena_cuff: K => [K.p('M4 8 L10 4 L16 8 M4 13 L10 9 L16 13', 'draw', .4, .3, {sw: 1.1}) + K.a('M3 15 H17 V18 H3Z', 'rise', .05, .25, {fill: K.d0, fo: .45}),
    K.g(K.f(`M${f1(K.x0)} ${f1(K.h - 12)} H${f1(K.x1)} V${f1(K.h - 8)} H${f1(K.x0)}Z`, '', 0, 0, K.d1, .22), 'rise', .1, .25) + K.g(K.f(`M${f1(K.x0)} ${f1(K.h - 7)} H${f1(K.x1)} V${f1(K.h - 3)} H${f1(K.x0)}Z`, '', 0, 0, K.d0, .3), 'rise', .32, .25)],
  hf_dragon_thread: K => [[3, 8, 13].map((x, i) => K.a(`M${x} 13 a3 3 0 0 1 6 0 Z`, 'pop', .05 + i * .1, .2, {fill: K.d0, fo: .45})).join(''),
    K.p(`M${f1(K.bx(17))} ${f1(K.by(12))} c6 -8 10 6 16 -2 s10 8 ${f1(Math.max(8, K.x1 - K.bx(17) - 32))} 2`, 'draw', .4, .45, {st: K.d1, sw: 1.3})],
  hf_baron_hem: K => [K.a('M4 16 C4 9 7 5 10 4 C13 5 16 9 16 16 Z', 'rise', .05, .3, {fill: K.d0, fo: .35}) + K.c(10, 10.5, 1.5, 'pop', .35, .2, {fill: K.d1}),
    K.p(`M${f1(K.x0)} ${f1(K.h - 4)} H${f1(K.x1)}`, 'draw', .1, .55, {st: K.d0, sw: 2.4}) + K.p(`M${f1(K.x0)} ${f1(K.h - 4.6)} H${f1(K.x1)}`, 'draw', .15, .55, {st: K.d1, sw: .7})],
  hf_purse: K => { const ig = (x, y) => `M${f1(x - 2.8)} ${f1(y + 2.2)} L${f1(x - 2)} ${f1(y - 1.6)} H${f1(x + 2)} L${f1(x + 2.8)} ${f1(y + 2.2)}Z`;
    return [[[4.4, 15.4], [10, 15.4], [15.6, 15.4], [7.2, 11.4], [12.8, 11.4], [10, 7.4]].map(([x, y], i) => K.a(ig(x, y), 'drop', .05 + i * .07, .18, {fill: i % 2 ? K.d1 : K.d0, fo: .6, st: K.gold})).join('') + K.g(K.star4(10, 3.4, 2, K.mist), 'pop', .55, .15), '']; },
  hf_bandage: K => [K.a('M8 2.6 H12 V6.6 C15.4 7.8 16.6 10.6 16 13.6 C15.4 16.6 12.8 18.4 10 18.4 C7.2 18.4 4.6 16.6 4 13.6 C3.4 10.6 4.6 7.8 8 6.6Z', 'fade', .02, .2, {fill: K.d1, fo: .15})
    + K.f('M4.3 12 H15.7 C15.9 15.8 13 18 10 18 C7 18 4.1 15.8 4.3 12Z', 'gy', .15, .3, K.d0, .6) + K.p('M7.4 2.4 H12.6', 'draw', .05, .12, {st: K.silver, sw: 1.6}),
    K.p((() => { const y = K.bot - 4; let d = `M${f1(K.r0)} ${f1(y)}`, x = K.r0; while (x + 26 < K.x1) { d += ` H${f1(x + 12)} l2 -5 l3 9 l2.4 -7 l1.6 3`; x += 21; } return d + ` H${f1(K.x1)}`; })(), 'draw', .3, .45, {st: K.mist, sw: 1.1, so: .85})],
  hf_bubble: K => [K.c(10, 11, 5.6, 'pop', .05, .25, {fill: K.d0, fo: .4, st: K.LC, sw: 1}) + K.c(10, 11, 1.8, 'pop', .2, .15, {fill: K.d1}) + K.p('M1.6 13 C1.6 2.6 18.4 2.6 18.4 13', 'draw', .35, .3, {st: K.mist, sw: 1, so: .85}), ''],
  hf_mender: K => [K.f('M1.5 16 C5 16 5.6 9 10 8 C14.4 7 16.6 10.6 14.2 12.6 C12.6 14 10.6 12.6 11.6 10.8 C9 11.6 9 16 13 16 H18.5 V18.5 H1.5Z', 'fade', .3, .25, K.d0, .35)
    + K.p('M1.5 16 C5 16 5.6 9 10 8 C14.4 7 16.6 10.6 14.2 12.6 C12.6 14 10.6 12.6 11.6 10.8', 'draw', .06, .35, {st: K.d1, sw: 1.4}) + K.p('M15 2.4 C18.4 3.6 18.8 7.4 16.6 9.2 L16.8 6.8 M16.6 9.2 L14.4 8.4', 'draw', .45, .2, {st: K.mist, sw: 1.1}), ''],
  hf_quickstitch: K => [K.a('M4 9 H14 V12 C14 16 4 16 4 12Z', 'pop', .05, .2, {fill: K.d0, fo: .4}) + K.p('M14 10 C17 10 17 13 14 13', 'draw', .15, .15, {sw: .9}) + K.p('M2.5 17 H15.5', 'fade', .05, .15, {sw: .8})
    + K.dr(K.p('M8 7 C6 5 10 4 8 1.5', '', 0, 0, {st: K.mist, sw: .8, so: .8}), 0, -4, .5, .4), ''],
  hf_long_thread: K => [K.p('M3 17 L14 6', 'draw', .02, .12, {st: K.silver, sw: 1.2}) + K.p('M14 6 C20 2 20 12 12 12 C4 12 6 3 11 4', 'draw', .12, .3, {sw: .9}),
    K.p(`M${f1(K.r0)} ${f1(K.h - 5)} H${f1(K.x1 - 4)} Q${f1(K.w - 5)} ${f1(K.h - 5)} ${f1(K.w - 5)} ${f1(K.h - 12)} V12 Q${f1(K.w - 5)} 5 ${f1(K.x1 - 6)} 5 H${f1(K.cx + 14)}`, 'draw', .05, .88, {st: K.d1, sw: 1})],
  hf_friend_knot: K => [K.p('M10 1.5 L16 7.5 L10 13.5 L4 7.5Z M10 4.5 L13 7.5 L10 10.5 L7 7.5Z M7 4.5 L13 10.5 M13 4.5 L7 10.5', 'draw', .05, .45, {st: K.d0, sw: 1.1})
    + K.g(K.p('M10 13.5 V16 M8.6 16 L8 19.5 M10 16 V19.8 M11.4 16 L12 19.5', '', 0, 0, {st: K.d0, sw: .9}) + K.pv(.1), 'swing', .52, .4, '--o:50% 0%'), ''],
  hf_dice: K => [K.g(K.a('M4.5 4.5 H15.5 V15.5 H4.5Z', '', 0, 0, {fill: K.d1, fo: .5}) + K.c(7.3, 7.3, 1.1, '', 0, 0, {fill: K.d0}) + K.c(10, 10, 1.1, '', 0, 0, {fill: K.d0}) + K.c(12.7, 12.7, 1.1, '', 0, 0, {fill: K.d0}), 'spin', .08, .32)
    + K.p('M10 4.5 C8 1.4 12 1.4 10 4.5', 'draw', .45, .2, {sw: .9}), ''],
  hf_metronome: K => { const xs = [0, 1, 2, 3].map(i => K.r0 + 6 + i * Math.min(16, (K.x1 - K.r0 - 12) / 4)), y = K.bot - 3;
    return [K.a('M6 18 L8 3 H12 L14 18Z', 'fade', .02, .15, {fill: K.d0, fo: .3}) + K.g(K.p('M10 16 V5', '', 0, 0, {sw: 1.1}) + K.f('M8.8 8 H11.2 V10 H8.8Z', '', 0, 0, K.d1) + K.pv(11), 'swing', .1, .62, '--o:50% 50%'),
      xs.map((x, i) => K.g(K.c(x, y, 1.8, '', 0, 0, {fill: K.pal[i % K.pal.length]}) + K.p(`M${f1(x + 1.7)} ${f1(y)} V${f1(y - 7)}`, '', 0, 0, {sw: .8}), 'drop', .25 + i * .14, .2)).join('')]; },
  hf_tarot_pin: K => [K.g(K.a('M5 2 H15 V18 H5Z', '', 0, 0, {fill: K.d0, fo: .45}) + K.star4(10, 10, 3.6, K.d1), 'flip', .08, .35)
    + K.g(K.p('M2 6.5 L16 3', '', 0, 0, {st: K.silver, sw: .9}) + K.c(2, 6.5, 1.2, '', 0, 0, {fill: K.d1}), 'sd', .5, .2, '--dx:5px;--dy:-1px'), ''],
  // ---------------- 黄金
  hf_couture: K => [K.p('M.5 18.6 C4.6 15 8.6 12 11 10.2', 'draw', .05, .3, {st: K.d1, sw: 1.2, so: .8}) + K.a(STAR5(13, 7, 5.6), 'pop', .3, .25, {fill: K.gold, fo: .5, st: K.gold, sw: .9}) + K.c(13, 7.4, 1, 'pop', .48, .12, {fill: K.mist}), ''],
  hf_brocade: K => [[2.4, 6.2, 10, 13.8, 17.6].map((x, i) => K.g(K.p(`M${x} 18.6 V5.4`, '', 0, 0, {sw: 1.1}) + K.f(`M${f1(x - 1.4)} 5.8 L${x} 1.6 L${f1(x + 1.4)} 5.8Z`, '', 0, 0, i === 2 ? K.gold : K.silver, .9), 'gy', .05 + i * .08, .2)).join('')
    + K.p('M1 13 H19', 'draw', .5, .2, {st: K.gold, sw: 1.2}), ''],
  hf_embroider: K => [K.at(8.6, 10.4, K.a('M-5 -7.4 H5 V7.4 H-5Z', 'fade', .02, .2, {fill: K.d1, fo: .4}), -14) + K.g(K.a('M6 2.6 H16 V17.6 H6Z', '', 0, 0, {fill: K.d0, fo: .55}) + K.p('M7.4 4 H14.6 V16.2 H7.4Z', '', 0, 0, {st: K.gold, sw: .7}), 'flip', .12, .3)
    + K.f('M11 6.4 L14 10.1 L11 13.8 L8 10.1Z', 'pop', .42, .18, K.gold, .9), ''],
  hf_cape: K => [K.g(K.a('M6 3 H14 L18 18 Q10 15 2 18Z', '', 0, 0, {fill: K.d0, fo: .45}) + K.p('M8 4 L6 16 M12 4 L14 16', '', 0, 0, {st: K.d2, sw: .7}) + K.p('M6 3 H14', '', 0, 0, {st: K.gold, sw: 1.4}), 'billow', .05, .45, '--o:50% 0%')
    + K.dr(K.c(17, 6, .8, '', 0, 0, {fill: K.silver}), 9, -3, .45, .4), ''],
  hf_runway: K => { const y = K.bot - 1, x0 = K.r0, x1 = K.x1;
    return [K.a('M3 4 H17 V7.5 H12 V18 H8 V7.5 H3Z', 'fade', .05, .25, {fill: K.d0, fo: .35}),
      K.p(`M${f1(x0)} ${f1(y - 2)} H${f1(x1)} M${f1(x0)} ${f1(y + 2)} H${f1(x1)}`, 'draw', .05, .3, {st: K.gold, sw: .8})
      + `<g class="a a-steps" style="--k:.3;--len:.62;--kr:.05;--s0:${f1(x0 + 8)}px;--s1:${f1(x0 + (x1 - x0) * .38)}px;--s2:${f1(x0 + (x1 - x0) * .66)}px;--s3:${f1(x1 - 8)}px;--sy:${f1(y)}px"><ellipse rx="9" ry="5" fill="${K.mist}" fill-opacity=".28"/></g>`]; },
  hf_tapestry: K => [K.c(10, 10.5, 2.4, 'pop', .04, .15, {fill: K.mist}) + K.c(10, 10.5, 7, 'ring', .22, .3, {st: K.d1, sw: 1.3})
    + [20, 80, 140, 200, 260, 320].map((a, i) => { const t = a * Math.PI / 180; return K.p(`M${f1(10 + Math.cos(t) * 3.8)} ${f1(10.5 + Math.sin(t) * 3.8)} L${f1(10 + Math.cos(t) * 5.6)} ${f1(10.5 + Math.sin(t) * 5.6)}`, 'draw', .14 + i * .02, .12, {sw: 1.1}); }).join(''), ''],
  hf_scissor_dance: K => { const [a, b] = SHEARS(K, .8, K.gold);
    return [K.at(10, 10, K.g(K.at(-2, 0, a + b) + K.pv(9), 'rot', .06, .6, '--r:-360deg') + [0, 72, 144, 216, 288].map((d, i) => { const t = (d - 90) * Math.PI / 180; return K.p(`M${f1(Math.cos(t) * 8.4)} ${f1(Math.sin(t) * 8.4)} l${f1(Math.cos(t) * 1.8)} ${f1(Math.sin(t) * 1.8)}`, 'pop', .14 + i * .11, .12, {sw: 1.3}); }).join('')), '']; },
  hf_quilt_wall: K => [K.g(K.a('M4 2.4 H16 V13.6 C16 15.8 13 17.6 10 18.2 C7 17.6 4 15.8 4 13.6Z', '', 0, 0, {fill: K.d0, fo: .45}) + K.p('M4 7 H16 M4 11.6 H16', '', 0, 0, {st: K.gold, sw: .9}), 'drop', .05, .25, '--dy:-9px')
    + K.p('M.6 19.2 H19.4', 'draw', .3, .15, {sw: 1.4}) + K.p('M1 17 l-1 -2 M19 17 l1 -2', 'pop', .32, .15, {st: K.mist, sw: .9}), ''],
  hf_archweaver: K => [K.p('M3 17 L14 6', 'draw', .02, .2, {st: K.d1, sw: 1.3}) + `<g${''}>${K.star4(15, 5, 3.2, K.mist)}</g>`.replace('<g>', `<g class="v v-pop" style="--k:.22;--len:.2;--kr:.48">`),
    K.p(wave(K.r0, K.x1, K.bot - 3, 3, 24), 'draw', .1, .6, {st: K.d1, sw: 1.1}) + K.p(wave(K.r0, K.x1, K.bot - 3, -3, 24), 'draw', .16, .6, {st: K.lav, sw: 1.1})],
  hf_steel_needle: K => [K.g(K.p('M2 18 L13.5 6.5', '', 0, 0, {st: K.d0, sw: 1.5}) + K.p('M3.4 15.4 L5 13.8', '', 0, 0, {st: K.deep, sw: .7}), 'sd', .04, .18, '--dx:-6px;--dy:6px')
    + [0, 72, 144, 216, 288].map((a, i) => { const t = (a - 45) * Math.PI / 180; return K.p(`M15.5 4.5 l${f1(Math.cos(t) * 3.6)} ${f1(Math.sin(t) * 3.6)}`, 'draw', .26 + i * .04, .14, {st: K.gold, sw: 1.1}); }).join('') + K.c(15.5, 4.5, 1, 'pop', .28, .15, {fill: K.mist}), ''],
  hf_lighthouse: K => [K.a('M8 18 L9 7 H11 L12 18Z', 'gy', .02, .25, {fill: K.d2, fo: .3}) + K.p('M8.4 14 H11.6 M8.7 10.5 H11.3', 'fade', .2, .15, {st: K.d0, sw: 1}) + K.p('M8.5 7 H11.5 V4.5 H8.5Z M8 4.5 L10 2.5 L12 4.5', 'draw', .15, .2, {sw: .9}) + K.c(10, 5.7, .9, 'fade', .3, .15, {fill: '#FFE6A8'}), ''],
  hf_harvest: K => { const n = 10, xs = Array.from({length: n}, (_, i) => K.r0 + 2 + i * (K.x1 - K.r0 - 4) / (n - 1));
    return [K.p('M7 18 L10 5 M10 18 V4 M13 18 L10 5 M8 11 H12', 'fade', .02, .2, {st: K.d0, sw: 1}),
      xs.map((x, i) => K.g(K.p(`M${f1(x)} ${f1(K.h - 3)} V${f1(K.h - 11)}`, '', 0, 0, {st: K.d1, sw: .8}) + `<ellipse cx="${f1(x)}" cy="${f1(K.h - 12.5)}" rx="1.2" ry="2.4" fill="${K.d0}" fill-opacity=".8"/>`, 'gy', .08 + i * .05, .22)).join('')]; },
  hf_iron_thimble: K => [K.a('M4 18.2 V7 C4 4 6.6 2.4 10 2.4 C13.4 2.4 16 4 16 7 V18.2Z', 'drop', .05, .28, {fill: K.d0, fo: .45}) + K.p('M10 2.6 V18.2', 'fade', .22, .15, {sw: .8}) + K.p('M5.4 9 H14.6', 'draw', .32, .16, {st: K.mist, sw: 1.5})
    + [[6.4, 14.4], [13.6, 14.4], [6.4, 5.6], [13.6, 5.6]].map(([x, y], i) => K.c(x, y, .9, 'press', .45 + i * .06, .14, {fill: K.gold})).join(''), ''],
  hf_red_thread: K => { const y = K.h - 6, kx = K.G.rx - 6, ky = Math.min(K.h - 8, K.cy + 6);
    return ['', K.p(`M${f1(K.x0)} ${f1(y)} C${f1(K.x0 + 50)} ${f1(y + 3)} ${f1(kx - 40)} ${f1(y + 2)} ${f1(kx)} ${f1(ky)}`, 'draw', .08, .5, {st: K.d0, sw: 1.3})
      + K.g(K.p(`M${f1(kx - 5)} ${f1(ky + 1)} C${f1(kx - 2)} ${f1(ky - 5)} ${f1(kx + 3)} ${f1(ky - 5)} ${f1(kx + 2)} ${f1(ky)} C${f1(kx + 1)} ${f1(ky + 4)} ${f1(kx - 2)} ${f1(ky + 3)} ${f1(kx - 1)} ${f1(ky)}`, '', 0, 0, {st: K.knot, sw: 1.7}), 'press', .6, .22)]; },
  hf_convoy: K => { const y = 9, xs = [0, 1, 2].map(i => K.r0 + 8 + i * Math.min(22, (K.x1 - K.r0 - 16) / 3));
    return [K.p('M5 3 V18', 'fade', .02, .15, {st: K.silver, sw: 1}) + K.a('M5.5 3.5 L16 6.5 L5.5 9.5Z', 'billow', .1, .35, {fill: K.d0, fo: .45, ex: '--o:0% 50%'}),
      K.p(`M${f1(K.r0)} ${f1(y - 4)} Q${f1((K.r0 + K.x1) / 2)} ${f1(y)} ${f1(K.x1)} ${f1(y - 4)}`, 'draw', .05, .28, {sw: .8}) + xs.map((x, i) => K.g(K.a(`M${f1(x - 4)} ${f1(y - 3)} H${f1(x + 4)} L${f1(x)} ${f1(y + 5)}Z`, '', 0, 0, {fill: [K.d0, K.d1, K.d2][i], fo: .5}), 'sl', .3 + i * .12, .22, '--dx:-12px')).join('')]; },
  hf_five_spools: K => { const n = 5, xs = Array.from({length: n}, (_, i) => K.r0 + 6 + i * Math.min(13, (K.x1 - K.r0 - 30) / (n - 1))), y = K.bot - 4, px = K.x1 - 4, py = y - 2;
    return ['', xs.map((x, i) => K.g(K.spool(x, y, .8, K.pal[i % K.pal.length]), 'rise', .06 + i * .08, .2)).join('') + xs.map((x, i) => K.p(`M${f1(x)} ${f1(y - 3.6)} Q${f1((x + px) / 2)} ${f1(y - 10)} ${f1(px)} ${f1(py)}`, 'draw', .5 + i * .03, .3, {st: K.pal[i % K.pal.length], sw: .8})).join('')]; },
  hf_dragon_robe: K => { const y = K.bot - 2, d = `M${f1(K.x0)} ${f1(y)} C${f1(K.x0 + 40)} ${f1(y - 9)} ${f1(K.x0 + 70)} ${f1(y + 5)} ${f1((K.x0 + K.x1) / 2 + 20)} ${f1(y - 3)} S${f1(K.x1 - 20)} ${f1(y - 8)} ${f1(K.x1)} ${f1(y - 4)}`;
    return [K.a('M3 4 L10 13 L17 4 V18 H3Z', 'fade', .02, .2, {fill: K.d0, fo: .3}) + K.p('M3 4 L10 13 L17 4', 'draw', .1, .3, {st: K.gold, sw: 1.3}),
      K.p(d, 'draw', .05, .5, {st: K.d0, sw: 2.6, so: .9}) + K.p(d, 'draw', .1, .5, {st: K.gold, sw: .8, ex: ''}) + K.p(`M${f1(K.x1)} ${f1(y - 4)} l-5 -3 l1 3 l-1 3Z`, 'pop', .52, .15, {st: K.gold, sw: .9, fill: K.d0, fo: .8})]; },
  hf_baron_mantle: K => [K.g(K.a('M4 3 H16 L18 18 Q14 16 10 18 Q6 16 2 18Z', '', 0, 0, {fill: K.d0, fo: .5}) + K.p('M7 4 Q6 11 5.5 17 M10 4 V17.4 M13 4 Q14 11 14.5 17', '', 0, 0, {st: K.d1, sw: .7}), 'gyt', .06, .42)
    + K.c(10, 3.2, 1.8, 'pop', .52, .18, {fill: K.gold}) + K.p('M3 3 H17', 'draw', .45, .15, {st: K.gold, sw: 1.2}), ''],
  hf_vanguard: K => [K.g(K.a('M3 6.5 Q10 5 17 6.5 V13.5 Q10 12 3 13.5Z', '', 0, 0, {fill: K.d0, fo: .45}), 'sr', .06, .3, '--dx:9px') + K.p('M6 12 L10 8 L14 12', 'draw', .45, .22, {st: K.gold, sw: 1.4}), ''],
  hf_all_rounder: K => { const n = 5, step = (K.x1 - K.r0) / n;
    return [[0, 72, 144, 216, 288].map((a, i) => { const t = (a - 90) * Math.PI / 180; return K.c(10 + Math.cos(t) * 6.5, 10 + Math.sin(t) * 6.5, 1.8, 'pop', .1 + i * .1, .18, {fill: K.pal[i % K.pal.length]}); }).join('') + K.p('M10 3.5 L16.2 8 L13.8 15.3 H6.2 L3.8 8Z', 'draw', .6, .25, {sw: .7}),
      Array.from({length: n}, (_, i) => K.f(`M${f1(K.r0 + i * step + 1)} ${f1(K.h - 5)} h${f1(step - 2)} v3 h${f1(2 - step)}Z`, 'fade', .1 + i * .1, .18, K.pal[i % K.pal.length], .9)).join('')]; },
  hf_one_trick: K => [K.a('M3 9 H17 V17 H3Z', 'fade', .02, .15, {fill: K.d0, fo: .4}) + K.g(K.a('M3 9 L10 3 L17 9Z', '', 0, 0, {fill: K.d0, fo: .55}) + K.pv(.1), 'rot', .25, .3, '--r:28deg;--o:0% 100%')
    + K.p('M3 9 H17', 'fade', .02, .15, {st: K.d1, sw: 1}) + K.g(K.star4(10, 9.5, 3.2, K.gold), 'rise', .52, .25, '--dy:4px'), ''],
  hf_hundred_faces: K => [[0, 1, 2].flatMap(r => [0, 1, 2].map(c => { const x = 4.5 + c * 5.5, y = 4.5 + r * 5.5;
    return K.g(K.c(x, y, 2.4, '', 0, 0, {fill: K.pal[(r + c) % 3], fo: .55}) + K.c(x - .8, y - .4, .35, '', 0, 0, {fill: K.deep}) + K.c(x + .8, y - .4, .35, '', 0, 0, {fill: K.deep}), 'flip', .08 + (r + c) * .1, .2); })).join(''), ''],
  hf_sharpshooter: K => [K.c(15, 10, 4.6, 'fade', .02, .2, {st: K.d1, sw: 1}) + K.c(15, 10, 2.2, 'fade', .05, .2, {st: K.gold, sw: 1}) + K.c(15, 10, .7, 'fade', .08, .2, {fill: K.gold})
    + K.g(K.p('M1 10 H14.5 M12 8.4 L14.5 10 L12 11.6', '', 0, 0, {st: K.silver, sw: 1.1}) + K.p('M2 10 L0 8 M2 10 L0 12 M4 10 L2 8 M4 10 L2 12', '', 0, 0, {st: K.d0, sw: .9}), 'sl', .3, .16, '--dx:-12px')
    + K.g(K.p('M3 10 C4 13 2 15 3.5 17', '', 0, 0, {st: K.gold, sw: 1}) + K.pv(.1), 'swing', .44, .35, '--o:50% 0%'), ''],
  hf_magister: K => [K.a('M7 3 H13 L16 18 H4Z', 'fade', .02, .2, {fill: K.d0, fo: .45}) + K.p('M4.5 10.5 Q10 13 15.5 10.5', 'draw', .28, .3, {st: K.gold, sw: 1.3}) + K.p('M6 10.9 v1.2 M8 11.5 v1.2 M10 11.7 v1.2 M12 11.5 v1.2 M14 10.9 v1.2', 'draw', .45, .2, {st: K.deep, sw: .6})
    + `<g class="v v-pop" style="--k:.6;--len:.18;--kr:.12">${K.star4(8, 6.5, 1.6, K.mist)}</g><g class="v v-pop" style="--k:.68;--len:.18;--kr:.04">${K.star4(12.5, 15, 1.6, K.mist)}</g>`, ''],
  hf_hidden_sleeve: K => [K.p('M1.5 15 C3.6 11.6 7 13.4 6 15.6 C5 17.6 8.6 18.8 10.6 16.6 M3 9.6 C5 8 7.4 9 7 10.6', 'fade', .02, .3, {st: K.lav, sw: 1.1, so: .7})
    + K.g(K.a('M6.2 14.4 L15 4.6 L17.6 2.4 L16.4 5.4 L7.6 15.6Z', '', 0, 0, {fill: K.silver, fo: .5, sw: .8}) + K.p('M4.8 12.8 L8.8 16.8', '', 0, 0, {sw: 1.5}), 'sd', .28, .3, '--dx:-7px;--dy:7px'), ''],
  hf_war_kilt: K => [K.a('M5 17.6 V10.4 C5 6.8 7.4 5 10 5 C12.6 5 15 6.8 15 10.4 V17.6 H12.2 V12.4 H7.8 V17.6Z', 'drop', .05, .28, {fill: K.d0, fo: .5}) + K.p('M5.6 9 C2.6 8.2 1.4 5.2 2.4 2.2', 'draw', .34, .2, {st: K.gold, sw: 1.6})
    + K.p('M14.4 9 C17.4 8.2 18.6 5.2 17.6 2.2', 'draw', .4, .2, {st: K.gold, sw: 1.6}), ''],
  hf_plate_lining: K => [K.p('M4 5 Q10 2 16 5 V16 Q10 19 4 16Z', 'draw', .5, .3, {st: K.d1, sw: 1.6}) + [5, 9, 13].map((y, i) => K.g(K.a(`M4 ${y} Q10 ${y - 3} 16 ${y} V${y + 3.6} Q10 ${y + .6} 4 ${y + 3.6}Z`, '', 0, 0, {fill: K.d0, fo: .55}) + K.c(5.5, y + 1.6, .6, '', 0, 0, {fill: K.mist}) + K.c(14.5, y + 1.6, .6, '', 0, 0, {fill: K.mist}), 'drop', .06 + i * .12, .2)).join(''), ''],
  hf_heartguard: K => [K.p(HEART, 'draw', .06, .42, {st: K.d0, sw: 1.2}) + K.f(HEART, 'fade', .5, .2, K.d0, .3) + K.c(12.6, 8.2, .9, 'pop', .62, .15, {fill: K.mist}), ''],
  hf_bookmaker: K => [K.a('M4 2 H16 V18 H4Z', 'fade', .02, .15, {fill: K.d0, fo: .3}) + [5.5, 8.5, 11.5, 14.5].map((y, i) => K.p(`M5.5 ${y} H14.5`, 'draw', .1 + i * .09, .14, {st: K.d1, sw: .8})).join('') + K.p('M11 3 V17', 'draw', .45, .15, {st: K.gold, sw: .7})
    + K.mv(K.p('M0 0 L5 -5', '', 0, 0, {st: K.gold, sw: 1.2}), 8, 15, 13, 14.5, .55, .2) + K.c(13, 14.5, .8, 'pop', .72, .12, {fill: K.gold}), ''],
  hf_iou: K => [K.a('M7 18.6 L10 13.4 L13 18.6Z', 'fade', .02, .15, {fill: K.d1, fo: .5}) + K.g(K.p('M1.6 16.4 L18.4 10', '', 0, 0, {sw: 1.5}) + K.a('M13.6 10.8 L14 7.4 H17.6 L18 9.4Z', '', 0, 0, {fill: K.gold, fo: .6, st: K.gold}) + K.f('M2 15.6 L1.4 12.6 L4.4 11.6 L5 14.6Z', '', 0, 0, K.d0, .7), 'rot', .1, .4, '--r:24deg')
    + K.g(K.star4(16, 5.4, 1.8, K.mist), 'pop', .55, .15), ''],
  hf_dueling_glove: K => [K.g(K.a('M6 18 V9 L4.4 5 L6 4.4 L7.6 8 V3 H9.2 V8 V2.4 H10.8 V8 V3 H12.4 V8.6 L14.6 6 L15.8 7 L13 12 V18Z', '', 0, 0, {fill: K.d0, fo: .5}) + K.p('M6 15.5 H13', '', 0, 0, {st: K.gold, sw: 1.2}) + K.pv(12), 'toss', .06, .42), ''],
  hf_night_owl: K => { const ps = [[3, 4], [7, 2.5], [12, 3.5], [16, 2]], tip = [15.2, 8.2];
    return [ps.map((q, i) => K.g(K.star4(q[0], q[1], 1.6, K.mist), 'pop', .08 + i * .09, .15)).join('') + K.p('M' + ps.map(q => q.join(' ')).join(' L') + ` L${tip.join(' ')}`, 'draw', .2, .4, {st: K.lav, sw: .6, so: .8})
      + K.f('M15.2 8.2 A6.4 6.4 0 1 0 15.6 17.4 A5 5 0 0 1 15.2 8.2Z', 'fade', .66, .2, K.lav, .25) + K.p('M15.2 8.2 A6.4 6.4 0 1 0 15.6 17.4 A5 5 0 0 1 15.2 8.2Z', 'draw', .55, .25, {st: K.lav, sw: .75}), '']; },
  hf_streak_ribbon: K => { const xs = Array.from({length: 5}, (_, i) => K.r0 + 6 + i * Math.min(13, (K.x1 - K.r0 - 12) / 5)), y = 4;
    return [K.a('M7 3 H13 V17 L10 14.5 L7 17Z', 'gyt', .02, .25, {fill: K.d0, fo: .45}) + K.p('M10 3 V14', 'fade', .2, .15, {st: K.gold, sw: .8}),
      K.p(`M${f1(K.r0)} ${y} H${f1(K.x1)}`, 'draw', .02, .2, {st: K.gold, sw: .8}) + xs.map((x, i) => K.g(K.a(`M${f1(x - 2.2)} ${y} h4.4 v9 l-2.2 -2 l-2.2 2Z`, '', 0, 0, {fill: [K.d0, K.d1, K.d2][i % 3], fo: .55}), 'drop', .15 + i * .12, .2)).join('')]; },
  hf_spark: K => { const r = rng(80), pts = Array.from({length: 5}, (_, i) => [K.r0 + 6 + r() * (K.x1 - K.r0 - 12), i % 2 ? K.bot - 1 : 6 + r() * (K.h - 18)]);
    return [K.g(K.star4(10, 10, 6, K.d1), 'pop', .05, .2) + K.c(10, 10, 1.2, 'pop', .1, .15, {fill: K.mist}), pts.map((q, i) => K.g(K.star4(q[0], q[1], 2.6, [K.d0, K.d1, K.d2][i % 3]), 'pop', .18 + i * .13, .16)).join('')]; },
  hf_secret_keeper: K => [K.a('M3 4 H17 V16 Q10 19 3 16Z', 'fade', .02, .15, {fill: K.d0, fo: .45}) + [6, 10, 14].map((x, i) => K.c(x, 11, .9, 'pop', .45 + i * .08, .14, {fill: K.lav})).join('') + K.p('M3 7 H17', 'fade', .02, .15, {st: K.d2, sw: .8})
    + K.dr(K.f('M1 1 H19 V19 H1Z', '', 0, 0, K.d2, .5), 0, -10, .08, .45), ''],
  hf_collector: K => [K.p('M2 2 H18 V18 H2Z M2 7.3 H18 M2 12.6 H18 M7.3 2 V18 M12.6 2 V18', 'draw', .04, .3, {sw: .7}) + [0, 1, 2].flatMap(r => [0, 1, 2].map(c => K.c(4.7 + c * 5.3, 4.7 + r * 5.3, 1.5, 'pop', .36 + (r * 3 + c) * .05, .12, {fill: [K.gold, K.d2, K.d0][(r + c) % 3]}))).join(''), ''],
  // ---------------- 棱彩
  hf_spindle: K => [K.p('M10 1 V19', 'fade', .02, .15, {st: K.silver, sw: 1}) + K.g(`<ellipse cx="10" cy="13" rx="6" ry="2.2" fill="${K.d0}" fill-opacity=".5" stroke="${K.LC}" stroke-width=".8" vector-effect="non-scaling-stroke"/>`, 'twirl', .05, .5),
    K.p(`M${f1(K.bx(10))} ${f1(K.by(1))} C${f1(K.bx(18))} ${f1(K.by(-4))} ${f1(K.bx(26))} ${f1(K.by(14))} ${f1(K.bx(22))} ${f1(K.by(8))} S${f1(K.x1 - 10)} ${f1(K.bot)} ${f1(K.x1)} ${f1(K.bot - 6)}`, 'draw', .3, .55, {st: K.gold, sw: .9})],
  hf_fleece: K => { const xs = Array.from({length: 5}, (_, i) => K.r0 + 8 + i * Math.min(14, (K.x1 - K.r0 - 16) / 4));
    return [K.a('M5 3 H15 V6 C15 10 12.6 12.2 10 12.2 C7.4 12.2 5 10 5 6Z', 'gy', .05, .25, {fill: K.gold, fo: .45, st: K.gold}) + K.p('M10 12.2 V15.6 M6.6 17.8 H13.4 L12.4 15.6 H7.6Z', 'draw', .2, .2, {st: K.gold, sw: 1})
      + K.p('M5 4.6 C1.8 4.6 1.8 9 5.6 9 M15 4.6 C18.2 4.6 18.2 9 14.4 9', 'draw', .25, .2, {st: K.gold, sw: 1}),
      xs.map((x, i) => K.f(STAR5(x, K.top + 5 + (i % 2) * 2, 3), 'pop', .3 + i * .07, .15, i === 2 ? K.mist : K.gold, .9)).join('')]; },
  hf_crowned: K => [K.g(K.a('M3 15.4 L4 6.4 L7.6 10.4 L10 4.4 L12.4 10.4 L16 6.4 L17 15.4Z', '', 0, 0, {fill: K.d0, fo: .45, st: K.gold}) + K.c(4, 5.6, 1.1, '', 0, 0, {fill: K.gold}) + K.c(10, 3.4, 1.2, '', 0, 0, {fill: K.gold}) + K.c(16, 5.6, 1.1, '', 0, 0, {fill: K.gold})
    + K.p('M3 15.4 H17', '', 0, 0, {st: K.gold, sw: 1.4}), 'drop', .05, .35, '--dy:-9px') + K.c(10, 12.4, 1.5, 'pop', .45, .15, {fill: K.d2}) + K.p('M2 18.4 H18', 'draw', .3, .2, {st: K.d1, sw: 1}), ''],
  hf_seamstress: K => { const [a, b] = SHEARS(K, 1.25, '#3FC4D8');
    return [K.at(6, 10, K.g(a, 'rot', .06, .3, '--r:-34deg') + K.g(b, 'rot', .06, .3, '--r:34deg')) + K.c(6, 10, .9, 'pop', .34, .12, {fill: K.mist}) + K.g(K.star4(18.2, 10, 2.4, '#3FC4D8'), 'pop', .4, .15),
      K.p(`M${f1(K.bx(20))} ${f1(K.by(10))} H${f1(K.x1)}`, 'draw', .4, .35, {st: K.mist, sw: .9, so: .75})]; },
  hf_prism_thread: K => [K.at(10, 10, K.needle(), -35) + K.p('M14 6 C20 9 18 16 11 15 C5 14 4 7 9 6', 'draw', .1, .4, {st: K.d0, sw: 1.3}) + K.p('M14 6 C20 9 18 16 11 15 C5 14 4 7 9 6', 'draw', .16, .4, {st: K.d1, sw: .7}), ''],
  hf_hexweave: K => { const R = 4.4, ord = [[0, 0], [1, 0], [.5, .866], [-.5, .866], [-1, 0], [-.5, -.866], [.5, -.866]];
    return ['', ord.map(([u, v], i) => { const x = K.cx + 4 + u * R * 1.8, y = K.cy + v * R * 1.8; return K.g(`<path d="${HEX(x, y, R)}" fill="${K.pal[i % 4]}" fill-opacity=".38" stroke="${K.LC}" stroke-width=".8" vector-effect="non-scaling-stroke"/>`, 'pop', .08 + i * .07, .2); }).join('')]; },
  hf_midnight: K => [K.c(10, 10, 7.5, 'fade', .02, .2, {st: K.d2, sw: 1}) + K.p('M10 10 L13 12', 'fade', .02, .2, {st: K.mist, sw: 1.2}) + K.g(K.p('M10 10 V3.6', '', 0, 0, {st: K.mist, sw: 1}) + K.pv(6.4), 'rot', .1, .4, '--r:-150deg'),
    K.p(`M${f1(K.r0 + 10)} 3 C${f1(K.r0 + 30)} ${f1(K.h * .4)} ${f1(K.x1 - 30)} ${f1(K.h * .3)} ${f1(K.x1 - 6)} ${f1(K.h - 4)}`, 'draw', .55, .28, {st: K.mist, sw: .8, so: .7})],
  hf_mind_reader: K => ['', [5, 9, 13].map((r, i) => K.c(K.cx + 2, K.cy, r, 'ring', .1 + i * .22, .3, {st: [K.d0, K.d1, K.mist][i], sw: .9})).join('')],
  hf_twin_souls: K => [K.p('M10 17 C3 12 3 6 7 5 C9 4.5 10 6 10 7', 'draw', .2, .45, {st: K.d0, sw: 1.3}) + K.p('M10 17 C17 12 17 6 13 5 C11 4.5 10 6 10 7', 'draw', .2, .45, {st: K.d1, sw: 1.3}),
    K.p(wave(K.r0 - 30, K.bx(10), K.h - 5, 2.4, 14), 'draw', .02, .3, {st: K.d0, sw: .9}) + K.p(wave(K.r0 - 30, K.bx(10), K.h - 5, -2.4, 14), 'draw', .02, .3, {st: K.d1, sw: .9})],
  hf_round_table: K => [[0, 1, 2, 3, 4].map(i => { const a0 = (i * 72 - 90) * Math.PI / 180, a1 = a0 + 72 * Math.PI / 180, r = 7;
    return K.p(`M${f1(10 + Math.cos(a0) * r)} ${f1(10 + Math.sin(a0) * r)} A${r} ${r} 0 0 1 ${f1(10 + Math.cos(a1) * r)} ${f1(10 + Math.sin(a1) * r)}`, 'draw', .08 + i * .05, .35, {st: K.pal[i], sw: 1.4}) + K.c(10 + Math.cos(a0) * r, 10 + Math.sin(a0) * r, 1.1, 'pop', .55 + i * .03, .15, {fill: K.pal[i]}); }).join(''), ''],
  hf_thousand_threads: K => [[-90, -18, 54, 126, 198].map((a, i) => { const t = a * Math.PI / 180; return K.p(`M${f1(10 + Math.cos(t) * 9.6)} ${f1(10.4 + Math.sin(t) * 9.6)} L${f1(10 + Math.cos(t) * 6)} ${f1(10.4 + Math.sin(t) * 6)}`, 'draw', .05 + i * .06, .16, {st: [K.d0, K.d1, K.d2, K.d3, K.mist][i], sw: 1.4}); }).join('')
    + K.at(4.6, 4.6, K.f(HEART, 'pop', .4, .25, K.d0, .55) + K.p(HEART, 'draw', .36, .25, {st: K.mist, sw: 1}), 0, .54), ''],
  hf_grandmaster: K => { const L = (sg, k) => K.p(`M10 18 C${10 - 8 * sg} 15 ${10 - 8 * sg} 6 ${10 - 2 * sg} 2`, 'draw', k, .4, {st: K.d0, sw: 1}) + [15, 11.5, 8, 4.5].map((y, i) => `<ellipse class="v v-pop" style="--k:${f2(k + .1 + i * .07)};--len:.14;--kr:.1" cx="${f1(10 - sg * (6.2 - Math.abs(y - 10) * .25))}" cy="${y}" rx="2" ry="1" transform="rotate(${-40 * sg} ${f1(10 - sg * (6.2 - Math.abs(y - 10) * .25))} ${y})" fill="${K.d0}" fill-opacity=".75"/>`).join('');
    return [L(1, .08) + L(-1, .08) + K.c(10, 10, 1.4, 'pop', .6, .15, {fill: K.gold}), '']; },
  hf_pantheon: K => [K.a('M2 7 L10 2 L18 7Z', 'drop', .45, .2, {fill: K.d0, fo: .5}) + [3.5, 7.5, 11.5, 15.5].map((x, i) => K.f(`M${x - 1} 7.5 H${x + 1} V17 H${x - 1}Z`, 'gy', .08 + i * .07, .22, K.d1, .7)).join('') + K.p('M2 17.6 H18', 'draw', .02, .15, {sw: 1.1}), ''],
  hf_dragon_cloak: K => { const xs = [0, 1, 2, 3].map(i => K.r0 + 6 + i * Math.min(18, (K.x1 - K.r0 - 12) / 4)), y = K.bot;
    return [K.a('M5 3 H15 L18 18 H2Z', 'fade', .02, .2, {fill: K.d0, fo: .3}) + K.p('M5 3 Q10 7 15 3', 'draw', .1, .2, {st: K.gold, sw: 1}),
      K.g(xs.map((x, i) => K.a(`M${f1(x)} ${f1(y)} a6 6 0 0 1 12 0Z`, '', 0, 0, {fill: K.pal[i], fo: .4, st: K.pal[i]})).join('') + K.pv(.1), 'breathe', .2, .55, '--o:50% 100%')]; },
  hf_baron_crown: K => [K.a('M3 13 H17 V17 H3Z', 'fade', .02, .2, {fill: K.d0, fo: .5}) + [4, 7, 10, 13, 16].map((x, i) => K.f(`M${x - 1.4} 13 L${x} ${i === 2 ? 2 : i % 2 ? 6 : 4} L${x + 1.4} 13Z`, 'gy', .1 + i * .07, .2, i === 2 ? K.gold : K.d2, .8)).join('') + K.c(10, 15, 1, 'pop', .55, .15, {fill: K.gold}), ''],
  hf_tower_tailor: K => { const n = 6, step = Math.min(16, (K.x1 - K.r0 - 8) / n), y = K.h - 3;
    return [K.a('M5 18 V7 H6.5 V4.5 H8.5 V7 H11.5 V4.5 H13.5 V7 H15 V18Z', 'gy', .02, .25, {fill: K.d0, fo: .4}) + K.p('M9 18 V13 Q10 11.5 11 13 V18', 'fade', .2, .15, {sw: .8}),
      Array.from({length: n}, (_, i) => { const x = K.r0 + 4 + i * step; return K.p(`M${f1(x)} ${f1(y)} V${f1(y - 9)} h2 v-2 h2 v2 h2 v-2 h2 v2 h${f1(Math.max(0, step - 10))} V${f1(y)}`, 'draw', .05 + i * .07, .18, {sw: .9}) + K.c(x + step / 2 - 1, y - 4, .9, 'pop', .5 + i * .05, .12, {fill: K.gold}); }).join('')]; },
  hf_eternal: K => [K.p('M10 10 C13 5 18.5 5 18.5 10 C18.5 15 13 15 10 10 C7 5 1.5 5 1.5 10 C1.5 15 7 15 10 10', 'draw', .04, .82, {st: K.d0, sw: 1.4}) + K.p('M10 10 C13 5 18.5 5 18.5 10 C18.5 15 13 15 10 10 C7 5 1.5 5 1.5 10 C1.5 15 7 15 10 10', 'draw', .1, .8, {st: K.mist, sw: .5, so: .7}), ''],
  hf_quartet: K => { const y0 = K.cy - 6, xs = [0, 1, 2, 3].map(i => K.r0 + 8 + i * Math.min(13, (K.x1 - K.r0 - 16) / 4));
    return ['', K.p([0, 1, 2, 3, 4].map(i => `M${f1(K.r0)} ${f1(y0 + i * 3)} H${f1(K.x1)}`).join(' '), 'draw', .04, .32, {sw: .6, so: .8}) + K.g(xs.map((x, i) => { const y = y0 + [9, 6, 3, 7.5][i]; return `<ellipse cx="${f1(x)}" cy="${f1(y)}" rx="2.1" ry="1.5" transform="rotate(-20 ${f1(x)} ${f1(y)})" fill="${K.pal[i]}"/>` + K.p(`M${f1(x + 2)} ${f1(y)} V${f1(y - 8)}`, '', 0, 0, {st: K.pal[i], sw: .9}); }).join(''), 'drop', .45, .25)]; },
  hf_vestments: K => [K.p('M10 18.4 C10 14 5.6 11.4 5.6 7.4 C5.6 4.2 9 3.2 10 5.8 C11 3.2 14.4 4.2 14.4 7.4 C14.4 11.4 10 14 10 18.4', 'draw', .05, .45, {st: K.d0, sw: 1.3})
    + K.a('M10 16 C6.6 16.4 3.6 15 2.6 12.4 C5.4 11.8 8.4 13 10 16Z', 'pop', .4, .2, {fill: K.d0, fo: .5}) + K.a('M10 16 C13.4 16.4 16.4 15 17.4 12.4 C14.6 11.8 11.6 13 10 16Z', 'pop', .46, .2, {fill: K.d0, fo: .5}) + K.g(K.star4(10, 8.6, 2, K.mist), 'pop', .6, .15), ''],
  hf_unbroken: K => [K.p('M10 3 A7 7 0 1 1 9.9 3 A5 5 0 1 0 10.1 5', 'draw', .04, .7, {st: K.d0, sw: 1.3}), ''],
  hf_sharkskin: K => [K.p('M1 16.4 H19', 'draw', .02, .2, {st: K.d1, sw: 1}) + K.a('M4.6 16.2 C8 14.4 11.6 8.6 13.4 3 C14.6 8.6 15.6 13 17.4 16.2Z', 'sl', .12, .35, {fill: K.d1, fo: .5, ex: '--dx:-9px'}) + K.f('M3 6.6 L5.2 9.4 L3 12.2 L.8 9.4Z', 'pop', .52, .15, K.d2, .85),
    K.p(wave(K.r0, K.x1, K.h - 5, 1.4, 16), 'draw', .3, .5, {st: K.d1, sw: 1, so: .7})],
  hf_little_seamstress: K => [K.f(HEART, 'fade', .35, .3, K.d1, .3) + K.p(HEART, 'draw', .05, .45, {st: K.mist, sw: 1.1, so: .9}) + K.p('M6.6 9.2 C8 7.6 10 9 10 10.6 C10 12.2 12 12.6 13.4 11.2', 'draw', .3, .3, {st: K.lav, sw: .9})
    + K.g(K.star4(16, 4, 2.4, K.mist), 'pop', .55, .2), ''],

};

// 量名字区：整个名字组（头像 + 名字 + "你" / 离线布标 + 角色行）的文字右沿 + 12px（T12：按整组 bbox，含布标）；夹在 30%–60%。
// U6 r2：另量缎带 / 默契块的左沿（rx）、文字底沿（tb）和两者之间的空列（col，绣章放在这里）。
function measure(host, opt) {
  const w = host.clientWidth || 300, h = host.clientHeight || 60, hr = host.getBoundingClientRect();
  const R = parseFloat(getComputedStyle(host).borderTopLeftRadius) || 10;
  if (opt.swatch) { const c0 = Math.round(w * .6), c1 = w - 10; return {W: w, H: h, R, nz: 0, nzRaw: 0, rx: w, gx0: Math.round(w * .3), gx1: w - 8, col: [c0, c1], tb: h - 8}; }
  let right = 0, tb = 0;
  const textRect = el => { const rg = document.createRange(); rg.selectNodeContents(el); const r = rg.getBoundingClientRect(); return r.width ? r : el.getBoundingClientRect(); };
  host.querySelectorAll(opt.nameSel || '.pt-av, .pt-mname > *, .pt-msub').forEach(e => { const r = e.matches('.pt-msub') ? textRect(e) : e.getBoundingClientRect(); right = Math.max(right, r.right); tb = Math.max(tb, r.bottom); });
  // 右侧内容块：缎带 + 默契块里最靠左的那个（缎带换行到名字下面时只看默契块）
  let rl = Infinity;
  host.querySelectorAll(opt.rightSel || '.pt-mright > *').forEach(e => { const b = e.getBoundingClientRect(); if (b.width && b.top - hr.top < h * .62) rl = Math.min(rl, b.left); });
  const rx = rl < Infinity ? rl - hr.left : w - 12;
  const nzRaw = right ? right - hr.left + 12 : w * .34;
  const nz = Math.min(w * .6, Math.max(w * .3, nzRaw));
  const gx0 = Math.min(nz + 2, rx - 20), gx1 = Math.max(gx0 + 18, rx - 4);
  const c0 = Math.max(nzRaw - 6, nz - 8), c1 = Math.max(c0 + 18, rx - 4);
  return {W: w, H: h, R, nz, nzRaw, rx, gx0, gx1, col: [c0, c1], tb: tb ? tb - hr.top : h * .7};
}

// ---------------------------------------------------------------- mount
// 卡片尺寸一变（缎带 / 默契进出、换行、窗口缩放）就按新尺寸重建静态层；播放中只记下，播完再重建（不切断动画）
const RO = W.ResizeObserver ? new ResizeObserver(es => es.forEach(e => {
  const host = e.target, g = host._tfx && host._tfx.G; if (!g) return;
  if (Math.abs(host.clientWidth - g.W) < 1 && Math.abs(host.clientHeight - g.H) < 1) return;
  if (host._tfxPlaying) host._tfxStale = true; else mount(host, host._tfx.id, host._tfx.opt);
})) : null;
function watch(host) { if (RO && !host._tfxRO) { host._tfxRO = true; RO.observe(host); } }
const VARS = ['--tfx-grad', '--tfx-nz', '--tfx-w', '--tfx-gx', '--tfx-gc', '--tfx-dur', '--tfx-cy'];
function mount(host, id, opt = {}) {
  const t = entry(id);
  stop(host);
  host.querySelectorAll(':scope > .tfx-l').forEach(e => e.remove());
  host.classList.remove('tfx-wait');
  if (!t) { VARS.forEach(k => host.style.removeProperty(k)); host.classList.remove('tfx'); delete host.dataset.family; delete host.dataset.tier; delete host.dataset.tfxId; host._tfx = null; return null; }
  watch(host);
  host._tfxStale = false;
  const T = tok(), G = measure(host, opt), uid = 'tfx' + (++UID), p = t.palette, fam = t.family, tier = t.tier, LC = t.line;
  const ids = {tex: uid + 't', film: uid + 'f', draw: uid + 'd', drawR: uid + 'r', clip: uid + 'c', tz: uid + 'z'};
  host.classList.add('tfx'); host.dataset.family = fam; host.dataset.tier = tier; host.dataset.tfxId = id;
  host.style.setProperty('--tfx-grad', t.grad);
  host.style.setProperty('--tfx-nz', f1(G.nz) + 'px');
  host.style.setProperty('--tfx-w', G.W + 'px');
  host.style.setProperty('--tfx-gx', f1(G.gx0) + 'px');
  host.style.setProperty('--tfx-gc', f1((G.col[0] + G.col[1]) / 2) + 'px');
  host.style.setProperty('--tfx-cy', f1(G.H / 2) + 'px');
  const EK = fam === 'ward' ? (tier === 'gold' ? 'gilt-hair' : tier === 'prism' ? 'film' : 'selvedge') : t.edge;
  const QC = t.edge === 'topstitch' ? T.copper : LC;
  const rnd = rng(t.seed), w = G.W, h = G.H;
  let defs = `<linearGradient id="${ids.film}" x1="0" x2="1">${T.film.map((c, i) => `<stop offset="${i / 4}" stop-color="${c}"/>`).join('')}</linearGradient>`
    + `<clipPath id="${ids.clip}"><path d="${rrect(G, 0)}"/></clipPath>`
    + `<linearGradient id="${ids.tz}g" gradientUnits="userSpaceOnUse" x1="0" x2="${w}" y1="0" y2="0"><stop offset="${f2(G.nz / w)}" stop-color="#fff" stop-opacity="0"/><stop offset="${f2(Math.min(1, (G.nz + w * .18) / w))}" stop-color="#fff"/></linearGradient>`
    + `<mask id="${ids.tz}" maskUnits="userSpaceOnUse" x="-12" y="-12" width="${w + 24}" height="${h + 24}"><rect x="-12" y="-12" width="${w + 24}" height="${h + 24}" fill="url(#${ids.tz}g)"/></mask>`;
  let g = '';
  // 纹理（U6 r2 体系问题 a：白银档 .30 起，看得见；名字区由 tz 遮罩从 0 渐到 1）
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
  // 圣洁：下缘以内 6px 的蕾丝嵌条（两条头边夹扇贝，整条裁进圆角；T7）
  if (fam === 'hallowed') {
    const y1 = h - 6, y0 = h - 13, x0 = Math.max(0, G.gx0 - 8), n = Math.ceil((w - x0) / 10);
    g += `<g class="tfx-static" clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><path d="M${f1(x0 + 4)} ${y1 - .5} ${Array.from({length: n}, () => 'q5 -5.5 10 0').join(' ')}" fill="${T.lace}" fill-opacity=".10" stroke="${T.lace}" stroke-width=".9"/>`
      + `<path d="M${f1(x0)} ${y0} H${w} M${f1(x0)} ${y1} H${w}" stroke="${T.lace}" stroke-width=".8"/>` + Array.from({length: n}, (_, i) => `<circle cx="${f1(x0 + 9 + i * 10)}" cy="${y1 - 3}" r=".7" fill="${T.lace}"/>`).join('') + `</g>`;
  }
  // 绣章（每个称号一枚）：静态 = 末帧；全部裁进卡片
  const K = kit(G, t, T, rnd), E = EMB[id] ? EMB[id](K) : ['', ''];
  g += `<g class="tfx-emb" clip-path="url(#${ids.clip})"><g transform="translate(${f1(K.cx - 10 * K.s)} ${f1(K.cy - 10 * K.s)}) scale(${f2(K.s)})">${E[0]}</g>${E[1]}</g>`;
  // 光（一次性，都在卡片里）：视野锥、涟漪、神殿光、棱彩档的膜光扫一次（G.1：膜色带，不是 --mist 白条）
  const Lk = t.light, gc = (G.col[0] + G.col[1]) / 2;
  if (Lk === 'beam') {
    const gid = uid + 'n';
    defs += `<linearGradient id="${gid}" x1="0" x2="1"><stop offset="0" stop-color="${T.mist}" stop-opacity="0"/><stop offset=".5" stop-color="${T.mist}" stop-opacity=".32"/><stop offset="1" stop-color="${T.mist}" stop-opacity="0"/></linearGradient>`;
    g += `<g clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><g class="tfx-cone"><path d="M40 ${h + 16} L26 -16 L54 -16Z" fill="url(#${gid})"/></g></g>`;
  }
  if (Lk === 'rays') {
    const gid = uid + 'b';
    defs += `<radialGradient id="${gid}"><stop offset="0" stop-color="${T.mist}" stop-opacity=".45"/><stop offset="1" stop-color="${p[0]}" stop-opacity="0"/></radialGradient>`;
    g += `<g clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><ellipse class="tfx-beam" cx="${f1(gc)}" cy="${f1(h * .35)}" rx="34" ry="${f1(h * .7)}" fill="url(#${gid})"/></g>`;
  }
  if (Lk === 'ripple') g += `<g clip-path="url(#${ids.clip})"><circle class="tfx-ripple" cx="${f1(Math.min(w - 20, G.rx + 20))}" cy="${f1(h / 2)}" r="${f1(w * .3)}" fill="none" stroke="${p[0]}" stroke-width="1.4"/></g>`;
  if (Lk === 'sweep' && tier === 'prism') {
    const gid = uid + 'w';
    defs += `<linearGradient id="${gid}" x1="0" x2="1"><stop offset="0" stop-color="${T.film[0]}" stop-opacity="0"/>${T.film.map((c, i) => `<stop offset="${f2(.2 + i * .15)}" stop-color="${c}" stop-opacity=".4"/>`).join('')}<stop offset="1" stop-color="${T.film[4]}" stop-opacity="0"/></linearGradient>`;
    g += `<g clip-path="url(#${ids.clip})" mask="url(#${ids.tz})"><g class="tfx-sweep"><rect x="0" y="-20" width="${f1(Math.min(80, w * .26))}" height="${h + 40}" fill="url(#${gid})" transform="skewX(-20)"/></g></g>`;
  }
  // 粒子（演员，静态不可见）：只在名字区外、卡片以内生成，漂移 ≤ 8px，裁进卡片；分两拨出（gate U6：闪烁 ≤ 3 次/秒，以前一颗一拍）
  const n = t.part_n, kind = t.part;
  let pg = '';
  for (let i = 0; i < n; i++) {
    const x = Math.max(G.gx0, G.nz) + 6 + rnd() * Math.max(10, w - Math.max(G.gx0, G.nz) - 16), y = kind === 'snow' ? 5 + rnd() * 8 : 8 + rnd() * (h - 16);
    const dv = DRIFT[kind] || [rnd() - .5, -1], dist = 5 + rnd() * 3;
    pg += `<g class="tfx-p" style="--k:${i % 2 ? '.44' : '.22'};--dx:${f1(dv[0] * dist)}px;--dy:${f1(dv[1] * dist)}px">${particle(kind, p[1 + (i % Math.max(1, p.length - 1))] || p[0], x, y, rnd())}</g>`;
  }
  if (pg) g += `<g clip-path="url(#${ids.clip})">${pg}</g>`;
  const fr = document.createDocumentFragment();
  const clip = document.createElement('div'); clip.className = 'tfx-l tfx-clip'; clip.setAttribute('aria-hidden', 'true');
  clip.innerHTML = '<div class="tfx-bgw"><div class="tfx-bg"></div></div><div class="tfx-scrim"></div>';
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
  // 快针：针只走半圈的时长（"茶还没凉就收工"）；长线 / 不断之线：针走满整段
  host.style.setProperty('--tfx-sew', id === 'hf_quickstitch' ? '.4' : (id === 'hf_long_thread' || id === 'hf_unbroken') ? '.92' : '.8');
  host._tfx = {id, G, tier, fam, opt};
  return host._tfx;
}

// ---------------------------------------------------------------- 播放（一次）
function stop(host) {
  if (!host) return;
  host.getAnimations({subtree: true}).forEach(an => { if (an.animationName && /^tfx-/.test(an.animationName)) an.finish(); });
  host.classList.remove('tfx-play', 'tfx-equip', 'tfx-fadeonly', 'tfx-wait');
  host._tfxPlaying = false;
}
function play(host, trigger = 'first') {
  if (!host || !host._tfx) return Promise.resolve();
  host.classList.remove('tfx-wait');
  const lv = lvl();
  if (lv === 'off') return Promise.resolve();
  if (host._tfxPlaying) { if (trigger !== 'equip') return Promise.resolve(); stop(host); }   // 播放中不重入；装备打断首次出现
  if (lv === 'lite' && trigger === 'hover') return Promise.resolve();
  host._tfxPlaying = true;
  host.classList.remove('tfx-play', 'tfx-equip', 'tfx-fadeonly');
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
// 等着起播的横幅先藏住（.tfx-wait），不会先露出静态再跳回第 0 帧。
function stagger(hosts, trigger = 'first') {
  const list = hosts.filter(x => x && x._tfx), D = MO.D;
  const order = [...list.filter(x => x.dataset.tier !== 'prism'), ...list.filter(x => x.dataset.tier === 'prism')];
  const trig = order.length > 5 ? 'fade' : trigger, budget = D.tfxPrism;
  if (lvl() !== 'off') order.forEach(x => { if (!x._tfxPlaying) x.classList.add('tfx-wait'); });
  return Promise.all(order.map((x, i) => { const at = Math.max(0, Math.min(i * D.stagger, budget - (trig === 'fade' ? D.lite : durOf(x))));
    return (at ? MO.wait(at) : Promise.resolve()).then(() => { if (x.isConnected && x._tfx) return play(x, trig); x.classList.remove('tfx-wait'); return 0; }); }));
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
/* 底布 = .tfx-bgw（播放时的显现遮罩只挂在这一层）> .tfx-bg（名字区 45% 遮罩，永远不变）：显现遮罩的终点是全不透明，
   所以最后一帧 = 静态（gate U6 阻断 1：以前播放时把名字区遮罩换掉了，末帧名字区是 100% 题色）。lite / off 不挂显现遮罩。 */
.tfx-bgw{position:absolute;inset:0}
.tfx-bg{position:absolute;inset:0;background:var(--tfx-grad);
  -webkit-mask-image:linear-gradient(90deg,rgb(0 0 0/.45) 0 var(--tfx-nz),#000 calc(var(--tfx-nz) + 18%));mask-image:linear-gradient(90deg,rgb(0 0 0/.45) 0 var(--tfx-nz),#000 calc(var(--tfx-nz) + 18%))}
/* 名字区 scrim：--surface-1 55%（逐色验算见 tools/gen_tfx_map.py：名字 ≥ 7:1、角色行 ≥ 4.5:1） */
.tfx-scrim{position:absolute;inset:0;background:linear-gradient(90deg,color-mix(in srgb,var(--surface-1-solid) 55%,transparent) 0 var(--tfx-nz),transparent calc(var(--tfx-nz) + 18%))}
.tfx-svg{position:absolute;left:-12px;top:-12px;overflow:visible;z-index:1}
.tfx-needle{position:absolute;left:0;top:0;width:30px;height:8px;z-index:1;opacity:0;offset-rotate:auto;offset-anchor:80% 50%}
.tfx-edgeR,.tfx-needle-rb{display:none}
.tfx-equip .tfx-edgeR,.tfx-equip .tfx-needle-rb{display:inline}
.tfx-equip .tfx-edgeL,.tfx-equip .tfx-needle-tl{display:none}
/* 错开起播：还没轮到的横幅先藏住，不先露静态再跳回第 0 帧 */
.tfx-wait > .tfx-l{opacity:0}
/* 播放中才出现的演员：静止时不可见 */
.tfx-needle,.tfx-sweep,.tfx-beam,.tfx-cone,.tfx-ripple,.tfx-p,.tfx .a{opacity:0}
.tfx .v,.tfx .a,.tfx-p,.tfx-ripple{transform-box:fill-box;transform-origin:var(--o,50% 50%)}
.tfx .v-gy{--o:50% 100%}.tfx .v-gyt{--o:50% 0%}.tfx .v-gx{--o:0% 50%}
.tfx-sweep,.tfx-cone{transform-box:view-box}

/* ---------- 播放（一次；首次出现 = 从名字区边缘往外；装备 = 从缎带那一端走向名字） ---------- */
/* 底布显现（只在 full；羽化遮罩 28–32px 软边，终点全显） */
@property --tfx-m{syntax:'<length-percentage>';inherits:false;initial-value:100000px}
html[data-motion=full] .tfx-play .tfx-bgw{animation:tfx-fade calc(var(--tfx-dur)*.55) var(--ease-out) calc(var(--tfx-dur)*.12) backwards}
html[data-motion=full] .tfx-play:is([data-family=weave],[data-family=rally]) .tfx-bgw{-webkit-mask-image:linear-gradient(90deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));mask-image:linear-gradient(90deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));animation:tfx-mw calc(var(--tfx-dur)*.7) var(--tfx-ease,var(--ease-sew)) 0ms backwards}
html[data-motion=full] .tfx-play[data-family=rally]{--tfx-ease:var(--ease-drawer)}
html[data-motion=full] .tfx-equip:is([data-family=weave],[data-family=rally]) .tfx-bgw{-webkit-mask-image:linear-gradient(270deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m));mask-image:linear-gradient(270deg,#000 calc(var(--tfx-m) - 28px),transparent var(--tfx-m))}
html[data-motion=full] .tfx-play:is([data-family=epic],[data-family=bond]) .tfx-bgw,html[data-motion=full] .tfx-equip .tfx-bgw{-webkit-mask-image:radial-gradient(circle at var(--tfx-mo,100% 50%),#000 calc(var(--tfx-m) - 32px),transparent var(--tfx-m));mask-image:radial-gradient(circle at var(--tfx-mo,100% 50%),#000 calc(var(--tfx-m) - 32px),transparent var(--tfx-m));animation:tfx-mr calc(var(--tfx-dur)*.6) var(--ease-out) calc(var(--tfx-dur)*.05) backwards}
html[data-motion=full] .tfx-play[data-family=bond]:not(.tfx-equip){--tfx-mo:var(--tfx-gc) 100%}
/* 剪锋：布从空列那道剪口的两侧翻开（gate U6 非阻断 1：以前 60ms 从无到满） */
html[data-motion=full] .tfx-play[data-family=blade]:not(.tfx-equip) .tfx-bgw{-webkit-mask-image:linear-gradient(90deg,transparent calc(var(--tfx-gc) - var(--tfx-m)),#000 calc(var(--tfx-gc) - var(--tfx-m) + 24px),#000 calc(var(--tfx-gc) + var(--tfx-m) - 24px),transparent calc(var(--tfx-gc) + var(--tfx-m)));mask-image:linear-gradient(90deg,transparent calc(var(--tfx-gc) - var(--tfx-m)),#000 calc(var(--tfx-gc) - var(--tfx-m) + 24px),#000 calc(var(--tfx-gc) + var(--tfx-m) - 24px),transparent calc(var(--tfx-gc) + var(--tfx-m)));animation:tfx-mo calc(var(--tfx-dur)*.55) var(--ease-out) calc(var(--tfx-dur)*.12) backwards}
/* 金线：从上缘往下染 */
html[data-motion=full] .tfx-play[data-family=fortune]:not(.tfx-equip) .tfx-bgw{-webkit-mask-image:linear-gradient(180deg,#000 calc(var(--tfx-m) - 20px),transparent var(--tfx-m));mask-image:linear-gradient(180deg,#000 calc(var(--tfx-m) - 20px),transparent var(--tfx-m));animation:tfx-mt calc(var(--tfx-dur)*.6) var(--ease-sew) calc(var(--tfx-dur)*.05) backwards}
.tfx-play .tfx-tex{animation:tfx-fade calc(var(--tfx-dur)*.45) var(--ease-out) calc(var(--tfx-dur)*.3) backwards}
.tfx-play:is([data-family=weave],[data-family=rally]) .tfx-tex{animation:tfx-wipe-l calc(var(--tfx-dur)*.7) var(--tfx-ease,var(--ease-sew)) 0ms backwards}
.tfx-equip:is([data-family=weave],[data-family=rally]) .tfx-tex{animation-name:tfx-wipe-r}
.tfx-play .tfx-edge{animation:tfx-fade calc(var(--tfx-dur)*.35) var(--ease-out) calc(var(--tfx-dur)*.3) backwards}
.tfx-play .tfx-tier{animation:tfx-fade calc(var(--tfx-dur)*.3) var(--ease-out) calc(var(--tfx-dur)*.6) backwards}
.tfx-play .tfx-quilt{animation:tfx-draw calc(var(--tfx-dur)*.55) var(--ease-sew) calc(var(--tfx-dur)*.1) backwards}
.tfx-play .tfx-tack{animation:tfx-fade calc(var(--tfx-dur)*.15) var(--ease-out) calc(var(--tfx-dur)*.62) backwards}
.tfx-play .tfx-static{animation:tfx-fade calc(var(--tfx-dur)*.3) var(--ease-out) calc(var(--tfx-dur)*.55) backwards}
/* 针线 / 圣洁：边由针缝出来（快针半程、长线 / 不断之线全程：--tfx-sew） */
.tfx-play .tfx-draw{animation:tfx-draw calc(var(--tfx-dur)*var(--tfx-sew,.8)) var(--ease-sew) 0ms backwards}
.tfx-play .tfx-needle{animation:tfx-needle calc(var(--tfx-dur)*var(--tfx-sew,.8)) var(--ease-sew) 0ms backwards,tfx-needle-op calc(var(--tfx-dur)*var(--tfx-sew,.8) * 1.1) linear 0ms backwards}
/* 绣章的动作词（每个元素自带 --k 起点 / --len 时长，按档位时长缩放；装备时用 --kr，顺序反过来，画线从另一端画） */
.tfx-play .v,.tfx-play .a{animation-duration:calc(var(--tfx-dur)*var(--len,.3));animation-delay:calc(var(--tfx-dur)*var(--k,0));animation-fill-mode:backwards;animation-timing-function:var(--ease-out)}
.tfx-equip .v,.tfx-equip .a{animation-delay:calc(var(--tfx-dur)*var(--kr,0))}
.tfx-play .v-draw{animation-name:tfx-draw;animation-timing-function:var(--ease-sew)}
.tfx-equip .v-draw{animation-name:tfx-draw-r}
.tfx-play .v-fade{animation-name:tfx-fade}
.tfx-play .v-pop{animation-name:tfx-pop}
.tfx-play .v-drop{animation-name:tfx-drop}
.tfx-play .v-rise{animation-name:tfx-rise}
.tfx-play .v-sl{animation-name:tfx-sl}
.tfx-play .v-sr{animation-name:tfx-sr}
.tfx-play .v-sd{animation-name:tfx-sd}
.tfx-play .v-spin{animation-name:tfx-spin}
.tfx-play .v-rot{animation-name:tfx-rot;animation-timing-function:var(--ease-in-out)}
.tfx-play .v-swing{animation-name:tfx-swing;animation-timing-function:linear}
.tfx-play .v-press{animation-name:tfx-press}
.tfx-play .v-tight{animation-name:tfx-tight}
.tfx-play .v-tilt{animation-name:tfx-tilt}
.tfx-play .v-gy,.tfx-play .v-gyt{animation-name:tfx-gy}
.tfx-play .v-gx{animation-name:tfx-gx}
.tfx-play .v-flip{animation-name:tfx-flip}
.tfx-play .v-shake{animation-name:tfx-shake;animation-timing-function:linear}
.tfx-play .v-breathe{animation-name:tfx-breathe;animation-timing-function:var(--ease-in-out)}
.tfx-play .v-billow{animation-name:tfx-billow}
.tfx-play .v-toss{animation-name:tfx-toss}
.tfx-play .v-twirl{animation-name:tfx-twirl;animation-timing-function:var(--ease-in-out)}
.tfx-play .v-ring{animation-name:tfx-ring}
.tfx-play .v-drain{animation-name:tfx-drain;animation-timing-function:var(--ease-in-out)}
.tfx-play .a-mv{animation-name:tfx-mv;animation-timing-function:var(--ease-sew)}
.tfx-equip .a-mv{animation-name:tfx-mv-r}
.tfx-play .a-dr{animation-name:tfx-dr}
.tfx-play .a-steps{animation-name:tfx-steps;animation-timing-function:var(--ease-in-out)}
.tfx-play .a-trace{animation-name:tfx-trace;animation-timing-function:linear}
/* 光 */
.tfx-play .tfx-cone{animation:tfx-cone calc(var(--tfx-dur)*.65) var(--ease-sew) calc(var(--tfx-dur)*.25) backwards}
.tfx-equip .tfx-cone{animation-name:tfx-cone-r}
.tfx-play .tfx-sweep{animation:tfx-sweep calc(var(--tfx-dur)*.4) var(--ease-in-out) calc(var(--tfx-dur)*.55) backwards}
.tfx-equip .tfx-sweep{animation-name:tfx-sweep-r}
.tfx-play .tfx-beam{animation:tfx-glow calc(var(--tfx-dur)*.55) var(--ease-out) calc(var(--tfx-dur)*.4) backwards}
.tfx-play .tfx-ripple{animation:tfx-ripple calc(var(--tfx-dur)*.6) var(--ease-out) calc(var(--tfx-dur)*.3) backwards}
.tfx-play .tfx-p{animation:tfx-p calc(var(--tfx-dur)*.5) var(--ease-out) calc(var(--tfx-dur)*var(--k)) backwards}

@keyframes tfx-fade{from{opacity:0}}
@keyframes tfx-mw{from{--tfx-m:var(--tfx-nz)}to{--tfx-m:calc(100% + 28px)}}
@keyframes tfx-mr{from{--tfx-m:0px}to{--tfx-m:calc(var(--tfx-w) + 120px)}}
@keyframes tfx-mo{from{--tfx-m:24px}to{--tfx-m:calc(var(--tfx-w) + 40px)}}
@keyframes tfx-mt{from{--tfx-m:0%}to{--tfx-m:calc(100% + 20px)}}
@keyframes tfx-wipe-l{from{clip-path:inset(0 calc(100% - var(--tfx-nz)) 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes tfx-wipe-r{0%{clip-path:inset(0 0 0 100%)}85%{clip-path:inset(0 0 0 var(--tfx-nz))}100%{clip-path:inset(0 0 0 0)}}
@keyframes tfx-draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes tfx-draw-r{from{stroke-dashoffset:-1}to{stroke-dashoffset:0}}
@keyframes tfx-needle{from{offset-distance:0%}to{offset-distance:100%}}
@keyframes tfx-needle-op{0%{opacity:0}6%{opacity:1}88%{opacity:1}100%{opacity:0}}
@keyframes tfx-pop{0%{opacity:0;transform:scale(var(--sc,.86))}45%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-drop{0%{opacity:0;transform:translateY(var(--dy,-6px))}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-rise{0%{opacity:0;transform:translateY(var(--dy,6px))}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-sl{0%{opacity:0;transform:translateX(var(--dx,-8px))}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-sr{0%{opacity:0;transform:translateX(var(--dx,8px))}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-sd{0%{opacity:0;transform:translate(var(--dx,-6px),var(--dy,6px))}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-spin{0%{opacity:0;transform:rotate(-120deg) scale(.9)}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-rot{from{transform:rotate(var(--r,-30deg))}to{transform:none}}
@keyframes tfx-swing{0%{transform:rotate(-18deg)}30%{transform:rotate(14deg)}55%{transform:rotate(-8deg)}78%{transform:rotate(3deg)}100%{transform:none}}
@keyframes tfx-press{0%{opacity:0;transform:scale(1.6)}45%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-tight{from{transform:scaleX(var(--sx,1.15))}to{transform:none}}
@keyframes tfx-tilt{0%{opacity:0;transform:rotate(14deg) translateY(-3px)}40%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-gy{0%{opacity:0;transform:scaleY(.3)}40%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-gx{0%{opacity:0;transform:scaleX(.2)}30%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-flip{0%{opacity:0;transform:scaleX(.12)}40%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-shake{0%,100%{transform:none}20%{transform:translateX(-1.6px)}45%{transform:translateX(1.4px)}70%{transform:translateX(-.8px)}}
@keyframes tfx-breathe{0%,100%{transform:none}50%{transform:scale(1.07)}}
@keyframes tfx-billow{0%{opacity:0;transform:skewX(-16deg) scaleX(.8)}40%{opacity:1;transform:skewX(6deg)}100%{opacity:1;transform:none}}
@keyframes tfx-toss{0%{opacity:0;transform:translate(-8px,-10px) rotate(-150deg)}35%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-twirl{0%,50%,100%{transform:none}25%,75%{transform:scaleX(.35)}}
@keyframes tfx-ring{0%{opacity:0;transform:scale(.55)}40%{opacity:1}100%{opacity:1;transform:none}}
@keyframes tfx-drain{from{transform:translateY(var(--dy,-20px))}to{transform:none}}
@keyframes tfx-mv{0%{opacity:0;transform:translate(var(--ax),var(--ay))}15%{opacity:1}85%{opacity:1}100%{opacity:0;transform:translate(var(--bx),var(--by))}}
@keyframes tfx-mv-r{0%{opacity:0;transform:translate(var(--bx),var(--by))}15%{opacity:1}85%{opacity:1}100%{opacity:0;transform:translate(var(--ax),var(--ay))}}
@keyframes tfx-dr{0%{opacity:0;transform:none}20%{opacity:1}100%{opacity:0;transform:translate(var(--dx),var(--dy))}}
@keyframes tfx-steps{0%{opacity:0;transform:translate(var(--s0),var(--sy))}10%{opacity:1;transform:translate(var(--s0),var(--sy))}30%,40%{transform:translate(var(--s1),var(--sy))}62%,72%{transform:translate(var(--s2),var(--sy))}90%{opacity:1;transform:translate(var(--s3),var(--sy))}100%{opacity:0;transform:translate(var(--s3),var(--sy))}}
@keyframes tfx-trace{0%{opacity:0;stroke-dashoffset:1}15%{opacity:1}85%{opacity:1}100%{opacity:0;stroke-dashoffset:0}}
@keyframes tfx-cone{0%{transform:translateX(-60px);opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(calc(var(--tfx-w) - 20px));opacity:0}}
@keyframes tfx-cone-r{0%{transform:translateX(calc(var(--tfx-w) - 20px));opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(-60px);opacity:0}}
@keyframes tfx-sweep{0%{transform:translateX(-120px);opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(calc(var(--tfx-w) + 40px));opacity:0}}
@keyframes tfx-sweep-r{0%{transform:translateX(calc(var(--tfx-w) + 40px));opacity:0}20%{opacity:1}80%{opacity:1}100%{transform:translateX(-120px);opacity:0}}
@keyframes tfx-glow{0%{opacity:0}40%{opacity:.9}100%{opacity:0}}
@keyframes tfx-ripple{0%{transform:scale(.3);opacity:0}20%{opacity:.7}100%{transform:scale(1);opacity:0}}
@keyframes tfx-p{0%{transform:translate(0,0);opacity:0}20%{opacity:1}100%{transform:translate(var(--dx),var(--dy));opacity:0}}

/* ---------- 档位（只问 MO.level()，写在 <html data-motion>）：lite = 整层静态标志 opacity 0→1（不动遮罩、不动位置）；off = 静态 ---------- */
html[data-motion=lite] .tfx-play *,.tfx-fadeonly *{animation:none!important}
html[data-motion=lite] .tfx-play > .tfx-clip,html[data-motion=lite] .tfx-play > .tfx-svg,.tfx-fadeonly > .tfx-clip,.tfx-fadeonly > .tfx-svg{animation:tfx-fade var(--d-lite) linear backwards!important}
html[data-motion=off] .tfx-play *{animation:none!important}
`;
document.head.append(css);

W.TFX = {mount, play, stop, bindHover, resetHover, stagger, entry, measure, EMB};
}
