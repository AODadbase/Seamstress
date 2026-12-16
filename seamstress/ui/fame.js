// 名人堂（U6；plan E.10 / E.11，分镜 §5.2 单挑卡、§6 商店抽屉、§6a 称号 ID 横幅特效）。
// 组排页头的"名人堂"入口 → 右侧 480px 抽屉（我的称号 / 可购买 · 未解锁 · 已拥有 / 按档分组的卡片 / 购买确认 / 装备）；
// 成员卡上的称号缎带（3 档 × active / contested / challenging / lost）与整张成员卡的 ID 横幅特效（ui/tfx.js）；#pt-duels 的单挑卡（pending / locked /
// 结算赢 / 结算输 + 重赛 / 作废）与结算演出（剪缎带 → 线迁到赢家缎带 → 雾环 → 奖池币飞到赢家头像）。
// 只用 :root token；时长 MO.D、缓动 MO.EC / MO.E；档位只问 MO.level()；JS 动效全在共享时钟或 WAAPI 上（__moAdv 可推进），空闲 0 循环。
// 数据：fame_view / fame_buy / fame_equip / fame_rematch（A.4 #12–#15）+ party_view.members[].fame / duels（A.4 #2′）。
// 接手 FAME_CAT：启动就拉 fame_view 填 setFameCat（回顾页 RECAP.names.fame 钩子不变）。
'use strict';   // 块内函数声明不外泄到全局（index.html 内联脚本也有 tok / h 等名字）
{
const W = window, NS = 'http://www.w3.org/2000/svg';
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = () => MO.D, EC = () => MO.EC;
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const fmt = v => { const n = num(v); return n == null ? '—' : Math.round(n).toLocaleString(); };
const sgn = v => { const n = num(v); return n == null ? '—' : (n > 0 ? '+' : n < 0 ? '−' : '') + fmt(Math.abs(n)); };
const zh = () => typeof LANG !== 'undefined' && LANG === 'zh';
const visible = () => !W.NAV || NAV.page === 'party';
const TIERS = ['silver', 'gold', 'prism'];
const ACTIVE = new Set(['active', 'none']);          // 'none' = 有称号但没进单挑判定（大厅）：照常生效

const F = {view: null, by: {}, loading: null, err: '', seg: 'buy', dw: null, dlg: null, played: new Set(), prevUnlocked: null,
  pendingEquip: '', duelPrev: new Map(), timer: null, swIO: null, condOpen: new Set(), stayOwned: new Set(), under: false,
  seen: null, sess: new Set(), rdIO: null};
const cat = id => F.by[id] || (typeof FAME_CAT !== 'undefined' && FAME_CAT && FAME_CAT[id]) || null;
const nameOf = id => { const c = cat(id); return c ? (zh() ? c.zh : c.en) || c.en || c.zh : ''; };
const memName = (v, pid) => { const m = ((v && v.members) || []).find(x => x.pid === pid); return m ? m.name : ''; };

// ---------------------------------------------------------------- 数据
async function load() {
  if (F.loading) return F.loading;
  F.loading = (async () => {
    try { setView(await api('fame_view')); F.err = ''; }
    catch (e) { F.err = (e && e.code) || 'error'; }
    F.loading = null;
    if (F.dw && !F.dw.hidden) renderDrawer();
    renderEntry();
  })();
  return F.loading;
}
function setView(v) {
  if (!v || !Array.isArray(v.catalog)) return;
  F.view = v; F.by = Object.fromEntries(v.catalog.map(c => [c.id, c]));
  if (W.setFameCat) setFameCat(v.catalog);
  // "条件刚满足"（分镜 §6）：解锁集合比上一次多了 → 抽屉没开时发 toast（入口线结由下面的 NEW 记录给出）；第一次加载只记基线
  const un = new Set(v.catalog.filter(c => c.unlocked && !c.owned).map(c => c.id));
  if (F.prevUnlocked) {
    const add = [...un].filter(id => !F.prevUnlocked.has(id));
    if (add.length && !(F.dw && !F.dw.hidden) && W.toast) toast(t('fm_unlocked_toast', {t: nameOf(add[0])}));
  }
  F.prevUnlocked = un;
  // NEW（visual-language §4.3）：已读记录存在本机（localStorage），第一次加载只记基线（老用户不会满屏 NEW）
  if (!F.seen) F.seen = seenLoad() || seenBase(v);
  if (W.TFRAME) TFRAME.rest(v.equipped || '');     // 常驻滚边跟着当前装备走（没装备 = 不挂）
}

// ---------------------------------------------------------------- NEW / 未读（BACKLOG-2.2 0-e；visual-language §4.3）
// 新 = 已拥有但没看过（o），或可购买但没看过（b）。已读 = 卡片在抽屉视口里连续 ≥ --d-seen、窗口可见、不在称号演出中；
// 已读立刻记进本机，但粉色线结留到关抽屉才拿掉（F.sess：这次打开里显示过线结的），不在用户眼前消失。
// 入口线结上的数字 = 还没"进过门"的新称号数（a）；打开抽屉即清零，下层的线结保留到各自已读。
// 以前 openDrawer() 一打开就 F.fresh.clear()，卡片上的 NEW 还没画出来就被清掉了，而且只有"可购买"段挂 .fm-new。
const SEEN_KEY = 'fm_seen';
function seenLoad() {
  try { const o = JSON.parse(localStorage.getItem(SEEN_KEY) || 'null'); if (o && Array.isArray(o.o) && Array.isArray(o.b)) return {o: new Set(o.o), b: new Set(o.b), a: new Set(o.a || [])}; }
  catch (e) { /* 隐私模式 / 手改坏了：当作第一次 */ }
  return null;
}
function seenSave() { try { localStorage.setItem(SEEN_KEY, JSON.stringify({o: [...F.seen.o], b: [...F.seen.b], a: [...F.seen.a]})); } catch (e) { /* 隐私模式 */ } }
function seenBase(v) {
  const s = {o: new Set(v.catalog.filter(c => c.owned).map(c => c.id)), b: new Set(v.catalog.filter(c => c.unlocked && !c.owned).map(c => c.id)), a: new Set()};
  F.seen = s; seenSave(); return s;
}
const newKey = c => (c.owned ? 'o:' : 'b:') + c.id;
function isNew(c) { const s = F.seen; if (!s || !c) return false; return c.owned ? !s.o.has(c.id) : c.unlocked ? !s.b.has(c.id) : false; }
const showsNew = c => isNew(c) || F.sess.has(newKey(c));
function unread() { return F.view ? F.view.catalog.filter(isNew) : []; }
function markSeen(key) {
  const [k, id] = [key.slice(0, 1), key.slice(2)]; if (!F.seen) return;
  const set = k === 'o' ? F.seen.o : F.seen.b; if (set.has(id)) return;
  set.add(id); seenSave(); renderEntry();
  const tab = F.dw && F.dw.querySelector('.fm-seg'); if (tab) segKnots(tab);
}
// 粉色线结（只表示"新 / 未读"；白名单 --stitch-pink）+ i18n 的"新"字：两者一起出现，不只有文字
function knot(n) {
  const i = h('i', 'fm-new'); i.setAttribute('aria-hidden', 'true');
  i.innerHTML = '<svg viewBox="0 0 12 12"><path class="tl" d="M6 7.2l2 3.8M6 7.2l-.8 4"/><circle class="kn" cx="6" cy="5" r="3.2"/></svg>';
  i.append(h('b', null, n != null ? fmt(n) : t('fm_new')));
  return i;
}
// 视口内 ≥ --d-seen 才算看过：IntersectionObserver 记进出，共享时钟上等（__moAdv 可推进）；条件不满足就再等一轮
function watchNew(root) {
  if (F.rdIO) F.rdIO.disconnect();
  const els = root.querySelectorAll('[data-new]'); if (!els.length) return;
  const ok = el => el._fmIn && el.isConnected && !document.hidden && F.dw && F.dw.classList.contains('on') && !F.under && !F.dlg && !(W.TFRAME && TFRAME._S.job);
  const arm = el => { const tk = el._fmTk = {}; MO.wait(D().seen).then(() => { if (el._fmTk !== tk || !el._fmIn || !el.isConnected) return; if (ok(el)) markSeen(el.dataset.new); else arm(el); }); };
  const io = W.IntersectionObserver ? new IntersectionObserver(es => es.forEach(e => { const el = e.target; el._fmIn = e.isIntersecting && e.intersectionRatio >= .6; if (el._fmIn) arm(el); else el._fmTk = null; }), {root, threshold: [0, .6, 1]}) : null;
  if (io) { F.rdIO = io; els.forEach(el => io.observe(el)); }
}
function segKnots(sg) {
  if (!F.view) return;
  const n = {buy: 0, locked: 0, owned: 0}; unread().forEach(c => { n[segOf(c)]++; });
  sg.querySelectorAll('[data-seg]').forEach(b => { let k = b.querySelector('.fm-segk'); const c = n[b.dataset.seg];
    if (!c) { if (k) k.remove(); return; } if (!k) { k = knot(c); k.className = 'fm-new fm-segk'; b.append(k); } else k.querySelector('b').textContent = fmt(c); });
}
// 段内排序（visual-language §4.3）：新 → 已装备 → 已拥有 → 可购买（买得起在前）→ 进行中（进度倒序）→ 未解锁；同档保持目录顺序
function prog(c) { const r = c.req || []; return r.length ? r.reduce((a, x) => a + Math.min(1, (num(x.have) || 0) / (num(x.need) || 1)), 0) / r.length : 0; }
function rank(c, v) {
  if (showsNew(c)) return 0;
  if (c.id === v.equipped) return 1;
  if (c.owned) return 2;
  if (c.unlocked) return c.price <= (v.balance || 0) ? 3 : 4;
  return 6 - prog(c);
}
const sortCards = (xs, v) => xs.map((c, i) => [rank(c, v), i, c]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);

// ---------------------------------------------------------------- 来源行（visual-language §4.4）：每张称号卡底部固定一行，从 fame_view 的 req 推出
// 已拥有："由「…」解锁"；可购买："已达成「…」，可以购买"；起步称号（无条件）单独一句。能对应到成就的点一下跳针织成就。
// 解锁日期 / 第几个称号 fame_view 里没有，不编（§2.3 编号必须是真信息）。
const reqName = r => r.kind === 'hidden' ? t('fm_req_hidden') : (zh() ? r.zh : r.en) || r.en || r.zh || '';
function source(c) {
  const req = c.req || [];
  if (!req.length) return {text: t(c.owned ? 'fm_src_starter' : 'fm_src_buy_starter'), r: null};
  const r = req.find(x => (x.kind === 'ach' || x.kind === 'family') && x.id) || req[0], n = req.length - 1;
  const k = c.owned ? (n ? 'fm_src_owned_n' : 'fm_src_owned') : (n ? 'fm_src_buy_n' : 'fm_src_buy');
  return {text: t(k, {a: reqName(r), n: fmt(n)}), r: (r.kind === 'ach' || r.kind === 'family') && r.id ? r : null};
}
function srcLine(c) {
  const {text, r} = source(c), p = h('p', 'fm-src'), el = r ? h('button', 'fm-srcb') : h('span', 'fm-srcb');
  el.append(h('span', 'tx', text)); el.title = text;
  if (r) { el.type = 'button'; el.title = text + ' · ' + t('fm_req_open'); el.onclick = () => openAch(r.id, el); }
  p.append(el);
  return p;
}
// 名牌信息条（tframe.js）：档位 · 来源（+ 借用风格的那一条真数据）
function plateInfo(c) {
  const v = F.view, out = [t('rar_' + c.rarity), source(Object.assign({}, c, {owned: true})).text];
  const st = W.TFRAME ? TFRAME.styleOf(c.id) : 'base';
  if (st === 'cover' && v && v.counts) out.push(t('tf_collect', {a: fmt(v.counts.owned), b: fmt(v.counts.total)}));
  if (st === 'draft') { const r = (c.req || []).find(x => (num(x.need) || 1) > 1); if (r) out.push(reqName(r) + ' ' + big(Math.min(num(r.have) || 0, num(r.need))) + ' / ' + big(num(r.need))); }
  return out;
}
function preview(id, opener) {
  const c = cat(id); if (!c || !W.TFRAME) return;
  TFRAME.show(id, {name: nameOf(id), info: plateInfo(c), rest: (F.view && F.view.equipped) || '', trigger: 'preview', say: t('tf_say_preview', {t: nameOf(id)})});
  if (opener && opener.isConnected) opener.focus({preventScroll: true});
}

// ---------------------------------------------------------------- 缎带（成员卡 / 抽屉 / 单挑卡共用；回顾页的 RECAP.ribbon 是同一块布）
// state：active / contested / challenging / lost；mine = 我的（左端蝴蝶结 + active 时 --gwen 平针框）；chalk = 未解锁（粉笔缎带）
const RO = W.ResizeObserver ? new ResizeObserver(es => es.forEach(e => drawFrame(e.target))) : null;
function ribbon(id, o = {}) {
  const c = cat(id), name = o.name || nameOf(id), st = o.state || 'active';
  const w = h('span', 'fm-rb s-' + st + (o.mine ? ' mine' : '') + (o.chalk ? ' chalk' : '') + (o.sm ? ' sm' : ''));
  const r = W.RECAP ? RECAP.ribbon(name, {mine: !!o.mine && !o.chalk, rarity: o.chalk ? '' : c ? c.rarity : '', small: !!o.sm}) : h('span', 'rc-rib', name);
  w.append(r);
  const framed = !o.chalk && ((o.mine && st === 'active') || st === 'contested' || st === 'challenging') || o.chalk;
  if (framed) { const f = sv('svg', {class: 'fm-frame' + (o.chalk || st !== 'active' ? ' chalk' : ''), 'aria-hidden': 'true'}); w.append(f); if (RO) RO.observe(w); }
  if (st === 'lost') r.append(h('i', 'fm-strike'));
  if (st === 'contested' || st === 'challenging') w.append(h('span', 'fm-tag', t(st === 'contested' ? 'fm_state_contested' : 'fm_state_challenging')));
  const tip = {active: o.mine ? t('fm_tip_mine_active') : t('fm_tip_active'), contested: t('fm_tip_contested'), challenging: t('fm_tip_challenging'), lost: t('fm_tip_lost')}[st] || '';
  w.title = name + (tip && !o.chalk ? ' · ' + tip : '');
  return w;
}
// 框：我的 active = --gwen 平针（3 2.4，一形一义"我的 / 正在生效"）；争夺 / 挑战 / 未解锁 = 粉笔虚线。量出缎带尺寸再画（字体载入后 RO 会重画）
function drawFrame(w) {
  const f = w.querySelector(':scope > .fm-frame'), r = w.querySelector('.rc-rib'); if (!f || !r) return;
  const bw = r.offsetWidth, bh = r.offsetHeight; if (!bw) return;
  const pad = 3, W2 = bw + pad * 2, H2 = bh + pad * 2;
  f.setAttribute('viewBox', `0 0 ${W2} ${H2}`); f.setAttribute('width', W2); f.setAttribute('height', H2);
  f.style.left = (r.offsetLeft - pad) + 'px'; f.style.top = (r.offsetTop - pad) + 'px';
  let rc = f.querySelector('rect'); if (!rc) rc = sv('rect', {rx: 3}, f);
  rc.setAttribute('x', .75); rc.setAttribute('y', .75); rc.setAttribute('width', W2 - 1.5); rc.setAttribute('height', H2 - 1.5);
}
function fit(root) { (root || document).querySelectorAll('.fm-rb').forEach(drawFrame); }

// ---------------------------------------------------------------- 组排页：入口 + 成员横幅 + 单挑卡（挂在 party.js 的钩子上）
let entry = null;
function ensureEntry() {
  const head = document.querySelector('#pt .pt-head'); if (!head) return null;
  if (entry && entry.isConnected) return entry;
  entry = h('button', 'fm-entry'); entry.type = 'button';
  entry.innerHTML = '<span class="fm-ebow" aria-hidden="true"></span><span class="fm-etx"><b></b><small></small></span><i class="fm-knot" hidden><svg viewBox="0 0 12 12" aria-hidden="true"><path class="tl" d="M6 7.2l2 3.8M6 7.2l-.8 4"/><circle class="kn" cx="6" cy="5" r="3.2"/></svg><b></b></i>';
  if (W.RECAP) entry.querySelector('.fm-ebow').append(RECAP.bow(.72));
  entry.onclick = () => openDrawer('buy', entry);
  head.append(entry);
  return entry;
}
function renderEntry() {
  const e = ensureEntry(); if (!e) return;
  e.querySelector('b').textContent = t('fame_shop_title');
  e.querySelector('small').textContent = t('fm_entry_sub');
  const k = e.querySelector('.fm-knot'), n = F.seen ? unread().filter(c => !F.seen.a.has(newKey(c))).length : 0, on = n > 0;
  k.querySelector('b').textContent = on ? fmt(n) : '';
  if (k.hidden === on) { k.hidden = !on; if (on && lvl() === 'full') k.animate([{transform: 'scale(.94)', opacity: 0, easing: EC().pop}, {transform: 'none', opacity: 1}], {duration: D().pop, easing: 'linear'}); }
  e.setAttribute('aria-label', t('fame_shop_title') + '，' + t('fm_entry_sub') + (on ? '，' + t('fm_knot_n', {n: fmt(n)}) : ''));
}

// 成员卡：缎带进 .pt-rb，active 的成员整张卡挂 ID 横幅（TFX）；首次出现按顺序错开播放一次，装备那一刻从缎带端播。
// PM 裁定 1（gate U6）：每个会话每位玩家每个称号只播一次（F.played 不随进出组排页清空）；换装备 = 新的 pid:称号，再播。
const SM_W = 300;                                   // 卡宽 < 300（960 宽两列）用小缎带
const rowRO = W.ResizeObserver ? new ResizeObserver(es => es.forEach(e => { const r = e.target, w = Math.round(r.clientWidth); if (r._fmW !== w) { r._fmW = w; layoutRow(r); } })) : null;
// 缎带尺寸跟卡宽走（PM 裁定 5：窗口一变立即切换，不等刷新）；缎带上的字放不下（被截）就把缎带换到名字下面一整行（gate U6 非阻断 4）
function layoutRow(row) {
  const f = row._fm, rb = row.querySelector('.pt-rb'); if (!f || !rb || !row.isConnected) return;
  const sm = row.clientWidth < SM_W, cur = rb.querySelector(':scope > .fm-rb');
  if (!cur || cur.classList.contains('sm') !== sm || cur.dataset.id !== f.id) { const n = ribbon(f.id, {mine: f.mine, state: f.state, sm}); n.dataset.id = f.id; rb.replaceChildren(n); }
  row.classList.remove('rb-wrap');
  const tx = rb.querySelector('.rc-rib > .f');
  if (tx && tx.scrollWidth > tx.clientWidth + 1) row.classList.add('rb-wrap');
  fit(row);
}
function onMembers(mems, v) {
  renderEntry();
  if (!F.view && !F.err) load().then(() => { if (PARTYUI._S.view) onMembers(mems, PARTYUI._S.view); });
  const list = (v && v.members) || [], rows = [...mems.querySelectorAll('.pt-mem[data-key]')], queue = [], hang = [];
  // 先把所有缎带放进去（卡片高度随之定下），再量尺寸挂横幅
  rows.forEach((row, i) => {
    const m = list[i]; if (!m) return;
    const rb = row.querySelector('.pt-rb'), fm = m.fame;
    if (!fm || !fm.id || !rb || !cat(fm.id)) { if (rb) rb.replaceChildren(); if (row._tfx) TFX.mount(row, null); row.classList.remove('fm-has', 'rb-wrap'); row._fm = null; return; }
    row._fm = {id: fm.id, mine: !!m.me, state: fm.state === 'none' ? 'active' : fm.state};
    rb.replaceChildren();
    row.classList.add('fm-has');
    layoutRow(row);
    if (rowRO && !row._fmRO) { row._fmRO = true; row._fmW = Math.round(row.clientWidth); rowRO.observe(row); }
    if (ACTIVE.has(fm.state) && W.TFX) hang.push([row, m, fm]); else if (row._tfx) TFX.mount(row, null);
  });
  hang.forEach(([row, m, fm]) => {
    const opt = {bow: () => row.querySelector('.pt-rb .rc-bow')};
    if ((!row._tfx || row._tfx.id !== fm.id) && !row._tfxPlaying) { TFX.mount(row, fm.id, opt); TFX.bindHover(row); }
    const key = (m.pid || row.dataset.key) + ':' + fm.id;
    if (visible() && !F.played.has(key)) {
      F.played.add(key);
      if (m.me && F.pendingEquip === fm.id) { F.pendingEquip = ''; TFX.play(row, 'equip'); }
      else queue.push(row);
    }
  });
  if (queue.length) TFX.stagger(queue, 'first');
  renderDuels(v);
}
function replay() {                    // 进入组排页：只播本会话还没播过的（PM 裁定 1）；悬停重播的"每次进页 1 次"重新计
  const mems = document.querySelector('#pt .pt-mems'); if (!mems) return;
  TFX.resetHover(mems);
  const v = PARTYUI._S.view, list = (v && v.members) || [], rows = [...mems.querySelectorAll('.pt-mem[data-key]')], queue = [];
  rows.forEach((row, i) => { const m = list[i]; if (!row._tfx || !m || !m.fame) return; const key = (m.pid || row.dataset.key) + ':' + m.fame.id;
    if (!F.played.has(key)) { F.played.add(key); queue.push(row); } });
  if (queue.length) TFX.stagger(queue, 'first');
}
function leave() { document.querySelectorAll('#pt .pt-mem.tfx').forEach(r => TFX.stop(r)); }

// ---------------------------------------------------------------- 单挑卡（E.11；分镜 §5.2）
function avatar(name, me) {
  const a = h('span', 'pt-av ' + (me ? 'me' : 'on'));
  a.append(h('span', 'pf'), h('span', 'ini', (String(name || '?').trim()[0] || '?').toUpperCase()));
  const s = sv('svg', {viewBox: '0 0 40 40', class: 'ring', 'aria-hidden': 'true'}, a); sv('circle', {cx: 20, cy: 20, r: 18.5, class: 'r0'}, s);
  return a;
}
function duelKey(d) { return d.round + ':' + d.title; }
function renderDuels(v) {
  const box = document.querySelector('#pt-duels'); if (!box) return;
  const ds = ((v && v.duels) || []).filter(d => d && d.title && cat(d.title));
  const prev = F.duelPrev, next = new Map(), out = [], settleNow = [];
  ds.forEach(d => {
    const k = duelKey(d), was = prev.get(k);
    next.set(k, d.state);
    const card = duelCard(d, v);
    if (d.state === 'settled' && was && was !== 'settled' && visible()) settleNow.push([card, d]);
    if (!was && d.state === 'pending' && visible() && prev.size + out.length >= 0 && F.duelSeen) card._appear = true;
    out.push(card);
  });
  F.duelPrev = next; F.duelSeen = true;
  box.replaceChildren(...out);
  box.hidden = !out.length;
  fit(box);
  out.filter(c => c._appear).forEach(appear);
  settleNow.forEach(([c, d]) => playDuelSettle(c, d, v));
  tickLock(v);
}
function duelCard(d, v) {
  const me = (d.members || []).find(x => x.me), others = (d.members || []).filter(x => !x.me), title = nameOf(d.title);
  const c = h('section', 'fm-duel s-' + d.state); c.dataset.k = duelKey(d); c.dataset.state = d.state; c.setAttribute('aria-label', t('fm_duel_head', {t: title}));
  const hd = h('div', 'fm-dhd'); hd.append(W.RECAP ? RECAP.duelGlyph(16) : h('span'));
  const h4 = h('h4', null, t('fm_duel_head', {t: title})); hd.append(h4);
  const how = h('button', 'fm-how', '?'); how.type = 'button'; how.title = t('fm_duel_how'); how.setAttribute('aria-label', t('fm_duel_how_l') + '：' + t('fm_duel_how')); hd.append(how);
  if (d.state === 'locked') hd.append(h('span', 'fm-dtag', t('pt_locked_tag')));
  if (d.state === 'void') hd.append(h('span', 'fm-dtag', t('fm_void_tag')));
  c.append(hd);
  // 规则句：第一人称（我是单挑一方）/ 第三人称（旁观）；名字、称号、数字全部来自数据
  const names = (d.members || []).map(x => x.me ? '' : x.name || '—');
  const rule = me ? t('fm_duel_rule_me', {o: others.map(x => x.name || '—').join('、'), t: title}) : t('fm_duel_rule_3p', {a: names.filter(Boolean).join('、'), t: title});
  if (d.state === 'pending' || d.state === 'locked') c.append(h('p', 'fm-rule', rule));
  // 两个头像 + 静止绷直的 --silver 线 + 中间针尖相对（单挑线不属于任何一方）
  const vs = h('div', 'fm-vs');
  const res = d.result || null, lines = res ? Object.fromEntries((res.lines || []).map(l => [l.pid, l.delta])) : {};
  const side = (x, i) => {
    const s = h('div', 'fm-side' + (res && res.winner === x.pid ? ' win' : res && !d.void ? ' lose' : '')); s.dataset.pid = x.pid;
    s.append(avatar(x.name, x.me));
    const tx = h('div', 'fm-stx');
    tx.append(h('b', 'nm' + (x.me ? ' me' : ''), x.me ? t('pt_you') : x.name || '—'));
    const st = num(x.stake) || 0;
    tx.append(h('span', 'sk', x.me ? (st ? t(d.state === 'pending' ? 'fm_duel_you_auto' : 'fm_duel_you', {x: fmt(st)}) : t('fm_duel_no_stake')) : (st ? t('fm_duel_other', {x: fmt(st)}) : t('fm_duel_no_stake'))));
    const holderLost = res ? (res.winner !== x.pid) : (d.holder && d.holder.pid && d.holder.pid !== x.pid && d.rematch);
    const rbState = res ? (res.winner === x.pid ? 'active' : 'lost') : d.rematch ? (d.holder && d.holder.pid === x.pid ? 'contested' : 'challenging') : 'contested';
    tx.append(ribbon(d.title, {mine: x.me, state: d.state === 'void' ? 'contested' : rbState, sm: true}));
    if (res && lines[x.pid] != null) { const dl = lines[x.pid]; const b = h('span', 'dl ' + (dl > 0 ? 'up' : dl < 0 ? 'down' : 'zero'), sgn(dl)); tx.append(b); }
    s.append(tx);
    return s;
  };
  const mid = h('div', 'fm-mid');
  const ms = sv('svg', {class: 'fm-line', viewBox: '0 0 100 14', preserveAspectRatio: 'none', 'aria-hidden': 'true'}, mid);
  sv('line', {x1: 0, y1: 7, x2: 100, y2: 7}, ms);
  const nd = h('span', 'fm-nd'); if (W.RECAP) nd.append(RECAP.duelGlyph(22)); mid.append(nd);
  const pot = (d.members || []).reduce((a, x) => a + (num(x.stake) || 0), 0);
  // 结算后奖池已经飞给赢家：数字留作记录，淡成"已发放"（gate U6 非阻断 6）
  if (pot > 0) { const paid = !!res && !d.void, p = h('span', 'fm-pot' + (paid ? ' paid' : '')); if (W.COIN) p.append(COIN.el(14)); p.append(h('b', null, fmt(pot))); if (paid) p.append(h('small', null, t('fm_pot_paid'))); p.title = t('fm_pot'); mid.append(p); }
  const ms2 = d.members || [];
  vs.append(side(ms2[0] || {}, 0), mid, side(ms2[1] || {}, 1));
  c.append(vs);
  if (ms2.length > 2) c.append(h('p', 'fm-dmore', t('fm_duel_more', {n: ms2.length - 2})));
  const ft = h('div', 'fm-dft');
  if (d.state === 'pending') {
    if (d.rematch) { const rm = ms2.find(x => d.holder && x.pid !== d.holder.pid); ft.append(h('p', 'fm-note', t('fm_rematch_on', {n: rm ? (rm.me ? t('pt_you') : rm.name) : '—', x: fmt(rm && rm.stake)}))); }
    const lk = h('p', 'fm-lock'); lk.dataset.lock = '1'; ft.append(lk);
    if (me) ft.append(h('p', 'fm-note', num(d.rematch_cost) > 0 ? t('fm_duel_if_lose', {x: fmt(d.rematch_cost)}) : t('fm_duel_if_lose0')));
  } else if (d.state === 'locked') {
    const seam = sv('svg', {class: 'fm-seam', viewBox: '0 0 100 8', preserveAspectRatio: 'none', 'aria-hidden': 'true'}, ft);
    sv('line', {x1: 1, y1: 4, x2: 99, y2: 4, class: 'ln'}, seam);
    ft.append(h('p', 'fm-note', t('pt_line_locked')));
  } else if (d.state === 'void') {
    ft.append(h('p', 'fm-res', t('fm_duel_void')));
  } else if (res) {
    const wn = ms2.find(x => x.pid === res.winner), won = wn && wn.me;
    const rr = h('div', 'fm-res'); rr.append(h('b', null, won ? t('fm_duel_won_me', {t: title}) : me ? t('fm_duel_lost_me', {w: (wn && wn.name) || '—', t: title}) : t('fm_duel_won_3p', {w: (wn && wn.name) || '—', t: title})));
    const sc = res.scores || {}, pa = ms2[0] && sc[ms2[0].pid], pb = ms2[1] && sc[ms2[1].pid];
    if (pa && pb) rr.append(h('span', 'fm-sc', t('fm_scores', {a: pa[0], b: pb[0]})));
    ft.append(rr);
    if (me && !won) {
      const row = h('div', 'fm-btns');
      const sw = h('button', 'btn', t('fm_switch_title')); sw.type = 'button'; sw.onclick = () => openDrawer('owned', sw);
      const cost = num(d.rematch_cost) || 0;
      const rm = h('button', 'btn fill', cost > 0 ? t('fm_rematch', {x: fmt(cost)}) : t('fm_rematch0')); rm.type = 'button';
      rm.onclick = () => rematch(d, rm, false);
      const msg = h('p', 'fm-merr'); msg.setAttribute('role', 'alert');
      row.append(sw, rm); ft.append(row, msg);
    }
  }
  c.append(ft);
  if (W.RECAP) c.append(RECAP.lace('fm-dlace'));
  return c;
}
// 锁定倒计时：每秒只换文字（同 U5 的盘口倒计时，不订阅 MO.run，不做动画）
function tickLock(v) {
  clearTimeout(F.timer);
  const els = [...document.querySelectorAll('#pt-duels [data-lock]')]; if (!els.length) return;
  const b = v && v.bets, base = b && num(b.timer);
  if (base == null || b.state !== 'open') { els.forEach(e => { e.textContent = t('fm_duel_lock'); }); return; }
  if (F.tRound !== b.round || F.tBase !== base) { F.tRound = b.round; F.tBase = base; F.tAt = Date.now(); }
  const step = () => {
    const left = Math.max(0, Math.round(F.tBase - (Date.now() - F.tAt) / 1000));
    const s = String(Math.floor(left / 60)).padStart(2, '0') + ':' + String(left % 60).padStart(2, '0');
    document.querySelectorAll('#pt-duels [data-lock]').forEach(e => { e.textContent = t('fm_duel_lock_in', {t: s}); });
    if (left > 0) F.timer = setTimeout(step, 1000);
  };
  step();
}
// 出现：布片缝上（--d-cloth），两根针从两侧对上（±6 → 0，--d-pop --ease-pop）
function appear(c) {
  const lv = lvl(), d = D(), ec = EC();
  if (lv === 'off') return;
  if (lv === 'lite') { c.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'}); return; }
  c.animate([{opacity: 0, transform: 'translateY(6px)', easing: ec.out}, {opacity: 1, transform: 'none'}], {duration: d.cloth, easing: 'linear'});
  const g = c.querySelector('.fm-nd .rc-duelg'); if (!g) return;
  const [a, b] = g.querySelectorAll(':scope > g');
  a.animate([{transform: 'translateX(-6px)', easing: ec.pop}, {transform: 'none'}], {duration: d.pop, delay: d.fold, easing: 'linear', fill: 'backwards'});
  b.animate([{transform: 'translate(22px,0) scale(-1,1)', easing: ec.pop}, {transform: 'translate(28px,0) scale(-1,1)'}], {duration: d.pop, delay: d.fold, easing: 'linear', fill: 'backwards'});
}
// 单挑结算（分镜 §5.2，≤ 1200ms；plan C.7 单挑赢币）：
// 0 结果行缝上（--d-cloth）→ 200 圣洁剪 24px 剪断输家缎带的线（--d-ring-sm），缎带断开、删除线从左画到右 → 480 剪下来的那段线由针领路沿弧线
// 缝向赢家缎带（threadTo，--d-flight --ease-sew）→ 840 赢家缎带缝一圈（#3 --d-ring-sm）+ 雾环套在赢家蝴蝶结上（次要，--d-mist）
// → 1200 奖池那枚 28px 币沿弧线飞到赢家头像（--d-flight）→ 赢家头像圈被线缝一圈（--d-ring-sm）。最后一帧 = 静态。
function playDuelSettle(c, d, v) {
  const lv = lvl(), dd = D(), ec = EC();
  const res = d.result; if (!res) return;
  const win = c.querySelector(`.fm-side[data-pid="${CSS.escape(res.winner)}"]`), lose = c.querySelector('.fm-side.lose');
  const rr = c.querySelector('.fm-res'), btns = c.querySelector('.fm-btns');
  if (lv === 'off') return;
  if (lv === 'lite') { [rr, btns, win && win.querySelector('.fm-rb'), lose && lose.querySelector('.fm-rb')].filter(Boolean).forEach(e => e.animate([{opacity: 0}, {opacity: 1}], {duration: dd.lite, easing: 'linear'})); return; }
  const T0 = 200;
  if (rr) rr.animate([{opacity: 0, transform: 'translateY(4px)', easing: ec.out}, {opacity: 1, transform: 'none'}], {duration: dd.cloth, easing: 'linear'});
  if (btns) btns.animate([{opacity: 0}, {opacity: 0, offset: .9}, {opacity: 1}], {duration: 1200 > dd.tfxPrism ? dd.tfxPrism : dd.tfxPrism, easing: 'linear'});   // 按钮在演出结束后 --d-fold 淡入
  const lrb = lose && lose.querySelector('.fm-rb'), wrb = win && win.querySelector('.fm-rb');
  if (lrb) {
    const strike = lrb.querySelector('.fm-strike');
    if (strike) strike.animate([{transform: 'scaleX(0)'}, {transform: 'scaleX(0)', offset: (T0 + dd.ringSm * .6) / (T0 + dd.ringSm * .6 + dd.base), easing: ec.out}, {transform: 'scaleX(1)'}], {duration: T0 + dd.ringSm * .6 + dd.base, easing: 'linear'});
    lrb.animate([{opacity: 1, filter: 'none'}, {opacity: 1, offset: (T0 + dd.ringSm * .6) / (T0 + dd.ringSm + dd.base)}, {opacity: .62}], {duration: T0 + dd.ringSm + dd.base, easing: 'linear'});
    MO.wait(T0).then(() => snip(lrb));
  }
  if (lrb && wrb) MO.wait(T0 + dd.ringSm + 0).then(() => thread(lrb, wrb, dd.flight - 60));
  if (wrb) MO.wait(T0 + dd.ringSm + dd.flight - 60 + 0).then(() => { sewRing(wrb.querySelector('.rc-rib'), {dur: dd.ringSm, color: wrb.classList.contains('mine') ? 'var(--gwen)' : 'var(--silver)', keep: false}); const bow = wrb.querySelector('.rc-bow'); if (bow) MO.mistRing(bow); });
  const potEl = c.querySelector('.fm-pot .coin'), av = win && win.querySelector('.pt-av');
  // "已发放"等币飞到赢家之后再淡进来（gate U6 小瑕疵 ③：0ms 就写着"已发放"，飞币要到 ~1.2s）
  const paid = c.querySelector('.fm-pot.paid small');
  const paidIn = () => paid && MO.tween(dd.base, q => { paid.style.opacity = q.toFixed(3); }, MO.E.out).then(() => { paid.style.opacity = ''; });
  if (potEl && av && W.COIN) {
    if (paid) paid.style.opacity = '0';
    MO.wait(dd.tfxPrism).then(() => COIN.fly(potEl, av, {size: 28, lift: 36})).then(() => { paidIn(); return sewRing(av, {dur: dd.ringSm, color: 'var(--gold)', round: true}); });
  }
}
// 24px 圣洁剪剪线（词汇表"删除 / 停止 / 失去"）：剪刀从缎带上方落到中点，张 → 合（--d-snip），线断开处两端掉两截线头
function snip(target) {
  const r = target.getBoundingClientRect(), layer = document.querySelector('.mo-layer'); if (!layer || !r.width) return;
  const x = r.left + Math.min(r.width * .45, 60), y = r.top + r.height / 2, dd = D(), ec = MO.E;
  const g = sv('g', {class: 'fm-snip'}, layer);
  const sh = W.NAV && NAV.shears ? NAV.shears(24) : null;
  if (sh) {
    const holder = sv('g', {}, g); holder.append(sh.g);
    const bb = sh.g.getBBox(), k = 24 / Math.max(bb.height, 1);
    const place = (yy, th) => { holder.setAttribute('transform', `translate(${x.toFixed(1)} ${yy.toFixed(1)}) rotate(90) scale(${k.toFixed(3)})`); sh.open(sh, th); };
    place(y - 10, 28);
    MO.tween(dd.ringSm * .55, q => place(y - 10 + 10 * q, 28), ec.out)
      .then(() => MO.tween(dd.snip, q => place(y, 28 * (1 - q)), MO.E.exit))
      .then(() => { bits(g, x, y); return MO.tween(dd.base, q => { place(y - 6 * q, 28 * q); holder.setAttribute('opacity', (1 - q).toFixed(2)); }, ec.out); })
      .then(() => MO.wait(dd.base)).then(() => g.remove());
  } else { bits(g, x, y); MO.wait(dd.seam).then(() => g.remove()); }
}
function bits(g, x, y) {
  const b = [-1, 1].map(() => sv('path', {fill: 'none', stroke: 'var(--silver-lo)', 'stroke-width': 1.2, 'stroke-linecap': 'round'}, g));
  MO.tween(D().base, k => b.forEach((p, i) => { const sd = i ? 1 : -1; p.setAttribute('d', `M${x + sd * (2 + 5 * k)} ${y + 10 * k * k} q${sd * 3} -1 ${sd * 2} ${4 + 2 * k}`); p.setAttribute('opacity', (1 - k).toFixed(2)); }), MO.E.out)
    .then(() => b.forEach(p => p.remove()));
}
// 价值流动（threadTo）：针领路，一段线沿弧线从 a 缝到 b
function thread(a, b, dur) {
  const layer = document.querySelector('.mo-layer'); if (!layer) return Promise.resolve();
  const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
  const x0 = ra.left + ra.width * .45, y0 = ra.top + ra.height / 2, x1 = rb.left + 6, y1 = rb.top + rb.height / 2, cx = (x0 + x1) / 2, cy = Math.min(y0, y1) - 34;
  const g = sv('g', {class: 'fm-thread'}, layer), p = sv('path', {d: `M${x0} ${y0} Q${cx} ${cy} ${x1} ${y1}`, fill: 'none', stroke: 'var(--silver)', 'stroke-width': 1.2, 'stroke-linecap': 'round', 'stroke-dasharray': '4 3'}, g);
  const L = p.getTotalLength(); p.style.strokeDasharray = `${L} ${L}`; p.style.strokeDashoffset = L;
  const nh = W.RECAP ? RECAP.needleHead(g, x0, y0, 1.2) : null;
  return MO.tween(dur, k => {
    p.style.strokeDashoffset = (L * (1 - k)).toFixed(1);
    if (nh) { const q = p.getPointAtLength(L * k), q2 = p.getPointAtLength(Math.min(L, L * k + 1)); nh.setAttribute('transform', `translate(${q.x.toFixed(1)} ${q.y.toFixed(1)}) rotate(${(Math.atan2(q2.y - q.y, q2.x - q.x) * 180 / Math.PI).toFixed(1)}) scale(1.2)`); }
  }, MO.E.sew).then(() => { g.animate([{opacity: 1}, {opacity: 0}], {duration: D().fast, easing: EC().out, fill: 'forwards'}); return MO.wait(D().fast); }).then(() => g.remove());
}
// 缝一圈（词汇表 #3；小元素 --d-ring-sm）：针领路沿元素外缘缝一圈，缝完淡出（最后一帧 = 静态，不留线）
function sewRing(el, o = {}) {
  if (!el || !el.isConnected || lvl() !== 'full') return Promise.resolve();
  const layer = document.querySelector('.mo-layer'), r = el.getBoundingClientRect(); if (!layer || !r.width) return Promise.resolve();
  const pad = 3, x = r.left - pad, y = r.top - pad, w = r.width + pad * 2, hh = r.height + pad * 2, rr = o.round ? hh / 2 : 4;
  const g = sv('g', {class: 'fm-sew'}, layer);
  const p = sv('path', {d: o.round ? `M${x + w / 2} ${y} a${w / 2} ${hh / 2} 0 1 1 -.01 0Z` : `M${x + rr} ${y} H${x + w - rr} Q${x + w} ${y} ${x + w} ${y + rr} V${y + hh - rr} Q${x + w} ${y + hh} ${x + w - rr} ${y + hh} H${x + rr} Q${x} ${y + hh} ${x} ${y + hh - rr} V${y + rr} Q${x} ${y} ${x + rr} ${y}Z`,
    fill: 'none', stroke: o.color || 'var(--gwen)', 'stroke-width': 1.4, 'stroke-linecap': 'round'}, g);
  const L = p.getTotalLength(); p.style.strokeDasharray = `${L} ${L}`; p.style.strokeDashoffset = L;
  const nh = W.RECAP ? RECAP.needleHead(g, x, y, 1.1) : null;
  return MO.tween(o.dur || D().ringSm, k => {
    p.style.strokeDashoffset = (L * (1 - k)).toFixed(1);
    if (nh) { const q = p.getPointAtLength(L * k), q2 = p.getPointAtLength(Math.min(L, L * k + 1)); nh.setAttribute('transform', `translate(${q.x.toFixed(1)} ${q.y.toFixed(1)}) rotate(${(Math.atan2(q2.y - q.y, q2.x - q.x) * 180 / Math.PI).toFixed(1)}) scale(1.1)`); nh.style.opacity = k >= 1 ? 0 : 1; }
  }, MO.E.sew).then(() => { if (o.keep) return 0; g.animate([{opacity: 1}, {opacity: 0}], {duration: D().base, easing: EC().out, fill: 'forwards'}); return MO.wait(D().base); }).then(() => g.remove());
}
async function rematch(d, btn, borrow) {
  const msg = btn.closest('.fm-dft').querySelector('.fm-merr');
  btn.disabled = true; btn.setAttribute('aria-busy', 'true'); if (msg) msg.textContent = '';
  try {
    const r = await api('fame_rematch', {title: d.title, borrow});
    const cap = document.querySelector('#pt-cap .coin-cap');
    if (cap && num(r.balance) != null && cap._bal > r.balance && W.COIN) { if (PARTYUI.expectSpend) PARTYUI.expectSpend(cap._bal - r.balance); COIN.spend(cap, cap._bal - r.balance); }
    if (W.toast) toast(t('fm_rematch_done'));
    PARTYUI.load();
  } catch (e) {
    btn.disabled = false; btn.removeAttribute('aria-busy');
    const code = e && e.code;
    if (code === 'insufficient' && e.extra && num(e.extra.loan_room) >= num(e.extra.need)) { confirmBorrow(e.extra.need, btn, () => rematch(d, btn, true)); return; }
    if (msg) msg.textContent = errText(code, e && e.extra, 'rematch');
    shake(btn);
  }
}
// 错误文案：占位符一律带值（gate U6 阻断 2）；后端没给数时用不带数的句子，绝不露出 {need} / {room}
function errText(code, extra, ctx) {
  const x = extra || {}, need = num(x.need), pv = W.PARTYUI && PARTYUI._S && PARTYUI._S.view, bets = (pv && pv.bets) || {};
  const room = num(x.loan_room != null ? x.loan_room : bets.loan_room);
  if (code === 'insufficient') {
    let s = need != null && need > 0 ? t('err_insufficient', {need: fmt(need)}) : t('fm_err_short_plain');
    if (ctx === 'rematch' && need != null && room != null && need > room) s += ' ' + (room > 0 ? t('pt_err_room', {room: fmt(room)}) : t('pt_loan_blocked'));
    return s;
  }
  if (code === 'loan_limit') return room != null ? t('err_loan_limit', {room: fmt(room)}) : t('fm_err_loan_plain');
  if (code === 'in_debt') return t(ctx === 'buy' ? 'fm_err_debt_buy' : 'fm_err_debt_rematch');
  const k = {closed: 'err_closed', locked: ctx === 'buy' ? 'fm_err_locked' : 'fm_err_locked_round', no_duel: 'err_no_duel',
    owned: 'err_owned', not_owned: 'err_not_owned', unknown: 'fm_err_unknown'}[code];
  return k ? t(k) : t('pt_err_try');
}
function shake(el) {
  if (lvl() !== 'full' || !el) return;
  el.animate([{transform: 'none'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'none'}], {duration: D().shake, easing: EC().out});
}

// ---------------------------------------------------------------- 名人堂抽屉（E.10；分镜 §6）
function ensureDrawer() {
  if (F.dw) return F.dw;
  const dw = h('div', 'fm-dw'); dw.hidden = true;
  dw.innerHTML = '<div class="fm-scrim"></div><aside class="fm-panel" role="dialog" aria-modal="true" aria-labelledby="fm-dw-h"><svg class="fm-edge" aria-hidden="true" preserveAspectRatio="none"><line x1="2" y1="0" x2="2" y2="100%"/></svg>'
    + '<div class="fm-hd"><div class="fm-hdt"><h3 id="fm-dw-h"></h3><span class="fm-hsub"></span></div><button type="button" class="btn ghost fm-x"></button></div><div class="fm-bd"></div></aside>';
  document.body.append(dw);
  dw.querySelector('.fm-scrim').onclick = () => closeDrawer();
  dw.querySelector('.fm-x').onclick = () => closeDrawer();
  F.dw = dw;
  return dw;
}
function openDrawer(seg, opener) {
  const dw = ensureDrawer(), panel = dw.querySelector('.fm-panel'), was = !dw.hidden;
  F.opener = opener || document.activeElement; if (seg) F.seg = seg;
  F.stayOwned.clear(); F.condOpen.clear();
  if (was && !dw.classList.contains('on')) [panel, dw.querySelector('.fm-scrim')].forEach(e => e && e.getAnimations().forEach(a => a.cancel()));   // 收起途中又打开：直接回到打开状态
  dw.hidden = false; dw.classList.add('on'); F.under = false; dw.classList.remove('under');
  renderDrawer();
  if (!was) {
    const lv = lvl(), d = D(), ec = EC();
    if (lv === 'full') {
      panel.animate([{transform: 'translateX(100%)'}, {transform: 'none'}], {duration: d.slow, easing: ec.drawer});
      dw.querySelector('.fm-scrim').animate([{opacity: 0}, {opacity: 1}], {duration: d.base, easing: ec.out});
      dw.querySelector('.fm-edge').animate([{clipPath: 'inset(0 -4px 100% -4px)'}, {clipPath: 'inset(0 -4px 100% -4px)', offset: 100 / (100 + d.edge), easing: ec.sew}, {clipPath: 'inset(0 -4px 0 -4px)'}], {duration: 100 + d.edge, easing: 'linear'});
    } else if (lv === 'lite') [panel, dw.querySelector('.fm-scrim')].forEach(e => e.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'}));
  }
  load();
  const first = dw.querySelector('.fm-seg [aria-selected=true]') || dw.querySelector('.fm-x');
  first.focus({preventScroll: true});
  // 进门即消：入口线结上的数字清零（a）；卡片上的线结不动，等各自在视口里停够 --d-seen 才算看过（watchNew）
  if (F.seen) { unread().forEach(c => F.seen.a.add(newKey(c))); seenSave(); renderEntry(); }
}
function closeDrawer() {
  const dw = F.dw; if (!dw || dw.hidden || !dw.classList.contains('on')) return false;
  const panel = dw.querySelector('.fm-panel'), lv = lvl(), d = D();
  dw.classList.remove('on');
  F.sess.clear(); if (F.rdIO) F.rdIO.disconnect();       // 离开抽屉才拿掉看过的线结（下次打开不再显示）
  // 收起动画用 fill:forwards 停在末帧，等共享时钟走完再藏起并取消（取消后不会残留到下一次打开）
  const done = () => { if (!dw.classList.contains('on')) { dw.hidden = true; if (F.swIO) F.swIO.disconnect(); [panel, dw.querySelector('.fm-scrim')].forEach(e => e && e.getAnimations().forEach(a => a.cancel())); } };
  if (lv === 'full') { panel.animate([{transform: 'none'}, {transform: 'translateX(100%)'}], {duration: d.base, easing: EC().exit, fill: 'forwards'}); MO.wait(d.base).then(done); dw.querySelector('.fm-scrim').animate([{opacity: 1}, {opacity: 0}], {duration: d.base, easing: 'linear'}); }
  else if (lv === 'lite') { panel.animate([{opacity: 1}, {opacity: 0}], {duration: d.lite, easing: 'linear', fill: 'forwards'}); MO.wait(d.lite).then(done); }
  else done();
  let op = F.opener; if (!op || !op.isConnected) op = ensureEntry();
  if (op) op.focus({preventScroll: true});
  return true;
}
function segOf(c) { return c.owned ? 'owned' : c.unlocked ? 'buy' : 'locked'; }
function renderDrawer() {
  const dw = ensureDrawer(), bd = dw.querySelector('.fm-bd'), v = F.view;
  dw.querySelector('#fm-dw-h').textContent = t('fame_shop_title');
  dw.querySelector('.fm-hsub').textContent = t('fm_entry_sub');
  const x = dw.querySelector('.fm-x'); x.textContent = '✕'; x.setAttribute('aria-label', t('pt_drawer_close')); x.title = t('pt_drawer_close');
  const keepFocus = document.activeElement && bd.contains(document.activeElement) ? focusSel(document.activeElement) : null, top = bd.scrollTop;
  if (!v) {
    if (F.err) { const e = h('div', 'fm-empty'); e.append(h('p', 'bad', t('fm_load_err'))); const b = h('button', 'btn', t('pt_retry')); b.type = 'button'; b.onclick = () => { F.err = ''; renderDrawer(); load(); }; e.append(b); bd.replaceChildren(e); }
    else bd.replaceChildren(skeleton());
    return;
  }
  const out = [];
  // 欠款布条（--warn）：有欠款时不能买（E.6b），给"去还款"
  if (v.blocked === 'debt') {
    const s = h('div', 'fm-debt'); s.setAttribute('role', 'note');
    s.append(h('span', null, t('fm_debt_strip')));
    const b = h('button', 'btn sm', t('fm_go_repay')); b.type = 'button'; b.onclick = () => { closeDrawer(); if (PARTYUI.openDrawer) PARTYUI.openDrawer('ledger', null, document.querySelector('#pt-cap')); };
    s.append(b); out.push(s);
  }
  // 我的称号：装备中的那条带 --gwen 平针框 + 左端蝴蝶结；其余是我的（蝴蝶结），点一下装备
  const mine = v.catalog.filter(c => c.owned), sec = h('section', 'fm-mine'); sec.setAttribute('aria-labelledby', 'fm-mine-h');
  const mh = h('h4', null, t('fm_mine')); mh.id = 'fm-mine-h'; sec.append(mh);
  const st = v.status;
  if (!mine.length) sec.append(h('p', 'fm-sub', t('fm_mine_none')));
  else {
    const row = h('div', 'fm-mrow'); row.setAttribute('role', 'list');
    // 太多时只摆装备中的 + 前 7 个，其余收起（"还有 N 个"展开）；装备中的永远排第一
    const ord = sortCards(mine, v), CAP = 8;          // 新 → 装备中 → 其余（visual-language §4.3）
    const shown = F.mineAll || ord.length <= CAP ? ord : ord.slice(0, CAP - 1);
    shown.forEach(c => {
      const eq = c.id === v.equipped, state = eq && st && st.title === c.id ? st.state : 'active';
      const b = h('button', 'fm-mb' + (eq ? ' on' : '')); b.type = 'button'; b.dataset.id = c.id;
      b.setAttribute('aria-pressed', String(eq));
      b.append(ribbon(c.id, {mine: true, state: eq ? state : 'active', frame: eq}));
      if (!eq) b.querySelector('.fm-frame')?.remove();
      b.setAttribute('aria-label', nameOf(c.id) + '，' + (eq ? t('fm_equipped') : t('fame_equip_btn')));
      b.onclick = () => equip(eq ? '' : c.id, b);
      b.title = eq ? t('fm_unequip_tip') : t('fame_equip_btn');
      const li = h('span', 'fm-mli'); li.setAttribute('role', 'listitem'); li.append(b, srcLine(c));
      if (showsNew(c)) { F.sess.add(newKey(c)); li.dataset.new = newKey(c); b.append(knot()); b.setAttribute('aria-label', b.getAttribute('aria-label') + '，' + t('fm_new')); }
      row.append(li);
    });
    if (ord.length > CAP) {
      const mb = h('button', 'fm-more', F.mineAll ? t('fm_conds_less') : t('fm_mine_more', {n: ord.length - shown.length})); mb.type = 'button';
      mb.setAttribute('aria-expanded', String(!!F.mineAll));
      mb.onclick = () => { F.mineAll = !F.mineAll; renderDrawer(); const nb = F.dw.querySelector('.fm-mrow + .fm-more, .fm-mrow .fm-more'); if (nb) nb.focus({preventScroll: true}); };
      row.append(mb);
    }
    sec.append(row);
    if (st && st.title && st.state) {
      const nm = nameOf(st.title), hn = st.holder ? st.holder.name : '';
      sec.append(h('p', 'fm-status', st.state === 'lost' ? t('fm_status_lost', {t: nm, n: hn || '—'}) : st.state === 'challenging' ? t('fm_status_challenging', {t: nm}) : t('fm_status_contested', {t: nm})));
    }
  }
  out.push(sec);
  // 分段：可购买 | 未解锁 | 已拥有（滑动布片）
  const segs = {buy: [], locked: [], owned: []};
  v.catalog.forEach(c => { const s = F.stayOwned.has(c.id) ? 'buy' : segOf(c); segs[s].push(c); });
  const sg = h('div', 'fm-seg'); sg.setAttribute('role', 'tablist'); sg.setAttribute('aria-label', t('fame_shop_title'));
  const pill = h('i', 'fm-pill'); sg.append(pill);
  ['buy', 'locked', 'owned'].forEach(k => {
    const b = h('button', null); b.type = 'button'; b.setAttribute('role', 'tab'); b.id = 'fm-tab-' + k; b.setAttribute('aria-controls', 'fm-grid');
    b.setAttribute('aria-selected', String(F.seg === k)); b.tabIndex = F.seg === k ? 0 : -1; b.dataset.seg = k;
    b.append(h('span', null, t({buy: 'fm_seg_buy', locked: 'fm_seg_locked', owned: 'fm_seg_owned'}[k])), h('small', null, fmt(segs[k].length)));
    b.onclick = () => setSeg(k);
    b.onkeydown = e => { const ks = ['buy', 'locked', 'owned'], i = ks.indexOf(k); if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); const n = ks[(i + (e.key === 'ArrowRight' ? 1 : 2)) % 3]; setSeg(n); sg.querySelector(`[data-seg=${n}]`).focus(); } };
    sg.append(b);
  });
  out.push(sg);
  const grid = h('div', 'fm-grid'); grid.id = 'fm-grid'; grid.setAttribute('role', 'tabpanel'); grid.setAttribute('aria-labelledby', 'fm-tab-' + F.seg);
  const list = segs[F.seg];
  if (!list.length) grid.append(emptyState(F.seg, segs));
  else {
    // 新的放在本段最上面一组（跨档位；visual-language §4.3"新"排第一），其余按档分组、组内再排序
    const fresh = list.filter(showsNew);
    if (fresh.length) {
      const g = h('section', 'fm-tier t-new'); const hd = h('h5', null, t('fm_new') + ' · ' + fmt(fresh.length)); g.append(hd);
      const cards = h('div', 'fm-cards'); sortCards(fresh, v).forEach(c => cards.append(card(c, v))); g.append(cards); grid.append(g);
    }
    TIERS.forEach(tr => {
    const xs = list.filter(c => c.rarity === tr && !fresh.includes(c)); if (!xs.length) return;
    const g = h('section', 'fm-tier t-' + tr); g.append(h('h5', null, t('rar_' + tr) + ' · ' + fmt(xs.length)));
    const cards = h('div', 'fm-cards'); sortCards(xs, v).forEach(c => cards.append(card(c, v))); g.append(cards); grid.append(g);
  });
  }
  out.push(grid);
  bd.replaceChildren(...out);
  bd.scrollTop = top;
  placePill(sg, false);
  segKnots(sg);
  fit(bd);
  watchSwatches(bd);
  watchNew(bd);
  if (keepFocus) { const e = bd.querySelector(keepFocus); if (e) e.focus({preventScroll: true}); }
}
function focusSel(el) {
  const c = el.closest('[data-id]'); const s = el.dataset.seg ? `[data-seg=${el.dataset.seg}]` : el.classList.contains('fm-x') ? '.fm-x' : null;
  if (s) return s; if (c) return `[data-id="${CSS.escape(c.dataset.id)}"] ${el.tagName.toLowerCase()}${el.className ? '.' + [...el.classList].join('.') : ''}`; return null;
}
function skeleton() {
  const s = h('div', 'fm-skel'); s.setAttribute('aria-busy', 'true'); s.setAttribute('aria-label', t('pt_loading'));
  for (let i = 0; i < 4; i++) s.append(h('div', 'fm-sk'));
  return s;
}
function placePill(sg, anim) {
  const on = sg.querySelector('[aria-selected=true]'), pill = sg.querySelector('.fm-pill'); if (!on || !pill) return;
  const x = on.offsetLeft, w = on.offsetWidth, prev = pill._x;
  pill.style.width = w + 'px'; pill.style.transform = `translateX(${x}px)`; pill._x = x;
  if (anim && prev != null && prev !== x && lvl() === 'full') pill.animate([{transform: `translateX(${prev}px)`}, {transform: `translateX(${x}px)`}], {duration: D().base, easing: EC().inOut});
}
function setSeg(k) {
  if (F.seg === k) return;
  const sg = F.dw.querySelector('.fm-seg'), prevX = sg && sg.querySelector('.fm-pill')._x;
  F.seg = k; F.stayOwned.clear(); F.condOpen.clear();
  renderDrawer();
  const sg2 = F.dw.querySelector('.fm-seg'), pill = sg2.querySelector('.fm-pill');
  if (prevX != null) { pill._x = prevX; placePill(sg2, true); }
  const grid = F.dw.querySelector('.fm-grid');
  if (lvl() === 'full') grid.animate([{opacity: 0}, {opacity: 1}], {duration: D().fold, easing: 'linear'});
  F.dw.querySelector('.fm-bd').scrollTop = 0;
}
function emptyState(seg, segs) {
  const e = h('div', 'fm-empty');
  const ill = sv('svg', {viewBox: '0 0 120 44', class: 'fm-ill', 'aria-hidden': 'true'});
  // 样板纸上的一条粉笔缎带（"尚未拥有"）
  sv('path', {d: 'M8 12H96L88 22 96 32H8Z', class: 'ch'}, ill); sv('path', {d: 'M14 22H70', class: 'ch2'}, ill);
  e.append(ill);
  if (seg === 'buy') {
    const bal = F.view.balance || 0, cand = segs.buy.length ? null : F.view.catalog.filter(c => c.unlocked && !c.owned).sort((a, b) => a.price - b.price)[0];
    const near = F.view.catalog.filter(c => c.unlocked && !c.owned && c.price > bal).sort((a, b) => a.price - b.price)[0] || cand;
    if (near) e.append(h('p', null, t('fm_empty_buy', {t: nameOf(near.id), x: fmt(near.price - bal)})));
    else if (F.view.catalog.every(c => c.owned || !c.unlocked) && F.view.catalog.some(c => c.owned)) e.append(h('p', null, t('fm_empty_buy_all')));
    else e.append(h('p', null, t('fm_empty_buy_none')));
    const b = h('button', 'btn', t('fm_how_earn')); b.type = 'button';
    b.onclick = () => { closeDrawer(); const er = document.querySelector('#pt .pt-earn'); if (er) { er.scrollIntoView({block: 'nearest', behavior: lvl() === 'full' ? 'smooth' : 'auto'}); const f = er.querySelector('button,[tabindex]'); if (f) f.focus({preventScroll: true}); } };
    e.append(b);
  } else if (seg === 'owned') {
    e.append(h('p', null, t('fm_empty_owned')));
    const b = h('button', 'btn', t('fm_go_buy')); b.type = 'button'; b.onclick = () => { setSeg('buy'); F.dw.querySelector('[data-seg=buy]').focus(); }; e.append(b);
  } else e.append(h('p', null, t('fm_empty_locked')));
  return e;
}
function card(c, v) {
  const s = segOf(c), owned = c.owned, eq = c.id === v.equipped, bal = v.balance || 0;
  const el = h('article', 'fm-card s-' + s + ' t-' + c.rarity); el.dataset.id = c.id;
  el.setAttribute('aria-label', nameOf(c.id) + '，' + t('rar_' + c.rarity));
  // 布样：已解锁 / 已拥有 = 这个称号横幅的静态标志样式（同一套 TFX，悬停预演一次）；未解锁 = 样板纸上的粉笔缎带
  const sw = h('div', 'fm-sw' + (s === 'locked' ? ' paper' : '')); sw.dataset.tfx = s === 'locked' ? '' : c.id;
  const rb = ribbon(c.id, {mine: owned, chalk: s === 'locked', state: 'active'});
  if (owned && !eq) rb.querySelector('.fm-frame')?.remove();
  const rw = h('div', 'fm-swr'); rw.append(rb); sw.append(rw);
  if (showsNew(c)) { F.sess.add(newKey(c)); el.dataset.new = newKey(c); sw.append(knot()); el.setAttribute('aria-label', el.getAttribute('aria-label') + '，' + t('fm_new')); }
  if (s !== 'locked') {                          // 布样 = 预览按钮：点一下在整个窗口上演一次这个称号的外框（不装备）
    sw.classList.add('pv'); sw.tabIndex = 0; sw.setAttribute('role', 'button'); sw.setAttribute('aria-label', t('fm_preview', {t: nameOf(c.id)})); sw.title = t('fm_preview', {t: nameOf(c.id)});
    sw.onclick = () => preview(c.id, sw); sw.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); preview(c.id, sw); } };
  }
  el.append(sw);
  el.append(h('h5', 'fm-nm', nameOf(c.id)));      // 卡片标题 = 称号名（缎带上的字太小，不能只靠它认）
  if (s === 'locked') {
    const req = c.req || [], ul = h('ul', 'fm-req'), open = F.condOpen.has(c.id) || req.length <= 3;
    const hd = h('p', 'fm-reqh', t('fm_conds')); el.append(hd);
    req.forEach((r, i) => { if (!open && i >= 3) return; ul.append(reqRow(r)); });
    el.append(ul);
    if (req.length > 3) {
      const b = h('button', 'fm-more', open ? t('fm_conds_less') : t('fm_conds_more', {n: req.length - 3})); b.type = 'button'; b.setAttribute('aria-expanded', String(open));
      b.onclick = () => { if (open) F.condOpen.delete(c.id); else F.condOpen.add(c.id); renderDrawer(); const nb = F.dw.querySelector(`[data-id="${CSS.escape(c.id)}"] .fm-more`); if (nb) nb.focus({preventScroll: true}); };
      el.append(b);
    }
    const pr = h('div', 'fm-buy'); pr.append(price(c.price)); el.append(pr);
    return el;
  }
  el.append(srcLine(c));
  const row = h('div', 'fm-buy'); row.append(price(c.price, owned));
  if (owned) {
    const b = h('button', 'btn' + (eq ? '' : ' fill'), eq ? t('fm_equipped') : t('fm_owned_equip')); b.type = 'button';
    if (eq) { b.classList.add('on'); b.setAttribute('aria-pressed', 'true'); b.title = t('fm_unequip_tip'); b.onclick = () => equip('', b); }
    else b.onclick = () => equip(c.id, b);
    row.append(b);
  } else {
    const short = Math.max(0, c.price - bal), debt = v.blocked === 'debt';
    const b = h('button', 'btn fill', t('fm_buy')); b.type = 'button';
    if (debt || short > 0) { b.disabled = true; b.title = debt ? t('fm_debt_block') : t('fm_short', {x: fmt(short)}); row.append(h('span', 'fm-why', debt ? t('fm_debt_block') : t('fm_short', {x: fmt(short)}))); }
    b.onclick = () => confirmBuy(c, b);
    row.append(b);
  }
  el.append(row);
  return el;
}
function price(p, owned) {
  const s = h('span', 'fm-price' + (owned ? ' paid' : '')); if (W.COIN) s.append(COIN.el(14)); s.append(h('b', null, fmt(p))); return s;
}
// 条件行（A.4 #12 req 的六种形状）：family / ach 可点开针织成就详情；hidden 不泄露；进度 = 缝线（已完成 --gwen 实线、未完成虚线、针头停在当前位置）
// 进度数字：五位以上用紧凑写法（497万 / 4.97M），一行放得下
const big = n => (n >= 100000 ? new Intl.NumberFormat(zh() ? 'zh-CN' : 'en', {notation: 'compact', maximumFractionDigits: n >= 1e6 ? 2 : 1}).format(n) : fmt(n));
function reqRow(r) {
  const li = h('li', 'fm-rq' + (r.got ? ' got' : ''));
  const name = (zh() ? r.zh : r.en) || r.en || r.zh || '';
  const lab = r.kind === 'hidden' ? t('fm_req_hidden') : name;
  const inner = (r.kind === 'family' || r.kind === 'ach') && r.id ? h('button', 'fm-rqb') : h('span', 'fm-rqb');
  if (inner.tagName === 'BUTTON') { inner.type = 'button'; inner.onclick = () => openAch(r.id, inner); inner.title = t('fm_req_open'); }
  // 已满足 = 两针勾（--gwen）；未满足 = 粉笔空针眼
  const tk = sv('svg', {viewBox: '0 0 14 14', class: 'fm-tk' + (r.got ? ' on' : ''), 'aria-hidden': 'true'});
  if (r.got) { sv('path', {d: 'M2.5 7.5 5.5 10.5', class: 's1'}, tk); sv('path', {d: 'M5.5 10.5 11.5 3.5', class: 's2'}, tk); } else sv('circle', {cx: 7, cy: 7, r: 4.2, class: 'eye'}, tk);
  inner.append(tk, h('span', 'nm', lab));
  const need = num(r.need) || 1, have = Math.min(need, num(r.have) || 0);
  if (need > 1) {
    const pr = h('span', 'pg'); const w = 56, k = have / need, x = 2 + (w - 12) * k;
    const s = sv('svg', {viewBox: `0 0 ${w} 8`, width: w, height: 8, class: 'fm-seamp', 'aria-hidden': 'true'}, pr);
    sv('line', {x1: 2, y1: 4, x2: w - 2, y2: 4, class: 'todo'}, s); sv('line', {x1: 2, y1: 4, x2: x.toFixed(1), y2: 4, class: 'done'}, s);
    if (W.RECAP && !r.got) RECAP.needleHead(s, x, 4, .7);
    pr.append(h('small', null, big(have) + ' / ' + big(need)));
    inner.append(pr);
  }
  li.append(inner);
  li.setAttribute('aria-label', lab + '，' + (r.got ? t('fm_req_done') : need > 1 ? big(have) + ' / ' + big(need) : t('fm_req_todo')));
  return li;
}
// 点条件行 → 针织成就详情叠在上面（最多两层）：抽屉先收到下面（不可见、不可聚焦），针织成就关掉后回来，焦点回到被点的条件行（T24）
function openAch(id, btn) {
  if (!W.SW) return;
  F.under = true; F.dw.classList.add('under'); F.underFrom = btn;
  SW.openAch(id);
}
document.addEventListener('sw:change', e => {
  if (e.detail && e.detail.open === false && F.under && F.dw) {
    F.under = false; F.dw.classList.remove('under');
    const b = F.underFrom; F.underFrom = null; if (b && b.isConnected) b.focus({preventScroll: true});
  }
});
// 布样：进入视口才建（104 张卡不一次性建 SVG）；悬停预演一次（同横幅的规则）
function watchSwatches(root) {
  if (!W.TFX) return;
  const go = el => { if (el._tfx || !el.dataset.tfx) return; TFX.mount(el, el.dataset.tfx, {swatch: true}); TFX.bindHover(el); };
  if (!W.IntersectionObserver) { root.querySelectorAll('.fm-sw[data-tfx]').forEach(go); return; }
  if (F.swIO) F.swIO.disconnect();
  F.swIO = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { go(e.target); F.swIO.unobserve(e.target); } }), {root: root, rootMargin: '120px 0px'});
  root.querySelectorAll('.fm-sw[data-tfx]').forEach(el => { if (el.dataset.tfx) F.swIO.observe(el); });
}

