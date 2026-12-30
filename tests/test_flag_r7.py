"""[refresh r7] 方向 D「拼旗」+ 线上蓝金配色（色板 "live"）的守门（只用 PIL）。

1. live 色板的每个颜色都来自 charts 默认主题（线上卡）的色值；不是原值的只有衬布 / 布厚（bg 和黑按固定比例混）和第 1 名布片
   （surface2 按线上 surface2_a 叠在 surface3 上）。
2. live 的金色只在胜局字标；第 1 名 / 针 / 包边不是金。charts 不换主题（整张卡 = 默认主题，「本队该维最高」= 线上的金）。
3. live 和藏青走同一条画图代码（平面字标时每一次画图调用逐条相同，只差颜色）。
4. live-b（斜面字标）= charts.mark_layers 那枚字标，动图不加呼吸外发光；平面 / 斜面两种字标卡高一样。
5. 第 1 名的全场名次前有「全场」/「Overall」；第 2–5 名行下沿一整条缝线 ≥ 1.5u，剪口齿深 ≥ 3u。"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIL = pytest.importorskip("PIL")

import hof_identity as H  # noqa: E402
import test_flag_r5 as R5  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts, report_flag as RF  # noqa: E402

LIVE = RF.PALETTES["live"]
DERIVED = {"lining", "ledge", "patch", "shadow", "glint"}


def _base(name):
    return charts._rgb(dict.__getitem__(charts.REPORT_STYLE, name))


def test_live_colors_come_from_the_live_theme():
    live = {_base(k) for k, v in dict.items(charts.REPORT_STYLE) if isinstance(v, str) and v.startswith("#") and len(v) == 7}
    off = [k for k, v in LIVE.items() if isinstance(v, tuple) and k not in DERIVED and tuple(v) not in live]
    assert off == []
    assert LIVE["patch"] == RF._live_mix("surface3", "surface2", charts.REPORT_STYLE["surface2_a"])
    assert "charts" not in LIVE and RF.FlagSkin(None, "live", "A", "flat", "").theme is None


def test_live_gold_only_on_the_win_mark():
    gold = _base("gold")
    deco = {k: v for k, v in LIVE.items() if isinstance(v, tuple) and len(v) == 3}
    assert [k for k, v in deco.items() if R5._near(v, gold)] == ["mark_win"]
    assert LIVE["first"] == _base("gwen_hi")


@pytest.mark.parametrize("rep,lang,roast,names", R5.CASES)
def test_live_shares_one_code_path(rep, lang, roast, names, monkeypatch):
    a, cva, _ = R5._render(rep, lang, "navy", monkeypatch, roast, names)
    b, cvb, _ = R5._render(rep, lang, "live", monkeypatch, roast, names)
    assert len(a) == len(b)
    assert [i for i, (x, y) in enumerate(zip(a, b)) if x != y] == []
    for k in ("stage", "hero", "pin", "rows", "hem", "fray", "hero_text", "hero_trk"):
        assert cva.flag.get(k) == cvb.flag.get(k), k


def _card(rep, lang, mark, roast=""):
    rp = TD.rep_of(rep)
    rows = H.rows_of(rp, [None] * 5, lang, None)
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
            charts.render_card(rows, head, lang, curve, "wide", info, comments=True, skin=RF.FlagSkin(None, "live", "A", mark, ""),
                               **H.DIMS)
    finally:
        charts._framed = framed
    return got["cv"], info


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_live_b_uses_the_live_bevel_mark(rep):
    cva, ia = _card(rep, "zh", "flat")
    cvb, ib = _card(rep, "zh", "bevel")
    assert cva.mark.get("flat") and not cvb.mark.get("flat")
    assert cvb.mark["glow"] is False                            # 动图只扫光
    assert ia["h"] == ib["h"] <= 720


@pytest.mark.parametrize("lang,word", [("zh", "全场"), ("en", "Overall")])
def test_hero_overall_rank_is_labelled(lang, word):
    cv, _ = _card("lose", lang, "flat")
    assert cv.flag["hero_trk"][2].startswith(word + " #")


def test_row_seam_and_pinking_are_visible_at_550():
    assert RF.ROW_SEAM["w"] * 550 / charts.WIDE_W >= 1.5
    assert RF.ROW_PINK[1] * 550 / charts.WIDE_W >= 3
    assert RF.ROW_SEAM["dash"][1] * 550 / charts.WIDE_W >= 1.0 and RF.ROW_SEAM["dash"] != RF.BASTE   # 针眼看得见、和疏缝分得开
