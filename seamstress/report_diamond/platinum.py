"""铂金基座的两个家族件（BASE.md §2）。铂金不动卡高、不动任何一行和数据区、没有自己的动效；在原来的铂金画法
（页眉布纹 / 接缝 / 织唛 / 细边）上只加两样：胶囊上的家族冲孔（Z2），和左页边一条窄的家族边带（Z4，页眉接缝的延续）。

- 誓约（hf_red_thread，羁绊）：页眉的接缝在字标左边拐下来，成为左页边的一根单股线（2u），垂到主人那一行评分条的高度，
  用一道打结针（bartack）收住——不碰第二行。胶囊两端各一个孔，一针穿过去把它钉在行上。
  同家族的钻石（灵魂羁绊）是 ≥ 6u 的两股搓绳、会系住别人、会改主角行；铂金只有一根细线，只系自己。
- 烽火（hf_lighthouse，守望）：左页边一条绗缝的布带（和页眉同一块布），页眉接缝换成压脚的双线，沿布带的边一路走下去。
  胶囊左端冲一个灯窗（拱形的孔），窗里一点灯火——整张卡上唯一的一点暖黄（它紧挨着「本队最高」的金色维度条那一栏，
  所以只留这一点，负场压灰）。"""
from __future__ import annotations

import dataclasses
import math
from typing import Callable

from .. import title_visual as V
from .. import report_skin as RS
from . import art, core
from .core import DEEP, WHITE, Layer

_mix = RS._mix
THREAD = {"w": 2.0, "x": 9.5, "turn": 5.0, "tack": (7.0, 3.2, 5)}        # 线粗、它在左页边的 x、拐弯半径、打结针（宽, 高, 针数）
STRIP = {"x0": RS.METAL["w"] + .5, "w": 9.0, "seam": (1.5, 3.3), "dash": (2.4, 1.5)}   # 布带左缘 / 宽、双线离布带右缘、针脚
LAMP = {"half": 2.5, "x": 5.4}                                            # 灯窗的半宽、中心离胶囊左缘


@dataclasses.dataclass(frozen=True)
class Base:
    """一个铂金称号的两个家族件。pad = 冲孔的胶囊左 / 右各多留的宽度（u）；punch(cv, lay, X0, Y0, X1, Y1, tok, lose)
    在胶囊面画好之后、字之前画；frame(cv, w, h, tok, lose) 画接缝和左页边的边带；lane(cv, row) → 边带占不占这一行的
    左页边（占了：这一行上别的称号的行装饰不在页边放小组合，免得被边带盖掉一半）。"""
    tid: str
    family: str
    pad: tuple
    punch: Callable
    frame: Callable
    lane: Callable | None = None


def _owner_slot(cv) -> dict | None:
    own = RS.owner_row(getattr(cv, "team_rows", None) or [])
    return next((s for s in getattr(cv, "row_slots", ()) if s["row"] is own), None) if own else None


# ---------------------------------------------------------------- 誓约：一根线
def _thread_punch(cv, lay: dict, X0: float, Y0: float, X1: float, Y1: float, tok: dict, lose: bool) -> None:
    cy = (Y0 + Y1) / 2
    face = tuple(cv.face)
    L = Layer(cv.img, cv.k, (X0, Y0, X1, Y1))
    for sg, xe in ((1, X0), (-1, X1)):
        hx = xe + sg * 4.6
        m, d = L.new()
        L.dot(d, hx, cy, 1.75)
        L.paint(m, _mix(tok["enamel"], DEEP, .7))                           # 孔沿（胶囊的厚度）
        m, d = L.new()
        L.dot(d, hx + .15, cy + .25, 1.35)
        L.paint(m, face)                                                    # 孔里露出行底
        L.line([(hx, cy), (xe + sg * 1.0, cy)], 1.15, _mix(tok["accent"], DEEP, .45))
        L.line([(hx, cy - .25), (xe + sg * 1.0, cy - .25)], .75, tok["accent"])       # 一针：从孔里出来，绕过胶囊的端头
    L.commit()


