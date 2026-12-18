// 2.2 UI 刷新 A（DESIGN §4，George 2026-12-16 裁定）：场景管理模式。
// 启用 / 停用、游戏声、"什么时候放"、隐藏的单杀 / 双杀 / 三杀 / 四杀，全部从 设置 › 场景 搬到配乐屏上的一层"样板纸"（--paper-grid）。改动立即保存。
// 五个入口：在配乐屏画一个圈（鼠标 / 笔；累计转角 ≥ 300°、外接框 ≥ 96px、首尾闭合；和横划切屏互不误触）、主角条"管理场景"按钮、Ctrl/⌘+E、
// 右键场景卡、设置里的跳转行。退出：完成 / Esc / 再画一个圈 / 切屏。
// 画圈进入（full）= 圣洁剪沿你画的粉笔圈剪一圈（--d-cutout，3 短剪），管理层从圆里扩开（clip-path circle，--d-mode-in --ease-emph）——"剪下一块样"；
// 按钮 / 快捷键进入不出剪刀，只从按钮中心扩开；退出收回到"完成"（Esc：进入时的圆心），--d-mode-out --ease-exit。lite = opacity ≤ --d-lite；off = 瞬切。
// 全部挂共享时钟 / WAAPI（__moAdv 可逐帧推进），结束即删节点；空闲零循环。
'use strict';
{
const W = window, MO = W.MO, D = MO.D, E = MO.E, EC = MO.EC;
const NS = 'http://www.w3.org/2000/svg';
const lvl = () => (MO.level ? MO.level() : 'off');
const $ = s => document.querySelector(s);
const tr = (k, v) => W.t(k, v);
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const setting = () => (typeof SET !== 'undefined' ? SET : null);

// ================= 画圈识别（纯几何，MANAGE.judge 直接可测） =================
// 几何常数（不是时长）。时间窗 = --d-circle-max（MO.D.circleMax）
const CIRCLE = {seg: 6, claimLen: 160, claimTurn: 150, turn: 300, size: 96, aspect: [.5, 2], close: .4, cusp: 100};
function analyze(pts) {
  let len = 0, turn = 0, cusps = 0, prevA = null, acc = 0, ax = pts.length ? pts[0][0] : 0, ay = pts.length ? pts[0][1] : 0;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let i = 0; i < pts.length; i++) {
    const [x, y] = pts[i];
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    if (i) { const d = Math.hypot(x - pts[i - 1][0], y - pts[i - 1][1]); len += d; acc += d; }
    if (acc >= CIRCLE.seg) {          // 每段 ≥ 6px 的线段方向差累加（带符号），手抖的毛刺不算转角
      const a = Math.atan2(y - ay, x - ax);
      if (prevA !== null) { let da = a - prevA; while (da > Math.PI) da -= 2 * Math.PI; while (da < -Math.PI) da += 2 * Math.PI;
        if (Math.abs(da) * 180 / Math.PI > CIRCLE.cusp) cusps++; else turn += da; }   // 折返（横划往回拉、手抖来回）是尖角，不是画圈的弯
      prevA = a; ax = x; ay = y; acc = 0;
    }
  }
  const w = pts.length ? x1 - x0 : 0, hh = pts.length ? y1 - y0 : 0, diam = (w + hh) / 2;
  const first = pts[0] || [0, 0, 0], last = pts[pts.length - 1] || first;
  return {len, turn: turn * 180 / Math.PI, cusps, w, h: hh, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, r: diam / 2, diam,
          gap: Math.hypot(last[0] - first[0], last[1] - first[1]), dur: (last[2] || 0) - (first[2] || 0)};
}
const claimable = a => a.len >= CIRCLE.claimLen && Math.abs(a.turn) >= CIRCLE.claimTurn && Math.min(a.w, a.h) >= CIRCLE.size / 2;   // 横划（几乎没有高度）永远不认领
function judge(pts, maxMs = D.circleMax) {
  const a = analyze(pts), asp = a.h > 0 ? a.w / a.h : 0;
  const why = Math.abs(a.turn) < CIRCLE.turn ? 'turn' : a.w < CIRCLE.size || a.h < CIRCLE.size ? 'size'
    : asp < CIRCLE.aspect[0] || asp > CIRCLE.aspect[1] ? 'aspect' : a.gap > CIRCLE.close * a.diam ? 'open' : a.dur > maxMs ? 'slow' : '';
  return Object.assign(a, {ok: !why, why});
}

// ================= 状态 =================
const M = {open: false, busy: null, layer: null, how: '', center: null, prevFocus: null, pending: {}, timers: {}, dirty: false, pop: null, data: null};
const OVER = '.modal.on, .drawer.open, #sw.on, .pt-dw:not([hidden]), .fm-dw:not([hidden])';
const GSV = {keep: 1, lower: .4, mute: 0};
const gsKey = v => (W.MUSIC ? MUSIC.gsKey(v) : 'custom');

