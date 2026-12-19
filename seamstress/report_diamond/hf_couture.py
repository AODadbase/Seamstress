"""峡谷之星（hf_couture，集结 · 铂金白）——高定工坊的一面奖旗和一枚织标。

页眉的布在字标下面垂下一面燕尾旗（旗上是金色的名次和一朵拼布八角星），旗压在主角行上；主角行是一枚象牙色的织标
（深色字，像缝在成衣里的那枚布标），评分条是一条拉出来的软尺（刻度 = 评分的整数格）。维度条垫在织标下面的深色围布上。
瞬间：旗被风带了一下（真的在摆），星的八片拼布一片片重新点亮，软尺上滑过一道光。"""
from __future__ import annotations

import math

from .. import charts
from .. import report_skin as RS
from . import art, core
from .core import DEEP, GOLD, WHITE, Layer

TID = "hf_couture"
_mix = RS._mix
GROUND = {"win": (.288, .118, 263.1), "lose": (.277, .058, 262.0)}
IVORY = {False: (238, 232, 216), True: (224, 225, 222)}
APRON = {False: (4, 8, 24), True: (6, 8, 20)}       # 围布：比底色深 ≥ 24 级灰度（遮罩灰度里它仍是一块面，D4）
# 织标上的字（深色字压浅色标）：charts.use_tint 的色值。D2：每一种字的对比度 ≥ 同一种字在默认卡上的 0.9 倍（胜负都是），
# muted ≥ 6.0——所以字色比「看着舒服」的那一档再深一档，金色压成深赭（tests/test_report_diamond.py 里逐个比）
TINT = {"text": "#0A1024", "text2": "#1D2742", "muted": "#3D4866", "gold": "#4A3200", "silver": "#1D2742", "chalk": "#3D4866",
        "faint": "#8C8FA0", "gwen_hi": "#12558C"}
# 主角行的版式（u，相对行顶）：名字 21u；row = 织标的下沿；评分条 = 软尺（中线 y_seam）；维度条块在围布上
GEO = {"three": {"y1": 14.5, "y2": 31.0, "y_mid": 22.5, "y_score": 14.5, "y_field": 31.0, "y_cm": 46.0, "y_seam": 57.5, "row": 62.5,
                 "dims_dy": 10.5, "dims_pad": 3.5, "gap": 8.0},
       "two": {"y1": 14.5, "y2": 31.5, "y_mid": 22.5, "y_score": 14.5, "y_field": 31.5, "y_seam": 44.0, "row": 49.0,
               "dims_dy": 10.5, "dims_pad": 3.5, "gap": 8.0}}
LABEL = {"x0": core.FW + 4 / 3, "x1": core.PANEL_X[1], "cut": 7.0, "top": .5, "edge": 2 / 3}
# 奖旗：x0–x1、从页眉底垂到行顶下 drop；notch = 燕尾口深；amp = 瞬间里旗尾摆多远；num / star = 名次和星的中心（相对行顶）
FLAG = {"x0": 6.8, "x1": 30.8, "top": core.H0 + 3.2, "drop": 57.0, "notch": 7.0, "amp": 3.0, "num": 15.5, "star": 40.0, "star_r": 7.6}
TAPE = {"h": 2.7, "hook": 1.7, "tight": (2.2, 1.2)}


def hero(cv, r: dict, q: dict, three: bool, lang: str, compact: bool) -> dict:
    q = core.hero_geo(cv, r, q, three, lang, compact, GEO)
    if compact:                                            # 不加高：织标的下沿落在软尺脚下（软尺窄一号）
        q["bar_dy"] = 1.6 if three else 1.5
        q["row"] = q["y_seam"] + q["bar_dy"] + TAPE["tight"][0] + .7
    q["tint"] = TINT
    return q


def _shape(x0, yt, x1, yb, cut, d=0.0):
    e = d * (math.sqrt(2) - 1)
    return [(x0 + d, yt + d), (x1 - cut - e, yt + d), (x1 - d, yt + cut + e), (x1 - d, yb - d), (x0 + d, yb - d)]


