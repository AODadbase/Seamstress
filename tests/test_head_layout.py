"""页眉版式参数（charts.HEAD_LAYOUT / cv.head_layout，宗师刊头 PR A）。皮肤在 ground 里声明，不声明 = 默认卡逐字节不变。
这里用测试里的假皮肤（只有 ground，在里面声明版式）驱动，不依赖任何一个称号的画法：
- 不声明 / 声明空表 / 声明全是默认值：和不带皮肤的卡逐字节相同。
- grow：页眉以下整体下移 grow，字标、信息条、页眉区一个像素不变；下移的那一段和原来逐像素相同。
- 加高后超过高度上限：先撤掉加高重排（皮肤看得到 cv.no_grow）、记一行带原因的日志；撤完的卡 = 不加高的卡。
- meta_by / meta_xr：只挪信息条，字标那一块不变。mark_dx / mark_dy：字标整块平移，信息条默认跟着字标基线。
- 写错的键 / 负的加高：这层皮肤不成立，按退路出图（不丢卡）、记日志。
- 本机小窗（不画字标）不加高。
- grow_back：撤回加高时退到这一档（宗师刊头本身就高一截），不是整个撤掉；写反（比 grow 大）= 写错。
- 雷达垫底钩子（cv.radar_under）：不挂 / 挂了什么都不做 = 逐字节不变；挂了 → 雷达块垫在皮肤的面上，雷达里的半透明线
  按面色预混；钩子出错 → 这张卡退一级（假皮肤没有下一级 = 默认卡），不丢卡。
- 分段换色（cv.seg_tint）：不声明 / 空表 = 逐字节不变；每个段名换了色只动那一段（雷达的动图逐帧重画同样换）；
  写错（段名、色名、色值）→ 退一级、记日志。
- 变异：撤回时忘了 grow_back、雷达垫底忘了换面色、每个段名漏套换色，上面的检查都抓得到。
"""
from __future__ import annotations

import io
import logging
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops  # noqa: E402

import test_report_dims as H  # noqa: E402
from seamstress import charts as C  # noqa: E402

K = C.SCALE                                                  # 导出 px / u


def canvas_of(rep, skin, **kw):
    """(画布 RGB, 卡高 u, k)：_card_wide 画完、出图之前的那张画布（出图要量化调色板：内容一变，整张图的颜色都会差一两级，
    逐像素比只能比量化之前的画布）。"""
    got = {}
    real = C._card_wide

    def spy(*a, **k):
        out = real(*a, **k)
        got["out"] = out
        return out
    mp = pytest.MonkeyPatch()
    mp.setattr(C, "_card_wide", spy)
    try:
        card(rep, skin, **kw)
    finally:
        mp.undo()
    cv, w, h, cut = got["out"]
    return cv.img.convert("RGB").crop((0, 0, cv.img.width, round(h * cv.k))), h, cv.k, cv


class Stub:
    """假皮肤：ground 里声明 head_layout，记下每次调用时看到的 cv.no_grow。"""

    def __init__(self, layout=None):
        self.layout = layout
        self.seen: list = []

    def ground(self, cv, rows, head):
        self.seen.append(bool(getattr(cv, "no_grow", False)))
        if self.layout is not None:
            cv.head_layout = dict(self.layout)


@pytest.fixture(scope="module")
def rep():
    return H.rift(3, True)


def card(rep, skin=None, comments=True, mark=True, info=None):
    lang = "zh"
    return C.render_card(H.rows_of(rep, lang), C.head_from_report(rep, lang), lang, H.curve_of(rep), "wide",
                         info if info is not None else {}, comments=comments, skin=skin, mark=mark, **H.DIMS)


def img(png):
    return Image.open(io.BytesIO(png)).convert("RGB")


def test_undeclared_and_default_layout_are_byte_identical(rep):
    plain = card(rep)
    for lay in (None, {}, dict(C.HEAD_LAYOUT), {"grow": 0}, {"meta_by": None, "meta_xr": None}, {"mark_dx": 0, "mark_dy": 0},
                {"grow_back": 0}):
        assert card(rep, Stub(lay)) == plain, lay


