"""[refresh r9] r8 的三个单项变体（FlagSkin(inner, "r8", "A", "game", tweak)）的守门（只用 PIL）。

r9a 负局横幅 = 卡身同色相的暗藏青（不是中性炭灰）；横幅上的字对比度不降；胜局不受影响。
r9b 并列名次 = 数字上方一枚小字「并列 / TIE」（不再是「=2」）；雷达图例「并列2 / TIE 2」（不再是「2 2」）。
r9c 雷达垫布：直角（没有斜切），四边对齐卡片网格；大乱斗（雷达下面还有一块）不往下盖。
tweak = "" 时就是 r8，默认卡 / r8 卡不挂任何 r9 钩子。"""
from __future__ import annotations

import colorsys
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


def _card(rep, lang, roast="", tweak="", mut=None, motion=""):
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


def _hsv(c):
    return colorsys.rgb_to_hsv(*(v / 255 for v in c[:3]))


def _px(cv, x, y):
    return cv.img.getpixel((round(x * cv.k), round(y * cv.k)))[:3]


# ---------------------------------------------------------------- r9a
def test_r9a_lose_banner_is_navy_not_grey():
    cv, _, _ = _card("lose", "zh", ZH15, "r9a")
    H_ = cv.flag["H"]
    ground = _hsv(RF.PALETTES["r8"]["ground"])
    for y in (H_ * .5, H_ * .9):                                # 布面 + 下沿背光（右端没有字）
        h, s, v = _hsv(_px(cv, charts.WIDE_W - 4, y))
        assert s >= .25, (y, s)                                 # r8 的炭灰 s ≈ .12
        assert abs(h - ground[0]) * 360 <= 12                   # 同色相（卡身 228°）
        assert v < .30                                          # 暗档：一句话的白字仍是抓眼点
    assert cv.flag["band"] == RF.R9A["stage_lose"]
    assert cv.flag["lining"] == RF.R9A["lining_lose"]
    h, s, _ = _hsv(cv.flag["lining"])
    assert s >= .25 and abs(h - ground[0]) * 360 <= 12


def test_r9a_banner_text_contrast():
    ink = RF._banner_ink(True)
    for _, band in RF.R9A["lose_bands"]:
        assert RF._contrast(ink["text"], band) >= 7
        assert RF._contrast(ink["text2"], band) >= 4.5 and RF._contrast(ink["muted"], band) >= 4.5


@pytest.mark.parametrize("lang,roast", [("zh", ZH15), ("en", EN34)])
def test_r9a_roast_is_still_the_32u_headline(lang, roast):
    cv, _, _ = _card("lose", lang, roast, "r9a")
    sl = cv.flag["slot"]
    assert sl["u"] == 32 and len(sl["lines"]) == 2 and "".join(sl["lines"]).replace(" ", "") == roast.replace(" ", "")


def test_r9a_win_card_is_r8():
    _, _, a = _card("win", "zh", "", "r9a")
    _, _, b = _card("win", "zh", "", "")
    assert a == b


# ---------------------------------------------------------------- r9b
@pytest.mark.parametrize("lang,tag", [("zh", "并列"), ("en", "TIE")])
def test_r9b_tie_is_tagged_not_equals(lang, tag):
    cv, _, _ = _card("lose", lang, ZH15 if lang == "zh" else EN34, "r9b")
    mine = [r for r in cv.team_rows if r["mine"]]
    assert cv.flag["tied"] == [2]
    assert all(cv.rank_label(r) is None for r in mine)          # 不再写「=2」
    tags = cv.flag["tie_tags"]
    assert sorted(t[2] for t in tags) == [2, 2]
    want = tuple((i, tag) for i, r in enumerate(mine) if r["rank"] == 2)
    assert cv.radar["geo"]["rank_tag"] == want                  # 图例：并列2 / TIE 2


def _ink_rows(cv, x0, x1, y0, y1, face):
    """框里和底色明显不同的像素所在的行（u）。"""
    k = cv.k
    im = cv.img.convert("RGB")
    out = []
    for py in range(round(y0 * k), round(y1 * k)):
        for px in range(round(x0 * k), round(x1 * k)):
            p = im.getpixel((px, py))
            if sum(abs(a - b) for a, b in zip(p, face)) > 150:
                out.append(py / k)
                break
    return out


def test_r9b_tag_sits_above_the_digit_inside_the_strip():
    cv, _, _ = _card("lose", "zh", ZH15, "r9b")
    face = RF.PALETTES["r8"]["strip"]
    strip = next(r for r in cv.flag["rows"] if r[4])           # 第一条布带 = 第 2 名（并列）
    x0, y0 = strip[0] + 5, strip[1]
    cx, cy, _ = cv.flag["tie_tags"][0]
    rows = _ink_rows(cv, x0, 40, y0, cy + 14, face)
    assert rows and rows[0] >= y0 + 3                           # 小字不顶到布带上沿（实测约 3.8u）
    gaps = [b - a for a, b in zip(rows, rows[1:])]
    assert max(gaps) >= 1.0                                     # 小字和数字之间有空隙（两块墨迹）
    w = cv.ty.width("并列", RF.R9B["u"]["zh"], weight=500)
    assert w <= 24                                             # 放得进名次列
    _, _, r8 = _card("lose", "zh", ZH15, "")
    assert not hasattr(r8, "rank_draw") or getattr(r8, "rank_draw", None) is None


