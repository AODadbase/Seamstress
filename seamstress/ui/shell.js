// U8 外壳（plan H.1、Amendment 7 / gate P9 裁定 2、gate P9 偏离 1 的三个交互问题）：
//   ASK      主题化确认框 / 输入框（SKILL §5.4：取代原生 confirm / prompt；默认焦点在"取消"，Esc = 取消，焦点陷阱）
//   undoToast 5 秒"撤销"布片（SKILL §4 #6；底边一根线随剩余时间收短 = 进度，不是装饰）
//   presetCard 设置 › 常规"我的预设"（保存 / 回退 / ⋯ 重命名·覆盖·删除；有未保存的修改先问）
//   dangerZone 设置 › 高级 › 危险操作（恢复出厂配乐预设，二次确认 + 撤销）
//   fitHeader 顶栏按宽度逐级收起（960 起不溢出；U3 起的外壳问题）
// 依赖 index.html 的全局：api、t、el、toast、SET、draft、MO、loadMoments、loadLib、renderDrawer、renderSettings、sceneName、LIB。
// 档位只问 MO.level()：full = 完整，lite = 只透明度，off = 瞬时。
(() => {
'use strict';
const W = window;
const lvl = () => (W.MO && MO.level ? MO.level() : 'off');
const D = () => MO.D, EC = () => MO.EC;
const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const FOCUSABLE = 'button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])';

// ---------------------------------------------------------------- ASK：确认框 / 输入框
// o = {title, text, body?: Node, go, danger?, input?: {value, max, label}, validate?(v) → 错误文字 | '', opener?}
// → Promise：确认 = true（有 input 时 = 输入的字符串），取消 / Esc / 点遮罩 = false
let cur = null;
function ASK(o) {
  if (cur) cur.close(false);
  return new Promise(res => {
    const m = h('div', 'modal ask' + (o.danger ? ' danger' : '')), box = h('div', 'box');
    m.setAttribute('role', o.danger ? 'alertdialog' : 'dialog'); m.setAttribute('aria-modal', 'true');
    m.setAttribute('aria-labelledby', 'ask-h'); m.setAttribute('aria-describedby', 'ask-p');
    const hd = h('div', 'hd'), tt = h('b', null, o.title); tt.id = 'ask-h'; hd.append(tt);
    const bd = h('div', 'bd');
    if (o.text) { const p = h('p', 'ask-p', o.text); p.id = 'ask-p'; bd.append(p); }
    if (o.body) bd.append(o.body);
    let inp = null, err = null;
    if (o.input) {
      inp = h('input', 'field ask-in'); inp.value = o.input.value || ''; inp.maxLength = (o.input.max || 20) + 10;   // 多给 10：超长时提示，而不是悄悄截断
      inp.setAttribute('aria-label', o.input.label || o.title); inp.autocomplete = 'off'; inp.spellcheck = false;
      err = h('div', 'ask-err'); err.setAttribute('role', 'alert');
      bd.append(inp, err);
    }
    const ft = h('div', 'ft'), no = h('button', 'btn ghost', t('cancel')), go = h('button', 'btn ' + (o.danger ? 'danger' : 'fill'), o.go);
    no.type = go.type = 'button'; ft.append(no, go); box.append(hd, bd, ft); m.append(box); document.body.append(m);
    const lv = lvl(), d = D();
    const check = () => { const e = o.validate ? o.validate(inp.value) : ''; err.textContent = e || ''; inp.toggleAttribute('aria-invalid', !!e); return !e; };
    const close = ok => {
      if (cur !== st) return; cur = null;
      W.removeEventListener('keydown', key, true);
      const fin = () => m.remove();
      if (lv === 'full') {
        box.animate([{opacity: 1, transform: 'none'}, {opacity: 0, transform: 'scale(.97)'}], {duration: d.base, easing: EC().exit, fill: 'forwards'});
        m.animate([{opacity: 1}, {opacity: 0}], {duration: d.base, easing: 'linear', fill: 'forwards'});
        MO.wait(d.base).then(fin);
      } else if (lv === 'lite') { m.animate([{opacity: 1}, {opacity: 0}], {duration: d.lite, easing: 'linear', fill: 'forwards'}); MO.wait(d.lite).then(fin); }
      else fin();
      m.style.pointerEvents = 'none';
      if (o.opener && o.opener.isConnected) o.opener.focus({preventScroll: true});
      res(ok ? (inp ? inp.value.trim() : true) : false);
    };
    const submit = () => {
      if (inp && !check()) {
        if (lv === 'full') inp.animate([{transform: 'none'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'none'}], {duration: d.shake, easing: 'linear'});
        inp.focus(); return;
      }
      close(true);
    };
    // Esc = 取消；Tab 只在框里循环。捕获阶段先拿到，设置页 / 抽屉自己的 Esc 不会再关掉底下那一层
    const key = e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); close(false); return; }
      if (e.key === 'Enter' && inp && e.target === inp) { e.preventDefault(); submit(); return; }
      if (e.key !== 'Tab') return;
      const f = [...box.querySelectorAll(FOCUSABLE)]; if (!f.length) return;
      const i = f.indexOf(document.activeElement), n = e.shiftKey ? (i <= 0 ? f.length - 1 : i - 1) : (i < 0 || i === f.length - 1 ? 0 : i + 1);
      e.preventDefault(); e.stopImmediatePropagation(); f[n].focus();
    };
    W.addEventListener('keydown', key, true);
    no.onclick = () => close(false); go.onclick = submit;
    if (inp) inp.oninput = () => { if (err.textContent) check(); };
    m.addEventListener('click', e => { if (e.target === m) close(false); });
    const st = {el: m, close}; cur = st;
    m.classList.add('on');
    if (lv === 'full') {     // 遮罩 --d-base 淡入；内容晚 --stagger，从 .97 放到 1（SKILL §5.4）
      m.animate([{opacity: 0}, {opacity: 1}], {duration: d.base, easing: 'linear'});
      box.animate([{opacity: 0, transform: 'scale(.97)', easing: EC().out}, {opacity: 1, transform: 'none'}], {duration: d.base, delay: d.stagger, easing: 'linear', fill: 'backwards'});
    } else if (lv === 'lite') m.animate([{opacity: 0}, {opacity: 1}], {duration: d.lite, easing: 'linear'});
    if (inp) { inp.focus({preventScroll: true}); inp.select(); } else no.focus({preventScroll: true});   // 默认焦点：输入框，否则"取消"
  });
}
ASK.isOpen = () => !!cur;

