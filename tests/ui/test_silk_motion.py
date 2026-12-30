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
    base: MO.G.base, front: MO.G.front, ghost: !!MO.G.ghost, dim: MO.G.dim == null ? 1 : MO.G.dim, live: MO.TL.live(), hold: STAGE.holding(), chip: q('#phase').textContent,
    hl: [...document.querySelectorAll('#lkr .lg-card[data-state=playing]')].filter(c => +getComputedStyle(c, '::after').opacity > .5).length,
    vis: [...document.querySelectorAll('#lkr .lg-card')].filter(c => (c.dataset.state === 'playing' || c.classList.contains('sx-was')) && +getComputedStyle(c, '::after').opacity > .1).length,
    wseed: MUSIC._WV.seed.split('|')[0], ctfn: (pc.length ? document.querySelector('#lkr .lg-card[data-state=playing]').style.transform : ''),
    th: document.querySelectorAll('.sx-th').length, pin: document.querySelectorAll('.sx-pin').length, t: MO.now(),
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
    """(差超过 NOISE_DIFF 级的像素数, 最大通道差, 范围)。"""
    from PIL import ImageChops
    d = ImageChops.difference(a, b)
    m = max(hi for lo, hi in d.getextrema())
    g = d.convert("L").point(lambda v: 255 if v > NOISE_DIFF else 0)
    return sum(g.histogram()[1:]), m, g.getbbox()


# 「最后一帧 = 静态」的像素容差（PM 裁定 ⑤，2026-12-30：写成具名常量、注明出处，不许放大——见 test_last_frame_tolerance_is_frozen）。
# 出处：同一页两次光栅化之间的噪声，2026-12-30 本地无头 Chromium（软件光栅、tests/ui/ci 的字体配置）实测，和动效无关（off 档一帧动画都没有也会出现）：
#   - 渐变 / 半透明面整片差 1 级（换场景后 --accent 变过；scene-off 一轮 2.8 万个像素、全部只差 1）——差 ≤ NOISE_DIFF（2 级）的不数；
#   - clip-path 斜边（组标签燕尾、垂旗尾巴压着页脚花边）的抗锯齿差到 10 级，最多十几个像素 → 上限 NOISE_PX 个像素、最大差 NOISE_LV 级。
# 只放过这个量级。任何留下的行内透明度 / 位移（大字 .9、歌名 translateY 1px、垂旗 --sx-hi .5）都是成千上万个像素、几十级的差（变异测试见 PR 描述）
NOISE_DIFF = 2     # 每个通道差 ≤ 2 级不算「不同」
NOISE_PX = 64      # 差 > NOISE_DIFF 的像素最多 64 个
NOISE_LV = 12      # 最大通道差 ≤ 12 级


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
        if lv == "full":
            # 针、淡影（针没走到的地方是旧丝带）真的有；换场景另有幕布褶线、大字下面那道平针
            assert any(x["nd"] == 1 for x in fr) and any(0 < x["front"] < 1 and x["ghost"] for x in fr), fr
            if what == "scene":
                assert any(x["fold"] not in ("", "|") for x in fr) and any(x["th"] == 1 for x in fr)
            else:
                assert any("translateY" in x["stf"] for x in fr)
        for x in [f0] + fr:
            assert x["was"] == 0 and x["hl"] == 1, x       # pr6b：任何一帧只有一面「正在放」的旗（旧旗不和新旗同时亮）
    end = S.js(PROBE)
    assert end["name"] == new_name and end["title"] == new_title and not end["hold"], end
    assert (end["nop"], end["sop"], end["eop"], end["stf"], end["nd"], end["was"], end["hi"], end["fold"], end["ctf"], end["th"]) == ("", "", "", "", 0, 0, 0, "|", "", 0), end
    assert [end["base"], end["front"], end["ghost"], end["dim"]] == [1, 1, False, 1]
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
    left: document.querySelectorAll('.sx-nd, .sx-was, .sx-eye, .sx-pin, .sx-th, .sx-pat, .sx-ring').length + [...document.querySelectorAll('#lkr [style]')].filter(n => /opacity|transform|--sx-hi/.test(n.getAttribute('style'))
      && !n.matches('.st-tp, .st-ph, .st-pp, .st-cvp, .lg-name, .st-title, .lg-now, .st-name')).length + document.querySelectorAll('#lkr [style*="--sx-fs"]').length,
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
PRESS = """(sel) => { const b = document.querySelector(sel), t = b.closest('.lg-card') || b, pin = document.querySelector('.sx-pin'), o = s => { const n = document.querySelector(s); return n ? +getComputedStyle(n).opacity : 0; };
  return {tf: t.style.transform, op: t.style.opacity, eye: document.querySelectorAll('.sx-eye').length, eyeOp: (document.querySelector('.sx-eye') || {style: {}}).style.opacity || '',
    pin: pin ? +getComputedStyle(pin).opacity : 0, pat: o('.sx-pat'), ring: o('.sx-ring'), marks: document.querySelectorAll('.sx-pat, .sx-ring').length}; }"""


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
    card = sel.startswith("#lg-")                   # pr6c：按在卡片上（名字或试听钮）= 整面布被针压下去 3px + .98；舞台按钮 = 沉 1px + .95（播放键 .92）
    if lv == "full":
        assert f0["tf"] and f0["eye"] == 1 and float(f0["eyeOp"]) > .3, f0
        assert (f0["pin"] > .5) == card and (f0["pat"] > .8) == card and (f0["ring"] > .8) != card, f0   # 平针 + 压痕（卡片）/ 平针圈（按钮）：pointerdown 当帧就在
        want = [3, .98] if card else [1, .95]
        for x in (f0, f1):                                                  # pr6c：pointerdown 当帧就沉到底（不再在 --d-instant 里慢慢沉，首帧只有 40%）
            nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", x["tf"])]
            assert nums == want, (x, want)
        assert S.js("() => __moLog.filter(l => l.kind === 'eye').slice(-1)[0].end") <= 140 + 17
    elif lv == "lite":
        assert f0["tf"] == "" and f0["eye"] == 0 and f0["pin"] == 0 and f0["op"] and float(f0["op"]) < 1, f0
    else:
        assert f0 == {"tf": "", "op": "", "eye": 0, "eyeOp": "", "pin": 0, "pat": 0, "ring": 0, "marks": 0}, f0
    end = {k: v for k, v in end.items() if k not in ("pin", "pat", "ring")}
    assert end == {"tf": "", "op": "", "eye": 0, "eyeOp": "", "marks": 0}, end
    assert S.js("() => ['press', 'eye', 'release'].some(k => MO.TL.live(k))") is False   # （点试听会换场景：那条时间轴不归这里管）
    S.js("(ms) => __moAdv(ms, 16)", 1900)                  # 试听钮留着的那道线：--d-hold 内没被换场景接走就淡掉
    assert S.js("() => [document.querySelectorAll('.sx-pin').length, MO.TL.live('pin')]") == [0, False]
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
        # 缎带也从 0 起（pr6c：硬切以后针在按键那一帧就起走，第 0 帧最多缝出一点点）
        assert S.js("() => [...document.querySelectorAll('#lkr .lg-grp')].every(g => parseFloat(g.style.getPropertyValue('--sx-rb')) <= .05)")
        seen = []
        for _ in range(40):                                                         # 逐帧：针在走时，针左边的卡已经挂好、右边的还没开始
            S.js("() => __moAdv(16, 16)")
            mid = S.js("""() => ({op: [...document.querySelectorAll('#lkr .lg-card')].map(c => +(c.style.opacity || 1)),
              rb: [...document.querySelectorAll('#lkr .lg-grp')].map(g => g.style.getPropertyValue('--sx-rb')), nd: document.querySelectorAll('#lkr .sx-nd').length})""")
            if mid["nd"] == 1 and mid["op"][0] == 1 and mid["op"][-1] == 0 and mid["rb"][0] == "" and mid["rb"][-1] != "":
                seen.append(mid)
        assert seen, mid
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
        cs = S.js("() => { const c = getComputedStyle(STAGE._ST.el.ph, '::before'); return [c.opacity, c.scale]; }")
        vals.add((cs[0], cs[1]))
        # full：等到取到一次接近重拍的值再停（透明度 > .9 = 拍子 > .33，每拍约 80ms）——只数「3 个不同的值」可能全落在拍子的低谷里（CI 上取到的最大放大只有 1.0036）
        return len(vals) >= 3 and (lv != "full" or any(float(o) > .9 for o, _ in vals))
    got = wait_until(S.P.p, sample, timeout=4000 if lv == "full" else 1200, step=30)
    if lv == "full":
        assert got and all(.85 - 1e-3 <= float(o) <= 1 for o, _ in vals), vals     # 亮度变化 ≤ 15%
        # pr6b：光晕随拍放大，≤ 4%（SKILL §3.6）；放大和透明度是同一个 --beat 推的：scale = 1 + .04 × (透明度 − .85) / .15
        for o, k in vals:
            v = float(k.split()[0]) if k not in ("none", "") else 1
            assert 1 - 1e-3 <= v <= 1.04 + 1e-3 and abs(v - (1 + .04 * (float(o) - .85) / .15)) < 2e-3, vals
    else:
        assert {o for o, _ in vals} == {"1"} and {k for _, k in vals} <= {"none", "1"}, vals
    S.close()


