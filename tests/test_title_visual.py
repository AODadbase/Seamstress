"""名人堂分层战报 ①a 期：称号视觉数据表（seamstress/title_visual.py）、纹章双出口（emblem.py：SVG / Pillow）、
生成物不过期（tools/gen_title_visual.py --check）、charts 换皮钩子（没挂皮肤 = 输出逐字节不变）。

只用 Pillow（CI 不装 numpy）。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from seamstress import charts, emblem as E, fame_catalog as F, title_visual as V  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "seamstress", "ui")


# ================================================================ 数据表
def test_ids_match_fame_catalog():
    assert set(V.TITLES) == set(F.IDS)


def test_tier_counts_and_tier_rules():
    """REGROUP：黑铁 45 / 铂金 33 / 钻石 18 / 宗师 9；视觉表的档位和 fame_catalog 一致。"""
    assert {t: len(V.by_tier(t)) for t in V.TIERS} == {"T3": 45, "T2": 33, "T1": 18, "T0": 9}
    assert all(V.visual(t)["tier"] == F.tier(t) for t in F.IDS)
    for tid in V.TITLES:
        v = V.visual(tid)
        assert v["family"] in V.FAMILIES and v["badge"]["shape"] == V.BADGE[v["tier"]]
        assert v["emblem"]["kind"] in E.DRAW
        if v["tier"] in ("T1", "T0"):
            assert v["story"], tid                                 # 高档位都有一句来历
        if v["tier"] == "T3":
            assert not v["fx"] and not v["material"], tid          # 黑铁只走通用默认特效


def _tfx_map() -> dict:
    src = open(os.path.join(UI, "tfx_map.js"), encoding="utf-8").read()
    return json.loads(src[src.index("T:{") + 2: src.rindex("}}") + 1])


def test_palette_follows_tfx_map():
    """表里的 palette 和 ui/tfx_map.js 逐项相同（横幅特效还在读它）；称号色另由三色 token 给出（见 test_report_skin）。"""
    T = _tfx_map()
    assert set(V.TITLES) == set(T)                                 # 乱斗之王的横幅参数已补（② 期）
    for tid in set(V.TITLES) & set(T):
        fam, _tier, pal = T[tid][0], T[tid][1], T[tid][2]
        assert V.visual(tid)["family"] == fam, tid
        assert [x.upper() for x in V.TITLES[tid].palette] == [x.upper() for x in pal], tid
        c = V.colors(tid)
        assert all(re.fullmatch(r"#[0-9A-F]{6}", c[k]) for k in ("enamel", "accent", "ink")), tid


# ================================================================ 生成物
def test_generated_js_is_up_to_date():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "gen_title_visual.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_emblem_js_size_budget():
    """纹章 JS 是界面首屏要读的，控制在 400KB 以内（当前约 290KB）。"""
    assert os.path.getsize(os.path.join(UI, "title_emblems.js")) < 400_000
    assert os.path.getsize(os.path.join(UI, "title_visual.js")) < 60_000


# ================================================================ 纹章：SVG 和 Pillow 同一张脸
def _raster(svg: str, size: int, ss: int = 4):
    """把我们自己写出的 SVG（只有 path / circle 两种元素）用 Pillow 重画成 L 遮罩，不管不透明度，只看形状。"""
    from PIL import Image, ImageDraw
    k = size * ss / 96
    im = Image.new("L", (size * ss, size * ss), 0)
    d = ImageDraw.Draw(im)
    for tag, attrs in re.findall(r"<(path|circle)([^>]*)/>", svg):
        A = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        sw = float(A.get("stroke-width", 0)) * k
        if tag == "circle":
            x, y, r = (float(A[n]) * k for n in ("cx", "cy", "r"))
            if A.get("fill") == "none":
                d.ellipse((x - r - sw / 2, y - r - sw / 2, x + r + sw / 2, y + r + sw / 2), outline=255, width=max(1, round(sw)))
            else:
                d.ellipse((x - r, y - r, x + r, y + r), fill=255)
            continue
        pts = [(float(a) * k, float(b) * k) for a, b in re.findall(r"(-?[\d.]+) (-?[\d.]+)", A["d"])]
        if A.get("fill") == "none":
            d.line(pts, fill=255, width=max(1, round(sw)))
            for x, y in pts:
                d.ellipse((x - sw / 2, y - sw / 2, x + sw / 2, y + sw / 2), fill=255)
        elif len(pts) > 2:
            d.polygon(pts, fill=255)
    return im.resize((size, size), Image.BOX)


def _iou(a, b, th=24) -> float:
    A = [v > th for v in a.tobytes()]
    B = [v > th for v in b.tobytes()]
    u = sum(x or y for x, y in zip(A, B))
    return sum(x and y for x, y in zip(A, B)) / u if u else 1.0


def test_svg_matches_pillow_render():
    """96px（SVG 1:1）下两条出口的形状重合度：每个 ≥ .8，平均 ≥ .95。差异只来自整像素线宽取整。"""
    scores = {}
    for tid in V.TITLES:
        e = V.visual(tid)["emblem"]
        scores[tid] = _iou(_raster(E.svg(e["kind"], e["params"]), 96), E.render(e["kind"], e["params"], 96))
    low = {t: round(s, 3) for t, s in scores.items() if s < .8}
    assert not low, low
    assert sum(scores.values()) / len(scores) >= .95


def test_small_svg_keeps_the_shape():
    """≤24px 简化版：去掉了细装饰线，但主形还在（至少有完整版一半的墨量），也不会是空图。"""
    for tid in V.TITLES:
        e = V.visual(tid)["emblem"]
        full, small = _raster(E.svg(e["kind"], e["params"]), 24), _raster(E.svg(e["kind"], e["params"], small=True), 24)
        ink_f, ink_s = sum(full.tobytes()), sum(small.tobytes())
        assert ink_s > 0 and ink_s >= ink_f * .5, tid


# ================================================================ charts 钩子
@pytest.fixture
def card_args():
    from seamstress import score8
    rows = [charts._row(f"玩家{i}", "格温", "", "开团先锋", 80 - i * 5, i + 1, 5, i == 1, False, True,
                        {a: 50 for a in score8.DIMS}, {a: 0 for a in score8.DIMS})
            for i in range(5)]
    head = charts._head("win", 1, "排位赛", "", "28:10", None, False, "sr", None, 0, "zh")
    return rows, head


def test_no_skin_is_byte_identical(card_args, monkeypatch):
    rows, head = card_args
    monkeypatch.setattr(charts, "SKIN", None)
    a = charts.render_card(rows, head, "zh")
    assert a

    class Noop:
        def ground(self, *a):
            pass

        def frame(self, *a):
            pass

    monkeypatch.setattr(charts, "SKIN", Noop())
    assert charts.render_card(rows, head, "zh") == a


def test_skin_hooks_called_and_errors_fall_back(card_args, monkeypatch):
    rows, head = card_args
    base = charts.render_card(rows, head, "zh")
    seen = []

    class Spy:
        def ground(self, cv, rows_, head_):
            seen.append(("ground", cv.w))

        def frame(self, cv, w, h, cut):
            seen.append(("frame", w))

    monkeypatch.setattr(charts, "SKIN", Spy())
    charts.render_card(rows, head, "zh")
    assert [s[0] for s in seen][:1] == ["ground"] and seen[-1][0] == "frame"

    class Boom:                                                   # 画了一半再出错：撤掉画的，照常出默认卡
        def ground(self, cv, *a):
            cv.d.rectangle((0, 0, 400, 400), fill=(255, 0, 0, 255))
            raise RuntimeError("x")

        def frame(self, cv, *a):
            cv.d.rectangle((0, 0, 400, 400), fill=(0, 255, 0, 255))
            raise RuntimeError("y")

    monkeypatch.setattr(charts, "SKIN", Boom())
    assert charts.render_card(rows, head, "zh") == base
    monkeypatch.setattr(charts, "SKIN", Spy())
    seen.clear()
    charts.render_card(rows, head, "zh", layout="tall")
    assert seen == []                                             # 竖版不换皮（换皮只做横版）


def test_unused_emblem_kinds_still_draw():
    """表里暂时没用到的纹章图元也要能两条出口都画（以后换纹章不踩坑）。"""
    used = {V.visual(t)["emblem"]["kind"] for t in V.TITLES}
    for kind in sorted(set(E.DRAW) - used):
        assert _iou(_raster(E.svg(kind), 96), E.render(kind, None, 96)) >= .8, kind
