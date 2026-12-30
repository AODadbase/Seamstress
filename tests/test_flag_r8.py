"""[refresh r8] 方向 D「拼旗」第 8 轮（色板 "r8" + 字标 "game"）的守门（只用 PIL）。

1. 胜负两套情绪色：胜局横幅是亮金、卡的亮度重心在上方；负局横幅炭灰；横幅上的字对横幅 ≥ 7。
2. 输局的全队一句话是横幅的标题：字号 ≥ 28u、白字。
3. 去装饰：没有别针 / 折角 / 包边 / 毛边 / 卷尺；评分线是实线。
4. 第 1 名通栏的 8 维条比 r7 长 ≥ 40%。
5. 雷达只描本队前三 + 我（charts 钩子 cv.radar_keep）；名次并列写「=2」（charts 钩子 cv.rank_label）。
6. 标题字：中文得意黑（线上字标同一个字），英文 Chakra Petch（report-num）；动图只扫光。卡高 ≤ 720。"""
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


def _card(rep, lang, roast="", palette="r8", mark="game"):
    rp = TD.rep_of(rep)
    rows = TD.lose_tie(rep, H.rows_of(rp, [None] * 5, lang, None))  # 负局本队并列第 2（评分 v4 之后由夹具还原）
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
            charts.render_card(rows, head, lang, curve, "wide", info, comments=True, skin=RF.FlagSkin(None, palette, "A", mark),
                               **H.DIMS)
    finally:
        charts._framed = framed
    return got["cv"], info


def _mean_lum(img, box):
    from PIL import ImageStat
    return ImageStat.Stat(img.convert("L").crop(box)).mean[0]


def test_win_banner_is_bright_and_the_top_is_the_brightest():
    cv, info = _card("win", "zh")
    cl, _ = _card("lose", "zh", ZH15)
    k = cv.k
    H_ = cv.flag["H"]
    w = round(charts.WIDE_W * k)
    ban = _mean_lum(cv.img, (0, 0, w, round(H_ * k)))
    body = _mean_lum(cv.img, (0, round(H_ * k), w, round(info["h"] * k)))
    lose = _mean_lum(cl.img, (0, 0, w, round(H_ * k)))
    assert ban > 150 and ban > 3 * body                         # 亮度重心在上方
    assert lose < 90 and ban > 2 * lose                       # 胜负一眼分开（不看字）
    assert cv.flag["band"] == RF.PALETTES["r8"]["stage_win"]


def test_banner_text_contrast():
    win, lose = RF._banner_ink(False), RF._banner_ink(True)
    for _, band in RF.R8["win_bands"]:
        assert RF._contrast(win["text"], band) >= 7 and RF._contrast(win["muted"], band) >= 4.5
    for _, band in RF.R8["lose_bands"][1:]:
        assert RF._contrast(lose["text"], band) >= 7 and RF._contrast(lose["muted"], band) >= 4.5


@pytest.mark.parametrize("lang,roast", [("zh", ZH15), ("en", EN34)])
def test_lose_roast_is_the_headline(lang, roast):
    cv, info = _card("lose", lang, roast)
    sl = cv.flag["slot"]
    assert sl["kind"] == "roast" and sl["u"] >= 28 and len(sl["lines"]) <= 2
    assert "".join(sl["lines"]).replace(" ", "") == roast.replace(" ", "")
    assert info["h"] <= 720


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_no_small_decorations(rep):
    cv, _ = _card(rep, "zh", ZH15 if rep == "lose" else "")
    for k in ("pin", "hem", "fray", "tape"):
        assert k not in cv.flag, k
    assert cv.bar_style["scored"] is None                       # 评分线实线（不再是虚线下划线）


def test_hero_bars_are_longer_than_r7():
    a, _ = _card("win", "zh", palette="live", mark="bevel")
    b, _ = _card("win", "zh")
    wa = [s["dims"] for s in a.row_slots if s.get("hero")][0]
    wb = [s["dims"] for s in b.row_slots if s.get("hero")][0]
    assert (wb[2] - wb[0]) >= 1.15 * (wa[2] - wa[0])
    d = RF.R8["hero_dims"]
    bar = lambda w, hd: (w - hd["colgap"]) / 2 - hd["val_w"]          # noqa: E731（列宽 − 数值宽；维度名宽两版相同）
    assert bar(wb[2] - wb[0], d) >= 1.4 * bar(wa[2] - wa[0], RF.HERO_DIMS) - 20


def test_radar_keeps_top3_and_me_and_ties_are_marked():
    cv, _ = _card("lose", "zh", ZH15)
    mine = [r for r in cv.team_rows if r["mine"]]
    keep = set(cv.radar_keep)
    for i, r in enumerate(mine):
        assert (i in keep) == bool(r["scored"] and (r["rank"] <= 3 or r["me"]))
    assert cv.radar["geo"]["keep"] == tuple(sorted(keep))
    tied = cv.flag["tied"]
    assert tied == [2]
    r2 = [r for r in mine if r["rank"] == 2]
    assert len(r2) == 2 and all(cv.rank_label(r) == "=2" for r in r2)
    assert all(cv.rank_label(r) is None for r in mine if r["rank"] != 2)


def test_default_card_has_no_r8_hooks():
    cv, _ = _card("lose", "zh", ZH15, palette="live", mark="bevel")
    assert getattr(cv, "radar_keep", None) is None and getattr(cv, "rank_label", None) is None
    assert "keep" not in cv.radar["geo"]


@pytest.mark.parametrize("lang,font", [("zh", "report-display.ttf"), ("en", "report-num.ttf")])
def test_game_title_font(lang, font):
    word = {"zh": "胜利", "en": "VICTORY"}[lang]
    assert os.path.basename(RF.game_font(word, lang)) == font
    cv, info = _card("win", lang)
    assert cv.mark["glow"] is False and info["h"] <= 720
