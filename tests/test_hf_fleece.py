"""五杀之王（hf_fleece）宗师画布，PR B：静态整卡（R5f）。只用 PIL（CI 没装 numpy）。

钉住的东西：
- 几何：王座框、称号名框、背光板左缘、卡高、卡底栏杆 15 根的高度，和规格 SPEC-R5f.md 写的数一致（默认夹具，中文，胜负相同）。
- 形状：王座、四角、卡底栏杆三块区域按亮度二值化，和仓库里冻结的 1-bit 参照比 IoU（tests/fixtures/hf_fleece/*.png；
  冻结来源是本 PR 对原型逐块核过的那一版，见 impl/compare/README.md）。
- 字层零容差：charts 写上去的字（画布上和底色不同的像素），除了胶囊（压成锻铁单色）和结果字标（连软光重新压回卡底），
  画布一个像素都不改。
- 撤回加高：超过卡高上限时退到 R5d（刊头只高 24u，王座缩小），状态 head_back，记一行日志。
- 开关关着：两个整卡入口一个都调不到；出错：这张画布退一级，照出图、记日志。
- 字体：report-penta.ttf 在、改过名、字符正好是 PENTA KING 的字母；登记在 manifest，两个打包 spec 都带上它。
"""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import logging
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops  # noqa: E402

import test_report_diamond as TD  # noqa: E402
from seamstress import charts  # noqa: E402
from seamstress import report_diamond as RD  # noqa: E402
from seamstress import title_visual as V  # noqa: E402
from seamstress.report_diamond import hf_fleece as F  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD = os.path.join(ROOT, "tests", "fixtures", "hf_fleece")
TID = "hf_fleece"
K = 6                                                     # 画布 px / u
# 规格 SPEC-R5f.md 1.2.3：默认中文夹具（胜负相同）的 15 根栏杆高度，5.3 是让字裁短的
RAILS = [5.2, 7.2, 5.6, 5.3, 7.2, 5.6, 6.8, 5.3, 5.6, 6.8, 8.0, 5.2, 7.2, 5.6, 6.8]
RAIL_TOP_Y0, RAIL_TOP_Y1 = 694, 705                       # 栏杆顶端所在的那一溜（u）；最矮的一根 5.2u，顶在 704.8u
# 冻结参照的三块区域（u）和亮度阈值
# rails 在卡底（R5f 加高后：横杠 706.8–708u，规格里的 686.8 是插入 20u 刊头带之前的坐标）；seam = 中缝一段（两栏之间，
# 字不会到）；sides = 左右外框（字离边 ≥ 12u）
# rails 只冻结和字无关的下半截（横杠、脚、杆身最矮那一截以下）。上半截的高度按字让开（字的栅格化各平台差一两个像素，
# CI 的 macOS 上 IoU 掉到 0.87），改由 test_rail_tops_follow_the_frozen_profile 按列比顶端高度，给 0.5u 容差
ZONES = {"throne": (150, 0, 280, 92), "corners": None, "rails": (80, RAIL_TOP_Y1, 510, 712), "seam": (309, 160, 316, 640),
         "sides": None}
IOU_MIN: dict = {}
LEVELS = (18, 60, 150)                                  # 暗铁 / 铁 / 受光：三档亮度各比一次


def card(rep="win", lang="zh", **kw):
    return TD.shot(TID, rep, lang=lang, **kw)


def _region(img, box):
    return img.crop(tuple(round(v * K) for v in box))


def _corner_boxes(h):
    return [(0, 0, 14, 14), (536, 0, 550, 14), (0, h - 14, 14, h), (536, h - 14, 550, h)]


def _bits(img, t):
    return img.convert("L").point(lambda v: 255 if v > t else 0).convert("1")


def _iou(a, b):
    a, b = a.convert("L"), b.convert("L")
    inter = ImageChops.multiply(a, b).histogram()[255]
    union = ImageChops.lighter(a, b).histogram()[255]
    return inter / union if union else 1.0              # 两边都空 = 一样


