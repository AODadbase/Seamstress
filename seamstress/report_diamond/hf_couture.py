"""峡谷之星（hf_couture，集结 · 铂金白）——高定工坊的一面奖旗和一枚织标。

页眉的布在字标下面垂下一面燕尾旗（旗上是金色的名次和一朵拼布八角星），旗压在主角行上；主角行是一枚象牙色的织标
（深色字，像缝在成衣里的那枚布标），评分条是一条拉出来的软尺（刻度 = 评分的整数格）。维度条垫在织标下面的深色围布上。
瞬间（约 2 秒）：软尺收回去再拉出来，拉过头一点弹回评分位置；旗被带得鼓起来两下（一道布褶顺着旗面走下去），
星的八片拼布一片片重新点亮。"""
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
# 主角行的版式（u，相对行顶；几条基线由 core.hero_lines 按 21u 的名字排）：row = 织标的下沿；评分条 = 软尺（中线 y_seam）；
# 维度条块在围布上
GEO = {"three": core.hero_lines(13.0, True, 2.7, row_dy=4.5, dims_dy=7.0, dims_pad=3.0, gap=8.0),
       "two": core.hero_lines(13.0, False, 2.7, row_dy=4.5, dims_dy=7.0, dims_pad=3.0, gap=8.0)}
for _g in GEO.values():
    _g["row"] = _g["y_seam"] + _g.pop("row_dy")
# 身份色条压在织标上：浅色的身份色（辅助位的淡青）对象牙只有 1.2 : 1，几乎看不见（REVIEW3 2.1）。色条是和雷达图例对应的
# 数据记号，颜色不能改 → 给它垫一圈深色的衬（字色的藏青，四周各出 edge u）：色条对衬、衬对织标都 ≥ 3
STRIP_CASE = {"color": "#0A1024", "edge": 2 / 3}
LABEL = {"x0": core.FW + 4 / 3, "x1": core.PANEL_X[1], "cut": 7.0, "top": .5, "edge": 2 / 3}
# 奖旗：x0–x1、从页眉底垂到行顶下 drop；notch = 燕尾口深；amp = 瞬间里旗尾摆多远；num / star = 名次和星的中心（相对行顶）
FLAG = {"x0": 6.8, "x1": 30.8, "top": core.H0 + 3.2, "drop": 60.0, "notch": 7.0, "amp": 3.6, "num": 15.5, "star": 41.5, "star_r": 7.6}
# 软尺：h = 半高；hook = 尺钩比尺面往下多出多少（往上不出头：短评的降部离尺面 ≥ 1u，尺钩不能再往上占）；tight = 不加高时的 (h, hook)
TAPE = {"h": 2.7, "hook": 1.5, "tight": (2.2, 1.0)}


def hero(cv, r: dict, q: dict, three: bool, lang: str, compact: bool) -> dict:
    q = core.hero_geo(cv, r, q, three, lang, compact, GEO)
    if compact:                                            # 不加高：织标的下沿落在软尺脚下（软尺窄一号）
        q["bar_dy"] = 1.6 if three else 1.5
        q["row"] = q["y_seam"] + q["bar_dy"] + TAPE["tight"][0] + TAPE["tight"][1] + .3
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
    core.panel_shadow(L, [_shape(x0, yt, x1, yb, cut)], (x1 - cut - 1, yb - 1), .55, .85)
    L.fill(_shape(x0, yt, x1, yb, cut), mt["mid"])
    L.fill(_shape(x0, yt, x1, yb, cut, e), apron)
    L.fill([(x0 + e, yt + e), (x1 - cut - e * .41, yt + e), (x1 - e, yt + cut + e * .41), (x1 - e, yl), (x0 + e, yl)], ivory)
    L.fill(core.rect(x0 + e, yl, x1 - e, yl + 2 / 3), _mix(ivory, DEEP, .5))            # 织标的厚度：下沿一道暗边
    L.fill(core.rect(x0 + e, yl + 2 / 3, x1 - e, yl + 1.6), _mix(apron, DEEP, .45))    # 它压在围布上的影
    sb = strip_box(slot)
    if sb:
        c = STRIP_CASE["edge"]
        L.fill(core.rect(sb[0] - c, sb[1] - c, sb[2] + c, sb[3] + c), charts._rgb(STRIP_CASE["color"])[:3])
    L.commit()
    # 织标上的深赭（第一名的评分数字）面积小：不留格的话动图里会被并成旁边的藏青（TEST3 非阻塞 4）
    core.gif_keep(cv, ivory, apron, charts._rgb(TINT["gold"])[:3])
    core.gif_flat(cv, (x0, yt, x1, yl), ivory)
    return {"face": ivory, "dims_face": apron, "box": box, "label": (x0, yt, x1, yl), "ivory": ivory, "apron": apron, "edge": yb}