GLOW = 4.0                                                   # 字标「胜利」的软光垂到正文起点以下多少 u（实测 2.6u）


@pytest.mark.parametrize("grow", [8, 20])
def test_grow_moves_only_the_body(rep, grow):
    a, h0, k, cva = canvas_of(rep, Stub({}))
    b, h1, _, cvb = canvas_of(rep, Stub({"grow": grow}))
    d = round(grow * k)
    assert h1 == h0 + grow and b.height == a.height + d and cvb.head_grow == grow
    w = a.width
    body = round(C.S["wide"]["body_y"] * k)
    # 页眉区（正文起点以上）：字标、信息条一个像素不变
    assert ImageChops.difference(a.crop((0, 0, w, body)), b.crop((0, 0, w, body))).getbbox() is None
    # 正文起点以下：整体下移 d，逐像素相同。唯一的例外是字标的软光：它垂到正文起点下面 ~2.6u，叠在第一行名字的上缘；
    # 加高以后名字离开了这团光（光留在原地、名字下移），这一小块（字标宽 + 6u、正文起点往下 GLOW）两张图本来就该不同。
    gx = round((cva.mark_span[1] + 6) * k)
    gh = round(GLOW * k)
    lo_a, lo_b = a.crop((0, body, w, a.height)), b.crop((0, body + d, w, b.height))
    lo_a.paste((0, 0, 0), (0, 0, gx, gh))
    lo_b.paste((0, 0, 0), (0, 0, gx, gh))
    assert ImageChops.difference(lo_a, lo_b).getbbox() is None
    # 那一小块以外，插进去的那一段只有卡底色（每一行都和正文起点上面那一行一样）
    band = b.crop((gx, body + gh, w, body + d))
    ref = a.crop((gx, body - 1, w, body)).resize((w - gx, d - gh))
    assert ImageChops.difference(band, ref).getbbox() is None
    # 字标的软光本身没动：b 里正文起点往下 GLOW 那一段（名字已经下移走了）和 a 里同一段只差名字的墨迹
    ga, gb = a.crop((0, body, gx, body + gh)), b.crop((0, body, gx, body + gh))
    diff = ImageChops.difference(ga, gb).convert("L").point(lambda v: 255 if v > 0 else 0)
    assert diff.getbbox() is None or diff.getbbox()[0] >= round(30 * k)          # 第一行最左的墨迹（身份色条）在 35u, diff.getbbox()


def test_grow_over_limit_backs_off_with_log(rep, caplog):
    info0 = {}
    plain = card(rep, Stub({}), info=info0)
    lim = C.S["wide"]["dims"]["max_h"]
    grow = lim - info0["h"] + 5                                # 加了就超过上限
    st = Stub({"grow": grow})
    info = {}
    with caplog.at_level(logging.INFO, logger=C.log.name):
        got = card(rep, st, info=info)
    assert got == plain and info["h"] == info0["h"] <= lim
    assert st.seen == [False, True]                            # 第一遍加高，第二遍皮肤看到 no_grow
    msgs = [r.getMessage() for r in caplog.records if "刊头加高" in r.getMessage()]
    assert len(msgs) == 1 and f"{grow:.1f}u" in msgs[0] and "上限 720" in msgs[0]
    assert info["comment_rows"] == info0["comment_rows"]      # 撤加高就够了：短评没有因此被去掉


def test_grow_that_fits_keeps_comments(rep):
    info0 = {}
    card(rep, Stub({}), info=info0)
    room = C.S["wide"]["dims"]["max_h"] - info0["h"]
    assert room >= 1
    info = {}
    card(rep, Stub({"grow": room}), info=info)
    assert info["h"] == info0["h"] + room and info["comment_rows"] == info0["comment_rows"]


def test_meta_moves_only_the_meta_strip(rep):
    a, h0, k, _ = canvas_of(rep, Stub({}))
    b, h1, _, cvb = canvas_of(rep, Stub({"meta_by": 38, "meta_xr": 520}))
    assert h0 == h1 and cvb.meta_cy == 38
    box = ImageChops.difference(a, b).getbbox()
    assert box is not None
    # 只有信息条那一块变了：在字标右边、正文起点以上（字标的墨迹 / 正文一个像素都没动）
    assert box[0] > 120 * k and box[3] <= C.S["wide"]["body_y"] * k, box