// ---------------------------------------------------------------- 撤销布片
// 带"撤销"的布片停 --d-toast-act（5 秒）。点撤销 → preset_undo {undo} → after() 重新读取；token 失效时写"撤销已失效"（不是错误）
function undoToast(msg, token, after) {
  toast(msg, false, {label: t('undo'), countdown: true, run: async () => {
    try { await api('preset_undo', {undo: token}); }
    catch (e) { toast(e && e.code === 'unknown' ? t('undo_expired') : e.message, !(e && e.code === 'unknown')); return; }
    try { await after(); } catch (e) { console.error(e); }
    toast(t('undone'));
  }});
}

// ---------------------------------------------------------------- 我的预设（H.1）
// 差异写成人话："音乐音量 60% → 80%"、"五杀 · 启用：关 → 开"、"大龙：歌单 A → 歌单 B"
const GEN_LABEL = {music_volume: 'music_vol', fade_out_ms: 'fade_out', fade_in_ms: 'fade_in', music_fade: 'music_fade', min_play_seconds: 'min_play',
  event_max_delay: 'event_delay', phase_cut_max_wait: 'phase_wait', beat_sync: 'beat_sync', mute_game_music: 'mute_game', netease_bg: 'stream',
  stream_only: 'stream_only', overlay: 'ov_on', overlay_clickthrough: 'ov_click', overlay_opacity: 'ov_opacity', discord_report: 'dc_report',
  discord_enemy: 'dc_enemy', discord_target: 'set_dc_target', party_sync: 'party_sync', bets_enabled: 'set_bets_enabled', discord_coins: 'set_discord_coins',
  fame_announce: 'set_fame_announce', motion_level: 'motion_level', discord_radar: 'set_discord_radar', loan_confirm: 'set_loan_confirm', debrief_auto: 'set_debrief_auto'};
const MOM_LABEL = {enabled: 'scene_enabled', team: 'team', game_volume: 'game_vol', cooldown: 'set_cooldown'};
const PCT = new Set(['music_volume', 'overlay_opacity', 'game_volume']), MS = new Set(['fade_out_ms', 'fade_in_ms']), SEC = new Set(['min_play_seconds', 'event_max_delay', 'phase_cut_max_wait', 'cooldown']);
function val(field, v) {
  if (v === true) return t('val_on');
  if (v === false) return t('val_off');
  if (v == null || v === '') return t('val_none');
  if (PCT.has(field)) return Math.round(+v * 100) + '%';
  if (MS.has(field)) return Math.round(+v) + ' ' + t('ms_unit');
  if (SEC.has(field)) return Math.round(+v) + ' ' + t('sec_unit');
  if (field === 'motion_level') return t('motion_' + v);
  if (field === 'team') return t('team_' + v);
  return String(v);
}
function sceneVal(s) {
  if (!s) return t('val_none');
  const i = s.indexOf(':'), type = s.slice(0, i), ref = s.slice(i + 1), L = LIB || {};   // LIB / SET / draft / target 是 index.html 的全局 let
  if (type === 'playlist') return (L.playlists && L.playlists[ref] && L.playlists[ref].name) || t('val_playlist');
  if (type === 'song') return (L.songs && L.songs[ref] && L.songs[ref].name) || t('val_song');
  if (type === 'tarot') return t('tarot_title');
  return ref || type;
}
function diffLine(r) {
  if (r.area === 'scenes') return [sceneName(r.key), sceneVal(r.now), sceneVal(r.preset)];
  if (r.area === 'moments') {
    const [sc, f] = r.key.split('.');
    return [sceneName(sc) + ' · ' + t(MOM_LABEL[f] || f), val(f, r.now), val(f, r.preset)];
  }
  return [t(GEN_LABEL[r.key] || r.key), val(r.key, r.now), val(r.key, r.preset)];
}
const MAX_LINES = 7;
function diffList(rows) {
  const ul = h('ul', 'ask-diff');
  rows.slice(0, MAX_LINES).forEach(r => {
    const [k, a, b] = diffLine(r), li = h('li');
    const v = h('span', 'v'); v.append(h('s', null, a), h('i', null, '→'), h('b', null, b));
    li.append(h('span', 'k', k), v); ul.append(li);
  });
  if (rows.length > MAX_LINES) ul.append(h('li', 'more', t('preset_more', {n: rows.length - MAX_LINES})));
  return ul;
}

