"""拼旗 r13（线上 Discord 横版整卡，FlagSkin）的守门（只用 PIL）。

r13 = r8 + r9a + r9c + v1 + v2a（只在胜局）+ u2fix。r5–r12 的设计稿变体删掉以后，原来按「r13 = r11 基线 + 某一项」拼起来比的
测试都改成直接量 r13 这一张卡（这里每一条都不再出 r11 / v1 / u2fix 的对照卡）：
- 横幅：胜局亮金、卡的亮度重心在上方；负局 = 卡身同色相的暗藏青；横幅上的字对横幅 ≥ 7；输局的全队一句话是 32u 白字标题。
- 头部没有暗带（v1）：横幅一直铺到第 1 名通栏上沿（胜局铺到金框外沿上边），没有 2u 暗线、没有 8u 旗底缝、负局没有底部暗档。
- 第 1 名：胜局金框四边一样粗（3u，直角，和横幅对接，框色和横幅底部那一档分得开），字标墨迹底边在框外沿上边之上 ≥ 3u；
  负局没有金框，衬布是右 3u、下 4u 错位的暗藏青。
- 右栏一整块垫布（u2fix）：和布带同色、左缘 = 布带右缘 + 栏距、右缘 = 通栏右缘、上缘 = 第一条布带上缘；曲线 / 雷达的左右边界
  照 r11（不收 13u），卡高不为垫布加高；雷达垫布直角、对齐网格（r9c）；动图逐帧重画雷达时框边不变。
- 去装饰（没有别针 / 包边 / 毛边 / 卷尺，评分线实线）；并列写「=2」；标题字中文得意黑、英文 Chakra Petch；卡高 ≤ 720。"""
from __future__ import annotations

import io
import math
import os
import re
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
P8 = RF.PALETTE
CASES = [("win", "zh", ""), ("win", "en", ""), ("lose", "zh", ZH15), ("lose", "en", EN34)]
WIN = [c for c in CASES if c[0] == "win"]
LOSE = [c for c in CASES if c[0] == "lose"]
_CACHE: dict = {}                       # conftest._drop_card_caches 在模块跑完时清掉


def _tie1(rows):
    sc = [r for r in rows if r["mine"] and r["scored"]]
    sc[1]["rank"] = sc[0]["rank"] = 1
    sc[1]["total"] = sc[0]["total"]


def _unscore(rows):
    r = [x for x in rows if x["mine"]][-1]
    r.update(scored=False, trank=None, title="", comment="")


def _card(rep, lang, roast="", mut=None, motion="", skin=True, spy=None):
    """真实管线出一张卡（FlagSkin(None)；skin=False = 默认卡）。spy = {"名字": 函数}：出图时把 charts 的这些函数换成 spy（不缓存）。
    返回 (cv, info, png)。"""
    key = (rep, lang, roast, mut, motion, skin, RF.HERO_GROW)
    if spy is None and key in _CACHE:
        return _CACHE[key]
    rp = TD.rep_of(rep)
    rows = TD.lose_tie(rep, H.rows_of(rp, [None] * 5, lang, None))  # 负局本队并列第 2（评分 v4 之后由夹具还原）
    if mut:
        mut(rows)
    head = dict(charts.head_from_report(rp, lang), roast=roast)
    curve = None if rp.mode in ("ARAM", "CHERRY") else H.P.curve_of(rp)
    got = {}
    framed = charts._framed
    saved = {n: getattr(charts, n) for n in (spy or {})}

    def keep(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    charts._framed = keep
    for n, f in (spy or {}).items():
        setattr(charts, n, f)
    try:
        info: dict = {}
        with TD.switch(False):
            png = charts.render_card(rows, head, lang, curve, "wide", info, comments=True, motion=motion,
                                     skin=RF.FlagSkin(None) if skin else False, **H.DIMS)
    finally:
        charts._framed = framed
        for n, f in saved.items():
            setattr(charts, n, f)
    out = got["cv"], info, png
    if spy is None:
        _CACHE[key] = out
        while len(_CACHE) > 4:
            _CACHE.pop(next(iter(_CACHE)))
    return out


def _px(cv, x, y):
    return cv.img.getpixel((round(x * cv.k), round(y * cv.k)))[:3]


def _px_raw(cv, x, y):
    return cv.img.getpixel((int(x * cv.k), int(y * cv.k)))[:3]


def _near(a, b, tol=3):
    return all(abs(x - y) <= tol for x, y in zip(a[:3], b[:3]))


def _hsv(c):
    import colorsys
    return colorsys.rgb_to_hsv(*(v / 255 for v in c[:3]))


def _lum(c) -> float:
    f = [v / 255 for v in c[:3]]
    f = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in f]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def _contrast(a, b) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + .05) / (lb + .05)


