"""名人堂分层战报 ③a 期（钻石档试点）：峡谷之星 / 灵魂羁绊 / 远古之怒 的三层——胶囊母题、自己那一行的装饰、第一名时的钻石画布
（材质底布 + 金属外框 + 角饰 + 悬挂旗 + 标志性瞬间）。

量的东西：哪些卡根本不碰钻石画法（无称号 / 黑铁 / 铂金 / 宗师 / 非试点钻石 / 竖版 / 本机小窗 / 斗魂）、三层各自画在哪、
装饰不改字形像素、出错怎么退（画布 → 铂金画法 → 默认卡；行装饰只退那一行）、动图的时间线和 1 MB 上限。
只用 Pillow（CI 不装 numpy）。夹具同 test_report_skin：r210_sim seed 3 胜、seed 5 负；斗魂 / 大乱斗用 ws3_games。"""
from __future__ import annotations

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import ws3_games as G  # noqa: E402
from seamstress import bets, charts, fame_catalog as F, postgame as P, report_diamond as RD, report_skin as RS, title_visual as V  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops  # noqa: E402

PILOT = ("hf_couture", "hf_twin_souls", "hf_dragon_robe")
TIER_OF = {t: V.TITLES[t].tier for t in V.TITLES}
OTHER = {x: next(t for t in F.IDS if TIER_OF[t] == x and t not in PILOT) for x in V.TIERS}     # 每档一个非试点称号
DIMS = {"dims": True, "me_mark": False}                    # Discord 横版整卡
LONG = ["Thunderlord Malzahar", "xX Shadow Reaper Xx", "Bartholomew the 3rd", "Quintessential Mid", "NoFlashNoProblem77"]
DRAW = ("ground", "frame", "banner", "signature", "row_deco", "capsule_motif", "tag_slot", "head_ink")   # 钻石画法的入口


def rift(seed: int, win: bool):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def mode(seed: int, m: str):
    rep = G.game(seed, m)
    P.assign_titles(rep)
    for i, p in enumerate(rep.players):
        p.puuid = p.puuid or f"pu-{i}"
    return rep


@pytest.fixture(scope="module")
def reps():
    return {"win": rift(3, True), "lose": rift(5, False), "arena": mode(3, "CHERRY"), "aram": mode(7, "ARAM")}


def equip(rep, fames: list) -> dict:
    return {bets.default_pid_of(p): t for p, t in zip(P.squad(rep), fames) if t}


def render(rep, fames, lang="zh", layout="wide", info=None, skin=None, names=None, motion="", **kw):
    """→ (png, rows)。skin=None：按行上的称号选皮（和 postgame.card_bundle 一样）。kw 默认 = Discord 横版整卡。"""
    scope = "all" if rep.mode == "CHERRY" else "mine"
    rows = charts.rank_rows_from_report(rep, scope, lang, fame=equip(rep, fames) if fames else None)
    if names:
        rows = [dict(r, name=n) if n else r for r, n in zip(rows, names)]
    kw = kw or DIMS
    curve = None if rep.mode in ("CHERRY", "ARAM") else P.curve_of(rep)
    png = charts.render_card(rows, charts.head_from_report(rep, lang), lang, curve, layout, info if info is not None else {},
                             motion=motion, skin=(RS.skin_for(rows) or False) if skin is None else skin, **kw)
    return png, rows


@pytest.fixture
def canvases(monkeypatch):
    """每次出卡的画布（charts._result_mark 被调时记下；整卡重画时最后一张才是导出的那张）。"""
    cvs = []
    mark0 = charts._result_mark

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(charts, "_result_mark", mark)
    return cvs


def boom(*a, **k):
    raise RuntimeError("x")


def _u(box, k=charts.SCALE):
    return tuple(round(v * k) for v in box)


