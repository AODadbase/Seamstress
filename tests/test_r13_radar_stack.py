"""战报卡 r13 拼旗皮肤 × 雷达叠放（实现 PR 1）的守门（只用 PIL）。

- 关掉叠放（charts.RADAR_SPIN = True，旧的置顶 + 轮换）和打开叠放比：两种皮肤、胜负、中英，画布上的差别只在雷达那一块
  （雷达框 + 叠放后上移的那句金色说明）；r13 的那一块在右栏垫布里面。卡高、垫布、其余像素一笔不差。
- r13 图例的名次和卡上同一个写法（并列「=2」）；默认卡照旧写数字。
- r13 的几个定稿值写死在这里（改常数也要变红）：金框色 #F7C54A 只在胜局；胜局中文字标上移 6.33u、英文不动；横幅下沿没有暗带。
- 叠放后的 GIF：默认档（第 0 档）、编码 1 次、≤ 1 MiB 的 92%；雷达不动，一圈 = 前导 + 扫光 + 停留。"""
from __future__ import annotations

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PIL = pytest.importorskip("PIL")

import hof_identity as H  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts as C, report_flag as RF  # noqa: E402

ZH15 = "这把不是对面赢的，是你们送的。"
EN34 = "They didn't win it. You gave it."
_CACHE: dict = {}
_CACHE_MAX = 4                                                  # 一张画布 6 px/u 约 60 MB：只留最近几张（整套测试共用一个进程）


