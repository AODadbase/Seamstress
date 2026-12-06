// 针织成就徽章（C.1–C.6；U0 分镜 §2.1 / §2.3 r3.1 终稿形状；U1 合成）。
// 一枚徽章 = viewBox 96 的 SVG：缎带尾（棱彩）→ 外形 + 金属 → 布芯（CC0 织物纹理 mask + 分类图案，颜色只来自 token）
//          → 缝线圈（--gwen 平针 = 我的 / 已解锁）→ 纹章（game-icons 字形，刺绣化）→ 叠加（隐藏蕾丝带 / 新 = 粉色线结）。
// 三档外形：白银 = 两孔纽扣（孔在布面上，和币的四孔同一种语言）；黄金 = 圆角六边形布标；棱彩 = 16 瓣扇贝 + 同一条缎带折出的燕尾。
// 状态：unlocked / locked（样板纸上的粉笔裁片）/ sealed（粉笔六边形 + 银色横向缝死线，两端线结）；叠加 hidden、isNew。
// 灰度下靠形状区分（SKILL §7）：外形、虚实、横线、蕾丝带、线结各不相同。不用 CSS filter；同一份 defs 用 <use> 复用。
{
const NS = 'http://www.w3.org/2000/svg';
const TIERS = ['silver', 'gold', 'prism'];
const STATES = ['unlocked', 'locked', 'sealed'];
// 分类 → 布芯原料纹理（C.0：CC0 织物，灰度单通道）+ 我们画的分类图案（C.3）
const TEX = {a_champ: 'felt', a_special: 'felt', a_app: 'felt', a_coin: 'felt'};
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
// 蕾丝：一条头边直线 + 下垂的扇贝（R4：1x 不打孔；≥ 2x 才打孔）
function laceRow(x0, x1, y, holes) {
  const p = 6.4, rr = 2.6; let d = `M${x0} ${y}H${x1}`, sc = '', ho = '';
  for (let x = x0; x + p <= x1 + .01; x += p) {
    sc += `M${f2(x)} ${y}A${rr} ${rr} 0 0 0 ${f2(x + p)} ${y}`;
    if (holes) ho += `<circle cx="${f2(x + p / 2)}" cy="${f2(y + 1.6)}" r=".75" fill="var(--bg-deep)" opacity=".6"/>`;
  }
  return `<path d="${d}" stroke="var(--lace)" stroke-width="1" fill="none"/><path d="${sc}" fill="var(--lace)" fill-opacity=".92" stroke="var(--lace)" stroke-width=".5"/>${ho}`;
}
// 粉色线结 = 新 / 未读（G.5 白名单；≤ 40px 加大）
function pinkKnot(x, y, r) {
  return `<g class="bdg-new"><path d="M${f2(x + r * .6)} ${f2(y + r * .7)}q${f2(r * .9)} ${f2(r * .2)} ${f2(r * 1.1)} ${f2(r * 1.3)}" fill="none" stroke="var(--stitch-pink)" stroke-width="${f2(Math.max(1, r * .32))}" stroke-linecap="round"/>`
    + `<circle cx="${x}" cy="${y}" r="${r}" fill="var(--stitch-pink)" stroke="var(--bg-deep)" stroke-width="${f2(r * .22)}"/>`
    + `<path d="M${f2(x - r * .45)} ${f2(y - r * .1)}a${f2(r * .5)} ${f2(r * .5)} 0 1 1 ${f2(r * .9)} ${f2(r * .2)}" fill="none" stroke="var(--bg-deep)" stroke-opacity=".45" stroke-width="${f2(r * .18)}"/></g>`;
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
<radialGradient id="bdg-m-gold" cx=".35" cy=".3" r=".85">${st(0, '--metal-gold-hi')}${st(.55, '--metal-gold')}${st(1, '--metal-gold-lo')}</radialGradient>
<radialGradient id="bdg-m-prism" cx=".35" cy=".3" r=".85">${st(0, '--metal-prism-hi')}${st(.55, '--metal-prism')}${st(1, '--metal-prism-lo')}</radialGradient>
<linearGradient id="bdg-film" x1="0" y1="0" x2="96" y2="96" gradientUnits="userSpaceOnUse" spreadMethod="reflect">${st(0, '--prism-1')}${st(.3, '--prism-2')}${st(.55, '--prism-3')}${st(.78, '--prism-4')}${st(1, '--prism-5')}</linearGradient>
<pattern id="bdg-grid" width="12" height="12" patternUnits="userSpaceOnUse"><path d="M12 0H0V12" fill="none" style="stroke:var(--gwen)" stroke-opacity=".12" stroke-width=".8"/></pattern>
<pattern id="bdg-satin" width="2.4" height="2.4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V2.4" style="stroke:var(--bg-deep)" stroke-width=".55" stroke-opacity=".38"/></pattern>
<pattern id="bdg-t-grain" width="40" height="40" patternUnits="userSpaceOnUse"><image href="assets/tex/grain.png" width="40" height="40"/></pattern>
<pattern id="bdg-t-felt" width="48" height="48" patternUnits="userSpaceOnUse"><image href="assets/tex/felt.png" width="48" height="48"/></pattern>
<mask id="bdg-k-grain"><rect width="96" height="96" fill="url(#bdg-t-grain)"/></mask>
<mask id="bdg-k-felt"><rect width="96" height="96" fill="url(#bdg-t-felt)"/></mask>
<clipPath id="bdg-c-core"><circle cx="48" cy="48" r="27"/></clipPath>
<clipPath id="bdg-c-silver"><path d="${SHAPE.silver}"/></clipPath>
<clipPath id="bdg-c-gold"><path d="${SHAPE.gold}"/></clipPath>
<clipPath id="bdg-c-prism"><path d="${SHAPE.prism}"/></clipPath>
${pats}</defs>`;
  document.body.append(defs);
  return defs;
}
// 字形：game-icons（HOF_ICONS，CC-BY-3.0）→ <symbol> + 同形 mask（缎面绣针向只铺在字形里）
function glyphId(family) {
  const icons = typeof HOF_ICONS !== 'undefined' ? HOF_ICONS : {};
  const k = String(family || '').split('@')[0];
  const key = icons[k] ? k : icons[k.replace(/_[0-9]+[mk]?$/, '')] ? k.replace(/_[0-9]+[mk]?$/, '') : null;
  if (!key) return null;
  const id = 'bdg-g-' + key.replace(/[^a-z0-9_-]/gi, '_');
  if (!madeGlyph.has(id)) {
    const d = ensureDefs().querySelector('defs');
    d.insertAdjacentHTML('beforeend', `<symbol id="${id}" viewBox="0 0 512 512">${icons[key]}</symbol>`
      + `<mask id="${id}-m"><use href="#${id}" x="33" y="33" width="30" height="30" style="color:#fff"/></mask>`);
    madeGlyph.add(id);
  }
  return id;
}

// ---------- 一枚徽章 ----------
// o = {rarity, state, hidden, isNew, family, cat, cid, size, lang}
function lodOf(size) { return size <= 24 ? 's' : size <= 40 ? 'm' : size < 96 ? 'l' : 'xl'; }
function svg(o) {
  ensureDefs();
  const tier = TIERS.includes(o.rarity) ? o.rarity : 'silver';
  const state = STATES.includes(o.state) ? o.state : 'unlocked';
  const size = o.size || 64, lod = lodOf(size), small = lod === 's', mid = lod === 'm';
  const px = 96 / size;                                 // 1 个屏幕像素 = px 个 viewBox 单位（线宽按屏幕像素定）
  const col = {silver: 'var(--silver)', gold: 'var(--gold)', prism: 'var(--lavender)'}[tier];
  let s = '';
  if (state === 'locked' || state === 'sealed') {
    // 粉笔裁片：样板纸网格 + 粉笔虚线外形（没有金属）
    const shape = state === 'sealed' ? CHALK_SHAPE.gold : CHALK_SHAPE[tier];
    s += `<g class="bdg-chalk"><path d="${shape}" fill="url(#bdg-grid)"/>`
      + `<path d="${shape}" fill="none" stroke="var(--chalk)" stroke-width="${f2(Math.max(1.6, 1.25 * px))}" stroke-dasharray="${small ? 'none' : '6 4'}" stroke-linecap="round"/></g>`;
    if (state === 'locked' && !small) {
      const g = glyphId(o.family);
      s += g ? `<use href="#${g}" x="33" y="33" width="30" height="30" style="color:var(--chalk)" opacity=".75"/>` : '';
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
    s += `<g class="bdg-core"><circle cx="48" cy="48" r="27" style="fill:color-mix(in srgb,var(${cv},var(--cat-games)) 22%,var(--surface-3))"/>`;
    if (lod === 'l' || lod === 'xl') {
      const tex = TEX[o.cat] || 'grain';
      s += `<g clip-path="url(#bdg-c-core)"><rect width="96" height="96" fill="var(--lace)" mask="url(#bdg-k-${tex})" opacity=".18"/>`
        + (PAT[o.cat] ? `<rect width="96" height="96" fill="url(#bdg-p-${o.cat})" opacity=".14"/>` : '') + '</g>';
    }
    // 白银 = 两孔纽扣：孔在布面上（Improver r3.1 §4-4），和币的四孔同一种画法
    if (tier === 'silver' && !small) s += `<circle cx="27" cy="48" r="2.6" fill="var(--bg-deep)"/><circle cx="69" cy="48" r="2.6" fill="var(--bg-deep)"/>`;
    s += '</g>';
    // 5 缝线圈：已解锁 = 我的 → --gwen 平针（G.1 白名单）；≤ 24px 改实线
    s += `<circle class="bdg-ring" cx="48" cy="48" r="30" fill="none" stroke="var(--gwen)" stroke-width="${f2(small ? 2.4 : Math.max(1.6, .9 * px))}"${small ? '' : ' stroke-dasharray="3 2.4"'}/>`;
    // 6 纹章：字形缩进内切圆（30 × 30，r27 布芯内）；单色 + 缎面绣针向 + 1px 压印（Improver 规则 4）；≤ 24px 换成一点
    const g = small ? null : glyphId(o.family);
    if (g) {
      s += `<g class="bdg-glyph"><use href="#${g}" x="${f2(33 + px)}" y="${f2(33 + px)}" width="30" height="30" style="color:var(--bg-deep)" opacity=".5"/>`
        + `<use href="#${g}" x="33" y="33" width="30" height="30" style="color:${col}"/>`
        + (mid ? '' : `<rect x="33" y="33" width="30" height="30" fill="url(#bdg-satin)" mask="url(#${g}-m)"/>`) + '</g>';
    } else s += `<circle class="bdg-glyph" cx="48" cy="48" r="5" fill="${col}"/>`;
    // 附件：按英雄成就右下的英雄补丁（本机 /champ/<id>.png，只作数据标识；≥ 64px）
    if (o.cid > 0 && (lod === 'l' || lod === 'xl'))
      s += `<g class="bdg-champ"><circle cx="76" cy="76" r="13" fill="var(--surface-3)" stroke="var(--silver-lo)" stroke-width="1.2"/>`
        + `<clipPath id="bdg-cid-${o.cid}"><circle cx="76" cy="76" r="11.5"/></clipPath><image href="/champ/${o.cid}.png" x="64.5" y="64.5" width="23" height="23" clip-path="url(#bdg-cid-${o.cid})"/></g>`;
  }
  // 叠加：已发现隐藏 = 蕾丝带横过徽章下部（I25 / R4）
  if (o.hidden && state === 'unlocked') {
    const clip = `url(#bdg-c-${tier})`;
    // ≤ 24px：一条实心蕾丝带（14 单位 ≈ 3px），否则 20px 下和普通黄金分不开（U1 联系表 F2-badges-sheet 20px 行）
    if (small) s += `<g class="bdg-lace" clip-path="${clip}"><rect x="0" y="60" width="96" height="14" fill="var(--lace)"/><rect x="0" y="60" width="96" height="3" fill="var(--bg-deep)" opacity=".5"/></g>`;
    else if (mid) s += `<g class="bdg-lace" clip-path="${clip}"><rect x="0" y="60" width="96" height="10" fill="var(--lace)"/>${laceRow(4, 92, 70, false)}</g>`;
    else {
      s += `<g class="bdg-lace" clip-path="${clip}">${laceRow(3.2, 92.8, 65, size >= 128)}</g>`;
      // ≥ 64px："隐"角标（英文界面 "?"）放左上（C.1），与右上的"新"线结不打架
      if (lod === 'l' || lod === 'xl') {
        const tag = (typeof t === 'function' ? t('chalk_hidden_tag') : '隐');
        s += `<g class="bdg-tag"><rect x="6" y="4" width="22" height="16" rx="4" fill="var(--surface-3)" stroke="var(--lace)" stroke-width="${f2(Math.max(.8, .7 * px))}"/>`
          + `<text x="17" y="16.2" font-size="11" text-anchor="middle" fill="var(--lace)" style="font-family:var(--chalk-font)">${tag}</text></g>`;
      }
    }
  }
  if (o.isNew && state === 'unlocked') s += pinkKnot(81, 14, small || mid ? 9 : 6);
  return `<svg class="bdg-svg" viewBox="0 0 96 96" width="${size}" height="${size}" aria-hidden="true" focusable="false">${s}</svg>`;
}
function label(o) {
  const tr = typeof t === 'function' ? t : k => k;
  const parts = [o.name || '', tr('rar_' + (TIERS.includes(o.rarity) ? o.rarity : 'silver'))];
  parts.push(tr(o.state === 'locked' ? 'badge_st_locked' : o.state === 'sealed' ? 'badge_st_sealed' : 'badge_st_unlocked'));
  if (o.hidden) parts.push(tr('badge_st_hidden'));
  if (o.isNew) parts.push(tr('badge_st_new'));
  return parts.filter(Boolean).join(' · ');
}
// 元素：<span class="bdg"> 包一枚 SVG；interactive = 可聚焦可按（卡片里由卡片负责焦点时传 false）
function el(o) {
  const e = document.createElement('span');
  e.className = `bdg t-${TIERS.includes(o.rarity) ? o.rarity : 'silver'} st-${o.state || 'unlocked'}` + (o.hidden ? ' hid' : '') + (o.isNew ? ' new' : '');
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
    if (!(window.MO && MO.level() === 'full') || ev.pointerType !== 'mouse') return;
    const r = e.getBoundingClientRect(); const k = (ev.clientX - r.left) / r.width - .5;
    e.style.setProperty('--film-x', (k * 24).toFixed(1) + 'px');
  });
}
const css = document.createElement('style');
css.textContent = `
.bdg{display:inline-grid;place-items:center;width:var(--bdg);height:var(--bdg);flex:none;position:relative;border-radius:50%;
  transition:transform var(--d-fast) var(--ease-out);-webkit-tap-highlight-color:transparent}
.bdg>svg{display:block;width:100%;height:100%;overflow:visible}
.bdg .bdg-ring{opacity:.8;transition:opacity var(--d-fast) var(--ease-out)}
.bdg .bdg-film{transform:translateX(var(--film-x,0px));transition:transform var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){
  .bdg.st-unlocked:hover{transform:translateY(-2px)}
  .bdg.st-unlocked:hover .bdg-ring{opacity:1}
}
.bdg[role=button]{cursor:pointer}
.bdg[role=button]:active{transform:scale(.97)}
.bdg:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
html:not([data-motion=full]) .bdg .bdg-film{transform:none}
`;
document.head.append(css);

