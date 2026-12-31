"""[refresh r11] 单项变体（FlagSkin(inner, "r8", "A", "game", tweak)）的守门（只用 PIL）。

r11 = r8 + r9a + r9c（r9b 不收：并列回到 r8 的「=2」）。每个单项 = r11 + 只改一处，并且只动自己那一块：
- u1a / u1b：横幅下沿融进卡身（没有暗线、没有错位衬布）；u1b 胜局横幅是暖调藏青，金只在字和细线上。第 1 名通栏以下和 r11 逐像素相同。
- u2：右栏一整块垫布（布带同色、对齐网格、没有受光线）。布带以上和 r11 逐像素相同。
- u3：第 1 名 = 放大的同一种行（布带同色、没有衬布 / 金框、名字竖线对齐、和第 2 名间距 = 行距）。横幅和 r11 逐像素相同。
- u3b：布带之间只露 1u 浅一档的缝；布带框（网格）不变。横幅和第 1 名和 r11 逐像素相同。
- t3：并列名次只写数字，左边距一道细括号连起并列的行；图例照 r8。没有并列的卡和 r11 逐像素相同。"""
from __future__ import annotations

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
_CACHE: dict = {}


def _card(rep, lang, roast="", tweak="r11", mut=None, motion=""):
    key = (rep, lang, roast, tweak, mut, motion, RF.HERO_GROW)          # 拼装测试会把通栏加高关掉（见 test_flag_r13 / r12）
    if key in _CACHE:
        return _CACHE[key]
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
    _CACHE[key] = got["cv"], info, png
    return _CACHE[key]


def _px(cv, x, y):
    return cv.img.getpixel((round(x * cv.k), round(y * cv.k)))[:3]


def _near(a, b, tol=3):
    return all(abs(x - y) <= tol for x, y in zip(a[:3], b[:3]))


def _same(a, b, y0, y1):
    """两张卡 y0..y1（u）这一段逐像素相同。"""
    from PIL import ImageChops
    k = a.k
    ca = a.img.crop((0, round(y0 * k), a.img.width, round(y1 * k))).convert("RGB")
    cb = b.img.crop((0, round(y0 * k), b.img.width, round(y1 * k))).convert("RGB")
    return ca.size == cb.size and ImageChops.difference(ca, cb).getbbox() is None


def _tie1(rows):
    sc = [r for r in rows if r["mine"] and r["scored"]]
    sc[1]["rank"] = sc[0]["rank"] = 1
    sc[1]["total"] = sc[0]["total"]


CASES = [("win", "zh", ""), ("win", "en", ""), ("lose", "zh", ZH15), ("lose", "en", EN34)]
UNITS = ("u1a", "u1b", "u2", "u3", "u3b", "t3")


# ---------------------------------------------------------------- 开关
def test_tweak_plumbing():
    for t in ("r11",) + UNITS:
        assert RF.FlagSkin(None, "r8", "A", "game", t).tweak == t
        F = {"tweak": t}
        assert RF._tw(F, "r9a") and RF._tw(F, "r9c") and RF._tw(F, "r11") and RF._tw(F, t)
        assert not RF._tw(F, "r9b") and not RF._tw(F, "r10")                 # r9b 不收；r10 的整体化不带进来
        assert not any(RF._tw(F, o) for o in UNITS if o != t)                  # 一次只开一项
        if t != "r11":
            assert not RF._tw({"tweak": t, "dia": True}, t)                    # 钻石卡不进单项
    assert RF.FlagSkin(None, "live", "A", "bevel", "u1a").tweak == ""
    for t in ("r10", "r10p", "r9a", ""):
        assert not any(RF._tw({"tweak": t}, o) for o in ("r11",) + UNITS)    # 旧变体一处都不碰


def test_base_is_r9a_plus_r9c():
    """r11 = r9c 的胜局（r9a 只改负局）；负局横幅 = r9a 的横幅；并列照 r8 写「=2」。"""
    b, _, pb = _card("win", "zh")
    c, _, pc = _card("win", "zh", tweak="r9c")
    assert pb == pc
    bl, _, _ = _card("lose", "zh", ZH15)
    al, _, _ = _card("lose", "zh", ZH15, tweak="r9a")
    assert _same(bl, al, 0, RF.R8["H"])
    assert bl.flag["tied"] == [2] and bl.rank_label({"rank": 2}) == "=2"
    assert getattr(bl, "radar_rank_tag", None) is None