// ---------- 层 ----------
function ensureLayer() {
  if (M.layer) return M.layer;
  const host = $('#scr-music'); if (!host) return null;
  const L = h('section', 'mg'); L.id = 'manage'; L.setAttribute('role', 'region'); L.hidden = true; L.tabIndex = -1;
  const inner = h('div', 'mg-in');
  const bar = h('div', 'mg-bar');
  const tt = h('div', 'mg-tt'); const b = h('b', 'mg-h'); b.id = 'mg-h'; tt.append(b, h('small', 'mg-sub'));
  const help = h('button', 'mg-q'); help.type = 'button'; help.textContent = '?';
  const helpT = h('span', 'mg-qt');
  const cnt = h('span', 'mg-cnt'); cnt.setAttribute('aria-live', 'polite');
  const done = h('button', 'btn fill mg-done'); done.type = 'button'; done.style.setProperty('--c', 'var(--gwen-hi)');
  done.onclick = () => close({how: 'done'});
  help.onclick = e => { e.stopPropagation(); togglePop(help); };
  bar.append(tt, help, helpT, cnt, done);
  const hint = h('div', 'mg-hint'); hint.hidden = true;
  const groups = h('div', 'mg-groups');
  inner.append(bar, hint, groups);
  L.append(inner);
  L.setAttribute('aria-labelledby', 'mg-h');
  host.append(L);
  M.layer = L; M.el = {inner, bar, b, sub: tt.lastChild, help, helpT, cnt, done, hint, groups};
  L.addEventListener('pointerdown', e => { if (M.pop && !M.pop.contains(e.target) && !e.target.closest('.mg-q, .mc-more')) closePop(); });
  return L;
}

// ---------- 数据 ----------
function scenes() {
  const S = setting(); if (!S) return [];
  const hid = S.hideable || [];
  const shownOf = id => (M.data && M.data[id] && 'shown' in M.data[id]) ? !!M.data[id].shown : (!hid.includes(id) || !!S.general['show_' + id]);
  return (S.groups || []).map(g => ({group: g.group, items: g.ids.map(id => {
    const m = S.moments[id] || {};
    return {id, enabled: m.enabled !== false, team: m.team || 'any', gv: m.game_volume ?? 1, hideable: hid.includes(id), shown: shownOf(id)};
  })}));
}
async function refreshAll() {
  try {
    const g = await W.api('moments', {all: true});
    M.data = {};
    for (const grp of g) for (const it of grp.items) M.data[it.id] = it;
    const S = setting();
    if (S) for (const id in M.data) { const it = M.data[id]; S.moments[id] = Object.assign(S.moments[id] || {}, {enabled: it.enabled, ...(it.game_volume != null ? {game_volume: it.game_volume} : {}), ...(it.team ? {team: it.team} : {})}); }
    if (M.open) render();
  } catch (_) {}
}

