"""远古之怒（hf_dragon_robe，史诗 · 古铜）——一件龙袍的下摆和一方补子。

一套纹样语言贯穿整张卡：鳞 / 弧 / 海水。页眉下沿是一排鳞弧，分栏线顶上垂一枚如意头；主角行左端是一方镶边的补子（名次
在里面，脚下一小段海水、两个浪头），评分条是一排鳞；卡底是海水江崖的下摆——一条 45° 的立水，上面几组大小不等的卷头浪
（越靠近山石越密越大），右栏底下一座层叠的山石（古铜的受光面、石青的背光面），浪拍在山脚。
瞬间（约 2 秒）：一道涌浪从下摆左端起来、顺着下摆推向山石（水面鼓起一个包、水下一团浅色，骑在上面的浪头一组组
抬起来）→ 拍上山脚，山石两侧的浪立起来再落回去。"""
from __future__ import annotations

import math

from .. import charts
from .. import report_skin as RS
from . import art, core
from .core import DEEP, GOLD, WHITE, Layer

TID = "hf_dragon_robe"
_mix = RS._mix
GROUND = {"win": (.266, .042, 240.2), "lose": (.262, .028, 252.0)}
PANEL = {False: (2, 7, 12), True: (4, 6, 12)}
# 主角行的版式（几条基线由 core.hero_lines 按 21u 的名字排）：评分条 = 一排鳞（半高 2.7u）
GEO = {"three": core.hero_lines(14.0, True, 2.7, row_dy=5.5, dims_dy=6.0, dims_pad=3.0, gap=7.0),
       "two": core.hero_lines(14.0, False, 2.7, row_dy=5.5, dims_dy=6.0, dims_pad=3.0, gap=7.0)}
for _g in GEO.values():
    _g["row"] = _g["y_seam"] + _g.pop("row_dy")
BADGE = {"x0": core.FW + .9, "size": 29.0, "top": 3.0, "edge": 1.5, "num": 12.2, "water": 5.0,
         "curl": ((.5, 4.6, False), (19.9, 3.7, True))}     # 补子脚下的两个浪头：(左缘离内框左缘, 高, 朝左卷)
# 下摆：foot = 卡底多留的高；stand = 立水的高；low = 紧凑状态只留的一道；rock = 山石高出水面最多多少（wide = 横向放宽）；
# window = 涌浪的半宽，hump / deep = 涌浪把水面鼓起多高、水下那一团有多深。浪头不是等距排的一排：分几组，一组两三个大小不等的浪头叠在一起，越靠近山石越密、越大——
# GROUPS = (组心在山石中线左边多远, ((左缘相对组心, 高), …))，都朝山石卷；ROCK_CURLS = 拍在山脚的几个（左缘相对山石中线,
# 高, 朝左卷），按先后画（后画的压住先画的）。sea_lift / rock_lift = 动图里浪头最多抬高到几倍
HEM = {"foot": 16.0, "stand": 12.0, "low": 4.6, "rock": 50.0, "rock_min": 10.0, "wide": 1.24, "window": 64.0,
       "sea_lift": 1.45, "rock_lift": 2.3, "hump": 5.0, "deep": 6.0}
GROUPS = ((-410.0, ((-10.0, 5.6), (-3.5, 8.2))),
          (-272.0, ((-15.0, 5.0), (-9.0, 9.4), (3.0, 6.6))),
          (-186.0, ((-12.0, 7.2), (-3.0, 10.0), (9.5, 5.4))),
          (-108.0, ((-21.0, 7.4), (-12.0, 13.0), (5.0, 9.4))))
ROCK_CURLS = ((-66.0, 10.0, False), (-54.0, 18.0, False), (37.0, 9.0, True), (18.0, 15.0, True), (56.0, 5.5, True))
# 立水的一个周期（颜色, 宽几个导出像素）：石青的水占多半，中间一道古铜的水脊（暗 → 亮 → 暗）
STRIPE = (("k0", 4), ("k1", 10), ("k2", 3), ("k1", 8), ("k0", 5), ("c0", 3), ("c1", 6), ("c2", 5), ("c3", 3), ("c2", 3), ("c1", 4),
          ("c0", 3), ("k0", 3), ("k1", 7), ("k2", 2), ("k1", 3))
SCALLOP = {"r": 7.5, "drop": 4.4, "lobe": (9.0, 10.0)}
BAR = {"r": 2.7, "pitch": 3.5}


def hero(cv, r: dict, q: dict, three: bool, lang: str, compact: bool) -> dict:
    return core.hero_geo(cv, r, q, three, lang, compact, GEO)


COLD = {False: (74, 124, 144), True: (96, 116, 128)}     # 石青（下摆的水、山石的背光面、评分条的条身）


def bar_colors(tok: dict, lose: bool) -> dict:
    """评分条的颜色：条身 = 浅石青（称号色是金色那一族的，「本队最高」的金色维度条就在旁边——条身要明明白白不是金色：
    色相离金色 130° 以上，ΔE ≈ 0.2），最右一片鳞（评分位置）才是称号色。"""
    return {"body": _mix(COLD[lose], WHITE, .3), "end": tok["accent"]}


