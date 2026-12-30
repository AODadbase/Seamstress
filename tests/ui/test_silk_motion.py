"""round9 PR-6：丝绸动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。

① 冻结时钟（__moManual / __moAdv 逐帧推）full / lite / off：换场景、换歌——第一帧不闪（事件里写出的那一帧是旧字压暗、不是终态，也不是空白），
   逐帧从不新旧并存、字最暗只到 .3；最后一帧和「同一状态从头静态建出来」逐像素一致（行内样式、针、门控、垂旗交接类名全部清回去）；
② 真实时间：共享时钟每帧步长 ∈ [0, 50]ms，换场景 / 换歌没有一帧直接跳到终点；
③ lite：没有装饰帧（不写 transform、没有针、丝带门控不动、--beat 不写），放歌时 rAF ≤ 12 次 / 秒；
④ 空闲：换场景 + 暂停之后 3 秒，MO.activeCount() = 0、getAnimations() 里没有 running；
⑤ 中途再点（压暗中 / 提亮中再换场景）、动画中切语言、动画中改窗口大小：落定后各处是同一套数据、不透明度 1、没有残留；
另：总开关关掉 = 静态换字（不压暗、立刻提交）；按下试听 / 舞台按钮的「扎一针」（C3）；回到配乐页卡片逐张挂上（C10）；节拍（A11）只在 full。"""
import io
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


# 冻结：共享时钟手动推；index.html 那一个 rAF 停掉（音浪不按真实时间走）；播放位置钉死（两次截图之间不随真实时间挪）
FREEZE = ("() => { window.__flowHold = true; window.__moManual = true; MUSIC.curPos = () => 30; document.activeElement && document.activeElement.blur();"
          " document.querySelector('#flow').style.visibility = 'hidden';"   # 背景流线：换场景时 flowKick 按当时的真实时间补画一帧，两次截图之间对不上（和本 PR 无关）
          " for (const e of MUSIC.beatEls()) { e.style.removeProperty('--beat'); e.style.removeProperty('--energy'); } }")   # 停下那一刻 rAF 写在线结上的拍子值也清掉（拍子见 test_beat_*）
# 每一帧要看的东西
PROBE = """() => { const q = s => document.querySelector(s), e = STAGE._ST.el, o = n => n.style.opacity;
  const pc = [...document.querySelectorAll('.lg-card[data-state=playing]')].map(c => c.dataset.scene).join(',');
  return {name: e.name.textContent, title: e.title.textContent, nop: o(e.name), sop: o(e.song), eop: o(e.eb), stf: e.song.style.transform,
    nd: document.querySelectorAll('.sx-nd').length, was: document.querySelectorAll('.sx-was').length, card: pc, stage: e.st.dataset.scene,
    base: MO.G.base, front: MO.G.front, live: MO.TL.live(), hold: STAGE.holding(), chip: q('#phase').textContent,
    fold: [...document.querySelectorAll('.sk-l1')].map(f => f.getAttribute('transform') || '').join('|'),
    ctf: [...document.querySelectorAll('#lkr .lg-card')].map(c => c.style.transform + c.style.opacity).join(''), hi: [...document.querySelectorAll('#lkr [style*="--sx-hi"]')].length,
    lag: Math.max(0, ...[e.name, e.song, e.eb].map(n => n.style.opacity === '' ? 0 : Math.abs(+getComputedStyle(n).opacity - +n.style.opacity))),
    cop: Math.min(...[e.name, e.song, e.eb].map(n => +getComputedStyle(n).opacity))}; }"""
STATIC = "() => { for (const a of document.getAnimations()) a.finish(); for (const e of MUSIC.beatEls()) e.style.removeProperty('--beat'); MUSIC._SG.key = ''; MUSIC.tick(performance.now(), {energy: .5, pulse: .5, once: true}); MUSIC._SG.key = ''; STAGE.repaint(); }"   # 静态帧：拍子值清掉（换场景时 flowKick 补画那一帧会按当时的拍相位写 --beat），画布按同一份平静数据从头画一次


def frozen(env, lv, **kw):
    S = SK.Stage(env, look="silk", motion=lv, **kw)
    S.js(FREEZE)
    return S


def png(S):
    from PIL import Image
    return Image.open(io.BytesIO(S.P.p.screenshot())).convert("RGB")