# ---------------------------------------------------------------- u1
@pytest.mark.parametrize("tw", ["u1a", "u1b"])
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_u1_banner_melts_into_body(tw, rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, tw)
    F = cv.flag
    H_ = F["H"]
    y0, y1 = F["melt"]
    assert (y0, y1) == (H_ - RF.R11["melt_up"], H_ + RF.R11["melt_dn"]) and y1 == F["hero"][1]
    x = 545.0                                                  # 右边距（通栏右缘外、卡边框内）：字和字标都不到这里
    lum = [sum(_px(cv, x, y0 + (y1 - y0) * i / 20)) for i in range(21)]
    assert all(a >= b for a, b in zip(lum, lum[1:]))             # 一路变暗，没有一道更暗的缝再亮回来
    assert _near(_px(cv, x, y1 - .4), P8["ground"], 4)            # 渐变落到旗底色
    assert len(set(lum)) >= 12                                    # 是渐变，不是一刀切（横幅色 → 旗底中间有一串过渡）
    top = sum((RF.R11["u1b_bands"] if (tw == "u1b" and not F["lose"]) else
               (RF.R9A["lose_bands"] if F["lose"] else RF.R8["win_bands"]))[-1][1])
    assert sum(P8["ground"]) + 2 < sum(_px(cv, x, H_ - 2)) < top - 2     # 横幅原来的下沿附近已经在半路上
    rule = RF.R9A["lose_rule"] if F["lose"] else RF.R8["win_rule"]
    assert not _near(_px(cv, x, H_ - 1), rule, 6)                 # 横幅下沿没有暗线
    hx1, hy1 = F["hero"][2], F["hero"][3]
    assert _near(_px(cv, hx1 + 2, hy1 + 2), P8["ground"])         # 没有错位衬布（胜局金框 / 负局暗衬）
    assert _near(_px(cv, hx1 - 2, F["hero"][1] + 30), P8["patch"])  # 通栏面照旧


@pytest.mark.parametrize("tw", ["u1a", "u1b"])
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_u1_only_touches_banner_and_hero_edge(tw, rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, tw)
    base, _, _ = _card(rep, lang, roast)
    assert cv.flag["rows"] == base.flag["rows"] and cv.flag["hero"] == base.flag["hero"]
    assert _same(cv, base, cv.flag["hero"][3] + 5, cv.h - 1)


def test_u1b_win_is_navy_with_gold_lettering():
    cv, _, _ = _card("win", "zh", "", "u1b")
    a, _, _ = _card("win", "zh", "", "u1a")
    F = cv.flag
    mid = _px(cv, 400, 40)
    assert mid[2] > mid[0] and sum(mid) < 240                      # 横幅是暖调藏青，不是金
    assert _near(mid, RF.R11["u1b_bands"][1][1], 3)
    assert _near(_px(cv, 300, 1), RF.R11["u1b_rule"], 3)           # 上沿金细线
    x0, yu, x1, _ = F["u1b_under"]
    assert x1 == F["hero"][2]                                       # 右端落在通栏右缘的网格线上
    assert _near(_px(cv, (x0 + x1) / 2, yu + .7), RF.R11["u1b_rule"], 3)   # 比分下面的金细线
    assert F["ink"]["text"] == RF.R11["u1b_ink"]["text"]           # 比分大字是金
    assert cv.mark["img"].tobytes() == a.mark["img"].tobytes()     # 字标和 u1a / r8 同一枚金字
    assert RF._contrast(RF.R11["u1b_ink"]["text"], RF.R11["u1b_bands"][2][1]) >= 7
    assert RF._contrast(RF.R11["u1b_ink"]["text2"], RF.R11["u1b_bands"][2][1]) >= 7


@pytest.mark.parametrize("lang,roast", [("zh", ZH15), ("en", EN34)])
def test_u1b_lose_is_u1a_lose(lang, roast):
    assert _card("lose", lang, roast, "u1b")[2] == _card("lose", lang, roast, "u1a")[2]


# ---------------------------------------------------------------- u2
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_u2_right_column_one_panel(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, "u2")
    base, _, _ = _card(rep, lang, roast)
    F = cv.flag
    px0, py0, px1, py1 = F["panel"]
    rows = F["rows"]
    assert px0 == max(r[2] for r in rows) + RF.R9C["gutter"]
    assert px1 == F["hero"][2] and py0 == rows[0][1] and py1 >= max(r[3] for r in rows)
    assert _near(_px(cv, px1 - 3, py0 + .4), P8["strip"])          # 上沿没有受光线（那是 r10 的另一项）
    assert _near(_px(cv, px0 + 3, (py0 + py1) / 2), P8["strip"])
    assert _near(_px(cv, px1 - 3, py0 + 60), P8["strip"])           # 曲线那一段也垫上了（r11 这里是旗底）
    assert _near(_px(base, px1 - 3, py0 + 60), P8["ground"])
    assert _same(cv, base, 0, py0 - 1)                              # 布带以上和 r11 相同
    assert F["rows"] == base.flag["rows"]


def test_u2_gif_frames_keep_the_radar_edge():
    import io
    from PIL import Image, ImageChops
    cv, info, _ = _card("lose", "zh", ZH15, "u2", motion="gif")
    im = Image.open(io.BytesIO(info["motion"]))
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