# ================================================================ 试点范围
def test_pilot_registry():
    """试点 = 三个钻石称号，各有材质 / 母题 / 标志性瞬间；别的钻石称号、铂金画法（plain）都不算钻石画布。"""
    assert set(RD.PILOT) == set(PILOT)
    assert {V.TITLES[t].family for t in PILOT} == {"rally", "bond", "epic"}
    for tid in PILOT:
        assert TIER_OF[tid] == "T1" and RS.Skin(tid).diamond and not RS.Skin(tid, plain=True).diamond
        assert RD.PILOT[tid]["material"] in RD.MATERIAL and callable(RD.PILOT[tid]["sig"])
        fb = RS.Skin(tid).fallback()
        assert fb is not None and not fb.diamond and fb.tid == tid and fb.fallback() is None
    assert not RS.Skin(OTHER["T1"]).diamond and not RS.Skin(OTHER["T0"]).diamond and not RS.Skin(OTHER["T2"]).diamond


# ================================================================ 不该变的卡：根本不进钻石画法
@pytest.mark.parametrize("which", ["win", "lose", "aram", "arena"])
def test_other_cards_never_reach_diamond_drawing(reps, monkeypatch, which):
    """无称号 / 黑铁 / 铂金 / 宗师 / 非试点钻石：把钻石画法的入口全换成抛错，出图和不换时逐字节相同（= 一次都没调到）。
    和 origin/main 的逐字节对比（PNG + GIF 的 sha）在 PILOT.md 里另有一张表（脚本对两份检出各跑一遍）。"""
    rep = reps[which]
    sets = [None, [OTHER["T2"], OTHER["T1"], OTHER["T0"], OTHER["T3"], OTHER["T1"]]]
    if which == "win":
        sets += [[OTHER[x]] for x in V.TIERS]
    base = [render(rep, f)[0] for f in sets]
    assert all(base)
    for name in DRAW:
        monkeypatch.setattr(RD, name, boom)
    assert [render(rep, f)[0] for f in sets] == base


@pytest.mark.parametrize("tid", PILOT)
def test_tall_local_and_arena_use_platinum_drawing(reps, monkeypatch, tid):
    """本期钻石画布只做 Discord 横版：竖版（不换皮）、本机小窗（不带维度条 / 不画字标）、斗魂 → 同一称号的铂金画法，
    一步都不进钻石画法（入口换成抛错，出图不变），也没有行装饰和胶囊母题。"""
    rep = reps["win"]
    fam = [tid, None, tid]
    cases = {"tall": dict(layout="tall", **DIMS), "local": {"dims": False}, "local-dims-nomark": {"dims": True, "mark": False},
             "nomark": dict(DIMS, mark=False)}
    base = {k: render(rep, fam, **kw)[0] for k, kw in cases.items()}
    plat = {k: render(rep, fam, skin=RS.Skin(tid, plain=True), **kw)[0] for k, kw in cases.items()}
    ar = render(reps["arena"], [tid])[0]
    for name in DRAW:
        monkeypatch.setattr(RD, name, boom)
    for k, kw in cases.items():
        assert render(rep, fam, **kw)[0] == base[k], k
        assert base[k] == plat[k], k                           # 就是铂金画法
    assert render(reps["arena"], [tid])[0] == ar
    assert base["tall"] == render(rep, None, layout="tall", **DIMS)[0]      # 竖版：和无称号逐字节相同


