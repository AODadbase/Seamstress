"""round9 PR-6 pr6j（PM 01-01 裁定，评审 ui-critic/reviews/landing-pr6i-motion.md 第 1 条）：丝绸舞台 song / press 的波形和扫光。
pr6k（评审 landing-pr6j-motion.md）：拿掉新丝带的 .3 预告轮廓（5/5 读成第二条波形）——任何一帧每张画布只描一条丝带；
遗留 ④ 扫光收尾淡到静止亮度（不在走完那一帧一步掉回去）。
pr6l（评审 landing-pr6k-motion.md）：扫光亮头到右端后 ≤ 80ms 收完、整段 ≤ 240ms（数据帧 150ms 起 ≈ 380ms）；旧旗降到 .45，分两帧（.725 → .45）。
pr6m（评审 landing-pr6l-motion.md）：扫光亮头不再在右端减速挤成一团：针加速到巡航速度后匀速走，亮头整段冲出右边界被裁掉（边走边淡，一帧 ≤ .35），整段 ≈ --d-base。
titleslide（PM 01-02）：扫光亮头满亮冲出右边界——被画布边界裁掉属于位置变化，不受「一帧 ≤ .35」管；画布里面的亮度变化照旧受限
（亮头的透明度整趟不变，test_sweep_head_runs_out_past_right_edge ④⑤ 钉住「豁免只给边界裁切」）。大字在 full + 换场景时多一个 translateX 进场（test_silk_title_slide.py），
这里的 test_title_hard_cut_contract 对那两格只放开 translateX。
pr6n（PM 裁定拆开合并，评审 landing-pr6m-motion.md：press 标题第五轮没过）：press 大字的进场整段拿掉、另开一项——大字和 origin/main 一样数据帧硬切
（test_title_hard_cut_contract 逐帧钉住：数据帧之前只有旧字、数据帧起只有新字，没有行内 transform / mask / clip-path / 透明度，位置不动）；
「换一首」按下的针眼（.sx-eye）和亮边不再压在字上（test_press_eye_off_label，评审累计三轮）。

① 数据帧波形塌成一条平线（5/5）：换歌 / 按下换场景的数据帧起，丝带一直是满亮、满高的一条（形状 --d-fast 从旧丝带变成新丝带，不在针前面收成 0 高、
   不退成 .6 的淡影）；pr6k 起不另描新形状的轮廓（屏上只有一条）；图形一帧的变化 ≤ .35。lite / off：数据帧就是终态。

测试自己喂状态（轮询停住：OWN + STALL_POLL，同 test_c_motion），共享时钟冻结（__moManual / __moAdv）逐帧推，每帧先按同一虚拟时间补一次
index.html 那一个 rAF（MUSIC.tick），再推时钟。波形量的是两层画布（未播放 #st-cv + 已播放 .st-cvp，后者按 CSS clip-path 只算播放头左边）合成后的 alpha。"""
import os
import re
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
  return {px, W, ext: ext[ext.length >> 1], lo: G.lo || 0, x: G.x == null ? 1 : G.x, base: G.base, live: MO.TL.live('song') || MO.TL.live('scene'), track: STAGE._ST.last.track, sk}; }"""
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


def run(env, lv, what, probe, then=None, before=None):
    """0 = pointerdown，100ms 松手，150ms（DATA_AT）喂后端回话（新歌从 0:00 起）。返回 (按下前, 每一帧, 落定, 数据帧下标)；帧 i = 推了 i 帧以后。
    then = (帧, (场景, 第几首))：那一帧再喂一次回话（第二次换歌，落在第一次的变形还在跑的时候）；
    before（list）：那一帧推完时钟、喂回话之前（= 数据到之前屏上最后画的那一帧）再量一次，放进去。"""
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
        if then and k == then[0]:
            if before is not None:
                before.append(probe(S))
            S.js(FEED, state(S, then[1][0], then[1][1], 0))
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
    pre, fr, end, c = run(env, "full", what, lambda S: dict(S.js(CV), hd=S.js(HEAD)["h"]))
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
    # titleslide：亮头满亮冲出右边界（被裁掉 = 位置变化，豁免；它自己的亮度由 test_sweep_head_runs_out_past_right_edge 管）——
    # 相邻两帧比的时候，把这两帧里亮头那一笔盖过的列（前沿 gf 往左 HEAD_LEN）都扣掉，剩下的画面一帧的变化照旧 ≤ SWEEP_END
    cols = (end["W"] + 1) // 2
    mean = []
    for a, b in zip(fr[k - 4:k], fr[k - 3:k + 1]):
        keep = np.ones(cols, bool)
        for h in (a["hd"], b["hd"]):
            if h:
                x0, x1 = int(max(0, h["gf"] - HEAD_LEN * h["d"] - 2) // 2), int(min(h["W"], h["gf"] + 2) // 2) + 1
                keep[x0:x1] = False
        pa, pb = _alpha(a).reshape(-1, cols)[:, keep], _alpha(b).reshape(-1, cols)[:, keep]
        mean.append(round(abs(float(pb.mean() - pa.mean())), 2))
    assert max(mean) <= SWEEP_END, mean                                                    # 收尾几帧一帧的变化小：淡到静止，不是一步掉回去


@pytest.mark.parametrize("gap", [1, 2, 3])
def test_second_song_during_morph_starts_from_screen(env, gap):
    """pr6o（PM 合并复审，变异 1：ribbonSnap 只拍 RB.v 没红）：第一次换歌的变形还在跑（数据帧后 gap 帧）又换一首——
    第二次的数据帧照旧在变形（lo > 0、x < 1），变形的起点 = 屏上正在画的那一条（变形到一半），不是第一次的目标形状、也不是旧的静止形状：
    和数据到之前屏上最后画的那一帧比，第二次数据帧走了全程的多少 ≤ .35（同 test_wave_never_flat_after_data_frame 的量法，
    全程 = 那一帧 → 落定；之后几帧是第二趟自己的变形曲线，和单次换歌同一条，由上面那条管）。原来第二次换歌时上一趟到 MO.TL('song') 才被 finish、把门控复位，直接硬切；只拍 RB.v 一帧跳 ≈ .8。"""
    b4 = []
    pre, fr, end, c = run(env, "full", "song", lambda S: S.js(CV), then=(DATA_AT + gap, ("lobby", 2)), before=b4)
    c2 = c + gap
    assert fr[c]["x"] < 1 and fr[c2 - 1]["lo"] > 0 and fr[c2 - 1]["x"] < 1, [(x["lo"], x["x"]) for x in fr[c:c2]]   # 第二次到的时候第一次还在变形
    assert fr[c2]["track"] == end["track"] != fr[c]["track"], (fr[c]["track"], fr[c2]["track"], end["track"])
    assert fr[c2]["lo"] > 0 and fr[c2]["x"] < 1 and fr[c2]["live"], (fr[c2]["lo"], fr[c2]["x"])               # 第二次也在变形（不是硬切）
    p0, p1 = _alpha(b4[0]), _alpha(end)
    d = p1 - p0
    m = np.abs(d) > 12
    assert m.sum() > 500, m.sum()
    prog = [round(float(np.clip(np.abs(_alpha(x) - p0)[m] / np.abs(d)[m], 0, 1).mean()), 3) for x in fr[c2:c2 + 4]]
    assert prog[0] <= .35, prog                            # 第二次数据帧：从屏上那一条起变，不跳


# pr6o（PM 合并复审，变异 2：静态重画的 key 去掉 MO.G.x 没红）：不在逐帧画（lite / 暂停 / 冻结时钟下动效补画）时，stageDraw 按 key 决定画不画。
# 丝带读的每一个门控都得让 key 变：设好一套变形中的门控（旧形状 = 现在这条压一半），只改一个字段、补画一次，必须真的重画、画出来不一样
GATE = """([f, v]) => { const G = MO.G;
  if (f === 'init') { const gh = MUSIC.ribbonSnap(); Object.assign(G, {lo: 1, base: 0, front: .5, x: .2, hl: .6, dim: .9, swell: 1, ghost: gh && gh.map(a => a * .5)}); }
  else if (f === 'reset') Object.assign(G, {lo: 0, base: 1, front: 1, x: 1, hl: 1, dim: 1, swell: 1, ghost: null});
  else G[f] = v;
  const n = MUSIC._SG.draws; STAGE.repaint(); return {drew: MUSIC._SG.draws - n, live: MUSIC.stageLive()}; }"""


def test_static_redraw_key_covers_every_gate(env):
    """lite 下（没有逐帧画面，只有补画）：变形中的门控 x（变形进度）/ hl / dim / swell / front 各自单独变一次，STAGE.repaint() 都真的重画、像素不同。
    现在的时间轴上 x 变的那几帧 front 也在变，少了 x 碰巧看不出来；这条钉住「key 覆盖丝带读的全部门控」，不靠碰巧。"""
    S = setup(env, "lite")
    r = S.js(GATE, ["init", 0])
    assert not r["live"] and r["drew"] == 1, r
    for f, v in (("x", .6), ("hl", .2), ("dim", .5), ("swell", .4), ("front", .8)):
        a = S.js(CV)["px"]
        r = S.js(GATE, [f, v])
        assert r["drew"] == 1, (f, r)                                   # key 变了：真的重画
        assert S.js(CV)["px"] != a, f                                   # 画出来的不一样（这个门控确实在画里）
        assert S.js(GATE, [f, v])["drew"] == 0, f                       # 门控没变：不重画（缓存还在起作用）
    S.js(GATE, ["reset", 0])
    S.close()


SWEEP = """() => { const n = document.querySelector('.sx-nd');
  return {front: MO.G.front, hl: MO.G.hl == null ? 1 : MO.G.hl, base: MO.G.base, lo: MO.G.lo || 0, nd: n ? +getComputedStyle(n).opacity : 0}; }"""


@pytest.mark.parametrize("what", ["song", "press"])
def test_sweep_head_leaves_right_end_quickly(env, what):
    """pr6l（评审 landing-pr6k-motion song ①，第三轮：亮头在右端挂到 467–483ms）：针 / 亮头（针后提亮 = MO.G.hl，只在变形中 lo 时画）
    走到波形右端（front ≥ 1）以后 ≤ HEAD_TAIL 收完（针透明度 0、亮头不再画）；整段（门控复位 base = 1）从数据帧起 ≤ SWEEP_DONE；
    收尾每帧针透明度变化 ≤ .35。pr6m：亮头不再停在右端淡，而是匀速冲出去。
    titleslide（PM 01-02 例外）：亮头满亮冲出去（hl 整趟 = 1），一帧变化 > .35 只许有一次、只在门控复位那一帧（亮头已整段在右沿外被裁掉，
    几何由 test_sweep_head_runs_out_past_right_edge ⑤ 量）；针不在例外里，照旧 ≤ .35。"""
    pre, fr, end, c = run(env, "full", what, lambda S: S.js(SWEEP))
    rows = [(i * STEP - c * STEP, x) for i, x in enumerate(fr[c:], c)]
    head = lambda x: max(x["nd"], x["hl"] if x["lo"] and x["base"] < 1 else 0)
    t_reach = next(t for t, x in rows if x["front"] >= 1)
    t_gone = next(t for t, x in rows if t >= t_reach and head(x) < .01)
    t_done = next(t for t, x in rows if x["base"] == 1)
    assert t_gone - t_reach <= HEAD_TAIL + 1, (t_reach, t_gone, [(round(t), head(x)) for t, x in rows])
    assert t_done <= SWEEP_DONE + 1, (t_done, [(round(t), x) for t, x in rows])
    nds = [x["nd"] for _, x in rows]
    assert max(abs(b - a) for a, b in zip(nds, nds[1:])) <= .35 + 1e-6, nds                  # 针：照旧一帧 ≤ .35
    hls = [x["hl"] if x["lo"] and x["base"] < 1 else 0 for _, x in rows]
    big = [j for j in range(len(hls) - 1) if abs(hls[j + 1] - hls[j]) > .35 + 1e-6]
    assert len(big) <= 1 and all(hls[j + 1] < hls[j] and rows[j + 1][1]["base"] == 1 and rows[j][1]["base"] < 1 for j in big), \
        [(round(t), x["hl"], x["base"]) for t, x in rows]                                     # 例外只在门控复位那一帧（亮头离开）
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
    ④ titleslide（PM 01-02 例外）：亮头满亮冲出去——画布里面亮头自己的亮度（这一笔的透明度）每一笔都是满的（.85），不在画布里淡（「早淡」= 红）；
    ⑤ 亮头最亮以后，露出来的亮度一帧变化 > .35 只许来自边界裁切：这两笔透明度一样、亮头往右走了、没被裁掉时的亮度一样（少的只是右沿外那一截）；
       最后一笔之后没了：按最后一步的步长，下一笔的整段（gf − HEAD_LEN）已经在右沿外（= 被整段裁掉，不是在画布里一步掉光）。
    整段 ≤ SWEEP_DONE 仍由 test_sweep_head_leaves_right_end_quickly 管。"""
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
    assert all(abs(x["a"] - .85) < 1e-3 for x in hs), [round(x["a"], 3) for x in hs]            # ④ 画布里亮头一直满亮（不早淡）
    vis = [_head_vis(x)[1] for x in hs] + [0.0]
    raw = [_head_vis(dict(x, W=1e9))[1] for x in hs]                                            # 不被右沿裁时的亮度
    p = int(np.argmax(vis))                                                                     # 亮头最亮以后（收尾；之前是从左端进来，同上 pr6m）
    for j in range(p, len(hs)):
        if abs(vis[j + 1] - vis[j]) <= .35 + 1e-6:
            continue
        assert vis[j + 1] < vis[j], (j, [round(v, 3) for v in vis])                              # ⑤ 只许是变暗（离开）
        if j + 1 < len(hs):
            a, b = hs[j], hs[j + 1]
            assert b["gf"] > a["gf"] and abs(b["a"] - a["a"]) < 1e-3 and abs(raw[j + 1] - raw[j]) <= .35 + 1e-6, (j, a, b)   # ⑤ 少的是被裁掉的那截
        else:
            h = hs[-1]
            assert h["gf"] + dv[-1] - HEAD_LEN * h["d"] >= h["W"] - .5, (h, dv[-1])               # ⑤ 最后一笔之后：下一笔整段已在右沿外


