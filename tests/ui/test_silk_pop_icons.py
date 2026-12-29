"""round9 PR-5 评审跟进（ui-critic/reviews/landing-pr5-icons.md）：丝绸舞台的「播放列表」「本局」两个图标按钮和「本局」弹层。

- 两枚字形分得开（并排 36px 下二值化轮廓的重合度 IoU 低），而且是舞台自己的线：线宽 = 「换一首」箭头的 2px、平头，不是 Material 的 1.5px 圆头；
- 看得见的名字：悬停 / 键盘聚焦时按钮下面出一条小标签（data-tip，CSS 画），和 aria-label 同一句，五种语言都来自 i18n.js；不再有 title（否则悬停出两个提示）；
  小标签不盖波形和时间、不出舞台；
- 「本局」弹层往上开、贴着按钮（横向和按钮重叠），720 / 960 / 1280 / 1440 × 三套主题都不压波形（连同播放头伸出的竖线）、三个时间标签和播放控制，不出舞台；
  「播放列表」弹层同一套摆法（只有 720 档放不下一行多时退回原位：压波形、不压播放控制）；
- 「本局」弹层是丝绸的样子：标签行「本局时间轴 · N 个场景」（英文 1 时用单数），时间轴的节点是圆的线结（不是没上色的空心方框），
  时间用舞台的字（不用等宽字）+ tabular-nums；外框是舞台底色 + 亮青细边，不是通用的 --sh-2 模糊阴影；
- 「下一首」和其他按钮不随图标个数（没在放 0 / 在放 1 / 对局中 2）左右跳：5 个宽度 × 三套主题量包围盒。"""
import os
import sys
from io import BytesIO

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_silk_static as SS  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

THEMES = ["navy", "ink", "blue-white"]
POP_SIZES = [(720, 450), (960, 680), (1280, 800), (1440, 900)]
ALL_SIZES = POP_SIZES + [(1920, 1080)]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


real = SS.real


@pytest.fixture(autouse=True)
def _close_left_pages(monkeypatch):
    """断言失败时 S.close() 走不到：每条用例结束时把这条用例开的页面都关掉（同 test_silk_sizes_states）。"""
    made = []

    class Tracked(SK.Stage):
        def __init__(self, *a, **k):
            made.append(self)
            super().__init__(*a, **k)
    monkeypatch.setattr(SK, "Stage", Tracked)
    yield
    for s in made:
        p = getattr(s, "P", None)
        if p is not None:
            try:
                p.ctx.close()
            except Exception:
                pass


