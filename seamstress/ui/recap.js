// 对局回顾（plan D.2 / D.5 / D.6 / D.7；分镜 §4；gate U1 条件 2–6）。
// 导出 window.RECAP = {fmt, resultBar, teamCompare, trend, sixCells, posIcon, radar, scoreboard, …}，
// 以及 window.renderRecap(container, game, {highlight})：回顾页 = 这些构件的组合；组队战报（E.9b，U7）直接复用构件。
// 规则：颜色、时长、缓动只走 token（:root 的 --*、MO.D、MO.EC / MO.E）；只动 transform / opacity / stroke-dashoffset；
// 无循环、无定时器轮询；动效接 motion.js 的共享时钟（MO.run）或 WAAPI（__moAdv 可冻结、逐帧推进）。
// 本文件加载时不碰 DOM（样式在第一次渲染时注入），所以 node 测试可以直接载入它取纯函数（norm / fmt / RADAR_STYLE）。
{
const W = typeof window !== 'undefined' ? window : globalThis;
const NS = 'http://www.w3.org/2000/svg';
const SIX = ['kda', 'dmg', 'tank', 'farm', 'cc', 'vision'];       // = postgame.LEGACY_SIX：2.0.3 及更早记录的六轴
const AXES8 = ['kda', 'dmg', 'tank', 'farm', 'support', 'cc', 'map', 'survive'];   // = postgame.SIX（R210 八维），从 12 点钟顺时针
// 记录的轴：R210 起 game.axes（八维）；没有 axes 的旧记录是六维
const AXES_LEGACY = SIX;
const axesOf = g => (g && Array.isArray(g.axes) && g.axes.length ? g.axes : SIX);

// ---------------------------------------------------------------- 雷达样式（gate U1 条件 3：与 radar.RADAR_STYLE 同一份数值）
// test_radar.py::test_recap_radar_parity 解析下面 /*parity*/ … /*end*/ 之间的 JSON，与 Python 表逐项比对。
const RADAR_STYLE = /*parity*/{"stroke": 2.5, "fill_alpha": 0.20, "eye_r": 3, "grid_alpha": 0.30, "grid_dash": [2, 4], "grid_w": 1,
  "spoke_w": 0.75, "min_r": 0.06, "rings": [0.25, 0.5, 0.75, 1], "eye_w": 1.2,
  "tok": {"muted": "--muted", "bg_deep": "--bg-deep", "text": "--text", "gold": "--gold",
          "threads": ["--thread-me", "--thread-2", "--thread-3", "--thread-4", "--thread-5"]}}/*end*/;

// ---------------------------------------------------------------- 小工具
const tr = (k, v) => (typeof W.t === 'function' ? W.t(k, v) : (typeof t === 'function' ? t(k, v) : k));
const lang = () => (typeof LANG !== 'undefined' ? LANG : 'en');
const lvl = () => (W.MO && W.MO.level ? W.MO.level() : 'off');
const D = n => (W.MO && W.MO.D && W.MO.D[n]) || 0;
const EC = n => (W.MO && W.MO.EC && W.MO.EC[n]) || 'ease';
const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const players = game => (game && game.teams ? game.teams.flatMap(x => x.players || []) : []);    // D.3 Amendment 7：下标就是这个展开
const isArena = game => !!game && (game.mode === 'CHERRY' || (game.teams || []).length > 2);
const noVision = game => !!(game && game.no_vision);

// ---------------------------------------------------------------- 玩家色（ui-spec v6.3 §3.0.1；值在 index.html :root 的 --p-1..5，规则 = seamstress/palette.py assign）
// 同一局同一个人在走势 / 雷达 / 对比 / 排名色条里是同一个色。峡谷按分路（敌我同分路同色）；大乱斗按队内名次；斗魂按队内顺序取 p-1 / p-2 / p-4。
const P_LANE = {TOP: 'p5', JUNGLE: 'p3', MIDDLE: 'p4', BOTTOM: 'p2', UTILITY: 'p1'};
const P_ORDER = ['p1', 'p2', 'p3', 'p4', 'p5'], P_ARENA = ['p1', 'p2', 'p4', 'p3', 'p5'];
const pvar = c => `var(--p-${c === 'pavg' ? 'avg' : String(c || 'p1').slice(1)})`;
// → 与 players(game) 同下标的 ["p1"…]
function pcolors(game) {
  const out = [], arena = !!game && game.mode === 'CHERRY';
  for (const tm of (game && game.teams) || []) {
    const ps = tm.players || [];
    const kda = p => Math.trunc(+((p.six || {}).kda) || 0);
    const rs = ps.map((p, i) => ({p, i})).sort((a, b) => (a.p.afk ? 1 : 0) - (b.p.afk ? 1 : 0) || (+b.p.tot || 0) - (+a.p.tot || 0)
      || (a.p.mvp ? 0 : 1) - (b.p.mvp ? 0 : 1) || kda(b.p) - kda(a.p) || (String(a.p.name || '') < String(b.p.name || '') ? -1 : String(a.p.name || '') > String(b.p.name || '') ? 1 : 0) || a.i - b.i);
    const col = new Array(ps.length).fill('');
    if (arena) rs.forEach((r, k) => { col[r.i] = P_ARENA[k % P_ARENA.length]; });
    else {
      const lane = r => P_LANE[String(r.p.role || '').toUpperCase()];
      const used = new Set();
      if (rs.some(lane)) rs.forEach(r => { const c = lane(r); col[r.i] = c && !used.has(c) ? c : ''; used.add(col[r.i]); });
      const rest = P_ORDER.filter(c => !used.has(c));
      rs.forEach(r => { if (!col[r.i]) { col[r.i] = rest.length ? rest.shift() : P_ORDER[used.size % P_ORDER.length]; used.add(col[r.i]); } });
    }
    out.push(...col);
  }
  return out;
}

// ---------------------------------------------------------------- fmt：全部数字（D.7；组队战报同一套 45.0k / 45,012 规则）
const fmt = {
  num: n => Math.round(+n || 0).toLocaleString('en-US'),                                   // 展开面板：45,012
  big: n => { n = +n || 0; const a = Math.abs(n); return a >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(Math.round(n)); },   // 表格：45.0k
  pct: x => (x == null || isNaN(+x) ? '—' : Math.round(+x * 100) + '%'),
  dur: s => { s = Math.max(0, Math.round(+s || 0)); const hh = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = String(s % 60).padStart(2, '0');
    return hh ? `${hh}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`; },
  clock: t => { t = Math.max(0, Math.floor(+t || 0)); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; },
  pct1: x => (x == null || isNaN(+x) ? '—' : (Math.round(+x * 1000) / 10).toFixed(1) + '%'),           // U7：双人胜率 61.2% → 61.6%
  sgn: n => (n > 0 ? '+' : n < 0 ? '−' : '') + fmt.num(Math.abs(+n || 0)),                          // 带符号（0 不带号；负号用 U+2212）
  dec: (v, d = 1) => (+v || 0).toFixed(d),                                                         // KDA 比值等定点小数
};
const signed = n => fmt.sgn(n);
const dateOf = ts => (ts ? new Date(ts * 1000).toLocaleDateString({zh: 'zh-CN', en: 'en-US', es: 'es', ja: 'ja', ko: 'ko'}[lang()] || 'en-US') : '');

// ---------------------------------------------------------------- 英雄英文名（gate U2 L4 余项）：结算数据里的 champion 是客户端语言，
// 中文客户端 + 英文界面会显示中文英雄名。英文名是文字（不是 Riot 美术），按 cid 查；表里没有的新英雄回退到客户端给的名字。
const CHAMP_EN = {1: 'Annie', 2: 'Olaf', 3: 'Galio', 4: 'Twisted Fate', 5: 'Xin Zhao', 6: 'Urgot', 7: 'LeBlanc', 8: 'Vladimir', 9: 'Fiddlesticks', 10: 'Kayle',
  11: 'Master Yi', 12: 'Alistar', 13: 'Ryze', 14: 'Sion', 15: 'Sivir', 16: 'Soraka', 17: 'Teemo', 18: 'Tristana', 19: 'Warwick', 20: 'Nunu & Willump',
  21: 'Miss Fortune', 22: 'Ashe', 23: 'Tryndamere', 24: 'Jax', 25: 'Morgana', 26: 'Zilean', 27: 'Singed', 28: 'Evelynn', 29: 'Twitch', 30: 'Karthus',
  31: "Cho'Gath", 32: 'Amumu', 33: 'Rammus', 34: 'Anivia', 35: 'Shaco', 36: 'Dr. Mundo', 37: 'Sona', 38: 'Kassadin', 39: 'Irelia', 40: 'Janna',
  41: 'Gangplank', 42: 'Corki', 43: 'Karma', 44: 'Taric', 45: 'Veigar', 48: 'Trundle', 50: 'Swain', 51: 'Caitlyn', 53: 'Blitzcrank', 54: 'Malphite',
  55: 'Katarina', 56: 'Nocturne', 57: 'Maokai', 58: 'Renekton', 59: 'Jarvan IV', 60: 'Elise', 61: 'Orianna', 62: 'Wukong', 63: 'Brand', 64: 'Lee Sin',
  67: 'Vayne', 68: 'Rumble', 69: 'Cassiopeia', 72: 'Skarner', 74: 'Heimerdinger', 75: 'Nasus', 76: 'Nidalee', 77: 'Udyr', 78: 'Poppy', 79: 'Gragas',
  80: 'Pantheon', 81: 'Ezreal', 82: 'Mordekaiser', 83: 'Yorick', 84: 'Akali', 85: 'Kennen', 86: 'Garen', 89: 'Leona', 90: 'Malzahar', 91: 'Talon',
  92: 'Riven', 96: "Kog'Maw", 98: 'Shen', 99: 'Lux', 101: 'Xerath', 102: 'Shyvana', 103: 'Ahri', 104: 'Graves', 105: 'Fizz', 106: 'Volibear',
  107: 'Rengar', 110: 'Varus', 111: 'Nautilus', 112: 'Viktor', 113: 'Sejuani', 114: 'Fiora', 115: 'Ziggs', 117: 'Lulu', 119: 'Draven', 120: 'Hecarim',
  121: "Kha'Zix", 122: 'Darius', 126: 'Jayce', 127: 'Lissandra', 131: 'Diana', 133: 'Quinn', 134: 'Syndra', 136: 'Aurelion Sol', 141: 'Kayn', 142: 'Zoe',
  143: 'Zyra', 145: "Kai'Sa", 147: 'Seraphine', 150: 'Gnar', 154: 'Zac', 157: 'Yasuo', 161: "Vel'Koz", 163: 'Taliyah', 164: 'Camille', 166: 'Akshan',
  200: "Bel'Veth", 201: 'Braum', 202: 'Jhin', 203: 'Kindred', 221: 'Zeri', 222: 'Jinx', 223: 'Tahm Kench', 233: 'Briar', 234: 'Viego', 235: 'Senna',
  236: 'Lucian', 238: 'Zed', 240: 'Kled', 245: 'Ekko', 246: 'Qiyana', 254: 'Vi', 266: 'Aatrox', 267: 'Nami', 268: 'Azir', 350: 'Yuumi',
  360: 'Samira', 412: 'Thresh', 420: 'Illaoi', 421: "Rek'Sai", 427: 'Ivern', 429: 'Kalista', 432: 'Bard', 497: 'Rakan', 498: 'Xayah', 516: 'Ornn',
  517: 'Sylas', 518: 'Neeko', 523: 'Aphelios', 526: 'Rell', 555: 'Pyke', 711: 'Vex', 777: 'Yone', 799: 'Ambessa', 800: 'Mel', 804: 'Yunara',
  875: 'Sett', 876: 'Lillia', 887: 'Gwen', 888: 'Renata Glasc', 893: 'Aurora', 895: 'Nilah', 897: "K'Sante", 901: 'Smolder', 902: 'Milio', 910: 'Hwei',
  950: 'Naafiri'};

// ---------------------------------------------------------------- 名字查询（index.html 可以换成自己的；默认读旧窗口的 HOF）
const HOFv = () => (typeof HOF !== 'undefined' && HOF) || null;
const nm = o => (o ? (lang() === 'zh' ? o.zh : o.en) || o.en || o.zh || '' : '');
const names = {
  mode: m => { const H = HOFv(); const tb = H && H.modes ? H.modes[lang() === 'zh' ? 'zh' : 'en'] : null; return (tb && tb[m]) || ''; },
  title: id => nm(((HOFv() || {}).titles || []).find(x => x.id === id)),
  hidden: id => { const o = ((HOFv() || {}).hidden || []).find(x => x.id === id);
    return o ? {name: nm(o), desc: lang() === 'zh' ? o.dzh : o.den, rarity: o.rarity || 'gold'} : null; },
  party: id => nm(((HOFv() || {}).party || []).find(x => x.id === id)),
  fame: () => '',                                         // index.html 用 fame_view 的 catalog 填（U6 之前只有回顾页用）
  champ: p => { if (!p) return ''; const en = lang() !== 'zh' && CHAMP_EN[+p.cid]; return en || p.champion || ''; },   // U7（gate U2 L4）：英雄名按 cid 本地化
  fameRarity: id => { const c = typeof FAME_CAT !== 'undefined' && FAME_CAT; return (c && c[id] && c[id].rarity) || ''; },   // 缎带的静态家族样式
};

// ---------------------------------------------------------------- 六维：归一化（= postgame.six_norm）与原值文字（= radar._value_text）
function sixTop(list, axes = SIX) { const top = {}; for (const k of axes) top[k] = Math.max(0, ...list.map(p => +((p.six || {})[k]) || 0)); return top; }
// scale = 100：八维评分（sv ≥ 3）是 0–100 的绝对分，半径 = 分数 / 100；scale = 0：旧记录按全场最高归一
function norm(p, top, minR = RADAR_STYLE.min_r, axes = SIX, scale = 0) {
  return axes.map(k => { const tp = +top[k] || 0, den = scale > 0 ? scale : tp; return tp <= 0 || den <= 0 ? 0 : Math.max(minR, Math.min(1, (+((p.six || {})[k]) || 0) / den)); });
}
// 显示用的评分：存下来的是内部分，界面上一律换成 3.0–16.0、恰好一位小数（旧记录也这样显示）。
// 全软件的换算只有两处且必须一致：Python = score8.disp，这里 = RECAP.disp（tests/test_r210_round2.py 比对两边的常数）。
const DISP = {min: 3, max: 16, k: 0.13};
function disp(v) { v = +v; return isFinite(v) ? Math.max(DISP.min, Math.min(DISP.max, DISP.min + v * DISP.k)).toFixed(1) : '–'; }
// tooltip / 读屏用的原值（E.9b §3 #4："输出 · Sona酱 · 41,200 · 全场第 2 / 10"）
// WS3：rated = 记录是复合评分（game.sv）→ 写显示用的评分
function rawValue(k, v, nv, est, rated) {
  v = +v || 0;
  if (rated) return disp(v);
  if (k === 'vision' && nv) return (est ? '≈' : '') + fmt.clock(v);
  return k === 'kda' ? v.toFixed(1) : fmt.num(v);
}
const axisName = (k, nv) => tr('six_' + (k === 'vision' && nv ? 'survive' : k));
function sixValue(k, v, nv, est, rated) {
  v = +v || 0;
  if (rated) return disp(v);
  if (k === 'vision' && nv) return (est ? '≈' : '') + fmt.clock(v);
  if (k === 'kda') return v.toFixed(1);
  if (k === 'dmg' || k === 'tank' || k === 'farm') return fmt.big(v);
  return String(Math.round(v));
}

// ---------------------------------------------------------------- 自绘字形（12px；不用 emoji、不用 Riot 图标）
const AXIS_GLYPH = {                                       // 记分板六维表头
  kda: 'M6 1.2 7.3 4.7 10.8 6 7.3 7.3 6 10.8 4.7 7.3 1.2 6 4.7 4.7Z',                          // 星
  dmg: 'M7.2 1.2 2.8 6.6h3l-1 4.2 4.4-5.4h-3Z',                                                // 闪电（针形只留给针头，Amendment 7 / gate U2 第 3 条）
  tank: 'M6 1.4 10 3v3.1c0 2.4-1.8 4-4 4.8C3.8 10.1 2 8.5 2 6.1V3Z',                            // 盾
  farm: 'M3 1.8h6M3 10.2h6M4.2 1.8v8.4M7.8 1.8v8.4M4.2 4.4h3.6M4.2 6h3.6M4.2 7.6h3.6',          // 线轴
  cc: 'M3 9C1.4 5.6 4.6 1.4 8 3.2c2.6 1.4 1.2 6-2 5-1.8-.6-1.4-3 .4-3',                         // 线圈
  vision: 'M6 1v1.4M4 2.4h4l1 2v3.4l-1 2H4l-1-2V4.4ZM5 6h2',                                    // 提灯
  survive: 'M3 1.4h6M3 10.6h6M3.6 1.4c0 3 4.8 3 4.8 4.6S3.6 7.6 3.6 10.6M8.4 1.4c0 3-4.8 3-4.8 4.6s4.8 1.6 4.8 4.6',   // 沙漏
  support: 'M4.4 3.6a2 2 0 1 1 0 4M7.6 4.4a2 2 0 1 0 0 4M1.6 6h2.8M7.6 6.4h2.8',                // 两个相扣的线环（R210 支援）
  map: 'M1.6 2.8 4.4 1.8 7.6 3 10.4 2v7.2L7.6 10.2 4.4 9 1.6 10ZM4.4 1.8V9M7.6 3v7.2',          // 折叠地图（R210 地图控制）
};
const EV_GLYPH = {                                         // 走势图事件道（[d, 实心?]）
  drake: ['M6 1.6c2.4 3 3.4 4.9 3.4 6.4a3.4 3.4 0 0 1-6.8 0c0-1.5 1-3.4 3.4-6.4Z', 1],
  elder: ['M6 1.6c2.4 3 3.4 4.9 3.4 6.4a3.4 3.4 0 0 1-6.8 0c0-1.5 1-3.4 3.4-6.4ZM6 7.2v1.6', 0],
  baron: ['M6 1.4 10.4 4v4L6 10.6 1.6 8V4Z', 1],
  herald: ['M6 1.4 10.4 4v4L6 10.6 1.6 8V4Z', 0],
  tower: ['M2.8 10.6h6.4M4 10.6V4.2h4v6.4M3.4 4.2V2h1.2v1h1v-1h.8v1h1V2h1.2v2.2', 0],
  inhib: ['M6 1.4 10.2 6 6 10.6 1.8 6Z', 0],
  ace: ['M2.6 2.2c2.6 2.4 2.6 5.2 0 7.6M9.4 2.2c-2.6 2.4-2.6 5.2 0 7.6', 0],                   // "收口"
  horde: ['M3 7.4a1.3 1.3 0 1 0 0 .01ZM6 4.4a1.3 1.3 0 1 0 0 .01ZM9 7.4a1.3 1.3 0 1 0 0 .01Z', 1],
};
function glyph(d, solid, cls) {
  const s = sv('svg', {viewBox: '0 0 12 12', width: 12, height: 12, 'aria-hidden': 'true', focusable: 'false', class: cls || 'rc-g'});
  sv('path', solid ? {d, fill: 'currentColor'} : {d, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3, 'stroke-linecap': 'round', 'stroke-linejoin': 'round'}, s);
  return s;
}
// 王冠（Amendment 7 / gate U2 第 3 条第 4 项）：胜方 MVP = --gold 实冠；败方最佳 = --silver 描边冠（tooltip "败方最佳"，不写 ACE）
function crown(kind = 'mvp') {
  const lab = tr(kind === 'mvp' ? 'rc_mvp' : 'rc_mvp_lose');
  const s = sv('svg', {viewBox: '0 0 12 12', width: 12, height: 12, class: 'rc-crown ' + kind, role: 'img', 'aria-label': lab});
  sv('title', {}, s).textContent = lab;
  sv('path', {d: 'M1.6 9.6V4l2.6 2.6L6 2.2l1.8 4.4L10.4 4v5.6Z', class: 'cr'}, s);
  return s;
}
// 针形针头（Amendment 7 / gate U2 第 3 条；分镜 gwen32.needle_head）：全应用唯一的"针头"字形。
// 原点 = 针尾（线从针眼出来的地方），针尖朝 +x，长 11：--silver 针身、长针眼（--bg-deep）、针尖一粒 --mist。
function needleHead(parent, x, y, s = 1, ang = 0) {
  const g = sv('g', {class: 'rc-needle', transform: `translate(${(+x).toFixed(1)} ${(+y).toFixed(1)}) rotate(${ang}) scale(${s})`}, parent);
  // U7（gate U2 N3）：1x 下针眼 ≥ 2px（ry 1.25 → 2.5px；party 进度 .8 倍时 2px），针身尾部相应加粗到 3.8，读得出"针"而不是白色短横
  sv('path', {d: 'M1.7 -1.9 7.2 -1.25 11 0 7.2 1.25 1.7 1.9Q0 1.9 0 0Q0 -1.9 1.7 -1.9Z', class: 'nb'}, g);
  sv('ellipse', {cx: 3.3, cy: 0, rx: 1.8, ry: 1.25, class: 'ne'}, g);
  sv('circle', {cx: 10.1, cy: 0, r: .95, class: 'nt'}, g);
  return g;
}
const moveNeedle = (g, x, y, s = 1) => g.setAttribute('transform', `translate(${(+x).toFixed(1)} ${(+y).toFixed(1)}) scale(${s})`);
// 两根针针尖相对（G.5：名人堂单挑）。U6（gate U2 N4）：r2 的浅 V 在 1x 下读成"一 ╲"，改为两根水平的针，针尖在中线相对、留 0.8 的缝，
// 针身从针尾 2.2 收到针尖，长针眼 ≥ 2px（--bg-deep），针眼里各引出一小段线（--silver-lo）——1x 下也读得出"针"。回顾页和名人堂单挑卡共用。
function duelGlyph(hgt = 14) {
  const s = sv('svg', {viewBox: '0 0 28 14', width: Math.round(hgt * 2), height: hgt, class: 'rc-duelg', 'aria-hidden': 'true', focusable: 'false'});
  const one = g => {
    // N4 r2：针身 3.8 单位高、针眼 rx1.5/ry1.15 → 12px 高时针眼 ≈ 2.6×2px，1x 仍读得出“针”而不是一根横杠
    sv('path', {d: 'M2.3 7.7Q1 8.6 1.2 10.1Q1.5 11.6 3.2 11.7', class: 'th'}, g);
    sv('path', {d: 'M3.1 5.1 10.6 5.9 13.6 7 10.6 8.1 3.1 8.9Q1.2 8.9 1.2 7Q1.2 5.1 3.1 5.1Z', class: 'nb'}, g);
    sv('ellipse', {cx: 3.5, cy: 7, rx: 1.5, ry: 1.15, class: 'ne'}, g);
    sv('circle', {cx: 12.4, cy: 7, r: .5, class: 'nt'}, g);
  };
  one(sv('g', {}, s)); one(sv('g', {transform: 'translate(28 0) scale(-1 1)'}, s));
  return s;
}
// 蕾丝（G.5 / Improver §2）：1px 直线头边 + 下垂的半圆扇贝（r 3，周期 8，扇贝之间留 2px），--lace；1x 不打孔，≥ 2x 才打孔
let LACE_N = 0;
function laceEdge(cls) {
  const s = sv('svg', {class: 'rc-lace' + (cls ? ' ' + cls : ''), height: 6, 'aria-hidden': 'true', focusable: 'false'});
  const id = 'rcl' + (++LACE_N);
  const p = sv('pattern', {id, width: 8, height: 6, patternUnits: 'userSpaceOnUse'}, sv('defs', {}, s));
  sv('path', {d: 'M1 .5A3 3 0 0 0 7 .5Z', class: 'rc-sc'}, p);
  sv('circle', {cx: 4, cy: 1.9, r: .7, class: 'hole'}, p);
  sv('rect', {x: 0, y: 0, width: '100%', height: 6, fill: `url(#${id})`}, s);
  sv('rect', {x: 0, y: 0, width: '100%', height: 1, class: 'rc-hd'}, s);
  return s;
}
// 蝴蝶结（G.5 R3：同一条缎带折出来；< 32px 用亮一档 --gwen / --gwen-lo；源 = 分镜 gwen32.bow）
function bow(s = .5) {
  const e = sv('svg', {viewBox: '-14 -10 28 25', width: Math.round(28 * s), height: Math.round(25 * s), class: 'rc-bow', 'aria-hidden': 'true', focusable: 'false'});
  const loop = m => { const g = sv('g', {transform: `scale(${m},1)`}, e);
    sv('path', {d: 'M0 0C-3 -7 -11 -9 -13 -4C-14.5 0 -10 4 0 0Z', class: 'f'}, g);
    sv('path', {d: 'M0 0C-4 -3 -8 -3.6 -10.5 -2.2C-8 .2 -4 1 0 0Z', class: 'b'}, g); };
  sv('path', {d: 'M-1.2 1.5-6 13-4.2 11.4-3.4 14.2 1 2.4Z', class: 'f'}, e);
  sv('path', {d: 'M1.2 1.5 5.4 12.6 3.4 11.2 2.2 13.8-.6 2.4Z', class: 'b o'}, e);
  loop(1); loop(-1);
  sv('rect', {x: -2.6, y: -3, width: 5.2, height: 5.6, rx: 1.8, class: 'f'}, e);
  return e;
}
// 两种称号两种形状（George 2026-12-21「蝴蝶结蓝色不好看，改掉」+ PM 组合方案）：
//   对局称号（每局按队内排名发、组排称号）= 平签 tag()：中性底 + 细描边，不分「我的」——组排称号属于整队，记分板上的已有「你」；
//   名人堂称号（能买能穿）= 燕尾缎带 ribbon()：--gwen 色系的面、燕尾剪口；档位靠描边（白银 --line-strong / 黄金 --gold / 棱彩底边一道棱彩膜）。
//   「我的」= 缎带面左侧一道 2px --gwen-hi 竖线（.rc-mk）；不再打蝴蝶结，不再缝平针虚线。o.h = 自定高度（组队战报 20px 小缎带）。
//   颜色全部走 token：墨白下 --gwen 是白金，格温 / 蓝白各随主题。
// v4（PM 批，George「不同称号不同设计」）：o.id = 名人堂称号 id → 交给 FAME.ribDeco 上这个称号自己的字形、颜色（tone，随主题重算）和档位剪裁。
function ribbon(text, o = {}) {
  const rh = o.h || (o.small ? 16 : 22);
  const e = h(o.button ? 'button' : 'span', 'rc-rib' + (o.small ? ' sm' : '') + (o.mine ? ' mine' : '') + (o.rarity ? ' r-' + o.rarity : ''));
  if (o.h) e.style.setProperty('--rh', rh + 'px');
  if (o.button) e.type = 'button';
  const f = h('span', 'f');
  f.append(h('span', 'tx', text));
  if (o.mine) e.append(h('i', 'rc-mk'));          // 竖线挂在 .rc-rib 上（和原来的蝴蝶结同一层），不放进 .f
  e.append(f);
  if (o.mine) e.append(h('span', 'sr-only', ' · ' + tr('rc_you')));   // 「我的」竖线只是视觉：读屏补一句「你」
  e.title = text;
  if (o.id && W.FAME && typeof FAME.ribDeco === 'function') FAME.ribDeco(e, o.id);
  return e;
}
// 对局称号的小图标：hof_icons 的刺绣字形（和「对局称号」成就页同一枚）；没有映射就不画
function tglyph(key, cls) {
  const nm = typeof HOF_ICON_NAMES !== 'undefined' && HOF_ICON_NAMES[key], g = nm && typeof HOF_GLYPHS !== 'undefined' && HOF_GLYPHS[nm];
  if (!g) return null;
  const s = sv('svg', {viewBox: '0 0 512 512', class: cls, 'aria-hidden': 'true', focusable: 'false'});
  sv('path', {d: g[1] || g[0], fill: 'currentColor', 'fill-rule': 'evenodd'}, s);
  return s;
}
function tag(text, o = {}) {
  const e = h(o.button ? 'button' : 'span', 'rc-tag' + (o.small ? ' sm' : ''));
  if (o.h) e.style.setProperty('--rh', o.h + 'px');
  if (o.button) e.type = 'button';
  const g = o.icon && tglyph(o.icon, 'rc-tg'); if (g) e.append(g);
  e.append(h('span', 'tx', text));
  e.title = text;
  return e;
}

// ---------------------------------------------------------------- posIcon(pos) → Element（Amendment 7 / gate U2 第 6 条：11px 文字标签，不再是 SVG）
const POS_KEY = {TOP: 'top', JUNGLE: 'jg', MIDDLE: 'mid', MID: 'mid', BOTTOM: 'bot', BOT: 'bot', UTILITY: 'sup', SUPPORT: 'sup'};
const POS_SHORT = {top: 'rc_pos_s_top', jg: 'rc_pos_s_jg', mid: 'rc_pos_s_mid', bot: 'rc_pos_s_bot', sup: 'rc_pos_s_sup'};   // 键名写全，i18n 测试才扫得到
const POS_LONG = {top: 'rc_pos_top', jg: 'rc_pos_jg', mid: 'rc_pos_mid', bot: 'rc_pos_bot', sup: 'rc_pos_sup'};
function posIcon(pos) {
  const k = POS_KEY[String(pos || '').toUpperCase()];
  const e = h('span', 'rc-pos');
  if (!k) { e.setAttribute('aria-hidden', 'true'); return e; }                             // 无位置：空
  e.textContent = tr(POS_SHORT[k]);
  e.title = tr(POS_LONG[k]); e.setAttribute('aria-label', e.title);
  return e;
}

// ---------------------------------------------------------------- sixCells(el, ranks, {size, n, nv})
function sixCells(el, ranks, o = {}) {
  const size = o.size || 18, n = o.n || 10, axes = o.axes || SIX;
  const box = h('span', 'rc-six'); box.style.setProperty('--cell', size + 'px'); box.style.setProperty('--ax-n', axes.length);
  box.setAttribute('role', 'list');
  for (const k of axes) {
    const r = +((ranks || {})[k]) || 0;
    const tier = !r ? 'na' : r === 1 ? 'r1' : r <= 3 ? 'r2' : r <= Math.max(3, n - 3) ? 'r4' : 'r8';   // 1 金底；2–3 --silver 1px 描边无底色；中段布面；末 3 名 --off 40%
    const c = h('span', 'c ' + tier, r ? String(r) : '–');
    c.setAttribute('role', 'listitem');
    c.title = tr('rc_rank', {axis: axisName(k, o.nv), r: r || '–', n});
    c.setAttribute('aria-label', c.title);
    box.append(c);
  }
  if (el) el.append(box);
  return box;
}

// ---------------------------------------------------------------- radar(svg, series, opts) → {setFocus, setCompare, draw, destroy}
// series = [{key, label, thread, color?, me?, values[n], norm[n], ranks[n]}]（color = 玩家色 "p1"…（v6.3）；没有 → 旧的线色序号；me = 线加粗、在最上层。
// （Amendment 7 / gate U1：`dash` 字段删除，数据线一律实线）
// opts = {interactive, size, nv, n, est:Set(key), fmtDelta, axes}；axes 默认六维旧记录，R210 记录传 game.axes（八边形）
function radar(svg, series, opts = {}) {
  const S = RADAR_STYLE, size = opts.size || 184, H = Math.round(size * .92);
  const R = size * .25, cx = size / 2, cy = H / 2 + 2;
  const SIX = opts.axes || AXES_LEGACY, NA = SIX.length, half = NA / 2;
  svg.setAttribute('viewBox', `0 0 ${size} ${H}`); svg.setAttribute('class', 'rc-radar'); svg.replaceChildren();
  svg.setAttribute('role', 'img');
  const ang = j => -Math.PI / 2 + j * 2 * Math.PI / NA;
  const anc = j => (j === 0 || j === half ? 'middle' : j < half ? 'start' : 'end');
  const pt = (r, j) => [cx + r * Math.cos(ang(j)), cy + r * Math.sin(ang(j))];
  const ptsOf = nv => nv.map((v, j) => pt(R * v, j));
  const P = a => a.map(([x, y]) => x.toFixed(1) + ',' + y.toFixed(1)).join(' ');
  const gridCol = `color-mix(in srgb,var(${S.tok.muted}) ${S.grid_alpha * 100}%,transparent)`;
  const g = sv('g', {class: 'grid'}, svg);
  for (const ring of S.rings) sv('polygon', {points: P(SIX.map((_, j) => pt(R * ring, j))), fill: 'none', stroke: gridCol, 'stroke-width': S.grid_w, 'stroke-dasharray': S.grid_dash.join(' ')}, g);
  for (let j = 0; j < NA; j++) { const [x, y] = pt(R, j); sv('line', {x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1), stroke: gridCol, 'stroke-width': S.spoke_w}, g); }
  // 轴标签（粉笔字）：轴名；单人时下面一行写原值 · 名次（第 1 名 --gold）
  const one = series.length === 1 ? series[0] : null;
  const labs = sv('g', {class: 'labs'}, svg);
  SIX.forEach((k, j) => {
    const [lx, ly] = pt(R + 14, j);
    const anchor = anc(j);
    const dy = j === 0 ? (one ? -14 : -4) : j === half ? 10 : (one ? -4 : 3);
    const tx = sv('text', {x: lx.toFixed(1), y: (ly + dy).toFixed(1), 'text-anchor': anchor, class: 'ax'}, labs);
    tx.textContent = axisName(k, opts.nv);
    if (one) {
      const r = (one.ranks || [])[j] || 0;
      const v = sv('text', {x: lx.toFixed(1), y: (ly + dy + 12).toFixed(1), 'text-anchor': anchor, class: 'val' + (r === 1 ? ' r1' : '')}, labs);
      v.textContent = `${sixValue(k, (one.values || [])[j], opts.nv, opts.est && opts.est.has(one.key), opts.rated)}${r ? ' #' + r : ''}`;
    }
  });
  const layer = sv('g', {class: 'series'}, svg);
  const items = new Map();
  const mine = s => (s.color ? !!s.me : s.thread === 0);
  const order = [...series].sort((a, b) => (mine(a) ? 1 : 0) - (mine(b) ? 1 : 0));   // 我的线在最上层
  for (const s of order) {
    const col = s.color ? pvar(s.color) : `var(${S.tok.threads[(s.thread || 0) % S.tok.threads.length]})`;
    const sw = S.stroke * (s.color && s.me && series.length > 1 ? 1.5 : 1);          // "我" = 更粗的线（不再靠格温蓝区分）
    const gg = sv('g', {class: 'sr', 'data-key': s.key}, layer);
    const pts = ptsOf(s.norm || []);
    const face = sv('polygon', {points: P(pts), fill: col, 'fill-opacity': S.fill_alpha, stroke: 'none', class: 'face'}, gg);
    const line = sv('polygon', {points: P(pts), fill: 'none', stroke: col, 'stroke-width': sw, 'stroke-linejoin': 'round', pathLength: 1, class: 'line'}, gg);
    const eyes = pts.map(([x, y], j) => {
      const e = sv('circle', {cx: x.toFixed(1), cy: y.toFixed(1), r: S.eye_r, fill: `var(${S.tok.bg_deep})`, stroke: col, 'stroke-width': S.eye_w, class: 'eye'}, gg);
      const rk = (s.ranks || [])[j];
      sv('title', {}, e).textContent = `${axisName(SIX[j], opts.nv)} · ${s.label} · ${rawValue(SIX[j], (s.values || [])[j], opts.nv, opts.est && opts.est.has(s.key), opts.rated)}`
        + (rk ? ' · ' + tr('rc_rank_short', {r: rk, n: opts.n || 10}) : '');
      if (opts.interactive) { e.setAttribute('tabindex', '-1'); }
      return e;
    });
    items.set(s.key, {g: gg, face, line, eyes, pts, s, sw});
  }
  svg.setAttribute('aria-label', one ? `${one.label} · ` + SIX.map((k, j) => `${axisName(k, opts.nv)} ${sixValue(k, (one.values || [])[j], opts.nv, opts.est && opts.est.has(one.key), opts.rated)}`).join(' · ')
    : series.map(s => s.label).join(' · '));
  const cmp = sv('g', {class: 'cmp'}, svg);
  const api = {
    setFocus(key) {                                         // 悬停名次表行 → 该人的线加粗、提到最上层
      for (const [k, it] of items) it.line.setAttribute('stroke-width', k === key ? Math.max(it.sw, S.stroke * 1.4) : it.sw);
      const it = key != null && items.get(key); if (it) layer.append(it.g);
    },
    setCompare(pair) {                                      // 两人对比：其余线降到 .15；每个轴一条短虚线"差值针脚"+ 差值
      cmp.replaceChildren();
      const on = pair && pair.length === 2 && items.get(pair[0]) && items.get(pair[1]);
      for (const [k, it] of items) it.g.style.opacity = on && !pair.includes(k) ? .15 : '';
      if (!on) return;
      const a = items.get(pair[0]), b = items.get(pair[1]);
      SIX.forEach((k, j) => {
        sv('line', {x1: a.pts[j][0].toFixed(1), y1: a.pts[j][1].toFixed(1), x2: b.pts[j][0].toFixed(1), y2: b.pts[j][1].toFixed(1),
          stroke: `var(${S.tok.text})`, 'stroke-width': 1, 'stroke-dasharray': '2 2', class: 'diff'}, cmp);
        const d = (+(a.s.values || [])[j] || 0) - (+(b.s.values || [])[j] || 0);
        const [lx, ly] = pt(R + 6, j);
        const tx = sv('text', {x: lx.toFixed(1), y: (ly + (j === 0 ? -26 : j === half ? 34 : 18)).toFixed(1), 'text-anchor': anc(j), class: 'dv'}, cmp);
        tx.textContent = opts.fmtDelta ? opts.fmtDelta(k, d) : (d > 0 ? '+' : d < 0 ? '−' : '') + (k === 'kda' ? Math.abs(d).toFixed(1) : fmt.num(Math.abs(d)));
      });
    },
    // 走线（E.9b §6 第二节拍：第一次展开时所有线同时走一圈；共享时钟上的 WAAPI，lite / off 不走）
    draw(dur = D('enter')) {
      if (lvl() !== 'full') return Promise.resolve();
      const anims = [];
      for (const it of items.values()) {
        it.line.setAttribute('stroke-dasharray', '1 1');
        anims.push(it.line.animate([{strokeDashoffset: 1}, {strokeDashoffset: 0}], {duration: dur, easing: EC('sew'), fill: 'backwards'}));
        anims.push(it.face.animate([{opacity: 0}, {opacity: 1}], {duration: D('fold'), delay: dur, easing: EC('out'), fill: 'backwards'}));
      }
      return Promise.all(anims.map(a => a.finished.catch(() => {}))).then(() => { for (const it of items.values()) it.line.removeAttribute('stroke-dasharray'); });
    },
    destroy() { svg.replaceChildren(); items.clear(); },
  };
  return api;
}

