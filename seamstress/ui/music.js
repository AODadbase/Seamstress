// 2.2 UI 刷新 A（DESIGN §1，George 2026-12-16 裁定）：配乐屏的"活力"。
//   1. 主角条「正在缝」（#mstrip，#groups 里第一个孩子，够高时 sticky）：歌名、场景、BPM、游戏声；缝线进度（已缝 = --gwen 实线 scaleX，
//      未缝 = 粉笔点线，每小节一个粉笔刻口），针 = 进度，每拍下扎 --stab（同一个 --beat，挂进 index.html 的 beatEls，不另开时钟）；
//      "本局"配乐线（只存在内存里，下一局开始清空）。
//   2. 换场景（R-007 PR C 改）：旧歌名 --d-exit-title 先退 → 新歌名晚 --d-enter-title-delay 再 --d-enter-title 揭开；被点的卡到右栏歌名
//      一条 --gwen 虚线（--d-link-reveal 揭开，--d-link 内淡出）。再换 = 上一次直接跳终态，只播最后一次。
//   3. 场景卡保持原样（George：不改卡片外观、保留试听按钮），只让卡上的光点动起来：正在播放的卡 —— 右上角光斑沿卡顶随播放进度漂移、
//      随 --beat 轻微放大（≤ 4%）、菱形光点和两枚十字绣随拍亮一下；其他卡只在悬停时轻轻回应（过渡，不循环）。
//   4. 缝线上的 DJ 音浪（George 2026-12-17："随着音乐起伏剧烈、颜色不一样的 dj 式音浪"）：#ms-wave 一张 canvas，缝线高 60px，
//      ≤ 104 根镜像频谱柱以缝线为中线上下长（左低频踩拍猛砸、中军鼓、右高频快抖，一条跟拍游走的包络；快起快落、无峰值帽），
//      横向色带 金→热粉→紫→格温蓝→青（token 提饱和）+ 柱尖提亮 + 场景色轻染；已缝全彩、未缝去饱和 40%。只在 index.html 那一个 rAF 的 MUSIC.tick 里画（full + 放歌）；暂停 / lite / off = 一张定格频谱，变化时补画一次。
//   5. 没在放歌就整条收起（George 2026-12-17："没进大厅或者主动试听就隐藏"）：grid-template-rows 1fr ↔ 0fr，进 --d-slow、出 --d-base；
//      收完 hidden + inert + aria-hidden，不占位、不可聚焦。首次加载没在放 = 直接隐藏，不播动画。
//   6. R-007 B1（V4.1 §4 / §6）：主角条从 #groups 顶上搬进右栏 #rail（≥ 1100 宽：竖排，歌名 → 元信息 → 音浪 → 按钮 → 音量 → 本局时间轴；
//      < 1100 宽：右栏收成底栏，一行放 标签 / 歌名 / 元信息、按钮、音量图标，本局时间轴收进「本局」按钮的弹层）。出现 / 收起只做透明度
//      （右栏里不再推开卡片，不用行高动画）；k 行文案「正在播放」（DESIGN-V4 §1）。
//   7. 配乐音量滑块（DESIGN-V4 §4）：调的是 general.music_volume（内置播放器），和设置 › 声音 同一个值双向同步。拖动 / 点击 / 方向键 / PageUp·PageDown /
//      Home·End / 滚轮；点喇叭静音、再点恢复静音前的音量（为 0 时恢复到 50）。填充和圆点由同一个 --v 推出（填充 scaleX(--v)、圆点所在层 translateX(--v × 100%)），
//      填充终点 = 圆点中心（tests/ui/test_shell_b1.py::test_volume_fill_ends_at_thumb_center_pixels 截图实量）。2.4.1 PR B：外接播放器（state.external）时
//      不再禁用，改调 general.music_volume_ext（外接播放器在系统音量合成器里的音量，默认 100% = 不动）。每个键只有一个保存入口（volCommit），设置页滑条也走它（review B-1）。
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
           seamW: 0, nx: NaN, k: NaN, glow: NaN, job: null, built: false, vis: false, visSeq: 0, ext: false};
let el = null;                      // 主角条的节点表

function sceneGroup(id) {
  const g = (typeof GROUPS !== 'undefined' ? GROUPS : []).find(x => x.items.some(m => m.id === id));
  return g ? tr('grp_' + g.group) : '';
}
const sceneName = id => (typeof W.sceneName === 'function' ? W.sceneName(id) : id);
// round9 PR-3：新外观（<html data-look> 不为空）开着时经典主角条藏在 #rail 里不显示；数据照常更新（切回经典时直接是对的），
// 但经典自己的换场景演出（接棒、连线、歌名揭开）不播，音浪数据改按 #stage 的波形盒推（stage.js），每次状态变化后由 STAGE.commit 同帧提交新骨架
const stageOn = () => !!(W.STAGE && W.STAGE.on());
const stageCommit = () => { if (stageOn()) W.STAGE.commit(); };

// ---------- 主角条 ----------
function build() {
  const box = $('#rail') || $('#groups'); if (!box) return null;
  let root = $('#mstrip');
  if (root && el) return el;
  root = h('div', 'ms'); root.id = 'mstrip'; root.setAttribute('role', 'region'); root.dataset.state = 'idle';
  root.hidden = true; root.inert = true; root.setAttribute('aria-hidden', 'true');      // 没在放歌 = 收起（首次加载不播动画）
  const clip = h('div', 'ms-clip'), inner = h('div', 'ms-in'); clip.append(inner); root.append(clip);
  const k = h('div', 'ms-k'); const dia = h('i', 'ms-dia'); dia.setAttribute('aria-hidden', 'true');
  const kk = h('span', 'ms-kk'), sc = h('span', 'ms-sc'); k.append(dia, kk, sc);
  const tl = h('div', 'ms-t'), title = h('span', 'ms-title'); tl.append(title);
  const meta = h('div', 'ms-m');
  const btns = h('div', 'ms-btns');
  const pp = h('button', 'btn ms-pp'); pp.type = 'button'; pp.setAttribute('onclick', 'stopMusic(event)');   // 同一个"停止 = 暂停"（剪线小剪刀只认 onclick 里的 stopMusic）
  const sw = h('button', 'btn ms-sw'); sw.type = 'button'; sw.onclick = () => { if (S.playing && W.openDrawer) W.openDrawer(S.playing); };
  const mg = h('button', 'btn ghost ms-mg'); mg.type = 'button';
  mg.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.6"/></svg><span></span>';
  mg.onclick = () => { if (W.MANAGE) MANAGE.open({how: 'button', from: mg}); };
  // < 1100（底栏）：本局时间轴收进这个按钮的弹层（PM 小项：960 宽也能看到本局）。≥ 1100 时隐藏（时间轴直接在右栏里）
  const gb = h('button', 'btn ghost ms-gbtn'); gb.type = 'button'; gb.setAttribute('aria-expanded', 'false'); gb.setAttribute('aria-controls', 'ms-game');
  gb.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5.5 4h8M5.5 8h8M5.5 12h8"/><circle cx="2.6" cy="4" r="1"/><circle cx="2.6" cy="8" r="1"/><circle cx="2.6" cy="12" r="1"/></svg><span></span>';
  gb.onclick = () => gameOpen(!root.classList.contains('gopen'));
  btns.append(pp, sw, mg, gb);
  const vol = buildVol();
  const bar = h('div', 'ms-bar'), p0 = h('span', 'ms-pos'), p1 = h('span', 'ms-dur');
  const seam = h('div', 'ms-seam'), chalk = h('i', 'ms-chalk'), notch = h('i', 'ms-notch'), done = h('i', 'ms-done');
  const nd = sv('svg', {class: 'ms-needle', viewBox: '0 -2 11.2 4', width: 14, height: 5, 'aria-hidden': 'true'});
  sv('path', {d: 'M1.7 -1.9 7.2 -1.25 11 0 7.2 1.25 1.7 1.9Q0 1.9 0 0Q0 -1.9 1.7 -1.9Z', class: 'nb'}, nd);
  sv('ellipse', {cx: 3.3, cy: 0, rx: 1.8, ry: 1.25, class: 'ne'}, nd); sv('circle', {cx: 10.1, cy: 0, r: .95, class: 'nt'}, nd);
  const wave = h('canvas', 'ms-wave'); wave.id = 'ms-wave'; wave.setAttribute('aria-hidden', 'true');
  seam.append(chalk, notch, done, wave, nd);
  bar.append(p0, seam, p1);
  seam.setAttribute('role', 'progressbar'); seam.setAttribute('aria-valuemin', '0');
  const game = h('div', 'ms-game'), gk = h('span', 'ms-gk'), segs = h('div', 'ms-segs'); game.append(gk, segs); game.id = 'ms-game'; game.setAttribute('role', 'group');
  const qu = buildQueue();
  inner.append(k, btns, tl, meta, bar, vol.root, game, qu.root);
  box.append(root);
  if (W.SKIP && SKIP.watch) SKIP.watch();              // 「跳到播放控制」只观察播放器和它的祖先（index.html SKIP.watch）
  el = {root, inner, k, kk, sc, title, tl, meta, pp, sw, mg, gb, bar, p0, p1, seam, notch, done, nd, wave, wx: wave.getContext('2d'), game, gk, segs, vol, qu};
  if (W.ResizeObserver) new ResizeObserver(() => { S.seamW = seam.clientWidth; S.nx = NaN; layoutNotches(); paintProgress(); fitSegs(); waveFit(); waveStill(true); }).observe(seam);
  S.built = true;
  return el;
}

function render() {
  const e = build(); if (!e) return;
  const st = !S.playing ? 'idle' : S.paused ? 'pause' : S.waiting ? 'wait' : 'play';
  e.root.dataset.state = st;
  setVis(!!S.playing);
  if (!S.playing || S.paused) breathe(0, false);          // R-007 PR C：停 / 暂停那一刻收起呼吸圈（rAF 已经不来了）
  if (!S.playing) return;            // 收起中：保留最后一首的样子淡出（不清空、不跳版）
  e.root.setAttribute('aria-label', tr('now_sewing'));
  e.mg.lastChild.textContent = tr('manage_scenes'); e.mg.setAttribute('aria-label', tr('manage_scenes')); e.mg.title = tr('manage_tip');
  e.gk.textContent = tr('this_game'); e.game.setAttribute('aria-label', tr('this_game'));
  setT(e.gb.lastChild, tr('this_game')); e.gb.title = tr('ms_game_tip');
  volRender();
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
  e.pp.textContent = S.paused ? '▶' : '❚❚';
  e.pp.setAttribute('aria-label', tr(S.paused ? 'resume_play' : 'pause_play'));
  e.pp.title = tr(S.paused ? 'resume_play' : 'pause_play');
  setT(e.sw, tr('change_song'));
  e.seam.classList.toggle('ind', !(S.dur > 0)); e.bar.classList.toggle('ind', !(S.dur > 0));
  setT(e.p1, S.dur > 0 ? mmss(S.dur) : '');
  e.seam.setAttribute('aria-label', tr('ms_progress'));
  renderSegs(); queueRender();
  layoutNotches(); paintProgress(true);
  if (!waveLive()) waveStill(); else if (!WV.last) waveStill(true);     // 在放但 rAF 还没来（别的屏 / 模态框挡着）：先垫一帧静态，不留空白缝线
}
function focusCards() {            // 第一张场景卡的按钮（没有就是 #groups）
  const g = $('#groups'), c = g && g.querySelector('.card button:not([disabled])');
  const to = c || g; if (to) { if (!c && !to.hasAttribute('tabindex')) to.setAttribute('tabindex', '-1'); to.focus({preventScroll: true}); }
}
// 显示 / 收起（SKILL §3.2 进比出慢）。R-007 B1：主角条在右栏 / 底栏里，出现不推开任何东西，只做透明度：
// full = 进 --d-slow（晚 --stagger）、出 --d-base（内容 --d-fast 先淡）；lite = --d-lite；off = 瞬时。收起一开始就 inert + aria-hidden，收完 hidden。
// 右栏 .playing：≥ 1100 时右栏的空闲说明淡出 / 淡入；< 1100 时没在放歌整条底栏不出现。中途反向 = CSS 过渡从当前值折返。
function setVis(on) {
  const r = el.root, rail = r.parentElement && r.parentElement.id === 'rail' ? r.parentElement : null;
  if (on === S.vis) return;
  S.vis = on; const seq = ++S.visSeq, L = lvl();
  if (on) {
    r.inert = false; r.removeAttribute('aria-hidden');
    if (rail) rail.classList.add('playing');
    if (r.hidden) { r.hidden = false; if (S.seen && L !== 'off') void r.offsetHeight; }     // 从 display:none 出来：先按收起态排一次版，过渡才有起点
    if (!S.seen || L === 'off') { snap(r, rail, () => r.classList.add('on')); }
    else {
      r.classList.add('on');
      if (L === 'full') {           // 次要动作（晚 --d-enter-title-delay）：歌名从左揭开，和换场景的揭开同一个动作
        finishJob();
        S.job = {anims: [el.title.animate([{clipPath: 'inset(0 100% 0 0)'}, {clipPath: 'inset(0 0 0 0)'}], {duration: D.enterTitle, delay: D.enterTitleDelay, easing: EC.out, fill: 'backwards'})], nodes: [], dead: false};
      }
    }
    S.seamW = el.seam.clientWidth; S.nx = NaN; waveFit();
  } else {
    const hadFocus = r.contains(document.activeElement);
    r.inert = true; r.setAttribute('aria-hidden', 'true');
    gameOpen(false);
    if (hadFocus) focusCards();     // 焦点在主角条里（如刚按了暂停）：别掉回 <body>，交给第一张场景卡
    finishJob();
    const done = () => { if (seq === S.visSeq) { r.hidden = true; if (rail) rail.classList.remove('playing'); } };
    if (L === 'off' || !S.seen) snap(r, rail, () => { r.classList.remove('on'); done(); });
    else { r.classList.remove('on'); MO.wait(L === 'full' ? D.base : D.lite).then(done); }
  }
}
// 瞬时切换（首次加载 / off）：主角条和右栏的空闲说明一起跳到终态（QA M2：首帧不让空闲说明在已出现的主角条下面再淡出 140ms）
function snap(r, rail, f) {
  r.classList.add('ms-snap'); if (rail) rail.classList.add('rail-snap');
  f(); void r.offsetHeight;
  r.classList.remove('ms-snap'); if (rail) rail.classList.remove('rail-snap');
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
  // R-007 PR C：卡片下沿的进度线（index.html .card .prog）——只写 transform（scaleX），不触发布局；三档都跟进度（lite / off 按轮询跳，不插值）
  const pg = c && c.querySelector(':scope > .prog');
  if (pg && (force || pg._k !== S.k)) { pg.style.transform = `scaleX(${S.k.toFixed(4)})`; pg._k = S.k; }
  if (c && lvl() !== 'off') {
    const gx = -Math.round(k * Math.max(0, c.clientWidth - 120));
    if (gx !== S.glow || force) { c.style.setProperty('--glow-x', gx + 'px'); S.glow = gx; }
  }
}

// ---------- 缝线上的音浪（#ms-wave）：DJ 式频谱（George 2026-12-17："随着音乐起伏剧烈、颜色不一样的 dj 式音浪"） ----------
// 镜像柱：每根柱从缝线（中线 y = --wv-cy）同时向上、向下长（DJ 台 / 广播 EQ 那种），同样高度里视觉振幅翻倍；针就扎在中线上。
// 左 = 低频（每拍猛砸到顶）、中 = 军鼓（2、4 拍）、右 = 高频（快速抖）；再叠一条跟着拍子横向游走的包络（"浪"）。没有 FFT：
// 由 energy（后端真实响度）+ 拍点 + 逐柱噪声合成，逐柱快起快落。不画峰值帽（短柱上浮着的帽像一排碎屑，review 2026-12-17）。
// 颜色（George 点名"颜色不一样"）：横向一条色带（低频 金 → 热粉、中频 紫、高频 格温蓝 → 青），都由 token 提饱和得到（vivid()），
//   不是通用彩虹（没有红 / 绿）；竖向越靠柱尖越亮（雾白），中线附近略压暗出厚度；场景色轻染 10%。
// 已缝（针左）= 全彩；未缝 = 同一排柱照样跳，但用去饱和色带 + 40% 不透明（灰度下也分得开）；不知道时长 = 整排全彩、不画针。
// 像素对齐：x / 宽 / 高取整到设备像素，DPR 上限 2；渐变只在尺寸 / 场景色 / 主题变化时重建。每帧 = 1 clear + 2 次 fill（已缝 / 未缝各一条路径）+ 2 个整幅合成矩形。
const WAVE_MAX = 104, WAVE_PITCH = 6, WAVE_H = 60, WAVE_PAD = 4, WAVE_GAP_L = 15, WAVE_GAP_R = 3;
const WV = {dpr: 0, w: 0, hgt: 0, n: 0, x: [], bw: 0, u: [], base: [], f1: [], f2: [], p1: [], p2: [], hr: [], hp: [], hv: [], hs: null, ks: [],
  h: null, seed: '', col: null, gk: '', g: null, t: NaN, bPrev: 0, beats: 0, bAt: NaN, bPer: .5, kick: 0, snare: 0, kAmp: 1, draws: 0,
  settleSeq: 0, settling: false};
