// 对局回顾（plan D.2 / D.5 / D.6 / D.7；分镜 §4；gate U1 条件 2–6）。
// 导出 window.RECAP = {fmt, resultBar, teamCompare, trend, sixCells, posIcon, radar, scoreboard, …}，
// 以及 window.renderRecap(container, game, {highlight})：回顾页 = 这些构件的组合；组队战报（E.9b，U7）直接复用构件。
// 规则：颜色、时长、缓动只走 token（:root 的 --*、MO.D、MO.EC / MO.E）；只动 transform / opacity / stroke-dashoffset；
// 无循环、无定时器轮询；动效接 motion.js 的共享时钟（MO.run）或 WAAPI（__moAdv 可冻结、逐帧推进）。
// 本文件加载时不碰 DOM（样式在第一次渲染时注入），所以 node 测试可以直接载入它取纯函数（norm / fmt / RADAR_STYLE）。
{
const W = typeof window !== 'undefined' ? window : globalThis;
const NS = 'http://www.w3.org/2000/svg';
const SIX = ['kda', 'dmg', 'tank', 'farm', 'cc', 'vision'];       // = postgame.SIX；6 轴从 12 点钟顺时针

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

// ---------------------------------------------------------------- fmt：全部数字（D.7；组队战报同一套 45.0k / 45,012 规则）
const fmt = {
  num: n => Math.round(+n || 0).toLocaleString('en-US'),                                   // 展开面板：45,012
  big: n => { n = +n || 0; const a = Math.abs(n); return a >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(Math.round(n)); },   // 表格：45.0k
  pct: x => (x == null || isNaN(+x) ? '—' : Math.round(+x * 100) + '%'),
  dur: s => { s = Math.max(0, Math.round(+s || 0)); const hh = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = String(s % 60).padStart(2, '0');
    return hh ? `${hh}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`; },
  clock: t => { t = Math.max(0, Math.floor(+t || 0)); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; },
};
const signed = n => (n > 0 ? '+' : n < 0 ? '−' : '') + fmt.num(Math.abs(n));
const dateOf = ts => (ts ? new Date(ts * 1000).toLocaleDateString({zh: 'zh-CN', en: 'en-US', es: 'es', ja: 'ja', ko: 'ko'}[lang()] || 'en-US') : '');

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
};

// ---------------------------------------------------------------- 六维：归一化（= postgame.six_norm）与原值文字（= radar._value_text）
function sixTop(list) { const top = {}; for (const k of SIX) top[k] = Math.max(0, ...list.map(p => +((p.six || {})[k]) || 0)); return top; }
function norm(p, top, minR = RADAR_STYLE.min_r) {
  return SIX.map(k => { const tp = +top[k] || 0; return tp <= 0 ? 0 : Math.max(minR, Math.min(1, (+((p.six || {})[k]) || 0) / tp)); });
}
// tooltip / 读屏用的原值（E.9b §3 #4："输出 · Sona酱 · 41,200 · 全场第 2 / 10"）
function rawValue(k, v, nv, est) {
  v = +v || 0;
  if (k === 'vision' && nv) return (est ? '≈' : '') + fmt.clock(v);
  return k === 'kda' ? v.toFixed(1) : fmt.num(v);
}
const axisName = (k, nv) => tr('six_' + (k === 'vision' && nv ? 'survive' : k));
function sixValue(k, v, nv, est) {
  v = +v || 0;
  if (k === 'vision' && nv) return (est ? '≈' : '') + fmt.clock(v);
  if (k === 'kda') return v.toFixed(1);
  if (k === 'dmg' || k === 'tank' || k === 'farm') return fmt.big(v);
  return String(Math.round(v));
}

