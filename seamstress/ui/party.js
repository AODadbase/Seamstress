// 组排页主体（U5；plan E.9 / E.7 / E.7b / E.6b，分镜 u0-storyboard-r3.1 §5）：成员行、三个盘口、上一局结算横幅、小队币榜、
// 今日赚 SS币、好友、右侧抽屉（好友资料 / 币明细 + 还款）、借款确认框、顶栏币胶囊（+ 别针欠条）、组排 tab 的粉色线结。
// 只用 :root token；时长读 MO.D、缓动读 MO.EC / MO.E；档位只问 MO.level()；JS 动效全在共享时钟或 WAAPI 上（__moAdv 可逐帧推进）。
// 空闲 = 零循环：没有 infinite 动画，倒计时只换文字（setTimeout，不订阅 MO.run）。
// U6 的称号缎带 / 单挑卡、U7 的组队战报挂在这里留的钩子上：.pt-rb[data-pid]、#pt-duels、PARTYUI.onBanner。
{
const W = window, NS = 'http://www.w3.org/2000/svg';
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = () => MO.D, EC = () => MO.EC;
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : (Number.isFinite(+v) && v !== null && v !== '' ? +v : null));
const fmt = v => { const n = num(v); return n == null ? '—' : Math.round(n).toLocaleString(); };
const sgn = v => { const n = num(v); return n == null ? '—' : (n > 0 ? '+' : n < 0 ? '−' : '') + fmt(Math.abs(n)); };
const tone = v => { const n = num(v); return n > 0 ? 'up' : n < 0 ? 'down' : 'zero'; };
const champ = p => (W.RECAP && RECAP.names.champ ? RECAP.names.champ(p) : p && p.champion) || '—';   // U7（gate U2 L4）：英雄名按 cid 本地化
const ini = s => (String(s || '?').trim()[0] || '?').toUpperCase();
const visible = () => !W.NAV || NAV.page === 'party';
// 设置（index.html 顶层的 `let SET`：不是 window 的属性，所以不能用 W.SET 判断）
const GEN = () => (typeof SET !== 'undefined' && SET && SET.general) || null;
const MKTS = ['dmg', 'tank', 'both'];
// 阶段线（UI 刷新 2.2 §3.2）：客户端阶段 → 四段之一；-1 = 不在组排流程里（主页 / 没连客户端）
const PH = ['lobby', 'champ', 'game', 'post'];
const PH_OF = {Lobby: 0, Matchmaking: 0, ReadyCheck: 0, ChampSelect: 1, GameStart: 2, InProgress: 2, Reconnect: 2, WaitingForStats: 3, PreEndOfGame: 3, EndOfGame: 3};
const relayOk = v => !!(v && v.relay && v.relay.configured && v.bets && !['no_relay', 'disabled'].includes(v.bets.reason));
const NO_RELAY = ['no_relay', 'old_relay', 'disabled'];
const MKT_GLYPH = {dmg: 'top_dmg_party', tank: 'tank', both: 'sp_both_crowns'};
const POS = {TOP: 'top', JUNGLE: 'jg', MIDDLE: 'mid', MID: 'mid', BOTTOM: 'bot', BOT: 'bot', UTILITY: 'sup', SUPPORT: 'sup'};
const posName = r => (POS[r] ? t('rc_pos_' + POS[r]) : '');
const ERR = {insufficient: 'err_insufficient', closed: 'err_closed', locked: 'err_locked', bad_amount: 'err_bad_amount', max_stake: 'err_max_stake',
  old_relay: 'err_old_relay', offline: 'err_offline', in_debt: 'err_in_debt', loan_limit: 'err_loan_limit', nothing_owed: 'err_nothing_owed'};

const S = {view: null, err: '', board: null, coins: null, friends: null, rev: null, brev: null, cseq: null, csq: null, debt: 0, first: true,
  members: new Map(), seen: new Set(), timer: null, timerT: 0, tid: 0, prevState: '', prevRound: '', settledRound: '', inputs: {}, pv: {}, pvT: {},
  bad: {}, expect: 0, holdUntil: 0, pendEarn: 0, loading: false, again: false, drawer: null, dlg: null};

// ---------- 小字形（全部自绘，只用 token） ----------
function glyph(m) {
  const id = W.BADGE && BADGE.glyphId(MKT_GLYPH[m]);
  const s = sv('svg', {viewBox: '0 0 512 512', class: 'pt-glyph', 'aria-hidden': 'true', focusable: 'false'});
  if (id) sv('use', {href: '#' + id + '-s'}, s);
  return s;
}
// 头像圈：我 = --gwen 平针；队友在线 = --silver 实线 + --ok 点；离线 / 未装 = --chalk 点线（G.5）
function avatar(name, kind) {
  const a = h('span', 'pt-av ' + kind);
  a.append(h('span', 'pf'), h('span', 'ini', ini(name)));
  const s = sv('svg', {viewBox: '0 0 40 40', class: 'ring', 'aria-hidden': 'true'}, a);
  sv('circle', {cx: 20, cy: 20, r: 18.5, class: 'r0'}, s);
  a.append(h('i', 'dot'));
  return a;
}
// 缝线进度（静止）：已完成 --gwen 实线，未完成虚线，当前位置停一个针头（G.5 进度）
function seam(v, w = 76) {
  const k = Math.max(0, Math.min(1, (num(v) || 0) / 100)), x = 2 + (w - 14) * k;
  const s = sv('svg', {viewBox: `0 0 ${w} 8`, width: w, height: 8, class: 'pt-seam', 'aria-hidden': 'true'});
  sv('line', {x1: 2, y1: 4, x2: w - 2, y2: 4, class: 'todo'}, s);
  sv('line', {x1: 2, y1: 4, x2: x.toFixed(1), y2: 4, class: 'done'}, s);
  if (W.RECAP) RECAP.needleHead(s, x, 4, .8);
  return s;
}
// 两针勾（今日清单已完成）/ 粉笔空针眼（未完成）
function tick(done) {
  const s = sv('svg', {viewBox: '0 0 14 14', class: 'pt-tick' + (done ? ' on' : ''), 'aria-hidden': 'true'});
  if (done) { sv('path', {d: 'M2.5 7.5 5.5 10.5', class: 's1'}, s); sv('path', {d: 'M5.5 10.5 11.5 3.5', class: 's2'}, s); }
  else sv('circle', {cx: 7, cy: 7, r: 4.2, class: 'eye'}, s);   // 粉笔点线圈 = 还没缝上的纽扣位（与离线头像圈同一画法）
  return s;
}
// 别针 + 欠条布标（只表示欠款，E.6b / G.5）
function pinTag() {
  const s = sv('svg', {viewBox: '0 0 18 14', class: 'pt-pin', 'aria-hidden': 'true'});
  sv('path', {d: 'M5 3.5h10.5l-1.6 4.5 1.6 4.5H5Z', class: 'tag'}, s);
  sv('path', {d: 'M7.5 7h5M7.5 9.4h3.4', class: 'ln'}, s);
  sv('path', {d: 'M2 9.5 9.5 1.6a1.3 1.3 0 0 1 1.8 1.8L4 11', class: 'pin'}, s);
  sv('circle', {cx: 2.6, cy: 10.6, r: 1.3, class: 'head'}, s);
  return s;
}
// 币榜：最多 = 金线轴（第 1 名才用金）；最少 = 松开的线头（粉笔）
function spool() {
  const s = sv('svg', {viewBox: '0 0 12 14', class: 'pt-spool', 'aria-hidden': 'true'});
  sv('rect', {x: 1, y: 1, width: 10, height: 2, rx: 1, class: 'end'}, s); sv('rect', {x: 1, y: 11, width: 10, height: 2, rx: 1, class: 'end'}, s);
  sv('path', {d: 'M3 4h6M3 6h6M3 8h6M3 10h6', class: 'wind'}, s);
  return s;
}
function looseEnd() {
  const s = sv('svg', {viewBox: '0 0 14 14', class: 'pt-loose', 'aria-hidden': 'true'});
  sv('path', {d: 'M1.5 11C4 11 4.5 4 7.5 4S10 9 12.5 6', class: 'th'}, s);
  sv('circle', {cx: 12.5, cy: 6, r: 1.1, class: 'kn'}, s);
  return s;
}
function coin14() { return W.COIN ? COIN.el(14) : h('span'); }

// ---------- 骨架 ----------
let root, els = {};
function build() {
  if (W.RECAP && RECAP.ensureCss) RECAP.ensureCss();          // 借用的蕾丝 / 针头构件的样式（recap.js 默认第一次打开回顾时才注入）
  const host = document.querySelector('#scr-party .party-ph') || document.querySelector('#scr-party .content');
  if (!host) return false;
  root = h('div', 'content pt'); root.id = 'pt';
  // UI 刷新 2.2 §3.2（量体台 + 一本账）：标题行 = 组排 + 阶段线（大厅 → 英雄选择 → 对局 → 结算，针停在当前阶段）+ "跟随谁"芯片；
  // 主角 = 五列等宽成员布片（我第一列）；押注带只在开盘后出现（没开盘一行、没连中转不出现）；右栏 = 一本账（余额 + 今天还能赚 + 币榜）+ 常一起排的人
  root.innerHTML = `
  <div class="pt-head"><h2 class="pt-h2"></h2><div class="pt-phase" role="img"><span class="pt-ndl" aria-hidden="true"></span></div><span class="pt-recon" hidden></span></div>
  <div class="pt-grid">
    <div class="pt-main">
      <section class="pt-card pt-squad" aria-labelledby="pt-sq-h"><h3 id="pt-sq-h" class="sr-only"></h3><div class="pt-mems" role="list"></div></section>
      <section class="pt-setup" hidden><div class="tx"><b></b><p></p><p class="more" hidden></p></div><button type="button" class="btn" data-act="relay-what"></button><button type="button" class="btn fill" data-act="relay"></button></section>
      <section class="pt-card pt-bets" aria-labelledby="pt-bt-h">
        <div class="pt-bhead"><span class="pt-pill"></span><h3 id="pt-bt-h" class="pt-btt"></h3><p class="pt-bline"></p><span class="pt-timer"></span></div>
        <div class="pt-tl" hidden><i class="done"></i></div>
        <div id="pt-duels"></div>
        <div class="pt-closed" hidden></div>
        <div class="pt-mkts"></div>
        <p class="pt-rules"></p>
        <div class="pt-banner" hidden></div>
      </section>
    </div>
    <aside class="pt-side">
      <!-- 一本账（DESIGN §3.2）：余额 + 今日净额、今天还能赚（.pt-earn）、币榜（.pt-board，中转可用时才有）；"与队友输赢""今日手续费"进明细抽屉 -->
      <section class="pt-card pt-ledger" aria-labelledby="pt-er-h"><div class="pt-earn"></div><div class="pt-board" aria-labelledby="pt-bd-h"></div></section>
      <section class="pt-card pt-friends" aria-labelledby="pt-fr-h"></section>
    </aside>
  </div>`;
  host.replaceWith(root);
  const q = s => root.querySelector(s);
  els = {h2: q('.pt-h2'), phase: q('.pt-phase'), ndl: q('.pt-ndl'), recon: q('.pt-recon'), mems: q('.pt-mems'), sqh: q('#pt-sq-h'), pill: q('.pt-pill'), bth: q('#pt-bt-h'), bline: q('.pt-bline'),
    timer: q('.pt-timer'), closed: q('.pt-closed'), mkts: q('.pt-mkts'), rules: q('.pt-rules'), banner: q('.pt-banner'), board: q('.pt-board'),
    earn: q('.pt-earn'), friends: q('.pt-friends'), bets: q('.pt-bets'), setup: q('.pt-setup'), tl: q('.pt-tl')};
  // 阶段线：四段，针停在当前阶段
  PH.forEach((k, i) => { if (i) els.phase.append(h('i', 'ln')); const st = h('span', 'st'); st.dataset.i = i; els.phase.append(st); });
  els.phase.append(els.ndl);
  els.ndl.innerHTML = '<svg viewBox="0 0 16 10" aria-hidden="true"><path class="sh" d="M1 5H12"/><path class="tp" d="M12 5L15.5 5"/><ellipse class="ey" cx="3.2" cy="5" rx="1.6" ry=".9"/></svg>';
  // "组排·跟随？"芯片（index.html 顶栏 → 组排页标题行，George 2026-12-16 同意）：同一个元素，renderParty() 照常更新它
  const cp = document.getElementById('c-party');
  if (cp) { cp.classList.add('pt-follow'); els.recon.after(cp); }
  root.addEventListener('click', onClick);
  // 顶栏币胶囊（C.7；R-007 B1 起是 16px 四孔纽扣币 + 余额 + 平针；有欠款时右侧别针 + 欠条 + 欠款数）
  const hd = document.querySelector('header'), brand = hd && hd.querySelector('.brand');
  if (hd && W.COIN) {
    const b = h('button', 'pt-capbtn'); b.id = 'pt-cap'; b.type = 'button';
    els.cap = COIN.capsule(0); els.cap.removeAttribute('role');
    els.debt = h('span', 'pt-debt'); els.debt.hidden = true; els.debt.append(pinTag(), h('b'));
    b.append(els.cap, els.debt); b.onclick = () => openDrawer('ledger', null, b);
    // 紧跟品牌字之后的页签（R-007 B1：V4.1 顶栏的配乐 / 组排页签）；没有页签时紧跟品牌字。币胶囊不能被挤出窗口
    const tabs = hd.querySelector('#hdr-tabs');
    (tabs ? tabs.after(b) : brand ? brand.after(b) : hd.prepend(b));
    els.capbtn = b;
  }
  // 组排的活动标记：粉色线结（plan 696：压注开放 / 有单挑 / 队友上线；"新 / 未读"）。N1：切换器删除后挂在配乐屏左缘的接缝把手上，
  // 打在把手平针上、针眼上方（同样的触发条件）；把手的 aria-label / title 由 nav.js 一并说明（NAV.setUnread）
  const tab = document.querySelector('#scr-music .seam-handle');
  if (tab) {
    const k = h('i', 'pt-knot'); k.hidden = true;
    k.innerHTML = '<svg viewBox="0 0 12 12" aria-hidden="true"><path class="tl" d="M6 7.2l2 3.8M6 7.2l-.8 4"/><circle class="kn" cx="6" cy="5" r="3.2"/><circle class="pk" cx="4.9" cy="4.3" r=".55"/><circle class="pk" cx="7.1" cy="4.1" r=".55"/><circle class="pk" cx="6" cy="6.2" r=".55"/></svg>';
    tab.append(k); els.knot = k;
  }
  document.addEventListener('nav:change', e => { if (e.detail && e.detail.page === 'party') { markSeen(); if (S.again) load(); } });
  document.addEventListener('i18n:applied', () => render());
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('focusin', onFocusIn);
  return true;
}

// ---------- 数据 ----------
async function load() {
  if (S.loading) { S.again = true; return; }
  S.loading = true; S.again = false;
  try {
    const v = await api('party_view');
    S.view = v; S.err = '';
    if (v && v.board_rev !== S.brev) { S.brev = v.board_rev; loadBoard(); }
  } catch (e) { S.err = (e && (e.code || e.message)) || 'error'; if (!S.board) loadBoard(); }   // 组排数据失败时币榜照样自己拉（不停在"加载中"）
  S.loading = false;
  render();
  if (S.again) load();
}
async function loadBoard() { try { S.board = await api('coin_board'); } catch (e) { S.board = {err: (e && e.code) || 'error'}; } renderBoard(); }
async function loadCoins() { try { S.coins = await api('coins'); } catch (e) { S.coins = S.coins || {err: (e && e.code) || 'error'}; } renderEarn(); }
async function loadFriends() { try { S.friends = (await api('friends')).friends || []; } catch (e) { S.friends = S.friends || {err: (e && e.code) || 'error'}; } renderFriends(); }

