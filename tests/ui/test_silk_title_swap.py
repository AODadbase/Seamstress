"""round9 PR-6 pr6g（PM 12-31 裁定 A / B）：丝绸舞台的两条硬要求，冻结时钟（__moManual / __moAdv）逐帧。

A. 继续等后端回话才翻（pr6f 起）——回话 300ms 还没到：只在被按的播放键上出等待态（沿平针圈缝的针 / 平针圈），舞台不压暗、字形和状态不动；
   回话到了照常翻、等待态收掉；请求失败：等待态收掉、出错误提示、照旧暂停着（再按能再发）。后端回话由测试攥着（DEFER），时钟由测试推。
B. 提交那一帧的大标题：评审 landing-pr6e-motion 量到标题区一帧跳 .87（press / scene）、.82（play）、.64（song）。量下来字号和盒子都没变，跳的是字本身
   （旧字一帧没了、新字同一帧到 .76）。要求：任何一帧标题区的变化 ≤ TITLE_JUMP_MAX（full / lite；off 瞬时）；大字画出来的大小（字号 × scale，
   取画得最实的那一层：新字或旧字的淡影）提交前后一样、之后每帧最多走 SIZE_STEP_MAX px；字号不变的换法，文字框提交前后一样大。
   「一帧的变化」= measure_e 的量法：标题区（眉标 / 大字 / 歌名行 / 说明在按下前的并集）里起点到终点灰度差 > 16 级的像素，
   每个像素这一帧走了全程的多少（夹到 0–1），取平均。整块一帧硬切 = 1.0。"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
from test_silk_motion import DEFER, FREEZE  # noqa: E402
from ui_wait import wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
np = pytest.importorskip("numpy")

STEP = 1000 / 60
TITLE_JUMP_MAX = .35     # PM 12-31 裁定 B：标题区任何一帧的变化 ≤ ~.35（pr6f 实测 .87 / .82 / .64；pr6g 实测最大 .31，见 PR 描述）
SIZE_STEP_MAX = 4.0      # 大字画出来的大小一帧最多走 4px（英文大厅 → 匹配中：fitTitle 181.7 → 154.5px，--d-fast 匀速走 8–9 帧 ≈ 3.3px / 帧）
WAIT_MS = 300            # PM 12-31 裁定 A：回话 300ms 还没到才出等待态（silk_fx.js WAIT_MS = --d-base + --d-instant）


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def frozen(env, lv, **kw):
    S = SK.Stage(env, look="silk", motion=lv, **kw)
    S.js(FREEZE)
    return S


def adv(S, ms=STEP):
    S.js("(ms) => __moAdv(ms, 16.667)", ms)


# ---------------- B. 提交帧的大标题 ----------------
BOX = """() => { const e = STAGE._ST.el, R = n => { if (n.hidden || !n.getClientRects().length) return null; const r = n.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const bs = [e.eb, e.name, e.song, e.msg].map(R).filter(Boolean);
  return {x: Math.min(...bs.map(b => b[0])), y: Math.min(...bs.map(b => b[1])), width: Math.max(...bs.map(b => b[2])) - Math.min(...bs.map(b => b[0])),
          height: Math.max(...bs.map(b => b[3])) - Math.min(...bs.map(b => b[1]))}; }"""
# 大字画出来的那一层：新字（#st-name）和旧字的淡影（.sx-gh.st-name）里透明度高的那层；eff = 字号 × transform 的 scale，box = 那一层文字的框（含 scale）
NAME = """() => { const n = STAGE._ST.el.name, g = document.querySelector('.sx-gh.st-name');
  const lay = x => { const m = /scale\\(([-\\d.]+)\\)/.exec(x.style.transform), r = document.createRange(); r.selectNodeContents(x); const b = r.getBoundingClientRect();
    return {o: +getComputedStyle(x).opacity, eff: parseFloat(getComputedStyle(x).fontSize) * (m ? +m[1] : 1), w: b.width, h: b.height, t: x.textContent}; };
  const L = [lay(n)].concat(g ? [lay(g)] : []); return L.reduce((a, b) => (b.o > a.o ? b : a)); }"""
ACTS = {   # 起始在放的场景, 按的选择器（None = 系统自己换）, 攥住的接口, 数据到了的判据, 语言
    "press": ("lobby", "#lg-dragon .lg-act", "test", "() => STAGE._ST.last.playing === 'dragon'", "zh"),
    "scene": ("lobby", None, None, "() => STAGE._ST.last.playing === 'dragon'", "zh"),
    "song": ("lobby", "#st-sw", "scene_jump", "() => STAGE._ST.last.track === 'Paper Lanterns'", "zh"),
    "play": ("", "#st-pp", "test", "() => STAGE._ST.last.state === 'play'", "zh"),
    "resume": ("lobby", "#st-pp", "resume", "() => !STAGE._ST.last.paused", "zh"),
    "scene_resize": ("lobby", None, None, "() => STAGE._ST.last.playing === 'matchmaking'", "en"),   # Lobby 181.7px → Matchmaking 154.5px（fitTitle 真缩字）
}


def _gray(S, box):
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip=box))).convert("L"), dtype=np.float32)


def _run(S, what):
    """0 = pointerdown（系统换 = 轮询带回）；100ms 松手；后端回话在 150ms。返回 (起点, 每一帧, 终点, 每一帧的大字, 提交帧下标)。"""
    playing, sel, api, done, _ = ACTS[what]
    if what == "resume":
        S.P.p.click("#st-pp")
        S.P.p.wait_for_function("() => STAGE._ST.last.paused")
        adv(S, 600)
    box = S.js(BOX)
    box = {k: round(v) for k, v in box.items()}
    pre = _gray(S, box)
    if sel:
        S.js(DEFER, api)
        b = S.P.p.locator(sel).bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down()
    fr, nm, c = [_gray(S, box)], [S.js(NAME)], None
    for i in range(1, 28):
        if sel and abs(i * STEP - 100) < STEP / 2:
            S.P.p.mouse.up()
        adv(S)
        if c is None and i * STEP >= (150 if sel else 0):
            if sel:
                S.P.p.wait_for_function("() => !!window.__defer")
                S.js("() => { const f = __defer; window.__defer = null; f(); }")
            else:
                tgt = "matchmaking" if what == "scene_resize" else "dragon"
                S.cur.update(playing=tgt, song=tgt + "-0", paused=False)
            S.P.p.wait_for_function(done)
            c = i
        fr.append(_gray(S, box)); nm.append(S.js(NAME))
    adv(S, 500)
    assert not S.js("() => ['swap', 'nudge0', 'nudge1', 'nudge2'].some(k => MO.TL.live(k))") and S.js("() => document.querySelectorAll('.sx-gh').length") == 0
    return pre, fr, _gray(S, box), nm, c


def _jumps(pre, fr, end):
    seq = [pre] + fr + [end]
    d = end - pre
    m = np.abs(d) > 16
    assert m.sum() > 500, m.sum()                                       # 标题区真的换了东西
    prog = [np.clip((x - pre)[m] / d[m], 0, 1) for x in seq]
    return [float((b - a).mean()) for a, b in zip(prog, prog[1:-1])]


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", list(ACTS))
def test_title_commit_frame_no_jump(env, lv, what):
    S = frozen(env, lv, playing=ACTS[what][0], lang=ACTS[what][4])
    pre, fr, end, nm, c = _run(S, what)
    S.close()
    js = _jumps(pre, fr, end)
    # 每一帧标题区的变化 ≤ TITLE_JUMP_MAX（提交那一帧旧字的淡影还满着、新字从 .3 起；之后旧字 --d-snip 化掉、新字提亮）
    assert max(js) <= TITLE_JUMP_MAX, [round(v, 3) for v in js]
    assert sum(js) > .9, sum(js)                                         # 终点真的走到了（不是靠「不变」过的）
    eff = [x["eff"] for x in nm]
    if lv == "full":
        # 大字画出来的大小：提交那一帧和前一帧一样大，之后每帧最多走 SIZE_STEP_MAX（字号变了也是两层一起匀速走过去）
        assert abs(eff[c] - eff[c - 1]) <= .5, eff
        assert max(abs(b - a) for a, b in zip(eff, eff[1:])) <= SIZE_STEP_MAX, [round(v, 2) for v in eff]
    if what != "scene_resize":
        # 字号不变的换法：大字的字号和文字框提交前后一样（两个字 → 两个字；跳的只能是字本身，不能是盒子）
        assert len({round(v, 1) for v in eff}) == 1, eff
        assert all(abs(x["h"] - nm[0]["h"]) <= 1 for x in nm), [x["h"] for x in nm]
        if what in ("song", "play", "resume"):                          # 大字的字没换：文字框一个像素都不动
            assert all(abs(x["w"] - nm[0]["w"]) <= 1 for x in nm), [x["w"] for x in nm]
    else:
        assert eff[0] > eff[-1] + 20, eff                                # 夹具真的缩了字
        if lv == "full":
            assert eff[c + 1] > eff[-1] + 10, eff                        # 提交后一帧还在路上（没有一帧跳到新字号）


# ---------------- A. 继续：等回话超过 300ms ----------------
DEFER2 = """(name) => { const a0 = window.api; window.__defer = null; window.__fail = null;
  window.api = function (n, x) { if (n === name) { window.api = a0; return new Promise((res, rej) => { window.__defer = () => a0(n, x).then(res, rej); window.__fail = () => rej(new Error('net')); }); }
    return a0.apply(this, arguments); }; }"""
WAITP = """() => { const q = s => document.querySelector(s), r = q('.sx-ring.sx-wr'), w = q('.sx-wt'), e = STAGE._ST.el, R = n => { const b = n.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
  return {ring: r ? +getComputedStyle(r).opacity : 0, wt: w ? +getComputedStyle(w).opacity : 0, rot: w ? w.style.transform : '', n: document.querySelectorAll('.sx-wr, .sx-wt').length,
    rr: r ? R(r) : null, pp: R(e.pp), glyph: e.pp.textContent, paused: STAGE._ST.last.paused, state: STAGE._ST.last.state,
    stage: Math.min(...[e.name, e.eb, e.grp, e.kk, e.ord, e.song, e.wave].map(n => { let o = 1; for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity; return o; })),
    toast: q('#toast').className, msg: q('#toast').textContent, live: MO.TL.live('wait'), t: MO.now()}; }"""


def _resume_held(S):
    """暂停着 → 按 ▶（真的点：pointerdown / up / click），后端的 resume 回话攥在测试手里。返回点下去那一刻的虚拟时间。"""
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    adv(S, 600)
    S.js(DEFER2, "resume")
    t0 = S.js("() => MO.now()")
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => !!window.__defer")
    return t0


def _until(S, t0, ms):
    """一帧一帧推到点下去以后 ms（不超过 ms）。"""
    fr = []
    while S.js("() => MO.now()") - t0 + STEP <= ms + .01:
        adv(S)
        fr.append(S.js(WAITP))
    return fr


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_resume_waiting_state_after_300ms(env, lv):
    S = frozen(env, lv)
    t0 = _resume_held(S)
    early = _until(S, t0, WAIT_MS - 1)
    # 300ms 以内：没有等待态（按下反馈照旧，见 test_silk_motion 的按下测试）；屏上照旧是「暂停」
    assert all(x["n"] == 0 and x["paused"] and x["glyph"] == "▶" for x in early), early[-1]
    late = _until(S, t0, WAIT_MS + 200)
    x = late[-1]
    # 300ms 起：被按的播放键上出等待态——平针圈（full / lite / off 都有，lite 淡入、off 直接出），full 还有一根沿圈缝的针（在转）
    assert x["ring"] >= .5 and x["paused"] and x["glyph"] == "▶" and x["state"] == "pause", x
    pp, rr = x["pp"], x["rr"]
    assert all(abs(a - b) <= 8 for a, b in zip(rr, [pp[0] - 5, pp[1] - 5, pp[2] + 5, pp[3] + 5])), (rr, pp)   # 圈贴着被按的那颗键（不是整台）
    if lv == "full":
        assert x["wt"] >= .99 and late[-1]["rot"] != late[-3]["rot"], late[-3:]
    else:
        assert x["wt"] == 0, x                                            # lite / off：没有针、没有位移
    # 舞台不压暗：眉标、大字、歌名行、波形一直是 1
    assert all(y["stage"] >= .999 for y in early + late), min(y["stage"] for y in early + late)
    # 回话到了：照常翻成在放，等待态 --d-fast 收掉，计时也撤了
    S.js("() => { const f = __defer; window.__defer = null; f(); }")
    S.P.p.wait_for_function("() => !STAGE._ST.last.paused && STAGE._ST.el.pp.textContent === '❚❚'")
    adv(S, S.js("() => MO.D.fast") + 34)
    x = S.js(WAITP)
    assert x["n"] == 0 and not x["live"] and x["state"] == "play", x
    S.close()


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_resume_failure_shows_hint_and_stays_paused(env, lv):
    S = frozen(env, lv)
    t0 = _resume_held(S)
    x = _until(S, t0, WAIT_MS + 100)[-1]
    assert x["ring"] > 0 and x["paused"], x
    S.js("() => { const f = __fail; window.__fail = null; f(); }")
    S.P.p.wait_for_function("() => document.querySelector('#toast').classList.contains('err')")
    x = S.js(WAITP)
    # 失败：一条错误提示（toast.err），照旧暂停着（状态、字形都没翻）
    assert x["msg"] == "没能继续播放，再按一次试试", x
    assert x["paused"] and x["glyph"] == "▶" and x["state"] == "pause", x
    adv(S, S.js("() => MO.D.fast") + 34)
    x = S.js(WAITP)
    assert x["n"] == 0 and not x["live"] and x["paused"], x            # 等待态收掉了
    # 提示真的看得见：在窗口里、有大小、不透明（full 的布条进场由共享时钟推，上面已经推过 --d-fast）
    v = S.js("() => { const t = document.querySelector('#toast'), r = t.getBoundingClientRect(), c = getComputedStyle(t); return [+c.opacity, c.visibility, r.width, r.height, r.bottom <= innerHeight]; }")
    assert v[0] >= .99 and v[1] == "visible" and v[2] > 100 and v[3] > 20 and v[4], v
    # 再按能再发一次（失败不会把「正在继续」卡住）
    n0 = sum(1 for c in S.P.calls if c[0] == "resume")
    S.P.p.click("#st-pp")
    assert wait_until(S.P.p, lambda: sum(1 for c in S.P.calls if c[0] == "resume") > n0), "第二次 resume 没发"
    S.close()