# ================================================================ 第三层：钻石画布（第一名）
@pytest.mark.parametrize("which", ["win", "lose"])
@pytest.mark.parametrize("tid", PILOT)
def test_canvas_layers(reps, canvases, tid, which):
    """第一名戴试点钻石：底布（数据区换成称号色的底，右栏平涂）、材质外框（默认明线不画）、悬挂旗（字标下面、接缝在旗处断开）、
    标志性瞬间（框在卡里、带时间线参数）。静态图 = 末帧。"""
    rep = reps[which]
    png, rows = render(rep, [tid, None, None, tid if tid == "hf_twin_souls" else None])
    cv = canvases[-1]
    lose = which == "lose"
    assert png and len(png) <= P.IMG_MAX and len(canvases) == 1
    assert cv.ground == {"tid": tid, "lose": lose, "base": RD.ground_colors(tid, lose)["base"]}
    assert cv.ground_key == ("diamond", tid, lose) and cv.frame_line_off and cv.mark_hold
    out = cv.out.convert("RGB")
    k = charts.SCALE
    # 右栏空白处 = 底布色（平涂）；底布把藏青往称号色带了一点（不是默认的 surface3），每个通道是 4 的倍数（见 _snap）
    base = cv.ground["base"]
    assert out.getpixel((round(540 * k), round(60 * k))) == base
    assert base != charts._rgb(charts.S["surface3"])[:3] and all(v % 4 == 0 for v in base)
    assert V.contrast(base, charts._rgb(charts.S["surface3"])[:3]) < 1.25          # 还是那张藏青卡，只是偏了色相
    # 外框：左边中段从外到里 = 暗线 → 倒角带（比底布亮）→ 底布
    y = round(cv.h * k / 2)
    band = [out.getpixel((x, y)) for x in range(round(RD.FRAME["dark"] * k) + 1, round((RD.FRAME["dark"] + RD.FRAME["bevel"]) * k) - 1)]
    assert min(V.luminance(c) for c in band) > 4 * V.luminance(base)
    assert out.getpixel((round((cv.frame_w + 2.5) * k), y)) == RD.ground_colors(tid, lose)["base"] or tid == "hf_twin_souls"
    # 悬挂旗：在页眉接缝下面、字标的横向范围里
    bx0, by0, bx1, by1 = cv.banner_box
    assert by0 == RS.HEAD["h"] and by0 < by1 <= by0 + 12 and 0 < bx0 < bx1 < 120
    # 标志性瞬间
    sg = cv.sig
    x0, y0, x1, y1 = sg["box"]
    assert sg["tid"] == tid and 0 <= x0 < x1 <= cv.w and 0 <= y0 < y1 <= cv.h
    assert sg["tiers"] == RD.SIG["tiers"] and sg["tiers"][0] <= 20 and sg["ms"] <= 20 * 60
    last = sg["frame"](1.0, k)
    assert last.size == ((x1 - x0) * k, (y1 - y0) * k)
    first = sg["frame"](1 / sg["tiers"][0], k)
    assert ImageChops.difference(first, last).getbbox() is not None            # 真的在动
    if tid == "hf_twin_souls":                                                 # 线牵到搭档那一行
        mate = RD.partner_row(rows, RS.owner_row(rows))
        assert mate["name"] == rows[3]["name"] and sg["mate"]["name"] == mate["name"]
        slots = {s["row"]["name"]: s for s in cv.row_slots}
        assert y0 <= slots[rows[0]["name"]]["rank_cy"] <= y1 and y0 <= slots[mate["name"]]["rank_cy"] <= y1
        assert x1 <= slots[rows[0]["name"]]["box"][0] + 12                     # 只走左边的页边，不进数据列


def test_partner_rule(reps):
    """灵魂羁绊的搭档（数据里没有固定搭档字段，本期约定）：队里也戴羁绊族称号的人；没有 → 本队下一名计分的。"""
    rep = reps["win"]
    bond = next(t for t in F.IDS if V.TITLES[t].family == "bond" and t != "hf_twin_souls")
    rows = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, ["hf_twin_souls", None, bond]))
    assert RD.partner_row(rows, rows[0]) is rows[2]
    rows = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, ["hf_twin_souls", "hf_couture"]))
    assert RD.partner_row(rows, rows[0]) is rows[1]
    assert RD.partner_row(rows[:1], rows[0]) is None


@pytest.mark.parametrize("tid", PILOT)
def test_corners_on_three_corners_only(reps, canvases, monkeypatch, tid):
    """角饰只在左上 / 左下 / 右下（右上是剪口）：把角饰换成不画，差别只落在这三个角的小框里。"""
    rep = reps["win"]
    render(rep, [tid])
    a = canvases[-1].out.convert("RGB")
    monkeypatch.setitem(RD.CORNER, V.TITLES[tid].family, lambda *a_, **k_: None)
    render(rep, [tid])
    b = canvases[-1].out.convert("RGB")
    d = ImageChops.difference(a, b)
    c = round((RD.FRAME["corner"] + 3) * charts.SCALE)
    w, h = a.size
    corners = [(0, 0, c, c), (0, h - c, c, h), (w - c, h - c, w, h)]
    for box in corners:
        assert d.crop(box).getbbox() is not None, (tid, box)
        d.paste((0, 0, 0), box)
    assert d.getbbox() is None