// index.html 的 state 轮询（250ms）每次调这里：只有版本号变了才拉
function onState(s) {
  if (!root) return;
  if (S.first) { S.first = false; if (els.cap && num(s.coins) != null) setBal(s.coins); loadCoins(); loadFriends(); }
  if (s.party_rev !== S.rev) { S.rev = s.party_rev; load(); loadFriends(); }
  if (s.coin_seq !== S.csq) { if (S.csq != null) loadCoins(); S.csq = s.coin_seq; }
  if (num(s.debt) != null && s.debt !== S.debt) { S.debt = s.debt; renderDebt(); if (S.coins && !S.coins.err) loadCoins(); }
  const ev = Array.isArray(s.coin_events) ? s.coin_events : [];
  for (const e of ev) {
    if (S.cseq != null && e.seq <= S.cseq) continue;
    S.cseq = Math.max(S.cseq || 0, e.seq);
    coinEvent(e);
  }
  if (S.cseq == null && num(s.coin_seq) != null) S.cseq = s.coin_seq;
  if (els.cap && !els.cap._an?.length && !els.cap._roll && num(s.coins) != null && s.coins !== els.cap._bal && !S.pendEarn && !S.holdUntil) setBal(s.coins);
}
function setBal(n) { if (!els.cap) return; els.cap._bal = n; els.cap.querySelector('.coin-num').textContent = fmt(n); els.capbtn.title = t('pt_cap_tip', {b: fmt(n)}); els.capbtn.setAttribute('aria-label', t('coin_balance') + ' ' + fmt(n)); }
function coinEvent(e) {
  if (!els.cap) return;
  const a = num(e.amount) || 0;
  if (a < 0) {
    if (S.expect >= -a) { S.expect += a; return; }       // 自己刚下的注：提交时已经播过抽线
    return COIN.spend(els.cap, -a);
  }
  if (a > 0) {
    // 结算赢钱：等横幅（分镜 700ms 处币胶囊缝紧一针）。横幅先到 → 等到 holdUntil；事件先到 → 先存着，横幅播时再放，最多等 --d-hold
    if (e.kind === 'bet_settle') {
      if (S.holdUntil) { const w = Math.max(0, S.holdUntil - MO.now()); S.holdUntil = 0; return void MO.wait(w).then(() => COIN.earn(els.cap, a)); }
      S.pendEarn = (S.pendEarn || 0) + a; clearTimeout(S.pendT);
      S.pendT = setTimeout(() => { const x = S.pendEarn; S.pendEarn = 0; if (x) COIN.earn(els.cap, x); }, D().hold);
      return;
    }
    return COIN.earn(els.cap, a);
  }
}
function cseq() { return S.cseq; }

// ---------- 渲染 ----------
function render() {
  if (!root) return;
  els.h2.textContent = t('party_tab_title');
  els.sqh.textContent = t('party_members_title');
  els.bth.textContent = t('party_bets_title');
  root.querySelectorAll('[data-k]').forEach(e => { e.textContent = t(e.dataset.k); });
  const v = S.view;
  renderPhase(v);
  renderMembers(v);
  renderSetup(v);
  if (W.FLOW && FLOW.partySplit) try { FLOW.partySplit(els.setup); } catch (e) { console.error(e); }   // 2.2 fix R2-S3："没看到队友？"（flowset.js）
  renderBets(v);
  renderBoard(); renderEarn(); renderFriends(); renderDebt();
  renderKnot(v);
  if (visible()) markSeen();
}

function memKind(m) { return m.me ? 'me' : !m.seamstress ? 'none' : m.old ? 'old' : 'on'; }
// 阶段线：四段文字 + 走过的段 --gwen 实线、没到的粉笔点线；针停在当前阶段前。换阶段 = 针沿线走过去（词汇表"阶段切换"：--d-hero --ease-sew）
function renderPhase(v) {
  const ph = v && v.phase ? v.phase : (typeof lastPhase !== 'undefined' ? lastPhase : 'None');
  const at = PH_OF[ph] != null ? PH_OF[ph] : -1;
  const sts = [...els.phase.querySelectorAll('.st')], lns = [...els.phase.querySelectorAll('.ln')];
  sts.forEach((e, i) => { e.textContent = t('pb_ph_' + PH[i]); e.classList.toggle('on', i === at); e.classList.toggle('done', i < at); });
  lns.forEach((e, i) => e.classList.toggle('done', i < at));
  els.phase.setAttribute('aria-label', t('pb_phase_l', {x: at < 0 ? (typeof phaseName === 'function' ? phaseName(ph) : ph) : t('pb_ph_' + PH[at])}));
  els.ndl.hidden = at < 0;
  const rec = !!(v && v.relay && v.relay.configured && (v.relay.error === 'reconnecting' || (v.bets && v.bets.reason === 'offline')));
  els.recon.hidden = !rec; els.recon.textContent = t('pb_reconnecting');
  if (at < 0) { S.phAt = at; return; }
  const x = sts[at].offsetLeft - 20;
  const from = S.phX;
  els.ndl.style.transform = `translateX(${x}px)`;
  if (S.phAt != null && S.phAt >= 0 && S.phAt !== at && from != null && visible()) {
    const lv = lvl();
    if (lv === 'full') els.ndl.animate([{transform: `translateX(${from}px)`}, {transform: `translateX(${x}px)`}], {duration: D().hero, easing: EC().sew});
    else if (lv === 'lite') els.ndl.animate([{opacity: 0}, {opacity: 1}], {duration: D().lite, easing: 'linear'});
  }
  S.phAt = at; S.phX = x;
}
// 没连中转：一块行动带"设置中转"（DESIGN §3.3）；中转版本旧：同一块换成"中转需要更新"
function renderSetup(v) {
  const reason = v && v.bets ? v.bets.reason : '';
  const show = !S.err && !!v && stateOf(v) === 'closed' && NO_RELAY.includes(reason);
  els.setup.hidden = !show;
  if (!show) return;
  const old = reason === 'old_relay';
  els.setup.classList.toggle('old', old);
  els.setup.querySelector('b').textContent = t(old ? 'pb_old_t' : 'pb_setup_t');
  els.setup.querySelector('.tx p').textContent = t(old ? 'pb_old_d' : 'pb_setup_d');
  els.setup.querySelector('.more').textContent = t('pb_setup_what_d');
  const w = els.setup.querySelector('[data-act=relay-what]'); w.textContent = t('pb_setup_what'); w.hidden = old;
  w.setAttribute('aria-expanded', String(!els.setup.querySelector('.more').hidden));
  els.setup.querySelector('[data-act=relay]').textContent = t(old ? 'pb_redeploy' : 'party_relay_setup');
}
function chalkBlock(kind) {
  const e = h('div', 'pt-mem slot pt-chalk k-' + kind); e.setAttribute('role', 'listitem');
  const rings = h('div', 'pt-rings');
  for (let i = 0; i < 4; i++) rings.append(avatar('', 'none'));
  rings.querySelectorAll('.ini').forEach(x => { x.textContent = ''; });
  const tx = h('div', 'pt-ctx');
  tx.append(h('b', null, t(kind === 'solo' ? 'pb_solo_t' : kind === 'error' ? 'pt_err_view' : 'pb_nolobby_t')));
  if (kind !== 'error') tx.append(h('p', null, t(kind === 'solo' ? 'pb_solo_d' : 'pb_nolobby_d')));
  e.append(rings, tx);
  if (kind === 'solo') { const b = h('button', 'btn', t('pt_copy_invite')); b.type = 'button'; b.dataset.act = 'invite'; e.append(b); }
  if (kind === 'error') { const b = h('button', 'btn', t('pt_retry')); b.type = 'button'; b.dataset.act = 'retry'; e.append(b); if (S.err) e.title = String(S.err); }
  return e;
}
// 成员行的显示顺序（我第一列，其余按客户端大厅顺序）。fame.js 挂称号缎带也按这个顺序对行，两边只能用这一个函数。
function memberOrder(v) {
  const raw = (v && Array.isArray(v.members)) ? v.members : [];
  return raw.filter(m => m.me).concat(raw.filter(m => !m.me));
}
function renderMembers(v) {
  const list = memberOrder(v);                                                 // 我永远第一列，其余按客户端大厅顺序
  const prev = S.members, next = new Map(), animate = visible() && prev.size > 0;
  const frag = [], relay = relayOk(v);
  els.mems.classList.toggle('skel', !v && !S.err);
  if (!v && !S.err) {                                                          // 加载：五列静态布纹骨架（不扫光）
    for (let i = 0; i < 5; i++) { const e = h('div', 'pt-mem skel'); e.setAttribute('aria-hidden', 'true'); frag.push(e); }
    els.mems.replaceChildren(...frag); S.members = next; return;
  }
  list.forEach((m, i) => {
    const key = m.pid || ('n:' + m.name + ':' + i), kind = memKind(m);
    const row = h('div', 'pt-mem ' + kind); row.setAttribute('role', 'listitem'); row.dataset.key = key;
    row.append(h('div', 'pt-pos', posName(m.role) || ' '));
    if (kind === 'on') row.append(h('i', 'pt-ondot'));
    const av = avatar(m.name, kind);
    const tx = h('div', 'pt-mtx'), nm = h('div', 'pt-mname');
    const b = h('b', null, m.name || '—'); b.title = m.name + (m.tag ? '#' + m.tag : ''); nm.append(b);
    if (m.me) nm.append(h('span', 'pt-you', t('pt_you')));
    const sub = [m.level ? t('pt_lv', {n: m.level}) : '', m.me && m.version ? m.version : '', m.friend ? t('pb_friend') : '',
      kind === 'old' ? t('pb_ver_old', {v: m.version || '—'}) : '', kind === 'none' && !m.me ? (relay ? t('pt_no_app') : t('pb_after_relay')) : ''].filter(Boolean);
    // QA L1：卡片在 1100–1599 宽时变窄（右栏 396）：副标题最多两行、只在"·"之后换行（不换在版本号中间），版本号不被省略号吃掉
    const ms = h('div', 'pt-msub', sub.join('\u00a0· ')); ms.title = sub.join(' · '); if (W.noOrphan) noOrphan(ms); tx.append(nm, ms);   // 基线 bug #12
    row.append(av, tx);
    const right = h('div', 'pt-mright');
    const rb = h('div', 'pt-rb'); rb.dataset.pid = m.pid || ''; right.append(rb);      // U6：称号缎带插在这里（只缎带，不整卡平铺，BL 2-1）
    if (m.friend && num(m.friend.affinity) != null) {
      const af = h('div', 'pt-aff'); af.append(h('span', null, t('pb_with_me', {g: fmt(m.friend.games), a: fmt(m.friend.affinity)})));
      af.title = t('pt_aff_tip'); right.append(af);
    }
    if (kind === 'old') right.append(h('div', 'pt-flag warn', t('pb_need_update_bet')));
    row.append(right);
    row.setAttribute('aria-label', [m.name, m.me ? t('pt_you') : '', posName(m.role), kind === 'on' ? t('pt_online') : '', sub.join(' · ')].filter(Boolean).join('，'));
    next.set(key, kind);
    frag.push(row);
    if (animate && kind === 'on' && prev.get(key) !== 'on') row._light = true;
  });
  const reason = v && v.bets ? v.bets.reason : '';
  const inLobby = v && typeof v.in_lobby === 'boolean' ? v.in_lobby : list.length > 1 || reason === 'solo';
  if (S.err && !v) frag.push(chalkBlock('error'));
  else if (!inLobby || !list.length) {                                         // 没进大厅：我一列 + 一整块粉笔区（一个空状态，不是四个同样的虚线框）
    if (!list.length) { const me = h('div', 'pt-mem slot'); me.setAttribute('role', 'listitem'); me.append(avatar('', 'none')); frag.push(me); }
    frag.push(chalkBlock('nolobby'));
  } else if (list.length === 1 && reason === 'solo') frag.push(chalkBlock('solo'));
  else for (let i = list.length; i < 5; i++) {
    const e = h('div', 'pt-mem slot'); e.setAttribute('role', 'listitem');
    e.append(h('div', 'pt-pos', ' '), avatar('', 'none'), h('div', 'pt-mtx', t('pt_empty_slot'))); frag.push(e);
  }
  if (S.err && !v && visible() && lvl() === 'full') MO.wait(0).then(() => { const c = els.mems.querySelector('.k-error'); if (c) c.animate([{transform: 'none'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'none'}], {duration: D().shake, easing: 'linear'}); });
  // U6：行键序不变时原地换内容——挂着 ID 横幅（.tfx-l）的行保留横幅层，播放中的轮询刷新不会把动画切断
  const olds = [...els.mems.children];
  if (olds.length === frag.length && olds.every((o, i) => o.dataset.key && o.dataset.key === frag[i].dataset.key)) {
    frag.forEach((n, i) => {
      const o = olds[i];
      if (!o._tfx) { o.replaceWith(n); return; }
      [...o.children].forEach(c => { if (!c.classList.contains('tfx-l')) c.remove(); });
      o.append(...n.childNodes);
      const keep = [...o.classList].filter(c => c === 'fm-has' || c === 'tfx' || c.startsWith('tfx-'));
      o.className = n.className; keep.forEach(c => o.classList.add(c));
      for (const a of n.attributes) if (a.name !== 'class' && a.name !== 'style') o.setAttribute(a.name, a.value);
      if (n._light) o._light = true;
      frag[i] = o;
    });
  } else els.mems.replaceChildren(...frag);
  S.members = next;
  frag.filter(r => r._light).forEach((r, i) => lightUp(r, i * D().stagger));
  if (W.PARTYUI && PARTYUI.onMembers) try { PARTYUI.onMembers(els.mems, v); } catch (e) { console.error(e); }
}