# ---------------- PM 裁定 ⑤：「最后一帧 = 静态」的容差不许放大 ----------------
def test_last_frame_tolerance_is_frozen():
    """容差的出处见常量上面的注释（2026-12-30 光栅噪声实测、PM 裁定 2026-12-30）。要放宽必须先改这条测试，也就是要 PM 批。"""
    assert (NOISE_DIFF, NOISE_PX, NOISE_LV) == (2, 64, 12)


# ---------------- PM 裁定 ②：换场景落定 ≤ 200ms（提亮 --d-fast） ----------------
SETTLE_MS = 200       # LANDING-PLAN §5.3「落定 ≤ 200ms（丝绸）」，硬门槛


def _settle_frozen(S, kind, keys):
    """冻结时钟每 4ms 推一步，返回「从时间轴原点 t0（= 输入时刻 − 1 帧，比输入早，偏严）到所有文字面透明度 ≥ .99」的毫秒数。"""
    log = S.js("(k) => __moLog.filter(l => l.kind === k).slice(-1)[0]", kind)
    for _ in range(200):
        r = S.js("""(ks) => { const e = STAGE._ST.el; return {now: MO.now(), ok: !STAGE.holding() && ks.every(k => { const v = e[k].style.opacity; return v === '' || +v >= .99; })}; }""", keys)
        if r["ok"]:
            return r["now"] - log["t0"]
        S.js("() => __moAdv(4, 4)")
    raise AssertionError("没有落定")


def test_scene_settle_within_200ms_frozen(env):
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    ms = _settle_frozen(S, "scene", ["name", "song", "eb"])
    assert ms <= SETTLE_MS, ms                    # --d-instant 80 + --d-fast 的 ease-out 到 .99（≈ 84）≈ 164；--d-base 时 ≈ 212
    S.close()