@pytest.mark.parametrize("tid", PILOT)
def test_canvas_decor_keeps_header_text(reps, canvases, monkeypatch, tid):
    """标志性瞬间 / 悬挂旗不改页眉里任何字形像素：画和不画标志性瞬间，信息条和织唛里的亮字像素逐个相同。"""
    rep = reps["win"]
    render(rep, [tid])
    a = canvases[-1].out.convert("RGB")
    monkeypatch.setattr(RD, "signature", lambda *a_, **k_: None)
    render(rep, [tid])
    b = canvases[-1].out.convert("RGB")
    k = charts.SCALE
    head = (round(75 * k), 0, a.width, round(RS.HEAD["h"] * k))               # 字标右边的页眉（信息条 + 织唛）
    ink = b.crop(head).convert("L").point(lambda v: 255 if v > 150 else 0)      # 没画瞬间时的亮字
    # 织唛左边那格方垫（母题位）是峡谷之星的落点：星和压过织唛边的最后一针画在这里（不是字），这一格不比；称号字照比
    sx0, sy0, sx1, sy1 = canvases[-1].tag_slot
    ink.paste(0, _u((sx0 - 4 - 75, sy0 - 2, sx1 + 1 - 75, sy1 + 2)))
    d = ImageChops.difference(a.crop(head), b.crop(head)).convert("L")
    assert ImageChops.difference(a, b).getbbox() is not None
    assert ImageChops.multiply(d, ink).getextrema()[1] == 0


# ================================================================ 第二层：自己那一行的装饰（不是第一名也有）
def _deco_pair(reps, canvases, monkeypatch, fames, which="win", names=None):
    """同一份行：带行装饰 / 胶囊母题 vs 都不画 → (带的导出图, 不带的导出图, 带的那张画布, 胶囊框列表)。"""
    rep = reps[which]
    caps = []
    motif0 = RD.capsule_motif

    def motif(cv, lay, X0, Y0, X1, Y1, tok):
        caps.append((X0, Y0, X1, Y1))
        return motif0(cv, lay, X0, Y0, X1, Y1, tok)
    monkeypatch.setattr(RD, "capsule_motif", motif)
    png, rows = render(rep, fames, names=names)
    cv = canvases[-1]
    with monkeypatch.context() as m:
        m.setattr(RD, "row_deco", lambda *a, **k: None)
        m.setattr(RD, "capsule_motif", lambda *a, **k: None)
        render(rep, fames, names=names)
    return cv.out.convert("RGB"), canvases[-1].out.convert("RGB"), cv, caps, rows