@pytest.mark.parametrize("lv", ["lite", "off"])
@pytest.mark.parametrize("what", ["song", "press"])
def test_wave_lite_off_instant(env, lv, what):
    """① lite / off：没有装饰动效——数据帧画出来的就是落定的那一张（逐像素），门控一直是静止值。"""
    pre, fr, end, c = run(env, lv, what, lambda S: S.js(CV))
    assert fr[c]["track"] == end["track"] != pre["track"]
    for i, x in enumerate(fr[c:], c):
        assert x["lo"] == 0 and x["x"] == 1, (round(i * STEP), x["lo"], x["x"])
        assert x["px"] == end["px"], (lv, what, round(i * STEP), "数据帧起就该是终态")


# pr6n：大字的硬切合同（和 origin/main 一样）——舞台上（#stage 里；顶栏芯片、下半屏卡片上的场景名是别的控件，量字的 .st-fit 不算）看得见、自己带着旧字 / 新字的节点各几个；
# 大字的行内样式（只许有 fitTitle 写的 font-size）、算出来的 transform / mask / clip-path / 透明度、盒子位置
NAMECUT = """([t0, t1]) => { const e = STAGE._ST.el, n = e.name, cs = getComputedStyle(n);
  const vis = x => x.getClientRects().length > 0 && x.checkVisibility({opacityProperty: true, visibilityProperty: true});
  const own = x => [...x.childNodes].filter(t => t.nodeType === 3).map(t => t.data).join('').trim();
  const all = [...e.st.querySelectorAll('*')].filter(x => !x.closest('.st-fit') && vis(x));
  const r = n.getBoundingClientRect();
  return {text: n.textContent, nNew: all.filter(x => own(x) === t1).length, nOld: all.filter(x => own(x) === t0).length,
    props: [...n.style].filter(p => p !== 'font-size'), fs: n.style.fontSize, tf: cs.transform, tfi: n.style.transform, mask: cs.maskImage, wmask: cs.webkitMaskImage,
    clip: cs.clipPath, op: cs.opacity, filter: cs.filter, rect: [r.x, r.y, r.width, r.height].map(v => Math.round(v * 100) / 100),
    gh: document.querySelectorAll('.sx-gh').length}; }"""


