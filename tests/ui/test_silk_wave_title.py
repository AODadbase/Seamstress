"""round9 PR-6 pr6j（PM 01-01 裁定，评审 ui-critic/reviews/landing-pr6i-motion.md 第 1、2 条）：丝绸舞台 song / press 的两处。
pr6k（评审 landing-pr6j-motion.md）：① 拿掉新丝带的 .3 预告轮廓（5/5 读成第二条波形）——任何一帧每张画布只描一条丝带；
② press 大字数据帧就露出一半（至少整个第一个字），前沿 10px 羽化遮罩（不是 clip-path 硬边），盒子上下放宽把投影包进来；
遗留 ④ 扫光收尾淡到静止亮度（不在走完那一帧一步掉回去）。
pr6l（评审 landing-pr6k-motion.md）：① press 大字改成逐字缝入（每个字一段遮罩、错开约 17ms；没缝到的部分以 TITLE_FLOOR 在，任何一帧字形完整；
前沿 / 字缝交界都是 ≥ 12px 的线性过渡；blue-white 投影带里没有竖直切边，逐像素量）；② 扫光亮头到右端后 ≤ 80ms 收完、整段 ≤ 240ms（数据帧 150ms 起 ≈ 380ms）；
③ 旧旗降到 .45，分两帧（.725 → .45）。
pr6m（评审 landing-pr6l-motion.md）：① press 大字去掉 .35 的「未缝区」（5/5 读成淡入 / 鬼影）——没缝到的部分完全透明，帧 0「小」≈ 70%、「龙」≈ 40%，
帧 3 静态；② 扫光亮头不再在右端减速挤成一团：针加速到巡航速度后匀速走，亮头整段冲出右边界被裁掉（边走边淡，一帧 ≤ .35），整段 ≈ --d-base。

① 数据帧波形塌成一条平线（5/5）：换歌 / 按下换场景的数据帧起，丝带一直是满亮、满高的一条（形状 --d-fast 从旧丝带变成新丝带，不在针前面收成 0 高、
   不退成 .6 的淡影）；pr6k 起不另描新形状的轮廓（屏上只有一条）；图形一帧的变化 ≤ .35。lite / off：数据帧就是终态。
② press 大标题硬切太平（5/5）：PM 放开这一条，只给按下换来的新大字——数据帧起屏上只有新字这一个节点（没有旧字、没有两套字），
   跟着缝旗的方向从左往右擦入（pr6k：羽化遮罩前沿 + translateX），单调、第 3 帧以内回到静态；其它字照旧数据帧硬切。lite / off：数据帧就是静态。

测试自己喂状态（轮询停住：OWN + STALL_POLL，同 test_c_motion），共享时钟冻结（__moManual / __moAdv）逐帧推，每帧先按同一虚拟时间补一次
index.html 那一个 rAF（MUSIC.tick），再推时钟。波形量的是两层画布（未播放 #st-cv + 已播放 .st-cvp，后者按 CSS clip-path 只算播放头左边）合成后的 alpha。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_stage_skeleton as SK  # noqa: E402
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
np = pytest.importorskip("numpy")

STEP = 1000 / 60
SWEEP_END = 2.5          # 遗留 ④：针走完（门控复位）前 4 帧里，两层画布平均 alpha（0–255）一帧变化的上限；pr6j 走完那一帧整段提亮一下没了 ≈ 6
OLD_HI = .45             # 遗留 ③：按下换场景时正在放的旧旗降到的透明度（silk_fx.js OLD_HI；pr6l .65 → .45）
OLD_MID = (1 + OLD_HI) / 2   # pr6l：pointerdown 那一帧先到一半（一帧 .275 ≤ .35），下一帧到 OLD_HI
TITLE_R0 = (.70, .40)    # pr6m：帧 0（数据帧）两个字各露出多少（遮罩在字的文字框里的平均透明度；silk_fx.js TITLE_LEAD .7、TITLE_LAG .6）
HEAD_LEN = 160           # pr6m：针后提亮那段的长度（CSS px，music.js 160 × d）
HEAD_TAIL = 80           # pr6l song ①：针 / 亮头走到波形右端（front ≥ 1）以后，这么久之内收完（ms）
SWEEP_DONE = 240         # pr6l：扫光从数据帧起整段结束（门控复位）的上限（ms；数据帧 150ms → ≈ 380ms）
DATA_AT = 9              # 第 9 帧（150ms）喂回话：按下 0ms、松手 100ms（同评审联系表）

FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; window.__vt = performance.now(); MUSIC.curPos = () => MUSIC._S.pos;"
          " document.querySelector('#flow').style.visibility = 'hidden'; document.activeElement && document.activeElement.blur(); }")
OWN = "() => { if (!window.__os) { window.__os = MUSIC.onState; MUSIC.onState = () => {}; } }"
STALL_POLL = """() => { if (window.__pollStalled !== undefined) return; window.__pollStalled = false; const a = api;
  api = (name, args) => name === 'state' ? (window.__pollStalled = true, new Promise(() => {})) : a(name, args); }"""
# pr6k：每张丝带画布（#st-cv / .st-cvp）每画一次（clearRect 起算）描了几次边——丝带 = 一次填充 + 一次描边；多描一道 = 屏上多了一条形状（pr6j 的预告轮廓）
STROKES = """() => { if (window.__sk) return; const P = CanvasRenderingContext2D.prototype, cr = P.clearRect, st = P.stroke, cur = new Map();
  const ours = c => c && (c.id === 'st-cv' || c.classList.contains('st-cvp'));
  window.__sk = {max: 0, paints: 0};
  P.clearRect = function (...a) { if (ours(this.canvas)) { cur.set(this.canvas, 0); __sk.paints++; } return cr.apply(this, a); };
  P.stroke = function (...a) { if (cur.has(this.canvas)) { const n = cur.get(this.canvas) + 1; cur.set(this.canvas, n); __sk.max = Math.max(__sk.max, n); } return st.apply(this, a); }; }"""
FEED = """(s) => { lastPhase = s.phase; lastLcu = !!s.lcu; lastGame = !!s.game; setText($('#phase'), phaseText()); window.__os(s); }"""
ADV = """async (ms) => { window.__vt += ms;
  if (MO.level() === 'full' && MUSIC._S.playing && !MUSIC._S.paused) MUSIC.tick(__vt, {energy: .62, pulse: .5, accent: '', once: false});
  await __moAdv(ms, ms); }"""
# 两层画布合成后的 alpha（2×2 下采样，0–255）；ext = 10–90% 宽度上每 4 列、alpha > .1 的行数（扣掉中线 ±3px）的中位数
CV = """() => { const a = document.querySelector('#st-cv'), b = document.querySelector('.st-cvp'), W = a.width, H = a.height;
  const da = a.getContext('2d').getImageData(0, 0, W, H).data, db = b && b.width === W ? b.getContext('2d').getImageData(0, 0, W, H).data : null;
  const cl = b ? /inset\\(0(?:px)? ([\\d.]+)px/.exec(b.style.clipPath || '') : null, sc = W / a.clientWidth;
  const hx = !b ? 0 : !b.style.clipPath || b.style.clipPath === 'none' ? W : W - (cl ? +cl[1] * sc : 0);
  const al = i => { const x = da[i] / 255, y = db && ((i >> 2) % W) < hx ? db[i] / 255 : 0; return x + y - x * y; };
  const cy = H >> 1, px = [], ext = [];
  for (let y = 0; y < H; y += 2) for (let x = 0; x < W; x += 2) px.push(Math.round(255 * al((y * W + x) * 4 + 3)));
  for (let x = Math.round(W * .1); x < W * .9; x += 4) { let n = 0; for (let y = 0; y < H; y++) if (Math.abs(y - cy) > 3 && al((y * W + x) * 4 + 3) > .1) n++; ext.push(n); }
  ext.sort((p, q) => p - q);
  const G = MO.G;
  const sk = window.__sk ? {max: __sk.max, paints: __sk.paints} : null; if (window.__sk) { __sk.max = 0; __sk.paints = 0; }
  return {px, ext: ext[ext.length >> 1], lo: G.lo || 0, x: G.x == null ? 1 : G.x, base: G.base, live: MO.TL.live('song') || MO.TL.live('scene'), track: STAGE._ST.last.track, sk}; }"""
# 大字：舞台上（#stage 里；顶栏芯片、下半屏卡片上的场景名是别的控件，量字的 .st-fit 不算）看得见、自己带着某段字的节点；大字的行内 translateX；
# pr6l：遮罩（mask-image 一条分段线性的横向渐变）按停点插值，每个字的文字框里量最小 / 平均 / 最大透明度（gl），整条曲线最陡处 slope（每 px）；第一个字的右沿 g1（比例）；
# 盒子（遮罩画得到的范围）上下离字的行盒多远（pt / pb）和大字投影伸出去多远（drop-shadow 的 y 偏移 ± 1.5 × 模糊半径：Chromium 高斯 σ = 半径 / 2，3σ 以内）；有没有 clip-path 硬边
TITLE = """([t0, t1]) => { const e = STAGE._ST.el, n = e.name;
  const vis = x => x.getClientRects().length > 0 && x.checkVisibility({opacityProperty: true, visibilityProperty: true});
  const own = x => [...x.childNodes].filter(t => t.nodeType === 3).map(t => t.data).join('').trim();
  const all = [...e.st.querySelectorAll('*')].filter(x => !x.closest('.st-fit') && vis(x));
  const m = /translateX\\(([-\\d.]+)px\\)/.exec(n.style.transform), mi = n.style.maskImage || n.style.webkitMaskImage || '';
  const rg = document.createRange(); rg.selectNodeContents(n); const r = rg.getBoundingClientRect(), b = n.getBoundingClientRect();
  const t = n.firstChild, r1 = document.createRange(); r1.setStart(t, 0); r1.setEnd(t, [...t.data][0].length);
  const st = [...mi.matchAll(/rgba?\\(0, 0, 0(?:, ([\\d.]+))?\\) ([-\\d.]+)px/g)].map(x => [+x[2], x[1] == null ? 1 : +x[1]]);
  const A = x => { if (!st.length) return 1; if (x <= st[0][0]) return st[0][1]; for (let i = 1; i < st.length; i++) if (x <= st[i][0]) { const [a, p] = st[i - 1], [c, q] = st[i]; return c > a ? p + (q - p) * (x - a) / (c - a) : q; } return st[st.length - 1][1]; };
  // pr6l：每个字（文字框）里遮罩的最小 / 平均 / 最大透明度；遮罩曲线最陡的地方（每 px 变多少）
  const gl = []; { let i = 0; for (const ch of t.data) { const q = document.createRange(); q.setStart(t, i); q.setEnd(t, i + ch.length); i += ch.length;
    const w = q.getBoundingClientRect(), a = w.left - b.left + 2, c = w.right - b.left - 2, v = []; for (let j = 0; j <= 40; j++) v.push(A(a + (c - a) * j / 40));
    gl.push({min: Math.min(...v), mean: v.reduce((x, y) => x + y, 0) / v.length, max: Math.max(...v)}); } }
  let slope = 0; for (let i = 1; i < st.length; i++) if (st[i][0] - st[i - 1][0] > 1e-3) slope = Math.max(slope, Math.abs(st[i][1] - st[i - 1][1]) / (st[i][0] - st[i - 1][0])); else if (st[i][1] !== st[i - 1][1]) slope = Infinity;
  const sh = /drop-shadow\\((?:rgba?\\([^)]*\\)\\s*)?([-\\d.]+)px\\s+([-\\d.]+)px\\s+([-\\d.]+)px/.exec(getComputedStyle(n).filter) || [0, 0, 0, 0];
  const l = r.left - b.left, props = ['transform', 'mask-image', '-webkit-mask-image', 'clip-path', 'padding-top', 'padding-bottom', 'margin-top', 'margin-bottom', 'background-size', 'background-position'];
  return {name: n.textContent, nNew: all.filter(x => own(x) === t1).length, nOld: all.filter(x => own(x) === t0).length,
    tx: m ? +m[1] : (n.style.transform ? NaN : 0), mask: !!mi, gl, slope,
    g1: (r1.getBoundingClientRect().right - r.left) / r.width, clip: n.style.clipPath,
    pt: r.top - b.top, pb: b.bottom - r.bottom, shUp: 1.5 * +sh[3] - +sh[2], shDn: +sh[2] + 1.5 * +sh[3], top: r.top,
    rest: props.every(p => !n.style.getPropertyValue(p)),
    song: e.song.textContent, songRest: !e.song.style.transform && !e.song.style.clipPath && !e.song.style.opacity,
    gh: document.querySelectorAll('.sx-gh').length}; }"""
ACTS = {   # 按的选择器, 回话（喂的状态：场景, 第几首）, 新大字
    "song": ("#st-sw", ("lobby", 1), "大厅"),
    "press": ("#lg-dragon .lg-act", ("dragon", 0), "小龙"),
    "scene": (None, ("dragon", 0), "小龙"),          # 系统自己换场景（没有按下）：只用于 ②「只放开 press」
}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def state(S, playing, song=0, pos=30):
    S.cur.update(playing=playing, song=SK.sid(playing, song), paused=False)
    d = dict(S.P.stub["state"]({})["data"])
    d["pos"] = pos
    return d


def setup(env, lv):
    S = SK.Stage(env, look="silk", motion=lv, playing="lobby")
    S.js(FREEZE)
    S.js(STROKES)
    S.js(OWN)
    S.js(STALL_POLL)
    S.P.p.wait_for_function("() => window.__pollStalled === true", timeout=5000)
    S.js(FEED, state(S, "lobby", 0, 30))                  # 轮询停住以后由测试提交「旧的那一套」：大厅第 1 首，播到 0:30
    for _ in range(6):
        S.js(ADV, STEP)
    return S


def run(env, lv, what, probe):
    """0 = pointerdown，100ms 松手，150ms（DATA_AT）喂后端回话（新歌从 0:00 起）。返回 (按下前, 每一帧, 落定, 数据帧下标)；帧 i = 推了 i 帧以后。"""
    sel, (sc, i), _ = ACTS[what]
    S = setup(env, lv)
    pre = probe(S)
    if sel:
        b = S.P.p.locator(sel).bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down()
    fr = [probe(S)]
    for k in range(1, 40):
        if sel and abs(k * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        S.js(ADV, STEP)
        if k == DATA_AT:
            S.js(FEED, state(S, sc, i, 0))                 # 回话到了：同一个任务里 onState → STAGE.commit（数据帧）
        fr.append(probe(S))
    for _ in range(40):
        S.js(ADV, STEP)
    end = probe(S)
    assert not S.js("() => MO.TL.live()"), "40 帧后还有时间轴在跑"
    S.close()
    return pre, fr, end, DATA_AT


def _alpha(x):
    return np.array(x["px"], dtype=float)


@pytest.mark.parametrize("what", ["song", "press"])
def test_wave_never_flat_after_data_frame(env, what):
    """① full：数据帧起每一帧丝带都在（10–90% 宽度上丝带高度的中位数 ≥ 落定的一半；旧做法数据帧后 6 帧只剩中线 ≈ .13）；
    数据帧就在变形（lo > 0），变形进度一帧 ≤ .35；两层画布合起来，一帧走了全程的多少 ≤ .35（图形的上限）；
    pr6k：任何一帧只有一条丝带——每张画布每画一次只描一次边（pr6j 的 .3 预告轮廓 = 第二次描边）；
    遗留 ④：扫光收尾淡到静止——针后提亮走完（门控复位）的前一帧，两层画布和落定的差 ≤ SWEEP_END（pr6j 走完前一帧还亮着一整段）；
    落定后门控清回去、画出来的和静态一样。"""
    pre, fr, end, c = run(env, "full", what, lambda S: S.js(CV))
    assert end["ext"] >= 8 and end["lo"] == 0 and end["x"] == 1 and not end["live"], {k: v for k, v in end.items() if k != "px"}
    assert pre["track"] != end["track"]
    data = fr[c]
    assert data["track"] == end["track"] and data["live"], "数据帧没提交 / 没起动效"
    assert data["lo"] > 0 and data["x"] < 1, (data["lo"], data["x"])                      # 数据帧就在变形（从旧形状起）
    sk = [(round(i * STEP), x["sk"]) for i, x in enumerate(fr[c:], c)]
    assert all(x and x["paints"] > 0 for _, x in sk), sk                                  # 每帧都真画了
    assert all(x["max"] == 1 for _, x in sk), sk                                           # 每张画布每画一次只描一条丝带（没有第二道轮廓）
    flat = [(round(i * STEP), x["ext"]) for i, x in enumerate(fr[c:], c) if x["ext"] < .5 * end["ext"]]
    assert not flat, (end["ext"], flat)                    # 没有一帧是平线 / 空的
    xs = [0] + [x["x"] for x in fr[c:]]
    assert max(b - a for a, b in zip(xs, xs[1:])) <= .35 + 1e-6, xs
    p0, p1 = _alpha(pre), _alpha(end)
    d = p1 - p0
    m = np.abs(d) > 12
    assert m.sum() > 500, m.sum()                          # 波形真的换了
    prog = [float(np.clip((_alpha(x) - p0)[m] / d[m], 0, 1).mean()) for x in fr[c - 1:]]
    jumps = [round(b - a, 3) for a, b in zip(prog, prog[1:])]
    assert max(jumps) <= .35, jumps
    k = next(i for i, x in enumerate(fr[c:], c) if x["base"] == 1)                       # 针走完、门控复位的那一帧
    mean = [round(float(_alpha(x).mean()), 2) for x in fr[k - 4:k + 1]]
    assert max(abs(b - a) for a, b in zip(mean, mean[1:])) <= SWEEP_END, mean              # 收尾几帧一帧的变化小：淡到静止，不是一步掉回去


SWEEP = """() => { const n = document.querySelector('.sx-nd');
  return {front: MO.G.front, hl: MO.G.hl == null ? 1 : MO.G.hl, base: MO.G.base, lo: MO.G.lo || 0, nd: n ? +getComputedStyle(n).opacity : 0}; }"""


@pytest.mark.parametrize("what", ["song", "press"])
def test_sweep_head_leaves_right_end_quickly(env, what):
    """pr6l（评审 landing-pr6k-motion song ①，第三轮：亮头在右端挂到 467–483ms）：针 / 亮头（针后提亮 = MO.G.hl，只在变形中 lo 时画）
    走到波形右端（front ≥ 1）以后 ≤ HEAD_TAIL 收完（针透明度 0、亮头不再画）；整段（门控复位 base = 1）从数据帧起 ≤ SWEEP_DONE；
    收尾每帧针透明度、亮头透明度变化 ≤ .35。pr6m：亮头不再停在右端淡，而是匀速冲出去（到右端时 hl ≈ .03），这条照旧成立。"""
    pre, fr, end, c = run(env, "full", what, lambda S: S.js(SWEEP))
    rows = [(i * STEP - c * STEP, x) for i, x in enumerate(fr[c:], c)]
    head = lambda x: max(x["nd"], x["hl"] if x["lo"] and x["base"] < 1 else 0)
    t_reach = next(t for t, x in rows if x["front"] >= 1)
    t_gone = next(t for t, x in rows if t >= t_reach and head(x) < .01)
    t_done = next(t for t, x in rows if x["base"] == 1)
    assert t_gone - t_reach <= HEAD_TAIL + 1, (t_reach, t_gone, [(round(t), head(x)) for t, x in rows])
    assert t_done <= SWEEP_DONE + 1, (t_done, [(round(t), x) for t, x in rows])
    hs = [head(x) for _, x in rows]
    assert max(abs(b - a) for a, b in zip(hs, hs[1:])) <= .35 + 1e-6, hs
    assert not end["lo"] and end["nd"] == 0 and end["base"] == 1


# pr6m：针后提亮（亮头）这一笔画在哪——#st-cv 上用「跨度 = HEAD_LEN × d 的横向渐变」填的那一次（music.js：createLinearGradient(gf − tl, 0, gf, 0)）；
# 每画一次（clearRect 起算）记下前沿 gf、透明度、画布宽和 d。测的是画出来的那一笔，和丝带此刻的形状 / 高低无关
HEAD = """() => { if (!window.__hd) { const P = CanvasRenderingContext2D.prototype, lg = P.createLinearGradient, fl = P.fill, cr = P.clearRect, gs = new WeakMap();
    window.__hd = {cur: null};
    P.createLinearGradient = function (x0, y0, x1, y1) { const g = lg.call(this, x0, y0, x1, y1); gs.set(g, [x0, x1, y0, y1]); return g; };
    P.clearRect = function (...a) { if (this.canvas && this.canvas.id === 'st-cv') __hd.cur = null; return cr.apply(this, a); };
    P.fill = function (...a) { const c = this.canvas, g = gs.get(this.fillStyle);
      if (c && c.id === 'st-cv' && g && g[2] === 0 && g[3] === 0) { const d = c.width / c.clientWidth;
        if (Math.abs(g[1] - g[0] - %d * d) < .5) __hd.cur = {gf: g[1], a: this.globalAlpha, W: c.width, d}; }
      return fl.apply(this, a); }; }
  const G = MO.G, h = __hd.cur; __hd.cur = null;
  return {h, front: G.front, base: G.base, lo: G.lo || 0, ww: STAGE._ST.waveW}; }""" % HEAD_LEN


def _head_vis(h, lo_x=None):
    """亮头这一笔落在画布里（或画布 [lo_x, W] 这一段里）的部分：(宽 px, 亮度 = 透明度 / .85 × 露出来的那段渐变面积 / 整段面积)。
    渐变：gf − tl 处 0 → gf − 40 × d 处满 → gf 处 0（music.js 变形中的写法）。"""
    if not h:
        return 0.0, 0.0
    d, gf, W = h["d"], h["gf"], h["W"]
    tl, soft = HEAD_LEN * d, 40 * d
    a, b = max(gf - tl, 0 if lo_x is None else lo_x), min(gf, W)
    if b <= a:
        return 0.0, 0.0
    xs = np.linspace(a, b, 200)
    prof = np.where(xs < gf - soft, (xs - (gf - tl)) / (tl - soft), (gf - xs) / soft).clip(0, 1)
    full = tl / 2
    return float(b - a) / d, float(h["a"] / .85 * np.trapezoid(prof, xs) / full)


@pytest.mark.parametrize("what", ["song", "press"])
def test_sweep_head_runs_out_past_right_edge(env, what):
    """pr6m（评审 landing-pr6l-motion song ①，4/5：亮头到右端「鼓成一团停两帧」——--ease-sew 收尾针几乎不动，亮头挤在右端原地淡）：
    量画出来的那一笔亮头（前沿 gf、透明度）——
    ① 不减速：亮头一帧走的距离到了最大（巡航）以后，直到冲出去都不再变小（≥ 最大的 95%；pr6l 到右端前后 33 → 18 → 7 → 0px / 帧）；
    ② 冲出右边界：还画着亮头的最后一帧，亮头最亮的那一点（gf − 40px）已经在画布右沿外面（被裁掉，不是在右端原地淡完）；
    ③ 右端那一段（最右 HEAD_LEN px）里亮头露出来的宽和亮度，从前沿到右端那一笔起每帧都不变大，最后为 0；
    ④ 亮头最亮以后（收尾），整笔露出来的亮度一帧变化 ≤ .35（图形的上限）。整段 ≤ SWEEP_DONE 仍由 test_sweep_head_leaves_right_end_quickly 管。"""
    pre, fr, end, c = run(env, "full", what, lambda S: S.js(HEAD))
    rows = [(round(i * STEP), x) for i, x in enumerate(fr[c:], c)]
    assert any(x["base"] == 1 for _, x in rows) and not end["h"], "扫光没走完 / 落定还画着亮头"
    n = next(j for j, (_, x) in enumerate(rows) if j and not x["h"])                             # 画面上亮头最后一笔之后那一帧（画面比门控晚一帧）
    hs = [x["h"] for _, x in rows[:n]]
    assert len(hs) >= 6 and all(hs), [(t, x["h"]) for t, x in rows[:n + 1]]
    gfs = [h["gf"] / h["d"] for h in hs]
    dv = [b - a for a, b in zip(gfs, gfs[1:])]
    m = int(np.argmax(dv))
    assert all(v >= .95 * dv[m] for v in dv[m:]), [round(v, 1) for v in dv]                    # ① 巡航以后不减速
    h = hs[-1]
    assert h["gf"] - 40 * h["d"] >= h["W"] + 20 * h["d"], (h, [round(g) for g in gfs])          # ② 最后一笔亮头最亮处已在右沿外（被裁掉）
    zone = [_head_vis(x, x["W"] - HEAD_LEN * x["d"]) for x in hs] + [(0.0, 0.0)]
    i0 = next(j for j, x in enumerate(hs) if x["gf"] >= x["W"])                                  # 亮头前沿到右端的那一笔起
    tail = zone[i0:]
    assert all(b[0] <= a[0] + .5 and b[1] <= a[1] + 1e-3 for a, b in zip(tail, tail[1:])), tail   # ③ 右端那一段不变大，最后到 0
    vis = [_head_vis(x)[1] for x in hs] + [0.0]
    p = int(np.argmax(vis))
    assert max(abs(b - a) for a, b in zip(vis[p:], vis[p + 1:])) <= .35 + 1e-6, [round(v, 3) for v in vis]   # ④ 收尾一帧 ≤ .35


@pytest.mark.parametrize("lv", ["lite", "off"])
@pytest.mark.parametrize("what", ["song", "press"])
def test_wave_lite_off_instant(env, lv, what):
    """① lite / off：没有装饰动效——数据帧画出来的就是落定的那一张（逐像素），门控一直是静止值。"""
    pre, fr, end, c = run(env, lv, what, lambda S: S.js(CV))
    assert fr[c]["track"] == end["track"] != pre["track"]
    for i, x in enumerate(fr[c:], c):
        assert x["lo"] == 0 and x["x"] == 1, (round(i * STEP), x["lo"], x["x"])
        assert x["px"] == end["px"], (lv, what, round(i * STEP), "数据帧起就该是终态")


def _title(what):
    t0 = "大厅"
    return lambda S: S.js(TITLE, [t0, ACTS[what][2]])


def test_press_title_directional_entrance(env):
    """② full press：数据帧之前屏上只有旧大字；数据帧起（帧 0–3）屏上恰好一个节点带着新大字、没有旧大字、没有 .sx-gh 副本；
    新大字从左往右进场：translateX 从负值单调升到 0，帧 0 还在进场（不是硬切），第 3 帧以内回到静态（不留行内样式）。
    pr6l（评审 landing-pr6k-motion press 0/5：150ms 只有整个「小」、167ms「龙」被竖着切掉一半读成「小才」、10px 羽化仍读成硬边）：逐字缝入——
    每个字缝的进度单调；遮罩曲线最陡 ≤ .06 / px（从底到满至少 ≈ 11px，羽化 24px、字缝交界 12px；10px 硬羽化 = .1）；没有 clip-path 硬边；
    pr6m（评审 landing-pr6l-motion press 1/5：.35 的未缝区读成淡入 / 鬼影 / 第二份标题）：没缝到的部分完全透明——还没缝完的字，文字框里遮罩的最小值 = 0
    （pr6l 是 .35）；帧 0 两个字露出 ≈ TITLE_R0（「小」≈ 70%、「龙」≈ 40%：第一个字过半、后面的字错开落后）；第 3 帧静态。
    进场的每一帧遮罩画得到的盒子上下都包住大字的投影。其它字（歌名行）照旧数据帧硬切。"""
    pre, fr, end, c = run(env, "full", "press", _title("press"))
    assert pre["name"] == "大厅" and pre["nOld"] == 1 and pre["nNew"] == 0, pre
    for i, x in enumerate(fr[:c]):
        assert x["name"] == "大厅" and x["nOld"] == 1 and x["nNew"] == 0 and x["rest"], (round(i * STEP), x)
    seg = fr[c:c + 4]
    for j, x in enumerate(seg):
        assert x["name"] == "小龙" and x["nNew"] == 1 and x["nOld"] == 0 and x["gh"] == 0, (j, x)   # 只有新字这一个节点
        assert x["song"] == end["song"] and x["songRest"], (j, x)                                   # 其它字数据帧硬切
        assert not x["clip"], (j, x)                                                                 # 没有 clip-path 硬边
        assert abs(x["top"] - end["top"]) < .5, (j, x["top"], end["top"])                            # 放宽盒子不挪字
    f0 = seg[0]
    assert f0["mask"] and f0["tx"] < 0 and len(f0["gl"]) == 2, f0                                  # 帧 0 在进场
    g0, g1 = f0["gl"]
    assert abs(g0["mean"] - TITLE_R0[0]) <= .07 and abs(g1["mean"] - TITLE_R0[1]) <= .07, f0["gl"]      # 帧 0：「小」≈ 70%、「龙」≈ 40%
    assert g0["mean"] - .2 > g1["mean"] and g0["max"] > .99 and g1["max"] > .99, f0["gl"]              # 第一个字明显在前（错开），两个字都已起针
    ms = [x for x in seg if x["mask"]]
    assert g0["min"] <= 1e-3 and g1["min"] <= 1e-3, f0["gl"]                                     # 帧 0 两个字没缝到的部分完全透明（没有 .35 的鬼影）
    und = [(j, min(x["gl"], key=lambda g: g["mean"])) for j, x in enumerate(ms)]
    assert all(g["min"] <= 1e-3 for _, g in und if g["mean"] < .95), und                           # 之后每帧：还没缝完的那个字，没缝到的部分也是 0
    assert all(x["slope"] <= .06 for x in ms), [x["slope"] for x in ms]                            # 没有窄于 ≈ 11px 的过渡
    assert all(x["pt"] >= x["shUp"] and x["pb"] >= x["shDn"] > 0 for x in ms), [(x["pt"], x["pb"], x["shUp"], x["shDn"]) for x in ms]   # 盒子包住投影
    for i in range(2):                                                                             # 每个字单调缝入
        mv = [x["gl"][i]["mean"] if x["mask"] else 1 for x in seg]
        assert all(b >= a - 1e-6 for a, b in zip(mv, mv[1:])), (i, mv)
    assert all(x["tx"] <= 0 for x in seg), seg                                                   # 只从左边来、不越过终位（不回弹）
    txs = [x["tx"] for x in seg]
    assert all(b >= a for a, b in zip(txs, txs[1:])), txs
    assert seg[3]["rest"], seg[3]                                                                # 第 3 帧（帧 0 起算）静态
    k = next(j for j, x in enumerate(seg) if x["rest"])
    assert all(x["rest"] and x["name"] == "小龙" and x["nNew"] == 1 and x["nOld"] == 0 for x in fr[c + k:]), "回到静态以后又动了"
    assert end["rest"] and end["nNew"] == 1


# pr6l：blue-white 上只留大字（舞台里其它东西 visibility: hidden，静止的底色照旧），截字形下面那条只有投影的带
ISO = """() => { if (document.querySelector('#__iso')) return; const s = document.createElement('style'); s.id = '__iso';
  s.textContent = '#stage * {visibility:hidden !important} #st-name {visibility:visible !important}'; document.head.append(s); }"""
NAMEBOX = """() => { const rg = document.createRange(); rg.selectNodeContents(STAGE._ST.el.name); const q = rg.getBoundingClientRect();
  return {x: Math.round(q.left - 60), y: Math.round(q.top - 50), width: Math.round(q.width + 120), height: Math.round(q.height + 110)}; }"""


def test_press_title_shadow_not_cut_blue_white(env):
    """pr6l（评审 landing-pr6k-motion：blue-white 的投影仍是一块被竖直切断的矩形，4/5）：逐像素——blue-white、只留大字，
    字形下面 3–35px 那条只有投影的带里，进场每一帧横向隔 3px 的亮度差 ≤ 7（落定 ≈ 2；pr6k 的 10px 羽化遮罩切过投影 = 11–12）。"""
    import io
    from PIL import Image
    o = SK.Stage.__init__

    def init(self, *a, **kw):
        kw.setdefault("theme", "blue-white")
        o(self, *a, **kw)
    SK.Stage.__init__ = init
    try:
        shots = []

        def probe(S):
            S.js(ISO)
            shots.append(np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=S.js(NAMEBOX)))).convert("L"), dtype=float))
            return S.js("() => !!STAGE._ST.el.name.style.maskImage")
        pre, fr, end, c = run(env, "full", "press", probe)
    finally:
        SK.Stage.__init__ = o
    rest = shots[-1]
    ink = np.where((rest < 110).any(axis=1))[0]
    assert len(ink), "落定帧里没找到字"
    band = slice(ink.max() + 3, ink.max() + 35)
    d3 = lambda a: float(np.abs(a[band][:, 3:] - a[band][:, :-3]).max())
    seg = [(round(i * STEP), d3(shots[1 + i])) for i in range(c, c + 4) if fr[i] and shots[1 + i].shape == rest.shape]
    assert any(fr[c:c + 4]) and seg, fr[c:c + 4]
    assert d3(rest) <= 3, d3(rest)
    assert max(v for _, v in seg) <= 7, (seg, d3(rest))


@pytest.mark.parametrize("lv", ["lite", "off"])
def test_press_title_lite_off_hard_cut(env, lv):
    """② lite / off：没有进场，数据帧新大字就在静态位置（没有行内 transform / clip-path），屏上只有它一个。"""
    pre, fr, end, c = run(env, lv, "press", _title("press"))
    assert all(x["rest"] and x["nOld"] == 1 and x["nNew"] == 0 for x in fr[:c])
    for i, x in enumerate(fr[c:], c):
        assert x["name"] == "小龙" and x["rest"] and x["nNew"] == 1 and x["nOld"] == 0, (round(i * STEP), x)


@pytest.mark.parametrize("what", ["song", "scene"])
def test_title_hard_cut_without_press(env, what):
    """② 只放开 press：换歌（大字不换）、系统自己换场景（大字换了，但没有按下），大字都没有任何行内进场样式，数据帧硬切。"""
    pre, fr, end, c = run(env, "full", what, _title(what))
    want = ACTS[what][2]
    assert all(x["rest"] for x in fr), [x for x in fr if not x["rest"]][:2]
    assert all(x["name"] == want and x["nNew"] == 1 for x in fr[c:]), fr[c]


OLDFLAG = """() => { const c = document.querySelector('#lg-lobby'), cs = getComputedStyle(c, '::after');
  return {o: +cs.opacity, sc: cs.scale, hi: c.style.getPropertyValue('--sx-hi'), st: c.dataset.state, pend: MO.TL.live('pend')}; }"""


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_press_old_flag_dims_then_restores_without_reply(env, lv):
    """遗留 ③（pr6k；pr6l 降到 .45、分两帧 .725 → .45）：按别的卡换场景，pointerdown 那一帧正在放的旧旗降一档（透明度 OLD_HI，形状不动）；后端一直不回话（轮询停住）：
    --d-hold 后跟着等回话的标记回满（一帧变化 ≤ .35），走完卡上不留行内变量。off：一直不动。"""
    S = setup(env, lv)
    pre = S.js(OLDFLAG)
    assert pre["st"] == "playing" and pre["o"] == 1 and not pre["hi"], pre
    b = S.P.p.locator("#lg-dragon .lg-act").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    fr = [S.js(OLDFLAG)]
    for k in range(1, 150):
        if abs(k * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        S.js(ADV, STEP)
        fr.append(S.js(OLDFLAG))
    S.close()
    os_ = [x["o"] for x in fr]
    assert all(x["st"] == "playing" and x["sc"] == pre["sc"] for x in fr), fr[:3]                  # 没提交、形状不动
    if lv == "off":
        assert all(o == 1 and not x["hi"] for o, x in zip(os_, fr)), os_
        return
    assert abs(os_[0] - OLD_MID) < 1e-3 and abs(os_[1] - OLD_HI) < 1e-3, os_[:3]                  # pr6l：按下那一帧到一半、下一帧到 .45（分两帧）
    assert max(abs(b_ - a) for a, b_ in zip([1] + os_, os_)) <= .35 + 1e-6, os_                     # 一帧变化 ≤ .35
    assert all(abs(o - OLD_HI) < 1e-3 for o in os_[1:int(1500 / STEP)]), os_                        # 等回话期间一直是这一档
    assert os_[-1] == 1 and not fr[-1]["hi"] and not fr[-1]["pend"], fr[-1]                          # 没回话：回满、不留行内变量
    assert all(b_ >= a - 1e-6 for a, b_ in zip(os_[1:], os_[2:])), os_                              # 到 .45 以后只往回走

