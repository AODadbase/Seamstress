"""[refresh r10] 整体感（FlagSkin(inner, "r8", "A", "game", "r10")）的守门（只用 PIL）。

r10 = r9a + r9b + r9c + 整体化：
- 第 1 名通栏压进横幅（横幅往下多铺 12u 托住通栏上沿），横幅下沿没有暗线，通栏下面没有错位的衬布；
- 字标（含描边和厚度）整块留在通栏上方 ≥ 6u；
- 第 1 名的名字竖线和第 2–5 名同一条；
- 右栏（领先曲线 + 雷达）是一整块垫布：和布带同色，左缘 = 布带右缘 + 栏距，右缘 = 通栏右缘，上下和布带对齐；
- 每块面上沿一道 1u 受光线（同一套光）；
- 动图逐帧重画雷达时框边不变。
r10p = r10 + 字标 / 横幅细节放轻（只动横幅里的东西，横幅以下和 r10 逐像素相同）。"""
from __future__ import annotations

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIL = pytest.importorskip("PIL")

import hof_identity as H  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts, report_flag as RF  # noqa: E402

ZH15 = "这把不是对面赢的，是你们送的。"
EN34 = "Five of you took turns misplaying."
P8 = RF.PALETTES["r8"]


def _card(rep, lang, roast="", tweak="r10", mut=None, motion=""):
    rp = TD.rep_of(rep)
    rows = TD.lose_tie(rep, H.rows_of(rp, [None] * 5, lang, None))  # 负局本队并列第 2（评分 v4 之后由夹具还原）
    if mut:
        mut(rows)
    head = dict(charts.head_from_report(rp, lang), roast=roast)
    curve = None if rp.mode in ("ARAM", "CHERRY") else H.P.curve_of(rp)
    got = {}
    framed = charts._framed

    def spy(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    charts._framed = spy
    try:
        info: dict = {}
        with TD.switch(False):
            png = charts.render_card(rows, head, lang, curve, "wide", info, comments=True, motion=motion,
                                     skin=RF.FlagSkin(None, "r8", "A", "game", tweak), **H.DIMS)
    finally:
        charts._framed = framed
    return got["cv"], info, png


def _px(cv, x, y):
    return cv.img.getpixel((round(x * cv.k), round(y * cv.k)))[:3]


def _near(a, b, tol=3):
    return all(abs(x - y) <= tol for x, y in zip(a[:3], b[:3]))


CASES = [("win", "zh", ""), ("win", "en", ""), ("lose", "zh", ZH15), ("lose", "en", EN34)]


# ---------------------------------------------------------------- 开关
def test_tweak_plumbing():
    assert RF.FlagSkin(None, "r8", "A", "game", "r10").tweak == "r10"
    assert RF.FlagSkin(None, "r8", "A", "game", "r10p").tweak == "r10p"
    assert RF.FlagSkin(None, "live", "A", "bevel", "r10").tweak == ""          # 只配 game 画法
    F = {"tweak": "r10"}
    assert all(RF._tw(F, t) for t in ("r9a", "r9b", "r9c", "r10")) and not RF._tw(F, "r10p")
    assert RF._tw({"tweak": "r10p"}, "r10p") and RF._tw({"tweak": "r10p"}, "r10")
    assert not RF._tw({"tweak": "r9a"}, "r10") and not RF._tw({"tweak": "r9a"}, "r9b")
    assert not RF._tw({"tweak": "r10", "dia": True}, "r10")                    # 钻石卡不进整体化
    assert RF._tw({"tweak": "r10", "dia": True}, "r9a")


def test_r10_includes_r9abc():
    cv, info, _ = _card("lose", "zh", ZH15)
    F = cv.flag
    assert _near(_px(cv, 545, 60), RF.R9A["stage_lose"])                       # r9a：负局横幅 = 暗藏青
    assert F["tied"] == [2] and F.get("tie_tags")                              # r9b：并列小字
    assert cv.rank_label([r for r in cv.team_rows if r["rank"] == 2][0]) is None
    x0, y0, x1, y1 = F["swatch"]                                               # r9c：雷达垫布在网格上
    assert x1 == F["hero"][2] and any(abs(r[1] - y0) < .01 for r in F["rows"])
    assert info["h"] <= 720


# ---------------------------------------------------------------- 横幅 + 第 1 名通栏 = 一块
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_hero_straddles_the_banner(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast)
    F = cv.flag
    hx0, hy0, hx1, hy1 = F["hero"]
    bx0, by0, bx1, by1 = F["banner"]
    assert hy0 < by1 and by1 - hy0 == RF.R10["over"]                           # 通栏上沿压进横幅 12u
    lose = rep == "lose"
    bottom = (RF.R9A["lose_bands"] if lose else RF.R8["win_bands"])[-1][1]
    for y in (hy0 + 1, by1 - 1, F["H"] - 1, F["H"] - 2.5):                    # 通栏两侧露出来的是横幅（没有旗底缝、没有暗线）
        assert _near(_px(cv, 4, y), bottom), (y, _px(cv, 4, y))
        assert _near(_px(cv, cv.w - 4, y), bottom)
    assert _near(_px(cv, 4, by1 + 2), P8["ground"])                           # 横幅下沿以下是旗底
    assert _near(_px(cv, hx1 + 2, hy1 + 2), P8["ground"])                     # 没有错位的衬布
    assert _near(_px(cv, hx1 - 2, hy1 + 2), P8["ground"])


@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_mark_clears_the_hero(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast)
    F = cv.flag
    l_, t_, r_, b_ = F["mark_box"]
    assert b_ <= F["hero"][1] - RF.R10["mark_gap"] + .2
    assert t_ >= RF.R10["mark_top"] - .2
    # 字标下面到通栏上沿之间全是横幅（字标的厚度没有被通栏切掉）
    k = cv.k
    im = cv.img.convert("RGB")
    band = (RF.R9A["lose_bands"] if rep == "lose" else RF.R8["win_bands"])
    cols = {c for _, c in band}
    for py in range(round((F["hero"][1] - 4) * k), round(F["hero"][1] * k)):
        for px in range(round(l_ * k), round(min(r_, cv.w * .5 - 2) * k), 3):    # 胜局横幅中间那道斜亮带不算
            p = im.getpixel((px, py))
            assert any(_near(p, c, 6) for c in cols), (px / k, py / k, p)


def test_hero_name_on_the_row_grid():
    for rep, lang, roast in CASES:
        cv, _, _ = _card(rep, lang, roast)
        g = charts._geo_wide(charts.S["wide"]["margin"][0], charts.S["wide"]["rank_col"][1], False)
        assert cv.flag["hero_text"]["name"][0] == g["name_x"]


# ---------------------------------------------------------------- 右栏一整块
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_right_column_is_one_panel_on_the_grid(rep, lang, roast):
    cv, info, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["panel"]
    strips = F["rows"]
    assert x0 == max(r[2] for r in strips) + RF.R9C["gutter"]
    assert x1 == F["hero"][2]
    assert y0 == min(r[1] for r in strips)
    assert y1 == max(r[3] for r in strips)
    face = P8["strip"]
    for x, y in ((x0 + .6, y0 + 2), (x1 - .6, y0 + 2), (x0 + .6, y1 - .6), (x1 - .6, y1 - .6),
                 (x0 + 2, (y0 + y1) / 2), (x1 - 2, y0 + 60), (x0 + 2, F["swatch"][1] - 6)):
        assert _px(cv, x, y) == face, (x, y, _px(cv, x, y))
    assert _near(_px(cv, x0 + 4, y1 + 2), P8["ground"])
    assert _near(_px(cv, x0 - 4, y0 + 40), P8["ground"])                      # 栏距 8u 露旗底
    # 内边距左右一样
    assert abs((cv.radar["geo"]["lx"] - x0) - (x1 - (cv.radar["geo"]["lx"] + cv.radar["geo"]["lw"]))) < .01


def test_aram_panel_wraps_the_best_list():
    cv, info, _ = _card("aram", "zh", "")
    F = cv.flag
    x0, y0, x1, y1 = F["panel"]
    assert y1 >= cv.col_ink["right"] + RF.R10["foot"] - .01
    assert _px(cv, x1 - .6, y1 - .6) == P8["strip"] and info["h"] <= 720


def test_unscored_panel_still_closed():
    def unscore(rows):
        r = [r for r in rows if r["mine"]][-1]
        r.update(scored=False, trank=None, title="", comment="")
    cv, info, _ = _card("win", "zh", "", mut=unscore)
    F = cv.flag
    assert F["panel"][3] >= cv.col_ink["right"] + RF.R10["foot"] - .01
    assert info["h"] <= 720


# ---------------------------------------------------------------- 同一套光
@pytest.mark.parametrize("rep", ["win", "lose"])
def test_lit_top_edges(rep):
    cv, _, _ = _card(rep, "zh", ZH15 if rep == "lose" else "")
    F = cv.flag
    lit = RF.mix(P8["strip"], P8["glint"], RF.R10["lit"])
    for X0, Y0, X1, Y1, ok in F["rows"]:
        assert _px(cv, X1 - 3, Y0 + .4) == lit
        assert _px(cv, X1 - 3, Y0 + 1.6) == P8["strip"]
    x0, y0, x1, y1 = F["panel"]
    assert _px(cv, x1 - 3, y0 + .4) == lit
    hx0, hy0, hx1, hy1 = F["hero"]
    want = RF.R10["hero_lit"][rep]
    assert _px(cv, hx1 - 3, hy0 + .6) == (want or P8["patch"])


# ---------------------------------------------------------------- 动图
def test_gif_frames_keep_the_radar_edge():
    from PIL import Image, ImageChops
    cv, info, _ = _card("lose", "zh", ZH15, motion="gif")
    gif = info.get("motion")
    assert gif
    im = Image.open(io.BytesIO(gif))
    sc = im.width / charts.WIDE_W
    box = tuple(round(v * sc) for v in cv.radar["box"])
    first, n = None, 0
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        f = im.convert("RGB")
        edge = [f.crop((box[0], box[1], box[2], box[1] + 2)), f.crop((box[0], box[3] - 2, box[2], box[3])),
                f.crop((box[0], box[1], box[0] + 2, box[3])), f.crop((box[2] - 2, box[1], box[2], box[3]))]
        if first is None:
            first = edge
            continue
        n += 1
        for a, b in zip(first, edge):
            assert max(c[1] for c in ImageChops.difference(a, b).getextrema()) <= 4
    assert n >= 2


# ---------------------------------------------------------------- 字的对比度（按色板）
def test_body_text_contrast_on_the_panel():
    for name in ("text", "text2", "muted"):
        c = charts._rgb(dict.__getitem__(charts.REPORT_STYLE, name))
        assert RF._contrast(c, P8["strip"]) >= 4.5
        assert RF._contrast(c, RF.mix(P8["strip"], P8["glint"], RF.R10["lit"])) >= 4.5


# ---------------------------------------------------------------- r10p 只动横幅
@pytest.mark.parametrize("rep,lang,roast", [("win", "zh", ""), ("lose", "zh", ZH15), ("lose", "en", EN34)])
def test_r10p_only_touches_the_banner(rep, lang, roast):
    from PIL import ImageChops
    a, _, _ = _card(rep, lang, roast, "r10")
    b, _, _ = _card(rep, lang, roast, "r10p")
    k = a.k
    cut = round(a.flag["hero"][1] * k)
    A, B = a.img.convert("RGB"), b.img.convert("RGB")
    assert A.size == B.size
    assert ImageChops.difference(A.crop((0, cut, A.width, A.height)), B.crop((0, cut, B.width, B.height))).getbbox() is None
    assert ImageChops.difference(A.crop((0, 0, A.width, cut)), B.crop((0, 0, B.width, cut))).getbbox() is not None


def test_r10p_no_sheen_and_square_chip():
    cv, _, _ = _card("win", "zh", "", "r10p")
    x0 = cv.w * .50
    face = RF.R8["win_bands"][1][1]
    assert _px(cv, x0 + 40, 40) == face                                       # r10 / r8 这里是亮带
    r10, _, _ = _card("win", "zh", "", "r10")
    assert _px(r10, x0 + 40, 40) != face
    cv, _, _ = _card("lose", "zh", ZH15, "r10p")
    cx0, cy0, cx1, cy1 = cv.flag["chip"]
    for x, y in ((cx1 - .5, cy0 + .5), (cx1 - .5, cy1 - .5), (cx1 - .5, (cy0 + cy1) / 2)):   # 直角：右端没有燕尾
        assert _px(cv, x, y) == P8["lace"]


def test_r10p_mark_is_softer():
    w10 = RF.game_layers("胜利", 480, False, "zh")
    w10p = RF.game_layers("胜利", 480, False, "zh", soft=True)
    dark = lambda L: sum(1 for p in L["img"].getdata() if p[3] > 200 and sum(p[:3]) < 160)    # noqa: E731  深墨像素（描边 + 厚度）
    assert dark(w10p) < dark(w10) * .7
    assert RF.game_layers("战败", 480, True, "zh", soft=True)["img"].getpixel((0, 0))[3] == 0


# ---------------------------------------------------------------- r8 / r9 不受影响
def test_r8_and_r9c_untouched():
    cv, _, _ = _card("win", "zh", "", "")
    F = cv.flag
    assert "panel" not in F and "mark_box" not in F
    hx0, hy0, hx1, hy1 = F["hero"]
    assert hy0 == F["H"] + RF.HERO_GAP and _px(cv, hx1 + 2, hy1 + 2) == P8["lining_win"]
    cv, _, _ = _card("lose", "zh", ZH15, "r9c")
    assert "panel" not in cv.flag and cv.flag["hero"][1] == cv.flag["H"] + RF.HERO_GAP