def test_mark_moves_with_its_roast(rep):
    a, h0, k, cva = canvas_of(rep, Stub({}))
    b, h1, _, cvb = canvas_of(rep, Stub({"mark_dx": 6, "mark_dy": 12}))
    assert h0 == h1
    assert cvb.mark_span == (cva.mark_span[0] + 6, cva.mark_span[1] + 6)
    body = round(C.S["wide"]["body_y"] * k)
    # 字标整块平移 (6, 12)u：a 里字标那一块 = b 里平移后的那一块（信息条跟着字标基线下移 12u，在字标右边，不在这一块里）
    x0, x1 = round(cva.mark_span[0] * k), round((cva.mark_span[1] + 4) * k)
    dx, dy = round(6 * k), round(12 * k)
    top = round(4 * k)
    ra = a.crop((x0, top, x1, body - dy))
    rb = b.crop((x0 + dx, top + dy, x1 + dx, body))
    assert ImageChops.difference(ra, rb).getbbox() is None
    assert cvb.meta_cy == cva.meta_cy + 12                    # 信息条默认跟着字标的基线
    c, _, _, cvc = canvas_of(rep, Stub({"mark_dx": 6, "mark_dy": 12, "meta_by": cva.meta_cy}))
    assert cvc.meta_cy == cva.meta_cy                          # meta_by 另给就不跟


@pytest.mark.parametrize("bad", [{"grwo": 20}, {"grow": -4}, {"grow": float("nan")}, {"grow": "x"}, {"mark_dx": 80},
                                 {"mark_dy": float("nan")}, {"grow": 10, "grow_back": 12}, {"grow": 10, "grow_back": -1},
                                 {"grow": 10, "grow_back": float("nan")}, {"roast_xr": 0}, {"roast_xr": -5},
                                 {"roast_xr": float("nan")}, {"roast_xr": 600}, {"roast_xr": "x"}])
def test_bad_layout_falls_back_and_keeps_the_card(rep, bad, caplog):
    plain = card(rep)
    with caplog.at_level(logging.WARNING, logger=C.log.name):
        got = card(rep, Stub(bad))
    assert got == plain                                        # 假皮肤没有更低一级：按默认卡出图，不丢卡
    assert any("页眉版式参数不对" in r.getMessage() for r in caplog.records)


def test_no_mark_ignores_grow(rep):
    assert card(rep, Stub({"grow": 20}), mark=False) == card(rep, Stub({}), mark=False)


def test_layout_is_recorded_on_the_canvas(rep, monkeypatch):
    got = {}
    real = C._card_wide

    def spy(*a, **k):
        out = real(*a, **k)
        got["cv"] = out[0]
        return out
    monkeypatch.setattr(C, "_card_wide", spy)
    card(rep, Stub({"grow": 12, "meta_by": 40}))
    cv = got["cv"]
    assert cv.head_grow == 12 and cv.meta_cy == 40
    assert cv.head_layout == {"grow": 12.0, "grow_back": 0.0, "meta_by": 40, "meta_xr": None, "mark_dx": 0.0, "mark_dy": 0.0,
                            "roast_xr": None, "roast_slot": None, "mark_scale": 1.0, "roast_own": False}   # refresh 草案新增的三个钩子键


# ---------------------------------------------------------------- roast_xr：全队一句话最远到哪
@pytest.fixture(scope="module")
def roasted():
    rep = H.mode(11, "ARAM")
    assert C.head_from_report(rep, "zh").get("roast")         # 这局有全队一句话
    return rep


def _no_roast(rep):
    """同一局、不带全队一句话的卡（对照）。"""
    real = C.head_from_report
    mp = pytest.MonkeyPatch()
    mp.setattr(C, "head_from_report", lambda *a, **k: dict(real(*a, **k), roast=""))
    try:
        return card(rep, Stub({}))
    finally:
        mp.undo()