// ---------------------------------------------------------------- resultBar(el, game, {compact})
function resultBar(el, game, o = {}) {
  const bar = h('div', 'rc-res' + (o.compact ? ' compact' : '') + (game.win ? ' win' : ' lose'));
  const wl = h('b', 'wl', tr(game.win ? 'hof_win' : 'hof_lose'));
  const meta = h('span', 'meta');
  const mode = names.mode(game.mode);
  [mode, fmt.dur(game.len), dateOf(game.t)].filter(Boolean).forEach((x, i) => { if (i) meta.append(h('i', 'rc-dot', '·')); meta.append(h('span', null, x)); });
  const sc = Array.isArray(game.score) ? game.score : [(game.teams || [])[0]?.kills ?? 0, Math.max(0, ...(game.teams || []).slice(1).map(x => x.kills || 0))];
  const score = h('span', 'score');
  score.setAttribute('aria-label', tr('rc_score_aria', {a: sc[0], b: sc[1]}));
  score.append(h('i', 'tb us'), h('span', null, `${sc[0]} – ${sc[1]}`), h('i', 'tb them'));
  bar.append(wl, meta, score);
  if (el) el.append(bar);
  return bar;
}

// ---------------------------------------------------------------- teamCompare(el, game, {rows})
// Amendment 7 / gate U2 第 3 条第 2 项：每项一根拔河条（我方 --team-us 从左、敌方 --team-them 从右，在 a / (a + b) 处对接，
// 接口留 1px --bg-deep 缝口；a + b = 0 只画 --line 轨道）。只有击杀 / 经济 / 伤害画条；推塔 / 小龙 / 大龙 / 先锋合成一行小字。
const CMP_ROWS = ['kills', 'gold', 'dmg'];
const OBJ_ROWS = ['towers', 'drakes', 'barons', 'heralds'];
const CMP_KEY = {kills: 'rc_cmp_kills', gold: 'rc_cmp_gold', dmg: 'rc_cmp_dmg', towers: 'rc_cmp_towers', drakes: 'rc_cmp_drakes', barons: 'rc_cmp_barons', heralds: 'rc_cmp_heralds'};
function compareRows(game, rows = CMP_ROWS.concat(OBJ_ROWS)) {
  const T = game.teams || []; if (T.length !== 2) return [];
  const [a, b] = T, oa = (game.obj || {})[a.team], ob = (game.obj || {})[b.team];
  const dmg = t => (t.players || []).reduce((s, p) => s + (+p.dmg || 0), 0);
  const v = {
    kills: Array.isArray(game.score) ? game.score : [a.kills, b.kills],
    gold: a.gold != null && b.gold != null ? [a.gold, b.gold] : null,
    dmg: [dmg(a), dmg(b)],
  };
  for (const k of OBJ_ROWS) v[k] = oa && ob && oa[k] != null && ob[k] != null ? [oa[k], ob[k]] : null;   // 旧记录缺数据的项不显示
  return rows.filter(k => v[k]).map(k => ({k, us: +v[k][0] || 0, them: +v[k][1] || 0}));
}
function teamCompare(el, game, o = {}) {
  const want = o.rows || CMP_ROWS.concat(OBJ_ROWS);
  const all = compareRows(game, want);
  const rows = all.filter(r => CMP_ROWS.includes(r.k)), objs = all.filter(r => OBJ_ROWS.includes(r.k));
  if (!all.length) return null;
  const box = h('div', 'rc-cmp');
  box.setAttribute('role', 'table'); box.setAttribute('aria-label', tr('rc_cmp_title'));
  for (const r of rows) {
    const f = r.k === 'kills' ? String : fmt.big, tot = r.us + r.them;
    const row = h('div', 'cr'); row.setAttribute('role', 'row');
    const lab = h('span', 'l', tr(CMP_KEY[r.k]));
    const vu = h('span', 'v us' + (r.us > r.them ? ' lead' : ''), f(r.us)), vt = h('span', 'v them' + (r.them > r.us ? ' lead' : ''), f(r.them));
    const tw = h('span', 'tw' + (tot ? '' : ' empty'));
    if (tot) {
      const p = r.us / tot * 100;
      const iu = h('i', 'u'), it = h('i', 't');
      iu.style.width = `calc(${p.toFixed(2)}% - .5px)`; it.style.width = `calc(${(100 - p).toFixed(2)}% - .5px)`;
      tw.append(iu, it);
      tw.title = `${tr('rc_us')} ${(p).toFixed(0)}% · ${tr('rc_them')} ${(100 - p).toFixed(0)}%`;
    }
    tw.append(h('b', 'mid'));                                                                 // 50% 处一道粉笔刻度
    [lab, vu, tw, vt].forEach(c => c.setAttribute('role', 'cell'));
    row.append(lab, vu, tw, vt); box.append(row);
  }
  if (objs.length) {
    const ln = h('div', 'obj'); ln.setAttribute('role', 'row');
    const c = h('span', null); c.setAttribute('role', 'cell');
    objs.forEach((r, i) => {
      if (i) c.append(h('i', 'rc-dot', '·'));
      const it = h('span', 'o'); it.append(h('span', 'k', tr(CMP_KEY[r.k])), h('b', r.us > r.them ? 'lead' : '', String(r.us)), h('span', 'dash', '–'), h('b', r.them > r.us ? 'lead' : '', String(r.them)));
      c.append(it);
    });
    ln.append(c); box.append(ln);
  }
  if (el) el.append(box);
  return box;
}