def _namecut(what):
    return lambda S: S.js(NAMECUT, ["大厅", ACTS[what][2]])


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
@pytest.mark.parametrize("what", ["press", "scene", "song"])
def test_title_hard_cut_contract(env, lv, what):
    """pr6n（PM 裁定拆开合并：press 标题进场另开一项）：大字逐帧和 origin/main 的硬切一样——数据帧之前屏上只有旧字，数据帧起只有新字（一个节点），
    任何一帧大字没有行内 transform / mask / clip-path / 透明度（行内只有 fitTitle 的 font-size），算出来的 transform / mask / clip-path 都是 none、
    透明度 1、投影不变；盒子位置：数据帧之前 = 按下前，数据帧起 = 落定（不滑、不擦入）。press / 系统换场景 / 换歌，full / lite / off 都一样。
    titleslide（PM 01-02）：只有 full 的 press / 系统换场景放开一样东西——行内 transform = 纯 translateX（≤ 0，数据帧起），盒子只在 x 上差这一段；
    字、节点、透明度 / 遮罩 / 裁切 / 投影照旧（平移本身的时间轴、位移、边界在 test_silk_title_slide.py）。换歌、lite / off 一点不放。"""
    pre, fr, end, c = run(env, lv, what, _namecut(what))
    new = ACTS[what][2]
    slide = lv == "full" and what in ("press", "scene")
    assert pre["text"] == "大厅" and end["text"] == new, (pre, end)
    for i, x in enumerate(fr):
        ref = pre if i < c else end
        assert x["text"] == ref["text"] and x["gh"] == 0, (round(i * STEP), x)                       # 只在数据帧换字
        if i < c:
            assert x["nOld"] == 1 and (new == "大厅" or x["nNew"] == 0), (round(i * STEP), x)
        else:
            assert x["nNew"] == 1 and (new == "大厅" or x["nOld"] == 0), (round(i * STEP), x)
        tx = 0.0
        if slide and i >= c and x["props"]:
            assert x["props"] == ["transform"] and x["tfi"].startswith("translateX("), (round(i * STEP), x["props"], x["tfi"])   # 只有 translateX
            m = re.fullmatch(r"matrix\(1, 0, 0, 1, (-?[\d.e-]+), 0\)", x["tf"])
            assert m and float(m.group(1)) <= 0, (round(i * STEP), x["tf"])
            tx = float(m.group(1))
        else:
            assert not x["props"], (round(i * STEP), x["props"])                                     # 没有行内 transform / mask / clip / 透明度 / 内外边距
            assert x["tf"] == "none", (round(i * STEP), x)
        assert x["mask"] == "none" and x["wmask"] == "none" and x["clip"] == "none", (round(i * STEP), x)
        assert x["op"] == "1" and x["filter"] == ref["filter"] and x["fs"] == ref["fs"], (round(i * STEP), x)
        want = [ref["rect"][0] + tx] + ref["rect"][1:]
        assert all(abs(a - b) <= .5 for a, b in zip(x["rect"], want)), (round(i * STEP), x["rect"], want)   # 不滑、不挪（平移那两格：只差 translateX）