// ---------------------------------------------------------------- 购买 / 装备
function dialog(o) {
  const m = h('div', 'modal fm-dlg'), box = h('div', 'box'); m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-labelledby', 'fm-dlg-h');
  const hd = h('div', 'hd'), tt = h('b', null, o.title); tt.id = 'fm-dlg-h'; hd.append(tt);
  const bd = h('div', 'bd'); if (o.body) bd.append(o.body); bd.append(h('p', 'fm-dlgp', o.text));
  const ft = h('div', 'ft'), no = h('button', 'btn ghost', t('cancel')), go = h('button', 'btn fill', o.go);
  no.type = go.type = 'button'; ft.append(no, go); box.append(hd, bd, ft); m.append(box); document.body.append(m);
  const lv = lvl(), d = D();
  const close = ok => {
    if (F.dlg !== st) return; F.dlg = null;
    const fin = () => m.remove();
    if (lv === 'full') { box.animate([{opacity: 1, transform: 'none'}, {opacity: 0, transform: 'scale(.97)'}], {duration: d.base, easing: EC().exit, fill: 'forwards'}); m.animate([{opacity: 1}, {opacity: 0}], {duration: d.base, easing: 'linear', fill: 'forwards'}); MO.wait(d.base).then(fin); }
    else fin();
    if (o.opener && o.opener.isConnected) o.opener.focus({preventScroll: true});
    if (ok) o.onOk();
  };
  no.onclick = () => close(false); go.onclick = () => close(true);
  m.addEventListener('click', e => { if (e.target === m) close(false); });
  const st = {el: m, close}; F.dlg = st;
  m.classList.add('on');
  if (lv === 'full') { m.animate([{opacity: 0}, {opacity: 1}], {duration: d.base, easing: 'linear'}); box.animate([{opacity: 0, transform: 'scale(.97)', easing: EC().out}, {opacity: 1, transform: 'none'}], {duration: d.base, delay: d.stagger, easing: 'linear', fill: 'backwards'}); }
  else if (lv === 'lite') m.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'});
  no.focus({preventScroll: true});              // 默认焦点在"取消"（SKILL §5.4）
  return st;
}
function confirmBuy(c, btn) {
  if (F.dlg || btn.disabled) return;          // 防重入：同一帧连点两下只开一个确认框（gate U6 非阻断 3）
  const bal = F.view.balance || 0, prev = h('div', 'fm-dlgrb'); prev.append(ribbon(c.id, {mine: false, state: 'active'}));
  dialog({title: t('fm_confirm_title'), body: prev, text: t('fm_confirm_q', {p: fmt(c.price), t: nameOf(c.id), b: fmt(bal - c.price)}), go: t('fm_confirm_go', {p: fmt(c.price)}), opener: btn,
    onOk: () => buy(c, btn)});
  fit(document.querySelector('.fm-dlg'));
}
async function buy(c, btn) {
  btn.disabled = true; btn.setAttribute('aria-busy', 'true');
  const cardEl = btn.closest('.fm-card');
  try {
    const r = await api('fame_buy', {id: c.id});
    const cap = document.querySelector('#pt-cap .coin-cap');
    const flyFrom = cap && cap.querySelector('.coin-svg'), flyTo = cardEl && cardEl.querySelector('.fm-price');
    if (cap && W.COIN) { if (PARTYUI.expectSpend) PARTYUI.expectSpend(c.price); COIN.spend(cap, c.price); }
    // 线迁移（plan C.7"购买名人堂称号"）：花币之后一枚 28px 币从顶栏胶囊沿弧线飞向商品卡，落点卡片缝一圈（我的 = --gwen）
    F.stayOwned.add(c.id);                     // 卡片原地保留，价格位换成"已拥有 · 装备"（T20）；离开这个分段才归档到"已拥有"
    setView(r.view); renderDrawer();
    const nc = F.dw.querySelector(`.fm-card[data-id="${CSS.escape(c.id)}"]`);
    if (lvl() === 'full' && flyFrom && nc) {
      COIN.fly(flyFrom, nc.querySelector('.fm-price') || nc, {size: 28}).then(() => sewRing(nc, {dur: D().ringSm, color: 'var(--gwen)'}));
      const eqb = nc.querySelector('.fm-buy .btn'); if (eqb) eqb.animate([{opacity: 0}, {opacity: 0, offset: .6}, {opacity: 1}], {duration: D().flight + D().ringSm, easing: 'linear'});
    }
    const eqb = nc && nc.querySelector('.fm-buy .btn'); if (eqb) eqb.focus({preventScroll: true});
    if (W.toast) toast(t('fm_bought', {t: nameOf(c.id)}), false, {label: t('fm_view'), run: () => viewOwned(c.id)});   // PM 裁定 4："查看 →"
  } catch (e) {
    btn.disabled = false; btn.removeAttribute('aria-busy');
    const code = e && e.code;
    if (code && code !== 'insufficient' && code !== 'in_debt') load();
    shake(btn);
    if (W.toast) toast(errText(code, e && e.extra, 'buy'), true);
  }
}
// "查看 →"：打开（或切到）"已拥有"分段，滚到并聚焦这张卡
function viewOwned(id) {
  if (!F.dw || F.dw.hidden || !F.dw.classList.contains('on')) openDrawer('owned', ensureEntry()); else setSeg('owned');
  const c = F.dw.querySelector(`.fm-card[data-id="${CSS.escape(id)}"]`); if (!c) return;
  c.scrollIntoView({block: 'nearest'}); const b = c.querySelector('.fm-buy .btn') || c; if (b.tabIndex < 0 && b === c) c.tabIndex = -1; b.focus({preventScroll: true});
}
async function equip(id, btn) {
  const prevEq = F.view && F.view.equipped;
  if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
  try {
    const r = await api('fame_equip', {id});
    setView(r.view); F.pendingEquip = id;
    // 抽屉：原来装备的那条框拆线（--d-base）→ 被点的缎带缝一圈（#3 --d-ring-sm）+ 雾环套在它左端的蝴蝶结上（"生效"）
    const oldF = prevEq && F.dw && F.dw.querySelector(`.fm-mb[data-id="${CSS.escape(prevEq)}"] .fm-frame`);
    if (oldF && lvl() === 'full') { const ghost = oldF.cloneNode(true), r0 = oldF.getBoundingClientRect(); ghost.style.cssText = `position:fixed;left:${r0.left}px;top:${r0.top}px;z-index:85;pointer-events:none`; ghost.classList.add('fm-ghost'); document.body.append(ghost);
      ghost.animate([{opacity: 1}, {opacity: 0}], {duration: D().base, easing: EC().out, fill: 'forwards'}); MO.wait(D().base).then(() => ghost.remove()); }
    renderDrawer();
    const nb = id && F.dw.querySelector(`.fm-mb[data-id="${CSS.escape(id)}"]`);
    if (nb) {
      nb.focus({preventScroll: true});
      const fr = nb.querySelector('.fm-frame'), lv = lvl();
      if (fr && lv === 'full') {
        const rc = fr.querySelector('rect'), L = rc ? rc.getTotalLength() : 0;
        if (rc && L) { rc.style.strokeDasharray = `${L} ${L}`; rc.style.strokeDashoffset = L;
          MO.wait(D().base).then(() => MO.tween(D().ringSm, k => { rc.style.strokeDashoffset = (L * (1 - k)).toFixed(1); }, MO.E.sew)).then(() => { rc.style.strokeDasharray = ''; rc.style.strokeDashoffset = ''; const bw = nb.querySelector('.rc-bow'); if (bw) MO.mistRing(bw); }); }
      } else if (fr && lv === 'lite') fr.animate([{opacity: 0}, {opacity: 1}], {duration: D().lite, easing: 'linear'});
    } else { const f = F.dw && F.dw.querySelector('.fm-seg [aria-selected=true]'); if (f && btn && !btn.isConnected) f.focus({preventScroll: true}); }
    if (W.toast) toast(id ? t('fm_equipped_toast', {t: nameOf(id)}) : t('fm_unequipped'));
    // 称号外框（0-d）：装备那一刻在整个窗口上演一次，然后收成常驻滚边；卸下 = 拿掉滚边
    if (W.TFRAME) { if (id && cat(id)) TFRAME.show(id, {name: nameOf(id), info: plateInfo(cat(id)), rest: id, trigger: 'equip', say: t('tf_say_equip', {t: nameOf(id)})}); else TFRAME.rest(''); }
    PARTYUI.load();                              // 成员卡上的缎带 / 横幅随后更新；我的那张从缎带端播一次"装备"特效
  } catch (e) {
    if (btn && btn.isConnected) { btn.disabled = false; btn.removeAttribute('aria-busy'); shake(btn); }
    if (W.toast) toast(errText(e && e.code, e && e.extra, 'equip'), true);
  }
}
function confirmBorrow(need, opener, go) {
  dialog({title: t('pt_loan_title'), text: t('loan_borrow_q', {need: fmt(need)}), go: t('fm_borrow_go', {need: fmt(need)}), opener, onOk: go});
}

