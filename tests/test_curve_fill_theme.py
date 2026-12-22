"""领先曲线「本队 / 敌方」两块填充的透明度跟主题走（charts.CURVE_FILL_A，PM 12-22）。
- 墨白：两块填充按渲染出来的像素取色，亮度比 ≥ 2:1（不只算公式）。
- 格温：不动，出图逐字节和改前一样（透明度 0.26 / 0.22 原样）。
- 本队填充不能盖住曲线和 0 线（出图走调色板量化，同一像素前后会差几级，所以按 ≤ 12 级 / ≤ 24 级比）：0 线就在填充的下边沿，取 0 线那一行（本队填充段）确认线色没被填充吃掉。"""
from __future__ import annotations

import io
import os
import sys

import statistics

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

import test_report_dims as H  # noqa: E402
from seamstress import charts as C  # noqa: E402

GWEN_BEFORE = (0.26, 0.22)


@pytest.fixture(scope="module")
def curve():
    c = H.curve_of(H.rift(3, True))
    lead = c["lead"]
    assert max(lead) > 0.3 and min(lead) < -0.3           # 两块填充都要有
    return c


def shot(curve, theme, fills=None, monkeypatch=None):
    if fills is not None:
        monkeypatch.setitem(C.CURVE_FILL_A, theme, fills)
    with C.use_theme(theme):
        png = C.render_curve(curve, "zh")
    return png, Px(Image.open(io.BytesIO(png)).convert("RGB"))


class Px:
    """不用 numpy（CI 没装）：px[y, x] → (r, g, b)。"""
    def __init__(self, im):
        self.w, self.h = im.size
        self.d = list(im.getdata())

    def __getitem__(self, yx):
        y, x = yx
        return self.d[y * self.w + x]


def lum(c):
    c = [v / 255 for v in c]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def dist(a, b):
    return max(abs(p - q) for p, q in zip(a, b))


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)))
    return (lb + 0.05) / (la + 0.05)


def masks(curve, theme, monkeypatch):
    """→ (本队填充像素, 敌方填充像素)：只开一块填充时和全关时相差的像素，往里收 2 px 避开边缘的抗锯齿。"""
    a_us, a_them = C.CURVE_FILL_A[theme]
    _, off = shot(curve, theme, (0.0, 0.0), monkeypatch)
    _, us = shot(curve, theme, (a_us, 0.0), monkeypatch)
    _, them = shot(curve, theme, (0.0, a_them), monkeypatch)
    monkeypatch.setitem(C.CURVE_FILL_A, theme, (a_us, a_them))

    def core(img):
        w, h = off.w, off.h
        m = {(i // w, i % w) for i, (a, b) in enumerate(zip(img.d, off.d)) if a != b}
        return {(y, x) for y, x in m
                if all((y + d, x) in m and (y, x + d) in m for d in (-2, -1, 1, 2))}
    return core(us), core(them), off


def test_ink_fills_rendered_contrast_at_least_2(curve, monkeypatch):
    m_us, m_them, _ = masks(curve, "ink", monkeypatch)
    assert len(m_us) > 500 and len(m_them) > 500
    _, img = shot(curve, "ink")
    med = lambda m: [statistics.median(img[p][k] for p in m) for k in range(3)]       # noqa: E731
    c_us, c_them = med(m_us), med(m_them)
    r = ratio(c_us, c_them)
    assert r >= 2.0, (c_us, c_them, r)
    assert C.CURVE_FILL_A["ink"][1] >= GWEN_BEFORE[1]       # 敌方那块不能为了拉开对比度变得比原来更淡


def test_gwen_bytes_unchanged(curve, monkeypatch):
    assert C.CURVE_FILL_A["gwen"] == GWEN_BEFORE
    now, _ = shot(curve, "gwen")
    before, _ = shot(curve, "gwen", GWEN_BEFORE, monkeypatch)
    assert now == before
    with C.use_theme("no-such-theme"):                       # 未知主题 → 格温
        assert C.render_curve(curve, "zh") == now


@pytest.mark.parametrize("theme", ["ink", "gwen"])
def test_us_fill_keeps_zero_line_and_curve(curve, theme, monkeypatch):
    """和主题色值比，不和同一份代码关掉填充的图比（那样填充画错层也照样过）。"""
    m_us, _, _ = masks(curve, theme, monkeypatch)
    _, img = shot(curve, theme)
    with C.use_theme(theme):
        line_us, zero_c = (C._Cv(1, 1).c(k)[:3] for k in ("team_us", "muted"))
    by_x: dict = {}
    for y, x in m_us:
        by_x.setdefault(x, []).append(y)
    cols = sorted(by_x)[2:-2]
    assert len(cols) > 10
    zero_bad = curve_bad = 0
    for x in cols:
        # 0 线：本队填充下沿往下 8 px 里最像 muted 的像素，要基本就是 muted（被填充盖住会混进本队色）
        y1 = max(by_x[x])
        zero_bad += int(min(dist(img[y, x], zero_c) for y in range(y1 + 1, y1 + 9)) > 16)
        # 曲线：本队填充上沿往上 8 px 里最像本队色的像素，要基本就是本队色（填充画到线上面会变淡）
        y0 = min(by_x[x])
        curve_bad += int(min(dist(img[y, x], line_us) for y in range(y0 - 8, y0)) > 16)
    assert zero_bad <= len(cols) // 10, (zero_bad, len(cols))
    assert curve_bad <= len(cols) // 10, (curve_bad, len(cols))