const PRESET_ERR = {full: 'preset_full', bad_name: 'preset_bad_name', unknown: 'preset_unknown'};
async function call(name, args) {
  try { return await api(name, args); }
  catch (e) { toast(PRESET_ERR[e.code] ? t(PRESET_ERR[e.code]) : e.message, true); throw e; }
}
const dirty = () => !!(draft && SET) && JSON.stringify(draft) !== JSON.stringify({general: SET.general, moments: SET.moments});
const nameErr = v => { const n = v.trim(); return !n || [...n].length > 20 ? t('preset_bad_name') : ''; };
// 有没保存的修改：先问"保存修改后再继续？"（gate P9 偏离 1 的三个交互问题之一）。保存后撤销点会包含这些修改
async function saveFirst(opener) {
  // 2.2 fix（REVIEW-1 建议 3）：设置页已经自动保存，不再问"先保存？"——把还在防抖里的改动直接存下
  if (window.FLOW && FLOW.flush) {
    await FLOW.flush();
    if (typeof SET !== 'undefined' && SET) draft = JSON.parse(JSON.stringify({general: SET.general, moments: SET.moments}));
    return true;
  }
  if (!dirty()) return true;
  const ok = await ASK({title: t('preset_dirty_title'), text: t('preset_dirty_q'), go: t('preset_dirty_go'), opener});
  if (!ok) return false;
  SET = await api('settings_save', draft);
  draft = JSON.parse(JSON.stringify({general: SET.general, moments: SET.moments}));
  return true;
}
async function reload(focusId) {
  SET = await api('settings_get'); MO.sync();
  draft = JSON.parse(JSON.stringify({general: SET.general, moments: SET.moments}));
  renderSettings(); loadMoments(); loadLib();
  const card = await PRESET.ready;
  const row = focusId && card && card.querySelector(`.pset-row[data-id="${CSS.escape(focusId)}"]`);
  return {card, row};
}