def _mean_lum(img, box):
    from PIL import ImageStat
    return ImageStat.Stat(img.convert("L").crop(box)).mean[0]


def _run(cv, x, y, dx, dy, col, tol=6, limit=20.0):
    """从 (x, y) 沿 (dx, dy) 一像素一像素走，数连续是 col 的长度（u）。"""
    step = 1 / cv.k
    n = 0
    while n * step < limit and _near(_px_raw(cv, x + dx * n * step, y + dy * n * step), col, tol):
        n += 1
    return n * step


def _mark_lift(cv):
    """字标比自然位置（墨迹垂直中心 = 横幅半高 + 1u）上移了多少 u。"""
    _l, t_, _r, b_ = cv.mark["ink"]
    natural = max(0, round((cv.flag["H"] / 2 + 1.0) * cv.k - (t_ + b_) / 2))
    return (natural - cv.mark["pos"][1]) / cv.k


# ---------------------------------------------------------------- 皮肤 / 版式
def test_r13_skin_and_seat():
    sk = RF.FlagSkin(None)
    assert (sk.palette, sk.best, sk.mark, sk.tweak) == ("r8", "A", "game", "r13") and sk.theme is None
    assert sk.layout == "flag" and sk.tid == "flag:default" and sk.fallback() is None
    assert RF._r13_seat({"lose": False}) == RF.R12["frame"] == 3.0                    # 金框只在胜局
    assert RF._r13_seat({"lose": True}) == 0.0
    assert RF._r13_seat({"lose": False, "dia": True}) == 0.0                         # 钻石卡不进 v1 / v2a
    assert not hasattr(RF, "_tw") and not hasattr(RF, "PALETTES") and not hasattr(RF, "TWEAKS")


@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_r13_layout_grid(rep, lang, roast):
    """通栏 / 布带 / 垫布的网格（原来和 r11 逐项比，现在直接量）：通栏 = 横幅原高 + 8u 起、98u 高、左右各留 8u；
    第一条布带在通栏下面 8u；布带左缘 8u；卡高 ≤ 720。"""
    cv, info, _ = _card(rep, lang, roast)
    F = cv.flag
    H_ = F["H"]
    assert H_ == RF.R8["H"] == 112 and F["banner"] == (0, 0, charts.WIDE_W, H_)
    x0, y0, x1, y1 = F["hero"]
    assert (x0, x1) == (8, charts.WIDE_W - 8) and y1 == H_ + RF.HERO_GAP + RF.HERO_H and y1 - y0 == RF.HERO_H + F["hero_grow"]
    rows = F["rows"]
    assert rows and rows[0][1] == y1 + RF.ROWS_GAP - 1 and all(r[0] == 8 for r in rows)
    assert F["rows_y"][0] == y1 + RF.ROWS_GAP
    assert info["h"] <= 720 and info["layout"] == "wide"


