"""灵魂羁绊（hf_twin_souls，羁绊 · 玫瑰金）——一根两股的搓绳把整张卡系起来。

页眉的接缝就是这根绳：从右端走到字标脚下，在左上角拐一个大弯，沿左页边垂到主角行，再拐进去成为这一行的评分条
（绳头扎线的位置 = 评分）。没有搭档（线上的默认状态）：拐弯处往下挂一个等人的大绳圈。有搭档（同队另一位灵魂羁绊
持有者）：绳不挂圈，继续沿页边垂到搭档那一行、拐进去成为他的评分条，两处各打一个平结。主角行垫在一块深色的圆角垫板上。
瞬间（约 2 秒）：一股张力从页眉右端顺着绳一路传到评分条的绳头（经过的那一长截被拉细、发亮，每帧走的比这一截短），
传到拐弯处绳圈被扯小又弹回（有搭档：两个结先后收紧）。"""
from __future__ import annotations

import math

from .. import charts
from .. import report_skin as RS
from . import art, core
from .core import DEEP, GOLD, WHITE, Layer, Path

TID = "hf_twin_souls"
_mix = RS._mix
GROUND = {"win": (.281, .084, 303.5), "lose": (.272, .044, 300.0)}
PANEL = {False: (14, 6, 20), True: (10, 8, 18)}
# 主角行的版式（几条基线由 core.hero_lines 按 21u 的名字排）：评分条 = 绳，绳连扎线的上沿比中线高 3.75u
GEO = {"three": core.hero_lines(14.0, True, 3.75, row_dy=5.5, dims_dy=5.0, dims_pad=3.0, gap=8.0),
       "two": core.hero_lines(14.0, False, 3.75, row_dy=5.5, dims_dy=5.0, dims_pad=3.0, gap=8.0)}
for _g in GEO.values():
    _g["row"] = _g["y_seam"] + _g.pop("row_dy")
# 绳：w = 绳粗；y = 页眉接缝的中线；turn / turn2 = 左上角和拐进评分条的弯的半径；loop = 等人的绳圈（中线半径）；
# knot = 平结的半宽；num = 名次数字的中心（x, 相对行顶 y）
ROPE = {"w": 6.4, "y": core.H0 - .6, "turn": 8.0, "turn2": 7.0, "loop": 9.4, "loop_w": 5.8, "knot": 5.0, "num": (27.0, 19.0),
        "x": core.LANE_X, "pulse": 120.0}
WRAP = (241, 234, 255)                                 # 扎线的浅藕色（OKLCH .95 / .03 / 300°）
# 评分条的槽（没上色的细绳）：w = 粗；mix = 两股各往绳的颜色里掺多少（其余是垫板色）；cap = 尽头那道扎线的亮度；min = 短于这么多不画
TRACK = {"w": 2.6, "mix": (.36, .30), "cap": .5, "min": 7.0}
# 不加高的版式（卡高到上限）：几条基线都和默认行一样、名字不放大（core.TIGHT）；6u 的绳落在短评和维度条之间
TIGHT = {"three": {"bar_dy": .9}, "two": {"bar_dy": 1.15}}
# 搭档那一行：dy = 细绳评分条比评分条槽低多少；free_dy = 没被系住的行装饰里低多少；knot = 平结中心离页边绳多远；cord = 细绳的粗
MATE = {"dy": .6, "free_dy": 1.0, "knot": 15.5, "cord": 3.4}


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
    core.panel_shadow(L, [shape], (x1 - 8, yb - 8), .5, .8)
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
    # 扎线：绳头的扎线标的是评分位置，就在金色维度条上面几 u —— 不用玫瑰金（离金色 ΔE .08，TEST3），用一根冷的浅藕色线
    # （色相离金色 140° 以上、ΔE ≥ .16），暗的一面往称号的深色里压
    return {"a": a, "b": b, "shade": _mix(DEEP, tw["enamel"], .22), "wrap": WRAP, "wrap_lo": _mix(tw["enamel"], DEEP, .4)}


def _track_cols(cols: dict, lose: bool) -> dict:
    """评分条的槽：一段没上色的细绳（两股都压进垫板的深色里，只比垫板亮一点）。"""
    face = PANEL[lose]
    return {"a": _mix(face, cols["a"], TRACK["mix"][0]), "b": _mix(face, cols["b"], TRACK["mix"][1]), "shade": face}