# pr6n（评审 landing-pr6m-motion song：17–83ms 按钮里的流光压住了「换一首」三个字，累计三轮）：按下的装饰（针眼 .sx-eye、亮边 .sx-flash）不压在按钮的字上。
# 每帧：按钮里文字（文本节点）的框；针眼 / 亮边各自的框；字框里截一张图，再把针眼 / 亮边藏起来截一张（同一帧、同一虚拟时间），逐像素比
LABEL = """() => { const b = document.querySelector('#st-sw'), rg = document.createRange(); rg.selectNodeContents(b);
  const q = [...rg.getClientRects()].filter(x => x.width > 0), L = Math.min(...q.map(x => x.left)), T = Math.min(...q.map(x => x.top)),
    R = Math.max(...q.map(x => x.right)), B = Math.max(...q.map(x => x.bottom));
  const box = n => { if (!n || +getComputedStyle(n).opacity < .01) return null; const r = n.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  return {lab: [L, T, R, B], text: b.textContent, eye: box(document.querySelector('.sx-eye')), fl: box(document.querySelector('.sx-flash'))}; }"""
HIDE = """(on) => { let s = document.querySelector('#__nosheen'); if (on && !s) { s = document.createElement('style'); s.id = '__nosheen';
  s.textContent = '.sx-eye,.sx-flash{visibility:hidden !important}'; document.head.append(s); } else if (!on && s) s.remove(); }"""


