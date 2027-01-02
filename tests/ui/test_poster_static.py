"""round9 PR-7：海报外观（静态）——LANDING-PLAN §1.3 / §3.2 / §5.1 / §7 PR-7；定稿 ui-alive/round12-final/poster-final，剪刀 shears-r35-adapt/final。

- 版面：真实数据（四组 15 个场景）× 5 个尺寸 × 中 / 英 / 日 × 三套主题：一个字都不省略、不裁切；舞台各段（眉标、大字、下一站、歌名行、播放键、
  换一首、下一首、音量、两枚图标钮、波形）两两不相交；卡片不重叠、不出下半屏、在页脚花边上面；不出横向 / 竖向滚动（同 PR-5 的 AUDIT）；
- 卡片名在 5 个尺寸都不截断（中 / 英 / 日）；
- 大剪刀：默认 r35（NAV_SHEARS 那一行），把那一行换成 r33 后备照样画出来；位置按定稿 NOTES（支点在色块斜边上）；宽 < 800 不画；
  剪刀和右栏歌名「夜航灯」的字形像素至少隔开 NOTES 量到的距离（1440：r35 65.5px / r33 69.6px；别的尺寸按剪刀的缩放比例；别的歌名 ≥ 85%），和场景大字也不相碰；
- 墨白：舞台上（含剪刀、波形画布）没有蓝 / 青——计算样式（test_ink_no_blue 的 PROBE）+ 截图像素两层都查；
- 色块上的字按色块像素取样算对比度（眉标 / 下一站 ≥ 4.5，场景大字 ≥ 3）；
- 键盘 / 读屏顺序：眉标 → 暂停 → 换一首 → 播放列表 → 音量 → 波形 → 卡片，和画面上从上到下、从左到右一致；正在放的那块有「暂停 / 继续」（经典功能对照表 C5）；
- fitTitle：放不下先缩（最小 72 / 720 档 48），再换两行（行数提交前量好，两行也不压「下一站」），单个长词才省略；720 上要缩到 48–72 之间的名字（en / ja）仍是一行；
- 波形 auto = 竖条（pbars），手动选过的画法照常；放歌时播放头左右 8px 内没有竖条像素（5 个尺寸 × 三套主题）；音量小字「音量」；
- 换回丝绸 / 经典：色块、剪刀都拿掉，丝绸 / 经典的像素由 test_silk_static / test_stage_skeleton 守。
- PR-7 评审修复（ui-critic/reviews/landing-pr7-sxs.md）：右栏歌名上方的眉标「01 / 03 · 歌单「…」」回来（1440 对齐定稿）；960 剪刀到场景大字 ≥ NOTES 那条线；
  舞台的字都在顶栏花边下面；信息行只在「 · 」处折行；720 有下一首、音量滑条、带字的状态芯片；正在放那块的硬投影不压邻块（蓝白不再是深灰）。
- PR-7b 评审修复（ui-critic/reviews/landing-pr7b-sxs.md）：蓝白正在放那块不错位（对齐的外发光，四周对称）；720 不画剪刀；720 的布块名字 / 圆钮 / 空心圈 /「＋」
  之间不相碰、组线读得出来；720 顶栏左右安全边距 ≥ 24（光环不被切、最右芯片不贴边）。
- PR-7c 评审修复（ui-critic/reviews/landing-pr7c-sxs.md）：音量控件（喇叭 / 填充 / 圆点）三套主题 × 5 个尺寸 × 三种语言对身后舞台像素 ≥ 3:1、不透明、
  不是禁用 / 静音的样子（蓝白填充改 --gwen-hi；静音在海报里也真的变灰）；海报 < 1100（960 / 720）音量滑轨常显一行，键盘 / 读屏 / 鼠标都能用。
- PR-8a 静态修复（ui-critic/reviews/landing-pr7d-sxs.md 1、2）：卡片名逐字字框到右上折角 ≥ 4px、到圆钮 / 关掉的空心圈 ≥ 4px（5 个尺寸 × 五种语言 × 三套主题）；
  场景大字字形像素到眉标（「客户端」组标签 +「正在播放」）≥ 8px（同一矩阵 × 大厅 / BP 载入 / 远古龙）。
- PR-8b（ui-critic/reviews/landing-pr8a-sxs.md 1、2）：卡片名到折角 / 圆钮 4 → 8px（空心圈仍 ≥ 4px）；1440 / 1920 卡片名字框顶到块顶布边 ≥ 4px（1440 zh 卡名上移的回归）。
- PR-8d（评审 pr8c）：场景大字字形像素到眉标 8 → 1440 ≥ 16px、其余按舞台高等比（960 10.4 / 1280 13.7 / 1920 20.1；720 仍 8），大字到「下一站」字形 ≥ 10px。
每个量法都带一次「故意弄坏」的反例（剪刀挪进歌名、主题换回深蓝、大字盒放宽），证明它量得出来。"""
import io
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_silk_sizes_states as SZ  # noqa: E402
import test_silk_static as SS  # noqa: E402
import test_stage_skeleton as SK  # noqa: E402
from ui_wait import wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SIZES = [(720, 450), (960, 680), (1280, 800), (1440, 900), (1920, 1080)]
THEMES = ("navy", "ink", "blue-white")
NOTES_CLEAR = {"r35": 65.5, "r33": 69.6}        # 定稿 NOTES：1440 下剪刀到「夜航灯」字形像素的距离
POSE_U = {"r35": 6.1, "r33": 5.9}

env = SS.env
real = SS.real
_close_left_pages = SZ._close_left_pages


def _theme(S, th):
    S.js("(t) => { if (t === 'navy') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t; STAGE.commit(); }", th)


def _frame(S):
    S.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def _shears_ready(S):
    S.P.p.wait_for_function("() => { const g = document.querySelector('#stage > .ps-shears g[transform]'); return !!g; }")


# 海报里 #st-ctl / .st-pbs 是 display:contents（DOM 顺序不变，各自摆位置），PR-5 的 AUDIT 量不到里面的控件：再把它们逐个当一段量
POSTER_SEGS = r"""(ink) => {
  const R = e => e.getBoundingClientRect(), vis = e => e && !e.closest('[hidden]') && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden'
    && getComputedStyle(e).display !== 'none' && R(e).width > 0;
  const glyph = e => { const rg = document.createRange(); rg.selectNodeContents(e); const r = rg.getBoundingClientRect(); return r; };
  const segs = [['eb', '#st-eb'], ['ns', '#st-ns'], ['song', '#st-song'], ['msg', '#st-msg'], ['pp', '#st-pp'], ['sw', '#st-sw'], ['nx', '#st-nx'],
                ['vol', '#st-ctl .ms-vol'], ['ql', '#st-ql'], ['gl', '#st-gl'], ['wave', '#st-wave']]
    .map(([k, s]) => [k, document.querySelector(s)]).filter(([k, e]) => vis(e) && (k !== 'ns' || e.textContent.trim())).map(([k, e]) => [k, R(e)]);
  // 场景大字的行高是 .92em（定稿），Range 的字框按字体的上下伸量算、比行盒高：这一段用截图量到的墨迹框（ink = [l, t, r, b]）
  const nm = document.querySelector('#st-name'); if (nm.textContent.trim()) { const g = glyph(nm); segs.push(['name', ink ? {left: ink[0], top: ink[1], right: ink[2], bottom: ink[3]} : g]); }
  const hit = (a, b) => a.left < b.right - .5 && b.left < a.right - .5 && a.top < b.bottom - .5 && b.top < a.bottom - .5;
  const bad = [];
  for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++) if (hit(segs[i][1], segs[j][1])) bad.push('相交 ' + segs[i][0] + ' / ' + segs[j][0]);
  const st = R(document.querySelector('#stage'));
  for (const [k, r] of segs) if (r.left < st.left - .5 || r.right > st.right + .5 || r.top < st.top - .5 || r.bottom > st.bottom + .5) bad.push('出舞台 ' + k);
  const name = R(nm), song = R(document.querySelector('#st-song'));
  if (name.right > song.left + .5) bad.push('大字盒伸进右栏 ' + [name.right, song.left]);
  return {bad, keys: segs.map(s => s[0])};
}"""


def _ink_box(S, sel):
    """sel 的字画在屏幕上的墨迹框（字色设成透明前后两张截图的差）。"""
    import numpy as np
    m = _mask(S, f"() => {{ document.querySelector('{sel}').style.color = 'transparent'; }}", f"() => {{ document.querySelector('{sel}').style.color = ''; }}")
    ys, xs = np.nonzero(m)
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_layout_no_truncation_real_data(env, real, w, h, lang):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    out = []
    for sc in ("lobby", "champ_select", "elder_dragon"):
        if sc != "lobby":
            SZ._goto(S, sc)
        for th in THEMES:
            _theme(S, th)
            out += [(sc, th, b) for b in S.js(SZ.AUDIT)]
            r = S.js(POSTER_SEGS, _ink_box(S, "#st-name"))
            out += [(sc, th, b) for b in r["bad"]]
            want = {"eb", "name", "song", "pp", "sw", "vol", "ql", "wave"} | ({"nx"} if len(SK.SONGS[sc]) > 1 else set())   # 720 也有下一首（评审修复）
            assert want <= set(r["keys"]), (sc, th, r["keys"])          # 量的那几段真的都在
            lay = S.js(SS.LAYOUT)
            assert lay["cards"] == 15 and not lay["over"], lay
    assert not out, out[:12]
    assert S.P.errs == []
    S.close()


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_card_names_never_truncate(env, real, w, h, lang):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    for th in ("navy", "ink"):
        _theme(S, th)
        r = S.js(SS.NAME_FIT, lang)
        assert len(r) == 15, r
        for x in r:
            assert x["t"] == x["want"], x
            # 布块按名字的 max-content 定宽：盒宽是排版单位（1/64px）取整后的，Range 量到的字宽是浮点，差不到 1/32px（PR-4 的 .01 是给有余量的丝绸卡片定的）
            # scrollWidth / clientWidth 各自取整（一个四舍五入、一个往下），差 1 不是溢出；真不真溢出看后面那条浮点的
            assert x["sw"] <= x["cw"] + 1 and x["tw"] <= x["room"] + 1 / 32, (th, x)
            assert x["wrap"] == "nowrap" and x["lines"] == 1 and x["inCard"], (th, x)
    assert S.P.errs == []
    S.close()


# ---------------- 大剪刀 ----------------
def _stage_with_shears(env, ver, **kw):
    """许可开关 = shears.js 里 NAV_SHEARS 那一行。r33：把那一行换成注释里写好的后备（只改这一行），其余原样。"""
    if ver == "r35":
        return SK.Stage(env, look="poster", **kw)
    src = open(os.path.join(SK.UI, "shears.js"), encoding="utf-8").read()
    a = "const NAV_SHEARS = 'assets/shears/gwen-scissors-r35.svg';"
    assert src.count(a) == 1 and "//   const NAV_SHEARS = 'assets/shears/hallowed-shears-r33.svg';" in src
    body = src.replace(a, "const NAV_SHEARS = 'assets/shears/hallowed-shears-r33.svg';")
    orig = E.Page.__init__

    def init(self, browser, port, hof, **k):
        ctx_new = browser.new_context

        def nc(**kk):
            c = ctx_new(**kk)
            c.route("**/shears.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body=body))
            return c
        browser.new_context = nc
        try:
            orig(self, browser, port, hof, **k)
        finally:
            del browser.new_context
    E.Page.__init__ = init
    try:
        return SK.Stage(env, look="poster", **kw)
    finally:
        E.Page.__init__ = orig


SHEARS_INFO = r"""() => { const s = document.querySelector('#stage > .ps-shears'); if (!s) return null;
  const g = s.querySelector(':scope > g'), m = /translate\(([-\d.]+) ([-\d.]+)\) rotate\(([-\d.]+)\) scale\(([-\d.]+)\)/.exec(g.getAttribute('transform') || '');
  const sl = document.querySelector('#stage > .ps-slab').getBoundingClientRect(), st = document.querySelector('#stage').getBoundingClientRect();
  const rots = [...s.querySelectorAll('.rot')].map(n => n.getAttribute('transform'));
  const ids = [...s.querySelectorAll('[id]')].map(n => n.id), refs = [...s.innerHTML.matchAll(/url\(#([\w-]+)\)/g)].map(m => m[1]);
  return {ver: s.dataset.ver, disp: getComputedStyle(s).display, aria: s.getAttribute('aria-hidden'), tr: m && m.slice(1).map(Number), rots, nrot: rots.length,
          slab: [sl.left - st.left, sl.top - st.top, sl.width, sl.height], posterIds: ids.filter(i => /poster/.test(i)),
          missing: [...new Set(refs)].filter(i => !document.getElementById(i)), varAttr: /var\(/.test([...s.querySelectorAll('*')].map(n => [...n.attributes].map(a => a.value).join(' ')).join(' ')),
          shp: s.querySelectorAll('[class*="shp-"]').length};
}"""


def _mask(S, hide, show):
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot())).convert("RGB"), dtype=np.int16)
    S.js(hide)
    b = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot())).convert("RGB"), dtype=np.int16)
    S.js(show)
    return np.abs(a - b).max(axis=2) > 24