// ---------- 画 ----------
function render() {
  const L = ensureLayer(); if (!L) return;
  const e = M.el;
  e.b.textContent = tr('manage_scenes'); e.sub.textContent = tr('manage_sub');
  e.help.setAttribute('aria-label', tr('gs_help_t')); e.help.title = tr('gs_help_t');
  e.helpT.textContent = tr('gs_line');
  e.done.textContent = tr('manage_done');
  L.setAttribute('aria-label', tr('manage_scenes'));
  const gs = scenes();
  let on = 0, off = 0, hid = 0;
  const playing = typeof W.MUSIC !== 'undefined' && MUSIC._S ? MUSIC._S.playing : '';
  const box = e.groups, keepFocus = document.activeElement && box.contains(document.activeElement) ? document.activeElement.closest('[data-mid]') : null;
  const focusSel = keepFocus ? [keepFocus.dataset.mid, document.activeElement.dataset.k || ''] : null;
  box.textContent = '';
  for (const g of gs) {
    const sec = h('section', 'mg-group');
    sec.append(h('div', 'mg-gh', tr('grp_' + g.group)));
    const grid = h('div', 'cards mg-cards'); sec.append(grid);
    const shownFirst = [...g.items.filter(m => m.shown), ...g.items.filter(m => !m.shown)];
    for (const m of shownFirst) {
      if (!m.shown) { hid++; grid.append(hiddenCard(m)); continue; }
      m.enabled ? on++ : off++;
      grid.append(card(m, playing));
    }
    box.append(sec);
  }
  e.cnt.textContent = on === 0 ? tr('manage_all_off') : tr('manage_counts', {a: on, b: off, c: hid});
  if (focusSel) { const n = box.querySelector(`[data-mid="${focusSel[0]}"] [data-k="${focusSel[1]}"]`) || box.querySelector(`[data-mid="${focusSel[0]}"] input, [data-mid="${focusSel[0]}"] button`); if (n) n.focus({preventScroll: true}); }
}
function color(id) { return (typeof COLOR !== 'undefined' && COLOR[id]) || '#9DB8FF'; }
function card(m, playing) {
  const c = h('div', 'mcard' + (m.enabled ? '' : ' off')); c.dataset.mid = m.id; c.id = 'mc-' + m.id; c.style.setProperty('--c', color(m.id));
  const top = h('div', 'mc-top');
  const dia = h('i', 'mc-dia'); dia.setAttribute('aria-hidden', 'true');
  const nm = h('b', 'mc-name', W.sceneName(m.id)); nm.id = 'mcn-' + m.id; nm.title = nm.textContent;   // 窄卡（1920 下 7 列）名字会省略：悬停看全名
  const state = h('span', 'mc-state', !m.enabled ? (playing === m.id ? tr('off_after_track') : tr('manage_off')) : '');
  const sw = W.swCtl(() => m.enabled, v => { m.enabled = v; set(m.id, {enabled: !!v}); c.classList.toggle('off', !v); state.textContent = !v ? (playing === m.id ? tr('off_after_track') : tr('manage_off')) : ''; recount(); });
  const inp = sw.querySelector('input'); if (inp) { inp.setAttribute('role', 'switch'); inp.setAttribute('aria-labelledby', nm.id); inp.dataset.k = 'sw'; }
  top.append(dia, nm, state, sw);
  c.append(top);
  // 游戏声：照常 / 调小 / 静音（= 1 / .4 / 0）；不在三档上的旧值显示"自定义 NN%"（粉笔虚线框）；⋯ 里有精确滑块
  const row = h('div', 'mc-row');
  const lab = h('span', 'mc-k', tr('game_sound')); lab.id = 'mcg-' + m.id;
  const seg = h('div', 'gs'); seg.setAttribute('role', 'radiogroup'); seg.setAttribute('aria-labelledby', lab.id);
  const paint = () => {
    seg.textContent = '';
    const k = gsKey(m.gv);
    for (const key of ['keep', 'lower', 'mute']) {
      const b = h('button', 'gs-b' + (k === key ? ' on' : ''), tr('gs_' + key)); b.type = 'button'; b.dataset.k = 'gs-' + key;
      b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(k === key)); b.title = tr('gs_' + key + '_d');
      b.onclick = () => { m.gv = GSV[key]; set(m.id, {game_volume: GSV[key]}); paint(); const nb = seg.querySelector(`[data-k="gs-${key}"]`); if (nb) nb.focus({preventScroll: true}); };
      seg.append(b);
    }
    if (k === 'custom') { const cu = h('span', 'gs-cu', tr('gs_custom', {n: Math.round(m.gv * 100)})); cu.setAttribute('role', 'radio'); cu.setAttribute('aria-checked', 'true'); seg.append(cu); }
  };
  paint();
  seg.addEventListener('keydown', ev => {
    if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
    const bs = [...seg.querySelectorAll('button')], i = bs.indexOf(document.activeElement); if (i < 0) return;
    ev.preventDefault(); bs[(i + (ev.key === 'ArrowRight' ? 1 : bs.length - 1)) % bs.length].click();
  });
  const more = h('button', 'mc-more', '⋯'); more.type = 'button'; more.dataset.k = 'more'; more.setAttribute('aria-label', tr('gs_fine')); more.title = tr('gs_fine');
  more.onclick = ev => { ev.stopPropagation(); finePop(m, more, paint); };
  row.append(lab, seg, more);
  c.append(row);
  if (typeof TEAM_OPTS !== 'undefined' && TEAM_OPTS[m.id]) {
    const r2 = h('div', 'mc-row');
    const tl = h('span', 'mc-k', tr('team')); tl.id = 'mct-' + m.id;
    const sel = W.selCtl(TEAM_OPTS[m.id].map(k => [k, tr('team_' + k)]), m.team, v => { m.team = v; set(m.id, {team: v}); });
    const s = sel.querySelector('select'); if (s) { s.setAttribute('aria-labelledby', tl.id); s.dataset.k = 'team'; }
    r2.append(tl, sel); c.append(r2);
  }
  return c;
}
function hiddenCard(m) {
  const c = h('div', 'mcard hid'); c.dataset.mid = m.id; c.style.setProperty('--c', color(m.id));
  const top = h('div', 'mc-top');
  const dia = h('i', 'mc-dia'); dia.setAttribute('aria-hidden', 'true');
  const show = h('button', 'btn ghost mc-show', tr('show_scene')); show.type = 'button'; show.dataset.k = 'show';
  show.onclick = async () => {
    show.disabled = true;
    try { const S = await W.api('settings_save', {general: {['show_' + m.id]: true}}); if (S) SET = S; if (M.data && M.data[m.id]) M.data[m.id].shown = true; M.dirty = true; W.loadMoments(); render();
          const n = M.el.groups.querySelector(`[data-mid="${m.id}"] input`); if (n) n.focus({preventScroll: true}); }
    catch (e) { show.disabled = false; fail(c, e); }
  };
  top.append(dia, h('b', 'mc-name', W.sceneName(m.id)), show);
  c.append(top, h('div', 'mc-hid', tr('hidden_scene')));
  return c;
}
function recount() {
  const gs = scenes(); let on = 0, off = 0, hid = 0;
  for (const g of gs) for (const m of g.items) { if (!m.shown) hid++; else if (m.enabled) on++; else off++; }
  M.el.cnt.textContent = on === 0 ? tr('manage_all_off') : tr('manage_counts', {a: on, b: off, c: hid});
}
// 乐观更新 + 每个场景 --d-slow 防抖保存；失败回滚 + 打结抖动 + 红布片
function set(id, patch) {
  const S = setting(); if (!S) return;
  const prev = Object.assign({}, S.moments[id]);
  M.pending[id] = Object.assign(M.pending[id] || {prev}, patch);
  S.moments[id] = Object.assign(S.moments[id] || {}, patch);
  M.dirty = true;
  clearTimeout(M.timers[id]);
  M.timers[id] = setTimeout(() => flush(id), D.slow);
  if (W.MUSIC && W.MUSIC._S && MUSIC._S.playing === id) MUSIC.onCards();
}
async function flush(id) {
  const p = M.pending[id]; if (!p) return;
  delete M.pending[id]; clearTimeout(M.timers[id]);
  const {prev, ...patch} = p;
  try { const S = await W.api('settings_save', {moments: {[id]: patch}}); if (S && S.moments) SET = S; }
  catch (e) {
    const S = setting(); if (S) S.moments[id] = prev;
    render(); fail(M.el.groups.querySelector(`[data-mid="${id}"]`), e);
  }
}
function flushAll() { return Promise.all(Object.keys(M.pending).map(flush)); }
function fail(c, e) {
  W.toast(tr('manage_save_err') + (e && e.message ? ' (' + e.message + ')' : ''), true);
  if (c && lvl() === 'full') c.animate([{transform: 'none'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'translateX(-4px)'}, {transform: 'translateX(4px)'}, {transform: 'none'}], {duration: D.shake, easing: 'linear'});
}

