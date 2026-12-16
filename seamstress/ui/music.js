// 2.2 UI 刷新 A（DESIGN §1，George 2026-12-16 裁定）：配乐屏的"活力"。
//   1. 主角条「正在缝」（#mstrip，#groups 里第一个孩子，够高时 sticky）：歌名、场景、BPM、游戏声；缝线进度（已缝 = --gwen 实线 scaleX，
//      未缝 = 粉笔点线，每小节一个粉笔刻口），针 = 进度，每拍下扎 --stab（同一个 --beat，挂进 index.html 的 beatEls，不另开时钟）；
//      "本局"配乐线（只存在内存里，下一局开始清空）。
//   2. 换场景的接棒（分镜 §1.4 A）：旧歌名剪下（--d-cut --ease-exit）→ 线从旧卡飞到新卡（--d-handoff --ease-sew，针领路）→ 新歌名从左缝入
//      （--d-enter --ease-emph）→ 新卡缝一圈（#3）。250ms 内又换 = 上一次直接跳终态，只播最后一次。
//   3. 场景卡保持原样（George：不改卡片外观、保留试听按钮），只让卡上的光点动起来：正在播放的卡 —— 右上角光斑沿卡顶随播放进度漂移、
//      随 --beat 轻微放大（≤ 4%）、菱形光点和两枚十字绣随拍亮一下；其他卡只在悬停时轻轻回应（过渡，不循环）。
// 档位：full 全部；lite 只有 opacity / 颜色（无飞线、无下扎、无位移），进度按轮询跳；off 瞬时。空闲（没放歌）零循环：这里没有任何常驻订阅。
'use strict';
{
const W = window, MO = W.MO, D = MO.D, E = MO.E, EC = MO.EC;
const NS = 'http://www.w3.org/2000/svg';
const lvl = () => (MO.level ? MO.level() : 'off');
const tr = (k, v) => (typeof W.t === 'function' ? W.t(k, v) : k);
const $ = s => document.querySelector(s);
const sv = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.append(e); return e; };
const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const mmss = s => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };

// 游戏声三档（DESIGN §4.6，George：照常 / 调小 / 静音 = 1.0 / 0.4 / 0）；不在三档上的旧值 = "自定义 NN%"
const GS = [['keep', 1], ['lower', .4], ['mute', 0]];
const gsKey = v => { v = +v; if (!isFinite(v)) v = 1; const m = GS.find(([, x]) => Math.abs(x - v) < .005); return m ? m[0] : 'custom'; };
const gsLabel = v => { const k = gsKey(v); return k === 'custom' ? tr('gs_custom', {n: Math.round((+v || 0) * 100)}) : tr('gs_' + k); };

const S = {playing: '', paused: false, waiting: '', track: '', bpm: 0, pos: 0, dur: 0, at: 0, game: false, segs: [], gameAt: 0,
           seamW: 0, nx: NaN, k: NaN, glow: NaN, job: null, built: false};
let el = null;                      // 主角条的节点表

function sceneGroup(id) {
  const g = (typeof GROUPS !== 'undefined' ? GROUPS : []).find(x => x.items.some(m => m.id === id));
  return g ? tr('grp_' + g.group) : '';
}
const sceneName = id => (typeof W.sceneName === 'function' ? W.sceneName(id) : id);

