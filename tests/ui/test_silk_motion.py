"""round9 PR-6：丝绸动效（LANDING-PLAN §5.2 / §7 PR-6；MOTION-DESIGN §2、§5.1、§5.3、§5.8、§5.10；功能表 A11 / A16 / C3 / C10）。

① 冻结时钟（__moManual / __moAdv 逐帧推）full / lite / off：换场景、换歌——第一帧不闪（事件里写出的那一帧不是终态，也不是空白），
   逐帧从不新旧并存、字最暗只到 .3；最后一帧和「同一状态从头静态建出来」逐像素一致（行内样式、针、门控、垂旗交接类名全部清回去）；
② 真实时间：共享时钟每帧步长 ∈ [0, 50]ms，换场景 / 换歌没有一帧直接跳到终点；
③ lite：没有装饰帧（不写 transform、没有针、丝带门控不动、--beat 不写），放歌时 rAF ≤ 12 次 / 秒；
④ 空闲：换场景 + 暂停之后 3 秒，MO.activeCount() = 0、getAnimations() 里没有 running；
⑤ 中途再点（提亮中 / 针还在走时再换场景）、动画中切语言、动画中改窗口大小：落定后各处是同一套数据、不透明度 1、没有残留；
另：总开关关掉 = 静态换字；按下试听 / 舞台按钮的「扎一针」（C3）；回到配乐页卡片逐张挂上（C10）；节拍（A11）只在 full。"""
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
  // pr6g：眉标的透明度写在三段（组标签 / 状态 / 第几首）上，eop = 眉标和三段里最低的那个行内值（都没写 = ''）；gh = 换字的淡影（.sx-gh，pr6i 起不该再有）几层、最亮多少；
  // ttf = 歌名行 / 说明上写着的行内 transform（pr6i：字在数据帧硬切，不缩不移）；ntf = 大字的（titleslide：full 换场景只许 translateX ≤ 0，见 _ntf_ok）
  const eo = [e.eb, e.grp, e.kk, e.ord].map(o).filter(v => v !== '');
  return {name: e.name.textContent, title: e.title.textContent, nop: o(e.name), sop: o(e.song), eop: eo.length ? String(Math.min(...eo.map(Number))) : '', stf: e.song.style.transform,
    gh: document.querySelectorAll('.sx-gh').length, ghop: Math.max(0, ...[...document.querySelectorAll('.sx-gh')].map(g => +getComputedStyle(g).opacity)),
    ttf: [e.song, e.msg].map(n => n.style.transform).join(''), ntf: e.name.style.transform,
    nd: document.querySelectorAll('.sx-nd:not(.sx-ndf)').length, was: document.querySelectorAll('.sx-was').length, card: pc, stage: e.st.dataset.scene,
    base: MO.G.base, front: MO.G.front, ghost: !!MO.G.ghost, dim: MO.G.dim == null ? 1 : MO.G.dim, live: MO.TL.live(), chip: q('#phase').textContent,
    hl: [...document.querySelectorAll('#lkr .lg-card[data-state=playing]')].filter(c => +getComputedStyle(c, '::after').opacity > .5).length,
    vis: [...document.querySelectorAll('#lkr .lg-card')].filter(c => (c.dataset.state === 'playing' || c.classList.contains('sx-was')) && +getComputedStyle(c, '::after').opacity > .1).length,
    fl: [...document.querySelectorAll('#lkr .lg-card')].filter(c => { if (c.dataset.state !== 'playing' && !c.classList.contains('sx-was')) return false;
      const cs = getComputedStyle(c, '::after'), k = cs.scale && cs.scale !== 'none' ? +cs.scale.split(' ')[0] : 1; return +cs.opacity * k > .5; }).length,
    fmax: Math.max(0, ...[...document.querySelectorAll('#lkr .lg-card')].filter(c => c.dataset.state === 'playing' || c.classList.contains('sx-was')).map(c => {
      const cs = getComputedStyle(c, '::after'), k = cs.scale && cs.scale !== 'none' ? +cs.scale.split(' ')[0] : 1; return +cs.opacity * k; })),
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


def _ntf_ok(v, slide):
    """titleslide（PM 01-02）：大字的行内 transform——不平移的换法一直是空；full 换场景只许纯 translateX（≤ 0，往右回到 0，细节在 test_silk_title_slide）。"""
    if v == "":
        return True
    m = re.fullmatch(r"translateX\((-?[\d.]+)px\)", v)
    return bool(slide and m and float(m.group(1)) <= 0)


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
        # pr6d（评审 landing-pr6c-motion 必修 1：数据到了还压暗 80ms 才换）：数据到的那一帧就是新的那一套（不欠提交），没跳到终态。
        # pr6i（PM 12-31 终裁 1，替换 pr6g 的淡影 + .3 起提亮）：字在数据帧硬切——新字这一帧就满亮、在终位（不写行内透明度 / transform），旧字一点不留（没有 .sx-gh）
        assert f0["title"] == new_title and f0["name"] == new_name and f0["card"] == ("dragon" if what == "scene" else "lobby"), f0
        assert f0["nop"] == "" and f0["sop"] == "" and f0["eop"] == "" and f0["ttf"] == "" and f0["gh"] == 0 and f0["cop"] >= .999, f0
        assert _ntf_ok(f0["ntf"], lv == "full" and what == "scene"), f0
        fr = step_until_done(S)
        assert fr and not fr[-1]["live"] and len(fr) * 16 <= (650 if lv == "full" else 260), len(fr)
        for x in [f0] + fr:
            # 一套数据：舞台、卡片同一个场景，而且从数据到的那一帧起全是新的（没有一帧欠着提交）
            assert x["card"] == x["stage"], x
            assert x["title"] == new_title and x["card"] == ("dragon" if what == "scene" else "lobby"), x
            assert x["nop"] == "" and x["sop"] == "" and x["eop"] == "" and x["ttf"] == "" and x["gh"] == 0 and x["cop"] >= .999, x   # pr6i：字任何一帧都是满亮的新字
            assert _ntf_ok(x["ntf"], lv == "full" and what == "scene"), x                  # titleslide：大字只许 full 换场景时平移
            # 画出来的就是时间轴写的那个值：没有 CSS 过渡再拖一遍（lite 档全局有透明度过渡，时间轴写值时要压掉）
            assert x["lag"] < .01, x
            if lv == "lite":                           # lite：只有透明度（不写 transform、没有针、丝带门控不动、幕布不动）
                assert x["stf"] == "" and x["nd"] == 0 and x["base"] == 1 and x["fold"] == "|" and "translate" not in x["ctf"], x
        if lv == "full":
            # 针、淡影（针没走到的地方是旧丝带）真的有；换场景另有幕布褶线、大字下面那道平针
            assert any(x["nd"] == 1 for x in fr) and any(0 < x["front"] < 1 and x["ghost"] for x in fr), fr
            if what == "scene":
                assert any(x["fold"] not in ("", "|") for x in fr) and any(x["th"] == 1 for x in fr)

        for x in [f0] + fr:
            # pr6b：任何一帧只有一面旗（旗面 = ::after 透明度 × scale > .5）；pr6d：旧卡在交接里挂 .sx-was 接着被抽完，但不会和新旗同时 > .5
            assert x["fl"] <= 1 and x["hl"] <= 1 and x["was"] <= (1 if what == "scene" else 0), x
        assert fr[-1]["was"] == 0
    end = S.js(PROBE)
    assert end["name"] == new_name and end["title"] == new_title, end
    assert (end["nop"], end["sop"], end["eop"], end["stf"], end["nd"], end["was"], end["hi"], end["fold"], end["ctf"], end["th"], end["gh"]) == ("", "", "", "", 0, 0, 0, "|", "", 0, 0), end
    assert [end["base"], end["front"], end["ghost"], end["dim"]] == [1, 1, False, 1]
    assert end["cop"] >= .999 and end["ntf"] == "", end                       # 收尾那一刻画出来的就是终态：没有 lite 的全局过渡再从最后一帧淡一遍
    # 新场景的播放列表（第几首 / 下一首）是换场景后另取的：等它回来、再走完一次轮询，再拍「动画最后一帧」和静态参照
    n = len(SK.SONGS["dragon" if what == "scene" else "lobby"])
    S.P.p.wait_for_function("(n) => { const m = STAGE._ST.last; return !!m.ord && m.ord.n === n && !MO.TL.live(); }", arg=n)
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
    assert S.js("() => MO.TL.live()") is False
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
    # pr6i（PM 12-31 终裁 1）：字在数据帧硬切——动画在跑的每一帧，字都已经是新的、满亮（不写行内透明度），动的只有图形（针、丝带、旗）
    new = [x for x in run if (x["name"] == "小龙" if what == "scene" else x["title"] == "Paper Lanterns")]
    assert new and len(new) == len(run) and all(not x[k] for x in new), [(x[k], x["name"], x["title"]) for x in run]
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
    nst: [e.name, e.song, e.eb].map(n => n.style.opacity + n.style.transform).join(''), g: [MO.G.base, MO.G.front], live: MO.TL.live(), lang: document.documentElement.lang}; }"""


def settled(S, scene, track=None):
    S.wait_scene(scene, track=track)
    S.P.p.wait_for_function("() => !MO.TL.live()")
    r = S.js(SETTLED)
    assert r["name"] == r["want"] and r["card"] == scene and r["now"] == r["title"] == r["track"], r
    assert r["ops"] == [1, 1, 1] and r["left"] == 0 and r["nst"] == "" and r["g"] == [1, 1], r
    return r


@pytest.mark.parametrize("at", [40, 200, 450])
def test_click_again_mid_animation(env, at):
    """换场景走到 at ms（40 = 刚提交、提亮中；200 = 提亮走完、针还在走；450 = 针淡出后）时再换一个场景：旧的跳到终态、新的从头播，落定后一套数据、没有残留。"""
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    S.js("(ms) => __moAdv(ms, 16)", at)
    S.cur.update(playing="rift", song="rift-0", paused=False)
    S.P.p.wait_for_function("() => MUSIC._S.playing === 'rift'")      # 这次轮询处理完（数据到的那一帧就提交：旧的跳终态、新的从头播）
    assert S.js("() => STAGE._ST.last.playing") == "rift"
    # 中途按下舞台上的按钮
    S.P.p.dispatch_event("#st-sw", "pointerdown", {"button": 0, "clientX": 1, "clientY": 1})
    S.P.p.dispatch_event("#st-sw", "pointerup")
    S.js("() => __moAdv(2000, 16)")                   # pr6d：按「换一首」开始等回话，这里后端不换歌 → --d-hold 后退回原样（也要走完）
    settled(S, "rift")
    S.close()


def test_language_change_mid_animation(env):
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    S.js("() => __moAdv(40, 16)")                          # 提亮中切语言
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
    assert r["name"] == "小龙" and not r["live"] and r["nop"] == "" and r["nd"] == 0, r
    S.cur["song"] = "dragon-1"
    S.P.p.wait_for_function("() => STAGE._ST.last.track === 'Kiln'")
    assert S.js("() => [MO.TL.live(), SILKFX.n.scene, SILKFX.n.song]") == [False, 0, 0]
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
    card = sel.startswith("#lg-")                   # pr6c：按在卡片上（名字或试听钮）= 整面布被针压下去；舞台按钮 = 沉下去 + 缩（pr6f 加深：卡片 4px + .97，按钮 2px + .93，播放键 .90）
    if lv == "full":
        assert f0["tf"] and f0["eye"] == 1 and float(f0["eyeOp"]) > .3, f0
        assert (f0["pin"] > .5) == card and (f0["pat"] > .8) == card and (f0["ring"] > .8) != card, f0   # 平针 + 压痕（卡片）/ 平针圈（按钮）：pointerdown 当帧就在
        want = [4, .97] if card else [2, .93]
        for x in (f0, f1):                                                  # pr6c：pointerdown 当帧就沉到底（不再在 --d-instant 里慢慢沉，首帧只有 40%）
            nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", x["tf"])]
            assert nums == want, (x, want)
        assert S.js("() => __moLog.filter(l => l.kind === 'eye').slice(-1)[0].end") <= 140 + 17
    elif lv == "lite":
        assert f0["tf"] == "" and f0["eye"] == 0 and f0["pin"] == 0 and f0["op"] and float(f0["op"]) < 1, f0
    else:
        assert f0 == {"tf": "", "op": "", "eye": 0, "eyeOp": "", "pin": 0, "pat": 0, "ring": 0, "marks": 0}, f0
    # 松手 --d-fast 回位（pr6d：会换数据的按下——试听钮、换一首——压痕 / 平针 / 平针圈留着等回话，见 test_press_pending_holds_until_data；
    # 试听钮的回话按真实时间随时可能到，到了新旗会抬起（卡片 translateY），所以卡片的 transform 放到全部走完以后再查）
    assert {k: end[k] for k in ("op", "eye", "eyeOp")} == {"op": "", "eye": 0, "eyeOp": ""}, end
    # pr6h（评审 landing-pr6f-motion「press 133ms 断了一帧」）：会换数据的按下（试听钮、换一首）松手后沉着等回话、不回位（见 test_silk_held_press.py），回话到了才交给新状态
    assert end["tf"] == "" or sel in ("#lg-dragon .lg-act", "#st-sw"), end
    if sel.endswith(".lg-name") or lv != "full":
        assert end["marks"] == 0 and end["pin"] == 0, end
    assert S.js("() => ['press', 'eye', 'release'].some(k => MO.TL.live(k))") is False   # （点试听会换场景：那条时间轴不归这里管）
    drain(S)                                               # 回话（真实时间的轮询）来了就交给新状态，没来就 --d-hold 后退回原样：都要收干净
    assert S.js("() => [document.querySelectorAll('.sx-pin, .sx-pat, .sx-ring').length, MO.TL.live()]") == [0, False]
    assert S.js(PRESS, sel)["tf"] == "" 
    S.close()


def drain(S, n=60):
    """冻结时钟下把所有时间轴走完：轮询按真实时间回来（可能在中途开新的换场景 / 换歌），所以一边推虚拟时钟一边让出真实时间。"""
    for _ in range(n):
        S.js("() => __moAdv(100, 16)")
        if not S.js("() => MO.TL.live()"):
            S.P.p.wait_for_timeout(300)
            if not S.js("() => MO.TL.live()"):
                return
        S.P.p.wait_for_timeout(20)
    raise AssertionError("时间轴走不完")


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
        # 第 0 帧就是起始态（不闪终态）：pr6h 起卡片整张都在（不写透明度、不写 transform——pr6f 的 scaleY 展开把字压扁、读成逐列出现），
        # 只有每张卡上沿那道平针（.sx-est）从 0 起跟着前沿缝；后两列的平针还没开始
        assert all(o == "" and t == "" for o, t in f0), f0
        est = S.js("() => [...document.querySelectorAll('#lkr .lg-card')].map(c => { const n = c.querySelector('.sx-est'), m = n && /scaleX\\(([-\\d.]+)\\)/.exec(n.style.transform); return m ? +m[1] : -1; })")
        assert all(v >= 0 for v in est) and all(v <= .05 for v in est[3:]), est
        # 缎带也从 0 起（pr6c：硬切以后针在按键那一帧就起走，第 0 帧最多缝出一点点）
        assert S.js("() => [...document.querySelectorAll('#lkr .lg-grp')].every(g => parseFloat(g.style.getPropertyValue('--sx-rb')) <= .1)")
        seen = []
        for _ in range(40):                                                         # 逐帧：针在走时，针左边的卡已经挂好、右边的还没开始
            S.js("() => __moAdv(16, 16)")
            mid = S.js("""() => ({sc: [...document.querySelectorAll('#lkr .lg-card')].map(c => { const n = c.querySelector('.sx-est'), m = n && /scaleX\\(([-\\d.]+)\\)/.exec(n.style.transform); return m ? +m[1] : 1; }),
              rb: [...document.querySelectorAll('#lkr .lg-grp')].map(g => g.style.getPropertyValue('--sx-rb')), nd: document.querySelectorAll('.sx-nd').length})""")
            if mid["nd"] == 1 and mid["sc"][0] == 1 and mid["sc"][-1] == 0 and mid["rb"][0] == "" and mid["rb"][-1] != "":
                seen.append(mid)
        assert seen, mid
    else:
        assert all(o == "" and t == "" for o, t in f0), f0
    S.js("() => __moAdv(1200, 16)")
    end = S.js("() => [...document.querySelectorAll('#lkr .lg-card')].map(c => c.style.opacity + c.style.transform).join('')")
    assert end == "" and S.js("() => MO.activeCount()") == 0 and S.js("() => document.querySelectorAll('.sx-est').length") == 0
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
        r = S.js("""(ks) => { const e = STAGE._ST.el; return {now: MO.now(), ok: ks.every(k => { const v = e[k].style.opacity; return v === '' || +v >= .99; })}; }""", keys)
        if r["ok"]:
            return r["now"] - log["t0"]
        S.js("() => __moAdv(4, 4)")
    raise AssertionError("没有落定")


def test_scene_settle_within_200ms_frozen(env):
    S = frozen(env, "full")
    to_scene(S, "dragon", "full")
    ms = _settle_frozen(S, "scene", ["name", "song", "eb", "grp", "kk", "ord"])
    assert ms <= SETTLE_MS, ms                    # --d-instant 80 + --d-fast 的 ease-out 到 .99（≈ 84）≈ 164；--d-base 时 ≈ 212
    S.close()


# 真实时间：MutationObserver 记「写出 ≥ .99 的那一帧」（时间轴在共享时钟的 rAF 里写，这一帧随后就画），起点 = 轮询带回新场景、提交那一刻
REAL_SETTLE = """(to) => new Promise(res => { const e = STAGE._ST.el; let t0 = null, out = null;
  const h0 = STAGE.fx.pre; STAGE.fx.pre = function (m, p) { if (t0 == null && m && p && m.playing !== p.playing) t0 = performance.now(); return h0.apply(this, arguments); };   // 起点 = 数据到、提交的那一刻
  const mo = new MutationObserver(() => { if (t0 == null || out != null || e.name.textContent !== sceneName(to)) return;
    if ([e.name, e.song, e.eb].every(n => n.style.opacity === '' || +n.style.opacity >= .99)) out = performance.now() - t0; });
  for (const n of [e.name, e.song, e.eb]) mo.observe(n, {attributes: true, attributeFilter: ['style'], childList: true, subtree: true, characterData: true});
  const g = () => { if (out != null || (t0 != null && performance.now() - t0 > 1500)) { mo.disconnect(); STAGE.fx.pre = h0; res(out); } else requestAnimationFrame(g); };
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
    sop: o(e.song), eop: (a => a.length ? String(Math.min(...a.map(Number))) : '')([e.eb, e.grp, e.kk, e.ord].map(o).filter(v => v !== '')), nop: o(e.name),
    stf: e.song.style.transform, k: e.ph.style.getPropertyValue('--sx-k'), gh: document.querySelectorAll('.sx-gh').length,
    hi: pc.map(c => c.style.getPropertyValue('--sx-hi')).join(','), base: MO.G.base, front: MO.G.front, live: MO.TL.live('play'), any: MO.TL.live(),
    lag: Math.max(0, ...[e.name, e.song, e.eb].map(n => n.style.opacity === '' ? 0 : Math.abs(+getComputedStyle(n).opacity - +n.style.opacity))),
    cop: Math.min(...[e.name, e.song, e.eb].map(n => +getComputedStyle(n).opacity)), n: SILKFX.n.play, col: getComputedStyle(e.title).color}; }"""
CLEAN = {"sop": "", "eop": "", "nop": "", "stf": "", "k": "", "hi": "", "base": 1, "front": 1, "live": False, "gh": 0}


def _clean(x):
    return {k: x[k] for k in CLEAN}


def _press_play(S):
    S.js("() => document.querySelector('#st-pp').click()")      # 真按钮的 click（不走 pointerdown：按下的扎一针另有测试）


def _play_frames(S, limit=400):
    """推到起线 / 打结走完，并且标题区的换字（pr6g：swap，从提交那一刻起 --d-fast，比从输入前一帧起算的打结晚收一帧）也走完。"""
    fr = []
    for _ in range(int(limit / 16)):
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(PPROBE))
        if not fr[-1]["live"] and not S.js("() => ['swap', 'nudge0', 'nudge1', 'nudge2'].some(k => MO.TL.live(k))"):
            break
    return fr


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_play_start_frames_and_last_frame_static(env, lv):
    """没在放 → 按 ▶：后端确认的那次提交里同步写出第一帧；pr6e（评审 landing-pr6d-motion 必修 3：提交后图标、副标题、卡片高亮半透明再淡入，4/5 要直接全亮）：
    新出现的字（歌名行 / 眉标）、旗的透明度在提交那一帧就是 1（不写行内透明度）；full 只有线结 scale、歌名行上移、丝带由针缝出来、新旗缝上；
    lite / off 提交那一帧就是终态（lite 没有可做的透明度过渡）。收尾清干净，最后一帧和静态（总开关关掉走同一遍）逐像素一致。
    pr6i（PM 12-31 终裁 1，替换 pr6g 的淡影交叉）：标题区的字在数据帧硬切——那句说明这一帧就没了（不留淡影），歌名行 / 眉标这一帧满亮、在终位（歌名行不再上移）；
    lite 提交那一帧就是终态；full 动的只有图形（线结、丝带的针、新旗）。off 照旧提交那一帧就是终态。"""
    S = frozen(env, lv, playing="")
    before = S.js(PPROBE)
    assert before["state"] == "idle" and before["songHidden"] and not before["live"], before
    _press_play(S)
    if lv == "full":
        S.P.p.wait_for_function("() => MO.TL.live('play')")
    else:
        S.P.p.wait_for_function("() => STAGE._ST.last.state === 'play'")
    f0 = S.js(PPROBE)
    assert f0["state"] == "play" and not f0["songHidden"] and f0["msgHidden"] and f0["title"] == "Night Harbor", f0   # 一套数据：同一帧整份提交
    if lv == "off":
        assert _clean(f0) == CLEAN and f0["n"] == 0, f0                  # off：提交那一帧就是终态
    elif lv == "lite":
        # pr6i：lite 提交那一帧就是终态（字硬切、没有淡影；没有位移、线结、针，旗提交帧就是 1）
        assert _clean(f0) == CLEAN and f0["cop"] >= .999 and f0["n"] == 0, f0
        fr = []
        for _ in range(30):
            S.js("() => __moAdv(16, 16)"); fr.append(S.js(PPROBE))
            assert _clean(fr[-1]) == dict(CLEAN, live=fr[-1]["live"]) and fr[-1]["cop"] >= .999, fr[-1]
            if not fr[-1]["any"]:
                break
        assert not fr[-1]["any"], fr[-1]
    else:
        # 第一帧：旗的透明度已经是 1（pr6e：不淡入）；pr6i：字硬切——歌名行 / 眉标满亮、在终位（不写行内透明度 / transform），说明没留淡影；
        # 丝带由针从左往右缝出来（门控 front，针前面还是平线 base = 0），线结 .6 起弹
        assert f0["sop"] == "" and f0["eop"] == "" and f0["stf"] == "" and f0["gh"] == 0 and f0["hi"] == "" and f0["cop"] >= .999, f0
        assert .6 <= float(f0["k"]) < 1 and f0["base"] == 0 and 0 < f0["front"] < .2, f0
        fr = _play_frames(S)
        D = S.js("() => MO.D")
        # 针走 --d-base（≤ 300ms）再 --d-exit-bar 淡出
        tl = D["base"] + D["exitBar"]
        assert fr and not fr[-1]["live"] and len(fr) * 16 <= tl + 16, len(fr)
        assert D["base"] <= 300
        for x in [f0] + fr:
            assert x["state"] == "play" and x["title"] == "Night Harbor", x
            assert x["hi"] == "", x                                                          # 旗任何一帧都是满亮（没有淡入）
            assert x["sop"] == "" and x["eop"] == "" and x["stf"] == "" and x["gh"] == 0 and x["cop"] >= .999, x   # pr6i：字任何一帧都是满亮、在终位
        log = S.js("() => __moLog.filter(l => l.kind === 'play').slice(-1)[0]")
        assert log["how"] == "end" and log["input"] - log["t0"] <= 17, log
        assert log["end"] <= tl + 17, log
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
    ms = _settle_frozen(S, "play", ["song", "eb", "grp", "kk", "ord", "t0", "tp", "t1", "nx"])
    assert ms <= SETTLE_MS, ms
    S.js("() => __moAdv(400, 16)")
    # 时间轴整段 = 针 --d-base（≤ 300ms，缝线上限）+ 针淡出 --d-exit-bar；字的落定见上
    assert S.js("() => __moLog.filter(l => l.kind === 'play').slice(-1)[0].end") <= S.js("() => MO.D.base + MO.D.exitBar") + 17
    S.close()


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_resume_knot(env, lv):
    """暂停 → 继续（A2 打结）：full = 线结 .75 → 1；字（眉标「暂停中 → 正在播放」、歌名行灰 → 白）在提交那一帧硬切（pr6i，full / lite 一样：满亮、颜色就是终态，不上移）；丝带门控不动；走完清干净。"""
    S = frozen(env, lv)
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    n0 = S.js("SILKFX.n.play")
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    f0 = S.js(PPROBE)
    # pr6i：暂停中的歌名是灰的（.stg[data-state=pause] .st-title），继续那一帧直接是白的（lite 的全局颜色过渡也不拖）；眉标、歌名行满亮、不上移
    assert f0["state"] == "play" and f0["eop"] == "" and f0["sop"] == "" and f0["stf"] == "" and f0["gh"] == 0 and f0["cop"] >= .999 and f0["base"] == 1, f0
    if lv == "full":
        assert .75 <= float(f0["k"]) < 1, f0
    else:
        assert f0["k"] == "", f0
    fr = _play_frames(S)
    assert fr and not fr[-1]["live"] and S.js("SILKFX.n.play") == n0 + 1
    end = S.js(PPROBE)
    assert _clean(end) == CLEAN and end["col"] == f0["col"], (f0["col"], end["col"])
    assert all(x["col"] == f0["col"] and x["sop"] == "" and x["eop"] == "" for x in fr), fr
    S.close()


def test_play_repress_mid_animation(env):
    """起线走到一半再按（= 暂停）：起线直接跳终态、没有残留；再按（继续）= 打结从头播，落定后干净。"""
    S = frozen(env, "full", playing="")
    _press_play(S)
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    S.js("() => __moAdv(48, 16)")
    mid = S.js(PPROBE)
    assert mid["live"] and mid["k"] != ""
    S.P.p.click("#st-pp")                                       # 暂停（乐观生效：同一个任务里提交）
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    x = S.js(PPROBE)
    assert x["state"] == "pause" and _clean(x) == CLEAN, x
    assert S.js("() => __moLog.filter(l => l.kind === 'play').slice(-1)[0].how") == "finish"
    S.P.p.click("#st-pp")                                       # 继续
    S.P.p.wait_for_function("() => MO.TL.live('play')")
    f0 = S.js(PPROBE)
    assert .75 <= float(f0["k"]) < 1 and f0["stf"] == "", f0  # 从头播的是「打结」（继续），不是接着上一次的起线（pr6i：歌名行暂停的灰 → 白在提交帧硬切，不上移）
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
        # pr6e（评审 landing-pr6d-motion 必修 2：旧旗在提交以后还被接着抽、和新旗同时在）：看得见的旗（::after 透明度 > .1）任何一帧最多一面——
        # 旧旗在提交那一帧整面没了（不挂 .sx-was），新旗从那一帧起缝上（full：scale 0 → 1、透明度 .6 → 1；lite：透明度 .5 → 1）
        assert x["hl"] <= 1 and x["fl"] <= 1 and x["vis"] <= 1 and x["was"] == 0, x
        assert x["wseed"] == x["title"], x
    fm = [x["fmax"] for x in fr]
    assert all(b >= a - 1e-6 for a, b in zip(fm, fm[1:])) and fm[-1] >= .999, fm   # 新旗只往上缝，最后整面在
    if lv == "lite":
        assert min(fm) >= .4, fm                                                     # lite 没有 scale：新旗从 .5 起，任何一帧都看得见一面
    if lv == "full" and what != "song":
        assert fr[0]["ctfn"].startswith("translateY"), fr[swap]           # 新旗：提交那一帧已经在抬（不再晚 80ms）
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
        if t_commit is None:                                           # 第一帧就是提交那一帧（数据到的那一帧就提交）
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


# 把下一次 api(name) 挂起，window.__defer() 放行（模拟后端回话的时刻；pr6d 起测「数据到之前 / 到的那一帧」用）
DEFER = """(name) => { const a0 = window.api; window.__defer = null;
  window.api = function (n, x) { if (n === name) { window.api = a0; return new Promise(res => { window.__defer = () => a0(n, x).then(res, res); }); } return a0.apply(this, arguments); }; }"""
CARD_BOX = "(s) => { const r = document.querySelector(s).closest('.lg-card').getBoundingClientRect(); return {x: r.left - 8, y: r.top - 16, width: r.width + 16, height: r.height + 24}; }"


@pytest.mark.parametrize("sel", ["#lg-dragon .lg-act", "#lg-rift .lg-name"])
def test_click_pressed_state_on_pointerdown_frame(env, sel):
    """硬问题 1：按下卡片（试听钮 / 名字）那一帧——不推时钟、不等轮询——被按的那一行已经有看得见的按下态（行附近 ≥ 400 个像素变了：旗下沉 + 顶边平针）。
    试听钮松手后线留在旗上，换场景提交时交给新旗、跟着提亮收掉。"""
    from PIL import Image
    S = frozen(env, "full")
    S.js(DEFER, "test")                                                   # pr6d：后端回话由测试放行（不赌真实时间的轮询什么时候到）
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
        S.js("() => { const f = __defer; window.__defer = null; f && f(); }")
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
        fr.append(S.js("() => { const c = document.querySelector('#lg-dragon'); return {hi: c.style.getPropertyValue('--sx-hi'), tf: c.style.transform}; }"))
        S.js("() => __moAdv(8, 8)")
    assert fr[0]["hi"] and .6 <= float(fr[0]["hi"]) < 1 and fr[0]["tf"].startswith("translateY"), fr[0]   # 提交那一帧（fr[0]）就在抬
    S.close()


# ---------------- pr6c（评审 ui-critic/reviews/landing-pr6b-motion.md 的 4 个必修项）----------------
# 不钉 MUSIC.curPos：换歌走产品自己的路径（轮询带回 → MUSIC.onState 写 S.pos → curPos → stage.js progress）。测试桩后端每次都报 pos = 30，
# 这里只把换到的那首按真后端的样子报：从 0 起、按真实时间往前走
FREEZE_POS = ("() => { window.__flowHold = true; window.__moManual = true; document.activeElement && document.activeElement.blur();"
              " document.querySelector('#flow').style.visibility = 'hidden'; let t1 = null; const o = MUSIC.onState;"
              " MUSIC.onState = function (s) { if (s && s.song === 'lobby-1') { if (t1 == null) t1 = performance.now(); s = Object.assign({}, s, {pos: (performance.now() - t1) / 1000}); }"
              " return o.call(this, s); }; }")
SONGP = """() => { const e = STAGE._ST.el, m = STAGE._ST.last, c = m && e.cards[m.playing]; return {title: e.title.textContent, tp: e.tp.textContent,
  rem: c ? c.rem.textContent : '', x: e.ph._x, k: e.pp.style.getPropertyValue('--st-k'), live: MO.TL.live()}; }"""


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
    for x in fr:                                                 # 从提交那一帧（fr[0]）起：新的一套，进度从新歌的位置起（新歌按真实时间往前走了一点；0:30 在 172px）
        p = sec(x["tp"])
        assert x["title"] == "Paper Lanterns" and p <= 4 and x["rem"] == "还剩 3:%02d" % (20 - p) and x["x"] <= 30 and float(x["k"]) <= .025, x
    assert all(b["x"] >= a["x"] for a, b in zip(fr, fr[1:])), [x["x"] for x in fr]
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
    assert nums == [2, .9 if sel == "#st-pp" else .93] and f0["ring"] > .8, f0          # pr6f：1px + .92 / .95 → 2px + .90 / .93
    S.P.p.mouse.up()
    drain(S)                                               # 换一首会等回话（平针圈留着），回话来了交给新歌
    assert S.js("() => document.querySelectorAll('.sx-ring, .sx-eye').length") == 0
    S.close()


ENTP = """() => { const op = s => { const n = document.querySelector(s), c = getComputedStyle(n), r = n.getBoundingClientRect();
    const on = Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) / innerWidth; return c.visibility === 'hidden' || on < .02 ? 0 : +c.opacity; };
  const nd = STAGE._ST.el.wave.querySelector('.sx-nd'), m = nd && /translate\\(([-\\d.]+)px/.exec(nd.style.transform);
  return {t: MO.now(), music: op('#scr-music'), party: op('#scr-party'), nd: nd ? +getComputedStyle(nd).opacity : 0, nx: m ? +m[1] : null,
    right: STAGE._ST.el.wave.clientWidth, live: MO.TL.live('entry') || NAV.busy()}; }"""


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
        assert dwell == [], dwell                                                   # 不走到波形右端外面（pr6f：针走在波形那根线上）
        far = max(x["nx"] for x in fr if x["nx"] is not None)
        tail = [(round(x["t"] - t0), x["nd"]) for x in fr if x["nx"] is not None and x["nx"] >= .97 * far and x["nd"] > .2]
        assert tail == [], tail                                                     # 走到头之前就淡掉：最后 3% 的路上已经看不见（不停留）
        end = S.js("() => __moLog.filter(l => l.kind === 'entry').slice(-1)[0]")
        assert end["how"] == "end" and end["end"] <= 400 + 17, end
    assert fr[-1]["t"] - t0 <= 400 + 16, fr[-1]["t"] - t0
    S.close()


FLAGP = """() => { const o = {};
  for (const c of document.querySelectorAll('#lkr .lg-card:is([data-state=playing], .sx-was)')) { const cs = getComputedStyle(c, '::after'), s = cs.scale && cs.scale !== 'none' ? cs.scale.split(' ').map(Number) : [1, 1];
    o[c.dataset.scene] = +cs.opacity * s[0] * (s.length > 1 ? s[1] : s[0]); }
  return {p: o, live: MO.TL.live()}; }"""


@pytest.mark.parametrize("what", ["scene", "click", "play"])
def test_flag_handover_is_sewn_not_a_hard_jump(env, what):
    """必修 4：高亮不再一帧跳过去（pr6b：旧旗 1 → 0、新旗 0 → .6 都在提交那一帧）——新旗跟着针缝上（pr6e：旧旗在提交那一帧整面收掉，提交前不动，见 test_one_flag_frame_by_frame_from_pointerdown）；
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
    assert all(sum(1 for v in x["p"].values() if v > .5) <= 1 for x in fr), fr     # 一帧最多一面旗 > .5
    if what != "play":
        # pr6e（评审 landing-pr6d-motion 必修 2：pr6d 让旧旗挂 .sx-was 在提交以后接着抽 = 150–200ms 大厅卡还残留一块蓝）：
        # 旧旗在提交那一帧整面收掉——从提交那一帧（fr[0]）起就不在了；「不是一帧硬跳」只看新旗（它跟着针缝上）
        old = [x["p"].get("lobby", 0) for x in fr]
        assert all(v == 0 for v in old), old
    assert S.js("() => document.querySelectorAll('#lkr [style*=\"--sx-fs\"], .sx-ndf').length") == 0
    S.close()



