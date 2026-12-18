// 2.2 UI 刷新 A（DESIGN §1，George 2026-12-16 裁定）：配乐屏的"活力"。
//   1. 主角条「正在缝」（#mstrip，#groups 里第一个孩子，够高时 sticky）：歌名、场景、BPM、游戏声；缝线进度（已缝 = --gwen 实线 scaleX，
//      未缝 = 粉笔点线，每小节一个粉笔刻口），针 = 进度，每拍下扎 --stab（同一个 --beat，挂进 index.html 的 beatEls，不另开时钟）；
//      "本局"配乐线（只存在内存里，下一局开始清空）。
//   2. 换场景的接棒（分镜 §1.4 A）：旧歌名剪下（--d-cut --ease-exit）→ 线从旧卡飞到新卡（--d-handoff --ease-sew，针领路）→ 新歌名从左缝入
//      （--d-enter --ease-emph）→ 新卡缝一圈（#3）。250ms 内又换 = 上一次直接跳终态，只播最后一次。
//   3. 场景卡保持原样（George：不改卡片外观、保留试听按钮），只让卡上的光点动起来：正在播放的卡 —— 右上角光斑沿卡顶随播放进度漂移、
//      随 --beat 轻微放大（≤ 4%）、菱形光点和两枚十字绣随拍亮一下；其他卡只在悬停时轻轻回应（过渡，不循环）。
//   4. 缝线上的 DJ 音浪（George 2026-12-17："随着音乐起伏剧烈、颜色不一样的 dj 式音浪"）：#ms-wave 一张 canvas，缝线高 60px，
//      ≤ 104 根镜像频谱柱以缝线为中线上下长（左低频踩拍猛砸、中军鼓、右高频快抖，一条跟拍游走的包络；快起快落、无峰值帽），
//      横向色带 金→热粉→紫→格温蓝→青（token 提饱和）+ 柱尖提亮 + 场景色轻染；已缝全彩、未缝去饱和 40%。只在 index.html 那一个 rAF 的 MUSIC.tick 里画（full + 放歌）；暂停 / lite / off = 一张定格频谱，变化时补画一次。
//   5. 没在放歌就整条收起（George 2026-12-17："没进大厅或者主动试听就隐藏"）：grid-template-rows 1fr ↔ 0fr，进 --d-slow、出 --d-base；
//      收完 hidden + inert + aria-hidden，不占位、不可聚焦。首次加载没在放 = 直接隐藏，不播动画。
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
           seamW: 0, nx: NaN, k: NaN, glow: NaN, job: null, built: false, vis: false, visSeq: 0};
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
  btns.append(pp, sw, mg);
  const bar = h('div', 'ms-bar'), p0 = h('span', 'ms-pos'), p1 = h('span', 'ms-dur');
  const seam = h('div', 'ms-seam'), chalk = h('i', 'ms-chalk'), notch = h('i', 'ms-notch'), done = h('i', 'ms-done');
  const nd = sv('svg', {class: 'ms-needle', viewBox: '0 -2 11.2 4', width: 14, height: 5, 'aria-hidden': 'true'});
  sv('path', {d: 'M1.7 -1.9 7.2 -1.25 11 0 7.2 1.25 1.7 1.9Q0 1.9 0 0Q0 -1.9 1.7 -1.9Z', class: 'nb'}, nd);
  sv('ellipse', {cx: 3.3, cy: 0, rx: 1.8, ry: 1.25, class: 'ne'}, nd); sv('circle', {cx: 10.1, cy: 0, r: .95, class: 'nt'}, nd);
  const wave = h('canvas', 'ms-wave'); wave.id = 'ms-wave'; wave.setAttribute('aria-hidden', 'true');
  seam.append(chalk, notch, done, wave, nd);
  bar.append(p0, seam, p1);
  seam.setAttribute('role', 'progressbar'); seam.setAttribute('aria-valuemin', '0');
  const game = h('div', 'ms-game'), gk = h('span', 'ms-gk'), segs = h('div', 'ms-segs'); game.append(gk, segs);
  inner.append(k, btns, tl, meta, bar, game);
  box.prepend(root);
  el = {root, inner, k, kk, sc, title, tl, meta, pp, sw, mg, bar, p0, p1, seam, notch, done, nd, wave, wx: wave.getContext('2d'), game, gk, segs};
  if (W.ResizeObserver) new ResizeObserver(() => { S.seamW = seam.clientWidth; S.nx = NaN; layoutNotches(); paintProgress(); fitSegs(); waveFit(); waveStill(true); }).observe(seam);
  S.built = true;
  return el;
}