const waveCy = () => WAVE_H / 2;          // 中线：柱子上下对称地从这里长出去
function hexRgb(s) {
  s = String(s).trim(); let m = /^#([0-9a-f]{3,8})$/i.exec(s);
  if (m) { let x = m[1]; if (x.length < 6) x = [...x.slice(0, 3)].map(c => c + c).join(''); return [0, 2, 4].map(i => parseInt(x.slice(i, i + 2), 16)); }
  m = /rgba?\(([^)]+)\)/.exec(s); return m ? m[1].split(/[ ,/]+/).slice(0, 3).map(Number) : [154, 166, 204];
}
function hsl([r, g, b]) {
  r /= 255; g /= 255; b /= 255; const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1)), h = mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
}
const hslCss = (h, s, l, a = 1) => `hsla(${h.toFixed(1)},${(Math.min(1, s) * 100).toFixed(1)}%,${(l * 100).toFixed(1)}%,${a})`;
// 由 token 派生的"鲜艳版"：同色相，饱和度拉满一截、亮度压到 .62 左右（粉彩 token 在深底上太淡，一排看过去全是浅蓝）
const vivid = (c, s = .9, l = .63, dh = 0) => { const [h, s0] = hsl(hexRgb(c)); return hslCss(h + dh, Math.max(s0, s), l); };
const muted = (c) => { const [h, s0] = hsl(hexRgb(c)); return hslCss(h, s0 * .45, .62); };      // 未缝：色相还认得出，但灰下去一大截
function waveCols() {
  const cs = getComputedStyle(document.documentElement), g = (n, d) => cs.getPropertyValue(n).trim() || d;
  const C = {gold: g('--gold', '#E8C77A'), pink: g('--stitch-pink', '#F4A9C8'), lav: g('--lavender', '#C9B8F0'), gwen: g('--gwen', '#7BA4F0'),
    teal: g('--cat-games', '#7FD1C7'), mist: g('--mist', '#EEF3FF'), chalk: g('--chalk', '#9AA6CC'), bg: g('--bg-deep', '#070B1C'),
    silver: g('--silver', '#C7CFDF'), muted: g('--muted', '#9AA6CC'), light: document.documentElement.dataset.theme === 'blue-white',
    // round9 PR-4：丝绸丝带（ribbon）的三样：已播放 = --stage-hi-lo → --stage-hi 提亮，未播放 = --gwen-hi 薄纱，中线 = --text
    hi: g('--stage-hi', '#62D4FF'), hiLo: g('--stage-hi-lo', '#2F8BFF'), un: g('--gwen-hi', '#B4CCFF'), text: g('--text', '#F5F7FF')};
  { const a = hexRgb(C.hi), b = hexRgb(C.text); C.hiPale = `rgb(${a.map((v, i) => Math.round(v * .55 + b[i] * .45)).join(',')})`; }
  // 色带：0 金（超低频）→ .2 热粉 → .45 紫（--lavender 往紫拧 8°）→ .7 格温蓝 → 1 青
  C.band = [[0, vivid(C.gold, .9, .6)], [.2, vivid(C.pink, .92, .64)], [.45, vivid(C.lav, .78, .68, 8)], [.7, vivid(C.gwen, .88, .64)], [1, vivid(C.teal, .7, .58)]];
  C.bandMuted = [[0, muted(C.gold)], [.2, muted(C.pink)], [.45, muted(C.lav)], [.7, muted(C.gwen)], [1, muted(C.teal)]];
  WV.col = C; WV.gk = ''; WV.colTheme = document.documentElement.dataset.theme || ''; WV.pg = null;
}
function waveFit() {               // 尺寸 / DPR 变了才重设画布（重设会清空，调用方随后补画）
  if (!el) return false;
  const dpr = Math.min(2, W.devicePixelRatio || 1), w = el.seam.clientWidth, hc = el.wave.clientHeight || WAVE_H;
  if (!(w > 0)) return false;
  if (dpr === WV.dpr && w === WV.w && hc === WV.hgt) return true;
  WV.dpr = dpr; WV.w = w; WV.hgt = hc;
  el.wave.width = Math.round(w * dpr); el.wave.height = Math.round(hc * dpr);
  const n = Math.max(8, Math.min(WAVE_MAX, Math.floor(w / WAVE_PITCH))), pd = w * dpr / n;
  const gap = Math.round(2 * dpr), bw = Math.max(1, Math.min(Math.floor(pd) - gap, Math.max(Math.round(3 * dpr), Math.round(pd * .62))));
  WV.n = n; WV.bw = bw; WV.x = Array.from({length: n}, (_, i) => Math.round(i * pd + (pd - bw) / 2));
  WV.seed = ''; WV.gk = ''; waveSeed();
  return true;
}
function waveSeed() {              // 每柱自己的噪声频率 / 相位 / 高频抖动节奏；按歌名 + 场景播种，换歌才变
  // round9 pr6b（评审硬问题 3「波形比标题先换」）：新外观下按舞台已经提交的那一份播种（STAGE.waveId），和大字同一帧换
  const sid = W.STAGE && W.STAGE.waveId && stageOn() ? W.STAGE.waveId() : null;
  const key = (sid != null ? sid : (S.track || '') + '|' + (S.playing || '')) + '|' + WV.n;
  if (key === WV.seed) return;
  WV.seed = key;
  let hsh = 2166136261; for (let i = 0; i < key.length; i++) { hsh ^= key.charCodeAt(i); hsh = Math.imul(hsh, 16777619); }
  const rnd = () => { hsh = Math.imul(hsh ^ (hsh >>> 15), 2246822507); hsh = Math.imul(hsh ^ (hsh >>> 13), 3266489909); hsh ^= hsh >>> 16; return (hsh >>> 0) / 4294967296; };
  const n = WV.n;
  for (const k of ['u', 'base', 'f1', 'f2', 'p1', 'p2', 'hr', 'hp', 'hv', 'ks']) WV[k] = new Float32Array(n);
  WV.hs = new Int32Array(n).fill(-1);
  for (let i = 0; i < n; i++) {
    const u = n > 1 ? i / (n - 1) : 0;
    WV.u[i] = u; WV.base[i] = .82 + .18 * rnd();
    WV.f1[i] = (.9 + 2.2 * u) * (.8 + .4 * rnd()) * 6.283; WV.p1[i] = rnd() * 6.283;      // 逐柱抖动：低频 ~1 Hz，高频到 ~3 Hz
    WV.f2[i] = (2.2 + 5 * u) * (.8 + .4 * rnd()) * 6.283; WV.p2[i] = rnd() * 6.283;
    WV.hr[i] = 8 + 8 * rnd(); WV.hp[i] = rnd(); WV.hv[i] = rnd();                           // 高频 sample & hold：每柱 8–16 Hz 换一次值
    WV.ks[i] = .7 + .3 * rnd();                                                            // 同一拍每柱吃到的力度略有不同，不齐步
  }
  WV.h = new Float32Array(n);
  for (let i = 0; i < n; i++) WV.h[i] = waveRest(i);
  WV.t = NaN;
}
// R-007 PR C（LANDING-PLAN C 节）：lite 也走音浪，但只在 index.html 那个 rAF 里按 12fps 推（放歌时；§3.5 例外名单里的音浪 / 流线），off 静止
const waveLive = () => !!S.playing && !S.paused && lvl() !== 'off';
const sstep = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
function waveRest(i) {             // 静止帧（暂停 / lite / off）：一张定格的频谱，20–60%（看得出是频谱、又明显比放歌时安静），低频鼓包 + 中频鼓包 + 逐柱长短
  const u = WV.u[i];
  return WV.base[i] * (.2 + .24 * Math.exp(-(((u - .1) / .18) ** 2)) + .14 * Math.exp(-(((u - .52) / .14) ** 2)) + .16 * WV.hv[i] * (.4 + .6 * u));
}
// 2.4.1（George 12-21："按住暂停后音浪应该归于平静而非僵住"）：暂停 = 一排安静的短针（5–9%，逐柱略有长短），不再是定格频谱
function waveCalm(i) { return WV.base[i] * (.05 + .045 * WV.hv[i]); }
// 按下暂停：从这一刻的柱高落到 waveCalm（--d-seam，--ease-out：先快后慢地"落定"）。在共享时钟上（可冻结、逐帧检查）；
// lite / off = 直接画平静帧（lite 不做位移动画，SKILL §7）。落定途中又继续播放 / 换歌 → 这一轮作废，音浪从当前高度接着跳
function waveSettle() {
  if (!el || !WV.n || !WV.h || !S.playing) return;
  const seq = ++WV.settleSeq;
  // round9 PR-4：新外观的静态 PR 只有瞬时状态变化（MOTION-DESIGN §10）：暂停 = 直接换成平静帧，由 STAGE.commit 补画一次；落定动画进 M-2
  if (stageOn()) { WV.settling = false; WV.last = null; for (let i = 0; i < WV.n; i++) WV.h[i] = waveCalm(i); return; }
  if (lvl() !== 'full' || el.root.hidden || !waveFit()) { WV.settling = false; WV.stillKey = ''; waveStill(true); return; }
  const hs = WV.h, from = Float32Array.from(hs), to = Float32Array.from(from, (_, i) => waveCalm(i));
  WV.settling = true; WV.last = null;
  MO.tween(D.seam, k => {
    if (seq !== WV.settleSeq || !S.paused) return;                     // 作废 / 继续了：不再写
    waveSeed();
    if (WV.h !== hs) { settleCancel(); waveStill(true); return; }      // 暂停中换了歌 / 柱数变了（重新播种）：直接画新歌的平静帧
    for (let i = 0; i < WV.n && i < from.length; i++) WV.h[i] = from[i] + (to[i] - from[i]) * k;
    waveDraw('keep');
  }, E.out).then(() => { if (seq === WV.settleSeq) { WV.settling = false; WV.stillKey = ''; waveStill(); } });
}
function waveSim(a) {              // 推进一帧：目标高度 → 快起快落
  const t = a.t, dt = Number.isFinite(WV.t) ? Math.max(0, Math.min(.05, t - WV.t)) : 0; WV.t = t;
  const en = Math.max(0, Math.min(1, a.energy)), bt = Math.max(0, Math.min(1, a.beat));
  if (bt > .6 && WV.bPrev <= .6) {                    // 拍点上沿：底鼓；2、4 拍加军鼓；每小节第一拍最重。顺手量拍长，让包络按拍子走
    if (Number.isFinite(WV.bAt)) { const p = t - WV.bAt; if (p > .25 && p < 1.5) WV.bPer += (p - WV.bPer) * .5; }
    WV.bAt = t;
    const k = WV.beats++ & 3;
    WV.kick = 1; WV.kAmp = k === 0 ? 1.1 : .92;
    if (k & 1) WV.snare = 1;
  }
  WV.bPrev = bt;
  WV.kick *= Math.exp(-dt * 7); WV.snare *= Math.exp(-dt * 8);
  const gain = .1 + 1.32 * Math.pow(en, 1.15);
  const bph = WV.beats + (Number.isFinite(WV.bAt) ? Math.min(1, (t - WV.bAt) / WV.bPer) : t * 2);     // 拍子相位（连续）
  const kick = WV.kick * WV.kAmp, sn = WV.snare, P2 = 6.283;
  for (let i = 0; i < WV.n; i++) {
    const u = WV.u[i], kw = Math.exp(-((u / .2) ** 2)), sw = Math.exp(-(((u - .46) / .15) ** 2)), hw = sstep(.55, .95, u);
    // 包络：两条正弦沿缝线游走（一条每 2 拍向右走一个波长，一条慢慢往回漂），叠起来形状每几帧就变
    const env = .5 + .3 * Math.sin(P2 * (1.7 * u - bph * .5)) + .2 * Math.sin(P2 * (.8 * u + bph * .19) + 1.3);
    const osc = .5 + .5 * Math.sin(t * WV.f1[i] + WV.p1[i]) * Math.sin(t * WV.f2[i] + WV.p2[i] + u);
    const step = Math.floor(t * WV.hr[i] + WV.hp[i]);
    if (step !== WV.hs[i]) { WV.hs[i] = step; WV.hv[i] = ((Math.sin(step * 12.9898 + i * 78.233) * 43758.5453) % 1 + 1) % 1; }
    const hv = WV.hv[i];
    const jit = .62 + .38 * hv;                                   // 逐柱 sample & hold：相邻柱长短错开，不是一把整齐的梳子
    const tg = Math.min(1, gain * WV.base[i] * ((.21 + .72 * env * env * (.45 + .55 * osc) + .26 * osc * osc) * jit
      + kw * kick * (.7 + .3 * hv) * WV.ks[i] + sw * sn * .8 * WV.ks[i] * jit + hw * hv * .45 + .04 * bt));
    let h = WV.h[i];
    h += (tg - h) * Math.min(1, dt * (tg > h ? 40 : 10 + 6 * u));      // 快起（≈ 25ms）快落（低频 ≈ 100ms、高频 ≈ 60ms）：起伏才剧烈
    WV.h[i] = h;
  }
}
function waveGrad() {              // 渐变缓存：只在尺寸 / 场景色 / 主题 / 模式变化时重建
  const C = WV.col, sc = (typeof COLOR !== 'undefined' && COLOR[S.playing]) || C.gold;
  const key = [WV.dpr, WV.w, WV.hgt, sc].join();
  if (key === WV.gk && WV.g) return WV.g;
  WV.gk = key;
  const c = el.wx, d = WV.dpr, Wd = el.wave.width, H = el.wave.height, cy = Math.round(waveCy() * d);
  const band = (stops) => { const g = c.createLinearGradient(0, 0, Wd, 0); for (const [o, col] of stops) g.addColorStop(o, col); return g; };
  const [mr, mg, mb] = hexRgb(C.mist), [br, bg_, bb] = hexRgb(C.bg), mist = a => `rgba(${mr},${mg},${mb},${a})`, deep = a => `rgba(${br},${bg_},${bb},${a})`;
  const tip = c.createLinearGradient(0, 0, 0, H);         // 竖向：柱尖亮（雾白），中线附近略压暗（厚度）
  const f = y => Math.max(0, Math.min(1, y / H));
  tip.addColorStop(f(WAVE_PAD * d), mist(.62)); tip.addColorStop(f(cy - (cy - WAVE_PAD * d) * .55), mist(0));
  tip.addColorStop(f(cy), deep(.14)); tip.addColorStop(f(cy + (cy - WAVE_PAD * d) * .55), mist(0)); tip.addColorStop(f(H - WAVE_PAD * d), mist(.62));
  // 十字绣：只用场景色一种（降饱和：George / PM 12-21 "纯蓝 X 阵像铁丝网"）；素缎：--silver 哑光单色
  const [sh, ss] = hsl(hexRgb(sc)), soft = band([[0, hslCss(sh - 8, ss * .45, C.light ? .42 : .6)], [1, hslCss(sh + 8, ss * .4, C.light ? .46 : .68)]]);
  return (WV.g = {vivid: band(C.band), muted: band(C.bandMuted), tip, sc, soft});
}
// a = null → 静止帧（暂停 = 平静短针；lite / off 没在动 = 定格频谱）；'keep' = 照 WV.h 现在的高度画（暂停落定动画）；否则 {t 秒, energy 0–1, beat 0–1}
function waveDraw(a) {
  if (!el || !WV.n || el.root.hidden || stageOn()) return;
  if (!WV.col || WV.colTheme !== (document.documentElement.dataset.theme || '')) waveCols();
  waveSeed();
  if (a === 'keep') a = null;
  else if (a) waveSim(a); else for (let i = 0; i < WV.n; i++) WV.h[i] = S.paused ? waveCalm(i) : waveRest(i);
  WV.draws++;
  const c = el.wx, d = WV.dpr, Wd = el.wave.width, H = el.wave.height, G = waveGrad();
  const cy = Math.round(waveCy() * d), pad = Math.round(WAVE_PAD * d), span = cy - pad, dn = H - pad - cy;
  const bw = WV.bw, r = Math.min(bw >> 1, Math.round(1.5 * d)), minH = Math.max(1, Math.round(1.5 * d));
  const ind = !(S.dur > 0), nx = ind ? -1 : Math.round((S.k || 0) * WV.w * d);
  const g0 = nx - WAVE_GAP_L * d, g1 = nx + WAVE_GAP_R * d, live = !!a;
  c.clearRect(0, 0, Wd, H);
  const style = waveStyle();
  if (style !== 'bars') waveStyled(style, c, d, Wd, H, G, cy, pad, span, ind, nx, g0, g1, live);
  else {
  const done = new Path2D(), todo = new Path2D();
  for (let i = 0; i < WV.n; i++) {
    const x = WV.x[i];
    if (!ind && x + bw >= g0 && x <= g1) continue;           // 针身两侧留空，针始终看得清
    const v = Math.min(1, WV.h[i]), up = Math.max(minH, Math.round(v * span)), lo = Math.max(minH, Math.round(v * dn));
    const p = ind || x < nx ? done : todo;
    // 很短的柱（暂停后的平静短针）不倒角：圆角盖不满边上那一列，会留下半透明的抗锯齿边
    if (p.roundRect && up + lo >= 4 * r) p.roundRect(x, cy - up, bw, up + lo, r); else p.rect(x, cy - up, bw, up + lo);
  }
  c.globalAlpha = 1; c.fillStyle = G.vivid; c.fill(done);
  c.globalAlpha = .42; c.fillStyle = G.muted; c.fill(todo);
  c.globalCompositeOperation = 'source-atop';                // 只改已画的柱：场景色轻染 + 柱尖提亮
  c.globalAlpha = .1; c.fillStyle = G.sc; c.fillRect(0, 0, Wd, H);
  c.globalAlpha = 1; c.fillStyle = G.tip; c.fillRect(0, 0, Wd, H);
  c.globalCompositeOperation = 'source-over';
  }
  if (!ind && nx > 0) {                                      // 播放头：一条 1 设备 px 的雾白竖线，针上下各留一截
    c.globalAlpha = live ? .7 : .45; c.fillStyle = WV.col.mist;
    const lw = Math.max(1, Math.round(d)), gapN = Math.round(7 * d);
    c.fillRect(nx, pad, lw, Math.max(0, cy - gapN - pad));
    c.fillRect(nx, cy + gapN, lw, Math.max(0, H - pad - cy - gapN));
    c.globalAlpha = 1;
  }
}
// ---------- 音浪风格（设置 › 常规 general.wave_style；方案 George 12-21 确认）：同一份 WV.h（模拟 / 平静短针 / 落定都不变），四种画法 ----------
// bars 镜像频谱（上面那段，默认）· line 缝线示波 · cross 十字绣点阵 · matte 素缎。已缝 / 未缝的区分每种都保留（未缝去饱和、42% 左右）。
// round9 PR-4：加 auto（新默认）= 跟配乐屏外观走：丝绸 = ribbon 丝带，海报 / 经典 = bars。用户手动选过的四种在新外观里照常生效（画在 #st-cv 上）。
const WAVE_STYLES = ['auto', 'bars', 'line', 'cross', 'matte'];
const looked = () => document.documentElement.dataset.look || '';
const autoStyle = lk => (lk === 'silk' ? 'ribbon' : lk === 'poster' ? 'pbars' : 'bars');   // round9 PR-7：海报 = 全宽竖条（pbars，定稿 poster-final 的画法）
const waveStyle = () => { const v = W.visPref ? W.visPref('wave_style') : null; return WAVE_STYLES.includes(v) && v !== 'auto' ? v : 'bars'; };   // 经典：auto = 镜像频谱（和以前一样）
const stageStyle = lk => { const v = W.visPref ? W.visPref('wave_style') : null; return WAVE_STYLES.includes(v) && v !== 'auto' ? v : autoStyle(lk); };
function waveStyled(style, c, d, Wd, H, G, cy, pad, span, ind, nx, g0, g1, live) {
  const n = WV.n, pitch = Wd / n, cut = ind ? Wd + 1 : nx;
  if (style === 'line') {
    // 一根连续的线在缝线上抖，包络 = 频谱高度：已缝实线（色带）、未缝点线（去饱和），和进度缝线"已缝实线 / 未缝粉笔点线"同一个说法
    const ph = live ? (Number.isFinite(WV.t) ? WV.t : 0) * 9 : 0;
    if (!WV.ly || WV.ly.length < n) WV.ly = new Float32Array(n);                 // 复用缓冲，不逐帧分配
    const ly = WV.ly, X = i => i * pitch + pitch / 2;
    for (let i = 0; i < n; i++) ly[i] = cy - Math.sin(i * 1.15 + ph) * Math.min(1, WV.h[i]) * span;
    const path = (a, b) => { const p = new Path2D(); for (let i = a; i <= b; i++) {
      if (i === a) p.moveTo(X(i), ly[i]); else p.quadraticCurveTo(X(i - 1), ly[i - 1], (X(i - 1) + X(i)) / 2, (ly[i - 1] + ly[i]) / 2); } return p; };
    const env = new Path2D();
    for (const sg of [-1, 1]) for (let i = 0; i < n; i++) { const x = X(i), y = cy + sg * Math.min(1, WV.h[i]) * span; i ? env.lineTo(x, y) : env.moveTo(x, y); }
    const k = ind ? n - 1 : Math.max(0, Math.min(n - 1, Math.floor(nx / pitch)));
    c.save();
    if (!ind) { c.beginPath(); c.rect(0, 0, Math.max(0, g0), H); c.rect(g1, 0, Math.max(0, Wd - g1), H); c.clip(); }   // 针身两侧留空，同镜像频谱
    c.lineJoin = 'round'; c.lineCap = 'round';
    c.lineWidth = Math.max(1, Math.round(d)); c.globalAlpha = .22; c.strokeStyle = G.vivid; c.stroke(env);
    c.globalAlpha = 1; c.lineWidth = 2 * d; c.strokeStyle = G.vivid; c.stroke(path(0, k));
    if (k < n - 1) { c.setLineDash([2 * d, 3 * d]); c.globalAlpha = .55; c.strokeStyle = G.muted; c.stroke(path(k, n - 1)); c.setLineDash([]); }
    c.restore();
  } else if (style === 'cross') {
    // 每两根柱并成一列 × 形十字绣，格子 8px（60px 高里每边 3 格），高度按格子跳；只用降饱和的场景色
    const cell = Math.max(7, Math.round(8 * d)), rows = Math.max(2, Math.floor(span / cell)), arm = cell * .25;   // X 约 4px，上下留 ≈ 2.7px 缝，不连成链
    const done = new Path2D(), todo = new Path2D();
    for (let i = 0; i + 1 < n; i += 2) {
      const x = Math.round((i + 1) * pitch);
      if (!ind && x + arm >= g0 && x - arm <= g1) continue;
      const cnt = Math.max(1, Math.round(Math.min(1, Math.max(WV.h[i], WV.h[i + 1])) * rows + .2)), p = x < cut ? done : todo;
      for (let r = 0; r < cnt; r++) for (const sg of [-1, 1]) { const y = cy + sg * (r + .5) * cell;
        p.moveTo(x - arm, y - arm); p.lineTo(x + arm, y + arm); p.moveTo(x + arm, y - arm); p.lineTo(x - arm, y + arm); }
    }
    c.lineWidth = Math.max(1, 1.25 * d); c.lineCap = 'round';
    c.strokeStyle = G.soft; c.stroke(done); c.globalAlpha = .5; c.strokeStyle = WV.col.muted; c.stroke(todo);   // 未缝：主题的灰，不再带彩带色
  } else {
    // 素缎：柱顶连成平滑轮廓、上下镜像填成一条哑光单色布带（--silver），没有渐变、没有高光
    if (!WV.sm || WV.sm.length < n) WV.sm = new Float32Array(n);
    const sm = WV.sm;
    for (let i = 0; i < n; i++) { let s2 = 0, w2 = 0; for (let j = -1; j <= 1; j++) { const k = i + j; if (k < 0 || k >= n) continue; const ww = 2 - Math.abs(j); s2 += WV.h[k] * ww; w2 += ww; } sm[i] = Math.min(1, s2 / w2); }
    const sh = new Path2D(), X = i => i * pitch + pitch / 2, mh = 1.5 * d;
    sh.moveTo(0, cy); for (let i = 0; i < n; i++) sh.lineTo(X(i), cy - Math.max(mh, sm[i] * span));
    sh.lineTo(Wd, cy); for (let i = n - 1; i >= 0; i--) sh.lineTo(X(i), cy + Math.max(mh, sm[i] * span)); sh.closePath();
    const L = ind ? Wd : Math.max(0, g0), R2 = ind ? Wd : Math.min(Wd, g1);
    c.save(); c.beginPath(); c.rect(0, 0, L, H); c.clip(); c.globalAlpha = .75; c.fillStyle = WV.col.silver; c.fill(sh); c.restore();
    if (!ind) { c.save(); c.beginPath(); c.rect(R2, 0, Wd - R2, H); c.clip(); c.globalAlpha = .3; c.fillStyle = WV.col.muted; c.fill(sh); c.restore(); }
  }
  c.globalAlpha = 1;
}
// 设置页的小预览（index.html 的音浪风格方块）：用一份合成的柱高，按同一套画法画在任意画布上；不碰配乐屏那条音浪的状态
function wavePreview(cx, w, h, style, t) {
  if (!WV.col || WV.colTheme !== (document.documentElement.dataset.theme || '')) waveCols();
  if (style === 'auto') style = autoStyle(looked());               // 「跟随外观」方块：画当前外观会用的那一种
  const C = WV.col, sc = (typeof COLOR !== 'undefined' && COLOR[S.playing]) || C.gold, n = 18;
  const hs = new Float32Array(n);
  for (let i = 0; i < n; i++) { const u = i / (n - 1); hs[i] = Math.min(1, .22 + .5 * Math.exp(-(((u - .2) / .2) ** 2)) * (.7 + .3 * Math.sin(t * 5 + i))
    + .3 * Math.exp(-(((u - .62) / .16) ** 2)) * (.6 + .4 * Math.sin(t * 7 + i * 1.7)) + .12 * Math.sin(i * 2.3 + t * 9) ** 2); }
  const pk = w + '|' + sc;                                                        // 渐变按 宽度 + 场景色缓存（换主题时 waveCols 清空 WV.pg）
  WV.pg = WV.pg || new Map();
  let G = WV.pg.get(pk);
  if (!G) {
    const band = stops => { const g = cx.createLinearGradient(0, 0, w, 0); for (const [o, col] of stops) g.addColorStop(o, col); return g; };
    const [sh, ss] = hsl(hexRgb(sc));
    G = {vivid: band(C.band), muted: band(C.bandMuted), soft: band([[0, hslCss(sh - 8, ss * .45, C.light ? .42 : .6)], [1, hslCss(sh + 8, ss * .4, C.light ? .46 : .68)]])};
    WV.pg.set(pk, G);
  }
  const cy = Math.round(h / 2), pad = 3, span = cy - pad;
  cx.clearRect(0, 0, w, h);
  if (style === 'bars') {
    const pitch = w / n, bw = Math.max(2, Math.round(pitch * .55)), p = new Path2D();
    for (let i = 0; i < n; i++) { const up = Math.max(1, Math.round(hs[i] * span)); p.rect(Math.round(i * pitch + (pitch - bw) / 2), cy - up, bw, up * 2); }
    cx.fillStyle = G.vivid; cx.fill(p); return;
  }
  if (style === 'ribbon') {                                                      // 丝带：同一个画法，未播放 + 已播放两层画在同一块上（预览整条算已播放）
    const keep = {n: WV.n, h: WV.h, seed: WV.seed};
    WV.n = n; WV.h = hs; WV.seed = 'preview';
    try { ribbon(cx, cx, 1, w, h, cy, w); } finally { WV.n = keep.n; WV.h = keep.h; WV.seed = keep.seed; }
    return;
  }
  if (style === 'pbars') {                                                       // round9 PR-7：海报竖条（预览整条算已播放）
    const keep = {n: WV.n, h: WV.h, seed: WV.seed};
    WV.n = n; WV.h = hs; WV.seed = 'preview';
    try { posterBars(cx, 1, w, h, cy, -1, true); } finally { WV.n = keep.n; WV.h = keep.h; WV.seed = keep.seed; }
    return;
  }
  const keep = {n: WV.n, h: WV.h, t: WV.t};
  WV.n = n; WV.h = hs; WV.t = t;
  try { waveStyled(style, cx, 1, w, h, G, cy, pad, span, true, -1, -1, -1, true); } finally { WV.n = keep.n; WV.h = keep.h; WV.t = keep.t; }
}
function waveStill(force) {        // 不在动的时候：状态 / 尺寸 / 分界变了才补画一次静态
  if (!el || !S.playing) return;
  if (!waveFit()) return;
  if (waveLive() && !force) return;
  if (waveLive() && WV.last) { waveDraw(WV.last); return; }        // 在放：重设尺寸后按最后一帧补上，等下一次 tick
  if (S.paused && WV.settling) return;                             // 正在落定：由 waveSettle 逐帧画
  const key = [S.k, WV.n, S.dur > 0, WV.seed, WV.dpr, S.playing, S.paused, waveStyle(), document.documentElement.dataset.theme || ''].join();
  if (!force && key === WV.stillKey) return;
  WV.stillKey = key; WV.last = null; waveDraw(null);
}

