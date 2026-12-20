// 针织成就徽章（C.1–C.6；U0 分镜 §2.1 / §2.3 r3.1 终稿形状；U1 合成）。
// 一枚徽章 = viewBox 96 的 SVG：缎带尾（棱彩）→ 外形 + 金属 → 布芯（CC0 经纬织纹 / 绒向 mask + 分类图案，颜色只来自 token）
//          → 缝线圈（垫一道 --bg-deep 阴影针；--gwen 平针 = 我的，--silver 实线 = 队友 owner:'other'）
//          → 纹章（HOF_GLYPHS 刺绣化字形，gate U1 Improver §1：metal-hi 面 + metal-lo 织纹 + ≥64px 缝线描边）
//          → 叠加（隐藏 = 沿布芯下弧的扇贝蕾丝 / 新 = 法式线结）。
// 三档外形：白银 = 两孔纽扣（孔在布面上，和币的四孔同一种语言）；黄金 = 圆角六边形布标；棱彩 = 16 瓣扇贝 + 同一条缎带折出的燕尾。
// 状态：unlocked / locked（样板纸上的粉笔裁片）/ sealed（粉笔六边形 + 银色横向缝死线，两端线结）；叠加 hidden、isNew。
// 灰度下靠形状区分（SKILL §7）：外形、虚实、横线、蕾丝带、线结各不相同。不用 CSS filter；同一份 defs 用 <use> 复用。
{
const NS = 'http://www.w3.org/2000/svg';
const TIERS = ['silver', 'gold', 'prism'];
const STATES = ['unlocked', 'locked', 'sealed'];
// 分类 → 布芯原料纹理（C.0：CC0 织物，灰度单通道）+ 我们画的分类图案（C.3）
const TEX = {a_champ: 'nap', a_special: 'nap', a_app: 'nap', a_coin: 'nap'};   // 其余分类 = weave（和卡片、顶栏同一块布）
const PAT = {
  a_games: '<path d="M0 6L6 0M-1 1L1 -1M5 7L7 5" stroke-width=".7"/>',                               // 斜纹
  a_kill: '<path d="M0 0L3 3L6 0M0 3L3 6L6 3" stroke-width=".6" fill="none"/>',                     // 人字纹
  a_fight: '<path d="M0 6L6 0M0 0L6 6" stroke-width=".45"/>',                                        // 牛仔交叉纹
  a_obj: '<rect width="3" height="3" stroke="none" fill-opacity=".55"/><rect x="3" y="3" width="3" height="3" stroke="none" fill-opacity=".25"/>',   // 格纹
  a_flow: '<path d="M3 0V6" stroke-width=".4"/>',                                                    // 细条纹
  a_collect: '<path d="M0 3L3 0L6 3L3 6Z" stroke-width=".5" fill="none" stroke-dasharray="1 .8"/>',  // 绗缝菱格
  a_party: '<path d="M.5 1.5H2.5M3.5 4.5H5.5M1.5 3.5V5.5M4.5 .5V2.5" stroke-width=".6"/>',            // 编织
  a_champ: '<circle cx="1.5" cy="1.5" r=".35" stroke="none"/><circle cx="4.5" cy="4.5" r=".35" stroke="none"/>',   // 天鹅绒
  a_fun: '<circle cx="3" cy="3" r="1" stroke="none"/>',                                              // 波点
  a_role: '<path d="M1 0V6" stroke-width="1"/><path d="M3.5 0V6" stroke-width=".35"/>',              // 灯芯绒
  a_special: '<path d="M0 0H2V2H0ZM3 3H5V5H3ZM2 2L3 3" stroke-width=".4" fill-opacity=".4"/>',        // 千鸟格
  a_friend: '<path d="M0 2H6M0 4H6" stroke-width=".45" stroke-dasharray="1.2 .9"/>',                 // 双线缝合
  a_coin: '<circle cx="3" cy="3" r=".55" stroke="none"/><path d="M2.2 3H3.8" stroke-width=".3"/>',  // 金线刺绣点
  a_app: '<path d="M0 .6H6M0 1.8H6M0 3H6M0 4.2H6M0 5.4H6" stroke-width=".25"/>',                     // 五线谱
};
const CAT_VAR = c => '--cat-' + String(c || 'a_games').replace(/^a_/, '');

// ---------- 几何（viewBox 0 0 96 96） ----------
const f2 = n => Math.round(n * 100) / 100;
function hexPath(r, rc, cx = 48, cy = 48) {
  const P = [...Array(6)].map((_, i) => [cx + r * Math.cos((-90 + 60 * i) * Math.PI / 180), cy + r * Math.sin((-90 + 60 * i) * Math.PI / 180)]);
  const tw = (a, b, t) => { const d = Math.hypot(b[0] - a[0], b[1] - a[1]); return [a[0] + (b[0] - a[0]) * t / d, a[1] + (b[1] - a[1]) * t / d]; };
  let d = '';
  for (let i = 0; i < 6; i++) {
    const p0 = P[(i + 5) % 6], p1 = P[i], p2 = P[(i + 1) % 6], a = tw(p1, p0, rc), b = tw(p1, p2, rc);
    d += (i ? 'L' : 'M') + f2(a[0]) + ' ' + f2(a[1]) + 'Q' + f2(p1[0]) + ' ' + f2(p1[1]) + ' ' + f2(b[0]) + ' ' + f2(b[1]);
  }
  return d + 'Z';
}
function scallopPath(n = 16, r = 36, bulge = 4.5, cx = 48, cy = 48) {
  let d = '';
  for (let i = 0; i < n; i++) {
    const a0 = (-90 + 360 * i / n) * Math.PI / 180, a1 = (-90 + 360 * (i + 1) / n) * Math.PI / 180, am = (a0 + a1) / 2;
    if (!i) d += 'M' + f2(cx + r * Math.cos(a0)) + ' ' + f2(cy + r * Math.sin(a0));
    d += 'Q' + f2(cx + (r + 2 * bulge) * Math.cos(am)) + ' ' + f2(cy + (r + 2 * bulge) * Math.sin(am)) + ' ' + f2(cx + r * Math.cos(a1)) + ' ' + f2(cy + r * Math.sin(a1));
  }
  return d + 'Z';
}
const CIRCLE40 = 'M8 48A40 40 0 1 0 88 48A40 40 0 1 0 8 48Z';
const SHAPE = {silver: CIRCLE40, gold: hexPath(43, 7), prism: scallopPath(16), prism8: scallopPath(8, 35, 5)};
const CHALK_SHAPE = {silver: CIRCLE40, gold: hexPath(42, 7), prism: scallopPath(16, 35, 4.5)};
// 斜面：左上一道亮弧、右下一道暗弧（C.1 第 3 层），只在 ≥ 40px
const BEVEL = {silver: [37.5, 37.5], gold: [39, 39], prism: [34, 34]};
const arc = (r, a0, a1) => { const p = a => [48 + r * Math.cos(a * Math.PI / 180), 48 + r * Math.sin(a * Math.PI / 180)];
  const [x0, y0] = p(a0), [x1, y1] = p(a1); return `M${f2(x0)} ${f2(y0)}A${r} ${r} 0 0 1 ${f2(x1)} ${f2(y1)}`; };
// 隐藏 = 蕾丝沿布芯下弧（Improver §4）：≥ 41px 扇贝蕾丝（上缘 7 个扇贝，≥ 128px 才打孔）；≤ 40px 一条实心弧带（40px ≈ 3px）
const LACE_A = [28, 152];
function laceArc(lod, size, px) {
  if (lod === 's' || lod === 'm') {
    // r2：小尺寸没有布芯，蕾丝改沿外缘下弧（压在金属边上，不挡放大后的纹章），--bg-deep 衬底和金属面分开
    const w = lod === 's' ? 11 : 7.2, r = 40, a = [36, 144];
    return `<path d="${arc(r, ...a)}" fill="none" stroke="var(--bg-deep)" stroke-width="${f2(w + 2 * Math.max(.8, .6 * px))}" stroke-linecap="round"/>`
      + `<path d="${arc(r, ...a)}" fill="none" stroke="var(--lace)" stroke-width="${w}" stroke-linecap="round"/>`;
  }
  const n = 7, [a0, a1] = LACE_A, P = (r, a) => [f2(48 + r * Math.cos(a * Math.PI / 180)), f2(48 + r * Math.sin(a * Math.PI / 180))];
  let sc = '', ho = '';
  for (let i = 0; i < n; i++) {
    const a = a0 + 9 + (a1 - a0 - 18) * i / (n - 1), [x, y] = P(25.4, a);
    sc += `<circle cx="${x}" cy="${y}" r="2.7"/>`;
    if (size >= 128) ho += `<circle cx="${x}" cy="${y}" r=".8"/>`;
  }
  return `<g fill="var(--lace)">${sc}</g><path d="${arc(28.8, a0, a1)}" fill="none" stroke="var(--lace)" stroke-width="3.8" stroke-linecap="round"/>`
    + `<path d="${arc(28.8, a0 + 3, a1 - 3)}" fill="none" stroke="var(--bg-deep)" stroke-opacity=".45" stroke-width=".6" stroke-dasharray="1.6 1.2"/>`
    + (ho ? `<g fill="var(--bg-deep)" opacity=".55">${ho}</g>` : '');
}
// 新 / 未读 = 法式线结（Improver §4）：--stitch-pink 小圆 + 两根交叉的短线尾（像打完结剪下的线头，长 ≤ 1.2 × 结直径）
// fine（≥ 96px，gate U1 遗留 4）：结更小、线尾更细更短，向真正的法式线结靠（160px 下 r1 读成带两根尾巴的粉色小纽扣）
function pinkKnot(x, y, r, fine = false) {
  const L = r * 2 * (fine ? .7 : 1.1), w = f2(Math.max(fine ? .7 : 1, r * (fine ? .22 : .34)));
  const tail = (dx, dy) => `<path d="M${f2(x)} ${f2(y + r * .4)}l${f2(dx * L)} ${f2(dy * L)}" fill="none" stroke="var(--stitch-pink)" stroke-width="${w}" stroke-linecap="round"/>`;
  return `<g class="bdg-new">${tail(.42, .9)}${tail(-.12, .99)}`
    + `<circle cx="${x}" cy="${y}" r="${r}" fill="var(--stitch-pink)" stroke="var(--bg-deep)" stroke-width="${f2(r * .22)}"/>`
    + [[-.38, -.2], [.32, -.28], [0, .34]].map(([dx, dy]) => `<circle cx="${f2(x + dx * r)}" cy="${f2(y + dy * r)}" r="${f2(r * .17)}" fill="var(--bg-deep)" opacity=".35"/>`).join('')   // 绕线留下的小窝（不用弧线：r1 读成 Wi-Fi 符号）
    + '</g>';
}
// 隐藏角标 = 缝在外形左上边缘的燕尾布标（和币胶囊的剪口同一种语言），只在 ≥ 96px；CJK 写线迹字，拉丁语种只缝一段小蕾丝（en / es 的词 Hidden / Oculto 不上图，只用来判断语种）
function hiddenTag(px) {
  const tag = typeof t === 'function' ? t('chalk_hidden_tag') : '隐';
  const cjk = /[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/.test(tag);
  const w = cjk ? 10 + 9 * [...tag].length : 24, x0 = 6, y0 = 13, h = 13;
  const body = cjk ? `<text x="${f2(x0 + 5 + (w - 6) / 2)}" y="${f2(y0 + 9.6)}" font-size="9" text-anchor="middle" fill="var(--lace)" style="font-family:var(--chalk-font)">${tag}</text>`
    : `<path d="M${x0 + 7} ${y0 + 5}h${w - 11}" stroke="var(--lace)" stroke-width="1.6"/><path d="M${x0 + 7} ${y0 + 6}${'a1.6 1.6 0 0 0 3.2 0'.repeat(Math.floor((w - 11) / 3.2))}" fill="none" stroke="var(--lace)" stroke-width="1"/>`;
  return `<g class="bdg-tag" transform="rotate(-32 ${x0 + w / 2} ${y0 + h / 2})"><path d="M${x0} ${y0}H${x0 + w}V${y0 + h}H${x0}L${x0 + 4} ${y0 + h / 2}Z" fill="var(--surface-3)" stroke="var(--lace)" stroke-width="${f2(Math.max(.8, .6 * px))}" stroke-linejoin="round"/>`
    + `<path d="M${x0 + 5} ${y0 + 2}H${x0 + w - 2}M${x0 + 5} ${y0 + h - 2}H${x0 + w - 2}" stroke="var(--lace)" stroke-opacity=".55" stroke-width=".5" stroke-dasharray="1.4 1"/>${body}</g>`;
}

// ---------- 共享 defs（只放一次：渐变、纹理、图案、裁剪；字形 symbol 第一次用到才生成） ----------
let defs = null;
const madeGlyph = new Set();
function ensureDefs() {
  if (defs && defs.isConnected) return defs;
  defs = document.getElementById('badge-defs');
  if (defs) return defs;
  defs = document.createElementNS(NS, 'svg');
  defs.id = 'badge-defs'; defs.setAttribute('aria-hidden', 'true');
  defs.setAttribute('style', 'position:absolute;width:0;height:0;overflow:hidden');
  const st = (o, v) => `<stop offset="${o}" style="stop-color:var(${v})"/>`;
  let pats = '';
  for (const [c, body] of Object.entries(PAT)) pats += `<pattern id="bdg-p-${c}" width="6" height="6" patternUnits="userSpaceOnUse" style="fill:var(--lace);stroke:var(--lace)">${body}</pattern>`;
  defs.innerHTML = `<defs>
<radialGradient id="bdg-m-silver" cx=".35" cy=".3" r=".85">${st(0, '--metal-silver-hi')}${st(.55, '--metal-silver')}${st(1, '--metal-silver-lo')}</radialGradient>
<radialGradient id="bdg-m-gold" cx=".35" cy=".3" r=".85"><stop offset="0" class="bm-hi"/><stop offset=".55" class="bm-mid"/><stop offset="1" class="bm-lo"/></radialGradient>
<radialGradient id="bdg-m-prism" cx=".35" cy=".3" r=".85">${st(0, '--metal-prism-hi')}${st(.55, '--metal-prism')}${st(1, '--metal-prism-lo')}</radialGradient>
<linearGradient id="bdg-film" x1="0" y1="0" x2="96" y2="96" gradientUnits="userSpaceOnUse" spreadMethod="reflect">${st(0, '--prism-1')}${st(.3, '--prism-2')}${st(.55, '--prism-3')}${st(.78, '--prism-4')}${st(1, '--prism-5')}</linearGradient>
<linearGradient id="bdg-film-s" x1="16" y1="16" x2="80" y2="80" gradientUnits="userSpaceOnUse">${st(0, '--prism-1')}${st(.36, '--prism-2')}${st(.66, '--prism-4')}${st(1, '--prism-5')}</linearGradient>
<pattern id="bdg-grid" width="12" height="12" patternUnits="userSpaceOnUse"><path d="M12 0H0V12" fill="none" style="stroke:var(--gwen)" stroke-opacity=".12" stroke-width=".8"/></pattern>
<pattern id="bdg-t-weave" width="40" height="40" patternUnits="userSpaceOnUse"><image href="assets/tex/weave.png" width="40" height="40"/></pattern>
<pattern id="bdg-t-weave90" width="40" height="40" patternUnits="userSpaceOnUse" patternTransform="rotate(90 48 48)"><image href="assets/tex/weave.png" width="40" height="40"/></pattern>
<pattern id="bdg-t-nap" width="48" height="48" patternUnits="userSpaceOnUse"><image href="assets/tex/nap.png" width="48" height="48"/></pattern>
<mask id="bdg-k-weave" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96"><rect width="96" height="96" fill="url(#bdg-t-weave)"/></mask>
<mask id="bdg-k-weave90" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96"><rect width="96" height="96" fill="url(#bdg-t-weave90)"/></mask>
<mask id="bdg-k-nap" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96"><rect width="96" height="96" fill="url(#bdg-t-nap)"/></mask>
<clipPath id="bdg-c-core"><circle cx="48" cy="48" r="27"/></clipPath>
<clipPath id="bdg-c-silver"><path d="${SHAPE.silver}"/></clipPath>
<clipPath id="bdg-c-gold"><path d="${SHAPE.gold}"/></clipPath>
<clipPath id="bdg-c-prism"><path d="${SHAPE.prism}"/></clipPath>
<clipPath id="bdg-c-prism8"><path d="${SHAPE.prism8}"/></clipPath>
${pats}</defs>`;
  document.body.append(defs);
  return defs;
}
// 字形：HOF_GLYPHS[name] = [完整 d, 简化 s（≤ 40px）, 缝线描边 o（≥ 64px）]，512 网格（tools/gen_hof_icons.py 刺绣化管线；
// 保留的 game-icons 派生字形 CC-BY-3.0 在 hof_icons.js，自绘替换字形在 hof_icons_seam.js）。键 → 名字：HOF_ICON_NAMES。
// 每个字形第一次用到时生成三个 <symbol> + 一个同形 mask（织纹只铺在字形里）；同名字形全应用共用一份。
function glyphName(family) {
  const N = typeof HOF_ICON_NAMES !== 'undefined' ? HOF_ICON_NAMES : {};
  const k = String(family || '').split('@')[0];
  return N[k] || N[k.replace(/_[0-9]+[mk]?$/, '')] || (/^kiwi_aug_.+_[123]$/.test(k) ? N.kiwi_aug : null) || null;   // 图鉴 id 没有专属字形时用族 kiwi_aug 的通用字形
}
function glyphId(family) {
  const G = typeof HOF_GLYPHS !== 'undefined' ? HOF_GLYPHS : {};
  const name = glyphName(family), g = name && G[name];
  if (!g) return null;
  const id = 'bdg-g-' + name.replace(/[^a-z0-9_-]/gi, '_');
  if (!madeGlyph.has(id)) {
    const d = ensureDefs().querySelector('defs');
    const sym = (suf, body) => `<symbol id="${id}${suf}" viewBox="0 0 512 512" overflow="visible">${body}</symbol>`;
    d.insertAdjacentHTML('beforeend', sym('', `<path d="${g[0]}" fill="currentColor" fill-rule="evenodd"/>`)
      + sym('-s', `<path d="${g[1]}" fill="currentColor" fill-rule="evenodd"/>`)
      // 缝线描边：外偏 1.6、线宽 0.9、dasharray 2.4 1.8（徽章单位；× 512/30 换成字形网格）
      + sym('-o', `<path d="${g[2]}" fill="none" stroke="currentColor" stroke-width="15.4" stroke-dasharray="41 30.7" stroke-linecap="round" stroke-linejoin="round"/>`)
      + `<mask id="${id}-m" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96"><use href="#${id}" x="33" y="33" width="30" height="30" style="color:#fff"/></mask>`);
    madeGlyph.add(id);
  }
  return id;
}
const GLYPH_TONE = {silver: ['--metal-silver-hi', '--metal-silver-lo'], gold: ['--metal-gold-hi', '--metal-gold-lo'], prism: ['--metal-prism-hi', '--metal-prism-lo']};

// ---------- 等级小牌（海克斯图鉴 I / II / III；o.level ∈ {1, 2, 3}，没有 = 不画，输出和以前逐字相同） ----------
// 一块缝在外形右下角的尺码布标（和衣服上的尺码标同一种东西）：--bg-deep 包边 + --lace 布面 + --bg-deep 罗马数字。
// 数字不用字体：竖笔 + 上下衬线横笔都是整屏幕像素的矩形（几何按屏幕像素算再 × px 换回 viewBox），40px DPR1 下 1px 笔画、2px 间隔，
// I / II / III 靠竖笔数和布标宽度（7 / 10 / 13px）两条线索分开。右下角：避开左上的隐藏燕尾布标和右上的新线结；
// ≤ 24px 不画；未解锁 = 粉笔版（--surface-3 布面、--chalk 包边和数字）；封口不画（封口不透露内容）。
const LEVELS = [1, 2, 3], ROMAN = ['', 'I', 'II', 'III'];
function levelOf(o) { const n = +o.level; return LEVELS.includes(n) ? n : 0; }
function levelTab(n, size, chalk) {
  const k = 96 / size, u = size < 72 ? 1 : Math.round(size / 48), ow = Math.max(1, Math.round(size / 80));
  const g = 2 * u, numW = n * u + (n - 1) * g + 2 * u, numH = 6 * u, inset = ow + u, sew = u >= 2 ? 2 * u : 0;   // ≥ 72px：左边多留一道缝线的位置
  const W = numW + 2 * inset + sew, H = numH + 2 * inset;
  // 布标中心压在外形右下 45° 的外缘上（半在面上、半在外面 = 缝上去的），整屏幕像素对齐，不出 size 方框
  const x0 = Math.min(size - W, Math.round(size * .8 - W / 2)), y0 = Math.min(size - H, Math.round(size * .83 - H / 2));
  const R = (x, y, w, h, c) => `<rect x="${f2(x * k)}" y="${f2(y * k)}" width="${f2(w * k)}" height="${f2(h * k)}" fill="var(${c})"/>`;
  const [edge, cloth, ink] = chalk ? ['--chalk', '--surface-3', '--chalk'] : ['--bg-deep', '--lace', '--bg-deep'];
  const nx = x0 + inset + sew, ny = y0 + inset;
  let s = `<rect x="${f2(x0 * k)}" y="${f2(y0 * k)}" width="${f2(W * k)}" height="${f2(H * k)}" rx="${f2(Math.min(u, ow + .5) * k)}" fill="var(${edge})"/>`
    + R(x0 + ow, y0 + ow, W - 2 * ow, H - 2 * ow, cloth)
    + R(nx, ny, numW, u, ink) + R(nx, ny + numH - u, numW, u, ink);
  for (let i = 0; i < n; i++) s += R(nx + u + i * (u + g), ny + u, u, numH - 2 * u, ink);
  // 缝上去的那一边（左）：一道 1px 平针（和隐藏燕尾布标的缝线同一种画法）
  if (sew) s += `<path d="M${f2((x0 + ow + u + .5) * k)} ${f2((y0 + ow + u / 2) * k)}V${f2((y0 + H - ow - u / 2) * k)}" stroke="var(${ink})" stroke-opacity=".55" stroke-width="${f2(k)}" stroke-dasharray="${f2(1.5 * u * k)} ${f2(u * k)}"/>`;
  return `<g class="bdg-lv">${s}</g>`;
}

// ---------- 官方图标（o.img：海克斯图鉴；本机 /aug/{id}.png 的地址，可选；没有 = 输出和以前逐字相同） ----------
// 纹章画在哪，图标就画在哪：替代纹章，放进中心圆（布芯 r27，直径 54），裁成圆形，按中心圆直径的 1.35 倍（72.9）绘制——
// 官方图标四周留白多，放大后主体正好铺满圆。≤ 24px 本来就没有纹章（一点）= 不画；封口不画（不透露内容）。
// 未解锁：去饱和 + 粉笔色调 + opacity .45。PR B2（Mac WKWebView 兜底）：不再用 SVG 滤镜（bdg-f-chalk）——滤镜在 WKWebView 上
// 不生效时图标会原色显示，看起来像已解锁。现在未解锁的图标根本不画原图，只画两块纯色、用图标本身当遮罩：
//   ① --bg-deep 一块，遮罩 = 图标的 alpha（mask-type:alpha）；② --chalk 一块（蓝白下改 --bg，见文件末 CSS），遮罩 = 图标的亮度 × alpha（亮度遮罩）。
// 叠起来 = 亮度 × 粉笔色、alpha 不变，和原滤镜（saturate 0 → × --chalk → 按原 alpha 裁）同一个结果；画面上只有两种 token 色，
// 任何引擎、任何滤镜设置下都不可能出现原色。遮罩只是 <mask>（SVG 1.1，Safari / Chromium 都早已支持），与滤镜无关。
// 图标 404 时由调用方不传 img（族字形占位）。
const IMG_D = 54 * 1.35, IMG_XY = f2(48 - IMG_D / 2), IMG_WH = f2(IMG_D);
const esc = v => String(v).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
function imgOf(o) { return typeof o.img === 'string' && o.img ? o.img : ''; }
const IMG_BOX = `x="${IMG_XY}" y="${IMG_XY}" width="${IMG_WH}" height="${IMG_WH}"`;
function imgTag(src) {
  return `<image href="${esc(src)}" ${IMG_BOX} preserveAspectRatio="xMidYMid slice" clip-path="url(#bdg-c-core)"/>`;
}
// 每个图标地址一对遮罩（放在共享 defs 里，按地址复用；id 按出现顺序编号，不用哈希 → 不会撞号）
const MASKS = new Map();
function imgMask(src) {
  let id = MASKS.get(src);
  if (id && document.getElementById(id + 'a')) return id;
  id = id || 'bdg-mk-' + (MASKS.size + 1);
  MASKS.set(src, id);
  const im = `<image href="${esc(src)}" ${IMG_BOX} preserveAspectRatio="xMidYMid slice"/>`, box = 'maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96"';
  ensureDefs().querySelector('defs').insertAdjacentHTML('beforeend', `<mask id="${id}a" ${box} style="mask-type:alpha">${im}</mask><mask id="${id}l" ${box} style="mask-type:luminance">${im}</mask>`);
  return id;
}
function imgChalk(src) {
  const id = imgMask(src);
  return `<g clip-path="url(#bdg-c-core)"><rect class="bdg-ink" ${IMG_BOX} fill="var(--bg-deep)" mask="url(#${id}a)"/>`
    + `<rect class="bdg-tint" ${IMG_BOX} fill="var(--chalk)" mask="url(#${id}l)"/></g>`;
}

// ---------- 小尺寸（≤ 40px）徽章：PM 终审 U4 r1 §1 ----------
// 去掉布芯、内圈虚线和金属环：整枚外形 = 本档金属面（档位色），只留一道沿外缘的缝线；纹章框放大到 54 / 96（40px 下 22.5px，≥ 55%），
// 字形用 --bg-deep 剪影压在金属面上（金属上的深色剪影比深布芯上的浅字形多一倍可读面积）。档位在小尺寸下靠外形 + 金属色一眼分开：
// 白银 = 浅灰圆、黄金 = 金色六边形、棱彩 = 扇贝 + 燕尾 + 彩膜。≤ 24px 仍是一点（SKILL §5.12）。≥ 41px 不变（U1 完整款）。
const SM_G = [21, 54];                                   // 小尺寸纹章框：x = y = 21，边长 54（viewBox 96）
const SM_STITCH = {silver: 'M13 48A35 35 0 1 0 83 48A35 35 0 1 0 13 48Z', gold: hexPath(37, 6), prism: 'M15 48A33 33 0 1 0 81 48A33 33 0 1 0 15 48Z'};
function flatFace(o, tier, size, px) {
  const small = size <= 24, other = o.owner === 'other';
  const shape = tier === 'prism' && small ? SHAPE.prism8 : SHAPE[tier];
  // PR B2（盲测里 40px 棱彩被认成第二枚银）：25–40px 的棱彩彩膜换成紧凑色带 #bdg-film-s（--prism-1 → 2 → 4 → 5，去掉中间那条 --mist 白带，
  // 只铺满徽章 16–80 这一段）、不透明度 .38 → .9，外缘描边用 --metal-prism-lo（紫）而不是和银同一个 --silver-lo。只改用法，不加 token；≤ 24px 不变。
  const outline = tier === 'gold' ? 'var(--metal-gold-lo)' : tier === 'prism' && !small ? 'var(--metal-prism-lo)' : 'var(--silver-lo)';
  let s = `<g class="bdg-metal"><path d="${shape}" fill="url(#bdg-m-${tier})" stroke="${outline}" stroke-width="${f2(Math.max(1.3, .9 * px))}"/>`;
  if (tier === 'prism') s += `<g clip-path="url(#bdg-c-prism${small ? '8' : ''})"><rect class="bdg-film" x="-96" y="-96" width="288" height="288" fill="url(#bdg-film${small ? '' : '-s'})" opacity="${small ? '.38' : '.9'}"/></g>`;
  s += '</g>';
  // 唯一一道缝线：我的 = --gwen 平针（下垫 --bg-deep 阴影针），队友 = --silver 实线；≤ 24px 实线
  const rw = small ? 2.4 : Math.max(1.6, .9 * px), st = SM_STITCH[tier];
  s += `<path class="bdg-ring-bed" d="${st}" fill="none" stroke="var(--bg-deep)" stroke-opacity=".9" stroke-width="${f2(rw + Math.max(1.4, 1.2 * px))}"/>`
    + `<path class="bdg-ring${other ? ' other' : ''}" d="${st}" fill="none" stroke="var(${other ? '--silver' : '--gwen'})" stroke-width="${f2(rw)}"${small || other ? '' : ' stroke-dasharray="3 2.4"'}/>`;
  const img = small ? '' : imgOf(o);
  if (img) return s + `<circle class="bdg-core" cx="48" cy="48" r="27" fill="var(--surface-3)"/><g class="bdg-glyph bdg-img">${imgTag(img)}</g>`;
  const g = small ? null : glyphId(o.family);
  s += g ? `<g class="bdg-glyph"><use href="#${g}-s" x="${SM_G[0]}" y="${SM_G[0]}" width="${SM_G[1]}" height="${SM_G[1]}" style="color:var(--bg-deep)"/></g>`
    : `<circle class="bdg-glyph" cx="48" cy="48" r="${small ? 11 : 9}" fill="var(--bg-deep)"/>`;
  return s;
}

// ---------- 一枚徽章 ----------
// o = {rarity, state, hidden, isNew, family, cat, cid, size, lang, owner: 'me' | 'other'（默认 'me'）, level: 1 | 2 | 3（图鉴等级小牌，可选）,
//      img: 官方图标地址（图鉴，可选；替代纹章放进中心圆）}
function lodOf(size) { return size <= 24 ? 's' : size <= 40 ? 'm' : size < 96 ? 'l' : 'xl'; }
function svg(o) {
  ensureDefs();
  const tier = TIERS.includes(o.rarity) ? o.rarity : 'silver';
  const state = STATES.includes(o.state) ? o.state : 'unlocked';
  const size = o.size || 64, lod = lodOf(size), small = lod === 's', mid = lod === 'm';
  const px = 96 / size;                                 // 1 个屏幕像素 = px 个 viewBox 单位（线宽按屏幕像素定）
  let s = '';
  if (state === 'locked' || state === 'sealed') {
    // 粉笔裁片：样板纸网格 + 粉笔虚线外形（没有金属）
    const shape = state === 'sealed' ? CHALK_SHAPE.gold : CHALK_SHAPE[tier];
    s += `<g class="bdg-chalk"><path d="${shape}" fill="url(#bdg-grid)"/>`
      + `<path d="${shape}" fill="none" stroke="var(--chalk)" stroke-width="${f2(Math.max(1.6, 1.25 * px))}" stroke-dasharray="${small ? `${f2(2 * px)} ${f2(1.5 * px)}` : '6 4'}" stroke-linecap="${small ? 'butt' : 'round'}"/></g>`;   // ≤ 24px：2 / 1.5 屏幕像素的虚线（gate U1 遗留 4：7 5 在 20px 下读成实线）
    if (state === 'locked' && !small && imgOf(o)) s += `<g class="bdg-img lock" opacity=".45">${imgChalk(imgOf(o))}</g>`;
    else if (state === 'locked' && !small) {
      const g = glyphId(o.family);
      const [gx, gw] = mid ? SM_G : [33, 30];
      s += g ? `<use href="#${g}${mid ? '-s' : ''}" x="${gx}" y="${gx}" width="${gw}" height="${gw}" style="color:var(--chalk)" opacity=".75"/>` : '';
    }
    if (state === 'sealed') {
      // 横向缝死线：--silver 100%（对 --bg 11.57:1），两端线结；没有挂锁（I23 / T14）
      const w = small ? 4 : Math.max(2.4, 1.6 * px);
      s += `<g class="bdg-seal"><line x1="14" y1="48" x2="82" y2="48" stroke="var(--silver)" stroke-width="${f2(w)}" stroke-linecap="round"/>`
        + (small ? '' : `<line x1="19" y1="48" x2="77" y2="48" stroke="var(--bg-deep)" stroke-width="${f2(Math.max(.8, .6 * px))}" stroke-dasharray="4 3"/>`
          + `<circle cx="13" cy="48" r="${f2(Math.max(3.4, 2 * px))}" fill="var(--silver)"/><circle cx="83" cy="48" r="${f2(Math.max(3.4, 2 * px))}" fill="var(--silver)"/>`) + '</g>';
    }
  } else {
    // 1 缎带尾（棱彩）：同一条缎带折出来，阳面 --gwen-lo / 阴面 --bow，燕尾剪口，连接处一道横缝线（I24）
    if (tier === 'prism') {
      s += `<g class="bdg-tails"><path d="M36 74L28 95L33 91L36 96L44 78Z" fill="var(--gwen-lo)" stroke="var(--silver-lo)" stroke-width="${f2(Math.max(.8, .6 * px))}"/>`
        + `<path d="M60 74L68 95L63 91L60 96L52 78Z" fill="var(--bow)" stroke="var(--silver-lo)" stroke-width="${f2(Math.max(.8, .6 * px))}"/>`
        + (small ? '' : `<line x1="38" y1="78" x2="58" y2="78" stroke="var(--mist)" stroke-opacity=".6" stroke-dasharray="2 1.6"/>`) + '</g>';
    }
    if (small || mid) s += flatFace(o, tier, size, px);
    else {
      const shape = tier === 'prism' && small ? SHAPE.prism8 : SHAPE[tier];
      const outline = tier === 'gold' ? 'var(--metal-gold-lo)' : 'var(--silver-lo)';
      // 2 + 3 外形 + 金属底（+ 棱彩薄膜：静止；hover 时随指针偏移，见 bindFilm）
      s += `<g class="bdg-metal"><path d="${shape}" fill="url(#bdg-m-${tier})" stroke="${outline}" stroke-width="${f2(Math.max(1.3, .9 * px))}"/>`;
      if (tier === 'prism') s += `<g clip-path="url(#bdg-c-prism)"><rect class="bdg-film" x="-96" y="-96" width="288" height="288" fill="url(#bdg-film)" opacity=".38"/></g>`;
      if (!small) {
        const [rh, rd] = BEVEL[tier];
        s += `<g clip-path="url(#bdg-c-${tier})"><path d="${arc(rh, 190, 260)}" fill="none" stroke="var(--mist)" stroke-opacity=".6" stroke-width="1.5" stroke-linecap="round"/>`
          + `<path d="${arc(rd, 10, 80)}" fill="none" stroke="var(--bg-deep)" stroke-opacity=".35" stroke-width="1.5" stroke-linecap="round"/></g>`;
      }
      s += '</g>';
      // 4 布芯：分类色 22% + CC0 织物纹理（灰度 mask，只用 token 上色）+ 分类图案
      const cv = CAT_VAR(o.cat);
      // 黄金档布芯 = --surface-3 + --gwen-lo 12%（Improver §5-1：分类色 22% 混金边读成"巧克力"；格温蓝三档都在场，金只留在边上）
      const coreFill = tier === 'gold' ? 'color-mix(in srgb,var(--gwen-lo) 12%,var(--surface-3))' : `color-mix(in srgb,var(${cv},var(--cat-games)) 22%,var(--surface-3))`;
      s += `<g class="bdg-core"><circle cx="48" cy="48" r="27" style="fill:${coreFill}"/>`;
      if (lod === 'l' || lod === 'xl') {
        const tex = TEX[o.cat] || 'weave';
        s += `<g clip-path="url(#bdg-c-core)"><rect width="96" height="96" fill="var(--lace)" mask="url(#bdg-k-${tex})" opacity=".10"/>`
          + (PAT[o.cat] ? `<rect width="96" height="96" fill="url(#bdg-p-${o.cat})" opacity=".14"/>` : '') + '</g>';
      }
      // 白银 = 两孔纽扣：孔在布面上（Improver r3.1 §4-4），和币的四孔同一种画法
      if (tier === 'silver' && !small) s += `<circle cx="27" cy="48" r="2.6" fill="var(--bg-deep)"/><circle cx="69" cy="48" r="2.6" fill="var(--bg-deep)"/>`;
      s += '</g>';
      // 5 缝线圈：我的 → --gwen 平针；队友（owner:'other'）→ --silver 实线（G.1 白名单）；≤ 24px 改实线。
      //   线下垫一道 --bg-deep 阴影针（Tester 重要 3）：圈落在金属环带上，--gwen 对银 / 金 / 棱彩只有 1.5–2.1 : 1，垫底后 ≥ 7 : 1。
      const rw = small ? 2.4 : Math.max(1.6, .9 * px), other = o.owner === 'other';
      s += `<circle class="bdg-ring-bed" cx="48" cy="48" r="30" fill="none" stroke="var(--bg-deep)" stroke-opacity=".9" stroke-width="${f2(rw + Math.max(1.4, 1.2 * px))}"/>`
        + `<circle class="bdg-ring${other ? ' other' : ''}" cx="48" cy="48" r="30" fill="none" stroke="var(${other ? '--silver' : '--gwen'})" stroke-width="${f2(rw)}"${small || other ? '' : ' stroke-dasharray="3 2.4"'}/>`;
      // 6 纹章（gate U1 Improver §1 处理规则）：字形缩进内切圆（30 × 30）。两种色调：面 = 本档 metal-hi，织纹 = 本档 metal-lo；
      //   ≥ 41px：1px --bg-deep 压印 + 外偏 1.6 的平针描边（银 / 棱彩 --mist .70，金 --gold-hi .80）+ 与布芯垂直的织纹（weave 转 90°）
      //            + 棱彩薄膜 .25（静止）；≤ 40px：简化字形 + 0.8 的 --bg-deep .5 实线晕边；≤ 24px 换成一点。
      const g = small ? null : glyphId(o.family);
      const [hi, lo] = GLYPH_TONE[tier];
      if (imgOf(o)) s += `<g class="bdg-glyph bdg-img">${imgTag(imgOf(o))}</g>`;
      else if (g && mid) {
        s += `<g class="bdg-glyph"><use href="#${g}-s" x="33" y="33" width="30" height="30" style="color:var(--bg-deep);stroke:var(--bg-deep);stroke-width:27px;stroke-linejoin:round" opacity=".5"/>`
          + `<use href="#${g}-s" x="33" y="33" width="30" height="30" style="color:var(${hi})"/></g>`;
      } else if (g) {
        const st = tier === 'gold' ? ['--gold-hi', .8] : ['--mist', .7];
        s += `<g class="bdg-glyph"><use href="#${g}-o" x="33" y="33" width="30" height="30" style="color:var(${st[0]})" opacity="${st[1]}"/>`
          + `<use href="#${g}" x="${f2(33 + px)}" y="${f2(33 + px)}" width="30" height="30" style="color:var(--bg-deep)" opacity=".5"/>`
          + `<use href="#${g}" x="33" y="33" width="30" height="30" style="color:var(${hi})"/>`
          + `<g mask="url(#${g}-m)"><rect x="30" y="30" width="36" height="36" fill="var(${lo})" mask="url(#bdg-k-weave90)" opacity=".55"/>`
          + (tier === 'prism' ? `<rect x="30" y="30" width="36" height="36" fill="url(#bdg-film)" opacity=".25"/>` : '') + '</g></g>';
      } else s += `<circle class="bdg-glyph" cx="48" cy="48" r="5" fill="var(${hi})"/>`;
    }
    // 附件：按英雄成就右下的英雄补丁（本机 /champ/<id>.png，只作数据标识；≥ 64px）
    if (o.cid > 0 && !levelOf(o) && (lod === 'l' || lod === 'xl'))   // 图鉴（有等级小牌）不挂英雄补丁：两者都在右下
      s += `<g class="bdg-champ"><circle cx="76" cy="76" r="13" fill="var(--surface-3)" stroke="var(--silver-lo)" stroke-width="1.2"/>`
        + `<clipPath id="bdg-cid-${o.cid}"><circle cx="76" cy="76" r="11.5"/></clipPath><image href="/champ/${o.cid}.png" x="64.5" y="64.5" width="23" height="23" clip-path="url(#bdg-cid-${o.cid})"/></g>`;
  }
  // 叠加：已发现隐藏 = 沿布芯下弧的扇贝蕾丝（Improver §4；灰度靠弧形和白色区分）；≥ 96px 左上加燕尾布标
  if (o.hidden && state === 'unlocked') {
    s += `<g class="bdg-lace">${laceArc(lod, size, px)}</g>`;
    if (lod === 'xl') s += hiddenTag(px);
  }
  const lv = levelOf(o);
  if (lv && !small && state !== 'sealed') s += levelTab(lv, size, state !== 'unlocked');
  if (o.isNew && state === 'unlocked') s += lod === 'xl' ? pinkKnot(80, 13, 4.6, true) : pinkKnot(80, 13, small ? 11 : mid ? 9 : 6);   // ≤ 24px 结直径 ≥ 4px（Tester 一般 9）
  return `<svg class="bdg-svg" viewBox="0 0 96 96" width="${size}" height="${size}" aria-hidden="true" focusable="false">${s}</svg>`;
}
function label(o) {
  const tr = typeof t === 'function' ? t : k => k;
  const parts = [o.name || '', tr('rar_' + (TIERS.includes(o.rarity) ? o.rarity : 'silver'))];
  if (levelOf(o)) parts.push(typeof t === 'function' ? t('badge_level', {n: ROMAN[levelOf(o)]}) : ROMAN[levelOf(o)]);
  parts.push(tr(o.state === 'locked' ? 'badge_st_locked' : o.state === 'sealed' ? 'badge_st_sealed' : 'badge_st_unlocked'));
  if (o.hidden) parts.push(tr('badge_st_hidden'));
  if (o.isNew) parts.push(tr('badge_st_new'));
  return parts.filter(Boolean).join(' · ');
}
// 元素：<span class="bdg"> 包一枚 SVG；interactive = 可聚焦可按（卡片里由卡片负责焦点时传 false）
function el(o) {
  const e = document.createElement('span');
  e.className = `bdg t-${TIERS.includes(o.rarity) ? o.rarity : 'silver'} st-${o.state || 'unlocked'}` + (o.hidden ? ' hid' : '') + (o.isNew ? ' new' : '')
    + (o.owner === 'other' ? ' other' : '');
  e.style.setProperty('--bdg', (o.size || 64) + 'px');
  e.innerHTML = svg(o);
  e.setAttribute('role', 'img'); e.setAttribute('aria-label', label(o));
  if (o.interactive) { e.tabIndex = 0; e.setAttribute('role', 'button'); }
  if (o.rarity === 'prism' && (o.state || 'unlocked') === 'unlocked') bindFilm(e);
  return e;
}
// 棱彩：hover 时薄膜色带的位置跟着指针 x（≤ 1 个色带宽，--d-fast 跟随），离开后停在原处；lite / off 静止（I§4-2）
function bindFilm(e) {
  e.addEventListener('pointermove', ev => {
    if (!(window.MO && MO.level && MO.level() === 'full') || ev.pointerType !== 'mouse') return;
    const r = e.getBoundingClientRect(); const k = (ev.clientX - r.left) / r.width - .5;
    e.style.setProperty('--film-x', (k * 24).toFixed(1) + 'px');
  });
}
const css = document.createElement('style');
css.textContent = `
.bdg{display:inline-grid;place-items:center;width:var(--bdg);height:var(--bdg);flex:none;position:relative;border-radius:50%;
  transition:transform var(--d-fast) var(--ease-out);-webkit-tap-highlight-color:transparent}
.bdg>svg{display:block;width:100%;height:100%;overflow:visible}
.bdg .bdg-ring{transition:stroke-dashoffset var(--d-fast) var(--ease-out)}
.bdg .bdg-film{transform:translateX(var(--film-x,0px));transition:transform var(--d-fast) var(--ease-out)}
.bdg .bdg-chalk path:last-child{transition:stroke var(--d-fast) var(--ease-out)}
/* hover 只给可按的徽章（Tester 一般 12）：上抬 2px + 缝线圈"拉紧一下"（dashoffset 走半格，和赚币"缝紧一针"同一个动作）；未解锁的粉笔描边变亮 */
@media (hover:hover) and (pointer:fine){
  .bdg[role=button].st-unlocked:hover{transform:translateY(-2px)}
  .bdg[role=button].st-unlocked:hover .bdg-ring{stroke-dashoffset:-2.7}
  .bdg[role=button]:not(.st-unlocked):hover .bdg-chalk path:last-child{stroke:var(--text-2)}
}
.bdg[role=button]{cursor:pointer}
.bdg[role=button]:active{transform:scale(.97)}
.bdg:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
html:not([data-motion=full]) .bdg .bdg-film{transform:none}
/* 黄金档金属：停点颜色写在这里（不写行内），主题才能换用法。蓝白（N-3，PR B2）：--metal-gold = --gold #865C12 是浅底上的"深金字色"，
   拿来当金属面读成暗铜 → 面改用 --gold-hi（和蓝白页面上的币面同一个），高光往 --surface-1 提亮、暗部只混一点 --gold；外缘描边仍是 --metal-gold-lo。不新增 token */
#bdg-m-gold .bm-hi{stop-color:var(--metal-gold-hi)}
#bdg-m-gold .bm-mid{stop-color:var(--metal-gold)}
#bdg-m-gold .bm-lo{stop-color:var(--metal-gold-lo)}
:where(html[data-theme="blue-white"]) #bdg-m-gold .bm-hi{stop-color:color-mix(in srgb,var(--gold-hi) 45%,var(--surface-1))}
:where(html[data-theme="blue-white"]) #bdg-m-gold .bm-mid{stop-color:var(--gold-hi)}
:where(html[data-theme="blue-white"]) #bdg-m-gold .bm-lo{stop-color:color-mix(in srgb,var(--gold-hi) 70%,var(--gold))}
/* R-007 PR A：浅色主题（蓝白）下隐藏布标的线迹字 / 蕾丝 / 描边改用 --muted（--lace 在浅底上读不出"隐"）；不新增 token */
html[data-theme="blue-white"] .bdg .bdg-tag text{fill:var(--muted)}
html[data-theme="blue-white"] .bdg .bdg-tag path{stroke:var(--muted)}
html:not([data-motion=full]) .bdg .bdg-ring{transition:none}
/* PR B2（棱彩盲测备注：墨白底 40px 银徽章被说成六边形）：墨白下 --silver-lo = --muted，和银面边缘同一个中灰，圆形外轮廓发虚。
   ≤ 40px（flatFace：金属外形后面紧跟 .bdg-ring-bed）的银外缘描边改用 --metal-silver-hi（亮边），轮廓清楚地读成圆；金六边形仍是深色 --metal-gold-lo 外缘。
   只改墨白、只改用法；格温 / 蓝白、≥ 41px 不变。 */
:where(html[data-theme="ink"]) .bdg-metal:has(+ .bdg-ring-bed) > path[fill="url(#bdg-m-silver)"]{stroke:var(--metal-silver-hi)}
/* R-007 收尾（B2 QA L5：蓝白下未解锁的官方图标像一块灰圆盘）：遮罩画法是「图标暗处 = --bg-deep、亮处 = --chalk」，整组 .45。
   蓝白的 --chalk = --muted 是深灰蓝（浅底上的粉笔字色），和 --bg-deep 同在深的一侧，.45 叠在浅底上两层都成了中灰（图形 / 圆盘约 1.1–1.2 : 1）。
   --bg-deep 已是蓝白里最深的 token，底层没有更深的可换；改为亮处那层用页面底色 --bg（深蓝岛里不重定义，岛内外都是浅色），
   亮处读成浅色粉笔、暗处仍是 --bg-deep，整组透明度不变 → 仍是褪色的未解锁样子。只改蓝白、只改用法；格温 / 墨白逐像素不变。不新增 token */
:where(html[data-theme="blue-white"]) .bdg-img.lock .bdg-tint{fill:var(--bg)}
`;
document.head.append(css);

// ---------- 解锁亮相（分镜 §2.3；稀有；≤ 1100ms；每枚只播一次，调用方记 localStorage） ----------
// 时间点全部由 token 拼出（U1-fix；Tester 重要 2）：
//   T.ring  = --d-instant                         (80)   针领路缝缝线圈（--d-ring --ease-sew）
//   T.metal = T.ring + --d-ring − --stagger       (520)  金属 opacity（--d-base）；纹章同时 scale .94→1（--d-pop --ease-pop）
//                                                        —— r1 纹章在 600 才出，576–608 布芯空白（Tester 一般 5），现与粉笔纹章交叉
//   T.tails = T.metal + --d-base − --stagger      (700)  燕尾 translateY(-6→0)（棱彩）
//   T.mist  = T.metal + --d-base                  (740)  雾环（次要，--d-mist）
//   T.end   = T.mist + --d-mist                   (1100) 清理，最后一帧 = 静止的已解锁徽章
// ringOnly = "一次解锁多枚"里只走缝线圈的那几枚。lite：粉笔 → 已解锁 opacity 交叉 --d-lite，雾只到 .3、没有光点；off：瞬时。
async function reveal(host, o, {ringOnly = false} = {}) {
  const lv = window.MO && MO.level ? MO.level() : 'off';          // 没有 MO 就当 off（Tester 一般 13：三处回退统一）
  const fin = () => { host.innerHTML = svg({...o, state: 'unlocked'}); host.className = host.className.replace(/st-\w+/, 'st-unlocked'); };
  if (host._rv) host._rv();                                      // 打断：旧的先跳到终态
  if (lv === 'off' || !window.MO || !MO.tween) { fin(); return; }
  const D = MO.D, E = MO.E, EC = MO.EC;
  const T = {ring: D.instant}; T.metal = T.ring + D.ring - D.stagger; T.tails = T.metal + D.base - D.stagger; T.mist = T.metal + D.base; T.end = T.mist + D.mist;
  const locked = svg({...o, state: 'locked', hidden: false, isNew: false});
  host.innerHTML = svg({...o, state: 'unlocked'});
  const root = host.querySelector('svg');
  const chalk = new DOMParser().parseFromString(locked.replace('<svg ', `<svg xmlns="${NS}" `), 'image/svg+xml').documentElement;
  const cg = document.createElementNS(NS, 'g'); cg.setAttribute('class', 'bdg-rv-chalk'); cg.append(...chalk.childNodes); root.prepend(cg);
  const parts = ['.bdg-tails', '.bdg-metal', '.bdg-core', '.bdg-glyph', '.bdg-lace', '.bdg-tag', '.bdg-new', '.bdg-champ', '.bdg-lv'].map(q => root.querySelector(q)).filter(Boolean);
  const ring = root.querySelector('.bdg-ring');
  const anims = [];
  let done = false;
  const stop = () => { if (done) return; done = true; anims.forEach(a => a.cancel()); host._rv = null; fin(); };
  host._rv = stop;
  if (lv === 'lite') {
    parts.concat(ring).forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.lite, easing: EC.out, fill: 'backwards'})));
    anims.push(cg.animate([{opacity: 1}, {opacity: 0}], {duration: D.lite, fill: 'forwards'}));
    if (!ringOnly) MO.mistRing(host, {lite: true});
    await MO.wait(D.lite); stop(); return;
  }
  const ease = EC.out;
  if (ringOnly) {                                                 // 只走缝线圈：粉笔 → 缝一圈 → 其余同时淡入
    parts.forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.base, delay: D.ring, easing: ease, fill: 'backwards'})));
    anims.push(cg.animate([{opacity: 1}, {opacity: 0}], {duration: D.base, delay: D.ring, fill: 'forwards'}));
  } else {
    const metal = parts.filter(p => /bdg-(metal|core|tails|champ)/.test(p.getAttribute('class')));
    metal.forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.base, delay: T.metal, easing: ease, fill: 'backwards'})));
    anims.push(cg.animate([{opacity: 1}, {opacity: 0}], {duration: D.base, delay: T.metal, easing: ease, fill: 'forwards'}));
    const gl = root.querySelector('.bdg-glyph');
    if (gl) {
      gl.style.transformBox = 'view-box'; gl.style.transformOrigin = '48px 48px';
      anims.push(gl.animate([{transform: 'scale(.94)'}, {transform: 'scale(1)'}], {duration: D.pop, delay: T.metal, easing: EC.pop, fill: 'backwards'}));
      anims.push(gl.animate([{opacity: 0}, {opacity: 1}], {duration: D.pop, delay: T.metal, easing: ease, fill: 'backwards'}));
    }
    const tl = root.querySelector('.bdg-tails');
    if (tl) anims.push(tl.animate([{transform: 'translateY(-6px)'}, {transform: 'none'}], {duration: D.pop, delay: T.tails, easing: ease, fill: 'backwards'}));
    parts.filter(p => /bdg-(lace|tag|new|lv)/.test(p.getAttribute('class'))).forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.base, delay: T.metal, easing: ease, fill: 'backwards'})));
  }
  // 缝线圈：针头领路，--gwen 线随针出现（mask 里的弧长 = 缝到哪里）
  const mid = 'bdg-rv-' + Math.random().toString(36).slice(2, 8);
  const m = document.createElementNS(NS, 'mask'); m.id = mid;
  m.innerHTML = '<circle cx="48" cy="48" r="30" fill="none" stroke="#fff" stroke-width="6" pathLength="1" stroke-dasharray="0 1" transform="rotate(-90 48 48)"/>';
  root.prepend(m); ring.setAttribute('mask', `url(#${mid})`);
  const mc = m.firstChild;
  const nd = document.createElementNS(NS, 'g'); nd.setAttribute('class', 'bdg-rv-needle');
  nd.innerHTML = '<path d="M0 0L-3 -.9L-15 -1Q-16.6 -1 -16.6 0Q-16.6 1 -15 1L-3 .9Z" fill="var(--silver)" stroke="var(--silver-lo)" stroke-width=".35"/>'
    + '<ellipse cx="-13" cy="0" rx="1.8" ry=".35" fill="var(--bg-deep)"/><circle r=".9" fill="var(--mist)"/>';
  nd.style.opacity = 0; root.append(nd);
  const put = k => { const a = (-90 + 360 * k) * Math.PI / 180;
    nd.setAttribute('transform', `translate(${f2(48 + 30 * Math.cos(a))} ${f2(48 + 30 * Math.sin(a))}) rotate(${f2(-90 + 360 * k + 90)})`);
    mc.setAttribute('stroke-dasharray', `${k} 1`); };
  put(0);
  await MO.wait(T.ring); if (done) return;
  nd.style.opacity = 1;
  await MO.tween(D.ring, k => { if (!done) put(k); }, E.sew); if (done) return;
  mc.setAttribute('stroke-dasharray', '1 0');
  nd.style.opacity = 0;                                           // 针缝完即退场（560ms）
  if (!ringOnly) { await MO.wait(T.mist - T.ring - D.ring); if (done) return; MO.mistRing(host); await MO.wait(T.end - T.mist); }
  else await MO.wait(D.base);
  stop();
}

window.BADGE = {svg, el, reveal, glyphId, label};
}