def _theme(S, th):
    S.js("(t) => { if (t === 'navy') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
    S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def _goto(S, scene):
    S.cur.update(playing=scene, song=SK.sid(scene, 0), paused=False)
    S.wait_scene(scene)
    S.polls(2)
    S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def _in_match(S):
    _goto(S, "dragon")
    S.P.p.wait_for_function("() => !document.querySelector('#st-gl').hidden && !document.querySelector('#st-ql').hidden")


# ---------------- 1. 字形 ----------------
def _mask(png):
    from PIL import Image
    im = Image.open(BytesIO(png)).convert("L")
    w, h = im.size
    px = im.load()
    bg = px[w // 2, 1]                                                  # 圆钮上沿里面一点 = 底色（字形在正中）
    ink = [[abs(px[x, y] - bg) > 40 for x in range(w)] for y in range(h)]
    return ink


@pytest.mark.parametrize("th", THEMES)
def test_icons_have_distinct_silhouettes_in_stage_line(env, real, th):
    """两枚字形并排时分得开：在同一个圆钮里截下来二值化，重合度（IoU）< .45（改前「三条线 + 音符」对「三条线 + 三个点」= .58）；
    线宽 / 端头 = 「换一首」的箭头（2px、平头）。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="lobby")
    _theme(S, th)
    _in_match(S)
    S.js("() => document.activeElement && document.activeElement.blur()")
    S.P.p.mouse.move(2, 2)
    a, b = (_mask(S.P.p.locator(s + " svg").screenshot()) for s in ("#st-ql", "#st-gl"))
    ys, xs = range(min(len(a), len(b))), range(min(len(a[0]), len(b[0])))
    inter = sum(1 for y in ys for x in xs if a[y][x] and b[y][x])
    union = sum(1 for y in ys for x in xs if a[y][x] or b[y][x])
    assert union > 0 and inter / union < .45, ("两个图标轮廓太像", inter, union)

    def col_run(m):                                                    # 最长的一段竖直墨迹（占字形框高的比例）
        rows = [y for y in range(len(m)) if any(m[y])]
        best = 0
        for x in range(len(m[0])):
            run = 0
            for y in range(len(m)):
                run = run + 1 if m[y][x] else 0
                best = max(best, run)
        return best / max(1, rows[-1] - rows[0] + 1)
    # 轮廓一横一竖：「本局」有一根贯穿的旗杆（不是又一个横线列表），「播放列表」只有横行（没有竖向的笔画）
    assert col_run(b) >= .8 and col_run(a) <= .4, (col_run(a), col_run(b))
    r = S.js("""() => { const sw = getComputedStyle(document.querySelector('#st-sw'), '::after');
        const st = [...document.querySelectorAll('.st-pb svg :is(path, line, polyline)')].map(p => { const c = getComputedStyle(p); return [c.strokeWidth, c.strokeLinecap]; });
        return {arrow: sw.borderTopWidth, st}; }""")
    assert r["st"] and all(w == r["arrow"] and cap == "butt" for w, cap in r["st"]), r
    S.close()


# ---------------- 1b. 看得见的名字（悬停 / 聚焦小标签 + aria-label，五种语言） ----------------
TIP = """(id) => { const b = document.getElementById(id), a = getComputedStyle(b, '::after'), r = b.getBoundingClientRect();
  return {aria: b.getAttribute('aria-label'), tip: b.dataset.tip || null, title: b.getAttribute('title'), content: a.content, display: a.display,
          w: parseFloat(a.width) || 0, h: parseFloat(a.height) || 0, top: parseFloat(a.top), left: a.left, right: a.right, bottom: r.bottom, btop: r.top}; }"""


@pytest.mark.parametrize("lang,w,h", [("zh", 1440, 900), ("en", 1440, 900), ("es", 1440, 900), ("ja", 1440, 900), ("ko", 1440, 900),
                                      ("es", 960, 680), ("es", 720, 450), ("zh", 720, 450)])
def test_icon_buttons_have_visible_labels(env, real, lang, w, h):
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang, playing="lobby")
    _in_match(S)
    want = S.js("() => [t('q_title'), t('ms_game_tip')]")
    assert all(want) and want[0] != "q_title" and want[1] != "ms_game_tip"
    S.js("() => document.activeElement && document.activeElement.blur()")
    S.P.p.mouse.move(2, 2)
    for bid, label in zip(("st-ql", "st-gl"), want):
        r = S.js(TIP, bid)
        assert r["aria"] == label and r["tip"] == label and r["title"] is None, r          # 一句话：读屏和看到的一样；没有 title 第二个提示
        assert r["content"] in ("none", "normal"), r                                       # 平时不出
        S.P.p.hover("#" + bid)
        r = S.js(TIP, bid)
        assert r["content"] == '"%s"' % label and r["w"] > 0 and r["h"] > 0, r              # 悬停：小标签出来
        S.P.p.mouse.move(2, 2)
    # 键盘：Tab 到按钮上（:focus-visible）同样出
    S.js("() => document.querySelector('#st-sw').focus()")
    S.P.p.keyboard.press("Tab")
    assert S.js("() => document.activeElement.id") == "st-ql"
    r = S.js(TIP, "st-ql")
    assert r["content"] == '"%s"' % want[0], r
    # 小标签在按钮下面（不往上盖波形 / 时间；720 档按钮下面紧挨着下半屏，改往上开），不出舞台；两个按钮的标签都量
    for bid in ("st-ql", "st-gl"):
        S.js("(i) => document.getElementById(i).focus()", bid)
        g = S.js("""() => { const b = document.activeElement, st = document.querySelector('#stage').getBoundingClientRect(), br = b.getBoundingClientRect(), a = getComputedStyle(b, '::after');
            const h = parseFloat(a.height) + parseFloat(a.paddingTop) + parseFloat(a.paddingBottom), w = parseFloat(a.width) + parseFloat(a.paddingLeft) + parseFloat(a.paddingRight);
            const top = a.top === 'auto' ? br.top - parseFloat(a.bottom) - h : br.top + parseFloat(a.top);
            const left = a.left === 'auto' ? br.right - parseFloat(a.right) - w : br.left + br.width / 2 - w / 2;
            return {side: top >= br.bottom ? 'below' : top + h <= br.top ? 'above' : 'over', inStage: left >= st.left - 1 && left + w <= st.right + 1 && top + h <= st.bottom + 1}; }""")
        assert g == {"side": "above" if w < 840 else "below", "inStage": True}, (bid, g)
    S.close()


# ---------------- 2. 「本局」弹层：往上开、不压波形和时间 ----------------
POP_GEOM = r"""(k) => { const R = s => document.querySelector(s).getBoundingClientRect(), vis = s => { const e = document.querySelector(s); return e && !e.closest('[hidden]') && e.getClientRects().length > 0; };
  const p = R('#st-pop'), st = R('#stage'), wv = R('#st-wave'), ctl = R('#st-ctl'), b = R(k === 'g' ? '#st-gl' : '#st-ql');
  const top = vis('.st-ph') ? Math.min(wv.top, R('.st-ph').top) : wv.top;
  const hit = (a, c) => a.left < c.right - .5 && c.left < a.right - .5 && a.top < c.bottom - .5 && c.top < a.bottom - .5;
  const bad = [];
  if (document.querySelector('#st-pop').hidden || !p.width) bad.push('没开');
  const tight = k === 'q' && innerWidth < 840;                         // 播放列表在 720 档可以退回压波形（stage.js popPlace），不压播放控制
  if (!tight && p.bottom > top + .5) bad.push('压到波形 / 播放头 ' + Math.round(p.bottom) + ' > ' + Math.round(top));
  for (const s of tight ? ['#st-ctl', '#st-pp'] : ['#st-wave', '#st-t0', '#st-tp', '#st-t1', '#st-ctl', '#st-pp']) if (vis(s) && hit(p, R(s))) bad.push('压到 ' + s);
  if (p.left < st.left - .5 || p.right > st.right + .5 || p.top < st.top - .5) bad.push('出舞台');
  if (p.left > b.right || p.right < b.left) bad.push('没贴着按钮（横向不重叠）');
  if (p.bottom > b.top) bad.push('没在按钮上方');
  if (k === 'g' && innerWidth >= 1200 && p.bottom < top - 24) bad.push('离按钮太远（宽档放得下就紧贴波形上沿）' + Math.round(top - p.bottom));
  if (k === 'g') for (const s of ['#st-title', '#st-meta', '#st-msg']) if (vis(s)) {          // 「本局」内容少：歌名行也不压（播放列表在 720 放不下时可以退回只躲波形）
    const rg = document.createRange(); rg.selectNodeContents(document.querySelector(s)); const t = rg.getBoundingClientRect();
    if (t.width && hit(p, t)) bad.push('压到歌名行 ' + s); }
  return bad; }"""


@pytest.mark.parametrize("w,h", POP_SIZES)
def test_game_popover_opens_upward_clear_of_progress(env, real, w, h):
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh", playing="lobby")
    _in_match(S)
    out = []
    for th in THEMES:
        _theme(S, th)
        for k, bid in (("g", "#st-gl"), ("q", "#st-ql")):
            S.P.p.click(bid)
            S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            out += [(th, k, x) for x in S.js(POP_GEOM, k)]
            S.P.p.keyboard.press("Escape")
    assert not out, out
    S.close()


def test_game_popover_follows_window_resize(env, real):
    """开着的时候窗口变窄（1440 → 960）：按新的波形位置重摆，仍然不压波形。"""
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="lobby")
    _in_match(S)
    S.P.p.click("#st-gl")
    S.P.p.set_viewport_size({"width": 960, "height": 680})
    S.P.p.wait_for_function("() => matchMedia('(max-width: 960px)').matches")
    S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))")
    assert S.js(POP_GEOM, "g") == []
    S.close()


# ---------------- 2b. 「本局」弹层的样子 ----------------
STYLE = r"""() => { const p = document.querySelector('#st-pop'), cs = getComputedStyle(p), seg = p.querySelector('.ms-seg:last-child'), first = p.querySelector('.ms-seg');
  const k = p.querySelector('.st-popk'), n = p.querySelector('.st-popn'), tt = seg.querySelector('.ms-tt'), gk = p.querySelector('.ms-gk');
  const probe = document.createElement('i'); probe.style.fontFamily = 'var(--font-stage)'; p.append(probe); const stageFont = getComputedStyle(probe).fontFamily;
  probe.style.fontFamily = 'var(--mono)'; const mono = getComputedStyle(probe).fontFamily; probe.remove();
  const knot = e => { const b = getComputedStyle(e, '::before'); return {r: b.borderRadius, bg: b.backgroundColor, w: b.width, h: b.height}; };
  return {label: k && !k.closest('[hidden]') ? k.textContent : null, count: n ? n.textContent : null, gk: gk ? getComputedStyle(gk).display : null,
          knot: knot(seg), knot0: knot(first), ttFont: getComputedStyle(tt).fontFamily, stageFont, mono, num: getComputedStyle(tt).fontVariantNumeric,
          shadow: cs.boxShadow}; }"""


@pytest.mark.parametrize("th", THEMES)
def test_game_popover_is_silk_not_debug_box(env, real, th):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="zh", playing="lobby")
    _in_match(S)
    _theme(S, th)
    S.P.p.click("#st-gl")
    r = S.js(STYLE)
    assert r["label"] == "本局时间轴" and r["count"] == "1 个场景" and r["gk"] == "none", r
    for kn in (r["knot"], r["knot0"]):
        assert kn["r"] not in ("0px", "") and kn["bg"] not in ("rgba(0, 0, 0, 0)", "transparent") and kn["w"] == kn["h"], r   # 圆的、上了色的线结
    assert r["ttFont"] == r["stageFont"] and r["ttFont"] != r["mono"] and "tabular-nums" in r["num"], r
    assert r["shadow"] == "none", r                                                          # 不是通用深色盒 + 模糊阴影
    S.close()


def test_game_popover_count_is_singular_in_english(env, real):
    S = SK.Stage(env, look="silk", w=1440, h=900, motion="off", lang="en", playing="lobby")
    _in_match(S)
    S.P.p.click("#st-gl")
    assert S.js("() => [document.querySelector('.st-popk').textContent, document.querySelector('.st-popn').textContent]") == ["Game timeline", "1 scene"]
    S.close()


# ---------------- 3. 图标个数变了，「下一首」和别的按钮不左右跳 ----------------
BOXES = """() => { const o = {}; for (const s of ['#st-pp', '#st-sw', '#st-ql', '#st-nx', '.st-ctl .ms-vol']) { const e = document.querySelector(s);
  if (!e || e.closest('[hidden]') || !e.getClientRects().length) continue; const r = e.getBoundingClientRect(); o[s] = [Math.round(r.left * 2) / 2, Math.round(r.width * 2) / 2]; }
  o.n = [...document.querySelectorAll('.st-pb')].filter(b => !b.hidden).length; return o; }"""


@pytest.mark.parametrize("w,h", ALL_SIZES)
def test_controls_do_not_shift_with_icon_count(env, real, w, h, monkeypatch):
    """同一个场景（大厅）、同一份歌单：没在放（0 个图标）→ 在放、不在对局里（1 个：播放列表）→ 回到没在放，再在对局里放（2 个：+ 本局）。
    只有图标个数在变，播放键、换一首、播放列表、下一首、音量的左沿一个都不许动。"""
    out = []
    for th in THEMES:
        monkeypatch.setitem(SK.PHASE, "lobby", "Lobby")
        S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang="zh", playing="")
        _theme(S, th)
        idle = S.js(BOXES)
        _goto(S, "lobby")
        one = S.js(BOXES)
        S.cur.update(playing="", song="")
        S.P.p.wait_for_function("() => STAGE._ST.last && STAGE._ST.last.state === 'idle'")
        SK.PHASE["lobby"] = "InProgress"                              # 同一个场景，这回在对局里：多出「本局」
        _goto(S, "lobby")
        S.P.p.wait_for_function("() => !document.querySelector('#st-gl').hidden")
        S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        two = S.js(BOXES)
        assert (idle["n"], one["n"], two["n"]) == (0, 1, 2), (th, idle, one, two)
        for a, b, tag in ((idle, one, "0→1"), (one, two, "1→2"), (idle, two, "0→2")):
            for s in ("#st-pp", "#st-sw", "#st-ql", "#st-nx", ".st-ctl .ms-vol"):
                if s in a and s in b and a[s][0] != b[s][0]:
                    out.append((th, tag, s, a[s], b[s]))
        S.close()
    assert not out, out
