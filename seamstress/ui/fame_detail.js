// 名人堂称号详情页（George 2026-12-21；设计 seamstress-design/hof-title-detail/DESIGN.md r2，PM 审稿 r1 / r2 + 实现期补充）。
// 整页衣橱里任意一张称号卡（已拥有 / 可购买 / 进行中）→ 盖在 .fm-panel 上的一页：
//   顶栏：‹ 名人堂（Esc）· 面包屑 · 同一栏上一个 / 下一个（← →）
//   左栏：身份 · 价格 + 唯一按钮 · 试穿（软件外观 = 真窗口换外框 + 组排卡 1:1；赛后战报 = fame_report_preview 真实出图）
//   右栏：解锁路线树（fame_route）：每个条件一列，列内从下往上是同族各档（写名字），汇流到顶上的称号；「任选其一」左右并排，中间「或」
//   底部固定详情区：选中的那一项（名字、条件、进度、再往上一档是哪些称号的条件、去针织成就看）
// 试穿外框只是外观：F.tryId 记着，任何离开方式都换回当前装备；从不存成装备（PM r2 第 7 条）。换称号 / 进场后停稳 --d-hd-frame 才换外框（第 8 条）。
// 只用 :root token；时长 MO.D、缓动 MO.EC；档位只问 MO.level()；动效都在 WAAPI / 共享时钟上（__moAdv 可推进），停稳后 0 循环。
'use strict';
{
const W = window, X = () => W.FAME && FAME._x;
const S = {id: '', ids: [], el: null, route: null, tab: 'look', mvp: true, sel: '', items: {}, opener: null, gen: 0, frameTok: null,
  rep: new Map(), repTok: null, suspended: false, lastNav: 0, navN: 0, rseq: 0, lang: '', owned: false, tw: 0, th: 0, rzTok: null};
const REP_MAX = 12;                     // 前端也只留最近 12 张预览（后端另有 24 张上限）
const zh = () => typeof LANG !== 'undefined' && LANG === 'zh';
const nm = x => (x ? (zh() ? x.zh : x.en) || x.en || x.zh || '' : '');
const ds = x => (x ? (zh() ? x.dzh : x.den) || x.den || x.dzh || '' : '');
const D = () => MO.D, EC = () => MO.EC;
const isOpen = () => !!(S.el && S.id);
const fm = () => FAME._F;

// ---------------------------------------------------------------- 打开 / 关闭 / 翻页
function open(id, ids, opener) {
  const x = X(); if (!x || !x.cat(id)) return;
  const panel = fm().dw && fm().dw.querySelector('.fm-panel'); if (!panel) return;
  const was = isOpen();
  S.ids = ids && ids.length ? ids.slice() : [id];
  if (!S.ids.includes(id)) S.ids.unshift(id);
  if (!was) { S.opener = opener || document.activeElement; S.tab = 'look'; S.mvp = true; }
  if (!S.el) build(panel);
  S.el.hidden = false; S.el.style.pointerEvents = '';
  panel.querySelector('.fm-in').inert = true;
  show(id, was ? 'swap' : 'enter');
}
function close(o = {}) {
  if (!isOpen()) return false;
  const cur = S.id;
  S.gen++; S.rseq++; S.id = ''; S.route = null; S.items = {}; S.sel = ''; S.suspended = false;
  if (S.frameTok) S.frameTok.dead = true;
  if (S.repTok) S.repTok.dead = true;
  restoreFrame();
  const el = S.el, panel = el.closest('.fm-panel'), inn = panel && panel.querySelector('.fm-in');
  if (inn) inn.inert = false;
  const lv = o.instant ? 'off' : X().lvl();
  el.getAnimations().forEach(a => a.cancel());
  el.style.pointerEvents = 'none';                // 退场那 220ms 里不接点击（底下的卡片已经可以点了）
  const fin = () => { if (!S.id) { el.hidden = true; el.getAnimations().forEach(a => a.cancel()); el.querySelector('.hd-body').replaceChildren(); } };
  if (lv === 'full') { el.animate([{opacity: 1, transform: 'none'}, {opacity: 0, transform: 'translateY(8px)'}], {duration: D().base, easing: EC().exit, fill: 'forwards'}); MO.wait(D().base).then(fin); }
  else if (lv === 'lite') { el.animate([{opacity: 1}, {opacity: 0}], {duration: D().lite, easing: 'linear', fill: 'forwards'}); MO.wait(D().lite).then(fin); }
  else fin();
  if (!o.instant) {
    // 焦点回到「现在看的这个称号」的卡片（翻过页 / 买下后网格重画过也找得到）；打开它的按钮还在且没被 inert 挡住时回到它；都不行回到分段页签
    const ok = e => e && e.isConnected && !e.closest('[inert]');
    const card = panel && panel.querySelector(`.fm-card[data-id="${CSS.escape(cur)}"] .fm-open`);
    const op = [card, S.opener, panel && panel.querySelector('.fm-seg [aria-selected=true]')].find(ok);
    if (op === card) card.scrollIntoView({block: 'nearest'});        // 翻过很多页：那张卡可能在网格可视区外
    if (op) op.focus({preventScroll: true});
  }
  S.opener = null;
  return true;
}
function go(step) {
  if (!isOpen()) return;
  const i = S.ids.indexOf(S.id), j = i + step;
  if (i < 0 || j < 0 || j >= S.ids.length) return;
  show(S.ids[j], 'swap');
  const b = S.el.querySelector(step < 0 ? '.hd-prev' : '.hd-next');
  if (b && !b.disabled) b.focus({preventScroll: true}); else S.el.querySelector('.hd-back').focus({preventScroll: true});
}

// ---------------------------------------------------------------- 外框试穿（只是外观）
function frameSoon(id, delay) {
  if (S.frameTok) S.frameTok.dead = true;
  const tk = S.frameTok = {};
  MO.wait(delay).then(() => {
    if (tk.dead || S.id !== id || S.suspended || S.owned || !W.TFRAME) return;
    fm().tryId = id; TFRAME.rest(id);
  });
}
function restoreFrame() {
  if (S.frameTok) S.frameTok.dead = true;
  const F = fm(); if (!F) return;
  F.tryId = '';
  if (W.TFRAME) TFRAME.rest((F.view && F.view.equipped) || '');
}
function suspend() { if (!isOpen()) return; S.suspended = true; restoreFrame(); }
function resume() { if (!isOpen()) return; S.suspended = false; frameSoon(S.id, D().hdFrame || 300); }

// ---------------------------------------------------------------- 骨架
const chev = d => { const s = X().sv('svg', {viewBox: '0 0 16 16', 'aria-hidden': 'true'}); X().sv('path', {d: d === 'l' ? 'M10 3 5 8l5 5' : 'M6 3l5 5-5 5'}, s); return s; };
function build(panel) {
  const {h} = X();
  const el = h('section', 'hd'); el.hidden = true; el.setAttribute('role', 'region');
  const top = h('div', 'hd-top');
  const back = h('button', 'hd-back'); back.type = 'button'; back.append(chev('l'), h('span'));
  back.onclick = () => close();
  const crumb = h('div', 'hd-crumb'), sp = h('div', 'hd-sp'), pg = h('div', 'hd-pager');
  const pb = h('button', 'hd-prev'); pb.type = 'button'; pb.append(chev('l')); pb.onclick = () => go(-1);
  const nb = h('button', 'hd-next'); nb.type = 'button'; nb.append(chev('r')); nb.onclick = () => go(1);
  pg.append(pb, h('span', 'hd-pos'), nb);
  top.append(back, crumb, sp, pg);
  el.append(top, h('div', 'hd-body'));
  el.addEventListener('keydown', e => {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName || '')) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); go(e.key === 'ArrowLeft' ? -1 : 1); }
  });
  panel.append(el);
  S.el = el;
  if (W.ResizeObserver) new ResizeObserver(() => relayout()).observe(el);
}