def test_r9b_hero_tie_for_first():
    def tie1(rows):
        sc = [r for r in rows if r["mine"] and r["scored"]]
        sc[1]["rank"] = sc[0]["rank"] = 1
    cv, info, _ = _card("lose", "zh", ZH15, "r9b", mut=tie1)
    x0, y0, x1, y1 = cv.flag["hero"]
    hero_tags = [t for t in cv.flag["tie_tags"] if y0 <= t[1] <= y1]
    assert hero_tags and hero_tags[0][2] == 1
    rows = _ink_rows(cv, x0 + 6, x0 + 32, y0, y0 + 40, RF.PALETTES["r8"]["patch"])
    assert rows and rows[0] >= y0 + 3 and info["h"] <= 720


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_r9b_legend_writes_the_tag_and_the_digit(lang):
    cv, _, _ = _card("lose", lang, ZH15 if lang == "zh" else EN34, "r9b")
    g = cv.radar["geo"]
    cw = g["lw"] / 5
    k = cv.k
    im = cv.img.convert("RGB")
    face = RF.PALETTES["r8"]["swatch"]
    tag = RF.R9B["tag"][lang]
    need = cv.ty.width(tag, RF.R9B["legend_u"][lang], *(("num", 600) if lang == "en" else ("sans", 500))) + RF.R9B["legend_gap"][lang] + 5    # 小字 + 空隙 + 一位数字
    for i, _t in g["rank_tag"]:
        x0 = g["lx"] + i * cw
        cols = [px for px in range(round(x0 * k), round((x0 + cw - 2) * k))
                if any(sum(abs(a - b) for a, b in zip(im.getpixel((px, py)), face)) > 120
                       for py in range(round((g["ly"] + 4) * k), round((g["ly"] + 17) * k)))]
        assert cols and (cols[-1] - cols[0]) / k >= need - 1, (i, (cols[-1] - cols[0]) / k if cols else 0, need)
        assert cols[-1] / k <= x0 + cw - 2                      # 不压到下一格


def test_r9b_no_tie_no_hooks_and_r8_untouched():
    cv, _, _ = _card("win", "zh", "", "r9b")
    assert cv.flag["tied"] == [] and getattr(cv, "radar_rank_tag", None) is None
    assert "rank_tag" not in cv.radar["geo"]
    cv, _, _ = _card("lose", "zh", ZH15, "")
    assert getattr(cv, "radar_rank_tag", None) is None and "rank_tag" not in cv.radar["geo"]
    assert cv.rank_label([r for r in cv.team_rows if r["rank"] == 2][0]) == "=2"


# ---------------------------------------------------------------- r9c
@pytest.mark.parametrize("lang,roast", [("zh", ZH15), ("en", EN34)])
def test_r9c_swatch_on_the_grid(lang, roast):
    cv, _, _ = _card("lose", lang, roast, "r9c")
    F = cv.flag
    x0, y0, x1, y1 = F["swatch"]
    strips = F["rows"]
    assert x1 == F["hero"][2]                                   # 右缘 = 第 1 名通栏右缘
    assert x0 == max(r[2] for r in strips) + RF.R9C["gutter"]  # 左缘 = 布带右缘 + 栏距
    assert any(abs(r[1] - y0) < .01 for r in strips)            # 上缘 = 某条布带的上缘
    assert y1 == max(r[3] for r in strips)                      # 下缘 = 最后一条布带的下缘
    sw = RF.PALETTES["r8"]["swatch"]
    for x, y in ((x1 - .6, y0 + .6), (x0 + .6, y0 + .6), (x1 - .6, y1 - .6)):   # 直角：四角都是垫布色（没有斜切）
        assert _px(cv, x, y) == sw
    ny = cv.radar["geo"]["ly"] + 50                             # 「金色 = 本队该维最高」收在垫布里
    assert ny + charts.S["wide"]["xs"] / 2 + RF.R9C["note_pad"] <= y1


def test_r9c_aram_does_not_cover_the_best_list():
    cv, info, _ = _card("aram", "zh", "", "r9c")
    x0, y0, x1, y1 = cv.flag["swatch"]
    assert x1 == cv.flag["hero"][2]
    assert y1 < cv.radar["geo"]["ly"] + 50                      # 雷达下面还有「金色 = …」和各维最高：垫布不往下接
    assert _px(cv, x1 - .6, y0 + .6) == RF.PALETTES["r8"]["swatch"]


def test_r9c_gif_frames_keep_the_swatch_edge():
    from PIL import Image, ImageChops
    cv, info, _ = _card("lose", "zh", ZH15, "r9c", motion="gif")
    gif = info.get("motion")
    assert gif
    im = Image.open(io.BytesIO(gif))
    sc = im.width / charts.WIDE_W
    x0, y0, x1, y1 = cv.radar["box"]
    box = tuple(round(v * sc) for v in (x0, y0, x1, y1))
    first = None
    n = 0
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
            d = ImageChops.difference(a, b).getextrema()
            assert max(c[1] for c in d) <= 4                  # 实测 0；没有 ground_patch 时 20
    assert n >= 2


def test_tweak_off_is_r8():
    assert RF.FlagSkin(None, "r8", "A", "game", "").tweak == ""
    assert RF.FlagSkin(None, "live", "A", "bevel", "r9a").tweak == ""     # 只配 game 画法
    _, _, a = _card("lose", "zh", ZH15, "")
    _, _, b = _card("lose", "zh", ZH15, "nonsense")
    assert a == b
