// 组队战报面板（U7；plan E.9b，Amendment 6 §3a 概要常开 / 细节折叠 / 名字最醒目，Amendment 7 一形一义）。
// 组排屏里的一层（不是主屏、不是模态框）：盖住 .pt-grid，赛后自动展开一次；今日布样条切历史局；Esc / 收起 / 进入选人 收回横幅。
// 只调用 window.RECAP 的构件（fmt / resultBar / sixCells / posIcon / radar / scoreboard / renderRecap / fold / needleHead / ribbon …），
// 本文件不写自己的数字格式化、名次配色或雷达绘制（gate U7：这里不得出现那三个被禁的词）。
// 规则：只用 :root token；时长读 MO.D、缓动读 MO.EC；档位只问 MO.level()；动效全是 WAAPI（__moAdv 可冻结推进），进入结束后面板里 0 个动画。
// 整个文件包在函数作用域里（不是裸块）：块里的函数声明会按 Annex B 漏成全局，和 index.html / motion.js 的 flow、collapse 撞名。
(() => {
// SVG 坐标取整（不是给人看的数字，不走 RECAP.fmt）
const r1 = v => Math.round(v * 10) / 10, r2 = v => Math.round(v * 100) / 100;
const W = window, NS = 'http://www.w3.org/2000/svg';
const R = () => W.RECAP;
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = n => (W.MO && MO.D && MO.D[n]) || 0;
const EC = n => (W.MO && MO.EC && MO.EC[n]) || 'ease';
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const btn = (cls, txt) => { const b = h('button', cls, txt); b.type = 'button'; return b; };
const F = () => R().fmt;
const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const tone = v => (v > 0 ? 'up' : v < 0 ? 'down' : 'zero');
const visible = () => !W.NAV || NAV.page === 'party';
// 设置（index.html 顶层的 `let SET`：不是 window 的属性，所以不能用 W.SET 判断）
const GEN = () => (typeof SET !== 'undefined' && SET && SET.general) || null;
const listSep = () => (typeof LANG !== 'undefined' && (LANG === 'zh' || LANG === 'ja') ? '、' : ', ');
// 玩家色（ui-spec v6.3 §3.0.1）：这个人在整卡 / 走势 / 雷达 / 对比图里的同一个色（后端 six.color；没有 → RECAP.pcolors 按同一规则现算）。
// "我"不再靠颜色区分：薰衣草条 + 布标 + 更粗的线。
const PCOL = new Map();             // 线色 slot → "p1"…"p5"
const thr = slot => R().pvar(PCOL.get(slot) || 'p' + ((+slot || 0) % 5 + 1));
const MKT_GLYPH = {dmg: 'top_dmg_party', tank: 'tank', both: 'sp_both_crowns'};
const TIER_ORDER = {prism: 0, gold: 1, silver: 2};
const OBJ_KINDS = new Set(['drake', 'elder', 'baron', 'herald', 'horde', 'tower', 'inhib', 'ace']);
const STATES = ['ok', 'waiting', 'missing', 'no_app', 'old', 'offline'];

// 折页展开集合：localStorage['debrief_open']（会话内跨局保持；默认全部收起，E.9b §3a）
const OPEN = (() => {
  let set; try { set = new Set(JSON.parse(localStorage.getItem('debrief_open') || '[]')); } catch (e) { set = new Set(); }
  const save = () => { try { localStorage.setItem('debrief_open', JSON.stringify([...set])); } catch (e) { /* 隐私模式 */ } };
  return {has: k => set.has(k), add: k => { set.add(k); save(); }, delete: k => { set.delete(k); save(); }};
})();
// 每局只自动展开一次（会话内）
const AUTO = (() => { let a; try { a = new Set(JSON.parse(sessionStorage.getItem('debrief_auto_done') || '[]')); } catch (e) { a = new Set(); }
  return {has: r => a.has(r), add: r => { a.add(r); try { sessionStorage.setItem('debrief_auto_done', JSON.stringify([...a].slice(-40))); } catch (e) { /* */ } }}; })();

const S = {data: null, list: null, round: null, rev: null, listRev: null, newSeen: null, phase: '', open: false, err: '', loading: false, unread: false,
  focus: null, hidden: new Set(), cmp: [], cmpMode: false, pin: null, tlCursor: -1, rdTable: false, tlTable: false, view: 'debrief', more: false,
  entry: null, radar: null, tl: null, ro: null, showEarly: false, req: 0};

// ---------------------------------------------------------------- 模型
const RANK_NO = new Map();          // 线色 slot → 纽扣里写的数字（队内名次）
function model(d) {
  const g = d.game || {}, ps = R().players(g), six = d.six || {};
  // 顺序 = 全软件唯一的显示顺序（和 Discord 整卡 / 下拉框一致）：按评分从高到低，未评分的在后；旧记录（没有总分）= 我在最上、其余按 lobby 顺序
  const tot = m => { const v = (six.total || [])[m.idx]; return +six.sv >= 3 && v != null && isFinite(+v) ? +v : null; };
  const mates = [...(d.mates || [])].map((m, i) => ({m, i})).sort((a, b) => {
    const x = tot(a.m), y = tot(b.m);
    if (x != null || y != null) { if (x == null) return 1; if (y == null) return -1; if (x !== y) return y - x; }
    return (b.m.me ? 1 : 0) - (a.m.me ? 1 : 0) || a.i - b.i;
  }).map(x => x.m);
  const me = mates.find(m => m.me) || null;
  // 纽扣里的数字 = 这个人在本队的名次（和 Discord 整卡同一个数；显示的分相同 = 同一名次）；旧记录没有名次 → 线色序号
  RANK_NO.clear(); PCOL.clear();
  const pc = Array.isArray(six.color) && six.color.some(Boolean) ? six.color : R().pcolors(g);
  mates.forEach(m => { if (pc[m.idx]) PCOL.set(m.slot, pc[m.idx]); });
  mates.forEach(m => { const r = +(six.grank || [])[m.idx] || 0; if (+six.sv >= 3 && r > 0) RANK_NO.set(m.slot, r); });
  const byPid = {}; ps.forEach(p => { if (p.pid) byPid[p.pid] = p.name; });
  Object.assign(byPid, d.names || {});
  (d.board && d.board.before || []).forEach(r => { if (r.pid && !byPid[r.pid]) byPid[r.pid] = r.name; });
  mates.forEach(m => { if (m.pid && m.name) byPid[m.pid] = m.name; });
  const mateOfIdx = new Map(mates.map(m => [m.idx, m]));
  const mateOfPid = new Map(mates.filter(m => m.pid).map(m => [m.pid, m]));
  const myTeam = ((g.teams || []).find(t => t.mine) || {}).team;
  return {d, g, ps, six, mates, me, byPid, mateOfIdx, mateOfPid, myTeam, nv: !!g.no_vision, n: ps.length || 10,
    est: new Set((six.est || []).map(String)), arena: R().isArena(g), rated: !!six.rated,
    // R210：记录的轴（八维；旧记录六维）、评分版本（3 = 八维 + 总分 + 曲线）
    axes: Array.isArray(six.axes) && six.axes.length ? six.axes : M.axes, sv: +six.sv || 0};
}
const pname = (M, pid) => M.byPid[pid] || '';
const champ = p => R().names.champ(p);
// 时间轴 / tooltip 里提到的人：开黑成员用名字（名字优先），其余用英雄名（游戏里的说法）
const who = (M, idx) => { const p = M.ps[idx]; if (!p) return ''; return M.mateOfIdx.has(idx) ? p.name : champ(p) || p.name; };

// ---------------------------------------------------------------- 小构件（战报里反复出现的几样东西）
// 线色纽扣：颜色 = 这个人的线色（slot）；里面的数字 = 队内名次（R210 round 3；没有名次的旧记录仍写 slot 序号）。我的 = --gwen 平针圈（G.1 "我的"），队友 = 各自线色的实线圈
function button(slot, me, size = 20) {
  const s = sv('svg', {viewBox: '0 0 20 20', width: size, height: size, class: 'db-btn' + (me ? ' me' : ''), 'aria-hidden': 'true', focusable: 'false'});
  s.style.setProperty('--th', thr(slot));
  sv('circle', {cx: 10, cy: 10, r: 8.6, class: 'rim'}, s);
  sv('text', {x: 10, y: 13.6, 'text-anchor': 'middle', class: 'no'}, s).textContent = String(RANK_NO.has(slot) ? RANK_NO.get(slot) : (+slot || 0) + 1);
  return s;
}
function nameEl(name, me, cls = '') {
  const b = h('b', 'db-name' + (me ? ' me' : '') + (cls ? ' ' + cls : ''), name || '?');
  b.title = name || '';
  return b;
}
function youTag() { return h('span', 'db-you', t('rc_you')); }
function knot() { const k = h('i', 'db-knot'); k.setAttribute('aria-hidden', 'true'); return k; }
function amt(n, cls) { const s = h('span', 'db-amt ' + (cls || tone(n)), F().sgn(n)); return s; }
function coinAmt(n) { const s = R().coinAmt(n); s.classList.add('db-camt'); return s; }
const sep = () => h('i', 'db-dot', '·');
function joinDots(parent, parts) { parts.filter(x => x != null && x !== '').forEach((x, i) => { if (i) parent.append(sep()); parent.append(typeof x === 'string' ? h('span', null, x) : x); }); return parent; }
function stateLine(m) {
  const k = {waiting: 'db_wait', missing: 'db_missing', no_app: 'db_no_app', old: 'db_old', offline: 'db_offline'}[m.state];
  return k ? t(k, {n: m.name}) : '';
}
function stateTag(m) { const s = h('span', 'db-st st-' + m.state, t('debrief_state_' + (STATES.includes(m.state) ? m.state : 'missing'))); return s; }
// 浮动说明（雷达顶点 / 时间轴标记共用；aria-live 区同时读出同一句）
let tipEl = null, liveEl = null;
function tip(text, x, y) {
  if (!tipEl) return;
  if (!text) { tipEl.hidden = true; return; }
  tipEl.textContent = text; tipEl.hidden = false;
  const box = tipEl.parentElement.getBoundingClientRect(), w = tipEl.offsetWidth;
  tipEl.style.left = Math.max(8, Math.min(box.width - w - 8, x - box.left - w / 2)) + 'px';
  tipEl.style.top = Math.max(8, y - box.top - tipEl.offsetHeight - 10) + 'px';
}
function say(text) { if (liveEl) liveEl.textContent = text || ''; }

// ---------------------------------------------------------------- 骨架
let host = null, panel = null, els = {};
function build() {
  host = document.querySelector('#pt .pt-grid');
  if (!host || !R()) return false;
  R().ensureCss();
  panel = h('section', 'db'); panel.id = 'db'; panel.hidden = true;
  panel.setAttribute('data-noswipe', ''); panel.setAttribute('role', 'region'); panel.setAttribute('aria-labelledby', 'db-h');
  panel.innerHTML = `<svg class="db-paper" aria-hidden="true" focusable="false"><defs>
      <pattern id="db-g8" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M8 0H0V8" class="g8"/></pattern>
      <pattern id="db-g40" width="40" height="40" patternUnits="userSpaceOnUse"><rect width="40" height="40" fill="url(#db-g8)"/><path d="M40 0H0V40" class="g40"/></pattern></defs>
      <rect width="100%" height="100%" fill="url(#db-g40)"/></svg>
    <svg class="db-seam" aria-hidden="true" focusable="false"><path class="sm"/></svg>
    <svg class="db-seamL" aria-hidden="true" focusable="false"><line class="sm" x1="1" x2="1" y1="0" y2="100%"/></svg>
    <svg class="db-ndl" aria-hidden="true" focusable="false" width="14" height="16" viewBox="-7 -13 14 16"></svg>
    <div class="db-in">
      <div class="db-hd"><span class="db-tag" id="db-h"></span><span class="db-res"></span><span class="db-team" hidden></span><span class="db-idx num"></span>
        <button type="button" class="db-hbtn db-all"></button><button type="button" class="db-hbtn db-x"></button></div>
      <nav class="db-strip" role="tablist"></nav>
      <div class="db-stage"><div class="db-body"></div></div>
      <div class="db-rcv" hidden><div class="db-rchd"><button type="button" class="db-hbtn db-back"></button></div><div class="db-rcb"></div></div>
    </div>
    <div class="db-tip" role="presentation" hidden></div><div class="sr-only db-live" aria-live="polite"></div>`;
  host.append(panel);
  const q = s => panel.querySelector(s);
  els = {tag: q('.db-tag'), res: q('.db-res'), team: q('.db-team'), idx: q('.db-idx'), all: q('.db-all'), x: q('.db-x'), strip: q('.db-strip'), stage: q('.db-stage'), body: q('.db-body'),
    rcv: q('.db-rcv'), rcb: q('.db-rcb'), back: q('.db-back'), seam: q('.db-seam'), seamL: q('.db-seamL'), ndl: q('.db-ndl'), hd: q('.db-hd')};
  R().needleHead(els.ndl, 0, -11, 1.05, 90);                    // 领路的针：针尖朝下（沿左边缘往下缝）
  tipEl = q('.db-tip'); liveEl = q('.db-live');
  els.x.onclick = () => collapse('button');
  els.all.onclick = () => toggleAll();
  els.back.onclick = () => showRecap(false);
  // 横幅外的入口：标题行右侧"组队战报"小布标（有未读时粉色线结）；没有压注时横幅不出现，靠它再展开
  const head = document.querySelector('#pt .pt-head');
  if (head) {
    const b = btn('db-reopen'); b.hidden = true; b.onclick = () => openPanel({how: 'fade', focus: true});
    head.append(b); els.reopen = b;
  }
  if (W.PARTYUI) PARTYUI.onBanner = () => openPanel({how: 'fade', focus: true});
  S.ro = new ResizeObserver(() => fit());
  S.ro.observe(panel);
  document.addEventListener('keydown', onKey);
  document.addEventListener('i18n:applied', () => { finishEntry(); if (S.data) render({keep: true}); renderReopen(); });
  document.addEventListener('nav:change', e => { if (e.detail && e.detail.page === 'party' && S.rev !== S.listRev) loadList(); });
  return true;
}
// 面板尺寸 → 网格最小高度（面板是绝对定位的一层，不推开下面的内容）+ 缝边几何
function fit() {
  if (!panel || panel.hidden) return;
  const w = panel.offsetWidth, hh = panel.offsetHeight, r = 10, i = 8.5;
  host.style.minHeight = hh + 'px';
  els.seam.setAttribute('viewBox', `0 0 ${w} ${hh}`);
  // 外圈内缩 8px 的缝边：上 / 右 / 下三边一条路径，左边单独一条（进入时由针缝出来）
  els.seam.querySelector('path').setAttribute('d', `M${i} ${i + r}A${r} ${r} 0 0 1 ${i + r} ${i}H${w - i - r}A${r} ${r} 0 0 1 ${w - i} ${i + r}V${hh - i - r}A${r} ${r} 0 0 1 ${w - i - r} ${hh - i}H${i + r}A${r} ${r} 0 0 1 ${i} ${hh - i - r}`);
  els.seamL.style.top = (i + r) + 'px'; els.seamL.style.height = Math.max(0, hh - 2 * (i + r)) + 'px';
  if (S.tl && S.tl.w && Math.abs(S.tl.host.clientWidth - S.tl.w) > 24) S.tl.rebuild();
}

// ---------------------------------------------------------------- 数据
async function loadList() {
  S.listRev = S.rev;
  try { S.list = await api('debrief_list'); } catch (e) { S.list = S.list || null; }
  renderReopen(); if (S.open) renderStrip();
}
async function load(round) {
  const my = ++S.req;
  S.loading = true; S.err = '';
  let slow = null;
  if (S.open && !S.data) slow = setTimeout(() => { if (my === S.req && S.loading) renderLoading(); }, 400);   // > 400ms 才显示"正在读取"
  try {
    const d = await api('debrief', round ? {round} : {});
    if (my !== S.req) return false;
    S.data = d; S.round = d.round;
  } catch (e) {
    if (my !== S.req) return false;
    S.err = (e && (e.code || e.message)) || 'error';
  } finally { if (my === S.req) S.loading = false; clearTimeout(slow); }
  if (S.list && S.list.items) for (const it of S.list.items) if (it.round === S.round) it.unread = false;
  return true;
}

// index.html 的 state 轮询（250ms）
function onState(s) {
  if (!panel && !build()) return;
  const prevPhase = S.phase; S.phase = s.phase || '';
  const rev = s.debrief_rev ?? 0, fresh = s.debrief_new || '';
  if (rev !== S.rev) {
    const first = S.rev == null; S.rev = rev;
    if (visible() || first) loadList();
    if (S.open && !first) refreshOpen();                        // 队友的战报补上了：只更新内容，不重播进入动效
  }
  if (fresh && fresh !== S.newSeen) { S.newSeen = fresh; onNew(fresh); }
  if (S.phase === 'ChampSelect' && prevPhase !== 'ChampSelect' && S.open) {
    // 压注要用这块地方：先弹 5 秒布片，再收起（E.9b §1）
    if (W.toast) toast(t('db_toast_bets'), false, {label: t('db_toast_reopen'), run: () => openPanel({how: 'fade', focus: true})});
    collapse('phase');
  }
}
function onNew(round) {
  S.unread = true; renderReopen();
  if (AUTO.has(round)) return;
  const gen = GEN(), auto = !(gen && gen.debrief_auto === false);    // 设置里关了自动展开：只亮未读线结
  if (!auto || S.phase === 'ChampSelect') return;               // 选人阶段：只亮未读线结
  AUTO.add(round);
  if (visible() && !document.hidden) { openPanel({how: 'auto', round}); return; }
  if (W.toast) toast(t('db_toast_ready'), false, {label: t('db_toast_go'), run: () => {   // 配乐屏：不自动切屏，弹布片
    if (W.NAV && NAV.page !== 'party') NAV.go('party', 'click');
    openPanel({how: 'auto', round});
  }});
}
async function refreshOpen() {
  const keepScroll = els.body.scrollTop;
  if (await load(S.round)) { render({keep: true}); els.body.scrollTop = keepScroll; }
}

// ---------------------------------------------------------------- 打开 / 收起
// how: 'auto' = 完整进入分镜；'fade' = 从横幅再展开（只淡入 --d-fast）；'instant'
async function openPanel(o = {}) {
  if (!panel && !build()) return;
  finishEntry();
  if (S.closing) { try { S.closing.cancel(); if (S.closingT) S.closingT.cancel(); } catch (e) { /* */ } S.closing = S.closingT = null; }
  const round = o.round || (S.open ? S.round : null);
  if (S.open && round === S.round && S.data) return;
  const was = S.open;
  S.open = true; S.view = 'debrief'; S.unread = false;
  panel.hidden = false; els.rcv.hidden = true; els.stage.hidden = false;
  host.classList.add('db-on');
  if (W.FAME && FAME.leave) try { FAME.leave(); } catch (e) { /* */ }   // 舞台：面板展开期间组排页的称号横幅停在静态帧
  if (!S.data || (round && round !== S.round) || o.how === 'auto') { if (!(await load(round))) return; }
  if (!S.open) return;
  render({});
  renderReopen();
  fit();
  if (!was) enter(o.how || 'fade');
  if (o.focus) els.tag.focus({preventScroll: true});
  if (S.list == null) loadList(); else renderStrip();
  const top = panel.getBoundingClientRect().top;
  if (top < 0 || top > innerHeight * .6) panel.scrollIntoView({block: 'start', behavior: lvl() === 'full' ? 'smooth' : 'auto'});
}
function enter(how) {
  const L = lvl(), anims = [];
  const under = [...host.children].filter(c => c !== panel);
  const settle = () => { under.forEach(c => { c.style.visibility = 'hidden'; c.inert = true; }); els.seamL.style.clipPath = ''; };
  if (L === 'off' || how === 'instant') { settle(); return; }
  const ani = (node, kf, o) => { if (node && node.animate) anims.push(node.animate(kf, {fill: 'backwards', ...o})); };
  if (L === 'lite' || how === 'fade') {
    ani(panel, [{opacity: 0}, {opacity: 1}], {duration: L === 'lite' ? D('lite') : D('fast'), easing: EC('out')});
  } else {
    // 自动展开（E.9b §6，一个主角 + 一个次要动作）：0ms 面板抬起 320；100ms 左缝线从上缝到下 700（针领路）；120ms 概要与折页头淡入 120
    // 抬起 320ms；不透明度只用 --d-fold 就到 1：底下的压注区和面板混在一起的半透明帧不超过 3 帧（r1 联系表 80ms 那帧两层叠字）
    ani(panel, [{transform: 'translateY(12px)'}, {transform: 'none'}], {duration: D('slow'), easing: EC('drawer')});
    ani(panel, [{opacity: 0}, {opacity: 1}], {duration: D('fold'), easing: EC('out')});
    const top = panel.getBoundingClientRect().top, hh = els.seamL.getBoundingClientRect().height;   // <svg> 没有 offsetHeight（r1：NaN → 缝线不动、针停在顶上）
    const vis = Math.max(40, Math.min(hh, innerHeight - top - 18 - 24));          // 只在看得见的那一段走针，看不见的部分到终点时一起出现
    const k = vis / Math.max(1, hh);
    anims.push(els.seamL.animate([{clipPath: 'inset(0 0 100% 0)'}, {clipPath: `inset(0 0 ${r2((1 - k) * 100)}% 0)`}],
      {duration: D('edge'), delay: D('fast') - D('stagger'), easing: EC('sew'), fill: 'backwards'}));
    // 针与线头同一条曲线、同一段时长（两个两帧动画，不用多关键帧，SKILL §2.2）；针的出现 / 收针只是 opacity（整体 linear）
    anims.push(els.ndl.animate([{transform: 'translateY(0)'}, {transform: `translateY(${r1(vis)}px)`}],
      {duration: D('edge'), delay: D('fast') - D('stagger'), easing: EC('sew'), fill: 'backwards'}));
    anims.push(els.ndl.animate([{opacity: 0, offset: 0}, {opacity: 1, offset: .06}, {opacity: 1, offset: .9}, {opacity: 0, offset: 1}],
      {duration: D('edge'), delay: D('fast') - D('stagger'), easing: 'linear'}));
    const fadeEls = [els.hd, els.strip, ...els.body.querySelectorAll('.db-sum, .rc-fold > .fh')];
    fadeEls.forEach(e => ani(e, [{opacity: 0}, {opacity: 1}], {duration: D('fold'), delay: D('stagger'), easing: EC('out')}));
  }
  const me = {anims, settle};
  S.entry = me;
  Promise.all(anims.map(a => a.finished.catch(() => {}))).then(() => { if (S.entry === me) { S.entry = null; settle(); anims.forEach(a => { try { a.cancel(); } catch (e) { /* */ } }); } });
}
function finishEntry() {
  const e = S.entry; if (!e) return;
  S.entry = null;
  e.anims.forEach(a => { try { a.finish(); a.cancel(); } catch (x) { /* 节点已移除 */ } });
  e.settle();
}
function collapse(why) {
  if (!S.open) return;
  finishEntry();
  S.open = false; tip(null);
  const under = [...host.children].filter(c => c !== panel);
  under.forEach(c => { c.style.visibility = ''; c.inert = false; });
  const done = () => { if (S.open) return; panel.hidden = true; host.classList.remove('db-on'); host.style.minHeight = ''; };
  const L = lvl();
  if (L === 'off') done();
  else {
    // 退场比进场快：下移 8px 用 --d-base；opacity 在 --d-fold 内就到 0，底下的压注区不和面板叠成两层（r1 联系表 Esc+40ms）
    if (L === 'full') S.closingT = panel.animate([{transform: 'none'}, {transform: 'translateY(8px)'}], {duration: D('base'), easing: EC('out'), fill: 'forwards'});
    // opacity 用 linear：out 曲线前 30ms 就掉到 0.2，退场读成“闪没”（r2 联系表）
    const a = panel.animate([{opacity: 1}, {opacity: 0}], {duration: L === 'full' ? D('fold') : D('lite'), easing: 'linear', fill: 'forwards'});
    if (S.closingT) { const tt = S.closingT; a.finished.then(() => tt.finish(), () => {}); }
    a.finished.then(() => { a.cancel(); if (S.closingT) { S.closingT.cancel(); S.closingT = null; } done(); }, () => { /* 被新的展开取消 */ });
    S.closing = a;
  }
  renderReopen();
  if (why !== 'phase') { const b = document.querySelector('#pt .pt-banner.link:not([hidden])') || els.reopen; if (b && !b.hidden) b.focus({preventScroll: true}); }
}
function onKey(e) {
  if (!S.open || e.key !== 'Escape' || !visible()) return;
  if (document.querySelector('.modal.on, .pt-dlg, .pt-dw:not([hidden]), .fm-dw:not([hidden]), .db-pop')) {
    const pop = panel.querySelector('.db-pop'); if (pop) { e.preventDefault(); pop._close(); }
    return;
  }
  if (S.view === 'recap') { e.preventDefault(); showRecap(false); return; }
  if (S.pin != null && panel.contains(document.activeElement) && document.activeElement.closest('.db-tl')) { e.preventDefault(); S.tl && S.tl.highlight(null, true); return; }
  e.preventDefault(); collapse('esc');
}
function toggleAll() {
  const folds = [...panel.querySelectorAll('.db-body .rc-fold')].map(x => x._f).filter(Boolean);
  // 每人评分条（round 4）：全部展开 = 打开到各维度这一层；全部收起 = 两层都收起（小项也收回去）
  const drills = [...panel.querySelectorAll('.db-body .db-sbar')].map(x => x._dd).filter(Boolean);
  const on = !(folds.every(f => f.isOpen()) && drills.every(d => d.isOpen()));
  drills.forEach(d => { if (!on) d.reset(); if (d.isOpen() !== on) d.set(on, false); });
  // 展开队友折页时才生成的内层折页（WS3 六维拆解）也跟着一起展开 / 收起：最多再扫两轮
  const seen = new Set();
  for (let pass = 0, list = folds; pass < 3 && list.length; pass++) {
    list.forEach(f => { seen.add(f); if (f.isOpen() !== on) f.set(on, false); });
    list = [...panel.querySelectorAll('.db-body .rc-fold')].map(x => x._f).filter(f => f && !seen.has(f));
  }
  els.all.textContent = t(on ? 'db_all_close' : 'db_all_open');
  fit();
}

// ---------------------------------------------------------------- 渲染
function renderReopen() {
  const b = els.reopen; if (!b) return;
  const items = (S.list && S.list.items) || [];
  const lastIt = items[0];                                          // debrief_list 是新到旧
  b.hidden = S.open || !items.length;
  if (b.hidden) return;
  b.replaceChildren();
  const unread = S.unread || items.some(x => x.unread);
  b.append(h('span', 'l', t('party_debrief_title')));
  if (lastIt) b.append(h('span', 'r ' + (lastIt.win ? 'w' : 'f'), t(lastIt.win ? 'hof_win' : 'hof_lose')), h('span', 'n num', t('db_nth', {n: items.length})));
  const chev = sv('svg', {viewBox: '0 0 12 12', width: 12, height: 12, class: 'chev', 'aria-hidden': 'true'}); sv('path', {d: 'M2.5 4.5 6 8l3.5-3.5'}, chev); b.append(chev);
  if (unread) b.append(knot());
  b.setAttribute('aria-label', t('db_reopen_aria', {n: items.length}) + (unread ? ' · ' + t('db_unread') : ''));
  const bn = document.querySelector('#pt .pt-banner'); if (bn) bn.classList.toggle('db-unread', unread);
}
function renderLoading() { els.body.replaceChildren(h('p', 'db-note', t('pt_loading'))); }
function renderError() {
  const box = h('div', 'db-err');
  if (S.err === 'none') { box.append(h('p', 'db-note', t('db_none_note'))); els.body.replaceChildren(box); return; }  // 没有对局不是错误：中性说明，不给重试
  const reason = S.err === 'unknown' ? t('db_unknown') : t('db_err_generic');
  box.append(h('p', null, t('db_err', {r: reason})));
  const b = btn('btn sm', t('pt_retry')); b.onclick = async () => { if (await load(S.round)) render({}); }; box.append(b);
  els.body.replaceChildren(box);
}
function render(o) {
  if (!panel) return;
  els.tag.textContent = t('db_tag'); els.tag.tabIndex = -1;
  els.x.textContent = t('db_close'); els.x.setAttribute('aria-label', t('db_close_aria'));
  els.back.textContent = t('db_back');
  els.all.hidden = !!(S.err || !S.data);
  if (S.err || !S.data) { els.res.replaceChildren(); els.idx.textContent = ''; teamLine(''); renderError(); return; }
  const M = model(S.data);
  els.res.replaceChildren(); R().resultBar(els.res, M.g, {compact: true});
  // 全队一句话（输了而且全队都差才有；和 Discord 整卡页眉同一句）：结果条右边，一行，放不下省略、悬停看全文
  teamLine(String(((M.six.team_comment || {})[typeof LANG !== 'undefined' && LANG === 'zh' ? 'zh' : 'en']) || '').trim());
  els.idx.textContent = S.data.of ? t('db_index', {a: S.data.index, b: S.data.of}) : '';
  const body = h('div', 'db-body');
  buildBody(body, M);
  if (o.swap) return body;
  els.body.replaceWith(body); els.body = body;
  renderStrip();
  syncAllLabel();
  return body;
}
function teamLine(text) {
  els.team.textContent = text; els.team.title = text; els.team.hidden = !text; els.hd.classList.toggle('has-team', !!text);
}
function syncAllLabel() {
  const folds = [...panel.querySelectorAll('.db-body .rc-fold')].map(x => x._f).filter(Boolean);
  const drills = [...panel.querySelectorAll('.db-body .db-sbar')].map(x => x._dd).filter(Boolean);
  els.all.textContent = t(folds.length && folds.every(f => f.isOpen()) && drills.every(d => d.isOpen()) ? 'db_all_close' : 'db_all_open');
}
// 今日布样条（E.9b §1；Amendment 7：当前局 = --gwen-hi 选中下划线，不再用别针）
function renderStrip() {
  const st = els.strip; if (!st) return;
  const items = [...((S.list && S.list.items) || [])].reverse();    // 新到旧 → 最早在左、最新在右
  st.replaceChildren(); st.hidden = items.length < 2;
  if (st.hidden) return;
  st.setAttribute('aria-label', t('db_strip'));
  const room = Math.max(3, Math.floor((st.clientWidth || panel.clientWidth - 48) / 112));
  const cut = S.showEarly ? 0 : Math.max(0, items.length - room);
  if (cut) {
    const e = btn('db-early', t('db_earlier', {n: cut})); e.onclick = () => { S.showEarly = true; renderStrip(); st.querySelector('[aria-selected=true]')?.focus(); };
    st.append(e);
  }
  items.forEach((it, i) => {
    if (i < cut) return;
    const cur = it.round === S.round;
    const b = btn('db-sw ' + (it.win ? 'w' : 'f') + (cur ? ' cur' : '') + (it.ready === false ? ' wait' : ''));
    b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(cur)); b.tabIndex = cur ? 0 : -1;
    b.dataset.round = it.round;
    const me = it.me || {};
    b.append(h('span', 'i', t('db_game_n', {n: i + 1})), h('span', 'c', champ(me) || '—'));
    if (num(it.my_delta) != null && it.my_delta !== 0) b.append(amt(it.my_delta));
    if (it.unread && !cur) b.append(knot());
    b.title = [t('db_game_n', {n: i + 1}), t(it.win ? 'hof_win' : 'hof_lose'), champ(me), `${me.k ?? 0}/${me.d ?? 0}/${me.a ?? 0}`].filter(Boolean).join(' · ');
    b.setAttribute('aria-label', b.title + (it.unread ? ' · ' + t('db_unread') : ''));
    b.onclick = () => switchTo(it.round);
    b.onkeydown = e => {
      const tabs = [...st.querySelectorAll('.db-sw')], k = tabs.indexOf(b);
      const to = e.key === 'ArrowRight' ? tabs[k + 1] : e.key === 'ArrowLeft' ? tabs[k - 1] : e.key === 'Home' ? tabs[0] : e.key === 'End' ? tabs[tabs.length - 1] : null;
      if (!to) return;
      e.preventDefault(); e.stopPropagation(); to.focus(); switchTo(to.dataset.round);
    };
    st.append(b);
  });
}
// 切换历史局：--d-fast 交叉淡入，不重播进入动效
async function switchTo(round) {
  if (!round || round === S.round) return;
  finishEntry(); tip(null);
  const old = els.body;
  if (!(await load(round))) return;
  S.pin = null; S.focus = null; S.cmp = []; S.cmpMode = false; S.hidden.clear();
  const fresh = render({swap: true});
  if (!fresh) { render({}); return; }
  old.replaceWith(fresh); els.body = fresh;
  renderStrip(); syncAllLabel();
  if (lvl() === 'off') return;
  const dur = lvl() === 'full' ? D('fast') : D('lite');
  const ghost = old; ghost.classList.add('db-ghost'); ghost.setAttribute('aria-hidden', 'true'); ghost.inert = true;
  els.stage.append(ghost);
  const a1 = ghost.animate([{opacity: 1}, {opacity: 0}], {duration: dur, easing: EC('out'), fill: 'forwards'});
  const a2 = fresh.animate([{opacity: 0}, {opacity: 1}], {duration: dur, easing: EC('out'), fill: 'backwards'});
  const me = {anims: [a1, a2], settle: () => ghost.remove()};
  S.entry = me;
  Promise.all([a1.finished, a2.finished].map(p => p.catch(() => {}))).then(() => { if (S.entry === me) { S.entry = null; ghost.remove(); a1.cancel(); } });
}
function showRecap(on) {
  finishEntry();
  S.view = on ? 'recap' : 'debrief';
  els.rcv.hidden = !on; els.stage.hidden = on; els.strip.hidden = on || !((S.list && S.list.items) || []).length || S.list.items.length < 2;
  if (on) {
    els.rcb.replaceChildren();
    const M = model(S.data);
    W.renderRecap(els.rcb, M.g, {highlight: new Set(M.ps.filter(p => p.me).map(p => p.name))});
    els.back.focus({preventScroll: true});
  } else {
    els.rcb.replaceChildren();
    const b = panel.querySelector('.db-full'); if (b) b.focus({preventScroll: true});
  }
  fit();
}

// ---------------------------------------------------------------- 面板主体
function buildBody(body, M) {
  body.append(summary(M));
  const folds = h('div', 'db-folds');
  const mk = (key, title, sum, build, onFirst, extra) => {
    const f = R().fold(key, title, sum, build, onFirst, extra, OPEN);
    f.el._f = f; f.el.classList.add('db-fold');
    f.btn.addEventListener('click', () => { syncAllLabel(); fit(); });
    return f;
  };
  // 1440 两列：雷达 | 名次表；时间轴全宽；压注 2/3 | 币榜 1/3；队友折页一行三个；记分板全宽（960 单列）
  const pairA = h('div', 'db-pair a'), pairB = h('div', 'db-pair b');
  const fr = mk('radar', t('db_radar'), radarSum(M), b => buildRadar(b, M), animate => radarFirst(animate));
  const fk = mk('ranks', t('db_ranks'), ranksSum(M), b => buildRanks(b, M));
  pairA.append(fr.el, fk.el);
  const ft = mk('thread', t('db_thread'), threadSum(M), b => buildThread(b, M));
  const fb = mk('bets', t('db_bets'), betsSum(M), b => buildBets(b, M));
  const fo = mk('board', t('db_board'), boardSum(M), b => buildBoard(b, M));
  pairB.append(fb.el, fo.el);
  const mates = h('div', 'db-mates');
  M.mates.forEach(m => {
    const ti = h('span', 'db-mt'); ti.append(button(m.slot, m.me), nameEl(m.name, m.me, 'm16'));
    const f = mk('mate:' + (m.pid || 'i' + m.idx), ti, mateSum(m), b => buildMate(b, M, m));
    f.el.dataset.slot = m.slot; f.btn.setAttribute('aria-label', `${m.name} · ${mateSum(m)}`);
    mates.append(f.el);
  });
  const fs = mk('board_full', t('db_scoreboard'), t('db_sb_sum', {n: M.n}), b => buildScoreboard(b, M));
  // R210：评分排名图 | 全队评分曲线（与 Discord 同一张图，后端 charts.py 画）；全场排名折页；本局成就收到最底下
  const extra = [];
  let trendsFold = null;
  const pairC = h('div', 'db-pair c');
  if (M.sv >= 3) {
    const fc = mk('rankchart', t('db_rankchart'), t('db_rankchart_sum', {n: M.mates.length}), b => buildChart(b, M, 'rank'));
    pairC.append(fc.el);
    extra.push(fc);
    // 领先曲线只有召唤师峡谷有；大乱斗 / 斗魂不显示这一块（峡谷缺时间线 → 折页里写粉笔批注）
    const prof = ((M.g.s8 || {}).profile) || (M.arena ? 'arena' : 'sr');
    if (prof === 'sr') {
      const fv = mk('curve', t('db_curve'), M.six.curve ? t('db_curve_sum') : t('db_curve_none'), b => buildChart(b, M, 'curve'));
      pairC.append(fv.el);
      extra.push(fv);
      // 每人走势（v6.3：一张图、一个坐标系，面板自己画 SVG + 旁边一列开关；数据与 Discord 第二张图同一份）。没有时间线 → 不出这一块
      if (M.six.trend && (M.six.trend.lines || []).length) {
        const fw = mk('trends', t('db_trends'), t('db_trends_hint'), b => buildTrends(b, M));
        trendsFold = fw;
        extra.push(fw);
      }
    }
  }
  const fa = M.sv >= 3 ? mk('rank_all', t('db_rank_all'), t('db_rank_all_sum', {n: M.n}), b => buildRankAll(b, M)) : null;
  const nAch = M.mates.reduce((n, m) => n + (m.state === 'ok' ? (m.ach || []).length + (m.ach_more || 0) : 0), 0);
  const fh = mk('ach_all', t('db_ach_all'), t('db_ach_all_sum', {n: nAch}), b => buildAchAll(b, M));
  if (fa) extra.push(fa);
  extra.push(fh);
  folds.append(pairA, ...(pairC.childNodes.length ? [pairC] : []), ...(trendsFold ? [trendsFold.el] : []), ft.el, pairB, h('h3', 'db-sec', t('db_mates')), mates, fs.el,
    ...(fa ? [fa.el] : []), fh.el);
  body.append(folds);
  // 展开状态跨局保持：按记住的集合恢复（不动画）
  for (const f of [fr, fk, ft, fb, fo, fs, ...extra, ...[...mates.children].map(x => x._f)]) f.set(f.open(), false);
}

// ---- 概要块（唯一默认展开；名字 22px 600 是全面板最大的字）
function summary(M) {
  const box = h('section', 'db-sum'); box.setAttribute('aria-label', t('db_summary'));
  const list = h('div', 'db-rows');
  M.mates.forEach(m => {
    const p = M.ps[m.idx] || {}, s = m.summary || {};
    const row = h('div', 'db-row' + (m.me ? ' me' : '') + (S.focus === m.idx ? ' on' : ''));
    row.dataset.idx = m.idx; row.style.setProperty('--th', thr(m.slot));
    row.tabIndex = 0; row.setAttribute('role', 'button'); row.setAttribute('aria-pressed', String(S.focus === m.idx));
    const nm = h('div', 'nm'); nm.append(nameEl(m.name, m.me));
    if (m.me) nm.append(youTag());
    if (M.six.mvp === m.idx) nm.append(R().crown('mvp'));
    if (m.state !== 'ok') nm.append(stateTag(m));
    const sub = h('div', 'sub');
    const alive = num(s.alive) != null ? (s.alive_est ? '≈' : '') + F().dur(s.alive) : '';
    const al = h('span', null, t('db_alive', {v: alive})); if (s.alive_est) al.title = t('rc_est_tip');
    joinDots(sub, [champ(p), s.kda ? t('db_kda', {v: s.kda}) : '', num(s.kp) != null ? t('db_kp', {v: F().pct(s.kp)}) : '',
      M.sv >= 3 && num((M.six.total || [])[m.idx]) != null ? t('db_total', {v: R().disp(M.six.total[m.idx]), r: (M.six.trank || [])[m.idx] || '–'})
        : num(s.rank_sum) != null ? t('db_rank_sum', {n: s.rank_sum}) : '', alive ? al : '']);
    const mid = h('div', 'mid'); mid.append(nm, sub);
    // 这名玩家的短评（和 Discord 整卡上他那一行、语音播报是同一句）：行内第三层，一行，放不下省略、悬停看全文；没有就不出这一层
    const cm = String((p.cm || {})[typeof LANG !== 'undefined' && LANG === 'zh' ? 'zh' : 'en'] || '').trim();
    if (cm) {
      const c = h('div', 'db-cm'), q = h('i', 'q', '“'); q.setAttribute('aria-hidden', 'true');
      const tx = h('span', 'tx', cm); c.title = cm; c.append(q, tx); mid.append(c);
    }
    const end = h('div', 'end');
    const coinShown = m.coin != null || (num(s.net) || 0) !== 0;
    if (coinShown) { const n = coinAmt(num(s.net) || 0); n.classList.add('net'); n.title = t('db_net_tip'); end.append(n); }
    if (m.state === 'ok') end.append(h('small', null, t('db_counts', {a: s.ach_n || 0, b: s.title_n || 0})));
    const bar = h('i', 'db-bar');
    row.append(bar, button(m.slot, m.me, 24), mid, end);
    row.setAttribute('aria-label', `${m.name}${m.me ? ' · ' + t('rc_you') : ''} · ${sub.textContent}${cm ? ' · ' + cm : ''}${coinShown ? ' · ' + F().sgn(s.net || 0) : ''}`);
    const go = () => setFocus(S.focus === m.idx ? null : m.idx);
    row.onclick = go; row.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } };
    // round 4：行下面一条评分条 → 点开 = 各维度的横条 → 再点某一维 = 它的小项（名称 · 原始数值 · 小项分）
    const pl = h('div', 'db-pl'); pl.style.setProperty('--th', thr(m.slot)); pl.append(row);
    const dd = drill(M, m); if (dd) pl.append(dd.bar, dd.body);
    list.append(pl);
  });
  box.append(list);
  box.append(firsts(M));
  return box;
}
// 聚焦一个人：概要行按下、雷达里他的线加粗置顶、时间轴他那条线高亮、名次表他那行描边（"同一个人的线贯穿全面板"）
function setFocus(idx) {
  S.focus = idx;
  panel.querySelectorAll('.db-row').forEach(r => { const on = +r.dataset.idx === idx; r.classList.toggle('on', on); r.setAttribute('aria-pressed', String(on)); });
  panel.querySelectorAll('[data-pidx]').forEach(r => r.classList.toggle('focus', idx != null && +r.dataset.pidx === idx));
  if (S.radar) S.radar.setFocus(idx == null ? null : String(idx));
  if (S.tl) S.tl.focusRow(idx);
}
// 全场第一：六个标签（第一是开黑成员 → 他的线色竖线 + 正文色；敌方 / 路人 → 整块 --muted）
function firsts(M) {
  const wrap = h('div', 'db-firsts');
  const head = h('div', 'db-fh'); head.append(h('span', 'k', t('db_firsts')));
  let ours = 0;
  const grid = h('div', 'db-fg');
  M.axes.forEach((k, j) => {
    if ((M.six.na || []).includes(k)) return;
    let idx = (M.six.first || {})[k]; const tie = Array.isArray(idx) && idx.length > 1; if (Array.isArray(idx)) idx = idx[0];
    const p = M.ps[idx]; if (!p) return;
    const mate = M.mateOfIdx.get(idx);
    if (mate) ours++;
    const tg = h('div', 'db-first' + (mate ? ' ours' : ' them')); if (mate) tg.style.setProperty('--th', thr(mate.slot));
    const v = ((M.six.values || [])[idx] || [])[j];
    const cell = h('span', 'one', '1'); cell.setAttribute('aria-hidden', 'true');
    const ax = h('span', 'ax'); ax.append(R().axisGlyph(k, M.nv), h('span', null, R().axisName(k, M.nv)));
    const nm = h('b', 'who', mate ? p.name : (p.name || champ(p))); nm.title = `${p.name} · ${champ(p)}`;
    tg.append(cell, ax, nm, h('span', 'v num', R().rawValue(k, v, M.nv, M.est.has(String(idx)), M.rated)));
    if (tie) tg.append(h('small', 'tie', t('db_tie')));
    tg.setAttribute('aria-label', `${R().axisName(k, M.nv)} · ${p.name} · ${R().rawValue(k, v, M.nv, M.est.has(String(idx)), M.rated)}`);
    grid.append(tg);
  });
  if (ours >= 4) head.append(h('span', 'db-took', t('db_took', {n: ours})));
  const me = M.six.mvp_enemy, pe = M.ps[me];
  if (pe && me >= 0) {
    const l = h('span', 'db-emvp'); l.append(R().crown('lose'), h('span', null, t('db_emvp', {n: pe.name, c: champ(pe)})));
    head.append(l);
  }
  wrap.append(head, grid);
  return wrap;
}