@pytest.mark.parametrize("tid", PILOT)
def test_row_decoration_without_canvas(reps, canvases, monkeypatch, tid):
    """戴试点钻石但不是第一名（第一名没称号 → 默认卡）：那一行有布底 + 名字后的记号 + 评分条线迹，胶囊两头有母题；
    装饰全在这一行的行框里，不越行；行里原有的亮字像素（名字、分数、维度数字）一个都没动。"""
    a, b, cv, caps, rows = _deco_pair(reps, canvases, monkeypatch, [None, None, tid])
    assert RS.skin_for(rows) is None and getattr(cv, "ground", None) is None and not hasattr(cv, "sig")
    assert RD.row_plan(rows) == {id(rows[2]): "full"}
    k = charts.SCALE
    slot = next(s for s in cv.row_slots if s["row"]["name"] == rows[2]["name"])
    d = ImageChops.difference(a, b)
    box = _u(slot["box"])
    box = (box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2)
    assert d.getbbox() is not None
    outside = d.copy()
    outside.paste((0, 0, 0), box)
    assert outside.getbbox() is None                                           # 不越行
    assert len(caps) == 1
    # 三样都在：评分条、名字后的记号、行布（行框里离字很远的一块空底变了色）
    _a, xe, _b, sy = slot["bar"]
    assert d.crop(_u((slot["box"][0] + 20, sy - 2, xe, sy + 2))).getbbox() is not None
    mx = slot["name_end"] + RD.ROW["mark_gap"]
    assert d.crop(_u((mx, slot["name_cy"] - 4, mx + 2 * RD.ROW["mark"] + 1, slot["name_cy"] + 4))).getbbox() is not None
    # 不改字形：不带装饰那张图里的亮像素（字），除了评分条那一道和胶囊框，带装饰后逐个相同
    ink = b.convert("L").point(lambda v: 255 if v > 150 else 0)
    hole = Image.new("L", a.size, 255)
    hole.paste(0, _u((0, sy - 2.5, cv.w, sy + 2.5)))
    for c in caps:
        hole.paste(0, _u((c[0] - 1, c[1] - 1, c[2] + 1, c[3] + 1)))
    changed = ImageChops.multiply(ImageChops.multiply(d.convert("L"), ink), hole)
    assert changed.getextrema()[1] <= 4                    # 字本身不染；≤ 4 级 = 旁边的底换了色，缩小（Lanczos）带过来的一点
    # 维度条（数据）不改：维度条块里的金色 / 银色填充逐像素相同
    dx0, dy0, dx1, dy1 = slot["dims"]
    bars = b.crop(_u((dx0, dy0, dx1, dy1))).convert("L").point(lambda v: 255 if v > 110 else 0)
    assert ImageChops.multiply(d.crop(_u((dx0, dy0, dx1, dy1))).convert("L"), bars).getextrema()[1] <= 6      # 同上：只有缩小带来的零头


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_capsule_motif_stays_in_the_tips(reps, canvases, monkeypatch, lang):
    """胶囊母题只画在两头的尖角里，离字的左 / 右缘 ≥ 0.9u（实际留 1.2u；英文两行的胶囊尖角更深、字更靠边，也一样）。"""
    rep = reps["win"]
    lays = []
    motif0 = RD.capsule_motif

    def motif(cv, lay, X0, Y0, X1, Y1, tok):
        lays.append((lay, (X0, Y0, X1, Y1)))
        return motif0(cv, lay, X0, Y0, X1, Y1, tok)
    monkeypatch.setattr(RD, "capsule_motif", motif)
    monkeypatch.setattr(RD, "row_deco", lambda *a, **k: None)
    fam = [None, "hf_couture", "hf_twin_souls", "hf_dragon_robe"]
    render(rep, fam, lang=lang, names=LONG if lang == "en" else None)
    a = canvases[-1].out.convert("RGB")
    monkeypatch.setattr(RD, "capsule_motif", lambda *a_, **k_: None)
    render(rep, fam, lang=lang, names=LONG if lang == "en" else None)
    d = ImageChops.difference(a, canvases[-1].out.convert("RGB")).convert("L").point(lambda v: 255 if v > 8 else 0)   # 缩小的拖尾不算
    assert len(lays) == 3 and (lang == "zh" or any(len(lay["lines"]) == 2 for lay, _b in lays))
    for lay, (X0, Y0, X1, Y1) in lays:
        assert d.crop(_u((X0, Y0, X1, Y1))).getbbox() is not None
        text = _u((X0 + lay["left"] - .3, Y0, X1 - lay["right"] + .3, Y1))
        assert d.crop(text).getbbox() is None, lay["lines"]
        d.paste(0, _u((X0 - 1, Y0, X1 + 1, Y1)))              # 星压在右尖的轮廓线上：缩小后最多带出去 1u
    assert d.getbbox() is None                               # 母题不出胶囊框