def _zone_strip(img, h, name):
    """把一块区域（四角、左右外框是几小块横着拼起来）裁成一张图。"""
    if name not in ("corners", "sides"):
        return _region(img, ZONES[name])
    boxes = _corner_boxes(h) if name == "corners" else [(0, 100, 7, h - 40), (544, 100, 550, h - 40)]
    parts = [_region(img, b) for b in boxes]
    out = Image.new("RGB", (sum(p.width for p in parts), max(p.height for p in parts)))
    x = 0
    for p in parts:
        out.paste(p, (x, 0))
        x += p.width
    return out


# ---------------------------------------------------------------- 注册
def test_registered_as_grandmaster():
    assert TID in V.GRANDMASTER and TID in RD.CANVAS and RD.whole_card(TID) and V.TITLES[TID].tier == "T0"
    assert not RD.whole_card("hf_couture") and not RD.whole_card(None)


# ---------------------------------------------------------------- 几何
@pytest.mark.parametrize("rep", ["win", "lose"])
def test_geometry_matches_the_spec(rep):
    s = card(rep)
    cv, info = s["cv"], s["info"]
    assert info["h"] == 716 and info["diamond_state"] == "full" and cv.head_grow == 44.0
    g = cv.fleece["info"]
    assert g["banner_x0"] == 118.0
    # 称号名框和栏杆高度取决于字的栅格化（随包字体，但各平台的 FreeType 可能差一两个像素）：精确值见冻结形状，这里给 0.5u 容差
    assert all(abs(a - b) <= .5 for a, b in zip(g["title_box"], (396.667, 9.0, 479.167, 38.333)))
    assert len(g["rails"]) == len(RAILS) and all(abs(a - b) <= .5 for a, b in zip(g["rails"], RAILS))
    assert [round(v, 3) for v in g["throne"]["box"]] == [155.196, 0.8, 273.804, 91.4]        # 规格：不含王座脚下的那一溜


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_title_name_and_radar_plate_are_painted(rep):
    """称号名「五杀之王」是骨白的字（不只是框的位置对）；左右框内沿的颜色；雷达那块铁板画了（板子内侧右缘是铁板色）。"""
    s = card(rep)
    cv, img = s["cv"], TD.canvas_rgb(s)
    x0, y0, x1, y1 = cv.fleece["info"]["title_box"]
    reg = _region(img, (x0, y0, x1, y1)).convert("L")
    bright = sum(reg.histogram()[200 if rep == "win" else 140:])          # 负场的称号名是暗一档的骨灰色
    assert bright > .12 * reg.width * reg.height, bright
    lip = F.HOT if rep == "win" else F.DARK["lip"]                            # 左右框内沿：胜场烧红受光面，负场暗铁
    assert img.getpixel((round(7 * K), round(300 * K))) == tuple(lip)
    assert img.getpixel((round(544.5 * K), round(300 * K))) == tuple(lip)
    pts = cv.fleece["panels"][0]
    ys = [y for _x, y in pts]
    face = F.DARK["panel"] if rep == "lose" else F.PANEL
    assert img.getpixel((round((F.PX1 - 2) * K), round((min(ys) + max(ys)) / 2 * K))) == tuple(face)


# ---------------------------------------------------------------- 形状（冻结的 1-bit 参照）
def _golden(name, rep, t):
    return os.path.join(GOLD, f"{name}-{rep}-{t}.png")