def _track(cv, g: dict, cols: dict, lose: bool, img=None, origin: tuple = (0, 0)) -> None:
    """评分条的槽（REVIEW3 2.2）：从绳头到满分位置接着一段没上色的细绳，尽头一道扎线——看得出这根条满格到哪里。
    画在绳之前（它是「没有绳的底」的一部分：动图里绳在它上面动，槽不动）。img = 画到别的小图上（试画，见 build）。"""
    b, by = g["slot"]["bar"][2], g["by"]
    x0 = g["end"] - 1.0
    if b - x0 < TRACK["min"]:
        return
    tc = _track_cols(cols, lose)
    P = Path([(x0, by), (b, by)])
    art.rope_long(cv.img if img is None else img, cv.k, origin, P, TRACK["w"], tc)
    L = Layer(cv.img if img is None else img, cv.k, (b - 5, by - 4, b + 3, by + 4), origin)
    art.whipping(L, P, P.total - 1.0, TRACK["w"], _mix(PANEL[lose], cols["wrap"], TRACK["cap"]), PANEL[lose], n=2, gap=1.1)
    L.commit()
    if img is None:
        core.redraw(cv)
        core.gif_keep(cv, tc["a"], tc["b"])


def header(cv, w: float, h: float, tok: dict, lose: bool) -> None:
    """页眉下沿就是绳（build 里和页边那一段一起画：它们是同一根）。这里只把页眉布的下沿收一道暗边，绳压在上面才有厚度。"""
    H0 = core.h0(cv)
    L = core.layer(cv, (0, H0 - 1.2, w, H0 + .2))
    L.fill(core.rect(core.FW, H0 - 1.0, w - core.FW, H0), _mix(RS.cloth_colors(TID, lose)["band"], DEEP, .45), .8)
    L.commit()


