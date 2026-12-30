"""[refresh r5] 方向 D「拼旗」：品鉴 r1 的硬 bug 和「必须改」守门（只用 PIL）。

1. 两套色板（藏青 / 墨白）走同一条代码路径：同一张卡的每一次画图调用（坐标、字、字号、字体、对齐）逐条相同，只差颜色
   （BUGS #1 / #2：r4 墨白样张是旧代码出的，看起来像「墨白走了另一条分支」）。
2. 第 1 名布片上的针不压任何字（BUGS #1）。
3. 第 2–n 名的英文称号在拼旗几何里不截断（BUGS #3：称号列 87u → 97u）。
4. 金色只给「本队该维最高」：色板里没有一个装饰色是金色；第 1 名的名次 / 分数不是金色（必须改 ②、BUGS #4）。
5. 第 1 名名字 ≥ 17u、分数 ≥ 21.5u（360 宽下 ≥ 11px / 14px，必须改 ③），卡高 ≤ 720。"""
from __future__ import annotations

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

EN_NAMES = ["Gjqpy Wyyypgjq#EUW", "Pygmy Jiggly Qq Long", "Luxanna Crownguard", "Pygmy Jiggly Qq", "Seamstress Queen"]


def _render(rep, lang, palette, monkeypatch, roast="", names=None):
    log = []
    for name in ("text", "line", "rect", "poly", "dot"):
        orig = getattr(charts._Cv, name)

        def f(self, *a, _o=orig, _n=name, **k):
            if _n == "text":
                w = _o(self, *a, **k)
                font = a[5] if len(a) > 5 else k.get("font", "sans")
                wt = a[6] if len(a) > 6 else k.get("weight", 400)
                anc = a[7] if len(a) > 7 else k.get("anchor", "l")
                log.append((_n, round(a[0], 2), round(a[1], 2), a[2], a[3], (font, wt, anc), round(w, 2)))
                return w
            pts = a[0] if _n == "poly" else a[:4 if _n in ("rect", "line") else 3]
            log.append((_n, repr(pts)))
            return _o(self, *a, **k)
        monkeypatch.setattr(charts._Cv, name, f)
    got = {}
    framed = charts._framed

    def spy(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    monkeypatch.setattr(charts, "_framed", spy)
    rp = TD.rep_of(rep)
    rows = H.rows_of(rp, [None] * 5, lang, names)
    head = dict(charts.head_from_report(rp, lang), roast=roast)
    curve = None if rp.mode in ("ARAM", "CHERRY") else H.P.curve_of(rp)
    info: dict = {}
    with TD.switch(False):
        charts.render_card(rows, head, lang, curve, "wide", info, comments=True, skin=RF.FlagSkin(None, palette, "A", "flat", ""), **H.DIMS)
    monkeypatch.undo()
    return log, got["cv"], info


CASES = [("win", "zh", "", None), ("lose", "en", "Five of you took turns misplaying.", None), ("aram", "zh", "", None),
         ("win", "en", "", EN_NAMES)]


@pytest.mark.parametrize("rep,lang,roast,names", CASES)
def test_palettes_share_one_code_path(rep, lang, roast, names, monkeypatch):
    a, cva, _ = _render(rep, lang, "navy", monkeypatch, roast, names)
    b, cvb, _ = _render(rep, lang, "ink", monkeypatch, roast, names)
    assert cva.flag.get("hero") and cvb.flag.get("hero")
    assert len(a) == len(b)
    assert [i for i, (x, y) in enumerate(zip(a, b)) if x != y] == []
    for k in ("stage", "hero", "pin", "rows", "hem", "fray", "hero_text"):
        assert cva.flag.get(k) == cvb.flag.get(k), k


@pytest.mark.parametrize("rep,lang,roast,names", CASES)
@pytest.mark.parametrize("palette", ["navy", "ink"])
def test_pin_clear_of_text_and_card_height(rep, lang, roast, names, palette, monkeypatch):
    log, cv, info = _render(rep, lang, palette, monkeypatch, roast, names)
    px0, py0, px1, py1 = cv.flag["pin"]
    hx0, hy0, hx1, hy1 = cv.flag["hero"]
    for e in log:
        if e[0] != "text" or not (hy0 - 2 <= e[2] <= hy1 + 2):
            continue
        x, y, s, u, w = e[1], e[2], e[3], e[4], e[6]
        anc = e[5][2]
        bx = x - w if anc == "r" else (x - w / 2 if anc == "m" else x)
        hit = not (bx + w <= px0 or px1 <= bx or y + .62 * u <= py0 or py1 <= y - .62 * u)
        assert not hit, f"针压住了「{s}」"
    assert info["h"] <= 720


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
    assert max(cv.ty.width(t, 13) for t in titles) <= RF.HERO_SR - 46     # 第 1 名：称号自己一层，一行放得下


def _near(c, g, tol=40):
    return sum((int(c[i]) - g[i]) ** 2 for i in range(3)) ** .5 <= tol


@pytest.mark.parametrize("palette", ["navy", "ink"])
def test_gold_only_means_team_best(palette):
    P = RF.PALETTES[palette]
    theme = (P.get("charts") or {})
    gold = charts._rgb(theme.get("gold") or charts.S["gold"])
    deco = {k: v for k, v in P.items() if isinstance(v, tuple) and len(v) == 3 and all(isinstance(x, int) for x in v)}
    assert [k for k, v in deco.items() if _near(v, gold)] == []
    assert not _near(P["first"], gold) and not _near(P["pin_head"], gold) and not _near(P["hem"], gold)


def test_first_place_is_readable_on_phone():
    assert RF.HERO_U["name"] * 360 / 550 >= 11
    assert RF.HERO_U["score"] * 360 / 550 >= 14