def test_roast_xr_with_room_is_byte_identical(roasted):
    assert card(roasted, Stub({"roast_xr": C.WIDE_W})) == card(roasted, Stub({}))


def test_roast_xr_without_room_drops_the_line(roasted, caplog):
    with caplog.at_level(logging.INFO, logger=C.log.name):
        got = card(roasted, Stub({"roast_xr": 60}))
    assert got != card(roasted, Stub({})) and got == _no_roast(roasted)
    assert any("全队一句话超出皮肤给它留的位置" in r.getMessage() for r in caplog.records)


def test_mutation_ignoring_roast_xr_is_caught(roasted, monkeypatch):
    """变异：charts 不看 roast_xr。上面那条"放不下就不画"必须失败。"""
    real = C._head_layout

    def mutant(cv, mark):
        lay = real(cv, mark)
        lay["roast_xr"] = None
        return lay
    monkeypatch.setattr(C, "_head_layout", mutant)
    assert card(roasted, Stub({"roast_xr": 60})) != _no_roast(roasted)


# ---------------------------------------------------------------- grow_back：撤回加高退到哪一档
def _backoff(rep, grow, back):
    """加了 grow 就超上限的卡，撤回到 back：(出图, info, 假皮肤)。"""
    st = Stub({"grow": grow, "grow_back": back})
    info = {}
    return card(rep, st, info=info), info, st


def test_grow_back_keeps_the_lower_step(rep, caplog):
    info0 = {}
    card(rep, Stub({}), info=info0)
    lim = C.S["wide"]["dims"]["max_h"]
    room = lim - info0["h"]
    assert room >= 4
    back = room - 2                                            # 撤回这一档放得下
    grow = room + 10                                           # 加满了放不下
    with caplog.at_level(logging.INFO, logger=C.log.name):
        got, info, st = _backoff(rep, grow, back)
    assert st.seen == [False, True]
    assert info["h"] == info0["h"] + back <= lim
    assert got == card(rep, Stub({"grow": back}))              # 撤回后的卡 = 直接按 back 加高的卡
    msgs = [r.getMessage() for r in caplog.records if "刊头加高" in r.getMessage()]
    assert len(msgs) == 1 and f"{grow:.1f}u 撤到 {back:.1f}u" in msgs[0]


def test_grow_back_equal_to_grow_never_retries(rep):
    info0 = {}
    card(rep, Stub({}), info=info0)
    st = Stub({"grow": 6, "grow_back": 6})
    card(rep, st)
    assert st.seen == [False]                                  # 放得下：不重排


def test_mutation_forgetting_grow_back_is_caught(rep, monkeypatch):
    """变异：撤回时把 grow_back 当 0（PR A 第一版的行为）。上面那条「撤回后的卡 = 按 back 加高的卡」必须失败。"""
    info0 = {}
    card(rep, Stub({}), info=info0)
    room = C.S["wide"]["dims"]["max_h"] - info0["h"]
    real = C._head_layout

    def mutant(cv, mark):
        lay = real(cv, mark)
        if getattr(cv, "no_grow", False):
            lay["grow"] = lay["grow_back"] = cv.head_grow = 0.0
        return lay
    monkeypatch.setattr(C, "_head_layout", mutant)
    got, info, _ = _backoff(rep, room + 10, room - 2)
    assert info["h"] != info0["h"] + room - 2
    monkeypatch.setattr(C, "_head_layout", real)
    assert got != card(rep, Stub({"grow": room - 2}))


# ---------------------------------------------------------------- 雷达垫底钩子
PANEL = (42, 32, 34)
WARM = "#5E5658"


class Under(Stub):
    """假皮肤：ground 里挂 cv.radar_under。mode = "none"（返回 None）/ "noop"（{}）/ "panel"（画面、换面色和 faint）/
    "boom"（出错）。"""

    def __init__(self, mode):
        super().__init__({})
        self.mode = mode
        self.specs: list = []

    def ground(self, cv, rows, head):
        super().ground(cv, rows, head)
        cv.radar_under = self.under
        if self.mode == "panel":
            cv.seg_tint = {"radar": {"faint": WARM}}

    def under(self, cv, spec):
        self.specs.append(spec)
        if self.mode == "none":
            return None
        if self.mode == "noop":
            return {}
        if self.mode == "boom":
            raise RuntimeError("测试：垫底出错")
        x0, y0, x1, y1 = spec["box"]
        cv.rect(x0, spec["title"][0] - 10, x1, spec["note"][0] + 10, PANEL)
        return {"face": PANEL}