def _geo(cv, w: float, drop: float = 0.0, note: bool = True) -> dict | None:
    """主角行这根绳的几何。drop = 评分条那一截往下让多少（离短评的降部不够 1u 时，见 build）；note = 记替代状态。"""
    slot = getattr(cv, "hero_slot", None)
    if not slot:
        return None
    a, xe, b, by = slot["bar"]
    by += drop
    lx, ys, R, r2 = ROPE["x"], ROPE["y"] - core.H0 + core.h0(cv), ROPE["turn"], ROPE["turn2"]
    xr = w - core.FW - .2
    seam = [(xr, ys), (lx + R, ys)] + core.arc(lx + R, ys + R, R, -90, -180, 14)[1:]
    rows = getattr(cv, "team_rows", None) or []
    mate = partner_row(rows, slot["row"])
    ms = next((s for s in cv.row_slots if s["row"] is mate), None) if mate else None
    end = max(xe - 1.8, a + 2.0)
    g = {"slot": slot, "a": a, "xe": xe, "by": by, "lx": lx, "mate": None, "rank": str(slot["row"]["rank"]), "end": end,
         "num": (ROPE["num"][0], slot["y"] + ROPE["num"][1])}
    if ms is None:
        pts = seam + [(lx, by - r2)] + core.arc(lx + r2, by - r2, r2, 180, 90, 12)[1:] + [(end, by)]
        g["main"] = Path(pts)
        cx, cy = lx + 6.4, by + ROPE["w"] / 2 + 1.6 + ROPE["loop"] + ROPE["loop_w"] / 2
        room = slot["y"] + slot["full"] - 2.5 - (cy + ROPE["loop"] + ROPE["loop_w"] / 2)
        g["loop"] = (cx, cy, ROPE["loop"]) if room >= 0 else None
        if g["loop"] is None and note:
            core.state(cv, "no_loop")
    else:
        # 搭档那一行是默认版式（短评和维度条之间放不下 6u 的绳）：绳拐进去，在名次底下打一个平结，系在他那根细绳评分条上
        ma, mxe, _mb, mby = ms["bar"]
        mby += MATE["dy"] + ms.get("cord_dy", 0.0)       # 搭档那一行的细绳为了让开短评往下让过（_cord_drop）：平结跟着它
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
          only: tuple | None = None, parts: tuple = ("main", "bar", "loop", "knots"), clip: bool | None = None) -> None:
    """整根绳（静态图和动图的每一帧共用）。pulse = 张力走到主绳弧长的哪里（经过的一段被拉细、发亮）；pose = 绳圈被扯小
    多少；tight = 平结松开多少；only = 只重画主绳的这一段弧长；clip = 长绳只画落在 img 里的那一截（art.rope_long；试画用）。"""
    k = cv.k
    w = ROPE["w"]
    P = g["main"]
    half = ROPE["pulse"]

    def near(s):                                           # 张力段：中间一长截是满的，两头各 40 % 缓缓收掉（软边）
        return 0.0 if pulse is None else core.ease(min(1.0, max(0.0, 1 - abs(s - pulse) / half) / .4))
    kw = {"lit": (lambda s: .9 * near(s)), "swell": (lambda s: 1 - .22 * near(s)), "phase": 0.0} if pulse is not None else {}
    shade = _mix(tuple(cv.ground["base"]), DEEP, .6)
    if "main" in parts:
        art.rope_long(img, k, origin, P, w, cols, only=only, shadow=shade, clip=clip, **kw)
        # 评分条的数据起点和绳头各一道扎线（绳头的位置 = 评分）
        for s in g["whips"]:
            if only is None or only[0] - 6 <= s <= only[1] + 6:
                x, y = P.pt(s)
                L = Layer(img, k, (x - 5, y - 6, x + 5, y + 6), origin)
                art.whipping(L, P, s, w, cols["wrap"], cols["wrap_lo"], n=3, gap=1.2)
                L.commit()
    if g.get("branch") is not None and "bar" in parts:
        B = g["branch"]
        art.rope_long(img, k, origin, g["stub"], w, cols, shadow=shade, clip=clip)
        art.rope_long(img, k, origin, B, w, cols, shadow=shade, clip=clip)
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
    cols = _cols(cv, lose)
    g = _geo(cv, w, note=False)
    if g is None:
        core.state(cv, "no_hero")
        return None
    # 评分条那一截（数据起点 / 绳头的扎线、槽）离这一行短评的降部 ≥ 1u：先在一小块拷贝上试画，不够才往下让（绝大多数卡 0）
    b, by = g["slot"]["bar"][2], g["by"]

    def trial(img, origin, dy):
        g2 = _geo(cv, w, dy, note=False)
        _track(cv, g2, cols, lose, img, origin)
        _draw(cv, img, origin, g2, cols, tok, parts=("main", "bar", "knots"), clip=True)
    g = _geo(cv, w, core.cm_drop(cv, g["slot"], (g["lx"] - 6, by - 9, b + 6, by + 8 + core.CM_MOST), trial))
    P = g["main"]
    W = ROPE["w"]
    _track(cv, g, cols, lose)
    # 没有绳的底：页眉那一条、页边那一条、评分条那一条（和搭档的），动图里每帧从这里切一块重画
    ys = ROPE["y"] - core.H0 + core.h0(cv)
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
    _draw(cv, cv.img, (0, 0), g, cols, tok, parts=("main", "bar", "knots"))
    if g.get("loop"):                                      # 有绳、还没有绳圈的底：张力不在跟前时绳圈那几帧只重画绳圈
        stages["loop0"] = core.Stage(cv, stages["loop"].box, h)
        _draw(cv, cv.img, (0, 0), g, cols, tok, parts=("loop",))
    reg = cv.img.crop(stages["seam"].px)
    core.mark_over(cv, reg, stages["seam"].origin(), before)
    cv.img.paste(reg, stages["seam"].px[:2])
    core.redraw(cv)
    with core.own_text():
        cv.text(g["num"][0], g["num"][1], g["rank"], 30, GOLD, "num", 600, "m")
    core.gif_keep(cv, cols["a"], cols["b"], cols["shade"], cols["wrap"], GOLD)
    cv.rope = g
    total = P.total
    # 主绳按弧长分给三块底：页眉直段连左上角的弯 / 页边那一段连拐进评分条的弯 / 评分条的直段。一帧里张力段搭到哪几块就
    # 重画哪几块；每一块只按「落在它自己那一段弧长里的点」定范围（张力段比一块长时，别的块上的点不能把这一块撑大：
    # 撑大出去的地方没有重画绳，会缺一截）
    n1 = 15                                              # 路径上的点：0–1 页眉直段，1–15 左上角的弯，16 页边直段的终点，之后是下面的弯
    zones = {"seam": (0.0, P.cum[n1]), "lane": (P.cum[n1] - 3.0, P.cum[-2]), "bar": (P.cum[-2] - 1.0, total)}
    num_box = (g["num"][0] - 8, g["num"][1] - 13, g["num"][0] + 8, g["num"][1] + 13)

    def zone_of(s0: float, s1: float) -> list:
        return [z for z, (za, zb) in zones.items() if s1 > za and s0 < zb]

    def frame(zone: str, s0: float, s1: float, pulse, scale: int, pose: float = 0.0, tight: float = 0.0):
        st = stages[zone]
        za, zb = zones[zone]
        pts = P.sub(max(za, s0), min(zb, s1), 2.0)
        if len(pts) < 2:
            return None
        xs, ys_ = [p[0] for p in pts], [p[1] for p in pts]
        c = st.cut((min(xs) - W, min(ys_) - W, max(xs) + W + 1, max(ys_) + W + 1.5))
        if c is None:
            return None
        b0 = c.im.copy()
        # 这一块里只有它自己那一段弧长上的绳。两头多带 26u：切块比这一段的包围盒四周大出约 10u，拐弯处弧长上再往前
        # 20u 的绳也会落进切块的角里
        _draw(cv, c.im, c.origin(), g, cols, tok, pulse=pulse, pose=pose, only=(max(za, s0) - 26, min(zb, s1) + 26),
              parts=("main", "bar", "loop", "knots"), tight=tight)
        if zone in ("seam", "lane"):                       # 字标的脚压在绳上（左上角的弯也够得着）
            core.mark_over(cv, c.im, c.origin(), b0)
        if c.g[0] < num_box[2] and c.g[2] > num_box[0] and c.g[1] < num_box[3] and c.g[3] > num_box[1]:      # 名次是画在绳之后的
            core.text_on(c.im, cv, c.origin(), g["num"][0], g["num"][1], g["rank"], 30, GOLD)
        return c.export(scale)

    def loop_frame(pose: float, scale: int, pulse=None):
        if pulse is None or abs(pulse - g["s_a"]) > ROPE["pulse"] + 44:      # 张力没搭到这一块：绳不用重画
            c = stages["loop0"].cut()
            _draw(cv, c.im, c.origin(), g, cols, tok, pose=pose, parts=("loop",))
            return c.export(scale)
        c = stages["loop"].cut()
        _draw(cv, c.im, c.origin(), g, cols, tok, pulse=pulse, pose=pose, parts=("main", "bar", "loop"), only=(g["s_a"] - 40, g["s_a"] + 40))
        return c.export(scale)

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        if kind == "m":
            # 一股张力从页眉右端顺着绳一路传到评分条的绳头（张力段长 2 × pulse，每帧走的比它短：读成「走」不是「闪」）；
            # 传到拐弯处，绳圈被扯小、弹回（有搭档：两个结先后收紧）
            travel = core.span(p, 0.0, .76)
            pose, pc = 0.0, None
            if g.get("loop") and p > .5:
                t = core.span(p, .5, 1.0)
                pose = core.ease(core.span(t, 0, .3)) * (1 - core.span(t, .3, 1.0)) + .35 * core.spring(core.span(t, .3, 1.0)) * (t > .3)
                pose = max(-.15, min(1.0, pose))
            if 0 < travel < 1:
                pc = -ROPE["pulse"] + (total + 2 * ROPE["pulse"]) * travel
                s0, s1 = pc - ROPE["pulse"], pc + ROPE["pulse"]
                for z in zone_of(s0, s1):
                    fr = frame(z, max(0.0, s0), min(total, s1), pc, scale, pose)
                    if fr:
                        out.append(fr)
            if g.get("loop") and p > .5:
                out.append(loop_frame(pose, scale, pc))
            if g.get("knots") and p > .46:
                t = core.bump(p, .46, 1.0)
                for z, (kx, ky) in zip(("hbar", "bar"), g["knots"]):
                    c = stages[z].cut((kx - 8, ky - 7, kx + 8, ky + 7))
                    if c is not None:
                        _draw(cv, c.im, c.origin(), g, cols, tok, tight=t, parts=("main", "bar", "knots"), only=(g["s_a"] - 30, g["s_a"] + 6))
                        out.append(c.export(scale))
        else:
            b_ = core.swell(p)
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