def _top_profile(img, t=60):
    """栏杆顶端那一溜，每一列最上面一个亮度 > t 的像素行（没有 = -1）。"""
    band = _region(img, (80, RAIL_TOP_Y0, 510, RAIL_TOP_Y1)).convert("L")
    w, h = band.size
    px = band.load()
    return [next((y for y in range(h) if px[x, y] > t), -1) for x in range(w)]


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_rail_tops_follow_the_frozen_profile(rep):
    """栏杆顶端按列比：有没有杆的列要对上（允许 2% 的列在杆边上差一列），顶端高度差 ≤ 0.5u（3 px）。"""
    got = _top_profile(TD.canvas_rgb(card(rep)))
    path = os.path.join(GOLD, f"rail-tops-{rep}.json")
    if os.environ.get("SEAMSTRESS_FREEZE_FLEECE"):
        with open(path, "w") as f:
            json.dump(got, f)
    with open(path) as f:
        ref = json.load(f)
    assert len(ref) == len(got)
    both = [(a, b) for a, b in zip(got, ref) if a >= 0 and b >= 0]
    one = sum((a >= 0) != (b >= 0) for a, b in zip(got, ref))
    assert one <= .02 * len(ref), one
    assert len(both) >= .9 * sum(b >= 0 for b in ref)
    far = [abs(a - b) for a, b in both if abs(a - b) > .5 * K]
    assert not far, far[:10]


@pytest.mark.parametrize("rep", ["win", "lose"])
@pytest.mark.parametrize("name", sorted(ZONES))
def test_shapes_match_the_frozen_masks(rep, name):
    s = card(rep)
    img = TD.canvas_rgb(s)
    zone = _zone_strip(img, s["info"]["h"], name)
    for t in LEVELS:
        got = _bits(zone, t)
        path = _golden(name, rep, t)
        if os.environ.get("SEAMSTRESS_FREEZE_FLEECE"):          # 改了画法、重新核过原型以后才冻结（见 impl/compare/README.md）
            os.makedirs(GOLD, exist_ok=True)
            got.save(path)
        ref = Image.open(path)
        assert ref.size == got.size, (name, rep, t)
        assert _iou(got, ref) >= IOU_MIN.get(name, .99), (name, rep, t, _iou(got, ref))


def test_mutation_moved_throne_is_caught(monkeypatch):
    """变异：王座整体右移 1u。上面那条形状检查必须失败。"""
    real = F.throne

    def moved(*a, **k):
        th = real(*a, **k)
        return dict(th, faces=[([(x + 1, y) for x, y in poly], kind) for poly, kind in th["faces"]])
    monkeypatch.setattr(F, "throne", moved)
    s = card("win", cache=False)
    zone = _zone_strip(TD.canvas_rgb(s), s["info"]["h"], "throne")
    assert min(_iou(_bits(zone, t), Image.open(_golden("throne", "win", t))) for t in LEVELS) < .99


# ---------------------------------------------------------------- 字层零容差
def _spy_paint(monkeypatch):
    got = {}
    spec = RD.CANVAS[TID]
    real = spec.paint_canvas

    def spy(cv, w, h, cut, tok, lose):
        W, H = cv.img.width, round(h * cv.k)
        got["before"] = cv.img.crop((0, 0, W, H)).convert("RGB")
        got["ref"] = F.core.ground_ref(cv, (0, 0, W, H))
        real(cv, w, h, cut, tok, lose)
        got["after"] = cv.img.crop((0, 0, W, H)).convert("RGB")
        got["cv"] = cv
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(spec, paint_canvas=spy))
    return got


def _text_moved(got, caps):
    """charts 写上去的字（画布上和底色不同的像素）里，被整卡画法改过的那些的框；None = 一个没改。
    胶囊（压色）、结果字标（连软光压回卡底）、两栏之间默认的分栏线（原型没有）不算。返回 (框, 字的像素数)。"""
    cv = got["cv"]
    r, g, b = ImageChops.difference(got["before"], got["ref"]).split()
    text = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v else 0)
    for c in caps:                                       # 只扣胶囊自己的外形（不是外扩的框：框里有别的行的字）
        ox, oy = c["at"]
        text.paste(0, (ox, oy), c["outer"].point(lambda v: 255 if v else 0))
    mk = cv.mark
    px, py = mk["pos"]
    text.paste(0, (px, py, px + mk["img"].width, py + mk["img"].height))
    sx = charts.S["wide"]["seam_x"]
    text.paste(0, (int((sx - 1) * K), round(charts.S["wide"]["body_y"] * K), int((sx + 1) * K) + 1, text.height))
    r, g, b = ImageChops.difference(got["before"], got["after"]).split()
    moved = ImageChops.multiply(ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v else 0), text)
    return moved.getbbox(), text.histogram()[255]


