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
import math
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
# 冻结参照的三块区域（u）和亮度阈值
ZONES = {"throne": (150, 0, 280, 92), "corners": None, "rails": (80, 676, 510, 692)}
LEVELS = (60, 150)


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
    """把一块区域（四角是四小块横着拼起来）裁成一张图。"""
    if name != "corners":
        return _region(img, ZONES[name])
    parts = [_region(img, b) for b in _corner_boxes(h)]
    out = Image.new("RGB", (sum(p.width for p in parts), parts[0].height))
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
    assert [round(v, 3) for v in g["title_box"]] == [396.667, 9.0, 479.167, 38.333]
    assert g["rails"] == RAILS
    assert [round(v, 3) for v in g["throne"]["box"]] == [155.196, 0.8, 273.804, 91.4]        # 规格：不含王座脚下的那一溜


# ---------------------------------------------------------------- 形状（冻结的 1-bit 参照）
def _golden(name, rep, t):
    return os.path.join(GOLD, f"{name}-{rep}-{t}.png")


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
        assert _iou(got, ref) >= .99, (name, rep, t, _iou(got, ref))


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
    for x0, y0, x1, y1 in caps:
        text.paste(0, (math.floor((x0 - 3) * K), math.floor((y0 - 2) * K), math.ceil((x1 + 3) * K), math.ceil((y1 + 2) * K)))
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
    box, n = _text_moved(got, getattr(got["cv"], "cap_boxes", ()))
    assert n > 50_000                                    # 真的有字
    assert box is None, box


def test_mutation_text_reinked_is_caught(monkeypatch):
    """变异：正文整块都按胶囊那样压色。上面那条字层检查必须失败。"""
    got = _spy_paint(monkeypatch)
    spy = RD.CANVAS[TID].paint_canvas
    fake = (10, 60, 540, 700)

    def mutant(cv, *a):
        real_caps = list(getattr(cv, "cap_boxes", ()))
        got["caps"] = real_caps
        cv.cap_boxes = real_caps + [fake]
        return spy(cv, *a)
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(RD.CANVAS[TID], paint_canvas=mutant))
    card("win", cache=False)
    box, _n = _text_moved(got, got["caps"])
    assert box is not None


# ---------------------------------------------------------------- 胶囊后面的淡衬底
def test_capsule_halo_stays_ground():
    """默认胶囊后面那层很淡的衬底不压成深色药丸：胶囊框四角（胶囊外面）是主角行底板的颜色。"""
    s = card("win")
    cv, img = s["cv"], TD.canvas_rgb(s)
    x0, y0, x1, y1 = next(b for b in cv.cap_boxes if b[1] < cv.hero_slot["y"] + cv.hero_slot["full"])
    face = img.getpixel((round((x0 - 6) * K), round(((y0 + y1) / 2) * K)))
    for x, y in ((x0 + 1, y0 + 1), (x1 - 1, y0 + 1), (x0 + 1, y1 - 1), (x1 - 1, y1 - 1)):
        assert img.getpixel((round(x * K), round(y * K))) == face, (x, y)


# ---------------------------------------------------------------- 撤回加高
def test_over_limit_backs_off_to_r5d(monkeypatch, caplog):
    monkeypatch.setitem(charts.S["wide"]["dims"], "max_h", 705)
    with caplog.at_level(logging.INFO, logger=charts.log.name):
        s = card("win", cache=False)
    cv, info = s["cv"], s["info"]
    assert info["h"] == 696 and info["diamond_state"] == "head_back" and cv.head_grow == 24.0 and cv.no_grow
    assert any("刊头加高 44.0u 撤到 24.0u" in r.getMessage() for r in caplog.records)
    assert cv.fleece["info"]["rails"] and cv.fleece["info"]["throne"]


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