# ---------------------------------------------------------------- u3
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_u3_hero_is_a_bigger_row(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, "u3")
    base, _, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    assert _near(_px(cv, x1 - 3, y0 + 3), P8["strip"])               # 和布带同一块料
    assert _near(_px(cv, x1 + 2, y1 + 2), P8["ground"])              # 没有衬布 / 金框
    rows = F["rows"]
    assert rows[0][0] == x0                                          # 左缘同一条
    gap_rows = rows[1][1] - rows[0][3]
    assert rows[0][1] - y1 == gap_rows                               # 第 1 名 → 第 2 名 = 行距
    geo = charts._geo_wide(charts.S["wide"]["margin"][0], charts.S["wide"]["rank_col"][1], False)
    assert F["hero_text"]["name"][0] == geo["name_x"]                # 名字竖线对齐
    assert _same(cv, base, 0, y0 - .5)                               # 横幅和 r11 相同
    assert cv.h == base.h - (RF.ROWS_GAP - gap_rows - 1) or rows[0][1] < base.flag["rows"][0][1]


# ---------------------------------------------------------------- u3b
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_u3b_hairline_gaps(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast, "u3b")
    base, _, _ = _card(rep, lang, roast)
    F = cv.flag
    assert F["rows"] == base.flag["rows"]                            # 网格不动
    hair = RF.mix(P8["strip"], P8["ground"], RF.R11["hair"])
    for a, b in zip(F["rows"], F["rows"][1:]):
        assert b[1] - a[3] >= 1
        assert _near(_px(cv, 150, a[3] + .5), hair)                  # 缝 = 1u 浅一档
        if b[1] - a[3] > 1:
            assert _near(_px(cv, 150, b[1] - .5), P8["strip"])       # 缝下面就是布带
        assert not _near(_px(base, 150, a[3] + .5), hair)
    assert _same(cv, base, 0, F["hero"][3] + 4)


# ---------------------------------------------------------------- t3
@pytest.mark.parametrize("lang,roast", [("zh", ZH15), ("en", EN34)])
def test_t3_tie_is_plain_digit_plus_bracket(lang, roast):
    cv, _, _ = _card("lose", lang, roast, "t3")
    F = cv.flag
    assert F["tied"] == [2]
    assert cv.rank_label({"rank": 2}) is None                        # 只写「2」：没有「=」，没有小字
    assert getattr(cv, "rank_draw", None) is None and getattr(cv, "radar_rank_tag", None) is None   # 图例照 r8
    (rk, xa, ya, yb), = F["brackets"]
    tied = [cy for r_, cy in F["row_rank"] if r_ == 2]
    assert rk == 2 and len(tied) == 2 and (ya, yb) == (min(tied), max(tied))
    col = RF.mix(cv.c("text2"), P8["ground"], RF.R11["brk_t"])
    w = RF.R11["brk_w"]
    assert _near(_px(cv, xa + w / 2, (ya + yb) / 2), col)              # 竖线
    for cy in tied:
        assert _near(_px(cv, 6.5, cy), col)                            # 短横线指到这一行
        assert all(_near(_px(cv, x, cy), P8["strip"]) for x in (13.0, 15.5, 18.0))   # 只到布带左缘，不伸进行里
    assert xa >= 2 and xa + w <= 8                                     # 全在左边距里，不压布带
    others = [cy for r_, cy in F["row_rank"] if r_ != 2]
    assert all(not _near(_px(cv, 6.5, cy), col) for cy in others)


def test_t3_tie_at_first_uses_gold():
    cv, _, _ = _card("lose", "zh", ZH15, "t3", mut=_tie1)
    F = cv.flag
    assert F["tied"] == [1]
    (rk, xa, ya, yb), = F["brackets"]
    assert ya == F["hero"][1] + F["hero_y"]["name"] + 4
    assert _near(_px(cv, xa + .7, (ya + yb) / 2), RF.mix(cv.c("gold"), P8["ground"], RF.R11["brk_t"]))


@pytest.mark.parametrize("rep,lang,roast", [("win", "zh", ""), ("win", "en", "")])
def test_t3_without_tie_is_base(rep, lang, roast):
    assert _card(rep, lang, roast, "t3")[2] == _card(rep, lang, roast)[2]


def test_t3_only_touches_rank_cells_and_margin():
    from PIL import ImageChops
    cv, _, _ = _card("lose", "zh", ZH15, "t3")
    base, _, _ = _card("lose", "zh", ZH15)
    k = cv.k
    diff = ImageChops.difference(cv.img.convert("RGB"), base.img.convert("RGB"))
    # 雷达图例的名次和卡上同一个写法（叠放，charts._legend_rank）：基线写「=2」，t3 只写「2」→ 图例那一行名次也不同，抹掉再比
    g, xs = cv.radar["geo"], charts.S["wide"]["xs"]
    lb = (g["lx"] * k - 1, (g["ly"] + 10 - xs) * k, (g["lx"] + g["lw"]) * k + 1, (g["ly"] + 10 + xs) * k)
    assert ImageChops.difference(cv.img.convert("RGB").crop(lb), base.img.convert("RGB").crop(lb)).getbbox() is not None
    from PIL import ImageDraw
    ImageDraw.Draw(diff).rectangle(lb, fill=(0, 0, 0))
    d = diff.getbbox()
    assert d is not None and d[2] <= round(44 * k)                    # 只在名次那一列和左边距里