// ---------- 主角条 ----------
function build() {
  const box = $('#groups'); if (!box) return null;
  let root = $('#mstrip');
  if (root && el) return el;
  root = h('div', 'ms'); root.id = 'mstrip'; root.setAttribute('role', 'region'); root.dataset.state = 'idle';
  const k = h('div', 'ms-k'); const dia = h('i', 'ms-dia'); dia.setAttribute('aria-hidden', 'true');
  const kk = h('span', 'ms-kk'), sc = h('span', 'ms-sc'); k.append(dia, kk, sc);
  const tl = h('div', 'ms-t'), title = h('span', 'ms-title'); tl.append(title);
  const spool = sv('svg', {viewBox: '0 0 24 24', class: 'ms-spool', 'aria-hidden': 'true'});
  sv('rect', {x: 6, y: 3, width: 12, height: 3, rx: 1}, spool); sv('rect', {x: 6, y: 18, width: 12, height: 3, rx: 1}, spool);
  sv('path', {d: 'M8.5 6v12M15.5 6v12', class: 'core'}, spool);
  tl.prepend(spool);
  const meta = h('div', 'ms-m');
  const btns = h('div', 'ms-btns');
  const pp = h('button', 'btn ms-pp'); pp.type = 'button'; pp.setAttribute('onclick', 'stopMusic(event)');   // 同一个"停止 = 暂停"（剪线小剪刀只认 onclick 里的 stopMusic）
  const sw = h('button', 'btn ms-sw'); sw.type = 'button'; sw.onclick = () => { if (S.playing && W.openDrawer) W.openDrawer(S.playing); };
  const mg = h('button', 'btn ghost ms-mg'); mg.type = 'button';
  mg.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.6"/></svg><span></span>';
  mg.onclick = () => { if (W.MANAGE) MANAGE.open({how: 'button', from: mg}); };
  btns.append(pp, sw, mg);
  const bar = h('div', 'ms-bar'), p0 = h('span', 'ms-pos'), p1 = h('span', 'ms-dur');
  const seam = h('div', 'ms-seam'), chalk = h('i', 'ms-chalk'), notch = h('i', 'ms-notch'), done = h('i', 'ms-done');
  const nd = sv('svg', {class: 'ms-needle', viewBox: '0 -2 11.2 4', width: 14, height: 5, 'aria-hidden': 'true'});
  sv('path', {d: 'M1.7 -1.9 7.2 -1.25 11 0 7.2 1.25 1.7 1.9Q0 1.9 0 0Q0 -1.9 1.7 -1.9Z', class: 'nb'}, nd);
  sv('ellipse', {cx: 3.3, cy: 0, rx: 1.8, ry: 1.25, class: 'ne'}, nd); sv('circle', {cx: 10.1, cy: 0, r: .95, class: 'nt'}, nd);
  seam.append(chalk, notch, done, nd);
  bar.append(p0, seam, p1);
  seam.setAttribute('role', 'progressbar'); seam.setAttribute('aria-valuemin', '0');
  const game = h('div', 'ms-game'), gk = h('span', 'ms-gk'), segs = h('div', 'ms-segs'); game.append(gk, segs);
  root.append(k, btns, tl, meta, bar, game);
  box.prepend(root);
  el = {root, k, kk, sc, title, tl, meta, pp, sw, mg, bar, p0, p1, seam, notch, done, nd, game, gk, segs};
  if (W.ResizeObserver) new ResizeObserver(() => { S.seamW = seam.clientWidth; S.nx = NaN; layoutNotches(); paintProgress(); fitSegs(); }).observe(seam);
  S.built = true;
  return el;
}

function nextScene() {           // 没在放歌时："进入对局后从「X」开始缝"——按当前客户端阶段推出下一个会响的场景
  const ph = (typeof lastPhase !== 'undefined' && lastPhase) || 'None';
  const m = {Lobby: 'matchmaking', Matchmaking: 'champ_select', ReadyCheck: 'champ_select', ChampSelect: 'rift', InProgress: 'rift', GameStart: 'rift'};
  return m[ph] || 'lobby';
}