const PRESET = {ready: null, list: []};
function presetCard(box) {
  box.classList.add('pset');
  PRESET.ready = drawPresets(box);
  return PRESET.ready;
}
async function drawPresets(box) {
  const hd = h('div', 'fr pset-hd'), l = h('div', 'lb');
  l.append(h('b', null, t('preset_title')), h('small', null, t('preset_d')));
  const cnt = h('span', 'pset-n'), save = h('button', 'btn', t('preset_save'));
  save.type = 'button'; save.onclick = () => presetSave(save);
  hd.append(l, cnt, save);
  const list = h('div', 'pset-list');
  box.replaceChildren(hd, list);
  let d;
  try { d = await api('preset_list'); } catch (e) { list.append(h('div', 'pset-empty bad', t('preset_load_err'))); return box; }
  PRESET.list = d.presets;
  const max = d.max || 5;
  cnt.textContent = `${d.presets.length} / ${max}`; cnt.setAttribute('aria-label', t('preset_count', {n: d.presets.length, max}));
  if (d.presets.length >= max) { save.disabled = true; save.title = t('preset_full'); }
  if (!d.presets.length) {
    const e = h('div', 'pset-empty');
    e.innerHTML = '<svg viewBox="0 0 28 20" aria-hidden="true"><rect x="1.5" y="1.5" width="25" height="17" rx="3"/><path d="M6 7h10M6 12h15"/></svg>';
    e.append(h('span', null, t('preset_empty')));
    list.append(e);
  }
  await Promise.all(d.presets.map(async p => {
    const r = h('div', 'pset-row'); r.dataset.id = p.id;
    const tx = h('div', 'lb'), meta = h('small', null, new Date(p.t * 1000).toLocaleString([], {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'}));
    tx.append(h('b', null, p.name), meta);
    const go = h('button', 'btn ghost', t('preset_apply')); go.type = 'button'; go.onclick = () => presetApply(p, go);
    const more = h('button', 'pset-more'); more.type = 'button'; more.setAttribute('aria-haspopup', 'menu'); more.setAttribute('aria-expanded', 'false');
    more.setAttribute('aria-label', t('preset_more_menu', {x: p.name})); more.title = t('preset_more_menu', {x: p.name});
    more.innerHTML = '<svg viewBox="0 0 16 4" aria-hidden="true"><circle cx="2" cy="2" r="1.4"/><circle cx="8" cy="2" r="1.4"/><circle cx="14" cy="2" r="1.4"/></svg>';
    more.onclick = () => openMenu(p, more);
    r.append(tx, go, more); list.append(r);
    try {
      const x = await api('preset_diff', {id: p.id});
      meta.append(document.createTextNode(' · ' + (x.count ? t('preset_diff_n', {n: x.count}) : t('preset_same'))));
      if (!x.count) { r.classList.add('cur'); go.disabled = true; go.title = t('preset_same'); tx.firstChild.title = t('preset_in_use'); }
    } catch (e) { /* 差异读不到不挡操作 */ }
  }));
  return box;
}
// ⋯ 菜单：重命名 / 用当前设置覆盖 / 删除（role=menu，上下键移动，Esc 关回到 ⋯）
function openMenu(p, btn) {
  closeMenu();
  const m = h('div', 'pset-menu'); m.setAttribute('role', 'menu');
  const item = (label, fn, cls) => { const b = h('button', cls || '', label); b.type = 'button'; b.setAttribute('role', 'menuitem'); b.tabIndex = -1;
    b.onclick = () => { closeMenu(true); fn(); }; m.append(b); return b; };
  item(t('preset_rename'), () => presetRename(p, btn));
  item(t('preset_overwrite'), () => presetOverwrite(p, btn));
  item(t('delete'), () => presetDelete(p, btn), 'bad');
  btn.parentElement.append(m); btn.setAttribute('aria-expanded', 'true');
  const its = [...m.querySelectorAll('button')];
  its[0].focus({preventScroll: true});
  m.addEventListener('keydown', e => {
    const i = its.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); its[(i + (e.key === 'ArrowDown' ? 1 : its.length - 1)) % its.length].focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenu(); }
    else if (e.key === 'Tab') closeMenu(true);
  });
  const lv = lvl();
  if (lv === 'full') m.animate([{opacity: 0, transform: 'translateY(-4px)'}, {opacity: 1, transform: 'none'}], {duration: D().fast, easing: EC().out});
  else if (lv === 'lite') m.animate([{opacity: 0}, {opacity: 1}], {duration: D().lite, easing: 'linear'});
  menu = {m, btn};
  setTimeout(() => document.addEventListener('pointerdown', outside, true));
}
let menu = null;
const outside = e => { if (menu && !menu.m.contains(e.target)) closeMenu(e.target !== menu.btn); };
function closeMenu(keepFocus) {
  document.removeEventListener('pointerdown', outside, true);
  if (!menu) return;
  const {m, btn} = menu; menu = null;
  m.remove(); btn.setAttribute('aria-expanded', 'false');
  if (!keepFocus && btn.isConnected) btn.focus({preventScroll: true});
}
// Esc 先关菜单，不关设置页
W.addEventListener('keydown', e => { if (e.key === 'Escape' && menu && !ASK.isOpen()) { e.stopImmediatePropagation(); closeMenu(); } }, true);

function uniqueName() {
  const names = new Set(PRESET.list.map(p => p.name)), base = t('preset_default');
  if (!names.has(base)) return base;
  for (let i = 2; ; i++) if (!names.has(`${base} ${i}`)) return `${base} ${i}`;
}
async function presetSave(btn) {
  if (!await saveFirst(btn)) return;
  const name = await ASK({title: t('preset_save'), text: t('preset_name_q'), input: {value: uniqueName(), max: 20, label: t('preset_name_q')}, validate: nameErr, go: t('save'), opener: btn});
  if (name === false) return;
  const same = PRESET.list.find(p => p.name === name);
  if (same && !await ASK({title: t('preset_overwrite'), text: t('preset_same_q', {x: same.name}), go: t('preset_overwrite_go'), opener: btn})) return;
  let r;
  try { r = await call('preset_save', same ? {id: same.id, name} : {name}); } catch (e) { return; }
  const {row} = await reload(r && r.id || (same && same.id));
  if (row) stitch(row);                                 // SKILL §4 #3：保存 = 沿边缝一圈
  toast(t('preset_saved'));
}
async function presetOverwrite(p, btn) {
  if (!await saveFirst(btn)) return;
  if (!await ASK({title: t('preset_overwrite'), text: t('preset_overwrite_q', {x: p.name}), go: t('preset_overwrite_go'), opener: btn})) return;
  try { await call('preset_save', {id: p.id}); } catch (e) { return; }
  const {row} = await reload(p.id);
  if (row) stitch(row);
  toast(t('preset_saved'));
}
async function presetRename(p, btn) {
  const name = await ASK({title: t('preset_rename'), input: {value: p.name, max: 20, label: t('preset_name_q')}, validate: nameErr, go: t('preset_rename_go'), opener: btn});
  if (name === false || name === p.name) return;
  try { await call('preset_rename', {id: p.id, name}); } catch (e) { return; }
  const {card} = await reload();
  const row = card && card.querySelector(`.pset-row[data-id="${CSS.escape(p.id)}"]`);
  if (row) { const m = row.querySelector('.pset-more'); if (m) m.focus({preventScroll: true}); }
}
async function presetDelete(p, btn) {
  if (!await ASK({title: t('preset_delete'), text: t('preset_delete_q', {x: p.name}), go: t('delete'), danger: true, opener: btn})) return;
  try { await call('preset_delete', {id: p.id}); } catch (e) { return; }
  const row = btn.closest('.pset-row');
  if (row && lvl() === 'full' && W.__mo) await W.__mo.cutRow(row);       // SKILL §4 #7：删除 = 剪线，行下坠
  await reload();
}
async function presetApply(p, btn) {
  if (!await saveFirst(btn)) return;
  let d;
  try { d = await call('preset_diff', {id: p.id}); } catch (e) { return; }
  const body = d.count ? diffList(d.changes || []) : null;
  const ok = await ASK({title: t('preset_apply_title', {x: p.name}), text: d.count ? t('preset_apply_q', {n: d.count}) : t('preset_same'), body,
    go: t('preset_apply_go'), opener: btn});
  if (!ok) return;
  let r;
  try { r = await call('preset_apply', {id: p.id}); } catch (e) { return; }
  const {card} = await reload(p.id);
  if (card) stitch(card);                               // 设置卡片 #3 stitchCard（H.1）
  undoToast(r.skipped ? t('preset_applied_skip', {n: r.skipped}) : t('preset_applied', {x: p.name}), r.undo, () => reload());
}

// ---------------------------------------------------------------- 危险操作：恢复出厂配乐预设（gate P9 裁定 2，发布阻塞）
function dangerZone(sec) {
  const z = h('section', 'dz'); z.setAttribute('aria-labelledby', 'dz-h');
  const hd = h('h4', null, t('dz_title')); hd.id = 'dz-h';
  const card = h('div', 'scard dz-card'), r = h('div', 'fr'), l = h('div', 'lb');
  l.append(h('b', null, t('reset_presets')), h('small', null, t('reset_d')));
  const b = h('button', 'btn danger', t('reset_btn')); b.type = 'button'; b.id = 'dz-reset';
  b.onclick = () => factoryReset(b);
  r.append(l, b); card.append(r); z.append(hd, card); sec.append(z);
  return z;
}
async function factoryReset(btn) {
  const ok = await ASK({title: t('reset_title'), text: t('reset_confirm'), go: t('reset_go'), danger: true, opener: btn});
  if (!ok) return;
  btn.disabled = true; btn.setAttribute('aria-busy', 'true');
  let r;
  try { r = await api('reset'); }
  catch (e) { toast(e.message, true); return; }
  finally { btn.disabled = false; btn.removeAttribute('aria-busy'); }
  const refresh = async () => { await Promise.all([loadMoments(), loadLib()]); if (target) renderDrawer(); };
  await refresh();
  undoToast(t('reset_done'), r && r.undo, refresh);
}

// ---------------------------------------------------------------- 顶栏：按宽度逐级收起（不溢出，不抖）
// 0 全部 → 1 收起小波形 → 2 "正在播放"标签收起（只留歌名）→ 3 品牌字收字距 → 4 状态芯片和针织成就一起截短
// → 5 一起只留灯 / 徽章字形（WS2 + R203 M3：芯片和针织成就入口是一组、整组同档，不许一大一小混排；全文在 title / aria-label / data-tip。
//   品牌字收字距挪到芯片收起之前：入口带字以后，1180 宽放歌时只差 ~30px，先收字距就不用把整组收成灯）→ 6 品牌字只留徽标 → 7 窄窗（缩放 / 高 DPI / 浏览器兜底窗口 < 960）：收边距、歌名区让到 FIT_TITLE
// 只在窗口尺寸或芯片文字真的变化时重算一次（ResizeObserver / MutationObserver），没有循环；属性只在值变了时才写（不触发自己的观察者）
const FIT_MAX = 7, FIT_TITLE = 150;      // 歌名区至少留 150px（发布阻塞 B2 / test_header_never_overflows）
const CHIP_TIER = f => (f >= 5 ? 'dot' : f >= 4 ? 'short' : 'full');
const setA = (e, k, v) => { if (e.getAttribute(k) !== v) e.setAttribute(k, v); };
let fitting = false;
function fitHeader() {
  const hd = document.querySelector('header'); if (!hd || fitting) return;
  fitting = true;
  // 只留灯 / 截短的时候，全文（含开 / 关状态）仍然在：aria-label（读屏）、title（悬停）、data-tip（悬停和键盘聚焦时的 CSS 提示，发布阻塞 B2）
  document.querySelectorAll('header .chip').forEach(c => {
    const txt = chipText(c);
    if (!txt) return;
    setA(c, 'aria-label', txt); setA(c, 'data-tip', txt);
    setA(c, 'title', c.classList.contains('dc') ? txt + '\n' + t('dc_chip_tip') : txt);     // 战报：状态全文 + 换行 + 用法
    if (c.tagName === 'DIV') setA(c, 'role', 'img');                                       // 纯状态芯片：没有 role 的 div 上 aria-label 不一定被读
  });
  const sw = document.querySelector('#hdr-sw span'); if (sw) { setA(sw.parentElement, 'aria-label', sw.textContent); setA(sw.parentElement, 'data-tip', sw.textContent); }
  // N1：切换器删除后宽窗口常停在 0 档，长芯片文字会把"正在播放"的歌名挤窄——歌名放不下且歌名区窄于 FIT_TITLE 也算放不下，继续往下收
  const title = document.getElementById('np-v'), tight = () => !!title && title.scrollWidth > title.clientWidth && title.getBoundingClientRect().width < FIT_TITLE;
  const set = f => { const v = String(f); if (hd.dataset.fit !== v) hd.dataset.fit = v; const c = CHIP_TIER(f); if (hd.dataset.chips !== c) hd.dataset.chips = c; };
  // R203：量的时候芯片 / 入口的 padding、gap 过渡一律关掉（data-measuring，不在观察者的 attributeFilter 里）。否则逐档试的中间态会起过渡，
  // 量到的是过渡中途的宽度：针织成就入口并进芯片同档以后，1180 宽放歌时会在 1 档 ↔ 3 档之间来回跳、每帧重起 20 个过渡
  hd.setAttribute('data-measuring', '');
  let f = 0; set(0);
  while (f < FIT_MAX && (hd.scrollWidth > hd.clientWidth || tight())) set(++f);
  hd.removeAttribute('data-measuring');
  // 只留灯的纯状态芯片（客户端 / 阶段 / 对局）要能用 Tab 聚焦，聚焦时显示 data-tip；文字还在时不占 Tab 位
  for (const id of ['c-lcu', 'c-phase', 'c-game']) { const c = document.getElementById(id); if (c) { if (f >= 5) setA(c, 'tabindex', '0'); else if (c.hasAttribute('tabindex')) c.removeAttribute('tabindex'); } }
  fitting = false;
}
// 芯片全文：字面文字；客户端 / 对局只靠灯色表示连没连上，所以补上"· 开 / 关"
function chipText(c) {
  const s = c.querySelector('span:not(.dot)'); let txt = s ? s.textContent.trim() : '';
  if (txt && (c.id === 'c-lcu' || c.id === 'c-game')) txt += ' · ' + t(c.classList.contains('on') ? 'val_on' : 'val_off');
  return txt;
}
// WS2：页面缩放守卫。Ctrl + 滚轮、触控板捏合（Chromium 里是带 ctrlKey 的 wheel）、Safari 的 gesture*、Ctrl/⌘ + ± / 0 都会缩放页面：
// 视口变成 < 960 的 CSS 像素，或画面被放大后平移（George 截图）。浏览器兜底窗口用固定端口 + 固定配置目录，缩放还会被记住。pywebview 自己
// 只在 zoomable=False 时注入同样的守卫；这里不依赖它的版本。保底：视口万一被卷动，立刻卷回 0
function guardZoom() {
  W.addEventListener('wheel', e => { if (e.ctrlKey) e.preventDefault(); }, {passive: false});
  for (const ev of ['gesturestart', 'gesturechange', 'gestureend']) W.addEventListener(ev, e => e.preventDefault());
  W.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && !e.altKey && ['+', '=', '-', '_', '0'].includes(e.key)) e.preventDefault(); });
  W.addEventListener('scroll', () => { if (W.scrollX || W.scrollY) W.scrollTo(0, 0); }, {passive: true});
}
function watchHeader() {
  const hd = document.querySelector('header'); if (!hd) return;
  // 窗口变宽变窄、芯片 / 币胶囊 / 歌名变长变短都会触发；重算只在这些时刻跑一次，平时没有任何订阅者在跑
  // WS2：后插进来的子项（币胶囊等）也要观察尺寸——轮询不再每 250ms 重写文字以后，漏掉的触发不会再被"顺带"补上
  let ro = null;
  const observeKids = () => { if (ro) [...hd.children].forEach(c => ro.observe(c)); };
  if (W.ResizeObserver) { ro = new ResizeObserver(() => fitHeader()); ro.observe(document.documentElement); observeKids(); }
  else W.addEventListener('resize', fitHeader);
  new MutationObserver(() => { observeKids(); fitHeader(); }).observe(hd, {subtree: true, childList: true, characterData: true, attributeFilter: ['class', 'hidden', 'style']});
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitHeader());
  fitHeader();
}