// ---------------------------------------------------------------- trend(el, game) → {svg, draw, finish}
function trendModel(game) {
  const T = game.teams || []; if (T.length !== 2 || !Array.isArray(game.kill_tl) || !game.kill_tl.length) return null;
  const us = T[0].team, len = Math.max(60, +game.len || 0);
  let d = 0, hi = 0, lo = 0, hiT = 0, loT = 0;
  const steps = [[0, 0]];
  for (const [t, team] of [...game.kill_tl].sort((x, y) => x[0] - y[0])) {
    d += +team === +us ? 1 : -1; steps.push([Math.min(len, +t || 0), d]);
    if (d > hi) { hi = d; hiT = t; } if (d < lo) { lo = d; loT = t; }
  }
  return {steps, len, hi, lo, hiT, loT, end: d, us, events: (game.events || []).filter(e => EV_GLYPH[e[1]])};
}
// 纵轴：只覆盖真正到过的范围（Tester L8：全程未落后时下半区不留空），至少 3 格
function trendDomain(m) {
  let hi = Math.max(0, m.hi), lo = Math.min(0, m.lo);
  if (hi - lo < 3) { if (m.end < 0 || (hi === 0 && lo < 0)) lo = hi - 3; else hi = lo + 3; }
  return [lo, hi];
}
function stepPath(m, x, y) {
  let d = `M${x(0).toFixed(1)} ${y(0).toFixed(1)}`;
  for (let i = 1; i < m.steps.length; i++) d += `H${x(m.steps[i][0]).toFixed(1)}V${y(m.steps[i][1]).toFixed(1)}`;
  return d + `H${x(m.len).toFixed(1)}`;
}
// 0 线以上 --team-us、以下 --team-them（Amendment 7 / gate U2 第 3 条第 3 项）：同一条路径画两次，分别裁在 0 线上下
function twoTone(svg, defs, uid, d, area, Wd, y0, H, cls) {
  // 0 线上的那一段（持平）算我方色：上半裁到 y0 + 1，下半从 y0 + 1 开始
  sv('rect', {x: -20, y: -20, width: Wd + 40, height: y0 + 21}, sv('clipPath', {id: uid + 'a'}, defs));
  sv('rect', {x: -20, y: y0 + 1, width: Wd + 40, height: H + 20}, sv('clipPath', {id: uid + 'b'}, defs));
  const fill = sv('g', {class: 'fill'}, svg);
  if (area) { sv('path', {d: area, class: 'rc-fu', 'clip-path': `url(#${uid}a)`}, fill); sv('path', {d: area, class: 'rc-ft', 'clip-path': `url(#${uid}b)`}, fill); }
  const lu = sv('path', {d, class: cls + ' us', 'clip-path': `url(#${uid}a)`}, svg);
  const lt = sv('path', {d, class: cls + ' them', 'clip-path': `url(#${uid}b)`}, svg);
  return {fill, lines: [lu, lt]};
}
let UID = 0;
// 折页头里常驻的迷你走势（Amendment 7 / gate U2 第 3 条第 3 项；签名 ② 在默认态可见）：≤ 120×16 静态折线，终点停针
function miniTrend(game) {
  const m = trendModel(game); if (!m) return null;
  const Wd = 120, Hh = 16, PAD = 1, NW = 12;
  const [lo, hi] = trendDomain(m);
  const x = t => PAD + (Wd - PAD) * Math.min(1, t / m.len), y = d => PAD + (hi - d) / (hi - lo) * (Hh - 2 * PAD);
  const svg = sv('svg', {viewBox: `0 0 ${Wd + NW} ${Hh}`, width: Wd + NW, height: Hh, class: 'rc-mini', 'aria-hidden': 'true', focusable: 'false'});
  const uid = 'rcm' + (++UID), defs = sv('defs', {}, svg), y0 = y(0);
  sv('line', {x1: PAD, x2: Wd, y1: y0, y2: y0, class: 'zero'}, svg);
  const d = stepPath(m, x, y);
  twoTone(svg, defs, uid, d, d + `V${y0.toFixed(1)}H${x(0).toFixed(1)}Z`, Wd + NW, y0, Hh, 'ln');
  needleHead(svg, x(m.len), y(m.end), .95);
  return svg;
}
function trend(el, game) {
  const m = trendModel(game); if (!m) return null;
  const wrap = h('div', 'rc-trend');
  const Wd = Math.max(320, Math.round((el && el.clientWidth) || 800));
  const PL = 32, PR = 16, PT = 8, PH = 100, LANE = 14, XL = 16, Hh = PT + PH + 4 + LANE + XL;
  const x = t => PL + (Wd - PL - PR) * Math.min(1, t / m.len);
  const [lo, hi] = trendDomain(m), y = d => PT + (hi - d) / (hi - lo) * PH, y0 = y(0);
  const svg = sv('svg', {viewBox: `0 0 ${Wd} ${Hh}`, width: '100%', height: Hh, class: 'rc-tsvg', role: 'img'});
  svg.setAttribute('aria-label', tr('rc_trend_aria', {a: '+' + m.hi, at: fmt.clock(m.hiT), b: m.lo < 0 ? '−' + (-m.lo) : '0', bt: fmt.clock(m.loT)}));
  const uid = 'rct' + (++UID);
  const defs = sv('defs', {}, svg);
  // 刻度：每 5 分钟一条粉笔竖线 + 分钟数；0 线
  const grid = sv('g', {class: 'grid'}, svg);
  for (let mm = 5; mm * 60 < m.len; mm += 5) {
    sv('line', {x1: x(mm * 60), x2: x(mm * 60), y1: PT, y2: PT + PH, class: 'tick'}, grid);
    sv('text', {x: x(mm * 60), y: Hh - 3, 'text-anchor': 'middle', class: 'tl'}, grid).textContent = String(mm);
  }
  sv('line', {x1: PL, x2: Wd - PR, y1: y0, y2: y0, class: 'zero'}, grid);
  const yl = (v, txt) => { sv('text', {x: PL - 6, y: y(v) + 4, 'text-anchor': 'end', class: 'tl'}, grid).textContent = txt; };
  yl(0, '0'); if (hi > 0) yl(hi, '+' + hi); if (lo < 0) yl(lo, '−' + (-lo));
  // 阶梯折线（0 线以上 --team-us / 以下 --team-them，实线）+ 填充 10%
  const d = stepPath(m, x, y);
  const {fill, lines} = twoTone(svg, defs, uid, d, d + `V${y0.toFixed(1)}H${x(0).toFixed(1)}Z`, Wd, y0, Hh, 'ln');
  const endX = x(m.len), endY = y(m.end);
  const head = needleHead(svg, endX, endY, 1.1);                                              // 签名 ②：终点停着的针（针尾接线）
  // 事件道
  const lane = sv('g', {class: 'lane'}, svg);
  const ly = PT + PH + 4;
  for (const [t, kind, team] of m.events) {
    const side = +team === +m.us ? 'us' : 'them';
    const g = sv('g', {class: 'ev ' + side, transform: `translate(${(x(t) - 6).toFixed(1)} ${ly})`}, lane);
    const [pd, solid] = EV_GLYPH[kind];
    sv('rect', {x: -2, y: -1, width: 16, height: 14, fill: 'transparent'}, g);                 // 悬停热区
    sv('path', solid ? {d: pd, class: 'gs'} : {d: pd, class: 'go'}, g);
    sv('title', {}, g).textContent = tr('rc_ev_tip', {t: fmt.clock(t), side: tr(side === 'us' ? 'rc_us' : 'rc_them'), ev: tr(EV_KEY[kind])});
  }
  wrap.append(svg);
  if (el) el.append(wrap);
  // 走线：针领路（dashoffset），终点留下针；填充随后淡入。接共享时钟 MO.run（__moAdv 可逐帧推进），可打断（finish 直接跳终态）
  // Tester L9：--ease-out（起步就走），不再用 --ease-sew（前 160ms 针几乎不动，读成延迟）
  let done = true, resolve = null;
  const finish = () => { if (done) return; done = true; lines.forEach(l => { l.style.strokeDasharray = l.style.strokeDashoffset = ''; }); fill.style.opacity = '';
    moveNeedle(head, endX, endY, 1.1); if (resolve) { resolve(); resolve = null; } };
  const draw = (delay = 0) => new Promise(res => {
    if (lvl() !== 'full' || !(W.MO && W.MO.run && W.MO.now)) return res();
    const L = lines[0].getTotalLength(); if (!L) return res();
    resolve = res;
    const dur = D('seam'), fd = D('fold'), t0 = W.MO.now() + delay, ease = W.MO.E.out, eo = W.MO.E.out;
    done = false;
    lines.forEach(l => { l.style.strokeDasharray = `${L} ${L}`; l.style.strokeDashoffset = L; }); fill.style.opacity = 0;
    const p0 = lines[0].getPointAtLength(0); moveNeedle(head, p0.x, p0.y, 1.1);
    W.MO.run(vt => {
      if (done) return false;
      const k = Math.max(0, Math.min(1, (vt - t0) / dur)), e = ease(k);
      lines.forEach(l => { l.style.strokeDashoffset = L * (1 - e); });
      const p = lines[0].getPointAtLength(L * e); moveNeedle(head, p.x, p.y, 1.1);
      if (k >= 1) {
        const kf = Math.min(1, (vt - t0 - dur) / fd); fill.style.opacity = eo(Math.max(0, kf));
        if (kf >= 1) { finish(); return false; }
      }
    });
  });
  return {el: wrap, svg, draw, finish, running: () => !done, model: m};
}
const EV_KEY = {drake: 'rc_ev_drake', elder: 'rc_ev_elder', baron: 'rc_ev_baron', herald: 'rc_ev_herald', tower: 'rc_ev_tower', inhib: 'rc_ev_inhib', ace: 'rc_ev_ace', horde: 'rc_ev_horde'};