// ---------- 2.4.1 播放列表（George 12-21："播放器下面那么空的空间，不能放当前正在播放的歌单吗？"）----------
// ≥ 1100 右栏：本局时间轴下面一段「播放列表 · 歌单名 · N 首」，填满右栏剩下的高度、自己滚动；< 1100 底栏不显示（底栏一行放不下）。
// 一行 = 序号（正在放 = 三根静止小音柱，暂停压平）· 歌名 / 歌手 · 时长。点一行 = 在这个场景里切到这首，之后照场景规则接着放（scene_jump），
// 不是试听。数据：scene_queue（后端按 library.scene_tracks，含今天的塔罗牌）；场景 / 歌名 / 歌曲库变了才重取。正在放的那行滚进视野（不抢焦点）。
// 只有一首 = 一行 + 「单曲循环」；还没同步下来的歌单（整张交给网易云）= 一句说明，不列。动效：当前行换了只换颜色（--d-fast），不做位移。
// PM 设计评审（12-21）：底部 24px 渐隐（滚到底去掉）；换歌时当前行平滑滚进视野（共享时钟 --d-slow --ease-out），用户 --idle-after 内手动滚过就不抢；
// 歌名 / 歌手单行省略、悬停看全名；放不了的歌（播放器不支持点歌 / 地区版权）整行不可点 + 说明；连点只发最后一次（停手 --d-fast 才发，后端也只认最后一次）；
// ↑↓ / Home / End 在行间移焦点，Enter / 空格播放。正在放的行用当前场景色 --ms-c（和右栏「正在播放」菱形同一个变量；PM 12-21 第六轮）。
const Q = {key: '', loaded: '', list: [], cur: '', loop: false, label: '', kind: '', tarot: false, hidden: 0, remote: false, seq: 0, busy: '', sendT: 0,
  expect: null, userAt: -1e9, scrollSeq: 0, sig: '', paint: '', lastCur: null, miss: '', retryT: 0, listSig: '', listV: 0, rove: null, roveId: ''};
function buildQueue() {
  const root = h('section', 'ms-q'); root.id = 'ms-queue'; root.hidden = true;
  const hd = h('div', 'ms-qh'), hk = h('span', 'ms-qk'), hn = h('span', 'ms-qn'), hc = h('span', 'ms-qc');
  hd.append(hk, hn, hc);
  const list = h('ol', 'ms-ql'), note = h('p', 'ms-qnote');
  root.append(hd, list, note);
  // 放不了的行用 aria-disabled（不是 disabled）：键盘 / 读屏还能走到它、听到原因；点了不发
  list.addEventListener('click', e => { const b = e.target.closest('.ms-qr'); if (b && b.getAttribute('aria-disabled') !== 'true') queueJump(b.dataset.id); });
  list.addEventListener('keydown', e => {
    const rows = [...list.querySelectorAll('.ms-qr')], i = rows.indexOf(document.activeElement);
    if (i < 0) return;
    const j = {ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: rows.length - 1}[e.key];
    if (j === undefined) { if (e.key === 'PageUp' || e.key === 'PageDown') queueUserScroll(); return; }
    e.preventDefault(); const b = rows[Math.max(0, Math.min(rows.length - 1, j))];
    queueRove(b); b.focus({preventScroll: true}); queueKeep(b); queueUserScroll();
  });
  // 整张列表只占一个 Tab 位（roving tabindex）：焦点进来的那行 / 正在放的行 tabindex=0，其余 -1；行间用 ↑↓ Home End
  list.addEventListener('focusin', e => { const b = e.target.closest('.ms-qr'); if (b) { Q.roveId = b.dataset.id; queueRove(b); } });
  list.addEventListener('wheel', queueUserScroll, {passive: true}); list.addEventListener('pointerdown', queueUserScroll); list.addEventListener('touchmove', queueUserScroll, {passive: true});
  list.addEventListener('scroll', () => queueFade());
  return {root, hk, hn, hc, list, note};
}
function queueRove(b) {
  if (b === Q.rove && (!b || b.tabIndex === 0)) return;
  if (Q.rove && Q.rove.isConnected) Q.rove.tabIndex = -1;
  if (b) b.tabIndex = 0;
  Q.rove = b || null;
}
function queueUserScroll() { Q.userAt = performance.now(); Q.scrollSeq++; }   // 手动滚过：--idle-after 内不抢滚动（也打断正在走的自动滚动）
function queueKeep(b) {             // 键盘移到的行露出来：只滚列表自己（scrollIntoView 会连右栏一起滚）
  const box = el.qu.list, r = b.getBoundingClientRect(), br = box.getBoundingClientRect();
  if (r.top < br.top) box.scrollTop -= br.top - r.top; else if (r.bottom > br.bottom) box.scrollTop += r.bottom - br.bottom;
}
// 换场景：上一个场景的列表、高亮、排着的点击全部作废（不能把旧行的点击发给新场景）
function queueReset() {
  clearTimeout(Q.sendT); clearTimeout(Q.retryT);
  Object.assign(Q, {key: '', loaded: '', list: [], cur: '', label: '', kind: '', tarot: false, hidden: 0, remote: false, busy: '', sendT: 0, retryT: 0,
    expect: null, sig: '', paint: '', lastCur: null, miss: '', listSig: '', rove: null, roveId: ''});
  Q.seq++;
}
async function queueFetch() {
  const miss = Q.list.length && Q.cur && !Q.list.some(x => x.id === Q.cur) ? Q.cur : '';
  const key = [S.playing, miss || Q.miss || '', S.remote ? 'r' : ''].join('|');   // 跟队友放 / 不跟了也重取   // 换场景 / 在放的歌不在列表里（歌单刚同步、塔罗刚翻开）才重取；歌曲库变了由 onCards 清 key
  if (!S.playing || key === Q.key || typeof api !== 'function') return;
  Q.key = key; const seq = ++Q.seq;
  let d = null;
  try { d = await api('scene_queue', {scene: S.playing}); }
  catch (_) {                        // 取失败：过一会儿再试（不让一次失败把整段藏到换场景）
    if (seq === Q.seq) { clearTimeout(Q.retryT); Q.retryT = setTimeout(() => { if (Q.key === key) { Q.key = ''; queueRender(); } }, D.toast); }
    return;
  }
  if (seq !== Q.seq) return;
  Q.miss = miss;                     // 同一首只重取一次（重取后还不在 = 不在这个场景里，不再追）
  Q.loaded = key;
  Q.list = (d && d.songs) || []; if (!Q.busy && !Q.expect) Q.cur = (d && d.current) || Q.cur;
  // 列表内容的签名只在取到新列表时算一次（不在每 250ms 的重画里拼整张表）；内容没变 = 版本号不变，重画不动 DOM
  const ls = Q.list.map(sg => [sg.id, sg.name, sg.artist, sg.dur, sg.ok !== false].join('\u0001')).join('\u0002');
  if (ls !== Q.listSig) { Q.listSig = ls; Q.listV++; }
  Q.loop = !!(d && d.loop); Q.kind = (d && d.kind) || ''; Q.tarot = !!(d && d.tarot); Q.hidden = +(d && d.hidden) || 0; Q.remote = !!(d && d.remote);
  Q.label = Q.tarot ? tr('q_tarot') : (d && d.label) || '';
  queueRender(); stageCommit();      // round9 PR-3：列表回来了，新骨架的「第几首」「下一首」同帧补上
}
function queueRender() {
  if (!el) return;
  const q = el.qu;
  if (!S.playing) { queueHide(); return; }
  queueFetch();
  if (Q.loaded !== Q.key && !Q.list.length) { queueHide(); return; }      // 这个场景的列表还没取到：先不出现
  q.root.hidden = false;
  const lang = document.documentElement.lang || '';
  q.root.setAttribute('aria-label', tr('q_title'));
  setT(q.hk, tr('q_title'));
  setT(q.hn, Q.label);
  setT(q.hc, Q.list.length ? (Q.loop ? tr('q_loop') : tr(Q.list.length === 1 ? 'q_count_1' : 'q_count', {n: Q.list.length})) : '');
  const playable = !Q.remote && Q.list.some(sg => sg.ok !== false);
  const notes = [];
  if (!Q.list.length && !Q.hidden && Q.kind !== 'playlist') { queueHide(); return; }   // 本地文件夹 / 只有音效 / 没设歌：不出这一段
  if (!Q.list.length && !Q.hidden) notes.push(tr('q_unsynced'));
  else if (Q.remote) notes.push(tr('q_remote'));
  else if (Q.list.length && !playable) notes.push(tr('q_cant_pick'));
  if (Q.hidden) notes.push(tr(Q.hidden === 1 ? 'q_hidden_1' : 'q_hidden', {n: Q.hidden}));
  setT(q.note, notes.join(' '));
  q.note.hidden = !notes.length;
  const sig = Q.listV + '|' + Q.remote + '|' + lang;
  let rebuilt = false, lost = false;
  if (sig !== Q.sig) {               // 内容真的变了才重建（重取到同一份列表不动 DOM，焦点、滚动位置都不丢）
    Q.sig = sig; rebuilt = true; Q.paint = '';
    const fid = q.list.contains(document.activeElement) ? document.activeElement.dataset.id : '';
    const frag = document.createDocumentFragment();
    Q.list.forEach((sg, i) => {
      const li = h('li'), b = h('button', 'ms-qr'); b.type = 'button'; b.dataset.id = sg.id; b.tabIndex = -1;
      const ix = h('span', 'ms-qi'), num = h('span', 'ms-qnum', String(i + 1)), eq = h('i', 'ms-qeq'); eq.setAttribute('aria-hidden', 'true');
      eq.append(h('i'), h('i'), h('i')); ix.append(num, eq); num.setAttribute('aria-hidden', 'true');
      const tt = h('span', 'ms-qt'), nm = h('b', '', sg.name || sg.id), ar = h('span', 'ms-qa', sg.artist || '');
      tt.append(nm, ar);
      const du = h('span', 'ms-qd', sg.dur > 0 ? mmss(sg.dur) : '');
      b.append(ix, tt, du); li.append(b); frag.append(li);
      const off = Q.remote || sg.ok === false;
      b.title = [sg.name || sg.id, sg.artist].filter(Boolean).join(' · ') + (off ? '\n' + tr(Q.remote ? 'q_remote' : 'q_row_off') : '');
      if (off) { b.setAttribute('aria-disabled', 'true'); b.classList.add('off'); }
    });
    q.list.textContent = ''; q.list.append(frag); Q.rove = null;
    const fb = fid && q.list.querySelector(`.ms-qr[data-id="${CSS.escape(fid)}"]`);
    if (fb) { queueRove(fb); fb.focus({preventScroll: true}); }
    else if (fid) lost = true;       // 聚焦的那首不在新列表里了：下面挑好 Tab 落点（在放的行 / 第一行；一行都没了就是暂停键）后把焦点交给它，不掉回 <body>
  }
  // 高亮 / 读屏名字：只在「哪一行在放 / 在切」变了时才改（轮询每 250ms 一次，长歌单不能每次把每一行都碰一遍）
  const want = Q.busy || Q.cur, paint = want + '|' + !!Q.busy;
  let curEl = q.list.querySelector('.ms-qr.on');
  if (paint !== Q.paint) {
    Q.paint = paint;
    const label = b => {
      const nm = b.querySelector('.ms-qt b').textContent, ar = b.querySelector('.ms-qa').textContent, x = ar ? nm + ' · ' + ar : nm;
      const on = b.classList.contains('on'), off = b.classList.contains('off');   // 在放的行也可能放不了（跟队友 / 播放器点不了）：两样都要读出来
      b.setAttribute('aria-label', tr(off ? (on ? (Q.remote ? 'q_row_now_remote_l' : 'q_row_now_off_l') : (Q.remote ? 'q_row_remote_l' : 'q_row_off_l')) : on ? 'q_row_now' : 'q_row', {x}));
    };
    const prev = rebuilt ? [...q.list.querySelectorAll('.ms-qr')] : [...q.list.querySelectorAll('.ms-qr.on')];
    for (const b of prev) { b.classList.remove('on', 'busy'); b.removeAttribute('aria-current'); label(b); }
    curEl = want ? q.list.querySelector(`.ms-qr[data-id="${CSS.escape(want)}"]`) : null;
    if (curEl) { curEl.classList.add('on'); curEl.classList.toggle('busy', !!Q.busy); curEl.setAttribute('aria-current', 'true'); label(curEl); }
  }
  // Tab 落点：焦点在列表里 = 那一行；否则正在放的行；都没有 = 上次聚焦的行 / 第一行
  const fo = document.activeElement && document.activeElement.classList && document.activeElement.classList.contains('ms-qr') && q.list.contains(document.activeElement) ? document.activeElement : null;
  let rv = fo || curEl;
  if (!rv && Q.rove && Q.rove.isConnected) rv = Q.rove;
  if (!rv && Q.roveId) rv = q.list.querySelector(`.ms-qr[data-id="${CSS.escape(Q.roveId)}"]`);
  queueRove(rv || q.list.querySelector('.ms-qr'));
  if (lost && (!document.activeElement || document.activeElement === document.body)) (Q.rove || el.pp).focus({preventScroll: true});   // 列表空了（没有行可交）：交给暂停键
  const vis = q.list.clientHeight > 0;
  // 只在行重建过 / 在放的行换了时滚（重取到同一份列表、每次轮询都不动）；第一次直接到位，之后平滑滚、用户刚滚过就不动
  if (curEl && vis && curEl !== Q.lastCur) queueReveal(curEl, !Q.lastCur);
  if (vis) Q.lastCur = curEl;          // 藏着（< 1100）时不记：拉宽回来再把在放的行滚进视野
  queueFade();
}
// 藏起播放列表之前：焦点在列表里就先交给暂停键（主角条正在收起 = 交给第一张场景卡，同 setVis），不随 hidden 掉回 <body>
function queueHide() {
  const q = el.qu;
  if (q.root.contains(document.activeElement)) {
    if (!el.root.inert && el.pp.getClientRects().length) el.pp.focus({preventScroll: true}); else focusCards();
  }
  q.root.hidden = true;
}
function queueFade() {              // 底部渐隐：还有内容在下面才挂；滚到底 / 不够一屏 = 去掉
  if (!el) return;
  const l = el.qu.list, more = l.scrollHeight - l.clientHeight - l.scrollTop > 1;
  if (l.classList.contains('more') !== more) l.classList.toggle('more', more);
}
// 正在放的那行滚进视野：只滚列表自己（不动右栏、页面，不抢焦点）。首次 = 直接到位；之后换歌 = 共享时钟上 --d-slow --ease-out 平滑滚；
// 用户 --idle-after 内手动滚过就不动；lite / off 直接到位
function queueReveal(b, instant) {
  const box = el && el.qu.list; if (!box || !b.isConnected) return;
  if (!instant && performance.now() - Q.userAt < D.idleAfter) return;
  const r = b.getBoundingClientRect(), br = box.getBoundingClientRect();
  if (!br.height || (r.top >= br.top && r.bottom <= br.bottom)) return;
  const to = Math.max(0, Math.min(box.scrollHeight - box.clientHeight, box.scrollTop + (r.top - br.top) - (br.height - r.height) / 2));
  if (instant || lvl() !== 'full') { box.scrollTop = to; queueFade(); return; }
  const from = box.scrollTop, seq = ++Q.scrollSeq;
  MO.tween(D.slow, k => { if (seq === Q.scrollSeq) box.scrollTop = from + (to - from) * k; }, E.out);
}
// 点行：高亮立刻跟手（busy），停手 --d-fast 才发 scene_jump——连点十次只发最后一次（后端也只认最后一次，见 audio.py jump）。
// 场景在点的那一刻记下（换场景时 queueReset 会作废排着的这一次）。发出去以后 --idle-after 内以「期望」为准：轮询里还是旧歌不算数；
// 到时还没换过去（后端忽略了：场景正要切换等）= 提示一句，回到真实状态
function queueJump(id) {
  if (!id || !S.playing || Q.remote) return;
  if (id === Q.cur && !Q.busy) return;
  Q.busy = id; queueRender();
  clearTimeout(Q.sendT);
  const scene = S.playing;
  Q.sendT = setTimeout(async () => {
    Q.sendT = 0;
    const want = Q.busy;
    if (scene !== S.playing) return;
    if (!want || want === Q.cur) { Q.busy = ''; queueRender(); return; }
    let ok = true;
    try { await api('scene_jump', {scene, id: want}); } catch (e) { ok = false; console.warn('scene_jump failed', e); if (W.toast) W.toast(tr('q_jump_fail'), true); }
    if (scene !== S.playing || Q.busy !== want || Q.sendT) return;    // 期间又点了别的 / 换了场景：交给后来的
    Q.busy = '';
    if (ok) { Q.expect = {id: want, until: performance.now() + D.idleAfter}; Q.cur = want; }
    queueRender();
  }, D.fast);
}
// round9 PR-3：新骨架的「换一首」= 跳到播放列表里的下一首能放的歌（绕回开头）；没有列表 / 只有一首 / 跟队友放 = false（调用方改开选歌面板）
function queueNext() {
  if (!S.playing || Q.remote) return false;
  const L = Q.list, n = L.length, i = L.findIndex(x => x.id === (Q.busy || Q.cur));
  for (let k = 1; k < n; k++) { const sg = L[(Math.max(0, i) + k) % n]; if (sg.ok !== false && sg.id !== (Q.busy || Q.cur)) { queueJump(sg.id); return true; } }
  return false;
}
// onState 调：后端报告的「在放哪首」（网易云自己换歌也跟着走）。刚点过一行时，期望内的旧值不算数
function queueSong(song) {
  if (song == null || Q.busy) return;
  const x = Q.expect;
  if (x) {
    if (song === x.id) Q.expect = null;
    else if (performance.now() < x.until) return;
    else { Q.expect = null; if (W.toast) W.toast(tr('q_jump_fail'), true); }
  }
  Q.cur = song;
}