function render() {
  const e = build(); if (!e) return;
  const st = !S.playing ? 'idle' : S.paused ? 'pause' : S.waiting ? 'wait' : 'play';
  e.root.dataset.state = st;
  e.root.setAttribute('aria-label', tr('now_sewing'));
  e.mg.lastChild.textContent = tr('manage_scenes'); e.mg.setAttribute('aria-label', tr('manage_scenes')); e.mg.title = tr('manage_tip');
  e.gk.textContent = tr('this_game');
  if (!S.playing) {
    setT(e.kk, tr('not_sewing'));
    setT(e.sc, '');
    setT(e.title, tr('not_sewing_d', {x: sceneName(nextScene())}));
    setT(e.meta, '');
    e.root.style.removeProperty('--ms-c');
  } else {
    const m = (typeof moments !== 'undefined' ? moments : {})[S.playing] || {};
    setT(e.kk, S.paused ? tr('ms_paused') : S.waiting ? tr('ms_waiting', {x: sceneName(S.waiting)}) : tr('now_sewing'));
    setT(e.sc, [sceneGroup(S.playing), sceneName(S.playing)].filter(Boolean).join(' · '));
    setT(e.title, S.track || sceneName(S.playing));
    e.title.title = S.track || '';
    const mv = typeof SET !== 'undefined' && SET && SET.moments && SET.moments[S.playing];
    const parts = [];
    if (m.type) parts.push(tr('kind_' + m.type) + (m.type === 'playlist' && m.label ? ' · ' + m.label : ''));
    if (S.bpm) parts.push(S.bpm + ' BPM');
    if (mv) parts.push(tr('game_sound') + ' ' + gsLabel(mv.game_volume));
    setT(e.meta, parts.join(' · '));
    e.root.style.setProperty('--ms-c', (typeof COLOR !== 'undefined' && COLOR[S.playing]) || 'var(--gold)');
  }
  e.pp.textContent = S.paused ? '▶' : '❚❚';
  e.pp.setAttribute('aria-label', tr(S.paused ? 'resume_play' : 'pause_play'));
  e.pp.title = tr(S.paused ? 'resume_play' : 'pause_play');
  setT(e.sw, tr('change_song'));
  e.pp.hidden = e.sw.hidden = !S.playing;
  e.bar.hidden = !S.playing;
  e.seam.classList.toggle('ind', !(S.dur > 0));
  setT(e.p1, S.dur > 0 ? mmss(S.dur) : '');
  e.seam.setAttribute('aria-label', tr('ms_progress'));
  renderSegs();
  layoutNotches(); paintProgress(true);
}
function setT(n, v) { if (n && n.textContent !== v) n.textContent = v; }

// 刻口：每小节（4 拍）一个；太密（< 6px）就每 2 / 4 / 8 小节一个。不知道时长或 BPM：不画
function layoutNotches() {
  if (!el) return;
  const w = S.seamW || el.seam.clientWidth;
  let px = 0;
  if (S.dur > 0 && S.bpm > 0 && w > 0) { px = w * (240 / S.bpm) / S.dur; while (px > 0 && px < 6) px *= 2; }
  if (px > 0) el.notch.style.setProperty('--bar', px.toFixed(2) + 'px'); else el.notch.style.removeProperty('--bar');
  el.notch.hidden = !(px > 0);
}
function curPos(now) {
  if (!(S.dur > 0)) return 0;
  const run = !S.paused && lvl() === 'full';
  return Math.min(S.dur, S.pos + (run ? Math.max(0, (now - S.at) / 1000) : 0));
}
function paintProgress(force, now = performance.now()) {
  if (!el || !S.playing) return;
  const w = S.seamW || (S.seamW = el.seam.clientWidth);
  const pos = curPos(now), k = S.dur > 0 ? pos / S.dur : 0;
  const nx = Math.round(k * w * 2) / 2;
  if (force || Math.abs(k - S.k) > .0005) { el.done.style.transform = `scaleX(${k.toFixed(4)})`; S.k = k; }
  if (force || nx !== S.nx) { el.nd.style.setProperty('--nx', nx + 'px'); S.nx = nx; }
  const p = mmss(pos); if (el.p0.textContent !== p) { el.p0.textContent = p; el.seam.setAttribute('aria-valuenow', Math.floor(pos)); el.seam.setAttribute('aria-valuemax', Math.floor(S.dur)); }
  // 正在播放的卡：右上角光斑沿卡顶随进度漂移（轮询节奏写一次，不每帧写）
  const c = document.getElementById('card-' + S.playing);
  if (c && lvl() !== 'off') {
    const gx = -Math.round(k * Math.max(0, c.clientWidth - 120));
    if (gx !== S.glow || force) { c.style.setProperty('--glow-x', gx + 'px'); S.glow = gx; }
  }
}