// ---------------------------------------------------------------- scoreboard(el, game, {highlight, cols})
const POS_ORDER = {TOP: 0, JUNGLE: 1, MIDDLE: 2, BOTTOM: 3, UTILITY: 4};
const COLS = ['pos', 'champ', 'player', 'kda', 'kp', 'dmg', 'taken', 'gold', 'cs', 'vis', 'six'];
const COL_KEY = {pos: 'rc_c_pos', champ: 'rc_c_champ', player: 'rc_c_player', kda: 'rc_c_kda', kp: 'rc_c_kp', dmg: 'rc_c_dmg', taken: 'rc_c_taken',
  gold: 'rc_c_gold', cs: 'rc_c_cs', vis: 'rc_c_vision', six: 'rc_c_six'};
const SPELL = {1: 'rc_sp_1', 3: 'rc_sp_3', 4: 'rc_sp_4', 6: 'rc_sp_6', 7: 'rc_sp_7', 11: 'rc_sp_11', 12: 'rc_sp_12', 13: 'rc_sp_13', 14: 'rc_sp_14', 21: 'rc_sp_21', 32: 'rc_sp_32'};
const MULTI = ['rc_m2', 'rc_m3', 'rc_m4', 'rc_m5'];
const hlSet = hl => new Set(hl == null ? [] : hl instanceof Set ? [...hl] : Array.isArray(hl) ? hl : [hl]);
const isHl = (p, hs) => hs.has(p.name) || (p.pid && hs.has(p.pid)) || (p.key && hs.has(p.key));
function displayOrder(list) {
  const all = list.length && list.every(p => p.pos && POS_ORDER[String(p.pos).toUpperCase()] != null);
  const idx = new Map(list.map((p, i) => [p, i]));
  return [...list].sort(all ? (a, b) => POS_ORDER[String(a.pos).toUpperCase()] - POS_ORDER[String(b.pos).toUpperCase()]
    : (a, b) => (+b.dmg || 0) - (+a.dmg || 0) || idx.get(a) - idx.get(b));                  // D.2：只改显示，不改下标
}
function avatar(p) {
  const a = h('span', 'rc-av' + (p.me ? ' me' : ''));
  a.append(h('span', 'ini', (p.name || '?').slice(0, 1).toUpperCase()));
  if (+p.cid > 0 && typeof document !== 'undefined') {
    const im = h('img'); im.alt = ''; im.decoding = 'async'; im.src = `/champ/${+p.cid}.png`;
    im.onload = () => a.classList.add('img'); im.onerror = () => im.remove(); a.append(im);
  }
  if (p.me) {                                                                                 // "我"的头像圈：--gwen 平针（G.1 形状信号 3）
    const r = sv('svg', {viewBox: '0 0 36 36', class: 'rc-ring', 'aria-hidden': 'true'}, a);
    sv('circle', {cx: 18, cy: 18, r: 17, fill: 'none'}, r);
  }
  if (p.level) { const lv = h('span', 'lv', String(p.level)); lv.title = tr('rc_level', {n: p.level}); a.append(lv); }
  return a;
}
// 隐藏称号的徽章。我还没发现的（names.hidden(id) == null）= "未拥有"粉笔裁片：state 'locked'、family null，
// 任何尺寸都不画纹章，tooltip 写"未发现的隐藏称号"（Tester M1 / Amendment 7 / gate U2 第 8 条：恢复旧版的锁态，防剧透）
function hiddenBadge(id, p, size = 20) {
  const info = names.hidden(id);
  const lab = info ? info.name : tr('rc_hidden_unknown');
  const o = info ? {rarity: info.rarity || 'gold', state: 'unlocked', hidden: true, family: id}
    : {rarity: 'gold', state: 'locked', hidden: false, family: null};
  let b;
  if (W.BADGE && W.BADGE.el) b = W.BADGE.el({...o, cat: 'a_special', size, owner: p.me ? 'me' : 'other'});
  else b = h('span', 'bdg-fallback');
  b.title = lab; b.setAttribute('aria-label', lab);
  b.classList.add(info ? 'rc-hid-known' : 'rc-hid-unknown');
  return {el: b, info, lab};
}
function hiddenBadges(p, max = 3) {
  const box = h('span', 'hids');
  const ids = p.hidden || [];
  ids.slice(0, max).forEach(id => box.append(hiddenBadge(id, p).el));
  if (ids.length > max) {
    const rest = ids.slice(max).map(id => { const i = names.hidden(id); return i ? i.name : tr('rc_hidden_unknown'); });
    const more = h('span', 'more', tr('rc_more', {n: ids.length - max}));
    more.title = rest.join(' · '); more.setAttribute('aria-label', more.title);           // Tester L7：+N 列出剩下的称号
    box.append(more);
  }
  return box;
}
function cell(cls, text) { const c = h('span', 'cl ' + cls, text); c.setAttribute('role', 'cell'); return c; }
function kv(k, v, title) { const d = h('div', 'kv'); d.append(h('span', 'k', k), h('span', 'v', v)); if (title) d.title = title; return d; }
function expandPanel(p, game, ctx) {
  const box = h('div', 'rc-x');
  const nv = noVision(game);
  const est = !!p.dead_est;
  // 左：单人雷达（series 1 条，不交互；线色 = 这个人的玩家色，和 Discord 雷达卡、走势图同一个色）
  const rs = sv('svg', {});
  const ax = axesOf(game);
  const pc = pcolors(game)[players(game).indexOf(p)];
  radar(rs, [{key: p.pid || p.key || p.name, label: p.name, thread: p.me ? 0 : 1, color: pc, me: !!p.me, values: ax.map(k => (p.six || {})[k] || 0),
    norm: norm(p, ctx.top, RADAR_STYLE.min_r, ax, +game.sv >= 3 ? 100 : 0), ranks: ax.map(k => (p.ranks || {})[k] || 0)}], {interactive: false, nv, n: ctx.n, rated: !!game.sv, axes: ax, est: new Set(est ? [p.pid || p.key || p.name] : [])});
  const rw = h('div', 'rr'); rw.append(rs); box.append(rw);
  // 右：3 列数据网格
  const grid = h('div', 'grid');
  const has = k => p[k] != null;
  if (has('magic') || has('phys') || has('true')) {
    const tot = Math.max(1, (+p.magic || 0) + (+p.phys || 0) + (+p.true || 0));
    const d = h('div', 'kv split wide');
    const st = h('span', 'stack');
    [['magic', 'm'], ['phys', 'p'], ['true', 't']].forEach(([k, c]) => { const i = h('i', c); i.style.width = ((+p[k] || 0) / tot * 100).toFixed(1) + '%'; st.append(i); });
    const lg = h('span', 'lg');
    [['magic', 'm', 'rc_x_magic'], ['phys', 'p', 'rc_x_phys'], ['true', 't', 'rc_x_true']].forEach(([k, c, key]) => {
      const s = h('span'); s.append(h('i', 'rc-sw ' + c), document.createTextNode(`${tr(key)} ${fmt.num(p[k])}`)); lg.append(s); });
    d.append(h('span', 'k', tr('rc_x_split')), st, lg); grid.append(d);
  }
  const nar = d => (d.classList.add('narrow-only'), d);                                      // 960 下表格隐藏的列移到这里
  grid.append(kv(tr('rc_c_dmg'), fmt.num(p.dmg)), nar(kv(tr('rc_x_taken'), fmt.num(p.taken))));
  if (has('heal_team') || has('heal')) grid.append(kv(tr('rc_x_heal'), fmt.num(has('heal_team') ? p.heal_team : p.heal)));
  if (has('shield')) grid.append(kv(tr('rc_x_shield'), fmt.num(p.shield)));
  if (has('cc')) grid.append(kv(tr('rc_x_cc'), tr('rc_sec', {n: fmt.num(p.cc)})));
  if (has('wards') || has('wkills')) grid.append(kv(tr('rc_x_wards'), `${fmt.num(p.wards)} / ${fmt.num(p.wkills)}`));
  if (has('vision') && !nv) grid.append(nar(kv(tr('rc_x_vision'), fmt.num(p.vision))));
  if (has('dead')) {
    const t1 = est ? tr('rc_est_tip') : null;
    grid.append(kv(tr('rc_x_dead'), (est ? '≈' : '') + fmt.clock(p.dead), t1));
    grid.append(kv(tr('rc_x_alive'), (est ? '≈' : '') + fmt.clock(Math.max(0, (+game.len || 0) - (+p.dead || 0))), t1));
  }
  if (has('crit')) grid.append(kv(tr('rc_x_crit'), fmt.num(p.crit)));
  if (has('turrets')) grid.append(kv(tr('rc_x_turrets'), fmt.num(p.turrets)));
  if (Array.isArray(p.multi)) {
    const txt = p.multi.map((n, i) => (n ? `${tr(MULTI[i])} ${n}` : '')).filter(Boolean).join(' · ') || tr('rc_x_none');
    grid.append(kv(tr('rc_x_multi'), txt));
  }
  if (Array.isArray(p.casts) && p.casts.length === 4) {
    const parts = ['Q', 'W', 'E', 'R'].map((k, i) => `${k} ${fmt.num(p.casts[i])}`);
    (p.summ || []).forEach(([id, n]) => { if (SPELL[id]) parts.push(`${tr(SPELL[id])} ${fmt.num(n)}`); });
    const d = kv(tr('rc_x_casts'), parts.join(' · ')); d.classList.add('wide'); grid.append(d);
  }
  box.append(grid);
  if ((p.hidden || []).length) {
    const hs = h('div', 'hl');
    hs.append(h('span', 'k', tr('rc_x_hidden')));
    p.hidden.forEach(id => {
      const row = h('div', 'hrow'), hb = hiddenBadge(id, p), info = hb.info;
      row.append(hb.el);
      const tx = h('span', 'tx'); tx.append(h('b', null, hb.lab));
      if (info && info.desc) tx.append(h('small', null, info.desc));
      row.append(tx); hs.append(row);
    });
    box.append(hs);
  }
  return box;
}
function scoreboard(el, game, o = {}) {
  const hs = hlSet(o.highlight), nv = noVision(game), all = players(game), arena = isArena(game);
  // 王冠（Tester M5 / Amendment 7 / gate U2 第 3 条第 4 项）：胜方 MVP 金冠、败方最佳银冠；斗魂竞技场只给我的小队 MVP（金）
  // 和 six.mvp_enemy（银，记录给了才有），全场最多两顶
  const mvpEnemy = arena && game.six && +game.six.mvp_enemy >= 0 ? all[+game.six.mvp_enemy] : null;
  const crownOf = (p, tm) => !p.mvp && p !== mvpEnemy ? null : arena ? (tm.mine && p.mvp ? 'mvp' : p === mvpEnemy ? 'lose' : null) : tm.win ? 'mvp' : 'lose';
  const ax = axesOf(game);
  const ctx = {top: sixTop(all, ax), n: all.length || 10, axes: ax};
  const hasCol = {kp: all.some(p => p.kp != null), vis: all.some(p => (nv ? p.dead : p.vision) != null)};   // 旧记录：整列都没有数据就不显示
  const cols = (o.cols || COLS).filter(c => COLS.includes(c) && hasCol[c] !== false);
  const box = h('div', 'rc-sb' + (nv ? ' nv' : ''));
  box.setAttribute('role', 'table'); box.setAttribute('aria-label', tr('rc_sb_title'));
  box.style.setProperty('--w-six', (ax.length * 18 + (ax.length - 1) * 2) + 'px');     // R210：八维名次格更宽
  box.style.setProperty('--cols', cols.map(c => `var(--w-${c})`).join(' '));
  box.style.setProperty('--cols-n', cols.filter(c => c !== 'taken' && c !== 'vis').map(c => `var(--w-${c})`).join(' '));
  const topDmg = Math.max(1, ...all.map(p => +p.dmg || 0));
  const head = h('div', 'rc-h'); head.setAttribute('role', 'row');
  for (const c of cols) {
    const hc = h('span', 'cl c-' + c); hc.setAttribute('role', 'columnheader');
    if (c === 'six') {
      // Tester M3：字形上方一行 11px"六维名次 / RANKS"，整块 tooltip = 图例（六个轴名 + "1 = 全场第一"）
      const six = h('span', 'six-h'), gl = h('span', 'rc-gls');
      six.append(h('span', 'cap', tr('rc_six_cap')), gl);
      gl.style.setProperty('--ax-n', ax.length);
      ax.forEach(k => { const key = k === 'vision' && nv ? 'survive' : k; const g = glyph(AXIS_GLYPH[key]); const w = h('span', 'gh'); w.title = axisName(k, nv); w.setAttribute('aria-label', w.title); w.append(g); gl.append(w); });
      six.title = tr('rc_six_legend', {axes: ax.map(k => axisName(k, nv)).join(' · '), n: ctx.n});
      hc.append(six);
    } else if (c !== 'pos' && c !== 'champ') hc.textContent = tr(c === 'vis' && nv ? 'rc_c_alive' : COL_KEY[c]);
    else hc.setAttribute('aria-label', tr(COL_KEY[c]));
    head.append(hc);
  }
  box.append(head);
  let open = null;
  (game.teams || []).forEach((tm, ti) => {
    const grp = h('div', 'rc-tg ' + (tm.mine ? 'us' : 'them')); grp.setAttribute('role', 'rowgroup');
    const th = h('div', 'rc-th'); th.setAttribute('role', 'row');
    const thc = h('span', 'cl'); thc.setAttribute('role', 'cell');
    const label = arena ? (tm.mine ? tr('rc_squad_me') : tr('rc_squad_n', {n: ti + 1})) : tr(tm.mine ? 'rc_team_us' : 'rc_team_them');
    thc.append(h('b', null, label), h('span', 'wl', tr(tm.win ? 'hof_win' : 'hof_lose')), h('span', 'k', tr('rc_team_k', {k: tm.kills ?? 0})));
    th.append(thc); grp.append(th);
    for (const p of displayOrder(tm.players || [])) {
      const r = h('div', 'rc-r' + (p.me ? ' me' : '') + (isHl(p, hs) ? ' hl' : ''));
      r.setAttribute('role', 'row'); r.tabIndex = 0; r.setAttribute('aria-expanded', 'false');
      const xid = 'rcx-' + Math.random().toString(36).slice(2, 9);
      r.setAttribute('aria-controls', xid);
      for (const c of cols) {
        if (c === 'pos') { const x = cell('c-pos'); x.append(posIcon(p.pos)); r.append(x); }
        else if (c === 'champ') { const x = cell('c-champ'); x.append(avatar(p)); r.append(x); }
        else if (c === 'player') {
          const x = cell('c-player');
          const top = h('span', 'nm'); const nb = h('b', 'name', p.name || '?'); nb.title = p.name || '';
          top.append(nb);
          if (p.me) top.append(h('span', 'you', tr('rc_you')));
          const ck = crownOf(p, tm); if (ck) top.append(crown(ck));
          if (p.party && !p.me) top.append(h('span', 'party', tr('rc_party')));
          if (isHl(p, hs)) { const hb = h('span', 'holder', tr('rc_holder')); top.append(hb); }   // Tester L2：说明为什么高亮
          const sub = h('span', 'sub');
          const tn = names.title(p.title);
          sub.append(h('span', 'ch', names.champ(p)));
          if (tn) sub.append(tag(tn, {small: true, icon: p.title}));                                              // 对局称号 = 平签（「你」已在名字旁）
          if ((p.hidden || []).length) sub.append(hiddenBadges(p));
          x.append(top, sub); r.append(x);
        } else if (c === 'kda') {
          const x = cell('c-kda num'); const ratio = (+p.k + +p.a) / Math.max(1, +p.d);
          x.append(h('span', null, `${p.k} / ${p.d} / ${p.a}`), h('small', ratio >= 5 ? 'hi' : '', tr('rc_kda_ratio', {v: ratio.toFixed(1)})));
          r.append(x);
        } else if (c === 'kp') r.append(cell('c-kp num', fmt.pct(p.kp)));
        else if (c === 'dmg') {
          const x = cell('c-dmg num');
          const share = p.share != null ? p.share : (tm.players || []).reduce((s, q) => s + (+q.dmg || 0), 0) ? (+p.dmg || 0) / (tm.players || []).reduce((s, q) => s + (+q.dmg || 0), 0) : 0;
          const bar = h('span', 'db'), wv = ((+p.dmg || 0) / topDmg * 100).toFixed(1) + '%';
          const i = h('i'); i.style.width = wv; bar.append(i);                                    // U7（gate U2 N1）：长度就是数据，我的条也是实心
          if (p.me) {                                                                             // 签名 ①：我的条 = 实心 --gwen，条中线压一道 --mist 平针
            const s = sv('svg', {class: 'rc-stitch', width: '100%', height: 6, 'aria-hidden': 'true', focusable: 'false'}, bar);
            sv('line', {x1: 1, x2: wv, y1: 3, y2: 3}, s);
            bar.classList.add('me');
          }
          x.append(h('span', 'v', fmt.big(p.dmg)), bar, h('small', null, fmt.pct(share)));
          r.append(x);
        } else if (c === 'taken') r.append(cell('c-taken num', fmt.big(p.taken)));
        else if (c === 'gold') r.append(cell('c-gold num', fmt.big(p.gold)));
        else if (c === 'cs') {
          const x = cell('c-cs num'); x.append(h('span', null, fmt.num(p.cs)));
          const cm = p.cs_min != null ? p.cs_min : game.len ? (+p.cs || 0) / (game.len / 60) : null;
          if (cm != null) x.append(h('small', null, tr('rc_cs_min', {v: (+cm).toFixed(1)})));
          r.append(x);
        } else if (c === 'vis') {
          if (nv) {
            const ok = p.dead != null && game.len;
            const x = cell('c-vis num', ok ? (p.dead_est ? '≈' : '') + fmt.clock(game.len - p.dead) : '—');
            if (ok && p.dead_est) x.title = tr('rc_est_tip');
            r.append(x);
          } else r.append(cell('c-vis num', p.vision != null ? fmt.num(p.vision) : '—'));
        } else if (c === 'six') { const x = cell('c-six'); if (p.ranks) sixCells(x, p.ranks, {n: ctx.n, nv, axes: ctx.axes}); r.append(x); }
      }
      const x = h('div', 'rc-xw'); x.id = xid; x.hidden = true; x.setAttribute('role', 'row');
      const toggle = () => {
        const on = r.getAttribute('aria-expanded') !== 'true';
        if (on && open && open.r !== r) open.close();                                           // 同时只展开一行
        r.setAttribute('aria-expanded', String(on)); x.hidden = !on;
        if (on) {
          if (!x.firstChild) { const c = h('div', 'cl'); c.setAttribute('role', 'cell'); c.append(expandPanel(p, game, ctx)); x.append(c); }
          fadeIn(x.firstChild);                                                                 // 直接占位 + 内容 opacity（不做高度动画）
          if (x.scrollIntoView) x.scrollIntoView({block: 'nearest', behavior: lvl() === 'full' ? 'smooth' : 'auto'});   // Tester L1
          open = {r, close: () => { r.setAttribute('aria-expanded', 'false'); x.hidden = true; }};
        } else if (open && open.r === r) open = null;
      };
      r.addEventListener('click', ev => { if (ev.target.closest('a,button')) return; toggle(); });
      r.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggle(); } });
      grp.append(r, x);
    }
    box.append(grp);
  });
  if (el) el.append(box);
  return box;
}