// ---- 折页摘要（收起时一句话）
function myIdx(M) { return M.me ? M.me.idx : -1; }
function radarSum(M) {
  const r = (M.six.ranks || [])[myIdx(M)]; if (!r) return t('db_radar_sum0', {n: M.mates.length});
  let j = -1; r.forEach((x, i) => { if (x > 0 && (j < 0 || x < r[j])) j = i; });          // 名次 0 = 本局不计的维
  if (j < 0) return t('db_radar_sum0', {n: M.mates.length});
  return t('db_radar_sum', {n: M.mates.length, ax: R().axisName(M.axes[j], M.nv), r: r[j]});
}
function ranksSum(M) {
  if (M.sv >= 3) {                                                // R210：总分最高的开黑成员
    let top = null; M.mates.forEach(m => { const v = num((M.six.total || [])[m.idx]); if (v != null && (!top || v > top.v)) top = {m, v}; });
    return top ? t('db_ranks_sum3', {n: top.m.name, v: R().disp(top.v), r: (M.six.trank || [])[top.m.idx] || '–'}) : '';
  }
  let best = null; M.mates.forEach(m => { const s = (m.summary || {}).rank_sum; if (num(s) != null && (!best || s < best.s)) best = {m, s}; });
  return best ? t('db_ranks_sum', {n: best.m.name, s: best.s}) : '';
}
function threadSum(M) {
  const th = M.g.thread;
  if (!Array.isArray(th) || !th.length) return t('db_thread_none_s');
  const kills = th.filter(e => e[1] === 'kill' && e[2] === M.myTeam).length;
  const kp = M.me && M.me.summary ? F().pct(M.me.summary.kp) : '';
  return t('db_thread_sum', {k: kills, kp});
}
function betsSum(M) {
  const mk = ((M.d.bets || {}).markets || []).filter(m => (m.lines || []).length), du = (M.d.duels || []).filter(Boolean);
  if (!mk.length && !du.length) return t('db_no_bets');
  const net = M.me && M.me.summary ? M.me.summary.net : 0;
  const parts = [];
  const first = mk.find(m => (m.winners || []).length);
  if (first) parts.push(t('db_bets_won', {m: t('bet_mkt_' + first.id), w: first.winners.map(p => pname(M, p)).filter(Boolean).join(listSep())}));
  else if (mk.length && mk.every(m => m.refund || m.void)) parts.push(t('db_refund_all'));
  if (du.length) parts.push(t('db_duels_n', {n: du.length}));
  parts.push(t('db_me_net', {x: F().sgn(net || 0)}));
  return parts.join(' · ');
}
function boardSum(M) {
  const b = M.d.board;
  if (!b || !M.me) return t('db_board_need');
  const a = (b.before || []).find(r => r.pid === M.me.pid), z = (b.after || []).find(r => r.pid === M.me.pid);
  if (!a || !z || a.bal == null || z.bal == null) return t('db_board_hidden_s');
  return z.rank < a.rank ? t('db_board_up', {r: z.rank}) : z.rank > a.rank ? t('db_board_down', {r: z.rank}) : t('db_board_keep', {r: z.rank});
}
function mateSum(m) {
  if (m.state !== 'ok') return t('debrief_state_' + (STATES.includes(m.state) ? m.state : 'missing'));
  const ach = m.ach || [], prism = ach.filter(a => a.rarity === 'prism').length, n = ach.length + (m.ach_more || 0);
  const tn = (m.summary || {}).title_n || 0;                     // 与概要行同一个数（后端 summary.title_n）
  return [prism ? t('db_ach_n_p', {n, p: prism}) : t('db_ach_n', {n}), tn ? t('db_title_n', {n: tn}) : ''].filter(Boolean).join(' · ');
}