// ---------- 本局配乐线 ----------
function renderSegs() {
  if (!el) return;
  const show = S.segs.length > 0 && (S.game || !!S.playing);
  el.game.hidden = !show;
  if (!show) return;
  if (el.segs.childElementCount === segCount(S.segs.length)) { fitSegs(); return; }
  el.segs.textContent = '';
  S.segs.forEach((g, i) => {
    if (i) el.segs.append(h('i', 'ms-dash'));
    const s = h('span', 'ms-seg'); s.style.setProperty('--sc', (typeof COLOR !== 'undefined' && COLOR[g.id]) || 'var(--silver)');
    s.append(h('b', null, sceneName(g.id)), h('span', 'ms-tt', mmss(g.t))); el.segs.append(s);
  });
  fitSegs();
}
const segCount = n => (n ? 2 * n - 1 : 0);
function fitSegs() {                // 超出宽度：左侧折叠成"… 前 N 段"
  if (!el || el.game.hidden) return;
  const box = el.segs; box.querySelectorAll('.ms-fold').forEach(n => n.remove());
  [...box.children].forEach(n => { n.hidden = false; });
  let hid = 0;
  const kids = [...box.children];
  for (let i = 0; box.scrollWidth > box.clientWidth + 1 && i < kids.length - 1; i++) {
    kids[i].hidden = true; if (kids[i].classList.contains('ms-seg')) hid++;
  }
  if (hid) { const f = h('span', 'ms-fold', tr('game_folded', {n: hid})); box.prepend(f); for (let i = 0; box.scrollWidth > box.clientWidth + 1 && i < kids.length - 1; i++) { if (!kids[i].hidden) { kids[i].hidden = true; if (kids[i].classList.contains('ms-seg')) hid++; } } f.textContent = tr('game_folded', {n: hid}); }
}