// ---------------------------------------------------------------- 页脚：组队称号 · 名人堂称号与单挑 · SS币结算（D.2 第 6 项）
const MKT = {dmg: 'bet_mkt_dmg', tank: 'bet_mkt_tank', both: 'bet_mkt_both'};
const listSep = () => (lang() === 'zh' || lang() === 'ja' ? '、' : ', ');                 // Tester L4：en 不用中文顿号
// SS币金额：14px 四孔币（C.7：< 20px 只画四孔）+ 带符号的数
function coinAmt(n, cls) {
  const s = h('span', 'amt num ' + (cls || (n > 0 ? 'pos' : n < 0 ? 'neg' : 'zero')));
  if (W.COIN && W.COIN.el) s.append(W.COIN.el(14));
  s.append(h('span', null, signed(n)));
  return s;
}
function footer(game) {
  const byPid = {}, mine = new Set(); players(game).forEach(p => { if (p.pid) { byPid[p.pid] = p.name; if (p.me) mine.add(p.pid); } });
  const pn = pid => byPid[pid] || '';
  const parts = [], sum = [];
  const pt = (game.party_titles || []).map(id => [id, names.party(id)]).filter(x => x[1]);
  if (pt.length) {
    const d = h('div', 'rc-fs'); d.append(h('span', 'k', tr('rc_party_titles')));
    const v = h('span', 'v');
    pt.forEach(([id, n]) => {                                                                // 组排称号属于整队 → 平签，不标「我的」
      if (typeof RECAP.onTitle === 'function') { const b = tag(n, {button: true, icon: id}); b.onclick = () => RECAP.onTitle(id); v.append(b); }
      else v.append(tag(n, {icon: id}));
    });
    d.append(v); parts.push(d); sum.push(tr('rc_sum_party', {n: pt.length}));
  }
  const fame = Object.entries(game.fame || {}).map(([pid, id]) => [pid, id, names.fame(id)]).filter(x => pn(x[0]) && x[2]);
  const duels = (game.duels || []).filter(x => x && names.fame(x.title));
  if (fame.length || duels.length) {
    const d = h('div', 'rc-fs'); d.append(h('span', 'k', tr('rc_fame')));
    const v = h('div', 'v col');
    const rib = (id, mineP) => ribbon(names.fame(id), {mine: mineP, rarity: names.fameRarity(id), id});
    fame.forEach(([pid, id]) => { const l = h('div', 'ln'); l.append(h('b', 'name', pn(pid)), rib(id, mine.has(pid))); v.append(l); });
    duels.forEach(du => {
      const l = h('div', 'ln duel'); l.append(duelGlyph(), h('span', 'muted', tr('rc_duel_word')));
      const inDuel = Object.keys(du.scores || {}).some(k => mine.has(k));
      if (du.void) { l.append(rib(du.title, inDuel), h('span', 'muted', tr('rc_duel_void2'))); v.append(l); return; }
      const loser = Object.keys(du.scores || {}).find(k => k !== du.winner);
      const wl = (du.lines || []).find(x => x.pid === du.winner);
      l.append(rib(du.title, inDuel), h('b', 'name', pn(du.winner)), h('span', 'muted', tr('rc_duel_beat')), h('b', 'name', pn(loser)));
      if (wl) l.append(coinAmt(wl.delta, wl.delta >= 0 ? 'pos' : 'neg'), h('small', null, tr('rc_fee', {n: wl.fee || 0})));
      v.append(l);
    });
    d.append(v); parts.push(d); sum.push(tr('rc_sum_fame', {n: fame.length + duels.length}));
  }
  const mk = ((game.bets || {}).markets || []).filter(m => (m.lines || []).length);
  if (mk.length) {
    const d = h('div', 'rc-fs'); d.append(h('span', 'k', tr('rc_bets')));
    const tb = h('div', 'v bets'); tb.setAttribute('role', 'table');
    mk.forEach(m => {
      const row = h('div', 'br'); row.setAttribute('role', 'row');
      const res = m.void ? tr('rc_bet_void') : m.refund ? tr('rc_bet_refund') : (m.winners || []).length ? tr('rc_bet_won', {w: m.winners.map(pn).filter(Boolean).join(listSep())}) : tr('rc_bet_nowin');
      const c1 = h('span', 'mk', tr(MKT[m.id] || 'rc_bets')), c2 = h('span', 'res', res), c3 = h('span', 'rc-who');
      (m.lines || []).forEach(x => { const s = h('span', 'p'); s.append(h('b', 'name', x.name || pn(x.pid)), coinAmt(x.delta)); c3.append(s); });
      [c1, c2, c3].forEach(c => c.setAttribute('role', 'cell'));
      row.append(c1, c2, c3); tb.append(row);
    });
    d.append(tb); parts.push(d); sum.push(tr('rc_sum_bets', {n: mk.length}));
  }
  return parts.length ? {parts, sum: sum.join(' · ')} : null;
}

