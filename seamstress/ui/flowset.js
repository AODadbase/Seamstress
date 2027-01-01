// Seamstress · flow simplify（CONTRACT §3）：设置自动保存、组排同步的中转（官方 / 自己的 3 步）、战报发送方式三张卡、
// 剪贴板识别。renderSettings（index.html）的 party / report 两个分支只调这里的 FLOW.party / FLOW.report。
// 依赖 index.html 的全局：api、t、el、SET、draft、toast、swCtl、selCtl、renderSettings、openSettings、curSec、voiceCard、syncDsKey、
// partyText、PARTY、MO、applyDebug、renderDc、loadMoments、setLang、ASK。只在调用时读，所以加载顺序不要紧。
(function () {
'use strict';
const FLOW = window.FLOW = {};
const $s = s => document.querySelector(s);
// SET / draft / LANG / I18N 是 index.html、i18n.js 顶层的 let / const（不在 window 上），按名字读
const S = () => (typeof SET !== 'undefined' ? SET : null);
const DR = () => (typeof draft !== 'undefined' ? draft : null);
const official = () => String((S() && S().official_relay) || '').trim();        // 假设：settings_get 多一个 official_relay（空 = 不可用）
// 与后端 config.relay_url(g) 同一条规则：custom 且 party_relay 非空 → party_relay，否则官方地址（契约 §2）
const ownRelay = g => g.relay_mode === 'custom' && String(g.party_relay || '').trim() ? String(g.party_relay).trim() : '';
const relayMode = g => (official() && !ownRelay(g)) ? 'official' : 'custom';
const relayUrl = g => ownRelay(g) || official();
const dcMode = g => { const m = g.discord_mode || 'webhook'; return m === 'official' && !official() ? 'webhook' : m; };
FLOW.relayUrl = relayUrl; FLOW.official = official;
const hostOf = u => { try { return new URL(u).host; } catch (e) { return String(u || ''); } };
// 2.2 fix（REVIEW-1 S3）：发给朋友的邀请里总带上中转地址。官方模式：朋友保持默认就行；朋友改过中转的话，复制这段话切回 Seamstress，
// 剪贴板识别会提示"改回官方中转"（地址 = 官方中转）。自己的中转：剪贴板识别提示"加入朋友的中转"。
FLOW.inviteText = g => {
  g = g || genG();
  const own = ownRelay(g), off = official();
  if (own) return t('relay2_invite', {u: own});
  return off ? t('relay2_invite_off', {u: off}) : '';
};
const RELAY_ADDR_RE = /^https:\/\/[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.workers\.dev\/?$/i;
const lvl = () => (window.MO && MO.level) ? MO.level() : 'full';
const tokMs = n => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(n)) || 0;

// ======================================================================
// 1. 自动保存：draft 包一层 Proxy，任何 g.x = v（含 discord_hooks 里改一个字段）都排进队列，600ms 无新改动后逐键 settings_patch
// ======================================================================
const WATCHED = Symbol('watched'), RAW = Symbol('raw');
const AS = {pend: new Map(), timer: 0, busy: null, failed: [], state: 'idle'};
const DEBOUNCE = 600;
const same = (a, b) => JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b);
function deep(obj, onChange) {
  return new Proxy(obj, {
    get(t, k) { const v = t[k]; return v && typeof v === 'object' && typeof k === 'string' ? deep(v, onChange) : v; },
    set(t, k, v) { t[k] = v; onChange(); return true; },
    deleteProperty(t, k) { delete t[k]; onChange(); return true; },
  });
}
FLOW.watch = d => {
  if (!d || d[WATCHED]) return d;
  const gen = d.general || {}, mom = d.moments || {};
  const general = new Proxy(gen, {
    get(t, k) { if (k === RAW) return t; const v = t[k]; return v && typeof v === 'object' && typeof k === 'string' ? deep(v, () => queue('general.' + k, () => t[k])) : v; },
    set(t, k, v) { t[k] = v; queue('general.' + k, () => t[k]); return true; },
  });
  const moments = new Proxy(mom, {
    get(t, id) { const m = t[id]; if (!m || typeof m !== 'object' || typeof id !== 'string') return m;
      return new Proxy(m, {set(mm, f, v) { mm[f] = v; queue('moments.' + id + '.' + f, () => mm[f]); return true; }}); },
  });
  return {general, moments, [WATCHED]: true};
};
// 只改一个键。path = "general.<键>" 或 "moments.<场景>.<字段>"；value 可以是取值函数（落盘时才读，拿到最后一次的值）
function queue(path, value) {
  const cur = serverVal(path);
  const v = typeof value === 'function' ? value() : value;
  if (!AS.pend.has(path) && same(v, cur)) return;          // 重画时把同样的值写回去（例如 discord_hooks 复制一份）不算改动
  AS.pend.set(path, value);
  clearTimeout(AS.timer); AS.timer = setTimeout(flush, DEBOUNCE);
}
FLOW.queue = queue;
// R-007 B1（review B-1）：别的模块自己负责保存的键（配乐音量 = music.js 的 volCommit）落盘后，把值悄悄写回 draft：
// 不经过 Proxy（不再排一次保存），并丢掉队列里同一个键可能排着的旧值（不让 600ms 后再用旧值覆盖回去）
FLOW.quiet = (d, path, v) => {
  AS.pend.delete(path);
  const p = path.split('.');
  if (!d || p[0] !== 'general' || p.length !== 2) return;
  const g = d[WATCHED] ? d.general[RAW] : d.general;
  if (g) g[p[1]] = v;
};
FLOW.drop = path => AS.pend.delete(path);
function serverVal(path) {
  const p = path.split('.'); let o = S();
  for (const k of p) { if (o == null) return undefined; o = o[k]; }
  return o;
}
function nested(path, v) { const p = path.split('.'); const out = {}; let o = out; p.slice(0, -1).forEach(k => { o = o[k] = {}; }); o[p[p.length - 1]] = v; return out; }
async function patchOne(path, value) {
  try { return await api('settings_patch', {path, value}); }
  catch (e) {
    // 后端还没有 settings_patch（老版本：未知接口 → KeyError 'settings_patch'）：settings_save 本来就是按键合并，传一个键等价
    if (!/settings_patch/.test(String(e && e.message))) throw e;
    return api('settings_save', nested(path, value));
  }
}
async function flush() {
  clearTimeout(AS.timer); AS.timer = 0;
  if (AS.busy) { await AS.busy; if (!AS.pend.size) return; }
  if (!AS.pend.size) return;
  const items = [...AS.pend].map(([p, v]) => [p, JSON.parse(JSON.stringify((typeof v === 'function' ? v() : v) ?? null))]);
  AS.pend.clear();
  const todo = items.filter(([p, v]) => !same(v, serverVal(p)));
  if (!todo.length) return;
  AS.busy = (async () => {
    const slow = setTimeout(() => saved('saving'), 400);           // < 400ms 不显示"正在保存"（Doherty 阈值，SKILL §5.9）
    let last = null, bad = null;
    for (const [path, value] of todo) {
      try { last = await patchOne(path, value) || last; }
      catch (e) {
        bad = e;
        // 2.2 fix（QA-1 H4）：值本身不对（bad_value / bad_path）→ 重试也没用，不进重试队列，提示一句人话
        if (!(e && (e.code === 'bad_value' || e.code === 'bad_path'))) AS.failed.push([path, value]);
      }
    }
    clearTimeout(slow);
    if (last && last.general) {
      const lang0 = LANG;
      SET = last;
      after(todo.map(x => x[0]), lang0);
    }
    saved(bad ? (bad.code === 'bad_value' || bad.code === 'bad_path' ? 'bad' : 'error') : 'saved');
  })();
  try { await AS.busy; } finally { AS.busy = null; }
}
FLOW.flush = flush;
FLOW.pending = () => AS.pend.size > 0 || !!AS.busy;
// 2.2 fix（REVIEW-1 S2 / QA-1 #4）：窗口关掉 / 退出时防抖里还没发出去的改动。
// takePending()：交出全部待保存的 [path, value] 并清空队列（pywebview 的 closing 事件里由后端取走直接写，见 app._pull_ui_pending）。
// 2.2 fix（QA-2 N4）：中转地址框敲好了还没离开（没触发 change）就关窗口 → 地址像样（https://….workers.dev）才一起存；
// 测不了的地址（要 relay_check）关窗口时来不及测，不存
function addrDraft() {
  const i = document.querySelector('#setbody .fx-addr input'); if (!i || !i.isConnected) return;
  const v = i.value.trim().replace(/\/+$/, ''); const g = genG();
  if (!v || !RELAY_ADDR_RE.test(v + '/')) return;
  if (v !== g.party_relay || g.relay_mode !== 'custom') { setG('party_relay', v); setG('relay_mode', 'custom'); }
}
FLOW.addrDraft = addrDraft;
function takePending() {
  addrDraft();
  clearTimeout(AS.timer); AS.timer = 0;
  const items = [...AS.pend].map(([p, v]) => [p, JSON.parse(JSON.stringify((typeof v === 'function' ? v() : v) ?? null))])
    .filter(([p, v]) => !same(v, serverVal(p)));
  AS.pend.clear();
  // R-007 B1（review S-4）：播放条 / 设置页的配乐音量还没落盘（拖动中、停手 --d-doherty 内）→ 一起交出去
  let vol = [];
  try { vol = window.MUSIC && MUSIC.volTake ? MUSIC.volTake() : []; } catch (e) {}
  for (const it of vol) { const i = items.findIndex(x => x[0] === it[0]); if (i >= 0) items.splice(i, 1); items.push(it); }
  return items;
}
FLOW.takePending = takePending;
// 页面要没了（关窗口、刷新）：fetch 可能来不及，改用 sendBeacon 逐条发 settings_patch（同源，带 Origin）
function beaconFlush() {
  const items = takePending();
  if (!items.length) return 0;
  let n = 0;
  for (const [path, value] of items) {
    const body = new Blob([JSON.stringify({path, value})], {type: 'application/json'});
    try { if (navigator.sendBeacon && navigator.sendBeacon('/api/settings_patch', body)) { n++; continue; } } catch (e) {}
    try { fetch('/api/settings_patch', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({path, value}), keepalive: true}); n++; } catch (e) {}
  }
  return n;
}
FLOW.beaconFlush = beaconFlush;
window.addEventListener('pagehide', beaconFlush);
window.addEventListener('beforeunload', beaconFlush);
// 窗口被隐藏（最小化到托盘、切走）：页面还在，正常 flush（不用等 600ms）
document.addEventListener('visibilitychange', () => { if (document.hidden) { addrDraft(); if (AS.pend.size) flush(); } });
function retry() { const f = AS.failed.splice(0); f.forEach(([p, v]) => AS.pend.set(p, v)); flush(); }
// 与原来 saveSettings() 相同的副作用：战报芯片、调试模式、动效档位、语言、场景卡
function after(paths, lang0) {
  try { renderDc(); } catch (e) {}
  try { applyDebug(); } catch (e) {}
  try { MO.sync(); } catch (e) {}
  try { if (window.THEME) THEME.sync(); } catch (e) {}   // R-007 PR A：general.ui_theme（设置页已经先套上了，这里只对齐）
  try { if (window.LOOK) LOOK.sync(); } catch (e) {}    // round9 PR-2：general.ui_look（配乐屏外观）
  try { if (window.TFRAME) TFRAME.sync(); } catch (e) {}   // 2.2 UI：称号外框（general.title_frame）
  if (paths.some(p => /^moments\.|^general\.(show_|player$|language$)/.test(p))) { try { loadMoments(); } catch (e) {} }
  if (paths.includes('general.language') && SET.general.language && SET.general.language !== lang0) {
    setLang(SET.general.language);
    if ($s('#settings.on')) renderSettings();
  }
}

// 底栏右侧的保存提示（取代"取消 / 保存"按钮）
let savedHide = 0;
function saved(state) {
  const box = $s('#fx-saved'); if (!box) return;
  clearTimeout(savedHide);
  box.dataset.s = state; box.replaceChildren();
  if (state === 'saving') box.append(el('span', 'fx-ld', ''), el('span', null, t('dcx_saving')));
  else if (state === 'saved') {
    box.append(checkSvg(), el('span', null, t('saved')));
    savedHide = setTimeout(() => { box.dataset.s = 'idle'; }, tokMs('--d-hold') || 1600);
  } else if (state === 'error') {
    const r = el('button', 'fx-link', t('dcx_retry')); r.type = 'button'; r.onclick = retry;
    box.append(el('span', null, t('dcx_save_bad')), r);
  } else if (state === 'bad') {                     // 值不对（后端 bad_value）：重试没用，只说一句
    box.dataset.s = 'error';
    box.append(el('span', null, t('dcx_save_bad_value')));
  }
  box.setAttribute('role', 'status');
}
function checkSvg() {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true'); s.classList.add('fx-ck');
  s.innerHTML = '<path d="M3 8.5l3.2 3L13 4.5" pathLength="1"/>';
  return s;
}
// 设置弹窗里的一句话提示（toast 在模态框下面看不见）：底栏左侧，一次一条
let noteHide = 0;
function note(msg, kind, act, sticky) {      // sticky：不自动收起（"正在连接"这种由调用方收起）
  if (!$s('#settings.on')) { toast(msg, kind === 'err', act); return; }
  const n = $s('#fx-note'); if (!n) return;
  clearTimeout(noteHide);
  n.replaceChildren(el('span', null, msg)); n.dataset.k = kind || 'ok'; n.classList.add('on');
  if (act) { const b = el('button', 'fx-link', act.label); b.type = 'button'; b.onclick = () => { n.classList.remove('on'); act.run(); }; n.append(b); }
  if (!sticky) noteHide = setTimeout(() => n.classList.remove('on'), act ? tokMs('--d-toast-act') || 5000 : tokMs('--d-toast') || 2400);
}
FLOW.note = note;

