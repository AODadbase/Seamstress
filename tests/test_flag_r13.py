"""[refresh r13] 合成稿 r13 = r11 基线 + v1 + v2a（只在胜局）+ u2fix，以及可选单项 v3b（只加粗等号）的守门（只用 PIL）。

- 胜局：第 1 名金框四边一样粗（3u），四个外角都是直角；框的上边和横幅对接（横幅只铺到框外沿上边），框色和横幅底部那一档分得开；
  字标墨迹底边在框外沿上边之上至少 3u；横幅下沿没有暗带。
- 负局：没有金框（衬布照 r11 一笔不差），没有暗带（= v1），右栏垫布（= u2fix）；整张卡 = v1 的那一段 + u2fix 的那一块 + 其余 r11。
- 胜负：右栏曲线 / 雷达几何和 r11 一样，卡高一样；画布上和 r11 的差别只在声明的区域里。
- v3b：等号两道杠上下加厚，杠长、左右端、位置不变；只改名次那一列；没有并列的卡和 r11 逐字节相同。"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PIL = pytest.importorskip("PIL")

from test_flag_r11 import _card, _px, _near, _tie1, CASES, ZH15, EN34, P8, UNITS as R11_UNITS  # noqa: E402
from test_flag_r12 import UNITS as R12_UNITS, _unscore  # noqa: E402
from seamstress import report_flag as RF  # noqa: E402

WIN = [c for c in CASES if c[0] == "win"]
LOSE = [c for c in CASES if c[0] == "lose"]


def _diff_mask(a, b):
    from PIL import ImageChops
    assert a.img.size == b.img.size
    return ImageChops.difference(a.img.convert("RGB"), b.img.convert("RGB")).convert("L").point(lambda v: 255 if v else 0)


def _outside(a, b, boxes):
    """抹掉 boxes（u）以后，两张画布还剩的差别框（None = 只在这些区域里不同）。"""
    from PIL import ImageDraw
    m = _diff_mask(a, b)
    d = ImageDraw.Draw(m)
    k = a.k
    for x0, y0, x1, y1 in boxes:
        d.rectangle([x0 * k - 1, y0 * k - 1, x1 * k + 1, y1 * k + 1], fill=0)
    return m.getbbox()


def _run(cv, x, y, dx, dy, col, tol=6, limit=20.0, step=None):
    """从 (x, y) 沿 (dx, dy) 一像素一像素走，数连续是 col 的长度（u）。"""
    step = step or 1 / cv.k
    n = 0
    while n * step < limit and _near(_px_raw(cv, x + dx * n * step, y + dy * n * step), col, tol):
        n += 1
    return n * step


def _px_raw(cv, x, y):
    return cv.img.getpixel((int(x * cv.k), int(y * cv.k)))[:3]


# ---------------------------------------------------------------- 开关
def test_r13_plumbing():
    assert RF.FlagSkin(None, "r8", "A", "game", "r13").tweak == "r13"
    assert RF.FlagSkin(None, "r8", "A", "game", "v3b").tweak == "v3b"
    assert RF.FlagSkin(None, "r8", "A", "flat", "r13").tweak == ""          # 只配 game 画法
    for lose in (False, True):
        F = {"tweak": "r13", "lose": lose}
        for on in ("r9a", "r9c", "r11", "v1", "u2fix"):
            assert RF._tw(F, on), on
        assert RF._tw(F, "v2a") is (not lose)                              # 金框只在胜局
        for off in ("r9b", "r10", "r10p", "v2b", "v3", "v3b", "u2") + R11_UNITS:
            assert not RF._tw(F, off), off
        assert not any(RF._tw(dict(F, dia=True), o) for o in ("v1", "v2a", "u2fix", "r13"))   # 钻石卡不进
    F = {"tweak": "v3b", "lose": True}
    assert RF._tw(F, "v3b") and RF._tw(F, "r11") and not any(RF._tw(F, o) for o in R12_UNITS + R11_UNITS)
    assert not RF._tw(dict(F, dia=True), "v3b")
    for t in ("r11", "r10", "r10p", "r9a", "") + R11_UNITS + R12_UNITS:   # 旧变体一处都不碰
        assert not RF._tw({"tweak": t}, "r13") and not RF._tw({"tweak": t}, "v3b")
        if t in R12_UNITS:
            assert RF._r13_seat({"tweak": t, "lose": False}) == 0.0


# ---------------------------------------------------------------- 胜局：金框四边等宽，和横幅对接
@pytest.mark.parametrize("rep,lang,roast", WIN)
def test_r13_win_frame_even_four_sides(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, "r13")
    base, _, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    o = RF.R12["frame"]
    assert F["hero"] == base.flag["hero"] and F["rows"] == base.flag["rows"]
    assert F["frame"] == (x0 - o, y0 - o, x1 + o, y1 + o)
    col = RF.R13["frame_win"]
    assert F["lining"] == col
    ym, xm = (y0 + y1) / 2, 420.0                                       # xm 避开斜亮带（约 275–320u）和字
    # 四边量出来都是 3u（± 1 像素），框外 / 框内都不是框色
    widths = {
        "top": _run(cv, xm, y0 - o, 0, 1, col),
        "bottom": _run(cv, xm, y1, 0, 1, col),
        "left": _run(cv, x0 - o, ym, 1, 0, col),
        "right": _run(cv, x1, ym, 1, 0, col),
    }
    for side, w_ in widths.items():
        assert abs(w_ - o) <= 1.01 / cv.k, (side, w_)
    assert max(widths.values()) - min(widths.values()) <= 1.01 / cv.k
    for p in [(x0 - o - .5, ym), (x1 + o + .5, ym), (xm, y1 + o + .5), (xm, y0 - o - .5)]:
        assert not _near(_px(cv, *p), col, 6), p
    for p in [(x0 + 6, y0 + .5), (xm, y0 + .5), (xm, y1 - .5), (x1 - .5, ym)]:
        assert _near(_px(cv, *p), P8["patch"], 3), p
    # 四个外角：角内是框色，角外（上 / 左、上 / 右）不是横幅，是旗底（横幅只铺到框外沿上边，不从两侧包下来）
    for cx, sx in ((x0 - o, 1), (x1 + o, -1)):
        assert _near(_px_raw(cv, cx + sx * .5, y0 - o + .5), col, 6)
        assert _near(_px_raw(cv, cx - sx * 1.5, y0 - o + 1.5), P8["ground"], 6)
        assert _near(_px_raw(cv, cx - sx * 1.5, y1 + o - .5), P8["ground"], 6)
    # 框的上边和横幅对接：紧挨着框上边的那一行是横幅背光档，框色和它分得开（亮一档）
    floor = RF.R8["win_bands"][2][1]
    assert _near(_px_raw(cv, xm, y0 - o - .2), floor, 3)
    assert sum(col) - sum(floor) >= 50 and max(abs(a - b) for a, b in zip(col, floor)) >= 24


@pytest.mark.parametrize("rep,lang,roast", WIN)
def test_r13_win_no_dark_band_and_mark_clear(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, "r13")
    base, _, _ = _card(rep, lang, roast)
    F, H = cv.flag, cv.flag["H"]
    x0, y0, x1, y1 = F["hero"]
    o = RF.R12["frame"]
    floor = RF.R8["win_bands"][2][1]
    top = y0 - o
    for x in (3.0, 200.0, 420.0, 546.0):
        y = H - 2.0
        while y < top - .2:                                              # 横幅下沿到框外沿上边：一路都是背光金，没有暗线 / 暗缝
            assert _near(_px_raw(cv, x, y), floor, 3), (x, y)
            y += .25
    assert _near(_px(base, 3.0, H - 1), RF.R8["win_rule"], 3)           # r11 这里是暗带
    assert F["v1"][3] == pytest.approx(top)
    # 字标墨迹（含描边和厚度）底边在框外沿上边之上至少 3u；信息条跟着字标基线一起走
    bx = F["mark_box"]
    assert RF.R13["mark_gap"] >= 3.0 and bx[3] <= top - 3.0 + .01           # 3u = 框宽（写死：改常数也要变红）
    m, mb = cv.mark, base.mark
    lift = (mb["pos"][1] - m["pos"][1]) / cv.k
    assert lift >= 0 and F["base_y"] == pytest.approx(base.flag["base_y"] - lift, abs=.01)
    assert bx[1] >= RF.R10["mark_top"] - .01                            # 上面也没顶到横幅顶的受光档


@pytest.mark.parametrize("rep,lang,roast", WIN)
def test_r13_win_diff_only_in_declared_regions(rep, lang, roast):
    cv, info, _ = _card(rep, lang, roast, "r13")
    base, binfo, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    o = RF.R12["frame"]
    H = F["H"]
    assert info["h"] == binfo["h"]
    regions = [(0, 0, 550, H + RF.HERO_GAP), (x0 - o, y0 - o, x1 + o, y1 + 4), F["panel"]]
    assert _outside(cv, base, regions) is None
    # 通栏里面（框以内）一笔不差：字、维度条、身份色左缘都和 r11 一样
    assert _outside(cv, base, [(0, 0, 550, y0), (0, y1, 550, cv.h), (0, 0, x0, cv.h), (x1, 0, 550, cv.h)]) is None


# ---------------------------------------------------------------- 负局：没有框，= v1 + u2fix
@pytest.mark.parametrize("rep,lang,roast", LOSE)
def test_r13_lose_no_frame_keeps_r11_lining(rep, lang, roast, monkeypatch):
    monkeypatch.setattr(RF, "HERO_GROW", 0)          # 拼装关系（= r11 衬布）：通栏加高（只有 v1 才有）另测，见 test_r13_hero_comment
    cv, info, _ = _card(rep, lang, roast, "r13")
    base, binfo, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    assert "frame" not in F and F["lining"] == base.flag["lining"] == RF.R9A["lining_lose"]
    ym = (y0 + y1) / 2
    assert _near(_px(cv, x0 - 1.5, ym), P8["ground"], 3) and _near(_px(cv, 300, y1 + 3.5), F["lining"], 3)
    assert _near(_px(cv, x1 + 1.5, ym), F["lining"], 3)                  # r11 的错位衬布：右 3u、下 4u
    # 通栏 + 衬布这一段（通栏上沿到第 2 名之前）和 r11 逐像素相同
    from PIL import ImageChops
    k = cv.k
    box = (0, round(y0 * k), cv.img.width, round((y1 + 4) * k))
    assert ImageChops.difference(cv.img.crop(box).convert("RGB"), base.img.crop(box).convert("RGB")).getbbox() is None
    assert info["h"] == binfo["h"]


@pytest.mark.parametrize("rep,lang,roast", LOSE)
def test_r13_lose_is_v1_plus_u2fix(rep, lang, roast, monkeypatch):
    """负局 r13 = v1 那一段 + u2fix 那一块 + 其余 r11，逐像素（通栏加高关掉：它只在 v1 上有，另测）。"""
    monkeypatch.setattr(RF, "HERO_GROW", 0)
    from PIL import ImageChops
    cv, _, _ = _card(rep, lang, roast, "r13")
    v1, _, _ = _card(rep, lang, roast, "v1")
    u2, _, _ = _card(rep, lang, roast, "u2fix")
    base, _, _ = _card(rep, lang, roast)
    F, H = cv.flag, cv.flag["H"]
    yh = F["hero"][1]
    assert F["v1"] == v1.flag["v1"] and F["panel"] == u2.flag["panel"]
    k = cv.k
    img = base.img.copy()
    b1 = (0, round(F["v1"][1] * k), img.width, round(yh * k))
    img.paste(v1.img.crop(b1), b1[:2])
    b2 = tuple(round(v * k) for v in F["panel"][:2]) + (round(F["panel"][2] * k), img.height)
    img.paste(u2.img.crop(b2), b2[:2])
    assert ImageChops.difference(img.convert("RGB"), cv.img.convert("RGB")).getbbox() is None
    floor = RF.R9A["lose_bands"][1][1]
    for x in (3.0, 546.0):                                               # 没有暗带：负局布面色一直铺到通栏上沿
        for y in (H * .8 + 1, H - 1.5, H + 1, yh - .5):
            assert _near(_px(cv, x, y), floor, 3), (x, y)


# ---------------------------------------------------------------- 胜负：右栏几何照 r11（u2fix）
@pytest.mark.parametrize("rep,lang,roast,mut", [c + (None,) for c in CASES] + [("win", "zh", "", _unscore)])
def test_r13_panel_geometry_equals_r11(rep, lang, roast, mut):
    cv, info, _ = _card(rep, lang, roast, "r13", mut=mut)
    base, binfo, _ = _card(rep, lang, roast, mut=mut)
    u2, _, _ = _card(rep, lang, roast, "u2fix", mut=mut)
    F = cv.flag
    assert info["h"] == binfo["h"]
    assert cv.radar["geo"] == base.radar["geo"] and cv.radar["box"] == base.radar["box"]
    assert F["panel"] == u2.flag["panel"]
    px0, py0, px1, py1 = F["panel"]
    assert px0 == max(r[2] for r in F["rows"]) + RF.R9C["gutter"] and px1 == F["hero"][2] and py0 == F["rows"][0][1]
    assert py1 <= info["h"] - RF.R12["foot_min"] + .01
    from PIL import ImageChops
    k = cv.k
    box = tuple(round(v * k) for v in (px0, py0, px1, py0 + 200))      # 曲线那一段：亮的字和线和 r11 同一位置
    a = cv.img.crop(box).convert("L").point(lambda v: 255 if v > 110 else 0)
    b = base.img.crop(box).convert("L").point(lambda v: 255 if v > 110 else 0)
    d = ImageChops.difference(a, b)
    assert d.width * d.height - d.histogram()[0] < d.width * d.height * .002


def test_r13_tie_and_unscored_heights():
    for kw in ({"mut": _tie1}, {"mut": _unscore}):
        rep = "lose" if kw["mut"] is _tie1 else "win"
        roast = ZH15 if rep == "lose" else ""
        assert _card(rep, "zh", roast, "r13", **kw)[1]["h"] == _card(rep, "zh", roast, **kw)[1]["h"]


# ---------------------------------------------------------------- v3b（可选单项）
def _eq_rows(cv, e, col):
    """等号那一格里，x = 杠中间这一列上亮着的行（像素 y 集合）。"""
    x0, ya, x1, yb = e["ink_r11"]
    xs = round(((x0 + x1) / 2) * cv.k)
    ys = range(round((ya - 3) * cv.k), round((yb + 3) * cv.k))
    return [y for y in ys if sum(cv.img.getpixel((xs, y))[:3]) > sum(col) - 120]


def _cols(cv, e, col):
    x0, ya, x1, yb = e["ink_r11"]
    ys = range(round(ya * cv.k), round(yb * cv.k))
    out = [x for x in range(round((x0 - 3) * cv.k), round((x1 - .5) * cv.k))
           if any(sum(cv.img.getpixel((x, y))[:3]) > sum(col) - 120 for y in ys)]
    return out


@pytest.mark.parametrize("lang,roast,mut,rk", [("zh", ZH15, None, 2), ("en", EN34, None, 2), ("zh", ZH15, _tie1, 1)])
def test_v3b_bold_equals_only(lang, roast, mut, rk):
    cv, _, _ = _card("lose", lang, roast, "v3b", mut=mut)
    base, _, _ = _card("lose", lang, roast, mut=mut)
    F = cv.flag
    assert F["tied"] == [rk] and cv.rank_label({"rank": rk}) == f"={rk}"
    eqs = F["v3b_eq"]
    assert len(eqs) == 2
    for e in eqs:
        hero = e["u"] > 24
        lit = (200, 200, 200) if not hero else (180, 150, 80)         # 亮度门槛：行里名次是浅灰白，第 1 名是金
        a, b = _eq_rows(cv, e, lit), _eq_rows(base, e, lit)
        sw = round(e["sw_u"] * cv.k)
        assert len(a) >= len(b) + 2 * sw, (len(a), len(b), sw)       # 两道杠都加厚了（上下各 sw）
        assert len(a) - len(b) >= .02 * e["u"] * cv.k * 4 - 2, (len(a), len(b))   # 绝对量：两道杠各上下加厚 ≥ 0.02 字号（写死）
        assert min(a) <= min(b) - sw + 1 and max(a) >= max(b) + sw - 1
        assert len(a) < len(b) + 4 * sw + 3                            # 只加厚这么多，不是重画一套
        gaps_a = [y for y in range(min(a), max(a)) if y not in a]
        assert gaps_a, "两道杠中间还留着缝（仍是等号，不是一块）"
        ca, cb = _cols(cv, e, lit), _cols(base, e, lit)
        assert ca and cb and abs(min(ca) - min(cb)) <= 1 and abs(max(ca) - max(cb)) <= 1   # 左端（离身份色条）/ 右端（离数字）不变
    # 只改名次那一列（等号那一块）
    ys = [e["ink"][1] for e in eqs] + [e["ink"][3] for e in eqs]
    xs = [e["ink"][0] for e in eqs] + [e["ink"][2] for e in eqs]
    assert _outside(cv, base, [(min(xs), min(ys), max(xs), max(ys))]) is None
    hero = F["hero"]
    m = _diff_mask(cv, base).getbbox()
    assert m[0] / cv.k >= hero[0] + 4 + 1.5                              # 离身份色条（通栏左缘 4u 宽）至少 1.5u


@pytest.mark.parametrize("rep,lang,roast", [("win", "zh", ""), ("win", "en", "")])
def test_v3b_without_tie_is_base(rep, lang, roast):
    assert _card(rep, lang, roast, "v3b")[2] == _card(rep, lang, roast)[2]
