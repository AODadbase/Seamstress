"""灵魂羁绊（hf_twin_souls，羁绊 · 玫瑰金）——一根两股的搓绳把整张卡系起来。

页眉的接缝就是这根绳：从右端走到字标脚下，在左上角拐一个大弯，沿左页边垂到主角行，再拐进去成为这一行的评分条
（绳头扎线的位置 = 评分）。没有搭档（线上的默认状态）：拐弯处往下挂一个等人的大绳圈。有搭档（同队另一位灵魂羁绊
持有者）：绳不挂圈，继续沿页边垂到搭档那一行、拐进去成为他的评分条，两处各打一个平结。主角行垫在一块深色的圆角垫板上。
瞬间：一股张力顺着绳从页眉传下来（经过的那一截被拉细、发亮），绳圈被扯小又弹回（有搭档：两个结先后收紧）。"""
from __future__ import annotations

import math

from .. import report_skin as RS
from . import art, core
from .core import DEEP, GOLD, WHITE, Layer, Path

TID = "hf_twin_souls"
_mix = RS._mix
GROUND = {"win": (.281, .084, 303.5), "lose": (.272, .044, 300.0)}
PANEL = {False: (14, 6, 20), True: (10, 8, 18)}
GEO = {"three": {"y1": 14.0, "y2": 31.0, "y_mid": 22.0, "y_score": 14.0, "y_field": 31.0, "y_cm": 46.0, "y_seam": 59.5, "row": 65.0,
                 "dims_dy": 8.5, "dims_pad": 3.0, "gap": 8.0},
       "two": {"y1": 14.0, "y2": 31.5, "y_mid": 22.5, "y_score": 14.0, "y_field": 31.5, "y_seam": 45.5, "row": 51.0,
               "dims_dy": 8.5, "dims_pad": 3.0, "gap": 8.0}}
# 绳：w = 绳粗；y = 页眉接缝的中线；turn / turn2 = 左上角和拐进评分条的弯的半径；loop = 等人的绳圈（中线半径）；
# knot = 平结的半宽；num = 名次数字的中心（x, 相对行顶 y）
ROPE = {"w": 6.4, "y": core.H0 - .6, "turn": 8.0, "turn2": 7.0, "loop": 9.4, "loop_w": 5.8, "knot": 5.0, "num": (27.0, 19.0),
        "x": core.LANE_X, "pulse": 46.0}
# 不加高的版式（卡高到上限）：6u 的绳连它的影要 8u 多——三层行只有默认的几条基线放得下（名字不放大），绳落在短评和
# 维度条之间；两层行按 core.TIGHT 收一下
TIGHT = {"three": {"bar_dy": .9, "big": False}, "two": dict(core.TIGHT["two"], bar_dy=1.15)}
# 搭档那一行：dy = 细绳评分条比评分条槽低多少（和行装饰同一处）；knot = 平结中心离页边绳多远；cord = 细绳的粗
MATE = {"dy": .6, "knot": 15.5, "cord": 3.4}


def partner_row(rows: list, own: dict | None) -> dict | None:
    """搭档那一行。共享数据里还没有「搭档」字段之前，只认一种情况：同队另一位装备灵魂羁绊、且计分的人（最靠前的那位）；
    别的羁绊家族称号都不算。没有 → None（线上的默认状态：绳圈等人）。"""
    if not own or own.get("fame") != TID:
        return None
    return next((r for r in rows if r is not own and r.get("mine", True) and r.get("scored") and r.get("fame") == TID), None)


def hero(cv, r: dict, q: dict, three: bool, lang: str, compact: bool) -> dict:
    return core.hero_geo(cv, r, q, three, lang, compact, GEO, TIGHT)


def under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    """主角行的面：一块深色的圆角垫板（玫瑰金细边），整行连维度条都在上面；绳从它的左上方垂进来。"""
    y, full = slot["y"], slot["full"]
    x0, x1 = core.FW + 4 / 3, core.PANEL_X[1]
    yt, yb = y + 1.5, y + full + 1.5
    deep = PANEL[lose]
    mt = core.metal(TID, lose)
    box = (x0 - 2, yt - 2, x1 + 4, yb + 5)
    L = core.layer(cv, box, ss=1, surface=True)
    shape = core.rrect(x0, yt, x1, yb, 7.0)
    core.soft_shadow(L, shape, .5, .8)
    L.fill(shape, mt["mid"])
    L.fill(_lower(shape, (yt + yb) / 2), mt["lo"])
    L.fill(core.rrect(x0 + 2 / 3, yt + 2 / 3, x1 - 2 / 3, yb - 2 / 3, 6.4), deep)
    L.commit()
    core.gif_keep(cv, deep)
    return {"face": deep, "box": box, "edge": yb}


