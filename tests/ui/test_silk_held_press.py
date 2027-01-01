"""pr6h：评审 ui-critic/reviews/landing-pr6f-motion.md 剩下的两处时序（entry 的整张卡见 test_silk_motion.py::test_entry_is_one_motion_top_and_bottom）。

① press（4/5：按下的亮边 133ms 退成一条虚线，数据 150ms 才到，中间空一帧）：会换数据的按下（试听钮 / 换一首 / 播放键）——
   从 pointerdown 到提交（或等待态接手）每一帧都还是按下的样子：full = 沉着（卡片 4px、按钮 2px）+ 亮边 ≥ .45；lite = 亮边 ≥ .45（只有透明度）；
   提交那一帧起交给新状态：亮边只降不升，--d-fast（lite --d-lite）内收干净、卡片 / 按钮回位。没有回话：--d-hold 后照旧回位、收干净。
② resume（5/5：150–167ms 已是「正在播放」、丝带还是暂停的细线，200ms 才一下鼓满）：full——丝带在状态翻成「在放」的那一帧就开始鼓起，
   之后逐帧缓出（不回落、一帧 ≤ .45、提交后 4 帧内到 90%）。
冻结时钟（__moManual / __moAdv）每帧 16ms；后端回话由测试放行（DEFER）。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


# 音浪的时间只走测试的虚拟时间（__vt），和真实时间、机器快慢无关（01-01 PR 192 CI：resume 丝带 4 帧内 .8998 < .9，本地 .95–1.03 每次不同）：
#   ① index.html 那一个 rAF 从页面第一行脚本起就停着（INIT，不是载入完才停）——原来载入到冻结之间它按真实时间推过音浪，
#      拍子计数 WV.beats / bAt 各次不同（0 或 1 拍），包络相位跟着变；
#   ② __vt 从固定时刻起（原来是冻结那一刻的 performance.now()）；
#   ③ WAKE：继续提交那一帧 waveWake 按 resumeNow 记的时刻推一步音浪——产品里那是 performance.now()，和 rAF 的时间戳同一个时基；
#      测试里音浪的时钟是 __vt，这一步也按 __vt 推（原来按真实时间推：提交帧的柱高和之后各帧不在同一条时间线上，差多少看机器多忙）。
INIT = "window.__flowHold = true;"
FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; window.__vt = 600000; MUSIC.curPos = () => 30;"
          " document.activeElement && document.activeElement.blur();"
          " const w0 = MUSIC.waveWake; MUSIC.waveWake = function () { if (MUSIC._WV.last) MUSIC._WV.last.t = window.__vt / 1000; return w0.apply(this, arguments); }; }")
DEFER = """(name) => { const a0 = window.api; window.__defer = null;
  window.api = function (n, x) { if (n === name) { window.api = a0; return new Promise(res => { window.__defer = () => a0(n, x).then(res, res); }); } return a0.apply(this, arguments); }; }"""
# 推一帧：full + 正在放时按同一虚拟时间喂一帧音浪（index.html 那一个 rAF 停着），再推共享时钟
ADV = """async () => { window.__vt += 16;
  if (MO.level() === 'full' && MUSIC._S.playing && !MUSIC._S.paused) MUSIC.tick(__vt, {energy: .62, pulse: .5, accent: '', once: false});
  await __moAdv(16, 16); }"""
HELD = """(sel) => { const b = document.querySelector(sel), t = b.closest('.lg-card') || b, m = /translateY\\(([-\\d.]+)px\\)/.exec(t.style.transform), f = document.querySelector('.sx-flash'), l = STAGE._ST.last;
  return {dy: m ? +m[1] : 0, tf: t.style.transform, fl: f ? +getComputedStyle(f).opacity : 0, nfl: document.querySelectorAll('.sx-flash').length,
    last: [l.playing, l.track, l.state], wait: document.querySelectorAll('.sx-ring.sx-wr').length}; }"""
ACT = {"scene": ("lobby", "#lg-dragon .lg-act", "test"), "song": ("lobby", "#st-sw", "scene_jump"), "play": ("", "#st-pp", "test"), "resume": ("lobby", "#st-pp", "resume")}


def frozen(env, lv, playing):
    S = SK.Stage(env, look="silk", motion=lv, playing=playing, init_js=INIT)
    S.js(FREEZE)
    return S


def pause_first(S):
    for _ in range(30):                        # 先按虚拟时间放一段（暂停前活的音浪：能量 .62，同一条时间线），再按暂停
        S.js(ADV)
    S.P.p.click("#st-pp"); S.P.p.wait_for_function("() => STAGE._ST.last.paused"); S.polls(2)
    for _ in range(30):
        S.js(ADV)


def press_until(S, sel, api, data, probe, arg=None, release=96):
    """pointerdown → release ms 松手 → data ms 放行回话（None = 不放行）。返回 (回话之前每一帧, 回话处理完的那一帧或 None)。"""
    S.js(DEFER, api)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    pre, t = [S.js(probe, arg)], 0
    while t < (data if data is not None else 2400):
        S.js(ADV); t += 16
        if t == release:
            S.P.p.mouse.up()
        pre.append(S.js(probe, arg))
    if data is None:
        return pre, None
    S.P.p.wait_for_function("() => !!window.__defer")
    k0 = S.js("() => JSON.stringify([STAGE._ST.last.playing, STAGE._ST.last.track, STAGE._ST.last.state])")
    S.js("() => { const f = __defer; window.__defer = null; f(); }")
    S.P.p.wait_for_function("(k) => JSON.stringify([STAGE._ST.last.playing, STAGE._ST.last.track, STAGE._ST.last.state]) !== k", arg=k0)
    return pre, S.js(probe, arg)


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what,data", [("scene", 150), ("scene", 400), ("song", 150), ("song", 400), ("play", 150), ("play", 400), ("resume", 150)])
def test_press_state_held_until_commit(env, lv, what, data):
    playing, sel, api = ACT[what]
    S = frozen(env, lv, playing)
    if what == "resume":
        pause_first(S)
    card = sel.startswith("#lg")
    pre, f = press_until(S, sel, api, data, HELD, sel)
    for i, x in enumerate(pre):                                                      # 回话之前（含松手以后）：每一帧都还是按下的样子
        assert x["last"] == pre[0]["last"], (i * 16, x)
        assert x["fl"] >= .45, (i * 16, x)
        if lv == "full":
            assert x["dy"] >= (4 if card else 2) - .01, (i * 16, x)
        else:
            assert x["tf"] == "", (i * 16, x)
    assert f["last"] != pre[-1]["last"] and f["fl"] <= pre[-1]["fl"] + 1e-3, (pre[-1], f)   # 提交那一帧：新的一套，亮边只降不升（交接）
    assert f["dy"] <= pre[-1]["dy"] + 1e-3, (pre[-1], f)                              # 从按下的深度往回走，不会再往下跳（被按的新卡另起 8px 抬起 = 4 → 7px）
    fr = [f]
    for _ in range(int(S.js("() => Math.max(MO.D.fast, MO.D.lite)") / 16) + 2):
        S.js(ADV); fr.append(S.js(HELD, sel))
    assert all(b["fl"] <= a["fl"] + 1e-3 for a, b in zip(fr, fr[1:])), [x["fl"] for x in fr]
    assert all(b["dy"] <= a["dy"] + 1e-3 for a, b in zip(fr, fr[1:])), [x["dy"] for x in fr]   # 从按下的深度回位（被按的就是新卡：不再另起 8px 的抬起）
    end = fr[-1]
    assert end["fl"] < .01 and end["dy"] == 0 and end["tf"] == "", end              # --d-fast / --d-lite 内淡完、回位
    for _ in range(40):
        S.js(ADV)
    assert S.js(HELD, sel)["nfl"] == 0                                               # 节点跟着提交的那条时间轴收尾删掉
    S.close()


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_held_press_without_reply_lets_go(env, lv):
    """没有回话（后端没换）：--d-hold 之后照旧回位、亮边收干净，不会一直沉着。"""
    S = frozen(env, lv, "lobby")
    sel = "#st-sw"
    pre, _ = press_until(S, sel, "scene_jump", None, HELD, sel)
    hold = S.js("() => MO.D.hold")
    assert all(x["fl"] >= .45 for x in pre[:int(hold / 16) - 1]), [x["fl"] for x in pre]
    end = pre[-1]
    assert end["nfl"] == 0 and end["tf"] == "" and not S.js("() => MO.TL.live('pend')"), end
    S.close()


def test_slow_resume_hands_press_to_waiting_state(env):
    """继续等回话超过 300ms：按下态（沉着的播放键、留着的亮边）在等待态出来时交过去——--d-fast 内回位、淡掉，平针圈接着在（不是一帧没了，也不会一直沉着）。"""
    S = frozen(env, "full", "lobby")
    pause_first(S)
    pre, _ = press_until(S, "#st-pp", "resume", 560, HELD, "#st-pp")
    t_wait = next(i for i, x in enumerate(pre) if x["wait"])
    assert all(x["dy"] >= 2 - .01 and x["fl"] >= .45 for x in pre[:t_wait]), pre[:t_wait]
    after = pre[t_wait:]
    assert all(x["wait"] == 1 for x in after), after
    assert all(b["fl"] <= a["fl"] + 1e-3 and b["dy"] <= a["dy"] + 1e-3 for a, b in zip(after, after[1:])), after
    k = int(S.js("() => MO.D.fast") / 16) + 2
    assert after[k]["nfl"] == 0 and after[k]["tf"] == "", after[k]
    S.close()


RIB = """() => { const v = MUSIC.ribbonSnap && MUSIC.ribbonSnap(); let s = 0; if (v) for (const x of v) s += Math.abs(x);
  return {amp: v ? s / v.length : 0, st: STAGE._ST.el.st.dataset.state}; }"""


def test_resume_ribbon_swells_from_commit_frame(env):
    S = frozen(env, "full", "lobby")
    pause_first(S)
    # 状态只由这次 resume 回话提交（SKILL「测试喂状态时屏蔽轮询」）：手动时钟冻不住 250ms 一次的轮询。机器忙、两次推帧之间隔了 > 200ms 真实时间时，
    # 轮询的提交会补画一帧静态丝带（stage.js paint：「逐帧画面 200ms 内没画过」才补）——用的是 swell 已经推到下一帧的值，下一帧就和它一样，读成停了一帧
    # （12-31 本地 -n 4 偶发 steps[1] ≈ 0；提交后等 600ms 真实时间再量 pr6h / pr6i 都 100% 复现，产品里逐帧画面在跑时不补这一帧）
    S.js("() => { const a0 = window.api; window.api = function (n) { return n === 'state' ? new Promise(() => {}) : a0.apply(this, arguments); }; }")
    pre, f = press_until(S, "#st-pp", "resume", 150, RIB)
    assert all(x["st"] == "pause" for x in pre) and f["st"] == "play", (pre, f)
    fr = [f]
    for _ in range(16):
        S.js(ADV); fr.append(S.js(RIB))
    ref = sum(x["amp"] for x in fr[-4:]) / 4
    flat = max(x["amp"] for x in pre) / ref
    sw = [x["amp"] / ref for x in fr]
    assert flat <= .35, flat                                                         # 暂停：平静的细线
    assert sw[0] >= flat + .2, (flat, sw[:5])                                        # 状态翻成「在放」的那一帧丝带就开始鼓起（pr6g：提交帧还是细线）
    assert sw[0] <= .85, sw[:5]                                                      # 不是一帧鼓满（缓出）
    steps = [b - a for a, b in zip([flat] + sw, sw)]
    assert max(steps) <= .45, steps[:6]
    assert all(s >= -.03 for s in steps[:3]), steps[:6]                              # 鼓起的路上不回落（-.03：音浪本身的起伏）
    assert all(steps[i] > .02 for i in range(1, 5) if sw[i - 1] < .9), steps[:6]     # 也不停一帧（提交帧补画之后、rAF 下一帧没跟上：pr6h 初版 .46 → .46）
    assert any(v >= .9 for v in sw[:5]), sw[:6]                                      # 提交后 4 帧内到 90%
    assert S.js("() => MO.G.swell == null || MO.G.swell === 1") and not S.js("() => MO.TL.live('play')")   # 走完：门控清回去
    S.close()
