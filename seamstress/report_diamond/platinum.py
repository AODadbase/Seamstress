"""铂金基座的两个家族件（BASE.md §2）。铂金不动卡高、不动任何一行和数据区、没有自己的动效；在原来的铂金画法
（页眉布纹 / 接缝 / 织唛 / 细边）上只加两样：胶囊上的家族冲孔（Z2），和左页边一条窄的家族边带（Z4）。George 12-20 定了
「可以带线」；第 3 轮盲测里两条边带在遮罩灰度下都看不见，第 5 轮重画成靠明度读得出的东西：边带都离外框一小段、缝在
底上（读成「缝上去的东西」，不是版式变了），整卡高，只占左页边（x < 15u），不碰任何一行的字和条。

- 誓约（hf_red_thread，羁绊）：一条窄的缎带（6.5u）沿左页边缝下来，正中一道平针（一针一针的线迹：针脚有受光的一面、
  底下有影、两头各一个针眼），在主人那一行用一道打结针（bartack）横着钉住——线是缝上去的，不拐进任何一行，不碰评分条。
  同家族的钻石（灵魂羁绊）是 ≥ 6u 的两股搓绳，从页眉接缝拐下来变成主角行的评分条、会系住别人；铂金是一条平的缎带和
  一道针脚，形态上是两种东西（不是缩小的绳）。胶囊两端各一个孔，一针穿过去把它钉在行上。
- 烽火（hf_lighthouse，守望）：一条绗缝的夹棉带（10u）：平的带身上压着菱格的缝线（压下去的细沟），每个交点一颗扣
  （包边的颜色，比带身深——第 6 轮：原来是白钉，小图里读成一串灯珠），右边一道包边，包边正中一道明线；页眉接缝是
  压脚的双线。靠明暗读（灰度下也是一条有格的带子），不靠色相；带身的饱和度压到 .45。胶囊左端冲一个灯窗（拱形的孔），窗里一点灯火——整张卡上唯一的一点暖黄（它紧挨着「本队最高」
  的金色维度条那一栏，所以只留这一点，负场压灰；绗缝带上没有暖黄）。

两条边带都是「一小块花样往下铺」：一个周期画一次（导出像素的整数倍），整条是它的重复——动图里几乎只多花一遍花样的字节。"""
from __future__ import annotations

import dataclasses
import functools
import math
from typing import Callable

from .. import title_visual as V
from .. import report_skin as RS
from . import art, core
from .core import DEEP, WHITE, Layer

_mix = RS._mix
# 誓约的缎带：x0 / w = 左缘和宽；edge = 两边织边的宽；sheen = 缎面受光的那一道的宽（贴着左织边）；line = 线迹离左缘多远
# （不在正中：正中一道虚线读成马路）；stitch = 平针（针长, 针距, 线粗），tilt = 手缝的针脚一左一右各歪多少（u）——
# 一个周期 = 两针，是导出像素的整数倍；tack = 主人那一行的打结针（宽, 高, 针数）；end = 上下两头的小打结针
# near = 主人那一行的打结针离端头的小打结针不到这么远（u）→ 端头那一道不画（主人在第 1 行时两道只隔 17u，原大看是两道
# 乱线，REVIEW5）
RIBBON = {"x0": 5.0, "w": 8.0, "edge": .5, "sheen": 1.4, "line": 5.3, "stitch": (3.6, 2.4, 1.2), "tilt": .13,
          "tack": (10.5, 3.6, 8), "end": (7.5, 3.0, 6), "near": 20.0}