def diff_px(a, b):
    """(差超过 2 级的像素数, 最大通道差, 范围)。"""
    from PIL import ImageChops
    d = ImageChops.difference(a, b)
    m = max(hi for lo, hi in d.getextrema())
    g = d.convert("L").point(lambda v: 255 if v > 2 else 0)
    return sum(g.histogram()[1:]), m, g.getbbox()


# 同一页两次光栅化之间的噪声（和动效无关：off 档一帧动画都没有也会出现，本地实测）：
#   - 渐变 / 半透明面整片差 1 级（换场景后 --accent 变过；scene-off 一轮 2.8 万个像素、全部只差 1）——差 ≤ 2 级的不数；
#   - clip-path 斜边（组标签燕尾、垂旗尾巴压着页脚花边）的抗锯齿差到 10 级，最多十几个像素。
# 只放过这个量级。任何留下的行内透明度 / 位移（大字 .9、歌名 translateY 1px、垂旗 --sx-hi .5）都是成千上万个像素、几十级的差（变异测试见 PR 描述）
NOISE_PX, NOISE_LV = 64, 12


def to_scene(S, scene, lv):
    S.cur.update(playing=scene, song=f"{scene}-0", paused=False)
    if lv == "off":
        S.P.p.wait_for_function("(s) => STAGE._ST.last.playing === s", arg=scene)
    else:
        S.P.p.wait_for_function("() => MO.TL.live('scene')")


def step_until_done(S, limit=1200):
    fr = []
    for _ in range(int(limit / 16)):
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(PROBE))
        if not fr[-1]["live"]:
            break
    return fr


# ---------------- ① 冻结时钟：第一帧不闪、逐帧一套数据、最后一帧 = 静态 ----------------
@pytest.mark.parametrize("lv", ["full", "lite", "off"])
@pytest.mark.parametrize("what", ["scene", "song"])
def test_frozen_clock_first_frame_and_last_frame(env, lv, what):
    S = frozen(env, lv)
    before, before_cur = S.js(PROBE), dict(S.cur)
    assert before["name"] == "大厅" and before["nop"] == "" and not before["live"]
    if what == "scene":
        to_scene(S, "dragon", lv)
        new_name, new_title = "小龙", "Ember Run"
    else:
        S.cur["song"] = "lobby-1"
        if lv == "off":
            S.P.p.wait_for_function("() => STAGE._ST.last.track === 'Paper Lanterns'")
        else:
            S.P.p.wait_for_function("() => MO.TL.live('song')")
        new_name, new_title = "大厅", "Paper Lanterns"
    f0 = S.js(PROBE)                                       # 事件里同步写出的那一帧（不推时钟）
    if lv == "off":
        assert f0["name"] == new_name and f0["title"] == new_title and not f0["live"] and f0["nop"] == "" and f0["sop"] == ""
    else:
        # 第一帧：还是旧的那一套（字没换、卡片没换），但已经在压暗（看得见的反馈），没跳到终态、也没到 0
        tx = "nop" if what == "scene" else "sop"
        assert f0["hold"] and f0["title"] == before["title"] and f0["card"] == before["card"] and f0["chip"] == before["chip"], f0
        assert .3 <= float(f0[tx]) < .95, f0
        fr = step_until_done(S)
        assert fr and not fr[-1]["live"] and len(fr) * 16 <= (650 if lv == "full" else 260), len(fr)
        for x in [f0] + fr:
            # 一套数据：舞台、卡片、芯片同一个场景（压暗中全是旧的，提交后全是新的）
            assert x["card"] == x["stage"], x
            if x["hold"]:
                assert x["title"] == before["title"] and x["card"] == before["card"] and x["chip"] == before["chip"], x
            else:
                assert x["title"] == new_title and x["card"] == ("dragon" if what == "scene" else "lobby"), x
            for k in ("nop", "sop", "eop"):
                assert x[k] == "" or float(x[k]) >= .3 - 1e-3, x
            # 画出来的就是时间轴写的那个值：没有 CSS 过渡再拖一遍（lite 档全局有透明度过渡，时间轴写值时要压掉）
            assert x["lag"] < .01, x
            if lv == "lite":                           # lite：只有透明度（不写 transform、没有针、丝带门控不动、幕布不动）
                assert x["stf"] == "" and x["nd"] == 0 and x["base"] == 1 and x["fold"] == "|" and "translate" not in x["ctf"], x
        if lv == "full" and what == "scene":
            assert any(x["nd"] == 1 for x in fr) and any(0 < x["base"] < 1 for x in fr) and any(x["fold"] not in ("", "|") for x in fr)
            assert any(x["was"] == 1 for x in fr)          # 旧旗淡出的那一段真的有
        if lv == "full" and what == "song":
            assert any("translateY" in x["stf"] for x in fr)
    end = S.js(PROBE)
    assert end["name"] == new_name and end["title"] == new_title and not end["hold"], end
    assert (end["nop"], end["sop"], end["eop"], end["stf"], end["nd"], end["was"], end["hi"], end["fold"], end["ctf"]) == ("", "", "", "", 0, 0, 0, "|", ""), end
    assert [end["base"], end["front"]] == [1, 1]
    assert end["cop"] >= .999, end                       # 收尾那一刻画出来的就是终态：没有 lite 的全局过渡再从最后一帧淡一遍
    # 新场景的播放列表（第几首 / 下一首）是换场景后另取的：等它回来、再走完一次轮询，再拍「动画最后一帧」和静态参照
    n = len(SK.SONGS["dragon" if what == "scene" else "lobby"])
    S.P.p.wait_for_function("(n) => { const m = STAGE._ST.last; return !!m.ord && m.ord.n === n && !MO.TL.live() && !STAGE.holding(); }", arg=n)
    S.polls(1)
    S.js(STATIC)
    a = png(S)
    # 静态参照：同一页、同一档位，总开关关掉（= 静态换字），走一遍回去再回来，拍同一状态
    S.js("() => { SILKFX.on = false; }")
    for cur, want in ((dict(before_cur), before), (dict(S.cur), end)):
        S.cur.update(cur)
        nn = len(SK.SONGS[cur["playing"]])
        S.P.p.wait_for_function("([t, n]) => { const m = STAGE._ST.last; return m.track === t && !!m.ord && m.ord.n === n; }", arg=[want["title"], nn])
    S.polls(1)
    assert S.js("() => [MO.TL.live(), STAGE.holding()]") == [False, False]
    S.js(STATIC)
    b = png(S)
    n, mx, box = diff_px(a, b)
    if n and os.environ.get("PR6_DUMP"):
        a.save(f"/tmp/px-{what}-{lv}-a.png"); b.save(f"/tmp/px-{what}-{lv}-b.png")
    assert n <= NOISE_PX and mx <= NOISE_LV, (n, mx, box)
    S.close()