def _clearance(S):
    """剪刀像素到右栏歌名 / 场景大字字形像素的最近距离（截图：藏 / 不藏各一张，差出来的像素就是它）。"""
    from scipy import ndimage
    sh = _mask(S, "() => { document.querySelector('.ps-shears').style.visibility = 'hidden'; }", "() => { document.querySelector('.ps-shears').style.visibility = ''; }")
    tt = _mask(S, "() => { document.querySelector('#st-title').style.color = 'transparent'; }", "() => { document.querySelector('#st-title').style.color = ''; }")
    nm = _mask(S, "() => { document.querySelector('#st-name').style.color = 'transparent'; }", "() => { document.querySelector('#st-name').style.color = ''; }")
    assert sh.sum() > 3000 and tt.sum() > 200 and nm.sum() > 2000, (sh.sum(), tt.sum(), nm.sum())   # 三样都真的画出来了
    d = ndimage.distance_transform_edt(~sh)
    return float(d[tt].min()), float(d[nm].min()), int(sh.sum())


@pytest.mark.parametrize("ver", ["r35", "r33"])
def test_scissors_licence_switch_and_pose(env, real, ver):
    S = _stage_with_shears(env, ver, w=1440, h=900, motion="off", lang="zh")
    _shears_ready(S)
    r = S.js(SHEARS_INFO)
    assert r and r["ver"] == ver and r["aria"] == "true" and r["disp"] != "none", r
    assert r["nrot"] >= 2 and all(re.match(r"rotate\(-?[\d.]+\)", t) for t in r["rots"]), r          # 每片刃（含投影那份轮廓）各按 data-k 张开
    assert len({t.split(")")[0] for t in r["rots"]}) >= 2, r                                         # 两片刃转的方向不一样（真的张开了）
    assert r["posterIds"] == [] and r["missing"] == [] and not r["varAttr"] and r["shp"] > 10, r   # id 去掉（页面上只有一份）、引用的遮罩都在、属性里没有 var()
    # 位置 = 定稿 NOTES：支点在色块斜边上（视框 900×364，斜边 (900,0)→(828,352)），r35 y=187 / x=边−45、转「斜边角 − .2 × 34°」；r33 y=104 / x=边−41、转斜边角
    x, y, rot, sc = r["tr"]
    sx, sy, sw, sh = r["slab"]
    py, dx, bis = {"r35": (187, -45, .2), "r33": (104, -41, 0)}[ver]
    k = sh / 364
    ex = sx + (900 + (828 - 900) * py / 352) * sw / 900
    import math
    edge = math.degrees(math.atan2(72 * sw / 900, 352 * sh / 364))
    assert abs(x - (ex + dx * k)) <= .05 and abs(y - (sy + py * sh / 364)) <= .05, (r, ex, k)
    assert abs(rot - (edge - bis * 34)) <= .02 and abs(sc - POSE_U[ver] * k) <= .001, (r, edge)
    assert abs(sh - 364) <= 1                                           # 1440 稿：色块高 364
    title, name, px = _clearance(S)
    assert title >= NOTES_CLEAR[ver], (ver, title)
    assert name >= 8, (ver, name)
    # 反例：剪刀往右挪 80px，同一个量法要量出离歌名不够远
    S.js("() => { const g = document.querySelector('.ps-shears > g'); g.setAttribute('transform', g.getAttribute('transform').replace(/translate\\(([-\\d.]+)/, (m, v) => 'translate(' + (+v + 80))); }")
    assert _clearance(S)[0] < NOTES_CLEAR[ver]
    assert S.P.errs == []
    S.close()


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("ver", ["r35", "r33"])
def test_scissors_clear_of_titles_every_size(env, real, w, h, ver):
    """每个尺寸：剪刀到歌名 ≥ NOTES 的距离 × 剪刀相对 1440 的缩放；到场景大字（英文长名）≥ 8px；宽 < 800 整个不画。"""
    S = _stage_with_shears(env, ver, w=w, h=h, motion="off", lang="en")
    S.P.p.wait_for_function("() => window.SHEARS && document.querySelector('#stage > .ps-slab')")
    S.js("() => SHEARS.then(() => 0)")
    if w < 800:
        wait_until(S.P.p, lambda: S.js("() => !!document.querySelector('#stage > .ps-shears')"))
        assert S.js("() => getComputedStyle(document.querySelector('#stage > .ps-shears')).display") == "none"
        S.close()
        return
    _shears_ready(S)
    for sc in ("lobby", "champ_select"):
        if sc != "lobby":
            SZ._goto(S, sc)
        _frame(S)
        r = S.js(SHEARS_INFO)
        s = r["tr"][3] / POSE_U[ver]
        title, name, _ = _clearance(S)
        # NOTES 量的是「夜航灯」（大厅那首）：它照 NOTES 的数；别的歌名左上角的字形不一样（拉丁大写 D 的左上是直角，比「夜」的点更靠近上指环），
        # 留 NOTES 的 85% 以上（1280 r33「Draft Ink」实测 59.2 / 60.7）
        assert title >= NOTES_CLEAR[ver] * s * (1 if sc == "lobby" else .85), (sc, ver, title, s)
        assert name >= 8, (sc, ver, name)
    assert S.P.errs == []
    S.close()


# ---------------- 墨白：没有蓝 / 青 ----------------

def _blue_pixels(S):
    import numpy as np
    from PIL import Image
    r = S.js("() => { const b = document.querySelector('#lkr').getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; }")
    im = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot(clip={"x": r[0], "y": r[1], "width": r[2], "height": r[3]}))).convert("RGB"), dtype=np.int16)
    R, G, B = im[..., 0], im[..., 1], im[..., 2]
    light = (im.max(axis=2) + im.min(axis=2)) / 2 / 255
    # 和 PROBE 同一条线：亮度 ≤ .06 的近黑（投影压在墨黑底上）不算颜色
    return int(((B > R + 12) & (B > G + 8) & (light > .06)).sum())


@pytest.mark.parametrize("w,h", [(1440, 900), (960, 680), (720, 450)])
def test_ink_no_blue(env, real, w, h):
    import test_ink_no_blue as INK
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang="zh")
    if w >= 800:
        _shears_ready(S)
    S.js("() => THEME.apply('ink', {instant: true})")
    S.P.p.wait_for_function("() => document.documentElement.dataset.theme === 'ink'")
    S.P.p.wait_for_timeout(250)
    hits = S.js(INK.PROBE)
    assert hits == [], INK._fmt(hits)
    assert _blue_pixels(S) == 0
    # 反例：同一页换回深蓝，像素层量得出蓝
    S.js("() => THEME.apply('navy', {instant: true})")
    S.P.p.wait_for_timeout(250)
    assert _blue_pixels(S) > 1000
    assert S.P.errs == []
    S.close()


NOW_SHADOW = """() => { const c = document.querySelector('#lgroups .lg-card[data-state=playing]');
  return {tok: getComputedStyle(document.documentElement).getPropertyValue('--sh-hard-sm').trim(), filter: getComputedStyle(c).filter}; }"""


def _shadow_rgba(v):
    m = re.search(r"rgba?\(([^)]+)\)", v)
    assert m, v
    return [float(x) for x in re.split(r"[ ,/]+", m.group(1).strip()) if x]


def test_ink_now_card_shadow_is_token(env, real):
    """PM 裁定：墨白给 --sh-hard-sm 一个正式的主题值（暖墨黑），不再在 .lg-card[data-state=playing] 上内联改投影色。
    计算样式：墨白的 --sh-hard-sm 颜色不带蓝（B 不高于 R，色相不在 170°–260°），正在放那块的 filter 就是这个值；
    源码：海报 CSS 里没有任何主题专属的 drop-shadow 改写。反例：深蓝 / 蓝白的值照旧是蓝黑（B > R）。"""
    import colorsys
    css = open(os.path.join(SK.UI, "index.html"), encoding="utf-8").read()
    assert re.findall(r'html\[data-look="poster"\]\[data-theme="ink"\][^{]*\{[^}]*drop-shadow', css) == []
    a = css.index("/* ===== round9 PR-7：海报外观")
    blk = re.sub(r"/\*.*?\*/", "", css[a:css.index("/* N-4：", a)], flags=re.S)
    assert re.findall(r"drop-shadow\((?!var\(--sh-hard-sm\))", blk.split("data-state=playing]{", 1)[1].split("}", 1)[0]) == []
    S = SK.Stage(env, look="poster", w=1440, h=900, motion="off", lang="zh")
    S.polls(2)
    got = {}
    for th in THEMES:
        _theme(S, th)
        _frame(S)
        got[th] = S.js(NOW_SHADOW)
    r, g, b, al = _shadow_rgba(got["ink"]["tok"])
    h = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)[0] * 360
    assert b <= r and not (170 <= h <= 260), got["ink"]
    assert 0.5 <= al <= 0.6, got["ink"]                                  # 同原来的 55% 浓度
    assert _shadow_rgba(got["ink"]["filter"])[:3] == [r, g, b], got["ink"]
    for th in ("navy", "blue-white"):
        rr, _, bb, _ = _shadow_rgba(got[th]["filter"])
        assert bb > rr, got[th]                                          # 反例：量得出蓝黑
    assert S.P.errs == []
    S.close()


# ---------------- 色块上的字：按色块像素取样算对比度 ----------------
CONTRAST_BOXES = r"""() => { const out = {};
  const box = (k, e) => { const rg = document.createRange(); rg.selectNodeContents(e); const rs = [...rg.getClientRects()].filter(r => r.width > 1);
    out[k] = {rects: rs.map(r => [r.left, r.top, r.width, r.height]), color: getComputedStyle(e).color}; };
  box('kk', document.querySelector('#st-eb .st-kk')); box('ord', document.querySelector('#st-eb .st-ord'));
  box('nsk', document.querySelector('#st-ns .st-nsk')); box('nsv', document.querySelector('#st-ns .st-nsv')); box('nsw', document.querySelector('#st-ns .st-nsw'));
  box('name', document.querySelector('#st-name'));
  return out; }"""


def _lum(c):
    c = [v / 255 for v in c[:3]]
    c = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def _slab_contrast(S):
    """把色块上的字藏掉截一张：每个字框里的色块像素（逐个）对字色（计算样式，按色块像素合成 alpha）的对比度，取最小值。"""
    import numpy as np
    from PIL import Image
    bx = S.js(CONTRAST_BOXES)
    S.js("() => { for (const s of ['#st-eb', '#st-ns', '#st-name']) document.querySelector(s).style.visibility = 'hidden'; }")
    im = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot())).convert("RGB"), dtype=np.float64)
    S.js("() => { for (const s of ['#st-eb', '#st-ns', '#st-name']) document.querySelector(s).style.visibility = ''; }")
    out = {}
    for k, v in bx.items():
        m = re.findall(r"[\d.]+", v["color"])
        fg, a = [float(x) for x in m[:3]], float(m[3]) if len(m) > 3 else 1.0
        worst = 99.0
        for x, y, w, h in v["rects"]:
            px = im[int(y):int(y + h), int(x):int(x + w)].reshape(-1, 3)
            if not len(px):
                continue
            for bg in px[:: max(1, len(px) // 4000)]:
                f = [fg[i] * a + bg[i] * (1 - a) for i in range(3)]
                l1, l2 = _lum(f), _lum(bg)
                worst = min(worst, (max(l1, l2) + .05) / (min(l1, l2) + .05))
        out[k] = round(worst, 2)
    return out


@pytest.mark.parametrize("w,h", [(1440, 900), (1280, 800), (960, 680), (720, 450)])
@pytest.mark.parametrize("theme", ["navy", "ink", "blue-white"])   # 蓝白的色块是暂定值（PR-9），这里先守住对比度
def test_text_on_slab_contrast(env, real, w, h, theme):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang="zh")
    _theme(S, theme)
    if w >= 800:
        _shears_ready(S)
        S.js("() => { document.querySelector('.ps-shears').style.visibility = 'hidden'; }")   # 剪刀只压在色块斜边上，不在字框里；藏掉免得取样落到投影上
    _frame(S)
    c = _slab_contrast(S)
    for k in ("kk", "ord", "nsk", "nsv", "nsw"):
        assert c[k] >= 4.5, (theme, k, c)
    assert c["name"] >= 3, (theme, c)
    S.close()


# ---------------- 键盘 / 读屏顺序 ----------------
ORDER = """() => [...document.querySelectorAll('#lkr button, #lkr [tabindex="0"]')].filter(x => !x.closest('[hidden]') && x.getClientRects().length)
  .map(x => { const r = x.getBoundingClientRect(); return {k: x.id || x.className.split(' ')[0] + ':' + x.closest('.lg-card')?.dataset.scene, x: r.left, y: r.top, b: r.bottom,
                                                      label: x.getAttribute('aria-label') || x.textContent.trim()}; })"""


@pytest.mark.parametrize("w,h", [(1440, 900), (960, 680), (720, 450)])
def test_keyboard_and_reader_order(env, real, w, h):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang="zh")
    S.polls(2)
    o = S.js(ORDER)
    ks = [x["k"] for x in o]
    assert ks[:7] == ["st-eb", "st-pp", "st-sw", "st-ql", "ms-mute:undefined", "ms-vtr:undefined", "st-wave"], ks
    cards = ks[7:]
    # 正在放的那块：名字 + 暂停钮（海报的 C5）；其余卡：名字 + 试听；按组、组内按列（两行一列往右排 = DOM 顺序）
    assert cards[:2] == ["lg-name:lobby", "lg-act:lobby"], cards
    lob = next(x for x in o if x["k"] == "lg-act:lobby")
    assert lob["label"] == "暂停 · 大厅", lob
    # 画面顺序：舞台的七个都在卡片上面；每组内卡片按 DOM 顺序先上后下、再往右
    top_cards = min(x["y"] for x in o[7:])
    assert all(x["b"] <= top_cards for x in o[:7]), o[:7]
    groups = S.js("() => [...document.querySelectorAll('.lg-grp')].map(g => [...g.querySelectorAll('.lg-card')].map(c => { const r = c.getBoundingClientRect(); return [r.left, r.top]; }))")
    for g in groups:
        for (x0, y0), (x1, y1) in zip(g, g[1:]):
            assert (x1 > x0 + 1) or (abs(x1 - x0) <= 1 and y1 > y0), g
    xs = [g[0][0] for g in groups]
    assert xs == sorted(xs), xs
    # 真 Tab 一遍
    S.js("() => document.querySelector('#st-eb').focus()")
    seen = [S.js("() => document.activeElement.id || document.activeElement.className.split(' ')[0] + ':' + document.activeElement.closest('.lg-card')?.dataset.scene")]
    for _ in range(len(ks) - 1):
        S.P.p.keyboard.press("Tab")
        seen.append(S.js("() => document.activeElement.id || document.activeElement.className.split(' ')[0] + ':' + document.activeElement.closest('.lg-card')?.dataset.scene"))
    assert seen == ks
    S.close()