def test_three_decorated_rows_go_quiet(reps, canvases, monkeypatch):
    """防杂：≥ 3 行带装饰 → 非画布主人的行只留评分条线迹（没有布底和记号）；2 行时都是完整版。"""
    rep = reps["win"]
    rows = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, ["hf_couture", "hf_twin_souls", None, "hf_dragon_robe"]))
    assert list(RD.row_plan(rows).values()) == ["full", "quiet", "quiet"]
    rows2 = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, ["hf_couture", None, "hf_dragon_robe"]))
    assert list(RD.row_plan(rows2).values()) == ["full", "full"]
    rows3 = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, [None, "hf_couture", "hf_twin_souls", "hf_dragon_robe"]))
    assert list(RD.row_plan(rows3).values()) == ["quiet", "quiet", "quiet"]   # 第一名没戴：三行都安静
    a, b, cv, caps, rows = _deco_pair(reps, canvases, monkeypatch, ["hf_couture", "hf_twin_souls", None, "hf_dragon_robe"])
    d = ImageChops.difference(a, b)
    for i in (1, 3):
        slot = next(s for s in cv.row_slots if s["row"]["name"] == rows[i]["name"])
        _a, _xe, bx, sy = slot["bar"]
        row = d.crop(_u(slot["box"]))
        off = _u(slot["box"])
        keep = Image.new("L", row.size, 255)
        strip = _u((0, sy - 3.2, cv.w, sy + 3.2))
        keep.paste(0, (0, strip[1] - off[1], row.width, strip[3] - off[1]))
        for c in caps:
            cb = _u((c[0] - 1, c[1] - 1, c[2] + 1, c[3] + 1))
            keep.paste(0, (cb[0] - off[0], cb[1] - off[1], cb[2] - off[0], cb[3] - off[1]))
        assert ImageChops.multiply(row.convert("L"), keep).getextrema()[1] == 0, i
        assert d.crop(strip).getbbox() is not None


def test_row_decoration_error_only_that_row(reps, canvases, monkeypatch):
    """一行的装饰画到一半出错：只有这一行回到没装饰的样子，别的行照常带装饰，整卡照出。"""
    rep = reps["win"]
    fam = [None, "hf_couture", None, "hf_dragon_robe"]
    good, plain, cv, _caps, rows = _deco_pair(reps, canvases, monkeypatch, fam)
    deco0 = RD.row_deco

    def flaky(cv_, slot, mode_, lose):
        deco0(cv_, slot, mode_, lose)                       # 先画完再抛：回滚的是画了一半的那一行
        if slot["row"]["name"] == rows[1]["name"]:
            raise RuntimeError("x")
    monkeypatch.setattr(RD, "row_deco", flaky)
    png, _ = render(rep, fam)
    assert png
    out = canvases[-1].out.convert("RGB")
    monkeypatch.setattr(RD, "capsule_motif", lambda *a, **k: None)
    render(rep, fam)                                        # 同样出错、但不画胶囊母题：和 plain 比行框
    nocap = canvases[-1].out.convert("RGB")
    bad = next(s for s in cv.row_slots if s["row"]["name"] == rows[1]["name"])
    ok = next(s for s in cv.row_slots if s["row"]["name"] == rows[3]["name"])
    assert nocap.crop(_u(bad["box"])).tobytes() == plain.crop(_u(bad["box"])).tobytes()
    assert out.crop(_u(ok["box"])).tobytes() == good.crop(_u(ok["box"])).tobytes()
    # 排布本身出错：这张卡不画行装饰，照出
    monkeypatch.setattr(RD, "row_plan", boom)
    assert render(rep, fam)[0]


# ================================================================ 出错怎么退
@pytest.mark.parametrize("where,which", [("ground", "win"), ("ground", "lose"), ("frame", "win"), ("banner", "lose"),
                                         ("signature", "win"), ("head_ink", "lose")])
def test_canvas_error_falls_back_to_platinum(reps, monkeypatch, where, which):
    """钻石画布任何一步出错 → 整卡按同一称号的铂金画法重画（逐字节 = 直接用铂金画法出的那张）；铂金也出错 → 默认卡。"""
    rep = reps[which]
    tid = "hf_dragon_robe"
    fam = [tid, None, "hf_couture"]
    plat = render(rep, fam, skin=RS.Skin(tid, plain=True))[0]
    dia = render(rep, fam)[0]
    assert plat and dia and plat != dia
    monkeypatch.setattr(RD, where, boom)
    assert render(rep, fam)[0] == plat
    monkeypatch.setattr(RS, "_tag", boom)                   # 铂金画法也坏了
    assert render(rep, fam)[0] == render(rep, fam, skin=False)[0]


def test_capsule_motif_error_falls_back_to_text(reps, monkeypatch):
    """胶囊母题出错：这一枚退回纯文字（同 ② 期胶囊出错的退法），整卡照出。"""
    rep = reps["win"]
    monkeypatch.setattr(RD, "capsule_motif", boom)
    png, rows = render(rep, [None, "hf_couture"])
    assert png
    with monkeypatch.context() as m:
        m.setattr(RD, "row_deco", lambda *a, **k: None)
        a = render(rep, [None, "hf_couture"])[0]
        m.setattr(RS, "capsule", boom)
        assert render(rep, [None, "hf_couture"])[0] == a