// ---- 雷达（RECAP.radar 多人交互版）
function buildRadar(b, M) {
  const wrap = h('div', 'db-radar');
  const legend = h('div', 'db-spools'); legend.setAttribute('role', 'group'); legend.setAttribute('aria-label', t('db_radar_legend'));
  const area = h('div', 'db-rarea');
  const svg = document.createElementNS(NS, 'svg');
  const series = M.mates.filter(m => (M.six.norm || [])[m.idx]).map(m => ({key: String(m.idx), label: m.name, thread: m.slot, color: PCOL.get(m.slot) || '', me: !!m.me,
    values: M.six.values[m.idx], norm: M.six.norm[m.idx], ranks: M.six.ranks[m.idx]}));
  const api = R().radar(svg, series, {interactive: true, size: 400, nv: M.nv, n: M.n, est: M.est, rated: M.rated, axes: M.axes});
  svg.classList.add('db-rsvg');
  // 顶点说明：把 <title> 换成同一个浮动说明（悬停 = tooltip，键盘 = 读屏）
  svg.querySelectorAll('.eye').forEach((e, i) => { const tt = e.querySelector('title'); e.dataset.tip = tt ? tt.textContent : ''; if (tt) tt.remove(); e.dataset.j = i % M.axes.length; });
  svg.addEventListener('pointerover', e => { const eye = e.target.closest('.eye'); if (eye) tip(eye.dataset.tip, e.clientX, e.clientY); });
  svg.addEventListener('pointerout', e => { if (e.target.closest('.eye')) tip(null); });
  area.append(svg);
  S.radar = Object.assign(api, {svg, series});
  // 线轴图例：点 = 显示 / 隐藏；Shift+点两个（或"对比"后依次点两个）= 两人对比；←/→ 逐轴读数
  const tools = h('div', 'db-rtools');
  const cmpB = btn('db-chip', t('db_compare')); cmpB.setAttribute('aria-pressed', 'false');
  const tblB = btn('db-chip', t('db_table')); tblB.setAttribute('aria-pressed', String(S.rdTable));
  tools.append(cmpB, tblB);
  const spools = series.map(s => {
    const m = M.mateOfIdx.get(+s.key);
    const sp = btn('db-spool'); sp.dataset.key = s.key; sp.setAttribute('aria-pressed', 'true');
    sp.append(button(m.slot, m.me, 18), nameEl(m.name, m.me));
    sp.title = t('db_spool_tip');
    let axis = -1;
    sp.onclick = e => {
      if (e.shiftKey || S.cmpMode) { pickCompare(s.key); return; }
      const off = !S.hidden.has(s.key); if (off) S.hidden.add(s.key); else S.hidden.delete(s.key);
      sp.setAttribute('aria-pressed', String(!off));
      const g = svg.querySelector(`.sr[data-key="${s.key}"]`); if (g) g.style.display = off ? 'none' : '';
    };
    sp.onkeydown = e => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault(); e.stopPropagation();
      axis = (axis + (e.key === 'ArrowRight' ? 1 : M.axes.length - 1)) % M.axes.length;
      const eye = svg.querySelectorAll(`.sr[data-key="${s.key}"] .eye`)[axis];
      if (!eye) return;
      const r = eye.getBoundingClientRect(); tip(eye.dataset.tip, r.left + r.width / 2, r.top); say(eye.dataset.tip);
    };
    sp.onblur = () => tip(null);
    legend.append(sp);
    return sp;
  });
  const pickCompare = key => {
    if (S.cmp.includes(key)) S.cmp = S.cmp.filter(k => k !== key); else S.cmp = [...S.cmp, key].slice(-2);
    spools.forEach(sp => sp.classList.toggle('pick', S.cmp.includes(sp.dataset.key)));
    if (S.cmp.length === 2) { api.setCompare(S.cmp); say(t('db_cmp_on', {a: pname2(M, S.cmp[0]), b: pname2(M, S.cmp[1])})); }
    else api.setCompare(null);
  };
  cmpB.onclick = () => {
    S.cmpMode = !S.cmpMode; cmpB.setAttribute('aria-pressed', String(S.cmpMode));
    if (!S.cmpMode) { S.cmp = []; spools.forEach(sp => sp.classList.remove('pick')); api.setCompare(null); }
    say(t(S.cmpMode ? 'db_cmp_hint' : 'db_cmp_off'));
  };
  const table = h('div', 'db-rtable');
  tblB.onclick = () => { S.rdTable = !S.rdTable; tblB.setAttribute('aria-pressed', String(S.rdTable)); area.hidden = S.rdTable; table.hidden = !S.rdTable; if (S.rdTable && !table.firstChild) fillTable(); fit(); };
  const fillTable = () => {
    const tb = h('table', 'db-tbl'); const tr0 = h('tr'); tr0.append(h('th', null, t('rc_c_player')));
    M.axes.forEach(k => tr0.append(h('th', null, R().axisName(k, M.nv)))); tb.append(h('thead')); tb.tHead.append(tr0);
    const tbd = h('tbody'); tb.append(tbd);
    series.forEach(s => {
      const m = M.mateOfIdx.get(+s.key), tr = h('tr'); const th = h('th'); th.append(nameEl(m.name, m.me)); tr.append(th);
      M.axes.forEach((k, j) => tr.append(h('td', 'num', `${R().rawValue(k, s.values[j], M.nv, M.est.has(s.key), M.rated)} · #${s.ranks[j]}`)));
      tbd.append(tr);
    });
    table.append(tb);
  };
  table.hidden = !S.rdTable; area.hidden = S.rdTable; if (S.rdTable) fillTable();
  const side = h('div', 'db-rside'); side.append(legend, tools);
  wrap.append(h('p', 'db-hint', t('db_radar_hint')), area, table, side);
  b.append(wrap);
  if (S.focus != null) api.setFocus(String(S.focus));
}
const pname2 = (M, key) => (M.mateOfIdx.get(+key) || {}).name || '';
// 第二节拍：第一次展开雷达才走线（420ms，所有线同时）；进入分镜还没结束就等它（≥ 面板抬起之后），保证同一时刻一个主角
function radarFirst(animate) {
  if (!animate || !S.radar || lvl() !== 'full') return false;
  const go = () => S.radar && S.radar.draw(D('enter'));
  const e = S.entry;
  if (e && e.anims.length) Promise.all(e.anims.slice(0, 1).map(a => a.finished.catch(() => {}))).then(go); else go();
  return true;
}

// ---- 六维名次表（两队各一张；我方在上；开黑成员行首线色竖条；悬停行 = 雷达里他的线加粗）
function buildRanks(b, M) {
  const box = h('div', 'db-ranks');
  const teams = [...(M.g.teams || [])].sort((a, c) => (c.mine ? 1 : 0) - (a.mine ? 1 : 0));
  const showAll = !M.arena || S.allTeams;
  let base = 0; const offs = new Map(); (M.g.teams || []).forEach(tm => { offs.set(tm, base); base += (tm.players || []).length; });
  teams.forEach((tm, ti) => {
    if (!showAll && !tm.mine) return;
    const tb = h('div', 'db-rt ' + (tm.mine ? 'us' : 'them')); tb.setAttribute('role', 'table');
    const hd = h('div', 'db-rth'); hd.setAttribute('role', 'row');
    const c0 = h('span', 'k'); c0.setAttribute('role', 'columnheader');
    c0.append(h('b', null, M.arena ? (tm.mine ? t('rc_squad_me') : t('rc_squad_n', {n: ti + 1})) : t(tm.mine ? 'rc_team_us' : 'rc_team_them')), h('span', 'wl', t(tm.win ? 'hof_win' : 'hof_lose')));
    const c1 = h('span', 'cap'); c1.setAttribute('role', 'columnheader'); c1.append(h('span', null, t('rc_six_cap')));
    const gl = h('span', 'gls'); M.axes.forEach(k => { const g = h('span', 'gh'); g.title = R().axisName(k, M.nv); g.append(R().axisGlyph(k, M.nv)); gl.append(g); }); c1.append(gl);
    const c2 = h('span', 'sumh', t(M.sv >= 3 ? 'db_total_h' : 'db_rsum')); c2.setAttribute('role', 'columnheader');
    hd.append(c0, c1, c2); tb.append(hd);
    (tm.players || []).forEach((p, j) => {
      const idx = offs.get(tm) + j, mate = M.mateOfIdx.get(idx);
      const r = h('div', 'db-rr' + (mate ? ' party' : '') + (p.me ? ' me' : '')); r.setAttribute('role', 'row'); r.dataset.pidx = idx;
      if (mate) r.style.setProperty('--th', thr(mate.slot));
      const who = h('span', 'who'); who.setAttribute('role', 'cell');
      who.append(h('i', 'db-bar'), R().posIcon(p.pos), nameEl(p.name, p.me));
      if (M.six.mvp === idx) who.append(R().crown('mvp')); else if (M.six.mvp_enemy === idx) who.append(R().crown('lose'));
      who.append(h('span', 'ch', champ(p)));
      const cells = h('span', 'cells'); cells.setAttribute('role', 'cell');
      R().sixCells(cells, p.ranks, {size: 22, n: M.n, nv: M.nv, axes: M.axes});
      // R210（sv 3）：最后一列是总分（全场名次的依据）；旧记录仍是名次和
      const sum = M.sv >= 3 ? R().disp(+(M.six.total || [])[idx] || 0) : M.axes.reduce((s, k) => s + (+((p.ranks || {})[k]) || 0), 0);
      const sc = h('span', 'sum num', String(sum)); sc.setAttribute('role', 'cell');
      r.append(who, cells, sc);
      r.onpointerenter = () => { if (S.radar && mate) S.radar.setFocus(String(idx)); };
      r.onpointerleave = () => { if (S.radar) S.radar.setFocus(S.focus == null ? null : String(S.focus)); };
      if (S.focus === idx) r.classList.add('focus');
      tb.append(r);
    });
    box.append(tb);
  });
  if (M.arena) {
    const more = btn('db-chip', S.allTeams ? t('db_teams_less') : t('db_teams_all', {n: (M.g.teams || []).length}));
    more.onclick = () => { S.allTeams = !S.allTeams; b.replaceChildren(); buildRanks(b, M); fit(); };
    box.append(more);
  }
  b.append(box);
}