def test_now_card_pause_resume(env, real):
    """经典功能对照表 C5：海报正在放的那块上有暂停钮（丝绸没有）；按下 = 暂停，再按 = 继续；读屏名字跟着变。"""
    S = SK.Stage(env, look="poster", w=1440, h=900, motion="off", lang="zh")
    S.polls(2)
    act = "#lg-lobby .lg-act"
    assert S.js("(s) => { const a = document.querySelector(s); return [a.hidden, a.getAttribute('aria-label')]; }", act) == [False, "暂停 · 大厅"]
    S.P.p.click(act)
    wait_until(S.P.p, lambda: any(c[0] == "pause" for c in S.P.calls))
    S.polls(2)
    assert S.js("(s) => document.querySelector(s).getAttribute('aria-label')", act) == "继续 · 大厅"
    S.P.p.click(act)
    wait_until(S.P.p, lambda: any(c[0] == "resume" for c in S.P.calls))
    S.polls(2)
    assert S.js("(s) => document.querySelector(s).getAttribute('aria-label')", act) == "暂停 · 大厅"
    assert not any(c[0] == "test" for c in S.P.calls)                  # 不是「试听这个场景」
    S.js("() => LOOK.apply('silk', {instant: true})")
    assert S.js("(s) => document.querySelector(s).hidden", act) is True  # 丝绸照旧：正在放的那张没有按钮
    S.close()


# ---------------- fitTitle ----------------
FIT = """([s, name]) => { (SCENE_NAMES[document.documentElement.lang] || SCENE_NAMES.en)[s] = name; MUSIC._S.playing = s; STAGE.commit();
  const n = document.querySelector('#st-name'), rg = document.createRange(); rg.selectNodeContents(n);
  const tops = new Set([...rg.getClientRects()].filter(r => r.width > .5).map(r => Math.round(r.top)));
  const nb = n.getBoundingClientRect(), ns = document.querySelector('#st-ns').getBoundingClientRect(), g = rg.getBoundingClientRect();
  return {fs: parseFloat(getComputedStyle(n).fontSize), base: parseFloat(getComputedStyle(document.querySelector('.st-fit')).fontSize), lines: tops.size,
          two: n.classList.contains('st-2l'), clip: n.classList.contains('st-clip'), title: n.title, w: nb.width, sw: n.scrollWidth, cw: n.clientWidth,
          gr: g.right, gb: nb.bottom, nbr: nb.right, nsTop: ns.top, fit: document.querySelector('.st-fit').textContent}; }"""


@pytest.mark.parametrize("w,h,minpx", [(1440, 900, 72), (960, 680, 72), (720, 450, 48)])
def test_fit_title_shrink_then_two_lines(env, real, w, h, minpx):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang="en")
    S.polls(2)
    S.js("() => { window.__flowHold = true; }")
    o = {}
    for k, s, name in [("short", "lobby", "Ace"), ("mid", "matchmaking", "Queue Up"), ("long", "champ_select", "Champion Select Extended Mix"),
                       ("word", "dragon", "X" * 60)]:
        o[k] = S.js(FIT, [s, name])
    base = o["short"]["base"]
    assert o["short"]["fs"] == base and not o["short"]["two"] and o["short"]["lines"] == 1, o["short"]
    assert len({round(x["w"]) for x in o.values()}) == 1, o                       # 盒子宽不跳
    m = o["mid"]
    assert minpx <= m["fs"] <= base and m["lines"] == 1 and not m["clip"] and m["gr"] <= m["nbr"] + 1, m
    L = o["long"]
    assert L["two"] and L["lines"] == 2 and not L["clip"] and L["fs"] <= minpx and L["gr"] <= L["nbr"] + 1, L
    assert L["gb"] <= L["nsTop"], L                                               # 两行也不压「下一站」
    X = o["word"]
    assert X["clip"] and X["title"] == "X" * 60 and X["lines"] <= 2, X             # 一个词换不了行：省略，title 放全文
    assert all(x["fit"] == "" for x in o.values())
    # 反例：大字盒放宽到整个舞台，「Queue Up」就不缩了（量法跟着盒子走）
    S.js("() => { document.querySelector('#st-name').style.width = '100cqw'; }")
    S.P.p.wait_for_function("() => STAGE._ST.nameW > innerWidth * .9")
    S.js("() => STAGE.commit()")
    assert S.js(FIT, ["matchmaking", "Queue Up"])["fs"] == base
    assert S.P.errs == []
    S.close()



# 720 档的单行最小字号是 48（§3.2；≥ 840 宽才是 72）：要缩到 48–72 之间才放得下的名字，在 720 上仍是一行、不省略、不压「下一站」。
# 上面那条的「Queue Up」在 720 上缩到 72 以上就放下了，量不出 720 的最小字号到底是 48 还是 72（PM 变异：改成 72 也全绿）。
# 这里两个名字单行要 ≈ 56 / 58px（en「Baron Fight」、ja「バロン撃破」，CI 字体下各留 ≥ 8px 余量）：最小字号要是 72，就会换成两行。
@pytest.mark.parametrize("lang,name", [("en", "Baron Fight"), ("ja", "バロン撃破")])
def test_fit_title_720_single_line_below_72(env, real, lang, name):
    S = SK.Stage(env, look="poster", w=720, h=450, motion="off", lang=lang)
    S.polls(2)
    S.js("() => { window.__flowHold = true; }")
    r = S.js(FIT, ["champ_select", name])
    assert r["base"] >= 72, r                                                    # 基准字号（72）一行放不下：确实要缩
    assert 48 <= r["fs"] < 72, r                                                 # 真实字号落在 720 档的 48 和 72 之间
    assert r["lines"] == 1 and not r["two"] and not r["clip"] and r["title"] == "", r   # 一行、没省略
    assert r["sw"] <= r["cw"] + 1 and r["gr"] <= r["nbr"] + 1, r                # 字形不出大字盒
    assert r["gb"] <= r["nsTop"], r                                              # 不压「下一站」
    S.close()


# ---------------- 波形 / 音量 / 换外观 ----------------
def test_poster_bars_auto_and_manual_styles(env):
    S = SK.Stage(env, look="poster", w=1440, h=900, motion="lite")
    S.P.p.wait_for_function("() => MUSIC._SG.draws > 0")
    assert S.js("() => [MUSIC.stageStyle('poster'), MUSIC.stageStyle('silk'), MUSIC.stageStyle('')]") == ["pbars", "ribbon", "bars"]
    on = S.js("""() => { const c = document.querySelector('#st-cv'), px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0, cols = new Set(); for (let i = 3; i < px.length; i += 4) if (px[i]) { n++; cols.add(((i - 3) / 4) % c.width); } return [n / (px.length / 4), cols.size / c.width]; }""")
    assert on[0] > .05 and .3 < on[1] < .8, on                       # 竖条：有空隙（列覆盖率不到 80%），也不是只画了一点
    S.js("() => { SET.general.wave_style = 'line'; }")
    assert S.js("() => MUSIC.stageStyle('poster')") == "line"          # 手动选过的照常
    S.close()



# 播放头两侧各留 8px 空（posterBars：DOM 播放头压在空里）。按 #st-cv 现在的进度（和 DOM 播放头同一个 k）再加三个固定进度，
# 当场让海报的画法画一帧、同一个任务里读像素（中间不会被别的帧盖掉）：播放头 ±8px（× DPR）以内没有一个竖条像素，
# 两边紧挨着的地方有竖条（空不是因为整张没画）；DOM 播放头的中心和画布上的空对齐（±1.5px）。
GAP = r"""(ks) => { const cv = STAGE._ST.el.cv, d = Math.min(2, devicePixelRatio || 1), out = [];
  const ph = STAGE._ST.el.ph.getBoundingClientRect(), cb = cv.getBoundingClientRect();
  for (const k of [STAGE._ST.k, ...ks]) {
    MUSIC.stageDraw(MUSIC.waveData(), {live: true, look: 'poster', k, cv, playing: true});
    const Wd = cv.width, H = cv.height, px = cv.getContext('2d').getImageData(0, 0, Wd, H).data, nx = Math.round(k * Wd), g = 8 * d;
    const col = c => { let a = 0; for (let y = 0; y < H; y++) a = Math.max(a, px[(y * Wd + c) * 4 + 3]); return a; };
    const hit = []; for (let c = Math.max(0, Math.ceil(nx - g + .001)); c < Math.min(Wd, nx + g); c++) if (col(c) > 8) hit.push(c - nx);
    const near = (a, b) => { for (let c = Math.max(0, a); c < Math.min(Wd, b); c++) if (col(c) > 8) return true; return a >= Wd || b <= 0; };
    out.push({k, nx, g, Wd, hit, left: near(nx - g - 12 * d, nx - g), right: near(nx + g, nx + g + 12 * d),
              ph: k === STAGE._ST.k ? (ph.left + ph.width / 2 - cb.left) * d : null});
  }
  return {style: MUSIC.stageStyle('poster'), out}; }"""


@pytest.mark.parametrize("w,h", SIZES)
def test_poster_bars_clear_around_playhead(env, real, w, h):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off")
    S.polls(2)
    S.P.p.wait_for_function("() => STAGE._ST.k > 0 && !STAGE._ST.el.ph.hidden")
    for th in THEMES:
        _theme(S, th)
        r = S.js(GAP, [0.05, 0.5, 0.93])
        assert r["style"] == "pbars", r
        for o in r["out"]:
            assert o["hit"] == [], (th, o)                                     # 播放头 ±8px 以内没有竖条像素
            assert o["left"] and o["right"], (th, o)                           # 空的两边紧挨着就有竖条
            if o["ph"] is not None:
                assert abs(o["ph"] - o["nx"]) <= 1.5 * o["g"] / 8, (th, o)     # DOM 播放头就在空的正中
    assert S.P.errs == []
    S.close()


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_volume_caption_says_volume(env, lang):
    S = SK.Stage(env, look="poster", motion="off", lang=lang)
    want = {"zh": ("音量", "本地音乐音量"), "en": ("Volume", "Local music volume")}[lang]
    r = S.js(SS.VCAP, False)
    assert r["inStage"] and r["cap"] == want[0] and r["aria"] == want[1], r
    S.close()


def test_switch_away_removes_slab_and_shears(env):
    S = SK.Stage(env, look="poster", motion="off")
    _shears_ready(S)
    n = "() => [document.querySelectorAll('.ps-slab').length, document.querySelectorAll('.ps-shears').length]"
    assert S.js(n) == [1, 1]
    S.js("() => LOOK.apply('silk', {instant: true})")
    assert S.js(n) == [0, 0]
    S.js("() => LOOK.apply('poster', {instant: true})")
    S.P.p.wait_for_function("() => document.querySelectorAll('#stage > .ps-shears').length === 1")
    assert S.js(n) == [1, 1]
    S.js("() => LOOK.apply('', {instant: true})")
    assert S.js(n) == [0, 0]
    S.close()