def _meets(a, b):
    return a is not None and a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("theme", ["", "blue-white"])
def test_press_eye_off_label(env, theme, lv):
    """pr6n：按「换一首」（full / lite，navy / blue-white）0–167ms 每一帧——针眼的框（含 scale）从不和按钮的字框相交；
    字框里（外扩 1px）有没有针眼 / 亮边，逐像素差 ≤ 2 级（装饰不落在字上）；针眼真的出现过（full），亮边真的亮过（不是测了个空）。"""
    import io
    from PIL import Image
    o = SK.Stage.__init__

    def init(self, *a, **kw):
        if theme:
            kw.setdefault("theme", theme)
        o(self, *a, **kw)
    SK.Stage.__init__ = init
    rows = []

    def probe(S):
        x = S.js(LABEL)
        if len(rows) <= 11:
            L, T, R, B = x["lab"]
            clip = {"x": L - 1, "y": T - 1, "width": R - L + 2, "height": B - T + 2}
            shot = lambda: np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=clip))).convert("RGB"), dtype=float)
            a = shot()
            S.js(HIDE, True)
            b = shot()
            S.js(HIDE, False)
            x["diff"] = float(np.abs(a - b).max())
        rows.append(x)
        return x
    try:
        run(env, lv, "song", probe)
    finally:
        SK.Stage.__init__ = o
    seg = rows[1:12]                                                  # 按下那一帧起 11 帧（0–167ms）
    assert all(x["text"].strip() for x in seg), seg[0]
    assert any(x["fl"] for x in seg), "亮边没出现"
    if lv == "full":
        assert any(x["eye"] for x in seg), "针眼没出现"
    bad = [(round(i * STEP), x["eye"], x["lab"]) for i, x in enumerate(seg) if _meets(x["eye"], x["lab"])]
    assert not bad, bad                                                                             # 针眼的框不碰字框
    assert max(x["diff"] for x in seg) <= 2, [(round(i * STEP), x["diff"]) for i, x in enumerate(seg)]   # 字上没有装饰的像素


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