def test_radar_under_noop_is_byte_identical(rep):
    plain = card(rep)
    for mode in ("none", "noop"):
        st = Under(mode)
        assert card(rep, st) == plain, mode
        assert len(st.specs) == 1 and set(st.specs[0]) == {"x0", "x1", "title", "note", "u", "box", "end"}   # end：雷达块占到哪（叠放后说明上移，块高不变）


def _ring_colors(face):
    return (C._mix(C._rgb(WARM), .55, face), C._mix(C._rgb(WARM), .8, face))


def _count(im, col):
    """im 里恰好是 col 的像素个数（逐通道比，不经过灰度换算）。"""
    r, g, b = ImageChops.difference(im, Image.new("RGB", im.size, tuple(col))).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()[0]


def test_radar_under_panel_face_and_tint(rep):
    a, h0, k, cva = canvas_of(rep, Stub({}))
    st = Under("panel")
    b, h1, _, cvb = canvas_of(rep, st)
    assert h0 == h1
    x0, y0, x1, y1 = cvb.radar["box"]
    region = b.crop((round(x0 * k), round(y0 * k), round(x1 * k), round(y1 * k)))
    assert region.getpixel((1, 1)) == PANEL                    # 框角（雷达四周留的底）是皮肤的面
    ring, outer = _ring_colors(PANEL)
    assert _count(region, ring) > 200 and _count(region, outer) > 200      # 圈线换成暖灰、按面色预混
    assert cvb.radar["tint"] == {"faint": WARM} and "tint" not in cva.radar
    # 雷达以外（左栏、曲线）一个像素不变：钩子只管雷达这一块
    left = (0, 0, round(C.S["wide"]["seam_x"] * k), a.height)
    assert ImageChops.difference(a.crop(left), b.crop(left)).getbbox() is None
    # 动图逐帧重画的雷达同样换色值（小画布的底这里是默认铺法，只看圈线的色相）
    sub = C._radar_state(cvb, {cvb.radar["top"]: 1.0}, 2 * C.SCALE)
    plain_sub = C._radar_state(cva, {cva.radar["top"]: 1.0}, 2 * C.SCALE)
    assert ImageChops.difference(sub, plain_sub).getbbox() is not None
    assert C.radar_cache_key(cvb, 3) != C.radar_cache_key(cva, 3)


def test_radar_under_error_falls_back(rep, caplog):
    plain = card(rep)
    with caplog.at_level(logging.WARNING, logger=C.log.name):
        got = card(rep, Under("boom"))
    assert got == plain
    assert any("雷达垫底出错" in r.getMessage() for r in caplog.records)


class Extra(Under):
    """radar_under 返回了 face 以外的键（旧写法的 tint）：写错，退一级。"""

    def under(self, cv, spec):
        return {"face": PANEL, "tint": {"faint": WARM}}