# ---------------- ② 真实时间：步长 ∈ [0, 50]、没有一帧跳到终点 ----------------
REAL = r"""() => { window.__rt = []; let last = null;
  const f = () => { const e = STAGE._ST.el, now = MO.now(); __rt.push({dt: last == null ? 0 : now - last, nop: e.name.style.opacity, sop: e.song.style.opacity,
      name: e.name.textContent, title: e.title.textContent, live: MO.TL.live()}); last = now; if (__rt.length < 120) requestAnimationFrame(f); };
  requestAnimationFrame(f); }"""


@pytest.mark.timing
@pytest.mark.parametrize("what", ["scene", "song"])
def test_real_time_steps_and_no_jump_to_end(env, what):
    S = SK.Stage(env, look="silk", motion="full")
    S.js(REAL)
    if what == "scene":
        S.cur.update(playing="dragon", song="dragon-0", paused=False)
    else:
        S.cur["song"] = "lobby-1"
    S.P.p.wait_for_function("() => __rt.length >= 120", timeout=8000)
    fr = S.js("window.__rt")
    # 共享时钟在跑（有任务）的那些帧：MO.now() 的步长夹在 [0, 50]（停着时 MO.now() 补的是真实空闲时长，不算帧步长）
    st = [x["dt"] for p, x in zip(fr, fr[1:]) if p["live"] and x["live"]]
    assert len(st) >= 5 and all(0 <= v <= 50 for v in st), st
    k = "nop" if what == "scene" else "sop"
    run = [x for x in fr if x["live"]]
    assert run, "动画没有播"
    # 提亮那一段（换字之后、.3 → 1）至少有 3 帧中间态：没有一帧从压暗直接跳到终态
    new = [x for x in run if (x["name"] == "小龙" if what == "scene" else x["title"] == "Paper Lanterns")]
    mid = [x for x in new if x[k] and .32 < float(x[k]) < .98]
    assert new and new[0][k] and float(new[0][k]) < .95 and len(mid) >= 2, [(x[k], x["name"], x["title"]) for x in run]
    S.close()