def test_poster_css_only_under_poster_selector():
    """海报的规则都以 html[data-look="poster"] 开头（经典 / 丝绸一条都不命中）；字重只走 token；没有 transition / animation（动效在 PR-8）。"""
    css = open(os.path.join(SK.UI, "index.html"), encoding="utf-8").read()
    a = css.index("/* ===== round9 PR-7：海报外观")
    b = css.index("/* N-4：", a)
    blk = re.sub(r"/\*.*?\*/", "", css[a:b], flags=re.S)
    blk = re.sub(r"@container[^{]*\{", "", blk)
    sels = [s.strip() for s in re.findall(r"([^{}]+)\{[^{}]*\}", blk)]
    assert len(sels) > 150, len(sels)
    def parts(sel):
        out, depth, cur = [], 0, ""
        for ch in sel:
            depth += ch == "("
            depth -= ch == ")"
            if ch == "," and depth == 0:
                out.append(cur)
                cur = ""
            else:
                cur += ch
        return out + [cur]
    for s in sels:
        for part in parts(s):
            p = part.strip()
            assert p.startswith("html[") and '[data-look="poster"]' in p.split(" ")[0], part
    assert re.findall(r"font-weight:\s*(?!var\()[^;}]+", blk) == []
    assert re.findall(r"(?<![\w-])(?:transition|animation)\s*:\s*([^;}]+)", blk) == ["none!important"]   # 只有一处：把 lite 全局补的颜色过渡关掉
    assert json.dumps(sels).count("data-look=\\\"silk\\\"") == 0


# ---------------- PR-7 评审修复（ui-critic/reviews/landing-pr7-sxs.md） ----------------
STILL_1440 = {"kicker_top": 152, "title_top": 180, "left": 988}      # 定稿 round12-final/poster-final 1440：.np .k / h2 的字形墨迹上沿、歌名左缘（页面 px）


def test_song_kicker_restored_like_still(env, real):
    """评审 4/5：定稿歌名上方有一行眉标「01 / 03 · 歌单「大厅」」，曲号归歌名。眉标回到右栏歌名上方（等宽字、第几首亮青），色块眉标只留「正在播放」，
    信息行不再重复歌单；1440 下眉标 / 歌名字形的上沿对齐定稿（±2px），歌名左缘 ±4px。反例：去掉 looks.poster.kicker，眉标就不出、歌单回到信息行。"""
    S = SK.Stage(env, look="poster", w=1440, h=900, motion="off", lang="zh")
    S.polls(2)
    r = S.js("""() => { const q = s => document.querySelector(s), v = e => !!e && !e.closest('[hidden]') && getComputedStyle(e).display !== 'none';
      return {sk: q('#st-sk').textContent, ski: q('#st-sk .st-ski').textContent, skv: v(q('#st-sk')), meta: q('#st-meta').textContent,
              ord: v(q('#st-eb .st-ord')), kk: q('#st-eb .st-kk').textContent, sw: q('#st-sk').scrollWidth, cw: q('#st-sk').clientWidth,
              c1: getComputedStyle(q('#st-sk .st-ski')).color, c2: getComputedStyle(q('#st-sk')).color, ff: getComputedStyle(q('#st-sk')).fontFamily}; }""")
    assert r["skv"] and r["sk"] == "01 / 03 · 歌单「Mix lobby」" and r["ski"] == "01", r
    assert r["meta"] == "120 BPM · 游戏声照常", r                            # 歌单只在眉标里
    assert not r["ord"] and r["kk"] == "正在播放", r                         # 色块眉标不再带曲号
    assert r["sw"] <= r["cw"] and r["c1"] != r["c2"] and "monospace" in r["ff"], r
    sk, tt = _ink_box(S, "#st-sk"), _ink_box(S, "#st-title")
    assert abs(sk[1] - STILL_1440["kicker_top"]) <= 2 and abs(tt[1] - STILL_1440["title_top"]) <= 2, (sk, tt)
    assert abs(tt[0] - STILL_1440["left"]) <= 4 and sk[3] < tt[1], (sk, tt)
    # 第几首的亮色字压在舞台底色上 ≥ 4.5（14px 字），三套主题
    for th in THEMES:
        _theme(S, th)
        fg, bg = S.js("() => [getComputedStyle(document.querySelector('#st-sk .st-ski')).color, getComputedStyle(document.documentElement).getPropertyValue('--stage-bg').trim()]")
        assert _contrast(_shadow_rgba(fg)[:3], [int(bg.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)]) >= 4.5, (th, fg, bg)
    _theme(S, "navy")
    # 反例：外观不声明 kicker → 眉标藏起来、歌单回到信息行（量法真的看的是 kicker 开关）
    S.js("() => { STAGE.looks.poster.kicker = false; STAGE.commit(); }")
    r2 = S.js("() => [document.querySelector('#st-sk').hidden, document.querySelector('#st-meta').textContent]")
    assert r2[0] and r2[1].startswith("歌单「Mix lobby」"), r2
    assert S.P.errs == []
    S.close()


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_kicker_fits_and_silk_has_none(env, real, w, h, lang):
    """眉标在 5 个尺寸 × 中 / 英 / 日都一行放下、不省略；丝绸不出眉标（只有海报声明了 kicker）。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    r = S.js("() => { const e = document.querySelector('#st-sk'), rg = document.createRange(); rg.selectNodeContents(e);"
             " return [e.hidden, e.scrollWidth, e.clientWidth, new Set([...rg.getClientRects()].filter(x => x.width > .5).map(x => Math.round(x.top))).size, e.textContent]; }")
    assert not r[0] and r[1] <= r[2] + 1 and r[3] == 1 and r[4].startswith("01 / 03"), r
    S.close()
    S = SK.Stage(env, look="silk", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    assert S.js("() => document.querySelector('#st-sk').hidden") is True
    S.close()


@pytest.mark.parametrize("ver", ["r35", "r33"])
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_960_scissors_clear_of_scene_name(env, real, ver, lang):
    """评审 5/5：960 下剪刀离「Lobby」「ロビー」右端只有约 40px。剪刀到场景大字的字形像素 ≥ 1440 那条线（定稿 NOTES：r35 65.5 / r33 69.6px，不按缩放打折），
    同时到歌名仍 ≥ NOTES × 剪刀缩放（test_scissors_clear_of_titles_every_size 那条）。"""
    S = _stage_with_shears(env, ver, w=960, h=680, motion="off", lang=lang)
    _shears_ready(S)
    S.polls(2)
    _frame(S)
    title, name, _ = _clearance(S)
    s = S.js(SHEARS_INFO)["tr"][3] / POSE_U[ver]
    assert name >= NOTES_CLEAR[ver], (ver, lang, name)
    assert title >= NOTES_CLEAR[ver] * s, (ver, lang, title, s)
    S.close()


LACE = """() => { const hd = document.querySelector('header'), a = getComputedStyle(hd, '::after'), b = hd.getBoundingClientRect().bottom;
  return a.position === 'absolute' && a.content !== 'none' ? b - (parseFloat(a.bottom) || 0) : b; }"""
STAGE_TEXT = r"""() => { const out = [];
  const vis = e => !e.closest('[hidden]') && getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility !== 'hidden';
  for (const e of document.querySelectorAll('#stage *')) {
    if (!vis(e) || e.closest('svg')) continue;
    for (const n of e.childNodes) if (n.nodeType === 3 && n.textContent.trim()) {
      const rg = document.createRange(); rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) if (r.width > .5) out.push([e.id || e.className, n.textContent.trim().slice(0, 16), r.top, r.bottom]);
    } }
  return out; }"""


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_stage_text_clear_of_header_lace(env, real, w, h, lang):
    """评审 5/5（720）：「夜航灯」顶到顶栏花边。舞台里每一段字（字框，不只是盒子）都在顶栏花边（header::after 挂下来的 14px）下沿 + 2px 以下，三套主题。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    lace = S.js(LACE)
    assert lace > S.js("() => document.querySelector('header').getBoundingClientRect().bottom") + 10        # 花边真的挂下来了
    for th in THEMES:
        _theme(S, th)
        _frame(S)
        bad = [x for x in S.js(STAGE_TEXT) if x[2] < lace + 2]
        assert not bad, (th, lace, bad)
    S.close()


@pytest.mark.parametrize("w,h", [(720, 450), (960, 680)])
@pytest.mark.parametrize("lang", ["en", "ja"])
def test_meta_breaks_only_between_segments(env, real, w, h, lang):
    """评审 5/5：说明行在词中间断开（en「Game / audio」、ja「ゲー / ム音」）。信息行每段（BPM、游戏声……）是一个不折行的 .st-mseg，
    真实数据下一行放下；把这一行硬压窄到要折两行时，也只在「 · 」处断，每段自己仍是一行。反例：段内允许折行（white-space:normal）就量得出断开。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    SEG = """() => [...document.querySelectorAll('#st-meta .st-mseg')].map(e => { const rg = document.createRange(); rg.selectNodeContents(e);
      return [e.textContent, new Set([...rg.getClientRects()].filter(r => r.width > .5).map(r => Math.round(r.top))).size]; })"""
    r = S.js(SEG)
    assert len(r) >= 2 and all(n == 1 for _, n in r), r
    assert S.js("() => !document.querySelector('#st-meta').classList.contains('st-m2')")       # 真实数据：一行
    narrow = "() => { const m = document.querySelector('#st-meta'); m.classList.add('st-m2'); m.style.width = '150px'; m.style.maxWidth = '150px'; }"
    S.js(narrow)
    r = S.js(SEG)
    lines = S.js("() => { const rg = document.createRange(); rg.selectNodeContents(document.querySelector('#st-meta')); return new Set([...rg.getClientRects()].filter(r => r.width > .5).map(r => Math.round(r.top))).size; }")
    assert lines >= 2 and all(n == 1 for _, n in r), (lines, r)
    S.js("() => document.querySelectorAll('#st-meta .st-mseg').forEach(e => e.style.whiteSpace = 'normal')")
    assert any(n > 1 for _, n in S.js(SEG))                               # 反例
    S.close()


@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
@pytest.mark.parametrize("ver", ["r35", "r33"])
def test_720_controls_no_scissors_and_status(env, real, lang, ver):
    """评审 720 档 0/5：下一首、音量、剪刀都没了，状态胶囊只剩灯。
    - 下一首：「下一首 + 歌名」一行在「换一首」下面，不省略；音量：喇叭 + 滑轨（≥ 64px，键盘 slider）+ 百分比，都看得见（不收成悬停弹层）；
    - 剪刀：PR-7b 评审 5/5 —— 36px 剪线剪刀看着像鼠标光标 / 小人，蓝白里浅底配白色几乎看不见；720 舞台只有 204 高，放不下主视觉尺寸的剪刀。
      所以 720 档不画剪刀（LANDING-PLAN §3.2「去掉幕布和大剪刀」）：两种许可版本都一样——素材读到了、大剪刀那份 svg 不显示、没有剪线剪刀那一份，
      截图上藏 / 不藏剪刀差出来的像素 = 0；
    - 顶栏状态芯片带字（data-chips ≠ dot，「大厅」看得见）。"""
    S = _stage_with_shears(env, ver, w=720, h=450, motion="off", lang=lang)
    S.polls(2)
    _shears_ready(S)
    _frame(S)
    r = S.js("""() => { const q = s => document.querySelector(s), R = e => e.getBoundingClientRect(), v = e => !!e && !e.closest('[hidden]') && getComputedStyle(e).display !== 'none'
        && getComputedStyle(e).visibility !== 'hidden' && R(e).width > 0;
      const nx = q('#st-nx'), nv = q('#st-nx .st-nxv'), trk = q('#st-ctl .ms-vtr'), pct = q('#st-ctl .ms-vpct'), big = q('#stage > .ps-shears');
      return {nx: v(nx) && nx.textContent, nxOver: nv.scrollWidth > nv.clientWidth, trk: v(trk) && R(trk).width, role: trk.getAttribute('role'), pct: v(pct) && pct.textContent,
              snip: document.querySelectorAll('#stage svg:not(.ps-slab):not(.ps-shears) [id*="snip"], #stage .ps-snip').length, ver: big && big.dataset.ver,
              big: big ? getComputedStyle(big).display : 'none', chips: q('header').dataset.chips, phase: v(q('#phase')) && q('#phase').textContent}; }""")
    assert r["nx"] and "Glass Harbor" in r["nx"] and not r["nxOver"], r
    assert r["trk"] >= 64 and r["role"] == "slider" and r["pct"] == "80", r
    assert r["ver"] == ver and r["big"] == "none" and r["snip"] == 0, r
    assert r["chips"] in ("full", "short") and r["phase"], r
    sh = _mask(S, "() => { document.querySelector('.ps-shears').style.visibility = 'hidden'; }", "() => { document.querySelector('.ps-shears').style.visibility = ''; }")
    assert sh.sum() == 0, sh.sum()
    assert S.P.errs == []
    S.close()


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


NOW_SHADOW_GEO = r"""() => { const c = document.querySelector('#lgroups .lg-card[data-state=playing]'); if (!c) return null;
  const f = getComputedStyle(c).filter, R = e => e.getBoundingClientRect();
  if (!f || f === 'none') return {f, hits: []};
  const m = /drop-shadow\((?:rgba?\([^)]*\)\s*)?(-?[\d.]+)px\s+(-?[\d.]+)px/.exec(f);
  const dx = +m[1], dy = +m[2], a = R(c), sh = {left: a.left + dx, right: a.right + dx, top: a.top + dy, bottom: a.bottom + dy};
  const hits = [];
  for (const o of document.querySelectorAll('#lgroups .lg-card')) if (o !== c) {
    const b = R(o), gap = Math.max(b.left - sh.right, sh.left - b.right, b.top - sh.bottom, sh.top - b.bottom);
    if (gap < 2) hits.push([o.dataset.scene, Math.round(gap * 10) / 10]);
  }
  return {f, dx, dy, hits}; }"""


@pytest.mark.parametrize("w,h", SIZES)
def test_now_card_shadow_never_overlaps_neighbours(env, real, w, h):
    """评审 5/5（蓝白，已核对）：选中卡下面一块深灰错位阴影压到下一块。几何：每个尺寸 × 三套主题，正在放那块的硬投影（filter 里的 drop-shadow 错位）
    移过去以后离任何别的卡 ≥ 2px，或者这一档就不画投影（720）；这条对每一块轮到「正在放」的卡都查（列首、列中、列尾）。
    颜色：蓝白的 --sh-hard-sm 压在 --stage-bg 上只是一层淡蓝（和底色的亮度比 ≤ 1.6），不再是深灰。反例：960 行距改回 6，就量得出压到下一块。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang="zh")
    S.polls(2)
    bad = []
    for sc in ("lobby", "matchmaking", "champ_select", "dragon", "enemy_wipe", "victory"):
        if sc != "lobby":
            SZ._goto(S, sc)
        for th in THEMES:
            _theme(S, th)
            _frame(S)
            r = S.js(NOW_SHADOW_GEO)
            assert r is not None, sc
            if r["hits"]:
                bad.append((sc, th, r))
    assert not bad, bad[:6]
    _theme(S, "blue-white")
    tok, bg = S.js("() => { const cs = getComputedStyle(document.documentElement); return [cs.getPropertyValue('--sh-hard-sm').trim(), cs.getPropertyValue('--stage-bg').trim()]; }")
    r, g, b, al = _shadow_rgba(tok)
    hx = bg.lstrip("#")
    base = [int(hx[i:i + 2], 16) for i in (0, 2, 4)]
    comp = [c * al + o * (1 - al) for c, o in zip((r, g, b), base)]
    assert _contrast(base, comp) <= 1.6, (tok, comp)
    if w == 960:
        SZ._goto(S, "lobby")
        _theme(S, "navy")                                                  # 蓝白现在是不错位的发光：反例用还带 8px 错位的深蓝
        S.js("() => { const s = document.createElement('style'); s.textContent = 'html[data-look=poster] #lkr.lkr{--row-gap:6px}'; document.head.append(s); }")
        _frame(S)
        assert S.js(NOW_SHADOW_GEO)["hits"]                                # 反例
    assert S.P.errs == []
    S.close()


