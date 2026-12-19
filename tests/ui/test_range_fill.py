"""设置里的百分比滑条：填充的终点必须对在滑块圆点中心。

2026-12-19 George 2.3.0 真机截图：「小窗不透明度」85% 时，白色填充越过了圆点，右边还多出一段亮条。
根因：rngCtl 把 --p 设成数值本身（85%），但这一条的 min 是 40，圆点实际在 (85-40)/(100-40)=75% 处；
另外 WebKit 的圆点中心在 8px + (宽-16px)×比例，不是宽×比例。修法：按 min..max 算比例，CSS 按圆点半径对齐。
这里扫每个分区里所有 .rng 滑条，各设几个值，量填充终点和圆点中心的距离。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

# 对第 i 条滑条设值 v（触发 input），返回 min、当前值和 rngCtl 写下的 --pf（填充比例）
MEASURE = """([i, v]) => {
  const r = document.querySelectorAll('#setbody .rng input')[i];
  if (!r || !r.offsetParent) return null;
  r.value = v; r.dispatchEvent(new Event('input', {bubbles: true}));
  return {min: +r.min, value: +r.value, pf: +getComputedStyle(r.parentElement).getPropertyValue('--pf')};
}"""


THEMES = ["", "ink", "blue-white"]       # R-007 PR A：三套主题各验一遍（蓝白有自己的 .rng input 规则，必须用同样的 --pf 终点）


def themed(env, theme):
    P = TS.page(env, motion="off")
    P.js("(v) => THEME.apply(v, {instant: true})", theme)
    return P


@pytest.mark.parametrize("theme", THEMES)
def test_range_fill_ratio_uses_min_and_max(env, theme):
    P = themed(env, theme)
    checked = 0
    for sec in P.js("() => SECS"):
        TS.open_sec(P, sec)
        n = P.js("() => document.querySelectorAll('#setbody .rng input').length")
        for i in range(n):
            for v in (40, 55, 85, 100):
                r = P.js(MEASURE, [i, v])
                if r is None:
                    continue
                lo = r["min"]
                if r["value"] < lo:
                    continue
                want = (r["value"] - lo) / (100 - lo)
                assert abs(r["pf"] - want) < 1e-6, (sec, i, v, r)
                checked += 1
    assert checked >= 8, checked          # 至少 音乐音量、小窗不透明度、语音音量 三条
    assert not P.errs
    P.close()


# ---------------- 像素实量（PM review：不许拿产品公式去验产品公式） ----------------
# 只靠截图：① 测试专用样式把圆点（连同光晕）藏掉，截滑条元素，沿轨道竖直中线找「填充色 → 轨道色」的分界；
# ② 圆点显示 / 隐藏各截一张同一区域的图，两张图的差就是圆点本身，按差值加权求质心 = 圆点中心。两边都不读 --pf、不套公式。
HIDE_THUMB = "#setbody .rng input::-webkit-slider-thumb{opacity:0 !important;box-shadow:none !important}"


def _png(b):
    import io
    from PIL import Image
    return Image.open(io.BytesIO(b)).convert("RGB")


def _d(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** .5


def _set(P, i, v):
    """第 i 条滑条设成 v（触发 input），返回它在视口里的盒子；滑条不在可见分区里就返回 None。"""
    return P.js("""([i, v]) => {
      const r = document.querySelectorAll('#setbody .rng input')[i];
      if (!r || !r.offsetParent) return null;
      r.value = v; r.dispatchEvent(new Event('input', {bubbles: true}));
      r.scrollIntoView({block: 'center'});
      const b = r.getBoundingClientRect();
      return {min: +r.min, max: +r.max, value: +r.value, x: b.x, y: b.y, w: b.width, h: b.height};
    }""", [i, v])


def _fill_end(P, i, ref, dpr):
    """圆点藏起来时，中线那一行每个像素按「离填充色 L / 轨道色 R 的远近」折成填充覆盖率，加起来 = 填充终点（CSS px，含抗锯齿的亚像素）。"""
    L, R = ref
    img = _png(P.p.locator("#setbody .rng input").nth(i).screenshot(animations="disabled"))
    y = img.height // 2
    cov = 0.0
    for x in range(img.width):
        c = img.getpixel((x, y))
        dl, dr = _d(c, L), _d(c, R)
        cov += dr / (dl + dr) if dl + dr else 1.0
    return cov / dpr


def _thumb_center(P, box, dpr):
    """同一块区域：圆点显示 / 隐藏各截一张，差值加权质心的 x（CSS px，相对滑条左边）。"""
    pad = 24
    clip = {"x": box["x"] - pad, "y": box["y"] + box["h"] / 2 - 14, "width": box["w"] + 2 * pad, "height": 28}
    P.js("() => document.getElementById('__t_hide').disabled = true")
    on = _png(P.p.screenshot(clip=clip, animations="disabled"))
    P.js("() => document.getElementById('__t_hide').disabled = false")
    off = _png(P.p.screenshot(clip=clip, animations="disabled"))
    sw = sx = 0.0
    for yy in range(on.height):
        for x in range(on.width):
            d = _d(on.getpixel((x, yy)), off.getpixel((x, yy)))
            if d > 40:                       # 只要圆点本体（白盘 + 描边），淡光晕不进质心
                sw += d
                sx += d * x
    assert sw > 0, "截图里没找到圆点"
    return (sx / sw) / dpr - pad


@pytest.mark.parametrize("dpr", [1, 2])
@pytest.mark.parametrize("theme", THEMES)
def test_slider_fill_ends_at_thumb_center_pixels(env, theme, dpr):
    """在真实像素上量：每个百分比滑条（min=40 的小窗不透明度 + min=0 的音量类），填充色结束的位置 = 圆点中心（±2px）。"""
    P = TS.page(env, motion="off", dpr=dpr)
    if theme:
        P.js("(v) => THEME.apply(v, {instant: true})", theme)
    P.js("(css) => { const s = document.createElement('style'); s.id = '__t_hide'; s.textContent = css; document.head.append(s); }", HIDE_THUMB)
    seen, bad = {}, []
    for sec in P.js("() => SECS"):
        TS.open_sec(P, sec)
        n = P.js("() => document.querySelectorAll('#setbody .rng input').length")
        for i in range(n):
            box = _set(P, i, 50)
            if box is None:
                continue
            lo, hi = box["min"], box["max"]
            # 参考色：取中间值，两头一定一头是填充、一头是轨道（新旧代码都成立），各取中线上离圆角 3px 的像素
            _set(P, i, (lo + hi) // 2)
            img = _png(P.p.locator("#setbody .rng input").nth(i).screenshot(animations="disabled"))
            y = img.height // 2
            ref = (img.getpixel((3 * dpr, y)), img.getpixel((img.width - 1 - 3 * dpr, y)))
            assert _d(*ref) > 20, (sec, i, ref)            # 填充色和轨道色要分得开，否则分界量不出来
            vals = (40, 85, 100) if lo == 40 else (0, 50, 100)
            for v in vals:
                box = _set(P, i, v)
                end = _fill_end(P, i, ref, dpr)
                ctr = _thumb_center(P, box, dpr)
                seen[(sec, i, lo)] = True
                if abs(end - ctr) > 2:
                    bad.append({"sec": sec, "i": i, "min": lo, "v": v, "fill_end": round(end, 2), "thumb": round(ctr, 2), "w": box["w"]})
    assert not bad, bad
    mins = {k[2] for k in seen}
    assert 40 in mins, "没找到 min=40 的「小窗不透明度」滑条"
    assert 0 in mins, "没找到 min=0 的滑条"
    assert not P.errs
    P.close()
