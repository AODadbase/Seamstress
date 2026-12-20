"""远古之怒（hf_dragon_robe，史诗 · 古铜）——一件龙袍的下摆和一方补子。

一套纹样语言贯穿整张卡：鳞 / 弧。页眉下沿是一排鳞弧，分栏线顶上垂一枚如意头；主角行左端是一方镶边的补子（名次在里面，
脚下是海水和山石），评分条是一排鳞；卡底是海水江崖的下摆——斜的立水条纹占大半，上面一排卷头浪，一处山石——立水沿左边
一路涌上去，到补子脚下卷起一个浪头。
瞬间：一道涌浪从右往左推过下摆（浪头真的抬起来），到左边顺着页边往上涌，补子上亮一下。"""
from __future__ import annotations

import math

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
BADGE = {"x0": core.FW + .9, "size": 29.0, "top": 3.0, "edge": 1.5, "num": 12.2, "water": 5.6}
# 下摆：foot = 卡底多留的高；band = 下摆的高（其中立水 stand）；curl = 卷头浪的高（高出下摆上沿 over）；slope = 立水的斜度
HEM = {"foot": 16.0, "band": 20.0, "stand": 12.0, "curl": (8.0, 5.6), "pitch": 19.0, "slope": 66.0, "low": 4.6, "rock": 52.0,
       "big": 15.0, "window": 34.0, "arm": (7.0, 12.6, 26.0)}
SCALLOP = {"r": 7.5, "drop": 4.4, "lobe": (9.0, 10.0)}
BAR = {"r": 2.7, "pitch": 3.5}


def hero(cv, r: dict, q: dict, three: bool, lang: str, compact: bool) -> dict:
    return core.hero_geo(cv, r, q, three, lang, compact, GEO)


def _pal(tok: dict, lose: bool, base: tuple) -> dict:
    cold = (74, 124, 144) if not lose else (96, 116, 128)
    return {"c0": _mix(DEEP, tok["enamel"], .5), "c1": tok["enamel"], "c2": _mix(tok["enamel"], tok["accent"], .5),
            "c3": tok["accent"], "c4": tok["ink"], "k0": _mix(cold, DEEP, .52), "k1": cold, "k2": _mix(cold, WHITE, .45),
            "k1d": _mix(cold, base, .3)}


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
    for i in (3, 2, 1):
        L.fills([[(px + .5 * i, py + .8 * i) for px, py in s] for s in sc_out] + [[(px + .5 * i, py + .8 * i) for px, py in body]],
                DEEP, (.4, .25, .12)[i - 1])
    L.fill(body, mt["mid"])
    L.fills(sc_out, mt["low"])
    L.fill(core.rect(x0 + 2 / 3, yt + 2 / 3, x1 - 2 / 3, yb + .5), deep)
    L.fills(sc_in, deep)
    L.fill(core.rect(x0 + 2 / 3, yt + 2 / 3, x1 - 2 / 3, yt + 1.0), _mix(deep, tok["accent"], .5))
    L.commit()
    core.gif_keep(cv, deep)
    return {"face": deep, "box": box, "edge": yb}


def _scale_bar(L: Layer, a: float, xe: float, sy: float, tok: dict, face: tuple, r: float = BAR["r"], pitch: float = BAR["pitch"],
               lit: float = 0.0) -> None:
    """评分条 = 一排鳞（鳞尖朝右，左边的压着右边的）；最右一片的鳞尖 = 评分位置，那一片是称号色。条身用浅色（称号色离
    「本队最高」的金色太近，见 core.row_colors）。评分太低排不下两片 → 一小截实心条。"""
    col = core.row_colors(tok)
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
    _scale_bar(L, a, xe, sy, tok, face)
    L.commit()
    col = core.row_colors(tok)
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