# ---------------- PR-7b 评审修复（ui-critic/reviews/landing-pr7b-sxs.md） ----------------
def _shot(S):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(S.P.p.screenshot())).convert("RGB"), dtype=np.float64)


NOW_RECT = """() => { const c = document.querySelector('#lgroups .lg-card[data-state=playing]'), b = c.getBoundingClientRect();
  return {r: [b.left, b.top, b.right, b.bottom], f: getComputedStyle(c).filter}; }"""


@pytest.mark.parametrize("w,h", [(960, 680), (1280, 800), (1440, 900), (1920, 1080)])
def test_blue_white_now_card_glow_is_aligned(env, real, w, h):
    """评审 5/5（蓝白，已核对）：选中卡右下仍有一块偏出来的色块，像错版。蓝白的 --sh-hard-sm 改成不错位的一圈外发光：
    - 计算样式：正在放那块的 drop-shadow 错位 0 / 0、有模糊（发光，不是一块硬色块）；
    - 截图：同一页拍两张（这块的 filter 关掉 / 打开），相减只剩发光本身（舞台底纹的弧线不算进来）；卡外 1–8px 那一圈（四边各取中间三分之一）
      按 R 通道暗了多少逐像素累加：左 ↔ 右、上 ↔ 下两边的小 / 大 ≥ .6（对称 = 没有错位；按累加量比，卡框落在半像素上时也稳），四边都 ≥ 40（发光看得见）。
    反例：把 8px 8px 0 的错位投影塞回去，左 / 上那两边几乎是 0，比值量得出来。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang="en")
    S.polls(2)
    _theme(S, "blue-white")
    _frame(S)

    def sides():
        r = S.js(NOW_RECT)
        L, T, Rr, B = [int(round(v)) for v in r["r"]]
        S.js("() => { const s = document.createElement('style'); s.id = 'nof'; s.textContent = '#lgroups .lg-card[data-state=playing]{filter:none!important}'; document.head.append(s); }")
        _frame(S)
        bare = _shot(S)[..., 0]
        S.js("() => document.getElementById('nof').remove()")
        _frame(S)
        im = bare - _shot(S)[..., 0]                                       # 只剩发光 / 投影本身（舞台底纹的弧线、组线都减掉了）
        ym, xm = slice(T + (B - T) // 3, B - (B - T) // 3), slice(L + (Rr - L) // 3, Rr - (Rr - L) // 3)
        acc = lambda a, axis: float(a.mean(axis=axis).clip(min=0).sum())
        return r, {"l": acc(im[ym, L - 8:L], 0), "r": acc(im[ym, Rr:Rr + 8], 0), "t": acc(im[T - 8:T, xm], 1), "b": acc(im[B:B + 8, xm], 1)}

    def ratios(sd):
        return min(sd["l"], sd["r"]) / max(sd["l"], sd["r"], 1e-6), min(sd["t"], sd["b"]) / max(sd["t"], sd["b"], 1e-6)

    r, sd = sides()
    m = re.search(r"drop-shadow\((?:rgba?\([^)]*\)\s*)?(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px", r["f"])
    assert m and float(m.group(1)) == 0 and float(m.group(2)) == 0 and float(m.group(3)) > 0, r["f"]
    lr, tb = ratios(sd)
    assert lr >= .6 and tb >= .6, (lr, tb, sd)
    assert min(sd.values()) >= 40, sd                                       # 发光看得见
    S.js("() => { const s = document.createElement('style'); s.textContent = 'html[data-theme=blue-white]{--sh-hard-sm:8px 8px 0 rgba(20,68,143,.22)}'; document.head.append(s); }")
    _frame(S)
    _, sd = sides()
    assert min(ratios(sd)) < .6, sd                                          # 反例
    assert S.P.errs == []
    S.close()


CARD_720 = r"""() => { const R = e => e.getBoundingClientRect(), vis = e => !!e && getComputedStyle(e).display !== 'none' && R(e).width > 0;
  const out = {cards: [], lines: []};
  for (const c of document.querySelectorAll('#lgroups .lg-card')) {
    const n = c.querySelector('.lg-name'), rg = document.createRange(); rg.selectNodeContents(n); const g = rg.getBoundingClientRect(), b = R(c);
    const a = c.querySelector('.lg-act'), st = c.querySelector('.lg-st');
    let slot = null, kind = '';
    if (c.dataset.state === 'off' && vis(st)) {
      const cs = getComputedStyle(st, '::before'), s = R(st), w = parseFloat(cs.width), hh = parseFloat(cs.height);
      // 空心圈 = .lg-st::before：flex 居中在 .lg-st 里
      slot = [s.left + (s.width - w) / 2, s.top + (s.height - hh) / 2, s.left + (s.width + w) / 2, s.top + (s.height + hh) / 2]; kind = 'ring';
    } else if (vis(a)) {
      if (c.dataset.state === 'empty') { const ar = R(a); slot = [ar.left, ar.top, ar.right, ar.bottom]; kind = 'plus'; }
      else { const ar = R(a); slot = [ar.left, ar.top, ar.right, ar.bottom]; kind = 'act'; }
    }
    const bg = getComputedStyle(c, '::after').backgroundImage, fd = parseFloat(getComputedStyle(c).getPropertyValue('--fd'));
    out.cards.push({sc: c.dataset.scene, st: c.dataset.state, card: [b.left, b.top, b.right, b.bottom], glyph: [g.left, g.top, g.right, g.bottom], slot, kind,
                    flap: /45deg/.test(bg), fd, trunc: n.scrollWidth > n.clientWidth});
  }
  for (const gn of document.querySelectorAll('#lgroups .lg-gn')) out.lines.push([gn.textContent.trim(), parseFloat(getComputedStyle(gn, '::after').width)]);
  return out; }"""


def _flap_hits(c):
    """翻折角（右上 fd × fd 方块里左下那半个三角）和右边那一格的外接圆是否相交。"""
    if not c["flap"] or not c["slot"]:
        return False
    x0, y0, x1, y1 = c["slot"]
    cx, cy, rad = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2
    R, T, fd = c["card"][2], c["card"][1], c["fd"]
    # 三角 (R-fd, T) (R-fd, T+fd) (R, T+fd)：取三角里离圆心最近的点（逐点采样就够准）
    best = min(((R - fd + i * fd / 20 - cx) ** 2 + (T + j * fd / 20 - cy) ** 2) ** .5 for i in range(21) for j in range(21) if j >= i)
    return best < rad


@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_720_cards_nothing_touches(env, real, lang):
    """评审 5/5（720，已核对）：ja「ファーストブラッド」「エルダードラゴン」「ペンタキル」、en「Pentakill」「Enemy wiped」贴着播放钮；「味方全滅」后面的空心圈压在「滅」上；
    「試合結果」「Game end」后面的组线只剩一个短横。三套主题 × 每一块：
    - 名字字形右沿到右边那一格（圆钮 / 空心圈 /「＋」）≥ 6px，那一格整个在块里、竖向居中（偏差 ≤ 1px），名字不省略；
    - 翻折角不压圆钮（720 不画翻过来的那半块；画的话外接圆不许碰到它）；
    - 每组标签后面的组线 ≥ 16px；全部块不出下半屏的左右安全边距（24px）；组宽只按内容排（不分剩余宽度）时这两条也成立。
    反例：圆钮和名字之间的间距改回 3px（日 / 英）、「＋」那一格比块高，量得出来。"""
    S = SK.Stage(env, look="poster", w=720, h=450, motion="off", lang=lang)
    S.polls(2)
    bad = []
    for th in THEMES:
        _theme(S, th)
        _frame(S)
        r = S.js(CARD_720)
        for c in r["cards"]:
            if c["trunc"]:
                bad.append((th, c["sc"], "trunc"))
            if not c["slot"]:
                bad.append((th, c["sc"], "no slot"))
                continue
            x0, y0, x1, y1 = c["slot"]
            L, T, Rr, B = c["card"]
            if x0 - c["glyph"][2] < 6:
                bad.append((th, c["sc"], c["kind"], "gap", round(x0 - c["glyph"][2], 1)))
            if not (L <= x0 and x1 <= Rr and T <= y0 and y1 <= B) or abs((y0 + y1) / 2 - (T + B) / 2) > 1:
                bad.append((th, c["sc"], c["kind"], "slot", [round(v, 1) for v in c["slot"]], [round(v, 1) for v in c["card"]]))
            if _flap_hits(c):
                bad.append((th, c["sc"], "flap"))
            if L < 24 - .5 or Rr > 720 - 24 + .5:
                bad.append((th, c["sc"], "edge", L, Rr))
        for name, wpx in r["lines"]:
            if wpx < 16:
                bad.append((th, name, "line", wpx))
    assert not bad, bad[:8]
    # 组宽只按内容（不分多出来的宽度）：组线照样 ≥ 16px、最后一组照样在右边安全边距里 —— 组线的下限和这一档的宽度账本身就成立，不靠剩余空间
    S.js("() => { const s = document.createElement('style'); s.id = 'mc'; s.textContent = 'html[data-look=poster] #lgroups .lg-grp{flex-grow:0!important}'; document.head.append(s); }")
    _frame(S)
    r = S.js(CARD_720)
    assert all(wpx >= 16 for _, wpx in r["lines"]), r["lines"]
    assert max(c["card"][2] for c in r["cards"]) <= 720 - 24 + .5, max(c["card"][2] for c in r["cards"])
    S.js("() => document.getElementById('mc').remove()")
    if lang != "zh":                                                        # 中文名字短，列宽有富余，间距改小也不贴
        S.js("() => { const s = document.createElement('style'); s.textContent = 'html[data-look=poster] #lgroups .lg-card{column-gap:3px!important}'; document.head.append(s); }")
        _frame(S)
        r = S.js(CARD_720)
        assert any(c["slot"] and c["slot"][0] - c["glyph"][2] < 6 for c in r["cards"]), "反例：间距 3px 应该量得出贴着"
    S.js("() => { const s = document.createElement('style'); s.textContent = 'html[data-look=poster] #lgroups .lg-card[data-state=empty] .lg-act{height:auto!important;line-height:29px!important}'; document.head.append(s); }")
    _frame(S)
    r = S.js(CARD_720)
    assert any(c["kind"] == "plus" and c["slot"][3] > c["card"][3] for c in r["cards"]), "反例：「＋」比块高应该量得出来"
    assert S.P.errs == []
    S.close()


HDR_EDGES = r"""() => { const R = e => e.getBoundingClientRect(), h = document.querySelector('header');
  const vis = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden' && getComputedStyle(e).display !== 'none' && R(e).width > 0;
  const aura = [...document.querySelectorAll('header .aura svg path')].map(e => R(e).left);
  const items = [...h.querySelectorAll('.brand .logo, .hdr-tabs, #pt-cap, .hdr-sw, .chips .chip, .chips .dcwrap')].filter(vis);
  return {aura: Math.min(...aura), logo: R(document.querySelector('header .brand .logo')).left, right: Math.max(...items.map(e => R(e).right)),
          chips: h.dataset.chips, w: document.documentElement.clientWidth,
          tabs: R(document.querySelector('.hdr-tabs')).left, auraR: Math.max(...[...document.querySelectorAll('header .aura svg path.w')].map(e => R(e).right))}; }"""


@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_720_header_safe_margins(env, real, lang):
    """评审 4/5（720，已核对）：左上头像贴着窗口左边、光圈被切；ja 顶栏「レポート・オフ」离右边只剩 ~7px。三套主题：
    光环（.aura svg 的各条路径）左沿 ≥ 24px、最右一项（芯片）右沿 ≤ 窗口宽 − 24（= 这一档内容区的留白，同舞台 --padx）；光环不压页签；芯片照旧带字（full / short）。
    反例：顶栏左右内边距改回 16px，就量得出来。"""
    S = SK.Stage(env, look="poster", w=720, h=450, motion="off", lang=lang)
    S.polls(2)
    pad = S.js("() => parseFloat(getComputedStyle(document.querySelector('#lkr')).getPropertyValue('--padx'))")
    assert pad == 24, pad
    for th in THEMES:
        _theme(S, th)
        _frame(S)
        r = S.js(HDR_EDGES)
        assert r["aura"] >= pad and r["right"] <= r["w"] - pad, (th, r)
        assert r["auraR"] <= r["tabs"] and r["chips"] in ("full", "short"), (th, r)
    S.js("() => { const s = document.createElement('style'); s.textContent = 'html[data-look=poster] header{padding-left:16px!important;padding-right:16px!important}'; document.head.append(s); }")
    _frame(S)
    r = S.js(HDR_EDGES)
    assert r["aura"] < pad, r                                               # 反例
    assert S.P.errs == []
    S.close()


# ---------------- PR-7c 评审（ui-critic/reviews/landing-pr7c-sxs.md） ----------------
VOL_BOXES = r"""() => { const q = s => document.querySelector('#st-ctl ' + s), R = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
  const root = q('.ms-vol'), mute = q('.ms-mute'), fl = q('.ms-vfl'), th = q('.ms-vth'), ln = q('.ms-vln');
  let op = 1; for (let e = root; e && e !== document.documentElement; e = e.parentElement) op *= +getComputedStyle(e).opacity;
  const f = fl.getBoundingClientRect();
  return {op, icon: getComputedStyle(mute).color, fill: getComputedStyle(fl).backgroundColor, thumb: getComputedStyle(th).backgroundColor,
          // 取样框：喇叭 = 按钮盒；填充 / 圆点 = 自己的盒子上下各多 6px（2px 高的线本身不够取样）
          rIcon: R(mute.querySelector('svg')), rFill: [f.left, f.top - 6, f.width, f.height + 12], rThumb: R(th), lnW: ln.getBoundingClientRect().width,
          dis: mute.disabled || trkDis(), muted: root.classList.contains('muted') };
  function trkDis() { return q('.ms-vtr').getAttribute('aria-disabled') === 'true'; } }"""


def _vol_contrast(S):
    """音量控件三样（喇叭 / 填充 / 圆点）各自的颜色（计算样式，合成 alpha）对它身后舞台像素（把整个音量控件藏掉截一张）的最小对比度。"""
    import numpy as np
    from PIL import Image
    b = S.js(VOL_BOXES)
    S.js("() => { document.querySelector('#st-ctl .ms-vol').style.opacity = '0'; }")   # 不用 visibility：720 的 .ms-vpop 自己写了 visible
    im = np.asarray(Image.open(io.BytesIO(S.P.p.screenshot())).convert("RGB"), dtype=np.float64)
    S.js("() => { document.querySelector('#st-ctl .ms-vol').style.opacity = ''; }")
    out = {}
    for k in ("icon", "fill", "thumb"):
        m = re.findall(r"[\d.]+", b[k])
        fg, a = [float(x) for x in m[:3]], float(m[3]) if len(m) > 3 else 1.0
        x, y, w, h = b["r" + k.capitalize()]
        px = im[int(y):int(y + h) + 1, int(x):int(x + w) + 1].reshape(-1, 3)
        assert len(px), (k, b)
        worst = 99.0
        for bg in px[:: max(1, len(px) // 2000)]:
            worst = min(worst, _contrast([fg[i] * a + bg[i] * (1 - a) for i in range(3)], bg))
        out[k] = round(worst, 2)
    return out, b


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
@pytest.mark.parametrize("theme", THEMES)
def test_volume_control_contrast_not_disabled(env, real, theme, w, h, lang):
    """评审 pr7c pair-10（蓝白 1920 ja，5/5）：喇叭几乎透明、填充浅青、圆点发白，像禁用。三套主题 × 5 个尺寸 × 中 / 英 / 日：
    主题用设置页同一个入口（THEME.apply，动效 full）在运行中换，等音量控件上的颜色过渡都走完再量——
    喇叭 / 填充 / 圆点对身后舞台像素 ≥ 3:1（WCAG 1.4.11 非文字）；整条不透明（祖先 opacity 乘积 = 1，禁用的播放键是 .4）；
    没有 disabled / aria-disabled、不是静音；填充色 ≠ 静音时的填充色（--faint，= 这个控件的「不可用」样子）。
    反例：蓝白下填充换成深蓝主题的 --stage-hi（浅青，pr7c 截图里的那个颜色）、喇叭换成 --faint，就量得出来。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="full", lang=lang)
    S.polls(2)
    if theme != "navy":
        S.js("(t) => THEME.apply(t)", theme)
    S.P.p.wait_for_function("""() => !document.querySelector('.theme-veil') && document.getAnimations().every(a => {
        const t = a.effect && a.effect.target; return !(t && t.closest && t.closest('.ms-vol')) || a.playState !== 'running'; })""")
    _frame(S)
    c, b = _vol_contrast(S)
    assert b["lnW"] >= 64, b                                               # 每个尺寸都有滑轨（960 不再只剩喇叭）
    assert b["op"] == 1 and not b["dis"] and not b["muted"], b
    for k in ("icon", "fill", "thumb"):
        assert c[k] >= 3, (theme, w, lang, k, c, b)
    mf = S.js("""() => { const r = document.querySelector('#st-ctl .ms-vol'), f = r.querySelector('.ms-vfl'); f.style.transition = 'none';   // 静音那一刻的终值（不读过渡起点）
        r.classList.add('muted'); const v = getComputedStyle(f).backgroundColor; r.classList.remove('muted'); getComputedStyle(f).backgroundColor; f.style.transition = ''; return v; }""")
    assert mf != b["fill"], (mf, b)
    if theme == "blue-white" and (w, lang) == (1920, "ja"):               # 反例
        S.js("""() => { const s = document.createElement('style'); s.id = 'neg';
            s.textContent = 'html[data-look=poster] #st-ctl .ms-vfl{background:#62D4FF!important} html[data-look=poster] #st-ctl .ms-mute{color:var(--faint)!important}';
            document.head.append(s); }""")
        _frame(S)
        n, _ = _vol_contrast(S)
        assert n["fill"] < 3 and n["icon"] < 3, n
        S.js("() => document.querySelector('#neg').remove()")
    S.close()