// ---- 缝线时间轴（E.9b §4；只画我方开黑成员；资源道在最上）
function buildThread(b, M) {
  const th = M.g.thread;
  if (!Array.isArray(th) || !th.length) {                       // 本机没有实时事件：每人一条参团率横条
    const box = h('div', 'db-kp');
    box.append(h('p', 'db-note', t('db_thread_none')));
    M.mates.forEach(m => {
      const p = M.ps[m.idx] || {}, kp = num((M.d.kp || {})[m.idx]) ?? num(p.kp) ?? 0;
      const r = h('div', 'db-kpr'); r.style.setProperty('--th', thr(m.slot)); r.dataset.pidx = m.idx;
      const bar = h('span', 'tr'); const f = h('i'); f.style.width = Math.round(Math.max(0, Math.min(1, kp)) * 100) + '%'; bar.append(f);
      const hd = h('span', 'hd'); hd.append(R().posIcon(p.pos), nameEl(m.name, m.me));
      r.append(hd, bar, h('span', 'v num', F().pct(kp)));
      box.append(r);
    });
    b.append(box); S.tl = null; return;
  }
  const box = h('div', 'db-tlw');
  const tools = h('div', 'db-rtools');
  const listB = btn('db-chip', t('db_ev_list')); listB.setAttribute('aria-pressed', String(S.tlTable));
  tools.append(listB);
  const grid = h('div', 'db-tlg');
  const heads = h('div', 'db-tlh'), plot = h('div', 'db-tlp');
  grid.append(heads, plot);
  const table = h('div', 'db-evl');
  box.append(h('p', 'db-hint', t('db_thread_hint')), grid, table, tools);
  b.append(box);
  const tl = timeline(M, heads, plot);
  S.tl = tl;
  const fillList = () => {
    const tb = h('table', 'db-tbl'); const tr0 = h('tr'); tr0.append(h('th', null, t('db_ev_time')), h('th', null, t('db_ev_what')));
    tb.append(h('thead')); tb.tHead.append(tr0); const tbd = h('tbody'); tb.append(tbd);
    tl.events.forEach(ev => { const tr = h('tr'); tr.append(h('td', 'num', F().clock(ev.t)), h('td', null, ev.text)); tbd.append(tr); });
    table.append(tb);
  };
  listB.onclick = () => { S.tlTable = !S.tlTable; listB.setAttribute('aria-pressed', String(S.tlTable)); grid.hidden = S.tlTable; table.hidden = !S.tlTable; if (S.tlTable && !table.firstChild) fillList(); fit(); };
  grid.hidden = S.tlTable; table.hidden = !S.tlTable; if (S.tlTable) fillList();
}
function evText(M, e) {
  const [tm, kind, team, actor, assists, victim, fl] = e;
  const at = F().clock(tm), A = who(M, actor), V = who(M, victim);
  if (kind === 'kill') {
    if (actor < 0 || !A) return t('db_ev_killed_by', {t: at, v: V, by: t('db_by_' + (fl && ['turret', 'minion', 'monster'].includes(fl.by) ? fl.by : 'other'))});
    const as = (assists || []).map(i => who(M, i)).filter(Boolean);
    return as.length ? t('db_ev_kill_as', {t: at, a: A, v: V, as: as.join(listSep())}) : t('db_ev_kill', {t: at, a: A, v: V});
  }
  if (kind === 'multi') return t('db_ev_multi', {t: at, a: A, n: t('db_multi_' + Math.min(5, Math.max(2, (fl && fl.n) || 2)))});
  const side = t(team === M.myTeam ? 'rc_us' : 'rc_them');
  if (kind === 'ace') return t('db_ev_ace', {t: at, s: side});
  const obj = t('db_obj_' + kind);
  const base = A ? t('db_ev_obj_by', {t: at, s: side, o: obj, a: A}) : t('db_ev_obj', {t: at, s: side, o: obj});
  return fl && fl.steal ? base + ' · ' + t('db_steal') : base;
}
// 时间轴 SVG：资源道 24 + 每人一条线 32 + 刻度 20。标记都是 <use> 引用同一组 <symbol>；悬停 / 键盘 = 同一针穿过的几条线一起亮
function timeline(M, heads, plot) {
  const ROW = 32, LANE = 24, AX = 20, len = Math.max(60, +M.g.len || 0);
  const rows = M.mates.map(m => m.idx);
  const rowOf = new Map(rows.map((idx, i) => [idx, i]));
  const raw = (M.g.thread || []).filter(e => OBJ_KINDS.has(e[1]) || e[1] === 'multi' || (e[1] === 'kill' && (rowOf.has(e[3]) || rowOf.has(e[5]) || (e[4] || []).some(i => rowOf.has(i)))));
  const events = raw.map((e, i) => ({i, e, t: +e[0] || 0, text: evText(M, e)})).filter(x => x.e[1] !== 'multi' || rowOf.has(x.e[3]));
  const H = LANE + ROW * rows.length + AX;
  heads.replaceChildren(); heads.style.setProperty('--rows', rows.length);
  const lh = h('div', 'lane', t('db_lane')); heads.append(lh);
  M.mates.forEach(m => {
    const p = M.ps[m.idx] || {}, r = h('div', 'rh'); r.dataset.pidx = m.idx; r.style.setProperty('--th', thr(m.slot));
    r.append(h('i', 'db-bar'), R().posIcon(p.pos), nameEl(m.name, m.me), h('span', 'kp num', F().pct(num((M.d.kp || {})[m.idx]) ?? p.kp)));
    heads.append(r);
  });
  const api = {events, host: plot, w: 0, focusRow: () => {}, highlight: () => {}, rebuild: () => {}};
  const draw = () => {
    plot.replaceChildren();
    const Wd = Math.max(320, plot.clientWidth || 640); api.w = plot.clientWidth;
    const PADL = 10, PADR = 14, x = s => PADL + (Wd - PADL - PADR) * Math.min(1, Math.max(0, s / len));
    const svg = sv('svg', {viewBox: `0 0 ${Wd} ${H}`, width: Wd, height: H, class: 'db-tl', tabindex: 0, role: 'group', 'aria-label': t('db_thread_aria')});
    const defs = sv('defs', {}, svg);
    // 符号：针（针眼朝上，针尖扎进线里，RECAP.needleHead 同一字形）、回针、漏针的空针眼、助攻针脚、十字绣 X
    const sym = (id, vb) => sv('symbol', {id, viewBox: vb, overflow: 'visible'}, defs);
    R().needleHead(sym('db-s-ndl', '-6 -13 12 14'), 0, -12.2, 1.1, 90);
    sv('line', {x1: -3, x2: 3, y1: 0, y2: 0, class: 'bk'}, sym('db-s-back', '-4 -2 8 4'));
    sv('circle', {cx: 0, cy: 0, r: 2, class: 'eyeo'}, sym('db-s-miss', '-3 -3 6 6'));
    sv('line', {x1: -2, x2: 2, y1: 2, y2: -2, class: 'as'}, sym('db-s-as', '-3 -3 6 6'));
    // 刻度：每 5 分钟一条粉笔线
    const grid = sv('g', {class: 'ticks'}, svg);
    for (let m = 5; m * 60 < len; m += 5) {
      const xx = r1(x(m * 60));
      sv('line', {x1: xx, x2: xx, y1: LANE - 4, y2: H - AX + 2, class: 'tk'}, grid);
      sv('text', {x: xx, y: H - 6, 'text-anchor': 'middle', class: 'tt'}, grid).textContent = String(m);
    }
    sv('line', {x1: PADL, x2: Wd - PADR, y1: LANE - 4, y2: LANE - 4, class: 'lane'}, svg);
    const marks = sv('g', {class: 'marks'}, svg);
    const byRow = rows.map(() => []), laneEv = [];
    const put = (row, ev, xx, node) => { node.setAttribute('data-e', ev.i); (row < 0 ? laneEv : byRow[row]).push({x: xx, ev}); };
    // 线：每人一条 running stitch（线色），阵亡处漏一针（空 4px，两端不画线头）
    rows.forEach((idx, r) => {
      const cy = LANE + ROW * r + ROW / 2, m = M.mateOfIdx.get(idx);
      const deaths = events.filter(ev => ev.e[1] === 'kill' && ev.e[5] === idx).map(ev => x(ev.t)).sort((a, c) => a - c);
      const g = sv('g', {class: 'tlr', 'data-pidx': idx}, marks); g.style.setProperty('--th', thr(m.slot));
      let from = PADL;
      for (const dx of deaths) { if (dx - 2 > from) sv('line', {x1: r1(from), x2: r1(dx - 2), y1: cy, y2: cy, class: 'thr' + (m.me ? ' me' : '')}, g); from = dx + 2; }
      if (Wd - PADR > from) sv('line', {x1: r1(from), x2: Wd - PADR, y1: cy, y2: cy, class: 'thr' + (m.me ? ' me' : '')}, g);
      g._cy = cy;
    });
    const rowG = rows.map(idx => marks.querySelector(`.tlr[data-pidx="${idx}"]`));
    // 同一行 1 秒内的击杀合并成一根带计数的针
    const lastKill = rows.map(() => null);
    for (const ev of events) {
      const [, kind, team, actor, assists, victim, fl] = ev.e, xx = x(ev.t);
      if (kind === 'kill') {
        if (rowOf.has(actor) && team === M.myTeam) {
          const r = rowOf.get(actor), g = rowG[r], cy = g._cy, lk = lastKill[r];
          if (lk && ev.t - lk.t <= 1) { lk.n++; lk.cnt.textContent = '×' + lk.n; put(r, ev, lk.x, lk.node); continue; }
          const k = sv('g', {class: 'mk kill'}, g);
          sv('use', {href: '#db-s-back', x: r1(xx - 4), y: cy - 2, width: 8, height: 4}, k);
          sv('use', {href: '#db-s-ndl', x: r1(xx - 6), y: cy - 13, width: 12, height: 14}, k);
          const cnt = sv('text', {x: r1(xx + 5), y: cy - 9, class: 'cnt'}, k);
          lastKill[r] = {t: ev.t, n: 1, x: xx, node: k, cnt};
          put(r, ev, xx, k);
        }
        for (const a of assists || []) if (rowOf.has(a)) { const r = rowOf.get(a), g = rowG[r]; const u = sv('use', {href: '#db-s-as', x: r1(xx - 3), y: g._cy - 3, width: 6, height: 6, class: 'mk as'}, g); put(r, ev, xx, u); }
        if (rowOf.has(victim)) {
          const r = rowOf.get(victim), g = rowG[r], cy = g._cy;
          const k = sv('g', {class: 'mk miss'}, g);
          sv('use', {href: '#db-s-miss', x: r1(xx - 3), y: cy - 3, width: 6, height: 6}, k);
          if (actor < 0 && fl && ['turret', 'minion', 'monster'].includes(fl.by)) sv('text', {x: r1(xx), y: cy + 12, 'text-anchor': 'middle', class: 'by'}, k).textContent = t('db_by_s_' + fl.by);
          put(r, ev, xx, k);
        }
      } else if (kind === 'multi') {
        const r = rowOf.get(actor), g = rowG[r], cy = g._cy, n = Math.min(5, (fl && fl.n) || 2);
        if (n < 3) continue;                                     // 十字绣 X 只给三杀 / 四杀 / 五杀
        const k = sv('g', {class: 'mk multi n' + n}, g);
        const s = 4;
        sv('path', {d: `M${r1(xx - s)} ${cy - s}L${r1(xx + s)} ${cy + s}M${r1(xx + s)} ${cy - s}L${r1(xx - s)} ${cy + s}`, class: 'x'}, k);
        sv('text', {x: r1(xx + 7), y: cy + 11, class: 'xl'}, k).textContent = t('db_multi_' + n);
        put(r, ev, xx, k);
      } else {
        const k = sv('g', {class: 'mk obj ' + (team === M.myTeam ? 'us' : 'them') + (fl && fl.steal ? ' steal' : '')}, marks);
        const gl = R().evGlyph(kind === 'horde' ? 'horde' : kind);
        if (gl) { const tr = sv('g', {transform: `translate(${r1(xx - 6)} 4)`}, k); while (gl.firstChild) tr.append(gl.firstChild); }
        if (fl && fl.steal) {                                     // 抢夺：钩针形外框 + 小字"抢"
          sv('path', {d: `M${r1(xx - 8)} 16V4.5a3.5 3.5 0 0 1 7 0`, class: 'hook'}, k);
          sv('text', {x: r1(xx + 8), y: 13, class: 'st'}, k).textContent = t('db_steal_s');
        }
        put(-1, ev, xx, k);
      }
    }
    // 交互：一个 pointermove（按 x 二分找最近的标记），点击固定，←/→ 逐个事件
    const all = [...laneEv, ...byRow.flat()].sort((a, c) => a.ev.t - c.ev.t);
    const order = [...new Map(all.map(o => [o.ev.i, o])).values()];
    const nearest = (list, px) => {
      if (!list.length) return null;
      let lo = 0, hi = list.length - 1; const L = [...list].sort((a, c) => a.x - c.x);
      while (lo < hi) { const mid = (lo + hi) >> 1; if (L[mid].x < px) lo = mid + 1; else hi = mid; }
      const c = [L[lo], L[lo - 1]].filter(Boolean).sort((a, c2) => Math.abs(a.x - px) - Math.abs(c2.x - px))[0];
      return c && Math.abs(c.x - px) <= 8 ? c : null;
    };
    const hl = (evi, keep) => {
      svg.querySelectorAll('.hl').forEach(n => n.classList.remove('hl'));
      svg.classList.toggle('focus', evi != null);
      if (evi == null) { if (keep) S.pin = null; tip(null); return; }
      svg.querySelectorAll(`[data-e="${evi}"]`).forEach(n => n.classList.add('hl'));
    };
    api.highlight = hl;
    const at = (cx, cy) => {
      const bx = svg.getBoundingClientRect(), px = (cx - bx.left) * (Wd / bx.width), py = (cy - bx.top) * (H / bx.height);
      const r = py < LANE ? -1 : Math.floor((py - LANE) / ROW);
      return nearest(r < 0 ? laneEv : byRow[r] || [], px);
    };
    svg.addEventListener('pointermove', e => {
      if (S.pin != null) return;
      const o = at(e.clientX, e.clientY);
      if (!o) { hl(null); return; }
      hl(o.ev.i); tip(o.ev.text, e.clientX, e.clientY);
    });
    svg.addEventListener('pointerleave', () => { if (S.pin == null) hl(null); });
    svg.addEventListener('click', e => {
      const o = at(e.clientX, e.clientY);
      if (!o || S.pin === o.ev.i) { S.pin = null; hl(null); return; }
      S.pin = o.ev.i; hl(o.ev.i); tip(o.ev.text, e.clientX, e.clientY); say(o.ev.text);
    });
    svg.addEventListener('keydown', e => {
      if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key) || !order.length) return;
      e.preventDefault(); e.stopPropagation();
      const k = S.tlCursor;
      S.tlCursor = e.key === 'Home' ? 0 : e.key === 'End' ? order.length - 1 : Math.max(0, Math.min(order.length - 1, k + (e.key === 'ArrowRight' ? 1 : -1)));
      const o = order[S.tlCursor]; S.pin = o.ev.i; hl(o.ev.i);
      const node = svg.querySelector(`[data-e="${o.ev.i}"]`), rr = node && node.getBoundingClientRect();
      if (rr) tip(o.ev.text, rr.left + rr.width / 2, rr.top);
      say(o.ev.text);
    });
    svg.addEventListener('blur', () => { if (S.pin == null) tip(null); });
    plot.append(svg);
    api.focusRow(S.focus);
  };
  api.focusRow = idx => { plot.querySelectorAll('.tlr').forEach(g => g.classList.toggle('focus', idx != null && +g.dataset.pidx === idx)); heads.querySelectorAll('.rh').forEach(r => r.classList.toggle('focus', idx != null && +r.dataset.pidx === idx)); };
  api.rebuild = draw;
  draw();
  return api;
}

// ---- SS币结算（每个盘口：结果句 + 两两转账 + 赢家毛赢 / 手续费 / 到手；单挑同格式；块尾手续费合计 + 我本局净额）
function flow(M, from, to, n, maxN) {
  // 转账 = 针领路的线（词汇表"价值流动"）：从付钱的人走向收钱的人，线粗按金额三档
  const r = h('div', 'db-flow');
  const tier = n >= maxN * .66 ? 3 : n >= maxN * .33 ? 2 : 1;
  const line = sv('svg', {viewBox: '0 0 120 14', width: 120, height: 14, class: 'db-thr w' + tier, 'aria-hidden': 'true', focusable: 'false'});
  sv('line', {x1: 2, x2: 104, y1: 9, y2: 9, class: 'st'}, line);
  R().needleHead(line, 104, 9, .95);
  sv('text', {x: 54, y: 5.5, 'text-anchor': 'middle', class: 'n'}, line).textContent = F().num(n);
  const fm = M.mateOfPid.get(from), tm = M.mateOfPid.get(to);
  r.append(nameEl(pname(M, from), fm && fm.me), line, nameEl(pname(M, to), tm && tm.me));
  r.setAttribute('aria-label', t('db_pay', {a: pname(M, from), b: pname(M, to), n: F().num(n)}));
  return r;
}
function winLines(M, lines, box) {
  (lines || []).filter(l => (+l.delta || 0) > 0).forEach(l => {
    const w = h('div', 'db-won'); const m = M.mateOfPid.get(l.pid);
    const gross = (+l.delta || 0) + (+l.fee || 0);
    w.append(nameEl(l.name || pname(M, l.pid), m && m.me));
    joinDots(w, [t('db_gross', {x: F().sgn(gross)}), t('db_fee', {x: F().sgn(-(+l.fee || 0))}), (() => { const s = h('span', 'net'); s.append(t('db_take') + ' ', amt(l.delta)); return s; })()]);
    box.append(w);
  });
}
function buildBets(b, M) {
  const box = h('div', 'db-bets');
  const mk = ((M.d.bets || {}).markets || []).filter(m => (m.lines || []).length), du = (M.d.duels || []).filter(Boolean);
  if (!mk.length && !du.length) { box.append(h('p', 'db-note', t('db_no_bets'))); b.append(box); return; }
  const maxN = Math.max(1, ...mk.flatMap(m => (m.pairs || []).map(p => +p[2] || 0)), ...du.flatMap(d => (d.pairs || []).map(p => +p[2] || 0)));
  mk.forEach(m => {
    const sec = h('div', 'db-mk');
    const hd = h('div', 'db-mkh');
    const g = sv('svg', {viewBox: '0 0 512 512', class: 'db-mg', 'aria-hidden': 'true', focusable: 'false'});
    const id = W.BADGE && BADGE.glyphId(MKT_GLYPH[m.id]); if (id) sv('use', {href: '#' + id + '-s'}, g);
    const res = m.void ? t('rc_bet_void') : m.refund ? t('rc_bet_refund') : (m.winners || []).length ? t('db_hit', {w: m.winners.map(p => pname(M, p)).filter(Boolean).join(listSep())}) : t('rc_bet_nowin');
    hd.append(g, h('b', 'mn', t('bet_mkt_' + m.id)), h('span', 'res', res));
    sec.append(hd);
    (m.pairs || []).forEach(p => sec.append(flow(M, p[0], p[1], +p[2] || 0, maxN)));
    winLines(M, m.lines, sec);
    if (m.refund || m.void) (m.lines || []).forEach(l => { const x = h('div', 'db-grey'); x.append(nameEl(l.name || pname(M, l.pid), (M.mateOfPid.get(l.pid) || {}).me), h('span', null, t('db_refunded', {x: F().num(l.stake)}))); sec.append(x); });
    box.append(sec);
  });
  du.forEach(d => {
    const sec = h('div', 'db-mk duel');
    const hd = h('div', 'db-mkh');
    const nm = R().names.fame(d.title) || '';
    hd.append(R().duelGlyph(12), h('b', 'mn', t('db_duel', {t: nm})));
    if (d.void) hd.append(h('span', 'res', t('rc_duel_void2')));
    else { const sc = Object.entries(d.scores || {}).map(([pid, s]) => `${pname(M, pid)} ${Array.isArray(s) ? s[0] : ''}`); hd.append(h('span', 'res', t('db_duel_scores', {s: sc.join(' : ')}))); }
    sec.append(hd);
    (d.pairs || []).forEach(p => sec.append(flow(M, p[0], p[1], +p[2] || 0, maxN)));
    winLines(M, d.lines, sec);
    if (!d.void && d.winner) { const own = h('div', 'db-own'); const rib = R().ribbon(nm, {h: 20, mine: (M.mateOfPid.get(d.winner) || {}).me, rarity: R().names.fameRarity(d.title), id: d.title});
      own.append(h('span', null, t('db_duel_own_a')), rib, h('span', null, t('db_duel_own_b')), nameEl(pname(M, d.winner), (M.mateOfPid.get(d.winner) || {}).me)); sec.append(own); }
    box.append(sec);
  });
  const fees = M.d.board && num(M.d.board.fees) != null ? M.d.board.fees
    : [...mk.flatMap(m => m.lines || []), ...du.flatMap(d => d.lines || [])].reduce((s, l) => s + (+l.fee || 0), 0);
  const tail = h('div', 'db-btail');
  tail.append(h('span', 'f', t('db_fees', {x: F().num(fees)})));
  const net = M.me && M.me.summary ? M.me.summary.net : 0;
  const me = h('span', 'me'); me.append(h('span', null, t('db_my_net')), coinAmt(net || 0));
  tail.append(me);
  box.append(tail);
  b.append(box);
}