def _stripes(L: Layer, x0: float, x1: float, y0: float, y1: float, pal: dict, shift: float = 0.0) -> None:
    """立水：斜的条纹铺满 (x0–x1, y0–y1)（裁在图层里）。一道古铜的水脊（暗 → 亮 → 暗，一条脊是有明暗的）、一道细白线、
    一道石青的水脊，循环；宽窄不等。"""
    seq = (("c0", 1.5), ("c1", 2.3), ("c2", 1.9), ("c3", 1.1), ("c2", 1.5), ("c1", 1.9), ("c0", 1.2), ("c4", .55), ("k0", 1.3),
           ("k1", 2.1), ("k2", 1.0), ("k1", 1.6), ("k0", 1.1), ("c4", .55), ("c0", 1.2), ("c1", 1.8), ("c2", 2.4), ("c3", .9),
           ("c1", 1.6))
    per = sum(wd for _n, wd in seq)
    dx = (y1 - y0) / math.tan(math.radians(HEM["slope"]))
    masks = {}
    t = math.floor((x0 - dx - shift) / per) * per + shift
    while t < x1 + 1:
        for name, wd in seq:
            if t + wd + dx >= x0 and t <= x1:
                if name not in masks:
                    masks[name] = L.new()
                L.poly(masks[name][1], [(t, y1), (t + wd, y1), (t + wd + dx, y0), (t + dx, y0)])
            t += wd
    for name, (m, _d) in masks.items():
        L.paint(m, pal[name], 1.0, False)


def _hem_geo(cv, w: float, h: float) -> dict:
    foot = getattr(cv, "foot", 0)
    yb = h - core.FW
    slot = getattr(cv, "hero_slot", None)
    g = {"x0": core.FW, "x1": w - core.FW, "yb": yb, "low": not foot}
    g["ys"] = yb - (HEM["low"] if g["low"] else HEM["stand"])
    g["yt"] = g["ys"] if g["low"] else yb - HEM["band"]
    col = getattr(cv, "col_ink", None) or {}
    left = col.get("left", yb - 30)
    if slot:                                               # 沿左页边涌上去的那一股水：从下摆到补子脚下
        g["arm"] = {"top": slot["y"] + BADGE["top"] + BADGE["size"] + 3.0, "rows": min(left + 2, g["ys"] - 14), "x0": core.FW}
    g["rock"] = None
    if not g["low"]:
        free_r = g["ys"] - (col.get("right", yb) + 4.0)
        rh = max(HEM["band"] - 1.0, min(HEM["rock"], free_r))
        cx = (core.DIV_X + (w - core.FW)) / 2 + 42
        g["rock"] = (cx, rh, free_r >= HEM["big"] + 6)
        if rh < HEM["rock"] * .6:
            core.state(cv, "rock_small", h=round(rh, 1))
    return g


def _arm_shape(g: dict, climb: float = 0.0) -> tuple:
    """沿左页边涌上去的一股水的外廓（左缘贴外框，右缘 = 一条调过的曲线：在排名行旁边窄，到下摆处撒开）+ 浪背上的两道水线。"""
    a = g["arm"]
    x0, top, rows, ys = a["x0"], a["top"] - 3.2 * climb, a["rows"], g["ys"]
    w0, w1, w2 = HEM["arm"]
    w0 = w0 + 1.2 * climb

    def edge(off: float) -> list:
        pts = []
        n = 26
        for i in range(n + 1):
            y = top + 5.5 + (rows - top - 5.5) * i / n
            t = i / n
            pts.append((x0 + (w0 - off) + (w1 - w0) * t ** 1.5 + .8 * math.sin(t * math.pi * 3 + climb * math.pi * 2) * (1 - t) * (.4 + climb), y))
        for i in range(1, 13):
            t = i / 12
            e = t * t * (3 - 2 * t)
            pts.append((x0 + (w1 - off) + (w2 - w1) * e ** 1.6, rows + (ys - rows) * t))
        return pts
    right = edge(0)
    body = [(x0, top + 5.5)] + right + [(x0, ys)]
    ribs = [edge(2.6)[2:-1], edge(5.0)[6:-1]]
    return body, right, ribs, top


ARM_TOP = (10.0, 46.0)      # 动图里重画的那一截：浪头上方 10u 到浪头下方 46u（再往下的水不动）