# ---------------- ③ lite：没有装饰帧，rAF ≤ 12 次 / 秒 ----------------
@pytest.mark.timing
def test_lite_no_decorative_frames_and_raf_budget(env):
    S = SK.Stage(env, look="silk", motion="lite")
    S.js("""() => { window.__raf = 0; const r = window.requestAnimationFrame.bind(window); window.requestAnimationFrame = f => { __raf++; return r(f); };
        window.__tf = 0; new MutationObserver(ms => { for (const m of ms) if (!m.target.matches('.st-tp, .st-ph') && /transform|translate|scale/.test(m.target.getAttribute(m.attributeName) || '')) __tf++; })
          .observe(document.querySelector('#lkr'), {subtree: true, attributes: true, attributeFilter: ['style', 'transform']});
        window.__g = []; const sg = MUSIC._SG.draws; window.__sg0 = sg; }""")
    quiet(S.P.p, 2000, "数 2 秒里 lite 放歌排了几个 rAF、重画了几次丝带（证明「没有」装饰帧，只能等满）")
    r = S.js("() => ({raf: __raf, draws: MUSIC._SG.draws - __sg0, beat: STAGE._ST.el.ph.style.getPropertyValue('--beat')})")
    assert r["raf"] <= 2 * 12 + 2, r                        # 12fps 上限（index.html 那一个 rAF 的 lite 档）
    assert r["draws"] <= 2 * 2 + 1, r                       # 进度每走过半列才重画（≤ 2 次 / 秒）
    assert r["beat"] in ("", "0"), r                        # --beat 不写（或写 0）
    S.cur.update(playing="dragon", song="dragon-0", paused=False)
    S.wait_scene("dragon")
    S.P.p.wait_for_function("() => !MO.TL.live()")
    r = S.js("() => ({tf: __tf, nd: document.querySelectorAll('.sx-nd').length, g: [MO.G.base, MO.G.front], n: SILKFX.n.scene})")
    assert r == {"tf": 0, "nd": 0, "g": [1, 1], "n": 1}, r
    S.close()


# ---------------- ④ 空闲 3 秒零循环 ----------------
def test_idle_after_scene_change_and_pause(env):
    S = SK.Stage(env, look="silk", motion="full")
    S.cur.update(playing="dragon", song="dragon-0", paused=False)
    S.wait_scene("dragon")
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    quiet(S.P.p, 3200, "暂停后 --idle-after（3 秒）：证明没有任何循环还在跑")
    r = S.js("() => ({tasks: MO.activeCount(), raf: MO.rafLive(), run: document.getAnimations().filter(a => a.playState === 'running').map(a => a.animationName || a.transitionProperty || 'waapi'), live: MO.TL.live()})")
    assert r == {"tasks": 0, "raf": False, "run": [], "live": False}, r
    S.close()


# ---------------- ⑤ 中途再点 / 切语言 / 改窗口大小 ----------------
SETTLED = """() => { const e = STAGE._ST.el, m = STAGE._ST.last, op = n => { let o = 1; for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity; return o; };
  const pc = [...document.querySelectorAll('.lg-card[data-state=playing]')];
  return {scene: m.playing, name: e.name.textContent, want: sceneName(m.playing), title: e.title.textContent, track: m.track, card: pc.map(c => c.dataset.scene).join(','),
    now: pc[0] ? pc[0].querySelector('.lg-now').textContent : '', ops: [e.name, e.song, e.eb].map(op).map(v => +v.toFixed(3)),
    left: document.querySelectorAll('.sx-nd, .sx-was, .sx-eye').length + [...document.querySelectorAll('#lkr [style]')].filter(n => /opacity|transform|--sx-hi/.test(n.getAttribute('style'))
      && !n.matches('.st-tp, .st-ph, .st-pp, .st-cvp, .lg-name, .st-title, .lg-now, .st-name')).length,
    nst: [e.name, e.song, e.eb].map(n => n.style.opacity + n.style.transform).join(''), g: [MO.G.base, MO.G.front], hold: STAGE.holding(), live: MO.TL.live(), lang: document.documentElement.lang}; }"""