// ---------------------------------------------------------------- 一个称号
async function show(id, how) {
  const x = X(), c = x.cat(id); if (!c) return;
  const gen = ++S.gen, swap = (how === 'swap' || how === 'jump') && S.id && S.id !== id;
  S.id = id; S.sel = ''; S.items = {}; S.route = null;
  if (S.frameTok) S.frameTok.dead = true;
  const lv = x.lvl(), d = D();
  // 连按 ←/→：停下 --d-hd-frame 后才换外框；进场：等进场走完再换（不和进场、走线同时动）
  const now = MO.now(); S.navN = now - S.lastNav < (d.hdFrame || 300) * 2 ? S.navN + 1 : 0; S.lastNav = now;
  S.owned = !!c.owned;
  if (c.owned) { if (fm().tryId) restoreFrame(); else if (S.frameTok) S.frameTok.dead = true; }   // 已拥有的不试穿：外框 = 装备着的那个（本来就是就不重设，连按 ←/→ 不抖）
  else frameSoon(id, how === 'enter' && lv !== 'off' ? d.enter + (d.hdFrame || 300) : (d.hdFrame || 300));
  head();
  const body = S.el.querySelector('.hd-body');
  const L = left(c), R = right(c);
  body.replaceChildren(L, R);
  S.el.setAttribute('aria-label', x.nameOf(id));
  if (how === 'enter') enterAnim(); else if (swap && lv === 'full') [L, R.querySelector('.hd-tree')].forEach(e => e && e.animate([{opacity: 0}, {opacity: 1}], {duration: d.fold, easing: 'linear'}));
  if (how === 'enter' || how === 'jump') S.el.querySelector('.hd-back').focus({preventScroll: true});
  S.lang = LANG;
  load(R, id, gen, how === 'enter' || (swap && S.navN < 3));
}
// 取路线：后发的请求说了算（翻页 / 刷新交错时，旧回包一律丢掉）；8 s 没回来 → 出错态 + 重试（PM L5：挂起也要有兜底）
async function load(R, id, gen, draw) {
  const seq = ++S.rseq, T = R.querySelector('.hd-tree');
  if (!S.route) { T.classList.add('wait'); T.setAttribute('aria-busy', 'true'); }
  MO.wait(ROUTE_WAIT).then(() => { if (gen === S.gen && S.id === id && !S.route && R.isConnected) treeErr(R, 'timeout'); });   // 晚到的回包照样能画上
  let route = null;
  try { route = await api('fame_route', {id}); }
  catch (e) { if (seq === S.rseq && gen === S.gen && S.id === id && !S.route) treeErr(R, e && e.code); return; }
  if (seq !== S.rseq || gen !== S.gen || S.id !== id) return;
  T.classList.remove('wait'); T.setAttribute('aria-busy', 'false');
  S.route = route;
  tree(R, route, draw);
  actRow();                          // 「还差 N 项条件」以路线为准（任一组算一项）
}
const ROUTE_WAIT = 8000;
function refresh() {                 // fame_view 刷新（买下 / 穿上 / 解锁）：左栏按钮和价格重画，路线图重新取（选中项不变）；换了语言 = 整页按新语言重搭
  if (!isOpen()) return;
  const x = X(), c = x.cat(S.id); if (!c) { close({instant: true}); return; }
  head();
  const R0 = S.el.querySelector('.hd-r');
  if (!!c.owned !== S.owned) {                          // 刚买下：左栏标题「试穿」→「预览」，外框还原成装备着的
    S.owned = !!c.owned;
    if (S.owned) restoreFrame(); else frameSoon(S.id, D().hdFrame || 300);   // 反过来（回滚 / 买失败）：重新试穿
    const L0 = S.el.querySelector('.hd-l');
    if (L0) { const had = L0.contains(document.activeElement); L0.replaceWith(left(c)); if (had) { const mb = S.el.querySelector('.hd-main'); (mb || S.el.querySelector('.hd-back')).focus({preventScroll: true}); } }
  }
  if (S.lang !== LANG || !R0) {
    S.lang = LANG;
    const body = S.el.querySelector('.hd-body'), had = body.contains(document.activeElement);
    body.replaceChildren(left(c), right(c));
    if (had) S.el.querySelector('.hd-back').focus({preventScroll: true});
  } else actRow();
  const R = S.el.querySelector('.hd-r'), sel = S.sel;
  if (!S.route) { load(R, S.id, S.gen, false); return; }         // 路线还没回来（比如加载中换了语言）：新树区照样有骨架 + 超时
  tree(R, S.route, false);
  S.sel = sel;
  const gen = S.gen, id = S.id, seq = ++S.rseq;
  api('fame_route', {id}).then(r => {
    if (seq !== S.rseq || gen !== S.gen || S.id !== id) return;
    S.route = r;
    const T = R.querySelector('.hd-tree'); T.classList.remove('wait'); T.setAttribute('aria-busy', 'false');
    tree(R, r, false); actRow();
  }).catch(e => { if (seq === S.rseq && gen === S.gen && S.id === id && !S.route) treeErr(R, e && e.code); });
}
// 窗口大小变了：树按新宽高重排（节点是按画的那一刻的宽度绝对定位的）；合并到一帧之后再画
function relayout() {
  if (!isOpen() || !S.route) return;
  const R = S.el.querySelector('.hd-r'), T = R && R.querySelector('.hd-tree'); if (!T) return;
  const w = T.clientWidth, hh = T.clientHeight;
  if (Math.abs(w - (S.tw || 0)) <= 1 && Math.abs(hh - (S.th || 0)) <= 1) return;
  if (S.rzTok) S.rzTok.dead = true;
  const tk = S.rzTok = {};
  MO.wait(D().fast || 120).then(() => { if (!tk.dead && isOpen() && S.route) { const sel = S.sel; tree(R, S.route, false); if (sel && S.items[sel]) select(sel, false); } });
}
function head() {
  const x = X(), c = x.cat(S.id), F = fm();
  const seg = F.stayOwned && F.stayOwned.has(S.id) ? 'buy' : x.segOf(c);
  S.el.querySelector('.hd-back span').textContent = t('fame_shop_title');
  S.el.querySelector('.hd-back').title = t('hd_back_l');
  S.el.querySelector('.hd-crumb').textContent = t({buy: 'fm_seg_buy', locked: 'fm_seg_locked', owned: 'fm_seg_owned'}[seg]) + ' · ' + x.tierName(x.tier4(c));
  const i = S.ids.indexOf(S.id), n = S.ids.length;
  S.el.querySelector('.hd-pos').textContent = (i + 1).toLocaleString() + ' / ' + n.toLocaleString();
  const pb = S.el.querySelector('.hd-prev'), nb = S.el.querySelector('.hd-next');
  pb.disabled = i <= 0; nb.disabled = i < 0 || i >= n - 1;
  pb.setAttribute('aria-label', t('hd_prev')); nb.setAttribute('aria-label', t('hd_next')); pb.title = t('hd_prev'); nb.title = t('hd_next');
  S.el.querySelector('.hd-pager').hidden = n <= 1;
}
function enterAnim() {
  const lv = X().lvl(), d = D(), el = S.el;
  el.getAnimations().forEach(a => a.cancel());
  if (lv === 'full') {
    el.animate([{opacity: 0, transform: 'translateY(8px)'}, {opacity: 1, transform: 'none'}], {duration: d.enter, easing: EC().emph});
    const L = el.querySelector('.hd-l');
    if (L) L.animate([{opacity: 0, transform: 'translateY(8px)'}, {opacity: 1, transform: 'none'}], {duration: d.slow, delay: d.fold, easing: EC().out, fill: 'backwards'});
  } else if (lv === 'lite') el.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'});
}