def _pal(tok: dict, lose: bool, base: tuple) -> dict:
    cold = COLD[lose]
    return {"c0": _mix(DEEP, tok["enamel"], .5), "c1": tok["enamel"], "c2": _mix(tok["enamel"], tok["accent"], .5),
            "c3": tok["accent"], "c4": tok["ink"], "k0": _mix(cold, DEEP, .52), "k1": cold, "k2": _mix(cold, WHITE, .45)}


def _scallops(x0: float, x1: float, y: float, r: float, drop: float, d: float = 0.0) -> list:
    """一排朝下的鳞弧（x0–x1 之间排满整数个）：返回每一片的多边形。"""
    n = max(1, round((x1 - x0) / (2 * r)))
    rr = (x1 - x0) / (2 * n)
    out = []
    for i in range(n):
        cx = x0 + rr * (2 * i + 1)
        out.append([(cx + (rr - d) * math.cos(math.radians(a)), y + (drop - d) * math.sin(math.radians(a))) for a in range(0, 181, 12)])
    return out


def under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    """主角行的面：一块深色的缎地，上沿一道古铜线，下沿是一排垂下来的鳞弧（外廓不是直线）。"""
    y, full = slot["y"], slot["full"]
    x0, x1 = core.FW + 4 / 3, core.PANEL_X[1]
    yt, yb = y + 1.5, y + full + .5
    deep = PANEL[lose]
    mt = core.metal(TID, lose)
    box = (x0 - 2, yt - 2, x1 + 4, yb + 9)
    L = core.layer(cv, box, ss=1, surface=True)
    body = core.rect(x0, yt, x1, yb)
    sc_out = _scallops(x0, x1, yb, 6.0, 4.4)
    sc_in = _scallops(x0, x1, yb, 6.0, 4.4, 2 / 3)
    core.panel_shadow(L, sc_out + [body], (x1 - 1, yb - 1), .5, .8, (.4, .25, .12))
    L.fill(body, mt["mid"])
    L.fills(sc_out, mt["low"])
    L.fill(core.rect(x0 + 2 / 3, yt + 2 / 3, x1 - 2 / 3, yb + .5), deep)
    L.fills(sc_in, deep)
    L.fill(core.rect(x0 + 2 / 3, yt + 2 / 3, x1 - 2 / 3, yt + 1.0), _mix(deep, tok["accent"], .5))
    L.commit()
    core.gif_keep(cv, deep)
    return {"face": deep, "box": box, "edge": yb, "foot": yb + 4.4}


def _scale_bar(L: Layer, a: float, xe: float, sy: float, tok: dict, lose: bool, r: float = BAR["r"], pitch: float = BAR["pitch"],
               lit: float = 0.0) -> None:
    """评分条 = 一排鳞（鳞尖朝右，左边的压着右边的）；最右一片的鳞尖 = 评分位置，那一片是称号色。条身用浅色（称号色离
    「本队最高」的金色太近，见 bar_colors）。评分太低排不下两片 → 一小截实心条。"""
    col = bar_colors(tok, lose)
    rim = _mix(tok["enamel"], DEEP, .25)
    if xe - a < pitch * 2:
        if xe > a:
            L.fill(core.rect(a, sy - 1, xe, sy + 1), col["body"])
        return
    n = max(1, int((xe - r - (a + r * .8)) / pitch) + 1)
    x_last = xe - r
    xs = [x_last - i * pitch for i in range(n) if x_last - i * pitch - r * .8 >= a - .01]
    S = core.Seq(L, rim)
    x0 = xs[-1] - r * .78
    if x0 > a + .3:                                        # 最左边补一截，条从数据起点开始
        S.poly(core.rect(a, sy - r * .62, x0 + .6, sy + r * .62), col["body"])
    for j, x in enumerate(xs):                             # 从右往左画：左边的鳞尖压在右边的鳞根上
        body = col["end"] if j == 0 else _mix(col["body"], WHITE, .4 * lit)
        S.poly(art.scale_pts(x, sy, r, -math.pi / 2), rim)
        S.poly(art.scale_pts(x - .35, sy, r * .78, -math.pi / 2), body)
    S.commit()


def over(cv, slot: dict, tok: dict, lose: bool) -> None:
    a, xe, b, sy = slot["bar"]
    face = tuple(cv.face)
    cv.line(a, sy, b, sy, _mix(face, WHITE, .16), 1)
    L = core.layer(cv, (a - 1, sy - 4, b + 2, sy + 4))
    _scale_bar(L, a, xe, sy, tok, lose)
    L.commit()
    col = bar_colors(tok, lose)
    core.gif_keep(cv, col["body"], col["end"])


