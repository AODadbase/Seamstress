// Seamstress · 歌单托盘（CONTRACT §3 ui/plbasket.js）。
// 问题：“新建歌单”打开的编辑器里加不了歌。做法：选歌面板（picker.js）每首歌行尾一个 ＋，把歌放进面板底部的托盘；托盘自动起名，
// “保存并用于这个场景”一次建好歌单并套用到当前场景。
// 托盘是独立模块：只认 mount 时给的宿主元素（picker.js 的 #plb-slot），自己带样式；行里的 ＋ 由 picker.js 画，调 add()。
//   window.PLBasket = {mount(el, {scene}), add(song), remove(id), toggle(song), has(id), clear(), count(), open()}（window.PLB 是别名）
//   window.importLink(url, scene) → Promise：粘贴的网易云 / Spotify 链接导入并套用到场景（文件末尾有完整说明）
//   song = {id, name, artist, dur}
// 依赖 index.html 的全局（调用时才读）：api、t、el、LIB、target、sceneName、fmt、loadLib、loadMoments、renderDrawer、stitch、toast、MO；PICK（picker.js）。
(function () {
'use strict';
const KEY = 'plb_v1';
const S = {items: [], scene: null, name: '', named: false, open: false, forced: false, host: null, busy: false, err: '', seq: 0};
try { const o = JSON.parse(sessionStorage.getItem(KEY) || 'null'); if (o && Array.isArray(o.items)) Object.assign(S, {items: o.items, name: o.name || '', named: !!o.named}); } catch (e) {}
const persist = () => { try { sessionStorage.setItem(KEY, JSON.stringify({items: S.items, name: S.name, named: S.named})); } catch (e) {} };
const lib = () => (typeof LIB !== 'undefined' && LIB) || {songs: {}, playlists: {}, scenes: {}};
const lvl = () => (window.MO && MO.level) ? MO.level() : 'full';
const mmss = s => (typeof fmt === 'function' ? fmt(s) : (s ? Math.floor(s / 60) + ':' + String(Math.round(s % 60)).padStart(2, '0') : ''));
const scName = id => (id && typeof sceneName === 'function' ? sceneName(id) : '');
let D = null;            // 托盘 DOM

function clean(s) {
  return {id: String(s.id), name: String(s.name || s.id), artist: String(s.artist || ''), dur: Math.max(0, Math.round(+s.dur || +s.duration || 0))};
}
function has(id) { return S.items.some(x => x.id === String(id)); }
function add(song) {
  const s = clean(song); if (has(s.id)) return false;
  S.items.push(s); S.err = ''; persist(); changed('add', s); fly(); return true;
}
function remove(id) {
  const i = S.items.findIndex(x => x.id === String(id)); if (i < 0) return false;
  S.items.splice(i, 1); persist(); changed('remove'); return true;
}
function toggle(song) { return has(song.id) ? (remove(song.id), false) : (add(song), true); }
function clear(quiet) {
  const was = S.items.slice(), nm = S.name, named = S.named;
  S.items = []; S.named = false; S.name = ''; S.err = ''; S.forced = false; S.open = false; persist(); changed('clear');
  suggest();
  if (!quiet && was.length && typeof toast === 'function')
    toast(t('plx_cleared', {n: was.length}), false, {label: t('undo'), run: () => { S.items = was; S.name = nm; S.named = named; persist(); changed('add'); }});
}
function count() { return S.items.length; }
// 2.2 fix（QA-2 F4）：选歌面板的“新建歌单”= 打开托盘（起好名字、空状态给“去歌曲库 / 去搜索”），不再先建一个空歌单
function open() {
  S.forced = true; S.open = true; suggest(); paint();
  if (D) setTimeout(() => { (S.items.length ? D.name : D.go1).focus(); }, 0);
}

// ---------- 自动起名：pl_suggest_name {scene} → "<场景名>歌单"（重名加序号）；接口没有时本地算一样的 ----------
function localName(scene) {
  const base = scene ? t('plx_auto', {x: scName(scene)}) : t('plx_auto_none');
  const taken = new Set(Object.values(lib().playlists || {}).map(p => p.name));
  if (!taken.has(base)) return base;
  for (let n = 2; n < 100; n++) if (!taken.has(base + ' ' + n)) return base + ' ' + n;
  return base;
}
async function suggest() {
  if (S.named) return;
  const sc = S.scene, my = ++S.seq;
  S.name = localName(sc); paintName();
  if (!sc) return;
  try {
    // 2.2 fix（QA-1 #3 / REVIEW-1 S9）：base = 按界面语言算好的名字（en："Dragon mix"），后端只负责重名加序号
    const r = await api('pl_suggest_name', {scene: sc, base: t('plx_auto', {x: scName(sc)})});
    const n = typeof r === 'string' ? r : r && r.name;
    if (n && my === S.seq && !S.named) { S.name = n; paintName(); }
  } catch (e) {
    // 后端没有这个接口 / 出错：用本地名。2.2 fix（QA-2 F2）：刚启动时歌曲库可能还没读回来（openDrawer 里的 loadLib 还在路上），
    // 本地去重用的是空列表 → 等歌曲库读完再算一次
    try { if (typeof loadLib === 'function') await loadLib(); } catch (e2) {}
    if (my === S.seq && !S.named) { S.name = localName(sc); paintName(); }
  }
}

// ---------- 保存：缺的歌先进歌曲库，再建歌单并套用到场景 ----------
async function save() {
  if (S.busy || !S.items.length) return;
  const scene = S.scene;
  let name = (D && D.name.value.trim()) || S.name || localName(scene);
  // QA-2 F2：没手改过的自动名和现有歌单重名（起名时歌曲库还没读到）→ 按现在的歌曲库重新加序号
  if (!S.named && Object.values(lib().playlists || {}).some(p => p.name === name)) name = localName(scene);
  S.busy = true; S.err = ''; paint();
  try {
    const L = lib();
    // 契约里 pl_add 可带 items 自动补进歌曲库；这里用已有的 lib_add_song 逐首补，新旧后端都能用
    for (const s of S.items) if (!(L.songs || {})[s.id]) await api('lib_add_song', {id: s.id, name: s.name, artist: s.artist, dur: s.dur});
    const p = await api('pl_create', {name, songs: S.items.map(s => s.id), ...(scene ? {scene} : {})});
    if (scene && p && p.id) {
      await loadLib();
      const cur = (lib().scenes || {})[scene] || {};
      if (!(cur.type === 'playlist' && cur.ref === p.id)) await api('scene_set', {scene, type: 'playlist', ref: p.id});   // 后端还不认 pl_create.scene 时补一次
    }
    const n = S.items.length;
    S.busy = false; S.items = []; S.named = false; S.name = ''; S.open = false; S.forced = false; persist();
    changed('saved');
    await Promise.all([loadMoments(), loadLib()]);
    if (typeof renderDrawer === 'function') renderDrawer();
    suggest();
    const card = scene && document.getElementById('card-' + scene);
    if (card && typeof stitch === 'function') stitch(card);
    toast(scene ? t('plx_saved', {x: (p && p.name) || name, s: scName(scene), n}) : t('plx_saved_only', {x: (p && p.name) || name, n}));
  } catch (e) {
    S.busy = false; S.err = t('plx_err', {x: (e && e.message) || '?'}); paint();
  }
}

// 放进托盘的反馈：托盘的数字弹一下（纽扣式小元素，--d-pop）。不飞线：高频操作只给就地反馈
function fly() {
  if (lvl() !== 'full' || !D || !D.n.animate) return;
  D.n.animate([{transform: 'scale(1)'}, {transform: 'scale(1.18)', offset: .45}, {transform: 'scale(1)'}],
    {duration: (MO.D && MO.D.pop) || 260, easing: (MO.EC && MO.EC.pop) || 'ease-out'});
}

// ---------- 托盘 DOM ----------
function svg(html, cls) { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 20 20'); s.setAttribute('aria-hidden', 'true'); if (cls) s.setAttribute('class', cls); s.innerHTML = html; return s; }
function build(host) {
  host.innerHTML = '';
  const root = el('section', 'plb'); root.setAttribute('aria-label', t('plx_tray'));
  const bar = el('div', 'plb-bar');
  const head = el('button', 'plb-head'); head.type = 'button';
  // 线轴：托盘里缠着还没缝成歌单的歌
  const spool = svg('<rect x="4" y="2.5" width="12" height="2.5" rx="1"/><rect x="4" y="15" width="12" height="2.5" rx="1"/><path class="th" d="M6 7h8M6 9.5h8M6 12h8"/>', 'plb-spool');
  const tt = el('span', 'plb-t'); const ttl = el('b', null, ''); const sub = el('small', null, '');
  const pre = document.createTextNode(''), n = el('span', 'plb-n', '0'), post = document.createTextNode('');
  ttl.append(pre, n, post);
  tt.append(ttl, sub);
  const chev = el('i', 'plb-chev');
  head.append(spool, tt, chev);
  head.onclick = () => {
    const was = S.open;
    S.open = !S.open; if (!S.open && !S.items.length) S.forced = false;
    if (was && !S.open) leave(() => paint()); else paint();
  };
  const go = el('button', 'btn fill plb-go', ''); go.type = 'button'; go.onclick = save;
  bar.append(head, go);
  const body = el('div', 'plb-body');
  const nameRow = el('label', 'plb-nm'); const nl = el('span', null, t('plx_name'));
  const name = el('input', 'field'); name.maxLength = 40; name.spellcheck = false;
  name.oninput = () => { S.name = name.value; S.named = !!name.value.trim(); persist(); };
  name.onkeydown = e => { if (e.key === 'Enter') save(); };
  nameRow.append(nl, name);
  const list = el('ol', 'plb-list');
  const empty = el('div', 'plb-empty');
  const ep = el('p', null, t('plx_empty')); const ea = el('div', 'plb-ea');
  // 去挑歌：托盘收成一条，让出列表（S.forced 保持，空托盘也留着那一条）
  // 选歌面板（picker.js）：歌曲库 = 面板里的"全部歌曲"二级视图；搜索 = 面板顶上的搜索框
  const goPane = p => () => {
    S.open = false; paint();
    const P = window.PICK;
    if (p === 'lib' && P && P.showView) P.showView('lib');
    else { if (P && P.showView) P.showView('main'); const q = document.getElementById('q'); if (q) q.focus(); }
  };
  const go1 = el('button', 'btn', t('plx_go_lib')); go1.type = 'button'; go1.onclick = goPane('lib');
  const go2 = el('button', 'btn ghost', t('plx_go_search')); go2.type = 'button'; go2.onclick = goPane('search');
  ea.append(go1, go2); empty.append(ep, ea);
  const err = el('div', 'plb-err'); err.setAttribute('role', 'alert');
  const ft = el('div', 'plb-ft'); const clr = el('button', 'btn ghost', t('plx_clear')); clr.type = 'button'; clr.onclick = () => clear();
  ft.append(clr);
  body.append(nameRow, list, empty, err, ft);
  root.append(bar, body);
  host.append(root);
  D = {host, root, head, bar, n, pre, post, sub, go, body, name, list, empty, err, ft, go1};
  // 面板大小变了（窗口缩放、DPR、列表重画）→ 重新算托盘能占多高
  if (window.ResizeObserver) { const ro = new ResizeObserver(fitSoon); const dr = host.closest('.drawer'); ro.observe(dr || host); }
}
// ---------- 展开 / 收起的过渡（R2-S2）：和设置页换面板一样——opacity + 6px 上移（--d-base / --ease-out）；
// lite 只淡入淡出（--d-lite，无位移）；off 瞬时。高度本身不做动画（托盘走文档流，列表让位一帧到位，不抖）
function swap(node, out) {
  const L = lvl(); if (L === 'off' || !node || !node.animate) return null;
  const Dm = (window.MO && MO.D) || {}, EC = (window.MO && MO.EC) || {};
  const kf = L === 'full' ? [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}];
  return node.animate(out ? kf.slice().reverse() : kf,
    {duration: L === 'full' ? (out ? (Dm.fast || 160) : (Dm.base || 220)) : (Dm.lite || 150), easing: (out ? EC.in : EC.out) || 'ease-out'});
}
let leaving = null;
function leave(done) {
  const a = D && D.host.dataset.state === 'open' ? swap(D.body, true) : null;
  if (!a) { done(); return; }
  leaving = a;
  a.onfinish = a.oncancel = () => { if (leaving === a) leaving = null; done(); };
}

// ---------- 托盘高度按可用空间算（R2-S2 / QA-2 G4）：960x640、1280x720@1.25 下展开托盘不能把选歌列表挤没、也不能越出面板 ----------
// 列表（.pk-body）至少留 3 行；托盘 body 的 max-height = 面板里剩下的高度。还不够 → 面板加 plb-tight（收起"现在用的"卡片和提示行）再算一次
const LIST_ROWS = 3;
function fit() {
  if (!D) return;
  const host = D.host, dr = host.closest('.drawer');
  if (!host.classList.contains('pk-plb') || !dr) { D.body.style.removeProperty('--plb-max'); return; }
  const pick = host.parentElement, body = pick && pick.querySelector('.pk-body');
  if (!body) return;
  const st = host.dataset.state;
  dr.style.setProperty('--plb-list-min', listMin(pick) + 'px');
  if (st !== 'open') { dr.classList.remove('plb-tight'); D.body.style.removeProperty('max-height'); return; }
  const calc = () => {
    const ps = getComputedStyle(pick);
    const bottom = Math.min(pick.getBoundingClientRect().bottom - parseFloat(ps.paddingBottom || 0),
                            dr.getBoundingClientRect().bottom - parseFloat(ps.paddingBottom || 0));
    const br = body.getBoundingClientRect(), hr = host.getBoundingClientRect();
    const between = hr.top - br.bottom;                       // .pk-foot（含外边距）+ 托盘的 margin-top
    const bar = D.bar.offsetHeight + 2;                       // 托盘头 + 上下边框
    return Math.floor(bottom - br.top - listMin(pick) - between - bar);
  };
  dr.classList.remove('plb-tight');
  let room = calc();
  if (room < 132) { dr.classList.add('plb-tight'); room = calc(); }
  D.body.style.maxHeight = Math.max(72, Math.min(room, 320)) + 'px';
}
function listMin(pick) {
  const row = pick.querySelector('.pk-view.on .pk-row');
  const h = row ? row.getBoundingClientRect().height : 0;
  return Math.ceil((h > 20 && h < 90 ? h : 48) * LIST_ROWS);
}
let fitRaf = 0;
const fitSoon = () => { cancelAnimationFrame(fitRaf); fitRaf = requestAnimationFrame(fit); };
window.addEventListener('resize', fitSoon);

function paintName() { if (D && document.activeElement !== D.name) D.name.value = S.name; }
function paint() {
  if (!D) return;
  const c = S.items.length;
  const vis = c > 0 || S.forced;
  const prev = D.host.dataset.state, next = !vis ? 'hidden' : S.open ? 'open' : 'peek';
  D.host.dataset.state = next;
  const dr = D.host.closest('.drawer'); if (dr) dr.classList.toggle('plb-on', vis);
  D.host.inert = !vis; D.host.setAttribute('aria-hidden', String(!vis));
  const parts = t('plx_tray_n', {n: '\u0000'}).split('\u0000');      // 数字单独一个 span（放进一首时它弹一下）
  D.pre.textContent = parts[0]; D.n.textContent = String(c); D.post.textContent = parts[1] || '';
  const total = S.items.reduce((a, s) => a + (s.dur || 0), 0);
  D.sub.textContent = c ? (total ? t('plx_total', {x: mmss(total)}) : '') : t('plx_hint');
  D.head.setAttribute('aria-expanded', String(S.open));
  D.head.title = t(S.open ? 'plx_collapse' : 'plx_expand');
  D.go.textContent = S.scene ? t('plx_save_use', {x: scName(S.scene)}) : t('plx_save');
  D.go.disabled = !c || S.busy; D.go.toggleAttribute('aria-busy', S.busy); D.go.classList.toggle('fx-busy', S.busy);
  D.go.title = c ? '' : t('plx_empty');
  paintName();
  D.empty.hidden = c > 0; D.list.hidden = !c; D.ft.hidden = !c;
  D.err.textContent = S.err; D.err.hidden = !S.err;
  const old = new Map([...D.list.children].map(li => [li.dataset.id, li]));
  const keep = new Set(S.items.map(s => s.id));
  old.forEach((li, id) => { if (!keep.has(id)) li.remove(); });
  S.items.forEach((s, i) => {
    let li = old.get(s.id);
    if (!li) {
      li = el('li', 'plb-row'); li.dataset.id = s.id;
      const info = el('div', 'plb-i'); info.append(el('b', null, s.name), el('small', null, s.artist));
      info.title = s.name + (s.artist ? ' — ' + s.artist : '');
      const du = el('span', 'plb-d', s.dur ? mmss(s.dur) : '');
      const rm = el('button', 'plb-rm'); rm.type = 'button'; rm.setAttribute('aria-label', t('plx_remove') + ' · ' + s.name); rm.title = t('plx_remove');
      rm.append(svg('<path d="M6 6l8 8M14 6l-8 8"/>'));
      rm.onclick = () => { const nx = li.nextElementSibling || li.previousElementSibling; remove(s.id); const f = nx && nx.querySelector('.plb-rm'); (f || D.name).focus(); };
      li.append(el('span', 'plb-k', ''), info, du, rm);
      if (S.open && lvl() !== 'off' && li.animate)
        li.animate(lvl() === 'full' ? [{opacity: 0, transform: 'translateY(-4px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
          {duration: (MO.D && (lvl() === 'full' ? MO.D.base : MO.D.lite)) || 200, easing: (MO.EC && MO.EC.out) || 'ease-out'});
    }
    li.querySelector('.plb-k').textContent = String(i + 1);
    if (D.list.children[i] !== li) D.list.insertBefore(li, D.list.children[i] || null);
  });
  fit();
  if (next === 'open' && prev !== 'open' && prev) swap(D.body, false);
}
function changed() { paint(); }
function mount(host, o) {
  if (!host) return;
  skinSync(host);
  if (!D || D.host !== host || !host.contains(D.root)) build(host);
  setScene(o && o.scene !== undefined ? o.scene : S.scene);
  paint();
}
function setScene(sc) {
  if (sc === S.scene && S.name) return;
  S.scene = sc || null; suggest(); paint();
}

// ---------- 样式（只用 :root token） ----------
const css = `
.plb-host{position:absolute;left:0;bottom:0;width:100%;min-width:360px;z-index:3;pointer-events:none;
  --plb-bar:60px;transform:translateY(100%);transition:transform var(--d-base) var(--ease-exit)}
.plb-host[data-state=peek]{transform:translateY(calc(100% - var(--plb-bar)));transition:transform var(--d-slow) var(--ease-drawer)}
.plb-host[data-state=open]{transform:none;transition:transform var(--d-slow) var(--ease-drawer)}
.plb-host:not([data-state=hidden]) .plb{pointer-events:auto}
html:not([data-motion=full]) .plb-host{transition:none!important}   /* 2.2 fix（QA-1 G2）：减少动效 / 关闭动效时托盘不滑动 */
/* 选歌面板（picker.js）里的托盘：#plb-slot 在面板底部、跟在 .pk-foot 后面，走文档流（不盖住列表）；收起 = 只剩一条 */
.pk-plb.plb-host{position:relative;left:auto;bottom:auto;width:auto;min-width:0;z-index:auto;transform:none;transition:none;flex:none}
.pk-plb.plb-host[data-state=hidden]{display:none}
.pk-plb.plb-host[data-state=peek] .plb-body{display:none}
.pk-plb.plb-host .plb{border:1px solid var(--line-strong);border-radius:var(--r-md);box-shadow:none;overflow:hidden}
.pk-plb.plb-host .plb-bar{height:52px;padding:0 10px 0 6px}
.pk-plb.plb-host .plb-body{padding:4px 12px 12px;max-height:min(40vh,320px)}
/* R2-S2：托盘露出时列表至少留 3 行（--plb-list-min 由 fit() 按实际行高算）；托盘 body 的 max-height 由 fit() 按剩余高度写 */
.drawer.plb-on .pk-body{min-height:var(--plb-list-min,144px)}
/* 矮面板里展开托盘：先收起"现在用的"卡片和提示行，给列表和托盘让地方 */
.drawer.plb-tight :is(.pk-cur,.pk-hint){display:none}
/* QA-2 F4 / REVIEW-2 建议 4：托盘露出来时（含"新建歌单"打开的空托盘），每行的 ＋ 常显；平时也淡淡地看得见（悬停 / 选中时全亮） */
#pick .pk-row .pk-plb-add{opacity:.45}
.drawer.plb-on #pick .pk-row .pk-plb-add,#pick .pk-row:is(:hover,.hl,:focus-within) .pk-plb-add{opacity:1}
`;
// plb-ext：UI 设计线程在 #plb-slot 上加 class plb-ext 时接管托盘视觉，下面这份"外观"样式整体停用；上面的"结构"样式（显隐、限高、让位、动效档位）始终生效
const cssSkin = `
.plb{background:var(--surface-3);border-top:1px solid var(--line-strong);box-shadow:0 -14px 28px color-mix(in srgb,var(--bg-deep) 60%,transparent)}
.plb-bar{display:flex;align-items:center;gap:12px;height:var(--plb-bar,60px);padding:0 20px 0 12px}
.plb-head{flex:1;min-width:0;display:flex;align-items:center;gap:10px;padding:6px 8px;border-radius:var(--r-md);color:var(--text);text-align:left;
  transition:background-color var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){.plb-head:hover{background:var(--surface-2)}}
.plb-head:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.plb-spool{width:20px;height:20px;flex:none}
.plb-spool rect{fill:var(--silver-lo)}
.plb-spool .th{fill:none;stroke:var(--silver);stroke-width:1.6;stroke-linecap:round}
.plb-t{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px}
.plb-t b{font-size:13.5px;font-weight:var(--fw-semibold);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.plb-n{display:inline-block;font-variant-numeric:tabular-nums;color:var(--gwen-hi);transform-origin:50% 60%}
.plb-t small{font-size:var(--fs-sm);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
.plb-chev{flex:none;width:7px;height:7px;border-left:1.5px solid var(--muted);border-top:1.5px solid var(--muted);transform:translateY(2px) rotate(45deg);
  transition:transform var(--d-fast) var(--ease-out)}
.plb-host[data-state=open] .plb-chev{transform:translateY(-2px) rotate(225deg)}
.plb-go{flex:none;max-width:56%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;--c:var(--dc,var(--gold))}
.plb-body{padding:4px 20px 16px;display:flex;flex-direction:column;gap:10px;max-height:min(46vh,360px)}
.plb-nm{display:flex;align-items:center;gap:12px;font-size:var(--fs-sm);color:var(--muted)}
.plb-nm span{flex:none}
.plb-nm .field{padding:8px 12px;font-size:var(--fs-md)}
.plb-list{list-style:none;margin:0 -6px;padding:0 6px;overflow-y:auto;min-height:0;flex:1;scrollbar-width:thin}
.plb-list[hidden],.plb-empty[hidden],.plb-ft[hidden],.plb-err[hidden]{display:none}
.plb-row{display:flex;align-items:center;gap:10px;padding:6px 4px;border-radius:var(--r-sm)}
.plb-row+.plb-row{border-top:1px solid var(--line)}
.plb-k{flex:none;width:20px;text-align:right;font-size:var(--fs-xs);color:var(--muted);font-variant-numeric:tabular-nums}
.plb-i{flex:1;min-width:0;display:flex;flex-direction:column}
.plb-i b{font-size:var(--fs-md);font-weight:var(--fw-medium);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.plb-i small{font-size:11.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.plb-i small:empty{display:none}
.plb-d{flex:none;font-size:var(--fs-sm);color:var(--muted);font-variant-numeric:tabular-nums}
.plb-rm{flex:none;width:28px;height:28px;border-radius:var(--r-sm);display:grid;place-items:center;color:var(--muted);
  transition:color var(--d-fast) var(--ease-out),background-color var(--d-fast) var(--ease-out)}
.plb-rm svg{width:14px;height:14px}.plb-rm path{fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round}
.plb-rm:hover{color:var(--text);background:var(--surface-2)}
.plb-rm:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:1px}
.plb-empty{display:flex;flex-direction:column;gap:10px;padding:4px 0 2px}
.plb-empty p{margin:0;font-size:12.5px;line-height:1.6;color:var(--text-2)}
.plb-ea{display:flex;gap:8px}
.plb-ea .btn{padding:6px 12px;font-size:var(--fs-sm)}
.plb-err{font-size:12.5px;line-height:1.5;color:color-mix(in srgb,var(--danger) 55%,var(--text))}
.plb-ft{display:flex;justify-content:flex-end}
.plb-ft .btn{padding:5px 10px;font-size:var(--fs-sm)}
`;
const st = document.createElement('style'); st.id = 'plbasket-css'; st.textContent = css; document.head.append(st);
const stSkin = document.createElement('style'); stSkin.id = 'plbasket-skin'; stSkin.textContent = cssSkin; document.head.append(stSkin);
function skinSync(host) { stSkin.disabled = !!(host && host.classList.contains('plb-ext')); }

// ======================================================================
// 导入链接：window.importLink(url, scene) → Promise（给 UI 设计线程的选歌抽屉 / 粘贴框用）
// ----------------------------------------------------------------------
// url   = 用户粘贴的分享链接（可以夹在一段话里）。认得：
//           网易云  music.163.com/…playlist?id=N / …song?id=N（含 /#/、y.music.163.com/m/）、playlist:N / song:N、163cn.tv 短链接
//           Spotify open.spotify.com/(intl-xx/)(embed/)playlist|album|track/<22 位>、spotify:playlist:<id>
// scene = 场景 id（如 'dragon'），导入后套用到这个场景；不给 / '' = 只加进歌曲库。
// 走哪条接口：
//   歌单（网易云歌单、Spotify 歌单 / 专辑）→ pl_sync {url, scene}：后台任务，沿用现有 SYNC / renderSync() 进度条；
//       完成时 index.html 的 onSyncDone() 照常提示"已同步"、刷新歌曲库和场景卡（scene 由后端在同步完成时套用）。
//       Promise 在任务**开始**后就 resolve：{type: 'playlist', seq}（seq = 同步任务序号，可和 state().sync.seq 对照）。
//   单曲 / 163cn.tv 短链接 → add_link {url, scene}：单曲加进歌曲库（scene 对单曲不起作用），再 scene_set {scene, type: 'song', ref}
//       → resolve {type: 'song', item, scene}；短链接本地看不出是歌单还是单曲，后端解开后若是歌单就直接开后台同步并套用 scene
//       → 和上面一样 resolve {type: 'playlist', seq}。
// 失败：reject 一个 Error，message 是给人看的话（已翻译），code 是短码：
//   empty（没填）/ bad_link（认不出）/ wrong_player（链接和当前播放器对不上，例如网易云播放器粘了 Spotify 链接）/
//   album（网易云专辑，不支持）/ sync_busy（已经有歌单在同步）/ 其他 = 后端错误码（message 里带上）。
// 本函数不弹 toast：调用方自己决定怎么显示（例如 .catch(e => toast(e.message, true))）。
function linkKind(url) {
  const u = String(url || '').trim();
  let m = u.match(/(?:open\.spotify\.com\/(?:intl-[a-z-]+\/)?(?:embed\/)?|spotify:)(track|album|playlist)[/:]([A-Za-z0-9]{22})/);
  if (m) return {src: 'spotify', kind: m[1] === 'track' ? 'song' : 'playlist', album: m[1] === 'album'};
  m = u.match(/^(song|playlist|album)[:：](\d+)$/) || u.match(/(song|playlist|album)\?(?:[^#\s]*&)?id=(\d+)/);
  if (m) return {src: 'netease', kind: m[1] === 'album' ? 'album' : m[1]};
  if (/https?:\/\/163cn\.tv\/\w+/.test(u)) return {src: 'netease', kind: 'short'};
  return null;
}
function linkErr(code, extra) {
  const msg = {empty: () => t('plx_link_empty'), bad_link: () => t('plx_link_bad'), album: () => t('plx_link_album'),
    sync_busy: () => t('sync_busy'),
    wrong_player: () => t('plx_link_player', {x: typeof playerName === 'function' ? playerName(extra) : extra})}[code];
  const e = new Error(msg ? msg() : t('plx_link_fail', {x: code || '?'}));
  e.code = code || 'error'; e.link = true;
  return e;
}
function curPlayer() { return (typeof SET !== 'undefined' && SET && SET.general && SET.general.player) || 'netease'; }
function syncStarted(r, name) {
  // 和 index.html 的 startSync() 一样登记进度条（同步状态由 state 轮询接着更新）
  const job = (r && (r.job || r)) || {};
  if (job.seq && typeof renderSync === 'function') { SYNC = {active: true, seq: job.seq, name: name || '', done: 0, total: 0}; renderSync(); }
  return {type: 'playlist', seq: job.seq || 0};
}
async function importLink(url, scene) {
  url = String(url || '').trim(); scene = scene ? String(scene) : '';
  if (!url) throw linkErr('empty');
  const k = linkKind(url);
  if (!k) throw linkErr('bad_link');
  if (k.kind === 'album' && k.src === 'netease') throw linkErr('album');
  if (k.src !== curPlayer()) throw linkErr('wrong_player', k.src);           // 后端按当前播放器解析：先说清楚，不让它报 bad_link
  if (typeof SYNC !== 'undefined' && SYNC && SYNC.active && k.kind !== 'song') throw linkErr('sync_busy');
  const code = e => (e && (e.code || e.message)) || 'error';
  try {
    if (k.kind === 'playlist') return syncStarted(await api('pl_sync', scene ? {url, scene} : {url}));
    const r = await api('add_link', scene ? {url, scene} : {url});
    if (r && r.type !== 'song') return syncStarted(r);                       // 短链接其实是歌单：后端已开始同步（带 scene）
    const item = r && r.item;
    if (!item) throw linkErr('bad_link');
    if (scene) await api('scene_set', {scene, type: 'song', ref: item.id});
    try {
      await Promise.all([loadLib(), loadMoments()]);
      if (typeof target !== 'undefined' && target) renderDrawer();
      const card = scene && document.getElementById('card-' + scene);
      if (card && typeof stitch === 'function') stitch(card);
    } catch (e) { /* 刷新失败不算导入失败 */ }
    return {type: 'song', item, scene};
  } catch (e) {
    if (e && e.link) throw e;                                                 // 已经是人话
    throw linkErr(code(e));                                                   // 后端的 ApiError（bad_link / sync_busy / …）→ 人话
  }
}

window.importLink = importLink;
window.PLBasket = {mount, add, remove, toggle, has, clear, count, open, setScene, importLink, linkKind,
  _state: S};
window.PLB = window.PLBasket;                       // 别名兜底（picker.js 早期按 PLB 写的）
window.dispatchEvent(new Event('plb:ready'));       // picker.js 先加载：通知它把托盘挂进 #plb-slot
})();