def _card(skin, rep, lang, spin=False, motion="", spy=None):
    """真实管线出一张卡：skin = "default"（默认卡）/ "r13"（FlagSkin）。返回 (cv, info, png)。"""
    key = (skin, rep, lang, spin, motion)
    if spy is None and key in _CACHE:
        _CACHE[key] = _CACHE.pop(key)                               # 最近用过的排到最后
        return _CACHE[key]
    rp = TD.rep_of(rep)
    rows = TD.lose_tie(rep, H.rows_of(rp, [None] * 5, lang, None))  # 负局本队并列第 2（评分 v4 之后由夹具还原）
    roast = (ZH15 if lang == "zh" else EN34) if rep == "lose" else ""
    head = dict(C.head_from_report(rp, lang), roast=roast)
    curve = None if rp.mode in ("ARAM", "CHERRY") else H.P.curve_of(rp)
    got = {}
    framed, spin0 = C._framed, C.RADAR_SPIN

    def keep_cv(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    C._framed = keep_cv
    C.RADAR_SPIN = spin
    try:
        info: dict = {}
        sk = RF.FlagSkin(None) if skin == "r13" else None
        with TD.switch(False):
            png = C.render_card(rows, head, lang, curve, "wide", info, comments=True, motion=motion, skin=sk, **H.DIMS)
    finally:
        C._framed, C.RADAR_SPIN = framed, spin0
    out = got["cv"], info, png
    if spy is None:
        _CACHE[key] = out
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
    return out


CARDS = [(s, r, lg) for s in ("default", "r13") for r in ("win", "lose") for lg in ("zh", "en")]


@pytest.mark.parametrize("skin,rep,lang", CARDS)
def test_stack_changes_only_the_radar_block(skin, rep, lang):
    """叠放只改雷达那一块：和旧画法（RADAR_SPIN = True）比，画布差别框在雷达框 + 金色说明那一行里；卡高不变；r13 的那一块
    在右栏垫布里（不溢出垫布）。"""
    new, ni, _ = _card(skin, rep, lang)
    old, oi, _ = _card(skin, rep, lang, spin=True)
    assert new.radar["stack"] is True and old.radar["stack"] is False
    assert ni["h"] == oi["h"] and new.img.size == old.img.size
    assert new.radar["box"] == old.radar["box"] and new.radar["geo"] == old.radar["geo"]
    from PIL import ImageChops
    d = ImageChops.difference(new.img.convert("RGB"), old.img.convert("RGB")).getbbox()
    assert d is not None                                                  # 真的变了
    g, k = new.radar["geo"], new.k
    xs = g.get("xs", C.S["wide"]["xs"])
    bx0, by0, bx1, by1 = new.radar["box"]
    allow = (bx0, by0, bx1, max(by1, g["ly"] + 50 + xs))                  # 旧画法的金色说明在 ly + 50（框外），叠放后上移到 ly + 30
    assert d[0] >= allow[0] * k - 1 and d[1] >= allow[1] * k - 1 and d[2] <= allow[2] * k + 1 and d[3] <= allow[3] * k + 1, (d, allow)
    if skin == "r13":
        px0, py0, px1, py1 = new.flag["panel"]
        assert new.flag["panel"] == old.flag["panel"]
        assert px0 * k - 1 <= d[0] and d[2] <= px1 * k + 1 and py0 * k - 1 <= d[1] and d[3] <= py1 * k + 1, (d, new.flag["panel"])


def test_r13_skin_hangs_no_radar_keep():
    for rep in ("win", "lose"):
        cv, _, _ = _card("r13", rep, "zh")
        assert getattr(cv, "radar_keep", None) is None and "keep" not in cv.radar["geo"]
        assert not hasattr(C, "RADAR_FAINT") and not hasattr(C, "STACK_KEEP_FADE")
    assert set(C.RADAR_COINCIDE) == {"t", "how", "dash"} and C.RADAR_COINCIDE["how"] == "dash"


@pytest.mark.parametrize("skin,want", [("r13", ["1", "=2", "=2", "4", "5"]), ("default", ["1", "2", "2", "4", "5"])])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_legend_rank_matches_the_card(skin, want, lang, monkeypatch):
    """负局样张里第 2 名并列：r13 图例写「=2」（和卡上那一列同一个写法），默认卡照旧写「2」。"""
    seen = []
    real = C._legend_rank
    monkeypatch.setattr(C, "_legend_rank", lambda cv, r: seen.append(real(cv, r)) or seen[-1])
    _card(skin, "lose", lang, spy=True)
    assert seen == want


def _mark_lift(cv):
    """字标比自然位置（墨迹垂直中心 = 横幅半高 + 1u）上移了多少 u。"""
    _l, t_, _r, b_ = cv.mark["ink"]
    natural = max(0, round((cv.flag["H"] / 2 + 1.0) * cv.k - (t_ + b_) / 2))
    return (natural - cv.mark["pos"][1]) / cv.k


def test_r13_approved_values_are_pinned():
    """定稿值写死（改常数测试跟着变红）：金框色 #F7C54A、框宽 3u；胜局中文字标上移 6.33u，英文不动；负局没有框、字标不动、
    衬布 = r9a 暗藏青 #1E2545（右 3u、下 4u 错位）。"""
    assert RF.R13["frame_win"] == (0xF7, 0xC5, 0x4A) and RF.R12["frame"] == 3.0
    for lang, lift in (("zh", 6.33), ("en", 0.0)):
        cv, _, _ = _card("r13", "win", lang)
        x0, y0, x1, y1 = cv.flag["hero"]
        assert cv.flag["frame"] == (x0 - 3.0, y0 - 3.0, x1 + 3.0, y1 + 3.0)
        px = cv.img.getpixel((round((x0 - 1.5) * cv.k), round(((y0 + y1) / 2) * cv.k)))[:3]
        assert max(abs(a - b) for a, b in zip(px, (0xF7, 0xC5, 0x4A))) <= 4, px
        assert _mark_lift(cv) == pytest.approx(lift, abs=.34), lang                 # 1 px = 1/3u
    for lang in ("zh", "en"):
        cv, _, _ = _card("r13", "lose", lang)
        assert "frame" not in cv.flag and cv.flag["lining"] == RF.R9A["lining_lose"] == (0x1E, 0x25, 0x45)   # 负局没有金框
        assert _mark_lift(cv) == 0
        x0, y0, x1, y1 = cv.flag["hero"]
        px = cv.img.getpixel((round((x1 + 1.5) * cv.k), round(((y0 + y1) / 2) * cv.k)))[:3]
        assert px == (0x1E, 0x25, 0x45), px


def test_r13_win_header_has_no_dark_band():
    """横幅下沿到金框外沿上边一路是横幅背光金（没有 r11 的 2u 暗线 + 8u 旗底缝）。"""
    cv, _, _ = _card("r13", "win", "zh")
    H_, top = cv.flag["H"], cv.flag["hero"][1] - 3.0
    floor = RF.R8["win_bands"][2][1]
    for x in (3.0, 420.0, 470.0, 546.0):                                  # 避开字标墨迹
        y = H_ - 2.0
        while y < top - .2:
            px = cv.img.getpixel((round(x * cv.k), round(y * cv.k)))[:3]
            assert max(abs(a - b) for a, b in zip(px, floor)) <= 3, (x, y, px)
            y += .5


@pytest.mark.parametrize("skin,rep,lang", [("default", "win", "zh"), ("default", "lose", "en"), ("r13", "win", "zh"), ("r13", "lose", "zh"),
                                           ("r13", "win", "en"), ("r13", "lose", "en")])
def test_stacked_gif_fits_the_default_tier(skin, rep, lang):
    """叠放后的 GIF：第 0 档、编码 1 次、≤ 1 MiB 的 92%；一圈 = 前导 + 扫光 + 停留（没有雷达帧）；每一帧的雷达框和第 0 帧一样。
    r13 拼旗卡走定稿动效（report_motion，PR 2）：一圈 7 000 ms、循环 3 次（雷达照样不动）；默认卡照旧。"""
    from PIL import Image, ImageChops, ImageSequence
    cv, info, png = _card(skin, rep, lang, motion="gif")
    g = info["gif"]
    assert info["motion"] and g["plan"] == 0 and g["encodes"] == 1
    assert len(info["motion"]) == g["bytes"] <= .92 * C.MAX_BYTES, g
    sweep = C.MARK["frames"] * C.MARK["frame_ms"]
    if skin == "r13":
        from seamstress import report_motion as RM
        assert g["motion"] == rep and g["loop_ms"] == RM.LOOP_MS and g["loops"] == RM.LOOPS, g
    else:
        assert g["loop_ms"] == C.MARK["lead_ms"] + sweep + C.MARK["hold_ms"], g
    im = Image.open(io.BytesIO(info["motion"]))
    sc = im.width / cv.w
    box = tuple(round(v * sc) for v in cv.radar["box"])
    f0 = None
    for f in ImageSequence.Iterator(im):
        c = f.convert("RGB").crop(box)
        if f0 is None:
            f0 = c
        else:
            assert ImageChops.difference(c, f0).getbbox() is None


def test_spin_is_off_by_default():
    """线上走叠放：RADAR_SPIN 默认关（临时开关，下一个 PR 连轮换代码一起删）。"""
    assert C.RADAR_SPIN is False


@pytest.mark.parametrize("skin", ["default", "r13"])
def test_gold_note_moves_up_into_the_name_line(skin, monkeypatch):
    """叠放没有置顶的人，图例下面不写名字那一行：「金色 = 本队该维最高」上移一行（ly + 30，原来 ly + 50），还在雷达框里。"""
    seen = []
    real = C._Cv.text

    def spy(self, x, y, s, u, *a, **k):
        seen.append((s, y))
        return real(self, x, y, s, u, *a, **k)
    monkeypatch.setattr(C._Cv, "text", spy)
    cv, _, _ = _card(skin, "win", "zh", spy=True)
    note = C.TEXT["zh"]["gold_note"]
    ys = [y for s, y in seen if s == note]
    g = cv.radar["geo"]
    assert ys == [g["ly"] + 30], ys
    assert ys[0] + C.S["wide"]["xs"] / 2 <= cv.radar["box"][3]