def _arm(cv, img, origin: tuple, g: dict, pal: dict, climb: float = 0.0, parts: tuple = ("top", "rest")) -> None:
    """沿左页边涌上去的那一股水。分两个图层画：上面一截（动图每帧重画的就是这一个图层，和静态图逐像素同一种画法）、
    下面到下摆的一截（只在静态图里画）。"""
    body, right, ribs, top = _arm_shape(g, climb)
    a = g["arm"]
    cols = {"body": pal["k1"], "rim": pal["c4"], "rib": pal["k2"]}
    x0, x1, ym = a["x0"], a["x0"] + HEM["arm"][2] + 3, a["top"] + ARM_TOP[1]
    for part, box in (("top", (x0, a["top"] - ARM_TOP[0], x1, ym)), ("rest", (x0, ym, x1, g["ys"] + .5))):
        if part not in parts or box[3] <= box[1]:
            continue
        L = Layer(img, cv.k, box, origin)
        L.fill(body, pal["k1d"], 1.0, False)
        for i, rb in enumerate(ribs):
            L.line(rb, .7 if i == 0 else .5, pal["k1"] if i else pal["k2"], 1.0, cap=True, keep=False)
        if climb > 0 and part == "top":                    # 水往上涌：一团亮从下往上走到浪头
            yy = top + 44 - 40 * climb
            core.soft_light(L, x0 + 4, yy, 6, 14, WHITE, .36 * math.sin(math.pi * min(1.0, climb)), keep=False)
        L.line(right, .7, pal["c4"], 1.0, cap=False, keep=False)
        if part == "top":
            art.curl(L, x0 + .3, top + 6.4, 8.4, cols, flip=False, rise=1 + .45 * climb, keep=False)
        L.commit()


def _rock_cols(pal: dict) -> dict:
    return {"lit": pal["k2"], "dark": pal["k1"], "lit2": _mix(pal["k2"], pal["k1"], .5), "dark2": pal["k0"], "vein": pal["k0"],
            "rim": pal["c4"]}