# ================================================================ 对比度（每个称号 × 胜负）
@pytest.mark.parametrize("tid", PILOT)
def test_contrast_on_diamond_ground(tid):
    """底布换了色相以后：次要文字（维度名 / 信息行，muted）≥ 4.5；曲线和雷达的线（各行的身份色、网格亮线）≥ 3 的那几条
    在默认卡上是多少、这里不能更低超过 5 %（底布亮度钉在默认藏青附近）。"""
    navy = charts._rgb(charts.S["surface3"])[:3]
    for lose in (False, True):
        base = RD.ground_colors(tid, lose)["base"]
        col = RD.ground_colors(tid, lose)
        assert V.contrast(charts._rgb(charts.S["muted"])[:3], base) >= 4.5
        assert V.contrast(charts._rgb(charts.S["text"])[:3], base) >= 12
        assert abs(V.luminance(base) - V.luminance(navy)) <= .004
        for c in (col["hi"], col["lo"]):                    # 布纹：很淡（±5 级以内的量级），压不到字
            assert max(abs(a - b) for a, b in zip(c, base)) <= 12 and all(v % 4 == 0 for v in c)
        tok = RS.tokens(tid, lose)
        assert V.contrast(tok["ink"], base) >= 4.5 and V.contrast(tok["accent"], base) >= 3


# ================================================================ 动图
def test_sig_plan_timeline():
    """标志性瞬间插在一圈的开头：首帧 = 静态图（已落定）→ n − 1 帧中间态 → 落回静态；一圈时长不变；n ≤ 1 原样。"""
    e0, e1 = {0: 1.0}, {1: 1.0}
    plan = [(e0, None, 1000), (e0, .2, 40), (e0, None, 4000), (e1, None, 5000)]
    out = charts.sig_plan(plan, 18, 1080)
    ps = [charts._sig_p(t) for _e, t, _d in out]
    assert out[0] == plan[0] and ps[0] is None
    assert ps[1:18] == [j / 18 for j in range(1, 18)] and ps[18] is None and out[18][0] == e0
    assert all(d == 60 for _e, t, d in out[1:18])
    assert sum(d for *_x, d in out) == sum(d for *_x, d in plan)
    assert [e for e, *_ in out[1:19]] == [e0] * 18
    assert charts.sig_plan(plan, 1, 1080) is plan and charts.sig_plan(plan, 0, 1080) is plan
    assert charts._sig_p(.5) is None and charts._sig_p(None) is None and charts._sig_p(("sig", .25)) == .25
    assert max(RD.SIG["tiers"]) <= 20 and RD.SIG["ms"] / max(RD.SIG["tiers"]) == 60


@pytest.mark.parametrize("tid", PILOT)
def test_gif_plays_signature_once(reps, tid):
    """带钻石画布的动图：标志性瞬间 18 帧、雷达过渡帧不减（tr = 4）、一圈 25 s 不变、≤ 1 MB；第 0 帧 = 静态 PNG。"""
    rep = reps["win"]
    info: dict = {}
    png, rows = render(rep, [tid, None, None, tid if tid == "hf_twin_souls" else None], info=info, motion="gif")
    g = info["gif"]
    plain: dict = {}
    render(rep, None, info=plain, motion="gif")
    assert png and info["motion"] and len(info["motion"]) <= P.IMG_MAX, g
    assert g["plan"] == 0 and g["sig"] == RD.SIG["tiers"][0] and g["tr"] == plain["gif"].get("tr", g["tr"])
    assert g["loop_ms"] == plain["gif"]["loop_ms"]
    gif = Image.open(io.BytesIO(info["motion"]))
    a = gif.convert("RGB")
    b = Image.open(io.BytesIO(png)).convert("RGBA")
    d = ImageChops.difference(a, b.convert("RGB")).convert("L")
    d = ImageChops.multiply(d, b.getchannel("A").point(lambda v: 255 if v > 250 else 0))
    assert d.getextrema()[1] <= 90
    assert gif.n_frames >= plain["gif"]["frames"] + 6
    # 称号 accent（接缝 / 评分条线迹这些细线）在调色板里原样留着一格：不会被并成邻近的橙 / 灰
    tok = RS.tokens(tid, False)
    assert tuple(tok["accent"]) in {c for _n, c in a.getcolors(a.width * a.height)}