// ---------------------------------------------------------------- 左栏：身份 · 价格 + 按钮 · 试穿
function left(c) {
  const x = X(), {h} = x, L = h('div', 'hd-l');
  const idb = h('div', 'hd-id'), eb = h('div', 'hd-emb'); eb.append(x.emblem(c.id, 52, false)); idb.append(eb);
  const it = h('div', 'hd-idt'), tr = h('div', 'hd-tier'), k = x.tier4(c);
  tr.append(x.tierBadge(k, x.tone(c.id).main), h('span', null, x.tierName(k)));
  const nmEl = h('h2', 'hd-name', x.nameOf(c.id)); nmEl.id = 'hd-name';
  it.append(tr, nmEl); idb.append(it); L.append(idb);
  L.append(h('div', 'hd-act'));
  // 已拥有：穿上就是一键，不需要「试穿」（George 2026-12-21）——只给「预览」组排卡和战报，不换整窗外框
  const hl = c.owned ? t('hd_preview') : t('fm_try');
  const th = h('div', 'hd-tryh'); th.append(h('h3', null, hl));
  const sg = h('div', 'hd-seg'); sg.setAttribute('role', 'group'); sg.setAttribute('aria-label', hl);
  [['look', t('hd_look')], ['report', t('hd_report')]].forEach(([kk, l]) => {
    const b = h('button', kk === S.tab ? 'on' : '', l); b.type = 'button'; b.dataset.tab = kk; b.setAttribute('aria-pressed', String(kk === S.tab));
    b.onclick = () => { if (S.tab === kk) return; S.tab = kk; sg.querySelectorAll('button').forEach(o => { o.classList.toggle('on', o.dataset.tab === kk); o.setAttribute('aria-pressed', String(o.dataset.tab === kk)); }); tryBody(); };
    sg.append(b);
  });
  th.append(sg); L.append(th, h('div', 'hd-try'));
  MO.wait(0).then(() => { if (L.isConnected) { actRow(); tryBody(); } });
  return L;
}
function shortN() {                       // 还差几项（任一组算一项；没取到路线时按 fame_view 的 req）
  const cols = S.route ? S.route.cols : (X().cat(S.id).req || []);
  return cols.filter(r => !r.got).length;
}
function actRow() {
  const box = S.el && S.el.querySelector('.hd-act'); if (!box) return;
  const x = X(), {h} = x, c = x.cat(S.id), v = fm().view; if (!c || !v) return;
  const row = h('div', 'hd-ar'), note = h('div', 'hd-note');
  const pr = c.free ? h('span', 'hd-price free', t('hd_free')) : x.price(c.price, c.owned); pr.classList.add('hd-price');
  const eq = v.equipped === c.id, bal = v.balance || 0;
  let b;
  const ghost = (txt) => { const g = h('button', 'btn hd-ghost', txt); g.type = 'button'; g.setAttribute('aria-disabled', 'true'); g.onclick = () => {}; return g; };
  if (c.owned) {
    b = h('button', 'btn' + (eq ? ' on' : ' fill'), eq ? t('fm_equipped') : t('fm_owned_equip')); b.type = 'button';
    if (eq) { b.setAttribute('aria-pressed', 'true'); b.title = t('fm_unequip_tip'); b.onclick = () => x.equip('', b); }
    else b.onclick = () => x.equip(c.id, b);
  } else if (c.free) b = ghost(t('hd_free_not_yet'));
  else if (!c.unlocked) b = ghost(t('hd_short_n', {n: x.fmt(Math.max(1, shortN()))}));
  else if (v.blocked === 'debt') {
    b = ghost(t('fm_debt_block'));
    const a = h('button', 'hd-link', t('fm_go_repay') + ' ›'); a.type = 'button';
    a.onclick = () => { FAME.closeDrawer(); if (W.PARTYUI && PARTYUI.openDrawer) PARTYUI.openDrawer('ledger', null, document.querySelector('#pt-cap')); };
    note.append(a);
  } else if (c.price > bal) {
    b = ghost(t('hd_short_c', {x: x.fmt(c.price - bal)}));
    const a = h('button', 'hd-link', t('fm_how_earn') + ' ›'); a.type = 'button';
    a.onclick = () => { FAME.closeDrawer(); const er = document.querySelector('#pt .pt-earn'); if (er) { er.scrollIntoView({block: 'nearest'}); const f = er.querySelector('button,[tabindex]'); if (f) f.focus({preventScroll: true}); } };
    note.append(a);
  } else { b = h('button', 'btn fill', t('fm_buy')); b.type = 'button'; b.onclick = () => x.confirmBuy(c, b); }
  b.classList.add('hd-main');
  row.append(pr, b);
  const keep = document.activeElement && box.contains(document.activeElement) && document.activeElement.classList.contains('hd-main');
  box.replaceChildren(row); if (note.childNodes.length) box.append(note);
  if (keep) b.focus({preventScroll: true});
}
function tryBody() {
  const box = S.el && S.el.querySelector('.hd-try'); if (!box) return;
  const x = X(), {h} = x;
  if (S.repTok) S.repTok.dead = true;
  if (S.tab === 'look') { box.replaceChildren(lookCard(S.id)); mountCard(box); return; }
  const sub = h('div', 'hd-sub'); sub.append(h('span', null, t('hd_you_are')));
  [[true, t('hd_mvp')], [false, t('hd_not_mvp')]].forEach(([k, l]) => {
    const b = h('button', 'hd-chip' + (k === S.mvp ? ' on' : ''), l); b.type = 'button'; b.setAttribute('aria-pressed', String(k === S.mvp));
    b.onclick = () => { if (S.mvp === k) return; S.mvp = k; tryBody(); const nb = box.querySelector(`.hd-chip[aria-pressed=true]`); if (nb) nb.focus({preventScroll: true}); };
    sub.append(b);
  });
  const stage = h('div', 'hd-stage');
  box.replaceChildren(sub, stage);
  report(stage);
}
// 赛后战报预览：先放同尺寸的静态布纹占位（不空白跳一下），停稳 --d-hd-frame 再请求（连按 ←/→ 只出最后那张）
// 版式（横版 / 竖版，设置 › Discord 战报版式）也进缓存 key：改了版式再回来，不能还显示旧版式的那张
const layNow = () => { const g = typeof SET !== 'undefined' && SET && SET.general; return g && g.discord_card_layout === 'tall' ? 'tall' : 'wide'; };
const repKey = (id, mvp, lang, lay) => id + '|' + mvp + '|' + lang + '|' + lay;
function report(stage) {
  const x = X(), {h} = x, id = S.id, mvp = S.mvp, lang = zh() ? 'zh' : 'en', key = repKey(id, mvp, lang, layNow());
  const tk = S.repTok = {};
  const fail = () => {
    if (tk.dead) return;
    S.rep.delete(key);
    stage.classList.remove('skel'); stage.classList.add('err'); stage.setAttribute('aria-busy', 'false');
    const p = h('p', null, t('hd_rep_err')), b = h('button', 'btn', t('pt_retry')); b.type = 'button';
    b.onclick = () => { stage.classList.remove('err'); stage.replaceChildren(); report(stage); };
    stage.replaceChildren(p, b);
  };
  const put = url => {
    const im = new Image(); im.alt = t('hd_rep_alt', {t: x.nameOf(id)}); im.decoding = 'async';
    im.onload = () => { if (tk.dead) return; stage.classList.remove('skel'); stage.replaceChildren(im); stage.setAttribute('aria-busy', 'false'); };
    im.onerror = fail;                      // 图本身坏了（解不出来）：跟接口失败一样给重试，不留一块永远转圈的骨架
    im.src = url;
  };
  if (S.rep.has(key)) { const u = S.rep.get(key); S.rep.delete(key); S.rep.set(key, u); stage.classList.add('skel'); put(u); return; }
  stage.classList.add('skel'); stage.setAttribute('aria-busy', 'true'); stage.setAttribute('aria-label', t('pt_loading'));
  MO.wait(D().hdFrame || 300).then(async () => {
    if (tk.dead) return;
    try {
      const r = await api('fame_report_preview', {id, mvp, lang});
      if (!r || typeof r.png !== 'string' || !r.png.startsWith('data:image/')) throw {code: 'bad'};
      S.rep.set(r.layout === 'tall' || r.layout === 'wide' ? repKey(id, mvp, lang, r.layout) : key, r.png); while (S.rep.size > REP_MAX) S.rep.delete(S.rep.keys().next().value);
      if (!tk.dead) put(r.png);
    } catch (e) { fail(); }
  });
}
// 软件外观：组排卡 1:1（我的那张，换上这个称号的缎带 + 横幅）；整窗外框直接换在真窗口上，不另画缩略图
function lookCard(id) {
  const x = X(), {h} = x, wrap = h('div', 'hd-card');
  const src = document.querySelector('#pt .pt-mem.me');
  let card;
  if (src) {
    card = src.cloneNode(true);
    card.querySelectorAll('.tfx-l').forEach(e => e.remove());
    card.classList.remove('tfx', 'tfx-play', 'tfx-equip', 'tfx-wait', 'tfx-fadeonly', 'rb-wrap');
    card.removeAttribute('style'); card.removeAttribute('role');
  } else {                                // 组排页还没渲染过（直接从针织成就跳来）：照组排卡的结构搭一张
    card = h('div', 'pt-mem me');
    card.append(h('div', 'pt-pos', '\u00a0'));
    const av = h('span', 'pt-av me'); av.append(h('b', null, 'G'));
    const tx = h('div', 'pt-mtx'), mn = h('div', 'pt-mname'); mn.append(h('b', null, (W.PARTYUI && PARTYUI._S && PARTYUI._S.view && (PARTYUI._S.view.members || []).filter(m => m.me).map(m => m.name)[0]) || t('pt_you')));
    tx.append(mn); card.append(av, tx);
    const r = h('div', 'pt-mright'); r.append(h('div', 'pt-rb')); card.append(r);
  }
  card.setAttribute('aria-hidden', 'true'); card.inert = true;
  card.classList.add('fm-has');
  const rb = card.querySelector('.pt-rb'); if (rb) { const rr = FAME.ribbon(id, {mine: true, state: 'active'}); rr.dataset.id = id; rb.replaceChildren(rr); }
  wrap.append(card);
  return wrap;
}
function mountCard(box) {
  const card = box.querySelector('.hd-card .pt-mem'); if (!card) return;
  MO.wait(0).then(() => {
    if (!card.isConnected) return;
    FAME.fit(card);
    if (W.TFX) TFX.mount(card, S.id, {bow: () => card.querySelector('.pt-rb .rc-bow')});
  });
}