HEAD = {"len": 14.0, "lit": .55}                       # 行装饰的小动效：绳头这么长的一截亮一下（最亮处提亮多少）


def _head(cv, img, origin: tuple, P: Path, w: float, cols: dict, pose: float | None = None) -> None:
    """行装饰里绳的起头那一道扎线（静态图和行内小动效共用）。pose 不是 None = 动图的一帧：底里还没有绳，先把起头这一截
    绳画上（和整根画出来逐像素相同），从绳头起亮一下。"""
    if pose is not None:
        n = HEAD["len"]
        art.rope_long(img, cv.k, origin, P, w, cols, only=(0.0, n + 8.0), lit=lambda s_: HEAD["lit"] * pose * max(0.0, 1 - s_ / n))
    x, y = P.pt(0.0)
    L = Layer(img, cv.k, (x - 3, y - 4, x + 5, y + 5), origin)
    art.whipping(L, P, 1.2, w, cols["wrap"], cols["wrap_lo"], n=2, gap=1.1)
    L.commit()


def _cord(cv, img, origin: tuple, P: Path, w: float, cols: dict, head: bool) -> None:
    """行装饰 / 行模块的细绳评分条：绳、绳头一道扎线（= 评分），head = 起头也扎一道。"""
    art.rope_long(img, cv.k, origin, P, w, cols)
    if P.total > 6:
        end, by = P.pts[-1]
        L = Layer(img, cv.k, (end - 5, by - 4, end + 4, by + 5), origin)
        art.whipping(L, P, P.total - .9, w, cols["wrap"], cols["wrap_lo"], n=2, gap=1.1)
        L.commit()
    if head:
        _head(cv, img, origin, P, w, cols)