// ---------- 换场景：接棒 ----------
function finishJob() {
  const j = S.job; if (!j) return;
  S.job = null; j.dead = true;
  for (const a of j.anims) try { a.finish(); } catch (_) {}
  for (const n of j.nodes) n.remove();
}
function visibleIn(r, box) { return r.width > 0 && r.bottom > box.top + 8 && r.top < box.bottom - 8; }
function handoff(from, to) {
  finishJob();
  const L = lvl(); if (L === 'off' || !el || (W.NAV && NAV.page !== 'music') || document.hidden) return;
  const j = S.job = {anims: [], nodes: [], dead: false};
  const t = el.title;
  if (L === 'lite') {           // lite：歌名交叉淡入 ≤ --d-lite，无飞线、无缝圈
    j.anims.push(t.animate([{opacity: 0}, {opacity: 1}], {duration: D.lite, easing: EC.out}));
    return;
  }
  // 0：旧歌名剪下（--d-cut --ease-exit）
  if (S.prevTitle) {
    const ghost = h('span', 'ms-ghost', S.prevTitle); ghost.setAttribute('aria-hidden', 'true');
    el.tl.append(ghost); j.nodes.push(ghost);
    j.anims.push(ghost.animate([{opacity: 1, transform: 'translateY(0)'}, {opacity: 0, transform: 'translateY(6px)'}], {duration: D.cut, easing: EC.exit, fill: 'forwards'}));
  }
  // --d-cut 起：新歌名从左缝入（clip-path，--d-enter --ease-emph）
  j.anims.push(t.animate([{clipPath: 'inset(0 100% 0 0)'}, {clipPath: 'inset(0 0 0 0)'}], {duration: D.enter, delay: D.cut, easing: EC.emph, fill: 'backwards'}));
  // 本局线末尾新的一节（opacity + translateX 8 → 0，--d-base）
  const last = el.segs.lastElementChild;
  if (last && !el.game.hidden) j.anims.push(last.animate([{opacity: 0, transform: 'translateX(8px)'}, {opacity: 1, transform: 'none'}], {duration: D.base, delay: D.cut, easing: EC.out, fill: 'backwards'}));
  // --d-anticip 起：线从旧卡飞到新卡（针领路）
  const box = $('#groups').getBoundingClientRect();
  const a = from && document.getElementById('card-' + from), b = document.getElementById('card-' + to);
  let ra = a && a.getBoundingClientRect(), rb = b && b.getBoundingClientRect();
  if (!ra || !visibleIn(ra, box)) ra = el.k.querySelector('.ms-dia').getBoundingClientRect();
  if (rb && !visibleIn(rb, box)) { const hd = b.closest('.group') && b.closest('.group').querySelector('h2'); rb = hd ? hd.getBoundingClientRect() : null; if (rb && !visibleIn(rb, box)) rb = null; }
  const layer = $('.mo-layer');
  if (rb && layer) {
    const x0 = ra.left + ra.width * .5, y0 = ra.top + Math.min(ra.height / 2, 24), x1 = rb.left + 14, y1 = rb.top + Math.min(rb.height / 2, 20);
    const cx = (x0 + x1) / 2, cy = Math.min(y0, y1) - Math.max(24, Math.abs(x1 - x0) * .12);
    const g = sv('g', {class: 'ms-thread'}, layer); j.nodes.push(g);
    const p = sv('path', {d: `M${x0.toFixed(1)} ${y0.toFixed(1)} Q${cx.toFixed(1)} ${cy.toFixed(1)} ${x1.toFixed(1)} ${y1.toFixed(1)}`, fill: 'none', style: 'stroke:var(--silver)', 'stroke-width': 1.2, 'stroke-linecap': 'round'}, g);
    const len = p.getTotalLength(); p.style.strokeDasharray = `${len} ${len}`; p.style.strokeDashoffset = len;
    const nh = W.RECAP ? (RECAP.ensureCss && RECAP.ensureCss(), RECAP.needleHead(g, x0, y0, 1.2)) : null;
    if (nh) nh.style.opacity = 0;
    const t0 = MO.now() + D.anticip;
    MO.run(v => {
      if (j.dead) return false;
      const kk = Math.max(0, Math.min(1, (v - t0) / D.handoff)), k = E.sew(kk);
      p.style.strokeDashoffset = (len * (1 - k)).toFixed(1);
      if (nh) {
        const q = p.getPointAtLength(len * k), q2 = p.getPointAtLength(Math.min(len, len * k + 1));
        nh.setAttribute('transform', `translate(${q.x.toFixed(1)} ${q.y.toFixed(1)}) rotate(${(Math.atan2(q2.y - q.y, q2.x - q.x) * 180 / Math.PI).toFixed(1)}) scale(1.2)`);
        nh.style.opacity = v < t0 || kk >= 1 ? 0 : 1;
      }
      if (kk >= 1) {              // 线到了：新卡缝一圈（#3），线 --d-fast 淡出
        j.anims.push(g.animate([{opacity: 1}, {opacity: 0}], {duration: D.fast, easing: EC.out, fill: 'forwards'}));
        if (b && typeof W.stitch === 'function') W.stitch(b);
        MO.wait(D.fast).then(() => { g.remove(); if (S.job === j) S.job = null; });
        return false;
      }
    });
  } else if (b && typeof W.stitch === 'function') MO.wait(D.anticip + D.handoff).then(() => { if (!j.dead) W.stitch(b); if (S.job === j) S.job = null; });
}

// ---------- 状态 ----------
function onState(s) {
  const prev = S.playing, wasGame = S.game;
  const now = performance.now();
  S.game = !!s.game;
  if (S.game && !wasGame) { S.segs = []; S.gameAt = now; }          // 新的一局：本局线清空
  const changed = (s.playing || '') !== prev;
  S.prevTitle = el ? el.title.textContent : '';
  S.playing = s.playing || ''; S.paused = !!s.paused; S.waiting = s.waiting || ''; S.track = s.track || '';
  S.bpm = s.bpm || 0;
  const dur = +s.dur || 0, pos = +s.pos || 0;
  S.dur = dur; S.pos = pos; S.at = now;
  if (changed && S.playing && S.game) S.segs.push({id: S.playing, t: (now - (S.gameAt || now)) / 1000});
  if (changed && prev) { const c = document.getElementById('card-' + prev); if (c) c.style.removeProperty('--glow-x'); S.glow = NaN; }
  render();
  if (changed && S.playing && prev !== undefined && S.built && S.seen) handoff(prev, S.playing);
  S.seen = true;
}
// 卡片重画之后（loadMoments）：光斑位置补一次
function onCards() { S.glow = NaN; if (S.playing) paintProgress(true); else render(); }
function tick(now) { if (S.playing && !S.paused) paintProgress(false, now); }