@pytest.mark.parametrize("w,h", [(960, 680), (1040, 720), (720, 450)])
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_volume_slider_inline_below_1100(env, real, w, h, lang):
    """评审 pr7c 老问题 1（5/5，前两轮也提过）：960 只剩喇叭、没有滑条（< 1100 时 music.js 把音量收成悬停弹层）。海报 < 1100 一律
    喇叭 + 滑轨（≥ 96px；720 ≥ 64）+ 百分比一行常显，不靠悬停：
    - 没悬停 / 没聚焦时滑轨看得见（不是 visibility:hidden / opacity 0），role=slider、有读屏名字和 aria-valuenow / valuetext；
    - 键盘：喇叭 → Tab → 滑轨；← / End 改值，百分比跟着变；Esc 不把焦点踢回喇叭、滑轨也不收起；
    - 鼠标：点滑轨右端 → 接近 100；指针移走滑轨还在、焦点不被踢回喇叭；
    - 不压「播放列表」圆钮 / 别的舞台段（POSTER_SEGS 里和 vol 有关的那几对）。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    _frame(S)
    G = """() => { const q = s => document.querySelector('#st-ctl ' + s), t = q('.ms-vtr'), p = q('.ms-vpop'), cs = getComputedStyle(p), R = t.getBoundingClientRect();
      return {w: R.width, x: R.left, y: R.top + R.height / 2, vis: cs.visibility, op: +cs.opacity, role: t.getAttribute('role'), label: t.getAttribute('aria-label'),
              now: t.getAttribute('aria-valuenow'), txt: t.getAttribute('aria-valuetext'), pct: getComputedStyle(q('.ms-vpct')).display !== 'none' && q('.ms-vpct').textContent,
              act: document.activeElement === t ? 'trk' : document.activeElement === q('.ms-mute') ? 'mute' : document.activeElement.className}; }"""
    r = S.js(G)
    assert r["w"] >= (64 if w < 840 else 96) and r["vis"] == "visible" and r["op"] == 1, r
    assert r["role"] == "slider" and r["label"] and r["now"] == "80" and r["txt"] == "80%" and r["pct"] == "80", r
    assert [x for x in S.js(POSTER_SEGS, None)["bad"] if "vol" in x] == []
    S.js("() => document.querySelector('#st-ctl .ms-mute').focus()")
    S.P.p.keyboard.press("Tab")
    assert S.js(G)["act"] == "trk"
    S.P.p.keyboard.press("ArrowLeft")
    r = S.js(G)
    assert r["now"] == "75" and r["pct"] == "75", r
    S.P.p.keyboard.press("Escape")
    r = S.js(G)
    assert r["act"] == "trk" and r["vis"] == "visible" and r["op"] == 1, r
    S.P.p.mouse.click(r["x"] + r["w"] - 1, r["y"])
    S.P.p.mouse.move(5, h - 5)
    _frame(S)
    r = S.js(G)
    assert int(r["now"]) >= 95 and r["act"] == "trk" and r["vis"] == "visible" and r["op"] == 1, r
    S.close()


# ---------------- PR-8a 静态修复（ui-critic/reviews/landing-pr7d-sxs.md 1、2 / pr7c 2：连续三轮） ----------------
FOLD_CLEAR = 8          # 卡片名的每个字框到右上折角（翻过来的那半块）≥ 8px（PR-8b：原来 4，评审 pr8a 2「5px 肉眼等于贴着」）
BTN_CLEAR = 8           # 卡片名的每个字框到右下圆钮 ≥ 8px（PR-8b：原来 4）
RING_CLEAR = 4          # 卡片名的每个字框到关掉那块状态前的空心圈 ≥ 4px（不变：960 档它就是名字下面那一行状态的行首，跟名字隔的是行距）
# 场景大字的字形像素到眉标（组标签「客户端」+「正在播放」）。PR-8d（评审 pr8c 5/5「大」顶组标签还是挤）：1440 ≥ 16px，别的尺寸按舞台高等比
# （16 × 舞台高 / 1440 档舞台高 519.4，下限仍是 PR-8a 的 8px）：720 舞台 204 → 8（等比 6.3，不放松）/ 960 舞台 337.2 → 10.4 / 1280 舞台 445 → 13.7 / 1440 → 16 / 1920 舞台 653.4 → 20.1
KICKER_CLEAR = {720: 8, 960: 10.4, 1280: 13.7, 1440: 16, 1920: 20.1}
KICKER_STAGE_H = {720: 204, 960: 337.2, 1280: 445, 1440: 519.4, 1920: 653.4}
NS_CLEAR = 10           # 场景大字字形像素到「下一站」字形像素 ≥ 10px（PR-8d 只挪眉标，大字 / 下一站不动；现状最小 12px = 960 es BP 载入两行）
LANGS5 = ["zh", "en", "ja", "es", "ko"]

# 每块：名字逐字的字框（Range，一个字一个框，不是整段的盒子）、折角三角形所在的方块（块右上 --fd × --fd：左下半块是翻过来的折角、右上半块被裁掉；
# 字框都在它左边 / 下面，到方块的距离 = 到三角形的距离）、圆钮的盒子、关掉那块状态前的空心圈（::before，按 .lg-st 的 flex 排法算出它的盒子）
CARD_CLEAR = r"""() => [...document.querySelectorAll('#lgroups .lg-card')].map(c => {
  const n = c.querySelector('.lg-name'), a = c.querySelector('.lg-act'), st = c.querySelector('.lg-st'), cr = c.getBoundingClientRect();
  const pr = document.createElement('i'); pr.style.cssText = 'position:absolute;width:var(--fd);height:0'; c.appendChild(pr); const fd = pr.getBoundingClientRect().width; pr.remove();
  const B = r => ({l: r.left, t: r.top, r: r.right, b: r.bottom});
  const dist = (p, q) => (p.l < q.r && q.l < p.r && p.t < q.b && q.t < p.b) ? -1 : Math.hypot(Math.max(q.l - p.r, p.l - q.r, 0), Math.max(q.t - p.b, p.t - q.b, 0));
  const glyphs = [], tw = document.createTreeWalker(n, NodeFilter.SHOW_TEXT); let t;
  while ((t = tw.nextNode())) for (let i = 0; i < t.length; i++) { if (/\s/.test(t.data[i])) continue;
    const rg = document.createRange(); rg.setStart(t, i); rg.setEnd(t, i + 1); const r = rg.getBoundingClientRect(); if (r.width > 0) glyphs.push(B(r)); }
  const sq = {l: cr.right - fd, t: cr.top, r: cr.right, b: cr.top + fd};
  const ar = a.getBoundingClientRect(), slots = [];
  if (!a.hidden && ar.width > 0 && c.dataset.state !== 'empty') slots.push(['btn', B(ar)]);
  if (c.dataset.state === 'off') { const cs = getComputedStyle(st, '::before'), sr = st.getBoundingClientRect(), ss = getComputedStyle(st), w = parseFloat(cs.width), h = parseFloat(cs.height);
    if (cs.content !== 'none' && w > 0) { const l = ss.justifyContent === 'center' ? sr.left + (sr.width - w) / 2 : sr.left + parseFloat(ss.paddingLeft), tp = sr.top + (sr.height - h) / 2;
      slots.push(['ring', {l, t: tp, r: l + w, b: tp + h}]); } }
  const min = q => Math.min(...glyphs.map(g => dist(g, q)));
  return {sc: c.dataset.scene, t: n.textContent, n: glyphs.length, fd, fold: min(sq), slots: slots.map(([k, q]) => [k, min(q)]),
          trunc: n.scrollWidth > n.clientWidth + 1};
})"""


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", LANGS5)
def test_card_names_clear_of_fold_and_button(env, real, w, h, lang):
    """评审 pr7d 1（5/5，连续三轮）：长卡名压到右上折角或播放钮（ja「ファーストブラッド」「エルダードラゴン」「ピック / ロード」、en「Draft / Loading」）。
    5 个尺寸 × 中 / 英 / 日 / 西 / 韩 × 三套主题 × 15 块：名字的每个字框到折角三角形 ≥ FOLD_CLEAR、到圆钮 ≥ BTN_CLEAR、到关掉的空心圈 ≥ RING_CLEAR，名字不省略。
    PR-8b（评审 pr8a 2，日文 5/5 仍说贴着）：折角 / 圆钮 4 → 8px；720 档名字到圆钮那一格 7 → 8px。
    PR-8c（评审 pr8b：1280 圆钮缩到 24 选旧版 ink 4/5、蓝白 5/5）：圆钮回到 28（test_card_button_28），8px 改由「内容区矮于 740 时下内边距 .10 → .08」
    + fitText 把所有卡名一起缩到离圆钮 ≥ 8（looks.poster.actClear）保证。PR-8d（评审 pr8d 30/30）：1280 圆钮 26，fitText 少缩 2px 的量，门槛不变。
    反例追加：名字右外边距改回 PR-8a 的 --fd − 5px（1280 非中文）→ 量得出折角 < 8；1280 下内边距放回 .10 → 量得出 < 8（中 / 英 / 韩；
    日 / 西在 PR-8d 的 26px 圆钮下要连圆钮一起放回 28）；1280 关掉 actClear → 量得出 < 8（中 / 韩；英文连圆钮放回 28；日 / 西光靠内边距就够）；
    720 列距放回 7px → 量得出 < 8。
    ≥ 1200 档：名字右边留出整个折角的宽 + 4px（原来只留 .35 折角，最宽的名字伸进折角下面），名字行往上收、块的上下内边距收一点（原来名字行 + 圆钮比块高，圆钮顶进名字行）。
    反例（1280）：名字右边距改回 .35 折角 → 量得出压折角（中文名字短、列宽有富余，这一条只在别的语言）；块内边距 / 名字上边距改回原来的 → 量得出顶圆钮（五种语言）。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    bad = []
    for th in THEMES:
        _theme(S, th)
        _frame(S)
        r = S.js(CARD_CLEAR)
        assert len(r) == 15 and all(x["n"] > 0 and x["fd"] > 4 for x in r), r     # 15 块都量到了字框和折角
        assert sum(1 for x in r for k, _ in x["slots"] if k == "btn") >= 12 and any(k == "ring" for x in r for k, _ in x["slots"]), r
        for x in r:
            if x["trunc"]:
                bad.append((th, x["t"], "trunc"))
            if x["fold"] < FOLD_CLEAR:
                bad.append((th, x["t"], "fold", round(x["fold"], 2)))
            for k, d in x["slots"]:
                if d < (BTN_CLEAR if k == "btn" else RING_CLEAR):
                    bad.append((th, x["t"], k, round(d, 2)))
    assert not bad, bad[:10]
    if (w, h) == (1280, 800):
        S.js("() => { const s = document.createElement('style'); s.id = 'mc'; document.head.append(s); }")
        if lang != "zh":
            # 折角这两条反例量的是名字右边留多少：先关掉圆钮避让的一起缩字（韩文缩到 14.5px 以后最宽的名字碰不到折角，反例就量不出东西），量完再打开
            S.js("() => { STAGE.looks.poster.actClear = 0; STAGE._FIT.key = ''; STAGE.commit(); }")
            S.js("() => { document.getElementById('mc').textContent = 'html[data-look=poster] #lgroups .lg-name{margin-right:calc(var(--fd) * .35)!important}'; }")
            _frame(S)
            assert min(x["fold"] for x in S.js(CARD_CLEAR)) < FOLD_CLEAR, "反例：右边只留 .35 折角应该量得出压折角"
            S.js("() => { document.getElementById('mc').textContent = 'html[data-look=poster] #lgroups .lg-name{margin-right:calc(var(--fd) - 5px)!important}'; }")
            _frame(S)
            assert min(x["fold"] for x in S.js(CARD_CLEAR)) < FOLD_CLEAR, "反例：PR-8a 的折角宽 + 5px 应该量得出 < 8"
            S.js("() => { document.getElementById('mc').textContent = ''; STAGE.looks.poster.actClear = 8; STAGE._FIT.key = ''; STAGE.commit(); }")
        # PR-8d：1280 圆钮 28 → 26，名字到圆钮多出 2px。日 / 西（名字按列宽缩到 14.5 / 14.06px）单放回 .10 已经 ≥ 8（9.2 / 9.4），
        # 这两种语言的反例连圆钮一起放回 PR-8c 的 28 才量得出 < 8；中 / 英 / 韩单放回 .10 仍 < 8（都不重排 fitText，量的是内边距本身）
        act28 = "" if lang in ("zh", "en", "ko") else " html[data-look=poster] #lgroups .lg-card{--act:28px!important}"
        S.js("(c) => { document.getElementById('mc').textContent = 'html[data-look=poster] #lgroups .lg-card{padding-bottom:calc(var(--tile-h) * .1)!important}' + c; }", act28)
        _frame(S)
        assert min(d for x in S.js(CARD_CLEAR) for k, d in x["slots"] if k == "btn") < BTN_CLEAR, "反例：下内边距放回 .10（PR-8b）应该量得出 < 8"
        S.js("() => { document.getElementById('mc').textContent = ''; }")
        if lang in ("zh", "en", "ko"):                                   # 日 / 西光靠下内边距就够，另外三种语言要 fitText 一起缩卡名
            # PR-8d：26px 圆钮下英文关掉 actClear 也刚好 ≥ 8（16.5px 不用缩），英文这条反例连圆钮一起放回 28；中 / 韩关掉 actClear 仍 < 8（7.66 / 7.59）
            S.js("(c) => { document.getElementById('mc').textContent = c; STAGE.looks.poster.actClear = 0; STAGE._FIT.key = ''; STAGE.commit(); }",
                 "html[data-look=poster] #lgroups .lg-card{--act:28px!important}" if lang == "en" else "")
            _frame(S)
            assert min(d for x in S.js(CARD_CLEAR) for k, d in x["slots"] if k == "btn") < BTN_CLEAR, "反例：关掉 fitText 的圆钮避让（actClear）应该量得出 < 8"
            S.js("() => { document.getElementById('mc').textContent = ''; STAGE.looks.poster.actClear = 8; STAGE._FIT.key = ''; STAGE.commit(); }")
            _frame(S)
            assert min(d for x in S.js(CARD_CLEAR) for k, d in x["slots"] if k == "btn") >= BTN_CLEAR
        S.js("""() => { document.getElementById('mc').textContent = 'html[data-look=poster] #lgroups .lg-card{padding-top:calc(var(--tile-h) * .14)!important;padding-bottom:calc(var(--tile-h) * .12)!important}'
          + ' html[data-look=poster] #lgroups .lg-name{margin-top:calc(var(--fd) * .2)!important}'; }""")
        _frame(S)
        assert min(d for x in S.js(CARD_CLEAR) for k, d in x["slots"] if k == "btn") < BTN_CLEAR, "反例：原来的内边距应该量得出顶圆钮"
        S.js("() => document.getElementById('mc').remove()")
    if (w, h) == (720, 450) and lang in ("en", "ja", "es"):            # 中 / 韩名字短，列宽有富余，这条反例只在长名字的语言
        S.js("() => { const s = document.createElement('style'); s.id = 'mc'; s.textContent = 'html[data-look=poster] #lgroups .lg-card{column-gap:7px!important}'; document.head.append(s); }")
        _frame(S)
        assert min(d for x in S.js(CARD_CLEAR) for k, d in x["slots"] if k == "btn") < BTN_CLEAR, "反例：720 列距放回 7px 应该量得出 < 8"
        S.js("() => document.getElementById('mc').remove()")
    assert S.P.errs == []
    S.close()


