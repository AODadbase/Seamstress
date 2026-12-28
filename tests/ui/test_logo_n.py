"""配乐屏两款外观 PR-1：左上 logo 换成 logo N（George 2026-12-28 批；LANDING-PLAN §6 第 1、8 行，§7 PR-1）。

- 顶栏：三套主题（格温深蓝 / 墨白 / 蓝白）× 五个尺寸（1920×1080、1440×900、1280×800、960×680、720×450）：
  剪刀图（assets/logo-n.svg，唯一的源，logo.js 内联成 <svg>）载入、不被顶栏或窗口裁掉；剪刀、字标都不压页签；顶栏不因 logo 变高；
  读屏名字 = 「Seamstress」（h1 的 aria-label），剪刀是装饰（aria-hidden）；
  剪刀刀身和字标（--text）对顶栏底的对比度 ≥ 3:1（按像素取样：先把 logo 藏起来截一张底，取 logo 所在区域里最不利的底色）。
- PR 159 并排盲比第二轮（ui-critic landing-pr1-sxs）：剪刀没有光晕（不读成发光的「X」）；托字的线和粉色线结删掉
  （5/5 读成进度条 / 滑块、3/5 和「配乐」页签下划线混淆），品牌区里没有粉色像素、字标下面没有横线；
  剪刀比上一版大（1x 下剪影更粗）；赛后小窗头条不放 logo（0.9x 下 5/5 认不出），头条也不再重复模式名「召唤师峡谷」。
- 顶栏很窄（fitHeader 收到 6 档以上、字标藏起来）：剪刀照常。
- logo 不动：完整 / 简化 / 关闭三档 + 系统减少动态效果下，放歌时 logo 范围内 0 个动画、0 个过渡，连续截图逐像素不变。
- 颜色跟主题（PM 12-28 / sxs 第 3 条）：格温 = 主题自己的淡蓝（刀面 = 「配乐」页签下划线同一个 --gwen-hi，外轮廓 = 更暗的 --gwen；
  PR 159 复比 landing-pr1b-sxs：原样的高饱和青读成霓虹 / 外挂图标，不再用）；墨白 = 骨白 + 白金，没有蓝 / 青（全页扫描见 test_ink_no_blue.py）；
  蓝白 = 深蓝岛上的白 + 柔蓝（自己的一套）。
- 许可后备（PM 12-28）：按 logo.js 注释拨开关换成 r3.3 原创版，顶栏跟着换，排版、墨白无蓝照样成立。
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
          mark: box(mark), lgn: box(q('.lgn')), h1: box(h1), brandKids: [...q('.brand').querySelectorAll('*')].filter(e => !e.closest('.lgn-mark')).map(e => e.tagName.toLowerCase() + '.' + (e.getAttribute('class') || '')),
          tabs: box(q('#hdr-tabs')), tabText: box(rg), hdOver: hd.scrollWidth - hd.clientWidth,
          h1Clip: h1 && h1.getClientRects().length ? h1.scrollWidth - h1.clientWidth : 0,
          src: mark.dataset.src, alt: mark.getAttribute('aria-hidden'), loaded: !!mark.querySelector(':scope > svg.lgn-svg'),
          ver: mark.querySelector('svg') && mark.querySelector('svg').dataset.ver,
          name: h1.getAttribute('aria-label'), text: h1.textContent,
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
        # 读屏：名字只有一个（h1 的 aria-label），剪刀是装饰
        assert g["name"] == "Seamstress" and g["text"] == "SEAMSTRESS" and g["alt"] == "true", g
        # 品牌区只有剪刀格和字标：托字的线、粉色线结都删了（PR 159 并排盲比第二轮）
        assert g["brandKids"] == ["div.lgn", "div.", "h1."], g        # 剪刀格（里面是内联的剪刀）+ 字标
        assert P.p.get_by_role("heading", name="Seamstress").count() == 1
        hd = g["hd"]
        view = {"l": 0, "t": 0, "r": g["vw"], "b": h}
        # 不被裁：剪刀图（含光晕留白）整张在顶栏里、在窗口里；字标不溢出；顶栏不横向溢出
        assert _inside(g["mark"], hd) and _inside(g["mark"], view), g
        assert g["h1Clip"] <= 0 and g["hdOver"] <= 0, g
        # 不撑高：logo 那一格不比顶栏内容框高（剪刀图伸出去的部分是绝对定位，不进排版）
        assert g["brand"]["b"] - g["brand"]["t"] <= g["content"] + 0.5, g
        # 不压页签：logo 所有部件的右缘都在页签左边
        right = max(g[k]["r"] for k in ("mark", "lgn", "h1") if g[k])
        assert right <= g["tabs"]["l"], g
        # 剪刀在字标左边、不贴字（至少 8px），竖向居中大致对齐字标（中心差 ≤ 6px）
        assert g["h1"]["l"] - g["mark"]["r"] >= 8, g
        assert abs((g["mark"]["t"] + g["mark"]["b"]) / 2 - (g["h1"]["t"] + g["h1"]["b"]) / 2) <= 6, g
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
def test_shears_body_and_wordmark_contrast(env, theme):
    """剪刀的外轮廓（滤镜里的刀身 .lb）和字标（--text）对顶栏底 ≥ 3:1（图形门槛；字标是 28px 粗体大字，同样按 3:1）。
    底按像素取：把剪刀、字标藏起来截一张，在剪刀 / 字标的盒子里找和前景最接近的底色（布纹、渐变、蕾丝花边都算进去）。"""
    P = open_logo(env, 1440, 900, theme)
    try:
        info = P.js("""() => { const q = s => document.querySelector(s), box = e => { const r = e.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom}; };
            const rgb = s => s.match(/[\\d.]+/g).slice(0, 3).map(Number);
            return {mark: box(q('header .lgn-mark')), h1: box(q('.brand h1')),
                    body: rgb(getComputedStyle(q('header .lgn-mark feFlood.lb')).floodColor), text: rgb(getComputedStyle(q('.brand h1')).color)}; }""")
        P.p.add_style_tag(content=".brand .lgn, .brand h1{visibility:hidden!important}")
        P.p.wait_for_timeout(100)
        png = P.p.screenshot(clip={"x": 0, "y": 0, "width": 700, "height": 90})
        r_body, px_body = _worst_bg(png, info["mark"], tuple(info["body"]))
        r_text, px_text = _worst_bg(png, info["h1"], tuple(info["text"]))
        assert r_body >= 3, (theme, info["body"], px_body, r_body)
        assert r_text >= 3, (theme, info["text"], px_text, r_text)
    finally:
        P.close()


def _pinkish(c):
    h, s, l = _hue_sat(c)
    return 300 <= h <= 350 and s >= .35 and .35 <= l <= .9          # --stitch-pink #F4A9C8 约 335°


@pytest.mark.parametrize("theme", THEMES, ids=["navy", "ink", "blue-white"])
def test_no_glow_no_pink_no_underline_thread(env, theme):
    """PR 159 并排盲比第二轮：剪刀没有光晕（SVG 里没有模糊滤镜，剪刀外 3px 一圈全是顶栏底色）；
    品牌区里没有粉色像素（粉色线结删了）；字标下面、和页签下划线同一高度的那条带上没有横线。"""
    P = open_logo(env, 1440, 900, theme)
    try:
        r = P.js("""() => { const m = document.querySelector('header .lgn-mark');
            return {blur: m.querySelectorAll('feGaussianBlur, feDropShadow').length, filt: getComputedStyle(m).filter + getComputedStyle(m.querySelector('svg')).filter}; }""")
        assert r["blur"] == 0 and "drop-shadow" not in r["filt"] and "blur" not in r["filt"], r
        from PIL import Image
        box = P.js("""() => { const b = document.querySelector('header .brand').getBoundingClientRect(), h = document.querySelector('header').getBoundingClientRect();
            const u = document.querySelector('.hdr-ink').getBoundingClientRect(), h1 = document.querySelector('.brand h1').getBoundingClientRect();
            return {x: 0, y: 0, width: Math.ceil(b.right), height: Math.floor(h.bottom) - 8, ink: [u.top, u.bottom], h1: [h1.left, h1.right, h1.bottom]}; }""")
        # 粉色只看 logo 区域自己画的东西：字标字形画成透明（系统字体的次像素彩边不算），字标的盒子 / 伪元素照旧在样本里
        P.p.add_style_tag(content=HIDE_WORDMARK)
        P.p.wait_for_timeout(100)
        png = P.p.screenshot(clip={k: box[k] for k in ("x", "y", "width", "height")})
        im = Image.open(io.BytesIO(png)).convert("RGB")
        px = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        pink = [c for c in set(px) if _pinkish(c)]
        assert not pink, pink[:10]
        # 字标下面（字底到顶栏底花边之前）一条横线都没有：每一行和该行最常见的底色差都很小
        P.p.add_style_tag(content=".brand h1{visibility:hidden!important}")
        P.p.wait_for_timeout(100)
        band = Image.open(io.BytesIO(P.p.screenshot(clip={"x": box["h1"][0], "y": box["h1"][2], "width": box["h1"][1] - box["h1"][0], "height": max(1, box["height"] - box["h1"][2])}))).convert("L")
        w, hgt = band.size
        for y in range(hgt):
            row = [band.getpixel((x, y)) for x in range(w)]
            med = sorted(row)[len(row) // 2]
            bright = sum(1 for v in row if v - med > 40)
            assert bright < w * 0.3, (theme, y, bright, w)
    finally:
        P.close()


def test_shears_bigger_than_round_one(env):
    """1x 下剪刀剪影比第一版大：画出来的剪刀高 ≥ 62px、宽 ≥ 38px（第一版约 60 × 39，含光晕的框 46 × 67），仍在顶栏里。"""
    P = open_logo(env, 1440, 900)
    try:
        from PIL import Image
        P.p.add_style_tag(content="header,header::before,header::after{background:#000!important;backdrop-filter:none!important} .brand h1{visibility:hidden!important}")
        P.p.wait_for_timeout(100)
        r = P.js("() => { const m = document.querySelector('header .lgn-mark').getBoundingClientRect(); return {x: Math.floor(m.left) - 2, y: 0, width: Math.ceil(m.width) + 4, height: 78}; }")
        im = Image.open(io.BytesIO(P.p.screenshot(clip=r))).convert("L").point(lambda v: 255 if v > 40 else 0)
        l, t, rr, b = im.getbbox()
        assert b - t >= 62 and rr - l >= 38, (l, t, rr, b)
    finally:
        P.close()


def test_very_narrow_header_keeps_the_shears(env):
    """fitHeader 收到 6 档以上（字标藏起来）：剪刀还在、不压页签。"""
    P = open_logo(env, 960, 640)
    try:
        P.js("() => { const i = document.createElement('i'); i.style.cssText = 'flex:none;width:520px'; document.querySelector('header .brand').after(i); }")
        P.p.wait_for_timeout(250)
        g = P.js(GEOM)
        assert int(g["fit"]) >= 6 and g["h1"] is None, g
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


@pytest.mark.parametrize("theme", ["", "ink", "blue-white"], ids=["navy", "ink", "blue-white"])
@pytest.mark.parametrize("scale,size", [("1x", (436, 308)), ("0.9x", (393, 278))])
def test_overlay_header_has_no_logo_and_no_repeated_mode(ov, theme, scale, size):
    """PR 159 并排盲比第二轮：赛后小窗头条不放 logo（0.9x 下 5/5 读成领结 / 色块），不载入 logo.js；
    排名卡图页签上头条不显示模式名（卡图第一行就是「召唤师峡谷 · 时长 · 人头」，写两遍是重复；八维 / 走势上照常显示，
    见 test_overlay_page.py 的 test_mode_name_hidden_only_on_the_card_tab）。K/D/A、时长照常。"""
    import overlay_env as OE
    b, port = ov
    st = OE.state("zh", theme, False, "off")
    mode = st["head"]["mode"]
    assert mode                                                    # 夹具里有模式名，下面的「不出现」才有意义
    P = OE.Page(b, port, st, size=size, tab="card")
    try:
        P.settle()
        r = P.p.evaluate("""() => ({logo: document.querySelectorAll('[data-logo-n], .lgn, .lgn-svg').length,
            js: [...document.scripts].some(s => /logo\\.js/.test(s.src)), meta: document.getElementById('meta').textContent,
            hd: document.querySelector('.hd').innerText, k: +getComputedStyle(document.documentElement).getPropertyValue('--ov-k')})""")
        assert abs(r["k"] - (1 if scale == "1x" else 393 / 436)) < 0.01, r
        assert r["logo"] == 0 and not r["js"], r
        assert mode not in r["hd"] and "3/3/3" in r["meta"], (mode, r)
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


# 截图类检查只看 logo 自己的像素：字标字形画成透明（盒子、伪元素、背景照旧），系统字体渲染（次像素彩边）不进样本
HIDE_WORDMARK = ".brand h1{color:transparent!important;-webkit-text-stroke:0!important}"
# 剪刀盒子（.lgn-mark，绝对定位、上下伸出品牌格）按整像素向外取，截到顶栏里为止
MARK_CLIP = """() => { const r = document.querySelector('header .lgn-mark').getBoundingClientRect(), h = document.querySelector('header').getBoundingClientRect();
  const x = Math.max(0, Math.floor(r.left)), y = Math.max(0, Math.floor(r.top)), b = Math.min(Math.ceil(r.bottom), Math.floor(h.bottom));
  return {x, y, width: Math.ceil(r.right) - x, height: b - y}; }"""


def _blueish(c):
    h, s, l = _hue_sat(c)
    return 170 <= h <= 260 and s >= .30 and l > .06            # 同 test_ink_no_blue 的门槛（青也算蓝）


def test_ink_header_logo_has_no_blue_or_cyan(env):
    """墨白：剪刀的刀面、刀身（滤镜里的 feFlood）、描边、轴钉都没有蓝 / 青，刀面是骨白（暖、低饱和、很亮）；格温下是蓝（同一份 SVG）。"""
    P = open_logo(env, 1440, 900, "ink")
    try:
        cols = P.js(LOGO_COLORS, "header .lgn-mark")
        assert len(cols) >= 12, cols
        bad = [c for c in cols if _blueish(c[2])]
        assert not bad, bad
        face = next(c[2] for c in cols if c[0].split()[0] == "lf" and c[1] == "fill")
        h, s, l = _hue_sat(face)
        assert l > .8 and s < .5 and not (170 <= h <= 260), face
        # 截图兜底：剪刀的盒子里没有一个像素是蓝 / 青（滤镜、描边、抗锯齿都算）。只取剪刀（.lgn-mark）的像素：
        # 字标的字形先画成透明（字标的颜色上面已按计算样式查过）。字形边缘的颜色由系统字体渲染决定，不归 logo 管：
        # 开 RGB 次像素抗锯齿的机器（如 Ubuntu runner）上白字边会出蓝 / 橙色边，那不是 logo 的颜色
        from PIL import Image
        P.p.add_style_tag(content=HIDE_WORDMARK)
        P.p.wait_for_timeout(100)
        box = P.js(MARK_CLIP)
        im = Image.open(io.BytesIO(P.p.screenshot(clip=box))).convert("RGB")
        px = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        blue_px = [c for c in set(px) if _blueish(c) and _hue_sat(c)[1] >= .45 and max(c) > 60]
        assert not blue_px, blue_px[:10]
    finally:
        P.close()
    P = open_logo(env, 1440, 900, "")
    try:
        assert any(_blueish(c[2]) for c in P.js(LOGO_COLORS, "header .lgn-mark")), "格温下 logo 应是格温的淡蓝"
    finally:
        P.close()


def test_blue_white_logo_has_its_own_colours(env):
    """蓝白：剪刀用深蓝岛上自己的一套（刀面 = 岛上的白 --bar-text，刀身 = 岛上的柔蓝 --bar-gwen），和格温的不一样。"""
    def body_face(theme):
        P = open_logo(env, 1440, 900, theme)
        try:
            cols = P.js(LOGO_COLORS, "header .lgn-mark")
            tok = P.js("() => { const cs = getComputedStyle(document.documentElement); return [cs.getPropertyValue('--bar-text').trim(), cs.getPropertyValue('--bar-gwen').trim()]; }")
        finally:
            P.close()
        body = next(c[2] for c in cols if c[0].split()[0] == "lb")
        face = next(c[2] for c in cols if c[0].split()[0] == "lf" and c[1] == "fill")
        return body, face, tok
    hexrgb = lambda h: [int(h[i:i + 2], 16) for i in (1, 3, 5)]
    nb, nf, _ = body_face("")
    bb, bf, tok = body_face("blue-white")
    assert bf == hexrgb(tok[0]) and bb == hexrgb(tok[1]), (bf, bb, tok)
    assert bb != nb and bf != nf, (bb, nb, bf, nf)


NAVY_COLORS = """() => {
  const rgb = s => (s.match(/[\\d.]+/g) || []).slice(0, 3).map(Number);
  const tok = n => { const e = document.createElement('i'); e.style.color = 'var(' + n + ')'; document.body.append(e); const c = rgb(getComputedStyle(e).color); e.remove(); return c; };
  return {gwen: tok('--gwen'), gwenHi: tok('--gwen-hi'), gwenLo: tok('--gwen-lo'), bgDeep: tok('--bg-deep'),
          ink: rgb(getComputedStyle(document.querySelector('header .hdr-ink')).backgroundColor), theme: document.documentElement.dataset.theme || ''};
}"""


def test_navy_logo_uses_theme_pale_blue_not_neon_cyan(env):
    """PR 159 复比（ui-critic landing-pr1b-sxs）：格温深蓝下剪刀的高饱和青 + 亮描边读成霓虹 / 外挂图标（4/5），
    2x 下比「配乐」页签下划线的淡蓝亮一大截。现在：刀面 = 页签下划线同一个淡蓝（--gwen-hi），外轮廓（滤镜刀身）= --gwen，
    比刀面暗、饱和不高于 SVG 原样的青；描边 / 外圈 = --bg-deep，轴钉 = --gwen-lo。剪刀里不再有青（色相 170–200°、饱和 ≥ .5）。"""
    P = open_logo(env, 1440, 900, "")
    try:
        t = P.js(NAVY_COLORS)
        cols = P.js(LOGO_COLORS, "header .lgn-mark")
    finally:
        P.close()
    assert t["theme"] == "" and t["ink"] == t["gwenHi"], t           # 页签下划线就是 --gwen-hi
    get = lambda cls, prop: [c[2] for c in cols if c[0].split()[0] == cls and c[1] == prop]
    assert get("lf", "fill") and all(c == t["gwenHi"] for c in get("lf", "fill")), (cols, t)
    assert get("lfs", "stroke") and all(c == t["gwenHi"] for c in get("lfs", "stroke")), (cols, t)
    assert get("lb", "flood-color") == [t["gwen"]] and get("lr", "flood-color") == [t["bgDeep"]], (cols, t)
    assert all(c[2] == t["bgDeep"] for c in cols if "lk" in c[0].split() and c[1] == "stroke"), cols
    assert get("lp", "fill") == [t["gwenLo"]] and get("lh", "fill") == [t["gwenHi"]], (cols, t)
    body, face = get("lb", "flood-color")[0], get("lf", "fill")[0]
    assert _lum(body) < _lum(face) and _lum(body) < _lum((63, 216, 232)), (body, face)   # 外轮廓比刀面暗，也比原来的青 #3FD8E8 暗
    import colorsys
    chroma = lambda c: colorsys.rgb_to_hsv(*(v / 255 for v in c))[1]
    assert chroma(body) < chroma((63, 216, 232)), body               # 外轮廓也没原来的青那么艳（HSV 饱和）
    cyan = [c for c in cols if 170 <= _hue_sat(c[2])[0] <= 200 and _hue_sat(c[2])[1] >= .5]
    assert not cyan, cyan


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
        assert max(g[k]["r"] for k in ("mark", "lgn", "h1")) <= g["tabs"]["l"], g
        assert not P.errs, P.errs
        if theme == "ink":
            bad = [c for c in P.js(LOGO_COLORS, "header .lgn-mark") if _blueish(c[2])]
            assert not bad, bad
    finally:
        P.close()