const css = document.createElement('style'); css.id = 'music-css';
css.textContent = `
#mstrip{--ms-c:var(--gold);position:relative;z-index:3;margin:-22px -26px 18px;padding:14px 26px 12px;display:grid;
  grid-template-columns:minmax(0,1fr) auto;column-gap:16px;row-gap:2px;align-items:center;
  background:linear-gradient(180deg,color-mix(in srgb,var(--bg) 96%,transparent),color-mix(in srgb,var(--bg) 90%,transparent));border-bottom:1px solid var(--line)}
@container (min-height:600px){#mstrip{position:sticky;top:-22px}}
#mstrip>*{min-width:0}
.ms-k{grid-column:1;display:flex;align-items:center;gap:8px;font-size:12px;line-height:1.3;color:var(--muted)}
:lang(zh) .ms-k{letter-spacing:.08em}
.ms-dia{width:8px;height:8px;border-radius:2px;transform:rotate(45deg);background:var(--ms-c);flex:none}
.ms-sc{color:var(--text-2)}
.ms-sc:not(:empty)::before{content:"·";margin-right:8px;color:var(--faint)}
.ms-btns{grid-column:2;grid-row:1 / span 3;display:flex;align-items:center;gap:8px}
.ms-btns .btn{padding:7px 12px;white-space:nowrap}
.ms-pp{min-width:40px;font-size:12px;letter-spacing:0}
.ms-mg{display:inline-flex;align-items:center;gap:6px;color:var(--text-2)}
.ms-mg svg{width:15px;height:15px;flex:none;fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:2.4 2}
.ms-t{grid-column:1;position:relative;display:flex;align-items:center;gap:10px;min-width:0}
.ms-title{font-size:28px;font-weight:800;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.ms-ghost{position:absolute;left:0;top:0;font-size:28px;font-weight:800;line-height:1.2;white-space:nowrap;pointer-events:none}
.ms-spool{display:none;width:22px;height:22px;flex:none;fill:var(--silver-lo);stroke:none}
.ms-spool .core{fill:none;stroke:var(--chalk);stroke-width:1.2;stroke-dasharray:2 2}
.ms-m{grid-column:1;font-size:13px;line-height:1.4;color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-m:empty{display:none}
.ms-bar{grid-column:1 / -1;display:flex;align-items:center;gap:10px;margin-top:10px;max-width:1400px;font:12px/1 var(--mono);color:var(--muted);font-variant-numeric:tabular-nums}
.ms-bar[hidden]{display:none}
.ms-pos,.ms-dur{flex:none;min-width:34px}.ms-dur{text-align:right}
.ms-seam{position:relative;flex:1;height:14px;min-width:0}
.ms-chalk{position:absolute;left:0;right:0;top:6px;height:2px;opacity:.7;background:repeating-linear-gradient(90deg,var(--chalk) 0 2px,transparent 2px 6px)}
.ms-notch{position:absolute;left:0;right:0;top:3px;height:8px;opacity:.85;background:repeating-linear-gradient(90deg,var(--silver-lo) 0 1px,transparent 1px var(--bar,40px))}
.ms-notch[hidden]{display:none}
.ms-done{position:absolute;left:0;top:2px;width:100%;height:10px;transform-origin:0 50%;transform:scaleX(0);
  background:linear-gradient(var(--gwen),var(--gwen)) 0 50%/100% 2px no-repeat,var(--bg)}
.ms-needle{position:absolute;left:0;top:50%;overflow:visible;transform:translate(calc(var(--nx,0px) - 13px),calc(-50% + var(--beat,0) * var(--stab)))}
html:not([data-motion=full]) .ms-needle{transform:translate(calc(var(--nx,0px) - 13px),-50%)}
.ms-needle .nb{fill:var(--silver);stroke:var(--silver-lo);stroke-width:.4}.ms-needle .ne{fill:var(--bg-deep)}.ms-needle .nt{fill:var(--mist)}
.ms-seam.ind .ms-done{display:none}
.ms-game{grid-column:1 / -1;display:flex;align-items:center;gap:10px;margin-top:6px;font-size:12px;color:var(--muted);min-width:0}
.ms-game[hidden]{display:none}
.ms-gk{flex:none;color:var(--text-2)}
.ms-segs{display:flex;align-items:center;gap:8px;min-width:0;flex:1;overflow:hidden;white-space:nowrap}
.ms-seg{display:inline-flex;align-items:baseline;gap:6px;flex:none}
.ms-seg b{font-weight:500;color:var(--text-2)}
.ms-seg:last-child b{color:var(--text)}
.ms-seg .ms-tt{font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--muted)}   /* qa-1 #9：--faint 只有 2.6–3.0:1，可读文字一律 --muted *
.ms-dash{flex:none;width:18px;height:0;border-top:1px dashed var(--silver-lo);opacity:.8}
.ms-seg[hidden],.ms-dash[hidden]{display:none}
.ms-fold{flex:none;color:var(--muted)}
#mstrip[data-state=idle]{row-gap:4px}
#mstrip[data-state=idle] .ms-title{font-size:16px;font-weight:500;color:var(--text-2)}
#mstrip[data-state=idle] .ms-spool{display:block}
#mstrip[data-state=idle] .ms-dia{background:var(--faint)}
#mstrip[data-state=pause] .ms-title{color:var(--text-2)}
@container (max-width:1000px){.ms-title,.ms-ghost{font-size:24px}.ms-mg span{display:none}.ms-btns .btn{padding:7px 10px}}
.ms-thread{pointer-events:none}
/* 卡片光点（George 2026-12-16：卡片外观不改，光点要动）。光斑 = .glow，菱形光点 = .name i（+ 晕 ::after），十字绣 = .xst。
   只动 transform / opacity；正在播放 = 进度 + --beat 驱动（transition:none，--beat 每帧变）；其他卡只在悬停时过渡一次。空闲零循环。 */
.card .name i{position:relative}
.card .name i::after{content:"";position:absolute;inset:-7px;border-radius:50%;pointer-events:none;opacity:0;
  background:radial-gradient(circle,color-mix(in srgb,var(--c) 60%,transparent) 0,transparent 70%)}
html[data-motion=full] .card .glow{transition:transform var(--d-slow) var(--ease-out),opacity var(--d-slow) var(--ease-out)}
html[data-motion=full] .card .name i{transition:transform var(--d-fast) var(--ease-out)}
.card .name i::after{transition:opacity var(--d-fast) var(--ease-out)}
html[data-motion=off] .card .name i::after{transition:none}
@media (hover:hover) and (pointer:fine){
  html[data-motion=full] .card:not(.active):not(.off):hover .glow{transform:translate(-14px,10px) scale(1.12)}
  html[data-motion=full] .card:not(.active):not(.off):hover .name i{transform:rotate(45deg) scale(1.15)}
  .card:not(.active):not(.off):hover .name i::after{opacity:.55}
}
.card.active .glow{transform:translateX(var(--glow-x,0px)) scale(1.6)}
html[data-motion=full] .card.active .glow{transition:none;transform:translateX(var(--glow-x,0px)) scale(calc(1.6 * (1 + .04 * var(--beat,0))));opacity:calc(.85 + .15 * var(--beat,0))}
html[data-motion=full] .card.active .name i{transition:none;transform:rotate(45deg) scale(calc(1 + .12 * var(--beat,0)))}
html[data-motion=full] .card.active .name i::after{transition:none;opacity:calc(.2 + .6 * var(--beat,0))}
html[data-motion=full] .card.active .xst{opacity:calc(.5 + .35 * var(--beat,0))}
html:not([data-motion=full]) .card.active .name i::after{opacity:.35}
html[data-motion=off] .card.active .glow{transform:scale(1.6)}
`;
document.head.append(css);
document.addEventListener('i18n:applied', () => { if (el) { el.segs.textContent = ''; render(); } });
document.addEventListener('nav:change', finishJob);
build(); render();

W.MUSIC = {onState, onCards, tick, beatEls: () => (el && S.playing ? [el.nd] : []), gsKey, gsLabel, GS, finishJob, _S: S};
}
