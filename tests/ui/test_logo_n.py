"""配乐屏两款外观 PR-1：左上 logo 换成 logo N（George 2026-12-28 批；LANDING-PLAN §6 第 1、8 行，§7 PR-1）。

- 顶栏：三套主题（格温深蓝 / 墨白 / 蓝白）× 五个尺寸（1920×1080、1440×900、1280×800、960×680、720×450）：
  剪刀图（assets/logo-n.svg，唯一的源，logo.js 内联成 <svg>）载入、不被顶栏或窗口裁掉；剪刀、字标、线、线结都不压页签；顶栏不因 logo 变高；
  读屏名字 = 「Seamstress」（h1 的 aria-label），剪刀 / 线 / 线结是装饰（aria-hidden）；
  线（--stage-hi）和字标（--text）对顶栏底的对比度 ≥ 3:1（按像素取样：先把 logo 藏起来截一张底，取 logo 所在区域里最不利的底色）。
- 顶栏很窄（fitHeader 收到 6 档以上、字标藏起来）：线和线结跟着藏，剪刀照常。
- 赛后小窗 overlay.html 的 36px 头条：同一个文件的小尺寸版，1 倍和 fit() 下限 0.9 倍都在头条里、不压结果词。
- logo 不动：完整 / 简化 / 关闭三档 + 系统减少动态效果下，放歌时 logo 范围内 0 个动画、0 个过渡，连续截图逐像素不变。
- 墨白（PM 12-28）：剪刀、线、光晕都不是蓝 / 青（全页扫描见 test_ink_no_blue.py；这里逐个量 logo 的颜色）；格温 / 蓝白照原样。
- 许可后备（PM 12-28）：按 logo.js 注释拨开关换成 r3.3 原创版，顶栏和小窗都跟着换，排版、墨白无蓝照样成立。
"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_refresh_music as M  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SIZES = [(1920, 1080), (1440, 900), (1280, 800), (960, 680), (720, 450)]
THEMES = ["", "ink", "blue-white"]          # "" = 格温深蓝（默认，<html> 没有 data-theme）


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def open_logo(env, w=1440, h=900, theme="", motion="off", state=None):
    P = M.open_page(env, w=w, h=h, motion=motion, state=state or M.playing_state())
    if theme:
        P.js("(t) => THEME.apply(t, {instant: true})", theme)
    P.p.wait_for_function("() => document.querySelector('header .lgn-mark > svg.lgn-svg')")
    P.p.wait_for_timeout(150)
    return P


GEOM = """() => {
  const hd = document.querySelector('header'), q = s => hd.querySelector(s);
  const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return r.width && r.height ? {l: r.left, t: r.top, r: r.right, b: r.bottom} : null; };
  const cs = getComputedStyle(hd), pt = parseFloat(cs.paddingTop), pb = parseFloat(cs.paddingBottom);
  const tab = q('.hdr-tab'), rg = document.createRange(); rg.selectNodeContents(tab);
  const h1 = q('.brand h1'), mark = q('.lgn-mark');
  return {vw: innerWidth, fit: hd.dataset.fit, hd: box(hd), content: hd.clientHeight - pt - pb, brand: box(q('.brand')),
          mark: box(mark), lgn: box(q('.lgn')), h1: box(h1), thread: box(q('.lgn-thread')), knot: box(q('.lgn-knot')),
          tabs: box(q('#hdr-tabs')), tabText: box(rg), hdOver: hd.scrollWidth - hd.clientWidth,
          h1Clip: h1 && h1.getClientRects().length ? h1.scrollWidth - h1.clientWidth : 0,
          src: mark.dataset.src, alt: mark.getAttribute('aria-hidden'), loaded: !!mark.querySelector(':scope > svg.lgn-svg'),
          ver: mark.querySelector('svg') && mark.querySelector('svg').dataset.ver,
          name: h1.getAttribute('aria-label'), text: h1.textContent,
          hidden: [...hd.querySelectorAll('.lgn-thread, .lgn-knot')].map(e => e.getAttribute('aria-hidden')),
          oldLogo: !!hd.querySelector('.aura, img[src="logo.png"]')};
}"""


def _inside(a, b, tol=0.5):
    return a["l"] >= b["l"] - tol and a["t"] >= b["t"] - tol and a["r"] <= b["r"] + tol and a["b"] <= b["b"] + tol


@pytest.mark.parametrize("theme", THEMES, ids=["navy", "ink", "blue-white"])
@pytest.mark.parametrize("w,h", SIZES, ids=[f"{w}x{h}" for w, h in SIZES])
def test_header_logo_fits_and_names(env, w, h, theme):
    P = open_logo(env, w, h, theme)
    try:
        g = P.js(GEOM)
        assert g["loaded"] and g["src"] == "assets/logo-n.svg" and g["ver"] == "N" and not g["oldLogo"], g
        # 读屏：名字只有一个（h1 的 aria-label），剪刀 / 线 / 线结是装饰
        assert g["name"] == "Seamstress" and g["text"] == "SEAMSTRESS" and g["alt"] == "true", g
        assert all(v == "true" for v in g["hidden"]) and len(g["hidden"]) == 2, g
        assert P.p.get_by_role("heading", name="Seamstress").count() == 1
        hd = g["hd"]
        view = {"l": 0, "t": 0, "r": g["vw"], "b": h}
        # 不被裁：剪刀图（含光晕留白）整张在顶栏里、在窗口里；字标不溢出；顶栏不横向溢出
        assert _inside(g["mark"], hd) and _inside(g["mark"], view), g
        assert g["h1Clip"] <= 0 and g["hdOver"] <= 0, g
        for k in ("thread", "knot"):
            assert _inside(g[k], hd), (k, g)
        # 不撑高：logo 那一格不比顶栏内容框高（剪刀图伸出去的部分是绝对定位，不进排版）
        assert g["brand"]["b"] - g["brand"]["t"] <= g["content"] + 0.5, g
        # 不压页签：logo 所有部件的右缘都在页签左边，线结和第一个页签的字之间至少留 12px（免得读成页签下划线）
        right = max(g[k]["r"] for k in ("mark", "lgn", "h1", "thread", "knot") if g[k])
        assert right <= g["tabs"]["l"], g
        assert g["tabText"]["l"] - g["knot"]["r"] >= 12, g
        # 线托在字标下面：线在字标盒子范围内横向展开，线结落在字标末字之前
        assert g["thread"]["l"] < g["h1"]["l"] and g["knot"]["r"] <= g["h1"]["r"] + 0.5, g
    finally:
        P.close()


def test_header_height_same_in_every_theme(env):
    """顶栏高度和主题无关，和换 logo 前一样由内容框决定（顶栏定档 --hdr-h 是以后的 PR）。"""
    hs = set()
    for theme in THEMES:
        P = open_logo(env, 1440, 900, theme)
        try:
            hs.add(P.js("() => document.querySelector('header').getBoundingClientRect().height"))
        finally:
            P.close()
    assert len(hs) == 1, hs


def _lum(c):
    f = lambda v: (v / 255) / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4
    return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2])


def _cr(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


def _worst_bg(png, box, fg):
    """box 范围里（CSS px，DPR 1）和 fg 对比度最低的底色像素。"""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    l, t, r, b = (int(round(v)) for v in (box["l"], box["t"], box["r"], box["b"]))
    crop = im.crop((max(l, 0), max(t, 0), min(r, im.width), min(b, im.height)))
    return min((_cr(fg, px), px) for px in set(crop.get_flattened_data() if hasattr(crop, 'get_flattened_data') else crop.getdata()))


@pytest.mark.parametrize("theme", THEMES, ids=["navy", "ink", "blue-white"])
def test_thread_and_wordmark_contrast(env, theme):
    """线（--stage-hi）和字标（--text）对顶栏底 ≥ 3:1（图形门槛；字标是 28px 粗体大字，同样按 3:1）。
    底按像素取：把剪刀、字标、线、线结藏起来截一张，在线 / 字标的盒子里找和前景最接近的底色（布纹、渐变、蕾丝花边都算进去）。"""
    P = open_logo(env, 1440, 900, theme)
    try:
        info = P.js("""() => { const q = s => document.querySelector(s), box = e => { const r = e.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom}; };
            const rgb = s => s.match(/[\\d.]+/g).slice(0, 3).map(Number);
            const tp = q('.lgn-thread path');
            return {thread: box(q('.lgn-thread')), h1: box(q('.brand h1')), knot: box(q('.lgn-knot')),
                    line: rgb(getComputedStyle(tp).stroke), text: rgb(getComputedStyle(q('.brand h1')).color),
                    lineW: parseFloat(getComputedStyle(tp).strokeWidth)}; }""")
        assert info["lineW"] >= 2, info
        P.p.add_style_tag(content=".brand .lgn, .brand h1, .lgn-thread, .lgn-knot{visibility:hidden!important}")
        P.p.wait_for_timeout(100)
        png = P.p.screenshot(clip={"x": 0, "y": 0, "width": 700, "height": 90})
        r_line, px_line = _worst_bg(png, info["thread"], tuple(info["line"]))
        r_text, px_text = _worst_bg(png, info["h1"], tuple(info["text"]))
        assert r_line >= 3, (theme, info["line"], px_line, r_line)
        assert r_text >= 3, (theme, info["text"], px_text, r_text)
    finally:
        P.close()


def test_very_narrow_header_hides_thread_with_wordmark(env):
    """fitHeader 收到 6 档以上（字标藏起来）：线和线结跟着藏，剪刀还在、不压页签。"""
    P = open_logo(env, 960, 640)
    try:
        P.js("() => { const i = document.createElement('i'); i.style.cssText = 'flex:none;width:520px'; document.querySelector('header .brand').after(i); }")
        P.p.wait_for_timeout(250)
        g = P.js(GEOM)
        assert int(g["fit"]) >= 6 and g["h1"] is None and g["thread"] is None and g["knot"] is None, g
        assert g["mark"] and _inside(g["mark"], g["hd"]) and g["lgn"]["r"] <= g["tabs"]["l"], g
    finally:
        P.close()


ANIMS = """() => {
  const els = [...document.querySelectorAll('header .brand, header .brand *')];
  const dur = v => v.split(',').some(x => parseFloat(x) > 0);
  // 关键帧动画：一个都不挂。过渡不看计算值：简化档的全局规则给所有元素都写了 --d-lite 的颜色 / 透明度过渡（不是 logo 自己的动效）；
  // logo 的规则里不写 transition，正在跑的 CSS 过渡由下面的 getAnimations() 抓，逐像素截图兜底
  const trans = els.filter(e => { const cs = getComputedStyle(e); return cs.animationName !== 'none' && dur(cs.animationDuration); })
                   .map(e => e.className.baseVal ?? e.className);
  const anims = document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('header .brand')).length;
  return {trans, anims};
}"""


@pytest.mark.parametrize("motion,reduce", [("full", False), ("lite", False), ("off", False), ("full", True)],
                         ids=["full", "lite", "off", "reduced-motion"])
def test_logo_has_zero_animation_frames(env, motion, reduce):
    """logo 是静态的：放歌时（--beat / --energy 每帧在写）logo 范围内没有动画、没有过渡，1.2 秒里 6 张截图逐像素一样。"""
    P = open_logo(env, 1440, 900, motion=motion)
    try:
        if reduce:
            P.p.emulate_media(reduced_motion="reduce")
        P.p.wait_for_timeout(300)
        r = P.js(ANIMS)
        assert r == {"trans": [], "anims": 0}, r
        box = P.js("() => { const r = document.querySelector('header .brand').getBoundingClientRect(); return {x: 0, y: 0, width: Math.ceil(r.right) + 8, height: 78}; }")
        shots, anims = [], []
        for _ in range(6):
            shots.append(P.p.screenshot(clip=box))
            anims.append(P.js(ANIMS)["anims"])
            P.p.wait_for_timeout(200)
        assert len(set(shots)) == 1 and not any(anims), anims
    finally:
        P.close()


# ---------------- 赛后小窗 ----------------
@pytest.fixture(scope="module")
def ov(env):
    """小窗的静态服务器（ui/ + /ui-tokens.css）；浏览器和顶栏的测试共用一个（同一个进程里只能开一个 sync_playwright）。"""
    import overlay_env as OE
    srv, port = OE.serve()
    yield env[0], port
    srv.shutdown()


OV_GEOM = """() => { const box = s => { const r = document.querySelector(s).getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom}; };
  const i = document.querySelector('.hd .lgn');
  return {hd: box('.hd'), lgn: box('.hd .lgn'), res: box('#res'), k: +getComputedStyle(document.documentElement).getPropertyValue('--ov-k'),
          src: i.dataset.src, hidden: i.getAttribute('aria-hidden'), loaded: !!i.querySelector(':scope > svg.lgn-svg'),
          ver: i.querySelector('svg') && i.querySelector('svg').dataset.ver,
          anims: document.getAnimations().filter(a => a.effect && a.effect.target === i).length,
          trans: getComputedStyle(i).transitionDuration}; }"""


@pytest.mark.parametrize("theme", ["", "ink", "blue-white"], ids=["navy", "ink", "blue-white"])
@pytest.mark.parametrize("scale,size", [("1x", (436, 308)), ("0.9x", (393, 278))])
def test_overlay_header_small_logo(ov, theme, scale, size):
    import overlay_env as OE
    b, port = ov
    P = OE.Page(b, port, OE.state("zh", theme, False, "off"), size=size)
    try:
        P.settle()
        P.p.wait_for_function("() => document.querySelector('.hd .lgn > svg.lgn-svg')")
        g = P.p.evaluate(OV_GEOM)
        assert g["loaded"] and g["src"] == "assets/logo-n.svg" and g["ver"] == "N" and g["hidden"] == "true", g
        assert abs(g["k"] - (1 if scale == "1x" else 393 / 436)) < 0.01, g
        assert _inside(g["lgn"], g["hd"]), g                       # 不被 36px 头条裁掉
        assert g["lgn"]["r"] <= g["res"]["l"], g                    # 不压结果词
        assert g["lgn"]["l"] >= g["hd"]["l"] + 8 * g["k"], g        # 剪刀左缘贴着内容线，不顶到窗口边
        assert g["anims"] == 0 and g["trans"] in ("0s", ""), g
    finally:
        P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_overlay_logo_gives_way_to_numbers(ov, lang):
    """小窗头条窄的时候 logo 让位：带着 logo 会多藏模式名以外的任何一段、或 K/D/A 右边不到 16px，就不放 logo（西语三位数秒数时）。
    放着 logo 时，不放 logo 也只多露出模式名；不放时 K/D/A 的余量和改前一样。"""
    import overlay_env as OE
    b, port = ov
    P = OE.Page(b, port, OE.state(lang, "ink", False, "off", left=120, total=120))
    try:
        P.settle()
        r = P.p.evaluate("""() => { const M = document.getElementById('meta'), lg = document.querySelector('.hd .lgn');
          const shown = () => [...M.querySelectorAll('.seg')].filter(g => !g.hidden).map(g => +g.dataset.p);
          const kda = M.querySelector('.seg[data-p="0"]');
          const out = {logo: !lg.hidden, shown: shown(), slack: M.getBoundingClientRect().right - kda.getBoundingClientRect().right, meta: M.getBoundingClientRect().width};
          return out; }""")
        P.p.evaluate("() => { document.querySelector('.hd .lgn').remove(); dispatchEvent(new Event('resize')); }")   # 没有 logo 时同样的数据露出哪几段
        P.frame()
        r["without"] = P.p.evaluate("() => [...document.querySelectorAll('#meta .seg')].filter(g => !g.hidden).map(g => +g.dataset.p)")
        if r["logo"]:
            assert r["slack"] >= 16 and all(p in r["shown"] for p in r["without"] if p < 5), r
        else:
            assert r["meta"] >= 48, r
        if lang == "zh":
            assert r["logo"], r                                   # 中文默认数据下放得下
    finally:
        P.close()


# ---------------- 墨白无蓝（PM 12-28）----------------
LOGO_COLORS = """(sel) => {
  const root = document.querySelector(sel), out = [];
  const rgb = s => (s.match(/[\\d.]+/g) || []).slice(0, 3).map(Number);
  for (const e of root.querySelectorAll('*')) {
    const cs = getComputedStyle(e), cls = e.getAttribute('class') || e.tagName;
    if (/^fe(Flood)$/.test(e.tagName)) out.push([cls, 'flood-color', rgb(cs.floodColor)]);
    else if (e instanceof SVGGeometryElement) {
      if (cs.fill !== 'none') out.push([cls, 'fill', rgb(cs.fill)]);
      if (cs.stroke !== 'none') out.push([cls, 'stroke', rgb(cs.stroke)]);
    }
  }
  return out;
}"""


def _hue_sat(c):
    import colorsys
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in c))
    return h * 360, s, l


def _blueish(c):
    h, s, l = _hue_sat(c)
    return 170 <= h <= 260 and s >= .30 and l > .06            # 同 test_ink_no_blue 的门槛（青也算蓝）


def test_ink_header_logo_has_no_blue_or_cyan(env):
    """墨白：剪刀的刀面、刀身（滤镜里的 feFlood）、描边、轴钉、光晕，线（--stage-hi）都没有蓝 / 青；格温下原样是青（同一份 SVG）。"""
    P = open_logo(env, 1440, 900, "ink")
    try:
        cols = P.js(LOGO_COLORS, "header .lgn-mark")
        cols += [["thread", "stroke", P.js("() => (getComputedStyle(document.querySelector('.lgn-thread path')).stroke.match(/[\\d.]+/g) || []).slice(0, 3).map(Number)")]]
        assert len(cols) >= 15, cols
        bad = [c for c in cols if _blueish(c[2])]
        assert not bad, bad
        # 墨白 --stage-hi 是骨白（暖、低饱和），不是格温的青
        line = cols[-1][2]
        h, s, l = _hue_sat(line)
        assert l > .8 and s < .5 and not (170 <= h <= 260), line
        # 截图兜底：logo 盒子里没有一个像素是蓝 / 青（滤镜、光晕、抗锯齿都算）
        from PIL import Image
        box = P.js("() => { const r = document.querySelector('header .brand').getBoundingClientRect(); return {x: 0, y: 0, width: Math.ceil(r.right), height: 80}; }")
        im = Image.open(io.BytesIO(P.p.screenshot(clip=box))).convert("RGB")
        px = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        blue_px = [c for c in set(px) if _blueish(c) and _hue_sat(c)[1] >= .45 and max(c) > 60]
        assert not blue_px, blue_px[:10]
    finally:
        P.close()
    P = open_logo(env, 1440, 900, "")
    try:
        assert any(_blueish(c[2]) for c in P.js(LOGO_COLORS, "header .lgn-mark")), "格温下 logo 应仍是原样的青"
    finally:
        P.close()


def test_ink_overlay_logo_has_no_blue_or_cyan(ov):
    import overlay_env as OE
    b, port = ov
    P = OE.Page(b, port, OE.state("zh", "ink", False, "off"))
    try:
        P.settle()
        P.p.wait_for_function("() => document.querySelector('.hd .lgn > svg.lgn-svg')")
        cols = P.p.evaluate(LOGO_COLORS, ".hd .lgn")
        assert len(cols) >= 14 and not [c for c in cols if _blueish(c[2])], cols
    finally:
        P.close()


# ---------------- 许可后备：一键换回 r3.3（PM 12-28）----------------
def _flipped_logo_js():
    import importlib.util
    spec = importlib.util.spec_from_file_location("logo_n_scope", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "test_logo_n_scope.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.switch_to_fallback(mod.LOGO_JS.read_text("utf-8"))


class _Switched:
    """浏览器包一层：每个新上下文里的 logo.js 换成拨过开关的版本（和运维照注释改那一行得到的文件逐字相同）。"""

    def __init__(self, b):
        self.b, self.js = b, _flipped_logo_js()

    def new_context(self, **kw):
        c = self.b.new_context(**kw)
        c.route("**/logo.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body=self.js))
        return c

    def __getattr__(self, k):
        return getattr(self.b, k)


@pytest.mark.parametrize("theme", THEMES, ids=["navy", "ink", "blue-white"])
def test_fallback_switch_header(env, theme):
    b, port = env
    P = open_logo((_Switched(b), port), 1440, 900, theme)
    try:
        g = P.js(GEOM)
        assert g["loaded"] and g["src"] == "assets/logo-n-r33.svg" and g["ver"] == "N-r33", g
        assert _inside(g["mark"], g["hd"]) and g["brand"]["b"] - g["brand"]["t"] <= g["content"] + 0.5, g
        assert max(g[k]["r"] for k in ("mark", "lgn", "h1", "thread", "knot")) <= g["tabs"]["l"], g
        assert not P.errs, P.errs
        if theme == "ink":
            bad = [c for c in P.js(LOGO_COLORS, "header .lgn-mark") if _blueish(c[2])]
            assert not bad, bad
    finally:
        P.close()


def test_fallback_switch_overlay(ov):
    import overlay_env as OE
    b, port = ov
    P = OE.Page(_Switched(b), port, OE.state("zh", "ink", False, "off"))
    try:
        P.settle()
        P.p.wait_for_function("() => document.querySelector('.hd .lgn > svg.lgn-svg')")
        g = P.p.evaluate(OV_GEOM)
        assert g["src"] == "assets/logo-n-r33.svg" and g["ver"] == "N-r33", g
        assert _inside(g["lgn"], g["hd"]) and g["lgn"]["r"] <= g["res"]["l"], g
        assert not [c for c in P.p.evaluate(LOGO_COLORS, ".hd .lgn") if _blueish(c[2])]
    finally:
        P.close()