# 真实时间：MutationObserver 记「写出 ≥ .99 的那一帧」（时间轴在共享时钟的 rAF 里写，这一帧随后就画），起点 = 压暗开始那一刻（轮询处理里）
REAL_SETTLE = """(to) => new Promise(res => { const e = STAGE._ST.el; let t0 = null, out = null;
  const h0 = STAGE.fx.hold; STAGE.fx.hold = function () { const r = h0.apply(this, arguments); if (r && t0 == null) t0 = performance.now(); return r; };
  const mo = new MutationObserver(() => { if (t0 == null || out != null || STAGE.holding() || e.name.textContent !== sceneName(to)) return;
    if ([e.name, e.song, e.eb].every(n => n.style.opacity === '' || +n.style.opacity >= .99)) out = performance.now() - t0; });
  for (const n of [e.name, e.song, e.eb]) mo.observe(n, {attributes: true, attributeFilter: ['style'], childList: true, subtree: true, characterData: true});
  const g = () => { if (out != null || (t0 != null && performance.now() - t0 > 1500)) { mo.disconnect(); STAGE.fx.hold = h0; res(out); } else requestAnimationFrame(g); };
  requestAnimationFrame(g); })"""


@pytest.mark.timing
def test_scene_settle_within_200ms_real_time(env):
    S = SK.Stage(env, look="silk", motion="full")
    got = []
    for to in ("dragon", "rift", "lobby"):
        S.P.p.evaluate("(to) => { window.__st = (" + REAL_SETTLE + ")(to); }", to)
        S.cur.update(playing=to, song=f"{to}-0", paused=False)
        got.append(S.P.p.evaluate("() => window.__st"))
        S.P.p.wait_for_function("() => !MO.TL.live()")
    assert all(v is not None for v in got), got
    assert sorted(got)[1] <= SETTLE_MS, got       # 中位（3 次）；无头软件光栅的帧是 16.7 / 33ms 一档，单次会多出一档
    S.close()


# ---------------- A2b 起线（没在放 → 放）/ A2 打结（暂停 → 继续） ----------------
PPROBE = """() => { const e = STAGE._ST.el, o = n => n.style.opacity;
  const pc = [...document.querySelectorAll('.lg-card[data-state=playing]')];
  return {state: STAGE._ST.last.state, title: e.title.textContent, songHidden: e.song.hidden, msgHidden: e.msg.hidden, kk: e.kk.textContent,
    sop: o(e.song), eop: o(e.eb), nop: o(e.name), stf: e.song.style.transform, k: e.ph.style.getPropertyValue('--sx-k'),
    hi: pc.map(c => c.style.getPropertyValue('--sx-hi')).join(','), base: MO.G.base, front: MO.G.front, live: MO.TL.live('play'), any: MO.TL.live(),
    lag: Math.max(0, ...[e.name, e.song, e.eb].map(n => n.style.opacity === '' ? 0 : Math.abs(+getComputedStyle(n).opacity - +n.style.opacity))),
    cop: Math.min(...[e.name, e.song, e.eb].map(n => +getComputedStyle(n).opacity)), n: SILKFX.n.play}; }"""
CLEAN = {"sop": "", "eop": "", "nop": "", "stf": "", "k": "", "hi": "", "base": 1, "front": 1, "live": False}


def _clean(x):
    return {k: x[k] for k in CLEAN}


def _press_play(S):
    S.js("() => document.querySelector('#st-pp').click()")      # 真按钮的 click（不走 pointerdown：按下的扎一针另有测试）


def _play_frames(S, limit=400):
    fr = []
    for _ in range(int(limit / 16)):
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(PPROBE))
        if not fr[-1]["live"]:
            break
    return fr


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_play_start_frames_and_last_frame_static(env, lv):
    """没在放 → 按 ▶：后端确认的那次提交里同步写出第一帧（歌名行 / 眉标从 .3 起、不闪终态）；full 有线结 scale、丝带门控，lite 只有透明度，off 瞬时；
    --d-fast（lite --d-lite）内走完，收尾清干净，最后一帧和静态（总开关关掉走同一遍）逐像素一致。"""
    S = frozen(env, lv, playing="")
    before = S.js(PPROBE)
    assert before["state"] == "idle" and before["songHidden"] and not before["live"], before
    _press_play(S)
    if lv == "off":
        S.P.p.wait_for_function("() => STAGE._ST.last.state === 'play'")
    else:
        S.P.p.wait_for_function("() => MO.TL.live('play')")
    f0 = S.js(PPROBE)
    assert f0["state"] == "play" and not f0["songHidden"] and f0["msgHidden"] and f0["title"] == "Night Harbor", f0   # 一套数据：同一帧整份提交
    if lv == "off":
        assert _clean(f0) == CLEAN and f0["n"] == 0, f0
    else:
        # 第一帧：新出现的歌名行、眉标已经看得见（≥ .3），但不是终态（不闪）
        assert .3 <= float(f0["sop"]) < .95 and .3 <= float(f0["eop"]) < .95, f0
        if lv == "full":
            assert .6 <= float(f0["k"]) < 1 and 0 < f0["base"] < 1 and "translateY" in f0["stf"] and f0["hi"] and float(f0["hi"]) < 1, f0
        else:
            assert f0["k"] == "" and f0["stf"] == "" and f0["base"] == 1 and f0["hi"] and float(f0["hi"]) < 1, f0
        fr = _play_frames(S)
        assert fr and not fr[-1]["live"] and len(fr) * 16 <= (140 if lv == "full" else 150) + 16, len(fr)
        for x in [f0] + fr:
            assert x["state"] == "play" and x["title"] == "Night Harbor", x
            for k in ("sop", "eop"):
                assert x[k] == "" or float(x[k]) >= .3 - 1e-3, x
            assert x["lag"] < .01, x                  # 画出来的就是时间轴写的值（lite 的全局过渡被压掉）
            if lv == "lite":
                assert x["k"] == "" and x["stf"] == "" and x["base"] == 1, x
        log = S.js("() => __moLog.filter(l => l.kind === 'play').slice(-1)[0]")
        assert log["how"] == "end" and log["input"] - log["t0"] <= 17, log
        assert log["end"] <= (140 if lv == "full" else 150) + 17, log
    end = S.js(PPROBE)
    assert _clean(end) == CLEAN and end["cop"] >= .999, end
    S.P.p.wait_for_function("() => { const m = STAGE._ST.last; return !!m.ord && m.ord.n === 3 && !MO.TL.live(); }")
    S.polls(1)
    S.js(STATIC)
    a = png(S)
    # 静态参照：总开关关掉，停掉 → 再放一遍，拍同一状态
    S.js("() => { SILKFX.on = false; }")
    S.cur.update(playing="", song="")
    S.P.p.wait_for_function("() => STAGE._ST.last.state === 'idle'")
    _press_play(S)
    S.P.p.wait_for_function("() => { const m = STAGE._ST.last; return m.state === 'play' && !!m.ord && m.ord.n === 3; }")
    S.polls(1)
    assert S.js("() => MO.TL.live()") is False
    S.js(STATIC)
    b = png(S)
    n, mx, box = diff_px(a, b)
    if n and os.environ.get("PR6_DUMP"):
        a.save(f"/tmp/px-play-{lv}-a.png"); b.save(f"/tmp/px-play-{lv}-b.png")
    assert n <= NOISE_PX and mx <= NOISE_LV, (n, mx, box)
    S.close()