# ≥ 1200 档卡片圆钮的边长。PR-8c：评审 pr8b 选旧版，1280 不再缩到 24、回到 28；
# PR-8d：评审 pr8d 1280 韩 / 英 30/30 票选 26（卡名字号更大；26 / 28 肉眼几乎分不出），1280（内容区矮于 740）26、1440 / 1920 仍 28
# 960 / 720 两档照旧 24 / 18（各自档的 .lkr 管；PR-8d 第一版把 26 挂在「内容区矮于 740」上，漏到了这两档，CI 720 四个用例红）
ACT_PX = {(720, 450): 18, (960, 680): 24, (1280, 800): 26, (1440, 900): 28, (1920, 1080): 28}
ACT_SIZE = r"""() => [...document.querySelectorAll('#lgroups .lg-card:not([data-state=empty]) .lg-act')].filter(a => !a.hidden && a.offsetWidth > 0)
  .map(a => { const r = a.getBoundingClientRect(); return [a.closest('.lg-card').dataset.scene, Math.round(r.width * 100) / 100, Math.round(r.height * 100) / 100]; })"""


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "ja", "en"])
def test_card_button_28(env, real, w, h, lang):
    """评审 pr8b（ink 4/5、蓝白 5/5 选旧版）：PR-8b 为了名字到圆钮 ≥ 8px 把 1280 的圆钮缩到 24，评委说偏小、要 ≥ 28。
    PR-8d（评审 pr8d 30/30）：1280 改成 26（名字字号更大），1440 / 1920 仍 28。
    5 个尺寸 × 中 / 日 / 英：每块的试听 / 暂停圆钮都是 ACT_PX[尺寸] 见方（8px 间距另由 test_card_names_clear_of_fold_and_button 管）；960 / 720 照旧 24 / 18，26 不漏过去。
    反例（1280）：换回 PR-8b 的 --act = clamp(24, 块高 − 45.5, 28) → 量得出 < 26；去掉「内容区矮于 740」那一档的 26（回到 PR-8c 的 28）→ 量得出 ≠ 26。
    反例（1440 / 1920 / 960 / 720）：把 26 放到所有尺寸 → 量得出 ≠ 本档的值。"""
    want = ACT_PX[(w, h)]
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    _frame(S)
    r = S.js(ACT_SIZE)
    assert len(r) >= 12 and all(x[1] == want and x[2] == want for x in r), r
    if w == 1280:
        S.js("() => { const s = document.createElement('style'); s.id = 'mc'; s.textContent = 'html[data-look=poster] .lg-card{--act:clamp(24px,calc(var(--tile-h) - 45.5px),28px)!important}'; document.head.append(s); }")
        _frame(S)
        assert min(x[1] for x in S.js(ACT_SIZE)) < want, "反例：PR-8b 的 clamp 应该量得出 1280 圆钮 < 26"
        S.js("() => { document.getElementById('mc').textContent = 'html[data-look=poster] .lg-card{--act:28px!important}'; }")
        _frame(S)
        assert any(x[1] != want for x in S.js(ACT_SIZE)), "反例：1280 回到 PR-8c 的 28 应该量得出 ≠ 26"
        S.js("() => document.getElementById('mc').remove()")
    else:
        S.js("() => { const s = document.createElement('style'); s.id = 'mc'; s.textContent = 'html[data-look=poster] .lg-card{--act:26px!important}'; document.head.append(s); }")
        _frame(S)
        assert any(x[1] != want for x in S.js(ACT_SIZE)), "反例：26 放到所有尺寸应该量得出 ≠ 本档的值"
        S.js("() => document.getElementById('mc').remove()")
    assert S.P.errs == []
    S.close()