def under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    """主角行的面：一块带白金边的深色围布（整行，含维度条），上半缝着象牙色的织标（名字 / 英雄 / 胶囊 / 评分 / 短评都在标上）。"""
    y, full, q = slot["y"], slot["full"], slot["q"]
    x0, x1, cut, e = LABEL["x0"], LABEL["x1"], LABEL["cut"], LABEL["edge"]
    yt, yl, yb = y + LABEL["top"], y + q["row"], y + full + 1.5
    apron = APRON[lose]
    ivory = IVORY[lose]
    mt = core.metal(TID, lose)
    box = (x0 - 2, yt - 2, x1 + 4, yb + 5)
    L = core.layer(cv, box, ss=1, surface=True)
    core.soft_shadow(L, _shape(x0, yt, x1, yb, cut), .55, .85)
    L.fill(_shape(x0, yt, x1, yb, cut), mt["mid"])
    L.fill(_shape(x0, yt, x1, yb, cut, e), apron)
    L.fill([(x0 + e, yt + e), (x1 - cut - e * .41, yt + e), (x1 - e, yt + cut + e * .41), (x1 - e, yl), (x0 + e, yl)], ivory)
    L.fill(core.rect(x0 + e, yl, x1 - e, yl + 2 / 3), _mix(ivory, DEEP, .5))            # 织标的厚度：下沿一道暗边
    L.fill(core.rect(x0 + e, yl + 2 / 3, x1 - e, yl + 1.6), _mix(apron, DEEP, .45))    # 它压在围布上的影
    sel = _mix(ivory, tok["enamel"], .5)                                                 # 织边：标的上沿两道细的蓝色经线
    L.fill(core.rect(FLAG["x1"] + 2, yt + e + .9, x1 - cut - 2, yt + e + .9 + 1 / 3), sel)
    L.commit()
    core.gif_keep(cv, ivory, apron)
    core.gif_flat(cv, (x0, yt, x1, yl), ivory)
    return {"face": ivory, "dims_face": apron, "box": box, "label": (x0, yt, x1, yl), "ivory": ivory, "apron": apron, "edge": yb}


def _tape(L: Layer, a: float, xe: float, b: float, sy: float, cols: dict, mt: dict, h: float = TAPE["h"], hook: bool = True,
          k: float = TAPE["hook"]) -> None:
    """软尺：整条 = 评分 3–16 的刻度（每 1 分一格，5 / 10 / 15 长刻度），拉出来的那一段（到评分位置）是尺面，尽头一枚
    金属尺钩；底槽那一段只有刻度。cols = {"tape", "edge"（尺面和它上沿的一道亮边）, "tick"（尺面上的刻度）, "track", "faint"}。"""
    L.fill(core.rect(a, sy - h, b, sy + h), cols["track"])
    if xe > a:
        L.fill(core.rect(a, sy - h, xe, sy + h), cols["tape"])
        L.fill(core.rect(a, sy - h, xe, sy - h + .5), cols["edge"])
    for i in range(27):
        s = 3 + i * .5
        x = a + (b - a) * i / 26
        if x < a + .4 or x > b - .4:
            continue
        ln = h * 2 if s % 5 == 0 else (h * 1.15 if s == int(s) else h * .6)
        on = x < xe - .3
        L.fill(core.rect(x - .25, sy + h - ln, x + .25, sy + h), cols["tick"] if on else cols["faint"], .95 if on else .6)
    if hook and xe > a:
        L.fill(core.rect(xe - .4, sy - h - k + .6, xe + 1.6, sy + h + k + .6), DEEP, .3)
        L.fill(core.rect(xe - .9, sy - h - k, xe + .9, sy + h + k), mt["hi"])
        L.fill(core.rect(xe + .2, sy - h - k, xe + .9, sy + h + k), mt["low"])
        L.fill(core.rect(xe - .9, sy + h + k - .9, xe + 2.4, sy + h + k), mt["mid"])