def _hem(cv, img, origin: tuple, g: dict, pal: dict, swell: float | None = None, only: tuple | None = None,
         parts: tuple = ("curls", "band", "rock")) -> None:
    """下摆（静态图和动图每一帧共用）。swell = 涌浪走到的 x（附近的浪头抬起、立水发亮）；only = (xa, xb) 只画这一段（动图）。"""
    k = cv.k
    x0, x1, ys, yb = g["x0"], g["x1"], g["ys"], g["yb"]
    xa, xb = (max(x0, only[0]), min(x1, only[1])) if only else (x0, x1)
    win = HEM["window"]
    cols = {"body": pal["k1"], "rim": pal["c4"], "rib": pal["k2"]}

    def near(x):
        return 0.0 if swell is None else max(0.0, 1 - abs(x - swell) / win) ** 2
    rock = g["rock"]
    if rock and "rock" in parts and (only is None or (only[0] - 50 < rock[0] < only[1] + 50)):
        cx, rh, big = rock
        Lr = Layer(img, k, (cx - rh * .62 - 26, yb - rh - 3, cx + rh * .62 + 26, ys + .5), origin)
        art.rock(Lr, cx, yb, rh, _rock_cols(pal), keep=False, wide=1.3)
        if big:                                            # 山石两侧各一个拍上来的大浪（压在山脚前面）
            hb = HEM["big"]
            art.curl(Lr, cx - rh * .3 - hb * 1.5 + 2, ys + .3, hb, cols, flip=False, rise=1 + .3 * near(cx), keep=False)
            art.curl(Lr, cx + rh * .3 - 2, ys + .3, hb * .86, cols, flip=True, rise=1 + .3 * near(cx), keep=False)
        Lr.commit()
    if xb > xa and ("band" in parts or "curls" in parts):
        if not g["low"] and "curls" in parts:
            h1, h2 = HEM["curl"]
            n = int((x1 - x0 - 30) // HEM["pitch"])
            for i in range(n):
                hh = h1 if i % 2 == 0 else h2
                cw = hh * 1.5
                cx = x1 - 8 - cw - i * HEM["pitch"] - (2.5 if i % 2 else 0)
                if cx + cw + 3 < xa or cx - 3 > xb or cx < x0 + HEM["arm"][2] + 3:
                    continue
                if rock and abs(cx + cw / 2 - rock[0]) < rock[1] * .55 + (16 if rock[2] else 0):
                    continue
                rise = 1 + .6 * near(cx + cw / 2)
                Lc = Layer(img, k, (cx - 2, ys - hh * 1.7 - 1, cx + cw + 2, ys + .5), origin)
                art.curl(Lc, cx, ys + .3, hh, cols, flip=True, rise=rise, keep=False)
                Lc.commit()
        if "band" in parts:
            L = Layer(img, k, (xa, ys - .6, xb, yb), origin, ss=1)
            _stripes(L, xa, xb, ys, yb, pal)
            L.fill(core.rect(xa, ys - .35, xb, ys + .35), pal["c4"], 1.0, False)
            L.commit()
        else:                                              # 动图里只有浪头在动：立水那一段不重画，只把水面那道线补回去
            L = Layer(img, k, (xa, ys - .6, xb, ys + .6), origin, ss=1)
            L.fill(core.rect(xa, ys - .35, xb, ys + .35), pal["c4"], 1.0, False)
            L.commit()


def _badge(cv, img, origin: tuple, slot: dict, tok: dict, lose: bool, pal: dict, glint: float = 0.0) -> None:
    """补子：一方镶古铜边的缎地，金色的名次，脚下一小段立水（和下摆同一组条纹）。"""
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
    _stripes(Lw, x0, x1, wy, y1 - e, pal, shift=1.0)
    Lw.fill(core.rect(x0, wy, x1, wy + .5), pal["c4"], 1.0, False)
    Lw.commit()
    if glint > 0:
        L = Layer(img, cv.k, (x0 + e, y0 + e, x1 - e, y1 - e), origin)
        core.soft_light(L, (x0 + x1) / 2, y1 - 5, 12, 6, WHITE, .5 * glint)
        L.commit()
    core.text_on(img, cv, origin, (x0 + x1) / 2 - .3, y0 + BADGE["num"], str(slot["row"]["rank"]), 21, GOLD)


def build(cv, w: float, h: float, tok: dict, lose: bool):
    slot = getattr(cv, "hero_slot", None)
    pal = _pal(tok, lose, cv.ground["base"])
    g = _hem_geo(cv, w, h)
    if g["low"]:
        core.state(cv, "hem_low")
    if slot is None:
        core.state(cv, "no_hero")
    arm = g.get("arm")
    # 先后：补子 → 页边的水（浪头卷在补子脚下，压着补子的影）→ 下摆。动图里每一块从「还没有它」的底上重画：补子只重画
    # 方框以内（不碰旁边的水），页边的水那一块的底里已经有补子
    st_hem = st_badge = None
    if slot is not None:
        bx = (BADGE["x0"], slot["y"] + BADGE["top"], BADGE["x0"] + BADGE["size"], slot["y"] + BADGE["top"] + BADGE["size"])
        st_badge = core.Stage(cv, bx, h)
        _badge(cv, cv.img, (0, 0), slot, tok, lose, pal)
    st_arm = core.Stage(cv, (arm["x0"], arm["top"] - 10, arm["x0"] + HEM["arm"][2] + 3, g["ys"] + 1), h) if arm else None
    if arm:
        _arm(cv, cv.img, (0, 0), g, pal)
    _hem(cv, cv.img, (0, 0), g, pal, parts=("band", "rock"))
    st_hem = core.Stage(cv, (g["x0"], g["ys"] - HEM["curl"][0] * 1.7 - 2, g["x1"], g["ys"] + 1), h)      # 有立水、还没有浪头的底
    _hem(cv, cv.img, (0, 0), g, pal, parts=("curls",))
    core.redraw(cv)
    core.gif_keep(cv, *(pal[n] for n in ("c0", "c1", "c2", "c3", "c4", "k0", "k1", "k2", "k1d")), GOLD)
    if not g["low"]:
        core.gif_flat(cv, (g["x0"], g["ys"], g["x1"], g["yb"]), pal["c1"])
    x0, x1 = g["x0"], g["x1"]
    win = HEM["window"]
    rock = g["rock"]
    # 涌浪只推过下摆上没有山石的那一段（山石和它两侧的大浪不动：它们是画面里站着不动的那一个）
    xr = (rock[0] - rock[1] * .62 - 28) if rock else x1

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        if kind == "m":
            t = core.span(p, 0, .62)
            if 0 < t < 1 and not g["low"]:
                sx = xr + win - (xr - x0 + 2 * win) * t       # 从山石这一侧的画外进来、到左边出去：两头都落在落定状态
                c = st_hem.cut((max(sx - win - 14, x0 + HEM["arm"][2] + 3), g["ys"] - HEM["curl"][0] * 1.7 - 2, min(sx + win + 14, xr),
                                g["ys"] + 1))
                if c is not None:
                    _hem(cv, c.im, c.origin(), g, pal, swell=sx, only=(c.g[0], c.g[2]), parts=("curls",))
                    out.append(c.export(scale))
            if st_arm is not None and p > .46:
                c = st_arm.cut((arm["x0"], arm["top"] - ARM_TOP[0], arm["x0"] + HEM["arm"][2] + 3, arm["top"] + ARM_TOP[1]))
                _arm(cv, c.im, c.origin(), g, pal, climb=core.bump(p, .46, .97), parts=("top",))
                out.append(c.export(scale))
            if st_badge is not None and p > .7:
                c = st_badge.cut()
                _badge(cv, c.im, c.origin(), slot, tok, lose, pal, core.bump(p, .7, 1.0))
                out.append(c.export(scale))
        else:
            b_ = core.bump(p, 0, 1)
            if st_arm is not None:
                c = st_arm.cut((arm["x0"], arm["top"] - ARM_TOP[0], arm["x0"] + HEM["arm"][2] + 3, arm["top"] + ARM_TOP[1]))
                _arm(cv, c.im, c.origin(), g, pal, climb=.5 * b_, parts=("top",))
                out.append(c.export(scale))
            if st_badge is not None:
                c = st_badge.cut()
                _badge(cv, c.im, c.origin(), slot, tok, lose, pal, b_)
                out.append(c.export(scale))
        return out
    return patches


def foot(cv) -> float:
    return HEM["foot"]


# ---------------------------------------------------------------- 不是第一名时自己那一行（D6）
def row_under(cv, slot: dict, tok: dict, lose: bool, mode: str) -> None:
    core.name_chip(cv, slot, tok, "scallop")


def _mini(cv, img, origin: tuple, slot: dict, tok: dict, lose: bool, pose: float = 0.0) -> None:
    y = slot["y"] + slot["q"]["y_rank"] + .5
    cx, s = core.LANE_X - .5, 5.6
    mt = core.metal(TID, lose)
    L = Layer(img, cv.k, (cx - s - 1.5, y - s - 1.5, cx + s + 2.5, y + s + 3), origin)
    sq = core.rect(cx - s, y - s, cx + s, y + s)
    core.soft_shadow(L, sq, .4, .6)
    L.fill(sq, mt["hi"])
    L.fill([(cx + s, y - s), (cx + s, y + s), (cx - s, y + s)], mt["low"])
    L.fill(core.rect(cx - s + 1, y - s + 1, cx + s - 1, y + s - 1), _mix(DEEP, tok["enamel"], .5))
    art.scales(L, cx, y + .3, 4.5, tok, pose=pose, n=3)
    L.commit()


def row_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行装饰：评分条换成一排鳞；完整版在左页边放一方小补子（里面一小块鳞地）。"""
    a, xe, b, sy = slot["bar"]
    core.clear_bar(cv, slot)
    L = core.layer(cv, (a - 1, sy - 3.5, b + 2, sy + 4))
    _scale_bar(L, a, xe, sy + .4, tok, tuple(cv.face), r=2.1, pitch=2.8)
    L.commit()
    col = core.row_colors(tok)
    core.gif_keep(cv, col["body"], col["end"])
    core.redraw(cv)
    if mode != "full":
        return None
    y = slot["y"] + slot["q"]["y_rank"] + .5
    stage = core.Stage(cv, (core.LANE_X - 9, y - 9, core.LANE_X + 10, y + 10))
    _mini(cv, cv.img, (0, 0), slot, tok, lose)
    core.redraw(cv)

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        _mini(cv, c.im, c.origin(), slot, tok, lose, core.bump(p, 0, 1))
        return [c.export(scale)]
    return fx


TITLE = core.Title(tid=TID, ground=GROUND, hero=hero, under=under, over=over, header=header, build=build, row_under=row_under,
                   row_deco=row_deco, motif=art.scales, plaque="scallop", foot=foot, cap_ends=("l", "r"),
                   lane=lambda cv, r: True,                # 水沿左页边一路涌上去：每一行的页边都让给它
                   states=("full", "name_sm", "compact", "plaque_small", "hem_low", "rock_small", "no_hero"))