def _cord_drop(cv, slot: dict, x0: float, end: float, by: float, w: float, cols: dict, head: bool) -> float:
    """细绳评分条要往下让多少才离这一行短评的降部 ≥ 1u（core.cm_drop；绝大多数行 0）。让了的记在 slot["cord_dy"]：
    搭档那一行的绳要对着主角行的平结（_geo 按它找平结的位置）。"""
    def paint(img, origin, dy):
        _cord(cv, img, origin, Path([(x0, by + dy), (end, by + dy)]), w, cols, head)
    dy = core.cm_drop(cv, slot, (min(x0, slot["bar"][0]) - 6, by - 9, max(end, slot["bar"][2]) + 6, by + 6 + core.CM_MOST), paint)
    slot["cord_dy"] = dy
    return dy


def row_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行装饰：评分条换成一根细的两股绳（绳头的扎线 = 评分），完整版起头也扎一道。第 3–5 轮完整版在左页边还挂一个小绳圈
    （外径 12u）：盲测里它挤在卡的左缘、291 px 宽里只有 6 px，认不出是什么——去掉了，页边空着；行内小动效改成绳的起头
    那一截亮一下。"""
    a, xe, b, sy = slot["bar"]
    core.clear_bar(cv, slot)
    cols = dict(_cols(cv, lose), shade=_mix(tuple(cv.face), DEEP, .6))
    w = MATE["cord"]
    end = max(xe - 1.0, a + 1.5)
    rows = getattr(cv, "team_rows", None) or []
    tied = owns(cv) and partner_row(rows, RS.owner_row(rows)) is slot["row"]       # 这一行是被绳系住的搭档：细绳从平结那里起
    # 没被系住的行：绳再低一点（扎线比绳心高 2.25u，带降部的英文短评离它要 ≥ 1u）；搭档那一行的绳对着平结，不动
    by = sy + (MATE["dy"] if tied else MATE["free_dy"])
    x0 = ROPE["x"] + MATE["knot"] + 4.0 if tied else a
    head = mode != "quiet" and not tied and Path([(x0, by), (end, by)]).total > HEAD["len"] + 12   # 绳太短（评分很低）：起头和绳头的扎线挤在一起，不画
    by += _cord_drop(cv, slot, x0, end, by, w, cols, head)
    P = Path([(x0, by), (end, by)])
    stage = core.row_stage(cv, (a - 3, by - 5, a + HEAD["len"] + 4, by + 6)) if head and mode == "full" and not rope_passes(cv, slot["row"]) else None
    _cord(cv, cv.img, (0, 0), P, w, cols, head)
    core.redraw(cv)
    core.gif_keep(cv, cols["a"], cols["b"])
    if stage is None:
        return None

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        _head(cv, c.im, c.origin(), P, w, cols, core.bump(p, 0, 1))
        return [c.export(scale)]
    return fx


# ---------------------------------------------------------------- 行模块（变体 B）
# 三个称号同一种构成（6b）：一枚名次牌（名次数字坐在里面）+ 名字底下的底托（和行装饰同一枚，不超过名字那一截）+ 本族的
# 评分条。第 5–6 轮这里是一整条深色垫板、绳从左页边的绳眼垂下来沿垫板的左边和下边包住整行——盲测 0 / 6：所有人第一眼
# 落在这一行而不是第一名，点名的就是垫板和包边的绳。现在没有垫板、没有页边那一竖和绳圈：
#   名次牌 = 一枚深色的圆角吊牌（玫瑰金细边），名次在里面，牌脚横着一小段两股绳、中间扎一道线；
#   评分条 = 一段两股绳（长度 = 评分），起头和绳头各扎一道线；槽是一道细线。
# 评分条的绳和行装饰是同一根（MATE["cord"] 粗、低 MATE["free_dy"]：盲测里没人说行装饰的绳挤；第 5–6 轮行模块的绳粗
# 3.8u、低 1.9u，「紧贴短评下面、压向下面第一行维度条」）；track = 槽往绳的颜色里掺多少；
# tag = 吊牌的 (左缘, 右缘, 上沿相对行顶, 下沿相对行顶)，r = 圆角，edge = 细边的 (宽, 往玫瑰金里掺多少)；
# num = 名次的中线（相对行顶；默认行是 18u，往上让 3u 给牌脚的绳）；tie = 牌脚那段绳的 (中线相对行顶, 绳粗, 离牌的左右缘)；
# face / deep = 吊牌的底色（底色往 face 里掺 deep：比卡底深，名次数字在上面的对比比默认行高）
OWN = {"face": {False: (8, 3, 12), True: (6, 5, 11)}, "deep": .7, "track": .34,
       "tag": (16.2, 32.8, 3.4, 30.4), "r": 3.2, "edge": (.6, .62), "num": 14.2, "tie": (26.6, 2.6, 2.2)}


def own_face(ground: tuple, lose: bool) -> tuple:
    """行模块里名次吊牌的底色：跟着它压着的底走（默认卡的藏青、别人的钻石画布的底）。"""
    return _mix(tuple(ground)[:3], OWN["face"][lose], OWN["deep"])


def own_geo(cv, r: dict, q: dict) -> dict:
    q.update(bar=False, rank=False)                        # 评分条是绳；名次在吊牌里（颜色和别的行一样）
    return q


def _tag_box(slot: dict) -> tuple:
    x0, x1, t, b = OWN["tag"]
    return x0, slot["y"] + t, x1, slot["y"] + min(b, slot["q"]["y2"] + 5.5)


def own_under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    """字底下的两件：名字的底托（同行装饰）和名次吊牌的牌面。没有整条的面：这一行的字仍按卡的底色预混。"""
    face = tuple(cv.face)
    chip = core.name_chip(cv, slot, tok, "eyelet")
    x0, yt, x1, yb = _tag_box(slot)
    deep, mt = own_face(face, lose), core.metal(TID, lose)
    e, mix = OWN["edge"]
    L = core.layer(cv, (x0 - 1, yt - 1, x1 + 1.5, yb + 2), surface=True)
    shape = core.rrect(x0, yt, x1, yb, OWN["r"])
    core.soft_shadow(L, shape, .4, .6)
    L.fill(shape, _mix(deep, mt["mid"], mix))
    L.fill(core.rrect(x0 + e, yt + e, x1 - e, yb - e, OWN["r"] - e), deep)
    L.commit()
    core.redraw(cv)
    core.gif_keep(cv, deep)
    box = (min(x0 - 1, chip[0] - 1), min(yt, chip[1]) - 1, max(x1, chip[2]) + 1.5, max(yb, chip[3]) + 2)
    return {"face": face, "dims_face": face, "box": box, "band": (x0, yt, x1, yb)}


def _tie(cv, img, origin: tuple, slot: dict, cols: dict, ink: tuple, pose: float | None = None) -> None:
    """吊牌上后画的部分：牌脚的一小段两股绳（中间扎一道线）和名次数字。pose 不是 None = 动图的一帧：绳亮一下。"""
    x0, _yt, x1, yb = _tag_box(slot)
    cy, w, inset = OWN["tie"]
    y = min(slot["y"] + cy, yb - w / 2 - 1.6)
    P = Path([(x0 + inset, y), (x1 - inset, y)])
    L = Layer(img, cv.k, (x0, y - w, x1, y + w), origin)
    art.rope(L, P, w, cols, lit=.6 * (pose or 0.0))
    art.whipping(L, P, P.total / 2, w, cols["wrap"], cols["wrap_lo"], n=2, gap=1.0)
    L.commit()
    if pose is None:
        core.text_on(img, cv, origin, (x0 + x1) / 2, slot["y"] + OWN["num"], str(slot["row"]["rank"]), charts.S["wide"]["md"], ink)


def own_deco(cv, slot: dict, tok: dict, lose: bool, mode: str):
    """行模块里字画完以后的部分：槽 + 绳（绳头的扎线 = 评分，起头也扎一道）+ 吊牌上的名次和牌脚的绳。搭档那一行的绳仍从
    平结起。返回行内小动效（牌脚的绳亮一下）——它不在左页边，页边被占着（铂金的家族边带）时照样有。"""
    a, xe, b, sy = slot["bar"]
    face = tuple(cv.face)
    cols = dict(_cols(cv, lose), shade=_mix(face, DEEP, .6))
    rows = getattr(cv, "team_rows", None) or []
    tied = owns(cv) and partner_row(rows, RS.owner_row(rows)) is slot["row"]
    # 和行装饰同一根绳、同一个位置（扎线离带降部的英文短评 ≥ 1u）；搭档那一行的绳要对着平结
    w, by = MATE["cord"], sy + (MATE["dy"] if tied else MATE["free_dy"])
    end = max(xe - 1.0, a + 1.5)
    x0 = ROPE["x"] + MATE["knot"] + 4.0 if tied else a
    head = not tied and Path([(x0, by), (end, by)]).total > HEAD["len"] + 12     # 绳太短（评分很低）：起头和绳头的扎线挤在一起，不画
    by += _cord_drop(cv, slot, x0, end, by, w, cols, head)
    cv.line(a, by, b, by, _mix(face, cols["a"], OWN["track"]), 1)
    P = Path([(x0, by), (end, by)])
    _cord(cv, cv.img, (0, 0), P, w, cols, head)
    core.redraw(cv)
    core.gif_keep(cv, cols["a"], cols["b"])
    ink = tuple(cv.c("text2"))[:3]                         # 名次数字的颜色和别的行一样（吊牌是给它垫的底）
    x0, _yt, x1, yb = _tag_box(slot)
    cy, tw, _inset = OWN["tie"]
    stage = None if tied else core.row_stage(cv, (x0, min(slot["y"] + cy, yb - tw / 2 - 1.6) - tw, x1, yb))
    tcols = dict(cols, shade=_mix(own_face(face, lose), DEEP, .6))
    _tie(cv, cv.img, (0, 0), slot, tcols, ink)
    core.redraw(cv)
    if stage is None:
        return None

    def fx(p: float, scale: int) -> list:
        c = stage.cut()
        _tie(cv, c.im, c.origin(), slot, tcols, ink, core.bump(p, 0, 1))
        return [c.export(scale)]
    return fx


TITLE = core.Title(tid=TID, ground=GROUND, hero=hero, under=under, over=over, header=header, build=build, row_under=row_under,
                   row_deco=row_deco, motif=art.knot, plaque="eyelet", cap_ends=("l", "r"), lane=rope_passes,
                   own=core.Own(geo=own_geo, under=own_under, deco=own_deco),
                   states=("full", "name_sm", "compact", "plaque_small", "no_loop", "no_hero"))