def _tape_cols(tok: dict, face: tuple, on_label: bool) -> dict:
    """软尺的配色。织标上（浅底）：称号色的深尺面、象牙色刻度；直接放在卡的深底上（行装饰）：浅尺面、称号色刻度，底槽压暗。"""
    if on_label:
        return {"tape": tok["enamel"], "edge": _mix(tok["enamel"], WHITE, .28), "tick": face, "track": _mix(face, tok["enamel"], .2),
                "faint": charts._rgb(TINT["text"])}
    light = _mix(face, tok["ink"], .8)
    return {"tape": light, "edge": _mix(light, WHITE, .5), "tick": tok["enamel"], "track": _mix(face, tok["ink"], .14),
            "faint": _mix(face, tok["ink"], .5)}


def over(cv, slot: dict, tok: dict, lose: bool) -> None:
    """主角行的字画完以后：软尺评分条（静态；长度 = 评分）。"""
    a, xe, b, sy = slot["bar"]
    L = core.layer(cv, (a - 1, sy - 6, b + 4, sy + 6))
    h, k = TAPE["tight"] if slot["q"].get("tight") else (TAPE["h"], TAPE["hook"])
    _tape(L, a, xe, b, sy, _tape_cols(tok, IVORY[lose], True), core.metal(TID, lose), h=h, k=k)
    L.commit()
    core.gif_keep(cv, tok["enamel"])