# ---------------- pr6d（评审 ui-critic/reviews/landing-pr6c-motion.md：门槛 4/5 没过）----------------
# 0 = pointerdown；后端回话（数据到）由测试放行（DEFER），冻结时钟每帧 16ms。
PEND_P = """() => { const e = STAGE._ST.el, m = STAGE._ST.last, o = n => n.style.opacity === '' ? 1 : +n.style.opacity, v = s => { const n = document.querySelector(s); return n ? +getComputedStyle(n).opacity : 0; };
  return {last: [m.playing, m.track, m.state], title: e.title.textContent, name: e.name.textContent, nop: o(e.name), sop: o(e.song), eop: Math.min(...[e.eb, e.grp, e.kk, e.ord].map(o)),
    pat: v('.sx-pat'), pin: v('.sx-pin'), ring: v('.sx-ring'), live: MO.TL.live(), pend: MO.TL.live('pend'), t: MO.now(), gh: document.querySelectorAll('.sx-gh').length}; }"""
ACT = {"song": ("lobby", "#st-sw", "scene_jump", "sop"), "scene": ("lobby", "#lg-dragon .lg-act", "test", "nop"), "play": ("", "#st-pp", "test", "eop")}


def _press_and_hold(S, sel, api, release=96, data=150):
    """pointerdown → release ms 松手 → data ms 放行后端回话。返回 (数据到之前每一帧, 数据到的那一帧)。"""
    S.js(DEFER, api)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    pre = [S.js(PEND_P)]
    t = 0
    while t < data:
        S.js("() => __moAdv(16, 16)"); t += 16
        if t == release:
            S.P.p.mouse.up()
        pre.append(S.js(PEND_P))
    S.P.p.wait_for_function("() => !!window.__defer")
    k0 = pre[-1]["last"]
    S.js("() => { const f = __defer; window.__defer = null; f(); }")
    S.P.p.wait_for_function("(k) => JSON.stringify(STAGE._ST.last && [STAGE._ST.last.playing, STAGE._ST.last.track, STAGE._ST.last.state]) !== JSON.stringify(k)", arg=k0)
    return pre, S.js(PEND_P)


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", ["song", "scene", "play"])
def test_data_commits_the_frame_it_arrives(env, lv, what):
    """必修 1（5/5：数据 150ms 回来，画面 233ms 才换，旧标题多淡了约 83ms）：数据到的那一帧（轮询处理的那一个任务里，不推时钟）就整份提交——不欠着、标题已是新的。
    pr6e（评审 landing-pr6d-motion 必修 3）：等回话时舞台上的字不压暗（满亮的旧一套）；提交那一帧换场景 / 换歌的新字从 .55 起只亮不暗，起线的新字直接满亮。
    pr6i（PM 12-31 终裁 1，替换 pr6g 的 .3 起 + 淡影）：标题区换了的字（场景 / 换歌 / 起线一样）提交帧就满亮（不写行内透明度）、没有旧字的淡影，之后一直满亮。"""
    playing, sel, api, k = ACT[what]
    S = frozen(env, lv, playing=playing)
    pre, f = _press_and_hold(S, sel, api)
    assert all(x["last"] == pre[0]["last"] for x in pre), pre        # 数据到之前：一份都没提交（旧的一套）
    assert all(x[k] == 1 for x in pre), [x[k] for x in pre]                            # pr6e：等回话不压舞台上的字
    assert f["last"] != pre[-1]["last"], f                          # 数据到的那一帧就是新的一套
    assert f[k] == 1 and f["nop"] == 1 and f["sop"] == 1 and f["eop"] == 1 and f["gh"] == 0, f   # pr6i：新字提交帧就满亮，没有旧字的淡影
    fr = [f]
    for _ in range(40):
        S.js("() => __moAdv(16, 16)"); fr.append(S.js(PEND_P))
        if not fr[-1]["live"]:
            break
    assert all(x["last"] == f["last"] and x["title"] == f["title"] for x in fr), fr     # 提交以后不再回头
    assert all(x[k] == 1 and x["gh"] == 0 for x in fr), [x[k] for x in fr]            # 一直满亮、不会冒出旧字
    S.close()