// ---------------------------------------------------------------- 右栏：解锁路线
function right() {
  const {h} = X(), R = h('div', 'hd-r');
  const rh = h('div', 'hd-rh'); rh.append(h('h3', null, t('hd_route')), h('p', 'hd-cnt'));
  const T = h('div', 'hd-tree'); T.append(h('div', 'hd-canvas'));
  R.append(rh, T, h('div', 'hd-det'));
  return R;
}
function treeErr(R, code) {
  const {h} = X(), T = R.querySelector('.hd-tree');
  T.classList.remove('wait'); T.setAttribute('aria-busy', 'false');
  const e = h('div', 'hd-terr'); e.setAttribute('role', 'alert');
  e.append(h('p', null, t('hd_route_err')));
  const b = h('button', 'btn', t('pt_retry')); b.type = 'button'; b.onclick = () => { const id = S.id; S.id = ''; show(id, 'jump'); };
  e.append(b); T.replaceChildren(e);
  R.querySelector('.hd-det').hidden = true;
}
// 读屏用的分隔：中文全角逗号、日文读点、其它语言半角逗号 + 空格
const comma = () => ({zh: '，', ja: '、'}[LANG] || ', ');
const MISC = {count: '#', own: '◇', secret: '?', free: '+', pending: '…'};
const keyOf = (c, i) => (c.kind === 'line' ? c.target.id : c.kind + ':' + i);
const badge = (a, size) => BADGE.el({rarity: a.rarity, state: a.got ? 'unlocked' : 'locked', family: a.family, cat: a.cat, hidden: !!a.hidden, size});
const sealedBadge = size => BADGE.el({rarity: 'prism', state: 'sealed', size});
const labOf = c => (c.kind === 'sealed' ? t('hd_hidden') : c.kind === 'line' ? nm(c.target) : nm(c));
function needle(have, need, w) {
  const s = X().sv('svg', {viewBox: `0 0 ${w} 8`, width: w, height: 8, class: 'fm-seamp', 'aria-hidden': 'true'});
  const k = need ? Math.min(1, have / need) : 0, xx = 2 + (w - 12) * k;
  X().sv('line', {x1: 2, y1: 4, x2: w - 2, y2: 4, class: 'todo'}, s); X().sv('line', {x1: 2, y1: 4, x2: xx.toFixed(1), y2: 4, class: 'done'}, s);
  if (W.RECAP && k < 1) RECAP.needleHead(s, xx, 4, .7);
  return s;
}
const MIN_SLOT = 136, NW_MAX = 212, NW_MIN = 120;