@pytest.mark.parametrize("which", ["win", "aram"])
@pytest.mark.parametrize("tid", PILOT)
def test_worst_card_gif_keeps_radar_frames(reps, tid, which):
    """最坏卡（英文长名 + 5 枚胶囊：3 钻石 + 1 宗师 + 1 铂金，第一名钻石画布）：动图 ≤ 1 MB（postgame.IMG_MAX 不放宽），
    默认档（plan 0）、雷达过渡帧不减；体积不够时先降的是标志性瞬间的帧数（18 → 10 → 6 → 只留末帧）。
    这张卡在 main 上已经 94 %–97 %（PILOT.md），所以这里不钉瞬间播了几帧，只钉「雷达帧没动」。"""
    rep = reps[which]
    others = [t for t in PILOT if t != tid]
    info: dict = {}
    png, _ = render(rep, [tid, others[0], OTHER["T0"], others[1], OTHER["T2"]], lang="en", info=info, motion="gif", names=LONG)
    g = info["gif"]
    assert png and info["motion"] and len(info["motion"]) <= P.IMG_MAX, g
    assert g["plan"] == 0 and g["tr"] == 4 and g["sig"] in RD.SIG["tiers"], g


def test_signature_tiers_drop_before_radar(reps, monkeypatch):
    """体积卡得更紧时：先减标志性瞬间的帧（直到只留末帧），雷达过渡帧这时还没动。"""
    rep = reps["win"]
    full: dict = {}
    render(rep, ["hf_couture"], info=full, motion="gif")
    none: dict = {}
    monkeypatch.setattr(RD, "SIG", dict(RD.SIG, tiers=(0,)))
    render(rep, ["hf_couture"], info=none, motion="gif")
    monkeypatch.undo()
    assert none["gif"]["sig"] == 0 and len(none["motion"]) < len(full["motion"])
    limit = (len(none["motion"]) + len(full["motion"])) // 2      # 放得下只留末帧的、放不下 18 帧的
    real = charts._motion_gif
    monkeypatch.setattr(charts, "_motion_gif", lambda cv: real(cv, budget=limit))
    tight: dict = {}
    render(rep, ["hf_couture"], info=tight, motion="gif")
    g = tight["gif"]
    assert tight["motion"] and len(tight["motion"]) <= limit, g
    assert g["sig"] < RD.SIG["tiers"][0] and g["plan"] == 0 and g["tr"] == full["gif"]["tr"], g
    # 估计略超的时候「只留末帧」也实际编一次：上限卡在只留末帧那张的实际大小上（估计值会比它高一点）
    limit = len(none["motion"]) + 200
    monkeypatch.setattr(charts, "_motion_gif", lambda cv: real(cv, budget=limit))
    edge: dict = {}
    render(rep, ["hf_couture"], info=edge, motion="gif")
    g = edge["gif"]
    assert edge["motion"] and len(edge["motion"]) <= limit and (g["sig"], g["plan"], g["tr"]) == (0, 0, full["gif"]["tr"]), g
    assert g["encodes"] <= 3


def test_radar_cache_key_follows_ground(reps, canvases):
    """雷达状态缓存的键带底布：同一局同一组行，默认卡和钻石画布的雷达不共用（底色不同）。"""
    rep = reps["win"]
    render(rep, None)
    k0 = charts.radar_cache_key(canvases[-1], charts.SCALE)
    render(rep, ["hf_couture"])
    k1 = charts.radar_cache_key(canvases[-1], charts.SCALE)
    render(rep, ["hf_dragon_robe"])
    k2 = charts.radar_cache_key(canvases[-1], charts.SCALE)
    assert k0[-1] is None and k1[-1] == ("diamond", "hf_couture", False) and k2[-1] == ("diamond", "hf_dragon_robe", False)
    assert len({k0, k1, k2}) == 3