# 烽火的绗缝带：x0 / w = 左缘和宽；bind = 右边包边的宽；cell = 一格菱形的高（一个周期）= 绗缝那一幅的宽（缝线都是 45°：
# 每一行像素是上一行平移 1 px，动图里花样几乎不多花字节）；stud = 钉的半径；seam = 包边上的明线（中线）离带子右缘
# 多远，thread = 线粗；dash = 针脚（长, 距）——cell 是它一个周期的整数倍。所有竖线都落在导出整像素上（1/3u = 1 px）。
# 第 6 轮降调（REVIEW5：带身饱和度 .77、白钉每 7u 一颗、两道亮虚线——291 px 里是青色条上一串白点，读成灯带 / 胶片齿孔）：
# sat = 带身 / 包边 / 明线的饱和度上限（HSL；明度不动，灰度里照样读得出）；钉换成包边的颜色（压下去的一颗扣，不是亮点）；
# 包边上的明线只留一道（在包边正中）
QUILT = {"x0": 4.0, "w": 10.0, "bind": 3.0, "cell": 7.0, "stud": .85, "seam": (4 / 3,), "dash": (2.0, 1.5), "valley": 2 / 3,
         "thread": 2 / 3, "sat": {"mid": .45, "bind": .5, "thread": .32}}
LAMP = {"half": 2.5, "x": 5.4}                                            # 灯窗的半宽、中心离胶囊左缘
LANE_R = 15.0                                                             # 两条边带（连影子、打结针）都不超过这条线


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


def ribbon_colors(tok: dict) -> dict:
    """缎带和线迹的颜色：带身 = 称号的 enamel（比卡底亮 ≥ 40 级灰度：灰度下是一条看得见的带子）；线 = accent。"""
    body = _mix(tok["enamel"], tok["accent"], .28)
    return {"body": body, "edge": _mix(body, DEEP, .5), "sheen": _mix(body, tok["ink"], .16), "thread": tok["ink"],
            "lit": WHITE, "under": _mix(body, DEEP, .62), "hole": _mix(body, DEEP, .8), "tack": _mix(body, DEEP, .55)}


def _tile(k: float, w: float, h: float, fill: tuple):
    """一个周期的花样：(小图, 画它的图层)。小图左上角 = 花样的 (0, 0)。"""
    from PIL import Image
    im = Image.new("RGB", (round(w * k), round(h * k)), tuple(fill))
    return im, Layer(im, k, (0, 0, w, h))


@functools.lru_cache(maxsize=8)
def _ribbon_tile(k: float, cols: tuple):
    """缎带的一个周期（两针）：带身 + 两边的织边 + 缎面的一道光 + 手缝的平针（针眼、线压在缎面上的影、线、线上的高光）。"""
    c = dict(cols)
    w, e = RIBBON["w"], RIBBON["edge"]
    on, off, sw = RIBBON["stitch"]
    P = 2 * (on + off)
    im, L = _tile(k, w, P, c["body"])
    L.fill(core.rect(e, 0, e + RIBBON["sheen"], P), c["sheen"])             # 缎面受光的一道（贴着左边的织边）
    L.fill(core.rect(0, 0, e, P), c["edge"])                                # 两边的织边
    L.fill(core.rect(w - e, 0, w, P), c["edge"])
    xc, t = RIBBON["line"], RIBBON["tilt"]
    for i, sg in enumerate((1, -1)):
        y0 = off / 2 + i * (on + off)
        y1 = y0 + on
        a, b = (xc - sg * t, y0), (xc + sg * t, y1)
        m, d = L.new()
        for x, y in (a, b):                                                 # 针眼：线从这里扎下去
            L.dot(d, x, y, .62)
        L.paint(m, c["hole"])
        L.line([(a[0] + .38, a[1] + .5), (b[0] + .38, b[1] + .2)], sw, c["under"])        # 线压在缎面上的影
        L.line([(a[0], a[1] + .15), (b[0], b[1] - .15)], sw, c["thread"])
        hx = (b[0] - a[0]) * .1
        L.line([(a[0] - .26 + hx, a[1] + .5), (a[0] - .26 + hx * 5.5, a[1] + on * .58)], .36, c["lit"], cap=False)  # 线是圆的：一道高光
    L.commit()
    return im