def test_play_start_settle_within_200ms_frozen(env):
    S = frozen(env, "full", playing="")
    _press_play(S)
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    ms = _settle_frozen(S, "play", ["song", "eb"])
    assert ms <= SETTLE_MS, ms
    S.js("() => __moAdv(200, 16)")
    assert S.js("() => __moLog.filter(l => l.kind === 'play').slice(-1)[0].end") <= SETTLE_MS
    S.close()


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_resume_knot(env, lv):
    """暂停 → 继续（A2 打结）：full = 线结 .75 → 1 + 眉标 .3 → 1；lite = 只有眉标透明度；歌名行、丝带门控不动；走完清干净。"""
    S = frozen(env, lv)
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    n0 = S.js("SILKFX.n.play")
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    f0 = S.js(PPROBE)
    assert f0["state"] == "play" and .3 <= float(f0["eop"]) < .95 and f0["sop"] == "" and f0["stf"] == "" and f0["base"] == 1, f0
    if lv == "full":
        assert .75 <= float(f0["k"]) < 1, f0
    else:
        assert f0["k"] == "", f0
    fr = _play_frames(S)
    assert fr and not fr[-1]["live"] and S.js("SILKFX.n.play") == n0 + 1
    assert _clean(S.js(PPROBE)) == CLEAN
    S.close()


def test_play_repress_mid_animation(env):
    """起线走到一半再按（= 暂停）：起线直接跳终态、没有残留；再按（继续）= 打结从头播，落定后干净。"""
    S = frozen(env, "full", playing="")
    _press_play(S)
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    S.js("() => __moAdv(48, 16)")
    mid = S.js(PPROBE)
    assert mid["live"] and float(mid["sop"]) < 1
    S.P.p.click("#st-pp")                                       # 暂停（乐观生效：同一个任务里提交）
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    x = S.js(PPROBE)
    assert x["state"] == "pause" and _clean(x) == CLEAN, x
    assert S.js("() => __moLog.filter(l => l.kind === 'play').slice(-1)[0].how") == "finish"
    S.P.p.click("#st-pp")                                       # 继续
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    f0 = S.js(PPROBE)
    assert .75 <= float(f0["k"]) < 1 and f0["sop"] == "", f0  # 从头播的是「打结」（继续），不是接着上一次的起线
    _play_frames(S)
    end = S.js(PPROBE)
    assert end["state"] == "play" and _clean(end) == CLEAN, end
    S.close()


def test_play_master_switch_off(env):
    S = frozen(env, "full", playing="")
    S.js("() => { SILKFX.on = false; }")
    _press_play(S)
    S.P.p.wait_for_function("() => STAGE._ST.last.state === 'play'")
    r = S.js(PPROBE)
    assert _clean(r) == CLEAN and r["n"] == 0, r
    S.close()


# ---------------- PM 裁定 ④：「跳到播放控制」在可按状态变了时照样更新（新外观 + 经典 + 换外观之后） ----------------
SKIPN = """() => { if (!window.__skN) { window.__skN = {later: 0}; const l = SKIP.later; SKIP.later = function () { __skN.later++; return l.apply(this, arguments); }; } return __skN.later; }"""
LINK = "() => document.querySelector('#skip-play').hidden"


def _skip_new_look_cycle(S):
    """新外观：音量组件藏起来（这样播放控制里只剩 ▶ / 换一首 这几颗按钮），读不出（▶ 禁用）→ 链接藏起来；读到了（▶ 能按）→ 链接回来。
    返回每一步 SKIP.later 的次数增量。"""
    S.js("() => { document.querySelector('#st-ctl .ms-vol').hidden = true; SKIP.sync(); }")
    assert S.js(LINK) is False and S.js("() => SKIP.target().id") == "st-pp"
    n0 = S.js(SKIPN)
    S.polls(3)
    quiet_n = S.js(SKIPN) - n0                               # 轮询照常提交、可按状态没变：不排
    S.js("() => STAGE.load('err', {code: 'x'}, STAGE._ST.load.seq)")      # enabled → disabled
    S.P.p.wait_for_function(LINK)
    assert S.js("() => [document.querySelector('#st-pp').disabled, SKIP.target()]") == [True, None]
    n1 = S.js(SKIPN)
    S.polls(3)
    quiet_n += S.js(SKIPN) - n1
    S.js("() => STAGE.load('ok', null, STAGE._ST.load.seq)")              # disabled → enabled
    S.P.p.wait_for_function("() => !document.querySelector('#skip-play').hidden")
    assert S.js("() => SKIP.target().id") == "st-pp"
    return quiet_n, S.js(SKIPN) - n0