function render() {
  const e = build(); if (!e) return;
  const st = !S.playing ? 'idle' : S.paused ? 'pause' : S.waiting ? 'wait' : 'play';
  e.root.dataset.state = st;
  setVis(!!S.playing);
  if (!S.playing) return;            // 收起中：保留最后一首的样子淡出（不清空、不跳版）
  e.root.setAttribute('aria-label', tr('now_sewing'));
  e.mg.lastChild.textContent = tr('manage_scenes'); e.mg.setAttribute('aria-label', tr('manage_scenes')); e.mg.title = tr('manage_tip');
  e.gk.textContent = tr('this_game');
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
  renderSegs();
  layoutNotches(); paintProgress(true);
  if (!waveLive()) waveStill(); else if (!WV.last) waveStill(true);     // 在放但 rAF 还没来（别的屏 / 模态框挡着）：先垫一帧静态，不留空白缝线
}
// 显示 / 收起（SKILL §3.2 进比出慢）：full = 行高 0fr ↔ 1fr + 外边距（--d-slow 进 / --d-base 出，--ease-out）+ 内容淡入淡出；
// lite = 只有透明度（--d-lite），版面瞬时；off = 瞬时。收起一开始就 inert + aria-hidden，收完 hidden（不占位）。中途反向 = CSS 过渡从当前值折返。
function setVis(on) {
  const r = el.root;
  if (on === S.vis) return;
  S.vis = on; const seq = ++S.visSeq, L = lvl();
  if (on) {
    r.inert = false; r.removeAttribute('aria-hidden');
    if (r.hidden) { r.hidden = false; if (S.seen && L !== 'off') void r.offsetHeight; }     // 从 display:none 出来：先按收起态排一次版，过渡才有起点
    if (!S.seen || L === 'off') { r.classList.add('ms-snap'); r.classList.add('on'); void r.offsetHeight; r.classList.remove('ms-snap'); }
    else {
      r.classList.add('on');
      if (L === 'full') {           // 次要动作（晚 --d-anticip）：歌名从左缝入，和换场景接棒的缝入同一个隐喻
        finishJob();
        S.job = {anims: [el.title.animate([{clipPath: 'inset(0 100% 0 0)'}, {clipPath: 'inset(0 0 0 0)'}], {duration: D.enter, delay: D.anticip, easing: EC.emph, fill: 'backwards'})], nodes: [], dead: false};
      }
    }
    S.seamW = el.seam.clientWidth; S.nx = NaN; waveFit();
  } else {
    const hadFocus = r.contains(document.activeElement);
    r.inert = true; r.setAttribute('aria-hidden', 'true');
    if (hadFocus) {                 // 焦点在主角条里（如刚按了暂停）：别掉回 <body>，交给第一张场景卡（没有就是 #groups）
      const g = $('#groups'), c = g && g.querySelector('.card button:not([disabled])');
      const to = c || g; if (to) { if (!c && !to.hasAttribute('tabindex')) to.setAttribute('tabindex', '-1'); to.focus({preventScroll: true}); }
    }
    finishJob();
    const done = () => { if (seq === S.visSeq) { r.hidden = true; } };
    if (L === 'off' || !S.seen) { r.classList.add('ms-snap'); r.classList.remove('on'); void r.offsetHeight; r.classList.remove('ms-snap'); done(); }
    else { r.classList.remove('on'); MO.wait(L === 'full' ? D.base : D.lite).then(done); }
  }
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
  h: null, seed: '', col: null, gk: '', g: null, t: NaN, bPrev: 0, beats: 0, bAt: NaN, bPer: .5, kick: 0, snare: 0, kAmp: 1, draws: 0};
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
    teal: g('--cat-games', '#7FD1C7'), mist: g('--mist', '#EEF3FF'), chalk: g('--chalk', '#9AA6CC'), bg: g('--bg-deep', '#070B1C')};
  // 色带：0 金（超低频）→ .2 热粉 → .45 紫（--lavender 往紫拧 8°）→ .7 格温蓝 → 1 青
  C.band = [[0, vivid(C.gold, .9, .6)], [.2, vivid(C.pink, .92, .64)], [.45, vivid(C.lav, .78, .68, 8)], [.7, vivid(C.gwen, .88, .64)], [1, vivid(C.teal, .7, .58)]];
  C.bandMuted = [[0, muted(C.gold)], [.2, muted(C.pink)], [.45, muted(C.lav)], [.7, muted(C.gwen)], [1, muted(C.teal)]];
  WV.col = C; WV.gk = '';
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
  const key = (S.track || '') + '|' + (S.playing || '') + '|' + WV.n;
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
const waveLive = () => !!S.playing && !S.paused && lvl() === 'full';
const sstep = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
function waveRest(i) {             // 静止帧（暂停 / lite / off）：一张定格的频谱，20–60%（看得出是频谱、又明显比放歌时安静），低频鼓包 + 中频鼓包 + 逐柱长短
  const u = WV.u[i];
  return WV.base[i] * (.2 + .24 * Math.exp(-(((u - .1) / .18) ** 2)) + .14 * Math.exp(-(((u - .52) / .14) ** 2)) + .16 * WV.hv[i] * (.4 + .6 * u));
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
  return (WV.g = {vivid: band(C.band), muted: band(C.bandMuted), tip, sc});
}
// a = null → 静止帧（暂停 / lite / off）；否则 {t 秒, energy 0–1, beat 0–1}
function waveDraw(a) {
  if (!el || !WV.n || el.root.hidden) return;
  if (!WV.col) waveCols();
  waveSeed();
  if (a) waveSim(a); else for (let i = 0; i < WV.n; i++) WV.h[i] = waveRest(i);
  WV.draws++;
  const c = el.wx, d = WV.dpr, Wd = el.wave.width, H = el.wave.height, G = waveGrad();
  const cy = Math.round(waveCy() * d), pad = Math.round(WAVE_PAD * d), span = cy - pad, dn = H - pad - cy;
  const bw = WV.bw, r = Math.min(bw >> 1, Math.round(1.5 * d)), minH = Math.max(1, Math.round(1.5 * d));
  const ind = !(S.dur > 0), nx = ind ? -1 : Math.round((S.k || 0) * WV.w * d);
  const g0 = nx - WAVE_GAP_L * d, g1 = nx + WAVE_GAP_R * d, live = !!a;
  c.clearRect(0, 0, Wd, H);
  const done = new Path2D(), todo = new Path2D();
  for (let i = 0; i < WV.n; i++) {
    const x = WV.x[i];
    if (!ind && x + bw >= g0 && x <= g1) continue;           // 针身两侧留空，针始终看得清
    const v = Math.min(1, WV.h[i]), up = Math.max(minH, Math.round(v * span)), lo = Math.max(minH, Math.round(v * dn));
    const p = ind || x < nx ? done : todo;
    if (p.roundRect) p.roundRect(x, cy - up, bw, up + lo, r); else p.rect(x, cy - up, bw, up + lo);
  }
  c.globalAlpha = 1; c.fillStyle = G.vivid; c.fill(done);
  c.globalAlpha = .42; c.fillStyle = G.muted; c.fill(todo);
  c.globalCompositeOperation = 'source-atop';                // 只改已画的柱：场景色轻染 + 柱尖提亮
  c.globalAlpha = .1; c.fillStyle = G.sc; c.fillRect(0, 0, Wd, H);
  c.globalAlpha = 1; c.fillStyle = G.tip; c.fillRect(0, 0, Wd, H);
  c.globalCompositeOperation = 'source-over';
  if (!ind && nx > 0) {                                      // 播放头：一条 1 设备 px 的雾白竖线，针上下各留一截
    c.globalAlpha = live ? .7 : .45; c.fillStyle = WV.col.mist;
    const lw = Math.max(1, Math.round(d)), gapN = Math.round(7 * d);
    c.fillRect(nx, pad, lw, Math.max(0, cy - gapN - pad));
    c.fillRect(nx, cy + gapN, lw, Math.max(0, H - pad - cy - gapN));
    c.globalAlpha = 1;
  }
}
function waveStill(force) {        // 不在动的时候：状态 / 尺寸 / 分界变了才补画一次静态
  if (!el || !S.playing) return;
  if (!waveFit()) return;
  if (waveLive() && !force) return;
  if (waveLive() && WV.last) { waveDraw(WV.last); return; }        // 在放：重设尺寸后按最后一帧补上，等下一次 tick
  const key = [S.k, WV.n, S.dur > 0, WV.seed, WV.dpr, S.playing].join();
  if (!force && key === WV.stillKey) return;
  WV.stillKey = key; WV.last = null; waveDraw(null);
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
        MO.wait(D.fast).then(() => g.remove());
        return false;
      }
    });
  } else if (b && typeof W.stitch === 'function') MO.wait(D.anticip + D.handoff).then(() => { if (!j.dead) W.stitch(b); });
  // 收尾：全部走完后把剪下的旧歌名节点清掉、任务置空（不留看不见的 .ms-ghost）
  MO.wait(Math.max(D.cut + D.enter, D.anticip + D.handoff + D.fast)).then(() => { if (S.job === j) finishJob(); });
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
  if (changed && S.playing && prev && S.built && S.seen) handoff(prev, S.playing);        // 从收起态出来不接棒：整条展开本身就是进场
  S.seen = true;
}
// 卡片重画之后（loadMoments）：光斑位置补一次
function onCards() { S.glow = NaN; if (S.playing) paintProgress(true); else render(); }
// index.html 唯一的 rAF：full + 放歌时每帧调；停下 / 暂停 / 换档时 once = true 调一次（补画静态）。不另开时钟。
function tick(now, a) {
  if (!S.playing || !el) return;
  if (!S.paused) paintProgress(false, now);
  if (!waveFit()) return;
  if (a && !a.once && waveLive()) {
    WV.last = {t: now / 1000, energy: +a.energy || 0, beat: Math.max(0, Math.min(1, ((+a.pulse || .5) - .5) * 2))};
    WV.stillKey = ''; waveDraw(WV.last);
  } else waveStill(true);
}