// ---------------------------------------------------------------- 键盘：焦点陷阱让位给更高的弹窗（设置 / 针织成就 / 组排页抽屉）
const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),[tabindex]:not([tabindex="-1"])';
function higher() {
  if (W.SW && SW.isOpen && SW.isOpen()) return true;
  const ms = [...document.querySelectorAll('.modal.on')].filter(m => !(F.dlg && m === F.dlg.el));
  return ms.length > 0 || !!document.querySelector('.pt-dw.on, .pt-dlg');
}
function layer() { if (F.dlg) return F.dlg.el; if (!F.dw || F.dw.hidden || !F.dw.classList.contains('on') || F.under || higher()) return null; return F.dw.querySelector('.fm-panel'); }
document.addEventListener('keydown', e => {
  const L = layer(); if (!L) return;
  if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); if (F.dlg) F.dlg.close(false); else closeDrawer(); return; }
  if (e.key === 'Tab' && !e.ctrlKey && !e.metaKey && !e.altKey) {
    const list = [...L.querySelectorAll(FOCUSABLE)].filter(x => x.getClientRects().length && !x.closest('[hidden],[inert]'));
    if (!list.length) { e.preventDefault(); return; }
    const i = list.indexOf(document.activeElement), last = list.length - 1;
    if (i < 0 || (e.shiftKey && i === 0) || (!e.shiftKey && i === last)) { e.preventDefault(); (e.shiftKey ? list[last] : list[0]).focus(); }
  }
}, true);
document.addEventListener('focusin', e => {
  const L = layer(); if (!L || L.contains(e.target)) return;
  const list = [...L.querySelectorAll(FOCUSABLE)].filter(x => x.getClientRects().length); if (list.length) list[0].focus({preventScroll: true});
});