// ---------------------------------------------------------------- 折页（用户反馈：概要常开，细节折叠且默认收起；同 E.9b §3a）
const OPEN = new Set();                                    // 本次运行内记住哪些折页开着（跨局保持）
// 折页开关（Amendment 7 / gate U2 第 4 条；Tester M4）：别针作废（别针只表示欠款）。右端一个"展开 / 收起"布标 + 12px chevron
// （--silver-lo，展开时转 180°，--d-fast），整行可点；hover 时布标描边变亮、摘要加下划线。
function fold(key, title, summary, build, onFirst, extra, store = OPEN) {   // U7：title 可以是元素；store = {has, add, delete}（战报用 localStorage）
  const box = h('section', 'rc-fold rc-fold-' + String(key).replace(/[^a-z0-9_-]/gi, '_'));
  const id = 'rcf-' + key + '-' + Math.random().toString(36).slice(2, 7);
  const btn = h('button', 'fh'); btn.type = 'button'; btn.setAttribute('aria-controls', id);
  const chev = sv('svg', {viewBox: '0 0 12 12', width: 12, height: 12, class: 'chev', 'aria-hidden': 'true', focusable: 'false'});
  sv('path', {d: 'M2.5 4.5 6 8l3.5-3.5'}, chev);
  const tg = h('span', 'tg'); const tgt = h('span', 'tgt'); tg.append(tgt, chev);
  const tt = h('span', 't'); if (title && title.nodeType) tt.append(title); else tt.textContent = title; btn.append(tt);
  if (extra) btn.append(extra);
  btn.append(h('span', 's', summary || ''), tg);
  const body = h('div', 'fb'); body.id = id;
  let built = false;
  const set = (on, animate) => {
    btn.setAttribute('aria-expanded', String(on)); body.hidden = !on;
    tgt.textContent = tr(on ? 'rc_collapse' : 'rc_expand');
    if (on) store.add(key); else store.delete(key);
    if (on && !built) { built = true; build(body); if (!(onFirst && onFirst(animate)) && animate) fadeIn(body); }
    else if (on && animate) fadeIn(body);
  };
  btn.onclick = () => set(btn.getAttribute('aria-expanded') !== 'true', true);
  box.append(btn, body);
  return {el: box, btn, body, set, open: () => store.has(key), isOpen: () => btn.getAttribute('aria-expanded') === 'true', setSummary: x => { btn.querySelector('.s').textContent = x || ''; }};
}
function fadeIn(node) {                                    // 展开内容：opacity --d-fold（lite 同样只有 opacity；off 瞬时）
  if (!node || lvl() === 'off' || !node.animate) return null;
  return node.animate([{opacity: 0}, {opacity: 1}], {duration: D('fold'), easing: EC('out'), fill: 'backwards'});
}

// ---------------------------------------------------------------- renderRecap(container, game, {highlight})：外部签名与行为不变（D.7）
let ACTIVE = null;                                         // 正在播放的进入动效 {id, anims, tr}
function finishActive() {
  if (!ACTIVE) return;
  const a = ACTIVE; ACTIVE = null;
  a.anims.forEach(x => { try { x.finish(); } catch (e) { /* 节点已移除 */ } });
  if (a.tr) a.tr.finish();
}
function renderRecap(container, game, opts = {}) {
  ensureCss();
  const id = game && (game.id ?? game.t);
  const again = !!ACTIVE && ACTIVE.id === id;              // 动画中再次渲染同一局（连点 / 切语言）：先跳终态，再静态渲染，不重播
  finishActive();
  container.replaceChildren();
  const root = h('div', 'rc'); container.append(root);
  if (!game || !Array.isArray(game.teams) || !game.teams.length) {
    // L6（gate U2）：空状态 = 粉笔虚线画的一块空记分布（粉笔虚线 = 空，G.5）+ 一行字；没有可做的下一步，所以不放按钮
    const e = h('div', 'rc-empty');
    e.innerHTML = '<svg viewBox="0 0 120 64" aria-hidden="true"><rect x="6" y="6" width="108" height="52" rx="8"/><path d="M20 24h34M20 36h52M20 48h24"/><circle cx="89" cy="32" r="9"/></svg>';
    e.append(h('p', null, tr('rc_empty')));
    root.append(e);
    return root;
  }
  // 结果区 = 一块 --surface-1 布（结果条 + 队伍对比），下摆是蕾丝（签名 ③；Amendment 7 / gate U2 第 3 条第 1 项）
  const cloth = h('div', 'rc-cloth'); root.append(cloth);
  const bar = resultBar(cloth, game);
  const cmp = isArena(game) ? null : teamCompare(cloth, game);
  const lace = laceEdge('rc-hem'); root.append(lace);
  // 走势（折页；默认收起，折页头常驻迷你走势 + 针 = 签名 ② 在默认态可见）
  let tr0 = null;
  const m = trendModel(game);
  if (m) {
    const f = fold('trend', tr('rc_trend'), m.lo < 0 ? tr('rc_trend_sum', {a: '+' + m.hi, at: fmt.clock(m.hiT), b: '−' + (-m.lo)}) : tr('rc_trend_sum_lead', {a: '+' + m.hi, at: fmt.clock(m.hiT)}),
      body => { tr0 = trend(body, game); },
      animate => { if (animate && tr0 && lvl() === 'full') { tr0.draw(0); return true; } return false; },                                        // 第一次展开才走线（E.9b §3a 同一做法）
      miniTrend(game));
    root.append(f.el);
    if (f.open()) f.set(true, false);
    else f.set(false);
  }
  scoreboard(root, game, {highlight: opts.highlight});
  const ft = footer(game);
  if (ft) {
    const f = fold('foot', tr('rc_foot'), ft.sum, body => ft.parts.forEach(p => body.append(p)));
    root.append(f.el); f.set(f.open(), false);
  }
  // 进入（分镜 §4）：0ms 结果条；60ms 对比条逐行（≤ 7 行，--stagger）；数值直接是终值；走势若开着 200ms 走线
  const L = lvl();
  if (L === 'off' || again) return root;
  const anims = [], waits = [];
  const lite = L === 'lite';
  const ani = (node, kf, o) => { if (node && node.animate) anims.push(node.animate(kf, {fill: 'backwards', ...o})); };
  if (lite) {
    ani(bar, [{opacity: 0}, {opacity: 1}], {duration: D('lite'), easing: EC('out')});
    ani(lace, [{opacity: 0}, {opacity: 1}], {duration: D('lite'), easing: EC('out')});
    if (cmp) ani(cmp, [{opacity: 0}, {opacity: 1}], {duration: D('lite'), easing: EC('out')});
  } else {
    ani(bar, [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}], {duration: D('base'), easing: EC('out')});
    ani(lace, [{opacity: 0}, {opacity: 1}], {duration: D('base'), easing: EC('out')});
    // 拔河条：两段从两端同时长到接缝（"两块布缝在一起"），逐行 --stagger；我方 origin left、敌方 origin right
    if (cmp) [...cmp.querySelectorAll('.cr')].forEach((row, i) =>
      row.querySelectorAll('.tw i').forEach(b => ani(b, [{transform: 'scaleX(0)'}, {transform: 'scaleX(1)'}],
        {duration: D('slow'), delay: D('anticip') + i * D('stagger'), easing: EC('out')})));   // 60ms = --d-anticip（分镜 §4 的偏移）
    if (tr0 && !tr0.running()) waits.push(tr0.draw(D('anticip') + D('fast')));            // 200ms = 60 + 140
  }
  const me = {id, anims, tr: tr0};
  ACTIVE = me;
  Promise.all(anims.map(a => a.finished.catch(() => {})).concat(waits)).then(() => { if (ACTIVE === me) ACTIVE = null; });
  return root;
}

