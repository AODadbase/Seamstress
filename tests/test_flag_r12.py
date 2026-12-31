"""[refresh r12] 单项变体（对 r11 基线，不再对 r8）的守门（只用 PIL）。

每一项 = r11 + 只改一处，并且画布上和 r11 的差别只落在这一项声明的区域里：
- v1：头部下沿没有暗带（没有 2u 暗线、没有 8u 旗底缝；负局横幅没有底部暗档）。只改 y ∈ [起点, 第 1 名通栏上沿]。
- v2a：第 1 名金框四边等宽（外描边）。v2b：金框是内描边（外形不变）。框色 = r11 的衬布色。只改通栏 ∪ r11 的错位衬布。
- v3：并列「=N」的等号更粗、对齐数字中线、和数字之间留空；整格宽度不变。只改名次那一列；没有并列的卡和 r11 逐字节相同。
- u2fix：右栏一整块垫布，曲线 / 雷达的几何和 r11 一样，卡高不变。只改垫布那一块。"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PIL = pytest.importorskip("PIL")

from test_flag_r11 import _card, _px, _near, _tie1, CASES, ZH15, EN34, P8, UNITS as R11_UNITS  # noqa: E402
from seamstress import report_flag as RF  # noqa: E402

UNITS = ("v1", "v2a", "v2b", "v3", "u2fix")


def _unscore(rows):
    r = [x for x in rows if x["mine"]][-1]
    r.update(scored=False, trank=None, title="", comment="")


def _bbox_u(a, b):
    """两张卡画布（量化前）的差别框（u）；None = 逐像素相同。"""
    from PIL import ImageChops
    assert a.img.size == b.img.size
    bb = ImageChops.difference(a.img.convert("RGB"), b.img.convert("RGB")).getbbox()
    return tuple(v / a.k for v in bb) if bb else None


def _inside(bb, box, tol=.2):
    return bb is not None and bb[0] >= box[0] - tol and bb[1] >= box[1] - tol and bb[2] <= box[2] + tol and bb[3] <= box[3] + tol


# ---------------------------------------------------------------- 开关
def test_r12_plumbing():
    for t in UNITS:
        assert RF.FlagSkin(None, "r8", "A", "game", t).tweak == t
        F = {"tweak": t}
        assert RF._tw(F, "r9a") and RF._tw(F, "r9c") and RF._tw(F, "r11") and RF._tw(F, t)
        assert not RF._tw(F, "r9b") and not RF._tw(F, "r10")
        assert not any(RF._tw(F, o) for o in UNITS + R11_UNITS if o != t)      # 一次只开一项（u2fix 不顺带开 u2）
        assert not RF._tw({"tweak": t, "dia": True}, t)                         # 钻石卡不进单项
    for t in ("r11", "r10", "r10p", "r9a", "") + R11_UNITS:
        assert not any(RF._tw({"tweak": t}, o) for o in UNITS)                  # 旧变体一处都不碰


# ---------------------------------------------------------------- v1
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_v1_no_dark_band_under_banner(rep, lang, roast, monkeypatch):
    monkeypatch.setattr(RF, "HERO_GROW", 0)          # 只量 v1 这一项：有称号 + 两行短评的通栏加高另测（test_r13_hero_comment）
    cv, _, _ = _card(rep, lang, roast, "v1")
    base, _, _ = _card(rep, lang, roast)
    F, H = cv.flag, cv.flag["H"]
    yh = F["hero"][1]
    assert yh == H + RF.HERO_GAP and F["hero"] == base.flag["hero"]
    lose = F["lose"]
    bands = RF.R9A["lose_bands"] if lose else RF.R8["win_bands"]
    rule = RF.R9A["lose_rule"] if lose else RF.R8["win_rule"]
    floor = bands[1][1] if lose else bands[2][1]                 # 负：布面色一直铺到底；胜：金的背光档一直铺到底
    for x in (3.0, 546.0):                                       # 通栏两侧的边距（字、字标都不到）
        for y in (H - 1.5, H - .5, H + 1, H + 4, yh - .5):
            assert _near(_px(cv, x, y), floor, 3), (x, y)        # 没有暗线，没有旗底缝
        assert _near(_px(base, x, H - 1), rule, 3) and _near(_px(base, x, H + 4), P8["ground"], 3)   # r11 这里是暗带
    if lose:
        assert _near(_px(cv, 3.0, H - 15), bands[1][1], 3) and _near(_px(base, 3.0, H - 15), bands[2][1], 3)
    assert _near(_px(cv, 3.0, yh + 2), P8["ground"], 3)          # 通栏上沿以下照旧
    bb = _bbox_u(cv, base)
    assert _inside(bb, F["v1"]) and bb[1] >= (H * .8 - .5 if lose else H - 2.1)


# ---------------------------------------------------------------- v2
@pytest.mark.parametrize("tw", ["v2a", "v2b"])
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_v2_gold_frame_on_all_four_sides(tw, rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, tw)
    base, _, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    assert F["hero"] == base.flag["hero"] and F["rows"] == base.flag["rows"]
    lining = F["lining"]
    assert lining == base.flag["lining"]                          # 框色 = r11 的衬布色（胜暖金 / 负 r9a 暗藏青）
    o = RF.R12["frame"]
    ym, xm = (y0 + y1) / 2, 300.0
    if tw == "v2a":
        assert F["frame"] == (x0 - o, y0 - o, x1 + o, y1 + o)
        ring = [(x0 - o / 2, ym), (x1 + o / 2, ym), (xm, y0 - o / 2), (xm, y1 + o / 2)]
        out = [(x0 - o - .5, ym), (x1 + o + .5, ym), (xm, y1 + o + .5)]
        inner = [(x1 - .5, ym), (xm, y0 + .5), (xm, y1 - .5)]
    else:
        assert F["frame"] == (x0, y0, x1, y1)
        ring = [(x0 + o / 2, ym), (x1 - o / 2, ym), (xm, y0 + o / 2), (xm, y1 - o / 2)]
        out = [(x1 + 1.5, ym), (xm, y1 + 2)]                      # 外面没有错位衬布了
        inner = [(x1 - o - .5, ym), (xm, y0 + o + .5), (xm, y1 - o - .5)]
        assert not _near(_px(cv, x0 + o + 2, ym), lining, 6)      # 身份色左缘挪进框里：框里第一格不是框色
    for p in ring:
        assert _near(_px(cv, *p), lining, 3), p                   # 四边都是框
    for p in out:
        assert not _near(_px(cv, *p), lining, 6), p
    for p in inner:
        assert _near(_px(cv, *p), P8["patch"], 3), p
    assert _near(_px(base, x1 + 1.5, ym), lining, 3) and not _near(_px(base, x0 + 1, ym), lining, 6)   # r11 只有右、下两边
    bb = _bbox_u(cv, base)
    assert _inside(bb, (min(x0 - o, x0), min(y0 - o, y0), x1 + 3, y1 + 4))


# ---------------------------------------------------------------- v3
@pytest.mark.parametrize("lang,roast,mut,rk", [("zh", ZH15, None, 2), ("en", EN34, None, 2), ("zh", ZH15, _tie1, 1)])
def test_v3_heavier_equals(lang, roast, mut, rk):
    cv, _, _ = _card("lose", lang, roast, "v3", mut=mut)
    base, _, _ = _card("lose", lang, roast, mut=mut)
    F = cv.flag
    assert F["tied"] == [rk] and cv.rank_label({"rank": rk}) == f"={rk}"     # 写法照 r11（rank_draw 接管画法）
    eqs = F["v3_eq"]
    assert len(eqs) == 2 and all(e["rank"] == rk for e in eqs)
    E = RF.R12["eq"]
    for e in eqs:
        u, cy = e["u"], e["cy"]
        (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = e["bars"]
        assert abs((ay0 + by1) / 2 - cy) < .02                     # 两杠的中线 = 数字墨迹中线
        assert by0 - ay1 == pytest.approx(u * E["sep"], abs=.02) and ay1 - ay0 == pytest.approx(u * E["t"], abs=.02)
        assert u * E["t"] > u * .11                                # 比字体自带的等号（0.11 字号）粗
        mid = _px(cv, e["digit_x"] - u * E["gap"] - u * E["w"] / 2, (ay0 + ay1) / 2)
        assert sum(mid) > sum(P8["patch"]) + 150                  # 杠是实心的亮色
        xl = e["digit_x"] - u * E["gap"] - u * E["w"]
        for y in (ay0 + .3, (ay0 + ay1) / 2, (by0 + by1) / 2, by1 - .3):   # 等号和数字之间留了空：杠尾到数字之间是暗的
            xa = xl + u * E["w"] + E["slant"] * (cy - y) + .8
            xs_ = [xa + i * .25 for i in range(int((e["digit_x"] - .4 - xa) / .25) + 1)]
            assert len(xs_) >= 4 and all(sum(_px(cv, x, y)) < sum(mid) - 150 for x in xs_), y
    bb = _bbox_u(cv, base)
    ys = [e["cy"] for e in eqs]
    assert _inside(bb, (8, min(ys) - 20, 44, max(ys) + 20))       # 只改名次那一列


@pytest.mark.parametrize("rep,lang,roast", [("win", "zh", ""), ("win", "en", "")])
def test_v3_without_tie_is_base(rep, lang, roast):
    assert _card(rep, lang, roast, "v3")[2] == _card(rep, lang, roast)[2]


# ---------------------------------------------------------------- u2fix
@pytest.mark.parametrize("rep,lang,roast,mut", [c + (None,) for c in CASES] + [("win", "zh", "", _unscore)])
def test_u2fix_panel_keeps_r11_geometry(rep, lang, roast, mut):
    cv, info, _ = _card(rep, lang, roast, "u2fix", mut=mut)
    base, binfo, _ = _card(rep, lang, roast, mut=mut)
    F = cv.flag
    px0, py0, px1, py1 = F["panel"]
    rows = F["rows"]
    assert px0 == max(r[2] for r in rows) + RF.R9C["gutter"] and px1 == F["hero"][2] and py0 == rows[0][1]
    assert py1 >= max(r[3] for r in rows)
    assert info["h"] == binfo["h"]                                # 卡高不变（u2 没计分那张 +6u）
    assert py1 <= info["h"] - RF.R12["foot_min"] + .01
    assert cv.radar["geo"] == base.radar["geo"] and cv.radar["box"] == base.radar["box"]   # 雷达大小、位置、图例宽和 r11 一样
    assert _near(_px(cv, px1 - 3, py0 + 60), P8["strip"]) and _near(_px(base, px1 - 3, py0 + 60), P8["ground"])
    assert _near(_px(cv, px1 - 3, py0 + .4), P8["strip"])         # 没有受光线
    bb = _bbox_u(cv, base)
    assert _inside(bb, F["panel"])                                # 只改垫布那一块


def test_u2fix_curve_same_as_r11_text_positions():
    """曲线那一段的字（标题、刻度、事件）和 r11 同一位置：差别像素只是底色，掩掉底色以后两张一样。"""
    from PIL import ImageChops
    cv, _, _ = _card("lose", "zh", ZH15, "u2fix")
    base, _, _ = _card("lose", "zh", ZH15)
    k = cv.k
    px0, py0, px1, _ = cv.flag["panel"]
    box = tuple(round(v * k) for v in (px0, py0, px1, py0 + 200))
    a = cv.img.crop(box).convert("L").point(lambda v: 255 if v > 110 else 0)   # 亮的字和线（两种底色都暗于 110）
    b = base.img.crop(box).convert("L").point(lambda v: 255 if v > 110 else 0)
    d = ImageChops.difference(a, b)
    assert d.width * d.height - d.histogram()[0] < d.width * d.height * .002