// ---------- 弹层：游戏声说明 / 精确调整 ----------
function closePop() { if (M.pop) { const f = M.pop._from; M.pop.remove(); M.pop = null; if (f && f.isConnected && M.layer.contains(document.activeElement) === false) f.focus({preventScroll: true}); } }
function place(pop, btn) {
  M.el.inner.append(pop);
  const rb = btn.getBoundingClientRect(), rr = M.el.inner.getBoundingClientRect();
  const left = Math.max(8, Math.min(rr.width - pop.offsetWidth - 8, rb.right - rr.left - pop.offsetWidth + 8));
  pop.style.left = left + 'px'; pop.style.top = (rb.bottom - rr.top + M.el.inner.scrollTop + 6) + 'px';
  pop._from = btn; M.pop = pop;
}
function togglePop(btn) {
  if (M.pop && M.pop._from === btn) return closePop();
  closePop();
  const p = h('div', 'mg-pop'); p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', tr('gs_help_t'));
  p.append(h('b', null, tr('gs_help_t')), h('p', null, tr('gs_help')));
  const ul = h('ul');
  for (const k of ['keep', 'lower', 'mute']) { const li = h('li'); li.append(h('b', null, tr('gs_' + k)), document.createTextNode(' · ' + tr('gs_' + k + '_d'))); ul.append(li); }
  p.append(ul, h('p', 'mg-pop-f', tr('gs_restore')));
  place(p, btn);
}
function finePop(m, btn, repaint) {
  if (M.pop && M.pop._from === btn) return closePop();
  closePop();
  const p = h('div', 'mg-pop mg-fine'); p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', tr('gs_fine'));
  p.append(h('b', null, tr('gs_fine') + ' · ' + W.sceneName(m.id)));
  const r = W.rngCtl(m.gv, v => { m.gv = v; set(m.id, {game_volume: v}); repaint(); }, color(m.id));
  p.append(r, h('p', 'mg-pop-f', tr('gs_line')));
  place(p, btn);
  const i = p.querySelector('input'); if (i) { i.setAttribute('aria-label', tr('game_sound')); i.focus({preventScroll: true}); }
}

// ---------- 一次性提示：第 2 次用按钮进入时，"下次可以直接在配乐屏上画个圈"（粉笔圈画一次，不循环） ----------
function maybeHint(how) {
  const S = setting(), e = M.el; e.hint.hidden = true;
  if (!S || (S.general.manage_hint_v || 0) >= 1) return;
  let n = 0; try { n = +localStorage.getItem('mg_btn_n') || 0; } catch (_) {}
  if (how === 'circle') { seenHint(); return; }
  if (how !== 'button' && how !== 'key') return;
  n++; try { localStorage.setItem('mg_btn_n', String(n)); } catch (_) {}
  if (n < 2) return;
  e.hint.textContent = '';
  const s = sv('svg', {viewBox: '0 0 40 40', class: 'mg-hc', 'aria-hidden': 'true'});
  const c = sv('path', {d: 'M20 5 C29 5 35 11 35 20 C35 29 29 35 20 35 C11 35 5 29 5 20 C5 12 10 6 18 5.2', fill: 'none'}, s);
  const ok = h('button', 'btn ghost', tr('nav_hint_ok')); ok.type = 'button'; ok.onclick = () => { e.hint.hidden = true; seenHint(); };
  e.hint.append(s, h('span', null, tr('manage_hint')), ok);
  e.hint.hidden = false;
  if (lvl() !== 'off') { const L = c.getTotalLength ? c.getTotalLength() : 100; c.style.strokeDasharray = `${L} ${L}`;
    c.animate([{strokeDashoffset: L}, {strokeDashoffset: 0}], {duration: lvl() === 'full' ? D.seam : D.lite, easing: EC.sew, fill: 'backwards'}); }
}
function seenHint() { const S = setting(); if (S && (S.general.manage_hint_v || 0) < 1) { S.general.manage_hint_v = 1; W.api('settings_save', {general: {manage_hint_v: 1}}).catch(() => {}); } }