def _lay(cv, tile, x0: float, y0: float, y1: float, origin: float) -> None:
    """把一个周期的花样从 origin 起往下铺，只留 y0–y1 这一段。"""
    k = cv.k
    px0, py0, py1 = round(x0 * k), round(y0 * k), round(y1 * k)
    y = round(origin * k)
    while y < py1:
        top, bot = max(y, py0), min(y + tile.height, py1)
        if bot > top:
            cv.img.paste(tile.crop((0, top - y, tile.width, bot - y)), (px0, top))
        y += tile.height
    core.redraw(cv)


def _bartack(L: Layer, cx: float, cy: float, c: dict, size: tuple) -> None:
    """打结针：一小段密密的来回针（把线 / 带子钉死的地方）。size = (宽, 高, 针数)；c = ribbon_colors。"""
    wd, ht, n = size
    L.fill(core.rect(cx - wd / 2 - .4, cy - ht / 2 + .5, cx + wd / 2 + .6, cy + ht / 2 + .7), DEEP, .4)
    L.fill(core.rect(cx - wd / 2, cy - ht / 2, cx + wd / 2, cy + ht / 2), c["tack"])
    m, d = L.new()
    for i in range(n):
        x = cx - wd / 2 + (i + .5) * wd / n
        L.stroke(d, [(x - .25, cy - ht / 2 + .3), (x + .25, cy + ht / 2 - .3)], wd / n * .62, cap=False)
    L.paint(m, c["thread"])
    m, d = L.new()
    for i in range(n):
        x = cx - wd / 2 + (i + .5) * wd / n
        L.stroke(d, [(x - .45, cy - ht / 2 + .4), (x - .3, cy - .2)], .3, cap=False)
    L.paint(m, c["lit"])