# ---------------------------------------------------------------- 横幅：胜负情绪色（r8 / r9a）
def test_win_banner_is_bright_and_the_top_is_the_brightest():
    cv, info, _ = _card("win", "zh")
    cl, _, _ = _card("lose", "zh", ZH15)
    k = cv.k
    H_ = cv.flag["H"]
    w = round(charts.WIDE_W * k)
    ban = _mean_lum(cv.img, (0, 0, w, round(H_ * k)))
    body = _mean_lum(cv.img, (0, round(H_ * k), w, round(info["h"] * k)))
    lose = _mean_lum(cl.img, (0, 0, w, round(H_ * k)))
    assert ban > 150 and ban > 3 * body                         # 亮度重心在上方
    assert lose < 90 and ban > 2 * lose                       # 胜负一眼分开（不看字）
    assert cv.flag["band"] == P8["stage_win"]


def test_lose_banner_is_navy_not_grey():
    cv, _, _ = _card("lose", "zh", ZH15)
    H_ = cv.flag["H"]
    ground = _hsv(P8["ground"])
    for y in (H_ * .5, H_ * .9):                                # 布面 + 下沿（右端没有字）
        h, s, v = _hsv(_px(cv, charts.WIDE_W - 4, y))
        assert s >= .25, (y, s)                                 # 中性炭灰 s ≈ .12
        assert abs(h - ground[0]) * 360 <= 12                   # 同色相（卡身 228°）
        assert v < .30                                          # 暗档：一句话的白字仍是抓眼点
    assert cv.flag["band"] == RF.R9A["stage_lose"]
    assert cv.flag["lining"] == RF.R9A["lining_lose"]
    h, s, _ = _hsv(cv.flag["lining"])
    assert s >= .25 and abs(h - ground[0]) * 360 <= 12


def test_banner_text_contrast():
    win, lose = RF._banner_ink(False), RF._banner_ink(True)
    for _, band in RF.R8["win_bands"]:
        assert _contrast(win["text"], band) >= 7 and _contrast(win["muted"], band) >= 4.5
    for _, band in RF.R9A["lose_bands"]:
        assert _contrast(lose["text"], band) >= 7
        assert _contrast(lose["text2"], band) >= 4.5 and _contrast(lose["muted"], band) >= 4.5


@pytest.mark.parametrize("lang,roast,n", [("zh", ZH15, 1), ("en", EN34, 2)])
def test_lose_roast_is_the_32u_headline(lang, roast, n):
    """一句话还是横幅的大标题：原排法 32u 两行；离「全队」那一行 ≥ 32 导出 px（report_flag.TEAM_GAP_PX）以后刊头高不变，
    两行 32u 放不下 → 30u（32u 的 94%，在 85% 下限以内；中文 30u 一行放得下，英文还是两行），整句不截断。"""
    cv, info, _ = _card("lose", lang, roast)
    sl = cv.flag["slot"]
    assert sl["kind"] == "roast" and sl["u"] == 30 and sl["fit"]["u0"] == 32 and len(sl["lines"]) == n
    assert "".join(sl["lines"]).replace(" ", "") == roast.replace(" ", "")
    assert info["h"] <= 720


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_no_small_decorations(rep):
    cv, _, _ = _card(rep, "zh", ZH15 if rep == "lose" else "")
    for k in ("pin", "hem", "fray", "tape", "melt", "brackets", "u1b_under"):
        assert k not in cv.flag, k
    assert cv.bar_style["scored"] is None                       # 评分线实线（不再是虚线下划线）


@pytest.mark.parametrize("lang,font", [("zh", "report-display.ttf"), ("en", "report-num.ttf")])
def test_game_title_font(lang, font):
    word = {"zh": "胜利", "en": "VICTORY"}[lang]
    assert os.path.basename(RF.game_font(word, lang)) == font
    cv, info, _ = _card("win", lang)
    assert cv.mark["glow"] is False and info["h"] <= 720