// ---------- 小工具 ----------
async function copy(txt) {
  try { await navigator.clipboard.writeText(txt); return true; }
  catch (e) { const ta = el('textarea'); ta.value = txt; ta.style.cssText = 'position:fixed;opacity:0'; document.body.append(ta); ta.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch (e2) {} ta.remove(); return ok; }
}
// 按钮的加载态：宽度不变，文字换成穿针（> 400ms 才出现，CSS animation-delay），aria-busy，不能重复点
function busy(b, on) {
  if (!b) return;
  if (on) { b.style.minWidth = b.offsetWidth + 'px'; b.setAttribute('aria-busy', 'true'); b.disabled = true; b.classList.add('fx-busy'); }
  else { b.removeAttribute('aria-busy'); b.disabled = false; b.classList.remove('fx-busy'); b.style.minWidth = ''; }
}
function btn(label, cls, fn) { const b = el('button', 'btn' + (cls ? ' ' + cls : ''), label); b.type = 'button'; if (fn) b.onclick = fn; return b; }
function status(kind, text) {      // kind: ok | wait | err | warn | idle
  const s = el('div', 'fx-st'); s.dataset.k = kind;
  s.append(kind === 'wait' ? el('span', 'fx-ld') : el('span', 'dot'), el('span', null, text));
  s.setAttribute('role', kind === 'err' ? 'alert' : 'status');
  return s;
}
// 面板换内容：旧的直接拿掉，新的 opacity + 6px 上移进入（SKILL §5.5 面板切换；lite 只淡入；off 瞬时）
function swapIn(node) {
  const L = lvl(); if (L === 'off' || !node.animate) return;
  const D = (window.MO && MO.D) || {}, EC = (window.MO && MO.EC) || {};
  node.animate(L === 'full' ? [{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: L === 'full' ? (D.base || 220) : (D.lite || 150), easing: EC.out || 'ease-out'});
}
const genG = () => (DR() && DR().general) || (S() && S().general) || {};
function setG(k, v) {
  const d = DR() && DR().general; if (d) d[k] = v;     // 不直接改 SET：SET 是"服务器上的值"，落盘时拿它比较有没有变
  queue('general.' + k, v);                // draft 被 shell.js 换成没包 Proxy 的对象时也照样排队
}
FLOW.setG = setG;

// ======================================================================
// 2. 组排同步 › 中转
// ======================================================================
const RELAY = {open: false, status: 'idle', token: '', step: '', err: '', reason: '', message: '', detail: '', manual: false, did1: false, did2: false, paint: null, test: ''};
// 组排页（party.js 的 render() 里调一次，挂在"设置中转"那块后面）：同一个提示；PARTY.relay_split 变了由 FLOW.onState 刷新
FLOW.partySplit = anchor => {
  anchor = anchor || document.querySelector('#pt .pt-setup');
  if (!anchor || !anchor.parentNode) return;
  let box = anchor.parentNode.querySelector(':scope > .fx-psplit');
  const on = !!(typeof PARTY !== 'undefined' && PARTY && PARTY.enabled && PARTY.relay_split) && !!S();
  const key = on ? relayMode(genG()) + '|' + relayUrl(genG()) + '|' + LANG : '';
  if (!on) { if (box) box.remove(); return; }
  if (box && box.dataset.key === key) return;
  if (!box) { box = el('section', 'fx-psplit'); anchor.after(box); }
  box.dataset.key = key;
  box.replaceChildren(splitNote(genG()));
  // party.js 的 render() 会把页面里所有 [data-k] 的文字换成 t(data-k)：状态行的 data-k 改名，免得被冲掉
  box.querySelectorAll('[data-k]').forEach(e => { e.dataset.fk = e.dataset.k; e.removeAttribute('data-k'); });
};
FLOW.party = (sec, g, ctx) => {
  const {card, row, sw} = ctx;
  row(t('party_sync'), sw('party_sync'), t('party_sync_d'));
  // REVIEW-1 视觉 5：开关开着、但还没组上排时不写"未开启"（挨着打开的开关很矛盾）→ "还没组排"
  const pOn = !!(PARTY && PARTY.enabled);
  const st = el('div', 'status'); st.append(el('span', 'dot'), el('span', null, g.party_sync && !pOn ? t('party_st_idle') : partyText(PARTY)));
  st.classList.toggle('on', !!(PARTY && (PARTY.role === 'leader' || PARTY.role === 'follower')));
  // 2.2 fix S3：组排状态下面写清现在连的是哪个中转；客户端里有队友、中转房间里却只有自己 → 多半两边中转不一样，给一键处理
  const using = relayMode(g) === 'official' ? t('relay2_using_off') : t('relay2_using_at', {x: hostOf(relayUrl(g)) || '—'});
  const sr = row(t('party_status', {x: ''}).replace(/[:：]\s*$/, ''), st, using);
  if (PARTY && PARTY.relay_split) sr.after(splitNote(g));
  // ---- 中转 ----
  const box = card(); box.classList.add('fx-relay');
  const host = el('div', 'fx-relay-in'); box.append(host);
  RELAY.paint = () => { if (host.isConnected) paintRelay(host, g); };
  paintRelay(host, g, true);
  // 2.0.2 组排玩法开关（plan 1019；SHELL_KEYS set_*）
  card();
  const betRow = row(t('set_bets_enabled'), sw('bets_enabled'), t('set_bets_enabled_d'));
  betsMiniRow(row, sw, g, betRow);
  row(t('set_loan_confirm'), sw('loan_confirm'), t('set_loan_confirm_d'));
  row(t('set_share_balance'), sw('share_balance'), t('set_share_balance_d'));
  row(t('set_debrief_auto'), sw('debrief_auto'), t('set_debrief_auto_d'));
};
// R-007 D1：押注小窗（选人时弹出）——「组排时开启押注」的子项：押注关着就置灰（tooltip 说原因）；右边「预览位置」+「恢复默认位置」
function betsMiniRow(row, sw, g, betRow) {
  const ctl = sw('bets_mini');
  const acts = el('div', 'fx-acts');
  const pv = btn(t('set_bets_mini_preview'), '', async () => {
    const ok = await api('bets_mini_preview').catch(() => false);
    note(t(ok ? 'ov_preview_ok' : 'ov_preview_bad'), ok ? 'ok' : 'err');
  });
  const rs = btn(t('set_bets_mini_reset'), 'ghost', async () => {
    const ok = await api('bets_mini_reset_pos').catch(() => false);
    if (ok) note(t('set_bets_mini_reset_ok'), 'ok');
  });
  acts.append(pv, rs, ctl);
  const r = row(t('set_bets_mini'), acts, t('set_bets_mini_d'));
  r.classList.add('fx-sub'); r.dataset.id = 'bets_mini';
  const paint = () => {
    const off = !g.bets_enabled;
    r.classList.toggle('dim', off);
    r.title = off ? t('set_bets_mini_off') : '';
    for (const i of r.querySelectorAll('input,button')) i.disabled = off;
  };
  const bi = betRow && betRow.querySelector('input');
  if (bi) bi.addEventListener('change', paint);
  paint();
  return r;
}
// 2.2 fix R2-S3：客户端里有队友、中转房间里只有自己 ≥ 30 秒。可能是队友没装 / 没开 Seamstress，也可能是用了另一个中转——
// 文案两种都说；设置页和组排页（FLOW.partySplit）用同一块
function splitNote(g) {
  const w = el('div', 'fx-split');
  const mode = relayMode(g), off = official();
  w.append(status('warn', t('relay2_split2')));
  const a = el('div', 'fx-acts');
  const inv = FLOW.inviteText(g);
  if (inv) a.append(btn(t('relay2_split_copy'), 'fill', async () => { await copy(inv); note(t('relay2_copied')); }));
  if (mode === 'custom' && off) a.append(btn(t('relay2_use_official'), 'ghost', async () => {
    setG('relay_mode', 'official'); RELAY.open = false; await flush();
    if ($s('#settings.on')) renderSettings(); else { note(t('clip_relay_ok')); FLOW.partySplit(); } }));
  w.append(a);
  return w;
}
function paintRelay(host, g, first) {
  host.replaceChildren();
  const off = official(), mode = relayMode(g);
  const head = el('div', 'fr fx-rhead'); const lb = el('div', 'lb');
  head.append(lb); host.append(head);
  if (mode === 'official') {
    lb.append(el('b', null, t('relay2_title')));
    const s = status('ok', t('relay2_official_on')); lb.append(s, el('small', null, t('relay2_official_d')));
  } else {
    lb.append(el('b', null, t('relay2_title')));
    lb.append(ownRelay(g) ? status('ok', t('relay2_using_own') + ' · ' + hostOf(ownRelay(g))) : status('idle', t('relay_none')));
    lb.append(el('small', null, off ? t('relay2_own_d') : t('relay2_official_off') + ' ' + t('relay2_own_d')));
    if (off) head.append(btn(t('relay2_use_official'), 'ghost', () => { setG('relay_mode', 'official'); RELAY.open = false; flush(); RELAY.paint(); }));
  }
  // "用自己的中转"：官方可用时折叠；官方不可用时直接展开
  const openable = !!off;
  const isOpen = !openable || RELAY.open || mode === 'custom';
  if (openable && mode === 'official') {
    const tg = btn(t('relay2_own_toggle'), 'ghost fx-disc'); tg.setAttribute('aria-expanded', String(isOpen));
    tg.prepend(el('i', 'fx-chev')); tg.onclick = () => { RELAY.open = !RELAY.open; RELAY.paint(); };
    host.append(tg);
  }
  if (!isOpen) return;
  const own = el('div', 'fx-own'); host.append(own);
  if (!first) swapIn(own);
  // 已有地址（朋友发来的 / 自己部署的）
  const ar = el('div', 'fr col fx-addr'); const al = el('div', 'lb');
  al.append(el('b', null, t('relay2_addr')), el('small', null, t('relay2_addr_d'))); ar.append(al);
  const line = el('div', 'inl');
  const i = el('input', 'field'); i.value = g.party_relay || ''; i.placeholder = t('party_relay_ph'); i.spellcheck = false; i.autocomplete = 'off';
  i.setAttribute('aria-label', t('relay2_addr'));
  const tb = btn(t('relay2_test'), 'ghost');
  const res = el('div', 'fx-msg');
  // 2.2 fix（REVIEW-1 S8）：敲的时候只是草稿；离开输入框 / 回车（change）时地址像样（https://….workers.dev）或测得通才保存，
  // 不然在框下面说一句，不保存（组排模块不会去连半截地址）。清空且有官方中转 → 回到官方
  i.oninput = () => { res.textContent = ''; cp.disabled = !i.value.trim(); };
  i.onchange = async () => {
    const v = i.value.trim().replace(/\/+$/, '');
    if (!v) { setG('party_relay', ''); setG('relay_mode', official() ? 'official' : 'custom'); setTimeout(() => RELAY.paint && RELAY.paint(), 0); return; }
    let good = RELAY_ADDR_RE.test(v + '/');
    if (!good && /^https:\/\/[^\s/]+$/i.test(v)) good = await api('relay_check', {url: v}).catch(() => false);
    if (!good) { res.dataset.k = 'err'; res.textContent = t('relay2_addr_bad'); return; }
    if (v !== g.party_relay || g.relay_mode !== 'custom') { setG('party_relay', v); setG('relay_mode', 'custom'); }
    setTimeout(() => RELAY.paint && RELAY.paint(), 0);
  };
  tb.onclick = async () => {
    const u = i.value.trim(); if (!u) { res.dataset.k = 'err'; res.textContent = t('relay_none'); return; }
    busy(tb, true); res.textContent = '';
    const ok = await api('relay_check', {url: u}).catch(() => false);
    busy(tb, false); res.dataset.k = ok ? 'ok' : 'err'; res.textContent = t(ok ? 'relay2_test_ok' : 'relay2_test_bad');
  };
  // 没有地址时不是强调样式、也点不了（REVIEW-1 视觉 3）
  const cp = btn(t('relay2_invite_btn'), RELAY.status === 'done' ? 'fill' : 'ghost');
  cp.disabled = !i.value.trim();
  cp.onclick = async () => {
    const u = i.value.trim(); if (!u) { res.dataset.k = 'err'; res.textContent = t('relay_none'); return; }
    await copy(t('relay2_invite', {u})); note(t('relay2_copied'));
  };
  line.append(i, tb, cp); ar.append(line, res); own.append(ar);
  // 3 步部署
  const steps = el('ol', 'fx-steps'); own.append(steps);
  const done = RELAY.status === 'done';
  const step = (n, title, desc, state) => {
    const li = el('li', 'fx-step'); li.dataset.s = state;
    const num = el('span', 'fx-num'); num.append(el('b', null, String(n)), checkSvg());
    const b = el('div', 'fx-sb'); b.append(el('b', null, title)); if (desc) b.append(el('div', 'fx-sd', desc));
    li.append(num, b); steps.append(li); return b;
  };
  const s1 = step(1, t('relay2_s1'), t('relay2_s1_d'), RELAY.did1 || RELAY.did2 || done ? 'done' : 'now');
  const o1 = btn(t('relay2_s1_btn') + ' ↗', '', () => { api('relay_open', {page: 'signup'}).catch(() => {}); RELAY.did1 = true; RELAY.paint(); });
  s1.append(el('div', 'fx-acts')); s1.lastChild.append(o1);
  const s2 = step(2, t('relay2_s2'), null, RELAY.did2 || done ? 'done' : (RELAY.did1 ? 'now' : 'todo'));
  // Cloudflare 页面上的按钮名（英文原文，不翻译）：一行三个，箭头跟在前一个后面，不在箭头处断行
  const kb = el('div', 'fx-sd', t('relay2_s2_d')); const chips = el('div', 'fx-chips');
  ['Continue to summary', 'Create Token', 'Copy'].forEach((x, k) => { const c = el('span', 'fx-chip'); if (k) c.append(el('span', 'fx-arr', '→')); c.append(el('span', 'fx-kbd', x)); chips.append(c); });
  s2.append(kb, chips);
  const o2 = btn(t('relay2_s2_btn') + ' ↗', RELAY.did1 && !RELAY.did2 ? 'fill' : '', () => {
    api('relay_open', {page: 'token'}).catch(() => {}); RELAY.did2 = true; if (RELAY.status === 'idle' || RELAY.status === 'err') RELAY.status = 'wait'; RELAY.paint(); });
  s2.append(el('div', 'fx-acts')); s2.lastChild.append(o2);
  const s3 = step(3, t('relay2_s3'), t('relay2_s3_d'), done ? 'done' : (RELAY.did2 || RELAY.status !== 'idle' ? 'now' : 'todo'));
  const area = el('div', 'fx-s3'); s3.append(area);
  if (RELAY.status === 'wait') area.append(status('wait', t('relay2_wait')));
  else if (RELAY.status === 'deploying') area.append(status('wait', RELAY.token ? t('relay2_got', {x: RELAY.token.slice(-4)}) + ' · ' + t('relay_step_' + (RELAY.step || 'account')) : t('relay_step_' + (RELAY.step || 'account'))));
  else if (RELAY.status === 'done') { area.append(status('ok', t('relay2_done'))); }
  else if (RELAY.status === 'err') {
    const es = status('err', relayErr(RELAY));
    if (RELAY.detail) es.title = RELAY.detail;                 // 原始错误只放在悬停提示里（REVIEW-1 S5）
    area.append(es);
    const acts = el('div', 'fx-acts'); area.append(acts);
    if (TOKEN_BAD.includes(RELAY.reason || RELAY.err)) {
      // 2.2 fix（REVIEW-1 S6）：令牌本身不行 → 拿同一个令牌重试没用：主按钮换成"重新打开令牌页"，丢掉这个令牌
      acts.append(btn(t('relay2_reopen_token') + ' ↗', 'fill', () => {
        RELAY.token = ''; api('relay_open', {page: 'token'}).catch(() => {}); Object.assign(RELAY, {status: 'wait', err: '', reason: '', message: '', detail: ''}); RELAY.paint(); }));
    } else if (RELAY.token) acts.append(btn(t('relay2_redeploy'), 'fill', () => deploy(RELAY.token)));
  }
  // 手动粘贴（剪贴板读不到时的退路）
  const man = btn(t('relay2_manual'), 'ghost fx-disc'); man.prepend(el('i', 'fx-chev')); man.setAttribute('aria-expanded', String(RELAY.manual));
  man.onclick = () => { RELAY.manual = !RELAY.manual; RELAY.paint(); };
  if (RELAY.status !== 'deploying' && RELAY.status !== 'done') area.append(man);
  if (RELAY.manual && RELAY.status !== 'deploying' && RELAY.status !== 'done') {
    const ml = el('div', 'inl fx-man');
    const tk = el('input', 'field'); tk.type = 'password'; tk.autocomplete = 'off'; tk.placeholder = t('relay2_token_ph'); tk.setAttribute('aria-label', t('relay2_token_ph'));
    const go = btn(t('relay2_deploy'), 'fill');
    go.onclick = () => { const v = tk.value.trim(); if (v.length < 20) { Object.assign(RELAY, {status: 'err', err: 'bad_token', reason: 'bad_token', message: '', detail: ''}); RELAY.paint(); return; } deploy(v); };
    tk.onkeydown = e => { if (e.key === 'Enter') go.click(); };
    ml.append(tk, go); area.append(ml);
  }
}
const TOKEN_BAD = ['bad_token', 'token_expired', 'no_account'];
// 2.2 fix（REVIEW-1 S5 / QA-1 #2）：后端 relay_state 的 message（relay_deploy.explain 的人话：邮箱没验证 / 子域 / Worker 满了 / 过期…）优先；
// 没有才按错误码翻；都不认识 → 一句通用的话（原始错误不进正文，在悬停提示里）
function relayErr(R) {
  if (R.message) return R.message;
  const M = {bad_token: () => t('relay2_err_bad_token'), no_account: () => t('relay2_err_no_account'), network: () => t('relay2_err_network')};
  const c = R.reason || R.err;
  return M[c] ? M[c]() : t('relay2_err_generic');
}
async function deploy(token) {
  if (RELAY.status === 'deploying') return;
  Object.assign(RELAY, {status: 'deploying', token, step: 'account', err: '', reason: '', message: '', detail: '', manual: false});
  RELAY.paint && RELAY.paint();
  try { await api('relay_deploy', {token}); }
  catch (e) { Object.assign(RELAY, {status: 'err', err: e.code || 'api', reason: '', message: '', detail: e.message}); RELAY.paint && RELAY.paint(); return; }
  const poll = async () => {
    let j; try { j = await api('relay_state'); } catch (e) { j = {active: false, error: 'network'}; }
    if (j.active) { RELAY.step = j.step || RELAY.step; RELAY.paint && RELAY.paint(); setTimeout(poll, 600); return; }
    if (j.error) { Object.assign(RELAY, {status: 'err', err: j.error, reason: j.reason || '', message: j.message || '', detail: j.detail || ''}); RELAY.paint && RELAY.paint(); return; }
    RELAY.status = 'done'; RELAY.token = '';
    setG('party_relay', j.url); setG('relay_mode', 'custom'); setG('party_sync', true);
    await flush();
    RELAY.paint && RELAY.paint();
  };
  poll();
}
// 组排页（party.js）也能直接打开这一块：openRelaySetup({token?})
async function openRelaySetup(o) {
  RELAY.open = true;
  if (o && o.token) RELAY.token = o.token;
  await openSettings('party');
  const own = $s('#setbody .fx-own'); if (own) own.scrollIntoView({block: 'start', behavior: lvl() === 'full' ? 'smooth' : 'auto'});
  if (o && o.token) deploy(o.token);
}
window.openRelaySetup = FLOW.openRelaySetup = openRelaySetup;

// ======================================================================
// 3. 战报 › 发送方式（三张卡）
// ======================================================================
const OFF = {status: 'idle', verifier: '', by: '', t0: 0, timer: 0, err: '', channels: null, chErr: '', chLoading: false, paint: null,
             pend: undefined, fresh: false};     // pend：后端记的"等管理员"待办（undefined = 还没问过后端）；fresh：刚连上（显示"不是这个服务器？"）
const BOT = {status: 'idle', res: null, err: '', guild: '', paint: null, auto: false};
// 发给管理员后等他点链接：待办（verifier + 开始时间，1 小时）存在后端（2.2 fix R2-S4：打包版的 WebView 不一定保留 localStorage）
const POLL_FATAL = ['bad_verifier', 'official_not_enabled', 'no_relay', 'old_relay', 'bad_state', 'expired'];   // QA-2 N1：再等也没用
// 没配过任何发送方式的人（REVIEW-1 建议 1）：官方中转可用时默认就是官方机器人（推荐那张卡）
const untouched = g => (g.discord_mode || 'webhook') === 'webhook' && !(g.discord_hooks || []).some(h => h && h.url) && !g.discord_webhook
  && !g.discord_bot_token && !g.discord_link_key;
FLOW.report = (sec, g, ctx) => {
  const {card, row, sw} = ctx;
  if (official() && untouched(g)) g.discord_mode = 'official';
  sec.append(el('div', 'ghd', t('dcx_head')));
  const opts = el('div', 'fx-opts'); opts.setAttribute('role', 'radiogroup'); opts.setAttribute('aria-label', t('dcx_head'));
  sec.append(opts);
  const panel = el('div', 'fx-panel'); sec.append(panel);
  const OPTS = [
    {m: 'webhook', title: t('dcx_wh'), tag: 'Webhook', get: t('dcx_wh_get'), need: t('dcx_wh_need')},
    {m: 'official', title: t('dcx_off'), tag: t('dcx_off_tag'), rec: true, get: t('dcx_off_get'), need: t('dcx_off_need'), soon: !official()},
    {m: 'bot', title: t('dcx_bot'), tag: t('dcx_bot_tag'), get: t('dcx_bot_get'), need: t('dcx_bot_need')},
  ];
  const paintOpts = () => {
    const cur = dcMode(g);
    opts.querySelectorAll('.fx-opt').forEach(b => { const on = b.dataset.m === cur; b.classList.toggle('on', on); b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1; });
  };
  const pick = (m, focus) => {
    if (dcMode(g) === m) return;
    g.discord_mode = m; paintOpts(); paintPanel(); if (focus) opts.querySelector(`[data-m=${m}]`).focus();
  };
  OPTS.forEach(o => {
    const b = el('button', 'fx-opt'); b.type = 'button'; b.dataset.m = o.m; b.setAttribute('role', 'radio');
    const dot = el('span', 'fx-dot'); dot.append(el('i'));
    const bd = el('span', 'fx-ob');
    const h = el('span', 'fx-oh'); h.append(el('b', null, o.title), el('span', 'fx-tag', o.tag));
    if (o.soon) h.append(el('span', 'fx-tag soon', t('dcx_soon'))); else if (o.rec) h.append(el('span', 'fx-tag rec', t('dcx_rec')));
    const dl = el('span', 'fx-dl');
    dl.append(el('span', 'dt', t('dcx_get_l')), el('span', 'dd', o.get), el('span', 'dt', t('dcx_need_l')), el('span', 'dd', o.need));
    bd.append(h, dl); b.append(dot, bd);
    if (o.soon) { b.disabled = true; b.setAttribute('aria-disabled', 'true'); b.title = t('dcx_soon'); }
    b.onclick = () => pick(o.m);
    b.onkeydown = e => {
      const k = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key]; if (!k) return;
      e.preventDefault(); const live = OPTS.filter(x => !x.soon).map(x => x.m);
      const i = live.indexOf(dcMode(g)); pick(live[(i + k + live.length) % live.length], true);
    };
    opts.append(b);
  });
  const paintPanel = first => {
    panel.replaceChildren();
    const m = dcMode(g);
    const sub = el('div', 'fx-sub'); panel.append(sub);
    const mk = rowsIn(sub);
    if (m === 'webhook') webhookPanel(sub, g, mk);
    else if (m === 'official') officialPanel(sub, g, mk);
    else botPanel(sub, g, mk);
    if (!first) swapIn(sub);
  };
  paintOpts(); paintPanel(true);
  // ---- 战报内容 ----
  sec.append(el('div', 'ghd', t('dcx_content')));
  card();
  OFF.reportSw = sw('discord_report');
  row(t('dc_report'), OFF.reportSw, t('dc_report_d'));
  row(t('dc_enemy'), sw('discord_enemy'), t('dc_enemy_d'));
  row(t('set_discord_radar'), sw('discord_radar'), t('set_discord_radar_d'));
  row(t('set_discord_coins'), sw('discord_coins'), t('set_discord_coins_d'));
  row(t('set_fame_announce'), sw('fame_announce'), t('set_fame_announce_d'));
  fameCloudRow(g, row);
  row(t('set_dc_ai'), swCtl(() => g.discord_comments !== 'off', v => g.discord_comments = v ? 'on' : 'off'), t('set_dc_ai_d'));
  // AI 战报短评：DeepSeek 写每人一句（和 AI 语音共用密钥 / 每日上限）。开着才显示密钥框；没有密钥 = 句子池
  const aiKey = el('input', 'field ds-key'); aiKey.type = 'password'; aiKey.autocomplete = 'off'; aiKey.spellcheck = false;
  aiKey.value = g.ai_deepseek_key || ''; aiKey.placeholder = 'sk-…'; aiKey.setAttribute('aria-label', t('vc_ai_ds_key'));
  const aiNote = el('small', 'vc-ai-st warn');
  const paintAiGen = () => { keyRow.hidden = !g.report_ai_comments;
    aiNote.textContent = g.report_ai_comments && !String(g.ai_deepseek_key || '').trim() ? t('set_dc_ai_gen_nokey') : ''; };
  aiKey.oninput = () => { g.ai_deepseek_key = aiKey.value.trim(); syncDsKey(aiKey); paintAiGen(); };
  const genRow = row(t('set_dc_ai_gen'), swCtl(() => !!g.report_ai_comments, v => { g.report_ai_comments = v; paintAiGen(); }), t('set_dc_ai_gen_d'));
  genRow.id = 'dc-ai-gen';
  const keyRow = row(t('vc_ai_ds_key'), null, t('vc_ai_ds_key_d') + ' '); keyRow.classList.add('col', 'dc-ai-key');
  const kl = el('a', 'vc-link', t('vc_ai_ds_link')); kl.href = 'https://platform.deepseek.com/api_keys'; kl.target = '_blank'; kl.rel = 'noopener noreferrer';
  keyRow.querySelector('.lb small').append(kl); keyRow.append(aiKey, aiNote);
  // 上一局 AI 短评的结果 + 「试写一次」（拿最近一局的副本写，不发 Discord，计入每日 AI 次数）；原因和 AI 语音同一套 vc_ai_e_*
  const why = c => typeof aiErr === 'function' ? aiErr(c) : t('vc_ai_e_error');
  const aiLast = el('small', 'vc-last'); aiLast.setAttribute('aria-live', 'polite');
  const aiRes = el('small', 'vc-res'); aiRes.setAttribute('aria-live', 'polite');
  const aiTb = el('button', 'btn', t('set_dc_ai_test')); aiTb.type = 'button';
  const paintLast = r => {
    aiLast.textContent = !r || !r.code ? '' : r.why ? t('set_dc_ai_last_fb', {x: why(r.why)})
      : t('set_dc_ai_last_ok', {n: r.n || 0, of: r.of || r.n || 0});
  };
  api('ai_comments_last').then(paintLast, () => paintLast(null));
  aiTb.onclick = async () => {
    aiTb.disabled = true; aiTb.setAttribute('aria-busy', 'true'); aiRes.textContent = t('vc_ai_testing');
    const r = await api('ai_comments_test', {general: {...g}})
      .catch(e => ({ok: false, error: e.code || e.message}));
    aiTb.disabled = false; aiTb.removeAttribute('aria-busy');
    if (r && r.ok) aiRes.textContent = t('set_dc_ai_test_ok', {n: r.n || 0, of: r.of || 0, x: LANG === 'zh' ? r.zh : r.en});
    else if (r && r.error === 'no_game') aiRes.textContent = t('set_dc_ai_test_nogame');
    else aiRes.textContent = t('vc_ai_test_bad', {x: why(r && r.error)});
  };
  const tbw = el('div', 'inl'); tbw.append(aiTb);
  keyRow.append(aiLast, tbw, aiRes);
  paintAiGen();
  aliasRow(g, row);      // 自定义代称（comment_alias，只存本机设置）
  row(t('set_dc_ach'), swCtl(() => g.discord_achievements !== 'off', v => g.discord_achievements = v ? 'button' : 'off'), t('set_dc_ach_d'));
  row(t('set_dc_layout'), selCtl([['wide', t('dc_layout_wide')], ['tall', t('dc_layout_tall')]], g.discord_card_layout || 'wide', v => g.discord_card_layout = v), t('set_dc_layout_d'));
};
// 2.5.0 离线称号：开关（没选过 = 官方中转开、自部署关）+ 一行状态：关掉后「已停止显示」；被占用时给诊断码和复制按钮。
// 关掉只是停止显示（中转上留一把钥匙的哈希到过期，防别人抢占），文案不说"已删除"（PM 12-21）。
// 和后端 config.relay_mode_of 同一口径：relay_mode 没选过 → 填了 party_relay 就当自部署
const relayModeOf = g => ['official', 'custom'].includes(g.relay_mode) ? g.relay_mode : (String(g.party_relay || '').trim() ? 'custom' : 'official');
const fameCloudOn = g => g.fame_cloud == null ? relayModeOf(g) !== 'custom' : !!g.fame_cloud;
function fameCloudRow(g, row) {
  const st = el('small', 'vc-ai-st fc-st'); st.setAttribute('aria-live', 'polite');
  const cp = el('button', 'fx-link fc-copy', t('fc_copy')); cp.type = 'button'; cp.hidden = true;
  let code = '', touched = false, seq = 0;
  cp.onclick = async () => { if (code && await copy(code)) note(t('fc_copied')); else note(t('dcx_cmd_copy_fail'), 'err'); };
  const paint = v => {
    const on = fameCloudOn(g);
    code = on && v && v.status === 'claimed' ? String(v.code || '') : '';
    st.classList.toggle('warn', !!code);
    st.textContent = code ? t('fc_claimed') : (!on && touched ? t('fc_off') : '');
    cp.hidden = !code;
  };
  const refresh = async () => { const my = ++seq; let v = null; try { v = await api('fame_cloud_view'); } catch (e) { v = null; } if (my === seq) paint(v); };
  const r = row(t('set_fame_cloud'), swCtl(() => fameCloudOn(g), v => { g.fame_cloud = v; touched = true; paint(null); setTimeout(refresh, 3000); }), t('set_fame_cloud_d'));
  r.classList.add('fc-row');
  r.querySelector('.lb').append(st, cp);
  refresh();
  return r;
}
// 自定义代称（2027-01-01）：一个「打得菜」的圈内说法，短评里后段数据确实差的人一局最多被说一次；加重英雄最多 3 个。
// 和后端 comment_alias.term_problem 同一套字符 / 长度规则（敏感词只在后端查：不合格的词存的时候就清掉；认不出的英雄也丢掉）。
// 默认关，只存这台电脑；只进软件里的战报和自己的 Webhook / 自带机器人，官方机器人的服务器只认那个服务器的 /代称
const ALIAS_RE = /^[A-Za-z0-9_\-\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]{1,8}$/, ALIAS_LETTER_RE = /[A-Za-z\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
function aliasRow(g, row) {
  const cur = () => (g.comment_alias && typeof g.comment_alias === 'object') ? g.comment_alias : {on: false, term: '', heavy: []};
  const term = el('input', 'field al-term'); term.maxLength = 8; term.spellcheck = false; term.autocomplete = 'off';
  term.value = cur().term || ''; term.placeholder = t('set_alias_term_ph'); term.setAttribute('aria-label', t('set_alias_term'));
  const heavy = el('input', 'field al-heavy'); heavy.spellcheck = false; heavy.autocomplete = 'off';
  heavy.value = (cur().heavy || []).join(', '); heavy.placeholder = t('set_alias_heavy_ph'); heavy.setAttribute('aria-label', t('set_alias_heavy'));
  const note = el('small', 'vc-ai-st warn'); note.setAttribute('aria-live', 'polite');
  let box = null;
  const paint = () => {
    const a = cur();
    if (box) box.hidden = !a.on;
    const n = [...a.term].length, cjk = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/.test(a.term);
    note.textContent = !a.on ? '' : !a.term ? t('set_alias_empty')
      : !(ALIAS_RE.test(a.term) && ALIAS_LETTER_RE.test(a.term) && n >= 2 && (cjk || n >= 3)) ? t('set_alias_bad') : '';
  };
  const set = patch => { g.comment_alias = {...cur(), ...patch}; paint(); };
  term.oninput = () => set({term: term.value.trim()});
  heavy.oninput = () => set({heavy: heavy.value.split(/[,，、]/).map(x => x.trim()).filter(Boolean).slice(0, 3)});
  row(t('set_alias'), swCtl(() => !!cur().on, v => set({on: v})), t('set_alias_d'));
  box = row(t('set_alias_term'), null, t('set_alias_term_d')); box.classList.add('col', 'al-row');
  box.append(term, heavy, note);
  paint();
}
// 面板里自己的 card / row（voiceCard 用同样的签名）
function rowsIn(host) {
  let box = null;
  const card = () => { box = el('div', 'scard'); host.append(box); return box; };
  const row = (label, ctl, desc) => {
    if (!box) card();
    const r = el('div', 'fr'); const l = el('div', 'lb'); l.append(el('b', null, label)); if (desc) l.append(el('small', null, desc));
    r.append(l); if (ctl) r.append(ctl); box.append(r); return r;
  };
  return {card, row};
}
// 2026-12-19：连官方中转前要先 /ping（连不上会自动重试，最长约 12 秒）。超过 1.2 秒还没回 → 在底部说一句"正在连接"，
// 用户知道不是卡死（按钮本身是穿针的加载态，宽度不变、不能重复点）
function slowHint(p) {
  let shown = false;
  const tm = setTimeout(() => { shown = true; note(t('dcx_relay_connecting'), 'ok', null, true); }, 1200);
  return Promise.resolve(p).finally(() => {
    clearTimeout(tm);
    const n = $s('#fx-note');        // 连上 / 失败了：收起"正在连接"（后面的结果提示会自己再弹出来）
    if (shown && n && n.textContent === t('dcx_relay_connecting')) n.classList.remove('on');
  });
}
// opts.fallback：make() 既没返回也没报错时用的错误码（官方入口 = relay_unreachable）；不给 = 调用方自己已经提示过（自带机器人的 botLinks）。
// opts.hint：要连官方中转的入口才显示"正在连接 Seamstress 服务器…"
function adminBtn(make, doneMsg, opts = {}) {
  const b = btn(t('dcx_admin'), 'ghost');
  b.onclick = async () => { busy(b, true); let txt = '', err = '';
    try { txt = await (opts.hint ? slowHint(make()) : make()); } catch (e) { err = String((e && e.message) || ''); }
    busy(b, false);
    if (!txt) { if (err || opts.fallback) note(dcErr(err || opts.fallback), 'err'); return; }
    await copy(txt); note(doneMsg); };
  return b;
}
// ---------- Webhook ----------
function webhookPanel(host, g, {card, row}) {
  g.discord_hooks = (g.discord_hooks || []).map(h => ({...h}));
  const hb = card(); hb.classList.add('hooks');
  const hh = el('div', 'fr col'); const hl = el('div', 'lb'); hl.append(el('b', null, t('dc_hooks')), el('small', null, t('dc_hooks_d'))); hh.append(hl); hb.append(hh);
  const list = el('div', 'hooklist'); hh.append(list);
  const drawHooks = () => {
    list.innerHTML = '';
    if (!g.discord_hooks.length) list.append(el('div', 'hookempty', t('dc_hooks_none')));
    g.discord_hooks.forEach((h, idx) => {
      const r = el('div', 'hookrow' + ((g.discord_target || (g.discord_hooks[0] || {}).name) === h.name ? ' on' : ''));
      const star = el('button', 'hookstar', '★'); star.title = t('dc_hook_default'); star.type = 'button';
      star.onclick = () => { g.discord_target = h.name; drawHooks(); };
      const nm = el('input', 'field nm'); nm.value = h.name || ''; nm.placeholder = t('dc_hook_name');
      nm.oninput = () => { const was = h.name; h.name = nm.value.trim(); if (g.discord_target === was) g.discord_target = h.name; };
      const u = el('input', 'field'); u.type = 'password'; u.autocomplete = 'off'; u.value = h.url || ''; u.placeholder = 'https://discord.com/api/webhooks/…';
      u.oninput = () => h.url = u.value.trim();
      const tb = btn(t('dc_test'), 'ghost');
      tb.onclick = async () => {
        if (!h.url) { note(t('dc_none'), 'err'); return; }
        busy(tb, true);
        const res = await api('discord_test', {url: h.url}).catch(e => ({ok: false, error: e.message}));
        busy(tb, false);
        note(res.ok ? t('dc_ok') : t('dc_bad', {x: res.error === 'bad_url' ? t('dc_bad_url') : res.error}), res.ok ? 'ok' : 'err');
      };
      const del = btn('✕', 'ghost'); del.title = t('delete'); del.setAttribute('aria-label', t('delete'));
      del.onclick = () => { g.discord_hooks.splice(idx, 1); if (g.discord_target === h.name) g.discord_target = ''; drawHooks(); };
      const lay = selCtl([['', t('dc_layout_follow')], ['wide', t('dc_layout_wide')], ['tall', t('dc_layout_tall')]], h.layout || '',
        v => { if (v) h.layout = v; else delete h.layout; });
      lay.classList.add('lay'); lay.title = t('set_dc_layout');
      r.append(star, nm, u, lay, tb, del); list.append(r);
    });
    const acts = el('div', 'fx-acts');
    const add = btn('＋ ' + t('dc_hook_add'), ''); add.dataset.dcAdd = '';     // 「先设置频道」的提示会把它滚进视野（index.html dcSingle）
    add.onclick = () => { g.discord_hooks.push({name: t('dc_hook_new', {n: g.discord_hooks.length + 1}), url: ''}); drawHooks();
      const ins = list.querySelectorAll('.hookrow input[type=password]'); if (ins.length) ins[ins.length - 1].focus(); };
    acts.append(add, adminBtn(async () => t('dcx_admin_wh_msg'), t('dcx_admin_copied_wh')));
    list.append(acts);
  };
  drawHooks();
  const gd = el('div', 'guide fx-quiet'); host.append(gd);
  gd.append(el('h4', null, t('dc_guide_title')));
  const ol = el('ol', 'gl');               // 第 3 步原文是"点右下角保存"：自动保存以后换成 dcx_guide_3
  [1, 2, 3, 4].forEach(k => ol.append(el('li', null, k === 3 ? t('dcx_guide_3') : t('dc_guide_' + k)))); gd.append(ol);
  gd.append(el('p', null, t('dc_perm')));
  gd.append(el('p', null, t('dc_titles_d')));
}
// ---------- 官方机器人 ----------
// 2.2 fix（QA-1 #1）：官方机器人自己一套频道（discord_official_channel_id / _name / discord_official_guild_name），
// 和自己的机器人的 discord_channel_id / _name / discord_guild_name 分开存：切换发送方式不串号。
// gid = 所选频道所在服务器的 id（云端机器人 S4：发战报时带给中转，同一服务器里云端机器人让路）
const OFF_KEYS = {id: 'discord_official_channel_id', name: 'discord_official_channel_name', guild: 'discord_official_guild_name', gid: 'discord_official_guild_id'};
const BOT_KEYS = {id: 'discord_channel_id', name: 'discord_channel_name', guild: 'discord_guild_name', gid: 'discord_guild_id'};
// 自动选频道（REVIEW-1 建议 2）：服务器的系统消息频道 → 名字像战报 / 综合的 → 只有一个时就是它；都不行 → 让用户选
const CH_HINT = /战报|report|lol|league|综合|一般|general|chat|聊天/i;
function pickChannel(list, sys) {
  list = list || [];
  if (sys && list.some(c => c.id === sys)) return list.find(c => c.id === sys);
  return list.find(c => CH_HINT.test(c.name || '')) || (list.length === 1 ? list[0] : null);
}
function officialPanel(host, g, {card}) {
  const box = card(); box.classList.add('fx-offbox');
  const inner = el('div', 'fx-pad'); box.append(inner);
  OFF.paint = () => { if (inner.isConnected) paintOfficial(inner, g); };
  paintOfficial(inner, g);
  resumeAdminWait();
}
async function loadPending() {
  let r = null; try { r = await api('discord_official_pending'); } catch (e) {}
  OFF.pend = r && r.pending && r.verifier ? {verifier: r.verifier, t0: +r.t0 || Date.now(), code: String(r.code || '')} : null;
  return OFF.pend;
}
function adminPending() {
  const p = OFF.pend;
  if (p && p.verifier && Date.now() - p.t0 < 3600e3) return p;
  return null;
}
function dropPending() { OFF.pend = null; api('discord_official_pending_drop').catch(() => {}); }
function paintOfficial(host, g) {
  host.replaceChildren();
  if (OFF.status === 'wait') {
    host.append(status('wait', OFF.code ? t('dcx_wait_cmd') : t(OFF.by === 'admin' ? 'dcx_wait_admin' : 'dcx_waiting')));
    // 轮询连续 60 秒都是网络错误：说一声，不只是一直转圈（还在接着等，网络好了照样能连上）
    if (OFF.netWarn) host.append(status('err', t('dcx_wait_net')));
    // 连接码明文摆出来（可选中）：剪贴板不可用时也能手动抄
    if (OFF.code) host.append(el('code', 'fx-code', OFF.code));
    const a = el('div', 'fx-acts');
    if (OFF.code) {
      // /连接软件：等用户自己在服务器里发命令（不需要管理员，所以没有"我自己来加"）
      a.append(btn(t('dcx_later'), '', () => { clearTimeout(OFF.timer); OFF.status = 'later'; OFF.paint(); }),
               btn(t('dcx_cmd_again'), 'ghost', async () => copyCode(OFF.code)),
               btn(t('dcx_stop_wait'), 'ghost', () => { stopOfficialWait('idle', true); note(t('dcx_admin_dropped')); }));
    } else if (OFF.by === 'admin') {
      // 2.2 fix：发给管理员以后，可以先去干别的（"稍后再查"：链接 1 小时内有效，回到这里会自动再查），也可以明确"不等了"
      const self = btn(t('dcx_add_self'), 'ghost', () => startOfficial(self));
      a.append(btn(t('dcx_later'), '', () => { clearTimeout(OFF.timer); OFF.status = 'later'; OFF.paint(); }), self,
               btn(t('dcx_stop_wait'), 'ghost', () => { stopOfficialWait('idle', true); note(t('dcx_admin_dropped')); }));
    } else a.append(btn(t('cancel'), 'ghost', () => stopOfficialWait('idle')));
    host.append(a);
    return;
  }
  if (!g.discord_link_key) {
    const p = el('p', 'fx-lead', t('dcx_off_lead')); host.append(p);
    const pend = adminPending();
    if (pend) host.append(status('idle', t('dcx_admin_pending')));
    if (OFF.status === 'timeout') host.append(status('err', t('dcx_timeout')));
    if (OFF.status === 'error') host.append(status('err', OFF.err));
    if (OFF.status === 'not_this') host.append(status('idle', t('dcx_not_this_done')));
    const a = el('div', 'fx-acts');
    const go = btn(t('dcx_add'), 'fill', () => startOfficial(go));
    a.append(go);
    if (pend) a.append(btn(t('dcx_keep_wait'), '', () => waitOfficial(pend.verifier, 'admin', pend.t0, pend.code)),
                       btn(t('dcx_stop_wait'), 'ghost', () => { stopOfficialWait('idle', true); note(t('dcx_admin_dropped')); }));
    else {
      // 机器人已经在服务器里（之前让管理员加过）：自己在服务器里发 /连接软件，不用再找管理员。
      // George 2026-12-18：和"加到服务器""发给管理员"放同一排，用普通按钮（fill 只留给"加到服务器"）
      const cb = btn(t('dcx_cmd'), '');
      cb.onclick = async () => {
        busy(cb, true); let txt = '', err = '';
        try { txt = await slowHint(connectCmd()); } catch (e) { err = String((e && e.message) || ''); }
        busy(cb, false);
        if (!txt) { note(dcErr(err || 'relay_unreachable'), 'err'); return; }
        copyCode(txt);
      };
      a.append(cb, adminBtn(adminOfficialMsg, t('dcx_admin_copied'), {fallback: 'relay_unreachable', hint: true}));
    }
    host.append(a);
    if (!pend) host.append(el('p', 'fx-hint', t('dcx_cmd_d')));
    return;
  }
  // 已连接：服务器名 + 频道下拉
  const top = el('div', 'fx-row');
  top.append(status('ok', t('dcx_linked', {x: g[OFF_KEYS.guild] || '?'})));
  const ch = btn(t('dcx_change_server'), 'ghost', () => unlinkOfficial(ch, 'idle'));
  if (!OFF.fresh) top.append(ch);
  host.append(top);
  // REVIEW-2 建议 1：刚连上时说清楚连的是哪个服务器；不对 → 吊销这把 key、从头来（别人抢先用了链接里的 state 时也能发现）
  if (OFF.fresh) {
    const chk = el('div', 'fx-row fx-notthis');
    chk.append(el('small', 'fx-quiet', t('dcx_not_this_q', {x: g[OFF_KEYS.guild] || '?'})));
    const nb = btn(t('dcx_not_this'), 'ghost', () => unlinkOfficial(nb, 'not_this'));
    chk.append(nb); host.append(chk);
    if (OFF.reportOn) host.append(el('small', 'fx-quiet fx-report-on', t('dcx_report_on')));
  }
  host.append(channelPicker(g, OFF_KEYS, {
    list: () => OFF.channels, loading: () => OFF.chLoading, err: () => OFF.chErr,
    reload: () => loadOfficialChannels(g, true),
    voice: true, repaint: () => OFF.paint && OFF.paint(),
  }));
  if (!OFF.channels && !OFF.chLoading && !OFF.chErr) loadOfficialChannels(g);
  host.append(testRow(g));
  host.append(officialVoiceNote(g));
}
// 换服务器 / 不是这个服务器：先请中转吊销旧 key（REVIEW-1 建议 4），本机的 key / 官方频道一起清掉，回到"加到服务器"
async function unlinkOfficial(b, to) {
  busy(b, true);
  let r = null; try { r = await api('discord_official_unlink'); } catch (e) {}
  busy(b, false);
  OFF.channels = null; OFF.status = to || 'idle'; OFF.fresh = false; OFF.reportOn = false;
  if (r && r.general) SET = r;
  ['discord_link_key', OFF_KEYS.id, OFF_KEYS.name, OFF_KEYS.guild, OFF_KEYS.gid].forEach(k => setG(k, ''));
  await flush(); OFF.paint && OFF.paint();
}
// 官方模式下桌面软件做不了本机语音播报（本机语音用自己机器人的 token 连网关）：voice_status 的 official_no_voice = true 时说一声。
// 开着语音播报 → 警告色；没开 → 一行灰字。
function officialVoiceNote(g) {
  const box = el('div', 'fx-vnote');
  const draftG = {discord_mode: 'official', discord_bot_token: g.discord_bot_token || '', voice_enabled: !!g.voice_enabled};
  Promise.resolve().then(() => api('voice_status', {general: draftG})).then(st => {
    if (!st || !st.official_no_voice || !box.isConnected) return;
    // 2026-12-19（PM）：说清两种语音——本机语音要自己的机器人；云端官方机器人会给 /绑定 过、人在语音频道里的玩家念点评
    box.replaceChildren(g.voice_enabled ? status('warn', t('dcx_off_voice_note')) : el('small', 'fx-quiet', t('dcx_off_voice_note')));
  }).catch(() => {});
  return box;
}
async function loadOfficialChannels(g, force) {
  if (OFF.chLoading && !force) return;
  OFF.chLoading = true; OFF.chErr = ''; OFF.paint && OFF.paint();
  try {
    const r = await api('discord_official_channels');
    if (r && r.ok === false) throw Object.assign(new Error(r.error || 'discord'), {code: r.error});
    OFF.channels = (r && r.channels) || [];
    if (r && r.guild_name && r.guild_name !== g[OFF_KEYS.guild]) setG(OFF_KEYS.guild, r.guild_name);
    if (r && r.guild_id && r.guild_id !== g[OFF_KEYS.gid]) setG(OFF_KEYS.gid, r.guild_id);
    const cur = g[OFF_KEYS.id];
    if (!cur || !OFF.channels.some(c => c.id === cur)) {
      const c = pickChannel(OFF.channels, r && r.system_channel_id);
      if (c) { setG(OFF_KEYS.id, c.id); setG(OFF_KEYS.name, c.name); }
    }
  } catch (e) { OFF.chErr = dcErr(e.code || e.message); }
  OFF.chLoading = false; OFF.paint && OFF.paint();
}
async function startOfficial(b) {
  busy(b, true);
  let r;
  try { r = await slowHint(api('discord_official_start')); }
  catch (e) { busy(b, false); OFF.status = 'error'; OFF.err = dcErr(e.code || e.message); OFF.paint(); return; }
  busy(b, false);
  if (!r || !r.verifier) { OFF.status = 'error'; OFF.err = dcErr((r && r.error) || 'official_not_enabled'); OFF.paint(); return; }
  waitOfficial(r.verifier, 'self');
}
// 2.2 fix（REVIEW-1 B1）：链接由后端生成（PKCE 式：本机留 verifier，链接里只有 state = sha256(verifier) 的前 32 hex），
// 看到这条消息的旁人拿不到 key；本机记下 verifier（1 小时）用来轮询
async function adminOfficialMsg() {
  const r = await api('discord_official_link');
  if (!r || !r.ok || !r.url || !r.verifier) throw new Error((r && r.error) || 'link');
  OFF.pend = {verifier: r.verifier, t0: Date.now()};      // 后端（discord_official_link）已经记下，重启后也能接着等
  waitOfficial(r.verifier, 'admin');
  return t('dcx_admin_off_msg', {u: r.url});
}
// 机器人已经在服务器里：软件生成连接码（= state，verifier 留在本机），用户在服务器里发 /连接软件 code:<码>，中转按 state 发 key，
// 这里和"发给管理员"一样轮询（1 小时内有效，重启也接着等）
async function connectCmd() {
  const r = await api('discord_official_code');
  if (!r || !r.ok || !r.code || !r.verifier) throw new Error((r && r.error) || 'code');
  OFF.pend = {verifier: r.verifier, t0: Date.now(), code: r.code};
  waitOfficial(r.verifier, 'admin', 0, r.code);
  return t('dcx_cmd_text', {c: r.code});
}
async function copyCode(c) {
  if (await copy(c)) note(t('dcx_cmd_copied'));
  else note(t('dcx_cmd_copy_fail'), 'err');
}
async function resumeAdminWait() {
  if (OFF.status === 'wait' || OFF.status === 'later') return;
  await loadPending();
  if (OFF.status === 'wait' || OFF.status === 'later') return;
  const p = adminPending();
  if (p && !genG().discord_link_key) { OFF.t0 = p.t0; waitOfficial(p.verifier, 'admin', p.t0, p.code); }
  else if (p) OFF.paint && OFF.paint();
}
const NET_WARN_MS = 60e3;                                // 轮询连续这么久连不上中转 → 提示检查网络
function waitOfficial(verifier, by, t0, code) {          // code：等 /连接软件 时的连接码（界面上显示）
  clearTimeout(OFF.timer);
  Object.assign(OFF, {status: 'wait', verifier, by, t0: t0 || Date.now(), err: '', code: code || '', netSince: 0, netWarn: false});
  OFF.paint && OFF.paint();
  const LIMIT = by === 'admin' ? 3600e3 : 600e3;
  let n = 0;
  const tick = async () => {
    if (OFF.status !== 'wait' || OFF.verifier !== verifier) return;
    if (Date.now() - OFF.t0 > LIMIT) { stopOfficialWait('timeout', by === 'admin'); return; }
    // 管理员那边可能要很久：设置页没开着时放慢（5s），不白打中转
    const visible = !!$s('#settings.on') && !document.hidden;
    if (by === 'admin' && !visible) { OFF.timer = setTimeout(tick, 5000); return; }
    let r = null;
    try { r = await api('discord_official_poll', {verifier}); } catch (e) { r = {pending: true}; }
    if (OFF.status !== 'wait' || OFF.verifier !== verifier) return;
    if (r && r.ok && r.key) { linkDone(r); return; }
    const net = !!(r && r.ok === false && r.error === 'network');
    if (!net) OFF.netSince = 0; else if (!OFF.netSince) OFF.netSince = Date.now();
    const warn = net && Date.now() - OFF.netSince >= NET_WARN_MS;
    if (warn !== !!OFF.netWarn) { OFF.netWarn = warn; OFF.paint && OFF.paint(); }
    // QA-2 N1：bad_verifier / official_not_enabled / no_relay 等再等也不会好 → 马上停，说人话（不再转圈到超时）
    if (r && r.ok === false && (r.fatal || POLL_FATAL.includes(String(r.error || '')))) {
      OFF.err = dcErr(r.error); stopOfficialWait('error', true); return;
    }
    // 退避：1.5s → 3s → 5s（REVIEW-1 建议 5，少打中转）
    n++;
    OFF.timer = setTimeout(tick, n < 20 ? 1500 : n < 60 ? 3000 : 5000);
  };
  OFF.timer = setTimeout(tick, 1500);
}
function linkDone(r) {
  clearTimeout(OFF.timer);
  OFF.pend = null;                                   // 后端在 poll 拿到 key 时已经清掉了待办
  OFF.status = 'idle'; OFF.verifier = ''; OFF.channels = r.channels || []; OFF.chErr = ''; OFF.fresh = true;
  setG('discord_link_key', r.key); setG(OFF_KEYS.guild, r.guild_name || ''); setG(OFF_KEYS.gid, r.guild_id || ''); setG('discord_mode', 'official');
  // 2026-12-28（语音播报第一阶段，PM）：连上官方机器人就是要发战报。「战报」开关默认关，以前连上后不开 → 一局都不交，
  // 云端也拿不到软件的语音素材。没开就替用户打开，并在连上的提示下面说一句（用户可以再关掉）
  // 只替用户开一次（discord_report_auto 记着）：用户之后自己关掉、再换服务器重连，不再改回去
  OFF.reportOn = !genG().discord_report && !genG().discord_report_auto;
  if (OFF.reportOn) {
    setG('discord_report', true); setG('discord_report_auto', true);
    const box = OFF.reportSw && OFF.reportSw.querySelector('input');
    // 「战报内容」里的开关不跟着官方面板重画：直接拨过去。动效开关的圆点靠 change 事件挪位置，所以要发一次 change
    if (box && !box.checked) { box.checked = true; box.dispatchEvent(new Event('change')); }
  }
  const c = pickChannel(OFF.channels, r.system_channel_id);
  setG(OFF_KEYS.id, c ? c.id : ''); setG(OFF_KEYS.name, c ? c.name : '');
  flush(); OFF.paint && OFF.paint();
}
// "稍后再查"之后：回到窗口时悄悄查一次（不进入等待状态）
async function checkPendingOnce() {
  if (OFF.status === 'wait' || !S() || genG().discord_link_key) return;
  if (OFF.pend === undefined) await loadPending();
  const p = adminPending();
  if (!p || OFF.status === 'wait') return;
  let r = null; try { r = await api('discord_official_poll', {verifier: p.verifier}); } catch (e) { return; }
  if (r && r.ok && r.key && OFF.status !== 'wait') linkDone(r);
  else if (r && r.ok === false && (r.fatal || POLL_FATAL.includes(String(r.error || '')))) { dropPending(); OFF.paint && OFF.paint(); }
}
FLOW.checkPendingOnce = checkPendingOnce;
// drop = 连同"发给管理员"的待办一起丢掉（管理员之后再点链接，这边也收不到了——调用方负责提示）
function stopOfficialWait(to, drop) {
  clearTimeout(OFF.timer); OFF.status = to; OFF.verifier = '';
  if (drop) dropPending();
  OFF.paint && OFF.paint();
}
// keys = 存到哪一套（OFF_KEYS / BOT_KEYS）；src.guild() = 选中频道所在服务器的名字（选频道时一起存，QA-1 #7）
// George 2026-12-19：官方机器人的下拉多一项「我所在的语音频道」（src.voice）：选了以后下面多一行"不在语音里时发到"（还是存在 keys.id），
// 发帖时中转查你此刻在哪个语音频道，在 → 发到那个语音频道的聊天；不在 / 查不到 → 发到这个频道
const VOICE_OPT = '__voice__';
function channelSelect(g, keys, src, list, label, withVoice) {
  const wrap = el('div', 'selw'); const s = el('select'); s.setAttribute('aria-label', label); wrap.append(s);
  const ph = el('option', null, src.loading() ? t('dcx_loading_ch') : t('dcx_channel_ph')); ph.value = ''; ph.disabled = true; s.append(ph);
  if (withVoice) { const o = el('option', null, t('dcx_ch_voice')); o.value = VOICE_OPT; s.append(o); }
  (list || []).forEach(c => { const o = el('option', null, '#' + c.name); o.value = c.id; s.append(o); });
  if (g[keys.id] && !list) {             // 列表还没读到：先显示已存的频道名
    const o = el('option', null, '#' + (g[keys.name] || g[keys.id])); o.value = g[keys.id]; s.append(o);
  }
  s.value = (list ? (list.some(c => c.id === g[keys.id]) ? g[keys.id] : '') : g[keys.id]) || '';
  s.disabled = src.loading();
  const setCh = id => {
    const c = (list || []).find(x => x.id === id);
    setG(keys.id, id); setG(keys.name, c ? c.name : '');
    if (src.guild && src.guild()) setG(keys.guild, src.guild());
    if (src.guildId && src.guildId()) setG(keys.gid, src.guildId());
  };
  return {wrap, s, setCh};
}
function channelPicker(g, keys, src) {
  const w = el('div', 'fr col fx-ch'); const lb = el('div', 'lb'); lb.append(el('b', null, t('dcx_channel'))); w.append(lb);
  const line = el('div', 'inl');
  const list = src.list();
  const vf = !!(src.voice && g.discord_official_voice_first);
  const main = channelSelect(g, keys, src, list, t('dcx_channel'), !!src.voice);
  if (vf) main.s.value = VOICE_OPT;
  main.s.onchange = () => {
    if (main.s.value === VOICE_OPT) {
      setG('discord_official_voice_first', true); g.discord_official_voice_first = true;
      // 还没有"不在语音里时发到"的频道：先替他挑一个（和第一次连上时同一套规则）
      if (!g[keys.id] || !(list || []).some(c => c.id === g[keys.id])) { const c = pickChannel(list); if (c) main.setCh(c.id); }
    } else {
      if (src.voice) { setG('discord_official_voice_first', false); g.discord_official_voice_first = false; }
      main.setCh(main.s.value);
    }
    if (src.repaint && !!(src.voice && g.discord_official_voice_first) !== vf) src.repaint();   // 多一行 / 少一行"不在语音里时发到"
  };
  const rf = btn(t('dcx_refresh'), 'ghost'); rf.onclick = () => src.reload();
  if (src.loading()) busy(rf, true);
  line.append(main.wrap, rf); w.append(line);
  if (vf) {
    const fb = channelSelect(g, keys, src, list, t('dcx_ch_fallback'), false);
    fb.s.onchange = () => fb.setCh(fb.s.value);
    // 和上一行同宽：右边放一个看不见的"刷新"占位（各语言按钮宽度不同，用同一个按钮量最准）
    const pad = btn(t('dcx_refresh'), 'ghost'); pad.tabIndex = -1; pad.setAttribute('aria-hidden', 'true'); pad.classList.add('fx-pad-btn');
    const row = el('div', 'fx-ch-fb'); const sub = el('div', 'inl');
    sub.append(fb.wrap, pad);
    row.append(el('small', 'fx-quiet', t('dcx_ch_fallback')), sub);
    w.append(row, el('p', 'fx-hint', t('dcx_ch_voice_d')));
  }
  if (src.err()) w.append(status('err', src.err()));
  else if (list && !list.length) w.append(status('warn', t('dcx_no_ch')));
  return w;
}
function testRow(g, extra) {
  const w = el('div', 'fx-acts fx-test');
  const res = el('div', 'fx-msg');
  const b = btn(t('dcx_test'), '');
  b.onclick = async () => {
    const m = dcMode(g), keys = m === 'official' ? OFF_KEYS : BOT_KEYS;
    if (!g[keys.id]) { res.dataset.k = 'err'; res.textContent = t('dcx_channel_ph'); return; }
    busy(b, true); res.textContent = '';
    const a = {};
    ['discord_link_key', 'discord_bot_token', 'discord_app_id', 'discord_public_key', 'party_relay', 'relay_mode'].forEach(k => { if (g[k] !== undefined) a[k] = g[k]; });
    // 官方机器人只在官方中转（后端 config.discord_relay 同一条规则）；自己的机器人走组排用的中转。频道按模式取各自那一套
    a.discord_mode = m; a.relay = m === 'official' ? official() : relayUrl(g);
    if (m === 'official') a.discord_official_channel_id = g[OFF_KEYS.id]; else a.discord_channel_id = g[BOT_KEYS.id];
    const r = await api('discord_bot_test', a).catch(e => ({ok: false, error: e.code || e.message}));
    busy(b, false);
    res.dataset.k = r && r.ok ? 'ok' : 'err';
    res.textContent = r && r.ok ? t('dcx_test_ok') : t('dcx_test_bad', {x: dcErr(r && r.error)});
  };
  w.append(b); if (extra) w.append(extra); w.append(res);
  return w;
}
// 错误码 → 人话。dc_err_<码>（discord_bot.ERRORS，已有）优先，新码用下面的表
function dcErr(c) {
  const code = String(c || '').split(/[ :]/)[0];
  // 2026-12-19：relay_unreachable = 这台电脑连不上官方中转（Seamstress 服务器，用户的网络）；network 还用于 Webhook 直连 Discord /
  // 自建中转，保持原文案。网络问题只说网络，不说成"官方机器人没开"
  const M = {bad_token: () => t('dcx_err_bad_token'), discord_unreachable: () => t('dcx_err_net'), network: () => t('dcx_err_net'),
    relay_unreachable: () => t('dcx_err_relay_net'),
    no_relay: () => t('dcx_err_relay'), official_not_enabled: () => t('dcx_err_not_enabled'), channel_not_linked: () => t('dcx_err_channel'),
    official_no_voice: () => t('dcx_err_no_voice')};
  if (M[code]) return M[code]();
  const k = 'dc_err_' + code;
  if (I18N[LANG] && I18N[LANG][k]) return t('dc_err_' + code);
  return t('dcx_err_other', {x: code || '?'});
}
// ---------- 自己的机器人 ----------
function botPanel(host, g, mk) {
  const box = mk.card(); box.classList.add('fx-botbox');
  const inner = el('div', 'fx-pad'); box.append(inner);
  BOT.paint = () => { if (inner.isConnected) paintBot(inner, g); };
  paintBot(inner, g);
  // R212：语音播报（只在自己的机器人模式下）
  voiceCard(g, mk.card, mk.row, host);
  const tg = el('div', 'guide fx-quiet'); host.append(tg); tg.append(el('p', null, t('dc_titles_d')));
  if (g.discord_bot_token && !g[BOT_KEYS.id] && BOT.status === 'idle' && !BOT.auto) { BOT.auto = true; connectBot(g, g.discord_bot_token); }
  // 云端机器人 S4：以前连好的、还没记下频道所在服务器 id 的 → 后台悄悄查一次补上（界面不变）
  else if (g.discord_bot_token && g[BOT_KEYS.id] && !g[BOT_KEYS.gid] && !BOT.gidTried) {
    BOT.gidTried = true;
    api('discord_setup', {token: g.discord_bot_token}).then(r => {
      const gg = ((r && r.guilds) || []).find(x => (x.channels || []).some(c => c.id === g[BOT_KEYS.id]));
      if (gg && gg.id) { setG(BOT_KEYS.gid, gg.id); flush(); }
    }).catch(() => {});
  }
}
// 2.2 fix（REVIEW-1 S10 / QA-1 #5）：交互端点没设上 → 一句人话 + 下一步（开发者后台 › General Information 填哪个地址）+ 复制地址 / 重新连接；
// Discord 的原始错误只在悬停提示里
function endpointNote(g) {
  const w = el('div', 'fx-ep');
  const ep = (relayUrl(g) || '').replace(/\/+$/, '') + '/discord/interactions';
  const s = status('warn', t('dcx_ep_bad2'));
  if (BOT.res && BOT.res.endpoint_error) s.title = BOT.res.endpoint_error;
  w.append(s);
  const code = el('div', 'fx-epurl'); code.append(el('code', null, ep)); w.append(code);
  const a = el('div', 'fx-acts');
  a.append(btn(t('dcx_ep_copy'), '', async () => { await copy(ep); note(t('dc_copied')); }),
           btn(t('dcx_portal') + ' ↗', 'ghost', () => api('discord_bot_open').catch(() => {})),
           btn(t('dcx_ep_retry'), 'ghost', () => connectBot(g, g.discord_bot_token)));
  w.append(a);
  return w;
}
function paintBot(host, g) {
  host.replaceChildren();
  if (!relayUrl(g)) {
    const n = el('div', 'fx-row'); n.append(status('warn', t('relay2_need') + ' ' + t('relay2_need_d')), btn(t('relay2_setup'), '', () => openRelaySetup()));
    host.append(n);
  }
  // Token
  const tr = el('div', 'fr col fx-tok'); const tl = el('div', 'lb');
  tl.append(el('b', null, t('dcx_token')));
  const d = el('small', null, t('dcx_token_d') + ' ');
  const portal = el('button', 'fx-link', t('dcx_portal') + ' ↗'); portal.type = 'button'; portal.onclick = () => api('discord_bot_open').catch(() => {});
  d.append(portal); tl.append(d); tr.append(tl);
  const line = el('div', 'inl');
  const i = el('input', 'field'); i.type = 'password'; i.autocomplete = 'off'; i.spellcheck = false; i.placeholder = 'MTA…'; i.value = g.discord_bot_token || '';
  i.setAttribute('aria-label', t('dcx_token'));
  const go = btn(t('dcx_connect'), BOT.res ? '' : 'fill');
  go.onclick = () => connectBot(g, i.value.trim(), go);
  i.onkeydown = e => { if (e.key === 'Enter') go.click(); };
  line.append(i, go); tr.append(line); host.append(tr);
  if (BOT.status === 'busy') { busy(go, true); host.append(status('wait', t('dcx_connecting'))); }
  else if (BOT.status === 'err') host.append(status('err', BOT.err));
  const r = BOT.res;
  if (r && r.ok) {
    const top = el('div', 'fx-row'); top.append(status('ok', t('dcx_bot_ok', {x: r.bot_name || '?'}))); host.append(top);
    if (r.endpoint_set === false) host.append(endpointNote(g));
    const gs = r.guilds || [];
    if (!gs.length) {
      host.append(status('warn', t('dcx_no_guild')));
      const a = el('div', 'fx-acts');
      a.append(btn(t('dcx_invite'), '', async () => { const l = await botLinks(g); if (!l) return; await copy(l); note(t('dc_copied')); }),
               btn(t('dcx_refresh'), 'ghost', () => connectBot(g, g.discord_bot_token)),
               adminBtn(async () => { const l = await botLinks(g); return l ? t('dcx_admin_bot_msg', {u: l}) : ''; }, t('dcx_admin_copied_bot')));
      host.append(a);
    } else {
      if (!BOT.guild || !gs.some(x => x.id === BOT.guild)) BOT.guild = (gs.find(x => (x.channels || []).some(c => c.id === g[BOT_KEYS.id])) || gs[0]).id;
      if (gs.length > 1) {
        const sr = el('div', 'fr col fx-ch'); const sl = el('div', 'lb'); sl.append(el('b', null, t('dcx_server'))); sr.append(sl);
        sr.append(selCtl(gs.map(x => [x.id, x.name]), BOT.guild, v => { BOT.guild = v; BOT.paint(); }));
        host.append(sr);
      }
      const gg = gs.find(x => x.id === BOT.guild);
      host.append(channelPicker(g, BOT_KEYS, {list: () => gg.channels || [], loading: () => false, err: () => '',
                                              reload: () => connectBot(g, g.discord_bot_token), guild: () => gg.name,
                                              guildId: () => gg.id}));
      const o = (gg.channels || []).find(c => c.id === g[BOT_KEYS.id]);
      if (o && g[BOT_KEYS.guild] !== gg.name) setG(BOT_KEYS.guild, gg.name);
      if (o && gg.id && g[BOT_KEYS.gid] !== gg.id) setG(BOT_KEYS.gid, gg.id);
      host.append(testRow(g, adminBtn(async () => { const l = await botLinks(g); return l ? t('dcx_admin_bot_msg', {u: l}) : ''; }, t('dcx_admin_copied_bot'))));
    }
  } else if (g[BOT_KEYS.id] && BOT.status !== 'busy') {
    // 以前连好的：只显示已存的频道；要换就重新读一次
    const top = el('div', 'fx-row');
    top.append(status('ok', '#' + (g[BOT_KEYS.name] || g[BOT_KEYS.id]) + (g[BOT_KEYS.guild] ? ' · ' + g[BOT_KEYS.guild] : '')),
               btn(t('dcx_change_ch'), 'ghost', () => connectBot(g, g.discord_bot_token)));
    host.append(top, testRow(g));
  }
}
async function botLinks(g) {
  const app = (BOT.res && BOT.res.app_id) || g.discord_app_id;
  if (!app) { note(t('dcx_need_connect'), 'err'); return ''; }
  const l = await api('discord_bot_links', {app_id: app, relay: relayUrl(g)}).catch(() => ({}));
  if (!l.invite) { note(t('dc_err_bad_settings'), 'err'); return ''; }
  return l.invite;
}
async function connectBot(g, token, b) {
  token = String(token || '').trim();
  if (!token) { BOT.status = 'err'; BOT.err = t('dcx_err_no_token'); BOT.paint && BOT.paint(); return; }
  // REVIEW-1 视觉 4：太短 = 多半没复制全，不是"Token 不对"
  if (token.length < 30) { BOT.status = 'err'; BOT.err = t('dcx_err_short_token'); BOT.paint && BOT.paint(); return; }
  if (BOT.status === 'busy') return;
  BOT.status = 'busy'; BOT.err = ''; BOT.paint && BOT.paint();
  let r;
  try { r = await api('discord_setup', {token}); } catch (e) { r = {ok: false, error: e.code || e.message}; }
  if (!r || !r.ok) { BOT.status = 'err'; BOT.err = dcErr(r && r.error); BOT.paint && BOT.paint(); return; }
  BOT.status = 'ok'; BOT.res = r;
  if (g.discord_bot_token !== token) setG('discord_bot_token', token);
  if (r.app_id && g.discord_app_id !== r.app_id) setG('discord_app_id', r.app_id);
  const gs = r.guilds || [];
  const all = gs.flatMap(x => (x.channels || []).map(c => ({...c, guild: x.name, gid: x.id})));
  if (!all.some(c => c.id === g[BOT_KEYS.id])) {
    // 自动选：只有一个服务器 → 它的系统频道 / 像战报的频道 / 唯一的频道；多个服务器 → 只有全部只剩一个频道时才自动
    const one = gs.length === 1 ? pickChannel(gs[0].channels, gs[0].system_channel_id) : (all.length === 1 ? all[0] : null);
    if (one) { setG(BOT_KEYS.id, one.id); setG(BOT_KEYS.name, one.name); setG(BOT_KEYS.guild, gs.length === 1 ? gs[0].name : one.guild);
               setG(BOT_KEYS.gid, gs.length === 1 ? gs[0].id : (one.gid || '')); }
  }
  BOT.paint && BOT.paint();
}
FLOW.connectBot = (token) => { const g = genG(); if (g.discord_mode !== 'bot') setG('discord_mode', 'bot'); connectBot(g, token); };

// ======================================================================
// 4. 剪贴板识别：窗口拿到焦点时问一次 clip_peek（后端同一个值只报一次）
// ======================================================================
let clipAt = 0;
async function clipPeek() {
  if (!S() || Date.now() - clipAt < 1200) return;
  if ($s('#wizard.on')) return;
  clipAt = Date.now();
  let r = null;
  try { r = await api('clip_peek'); } catch (e) { return; }
  if (!r || !r.kind || !r.value) return;
  const v = String(r.value);
  const g = genG();
  if (r.kind === 'cf_token') {
    // 2.2 fix（REVIEW-1 S7）：认出来的"令牌"只提示（带末 4 位），用户点一下才部署——不会把误认的别家密钥直接发给 Cloudflare
    const inSetup = $s('#settings.on') && curSec === 'party' && $s('#setbody .fx-own');
    if (RELAY.status === 'deploying') return;
    if (inSetup) note(t('clip_cf_setup', {x: v.slice(-4)}), 'ok', {label: t('relay2_deploy'), run: () => deploy(v)});
    else note(t('clip_cf'), 'ok', {label: t('clip_cf_go'), run: () => openRelaySetup({token: v})});
  } else if (r.kind === 'relay') {
    if (v === g.party_relay && relayMode(g) === 'custom') return;
    // 朋友发来的是官方中转（官方模式的邀请）：不是"加入朋友的中转"，而是改回官方（REVIEW-1 S3）
    if (official() && v.replace(/\/+$/, '') === official().replace(/\/+$/, '')) {
      if (relayMode(g) === 'official') return;
      note(t('clip_relay_off'), 'ok', {label: t('relay2_use_official'), run: async () => {
        setG('relay_mode', 'official'); setG('party_sync', true); await flush();
        note(t('clip_relay_ok')); if ($s('#settings.on') && curSec === 'party') renderSettings();
      }});
      return;
    }
    note(t('clip_relay'), 'ok', {label: t('clip_relay_go'), run: async () => {
      setG('party_relay', v); setG('relay_mode', 'custom'); setG('party_sync', true); await flush();
      note(t('clip_relay_ok')); if ($s('#settings.on') && curSec === 'party') renderSettings();
    }});
  } else if (r.kind === 'webhook') {
    if ((g.discord_hooks || []).some(h => h.url === v)) return;
    note(t('clip_wh'), 'ok', {label: t('clip_wh_go'), run: async () => {
      const hs = (genG().discord_hooks || []).map(h => ({...h}));
      hs.push({name: t('dc_hook_new', {n: hs.length + 1}), url: v});
      setG('discord_hooks', hs);
      const gg = genG(), m = dcMode(gg);
      if (m === 'webhook' || !gg[(m === 'official' ? OFF_KEYS : BOT_KEYS).id]) setG('discord_mode', 'webhook');
      await flush(); note(t('clip_wh_ok'));
      if ($s('#settings.on') && curSec === 'report') renderSettings();
    }});
  } else if (r.kind === 'bot_token') {
    if (v === g.discord_bot_token) return;
    note(t('clip_bot'), 'ok', {label: t('clip_bot_go'), run: async () => {
      setG('discord_mode', 'bot');
      if (!$s('#settings.on') || curSec !== 'report') await openSettings('report'); else renderSettings();
      FLOW.connectBot(v);
    }});
  }
}
FLOW.clipPeek = clipPeek;
window.addEventListener('focus', clipPeek);
document.addEventListener('visibilitychange', () => { if (!document.hidden) clipPeek(); });
// 发给管理员之后：回到窗口时马上问一次（不等 5s）
window.addEventListener('focus', () => {
  if (OFF.status === 'wait' && OFF.by === 'admin') { clearTimeout(OFF.timer); OFF.timer = setTimeout(() => waitOfficial(OFF.verifier, 'admin', OFF.t0), 0); }
  else checkPendingOnce();
});

// ======================================================================
// 4b. 每次 state 轮询（index.html poll() 调 FLOW.onState(s)）：
//   · 赛后战报没发出去（R2-S1：被限流 / 连不上…）→ toast 一次 + 顶栏战报芯片标出来，直到下一局发出去
//   · 组排页的"没看到队友？"提示跟着 PARTY.relay_split 刷新（R2-S3）
//   · 官方中转上线后，对还在用自己中转的人提示一次"改回官方 / 保留"（R2-S3 ①）
// ======================================================================
const ST = {failSeen: 0, offAsked: false};
function failText(f) {
  if (!f) return '';
  return f.error === 'rate_limited' ? t('report_fail_rate') : t('report_fail', {x: dcErr(f.error)});
}
function paintFail(f) {
  const c = $s('#c-dc'); if (!c) return;
  let tag = c.querySelector('.fx-fail');
  c.classList.toggle('fail', !!f);
  if (!f) { if (tag) tag.remove(); c.removeAttribute('data-fail'); return; }
  if (!tag) { tag = el('span', 'fx-fail'); c.append(tag); }
  tag.textContent = ' · ' + t('report_fail_chip');
  c.dataset.fail = failText(f);
  c.title = failText(f) + '\n' + t('dc_chip_tip');
}
FLOW.onState = s => {
  if (!s) return;
  const f = s.report_fail || null;
  if (f && f.seq && f.seq !== ST.failSeen) {
    ST.failSeen = f.seq;
    if (Date.now() / 1000 - (+f.t || 0) < 600) toast(failText(f), true);     // 很久以前的（窗口刚打开）只标芯片，不弹
  }
  paintFail(f);
  if (document.querySelector('#pt')) FLOW.partySplit();
  offLivePrompt();
};
function offLivePrompt() {
  if (ST.offAsked || !S()) return;
  const g = S().general || {}, off = official();
  if (!off) return;
  ST.offAsked = true;
  if (!ownRelay(g) || g.relay_off_asked === off) return;
  setG('relay_off_asked', off);                        // 只问一次（换了官方地址会再问）
  toast(t('relay2_off_live', {x: hostOf(ownRelay(g))}), false, {label: t('relay2_use_official'), run: async () => {
    setG('relay_mode', 'official'); setG('party_sync', true); await flush(); toast(t('clip_relay_ok'));
    if ($s('#settings.on') && curSec === 'party') renderSettings();
  }});
  const tt = $s('#toast');
  if (tt) { const k = el('button', 'toast-act fx-keep', t('relay2_keep_own')); k.type = 'button';
    k.onclick = () => { tt.className = 'toast'; tt.querySelectorAll('.toast-act').forEach(b => b.remove()); }; tt.append(' ', k); }
}

// ======================================================================
// 5. 样式（只用 :root token；挂在 <head>，组件之间互不依赖，UI 线程挪位置不受影响）
// ======================================================================
const css = `
#settings .ft{align-items:center;min-height:56px}
.fx-foot{display:flex;align-items:center;gap:12px;margin-left:auto;min-width:0}
#fx-note{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--text-2);opacity:0;transform:translateY(4px);pointer-events:none;
  transition:opacity var(--d-base) var(--ease-out),transform var(--d-base) var(--ease-out);min-width:0}
/* QA-2 G5：提示最多两行（英文长句不再被省略号截掉） */
#fx-note>span{overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-height:1.45;overflow-wrap:anywhere}
#fx-note.on{opacity:1;transform:none;pointer-events:auto}
#fx-note[data-k=err]{color:color-mix(in srgb,var(--danger) 60%,var(--text))}
#fx-saved{display:flex;align-items:center;gap:6px;font-size:var(--fs-sm);color:var(--muted);min-width:0;opacity:0;transition:opacity var(--d-base) var(--ease-out)}
#fx-saved:is([data-s=saving],[data-s=saved],[data-s=error]){opacity:1}
#fx-saved[data-s=error]{color:color-mix(in srgb,var(--danger) 60%,var(--text))}
.fx-ck{width:14px;height:14px;flex:none}
.fx-ck path{fill:none;stroke:var(--ok);stroke-width:2;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:0}
#fx-saved[data-s=saved] .fx-ck path{animation:fx-draw var(--d-cut) var(--ease-sew) both}
@keyframes fx-draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
.fx-link{background:none;border:0;padding:2px 4px;font:var(--fw-semibold) 12.5px/1.2 var(--sans);color:var(--gwen-hi);cursor:pointer;border-radius:var(--r-sm)}
.fx-link:hover{text-decoration:underline;text-underline-offset:2px}
.fx-link:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.fc-row .fc-copy{margin:4px 0 0 -4px}
.fc-row .fc-copy[hidden]{display:none}
/* 穿针加载：一段缝线匀速走（只在等待时存在；> 400ms 才显现） */
.fx-ld{flex:none;width:18px;height:2px;border-radius:1px;opacity:0;
  background:repeating-linear-gradient(90deg,var(--silver) 0 3px,transparent 3px 5.4px);background-size:5.4px 2px;
  animation:fx-ld-in var(--d-fast) var(--ease-out) 400ms forwards,fx-sew .6s linear infinite}
@keyframes fx-ld-in{to{opacity:1}}
@keyframes fx-sew{to{background-position:5.4px 0}}
html:not([data-motion=full]) .fx-ld{animation:fx-ld-in var(--d-lite) linear 400ms forwards}
.btn.fx-busy{color:transparent!important;position:relative}
.btn.fx-busy::after{content:'';position:absolute;left:50%;top:50%;width:18px;height:2px;margin:-1px 0 0 -9px;opacity:0;
  background:repeating-linear-gradient(90deg,currentColor 0 3px,transparent 3px 5.4px);color:var(--text);
  animation:fx-ld-in var(--d-fast) var(--ease-out) 400ms forwards,fx-sew .6s linear infinite}
.btn.fill.fx-busy::after{color:var(--bg-deep)}
.btn.fx-busy:disabled{opacity:1}
/* 状态行 */
.fx-st{display:flex;align-items:flex-start;gap:8px;font-size:12.5px;line-height:1.55;color:var(--text-2);margin-top:6px}
.fx-st>span:last-child{min-width:0;overflow-wrap:anywhere}
.fx-st .dot{flex:none;width:7px;height:7px;border-radius:50%;margin-top:6px;background:var(--chalk)}
.fx-st .fx-ld{margin-top:8px}
.fx-st[data-k=ok]{color:var(--text)}.fx-st[data-k=ok] .dot{background:var(--ok)}
.fx-st[data-k=warn] .dot{background:var(--warn);border-radius:1px;transform:rotate(45deg)}
.fx-st[data-k=err]{color:color-mix(in srgb,var(--danger) 55%,var(--text))}
.fx-st[data-k=err] .dot{background:none;border-radius:0;width:8px;height:8px;
  background:linear-gradient(45deg,transparent 42%,var(--danger) 42% 58%,transparent 58%),linear-gradient(-45deg,transparent 42%,var(--danger) 42% 58%,transparent 58%)}
.fx-msg{font-size:12.5px;line-height:1.55;color:var(--muted);min-height:0}
.fx-msg:empty{display:none}
.fx-msg[data-k=ok]{color:var(--ok)}.fx-msg[data-k=err]{color:color-mix(in srgb,var(--danger) 55%,var(--text))}
.fx-acts{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:12px}
.fx-row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.fx-row>.fx-st{flex:1;margin-top:0;min-width:200px}
.fx-pad{padding:16px 0}
.fx-lead{margin:0;font-size:var(--fs-md);line-height:1.65;color:var(--text-2)}
.fx-hint{margin:14px 0 0;font-size:var(--fs-sm);line-height:1.6;color:var(--text-3,var(--text-2))}
.fx-code{display:block;margin:10px 0 2px;font:var(--fs-md)/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.04em;
  color:var(--text-1,var(--text));user-select:all;-webkit-user-select:all;word-break:break-all}
/* 折叠按钮（▸） */
.btn.fx-disc{display:inline-flex;align-items:center;gap:8px;padding:6px 10px;margin:2px 0 10px -10px;letter-spacing:.02em}
.fx-chev{width:6px;height:6px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);
  transition:transform var(--d-fast) var(--ease-out);flex:none}
.fx-disc[aria-expanded=true] .fx-chev{transform:rotate(45deg)}
/* ---- 组排同步 › 中转 ---- */
.fx-relay .fx-rhead{border-bottom:0}
.fx-relay .fx-rhead .lb>.fx-st{margin:6px 0 0}
.fx-own{border-top:1px solid var(--line);padding:4px 0 14px}
.fx-own .fx-addr{border-bottom:1px solid var(--line)}
.fx-steps{list-style:none;margin:14px 0 0;padding:0;position:relative}
.fx-step{display:grid;grid-template-columns:24px 1fr;gap:14px;position:relative;padding-bottom:18px}
.fx-step:last-child{padding-bottom:0}
.fx-step::before{content:'';position:absolute;left:11.5px;top:28px;bottom:4px;width:1px;background:var(--line-strong)}
.fx-step:last-child::before{display:none}
.fx-step[data-s=done]::before{background:var(--gwen)}
.fx-num{width:24px;height:24px;border-radius:50%;display:grid;place-items:center;font-size:var(--fs-sm);font-variant-numeric:tabular-nums;
  border:1px solid var(--line-strong);color:var(--muted);background:var(--surface-3);position:relative}
.fx-num>*{grid-area:1/1}
.fx-num .fx-ck{width:13px;height:13px;opacity:0}
.fx-num .fx-ck path{stroke:var(--text)}
.fx-step[data-s=now] .fx-num{border-color:var(--gwen-hi);color:var(--text)}
.fx-step[data-s=done] .fx-num{background:var(--gwen-lo);border-color:var(--gwen)}
.fx-step[data-s=done] .fx-num b{opacity:0}
.fx-step[data-s=done] .fx-num .fx-ck{opacity:1}
.fx-sb{min-width:0;padding-top:2px}
.fx-sb>b{display:block;font-size:13.5px;font-weight:var(--fw-semibold);color:var(--text)}
.fx-step[data-s=todo] .fx-sb>b{color:var(--text-2)}
.fx-sd{font-size:12.5px;color:var(--muted);line-height:1.7;margin-top:3px}
.fx-kbd{display:inline-block;font-size:11.5px;line-height:1.5;padding:0 6px;border-radius:var(--r-sm);color:var(--text);
  background:var(--surface-3);border:1px solid var(--line-strong);white-space:nowrap}
.fx-chips{display:flex;flex-wrap:wrap;align-items:center;gap:6px 0;margin-top:6px}
.fx-chip{display:inline-flex;align-items:center;white-space:nowrap}
.fx-arr{margin:0 6px;color:var(--muted);font-size:var(--fs-sm)}
.fx-pad .fx-acts>.btn.ghost:first-child{margin-left:-16px}
.fx-s3{margin-top:4px}
.fx-s3>.btn.fx-disc{margin-top:10px}
.fx-man{margin-top:2px}
/* ---- 战报 › 三张卡 ---- */
.fx-opts{display:grid;gap:8px;margin-bottom:12px}
.fx-opt{display:grid;grid-template-columns:18px 1fr;gap:12px;text-align:left;padding:14px 16px;border-radius:var(--r-md);position:relative;
  background:var(--surface-1);border:1px solid var(--line);color:var(--text);cursor:pointer;
  transition:background-color var(--d-fast) var(--ease-out),border-color var(--d-fast) var(--ease-out)}
.fx-opt::after{content:'';position:absolute;inset:4px;border-radius:calc(var(--r-md) - 4px);border:1px dashed var(--gwen);opacity:0;pointer-events:none;
  transition:opacity var(--d-fast) var(--ease-out)}
@media (hover:hover) and (pointer:fine){.fx-opt:not(:disabled):hover{background:var(--surface-2);border-color:var(--line-strong)}}
.fx-opt:not(:disabled):active{transform:scale(.99)}
/* 2.2 fix（REVIEW-1 视觉 1）：选中 = 实线描边 + 浅底；虚线内框只留给键盘焦点（:focus-visible），两者分得清 */
.fx-opt.on{background:color-mix(in srgb,var(--gwen) 9%,var(--surface-2));border-color:var(--gwen)}
.fx-opt:focus-visible{outline:none}
.fx-opt:focus-visible::after{opacity:1}
.fx-opt:disabled{cursor:not-allowed;background:transparent;border-style:dashed;border-color:color-mix(in srgb,var(--chalk) 45%,transparent)}
.fx-opt:disabled .fx-ob{opacity:.6}
.fx-dot{width:18px;height:18px;border-radius:50%;border:1.5px solid var(--line-strong);display:grid;place-items:center;margin-top:1px;
  transition:border-color var(--d-fast) var(--ease-out)}
.fx-dot i{width:8px;height:8px;border-radius:50%;background:var(--gwen-hi);transform:scale(0.4);opacity:0;
  transition:transform var(--d-pop) var(--ease-pop),opacity var(--d-fast) var(--ease-out)}
.fx-opt.on .fx-dot{border-color:var(--gwen)}
.fx-opt.on .fx-dot i{transform:none;opacity:1}
.fx-ob{min-width:0}
.fx-oh{display:flex;align-items:center;flex-wrap:wrap;gap:6px 8px}
.fx-oh b{font-size:var(--fs-lg);font-weight:var(--fw-semibold)}
.fx-tag{font-size:var(--fs-xs);line-height:1.5;padding:0 6px;border-radius:var(--r-sm);color:var(--muted);border:1px solid var(--line-strong);white-space:nowrap}
.fx-tag.rec{color:var(--text);background:var(--surface-3)}
.fx-tag.soon{border-style:dashed;border-color:color-mix(in srgb,var(--chalk) 70%,transparent);color:var(--chalk)}
.fx-dl{display:grid;grid-template-columns:auto 1fr;gap:3px 10px;margin-top:8px;font-size:12.5px;line-height:1.55}
.fx-dl .dt{color:var(--muted);white-space:nowrap}
.fx-dl .dd{color:var(--text-2);min-width:0}
.fx-panel{margin-bottom:6px}
.fx-sub>.scard:first-child{margin-top:0}
.fx-ch .inl .selw{flex:1;min-width:0}
.fx-ch-fb{display:flex;flex-direction:column;gap:6px;margin-top:10px}
.fx-ch .fx-pad-btn{visibility:hidden;pointer-events:none}
.fx-ch .fx-hint{margin-top:8px}
.fx-ch .inl .selw select{width:100%}
.fx-tok .inl .field{font-variant-numeric:tabular-nums}
.fx-pad>.fr{padding:12px 0;border-bottom:1px solid var(--line)}
.fx-pad>.fr:last-child{border-bottom:0}
.fx-pad>.fr.fx-tok{padding-top:0}
.fx-pad>.fx-st,.fx-pad>.fx-row{margin:10px 0 0}
.fx-pad>:first-child{margin-top:0}
.fx-ch>.selw select{width:100%}
.fx-test .fx-msg{flex:1;min-width:160px}
.hooklist>.fx-acts{margin-top:4px}
.guide.fx-quiet{border-color:var(--line);background:var(--surface-1)}
.guide.fx-quiet h4{color:var(--text)}
:is(:lang(en),:lang(es)) .fx-oh b{letter-spacing:0}
/* 2.2 fix（REVIEW-1 视觉 2）：矮窗口（960x640 一类）里没选中的卡只留标题行，选中那张的面板和主按钮不用滚动就看得到 */
@media (max-height:760px){
  .fx-opts{gap:6px;margin-bottom:10px}
  .fx-opt{padding:11px 14px}
  .fx-opt:not(.on) .fx-dl{display:none}
  .fx-pad{padding:12px 0}
}
.fx-split{padding:0 0 12px;border-bottom:1px solid var(--line)}
/* 组排页上的同一块提示（R2-S3）：和"设置中转"行动带同一种底 */
.fx-psplit{padding:12px 16px;border-radius:var(--r-lg);background:var(--surface-1);box-shadow:inset 0 0 0 1px var(--line)}
.fx-psplit .fx-split{padding:0;border-bottom:0}
.fx-psplit .fx-st{margin-top:0}
.fx-psplit .fx-st[data-fk=warn] .dot{background:var(--warn);border-radius:1px;transform:rotate(45deg)}
.fx-notthis{margin-top:6px}
.fx-notthis>small{flex:1;min-width:200px;font-size:12.5px;line-height:1.55;color:var(--text-2)}
/* R2-S1：赛后战报没发出去时，顶栏战报芯片标成警告色 */
.chip.dc.fail{color:#FFD9A0;border-color:rgba(255,190,90,.4);background:rgba(255,190,90,.08)}
.chip.dc.fail .dot{background:#FFBE5A;box-shadow:none}
.fx-split .fx-acts{margin-top:8px}
.fx-ep .fx-epurl{margin:6px 0 0 15px;font-size:var(--fs-sm);color:var(--text-2);overflow-wrap:anywhere}
.fx-ep .fx-epurl code{font:var(--fs-sm)/1.5 ui-monospace,Menlo,Consolas,monospace;background:var(--surface-3);border:1px solid var(--line);border-radius:var(--r-sm);padding:1px 6px}
.fx-ep .fx-acts{margin-top:8px}
/* R-007 D1：押注小窗一行是「组排时开启押注」的子项：缩进；押注关着整行置灰 */
.scard .fr.fx-sub{padding-left:16px}
.fr.fx-sub .fx-acts{margin-top:0;flex-wrap:nowrap;flex:none}
.fr.fx-sub.dim{opacity:.5}
/* ---- 首次向导最后一页 ---- */
.wzx{display:grid;gap:8px;margin-top:18px}
.wzx-row{display:flex;align-items:center;gap:18px;padding:14px 16px;border-radius:var(--r-md);background:var(--surface-1);border:1px solid var(--line)}
.wzx-row .lb{flex:1;min-width:0}
.wzx-row .lb b{display:block;font-size:var(--fs-lg);font-weight:var(--fw-semibold);color:var(--text)}
.wzx-row .lb small{display:block;font-size:12.5px;line-height:1.6;color:var(--muted);margin-top:4px}
.wzx-row .lb small.wzx-note{color:var(--text-2)}
.wzx-row>.btn{flex:none}
`;
const st = document.createElement('style'); st.id = 'flowset-css'; st.textContent = css; document.head.append(st);
})();