// ---------- 本局配乐线 ----------
function renderSegs() {
  if (!el) return;
  const show = S.segs.length > 0 && (S.game || !!S.playing);
  el.game.hidden = !show; el.root.classList.toggle('has-game', show);
  if (!show) { gameOpen(false); return; }
  if (el.segs.querySelectorAll('.ms-seg').length === S.segs.length) { fitSegs(); return; }
  el.segs.textContent = '';
  S.segs.forEach(g => {
    const s = h('span', 'ms-seg'); s.style.setProperty('--sc', (typeof COLOR !== 'undefined' && COLOR[g.id]) || 'var(--silver)');
    const br = h('i', 'ms-br'); br.setAttribute('aria-hidden', 'true');
    s.append(h('span', 'ms-tt', mmss(g.t)), h('b', null, sceneName(g.id)), br); el.segs.append(s);
  });
  fitSegs();
}
// R-007 B1：本局时间轴竖排（右栏 / 底栏弹层同一份），最多显示最近 6 段（窗口高 ≥ 960 时 9 段，V4.1 §4）；更早的折成"… 前 N 段"放在最上面
const TALL = matchMedia('(min-height:960px)');
const segMax = () => (TALL.matches ? 9 : 6);
function fitSegs() {
  if (!el || el.game.hidden) return;
  const box = el.segs; box.querySelectorAll('.ms-fold').forEach(n => n.remove());
  const segs = [...box.children], hid = Math.max(0, segs.length - segMax());
  segs.forEach((n, i) => { n.hidden = i < hid; n.classList.toggle('ms-first', i === hid); });     // 被折掉的段（连线是每段节点上方的 ::after，跟着段走）
  if (!hid) return;
  box.prepend(h('span', 'ms-fold', tr('game_folded', {n: hid})));
}
// < 1100 底栏：「本局」按钮的弹层。Esc（见音量那节的 keydown）/ 点弹层外 / 切屏 / 主角条收起 / 变宽到 ≥ 1100 = 关；焦点在弹层里时关掉还回按钮
function gameOpen(on) {
  if (!el) return;
  on = !!on && !el.game.hidden;
  if (el.root.classList.contains('gopen') === on) return;
  el.root.classList.toggle('gopen', on); el.gb.setAttribute('aria-expanded', String(on));
  if (on) fitSegs();
}
document.addEventListener('pointerdown', e => { if (el && el.root.classList.contains('gopen') && !el.game.contains(e.target) && !el.gb.contains(e.target)) gameOpen(false); }, true);

