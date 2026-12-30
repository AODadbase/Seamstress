"""[refresh r6] 方向 D「拼旗」换配乐屏 R7 定稿色板（提案）后的守门（只用 PIL）。

1. 墨白：蓝（--acc 系）只出现在第 1 名（名次 / 分数 / 评分回针 / 针上的线）和「我」；装饰色里没有蓝、没有金。
2. 墨白第 1 名 = 蓝线 + 珍珠别针头（不是蓝针头）。
3.「本队该维最高」B 版（flag-ink-nogold）：整张卡没有金色像素；默认主题 / A 版不登记 BEST_MARK（默认卡逐字节不变）。
4. 钻石卡里第 2–5 名布带的面 = 钻石画布的底（不叠色板布带色）。"""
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

ACC = {(0x7B, 0xA4, 0xF0), (0xB4, 0xCC, 0xFF), (0x3E, 0x5F, 0xAE)}     # palette.json ink --acc / --acc-hi / --acc-lo
BLUE_OK = {"first", "hero_thread", "pin_thread"}


def _blue(c) -> bool:
    r, g, b = c[:3]
    return b - max(r, g) > 40


def test_ink_blue_only_for_first_and_me():
    P = RF.PALETTES["ink"]
    deco = {k: v for k, v in P.items() if isinstance(v, tuple) and len(v) == 3 and all(isinstance(x, int) for x in v)}
    assert sorted(k for k, v in deco.items() if _blue(v)) == sorted(BLUE_OK)
    assert all(tuple(deco[k]) in ACC for k in BLUE_OK)
    th = P["charts"]
    assert [k for k, v in th.items() if _blue(charts._rgb(v))] == ["gwen", "gwen_hi", "lavender"]   # 「我」的名字 / 评分条 / 标记条


def test_ink_first_is_pearl_pin_and_blue_thread():
    P = RF.PALETTES["ink"]
    assert P["pin_head"] == (0xEF, 0xE8, 0xD6) and not _blue(P["pin_head"])
    assert _blue(P["hero_thread"]) and _blue(P["pin_thread"])


def test_best_mark_only_for_nogold_theme():
    assert set(charts.BEST_MARK) == {"flag-ink-nogold"}
    assert RF.FlagSkin(None, "ink", "A", "flat", "").theme == "flag-ink"
    assert RF.FlagSkin(None, "ink", "B", "flat", "").theme == "flag-ink-nogold"
    assert RF.FlagSkin(None, "navy", "B", "flat", "").theme is None


def _gold_px(img, gold, tol=12):
    """金色像素数；不数左边 16u（第 2–5 名的身份色包边：橙色 p4 的抗锯齿边缘有二十来个像素落在金色附近，是身份色不是金色）。
    tol = 12（RGB 各分量差之和）：雷达里橙色 p4 顶点和骨白圈之间的抗锯齿在 30 以内会有几个像素。"""
    im = img.convert("RGB")
    im = im.crop((round(16 * im.width / charts.WIDE_W), 0, im.width, im.height))
    n = 0
    for c, (r, g, b) in im.getcolors(im.width * im.height):
        if abs(r - gold[0]) + abs(g - gold[1]) + abs(b - gold[2]) <= tol:
            n += c
    return n


@pytest.mark.parametrize("rep,lang", [("win", "zh"), ("aram", "en")])
def test_nogold_card_has_no_gold(rep, lang):
    import io
    from PIL import Image
    rp = TD.rep_of(rep)
    rows = H.rows_of(rp, [None] * 5, lang, None)
    head = dict(charts.head_from_report(rp, lang), roast="")
    curve = None if rp.mode in ("ARAM", "CHERRY") else H.P.curve_of(rp)
    out = {}
    for best in ("A", "B"):
        info: dict = {}
        with TD.switch(False):
            png = charts.render_card(rows, head, lang, curve, "wide", info, comments=True, skin=RF.FlagSkin(None, "ink", best, "flat", ""),
                                     **H.DIMS)
        out[best] = _gold_px(Image.open(io.BytesIO(png)), charts._rgb(RF.PALETTES["ink"]["charts"]["gold"]))
    assert out["A"] > 200 and out["B"] == 0
