// 2.2 UI 刷新 A（DESIGN §1.3，George 2026-12-16 裁定）：选歌面板 = 一个搜索框。
// 歌单 / 歌曲库 / 网易云 / 粘贴链接全在同一个框里；三个标签页、"歌曲 / 歌单"段控件、独立的粘贴框和同步框、两块"导入为 BGM / 音效"大按钮都删了。
// George：**单击 = 试听，双击（或 Enter）= 用于这个场景**（"使用"按钮是同义的可见提示）。用了之后 5 秒内可撤销。
// 拖文件进面板 = 导入（新行上内联选 BGM / 音效）；底部留一个小的"导入本地文件…"。歌单编辑器每一步自动保存（没有保存 / 取消）。
// 歌单托盘（"边搜边收"；托盘内容由流程线的 ui/plbasket.js 画，接口 window.PLBasket，见 SKILL §5.14）：每首歌行尾一个 ＋（toggle，aria-pressed，
// PLBasket.toggle / add({id,name,artist,dur}) / remove(id)；没有 PLBasket 时隐藏）；面板底部钉一条托盘外框（index.html #pk-tray），
// PLBasket.mount(#plb-host, {scene}) 只挂一次，之后每次打开面板 PLBasket.setScene(scene)。
// 粘贴链接：识别后一行"导入歌单 / 导入单曲 · 用于「场景」"，交给 window.importLink(url, scene)（它不弹 toast，这里按 code 给人话）；
// 没有 importLink 时走原来的 add_link（导入并使用 / 只加入歌曲库）。
// 动效：面板只动 transform（index.html .drawer）；本地结果打字即出、不做动画（每天上百次）；网易云结果首次出现 stagger ≤ 8 行；二级视图右推进入。
'use strict';
{
const W = window, MO = W.MO;
const D = MO.D, EC = MO.EC;
const lvl = () => (MO.level ? MO.level() : 'off');
const $ = s => document.querySelector(s);
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const tr = (k, v) => W.t(k, v);
const fmt = s => (s ? Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0') : '');
const lib = () => (typeof LIB !== 'undefined' && LIB) || {songs: {}, playlists: {}, scenes: {}};
const setting = () => (typeof SET !== 'undefined' ? SET : null);
const scene = () => (typeof target !== 'undefined' ? target : null);
const caps = () => { const S = setting(), pid = W.curPlayer(); return (S && S.caps && S.caps[pid]) || {search: true, links: true, playlists: true, specific: true}; };
const LINK = /(https?:\/\/\S+|music\.163\.com\S*|163cn\.tv\S*|y\.music\.163\.com\S*|spotify:\S+)/i;
const ICON = {
  song: '<svg viewBox="0 0 16 16"><path d="M6 12.2V3.6l7-1.4v8.4"/><circle cx="4.4" cy="12.2" r="1.8"/><circle cx="11.4" cy="10.6" r="1.8"/></svg>',
  cloud: '<svg viewBox="0 0 16 16"><path d="M4.6 12.4h7a2.6 2.6 0 0 0 .3-5.2 3.8 3.8 0 0 0-7.3-.9A3 3 0 0 0 4.6 12.4Z"/></svg>',
  list: '<svg viewBox="0 0 16 16"><path d="M3 4.5h10M3 8h10M3 11.5h6"/></svg>',
  link: '<svg viewBox="0 0 16 16"><path d="M7 9a2.6 2.6 0 0 0 3.7 0l2-2a2.6 2.6 0 0 0-3.7-3.7l-.8.8M9 7a2.6 2.6 0 0 0-3.7 0l-2 2a2.6 2.6 0 0 0 3.7 3.7l.8-.8"/></svg>',
  search: '<svg viewBox="0 0 16 16"><circle cx="7" cy="7" r="4.4"/><path d="M10.4 10.4 13.6 13.6"/></svg>',
};

const P = {open: false, view: 'main', q: '', rows: [], pv: '', ne: {q: '', songs: null, pls: null, err: '', loading: false, shown: false},
           neT: 0, loadT: 0, edit: null, imported: [], menu: null, built: false, from: null,
           trayMounted: false, trayErr: false, trayN: null, trayGen: 0, trayUser: null, trayQ: false,
           lk: {url: '', busy: false, err: '', code: ''}};
try { const v = localStorage.getItem('pk_tray'); P.trayUser = v === '1' ? true : v === '0' ? false : null; } catch (_) {}
// 托盘接口（流程线 ui/plbasket.js）：mount + add 都在才算有；其余方法逐个探测
const PB = () => { const b = W.PLBasket; return b && typeof b.mount === 'function' && typeof b.add === 'function' ? b : null; };
const hasImport = () => typeof W.importLink === 'function';
const LK0 = () => ({url: '', busy: false, err: '', code: ''});
let E = null;
// 双击保护：网易云结果 / "正在搜"在 --d-doherty 之后异步回来，会整表重画。重画把指针下那一行换成新节点，第二下的 mousedown 和 mouseup
// 就落在两个节点上（旧节点一被移出 DOM，浏览器就丢掉这次点击），click / dblclick 都不发，双击丢了。所以：列表里按着键时、
// 以及松开后 --d-dblclick 之内，异步来的重画推迟到这段时间之后（打字、键盘触发的重画照常立即画）。
const press = {down: false, upAt: -1e9, t: 0};
const pressing = () => press.down || performance.now() - press.upAt < D.dblclick;
function renderSoon() {
  clearTimeout(press.t);
  if (!pressing()) { render(); return; }
  press.t = setTimeout(renderSoon, press.down ? D.dblclick : Math.max(0, D.dblclick - (performance.now() - press.upAt)));
}

// ---------- 骨架 ----------
function build() {
  if (P.built) return E;
  const root = $('#pick'), dr = $('#drawer'); if (!root || !dr) return null;
  const hd = h('div', 'pk-hd');
  const dia = h('i', 'pk-dia'); dia.setAttribute('aria-hidden', 'true');
  const forEl = h('div', 'pk-for'); forEl.id = 'pk-for';
  const x = h('button', 'btn ghost pk-x', '✕'); x.type = 'button'; x.onclick = () => W.closeDrawer();
  hd.append(dia, forEl, x);
  const cur = h('div', 'pk-cur'); cur.id = 'cur';
  const note = h('div', 'note'); note.id = 'dnote'; note.style.display = 'none';
  const sb = h('div', 'pk-search');
  const ic = h('span', 'pk-sic'); ic.innerHTML = ICON.search; ic.setAttribute('aria-hidden', 'true');
  const q = h('input', 'field'); q.id = 'q'; q.type = 'search'; q.autocomplete = 'off'; q.spellcheck = false;
  q.setAttribute('role', 'combobox'); q.setAttribute('aria-controls', 'pk-main'); q.setAttribute('aria-expanded', 'true');
  const kb = h('kbd', 'pk-kbd', '/'); kb.setAttribute('aria-hidden', 'true');
  sb.append(ic, q, kb);
  const hint = h('div', 'pk-hint');
  const body = h('div', 'pk-body');
  const main = h('div', 'pk-view on'); main.id = 'pk-main'; main.setAttribute('role', 'listbox');
  const libv = h('div', 'pk-view pk-sub'); libv.id = 'pk-lib';
  const edit = h('div', 'pk-view pk-sub'); edit.id = 'pk-edit';
  body.append(main, libv, edit);
  const foot = h('div', 'pk-foot');
  const imp = h('button', 'btn ghost pk-imp'); imp.type = 'button'; imp.onclick = () => W.pickLocal('bgm');
  const dh = h('span', 'pk-dh'); const st = h('span', 'pk-st'); st.id = 'imp-st'; st.setAttribute('role', 'status');
  foot.append(imp, dh, st);
  const tray = $('#pk-tray');            // 外框在 index.html（布条 + 大头针 + 粉笔字 + 数字纽扣），挪到面板最底下
  const drop = h('div', 'pk-drop'); drop.setAttribute('aria-hidden', 'true'); drop.append(h('span'));
  const sync = $('#syncbar');
  root.prepend(hd, cur, note, sb, hint);
  if (sync) hint.after(sync);
  root.append(body, foot, tray, drop);
  E = {root, dr, forEl, cur, note, q, hint, main, libv, edit, foot, imp, dh, st, drop, body,
       tray, host: $('#plb-host'), trayTg: $('#pk-tray-tg'), trayL: $('#pk-tray-l'), trayN: $('#pk-tray-n'), trayE: $('#pk-tray-e'), trayErrEl: $('#pk-tray-err')};
  E.trayTg.addEventListener('click', () => {
    const o = !tray.classList.contains('open');
    P.trayUser = o; try { localStorage.setItem('pk_tray', o ? '1' : '0'); } catch (_) {}
    setTray(o, true); trayRefresh();
  });
  // 托盘里自己改了内容（移出、清空、保存）→ 行尾 ＋ 的状态和数字跟着变。只在真的有变动时触发，空闲时不跑
  new MutationObserver(trayQueue).observe(E.host, {childList: true, subtree: true, characterData: true});
  q.addEventListener('input', () => {
    P.q = q.value; P.rows = []; if (P.lk.url && !P.lk.busy && !P.q.includes(P.lk.url)) P.lk = LK0();
    if (P.view === 'edit') showView('main'); schedNe(); render();
  });
  q.addEventListener('keydown', onKey);
  body.addEventListener('pointerdown', () => { press.down = true; }, true);
  document.addEventListener('pointerup', () => { if (press.down) { press.down = false; press.upAt = performance.now(); } }, true);
  document.addEventListener('pointercancel', () => { press.down = false; }, true);
  E.body.addEventListener('keydown', onKey);
  dr.addEventListener('keydown', e => {
    if (e.key === '/' && e.target !== q && !inField(e.target)) { e.preventDefault(); q.focus(); return; }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); esc(); }
  });
  $('#pick-scrim').addEventListener('click', () => W.closeDrawer());
  // 拖文件进面板（词汇表"拖放可放置"：虚线缝边只在拖拽悬停期间亮）
  let depth = 0;
  const files = e => e.dataTransfer && [...(e.dataTransfer.types || [])].includes('Files');
  dr.addEventListener('dragenter', e => { if (!files(e)) return; e.preventDefault(); depth++; dropOn(e); });
  dr.addEventListener('dragover', e => { if (!files(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
  dr.addEventListener('dragleave', e => { if (!files(e)) return; if (--depth <= 0) { depth = 0; drop.classList.remove('on'); } });
  dr.addEventListener('drop', e => { if (!files(e)) return; e.preventDefault(); depth = 0; drop.classList.remove('on'); W.importFiles(e.dataTransfer.files, 'bgm'); });
  document.addEventListener('pointerdown', e => { if (P.menu && !P.menu.contains(e.target)) closeMenu(); }, true);
  P.built = true;
  return E;
}
function dropOn(e) {
  const n = e.dataTransfer.items ? [...e.dataTransfer.items].filter(i => i.kind === 'file').length : 0;
  E.drop.firstChild.textContent = tr('pk_drop', {n: n || '…'});
  E.drop.classList.add('on');
}
// ---------- 歌单托盘（外框归这里，内容归 plbasket.js） ----------
function mountBasket(id) {
  if (!E) return;
  const B = PB();
  if (B && !P.trayMounted) {
    try { B.mount(E.host, {scene: id || scene()}); P.trayMounted = true; P.trayErr = false; }
    catch (e) { console.error(e); P.trayErr = true; }
  } else if (B && id && typeof B.setScene === 'function') {
    try { B.setScene(id); } catch (e) { console.error(e); }
  }
  trayErrLine();
  trayRefresh();
  if (B && P.trayMounted) setTray(P.trayUser != null ? P.trayUser : P.trayN > 0, false);
}
function trayErrLine() {
  const el = E.trayErrEl; el.textContent = '';
  el.hidden = !P.trayErr;
  if (!P.trayErr) return;
  const rb = h('button', 'btn ghost', tr('pt_retry')); rb.type = 'button'; rb.onclick = () => mountBasket(scene());
  el.append(h('span', null, tr('pk_tray_err')), rb);
}
const safe = (f, d) => { try { return f(); } catch (_) { return d; } };
function trayQueue() {                          // 同一轮里多次变动只算一次
  if (P.trayQ) return; P.trayQ = true;
  queueMicrotask(() => { P.trayQ = false; trayRefresh(); });
}
function setPlus(b, on) {
  b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on));
  b.textContent = on ? '✓' : '＋';
  const lab = tr(on ? 'pk_plb_rm' : 'pk_plb_add', {x: b._name || ''}); b.setAttribute('aria-label', lab); b.title = lab;
}
function trayRefresh() {
  if (!E) return;
  const B = PB(), T = E.tray;
  T.hidden = !B;
  E.dr.classList.toggle('plb-has', !!B);
  E.root.querySelectorAll('.pk-plb-add').forEach(b => { b.hidden = !B; if (B) { const on = !!safe(() => B.has && B.has(b._sid), false); if (b.classList.contains('on') !== on || !b.hasAttribute('aria-pressed')) setPlus(b, on); } });
  if (!B) { E.dr.classList.remove('plb-on'); P.trayN = null; return; }
  const n = Math.max(0, +safe(() => B.count(), 0) || 0), prev = P.trayN;
  P.trayN = n;
  E.trayL.textContent = tr('pk_tray');
  if (E.trayN.textContent !== String(n)) E.trayN.textContent = String(n);
  T.classList.toggle('empty', !n);
  E.trayE.textContent = n ? '' : tr('pk_tray_empty');
  if (n && !prev && prev != null && P.trayUser == null) setTray(true, true);      // 第一次放进歌：自己展开（用户收起过就不再自作主张）
  const open = T.classList.contains('open');
  E.trayTg.setAttribute('aria-label', tr('pk_tray_aria', {n}) + ' · ' + tr(open ? 'pk_tray_close' : 'pk_tray_open'));
  E.dr.classList.toggle('plb-on', n > 0 || open);
  if (prev != null && n !== prev && P.open) badgeAnim(n > prev);
}
// 动效：只动 transform / opacity，时长全是 token；full / lite / off 三档；一次性，做完即静止
function setTray(open, anim) {
  const T = E.tray, g = ++P.trayGen, L = lvl();
  E.trayTg.setAttribute('aria-expanded', String(open));
  E.host.getAnimations().forEach(a => a.cancel());
  if (open) {
    if (T.classList.contains('open')) return;
    T.classList.add('open');
    if (anim && L !== 'off') E.host.animate(L === 'full' ? [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
                                           {duration: L === 'full' ? D.base : D.lite, easing: EC.out});
    return;
  }
  if (!T.classList.contains('open')) return;
  if (!anim || L === 'off') { T.classList.remove('open'); return; }
  E.host.animate([{opacity: 1}, {opacity: 0}], {duration: Math.min(D.fast, D.lite), easing: EC.out, fill: 'forwards'});
  MO.wait(Math.min(D.fast, D.lite)).then(() => { if (g !== P.trayGen) return; E.host.getAnimations().forEach(a => a.cancel()); T.classList.remove('open'); });
}
function badgeAnim(up) {
  const L = lvl(), b = E.trayN; if (L === 'off') return;
  b.getAnimations().forEach(a => a.cancel());
  if (L === 'full' && up) b.animate([{transform: 'scale(.8)'}, {transform: 'none'}], {duration: D.pop, easing: EC.pop});   // 纽扣弹一下（小实体，允许过冲）
  else b.animate([{opacity: .4}, {opacity: 1}], {duration: L === 'full' ? D.fast : D.lite, easing: EC.out});
}
function plusAnim(b, on) {
  const L = lvl(); if (L === 'off') return;
  b.getAnimations().forEach(a => a.cancel());
  b.animate(L === 'full' && on ? [{opacity: .6, transform: 'scale(.82)'}, {opacity: 1, transform: 'none'}] : [{opacity: .5}, {opacity: 1}],
            {duration: L === 'full' ? D.pop : D.lite, easing: EC.out});
}
const songObj = d => ({id: d.id, name: d.name, artist: (d.item && d.item.artist) || '', dur: (d.item && (d.kind === 'ne-song' ? d.item.duration : d.item.dur)) || d.dur || 0});
async function plbToggle(d, b) {
  const B = PB(); if (!B) return;
  const s = songObj(d);
  try {
    if (typeof B.toggle === 'function') await B.toggle(s);
    else if (safe(() => B.has(s.id), false)) await B.remove(s.id);
    else await B.add(s);
  } catch (e) { W.toast((e && e.message) || tr('pk_tray_err'), true); return; }
  const on = typeof B.has === 'function' ? !!safe(() => B.has(s.id), false) : !b.classList.contains('on');
  if (b.isConnected) { setPlus(b, on); plusAnim(b, on); }
  trayRefresh();
}
const inField = el => !!(el && el.closest && el.closest('input, textarea, select'));

// ---------- 打开 / 关闭 ----------
const cardBtn = id => { const c = document.getElementById('card-' + id); return c ? (c.querySelector('button.name') || c) : null; };
const under = () => [$('#groups')];
function open(id) {
  build(); if (!E) return;
  P.open = true; P.from = cardBtn(id) || document.activeElement;
  P.view = 'main'; P.q = ''; E.q.value = ''; P.rows = []; P.pv = ''; P.ne = {q: '', songs: null, pls: null, err: '', loading: false, shown: false};
  showView('main', true);
  E.dr.style.setProperty('--dc', (typeof COLOR !== 'undefined' && COLOR[id]) || '#E8C77A');
  E.dr.classList.add('open'); $('#pick-scrim').classList.add('on');
  if (W.LAYER) LAYER.hide('picker', under());          // qa-1 #7：遮罩挡住了后面的点击，Tab 也不能走到后面去
  if (!P.lk.busy) P.lk = LK0();
  applyPlayer(); mountBasket(id);
  render();
  E.q.focus({preventScroll: true});
}
function close(was) {
  if (!E) return;
  closeMenu();
  P.open = false; P.edit = null; P.imported = [];
  E.dr.classList.remove('open'); $('#pick-scrim').classList.remove('on');
  if (W.LAYER) LAYER.show('picker', under());
  const back = (was && cardBtn(was)) || P.from;
  // qa-1 #1：焦点在面板里，或者已经丢到 body（点遮罩关闭、面板里的元素被重画）时，都还给打开它的场景卡
  const lost = !document.activeElement || document.activeElement === document.body || E.dr.contains(document.activeElement);
  if (back && back.isConnected && lost && !back.closest('[inert]')) { if (!back.matches('button, input, [tabindex]')) back.tabIndex = -1; back.focus({preventScroll: true}); }
}
function esc() {
  if (P.menu) return closeMenu();
  if (P.view !== 'main') return showView('main');
  if (E.q.value) { E.q.value = ''; P.q = ''; P.rows = []; render(); E.q.focus(); return; }
  W.closeDrawer();
}
function applyPlayer() {
  if (!E) return;
  const pid = W.curPlayer(), c = caps();
  const msg = pid === 'netease' ? '' : tr('pnote_' + pid);
  E.note.style.display = msg ? '' : 'none'; E.note.textContent = msg ? W.playerName(pid) + ' · ' + msg : '';
  E.q.placeholder = tr(c.search && pid === 'netease' ? 'pick_ph' : c.search ? 'pick_ph_search' : c.links ? 'pick_ph_link' : 'pick_ph_local');
  E.q.setAttribute('aria-label', E.q.placeholder);
  E.imp.textContent = tr('import_local'); E.dh.textContent = tr('drop_hint');
  E.trayL.textContent = tr('pk_tray');
}

// ---------- 数据 → 行 ----------
// 行描述：{key, kind: song | pl | ne-song | ne-pl | link | all | new, id, name, sub, dur, item}
function songRow(s) {
  const used = W.scenesUsing('song', s.id);
  return {key: 'song:' + s.id, kind: 'song', id: s.id, name: s.name, dur: s.dur, item: s,
          sub: [s.artist, used.length ? tr('used_by', {x: used.join('、')}) : ''].filter(Boolean).join(' · ')};
}
function plRow(p) {
  const used = W.scenesUsing('playlist', p.id);
  const subs = [tr('kind_' + p.kind), p.songs.length ? tr('songs_n', {n: p.songs.length}) : (p.kind === 'custom' ? tr('empty_pl') : tr('not_synced'))];
  if (used.length) subs.push(tr('used_by', {x: used.join('、')}));
  return {key: 'pl:' + p.id, kind: 'pl', id: p.id, name: p.name, sub: subs.join(' · '), item: p};
}
const ORDER = {custom: 0, synced: 1, preset: 2};
const plSorted = () => Object.values(lib().playlists).sort((a, b) => ORDER[a.kind] - ORDER[b.kind] || a.name.localeCompare(b.name));
const match = (s, q) => s.toLowerCase().includes(q);
function recent() {
  let r = []; try { r = JSON.parse(localStorage.getItem('pk_recent') || '[]'); } catch (_) {}
  const L = lib();
  return r.filter(x => (x.type === 'song' ? L.songs[x.ref] : L.playlists[x.ref])).slice(0, 3);
}
function remember(type, ref) {
  let r = []; try { r = JSON.parse(localStorage.getItem('pk_recent') || '[]'); } catch (_) {}
  r = [{type, ref}, ...r.filter(x => !(x.type === type && x.ref === ref))].slice(0, 5);
  try { localStorage.setItem('pk_recent', JSON.stringify(r)); } catch (_) {}
}

// ---------- 画 ----------
function render() {
  clearTimeout(press.t);
  if (!E || !P.open) return;
  const id = scene(); if (!id) return;
  renderHead(id);
  if (P.view === 'lib') renderLibView();
  else if (P.view === 'edit') renderEditor();
  renderMain();
}
function renderHead(id) {
  const parts = tr('drawer_for', {x: '\u0000'}).split('\u0000');
  E.forEl.textContent = ''; const sp = h('span', null, W.sceneName(id));
  E.forEl.append(document.createTextNode(parts[0]), sp, document.createTextNode(parts[1] || ''));
  const L = lib(), sc = L.scenes[id] || {};
  const label = sc.type === 'song' ? (L.songs[sc.ref] || {}).name : sc.type === 'playlist' ? (L.playlists[sc.ref] || {}).name : '';
  E.cur.textContent = '';
  const ic = h('span', 'pk-ic'); ic.innerHTML = sc.type === 'playlist' ? ICON.list : ICON.song; ic.setAttribute('aria-hidden', 'true');
  const info = h('div', 'pk-ci'); info.append(h('small', null, tr('pk_cur')));
  const tm = (typeof moments !== 'undefined' && moments[id] && moments[id].tarot);
  const b = h('div', 'pk-cn');
  if (tm != null && tm !== undefined) { b.append(h('b', null, '☾ ' + tr('tarot_cur', {x: W.tarotName(tm)}))); E.cur.title = tr('tarot_drawer', {x: W.tarotName(tm)}); }
  else if (label) { b.append(h('b', null, label), document.createTextNode(' · ' + tr('kind_' + sc.type) + (sc.type === 'playlist' && L.playlists[sc.ref] ? ' · ' + tr('songs_n', {n: L.playlists[sc.ref].songs.length}) : ''))); E.cur.title = ''; }
  else { b.append(h('b', 'none', tr('none_pick'))); E.cur.title = ''; }
  info.append(b);
  E.cur.append(ic, info);
  if (sc.type === 'playlist' && L.playlists[sc.ref]) {
    const p = L.playlists[sc.ref];
    const eb = h('button', 'btn ghost pk-ce', tr(p.kind === 'custom' ? 'pk_edit_pl' : 'pl_view')); eb.type = 'button';
    eb.onclick = () => openEditor(p.id); E.cur.append(eb);
  }
  E.hint.textContent = tr('pk_click_hint');
}
function section(box, title, extra) {
  const s = h('div', 'pk-sec'); s.append(h('span', null, title)); if (extra) s.append(extra); box.append(s); return s;
}
function renderMain() {
  const box = E.main, q = P.q.trim().toLowerCase(), L = lib(), c = caps();
  const keep = box.scrollTop;
  box.textContent = ''; P.rows = [];
  const link = c.links && P.q.trim().match(LINK);
  if (P.imported.length) {
    const ims = P.imported.map(i => L.songs[i]).filter(Boolean);
    if (ims.length) { section(box, tr('pk_imported')); ims.forEach(s => addRow(box, Object.assign(songRow(s), {imported: true}))); }
  }
  if (link) {
    section(box, tr('pk_link'));
    const url = link[0];
    if (!hasImport()) {
      addRow(box, {key: 'link', kind: 'link', id: url, name: url, sub: tr('pk_link_d')});
      return finishRows(box, keep);
    }
    // 一行：导入歌单 / 导入单曲 · 用于「场景」；导入中 / 出错都在这一行里说
    const lk = P.lk.url === url ? P.lk : LK0(), k = linkKind(url), sn = W.sceneName(scene());
    const r = addRow(box, {key: 'link', kind: 'link', id: url, lk: k, busy: lk.busy,
                           name: tr(k === 'pl' ? 'pk_lk_pl' : k === 'song' ? 'pk_lk_song' : 'pk_lk_any', {s: sn}),
                           sub: lk.busy ? tr('pk_lk_busy') : url});
    r.querySelector('.n').title = url;
    if (lk.err) {
      const e = h('div', 'hint pk-err pk-lk-err'); e.setAttribute('role', 'alert');
      e.append(h('span', null, lk.err));
      if (retryable(lk.code)) { const rb = h('button', 'btn ghost', tr('pt_retry')); rb.type = 'button'; rb.onclick = () => doLink(url); e.append(rb); }
      box.append(e);
    }
    return finishRows(box, keep);
  }
  if (!q) {
    const rc = recent();
    if (rc.length) {
      section(box, tr('pk_recent'));
      rc.forEach(x => addRow(box, x.type === 'song' ? songRow(L.songs[x.ref]) : plRow(L.playlists[x.ref]), 'recent'));
    }
    const pls = plSorted();
    const nb = h('button', 'btn ghost pk-new', tr('pk_new_pl')); nb.type = 'button'; nb.onclick = () => newFromButton();
    section(box, tr('pk_pls'), nb);
    const pl = h('div', 'pk-list'); pl.id = 'pl-list'; box.append(pl);
    pls.forEach(p => addRow(pl, plRow(p)));
    const n = Object.keys(L.songs).length;
    if (!n && !pls.length) box.append(h('div', 'hint pk-empty', tr('pk_empty')));
    else addRow(box, {key: 'all', kind: 'all', name: tr('pk_lib_all', {n}), sub: ''});
    return finishRows(box, keep);
  }
  // 有查询：歌单 · 歌曲库（本地，打字即出）· 网易云（停 --d-doherty 或 Enter 后查）
  const pls = plSorted().filter(p => match(p.name, q));
  const songs = Object.values(L.songs).filter(s => match(s.name + ' ' + (s.artist || ''), q))
    .sort((a, b) => (a.from_playlist ? 1 : 0) - (b.from_playlist ? 1 : 0) || a.name.localeCompare(b.name));
  if (pls.length) { section(box, tr('pk_pls') + ' · ' + pls.length); const pl = h('div', 'pk-list'); pl.id = 'pl-list'; box.append(pl); pls.forEach(p => addRow(pl, plRow(p))); }
  if (songs.length) {
    section(box, tr('pk_lib') + ' · ' + songs.length);
    songs.slice(0, 30).forEach(s => addRow(box, songRow(s)));
    if (songs.length > 30) addRow(box, {key: 'all', kind: 'all', name: tr('pk_more_n', {n: songs.length - 30}), sub: ''});
  }
  if (c.search) {
    const more = h('span', 'pk-ne-k', P.ne.q === P.q.trim() && (P.ne.songs || P.ne.pls) ? '' : tr('pk_ne_more'));
    section(box, W.curPlayer() === 'netease' ? tr('pk_ne') : W.playerName(W.curPlayer()), more);
    const nb = h('div', 'pk-list pk-ne'); box.append(nb);
    if (P.ne.q === P.q.trim()) {
      if (P.ne.loading && P.ne.shown) nb.append(h('div', 'hint pk-load', tr('pk_ne_loading')));
      else if (P.ne.err) {
        const e = h('div', 'hint pk-err'); e.append(document.createTextNode(tr('pk_ne_err') + ' · '));
        const rb = h('button', 'btn ghost', tr('pt_retry')); rb.type = 'button'; rb.onclick = () => searchNe(true); e.append(rb); nb.append(e);
      } else {
        const list = [...(P.ne.songs || []).slice(0, 8).map(it => ({key: 'ne:' + it.id, kind: 'ne-song', id: it.id, name: it.name, dur: it.duration, item: it,
                         sub: [it.sub, it.vip ? 'VIP' : ''].filter(Boolean).join(' · ')})),
                      ...(P.ne.pls || []).slice(0, 4).map(it => ({key: 'nep:' + it.id, kind: 'ne-pl', id: it.id, name: it.name, item: it,
                         sub: [tr('kind_playlist'), it.sub, tr('songs_n', {n: it.count || 0}), tr('pk_sync_hint')].filter(Boolean).join(' · ')}))];
        if (!list.length && (P.ne.songs || P.ne.pls)) nb.append(h('div', 'hint', tr('no_result')));
        const fresh = !P.ne.shownRows;
        list.forEach((d, i) => { const r = addRow(nb, d); if (fresh && lvl() === 'full' && i < 8) r.animate([{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}], {duration: D.base, delay: i * D.stagger, easing: EC.out, fill: 'backwards'}); });
        if (list.length) P.ne.shownRows = true;
      }
    }
  }
  if (!pls.length && !songs.length && !c.search) box.append(h('div', 'hint', tr('pk_no_match')));
  finishRows(box, keep);
}
function finishRows(box, keep) {
  box.scrollTop = keep || 0;
  P.rows = [...E.main.querySelectorAll('.pk-row')];
}
function addRow(box, d, tag) {
  const L = lib(), sc = L.scenes[scene()] || {};
  const r = h('div', 'row pk-row'); r.setAttribute('role', 'option'); r.tabIndex = -1; r.dataset.key = d.key; r.dataset.kind = d.kind;
  if (d.kind === 'pl') r.dataset.pid = d.id;
  if (d.kind === 'song') r.dataset.sid = d.id;
  const inuse = (d.kind === 'song' && sc.type === 'song' && sc.ref === d.id) || (d.kind === 'pl' && sc.type === 'playlist' && sc.ref === d.id);
  if (inuse) r.classList.add('inuse');
  if (P.pv === d.key) r.classList.add('pv');
  const ic = h('span', 'pk-ic');
  ic.innerHTML = d.kind === 'song' ? ICON.song : d.kind === 'pl' ? (d.item.kind === 'custom' ? ICON.list : d.item.kind === 'synced' ? ICON.cloud : ICON.list)
    : d.kind.startsWith('ne') ? ICON.cloud : d.kind === 'link' ? ICON.link : ICON.list;
  ic.setAttribute('aria-hidden', 'true');
  const info = h('div', 'info');
  const n = h('div', 'n');
  if (d.kind === 'song' && d.item.local) {
    const k = h('span', 'kb loc' + (d.item.kind === 'sfx' ? ' sfx' : ''), tr(d.item.kind === 'sfx' ? 'kind_sfx' : 'kind_bgm')); n.append(k);
  }
  const nobg = d.kind === 'song' && L.nobg && L.nobg[d.id];
  if (nobg) { const b = h('span', 'vip', tr('nobg_' + (nobg === 'vip' ? 'vip' : 'other'))); b.title = tr('nobg_tip'); n.append(b); }
  n.append(hl(d.name, P.q.trim()));
  info.append(n); if (d.sub) info.append(h('div', 's', d.sub));
  r.append(ic, info);
  if (d.dur) r.append(h('span', 'dur', fmt(d.dur)));
  if (d.kind === 'all') { r.classList.add('pk-all'); r.append(h('span', 'pk-chev', '›')); }
  const acts = h('div', 'pk-acts');
  if (d.imported) {                               // 刚导入的行：内联 BGM | 音效（默认 BGM）
    const seg = h('div', 'pk-kind pk-act'); seg.setAttribute('role', 'radiogroup'); seg.setAttribute('aria-label', tr('kind_toggle'));
    for (const k of ['bgm', 'sfx']) {
      const b = h('button', (d.item.kind || 'bgm') === k ? 'on' : '', tr(k === 'bgm' ? 'as_bgm' : 'as_sfx')); b.type = 'button';
      b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String((d.item.kind || 'bgm') === k));
      b.onclick = async e => { e.stopPropagation(); await W.api('lib_set_kind', {id: d.id, kind: k}); await W.loadLib(); render(); };
      seg.append(b);
    }
    acts.append(seg);
  }
  if (d.kind === 'link') {
    if (hasImport()) {
      const b = actBtn(tr(d.busy ? 'pk_lk_busy' : 'pk_lk_go'), () => doLink(d.id), 'fill pk-lk-go');
      b.disabled = !!d.busy; if (d.busy) r.setAttribute('aria-busy', 'true');
      acts.append(b);
    } else {
      acts.append(actBtn(tr('use_this'), () => importLinkOld(d.id, 'use'), 'fill'), actBtn(tr('pk_add_lib'), () => importLinkOld(d.id, 'add')));
    }
  } else if (d.kind !== 'all') {
    const pv = h('span', 'pk-pvi', tr('pk_previewing')); acts.append(pv);
    if (inuse) acts.append(h('span', 'tag', tr('in_use')));
    else acts.append(actBtn(tr('use_this'), () => use(d), 'fill use'));
    if ((d.kind === 'song' || d.kind === 'ne-song') && !d.noPlb) {   // 歌单托盘的 ＋（toggle）：没有 PLBasket 时隐藏；不在库里的歌由托盘保存时补进库
      const B = PB();
      const pb = actBtn('＋', e => plbToggle(d, e.currentTarget), 'pk-plb-add');
      pb._sid = d.id; pb._name = d.name; pb.dataset.sid = d.id;
      setPlus(pb, !!(B && safe(() => B.has && B.has(d.id), false)));
      pb.hidden = !B;
      acts.append(pb);
    }
    if (d.kind === 'song' || d.kind === 'pl') { const m = actBtn('⋯', e => openMenu(d, e.currentTarget), 'pk-more'); m.setAttribute('aria-label', tr('pk_more')); m.title = tr('pk_more'); acts.append(m); }
  }
  r.append(acts);
  r.addEventListener('click', e => {
    if (e.target.closest('.pk-act')) return;
    if (d.kind === 'all') { showView('lib'); return; }
    if (e.detail > 1) return;                     // 双击的第二下：交给 dblclick（不暂停刚开始的试听）
    setHl(r, true); preview(d, r);            // 点的那一行就在指针下：不滚动（滚了第二下会落到别的行上）
  });
  r.addEventListener('dblclick', e => { if (e.target.closest('.pk-act') || d.kind === 'all') return; use(d); });
  r._d = d;
  box.append(r);
  return r;
}
function actBtn(label, fn, cls) {
  const b = h('button', 'btn pk-act ' + (cls || 'ghost'), label); b.type = 'button';
  b.onclick = e => { e.stopPropagation(); fn(e); };
  return b;
}
function hl(text, q) {                    // 命中的字加亮（--gwen-hi），不改字重
  const f = document.createDocumentFragment();
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
  if (i < 0) { f.append(text); return f; }
  f.append(text.slice(0, i)); const m = h('mark', null, text.slice(i, i + q.length)); f.append(m, text.slice(i + q.length));
  return f;
}
function setHl(r, noScroll) {
  E.root.querySelectorAll('.pk-row.hl').forEach(x => x.classList.remove('hl'));
  if (r) { r.classList.add('hl'); E.q.setAttribute('aria-activedescendant', ''); if (!noScroll) r.scrollIntoView({block: 'nearest'}); }
}

// ---------- 单击 = 试听，双击 / Enter = 使用 ----------
async function preview(d, r) {
  const id = scene(); if (!id) return;
  let ref = null, label = d.name;
  if (d.kind === 'song' || d.kind === 'ne-song') ref = d.id;
  else if (d.kind === 'pl') { const L = lib(); ref = (d.item.songs || []).find(s => L.songs[s]); if (ref) label = L.songs[ref].name; }
  if (!ref || W.curPlayer() !== 'netease') { E.hint.textContent = tr(ref ? 'pk_no_preview' : 'pk_click_hint'); return; }
  if (P.pv === d.key) {                   // 再点一次正在试听的行 = 停
    P.pv = ''; E.root.querySelectorAll('.pk-row.pv').forEach(x => x.classList.remove('pv'));
    try { await W.api('pause'); } catch (_) {}
    return;
  }
  P.pv = d.key;
  E.root.querySelectorAll('.pk-row.pv').forEach(x => x.classList.remove('pv'));
  if (r) r.classList.add('pv');
  try { await W.api('preview', {scene: id, ref, label}); } catch (e) { W.toast(e.message, true); }
}
async function use(d) {
  closeMenu();
  try {
    if (d.kind === 'song') await W.setScene('song', d.id, d.name);
    else if (d.kind === 'pl') await W.setScene('playlist', d.id, d.name);
    else if (d.kind === 'ne-song') { await W.addSong(d.item, true); await W.setScene('song', d.id, d.name); }
    else if (d.kind === 'ne-pl') await W.startSync('pl_sync', {id: d.id, name: d.name, scene: scene()});
    else if (d.kind === 'link') await (hasImport() ? doLink(d.id) : importLinkOld(d.id, 'use'));
    else if (d.kind === 'all') showView('lib');
  } catch (e) { W.toast(e.message, true); }
}
// 粘贴链接 → window.importLink(url, scene)（流程线）。它不弹 toast：这里给进度（> --d-doherty 才出）/ 成功 / 按 code 的人话错误
const LK_ERR = {empty: 'pk_lk_e_empty', bad_link: 'pk_lk_e_bad_link', wrong_player: 'pk_lk_e_wrong_player', album: 'pk_lk_e_album', sync_busy: 'pk_lk_e_sync_busy'};
const retryable = c => !c || c === 'sync_busy' || !LK_ERR[c];
function linkKind(u) {
  if (/album/i.test(u)) return 'any';
  if (/playlist|spotify:playlist|\/pl\//i.test(u)) return 'pl';
  if (/song|track/i.test(u)) return 'song';
  return 'any';
}
function lkErr(e) {
  const c = e && e.code;
  if (LK_ERR[c]) return tr(LK_ERR[c], {p: W.playerName(W.curPlayer())});
  return (e && e.message) || tr('pk_lk_e_other');
}
function shakeSearch() {
  if (lvl() === 'full') E.q.parentElement.animate([{transform: 'none'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'none'}], {duration: D.shake, easing: 'linear'});
}
async function doLink(url) {
  const id = scene();
  if (!id) return;
  if (!hasImport()) return importLinkOld(url, 'use');
  if (P.lk.busy) return;
  const lk = P.lk = {url, busy: true, err: '', code: ''};
  render();
  const slow = setTimeout(() => { if (P.lk === lk && lk.busy) W.toast(tr('pk_lk_ing')); }, D.doherty);
  try {
    const r = await W.importLink(url, id);
    clearTimeout(slow);
    if (P.lk === lk) P.lk = LK0();
    if (E.q.value.includes(url)) { E.q.value = ''; P.q = ''; }
    if (r && r.type === 'song') W.toast(tr('pk_lk_ok_song', {x: (r.item && r.item.name) || '', s: W.sceneName(r.scene || id)}));
    else W.toast(tr('pk_lk_ok_pl', {s: W.sceneName(id)}));
    try { await Promise.all([W.loadLib(), W.loadMoments ? W.loadMoments() : null]); } catch (_) {}
    if (r && r.type === 'song' && r.item && r.item.id) remember('song', r.item.id);
    render();
  } catch (e) {
    clearTimeout(slow);
    const msg = lkErr(e), code = (e && e.code) || '';
    if (P.lk === lk) P.lk = {url, busy: false, err: msg, code};
    render();
    W.toast(msg, true, retryable(code) ? {label: tr('pt_retry'), run: () => doLink(url)} : null);
    shakeSearch();
  }
}
async function importLinkOld(url, how) {          // 没有 window.importLink 时：原来的 add_link
  const id = scene();
  if (typeof SYNC !== 'undefined' && SYNC && SYNC.active) { W.toast(tr('sync_busy'), true); return; }
  try {
    const r = await W.api('add_link', how === 'use' ? {url, scene: id} : {url});
    E.q.value = ''; P.q = '';
    if (r.type === 'song') {
      await W.loadLib();
      if (how === 'use') await W.setScene('song', r.item.id, r.item.name); else { W.toast(tr('added', {x: r.item.name})); render(); }
    } else if (r.job) { SYNC = {active: true, seq: r.job.seq, name: '', done: 0, total: 0}; W.renderSync(); render(); }
  } catch (e) {
    W.toast(e.message === 'sync_busy' ? tr('sync_busy') : e.message, true);
    shakeSearch();
  }
}

// ---------- 网易云（停 --d-doherty 或 Enter 后查；超过 --d-doherty 才显示"正在问"） ----------
function schedNe() {
  clearTimeout(P.neT);
  const q = P.q.trim();
  if (!q || !caps().search || LINK.test(q)) return;
  P.neT = setTimeout(() => searchNe(), D.doherty);
}
async function searchNe(force) {
  const q = P.q.trim(); clearTimeout(P.neT);
  if (!q || !caps().search) return;
  if (!force && P.ne.q === q && (P.ne.songs || P.ne.loading)) return;
  P.ne = {q, songs: null, pls: null, err: '', loading: true, shown: false};
  clearTimeout(P.loadT); P.loadT = setTimeout(() => { if (P.ne.q === q && P.ne.loading) { P.ne.shown = true; renderSoon(); } }, D.doherty);
  const ne = P.ne;
  try {
    const [songs, pls] = await Promise.all([W.api('search', {q, kind: 'song'}), W.api('search', {q, kind: 'playlist'}).catch(() => [])]);
    if (P.ne !== ne) return;
    Object.assign(ne, {songs: songs || [], pls: pls || [], loading: false});
  } catch (e) {
    if (P.ne !== ne) return;
    Object.assign(ne, {err: e.message || 'error', loading: false});
  }
  renderSoon();
}

// ---------- 键盘 ----------
function onKey(e) {
  const rows = P.view === 'main' ? P.rows : [...E.body.querySelectorAll('.pk-view.on .pk-row')];
  const i = rows.indexOf(document.activeElement === E.q ? E.root.querySelector('.pk-row.hl') : document.activeElement.closest && document.activeElement.closest('.pk-row'));
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    if (!rows.length) return;
    e.preventDefault();
    const j = e.key === 'ArrowDown' ? Math.min(rows.length - 1, i + 1) : i - 1;
    if (j < 0) { setHl(null); E.q.focus(); return; }
    setHl(rows[j]); rows[j].focus({preventScroll: true});
  } else if (e.key === 'Enter') {
    if (e.target.closest && e.target.closest('button, .pk-ed-name')) return;
    e.preventDefault();
    const r = i >= 0 ? rows[i] : null;
    if (r) { use(r._d); return; }
    const q = P.q.trim(), m = caps().links && q.match(LINK);
    if (m) { if (hasImport()) doLink(m[0]); else importLinkOld(m[0], 'use'); }
    else if (q) searchNe(true);
  } else if ((e.key === '+' || e.key === '=') && e.target !== E.q && e.target.closest && e.target.closest('.pk-row')) {
    const b = e.target.closest('.pk-row').querySelector('.pk-plb-add:not([hidden])');   // 行上按 + = 放进 / 拿出托盘
    if (b) { e.preventDefault(); b.click(); }
  } else if (e.key === ' ' && e.target.closest && e.target.closest('.pk-row') && !e.target.closest('button, input')) {   // 行内按钮上的空格 = 按这个按钮
    e.preventDefault(); const r = e.target.closest('.pk-row'); preview(r._d, r);
  } else if (e.target !== E.q && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && e.key !== '/' && !inField(e.target) && !(e.key === ' ' && e.target.closest && e.target.closest('button'))) {
    E.q.focus();                          // 在行上直接打字 = 回到搜索框接着打
  }
}

// ---------- 二级视图：歌曲库全部 / 歌单编辑器（在面板内部右推进入） ----------
function showView(v, instant) {
  if (!E) return;
  const from = P.view; P.view = v;
  const map = {main: E.main, lib: E.libv, edit: E.edit};
  for (const [k, n] of Object.entries(map)) n.classList.toggle('on', k === v);
  if (v === 'lib') renderLibView();
  if (v === 'edit') renderEditor();
  if (v === 'main') { P.edit = null; renderMain(); }
  const n = map[v];
  if (!instant && from !== v && lvl() !== 'off') {
    const dx = v === 'main' ? -24 : 24;
    n.animate(lvl() === 'full' ? [{opacity: 0, transform: `translateX(${dx}px)`}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
              {duration: lvl() === 'full' ? D.slow : D.lite, easing: EC.drawer});
  }
}
function backBar(box, title, extra) {
  const b = h('div', 'pk-back');
  const bb = h('button', 'btn ghost', '‹ ' + tr('pk_back')); bb.type = 'button'; bb.onclick = () => { showView('main'); E.q.focus(); };
  b.append(bb, h('b', null, title)); if (extra) b.append(extra);
  box.append(b);
}
function renderLibView() {
  const box = E.libv, L = lib(), q = P.q.trim().toLowerCase();
  box.textContent = '';
  backBar(box, tr('pk_lib') + ' · ' + Object.keys(L.songs).length);
  const list = h('div', 'results pk-list'); list.id = 'lib-list'; box.append(list);
  const songs = Object.values(L.songs).filter(s => !q || match(s.name + ' ' + (s.artist || ''), q))
    .sort((a, b) => (a.from_playlist ? 1 : 0) - (b.from_playlist ? 1 : 0) || a.name.localeCompare(b.name));
  if (!Object.keys(L.songs).length) list.append(h('div', 'hint', tr('pk_empty')));
  songs.slice(0, 600).forEach(s => {
    const r = addRow(list, songRow(s));
    const cb = h('input', 'pk-act'); cb.type = 'checkbox'; cb.checked = sel.has(s.id); cb.setAttribute('aria-label', s.name);
    cb.onclick = ev => { ev.stopPropagation(); cb.checked ? sel.add(s.id) : sel.delete(s.id); renderSelbar(); };
    r.prepend(cb);
  });
  const bar = h('div', 'selbar'); bar.id = 'selbar'; box.append(bar);
  renderSelbar();
}
function renderSelbar() {
  const bar = $('#selbar'); if (!bar) return;
  for (const id of [...sel]) if (!lib().songs[id]) sel.delete(id);
  bar.classList.toggle('on', sel.size > 0); bar.textContent = '';
  if (!sel.size) return;
  bar.append(h('span', 'n', tr('selected_n', {n: sel.size})));
  const mk = h('button', 'btn fill', tr('create_from_sel')); mk.type = 'button'; mk.style.setProperty('--c', 'var(--dc,#E8C77A)');
  mk.onclick = () => newPlaylist([...sel]);
  const dd = h('select', 'field'); const o = h('option', null, tr('add_to_pl')); o.value = ''; dd.append(o);
  Object.values(lib().playlists).filter(p => p.kind === 'custom').forEach(p => { const x = h('option', null, p.name); x.value = p.id; dd.append(x); });
  dd.onchange = async () => { if (!dd.value) return; await W.api('pl_add', {id: dd.value, songs: [...sel]}); W.toast(tr('pl_saved')); sel.clear(); await W.loadLib(); render(); W.loadMoments(); };
  const del = h('button', 'btn ghost', tr('delete')); del.type = 'button'; del.onclick = () => W.removeSel();
  const clr = h('button', 'btn ghost', tr('clear_sel')); clr.type = 'button'; clr.onclick = () => { sel.clear(); render(); };
  bar.append(mk, dd, del, clr);
}
// "新建歌单"：有托盘 = 打开托盘（PLBasket.open，边搜边收）；没有 = 原来的建空歌单进编辑器
function newFromButton() {
  const B = PB();
  if (B && P.trayMounted && typeof B.open === 'function') {
    try { B.open(); } catch (e) { console.error(e); }
    setTray(true, true); trayRefresh(); E.tray.scrollIntoView({block: 'nearest'});
    return;
  }
  newPlaylist();
}
// 歌单编辑器：改名 / 排序 / 移出，每一步自动保存（移出可撤销）；非自建歌单只读
async function newPlaylist(songs) {
  try {
    const p = await W.api('pl_create', {name: tr('pk_new_pl_name'), songs: Array.isArray(songs) ? songs : []});
    sel.clear(); await W.loadLib(); openEditor(p.id, true); W.loadMoments();
  } catch (e) { W.toast(e.message, true); }
}
function openEditor(pid, focusName) {
  P.edit = pid; showView('edit');
  if (focusName) { const i = E.edit.querySelector('.pk-ed-name'); if (i) { i.focus(); i.select(); } }
}
let saveSeq = 0;
async function savePl(patch, quiet) {
  const p = lib().playlists[P.edit]; if (!p) return;
  const seq = ++saveSeq;
  try {
    await W.api('pl_update', Object.assign({id: p.id, name: null, songs: null}, patch));
    await W.loadLib();
    if (seq === saveSeq && !quiet) { const s = E.edit.querySelector('.pk-saved'); if (s) { s.textContent = tr('pk_saved'); if (lvl() !== 'off') s.animate([{opacity: 0}, {opacity: 1}], {duration: D.fast, easing: EC.out}); } }
    W.loadMoments();
  } catch (e) { W.toast(e.message, true); }
}
function renderEditor() {
  const box = E.edit, L = lib(), p = L.playlists[P.edit];
  if (!p) { box.textContent = ''; return; }
  const editable = p.kind === 'custom';
  const keepName = box.querySelector('.pk-ed-name');
  const hadFocus = keepName && document.activeElement === keepName;
  box.textContent = '';
  const saved = h('span', 'pk-saved'); saved.setAttribute('role', 'status');
  backBar(box, editable ? tr('pk_edit_pl') : tr('pl_view'), saved);
  if (editable) {
    const ni = h('input', 'field pk-ed-name'); ni.value = p.name; ni.placeholder = tr('pl_name_ph'); ni.setAttribute('aria-label', tr('pl_name_ph'));
    let tmo = 0;
    const commit = () => { clearTimeout(tmo); const v = ni.value.trim(); if (v && v !== lib().playlists[p.id].name) savePl({name: v}); };
    ni.addEventListener('input', () => { clearTimeout(tmo); tmo = setTimeout(commit, D.hold); });
    ni.addEventListener('change', commit);
    ni.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); commit(); ni.blur(); } });
    box.append(ni);
    if (hadFocus) MO.wait(0).then(() => ni.focus());
  } else box.append(h('div', 'pk-ed-title', p.name));
  const list = h('div', 'results pk-list'); box.append(list);
  if (!p.songs.length) list.append(h('div', 'hint', tr('empty_pl')));
  p.songs.forEach((sid, i) => {
    const s = L.songs[sid] || {id: sid, name: sid};
    const r = addRow(list, Object.assign(songRow(s), {noPlb: true}));
    r.prepend(h('span', 'pk-no', String(i + 1)));
    if (editable) {
      const acts = r.querySelector('.pk-acts');
      const mv = (j, lab, sym) => { const b = actBtn(sym, () => { const a = [...lib().playlists[p.id].songs]; [a[i], a[j]] = [a[j], a[i]]; lib().playlists[p.id].songs = a; renderEditor(); savePl({songs: a}); }); b.setAttribute('aria-label', tr(lab)); b.title = tr(lab); b.disabled = j < 0 || j >= p.songs.length; return b; };
      const rm = actBtn('✕', () => {
        const before = [...lib().playlists[p.id].songs], a = before.filter((_, k) => k !== i);
        lib().playlists[p.id].songs = a; renderEditor(); savePl({songs: a}, true);
        W.toast(tr('pk_removed', {x: s.name}), false, {label: tr('undo'), run: () => { if (lib().playlists[p.id]) { lib().playlists[p.id].songs = before; renderEditor(); savePl({songs: before}); } }});
      });
      rm.setAttribute('aria-label', tr('remove_from_pl')); rm.title = tr('remove_from_pl');
      acts.append(mv(i - 1, 'pk_up', '↑'), mv(i + 1, 'pk_down', '↓'), rm);
    }
  });
}