def strip_box(slot: dict) -> tuple | None:
    """这一行的身份色条会画在哪（charts._rows_rift 里那一笔的范围）；不画 → None。"""
    q, r = slot["q"], slot["row"]
    if not (r.get("color") and r.get("scored") and q.get("strip")):
        return None
    y = slot["y"]
    return q["strip"][0], y + q["y1"] - q["sm"] / 2 - 1, q["strip"][1], y + q["y2"] + q["xs"] / 2 + 1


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
    if hook and xe > a:                                    # 尺钩：包住尺头的一片金属，下端折出一个钩；上沿和尺面齐平
        L.fill(core.rect(xe - .4, sy - h + .6, xe + 1.6, sy + h + k + .6), DEEP, .3)
        L.fill(core.rect(xe - .9, sy - h, xe + .9, sy + h + k), mt["hi"])
        L.fill(core.rect(xe + .2, sy - h, xe + .9, sy + h + k), mt["low"])
        L.fill(core.rect(xe - .9, sy + h + k - .9, xe + 2.4, sy + h + k), mt["mid"])


def _tape_cols(tok: dict, face: tuple, on_label: bool) -> dict:
    """软尺的配色。织标上（浅底）：称号色的深尺面、象牙色刻度；直接放在卡的深底上（行装饰）：浅尺面、称号色刻度，底槽压暗。"""
    if on_label:
        return {"tape": tok["enamel"], "edge": _mix(tok["enamel"], WHITE, .28), "tick": face, "track": _mix(face, tok["enamel"], .2),
                "faint": charts._rgb(TINT["text"])}
    light = _mix(face, tok["ink"], .8)
    return {"tape": light, "edge": _mix(light, WHITE, .5), "tick": tok["enamel"], "track": _mix(face, tok["ink"], .14),
            "faint": _mix(face, tok["ink"], .5)}


def _tape_box(slot: dict) -> tuple:
    a, _xe, b, sy = slot["bar"]
    return a - 1, sy - 6, b + 4, sy + 6


def _tape_draw(cv, img, origin: tuple, slot: dict, tok: dict, lose: bool, xe: float | None = None) -> None:
    """主角行的软尺（静态图和动图每一帧共用，画在「还没有软尺」的底上）。xe = 尺头拉到哪（默认 = 评分位置）。"""
    a, x1, b, sy = slot["bar"]
    L = Layer(img, cv.k, _tape_box(slot), origin)
    h, k = TAPE["tight"] if slot["q"].get("tight") else (TAPE["h"], TAPE["hook"])
    _tape(L, a, x1 if xe is None else xe, b, sy, _tape_cols(tok, IVORY[lose], True), core.metal(TID, lose), h=h, k=k)
    L.commit()


def over(cv, slot: dict, tok: dict, lose: bool) -> None:
    """主角行的字画完以后：软尺评分条（长度 = 评分）。先留一份没有软尺的底：瞬间里尺是真的收回去再拉出来。"""
    cv.tape_stage = core.Stage(cv, _tape_box(slot))
    _tape_draw(cv, cv.img, (0, 0), slot, tok, lose)
    core.gif_keep(cv, tok["enamel"])