@pytest.mark.parametrize("look", ["silk", "poster"])
def test_skip_link_follows_controls_enabled_state(env, look):
    S = SK.Stage(env, look=look, motion="off", playing="")
    S.js(SKIPN)
    quiet_n, total = _skip_new_look_cycle(S)
    assert quiet_n == 0, quiet_n                              # 门控：没变就不排 rAF（去掉门控 = 每次轮询都排，这里变红）
    assert total == 2, total                                  # 两次变化各排一次
    # 换外观：新 → 经典 → 新，照样跟着变
    S.js("() => LOOK.apply('', {instant: true})")
    S.js(f"() => LOOK.apply('{look}', {{instant: true}})")
    S.P.p.wait_for_function("() => STAGE.on() && !!STAGE._ST.last")
    quiet_n, total = _skip_new_look_cycle(S)
    assert quiet_n == 0 and total == 2, (quiet_n, total)
    S.close()


def test_skip_link_classic_follows_disabled_and_look_switch(env):
    """经典：播放器按钮全禁掉、又没有别的可聚焦控件（音量、播放列表藏起来）→ 链接藏起来；按钮能按了 → 回来。只改 disabled 也算（SKIP.watch 观察 disabled）。
    换到丝绸再换回经典后照样跟着变。"""
    S = SK.Stage(env, look="", motion="off")
    S.P.p.wait_for_function("() => !document.querySelector('#skip-play').hidden")

    def cycle():
        S.js("() => { for (const n of document.querySelectorAll('#mstrip .ms-vol, #mstrip .ms-ql')) n.hidden = true; }")   # 只剩按钮（音量滑轨、播放列表行带 tabindex）
        S.P.p.wait_for_function("() => SKIP.target() && !document.querySelector('#skip-play').hidden")
        S.js("() => { for (const b of document.querySelectorAll('#mstrip button')) b.disabled = true; }")   # enabled → disabled
        S.P.p.wait_for_function(LINK)
        assert S.js("() => SKIP.target()") is None
        S.js("() => { document.querySelector('#mstrip .ms-pp').disabled = false; }")                     # disabled → enabled
        S.P.p.wait_for_function("() => !document.querySelector('#skip-play').hidden")
        assert S.js("() => SKIP.target().classList.contains('ms-pp')") is True
        S.js("() => { for (const b of document.querySelectorAll('#mstrip button')) b.disabled = false; for (const n of document.querySelectorAll('#mstrip .ms-vol, #mstrip .ms-ql')) n.hidden = false; }")
    cycle()
    S.js("() => LOOK.apply('silk', {instant: true})")
    S.P.p.wait_for_function("() => STAGE.on() && SKIP.target() && SKIP.target().id === 'st-pp'")
    S.js("() => LOOK.apply('', {instant: true})")
    S.P.p.wait_for_function("() => !STAGE.on() && !document.querySelector('#skip-play').hidden")
    cycle()
    S.close()


# ---------------- pr6b（评审 ui-critic/reviews/landing-pr6-motion.md 的硬问题）----------------
TICK1 = "() => MUSIC.tick(MO.now(), {energy: .5, pulse: .5, once: true})"   # 冻结时钟下补 index.html 那一个 rAF 会做的事（推音浪数据 / 播种）：r1 的「波形先换」就出在这一步


def _frames_with_tick(S, limit=700):
    fr = [S.js(PROBE)]
    for _ in range(int(limit / 16)):
        S.js("() => __moAdv(16, 16)")
        S.js(TICK1)
        fr.append(S.js(PROBE))
        if not fr[-1]["live"]:
            break
    return fr


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", ["scene", "song", "click"])
def test_one_flag_and_wave_never_leads_title(env, lv, what):
    """硬问题 2 / 3：冻结时钟逐帧（每帧也像 rAF 一样推一次音浪），任何一帧
    ① 只有一面「正在放」的旗（::after 透明度 > .5 的 data-state=playing 卡 = 1 张）；② 波形播种用的歌 = 屏上歌名（波形不比标题先换）。
    click = 真鼠标点卡片上的试听钮（按下那一帧起就逐帧看）。新旗在提交那一帧就开始抬起（不晚一拍）。"""
    S = frozen(env, lv)
    S.js(TICK1)
    if what == "click":
        b = S.P.p.locator("#lg-dragon .lg-act").bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down()
        S.P.p.mouse.up()
        S.P.p.wait_for_function("() => MO.TL.live('scene')")
    elif what == "scene":
        to_scene(S, "dragon", lv)
    else:
        S.cur["song"] = "lobby-1"
        S.P.p.wait_for_function("() => MO.TL.live('song')")
    fr = _frames_with_tick(S)
    assert len(fr) > 4 and not fr[-1]["live"], len(fr)
    for x in fr:
        assert x["hl"] == 1 and x["vis"] == 1, x                            # 亮着的（> .5）正好一面，看得见的（> .1）也只有这一面
        assert x["wseed"] == x["title"], x
    swap = next(i for i, x in enumerate(fr) if not x["hold"])
    if lv == "full" and what != "song":
        assert fr[swap]["ctfn"].startswith("translateY"), fr[swap]           # 新旗：提交那一帧已经在抬（不再晚 80ms）
    S.close()


GHOST_H = """() => { const c = document.querySelector('#st-cv'), g = c.getContext('2d'), x = Math.round(c.width * .8), d = g.getImageData(x, 0, 1, c.height).data;
  let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 6) n++; return n / (Math.min(2, devicePixelRatio || 1)); }"""