// 队友上线（分镜 §5.1）：0 粉笔点线圈 → 60 针领路沿轮廓缝实（--silver，--d-ring --ease-sew）→ 540 布补丁淡入 --d-base、--ok 点 scale(.94→1) --d-pop、
// 雾环（次要）；名字 --muted→--text --d-fast
function lightUp(row, delay = 0) {
  const lv = lvl(), d = D(), ec = EC(), av = row.querySelector('.pt-av'), b = row.querySelector('.pt-mname b');
  if (lv === 'off' || !av) return;
  if (lv === 'lite') { [av, b].forEach(x => x.animate([{opacity: .35}, {opacity: 1}], {duration: d.lite, easing: 'linear'})); return; }
  const ring = av.querySelector('.ring');
  const C = 2 * Math.PI * 18.5, st = sv('circle', {cx: 20, cy: 20, r: 18.5, class: 'r1', transform: 'rotate(-90 20 20)', 'stroke-dasharray': `${C.toFixed(2)} ${C.toFixed(2)}`, 'stroke-dashoffset': C.toFixed(2)}, ring);
  const ndl = W.RECAP ? RECAP.needleHead(ring, 20, 1.5, .85, 0) : null;
  av.classList.add('lighting');
  const t0 = delay + d.anticip;
  const an = [
    av.querySelector('.pf').animate([{opacity: 0}, {opacity: 0, offset: (t0 + d.ring) / (t0 + d.ring + d.base), easing: ec.out}, {opacity: 1}], {duration: t0 + d.ring + d.base, easing: 'linear'}),
    av.querySelector('.dot').animate([{opacity: 0, transform: 'scale(.94)'}, {opacity: 0, transform: 'scale(.94)', offset: (t0 + d.ring) / (t0 + d.ring + d.pop), easing: ec.pop}, {opacity: 1, transform: 'none'}],
      {duration: t0 + d.ring + d.pop, easing: 'linear'}),
    b.animate([{color: 'var(--muted)'}, {color: 'var(--muted)', offset: (t0 + d.ring) / (t0 + d.ring + d.fast)}, {color: 'var(--text)'}], {duration: t0 + d.ring + d.fast, easing: 'linear'}),
  ];
  MO.wait(t0).then(() => MO.tween(d.ring, k => {
    st.setAttribute('stroke-dashoffset', (C * (1 - k)).toFixed(2));
    if (ndl) { const a = -Math.PI / 2 + k * 2 * Math.PI, x = 20 + 18.5 * Math.cos(a), y = 20 + 18.5 * Math.sin(a);
      ndl.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${(a * 180 / Math.PI + 90).toFixed(1)}) scale(.85)`);
      ndl.style.opacity = k >= 1 ? 0 : 1; }
  }, MO.E.sew)).then(() => {
    st.remove(); if (ndl) ndl.remove(); av.classList.remove('lighting');
    MO.mistRing(av);
  });
  return an;
}

function stateOf(v) { return v && v.bets ? v.bets.state || 'closed' : 'closed'; }
function renderBets(v) {
  const bets = v && v.bets, st = S.err && !v ? 'error' : stateOf(v), reason = bets ? bets.reason : '';
  els.bets.dataset.state = S.err ? 'error' : st;
  els.pill.textContent = S.err ? t('pt_state_error') : st === 'closed' && reason === 'offline' ? t('pt_state_offline') : t('bets_state_' + st);
  els.pill.className = 'pt-pill s-' + (S.err ? 'error' : st);
  els.bline.textContent = S.err ? '' : st === 'closed' ? t('bets_reason_' + (reason || 'phase')) : t('pt_line_' + st);
  els.rules.textContent = t('pt_rules') + ' ' + t('bet_fee_note');
  // UI 刷新 2.2 §3.2：押注带只在开盘后（open / locked / settling / settled / cancelled）完整出现；没开盘 = 一行；
  // 没连中转 / 中转旧 → 整条不出现（行动带"设置中转"代替）；组排数据出错 → 量体台里一行"没拿到 · 重试"，押注带不出现
  const closed = st === 'closed';
  els.bets.hidden = !!S.err || (closed && NO_RELAY.includes(reason));
  els.bets.classList.toggle('one', closed);
  els.closed.hidden = true;
  const showMk = !S.err && !closed;
  els.mkts.hidden = !showMk; els.rules.hidden = !showMk;
  if (showMk) renderMarkets(v, st);
  renderTimer(v, st);
  renderBanner(v);
  // 刚结算：结果横幅放到盘口上面（先看结果）；其余状态它是"上一局"的回顾，排在规则下面
  const dl = els.bets.querySelector('#pt-duels');
  if (st === 'settled') { if (dl.nextElementSibling !== els.banner) dl.after(els.banner); } else if (els.bets.lastElementChild !== els.banner) els.bets.append(els.banner);
  // 状态转场：锁定 / 结算 只在页面可见时播（其余直接到终态）
  const round = bets ? bets.round : '';
  if (S.prevState === 'open' && st === 'locked' && round === S.prevRound && visible()) playLock();
  S.prevState = st; S.prevRound = round;
}
function renderTimer(v, st) {
  clearTimeout(S.tid);
  const b = v && v.bets;
  els.tl.hidden = true;
  if (st !== 'open' || S.err) { els.timer.textContent = ''; return; }          // 锁定态不再在计时位重复"已锁定"（胶囊 + 布标已经写了，gate U5 N10）
  if (b.timer == null || num(b.timer) == null) { els.timer.textContent = t('pt_lock_at'); return; }
  if (S.timerRound !== b.round) S.timerMax = 0;
  if (S.timerRound !== b.round || S.timerBase !== b.timer) { S.timerRound = b.round; S.timerBase = b.timer; S.timerT = Date.now(); S.timerMax = Math.max(S.timerMax || 0, num(b.timer)); }
  // 倒计时线（DESIGN §3.4）：已过 = --gwen 实线、剩余 = 粉笔；每秒只改一次 scaleX（不插值、不循环）；剩 10 秒起剩余段变 --warn
  els.tl.hidden = false;
  const step = () => {
    const left = Math.max(0, Math.round(S.timerBase - (Date.now() - S.timerT) / 1000));
    els.timer.textContent = t('pt_lock_in', {t: String(Math.floor(left / 60)).padStart(2, '0') + ':' + String(left % 60).padStart(2, '0')});
    els.tl.firstChild.style.transform = `scaleX(${(1 - left / Math.max(1, S.timerMax || 1)).toFixed(3)})`;
    els.tl.classList.toggle('warn', left <= 10);
    if (left > 0) S.tid = setTimeout(step, 1000);
  };
  step();
}

// ---------- 盘口卡 ----------
function mktCard(id) {
  let c = els.mkts.querySelector(`.pt-mkt[data-m="${id}"]`);
  if (c) return c;
  c = h('article', 'pt-mkt m-' + id); c.dataset.m = id; c.setAttribute('aria-labelledby', 'pt-mk-' + id);
  const hd = h('div', 'pt-mhd'), tt = h('b'); tt.id = 'pt-mk-' + id;
  hd.append(glyph(id), tt, h('span', 'pt-ltag'));
  const form = h('form', 'pt-form'); form.noValidate = true;
  const lab = h('label'); const inp = h('input', 'field'); inp.type = 'text'; inp.inputMode = 'numeric'; inp.autocomplete = 'off'; inp.maxLength = 7; inp.id = 'pt-in-' + id; lab.htmlFor = inp.id;
  const btn = h('button', 'btn fill'); btn.type = 'submit';
  form.append(lab, inp, btn);
  c.append(hd, h('p', 'pt-mdesc'), h('ul', 'pt-stakes'), h('div', 'pt-pool'), h('p', 'pt-mine'), form, h('p', 'pt-prev'), h('p', 'pt-merr'));
  c.querySelector('.pt-merr').setAttribute('role', 'alert');
  c.querySelector('.pt-prev').hidden = true;          // 没输入就没有预估（盘口卡现在只在开盘后才建，不再先经过 closed 那一轮去隐藏）
  // 只收整数：不再把非数字删掉后拼起来（"1.5" 曾变成 15、"−5e3.7" 变成 537，gate U5 N3）。原样留着让人看到哪里不对，直接提示
  inp.addEventListener('input', () => {
    const raw = amtOf(inp.value);
    S.bad[id] = raw == null;
    inp.setAttribute('aria-invalid', String(S.bad[id]));
    S.inputs[id] = raw || '';
    if (S.bad[id]) { clearTimeout(S.pvT[id]); const pv = c.querySelector('.pt-prev'); pv.hidden = true; c.querySelector('.pt-merr').textContent = t('pt_int_only'); return; }
    previewSoon(id);
  });
  form.addEventListener('submit', e => { e.preventDefault(); place(id); });
  els.mkts.append(c);
  return c;
}
function renderMarkets(v, st) {
  const b = v && v.bets, open = st === 'open', chalk = st === 'closed' || st === 'cancelled', locked = ['locked', 'settling', 'settled'].includes(st);
  els.mkts.dataset.state = st;
  const byId = {}; ((b && b.markets) || []).forEach(m => { byId[m.id] = m; });
  MKTS.forEach(id => {
    const c = mktCard(id), m = byId[id] || {id, pool: 0, mine: 0, stakes: [], win_if_right: 0, fee_if_right: 0, from: []};
    c.classList.toggle('chalk', chalk); c.classList.toggle('locked', locked);
    c.querySelector('.pt-mhd b').textContent = t('bet_mkt_' + id);
    c.querySelector('.pt-ltag').textContent = st === 'locked' || st === 'settling' ? t('pt_locked_tag') : '';   // 结算后不再挂"已锁定"（胶囊已写"已结算"）
    c.querySelector('.pt-mdesc').textContent = t('pt_mkt_' + id + '_d');
    const ul = c.querySelector('.pt-stakes'), old = new Map([...ul.children].map(li => [li.dataset.pid, li]));
    const rows = (m.stakes || []).map(s => {
      const li = h('li', 'pt-st' + (s.me ? ' me' : '') + (s.synced === false ? ' unsynced' : '')); li.dataset.pid = s.pid || s.name;
      const am = h('span', 'amt', fmt(s.amount)); am.dataset.v = num(s.amount) || 0;
      li.append(h('span', 'pt-dot', ini(s.name)), h('span', 'nm', s.name || '—'), am);
      // 结算后不留"压对 +X"预估（真实结果看横幅，gate U5 B1）；结算前每行写压对能赢多少
      if (st !== 'settled') {
        const ifr = h('span', 'ifr', s.synced === false ? t('pt_sending') : t('pt_if_right', {x: fmt(s.win_if_right)}));
        ifr.title = t('bet_lose_max', {x: fmt(s.lose_max)});
        li.append(ifr);
      }
      li.setAttribute('aria-label', [`${s.name} ${fmt(s.amount)}`, li.querySelector('.ifr')?.textContent].filter(Boolean).join('，'));
      const o = old.get(li.dataset.pid);
      li._from = o ? num(o.querySelector('.amt').dataset.v) : null; li._new = !o;
      return li;
    });
    if (!rows.length) rows.push(h('li', 'pt-none', t('pt_no_stakes')));
    ul.replaceChildren(...rows);
    const pool = c.querySelector('.pt-pool'), pOld = num(pool.dataset.v);
    pool.replaceChildren(h('span', null, t('pt_pool')), h('b', 'pv'));
    pool.querySelector('.pv').append(h('span', 'n', fmt(m.pool)), coin14()); pool.dataset.v = num(m.pool) || 0;
    const mine = c.querySelector('.pt-mine'); mine.replaceChildren();
    if (num(m.mine) > 0) {
      const w = h('span', 'w'), big = t('bet_win_if_right', {x: '\u0000', fee: fmt(m.fee_if_right)}).split('\u0000');
      w.append(document.createTextNode(big[0]), h('b', 'up', '+' + fmt(m.win_if_right)), document.createTextNode(big[1] || ''));
      mine.append(w);
      if (m.from && m.from.length) mine.append(h('small', null, m.from.map(f => t('pt_from', {n: f.name, x: fmt(f.amount)})).join(' · ')));
      else mine.append(h('small', null, t('pt_alone')));
    } else mine.append(h('span', 'muted', chalk ? '' : t('pt_not_yet')));
    mine.hidden = st === 'settled';                                  // 结算后看横幅里的真实结果，不留"压对能赢"的预估
    const form = c.querySelector('.pt-form'), inp = form.querySelector('input'), btn = form.querySelector('button'), lab = form.querySelector('label');
    lab.textContent = t(num(m.mine) > 0 ? 'pt_raise' : 'pt_stake');
    btn.textContent = t('bet_place_btn');
    inp.placeholder = t('pt_ph', {min: fmt(b && b.min_stake), max: fmt(b && b.max_stake)});
    form.hidden = !open && !locked; form.classList.toggle('gone', locked); inp.disabled = btn.disabled = !open || !!S.busyM;
    if (!open) { S.inputs[id] = ''; S.bad[id] = false; inp.value = ''; inp.removeAttribute('aria-invalid'); c.querySelector('.pt-prev').hidden = true; c.querySelector('.pt-merr').textContent = ''; }
    else if (S.inputs[id] && document.activeElement !== inp) inp.value = S.inputs[id];
    // 动效：注码行缝入、数字滚动（只在可见、full）
    if (visible() && lvl() !== 'off' && S._animBets) {
      rows.forEach(li => {
        if (li._new && li.dataset.pid) li.animate([{opacity: 0, transform: 'translateY(4px)'}, {opacity: 1, transform: 'none'}], {duration: lvl() === 'lite' ? D().lite : D().base, delay: lvl() === 'lite' ? 0 : D().anticip, easing: EC().out, fill: 'backwards'});
        else if (li._from != null && li._from !== +li.querySelector('.amt').dataset.v) roll(li.querySelector('.amt'), li._from, +li.querySelector('.amt').dataset.v);
      });
      if (pOld != null && pOld !== +pool.dataset.v) roll(pool.querySelector('.n'), pOld, +pool.dataset.v, lvl() === 'full' ? D().fold : 0);
    }
  });
  S._animBets = true;
  // 锁定后的封口线（静止态）：一条 --silver 横线 + 两端线结，穿过三张卡
  let seamEl = els.mkts.querySelector('.pt-lockseam');
  if (locked && !seamEl) { seamEl = lockSeam(); els.mkts.append(seamEl); }
  if (!locked && seamEl) seamEl.remove();
  if (seamEl) { const f = els.mkts.querySelector('.pt-form'); seamEl.style.top = f ? (f.offsetTop + f.offsetHeight / 2 - 4) + 'px' : ''; }
}
function lockSeam() {
  const s = sv('svg', {class: 'pt-lockseam', preserveAspectRatio: 'none', 'aria-hidden': 'true'});
  sv('line', {x1: '1%', y1: 4, x2: '99%', y2: 4, class: 'ln'}, s);
  sv('circle', {cx: '1%', cy: 4, r: 2.6, class: 'kn a'}, s); sv('circle', {cx: '99%', cy: 4, r: 2.6, class: 'kn b'}, s);
  return s;
}
function roll(el, from, to, delay = 0) {
  if (lvl() !== 'full') { el.textContent = fmt(to); return; }
  el.textContent = fmt(from);
  MO.wait(delay).then(() => MO.tween(D().roll, k => { el.textContent = fmt(from + (to - from) * k); }, MO.E.out)).then(() => { el.textContent = fmt(to); });
}

// 锁定（分镜 §5.1）：0 针领路一条 --silver 横线从左到右穿过三张卡 --d-seam --ease-sew；60 输入框和按钮 opacity→0 --d-base；结束时"已锁定"布标 --d-pop
function playLock() {
  const lv = lvl(), d = D(), ec = EC();
  const seamEl = els.mkts.querySelector('.pt-lockseam'), tags = [...els.mkts.querySelectorAll('.pt-ltag')];
  if (lv === 'off' || !seamEl) return;
  // 输入框此时已经 hidden：用一份快照在原位淡出（lite：同时淡出、--d-lite，只动 opacity）
  const ghosts = [...els.mkts.querySelectorAll('.pt-mkt')].map(c => {
    const f = c.querySelector('.pt-form'); f.classList.remove('gone'); f.classList.add('ghost');
    const a = lv === 'lite' ? f.animate([{opacity: 1}, {opacity: 0}], {duration: d.lite, easing: 'linear', fill: 'forwards'})
      : f.animate([{opacity: 1}, {opacity: 1, offset: d.anticip / (d.anticip + d.base), easing: ec.out}, {opacity: 0}], {duration: d.anticip + d.base, easing: 'linear', fill: 'forwards'});
    const end = () => { a.cancel(); f.classList.add('gone'); f.classList.remove('ghost'); };
    a.finished.then(end, end);
    return a;
  });
  if (lv === 'lite') { [seamEl, ...tags].forEach(x => x.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'})); return ghosts; }
  const ln = seamEl.querySelector('.ln'), kb = seamEl.querySelector('.kn.b');
  const W0 = seamEl.getBoundingClientRect().width || 600;
  const clip = k => { ln.style.clipPath = `inset(-4px ${(100 - 100 * k).toFixed(2)}% -4px 0)`; };   // 平针本身是虚线：用裁切从左往右"缝出来"
  clip(0);                                                                                     // 第 0 帧就是空线（不先闪一条整线）
  const nd = W.RECAP ? RECAP.needleHead(seamEl, W0 * .01, 4, 1.1) : null;
  kb.style.opacity = 0;
  tags.forEach(tg => { tg.style.opacity = 0; });
  MO.tween(d.seam, k => {
    clip(k);
    if (nd) { nd.setAttribute('transform', `translate(${(W0 * .01 + W0 * .98 * k).toFixed(1)} 4) scale(1.1)`); nd.style.opacity = k >= 1 ? 0 : 1; }
  }, MO.E.sew).then(() => {
    ln.style.clipPath = ''; if (nd) nd.remove();
    kb.style.opacity = ''; kb.animate([{transform: 'scale(.94)', opacity: 0}, {transform: 'none', opacity: 1}], {duration: d.pop, easing: ec.pop});
    tags.forEach((tg, i) => { tg.style.opacity = ''; tg.animate([{transform: 'scale(.94)', opacity: 0, easing: ec.pop}, {transform: 'none', opacity: 1}], {duration: d.pop, delay: i * d.stagger, easing: 'linear', fill: 'backwards'}); });
  });
  return ghosts;
}

// ---------- 上一局结算横幅（分镜 §5.1：0 布片缝上 --d-cloth → 380 每人数字滚动 → 自己赢钱 700 币胶囊缝紧一针） ----------
function bannerText(last) {
  const parts = [];
  for (const m of (last.markets || [])) {
    const name = t('bet_mkt_' + m.id);
    if (m.refund || m.void) { parts.push({mk: name, txt: t(m.void ? 'pt_void' : 'pt_refunded'), lines: []}); continue; }
    const byPid = {}; (m.lines || []).forEach(l => { byPid[l.pid] = l.name; });
    const wn = (m.winners || []).map(p => byPid[p] || '').filter(Boolean).join('、');
    parts.push({mk: name, txt: wn ? t('pt_first', {n: wn}) : '', lines: (m.lines || []).filter(l => num(l.delta))});
  }
  return parts;
}
function renderBanner(v) {
  const last = v && v.last, b = els.banner;
  if (!last || !Array.isArray(last.markets)) { b.hidden = true; b.replaceChildren(); return; }
  const fresh = last.round !== S.settledRound;
  S.settledRound = last.round;
  b.hidden = false; b.replaceChildren();
  const hd = h('div', 'pt-bnhd'); hd.append(h('b', null, t('pt_last_title')));
  const my = num(last.my_delta);
  if (my != null) { const x = h('span', 'pt-my ' + tone(my)); x.append(document.createTextNode(t('pt_my_total', {x: ''}).replace(/\s*$/, ' ')), h('b', 'n', sgn(my))); hd.append(x); }
  b.append(hd);
  const ul = h('ul', 'pt-bnl');
  for (const p of bannerText(last)) {
    const li = h('li'); li.append(h('span', 'mk', p.mk), h('span', 'tx', p.txt));
    for (const l of p.lines) {
      const it = h('span', 'pt-bp'); const n = h('b', 'n ' + tone(l.delta), sgn(l.delta)); n.dataset.v = l.delta;
      it.append(document.createTextNode(l.name + ' '), n);
      if (num(l.fee) > 0) it.append(h('small', null, t('pt_fee_paren', {x: fmt(l.fee)})));
      li.append(it);
    }
    ul.append(li);
  }
  b.append(ul);
  if (W.RECAP) b.append(RECAP.lace('pt-lace'));
  if (W.PARTYUI && PARTYUI.onBanner) { b.classList.add('link'); b.tabIndex = 0; b.setAttribute('role', 'button'); }
  if (fresh && S.prevState && S.prevState !== 'settled' && stateOf(v) === 'settled' && visible()) playSettle(b, my);
}
function playSettle(b, my) {
  const lv = lvl(), d = D(), ec = EC();
  const at = lv === 'full' ? d.cloth + d.slow : 0;
  if (my > 0) {
    if (S.pendEarn) { clearTimeout(S.pendT); const x = S.pendEarn; S.pendEarn = 0; MO.wait(at).then(() => COIN.earn(els.cap, x)); }
    else S.holdUntil = MO.now() + at;
  }
  if (lv === 'off') return;
  if (lv === 'lite') { b.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'}); return; }
  b.animate([{opacity: 0, transform: 'translateY(6px)', easing: ec.out}, {opacity: 1, transform: 'none'}], {duration: d.cloth, easing: 'linear'});
  const lace = b.querySelector('.rc-lace');
  if (lace) lace.animate([{clipPath: 'inset(0 100% 0 0)'}, {clipPath: 'inset(0 100% 0 0)', offset: d.fold / (d.fold + d.cloth), easing: ec.sew}, {clipPath: 'inset(0 0 0 0)'}], {duration: d.fold + d.cloth, easing: 'linear'});
  // 数字和布片同时开始滚（不在"−0"上停 --d-cloth，gate U5 N5）
  b.querySelectorAll('b.n').forEach(n => { const to = num(n.dataset.v != null ? n.dataset.v : my); if (to != null) rollSigned(n, to, 0); });
}
function rollSigned(el, to, delay) {
  const sg = to > 0 ? '+' : to < 0 ? '−' : '', f = k => sg + fmt(Math.abs(to) * k);       // 滚动中保留终值的符号（不在 0 处丢掉 +/−）
  el.textContent = f(0);
  MO.wait(delay).then(() => MO.tween(D().roll, k => { el.textContent = f(k); }, MO.E.out)).then(() => { el.textContent = sgn(to); });
}

// ---------- 下注 ----------
function previewSoon(id) {
  clearTimeout(S.pvT[id]);
  const c = mktCard(id), pv = c.querySelector('.pt-prev'), add = S.inputs[id];
  c.querySelector('.pt-merr').textContent = '';
  if (!+add) { pv.hidden = true; pv.replaceChildren(); return; }          // 空着或 0：不预览（0 在提交时提示"至少压"）
  S.pvT[id] = setTimeout(async () => {
    const want = S.inputs[id];
    try {
      const r = await api('bet_preview', {market: id, add: +want});
      if (S.inputs[id] !== want) return;
      pv.hidden = false; pv.classList.remove('bad');
      const g = num(r.gross_if_right) || 0, mine = num(mktMine(id)) > 0;
      let txt = g > 0 ? t(mine ? 'pt_preview' : 'pt_preview_first', {g: fmt(g), fee: fmt(r.fee_if_right), net: fmt(r.win_if_right), d: fmt(r.delta)}) : t('pt_preview_alone');
      if (num(r.borrow) > 0) txt += ' ' + t('pt_preview_borrow', {b: fmt(r.borrow)});
      pv.textContent = txt;
      pv.title = t('bet_lose_max', {x: fmt(r.lose_max)});
    } catch (e) {
      if (S.inputs[id] !== want) return;
      pv.hidden = false; pv.classList.add('bad'); pv.textContent = errText(e);
    }
  }, D().fold);   // 输入防抖 120ms = --d-fold（E.9；高频，不做动画）
}
// 输入框里的数额：全角数字按半角算；空 = ''；不是整数（小数、负号、e、其他字符）= null
function amtOf(v) { const s = String(v || '').replace(/[０-９]/g, ch => String.fromCharCode(ch.charCodeAt(0) - 0xFEE0)).replace(/[\s,，]/g, ''); return /^\d*$/.test(s) ? s.replace(/^0+(?=\d)/, '') : null; }
function mktMine(id) { const b = S.view && S.view.bets; const m = b && (b.markets || []).find(x => x.id === id); return m ? m.mine : 0; }
function errText(e) {
  const code = (e && (e.code || e.message)) || 'error', x = (e && e.extra) || {}, b = (S.view && S.view.bets) || {};
  const k = ERR[code], room = num(x.loan_room != null ? x.loan_room : b.loan_room);
  let s = k ? t(k, {need: fmt(x.need), room: fmt(room), min: fmt(b.min_stake), max: fmt(b.max_stake)}) : t('pt_err_try');
  // 差额超过能借的（或有欠款不能借）：补一句最多能借多少（gate U5 N4；差额在额度内时走借款确认框，不到这里）
  if (code === 'insufficient' && room != null && num(x.need) > room) s += ' ' + (room > 0 ? t('pt_err_room', {room: fmt(room)}) : (num(S.debt) > 0 ? t('pt_loan_blocked') : ''));
  return s.trim();
}
async function place(id, borrow = false) {
  const c = mktCard(id), inp = c.querySelector('input'), btn = c.querySelector('.pt-form button'), err = c.querySelector('.pt-merr');
  const add = +(S.inputs[id] || 0);
  // 空着提交 = 只把焦点放回输入框；非整数 / 0 要说清楚为什么没提交（gate U5 N3）
  if (S.bad[id] || (S.inputs[id] && !add)) { err.textContent = S.bad[id] ? t('pt_int_only') : errText({code: 'bad_amount'}); inp.focus(); return; }
  if (!add) { inp.focus(); return; }
  if (S.busyM) return;
  clearTimeout(S.pvT[id]);
  S.busyM = id; btn.setAttribute('aria-busy', 'true'); btn.disabled = true;
  try {
    const r = await api('bet_place', {market: id, add, borrow});
    S.inputs[id] = ''; inp.value = ''; c.querySelector('.pt-prev').hidden = true; err.textContent = '';
    const before = els.cap ? els.cap._bal : null, spent = num(r.balance) != null && before != null ? before - r.balance : 0;
    if (spent > 0 && els.cap) { S.expect += spent; MO.wait(lvl() === 'full' ? D().anticip : 0).then(() => COIN.spend(els.cap, spent)); }
    if (r.view) { S.view = r.view; S.busyM = null; render(); }
  } catch (e) {
    S.busyM = null;
    if (e && e.code === 'insufficient' && num(e.extra && e.extra.loan_room) > 0 && num(e.extra.need) <= num(e.extra.loan_room) && !borrow) {
      btn.removeAttribute('aria-busy'); btn.disabled = false;
      if ((GEN() || {}).loan_confirm === false) return place(id, true);
      return confirmLoan(id, e.extra.need, btn);
    }
    err.textContent = errText(e);
    if (lvl() === 'full') c.querySelector('.pt-form').animate([{transform: 'none'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'none'}], {duration: D().shake, easing: 'linear'});
  }
  S.busyM = null; btn.removeAttribute('aria-busy');
  btn.disabled = stateOf(S.view) !== 'open';
}

// ---------- 借款确认框（.modal，默认焦点在"取消"，Esc = 取消；E.6b 文案） ----------
function confirmLoan(id, need, opener) {
  const m = h('div', 'modal pt-dlg'), box = h('div', 'box'); m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-labelledby', 'pt-dlg-h');
  const hd = h('div', 'hd'), tt = h('b', null, t('pt_loan_title')); tt.id = 'pt-dlg-h'; hd.append(tt);
  const bd = h('div', 'bd'); bd.append(h('p', 'pt-dlgp', t('loan_borrow_q', {need: fmt(need)})));
  const ft = h('div', 'ft'), no = h('button', 'btn ghost', t('cancel')), go = h('button', 'btn fill', t('pt_borrow_go', {need: fmt(need)}));
  no.type = go.type = 'button'; ft.append(no, go); box.append(hd, bd, ft); m.append(box); document.body.append(m);
  const close = ok => { m.remove(); S.dlg = null; (opener && opener.isConnected ? opener : mktCard(id).querySelector('input')).focus({preventScroll: true}); if (ok) place(id, true); };
  no.onclick = () => close(false); go.onclick = () => close(true);
  m.addEventListener('click', e => { if (e.target === m) close(false); });
  S.dlg = {el: m, close};
  requestAnimationFrame(() => m.classList.add('on'));
  m.classList.add('on'); no.focus({preventScroll: true});
}

// ---------- 小队币榜（E.7b） ----------
function renderBoard() {
  const c = els.board; if (!c) return;
  const bd = S.board, hd = h('div', 'pt-chd');
  // 账本里的币榜段（DESIGN §3.2）：只在中转可用（或离线但有上次的数据）时出现；没连中转时整段不出现，不放虚线提示
  const has = bd && !bd.err && (bd.relay === 'ok' || bd.relay === 'offline') && Array.isArray(bd.rows) && bd.rows.length;
  c.hidden = !has && !(bd && bd.err) && !(S.view && relayOk(S.view) && !bd);
  const h3 = h('h4', 'pt-h4', t('pb_board_today')); h3.id = 'pt-bd-h'; hd.append(h3);
  const more = h('button', 'pt-more'); more.type = 'button'; more.dataset.act = 'share'; more.setAttribute('aria-haspopup', 'true');
  more.setAttribute('aria-label', t('pt_share_menu')); more.title = t('pt_share_menu');
  more.innerHTML = '<svg viewBox="0 0 16 4" aria-hidden="true"><circle cx="2" cy="2" r="1.4"/><circle cx="8" cy="2" r="1.4"/><circle cx="14" cy="2" r="1.4"/></svg>';
  hd.append(more);
  const out = [hd];
  if (!bd) out.push(h('p', 'pt-sub', t('pt_loading')));
  else if (bd.err) { const p = h('p', 'pt-sub bad', t('pt_err_generic')); out.push(p); }
  else {
    if (bd.relay !== 'ok') {
      const tm = num(bd.stale_t) ? new Date(bd.stale_t * 1000).toLocaleTimeString(undefined, {hour: '2-digit', minute: '2-digit'}) : '—';
      out.push(h('p', 'pt-note ' + (bd.relay || 'none'), bd.relay === 'offline' ? (num(bd.stale_t) ? t('board_relay_offline', {time: tm}) : t('pt_board_offline0')) : t('board_relay_' + (bd.relay || 'none'))));
    }
    const rows = Array.isArray(bd.rows) ? bd.rows : [];
    const ol = h('ol', 'pt-brows'), prevPos = new Map([...(c.querySelectorAll('.pt-brow') || [])].map(r => [r.dataset.pid, r.getBoundingClientRect().top]));
    const rk = r => (r.hidden || num(r.bal) == null ? null : 1 + rows.filter(x => !x.hidden && num(x.bal) > num(r.bal)).length);   // 并列同名次（1, 1, 3）
    rows.forEach((r, i) => {
      const li = h('li', 'pt-brow' + (r.me ? ' me' : '') + (r.mark ? ' ' + r.mark : '') + (r.hidden ? ' hid' : '')); li.dataset.pid = r.pid || r.name;
      const nm = h('span', 'nm'); nm.append(h('span', 'rk', rk(r) == null ? '–' : String(rk(r))), h('span', 'tx', r.name || '—'));
      if (r.me) nm.append(h('span', 'pt-you', t('pt_you')));
      if (r.mark === 'most') { const m = spool(); nm.append(m); li.title = t('pt_most'); }
      if (r.mark === 'least') { const m = looseEnd(); nm.append(m); li.title = t('pt_least'); }
      const bal = h('span', 'bal');
      if (r.hidden || r.bal == null) bal.append(h('span', 'muted', t('pt_hidden_bal')));
      else bal.append(h('span', 'n', fmt(r.bal)));
      if (!r.hidden && num(r.today) != null && rows.length > 1) bal.append(h('span', 'td ' + tone(r.today), sgn(r.today)));
      li.append(nm, bal);
      li.setAttribute('aria-label', `${rk(r) == null ? '' : rk(r) + '. '}${r.name}${r.me ? '（' + t('pt_you') + '）' : ''} ${r.hidden ? t('pt_hidden_bal') : fmt(r.bal)}${r.mark === 'most' ? ' · ' + t('pt_most') : r.mark === 'least' ? ' · ' + t('pt_least') : ''}`);
      ol.append(li);
    });
    out.push(ol);
    if (rows.length <= 1 && bd.relay === 'ok') out.push(h('p', 'pt-sub', t('pt_board_only_me')));
    // 今日盈亏并进每行（余额右边的 ±）；"与队友输赢""今日手续费"进明细抽屉（fillLedger）
    c.replaceChildren(...out);
    // 换位：translateY --d-base --ease-in-out（≤ 5 行，FLIP）
    if (visible() && lvl() === 'full' && prevPos.size) ol.querySelectorAll('.pt-brow').forEach(li => {
      const y0 = prevPos.get(li.dataset.pid); if (y0 == null) return;
      const dy = y0 - li.getBoundingClientRect().top;
      if (Math.abs(dy) > 1) li.animate([{transform: `translateY(${dy}px)`}, {transform: 'none'}], {duration: D().base, easing: EC().inOut});
    });
    return;
  }
  c.replaceChildren(...out);
}

// 明细抽屉里的"与队友输赢 / 今日手续费"（原币榜卡下半段，UI 刷新 2.2 移到这里）
function vsBlock() {
  const bd = S.board; if (!bd || bd.err) return null;
  const vs = Array.isArray(bd.vs) ? bd.vs : [];
  const sec = h('section', 'pt-psec pt-vs'); sec.append(h('h4', null, t('pt_vs_title')));
  vs.forEach(x => {
    const r = h('div', 'pt-vsr'), a = h('div', 'l1');
    a.append(h('span', 'nm', x.name || '—'));
    // 窄栏先截"今日赢 / 输"这段说明（悬停看全文），名字和今日净额不截（发布备注 5：es 960 名字只剩 1 个字）
    const tdx = t('pt_vs_today', {w: sgn(x.today_won), l: sgn(-(num(x.today_lost) || 0))}), tx = h('span', 'tx', tdx);
    tx.title = tdx;
    const td = h('span', 'td'); td.append(tx, h('b', tone(x.today_net), sgn(x.today_net)));
    a.append(td);
    r.append(a, h('div', 'l2', t('pt_vs_all', {n: sgn(x.all_net), w: fmt(x.all_won), l: fmt(x.all_lost), g: fmt(x.games)})));
    sec.append(r);
  });
  if (!vs.length) sec.append(h('p', 'pt-sub', t('pt_log_empty')));
  sec.append(h('p', 'pt-fees', t('pt_fees_today', {x: sgn(-(num(bd.fees_today) || 0))})));
  return sec;
}

// ---------- 今日赚 SS币 + 欠款 ----------
function renderEarn() {
  const c = els.earn; if (!c) return;
  const co = S.coins, out = [];
  // 账本（DESIGN §3.2）：余额大数字 + 今日净额 → "今天还能赚" + 明细 ›（打开币明细抽屉）
  const top = h('div', 'pt-lgtop'), h3 = h('h3', 'sr-only', t('pb_ledger')); h3.id = 'pt-er-h';
  const big = h('b', 'pt-big', co && !co.err ? fmt(co.balance) : (els.cap && els.cap._bal != null ? fmt(els.cap._bal) : '—'));
  const tn = co && !co.err ? (num(co.today_net) != null ? num(co.today_net) : (co.rules || []).reduce((a, r) => a + (num(r.earned) || 0), 0)) : null;
  const td = h('span', 'pt-tdn');
  if (tn != null) { td.append(document.createTextNode(t('pb_today') + ' ')); td.append(h('b', tone(tn), sgn(tn))); }
  top.append(h3, big, h('span', 'pt-unit', t('pb_unit')), td);
  const hd = h('div', 'pt-chd pt-lgh'); hd.append(h('h4', 'pt-h4', t('pb_can_earn')));
  const lg = h('button', 'pt-link', t('pb_detail')); lg.type = 'button'; lg.dataset.act = 'ledger'; hd.append(lg);
  out.push(top, hd);
  if (!co) out.push(h('p', 'pt-sub', t('pt_loading')));
  else if (co.err) out.push(h('p', 'pt-sub bad', t('pt_err_generic')));
  else {
    const ln = co.loan || {};
    if (num(ln.debt) > 0) {
      const d = h('div', 'pt-debtrow'); d.append(pinTag());
      d.append(h('span', null, t('pt_debt_line', {d: fmt(ln.debt), m: fmt(Math.max(0, (num(ln.interest_cap) || 0) - (num(ln.interest_total) || 0)))})));
      const rb = h('button', 'btn sm', t('loan_repay_btn')); rb.type = 'button'; rb.dataset.act = 'ledger'; d.append(rb);
      out.push(d);
    }
    if (ln.pending && num(ln.pending.amount) > 0) out.push(h('p', 'pt-note', t('pt_pending_loan', {x: fmt(ln.pending.amount)})));
    const ul = h('ul', 'pt-rules-l');
    for (const r of (co.rules || [])) {
      const done = r.cap != null && num(r.earned) >= num(r.cap);
      const li = h('li', done ? 'done' : '');
      let label = '', val = '';
      if (r.id === 'launch') { label = t('pt_rule_launch'); val = '+' + fmt(r.amount); }
      else if (r.id === 'tarot') { label = t('pt_rule_tarot'); val = '+' + fmt(r.amount); }
      else if (r.id === 'music') { label = t('pt_rule_music', {a: fmt(r.amount)}); val = `${fmt(r.earned)} / ${fmt(r.cap)}`; }
      else if (r.id === 'party_game') { label = t('pt_rule_party', {a: fmt(r.amount)}); val = `${fmt(r.earned)} / ${fmt(r.cap)}`; }
      else if (r.id === 'unlock') {
        const p = (r.amounts && r.amounts.personal) || {};
        label = t('pt_rule_unlock'); val = num(r.earned) > 0 ? t('pt_today_n', {x: fmt(r.earned)}) : t('pt_unlock_amt', {s: fmt(p.silver), g: fmt(p.gold), p: fmt(p.prism)});
      } else continue;
      const lab = h('span', 'lb', label);
      li.append(tick(done), lab, h('span', 'v', val));
      li.setAttribute('aria-label', `${label} ${val}${done ? ' · ' + t('pt_done') : ''}`);
      ul.append(li);
    }
    out.push(ul, h('p', 'pt-reset', t('pb_reset')));
  }
  c.replaceChildren(...out);
}
function renderDebt() {
  if (!els.debt) return;
  const d = num(S.debt) || 0;
  els.debt.hidden = d <= 0;
  els.debt.querySelector('b').textContent = fmt(d);
  const ln = S.coins && S.coins.loan;
  els.debt.title = d > 0 ? (ln ? t('pt_debt_tip', {d: fmt(d), p: fmt(ln.principal), i: fmt(ln.interest), m: fmt(Math.max(0, (ln.interest_cap || 0) - (ln.interest_total || 0))), t: when(ln.next_charge_t)}) : t('loan_debt_label') + ' ' + fmt(d)) : '';
  if (els.capbtn) els.capbtn.setAttribute('aria-label', t('coin_balance') + ' ' + fmt(els.cap._bal) + (d > 0 ? '，' + t('loan_debt_label') + ' ' + fmt(d) : ''));
}
const MODE = {CLASSIC: 'pt_mode_sr', ARAM: 'pt_mode_aram', CHERRY: 'pt_mode_arena', URF: 'pt_mode_urf', ARURF: 'pt_mode_urf'};
const modeName = m => (W.RECAP && RECAP.names && RECAP.names.mode(m)) || (MODE[m] ? t(MODE[m]) : t('pt_mode_other'));
const when = ts => (num(ts) > 0 ? new Date(ts * 1000).toLocaleString(undefined, {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'}) : '—');
const ago = ts => { const s = Math.max(0, Date.now() / 1000 - (num(ts) || 0)); return s < 3600 ? t('pt_ago_m', {n: Math.max(1, Math.round(s / 60))}) : s < 86400 ? t('pt_ago_h', {n: Math.round(s / 3600)}) : t('pt_ago_d', {n: Math.round(s / 86400)}); };

// ---------- 好友 ----------
function renderFriends() {
  const c = els.friends; if (!c) return;
  // 常一起排的人（DESIGN §3.2）：一排头像胶囊（在线点 + 名字 + 同排局数），点开现有的好友抽屉
  const hd = h('div', 'pt-chd'), h3 = h('h3', 'pt-h4', t('pb_mates')); h3.id = 'pt-fr-h'; hd.append(h3);
  const out = [hd];
  const fr = S.friends;
  if (!fr) out.push(h('p', 'pt-sub', t('pt_loading')));
  else if (fr.err) out.push(h('p', 'pt-sub bad', t('pt_err_generic')));
  else if (!fr.length) out.push(h('p', 'pt-sub', t('pb_mates_empty')));
  else {
    const all = !!S.frAll, list = all ? fr.slice(0, 30) : fr.slice(0, 6);
    if (fr.length > 6) { const m = h('button', 'pt-link', all ? t('pb_mates_less') : t('pb_mates_all', {n: fmt(fr.length)})); m.type = 'button'; m.dataset.act = 'mates'; m.setAttribute('aria-expanded', String(all)); hd.append(m); }
    else hd.append(h('span', 'pt-cnt', fmt(fr.length)));
    const ul = h('ul', 'pt-frl');
    list.forEach(f => {
      const li = h('li'), b = h('button', 'pt-fr' + (f.online ? ' on' : ' off')); b.type = 'button'; b.dataset.act = 'friend'; b.dataset.pid = f.pid;
      const a = h('span', 'a', ini(f.name)); a.append(h('i'));
      b.append(a, h('span', 'nm', f.name || '—'), h('small', null, t('pb_mates_games', {n: fmt(f.games)})));
      b.title = [f.name, f.online ? t('pt_online') : t('pt_last_seen', {x: ago(f.last_t)}), posName(f.main_role)].filter(Boolean).join(' · ');
      b.setAttribute('aria-label', `${f.name}，${f.online ? t('pt_online') : t('pt_offline')}，${t('pt_games')} ${fmt(f.games)}，${t('pt_wr')} ${num(f.wr) != null ? Math.round(f.wr * 100) + '%' : '—'}，${t('pt_affinity')} ${fmt(f.affinity)}`);
      li.append(b); ul.append(li);
    });
    out.push(ul);
  }
  c.replaceChildren(...out);
}

// ---------- 活动标记（粉色线结） ----------
function keys(v) {
  const k = [];
  if (!v) return k;
  if (stateOf(v) === 'open' && v.bets.round) k.push('open:' + v.bets.round);
  (v.duels || []).forEach(d => { if (d.state === 'pending') k.push('duel:' + d.round + ':' + d.title); });
  (v.members || []).forEach(m => { if (!m.me && m.seamstress && !m.old && m.pid) k.push('on:' + m.pid); });
  return k;
}
function renderKnot(v) {
  if (!els.knot) return;
  // 启动时已在线的队友不算"新"：要等第一份 party_view 到了才记（gate U5 B2：第一次 render 时 v 还是 null，不能先把 knotInit 置真）
  if (v && !S.knotInit) { S.knotInit = true; keys(v).filter(k => k.startsWith('on:')).forEach(k => S.seen.add(k)); }
  const on = !visible() && keys(v).some(k => !S.seen.has(k));
  if (on === !els.knot.hidden) return;
  els.knot.hidden = !on;
  if (W.NAV && NAV.setUnread) NAV.setUnread(on);
  if (on && lvl() === 'full') els.knot.animate([{transform: 'scale(.94)', opacity: 0, easing: EC().pop}, {transform: 'none', opacity: 1}], {duration: D().pop, easing: 'linear'});
}
function markSeen() { keys(S.view).forEach(k => S.seen.add(k)); if (els.knot) els.knot.hidden = true; if (W.NAV && NAV.setUnread) NAV.setUnread(false); }

// ---------- 抽屉（好友资料 / 币明细 + 还款）：480px、translateX、左缘缝线、焦点陷阱让位给更高的 .modal ----------
let drawer;
function ensureDrawer() {
  if (drawer) return drawer;
  drawer = h('div', 'pt-dw'); drawer.hidden = true;
  drawer.innerHTML = '<div class="pt-scrim"></div><aside class="pt-panel" role="dialog" aria-modal="true" aria-labelledby="pt-dw-h"><svg class="pt-edge" aria-hidden="true" preserveAspectRatio="none"><line x1="2" y1="0" x2="2" y2="100%"/></svg><div class="pt-dwhd"><h3 id="pt-dw-h"></h3><button type="button" class="btn ghost pt-x"></button></div><div class="pt-dwbd"></div></aside>';
  document.body.append(drawer);
  drawer.querySelector('.pt-scrim').onclick = () => closeDrawer();
  drawer.querySelector('.pt-x').onclick = () => closeDrawer();
  drawer.addEventListener('click', onClick);
  return drawer;
}
async function openDrawer(kind, arg, opener) {
  const dw = ensureDrawer(), panel = dw.querySelector('.pt-panel'), bd = dw.querySelector('.pt-dwbd'), x = dw.querySelector('.pt-x');
  x.textContent = '✕'; x.setAttribute('aria-label', t('pt_drawer_close')); x.title = t('pt_drawer_close');
  // 重绘（语言切换、新数据）会换掉触发按钮：记一个选择器，关的时候按它找回来
  S.drawer = {kind, arg, opener: opener || document.activeElement, sel: kind === 'friend' ? `.pt-fr[data-pid="${CSS.escape(String(arg))}"]` : opener && opener.id === 'pt-cap' ? '#pt-cap' : '.pt-earn [data-act=ledger]'};
  const was = !dw.hidden;
  dw.hidden = false; dw.classList.add('on');
  dw.querySelector('#pt-dw-h').textContent = kind === 'ledger' ? t('pt_ledger_title') : '';
  bd.replaceChildren(h('p', 'pt-sub', t('pt_loading')));
  if (!was) {
    const lv = lvl(), d = D(), ec = EC();
    if (lv === 'full') {
      panel.animate([{transform: 'translateX(100%)'}, {transform: 'none'}], {duration: d.slow, easing: ec.drawer});
      dw.querySelector('.pt-scrim').animate([{opacity: 0}, {opacity: 1}], {duration: d.base, easing: ec.out});
      // 左缘缝线（词汇表"打开面板"，晚 100ms 的次要动作）：平针本身是虚线，用裁切从上往下缝出来
      dw.querySelector('.pt-edge').animate([{clipPath: 'inset(0 -4px 100% -4px)'}, {clipPath: 'inset(0 -4px 100% -4px)', offset: 100 / (100 + d.edge), easing: ec.sew}, {clipPath: 'inset(0 -4px 0 -4px)'}],
        {duration: 100 + d.edge, easing: 'linear'});
    } else if (lv === 'lite') [panel, dw.querySelector('.pt-scrim')].forEach(e => e.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'}));
  }
  x.focus({preventScroll: true});
  try {
    if (kind === 'ledger') { const co = await api('coins'); S.coins = co; renderEarn(); fillLedger(bd, co); }
    else { const p = await api('friend_profile', {pid: arg}); fillFriend(bd, p); api('friend_view_log', {pid: arg}).catch(() => {}); }
  } catch (e) {
    const er = h('div', 'pt-empty'); er.append(h('p', 'bad', t('pt_err_generic')));
    const rb = h('button', 'btn', t('pt_retry')); rb.type = 'button'; rb.onclick = () => openDrawer(kind, arg, S.drawer.opener); er.append(rb);
    bd.replaceChildren(er);
  }
}
function closeDrawer() {
  if (!drawer || drawer.hidden) return false;
  const panel = drawer.querySelector('.pt-panel'), lv = lvl(), d = D();
  let opener = S.drawer && S.drawer.opener;
  if ((!opener || !opener.isConnected) && S.drawer) opener = document.querySelector(S.drawer.sel);
  S.drawer = null; drawer.classList.remove('on');
  const done = () => { drawer.hidden = true; };
  if (lv === 'full') { const a = panel.animate([{transform: 'none'}, {transform: 'translateX(100%)'}], {duration: d.base, easing: EC().exit}); drawer.querySelector('.pt-scrim').animate([{opacity: 1}, {opacity: 0}], {duration: d.base, easing: 'linear'}); a.finished.then(done, done); }
  else if (lv === 'lite') panel.animate([{opacity: 1}, {opacity: 0}], {duration: d.lite, easing: 'linear'}).finished.then(done, done);
  else done();
  if (opener && opener.isConnected) opener.focus({preventScroll: true});
  return true;
}
function kv(k, v) { const r = h('div', 'pt-kv'); r.append(h('span', 'k', k), typeof v === 'string' ? h('b', null, v) : v); return r; }
function fillFriend(bd, p) {
  drawer.querySelector('#pt-dw-h').textContent = p.name + (p.tag ? ' #' + p.tag : '');
  const pr = p.profile || {}, du = p.duo || {}, out = [];
  const top = h('div', 'pt-ptop'); top.append(avatar(p.name, p.online ? 'on' : 'none'));
  const tx = h('div'); tx.append(h('b', 'nm', p.name), h('span', 'sb', [p.online ? t('pt_online') : t('pt_offline') + (p.cached_t ? ' · ' + t('pt_cached', {x: ago(p.cached_t)}) : ''), pr.level ? t('pt_lv', {n: pr.level}) : '', posName(pr.main_role)].filter(Boolean).join(' · ')));
  top.append(tx); out.push(top);
  const sec = (title, ...kids) => { const s = h('section', 'pt-psec'); s.append(h('h4', null, title), ...kids); return s; };
  const aff = h('span', 'pt-affv'); aff.append(h('b', null, fmt(du.affinity)), seam(du.affinity, 140));
  out.push(sec(t('pt_profile_duo'),
    kv(t('pt_games'), fmt(du.games)), kv(t('pt_wr'), num(du.wr) != null ? Math.round(du.wr * 100) + '%' : '—'), kv(t('pt_affinity'), aff),
    h('p', 'pt-sub', t('pt_aff_parts', {g: fmt(du.aff_parts && du.aff_parts.games), s: fmt(du.aff_parts && du.aff_parts.synergy)}))));
  const bt = du.bet_today || {};
  const net = h('b', tone(du.bet_net), sgn(du.bet_net));
  out.push(sec(t('pt_profile_bets'), kv(t('pt_bet_all'), net), h('p', 'pt-sub', t('pt_bet_detail', {w: fmt(du.bet_won), l: fmt(du.bet_lost), tw: fmt(bt.won), tl: fmt(bt.lost)}))));
  const sc = (pr.showcase || []).slice(0, 6);
  if (sc.length && W.BADGE) {
    const row = h('div', 'pt-show');
    sc.forEach(id => { const slot = h('span', 'pt-shs'); row.append(slot);
      api('ach_get', {id}).then(a => { const nm = (typeof LANG !== 'undefined' && LANG === 'zh' ? a.zh : a.en) || a.en || a.zh || '';
        const b = BADGE.el({family: a.family || id, rarity: a.rarity, tier: a.tier, name: nm, size: 40, owner: 'other', state: 'unlocked', hidden: !!a.hidden}); b.title = nm; slot.append(b); })
        .catch(() => { slot.classList.add('chalk'); slot.title = t('pt_showcase_unknown'); }); });
    out.push(sec(t('pt_showcase'), row));
  }
  const rec = (du.recent || []).slice(0, 5);
  if (rec.length) {
    const ul = h('ul', 'pt-rec');
    rec.forEach(g => { const li = h('li', g.win ? 'w' : 'l'); const me = g.me || {}, th = g.them || {};
      li.append(h('span', 'res', t(g.win ? 'sw_win' : 'sw_loss')), h('span', 'md', modeName(g.mode)),
        h('span', 'ch', `${champ(me)} ${fmt(me.k)}/${fmt(me.d)}/${fmt(me.a)}`), h('span', 'ch th', `${champ(th)} ${fmt(th.k)}/${fmt(th.d)}/${fmt(th.a)}`), h('span', 'tm', ago(g.t)));
      ul.append(li); });
    out.push(sec(t('pt_profile_recent'), ul));
  } else out.push(sec(t('pt_profile_recent'), h('p', 'pt-sub', t('pt_no_recent'))));
  bd.replaceChildren(...out);
}
function fillLedger(bd, co) {
  const out = [], ln = co.loan || {};
  const top = h('div', 'pt-ltop'); top.tabIndex = -1; const big = W.COIN ? COIN.el(28) : h('span'); top.append(big, h('b', 'n', fmt(co.balance)), h('span', 'sb', t('coin_balance'))); out.push(top);
  const loan = h('section', 'pt-psec'); loan.append(h('h4', null, t('pt_loan_title')));
  // 借款额度是上限；"现在可借"按后端 _room 的规则扣掉现有欠款（ONE_LOAN：有欠款 = 0）和本局已借（gate U5 N1 / PM 终审）
  const pend = ln.pending && num(ln.pending.amount) > 0 ? num(ln.pending.amount) : 0, avail = num(ln.debt) > 0 ? 0 : Math.max(0, (num(ln.limit) || 0) - pend);
  loan.append(kv(t('pt_loan_limit'), fmt(ln.limit)), kv(t('pt_loan_avail'), fmt(avail)));
  if (num(ln.debt) > 0) loan.append(h('p', 'pt-sub', t('pt_loan_blocked')));
  if (num(ln.debt) > 0) {
    const dv = h('span', 'pt-debtv'); dv.append(pinTag(), h('b', null, fmt(ln.debt)));
    loan.append(kv(t('loan_debt_label'), dv), h('p', 'pt-sub', t('pt_loan_parts', {p: fmt(ln.principal), i: fmt(ln.interest), m: fmt(Math.max(0, (ln.interest_cap || 0) - (ln.interest_total || 0)))})),
      h('p', 'pt-sub', t('pt_next_charge', {t: when(ln.next_charge_t)})));
    const f = h('form', 'pt-repay'); f.noValidate = true;
    const lab = h('label', null, t('pt_repay_amt')), inp = h('input', 'field'); inp.id = 'pt-repay-in'; lab.htmlFor = inp.id; inp.inputMode = 'numeric'; inp.placeholder = fmt(Math.min(ln.debt, co.balance));
    const b1 = h('button', 'btn', t('loan_repay_btn')), b2 = h('button', 'btn fill', t('pt_repay_all')); b1.type = 'submit'; b2.type = 'button';
    const msg = h('p', 'pt-merr'); msg.setAttribute('role', 'alert');
    inp.maxLength = 7;
    inp.oninput = () => { const bad = amtOf(inp.value) == null; inp.setAttribute('aria-invalid', String(bad)); msg.textContent = bad ? t('pt_int_only') : ''; };
    const go = async amt => {
      b1.disabled = b2.disabled = true; msg.textContent = '';
      try { const r = await api('loan_repay', amt == null ? {} : {amount: amt}); const paid = (num(ln.debt) || 0) - (num(r.loan && r.loan.debt) || 0);
        if (els.cap && num(r.balance) != null && r.balance < els.cap._bal) { S.expect += els.cap._bal - r.balance; COIN.spend(els.cap, els.cap._bal - r.balance); }
        S.debt = num(r.loan && r.loan.debt) || 0; renderDebt(); if (W.toast) toast(t('pt_repaid', {x: fmt(paid)}));
        const co2 = await api('coins'); S.coins = co2; renderEarn(); fillLedger(bd, co2); bd.querySelector('.pt-ltop').focus({preventScroll: true});   // 还款表单可能随欠款清零消失：焦点落到余额上（可聚焦，gate U5 N9）
      } catch (e) { msg.textContent = errText(e); b1.disabled = b2.disabled = false; }
    };
    f.onsubmit = e => { e.preventDefault(); const a = amtOf(inp.value);
      if (a == null || (a && !+a)) { msg.textContent = a == null ? t('pt_int_only') : t('pt_repay_min'); inp.focus(); } else if (a) go(+a); else inp.focus(); };
    b2.onclick = () => go(null);
    b2.disabled = !(num(co.balance) > 0); b1.disabled = !(num(co.balance) > 0);
    const row = h('div', 'pt-repayrow'); row.append(inp, b1, b2);
    f.append(lab, row, msg);
    if (!(num(co.balance) > 0)) { inp.disabled = true; inp.placeholder = ''; f.append(h('p', 'pt-sub', t('pt_repay_none'))); }   // 余额 0：说清楚为什么不能还
    loan.append(f);
  } else loan.append(h('p', 'pt-sub', t('pt_no_debt')));
  if (ln.pending && num(ln.pending.amount) > 0) loan.append(h('p', 'pt-note', t('pt_pending_loan', {x: fmt(ln.pending.amount)})));
  out.push(loan);
  const vs = vsBlock(); if (vs) out.push(vs);
  const lg = h('section', 'pt-psec'); lg.append(h('h4', null, t('pt_log_title')));
  const ul = h('ul', 'pt-log'), lang = (typeof LANG !== 'undefined' && LANG === 'zh') ? 'zh' : 'en';
  (co.log || []).slice(0, 50).forEach(r => {
    const li = h('li', r.pending ? 'pend' : '');
    const amt = h('b', r.pending ? 'muted' : tone(r.amount), r.kind === 'bet_refund' ? '±0' : sgn(r.amount));
    li.append(h('span', 'tm', when(r.t)), h('span', 'tx', (r[lang] || r.en || r.zh || '—') + (r.pending ? ' · ' + t('pt_log_pending') : '') + (num(r.fee) > 0 ? ' ' + t('pt_fee_paren', {x: fmt(r.fee)}) : '')), amt);
    ul.append(li);
  });
  if (!ul.children.length) ul.append(h('li', 'pt-sub', t('pt_log_empty')));
  lg.append(ul); out.push(lg);
  bd.replaceChildren(...out);
}

// ---------- 份额菜单（⋯：我的余额 公开 / 未公开） ----------
function shareMenu(btn) {
  let m = root.querySelector('.pt-menu');
  if (m) { m.remove(); btn.setAttribute('aria-expanded', 'false'); return; }
  const on = !(S.board && S.board.share === false);
  m = h('div', 'pt-menu'); m.setAttribute('role', 'menu');
  const it = h('button', 'pt-mi'); it.type = 'button'; it.setAttribute('role', 'menuitemcheckbox'); it.setAttribute('aria-checked', String(on));
  it.append(tick(on), h('span', null, t(on ? 'pt_share_on' : 'pt_share_off')));
  it.onclick = async () => {
    m.remove(); btn.setAttribute('aria-expanded', 'false'); btn.focus();
    try { await api('settings_save', {general: {share_balance: !on}}); if (GEN()) GEN().share_balance = !on; if (S.board) S.board.share = !on; loadBoard(); }
    catch (e) { if (W.toast) toast(t('pt_err_generic'), true); }
  };
  m.append(it, h('p', 'pt-sub', t('pt_share_d')));
  btn.after(m); btn.setAttribute('aria-expanded', 'true'); it.focus();
}

// ---------- 事件 ----------
function onClick(e) {
  const a = e.target.closest('[data-act]');
  if (!a) {
    if (e.target.closest('.pt-banner.link') && PARTYUI.onBanner) PARTYUI.onBanner(S.view && S.view.last);
    if (!e.target.closest('.pt-menu')) root.querySelector('.pt-menu')?.remove();
    return;
  }
  const act = a.dataset.act;
  if (act === 'retry') load();
  else if (act === 'settings' && typeof openSettings === 'function') openSettings('party');
  else if (act === 'relay') {                     // 中转设置流程由"简化流程"那边提供（openRelaySetup）；没有时退回 设置 › 组排
    if (typeof W.openRelaySetup === 'function') W.openRelaySetup(); else if (typeof openSettings === 'function') openSettings('party');
  } else if (act === 'relay-what') { const m = els.setup.querySelector('.more'); m.hidden = !m.hidden; a.setAttribute('aria-expanded', String(!m.hidden)); }
  else if (act === 'mates') { S.frAll = !S.frAll; renderFriends(); root.querySelector('[data-act=mates]')?.focus(); }
  else if (act === 'invite') {
    // 2.2 fix（REVIEW-1 S3）：按生效的中转（官方 / 自己的）生成邀请话术（FLOW.inviteText，总带中转地址）；都没有才去设置页
    const txt = W.FLOW && FLOW.inviteText ? FLOW.inviteText(GEN() || {}) : ((GEN() || {}).party_relay ? t('relay_invite', {u: GEN().party_relay}) : '');
    if (!txt) { if (typeof openSettings === 'function') openSettings('party'); return; }
    (navigator.clipboard ? navigator.clipboard.writeText(txt) : Promise.reject()).then(() => W.toast && toast(t('pt_copied')), () => W.toast && toast(txt));
  } else if (act === 'ledger') openDrawer('ledger', null, a);
  else if (act === 'friend') openDrawer('friend', a.dataset.pid, a);
  else if (act === 'share') shareMenu(a);
}
const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
const topModal = () => { const m = [...document.querySelectorAll('.modal.on')]; return m.length ? m[m.length - 1] : null; };
function layer() { if (S.dlg) return S.dlg.el; const m = topModal(); if (m) return null; return drawer && drawer.classList.contains('on') ? drawer.querySelector('.pt-panel') : null; }   // 退场动画期间已不算打开
function onKey(e) {
  const menu = root && root.querySelector('.pt-menu');
  if (e.key === 'Escape' && menu) { e.preventDefault(); e.stopImmediatePropagation(); menu.remove(); root.querySelector('.pt-more')?.focus(); return; }
  if (S.dlg) {
    if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); S.dlg.close(false); return; }
    if (e.key === 'Tab') trap(e, S.dlg.el);
    return;
  }
  const L = layer();
  if (!L) return;                                         // 更高的应用弹窗（设置）开着：陷阱让位
  if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeDrawer(); return; }
  if (e.key === 'Tab' && !e.ctrlKey && !e.metaKey && !e.altKey) trap(e, L);
}
function trap(e, L) {
  const list = [...L.querySelectorAll(FOCUSABLE)].filter(x => x.getClientRects().length && !x.closest('[hidden],[inert]'));
  if (!list.length) { e.preventDefault(); return; }
  const i = list.indexOf(document.activeElement), last = list.length - 1;
  if (i < 0 || (e.shiftKey && i === 0) || (!e.shiftKey && i === last)) { e.preventDefault(); (e.shiftKey ? list[last] : list[0]).focus(); }
}
function onFocusIn(e) {
  const L = S.dlg ? S.dlg.el : layer();
  if (!L || L.contains(e.target)) return;
  const m = topModal(); if (m && m.contains(e.target)) return;
  const list = [...L.querySelectorAll(FOCUSABLE)].filter(x => x.getClientRects().length);
  if (list.length) list[0].focus({preventScroll: true});
}
// nav.js 的 anyOverlay() 也认这两个（抽屉 / 借款框开着时不切屏）
build();
W.PARTYUI = Object.assign(W.PARTYUI || {}, {onState, cseq, load, memberOrder, openDrawer, closeDrawer, glyphs: {spool, looseEnd}, expectSpend: n => { S.expect += n; }, _S: S});

const css = document.createElement('style');
css.textContent = `
.pt{--c:var(--gwen);display:flex;flex-direction:column;gap:16px}
.pt [hidden],.pt-dw [hidden]{display:none!important}
.pt .btn{--c:var(--gwen)}
.pt .btn.sm{padding:4px 10px;font-size:var(--fs-sm)}
.pt-head{display:flex;align-items:center;gap:16px;flex-wrap:wrap;min-height:36px;flex:none}   /* flex:none：.pt 是纵向 flex，min-height 显式给了 36px 后标题行会被压到 36px，换行的名人堂入口就压到成员列上（es / ja 960） */
.pt-h2{font:800 var(--fs-3xl)/1.2 var(--sans);color:var(--text);letter-spacing:.06em}
/* 阶段线（UI 刷新 2.2 §3.2）：大厅 → 英雄选择 → 对局 → 结算；走过的段 --gwen 实线，没到的粉笔点线；针停在当前阶段前（静止） */
.pt-phase{position:relative;display:flex;align-items:center;font-size:var(--fs-sm);color:var(--muted);padding-left:20px;white-space:nowrap}
.pt-phase .st{padding:0 6px}
.pt-phase .st.done{color:var(--text-2)}
.pt-phase .st.on{color:var(--text);font-weight:var(--fw-semibold)}
.pt-phase .ln{width:22px;height:0;border-top:1px dotted var(--chalk)}
.pt-phase .ln.done{border-top:2px solid var(--gwen)}
.pt-ndl{position:absolute;left:0;top:50%;width:16px;height:10px;margin-top:-5px;pointer-events:none}
.pt-ndl[hidden]{display:none}
.pt-ndl svg{width:16px;height:10px;overflow:visible}
.pt-ndl .sh{stroke:var(--silver);stroke-width:1.4;stroke-linecap:round}.pt-ndl .tp{stroke:var(--mist);stroke-width:1.1;stroke-linecap:round}
.pt-ndl .ey{fill:none;stroke:var(--bg-deep);stroke-width:.7}
.pt-recon{font:var(--fs-sm) var(--chalk-font);color:var(--chalk)}
.pt-head .chip.pt-follow{margin:0}
.pt-head .chip.pt-follow:not(.show){display:none}
/* R-007 B1（V4.1 §4 / §6）：右栏宽 396，窗口 ≥ 1600 宽时 440（和配乐屏的右栏同一组宽度；原来 340 / ≥ 1800 时 380） */
.pt-grid{display:grid;grid-template-columns:minmax(0,1fr) 396px;gap:16px 24px;align-items:start;max-width:1760px}
@media (min-width:1600px){.pt-grid{grid-template-columns:minmax(0,1fr) 440px}}
.pt-main,.pt-side{display:flex;flex-direction:column;gap:16px;min-width:0}
/* 960（窗口 < 1100，断点和配乐屏同一个值 1099.98px）：右栏移到量体台下面，账本与"常一起排的人"两列并排；页面纵向滚动 */
@media (max-width:1099.98px){.pt-grid{grid-template-columns:minmax(0,1fr)}.pt-side{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start}}
.pt-card{position:relative;padding:16px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.pt-h4{font:var(--fw-regular) var(--fs-sm)/1.4 var(--sans);color:var(--muted);letter-spacing:.12em}
:is(:lang(en),:lang(es)) .pt-h4{letter-spacing:.02em}
.pt-link{font-size:var(--fs-sm);color:var(--text-2);padding:2px 4px;border-radius:var(--r-sm);min-height:24px}   /* qa-1 #13：指针目标 ≥ 24px */
.pt-link::after{content:" ›"}
.pt-link:hover{color:var(--text)}
.pt-cnt{font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums}
.pt-sub{font-size:var(--fs-sm);line-height:1.6;color:var(--muted);margin-top:4px}
.pt-sub.bad,.pt .bad{color:color-mix(in srgb,var(--danger) 86%,var(--text))}
.pt .muted{color:var(--muted)}
.pt .up{color:var(--ok)}.pt .down{color:color-mix(in srgb,var(--danger) 86%,var(--text))}.pt .zero{color:var(--muted)}
.pt-chd{display:flex;align-items:center;justify-content:space-between;gap:8px;position:relative}
/* 量体台（主角）：五列等宽布片，我永远第一列（紫标记条 + "你"布标 + 平针圈） */
.pt-squad{padding:0;background:none;box-shadow:none}
.pt-mems{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}
.pt-mem{position:relative;display:flex;flex-direction:column;align-items:flex-start;min-width:0;min-height:208px;padding:14px 14px 12px;border-radius:var(--r-lg);background:var(--surface-2)}
.pt-mem .pt-av{margin:12px 0 10px;width:44px;height:44px}
.pt-mem .pt-av .ring{width:44px;height:44px}
.pt-pos{font-size:var(--fs-xs);letter-spacing:.14em;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
:is(:lang(en),:lang(es)) .pt-pos{letter-spacing:.04em}
.pt-ondot{position:absolute;right:14px;top:16px;width:8px;height:8px;border-radius:50%;background:var(--ok)}
.pt-mem.me{background:color-mix(in srgb,var(--lavender) 7%,var(--surface-2))}
.pt-mem.me::before{content:"";position:absolute;left:0;top:14px;bottom:14px;width:3px;border-radius:0 2px 2px 0;background:var(--lavender)}
.pt-mem.none{background:transparent;box-shadow:inset 0 0 0 1px var(--line-strong)}
.pt-mem.none .pt-mname b,.pt-mem.old .pt-mname b{color:var(--text-2)}
.pt-mem.slot{background:transparent;box-shadow:none;outline:1px dashed color-mix(in srgb,var(--chalk) 70%,transparent);outline-offset:-1px;color:var(--muted);font-size:var(--fs-md)}
.pt-mem.slot .pt-av{opacity:.7}
.pt-mem.skel{background:linear-gradient(color-mix(in srgb,var(--surface-2) var(--weave-veil,82%),transparent) 0 0),url(assets/tex/weave.png) 0 0/96px,var(--surface-2)}
.pt-chalk{grid-column:span 4;flex-direction:row;align-items:center;gap:24px;flex-wrap:wrap;padding:24px}
.pt-chalk.k-error{grid-column:1/-1;min-height:120px}
.pt-rings{display:flex;gap:10px}
.pt-rings .pt-av{margin:0}
.pt-ctx{flex:1;min-width:200px}
.pt-ctx b{display:block;font-size:15px;color:var(--text);font-weight:var(--fw-semibold)}
.pt-ctx p{font-size:var(--fs-md);line-height:1.6;color:var(--muted);margin-top:2px}
.pt-mtx{min-width:0;max-width:100%}
.pt-mname{display:flex;align-items:center;gap:6px;min-width:0}
.pt-mname b{font:700 18px/1.25 var(--sans);color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.pt-mem.me .pt-mname b{color:var(--gwen-hi)}
@media (min-width:2200px){.pt-mname b{font-size:var(--fs-2xl)}.pt-mem .pt-av{width:52px;height:52px}.pt-mem .pt-av .ring{width:52px;height:52px}}
.pt-msub{font-size:var(--fs-sm);color:var(--muted);margin-top:2px;max-width:100%;overflow:hidden;overflow-wrap:break-word;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2}
.pt-you{flex:none;font-size:var(--fs-xs);line-height:1;padding:3px 6px;border-radius:var(--r-sm);color:var(--bg-deep);background:var(--lavender);font-weight:700}
.pt-flag{flex:none;font-size:var(--fs-xs);line-height:1.3;padding:3px 6px;border-radius:var(--r-sm)}
.pt-flag.chalk{color:var(--muted);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--chalk) 60%,transparent)}
.pt-flag.warn{padding:0;color:var(--muted)}
/* 称号只上名字下的缎带（BL 2-1）；同排 · 默契在最下 */
:is(#pt,.hd-card) .pt-mem .pt-mright{margin-top:auto;padding-top:10px;display:flex;flex-direction:column;align-items:flex-start;gap:8px;max-width:100%;min-width:0;flex:none}
:is(#pt,.hd-card) .pt-mem.fm-has .pt-mtx{min-width:0}
:is(#pt,.hd-card) .pt-mem.fm-has .pt-rb{order:0;justify-content:flex-start;max-width:100%}
:is(#pt,.hd-card) .pt-mem .pt-rb .fm-rb{align-items:flex-start}
:is(#pt,.hd-card) .pt-mem.fm-has.rb-wrap{flex-wrap:nowrap}
:is(#pt,.hd-card) .pt-mem.fm-has.rb-wrap .pt-mright{display:flex}
.pt-aff{font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums}
.pt-aff b{color:var(--text-2);font-weight:var(--fw-semibold)}
.pt-rb:empty{display:none}
@media (max-width:1099.98px){.pt-mem{min-height:184px;padding:12px 10px 10px}.pt-mname b{font-size:var(--fs-xl)}}
.pt-seam .todo{stroke:var(--line-strong);stroke-width:1.2;stroke-dasharray:3 2.4}
.pt-seam .done{stroke:var(--gwen);stroke-width:1.6;stroke-linecap:round}
.pt-seam{overflow:visible}
/* 没连中转：一条行动带（主按钮在右） */
.pt-setup{display:flex;align-items:center;gap:12px;padding:16px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.pt-setup .tx{flex:1;min-width:0}
.pt-setup b{font-size:15px;color:var(--text)}
.pt-setup p{font-size:var(--fs-md);line-height:1.6;color:var(--muted);margin-top:2px}
.pt-setup .more{color:var(--text-2)}
.pt-setup .btn{flex:none;white-space:nowrap}
.pt-setup .btn.fill{background:var(--gwen-hi);color:var(--bg);border-color:transparent;font-weight:var(--fw-semibold)}
@media (max-width:1099.98px){.pt-setup{flex-wrap:wrap}.pt-setup .tx{flex-basis:100%}}
/* 账本：余额 32px + 今日净额；今天还能赚；币榜 */
.pt-lgtop{display:flex;align-items:baseline;gap:8px}
.pt-big{font:800 32px/1.1 var(--sans);letter-spacing:-.02em;font-variant-numeric:tabular-nums;color:var(--text)}
.pt-unit{font-size:var(--fs-sm);color:var(--muted)}
.pt-tdn{margin-left:auto;font-size:var(--fs-md);color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap}
.pt-lgh{margin-top:16px}
.pt-reset{margin-top:6px;font-size:var(--fs-xs);color:var(--muted)}   /* qa-1 #9：--faint 不作可读文字色 */
.pt-board{margin-top:16px}
.pt-board[hidden]{display:none}
.pt-brow .bal .td{min-width:40px;text-align:right;font-weight:var(--fw-regular);font-size:var(--fs-sm)}
/* 头像布补丁 */
.pt-av{position:relative;flex:none;width:40px;height:40px;border-radius:50%;display:grid;place-items:center}
.pt-av .pf{position:absolute;inset:3px;border-radius:50%;background:linear-gradient(color-mix(in srgb,var(--surface-3) var(--weave-veil,82%),transparent) 0 0),url(assets/tex/weave.png) 0 0/96px,var(--surface-3)}
.pt-av.none .pf,.pt-av.old .pf{background:transparent}
.pt-av .ini{position:relative;font:var(--fw-semibold) 15px/1 var(--sans);color:var(--text-2)}
.pt-av.none .ini,.pt-av.old .ini{color:var(--muted)}
.pt-av .ring{position:absolute;inset:0;width:40px;height:40px;overflow:visible}
.pt-av .r0,.pt-av .r1{fill:none;stroke-width:1.6}
.pt-av.me .r0{stroke:var(--gwen);stroke-dasharray:3 2.4}
.pt-av.on .r0,.pt-av .r1{stroke:var(--silver)}
.pt-av.none .r0,.pt-av.old .r0{stroke:var(--chalk);stroke-dasharray:.1 3.2;stroke-linecap:round;stroke-width:1.8}
.pt-av.lighting .r0{stroke:var(--chalk);stroke-dasharray:.1 3.2;stroke-linecap:round}
.pt-av .dot{position:absolute;right:0;bottom:1px;width:10px;height:10px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 2px var(--surface-2);display:none}
.pt-av.on .dot{display:block}
/* 压注区 */
.pt-bhead{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.pt-pill{flex:none;font-size:var(--fs-sm);line-height:1;padding:6px 10px;border-radius:999px;color:var(--text-2);box-shadow:inset 0 0 0 1px var(--line-strong);background:var(--surface-2)}
.pt-pill.s-open{color:var(--text);box-shadow:inset 0 0 0 1px var(--gwen)}
.pt-pill.s-error{color:var(--danger);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--danger) 60%,transparent)}
.pt-pill.s-closed{border:0;box-shadow:none;outline:1px dashed color-mix(in srgb,var(--chalk) 70%,transparent);outline-offset:-1px;background:transparent}
.pt-bline{flex:1;min-width:200px;font-size:var(--fs-md);line-height:1.6;color:var(--text-2)}
.pt-btt{font:700 var(--fs-xl)/1.3 var(--sans);color:var(--text)}
.pt-bets.one{padding:12px 16px}
.pt-bets.one .pt-btt{font-size:var(--fs-lg)}
.pt-tl{position:relative;height:2px;margin:10px 0 0;border-top:1px dotted var(--chalk)}
.pt-tl i{position:absolute;left:0;right:0;top:-1px;height:2px;background:var(--gwen);transform-origin:0 50%;transform:scaleX(0)}
.pt-tl.warn{border-top-color:var(--warn)}
.pt-timer{flex:none;font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums}
.pt-closed{display:flex;flex-direction:column;align-items:center;gap:12px;padding:24px 12px 12px;text-align:center}
.pt-mkts{position:relative;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:16px}
@media (max-width:1180px){.pt-mkts{gap:8px}.pt-form{flex-wrap:wrap;row-gap:4px}.pt-form label{width:100%}.pt-form .field{flex:1;width:auto;padding:8px 6px;font-size:var(--fs-md)}}   /* 960：标签单独一行，输入框不被挤成一格 */
.pt-mkt{position:relative;display:flex;flex-direction:column;gap:8px;min-width:0;padding:12px;border-radius:var(--r-md);background:var(--surface-2);box-shadow:inset 0 0 0 1px var(--line)}
.pt-mkt.m-both{box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--metal-prism-lo) 70%,transparent);background:color-mix(in srgb,var(--metal-prism-lo) 9%,var(--surface-2))}   /* 双冠：紫色调局部染色（E.9），不用金铺底 */
.pt-mkt.chalk{background:transparent;box-shadow:none;outline:1px dashed color-mix(in srgb,var(--chalk) 65%,transparent);outline-offset:-1px}
.pt-mkt.chalk .pt-stakes,.pt-mkt.chalk .pt-pool,.pt-mkt.chalk .pt-mine{display:none}
.pt-mhd{display:flex;align-items:center;gap:8px;min-width:0}
.pt-mhd b{font:var(--fw-semibold) var(--fs-lg)/1.3 var(--sans);color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pt-glyph{flex:none;width:18px;height:18px;color:var(--silver);will-change:transform}   /* 自己一层：切页第 0 帧整页重画时，这个 512 视框缩到 18px 的字形不跟着页面图块重新光栅化（不然随机落进两种抗锯齿，最大差 13 级；只取整位置不够）。测试 test_party_page.py::test_market_glyph_is_its_own_layer */
.m-both .pt-glyph{color:var(--gold)}
.pt-mkt.chalk .pt-glyph{color:var(--chalk)}
.pt-ltag{position:absolute;right:8px;top:-8px;font-size:var(--fs-xs);line-height:1;color:var(--silver);background:var(--surface-3)}
.pt-ltag:empty{display:none}
.pt-ltag:not(:empty){padding:3px 6px;border-radius:var(--r-sm);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--silver) 55%,transparent)}   /* 卡角缝上的"已锁定"小布标 */
.pt-mdesc{font-size:var(--fs-sm);line-height:1.5;color:var(--muted)}
.pt-stakes{list-style:none;display:flex;flex-direction:column;gap:4px;margin:0;padding:0}
.pt-st{display:grid;grid-template-columns:18px minmax(0,1fr) auto;grid-template-rows:auto auto;column-gap:8px;align-items:center;padding:4px 6px;border-radius:var(--r-sm);font-size:var(--fs-md)}
.pt-st .nm{color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pt-st.me .nm{color:var(--gwen-hi)}
.pt-st .amt{font-weight:var(--fw-semibold);color:var(--text);font-variant-numeric:tabular-nums}
.pt-st .ifr{grid-column:2/4;font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums}
.pt-st.unsynced{outline:1px dashed color-mix(in srgb,var(--chalk) 75%,transparent);outline-offset:-1px}
.pt-st.unsynced .ifr{color:var(--warn)}
.pt-dot{grid-row:1/3;width:18px;height:18px;border-radius:50%;display:grid;place-items:center;font:var(--fw-semibold) 10px/1 var(--sans);color:var(--text-2);background:var(--surface-3);box-shadow:inset 0 0 0 1px var(--silver-lo)}
.pt-st.me .pt-dot{box-shadow:inset 0 0 0 1px var(--gwen)}
.pt-none{font-size:var(--fs-sm);color:var(--muted);padding:4px 0}
.pt-pool{display:flex;justify-content:space-between;align-items:center;font-size:var(--fs-md);color:var(--muted);padding-top:8px;border-top:1px solid var(--line)}
.pt-pool .pv{display:inline-flex;align-items:center;gap:4px;color:var(--text);font-variant-numeric:tabular-nums}
.pt-mine{font-size:var(--fs-md);line-height:1.5;color:var(--text-2);min-height:20px}
.pt-mine b.up{font-size:var(--fs-xl)}
.pt-mine small{display:block;font-size:var(--fs-xs);color:var(--muted)}
.pt-form{display:flex;align-items:center;gap:8px;margin-top:auto}
.pt-form[hidden]{display:none}
.pt-form.ghost{pointer-events:none}
.pt-form label{flex:none;font-size:var(--fs-md);color:var(--muted)}
.pt-form .field{min-width:0;width:100%;padding:8px 10px;font-variant-numeric:tabular-nums}
.pt-form .field:focus{border-color:var(--gwen-hi);box-shadow:none}
.pt-form .btn{flex:none}
.pt-prev{font-size:var(--fs-sm);line-height:1.5;padding:8px 10px;border-radius:var(--r-sm);color:var(--text-2);outline:1px dashed color-mix(in srgb,var(--gwen) 60%,transparent);outline-offset:-1px;font-variant-numeric:tabular-nums}
.pt-prev[hidden]{display:none}
.pt-prev.bad{outline-color:color-mix(in srgb,var(--danger) 55%,transparent);color:color-mix(in srgb,var(--danger) 86%,var(--text))}
.pt-merr{font-size:var(--fs-sm);color:color-mix(in srgb,var(--danger) 86%,var(--text))}
.pt-merr:empty{display:none}
/* 封口线的位置只是排版，不是动效：不许被 lite 的全局 transition-duration 过渡（gate U5 B4，lite 只留 opacity） */
.pt-lockseam{position:absolute;left:0;right:0;top:0;width:100%;height:8px;overflow:visible;pointer-events:none;transition:none}
.pt-form.gone,.pt-form.gone *{visibility:hidden}
.pt-form:is(.gone,.ghost),.pt-form:is(.gone,.ghost) *{transition:none}   /* 锁定时输入框只走 WAAPI 的 opacity 淡出：不许 lite 的全局 150ms 把 visibility 也过渡一遍 */
.pt-lockseam .ln{stroke:var(--silver);stroke-width:1.6;stroke-linecap:round;stroke-dasharray:6 4}   /* 封口平针（--silver，SKILL §2.1） */
.pt-lockseam .kn{fill:var(--silver);transform-box:fill-box;transform-origin:center}
.pt-rules{margin-top:12px;font-size:var(--fs-sm);line-height:1.7;color:var(--muted)}
/* 结算横幅（布片 + 蕾丝边） */
.pt-banner{position:relative;margin-top:16px;padding:12px 16px 16px;border-radius:var(--r-md);background:var(--surface-3);box-shadow:inset 0 0 0 1px var(--line-strong)}
.pt-banner.link{cursor:pointer}
.pt-banner .pt-lace{position:absolute;left:12px;right:12px;bottom:-5px;width:calc(100% - 24px)}
.pt-bnhd{display:flex;justify-content:space-between;align-items:baseline;gap:12px}
.pt-bnhd>b{font-size:var(--fs-lg);color:var(--text)}
.pt-my{font-size:var(--fs-md);color:var(--text-2)}.pt-my b{font-size:var(--fs-xl);font-variant-numeric:tabular-nums}
.pt-bnl{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-direction:column;gap:4px;font-size:var(--fs-md);color:var(--text-2)}
.pt-bnl li{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline}
.pt-bnl .mk{color:var(--muted);min-width:64px}
.pt-bnl .pt-bp b{font-variant-numeric:tabular-nums}
.pt-bnl small{font-size:var(--fs-xs);color:var(--muted);margin-left:2px;white-space:nowrap}
/* 币榜 */
.pt-more{width:28px;height:24px;display:grid;place-items:center;border-radius:var(--r-sm);color:var(--muted)}
.pt-more svg{width:16px;height:4px;fill:currentColor}
.pt-more:hover{color:var(--text);background:var(--surface-2)}
.pt-menu{position:absolute;right:16px;top:44px;z-index:3;width:240px;padding:8px;border-radius:var(--r-md);background:var(--surface-3);box-shadow:inset 0 0 0 1px var(--line-strong),0 12px 32px rgba(0,0,0,.45)}
.pt-mi{display:flex;align-items:center;gap:8px;width:100%;padding:8px;border-radius:var(--r-sm);font-size:var(--fs-md);color:var(--text);text-align:left}
.pt-mi:hover{background:var(--surface-2)}
.pt-brows{list-style:none;margin:12px 0 0;padding:0;display:flex;flex-direction:column;gap:2px}
.pt-brow{position:relative;display:flex;align-items:center;justify-content:space-between;gap:8px;height:32px;padding:0 8px 0 12px;border-radius:var(--r-sm);font-size:var(--fs-md)}
.pt-brow .nm{display:flex;align-items:center;gap:8px;min-width:0}
.pt-brow .tx{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--text)}
.pt-brow.me .tx{color:var(--gwen-hi)}
.pt-brow .rk{width:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.pt-brow .bal{display:inline-flex;align-items:center;gap:4px;font-weight:var(--fw-semibold);font-variant-numeric:tabular-nums;color:var(--text)}
.pt-brow.most::before{content:"";position:absolute;left:0;top:6px;bottom:6px;width:3px;border-radius:2px;background:var(--gold)}
.pt-spool{flex:none;width:12px;height:14px}.pt-spool .end{fill:var(--gold-lo)}.pt-spool .wind{stroke:var(--gold);stroke-width:1.2}
.pt-loose{flex:none;width:14px;height:14px}.pt-loose .th{fill:none;stroke:var(--chalk);stroke-width:1.2;stroke-linecap:round}.pt-loose .kn{fill:var(--chalk)}
.pt-brow.hid .tx{color:var(--muted)}
.pt-note{font-size:var(--fs-sm);line-height:1.6;color:var(--muted);margin-top:8px;padding:6px 8px;border-radius:var(--r-sm);outline:1px dashed color-mix(in srgb,var(--chalk) 60%,transparent);outline-offset:-1px}
.pt-vs .k{width:100%;color:var(--muted);font-size:var(--fs-xs)}
.pt-vs{margin-top:12px;display:flex;flex-direction:column;gap:8px}
.pt-vsr .l1{display:flex;justify-content:space-between;gap:8px;font-size:var(--fs-md)}
.pt-vsr .nm{flex:0 0 auto;max-width:62%;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.pt-vsr .td{flex:0 1 auto;min-width:0;display:flex;justify-content:flex-end;gap:4px;color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap}
.pt-vsr .td .tx{min-width:0;overflow:hidden;text-overflow:ellipsis}
.pt-vsr .td b{flex:none}
.pt-vsr .l2{font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums}
.pt-fees{margin-top:12px;font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums}
/* 今日赚币 */
.pt-rules-l{list-style:none;margin:12px 0 0;padding:0;display:flex;flex-direction:column;gap:4px}
.pt-rules-l li{display:flex;align-items:center;gap:8px;min-height:28px;font-size:var(--fs-md);color:var(--text)}
.pt-rules-l .lb{flex:1;min-width:0}
.pt-rules-l .v{flex:none;font-variant-numeric:tabular-nums;color:var(--text-2)}
.pt-rules-l li.done .lb{color:var(--muted);text-decoration:line-through;text-decoration-color:color-mix(in srgb,var(--muted) 70%,transparent)}
.pt-tick{flex:none;width:14px;height:14px;fill:none;stroke-linecap:round}
.pt-tick.on .s1,.pt-tick.on .s2{stroke:var(--gwen);stroke-width:1.8}
.pt-tick .eye{stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:.1 2.6}
.pt-debtrow{display:flex;align-items:center;gap:8px;margin-top:12px;padding:8px;border-radius:var(--r-sm);font-size:var(--fs-sm);color:var(--warn);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--warn) 35%,transparent)}
.pt-debtrow>span{flex:1}
.pt-pin{flex:none;width:18px;height:14px;overflow:visible}
.pt-pin .tag{fill:color-mix(in srgb,var(--warn) 18%,var(--surface-3));stroke:var(--warn);stroke-width:.9}
.pt-pin .ln{stroke:var(--warn);stroke-width:.8;stroke-linecap:round;opacity:.8}
.pt-pin .pin{fill:none;stroke:var(--silver);stroke-width:1.1;stroke-linecap:round}
.pt-pin .head{fill:var(--silver-lo);stroke:var(--silver);stroke-width:.6}
/* 常一起排的人：头像胶囊 */
.pt-frl{list-style:none;margin:10px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:8px}
.pt-fr{display:flex;align-items:center;gap:8px;height:36px;max-width:100%;padding:0 12px 0 4px;border-radius:18px;background:var(--surface-2);font-size:var(--fs-md);color:var(--text);text-align:left}
.pt-fr:hover{background:var(--surface-3)}
.pt-fr .a{position:relative;flex:none;width:28px;height:28px;border-radius:50%;display:grid;place-items:center;background:var(--surface-3);font:var(--fw-semibold) var(--fs-sm)/1 var(--sans);color:var(--text-2)}
.pt-fr .a i{position:absolute;right:-1px;bottom:-1px;width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 2px var(--surface-2)}
.pt-fr.off .a i{background:transparent;outline:1px dotted var(--chalk);box-shadow:none}
.pt-fr .nm{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pt-fr.off .nm{color:var(--text-2)}
.pt-fr small{flex:none;font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums}
.pt-empty{padding:12px 0;font-size:var(--fs-sm);line-height:1.7;color:var(--muted)}
/* 抽屉 */
.pt-dw{position:fixed;inset:0;z-index:80}
.pt-dw[hidden]{display:none}
.pt-scrim{position:absolute;inset:0;background:color-mix(in srgb,var(--bg-deep) 60%,transparent)}
.pt-panel{position:absolute;right:0;top:0;bottom:0;width:min(480px,100vw);display:flex;flex-direction:column;background:var(--surface-3);box-shadow:-20px 0 48px rgba(0,0,0,.45)}
.pt-edge{position:absolute;left:0;top:0;width:4px;height:100%;overflow:visible}
.pt-edge line{stroke:var(--silver);stroke-width:1.2;stroke-dasharray:4 3}
.pt-dwhd{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 20px;border-bottom:1px solid var(--line)}
.pt-dwhd h3{font:var(--fw-semibold) var(--fs-3xl)/1.3 var(--sans);color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.pt-dwbd{flex:1;overflow:auto;padding:16px 20px 24px;display:flex;flex-direction:column;gap:16px}
.pt-dw .btn{--c:var(--gwen)}
.pt-ptop,.pt-ltop{display:flex;align-items:center;gap:12px}
.pt-ptop .nm{display:block;font:var(--fw-semibold) var(--fs-2xl)/1.3 var(--sans);color:var(--text)}
.pt-ptop .sb,.pt-ltop .sb{font-size:var(--fs-sm);color:var(--muted)}
.pt-ltop .n{font:var(--fw-semibold) var(--fs-4xl)/1 var(--sans);font-variant-numeric:tabular-nums;color:var(--text)}
.pt-psec{display:flex;flex-direction:column;gap:6px;padding-top:12px;border-top:1px solid var(--line)}
.pt-psec h4{font-size:var(--fs-sm);font-weight:var(--fw-semibold);color:var(--muted)}
:lang(zh) .pt-psec h4{letter-spacing:.15em}
.pt-kv{display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:var(--fs-md);color:var(--text-2)}
.pt-kv b{color:var(--text);font-variant-numeric:tabular-nums}
.pt-affv,.pt-debtv{display:inline-flex;align-items:center;gap:8px}
.pt-debtv b{color:var(--warn)}
.pt-show{display:flex;gap:8px;flex-wrap:wrap}
.pt-shs{width:40px;height:40px;border-radius:50%}
.pt-shs.chalk{outline:1px dashed color-mix(in srgb,var(--chalk) 70%,transparent);outline-offset:-1px}
.pt-rec,.pt-log{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px}
.pt-rec li{display:grid;grid-template-columns:40px 64px minmax(0,1fr) minmax(0,1fr) auto;gap:8px;align-items:center;font-size:var(--fs-sm);color:var(--text-2);padding:4px 0}
.pt-rec .res{font-weight:var(--fw-semibold)}.pt-rec .w .res{color:var(--ok)}.pt-rec .l .res{color:color-mix(in srgb,var(--danger) 86%,var(--text))}
.pt-rec .ch{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}.pt-rec .th{color:var(--muted)}
.pt-rec .tm,.pt-rec .md{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pt-log li{display:grid;grid-template-columns:88px minmax(0,1fr) auto;gap:8px;align-items:baseline;font-size:var(--fs-sm);padding:4px 0;color:var(--text-2)}
.pt-log .tm{color:var(--muted);font-variant-numeric:tabular-nums}
.pt-log b{font-variant-numeric:tabular-nums}
.pt-log li.pend .tx{color:var(--muted)}
.pt-repay{display:flex;flex-direction:column;gap:6px;margin-top:6px}
.pt-repay label{font-size:var(--fs-sm);color:var(--muted)}
.pt-repayrow{display:flex;gap:8px}
.pt-repayrow .field{min-width:0;padding:8px 10px}
.pt-dlg .box{width:min(440px,92vw)}
.pt-dlg .hd b{letter-spacing:.04em}
.pt-dlgp{font-size:var(--fs-lg);line-height:1.7;color:var(--text);padding:12px 0}
.pt-dlg .btn{--c:var(--gwen)}
/* 禁用的实心按钮退成粉笔描边（"全部还清"余额 0 时不再像能点，gate U5 N2）；忙着提交时（aria-busy）不变 */
.pt-dw .btn.fill:disabled:not([aria-busy]){background:transparent;color:var(--muted);font-weight:var(--fw-regular);border:1px dashed color-mix(in srgb,var(--chalk) 70%,transparent);filter:none;opacity:1}
.pt-ltop:focus{outline:none}
/* 顶栏币胶囊 */
.pt-capbtn{flex:none;display:inline-flex;align-items:center;gap:6px;padding:0;border-radius:var(--r-sm);background:none}
.pt-capbtn:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.pt-debt{display:inline-flex;align-items:center;gap:3px;font:var(--fw-semibold) var(--fs-sm)/1 var(--sans);color:var(--warn);font-variant-numeric:tabular-nums}
.pt-debt[hidden]{display:none}
/* 组排的粉色线结（新 / 未读，静止）：打在配乐屏左缘把手的平针上、针眼上方（平针离边 8px；针眼顶在 51 / 120） */
.pt-knot{position:absolute;left:3px;top:36px;width:10px;height:10px;pointer-events:none}
.pt-knot[hidden]{display:none}
.pt-knot svg{width:10px;height:10px;overflow:visible}
.pt-knot .kn{fill:var(--stitch-pink);stroke:var(--bg-deep);stroke-width:.7}
.pt-knot .pk{fill:var(--bg-deep);opacity:.35}
.pt-knot .tl{fill:none;stroke:var(--stitch-pink);stroke-width:1;stroke-linecap:round}
.pt button:focus-visible,.pt-dw button:focus-visible,.pt-banner.link:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
`;
document.head.append(css);
}