const css = document.createElement('style'); css.id = 'music-css';
css.textContent = `
/* 外层只管"占不占位"：grid-template-rows 0fr ↔ 1fr + 外边距（收起 = 0 占位）；内层 .ms-in 是原来那块布（底色、内边距、下边线）。
   进 = --d-slow（内容淡入晚 --stagger），出 = --d-base（内容 --d-fast 先淡）；占位用 --ease-sew（--ease-in-out 实测中段一帧推 69px，太陡；--ease-out 头 32ms 就推一半），内容透明度 --ease-out（SKILL §3.2 进比出慢）。 */
#mstrip{--ms-c:var(--gold);position:relative;z-index:3;display:grid;grid-template-rows:0fr;margin:0 -26px 0;
  transition:grid-template-rows var(--d-base) var(--ease-sew),margin-top var(--d-base) var(--ease-sew),margin-bottom var(--d-base) var(--ease-sew)}
#mstrip.on{grid-template-rows:1fr;margin:-22px -26px 18px;
  transition:grid-template-rows var(--d-slow) var(--ease-sew),margin-top var(--d-slow) var(--ease-sew),margin-bottom var(--d-slow) var(--ease-sew)}
#mstrip[hidden]{display:none}
.ms-clip{min-height:0;overflow:hidden}
.ms-in{padding:14px 26px 12px;display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:16px;row-gap:2px;align-items:center;
  background:linear-gradient(180deg,color-mix(in srgb,var(--bg) 96%,transparent),color-mix(in srgb,var(--bg) 90%,transparent));border-bottom:1px solid var(--line);
  opacity:0;transition:opacity var(--d-fast) var(--ease-out)}
#mstrip.on .ms-in{opacity:1;transition:opacity var(--d-slow) var(--ease-out) var(--stagger)}
html[data-motion=lite] #mstrip{grid-template-rows:1fr;margin:-22px -26px 18px;transition:none}
html[data-motion=lite] .ms-in,html[data-motion=lite] #mstrip.on .ms-in{transition:opacity var(--d-lite) var(--ease-out)}
html[data-motion=off] #mstrip,html[data-motion=off] .ms-in,html[data-motion=off] #mstrip.on .ms-in,#mstrip.ms-snap,#mstrip.ms-snap .ms-in{transition:none}
@container (min-height:600px){#mstrip{position:sticky;top:-22px}}
.ms-in>*{min-width:0}
.ms-k{grid-column:1;display:flex;align-items:center;gap:8px;font-size:var(--fs-sm);line-height:1.3;color:var(--muted)}
:lang(zh) .ms-k{letter-spacing:.08em}
.ms-dia{width:8px;height:8px;border-radius:2px;transform:rotate(45deg);background:var(--ms-c);flex:none}
.ms-sc{color:var(--text-2)}
.ms-sc:not(:empty)::before{content:"·";margin-right:8px;color:var(--faint)}
.ms-btns{grid-column:2;grid-row:1 / span 3;display:flex;align-items:center;gap:8px}
.ms-btns .btn{padding:7px 12px;white-space:nowrap}
.ms-pp{min-width:40px;font-size:var(--fs-sm);letter-spacing:0}
.ms-mg{display:inline-flex;align-items:center;gap:6px;color:var(--text-2)}
.ms-mg svg{width:15px;height:15px;flex:none;fill:none;stroke:var(--chalk);stroke-width:1.4;stroke-dasharray:2.4 2}
.ms-t{grid-column:1;position:relative;display:flex;align-items:center;gap:10px;min-width:0}
.ms-title{font-size:var(--fs-4xl);font-weight:800;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.ms-ghost{position:absolute;left:0;top:0;font-size:var(--fs-4xl);font-weight:800;line-height:1.2;white-space:nowrap;pointer-events:none}
.ms-m{grid-column:1;font-size:var(--fs-md);line-height:1.4;color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-m:empty{display:none}
.ms-bar{grid-column:1 / -1;display:flex;align-items:flex-end;gap:10px;margin-top:2px;max-width:1400px;font:var(--fs-sm)/1 var(--mono);color:var(--muted);font-variant-numeric:tabular-nums}
.ms-bar[hidden]{display:none}
.ms-pos,.ms-dur{flex:none;min-width:34px;margin-bottom:calc(60px - var(--wv-cy,30px) - 6px)}   /* 时间字的中线对齐缝线（音浪中线） */.ms-dur{text-align:right}
.ms-seam{position:relative;flex:1;height:60px;min-width:0}   /* DJ 音浪：镜像柱以 y = --wv-cy（30px）的缝线为中线上下长，底边 3px 卷尺刻口 */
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
.ms-game{grid-column:1 / -1;display:flex;align-items:center;gap:10px;margin-top:6px;font-size:var(--fs-sm);color:var(--muted);min-width:0}
.ms-game[hidden]{display:none}
.ms-gk{flex:none;color:var(--text-2)}
.ms-segs{display:flex;align-items:center;gap:8px;min-width:0;flex:1;overflow:hidden;white-space:nowrap}
.ms-seg{display:inline-flex;align-items:baseline;gap:6px;flex:none}
.ms-seg b{font-weight:var(--fw-medium);color:var(--text-2)}
.ms-seg:last-child b{color:var(--text)}
.ms-seg .ms-tt{font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--muted)}   /* qa-1 #9：--faint 只有 2.6–3.0:1，可读文字一律 --muted */
.ms-dash{flex:none;width:18px;height:0;border-top:1px dashed var(--silver-lo);opacity:.8}
.ms-seg[hidden],.ms-dash[hidden]{display:none}
.ms-fold{flex:none;color:var(--muted)}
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
document.addEventListener('i18n:applied', () => { WV.col = null; if (el) { el.segs.textContent = ''; render(); } });   // 换语言 / 主题后重读针脚颜色
document.addEventListener('nav:change', finishJob);
build(); render();

W.MUSIC = {onState, onCards, tick, beatEls: () => (el && S.playing ? [el.nd] : []), gsKey, gsLabel, GS, finishJob, _S: S, _WV: WV};
}