@pytest.mark.parametrize("what", ["scene", "song"])
def test_old_wave_stays_as_ghost_and_stitch_within_300ms(env, what):
    """硬问题 4：换场景 / 换歌时旧丝带不塌成一根平线——针还没走到的地方（波形 80% 处）一直有旧丝带的淡影（高度 ≥ 8px，平线只有 1–2px）；
    针从提交那一帧起走、≤ 300ms 走完（门控 front 到 1）。"""
    S = frozen(env, "full")
    S.js(TICK1)
    h0 = S.js(GHOST_H)
    if what == "scene":
        to_scene(S, "dragon", "full")
    else:
        S.cur["song"] = "lobby-1"
        S.P.p.wait_for_function("() => MO.TL.live('song')")
    log = S.js("(k) => __moLog.filter(l => l.kind === k).slice(-1)[0]", what)
    hs, t_commit, t_done = [], None, None
    for _ in range(60):
        x = S.js(PROBE)
        if t_commit is None and not x["hold"]:
            t_commit = x["t"]
        if t_commit is not None and t_done is None and x["front"] >= 1:
            t_done = x["t"]
        if x["front"] < .75:                                           # 针还没走到 80% 处
            hs.append(S.js(GHOST_H))
        if not x["live"]:
            break
        S.js("() => __moAdv(8, 8)")
    assert h0 >= 12, h0
    assert hs and min(hs) >= 8, (h0, hs)
    assert t_commit is not None and t_done is not None and t_done - t_commit <= 300, (t_commit, t_done, log)
    S.close()


def test_song_settle_within_200ms_frozen(env):
    """PM：换歌的字落定（歌名行透明度 ≥ .99）≤ 200ms（原来 --d-enter ≈ 330ms）；针是另外的尾巴（≤ 300ms，上一条）。"""
    S = frozen(env, "full")
    S.cur["song"] = "lobby-1"
    S.P.p.wait_for_function("() => MO.TL.live('song')")
    ms = _settle_frozen(S, "song", ["song"])
    assert ms <= SETTLE_MS, ms
    S.close()


CARD_BOX = "(s) => { const r = document.querySelector(s).closest('.lg-card').getBoundingClientRect(); return {x: r.left - 8, y: r.top - 16, width: r.width + 16, height: r.height + 24}; }"


@pytest.mark.parametrize("sel", ["#lg-dragon .lg-act", "#lg-rift .lg-name"])
def test_click_pressed_state_on_pointerdown_frame(env, sel):
    """硬问题 1：按下卡片（试听钮 / 名字）那一帧——不推时钟、不等轮询——被按的那一行已经有看得见的按下态（行附近 ≥ 400 个像素变了：旗下沉 + 顶边平针）。
    试听钮松手后线留在旗上，换场景提交时交给新旗、跟着提亮收掉。"""
    from PIL import Image
    S = frozen(env, "full")
    box = S.js(CARD_BOX, sel)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    a = Image.open(io.BytesIO(S.P.p.screenshot(clip=box))).convert("RGB")
    S.P.p.mouse.down()
    c = Image.open(io.BytesIO(S.P.p.screenshot(clip=box))).convert("RGB")
    n, mx, _ = diff_px(a, c)
    assert n >= 5000 and mx >= 60, (n, mx)                                # pr6c：整面布压下去 + 压痕（pr6b 只有 1.8k：一条细虚线，评审 5/5 看不出按下）
    moved = S.js("(s) => document.querySelector(s).closest('.lg-card').getBoundingClientRect().top", sel) - box["y"] - 16
    assert moved >= 2.5, moved                                            # 当帧就沉下去 ≥ 2.5px（pr6b 首帧 1.4px）
    S.P.p.mouse.up()
    S.js("() => __moAdv(200, 16)")
    pins = S.js("() => document.querySelectorAll('.sx-pin').length")
    if "lg-act" in sel:
        assert pins == 1                                                  # 松手后线还在（等后端换场景）
        S.P.p.wait_for_function("() => MO.TL.live('scene') || STAGE._ST.last.playing === 'dragon'")
        S.js("() => __moAdv(900, 16)")
        assert S.js("() => [document.querySelectorAll('.sx-pin').length, MO.TL.live()]") == [0, False]
    else:
        assert pins == 0                                                  # 点名字（开选歌面板）：松手就收
    S.close()


def test_beat_is_perceptible_but_capped(env):
    """硬问题 6：同一份音浪数据，--beat 0 和 1 各画一帧（线结光晕 + 刚缝好的那段丝带）：播放头附近看得出来（≥ 600 个像素变了 ≥ 8 级），
    但每个像素的亮度变化 ≤ 15%（≤ 38 级，SKILL §3.6）；lite 下同样的操作一个像素都不变（--beat 不读、丝带不画这一层）。"""
    from PIL import Image
    out = {}
    for lv in ("full", "lite"):
        S = frozen(env, lv)
        S.js("() => { MUSIC.curPos = () => 100; }")
        S.js(TICK1)
        box = S.js("""() => { const p = STAGE._ST.el.ph.getBoundingClientRect(), w = STAGE._ST.el.wave.getBoundingClientRect();
          return {x: p.left - 60, y: w.top, width: 240, height: w.height}; }""")
        shots = []
        for bt in (0, 1):
            S.js("""(b) => { const ph = STAGE._ST.el.ph; if (MO.level() === 'full') { ph.style.setProperty('--beat', String(b)); }
              MUSIC._WV.last = {t: 1, energy: .5, beat: b}; MUSIC._SG.key = ''; STAGE.tick(MO.now(), MO.level() === 'full'); }""", bt)
            shots.append(Image.open(io.BytesIO(S.P.p.screenshot(clip=box))).convert("L"))
        d = [abs(p - q) for p, q in zip(shots[0].getdata(), shots[1].getdata())]
        out[lv] = (sum(1 for v in d if v >= 8), max(d))
        S.close()
    assert out["full"][0] >= 600 and out["full"][1] <= 38, out
    assert out["lite"] == (0, 0), out