def header(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """页眉下沿：字标右边一道白金滚边 + 一排钉珠（高定的珠边）；字标左下是垂下去的奖旗（build 里画），所以那一段不走珠。"""
    a, b = getattr(cv, "mark_span", (0, 0))
    mt = core.metal(TID, lose)
    x0, x1 = b + RS.HEAD["gap"], w - core.FW
    if x1 <= x0:
        return
    L = core.layer(cv, (x0 - 1, core.H0 - .5, x1 + 1, core.H0 + 5))
    L.fill(core.rect(x0, core.H0, x1, core.H0 + 1), mt["top"])
    L.fill(core.rect(x0, core.H0 + 1, x1, core.H0 + 1 + 1 / 3), _mix(mt["low"], DEEP, .3))
    m, d = L.new()
    m2, d2 = L.new()
    x = x0 + 2.2
    while x < x1 - 1.5:
        L.dot(d, x, core.H0 + 3.0, 1.0)
        L.dot(d2, x - .28, core.H0 + 2.7, .38)
        x += 3.6
    L.paint(m, _mix(tok["ink"], tok["accent"], .35))
    L.paint(m2, WHITE, .85)
    L.commit()
    cv.line_blend_off = True


def _flag_geo(cv) -> dict | None:
    slot = getattr(cv, "hero_slot", None)
    if not slot:
        return None
    y = slot["y"]
    drop = min(FLAG["drop"], slot["q"]["row"] - 2.0 + (0 if slot["three"] else 6.0))
    k = (drop - 8) / (FLAG["drop"] - 8)
    return {"x0": FLAG["x0"], "x1": FLAG["x1"], "yt": FLAG["top"], "yb": y + drop, "notch": FLAG["notch"],
            "num": y + FLAG["num"] * (.94 if k < 1 else 1), "star": y + FLAG["star"] - (FLAG["drop"] - drop) * .72,
            "star_r": FLAG["star_r"] * (1 if k >= 1 else .9), "rank": str(slot["row"]["rank"])}


def _flag(L: Layer, g: dict, cols: dict, pose: float = 0.0) -> None:
    """燕尾旗：页眉的布垂下来的一截。pose = 旗尾往右摆多少（−1…1；越往下摆得越多，顶边缝死不动）。"""
    x0, x1, yt, yb, notch = g["x0"], g["x1"], g["yt"], g["yb"], g["notch"]
    amp = FLAG["amp"] * pose

    def sh(x, y):
        t = max(0.0, (y - yt) / (yb - yt))
        return x + amp * t ** 1.6 + .5 * amp * math.sin(math.pi * t) * (x - x0) / (x1 - x0) * .3, y
    n = 10
    left = [sh(x0, yt + (yb - yt) * i / n) for i in range(n + 1)]
    right = [sh(x1, yt + (yb - yt) * i / n) for i in range(n + 1)]
    mid = sh((x0 + x1) / 2, yb - notch)
    outer = left + [mid] + right[::-1]
    core.soft_shadow(L, outer, .45, .8, (.36, .22, .1))
    L.fill(outer, cols["edge"])
    e = .7
    li = [sh(x0 + e, yt + (yb - e * 1.6 - yt) * i / n) for i in range(n + 1)]
    ri = [sh(x1 - e, yt + (yb - e * 1.6 - yt) * i / n) for i in range(n + 1)]
    L.fill(li + [sh((x0 + x1) / 2, yb - notch - e * 1.3)] + ri[::-1], cols["band"])
    m, d = L.new()                                         # 人字纹：和页眉同一块布
    xc = (x0 + x1) / 2
    yy = yt + 2.5
    while yy < yb - notch - 3.5:
        L.stroke(d, [sh(x0 + 2.2, yy + 2.4), sh(xc, yy), sh(x1 - 2.2, yy + 2.4)], .5, cap=False)
        yy += 4.2
    L.paint(m, cols["hi"], .85)
    L.fill([sh(x0 + e, yt), sh(x1 - e, yt), sh(x1 - e, yt + 1.6), sh(x0 + e, yt + 1.6)], cols["lo"], .7)   # 接缝压下来的一道影


def _flag_cols(tok: dict, lose: bool) -> dict:
    cc = RS.cloth_colors(TID, lose)
    mt = core.metal(TID, lose)
    return {"band": cc["band"], "hi": cc["hi"], "lo": cc["lo"], "edge": mt["mid"]}


def _lockup(im, cv, origin: tuple, L: Layer, g: dict, tok: dict, pose: float = 0.0, lit=None, glow: float = 0.0, grow: float = 0.0):
    """旗上的名次（金色 30u）+ 拼布星：跟着旗一起摆。"""
    def dx(y):
        t = max(0.0, (y - g["yt"]) / (g["yb"] - g["yt"]))
        return FLAG["amp"] * pose * t ** 1.6
    xc = (g["x0"] + g["x1"]) / 2
    art.star(L, xc + dx(g["star"]), g["star"], g["star_r"], tok, rot=.05 * pose, pose=grow, lit=lit, glow=glow)
    L.commit()
    core.text_on(im, cv, origin, xc + dx(g["num"]), g["num"], g["rank"], 30, GOLD)


def build(cv, w: float, h: float, tok: dict, lose: bool):
    """卡定高之后：奖旗（页眉 → 主角行，D1 / D3）+ 旗上的名次组合；返回瞬间的画法。"""
    g = _flag_geo(cv)
    if g is None:
        core.state(cv, "no_hero")
        return None
    cols = _flag_cols(tok, lose)
    # 旗和页眉是同一块布：字标脚下那一小段（页眉底到旗顶）先补成页眉布色，不盖字标的墨迹
    jb = core.box_px(cv, (g["x0"], core.H0, g["x1"], g["yt"]))
    reg = cv.img.crop(jb)
    reg.paste(cols["band"] + (255,), (0, 0), core.exact(reg, cv.ground["base"]))
    cv.img.paste(reg, jb[:2])
    stage = core.Stage(cv, (g["x0"] - 1, g["yt"], g["x1"] + FLAG["amp"] + 3.5, g["yb"] + 3.5), h)     # 没有旗的底
    L = core.layer(cv, (g["x0"] - 2, g["yt"], g["x1"] + 4, g["yb"] + 4))
    _flag(L, g, cols)
    _lockup(cv.img, cv, (0, 0), L, g, tok)
    core.redraw(cv)
    core.gif_keep(cv, cols["band"], tok["ink"], tok["accent"], GOLD)
    slot = cv.hero_slot
    a, xe, b, sy = slot["bar"]
    th = TAPE["tight"][0] if slot["q"].get("tight") else TAPE["h"]
    tape = core.Stage(cv, (a, sy - th - .5, max(xe, a + 1), sy + th + .5), h) if xe - a > 24 else None

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        if kind == "m":
            sway = math.sin(2 * math.pi * 1.5 * p) * (1 - p) ** 1.3 * min(1.0, p / .08)
            dim = core.span(p, 0, .14)
            lit = [1 - dim + dim * core.ease(core.span(p, .2 + i * .065, .32 + i * .065)) for i in range(8)]
            glow = core.bump(p, .62, .98)
            c = stage.cut()
            Lc = c.layer()
            _flag(Lc, g, cols, sway)
            _lockup(c.im, cv, c.origin(), Lc, g, tok, sway, lit, glow * .7, glow * .5)
            out.append(c.export(scale))
            if tape is not None and .5 < p < .97:
                gx = a + (xe - a) * core.ease(core.span(p, .5, .97))
                c2 = tape.cut((gx - 18, sy - 4, gx + 18, sy + 4))
                if c2 is not None:
                    L2 = c2.layer()
                    core.soft_light(L2, gx, sy, 15.0, th - .3, WHITE, .55 * core.bump(p, .5, .97))
                    L2.commit()
                    out.append(c2.export(scale))
        else:                                              # 呼应：星张开一下
            c = stage.cut((g["x0"], g["star"] - g["star_r"] - 3, g["x1"], g["star"] + g["star_r"] + 3))
            Lc = c.layer()
            _flag(Lc, g, cols, 0.0)
            b_ = core.bump(p, 0, 1)
            _lockup(c.im, cv, c.origin(), Lc, g, tok, 0.0, None, b_ * .8, b_)
            out.append(c.export(scale))
        return out
    return patches


# ---------------------------------------------------------------- 不是第一名时自己那一行（D6）
def row_under(cv, slot: dict, tok: dict, lose: bool, mode: str) -> None:
    core.name_chip(cv, slot, tok, "swallow")


def _mini_geo(slot: dict) -> dict:
    y = slot["y"]
    return {"x0": 6.2, "x1": 17.4, "yt": y + 3.0, "yb": y + min(slot["q"]["row"] - 3, 31.0), "notch": 3.6}


def _mini(L: Layer, g: dict, cols: dict, tok: dict, mt: dict, pose: float = 0.0, glow: float = 0.0) -> None:
    gg = dict(g)
    amp = 1.4 * pose / FLAG["amp"]
    _flag(L, gg, cols, amp)
    xc = (g["x0"] + g["x1"]) / 2
    cy = g["yt"] + (g["yb"] - g["notch"] - g["yt"]) * .5
    art.star(L, xc + 1.4 * pose * .3, cy, 4.2, tok, glow=glow)
    L.fill(core.rect(g["x0"] - 1.2, g["yt"] - 1.2, g["x1"] + 1.2, g["yt"]), mt["top"])          # 挂旗的一根白金横杆
    L.fill(core.rect(g["x0"] - 1.2, g["yt"] - .3, g["x1"] + 1.2, g["yt"]), mt["low"])


def row_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行装饰：评分条换成软尺（长度仍 = 评分）；完整版在左页边挂一面小奖旗（旗上一朵星）。返回行内小动效。"""
    a, xe, b, sy = slot["bar"]
    core.clear_bar(cv, slot)
    face = tuple(cv.face)
    mt = core.metal(TID, lose)
    L = core.layer(cv, (a - 1, sy - 5, b + 3, sy + 5))
    _tape(L, a, xe, b, sy + .4, _tape_cols(tok, face, False), mt, h=1.7, hook=True)
    L.commit()
    core.gif_keep(cv, tok["enamel"], tok["accent"], tok["ink"])
    if mode != "full":
        return None
    g = _mini_geo(slot)
    cols = _flag_cols(tok, lose)
    stage = core.Stage(cv, (g["x0"] - 2, g["yt"] - 2, g["x1"] + 4, g["yb"] + 3))
    L = core.layer(cv, (g["x0"] - 2, g["yt"] - 2, g["x1"] + 4, g["yb"] + 3))
    _mini(L, g, cols, tok, mt)
    L.commit()
    core.redraw(cv)

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        Lc = c.layer()
        _mini(Lc, g, cols, tok, mt, math.sin(math.pi * 2 * p) * (1 - p), core.bump(p, 0, 1) * .6)
        Lc.commit()
        return [c.export(scale)]
    return fx


TITLE = core.Title(tid=TID, ground=GROUND, hero=hero, under=under, over=over, header=header, build=build, row_under=row_under,
                   row_deco=row_deco, motif=art.star, plaque="swallow", cap_ends=("r",),
                   states=("full", "name_sm", "compact", "plaque_small", "no_hero"))