// ---------- 进 / 出 ----------
function finishBusy() { const b = M.busy; if (!b) return; M.busy = null; b.dead = true; for (const a of b.anims) try { a.finish(); } catch (_) {} for (const n of b.nodes) n.remove(); if (b.done) b.done(); }
const under = () => [$('#scr-music > main')];        // 接缝把手在管理层之上（切屏即关），不挡
function cover(L, cx, cy) { const r = L.getBoundingClientRect(); return Math.ceil(Math.max(Math.hypot(cx, cy), Math.hypot(r.width - cx, cy), Math.hypot(cx, r.height - cy), Math.hypot(r.width - cx, r.height - cy))) + 2; }
function open(o = {}) {
  if (M.open) { if (o.focus) focusCard(o.focus); return; }
  if (W.NAV && NAV.page !== 'music') return;
  finishBusy();
  if (typeof W.closeDrawer === 'function') W.closeDrawer();
  const L = ensureLayer(); if (!L) return;
  M.open = true; M.how = o.how || 'button'; M.prevFocus = document.activeElement;
  render(); refreshAll();
  const groups = $('#groups'); if (groups) M.el.inner.scrollTop = groups.scrollTop;
  L.hidden = false; document.documentElement.classList.add('mg-on');
  if (W.LAYER) LAYER.hide('manage', under());      // qa-1 #6：层盖住了配乐屏，后面的控件不能再被 Tab 到
  const lr = L.getBoundingClientRect();
  let cx, cy, r0 = 0;
  if (o.circle) { cx = o.circle.cx - lr.left; cy = o.circle.cy - lr.top; r0 = o.circle.r; }
  else { const f = o.from && o.from.getBoundingClientRect ? o.from.getBoundingClientRect() : null; cx = f ? f.left + f.width / 2 - lr.left : lr.width / 2; cy = f ? f.top + f.height / 2 - lr.top : 0; }
  M.center = {cx, cy};
  maybeHint(M.how);
  const done = () => { L.style.removeProperty('clip-path'); L.style.removeProperty('will-change'); L.style.removeProperty('opacity'); afterOpen(o); };
  const lv = lvl();
  if (lv === 'off') { done(); return; }
  const b = M.busy = {anims: [], nodes: [], dead: false, done};
  if (lv === 'lite') { b.anims.push(L.animate([{opacity: 0}, {opacity: 1}], {duration: D.lite, easing: EC.out})); b.anims[0].finished.then(() => { if (M.busy === b) { M.busy = null; done(); } }).catch(() => {}); return; }
  const R = cover(L, cx, cy), delay = o.circle ? D.anticip + D.cutout / 2 : 0;
  L.style.willChange = 'clip-path';
  const a = L.animate([{clipPath: `circle(${r0.toFixed(1)}px at ${cx.toFixed(1)}px ${cy.toFixed(1)}px)`}, {clipPath: `circle(${R}px at ${cx.toFixed(1)}px ${cy.toFixed(1)}px)`}],
                      {duration: D.modeIn, delay, easing: EC.emph, fill: 'backwards'});
  b.anims.push(a);
  a.finished.then(() => { if (M.busy === b) { M.busy = null; for (const n of b.nodes) n.remove(); done(); } }).catch(() => {});
}
function afterOpen(o) {
  const live = $('#nav-live'); if (live) live.textContent = tr('manage_scenes');
  if (o.focus) focusCard(o.focus);
  else { const f = M.el.groups.querySelector('.mcard input, .mcard button'); if (f) f.focus({preventScroll: true}); else M.layer.focus({preventScroll: true}); }
}
function focusCard(id) {
  const c = M.el.groups.querySelector(`[data-mid="${id}"]`); if (!c) return;
  c.scrollIntoView({block: 'nearest'});
  const f = c.querySelector('input, button'); if (f) f.focus({preventScroll: true});
  if (typeof W.stitch === 'function' && lvl() === 'full') W.stitch(c);
}
function close(o = {}) {
  if (!M.open) return;
  finishBusy(); closePop(); flushAll();
  const L = M.layer; M.open = false;
  const fin = () => {
    L.hidden = true; L.style.removeProperty('clip-path'); L.style.removeProperty('opacity'); L.style.removeProperty('will-change');
    document.documentElement.classList.remove('mg-on');
    if (W.LAYER) LAYER.show('manage', under());
    if (M.dirty) { M.dirty = false; W.loadMoments(); }
    const pf = M.prevFocus; M.prevFocus = null;
    if (!o.silent && pf && pf.isConnected && !pf.closest('#manage')) pf.focus({preventScroll: true});
    const live = $('#nav-live'); if (live && !o.silent) live.textContent = tr('manage_closed');
  };
  const lv = lvl();
  if (lv === 'off' || o.instant) return fin();
  const b = M.busy = {anims: [], nodes: [], dead: false, done: fin};
  if (lv === 'lite') { const a = L.animate([{opacity: 1}, {opacity: 0}], {duration: D.lite, easing: EC.out, fill: 'forwards'}); b.anims.push(a); a.finished.then(() => { if (M.busy === b) { M.busy = null; a.cancel(); fin(); } }).catch(() => {}); return; }
  const lr = L.getBoundingClientRect();
  let cx, cy;
  if (o.how === 'done') { const r = M.el.done.getBoundingClientRect(); cx = r.left + r.width / 2 - lr.left; cy = r.top + r.height / 2 - lr.top; }
  else if (o.circle) { cx = o.circle.cx - lr.left; cy = o.circle.cy - lr.top; }
  else ({cx, cy} = M.center || {cx: lr.width / 2, cy: 0});
  const R = cover(L, cx, cy);
  L.style.willChange = 'clip-path';
  const a = L.animate([{clipPath: `circle(${R}px at ${cx.toFixed(1)}px ${cy.toFixed(1)}px)`}, {clipPath: `circle(0px at ${cx.toFixed(1)}px ${cy.toFixed(1)}px)`}],
                      {duration: D.modeOut, easing: EC.exit, fill: 'forwards'});
  b.anims.push(a);
  a.finished.then(() => { if (M.busy === b) { M.busy = null; a.cancel(); fin(); } }).catch(() => {});
}
function toggle(o) { if (M.open) close(o); else open(o); }