function tree(R, route, draw) {
  const x = X(), {h, sv} = x, c0 = x.cat(S.id);
  const T = R.querySelector('.hd-tree'), C = h('div', 'hd-canvas');
  // 重画（刷新 / 缩放 / 换语言）：焦点和滚动位置都留在原处，不让键盘用户掉到 body、不把用户滚过的树弹回去
  const again = !!T.querySelector('.hd-node, .hd-hero'), keepTop = T.scrollTop, ae = document.activeElement;
  const fk = ae && R.contains(ae) ? ((ae.closest('[data-key]') || {}).dataset || {}).key || (ae.closest('.hd-det') ? '\u0000det' : '') : null;
  T.replaceChildren(C);
  S.tw = T.clientWidth; S.th = T.clientHeight;
  C.classList.toggle('short', T.clientHeight < 440);
  R.querySelector('.hd-det').hidden = false;
  // 免费称号：已经发到手里就算达成（以名人堂自己的拥有状态为准）
  const cols = (route.cols || []).map(c => (c.kind === 'free' && c0.owned && !c.got ? {...c, got: true} : c)), done = cols.filter(c => c.got).length;
  R.querySelector('.hd-cnt').textContent = c0.free ? '' : t('hd_done', {a: x.fmt(done), b: x.fmt(cols.length)});
  S.items = {};
  const narrow = R.clientWidth < 600, tw = Math.max(240, C.clientWidth || T.clientWidth || R.clientWidth - 32);
  // 矮（960×680 时树区只有 ~370px）：树根改成「徽记 + 缎带」一行，层间距收紧，给 7 档的长链让出高度
  const short = T.clientHeight < 440, tight = narrow || short;
  const wires = sv('svg', {class: 'hd-wires', 'aria-hidden': 'true'}); C.append(wires);
  const P = (d, ok) => sv('path', {d, class: ok ? 'done' : 'todo'}, wires);
  const rt = h('div', 'hd-root' + (short ? ' row' : '')), tg = h('div', 'hd-rtag'); tg.append(x.emblem(S.id, short ? 30 : tight ? 36 : 46, false)); rt.append(tg);
  const rb = FAME.ribbon(S.id, {mine: !!c0.owned, state: 'active'}); rt.append(rb); C.append(rt);
  FAME.fit(rt);
  const rootB = rt.offsetTop + rt.offsetHeight, busY = rootB + (short ? 10 : tight ? 12 : 18), rowY = busY + (short ? 18 : tight ? 22 : 30);
  const all = cols.every(c => c.got);
  let bottom = rowY;

  // 单条件 / 免费：不画只有一片叶子的树，改成一张主卡（主卡就是详情），下面照样挂同族各档
  if (cols.length === 1 && cols[0].kind !== 'any') {
    const c = cols[0], k = keyOf(c, 0); S.items[k] = {c};
    const hero = heroCard(c); hero.style.top = rowY + 'px'; C.append(hero);
    const cx = tw / 2; P(`M${cx} ${rootB + 4}V${rowY}`, c.got);
    bottom = rowY + hero.offsetHeight;
    if (c.kind === 'line' && c.steps.length) bottom = chain(C, P, c, cx, bottom, T.clientHeight - bottom - 8);
    R.querySelector('.hd-det').hidden = true;
    finishTree(T, C, bottom, draw);
    return;
  }

  // 列宽：普通列占 1 格，任一组按选项数占几格；放不下（每格 < MIN_SLOT）时，最宽的任一组先折成两排（PM：4 选一在 960 下的退路）
  const groups = cols.map(c => (c.kind === 'any' ? Math.max(1, (c.of || []).length) : 1));
  const per = groups.slice();
  const slots = () => per.reduce((a, b) => a + b, 0);
  while (tw / slots() < MIN_SLOT) {
    let bi = -1; per.forEach((n, i) => { if (cols[i].kind === 'any' && n > 1 && (bi < 0 || n > per[bi])) bi = i; });
    if (bi < 0) break; per[bi]--;
  }
  const sw = tw / slots(), nw = Math.max(NW_MIN, Math.min(NW_MAX, sw - (narrow ? 12 : 20)));
  C.style.setProperty('--nw', nw + 'px');
  const merges = [];
  let at = 0;
  cols.forEach((c, i) => {
    const x0 = at * sw, span = per[i] * sw; at += per[i];
    const cx = x0 + span / 2;
    if (c.kind === 'any') {
      const kn = h('span', 'hd-knot' + (c.got ? ' ok' : ''), c.got ? t('hd_any_ok') : t('hd_any')); kn.style.left = cx + 'px'; kn.style.top = rowY + 'px'; C.append(kn);
      merges.push([cx, rowY - 10, c.got]);
      const of = c.of || [], g = per[i], rows = Math.ceil(of.length / g), barY = rowY + 16;
      const xs = of.map((o, j) => x0 + sw * ((j % g) + .5));
      // 折成几排时：组的左边沿有一根竖脊，每排的横杠都从脊上伸出来；排与排之间（组的正中）放一个「或」——几排是同一组的并列选项
      const sx = x0 + Math.max(3, (sw - nw) / 4);
      let bar = barY, y = barY + 14, rowBottom = y;
      of.forEach((o, j) => {
        const r = Math.floor(j / g), last = r === rows - 1;
        if (j % g === 0) {
          if (j) {
            const nb = rowBottom + 30; P(`M${sx} ${bar}V${nb}`, c.got);
            const orr = h('span', 'hd-or', t('hd_or')); orr.style.left = cx + 'px'; orr.style.top = ((rowBottom + nb) / 2) + 'px'; C.append(orr);
            bar = nb; y = nb + 14; rowBottom = y;
          }
          const xe = xs[Math.min(j + g, of.length) - 1];
          P(`M${rows > 1 ? sx : xs[j]} ${bar}H${xe}`, c.got);
        }
        const k = keyOf(o, i + '.' + j); S.items[k] = {c: o, group: c};
        const el = node(C, o, k, xs[j], y, c.got && !o.got ? ' dim' : '');
        P(`M${xs[j]} ${bar}V${y}`, !!o.got);
        let ob = y + el.offsetHeight;
        // 选项本身也是一条成长线（有低档）：照样把前置挂在它下面
        if (o.kind === 'line' && o.steps && o.steps.length) ob = chain(C, P, o, xs[j], ob, last ? T.clientHeight - ob - 8 : null);
        rowBottom = Math.max(rowBottom, ob);
        if (j % g) { const orr = h('span', 'hd-or', t('hd_or')); orr.style.left = ((xs[j - 1] + xs[j]) / 2) + 'px'; orr.style.top = (y + el.offsetHeight / 2) + 'px'; C.append(orr); }
      });
      P(`M${cx} ${rowY + 10}V${barY}`, c.got);
      bottom = Math.max(bottom, rowBottom);
      return;
    }
    const k = keyOf(c, i); S.items[k] = {c};
    const el = node(C, c, k, cx, rowY, '');
    merges.push([cx, rowY, !!c.got]);
    let b = rowY + el.offsetHeight;
    if (c.kind === 'line' && c.steps.length) b = chain(C, P, c, cx, b, T.clientHeight - b - 8);
    bottom = Math.max(bottom, b);
  });
  const cx = tw / 2, r = 8;
  merges.sort((a, b) => a[2] - b[2]).forEach(([xx, y, ok]) => {
    const dd = Math.sign(cx - xx);
    P(Math.abs(cx - xx) < 2 ? `M${xx} ${y}V${busY}` : `M${xx} ${y}V${busY + r}Q${xx} ${busY} ${xx + dd * r} ${busY}H${cx}`, ok);
  });
  P(`M${cx} ${busY}V${rootB + 2}`, all);
  sv('circle', {cx, cy: busY, r: 3.2, class: all ? 'kn on' : 'kn'}, wires);
  // 默认选中：目标称号还缺的条件里离完成最近的一项（have / need 最大的）；同族的前置各档（step）不算「下一步」。
  // 条件都满足了 = 第一项，底部详情另起一行「可以买下了」（det）
  if (!S.sel || !S.items[S.sel]) {
    let best = null, bf = -1;
    Object.entries(S.items).forEach(([k, it]) => {
      const a = it.c.kind === 'line' ? it.c.target : it.c; if (it.step || it.c.got || it.c.kind === 'sealed') return;
      const f = (a.have || 0) / Math.max(1, a.need || 1); if (f > bf) { bf = f; best = k; }
    });
    S.sel = best || Object.keys(S.items)[0] || '';
  }
  select(S.sel, false);
  finishTree(T, C, bottom, draw);
  // 默认选中的那项在树区下面看不到（4 选 1 折排后）：把树区滚到它，底部详情和树上高亮对得上
  const se = C.querySelector('.sel');
  if (again) T.scrollTop = keepTop;
  else if (se && se.offsetTop + se.offsetHeight > T.scrollTop + T.clientHeight) T.scrollTop = Math.max(0, se.offsetTop + se.offsetHeight - T.clientHeight + 12);
  if (fk != null) {
    const to = (fk && fk !== '\u0000det' && C.querySelector(`[data-key="${CSS.escape(fk)}"]`)) || (fk === '\u0000det' && R.querySelector('.hd-det button')) || S.el.querySelector('.hd-back');
    to.focus({preventScroll: true});
  }
}
// 同族各档（George：成就 a、b 是成就 c 的前置，就排在 c 前面）。PM 定的画法 C：最底一档（入门成就，如「第一次五杀」）和目标一档写全名、是完整节点；
// 中间各档是线上的小扣子（22px 徽章 + 门槛数字，热区 ≥ 28px，悬停 / 聚焦显示名字）。读的时候从下往上。
function chain(C, P, c, cx, y, budget) {
  const {h} = X(), asc = c.steps, first = asc[0], mids = asc.slice(1).reverse();
  // 高度不够（7 档的「千场传奇」在 960×680）：先把扣子间距从 40 压到 28（热区仍 ≥ 28），再把最底一档收成一行的紧凑节点；还不够才让树滚动
  // 底档完整节点 ~60px（矮屏 ~50），紧凑节点一行 ~38px；先保底档完整，放不下才收紧凑，扣子间距最后再压
  const room = budget == null ? Infinity : budget, FULL = C.classList.contains('short') ? 52 : 64, SLIM = 38;
  const compact = mids.length * 28 + 14 + FULL > room;
  const sp = mids.length ? Math.max(28, Math.min(40, (room - (compact ? 8 + SLIM : 14 + FULL)) / mids.length)) : 0;
  let prevOk = c.got, yy = y;
  const wrap = s => ({kind: 'line', target: s, steps: [], up: [], got: s.got});
  mids.forEach(s => {
    const k = s.id; S.items[k] = {c: wrap(s), step: true};
    const b = h('button', 'hd-ms' + (s.got ? ' got' : '') + (cx > C.clientWidth * .6 ? ' tl' : '')); b.type = 'button'; b.dataset.key = k; b.dataset.tip = nm(s);   // 靠右的列（.tl）：名字提示朝左弹，不被树区右边裁掉
    b.style.left = cx + 'px'; b.style.top = (yy + sp - 28) + 'px';
    b.append(badge(s, 22), h('span', 'n', (s.got ? '✓ ' : '') + X().big(s.need)));   // 扣子的颜色是成就档位（银 / 金 / 棱彩），达成与否另用 ✓ 标
    b.setAttribute('aria-label', t('hd_ms', {a: nm(s), h: X().big(Math.min(s.have || 0, s.need)), n: X().big(s.need)}) + (s.got ? comma() + t('fm_req_done') : s.settle ? comma() + t('hd_settle') : ''));
    b.onclick = () => select(k, true);
    C.append(b);
    P(`M${cx} ${yy}V${yy + sp - 14 - 11}`, prevOk);
    yy = yy + sp; prevOk = s.got;
  });
  const k = first.id; S.items[k] = {c: wrap(first), step: true};
  const gap = compact ? 8 : mids.length ? 14 : 24;          // 没有中间档：上下两个完整节点之间留出一段看得见的线
  P(`M${cx} ${yy - (mids.length ? 14 - 11 : 0)}V${yy + gap}`, prevOk);
  const el = node(C, wrap(first), k, cx, yy + gap, ' base' + (compact ? ' compact' : ''));
  return yy + gap + el.offsetHeight;
}
function node(C, c, k, cx, y, extra) {
  const x = X(), {h} = x, a = c.kind === 'line' ? c.target : c, got = !!c.got, narrow = C.clientWidth < 560 || C.classList.contains('short');
  const tight = parseFloat(C.style.getPropertyValue('--nw')) < 170, bs = tight ? 26 : narrow ? 32 : 40;
  const b = h('button', 'hd-node ' + (got ? 'got' : 'todo') + extra + (tight ? ' tight' : '')); b.type = 'button'; b.dataset.key = k;
  b.style.left = cx + 'px'; b.style.top = y + 'px';
  if (c.kind === 'line') b.append(badge(a, bs));
  else if (c.kind === 'sealed') b.append(sealedBadge(bs));
  else b.append(h('span', 'ico', MISC[c.kind] || '·'));
  const tx = h('span', 'tx'); tx.append(h('span', 'n', labOf(c)));
  let st = '';
  if (c.kind === 'sealed') { tx.append(h('span', 'd', t('hd_hidden_d'))); st = t('hd_hidden_d'); }
  else if (got) { st = a.hidden ? t('hd_revealed') : t('hd_done1'); tx.append(h('span', 'p', st)); }
  else if (a.settle) { st = t('hd_settle'); tx.append(h('span', 'p settle', t('hd_settle_s'))); }   // 待结算：进度满了、成就下一局才发；不打 ✓，不算已完成
  else if ((a.need || 1) > 1) { const p = h('span', 'p'); const hv = Math.min(a.have || 0, a.need); p.append(needle(hv, a.need, 44), h('span', null, x.big(hv) + ' / ' + x.big(a.need))); tx.append(p); st = x.big(hv) + ' / ' + x.big(a.need); }
  else { st = t('hd_todo'); tx.append(h('span', 'd', c.kind === 'line' ? ds(a) || st : st)); }
  b.append(tx);
  b.setAttribute('aria-label', labOf(c) + comma() + st);
  b.onclick = () => select(k, true);
  C.append(b);
  return b;
}
// 条件全满足、还没买（免费称号不卖，不算）
function readyNow() {
  const cols = (S.route && S.route.cols) || [];
  return !S.owned && cols.length > 0 && cols.every(q => q.got) && !cols.some(q => q.kind === 'free');
}
function heroCard(c) {
  const x = X(), {h} = x, a = c.kind === 'line' ? c.target : c;
  const hero = h('div', 'hd-hero' + (c.got ? ' got' : ''));
  if (c.kind === 'line') hero.append(badge(a, 64)); else if (c.kind === 'sealed') hero.append(sealedBadge(64)); else hero.append(h('span', 'ico', MISC[c.kind] || '·'));
  const tx = h('div', 'tx'); tx.append(h('b', null, labOf(c)));
  const desc = c.kind === 'line' ? ds(a) : c.kind === 'sealed' ? t('hd_hidden_d') : '';
  if (desc) tx.append(h('p', null, desc));
  const st = h('div', 'st' + (c.got ? '' : ' todo'));
  if (c.got) st.append(h('span', null, c.kind === 'free' ? t('hd_in_wardrobe') : a.hidden ? t('hd_revealed') : t('hd_done1')));
  else if (a.settle) st.append(h('span', 'settle', t('hd_settle')));
  else if ((a.need || 1) > 1) { const hv = Math.min(a.have || 0, a.need); st.append(needle(hv, a.need, 160), h('span', null, x.big(hv) + ' / ' + x.big(a.need))); }
  else st.append(h('span', null, t('hd_todo')));
  if (c.got && readyNow()) st.append(h('span', 'hd-ready', t('hd_ready')));
  tx.append(st);
  const go = goBtn(c); if (go) { const ac = h('div', 'acts'); ac.append(go); tx.append(ac); }
  hero.append(tx);
  return hero;
}
function finishTree(T, C, bottom, draw) {
  C.style.height = Math.max(bottom + 8, 0) + 'px';
  const more = () => T.classList.toggle('more', T.scrollHeight - T.scrollTop - T.clientHeight > 4);
  more(); T.onscroll = more;
  if (!draw) return;
  const lv = X().lvl(), d = D();
  if (lv === 'off') return;
  if (lv === 'lite') { C.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'}); return; }
  // 从树根往下走线（clip 从上往下打开 --d-seam）；节点随针头经过依次淡入
  const wires = C.querySelector('.hd-wires'), H = Math.max(1, bottom);
  wires.animate([{clipPath: 'inset(0 0 100% 0)'}, {clipPath: 'inset(0 0 0 0)'}], {duration: d.seam, delay: d.fold, easing: EC().sew, fill: 'backwards'});
  C.querySelectorAll('.hd-node, .hd-ms, .hd-knot, .hd-or, .hd-hero').forEach(e => {
    const k = Math.min(1, (e.offsetTop || 0) / H);
    e.animate([{opacity: 0}, {opacity: 1}], {duration: d.fold, delay: d.fold + Math.round(d.seam * k * .85), easing: 'linear', fill: 'backwards'});
  });
}

// ---------------------------------------------------------------- 选中 + 底部详情区
function select(k, user) {
  if (!S.items[k]) return;
  S.sel = k;
  S.el.querySelectorAll('.hd-node.sel, .hd-ms.sel').forEach(e => e.classList.remove('sel'));
  const el = S.el.querySelector(`.hd-canvas [data-key="${CSS.escape(k)}"]`); if (el) { el.classList.add('sel'); if (user) el.scrollIntoView({block: 'nearest'}); }
  const box = S.el.querySelector('.hd-det'); if (!box || box.hidden) return;
  det(box, S.items[k]);
  if (user && X().lvl() === 'full') box.firstElementChild && box.animate([{opacity: .4}, {opacity: 1}], {duration: D().fold, easing: 'linear'});
}
function det(box, it) {
  const x = X(), {h} = x, c = it.c, a = c.kind === 'line' ? c.target : c;
  const out = [];
  if (c.kind === 'line') out.push(badge(a, 44)); else if (c.kind === 'sealed') out.push(sealedBadge(44)); else out.push(h('span', 'ico', MISC[c.kind] || '·'));
  const r1 = h('div', 'a'); r1.append(h('b', null, labOf(c)));
  const desc = c.kind === 'line' ? ds(a) : c.kind === 'sealed' ? t('hd_hidden_d') : '';
  if (desc) r1.append(h('small', null, desc));
  out.push(r1);
  const go = goBtn(c); out.push(go || h('span'));
  const r2 = h('div', 'z');
  if (c.kind !== 'sealed') {
    if (!c.got && a.settle) r2.append(h('span', 'pg settle', t('hd_settle')));
    else if (!c.got && (a.need || 1) > 1) { const hv = Math.min(a.have || 0, a.need), p = h('span', 'pg'); p.append(needle(hv, a.need, 120), h('span', null, x.big(hv) + ' / ' + x.big(a.need))); r2.append(p); }
    else r2.append(h('span', 'pg' + (c.got ? ' ok' : ''), c.got ? (a.hidden ? t('hd_revealed') : t('hd_done1')) : t('hd_todo')));
  }
  // 条件全满足、还没买：底部不再指向某个「下一步」，直接说可以买了
  if (readyNow()) r2.append(h('span', 'pg ok hd-ready', t('hd_ready')));
  // 再往上一档是哪些称号的条件（反查，同族；名字能点 → 那个称号的详情页）
  const up = c.kind === 'line' && !it.step ? (c.up || [])[0] : null;
  if (up) {
    const u = h('span', 'up');
    const parts = t('hd_up', {a: '\u0001', n: x.big(up.need), t: '\u0002'}).split(/(\u0001|\u0002)/);
    parts.forEach(p => {
      if (p === '\u0001') u.append(h('b', null, nm(up)));
      else if (p === '\u0002') up.titles.forEach((tt, i) => {
        if (i) u.append(document.createTextNode(LANG === 'zh' || LANG === 'ja' ? '、' : ', '));
        if (x.cat(tt.id)) { const b = h('button', 'hd-tl', nm(tt)); b.type = 'button'; b.onclick = () => { if (!S.ids.includes(tt.id)) S.ids.splice(S.ids.indexOf(S.id) + 1, 0, tt.id); show(tt.id, 'jump'); }; u.append(b); }
        else u.append(h('b', null, nm(tt)));
      });
      else if (p) u.append(document.createTextNode(p));
    });
    r2.append(u);
  }
  out.push(r2);
  box.replaceChildren(...out);
  box.setAttribute('aria-live', 'polite');
}
function goBtn(c) {
  const x = X(), {h} = x, name = x.nameOf(S.id), back = {label: t('hd_back_to', {t: name})};
  const mk = (txt, fn) => { const b = h('button', 'btn hd-go', txt); b.type = 'button'; b.onclick = () => fn(b); return b; };
  if (c.kind === 'line' && c.target && c.target.id) return mk(t('hd_go_ach'), b => x.openAch(c.target.id, b, back));
  if (c.kind === 'count') return mk(t('hd_go_ach'), b => x.openSW({}, b, back));
  if (c.kind === 'secret') return mk(t('hd_go_ach'), b => x.openSW({kind: 'champs'}, b, back));
  // 「拥有 N 个 X 档以上称号」：回到名人堂的「已拥有」页签（详情关掉，页签切过去，焦点放在页签上）
  if (c.kind === 'own') return mk(t('hd_go_owned'), () => { close(); x.setSeg('owned'); const sg = fm().dw.querySelector('.fm-seg [data-seg=owned]'); sg && sg.focus(); });
  return null;
}
// 买下后硬币飞到详情页的价格上（fame.js buy() 调）
function buyTarget() { if (!isOpen()) return null; const box = S.el.querySelector('.hd-act'); return box ? {box, price: box.querySelector('.hd-price'), btn: box.querySelector('.hd-main')} : null; }

// ---------------------------------------------------------------- 样式（只用 :root token）
const css = document.createElement('style');
css.textContent = `
.fm-panel > .hd{position:absolute;inset:0;z-index:4;display:grid;grid-template-rows:auto minmax(0,1fr);background:var(--bg);color:var(--text);--lw:440px}
.fm-panel > .hd[hidden]{display:none}
@media (max-width:1100px){.fm-panel > .hd{--lw:340px}}
.hd-top{display:flex;align-items:center;gap:12px;min-height:52px;padding:8px 20px;border-bottom:1px solid var(--line)}
.hd-back{display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 12px 0 8px;border-radius:var(--r-md);border:1px solid var(--line-strong);background:var(--surface-1);color:var(--text);font-size:var(--fs-lg);font-weight:var(--fw-semibold);white-space:nowrap;cursor:pointer;transition:background-color var(--d-fast) var(--ease-out)}
.hd svg[viewBox="0 0 16 16"]{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.hd-crumb{font-size:var(--fs-md);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.hd-sp{flex:1}
.hd-pager{display:flex;align-items:center;gap:4px;font-size:var(--fs-md);font-weight:var(--fw-medium);font-variant-numeric:tabular-nums;color:var(--text-2)}
.hd-pager[hidden]{display:none}
.hd-pager button{width:32px;height:32px;border-radius:var(--r-sm);border:1px solid var(--line-strong);background:transparent;color:var(--text-2);display:grid;place-items:center;cursor:pointer}
.hd-pager button:disabled{opacity:.35;cursor:default}
.hd-pos{min-width:64px;text-align:center}
@media (hover:hover) and (pointer:fine){.hd-back:hover,.hd-pager button:not(:disabled):hover{background:var(--surface-2)}}
.hd :is(button,[tabindex]):focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.hd-body{display:grid;grid-template-columns:var(--lw) minmax(0,1fr);min-height:0}
.hd-l{padding:20px 24px 20px 28px;display:flex;flex-direction:column;gap:14px;min-height:0;overflow-y:auto;scrollbar-gutter:stable;border-right:1px solid var(--line)}
.hd-id{display:flex;gap:14px;align-items:center}
.hd-emb{flex:none;width:64px;height:64px;display:grid;place-items:center;border-radius:var(--r-lg);background:var(--surface-1);border:1px solid var(--line)}
.hd-idt{min-width:0;display:flex;flex-direction:column;gap:4px}
.hd-tier{display:flex;align-items:center;gap:6px;font-size:var(--fs-sm);font-weight:var(--fw-medium);color:var(--text-2);white-space:nowrap}
.hd-tier svg{display:block;flex:none}
.hd-name{margin:0;font-size:var(--fs-4xl);font-weight:var(--fw-semibold);letter-spacing:-.01em;overflow-wrap:anywhere;text-wrap:balance}
.hd-act{display:flex;flex-direction:column;gap:6px;padding:10px 10px 10px 14px;border-radius:var(--r-md);background:var(--surface-1);border:1px solid var(--line)}
.hd-ar{display:flex;align-items:center;gap:12px}
.hd-price{flex:1;display:flex;align-items:center;gap:6px;font-size:var(--fs-xl);font-weight:var(--fw-semibold);font-variant-numeric:tabular-nums}
.hd-price.free{color:var(--text-2)}
.hd-act .btn{min-width:104px;height:34px;padding:0 14px;font-size:var(--fs-md);font-weight:var(--fw-semibold);letter-spacing:0;flex:none;white-space:nowrap}
.hd-act .btn.hd-ghost{background:transparent;border:1px dashed var(--chalk);color:var(--text-2);cursor:default}
.hd-note{font-size:var(--fs-sm);color:var(--muted)}
.hd-link{padding:0;border:0;background:none;color:var(--gwen-hi);font:inherit;cursor:pointer;border-bottom:1px dashed currentColor}
.hd-tryh{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.hd-tryh h3{margin:0;font-size:var(--fs-xl);font-weight:var(--fw-semibold)}
.hd-seg{display:inline-flex;padding:2px;border-radius:var(--r-md);background:var(--surface-1);border:1px solid var(--line)}
.hd-seg button{height:28px;padding:0 12px;border:0;border-radius:var(--r-sm);background:transparent;color:var(--muted);font-size:var(--fs-md);font-weight:var(--fw-medium);white-space:nowrap;cursor:pointer;transition:background-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out)}
.hd-seg button.on{background:var(--surface-3);color:var(--text)}
.hd-try{display:flex;flex-direction:column;gap:10px;min-height:0}
.hd-card{width:min(220px,100%);container-type:inline-size}
.hd-card .pt-mem{pointer-events:none}
.hd-sub{display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:var(--fs-sm);color:var(--muted)}
.hd-chip{min-height:28px;padding:0 12px;border-radius:var(--r-pill);border:1px solid var(--line-strong);background:transparent;color:var(--text-2);font-size:var(--fs-sm);white-space:nowrap;cursor:pointer}
.hd-chip.on{border-color:var(--text-2);color:var(--text);background:var(--surface-3)}
.hd-stage{position:relative;border-radius:var(--r-lg);overflow:hidden;border:1px solid var(--line);background:var(--surface-1)}
.hd-stage img{display:block;width:100%;height:auto}
.hd-tree.wait{background:repeating-linear-gradient(135deg,transparent 0 6px,var(--surface-1) 6px 7px);border-radius:var(--r-lg)}
.hd-stage.skel{aspect-ratio:1650/1986;background:repeating-linear-gradient(135deg,var(--surface-1) 0 6px,var(--surface-2) 6px 7px)}
.hd-stage.err{display:flex;flex-direction:column;align-items:flex-start;gap:10px;padding:16px;font-size:var(--fs-md);color:var(--text-2)}
.hd-stage.err p{margin:0}
.hd-r{position:relative;display:grid;grid-template-rows:auto minmax(0,1fr) auto;gap:8px;min-height:0;padding:16px 24px 14px}
.hd-rh{display:flex;align-items:baseline;gap:12px}
.hd-rh h3{margin:0;font-size:var(--fs-xl);font-weight:var(--fw-semibold)}
.hd-cnt{margin:0;font-size:var(--fs-md);color:var(--text-2);font-variant-numeric:tabular-nums}
.hd-tree{position:relative;min-height:0;overflow-y:auto;overflow-x:hidden;scrollbar-gutter:stable}
.hd-canvas{position:relative;min-height:100%}
.hd-terr{display:flex;flex-direction:column;align-items:center;gap:10px;padding:40px 16px;color:var(--text-2);font-size:var(--fs-md)}
.hd-terr p{margin:0}
.hd-wires{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none}
.hd-wires .done{stroke:var(--gwen);stroke-width:2;fill:none}
.hd-wires .todo{stroke:var(--chalk);stroke-width:1.5;fill:none;stroke-dasharray:3 3.5}
.hd-wires .kn{fill:var(--bg);stroke:var(--chalk);stroke-width:1.5}.hd-wires .kn.on{fill:var(--gwen);stroke:var(--gwen)}
.hd-root{position:absolute;left:50%;top:4px;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center;gap:6px;max-width:90%}
.hd-root.row{flex-direction:row;gap:10px}
.hd-rtag{display:grid;place-items:center;padding:4px;border-radius:var(--r-lg);background:var(--surface-2);border:1px solid var(--line-strong)}
.hd-knot{position:absolute;transform:translate(-50%,-50%);padding:2px 10px;border-radius:var(--r-pill);background:var(--bg);border:1px solid var(--line-strong);font-size:var(--fs-xs);font-weight:var(--fw-semibold);color:var(--text-2);white-space:nowrap;z-index:1}
.hd-knot.ok{border-color:var(--gwen);color:var(--gwen-hi)}
.hd-or{position:absolute;transform:translate(-50%,-50%);padding:0 4px;background:var(--bg);font-size:var(--fs-md);font-weight:var(--fw-semibold);color:var(--text-2);z-index:1}
.hd-node{position:absolute;transform:translateX(-50%);width:var(--nw,200px);display:flex;align-items:center;gap:10px;padding:8px 10px 8px 8px;border-radius:var(--r-md);border:1px solid var(--line);background:var(--surface-1);color:inherit;text-align:left;font:inherit;z-index:1;cursor:pointer;transition:background-color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.hd-node > .bdg{flex:none}
.hd-node .tx{flex:1;display:flex;flex-direction:column;gap:4px;min-width:0}
.hd-node .n{font-size:var(--fs-md);font-weight:var(--fw-semibold);color:var(--text);display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere;text-wrap:pretty}
.hd-node .d{font-size:var(--fs-xs);color:var(--muted);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;text-wrap:pretty}
.hd-node .p{display:flex;flex-wrap:wrap;align-items:center;gap:2px 6px;font-size:var(--fs-sm);font-weight:var(--fw-semibold);font-variant-numeric:tabular-nums;color:var(--text-2)}
.hd-node .p > span{white-space:nowrap}
.hd-node.got .p{color:var(--gwen-hi)}
.hd-node.dim{opacity:.55}
.hd-node .ico,.hd-det .ico,.hd-hero .ico{flex:none;width:40px;height:40px;display:grid;place-items:center;border-radius:var(--r-pill);border:1.5px dashed var(--chalk);color:var(--text-2);font-size:var(--fs-lg);font-weight:var(--fw-semibold)}
.hd-node.got .ico,.hd-hero.got .ico{border-style:solid;border-color:var(--gwen);color:var(--gwen-hi)}
@media (hover:hover) and (pointer:fine){.hd-node:hover,.hd-ms:hover{background:var(--surface-2)}}
.hd-node.sel,.hd-ms.sel{background:var(--surface-3);border-color:var(--text-2)}
.hd-ms{position:absolute;transform:translateX(-14px);display:flex;align-items:center;gap:8px;min-height:28px;padding:3px 8px 3px 3px;border-radius:var(--r-md);border:1px solid transparent;background:transparent;color:inherit;font:inherit;z-index:1;cursor:pointer}
.hd-ms.tl[data-tip]:is(:hover,:focus-visible)::after{left:auto;right:calc(100% + 6px)}
.hd-ms > .bdg{flex:none;width:22px;height:22px}
.hd-ms .n{font-size:var(--fs-xs);font-weight:var(--fw-medium);color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.hd-ms.got .n{color:var(--text-2)}
.hd-ms[data-tip]:is(:hover,:focus-visible)::after{content:attr(data-tip);position:absolute;left:calc(100% + 6px);top:50%;transform:translateY(-50%);max-width:220px;width:max-content;padding:4px 8px;border-radius:var(--r-sm);background:var(--surface-3);border:1px solid var(--line-strong);color:var(--text);font-size:var(--fs-sm);white-space:normal;pointer-events:none;z-index:3}
.hd-node.base{z-index:1}
.hd-canvas.short .hd-node{padding:5px 10px 5px 6px}
.hd-node.compact{padding:4px 10px 4px 4px;gap:8px}
.hd-node.compact > .bdg{width:28px;height:28px}
.hd-node.compact .tx > :not(.n){display:none}
.hd-node.compact .n{-webkit-line-clamp:2;font-size:var(--fs-sm)}
.hd-node.tight .p svg{display:none}
.hd-node.tight{gap:6px;padding-left:6px}
.hd-node.tight .n{font-size:var(--fs-sm);hyphens:auto}
.hd-node.tight > .ico{width:26px;height:26px;font-size:var(--fs-sm)}
.hd-price b{font-family:var(--sans);font-variant-numeric:tabular-nums}
.hd-tree.more{-webkit-mask-image:linear-gradient(to bottom,black calc(100% - 24px),transparent);mask-image:linear-gradient(to bottom,black calc(100% - 24px),transparent)}
.hd-hero{position:absolute;left:50%;transform:translateX(-50%);width:min(460px,calc(100% - 8px));padding:16px 18px;border-radius:var(--r-lg);border:1px solid var(--line-strong);background:var(--surface-1);display:flex;gap:16px;align-items:flex-start;z-index:1}
.hd-hero .ico{width:64px;height:64px;font-size:var(--fs-3xl)}
.hd-hero .tx{min-width:0;display:flex;flex-direction:column;gap:4px}
.hd-hero b{font-size:var(--fs-2xl);font-weight:var(--fw-semibold);overflow-wrap:anywhere}
.hd-hero p{margin:0;font-size:var(--fs-md);color:var(--text-2);text-wrap:pretty}
.hd-hero .st{margin-top:6px;display:flex;align-items:center;flex-wrap:wrap;gap:4px 10px;font-size:var(--fs-md);font-weight:var(--fw-semibold);font-variant-numeric:tabular-nums;color:var(--gwen-hi)}
.hd-hero .st.todo{color:var(--text-2)}
.hd-hero .st .hd-ready{font-weight:var(--fw-medium);color:var(--text-2)}
.hd-hero .acts{margin-top:8px;display:flex;gap:8px}
.hd-det{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:4px 14px;align-items:center;min-height:76px;padding:12px 14px;border-radius:var(--r-lg);border:1px solid var(--line-strong);background:var(--surface-3)}
.hd-det[hidden]{display:none}
.hd-det > .bdg,.hd-det > .ico{grid-row:1 / span 2}
.hd-det .a{display:flex;flex-direction:column;gap:2px;min-width:0}
.hd-det .a b{font-size:var(--fs-lg);font-weight:var(--fw-semibold);overflow-wrap:anywhere}
.hd-det .a small{font-size:var(--fs-sm);color:var(--text-2);text-wrap:pretty}
.hd-det .z{grid-column:2;display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px;min-width:0;font-size:var(--fs-sm);color:var(--muted)}
.hd-det .pg{display:flex;align-items:center;gap:8px;font-weight:var(--fw-semibold);font-variant-numeric:tabular-nums;color:var(--text-2);flex:none}
.hd-det .pg.ok{color:var(--gwen-hi)}
.hd-det .up b{color:var(--text-2);font-weight:var(--fw-medium)}
.hd-tl{padding:0;border:0;background:none;color:var(--text);font:inherit;font-weight:var(--fw-medium);cursor:pointer;border-bottom:1px dashed var(--line-strong)}
.hd-det .hd-go{grid-column:3;grid-row:1 / span 2;height:32px;padding:0 14px;white-space:nowrap;font-size:var(--fs-md);letter-spacing:0}
@media (max-width:1100px){.hd-l{padding:14px 16px 14px 20px;gap:10px}.hd-emb{width:52px;height:52px}.hd-name{font-size:var(--fs-3xl)}.hd-r{padding:12px 16px 10px}
  .hd-det{padding:8px 10px;gap:2px 10px;min-height:72px}.hd-det .hd-go{height:30px;padding:0 10px}.hd-det .a small{display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}.hd-det .up{flex-basis:100%}}
html[data-motion=lite] .hd *,html[data-motion=off] .hd *{transition:none}
`;
document.head.append(css);

W.FDET = {open, close, isOpen, refresh, suspend, resume, buyTarget, tryId: () => (fm() ? fm().tryId : ''), _S: S};
}