# PR-8b（评审 pr8a 1，1440 zh 3/5 选旧版「卡名离卡顶更近、更挤」）：名字逐字字框的顶到块顶那条组色布边（::after 内缩 --bw + 高 .4 折角）的底
NAME_TOP = r"""() => [...document.querySelectorAll('#lgroups .lg-card')].map(c => {
  const n = c.querySelector('.lg-name'), cr = c.getBoundingClientRect();
  const nob = getComputedStyle(c).getPropertyValue('--band').trim() === 'transparent';   // 正在放 / 关掉 / 没配歌：不画布边，只算描边
  const pr = document.createElement('i'); pr.style.cssText = 'position:absolute;width:calc(' + (nob ? '' : 'var(--fd) * .4 + ') + 'var(--bw));height:0'; c.appendChild(pr); const band = pr.getBoundingClientRect().width; pr.remove();
  let top = Infinity; const tw = document.createTreeWalker(n, NodeFilter.SHOW_TEXT); let t;
  while ((t = tw.nextNode())) for (let i = 0; i < t.length; i++) { if (/\s/.test(t.data[i])) continue;
    const rg = document.createRange(); rg.setStart(t, i); rg.setEnd(t, i + 1); const r = rg.getBoundingClientRect(); if (r.width > 0) top = Math.min(top, r.top); }
  return {t: n.textContent, gap: top - cr.top - band};
})"""
# PM 合并评审（PR 190）：actClear 缩卡名也有下限——卡名最小 max(14px, .74 × 基准)（fitText 的 floor），到圆钮的 8px 量不够时停在 floor、不再往下缩。
# 注入一个放不下的超长名字（整行缩到 floor 还放不下），再把圆钮放大到块高的 .6（1280 ~42px、1920 ~68px）（名字缩到 floor 也离不开 8px），这时 actClear 必须停在 floor。
# 超长名字的现状（写在这里备查）：不省略、不截字——卡片列宽是 minmax(max-content, 1fr)，布块跟着名字变宽，整行伸出下半屏右边；
# 卡名这一格的宽永远 ≥ 名字 max-content + 右外边距，所以名字离折角的 8px 只靠右外边距（--fd − 2px），.lg-name 不需要 max-width（已删）。
LONG_NAME = {"en": "Supercalifragilistic Extraordinarily Long Objective Name " * 3, "zh": "这是一个特别特别特别特别长的场景名字用来撑满整行" * 3}
# base = 不带 fitText 行内字号时的卡名字号（和 stage.js 的 nb 同一个量法）
NAME_FLOOR = r"""() => [...document.querySelectorAll('#lgroups .lg-name')].map(n => { const v = n.style.fontSize; n.style.fontSize = ''; const base = parseFloat(getComputedStyle(n).fontSize);
  n.style.fontSize = v; return {t: n.textContent, base, fs: parseFloat(getComputedStyle(n).fontSize), sw: n.scrollWidth, cw: n.clientWidth}; })"""


@pytest.mark.parametrize("w,h", [(1280, 800), (1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_card_name_floor_holds_when_button_clearance_cannot(env, real, w, h, lang):
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    long = LONG_NAME[lang].strip()
    S.js("""(nm) => { for (const k in SCENE_NAMES) SCENE_NAMES[k].matchmaking = nm;
      const s = document.createElement('style'); s.id = 'mc'; s.textContent = 'html[data-look=poster] #lgroups .lg-card{--act:calc(var(--tile-h) * .6)!important}'; document.head.append(s);
      STAGE._FIT.key = ''; STAGE.commit(); }""", long)
    _frame(S)
    r = S.js(NAME_FLOOR)
    assert len(r) == 15 and any(x["t"] == long for x in r), r          # 超长名字真的上了卡
    for x in r:
        floor = max(14, .74 * x["base"])
        assert x["base"] >= 19 and x["fs"] >= 14 and abs(x["fs"] - floor) < .02, (floor, x)   # 停在 floor：不低于 14px，也不低于 floor
        assert x["sw"] <= x["cw"] + 1, x                                 # 不省略（布块跟着名字变宽）
    # 前提：缩到 floor 离圆钮仍不够 8px——不然 actClear 根本不用停，这条测不到下限
    cc = S.js(CARD_CLEAR)
    assert min(d for x in cc for k, d in x["slots"] if k == "btn") < BTN_CLEAR, "前提：放大的圆钮下 floor 字号应该够不到 8px"
    assert min(x["fold"] for x in cc) >= FOLD_CLEAR and not any(x["trunc"] for x in cc), cc   # 超长名字离折角照样 ≥ 8（只靠右外边距，没有 max-width）
    S.js("() => { document.getElementById('mc').remove(); STAGE._FIT.key = ''; STAGE.commit(); }")
    assert S.P.errs == []
    S.close()


NAME_BAND_CLEAR = 4     # ≥ 1440 档：名字字框顶到布边底 ≥ 4px（PR-8a 把名字行贴上内边距后 1440 只剩 ~1px；PR-8a 以前 ~6px）


@pytest.mark.parametrize("w,h", [(1440, 900), (1920, 1080)])
@pytest.mark.parametrize("lang", LANGS5)
def test_card_names_not_cramped_to_top(env, real, w, h, lang):
    """评审 pr8a 1（3/5 选旧版）：PR-8a 为了 1280 的圆钮把名字行贴上块的上内边距（去掉 .2 折角的下移、内边距 .14 → .12），1440 / 1920 跟着上移 ~5px，
    名字几乎贴着块顶的组色布边。PR-8b：名字行的上外边距 = min(原来的 .02 块高 + .2 折角, 到圆钮的竖向余量)，1440 / 1920 回到（几乎）原来的位置。
    1440 / 1920 × 五种语言 × 三套主题 × 15 块：名字字框顶到布边底 ≥ NAME_BAND_CLEAR。反例（1440）：上外边距改回 0（PR-8a）→ 量得出 < NAME_BAND_CLEAR。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    got = []
    for th in THEMES:
        _theme(S, th)
        _frame(S)
        r = S.js(NAME_TOP)
        assert len(r) == 15, r
        got += [(th, x["t"], round(x["gap"], 2)) for x in r]
    assert min(g for _, _, g in got) >= NAME_BAND_CLEAR, sorted(got, key=lambda x: x[2])[:4]
    if w == 1440:
        S.js("() => { const s = document.createElement('style'); s.id = 'mc'; s.textContent = 'html[data-look=poster] #lgroups .lg-name{margin-top:0!important}'; document.head.append(s); }")
        _frame(S)
        assert min(x["gap"] for x in S.js(NAME_TOP)) < NAME_BAND_CLEAR, "反例：PR-8a 的名字行贴上内边距应该量得出 < 4"
        S.js("() => document.getElementById('mc').remove()")
    assert S.P.errs == []
    S.close()


EB_RECT = "() => { const r = document.querySelector('#st-eb').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }"


def _name_mask(S):
    m = _mask(S, "() => { document.querySelector('#st-name').style.color = 'transparent'; }", "() => { document.querySelector('#st-name').style.color = ''; }")
    assert m.sum() > 500, m.sum()                                       # 大字真的画出来了
    return m


def _ink_gap_to_eb(S, m=None):
    """场景大字的字形像素（字色设成透明前后两张截图的差）到眉标盒（组标签实底 +「正在播放」）的最近距离。"""
    import numpy as np
    ys, xs = np.nonzero(_name_mask(S) if m is None else m)
    l, t, r, b = S.js(EB_RECT)
    assert r - l > 40 and b - t >= 20, (l, t, r, b)                     # 眉标真的在
    dx = np.maximum(np.maximum(l - (xs + 1), xs - r), 0)
    dy = np.maximum(np.maximum(t - (ys + 1), ys - b), 0)
    return float(np.hypot(dx, dy).min())


def _ink_gap_to_ns(S, m):
    """场景大字字形像素到「下一站」一行（.st-ns，三段都算）字形像素的最近距离。"""
    from scipy import ndimage
    n = _mask(S, "() => { document.querySelector('#st-ns').style.color = 'transparent'; for (const e of document.querySelectorAll('#st-ns *')) e.style.color = 'transparent'; }",
              "() => { document.querySelector('#st-ns').style.color = ''; for (const e of document.querySelectorAll('#st-ns *')) e.style.color = ''; }")
    assert n.sum() > 100, n.sum()                                       # 下一站真的画出来了
    return float(ndimage.distance_transform_edt(~m)[n].min())


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", LANGS5)
def test_scene_name_clear_of_kicker(env, real, w, h, lang):
    """评审 pr7d 2（5/5，连续两轮）：中文「大厅」的「大」顶到「客户端」组标签（960 / 1280 / 1440 zh，ink 1280 最重）；评审 pr8c（5/5）：1440 只隔 ~10px 还是挤。
    5 个尺寸 × 五种语言 × 三套主题 × 大厅 / BP 载入 / 远古龙（短名字最大字号、长名字缩字 / 两行）：大字字形像素到眉标盒 ≥ KICKER_CLEAR[w]（1440 = 16，其余按舞台高等比），
    大字字形到「下一站」字形 ≥ NS_CLEAR（大字不许为了躲眉标往下压）。
    眉标的 top 取 min(原来的位置, 大字盒顶 − 眉标高 30 − 3cqh)（960 档 − 2.8cqh；720 档定在花边下面 16px 不动）：只往上让，大字、色块、下一站都不动。
    反例：1280 zh 眉标放回原来的 6.25cqh、1440 zh 放回 PR-8a 的 − 14px、960 zh 放回 PR-8a 的 − 12px → 量得出 < KICKER_CLEAR；大字往下挪到顶下一站 → 量得出 < NS_CLEAR。"""
    S = SK.Stage(env, look="poster", w=w, h=h, motion="off", lang=lang)
    S.polls(2)
    assert abs(S.js("() => document.querySelector('#stage').getBoundingClientRect().height") - KICKER_STAGE_H[w]) < 3     # 门槛按这个舞台高算的（en / es 顶栏高 2px，门槛差 < .1px）
    thr = KICKER_CLEAR[w]
    got, ns = [], []
    for sc in ("lobby", "champ_select", "elder_dragon"):
        if sc != "lobby":
            SZ._goto(S, sc)
        for th in THEMES:
            _theme(S, th)
            _frame(S)
            m = _name_mask(S)
            got.append((sc, th, round(_ink_gap_to_eb(S, m), 1)))
            ns.append((sc, th, round(_ink_gap_to_ns(S, m), 1)))
    assert min(g for _, _, g in got) >= thr, (thr, sorted(got, key=lambda x: x[2])[:4])
    assert min(g for _, _, g in ns) >= NS_CLEAR, sorted(ns, key=lambda x: x[2])[:4]
    old = {(1280, "zh"): "6.25cqh", (1440, "zh"): "min(6.25cqh, calc(11.7cqh - 30px - 14px))", (960, "zh"): "min(4.8cqh, calc(11.7cqh - 30px - 12px))"}.get((w, lang))
    if old:
        SZ._goto(S, "lobby")
        _theme(S, "ink")
        S.js("(v) => { document.querySelector('#st-eb').style.top = v; }", old)
        _frame(S)
        assert _ink_gap_to_eb(S) < thr, "反例：眉标放回 " + old + " 应该量得出 < " + str(thr)
        S.js("() => { document.querySelector('#st-eb').style.top = ''; }")
        _frame(S)
        assert _ink_gap_to_eb(S) >= thr
        S.js("() => { document.querySelector('#st-name').style.translate = '0 20px'; }")
        _frame(S)
        assert _ink_gap_to_ns(S, _name_mask(S)) < NS_CLEAR, "反例：大字往下挪 20px 应该量得出压到下一站"
        S.js("() => { document.querySelector('#st-name').style.translate = ''; }")
    assert S.P.errs == []
    S.close()