// ---------- ⋯ 更多 ----------
function closeMenu() { if (P.menu) { P.menu.remove(); P.menu = null; } }
function openMenu(d, btn) {
  closeMenu();
  const m = h('div', 'pk-menu'); m.setAttribute('role', 'menu');
  const item = (label, fn, danger) => { const b = h('button', danger ? 'danger' : '', label); b.type = 'button'; b.setAttribute('role', 'menuitem'); b.onclick = e => { e.stopPropagation(); closeMenu(); fn(); }; m.append(b); return b; };
  const L = lib();
  if (d.kind === 'song') {
    Object.values(L.playlists).filter(p => p.kind === 'custom').forEach(p => item(tr('pk_add_to', {x: p.name}), async () => { await W.api('pl_add', {id: p.id, songs: [d.id]}); W.toast(tr('pl_saved')); await W.loadLib(); render(); }));
    if (d.item.local) item(tr(d.item.kind === 'sfx' ? 'pk_as_bgm' : 'pk_as_sfx'), async () => { await W.api('lib_set_kind', {id: d.id, kind: d.item.kind === 'sfx' ? 'bgm' : 'sfx'}); await W.loadLib(); render(); });
    item(tr('delete'), () => { sel.clear(); sel.add(d.id); W.removeSel(); }, true);
  } else if (d.kind === 'pl') {
    const p = d.item;
    item(tr(p.kind === 'custom' ? 'pk_edit_pl' : 'pl_view'), () => openEditor(p.id));
    if (p.kind !== 'custom') item(tr('refresh'), () => W.refreshPl(p.id));
    if (p.kind !== 'preset') item(tr('delete'), () => W.delPl(p), true);
  }
  E.root.append(m);
  const rb = btn.getBoundingClientRect(), rr = E.root.getBoundingClientRect();
  m.style.right = Math.max(8, rr.right - rb.right) + 'px';
  m.style.top = Math.min(rr.height - m.offsetHeight - 8, rb.bottom - rr.top + 4) + 'px';
  P.menu = m;
  const f = m.querySelector('button'); if (f) f.focus();
  m.addEventListener('keydown', e => {
    const bs = [...m.querySelectorAll('button')], k = bs.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); bs[(k + 1) % bs.length].focus(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); bs[(k - 1 + bs.length) % bs.length].focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenu(); btn.focus(); }
  });
}