// ---------- 解锁亮相（分镜 §2.3；稀有；≤ 1100ms；每枚只播一次，调用方记 localStorage） ----------
// 0 粉笔裁片 → 80 针领路缝缝线圈（--d-ring --ease-sew）→ 520 金属 opacity（--d-base）→ 600 纹章 scale .94→1（--d-pop --ease-pop，
// opacity 另走 --ease-out）→ 700 燕尾 translateY(-6→0)（棱彩）→ 740 雾环（次要，--d-mist）→ 1100 清理，最后一帧 = 静止的已解锁徽章。
// ringOnly = "一次解锁多枚"里只走缝线圈的那几枚。lite：粉笔 → 已解锁 opacity 交叉 --d-lite，雾只到 .3、没有光点；off：瞬时。
async function reveal(host, o, {ringOnly = false} = {}) {
  const lv = window.MO ? MO.level() : 'full';
  const fin = () => { host.innerHTML = svg({...o, state: 'unlocked'}); host.className = host.className.replace(/st-\w+/, 'st-unlocked'); };
  if (host._rv) host._rv();                                      // 打断：旧的先跳到终态
  if (lv === 'off' || !window.MO || !MO.tween) { fin(); return; }
  const D = MO.D, E = MO.E;
  const locked = svg({...o, state: 'locked', hidden: false, isNew: false});
  host.innerHTML = svg({...o, state: 'unlocked'});
  const root = host.querySelector('svg');
  const chalk = new DOMParser().parseFromString(locked.replace('<svg ', `<svg xmlns="${NS}" `), 'image/svg+xml').documentElement;
  const cg = document.createElementNS(NS, 'g'); cg.setAttribute('class', 'bdg-rv-chalk'); cg.append(...chalk.childNodes); root.prepend(cg);
  const parts = ['.bdg-tails', '.bdg-metal', '.bdg-core', '.bdg-glyph', '.bdg-lace', '.bdg-tag', '.bdg-new', '.bdg-champ'].map(q => root.querySelector(q)).filter(Boolean);
  const ring = root.querySelector('.bdg-ring');
  const anims = [];
  let done = false;
  const stop = () => { if (done) return; done = true; anims.forEach(a => a.cancel()); host._rv = null; fin(); };
  host._rv = stop;
  if (lv === 'lite') {
    parts.concat(ring).forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.lite, easing: 'cubic-bezier(.23,1,.32,1)', fill: 'backwards'})));
    anims.push(cg.animate([{opacity: 1}, {opacity: 0}], {duration: D.lite, fill: 'forwards'}));
    if (!ringOnly) MO.mistRing(host, {lite: true});
    await MO.wait(D.lite); stop(); return;
  }
  const ease = 'cubic-bezier(.23,1,.32,1)';
  if (ringOnly) {                                                 // 只走缝线圈：粉笔 → 缝一圈 → 其余同时淡入
    parts.forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.base, delay: D.ring, easing: ease, fill: 'backwards'})));
    anims.push(cg.animate([{opacity: 1}, {opacity: 0}], {duration: D.base, delay: D.ring, fill: 'forwards'}));
  } else {
    const metal = parts.filter(p => /bdg-(metal|core|tails|champ)/.test(p.getAttribute('class')));
    metal.forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.base, delay: 520, easing: ease, fill: 'backwards'})));
    anims.push(cg.animate([{opacity: 1}, {opacity: 0}], {duration: D.base, delay: 520, easing: ease, fill: 'forwards'}));
    const gl = root.querySelector('.bdg-glyph');
    if (gl) {
      gl.style.transformBox = 'view-box'; gl.style.transformOrigin = '48px 48px';
      anims.push(gl.animate([{transform: 'scale(.94)'}, {transform: 'scale(1)'}], {duration: D.pop, delay: 600, easing: 'cubic-bezier(.3,1.5,.5,1)', fill: 'backwards'}));
      anims.push(gl.animate([{opacity: 0}, {opacity: 1}], {duration: D.pop, delay: 600, easing: ease, fill: 'backwards'}));
    }
    const tl = root.querySelector('.bdg-tails');
    if (tl) anims.push(tl.animate([{transform: 'translateY(-6px)'}, {transform: 'none'}], {duration: D.pop, delay: 700, easing: ease, fill: 'backwards'}));
    parts.filter(p => /bdg-(lace|tag|new)/.test(p.getAttribute('class'))).forEach(p => anims.push(p.animate([{opacity: 0}, {opacity: 1}], {duration: D.base, delay: 600, easing: ease, fill: 'backwards'})));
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
  await MO.wait(80); if (done) return;
  nd.style.opacity = 1;
  await MO.tween(D.ring, k => { if (!done) put(k); }, E.sew); if (done) return;
  mc.setAttribute('stroke-dasharray', '1 0');
  nd.style.opacity = 0;                                           // 针缝完即退场（560ms）
  if (!ringOnly) { await MO.wait(740 - 80 - D.ring); if (done) return; MO.mistRing(host); await MO.wait(1100 - 740); }
  else await MO.wait(D.base);
  stop();
}

window.BADGE = {svg, el, label, reveal, ensureDefs, glyphId, TIERS, STATES, lodOf};
}