// ---------------------------------------------------------------- 接线
document.addEventListener('nav:change', e => { if (!e.detail) return; if (e.detail.page === 'party') { load(); MO.wait(0).then(replay); } else leave(); });
document.addEventListener('i18n:applied', () => { renderEntry(); if (F.dw && !F.dw.hidden) renderDrawer(); if (!F.view && !F.loading) load(); });
if (W.PARTYUI) PARTYUI.onMembers = onMembers;

const css = document.createElement('style');
css.textContent = `
/* ---- 入口（组排页头右侧，蝴蝶结 = 属于你的称号） ---- */
#pt .pt-head{align-items:center}
.fm-entry{position:relative;margin-left:auto;display:inline-flex;align-items:center;gap:8px;padding:6px 12px 6px 8px;border-radius:var(--r-md);background:var(--surface-1);
  box-shadow:inset 0 0 0 1px var(--line-strong);color:var(--text);text-align:left;transition:box-shadow var(--d-fast) var(--ease-out),background var(--d-fast) var(--ease-out)}
.fm-entry .fm-ebow{display:grid;place-items:center;width:24px;height:22px}
.fm-etx{display:flex;flex-direction:column;gap:2px}
.fm-etx b{font:600 14px/1.2 var(--sans)}
:lang(en) .fm-etx b{letter-spacing:.02em}
.fm-etx small{font-size:11px;line-height:1.2;color:var(--muted)}
@media (hover:hover) and (pointer:fine){.fm-entry:hover{box-shadow:inset 0 0 0 1px var(--gwen-hi);background:var(--surface-2)}}
.fm-entry:active{transform:scale(.97)}
.fm-entry:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fm-knot{position:absolute;right:-6px;top:-6px;display:inline-flex;align-items:center;gap:2px;height:16px;padding:0 5px 0 2px;border-radius:8px;background:var(--surface-3);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--stitch-pink) 50%,transparent)}
.fm-knot svg{width:12px;height:12px;overflow:visible}.fm-knot .kn,.fm-new .kn{fill:var(--stitch-pink)}.fm-knot .tl,.fm-new .tl{stroke:var(--stitch-pink);stroke-width:1.2;fill:none;stroke-linecap:round}
.fm-knot b{font:700 11px/1 var(--sans);color:var(--stitch-pink);font-variant-numeric:tabular-nums}
/* ---- 成员卡：缎带在右栏顶上，默契行在它下面（分镜 §6a 横幅版式） ---- */
.pt-mem.fm-has .pt-mright{flex-direction:column;align-items:flex-end;gap:6px;flex:0 1 auto;min-width:0;max-width:46%}
/* 名字优先：名字那一行不截断（副行不参与最小宽度），缎带放不下就截缎带上的字（悬停 title 有全名） */
.pt-mem.fm-has .pt-mtx{min-width:min-content}
.pt-mem.fm-has .pt-msub{contain:inline-size}
.pt-mem.fm-has .pt-aff{white-space:nowrap}
.pt-mem.fm-has .pt-rb{order:-1;max-width:100%;display:flex;justify-content:flex-end}
/* 成员卡里状态布标（争夺中 / 挑战中）落在缎带下面，不和名字抢宽度 */
.pt-mem .pt-rb .fm-rb{flex-direction:column;align-items:flex-end;gap:5px}
/* 缎带上的字放不下：缎带换到名字下面一整行（右对齐），卡片长高一行，名字和缎带都完整 */
.pt-mem.fm-has.rb-wrap{flex-wrap:wrap;row-gap:4px}
.pt-mem.fm-has.rb-wrap .pt-mright{display:contents}
.pt-mem.fm-has.rb-wrap .pt-rb{order:9;flex:1 0 100%;max-width:100%;justify-content:flex-end}
.pt-mem.fm-has.rb-wrap .pt-aff{margin-left:auto}
.pt-mem.fm-has.rb-wrap .pt-mright > *{position:relative;z-index:2}
.pt-mem.tfx::before{z-index:3}
/* 默契行落在特效区里：垫一块 --surface-1 60% 的缝布标，字改 --text-2（≥ 4.5 : 1），--gwen 进度线 ≥ 3 : 1 */
.pt-mem.tfx .pt-aff{padding:2px 6px;border-radius:var(--r-sm);background:color-mix(in srgb,var(--surface-1-solid) 60%,transparent);color:var(--text-2)}
/* ---- 缎带（包一层：框 / 布标 / 删除线） ---- */
.fm-rb{position:relative;display:inline-flex;align-items:center;gap:6px;max-width:100%;min-width:0;vertical-align:middle}
.fm-rb .rc-rib{min-width:0;max-width:100%}
.fm-frame{position:absolute;pointer-events:none;overflow:visible}
.fm-frame rect{fill:none;stroke:var(--gwen);stroke-width:1.2;stroke-dasharray:3 2.4}
.fm-frame.chalk rect{stroke:var(--chalk);stroke-width:1.3;stroke-dasharray:.1 3;stroke-linecap:round}
.fm-tag{flex:none;font-size:11px;line-height:1;padding:3px 6px;border-radius:var(--r-sm);color:var(--muted);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--chalk) 70%,transparent);background:var(--surface-3)}
.fm-rb.s-lost .rc-rib .f{opacity:.62}
.fm-rb.s-lost .rc-rib .rc-bow{opacity:.62}
.fm-strike{position:absolute;left:6px;right:14px;top:calc((var(--rh) - 3px) / 2 - .5px);height:1.2px;background:var(--text-2);transform-origin:0 50%;z-index:2;pointer-events:none}
.fm-rb.mine .fm-strike{left:14px}
.fm-rb.chalk .rc-rib .f{background:transparent;box-shadow:none;color:var(--muted);background-image:none}
.fm-rb.chalk .rc-rib::before{background:transparent;box-shadow:none}
.fm-rb.chalk .rc-rib::after{display:none}
/* ---- 单挑卡（E.11；分镜 §5.2） ---- */
#pt-duels{display:flex;flex-direction:column;gap:12px;margin:0 0 16px}
#pt-duels[hidden]{display:none}
.fm-duel{position:relative;padding:12px 16px 16px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fm-dhd{display:flex;align-items:center;gap:8px}
.fm-dhd h4{font:600 16px/1.3 var(--sans);color:var(--text);min-width:0}
.fm-how{width:20px;height:20px;border-radius:50%;font-size:11px;color:var(--muted);box-shadow:inset 0 0 0 1px var(--line-strong);flex:none}
.fm-dtag{margin-left:auto;font-size:11px;line-height:1;padding:3px 6px;border-radius:var(--r-sm);color:var(--silver);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--silver) 55%,transparent)}
.fm-rule{margin:8px 0 0;font-size:13px;line-height:1.65;color:var(--text)}
.fm-vs{display:grid;grid-template-columns:minmax(0,1fr) minmax(64px,140px) minmax(0,1fr);align-items:center;gap:12px;margin-top:12px}
.fm-side{display:flex;align-items:center;gap:12px;min-width:0}
.fm-side:last-child{flex-direction:row-reverse;text-align:right}
.fm-side:last-child .fm-stx{align-items:flex-end}
.fm-stx{display:flex;flex-direction:column;gap:4px;min-width:0}
.fm-stx .nm{font:600 16px/1.2 var(--sans);color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fm-stx .nm.me{color:var(--gwen-hi)}
.fm-stx .sk{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.fm-stx .dl{font:600 13px/1 var(--sans);font-variant-numeric:tabular-nums}
.fm-stx .dl.up{color:var(--ok)}.fm-stx .dl.down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}.fm-stx .dl.zero{color:var(--muted)}
.fm-mid{position:relative;height:28px;display:grid;place-items:center}
.fm-line{position:absolute;left:0;right:0;top:7px;width:100%;height:14px}
.fm-line line{stroke:var(--silver);stroke-width:1.2;vector-effect:non-scaling-stroke}
.fm-nd{position:relative;display:grid;place-items:center;padding:0 2px}
.fm-pot{position:absolute;top:30px;left:50%;transform:translateX(-50%);display:inline-flex;align-items:center;gap:4px;font:600 12px/1 var(--sans);color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap}
.fm-pot.paid{color:var(--muted)}.fm-pot.paid .coin{opacity:.55}.fm-pot.paid small{font:500 11px/1 var(--sans);color:var(--muted)}
.fm-dmore{font-size:12px;color:var(--muted);margin:8px 0 0}
.fm-dft{margin-top:20px;display:flex;flex-direction:column;gap:6px}
.fm-lock,.fm-note{font-size:12px;color:var(--muted);margin:0;font-variant-numeric:tabular-nums}
.fm-res{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 12px;font-size:13px;color:var(--text);margin:0}
.fm-res b{font-weight:600}
.fm-sc{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.fm-btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:4px}
.fm-btns .btn,.fm-dw .btn,.fm-dlg .btn{--c:var(--gwen)}
.fm-merr{font-size:12px;color:color-mix(in srgb,var(--danger) 86%,var(--text));margin:0;min-height:0}
.fm-merr:empty{display:none}
.fm-seam{width:100%;height:8px;overflow:visible}
.fm-seam .ln{stroke:var(--silver);stroke-width:1.6;stroke-linecap:round;stroke-dasharray:6 4;vector-effect:non-scaling-stroke}
.fm-duel .fm-dlace{position:absolute;left:12px;right:12px;bottom:-5px;width:calc(100% - 24px)}
.fm-duel.s-void .fm-vs{opacity:.7}
/* ---- 抽屉（480px，translateX；左缘缝线；焦点陷阱让位给更高的弹窗） ---- */
.fm-dw{position:fixed;inset:0;z-index:80}
.fm-dw[hidden]{display:none}
.fm-dw.under{visibility:hidden}
.fm-dw [hidden]{display:none!important}
.fm-scrim{position:absolute;inset:0;background:color-mix(in srgb,var(--bg-deep) 60%,transparent)}
.fm-panel{position:absolute;right:0;top:0;bottom:0;width:min(480px,100vw);display:flex;flex-direction:column;background:var(--surface-3);box-shadow:-20px 0 48px rgba(0,0,0,.45)}
.fm-edge{position:absolute;left:0;top:0;width:4px;height:100%;overflow:visible}
.fm-edge line{stroke:var(--silver);stroke-width:1.2;stroke-dasharray:4 3}
.fm-hd{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 20px 12px;border-bottom:1px solid var(--line)}
.fm-hdt{display:flex;align-items:baseline;gap:12px;min-width:0}
.fm-hd h3{font:600 22px/1.3 var(--display);color:var(--text);white-space:nowrap}
:lang(en) .fm-hd h3{letter-spacing:.06em}
.fm-hsub{font-size:12px;color:var(--muted)}
.fm-bd{flex:1;overflow:auto;padding:16px 20px 24px;display:flex;flex-direction:column;gap:16px;overscroll-behavior:contain}
.fm-debt{display:flex;align-items:center;gap:12px;justify-content:space-between;padding:8px 12px;border-radius:var(--r-md);font-size:13px;line-height:1.5;color:var(--text);
  background:color-mix(in srgb,var(--warn) 12%,var(--surface-3));box-shadow:inset 3px 0 0 var(--warn)}
.fm-mine h4,.fm-tier h5,.fm-reqh{font:600 13px/1.3 var(--sans);color:var(--text-2);margin:0 0 8px}
.fm-mrow{display:flex;flex-direction:column;gap:6px;padding:4px 2px}
.fm-mli{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:12px;min-width:0}
.fm-mrow > .fm-more{align-self:flex-start}
.fm-mb{display:inline-flex;max-width:100%;padding:4px;border-radius:var(--r-sm)}
.fm-mb:active{transform:scale(.97)}
.fm-mb:focus-visible,.fm-card button:focus-visible,.fm-seg button:focus-visible,.fm-rqb:focus-visible,.fm-x:focus-visible,.fm-how:focus-visible,.fm-btns .btn:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
@media (hover:hover) and (pointer:fine){.fm-mb:not(.on):hover .rc-rib .f{box-shadow:inset 0 0 0 1px var(--gwen-hi)}}
.fm-status{font-size:12px;line-height:1.6;color:var(--muted);margin:8px 0 0}
.fm-sub{font-size:13px;color:var(--muted);margin:0}
.fm-seg{position:relative;display:grid;grid-template-columns:repeat(3,1fr);padding:3px;border-radius:var(--r-md);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fm-pill{position:absolute;left:0;top:3px;bottom:3px;border-radius:calc(var(--r-md) - 3px);background:var(--surface-2);box-shadow:inset 0 -2px 0 var(--gwen-hi)}
.fm-seg button{position:relative;z-index:1;height:34px;display:flex;align-items:center;justify-content:center;gap:6px;font-size:13px;color:var(--muted);border-radius:calc(var(--r-md) - 3px);transition:color var(--d-fast) var(--ease-out)}
:lang(zh) .fm-seg button span{letter-spacing:.15em}
.fm-seg button[aria-selected=true]{color:var(--text)}
.fm-seg small{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums}
.fm-grid{display:flex;flex-direction:column;gap:20px}
.fm-cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
@media (max-width:520px){.fm-cards{grid-template-columns:1fr}}
.fm-card{position:relative;display:flex;flex-direction:column;gap:8px;padding:8px 8px 12px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fm-card.s-locked{background:transparent;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--chalk) 40%,transparent)}
.fm-sw{position:relative;height:44px;border-radius:var(--r-md);background:var(--surface-2);display:flex;align-items:center;padding:0 10px}
.fm-sw.paper{background:var(--bg);background-image:linear-gradient(color-mix(in srgb,var(--gwen) 10%,transparent) 1px,transparent 1px),linear-gradient(90deg,color-mix(in srgb,var(--gwen) 10%,transparent) 1px,transparent 1px);background-size:12px 12px}
.fm-swr{position:relative;z-index:2;min-width:0;max-width:100%;display:flex}
/* NEW = 粉色线结 + "新"字织唛（visual-language §4.3：两者一起出现；--stitch-pink 对 --surface-3 约 9:1） */
.fm-new{position:absolute;right:6px;top:6px;z-index:3;display:inline-flex;align-items:center;gap:3px;height:18px;padding:0 6px 0 3px;border-radius:var(--r-sm);
  background:var(--surface-3);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--stitch-pink) 55%,transparent);pointer-events:none}
.fm-new svg{width:12px;height:12px;overflow:visible}
.fm-new b{font:700 11px/1 var(--sans);color:var(--stitch-pink);letter-spacing:.04em;font-variant-numeric:tabular-nums}
.fm-mb .fm-new{position:static;margin-left:8px;align-self:center}
.fm-tier.t-new > h5{color:var(--stitch-pink)}
.fm-sw > .fm-new.fm-new{position:absolute}      /* 布样挂了横幅后 .tfx > :not(.tfx-l) 会把子元素改成 relative */
.fm-segk{position:static;height:16px;padding:0 4px 0 2px;margin-left:2px}
.fm-sw.pv{cursor:pointer}
.fm-sw.pv:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
@media (hover:hover) and (pointer:fine){.fm-sw.pv:hover{box-shadow:inset 0 0 0 1px var(--line-strong)}}
/* 来源行：一行，放不下截断（title 有全文）；能跳成就的是按钮 */
.fm-src{margin:0;min-width:0;display:flex}
.fm-srcb{display:flex;align-items:center;min-width:0;max-width:100%;min-height:24px;padding:2px 4px;margin:0 -2px;border-radius:var(--r-sm);font-size:12px;line-height:1.4;color:var(--text-2);text-align:left}
.fm-srcb .tx{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.fm-card.s-buy .fm-srcb{color:var(--muted)}
button.fm-srcb{cursor:pointer}
button.fm-srcb .tx{text-decoration:underline;text-decoration-color:var(--line-strong);text-underline-offset:3px}
@media (hover:hover) and (pointer:fine){button.fm-srcb:hover{background:var(--surface-2)}}
button.fm-srcb:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fm-nm{font-size:15px;line-height:1.35;font-weight:600;color:var(--text);margin:2px 2px 0;overflow-wrap:anywhere}
.fm-buy{margin-top:auto;display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:0 2px}
.fm-buy .btn{margin-left:auto;padding:5px 12px;font-size:12px}
.fm-buy .btn.on{box-shadow:inset 0 0 0 1px var(--gwen)}
.fm-price{display:inline-flex;align-items:center;gap:4px;font:600 13px/1 var(--sans);color:var(--text);font-variant-numeric:tabular-nums}
.fm-price.paid b{color:var(--muted);font-weight:400}
.fm-why{font-size:11px;color:var(--muted);width:100%;order:3}
.fm-req{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px}
.fm-rqb{display:flex;flex-wrap:wrap;align-items:center;gap:2px 6px;width:100%;min-height:24px;padding:2px 4px;border-radius:var(--r-sm);font-size:12px;line-height:1.4;color:var(--text-2);text-align:left}
button.fm-rqb{cursor:pointer}
@media (hover:hover) and (pointer:fine){button.fm-rqb:hover{background:var(--surface-2)}}
.fm-rqb .nm{flex:1 1 5em;min-width:5em;overflow-wrap:anywhere}
.fm-rq.got .fm-rqb{color:var(--muted)}
.fm-rqb .pg{display:inline-flex;align-items:center;gap:4px;flex:none;margin-left:auto}
.fm-rqb .pg small{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums}
.fm-tk{width:14px;height:14px;flex:none;overflow:visible}
.fm-tk .s1,.fm-tk .s2{stroke:var(--gwen);stroke-width:1.6;stroke-linecap:round;fill:none}
.fm-tk .eye{fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:.1 2.6;stroke-linecap:round}
.fm-seamp{overflow:visible}.fm-seamp .todo{stroke:var(--line-strong);stroke-width:1.2;stroke-dasharray:2 2}.fm-seamp .done{stroke:var(--gwen);stroke-width:1.4}
.fm-more{align-self:flex-start;font-size:12px;color:var(--gwen-hi);padding:2px 4px;border-radius:var(--r-sm)}
.fm-empty{display:flex;flex-direction:column;align-items:center;gap:12px;padding:24px 8px;text-align:center;font-size:13px;line-height:1.7;color:var(--text-2)}
.fm-empty .bad{color:color-mix(in srgb,var(--danger) 86%,var(--text))}
.fm-ill{width:120px;height:44px}.fm-ill .ch{fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:.1 3.4;stroke-linecap:round}.fm-ill .ch2{stroke:var(--chalk);stroke-width:1.2;stroke-dasharray:.1 3;stroke-linecap:round;opacity:.7}
.fm-skel{display:flex;flex-direction:column;gap:12px}
.fm-sk{height:72px;border-radius:var(--r-lg);background:var(--surface-1)}
.fm-dlg .box{width:min(440px,92vw)}
.fm-dlgp{font-size:14px;line-height:1.7;color:var(--text);padding:8px 0 12px}
.fm-dlgrb{display:flex;padding-top:12px}
html[data-motion=off] .fm-seg button,html[data-motion=off] .fm-entry{transition:none}
html[data-motion=lite] .fm-entry:active,html[data-motion=lite] .fm-mb:active{transform:none}
`;
document.head.append(css);

W.FAME = {ribbon, load, openDrawer, closeDrawer, onMembers, replay, fit, preview, source, _F: F};
}