def test_flag_has_no_separate_delay(env):
    """问题 7（选「去掉延迟」）：新旗的透明度和抬起都在大字换字的同一帧开始（时间轴里没有比提交更晚开始的旗分段）。"""
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    fr = []
    for _ in range(30):
        fr.append(S.js("() => { const c = document.querySelector('#lg-dragon'); return {hold: STAGE.holding(), hi: c.style.getPropertyValue('--sx-hi'), tf: c.style.transform}; }"))
        S.js("() => __moAdv(8, 8)")
    i = next(k for k, x in enumerate(fr) if not x["hold"])
    assert fr[i]["hi"] and .6 <= float(fr[i]["hi"]) < 1 and fr[i]["tf"].startswith("translateY"), fr[i]
    assert all(x["hi"] == "" and x["tf"] == "" for x in fr[:i]), fr[:i]
    S.close()


# ---------------- pr6c（评审 ui-critic/reviews/landing-pr6b-motion.md 的 4 个必修项）----------------
# 不钉 MUSIC.curPos：换歌走产品自己的路径（轮询带回 → MUSIC.onState 写 S.pos → curPos → stage.js progress）。测试桩后端每次都报 pos = 30，
# 这里只把换到的那首按真后端的样子报：从 0 起、按真实时间往前走
FREEZE_POS = ("() => { window.__flowHold = true; window.__moManual = true; document.activeElement && document.activeElement.blur();"
              " document.querySelector('#flow').style.visibility = 'hidden'; let t1 = null; const o = MUSIC.onState;"
              " MUSIC.onState = function (s) { if (s && s.song === 'lobby-1') { if (t1 == null) t1 = performance.now(); s = Object.assign({}, s, {pos: (performance.now() - t1) / 1000}); }"
              " return o.call(this, s); }; }")
SONGP = """() => { const e = STAGE._ST.el, m = STAGE._ST.last, c = m && e.cards[m.playing]; return {title: e.title.textContent, tp: e.tp.textContent,
  rem: c ? c.rem.textContent : '', x: e.ph._x, k: e.pp.style.getPropertyValue('--st-k'), hold: STAGE.holding(), live: MO.TL.live()}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_song_change_progress_commits_with_title_and_never_runs_backwards(env, lv):
    """必修 1：换歌提交那一帧（标题已是新歌）播放头、时间读数、卡片「还剩」、播放键进度环也已经是新歌的位置（0:00 / 还剩 3:20），
    之后只往前走——不再从 0:30 倒着退回 0:00（和从左往右缝的新波形方向相反）。每帧先补 index.html 那一个 rAF（STAGE.tick）、再推共享时钟（最坏的次序）。"""
    S = SK.Stage(env, look="silk", motion=lv)
    S.js(FREEZE_POS)
    S.js("() => STAGE.tick(performance.now(), false)")
    sec = lambda v: int(v.split(":")[0]) * 60 + int(v.split(":")[1])
    before = S.js(SONGP)
    assert 30 <= sec(before["tp"]) <= 33 and before["x"] > 100, before      # （桩后端报 30，两次轮询之间按真实时间插值）
    S.cur["song"] = "lobby-1"
    S.P.p.wait_for_function("() => MO.TL.live('song')")
    fr = [S.js(SONGP)]
    for _ in range(40):
        S.js("() => STAGE.tick(performance.now(), false)")
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(SONGP))
        if not fr[-1]["live"]:
            break
    for x in fr:
        if x["hold"]:                                            # 压暗中：旧的一套（旧标题 + 旧进度）
            assert x["title"] == "Night Harbor" and sec(x["tp"]) >= 30, x
        else:                                                    # 提交之后：新的一套，进度从新歌的位置起（新歌按真实时间往前走了一点；0:30 在 172px）
            p = sec(x["tp"])
            assert x["title"] == "Paper Lanterns" and p <= 4 and x["rem"] == "还剩 3:%02d" % (20 - p) and x["x"] <= 30 and float(x["k"]) <= .025, x
    new = [x for x in fr if not x["hold"]]
    assert new and all(b["x"] >= a["x"] for a, b in zip(new, new[1:])), [x["x"] for x in new]
    S.close()


@pytest.mark.parametrize("sel", ["#st-pp", "#st-sw"])
def test_stage_button_pointerdown_frame_feedback(env, sel):
    """必修 3：播放键 / 换一首按下那一帧（不推时钟、后端还没回话）就有看得见的反馈：按钮当帧缩到底（.92 / .95）+ 一圈亮青平针（.sx-ring）+ 针眼；
    按钮附近 ≥ 1400 个像素变了（pr6b：1184 / 1062，评审 5/5「0–133ms 没变化」）。"""
    from PIL import Image
    S = frozen(env, "full")
    r = S.js("(s) => { const x = document.querySelector(s).getBoundingClientRect(); return {x: x.left - 16, y: x.top - 16, width: x.width + 32, height: x.height + 32}; }", sel)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    a = Image.open(io.BytesIO(S.P.p.screenshot(clip=r))).convert("RGB")
    S.P.p.mouse.down()
    c = Image.open(io.BytesIO(S.P.p.screenshot(clip=r))).convert("RGB")
    f0 = S.js(PRESS, sel)
    n, mx, _ = diff_px(a, c)
    assert n >= 1400 and mx >= 60, (n, mx)
    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", f0["tf"])]
    assert nums == [1, .92 if sel == "#st-pp" else .95] and f0["ring"] > .8, f0
    S.P.p.mouse.up()
    S.js("() => __moAdv(400, 16)")
    assert S.js("() => document.querySelectorAll('.sx-ring, .sx-eye').length") == 0
    S.close()


ENTP = """() => { const op = s => { const n = document.querySelector(s), c = getComputedStyle(n), r = n.getBoundingClientRect();
    const on = Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) / innerWidth; return c.visibility === 'hidden' || on < .02 ? 0 : +c.opacity; };
  const nd = document.querySelector('#lkr .sx-ndl'), lg = STAGE._ST.el.lg, lr = lg.getBoundingClientRect(), m = nd && /translate\\(([-\\d.]+)px/.exec(nd.style.transform);
  return {t: MO.now(), music: op('#scr-music'), party: op('#scr-party'), nd: nd ? +getComputedStyle(nd).opacity : 0, nx: m ? +m[1] : null,
    right: Math.max(...[...lg.querySelectorAll('.lg-card')].map(c => c.getBoundingClientRect().right)) - lr.left, live: MO.TL.live('entry') || NAV.busy()}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_entry_one_page_at_a_time_and_needle_leaves(env, lv):
    """必修 2：回到配乐页任何一帧只有一页看得见（pr6b 90–110ms 新旧两页半透明叠影）——full 硬切（按键那一帧配乐页就完整），lite 先退完再进；
    full 的针走到最后一张卡挂好就淡掉，不停在卡片区右缘外面（pr6b 352–608ms），输入 → 走完 ≤ 400ms（pr6b ≈ 630ms）。"""
    S = frozen(env, lv)
    S.js("() => NAV.go('party', 'key')")
    S.js("() => __moAdv(700, 16)")
    t0 = S.js("() => MO.now()")
    S.js("() => NAV.go('music', 'key')")
    fr = [S.js(ENTP)]
    for _ in range(60):
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(ENTP))
        if not fr[-1]["live"]:
            break
    assert not fr[-1]["live"], fr[-1]
    both = [round(x["t"] - t0) for x in fr if x["music"] > .02 and x["party"] > .02]
    assert both == [], both
    if lv == "full":
        assert fr[0]["music"] == 1 and fr[0]["party"] == 0, fr[0]                  # 硬切：按键那一帧就是配乐页
        assert any(x["nd"] > .5 for x in fr), "针没有走"
        dwell = [round(x["t"] - t0) for x in fr if x["nd"] > .05 and x["nx"] is not None and x["nx"] >= x["right"] - 1]
        assert dwell == [], dwell                                                   # 不走到卡片区右缘外面
        far = max(x["nx"] for x in fr if x["nx"] is not None)
        tail = [(round(x["t"] - t0), x["nd"]) for x in fr if x["nx"] is not None and x["nx"] >= .97 * far and x["nd"] > .2]
        assert tail == [], tail                                                     # 走到头之前就淡掉：最后 3% 的路上已经看不见（不停留）
        end = S.js("() => __moLog.filter(l => l.kind === 'entry').slice(-1)[0]")
        assert end["how"] == "end" and end["end"] <= 400 + 17, end
    assert fr[-1]["t"] - t0 <= 400 + 16, fr[-1]["t"] - t0
    S.close()