// ---- 币榜变化（锁定时 → 结算后；名次变化文字 + 连接两列的细线：升 --ok、降 --danger、不变 --line）
function buildBoard(b, M) {
  const box = h('div', 'db-board');
  const bd = M.d.board;
  if (!bd) { box.append(h('p', 'db-note', t('db_board_need'))); b.append(box); return; }
  const before = bd.before || [], after = bd.after || [];
  const ROW = 28;
  const cols = h('div', 'db-bcols');
  const col = (title, rows, side) => {
    const c = h('div', 'db-bcol ' + side); c.append(h('div', 'hd', title));
    rows.forEach(r => {
      const m = M.mateOfPid.get(r.pid);
      const x = h('div', 'db-br' + (m && m.me ? ' me' : '')); x.dataset.pid = r.pid;
      x.append(h('span', 'rk num', String(r.rank)), nameEl(r.name || pname(M, r.pid), m && m.me), h('span', 'bal num' + (r.bal == null ? ' hid' : ''), r.bal == null ? t('pt_hidden_bal') : F().num(r.bal)));
      if (side === 'a') {
        const bf = before.find(z => z.pid === r.pid);
        const d = bf && bf.bal != null && r.bal != null ? bf.rank - r.rank : 0;
        x.append(h('span', 'mv ' + (d > 0 ? 'up' : d < 0 ? 'down' : 'zero'), d > 0 ? '↑' + d : d < 0 ? '↓' + -d : '–'));
        if (r.rank === 1 && r.bal != null && W.PARTYUI && PARTYUI.glyphs) x.append(PARTYUI.glyphs.spool());
        if (r.rank === rows.length && rows.length > 1 && r.bal != null && W.PARTYUI && PARTYUI.glyphs) x.append(PARTYUI.glyphs.looseEnd());
      }
      c.append(x);
    });
    return c;
  };
  const link = sv('svg', {class: 'db-links', width: 48, height: ROW * Math.max(before.length, after.length) + 24, 'aria-hidden': 'true', focusable: 'false'});
  before.forEach((r, i) => {
    const j = after.findIndex(z => z.pid === r.pid); if (j < 0) return;
    const d = r.bal != null && after[j].bal != null ? r.rank - after[j].rank : 0;
    const y1 = 24 + ROW * i + ROW / 2, y2 = 24 + ROW * j + ROW / 2;
    sv('path', {d: `M2 ${y1}C24 ${y1} 24 ${y2} 46 ${y2}`, class: d > 0 ? 'up' : d < 0 ? 'down' : 'zero'}, link);
  });
  cols.append(col(t('db_before'), before, 'b'), link, col(t('db_after'), after, 'a'));
  box.append(cols);
  if (M.mates.some(m => m.coin && m.coin.hidden)) box.append(h('p', 'db-note', t('db_board_private')));
  b.append(box);
}

// ---- 队友折页：卡头 + 本局成就 / 称号 / 组排统计 / SS币
function buildMate(b, M, m) {
  const p = M.ps[m.idx] || {}, s = m.summary || {};
  const box = h('div', 'db-mate'); box.style.setProperty('--th', thr(m.slot));
  const hd = h('div', 'db-mhd');
  joinDots(hd, [champ(p), s.kda ? t('db_kda', {v: s.kda}) : '', num(s.kp) != null ? t('db_kp', {v: F().pct(s.kp)}) : '']);
  if (m.state !== 'ok') hd.append(stateTag(m));
  box.append(hd);
  if (m.state !== 'ok') {
    box.append(h('p', 'db-note', stateLine(m)));
    if (m.state === 'waiting') { const sk = h('div', 'db-skel'); sk.setAttribute('aria-hidden', 'true'); sk.append(h('i'), h('i'), h('i')); box.append(sk); }
    if (m.coin && num(m.coin.delta) != null && m.coin.delta !== 0) { const c = h('div', 'db-msec'); c.append(h('span', 'k', t('db_coin')), coinAmt(m.coin.delta)); box.append(c); }
    if (m.duo) box.append(duo(m));
    b.append(box); return;
  }
  // R210：本局成就收到面板最底下的"本局成就"折页（buildAchAll），这里不再放
  const sec = (k, node) => { const x = h('div', 'db-msec'); x.append(h('span', 'k', t(k)), node); box.append(x); };
  // 称号：本局播报称号（WS3）+ 名人堂称号变化 + 新得的隐藏 / 组队称号（20px 小缎带，不播启动特效）
  const tbox = h('div', 'db-titles');
  const bt = ((M.six.bt || [])[m.idx]) || null;
  if (bt) {
    const zh = typeof LANG !== 'undefined' && LANG === 'zh';
    const l = h('div', 'ln'); l.append(h('span', 'tn', String(zh ? bt.zh : bt.en).trim()), h('small', 'muted', zh ? bt.dzh : bt.den)); tbox.append(l);
  }
  if (m.fame && (m.fame.before || m.fame.after)) {
    const fb = m.fame.before || {}, fa = m.fame.after || {}, id = fa.id || fb.id, nm = R().names.fame(id);
    if (nm) {
      const l = h('div', 'ln');
      l.append(R().ribbon(nm, {h: 20, mine: m.me, rarity: R().names.fameRarity(id), id}));
      const st = x => (x && x.state ? t('db_fs_' + (['active', 'contested', 'challenging', 'lost'].includes(x.state) ? x.state : 'active')) : '');
      if (fa.state === 'lost' && fb.state !== 'lost') l.append(h('span', 'chg down', t('db_fame_lost')));
      else if (fb.state && fa.state && fb.state !== fa.state) l.append(h('span', 'chg', `${st(fb)} → ${st(fa)}`));
      else l.append(h('span', 'chg', st(fa)));
      if (fa.hold && fa.state === 'active') l.append(h('span', 'chg up', t('db_fame_hold')));
      tbox.append(l);
    }
  }
  for (const id of (m.titles || {}).hidden || []) { const hb = R().hiddenBadge(id, {me: m.me}, 20); const l = h('div', 'ln'); l.append(hb.el, h('span', 'tn', hb.lab), h('small', 'muted', t('db_hidden'))); tbox.append(l); }
  for (const id of (m.titles || {}).party || []) { const nm = R().names.party(id); if (!nm) continue; const l = h('div', 'ln'); l.append(R().tag(nm, {h: 20, icon: id}), h('small', 'muted', t('db_party_title'))); tbox.append(l); }
  if (!tbox.firstChild) tbox.append(h('span', 'db-note', t('db_no_title')));
  sec('db_sec_title', tbox);
  // SS币：余额前后（未公开时只写本局 delta）
  if (m.coin) {
    const c = h('div', 'db-cline');
    if (m.coin.hidden || m.coin.before == null) c.append(h('span', 'muted', t('db_bal_hidden')), coinAmt(m.coin.delta || 0));
    else { c.append(h('span', 'num', F().num(m.coin.before)), h('span', 'arr', '→'), h('span', 'num b', F().num(m.coin.after)), coinAmt(m.coin.delta || 0)); }
    if ((+m.coin.fee || 0) > 0) c.append(h('small', 'muted', t('db_fee_paren', {x: F().num(m.coin.fee)})));
    sec('db_coin', c);
  }
  if (m.duo) box.append(duo(m));
  b.append(box);
}
// 评分下钻（round 4；round 3 的"评分拆解"折页并到这里，全面板只有这一处）：概要里每个人那一行下面一条评分条（总分）
// → 点开 = 本模式适用的各维度，每维一条横条（图标 · 维度名 · 条 · 评分 · 全场名次）→ 再点某一维 = 它的小项
// （名称 · 原始数值 · 短条 · 小项分，同一量纲；这个人读不到的小项照排，写 –）。三层都是 button + aria-expanded，Tab / 回车 / 空格可操作；
// 展开只做 opacity（不做高度动画）。展开状态按人、按（人, 维度）在本次运行内记住。
const DD_OPEN = new Set(), SX_OPEN = new Set();
function dimRows(M, m) {
  const lang = typeof LANG !== 'undefined' && LANG === 'zh' ? 'zh' : 'en';
  const subs = (M.six.subs || [])[m.idx];
  const dims = (((M.six.dims || {})[lang]) || [])[m.idx] || null;           // sv 3：后端排好的小项（和 Discord 维度明细图同一份）
  if (m.state !== 'ok' && !(dims && dims.length)) return null;
  if (!M.rated || ((!subs || !Object.keys(subs).length) && !(dims && dims.length))) return null;
  const names = (M.six.sub_names || {})[lang] || {}, vals = (M.six.values || [])[m.idx] || [];
  return dims ? dims.map(d => ({k: d.axis, v: d.score_display, subs: (d.subs || []).map(x => ({name: x.name, text: x.raw_text, sc: x.score_display}))}))
    : M.axes.map((k, j) => ({k, v: null, raw: +vals[j] || 0, subs: (subs[k] || []).map(([id, text, sc]) => ({name: names[id] || id, text, old: +sc || 0}))}));
}
const pctOf = v => Math.max(0, Math.min(100, (v - 3) / 13 * 100));
function dimList(M, m, rows) {
  const rk = (M.six.ranks || [])[m.idx] || [], who = m.pid || 'i' + m.idx;
  const list = h('div', 'db-sx');
  rows.forEach(d => {
    const j = M.axes.indexOf(d.k);
    const row = h('div', 'ax');
    const hd = btn('axh');
    const key = who + ':' + d.k, sid = 'db-sx-' + String(who).replace(/[^\w-]/g, '') + '-' + d.k;
    const nm = h('span', 'nm'); nm.append(R().axisGlyph(d.k, M.nv), h('b', null, R().axisName(d.k, M.nv)));
    const bar = h('i', 'tk'); bar.style.setProperty('--w', (d.v != null ? pctOf(d.v) : Math.max(0, Math.min(100, d.raw || 0))) + '%');
    const sc = d.v != null ? F().dec(d.v, 1) : d.raw != null ? R().disp(d.raw) : '–';
    const chev = h('i', 'chev'); chev.setAttribute('aria-hidden', 'true');
    hd.append(nm, bar, h('span', 'pv num', sc), h('span', 'rk num', j >= 0 && rk[j] ? '#' + rk[j] : ''), chev);
    row.append(hd);
    const ul = h('ul', 'subs'); ul.id = sid;
    d.subs.forEach(x => {
      const li = h('li'); const mb = h('i', 'mb');
      mb.style.setProperty('--w', (x.sc != null ? pctOf(x.sc) : Math.max(0, Math.min(100, x.old || 0))) + '%');
      const val = x.sc != null ? F().dec(x.sc, 1) : x.old != null ? '' : '–';
      li.append(h('span', 'sn', x.name), h('span', 'sv num', x.text), mb, h('span', 'ss num', val));
      li.setAttribute('aria-label', `${x.name} ${x.text}${val ? ' · ' + val : ''}`);
      ul.append(li);
    });
    const set = on => { row.classList.toggle('open', on); ul.hidden = !on; hd.setAttribute('aria-expanded', String(on)); };
    hd.setAttribute('aria-controls', sid);
    hd.setAttribute('aria-label', `${R().axisName(d.k, M.nv)} ${sc}`);
    if (!d.subs.length) { hd.disabled = true; chev.style.visibility = 'hidden'; }
    set(SX_OPEN.has(key) && d.subs.length > 0);
    hd.onclick = () => { const on = !row.classList.contains('open'); on ? SX_OPEN.add(key) : SX_OPEN.delete(key); set(on); if (on) R().fadeIn(ul); fit(); };
    row.append(ul); list.append(row);
  });
  return list;
}
function drill(M, m) {
  const rows = dimRows(M, m); if (!rows || !rows.length) return null;
  const who = m.pid || 'i' + m.idx, id = 'db-dd-' + String(who).replace(/[^\w-]/g, '');
  const tot = M.sv >= 3 ? num((M.six.total || [])[m.idx]) : null;
  const bar = btn('db-sbar'); bar.setAttribute('aria-controls', id);
  const lab = t('db_dd_label', {n: rows.length}), val = tot != null ? R().disp(tot) : '';
  const tr = h('i', 'tk'); tr.style.setProperty('--w', (tot != null ? pctOf(+val) : 0) + '%');
  const chev = h('i', 'chev'); chev.setAttribute('aria-hidden', 'true');
  bar.append(h('span', 'k', lab), tr, h('span', 'pv num', val), chev);
  bar.setAttribute('aria-label', `${m.name} · ${lab}${val ? ' · ' + val : ''}`);
  const body = h('div', 'db-dd'); body.id = id; body.setAttribute('role', 'group'); body.setAttribute('aria-label', `${m.name} · ${lab}`);
  let built = false;
  const set = (on, animate) => {
    bar.setAttribute('aria-expanded', String(on)); body.hidden = !on;
    if (on) DD_OPEN.add(who); else DD_OPEN.delete(who);
    if (on && !built) {
      built = true;
      const lang = typeof LANG !== 'undefined' && LANG === 'zh' ? 'zh' : 'en';
      const bk = (((M.six.brk || {})[lang]) || [])[m.idx] || '';           // 评分 v4：打法 · 强项 · 短板（旧记录没有）
      body.replaceChildren(...(bk ? [h('div', 'db-brk', bk)] : []), dimList(M, m, rows));
    }
    if (on && animate) R().fadeIn(body);
  };
  const reset = () => { rows.forEach(d => SX_OPEN.delete(who + ':' + d.k)); built = false; };
  bar._dd = {set, reset, isOpen: () => bar.getAttribute('aria-expanded') === 'true'};
  bar.onclick = () => { set(bar.getAttribute('aria-expanded') !== 'true', true); syncAllLabel(); fit(); };
  set(DD_OPEN.has(who), false);
  return {bar, body};
}

// ---------------------------------------------------------------- 每人走势（ui-spec v6.3 §3.7 / §3.5 3b）
// 一张 SVG、一个坐标系：几何和 Discord 那张 PNG 同一套（charts.REPORT_STYLE["trends"]；tests/test_r210_round4_panel.py 比对），
// 数据 = six.trend（后端 charts.trend_view）。右边一列开关选显示谁；切换只改 opacity（--d-fast），纵轴和其余的线不动；
// 右侧直接标注按新的可见集合重排 = 旧的一组淡出、新的一组淡入（不位移）。开关状态存到设置 report_trends_visible（按 slot），换一局沿用。
const TR = {w: 550, h: 323, x0: 50, x1: 372, y0: 60, y1: 298, lanes: [30, 46], axisY: 310, leadX: 388, markX: 395, nameX: 403, lh: 15.5, top: 58, bottom: 300,
  meBar: 386, scoreX: 536, crop: 12, width: {us: 1.8, me: 3, them: 1.6, avg: 3.6}, dash: {them: '5 3', avg: '8 5'}};