// ---------------------------------------------------------------- 样式（只用 token；第一次渲染时注入一次）
let cssDone = false;
function ensureCss() {
  if (cssDone || typeof document === 'undefined') return; cssDone = true;
  const css = document.createElement('style'); css.id = 'recap-css';
  css.textContent = `
.rc{container:rc/inline-size;color:var(--text);font:var(--fs-md)/1.25 var(--sans);font-variant-numeric:tabular-nums;display:flex;flex-direction:column;gap:0}
.rc .num,.rc .v,.rc .score{font-variant-numeric:tabular-nums}
.rc .muted{color:var(--muted)}
.rc-empty{color:var(--muted);font:var(--fs-md) var(--chalk-font);padding:40px 0;text-align:center;display:flex;flex-direction:column;align-items:center;gap:12px}
.rc-empty svg{width:120px;height:64px;fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:4 3.2;stroke-linecap:round;opacity:.8}
.rc-empty p{margin:0}
/* 1 结果区 = 一块布（--surface-1，--r-lg 上圆角），下摆蕾丝 */
.rc-cloth{background:var(--surface-1);border-radius:var(--r-lg) var(--r-lg) 0 0;box-shadow:inset 0 1px 0 var(--line);padding:4px 16px 16px}
.rc-res{height:56px;display:flex;align-items:center;gap:16px}
.rc-res .wl{font-size:var(--fs-3xl);font-weight:var(--fw-semibold)}
.rc-res.win .wl{color:var(--ok)} .rc-res.lose .wl{color:var(--danger)}
.rc-res .meta{display:flex;align-items:center;gap:8px;color:var(--text-2);min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-res .meta .rc-dot,.rc .rc-dot{color:var(--muted);font-style:normal}
.rc-res .score{margin-left:auto;display:flex;align-items:center;gap:12px;font-size:var(--fs-4xl);font-weight:var(--fw-semibold);letter-spacing:0}
.rc-res .score .tb{width:3px;height:28px;display:block}
.rc-res .score .tb.us{background:var(--team-us)} .rc-res .score .tb.them{background:var(--team-them)}
.rc-res.compact{height:48px}.rc-res.compact .wl{font-size:var(--fs-xl)}.rc-res.compact .score{font-size:var(--fs-3xl)}.rc-res.compact .score .tb{height:22px}
/* 签名 ③：蕾丝下摆（1px 头边 + 下垂半圆扇贝 r3 / 周期 8 / 间隔 2；1x 不打孔，≥ 2x 打孔） */
.rc-lace{display:block;width:100%;height:6px;overflow:visible}
.rc-lace .rc-hd{fill:color-mix(in srgb,var(--lace) 80%,transparent)}
.rc-lace .rc-sc{fill:color-mix(in srgb,var(--lace) 30%,transparent);stroke:color-mix(in srgb,var(--lace) 75%,transparent);stroke-width:.8}
.rc-lace .hole{display:none;fill:var(--bg-deep)}
@media (min-resolution:2dppx){.rc-lace .hole{display:inline}}
.rc-hem{margin-bottom:16px}
/* 2 队伍对比：拔河条（行高 20、条高 6），右栏；左栏是物件小字 */
.rc-cmp{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,min(560px,60%));column-gap:32px;row-gap:4px;padding-top:4px}
.rc-cmp .cr{grid-column:2;display:grid;grid-template-columns:56px 56px minmax(0,1fr) 56px;align-items:center;height:20px;column-gap:8px}
.rc-cmp .l{font-size:var(--fs-xs);color:var(--muted)}
:lang(en) .rc-cmp .l,:lang(es) .rc-cmp .l{text-transform:uppercase;letter-spacing:.06em}
.rc-cmp .v{color:var(--text-2)} .rc-cmp .v.lead{color:var(--text)}
.rc-cmp .v.us{text-align:right} .rc-cmp .v.them{text-align:left}
.rc-cmp .tw{position:relative;height:6px;display:flex;justify-content:space-between;background:var(--bg-deep)}
.rc-cmp .tw.empty{background:var(--line)}
.rc-cmp .tw i{display:block;height:100%}
.rc-cmp .tw i.u{background:var(--team-us);transform-origin:left center}
.rc-cmp .tw i.t{background:var(--team-them);transform-origin:right center}
.rc-cmp .tw .mid{position:absolute;left:50%;top:-3px;width:1px;height:12px;margin-left:-.5px;background:color-mix(in srgb,var(--text) 35%,transparent)}
.rc-cmp .obj{grid-column:1;grid-row:1/span 3;align-self:start;padding-top:2px;color:var(--text-2);font-size:var(--fs-md);line-height:20px}
.rc-cmp .obj>span{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 8px}
.rc-cmp .obj .o{display:inline-flex;align-items:baseline;gap:4px;white-space:nowrap}
.rc-cmp .obj .k{font-size:var(--fs-xs);color:var(--muted)}
:lang(en) .rc-cmp .obj .k,:lang(es) .rc-cmp .obj .k{text-transform:uppercase;letter-spacing:.06em}
.rc-cmp .obj b{font-weight:var(--fw-regular);color:var(--text-2)} .rc-cmp .obj b.lead{color:var(--text)} .rc-cmp .obj .dash{color:var(--muted)}
/* 针形针头（全应用唯一的针头字形） */
.rc-needle .nb{fill:var(--silver);stroke:var(--silver-lo);stroke-width:.4}
.rc-needle .ne{fill:var(--bg-deep)} .rc-needle .nt{fill:var(--mist)}
/* 折页：整行可点，标题 14/600，迷你走势，右侧摘要，"展开 / 收起"布标 + chevron */
.rc-fold{border-top:1px solid var(--line)}
.rc-fold .fh{all:unset;box-sizing:border-box;width:100%;height:40px;display:flex;align-items:center;gap:16px;padding:0 8px;cursor:pointer;color:var(--text);
  transition:background-color var(--d-fast) var(--ease-out)}
.rc-fold .fh .t{font-size:var(--fs-lg);font-weight:var(--fw-semibold);flex:none}
.rc-fold .fh .s{color:var(--muted);font-size:var(--fs-md);margin-left:auto;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  text-decoration:underline transparent;text-underline-offset:3px;transition:text-decoration-color var(--d-fast) var(--ease-out)}
.rc-fold .fh .tg{flex:none;display:inline-flex;align-items:center;gap:4px;height:24px;padding:0 6px 0 8px;border:1px solid var(--line-strong);border-radius:var(--r-sm);
  font-size:var(--fs-xs);color:var(--text-2);transition:border-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out)}
:lang(en) .rc-fold .fh .tg,:lang(es) .rc-fold .fh .tg{text-transform:uppercase;letter-spacing:.06em}
.rc-fold .fh .chev{display:block;transition:transform var(--d-fast) var(--ease-out)}
.rc-fold .fh .chev path{fill:none;stroke:var(--silver-lo);stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round;transition:stroke var(--d-fast) var(--ease-out)}
.rc-fold .fh[aria-expanded=true] .chev{transform:rotate(180deg)}
@media (hover:hover) and (pointer:fine){
  .rc-fold .fh:hover{background:var(--surface-1)}
  .rc-fold .fh:hover .tg{border-color:var(--silver-lo);color:var(--text)}
  .rc-fold .fh:hover .chev path{stroke:var(--silver)}
  .rc-fold .fh:hover .s{text-decoration-color:var(--line-strong)}
}
.rc-fold .fh:active .tg{transform:scale(.97)}
.rc-fold .fh:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:-2px}
.rc-fold .fb{padding:4px 8px 24px}
.rc-mini{flex:none;display:block;overflow:visible;transition:opacity var(--d-fast) var(--ease-out)}
.rc-fold .fh[aria-expanded=true] .rc-mini{opacity:.4}  /* gate U2 N3：展开后迷你走势减弱，不和大图抢 */
.rc-mini .zero{stroke:var(--line-strong);stroke-width:1;stroke-dasharray:2 2}
.rc-mini .ln{fill:none;stroke-width:1.5;stroke-linejoin:round}
.rc-mini .ln.us,.rc-tsvg .ln.us{stroke:var(--team-us)} .rc-mini .ln.them,.rc-tsvg .ln.them{stroke:var(--team-them)}
.rc-mini .rc-fu,.rc-tsvg .rc-fu{fill:var(--team-us);fill-opacity:.10} .rc-mini .rc-ft,.rc-tsvg .rc-ft{fill:var(--team-them);fill-opacity:.10}
/* 3 走势图 */
.rc-trend{width:100%}
.rc-tsvg{display:block;overflow:visible}
.rc-tsvg .tick{stroke:var(--line-strong);stroke-width:1;stroke-dasharray:2 4}
.rc-tsvg .zero{stroke:var(--line-strong);stroke-width:1}
.rc-tsvg .tl{font-size:var(--fs-xs);fill:var(--muted);font-family:var(--sans)}
.rc-tsvg .ln{fill:none;stroke-width:1.5;stroke-linejoin:round}
.rc-tsvg .ev.us{color:var(--team-us)} .rc-tsvg .ev.them{color:var(--team-them)}
.rc-tsvg .ev .gs{fill:currentColor}.rc-tsvg .ev .go{fill:none;stroke:currentColor;stroke-width:1.3;stroke-linecap:round;stroke-linejoin:round}
.rc-tsvg .ev{cursor:default;transition:opacity var(--d-fast) var(--ease-out)}
.rc-tsvg .lane:hover .ev:not(:hover){opacity:.4}
/* 4 记分板：一张表；行高 44，行间 1px --line；无斑马纹、无卡片、无阴影 */
.rc-sb{--w-pos:28px;--w-champ:36px;--w-player:minmax(0,1fr);--w-kda:96px;--w-kp:48px;--w-dmg:132px;--w-taken:64px;--w-gold:64px;--w-cs:64px;--w-vis:48px;--w-six:118px;
  border-top:1px solid var(--line)}
.rc-sb.nv{--w-vis:56px}
.rc-sb .rc-h,.rc-sb .rc-r{display:grid;grid-template-columns:var(--cols);column-gap:8px;align-items:center;padding:0 8px}
.rc-sb .rc-h{height:36px;font-size:var(--fs-xs);color:var(--muted);border-bottom:1px solid var(--line)}
:lang(en) .rc-sb .rc-h,:lang(es) .rc-sb .rc-h{text-transform:uppercase;letter-spacing:.06em}
.rc-sb .rc-h .num,.rc-sb .rc-h .c-kda,.rc-sb .rc-h .c-kp,.rc-sb .rc-h .c-dmg,.rc-sb .rc-h .c-taken,.rc-sb .rc-h .c-gold,.rc-sb .rc-h .c-cs,.rc-sb .rc-h .c-vis{text-align:right}
.rc-sb .rc-h .c-dmg{display:block;text-align:left}
.rc-sb .six-h{display:inline-flex;flex-direction:column;align-items:center;gap:2px;color:var(--muted);cursor:help}
.rc-sb .six-h .cap{font-size:var(--fs-xs);line-height:13px;color:var(--text-2)}
.rc-sb .six-h .rc-gls{display:inline-grid;grid-template-columns:repeat(var(--ax-n,6),18px);gap:2px;justify-items:center}
.rc-sb .rc-th{height:32px;display:flex;align-items:center;padding:0 8px;gap:8px;font-size:var(--fs-xs);color:var(--muted);border-bottom:1px solid var(--line);margin-top:8px}
.rc-sb .rc-th .cl{display:flex;align-items:center;gap:8px;padding-left:8px;border-left:3px solid var(--team-them)}
.rc-sb .rc-tg.us .rc-th .cl{border-left-color:var(--team-us)}
.rc-sb .rc-th b{color:var(--text-2);font-weight:var(--fw-semibold);font-size:var(--fs-xs)}
:lang(en) .rc-sb .rc-th b,:lang(es) .rc-sb .rc-th b{text-transform:uppercase;letter-spacing:.06em}
.rc-sb .rc-r{height:44px;border-bottom:1px solid var(--line);cursor:pointer;position:relative;outline:none;
  transition:background-color var(--d-fast) var(--ease-out),box-shadow var(--d-fast) var(--ease-out)}
.rc-sb .rc-r.hl{background:var(--surface-2)}
@media (hover:hover) and (pointer:fine){.rc-sb .rc-r:hover{background:var(--surface-1)} .rc-sb .rc-r.hl:hover{box-shadow:inset 0 0 0 1px var(--line-strong)}}
.rc-sb .rc-r:active{background:var(--surface-2)}
.rc-sb .rc-r[aria-expanded=true]{background:var(--surface-1);border-bottom-color:transparent}
.rc-sb .rc-r.hl[aria-expanded=true]{background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line-strong)}
.rc-sb .rc-r:focus-visible{box-shadow:inset 0 0 0 2px var(--gwen-hi)}
.rc-sb .rc-r.me::before{content:"";position:absolute;left:0;top:6px;bottom:6px;width:3px;background:var(--lavender)}   /* "我"：--lavender 3px 标记条 */
.rc-sb .rc-r.me::after{content:"";position:absolute;left:8px;right:8px;bottom:3px;height:1.5px;pointer-events:none;
  background:repeating-linear-gradient(90deg,var(--gwen) 0 3px,transparent 3px 5.4px)}                       /* 签名 ①：这一行缝在表上（--gwen 平针 3 2.4） */
.rc-sb .cl{min-width:0}
.rc-sb .num{text-align:right;display:flex;flex-direction:column;align-items:flex-end;justify-content:center;gap:2px;color:var(--text)}
.rc-sb small{font-size:var(--fs-xs);color:var(--muted)} .rc-sb small.hi{color:var(--text-2)}
.rc-pos{display:block;font-size:var(--fs-xs);font-weight:var(--fw-semibold);line-height:14px;color:var(--muted);text-align:center;white-space:nowrap}
.rc-av{position:relative;width:32px;height:32px;border-radius:50%;display:grid;place-items:center;background:var(--surface-3);box-shadow:inset 0 0 0 1px var(--line-strong)}
.rc-av .ini{font-size:var(--fs-sm);font-weight:var(--fw-semibold);color:var(--text-2)}
.rc-av img{position:absolute;inset:0;width:100%;height:100%;border-radius:50%;object-fit:cover;opacity:0}
.rc-av.img img{opacity:1}.rc-av.img .ini{visibility:hidden}
.rc-av .rc-ring{position:absolute;inset:-2px;width:36px;height:36px;pointer-events:none}
.rc-av .rc-ring circle{stroke:var(--gwen);stroke-width:1.5;stroke-dasharray:3 2.4;fill:none}
.rc-av .lv{position:absolute;right:-4px;bottom:-3px;min-width:14px;height:12px;padding:0 2px;border-radius:3px;background:var(--bg-deep);color:var(--text-2);
  font-size:10px;line-height:12px;text-align:center;box-shadow:0 0 0 1px var(--line-strong)}
.rc-sb .c-player{display:flex;flex-direction:column;justify-content:center;gap:4px}
.rc-sb .nm{display:flex;align-items:center;gap:6px;min-width:0}
.rc-sb .nm .name{font-size:var(--fs-lg);font-weight:var(--fw-semibold);color:var(--text);min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-sb .rc-r.me .nm .name{color:var(--gwen-hi)}
.rc-sb .you{flex:none;font-size:10px;font-weight:var(--fw-semibold);line-height:14px;padding:0 7px 0 5px;background:var(--lavender);color:var(--bg-deep);
  clip-path:polygon(0 0,100% 0,calc(100% - 4px) 50%,100% 100%,0 100%)}                     /* "你"布标（燕尾剪口） */
.rc-sb .party,.rc-sb .holder{flex:none;font-size:10px;line-height:12px;padding:0 4px;border:1px solid var(--line-strong);border-radius:3px;color:var(--muted)}
.rc-sb .holder{border-color:var(--silver-lo);color:var(--text-2)}
.rc-crown{flex:none;display:block}
.rc-crown .cr{stroke-width:1.3;stroke-linejoin:round}
.rc-crown.mvp .cr{fill:var(--gold);stroke:var(--gold)}
.rc-crown.lose .cr{fill:none;stroke:var(--silver)}
.rc-sb .sub{display:flex;align-items:center;gap:8px;min-width:0;font-size:var(--fs-xs);color:var(--muted)}
.rc-sb .sub .ch{flex:none;max-width:40%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-sb .sub .rc-rib,.rc-sb .sub .rc-tag{min-width:0;flex:0 1 auto}
.rc-sb .hids{display:inline-flex;align-items:center;gap:2px;flex:none}
.rc-sb .hids .more{font-size:var(--fs-xs);color:var(--muted);margin-left:2px;cursor:help}
.rc-sb .c-dmg{display:grid;grid-template-columns:40px 64px 28px;column-gap:4px;align-items:center;text-align:right}
.rc-sb .c-dmg small{text-align:right}
.rc-sb .db{position:relative;height:6px;background:var(--line)}
.rc-sb .db i{display:block;height:100%;background:var(--team-them)}
.rc-sb .rc-tg.us .db i{background:var(--team-us)}
.rc-sb .db .rc-stitch{position:absolute;left:0;top:0;width:100%;height:6px;overflow:visible}
.rc-sb .db.me i{background:var(--gwen)}
.rc-sb .db .rc-stitch line{stroke:var(--mist);stroke-width:1;stroke-dasharray:3 2.4;stroke-opacity:.9}
.rc-six{display:inline-grid;grid-template-columns:repeat(var(--ax-n,6),var(--cell));gap:2px}
.rc-six .c{width:var(--cell);height:var(--cell);display:grid;place-items:center;font-size:10px;font-weight:var(--fw-semibold);color:var(--text-2);background:var(--surface-2)}
.rc-six .c.r1{background:var(--gold);color:var(--bg-deep)}
.rc-six .c.r2{background:none;box-shadow:inset 0 0 0 1px var(--silver);color:var(--text)}
.rc-six .c.r8{background:color-mix(in srgb,var(--off) 40%,transparent);color:var(--text-2)}
.rc-six .c.na{background:none;color:var(--muted)}
/* 名人堂称号 = 燕尾缎带（George 2026-12-21 改版：去蝴蝶结、去平针虚线、去蓝面；v4「不同称号不同设计」）。
   没有称号 id（夹具 / 粉笔）：面 = --gwen 20% 混进实底；档位描边：白银 --line-strong / 黄金 --gold / 棱彩 = 底边棱彩膜。
   有 id（FAME.ribDeco）：--tc = 这个称号自己的颜色（tone，和衣橱纹章同色、换主题重算）；左侧这个称号自己的字形；
   剪裁按档位 t-T3 黑铁平头剪角 · t-T2 铂金燕尾 · t-T1 钻石燕尾 + 内线 · t-T0 宗师再加棱彩膜；.cool（蓝色系）面只混 12% 且掺 45% 灰，描边 / 燕尾也压暗。
   「我的」= 面左侧一道 2px --gwen-hi 竖线（.rc-mk）。字永远 --text。 */
.rc-rib{--rh:22px;position:relative;isolation:isolate;display:inline-flex;align-items:flex-start;height:var(--rh);padding:0 10px 0 0;margin:0;border:0;background:none;
  font:var(--fs-xs)/1 var(--sans);color:var(--text);vertical-align:middle;flex:none;max-width:100%;box-sizing:border-box;letter-spacing:0;text-transform:none}
.rc-rib::before{content:"";position:absolute;z-index:-1;right:0;top:3px;bottom:0;width:18px;background:color-mix(in srgb,var(--gwen) 40%,var(--bg-deep));
  clip-path:polygon(0 0,100% 0,calc(100% - 5px) 50%,100% 100%,0 100%)}
.rc-rib .f{display:block;min-width:0;height:calc(var(--rh) - 3px);line-height:calc(var(--rh) - 5px);padding:0 8px;box-sizing:border-box;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  background:color-mix(in srgb,var(--gwen) 20%,var(--surface-1-solid));border:1px solid var(--line-strong);color:var(--text)}
/* .f 不要 position:relative（「我的」竖线挂在 .rc-rib 上）：.f 成为定位容器后，横幅播完的最后一帧和静态在卡角差 4–6/255（test_last_frame_equals_static_all_titles 抓到） */
.rc-rib .rc-gl{display:inline-block;vertical-align:middle;margin:-2px 4px 0 0;width:calc(var(--rh) - 9px);height:calc(var(--rh) - 9px);color:var(--tc,var(--gwen-hi))}
.rc-rib.sm{--rh:16px;padding-right:8px}.rc-rib.sm::before{width:14px;clip-path:polygon(0 0,100% 0,calc(100% - 4px) 50%,100% 100%,0 100%)}
.rc-rib.sm .f{padding:0 6px}.rc-rib.sm .rc-gl{width:10px;height:10px;margin-right:3px}
.rc-rib.mine .f{padding-left:12px}.rc-rib.sm.mine .f{padding-left:11px}
.rc-rib .rc-mk{position:absolute;z-index:1;left:4px;top:3px;height:calc(var(--rh) - 9px);width:2px;background:var(--gwen-hi)}
.rc-rib.sm .rc-mk{left:3px;top:2px;height:calc(var(--rh) - 7px)}
.rc-bow .f{fill:var(--gwen-hi);stroke:var(--bow);stroke-width:.7}.rc-bow .b{fill:var(--gwen)}.rc-bow .b.o{stroke:var(--bow);stroke-width:.7}   /* 只剩名人堂入口图标在用 */
.rc-rib.r-gold .f{border-color:color-mix(in srgb,var(--gold) 80%,transparent)}
/* 按稀有度的描边 / 棱彩膜只给没有称号 id 的缎带（夹具、旧调用）；有 id 的由下面的档位规则决定 */
.rc-rib[data-tone]:not(.t-T0) .f{background-image:none}
.rc-rib.r-prism .f{background-image:linear-gradient(90deg,var(--prism-1),var(--prism-2),var(--prism-3),var(--prism-4),var(--prism-5));
  background-size:100% 2px;background-position:0 100%;background-repeat:no-repeat}
.rc-rib.sm.r-prism .f{background-size:100% 1px}
/* 有称号 id：自己的颜色 + 档位剪裁（写在后面，压过上面按稀有度的描边） */
.rc-rib[data-tone] .f{background-color:color-mix(in srgb,var(--tc) 24%,var(--surface-1-solid));border-color:color-mix(in srgb,var(--tc) 55%,transparent)}
.rc-rib[data-tone]::before{background:color-mix(in srgb,var(--tc) 45%,var(--bg-deep))}
.rc-rib[data-tone].cool .f{background-color:color-mix(in srgb,color-mix(in srgb,var(--tc) 55%,var(--muted)) 12%,var(--surface-1-solid));border-color:color-mix(in srgb,var(--tc) 35%,transparent)}
.rc-rib[data-tone].cool::before{background:color-mix(in srgb,var(--tc) 28%,var(--bg-deep))}
.rc-rib[data-tone].t-T0::before{background:linear-gradient(180deg,var(--prism-1),var(--prism-2),var(--prism-3),var(--prism-4),var(--prism-5))}   /* 宗师燕尾 = 棱彩膜，蓝色系也不压 */
.rc-rib.t-T3{padding-right:0}.rc-rib.t-T3::before{display:none}
.rc-rib.t-T3 .f{clip-path:polygon(0 0,calc(100% - 6px) 0,100% 6px,100% 100%,0 100%)}
.rc-rib.sm.t-T3 .f{clip-path:polygon(0 0,calc(100% - 4px) 0,100% 4px,100% 100%,0 100%)}
/* 内线画在 .rc-rib::after 上，不用 outline：.f 上的负 outline-offset 会让横幅播完的最后一帧在卡角差 4/255（test_last_frame_equals_static_all_titles） */
.rc-rib.t-T1::after,.rc-rib.t-T0::after{content:"";position:absolute;z-index:1;left:2px;top:2px;right:12px;height:calc(var(--rh) - 7px);box-sizing:border-box;
  border:1px solid color-mix(in srgb,var(--tc,var(--gwen)) 40%,transparent);pointer-events:none}
.rc-rib.sm.t-T1::after,.rc-rib.sm.t-T0::after{display:none}   /* 16px 放不下内线（会压字）：小缎带的档位只靠燕尾 / 剪角 */
.rc-rib.t-T0 .f,.rc-rib[data-tone].t-T0 .f{background-image:linear-gradient(90deg,var(--prism-1),var(--prism-2),var(--prism-3),var(--prism-4),var(--prism-5));
  background-size:100% 2px;background-position:0 100%;background-repeat:no-repeat}
.rc-rib.t-T0::before{background:linear-gradient(180deg,var(--prism-1),var(--prism-2),var(--prism-3),var(--prism-4),var(--prism-5))}
button.rc-rib{cursor:pointer}
button.rc-rib .f{transition:border-color var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){button.rc-rib:hover .f{border-color:var(--gwen-hi)}}
button.rc-rib:active{transform:scale(.97)}
button.rc-rib:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
/* 对局称号 / 组排称号 = 平签：中性底 + 细描边，不分「我的」 */
.rc-tag{--rh:22px;display:inline-flex;align-items:center;height:var(--rh);padding:0 9px;margin:0;box-sizing:border-box;max-width:100%;min-width:0;flex:none;vertical-align:middle;
  font-size:var(--fs-xs);font-family:var(--sans);color:var(--text);background:var(--surface-2);border:1px solid var(--line-strong);border-radius:calc(var(--r-sm) - 3px);
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;letter-spacing:0;text-transform:none}
.rc-tag{gap:5px}.rc-tag .tx{min-width:0;overflow:hidden;text-overflow:ellipsis}
.rc-tag .rc-tg{flex:none;width:calc(var(--rh) - 9px);height:calc(var(--rh) - 9px);color:var(--text-2)}
.rc-tag.sm{--rh:16px;padding:0 6px;gap:3px}.rc-tag.sm .rc-tg{width:10px;height:10px}
button.rc-tag{cursor:pointer;transition:border-color var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){button.rc-tag:hover{border-color:var(--gwen-hi)}}
button.rc-tag:active{transform:scale(.97)}
button.rc-tag:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
/* 5 展开行：直接占位（不做高度动画），底纹样板纸 */
.rc-xw{border-bottom:1px solid var(--line);background:var(--surface-1)}
.rc-x{display:grid;grid-template-columns:184px 1fr;gap:16px;padding:12px 16px 16px;
  background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px),
    linear-gradient(color-mix(in srgb,var(--line) 50%,transparent) 1px,transparent 1px),linear-gradient(90deg,color-mix(in srgb,var(--line) 50%,transparent) 1px,transparent 1px);
  background-size:40px 40px,40px 40px,8px 8px,8px 8px}
.rc-x .rr{align-self:start}
.rc-radar{display:block;width:184px;height:auto;overflow:visible}
.rc-radar .ax{font:10px var(--chalk-font);fill:var(--muted)}
.rc-radar .val{font:10.5px var(--sans);fill:var(--text);font-variant-numeric:tabular-nums}
.rc-radar .val.r1{fill:var(--gold)}
.rc-radar .dv{font:10px var(--sans);fill:var(--text-2)}
.rc-radar .sr{transition:opacity var(--d-fast) var(--ease-out)}
.rc-x .grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px 16px;align-content:start}
.rc-x .kv{display:flex;flex-direction:column;gap:4px;min-width:0}
.rc-x .kv.wide{grid-column:1/-1}
.rc-x .kv .k,.rc-x .hl>.k{font-size:var(--fs-xs);color:var(--muted)}
:lang(en) .rc-x .kv .k,:lang(en) .rc-x .hl>.k{text-transform:uppercase;letter-spacing:.06em}
.rc-x .kv .v{font-size:var(--fs-md);color:var(--text)}
.rc-x .stack{display:flex;height:6px;background:var(--line)}
.rc-x .stack i,.rc-x .rc-sw{display:block;height:100%}
.rc-x .m{background:var(--cat-flow)} .rc-x .p{background:var(--cat-kill)} .rc-x .t{background:var(--text)}
.rc-x .lg{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:var(--fs-xs);color:var(--text-2)}
.rc-x .lg span{display:inline-flex;align-items:center;gap:4px}.rc-x .rc-sw{width:8px;height:8px}
.rc-x .hl{grid-column:1/-1;display:flex;flex-direction:column;gap:8px}
.rc-x .hrow{display:flex;align-items:center;gap:8px}
.rc-x .hrow .tx{display:flex;flex-direction:column;min-width:0}
.rc-x .hrow b{font-size:var(--fs-md);font-weight:var(--fw-semibold)}.rc-x .hrow small{font-size:var(--fs-xs);color:var(--muted)}
/* 6 页脚 */
.rc-fs{display:grid;grid-template-columns:144px 1fr;column-gap:16px;padding:8px 0;align-items:start}
.rc-fs+.rc-fs{border-top:1px solid var(--line)}
.rc-fs .k{font-size:var(--fs-xs);color:var(--muted);line-height:20px}
:lang(en) .rc-fs .k{text-transform:uppercase;letter-spacing:.06em}
.rc-fs .v{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;line-height:20px}
.rc-fs .v.col{flex-direction:column;align-items:flex-start}
.rc-fs .ln{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px}
.rc-fs .name{font-weight:var(--fw-semibold);color:var(--text)}
.rc-duelg{flex:none;display:block;overflow:visible}
.rc-duelg .nb{fill:var(--silver);stroke:var(--silver-lo);stroke-width:.35}.rc-duelg .ne{fill:var(--bg-deep)}.rc-duelg .nt{fill:var(--mist)}
.rc-duelg .th{fill:none;stroke:var(--silver-lo);stroke-width:.8;stroke-linecap:round}
.rc .amt{display:inline-flex;align-items:center;gap:4px}
.rc .amt .coin{display:inline-flex}
.rc-fs .bets{display:grid;grid-template-columns:auto auto 1fr;column-gap:16px;row-gap:4px}
.rc-fs .bets .br{display:contents}
.rc-fs .bets .mk{color:var(--text-2)}.rc-fs .bets .res{color:var(--muted)}
.rc-fs .bets .rc-who{display:flex;flex-wrap:wrap;gap:4px 16px}
.rc-fs .bets .p{display:inline-flex;align-items:center;gap:6px}
.rc .pos{color:var(--ok)} .rc .neg{color:var(--danger)} .rc .zero{color:var(--muted)}
.rc-fs small{color:var(--muted);font-size:var(--fs-xs)}
/* 960：隐藏"承伤""视野"列（移入展开面板）；1440 全显示；对比区窄时物件小字移到条下面 */
@container rc (max-width:999px){
  .rc-sb .rc-h,.rc-sb .rc-r{grid-template-columns:var(--cols-n)}
  .rc-sb .c-taken,.rc-sb .c-vis{display:none}
  .rc-cmp{grid-template-columns:minmax(0,1fr) minmax(0,62%);column-gap:24px}
}
@container rc (min-width:1000px){ .rc-x .kv.narrow-only{display:none} }
/* lite：只有 opacity，≤ --d-lite；off：瞬时（gate U1 条件 5：逐组件写） */
html[data-motion=lite] .rc-fold .fh,html[data-motion=lite] .rc-fold .fh .tg,html[data-motion=lite] .rc-fold .fh .s,html[data-motion=lite] .rc-sb .rc-r,
html[data-motion=lite] .rc-tsvg .ev,html[data-motion=lite] button.rc-rib .f,html[data-motion=lite] button.rc-tag{transition-duration:var(--d-lite)}
html[data-motion=lite] .rc-fold .fh .chev{transition:none}
html[data-motion=off] .rc-fold .fh,html[data-motion=off] .rc-fold .fh .tg,html[data-motion=off] .rc-fold .fh .s,html[data-motion=off] .rc-fold .fh .chev,
html[data-motion=off] .rc-fold .fh .chev path,html[data-motion=off] .rc-sb .rc-r,html[data-motion=off] .rc-tsvg .ev,
html[data-motion=off] .rc-radar .sr,html[data-motion=off] button.rc-rib .f,html[data-motion=off] button.rc-tag{transition:none}
`;
  document.head.append(css);
}