def settled(S, scene, track=None):
    S.wait_scene(scene, track=track)
    S.P.p.wait_for_function("() => !MO.TL.live() && !STAGE.holding()")
    r = S.js(SETTLED)
    assert r["name"] == r["want"] and r["card"] == scene and r["now"] == r["title"] == r["track"], r
    assert r["ops"] == [1, 1, 1] and r["left"] == 0 and r["nst"] == "" and r["g"] == [1, 1], r
    return r


@pytest.mark.parametrize("at", [40, 200, 450])
def test_click_again_mid_animation(env, at):
    """换场景走到 at ms（40 = 还在压暗、提交还欠着；200 = 提亮中；450 = 针还在走）时再换一个场景：旧的跳到终态、新的从头播，落定后一套数据、没有残留。"""
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    S.js("(ms) => __moAdv(ms, 16)", at)
    S.cur.update(playing="rift", song="rift-0", paused=False)
    S.P.p.wait_for_function("() => MUSIC._S.playing === 'rift'")      # 这次轮询处理完（压暗中到的 = 记下欠着；提亮中到的 = 旧的跳终态、新的开始压暗）
    # 中途按下舞台上的按钮：压暗还欠着的那次提交先做完（LANDING-PLAN §5.1）
    S.P.p.dispatch_event("#st-sw", "pointerdown", {"button": 0, "clientX": 1, "clientY": 1})
    assert S.js("() => STAGE.holding()") is False and S.js("() => STAGE._ST.last.playing") == "rift"
    S.P.p.dispatch_event("#st-sw", "pointerup")
    S.js("() => __moAdv(800, 16)")
    settled(S, "rift")
    S.close()


def test_language_change_mid_animation(env):
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    S.js("() => __moAdv(40, 16)")                          # 压暗中切语言：欠着的提交里就是英文
    S.js("() => setLang('en')")
    S.js("() => __moAdv(160, 16)")                         # 提亮中又切回中文
    S.js("() => setLang('zh')")
    S.js("() => __moAdv(40, 16)")
    S.js("() => setLang('en')")
    S.js("() => __moAdv(800, 16)")
    S.P.p.wait_for_function("() => document.documentElement.lang === 'en'")
    r = settled(S, "dragon")
    assert r["name"] == "Drake" or r["name"] == r["want"], r
    S.close()


def test_resize_mid_animation(env):
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    S.js("() => __moAdv(40, 16)")
    S.P.p.set_viewport_size({"width": 960, "height": 680})
    S.js("() => __moAdv(200, 16)")
    S.P.p.set_viewport_size({"width": 1920, "height": 1080})
    S.P.p.wait_for_function("() => Math.abs(STAGE._ST.waveW - document.querySelector('#st-wave').clientWidth) < 1")
    S.js("() => __moAdv(800, 16)")
    settled(S, "dragon")
    r = S.js("() => ({fit: STAGE._ST.fit.key.split('\\u0001')[1], w: STAGE._ST.el.name.clientWidth})")
    assert abs(float(r["fit"]) - r["w"]) < 1, r              # 大字按新窗口量过
    S.close()


# ---------------- 总开关：关掉 = 静态换字 ----------------
def test_master_switch_falls_back_to_static_swap(env):
    S = frozen(env, "full")
    S.js("() => { SILKFX.on = false; }")
    S.cur.update(playing="dragon", song="dragon-0", paused=False)
    S.P.p.wait_for_function("() => STAGE._ST.last.playing === 'dragon'")
    r = S.js(PROBE)
    assert r["name"] == "小龙" and not r["live"] and not r["hold"] and r["nop"] == "" and r["nd"] == 0, r
    S.cur["song"] = "dragon-1"
    S.P.p.wait_for_function("() => STAGE._ST.last.track === 'Kiln'")
    assert S.js("() => [MO.TL.live(), STAGE.holding(), SILKFX.n.scene, SILKFX.n.song]") == [False, False, 0, 0]
    S.close()