// ================= 画圈：和横划切屏共用 #screens 的 pointer 管线 =================
const screens = $('#screens');
let G = null;
const blocked = e => {
  if (e.button !== 0 || !e.isPrimary || e.pointerType === 'touch') return true;          // 只认鼠标 / 笔
  if (!W.NAV || NAV.page !== 'music' || NAV.block || (NAV.busy && NAV.busy()) || M.busy) return true;
  if (document.querySelector(OVER)) return true;
  const tg = e.target;
  if (!(tg instanceof Element) || tg.closest(NAV.NOSWIPE || 'button') || tg.closest('.mg-pop')) return true;
  const s = W.getSelection && getSelection(); return !!(s && s.toString());
};
function chalkStage() {
  const layer = $('.mo-layer'); if (!layer) return null;
  const g = sv('g', {class: 'mg-chalk'}, layer);
  const halo = sv('path', {fill: 'none', style: 'stroke:var(--bg-deep)', 'stroke-width': 5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: .3}, g);
  const chalk = sv('path', {fill: 'none', style: 'stroke:var(--lace)', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: .88}, g);
  const slit = sv('path', {fill: 'none', style: 'stroke:var(--bg-deep)', 'stroke-width': 2.4, 'stroke-linecap': 'round', opacity: 0}, g);
  const core = sv('path', {fill: 'none', style: 'stroke:var(--mist)', 'stroke-width': 1.4, 'stroke-linecap': 'round', opacity: 0}, g);
  return {g, halo, chalk, slit, core, set(pts) {
    const sm = pts.map((p, i) => (i === 0 || i === pts.length - 1 ? p : [(pts[i - 1][0] + p[0] + pts[i + 1][0]) / 3, (pts[i - 1][1] + p[1] + pts[i + 1][1]) / 3]));
    const d = 'M' + sm.map(p => p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' L');
    for (const p of [halo, chalk, slit, core]) p.setAttribute('d', d);
  }};
}
function fadeChalk(st, dur) {
  if (!st) return;
  if (!(dur > 0)) { st.g.remove(); return; }
  const a = st.g.animate([{opacity: 1}, {opacity: 0}], {duration: dur, easing: EC.out, fill: 'forwards'});
  a.finished.then(() => st.g.remove()).catch(() => st.g.remove());
}
screens.addEventListener('pointerdown', e => {
  if (G || blocked(e)) return;
  G = {id: e.pointerId, pts: [[e.clientX, e.clientY, MO.now()]], t0: MO.now(), claimed: false, st: null};
});
screens.addEventListener('pointermove', e => {
  if (!G || e.pointerId !== G.id) return;
  for (const ev of (e.getCoalescedEvents && e.getCoalescedEvents().length ? e.getCoalescedEvents() : [e])) {
    const l = G.pts[G.pts.length - 1];
    if (Math.hypot(ev.clientX - l[0], ev.clientY - l[1]) >= 2) G.pts.push([ev.clientX, ev.clientY, MO.now()]);
  }
  if (MO.now() - G.t0 > D.circleMax) { drop(); return; }            // 画得太慢：不是这个手势
  if (!G.claimed) {
    if (!claimable(analyze(G.pts))) return;
    G.claimed = true;
    if (NAV.abortSwipe) NAV.abortSwipe();                               // 横划已经认领 / 待命：让出来（剪刀收起）
    try { screens.setPointerCapture(G.id); } catch (_) {}
    screens.classList.add('mg-draw');
    const s = W.getSelection && getSelection(); if (s) s.removeAllRanges();
    G.st = chalkStage();
  }
  if (G.st) { G.st.set(G.pts); if (lvl() === 'off') G.st.g.setAttribute('opacity', 1); }
  MANAGE.last = {claimed: true, n: G.pts.length};
});
function drop(cancel) {
  const g = G; G = null; if (!g) return;
  screens.classList.remove('mg-draw');
  try { screens.releasePointerCapture(g.id); } catch (_) {}
  if (g.claimed) fadeChalk(g.st, lvl() === 'off' ? 0 : lvl() === 'lite' ? D.lite : D.base);
}
screens.addEventListener('pointerup', e => {
  if (!G || e.pointerId !== G.id) return;
  const g = G;
  const l = g.pts[g.pts.length - 1];
  if (Math.hypot(e.clientX - l[0], e.clientY - l[1]) >= 1) g.pts.push([e.clientX, e.clientY, MO.now()]);
  if (!g.claimed) { G = null; return; }
  // 认领过的手势：吞掉松手产生的 click（别误点开卡片）
  const swallow = ev => { ev.stopPropagation(); ev.preventDefault(); };
  W.addEventListener('click', swallow, {capture: true, once: true});
  MO.wait(D.instant).then(() => W.removeEventListener('click', swallow, {capture: true}));
  const v = judge(g.pts);
  MANAGE.lastVerdict = v;
  G = null; screens.classList.remove('mg-draw');
  try { screens.releasePointerCapture(g.id); } catch (_) {}
  if (!v.ok) { fadeChalk(g.st, lvl() === 'off' ? 0 : lvl() === 'lite' ? D.lite : D.base); return; }
  if (M.open) { fadeChalk(g.st, lvl() === 'full' ? D.base : 0); close({circle: v}); return; }
  if (lvl() !== 'full' || !g.st) { fadeChalk(g.st, lvl() === 'lite' ? D.lite : 0); open({how: 'circle', circle: v}); return; }
  cutOpen(g, v);
});
screens.addEventListener('pointercancel', e => { if (G && e.pointerId === G.id) drop(true); });
screens.addEventListener('lostpointercapture', e => { if (G && G.claimed && e.pointerId === G.id && e.target === screens) drop(true); });
W.addEventListener('blur', () => drop(true));