// ---------------------------------------------------------------- 样式
const css = document.createElement('style');
css.textContent = `
.modal.ask{z-index:95}
.ask .box{width:min(440px,92vw);animation:none}
.ask .hd b{letter-spacing:.04em}
:lang(zh) .ask .hd b{letter-spacing:.12em}
.ask .bd{padding:14px 22px 18px}
.ask-p{margin:0;font-size:14px;line-height:1.7;color:var(--text-2)}
.ask .btn.fill{--c:var(--gwen)}
.ask-in{width:100%;margin-top:12px;font-size:14px}
.ask-in[aria-invalid]{border-color:color-mix(in srgb,var(--danger) 70%,transparent)}
.ask-err{min-height:18px;margin-top:6px;font-size:12px;color:#FF9AA6}
.ask-diff{list-style:none;margin:12px 0 0;padding:10px 12px;border-radius:var(--r-md);background:rgba(255,255,255,.03);border:1px solid var(--line);
  display:grid;gap:7px;font-size:13px}
.ask-diff li{display:flex;align-items:baseline;justify-content:space-between;gap:16px;min-width:0}
.ask-diff .k{color:var(--text-2);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ask-diff .v{flex:none;display:inline-flex;gap:6px;align-items:baseline;font-variant-numeric:tabular-nums;max-width:60%}
.ask-diff .v s{text-decoration:none;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:9em}
.ask-diff .v i{font-style:normal;color:var(--faint)}
.ask-diff .v b{font-weight:600;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:9em}
.ask-diff .more{color:var(--muted);font-size:12px}
/* 危险按钮：--danger 描边版，不用实心红（SKILL §5.1） */
.btn.danger{--c:var(--danger);border-color:color-mix(in srgb,var(--danger) 55%,transparent);color:#FFB8C0;background:none}
.btn.danger:hover{background:color-mix(in srgb,var(--danger) 12%,transparent);box-shadow:none;color:#FFD3D8}
.btn:focus-visible,.pset-more:focus-visible,.pset-menu button:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
/* 撤销布片：底边一根线随剩余时间收短（进度，SKILL §4"进度 = 针的位置"） */
.toast{z-index:100}
.toast .ttl{position:absolute;left:14px;right:14px;bottom:5px;height:1px;background:var(--gwen);opacity:.7;transform-origin:0 50%;pointer-events:none}
/* 我的预设 */
.pset .pset-hd{align-items:flex-start}
.pset-n{flex:none;align-self:center;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.pset-list{padding-bottom:4px}
.pset-row{position:relative;display:flex;align-items:center;gap:12px;padding:11px 0;border-top:1px solid rgba(255,255,255,.06)}
.pset-row .lb{flex:1;min-width:0}
.pset-row .lb b{display:block;font-size:14px;font-weight:500;color:#E9EEFF;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pset-row .lb small{display:block;font-size:12px;color:var(--muted);margin-top:3px;font-variant-numeric:tabular-nums}
.pset-row .btn{flex:none;padding:6px 12px;font-size:12.5px}
/* 与当前设置完全一致的那一份 = "正在生效"：名字下面一道 --gwen 平针 3 / 2.4（G.5 一形一义） */
.pset-row.cur .lb b{display:inline-block;max-width:100%;padding-bottom:3px;
  background:linear-gradient(90deg,var(--gwen) 0 3px,transparent 3px 5.4px) 0 100%/5.4px 1.4px repeat-x}
.pset-more{flex:none;width:30px;height:28px;display:grid;place-items:center;border-radius:var(--r-sm);color:var(--muted);transition:background-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out)}
.pset-more svg{width:14px;height:4px;fill:currentColor}
.pset-more:hover,.pset-more[aria-expanded=true]{background:rgba(255,255,255,.06);color:var(--text)}
.pset-menu{position:absolute;right:0;top:calc(100% - 4px);z-index:3;min-width:180px;padding:4px;border-radius:var(--r-md);background:var(--surface-3);
  border:1px solid var(--line-strong);box-shadow:0 12px 30px rgba(0,0,0,.45);display:flex;flex-direction:column;transform-origin:100% 0}
.pset-menu button{text-align:left;padding:8px 12px;border-radius:var(--r-sm);font-size:13px;color:var(--text-2)}
.pset-menu button:hover,.pset-menu button:focus-visible{background:rgba(255,255,255,.06);color:var(--text)}
.pset-menu button.bad{color:#FFA3AE}
.pset-empty{display:flex;align-items:center;gap:12px;padding:12px 0 10px;border-top:1px solid rgba(255,255,255,.06);font-size:12.5px;color:var(--muted)}
.pset-empty svg{flex:none;width:28px;height:20px;fill:none;stroke:var(--chalk);stroke-width:1;stroke-dasharray:2 2.2;stroke-linecap:round}
.pset-empty.bad{color:#FF9AA6}
/* 危险操作：放在 设置 › 高级 最底部，和上面隔开 */
.dz{margin-top:28px}
.dz h4{margin:0 0 10px;font-size:12px;font-weight:600;letter-spacing:.06em;color:color-mix(in srgb,var(--danger) 70%,var(--muted))}
:lang(zh) .dz h4{letter-spacing:.2em}
.dz-card{border-color:color-mix(in srgb,var(--danger) 28%,transparent);background:color-mix(in srgb,var(--danger) 3%,rgba(255,255,255,.02))}
/* 顶栏逐级收起（fitHeader）。先收装饰，再收说明，最后才动"正在播放"：歌名至少留 --np-min。芯片整组同档（data-chips = full / short / dot，WS2） */
header[data-fit]{--np-min:264px}
header[data-measuring] *{transition:none!important}
header[data-fit] .chips{min-width:0}
header[data-fit] .np{min-width:var(--np-min)}
header[data-fit] .np-text .k{white-space:nowrap;overflow:hidden}
header[data-fit]:not([data-fit="0"]) #npwave{display:none}
header[data-fit]:not([data-fit="0"]){gap:10px}     /* 960 空闲时差 1px 就要藏品牌字：先把间距收 2px */
/* R203 M3：针织成就入口和三个状态芯片是一组（George 截图：六边形 + 3 个状态），跟芯片同档：full 带字、short 一起截短、dot 一起只留徽章字形 */
header[data-chips="dot"] .hdr-sw{padding:0 8px;gap:0}
header[data-chips="short"] .hdr-sw span{max-width:7.5em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
header[data-chips="dot"] .hdr-sw span,
header[data-chips="dot"] .chip span:not(.dot){position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
header:not([data-fit="0"]):not([data-fit="1"]) .np-text .k{display:none}
header[data-chips="short"] .chip span:not(.dot){max-width:7.5em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
header[data-chips="dot"] .chip{padding:6px 9px;gap:0}
/* 发布备注 1：客户端没连上时阶段芯片只写"未连接"，和客户端灯重复（客户端芯片的提示 / aria-label 已是"客户端 · 关"）→ 截短档起不显示 */
header:not([data-chips="full"]) #c-lcu:not(.on) ~ #c-phase{display:none}
header:is([data-fit="3"],[data-fit="4"],[data-fit="5"],[data-fit="6"],[data-fit="7"]) .brand h1{font-size:20px;letter-spacing:.14em}   /* 藏品牌字之前先收字距 */
header:is([data-fit="6"],[data-fit="7"]) .brand h1{display:none}
header[data-fit="7"]{--np-min:150px;padding-left:14px;padding-right:14px;gap:8px}   /* 窄窗（< 960 的视口：缩放 / 高 DPI / 浏览器兜底） */
/* B2：收起后的芯片在悬停和键盘聚焦时显示全文（原生 title 在键盘聚焦时不出现） */
header :is(.chip,.hdr-sw){position:relative}
header[data-chips="dot"] .hdr-sw[data-tip]:is(:hover,:focus-visible)::after,
header:not([data-chips="full"]) .chip[data-tip]:is(:hover,:focus-visible)::after{
  content:attr(data-tip);position:absolute;left:0;top:calc(100% + 6px);z-index:61;padding:5px 9px;border-radius:var(--r-sm);white-space:nowrap;
  font:500 12px/1.3 var(--sans);color:var(--text);background:rgba(10,16,34,.97);border:1px solid var(--line-strong);pointer-events:none}
header .chips > :last-child .chip[data-tip]::after,header .chips > .chip:last-child[data-tip]::after{left:auto;right:0}   /* 最右边的芯片：提示向左展开，不伸出窗口 */
header .dcwrap:has(.dcpop.on) .chip::after{display:none}
header :is(#c-lcu,#c-phase,#c-game):focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
`;
document.head.append(css);

async function askQuit(btn) { if (await ASK({title: t('quit'), text: t('quit_confirm'), go: t('quit'), opener: btn})) api('quit'); }

Object.assign(W, {ASK, undoToast, presetCard, dangerZone, fitHeader, askQuit});
W.SHELL = {ASK, undoToast, presetCard, dangerZone, fitHeader, diffLine, PRESET, saveFirst};
guardZoom();
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watchHeader); else watchHeader();
})();