const TR_ROLE = {TOP: 'top', JUNGLE: 'jg', MIDDLE: 'mid', BOTTOM: 'bot', UTILITY: 'sup'};
const TR_EV = {first_tower: 'db_tr_ev_tower', dragon: 'db_tr_ev_drake', herald: 'db_tr_ev_herald', baron: 'db_tr_ev_baron', elder: 'db_tr_ev_elder'};
// 直接标注防重叠（和 charts.spread_labels 同一个算法）：z_i = y_i − i·h → 保序回归 → 夹到 [lo, hi − (n−1)·h] → 加回 i·h
function spreadLabels(ys, hgt, lo, hi) {
  const blocks = [];
  ys.forEach((y, i) => {
    blocks.push([y - i * hgt, 1]);
    while (blocks.length > 1 && blocks[blocks.length - 2][0] > blocks[blocks.length - 1][0]) {
      const [v2, n2] = blocks.pop(), [v1, n1] = blocks.pop(); blocks.push([(v1 * n1 + v2 * n2) / (n1 + n2), n1 + n2]);
    }
  });
  const z = blocks.flatMap(([v, k]) => new Array(k).fill(v)), top = Math.max(lo, hi - (ys.length - 1) * hgt);
  return z.map((v, i) => Math.min(Math.max(v, lo), top) + i * hgt);
}
const textW = (s, px) => [...String(s)].reduce((w, c) => w + (c.charCodeAt(0) > 0x2E7F ? px : px * .56), 0);
function clip(s, px, max) {
  s = String(s); if (textW(s, px) <= max) return s;
  let out = ''; for (const c of s) { if (textW(out + c + '…', px) > max) break; out += c; }
  return out + '…';
}
function trendName(ln) { return ln.cls === 'avg' ? t(ln.side === 'us' ? 'db_tr_avg_us' : 'db_tr_avg_them') : ln.name; }
// 线型样本（图例标记 / 开关芯片共用）：我方 = 实线 + 实心圆；敌方 = 虚线 + 空心方；队伍平均 = 粗灰线（敌方平均为虚线）
function trendMark(g, ln, x, y, len) {
  const col = R().pvar(ln.color);
  if (len) sv('line', {x1: x - len / 2, x2: x + len / 2, y1: y, y2: y, stroke: col, 'stroke-width': ln.cls === 'avg' ? 3 : 1.8, 'stroke-linecap': ln.cls === 'avg' ? 'butt' : 'round',
    'stroke-dasharray': ln.side === 'them' ? (ln.cls === 'avg' ? '6 3' : '5 3') : ''}, g);
  if (ln.cls === 'us') sv('circle', {cx: x, cy: y, r: 2.8, fill: col}, g);
  else if (ln.cls === 'them') sv('rect', {x: x - 2.6, y: y - 2.6, width: 5.2, height: 5.2, fill: 'var(--bg)', stroke: col, 'stroke-width': 1.4}, g);
}
function trendSaved(T) {
  const known = new Set(T.lines.map(l => l.slot));
  const saved = GEN() ? GEN().report_trends_visible : null;
  return new Set(Array.isArray(saved) ? saved.filter(x => known.has(x)) : (T.default || []).filter(x => known.has(x)));
}
let trSaveTimer = 0;
function trendSave(T, vis) {
  const list = T.lines.map(l => l.slot).filter(x => vis.has(x));
  if (GEN()) GEN().report_trends_visible = list;
  clearTimeout(trSaveTimer);
  trSaveTimer = setTimeout(() => { try { Promise.resolve(api('settings_save', {general: {report_trends_visible: list}})).catch(() => {}); } catch (e) { /* 没有后端（预览） */ } }, 400);
}
function buildTrends(b, M) {
  const T = M.six.trend, G = TR, ts = T.minutes || [], [lo, hi] = T.y_range || [3, 16];
  const X = m => G.x0 + (m - ts[0]) / Math.max(1e-9, ts[ts.length - 1] - ts[0]) * (G.x1 - G.x0);
  const Y = v => G.y1 - (v - lo) / Math.max(1e-9, hi - lo) * (G.y1 - G.y0);
  const f1 = v => F().dec(v, 1);
  const r1 = v => Math.round(v * 10) / 10;
  const lines = T.lines.map(l => Object.assign({}, l, {label: trendName(l)}));
  const vis = trendSaved(T);
  const wrap = h('div', 'db-tr');
  const fig = h('figure', 'db-trfig');
  // 线型说明（图上方一行）
  const key = h('figcaption', 'db-trkey');
  [['us', 'rc_us'], ['them', 'rc_them'], ['avg', 'db_tr_avg']].forEach(([cls, k]) => {
    const it = h('span', 'it'), sm = sv('svg', {viewBox: '0 0 22 10', width: 22, height: 10, 'aria-hidden': 'true', focusable: 'false'});
    sv('line', {x1: 1, x2: 21, y1: 5, y2: 5, stroke: cls === 'avg' ? 'var(--p-avg)' : 'var(--text-2)', 'stroke-width': cls === 'avg' ? 3 : 1.8, 'stroke-dasharray': cls === 'them' ? '5 3' : ''}, sm);
    it.append(sm, h('span', null, t(k))); key.append(it);
  });
  const svg = sv('svg', {viewBox: `0 ${G.crop} ${G.w} ${G.h - G.crop}`, class: 'db-trsvg', role: 'img', tabindex: 0});
  sv('rect', {x: .5, y: G.crop + .5, width: G.w - 1, height: G.h - G.crop - 1, rx: 8, class: 'bg'}, svg);
  // 事件：两条标签道（我方 / 敌方）+ 竖线（一塔 / 大龙实线，其余点线）
  const gEv = sv('g', {class: 'ev'}, svg);
  [['rc_us', 0], ['rc_them', 1]].forEach(([k, i]) => { sv('text', {x: 14, y: G.lanes[i] + 4, class: 'lane'}, gEv).textContent = t(k); });
  const laneEnd = [textW(t('rc_us'), 11) + 20, textW(t('rc_them'), 11) + 20], lastLab = [null, null];
  [...(T.events || [])].sort((a, c) => a.t - c.t).forEach(e => {
    const x = X(e.t / 60), i = e.mine ? 0 : 1, solid = e.kind === 'first_tower' || e.kind === 'baron';
    sv('line', {x1: x, x2: x, y1: G.y0 - 4, y2: G.y1, class: 'evl' + (solid ? ' solid' : '') + (e.mine ? ' us' : '')}, gEv);
    const name = t(TR_EV[e.kind] || 'db_tr_ev_drake'), prev = lastLab[i];
    // 挨得很近的几件事并成一个标签（龙 · 先锋）；放不下又离得远的：往右让一点，还放不下就只留竖线
    if (prev && x - prev.xa < 14) { prev.el.textContent += ' · ' + name; prev.x1 = prev.x0 + textW(prev.el.textContent, 11); prev.xa = x; return; }
    const w = textW(name, 11), want = Math.max(laneEnd[i] + 4, x - w / 2), x0 = prev ? Math.max(want, prev.x1 + 6) : want;
    if (x0 - want > 18) return;
    const el = sv('text', {x: x0, y: G.lanes[i] + 4, class: 'evt'}, gEv); el.textContent = name;
    lastLab[i] = {el, x0, x1: x0 + w, xa: x};
  });
  // 网格 + 刻度（纵轴按全部线固定，和显示哪几条无关）
  const gAx = sv('g', {class: 'axis'}, svg), step = +T.step || 2;
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + 1e-9; v += step) {
    sv('line', {x1: G.x0, x2: G.x1, y1: Y(v), y2: Y(v), class: 'grid'}, gAx);
    sv('text', {x: G.x0 - 8, y: Y(v) + 4, 'text-anchor': 'end', class: 'tick'}, gAx).textContent = f1(v);
  }
  for (let m = Math.ceil(ts[0] / 5) * 5; m <= ts[ts.length - 1] + 1e-9; m += 5) sv('text', {x: X(m), y: G.axisY + 4, 'text-anchor': 'middle', class: 'tick'}, gAx).textContent = String(m);
  sv('text', {x: G.x1 + 14, y: G.axisY + 4, class: 'tick'}, gAx).textContent = t('db_tr_min');
  // 线（层次：敌方 → 队伍平均 → 我方 → 我）
  const gLn = sv('g', {class: 'lines'}, svg), els2 = new Map();
  const zOf = l => (l.me ? 3 : l.cls === 'us' ? 2 : l.cls === 'avg' ? 1 : 0);
  [...lines].sort((a, c) => zOf(a) - zOf(c) || c.order - a.order).forEach(l => {
    const g = sv('g', {class: 'ln' + (vis.has(l.slot) ? '' : ' off'), 'data-slot': l.slot}, gLn);
    els2.set(l.slot, g);
    if (!l.ys) return;
    const col = R().pvar(l.color), d = l.ys.map((v, i) => `${i ? 'L' : 'M'}${r1(X(ts[i]))} ${r1(Y(v))}`).join('');
    sv('path', {d, fill: 'none', stroke: col, 'stroke-width': l.me ? G.width.me : G.width[l.cls], 'stroke-linejoin': 'round', 'stroke-linecap': l.cls === 'avg' ? 'butt' : 'round',
      'stroke-dasharray': l.side === 'them' ? G.dash[l.cls === 'avg' ? 'avg' : 'them'] : '', opacity: l.cls === 'avg' ? .85 : 1}, g);
    trendMark(g, l, G.x1, Y(l.ys[l.ys.length - 1]), 0);
  });
  // 右侧直接标注：按终点分排，防重叠；名字 + 终点分（我方第一 = 金色；未计分 = –）
  let gLg = null;
  const legend = () => {
    const g = sv('g', {class: 'lg'});
    const shown = lines.filter(l => vis.has(l.slot)).sort((a, c) => a.order - c.order);
    const ey = shown.map(l => (l.ys ? Y(l.ys[l.ys.length - 1]) : G.bottom));
    spreadLabels(ey, G.lh, G.top, G.bottom).forEach((y, i) => {
      const l = shown[i], col = R().pvar(l.color);
      if (l.ys) sv('line', {x1: G.x1 + 4, y1: ey[i], x2: l.me ? G.leadX - 4 : G.leadX, y2: y, stroke: col, 'stroke-width': .8, opacity: .7}, g);
      if (l.me) sv('rect', {x: G.meBar - 1, y: y - 6, width: 2.4, height: 12, rx: 1, fill: 'var(--lavender)'}, g);
      if (l.cls === 'avg') trendMark(g, l, G.markX + 1, y, 10); else trendMark(g, l, G.markX, y, 0);
      const room = G.scoreX - 30 - G.nameX - (l.me ? textW(t('db_tr_me'), 10) + 12 : 0), nm = clip(l.label, 13, room);
      const tx = sv('text', {x: G.nameX, y: y + 4.5, class: 'nm' + (l.cls === 'avg' ? ' avg' : '') + (l.me ? ' me' : '')}, g); tx.textContent = nm;
      if (l.me) sv('tspan', {dx: 5, class: 'metx'}, tx).textContent = t('db_tr_me');          // 布标跟在名字后面（同一个 text，不用量宽度）
      sv('text', {x: G.scoreX, y: y + 4.5, 'text-anchor': 'end', class: 'fv' + (l.gold ? ' gold' : l.final == null ? ' na' : l.cls === 'avg' ? ' avg' : '')}, g).textContent = l.final == null ? '–' : f1(l.final);
    });
    return g;
  };
  // 悬停 / ←→：那一分钟各条可见线的分数（竖线 + 浮动说明；读屏读同一句）
  const cur = sv('line', {y1: G.y0, y2: G.y1, class: 'cur', visibility: 'hidden'}, svg);
  const hit = sv('rect', {x: G.x0, y: G.y0, width: G.x1 - G.x0, height: G.y1 - G.y0, fill: 'transparent', class: 'hit'}, svg);
  let ci = -1;
  const readout = i => {
    const rows = lines.filter(l => vis.has(l.slot) && l.ys).sort((a, c) => c.ys[i] - a.ys[i]).map(l => `${l.label} ${f1(l.ys[i])}`);
    return [t('db_tr_at', {m: Math.round(ts[i])}), ...rows].join('\n');
  };
  const point = (i, announce) => {
    ci = i;
    if (i < 0) { cur.setAttribute('visibility', 'hidden'); tip(null); return; }
    const x = X(ts[i]); cur.setAttribute('x1', x); cur.setAttribute('x2', x); cur.setAttribute('visibility', 'visible');
    const r = svg.getBoundingClientRect(), k = r.width / G.w, text = readout(i);
    tip(text, r.left + x * k, r.top + G.y0 * k);
    if (announce) say(text.replace(/\n/g, ' · '));
  };
  hit.addEventListener('pointermove', e => {
    const r = svg.getBoundingClientRect(), m = ts[0] + ((e.clientX - r.left) / r.width * G.w - G.x0) / (G.x1 - G.x0) * (ts[ts.length - 1] - ts[0]);
    let best = 0; ts.forEach((v, i) => { if (Math.abs(v - m) < Math.abs(ts[best] - m)) best = i; });
    if (best !== ci) point(best, false);
  });
  hit.addEventListener('pointerleave', () => point(-1));
  svg.addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault(); e.stopPropagation();
    point(Math.max(0, Math.min(ts.length - 1, ci < 0 ? (e.key === 'ArrowRight' ? 0 : ts.length - 1) : ci + (e.key === 'ArrowRight' ? 1 : -1))), true);
  });
  svg.addEventListener('blur', () => point(-1));
  fig.append(key, svg);
  // 开关列：三个快捷 + 三组（我方 / 敌方 / 队伍平均），每行一个 button[aria-pressed]
  const side = h('div', 'db-trside'); side.setAttribute('role', 'group'); side.setAttribute('aria-label', t('db_tr_pick'));
  const quick = h('div', 'db-trq'), groups = h('div', 'db-trgs');
  const all = lines.map(l => l.slot), ours = lines.filter(l => l.side === 'us').map(l => l.slot);
  const presets = [['db_tr_all', all], ['db_tr_ours', ours], ['db_tr_none', []]].map(([k, set]) => {
    const q = btn('db-chip', t(k)); q.onclick = () => { vis.clear(); set.forEach(x => vis.add(x)); apply(true); trendSave(T, vis); };
    quick.append(q); return {q, set};
  });
  const rowsEl = [], counts = [];
  [['us', 'rc_us'], ['them', 'rc_them'], ['avg', 'db_tr_avg']].forEach(([cls, k]) => {
    const ls = lines.filter(l => l.cls === cls); if (!ls.length) return;
    const box = h('div', 'db-trg'), hd = h('div', 'gh'), cnt = h('span', 'num');
    hd.append(h('span', null, t(k)), cnt); box.append(hd); counts.push({cnt, ls});
    ls.forEach(l => {
      const r = btn('db-tg' + (l.me ? ' me' : '')); r.dataset.slot = l.slot;
      const chip = sv('svg', {viewBox: '0 0 30 16', width: 30, height: 16, class: 'swt', 'aria-hidden': 'true', focusable: 'false'});
      sv('rect', {x: .5, y: .5, width: 29, height: 15, rx: 3, class: 'fr'}, chip);
      const cg = sv('g', {class: 'smp'}, chip); trendMark(cg, l, 15, 8, 20);
      const nm = h('span', 'nm'); nm.append(h('span', 'tx', l.label)); if (l.me) nm.append(youTag());
      const role = TR_ROLE[String(l.role || '').toUpperCase()];
      r.append(chip, nm, h('small', 'ro', role ? t('rc_pos_' + role) : ''));
      r.setAttribute('aria-label', `${l.label}${l.me ? ' · ' + t('rc_you') : ''}${role ? ' · ' + t('rc_pos_' + role) : ''}`);
      r.onclick = () => { if (vis.has(l.slot)) vis.delete(l.slot); else vis.add(l.slot); apply(true); trendSave(T, vis); };
      rowsEl.push({r, l}); box.append(r);
    });
    groups.append(box);
  });
  side.append(quick, groups);
  const apply = animate => {
    animate = animate && lvl() === 'full';
    els2.forEach((g, slot) => g.classList.toggle('off', !vis.has(slot)));
    rowsEl.forEach(({r, l}) => r.setAttribute('aria-pressed', String(vis.has(l.slot))));
    counts.forEach(({cnt, ls}) => { cnt.textContent = `${ls.filter(l => vis.has(l.slot)).length} / ${ls.length}`; });
    presets.forEach(({q, set}) => q.setAttribute('aria-pressed', String(set.length === vis.size && set.every(x => vis.has(x)))));
    const old = gLg; gLg = legend(); svg.insertBefore(gLg, cur);
    if (old) { if (animate) { old.classList.add('off'); setTimeout(() => old.remove(), (D('fast') || 140) + 20); } else old.remove(); }
    if (animate) { gLg.classList.add('off'); gLg.getBoundingClientRect(); gLg.classList.remove('off'); }
    svg.setAttribute('aria-label', t('db_trends') + ' · ' + (lines.filter(l => vis.has(l.slot)).sort((a, c) => a.order - c.order)
      .map(l => `${l.label} ${l.final == null ? '–' : f1(l.final)}`).join(' · ') || t('db_tr_none')));
    if (ci >= 0) point(ci, false);
  };
  apply(false);
  wrap.append(fig, side);
  b.append(wrap);
}
// 本局成就（R210：全部开黑成员的成就收在面板最底下一个折页里）。每人一行：badge.js 40px（棱彩 → 黄金 → 白银），
// 最多 6 个 + "+N"（点开小浮层列全部 ≤ 12）
function buildAchAll(b, M) {
  const box = h('div', 'db-achall');
  M.mates.forEach(m => {
    const row = h('div', 'db-msec'); row.style.setProperty('--th', thr(m.slot));
    const who = h('span', 'k'); who.append(button(m.slot, m.me, 18), nameEl(m.name, m.me));
    const achBox = h('div', 'db-achs');
    if (m.state !== 'ok') achBox.append(h('span', 'db-note', stateLine(m)));
    else {
      const ach = [...(m.ach || [])].sort((a, c) => (TIER_ORDER[a.rarity] ?? 3) - (TIER_ORDER[c.rarity] ?? 3));
      if (!ach.length && !m.ach_more) achBox.append(h('span', 'db-note', t('db_no_ach')));
      ach.slice(0, 6).forEach(a => achBox.append(achCard(a, m)));
      const rest = ach.length - 6 + (m.ach_more || 0);
      if (rest > 0) {
        const more = btn('db-more', t('rc_more', {n: rest})); more.setAttribute('aria-haspopup', 'dialog'); more.setAttribute('aria-expanded', 'false');
        more.onclick = () => popover(more, ach, m);
        achBox.append(more);
      }
    }
    row.append(who, achBox); box.append(row);
  });
  b.append(box);
}
// R210：评分排名图 / 全队评分曲线（后端 debrief_chart 画 PNG，与 Discord 同一张）；第一次展开时才取
function buildChart(b, M, kind) {
  const fig = h('figure', 'db-chart');
  if (kind === 'curve' && !M.six.curve) { fig.append(h('p', 'db-note', t('db_curve_none'))); b.append(fig); return; }
  const note = h('p', 'db-note', t('db_chart_loading')); fig.append(note); b.append(fig);
  const lang = typeof LANG !== 'undefined' && LANG === 'zh' ? 'zh' : 'en';
  Promise.resolve(api('debrief_chart', {round: M.d.round, kind, lang})).then(r => {
    if (!r || !r.png) { note.textContent = t('db_chart_fail'); return; }
    const img = h('img'); img.src = r.png; img.alt = t(kind === 'curve' ? 'db_curve' : kind === 'trends' ? 'db_trends' : 'db_rankchart'); img.decoding = 'async';
    img.onload = () => fit();
    note.replaceWith(img);
    if (kind === 'curve') {
      const src = (M.six.s8 || {}).src || {};
      fig.append(h('figcaption', 'db-hint', t(src.timeline ? 'db_src_tl' : 'db_src_match')));
    }
  }).catch(() => { note.textContent = t('db_chart_fail'); });
}
// R210：全场评分排名（10 人 / 斗魂 16 人），按总分；我方开黑成员行首线色竖条
function buildRankAll(b, M) {
  const rows = M.ps.map((p, i) => ({p, i, v: +(M.six.total || [])[i] || 0, r: +(M.six.trank || [])[i] || 0}))
    .sort((a, c) => c.v - a.v || a.i - c.i);
  const tb = h('table', 'db-tbl db-rall');
  const tr0 = h('tr');
  ['db_ra_rank', 'rc_c_player', 'rc_c_champ', 'db_ra_role', 'db_total_h', 'db_ra_best'].forEach(k => tr0.append(h('th', null, t(k))));
  tb.append(h('thead')); tb.tHead.append(tr0);
  const tbd = h('tbody'); tb.append(tbd);
  const na = new Set(M.six.na || []);
  rows.forEach(({p, i, v, r}) => {
    const mate = M.mateOfIdx.get(i);
    const ours = i < (((M.g.teams || [])[0] || {}).players || []).length;
    const tr = h('tr', [mate ? 'party' : '', p.me ? 'me' : '', ours ? 'us' : 'them'].filter(Boolean).join(' '));
    tr.dataset.pidx = i; if (mate) tr.style.setProperty('--th', thr(mate.slot));
    const th = h('th'); th.append(h('i', 'db-bar'), nameEl(p.name, p.me)); if (p.mvp) th.append(R().crown('mvp'));
    let best = null; M.axes.forEach((k, j) => { if (na.has(k)) return; const x = +((M.six.values || [])[i] || [])[j] || 0; if (!best || x > best.x) best = {k, x}; });
    const role = (M.six.role || [])[i] || p.pos || '';
    const rc = h('td'); if (role) rc.append(R().posIcon(role));
    tr.append(h('td', 'num', r ? '#' + r : '–'), th, h('td', null, champ(p)), rc,
      h('td', 'num b', r ? R().disp(v) : '–'), h('td', null, best ? `${R().axisName(best.k, M.nv)} ${R().disp(best.x)}` : ''));
    tbd.append(tr);
  });
  b.append(tb);
}
function achCard(a, m) {
  const c = h('span', 'db-ach r-' + (a.rarity || 'silver'));
  const nm = (typeof LANG !== 'undefined' && LANG === 'zh' ? a.zh : a.en) || a.en || a.zh || '';
  if (W.BADGE) c.append(BADGE.el({family: a.family, rarity: a.rarity, size: 40, hidden: !!a.hidden, owner: m.me ? 'me' : 'other', name: nm}));
  const tx = h('span', 'tx'); tx.append(h('b', null, nm), h('small', null, [t('rar_' + (TIER_ORDER[a.rarity] != null ? a.rarity : 'silver')), a.tiers > 1 ? t('db_tier', {a: a.tier, b: a.tiers}) : '', a.hidden ? t('db_hidden') : ''].filter(Boolean).join(' · ')));
  c.append(tx); c.title = nm;
  return c;
}
function popover(anchor, ach, m) {
  const old = panel.querySelector('.db-pop'); if (old) { old._close(); if (old._a === anchor) return; }
  const pop = h('div', 'db-pop'); pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-label', t('db_all_ach', {n: m.name}));
  pop._a = anchor;
  const list = h('div', 'db-achs col'); ach.slice(0, 12).forEach(a => list.append(achCard(a, m)));
  if (m.ach_more) list.append(h('span', 'db-note', t('db_ach_more', {n: m.ach_more})));
  const x = btn('db-hbtn', t('pt_drawer_close'));
  pop.append(list, x);
  pop._close = () => { pop.remove(); anchor.setAttribute('aria-expanded', 'false'); document.removeEventListener('pointerdown', outside, true); anchor.focus({preventScroll: true}); };
  const outside = e => { if (!pop.contains(e.target) && e.target !== anchor) pop._close(); };
  x.onclick = () => pop._close();
  anchor.after(pop); anchor.setAttribute('aria-expanded', 'true');
  document.addEventListener('pointerdown', outside, true);
  x.focus({preventScroll: true});
  if (lvl() !== 'off') pop.animate([{opacity: 0}, {opacity: 1}], {duration: lvl() === 'full' ? D('fast') : D('lite'), easing: EC('out')});
}
// 组排双人统计（与我的）：一起 86 局（+1）· 胜率 61.2% → 61.6% · 亲和度 81 → 82 · 连胜 3
function duo(m) {
  const a = m.duo.before || {}, z = m.duo.after || {};
  const box = h('div', 'db-msec'); box.append(h('span', 'k', t('db_sec_duo')));
  const v = h('div', 'db-duo');
  const d = (x, y, f = F().num) => { const s = h('span'); const dd = (+y || 0) - (+x || 0); s.append(h('span', 'num', f(y))); if (dd) s.append(h('small', 'num ' + tone(dd), `(${dd > 0 ? '+' : '−'}${f(Math.abs(dd))})`)); return s; };
  const ch = (x, y, f) => { const s = h('span', 'num'); s.append(h('span', null, f(x)), h('span', 'arr', ' → '), h('b', tone((+y || 0) - (+x || 0)), f(y))); return s; };
  const g = h('span'); g.append(h('span', null, t('db_duo_games') + ' '), d(a.games, z.games));
  const w = h('span'); w.append(h('span', null, t('pt_wr') + ' '), ch(a.wr, z.wr, F().pct1));
  const af = h('span'); af.append(h('span', null, t('pt_affinity') + ' '), ch(a.affinity, z.affinity, F().num));
  joinDots(v, [g, w, af, (+z.streak || 0) > 1 ? t('db_streak', {n: z.streak}) : '']);
  box.append(v);
  return box;
}