# ---------------------------------------------------------------- 头部没有暗带（v1）
@pytest.mark.parametrize("rep,lang,roast", CASES)
def test_no_dark_band_under_banner(rep, lang, roast, monkeypatch):
    monkeypatch.setattr(RF, "HERO_GROW", 0)          # 有称号 + 两行短评的通栏加高另测（test_r13_hero_comment）
    cv, _, _ = _card(rep, lang, roast)
    F, H_ = cv.flag, cv.flag["H"]
    lose = F["lose"]
    seat = 0.0 if lose else RF.R12["frame"]
    top = F["hero"][1] - seat                                    # 横幅铺到这里（胜局 = 金框外沿上边）
    bands = RF.R9A["lose_bands"] if lose else RF.R8["win_bands"]
    assert F["hero"][1] == H_ + RF.HERO_GAP
    assert F["v1"] == (0, (bands[-1][0] * H_) if lose else H_ - 2, charts.WIDE_W, pytest.approx(top))
    floor = bands[1][1] if lose else bands[2][1]                 # 负：布面色一直铺到底（没有底部暗档）；胜：金的背光档一直铺到底
    for x in (3.0, 546.0):                                       # 通栏两侧的边距（字、字标都不到）
        for y in (H_ * .8 + 1, H_ - 1.5, H_ - .5, H_ + 1, H_ + 4, top - .5):
            if not lose and y < bands[2][0] * H_:
                continue
            assert _near(_px(cv, x, y), floor, 3), (x, y)        # 没有暗线，没有旗底缝
        assert not _near(_px(cv, x, H_ - 1), (RF.R9A["lose_rule"] if lose else RF.R8["win_rule"]), 6)
        assert _near(_px(cv, x, F["hero"][1] + 2), P8["ground"], 3)    # 通栏上沿以下：两侧边距是旗底