function status(msg) { if (E) E.st.textContent = msg || ''; }
function imported(ids) { P.imported = [...new Set([...ids, ...P.imported])]; if (P.view !== 'main') showView('main', true); }

const css = document.createElement('style'); css.id = 'picker-css';
css.textContent = `
#pick{gap:0;position:relative}
.pk-hd{display:flex;align-items:center;gap:10px;margin-bottom:14px}
.pk-dia{width:10px;height:10px;border-radius:3px;transform:rotate(45deg);background:var(--dc,var(--gold));flex:none}
.pk-for{flex:1;min-width:0;font-size:22px;font-weight:700;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pk-for span{color:var(--dc,var(--gold))}
.pk-x{flex:none;padding:6px 10px}
.pk-cur{display:flex;align-items:center;gap:12px;padding:10px 12px;margin-bottom:12px;border-radius:var(--r-md);background:var(--surface-1);
  outline:1.5px dashed var(--gwen);outline-offset:-4px}
.pk-cur .pk-ic{width:32px;height:32px}
.pk-ci{flex:1;min-width:0}
.pk-ci small{display:block;font-size:11px;color:var(--muted)}
.pk-cn{font-size:13px;color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pk-cn b{color:var(--text);font-weight:600}.pk-cn b.none{color:var(--muted);font-weight:400}
.pk-ce{flex:none;padding:6px 10px}
.pk-search{position:relative;display:flex;align-items:center}
.pk-search .field{width:100%;padding:11px 40px 11px 38px;font-size:14px;-webkit-appearance:none;appearance:none}
.pk-search .field::-webkit-search-cancel-button{-webkit-appearance:none}
.pk-sic{position:absolute;left:12px;width:16px;height:16px;pointer-events:none}
.pk-sic svg,.pk-ic svg{width:100%;height:100%;fill:none;stroke:currentColor;stroke-width:1.4;stroke-linecap:round;stroke-linejoin:round}
.pk-sic{color:var(--muted)}
.pk-kbd{position:absolute;right:10px;font:11px/1 var(--mono);color:var(--muted);border:1px solid var(--line-strong);border-radius:4px;padding:3px 6px;pointer-events:none}
.pk-hint{font-size:11.5px;color:var(--muted);margin:6px 2px 8px}
.pk-body{position:relative;flex:1;min-height:0;display:flex}
.pk-view{display:none;flex:1;min-width:0;min-height:0;overflow-y:auto;margin:0 -8px;padding:0 8px 8px;scrollbar-gutter:stable}
.pk-view.on{display:flex;flex-direction:column}
.pk-sec{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:12px;color:var(--muted);margin:12px 2px 4px}
:lang(zh) .pk-sec{letter-spacing:.08em}
.pk-sec .btn{padding:3px 8px;font-size:12px}
.pk-ne-k{font-size:11px;color:var(--muted)}   /* qa-1 #9 */
.pk-list{display:flex;flex-direction:column}
.pk-row{animation:none;gap:10px;padding:7px 8px;position:relative;outline:none}
.pk-new{min-height:24px}   /* qa-1 #14：英文下 23px */
.pk-row:focus-visible,.pk-row.hl{background:color-mix(in srgb,var(--dc,var(--gold)) 12%,transparent);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--gwen-hi) 45%,transparent)}
.pk-row.inuse{outline:1.5px dashed var(--gwen);outline-offset:-3px}
.pk-ic{flex:none;width:34px;height:34px;padding:9px;border-radius:var(--r-sm);background:var(--surface-2);color:var(--text-2)}
.pk-row .n mark{background:none;color:var(--gwen-hi)}
.pk-row .dur{flex:none;font:12px var(--mono);color:var(--muted);font-variant-numeric:tabular-nums}
.pk-acts{flex:none;display:flex;align-items:center;gap:4px}
.pk-acts .btn{padding:5px 10px;font-size:12px}
.pk-acts .btn.ghost{padding:5px 8px}
.pk-acts .use{opacity:0;transition:opacity var(--d-fast) var(--ease-out)}
.pk-row:hover .use,.pk-row.hl .use,.pk-row:focus-visible .use,.pk-row:focus-within .use{opacity:1}
.pk-more{opacity:.0;transition:opacity var(--d-fast) var(--ease-out)}
.pk-row:hover .pk-more,.pk-row.hl .pk-more,.pk-row:focus-within .pk-more{opacity:1}
/* 托盘的 ＋：一枚 28px 纽扣。平时淡显 .45（空状态文案"点歌旁边的 ＋"要指得到），悬停 / 选中 / 托盘露出时全亮；
   放进去 = 实心纽扣 + ✓（不只靠颜色），aria-pressed=true */
.pk-acts .pk-plb-add{flex:none;width:28px;min-width:28px;height:28px;padding:0;border-radius:50%;border:1px solid var(--line-strong);background:none;
  color:var(--text-2);font:500 15px/1 var(--sans);letter-spacing:0;box-shadow:none;opacity:.45;
  transition:opacity var(--d-fast) var(--ease-out),background-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.pk-row:hover .pk-plb-add,.pk-row.hl .pk-plb-add,.pk-row:focus-within .pk-plb-add,.drawer.plb-on .pk-plb-add,.pk-acts .pk-plb-add.on{opacity:1}
.pk-acts .pk-plb-add:hover{color:var(--text);border-color:var(--silver-lo);background:var(--surface-2);box-shadow:none}
.pk-acts .pk-plb-add.on{background:var(--surface-3);color:var(--text);border-color:var(--silver-lo);box-shadow:inset 0 0 0 1px var(--line-strong)}
.pk-acts .pk-plb-add:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px;opacity:1}
.pk-plb-add[hidden]{display:none}
html[data-motion=off] .pk-acts .pk-plb-add{transition:none}
.pk-lk-err{display:flex;align-items:center;gap:8px;margin:2px 8px 0 52px;color:var(--danger);font-size:12px}
.pk-lk-err .btn{padding:2px 8px;min-height:24px;font-size:12px}
.pk-row[aria-busy=true] .s{color:var(--text-2)}
.pk-pvi{display:none;font-size:11px;color:var(--gwen-hi)}
.pk-row.pv .pk-pvi{display:inline}
.pk-row.pv .pk-ic{color:var(--gwen-hi);box-shadow:inset 0 0 0 1px var(--gwen)}
.pk-all .info .n{color:var(--text-2)}.pk-chev{color:var(--muted);font-size:16px}
.pk-no{flex:none;width:20px;text-align:right;font:12px var(--mono);color:var(--muted)}
.pk-kind{display:flex;border:1px solid var(--line-strong);border-radius:var(--r-sm);overflow:hidden}
.pk-kind button{padding:3px 8px;font-size:11.5px;color:var(--muted)}
.pk-kind button.on{background:var(--surface-2);color:var(--text);box-shadow:inset 0 -2px 0 var(--gwen-hi)}
.pk-back{display:flex;align-items:center;gap:10px;margin:4px 0 8px}
.pk-back .btn{padding:5px 8px}.pk-back b{flex:1;font-size:14px}
.pk-saved{font-size:11.5px;color:var(--muted)}
.pk-ed-name{flex:none;margin-bottom:8px}
.pk-ed-title{font-size:16px;font-weight:600;margin:0 2px 8px}
#pk-lib .pk-row input[type=checkbox]{flex:none}
.pk-empty{padding:18px 4px}
.pk-err .btn{padding:2px 6px}
.pk-foot{display:flex;align-items:center;gap:10px;padding-top:10px;margin-top:6px;border-top:1px solid var(--line);font-size:12px;color:var(--muted);flex-wrap:wrap}
.pk-imp{padding:5px 8px;font-size:12.5px;color:var(--text-2)}
.pk-dh{flex:1;min-width:0;text-align:right}
.pk-st:empty{display:none}
.pk-drop{position:absolute;inset:8px;z-index:5;display:flex;align-items:center;justify-content:center;pointer-events:none;opacity:0;
  border:2px dashed var(--gwen-hi);border-radius:var(--r-lg);background:color-mix(in srgb,var(--bg-deep) 70%,transparent);font-size:15px;color:var(--text);
  transition:opacity var(--d-fast) var(--ease-out)}
.pk-drop.on{opacity:1}
.pk-menu{position:absolute;z-index:6;min-width:180px;max-width:280px;padding:4px;border-radius:var(--r-md);background:var(--surface-3);border:1px solid var(--line-strong);
  box-shadow:0 12px 30px -12px var(--bg-deep);display:flex;flex-direction:column}
.pk-menu button{text-align:left;padding:8px 10px;font-size:13px;border-radius:var(--r-sm);color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pk-menu button:hover,.pk-menu button:focus-visible{background:var(--surface-2);color:var(--text);outline:none}
.pk-menu button.danger{color:var(--danger)}
#pick .selbar{flex:none}
#pick #syncbar{margin:0 0 6px}
@container (max-width:1000px){.pk-dh{display:none}}
`;
document.head.append(css);
document.addEventListener('i18n:applied', () => { if (P.open) { applyPlayer(); render(); } });
// 切屏即关（同管理模式）：面板留在配乐屏上开着，会让组排页 / 针织成就页的横划全部失效（nav.js 把 .drawer.open 当成浮层）
document.addEventListener('nav:change', () => { if (P.open) W.closeDrawer(); });
// plbasket.js 晚于本文件加载时发 plb:ready；托盘内容变了可以发 plb:change（没发也行：#plb-host 上有 MutationObserver）
W.addEventListener('plb:ready', () => { if (P.open) mountBasket(scene()); else if (E) trayRefresh(); });
W.addEventListener('plb:change', () => { if (E) trayQueue(); });
document.addEventListener('i18n:applied', () => { if (E) { trayErrLine(); trayRefresh(); } });

W.PICK = {open, close, render, applyPlayer, remember, status, imported, mountBasket, trayRefresh, isOpen: () => P.open, _P: P, LINK};
}
