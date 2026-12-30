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
  seen: null, sess: new Set(), rdIO: null, tf: new Set(), mode: 'side', drag: null, sideOpen: new Set(), sideShut: new Set(),
  tryId: '', q: '', qRaw: '', qComp: false, qTok: null};                                          // tryId：称号详情页正在真窗口试穿的称号（fame_detail.js 写；只是外观，从不存成装备）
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
  if (W.TFRAME) TFRAME.rest(F.tryId || v.equipped || '');     // 常驻滚边跟着当前装备走（没装备 = 不挂）；详情页试穿中 = 留着试穿的那个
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
  const ok = el => el._fmIn && el.isConnected && !!el.closest(F.mode === 'page' ? '.fm-panel' : '.fm-side') && !document.hidden && F.dw && F.dw.classList.contains('on') && !F.under && !F.dlg && !(W.TFRAME && TFRAME._S.job);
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
// "任一组"（kind 'any'，of = 2–4 条，满足一条即可）：进度取组内最接近完成的一项
const frac = x => x.got ? 1 : Math.min(1, (num(x.have) || 0) / (num(x.need) || 1));
function prog(c) { const r = c.req || []; return r.length ? r.reduce((a, x) => a + (x.kind === 'any' ? Math.max(frac(x), ...(x.of || []).map(frac)) : frac(x)), 0) / r.length : 0; }
// 排序只看「能不能买 / 差多少」，不看「新」和「已穿上」：穿上、脱下、新解锁都不改变列表顺序（George 2026-12-21：
// 穿上后别在黑铁那组里换位置，留在原本的排序上；PM：「新」也不上浮，只靠线结角标提示）
function rank(c, v) {
  if (F.stayOwned.has(c.id)) return 3;                 // 刚买下、还留在「可购买」里的：位置不跳（它买之前就是 3）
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
  if (c.free || !req.length) return {text: t(c.owned ? 'fm_src_starter' : 'fm_src_buy_starter'), r: null};   // 免费起步称号以后端 free 为准
  const r = req.find(x => (x.kind === 'ach' || x.kind === 'family') && x.id) || req[0], n = req.length - 1;
  const k = c.owned ? (n ? 'fm_src_owned_n' : 'fm_src_owned') : (n ? 'fm_src_buy_n' : 'fm_src_buy');
  return {text: t(k, {a: reqName(r), n: fmt(n), m: fmt(n + 1)}), r: (r.kind === 'ach' || r.kind === 'family') && r.id ? r : null};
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
  // 基线 bug #7：名牌原来读旧的三档稀有度 c.rarity（白银 / 黄金 / 棱彩），列表和当前称号卡读四档 tier（黑铁…宗师）→ 同一称号两个档名。统一读 tier4
  const v = F.view, out = [tierName(tier4(c)), source(Object.assign({}, c, {owned: true})).text];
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
// state：active / contested / challenging / lost；mine = 我的（缎带面左侧 --gwen-hi 竖线 .rc-mk）；chalk = 未解锁（粉笔缎带）
const RO = W.ResizeObserver ? new ResizeObserver(es => es.forEach(e => drawFrame(e.target))) : null;
function ribbon(id, o = {}) {
  const c = cat(id), name = o.name || nameOf(id), st = o.state || 'active';
  const w = h('span', 'fm-rb s-' + st + (o.mine ? ' mine' : '') + (o.chalk ? ' chalk' : '') + (o.sm ? ' sm' : ''));
  const r = W.RECAP ? RECAP.ribbon(name, {mine: !!o.mine && !o.chalk, rarity: o.chalk ? '' : c ? c.rarity : '', small: !!o.sm, id: o.chalk ? '' : id}) : h('span', 'rc-rib', name);
  w.append(r);
  // 我的 + 生效中不再套 --gwen 平针框（George 2026-12-21：成员卡底部那圈虚线框审美怪、看着没对齐）；「我的」由缎带左端的竖线和卡上的「你」表明。
  // 争夺 / 挑战不再套粉笔虚线框（PM 审 PR 138：George 嫌弃虚线框）：缎带降到 .7 + 「争夺中 / 挑战中」布标表达状态；只有未解锁的空位留粉笔框
  const framed = !!o.chalk;
  if (framed) { const f = sv('svg', {class: 'fm-frame' + (o.chalk || st !== 'active' ? ' chalk' : ''), 'aria-hidden': 'true'}); w.append(f); if (RO) RO.observe(w); }
  if (st === 'lost') r.append(h('i', 'fm-strike'));
  if (st === 'contested' || st === 'challenging') w.append(h('span', 'fm-tag', t(st === 'contested' ? 'fm_state_contested' : 'fm_state_challenging')));
  const tip = {active: o.mine ? t('fm_tip_mine_active') : t('fm_tip_active'), contested: t('fm_tip_contested'), challenging: t('fm_tip_challenging'), lost: t('fm_tip_lost')}[st] || '';
  w.title = name + (tip && !o.chalk ? ' · ' + tip : '');
  return w;
}
// 框：只有未解锁 = 粉笔虚线（争夺 / 挑战 2026-12-22 去掉）（我的 active 的 --gwen 平针框 2026-12-21 去掉）。量出缎带尺寸再画（字体载入后 RO 会重画）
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
  entry.onclick = () => openDrawer('owned', entry);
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
// 行和成员必须按同一个顺序对上：组排页把"我"排在第一列（party.js memberOrder），不能按 members 的原始（大厅）顺序取，
// 否则我不是房主时，我的称号会挂到别人那一行上。
function rowMembers(v) {
  if (W.PARTYUI && PARTYUI.memberOrder) return PARTYUI.memberOrder(v);
  const raw = (v && v.members) || [];
  return raw.filter(m => m.me).concat(raw.filter(m => !m.me));
}
function onMembers(mems, v) {
  renderEntry();
  if (!F.view && !F.err) load().then(() => { if (PARTYUI._S.view) onMembers(mems, PARTYUI._S.view); });
  const list = rowMembers(v), rows = [...mems.querySelectorAll('.pt-mem[data-key]')], queue = [], hang = [];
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
    const opt = {bow: () => row.querySelector('.pt-rb .rc-mk')};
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
  const v = PARTYUI._S.view, list = rowMembers(v), rows = [...mems.querySelectorAll('.pt-mem[data-key]')], queue = [];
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
// 缝向赢家缎带（threadTo，--d-flight --ease-sew）→ 840 赢家缎带缝一圈（#3 --d-ring-sm）+ 雾环套在赢家缎带的「我的」竖线上（次要，--d-mist）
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
  if (wrb) MO.wait(T0 + dd.ringSm + dd.flight - 60 + 0).then(() => { sewRing(wrb.querySelector('.rc-rib'), {dur: dd.ringSm, color: wrb.classList.contains('mine') ? 'var(--gwen)' : 'var(--silver)', keep: false}); const bow = wrb.querySelector('.rc-mk'); if (bow) MO.mistRing(bow); });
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
// ---------------------------------------------------------------- 名人堂：侧边栏（已有称号 + 当前称号槽）⇄ 整页衣橱（购买 / 四档 / 条件）
// George 2026-12-18："保留侧边栏但是只调整已有，购买需要整页界面，侧边栏界面在边缘往左拉开或点击边缘切换整页，往右拉再切回去"。
// 两层都挂在 #screens 里（顶栏不动）：侧边栏从右滑入；整页盖在侧边栏上面，左缘有一块"拉片"（布边 + 平针）。
// 切换三种入口一样：拖拉片（跟手、可中途反向、松手按速度和位置判去向）/ 点拉片 / 键盘（拉片上 ← →，整页里 Esc 回侧边栏）。
// lite / off：拖拽退化为点击切换（lite 淡入淡出，off 直接切）。函数名 openDrawer / closeDrawer、外层 .fm-dw 保留（nav.js / debrief.js 认它）。
const PULL_SVG = '<svg viewBox="0 0 16 64" aria-hidden="true"><path class="pf" d="M16 2H6Q2 2 2 6V58Q2 62 6 62H16"/><path class="ps" d="M7 12V52"/><circle class="pk" cx="9.5" cy="32" r="1.4"/></svg>';
// ---------------------------------------------------------------- 搜索（George 2026-12-21）：侧栏「我的称号」和衣橱整页各一个，共用 F.q
// 输入框只建一次（不随列表重画，输入法拼字不被打断）；拼字中不过滤，停 --d-fold 再过滤；Esc：有字先清空，没字才交给抽屉关；
// 过滤 = 列表照常重画（不播入场、保留滚动位置），称号名（中 / 英 / 当前语言）和来源成就名都能搜
const QSVG = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/></svg>';
function qBox(slot) {
  const lab = h('label', 'fm-q'), ic = h('span', 'fm-qi'); ic.innerHTML = QSVG;
  const inp = h('input'); inp.type = 'search'; inp.autocomplete = 'off'; inp.spellcheck = false; inp.dataset.q = slot.dataset.q;
  const x = h('button', 'fm-qx'); x.type = 'button'; x.textContent = '✕'; x.hidden = true;
  x.onclick = () => { setQ(''); inp.focus({preventScroll: true}); };
  inp.addEventListener('compositionstart', () => { F.qComp = true; });
  inp.addEventListener('compositionend', () => { F.qComp = false; qSoon(inp.value); });
  inp.addEventListener('input', e => { if (F.qComp || e.isComposing) return; qSoon(inp.value); });
  const live = h('span', 'fm-qlive sr-only'); live.setAttribute('role', 'status'); live.setAttribute('aria-live', 'polite');
  lab.append(ic, inp, x); slot.replaceChildren(lab, live);
  qText(slot);
}
function qText(slot) {
  const inp = slot.querySelector('input'), x = slot.querySelector('.fm-qx');
  inp.placeholder = t('fm_q_ph'); inp.setAttribute('aria-label', t('fm_q_label'));
  x.setAttribute('aria-label', t('fm_q_clear')); x.title = t('fm_q_clear');
}
function qSoon(v) {
  if (F.qTok) F.qTok.dead = true;
  const tk = F.qTok = {};
  MO.wait(D().fold).then(() => { if (!tk.dead) setQ(v); });
}
const qNorm = v => String(v || '').normalize('NFKC').trim().toLowerCase();       // 全角字母（中 / 日输入法）也认
function setQ(v) {
  if (F.qTok) F.qTok.dead = true;
  const q = String(v || ''), k = qNorm(q);
  if (F.dw) F.dw.querySelectorAll('.fm-qs').forEach(sl => { const i = sl.querySelector('input'); if (i.value !== q && document.activeElement !== i) i.value = q; if (!q) i.value = ''; sl.querySelector('.fm-qx').hidden = !k; });
  if (k === F.q) return;
  F.q = k; F.qRaw = q.trim();
  if (F.dw && !F.dw.hidden) renderDrawer();
}
function clearQ() {
  if (F.qTok) F.qTok.dead = true;
  F.qComp = false; F.q = ''; F.qRaw = '';
  if (F.dw) F.dw.querySelectorAll('.fm-qs').forEach(sl => { sl.querySelector('input').value = ''; sl.querySelector('.fm-qx').hidden = true; sl.querySelector('.fm-qlive').textContent = ''; });
}
// 读屏：每个搜索框带一个常驻的 live 区，过滤后写「N 个结果」（新建的节点自带文字往往不会被读出来）
function qAnnounce(where, n) {
  const lv = F.dw && F.dw.querySelector(`.fm-qs[data-q=${where}] .fm-qlive`); if (!lv) return;
  const s = F.q ? t('fm_q_n', {n: fmt(n)}) : '';
  if (lv.textContent !== s) lv.textContent = s;
}
const qHay = c => qNorm([c.zh, c.en, nameOf(c.id), source(c).text].filter(Boolean).join('\u0000'));
const qHit = c => !F.q || qHay(c).includes(F.q);
// segs：整页时给出各分段的命中，这一栏没有、别的栏有 → 说在哪一栏，给一个「去看」按钮
function qEmpty(segs) {
  const e = h('div', 'fm-empty fm-qnone'), Q = F.qRaw || F.q;
  const ill = sv('svg', {viewBox: '0 0 120 44', class: 'fm-ill', 'aria-hidden': 'true'});   // 同一张样板纸插画（UI skill §5.9：插画 + 一句话 + 下一步）
  sv('path', {d: 'M8 12H96L88 22 96 32H8Z', class: 'ch'}, ill); sv('path', {d: 'M14 22H70', class: 'ch2'}, ill);
  e.append(ill);
  const inTf = c => !F.tf.size || F.tf.has(tier4(c));
  const other = segs && ['owned', 'buy', 'locked'].find(k => k !== F.seg && segs[k].some(inTf));
  if (other) {
    const nm = t({buy: 'fm_seg_buy', locked: 'fm_seg_locked', owned: 'fm_seg_owned'}[other]);
    e.append(h('p', null, t('fm_q_other', {q: Q, s: nm, n: fmt(segs[other].filter(inTf).length)})));
    const g = h('button', 'btn', t('fm_q_go', {s: nm})); g.type = 'button';
    g.onclick = () => { setSeg(other); const sb = F.dw.querySelector(`.fm-seg [data-seg=${other}]`); if (sb) sb.focus({preventScroll: true}); };
    e.append(g);
    return e;
  }
  e.append(h('p', null, t('fm_q_none', {q: Q})));
  const b = h('button', 'btn', t('fm_q_clear')); b.type = 'button';
  b.onclick = () => { setQ(''); const i = F.dw.querySelector(`.fm-qs[data-q=${F.mode === 'page' ? 'page' : 'side'}] input`); if (i) i.focus({preventScroll: true}); };
  e.append(b);
  return e;
}
function ensureDrawer() {
  if (F.dw) return F.dw;
  const dw = h('div', 'fm-dw'); dw.hidden = true;
  dw.innerHTML = '<div class="fm-scrim"></div>'
    + '<aside class="fm-side" role="dialog" aria-modal="true" aria-labelledby="fm-side-h"><button type="button" class="fm-pull" data-to="page"></button>'
    + '<div class="fm-shd"><h3 id="fm-side-h"></h3><span class="fm-col"></span><button type="button" class="btn ghost fm-x"></button></div><div class="fm-qs" data-q="side"></div><div class="fm-sbd"></div><div class="fm-sft"></div></aside>'
    + '<section class="fm-panel" role="dialog" aria-modal="true" aria-labelledby="fm-dw-h" hidden><button type="button" class="fm-pull" data-to="side"></button><div class="fm-in">'
    + '<div class="fm-hd"><div class="fm-hdt"><h3 id="fm-dw-h"></h3><span class="fm-hsub"></span></div><div class="fm-hst"></div><button type="button" class="btn ghost fm-x"></button></div>'
    + '<div class="fm-irow"><p class="fm-info"></p><div class="fm-qs" data-q="page"></div></div><div class="fm-main"></div></div></section>';
  (document.getElementById('screens') || document.body).append(dw);
  dw.querySelector('.fm-scrim').onclick = () => closeDrawer();
  dw.querySelectorAll('.fm-x').forEach(b => { b.onclick = () => closeDrawer(); });
  dw.querySelectorAll('.fm-pull').forEach(b => { b.innerHTML = PULL_SVG; bindPull(b); });
  dw.querySelectorAll('.fm-qs').forEach(qBox);
  F.dw = dw;
  return dw;
}
const inertTrack = on => { const tk = document.getElementById('track'); if (tk) tk.inert = on; };
const surf = () => F.dw && F.dw.querySelector(F.mode === 'page' ? '.fm-panel' : '.fm-side');
function openDrawer(seg, opener) {
  const dw = ensureDrawer(), side = dw.querySelector('.fm-side'), was = !dw.hidden && dw.classList.contains('on');
  const to = seg && seg !== 'owned' ? 'page' : 'side';
  F.opener = opener || document.activeElement; if (seg && seg !== 'owned') F.seg = seg;
  if (!was) clearQ();                                  // 搜索词只活在这一次打开里
  F.stayOwned.clear(); F.condOpen.clear();
  [side, dw.querySelector('.fm-scrim')].forEach(e => e.getAnimations().forEach(a => a.cancel()));   // 收起途中又打开：直接回到打开状态
  dw.hidden = false; dw.classList.add('on'); F.under = false; dw.classList.remove('under');
  inertTrack(true);
  if (!was) {
    F.mode = 'side'; setMode('side', {instant: true});
    renderDrawer();
    const lv = lvl(), d = D(), ec = EC();
    if (lv === 'full') {
      side.animate([{transform: 'translateX(100%)'}, {transform: 'none'}], {duration: d.slow, easing: ec.drawer});
      dw.querySelector('.fm-scrim').animate([{opacity: 0}, {opacity: 1}], {duration: d.base, easing: ec.out});
    } else if (lv === 'lite') [side, dw.querySelector('.fm-scrim')].forEach(e => e.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'}));
  } else renderDrawer();
  if (to === 'page') setMode('page', {instant: !was});
  load();
  focusFirst();
  // 进门即消：入口线结上的数字清零（a）；卡片上的线结不动，等各自在视口里停够 --d-seen 才算看过（watchNew）
  if (F.seen) { unread().forEach(c => F.seen.a.add(newKey(c))); seenSave(); renderEntry(); }
}
function focusFirst() {
  const s = surf(); if (!s) return;
  const f = F.mode === 'page' ? s.querySelector('.fm-seg [aria-selected=true]') : s.querySelector('.fm-sbd .fm-eqb, .fm-sft .btn') || s.querySelector('.fm-x');
  (f || s.querySelector('.fm-x')).focus({preventScroll: true});
}
function closeDrawer() {
  if (W.EQUIP) EQUIP.finish();
  if (W.FDET) FDET.close({instant: true});           // 详情页开着：一起关，外框换回当前装备
  clearQ();
  const dw = F.dw; if (!dw || dw.hidden || !dw.classList.contains('on')) return false;
  const side = dw.querySelector('.fm-side'), panel = dw.querySelector('.fm-panel'), scrim = dw.querySelector('.fm-scrim'), lv = lvl(), d = D();
  dw.classList.remove('on'); inertTrack(false); F.drag = null;
  F.sess.clear(); if (F.rdIO) F.rdIO.disconnect();       // 离开才拿掉看过的线结（下次打开不再显示）
  // 收起动画 fill:forwards 停在末帧，等共享时钟走完再藏起并取消（取消后不会残留到下一次打开）
  const els = [side, panel, scrim];
  const done = () => { if (!dw.classList.contains('on')) { dw.hidden = true; els.forEach(e => e.getAnimations().forEach(a => a.cancel())); } };
  if (lv === 'full') {
    const top = F.mode === 'page' ? panel : side;
    top.animate(F.mode === 'page' ? [{opacity: 1, transform: getComputedStyle(panel).transform === 'none' ? 'none' : getComputedStyle(panel).transform}, {opacity: 0, transform: 'translateY(12px)'}] : [{transform: 'none'}, {transform: 'translateX(100%)'}],
      {duration: d.base, easing: EC().exit, fill: 'forwards'});
    if (F.mode === 'page') side.animate([{opacity: 0}, {opacity: 0}], {duration: d.base, fill: 'forwards'});
    scrim.animate([{opacity: 1}, {opacity: 0}], {duration: d.base, easing: 'linear', fill: 'forwards'});
    MO.wait(d.base).then(done);
  } else if (lv === 'lite') { els.forEach(e => e.animate([{opacity: 1}, {opacity: 0}], {duration: d.lite, easing: 'linear', fill: 'forwards'})); MO.wait(d.lite).then(done); }
  else done();
  let op = F.opener; if (!op || !op.isConnected) op = ensureEntry();
  if (op) op.focus({preventScroll: true});
  return true;
}

// ---- 侧边栏 ⇄ 整页
// 整页在侧边栏模式下藏在右侧（hidden）；切换时它的左缘从侧边栏左缘（sx）走到 0，透明度在前 12% 路程里从 0 到 1（不在窄条里露出半张整页）。
const sideX = () => { const s = F.dw.querySelector('.fm-side'), r = s.getBoundingClientRect(), p = F.dw.getBoundingClientRect(); return Math.max(0, r.left - p.left); };
const pageAt = (x, sx) => ({transform: `translateX(${Math.round(x)}px)`, opacity: String(Math.min(1, Math.max(0, (sx - x) / Math.max(1, sx * .12))))});
function setMode(to, o = {}) {
  if (W.EQUIP) EQUIP.finish();                 // 切层时正在演的换称号直接跳终态（§4.7 第 4 条）
  if (to !== 'page' && W.FDET) FDET.close({instant: true});
  const dw = ensureDrawer(), panel = dw.querySelector('.fm-panel'), side = dw.querySelector('.fm-side'), from = F.mode;
  const lv = o.instant ? 'off' : lvl(), d = D();
  panel.getAnimations().forEach(a => a.cancel());
  F.mode = to; dw.dataset.mode = to;
  side.inert = to === 'page'; panel.inert = to !== 'page';
  if (to === 'page') { panel.hidden = false; renderPage(); }
  const tok = F.modeTok = {};
  const fin = () => {
    if (F.mode !== to || F.modeTok !== tok) return;
    pullHint(to);
    panel.getAnimations().forEach(a => a.cancel());
    panel.style.transform = panel.style.opacity = '';
    if (to === 'side') panel.hidden = true;
    if (!o.keepFocus && dw.classList.contains('on')) focusFirst();
    watchNew(to === 'page' ? dw.querySelector('.fm-main') : dw.querySelector('.fm-sbd'));
  };
  if (lv === 'off' || (from === to && o.fromX == null)) { fin(); return; }
  const sx = sideX(), x0 = o.fromX != null ? o.fromX : to === 'page' ? sx : 0, x1 = to === 'page' ? 0 : sx;
  if (lv === 'lite') { panel.animate([{opacity: to === 'page' ? 0 : 1}, {opacity: to === 'page' ? 1 : 0}], {duration: d.lite, easing: 'linear', fill: 'forwards'}); MO.wait(d.lite).then(fin); return; }
  // 剩余路程越短越快（跟手松开后不拖泥带水），最短 --d-fast
  const k = Math.abs(x1 - x0) / Math.max(1, sx), dur = Math.max(d.fast, Math.round((to === 'page' ? d.slow : d.base) * Math.min(1, k)));
  panel.style.transform = pageAt(x1, sx).transform; panel.style.opacity = pageAt(x1, sx).opacity;
  panel.animate([pageAt(x0, sx), pageAt(x1, sx)], {duration: dur, easing: o.fromX != null ? EC().out : EC().drawer});
  MO.wait(dur).then(fin);          // 共享时钟收尾（__moAdv 可推进）；中途又切了方向 → fin 里 F.mode !== to 直接放弃
}
// 第一次看到某一层时，拉片轻轻探出两下（只一次，记在本机；不加说明文字）。lite = 亮一下，off = 不提示
function pullHint(mode) {
  if (W.EQUIP && EQUIP.busy()) { MO.wait(D().eqPut || 200).then(() => pullHint(mode)); return; }   // 不和换称号的过场同时出现
  const key = 'fm_pull_hint_' + mode;
  try { if (localStorage.getItem(key)) return; localStorage.setItem(key, '1'); } catch (e) { return; }
  const b = F.dw && F.dw.querySelector(mode === 'page' ? '.fm-panel > .fm-pull' : '.fm-side > .fm-pull'), lv = lvl(), d = D(); if (!b || lv === 'off') return;
  const dx = mode === 'page' ? 6 : -6;
  if (lv === 'full') b.querySelector('svg').animate([{transform: (mode === 'page' ? 'scaleX(-1) ' : '') + 'translateX(0)'}, {transform: (mode === 'page' ? 'scaleX(-1) ' : '') + `translateX(${-Math.abs(dx)}px)`, offset: .25},
    {transform: (mode === 'page' ? 'scaleX(-1) ' : '') + 'translateX(0)', offset: .5}, {transform: (mode === 'page' ? 'scaleX(-1) ' : '') + `translateX(${-Math.abs(dx)}px)`, offset: .75}, {transform: (mode === 'page' ? 'scaleX(-1) ' : '') + 'translateX(0)'}],
    {duration: d.slow * 2, delay: d.base, easing: EC().inOut});
  else b.animate([{opacity: 1}, {opacity: .5}, {opacity: 1}], {duration: d.lite * 2, delay: d.base, easing: 'linear'});
}
// 拉片：pointerdown → 移动超过 4px 才算拖（否则是点击）→ 整页左缘跟手 → 松手：速度 > 0.5px/ms 按方向，否则过半路程就去，不到就回
function bindPull(b) {
  const to = b.dataset.to;
  b.onclick = e => { if (b._dragged) { b._dragged = false; return; } setMode(to); };
  b.onkeydown = e => {
    if (e.key === 'ArrowLeft' && F.mode === 'side') { e.preventDefault(); setMode('page'); }
    else if (e.key === 'ArrowRight' && F.mode === 'page') { e.preventDefault(); setMode('side'); }
  };
  b.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    const sx = sideX(), base = F.mode === 'page' ? 0 : sx;
    // lite / off：不跟手；松手（哪怕拖出了拉片）= 一次点击
    F.drag = {id: e.pointerId, x0: e.clientX, base, sx, on: false, lite: lvl() !== 'full', pts: [[e.timeStamp, e.clientX]]};
    try { b.setPointerCapture(e.pointerId); } catch (err) { /* 合成事件没有真实指针 */ }
  });
  b.addEventListener('pointermove', e => {
    const g = F.drag; if (!g || g.id !== e.pointerId) return;
    const dx = e.clientX - g.x0;
    if (g.lite) { if (Math.abs(dx) >= 4) g.moved = true; return; }
    if (!g.on) { if (Math.abs(dx) < 4) return; g.on = true; b._dragged = true; F.modeTok = {}; const p = F.dw.querySelector('.fm-panel'); p.getAnimations().forEach(a => a.cancel()); if (p.hidden) { p.hidden = false; renderPage(); } F.dw.classList.add('dragging'); }
    g.x = Math.min(g.sx, Math.max(0, g.base + dx));
    const st = pageAt(g.x, g.sx), p = F.dw.querySelector('.fm-panel'); p.style.transform = st.transform; p.style.opacity = st.opacity;
    g.pts.push([e.timeStamp, e.clientX]); while (g.pts.length > 2 && e.timeStamp - g.pts[0][0] > 100) g.pts.shift();
  });
  const end = e => {
    const g = F.drag; if (!g || g.id !== e.pointerId) return; F.drag = null; F.dw.classList.remove('dragging');
    if (g.lite) { if (g.moved && e.type === 'pointerup') { b._dragged = true; setMode(to); setTimeout(() => { b._dragged = false; }, 0); } return; }
    if (!g.on) return;
    const [t0, x0] = g.pts[0], [t1, x1] = g.pts[g.pts.length - 1], v = t1 > t0 ? (x1 - x0) / (t1 - t0) : 0;
    const go = Math.abs(v) > .5 ? (v < 0 ? 'page' : 'side') : g.x < g.sx / 2 ? 'page' : 'side';
    if (e.type === 'pointercancel') { setMode(F.mode, {fromX: g.x}); return; }
    setMode(go, {fromX: g.x});
    setTimeout(() => { b._dragged = false; }, 0);
  };
  b.addEventListener('pointerup', end); b.addEventListener('pointercancel', end);
}
function segOf(c) { return c.owned ? 'owned' : c.unlocked ? 'buy' : 'locked'; }

// ---------------------------------------------------------------- 四档（R-002 / REGROUP：黑铁 T3 · 铂金 T2 · 钻石 T1 · 宗师 T0）
// 后端给了 c.tier（T0–T3）就直接用；还没给时（P0）用这张夹具推：白银 → 黑铁，黄金 → 铂金，棱彩 → 钻石；下面两组是 REGROUP 的升降档。
// 档位来自后端 fame_view 的 tier 字段（PR 51 四档目录：T0 宗师 · T1 钻石 · T2 铂金 · T3 黑铁）
const TIER4 = ['T0', 'T1', 'T2', 'T3'];             // 页面上从高到低
const tier4 = c => (c && TIER4.includes(c.tier) ? c.tier : 'T3');
const tierName = k => t('fm_tier_' + k);
// 称号色：tfx_map 的 palette（SHARED-DATA §3 的规则；title_visual.py 落地后直接读表里的 main / hi）
const lum = hex => { const n = parseInt(String(hex).slice(1), 16); if (!Number.isFinite(n)) return .5; const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; };
  return .2126 * f(n >> 16 & 255) + .7152 * f(n >> 8 & 255) + .0722 * f(n & 255); };