# ---------------------------------------------------------------- 胜局：金框四边等宽，和横幅对接（v2a × v1）
@pytest.mark.parametrize("rep,lang,roast", WIN)
def test_r13_win_frame_even_four_sides(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    o = RF.R12["frame"]
    assert F["frame"] == (x0 - o, y0 - o, x1 + o, y1 + o)
    col = RF.R13["frame_win"]
    assert F["lining"] == col
    ym, xm = (y0 + y1) / 2, 420.0                                       # xm 避开斜亮带（约 275–320u）和字
    widths = {                                                          # 四边量出来都是 3u（± 1 像素）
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
    # 四个外角：角内是框色，角外不是横幅，是旗底（横幅只铺到框外沿上边，不从两侧包下来）
    for cx, sx in ((x0 - o, 1), (x1 + o, -1)):
        assert _near(_px_raw(cv, cx + sx * .5, y0 - o + .5), col, 6)
        assert _near(_px_raw(cv, cx - sx * 1.5, y0 - o + 1.5), P8["ground"], 6)
        assert _near(_px_raw(cv, cx - sx * 1.5, y1 + o - .5), P8["ground"], 6)
    # 框的上边和横幅对接：紧挨着框上边的那一行是横幅背光档，框色和它分得开（亮一档）
    floor = RF.R8["win_bands"][2][1]
    assert _near(_px_raw(cv, xm, y0 - o - .2), floor, 3)
    assert sum(col) - sum(floor) >= 50 and max(abs(a - b) for a, b in zip(col, floor)) >= 24
    # 框以下没有错位衬布（旧的胜局衬布右 3u、下 4u）：框外一圈是旗底
    assert _near(_px(cv, x1 + o + 1.5, ym), P8["ground"], 3) and _near(_px(cv, xm, y1 + o + 1.5), P8["ground"], 3)


@pytest.mark.parametrize("rep,lang,roast", WIN)
def test_r13_win_no_dark_band_and_mark_clear(rep, lang, roast):
    cv, _, _ = _card(rep, lang, roast)
    F, H_ = cv.flag, cv.flag["H"]
    o = RF.R12["frame"]
    floor = RF.R8["win_bands"][2][1]
    top = F["hero"][1] - o
    for x in (3.0, 200.0, 420.0, 546.0):
        y = H_ - 2.0
        while y < top - .2:                                              # 横幅下沿到框外沿上边：一路都是背光金，没有暗线 / 暗缝
            assert _near(_px_raw(cv, x, y), floor, 3), (x, y)
            y += .25
    assert F["v1"][3] == pytest.approx(top)
    # 字标墨迹（含描边和厚度）底边在框外沿上边之上至少 3u；信息条跟着字标基线一起走
    bx = F["mark_box"]
    assert RF.R13["mark_gap"] >= 3.0 and bx[3] <= top - 3.0 + .01           # 3u = 框宽（写死：改常数也要变红）
    m = cv.mark
    assert _mark_lift(cv) >= 0
    assert F["base_y"] == pytest.approx((m["pos"][1] + m["base"]) / cv.k, abs=.01)
    assert F["by"] == pytest.approx(F["base_y"] - charts.S["wide"]["xs"] * charts.REPORT_FONTS["ink"]["num"])
    assert bx[1] >= RF.R10["mark_top"] - .01                            # 上面也没顶到横幅顶的受光档


# ---------------------------------------------------------------- 负局：没有金框，衬布错位、暗藏青
@pytest.mark.parametrize("rep,lang,roast", LOSE)
def test_r13_lose_no_frame_offset_lining(rep, lang, roast, monkeypatch):
    monkeypatch.setattr(RF, "HERO_GROW", 0)
    cv, info, _ = _card(rep, lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["hero"]
    assert "frame" not in F and "mark_box" not in F and F["lining"] == RF.R9A["lining_lose"]
    assert _mark_lift(cv) == 0                                          # 负局字标不让位（没有框）
    ym = (y0 + y1) / 2
    assert _near(_px(cv, x0 - 1.5, ym), P8["ground"], 3)                 # 左、上没有衬布
    assert _near(_px(cv, 300, y1 + 3.5), F["lining"], 3) and _near(_px(cv, 300, y1 + 4.5), P8["ground"], 3)   # 下 4u
    assert _near(_px(cv, x1 + 1.5, ym), F["lining"], 3) and _near(_px(cv, x1 + 3.5, ym), P8["ground"], 3)     # 右 3u
    assert _near(_px(cv, x0 + 6, y0 + .5), P8["patch"], 3) and _near(_px(cv, x1 - .5, ym), P8["patch"], 3)
    assert info["h"] <= 720


# ---------------------------------------------------------------- 右栏：一整块垫布，几何照 r11（u2fix）
def _right_column_spy():
    seen = {}
    plot, radar = charts._plot, charts._team_radar

    def spy_plot(cv, c, pg, lang):
        seen["plot"] = (pg["x0"], pg["x_right"])
        return plot(cv, c, pg, lang)

    def spy_radar(cv, mine, axes, lang, x0, x1, y0, *a, **k):
        seen["radar"] = (x0, x1)
        return radar(cv, mine, axes, lang, x0, x1, y0, *a, **k)
    return seen, {"_plot": spy_plot, "_team_radar": spy_radar}


@pytest.mark.parametrize("rep,lang,roast,mut", [c + (None,) for c in CASES] + [("win", "zh", "", _unscore)])
def test_r13_panel_on_the_grid_and_geometry_unchanged(rep, lang, roast, mut):
    seen, spy = _right_column_spy()
    cv, info, _ = _card(rep, lang, roast, mut=mut, spy=spy)
    F = cv.flag
    w = charts.S["wide"]
    cl, xr = w["curve_col"][0], w["margin"][1]
    assert seen["plot"] == (cl + 32, xr) and seen["radar"] == (cl, xr)   # 垫布不收曲线 / 雷达的左右边界（u2 收了 13u）
    px0, py0, px1, py1 = F["panel"]
    rows = F["rows"]
    assert px0 == max(r[2] for r in rows) + RF.R9C["gutter"] and px1 == F["hero"][2] and py0 == rows[0][1]
    assert py1 >= max(r[3] for r in rows) or py1 == pytest.approx(info["h"] - RF.R12["foot_min"])
    assert py1 <= info["h"] - RF.R12["foot_min"] + .01                   # 卡高不为垫布加高：垫布下沿离卡底至少 4u
    assert info["h"] == math.ceil(max(cv.col_ink["left"], cv.col_ink["right"]) + 12)
    assert _near(_px(cv, px1 - 3, py0 + 60), P8["strip"])                # 曲线那一段也垫上了
    assert _near(_px(cv, px1 - 3, py0 + .4), P8["strip"])                # 上沿没有受光线
    assert _near(_px(cv, px0 + 3, (py0 + py1) / 2), P8["strip"])
    assert _near(_px(cv, px0 - 2, py0 + 20), P8["ground"])               # 布带和垫布之间露出旗底
    assert _near(_px(cv, px1 - 3, py1 + 1), P8["ground"])                # 垫布下沿以下是旗底


def test_r13_tie_and_unscored_heights():
    base = _card("lose", "zh", ZH15)[1]["h"]
    assert _card("lose", "zh", ZH15, mut=_tie1)[1]["h"] == base          # 并列第一不改卡高
    cv, info, _ = _card("win", "zh", "", mut=_unscore)
    ink = max(cv.col_ink["left"], cv.col_ink["right"])
    assert info["h"] == math.ceil(ink + 12) <= 720                       # 没计分那一行：卡高只看两栏墨迹，垫布不加高（u2 是 +6u）
    assert cv.flag["panel"][3] <= info["h"] - RF.R12["foot_min"] + .01


@pytest.mark.parametrize("lang,roast", [("zh", ZH15), ("en", EN34)])
def test_swatch_on_the_grid(lang, roast):
    cv, _, _ = _card("lose", lang, roast)
    F = cv.flag
    x0, y0, x1, y1 = F["swatch"]
    strips = F["rows"]
    assert x1 == F["hero"][2]                                   # 右缘 = 第 1 名通栏右缘
    assert x0 == max(r[2] for r in strips) + RF.R9C["gutter"]  # 左缘 = 布带右缘 + 栏距
    assert any(abs(r[1] - y0) < .01 for r in strips)            # 上缘 = 某条布带的上缘
    assert y1 == max(r[3] for r in strips)                      # 下缘 = 最后一条布带的下缘
    sw = P8["swatch"]
    for x, y in ((x1 - .6, y0 + .6), (x0 + .6, y0 + .6), (x1 - .6, y1 - .6)):   # 直角：四角都是垫布色（没有斜切）
        assert _px(cv, x, y) == sw
    ny = cv.radar["geo"]["ly"] + 50                             # 「金色 = 本队该维最高」收在垫布里
    assert ny + charts.S["wide"]["xs"] / 2 + RF.R9C["note_pad"] <= y1


def test_swatch_aram_does_not_cover_the_best_list():
    cv, info, _ = _card("aram", "zh", "")
    x0, y0, x1, y1 = cv.flag["swatch"]
    assert x1 == cv.flag["hero"][2]
    assert y1 < cv.radar["geo"]["ly"] + 50                      # 雷达下面还有「金色 = …」和各维最高：垫布不往下接
    assert _px(cv, x1 - .6, y0 + .6) == P8["swatch"]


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
            assert max(c[1] for c in ImageChops.difference(a, b).getextrema()) <= 4   # 实测 0；没有 ground_patch 时 20
    assert n >= 2


# ---------------------------------------------------------------- 第 1 名 / 布带 / 名次
def test_first_place_is_readable_on_phone():
    assert RF.HERO_U["name"] * 360 / 550 >= 11
    assert RF.HERO_U["score"] * 360 / 550 >= 14


def test_hero_bars_are_long():
    """第 1 名通栏的 8 维条：起点 256u、到通栏右缘前 12u；每根条比 r7（起点 292u、列距 18u、数值宽 34u：条长 72u）长 ≥ 30%。"""
    cv, _, _ = _card("win", "zh")
    box = [s["dims"] for s in cv.row_slots if s.get("hero")][0]
    d = RF.R8["hero_dims"]
    assert box[0] == pytest.approx(RF.R8["hero_dx"], abs=1) and box[2] <= cv.flag["hero"][2] - 12 + .01
    bar = (box[2] - box[0] - d["colgap"]) / 2 - d["val_w"]
    assert bar >= 1.3 * 72


@pytest.mark.parametrize("lang,word", [("zh", "全场"), ("en", "Overall")])
def test_hero_overall_rank_is_labelled(lang, word):
    cv, _, _ = _card("lose", lang, ZH15 if lang == "zh" else EN34)
    assert cv.flag["hero_trk"][2].startswith(word + " #")


def test_english_titles_fit_two_lines_in_flag_rows():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seamstress", "broadcast.py"), encoding="utf-8").read()
    titles = re.findall(r'^T\("[^"]+", *\d+, *"[^"]*", *"[^"]*", *"([^"]*)"', src, re.M)
    assert len(titles) > 100
    cv = charts._Cv(charts.WIDE_W, 100, "surface3")
    rw = max(cv.ty.width("#10/10", 13, "num"), cv.ty.width("16.0", 21, "num", 600))
    w = charts.S["wide"]
    maxw = int(w["rank_col"][1] - rw - 14) - RF.ROW_TITLE_X
    cut = [t for t in titles if any(ln.endswith("…") for ln in charts._wrap2(cv.ty, t, 13, maxw))]
    assert cut == []
    nx, sr = RF.hero_x()
    assert max(cv.ty.width(t, 13) for t in titles) <= sr - nx     # 第 1 名：称号自己一层，一行放得下


def test_ties_are_marked_with_equals():
    """并列名次写「=2」（行里和雷达图例同一个写法）；没有 r9b 的小字「并列 / TIE」，雷达不挂 keep（叠放以后每个人都看得见）。"""
    cv, _, _ = _card("lose", "zh", ZH15)
    mine = [r for r in cv.team_rows if r["mine"]]
    assert getattr(cv, "radar_keep", None) is None and "keep" not in cv.radar["geo"]
    assert getattr(cv, "rank_draw", None) is None and getattr(cv, "radar_rank_tag", None) is None
    assert "rank_tag" not in cv.radar["geo"]
    assert cv.flag["tied"] == [2]
    r2 = [r for r in mine if r["rank"] == 2]
    assert len(r2) == 2 and all(cv.rank_label(r) == "=2" for r in r2)
    assert all(cv.rank_label(r) is None for r in mine if r["rank"] != 2)
    win, _, _ = _card("win", "zh")
    assert win.flag["tied"] == [] and win.rank_label({"rank": 2}) is None


def test_default_card_has_no_flag_hooks():
    cv, _, _ = _card("lose", "zh", ZH15, skin=False)
    assert not getattr(cv, "flag", None)
    assert getattr(cv, "radar_keep", None) is None and getattr(cv, "rank_label", None) is None
    assert "keep" not in cv.radar["geo"]


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_rows_are_flat_strips(rep):
    """第 2–n 名：一块平的布带（布带色），左端 4u 身份色；没计分那一行左端是灰（不是身份色）。"""
    cv, _, _ = _card(rep, "zh", ZH15 if rep == "lose" else "", mut=_unscore)
    F = cv.flag
    for x0, y0, x1, y1, ok in F["rows"]:
        ym = (y0 + y1) / 2
        assert _near(_px(cv, x1 - 1, y0 + .5), P8["strip"]) and _near(_px(cv, x1 - 1, y1 - .5), P8["strip"])
        assert _near(_px(cv, x1 + 1.5, ym), P8["ground"])                    # 右端平剪，没有剪口 / 毛边
        if not ok:
            assert _near(_px(cv, x0 + 2, ym), RF.mix(P8["strip"], P8["fray"], .35))
    assert any(not r[4] for r in F["rows"])