FLAGP = """() => { const o = {};
  for (const c of document.querySelectorAll('#lkr .lg-card[data-state=playing]')) { const cs = getComputedStyle(c, '::after'), s = cs.scale && cs.scale !== 'none' ? cs.scale.split(' ').map(Number) : [1, 1];
    o[c.dataset.scene] = +cs.opacity * s[0] * (s.length > 1 ? s[1] : s[0]); }
  return {p: o, hold: STAGE.holding(), live: MO.TL.live()}; }"""


@pytest.mark.parametrize("what", ["scene", "click", "play"])
def test_flag_handover_is_sewn_not_a_hard_jump(env, what):
    """必修 4：高亮不再一帧跳过去（pr6b：旧旗 1 → 0、新旗 0 → .6 都在提交那一帧）——旧旗在压暗里被抽走（提交前收到 ≤ .25），新旗跟着针缝上；
    冻结时钟每帧 16ms，任何一张卡的「旗面」（::after 透明度 × scale）一帧最多变 .45，至少 3 帧是半面旗；一帧只有一面旗（test_one_flag_* 照旧）。"""
    S = frozen(env, "full", playing="" if what == "play" else "lobby")
    if what == "play":
        _press_play(S); S.P.p.wait_for_function("() => MO.TL.live('play')")
    elif what == "click":
        b = S.P.p.locator("#lg-dragon .lg-act").bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); S.P.p.mouse.down(); S.P.p.mouse.up()
        S.P.p.wait_for_function("() => MO.TL.live('scene')")
    else:
        to_scene(S, "dragon", "full")
    fr = [S.js(FLAGP)]
    for _ in range(40):
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(FLAGP))
        if not fr[-1]["live"]:
            break
    ids = {k for x in fr for k in x["p"]} | ({"lobby"} if what != "play" else set())
    jumps = [max(abs(b["p"].get(k, 0) - a["p"].get(k, 0)) for k in ids) for a, b in zip(fr, fr[1:])]
    assert max(jumps) <= .45, jumps
    assert sum(1 for x in fr if any(.08 < v < .92 for v in x["p"].values())) >= 3, fr
    assert all(len(x["p"]) == 1 for x in fr), fr
    if what != "play":
        last_hold = [x for x in fr if x["hold"]][-1]
        assert last_hold["p"].get("lobby", 0) <= .25, last_hold          # 旧旗提交前已经收完（不和新旗交叉）
    assert S.js("() => document.querySelectorAll('#lkr [style*=\"--sx-fs\"], .sx-ndf').length") == 0
    S.close()