def test_radar_under_rejects_unknown_keys(rep, caplog):
    with caplog.at_level(logging.WARNING, logger=C.log.name):
        assert card(rep, Extra("panel")) == card(rep)
    assert any("雷达垫底出错" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- 分段换色
class Seg(Stub):
    """假皮肤：ground 里声明 cv.seg_tint。"""

    def __init__(self, tint):
        super().__init__({})
        self.tint = tint

    def ground(self, cv, rows, head):
        super().ground(cv, rows, head)
        cv.seg_tint = self.tint


def _seg_box(seg, cv, k, size):
    """这一段在画布上的范围（px）：radar = 雷达动图框；curve = 右栏、雷达框以上。"""
    x0, y0, x1, y1 = cv.radar["box"]
    if seg == "radar":
        return (round(x0 * k), round(y0 * k), round(x1 * k), round(y1 * k))
    return (round(C.S["wide"]["seam_x"] * k) + 1, 0, size[0], round(y0 * k))


SEG_CASES = {"radar": {"faint": WARM}, "curve": {"faint": WARM}}


def test_every_segment_has_a_case():
    assert set(C.SEG_TINT) == set(SEG_CASES)


@pytest.mark.parametrize("tint", [None, {}, {"radar": None}, {"curve": {}}, {"radar": {}, "curve": None}])
def test_seg_tint_empty_is_byte_identical(rep, tint):
    assert card(rep, Seg(tint)) == card(rep)


@pytest.mark.parametrize("seg", sorted(SEG_CASES))
def test_seg_tint_changes_only_its_segment(rep, seg):
    a, _h, k, _cva = canvas_of(rep, Stub({}))
    b, _h, _k, cvb = canvas_of(rep, Seg({seg: SEG_CASES[seg]}))
    diff = ImageChops.difference(a, b).getbbox()
    assert diff is not None, seg                                 # 这一段真的换了色
    bx = _seg_box(seg, cvb, k, a.size)
    assert bx[0] <= diff[0] and bx[1] <= diff[1] and diff[2] <= bx[2] and diff[3] <= bx[3], (seg, diff, bx)
    if seg == "radar":
        assert cvb.radar["tint"] == SEG_CASES[seg]
        sub = C._radar_state(cvb, {cvb.radar["top"]: 1.0}, 2 * C.SCALE)
        plain = C._radar_state(_cva, {_cva.radar["top"]: 1.0}, 2 * C.SCALE)
        assert ImageChops.difference(sub, plain).getbbox() is not None      # 动图逐帧重画同样换
        assert C.radar_cache_key(cvb, 3) != C.radar_cache_key(_cva, 3)


@pytest.mark.parametrize("seg", sorted(SEG_CASES))
def test_mutation_segment_not_tinted_is_caught(rep, seg, monkeypatch):
    """变异：某一段漏套换色（seg_tint 对这一段返回 None）。上面那条"这一段真的换了色"必须失败。"""
    real = C.seg_tint
    monkeypatch.setattr(C, "seg_tint", lambda cv, s: None if s == seg else real(cv, s))
    a, _h, _k, _cv = canvas_of(rep, Stub({}))
    b, _h, _k, _cv = canvas_of(rep, Seg({seg: SEG_CASES[seg]}))
    assert ImageChops.difference(a, b).getbbox() is None


@pytest.mark.parametrize("bad", [{"chart": {"faint": WARM}}, {"radar": {"nope": WARM}}, {"curve": {"faint": "5E5658"}},
                                 {"curve": {"faint": "#5E565"}}, {"radar": {"faint": (94, 86, 88)}}, {"radar": "faint"},
                                 ["radar"], {"radar": {"wide": "#5E5658"}}])
def test_seg_tint_bad_falls_back(rep, bad, caplog):
    with caplog.at_level(logging.WARNING, logger=C.log.name):
        assert card(rep, Seg(bad)) == card(rep)
    assert any("分段换色写错" in r.getMessage() for r in caplog.records)


def test_mutation_radar_under_without_face_is_caught(rep, monkeypatch):
    """变异：钩子的面色不用来预混（雷达里的半透明线还按卡底色混）。上面那条圈线颜色的检查必须失败。"""
    real = C._radar_under

    def mutant(cv, spec):
        got = real(cv, spec)
        got.pop("face", None)
        return got
    monkeypatch.setattr(C, "_radar_under", mutant)
    b, _h, k, cvb = canvas_of(rep, Under("panel"))
    x0, y0, x1, y1 = cvb.radar["box"]
    region = b.crop((round(x0 * k), round(y0 * k), round(x1 * k), round(y1 * k)))
    ring, outer = _ring_colors(PANEL)
    assert _count(region, ring) == 0 and _count(region, outer) == 0


def test_no_mark_with_grow_back_is_fine(rep):
    """本机小窗不加高：声明了 grow_back 也不算写错（实际加高 0，撤回那一档也跟着是 0）。"""
    assert card(rep, Stub({"grow": 20, "grow_back": 10}), mark=False) == card(rep, Stub({}), mark=False)