def _thread_frame(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """接缝照铂金的做法（accent 2u + 冷银滚边，字标下断开，右端一道打结针）；左页边一条缎带从接缝底下出来，一路缝到
    卡底：偏一侧一道平针，上下两头各一道小的打结针（离主人那一行的打结针不到 RIBBON["near"] 的那一头不画），主人那一行
    一道宽的打结针横着把它钉住。"""
    H, sw, gap = RS.head_h(cv), RS.HEAD["seam"], RS.HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    x_r = w - RS.METAL["w"] - 9.0
    for xa, xb in ((0, a - gap), (b + gap, x_r)):
        if xb > xa:
            cv.rect(xa, H, xb, H + sw, tok["accent"])
            cv.rect(xa, H + sw, xb, H + sw + RS.HEAD["piping"], RS.METAL["hi"])
    c = ribbon_colors(tok)
    x0, rw = RIBBON["x0"], RIBBON["w"]
    x1, xc = x0 + rw, x0 + rw / 2
    y0, y1 = H + sw + RS.HEAD["piping"], h - RS.METAL["w"]
    slot = _owner_slot(cv)
    P = 2 * (RIBBON["stitch"][0] + RIBBON["stitch"][1])
    pitch = P / 2
    ty = slot["rank_cy"] if slot else y0 + 20.0
    px = core.box_px(cv, (x0 - 1, y0, x1 + 1.5, y0 + 6))
    before = cv.img.crop(px)
    # 花样的相位：主人那一行的打结针正好落在两针之间
    _lay(cv, _ribbon_tile(cv.k, tuple(sorted(c.items()))), x0, y0, y1, ty - math.ceil((ty - y0) / pitch + 1) * pitch)
    # 上下两头各一道小的打结针；离主人那一行的打结针太近的那一头不画（两道挤在一起像杂痕）
    ends = [(cy, RIBBON["end"]) for cy in (y0 + 2.6, y1 - 3.0) if abs(cy - ty) >= RIBBON["near"]]
    for cy, size in ends + [(ty, RIBBON["tack"])]:
        L = core.layer(cv, (xc - size[0] / 2 - 1, cy - size[1] / 2 - 1, xc + size[0] / 2 + 1.5, cy + size[1] / 2 + 1.5))
        _bartack(L, xc, cy, c, size)
        L.commit()
    reg = cv.img.crop(px)                                                    # 字标的脚（连外发光）压在缎带头上
    core.mark_over(cv, reg, (px[0] / cv.k, px[1] / cv.k), before)
    cv.img.paste(reg, px[:2])
    L = core.layer(cv, (x_r - 6, H - 2, x_r + 6, H + 5))                      # 接缝右端也用一道打结针收住
    _bartack(L, x_r, H + sw / 2 + .2, c, RIBBON["end"])
    L.commit()
    core.redraw(cv)
    # 缎带和线的颜色面积小：动图的调色板里各留一格，不然整条被并成邻近的灰紫 / 米色（TEST3 B3）
    core.gif_keep(cv, c["body"], c["edge"], c["thread"], c["under"], c["tack"], tok["accent"])
    tw = RIBBON["tack"]
    cv.plat = {"strip": (x0, y0, x1, y1), "stitch": (xc, y0, y1), "tack": (xc - tw[0] / 2, ty - tw[1] / 2, xc + tw[0] / 2, ty + tw[1] / 2),
               "owner": slot["row"] if slot else None, "ends": tuple(cy for cy, _s in ends)}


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


def calm(c: tuple, sat: float) -> tuple:
    """把颜色的饱和度（HSL：(max − min) / (max + min)，暗色）压到 sat 以下，灰度（Pillow "L"）不变：往同灰度的灰里掺，
    掺到刚好过线。本来就不超过 → 原样。"""
    g = round(core.grey(c))
    for i in range(0, 51):
        m = _mix(c, (g, g, g), i / 50)
        hi, lo = max(m), min(m)
        if hi + lo == 0 or (hi - lo) / (hi + lo) <= sat:
            return m
    return (g, g, g)


def quilt_colors(tok: dict, lose: bool) -> dict:
    """绗缝带的几档明暗（靠明度读，不靠色相）：带身比卡底亮 50 级灰度以上、饱和度压到 QUILT["sat"]（第 5 轮胜场 .77，
    比页眉那块布艳得多；负场本来就是 .21，不动）；缝线的沟和卡底差不多深；钉 = 包边的颜色（比带身深一档的一颗扣，
    不用 ink——白钉在小图里是一串灯珠）；包边比带身深一档；明线压掉一半饱和度。没有暖黄。"""
    e, a = tok["enamel"], tok["accent"]
    st = QUILT["sat"]
    bind = calm(_mix(e, DEEP, .22), st["bind"])
    return {"mid": calm(_mix(e, a, .22), st["mid"]), "valley": _mix(DEEP, e, .3), "stud": bind, "bind": bind,
            "thread": calm(_mix(a, WHITE, .2), st["thread"])}


@functools.lru_cache(maxsize=8)
def _quilt_tile(k: float, cols: tuple):
    """绗缝带的一个周期（一格菱形高）：带身 + 菱格的缝线（压下去的细沟，两道 45° 的之字形）+ 交点的钉 + 右边的包边和
    明线。带身不再分受光 / 背光两片（那样每一行多两处抗锯齿的边，动图里贵一倍，1 : 1 看也碎）。"""
    c = dict(cols)
    w, P, bw = QUILT["w"], QUILT["cell"], QUILT["bind"]
    fw = w - bw                                                             # 绗缝的那一幅
    hw, hh = fw / 2, P / 2
    im, L = _tile(k, w, P, c["mid"])
    F = Layer(im, k, (0, 0, fw, P))                                         # 菱格裁在这一幅里
    m, d = F.new()
    for y in (-P, 0, P):                                                    # 缝线：两道之字形，在中线和两边交叉
        for p0, p1 in (((0, y), (hw, y + hh)), ((hw, y + hh), (fw, y)), ((0, y + P), (hw, y + hh)), ((fw, y + P), (hw, y + hh))):
            F.stroke(d, [p0, p1], QUILT["valley"], cap=False)
    F.paint(m, c["valley"])
    r = QUILT["stud"]
    for cy in (0, P):                                                       # 交点的钉（中线上的那一列）：压下去的一颗扣 + 它的窝
        for col, dx, dy, rr in ((c["valley"], .2, .3, r + .25), (c["stud"], 0, 0, r)):
            m, d = F.new()
            F.dot(d, hw + dx, cy + dy, rr)
            F.paint(m, col)
    F.commit()
    B = Layer(im, k, (fw, 0, w, P))                                         # 包边（比带身深一档）+ 一道明线
    B.fill(core.rect(fw, 0, w, P), c["bind"])
    on, off = QUILT["dash"]
    per = on + off
    wd = QUILT["thread"]
    m, d = B.new()
    for dx in QUILT["seam"]:
        x = w - dx
        for j in range(-1, int(P / per) + 1):
            y = off / 2 + j * per
            B.rect(d, x - wd / 2, y, x + wd / 2, y + on)
    B.paint(m, c["thread"])
    B.commit()
    return im


def _quilt_cap(cv, x0: float, x1: float, y: float, c: dict, up: bool) -> None:
    """带子上下两头的包边（一道横的，一道针脚）。"""
    bw = QUILT["bind"]
    ya, yb = (y, y + bw) if up else (y - bw, y)
    L = core.layer(cv, (x0, ya - .5, x1, yb + .5))
    L.fill(core.rect(x0, ya, x1, yb), c["bind"])
    on, off = QUILT["dash"]
    ym = (ya + yb) / 2 - (.2 if up else -.2)
    m, d = L.new()
    x = x0 + .9
    while x + on <= x1 - .6:
        L.rect(d, x, ym - 1 / 3, x + on, ym + 1 / 3)
        x += on + off
    L.paint(m, c["thread"])
    L.commit()


def _lamp_frame(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    H, gap = RS.head_h(cv), RS.HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    x0, sw = QUILT["x0"], QUILT["w"]
    x1 = x0 + sw
    y0, y1 = H + .5, h - RS.METAL["w"] - .5
    c = quilt_colors(tok, lose)
    cc = RS.cloth_colors("hf_lighthouse", lose)
    px = core.box_px(cv, (x0 - 1, y0 - 1, x1 + 1.5, y0 + 6))
    before = cv.img.crop(px)
    bw, P = QUILT["bind"], QUILT["cell"]
    _lay(cv, _quilt_tile(cv.k, tuple(sorted(c.items()))), x0, y0 + bw, y1 - bw, y0 + bw - P / 2)
    _quilt_cap(cv, x0, x1, y0, c, True)
    _quilt_cap(cv, x0, x1, y1, c, False)
    reg = cv.img.crop(px)                                                    # 字标的脚（连外发光）压在带子头上
    core.mark_over(cv, reg, (px[0] / cv.k, px[1] / cv.k), before)
    cv.img.paste(reg, px[:2])
    core.redraw(cv)
    on, off = QUILT["dash"]
    thread, shade = c["thread"], _mix(tok["accent"], DEEP, .5)
    for x_a, x_b in ((0, a - gap), (b + gap, w - RS.METAL["w"] - 2)):          # 页眉接缝：同一道压脚双线，字标下断开
        if x_b > x_a:
            cv.rect(x_a, H - .3, x_b, H + .2, _mix(cc["band"], DEEP, .5))
            for dy in (1.2, 3.0):
                cv.line(x_a, H + dy + .25, x_b, H + dy + .25, shade, .7, dash=(on, off))
                cv.line(x_a, H + dy, x_b, H + dy, thread, .7, dash=(on, off))
    core.gif_keep(cv, c["mid"], c["valley"], c["stud"], c["bind"], c["thread"])
    cv.plat = {"strip": (x0, y0, x1, y1)}


def _lane_taken(cv, r: dict) -> bool:
    return True


BASE = {"hf_red_thread": Base("hf_red_thread", "bond", (3.6, 3.6), _thread_punch, _thread_frame, lane=_lane_taken),
        "hf_lighthouse": Base("hf_lighthouse", "ward", (6.2, 0.0), _lamp_punch, _lamp_frame, lane=_lane_taken)}