// ---------- 配乐音量（DESIGN-V4 §4，R-007 B1） ----------
// 两个通道（2.4.1 PR B）：int = general.music_volume（内置播放器，和设置 › 声音 那条滑条是同一个值）；
// ext = general.music_volume_ext（外接播放器——网易云等——在系统音量合成器里的音量，默认 1 = 不动，升级后听感不变）。
// 播放条滑块跟着 state.external 切换调哪一个；设置页滑条永远是 int。每个通道各自记 v / 静音 / 静音前 / 已发 / 已存 / 节流和落盘计时器，
// 切换时先把旧通道还没落盘的值存掉（不会把内置的值写进外接那个键，反之亦然）。
// c.v = 滑块位置（0–1，静音时也保留）；c.muted = 静音（实际音量 0）；c.pre = 静音前的音量（localStorage 记住，重启后点喇叭也能恢复）。
// 生效：拖动 / 按键 / 滚轮 / 设置页滑条时每 LIVE_MS 至多发一次 music_volume_live（后端只改内存里的值，下一次循环就用上）；
// 停手后（松开指针，或按键 / 滚轮 / 设置页滑条停 --d-doherty）再 settings_patch 落盘一次。
// review B-1：每个键只有这一个保存入口（volCommit）。设置 › 声音 的滑条也走 volSet(…, 'settings', CH.int)，自己不排 FLOW 自动保存；
// 落盘后把值悄悄写回设置页的 draft（不经过 FLOW 的 Proxy，并丢掉 FLOW 里同一个键可能排着的保存），重画设置页时读 MUSIC.volValue()。
// "上次落盘的值"记在 c.saved（不读 SET：FLOW 落盘回来会整个替换 SET）。
// review S-4：拖动中 / 停手后还没落盘就关窗口 → FLOW.takePending() 顺带交出 volTake() 的值（pywebview closing 和 pagehide 两条路都走它）。
const LIVE_MS = 60;                 // DESIGN-V4 §4："拖动时节流到 60ms 调一次"（是节流间隔，不是动画时长）
const STEP = .05, PAGE = .1;
const volCh = (key, preKey, def) => {
  const c = {key, path: 'general.' + key, preKey, def, v: def, muted: false, pre: NaN, sent: NaN, saved: NaN, liveAt: 0, liveT: 0, saveT: 0, synced: false, touched: false};
  try { const p = parseFloat(localStorage.getItem(preKey)); if (p > 0 && p <= 1) c.pre = p; } catch (_) {}
  return c;
};
const CH = {int: volCh('music_volume', 'music_vol_premute', .8), ext: volCh('music_volume_ext', 'music_vol_ext_premute', 1)};
const V = {c: CH.int, drag: false, rect: null};
const cur = c => (c.muted ? 0 : c.v);
V.cur = () => cur(V.c);
const SPK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path class="sp" d="M2.5 6.2h2.6L8.6 3.4v9.2L5.1 9.8H2.5z"/><path class="wv" d="M10.8 6a2.8 2.8 0 0 1 0 4M12.6 4.4a5 5 0 0 1 0 7.2"/><path class="mx" d="M10.6 6.1l3.6 3.8M14.2 6.1l-3.6 3.8"/></svg>';
const NARROW = matchMedia('(max-width:1099.98px)');      // 和 CSS 的底栏断点同一个值（组排页也是 1099.98）
const modalUp = () => !!document.querySelector('.modal.on');
// < 1100 音量才是悬停弹层；海报 < 1100 把轨道常显在一行里（.ms-vpop 不是绝对定位）：那时没有弹层可收，Esc / 移开 / 松手不把焦点踢回喇叭
const popMode = pop => NARROW.matches && getComputedStyle(pop).position === 'absolute';
function buildVol() {
  const root = h('div', 'ms-vol'), mute = h('button', 'ms-mute'), pop = h('div', 'ms-vpop'), trk = h('div', 'ms-vtr');
  mute.type = 'button'; mute.innerHTML = SPK;
  trk.tabIndex = 0; trk.setAttribute('role', 'slider'); trk.setAttribute('aria-valuemin', '0'); trk.setAttribute('aria-valuemax', '100');
  const fl = h('i', 'ms-vfl'), thw = h('i', 'ms-vthw'), th = h('i', 'ms-vth'), tip = h('span', 'ms-vtip');
  // 2.4.1：看得见的一行小字说明这条调的是哪个音量（本地音乐 / 外部播放器），和设置页「本地音乐音量」分得清；读屏用轨道的 aria-label（同一意思的完整说法）
  // 两句叠在同一个格子里、只显示当前那句：宽度 = 两句里长的那句，内置 ↔ 外接切换时轨道起点不跳
  const cap = h('span', 'ms-vcap'), capL = h('span'), capE = h('span'); cap.setAttribute('aria-hidden', 'true'); cap.append(capL, capE);
  // 读屏：喇叭的名字固定「静音」（review nit 4），它管的是哪个音量由 aria-describedby 指向的这句说（外接时 = 静音的是外部播放器）
  const capSr = h('span', 'sr-only'); capSr.id = 'ms-vcap-sr'; mute.setAttribute('aria-describedby', capSr.id);
  thw.append(th, tip); trk.append(h('i', 'ms-vln'), fl, thw); pop.append(cap, trk);
  const pct = h('span', 'ms-vpct');
  root.append(mute, pop, pct, capSr);
  const fromX = x => { const r = V.rect || trk.getBoundingClientRect(); return r.width > 0 ? (x - r.left) / r.width : V.c.v; };
  trk.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    e.preventDefault(); trk.focus({preventScroll: true});
    try { trk.setPointerCapture(e.pointerId); } catch (_) {}
    V.rect = trk.getBoundingClientRect();         // 拖动中轨道不会动：按下时量一次，move 里不再强制排版（review nit 1）
    V.drag = true; root.classList.add('drag'); volSet(fromX(e.clientX), 'drag');
  });
  trk.addEventListener('pointermove', e => { if (V.drag) volSet(fromX(e.clientX), 'drag'); });
  const up = e => {
    if (!V.drag) return;
    V.drag = false; V.rect = null; root.classList.remove('drag'); volCommit();
    // QA M4：鼠标拖完松开时指针已经在弹层外 → 弹层收起（焦点交给喇叭；Tab 出去再回来、或悬停喇叭会再弹出）
    if (e && e.pointerType === 'mouse' && popMode(pop)) { const t = document.elementFromPoint(e.clientX, e.clientY); if (!t || !root.contains(t)) popClose(); }
  };
  // 收起弹层：焦点若在轨道上（轨道随弹层 visibility:hidden，浏览器会把焦点丢回 <body>）→ 交给喇叭（看得见、同一个控件组）
  const popClose = () => { root.classList.add('vclosed'); if (document.activeElement === trk) mute.focus({preventScroll: true}); };
  trk.addEventListener('pointerup', up); trk.addEventListener('pointercancel', up); trk.addEventListener('lostpointercapture', up);
  // 指针意图（B1 已知限制，PR B2 修）：桥只有喇叭那一列和弹层正下方（不能挡「本局」/ 管理场景），所以从喇叭沿很浅的斜线去弹层最左端，
  // 指针会先离开 .ms-vol。原来只有 full 档靠 visibility 晚 --d-fast 收起撑过去，off / lite 立刻收起。
  // 现在：离开时如果弹层开着，记下离开点 = 三角区顶点；之后每次移动只要还落在「离开点 + 弹层矩形」的凸包里（= 正朝弹层走），
  // 而且每一步都朝着弹层走，就挂 .vhold 让弹层保持打开；走出凸包、往回 / 横着走、停住（或原地晃）超过 --d-slow、总共超过 --d-hold、或在别处按下 → 收起。三档动效同一套（不靠过渡时长）。
  // 不加任何 DOM / 热区：「本局」和管理场景的点击照常落到按钮上（按下即结束 hold）。
  const H = {on: false, ax: 0, ay: 0, px: 0, py: 0, t: 0, cap: 0};
  const inHull = (x, y, ax, ay) => {                           // 顶点 (ax, ay) + 矩形四条边各成一个三角形，并集 = 凸包（顶点在矩形外）
    const r = pop.getBoundingClientRect(), pad = 4;            // 4px 容差：手抖 / 亚像素
    const c = [[r.left - pad, r.top - pad], [r.right + pad, r.top - pad], [r.right + pad, r.bottom + pad], [r.left - pad, r.bottom + pad]];
    if (x >= c[0][0] && x <= c[1][0] && y >= c[0][1] && y <= c[2][1]) return true;
    const s = (p, q, qx, qy) => (q[0] - p[0]) * (qy - p[1]) - (q[1] - p[1]) * (qx - p[0]);
    const A = [ax, ay];
    for (let i = 0; i < 4; i++) {
      const B = c[i], C = c[(i + 1) % 4], d1 = s(A, B, x, y), d2 = s(B, C, x, y), d3 = s(C, A, x, y);
      if (!((d1 < 0 || d2 < 0 || d3 < 0) && (d1 > 0 || d2 > 0 || d3 > 0))) return true;
    }
    return false;
  };
  const holdEnd = close => {
    if (!H.on) return;
    H.on = false; clearTimeout(H.t); clearTimeout(H.cap);
    document.removeEventListener('pointermove', holdMove, true); document.removeEventListener('pointerdown', holdDown, true);
    root.classList.remove('vhold');
    if (close && root.contains(document.activeElement)) popClose();     // 焦点还在里面（点过 / 拖过）：和直接移开一样收起
  };
  const holdArm = () => { clearTimeout(H.t); H.t = setTimeout(() => holdEnd(true), D.slow); };   // 停住不走 = 不是要去弹层
  // 方向（CHECK-1，review 建议 2）：光在离开点的凸包里还不够，每一步还要落在「上一个位置 + 弹层矩形」的凸包里（= 这一步朝着弹层走）。
  // 往回走、横着出了这一步的锥形 → 立刻收起；< 3px 的抖动不算一步（不收、也不续时）→ 原地来回晃最多 --d-slow 就收。
  // 再加一个总时长上限 --d-hold：正常从喇叭走到弹层远用不了这么久，怎么晃都不会一直开着。
  const holdMove = e => {
    if (e.pointerType !== 'mouse') return;
    const x = e.clientX, y = e.clientY;
    if ((x - H.px) ** 2 + (y - H.py) ** 2 < 9) return;
    if (!inHull(x, y, H.ax, H.ay) || !inHull(x, y, H.px, H.py)) { holdEnd(true); return; }
    H.px = x; H.py = y; holdArm();
  };
  const holdDown = e => { if (!root.contains(e.target)) holdEnd(true); };
  root._holdOn = () => H.on;
  root._popClose = () => { holdEnd(false); popClose(); };     // Esc
  root.addEventListener('pointerleave', e => {
    if (e.pointerType !== 'mouse' || V.drag || !popMode(pop)) return;
    // 离开前弹层一定是开着的（悬停 = 打开），除非被 Esc / 移开收起过（.vclosed）。此刻 :hover 已经失效，不能再读计算样式
    if (!root.classList.contains('vclosed') && el && el.root.classList.contains('on')) {
      H.on = true; H.ax = H.px = e.clientX; H.ay = H.py = e.clientY; root.classList.add('vhold');
      clearTimeout(H.cap); H.cap = setTimeout(() => holdEnd(true), D.hold);
      document.addEventListener('pointermove', holdMove, true); document.addEventListener('pointerdown', holdDown, true);
      holdArm();
      return;
    }
    // QA M4：鼠标点 / 拖过之后移开：焦点还在轨道上（:focus-within），弹层不该一直挂着
    if (root.contains(document.activeElement)) popClose();
  });
  root.addEventListener('pointerenter', () => { holdEnd(false); root.classList.remove('vclosed'); });
  root.addEventListener('focusin', e => { if (!root.contains(e.relatedTarget)) root.classList.remove('vclosed'); });
  root.addEventListener('wheel', e => {
    if (!e.deltaY) return;
    e.preventDefault(); volSet(V.cur() + (e.deltaY < 0 ? STEP : -STEP), 'wheel');
  }, {passive: false});
  trk.addEventListener('keydown', e => {
    const k = e.key, d = {ArrowRight: STEP, ArrowUp: STEP, ArrowLeft: -STEP, ArrowDown: -STEP, PageUp: PAGE, PageDown: -PAGE}[k];
    let v = null;
    if (d !== undefined) v = V.cur() + d; else if (k === 'Home') v = 0; else if (k === 'End') v = 1;
    if (v == null) return;
    e.preventDefault(); root.classList.remove('vclosed'); volSet(v, 'key');
  });
  mute.addEventListener('click', () => volMute());
  return {root, mute, pop, trk, fl, thw, th, tip, pct, cap, capL, capE, capSr};
}
const q5 = v => Math.round(Math.max(0, Math.min(1, v)) * 100) / 100;    // 百分之一精度（设置页滑条也是整百分比）
// how：drag / key / wheel / settings（设置页滑条，固定 CH.int）/ mute。c = 哪个通道（默认播放条当前调的那个）
function volSet(v, how, c = V.c) {
  v = q5(v);
  c.touched = true;
  if (how !== 'mute') {                           // 用户自己定了一个值（含拖到 0）：静音前的记忆作废，之后点喇叭 = 0 时恢复到 50
    c.muted = v === 0; c.v = v;
    if (c.pre === c.pre) { c.pre = NaN; try { localStorage.removeItem(c.preKey); } catch (_) {} }   // 只在真有记忆时清一次（review nit 1）
  }
  if (c === V.c) volPaint();
  volLive(c);
  if (how !== 'drag' && how !== 'mute') { clearTimeout(c.saveT); c.saveT = setTimeout(() => volCommit(c), D.doherty); }
  if (how !== 'settings' && c === CH.int) volSettingsPaint(cur(c));
}
function volMute() {
  if (!el) return;
  const c = V.c;
  if (c.muted || c.v === 0) {                    // 恢复：静音前的音量；没有（或本来就是 0）→ 50
    const back = c.pre > 0 ? c.pre : c.v > 0 ? c.v : .5;
    c.muted = false; c.v = back;
  } else { c.pre = c.v; c.muted = true; }
  try { if (c.muted) localStorage.setItem(c.preKey, String(c.pre)); } catch (_) {}
  volSet(c.v, 'mute', c); volCommit(c);
}
function sendLive(c, v) { c.liveAt = performance.now(); c.sent = v; if (typeof api === 'function') api('music_volume_live', {value: v, key: c.key}).catch(() => {}); }
function volLive(c) {                            // 节流：最多每 LIVE_MS 一次，最后一次一定发出
  const wait = c.liveAt + LIVE_MS - performance.now();
  clearTimeout(c.liveT);
  const go = () => { const v = cur(c); if (v !== c.sent) sendLive(c, v); else c.liveAt = performance.now(); };
  if (wait <= 0) go(); else c.liveT = setTimeout(go, wait);
}
// 唯一的保存入口。返回 settings_patch 的 Promise（没东西要存 = 已完成的 Promise）
function volCommit(c = V.c) {
  clearTimeout(c.saveT); c.saveT = 0;
  clearTimeout(c.liveT);                         // 落盘本身也改内存：排着的 live 不用再发（不会在 patch 之后又补一个旧值）
  const v = cur(c);
  if (typeof SET !== 'undefined' && SET && SET.general) SET.general[c.key] = v;
  if (c === CH.int) volSettingsCommitted(v);
  if (v === c.saved) { if (c.sent !== v) sendLive(c, v); return Promise.resolve(); }   // 拖走又拖回原值：盘上不用写，内存要回到原值
  c.saved = v; c.sent = v; c.liveAt = performance.now();
  if (typeof api !== 'function') return Promise.resolve();
  return api('settings_patch', {path: c.path, value: v}).catch(() => { c.saved = NaN; });
}
// 还没落盘的值（拖动中 / 停手 --d-doherty 内）：立刻存（打开 / 关闭设置页前调用，和 FLOW.flush 并列）
function volFlush() {
  return Promise.all([CH.int, CH.ext].map(c => (V.drag && c === V.c) || c.saveT ? volCommit(c) : null));
}
// 关窗口时交出还没落盘的值（FLOW.takePending 调用）；交出去之后当作已落盘
function volTake() {
  const out = [];
  for (const c of [CH.int, CH.ext]) {
    if (!((V.drag && c === V.c) || c.saveT || (c.touched && cur(c) !== c.saved))) continue;
    clearTimeout(c.saveT); c.saveT = 0;
    const v = cur(c); c.saved = v;
    out.push([c.path, v]);
  }
  return out;
}
// 设置页（index.html 的 rngCtl）：滑条跟着画 / 落盘后把值悄悄写进 draft（只有内置播放器音量在设置页上）
function volSettingsPaint(v) { const r = document.getElementById('set-music-vol'); if (r && r._set) r._set(v); }
function volSettingsCommitted(v) {
  volSettingsPaint(v);
  let d = null; try { d = typeof draft !== 'undefined' ? draft : null; } catch (_) {}    // index.html 的 let draft（设置页的草稿）
  if (W.FLOW && FLOW.quiet) FLOW.quiet(d, CH.int.path, v);
}
// 第一次用 SET 里的值（还没碰过时）。之后音量以通道里的值为准（SET 会被 FLOW 落盘回来的整份设置替换）。
// 外接那个键老设置里没有 → 当 1（= 不改播放器音量）
function volFromSet() {
  const g = typeof SET !== 'undefined' && SET && SET.general;
  if (!g) return;
  for (const c of [CH.int, CH.ext]) {
    if (c.touched || c.synced) continue;
    const raw = g[c.key];
    if (raw == null && c === CH.int) continue;
    c.synced = true; const v = raw == null ? c.def : +raw;
    if (isFinite(v)) { c.muted = v === 0; c.v = v === 0 ? (c.pre > 0 ? c.pre : 0) : v; c.saved = v; c.sent = v; }
  }
}
// 换通道（内置 ↔ 外接）：拖动中就当松手；旧通道还没落盘的值先存，排着的 live 也发掉（不丢、不串键）
function volUse(c) {
  if (c === V.c) return;
  const o = V.c;
  if (V.drag) { V.drag = false; V.rect = null; if (el) el.vol.root.classList.remove('drag'); volCommit(o); }
  else if (o.saveT) volCommit(o);
  else if (o.liveT) { clearTimeout(o.liveT); o.liveT = 0; const v = cur(o); if (v !== o.sent) sendLive(o, v); }
  V.c = c;
}
function volRender() {                           // 每次 state：同步 SET 里的初值、按 state.external 选通道
  if (!el) return;
  volFromSet();
  volUse(S.ext ? CH.ext : CH.int);
  const e = el.vol;
  const lab = tr(S.ext ? 'vol_label_ext' : 'music_vol');
  e.trk.setAttribute('aria-label', lab); setT(e.capSr, lab);
  // round9 PR-4（pr4b 复比第 6 条）：丝绸里音量搬进舞台的播放控制，看得见的那句按定稿写「音量」（不像在给滑条起名「本地音乐」）；外接播放器时照旧「外部播放器」。
  // 读屏名字不变：内置 = music_vol「本地音乐音量」、外接 = vol_label_ext——两种都说清是哪个音量
  setT(e.capL, tr((looked() === 'silk' || looked() === 'poster') && !el.inner.contains(e.root) ? 'vol_cap_silk' : 'vol_cap')); setT(e.capE, tr('vol_cap_ext')); e.cap.classList.toggle('ext', !!S.ext);
  e.root.title = '';
  volPaint();
}
function volPaint() {
  if (!el) return;
  const e = el.vol, v = V.cur(), p = Math.round(v * 100);
  e.root.style.setProperty('--v', v);
  e.root.classList.toggle('muted', V.c.muted);
  setT(e.pct, String(p)); setT(e.tip, String(p));
  e.trk.setAttribute('aria-valuenow', String(p)); e.trk.setAttribute('aria-valuetext', p + '%');
  // review nit 4：固定名字「静音」+ aria-pressed 表示状态（不再同时换标签）
  const ml = tr('vol_mute');
  e.mute.setAttribute('aria-label', ml); e.mute.title = ml; e.mute.setAttribute('aria-pressed', String(V.c.muted));
}
// < 1100 的音量弹层：打开着 = 喇叭被悬停 / 聚焦 / 正在拖，且没被 Esc / 移开收起
function volPopOpen() {
  if (!el || !popMode(el.vol.pop) || !el.root.classList.contains('on')) return false;
  const r = el.vol.root;
  return !r.classList.contains('vclosed') && (r.matches(':hover') || r.matches(':focus-within') || r.classList.contains('drag') || r.classList.contains('vhold'));
}
// Esc（QA M4 / review nit 6，WCAG 1.4.13）：先关「本局」弹层，再关音量弹层；有模态框盖在上面时不拦（Esc 归模态框）
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || !el || modalUp()) return;
  if (el.root.classList.contains('gopen')) {
    e.stopPropagation(); const back = el.game.contains(document.activeElement); gameOpen(false); if (back || document.activeElement === el.gb) el.gb.focus();
  } else if (volPopOpen()) {
    e.stopPropagation(); el.vol.root._popClose();
  }
}, true);
// ---------- 换场景：接棒 ----------
function finishJob() {
  const j = S.job; if (!j) return;
  S.job = null; j.dead = true;
  for (const a of j.anims) try { a.finish(); } catch (_) {}
  for (const n of j.nodes) n.remove();
}
function visibleIn(r, box) { return r.width > 0 && r.bottom > box.top + 8 && r.top < box.bottom - 8; }
// R-007 PR C（V4.1 §1 / §3 / §7）：换场景。
//   歌名先退后揭开：旧歌名（.ms-ghost）--d-exit-title --ease-exit 退（opacity → 0，full 另上移 6px）；新歌名晚 --d-enter-title-delay
//   再 --d-enter-title --ease-out 揭开（full：clip-path 从左往右 + opacity + 6px 上移归位；lite：只有 opacity，--d-lite）。
//   新歌名开始时旧歌名已走完 120 / 130（< .1），两份从不同时 > .5（tests/ui/test_c_motion.py 逐 16ms 帧量）。
//   连线：从被点的场景卡右沿中点到右栏歌名左侧一条 --gwen 虚线（"正在生效"），见 linkThread。
//   原来的"旧卡飞线到新卡 + 新卡缝一圈 + 外发光"去掉：记忆点只留这一条线（staging：同一时刻一个主角）。
function handoff(from, to, scene = true) {          // scene = false：同一场景里换歌，只有歌名先退后揭开
  finishJob();
  const L = lvl(); if (L === 'off' || !el || (W.NAV && NAV.page !== 'music') || document.hidden) return;
  const j = S.job = {anims: [], nodes: [], dead: false};
  const t = el.title, full = L === 'full';
  // 先量歌名的位置（歌名的揭开带 6px 位移，开始以后再量会偏）。切页进行中（NAV.busy：新屏正带着位移进场）不画线（QA 中-2）：
  // 这时量到的卡和歌名都带着屏的位移，线又画在固定的 .mo-layer 上，不跟屏走；同一时刻一个主角，歌名照常交接
  if (scene && !(W.NAV && NAV.busy && NAV.busy())) linkThread(j, to, L);
  if (S.prevTitle && S.prevTitle !== t.textContent) {
    const ghost = h('span', 'ms-ghost', S.prevTitle); ghost.setAttribute('aria-hidden', 'true');
    el.tl.append(ghost); j.nodes.push(ghost);
    j.anims.push(ghost.animate(full ? [{opacity: 1, transform: 'none'}, {opacity: 0, transform: 'translateY(-6px)'}] : [{opacity: 1}, {opacity: 0}],
      {duration: D.exitTitle, easing: EC.exit, fill: 'forwards'}));
  }
  j.anims.push(t.animate(full
    ? [{opacity: 0, clipPath: 'inset(0 100% 0 0)', transform: 'translateY(6px)'}, {opacity: 1, clipPath: 'inset(0 0 0 0)', transform: 'none'}]
    : [{opacity: 0}, {opacity: 1}],
    {duration: full ? D.enterTitle : D.lite, delay: D.enterTitleDelay, easing: EC.out, fill: 'backwards'}));
  // 本局线末尾新的一节：full 跟歌名同一拍进（opacity + translateX 8 → 0），lite 只淡入
  const last = el.segs.lastElementChild;
  if (scene && last && !el.game.hidden) j.anims.push(last.animate(full ? [{opacity: 0, transform: 'translateX(8px)'}, {opacity: 1, transform: 'none'}] : [{opacity: 0}, {opacity: 1}],
    {duration: full ? D.base : D.lite, delay: D.enterTitleDelay, easing: EC.out, fill: 'backwards'}));
  // 收尾：全部走完后把旧歌名节点、连线清掉，任务置空（不留看不见的节点）
  MO.wait(Math.max(D.enterTitleDelay + D.enterTitle, D.anticip + D.link)).then(() => { if (S.job === j) finishJob(); });
}
// 连线（V4.1 §3，PM 裁定 A / B）：当前高亮的场景卡（.card.active，必须就是 to）右沿 → 右栏歌名左侧，--gwen 1.5px 虚线（平针 3 2.4 = 正在生效）+ 两端 6px 方块。
//   不压字（裁定 A）：线只走"空隙"——先在本卡右边的列间空隙里竖走到行间空隙，沿行间空隙横走到最右一列卡片外的竖廊，在竖廊里上到歌名的高度，再横进右栏。
//   本卡右边同一行没有卡时直接横走。拐角 6px 圆角。路线由 linkRoute 按当时的卡片 / 分组标题矩形算，tests/ui/test_c_motion.py 逐点核对不碰任何文字 / 按钮。
//   时序（裁定 B）：高亮先换（轮询里 markActive 在 onState 之前；onState 也会先 markPlaying），晚 --d-anticip 线才出发，歌名晚 --d-enter-title-delay 揭开。
//   full：--d-link-reveal --ease-link 沿路径揭开（每段一个裁切矩形按走过的长度伸长，挂共享时钟，逐帧可推进），终点方块在线到达时 --d-fast 淡入（不弹）；
//         整条在 --d-link 的最后 --d-exit-bar 淡出（出比进短：120 < 揭开 340）。lite：不揭开，整条只做透明度（--d-lite 进、停、--d-exit-bar 出，
//         总长 --d-link）。off：不画。
//   不画：< 1100（底栏布局）、不在配乐页、卡片不在卡片区可视范围里、窗口隐藏、高亮的卡不是 to。卡片区滚动 / 改窗口大小 = 线立刻拿掉（位置已经不对）。
let linkSeq = 0;
const GAP = 14;                                   // 卡片网格的列 / 行间距（index.html .cards gap），读不到时用
function linkRoute(b, x2, y2) {
  const g0 = $('#groups'), box = g0.getBoundingClientRect(), rb = b.getBoundingClientRect();
  const vt = Math.max(rb.top, box.top + 4), vb = Math.min(rb.bottom, box.bottom - 4);
  if (vb - vt < 24) return null;
  // 障碍：别的卡片整块；分组标题按"看得见的部分"算——子元素（蝴蝶结 / 字 / 缎带）各自的框，加上 ::after 那条居中的细线。
  // 标题框下半截是空白（字和细线都垂直居中），按整个框算的话卡片和标题之间只剩 12px 的缝，线只能贴着卡片上沿 6px 走（QA 低-1）
  const obs = [...g0.querySelectorAll('.card')].filter(e => e !== b).map(e => e.getBoundingClientRect());
  for (const h2 of g0.querySelectorAll('.group > h2')) {
    const hr = h2.getBoundingClientRect(); if (!(hr.width > 0)) continue;
    for (const c of h2.children) obs.push(c.getBoundingClientRect());
    const ah = parseFloat(getComputedStyle(h2, '::after').height) || 2, cy = hr.top + hr.height / 2;
    obs.push({left: hr.left, right: hr.right, top: cy - ah / 2 - 1, bottom: cy + ah / 2 + 1, width: hr.width, height: ah + 2});
  }
  obs.splice(0, obs.length, ...obs.filter(r => r.width > 0));
  const right = Math.max(rb.right, ...[...g0.querySelectorAll('.card')].map(e => e.getBoundingClientRect().right));
  const xc = (right + x2) / 2;                    // 竖廊：最右一列卡片和右栏歌名之间
  if (x2 - right < 16) return null;
  const y1 = (vt + vb) / 2, x1 = rb.right;
  const hits = (xa, xb, ya, yb) => obs.some(r => r.right > xa && r.left < xb && r.bottom > ya && r.top < yb);
  const pts = [[x1, y1]];
  if (hits(x1 + 1, xc, y1 - 6, y1 + 6)) {          // 同一行右边还有卡：进列间空隙，竖走到上 / 下的行间空隙
    const cs = getComputedStyle(b.parentElement), cg = parseFloat(cs.columnGap) || GAP, rg = parseFloat(cs.rowGap) || GAP;
    const xg = x1 + cg / 2;
    const band = dir => {                         // dir = -1 上方空隙 / +1 下方空隙：[离卡近的一边, 离卡远的一边] 的中线，c = 中线离两边的距离
      const near = dir < 0 ? rb.top : rb.bottom;
      let far = near + dir * 40;
      for (const r of obs) if (r.right > xg && r.left < xc) {
        if (dir > 0 && r.top >= near - 1) far = Math.min(far, r.top);
        if (dir < 0 && r.bottom <= near + 1) far = Math.max(far, r.bottom);
      }
      const y = (near + far) / 2;
      return y > box.top + 3 && y < box.bottom - 3 && Math.abs(far - near) >= 6 ? {y, c: Math.abs(far - near) / 2} : null;
    };
    // QA 低-1：线横走时离两边的卡（含同一行右边的卡）至少半个行距——行间空隙走中线；卡和分组标题之间那条窄缝（12px）不走，
    // 否则线贴着右边卡片的上沿 6px 平行走，像在给那张卡描边。两条都够宽时取离歌名近的；都不够宽时取宽的那条
    const ok = q => q && q.c >= rg / 2 - .01;
    const up = band(-1), dn = band(1);
    const pick = ok(up) && ok(dn) ? (Math.abs(up.y - y2) <= Math.abs(dn.y - y2) ? up : dn) : ok(up) ? up : ok(dn) ? dn
      : up && dn ? (up.c >= dn.c ? up : dn) : up || dn;
    const yb = pick ? pick.y : null;
    if (yb == null) return null;
    pts.push([xg, y1], [xg, yb], [xc, yb]);
  } else pts.push([xc, y1]);
  pts.push([xc, y2], [x2, y2]);
  return pts;
}
function roundPath(pts, rad = 6) {                // 折线 → 圆角路径（拐角用二次曲线，半径不超过相邻两段的一半）
  const f = v => v.toFixed(1);
  let d = `M${f(pts[0][0])} ${f(pts[0][1])}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const [ax, ay] = pts[i - 1], [bx, by] = pts[i], [cx, cy] = pts[i + 1];
    const l1 = Math.hypot(bx - ax, by - ay), l2 = Math.hypot(cx - bx, cy - by);
    if (l1 < .5 || l2 < .5) continue;
    const r = Math.min(rad, l1 / 2, l2 / 2);
    d += ` L${f(bx - (bx - ax) / l1 * r)} ${f(by - (by - ay) / l1 * r)} Q${f(bx)} ${f(by)} ${f(bx + (cx - bx) / l2 * r)} ${f(by + (cy - by) / l2 * r)}`;
  }
  const z = pts[pts.length - 1];
  return d + ` L${f(z[0])} ${f(z[1])}`;
}
function linkThread(j, to, L) {
  const layer = $('.mo-layer'), b = $('#groups .card.active'), g0 = $('#groups');
  if (!layer || !b || b.id !== 'card-' + to || !g0 || NARROW.matches || !el || el.root.hidden) return null;
  const rb = b.getBoundingClientRect(), rt = el.title.getBoundingClientRect();
  if (!visibleIn(rb, g0.getBoundingClientRect()) || !(rt.width > 0)) return null;
  const x2 = rt.left - 10, y2 = rt.top + Math.min(rt.height, 40) / 2;
  const pts = linkRoute(b, x2, y2);
  if (!pts) return null;
  const [x1, y1] = pts[0], d = roundPath(pts), id = 'ms-link-clip-' + (++linkSeq);
  const full = L === 'full';
  const g = sv('g', {class: 'ms-link', 'aria-hidden': 'true', opacity: 0, 'data-card': b.id}, layer); j.nodes.push(g);
  // 揭开 = 沿折线走：每一段一个裁切矩形，按已走过的长度伸长（只有水平 / 竖直段，矩形就够；比整窗 <mask> 便宜得多——软件合成下 mask 每帧多一次整层合成）
  const cp = sv('clipPath', {id}, g), segs = [];
  let acc = 0;
  for (let i = 1; i < pts.length; i++) {
    const [ax, ay] = pts[i - 1], [bx, by] = pts[i], l = Math.hypot(bx - ax, by - ay);
    segs.push({ax, ay, dx: (bx - ax) / (l || 1), dy: (by - ay) / (l || 1), l, at: acc, r: sv('rect', {width: 0, height: 0}, cp)}); acc += l;
  }
  const len = acc;
  const reveal = k => {                           // k = 0..1：已揭开的比例
    const lr = len * k;
    for (const q of segs) {
      const p = Math.max(0, Math.min(q.l, lr - q.at)), ex = p > 0 ? 6 : 0;   // 拐角的圆弧、线端方块都在 6px 的余量里
      const xa = q.ax, ya = q.ay, xb = q.ax + q.dx * p, yb = q.ay + q.dy * p;
      q.r.setAttribute('x', (Math.min(xa, xb) - ex).toFixed(1)); q.r.setAttribute('y', (Math.min(ya, yb) - ex).toFixed(1));
      q.r.setAttribute('width', (p > 0 ? Math.abs(xb - xa) + 2 * ex : 0).toFixed(1)); q.r.setAttribute('height', (p > 0 ? Math.abs(yb - ya) + 2 * ex : 0).toFixed(1));
    }
    g.dataset.k = k.toFixed(4);
  };
  const line = sv('g', {'clip-path': `url(#${id})`}, g);
  sv('path', {class: 'ms-link-path', d, fill: 'none', style: 'stroke:var(--gwen)', 'stroke-width': 1.5, 'stroke-dasharray': '3 2.4'}, line);
  sv('rect', {x: (x1 - 3).toFixed(1), y: (y1 - 3).toFixed(1), width: 6, height: 6, style: 'fill:var(--gwen)'}, line);
  const end = sv('rect', {x: (x2 - 3).toFixed(1), y: (y2 - 3).toFixed(1), width: 6, height: 6, style: 'fill:var(--gwen)', opacity: 0}, g);
  reveal(full ? 0 : 1);
  const t0 = MO.now() + D.anticip, T = D.link, R = D.linkReveal, X = D.exitBar, fadeAt = T - X;   // reviewer 建议 1：出比进短
  S.link = {g, x1, y1, x2, y2, card: b.id, st: g0.scrollTop, w: innerWidth, h: innerHeight};
  MO.run(v => {
    if (j.dead || !g.isConnected) return false;
    const tt = v - t0;
    if (tt < 0) return;                          // 高亮先换：线晚 --d-anticip 才出发
    if (full) {
      g.setAttribute('opacity', (1 - E.exit(Math.max(0, Math.min(1, (tt - fadeAt) / X)))).toFixed(3));
      reveal(E.link(Math.min(1, tt / R)));
      end.setAttribute('opacity', (E.out(Math.max(0, Math.min(1, (tt - R) / D.fast)))).toFixed(3));
    } else {
      end.setAttribute('opacity', 1);
      const op = tt < D.lite ? E.out(tt / D.lite) : tt > fadeAt ? 1 - E.exit((tt - fadeAt) / X) : 1;
      g.setAttribute('opacity', Math.max(0, Math.min(1, op)).toFixed(3));
    }
    if (tt >= T) { g.remove(); return false; }
  });
  return g;
}
// 卡片区滚动 / 改窗口大小：线的位置已经不对，立刻拿掉（歌名照常走完）
// （滚动 / resize 事件是下一帧才派发的：只看位置真的变了没有，建线之前的那次滚动不算）
function linkDrop() { const l = S.link, g0 = $('#groups'); if (l && l.g.isConnected && (!g0 || g0.scrollTop !== l.st || innerWidth !== l.w || innerHeight !== l.h)) l.g.remove(); }
addEventListener('resize', linkDrop);
document.addEventListener('scroll', e => { if (e.target && e.target.id === 'groups') linkDrop(); }, true);

// ---------- 状态 ----------
function onState(s) {
  const prev = S.playing, wasGame = S.game;
  const now = performance.now();
  S.game = !!s.game;
  if (S.game && !wasGame) { S.segs = []; S.gameAt = now; }          // 新的一局：本局线清空
  const changed = (s.playing || '') !== prev, wasPaused = S.paused;
  S.prevTitle = el ? el.title.textContent : '';
  S.playing = s.playing || ''; S.paused = !!s.paused; S.waiting = s.waiting || ''; S.track = s.track || '';
  S.bpm = s.bpm || 0; S.ext = !!s.external; S.remote = !!s.remote;
  S.song = s.song || '';                                             // round9 PR-3：后端报告的这一首（新骨架的「第几首 / 下一首」和歌名出自同一次轮询）
  if (changed) queueReset();                                         // 2.4.1 播放列表：换场景 = 旧列表、排着的点击全作废
  queueSong(s.song);                                                 // 哪一行在放以后端为准（网易云自己换歌也跟着走）
  const dur = +s.dur || 0, pos = +s.pos || 0;
  S.dur = dur; S.pos = pos; S.at = now;
  if (changed && S.playing && S.game) S.segs.push({id: S.playing, t: (now - (S.gameAt || now)) / 1000});
  if (changed && prev) { const c = document.getElementById('card-' + prev); if (c) c.style.removeProperty('--glow-x'); S.glow = NaN; }
  if (changed && S.playing && typeof W.markPlaying === 'function') W.markPlaying(S.playing);   // PM 裁定 B：高亮先换（轮询里已经换好时什么都不做）
  if (S.paused && !wasPaused && !changed && S.built && S.seen) waveSettle();      // 别处暂停（轮询才知道）也落定
  else if (WV.settling && (changed || !S.paused)) settleCancel();                // 换场景 / 别处继续：这一轮落定作废
  render();
  if (stageOn() && !S.playing) volRender();                          // round9 PR-4：音量在舞台上，没在放也要按设置 / 外接播放器对齐（经典的 render 没在放就不走到这）
  if (stageOn()) { S.seen = true; W.STAGE.commit(); return; }        // round9 PR-3：新骨架同帧提交；经典的接棒演出不播（主角条藏着）
  if (changed && S.playing && prev && S.built && S.seen) handoff(prev, S.playing);        // 从收起态出来不接棒：整条展开本身就是进场
  else if (!changed && S.playing && S.built && S.seen && S.prevTitle && el && S.prevTitle !== el.title.textContent) handoff(prev, S.playing, false);   // R-007 PR C：同场景换歌
  S.seen = true;
}
// 卡片重画之后（loadMoments）：光斑位置补一次
// 播放条 / 键盘按下暂停（index.html stopMusic）：不等轮询，立刻落定音浪
function pauseNow() { if (!S.playing || S.paused) return; S.paused = true; waveSettle(); render(); stageCommit(); }   // render：❚❚ / ▶ 和「暂停中」也立刻换
// 按下继续：落定作废，音浪从当前高度立刻接着跳（不等轮询；下一帧 tick 就是活的）
function settleCancel() { WV.settleSeq++; WV.settling = false; WV.stillKey = ''; }
function resumeNow() {
  if (!S.playing || !S.paused) return;
  S.paused = false; settleCancel();
  // rAF 第一帧来之前，轮询的 render() 会补一帧：给它一个"活的"起点（从当前高度推一步），别先跳回定格频谱
  WV.last = {t: performance.now() / 1000, energy: 0, beat: 0}; WV.t = NaN;
  render(); stageCommit();
}
function onCards() { Q.key = ''; S.glow = NaN; if (S.playing) paintProgress(true); else render(); ambWatch(); if (W.STAGE) W.STAGE.onCards(); }
// R-007 PR C（V4.1 §2.2）：本局时间轴当前节点（最后一段 = 正在放的场景）呼吸。节点外一圈 1px 线框（.ms-br），每 --d-breath 一次：
//   full = 从 .5 倍扩到 1.6 倍同时淡出（前 70%，--ease-out），后 30% 不显示；lite / off / 暂停 / 停 / 看不见 = 不显示、静止
//   （PM 裁定 3 / reviewer 阻断 2：lite 的常驻动态只有放歌时的音浪和 #flow，呼吸不在内；SKILL §3.5 例外清单里只列 full 放歌时的这一个呼吸）。
//   不是 CSS 循环（放歌时 iterations = Infinity 的动画必须为 0，F.3）：只在 index.html 那一个 rAF 的 tick 里写一个元素的 transform / opacity，
//   rAF 停（不在配乐页、窗口隐藏、模态框、暂停）它就停；停下那一帧（once）收起。
function breathe(now, live) {
  const r = el.segs.lastElementChild && el.segs.lastElementChild.querySelector('.ms-br');
  if (!r) return;
  const L = lvl(), seg = S.segs[S.segs.length - 1];
  const on = live && L === 'full' && !S.paused && !el.game.hidden && seg && seg.id === S.playing && (!NARROW.matches || el.root.classList.contains('gopen'));
  if (!on) { if (r._on) { r._on = false; r.style.opacity = '0'; r.style.transform = ''; } return; }
  r._on = true;
  const p = (now % D.breath) / D.breath, k = Math.min(1, p / .7);
  r.style.transform = `scale(${(.5 + 1.1 * E.out(k)).toFixed(3)})`; r.style.opacity = (.9 * (1 - k)).toFixed(3);
}
// index.html 唯一的 rAF：full + 放歌时每帧调；停下 / 暂停 / 换档时 once = true 调一次（补画静态）。不另开时钟。
function tick(now, a) {
  if (!S.playing || !el) return;
  if (stageOn()) { stageTick(now, a); return; }
  breathe(now, a && !a.once);
  if (!S.paused) paintProgress(false, now);
  if (!waveFit()) return;
  if (a && !a.once && waveLive()) {
    WV.last = {t: now / 1000, energy: +a.energy || 0, beat: Math.max(0, Math.min(1, ((+a.pulse || .5) - .5) * 2))};
    WV.stillKey = ''; waveDraw(WV.last);
  } else waveStill(true);
}

// round9 PR-4：新外观的波形画布 #st-cv（STAGE.looks[外观].draw → 这里）。同一份 WV.h，画法 = stageStyle（auto：丝绸 = ribbon）。
// live（full + 正在放）每帧画；其余只在「进度走过半列 / 柱高（换歌、暂停的平静帧）/ 画法 / 尺寸 / 主题 / 外观」变了才画（PM 裁定 7：lite / off 没有装饰帧，≤ 2 次 / 秒）。
// 播放头是 DOM（stage.js .st-ph）：画布只在播放头两侧给 bars / line / cross 留一点空，丝带不留（线结压在中线上）。
const SG = {w: 0, h: 0, dpr: 0, key: '', G: null, gk: '', ctx: null, cv: null, draws: 0, ms: 0};
function stageGrad(c, Wd, H, cy, pad) {
  const C = WV.col, sc = (typeof COLOR !== 'undefined' && COLOR[S.playing]) || C.gold, key = [Wd, H, sc, WV.colTheme].join();
  if (key === SG.gk && SG.G) return SG.G;
  SG.gk = key;
  const band = stops => { const g = c.createLinearGradient(0, 0, Wd, 0); for (const [o, col] of stops) g.addColorStop(o, col); return g; };
  const [mr, mg, mb] = hexRgb(C.mist), [br, bg_, bb] = hexRgb(C.bg), mist = a => `rgba(${mr},${mg},${mb},${a})`, deep = a => `rgba(${br},${bg_},${bb},${a})`;
  const tip = c.createLinearGradient(0, 0, 0, H), f = y => Math.max(0, Math.min(1, y / H));
  tip.addColorStop(f(pad), mist(.62)); tip.addColorStop(f(cy - (cy - pad) * .55), mist(0)); tip.addColorStop(f(cy), deep(.14));
  tip.addColorStop(f(cy + (cy - pad) * .55), mist(0)); tip.addColorStop(f(H - pad), mist(.62));
  const [sh, ss] = hsl(hexRgb(sc)), soft = band([[0, hslCss(sh - 8, ss * .45, C.light ? .42 : .6)], [1, hslCss(sh + 8, ss * .4, C.light ? .46 : .68)]]);
  return (SG.G = {vivid: band(C.band), muted: band(C.bandMuted), tip, sc, soft});
}
function stageBars(c, d, Wd, H, G, cy, pad, span, ind, nx, g0, g1) {     // 镜像频谱，柱宽按这张画布的列距算（经典那条的柱位表不动）
  const n = WV.n, pd = Wd / n, gap = Math.round(2 * d), bw = Math.max(1, Math.min(Math.floor(pd) - gap, Math.max(Math.round(3 * d), Math.round(pd * .62))));
  const r = Math.min(bw >> 1, Math.round(1.5 * d)), minH = Math.max(1, Math.round(1.5 * d)), dn = H - pad - cy;
  const done = new Path2D(), todo = new Path2D();
  for (let i = 0; i < n; i++) {
    const x = Math.round(i * pd + (pd - bw) / 2);
    if (!ind && x + bw >= g0 && x <= g1) continue;
    const v = Math.min(1, WV.h[i]), up = Math.max(minH, Math.round(v * span)), lo = Math.max(minH, Math.round(v * dn)), p = ind || x < nx ? done : todo;
    if (p.roundRect && up + lo >= 4 * r) p.roundRect(x, cy - up, bw, up + lo, r); else p.rect(x, cy - up, bw, up + lo);
  }
  c.globalAlpha = 1; c.fillStyle = G.vivid; c.fill(done);
  c.globalAlpha = .42; c.fillStyle = G.muted; c.fill(todo);
  c.globalCompositeOperation = 'source-atop';
  c.globalAlpha = .1; c.fillStyle = G.sc; c.fillRect(0, 0, Wd, H);
  c.globalAlpha = 1; c.fillStyle = G.tip; c.fillRect(0, 0, Wd, H);
  c.globalCompositeOperation = 'source-over';
}
// 丝绸丝带（LANDING-PLAN §1.3；定稿 silk-final/index.html 的画法）：每 4 CSS px 一个点（1312 宽 ≈ 330 点），点高 = 这首歌的「布纹」× 这一刻的音浪。
//   布纹 RB.tex：按歌名 + 场景播种（和 waveSeed 同一个 key，换歌才变）——定稿 waveData 的三段正弦起伏 + 一段副歌鼓包 + 逐点 0.55–1.15 的粗细，静态不动；
//   音浪：同一份 WV.h（waveSim 每帧推的频谱，经典柱子用的那份）按 x 线性插值，2 × 柱高^0.75、封顶 1.35（暂停的平静帧 ≈ 0.27，放歌时 1–1.35）。
//   乘起来平滑两遍（1-2-1），两端 4.5% 收成针尖，半宽 = 0.46 × 画布高。不逐帧分配：缓冲按点数复用。
// 两层：#st-cv = 整条未播放（--gwen-hi 薄纱 + 细边 + 25% 中线）；.st-cvp = 整条已播放（--stage-hi-lo → 提亮的渐变 + 亮边 + 实心中线），
//   由 stage.js 在写播放头的同一处按同一个 px 裁切（clip-path），所以填充永远停在播放头上（PR 171 评审 bug 1）
const RB = {key: '', m: 0, tex: null, v: null, w: null, ctx: null, cv: null};
function ribbonTex(m) {
  const key = WV.seed + '|' + m;
  if (RB.key === key && RB.tex) return RB.tex;
  RB.key = key; RB.m = m;
  let hsh = 2166136261; for (let i = 0; i < key.length; i++) { hsh ^= key.charCodeAt(i); hsh = Math.imul(hsh, 16777619); }
  const rnd = () => { hsh = Math.imul(hsh ^ (hsh >>> 15), 2246822507); hsh = Math.imul(hsh ^ (hsh >>> 13), 3266489909); hsh ^= hsh >>> 16; return (hsh >>> 0) / 4294967296; };
  const p1 = rnd() * 6.283, p2 = rnd() * 6.283, p3 = rnd() * 6.283, ch = .4 + .3 * rnd(), cw = .07 + .04 * rnd();
  const t = RB.tex = new Float32Array(m); RB.v = new Float32Array(m); RB.w = new Float32Array(m);
  for (let j = 0; j < m; j++) {
    const x = m > 1 ? j / (m - 1) : 0;
    const env = .35 + .25 * Math.sin(x * Math.PI * 3.1 + p1) + .22 * Math.sin(x * Math.PI * 9.3 + p2) + .1 * Math.sin(x * Math.PI * 23 + p3) + .22 * sstep(cw, 0, Math.abs(x - ch));
    t[j] = Math.max(.06, Math.min(1, env * (.55 + .6 * rnd())));
  }
  return t;
}
function ribbonLayer(cv, w, h, on) {
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  if (cv !== RB.cv) { RB.cv = cv; RB.ctx = cv.getContext('2d'); }
  RB.ctx.clearRect(0, 0, w, h);
  return on;
}
function ribbon(c, g, d, Wd, H, cy, L, bt) {
  const n = WV.n, m = Math.max(16, Math.round(Wd / d / 4)), tex = ribbonTex(m), v = RB.v, w = RB.w, C = WV.col;
  // pr6h（评审 landing-pr6f-motion：resume 150–167ms 已是「正在播放」、丝带还是暂停的细线，200ms 才一下鼓满）：门控 MO.G.swell（0–1，平时不写 = 1）——
  //   画出来的柱高 = 暂停的平静高 + （活的柱高 − 平静高）× swell：继续提交那一帧由动效把 swell 从 0 起 --d-fast 缓出到 1，丝带同一帧开始鼓起
  const SW = W.MO && MO.G && MO.G.swell < 1 ? Math.max(0, MO.G.swell) : 1;
  for (let j = 0; j < m; j++) {
    const f = n > 1 ? j / (m - 1) * (n - 1) : 0, i = Math.floor(f), u = f - i, i1 = Math.min(n - 1, i + 1), a = WV.h[Math.min(n - 1, i)], b = WV.h[i1];
    let hh = a + (b - a) * u;
    if (SW < 1) { const ca = waveCalm(Math.min(n - 1, i)), cc = ca + (waveCalm(i1) - ca) * u; hh = cc + (hh - cc) * SW; }
    v[j] = Math.min(1.08, tex[j] * Math.min(1.35, 2 * Math.pow(Math.max(0, Math.min(1, hh)), .75)));
  }
  for (let k = 0; k < 2; k++) { w[0] = v[0]; w[m - 1] = v[m - 1]; for (let j = 1; j < m - 1; j++) w[j] = (v[j - 1] + 2 * v[j] + v[j + 1]) / 4; v.set(w); }
  const span = H * .46, X = j => j / (m - 1) * Wd;
  // round9 PR-6（MOTION-DESIGN §2 第 1 条、§5.1）：换场景 / 换歌的门控 MO.G——base = 整体高度系数，front = 针领着新丝带长到哪（0–1，前沿 40px 软边）；
  // pr6b：dim = 整条丝带的透明度系数；ghost = 提交前最后一帧旧丝带的点高（px）。平时 base = 1、dim = 1、lo = 0、ghost = null：画出来和没有门控逐像素相同
  // pr6j（评审 landing-pr6i-motion 第 1 条，5/5：song / press 数据帧旧丝带只剩 .6 的淡影、新丝带在针前面是 0 高，整条读成一根平线闪一帧）：
  //   lo > 0（换场景 / 换歌）= 丝带整条一直是满亮、满高的一条：形状从旧丝带（ghost）--d-fast 变成新丝带（x = 0 → 1，动效推；不再在针前面收成 0 高、也不叠两条）；
  //   形状一帧的变化 ≤ .35（图形的上限）；针只负责针后那 160px 提亮。
  // pr6k（评审 landing-pr6j-motion song，5/5：新丝带那道 .3 的预告轮廓读成「第二条波形」）：不再另描新形状的轮廓——任何一帧屏上只有正在变形的这一条
  //   （每张画布一次填充 + 一次描边）。lo 只是「变形中」的开关（silk_fx 写 1）
  const G = W.MO && MO.G, gb = G ? G.base : 1, gf = G ? G.front * Wd : Wd, soft = 40 * d, A = G && G.dim < 1 ? G.dim : 1;
  const lo = G && gb < 1 && G.lo > 0 ? Math.min(1, G.lo) : 0, gx = lo ? Math.max(0, Math.min(1, +G.x || 0)) : 1;
  for (let j = 0; j < m; j++) { const x = j / (m - 1), gt = gb >= 1 || lo ? 1 : Math.max(gb, Math.min(1, Math.max(0, (gf - X(j)) / soft))); v[j] *= Math.min(1, x / .045, (1 - x) / .045) * span * gt; }
  const gh = lo && gx < 1 && G.ghost && G.ghost.length === m ? G.ghost : null;
  let mv = v;
  if (gh) { mv = RB.mv && RB.mv.length === m ? RB.mv : (RB.mv = new Float32Array(m)); for (let j = 0; j < m; j++) mv[j] = gh[j] + (v[j] - gh[j]) * gx; }
  const path = hv => g => { g.beginPath(); g.moveTo(0, cy); for (let j = 0; j < m; j++) g.lineTo(X(j), cy - hv[j]); for (let j = m - 1; j >= 0; j--) g.lineTo(X(j), cy + hv[j]); g.closePath(); };
  const trace = path(mv), lw = Math.max(1, Math.round(d));
  const un = (tr, a) => { c.lineJoin = 'round'; tr(c); c.globalAlpha = .12 * a; c.fillStyle = C.un; c.fill(); c.globalAlpha = .34 * a; c.lineWidth = lw; c.strokeStyle = C.un; c.stroke(); };
  RB.shown = mv;                                                       // pr6j：画出来的那一条（变形中 = 旧 → 新之间），ribbonSnap 拍的是它
  un(trace, A);
  c.globalAlpha = .25 * A; c.fillStyle = C.text; c.fillRect(0, Math.round(cy - lw / 2), Wd, lw); c.globalAlpha = 1;
  // 针刚缝过的那一段（针后 160px）用已缝的亮色、往后渐隐：看得出是针领着新丝带长出来（§8 第 1 轮第 1 条）。只在门控进行中（0 < front < 1）画
  // pr6k：变形中（lo）针走出右端（front ≥ 1，针多走 40px）以后这段照旧画、从右端滑出去，透明度按 MO.G.hl 淡到 0（不再在 front = 1 那一帧整段没了）
  const fo = lo && G.hl != null ? Math.max(0, Math.min(1, +G.hl)) : 1;
  if (G && gb < 1 && G.front > 0 && (G.front < 1 || (lo && fo > 0))) {
    const tl = 160 * d, x0 = Math.max(0, gf - tl), hl = c.createLinearGradient(gf - tl, 0, gf, 0); hl.addColorStop(0, C.hiPale.replace('rgb(', 'rgba(').replace(')', ',0)'));
    if (lo) { hl.addColorStop(1 - soft / tl, C.hiPale); hl.addColorStop(1, C.hiPale.replace('rgb(', 'rgba(').replace(')', ',0)')); } else hl.addColorStop(1, C.hiPale);   // pr6j：丝带不在针前收成 0 高了，亮色自己在前沿 40px 软边里收掉（不留一道竖边）
    // pr6k（评审 landing-pr6j-motion 遗留 ④，两轮 3/5：扫光走完那一帧亮的那段一下没了，333–467ms 丝带读成「暗了一截、拖尾」）：
    //   换场景 / 换歌（lo）时亮的那段透明度再乘 fo = MO.G.hl（silk_fx 写：针走的最后 40% 时间里匀速 1 → 0）——扫光收尾那一帧就是静止的亮度，不再从亮一步掉回去
    c.save(); c.beginPath(); c.rect(x0, 0, gf - x0, H); c.clip(); trace(c); c.globalAlpha = .85 * fo; c.fillStyle = hl; c.fill(); c.restore(); c.globalAlpha = 1;
  }
  // pr6b 节拍（A11，评审「节拍几乎看不见」）：线结前面那段还没缝的线（播放头往后 BEAT_TAIL px，按丝带的形状）在重拍上亮一下——一层已缝亮色，
  // 透明度 ≤ BEAT_A × --beat，往远处渐隐（亮度变化 ≤ 15%，SKILL §3.6）。bt 只在 full + 正在放的逐帧画面里给（stageDraw 的 o.live）；lite / off / 暂停 = 0，这一层不画
  // pr6d（评审 landing-pr6c-motion「beat 太弱」5/5）：亮度上限不动（≤ BEAT_A = 15%），把亮的那段拉长、做实——线结后面 BEAT_BACK 起亮，
  // 线结前 BEAT_HOLD 那一段整段满亮（原来从线结起就开始渐隐，实际只有前 30px 左右看得出），再往前渐隐到 BEAT_TAIL（140 → 300）
  if (bt > 0 && L >= 0 && L < Wd) {
    const tl = BEAT_TAIL * d, tb = BEAT_BACK * d, x0 = Math.max(0, L - tb), x1 = Math.min(Wd, L + tl), hb = c.createLinearGradient(L - tb, 0, L + tl, 0);
    const z = C.hiPale.replace('rgb(', 'rgba(').replace(')', ',0)'), u = tb / (tb + tl);
    hb.addColorStop(0, z); hb.addColorStop(u, C.hiPale); hb.addColorStop(u + (1 - u) * BEAT_HOLD, C.hiPale); hb.addColorStop(1, z);
    c.save(); c.beginPath(); c.rect(x0, 0, x1 - x0, H); c.clip(); trace(c); c.globalAlpha = BEAT_A * Math.min(1, bt); c.fillStyle = hb; c.fill(); c.restore(); c.globalAlpha = 1;
  }
  if (!g) return;
  const gr = g.createLinearGradient(0, 0, Math.max(1, Math.min(Wd, L)), 0); gr.addColorStop(0, C.hiLo); gr.addColorStop(1, C.hiPale);
  const pl = (tr, a) => { g.lineJoin = 'round'; tr(g); g.globalAlpha = .78 * a; g.fillStyle = gr; g.fill(); g.globalAlpha = a; g.lineWidth = Math.max(1, 1.2 * d); g.strokeStyle = C.hiPale; g.stroke(); };
  pl(trace, A);
  g.globalAlpha = A;
  const t = Math.max(1, Math.round(1.5 * d)); g.fillStyle = C.text; g.fillRect(0, Math.round(cy - t / 2), Wd, t); g.globalAlpha = 1;
}
// 海报竖条（LANDING-PLAN §1.3「bars：竖条频谱」，定稿 round12-final/poster-final）：4 CSS px 宽、间距 3（列距 7），上下对称、圆角 2；
// 柱高 = 这首歌的布纹（ribbonTex，按歌名播种，换歌才变）× 这一刻的音浪（WV.h 按 x 插值，同丝带），最矮 4px。
// 已播放 = --stage-hi-lo → 提亮的 --stage-hi 渐变（渐变只铺到播放头），未播放 = --gwen-hi 24%。播放头两侧各留 8px 空（DOM 播放头压在空里）。
// 只用舞台 token：墨白下是金 / 白金，没有蓝（test_ink_no_blue）
function posterBars(c, d, Wd, H, cy, nx, ind) {
  const pitch = 7 * d, bw = Math.max(1, Math.round(4 * d)), m = Math.max(8, Math.floor((Wd + 3 * d) / pitch)), n = WV.n, tex = ribbonTex(m), C = WV.col;
  const r = Math.min(bw / 2, 2 * d), minH = 4 * d, span = H - 2 * Math.round(WAVE_PAD * d), cut = ind ? Wd + 1 : nx, g0 = nx - 8 * d, g1 = nx + 8 * d;
  const done = new Path2D(), todo = new Path2D(), x0 = Math.round((Wd - ((m - 1) * pitch + bw)) / 2);
  for (let j = 0; j < m; j++) {
    const x = Math.round(x0 + j * pitch);
    if (!ind && x + bw >= g0 && x <= g1) continue;
    const f = m > 1 ? j / (m - 1) * (n - 1) : 0, i = Math.floor(f), u = f - i, a = WV.h[Math.min(n - 1, i)], b = WV.h[Math.min(n - 1, i + 1)];
    const v = Math.min(1, tex[j] * Math.min(1.35, 2 * Math.pow(Math.max(0, Math.min(1, a + (b - a) * u)), .75))), hh = Math.max(minH, Math.round(v * span));
    const p = x + bw <= cut ? done : todo;
    if (p.roundRect && hh >= 2 * r) p.roundRect(x, Math.round(cy - hh / 2), bw, hh, r); else p.rect(x, Math.round(cy - hh / 2), bw, hh);
  }
  const gr = c.createLinearGradient(0, 0, Math.max(1, Math.min(Wd, ind ? Wd : nx)), 0); gr.addColorStop(0, C.hiLo); gr.addColorStop(1, C.hiPale);
  c.globalAlpha = 1; c.fillStyle = gr; c.fill(done);
  c.globalAlpha = .24; c.fillStyle = C.un; c.fill(todo); c.globalAlpha = 1;
}
// 节拍亮一下的那段长度和最大透明度（SKILL §3.6：亮度变化 ≤ 15%）
const BEAT_TAIL = 300, BEAT_BACK = 24, BEAT_HOLD = .35, BEAT_A = .15;   // pr6d：140 → 300，加线结后 24px 起亮、前 35% 满亮
// 动效拍旧丝带的淡影用：最后画出来的那一帧的点高（px）。没画过 / 不是丝带 = null
// pr6h：继续提交那一帧把柱高直接推到「这一刻活的」高度（暂停时柱高停在平静帧，rAF 下一帧才开始推、还要两三帧才追上）——鼓起的快慢只归 MO.G.swell 管
function waveWake() {
  if (!WV.n || !WV.h || !waveLive()) return;
  // 能量用暂停前最后一帧活的（WV.en；resumeNow 垫的 WV.last 能量是 0）；推完 WV.t 作废：下一帧 rAF 从这里接着走（dt = 0，不重推）
  const t = WV.last ? WV.last.t : performance.now() / 1000;
  WV.t = t - .05; settleCancel(); waveSim({t, energy: WV.en != null ? WV.en : .5, beat: 0}); WV.t = NaN;
}
function ribbonSnap() { const v = RB.shown && RB.shown.length === (RB.v && RB.v.length) ? RB.shown : RB.v; return v && RB.drawn ? Float32Array.from(v) : null; }
function stageDraw(d, o) {
  const cv = o.cv; if (!cv || !WV.n || !WV.h) return false;
  const t0 = performance.now(), dpr = Math.min(2, W.devicePixelRatio || 1), w = cv.clientWidth, hh = cv.clientHeight;
  if (!(w > 0) || !(hh > 0)) return false;
  if (cv !== SG.cv) { SG.cv = cv; SG.ctx = cv.getContext('2d'); SG.w = 0; }
  if (dpr !== SG.dpr || w !== SG.w || hh !== SG.h) { SG.dpr = dpr; SG.w = w; SG.h = hh; cv.width = Math.round(w * dpr); cv.height = Math.round(hh * dpr); SG.key = ''; SG.gk = ''; }
  if (!WV.col || WV.colTheme !== (document.documentElement.dataset.theme || '')) waveCols();
  const style = stageStyle(o.look), ind = !(o.k >= 0), k = ind ? 1 : o.k;
  if (!o.live) {
    let sum = 0; for (let i = 0; i < WV.n; i++) sum += WV.h[i];
    const key = [style, ind ? -1 : Math.floor(k * WV.n * 2), WV.n, sum.toFixed(4), cv.width, cv.height, WV.colTheme, o.look, o.playing, S.playing, S.paused,
      W.MO && MO.G ? MO.G.base + '/' + MO.G.front + '/' + MO.G.dim + '/' + (MO.G.lo || 0) + '/' + MO.G.x + '/' + MO.G.hl + '/' + MO.G.swell : ''].join();      // round9 PR-6：换场景的门控变了也要重画（冻结时钟 / lite 下由动效的时间轴补画）
    if (key === SG.key) return false;
    SG.key = key;
  } else SG.key = '';
  const c = SG.ctx, Wd = cv.width, H = cv.height;
  c.clearRect(0, 0, Wd, H);
  if (o.cvp) ribbonLayer(o.cvp, Wd, H, style === 'ribbon' && o.playing);   // 已播放那一层：只有丝带用（别的画法自己按 nx 切，这一层清空）
  SG.draws++;
  if (!o.playing) { SG.ms = performance.now() - t0; return true; }
  const cy = Math.round(H / 2), pad = Math.round(WAVE_PAD * dpr), nx = ind ? -1 : Math.round(k * Wd), gp = 8 * dpr;
  RB.drawn = style === 'ribbon';
  if (style === 'ribbon') ribbon(c, o.cvp ? RB.ctx : null, dpr, Wd, H, cy, ind ? Wd : nx, o.live && WV.last && !S.paused ? WV.last.beat : 0);
  else if (style === 'pbars') posterBars(c, dpr, Wd, H, cy, nx, ind);
  else {
    const G = stageGrad(c, Wd, H, cy, pad);
    if (style === 'bars') stageBars(c, dpr, Wd, H, G, cy, pad, cy - pad, ind, nx, nx - gp, nx + gp);
    else waveStyled(style, c, dpr, Wd, H, G, cy, pad, cy - pad, ind, nx, nx - gp, nx + gp, !!o.live);
  }
  SG.ms = performance.now() - t0;
  return true;
}
// 音量组件只有一份（经典功能对照表 A12 / A13）：新外观开着时整块搬进 #stage 的播放控制（p），换回经典时放回主角条原处
function volMount(p) {
  const e = build(); if (!e) return;
  const r = e.vol.root;
  if (p) { if (r.parentNode !== p) p.append(r); volRender(); }
  else if (r.parentNode !== e.inner) { e.inner.insertBefore(r, e.game.parentNode === e.inner ? e.game : null); volRender(); }   // 放回经典：小字换回「本地音乐」
}

// round9 PR-3（LANDING-PLAN §1.2「波形数据和模拟共用，只换最后一步怎么画」）：新外观下音浪数据照常用 waveSim 推，
// 柱数按 #stage 波形盒的宽度定（和经典同一个间距）；画法由各外观的 PR 挂到 STAGE.draw 上，这一版不画（灰盒）。
// 只在 full + 放歌时推（PM 裁定 7：新外观 lite / off 没有装饰帧）；暂停 / 其他档 = 平静帧 / 定格帧，只在变化时算一次。
// 柱数 / 播种 / 静止帧的柱高（暂停 = 平静帧，其余 = 定格频谱）：rAF 的 stageTick 和提交时补的静态帧（stageStill）共用这一段。
// 12-30 修：原来只有 stageTick 里做这一步，而 stageTick 只在 index.html 的 rAF / 停下补的那一帧里跑——off 档（没有 rAF）、lite 档时钟停住、
// 补的那一帧又赶在轮询的 MUSIC.onState 之前（S.playing 还是旧值）时，WV.n 一直是 0，提交里的 paint(false) 什么都画不出（画布停在 300 × 150）
function stagePrep(live) {
  const w = W.STAGE.waveWidth();
  if (!(w > 0)) return false;
  const n = Math.max(8, Math.min(WAVE_MAX, Math.floor(w / WAVE_PITCH)));
  if (n !== WV.n) { WV.n = n; WV.seed = ''; }
  waveSeed();
  if (!live && !WV.settling) for (let i = 0; i < WV.n; i++) WV.h[i] = S.paused ? waveCalm(i) : waveRest(i);
  return true;
}
function stageTick(now, a) {
  const live = !!(a && !a.once && waveLive() && lvl() === 'full');
  if (!stagePrep(live)) return;
  if (live) { WV.last = {t: now / 1000, energy: +a.energy || 0, beat: Math.max(0, Math.min(1, ((+a.pulse || .5) - .5) * 2))}; WV.en = WV.last.energy; waveSim(WV.last); }
  W.STAGE.tick(now, live);
}
// stage.js 提交 / 尺寸变了时补静态帧之前调：备好这一帧要画的数据（柱数、播种；不画、不排帧）。full + 正在放 = 柱高归 rAF 的 waveSim 管，
// 这里只备柱数 / 种子、不把活的柱高改回定格（rAF 第一帧来之前补的那一帧画的就是播种时的定格频谱）
function stageStill() { if (stageOn()) stagePrep(waveLive() && lvl() === 'full'); }

// ---------- PR B2：场景卡光斑的环境漂移（George 12-19：卡片原样，光点要动） ----------
// 分镜：有人在看卡片（指针在卡片区移动、滚轮、焦点在卡片区里按键）→ 视口里每张未在播、未停用的卡，右上角光斑（.glow）沿一条很慢的李萨如曲线漂移：
//   横向 ≤ 2 × AMB_X（14px）、纵向 ≤ 2 × AMB_Y（8px，相对 CSS 原位），周期 4 × / 5 × --d-breath（9.6s / 12s，两轴不同步 → 不像在"转圈"）；每张卡相位错开（黄金角），不会齐步走。
//   起步 / 收住各用 --d-hero 把速度从 0 推到 1、再从 1 收到 0：最后一次输入后 --idle-after（3s）整好停稳，空闲时零循环（SKILL §3.5、F.3）。
// 只写光斑自己的 CSS `translate`（单独的变换属性，和悬停 / 正在播放写的 transform 相加；任何 transition 都没列它 → 每帧写不会重起过渡）。
// 档位（SKILL §7）：只有 full 漂；lite 和 off 一样静止在原位（lite 只许 opacity / 颜色，位移不算），切到 lite / off 时清掉已写的位置。
// 不跳（CHECK-1 M1–M3）：位置不按全局时钟算绝对值，而是每张卡自己记账（按卡 id 存在 AMB.st，loadMoments 换了 DOM 也接得上）：
//   t  = 这张卡自己的漂移时间，只在它参与时走 → 滚出视口 / 被盖住时停在原处，回来从原处接着走；
//   ph = 相位，第一次见到时定，之后不变（重画不重新编号）；
//   u  = 速度权重，每次重新参与从 0 用 --d-hero 缓到 1（速度也不突变）；
//   w  = 振幅权重：开始播放 / 被停用时用 --d-hero 缓回 0（残留偏移平滑回原位，然后 t 归零）；再参与时从原位起步。
// 什么时候不跑：非 full；视口里没有卡（IntersectionObserver，滚出视口 / 被 #screens 裁掉都算）；不在配乐页、切屏转场 / 拖动中（NAV.busy、.nav-drag：
// 同一时刻只有一个主角，SKILL §3.3）、成就页 / 模态盖着（卡的祖先 inert，冻结不写）；窗口隐藏（共享时钟本身不排 rAF）；空闲（回位中的卡回完为止，≤ --d-hero）。
// 页面载入、换场景不算"在看"：卡片入场 / 接棒动画才是那一刻的主角。跑的时候挂在共享时钟上（MO.run），停的时候退订，不常驻 rAF；帧回调抛错也会退订干净、下次输入重新订阅。
const AMB = {seen: new Set(), last: -1e9, up: 0, sub: null, io: null, mo: null, wrote: 0, st: new Map(), n: 0};
const AMB_X = 7, AMB_Y = 4, AMB_PHI = 2.39996;                                   // 振幅（px）；黄金角（弧度）
const ambStage = () => (!W.NAV || (NAV.page === 'music' && !(NAV.busy && NAV.busy()))) && !(W.SW && SW.isOpen && SW.isOpen()) && !document.querySelector('#screens.nav-drag');
const ambOk = () => lvl() === 'full' && !document.hidden && AMB.seen.size > 0 && ambStage();
const ambS = c => { let s = AMB.st.get(c.id); if (!s) AMB.st.set(c.id, s = {t: 0, ph: ++AMB.n * AMB_PHI, u: 0, w: 1}); return s; };
const ambOut = c => c.classList.contains('active') || c.classList.contains('off');    // 正在播 / 停用：光斑归进度和 --beat 管，漂移回原位让开
const smooth = k => k * k * (3 - 2 * k);
function ambPut(c, s) {                  // 位置 = 振幅权重 × 李萨如（t = 0 时正好在原位）
  const g = c._glow || (c._glow = c.querySelector('.glow'));
  if (!g) return;
  const B = D.breath, k = smooth(s.w);
  const x = (Math.sin(2 * Math.PI * s.t / (4 * B) + s.ph) - Math.sin(s.ph)) * AMB_X * k, y = (Math.sin(2 * Math.PI * s.t / (5 * B) + s.ph * 1.7) - Math.sin(s.ph * 1.7)) * AMB_Y * k;
  if (Math.abs(x) < .005 && Math.abs(y) < .005) g.style.removeProperty('translate');
  else g.style.translate = x.toFixed(2) + 'px ' + y.toFixed(2) + 'px';
}
const ambBack = c => { const s = AMB.st.get(c.id); return !!s && s.t !== 0 && ambOut(c) && !c.closest('[inert]'); };    // 还有残留偏移要回位
function ambFrame(now, dt) {
  const since = now - AMB.last, look = since < D.idleAfter;
  if (!ambOk()) return false;
  AMB.up = look ? Math.min(1, AMB.up + dt / D.hero) : 0;
  const v = Math.min(AMB.up, Math.max(0, (D.idleAfter - since) / D.hero));        // 速度包络：起步 / 收住各 --d-hero
  let back = false;
  for (const c of AMB.seen) {
    if (!c.isConnected) { AMB.seen.delete(c); continue; }
    if (c.closest('[inert]')) continue;
    const s = ambS(c);
    if (ambOut(c)) {
      s.u = 0;
      if (s.t === 0) continue;
      s.w = Math.max(0, s.w - dt / D.hero);
      if (s.w === 0) { s.t = 0; s.w = 1; } else back = true;
    } else {
      s.u = Math.min(1, s.u + dt / D.hero);
      if (s.w < 1) { s.w = Math.min(1, s.w + dt / D.hero); back = true; }
      s.t += dt * v * s.u;
    }
    ambPut(c, s);
  }
  AMB.wrote++;
  return look || back;
}
function ambStep(now, dt) {             // 共享时钟的任务：返回 false 退订；抛错时 MO 也会删掉任务 → finally 里把 AMB.sub 清掉，下次输入能重新订阅
  let go = false;
  try { go = ambFrame(now, dt); } finally { if (!go) AMB.sub = null; }
  return go;
}
function ambKick() {
  if (AMB.sub || !ambOk()) return;
  if (MO.now() - AMB.last < D.idleAfter || [...AMB.seen].some(ambBack)) { AMB.up = 0; AMB.sub = MO.run(ambStep); }
}
function ambPoke(e) {
  if (lvl() !== 'full') { if (AMB.wrote) ambClear(); return; }
  if (e && e.type) {                     // 只有卡片区里的输入（且不在切屏 / 拖动中）延长"在看"的窗口；IO / 回到前台只是重新判断能不能跑
    const g = $('#groups'), t = e.type === 'keydown' ? document.activeElement : e.target;
    if (!g || !t || !t.closest || !g.contains(t) || !ambStage()) return;
    AMB.last = MO.now();
  }
  ambKick();
}
function ambClear() {                    // 换到 lite / off：静止在原位（档位切换是瞬时的）；相位保留，下次 full 从原位起步
  document.querySelectorAll('#groups .card .glow').forEach(g => g.style.removeProperty('translate'));
  for (const s of AMB.st.values()) { s.t = 0; s.u = 0; s.w = 1; }
  AMB.wrote = 0;
}
function ambWatch() {                     // loadMoments 重画卡片之后：新 DOM 先按记账写回当前位置（不跳），再重新观察
  if (!W.IntersectionObserver) return;
  if (!AMB.io) AMB.io = new IntersectionObserver(es => {
    for (const e of es) {
      if (e.isIntersecting) AMB.seen.add(e.target);
      else { AMB.seen.delete(e.target); const s = AMB.st.get(e.target.id); if (s) s.u = 0; }   // 离开视口：位置停住，回来速度从 0 缓起
    }
    ambKick();
  });
  AMB.io.disconnect(); AMB.seen.clear();
  document.querySelectorAll('#groups .card').forEach(c => {
    const s = AMB.st.get(c.id);
    if (s) { s.u = 0; if (lvl() === 'full') ambPut(c, s); }
    AMB.io.observe(c);
  });
  const g = $('#groups');
  if (g && !AMB.mo) {                     // 开始播放 / 停用（.active / .off）不是输入：有残留偏移就起一次回位（≤ --d-hero）
    AMB.mo = new MutationObserver(() => { if (lvl() === 'full' && [...AMB.seen].some(ambBack)) ambKick(); });
    AMB.mo.observe(g, {attributes: true, attributeFilter: ['class'], subtree: true});
  }
}
for (const ev of ['pointermove', 'pointerdown', 'wheel', 'keydown']) addEventListener(ev, ambPoke, {passive: true, capture: true});
document.addEventListener('visibilitychange', () => { if (!document.hidden) ambKick(); else finishJob(); });   // PM 裁定 C：藏起来时进行中的换场景直接到终态
new MutationObserver(() => { if (lvl() !== 'full') ambClear(); }).observe(document.documentElement, {attributes: true, attributeFilter: ['data-motion']});   // 换到简化 / 关闭档：光斑回原位

const css = document.createElement('style'); css.id = 'music-css';
css.textContent = `
/* R-007 B1：主角条在右栏 #rail 里（≥ 1100 竖排）/ 底栏（< 1100 横排）。出现 / 收起只做透明度：进 --d-slow，出 --d-fast（SKILL §3.2 进比出慢）。
   QA M2：右栏的空闲说明和主角条在同一个位置，两段字不能同时看得清：空闲说明 --d-exit-bar --ease-out 先退（index.html .rail-idle），
   主角条晚 --d-enter-page-delay 再进（= 退出已走完 3/4，透明度已 < .1）。frame-stepped 测试：两者透明度从不同时 > .5、和 ≤ 1.05。 */
#mstrip{--ms-c:var(--gold);position:relative;z-index:1}
#mstrip[hidden]{display:none}
.ms-in{--rail-pad-x:22px;position:relative;display:flex;flex-direction:column;padding:20px var(--rail-pad-x) 18px;opacity:0;transition:opacity var(--d-fast) var(--ease-out)}
#mstrip.on .ms-in{opacity:1;transition:opacity var(--d-slow) var(--ease-out) var(--d-enter-page-delay)}
html[data-motion=lite] .ms-in{transition:opacity var(--d-lite) var(--ease-out)}
html[data-motion=lite] #mstrip.on .ms-in{transition:opacity var(--d-lite) var(--ease-out) var(--d-enter-page-delay)}
html[data-motion=off] .ms-in,html[data-motion=off] #mstrip.on .ms-in,#mstrip.ms-snap .ms-in{transition:none}
.ms-in>*{min-width:0}
/* 右栏里的顺序（DOM 顺序给读屏：标签 → 按钮 → 歌名 …；看的顺序按 V4.1：歌名在上、控制在音浪下面） */
.ms-k{order:0}.ms-t{order:1}.ms-m{order:2}.ms-bar{order:3}.ms-btns{order:4}.ms-vol{order:5}.ms-game{order:6}.ms-q{order:7}
.ms-k{display:flex;align-items:center;gap:8px;font-size:var(--fs-sm);line-height:1.3;color:var(--muted)}
:lang(zh) .ms-k{letter-spacing:.08em}
.ms-kk{color:var(--gold);font-weight:var(--fw-medium);white-space:nowrap}
.ms-dia{width:8px;height:8px;border-radius:0;transform:rotate(45deg) scale(.86);background:var(--ms-c);flex:none}
.ms-sc{color:var(--text-2);min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-sc:not(:empty)::before{content:"·";margin-right:8px;color:var(--faint)}
.ms-t{position:relative;margin:12px 0 4px;min-width:0}
/* 歌名最多两行（line-clamp + 省略号，悬停 title 看全名；旧歌名 ghost 同样两行）：超长歌名不把播放列表挤到 168px 以下（test_long_title_clamped_two_lines_queue_keeps_room）；< 1100 底栏单行见下 */
.ms-title{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:var(--fs-4xl);font-weight:800;line-height:1.2;overflow-wrap:anywhere}
.ms-ghost{position:absolute;left:0;right:0;top:0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:var(--fs-4xl);font-weight:800;line-height:1.2;overflow-wrap:anywhere;pointer-events:none}
.ms-m{font-size:var(--fs-md);line-height:1.4;color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-m:empty{display:none}
.ms-btns{display:flex;align-items:center;gap:8px;margin-top:14px}
.ms-btns .btn{padding:7px 12px;white-space:nowrap}
.ms-pp{min-width:40px;font-size:var(--fs-sm);letter-spacing:0}
.ms-sw{flex:1}
.ms-mg{display:inline-flex;align-items:center;gap:6px;color:var(--text-2)}
.ms-mg svg{width:15px;height:15px;flex:none;fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:2.4 2}
.ms-gbtn{display:none;align-items:center;gap:6px;color:var(--text-2)}
.ms-gbtn svg{width:15px;height:15px;flex:none;fill:none;stroke:currentColor;stroke-width:1.4;stroke-linecap:round}
.ms-gbtn svg circle{fill:currentColor;stroke:none}
.ms-bar{display:flex;align-items:flex-end;gap:10px;margin-top:14px;font:var(--fs-sm)/1 var(--mono);color:var(--muted);font-variant-numeric:tabular-nums}
.ms-bar[hidden]{display:none}
/* 右栏里音浪占满整宽（V4.1：波形在上，时间在下面两端）；时间字是第二行 */
.ms-bar{flex-wrap:wrap;row-gap:6px}
.ms-pos,.ms-dur{flex:none;min-width:34px;order:1}.ms-dur{text-align:right;margin-left:auto}
.ms-seam{position:relative;flex:1 1 100%;order:0;height:60px;min-width:0}   /* DJ 音浪：镜像柱以 y = --wv-cy（30px）的缝线为中线上下长，底边 3px 卷尺刻口 */
.ms-chalk{position:absolute;left:0;right:0;top:calc(var(--wv-cy,30px) - 1px);height:2px;opacity:.22;background:var(--chalk)}   /* 粉笔引线：柱子之间露出的那道淡实线 */
/* 每小节一个刻口：在缝线下沿，像软尺的刻度，不和音浪抢 */
.ms-notch{position:absolute;left:0;right:0;bottom:0;height:3px;opacity:.85;background:repeating-linear-gradient(90deg,var(--silver-lo) 0 1px,transparent 1px var(--bar,40px))}
.ms-notch[hidden]{display:none}
.ms-done{position:absolute;left:0;top:calc(var(--wv-cy,30px) - 2px);width:100%;height:4px;transform-origin:0 50%;transform:scaleX(0);
  background:linear-gradient(var(--gwen),var(--gwen)) 0 50%/100% 2px no-repeat,var(--bg)}
.ms-wave{position:absolute;left:0;top:0;width:100%;height:100%;display:block;pointer-events:none}
.ms-needle{position:absolute;left:0;top:var(--wv-cy,30px);overflow:visible;transform:translate(calc(var(--nx,0px) - 13px),calc(-50% + var(--beat,0) * var(--stab)))}
html:not([data-motion=full]) .ms-needle{transform:translate(calc(var(--nx,0px) - 13px),-50%)}
.ms-needle .nb{fill:var(--silver);stroke:var(--silver-lo);stroke-width:.4}.ms-needle .ne{fill:var(--bg-deep)}.ms-needle .nt{fill:var(--mist)}
.ms-seam.ind .ms-done{display:none}
.ms-seam.ind .ms-needle,.ms-bar.ind .ms-pos{visibility:hidden}   /* 不知道时长（外部播放器）：没有位置可指，针和 0:00 都不画 */
/* ---- 配乐音量（DESIGN-V4 §4）：喇叭 · 轨道 · 数值。填充和圆点只由 --v 推出：填充 scaleX(--v)，圆点所在层（和轨道等宽）translateX(--v × 100%)，
   圆点中心在这一层的左边线上 → 填充终点 = 圆点中心（像素实测见 tests/ui/test_shell_b1.py::test_volume_fill_ends_at_thumb_center_pixels）。只动 transform。 ---- */
.ms-vol{--v:.8;display:flex;align-items:center;gap:10px;margin-top:12px;color:var(--muted)}
.ms-mute{flex:none;width:28px;height:28px;display:grid;place-items:center;border-radius:var(--r-sm);color:var(--text-2);transition:color var(--d-fast) var(--ease-out)}
.ms-mute:hover{color:var(--text)}
.ms-mute:focus-visible,.ms-vtr:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:2px}
.ms-mute svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.4;stroke-linecap:round;stroke-linejoin:round}
.ms-mute .mx{display:none}
.ms-vol.muted .ms-mute .wv{display:none}.ms-vol.muted .ms-mute .mx{display:inline}
.ms-vpop{flex:1;min-width:0;display:flex;align-items:center;gap:10px}
.ms-vcap{flex:none;display:grid;font-size:var(--fs-xs);color:var(--muted);white-space:nowrap}
.ms-vcap>span{grid-area:1/1}.ms-vcap:not(.ext)>span+span,.ms-vcap.ext>span:first-child{visibility:hidden}
.ms-vpop .ms-vtr{flex:1;min-width:0}
.ms-vtr{position:relative;height:20px;cursor:pointer;touch-action:none;outline:none}
.ms-vln,.ms-vfl{position:absolute;left:0;right:0;top:9px;height:2px;border-radius:var(--r-pill)}
.ms-vln{background:var(--line-strong)}
.ms-vfl{background:var(--text-2);transform-origin:0 50%;transform:scaleX(var(--v));transition:background-color var(--d-fast) var(--ease-out)}
.ms-vthw{position:absolute;left:0;top:0;width:100%;height:100%;transform:translateX(calc(var(--v) * 100%));pointer-events:none}
.ms-vth{position:absolute;left:-6px;top:4px;width:12px;height:12px;border-radius:var(--r-pill);background:var(--text);transform:scale(.75);
  transition:transform var(--d-instant) var(--ease-out),background-color var(--d-fast) var(--ease-out)}
.ms-vtip{position:absolute;left:0;bottom:20px;padding:3px 6px;border-radius:var(--r-sm);background:var(--text);color:var(--bg);font-size:var(--fs-xs);font-weight:var(--fw-medium);
  font-variant-numeric:tabular-nums;white-space:nowrap;transform:translateX(-50%);opacity:0;pointer-events:none;transition:opacity var(--d-fast) var(--ease-out)}
.ms-vtr:hover .ms-vth,.ms-vol.drag .ms-vth,.ms-vtr:focus-visible .ms-vth{transform:none}
.ms-vtr:hover .ms-vfl,.ms-vol.drag .ms-vfl{background:var(--gwen)}
.ms-vol.drag .ms-vtip,.ms-vtr:focus-visible .ms-vtip{opacity:1}
.ms-vol.muted .ms-vfl,.ms-vol.muted .ms-vth{background:var(--faint)}
.ms-vpct{flex:none;min-width:30px;text-align:right;font-size:var(--fs-sm);font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--muted)}
/* ---- 本局时间轴（竖排；V4.1：节点之间用缝线连起来，当前节点实心） ---- */
.ms-game{display:flex;flex-direction:column;gap:10px;margin:18px calc(-1 * var(--rail-pad-x)) 0;padding:14px var(--rail-pad-x) 0;border-top:1px solid var(--line);font-size:var(--fs-sm);color:var(--muted);min-width:0}
.ms-game[hidden]{display:none}
.ms-gk{flex:none;color:var(--text-2);font-weight:var(--fw-medium)}
:lang(zh) .ms-gk{letter-spacing:.14em}
.ms-segs{display:flex;flex-direction:column;min-width:0;padding-left:16px}
.ms-seg{position:relative;display:flex;align-items:baseline;gap:12px;padding:4px 0;min-width:0}
.ms-seg::before{content:"";position:absolute;left:-16px;top:10px;width:7px;height:7px;box-shadow:var(--ring-2);background:var(--bg)}
.ms-seg:last-child::before{background:var(--ms-c);box-shadow:none}
.ms-seg b{font-weight:var(--fw-medium);color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.ms-seg:last-child b{color:var(--text)}
.ms-seg .ms-tt{flex:none;width:40px;font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--muted)}   /* qa-1 #9：--faint 只有 2.6–3.0:1，可读文字一律 --muted */
.ms-seg:not(.ms-first)::after{content:"";position:absolute;left:-13px;top:-9px;height:19px;border-left:1px dashed var(--silver-lo);opacity:.8}
.ms-seg[hidden]{display:none}
/* R-007 PR C：当前节点的呼吸圈（music.js breathe 只写 transform / opacity；静止时透明） */
.ms-br{position:absolute;left:-16px;top:10px;width:7px;height:7px;outline:1px solid var(--ms-c,var(--gwen));outline-offset:2px;opacity:0;pointer-events:none;transform-origin:50% 50%;
  transition:none!important}   /* 每帧直接写：lite 的全局 opacity 过渡不许在这里每帧重起一个 */
.ms-seg:not(:last-child) .ms-br{display:none}
.ms-fold{flex:none;color:var(--muted);padding:0 0 4px}
/* 2.4.1 播放列表：右栏剩下的高度给它（#mstrip / .ms-in 撑满右栏），自己滚动；行 = 序号 · 歌名 / 歌手 · 时长 */
@media (min-width:1100px){
  #rail.playing #mstrip{flex:1 1 auto;min-height:0;display:flex;flex-direction:column}
  #rail.playing #mstrip .ms-clip{flex:1 1 auto;min-height:0;display:flex;flex-direction:column}
  #rail.playing .ms-in{flex:1 1 auto;min-height:0}
  #rail.playing .ms-in>:not(.ms-q){flex-shrink:0}   /* 只有播放列表让出高度；矮窗口里其余内容不被压扁（右栏自己滚） */
}
.ms-q{--q-hover:var(--surface-2);--q-on:var(--ms-c,var(--gwen));display:flex;flex-direction:column;flex:1 1 auto;min-height:168px;margin:18px calc(-1 * var(--rail-pad-x)) 0;padding:14px 0 0;border-top:1px solid var(--line);font-size:var(--fs-sm);color:var(--muted)}
.ms-q[hidden]{display:none}
.ms-qh{display:flex;align-items:baseline;gap:8px;padding:0 var(--rail-pad-x) 8px;min-width:0}
.ms-qk{flex:none;color:var(--text-2);font-weight:var(--fw-medium)}
:lang(zh) .ms-qk{letter-spacing:.14em}
.ms-qn{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--muted)}
.ms-qn:not(:empty)::before{content:"·";margin-right:8px;color:var(--faint)}
.ms-qc{flex:none;margin-left:auto;font-variant-numeric:tabular-nums}
.ms-ql{flex:1 1 auto;min-height:0;overflow-y:auto;margin:0;padding:0 10px 8px;list-style:none;scrollbar-width:thin}
.ms-ql.more{-webkit-mask-image:linear-gradient(to bottom,black calc(100% - 24px),transparent);mask-image:linear-gradient(to bottom,black calc(100% - 24px),transparent)}
.ms-qr{position:relative;display:grid;grid-template-columns:28px minmax(0,1fr) auto;align-items:center;column-gap:10px;width:100%;padding:7px 12px;border-radius:var(--r-sm);
  text-align:left;color:var(--text-2);transition:background-color var(--d-fast) var(--ease-out),color var(--d-fast) var(--ease-out)}
.ms-qr:hover{background:var(--q-hover);color:var(--text)}   /* 比右栏底（--surface-1）抬一级；蓝白右栏本身是 --surface-2，hover 再抬到 --surface-3 */
:where(html[data-theme="blue-white"]) .ms-q{--q-hover:var(--surface-3);--q-on:color-mix(in srgb,var(--ms-c,var(--gwen)) 45%,var(--text))}   /* 浅底：场景色本身太浅（大厅金对浅底约 1.5:1），往深字色压，针脚 / 音柱过 3:1 */
.ms-qr:focus-visible{outline:2px solid var(--gwen-hi);outline-offset:-2px}
.ms-qi{position:relative;display:grid;place-items:center;height:16px}
.ms-qnum{font-family:var(--mono);font-size:var(--fs-xs);font-variant-numeric:tabular-nums;color:var(--muted)}
.ms-qt{display:flex;flex-direction:column;min-width:0}
/* 歌名 / 歌手各一行：行框高 = 字号 token × 1.5（中日韩回退字体的 ascent + descent ≈ 1.45em，放得下 gjpy 的下伸部）；height 与 line-height 同值，
   行高固定、换字体也不变（行必须等高），字形按行框居中、不会被 overflow 裁掉下伸部 */
.ms-qt{--q-lh-t:calc(var(--fs-md) * 1.5);--q-lh-a:calc(var(--fs-xs) * 1.5)}
.ms-qt b{display:block;height:var(--q-lh-t);line-height:var(--q-lh-t);font-weight:var(--fw-medium);font-size:var(--fs-md);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-qa{display:block;height:var(--q-lh-a);line-height:var(--q-lh-a);font-size:var(--fs-xs);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}   /* 固定高：中日韩回退字体行高不同，行不能忽高忽低 */
.ms-qa:empty{visibility:hidden}   /* 没有歌手：占着这一行的高度（行仍等高），只是不画 */
.ms-qd{font-family:var(--mono);font-size:var(--fs-xs);font-variant-numeric:tabular-nums;color:var(--muted)}
/* 正在放：场景色 --q-on 薄纱 + 左边一道针脚；序号换成三根静止的小音柱（不跟 --beat：每帧写会让整张列表重算样式，WS2），暂停时压平 */
.ms-qr.on{color:var(--text);background:color-mix(in srgb,var(--q-on) 12%,transparent)}
.ms-qr.on::before{content:"";position:absolute;left:0;top:7px;bottom:7px;width:2px;background:var(--q-on)}
.ms-qr.off{opacity:.4;cursor:not-allowed}
.ms-qr.off:hover{background:none;color:var(--text-2)}
.ms-qr.on .ms-qnum{visibility:hidden}
.ms-qeq{position:absolute;inset:0;display:none;align-items:flex-end;justify-content:center;gap:2px;padding-bottom:2px}
.ms-qr.on .ms-qeq{display:flex}
.ms-qeq i{width:3px;height:100%;background:var(--q-on);transform-origin:50% 100%;transform:scaleY(.45)}
.ms-qeq i:nth-child(2){transform:scaleY(.85)}.ms-qeq i:nth-child(3){transform:scaleY(.6)}
#mstrip[data-state=pause] .ms-qeq i{transform:scaleY(.2)}
.ms-qr.busy{opacity:.7}
.ms-qnote{margin:0;padding:0 var(--rail-pad-x) 8px}
.ms-qnote[hidden]{display:none}
#mstrip[data-state=pause] .ms-title{color:var(--text-2)}
/* ---- < 1100：底栏（V4.1 §6）。一行：标签 / 歌名（22px 单行）/ 元信息 · 按钮 · 音量图标；音浪隐藏；本局进「本局」按钮弹层 ---- */
@media (max-width:1099.98px){
  .ms-q{display:none!important}   /* 2.4.1 播放列表只在右栏（底栏一行放不下） */
  .ms-in{display:grid;grid-template-columns:minmax(0,1fr) auto auto;grid-template-areas:"k b v" "t b v" "m b v";column-gap:16px;row-gap:2px;align-items:center;padding:10px 20px 20px}   /* 下边多留 10px：页脚上缘的蕾丝花边挂进来 10px */
  .ms-k{grid-area:k}.ms-t{grid-area:t;margin:0}.ms-m{grid-area:m;font-size:var(--fs-sm)}
  .ms-btns{grid-area:b;margin:0}.ms-vol{grid-area:v;margin:0}
  .ms-title,.ms-ghost{font-size:var(--fs-3xl);-webkit-line-clamp:1;white-space:nowrap;text-overflow:ellipsis;display:block}
  .ms-bar{display:none}
  /* 管理场景收成图标（QA L3）：名字仍是 aria-label；悬停 / 键盘聚焦时在上方显示同一句名字（不只靠 title） */
  .ms-mg{position:relative}
  .ms-mg span{position:absolute;left:50%;bottom:calc(100% + 8px);padding:3px 8px;border-radius:var(--r-sm);background:var(--text);color:var(--bg);
    font-size:var(--fs-xs);font-weight:var(--fw-medium);white-space:nowrap;transform:translateX(-50%);opacity:0;pointer-events:none;transition:opacity var(--d-fast) var(--ease-out)}
  .ms-mg:is(:hover,:focus-visible) span{opacity:1}
  #mstrip.has-game .ms-gbtn{display:inline-flex}
  .ms-vpct{display:none}
  /* 音量收成喇叭：悬停 / 聚焦 / 拖动时在上方弹出横向轨道 */
  .ms-vol{position:static}
  .ms-vpop .ms-vtr{flex:none}
  .ms-vpop{position:absolute;right:12px;bottom:calc(100% + 8px);width:180px;flex:none;flex-direction:column;align-items:stretch;gap:4px;padding:10px 14px;border-radius:var(--r-md);background:var(--surface-3);box-shadow:var(--ring-2),var(--sh-2);
    opacity:0;visibility:hidden;transform:translateY(4px);transition:opacity var(--d-fast) var(--ease-out),transform var(--d-fast) var(--ease-out),visibility 0s linear var(--d-fast)}
  /* 看不见的桥（QA M1）：只在弹层开着时有，指针从喇叭（斜着）移到弹层的路上不算离开；不盖「本局」/ 管理场景：
     ① 弹层正下方一条，高 = 8px 间隙 + 底栏上内边距 10px，到底栏内容区上沿为止（按钮都在内容区里）；
     ② 喇叭正上方一列，向左只多出列间距 16px（「本局」按钮在那一列的左边） */
  .ms-vpop::after{content:"";position:absolute;left:0;right:0;top:100%;height:18px;display:none}
  .ms-mute{position:relative}
  .ms-mute::before{content:"";position:absolute;left:-16px;right:-8px;bottom:100%;height:48px;display:none}
  .ms-vol:hover:not(.vclosed) .ms-mute::before,.ms-vol:hover:not(.vclosed) .ms-vpop::after,.ms-vol.drag .ms-mute::before,.ms-vol.drag .ms-vpop::after{display:block}
  .ms-vol:is(:hover,:focus-within,.vhold):not(.vclosed) .ms-vpop,.ms-vol.drag .ms-vpop{opacity:1;visibility:visible;transform:none;transition:opacity var(--d-fast) var(--ease-out),transform var(--d-fast) var(--ease-out)}
  /* 本局弹层：按钮上方，右对齐 */
  .ms-game{position:absolute;right:20px;bottom:calc(100% + 8px);width:min(340px,calc(100vw - 40px));max-height:min(420px,60vh);overflow:auto;margin:0;padding:14px 16px;
    border:0;border-radius:var(--r-md);background:var(--surface-3);box-shadow:var(--ring-2),var(--sh-2);opacity:0;visibility:hidden;transform:translateY(4px);
    transition:opacity var(--d-fast) var(--ease-out),transform var(--d-fast) var(--ease-out),visibility 0s linear var(--d-fast)}
  #mstrip.gopen .ms-game{opacity:1;visibility:visible;transform:none;transition:opacity var(--d-fast) var(--ease-out),transform var(--d-fast) var(--ease-out)}
  #mstrip.gopen .ms-gbtn{color:var(--text);background:var(--line)}
}
.ms-link{pointer-events:none}
/* 卡片光点（George 2026-12-16：卡片外观不改，光点要动）。光斑 = .glow，菱形光点 = .name i（+ 晕 ::after），十字绣 = .xst。
   只动 transform / opacity；正在播放 = 进度 + --beat 驱动（transition:none，--beat 每帧变）；其他卡只在悬停时过渡一次。空闲零循环。 */
.card .name i{position:relative}
.card .name i::after{content:"";position:absolute;inset:-7px;border-radius:50%;pointer-events:none;opacity:0;
  background:radial-gradient(circle,color-mix(in srgb,var(--c) 60%,transparent) 0,transparent 70%)}
/* PM 裁定 B：离开 .active（换场景时的旧卡）/ 悬停移开 = 退出方向，--d-exit-bar 先退；悬停进入仍是 --d-slow */
html[data-motion=full] .card .glow{transition:transform var(--d-exit-bar) var(--ease-exit),opacity var(--d-exit-bar) var(--ease-exit)}
html[data-motion=full] .card .name i{transition:transform var(--d-fast) var(--ease-out)}
.card .name i::after{transition:opacity var(--d-fast) var(--ease-out)}
html[data-motion=off] .card .name i::after{transition:none}
@media (hover:hover) and (pointer:fine){
  html[data-motion=full] .card:not(.active):not(.off):hover .glow{transform:translate(-14px,10px) scale(1.12);transition:transform var(--d-slow) var(--ease-out),opacity var(--d-slow) var(--ease-out)}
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
document.addEventListener('i18n:applied', () => { WV.col = null; if (el) { el.segs.textContent = ''; render(); } stageCommit(); });   // 换语言 / 主题后重读针脚颜色
document.addEventListener('nav:change', () => { finishJob(); gameOpen(false); });
// 主角条里最后一个有焦点的控件（QA M5 用）：焦点移到别处 / 在别处按下指针就清掉
document.addEventListener('focusin', e => { if (el) S.lastFocus = el.root.contains(e.target) ? e.target : null; });
document.addEventListener('pointerdown', e => { if (el && !el.root.contains(e.target)) S.lastFocus = null; }, true);
// review nit 2：断点用 matchMedia 的 change，不在每个 resize 事件里重排本局时间轴
TALL.addEventListener('change', () => fitSegs());
// PM 裁定 4（B2 QA L6）：拖窗口跨过 1100 时右栏 ⇄ 底栏是瞬时换布局，不做过渡——原来弹层 / 右栏文字的 opacity、transform、visibility 过渡会在
// 新位置上跑 6 帧左右（画面中间一层半透明残影）。跨断点的那一刻：<html>.bp-snap 让右栏里的过渡不起（index.html），已经起了的直接到终态，两帧后撤掉。
// resize 里先查一次（别的 resize 监听可能已经强制算过样式），matchMedia 的 change 再兜一次
let bpWas = NARROW.matches, bpT = 0;
function bpSnap() {
  if (NARROW.matches === bpWas) return;
  bpWas = NARROW.matches;
  const H = document.documentElement, rail = $('#rail');
  H.classList.add('bp-snap');
  if (rail) for (const a of document.getAnimations()) { const tg = a.effect && a.effect.target; if (a.transitionProperty && tg && rail.contains(tg)) try { a.finish(); } catch (_) {} }
  cancelAnimationFrame(bpT);
  bpT = requestAnimationFrame(() => { bpT = requestAnimationFrame(() => { bpT = 0; H.classList.remove('bp-snap'); }); });
}
addEventListener('resize', bpSnap);
NARROW.addEventListener('change', () => {
  bpSnap();
  if (!el) return;
  // 控件变 display:none 时浏览器可能已经把焦点挪回 <body>：那就看主角条里最后一个有焦点的控件（S.lastFocus）
  const act = document.activeElement, a = el.root.contains(act) ? act : (!act || act === document.body) ? S.lastFocus : null;
  if (!NARROW.matches) gameOpen(false);
  el.vol.root.classList.remove('vclosed');
  // QA M5：焦点所在的控件这一侧不显示了（变宽：「本局」按钮隐藏，时间轴回到右栏里）→ 交给同一样东西看得见的那一份，不掉回 <body>
  if (a && el.root.contains(a) && !el.root.hidden && !a.getClientRects().length) {
    const to = a === el.gb || el.game.contains(a) ? el.game : el.vol.root.contains(a) ? el.vol.trk : el.pp;
    if (to === el.game) to.tabIndex = -1;
    if (to.getClientRects().length) to.focus({preventScroll: true}); else el.pp.focus({preventScroll: true});
  }
});
build(); render();

W.MUSIC = {onState, onCards, tick, _AMB: AMB, _linkRoute: linkRoute, ambPoke, beatEls: () => (el && S.playing ? [el.nd] : []).concat(W.STAGE && STAGE.beatEls ? STAGE.beatEls() : []), gsKey, gsLabel, GS, _S: S, _WV: WV,
  volSync: v => volSet(v, 'settings', CH.int), volValue: () => (volFromSet(), cur(CH.int)), volFlush, volTake, volMute, _V: V, gameOpen, pauseNow, resumeNow,
  wavePreview, WAVE_STYLES,
  // round9 PR-3：新骨架（stage.js）读的共用数据。curPos = 现在的播放位置（秒，full 档在两次轮询之间插值）；queue = 这个场景的播放列表（只读）
  curPos: (now = performance.now()) => curPos(now), queue: () => ({list: Q.list, cur: Q.busy || Q.cur, loop: Q.loop, label: Q.label, remote: Q.remote}),
  queueNext, waveData: () => ({n: WV.n, h: WV.h}), ribbonSnap, waveWake, waveId: () => (S.track || '') + '|' + (S.playing || ''),
  waveReseed: () => { if (!WV.n || !WV.u) return; const k = WV.seed; waveSeed(); if (WV.seed !== k && S.paused) for (let i = 0; i < WV.n; i++) WV.h[i] = waveCalm(i); },
  // round9 PR-4：#st-cv 的画法（silk.js 挂到 STAGE.looks.silk.draw）、音量搬家、画法解析（测试用）
  stageDraw, stageStill, volMount, stageStyle, _SG: SG, stageLive: () => waveLive() && lvl() === 'full',
  // round9 PR-5：「播放列表」「本局」弹层（stage.js popOpen）借用经典的那两份：popNode 交出节点（先按现在的状态画好），popHome 放回主角条原处
  hasGame: () => !!el && S.segs.length > 0 && (S.game || !!S.playing),   // 和 renderSegs 同一个条件（经典没在放时不重画，el.game.hidden 可能是旧值）
  popNode: k => { if (!el) return null; if (k === 'q') { queueRender(); return el.qu.root.hidden ? null : el.qu.root; } if (k === 'g') { renderSegs(); el.game.hidden = !(S.segs.length > 0 && (S.game || !!S.playing)); return el.game.hidden ? null : el.game; } return null; },
  popHome: k => { if (!el) return; if (k === 'q' && el.qu.root.parentNode !== el.inner) el.inner.append(el.qu.root);
    if (k === 'g' && el.game.parentNode !== el.inner) el.inner.insertBefore(el.game, el.qu.root.parentNode === el.inner ? el.qu.root : null); },
  waveRestyle: () => { WV.stillKey = ''; if (WV.last && waveLive()) waveDraw(WV.last); else waveStill(true); }};
}