// ---------------------------------------------------------------- 自绘字形（12px；不用 emoji、不用 Riot 图标）
const AXIS_GLYPH = {                                       // 记分板六维表头
  kda: 'M6 1.2 7.3 4.7 10.8 6 7.3 7.3 6 10.8 4.7 7.3 1.2 6 4.7 4.7Z',                          // 星
  dmg: 'M2.2 9.8 10 2M2.2 9.8l.9-2.6M10 2 8.2 2.6',                                             // 针（斜）
  tank: 'M6 1.4 10 3v3.1c0 2.4-1.8 4-4 4.8C3.8 10.1 2 8.5 2 6.1V3Z',                            // 盾
  farm: 'M3 1.8h6M3 10.2h6M4.2 1.8v8.4M7.8 1.8v8.4M4.2 4.4h3.6M4.2 6h3.6M4.2 7.6h3.6',          // 线轴
  cc: 'M3 9C1.4 5.6 4.6 1.4 8 3.2c2.6 1.4 1.2 6-2 5-1.8-.6-1.4-3 .4-3',                         // 线圈
  vision: 'M6 1v1.4M4 2.4h4l1 2v3.4l-1 2H4l-1-2V4.4ZM5 6h2',                                    // 提灯
  survive: 'M3 1.4h6M3 10.6h6M3.6 1.4c0 3 4.8 3 4.8 4.6S3.6 7.6 3.6 10.6M8.4 1.4c0 3-4.8 3-4.8 4.6s4.8 1.6 4.8 4.6',   // 沙漏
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
function crown() {                                         // MVP：12px 金线王冠（D.2；金色只给 MVP 与第 1 名）
  const s = sv('svg', {viewBox: '0 0 12 12', width: 12, height: 12, class: 'rc-crown', role: 'img', 'aria-label': 'MVP'});
  sv('path', {d: 'M1.6 9.6V4l2.6 2.6L6 2.2l1.8 4.4L10.4 4v5.6Z', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3, 'stroke-linejoin': 'round'}, s);
  return s;
}

// ---------------------------------------------------------------- posIcon(pos) → SVGElement（D.5：自绘，不得用 Riot 位置图标）
const LANES = {top: 'M3 11V3h8', mid: 'M3 11 11 3', bot: 'M3 11h8V3'};
function posIcon(pos) {
  const p = String(pos || '').toUpperCase();
  const on = {TOP: 'top', MIDDLE: 'mid', MID: 'mid', BOTTOM: 'bot', BOT: 'bot', UTILITY: 'bot', SUPPORT: 'bot'}[p] || '';
  const s = sv('svg', {viewBox: '0 0 14 14', width: 14, height: 14, class: 'rc-pos', 'aria-hidden': 'true', focusable: 'false'});
  if (!p || !(on || p === 'JUNGLE')) return s;                                             // 无位置：空
  s.setAttribute('role', 'img'); s.removeAttribute('aria-hidden');
  s.setAttribute('aria-label', tr({TOP: 'rc_pos_top', JUNGLE: 'rc_pos_jg', MIDDLE: 'rc_pos_mid', MID: 'rc_pos_mid', BOTTOM: 'rc_pos_bot', BOT: 'rc_pos_bot',
    UTILITY: 'rc_pos_sup', SUPPORT: 'rc_pos_sup'}[p]));
  sv('rect', {x: .75, y: .75, width: 12.5, height: 12.5, rx: 3, class: 'rc-pf'}, s);
  for (const k in LANES) sv('path', {d: LANES[k], class: k === on ? 'on' : 'off'}, s);
  if (p === 'JUNGLE') sv('path', {d: 'M7 4.6 9.4 7 7 9.4 4.6 7Z', class: 'on fill'}, s);
  if (p === 'UTILITY' || p === 'SUPPORT') sv('circle', {cx: 7, cy: 7, r: 1.6, class: 'on fill'}, s);   // 下路 + 小盾点
  return s;
}

// ---------------------------------------------------------------- sixCells(el, ranks, {size, n, nv})
function sixCells(el, ranks, o = {}) {
  const size = o.size || 18, n = o.n || 10;
  const box = h('span', 'rc-six'); box.style.setProperty('--cell', size + 'px');
  box.setAttribute('role', 'list');
  for (const k of SIX) {
    const r = +((ranks || {})[k]) || 0;
    const tier = !r ? 'na' : r === 1 ? 'r1' : r <= 3 ? 'r2' : r <= Math.max(3, n - 3) ? 'r4' : 'r8';   // 1 金底；2–3 金 35%；中段布面；末 3 名 --off 40%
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
// series = [{key, label, thread, values[6], norm[6], ranks[6]}]（Amendment 7 / gate U1：`dash` 字段删除，数据线一律实线）
// opts = {interactive, size, nv, n, est:Set(key), fmtDelta}
function radar(svg, series, opts = {}) {
  const S = RADAR_STYLE, size = opts.size || 184, H = Math.round(size * .92);
  const R = size * .25, cx = size / 2, cy = H / 2 + 2;
  svg.setAttribute('viewBox', `0 0 ${size} ${H}`); svg.setAttribute('class', 'rc-radar'); svg.replaceChildren();
  svg.setAttribute('role', 'img');
  const ang = j => -Math.PI / 2 + j * Math.PI / 3;
  const pt = (r, j) => [cx + r * Math.cos(ang(j)), cy + r * Math.sin(ang(j))];
  const ptsOf = nv => nv.map((v, j) => pt(R * v, j));
  const P = a => a.map(([x, y]) => x.toFixed(1) + ',' + y.toFixed(1)).join(' ');
  const gridCol = `color-mix(in srgb,var(${S.tok.muted}) ${S.grid_alpha * 100}%,transparent)`;
  const g = sv('g', {class: 'grid'}, svg);
  for (const ring of S.rings) sv('polygon', {points: P(SIX.map((_, j) => pt(R * ring, j))), fill: 'none', stroke: gridCol, 'stroke-width': S.grid_w, 'stroke-dasharray': S.grid_dash.join(' ')}, g);
  for (let j = 0; j < 6; j++) { const [x, y] = pt(R, j); sv('line', {x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1), stroke: gridCol, 'stroke-width': S.spoke_w}, g); }
  // 轴标签（粉笔字）：轴名；单人时下面一行写原值 · 名次（第 1 名 --gold）
  const one = series.length === 1 ? series[0] : null;
  const labs = sv('g', {class: 'labs'}, svg);
  SIX.forEach((k, j) => {
    const [lx, ly] = pt(R + 14, j);
    const anchor = j === 0 || j === 3 ? 'middle' : j < 3 ? 'start' : 'end';
    const dy = j === 0 ? (one ? -14 : -4) : j === 3 ? 10 : (one ? -4 : 3);
    const tx = sv('text', {x: lx.toFixed(1), y: (ly + dy).toFixed(1), 'text-anchor': anchor, class: 'ax'}, labs);
    tx.textContent = axisName(k, opts.nv);
    if (one) {
      const r = (one.ranks || [])[j] || 0;
      const v = sv('text', {x: lx.toFixed(1), y: (ly + dy + 12).toFixed(1), 'text-anchor': anchor, class: 'val' + (r === 1 ? ' r1' : '')}, labs);
      v.textContent = `${sixValue(k, (one.values || [])[j], opts.nv, opts.est && opts.est.has(one.key))}${r ? ' #' + r : ''}`;
    }
  });
  const layer = sv('g', {class: 'series'}, svg);
  const items = new Map();
  const order = [...series].sort((a, b) => (a.thread === 0 ? 1 : 0) - (b.thread === 0 ? 1 : 0));   // 我的线（--thread-me）在最上层
  for (const s of order) {
    const col = `var(${S.tok.threads[(s.thread || 0) % S.tok.threads.length]})`;
    const gg = sv('g', {class: 'sr', 'data-key': s.key}, layer);
    const pts = ptsOf(s.norm || []);
    const face = sv('polygon', {points: P(pts), fill: col, 'fill-opacity': S.fill_alpha, stroke: 'none', class: 'face'}, gg);
    const line = sv('polygon', {points: P(pts), fill: 'none', stroke: col, 'stroke-width': S.stroke, 'stroke-linejoin': 'round', pathLength: 1, class: 'line'}, gg);
    const eyes = pts.map(([x, y], j) => {
      const e = sv('circle', {cx: x.toFixed(1), cy: y.toFixed(1), r: S.eye_r, fill: `var(${S.tok.bg_deep})`, stroke: col, 'stroke-width': S.eye_w, class: 'eye'}, gg);
      const rk = (s.ranks || [])[j];
      sv('title', {}, e).textContent = `${axisName(SIX[j], opts.nv)} · ${s.label} · ${rawValue(SIX[j], (s.values || [])[j], opts.nv, opts.est && opts.est.has(s.key))}`
        + (rk ? ' · ' + tr('rc_rank_short', {r: rk, n: opts.n || 10}) : '');
      if (opts.interactive) { e.setAttribute('tabindex', '-1'); }
      return e;
    });
    items.set(s.key, {g: gg, face, line, eyes, pts, s});
  }
  svg.setAttribute('aria-label', one ? `${one.label} · ` + SIX.map((k, j) => `${axisName(k, opts.nv)} ${sixValue(k, (one.values || [])[j], opts.nv, opts.est && opts.est.has(one.key))}`).join(' · ')
    : series.map(s => s.label).join(' · '));
  const cmp = sv('g', {class: 'cmp'}, svg);
  const api = {
    setFocus(key) {                                         // 悬停名次表行 → 该人的线加粗、提到最上层
      for (const [k, it] of items) it.line.setAttribute('stroke-width', k === key ? S.stroke * 1.4 : S.stroke);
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
        const tx = sv('text', {x: lx.toFixed(1), y: (ly + (j === 0 ? -26 : j === 3 ? 34 : 18)).toFixed(1), 'text-anchor': j === 0 || j === 3 ? 'middle' : j < 3 ? 'start' : 'end', class: 'dv'}, cmp);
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
const CMP_ROWS = ['kills', 'gold', 'dmg', 'towers', 'drakes', 'barons', 'heralds'];
const CMP_KEY = {kills: 'rc_cmp_kills', gold: 'rc_cmp_gold', dmg: 'rc_cmp_dmg', towers: 'rc_cmp_towers', drakes: 'rc_cmp_drakes', barons: 'rc_cmp_barons', heralds: 'rc_cmp_heralds'};
function compareRows(game, rows = CMP_ROWS) {
  const T = game.teams || []; if (T.length !== 2) return [];
  const [a, b] = T, oa = (game.obj || {})[a.team], ob = (game.obj || {})[b.team];
  const dmg = t => (t.players || []).reduce((s, p) => s + (+p.dmg || 0), 0);
  const v = {
    kills: Array.isArray(game.score) ? game.score : [a.kills, b.kills],
    gold: a.gold != null && b.gold != null ? [a.gold, b.gold] : null,
    dmg: [dmg(a), dmg(b)],
  };
  for (const k of ['towers', 'drakes', 'barons', 'heralds']) v[k] = oa && ob && oa[k] != null && ob[k] != null ? [oa[k], ob[k]] : null;   // 旧记录缺数据的行不显示
  return rows.filter(k => v[k]).map(k => ({k, us: +v[k][0] || 0, them: +v[k][1] || 0}));
}
function teamCompare(el, game, o = {}) {
  const rows = compareRows(game, o.rows);
  const box = h('div', 'rc-cmp');
  box.setAttribute('role', 'table'); box.setAttribute('aria-label', tr('rc_cmp_title'));
  for (const r of rows) {
    const mx = Math.max(r.us, r.them, 1), f = r.k === 'kills' || r.k === 'towers' || r.k === 'drakes' || r.k === 'barons' || r.k === 'heralds' ? String : fmt.big;
    const row = h('div', 'cr'); row.setAttribute('role', 'row');
    const vu = h('span', 'v us' + (r.us > r.them ? ' lead' : ''), f(r.us)), vt = h('span', 'v them' + (r.them > r.us ? ' lead' : ''), f(r.them));
    const bu = h('span', 'b us'), bt = h('span', 'b them'), iu = h('i'), it = h('i');
    iu.style.width = (r.us / mx * 100).toFixed(1) + '%'; it.style.width = (r.them / mx * 100).toFixed(1) + '%';
    bu.append(iu); bt.append(it);
    const lab = h('span', 'l', tr(CMP_KEY[r.k]));
    [vu, bu, lab, bt, vt].forEach(c => c.setAttribute('role', 'cell'));
    row.append(vu, bu, lab, bt, vt); box.append(row);
  }
  if (el && rows.length) el.append(box);
  return rows.length ? box : null;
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
function trend(el, game) {
  const m = trendModel(game); if (!m) return null;
  const wrap = h('div', 'rc-trend');
  const Wd = Math.max(320, Math.round((el && el.clientWidth) || 800));
  const PL = 32, PR = 12, PT = 8, PH = 100, LANE = 14, XL = 16, Hh = PT + PH + 4 + LANE + XL;
  const x = t => PL + (Wd - PL - PR) * Math.min(1, t / m.len);
  const span = Math.max(3, m.hi, -m.lo), y0 = PT + PH / 2, y = d => y0 - d / span * (PH / 2);
  const svg = sv('svg', {viewBox: `0 0 ${Wd} ${Hh}`, width: '100%', height: Hh, class: 'rc-tsvg', role: 'img'});
  svg.setAttribute('aria-label', tr('rc_trend_aria', {a: '+' + m.hi, at: fmt.clock(m.hiT), b: m.lo < 0 ? '−' + (-m.lo) : '0', bt: fmt.clock(m.loT)}));
  const uid = 'rct' + Math.random().toString(36).slice(2, 8);
  const defs = sv('defs', {}, svg);
  sv('rect', {x: 0, y: 0, width: Wd, height: y0}, sv('clipPath', {id: uid + 'a'}, defs));
  sv('rect', {x: 0, y: y0, width: Wd, height: PH}, sv('clipPath', {id: uid + 'b'}, defs));
  // 刻度：每 5 分钟一条粉笔竖线 + 分钟数；0 线
  const grid = sv('g', {class: 'grid'}, svg);
  for (let mm = 5; mm * 60 < m.len; mm += 5) {
    sv('line', {x1: x(mm * 60), x2: x(mm * 60), y1: PT, y2: PT + PH, class: 'tick'}, grid);
    sv('text', {x: x(mm * 60), y: Hh - 3, 'text-anchor': 'middle', class: 'tl'}, grid).textContent = String(mm);
  }
  sv('line', {x1: PL, x2: Wd - PR, y1: y0, y2: y0, class: 'zero'}, grid);
  sv('text', {x: PL - 6, y: y(span) + 4, 'text-anchor': 'end', class: 'tl'}, grid).textContent = '+' + span;
  sv('text', {x: PL - 6, y: y0 + 4, 'text-anchor': 'end', class: 'tl'}, grid).textContent = '0';
  sv('text', {x: PL - 6, y: y(-span) + 4, 'text-anchor': 'end', class: 'tl'}, grid).textContent = '−' + span;
  // 阶梯折线 + 上下两色填充（我方 18% / 敌方 18%）
  let d = `M${x(0).toFixed(1)} ${y(0).toFixed(1)}`;
  for (let i = 1; i < m.steps.length; i++) d += `H${x(m.steps[i][0]).toFixed(1)}V${y(m.steps[i][1]).toFixed(1)}`;
  d += `H${x(m.len).toFixed(1)}`;
  const area = d + `V${y0}H${x(0).toFixed(1)}Z`;
  const fill = sv('g', {class: 'fill'}, svg);
  sv('path', {d: area, class: 'rc-fu', 'clip-path': `url(#${uid}a)`}, fill);
  sv('path', {d: area, class: 'rc-ft', 'clip-path': `url(#${uid}b)`}, fill);
  const line = sv('path', {d, class: 'ln'}, svg);
  const endX = x(m.len), endY = y(m.end);
  const head = sv('circle', {cx: endX.toFixed(1), cy: endY.toFixed(1), r: 3, class: 'head'}, svg);   // 签名 ②：终点停着的针头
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
  // 走线：针头领路（dashoffset），终点留下针头；填充随后淡入。接共享时钟 MO.run（__moAdv 可逐帧推进），可打断（finish 直接跳终态）
  let done = true;
  const finish = () => { if (done) return; done = true; line.style.strokeDasharray = line.style.strokeDashoffset = ''; fill.style.opacity = '';
    head.setAttribute('cx', endX.toFixed(1)); head.setAttribute('cy', endY.toFixed(1)); if (resolve) { resolve(); resolve = null; } };
  let resolve = null;
  const draw = (delay = 0) => new Promise(res => {
    if (lvl() !== 'full' || !(W.MO && W.MO.run && W.MO.now)) return res();
    const L = line.getTotalLength(); if (!L) return res();
    resolve = res;
    const dur = D('seam'), fd = D('fold'), t0 = W.MO.now() + delay, ease = W.MO.E.sew, eo = W.MO.E.out;
    done = false;
    line.style.strokeDasharray = `${L} ${L}`; line.style.strokeDashoffset = L; fill.style.opacity = 0;
    const p0 = line.getPointAtLength(0); head.setAttribute('cx', p0.x.toFixed(1)); head.setAttribute('cy', p0.y.toFixed(1));
    W.MO.run(vt => {
      if (done) return false;
      const k = Math.max(0, Math.min(1, (vt - t0) / dur)), e = ease(k);
      line.style.strokeDashoffset = L * (1 - e);
      const p = line.getPointAtLength(L * e); head.setAttribute('cx', p.x.toFixed(1)); head.setAttribute('cy', p.y.toFixed(1));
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
function hiddenBadges(p, max = 3) {
  const box = h('span', 'hids');
  const ids = p.hidden || [];
  ids.slice(0, max).forEach(id => {
    const info = names.hidden(id);
    const lab = info ? info.name : tr('rc_hidden_one');
    let b;
    if (W.BADGE && W.BADGE.el) b = W.BADGE.el({rarity: (info && info.rarity) || 'gold', state: 'unlocked', hidden: true, family: id, cat: 'a_special', size: 20, owner: p.me ? 'me' : 'other'});
    else b = h('span', 'bdg-fallback');
    b.title = lab; b.setAttribute('aria-label', lab);
    box.append(b);
  });
  if (ids.length > max) box.append(h('span', 'more', tr('rc_more', {n: ids.length - max})));
  return box;
}
function cell(cls, text) { const c = h('span', 'cl ' + cls, text); c.setAttribute('role', 'cell'); return c; }
function kv(k, v, title) { const d = h('div', 'kv'); d.append(h('span', 'k', k), h('span', 'v', v)); if (title) d.title = title; return d; }
function expandPanel(p, game, ctx) {
  const box = h('div', 'rc-x');
  const nv = noVision(game);
  const est = !!p.dead_est;
  // 左：单人雷达（series 1 条，不交互；我 = --thread-me，其他人 --thread-2）
  const rs = sv('svg', {});
  radar(rs, [{key: p.pid || p.key || p.name, label: p.name, thread: p.me ? 0 : 1, values: SIX.map(k => (p.six || {})[k] || 0),
    norm: norm(p, ctx.top), ranks: SIX.map(k => (p.ranks || {})[k] || 0)}], {interactive: false, nv, n: ctx.n, est: new Set(est ? [p.pid || p.key || p.name] : [])});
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
      const info = names.hidden(id); const row = h('div', 'hrow');
      if (W.BADGE && W.BADGE.el) row.append(W.BADGE.el({rarity: (info && info.rarity) || 'gold', state: 'unlocked', hidden: true, family: id, cat: 'a_special', size: 20, owner: p.me ? 'me' : 'other'}));
      const tx = h('span', 'tx'); tx.append(h('b', null, info ? info.name : tr('rc_hidden_one')));
      if (info && info.desc) tx.append(h('small', null, info.desc));
      row.append(tx); hs.append(row);
    });
    box.append(hs);
  }
  return box;
}
function scoreboard(el, game, o = {}) {
  const hs = hlSet(o.highlight), nv = noVision(game), all = players(game), arena = isArena(game);
  const ctx = {top: sixTop(all), n: all.length || 10};
  const hasCol = {kp: all.some(p => p.kp != null), vis: all.some(p => (nv ? p.dead : p.vision) != null)};   // 旧记录：整列都没有数据就不显示
  const cols = (o.cols || COLS).filter(c => COLS.includes(c) && hasCol[c] !== false);
  const box = h('div', 'rc-sb' + (nv ? ' nv' : ''));
  box.setAttribute('role', 'table'); box.setAttribute('aria-label', tr('rc_sb_title'));
  box.style.setProperty('--cols', cols.map(c => `var(--w-${c})`).join(' '));
  box.style.setProperty('--cols-n', cols.filter(c => c !== 'taken' && c !== 'vis').map(c => `var(--w-${c})`).join(' '));
  const topDmg = Math.max(1, ...all.map(p => +p.dmg || 0));
  const head = h('div', 'rc-h'); head.setAttribute('role', 'row');
  for (const c of cols) {
    const hc = h('span', 'cl c-' + c); hc.setAttribute('role', 'columnheader');
    if (c === 'six') {
      const six = h('span', 'six-h');
      SIX.forEach(k => { const key = k === 'vision' && nv ? 'survive' : k; const g = glyph(AXIS_GLYPH[key]); const w = h('span', 'gh'); w.title = axisName(k, nv); w.setAttribute('aria-label', w.title); w.append(g); six.append(w); });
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
          if (p.mvp) top.append(crown());
          if (p.party && !p.me) top.append(h('span', 'party', tr('rc_party')));
          const sub = h('span', 'sub');
          const tn = names.title(p.title);
          sub.append(h('span', 'ch', [p.champion, tn].filter(Boolean).join(' · ')));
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
          const bar = h('span', 'db'); const i = h('i'); i.style.width = ((+p.dmg || 0) / topDmg * 100).toFixed(1) + '%'; bar.append(i);
          if (p.me) {                                                                             // 签名 ①："我"那一行的对比条 --gwen 平针描边
            const s = sv('svg', {class: 'rc-stitch', viewBox: '0 0 70 12', width: 70, height: 12, 'aria-hidden': 'true'}, bar);
            sv('rect', {x: .75, y: .75, width: 68.5, height: 10.5}, s);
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
        } else if (c === 'six') { const x = cell('c-six'); if (p.ranks) sixCells(x, p.ranks, {n: ctx.n, nv}); r.append(x); }
      }
      const x = h('div', 'rc-xw'); x.id = xid; x.hidden = true; x.setAttribute('role', 'row');
      const toggle = () => {
        const on = r.getAttribute('aria-expanded') !== 'true';
        if (on && open && open.r !== r) open.close();                                           // 同时只展开一行
        r.setAttribute('aria-expanded', String(on)); x.hidden = !on;
        if (on) {
          if (!x.firstChild) { const c = h('div', 'cl'); c.setAttribute('role', 'cell'); c.append(expandPanel(p, game, ctx)); x.append(c); }
          fadeIn(x.firstChild);                                                                 // 直接占位 + 内容 opacity（不做高度动画）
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
function footer(game) {
  const byPid = {}; players(game).forEach(p => { if (p.pid) byPid[p.pid] = p.name; });
  const pn = pid => byPid[pid] || '';
  const parts = [], sum = [];
  const pt = (game.party_titles || []).map(id => [id, names.party(id)]).filter(x => x[1]);
  if (pt.length) {
    const d = h('div', 'rc-fs'); d.append(h('span', 'k', tr('rc_party_titles')));
    const v = h('span', 'v');
    pt.forEach(([id, n], i) => {
      if (i) v.append(h('i', 'rc-dot', '·'));
      if (typeof RECAP.onTitle === 'function') { const b = h('button', 'lnk', n); b.type = 'button'; b.onclick = () => RECAP.onTitle(id); v.append(b); }
      else v.append(h('span', null, n));
    });
    d.append(v); parts.push(d); sum.push(tr('rc_sum_party', {n: pt.length}));
  }
  const fame = Object.entries(game.fame || {}).map(([pid, id]) => [pn(pid), names.fame(id)]).filter(x => x[0] && x[1]);
  const duels = (game.duels || []).filter(x => x && names.fame(x.title));
  if (fame.length || duels.length) {
    const d = h('div', 'rc-fs'); d.append(h('span', 'k', tr('rc_fame')));
    const v = h('div', 'v col');
    fame.forEach(([who, tn]) => { const l = h('div', 'ln'); l.append(h('b', 'name', who), h('span', null, tr('rc_fame_line', {title: tn}))); v.append(l); });
    duels.forEach(du => {
      const l = h('div', 'ln'); const tn = names.fame(du.title);
      if (du.void) { l.append(h('span', null, tr('rc_duel_void', {title: tn}))); v.append(l); return; }
      const loser = Object.keys(du.scores || {}).find(k => k !== du.winner);
      const wl = (du.lines || []).find(x => x.pid === du.winner);
      l.append(h('span', null, tr('rc_duel', {title: tn})), h('b', 'name', pn(du.winner)), h('span', null, tr('rc_duel_beat')), h('b', 'name', pn(loser)));
      if (wl) l.append(h('span', 'num ' + (wl.delta >= 0 ? 'pos' : 'neg'), signed(wl.delta)), h('small', null, tr('rc_fee', {n: wl.fee || 0})));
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
      const res = m.void ? tr('rc_bet_void') : m.refund ? tr('rc_bet_refund') : (m.winners || []).length ? tr('rc_bet_won', {w: m.winners.map(pn).filter(Boolean).join('、')}) : tr('rc_bet_nowin');
      const c1 = h('span', 'mk', tr(MKT[m.id] || 'rc_bets')), c2 = h('span', 'res', res), c3 = h('span', 'rc-who');
      (m.lines || []).forEach(x => { const s = h('span', 'p'); s.append(h('b', 'name', x.name || pn(x.pid)), h('span', 'num ' + (x.delta > 0 ? 'pos' : x.delta < 0 ? 'neg' : 'zero'), signed(x.delta))); c3.append(s); });
      [c1, c2, c3].forEach(c => c.setAttribute('role', 'cell'));
      row.append(c1, c2, c3); tb.append(row);
    });
    d.append(tb); parts.push(d); sum.push(tr('rc_sum_bets', {n: mk.length}));
  }
  return parts.length ? {parts, sum: sum.join(' · ')} : null;
}

// ---------------------------------------------------------------- 折页（用户反馈：概要常开，细节折叠且默认收起；同 E.9b §3a）
const OPEN = new Set();                                    // 本次运行内记住哪些折页开着（跨局保持）
function fold(key, title, summary, build, onFirst) {
  const box = h('section', 'rc-fold');
  const id = 'rcf-' + key + '-' + Math.random().toString(36).slice(2, 7);
  const btn = h('button', 'fh'); btn.type = 'button'; btn.setAttribute('aria-controls', id);
  const pin = sv('svg', {viewBox: '0 0 12 12', width: 12, height: 12, class: 'pin', 'aria-hidden': 'true'});
  sv('path', {d: 'M6 4.4V11', class: 'shaft'}, pin); sv('circle', {cx: 6, cy: 3, r: 2.2}, pin);   // 珠头别针：收起时斜躺，展开时竖起
  btn.append(h('span', 't', title), h('span', 's', summary || ''), pin);
  const body = h('div', 'fb'); body.id = id;
  let built = false;
  const set = (on, animate) => {
    btn.setAttribute('aria-expanded', String(on)); body.hidden = !on;
    if (on) OPEN.add(key); else OPEN.delete(key);
    if (on && !built) { built = true; build(body); if (!(onFirst && onFirst(animate)) && animate) fadeIn(body); }
    else if (on && animate) fadeIn(body);
  };
  btn.onclick = () => set(btn.getAttribute('aria-expanded') !== 'true', true);
  box.append(btn, body);
  return {el: box, set, open: () => OPEN.has(key)};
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
    root.append(h('div', 'rc-empty', tr('rc_empty')));
    return root;
  }
  const bar = resultBar(root, game);
  const lace = h('div', 'rc-lace'); lace.setAttribute('aria-hidden', 'true'); root.append(lace);   // 签名 ③：结果条与对比区之间的蕾丝分隔
  const cmp = teamCompare(root, game);
  // 走势（折页）
  let tr0 = null;
  const m = trendModel(game);
  if (m) {
    const f = fold('trend', tr('rc_trend'), m.lo < 0 ? tr('rc_trend_sum', {a: '+' + m.hi, at: fmt.clock(m.hiT), b: '−' + (-m.lo)}) : tr('rc_trend_sum_lead', {a: '+' + m.hi, at: fmt.clock(m.hiT)}),
      body => { tr0 = trend(body, game); },
      animate => { if (animate && tr0 && lvl() === 'full') { tr0.draw(0); return true; } return false; });                                        // 第一次展开才走线（E.9b §3a 同一做法）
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
    if (cmp) [...cmp.children].slice(0, 7).forEach((row, i) =>
      row.querySelectorAll('.b i').forEach(b => ani(b, [{transform: 'scaleX(0)'}, {transform: 'scaleX(1)'}],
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
.rc{container:rc/inline-size;--team-us-a:color-mix(in srgb,var(--team-us) 70%,transparent);--team-them-a:color-mix(in srgb,var(--team-them) 70%,transparent);
  color:var(--text);font:13px/1.25 var(--sans);font-variant-numeric:tabular-nums;display:flex;flex-direction:column;gap:0}
.rc .num,.rc .v,.rc .score{font-variant-numeric:tabular-nums}
.rc-empty{color:var(--muted);font:13px var(--chalk-font);padding:40px 0;text-align:center}
/* 1 结果条（高 56） */
.rc-res{height:56px;display:flex;align-items:center;gap:16px;padding:0 8px}
.rc-res .wl{font-size:22px;font-weight:600}
.rc-res.win .wl{color:var(--ok)} .rc-res.lose .wl{color:var(--danger)}
.rc-res .meta{display:flex;align-items:center;gap:8px;color:var(--text-2);min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-res .meta .rc-dot,.rc .rc-dot{color:var(--muted);font-style:normal}
.rc-res .score{margin-left:auto;display:flex;align-items:center;gap:12px;font-size:28px;font-weight:600;letter-spacing:0}
.rc-res .score .tb{width:3px;height:28px;display:block}
.rc-res .score .tb.us{background:var(--team-us)} .rc-res .score .tb.them{background:var(--team-them)}
.rc-res.compact{height:48px}.rc-res.compact .wl{font-size:16px}.rc-res.compact .score{font-size:22px}.rc-res.compact .score .tb{height:22px}
/* 签名 ③：蕾丝头边（1px 直线 + 一侧扇贝，1x 不打孔） */
.rc-lace{height:6px;margin:0 8px 16px;background:var(--lace);opacity:.55;
  -webkit-mask:linear-gradient(#000 0 0) top/100% 1px no-repeat,radial-gradient(circle at 4px 1px,#000 2.4px,transparent 2.9px) 0 0/8px 6px repeat-x;
  mask:linear-gradient(#000 0 0) top/100% 1px no-repeat,radial-gradient(circle at 4px 1px,#000 2.4px,transparent 2.9px) 0 0/8px 6px repeat-x}
/* 2 队伍对比：行高 20，中间对称发散条 */
.rc-cmp{display:grid;gap:4px;padding:0 8px 24px}
.rc-cmp .cr{display:grid;grid-template-columns:64px 1fr 96px 1fr 64px;align-items:center;height:20px;column-gap:8px}
.rc-cmp .v{color:var(--text-2)} .rc-cmp .v.lead{color:var(--text)}
.rc-cmp .v.us{text-align:right} .rc-cmp .v.them{text-align:left}
.rc-cmp .l{text-align:center;font-size:11px;color:var(--muted)}
:lang(en) .rc-cmp .l,:lang(es) .rc-cmp .l{text-transform:uppercase;letter-spacing:.06em}
.rc-cmp .b{height:6px;display:flex}
.rc-cmp .b.us{justify-content:flex-end} .rc-cmp .b i{display:block;height:100%}
.rc-cmp .b.us i{background:var(--team-us-a);transform-origin:right center}
.rc-cmp .b.them i{background:var(--team-them-a);transform-origin:left center}
/* 折页（E.9b §3a 同一种）：整行可点，标题 14/600，右侧摘要，别针展开时竖起 */
.rc-fold{border-top:1px solid var(--line)}
.rc-fold .fh{all:unset;box-sizing:border-box;width:100%;height:36px;display:flex;align-items:center;gap:12px;padding:0 8px;cursor:pointer;color:var(--text);
  transition:background-color var(--d-fast) var(--ease-out)}
.rc-fold .fh .t{font-size:14px;font-weight:600;flex:none}
.rc-fold .fh .s{color:var(--muted);font-size:13px;margin-left:auto;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-fold .fh .pin{flex:none;fill:none;stroke:var(--silver-lo);stroke-width:1.3;stroke-linecap:round;transform:rotate(-45deg);transition:transform var(--d-fast) var(--ease-out)}
.rc-fold .fh .pin circle{fill:var(--silver-lo);stroke:none}
.rc-fold .fh[aria-expanded=true] .pin{transform:none;stroke:var(--silver)}
.rc-fold .fh[aria-expanded=true] .pin circle{fill:var(--silver)}
@media (hover:hover) and (pointer:fine){.rc-fold .fh:hover{background:var(--surface-1)}}
.rc-fold .fh:active .pin{transform:rotate(-45deg) scale(.97)}
.rc-fold .fh:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:-2px}
.rc-fold .fb{padding:4px 8px 24px}
/* 3 走势图 */
.rc-trend{width:100%}
.rc-tsvg{display:block;overflow:visible}
.rc-tsvg .tick{stroke:var(--line-strong);stroke-width:1;stroke-dasharray:2 4}
.rc-tsvg .zero{stroke:var(--line-strong);stroke-width:1}
.rc-tsvg .tl{font-size:11px;fill:var(--muted);font-family:var(--sans)}
.rc-tsvg .ln{fill:none;stroke:var(--silver);stroke-width:1.5;stroke-linejoin:round}
.rc-tsvg .rc-fu{fill:var(--team-us);fill-opacity:.18}.rc-tsvg .rc-ft{fill:var(--team-them);fill-opacity:.18}
.rc-tsvg .head{fill:var(--mist);stroke:var(--bg-deep);stroke-width:1}
.rc-tsvg .ev.us{color:var(--team-us)} .rc-tsvg .ev.them{color:var(--team-them-a)}
.rc-tsvg .ev .gs{fill:currentColor}.rc-tsvg .ev .go{fill:none;stroke:currentColor;stroke-width:1.3;stroke-linecap:round;stroke-linejoin:round}
.rc-tsvg .ev{cursor:default;transition:opacity var(--d-fast) var(--ease-out)}
.rc-tsvg .lane:hover .ev:not(:hover){opacity:.4}
/* 4 记分板：一张表；行高 44，行间 1px --line；无斑马纹、无卡片、无阴影 */
.rc-sb{--w-pos:20px;--w-champ:36px;--w-player:minmax(0,1fr);--w-kda:96px;--w-kp:48px;--w-dmg:132px;--w-taken:64px;--w-gold:64px;--w-cs:64px;--w-vis:48px;--w-six:118px;
  margin-top:8px;border-top:1px solid var(--line)}
.rc-sb.nv{--w-vis:56px}
.rc-sb .rc-h,.rc-sb .rc-r{display:grid;grid-template-columns:var(--cols);column-gap:8px;align-items:center;padding:0 8px}
.rc-sb .rc-h{height:32px;font-size:11px;color:var(--muted);border-bottom:1px solid var(--line)}
:lang(en) .rc-sb .rc-h,:lang(es) .rc-sb .rc-h{text-transform:uppercase;letter-spacing:.06em}
.rc-sb .rc-h .num,.rc-sb .rc-h .c-kda,.rc-sb .rc-h .c-kp,.rc-sb .rc-h .c-dmg,.rc-sb .rc-h .c-taken,.rc-sb .rc-h .c-gold,.rc-sb .rc-h .c-cs,.rc-sb .rc-h .c-vis{text-align:right}
.rc-sb .rc-h .c-dmg{display:block;text-align:left}
.rc-sb .six-h{display:inline-grid;grid-template-columns:repeat(6,18px);gap:2px;justify-items:center;color:var(--muted)}
.rc-sb .rc-th{height:32px;display:flex;align-items:center;padding:0 8px;gap:8px;font-size:11px;color:var(--muted);border-bottom:1px solid var(--line);margin-top:8px}
.rc-sb .rc-th .cl{display:flex;align-items:center;gap:8px;padding-left:8px;border-left:3px solid var(--team-them)}
.rc-sb .rc-tg.us .rc-th .cl{border-left-color:var(--team-us)}
.rc-sb .rc-th b{color:var(--text-2);font-weight:600;font-size:11px}
:lang(en) .rc-sb .rc-th b,:lang(es) .rc-sb .rc-th b{text-transform:uppercase;letter-spacing:.06em}
.rc-sb .rc-r{height:44px;border-bottom:1px solid var(--line);cursor:pointer;position:relative;outline:none;
  transition:background-color var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){.rc-sb .rc-r:hover{background:var(--surface-1)}}
.rc-sb .rc-r:active{background:var(--surface-2)}
.rc-sb .rc-r:focus-visible{box-shadow:inset 0 0 0 2px var(--gwen-hi)}
.rc-sb .rc-r[aria-expanded=true]{background:var(--surface-1);border-bottom-color:transparent}
.rc-sb .rc-r.hl{background:var(--surface-2)}
.rc-sb .rc-r.me::before{content:"";position:absolute;left:0;top:6px;bottom:6px;width:3px;background:var(--lavender)}   /* "我"：--lavender 3px 标记条 */
.rc-sb .cl{min-width:0}
.rc-sb .num{text-align:right;display:flex;flex-direction:column;align-items:flex-end;justify-content:center;gap:2px;color:var(--text)}
.rc-sb small{font-size:11px;color:var(--muted)} .rc-sb small.hi{color:var(--text-2)}
.rc-pos{display:block}.rc-pos .rc-pf{fill:none;stroke:var(--line-strong);stroke-width:1}
.rc-pos path,.rc-pos circle{fill:none;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
.rc-pos .off{stroke:var(--line-strong)} .rc-pos .on{stroke:var(--text-2)} .rc-pos .fill{fill:var(--text-2);stroke:none}
.rc-av{position:relative;width:32px;height:32px;border-radius:50%;display:grid;place-items:center;background:var(--surface-3);box-shadow:inset 0 0 0 1px var(--line-strong)}
.rc-av .ini{font-size:12px;font-weight:600;color:var(--text-2)}
.rc-av img{position:absolute;inset:0;width:100%;height:100%;border-radius:50%;object-fit:cover;opacity:0}
.rc-av.img img{opacity:1}.rc-av.img .ini{visibility:hidden}
.rc-av .rc-ring{position:absolute;inset:-2px;width:36px;height:36px;pointer-events:none}
.rc-av .rc-ring circle{stroke:var(--gwen);stroke-width:1.5;stroke-dasharray:3 2.4;fill:none}
.rc-av .lv{position:absolute;right:-4px;bottom:-3px;min-width:14px;height:12px;padding:0 2px;border-radius:3px;background:var(--bg-deep);color:var(--text-2);
  font-size:10px;line-height:12px;text-align:center;box-shadow:0 0 0 1px var(--line-strong)}
.rc-sb .c-player{display:flex;flex-direction:column;justify-content:center;gap:2px}
.rc-sb .nm{display:flex;align-items:center;gap:6px;min-width:0}
.rc-sb .nm .name{font-size:14px;font-weight:600;color:var(--text);min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-sb .rc-r.me .nm .name{color:var(--gwen-hi)}
.rc-sb .you{flex:none;font-size:10px;font-weight:600;line-height:14px;padding:0 7px 0 5px;background:var(--lavender);color:var(--bg-deep);
  clip-path:polygon(0 0,100% 0,calc(100% - 4px) 50%,100% 100%,0 100%)}                     /* "你"布标（燕尾剪口） */
.rc-sb .party{flex:none;font-size:10px;line-height:12px;padding:0 4px;border:1px solid var(--line-strong);border-radius:3px;color:var(--muted)}
.rc-crown{flex:none;color:var(--gold)}
.rc-sb .sub{display:flex;align-items:center;gap:6px;min-width:0;font-size:11px;color:var(--muted)}
.rc-sb .sub .ch{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rc-sb .hids{display:inline-flex;align-items:center;gap:2px;flex:none}
.rc-sb .hids .more{font-size:11px;color:var(--muted);margin-left:2px}
.rc-sb .c-dmg{display:grid;grid-template-columns:40px 64px 28px;column-gap:4px;align-items:center;text-align:right}
.rc-sb .c-dmg small{text-align:right}
.rc-sb .db{position:relative;height:6px;background:var(--line)}
.rc-sb .db i{display:block;height:100%;background:var(--team-them-a)}
.rc-sb .rc-tg.us .db i{background:var(--team-us-a)}
.rc-sb .db .rc-stitch{position:absolute;left:-3px;top:-3px;width:70px;height:12px;overflow:visible}
.rc-sb .db .rc-stitch rect{fill:none;stroke:var(--gwen);stroke-width:1.5;stroke-dasharray:3 2.4}
.rc-six{display:inline-grid;grid-template-columns:repeat(6,var(--cell));gap:2px}
.rc-six .c{width:var(--cell);height:var(--cell);display:grid;place-items:center;font-size:10px;font-weight:600;color:var(--text-2);background:var(--surface-2)}
.rc-six .c.r1{background:var(--gold);color:var(--bg-deep)}
.rc-six .c.r2{background:color-mix(in srgb,var(--gold) 35%,transparent);color:var(--text)}
.rc-six .c.r8{background:color-mix(in srgb,var(--off) 40%,transparent);color:var(--text-2)}
.rc-six .c.na{background:none;color:var(--muted)}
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
.rc-x .kv .k,.rc-x .hl>.k{font-size:11px;color:var(--muted)}
:lang(en) .rc-x .kv .k,:lang(en) .rc-x .hl>.k{text-transform:uppercase;letter-spacing:.06em}
.rc-x .kv .v{font-size:13px;color:var(--text)}
.rc-x .stack{display:flex;height:6px;background:var(--line)}
.rc-x .stack i,.rc-x .rc-sw{display:block;height:100%}
.rc-x .m{background:var(--cat-flow)} .rc-x .p{background:var(--cat-kill)} .rc-x .t{background:var(--text)}
.rc-x .lg{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:11px;color:var(--text-2)}
.rc-x .lg span{display:inline-flex;align-items:center;gap:4px}.rc-x .rc-sw{width:8px;height:8px}
.rc-x .hl{grid-column:1/-1;display:flex;flex-direction:column;gap:8px}
.rc-x .hrow{display:flex;align-items:center;gap:8px}
.rc-x .hrow .tx{display:flex;flex-direction:column;min-width:0}
.rc-x .hrow b{font-size:13px;font-weight:600}.rc-x .hrow small{font-size:11px;color:var(--muted)}
/* 6 页脚 */
.rc-fs{display:grid;grid-template-columns:144px 1fr;column-gap:16px;padding:8px 0;align-items:start}
.rc-fs+.rc-fs{border-top:1px solid var(--line)}
.rc-fs .k{font-size:11px;color:var(--muted);line-height:20px}
:lang(en) .rc-fs .k{text-transform:uppercase;letter-spacing:.06em}
.rc-fs .v{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;line-height:20px}
.rc-fs .v.col{flex-direction:column;align-items:flex-start}
.rc-fs .ln{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px}
.rc-fs .name{font-weight:600;color:var(--text)}
.rc-fs .lnk{all:unset;cursor:pointer;color:var(--text);text-decoration:underline;text-decoration-color:var(--line-strong);text-underline-offset:3px;
  transition:text-decoration-color var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){.rc-fs .lnk:hover{text-decoration-color:var(--text-2)}}
.rc-fs .lnk:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.rc-fs .bets{display:grid;grid-template-columns:auto auto 1fr;column-gap:16px;row-gap:4px}
.rc-fs .bets .br{display:contents}
.rc-fs .bets .mk{color:var(--text-2)}.rc-fs .bets .res{color:var(--muted)}
.rc-fs .bets .rc-who{display:flex;flex-wrap:wrap;gap:4px 16px}
.rc-fs .bets .p{display:inline-flex;gap:6px}
.rc .pos{color:var(--ok)} .rc .neg{color:var(--danger)} .rc .zero{color:var(--muted)}
.rc-fs small{color:var(--muted);font-size:11px}
/* 960：隐藏"承伤""视野"列（移入展开面板）；1440 全显示 */
@container rc (max-width:999px){
  .rc-sb .rc-h,.rc-sb .rc-r{grid-template-columns:var(--cols-n)}
  .rc-sb .c-taken,.rc-sb .c-vis{display:none}
}
@container rc (min-width:1000px){ .rc-x .kv.narrow-only{display:none} }
/* lite：只有 opacity，≤ --d-lite；off：瞬时（gate U1 条件 5：逐组件写） */
html[data-motion=lite] .rc-fold .fh,html[data-motion=lite] .rc-sb .rc-r,html[data-motion=lite] .rc-tsvg .ev,html[data-motion=lite] .rc-fs .lnk{transition-duration:var(--d-lite)}
html[data-motion=lite] .rc-fold .fh .pin{transition:none}
html[data-motion=off] .rc-fold .fh,html[data-motion=off] .rc-fold .fh .pin,html[data-motion=off] .rc-sb .rc-r,html[data-motion=off] .rc-tsvg .ev,
html[data-motion=off] .rc-radar .sr,html[data-motion=off] .rc-fs .lnk{transition:none}
`;
  document.head.append(css);
}

const RECAP = {fmt, resultBar, teamCompare, trend, sixCells, posIcon, radar, scoreboard,
  RADAR_STYLE, SIX, norm, sixTop, sixValue, names, onTitle: null, renderRecap};
W.RECAP = RECAP;
W.renderRecap = renderRecap;
}