def _bartack(L: Layer, cx: float, cy: float, tok: dict) -> None:
    """打结针：一小段密密的来回针（收线的地方）。"""
    wd, ht, n = THREAD["tack"]
    L.fill(core.rect(cx - wd / 2 - .4, cy - ht / 2 + .5, cx + wd / 2 + .6, cy + ht / 2 + .7), DEEP, .35)
    L.fill(core.rect(cx - wd / 2, cy - ht / 2, cx + wd / 2, cy + ht / 2), _mix(tok["accent"], DEEP, .38))
    m, d = L.new()
    for i in range(n):
        x = cx - wd / 2 + (i + .5) * wd / n
        L.stroke(d, [(x - .25, cy - ht / 2 + .3), (x + .25, cy + ht / 2 - .3)], wd / n * .62, cap=False)
    L.paint(m, tok["accent"])
    m, d = L.new()
    for i in range(n):
        x = cx - wd / 2 + (i + .5) * wd / n
        L.stroke(d, [(x - .45, cy - ht / 2 + .4), (x - .3, cy - .2)], .28, cap=False)
    L.paint(m, _mix(tok["accent"], WHITE, .5))


def _thread_frame(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """接缝照铂金的做法（accent 2u + 冷银滚边，字标下断开），左边那一段不停在外框，而是拐下来成一根线。"""
    H, sw, gap = RS.HEAD["h"], RS.HEAD["seam"], RS.HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    lx, r = THREAD["x"], THREAD["turn"]
    x_r = w - RS.METAL["w"] - 9.0
    if b + gap < x_r:
        cv.rect(b + gap, H, x_r, H + sw, tok["accent"])
        cv.rect(b + gap, H + sw, x_r, H + sw + RS.HEAD["piping"], RS.METAL["hi"])
    slot = _owner_slot(cv)
    ys = H + sw / 2
    L = core.layer(cv, (0, H - 1, lx + r + 6, (slot["bar"][3] if slot else H + 12) + 5))
    x_l = max(lx + r, a - gap)
    pts = [(x_l, ys), (lx + r, ys)] + core.arc(lx + r, ys + r, r, -90, -180, 10)[1:]
    yb = slot["bar"][3] if slot else ys + r + 4
    pts.append((lx, yb - 1.2))
    L.line([(x + .5, y + .7) for x, y in pts], THREAD["w"], DEEP, .32, cap=False)
    L.line(pts, THREAD["w"], _mix(tok["accent"], DEEP, .36), cap=False)
    L.line([(x - .28, y - .28) for x, y in pts], THREAD["w"] * .58, tok["accent"], cap=False)
    _bartack(L, lx, yb, tok)
    L.commit()
    L = core.layer(cv, (x_r - 6, H - 2, x_r + 6, H + 5))                      # 接缝右端也用一道打结针收住
    _bartack(L, x_r, ys + .2, tok)
    L.commit()
    # 线和接缝的粉色面积小：动图的调色板里给它留一格，不然整根线被并成米色（TEST3 B3）
    core.gif_keep(cv, tok["accent"], _mix(tok["accent"], DEEP, .36))
    cv.plat = {"thread": (lx, ys, yb), "owner": slot["row"] if slot else None}


# ---------------------------------------------------------------- 烽火：绗缝布带 + 灯窗
def lamp_color(lose: bool) -> tuple:
    c = V._rgb(V.TITLES["hf_lighthouse"].palette[0])
    return _mix(c, (176, 180, 176), .62) if lose else c


def _lamp_punch(cv, lay: dict, X0: float, Y0: float, X1: float, Y1: float, tok: dict, lose: bool) -> None:
    cy = (Y0 + Y1) / 2
    hw = min(LAMP["half"], (Y1 - Y0) * .16)
    cx = X0 + LAMP["x"]
    night = _mix(DEEP, tok["enamel"], .18)
    L = Layer(cv.img, cv.k, (X0, Y0, X1, Y1))
    L.fills(art.place(art.outline(art.LAMP_WINDOW), cx, cy, hw + .55, hw + .5), _mix(tok["accent"], WHITE, .25))   # 窗框
    L.fills(art.place(art.outline(art.LAMP_WINDOW), cx, cy, hw, hw), night)
    flame = lamp_color(lose)
    L.fills(art.place(art.outline(art.LAMP_FLAME), cx, cy + hw * .35, hw * .95, hw * 1.1), _mix(flame, DEEP, .45), .9)
    L.fills(art.place(art.outline(art.LAMP_FLAME), cx, cy + hw * .45, hw * .68, hw * .86), flame)
    L.fill(core.rect(cx - hw, cy + hw * 1.5 - .5, cx + hw, cy + hw * 1.5), _mix(tok["accent"], WHITE, .25))        # 窗台
    L.commit()
    core.gif_keep(cv, flame)


def _quilt_strip(cv, x0: float, x1: float, y0: float, y1: float, lose: bool) -> None:
    from PIL import Image
    k = cv.k
    cc = RS.cloth_colors("hf_lighthouse", lose)
    hh = y1 - y0
    hi, lo = RS.cloth_masks("ward", float(math.ceil(x1 - x0) + 1), float(math.ceil(hh) + 1), k)
    px = (round(x0 * k), round(y0 * k), round(x1 * k), round(y1 * k))
    size = (px[2] - px[0], px[3] - px[1])
    reg = Image.new("RGB", size, cc["band"])
    reg.paste(cc["lo"], (0, 0), lo.crop((0, 0) + size))
    reg.paste(cc["hi"], (0, 0), hi.crop((0, 0) + size))
    cv.img.paste(reg, px[:2])
    core.redraw(cv)


def _lamp_frame(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    H, gap = RS.HEAD["h"], RS.HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    x0, sw = STRIP["x0"], STRIP["w"]
    x1 = x0 + sw
    cc = RS.cloth_colors("hf_lighthouse", lose)
    _quilt_strip(cv, x0, x1, H, h - RS.METAL["w"] - .5, lose)
    cv.rect(x1, H, x1 + .5, h - RS.METAL["w"] - .5, _mix(cc["band"], DEEP, .55))          # 布带的折边压在底上的影
    on, off = STRIP["dash"]
    thread, shade = tok["accent"], _mix(tok["accent"], DEEP, .5)
    for dx in STRIP["seam"]:                                                             # 压脚双线：沿布带右缘一路向下
        x = x1 - dx - 1.0
        cv.line(x + .25, H + 3, x + .25, h - 5, shade, .7, dash=(on, off))
        cv.line(x, H + 3, x, h - 5, thread, .7, dash=(on, off))
    for x_a, x_b in ((x1 + 1.5, a - gap), (b + gap, w - RS.METAL["w"] - 2)):             # 页眉接缝：同一道双线，字标下断开
        if x_b > x_a:
            cv.rect(x_a, H - .3, x_b, H + .2, _mix(cc["band"], DEEP, .5))
            for dy in (1.2, 3.0):
                cv.line(x_a, H + dy + .25, x_b, H + dy + .25, shade, .7, dash=(on, off))
                cv.line(x_a, H + dy, x_b, H + dy, thread, .7, dash=(on, off))
    cv.plat = {"strip": (x0, H, x1 + .5, h - RS.METAL["w"] - .5)}


BASE = {"hf_red_thread": Base("hf_red_thread", "bond", (3.6, 3.6), _thread_punch, _thread_frame),
        "hf_lighthouse": Base("hf_lighthouse", "ward", (6.2, 0.0), _lamp_punch, _lamp_frame, lane=lambda cv, r: True)}