@pytest.mark.parametrize("what", ["scene", "song"])
def test_system_change_commits_immediately(env, what):
    """系统自己换（游戏阶段变了 / 后端自己换歌，没有按下）：数据到的那一帧就提交，不再先压暗 80ms。pr6i：新字这一帧就满亮（硬切），没有旧字的淡影。"""
    S = frozen(env, "full")
    if what == "scene":
        S.cur.update(playing="dragon", song="dragon-0", paused=False)
    else:
        S.cur["song"] = "lobby-1"
    S.P.p.wait_for_function("(k) => MO.TL.live(k)", arg=what)
    f = S.js(PEND_P)
    k = "nop" if what == "scene" else "sop"
    assert f["title"] == ("Ember Run" if what == "scene" else "Paper Lanterns") and f[k] == 1 and f["gh"] == 0, f
    log = S.js("(k) => __moLog.filter(l => l.kind === k).slice(-1)[0]", what)
    assert log["input"] - log["t0"] <= 17, log                                         # 时间轴的原点就是数据到的那一刻（没有先压暗的一段）
    S.close()


@pytest.mark.parametrize("what", ["scene", "song", "play"])
def test_press_pending_holds_until_data(env, what):
    """必修 3（4/5：松手后底色就撤了，100–233ms 手上是空的）：会换数据的按下，松手以后到数据回来之前每一帧都有看得见的「等回话」——
    卡片：压痕（> .5）+ 旗顶平针（> .5）；舞台按钮：平针圈（> .5）。数据回来后 --d-fast 内交给新状态（标记淡完、删掉）。数据晚到 400ms 也一样。"""
    playing, sel, api, _ = ACT[what]
    S = frozen(env, "full", playing=playing)
    pre, f = _press_and_hold(S, sel, api, data=400)
    after = [x for i, x in enumerate(pre) if i * 16 >= 96]
    card = sel.startswith("#lg")
    for x in after:
        if card:
            assert x["pat"] > .5 and x["pin"] > .5, x
        else:
            assert x["ring"] > .5, x
    fr = [f]
    for _ in range(int((S.js("() => MO.D.fast") + 34) / 16)):
        S.js("() => __moAdv(16, 16)"); fr.append(S.js(PEND_P))
    assert fr[-1]["pat"] + fr[-1]["pin"] + fr[-1]["ring"] < .02, fr[-1]                  # --d-fast 内交完（节点跟着这次动效的时间轴走完再删）
    assert any((x["pat"] + x["pin"] + x["ring"]) > .2 for x in fr[:3]), fr[:3]          # 交接：不是在数据到的那一帧一下子没了
    drain(S)
    assert S.js("() => document.querySelectorAll('.sx-pat, .sx-pin, .sx-ring').length") == 0
    S.close()