// 剪样（full）：剪刀在起笔点张开（--d-anticip）→ 沿粉笔圈走一整圈（--d-cutout --ease-sew），沿途 3 次短剪，身后的粉笔换成 --mist 剪口线
// → 剪口线和剪刀 --d-fold 内退掉；管理层从 --d-anticip + --d-cutout / 2 起从圆里扩开（open() 的 delay）
function cutOpen(g, v) {
  const st = g.st, path = st.core, len = path.getTotalLength();
  const sh = NAV.shearsBig ? NAV.shearsBig(56) : null;
  let shG = null;
  if (sh) { shG = sv('g', {opacity: 0}, st.g); shG.append(sh.g); }
  for (const p of [st.chalk, st.halo]) { p.setAttribute('stroke-dasharray', `${(len + 1).toFixed(1)} ${(len + 1).toFixed(1)}`); }
  open({how: 'circle', circle: v});
  const b = M.busy; if (b) b.nodes.push(st.g);
  const t0 = MO.now(), A = D.anticip, C = D.cutout, F = D.fold, OPEN = 30;
  MO.run(t => {
    if (b && b.dead) { st.g.remove(); return false; }
    const tt = t - t0;
    const k = Math.max(0, Math.min(1, (tt - A) / C)), s = len * E.sew(k);
    for (const p of [st.chalk, st.halo]) p.setAttribute('stroke-dashoffset', (-s).toFixed(1));
    for (const p of [st.slit, st.core]) { p.setAttribute('stroke-dasharray', `${s.toFixed(1)} ${(len + 20).toFixed(1)}`); p.setAttribute('opacity', s > .5 ? 1 : 0); }
    const fade = Math.max(0, Math.min(1, (tt - A - C) / F));
    st.g.setAttribute('opacity', (1 - E.out(fade)).toFixed(3));
    if (sh) {
      const q = path.getPointAtLength(Math.min(len, s)), q2 = path.getPointAtLength(Math.min(len, s + 2)), q1 = path.getPointAtLength(Math.max(0, s - 2));
      const ang = Math.atan2(q2.y - q1.y, q2.x - q1.x);
      // 张角：0–A 张到 30°；之后 3 次短剪（每次合到 0° 再张开）；收尾合拢
      const ph = tt < A ? 0 : Math.min(1, (tt - A) / C);
      const th = tt < A ? OPEN * E.out(tt / A) : ph >= 1 ? 0 : OPEN * (.5 + .5 * Math.cos(ph * 3 * 2 * Math.PI));
      sh.open(sh, th);
      shG.setAttribute('transform', `translate(${q.x.toFixed(2)} ${q.y.toFixed(2)}) rotate(${(ang * 180 / Math.PI - 90).toFixed(2)}) scale(${sh.scale.toFixed(4)})`);
      shG.setAttribute('opacity', (tt < A ? E.out(tt / A) : 1 - E.out(fade)).toFixed(3));
    }
    if (tt >= A + C + F) { st.g.remove(); return false; }
  });
}

// ---------- 键盘：Ctrl/⌘+E 进 / 出；Esc 退出（先关弹层） ----------
const inField = el => !!(el && el.closest && el.closest('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button]), textarea, select, [contenteditable]:not([contenteditable=false]), [role=textbox]'));
document.addEventListener('keydown', e => {
  const mod = e.ctrlKey || e.metaKey;            // Windows Ctrl+E，Mac ⌘E（两个都认，WebView 里 Ctrl+E 没有别的用途）
  if (mod && !e.altKey && !e.shiftKey && (e.key === 'e' || e.key === 'E') && !inField(e.target)) {
    if (document.querySelector('.modal.on')) return;
    e.preventDefault();
    if (M.open) { close({how: 'key'}); return; }
    if (W.NAV && NAV.page !== 'music') { NAV.go('music', 'key'); MO.wait(D.base).then(() => open({how: 'key'})); return; }
    open({how: 'key'});
    return;
  }
  if (e.key === 'Escape' && M.open && !document.querySelector('.modal.on')) {
    e.preventDefault(); e.stopImmediatePropagation();
    if (M.pop) closePop(); else close({how: 'esc'});
  }
}, true);
document.addEventListener('nav:change', () => { if (M.open) close({instant: true, silent: true}); });
document.addEventListener('i18n:applied', () => { if (M.open) render(); });