// ---- 完整记分板（RECAP.scoreboard）+ 打开完整回顾（renderRecap，同一份 game）
function buildScoreboard(b, M) {
  b.classList.add('db-sbhost');  // recap 窄屏规则写在 @container rc 里：这里给记分板宿主起同名容器
  R().scoreboard(b, M.g, {highlight: new Set(M.ps.filter(p => p.me).map(p => p.name))});
  const go = btn('btn sm db-full', t('db_open_recap')); go.onclick = () => showRecap(true);
  b.append(go);
}

// ---------------------------------------------------------------- 样式（只用 token）
const css = document.createElement('style'); css.id = 'debrief-css';
css.textContent = `
.pt-grid.db-on{position:relative}
.db{position:absolute;left:0;right:0;top:0;z-index:4;container:db/inline-size;border-radius:var(--r-lg);background:var(--surface-3);
  box-shadow:inset 0 0 0 1px var(--line-strong),0 12px 32px color-mix(in srgb,var(--bg-deep) 60%,transparent);color:var(--text);font:var(--fs-md)/1.5 var(--sans);font-variant-numeric:tabular-nums;isolation:isolate}
.db[hidden]{display:none}
.db [hidden]{display:none!important}
.db::before{content:"";position:absolute;inset:0;z-index:-1;border-radius:inherit;background:url(assets/tex/weave.png) 0 0/128px;opacity:.05;pointer-events:none}
.db-paper{position:absolute;inset:0;width:100%;height:100%;z-index:-1;border-radius:inherit;pointer-events:none}
.db-paper .g8{fill:none;stroke:var(--line);stroke-width:1;stroke-opacity:.5}.db-paper .g40{fill:none;stroke:var(--line);stroke-width:1}
.db-seam,.db-seamL{position:absolute;pointer-events:none;overflow:visible}
.db-seam{inset:0;width:100%;height:100%}
.db-seam .sm,.db-seamL .sm{fill:none;stroke:var(--silver-lo);stroke-width:1.2;stroke-dasharray:6 4;stroke-linecap:round}
.db-seamL{left:7.5px;width:3px}
.db-ndl{position:absolute;left:1.5px;top:5.5px;overflow:visible;pointer-events:none;opacity:0}
.db-in{position:relative;padding:20px 28px 28px}
.db-num,.db .num{font-variant-numeric:tabular-nums}
/* 面板头（高 40）：小标签 · 紧凑结果条 · 今日第 a / b 局 · 全部展开 · 收起 */
.db-hd{display:flex;align-items:center;gap:16px;min-height:40px}
.db-hd .rc-res .wl,.db-hd .rc-res .score{flex:none;white-space:nowrap}
@container db (max-width:700px){.db-hd{flex-wrap:wrap;row-gap:4px}.db-hd .db-res{order:5;flex:1 1 100%}.db-hd .db-idx{margin-left:auto}}
.db-hd .rc-res.compact .score{font-size:18px}.db-hd .rc-res.compact .score .tb{height:18px}   /* 名字 22px 是全面板最大的字（§3a），比分让一档 */
.db-tag{flex:none;font-size:var(--fs-xs);font-weight:var(--fw-semibold);color:var(--muted);text-transform:uppercase;letter-spacing:.08em;outline:none}
.db-res{flex:1;min-width:0}
.db-hd.has-team .db-res{flex:0 1 auto}
.db-team{flex:1 1 0;min-width:0;font-size:var(--fs-md);line-height:1.4;color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.db-team[hidden]{display:none}
@container db (max-width:700px){.db-hd .db-team{order:6;flex:1 1 100%}.db-hd.has-team .db-res{flex:1 1 100%}}
.db-res .rc-res.compact{padding:0;border:0;min-height:0}
.db-idx{flex:none;font-size:var(--fs-sm);color:var(--muted)}
.db-hbtn{flex:none;height:28px;padding:0 12px;border-radius:var(--r-md);border:1px solid var(--line-strong);background:transparent;color:var(--text-2);font:var(--fw-semibold) var(--fs-sm)/1 var(--sans);cursor:pointer;
  transition:border-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out),background var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){.db-hbtn:hover{border-color:var(--silver-lo);color:var(--text);background:var(--surface-1)}}
.db-hbtn:active{transform:scale(.97)}
.db button:focus-visible,.db [tabindex]:focus-visible,.db-reopen:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
/* 今日布样条 */
.db-strip{display:flex;align-items:center;gap:8px;margin-top:8px;min-height:32px;flex-wrap:wrap}
.db-sw{position:relative;display:inline-flex;align-items:center;gap:6px;min-width:64px;height:28px;padding:0 10px;border-radius:var(--r-sm);background:var(--surface-1);color:var(--text-2);
  font:var(--fs-sm)/1 var(--sans);cursor:pointer;border:1px dashed color-mix(in srgb,var(--ok) 70%,transparent);transition:background var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out)}
.db-sw.f{border-color:color-mix(in srgb,var(--danger) 70%,transparent)}
.db-sw.wait{border-color:var(--chalk)}
.db-sw .i{color:var(--muted)}.db-sw .c{max-width:7em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.db-sw.cur{background:var(--surface-2);color:var(--text)}
.db-sw.cur::after{content:"";position:absolute;left:8px;right:8px;bottom:-5px;height:2px;border-radius:1px;background:var(--gwen-hi)}
@media (hover:hover) and (pointer:fine){.db-sw:not(.cur):hover{background:var(--surface-2);color:var(--text)}}
.db-sw:active{transform:scale(.97)}
.db-early{height:28px;padding:0 10px;border-radius:var(--r-sm);border:1px dashed var(--chalk);background:none;color:var(--muted);font:var(--fs-sm)/1 var(--sans);cursor:pointer}
.db-knot{position:absolute;right:-3px;top:-3px;width:6px;height:6px;border-radius:50%;background:var(--stitch-pink);box-shadow:0 0 0 1.5px var(--surface-3)}
.pt-banner.db-unread::after{content:"";position:absolute;right:10px;top:10px;width:6px;height:6px;border-radius:50%;background:var(--stitch-pink)}
/* 标题行的再展开入口 */
.db-reopen{position:relative;margin-left:auto;align-self:center;display:inline-flex;align-items:center;gap:8px;height:28px;padding:0 10px 0 12px;border-radius:var(--r-md);
  border:1px solid var(--line-strong);background:var(--surface-1);color:var(--text);font:var(--fw-semibold) var(--fs-sm)/1 var(--sans);cursor:pointer;transition:border-color var(--d-fast) var(--ease-out)}
.db-reopen .r.w{color:var(--ok)}.db-reopen .r.f{color:color-mix(in srgb,var(--danger) 86%,var(--text))}.db-reopen .n{color:var(--muted);font-weight:var(--fw-regular)}
.db-reopen .chev path{fill:none;stroke:var(--silver-lo);stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
@media (hover:hover) and (pointer:fine){.db-reopen:hover{border-color:var(--silver-lo)}}
.db-reopen:active{transform:scale(.97)}
.db-stage{position:relative}
.db-ghost{position:absolute;left:0;right:0;top:0;pointer-events:none}
.db-body{display:flow-root}
.db-sbhost{container:rc/inline-size}
/* 概要块（常开）：每人一行，名字 22px 600 = 全面板最大的字 */
.db-sum{margin-top:16px}
.db-rows{display:flex;flex-direction:column}
.db-row{position:relative;display:grid;grid-template-columns:24px minmax(0,1fr) auto;align-items:center;column-gap:12px;padding:8px 12px 8px 16px;border-radius:var(--r-md);cursor:pointer;
  transition:background var(--d-fast) var(--ease-out)}
.db-pl+.db-pl{margin-top:2px}
/* 每人评分条（行下面）→ 各维度 → 小项。条的颜色 = 这个人的玩家色 */
.db-sbar{display:grid;grid-template-columns:auto minmax(0,1fr) auto 12px;align-items:center;gap:10px;width:calc(100% - 64px);min-height:28px;margin:0 12px 2px 52px;padding:2px 0;
  border:0;border-radius:var(--r-sm);background:none;color:var(--muted);font:var(--fs-sm)/1.2 var(--sans);text-align:left;cursor:pointer}
.db-sbar .tk{display:block;height:6px;border-radius:3px;background:var(--surface-2);position:relative;overflow:hidden}
.db-sbar .tk::after{content:"";position:absolute;inset:0 auto 0 0;width:var(--w);background:var(--th,var(--silver))}
.db-sbar .pv{min-width:30px;text-align:right;font-size:var(--fs-md);font-weight:var(--fw-semibold);color:var(--text)}
.db-sbar .chev,.db-sx .chev{width:7px;height:7px;border-right:1.5px solid var(--muted);border-bottom:1.5px solid var(--muted);transform:rotate(45deg) translate(-1px,-1px);justify-self:center}
.db-sbar[aria-expanded=true] .chev{transform:rotate(-135deg) translate(-1px,-1px)}
@media (hover:hover) and (pointer:fine){.db-sbar:hover{color:var(--text-2)}.db-sbar:hover .chev{border-color:var(--text-2)}}
.db-dd{margin:4px 12px 12px 52px;padding:10px 12px;border-radius:var(--r-md);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.db-dd[hidden]{display:none}
@container db (max-width:700px){.db-sbar{width:calc(100% - 28px);margin-left:16px}.db-dd{margin-left:16px}}
.db-row .db-bar{position:absolute;left:0;top:10px;bottom:10px;width:3px;border-radius:2px;background:var(--th)}
.db-row.me .db-bar{background:var(--lavender)}
@media (hover:hover) and (pointer:fine){.db-row:hover{background:var(--surface-1)}}
.db-row.on{background:var(--surface-2);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--th) 55%,transparent)}
.db-row .nm{display:flex;align-items:center;gap:8px;min-width:0}
.db-name{font-weight:var(--fw-semibold);color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.db-name.me{color:var(--gwen-hi)}
.db-row .db-name{font-size:var(--fs-3xl);line-height:1.25}
.db-name.m16{font-size:var(--fs-xl)}
.db-you{flex:none;font-size:var(--fs-xs);font-weight:var(--fw-semibold);line-height:16px;padding:0 5px;border-radius:var(--r-sm);background:var(--lavender);color:var(--bg-deep)}
.db-row .sub{display:flex;flex-wrap:wrap;align-items:center;gap:0 6px;font-size:var(--fs-md);color:var(--muted);margin-top:2px}
.db-dot{font-style:normal;color:var(--faint)}
.db-row .end{display:flex;flex-direction:column;align-items:flex-end;gap:2px;text-align:right}
.db-row .end small{font-size:var(--fs-sm);color:var(--muted)}
.db-camt{display:inline-flex;align-items:center;gap:4px;font-variant-numeric:tabular-nums}
.db-row .net{font-size:var(--fs-xl);font-weight:var(--fw-semibold)}
.db .amt.pos,.db-amt.up{color:var(--ok)}.db .amt.neg,.db-amt.down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}.db .amt.zero,.db-amt.zero{color:var(--muted)}
.db .up{color:var(--ok)}.db .down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}.db .zero,.db .muted{color:var(--muted)}
.db-st{flex:none;font-size:var(--fs-xs);line-height:16px;padding:0 6px;border-radius:var(--r-sm);color:var(--muted);box-shadow:inset 0 0 0 1px var(--line-strong)}
.db-st.st-waiting{box-shadow:none;outline:1px dashed var(--chalk);outline-offset:-1px}
.db-btn{flex:none;display:block;overflow:visible}
.db-btn .rim{fill:var(--surface-2);stroke:var(--th);stroke-width:1.6}
.db-btn.me .rim{stroke-dasharray:3 2.4}
.db-btn .no{font:var(--fw-semibold) 10px/1 var(--sans);fill:var(--text-2)}
/* 全场第一（第 1 名 = 唯一用金的地方：一格金底 "1"，同记分板六维格） */
.db-cm{display:flex;align-items:baseline;gap:4px;min-width:0;margin-top:2px;font-size:var(--fs-md);line-height:1.5;color:var(--text-2)}
.db-cm .q{flex:none;font-style:normal;font-weight:var(--fw-semibold);color:var(--silver)}
.db-cm .tx{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.db-firsts{margin-top:12px;padding-top:12px;border-top:1px dashed var(--line-strong)}
.db-fh{display:flex;align-items:center;gap:16px;flex-wrap:wrap;font-size:var(--fs-sm);color:var(--muted)}
.db-fh .k{font-size:var(--fs-xs);font-weight:var(--fw-semibold);text-transform:uppercase;letter-spacing:.06em}
:lang(zh) .db-fh .k{letter-spacing:.15em}
.db-took{color:var(--text-2)}
.db-emvp{display:inline-flex;align-items:center;gap:6px;margin-left:auto}
.db-fg{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px 16px;margin-top:8px}
@container db (max-width:900px){.db-fg{grid-template-columns:repeat(2,minmax(0,1fr))}}
.db-first{position:relative;display:flex;align-items:center;gap:8px;min-width:0;height:28px;padding-left:10px}
.db-first.ours::before{content:"";position:absolute;left:0;top:6px;bottom:6px;width:3px;border-radius:2px;background:var(--th)}
.db-first .one{flex:none;width:16px;height:16px;display:grid;place-items:center;font-size:10px;font-weight:var(--fw-semibold);background:var(--gold);color:var(--bg-deep)}
.db-first.them .one{background:none;box-shadow:inset 0 0 0 1px var(--silver-lo);color:var(--muted)}
.db-first .ax{flex:none;display:inline-flex;align-items:center;gap:4px;color:var(--muted);font-size:var(--fs-sm)}
.db-first .ax svg{color:var(--silver)}
.db-first .who{font-weight:var(--fw-semibold);color:var(--text);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.db-first.them .who,.db-first.them .v{color:var(--muted)}
.db-first .v{margin-left:auto;color:var(--text-2)}
.db-first .tie{font-size:var(--fs-xs);color:var(--muted)}
/* 折页（RECAP.fold 同一个开关：12px chevron）；块与块之间一条 1px 虚线裁剪线 */
.db-folds{margin-top:16px;display:flex;flex-direction:column}
.db .rc-fold{border-top:1px dashed var(--line-strong)}
.db .rc-fold .fh{height:36px}
.db .rc-fold .fb{padding:4px 8px 20px}
.db-pair{display:grid;column-gap:24px;align-items:start}
.db-pair.a{grid-template-columns:400px minmax(0,1fr)}.db-pair.b{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}
.db-pair.c{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
@container db (max-width:1000px){.db-pair.a,.db-pair.b,.db-pair.c{grid-template-columns:minmax(0,1fr)}}
/* 每人走势：SVG 图 + 开关列（容器 < 820 → 开关列到图下面、两列） */
.db-tr{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:8px 20px;align-items:start}
.db-trfig{margin:0;min-width:0;max-width:880px}
.db-trkey{display:flex;justify-content:flex-end;gap:14px;margin:0 2px 6px;font-size:var(--fs-sm);color:var(--muted)}
.db-trkey .it{display:inline-flex;align-items:center;gap:6px}
.db-trsvg{display:block;width:100%;height:auto;border-radius:10px;outline-offset:2px}
.db-trsvg:focus-visible{outline:2px solid var(--gwen-hi)}
.db-trsvg .bg{fill:var(--bg);stroke:var(--line)}
.db-trsvg text{font:var(--fs-xs)/1 var(--sans);fill:var(--muted);font-variant-numeric:tabular-nums}
.db-trsvg .lane{fill:var(--text-2)}
.db-trsvg .grid{stroke:var(--line);stroke-width:1}
.db-trsvg .evl{stroke:var(--chalk);stroke-width:.8;stroke-dasharray:1.5 3;opacity:.55}
.db-trsvg .evl.solid{stroke:var(--line-strong);stroke-dasharray:none;stroke-width:1.2;opacity:1}
.db-trsvg .cur{stroke:var(--silver);stroke-width:1;pointer-events:none}
.db-trsvg .ln,.db-trsvg .lg{transition:opacity var(--d-fast) linear}
.db-trsvg .ln.off,.db-trsvg .lg.off{opacity:0}
.db-trsvg .lg{pointer-events:none}
.db-trsvg .nm{font-size:var(--fs-md);fill:var(--text)}.db-trsvg .nm.avg{fill:var(--text-2)}.db-trsvg .nm.me{fill:var(--gwen-hi)}
.db-trsvg .fv{font-size:var(--fs-md);font-weight:var(--fw-semibold);fill:var(--text)}.db-trsvg .fv.gold{fill:var(--gold)}.db-trsvg .fv.avg{fill:var(--text-2)}.db-trsvg .fv.na{fill:var(--muted)}
.db-trsvg .metx{font-size:10px;font-weight:var(--fw-semibold);fill:var(--lavender)}
html[data-motion=lite] .db .db-trsvg .ln,html[data-motion=lite] .db .db-trsvg .lg,html[data-motion=off] .db .db-trsvg .ln,html[data-motion=off] .db .db-trsvg .lg{transition:none!important}
@media (prefers-reduced-motion:reduce){.db .db-trsvg .ln,.db .db-trsvg .lg{transition:none!important}}
.db-trside{min-width:0}
.db-trq{display:flex;flex-wrap:wrap;gap:6px}
.db-trq .db-chip[aria-pressed=true]{box-shadow:inset 0 -2px 0 var(--gwen-hi)}
.db-trg .gh{display:flex;justify-content:space-between;margin:10px 0 2px;padding:0 6px 0 8px;font-size:var(--fs-sm);color:var(--muted)}
.db-tg{position:relative;display:grid;grid-template-columns:30px minmax(0,1fr) auto;align-items:center;gap:10px;width:100%;height:26px;padding:0 6px 0 8px;border:0;border-radius:var(--r-sm);
  background:none;color:var(--muted);font:var(--fs-md)/1 var(--sans);text-align:left;cursor:pointer}
.db-tg[aria-pressed=true]{color:var(--text)}
.db-tg.me::before{content:"";position:absolute;left:0;top:5px;bottom:5px;width:3px;border-radius:2px;background:var(--lavender)}
.db-tg.me[aria-pressed=true] .tx{color:var(--gwen-hi)}
.db-tg .nm{display:flex;align-items:center;gap:6px;min-width:0}.db-tg .tx{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.db-tg .swt .fr{fill:var(--surface-2);stroke:none}
.db-tg[aria-pressed=false] .swt .fr{fill:none;stroke:var(--chalk);stroke-dasharray:2 2}
.db-tg[aria-pressed=false] .swt .smp{visibility:hidden}
.db-tg .ro{font-size:var(--fs-xs);color:var(--muted)}
@media (hover:hover) and (pointer:fine){.db-tg:hover{background:var(--surface-1)}}
@container db (max-width:820px){.db-tr{grid-template-columns:minmax(0,1fr)}.db-trgs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:16px}}
.db-chart{margin:0}.db-chart img{display:block;width:100%;height:auto;border-radius:10px}
.db-rall tr.party th{box-shadow:inset 3px 0 0 var(--th)}.db-rall tr.them{color:var(--muted)}.db-rall td.b{color:var(--text);font-weight:var(--fw-semibold)}
.db-rall th .db-bar{display:none}.db-rall .rc-crown{margin-left:4px;vertical-align:-1px}
.db-achall{display:flex;flex-direction:column;gap:12px}.db-achall .db-msec>.k{display:inline-flex;align-items:center;gap:6px}
.db-sec{font-size:var(--fs-xs);font-weight:var(--fw-semibold);color:var(--muted);text-transform:uppercase;letter-spacing:.06em;margin:20px 0 4px;padding-top:12px;border-top:1px dashed var(--line-strong)}
:lang(zh) .db-sec{letter-spacing:.15em}
.db-mates{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));column-gap:24px}
.db-mates .rc-fold{border-top:1px solid var(--line)}
.db-mt{display:inline-flex;align-items:center;gap:8px;min-width:0;max-width:14em}
.db-note{font-size:var(--fs-md);color:var(--muted);line-height:1.6}
.db-hint{font-size:var(--fs-sm);color:var(--muted);margin-bottom:8px}
.db-chip{height:26px;padding:0 10px;border-radius:var(--r-sm);border:1px solid var(--line-strong);background:none;color:var(--text-2);font:var(--fs-sm)/1 var(--sans);cursor:pointer;
  transition:border-color var(--d-fast) var(--ease-out),background var(--d-fast) var(--ease-out)}
.db-chip[aria-pressed=true]{background:var(--surface-2);border-color:var(--gwen-hi);color:var(--text)}
@media (hover:hover) and (pointer:fine){.db-chip:hover{border-color:var(--silver-lo)}}
.db-rtools{display:flex;gap:8px;margin-top:8px}
/* 雷达 */
.db-rarea{display:flex;justify-content:center}
.db-radar{display:grid;grid-template-columns:minmax(0,1fr);row-gap:8px}
.db-radar .db-hint{margin:0}
@container db (max-width:1000px){.db-radar{grid-template-columns:340px minmax(0,1fr);column-gap:24px;align-items:center}.db-radar .db-hint{grid-column:1/-1}.db-radar .db-rtable{grid-column:1/-1}.db-spools{flex-direction:column;align-items:flex-start}}
.db-rsvg{width:400px;max-width:100%;height:auto;overflow:visible}
.db-rsvg .sr{transition:opacity var(--d-fast) var(--ease-out)}
.db-rsvg .eye{cursor:help}
.db-spools{display:flex;flex-wrap:wrap;gap:4px 8px;margin-top:8px}
.db-spool{display:inline-flex;align-items:center;gap:6px;max-width:12em;height:28px;padding:0 10px 0 6px;border-radius:var(--r-md);border:1px solid transparent;background:var(--surface-1);cursor:pointer;
  transition:opacity var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.db-spool .db-name{font-size:var(--fs-md)}
.db-spool[aria-pressed=false]{opacity:.45}
.db-spool.pick{border-color:var(--gwen-hi)}
@media (hover:hover) and (pointer:fine){.db-spool:hover{border-color:var(--silver-lo)}}
.db-tbl{width:100%;border-collapse:collapse;font-size:var(--fs-sm)}
.db-tbl th,.db-tbl td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line);font-weight:var(--fw-regular)}
.db-tbl thead th{color:var(--muted);font-size:var(--fs-xs)}
/* 名次表 */
.db-ranks{display:flex;flex-direction:column;gap:12px}
.db-rt{display:flex;flex-direction:column}
.db-rth,.db-rr{display:grid;grid-template-columns:minmax(0,1fr) auto 36px;align-items:center;column-gap:12px}
.db-rth{font-size:var(--fs-xs);color:var(--muted);height:24px}
.db-rth .k{display:flex;gap:8px}.db-rth .k b{color:var(--text-2);font-weight:var(--fw-semibold)}
.db-rth .cap{display:flex;flex-direction:column;align-items:center}
.db-rth .gls{display:inline-grid;grid-auto-flow:column;grid-auto-columns:22px;gap:2px;justify-items:center;color:var(--silver)}
.db-rth .sumh{text-align:right}
.db-rr{position:relative;height:32px;padding-left:10px;border-radius:var(--r-sm);transition:background var(--d-fast) var(--ease-out)}
.db-rr .who{display:flex;align-items:center;gap:8px;min-width:0}
.db-rr .db-bar{position:absolute;left:0;top:6px;bottom:6px;width:3px;border-radius:2px;background:transparent}
.db-rr.party .db-bar{background:var(--th)}.db-rr.me .db-bar{background:var(--lavender)}
.db-rr .db-name{font-size:var(--fs-lg)}
.db-rr .ch{font-size:var(--fs-sm);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.db-rr .sum{text-align:right;color:var(--text-2)}
.db-rr.them .db-name{color:var(--text-2)}
@media (hover:hover) and (pointer:fine){.db-rr:hover{background:var(--surface-1)}}
.db-rr.focus{background:var(--surface-2)}
/* 缝线时间轴 */
.db-tlg{display:grid;grid-template-columns:184px minmax(0,1fr);column-gap:8px}
.db-tlh{display:flex;flex-direction:column}
.db-tlh .lane{height:24px;font-size:var(--fs-xs);color:var(--muted);display:flex;align-items:center}
.db-tlh .rh{position:relative;height:32px;display:flex;align-items:center;gap:8px;padding-left:10px;min-width:0;border-radius:var(--r-sm)}
.db-tlh .rh .db-bar{position:absolute;left:0;top:7px;bottom:7px;width:3px;border-radius:2px;background:var(--th)}
.db-tlh .rh .db-name{font-size:var(--fs-md)}
.db-tlh .rh .kp{margin-left:auto;font-size:var(--fs-sm);color:var(--muted)}
.db-tlh .rh.focus{background:var(--surface-1)}
.db-tlp{min-width:0}
.db-tl{display:block;overflow:visible;outline:none}
.db-tl:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:4px}
.db-tl .tk{stroke:var(--chalk);stroke-opacity:.35;stroke-width:1;stroke-dasharray:2 4}
.db-tl .tt{font:var(--fs-xs) var(--sans);fill:var(--muted)}
.db-tl .lane{stroke:var(--line);stroke-width:1}
.db-tl .thr{stroke:var(--th);stroke-width:1.5;stroke-dasharray:5 3;stroke-linecap:round;opacity:.85}
.db-tl .thr.me{stroke-dasharray:3 2.4}
.db-tl .tlr.focus .thr{opacity:1;stroke-width:2}
.db-tl .bk{stroke:var(--th);stroke-width:2.4;stroke-linecap:round}
.db-tl .as{stroke:var(--th);stroke-width:1.6;stroke-linecap:round}
.db-tl .eyeo{fill:var(--surface-3);stroke:var(--muted);stroke-width:1.2}
.db-tl .by{font:10px var(--sans);fill:var(--muted)}
.db-tl .cnt{font:var(--fw-semibold) 10px var(--sans);fill:var(--text-2)}
.db-tl .multi .x{fill:none;stroke:var(--th);stroke-linecap:round}
.db-tl .multi.n3 .x{stroke-width:1.5}.db-tl .multi.n4 .x{stroke-width:2}.db-tl .multi.n5 .x{stroke-width:2.5;stroke:var(--gold)}
.db-tl .xl{font:var(--fw-semibold) var(--fs-xs) var(--sans);fill:var(--text-2)}
.db-tl .obj{color:var(--team-us)}.db-tl .obj.them{color:color-mix(in srgb,var(--danger) 70%,transparent)}
.db-tl .obj .hook{fill:none;stroke:currentColor;stroke-width:1.2;stroke-linecap:round}
.db-tl .obj .st{font:var(--fw-semibold) 10px var(--sans);fill:currentColor}
.db-tl .mk{transition:opacity var(--d-fast) var(--ease-out)}
.db-tl.focus .mk:not(.hl){opacity:.4}
.db-tl .rc-needle .nb{fill:var(--silver);stroke:var(--silver-lo);stroke-width:.4}.db-tl .rc-needle .ne{fill:var(--bg-deep)}.db-tl .rc-needle .nt{fill:var(--mist)}
.db-kp{display:flex;flex-direction:column;gap:4px}
.db-kpr{display:grid;grid-template-columns:184px minmax(0,1fr) 48px;align-items:center;gap:8px;height:28px}
.db-kpr .hd{display:flex;align-items:center;gap:8px;min-width:0}
.db-kpr .tr{height:6px;background:var(--line)}.db-kpr .tr i{display:block;height:100%;background:var(--th)}
.db-kpr .v{text-align:right;color:var(--text-2)}
/* 浮动说明 */
.db-tip{position:absolute;z-index:6;max-width:360px;white-space:pre-line;padding:6px 10px;border-radius:var(--r-sm);background:var(--bg-deep);box-shadow:inset 0 0 0 1px var(--line-strong);
  color:var(--text);font-size:var(--fs-sm);line-height:1.4;pointer-events:none}
/* SS币结算 */
.db-bets{display:flex;flex-direction:column;gap:16px}
.db-mk{display:flex;flex-direction:column;gap:4px}
.db-mkh{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.db-mg{width:14px;height:14px;color:var(--silver);fill:currentColor}
.db-mkh .mn{font-size:var(--fs-lg);font-weight:var(--fw-semibold)}
.db-mkh .res{color:var(--text-2)}
.db-flow{display:flex;align-items:center;gap:8px;padding-left:22px;min-width:0}
.db-flow .db-name{max-width:10em}
.db-thr{flex:none;overflow:visible}
.db-thr .st{stroke:var(--silver);stroke-dasharray:4 3;stroke-linecap:round}
.db-thr.w1 .st{stroke-width:1}.db-thr.w2 .st{stroke-width:1.5}.db-thr.w3 .st{stroke-width:2}
.db-thr .n{font:var(--fw-semibold) 10px var(--sans);fill:var(--text-2)}
.db-won,.db-grey,.db-own{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding-left:22px;color:var(--text-2)}
.db-grey{color:var(--muted)}.db-won .net{color:var(--text)}
.db-btail{display:flex;align-items:center;gap:16px;padding-top:12px;border-top:1px dashed var(--line-strong);color:var(--muted)}
.db-btail .me{margin-left:auto;display:inline-flex;align-items:center;gap:8px;color:var(--text-2)}
.db-btail .me .db-camt{font-size:var(--fs-xl);font-weight:var(--fw-semibold)}
/* 币榜 */
.db-bcols{display:grid;grid-template-columns:minmax(0,1fr) 48px minmax(0,1fr);align-items:start}
.db-bcol .hd{height:24px;font-size:var(--fs-xs);color:var(--muted)}
.db-br{display:flex;align-items:center;gap:8px;height:28px;min-width:0}
.db-br .rk{width:14px;color:var(--muted);text-align:right}
.db-br .db-name{font-size:var(--fs-md)}
.db-br .bal{margin-left:auto;color:var(--text-2)}.db-br .bal.hid{color:var(--muted)}
.db-br .mv{width:28px;text-align:right;font-size:var(--fs-sm)}
.db-links{display:block;overflow:visible}
.db-links path{fill:none;stroke-width:1.2}.db-links .up{stroke:var(--ok)}.db-links .down{stroke:var(--danger)}.db-links .zero{stroke:var(--line-strong)}
/* 队友折页 */
.db-mate{display:flex;flex-direction:column;gap:12px}
.db-mhd{display:flex;align-items:center;gap:6px;flex-wrap:wrap;color:var(--muted)}
.db-msec{display:grid;grid-template-columns:72px minmax(0,1fr);column-gap:12px;align-items:start}
.db-msec>.k{font-size:var(--fs-xs);color:var(--muted);line-height:20px}
.db-achs{display:flex;flex-wrap:wrap;gap:8px}
.db-achs.col{flex-direction:column}
.db-ach{display:inline-flex;align-items:center;gap:8px;min-width:0;max-width:220px}
.db-ach .tx{display:flex;flex-direction:column;min-width:0}
.db-ach .tx b{font-size:var(--fs-sm);font-weight:var(--fw-semibold);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.db-ach .tx small{font-size:var(--fs-xs);color:var(--muted)}
.db-more{position:relative;height:40px;min-width:40px;padding:0 10px;border-radius:var(--r-md);border:1px dashed var(--line-strong);background:none;color:var(--text-2);font:var(--fw-semibold) var(--fs-sm)/1 var(--sans);cursor:pointer}
.db-pop{position:absolute;z-index:7;margin-top:4px;padding:12px;border-radius:var(--r-md);background:var(--bg-deep);box-shadow:inset 0 0 0 1px var(--line-strong),0 8px 24px color-mix(in srgb,var(--bg-deep) 70%,transparent);
  display:flex;flex-direction:column;gap:8px;max-height:360px;overflow:auto}
.db-titles{display:flex;flex-direction:column;gap:6px}
.db-sx{display:flex;flex-direction:column;gap:4px}
.db-brk{font-size:var(--fs-sm);color:var(--muted);margin:0 0 6px}
.db-sx .axh{display:grid;grid-template-columns:minmax(84px,auto) minmax(0,1fr) 32px 32px 12px;align-items:center;gap:8px;width:100%;min-height:28px;padding:2px 0;border:0;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}
.db-sx .axh:disabled{cursor:default}
.db-sx .axh:focus-visible{outline:2px solid var(--gwen);outline-offset:2px}
.db-sx .ax.open .chev{transform:rotate(-135deg) translate(-1px,-1px)}
.db-sx .subs[hidden]{display:none}
.db-sx .subs .ss{min-width:28px;text-align:right;color:var(--text);font-weight:var(--fw-semibold)}
.db-sx .axh .nm{display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-sm)}
.db-sx .tk,.db-sx .mb{display:block;height:6px;border-radius:3px;background:var(--surface-2);position:relative;overflow:hidden}
.db-sx .tk::after,.db-sx .mb::after{content:"";position:absolute;inset:0 auto 0 0;width:var(--w);background:var(--th,var(--gwen))}
.db-sx .mb{height:3px;opacity:.8}
.db-sx .pv{font-weight:var(--fw-semibold);text-align:right}
.db-sx .rk{font-size:var(--fs-xs);color:var(--muted);text-align:right}
.db-sx .subs{list-style:none;margin:4px 0 0;padding:0 0 0 22px;display:grid;gap:3px}
.db-sx .subs li{display:grid;grid-template-columns:minmax(0,1fr) auto 64px auto;align-items:center;gap:8px;font-size:var(--fs-xs);color:var(--text-2)}
.db-sx .subs .sv{color:var(--text)}
.db-titles .ln{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.db-titles .chg{font-size:var(--fs-sm);color:var(--text-2)}
.db-titles .tn{font-weight:var(--fw-semibold)}
.db-cline{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.db-cline .b{color:var(--text)}.db-cline .arr,.db-duo .arr{color:var(--muted)}
.db-duo{display:flex;flex-wrap:wrap;gap:0 6px;align-items:center;color:var(--text-2)}
.db-duo small{margin-left:2px;font-size:var(--fs-xs)}
.db-skel{display:flex;flex-direction:column;gap:6px}
.db-skel i{display:block;height:8px;border-radius:2px;background:var(--surface-2)}
.db-skel i:nth-child(2){width:70%}.db-skel i:nth-child(3){width:40%}
.db-full{margin-top:12px}
.db-err{display:flex;align-items:center;gap:16px;padding:24px 0}
.db-rcv{margin-top:12px}
.db-rchd{margin-bottom:12px}
:lang(en) .db-tag,:lang(es) .db-tag{letter-spacing:.08em}
/* 全局 lite 规则只压 transition-duration，没写 property 的元素会按默认 all 把 d / height / transform 也过渡掉：lite 只留不位移的属性 */
html[data-motion=lite] .db,html[data-motion=lite] .db *,html[data-motion=lite] .db-reopen{transition-property:opacity,color,background-color,border-color,stroke,fill!important;transition-duration:var(--d-lite)!important}
html[data-motion=off] .db *,html[data-motion=off] .db-reopen{transition:none!important}
@container db (max-width:700px){.db-tlg,.db-kpr{grid-template-columns:120px minmax(0,1fr)}.db-kpr{grid-template-columns:120px minmax(0,1fr) 40px}.db-row .db-name{font-size:var(--fs-2xl)}}
`;
document.head.append(css);

if (W.PARTYUI) build();
W.DEBRIEF = {onState, open: openPanel, collapse, switchTo, isOpen: () => S.open, _S: S};
})();