def _lower(pts, ym):
    return core._below(pts, ym)


def over(cv, slot: dict, tok: dict, lose: bool) -> None:
    return None


def _cols(cv, lose: bool) -> dict:
    """绳的两股：称号色一浅一深。负场不跟着压灰（绳是这张卡的主角，色相要留住），只压暗一点。"""
    tw = RS.tokens(TID, False)
    a, b = tw["accent"], _mix(tw["accent"], tw["enamel"], .58)
    if lose:                                               # 只压浅的那一股：深的那一股再压就低于图形对比 3（对负场底色）
        a = _mix(a, DEEP, .14)
    return {"a": a, "b": b, "shade": _mix(DEEP, tw["enamel"], .22), "wrap": _mix(core.METAL["rose_gold"], WHITE, .25),
            "wrap_lo": _mix(core.METAL["rose_gold"], DEEP, .5)}


def header(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """页眉下沿就是绳（build 里和页边那一段一起画：它们是同一根）。这里只把页眉布的下沿收一道暗边，绳压在上面才有厚度。"""
    L = core.layer(cv, (0, core.H0 - 1.2, w, core.H0 + .2))
    L.fill(core.rect(core.FW, core.H0 - 1.0, w - core.FW, core.H0), _mix(RS.cloth_colors(TID, lose)["band"], DEEP, .45), .8)
    L.commit()


def _geo(cv, w: float) -> dict | None:
    slot = getattr(cv, "hero_slot", None)
    if not slot:
        return None
    a, xe, b, by = slot["bar"]
    lx, ys, R, r2 = ROPE["x"], ROPE["y"], ROPE["turn"], ROPE["turn2"]
    xr = w - core.FW - .2
    seam = [(xr, ys), (lx + R, ys)] + core.arc(lx + R, ys + R, R, -90, -180, 14)[1:]
    rows = getattr(cv, "team_rows", None) or []
    mate = partner_row(rows, slot["row"])
    ms = next((s for s in cv.row_slots if s["row"] is mate), None) if mate else None
    end = max(xe - 1.8, a + 2.0)
    g = {"slot": slot, "a": a, "xe": xe, "by": by, "lx": lx, "mate": None, "rank": str(slot["row"]["rank"]),
         "num": (ROPE["num"][0], slot["y"] + ROPE["num"][1])}
    if ms is None:
        pts = seam + [(lx, by - r2)] + core.arc(lx + r2, by - r2, r2, 180, 90, 12)[1:] + [(end, by)]
        g["main"] = Path(pts)
        cx, cy = lx + 6.4, by + ROPE["w"] / 2 + 1.6 + ROPE["loop"] + ROPE["loop_w"] / 2
        room = slot["y"] + slot["full"] - 2.5 - (cy + ROPE["loop"] + ROPE["loop_w"] / 2)
        g["loop"] = (cx, cy, ROPE["loop"]) if room >= 0 else None
        if g["loop"] is None:
            core.state(cv, "no_loop")
    else:
        # 搭档那一行是默认版式（短评和维度条之间放不下 6u 的绳）：绳拐进去，在名次底下打一个平结，系在他那根细绳评分条上
        ma, mxe, _mb, mby = ms["bar"]
        mby += MATE["dy"]
        kx = lx + MATE["knot"]
        pts = seam + [(lx, mby - r2)] + core.arc(lx + r2, mby - r2, r2, 180, 90, 12)[1:] + [(kx - 1.0, mby)]
        g["main"] = Path(pts)
        g["branch"] = Path([(kx + 3, by), (end, by)])
        g["stub"] = Path([(lx + 2.6, by), (kx - 3, by)])
        g["knots"] = [(kx, by), (kx, mby)]
        g["mate"] = {"slot": ms, "a": ma, "xe": kx + 6, "by": mby}
        g["loop"] = None
    # 弧长上的几个位置：评分条的数据起点（搭档：平结那里）；whips = 扎线的位置（数据起点、绳头 = 评分）
    P = g["main"]
    g["s_a"] = P.total - (end - a) if ms is None else P.total - 2.0
    g["whips"] = ((g["s_a"] + 1.4,) + ((P.total - 1.2,) if P.total - g["s_a"] > 7 else ())) if ms is None else ()
    return g


def _loop_path(cx: float, cy: float, r: float, pose: float = 0.0) -> Path:
    """绳圈：一圈闭合的绳（顶上被扎线收住）。pose > 0 = 被扯小（上沿不动，往上收）。"""
    rr = r * (1 - .3 * pose)
    cy2 = cy - (r - rr)
    return Path([(cx + rr * math.cos(math.radians(-90 + 360 * i / 40)), cy2 + rr * math.sin(math.radians(-90 + 360 * i / 40) + 0))
                 for i in range(41)])


def _draw(cv, img, origin: tuple, g: dict, cols: dict, tok: dict, pulse: float | None = None, pose: float = 0.0, tight: float = 0.0,
          only: tuple | None = None, parts: tuple = ("main", "bar", "loop", "knots")) -> None:
    """整根绳（静态图和动图的每一帧共用）。pulse = 张力走到主绳弧长的哪里（经过的一段被拉细、发亮）；pose = 绳圈被扯小
    多少；tight = 平结松开多少；only = 只重画主绳的这一段弧长。"""
    k = cv.k
    w = ROPE["w"]
    P = g["main"]
    half = ROPE["pulse"]

    def near(s):
        return 0.0 if pulse is None else max(0.0, 1 - abs(s - pulse) / half) ** 2
    kw = {"lit": (lambda s: .85 * near(s)), "swell": (lambda s: 1 - .2 * near(s)), "phase": 0.0} if pulse is not None else {}
    shade = _mix(tuple(cv.ground["base"]), DEEP, .6)
    if "main" in parts:
        art.rope_long(img, k, origin, P, w, cols, only=only, shadow=shade, **kw)
        # 评分条的数据起点和绳头各一道扎线（绳头的位置 = 评分）
        for s in g["whips"]:
            if only is None or only[0] - 6 <= s <= only[1] + 6:
                x, y = P.pt(s)
                L = Layer(img, k, (x - 5, y - 6, x + 5, y + 6), origin)
                art.whipping(L, P, s, w, cols["wrap"], cols["wrap_lo"], n=3, gap=1.2)
                L.commit()
    if g.get("branch") is not None and "bar" in parts:
        B = g["branch"]
        art.rope_long(img, k, origin, g["stub"], w, cols, shadow=shade)
        art.rope_long(img, k, origin, B, w, cols, shadow=shade)
        if B.total > 7:
            x, y = B.pt(B.total - 1.2)
            L = Layer(img, k, (x - 5, y - 6, x + 5, y + 6), origin)
            art.whipping(L, B, B.total - 1.2, w, cols["wrap"], cols["wrap_lo"], n=3, gap=1.2)
            L.commit()
    if g.get("loop") and "loop" in parts:
        cx, cy, r = g["loop"]
        lw = ROPE["loop_w"]
        L = Layer(img, k, (cx - r - lw - 1, cy - r - lw - 5, cx + r + lw + 2, cy + r + lw + 2), origin)
        lp = _loop_path(cx, cy, r, pose)
        art.rope(L, lp, lw, cols, shadow=shade, lit=.5 * pose)
        top = cy - r
        neck = Path([(cx, top - lw / 2 - 2.2), (cx, top + lw / 2 + .5)])
        art.rope(L, neck, lw * .9, cols, lit=.5 * pose)
        art.whipping(L, Path([(cx - 4, top - .2), (cx + 4, top - .2)]), 4.0, lw * 1.15, cols["wrap"], cols["wrap_lo"], n=3, gap=1.15)
        L.commit()
    if g.get("knots") and "knots" in parts:
        for i, (kx, ky) in enumerate(g["knots"]):
            r = ROPE["knot"]
            L = Layer(img, k, (kx - r * 1.4, ky - r * 1.1, kx + r * 1.4, ky + r * 1.2), origin)
            m, d = L.new()
            L.dot(d, kx + .5, ky + .8, r * .78)
            L.paint(m, shade, .5)
            art.knot(L, kx, ky, r, tok, pose=tight, cols=(cols["a"], _mix(cols["b"], WHITE, .08)), shade=cols["shade"])
            L.commit()


def build(cv, w: float, h: float, tok: dict, lose: bool):
    g = _geo(cv, w)
    if g is None:
        core.state(cv, "no_hero")
        return None
    cols = _cols(cv, lose)
    P = g["main"]
    W = ROPE["w"]
    # 没有绳的底：页眉那一条、页边那一条、评分条那一条（和搭档的），动图里每帧从这里切一块重画
    ys = ROPE["y"]
    ybot = (g["mate"] or g)["by"]
    stages = {"seam": core.Stage(cv, (core.FW, ys - W, w - core.FW, ys + ROPE["turn"] + W), h),
              "lane": core.Stage(cv, (g["lx"] - W, ys + ROPE["turn"] - 2, g["lx"] + ROPE["turn2"] + W + 26, ybot + W + 2), h),
              "bar": core.Stage(cv, (g["lx"], ybot - W - 1, (g["mate"] or g)["xe"] + 4, ybot + W + 2), h)}
    if g.get("loop"):
        cx, cy, r = g["loop"]
        lw = ROPE["loop_w"]
        stages["loop"] = core.Stage(cv, (cx - r - lw - 1, cy - r - lw - 5, cx + r + lw + 2, cy + r + lw + 2), h)
    if g["mate"]:
        stages["hbar"] = core.Stage(cv, (g["lx"] + 2, g["by"] - W - 1, g["xe"] + 4, g["by"] + W + 2), h)
    before = cv.img.crop(stages["seam"].px)
    _draw(cv, cv.img, (0, 0), g, cols, tok)
    reg = cv.img.crop(stages["seam"].px)
    core.mark_over(cv, reg, stages["seam"].origin(), before)
    cv.img.paste(reg, stages["seam"].px[:2])
    core.redraw(cv)
    with core.own_text():
        cv.text(g["num"][0], g["num"][1], g["rank"], 30, GOLD, "num", 600, "m")
    core.gif_keep(cv, cols["a"], cols["b"], cols["shade"], cols["wrap"], GOLD)
    cv.rope = g
    total = P.total
    lane_s0 = P.cum[1]                                   # 弧长：页眉直段的终点（左上角的弯从这里开始）

    def zone_of(s0: float, s1: float) -> list:
        out = []
        if s0 < lane_s0 + 14:
            out.append("seam")
        if s1 > lane_s0 + 6 and s0 < g["s_a"] - 12:
            out.append("lane")
        if s1 > g["s_a"] - 16:
            out.append("bar")
        return out

    def frame(zone: str, s0: float, s1: float, pulse, scale: int, pose: float = 0.0, tight: float = 0.0):
        st = stages[zone]
        pts = P.sub(max(0, s0), min(total, s1), 2.0)
        xs, ys_ = [p[0] for p in pts], [p[1] for p in pts]
        c = st.cut((min(xs) - W, min(ys_) - W, max(xs) + W + 1, max(ys_) + W + 1.5))
        if c is None:
            return None
        b0 = c.im.copy()
        _draw(cv, c.im, c.origin(), g, cols, tok, pulse=pulse, only=(s0 - 8, s1 + 8), parts=("main", "bar", "knots"), tight=tight)
        if zone == "seam":
            core.mark_over(cv, c.im, c.origin(), b0)
        return c.export(scale)

    def loop_frame(pose: float, scale: int):
        c = stages["loop"].cut()
        _draw(cv, c.im, c.origin(), g, cols, tok, pose=pose, parts=("main", "loop"), only=(g["s_a"] - 40, g["s_a"] + 4))
        return c.export(scale)

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        if kind == "m":
            travel = core.span(p, 0.0, .72)
            if 0 < travel < 1:
                pc = -ROPE["pulse"] + (total + 2 * ROPE["pulse"]) * travel
                s0, s1 = pc - ROPE["pulse"], pc + ROPE["pulse"]
                for z in zone_of(s0, s1):
                    fr = frame(z, max(0.0, s0), min(total, s1), pc, scale)
                    if fr:
                        out.append(fr)
            if g.get("loop") and p > .42:
                t = core.span(p, .42, 1.0)
                pose = core.ease(core.span(t, 0, .3)) * (1 - core.span(t, .3, 1.0)) + .35 * core.spring(core.span(t, .3, 1.0)) * (t > .3)
                out.append(loop_frame(max(-.15, min(1.0, pose)), scale))
            if g.get("knots") and p > .4:
                t = core.bump(p, .4, 1.0)
                for z, (kx, ky) in zip(("hbar", "bar"), g["knots"]):
                    c = stages[z].cut((kx - 8, ky - 7, kx + 8, ky + 7))
                    if c is not None:
                        _draw(cv, c.im, c.origin(), g, cols, tok, tight=t, parts=("main", "bar", "knots"), only=(g["s_a"] - 30, g["s_a"] + 6))
                        out.append(c.export(scale))
        else:
            b_ = core.bump(p, 0, 1)
            if g.get("loop"):
                out.append(loop_frame(.55 * b_, scale))
            elif g.get("knots"):
                for z, (kx, ky) in zip(("hbar", "bar"), g["knots"]):
                    c = stages[z].cut((kx - 8, ky - 7, kx + 8, ky + 7))
                    if c is not None:
                        _draw(cv, c.im, c.origin(), g, cols, tok, tight=.8 * b_, parts=("main", "bar", "knots"),
                              only=(g["s_a"] - 30, g["s_a"] + 6))
                        out.append(c.export(scale))
        return out
    return patches


def owns(cv) -> bool:
    g = getattr(cv, "ground", None)
    return bool(g and g["tid"] == TID)


def rope_passes(cv, r: dict) -> bool:
    """绳沿左页边经过这一行吗（画布主人到搭档之间的行，含搭档那一行）。行装饰在画的时候绳还没画：按行的先后算。"""
    g = getattr(cv, "ground", None)
    if not g or g["tid"] != TID:
        return False
    rows = getattr(cv, "team_rows", None) or []
    own = RS.owner_row(rows)
    mate = partner_row(rows, own)
    if not own or not mate:
        return False
    mine = [x for x in rows if x.get("mine", True)]
    i = next((n for n, x in enumerate(mine) if x is r), None)
    return i is not None and mine.index(own) < i <= mine.index(mate)


# ---------------------------------------------------------------- 不是第一名时自己那一行（D6）
def row_under(cv, slot: dict, tok: dict, lose: bool, mode: str) -> None:
    core.name_chip(cv, slot, tok, "eyelet")


def _mini(cv, img, origin: tuple, slot: dict, cols: dict, tok: dict, pose: float = 0.0) -> tuple:
    y = slot["y"] + slot["q"]["y_rank"] + 1.0
    cx, r, lw = ROPE["x"] - .2, 4.6, 3.0
    box = (cx - r - lw - 1, y - r - lw - 5, cx + r + lw + 2, y + r + lw + 2)
    L = Layer(img, cv.k, box, origin)
    art.rope(L, _loop_path(cx, y, r, pose), lw, cols, lit=.5 * pose)
    art.whipping(L, Path([(cx - 3, y - r - .1), (cx + 3, y - r - .1)]), 3.0, lw * 1.1, cols["wrap"], cols["wrap_lo"], n=2, gap=1.1)
    L.commit()
    return box


def row_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行装饰：评分条换成一根细的两股绳（绳头的扎线 = 评分）；完整版在左页边挂一个小绳圈（绳经过的行让给绳）。"""
    a, xe, b, sy = slot["bar"]
    core.clear_bar(cv, slot)
    cols = dict(_cols(cv, lose), shade=_mix(tuple(cv.face), DEEP, .6))
    w = MATE["cord"]
    end = max(xe - 1.0, a + 1.5)
    rows = getattr(cv, "team_rows", None) or []
    tied = owns(cv) and partner_row(rows, RS.owner_row(rows)) is slot["row"]       # 这一行是被绳系住的搭档：细绳从平结那里起
    P = Path([(ROPE["x"] + MATE["knot"] + 4.0 if tied else a, sy + MATE["dy"]), (end, sy + MATE["dy"])])
    art.rope_long(cv.img, cv.k, (0, 0), P, w, cols)
    if P.total > 6:
        L = core.layer(cv, (end - 5, sy - 4, end + 4, sy + 5))
        art.whipping(L, P, P.total - .9, w, cols["wrap"], cols["wrap_lo"], n=2, gap=1.1)
        L.commit()
    core.redraw(cv)
    core.gif_keep(cv, cols["a"], cols["b"])
    if mode != "full" or rope_passes(cv, slot["row"]):
        return None
    y = slot["y"] + slot["q"]["y_rank"] + 1.0
    stage = core.Stage(cv, (ROPE["x"] - 9, y - 13, ROPE["x"] + 10, y + 10))
    _mini(cv, cv.img, (0, 0), slot, cols, tok)
    core.redraw(cv)

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        _mini(cv, c.im, c.origin(), slot, cols, tok, .6 * core.bump(p, 0, 1))
        return [c.export(scale)]
    return fx


TITLE = core.Title(tid=TID, ground=GROUND, hero=hero, under=under, over=over, header=header, build=build, row_under=row_under,
                   row_deco=row_deco, motif=art.knot, plaque="eyelet", cap_ends=("l", "r"),
                   states=("full", "name_sm", "compact", "plaque_small", "no_loop", "no_hero"))