# ---------------- C3：按下试听 / 舞台按钮 = 扎一针 ----------------
PRESS = """(sel) => { const b = document.querySelector(sel), t = b.closest('.lg-name') ? b.closest('.lg-card') : b;
  return {tf: t.style.transform, op: t.style.opacity, eye: document.querySelectorAll('.sx-eye').length, eyeOp: (document.querySelector('.sx-eye') || {style: {}}).style.opacity || ''}; }"""


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
@pytest.mark.parametrize("sel", ["#lg-dragon .lg-act", "#st-sw", "#lg-rift .lg-name"])
def test_press_feedback(env, lv, sel):
    S = frozen(env, lv)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    f0 = S.js(PRESS, sel)                                  # pointerdown 当帧（不推时钟）
    S.js("() => __moAdv(96, 16)")
    f1 = S.js(PRESS, sel)
    S.P.p.mouse.up()
    S.js("() => __moAdv(200, 16)")
    end = S.js(PRESS, sel)
    if lv == "full":
        card = "lg-name" in sel
        assert f0["tf"] and ("scale" in f0["tf"]) != card and f0["eye"] == 1 and float(f0["eyeOp"]) > .3, f0
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", f1["tf"])]
        assert nums == ([2] if card else [1, .97]), f1                      # 走完 --d-instant：沉到底（卡片 2px；按钮 1px + .97）
        assert S.js("() => __moLog.filter(l => l.kind === 'eye').slice(-1)[0].end") <= 140 + 17
    elif lv == "lite":
        assert f0["tf"] == "" and f0["eye"] == 0 and f0["op"] and float(f0["op"]) < 1, f0
    else:
        assert f0 == {"tf": "", "op": "", "eye": 0, "eyeOp": ""}, f0
    assert end == {"tf": "", "op": "", "eye": 0, "eyeOp": ""}, end
    assert S.js("() => ['press', 'eye', 'release'].some(k => MO.TL.live(k))") is False   # （点试听会换场景：那条时间轴不归这里管）
    S.close()


def test_stage_buttons_do_not_get_global_needle(env):
    """舞台 / 卡片按钮只走自己的 ≤ 140ms 轻反馈，不出全局按下扎针（MOTION-DESIGN §9 ⑤）。"""
    S = frozen(env, "full")
    for sel in ("#lg-dragon .lg-act", "#st-sw", "#st-pp"):
        S.P.p.dispatch_event(sel, "pointerdown", {"button": 0, "clientX": 10, "clientY": 10})
        S.P.p.dispatch_event(sel, "pointerup")
    assert S.js("() => document.querySelectorAll('.mo-layer g').length") == 0
    S.close()


# ---------------- C10：回到配乐页卡片逐张挂上 ----------------
@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_cards_hang_in_on_return(env, lv):
    S = frozen(env, lv)
    S.js("() => NAV.go('party', 'key')")
    S.js("() => __moAdv(700, 16)")
    S.js("() => NAV.go('music', 'key')")
    f0 = S.js("() => [...document.querySelectorAll('#lkr .lg-card')].map(c => [c.style.opacity, c.style.transform])")
    if lv == "full":
        assert all(o == "0" and t == "translateY(-12px)" for o, t in f0), f0      # 第 0 帧就是起始态（不闪终态）
        S.js("(ms) => __moAdv(ms, 16)", 90 + 32 * 3 + 40)
        mid = S.js("() => [...document.querySelectorAll('#lkr .lg-card')].map(c => +(c.style.opacity || 1))")
        assert mid[0] > mid[4] and mid[0] > 0, mid                                 # 逐张错开
    else:
        assert all(o == "" and t == "" for o, t in f0), f0
    S.js("() => __moAdv(1200, 16)")
    end = S.js("() => [...document.querySelectorAll('#lkr .lg-card')].map(c => c.style.opacity + c.style.transform).join('')")
    assert end == "" and S.js("() => MO.activeCount()") == 0
    assert S.js("SILKFX.n.entry") == (1 if lv == "full" else 0)
    S.close()


# ---------------- A11：节拍只在 full ----------------
@pytest.mark.parametrize("lv", ["full", "lite"])
def test_beat_drives_playhead_glow_only_in_full(env, lv):
    S = SK.Stage(env, look="silk", motion=lv)
    vals = set()

    def sample():
        vals.add(S.js("() => getComputedStyle(STAGE._ST.el.ph, '::before').opacity"))
        return len(vals) >= 3
    got = wait_until(S.P.p, sample, timeout=2500 if lv == "full" else 1200, step=30)
    if lv == "full":
        assert got and all(.85 - 1e-3 <= float(v) <= 1 for v in vals), vals         # 亮度变化 ≤ 15%
    else:
        assert vals == {"1"}, vals
    S.close()