def test_pending_without_reply_returns_to_rest(env):
    """按了「换一首」后端一直不回话：--d-hold 内一直等着（平针圈留着；pr6e：字不压），之后 --d-exit-bar 退回原样，什么都不留。"""
    S = frozen(env, "full")
    S.js(DEFER, "scene_jump")
    b = S.P.p.locator("#st-sw").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    t0 = S.js("() => MO.now()")                                        # 按下那一刻：等回话的时间轴从这里起
    S.P.p.mouse.down(); S.js("() => __moAdv(96, 16)"); S.P.p.mouse.up()
    D = S.js("() => MO.D")
    S.js("(ms) => __moAdv(ms, 16)", D["hold"] - 200 - 96)
    x = S.js(PEND_P)
    assert x["pend"] and x["sop"] == 1 and x["ring"] > .5, x                          # pr6e：等着的只有按钮上的平针圈，歌名行不压
    S.js("(ms) => __moAdv(ms, 16)", t0 + D["hold"] + D["exitBar"] // 2 - x["t"])   # 退回那一段（--d-hold 起、长 --d-exit-bar）的正中
    m = S.js(PEND_P)
    assert m["sop"] == 1 and 0 < m["ring"] < x["ring"], (x, m)                         # 退回是 --d-exit-bar 里慢慢淡掉的（不是到点一帧没了）
    S.js("(ms) => __moAdv(ms, 16)", D["exitBar"] - D["exitBar"] // 2 + 32)
    x = S.js(PEND_P)
    assert not x["live"] and x["sop"] == 1 and x["ring"] == 0 and x["title"] == "Night Harbor", x
    assert S.js("() => [document.querySelectorAll('.sx-pat, .sx-pin, .sx-ring').length, STAGE._ST.el.song.getAttribute('style') || '', MO.G.dim == null ? 1 : MO.G.dim]") == [0, "", 1]
    S.close()


# 每一块「看得见的程度」（自己和祖先的透明度连乘；hidden / display:none = 0）。起线时要连续交接的那些块
BLOCKS = """() => { const e = STAGE._ST.el, vis = n => { if (!n || n.hidden || !n.isConnected || !n.getClientRects().length) return 0; let o = 1;
    for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity; return o; };
  const c = document.querySelector('#lkr .lg-card[data-state=playing]'), cs = c && getComputedStyle(c, '::after'), sc = cs && cs.scale && cs.scale !== 'none' ? +cs.scale.split(' ')[0] : 1;
  const ck = c ? [...c.children].filter(n => !/\\bsx-/.test(n.getAttribute('class') || '') && n.getClientRects().length) : [];   // 旗里看得见的字（display:none 的不算）
  const tv = n => (n.textContent.trim() ? vis(n) : 0);   // 时间标签没在放时是空的（盒子在、没字）：没字 = 看不见
  return {eb: vis(e.eb), song: vis(e.song), msg: vis(e.msg), t0: tv(e.t0), tp: tv(e.tp), t1: tv(e.t1), nx: tv(e.nx), pi: +getComputedStyle(e.pp, '::after').opacity,
    flag: c ? +cs.opacity * sc : 0, card: ck.length ? Math.min(...ck.map(vis)) : 0, base: MO.G.base, front: MO.G.front, live: MO.TL.live(), last: STAGE._ST.last.state}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_play_start_is_a_continuous_handover(env, lv):
    """pr6d 必修 2（167ms 副标题、波形、状态、卡片高亮同一帧整块弹出）→ pr6e（评审 landing-pr6d-motion 必修 3：等回话时整台压暗像网页 loading，
    提交后 150–200ms 图标、副标题、卡片高亮半透明再淡入，4/5 要提交帧直接全亮）：
    pointerdown 到数据到之前，舞台上每一块（眉标、歌名行、那句说明、时间标签、播放键字形、旗、旗里的字）一点都不变（等着的只在按钮上：平针圈）；
    数据到的那一帧新出现的字 / 字形 / 旗里的字直接是 1、之后不再变；旗（full）跟着针缝上：透明度 1、scale 一帧最多 .35；丝带（full）由针从左往右缝出来：
    一帧前沿最多走 .35、针前面是平线（base = 0），不是整条一起鼓。lite：提交那一帧就是终态。"""
    S = frozen(env, lv, playing="")
    S.js(DEFER, "test")
    S.js("() => MUSIC.tick(MO.now(), {energy: .5, pulse: .5, once: true})")
    fr = [S.js(BLOCKS)]
    b = S.P.p.locator("#st-pp").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down(); fr.append(S.js(BLOCKS))
    for i in range(1, 10):
        S.js("() => __moAdv(16, 16)")
        if i == 6:
            S.P.p.mouse.up()
        fr.append(S.js(BLOCKS))
    S.P.p.wait_for_function("() => !!window.__defer")
    S.js("() => { const f = __defer; window.__defer = null; f(); }")
    S.P.p.wait_for_function("() => STAGE._ST.last.state === 'play'")
    fr.append(S.js(BLOCKS))
    for _ in range(40):
        S.js("() => __moAdv(16, 16)"); fr.append(S.js(BLOCKS))
        if not fr[-1]["live"]:
            break
    assert fr[-1]["last"] == "play" and not fr[-1]["live"]
    c = next(i for i, x in enumerate(fr) if x["last"] == "play")                   # 数据到、提交的那一帧
    keys = ["eb", "song", "msg", "t0", "tp", "t1", "pi", "card"]
    assert all(fr[i][k] == fr[0][k] for i in range(c) for k in keys + ["flag"]), fr[:c]   # 等回话：舞台上一点都不变
    # 「下一首」（nx）不在这里数：它来自另一次请求（scene_queue），按真实时间可能在起线之后的另一次提交里才有字——那是另一次数据到
    for x in fr[c:]:
        assert x["msg"] == 0 and all(x[k] >= .999 for k in ("eb", "song", "t0", "tp", "t1", "pi", "card")), x   # 提交帧直接全亮、之后不再变（pr6i：歌名行也是，字硬切）
    flag = [x["flag"] for x in fr]
    assert max(abs(b - a) for a, b in zip(flag, flag[1:])) <= (.35 + 1e-3 if lv == "full" else 1), flag
    assert flag[-1] >= .999 and (lv == "full" or flag[c] >= .999), flag
    if lv == "full":
        fronts = [(x["base"], x["front"]) for x in fr if x["base"] < 1]
        assert fronts and all(bs == 0 for bs, _ in fronts), fronts                    # 针前面是平线
        steps = [b[1] - a[1] for a, b in zip(fronts, fronts[1:])]
        assert steps and max(steps) <= .35, steps
    S.close()



def test_beat_accent_reaches_ahead_of_knot(env):
    """必修 4（5/5「beat 太弱」）：亮度上限不动（每个像素 ≤ 38 级 = 15%），重拍上亮的那段线拉长、做实——线结前 40–300px 里 ≥ 2500 个像素变了 ≥ 8 级
    （pr6c：460；1440 下 1 拍 = 线结前约 1/4 条线都亮一下）。线结光晕的放大照旧 ≤ 4%（test_beat_drives_playhead_glow_only_in_full）。"""
    from PIL import Image
    S = frozen(env, "full")
    S.js("() => { MUSIC.curPos = () => 100; }")
    S.js(TICK1)
    box = S.js("""() => { const p = STAGE._ST.el.ph.getBoundingClientRect(), w = STAGE._ST.el.wave.getBoundingClientRect();
      return {x: p.left - 60, y: w.top, width: 420, height: w.height, k: p.left + p.width / 2 - (p.left - 60)}; }""")
    k = int(round(box.pop("k")))
    shots = []
    for bt in (0, 1):
        S.js("""(b) => { STAGE._ST.el.ph.style.setProperty('--beat', String(b));
          MUSIC._WV.last = {t: 1, energy: .5, beat: b}; MUSIC._SG.key = ''; STAGE.tick(MO.now(), true); }""", bt)
        shots.append(Image.open(io.BytesIO(S.P.p.screenshot(clip=box))).convert("L"))
    S.close()
    w = shots[0].width
    d = [abs(p - q) for p, q in zip(shots[0].getdata(), shots[1].getdata())]
    ahead = sum(1 for i, v in enumerate(d) if v >= 8 and k + 40 <= i % w < k + 300)
    assert ahead >= 2500 and max(d) <= 38, (ahead, max(d))


# ---------------- pr6e（评审 ui-critic/reviews/landing-pr6d-motion.md：门槛 4/5 没过、resume 回闪、双高亮回来了）----------------
# 屏上「正在放」的状态每变一次记一笔（.stg 的 data-state），回闪 = 乐观的「在放」之后又出现别的状态
STATES = """() => { const st = STAGE._ST.el.st; window.__stg = [st.dataset.state];
  new MutationObserver(() => { if (__stg[__stg.length - 1] !== st.dataset.state) __stg.push(st.dataset.state); }).observe(st, {attributes: true, attributeFilter: ['data-state']}); }"""
QUIET = """() => { const e = STAGE._ST.el; return {live: MO.TL.live(), eb: e.eb.getAttribute('style') || '', k: e.ph.style.getPropertyValue('--sx-k'),
  base: MO.G.base, front: MO.G.front, dim: MO.G.dim == null ? 1 : MO.G.dim, n: SILKFX.n.play, state: STAGE._ST.last.state, stg: __stg}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_resume_slow_reply_never_flashes_and_reply_animates_once(env, lv):
    """pr6e 必修 1（resume「开、关、开」回闪）在 pr6f 的规则下：丝绸里继续等后端回话才翻（和开始放歌同一条规则，见 test_play_and_resume_flip_on_reply）。
    回话比 PAUSE_HOLD_MS（1.2 秒）还慢、这期间的轮询都还说「暂停」：屏上一直是「暂停」（不回闪、不提前翻）；回话到了那一帧翻成「在放」、打结只播一次；
    之后的轮询（和回话一样的「在放」）什么都不动——不排时间轴、不写行内样式、丝带门控不动。"""
    S = frozen(env, lv)
    S.P.p.click("#st-pp")
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    S.polls(2)                                                     # 暂停被后端确认（PAUSE_HOLD 放开）
    S.js(DEFER, "resume")
    S.js(STATES)
    n0 = S.js("SILKFX.n.play")
    b = S.P.p.locator("#st-pp").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down(); S.js("() => __moAdv(96, 16)"); S.P.p.mouse.up()
    S.P.p.wait_for_function("() => !!window.__defer")
    S.js("() => __moAdv(400, 16)")
    S.polls(7)                                                     # ≈ 1.75 秒的旧轮询（后端还没收到 resume，照旧报 paused）
    x = S.js(QUIET)
    assert x["stg"] == ["pause"] and x["n"] == n0 and x["state"] == "pause", x
    S.js("() => { const f = __defer; window.__defer = null; f(); }")
    S.P.p.wait_for_function("() => STAGE._ST.last.state === 'play'")
    S.js("() => __moAdv(400, 16)")                                 # 打结走完
    S.polls(3)                                                     # 回话到了，之后的轮询报的是一样的「在放」
    y = S.js(QUIET)
    assert y["stg"] == ["pause", "play"] and y["n"] == n0 + 1, y
    assert not y["live"] and y["eb"] == "" and y["k"] == "" and [y["base"], y["front"], y["dim"]] == [1, 1, 1], y
    S.close()


OLD_HI = .45      # pr6k 遗留 ③：按下换场景时正在放的旧旗降到的透明度（silk_fx.js OLD_HI；pr6l .65 → .45）
OLD_MID = (1 + OLD_HI) / 2   # pr6l：pointerdown 那一帧先到一半（1 → .725 一帧 .275 ≤ .35），下一帧到 OLD_HI
FLAGS = """() => { const o = {}, inl = {};
  for (const c of document.querySelectorAll('#lkr .lg-card')) { const cs = getComputedStyle(c, '::after');
    if (cs.content && cs.content !== 'none') { const s = cs.scale && cs.scale !== 'none' ? +cs.scale.split(' ')[0] : 1, v = +cs.opacity * s; if (v > .005) o[c.dataset.scene] = v; }
    const st = ['--sx-hi', '--sx-fs', '--sx-fo'].map(p => c.style.getPropertyValue(p)).join(''); if (st || c.classList.contains('sx-was')) inl[c.dataset.scene] = st + (c.classList.contains('sx-was') ? ' was' : ''); }
  return {p: o, inl, last: STAGE._ST.last.playing, live: MO.TL.live()}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", ["press", "scene"])
def test_one_flag_frame_by_frame_from_pointerdown(env, lv, what):
    """必修 2（press 5/5、scene 4/5：33–133ms 旧高亮就往右缩、和自己的字脱开；150–200ms 大厅卡还残留一块蓝、小龙卡已经高亮；scene 0–33ms 新旧同在）：
    冻结时钟逐帧，press 从 pointerdown 起（100ms 松手、150ms 数据到），scene 从数据到的那一刻起：
    提交以前旧旗原样（旗面 = 1、卡上没有任何动效写的变量 / 类）；提交那一帧起旧旗整面没了；任何一帧最多一面旗看得见（旗面 > .005）；新旗只往上缝、最后整面在。
    pr6k（评审 landing-pr6j-motion 遗留 ③，两轮 4/5：0–133ms 旧卡实心旗和新卡按下的亮边同时在）：press 从 pointerdown 那一帧起旧旗降一档——
    只有透明度（--sx-hi = OLD_HI），形状不缩不抽（旗面 = 透明度 × scale = OLD_HI），一直到提交；scene（没有按下）照旧一点不动。"""
    S = frozen(env, lv)
    fr = []
    if what == "press":
        S.js(DEFER, "test")
        b = S.P.p.locator("#lg-dragon .lg-act").bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down(); fr.append(S.js(FLAGS))
        for i in range(1, 10):
            S.js("() => __moAdv(16, 16)")
            if i == 6:
                S.P.p.mouse.up()
            fr.append(S.js(FLAGS))
        S.P.p.wait_for_function("() => !!window.__defer")
        S.js("() => { const f = __defer; window.__defer = null; f(); }")
    else:
        fr.append(S.js(FLAGS))
        S.cur.update(playing="dragon", song="dragon-0", paused=False)
    S.P.p.wait_for_function("() => STAGE._ST.last.playing === 'dragon'")
    fr.append(S.js(FLAGS))
    for _ in range(40):
        S.js("() => __moAdv(16, 16)"); fr.append(S.js(FLAGS))
        if not fr[-1]["live"]:
            break
    c = next(i for i, x in enumerate(fr) if x["last"] == "dragon")
    for j, x in enumerate(fr[:c]):
        if what == "press":
            v = OLD_MID if j == 0 else OLD_HI                                  # pr6l：按下那一帧到一半、下一帧起 OLD_HI
            assert x["p"] == {"lobby": v} and x["inl"] == {"lobby": "%.3f" % v}, x   # 提交前：旧旗从按下那一帧起降一档（只有透明度），新卡没旗
        else:
            assert x["p"] == {"lobby": 1} and not x["inl"], x                 # 提交前：旧旗一点不动，新卡没旗
    for x in fr[c:]:
        assert "lobby" not in x["p"] and "lobby" not in x["inl"] and set(x["p"]) <= {"dragon"}, x   # 提交那一帧起旧旗整面没了，只剩新旗
    nw = [x["p"].get("dragon", 0) for x in fr[c:]]
    assert all(b >= a - 1e-6 for a, b in zip(nw, nw[1:])) and nw[-1] >= .999, nw
    assert S.js("() => document.querySelectorAll('.sx-was, #lkr [style*=\"--sx-\"]').length") == 0
    S.close()


STAGEVIS = """() => { const e = STAGE._ST.el, vis = n => { if (!n || n.hidden || !n.isConnected || !n.getClientRects().length) return 0; let o = 1;
    for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity; return +o.toFixed(4); };
  const v = {}; for (const k of ['eb', 'name', 'song', 'msg', 't0', 'tp', 't1', 'wave', 'ctl']) v[k] = vis(e[k]);
  v.pi = +getComputedStyle(e.pp, '::after').opacity;
  for (const c of document.querySelectorAll('#lkr .lg-card[data-state=playing]')) { const cs = getComputedStyle(c, '::after'); v.flag = cs.opacity + '/' + cs.scale; }
  const o = s => { const n = document.querySelector(s); return n ? +getComputedStyle(n).opacity : 0; };
  return {v, g: [MO.G.base, MO.G.front, MO.G.dim, !!MO.G.ghost], marks: o('.sx-pat') + o('.sx-pin') + o('.sx-ring'), last: [STAGE._ST.last.playing, STAGE._ST.last.track, STAGE._ST.last.state]}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
@pytest.mark.parametrize("what", ["song", "scene", "play", "resume"])
def test_pending_feedback_only_on_the_clicked_target(env, lv, what):
    """必修 3（3/5：33–133ms 整个大标题压到 40–50%，像网页 loading）：pointerdown 到数据到（继续：到松手那一刻乐观提交）之前，
    舞台上每一块（眉标、大字、歌名行、说明、时间标签、波形盒、控制条、播放键字形、正在放的旗）的可见度、丝带门控和按下前一模一样；
    等回话的反馈只在被点的那张卡 / 那个按钮上（full：压痕 / 旗顶平针 / 平针圈看得见；lite 只有按下那一下的透明度轻闪，在被点的元素上）。
    pr6k 遗留 ③：按卡片换场景（scene）时唯一的例外是正在放的旧旗降一档——透明度正好 OLD_HI（pr6l：按下那一帧 OLD_MID）、scale 不变（不缩不抽）。"""
    playing, sel, api, _ = ACT[what] if what != "resume" else ("lobby", "#st-pp", "resume", "")
    S = frozen(env, lv, playing=playing)
    if what == "resume":
        S.P.p.click("#st-pp")
        S.P.p.wait_for_function("() => STAGE._ST.last.paused")
        S.polls(2)
        S.js("() => __moAdv(400, 16)")
    S.js(DEFER, api)
    S.js(TICK1)
    before = S.js(STAGEVIS)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    fr = [S.js(STAGEVIS)]
    for i in range(1, 10 if what != "resume" else 6):
        S.js("() => __moAdv(16, 16)"); S.js(TICK1)
        fr.append(S.js(STAGEVIS))
    bv = dict(before["v"]); bf = bv.pop("flag", None)
    for j, x in enumerate(fr):
        assert x["last"] == before["last"], x                                          # 还没提交
        xv = dict(x["v"]); xf = xv.pop("flag", None)
        assert xv == bv and x["g"] == before["g"], (before, x)                         # 舞台上一点不变
        if what == "scene":                                                            # 按下换场景：旧旗只降透明度一档，形状不动
            assert bf.split("/")[0] == "1" and xf == "%g/%s" % (OLD_MID if j == 0 else OLD_HI, bf.split("/")[1]), (bf, xf)   # pr6l：两帧 .725 → .45
        else:
            assert xf == bf, (bf, xf)
        if lv == "full":
            assert x["marks"] > .5, x                                                  # 等着的反馈在被点的东西上
    S.P.p.mouse.up()
    S.close()


# ---------------- pr6f（评审 ui-critic/reviews/landing-pr6e-motion.md 第 1、2、4 条）----------------
FLASHP = """(sel) => { const b = document.querySelector(sel), t = b.closest('.lg-card') || b, o = s => { const n = document.querySelector(s); return n ? +getComputedStyle(n).opacity : 0; };
  const fl = document.querySelector('.sx-flash'), ok = n => !n || [...n.style].every(p => p.startsWith('transition') || ['opacity', 'transform', 'left', 'top', 'width', 'height'].includes(p));
  return {tf: t.style.transform, flash: o('.sx-flash'), eye: o('.sx-eye'), n: document.querySelectorAll('.sx-flash, .sx-eye').length, fltf: fl ? fl.style.transform : '',
    inside: !!(fl && t.contains(fl)), props: ok(fl) && ok(document.querySelector('.sx-eye'))}; }"""
PRESS_AT = {"card-act": ("lobby", "#lg-dragon .lg-act"), "card-name": ("lobby", "#lg-rift .lg-name"), "song": ("lobby", "#st-sw"),
            "play": ("", "#st-pp"), "resume": ("lobby", "#st-pp")}


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
@pytest.mark.parametrize("what", list(PRESS_AT))
def test_press_sinks_and_needle_prick_flash(env, lv, what):
    """第 1 条（5/5：0ms 只出一圈细虚线，没有下压、缩放或亮闪，像 focus 框）：pointerdown 那一帧（不推时钟）——
    full：被按的东西沉下去（卡片 ≥ 4px + ≤ .97，舞台按钮 ≥ 2px + ≤ .93）、一道亮边（.sx-flash）和落点一颗亮针眼（.sx-eye）满亮；按下那块 2× 放大里
    有一大片明显变亮的像素（亮了 ≥ 60 级的像素：卡片 ≥ 2500、按钮 ≥ 1200；pr6e 只有虚线圈 / 压痕）；亮闪只写透明度 / transform，--d-fast 内走完、节点删掉。
    lite：只有透明度（亮边 1 → 0，不写 transform、没有针眼）。off：什么都没有。"""
    from PIL import Image
    playing, sel = PRESS_AT[what]
    S = frozen(env, lv, playing=playing)
    if what == "resume":
        S.P.p.click("#st-pp"); S.P.p.wait_for_function("() => STAGE._ST.last.paused"); S.polls(2); S.js("() => __moAdv(600, 16)")
    S.js(DEFER, {"card-act": "test", "play": "test", "song": "scene_jump", "resume": "resume"}.get(what, "none"))
    card = sel.startswith("#lg")
    box = S.js(CARD_BOX, sel) if card else S.js("(s) => { const x = document.querySelector(s).getBoundingClientRect(); return {x: x.left - 16, y: x.top - 16, width: x.width + 32, height: x.height + 32}; }", sel)
    b = S.P.p.locator(sel).bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    a = Image.open(io.BytesIO(S.P.p.screenshot(clip=box, scale="device"))).convert("L")
    S.P.p.mouse.down()
    c = Image.open(io.BytesIO(S.P.p.screenshot(clip=box, scale="device"))).convert("L")
    f0 = S.js(FLASHP, sel)
    up = sum(1 for p, q in zip(a.getdata(), c.getdata()) if q - p >= 60)
    if lv == "full":
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", f0["tf"])]
        assert nums[0] >= (4 if card else 2) and nums[1] <= (.97 if card else .93), f0
        assert f0["flash"] >= .95 and f0["eye"] >= .95 and f0["inside"] == card and f0["props"], f0
        assert up >= (2500 if card else 1200), up
    elif lv == "lite":
        assert f0["flash"] >= .95 and f0["eye"] == 0 and f0["fltf"] == "" and f0["props"], f0
        assert up >= 600, up
    else:
        assert f0["n"] == 0 and f0["tf"] == "", f0
    S.js("() => __moAdv(MO.D.fast + 2, 16)")
    # pr6h（评审 landing-pr6f-motion「press 133ms 断了一帧」4/5）：针扎那一下照旧 --d-fast 内走完（针眼删掉、亮闪的时间轴走完）；
    # 会换数据的按下（试听钮 / 换一首 / 播放键，回话被挡着）亮边收到 .5 留着等回话，不会换数据的（卡片名字）亮边收到 0、删掉
    held = what != "card-name" and lv != "off"
    assert S.js("() => document.querySelectorAll('.sx-eye').length") == 0
    assert S.js("() => document.querySelectorAll('.sx-flash').length") == (1 if held else 0)
    if held:
        assert abs(S.js("() => +getComputedStyle(document.querySelector('.sx-flash')).opacity") - .5) < .02
    if lv != "off":
        assert S.js("() => __moLog.filter(l => l.kind === 'flash').slice(-1)[0].end") <= S.js("() => MO.D.fast") + 16      # （冻结时钟按 16ms 一步推：记下的结束时刻落在下一步上）
    S.P.p.mouse.up()
    S.close()


ENT1 = """() => { const e = STAGE._ST.el, nd = e.wave.querySelector('.sx-nd'), wr = e.wave.getBoundingClientRect(), m = nd && /translate\\(([-\\d.]+)px/.exec(nd.style.transform);
  const vis = n => { let o = 1; for (let x = n; x && x.nodeType === 1; x = x.parentElement) o *= +getComputedStyle(x).opacity; return +o.toFixed(4); };
  return {t: MO.now(), nds: document.querySelectorAll('.sx-nd').length, nx: m ? wr.left + +m[1] : null, front: MO.G.front, base: MO.G.base,
    cards: [...e.lg.querySelectorAll('.lg-card')].map(c => { const n = c.querySelector('.sx-est'), r = n && /scaleX\\(([-\\d.]+)\\)/.exec(n.style.transform), b = c.getBoundingClientRect();
      return {x: b.left, r: b.right, h: b.height, s: r ? +r[1] : (n ? -1 : 1), op: c.style.opacity}; }),
    top: vis(e.name), bottom: vis(e.lg), ctf: [...e.lg.querySelectorAll('.lg-card')].map(c => c.style.transform).join(''), live: MO.TL.live('entry') || NAV.busy()}; }"""


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
def test_entry_is_one_motion_top_and_bottom(env, lv):
    """第 2 条（5/5：上半舞台 0ms 整块硬切、下半卡片区是空的，33ms 起第一列半透明浮现——上下割裂）：回到配乐页是一个动作。
    full：按键那一帧上下两半一起是起始态（卡片上沿的平针在 0；pr6i：已有的丝带照旧满画着，不清成平线）；全程只有一根针，走在波形上；同一个前沿缝卡片上沿——
    每一帧，上沿已经缝满的卡都在针的左边附近，还没开始缝的卡都在针的右边附近（±200px）；输入 → 走完 ≤ 400ms。
    pr6h（评审 landing-pr6f-motion 第 1 条 5/5：0ms 只有第一列、字被纵向压扁，二、三列 133 / 167ms 才出现）：卡片从不写透明度、也不写 transform——
    每一帧每张卡都是整张（高度 = 落定后的高度），针走过只加线。
    lite：只有透明度，上下两半每一帧的可见度一样（整页一起进），卡片不写 transform、没有针。off：按键那一帧就是终态。"""
    S = frozen(env, lv)
    S.js("() => NAV.go('party', 'key')")
    S.js("() => __moAdv(700, 16)")
    t0 = S.js("() => MO.now()")
    S.js("() => NAV.go('music', 'key')")
    fr = [S.js(ENT1)]
    for _ in range(60):
        S.js("() => __moAdv(16, 16)")
        fr.append(S.js(ENT1))
        if not fr[-1]["live"]:
            break
    assert not fr[-1]["live"], fr[-1]
    if lv == "full":
        # pr6i（评审 landing-pr6h-motion 第 2 条，4/5：0ms 播放头已在 0:30、波形却是空的，33–267ms 重画）：已有的丝带不清空、不重扫——每一帧门控都是满的，针只从上面走过
        assert all(x["front"] == 1 and x["base"] == 1 for x in fr), [(x["front"], x["base"]) for x in fr]
        assert all(0 <= c["s"] <= .05 for c in fr[0]["cards"][3:]), fr[0]              # 下半：后两列上沿的平针还没开始
        assert all(x["nds"] <= 1 for x in fr), [x["nds"] for x in fr]                   # 只有一根针
        assert all(c["op"] == "" for x in fr for c in x["cards"]), "卡片写了透明度"
        assert all(x["ctf"] == "" for x in fr), [x["ctf"] for x in fr if x["ctf"]][:2]   # pr6h：卡片不写 transform（不缩放、不压扁字）
        hs = [c["h"] for c in fr[-1]["cards"]]
        assert all(abs(c["h"] - h) < .5 for x in fr for c, h in zip(x["cards"], hs)), "有一帧卡片不是整张"
        on = [x for x in fr if x["nx"] is not None and x["nds"] == 1]
        assert len(on) >= 8, len(on)
        for x in on:
            for c in x["cards"]:
                if c["s"] >= .999:
                    assert c["x"] <= x["nx"] + 200, (x["nx"], c)
                if 0 <= c["s"] <= .001:
                    assert c["x"] >= x["nx"] - 200, (x["nx"], c)
        end = S.js("() => __moLog.filter(l => l.kind === 'entry').slice(-1)[0]")
        assert end["how"] == "end" and end["end"] <= 400 + 17, end
    elif lv == "lite":
        assert all(x["nds"] == 0 and x["ctf"] == "" for x in fr), fr
        assert all(abs(x["top"] - x["bottom"]) < 1e-3 for x in fr), [(x["top"], x["bottom"]) for x in fr]
        assert any(0 < x["top"] < 1 for x in fr), [x["top"] for x in fr]
    else:
        assert fr[0]["top"] == 1 and fr[0]["bottom"] == 1 and fr[0]["nds"] == 0 and fr[0]["ctf"] == "", fr[0]
    assert fr[-1]["t"] - t0 <= 400 + 16, fr[-1]["t"] - t0
    end = fr[-1]
    assert end["ctf"] == "" and [end["front"], end["base"]] == [1, 1] and end["nds"] == 0, end
    S.close()


GLYPH = "() => ({g: STAGE._ST.el.pp.textContent, st: STAGE._ST.last.state, stg: STAGE._ST.el.st.dataset.state})"


@pytest.mark.parametrize("lv", ["full", "lite", "off"])
@pytest.mark.parametrize("what", ["play", "resume"])
def test_play_and_resume_flip_on_reply(env, lv, what):
    """第 4 条（4/5：resume 100ms 乐观切图标，play 要等 150ms 回话——同一颗键两种时机）：丝绸里两种都按「后端回话、提交的那一帧」翻。
    pointerdown → 96ms 松手（click）→ 150ms 放行回话：回话之前每一帧字形（▶）和状态都是按下前的；回话处理的那个任务里字形（❚❚）和状态一起换。"""
    S = frozen(env, lv, playing="" if what == "play" else "lobby")
    if what == "resume":
        S.P.p.click("#st-pp"); S.P.p.wait_for_function("() => STAGE._ST.last.paused"); S.polls(2); S.js("() => __moAdv(600, 16)")
    S.js(DEFER, "test" if what == "play" else "resume")
    before = S.js(GLYPH)
    assert before["g"] == "▶", before
    b = S.P.p.locator("#st-pp").bounding_box()
    S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    S.P.p.mouse.down()
    fr = [S.js(GLYPH)]
    t = 0
    while t < 150:
        S.js("() => __moAdv(16, 16)"); t += 16
        if t == 96:
            S.P.p.mouse.up()
        fr.append(S.js(GLYPH))
    assert all(x == before for x in fr), (before, fr)                                 # 回话之前：一样都没翻
    S.P.p.wait_for_function("() => !!window.__defer")
    # 放行回话；回话的处理（产品挂在 api() 上的 then）跑完之后紧接着记一笔（这里的 then 挂在更外一层，排在产品的后面、下一次轮询之前）
    S.js("() => { const f = __defer; window.__defer = null; window.__afterReply = null; f().then(() => { window.__afterReply = " + GLYPH[6:] + "; }); }")
    S.P.p.wait_for_function("() => STAGE._ST.last.state === 'play' && window.__afterReply")
    f = S.js(GLYPH)
    assert f["g"] == "❚❚" and f["stg"] == "play", f                                   # 字形和状态一起换
    if what == "resume":                                                              # 继续：回话本身就是提交（不等下一次轮询）
        assert S.js("() => __afterReply") == f, S.js("() => __afterReply")
    S.close()


# ---------------- 海报不受丝绸动效影响（PR 182 海报静态合进 main 之后，rebase 加的守门） ----------------
# 每一帧要看的：丝绸动效在舞台 / 卡片 / 舞台按钮上能留下的一切痕迹（.sx-* 元素、行内透明度 / transform / --sx-hi、
# 波形门控 MO.G（pr6j 加 lo / x：换歌的轮廓与变形）、舞台元素的行内 clip-path / mask-image、节拍元素、动效计数）。海报下这些必须一直是静止值（播放头 #st-ph 的 transform 是进度写的，不在这里查；节拍元素 = 空就不会写 --beat）
POSTER_FX = """() => { const e = STAGE._ST.el, n = SILKFX.n, G = MO.G;
  const els = [e.eb, e.grp, e.kk, e.ord, e.name, e.song, e.sk, e.title, e.meta, e.msg, e.pp, e.sw, ...document.querySelectorAll('#lkr .lg-card, #lkr .lg-act')];
  return {sx: document.querySelectorAll('[class*="sx-"]').length, inl: els.filter(x => x.style.opacity !== '' || x.style.transform !== '' || x.style.clipPath !== '' || x.style.maskImage !== '' || x.style.getPropertyValue('--sx-hi') !== '').map(x => x.id || x.className),
    live: ['pend', 'scene', 'song', 'play', 'entry', 'press', 'eye', 'flash', 'release', 'wait', 'waitEnd'].filter(k => MO.TL.live(k)), fx: Object.values(n).reduce((a, b) => a + b, 0), g: [G.base, G.front, !!G.ghost, G.dim == null ? 1 : G.dim, G.swell == null ? 1 : G.swell, G.lo || 0, G.x == null ? 1 : G.x],
    beat: STAGE.beatEls().length, enter: NAV.enterMode('music', 'click'), reply: SILKFX.replyFirst(), look: LOOK.cur()}; }"""


@pytest.mark.parametrize("lv", ["full", "lite"])
def test_poster_untouched_by_silk_fx(env, lv):
    """silk_fx.js 只在丝绸下起作用：海报（PR 182 的静态外观）里换场景（试听钮）、换歌、按下卡片 / 舞台按钮、暂停 / 继续、切页回来，
    冻结时钟逐帧都没有任何丝绸动效的痕迹，波形门控一直是静止值。"""
    S = SK.Stage(env, look="poster", motion=lv)
    S.js(FREEZE)
    rest = S.js(POSTER_FX)
    assert rest["look"] == "poster" and rest["g"][0] == 1 and rest["g"][1] in (0, 1), rest
    want = dict(rest, sx=0, inl=[], live=[], fx=0, beat=0, enter="", reply=False)
    assert rest == want, rest
    seen = []

    def frames(n=40):
        for _ in range(n):
            S.js("() => __moAdv(16, 16)")
            seen.append(S.js(POSTER_FX))

    def press(sel):
        b = S.P.p.locator(sel).bounding_box()
        S.P.p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        S.P.p.mouse.down()
        seen.append(S.js(POSTER_FX))                                         # pointerdown 当帧
        frames(6)
        S.P.p.mouse.up()
        frames(20)

    press("#lg-dragon .lg-act")                                              # 试听 = 换场景（后端 test）
    S.P.p.wait_for_function("() => STAGE._ST.last.playing === 'dragon'")
    frames()
    S.cur["song"] = "dragon-1"                                               # 换歌
    S.P.p.wait_for_function("() => STAGE._ST.last.track === 'Kiln'")
    frames()
    press("#st-sw")
    press("#st-pp")                                                          # 暂停
    S.P.p.wait_for_function("() => STAGE._ST.last.paused")
    frames()
    press("#st-pp")                                                          # 继续
    S.P.p.wait_for_function("() => !STAGE._ST.last.paused")
    frames()
    S.js("() => NAV.go('party', 'key')")
    frames(30)
    S.js("() => NAV.go('music', 'key')")
    frames(40)
    bad = [f for f in seen if f != want]
    assert len(seen) > 200 and not bad, bad[:3]
    S.close()