@pytest.mark.parametrize("rep,lang", [("win", "zh"), ("lose", "en")])
def test_text_pixels_are_untouched(monkeypatch, rep, lang):
    got = _spy_paint(monkeypatch)
    card(rep, lang, cache=False)
    box, n = _text_moved(got, got["cv"].cap_shapes)
    assert n > 50_000                                    # 真的有字
    assert box is None, box


def test_mutation_text_reinked_is_caught(monkeypatch):
    """变异：正文整块都按胶囊那样压色。上面那条字层检查必须失败。"""
    got = _spy_paint(monkeypatch)
    spy = RD.CANVAS[TID].paint_canvas
    def mutant(cv, *a):                                  # 多一枚"胶囊"，外形盖住整个正文
        real_caps = list(cv.cap_shapes)
        got["caps"] = real_caps
        W, H = cv.img.size
        cv.cap_shapes = real_caps + [{"at": (0, 0), "outer": Image.new("L", (W, H), 255), "glyph": Image.new("L", (W, H), 0)}]
        return spy(cv, *a)
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(RD.CANVAS[TID], paint_canvas=mutant))
    card("win", cache=False)
    box, _n = _text_moved(got, got["caps"])
    assert box is not None


# ---------------------------------------------------------------- 胶囊
def test_hero_capsule_is_forged_iron():
    """主角行胶囊：外形里压成锻铁单色（铁板 → 冷灰 → 骨白），字骨白；外形以外不压（PM 12-22 第 3 条）。"""
    s = card("win")
    cv, img = s["cv"], TD.canvas_rgb(s)
    c = cv.cap_shapes[0]
    ox, oy = c["at"]
    glyph = c["glyph"].point(lambda v: 255 if v == 255 else 0)
    n = glyph.histogram()[255]
    assert n > 500
    hit = sum(1 for i, v in enumerate(glyph.getdata()) if v and img.getpixel((ox + i % glyph.width, oy + i // glyph.width)) == F.REINK[2])
    assert hit == n


def test_dark_capsule_text_stays_readable(monkeypatch):
    """胶囊字是深色、压在深色胶囊面上（测试 12-27 Bug 1：只按亮度压色时字和面压成同一个铁色，字整个没了）。
    这里把第 3 行那枚胶囊的字色钉成深色，压色以后字必须是骨白、面不是骨白。"""
    from seamstress import report_skin
    real = report_skin.tokens
    monkeypatch.setattr(report_skin, "tokens", lambda tid, lose: dict(real(tid, lose), ink=(7, 11, 28))
                        if tid == "hf_spindle" else real(tid, lose))
    monkeypatch.setattr(report_skin, "NEED", 0.0)              # 第一个候选（ink）就用：字一定是深色
    got = _spy_paint(monkeypatch)
    card("aram", "en", fames=(TID, None, "hf_spindle", None, None), cache=False)
    cv = got["cv"]
    c = cv.cap_shapes[1]
    ox, oy = c["at"]
    w = c["glyph"].width
    idx = [i for i, v in enumerate(c["glyph"].getdata()) if v == 255]
    assert len(idx) > 200
    assert {got["before"].getpixel((ox + i % w, oy + i // w)) for i in idx} == {(7, 11, 28)}      # 前提：字真是深色
    assert all(got["after"].getpixel((ox + i % w, oy + i // w)) == F.REINK[2] for i in idx)
    face = [got["after"].getpixel((ox + i % w, oy + i // w)) for i, v in enumerate(c["outer"].getdata())
            if v == 255 and not c["glyph"].getpixel((i % w, i // w))]
    assert sum(1 for p in face if p == F.REINK[2]) < len(face) // 2         # 面不是骨白：字和面分得开


# ---------------------------------------------------------------- 别的装饰不撞字
def test_corner_skip_really_skips(monkeypatch):
    """角上有字时那个角真的不画：同一张卡、强行让下面两个角都"有字"，那两块角片区域和正常的卡不一样。"""
    s0 = card("win")
    h = s0["info"]["h"]
    monkeypatch.setattr(F, "_corner_skip", lambda cv, touched, h: (2, 3))
    s1 = card("win", cache=False)
    for box in _corner_boxes(h)[2:]:
        a, b = _region(TD.canvas_rgb(s0), box), _region(TD.canvas_rgb(s1), box)
        assert ImageChops.difference(a, b).getbbox() is not None, box


def test_corner_with_text_is_skipped():
    """下面两个角：角片（外扩 TEXT_CLEAR）里有字 → 不画这个角（审查 I4：短卡右栏最后一行落到右下角）。"""
    h = 534.0
    t = Image.new("L", (round(550 * K), round(h * K)), 0)
    assert F._corner_skip(_Cv(), t, h) == ()
    t.paste(255, (round(530 * K), round((h - 18) * K), round(540 * K), round((h - 14) * K)))
    assert F._corner_skip(_Cv(), t, h) == (3,)


class _Cv:
    k = K


def test_roast_never_crosses_the_throne():
    """全队一句话（只在输得很难看时有）：放不下王座左边就这张卡不画这一句（审查 B2），王座那一段页眉没有字。"""
    for lang in ("zh", "en"):
        s = TD.shot(TID, "aram", lang=lang)
        assert s["cv"].head_layout["roast_xr"] == F.ROAST_XR
    rep = TD.H.mode(11, "ARAM")
    assert charts.head_from_report(rep, "zh").get("roast")
    TD.REPS["roast11"] = rep
    try:
        s = TD.shot(TID, "roast11")
    finally:
        TD.REPS.pop("roast11", None)
    assert not getattr(s["cv"], "roast", False)


# ---------------------------------------------------------------- 撤回加高
def test_over_limit_backs_off_to_r5d(monkeypatch, caplog):
    monkeypatch.setitem(charts.S["wide"]["dims"], "max_h", 705)
    with caplog.at_level(logging.INFO, logger=charts.log.name):
        s = card("win", cache=False)
    cv, info = s["cv"], s["info"]
    assert info["h"] == 696 and info["diamond_state"] == "head_back" and cv.head_grow == 24.0 and cv.no_grow
    assert any("刊头加高 44.0u 撤到 24.0u" in r.getMessage() for r in caplog.records)
    assert cv.fleece["info"]["rails"] and cv.fleece["info"]["throne"]


def test_still_too_tall_falls_back_and_keeps_comments(monkeypatch, caplog):
    """刊头撤回到 R5d 还超高：不画宗师整卡、退一级，短评留着（测试 12-27 Bug 2：以前这里去掉短评，或者整张不出）。"""
    off = card("win", on=False)
    monkeypatch.setitem(charts.S["wide"]["dims"], "max_h", off["info"]["h"] + 8)
    with caplog.at_level(logging.INFO):
        s = card("win", cache=False)
    assert s["png"] and s["info"]["rev"] == "cm" and s["info"]["h"] == off["info"]["h"]
    assert not getattr(s["cv"], "fleece", None)
    assert any("刊头撤回后卡还是超高" in r.getMessage() for r in caplog.records)
    assert s["png"] == off["png"]                       # 退下来的这张 = 开关关着的同一张卡（整张按关着画，不是半套宗师层）


@pytest.mark.parametrize("where", ["画卡底之前", "画完卡底"])
def test_over_time_budget_falls_back_to_the_plain_card(monkeypatch, caplog, where):
    """单张宗师卡从铺底算起超过 RD.PAINT_BUDGET 秒（PM 12-27：5 秒）：不要称号层，退下来的那张 = 开关关着的同一张卡，记日志。
    两处检查都要管用：卡底画之前已经超时，或者卡底本身画得太慢。"""
    off = card("win", on=False)
    if where == "画卡底之前":
        monkeypatch.setattr(RD, "PAINT_BUDGET", 0.0)
    else:
        spec = RD.CANVAS[TID]

        def slow(cv, *a):
            spec.paint_canvas(cv, *a)
            cv.paint_t0 -= RD.PAINT_BUDGET + 1          # 等于卡底画了 6 秒
        monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(spec, paint_canvas=slow))
    with caplog.at_level(logging.WARNING):
        s = card("win", cache=False)
    assert s["png"] == off["png"]
    assert any("超过上限" in r.getMessage() and where in r.getMessage() for r in caplog.records)


def test_normal_card_is_well_inside_the_time_budget():
    """正常一张宗师卡不碰上限（上限是保护，不是常态）：至少留一半余量。"""
    import time
    t = time.monotonic()
    s = card("win", cache=False)
    assert s["cv"].fleece["info"]["rails"]
    assert time.monotonic() - t < RD.PAINT_BUDGET / 2


def test_row_redo_rolls_back_capsule_shapes(monkeypatch):
    """别的行的行装饰出错、这一行重画时，胶囊的外形记录跟着回滚（charts._ROW_LISTS）：一枚胶囊只记一次，不会压两遍色。"""
    spec = RD.CANVAS["hf_couture"]

    def boom(*a, **k):
        raise RuntimeError("测试：行装饰出错")
    monkeypatch.setitem(RD.CANVAS, "hf_couture", dataclasses.replace(spec, row_deco=boom))
    s = card("win", fames=(TID, "hf_couture", TD.H.OTHER["T3"], None, None), cache=False)
    cv = s["cv"]
    assert len(cv.cap_shapes) == len(cv.cap_boxes) >= 2
    assert len({c["at"] for c in cv.cap_shapes}) == len(cv.cap_shapes)


# ---------------------------------------------------------------- 其他状态都出图
@pytest.mark.parametrize("kw", [dict(rep="win", lang="en"), dict(rep="lose", lang="en"), dict(rep="aram"), dict(comments=False),
                                dict(names=["Ｗｗｗｗｗｗｗｗｗｗｗｗｗｗ#KR1", None, None, None, None])])
def test_other_states_render(kw):
    s = card(**kw)
    assert s["png"] and s["info"]["diamond_state"] in RD.CANVAS[TID].states and s["cv"].fleece["info"]["rails"]
    assert s["info"]["h"] <= charts.S["wide"]["dims"]["max_h"]


def test_not_first_holder_gets_no_canvas():
    """持有者不是本队第一名：不画整卡（PM 12-22 第 6 条，那一行另看）。"""
    s = TD.shot(None, fames=("hf_couture", TID, TD.H.OTHER["T3"], None, None))
    assert not getattr(s["cv"], "fleece", None)


@pytest.mark.parametrize("layout", ["tall", "local", "arena"])
def test_out_of_scope_layouts_skip_the_canvas(layout):
    kw = {"local": dict(layout="wide", kw={"dims": True, "mark": False}), "tall": dict(layout="tall"),
          "arena": dict(rep="arena")}[layout]
    s = card(**kw)
    assert s["png"] and not getattr(s["cv"], "fleece", None)


# ---------------------------------------------------------------- 动图（本 PR 不加自己的动效；默认的字标扫光、雷达轮换照常）
def test_gif_keeps_the_throne_and_rotates_only_the_radar():
    """动图出得来；最后一帧（停在静态卡上）在雷达框以外和静态 PNG 几乎一样（调色板量化差几级），王座那一块一样。"""
    s = card("win", motion="gif")
    gif = Image.open(io.BytesIO(s["info"]["motion"]))
    assert gif.n_frames > 1
    png = Image.open(io.BytesIO(s["png"])).convert("RGB")
    gif.seek(gif.n_frames - 1)
    last = gif.convert("RGB").resize(png.size)
    k = png.width / 550
    x0, y0, x1, y1 = s["cv"].radar["box"]
    for box in ((150, 0, 280, 92), (0, 100, 300, 300)):           # 王座、左栏前两行：都在雷达框外
        assert box[2] <= x0 or box[0] >= x1 or box[3] <= y0 or box[1] >= y1
        d = ImageChops.difference(png.crop(tuple(round(v * k) for v in box)), last.crop(tuple(round(v * k) for v in box)))
        assert max(d.convert("L").getextrema()) <= 40, box


# ---------------------------------------------------------------- 开关 / 出错
def test_switch_off_never_paints(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("开关关着却进了五杀之王的整卡画法")
    spec = RD.CANVAS[TID]
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(spec, paint_ground=boom, paint_canvas=boom))
    s = card("win", on=False, cache=False)
    assert s["png"] and not getattr(s["cv"], "fleece", None)


@pytest.mark.parametrize("entry", ["paint_ground", "paint_canvas"])
def test_failure_falls_back_with_a_log(monkeypatch, caplog, entry):
    def boom(*a, **k):
        raise RuntimeError("测试：五杀之王画布出错")
    spec = RD.CANVAS[TID]
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(spec, **{entry: boom}))
    with caplog.at_level(logging.WARNING):
        s = card("win", cache=False)
    assert s["png"] and Image.open(io.BytesIO(s["png"])).size[0] == 1650
    assert any(r.levelno >= logging.WARNING for r in caplog.records)
    assert s["info"].get("diamond_state") != "full" or entry == "paint_canvas" and getattr(s["cv"], "canvas_broken", False)


# ---------------------------------------------------------------- 字体
PENTA = os.path.join(ROOT, "seamstress", "ui", "assets", "fonts", F.FONT_EN)


def test_penta_font_is_a_renamed_minimal_subset():
    fontTools = pytest.importorskip("fontTools")  # noqa: F841
    from fontTools.ttLib import TTFont
    assert os.path.exists(PENTA)
    f = TTFont(PENTA)
    assert f["name"].getDebugName(1) == "Seamstress Report Penta" and "fvar" not in f
    assert {chr(c) for c in f.getBestCmap()} == set("PENTA KING")
    for r in f["name"].names:
        if r.nameID not in (0, 13, 14):
            assert "Grenze" not in r.toUnicode()


def test_title_name_comes_from_the_catalog_and_fits_the_font():
    """刊头的称号名取自名人堂目录；英文字标的每个字母都在 report-penta.ttf 里（改名时字体要跟着重新取子集）。"""
    from seamstress import fame_catalog
    import importlib.util
    assert F.title_name("zh") == fame_catalog.BY_ID[TID]["zh"] == "五杀之王"
    assert F.title_name("en") == fame_catalog.BY_ID[TID]["en"].upper()
    spec = importlib.util.spec_from_file_location("subset_font", os.path.join(ROOT, "tools", "subset_font.py"))
    sf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sf)
    assert sf.PENTA_WORD == F.title_name("en")


def test_penta_font_is_registered_and_bundled():
    man = json.load(open(os.path.join(ROOT, "assets", "manifest.json"), encoding="utf-8"))
    rel = "seamstress/ui/assets/fonts/" + F.FONT_EN
    e = next(a for a in man["assets"] if a["file"] == rel)
    assert e["license"] == "OFL-1.1" and e["sha256"] == hashlib.sha256(open(PENTA, "rb").read()).hexdigest()
    notice = open(os.path.join(ROOT, "seamstress", "ui", "assets", "licenses", "FONTS-NOTICE.txt"), encoding="utf-8").read()
    assert F.FONT_EN in notice and "Grenze Gotisch" in notice and "SIL OPEN FONT LICENSE Version 1.1" in notice
    import test_packaging as P
    for name, spec in P.SPECS.items():
        datas = P.run_spec(spec)["datas"]
        hit = [(src, to) for src, to in datas if os.path.isdir(src) and os.path.abspath(PENTA).startswith(os.path.abspath(src) + os.sep)]
        assert hit, f"{name} 的 spec 没把 {rel} 带进包"
        src, to = hit[0]
        assert os.path.join(to, os.path.relpath(PENTA, src)).replace(os.sep, "/") == rel, name
