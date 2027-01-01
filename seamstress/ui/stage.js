// round9 PR-3：配乐屏新骨架（丝绸 / 海报两款外观共用的一份结构）+ 共用的同帧提交。LANDING-PLAN §1.1–1.3、§4、§5.1、§7 PR-3；MOTION-DESIGN §2 第 10 / 11 条、§10。
// 只在 <html data-look> 不为空时存在：#lkr = #stage（眉标、场景大字、歌名行、播放控制、波形）+ #lgroups（各组场景卡）。
// 经典（data-look 为空）一个节点都不建，旧的 #groups / #rail 原样；换到新外观时它俩 hidden（数据照常更新），换回经典时 #lkr 整个拿掉。
// 这一版是灰盒：没有外观样式、没有新 token、没有任何动画——状态变化全部瞬时。外观 PR 只写 html[data-look="silk"] / html[data-look="poster"] 开头的 CSS
// （选择器用类名：.st-name 等；离屏量字的 .st-fit 也带 .st-name，按类名写的样式两边一致），动效 PR 往 STAGE.fx / STAGE.draw 上挂。
//
// 数据流：轮询（index.html poll）→ MUSIC.onState → STAGE.commit()；本地乐观的暂停 / 继续、换语言、场景表重画（loadMoments）同样走 commit。
// commit = model()（读 MUSIC 的状态、GROUPS / moments、播放列表）→ fitTitle()（离屏量场景大字，提交前量好）→ 同一个任务里把舞台、所有卡片、
// 顶栏芯片、读屏标签全部写完（只写变了的）。屏上永远只有一套数据，不存在「新旧并存」的帧（round7 F-5）。
'use strict';
{
const W = window;
const $ = s => document.querySelector(s);
const tr = (k, v) => (typeof W.t === 'function' ? W.t(k, v) : k);
const sceneName = id => (typeof W.sceneName === 'function' ? W.sceneName(id) : id);
const mmss = s => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const pad2 = n => String(n).padStart(2, '0');
const h = (tag, cls, id) => { const e = document.createElement(tag); if (cls) e.className = cls; if (id) e.id = id; return e; };
const btn = (cls, id) => { const b = h('button', cls, id); b.type = 'button'; return b; };
const setT = (n, v) => { if (n && n.textContent !== v) n.textContent = v; };
const setA = (n, k, v) => { if (!n) return; if (v == null || v === false) { if (n.hasAttribute(k)) n.removeAttribute(k); } else if (n.getAttribute(k) !== String(v)) n.setAttribute(k, v); };
const setD = (n, k, v) => { if (n && n.dataset[k] !== v) n.dataset[k] = v; };
const setH = (n, v) => { if (n && n.hidden !== v) n.hidden = v; };
const look = () => (W.LOOK ? LOOK.cur() : '');

// ---------- 场景模型 + 下一站（round7 必修 1 的 nextStop 思路） ----------
// 沿对局阶段往后找第一个开着的场景；关着的写进 skip（第二行写「『X』已关，跳过」）；绕回当前场景 = 不换歌。
// 事件场景（一血、小龙、团战……）放完回到峡谷常态；峡谷常态之后是胜利 / 战败结算（两个都开着就都列）。
const NEXT = {lobby: [['matchmaking'], 'st_why_queue'], matchmaking: [['champ_select'], 'st_why_cs'], champ_select: [['rift'], 'st_why_load'],
  rift: [['victory', 'defeat'], 'st_why_end'], victory: [['lobby'], 'st_why_home'], defeat: [['lobby'], 'st_why_home']};
const nextOf = id => NEXT[id] || [['rift'], 'st_why_after'];
function nextStop(from, M) {
  const skip = []; let at = from, why = '';
  for (let i = 0; i < 8; i++) {
    const [ids, w] = nextOf(at); if (!why) why = w;
    if (ids.includes(from)) return {ids: [], why, skip};
    const on = ids.filter(x => M[x] && M[x].on);
    if (on.length) return {ids: on, why: w, skip};                         // 理由写真正换过去的那一步（中间关着 / 没显示的都跳过了）
    for (const x of ids) if (M[x] && !skip.includes(x)) skip.push(x);       // 没显示出来的场景（隐藏的单杀等）不点名
    at = ids[0];
  }
  return {ids: [], why, skip};
}
const hasMusic = m => !!(m && (m.type || m.local || m.tarot != null));

function model() {
  const MS = W.MUSIC ? MUSIC._S : {}, groups = typeof GROUPS !== 'undefined' ? GROUPS : [], moms = typeof moments !== 'undefined' ? moments : {};
  const sets = (typeof SET !== 'undefined' && SET && SET.moments) || {};
  const M = {}, order = [];
  for (const g of groups) for (const m of g.items) { M[m.id] = {id: m.id, group: g.group, on: !!m.enabled, music: hasMusic(m), m}; order.push(m.id); }
  const playing = MS.playing || '';
  const any = order.some(id => M[id].music);
  if (playing) ST.lastScene = playing;
  const scene = playing || (M[ST.lastScene] && ST.lastScene) || (M.lobby ? 'lobby' : order[0] || 'lobby');   // 场景表还没回来：大字先写本地就有的「大厅」（§4 读取中）
  let state = !any && !playing ? 'empty' : !playing ? 'idle' : MS.paused ? 'pause' : MS.waiting ? 'wait' : 'play';
  const q = W.MUSIC && MUSIC.queue ? MUSIC.queue() : {list: []};
  // 第几首 / 下一首：按后端这次轮询报告的歌（和歌名同一份数据），不按刚点过、还没确认的那一行
  const curId = MS.song || q.cur, qi = playing ? q.list.findIndex(x => x.id === curId) : -1;
  let nx = null;
  if (playing && q.list.length > 1 && !q.remote) for (let k = 1; k < q.list.length; k++) { const sg = q.list[(Math.max(0, qi) + k) % q.list.length]; if (sg.ok !== false && sg.id !== curId) { nx = sg; break; } }
  const cur = M[scene] || {};
  const m = moms[scene] || cur.m || {};
  // round9 PR-5（LANDING-PLAN §4）：读取中 / 读不出只在没在放的时候接管舞台（在放的时候歌名、进度都还是真的）；读取中前 400ms 不出字（load0）
  // 首次读取还没发出（启动时设置还没回来）：同「读取中」的前 400ms（不出字），不当成「还没有配乐」（PR-5 PM 裁定 1：首屏不闪假的空状态）
  const L = ST.load, lcu = typeof lastLcu === 'undefined' ? true : !!lastLcu;
  if (!playing && !L.ever && L.ph === 'ok') state = 'load0';
  else if (!playing && L.ph === 'load') state = Date.now() - L.at >= LOAD_SHOW ? 'load' : 'load0';
  else if (!playing && L.ph === 'err') state = 'error';
  const meta = [];
  let pl = '';
  if (playing) {
    // 定稿：歌单「大厅」· 120 BPM · 游戏声照常（歌单名是用户起的名字，套上引号才不像夹了一句外文；中文不在「游戏声」和取值之间加空格，PR 171 评审 bug 5 / 11）
    if (m.type) meta.push(pl = m.type === 'playlist' && m.label ? tr('st_meta_pl', {x: m.label}) : tr('kind_' + m.type));
    if (MS.bpm) meta.push(MS.bpm + ' BPM');
    if (sets[scene] && W.MUSIC) meta.push(tr('st_meta_gs', {x: MUSIC.gsLabel(sets[scene].game_volume)}));
    if (MS.remote) meta.unshift(tr('st_remote'));                       // 跟队友放（经典功能对照表 B3）：信息行第一项，换一首改开选歌面板（PR-3）
  }
  return {M, order, groups, playing, scene, state, group: cur.group || '', paused: !!MS.paused, waiting: MS.waiting || '',
    track: playing ? (MS.track || sceneName(playing)) : '', meta: meta.join(' · '), pl, metaParts: meta, dur: +MS.dur || 0,
    ord: playing && qi >= 0 && q.list.length > 1 ? {i: qi + 1, n: q.list.length} : null, next: nx, stop: playing ? nextStop(playing, M) : null,
    lcu, remote: !!(playing && MS.remote), qn: playing ? q.list.length : 0, game: !!(W.MUSIC && MUSIC.hasGame && MUSIC.hasGame())};
}

// ---------- 结构（只建一次；卡片按场景表重建） ----------
// nameW / waveW：大字盒和波形盒的宽，ResizeObserver 记下（提交时不读布局）；tw：三个时间标签的宽，只在文字长度变了时量
const ST = {el: null, built: '', lastScene: '', k: NaN, liveAt: -1e9, fit: {key: '', r: null}, tw: {key: '', w: 0, w0: 0, w1: 0}, hid: [], commits: 0, last: null,
  nameW: 0, waveW: 0, waveH: 0, ms: 0, fitMs: 0, popKey: '', load: {ph: 'ok', at: 0, seq: 0, t: 0, n: 0, ever: false}, pop: '', skipKey: '', wid: null};
// round9 PR-5：场景表读取（index.html loadMoments 报告）。还没读到过任何一次时：前 400ms 什么都不说（大多数时候已经回来了），
// 之后歌名行写「正在读歌单… 最多再等 N 秒」，N 从 6 每秒减 1（round7 BUG 2：倒数要真的在走）；等满 6 秒还没回来 = 读不出（可以重试）。
// 已经读到过（换语言、设场景后的重读）不再出读取中：屏上的旧数据照样能用；重读失败才出「读不出」+ 重试。计时只用 setTimeout，结束就停（不是装饰循环）
const LOAD_SHOW = 400, LOAD_N = 6;
function loadTick() {
  const L = ST.load; clearTimeout(L.t); L.t = 0;
  if (L.ph !== 'load') return;
  const el = Date.now() - L.at;
  if (el >= LOAD_SHOW + LOAD_N * 1000) { L.ph = 'err'; L.why = 'timeout'; STAGE.commit(); return; }
  L.n = el < LOAD_SHOW ? LOAD_N : Math.max(1, LOAD_N - Math.floor((el - LOAD_SHOW) / 1000));
  STAGE.commit();
  const next = el < LOAD_SHOW ? LOAD_SHOW : LOAD_SHOW + (LOAD_N - L.n + 1) * 1000;
  L.t = setTimeout(loadTick, Math.max(16, next - el));
}
function onLoad(ph, err, q) {
  const L = ST.load;
  if (ph !== 'start' && q != null && q !== L.seq) return L.seq;       // 更早发出的那次（已经有更新的一次在路上）：不算
  if (ph === 'start') { L.seq++; if (L.ever && L.ph !== 'err') return L.seq; L.ph = 'load'; L.at = Date.now(); L.n = LOAD_N; loadTick(); return L.seq; }
  clearTimeout(L.t); L.t = 0;
  if (ph === 'ok') { L.ph = 'ok'; L.ever = true; L.why = ''; }
  else { L.ph = 'err'; L.why = (err && (err.code || err.message)) || 'error'; }
  STAGE.commit();
  return L.seq;
}
function build() {
  if (ST.el) return ST.el;
  const main = $('#scr-music > main'); if (!main) return null;
  const root = h('div', 'lkr', 'lkr');
  const st = h('section', 'stg', 'stage'); st.setAttribute('aria-labelledby', 'st-name');
  const eb = btn('st-eb', 'st-eb'), grp = h('span', 'st-grp'), kk = h('span', 'st-kk'), ord = h('span', 'st-ord');
  eb.append(grp, kk, ord);
  const name = h('div', 'st-name', 'st-name'), fit = h('span', 'st-name st-fit'); fit.setAttribute('aria-hidden', 'true');
  const song = h('div', 'st-song', 'st-song'), title = h('b', 'st-title', 'st-title'), meta = h('span', 'st-meta', 'st-meta');
  // round9 PR-7：歌名上方的眉标「01 / 03 · 歌单「大厅」」（海报定稿；曲号和歌单归到歌名名下）。只有外观声明 looks[外观].kicker 时出现，
  // 这时信息行不再重复歌单那一段；别的外观一直 hidden
  const sk = h('div', 'st-sk', 'st-sk'), ski = h('b', 'st-ski'), skr = h('span', 'st-skr'); sk.append(ski, skr); sk.hidden = true;
  song.append(sk, title, meta);
  const ctl = h('div', 'st-ctl', 'st-ctl');
  const pp = btn('st-pp', 'st-pp'), sw = btn('st-sw', 'st-sw');
  const nx = h('div', 'st-nx', 'st-nx'), nxk = h('span', 'st-nxk'), nxv = h('b', 'st-nxv'), nxn = h('span', 'st-nxn'), nxd = h('span', 'st-nxd'); nxv.append(nxn, nxd); nx.append(nxk, nxv);   // 歌名 + 「 · 2:51」（< 1200 只留歌名，§3.1）
  const ns = h('div', 'st-ns', 'st-ns'), nsk = h('span', 'st-nsk'), nsv = h('b', 'st-nsv'), nsw = h('span', 'st-nsw'); ns.append(nsk, nsv, nsw);
  // round9 PR-4：「换一首」和「下一首」包成一组（外观把它排在播放键右边，播放键保持居中）；音量（经典同一个组件，MUSIC.volMount 搬过来）接在后面。
  // DOM / Tab 顺序：暂停 → 换一首 → 音量（经典功能对照表 A12：PR-4 合并前必须有）
  // round9 PR-5：「播放列表」「本局」两个弹层按钮（经典功能对照表 B1 / B2：经典右栏的那两份，搬进同一个弹层 #st-pop，不另写一份）
  const ql = btn('st-pb st-ql', 'st-ql'), gl = btn('st-pb st-gl', 'st-gl');
  // 两枚字形是丝绸自己的线语言（PR-5 评审「两个都像组件库的列表图标、并排分不出」）：线宽 / 端头和「换一首」的箭头同一套（2px、平头），
  // 轮廓一横一竖，灰度下也分得开。播放列表 = 三行缝线：第一行已经缝好（实线，行尾一个线结 = 正在放），下面两行还是平针（虚线 = 排着队）；
  // 本局 = 一面挂在旗杆上的燕尾旗（和组标签、「正在放」垂旗同一个燕尾），表示「这一局」
  ql.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path class="st-pbl" d="M1 3.5H11"/><circle class="st-pbk" cx="13.5" cy="3.5" r="2"/><path class="st-pbl st-pbd" d="M1 8.25H11M1 13H5"/></svg>';
  gl.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path class="st-pbf" d="M4 2.5H14L11 6.25L14 10H4Z"/><path class="st-pbl" d="M3 1.5V15"/></svg>';
  for (const b of [ql, gl]) { b.setAttribute('aria-expanded', 'false'); b.setAttribute('aria-controls', 'st-pop'); }
  const pb = h('span', 'st-pbs'); pb.append(ql, gl);
  const side = h('div', 'st-side'); side.append(sw, pb, nx);
  ctl.append(pp, side, ns);
  const pop = h('div', 'st-pop', 'st-pop'); pop.hidden = true; pop.setAttribute('role', 'group');
  // 弹层的标签行（只给「本局」：经典那份时间轴自己的小标题「本局」在丝绸里藏起来）：一条组标签式的小缎带 + 「N 个场景」
  const poph = h('div', 'st-poph'), popk = h('b', 'st-popk'), popn = h('span', 'st-popn'); poph.append(popk, popn); pop.append(poph);
  // 没在放时歌名行的位置：一句说明（空 / 没在放 / 没连客户端 / 读取中，role=status；倒数的数字不进读屏，免得每秒念一次）；读不出 = role=alert + 重试
  const msg = h('div', 'st-msg', 'st-msg'), mt = h('span', 'st-mt'), mn = h('span', 'st-mn'), me = h('span', 'st-me'), rt = btn('st-retry', 'st-retry');
  mt.setAttribute('role', 'status'); mn.setAttribute('aria-hidden', 'true'); me.setAttribute('role', 'alert');
  msg.append(mt, mn, me, rt);
  const wave = h('div', 'st-wave', 'st-wave'); wave.tabIndex = 0; wave.setAttribute('role', 'progressbar'); wave.setAttribute('aria-valuemin', '0');
  const cv = h('canvas', 'st-cv', 'st-cv'); cv.setAttribute('aria-hidden', 'true');
  const t0 = h('span', 'st-tl st-t0', 'st-t0'), tp = h('span', 'st-tl st-tp', 'st-tp'), t1 = h('span', 'st-tl st-t1', 'st-t1');
  for (const x of [t0, tp, t1]) x.setAttribute('aria-hidden', 'true');
  const ph = h('i', 'st-ph'); ph.setAttribute('aria-hidden', 'true');   // round9 PR-4：播放头（丝绸 = 白色线结 + --stage-hi 光；位置和时间标签同一个 px，progress 里写 transform）
  wave.append(cv, ph, t0, t1, tp);
  // 键盘顺序（LANDING-PLAN §7 PR-3）：眉标 → 播放控制 → 波形 → 各组卡片。看的顺序由外观 CSS 排（波形在控制上面也只改 order，不改 DOM）
  st.append(eb, fit, name, song, msg, ctl, wave, pop);
  const lg = h('div', 'lgs', 'lgroups');
  root.append(st, lg);
  main.prepend(root);
  eb.addEventListener('click', () => { const s = ST.last && ST.last.scene; if (s && W.openDrawer) openDrawer(s); });
  pp.addEventListener('click', ev => {
    const m = ST.last; if (!m) return;
    if (m.state === 'empty') { if (W.openDrawer && m.scene) openDrawer(m.scene); return; }
    if (m.state === 'idle') { if (m.scene && typeof api === 'function') api('test', {id: m.scene}).catch(() => {}); return; }
    if (typeof stopMusic === 'function') stopMusic(ev);
  });
  rt.addEventListener('click', () => { if (typeof loadMoments === 'function') loadMoments().catch(() => {}); });
  ql.addEventListener('click', () => popOpen(ST.pop === 'q' ? '' : 'q'));
  gl.addEventListener('click', () => popOpen(ST.pop === 'g' ? '' : 'g'));
  sw.addEventListener('click', () => {
    const m = ST.last; if (!m || !m.scene) return;
    if (m.playing && W.MUSIC && MUSIC.queueNext && MUSIC.queueNext()) return;
    if (W.openDrawer) openDrawer(m.scene);
  });
  lg.addEventListener('click', e => {
    const c = e.target.closest('.lg-card'); if (!c || !c.dataset.scene) return;
    const id = c.dataset.scene, a = e.target.closest('.lg-act');
    if (a) {
      if (c.dataset.state === 'empty') { if (W.openDrawer) openDrawer(id); }
      else if (c.dataset.state === 'playing') { if (typeof stopMusic === 'function') stopMusic(e); }   // round9 PR-7：海报正在放那块的「暂停 / 继续」= 舞台播放键同一个动作
      else if (typeof api === 'function') api('test', {id}).catch(() => {});
      return;
    }
    if (e.target.closest('.lg-name') && W.openDrawer) openDrawer(id);
  });
  // 右键 / ContextMenu 键 / Shift+F10 → 管理场景（和经典卡片同一个入口，MOTION-DESIGN B8）
  lg.addEventListener('contextmenu', e => {
    const c = e.target.closest('.lg-card'); if (!c || !c.dataset.scene || !W.MANAGE) return;
    e.preventDefault(); MANAGE.open({how: 'card', focus: c.dataset.scene, from: c.querySelector('.lg-name') || c});
  });
  ST.el = {root, st, eb, grp, kk, ord, name, fit, song, sk, ski, skr, title, meta, msg, mt, mn, me, rt, ctl, pp, sw, ql, gl, pop, poph, popk, popn, nx, nxk, nxv, nxn, nxd, ns, nsk, nsv, nsw, wave, cv, ph, t0, tp, t1, lg, cards: {}};
  if (W.MUSIC && MUSIC.volMount) MUSIC.volMount(ctl);                  // 音量：经典的同一个组件（拖、键盘、滚轮、静音、外接播放器两句）
  ST.nameW = name.clientWidth; ST.waveW = wave.clientWidth;
  if (W.ResizeObserver) {
    const ro = new ResizeObserver(rs => {
      let ch = false;
      let hc = false;
      for (const r of rs) {
        const w = r.contentRect.width;
        if (r.target === name && w !== ST.nameW) { ST.nameW = w; ch = true; }
        if (r.target === wave && w !== ST.waveW) { ST.waveW = w; ch = true; }
        if (r.target === wave && r.contentRect.height !== ST.waveH) { ST.waveH = r.contentRect.height; hc = true; }   // 只变了高（窗口变矮）：画布跟着变，补画一帧
      }
      if (ch && STAGE.on()) refit();
      else if (hc && STAGE.on()) still();
      if (ST.pop && STAGE.on()) { ST.popKey = ''; popPlace(); }       // 弹层开着时窗口变了：按新的波形 / 歌名行位置重摆
    });
    ro.observe(name); ro.observe(wave); ro.observe(st);
  }
  return ST.el;
}
// PR-5 PM 裁定 1（首次读取下半屏不许空着）：场景表还没回来过（ST.load.ever = false）就先摆一套占位卡（.lg-sk）：和真卡同一套 .lg-grp / .lg-cards / .lg-card
// 网格（卡高 = --card-h、列数按张数），出厂默认的 4 组 3 / 6 / 4 / 2 张（app.GROUPS 减去默认隐藏的单杀–四杀），数据到了换真卡时舞台和下半屏的高度不变。
// 占位里没有字（还不知道语言）、没有按钮（不进 Tab、读屏不念：aria-hidden + inert），静态布纹，任何档位都没有动画（SKILL §3.5「骨架屏是静态布纹，不扫光」）。
// 读到过一次以后（包括读到空表）不再出占位；一次都没读到就失败时占位留着，舞台写「读不出 + 重试」
const SK_SHAPE = [['client', 3], ['rift', 6], ['fight', 4], ['result', 2]];
function skeletonCards(e) {
  for (const [g, n] of SK_SHAPE) {
    const sec = h('section', 'lg-grp lg-sk'); sec.dataset.group = g; sec.setAttribute('aria-hidden', 'true'); sec.inert = true;
    const box = h('div', 'lg-cards');
    for (let i = 0; i < n; i++) {
      const c = h('div', 'lg-card'); c.dataset.state = 'sk';
      c.append(h('i', 'lg-skn'), h('i', 'lg-sks'), h('i', 'lg-ska'));
      box.append(c);
    }
    sec.append(h('i', 'lg-gn lg-skg'), box); e.lg.append(sec);
  }
}
function buildCards(m) {
  const e = ST.el, sk = !m.groups.length && !ST.load.ever;
  const sig = sk ? '@sk' : m.groups.map(g => g.group + ':' + g.items.map(x => x.id).join(',')).join('|');
  if (sig === ST.built) return;
  ST.built = sig;
  if (sk) e.lg.dataset.sk = '1'; else delete e.lg.dataset.sk;
  if (sk) { e.lg.textContent = ''; e.cards = {}; skeletonCards(e); return; }
  const had = e.lg.contains(document.activeElement) && document.activeElement.closest('.lg-card');
  const fid = had ? had.dataset.scene : '', fact = had && document.activeElement.classList.contains('lg-act');
  e.lg.textContent = ''; e.cards = {};
  for (const g of m.groups) {
    const sec = h('section', 'lg-grp'); sec.dataset.group = g.group;
    const gn = h('h3', 'lg-gn'); gn.id = 'lg-gn-' + g.group; sec.setAttribute('aria-labelledby', gn.id);
    const box = h('div', 'lg-cards');
    for (const it of g.items) {
      const c = h('div', 'lg-card', 'lg-' + it.id); c.dataset.scene = it.id;
      const nm = btn('lg-name'), stx = h('span', 'lg-st'), now = h('span', 'lg-now'), rem = h('span', 'lg-rem'), act = btn('lg-act');
      const stp = h('span', 'lg-stp'), stc = h('span', 'lg-stc'); stx.append(stp, stc);   // round9 PR-5：状态 = 前缀（「歌单 · 」）+ 主体（「5 首」）；窄档只留主体（全文在读屏名字里）
      rem.hidden = true;                                               // round9 PR-4：正在放的那张「还剩 m:ss」（经典功能对照表 C5 / C8；progress 里按秒写）
      c.append(nm, stx, now, rem, act); box.append(c);
      e.cards[it.id] = {c, nm, stx, stp, stc, now, rem, act};
    }
    sec.append(gn, box); e.lg.append(sec);
    e.cards['@' + g.group] = {gn};
  }
  const back = fid && e.cards[fid];                                  // 重建前焦点在卡上：还给同一张卡（同一个按钮）
  if (back) (fact && !back.act.hidden ? back.act : back.nm).focus({preventScroll: true});
}

// ---------- fitTitle：场景大字提交前离屏量好（LANDING-PLAN §3「先缩字，最小到 max(14px, 0.74×)，还放不下再省略」） ----------
// 量的是 .st-fit（和 #st-name 同类名、同字体，绝对定位、不可见、不占位）；大字的盒子固定为舞台宽，字号变了盒子不变（§5.1 不跳宽）。
// 结果按「文字 | 可用宽 | 外观 | 语言 | 基准字号」缓存：同一场景反复提交不重复量；窗口大小变了由 ResizeObserver 重量。
// round9 PR-7：外观可以改这两步（STAGE.looks[外观].fit = {k, lines, min, maxH}；min() = 绝对的最小字号 px，有它就不用 k；maxH() = 两行时的总高上限）。海报（LANDING-PLAN §3.2）：先单行缩到最小字号，
// 还放不下就换两行——两行时的字号也不超过单行的最小字号（不会比单行最小的那一档还大），在 [max(14, .3 × 基准), 单行最小字号] 里二分找放得下的最大字号；
// 行数和字号都在这里离屏量好（.st-fit 套上 .st-2l、宽 = 大字盒宽），提交时和数据同一帧写上，不会先画一行再跳成两行。两行到底还放不下 = 两行 + 省略
const lineCount = n => { const rg = document.createRange(); rg.selectNodeContents(n); const tops = new Set(); for (const r of rg.getClientRects()) if (r.width > .5) tops.add(Math.round(r.top)); return tops.size; };
function fitTitle(text, k = .74) {
  const e = ST.el, avail = ST.nameW, lf = (STAGE.looks[look()] || {}).fit || {};
  if (lf.k && k === .74) k = lf.k;
  const lines = lf.lines || 1;
  const key = [text, avail, look(), document.documentElement.lang || '', k, lines, lf.min ? lf.min() : '', lf.maxH ? lf.maxH() : ''].join('\u0001');
  if (key === ST.fit.key) return ST.fit.r;
  e.fit.style.fontSize = ''; e.fit.classList.remove('st-2l'); e.fit.style.width = ''; setT(e.fit, text);
  const base = parseFloat(getComputedStyle(e.fit).fontSize) || 16, w = e.fit.getBoundingClientRect().width;
  let r = {size: 0, clip: false};
  if (avail > 0 && w > avail + .5) {
    const min = Math.max(14, lf.min && k === lf.k ? Math.min(lf.min(), base) : base * k);   // 外观可以给绝对的最小字号（海报 §3.2：72 / 720 档 48）
    let want = Math.floor(base * avail / w * 2) / 2;
    // 按比例算出的字号不一定真放得下：字距里有固定 px、字形宽度随字号取整（不同 Chromium 版本差 3–4px，PR-5 CI 日文大字）。
    // 用这个字号量一次，大了就按量到的宽度再按比例缩（至少退 0.5px），最多 6 轮
    for (let i = 0; i < 6 && want >= min; i++) {
      e.fit.style.fontSize = want + 'px'; const w2 = e.fit.getBoundingClientRect().width;
      if (w2 <= avail) break;
      want = Math.min(want - .5, Math.floor(want * avail / w2 * 2) / 2);
    }
    e.fit.style.fontSize = '';
    r = want >= min ? {size: want, clip: false} : {size: min, clip: true};
    if (r.clip && lines > 1) {
      e.fit.classList.add('st-2l'); e.fit.style.width = avail + 'px';
      const mh = lf.maxH ? lf.maxH() : 0;                               // 两行的总高也要放得下（海报：大字盒顶 → 下一站那行）
      const ok = f => { e.fit.style.fontSize = f + 'px'; return e.fit.scrollWidth <= avail + .5 && lineCount(e.fit) <= 2 && (!(mh > 0) || e.fit.getBoundingClientRect().height <= mh); };
      let lo = Math.max(14, base * .3), hi = Math.floor(min * 2) / 2;
      if (ok(hi)) r = {size: hi, clip: false, two: true};
      else if (!ok(lo)) r = {size: lo, clip: true, two: true};
      else { for (let i = 0; i < 8 && hi - lo > .5; i++) { const mid = Math.floor((lo + hi)) / 2; if (ok(mid)) lo = mid; else hi = mid; } r = {size: lo, clip: false, two: true}; }
      e.fit.classList.remove('st-2l'); e.fit.style.width = ''; e.fit.style.fontSize = '';
    }
  }
  ST.fit = {key, r};
  setT(e.fit, '');
  return r;
}

// ---------- 提交（同一个任务里写完；只写变了的） ----------
function cardStatus(c, m) {
  const mm = c.m || {};
  if (c.id === m.playing) return ['', m.paused ? tr('ms_paused') : tr('now_sewing')];
  if (c.id === m.waiting) return ['', tr('waiting_cut')];
  if (!c.on) return ['', tr('disabled')];
  if (!c.music) return ['', tr('st_no_music')];
  if (mm.tarot != null) return ['', tr('tarot_badge')];
  if (mm.local) return ['', tr('local')];
  const k = tr('kind_' + mm.type);
  return mm.type === 'playlist' && mm.count ? [k + ' · ', tr('songs_n', {n: mm.count})] : mm.label ? [k + ' · ', mm.label] : ['', k];
}
function commit() {
  const e = build(); if (!e) return;
  const m = model();
  // 每次都当场整份提交（屏上永远只有一套数据，round7 F-5；pr6d 起不再压暗欠着提交）。动效在提交前要做的事（认出换场景 / 换歌、拍下旧丝带）挂 STAGE.fx.pre
  ST.seen = W.MUSIC && MUSIC.waveId ? MUSIC.waveId() : null;         // 这次状态 commit 已经看过：progress 不替没看过的那首先写位置
  const prev = ST.last;
  if (prev && STAGE.fx.pre) try { STAGE.fx.pre(m, prev); } catch (err) { console.error(err); }
  ST.last = m;
  // pr6b（评审硬问题 3）：波形按这一次提交的歌播种（music.js waveSeed 读 STAGE.waveId）——和大字同一帧换
  if (W.MUSIC && MUSIC.waveId) { const wid = MUSIC.waveId(); if (wid !== ST.wid) { ST.wid = wid; if (MUSIC.waveReseed) MUSIC.waveReseed(); } }
  buildCards(m);
  const name = m.state === 'empty' ? tr('st_empty') : sceneName(m.scene);
  // 空状态那句「还没有配乐」不是场景名、是一句话（日文「まだ曲がありません」9 个字）：最小可以缩到 0.45×，不省略
  const tf = performance.now(), f = fitTitle(name, m.state === 'empty' ? .45 : .74);                     // 提交前离屏量好（只在文字 / 宽度 / 外观 / 语言变了时真量）
  const t0 = performance.now(); ST.fitMs = t0 - tf;
  // —— 以下同一个任务里写完，不读布局（ST.ms = 这一段的耗时，预算 ≤ 1ms）——
  setD(e.root, 'scene', m.scene); setD(e.root, 'state', m.state);
  setD(e.st, 'scene', m.scene); setD(e.st, 'state', m.state); setD(e.st, 'group', m.group);
  // 眉标：组 · 状态 · 第几首
  setT(e.grp, m.group ? tr('grp_' + m.group) : '');
  const quiet = !m.playing, dead = m.state === 'load' || m.state === 'load0' || m.state === 'error';
  setT(e.kk, m.state === 'empty' ? tr('st_empty_k') : m.state === 'idle' ? tr(m.lcu ? 'st_idle' : 'st_offline') : m.state === 'load' ? tr('st_load_k')
    : m.state === 'load0' ? '' : m.state === 'error' ? tr('st_err_k') : m.paused ? tr('ms_paused')
    : m.waiting ? tr('ms_waiting', {x: sceneName(m.waiting)}) : tr('now_sewing'));
  setD(e.st, 'lcu', m.lcu ? '1' : '0');
  setT(e.ord, m.ord ? pad2(m.ord.i) + ' / ' + pad2(m.ord.n) : '');
  setA(e.eb, 'aria-label', [e.grp.textContent, e.kk.textContent, e.ord.textContent].filter(Boolean).join(' · ') + ' — ' + tr('pick_for_scene', {s: sceneName(m.scene)}));
  // 场景大字
  setT(e.name, name);
  const fs = f.size ? f.size + 'px' : '';
  if (e.name.style.fontSize !== fs) e.name.style.fontSize = fs;
  e.name.classList.toggle('st-clip', f.clip);
  e.name.classList.toggle('st-2l', !!f.two);                         // round9 PR-7：海报两行（行数 fitTitle 已经量好）
  setA(e.name, 'title', f.clip ? name : null);
  // 歌名行
  setH(e.song, !m.playing);
  setT(e.title, m.track); setA(e.title, 'title', m.track || null);
  // 歌名上方的眉标（外观声明 kicker 时）：第几首 · 歌单；信息行去掉歌单那一段
  const kick = !!(STAGE.looks[look()] || {}).kicker && m.playing, kOrd = kick && m.ord ? [pad2(m.ord.i), ' / ' + pad2(m.ord.n)] : ['', ''];
  const kRest = kick ? kOrd[1] + (m.pl ? (kOrd[0] ? ' · ' : '') + m.pl : '') : '';
  setT(e.ski, kOrd[0]); setT(e.skr, kRest); setH(e.sk, !(kOrd[0] || kRest));
  setA(e.sk, 'title', kick && (kOrd[0] || kRest) ? kOrd[0] + kRest : null);
  // 信息行一段一个 <span class="st-mseg">（各段不折行，外观只在「 · 」处换行：日文「ゲーム音」、英文「Game audio」不会从词中间断开）；textContent 同原来的整句
  const parts = kick ? m.metaParts.filter(x => x !== m.pl) : m.metaParts, pk = parts.join('\u0001');
  if (e.meta._k !== pk) {
    e.meta._k = pk;
    e.meta.replaceChildren(...parts.flatMap((x, i) => { const sp = h('span', 'st-mseg'); sp.textContent = x; return i ? [' · ', sp] : [sp]; }));
  }
  setH(e.meta, !parts.length);
  // round9 PR-5：没在放时歌名行的位置换成一句说明（LANDING-PLAN §4）：空 / 没在放 / 没连上客户端 / 读取中（倒数）/ 读不出（role=alert + 重试）
  const L = ST.load;
  setH(e.msg, !quiet);
  setT(e.mt, !quiet ? '' : m.state === 'empty' ? tr('st_empty_d') : m.state === 'idle' ? tr(m.lcu ? 'st_idle_d' : 'st_offline_d') : m.state === 'load' ? tr('st_load') : '');
  setT(e.mn, quiet && m.state === 'load' ? tr('st_load_n', {n: L.n}) : '');
  setT(e.me, quiet && m.state === 'error' ? tr('st_err') : '');
  setT(e.rt, tr('st_retry')); setH(e.rt, !(quiet && m.state === 'error'));
  for (const x of [e.mt, e.mn, e.me]) setH(x, !x.textContent);
  // 播放控制
  const pl = m.state === 'empty' ? tr('st_first') : m.state === 'idle' || dead ? tr('st_play_scene', {s: sceneName(m.scene)}) : tr(m.paused ? 'resume_play' : 'pause_play');
  setT(e.pp, m.state === 'empty' ? tr('st_first') : m.state === 'play' || m.state === 'wait' ? '❚❚' : '▶');
  setA(e.pp, 'aria-label', pl); setA(e.pp, 'title', pl);
  if (e.pp.disabled !== dead) e.pp.disabled = dead;                   // 读取中 / 读不出：还不知道场景配了什么，▶ 先不能按
  setT(e.sw, tr('change_song'));
  setA(e.sw, 'aria-label', m.next ? tr('st_sw_next', {x: m.next.name || m.next.id}) : tr('pick_for_scene', {s: sceneName(m.scene)}));
  setT(e.nxk, tr('st_next_song')); setT(e.nxn, m.next ? m.next.name || m.next.id : ''); setT(e.nxd, m.next && m.next.dur > 0 ? ' · ' + mmss(m.next.dur) : '');
  setA(e.sw, 'title', m.next ? tr('st_next_song') + ' · ' + e.nxv.textContent : null);   // 720 档「下一首」收进这里（§3.1）
  setH(e.sw, m.state === 'empty' || dead);
  // 播放列表 / 本局（经典功能对照表 B1 / B2）：有列表、有本局时才有按钮
  const qOn = m.playing && m.qn > 0, gOn = m.game;
  // 只有图标：名字 = aria-label，同一句也是悬停 / 键盘聚焦时出现的提示（data-tip，CSS 画；不再用 title，免得悬停时出两个提示）
  for (const [b, on, k] of [[e.ql, qOn, 'q_title'], [e.gl, gOn, 'ms_game_tip']]) {
    setH(b, !on); setA(b, 'aria-label', tr(k)); setA(b, 'data-tip', tr(k)); setA(b, 'title', null);
  }
  if ((ST.pop === 'q' && !qOn) || (ST.pop === 'g' && !gOn)) popOpen('');
  setH(e.nx, !m.next);
  setH(e.ns, !m.stop);
  if (m.stop) {
    const s = m.stop, un = s.ids.length && s.ids.every(id => !m.M[id].music);
    setT(e.nsk, tr('st_next_stop'));
    setT(e.nsv, s.ids.length ? s.ids.map(sceneName).join(' / ') : tr('st_stay_k'));
    const sk = s.skip.length ? tr('st_skipped', {x: s.skip.map(sceneName).join(tr('st_list_sep'))}) + ' · ' : '';
    setT(e.nsw, sk + (s.ids.length ? tr(s.why) + (un ? ' · ' + tr('st_unset_stay') : '') : tr('st_stay')));
    setD(e.ns, 'scene', s.ids.join(' ') || 'none');
    setA(e.ns, 'title', [e.nsk.textContent, e.nsv.textContent, e.nsw.textContent].join(' · '));   // 丝绸里三行各自单行省略：全文在这（skill §2.4 截断规则）
  }
  // 波形（只有数据和读屏；画法在外观 PR 里）。round9 PR-5：没在放时盒子照样占位（外观画一根平静的中线，§4），只是不是进度条：不进读屏、不进 Tab
  setA(e.wave, 'role', quiet ? null : 'progressbar'); setA(e.wave, 'aria-hidden', quiet ? 'true' : null);
  if (e.wave.tabIndex !== (quiet ? -1 : 0)) e.wave.tabIndex = quiet ? -1 : 0;
  setA(e.wave, 'aria-label', quiet ? null : tr('ms_progress'));
  if (quiet) { setH(e.ph, true); setT(e.tp, ''); clipPlayed(e, -1, 0); for (const k of ['aria-valuemax', 'aria-valuenow', 'aria-valuetext']) setA(e.wave, k, null); }
  setT(e.t1, m.dur > 0 ? mmss(m.dur) : ''); setT(e.t0, m.dur > 0 ? mmss(0) : '');
  progress(performance.now(), 'text');
  // 下半屏：每张卡
  for (const g of m.groups) setT(e.cards['@' + g.group].gn, tr('grp_' + g.group));
  let nPlay = 0;
  for (const id of m.order) {
    const k = e.cards[id], c = m.M[id]; if (!k) continue;
    const st = id === m.playing ? 'playing' : id === m.waiting ? 'waiting' : !c.on ? 'off' : !c.music ? 'empty' : 'idle';
    if (st === 'playing') nPlay++;
    setD(k.c, 'state', st);
    const nm = sceneName(id), sp = cardStatus(c, m), sx = sp.join('');
    setT(k.nm, nm); setT(k.stp, sp[0]); setT(k.stc, sp[1]); setH(k.stp, !sp[0]); setA(k.nm, 'title', nm);
    setT(k.now, st === 'playing' ? m.track : ''); setH(k.now, st !== 'playing'); setA(k.now, 'title', st === 'playing' ? m.track : null);
    if (st !== 'playing') { setH(k.rem, true); setT(k.rem, ''); }
    setA(k.nm, 'aria-label', st === 'playing' ? tr('st_card_now', {s: nm, x: m.track}) : tr('st_card_l', {s: nm, st: sx}));
    // round9 PR-7（经典功能对照表 C5）：海报「正在放」那块上有「暂停 / 继续」（外观挂 nowAct = true；丝绸的垂旗上没有按钮）
    const nowAct = st === 'playing' && !!(STAGE.looks[look()] || {}).nowAct;
    const act = st === 'empty' ? tr('st_add') : st === 'idle' || st === 'waiting' ? tr('preview') : nowAct ? tr(m.paused ? 'resume_play' : 'pause_play') : '';
    setT(k.act, act); setH(k.act, !act);
    setA(k.act, 'aria-label', act ? (st === 'empty' ? tr('pick_for_scene', {s: nm}) : nowAct ? act + ' · ' + nm : tr('st_preview_l', {s: nm})) : null);
  }
  // 顶栏芯片：轮询已经写过以后（有字），同一帧里再按同一个值对齐一次，不留旧阶段；轮询还没回来过就不替它先写
  const ph = $('#phase'); if (ph && ph.textContent && typeof phaseText === 'function') setT(ph, phaseText());
  ST.commits++;
  ST.ms = performance.now() - t0;
  fitText();                                                           // 提交后量一次（只在文字 / 窗口 / 外观 / 语言变了时真量）：放不下先缩字
  if (ST.pop) { if (ST.pop === 'g') popHead(); popPlace(); }          // 弹层开着：段数 / 内容 / 歌名行变了才重摆（popKey）
  progress(performance.now(), 'place');                                // 时间标签宽度变了（换歌、9:59 → 10:00）才量一次，然后摆好
  still();                                                             // round9 PR-4：状态变了补画一次静态波形（画法自己按「进度走过半列 / 状态 / 尺寸」决定要不要真画）
  // 「跳到播放控制」只在播放控制里哪个按钮能按变了时才对齐（round9 PR-6：原来每次轮询提交都排一个 rAF，lite 下每秒多 4 个，超过 12 次 / 秒的预算）。
  // 外层的 hidden / inert（切页、层）由 nav:change 和 SKIP.watch 的祖先观察管
  const sk = [...e.ctl.querySelectorAll('button')].map(b => (b.hidden ? 'h' : '') + (b.disabled ? 'd' : '') + '.').join('');
  if (W.SKIP && sk !== ST.skipKey) { ST.skipKey = sk; SKIP.later(); }
  if (STAGE.fx.commit) try { STAGE.fx.commit(m, prev); } catch (err) { console.error(err); }
  return nPlay;
}

// ---------- 进度、时间标签避让（MOTION-DESIGN §2 第 10 条，静态 PR 就要做） ----------
// 播放头时间永远完整显示：丝绸以播放头为中心，海报在播放头右边 10px（右边放不下翻到左边）；钳在 [0, W − 标签宽]。
// 两端固定标签和播放头时间（或播放头本身，线结半径 8px）间距 < 8px 时让位（.st-yield，只在交叠状态变化那一刻切类名）。
// 同一处只有一个时间读数；标签宽只在文字变了时量。
const GAP = 8, KNOT = 8, POSTER_DX = 10;
// how：'text' = 提交里只写字和读屏值（不读布局）；'place' = 提交之后摆位置（要量才量）；省略 = rAF 里逐帧跟进度
function progress(now, how) {
  const e = ST.el, m = ST.last; if (!e || !m || !m.playing) return;
  // MUSIC.onState 换了歌、还没调到 commit 的那一段（markPlaying → flowKick 同步补画一帧 → 这里）：MUSIC 的位置已经是新歌的，舞台还是旧的那一套——不写，
  //   等 commit 照新的写（不然旧的那一套上会先写进新歌的位置：还剩 2:50 → 3:15、播放头跳到 0:05；test_stage_seen）
  if (W.MUSIC && MUSIC.waveId && MUSIC.waveId() !== ST.seen) return;
  let pos = W.MUSIC && MUSIC.curPos ? MUSIC.curPos(now) : 0; const dur = m.dur;
  // pr6c：换歌不再有「已播放的那段退回」的显示位置（评审 landing-pr6b-motion 必修 1：读起来像旧歌在倒带）——提交那一帧就是新歌的真位置
  const txt = dur > 0 ? mmss(pos) : '';
  ST.k = dur > 0 ? Math.max(0, Math.min(1, pos / dur)) : NaN;
  if (e.tp.textContent !== txt || how === 'text') {
    setT(e.tp, txt);
    const card = e.cards[m.playing];                                   // 「还剩 m:ss」跟时间读数同一刻换（每秒一次）
    // 还剩 = 总长读数 − 已放读数（两个都是向下取整的整秒；3:20 − 1:14 = 2:06，PR 171 评审 bug 13：原来 dur − pos 再取整少 1 秒）
    if (card) { const left = dur > 0 ? tr('st_left', {t: mmss(Math.max(0, Math.floor(dur) - Math.floor(pos)))}) : ''; setT(card.rem, left); setH(card.rem, !left); }
    setA(e.wave, 'aria-valuemax', dur > 0 ? Math.floor(dur) : null); setA(e.wave, 'aria-valuenow', dur > 0 ? Math.floor(pos) : null);
    setA(e.wave, 'aria-valuetext', dur > 0 ? mmss(pos) + ' / ' + mmss(dur) : null);
  }
  if (how === 'text') return;
  const W0 = ST.waveW; if (!(W0 > 0) || !(dur > 0)) { setH(e.ph, true); clipPlayed(e, -1, 0); return; }
  setH(e.ph, false);
  const tw = ST.tw, tk = [txt.length, e.t0.textContent, e.t1.textContent, look(), document.documentElement.lang || ''].join('|');
  if (tw.key !== tk) { tw.key = tk; tw.w = e.tp.offsetWidth; tw.w0 = e.t0.offsetWidth; tw.w1 = e.t1.offsetWidth; }
  const px = Math.max(0, Math.min(W0, pos / dur * W0));
  let x;
  if (look() === 'poster') { x = px + POSTER_DX; if (x + tw.w > W0) x = px - POSTER_DX - tw.w; }
  else x = px - tw.w / 2;
  x = Math.round(Math.max(0, Math.min(W0 - tw.w, x)));
  if (e.tp._x !== x) { e.tp._x = x; e.tp.style.transform = `translateX(${x}px)`; }
  const hx = Math.round(px * 2) / 2;                                   // 播放头：和时间标签同一个 px（半像素对齐，transform 不触发排版）
  if (e.ph._x !== hx) { e.ph._x = hx; e.ph.style.transform = `translateX(${hx}px)`; }
  clipPlayed(e, hx, W0);
  const kk = Math.round(pos / dur * 500) / 500;                        // 播放键的进度环（丝绸）：和播放头同一个进度，0.2% 一档（1312 宽下 < 3px）
  if (e.pp._k !== kk) { e.pp._k = kk; e.pp.style.setProperty('--st-k', kk); }
  const near = (a0, a1) => !(x + tw.w + GAP <= a0 || a1 + GAP <= x) || (px + KNOT + GAP > a0 && px - KNOT - GAP < a1);
  const y0 = near(0, tw.w0), y1 = near(W0 - tw.w1, W0);
  if (e.t0.classList.contains('st-yield') !== y0) e.t0.classList.toggle('st-yield', y0);
  if (e.t1.classList.contains('st-yield') !== y1) e.t1.classList.toggle('st-yield', y1);
}
// 卡片名字、垂旗上的歌名、舞台歌名放不下（LANDING-PLAN §3 通用规则，沿用 round7 fitSong）：先缩字，最小到 max(14px, 0.74 × 原字号)，还放不下才省略
// （title 里已经是全文）。先清掉上次写的字号、读一遍布局（一次强制排版）、再一起写；key 不变（每秒的轮询提交）什么都不做。经典外观没有新骨架，不走这里
const FIT = {key: '', n: 0};
function fitText() {
  const e = ST.el; if (!e) return;
  const els = [...e.lg.querySelectorAll('.lg-name, .lg-now'), e.nxv, e.nsk, e.nsv, e.nsw];   // round9 PR-5：下一首、下一站三行也先缩字再省略（960 / 720 档、日文）
  const key = [look(), document.documentElement.lang || '', innerWidth, innerHeight, e.title.textContent, e.meta.textContent, e.sk.textContent,
    ...els.map(x => x.textContent + ':' + (x.closest('.lg-card') || {dataset: {}}).dataset.state + (x.hidden ? '-' : '')), e.st.dataset.state].join('|');
  if (key === FIT.key) return;
  FIT.key = key; FIT.n++;
  for (const x of [...els, e.title]) if (x.style.fontSize) x.style.fontSize = '';
  e.title.classList.remove('st-clip');
  for (const c of e.lg.querySelectorAll('.lg-norem')) c.classList.remove('lg-norem');
  e.ctl.classList.remove('st-vnc', 'st-nsx');
  e.nsw.classList.remove('st-wrap'); e.nxv.classList.remove('st-wrap');
  if (e.meta.style.fontSize) e.meta.style.fontSize = '';
  e.meta.classList.remove('st-m2');
  if (!look()) return;
  // 最小字号：主文字 max(14px, 0.74×)；本来就小于 14px 的小字（垂旗上的歌名）最小到 0.86×，不低于 --fs-sm
  const floor = b => (b >= 14 ? Math.max(14, .74 * b) : Math.max(12, .86 * b)), over = x => x.scrollWidth > x.clientWidth && x.clientWidth > 0;
  // round9 PR-5：下一站第三行（为什么 / 跳过了谁）缩到最小字号也放不下：先让音量条窄一档给它让宽（.st-nsx），还不够才缩字 / 折行
  if (over(e.nsw)) { const b = parseFloat(getComputedStyle(e.nsw).fontSize); if (b * e.nsw.clientWidth / e.nsw.scrollWidth < floor(b)) e.ctl.classList.add('st-nsx'); }
  // round9 PR-5：音量条（左格靠右，宽度随左格）放不下喇叭 +「音量」+ 滑轨（≥ 96）+ 百分比：先收「音量」小字
  const vol = e.ctl.querySelector('.ms-vol'), vtr = vol && vol.querySelector('.ms-vtr'), vpc = vol && vol.querySelector('.ms-vpct');
  if (vtr && vpc && vol.offsetWidth > 60) {
    const vr = vol.getBoundingClientRect(), tr = vtr.getBoundingClientRect(), pr = vpc.getBoundingClientRect();
    if (pr.right > vr.right + .5 || tr.right > pr.left + .5 || tr.width < 96) e.ctl.classList.add('st-vnc');
  }
  // 垂旗第二行（歌名 · 还剩 m:ss）放不下：先收掉「还剩」（舞台上的时间读数还在），歌名占整行
  const pn = e.lg.querySelector('.lg-card[data-state=playing] .lg-now');
  if (pn && !pn.hidden && pn.scrollWidth > pn.clientWidth) pn.closest('.lg-card').classList.add('lg-norem');
  const out = [];
  for (const x of els) {
    const cw = x.clientWidth, sw = x.scrollWidth; if (!(cw > 0) || sw <= cw) continue;
    const b = parseFloat(getComputedStyle(x).fontSize), f = Math.floor(b * cw / sw * 2) / 2; out.push([x, Math.max(floor(b), f)]);
    if ((x === e.nsw || x === e.nxv) && f < floor(b)) x.classList.add('st-wrap');   // 下一站第三行（原因）、下一首的歌名不省略：缩到最小还放不下才折行
  }
  // round9 PR-5：下半屏整行放不下（列宽按最宽的名字定，日文长名字 / 960 / 720 档）：所有卡片名一起按比例缩，最小到同一条 floor；
  // 每轮先写字号再量一次整行（最多 4 轮；只在 key 变了时走）。缩到底还放不下才轮到下面单张的省略
  // 量法：各组右边缘 vs 下半屏内容区右边缘（组溢出到内边距里时 scrollWidth 不一定变大）
  const lg = e.lg, names = els.filter(x => x.classList.contains('lg-name'));
  const lgOver = () => {
    const r = lg.getBoundingClientRect(), cs = getComputedStyle(lg), right = r.left + lg.clientWidth - parseFloat(cs.paddingRight);
    let far = -Infinity; for (const g of lg.children) far = Math.max(far, g.getBoundingClientRect().right);
    const inner = right - r.left - parseFloat(cs.paddingLeft);
    return {over: far - right, inner};
  };
  const nb = names.map(x => parseFloat(getComputedStyle(x).fontSize));   // 缩之前的字号（两步共用的下限按它算）
  let o = names.length ? lgOver() : {over: 0};
  if (o.over > .5 && pn && !pn.hidden) { pn.closest('.lg-card').classList.add('lg-norem'); o = lgOver(); }   // 先收掉垂旗上的「还剩」（舞台上有时间读数），再缩名字
  if (o.over > .5) {                                                   // 二分找最大的缩放比（6 轮，每轮写一次字号、量一次）
    const base = names.map(x => parseFloat(getComputedStyle(x).fontSize)), put = f => names.forEach((x, j) => { x.style.fontSize = Math.max(floor(base[j]), Math.floor(base[j] * f * 2) / 2) + 'px'; });
    let lo = .5, hi = 1;
    for (let i = 0; i < 6; i++) { const mid = (lo + hi) / 2; put(mid); if (lgOver().over > .5) hi = mid; else lo = mid; }
    put(lo);
  }
  let clip = false;
  if (!e.song.hidden) {
    const room = e.song.clientWidth, tw = e.title.scrollWidth;
    if (room > 0 && tw > room) { const b = parseFloat(getComputedStyle(e.title).fontSize), f = Math.floor(b * room / tw * 2) / 2; out.push([e.title, Math.max(floor(b), f)]); clip = f < floor(b); }
  }
  // round9 PR-7：外观可以让信息行（歌单 · BPM · 游戏声）先缩字，最小到 looks[外观].metaMin px，还放不下再折成两行（.st-m2），不省略
  // （海报右栏只有 252–536px 宽，英文 / 日文一行放不下）。没设 metaMin 的外观（丝绸）不走这里，照旧
  const mm = (STAGE.looks[look()] || {}).metaMin;
  let m2 = false;
  if (mm && !e.song.hidden && !e.meta.hidden) {
    const cw = e.meta.clientWidth, sw = e.meta.scrollWidth;
    if (cw > 0 && sw > cw) { const b = parseFloat(getComputedStyle(e.meta).fontSize), f = Math.floor(b * cw / sw * 2) / 2; if (f >= mm) out.push([e.meta, f]); else m2 = true; }
  }
  for (const [x, f] of out) x.style.fontSize = f + 'px';
  actClear(names, nb, floor);
  if (clip) e.title.classList.add('st-clip');
  if (m2) e.meta.classList.add('st-m2');
}
// PR-8c（评审 pr8b：1280 圆钮要回到 28px）：外观设了 looks[外观].actClear = N 时，卡名每个字的字框到自己那块的圆钮 ≥ N px（竖着叠在块里：名字一行在上、圆钮贴底）。
// 不够就所有卡名一起按同一个比例缩（同上面整行放不下的缩法，字号一致），二分找最大的比例，最小到同一条 floor；缩到底还不够就停在 floor（测试量得出）。
// 只在 fitText 的 key 变了时走；每轮写一次字号、量一次（逐字 Range，同 test_poster_static 的量法）
function actClear(names, nb, floor) {
  const need = (STAGE.looks[look()] || {}).actClear; if (!(need > 0) || !names.length) return;
  const gap = () => {
    let m = Infinity;
    for (const n of names) {
      const c = n.closest('.lg-card'), a = c && c.querySelector('.lg-act'); if (!a || a.hidden || c.dataset.state === 'empty') continue;
      const q = a.getBoundingClientRect(); if (!(q.width > 0)) continue;
      const tw = document.createTreeWalker(n, NodeFilter.SHOW_TEXT); let t;
      while ((t = tw.nextNode())) for (let i = 0; i < t.length; i++) {
        if (/\s/.test(t.data[i])) continue;
        const rg = document.createRange(); rg.setStart(t, i); rg.setEnd(t, i + 1); const p = rg.getBoundingClientRect(); if (!(p.width > 0)) continue;
        const dx = Math.max(q.left - p.right, p.left - q.right, 0), dy = Math.max(q.top - p.bottom, p.top - q.bottom, 0);
        m = Math.min(m, (dx > 0 || dy > 0) ? Math.hypot(dx, dy) : -1);
      }
    }
    return m;
  };
  if (gap() >= need) return;
  const cur = names.map(x => parseFloat(getComputedStyle(x).fontSize));
  const put = f => names.forEach((x, j) => { x.style.fontSize = Math.max(floor(nb[j]), Math.floor(cur[j] * f * 2) / 2) + 'px'; });
  let lo = .5, hi = 1;
  for (let i = 0; i < 6; i++) { const mid = (lo + hi) / 2; put(mid); if (gap() >= need) lo = mid; else hi = mid; }
  put(lo);
}
// 外观的「已播放」那一层（丝绸 .st-cvp，silk.js 挂在 ST.el.cvp）：右边裁到播放头那个 px。hx < 0 = 没有进度（不知道总长）→ 整条算已播放（同画法里的 ind）
function clipPlayed(e, hx, W0) {
  const c = e.cvp; if (!c) return;
  const v = hx < 0 ? 'none' : `inset(0 ${Math.max(0, W0 - hx)}px 0 0)`;
  if (c._clip !== v) { c._clip = v; c.style.clipPath = v; }
}
function refit() { if (!ST.el || !ST.last) return; ST.fit.key = ''; commit(); }
// 波形画法：测试可以整个换掉 STAGE.draw；否则按外观找 STAGE.looks[外观].draw（丝绸 = silk.js）。live = full + 正在放（每帧真画），
// 其余（lite / off / 暂停 / 提交时补的一帧）由画法自己按进度、状态、尺寸判断要不要重画（PM 裁定 7：进度每走过半列才画，≤ 2 次 / 秒）
// 静态帧（提交——外观挂上时 onLook 里那次也是——、只变了高）：先让 music.js 按现在的宽度 / 状态备好柱数和静止柱高，再画（12-30：原来只画不备，off 档一直没有数据）
function still() { if (W.MUSIC && MUSIC.stageStill) MUSIC.stageStill(); paint(false); }
function paint(live) {
  // 逐帧画面在跑（full + 放歌，最近 200ms 内有过 live 帧）：轮询 / commit 补的静态帧不插进来，免得和动画帧交替（暂停、降档一来 stageLive 立刻变假，静态帧照补）
  if (live) ST.liveAt = performance.now();
  else if (W.MUSIC && MUSIC.stageLive && MUSIC.stageLive() && performance.now() - ST.liveAt < 200) return;
  const f = STAGE.draw || (STAGE.looks[look()] || {}).draw; if (!f || !ST.el || !W.MUSIC || !MUSIC.waveData) return;
  try { f(MUSIC.waveData(), {live, look: look(), k: ST.k, cv: ST.el.cv, playing: !!(ST.last && ST.last.playing)}); } catch (err) { console.error(err); }
}
// 页脚「管理场景」（经典功能对照表 A14）：新外观 + 在配乐页时才显示；经典里它在主角条上
function footSync() {
  const b = document.getElementById('ft-manage'); if (!b) return;
  const on = !!ST.el && !!look() && (!W.NAV || NAV.page === 'music');
  if (b.hidden === on) b.hidden = !on;
}

// ---------- round9 PR-5：「播放列表」「本局」弹层（经典功能对照表 B1 / B2） ----------
// 内容就是经典右栏里的那两份（music.js 的 #ms-queue / #ms-game：点一行跳过去、↑↓ Home End、单一 Tab 位、放不了的行写原因、本局时间轴），
// 打开时整块搬进 #st-pop，关上放回原处——不另写一份跳歌逻辑。非模态：按钮 aria-expanded；Esc / 点弹层外 / 再点按钮 = 关，焦点在弹层里时还回按钮。
// 「本局」的标签行：「本局时间轴」+「N 个场景」（段数 = 经典那份时间轴的段数，折掉的也算）
function popHead() {
  const e = ST.el, n = e.pop.querySelectorAll('.ms-seg').length;
  setT(e.popk, tr('ms_game_tip')); setT(e.popn, n ? tr('st_game_n', {n}) : '');
}
// 弹层往上开、贴着自己的按钮（左沿对齐按钮，放不下再往左挪，不出舞台内容区），底边停在波形（连同播放头伸出的竖线）上面：
// 不盖波形、不盖三个时间标签（PR-5 评审：1440 下盖住了右段波形和「3:20」）。歌名行在同一列时再往上躲开它，
// 躲开后剩下的高度放不下内容（720 档的播放列表）才退回只躲波形。只在开着、且内容 / 尺寸变了时量（popKey）
const POP_GAP = 8;
function popPlace() {
  const e = ST.el; if (!e || !ST.pop || e.pop.hidden) return;
  const b = ST.pop === 'q' ? e.ql : e.gl;
  const key = [ST.pop, e.pop.textContent, ST.nameW, ST.waveW, innerWidth, innerHeight, e.song.textContent, e.msg.textContent, look()].join('\u0001');
  if (key === ST.popKey) return;
  ST.popKey = key;
  const ps = e.pop.style;
  ps.removeProperty('--pop-x'); ps.removeProperty('--pop-b'); ps.removeProperty('--pop-h'); ps.removeProperty('--pop-w');
  const R = n => n.getBoundingClientRect(), sr = R(e.st), wr = R(e.wave), br = R(b);
  if (!wr.width || !br.width) return;
  const vis = n => !n.hidden && !n.closest('[hidden]') && n.getClientRects().length > 0;
  const ink = vis(e.ph) ? Math.min(wr.top, R(e.ph).top) : wr.top;      // 播放头的竖线在画布上方伸出一截
  const top0 = sr.top + POP_GAP, maxW = wr.width;
  ps.setProperty('--pop-w', maxW + 'px');
  const w = Math.min(e.pop.offsetWidth, maxW), hNat = e.pop.scrollHeight;
  let x = Math.max(wr.left, Math.min(br.left, wr.right - w));
  let bot = ink - POP_GAP;
  const line = [e.song, e.msg].find(vis);
  if (line) {
    const lr = R(line), hit = lr.left < x + w && x < lr.right && lr.bottom > bot - Math.min(hNat, bot - top0);
    const up = lr.top - POP_GAP;
    if (hit && lr.right + POP_GAP * 2 + w <= wr.right) x = Math.max(x, lr.right + POP_GAP * 2);   // 先往右挪一点躲开歌名行（仍贴着按钮这一列）
    else if (hit && up - top0 >= Math.min(hNat, 120)) bot = up;                                  // 挪不开：整个抬到歌名行上面
  }
  // 播放列表在 720 档：波形上面只剩一行多的高（一行歌 50px），是拿来点歌的长列表，退回原来的位置（播放控制正上方，压住波形，选完就关）；「本局」永远不压波形
  if (ST.pop === 'q' && bot - top0 < Math.min(hNat, 120)) bot = R(e.ctl).top - POP_GAP;
  ps.setProperty('--pop-x', (x - sr.left) + 'px');
  ps.setProperty('--pop-b', (sr.bottom - bot) + 'px');
  ps.setProperty('--pop-h', Math.max(0, bot - top0) + 'px');
}
function popOpen(k) {
  const e = ST.el; if (!e) return;
  const was = ST.pop, back = was && e.pop.contains(document.activeElement);
  if (was && W.MUSIC && MUSIC.popHome) MUSIC.popHome(was);
  ST.pop = '';
  const node = k && W.MUSIC && MUSIC.popNode ? MUSIC.popNode(k) : null;
  if (node) { e.pop.append(node); ST.pop = k; }
  if (ST.pop === 'g') popHead();
  setH(e.pop, !ST.pop); setD(e.pop, 'k', ST.pop); setH(e.poph, ST.pop !== 'g');
  ST.popKey = ''; popPlace();
  setA(e.pop, 'aria-label', ST.pop ? tr(ST.pop === 'q' ? 'q_title' : 'this_game') : null);
  setA(e.ql, 'aria-expanded', String(ST.pop === 'q')); setA(e.gl, 'aria-expanded', String(ST.pop === 'g'));
  if (ST.pop) {
    const to = ST.pop === 'q' ? (e.pop.querySelector('.ms-qr[tabindex="0"]') || e.pop.querySelector('.ms-qr')) : null;
    if (to) to.focus({preventScroll: true}); else { e.pop.tabIndex = -1; e.pop.focus({preventScroll: true}); }
  } else if (back || (was && (!document.activeElement || document.activeElement === document.body))) (was === 'q' ? e.ql : e.gl).focus({preventScroll: true});
}
document.addEventListener('keydown', ev => {
  if (ev.key !== 'Escape' || !ST.pop || !ST.el) return;
  const a = document.activeElement;
  if (!ST.el.pop.contains(a) && a !== ST.el.ql && a !== ST.el.gl) return;   // 焦点不在弹层 / 按钮上：Esc 归别处（模态框、选歌面板）
  ev.stopPropagation(); ev.preventDefault();
  const b = ST.pop === 'q' ? ST.el.ql : ST.el.gl; popOpen(''); b.focus({preventScroll: true});
}, true);
document.addEventListener('pointerdown', ev => {
  if (!ST.pop || !ST.el) return;
  const t = ev.target; if (ST.el.pop.contains(t) || ST.el.ql.contains(t) || ST.el.gl.contains(t)) return;
  const b = ST.pop === 'q' ? ST.el.ql : ST.el.gl, back = ST.el.pop.contains(document.activeElement);
  popOpen('');
  // popOpen 已经把焦点还给按钮，但紧跟着的 mousedown 点在空白处会把焦点清到 body：等这次按下处理完再看一眼，掉到 body 才拉回按钮（点在别的控件上 = 焦点归那个控件，不抢）
  if (back) setTimeout(() => { const a = document.activeElement; if ((!a || a === document.body) && b.isConnected && !b.hidden) b.focus({preventScroll: true}); }, 0);
}, true);

// ---------- 外观切换：只在 data-look 不为空时有新骨架 ----------
// LOOK.commit 在换 data-look 的同一帧、做焦点兜底之前调这里：新骨架先建好、经典藏起来，焦点才能落到 #stage 第一个按钮。
function onLook(v) {
  const main = $('#scr-music > main');
  if (v) {
    if (!main) return;
    for (const id of ['groups', 'rail']) { const n = document.getElementById(id); if (n && !n.hidden) { n.hidden = true; ST.hid.push(n); } }
    build(); commit();
    if (STAGE.looks[v] && STAGE.looks[v].mount) try { STAGE.looks[v].mount(ST.el); } catch (err) { console.error(err); }
    for (const k in STAGE.looks) if (k !== v && STAGE.looks[k].unmount) try { STAGE.looks[k].unmount(ST.el); } catch (err) { console.error(err); }
    // 外观挂上的图层（丝绸的已播放层）按现在的进度裁好、画好。只画、不再备数据：上面的 commit() 已经 still() 过（同样的波形盒宽 / 播放状态 / 档位，
    // mount / unmount / progress 都不改这些），再备一遍是同一份结果（12-31 变异：改成只画照样全绿，删掉）
    progress(performance.now(), 'place'); paint(false);
  } else if (ST.el) {
    popOpen('');                                                       // 搬进弹层的播放列表 / 本局先放回经典主角条
    for (const k in STAGE.looks) if (STAGE.looks[k].unmount) try { STAGE.looks[k].unmount(ST.el); } catch (err) { console.error(err); }
    if (W.MUSIC && MUSIC.volMount) MUSIC.volMount(null);              // 音量组件还给经典主角条
    if (W.MUSIC && MUSIC._WV) MUSIC._WV.w = 0;                       // 音浪柱数还给经典：waveFit 下次按经典画布的宽度重设、重新播种
    ST.el.root.remove(); ST.el = null; ST.skipKey = ''; ST.wid = null; ST.built = ''; ST.last = null; ST.fit.key = ''; ST.tw.key = '';
    for (const n of ST.hid.splice(0)) n.hidden = false;
    if (main && W.MUSIC) MUSIC.onCards();
  }
  footSync();
  if (W.SKIP) SKIP.later();
}

const STAGE = W.STAGE = {
  on: () => !!ST.el && !!look(),
  commit: () => (STAGE.on() ? commit() : 0),
  onCards() { if (STAGE.on()) { ST.fit.key = ''; commit(); } },
  onLook,
  model, nextStop, fitTitle: t => (ST.el ? fitTitle(t) : null),
  load: onLoad, pop: k => popOpen(k || ''),                            // round9 PR-5：场景表读取状态（index.html loadMoments）；弹层（测试用）
  // 共享时钟 / index.html 那一个 rAF 里调（music.js stageTick）：只写进度和时间标签；live = full + 正在放（音浪数据在 MUSIC._WV.h 里，画法挂 STAGE.draw）
  tick(now, live) { if (!STAGE.on()) return; progress(now); paint(!!live); },
  waveWidth: () => (ST.el ? ST.waveW : 0),
  _FIT: FIT,
  cardBtn: id => (STAGE.on() && ST.el.cards[id] ? ST.el.cards[id].nm : null),
  // 跳到播放控制（#skip-play）：新骨架里 #st-ctl 第一个看得见、能操作的控件
  skipTarget() {
    if (!STAGE.on()) return undefined;
    if ((W.NAV && NAV.page !== 'music') || ST.el.root.closest('[inert],[hidden]')) return null;
    return [...ST.el.ctl.querySelectorAll('button')].find(b => !b.hidden && !b.disabled && b.getClientRects().length && !b.closest('[inert],[hidden]')) || null;
  },
  // 动效挂钩（MOTION-DESIGN §10：M-PR 才往这里挂；这一版全空 = 状态变化全部瞬时）
  // pre(m, prev)：提交前（还是旧的那一套时）调；commit(m, prev)：提交之后调
  fx: {commit: null, pre: null},
  repaint: now => { if (STAGE.on()) paint(!!now && !!(W.MUSIC && MUSIC.stageLive && MUSIC.stageLive())); },   // 动效改了音浪门控（MO.G）：补画一帧（逐帧画面在跑时由 rAF 画，这里不插帧）；
  // pr6j：now = true（换场景 / 换歌提交那一刻）逐帧画面在跑也当场按新歌画一帧——提交帧就是新丝带的轮廓，不等下一个 rAF（和共享时钟谁先跑不定）
  reprogress: () => { if (STAGE.on()) progress(performance.now()); },  // 动效改了显示位置：补摆一次播放头 / 已播放 / 时间标签
  waveId: () => (ST.el && ST.wid != null ? ST.wid : null),               // pr6b：波形播种用的「已提交的那首」（music.js waveSeed）
  draw: null,
  looks: {},                                                           // round9 PR-4：各外观的 {draw, mount, unmount}（silk.js 挂 silk）
  _ST: ST,
};
document.addEventListener('nav:change', () => { footSync(); if (ST.pop) popOpen(''); if (STAGE.on() && W.SKIP) SKIP.later(); });
// 首帧：<head> 里已经按 ?look= / localStorage 套好 data-look；这里同步建出骨架（场景表回来后 onCards 再补卡片）
if (look()) onLook(look());
}