// 公开 API（D.7；Amendment 7 / gate U2 第 6 条：names / onTitle 两个钩子登记为公开 API；
// miniTrend / needleHead / ribbon / lace 供组队战报（E.9b，U7）复用同一个针头、缎带和蕾丝）
const RECAP = {fmt, disp, DISP, resultBar, teamCompare, trend, miniTrend, sixCells, posIcon, radar, scoreboard,
  needleHead, ribbon, tag, duelGlyph, bow, lace: laceEdge, hiddenBadge, ensureCss, RADAR_STYLE, SIX, AXES8, axesOf, norm, sixTop, sixValue, names, onTitle: null, renderRecap,
  // U7（E.9b §2）：组队战报复用的构件——折页、王冠、轴字形、事件字形、原值文字、轴名、带币的金额、头像；不在 debrief.js 里另写一份
  fold, fadeIn, pcolors, pvar, crown, axisGlyph: (k, nv) => glyph(AXIS_GLYPH[k === 'vision' && nv ? 'survive' : k]), evGlyph: k => (EV_GLYPH[k] ? glyph(EV_GLYPH[k][0], EV_GLYPH[k][1]) : null),
  rawValue, axisName, coinAmt, avatar, isArena, players, MKT};
W.RECAP = RECAP;   // ensureCss：构件单独用在别的页（U5 组排页的蕾丝 / 针头）时先注入样式
W.renderRecap = renderRecap;
}