const css = document.createElement('style'); css.id = 'manage-css';
css.textContent = `
#manage{position:absolute;inset:0;z-index:20;background:var(--bg);
  background-image:linear-gradient(var(--paper-grid) 1px,transparent 1px),linear-gradient(90deg,var(--paper-grid) 1px,transparent 1px);background-size:24px 24px;
  outline:none}
#manage[hidden]{display:none}
html.mg-on #scr-music .seam-handle{z-index:21}   /* 接缝把手留在管理层上面：点 / 拖把手照常切屏（切屏即退出管理模式，DESIGN §4.7） */
.mg-in{position:absolute;inset:0;overflow-y:auto;padding:0 26px 40px;scrollbar-gutter:stable}
.mg-bar{position:sticky;top:0;z-index:2;display:flex;align-items:center;gap:12px;margin:0 -26px 18px;padding:14px 26px;
  background:color-mix(in srgb,var(--bg) 94%,transparent);border-bottom:1px solid var(--line)}
.mg-tt{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.mg-tt b{font-size:var(--fs-2xl);font-weight:700;line-height:1.3}
.mg-tt small{font-size:12.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mg-q{flex:none;width:24px;height:24px;border-radius:50%;border:1px solid var(--line-strong);color:var(--text-2);font-size:var(--fs-sm);line-height:1;display:grid;place-items:center}
.mg-q:hover{border-color:var(--gwen-hi);color:var(--text)}
.mg-q:focus-visible,.mc-more:focus-visible,.gs-b:focus-visible,.mc-show:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.mg-qt{flex:0 1 auto;min-width:0;font-size:var(--fs-sm);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:340px}
.mg-cnt{flex:none;font-size:var(--fs-md);color:var(--text-2);font-variant-numeric:tabular-nums}
.mg-done{flex:none;padding:8px 18px}
.mg-hint{display:flex;align-items:center;gap:12px;margin:-6px 0 18px;padding:8px 12px;border-radius:var(--r-md);border:1px dashed var(--chalk);color:var(--text-2);font-size:var(--fs-md);font-family:var(--chalk-font)}
.mg-hint[hidden]{display:none}
.mg-hint .btn{padding:4px 10px;font-size:var(--fs-sm);margin-left:auto}
.mg-hc{width:28px;height:28px;flex:none}.mg-hc path{stroke:var(--lace);stroke-width:2;stroke-linecap:round}
.mg-group{margin-bottom:24px}
.mg-gh{font-size:var(--fs-md);font-weight:var(--fw-semibold);color:var(--text-2);margin:0 0 10px 2px}
:lang(zh) .mg-gh{letter-spacing:.3em}
.mcard{--c:var(--gold);position:relative;display:flex;flex-direction:column;gap:10px;padding:14px 16px;border-radius:var(--r-lg);
  background:var(--surface-3);border:1px solid var(--line-strong);box-shadow:inset 0 2px 0 var(--c)}
.mc-top{display:flex;align-items:center;gap:10px;min-height:30px}
.mc-dia{width:9px;height:9px;border-radius:2px;transform:rotate(45deg);background:var(--c);flex:none}
.mc-name{flex:1;min-width:0;font-size:17px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mc-state{font-size:11.5px;color:var(--muted);white-space:nowrap}
.mc-row{display:flex;align-items:center;gap:8px;min-width:0}
.mc-k{flex:none;width:72px;font-size:var(--fs-sm);color:var(--muted)}
.gs{display:flex;flex:1;min-width:0;border:1px solid var(--line-strong);border-radius:var(--r-sm);overflow:hidden}
.gs-b{flex:1;min-width:0;padding:5px 6px;font-size:var(--fs-sm);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:background-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out)}
.gs-b+.gs-b{border-left:1px solid var(--line)}
.gs-b:hover{color:var(--text);background:var(--surface-1)}
.gs-b.on{color:var(--text);background:var(--surface-2);box-shadow:inset 0 -2px 0 var(--gwen-hi)}
/* "自定义 NN%"：在三档下面单独一行（粉笔虚线 = 不是预设）。放在同一行会把三档挤成"照. 调. 静."（每张卡都量过） */
.gs{flex-wrap:wrap}
.gs-cu{flex:1 0 100%;order:9;padding:3px 6px;font-size:11.5px;text-align:center;color:var(--text);border-top:1px dashed var(--chalk);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
/* 标签（游戏声 / 什么时候放）单独一行，三档占满卡宽：和标签挤一行时卡宽 254–297px 只剩每档 35–45px，
   en / ja / ko / es 全部截成"Má… Sile…"、1920 下中文也截（每种语言、每个尺寸都量过） */
.mc-row{flex-wrap:wrap;row-gap:4px}
.mc-k{width:100%}
.gs-b{flex:1 1 auto;padding:5px 4px}
.mc-more{flex:none;width:26px;height:26px;border-radius:var(--r-sm);color:var(--muted);font-size:var(--fs-lg);line-height:1}
.mc-more:hover{background:var(--surface-1);color:var(--text)}
.mcard .selw{flex:1;min-width:0}.mcard .selw select{width:100%}
.mcard.off .mc-name,.mcard.off .mc-row{opacity:.5}
.mcard.off{box-shadow:inset 0 2px 0 var(--off)}
html[data-motion=full] .mcard .mc-name,html[data-motion=full] .mcard .mc-row{transition:opacity var(--d-fast) var(--ease-out)}
.mcard.hid{background:transparent;border:1.5px dashed var(--chalk);box-shadow:none}
.mcard.hid .mc-name{color:var(--muted);font-weight:var(--fw-semibold)}
.mcard.hid .mc-dia{opacity:.5}
.mc-hid{font-size:var(--fs-sm);color:var(--muted);font-family:var(--chalk-font)}
.mc-show{flex:none;padding:4px 10px;font-size:var(--fs-sm);color:var(--text-2);border:1px solid var(--line-strong)}
.mg-pop{position:absolute;z-index:5;width:min(340px,calc(100% - 16px));padding:12px 14px;border-radius:var(--r-md);background:var(--surface-3);
  border:1px solid var(--line-strong);box-shadow:0 14px 34px -14px var(--bg-deep);font-size:12.5px;line-height:1.65;color:var(--text-2)}
.mg-pop b{display:block;color:var(--text);margin-bottom:4px}
.mg-pop ul{margin:6px 0;padding-left:16px}.mg-pop li b{display:inline;margin:0}
.mg-pop-f{color:var(--muted);margin-top:6px}
.mg-fine .rng{margin:8px 0}
#screens.mg-draw,#screens.mg-draw *{user-select:none!important;-webkit-user-select:none!important}
@container (max-width:1000px){.mg-qt,.mg-cnt{display:none}.mg-in{padding:0 16px 32px}.mg-bar{margin:0 -16px 16px;padding:12px 16px}}
`;
document.head.append(css);

W.MANAGE = {open, close, toggle, isOpen: () => M.open, busy: () => !!M.busy, judge, analyze, claimable, CIRCLE, _M: M, flushAll};
}