def header(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """页眉下沿：一排朝下的鳞弧（页眉布的下摆是扇贝边，不是一条直线），鳞弧上压一道称号色的滚边；分栏线顶上垂一枚
    如意头（落进数据区 10u，D1）。鳞弧从字标脚下经过：画完把字标重新盖回去。"""
    cc = RS.cloth_colors(TID, lose)
    x0, x1 = core.FW, w - core.FW
    r, drop = SCALLOP["r"], SCALLOP["drop"]
    box = (0, core.H0 - 2, w, core.H0 + SCALLOP["lobe"][1] + 3)
    px = core.box_px(cv, box)
    before = cv.img.crop(px)
    L = core.layer(cv, box)
    sc = _scallops(x0, x1, core.H0 - 1.4, r, drop)
    L.fills([[(x + .4, y + 1.0) for x, y in s] for s in sc], DEEP, .32)
    L.fills(sc, tok["accent"])
    L.fills(_scallops(x0, x1, core.H0 - 1.4, r, drop, .9), cc["band"])
    L.fills([[(x, y - 1.5) for x, y in s] for s in _scallops(x0, x1, core.H0 - 1.4, r, drop, 2.3)], cc["hi"], .55)
    L.fill(core.rect(x0, core.H0 - 2.4, x1, core.H0 - 1.7), _mix(cc["band"], DEEP, .35), .7)
    hw, hd = SCALLOP["lobe"]
    lx = core.DIV_X
    lobe = art.place(art.outline(art.LOBE), lx, core.H0 - .4, hw, hd)
    L.fills([[(x + .5, y + 1.1) for x, y in p] for p in lobe], DEEP, .4)
    L.fills(lobe, tok["accent"])
    L.fills(art.place(art.outline(art.LOBE), lx, core.H0 - .4, hw - 1.0, hd - 1.0), cc["band"])
    m, d = L.new()
    L.dot(d, lx, core.H0 + hd * .44, 1.7)
    L.paint(m, tok["ink"])
    L.commit()
    reg = cv.img.crop(px)
    core.mark_over(cv, reg, (box[0], px[1] / cv.k), before)
    cv.img.paste(reg, px[:2])
    core.gif_keep(cv, tok["accent"])


def _stripes(L: Layer, x0: float, x1: float, y0: float, y1: float, pal: dict) -> None:
    """立水：45° 的斜条纹铺满 (x0–x1, y0–y1)（裁在图层里）。条纹钉在卡的绝对坐标上（x + y = 常数的线），宽度都是导出像素的
    整数倍：每一行像素都是上一行平移 1 px 的同一串颜色——缩小以后不出摩尔纹，动图里也几乎不多花字节；补子脚下那一小段
    和卡底的下摆是同一匹布上的两处。"""
    per = sum(n for _c, n in STRIPE)
    lo, hi = math.floor((x0 + y0) * 3) - 1, math.ceil((x1 + y1) * 3) + 1
    c = lo - lo % per
    masks = {}
    while c < hi:
        for name, n in STRIPE:
            if c + n > lo and c < hi:
                if name not in masks:
                    masks[name] = L.new()
                a, b = c / 3, (c + n) / 3
                L.poly(masks[name][1], [(a - y1, y1), (b - y1, y1), (b - y0, y0), (a - y0, y0)])
            c += n
    for name, (m, _d) in masks.items():
        L.paint(m, pal[name], 1.0, False)


def _hem_geo(cv, w: float, h: float) -> dict:
    """下摆的几何：立水的范围、山石、每一组浪头（摆在哪、多大、动图里最多能抬多高——都按那一栏底下实际空出来的高度定：
    浪头落定时离上面的字 ≥ 1.5u，抬到最高时也不碰字）。"""
    foot = getattr(cv, "foot", 0)
    yb = h - core.FW
    g = {"x0": core.FW, "x1": w - core.FW, "yb": yb, "low": not foot, "rock": None, "groups": [], "reach": 0.0}
    g["ys"] = ys = yb - (HEM["low"] if g["low"] else HEM["stand"])
    if g["low"]:
        return g
    col = getattr(cv, "col_ink", None) or {}
    free = {True: ys - col.get("left", yb - 30), False: ys - col.get("right", yb - 30)}
    g["room"] = max(0.0, min(free.values()) - 1.0)
    cx = (core.DIV_X + g["x1"]) / 2 + 42
    rise = min(HEM["rock"], free[False] - 3.0)
    f = max(.5, min(1.0, rise / HEM["rock"]))
    if rise >= HEM["rock_min"]:
        g["rock"] = (cx, rise)
    if rise < HEM["rock"] * .6:
        core.state(cv, "rock_small", h=round(max(0.0, rise), 1))

    def group(curls: list, lift: float, rock: bool) -> None:
        out = []
        for x, hh, flip in curls:
            room = free[x + hh * .75 < core.DIV_X]
            hh = min(hh, (room - 1.5) / .9)
            if hh < 2.4 or x < g["x0"] + 1 or x + hh * 1.5 > g["x1"] - 1:
                continue
            out.append({"x": x, "h": hh, "flip": flip, "max": max(1.0, min(lift, (room - .8) / (.9 * hh)))})
        if out:
            reach = max(c["h"] * c["max"] for c in out)
            g["groups"].append({"x0": min(c["x"] for c in out) - 2.0, "x1": max(c["x"] + c["h"] * 1.5 for c in out) + 2.0,
                                "reach": reach, "curls": out, "rock": rock})
            g["reach"] = max(g["reach"], reach)
    for off, curls in GROUPS:
        group([(cx + off + dx, hh, False) for dx, hh in curls], HEM["sea_lift"], False)
    group([(cx + dx * f, hh * (f if g["rock"] else .6), flip) for dx, hh, flip in ROCK_CURLS], HEM["rock_lift"], True)
    return g


def _rock_cols(pal: dict) -> dict:
    """山石只用卡上已有的两族颜色：受光面古铜、背光面石青；越往后的一层越暗（退到后面去）。棱上一道亮线，不整圈描边。"""
    return {"back": (pal["c1"], _mix(pal["k0"], pal["k1"], .45), pal["c0"]), "mid": (pal["c2"], pal["k1"], pal["c0"]),
            "fore": (_mix(pal["c2"], pal["c3"], .45), pal["k1"], pal["c1"]), "edge": pal["c3"]}


def _hem(cv, img, origin: tuple, g: dict, pal: dict) -> None:
    """下摆里不动的部分：山石（脚没在水里）+ 立水 + 水面那道线。"""
    x0, x1, ys, yb = g["x0"], g["x1"], g["ys"], g["yb"]
    if g["rock"]:
        cx, rise = g["rock"]
        half = rise * 1.25 * HEM["wide"] / 2
        Lr = Layer(img, cv.k, (cx - half - 2, ys - rise - 2, cx + half + 2, ys + 1.5), origin)
        art.rock(Lr, cx, ys + 1.0, rise + 1.0, _rock_cols(pal), keep=False, wide=HEM["wide"])
        Lr.commit()
    L = Layer(img, cv.k, (x0, ys - .6, x1, yb), origin, ss=1)
    _stripes(L, x0, x1, ys, yb, pal)
    L.fill(core.rect(x0, ys - 1 / 3, x1, ys + 1 / 3), pal["k2"], 1.0, False)
    L.commit()


def _swell_at(sw: tuple, x: float) -> float:
    """涌浪的外形（0–1）：sw = (中心, 朝前的半宽, 背后的半宽, …)——朝山石的一面陡、背后拖得长。"""
    d = (x - sw[0]) / sw[1] if x > sw[0] else (sw[0] - x) / sw[2]
    return math.cos(math.pi / 2 * min(1.0, d)) ** 2


def _waves(cv, img, origin: tuple, g: dict, pal: dict, lift=None, only: tuple | None = None, swells: tuple = (),
           span: tuple | None = None) -> None:
    """浪头（静态图和动图每一帧共用，画在「有立水、还没有浪头」的底上）。lift(组, 浪头) → 0–1：这个浪头抬起多少
    （None = 落定）；only = 只画这几组。swells = 动图里的涌浪，每个 = (中心 x, 朝前的半宽, 背后的半宽, 水面鼓起多高,
    水下有多深)：一团浅色的水——水面真的鼓起一个包、水下是一片透镜形（三档平涂，由外到内一档档变浅，没有硬边的亮块），
    浪头骑在包上；span = 画在哪一段 x。"""
    ys, yb = g["ys"], g["yb"]
    cols = {"body": pal["k1"], "rim": pal["c4"], "rib": pal["k2"]}

    def hump(x):
        return sum(sw[3] * _swell_at(sw, x) for sw in swells)
    for sw in swells:
        cx_, wf, wb, up, down = sw
        if up + down < .3 or not span:
            continue
        xa, xb = max(span[0], cx_ - wb), min(span[1], cx_ + wf)
        if xb - xa < 2:
            continue
        L = Layer(img, cv.k, (xa, ys - up - 1.5, xb, min(yb - .4, ys + down + 1)), origin)
        for f, col in ((1.0, pal["k1"]), (.72, _mix(pal["k1"], pal["k2"], .5)), (.42, pal["k2"])):
            n = max(8, int((xb - xa) / 2.5))
            xs = [xa + (xb - xa) * i / n for i in range(n + 1)]

            def at(x, f=f):                                # 往中心收 f 倍的同一个形
                return f * _swell_at((cx_, wf * f, wb * f, 0, 0), x)
            top = [(x, ys - up * at(x)) for x in xs]
            bot = [(x, min(yb - .6, ys + down * at(x))) for x in reversed(xs)]
            if f == 1.0 and up > .15:
                L.fill([(x, y - .45) for x, y in top] + [(xs[-1], ys), (xs[0], ys)], pal["c4"], 1.0, False)     # 浪背上的一道白沫
            L.fill(top + bot, col, 1.0, False)
        L.commit()
    for i, grp in enumerate(g["groups"]):
        if only is not None and i not in only:
            continue
        L = Layer(img, cv.k, (grp["x0"], ys - grp["reach"] - 1.5, grp["x1"], ys + .6), origin)
        for c in grp["curls"]:
            a = lift(grp, c) if lift else 0.0
            dy = hump(c["x"] + c["h"] * .75)
            rise = min(1 + (c["max"] - 1) * a, c["max"] - dy / (.9 * c["h"]))       # 骑在鼓包上的浪头：连鼓包一起不超过留给它的高度
            art.curl(L, c["x"], ys + .3 - dy * .85, c["h"], cols, flip=c["flip"], rise=max(.6, rise), keep=False)
        if not swells:
            L.fill(core.rect(grp["x0"], ys - 1 / 3, grp["x1"], ys + 1 / 3), pal["k2"], 1.0, False)      # 浪根压在水面线后面
        L.commit()


def _badge(cv, img, origin: tuple, slot: dict, tok: dict, lose: bool, pal: dict) -> None:
    """补子：一方镶古铜边的缎地，金色的名次，脚下一小段海水——立水（和下摆同一组条纹）上卷起两个浪头，一大一小，朝着
    名次卷。贯穿线从这里起头：补子里的海水 → 卡底的下摆 → 山石。"""
    x0, y0 = BADGE["x0"], slot["y"] + BADGE["top"]
    s, e = BADGE["size"], BADGE["edge"]
    x1, y1 = x0 + s, y0 + s
    mt = core.metal(TID, lose)
    field = _mix(DEEP, tok["enamel"], .5)
    L = Layer(img, cv.k, (x0 - 1, y0 - 1, x1 + 3, y1 + 4), origin)
    sq = core.rect(x0, y0, x1, y1)
    core.soft_shadow(L, sq, .5, .8)
    L.fill(sq, mt["hi"])
    L.fill([(x1, y0), (x1, y1), (x0, y1)], mt["low"])
    L.fill(core.rect(x0 + e, y0 + e, x1 - e, y1 - e), field)
    hair = _mix(field, tok["accent"], .62)
    for bx in (core.rect(x0 + e + 1.3, y0 + e + 1.3, x1 - e - 1.3, y0 + e + 1.3 + 1 / 3),
               core.rect(x0 + e + 1.3, y0 + e + 1.3, x0 + e + 1.3 + 1 / 3, y1 - e - 1.3),
               core.rect(x1 - e - 1.3 - 1 / 3, y0 + e + 1.3, x1 - e - 1.3, y1 - e - 1.3)):
        L.fill(bx, hair)
    L.commit()
    wy = y1 - e - BADGE["water"]
    Lw = Layer(img, cv.k, (x0 + e, wy, x1 - e, y1 - e), origin, ss=1)
    _stripes(Lw, x0, x1, wy, y1 - e, pal)
    Lw.commit()
    cols = {"body": pal["k1"], "rim": pal["c4"], "rib": pal["k2"]}
    Lc = Layer(img, cv.k, (x0 + e, wy - 8, x1 - e, wy + .5), origin)
    for dx, hh, flip in BADGE["curl"]:
        art.curl(Lc, x0 + e + dx, wy + .3, hh, cols, flip=flip, keep=False)
    Lc.fill(core.rect(x0, wy - 1 / 3, x1, wy + 1 / 3), pal["k2"], 1.0, False)
    Lc.commit()
    core.text_on(img, cv, origin, (x0 + x1) / 2 - .3, y0 + BADGE["num"], str(slot["row"]["rank"]), 21, GOLD)


# 主瞬间的进度怎么分：涌浪走完下摆用 swell 这一段；浪头到山脚（涌浪走到 78 %）时开始拍岸（hit），山石另一侧晚一点（late）
MOMENT = {"swell": (0.0, .66), "hit": .515, "late": .58}


def _crash(t: float) -> float:
    """拍上山石的那一下：起得快（前 35%）、落得慢，两头速度为 0。"""
    if t <= 0 or t >= 1:
        return 0.0
    return math.sin(math.pi / 2 * t / .35) ** 2 if t < .35 else math.cos(math.pi / 2 * (t - .35) / .65) ** 2


def _right_floor(cv, w: float, h: float) -> None:
    """右栏是「各维本队最高」名单（大乱斗，charts 标了 right_est）时，它的墨迹底按画布上实际画了的像素再量一遍，比 charts
    给的低就用量到的（cv.col_ink["right"]）。charts 给的是最后一行的中线 + 半个字号（_best_list），名字带降部（g / j / p / q / y）
    时字比它低 1–2u，浪头按它让位会贴到字上（HARDENING F5）。只往低里改：没有降部的卡浪头的大小和原来一样；右栏是雷达的卡
    （峡谷）charts 给的就是雷达的底，不量。"""
    from PIL import Image, ImageChops
    col = getattr(cv, "col_ink", None)
    if not col or col.get("right") is None or not col.get("right_est"):
        return
    k = cv.k
    px = core.box_px(cv, (core.DIV_X + 2, col["right"] - 14, w - core.FW - 2, h - core.FW - HEM["stand"] - 1))
    if px[2] <= px[0] or px[3] <= px[1]:
        return
    got = ImageChops.difference(cv.img.crop(px).convert("RGB"), Image.new("RGB", (px[2] - px[0], px[3] - px[1]), tuple(cv.ground["base"])))
    bb = got.convert("L").point(lambda v: 255 if v > 2 else 0).getbbox()
    if bb and (px[1] + bb[3]) / k > col["right"]:
        cv.col_ink = dict(col, right=(px[1] + bb[3]) / k)


def build(cv, w: float, h: float, tok: dict, lose: bool):
    slot = getattr(cv, "hero_slot", None)
    pal = _pal(tok, lose, cv.ground["base"])
    _right_floor(cv, w, h)
    g = _hem_geo(cv, w, h)
    if g["low"]:
        core.state(cv, "hem_low")
    if slot is None:
        core.state(cv, "no_hero")
    # 先后：补子 → 山石 → 立水 → 浪头。动图里下摆的每一段从「还没有浪头」的底上重画；补子不动（见 patches）
    st_sea = None
    if slot is not None:
        _badge(cv, cv.img, (0, 0), slot, tok, lose, pal)
    _hem(cv, cv.img, (0, 0), g, pal)
    if g["groups"]:
        st_sea = core.Stage(cv, (g["x0"], g["ys"] - g["reach"] - 2, g["x1"], g["yb"]), h)      # 有山石和立水、还没有浪头的底
        _waves(cv, cv.img, (0, 0), g, pal)
    core.redraw(cv)
    core.gif_keep(cv, *(pal[n] for n in ("c0", "c1", "c2", "c3", "c4", "k0", "k1", "k2")), GOLD)
    if not g["low"]:
        core.gif_flat(cv, (g["x0"], g["ys"], g["x1"], g["yb"]), pal["k1"])
    win = HEM["window"]
    cx = g["rock"][0] if g["rock"] else (core.DIV_X + g["x1"]) / 2 + 42
    xa, xb = g["x0"] - win, cx - 30.0
    rock_grp = next((grp for grp in g["groups"] if grp["rock"]), None)

    def sea(out: list, scale: int, lift, sx: float | None, amt: float, hit: float) -> None:
        """一帧里下摆改到的几段：涌浪所在的一段（水面鼓起、水下一团浅色、骑在上面的浪头抬起）+ 山石那一组（拍上去的浪）。挨着的并成一段；每一段从「没有浪头」的底上整段重画（涌浪 → 浪头）。"""
        swells, spans = [], []
        if sx is not None and amt > .004:
            swells.append((sx, win * .55, win * 1.3, min(HEM["hump"], g["room"] * .45) * amt, HEM["deep"] * amt))
            spans.append([max(g["x0"], sx - win * 1.3 - 2), min(g["x1"], sx + win * .55 + 2)])
        if rock_grp is not None and hit > .004:
            spans.append([rock_grp["x0"], rock_grp["x1"]])
        for sp in spans:                                   # 把搭到的浪头组整组带上
            for grp in g["groups"]:
                if grp["x1"] > sp[0] and grp["x0"] < sp[1]:
                    sp[0], sp[1] = min(sp[0], grp["x0"]), max(sp[1], grp["x1"])
        spans.sort()
        merged = []
        for sp in spans:
            if merged and sp[0] <= merged[-1][1] + 4:
                merged[-1][1] = max(merged[-1][1], sp[1])
            else:
                merged.append(sp)
        for sa, sb in merged:
            c = st_sea.cut((sa, g["ys"] - g["reach"] - 2, min(sb, g["x1"]), g["yb"]))
            if c is None:
                continue
            xa_, xb_ = c.g[0], c.g[2]
            idx = tuple(i for i, grp in enumerate(g["groups"]) if grp["x1"] > xa_ and grp["x0"] < xb_)
            _waves(cv, c.im, c.origin(), g, pal, lift=lift, only=idx, swells=tuple(swells), span=(max(xa_, g["x0"]), min(xb_, g["x1"])))
            out.append(c.export(scale))

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        if kind == "m":
            # 一道涌浪从下摆左端起来、顺着下摆推向山石 → 拍上山脚、落回去。第四轮开头还有 0.4 秒「补子里的浪先起一下」：
            # 补子在 291 px 宽的缩略图里只有 10 px 见方，里面的浪头抬三成不到 1 px，量出来是峰值的 2 %——看不见，第五轮去掉；
            # 省下的时间给了涌浪（走得慢一点：每帧走的距离更短，帧最疏的那一档也还连得上）和拍岸落回去的那一段
            t = core.span(p, *MOMENT["swell"])
            sx = xa + (xb - xa) * t if 0 < t < 1 else None
            amt = core.ease(min(1.0, t / .12, (1 - t) / .1)) if sx is not None else 0.0    # 涌浪缓缓起、缓缓并进拍岸的那一下
            hit, late = _crash(core.span(p, MOMENT["hit"], 1.0)), _crash(core.span(p, MOMENT["late"], 1.0))

            def lift(grp, c):
                xc = c["x"] + c["h"] * .75
                a = amt * _swell_at((sx, win * .55, win * 1.3), xc) if sx is not None else 0.0
                if grp["rock"]:
                    return max(a * .4, hit if xc < cx else late * .85)
                return a
        else:                                              # 呼应：山脚的浪再拍一下（小一号）
            sx, amt, hit = None, 0.0, .45 * core.swell(p)

            def lift(grp, c):
                return hit if grp["rock"] else 0.0
        if st_sea is not None:
            sea(out, scale, lift, sx, amt, hit)
        return out
    return patches


def foot(cv) -> float:
    return HEM["foot"]


# ---------------------------------------------------------------- 不是第一名时自己那一行（D6）
def row_under(cv, slot: dict, tok: dict, lose: bool, mode: str) -> None:
    core.name_chip(cv, slot, tok, "scallop")


# 行装饰（变体 A）：评分条 = 一排鳞（A_BAR = 半高, 间距, 比评分条中线低多少——鳞的上沿离带降部的短评 ≥ 1u），完整版在
# 评分条起头压一片古铜的大鳞（HEAD：r = 半宽，dx = 它的中心在评分条起点左边多远，len = 小动效的亮带走多长）。
# 第 3–5 轮完整版在左页边放一方 11u 的小补子：盲测里 6 人几乎都说它挤在卡的左缘、认不出是什么、像被裁掉——6b 去掉，
# 页边空着（同上一轮灵魂羁绊的做法）。
A_BAR = (2.1, 2.8, .8)
HEAD = {"r": 3.3, "dx": 2.6, "len": 16.0}


def _head(L: Layer, a: float, sy: float, tok: dict, lose: bool) -> None:
    """评分条起头的一片大鳞（鳞尖朝右，压在第一片小鳞上）：古铜的边、称号色的鳞面。"""
    mt = core.metal(TID, lose)
    x = a - HEAD["dx"]
    L.fill(art.scale_pts(x + .5, sy + .4, HEAD["r"] + .5, -math.pi / 2), DEEP, .35)
    L.fill(art.scale_pts(x, sy, HEAD["r"], -math.pi / 2), mt["mid"])
    L.fill(art.scale_pts(x - .45, sy, HEAD["r"] * .74, -math.pi / 2), tok["accent"])
    L.fill(art.scale_pts(x - .9, sy, HEAD["r"] * .4, -math.pi / 2), _mix(tok["accent"], tok["enamel"], .55))


def row_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行装饰：评分条换成一排鳞；完整版 / 页边被占着的版在评分条起头压一片大鳞。返回行内小动效（一道亮带从大鳞走过
    起头的几片鳞；只有页边空着的完整版有，和第 3–5 轮页边小补子的条件相同）。"""
    a, xe, b, sy = slot["bar"]
    core.clear_bar(cv, slot)
    r, pitch, dy = A_BAR
    head = mode != "quiet" and xe - a > HEAD["len"] + 8    # 评分很低：条太短，起头的大鳞和评分位置那一片挤在一起，不画
    box = (a - HEAD["dx"] - HEAD["r"] - 1.5, sy + dy - HEAD["r"] - 1, a + HEAD["len"] + 1, sy + dy + HEAD["r"] + 1.5)
    stage = core.row_stage(cv, box) if head and mode == "full" else None

    def draw(L, lit_p=None):
        _scale_bar(L, a, xe, sy + dy, tok, lose, r=r, pitch=pitch)   # 鳞的上沿离带降部的短评 ≥ 1u
        if head:
            _head(L, a, sy + dy, tok, lose)
            if lit_p is not None:
                core.glint(L, box[0] + 1, a + HEAD["len"], sy + dy - HEAD["r"], sy + dy + HEAD["r"], lit_p)
    L = core.layer(cv, (min(a - 1, box[0]), sy - 3.5, b + 2, sy + 5))
    draw(L)
    L.commit()
    col = bar_colors(tok, lose)
    core.gif_keep(cv, col["body"], col["end"])
    core.redraw(cv)
    if stage is None:
        return None

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        Lc = c.layer()
        draw(Lc, p)
        Lc.commit()
        return [c.export(scale)]
    return fx


# ---------------------------------------------------------------- 行模块（变体 B）
# 三个称号同一种构成（6b）：一枚名次牌（名次数字坐在里面）+ 名字底下的底托（和行装饰同一枚，不超过名字那一截）+ 本族的
# 评分条。第 5–6 轮这里是一整条深色缎地（上沿一道线、下沿一排鳞弧）——盲测约 1–2 / 6：所有人点名的是「横贯整行的深色
# 垫板」和「镶铜框的名次牌」，还有人说铜框的纹理让数字不好认。现在没有缎地：
#   名次牌 = 一方小补子：一道匀的古铜细边（原来是受光 / 背光两色斜分的 1u 宽框，小图里读成花纹）、平涂的深色地、名次在
#           里面；地上唯一的底纹是脚下一截立水，离数字的墨迹 ≥ 1.67u（field：补子的地往深色里压多少——名次数字在上面的
#           对比不低于默认行的名次数字对卡底的对比，测试里钉住）；
#   评分条 = 一排鳞（比行装饰低一点），槽是一道细线。
# badge = 补子的 (左缘, 宽, 上沿相对行顶, 高)；edge = 古铜边的宽；num = 名次的中线（相对补子上沿）；water = 立水的高，
# rise = 行内小动效里水面最多涨多少；bar = 鳞的 (半高, 间距, 比评分条中线低多少)
OWN = {"badge": (15.8, 17.0, 3.6, 27.0), "edge": .8, "field": .2, "num": 11.2, "water": 3.6, "rise": 1.6, "bar": (2.0, 2.8, 1.5)}


def own_field(tok: dict) -> tuple:
    """行模块里小补子的地（平涂）。"""
    return _mix(DEEP, tok["enamel"], OWN["field"])


def own_geo(cv, r: dict, q: dict) -> dict:
    q.update(bar=False, rank=False)
    return q


def _badge_box(slot: dict) -> tuple:
    x0, wd, top, ht = OWN["badge"]
    y0 = slot["y"] + top
    return x0, y0, x0 + wd, min(y0 + ht, slot["y"] + slot["q"]["y2"] + 5.5)


def own_under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    """字底下只有名字的底托（同行装饰）。没有整条的面：这一行的字仍按卡的底色预混。补子连名次在 own_deco 里画（它要进
    行内小动效）。"""
    face = tuple(cv.face)
    chip = core.name_chip(cv, slot, tok, "scallop")
    return {"face": face, "dims_face": face, "box": (chip[0] - 1, chip[1] - 1, chip[2] + 1, chip[3] + 1), "band": _badge_box(slot)}


def _own_badge(cv, img, origin: tuple, slot: dict, tok: dict, lose: bool, pal: dict, ink: tuple, rise: float = 0.0) -> None:
    """小补子：一道古铜细边的一方深色地，名次在里面，脚下一截立水（和下摆同一组条纹）。rise = 水面涨起来多少（u）。"""
    x0, y0, x1, y1 = _badge_box(slot)
    e = OWN["edge"]
    mt = core.metal(TID, lose)
    L = Layer(img, cv.k, (x0 - 1, y0 - 1, x1 + 2, y1 + 3), origin)
    sq = core.rect(x0, y0, x1, y1)
    core.soft_shadow(L, sq, .4, .6)
    L.fill(sq, mt["mid"])
    L.fill(core.rect(x0 + e, y0 + e, x1 - e, y1 - e), own_field(tok))
    L.commit()
    wy = y1 - e - OWN["water"] - rise
    Lw = Layer(img, cv.k, (x0 + e, wy, x1 - e, y1 - e), origin, ss=1)
    _stripes(Lw, x0, x1, wy, y1 - e, pal)
    Lw.commit()
    Lc = Layer(img, cv.k, (x0 + e, wy - 1, x1 - e, wy + 1), origin)
    Lc.fill(core.rect(x0 + e, wy - 1 / 3, x1 - e, wy + 1 / 3), pal["k2"], 1.0, False)
    Lc.commit()
    core.text_on(img, cv, origin, (x0 + x1) / 2, y0 + OWN["num"], str(slot["row"]["rank"]), charts.S["wide"]["md"], ink)


def own_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行模块里字画完以后的部分：槽 + 一排鳞的评分条 + 左端的小补子和名次。返回行内小动效（补子里的水涨一下）。"""
    a, xe, b, sy = slot["bar"]
    face = tuple(cv.face)
    r, pitch, dy = OWN["bar"]
    cv.line(a, sy + dy, b, sy + dy, _mix(face, WHITE, .16), 1)
    L = core.layer(cv, (a - 1, sy - 3.5, b + 2, sy + 4))
    _scale_bar(L, a, xe, sy + dy, tok, lose, r=r, pitch=pitch)
    L.commit()
    col = bar_colors(tok, lose)
    core.gif_keep(cv, col["body"], col["end"])
    core.redraw(cv)
    pal = _pal(tok, lose, face)
    ink = tuple(cv.c("text2"))[:3]                         # 名次数字的颜色和别的行一样（补子是给它垫的底）
    x0, y0, x1, y1 = _badge_box(slot)
    stage = core.row_stage(cv, (x0 - 1, y0 - 1, x1 + 2, y1 + 3))
    _own_badge(cv, cv.img, (0, 0), slot, tok, lose, pal, ink)
    core.redraw(cv)
    core.gif_keep(cv, own_field(tok))

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        _own_badge(cv, c.im, c.origin(), slot, tok, lose, pal, ink, OWN["rise"] * core.bump(p, 0, 1))
        return [c.export(scale)]
    return fx


TITLE = core.Title(tid=TID, ground=GROUND, hero=hero, under=under, over=over, header=header, build=build, row_under=row_under,
                   row_deco=row_deco, motif=art.scales, plaque="scallop", foot=foot, cap_ends=("l", "r"),
                   own=core.Own(geo=own_geo, under=own_under, deco=own_deco),
                   states=("full", "name_sm", "compact", "plaque_small", "hem_low", "rock_small", "no_hero"))