// 过渡期（皮肤线 2026-12-18，PM 批）：称号主色对所在面板 < 3:1 就往白混，直到 ≥ 3:1。长期由 title_visual 的 color.accent（L .76）替代。
const hexRgb = x => { const n = parseInt(String(x).slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
const cr = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => p - q); return (y + .05) / (x + .05); };
const PANEL = () => getComputedStyle(document.documentElement).getPropertyValue('--surface-1-solid').trim() || '#161F42';
// 浅色面板（蓝白主题）往黑混：原来一律往白混，蓝白下纹章字形成了浅底白字（穷举渲染量到 1.2 : 1，12-21）。
const isLight = bg => /^#[0-9a-f]{6}$/i.test(bg) ? lum(bg) > .4 : document.documentElement.dataset.theme === 'blue-white';   // 面板色不是 6 位 hex 时按主题名判
function readable(hex, bg) {
  if (!/^#[0-9a-f]{6}$/i.test(String(hex))) return hex;
  const c = hexRgb(hex), to = isLight(bg) ? 0 : 255;
  for (let k = 0; k <= 1.0001; k += .05) {
    const m = '#' + c.map(v => Math.round(v + (to - v) * k).toString(16).padStart(2, '0')).join('');
    if (cr(m, bg) >= 3) return m;
  }
  return to ? '#FFFFFF' : '#000000';
}
function tone(id) {
  const m = W.TFX_MAP && TFX_MAP.T[id], p = (m && m[2]) || [];
  const a = p[0] || 'var(--silver-lo)', b = p[1] || 'var(--silver)', bg = PANEL();
  const main = /^#/.test(a) ? readable(a, bg) : a;
  return {main, hi: isLight(bg) ? `color-mix(in srgb, ${main} 45%, var(--text))` : `color-mix(in srgb, ${main} 55%, var(--metal-prism-hi))`};
}
// 称号色是按当前面板算出来写在行内的，换主题时要重算（reviewer 12-21：名人堂开着时切到蓝白，纹章掉到 1.03 : 1）。
// paint() 记下称号 id，<html data-theme> 一变就把名人堂里所有上过色的元素重算一遍。
function paint(el, id, hi) {
  const tn = tone(id); el.dataset.tone = id; el.dataset.toneHi = hi ? '1' : '';
  el.style.setProperty('--tc', tn.main); if (hi) el.style.setProperty('--th', tn.hi);
  return el;
}
function repaint(root) {
  (root || document).querySelectorAll('[data-tone]').forEach(el => paint(el, el.dataset.tone, el.dataset.toneHi === '1'));
}
if (W.MutationObserver) new MutationObserver(() => repaint()).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
// 档位徽记（PLAN §3.3）：黑铁 = 右上一个剪角；铂金 = 右上 + 左下；钻石 = 两个剪角 + 左侧色标；宗师 = 钻石 + 双线边（宗师接口提供前的默认）
const TB = {T3: 'M1.5 1.5H14.5L18.5 5.5V12.5H1.5Z', T2: 'M1.5 1.5H14.5L18.5 5.5V12.5H5.5L1.5 8.5Z'};
function tierBadge(k, id) {   // id：按这个称号上色；空 = 不上色（未解锁）
  const s = sv('svg', {viewBox: '0 0 20 14', class: 'fm-tb k-' + k, 'aria-hidden': 'true'});
  if (id) paint(s, id, false);
  sv('path', {d: TB[k === 'T3' ? 'T3' : 'T2'], class: 'o'}, s);
  if (k === 'T1' || k === 'T0') sv('path', {d: 'M4 3.5V9', class: 'st'}, s);
  if (k === 'T0') sv('path', {d: 'M3.6 3.6H13.6L16.4 6.4V10.4H6.4L3.6 7.6Z', class: 'in'}, s);
  return s;
}
// 缎带 v4（PM 批，George「不同称号不同设计」）：每条名人堂缎带 = 这个称号自己的字形 + 颜色（tone，和衣橱纹章同一个色、换主题自动重算）
// + 档位剪裁（T3 黑铁平头剪角 · T2 铂金燕尾 · T1 钻石燕尾加内线 · T0 宗师再加棱彩膜）。蓝色系（主色相 190°–250°）压暗去饱和（.cool）。
const RAR_TIER = {silver: 'T3', gold: 'T2', prism: 'T1'};
const hueOf = hex => { if (!/^#[0-9a-f]{6}$/i.test(String(hex))) return -1; const [r, g, b] = hexRgb(hex).map(v => v / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  if (!d) return -1; const x = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; return (x * 60 + 360) % 360; };
function ribDeco(e, id) {
  const c = cat(id), m = W.TFX_MAP && TFX_MAP.T[id];
  const tier = c && TIER4.includes(c.tier) ? c.tier : RAR_TIER[(c && c.rarity) || (m && m[1])] || 'T3';
  e.classList.add('t-' + tier);
  // 色相取 palette 原色（tone() 的 readable() 只往白 / 黑混，不改色相，两边不会分家）
  const hu = hueOf(m && m[2] && m[2][0]); if (hu >= 190 && hu <= 250) e.classList.add('cool');
  paint(e, id, false);
  const g = titleGlyph(id), f = e.querySelector('.f');
  if (g && f) {
    const s = sv('svg', {viewBox: '0 0 512 512', class: 'rc-gl', 'aria-hidden': 'true', focusable: 'false'});
    sv('path', {d: g[1] || g[0], 'fill-rule': 'evenodd', fill: 'currentColor'}, s);
    f.insertBefore(s, f.querySelector('.tx'));
  }
  return e;
}
// 纹章：每个称号自己的刺绣字形（HOF_ICON_NAMES[称号 id]，tools/hof_icon_map.TITLE_GLYPHS；George 12-21：同题材也要差异化）。
// 没有映射的新称号才退回族字形，并在控制台报一次，好补映射。
const FAM_GLYPH = {blade: 'crossed-swords', ward: 'checked-shield', arcane: 'crystal-wand', rally: 'laurel-crown', epic: 'dragon-head', bond: 'linked-rings',
  fortune: 'coins', stitch: 'knot', hallowed: 'imperial-crown', weave: 'cut-diamond'};
const _noGlyph = new Set();
function titleGlyph(id) {
  if (typeof HOF_GLYPHS === 'undefined') return null;
  const own = typeof HOF_ICON_NAMES !== 'undefined' && HOF_ICON_NAMES[id];
  if (own && HOF_GLYPHS[own]) return HOF_GLYPHS[own];
  if (!_noGlyph.has(id)) { _noGlyph.add(id); console.warn('[fame] no title glyph for', id); }
  const m = W.TFX_MAP && TFX_MAP.T[id];
  return HOF_GLYPHS[FAM_GLYPH[m && m[0]] || 'knot'];
}
function emblem(id, size, chalk) {
  const g = titleGlyph(id);
  const s = sv('svg', {viewBox: '0 0 48 48', width: size, height: size, class: 'fm-emb' + (chalk ? ' chalk' : ''), 'aria-hidden': 'true'});
  if (!chalk) paint(s, id, true);
  sv('path', {d: 'M6 2H42L46 6V42L42 46H6L2 42V6Z', class: 'pl'}, s);
  if (g) sv('path', {d: g[size < 32 ? 1 : 0], class: 'gl', transform: 'translate(7 7) scale(' + (34 / 512) + ')', 'fill-rule': 'evenodd'}, s);
  return s;
}
function tierCounts(v) {
  const o = {}; TIER4.forEach(k => { o[k] = {a: 0, b: 0}; });
  v.catalog.forEach(c => { const x = o[tier4(c)]; x.b++; if (c.owned) x.a++; });
  return o;
}

function renderDrawer() { renderSide(); if (F.mode === 'page') renderPage(); if (W.FDET && FDET.isOpen()) FDET.refresh(); }
function renderPage() {
  const dw = ensureDrawer(), main = dw.querySelector('.fm-main'), v = F.view;
  dw.querySelector('#fm-dw-h').textContent = t('fame_shop_title');
  dw.querySelector('.fm-hsub').textContent = t('fm_entry_sub');
  const x = dw.querySelector('.fm-x'); x.textContent = '✕'; x.setAttribute('aria-label', t('pt_drawer_close')); x.title = t('pt_drawer_close');
  const keepFocus = document.activeElement && main.closest('.fm-panel').contains(document.activeElement) ? focusSel(document.activeElement) : null, top = main.scrollTop;
  const hst = dw.querySelector('.fm-hst'), info = dw.querySelector('.fm-info');
  if (!v) {
    hst.replaceChildren(); info.textContent = '';
    if (F.err) { const e = h('div', 'fm-empty'); e.setAttribute('role', 'alert'); e.append(h('p', 'bad', t('fm_load_err'))); const b = h('button', 'btn', t('pt_retry')); b.type = 'button'; b.onclick = () => { F.err = ''; renderDrawer(); load(); }; e.append(b); main.replaceChildren(e); }
    else main.replaceChildren(skeleton());
    return;
  }
  // 页头右侧：收藏 a / b · 余额（档位总数只在信息条出现一次）
  const own = v.catalog.filter(c => c.owned).length, bal = h('span', 'fm-bal');
  if (W.COIN) bal.append(COIN.el(14)); bal.append(h('b', null, fmt(v.balance || 0)));
  // 页头"当前称号"小缎带：点它 = 回侧边栏（第三种切层方式）；整页里穿上的过场演在这里
  const eqc = v.equipped && cat(v.equipped), pc = h('button', 'fm-pgcur' + (eqc ? '' : ' none')); pc.type = 'button';
  const prb = h('span', 'fm-pgrb'); if (eqc) prb.dataset.id = eqc.id;
  prb.append(eqc ? ribbon(eqc.id, {mine: true}) : ribbon('', {name: t('fm_cur_slot'), chalk: true}));
  pc.append(h('span', 'fm-pgl', t('fm_cur')), prb);
  const plab = eqc ? t('fm_pg_cur', {t: nameOf(eqc.id)}) : t('fm_pg_cur_none'); pc.setAttribute('aria-label', plab); pc.title = plab;
  pc.onclick = () => setMode('side');
  hst.replaceChildren(pc, h('span', 'fm-col', t('fm_collect', {a: fmt(own), b: fmt(v.catalog.length)})), bal);
  const tc = tierCounts(v);
  info.textContent = TIER4.map(k => tierName(k) + ' ' + fmt(tc[k].a) + ' / ' + fmt(tc[k].b)).join(' · ');

  const out = [];
  // 欠款布条（--warn）：有欠款时不能买（E.6b），给"去还款"
  if (v.blocked === 'debt') {
    const s = h('div', 'fm-debt'); s.setAttribute('role', 'note');
    s.append(h('span', null, t('fm_debt_strip')));
    const b = h('button', 'btn sm', t('fm_go_repay')); b.type = 'button'; b.onclick = () => { closeDrawer(); if (PARTYUI.openDrawer) PARTYUI.openDrawer('ledger', null, document.querySelector('#pt-cap')); };
    s.append(b); out.push(s);
  }
  // 筛选条（吸顶）：状态分段 已拥有 | 可购买 | 进行中（数字只在这里）+ 档位筛选（多选，不带数字）
  const segs = {owned: [], buy: [], locked: []};
  v.catalog.forEach(c => { if (!qHit(c)) return; const s = F.stayOwned.has(c.id) ? 'buy' : segOf(c); segs[s].push(c); });   // 分段上的数字 = 搜索结果数
  const bar = h('div', 'fm-bar');
  const sg = h('div', 'fm-seg'); sg.setAttribute('role', 'tablist'); sg.setAttribute('aria-label', t('fame_shop_title'));
  const pill = h('i', 'fm-pill'); sg.append(pill);
  const KS = ['owned', 'buy', 'locked'];
  KS.forEach(k => {
    const b = h('button', null); b.type = 'button'; b.setAttribute('role', 'tab'); b.id = 'fm-tab-' + k; b.setAttribute('aria-controls', 'fm-grid');
    b.setAttribute('aria-selected', String(F.seg === k)); b.tabIndex = F.seg === k ? 0 : -1; b.dataset.seg = k;
    b.append(h('span', null, t({buy: 'fm_seg_buy', locked: 'fm_seg_locked', owned: 'fm_seg_owned'}[k])), h('small', null, fmt(segs[k].length)));
    b.onclick = () => setSeg(k);
    b.onkeydown = e => { const i = KS.indexOf(k); if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); const n = KS[(i + (e.key === 'ArrowRight' ? 1 : 2)) % 3]; setSeg(n); F.dw.querySelector(`.fm-seg [data-seg=${n}]`).focus(); } };
    sg.append(b);
  });
  const tf = h('div', 'fm-tf'); tf.setAttribute('role', 'group'); tf.setAttribute('aria-label', t('fm_tf_label'));
  TIER4.forEach(k => {
    const b = h('button', 'fm-tfb k-' + k); b.type = 'button'; b.dataset.tf = k; b.setAttribute('aria-pressed', String(F.tf.has(k)));
    b.append(tierBadge(k), h('span', null, tierName(k)));
    b.onclick = () => { if (F.tf.has(k)) F.tf.delete(k); else F.tf.add(k); renderDrawer(); };
    tf.append(b);
  });
  bar.append(sg, tf); out.push(bar);

  const grid = h('div', 'fm-grid'); grid.id = 'fm-grid'; grid.setAttribute('role', 'tabpanel'); grid.setAttribute('aria-labelledby', 'fm-tab-' + F.seg);
  const all = segs[F.seg], list = F.tf.size ? all.filter(c => F.tf.has(tier4(c))) : all;
  qAnnounce('page', list.length);
  if (!all.length && F.q) grid.append(qEmpty(segs));
  else if (!all.length) grid.append(emptyState(F.seg, segs));
  else if (!list.length) {
    const e = h('div', 'fm-empty'); e.append(h('p', null, t('fm_tier_empty')));
    const b = h('button', 'btn', t('fm_show_all')); b.type = 'button'; b.onclick = () => { F.tf.clear(); renderDrawer(); const s2 = F.dw.querySelector('.fm-seg [aria-selected=true]'); if (s2) s2.focus({preventScroll: true}); };
    e.append(b); grid.append(e);
  } else {
    // 按档分组：宗师 → 钻石 → 铂金 → 黑铁，组内按 rank；「新」的留在原位，只挂线结角标（不再单独提到最上面一组）
    TIER4.forEach(k => {
      const xs = list.filter(c => tier4(c) === k); if (!xs.length) return;
      const g = h('section', 'fm-tier k-' + k), hd = h('h5');
      hd.append(tierBadge(k), h('span', null, tierName(k)), h('small', null, fmt(tc[k].a) + ' / ' + fmt(tc[k].b)));
      g.append(hd);
      const cards = h('div', 'fm-cards'); sortCards(xs, v).forEach(c => cards.append(card(c, v))); g.append(cards); grid.append(g);
    });
  }
  out.push(grid);
  main.replaceChildren(...out);
  main.scrollTop = top;
  placePill(sg, false);
  segKnots(sg);
  fit(dw);
  if (F.mode === 'page') watchNew(main);
  if (keepFocus) { const e = dw.querySelector(keepFocus); if (e) e.focus({preventScroll: true}); }
}
// 侧边栏：当前称号槽 + 已有称号（按档分组：宗师 → 钻石 → 铂金 → 黑铁）+ 底部"去衣橱"。只做查看和切换装备，购买在整页。
// 已有 > 30 个时分组可折叠：默认只展开装备中那一档和最近新得的那一档，其余收成一行"钻石 · 12"（点开）；分组标题吸顶。
const SIDE_FOLD = 30;
function renderSide() {
  const dw = ensureDrawer(), side = dw.querySelector('.fm-side'), bd = side.querySelector('.fm-sbd'), ft = side.querySelector('.fm-sft'), v = F.view;
  side.querySelector('#fm-side-h').textContent = t('fame_shop_title');
  dw.querySelectorAll('.fm-x').forEach(x => { x.textContent = '✕'; x.setAttribute('aria-label', t('pt_drawer_close')); x.title = t('pt_drawer_close'); });
  dw.querySelectorAll('.fm-pull').forEach(b => { const k = b.dataset.to === 'page' ? 'fm_pull_page' : 'fm_pull_side'; b.setAttribute('aria-label', t(k)); b.title = t(k); });
  const keep = document.activeElement && side.contains(document.activeElement) ? focusSel(document.activeElement) : null, top = bd.scrollTop;
  if (!v) {
    side.querySelector('.fm-col').textContent = ''; ft.replaceChildren();
    if (F.err) { const e = h('div', 'fm-empty'); e.setAttribute('role', 'alert'); e.append(h('p', 'bad', t('fm_load_err'))); const b = h('button', 'btn', t('pt_retry')); b.type = 'button'; b.onclick = () => { F.err = ''; renderDrawer(); load(); }; e.append(b); bd.replaceChildren(e); }
    else bd.replaceChildren(skeleton());
    return;
  }
  const own = v.catalog.filter(c => c.owned), mine = own.filter(qHit);
  side.querySelector('.fm-col').textContent = t('fm_collect', {a: fmt(own.length), b: fmt(v.catalog.length)});
  const out = [], stage = h('section', 'fm-stage'); stage.setAttribute('aria-labelledby', 'fm-cur-h'); stage.append(...renderStage(v)); out.push(stage);
  const sec = h('section', 'fm-mine'); sec.setAttribute('aria-labelledby', 'fm-mine-h');
  const mh = h('h4', null, t('fm_mine')); mh.id = 'fm-mine-h'; sec.append(mh);
  if (!mine.length) sec.append(F.q && own.length ? qEmpty() : h('p', 'fm-sub', t('fm_mine_none')));
  const fold = !F.q && mine.length > SIDE_FOLD;                       // 搜索时各档全展开
  TIER4.forEach(k => {
    const xs = sortCards(mine.filter(c => tier4(c) === k), v); if (!xs.length) return;
    const g = h('div', 'fm-sg k-' + k), open = !fold || F.sideOpen.has(k) || xs.some(c => c.id === v.equipped || showsNew(c));
    const hd = fold ? h('button', 'fm-sgh') : h('h5', 'fm-sgh');
    hd.append(tierBadge(k), h('span', null, tierName(k)), h('small', null, fmt(xs.length)));
    if (fold) { hd.type = 'button'; hd.dataset.fold = k; hd.setAttribute('aria-expanded', String(open)); hd.onclick = () => { if (open) F.sideOpen.delete(k); else F.sideOpen.add(k); if (open) F.sideShut.add(k); renderSide(); const nb = F.dw.querySelector(`.fm-side [data-fold=${k}]`); if (nb) nb.focus({preventScroll: true}); }; }
    g.append(hd);
    if (open && !(fold && F.sideShut.has(k) && !F.sideOpen.has(k))) {
      const ul = h('ul', 'fm-mrow'); xs.forEach(c => ul.append(mineRow(c, v))); g.append(ul);
    } else if (fold) hd.setAttribute('aria-expanded', 'false');
    sec.append(g);
  });
  qAnnounce('side', mine.length);
  out.push(sec);
  bd.replaceChildren(...out);
  bd.scrollTop = top;
  // 底部：去衣橱（整页）。数字 = 现在能买的个数（只在这里和整页的分段上出现）
  const nb = v.catalog.filter(c => c.unlocked && !c.owned).length, go = h('button', 'btn fill fm-go'); go.type = 'button';
  go.append(h('span', null, t('fm_go_wardrobe')), h('small', null, t('fm_go_wardrobe_n', {n: fmt(nb)})));
  go.onclick = () => { if (F.seg === 'owned') F.seg = 'buy'; setMode('page'); };
  ft.replaceChildren(go);
  fit(side);
  if (F.mode !== 'page') watchNew(bd);
  if (keep) { const e = dw.querySelector(keep); if (e) e.focus({preventScroll: true}); }
}
function mineRow(c, v) {
  const eq = c.id === v.equipped, k = tier4(c);
  const li = h('li', 'fm-mli' + (eq ? ' eq' : '')); li.dataset.id = c.id;
  // 已拥有的不试穿（George 2026-12-21）：徽记 = 打开这个称号的详情（解锁路线 + 预览）
  const em = h('button', 'fm-em pv'); em.type = 'button'; em.title = t('hd_open_own', {t: nameOf(c.id)}); em.setAttribute('aria-label', em.title);
  em.onclick = () => showDetail(c.id); em.append(emblem(c.id, 32));
  // 基线 bug #1：「新」织唛原来绝对定位在行左上角，压住称号名首字；改成跟在名字后面的行内标（名字过长先截名字，标不缩）
  const nr = h('div', 'fm-mnr'); nr.append(h('span', 'fm-mnm', nameOf(c.id)));
  const tx = h('div', 'fm-mtx'); tx.append(nr, srcLine(c));
  const b = h('button', 'btn fm-eqb' + (eq ? ' on' : ' fill'), eq ? t('fm_equipped') : t('fm_owned_equip')); b.type = 'button';
  b.setAttribute('aria-label', nameOf(c.id) + '，' + tierName(k) + '，' + (eq ? t('fm_equipped') + '，' + t('fm_unequip_tip') : t('fm_owned_equip')));
  if (eq) { b.setAttribute('aria-pressed', 'true'); b.title = t('fm_unequip_tip'); b.onclick = () => equip('', b); } else b.onclick = () => equip(c.id, b);
  li.append(em, tx, b);
  if (showsNew(c)) { F.sess.add(newKey(c)); li.dataset.new = newKey(c); const k = knot(); k.classList.add('fm-mnew'); nr.append(k); b.setAttribute('aria-label', b.getAttribute('aria-label') + '，' + t('fm_new')); }
  return li;
}

// 侧边栏顶部 = 主角：当前称号槽（称号切换动画 P1 起在这里演；钻石窗口画框、宗师全屏也从这里发起）
function renderStage(v) {
  const out = [], hd = h('h4', null, t('fm_cur')); hd.id = 'fm-cur-h'; out.push(hd);
  const eq = v.equipped && cat(v.equipped), st = v.status;
  const slot = h('div', 'fm-cur' + (eq ? '' : ' none'));
  if (eq) {
    const k = tier4(eq), state = st && st.title === eq.id ? st.state || 'active' : 'active';
    slot.classList.add('k-' + k);
    // 大号缎带 = 成员卡上的同一条
    const rb = h('div', 'fm-mb on fm-curb'); rb.dataset.id = eq.id; rb.append(ribbon(eq.id, {mine: true, state}));
    const meta = h('div', 'fm-curm'), tx = h('div', 'fm-curt');
    const tl = h('p', 'fm-ctier'); tl.append(tierBadge(k, eq.id), h('span', null, tierName(k)));
    const sl = srcLine(Object.assign({}, eq, {owned: true})); if (W.noOrphan) noOrphan(sl.querySelector('.tx'));   // 基线 bug #12：当前称号卡窄列里的来源行
    tx.append(tl, h('h5', 'fm-curn', nameOf(eq.id)), sl);
    meta.append(emblem(eq.id, 64), tx);
    const acts = h('div', 'fm-acts');
    // 已穿上的不再有「试穿」（George 2026-12-21：试穿是给没买的称号用的）
    const off = h('button', 'btn', t('fm_take_off')); off.type = 'button'; off.dataset.act = 'off'; off.onclick = () => equip('', off);
    acts.append(off);
    slot.append(rb, meta, acts);
    if (st && st.title && st.state && st.state !== 'active' && st.state !== 'none') {
      const nm = nameOf(st.title), hn = st.holder ? st.holder.name : '';
      slot.append(h('p', 'fm-status', st.state === 'lost' ? t('fm_status_lost', {t: nm, n: hn || '—'}) : st.state === 'challenging' ? t('fm_status_challenging', {t: nm}) : t('fm_status_contested', {t: nm})));
    }
  } else {
    const rb = h('div', 'fm-curb'); rb.append(ribbon('', {name: t('fm_cur_slot'), chalk: true}));
    slot.append(rb, h('p', 'fm-sub', t('fm_cur_none')));
  }
  out.push(slot);
  return out;
}
// 最接近完成的一条（"任一组"取组内最接近的一项）
function bestReq(c) {
  let best = null, k = -1;
  (c.req || []).forEach(r => { if (r.got) return; const x = r.kind === 'any' ? anyBest(r) : r; if (!x || r.kind === 'hidden') return;
    const need = num(x.need) || 1, have = Math.min(need, num(x.have) || 0), f = have / need; if (need > 1 && f > k) { k = f; best = {have, need}; } });
  return best;
}
const anyBest = r => (r.of || []).reduce((a, x) => (!a || (num(x.have) || 0) / (num(x.need) || 1) > (num(a.have) || 0) / (num(a.need) || 1) ? x : a), null);
function seamProg(have, need) {
  const pr = h('span', 'pg'); const w = 56, k = need ? have / need : 0, x = 2 + (w - 12) * k;
  const s = sv('svg', {viewBox: `0 0 ${w} 8`, width: w, height: 8, class: 'fm-seamp', 'aria-hidden': 'true'}, pr);
  sv('line', {x1: 2, y1: 4, x2: w - 2, y2: 4, class: 'todo'}, s); sv('line', {x1: 2, y1: 4, x2: x.toFixed(1), y2: 4, class: 'done'}, s);
  if (W.RECAP && k < 1) RECAP.needleHead(s, x, 4, .7);
  pr.append(h('small', null, big(have) + ' / ' + big(need)));
  return pr;
}
function focusSel(el) {
  if (el.dataset.seg) return `.fm-seg [data-seg=${el.dataset.seg}]`;
  if (el.dataset.tf) return `.fm-tf [data-tf=${el.dataset.tf}]`;
  if (el.dataset.act) return `.fm-acts [data-act=${el.dataset.act}]`;
  if (el.classList.contains('fm-x')) return (el.closest('.fm-side') ? '.fm-side' : '.fm-panel') + ' .fm-x';
  if (el.classList.contains('fm-go')) return '.fm-go';
  const c = el.closest('[data-id]');
  const pre = el.closest('.fm-side') ? '.fm-side' : '.fm-panel';
  if (c) return `${pre} [data-id="${CSS.escape(c.dataset.id)}"] ${el.tagName.toLowerCase()}${el.className && typeof el.className === 'string' ? '.' + [...el.classList].join('.') : ''}`;
  return null;
}
function skeleton() {
  const s = h('div', 'fm-skel'); s.setAttribute('aria-busy', 'true'); s.setAttribute('aria-label', t('pt_loading'));
  for (let i = 0; i < 6; i++) s.append(h('div', 'fm-sk'));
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
  F.dw.querySelector('.fm-main').scrollTop = 0;
  renderDrawer();
  const sg2 = F.dw.querySelector('.fm-seg'), pill = sg2.querySelector('.fm-pill');
  if (prevX != null) { pill._x = prevX; placePill(sg2, true); }
  const grid = F.dw.querySelector('.fm-grid');
  if (lvl() === 'full') grid.animate([{opacity: 0}, {opacity: 1}], {duration: D().fold, easing: 'linear'});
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
// 卡片（横排档案版式，PLAN §3.1"卡片解剖"）：档位徽记 + 档位名 → 纹章 40 + 名字 + 来源行 / 条件 → 价格 + 一个按钮。
// 称号主色只在纹章（和钻石 / 宗师徽记的色标）上；卡上没有满幅彩色横幅。已穿上那张卡边 = --gwen 平针（全页只有它和当前称号槽）。
function card(c, v) {
  const s = segOf(c), owned = c.owned, eq = c.id === v.equipped, bal = v.balance || 0, k = tier4(c);
  const el = h('article', 'fm-card s-' + s + ' t-' + c.rarity + ' k-' + k + (eq ? ' eq' : '')); el.dataset.id = c.id;
  el.setAttribute('aria-label', nameOf(c.id) + '，' + tierName(k) + (eq ? '，' + t('fm_equipped') : ''));
  const ct = h('div', 'fm-ct'); ct.append(tierBadge(k, s === 'locked' ? '' : c.id), h('span', 'fm-tn', tierName(k)));
  el.append(ct);
  if (showsNew(c)) { F.sess.add(newKey(c)); el.dataset.new = newKey(c); el.append(knot()); el.setAttribute('aria-label', el.getAttribute('aria-label') + '，' + t('fm_new')); }
  const cm = h('div', 'fm-cm');
  // 整张卡可点（已拥有 / 可购买 / 进行中都行）→ 称号详情页（fame_detail.js：左试穿、右解锁路线）。试穿从纹章挪进了详情页。
  // 卡上的按钮（买下 / 穿上 / 展开条件）照旧各管各的，叠在这层上面
  const op = h('button', 'fm-open'); op.type = 'button'; op.setAttribute('aria-label', t(c.owned ? 'hd_open_own' : 'hd_open', {t: nameOf(c.id)}));
  op.onclick = () => openDetail(c.id, op);
  el.prepend(op);
  const em = h('span', 'fm-em');
  em.append(emblem(c.id, 40, s === 'locked'));
  const cx = h('div', 'fm-cx'); cx.append(h('h5', 'fm-nm', nameOf(c.id)));
  cm.append(em, cx); el.append(cm);
  if (s === 'locked') {
    const req = c.req || [], ul = h('ul', 'fm-req'), open = F.condOpen.has(c.id) || req.length <= 3;
    ul.setAttribute('aria-label', t('fm_conds'));
    req.forEach((r, i) => { if (!open && i >= 3) return; ul.append(reqRow(r)); });
    cx.append(ul);
    if (req.length > 3) {
      const b = h('button', 'fm-more', open ? t('fm_conds_less') : t('fm_conds_more', {n: req.length - 3})); b.type = 'button'; b.setAttribute('aria-expanded', String(open));
      b.onclick = () => { if (open) F.condOpen.delete(c.id); else F.condOpen.add(c.id); renderDrawer(); const nb = F.dw.querySelector(`.fm-grid [data-id="${CSS.escape(c.id)}"] .fm-more`); if (nb) nb.focus({preventScroll: true}); };
      cx.append(b);
    }
    const pr = h('div', 'fm-buy'); pr.append(price(c.price)); el.append(pr);
    return el;
  }
  cx.append(srcLine(c));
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
  const any = r.kind === 'any' && Array.isArray(r.of) && r.of.length, best = any ? anyBest(r) : r;
  const got = !!(r.got || (any && r.of.some(x => x.got)));
  const li = h('li', 'fm-rq' + (got ? ' got' : '') + (any ? ' any' : ''));
  const name = x => (zh() ? x.zh : x.en) || x.en || x.zh || '';
  const lab = any ? t('fm_any', {x: r.of.map(x => x.kind === 'hidden' ? t('fm_req_hidden') : name(x)).join(' / ')}) : r.kind === 'hidden' ? t('fm_req_hidden') : name(r);
  const jump = !any && (r.kind === 'family' || r.kind === 'ach') && r.id;
  const inner = jump ? h('button', 'fm-rqb') : h('span', 'fm-rqb');
  if (jump) { inner.type = 'button'; inner.onclick = () => openAch(r.id, inner); inner.title = t('fm_req_open'); }
  else if (any) inner.title = lab;
  // 已满足 = 两针勾（--gwen）；未满足 = 粉笔空针眼
  const tk = sv('svg', {viewBox: '0 0 14 14', class: 'fm-tk' + (got ? ' on' : ''), 'aria-hidden': 'true'});
  if (got) { sv('path', {d: 'M2.5 7.5 5.5 10.5', class: 's1'}, tk); sv('path', {d: 'M5.5 10.5 11.5 3.5', class: 's2'}, tk); } else sv('circle', {cx: 7, cy: 7, r: 4.2, class: 'eye'}, tk);
  inner.append(tk, h('span', 'nm', lab));
  const need = num(best && best.need) || 1, have = got && any ? need : Math.min(need, num(best && best.have) || 0);
  if (need > 1) inner.append(seamProg(have, need));
  li.append(inner);
  li.setAttribute('aria-label', lab + '，' + (got ? t('fm_req_done') : need > 1 ? big(have) + ' / ' + big(need) : t('fm_req_todo')));
  return li;
}
// 点条件行 → 针织成就详情叠在上面（最多两层）：抽屉先收到下面（不可见、不可聚焦），针织成就关掉后回来，焦点回到被点的条件行（T24）
function openAch(id, btn, back) {
  if (!W.SW) return;
  F.under = true; F.dw.classList.add('under'); F.underFrom = btn;
  if (W.FDET) FDET.suspend();                         // 去针织成就：外框先换回当前装备，回来再换上（PM r2 第 7 条）
  SW.openAch(id, back ? {back} : undefined);
}
function openSW(o, btn, back) {                       // 详情区「去针织成就看」的非成就类（计数 / 彩蛋）：打开针织成就首页 / 对应分类
  if (!W.SW) return;
  F.under = true; F.dw.classList.add('under'); F.underFrom = btn;
  if (W.FDET) FDET.suspend();
  SW.open(Object.assign({}, o, back ? {back} : {}));
}
// 从别处（针织成就「这枚徽章能解锁的名人堂称号」）直接打开某个称号的详情页
async function showDetail(id) {
  if (!F.view) await load();
  const c = cat(id); if (!c) return;
  if (F.q && !qHit(c)) { clearQ(); if (F.dw && !F.dw.hidden) renderDrawer(); }   // 从别处跳来的称号不在搜索结果里：先清掉搜索
  if (W.SW && SW.isOpen && SW.isOpen()) SW.close();
  const seg = segOf(c);
  if (!F.dw || F.dw.hidden || !F.dw.classList.contains('on')) openDrawer(seg === 'owned' ? 'buy' : seg, ensureEntry());
  else if (F.mode !== 'page') setMode('page', {instant: true});
  if (F.seg !== seg) { F.seg = seg; F.tf.clear(); renderDrawer(); }
  openDetail(id, ensureEntry());
}
function openDetail(id, opener) {
  if (!W.FDET) return;
  const ids = F.dw ? [...F.dw.querySelectorAll('.fm-panel .fm-grid .fm-card[data-id]')].map(e => e.dataset.id) : [];
  FDET.open(id, [...new Set(ids)], opener);
}
document.addEventListener('sw:change', e => {
  if (e.detail && e.detail.open === false && F.under && F.dw) {
    F.under = false; F.dw.classList.remove('under');
    if (W.FDET) FDET.resume();
    if (F.dw.classList.contains('on')) inertTrack(true);        // 针织成就关掉时会放开 #track：整页还开着就再锁上
    const b = F.underFrom; F.underFrom = null; if (b && b.isConnected) b.focus({preventScroll: true});
  }
});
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
    const det = W.FDET && FDET.isOpen() ? FDET.buyTarget() : null;
    const nc = det ? null : F.dw.querySelector(`.fm-card[data-id="${CSS.escape(c.id)}"]`);
    if (det) {
      if (lvl() === 'full' && flyFrom && det.price) COIN.fly(flyFrom, det.price, {size: 28}).then(() => { if (det.box.isConnected) sewRing(det.box, {dur: D().ringSm, color: 'var(--gwen)'}); });
      if (det.btn) det.btn.focus({preventScroll: true});
    }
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
  if (!F.dw || F.dw.hidden || !F.dw.classList.contains('on')) openDrawer('owned', ensureEntry()); else if (F.mode === 'page') setMode('side', {keepFocus: true});
  const k = tier4(cat(id)); F.sideOpen.add(k); F.sideShut.delete(k); renderSide();
  const r = F.dw.querySelector(`.fm-side .fm-mli[data-id="${CSS.escape(id)}"]`); if (!r) return;
  r.scrollIntoView({block: 'nearest'}); r.querySelector('.fm-eqb').focus({preventScroll: true});
}
async function equip(id, btn) {
  if (id && F.view && id === F.view.equipped) return;          // 点已经穿着的那件 = 无操作（PLAN §4.7 第 3 条）
  if (W.EQUIP) EQUIP.finish();
  if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
  try {
    const r = await api('fame_equip', {id});
    // 过场只在当前看得见的那一层演（PLAN §4.9 风险①）：侧边栏 = 当前称号槽；整页 = 页头的小缎带。另一层渲染时直接是终态。
    const pg = F.mode === 'page', host = surf();
    const slotOf = s0 => s0 && s0.querySelector(pg ? '.fm-pgcur' : '.fm-cur');
    const s1 = slotOf(host), old = s1 ? (pg ? [s1.querySelector('.fm-pgrb')] : [s1.querySelector('.fm-curb'), s1.querySelector('.fm-curm')]) : [];
    const burst = !!(W.EQUIP && W.MO && MO.now() - EQUIP._S.last < (D().eqBurst || 1200));
    const render = () => {
      setView(r.view); F.pendingEquip = id;
      renderDrawer();
      const s2 = slotOf(surf()), q = id && CSS.escape(id);
      return {ribbon: s2 && s2.querySelector(pg ? '.fm-pgrb' : '.fm-curb'), info: s2 && !pg ? [s2.querySelector(id ? '.fm-curm' : '.fm-sub')] : [],
        btn: q && surf().querySelector(`[data-id="${q}"] .fm-buy .btn, .fm-mli[data-id="${q}"] .fm-eqb`)};
    };
    const msg = id ? t('fm_equipped_toast', {t: nameOf(id)}) : t('fm_unequipped');
    if (W.EQUIP && host) EQUIP.play({host, old, render, kind: id ? 'put' : 'off', say: lvl() === 'off' ? msg : ''});
    else render();
    // 焦点：从卡片 / 行穿上 = 留在它的按钮上；卸下 = 回到这一层的第一个控件
    const S0 = surf(), cb = id && S0 && S0.querySelector(`[data-id="${CSS.escape(id)}"] .fm-buy .btn, [data-id="${CSS.escape(id)}"] .fm-eqb`);
    if (cb) cb.focus({preventScroll: true});
    else if (!id) focusFirst();
    if (W.toast && lvl() !== 'off') toast(msg);
    // 窗口：穿上任何档位都演一次整窗画框收拢，和「试穿」一致（George 2026-12-21：试穿有收拢、直接穿上没有，很奇怪）。
    // 卸下、连点窗口内（§4.7 第 2 条）只换常驻滚边
    if (W.TFRAME) {
      if (id && cat(id) && !burst) TFRAME.show(id, {name: nameOf(id), info: plateInfo(cat(id)), rest: F.tryId || id, trigger: 'equip', say: t('tf_say_equip', {t: nameOf(id)})});
      else TFRAME.rest(F.tryId || id || '');
    }
    PARTYUI.load();                              // 成员卡上的缎带 / 横幅随后更新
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
function layer() { if (F.dlg) return F.dlg.el; if (!F.dw || F.dw.hidden || !F.dw.classList.contains('on') || F.under || higher()) return null; return surf(); }
document.addEventListener('keydown', e => {
  const L = layer(); if (!L) return;
  const qi = document.activeElement && document.activeElement.closest && document.activeElement.closest('.fm-qs') ? document.activeElement : null;
  if (e.key === 'Escape' && qi && !F.dlg && (e.isComposing || F.qComp)) return;                     // 输入法拼字中的 Esc 归输入法
  // Esc 顺序（UI skill §5.14）：确认框 → 详情页 → 清空搜索（焦点在哪都算）→ 退整页 / 关抽屉
  if (e.key === 'Escape' && !F.dlg && !(W.FDET && FDET.isOpen()) && (F.q || (qi && qi.value))) { e.preventDefault(); e.stopImmediatePropagation(); clearQ(); renderDrawer(); if (qi) qi.focus({preventScroll: true}); return; }
  if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); if (F.dlg) F.dlg.close(false); else if (W.FDET && FDET.isOpen()) FDET.close(); else if (F.mode === 'page') setMode('side'); else closeDrawer(); return; }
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
document.addEventListener('nav:change', e => { if (!e.detail) return; if (e.detail.page === 'party') { load(); MO.wait(0).then(replay); } else { leave(); if (W.FDET) FDET.close({instant: true}); } });
document.addEventListener('i18n:applied', () => { if (F.dw) F.dw.querySelectorAll('.fm-qs').forEach(qText); renderEntry(); if (F.dw && !F.dw.hidden) renderDrawer(); if (!F.view && !F.loading) load(); });
if (W.PARTYUI) PARTYUI.onMembers = onMembers;

const css = document.createElement('style');
css.textContent = `
/* ---- 入口（组排页头右侧，蝴蝶结 = 属于你的称号） ---- */
#pt .pt-head{align-items:center}
.fm-entry{position:relative;margin-left:auto;display:inline-flex;align-items:center;gap:8px;padding:6px 12px 6px 8px;border-radius:var(--r-md);background:var(--surface-1);
  box-shadow:inset 0 0 0 1px var(--line-strong);color:var(--text);text-align:left;transition:box-shadow var(--d-fast) var(--ease-out),background var(--d-fast) var(--ease-out)}
.fm-entry .fm-ebow{display:grid;place-items:center;width:24px;height:22px}
.fm-etx{display:flex;flex-direction:column;gap:2px}
.fm-etx b{font:var(--fw-semibold) var(--fs-lg)/1.2 var(--sans)}
:lang(en) .fm-etx b{letter-spacing:.02em}
.fm-etx small{font-size:var(--fs-xs);line-height:1.2;color:var(--muted)}
@media (hover:hover) and (pointer:fine){.fm-entry:hover{box-shadow:inset 0 0 0 1px var(--gwen-hi);background:var(--surface-2)}}
.fm-entry:active{transform:scale(.97)}
.fm-entry:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fm-knot{position:absolute;right:-6px;top:-6px;display:inline-flex;align-items:center;gap:2px;height:16px;padding:0 5px 0 2px;border-radius:8px;background:var(--surface-3);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--stitch-pink) 50%,transparent)}
.fm-knot svg{width:12px;height:12px;overflow:visible}.fm-knot .kn,.fm-new .kn{fill:var(--stitch-pink)}.fm-knot .tl,.fm-new .tl{stroke:var(--stitch-pink);stroke-width:1.2;fill:none;stroke-linecap:round}
.fm-knot b{font:700 var(--fs-xs)/1 var(--sans);color:var(--stitch-pink);font-variant-numeric:tabular-nums}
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
.fm-frame rect{fill:none}
.fm-frame.chalk rect{stroke:var(--chalk);stroke-width:1.3;stroke-dasharray:.1 3;stroke-linecap:round}
.fm-rb.s-contested .rc-rib,.fm-rb.s-challenging .rc-rib{opacity:.7}
.fm-tag{flex:none;font-size:var(--fs-xs);line-height:1;padding:3px 6px;border-radius:var(--r-sm);color:var(--muted);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--chalk) 70%,transparent);background:var(--surface-3)}
.fm-rb.s-lost .rc-rib .f,.fm-rb.s-lost .rc-rib .rc-mk,.fm-rb.s-lost .rc-rib::before,.fm-rb.s-lost .rc-rib::after{opacity:.62}
.fm-rb.s-lost .rc-rib.t-T3 .fm-strike{right:6px}
.fm-strike{position:absolute;left:6px;right:14px;top:calc((var(--rh) - 3px) / 2 - .5px);height:1.2px;background:var(--text-2);transform-origin:0 50%;z-index:2;pointer-events:none}
.fm-rb.mine .fm-strike{left:10px}
.fm-rb.chalk .rc-rib .f{background:transparent;border-color:transparent;color:var(--muted);background-image:none}
.fm-rb.chalk .rc-rib::before{background:transparent;box-shadow:none}
.fm-rb.chalk .rc-rib::after{display:none}
/* ---- 单挑卡（E.11；分镜 §5.2） ---- */
#pt-duels{display:flex;flex-direction:column;gap:12px;margin:0 0 16px}
#pt-duels[hidden]{display:none}
.fm-duel{position:relative;padding:12px 16px 16px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fm-dhd{display:flex;align-items:center;gap:8px}
.fm-dhd h4{font:var(--fw-semibold) var(--fs-xl)/1.3 var(--sans);color:var(--text);min-width:0}
.fm-how{width:20px;height:20px;border-radius:50%;font-size:var(--fs-xs);color:var(--muted);box-shadow:inset 0 0 0 1px var(--line-strong);flex:none}
.fm-dtag{margin-left:auto;font-size:var(--fs-xs);line-height:1;padding:3px 6px;border-radius:var(--r-sm);color:var(--silver);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--silver) 55%,transparent)}
.fm-rule{margin:8px 0 0;font-size:var(--fs-md);line-height:1.65;color:var(--text)}
.fm-vs{display:grid;grid-template-columns:minmax(0,1fr) minmax(64px,140px) minmax(0,1fr);align-items:center;gap:12px;margin-top:12px}
.fm-side{display:flex;align-items:center;gap:12px;min-width:0}
.fm-side:last-child{flex-direction:row-reverse;text-align:right}
.fm-side:last-child .fm-stx{align-items:flex-end}
.fm-stx{display:flex;flex-direction:column;gap:4px;min-width:0}
.fm-stx .nm{font:var(--fw-semibold) var(--fs-xl)/1.2 var(--sans);color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fm-stx .nm.me{color:var(--gwen-hi)}
.fm-stx .sk{font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums}
.fm-stx .dl{font:var(--fw-semibold) var(--fs-md)/1 var(--sans);font-variant-numeric:tabular-nums}
.fm-stx .dl.up{color:var(--ok)}.fm-stx .dl.down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}.fm-stx .dl.zero{color:var(--muted)}
.fm-mid{position:relative;height:28px;display:grid;place-items:center}
.fm-line{position:absolute;left:0;right:0;top:7px;width:100%;height:14px}
.fm-line line{stroke:var(--silver);stroke-width:1.2;vector-effect:non-scaling-stroke}
.fm-nd{position:relative;display:grid;place-items:center;padding:0 2px}
.fm-pot{position:absolute;top:30px;left:50%;transform:translateX(-50%);display:inline-flex;align-items:center;gap:4px;font:var(--fw-semibold) var(--fs-sm)/1 var(--sans);color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap}
.fm-pot.paid{color:var(--muted)}.fm-pot.paid .coin{opacity:.55}.fm-pot.paid small{font:var(--fw-medium) var(--fs-xs)/1 var(--sans);color:var(--muted)}
.fm-dmore{font-size:var(--fs-sm);color:var(--muted);margin:8px 0 0}
.fm-dft{margin-top:20px;display:flex;flex-direction:column;gap:6px}
.fm-lock,.fm-note{font-size:var(--fs-sm);color:var(--muted);margin:0;font-variant-numeric:tabular-nums}
.fm-res{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 12px;font-size:var(--fs-md);color:var(--text);margin:0}
.fm-res b{font-weight:var(--fw-semibold)}
.fm-sc{font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums}
.fm-btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:4px}
.fm-btns .btn,.fm-dw .btn,.fm-dlg .btn{--c:var(--gwen)}
.fm-merr{font-size:var(--fs-sm);color:color-mix(in srgb,var(--danger) 86%,var(--text));margin:0;min-height:0}
.fm-merr:empty{display:none}
.fm-seam{width:100%;height:8px;overflow:visible}
.fm-seam .ln{stroke:var(--silver);stroke-width:1.6;stroke-linecap:round;stroke-dasharray:6 4;vector-effect:non-scaling-stroke}
.fm-duel .fm-dlace{position:absolute;left:12px;right:12px;bottom:-5px;width:calc(100% - 24px)}
.fm-duel.s-void .fm-vs{opacity:.7}
/* ---- 名人堂整页"衣橱"（R-004 P0；PLAN §3.1）：页头 → 信息条 → 左栏当前称号（主角）+ 右栏筛选条 / 四档卡片 ---- */
/* ---- 名人堂：侧边栏（已有）⇄ 整页衣橱（购买）；R-004 P0 ---- */
.fm-dw{position:absolute;inset:0;z-index:7;overflow:hidden}
.fm-dw[hidden]{display:none}
.fm-dw.under{visibility:hidden}
.fm-dw [hidden]{display:none!important}
.fm-scrim{position:absolute;inset:0;background:color-mix(in srgb,var(--bg-deep) 60%,transparent)}
/* 侧边栏：左缘一道布边（虚线平针）+ 一块拉片；拉片 = "这里能拉开"（裁缝的拉片 / 布边，不靠文字） */
.fm-side{position:absolute;z-index:1;align-items:stretch;right:0;top:0;bottom:0;width:min(440px,calc(100% - 56px));display:flex;flex-direction:column;background:var(--surface-3);box-shadow:-20px 0 48px rgba(0,0,0,.45)}
.fm-side::before{content:"";position:absolute;left:3px;top:0;bottom:0;border-left:1.2px dashed var(--silver-lo);pointer-events:none}
.fm-pull{position:absolute;top:50%;z-index:5;width:24px;height:80px;margin-top:-40px;padding:4px 0;display:grid;place-items:center;cursor:grab;touch-action:none;
  transition:transform var(--d-fast) var(--ease-out)}
.fm-pull svg{width:16px;height:64px;overflow:visible}
.fm-pull .pf{fill:var(--surface-3);stroke:var(--line-strong);stroke-width:1.2}
.fm-pull .ps{stroke:var(--silver);stroke-width:1.3;stroke-dasharray:3 2.4;stroke-linecap:round}
.fm-pull .pk{fill:var(--silver)}
.fm-side > .fm-pull{left:-20px}
.fm-panel > .fm-pull{left:0}
.fm-panel > .fm-pull svg{transform:scaleX(-1)}
.fm-panel > .fm-pull::after{content:"";position:absolute;left:0;top:4px;bottom:4px;border-left:1.2px dashed var(--silver-lo)}
@media (hover:hover) and (pointer:fine){.fm-side > .fm-pull:hover{transform:translateX(-3px)}.fm-panel > .fm-pull:hover{transform:translateX(3px)}.fm-pull:hover .pf{stroke:var(--silver)}}
.fm-dw.dragging,.fm-dw.dragging *{cursor:grabbing!important;user-select:none}
.fm-shd{flex:none;display:flex;align-items:center;gap:12px;padding:16px 20px 12px 24px;border-bottom:1px solid var(--line)}
.fm-shd h3{font:var(--fw-semibold) var(--fs-3xl)/1.3 var(--display);color:var(--text);white-space:nowrap}
:lang(en) .fm-shd h3{letter-spacing:.06em}
.fm-shd .fm-col{margin-left:auto;font-size:var(--fs-sm);color:var(--muted)}
.fm-sbd{flex:1;min-height:0;overflow:auto;padding:16px 20px 20px 24px;display:flex;flex-direction:column;gap:20px;overscroll-behavior:contain}
.fm-sft{flex:none;padding:12px 20px 16px 24px;border-top:1px solid var(--line)}
.fm-go{width:100%;justify-content:space-between;display:flex;align-items:center;gap:8px;padding:9px 14px;font-size:var(--fs-lg)}
.fm-go small{font-size:var(--fs-sm);opacity:.85}
/* 整页：盖在侧边栏上面；侧边栏模式下藏起（hidden），切换时左缘从侧边栏左缘走到 0 */
.fm-panel{position:absolute;inset:0;z-index:2;align-items:stretch;display:flex;flex-direction:column;background:var(--bg);color:var(--text);overflow:hidden;box-shadow:-20px 0 48px rgba(0,0,0,.45)}
.fm-in{flex:1;min-height:0;width:100%;max-width:2240px;margin:0 auto;display:flex;flex-direction:column}
.fm-hd{flex:none;display:flex;align-items:center;gap:16px;min-height:56px;padding:8px 24px 0 32px}
.fm-hdt{display:flex;align-items:baseline;gap:12px;min-width:0;flex:1}
.fm-hd h3{font:var(--fw-semibold) 24px/1.25 var(--display);color:var(--text);white-space:nowrap}
:lang(en) .fm-hd h3{letter-spacing:.06em}
.fm-hsub{font-size:var(--fs-sm);color:var(--muted);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fm-hst{display:flex;align-items:center;gap:16px;flex:none;font-size:var(--fs-md);color:var(--text-2)}
.fm-pgcur{display:inline-flex;align-items:center;gap:8px;min-height:32px;max-width:260px;padding:2px 8px 2px 10px;border:0;border-radius:var(--r-sm);background:transparent;color:var(--text-2);font:inherit;font-size:var(--fs-sm);cursor:pointer;
  transition:background-color var(--d-fast) var(--ease-out)}
.fm-pgcur:hover{background:var(--surface-2)}
.fm-pgcur:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fm-pgl{flex:none;color:var(--muted)}
.fm-pgrb{position:relative;min-width:0;display:inline-flex;align-items:center}
.eq-ghost{will-change:opacity,transform}
.fm-col{font-variant-numeric:tabular-nums}
.fm-bal{display:inline-flex;align-items:center;gap:5px}.fm-bal b{font:var(--fw-semibold) var(--fs-md)/1 var(--mono);color:var(--text)}
.fm-irow{flex:none;display:flex;align-items:center;gap:16px;padding:2px 24px 10px 32px;border-bottom:1px solid var(--line)}
.fm-info{flex:1;min-width:0;margin:0;font:var(--fs-sm)/1.4 var(--mono);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fm-qs{flex:none}
.fm-qs[data-q=side]{padding:12px 20px 0 24px}
.fm-q{display:flex;align-items:center;gap:6px;height:32px;padding:0 4px 0 10px;border-radius:var(--r-md);background:var(--surface-1);border:1px solid var(--line);color:var(--muted);transition:border-color var(--d-fast) var(--ease-out)}
.fm-qs[data-q=page] .fm-q{width:260px}
.fm-q:focus-within{border-color:var(--line-strong);color:var(--text-2)}
.fm-qi svg{display:block;width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round}
.fm-q input{flex:1;min-width:0;height:100%;border:0;outline:0;background:none;color:var(--text);font:inherit;font-size:var(--fs-md)}
.fm-q input::placeholder{color:var(--muted)}
.fm-q input::-webkit-search-cancel-button{display:none}
.fm-qx{flex:none;width:24px;height:24px;border:0;border-radius:var(--r-sm);background:none;color:var(--muted);font-size:var(--fs-sm);cursor:pointer}
.fm-qx[hidden]{display:none}
@media (hover:hover) and (pointer:fine){.fm-qx:hover{color:var(--text);background:var(--surface-2)}}
/* 当前称号槽（侧边栏顶部；称号切换动画的舞台，P1 起） */
.fm-stage{display:flex;flex-direction:column;gap:10px}
.fm-stage h4,.fm-mine h4{font:var(--fw-semibold) var(--fs-md)/1.3 var(--sans);color:var(--text-2);margin:0}
.fm-cur{position:relative;display:flex;flex-direction:column;gap:14px;padding:16px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fm-cur.none{background:transparent;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--chalk) 40%,transparent)}
.fm-curb{display:flex;min-width:0}
.fm-curb .fm-rb{max-width:100%}
.fm-curm{display:flex;align-items:center;gap:14px;min-width:0}
.fm-curt{display:flex;flex-direction:column;gap:4px;min-width:0;flex:1 1 auto}   /* 品鉴师复验：原来按名字宽收缩到约 106px，来源行断在词中间、右边空着 */
.fm-ctier{display:flex;align-items:center;gap:6px;margin:0;font-size:var(--fs-sm);color:var(--text-2)}
.fm-cur .fm-srcb .tx{white-space:normal}
.fm-curn{font-size:18px;line-height:1.3;font-weight:var(--fw-semibold);color:var(--text);margin:0;overflow-wrap:anywhere}
.fm-acts{display:flex;gap:8px}
.fm-acts .btn{flex:1;justify-content:center;padding:6px 12px;font-size:var(--fs-md)}
/* 已有称号：按档分组，> 30 个时分组可折叠，分组标题吸顶 */
.fm-mine{display:flex;flex-direction:column;gap:8px}
.fm-sg{display:flex;flex-direction:column}
.fm-sgh{position:sticky;top:-16px;z-index:2;display:flex;align-items:center;gap:8px;width:100%;margin:0;padding:8px 0 6px;background:var(--surface-3);font:var(--fw-semibold) var(--fs-md)/1.3 var(--sans);color:var(--text);text-align:left}
.fm-sgh small{font:var(--fs-sm) var(--mono);color:var(--muted)}
button.fm-sgh::after{content:"";margin-left:auto;width:7px;height:7px;border-right:1.5px solid var(--muted);border-bottom:1.5px solid var(--muted);transform:rotate(45deg) translate(-2px,-2px);transition:transform var(--d-fast) var(--ease-out)}
button.fm-sgh[aria-expanded=false]::after{transform:rotate(-45deg)}
.fm-mrow{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px}
.fm-mli{position:relative;display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:10px;min-height:52px;padding:4px 6px 4px 2px;border-radius:var(--r-md)}
@media (hover:hover) and (pointer:fine){.fm-mli:hover{background:var(--surface-1)}}
.fm-mli.eq{background:var(--surface-1)}
.fm-mli.eq::after{content:"";position:absolute;inset:2px;border-radius:calc(var(--r-md) - 2px);border:1.2px dashed var(--gwen);pointer-events:none}
.fm-mli .fm-em{width:36px;height:36px;margin:0}
.fm-mtx{display:flex;flex-direction:column;gap:0;min-width:0}
.fm-mnm{font-size:var(--fs-lg);line-height:1.35;font-weight:var(--fw-semibold);color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fm-mtx .fm-srcb{min-height:20px;padding:0 4px}
.fm-eqb{padding:5px 12px;font-size:var(--fs-sm);position:relative;z-index:1}
.fm-eqb.on{box-shadow:inset 0 0 0 1px var(--gwen)}
.fm-mnr{display:flex;align-items:center;gap:6px;min-width:0}
.fm-mnr .fm-mnm{min-width:0}
.fm-mnr .fm-new{flex:none}
/* 右栏 */
.fm-main{flex:1;min-height:0;overflow:auto;padding:0 24px 32px 32px;display:flex;flex-direction:column;gap:16px;overscroll-behavior:contain}
.fm-bar{position:sticky;top:0;z-index:4;display:flex;flex-wrap:wrap;align-items:center;gap:12px 20px;padding:16px 0 12px;background:var(--bg)}
.fm-debt{display:flex;align-items:center;gap:12px;justify-content:space-between;margin-top:16px;padding:8px 12px;border-radius:var(--r-md);font-size:var(--fs-md);line-height:1.5;color:var(--text);
  background:color-mix(in srgb,var(--warn) 12%,var(--surface-3));box-shadow:inset 3px 0 0 var(--warn)}
.fm-debt + .fm-bar{padding-top:8px}
.fm-seg{position:relative;display:grid;grid-template-columns:repeat(3,auto);padding:3px;border-radius:var(--r-md);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fm-pill{position:absolute;left:0;top:3px;bottom:3px;border-radius:calc(var(--r-md) - 3px);background:var(--surface-2);box-shadow:inset 0 -2px 0 var(--gwen-hi)}
.fm-seg button{position:relative;z-index:1;height:34px;padding:0 16px;display:flex;align-items:center;justify-content:center;gap:6px;font-size:var(--fs-md);color:var(--muted);border-radius:calc(var(--r-md) - 3px);transition:color var(--d-fast) var(--ease-out)}
:lang(zh) .fm-seg button span{letter-spacing:.15em}
.fm-seg button[aria-selected=true]{color:var(--text)}
.fm-seg small{font:var(--fs-xs) var(--mono);color:var(--muted)}
.fm-tf{display:flex;flex-wrap:wrap;gap:6px}
.fm-tfb{display:inline-flex;align-items:center;gap:6px;height:30px;padding:0 10px 0 8px;border-radius:var(--r-md);font-size:var(--fs-sm);color:var(--muted);box-shadow:inset 0 0 0 1px var(--line);transition:color var(--d-fast) var(--ease-out),box-shadow var(--d-fast) var(--ease-out)}
.fm-tfb[aria-pressed=true]{color:var(--text);background:var(--surface-2);box-shadow:inset 0 0 0 1px var(--line-strong)}
@media (hover:hover) and (pointer:fine){.fm-tfb:hover{color:var(--text-2);box-shadow:inset 0 0 0 1px var(--line-strong)}}
.fm-tfb:active{transform:scale(.97)}
.fm-grid{display:flex;flex-direction:column;gap:28px}
.fm-tier > h5{display:flex;align-items:center;gap:8px;margin:0 0 12px;font:var(--fw-semibold) var(--fs-lg)/1.3 var(--sans);color:var(--text)}
.fm-tier > h5::after{content:"";flex:1;height:1px;background:var(--line);margin-left:4px}
.fm-tier > h5 small{font:var(--fs-sm) var(--mono);color:var(--muted)}
:lang(zh) .fm-tier > h5 > span{letter-spacing:.12em}
.fm-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(272px,1fr));gap:12px}
/* 档位徽记：形状一形一义（灰度下靠剪角数 / 色标 / 双线分开），颜色 = 档位色；钻石 / 宗师的色标 = 称号主色 */
.fm-tb{width:20px;height:14px;flex:none;overflow:visible;--k:var(--tier-iron)}
.fm-tb.k-T2{--k:var(--tier-plat)}.fm-tb.k-T1{--k:var(--tier-dia)}.fm-tb.k-T0{--k:var(--tier-master)}
.fm-tb .o{fill:color-mix(in srgb,var(--k) 22%,transparent);stroke:var(--k);stroke-width:1.3;stroke-linejoin:round}
.fm-tb .st{stroke:var(--tc,var(--k));stroke-width:2.4;stroke-linecap:round}
.fm-tb .in{fill:none;stroke:var(--k);stroke-width:.8;stroke-linejoin:round;opacity:.8}
/* 卡片 */
.fm-card{position:relative;display:flex;flex-direction:column;gap:10px;padding:12px 14px 12px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line);transition:background var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){.fm-card:not(.s-locked):hover{background:var(--surface-2)}}
.fm-card.s-locked{background:transparent;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--chalk) 40%,transparent)}
.fm-card.eq{box-shadow:inset 0 0 0 1px var(--line)}
.fm-card.eq::after{content:"";position:absolute;inset:3px;border-radius:calc(var(--r-lg) - 3px);border:1.2px dashed var(--gwen);pointer-events:none}
.fm-card:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
/* 整张卡 = 打开详情页的按钮（.fm-open 铺满卡片垫在最下层）；卡上的文字让点击穿下去，卡里自己的按钮照旧能点 */
.fm-open{position:absolute;inset:0;z-index:0;padding:0;border:0;background:transparent;border-radius:inherit;cursor:pointer}
.fm-open:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fm-card > :not(.fm-open):not(.fm-new){position:relative;z-index:1;pointer-events:none}
.fm-card :is(button,a,[tabindex]):not(.fm-open){pointer-events:auto}
@media (hover:hover) and (pointer:fine){.fm-card.s-locked:hover{background:color-mix(in srgb,var(--surface-1) 60%,transparent)}}
.fm-ct{display:flex;align-items:center;gap:6px;min-height:16px;font-size:var(--fs-xs);line-height:1;color:var(--text-2)}
:lang(zh) .fm-tn{letter-spacing:.1em}
.fm-card.s-locked .fm-ct{color:var(--muted)}
.fm-cm{display:flex;align-items:flex-start;gap:12px;min-width:0}
.fm-em{flex:none;display:grid;place-items:center;width:44px;height:44px;margin:-2px;border-radius:var(--r-md)}
.fm-em.pv{cursor:pointer}
@media (hover:hover) and (pointer:fine){.fm-em.pv:hover{background:var(--surface-2)}}
.fm-em.pv:active{transform:scale(.96)}
.fm-emb{overflow:visible}
.fm-emb .pl{fill:color-mix(in srgb,var(--tc) 18%,var(--surface-3));stroke:color-mix(in srgb,var(--tc) 70%,transparent);stroke-width:1.2;stroke-linejoin:round}
.fm-emb .gl{fill:var(--th)}
.fm-emb.chalk .pl{fill:none;stroke:var(--chalk);stroke-width:1.3;stroke-dasharray:.1 3;stroke-linecap:round}
.fm-emb.chalk .gl{fill:color-mix(in srgb,var(--chalk) 45%,transparent)}
.fm-cx{display:flex;flex-direction:column;gap:4px;min-width:0;flex:1}
.fm-nm{font-size:15px;line-height:1.35;font-weight:var(--fw-semibold);color:var(--text);margin:0;overflow-wrap:anywhere}
.fm-card.s-locked .fm-nm{color:var(--text-2)}
/* NEW = 粉色线结 + "新"字织唛（visual-language §4.3：两者一起出现；--stitch-pink 对 --surface-3 约 9:1） */
.fm-new{position:absolute;right:10px;top:10px;z-index:3;display:inline-flex;align-items:center;gap:3px;height:18px;padding:0 6px 0 3px;border-radius:var(--r-sm);
  background:var(--surface-3);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--stitch-pink) 55%,transparent);pointer-events:none}
.fm-new svg{width:12px;height:12px;overflow:visible}
.fm-new b{font:700 var(--fs-xs)/1 var(--sans);color:var(--stitch-pink);letter-spacing:.04em;font-variant-numeric:tabular-nums}
.fm-segk,.fm-mnew{position:static;height:16px;padding:0 4px 0 2px;margin-left:2px}   /* fm-mnew：列表行名字后的「新」（基线 #1），和分段标签同一版式，类名分开 */
/* 来源行：一行，放不下截断（title 有全文）；能跳成就的是按钮 */
.fm-src{margin:0;min-width:0;display:flex}
.fm-srcb{display:flex;align-items:center;min-width:0;max-width:100%;min-height:24px;padding:2px 4px;margin:0 -4px;border-radius:var(--r-sm);font-size:var(--fs-sm);line-height:1.4;color:var(--text-2);text-align:left}
.fm-srcb .tx{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.fm-card.s-buy .fm-srcb{color:var(--muted)}
button.fm-srcb{cursor:pointer}
button.fm-srcb .tx{text-decoration:underline;text-decoration-color:var(--line-strong);text-underline-offset:3px}
@media (hover:hover) and (pointer:fine){button.fm-srcb:hover{background:var(--surface-2)}}
.fm-buy{margin-top:auto;display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding-top:10px;border-top:1px solid var(--line)}
.fm-buy .btn{margin-left:auto;padding:5px 14px;font-size:var(--fs-sm)}
.fm-buy .btn.on{box-shadow:inset 0 0 0 1px var(--gwen)}
.fm-price{display:inline-flex;align-items:center;gap:4px;font:var(--fw-semibold) var(--fs-md)/1 var(--mono);color:var(--text)}
.fm-price.paid b{color:var(--muted);font-weight:var(--fw-regular)}
.fm-why{font-size:var(--fs-xs);color:var(--muted);width:100%;order:3}
.fm-req{list-style:none;margin:2px 0 0;padding:0;display:flex;flex-direction:column;gap:2px}
.fm-rqb{display:flex;flex-wrap:wrap;align-items:center;gap:2px 6px;width:100%;min-height:24px;padding:2px 4px;margin:0 -4px;border-radius:var(--r-sm);font-size:var(--fs-sm);line-height:1.4;color:var(--text-2);text-align:left}
button.fm-rqb{cursor:pointer}
@media (hover:hover) and (pointer:fine){button.fm-rqb:hover{background:var(--surface-2)}}
.fm-rqb .nm{flex:1 1 5em;min-width:5em;overflow-wrap:anywhere}
.fm-rq.got .fm-rqb{color:var(--muted)}
.fm-rqb .pg{display:inline-flex;align-items:center;gap:4px;flex:none;margin-left:auto}
.fm-rqb .pg small{font:var(--fs-xs) var(--mono);color:var(--muted)}
.fm-tk{width:14px;height:14px;flex:none;overflow:visible}
.fm-tk .s1,.fm-tk .s2{stroke:var(--gwen);stroke-width:1.6;stroke-linecap:round;fill:none}
.fm-tk .eye{fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:.1 2.6;stroke-linecap:round}
.fm-seamp{overflow:visible}.fm-seamp .todo{stroke:var(--line-strong);stroke-width:1.2;stroke-dasharray:2 2}.fm-seamp .done{stroke:var(--gwen);stroke-width:1.4}
.fm-more{align-self:flex-start;font-size:var(--fs-sm);color:var(--gwen-hi);padding:2px 4px;margin-left:-4px;border-radius:var(--r-sm)}
.fm-status{font-size:var(--fs-sm);line-height:1.6;color:var(--muted);margin:0}
.fm-sub{font-size:var(--fs-md);line-height:1.6;color:var(--muted);margin:0}
.fm-empty{display:flex;flex-direction:column;align-items:center;gap:12px;padding:40px 8px;text-align:center;font-size:var(--fs-md);line-height:1.7;color:var(--text-2)}
.fm-empty .bad{color:color-mix(in srgb,var(--danger) 86%,var(--text))}
.fm-ill{width:120px;height:44px}.fm-ill .ch{fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:.1 3.4;stroke-linecap:round}.fm-ill .ch2{stroke:var(--chalk);stroke-width:1.2;stroke-dasharray:.1 3;stroke-linecap:round;opacity:.7}
.fm-skel{display:grid;grid-template-columns:repeat(auto-fill,minmax(272px,1fr));gap:12px;padding-top:16px}
.fm-sk{height:132px;border-radius:var(--r-lg);background:var(--surface-1)}
.fm-dw button:focus-visible,.fm-dw [tabindex]:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fm-btns .btn:focus-visible,.fm-how:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
@media (max-width:640px){.fm-cards{grid-template-columns:1fr}}
@media (max-width:1100px){.fm-hsub{display:none}}
/* 矮窗（≤ 760px 高，如 960×680）：当前称号槽收成一行（纹章 40 + 档位 / 名字 + 试穿 / 卸下），已有列表拿到大部分高度 */
@media (max-height:760px){
  .fm-sbd{gap:14px;padding-top:12px}
  .fm-stage > h4{display:none}
  .fm-cur{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:8px 12px;padding:10px 12px}
  .fm-cur.none{display:flex}
  .fm-cur .fm-curb,.fm-cur .fm-curt .fm-src,.fm-cur .fm-status{display:none}
  .fm-cur .fm-curm{gap:10px}
  .fm-cur .fm-curm .fm-emb{width:40px;height:40px}
  .fm-curn{font-size:15px}
  .fm-acts{flex-direction:column;gap:4px}
  .fm-acts .btn{padding:4px 12px;font-size:var(--fs-sm)}
}
html[data-motion=off] .fm-seg button,html[data-motion=off] .fm-tfb,html[data-motion=off] .fm-card,html[data-motion=off] .fm-pull,html[data-motion=off] .fm-sgh::after{transition:none}
html[data-motion=lite] .fm-tfb:active,html[data-motion=lite] .fm-em.pv:active,html[data-motion=lite] .fm-nr:active{transform:none}
.fm-dlg .box{width:min(440px,92vw)}
.fm-dlgp{font-size:var(--fs-lg);line-height:1.7;color:var(--text);padding:8px 0 12px}
.fm-dlgrb{display:flex;padding-top:12px}
html[data-motion=off] .fm-entry{transition:none}
html[data-motion=lite] .fm-entry:active{transform:none}
`;
document.head.append(css);

W.FAME = {ribbon, ribDeco, titleGlyph, load, openDrawer, closeDrawer, setMode, tone, onMembers, replay, fit, preview, source, showDetail, _F: F,
  // 称号详情页（fame_detail.js）用的内部件：同一套纹章 / 档位徽记 / 价格 / 条件进度 / 购买 / 装备，不复制一份
  _x: {cat, setSeg, nameOf, emblem, tierBadge, tierName, tier4, tone, segOf, price, equip, confirmBuy, openAch, openSW, plateInfo, big, fmt, lvl, h, sv, surf,
    ensureEntry, viewOwned}};
}