def header(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """页眉下沿：字标右边一道白金滚边 + 一排钉珠（高定的珠边）；字标左下是垂下去的奖旗（build 里画），所以那一段不走珠。"""
    a, b = getattr(cv, "mark_span", (0, 0))
    mt = core.metal(TID, lose)
    x0, x1 = b + RS.HEAD["gap"], w - core.FW
    if x1 <= x0:
        return
    H0 = core.h0(cv)
    L = core.layer(cv, (x0 - 1, H0 - .5, x1 + 1, H0 + 5))
    L.fill(core.rect(x0, H0, x1, H0 + 1), mt["top"])
    L.fill(core.rect(x0, H0 + 1, x1, H0 + 1 + 1 / 3), _mix(mt["low"], DEEP, .3))
    m, d = L.new()
    m2, d2 = L.new()
    x = x0 + 2.2
    while x < x1 - 1.5:
        L.dot(d, x, H0 + 3.0, 1.0)
        L.dot(d2, x - .28, H0 + 2.7, .38)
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
    yt = FLAG["top"] - core.H0 + core.h0(cv)               # 旗顶跟这张卡的页眉高走（FLAG["top"] 是默认页眉下的值）
    return {"x0": FLAG["x0"], "x1": FLAG["x1"], "yt": yt, "yb": y + drop, "notch": FLAG["notch"],
            "num": y + FLAG["num"] * (.94 if k < 1 else 1), "star": y + FLAG["star"] - (FLAG["drop"] - drop) * .72,
            "star_r": FLAG["star_r"] * (1 if k >= 1 else .9), "rank": str(slot["row"]["rank"])}


def _flag(L: Layer, g: dict, cols: dict, pose: float = 0.0, fold: tuple | None = None) -> None:
    """燕尾旗：页眉的布垂下来的一截。pose = 旗尾往右摆多少（−1…1；越往下摆得越多，顶边缝死不动）；fold = (位置 0–1, 强度)：
    一道布褶顺着旗面往下走（受光的一道亮、背光的一道暗，各三档平涂）。"""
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
    if fold and fold[1] > .01:
        span = yb - notch - e * 1.3 - yt - 1.6                 # 布褶只在燕尾口以上走（那以下旗面不是整幅宽）

        def band(t0: float, t1: float) -> list:
            ya, yb_ = (yt + 1.6 + span * max(0.0, min(1.0, t)) for t in (t0, t1))
            q = [sh(x0 + e, ya + (yb_ - ya) * i / 4) for i in range(5)]
            return q + [sh(x1 - e, ya + (yb_ - ya) * i / 4) for i in range(4, -1, -1)]
        t, amt = fold
        for hw, al in ((.13, .22), (.085, .3), (.04, .42)):
            L.fill(band(t - hw, t + hw), _mix(cols["band"], WHITE, .7), al * amt)
        for hw, al in ((.11, .16), (.06, .24)):
            L.fill(band(t + .15 - hw, t + .15 + hw), DEEP, al * amt)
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
    jb = core.box_px(cv, (g["x0"], core.h0(cv), g["x1"], g["yt"]))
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
    tape = getattr(cv, "tape_stage", None) if xe - a > 24 else None
    x_in = a + max(8.0, .14 * (xe - a))                    # 尺收回去以后露在外面的一小截

    def tape_x(p: float) -> float:
        """软尺的瞬间（机械动件）：先收回去（0–.16）→ 顿一下 → 拉出来，过头一点再弹回评分位置（.22–.7）。"""
        if p < .16:
            return xe + (x_in - xe) * core.ease(p / .16)
        if p < .22:
            return x_in
        t = core.span(p, .22, .7)
        u = t - 1
        over_ = 1 + 2.3 * u ** 3 + 1.3 * u ** 2          # 缓出、过头约 4 % 再回来
        return min(b - 1.5, x_in + (xe - x_in) * over_)

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        if kind == "m":
            # 旗被带起来两下（往右鼓出去、落回来，一下比一下小；落回来时速度为 0）；星逐片点亮；软尺收回去再拉出来
            sway = (1 - math.cos(4 * math.pi * p)) / 2 * (1 - p) ** 1.15
            dim = core.span(p, 0, .1)
            lit = [1 - dim + dim * core.ease(core.span(p, .3 + i * .05, .42 + i * .05)) for i in range(8)]
            glow = core.bump(p, .66, .98)
            gust = (2 * p) % 1.0                              # 每鼓一下，一道布褶从旗顶走到旗尾
            c = stage.cut()
            Lc = c.layer()
            _flag(Lc, g, cols, sway, (-.1 + 1.2 * gust, math.sin(math.pi * gust) ** .7 * (1.0 if p < .5 else .6)))
            _lockup(c.im, cv, c.origin(), Lc, g, tok, sway, lit, glow * .7, glow * .5)
            out.append(c.export(scale))
            if tape is not None and p < .7:
                x = tape_x(p)
                if abs(x - xe) > .05:
                    c2 = tape.cut((min(x, xe) - 3, sy - 6, max(x, xe) + 4, sy + 6))
                    if c2 is not None:
                        _tape_draw(cv, c2.im, c2.origin(), slot, tok, lose, x)
                        out.append(c2.export(scale))
        else:                                              # 呼应：旗轻轻鼓一下，星张开
            b_ = core.swell(p)
            c = stage.cut()
            Lc = c.layer()
            _flag(Lc, g, cols, .35 * b_)
            _lockup(c.im, cv, c.origin(), Lc, g, tok, .35 * b_, None, b_ * .8, b_)
            out.append(c.export(scale))
        return out
    return patches


# ---------------------------------------------------------------- 不是第一名时自己那一行（D6）
def row_under(cv, slot: dict, tok: dict, lose: bool, mode: str) -> None:
    core.name_chip(cv, slot, tok, "swallow")


# 行装饰（变体 A）：评分条换成软尺（长度仍 = 评分），完整版在软尺起头包一片白金的尺头（HEAD：w = 包片的宽，out = 比尺面
# 上下各多出多少，star = 包片左边那颗星的半径，len = 小动效的亮带走多长）。第 3–5 轮完整版在左页边挂一面 11u 宽的小奖旗：
# 盲测里 6 人几乎都说它挤在卡的左缘、认不出是什么、像被裁掉——6b 去掉，页边空着（同上一轮灵魂羁绊的做法）。
HEAD = {"w": 1.8, "out": 1.0, "star": 3.0, "len": 16.0}


def _head(L: Layer, a: float, sy: float, h: float, tok: dict, mt: dict, glow: float = 0.0) -> None:
    """软尺起头：一片包住尺头的白金片，左边缀一颗小星（称号的母题）。"""
    w, out = HEAD["w"], HEAD["out"]
    L.fill(core.rect(a - w + .4, sy - h - out + .5, a + .9, sy + h + out + .5), DEEP, .3)
    L.fill(core.rect(a - w, sy - h - out, a + .5, sy + h + out), mt["hi"])
    L.fill(core.rect(a - .3, sy - h - out, a + .5, sy + h + out), mt["low"])
    art.star(L, a - w - HEAD["star"] - .2, sy, HEAD["star"], tok, glow=glow)


def row_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行装饰：评分条换成软尺；完整版 / 页边被占着的版在软尺起头包一片尺头、缀一颗小星。返回行内小动效（一道亮带从尺头
    走过起头的一截尺面、星亮一下；只有页边空着的完整版有，和第 3–5 轮页边小旗的条件相同）。"""
    a, xe, b, sy = slot["bar"]
    core.clear_bar(cv, slot)
    face = tuple(cv.face)
    mt = core.metal(TID, lose)
    h, y = 1.7, sy + .4
    head = mode != "quiet" and xe - a > HEAD["len"] + 8    # 评分很低：尺面太短，尺头和尺钩挤在一起，不画
    x_l = min(a - 1, a - HEAD["w"] - 2 * HEAD["star"] - 1.5)

    def draw(L, lit_p=None, y=y):
        _tape(L, a, xe, b, y, _tape_cols(tok, face, False), mt, h=h, hook=True)
        if head:
            _head(L, a, y, h, tok, mt, 0.0 if lit_p is None else .6 * core.bump(lit_p, 0, 1))
            if lit_p is not None:
                core.glint(L, a - HEAD["w"], a + HEAD["len"], y - h, y + h, lit_p)

    def trial(img, origin, dy):                            # 尺头的包片 / 星离这一行短评的降部 ≥ 1u（core.cm_drop；绝大多数行 0）
        Lt = Layer(img, cv.k, (x_l, sy - 5 + dy, b + 3, sy + 5 + dy), origin)
        draw(Lt, y=y + dy)
        Lt.commit()
    dy = core.cm_drop(cv, slot, (x_l - 6, sy - 9, b + 6, sy + 6 + core.CM_MOST), trial)
    y += dy
    box = (a - HEAD["w"] - 2 * HEAD["star"] - 1.5, y - HEAD["star"] - 1.5, a + HEAD["len"] + 1, y + HEAD["star"] + 1.5)
    stage = core.row_stage(cv, box) if head and mode == "full" else None
    L = core.layer(cv, (min(a - 1, box[0]), sy - 5 + dy, b + 3, sy + 5 + dy))
    draw(L, y=y)
    L.commit()
    core.redraw(cv)
    core.gif_keep(cv, tok["enamel"], tok["accent"], tok["ink"])
    if stage is None:
        return None

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        Lc = c.layer()
        draw(Lc, p, y=y)
        Lc.commit()
        return [c.export(scale)]
    return fx


# ---------------------------------------------------------------- 行模块（变体 B）
# 三个称号同一种构成：一枚名次牌（名次数字坐在里面）+ 名字底下的一小件 + 本族的评分条。峡谷之星：一面短的燕尾小旗（名次在
# 旗上，数字的颜色和别的行一样）+ 一枚象牙色的织标只垫在名字那一截底下（名字 + 英雄两层；字换成深色，TINT）+ 软尺。
# 这个构成在盲测里过了线（4 / 6 第一眼仍落在第一名）；6b 按盲测和审查收的几处：
#   - 象牙色压暗一档（dim：往卡的底色里掺多少；灰度约 231 → 187）——主角行的织标保持原色，第 2 行的比它暗一档。压暗以后
#     英雄行的 muted 只剩约 4.5 : 1，这一行的英雄行改用 text2（LABEL_TINT）；
#   - 小旗和织标分开：织标从身份色条的右边起（left = 名字左缘往左多少），色条照旧在卡的底色上，旗和标之间隔着色条
#     （原来织标从小旗底下起，盲测：旗「顶着名字那块」）；小旗加宽、数字在旗的正中（原来旗宽 16u，数字离旗边不到 2u）；
#   - 没有短评的两层行：织标下沿离软尺 ≥ 2.5u（clear；原来 1.9u，看上去标坐在尺子上）；
#   - 名字很宽时织标右缘离胶囊的框 ≥ 2u（cap；原来只按墨迹 + 4.5u 算，胶囊离墨迹近的时候只剩 0.5u）。
# cut = 织标右上的切角；thick = 织标的厚度（下沿一道暗边）；label = 织标的 (最窄多宽 u, 右缘比名字 / 英雄的墨迹多出多少,
# 下沿比英雄行的中线低多少——13u 字最深的降部到中线下 8.17u，短评最高的升部从它的中线上 6.17u 起：下沿夹在中间)；
# ink_min = 织标右缘至少比墨迹多出多少（胶囊再近也留这么多，字不贴边）；
# tab = 小旗的左右缘，drop = 旗尾在行顶下多远，notch = 燕尾口深，num = 名次的中线（相对行顶），sway = 行内小动效里旗尾
# 最多摆多远；tape = 软尺的 (半高, 尺钩多出多少, 比评分条中线低多少)
OWN = {"cut": 4.0, "thick": 2 / 3, "dim": .22, "left": 2.4, "label": (70.0, 4.5, 8.3), "clear": 2.6, "cap": 2.2, "ink_min": 1.2,
       "tab": (15.8, 33.0), "drop": 31.0, "notch": 4.6, "num": 14.6, "sway": .7, "tape": (1.7, 1.0, 1.4)}
LABEL_TINT = dict(TINT, muted=TINT["text2"], gwen_hi="#0F4270")     # 压暗的织标上：英雄行用 text2（7.3 : 1 以上），「我」的名字 5.1 : 1 以上


def own_ivory(face: tuple, lose: bool) -> tuple:
    """行模块里织标的颜色：主角行那块象牙色往卡的底色里压一档。"""
    return _mix(IVORY[lose], tuple(face)[:3], OWN["dim"])


def own_geo(cv, r: dict, q: dict) -> dict:
    q.update(bar=False, rank=False, name_tint=LABEL_TINT)  # 只有名字 / 英雄那两层换成深色字（charts._rows_rift）
    return q


def _cap_left(cv, slot: dict) -> float | None:
    """这一行胶囊的框的左缘（u；按 charts._rows_rift 排胶囊的同一套算法）。这一行没有胶囊 → None。"""
    q, r = slot["q"], slot["row"]
    title = r.get("title") if r.get("scored") else ""
    x = q.get("title_x")
    if not title or x is None:
        return None
    cap = charts._capsule_layout(cv, q, r, title, q["xs"], slot["title_r"] - x)
    if cap and slot.get("cap_x", x) > x:
        x = slot["cap_x"]
        cap = charts._capsule_layout(cv, q, r, title, q["xs"], slot["title_r"] - x)
    return RS.bounds(cap, x, [0.0])[0] if cap else None


def label_box(cv, slot: dict) -> tuple:
    """织标的范围（u）：左缘在身份色条右边；右缘 = 名字 / 英雄两层墨迹的右缘再出去一点，离胶囊的框 ≥ OWN["cap"]；
    上沿 = 行模块的上沿；下沿在英雄行的降部和短评的升部之间，并且离软尺的上沿 ≥ OWN["clear"]（没有短评的两层行）。"""
    q, y = slot["q"], slot["y"]
    _x0, yt, _x1, _yb = core.band_box(cv, slot)
    x0 = q["name_x"] - OWN["left"]
    wmin, pad, foot = OWN["label"]
    if "title_r" in slot:                                  # 画面的时候（字还没画）：按 charts 量墨迹的同一个函数量
        ink = charts._left_ink(cv, q, slot["row"], slot["lang"], "mine", slot["title_r"])[4]
        right = max(ink + pad, x0 + wmin)
        cap = _cap_left(cv, slot)
        if cap is not None:
            right = max(min(right, cap - OWN["cap"]), ink + OWN["ink_min"])
        q["label_r"] = right
    h, _k, dy = OWN["tape"]
    tape_top = y + q["y_seam"] + q.get("bar_dy", 0) + dy - h
    return x0, yt, q["label_r"], min(y + q["y2"] + foot, tape_top - OWN["clear"])


def own_under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    x0, yt, x1, yb = label_box(cv, slot)
    face, th = tuple(cv.face), OWN["thick"]
    ivory = own_ivory(face, lose)
    box = (x0 - 1, yt - 1, x1 + 2, yb + 1)
    L = core.layer(cv, box, surface=True)
    L.fill(_shape(x0 + .4, yt + .5, x1 + .4, yb + .5, OWN["cut"]), _mix(face, DEEP, .55), .7)        # 织标压在卡上的影
    L.fill(_shape(x0, yt, x1, yb, OWN["cut"]), _mix(ivory, DEEP, .5))                              # 厚度：下沿一道暗边
    L.fill(_shape(x0, yt, x1, yb - th, OWN["cut"]), ivory)
    L.commit()
    slot["q"]["name_face"] = ivory                         # 「我」签压在织标上：按织标的颜色预混
    core.gif_keep(cv, ivory)
    core.gif_flat(cv, (x0, yt, x1, yb - th), ivory)
    return {"face": face, "dims_face": face, "box": box, "band": (x0, yt, x1, yb)}


def _tab_geo(cv, slot: dict) -> dict:
    y = slot["y"]
    yt = core.band_box(cv, slot)[1]
    drop = min(OWN["drop"], slot["q"]["y2"] + 5.5)
    return {"x0": OWN["tab"][0], "x1": OWN["tab"][1], "yt": yt, "yb": y + drop, "notch": OWN["notch"], "num": y + OWN["num"],
            "rank": str(slot["row"]["rank"])}


def _tab(cv, img, origin: tuple, g: dict, cols: dict, ink: tuple, pose: float = 0.0) -> None:
    """小旗 + 旗上的名次（跟着旗一起摆）。pose = 旗尾摆多少（−1…1，最多 OWN["sway"] u）。"""
    amp = OWN["sway"] * pose
    L = Layer(img, cv.k, (g["x0"] - 2, g["yt"] - 1, g["x1"] + 3, g["yb"] + 3), origin)
    _flag(L, g, cols, amp / FLAG["amp"])
    L.commit()
    t = max(0.0, (g["num"] - g["yt"]) / (g["yb"] - g["yt"]))
    core.text_on(img, cv, origin, (g["x0"] + g["x1"]) / 2 + amp * t ** 1.6, g["num"], g["rank"], slot_u(cv), ink)


def slot_u(cv) -> float:
    return charts.S["wide"]["md"]                           # 名次数字的字号：和默认行一样（21u）


def rank_ink() -> tuple:
    """行模块里名次数字的颜色：和别的行的名次数字同一个色值（不是第一名的行 = text2）。盲测：第 5 轮旗上的数字是象牙白，
    和别的行、和雷达图例对不上——数字不换色，对比度靠它底下的旗。"""
    return charts._rgb(charts.S["text2"])[:3]


def own_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行模块里字画完以后的部分：软尺评分条（全宽，直接放在卡的底上，配色同行装饰）+ 小旗和名次。
    返回行内小动效（旗尾摆一下）。"""
    a, xe, b, sy = slot["bar"]
    face = tuple(cv.face)
    mt = core.metal(TID, lose)
    h, k, dy = OWN["tape"]
    L = core.layer(cv, (a - 1, sy - 4, b + 4, sy + 6))
    _tape(L, a, xe, b, sy + dy, _tape_cols(tok, face, False), mt, h=h, hook=True, k=k)
    L.commit()
    g = _tab_geo(cv, slot)
    cols = _flag_cols(tok, lose)
    ink = rank_ink()
    stage = core.row_stage(cv, (g["x0"] - 2, g["yt"] - 1, g["x1"] + 3, g["yb"] + 3))
    _tab(cv, cv.img, (0, 0), g, cols, ink)
    core.redraw(cv)
    core.gif_keep(cv, tok["enamel"], tok["accent"], tok["ink"], cols["band"])

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        _tab(cv, c.im, c.origin(), g, cols, ink, math.sin(math.pi * 2 * p) * (1 - p))
        return [c.export(scale)]
    return fx


TITLE = core.Title(tid=TID, ground=GROUND, hero=hero, under=under, over=over, header=header, build=build, row_under=row_under,
                   row_deco=row_deco, motif=art.star, plaque="swallow", cap_ends=("r",),
                   own=core.Own(geo=own_geo, under=own_under, deco=own_deco),
                   states=("full", "name_sm", "compact", "plaque_small", "no_hero"), top=True)
