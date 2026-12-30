"""铂金 / 钻石战报基座（名人堂 ③ 期第 3 轮；规格 seamstress-design/hof-report-skins/phase3/base/BASE.md）。

一张卡分成几个区：页眉（Z1）、称号名牌（Z2）、主角行（Z3）、左页边（Z4）、其余排名行（Z5）、右栏（Z6）、卡底（Z7）、
外框（Z8）、数据区底色（Z9）。铂金只动 Z1 的接缝、Z2 的胶囊冲孔和 Z4 的一条窄边带；钻石把 Z1–Z4、Z7–Z9 都重裁，
主角行是称号自己的版式模块。charts / report_skin 只调本文件里的入口；每个称号的画法在同目录各自的文件里，登记在
CANVAS（钻石）和 PLATINUM（铂金基座的两个家族件）——加一个钻石称号 = 加一个 <称号 id>.py（里面一个 TITLE）+
title_visual.DIAMOND 里一行；本文件里不出现任何称号的名字。

开关：ENABLED（默认关）。关着时本包的任何画法都不进出图，和 main 逐字节相同（tests/test_report_diamond.py）。
范围：只有 Discord 横版整卡（维度条版、带结果字标、非斗魂）；竖版、本机小窗、斗魂仍是原来的画法。
"""
from __future__ import annotations

import contextlib
import logging
import threading
import time

from .. import charts
from .. import report_skin as RS
from .. import title_visual as V
from . import art, core
from .core import (DEEP, FRAME, FW, GOLD, GOLD_NEAR, H0, LANE, LANE_X, METAL, PANEL_X, SIG, WHITE, Layer, Moment, Path,  # noqa: F401
                   delta_e, gold_like, grey, ground_base, metal, moment, row_colors)

ENABLED = False


def enabled() -> bool:
    """钻石层 / 铂金基座现在画不画：开关开着，并且不在「按开关关着再出一遍」的那一段里（core.suspended）。"""
    return bool(ENABLED) and not core._SUSPEND.get()


from . import metric, platinum  # noqa: E402, F401

# 钻石画布的注册表：称号 id → core.Title。登记两处：title_visual.DIAMOND 里一行，画法在同目录的 <称号 id>.py（模块里的 TITLE），
# 并且**在下面这条 import 里写出名字**。必须是写死的 import，不能按 id 算出模块名再 importlib：PyInstaller 的静态分析看不到
# 算出来的名字，打包后的桌面软件里那几个文件不会进包，整个包就导不进来（桌面端静默按铂金画法出图，只有云端画钻石）。
# 有测试钉住：DIAMOND 里的每个 id 都要出现在这条 import 里（test_every_diamond_module_is_a_static_import）。
# 哪个文件导不进来 = 整个包导不进来（调用方按铂金画法出图）。PILOT = 现在画钻石画布的称号
from . import hf_couture, hf_dragon_robe, hf_twin_souls  # noqa: E402, F401
# 宗师画布（title_visual.GRANDMASTER）同一个注册表、同样写死 import：整张卡自己画（Title.paint_ground / paint_canvas）
from . import hf_fleece  # noqa: E402, F401

CANVAS = {tid: globals()[tid].TITLE for tid in (*V.DIAMOND, *V.GRANDMASTER)}      # 上面那两条 import 把模块放进了这个包的名字空间；漏写 → KeyError
PILOT = tuple(CANVAS)
# 铂金基座：称号 id → platinum.Base（两个家族件：胶囊冲孔 + 左页边的家族边带）
PLATINUM = platinum.BASE
LEGEND_MIN = 4.6                                     # 雷达图例上没轮到的名次数字对底色的对比度下限（字 ≥ 4.5，留一点余量）
ROW = {"quiet_at": 3}                                # 一张卡上 ≥ 3 行带行装饰（不算主角行）→ 都降成安静版（只留评分条）
# 不是第一名的钻石持有者自己那一行用哪一种做法（一处开关；等 owner 挑）：
#   "A" = 行装饰：名字底托 + 本族的评分条（起头一个本族的小件；第 3–5 轮左页边那枚小记号盲测里认不出，6b 去掉了）；
#   "B" = 行模块：A 的基础上名次坐在本族的一枚名次牌里（旗 / 吊牌 / 补子）、评分条粗一档（core.Own；不加高、字号不变）。
#         第 5–6 轮 B 是「信息带底下一整块面」，盲测里它把第一眼从第一名拉走——6b 起没有整条的面，只剩几件小东西。
# 两种做法在 ≥ ROW["quiet_at"] 行带装饰时都降成同一个安静版。
# OWN_ROW = 全局默认；OWN_ROW_BY_TITLE = 按称号各选各的（称号 id → "A" / "B"）：表里有的称号用表里的，没有的用全局默认
# （盲测的线是「没过的那个称号退回 A」——只挑其中一两个称号用 B 时填这张表，不用改结构）。
OWN_ROW = "A"
OWN_ROW_BY_TITLE: dict[str, str] = {}
# 称号名牌（页眉里称号名的显示级处理，D1）：h = 牌高；u = 字号（放不下退到第二个）；slot = 左端母题位；gap = 牌左缘到信息条
PLAQUE = {"h": 30.0, "u": (21, 15), "pad": 9.0, "slot": 27.0, "gap": 12.0, "max_w": 172.0, "edge": 1.0}


def whole_card(tid: str | None) -> bool:
    """这个称号的画布是不是整张卡自己画（宗师：不铺页眉布、不画名牌和金属框）。"""
    spec = CANVAS.get(tid)
    return bool(spec and spec.paint_canvas)


def owns_canvas(cv, r: dict) -> bool:
    """这一行是不是这张钻石画布的主人（画布跟他的称号走；主人 = 本队第一名）。"""
    g = getattr(cv, "ground", None)
    return bool(g and g["tid"] == r.get("fame") and RS.owner_row(getattr(cv, "team_rows", None) or []) is r)


def owner_on_top(cv, tid: str) -> bool:
    """这张钻石画布能不能画：页眉的构造一直垂到主角行的称号（Title.top：峡谷之星的奖旗），主角行必须是本队的第一行。
    第一行没计分、第二行才是主人时（线上的行序 team_order_key 把没计分的排在最后，碰不到）旗会盖住第一行名次位置的「–」
    （HARDENING F4）→ 不画，按原来的铂金画法。别的称号不受影响。"""
    if not CANVAS[tid].top:
        return True
    mine = [r for r in (getattr(cv, "team_rows", None) or []) if r.get("mine", True)]
    return bool(mine) and RS.owner_row(mine) is mine[0]


def motif_of(tid: str):
    return CANVAS[tid].motif


def legend_dim(base: tuple) -> float | None:
    """这块底上，雷达图例里没轮到的名次数字压到几成（默认 .5）。压一半就够 LEGEND_MIN → None（不动）。"""
    text = charts._rgb(charts.S["text"])[:3]
    dim = next((t / 100 for t in range(50, 101, 2) if V.contrast(charts._mix(text, t / 100, base)[:3], base) >= LEGEND_MIN), 1.0)
    return None if dim == .5 else dim


# ---------------------------------------------------------------- Z9 底色
def ground(cv, tid: str, lose: bool) -> float:
    """数据区底色（页眉以下整张画布平涂；D5：明度和默认卡不同）+ 之后所有半透明线 / 面都按它预混（cv.face）；记下雷达
    小画布怎么铺同一块底、主人那一格图例上的记号、卡底要不要多留一截。返回页眉里要给称号名牌让出的宽度。"""
    spec = CANVAS[tid]
    if spec.paint_ground is not None:                     # 宗师：整张卡自己铺（页眉也是它的），之后的约定同钻石
        _paint_acquire(tid)                               # 同一时间只画一张宗师卡（排队；canvas() 画完卡底放开）
        cv.ground = {"tid": tid, "lose": lose, "base": None, "spec": spec}
        cv.paint_t0 = time.monotonic()                    # 宗师画布的耗时从轮到它算起（排队的时间不算；canvas() 里按 PAINT_BUDGET 查）
        try:
            reserve = spec.paint_ground(cv, lose)
        except BaseException:
            paint_release()                               # 铺底就出错：这张卡走退路，不占着队
            raise
        cv.ground["base"] = tuple(cv.face)
        cv.legend_dim = legend_dim(tuple(cv.face))
        cv.foot = spec.foot(cv) if spec.foot else 0
        cv.diamond_layers = True
        cv.row_fx = []
        core.state(cv, "full")
        core.gif_keep(cv, tuple(cv.face))
        return reserve
    base = ground_base(spec, lose)
    k = cv.k
    cv.img.paste(base + (255,), (0, round(core.h0(cv) * k), cv.img.width, cv.img.height))
    cv.face = base
    tok = RS.tokens(tid, lose)

    # 雷达图例上没轮到的名次数字是「正文色压一半」：底比默认卡亮的画布上会掉到 4.5 以下（TEST3：峡谷之星胜场 4.42）→
    # 这张画布上少压一点，压到刚好过线（留一点余量）；本来就过线的画布不动（None）
    dim = legend_dim(base)
    cv.legend_dim = dim

    marks: dict = {}

    def mark(c, rows, lx0: float, ly: float, cw: float) -> None:
        own = next((i for i, r in enumerate(rows[:5]) if r.get("scored")), None)
        if own is None or rows[own].get("fame") != tid:
            return
        x, y, r_ = lx0 + own * cw + 17.0, ly + 10.0, 4.6
        L = Layer(c.img, c.k, (x - 7, y - 7, x + 7, y + 7))
        # 动图里雷达每个状态都要重画这枚记号，画出来每次都一样：记下「画之前 → 画之后」，底没变就直接贴
        key = (c.k, L.px, L.region.tobytes())
        done = marks.get(key)
        if done is None:
            spec.motif(L, x, y, r_, tok)
            done = marks[key] = L.region.copy()
        else:
            L.region = done
        L.commit()
        core.redraw(c)

    def patch(sub, x0: float, y0: float) -> None:        # charts._radar_state：动图逐帧重画雷达的小画布（整块在数据区，平涂）
        sub.img.paste(base + (255,), (0, 0, sub.img.width, sub.img.height))
        sub.face = base
        sub.radar_mark = mark
        sub.legend_dim = dim
    cv.radar_mark = mark
    cv.ground_patch = patch
    cv.ground_key = ("diamond", tid, lose, base)
    cv.ground = {"tid": tid, "lose": lose, "base": base, "spec": spec}
    cv.foot = spec.foot(cv) if spec.foot else 0
    cv.diamond_layers = True
    cv.row_fx = []
    core.state(cv, "full")
    core.gif_keep(cv, base)
    # 雷达里没轮到的那几个人的身份色（压到底色上的那一档）：和排名行的色条对应的数据记号，动图的调色板里各留一格
    # （不留：紫色那一位在两张钻石底上会偏成灰紫 / 灰蓝，TEST3 非阻塞 9）
    rest = {charts.S["wide"]["dims"]["radar"]["rest_mix"], .7}
    core.gif_keep(cv, *(charts._mix(charts._rgb(charts.S[p]), t, base)[:3] for p in ("p1", "p2", "p3", "p4", "p5") for t in sorted(rest)))
    return plaque_size(cv, tid)[0] + PLAQUE["gap"]


# ---------------------------------------------------------------- Z2 称号名牌
def plaque_size(cv, tid: str) -> tuple:
    """(宽, 称号名, 族字体, 字号)：左端母题位 + 字 + 两端留白。字先按 21u 排，整枚超过 max_w（长英文名）→ 15u。"""
    name = RS._title_name(tid, getattr(cv, "lang", "zh"))
    face = RS._face_for(cv, tid, name, 1)
    out = None
    for u in PLAQUE["u"]:
        tw = (face or cv.ty).width(name, u)
        out = (PLAQUE["slot"] + tw + PLAQUE["pad"] * 1.6, name, face, u)
        if out[0] <= PLAQUE["max_w"]:
            break
    return out


def plaque_box(cv, tid: str) -> tuple:
    w = plaque_size(cv, tid)[0]
    at = getattr(cv, "plaque_at", None)              # 版式另给的名牌左上角（u；[refresh r3] 拼旗：挂在舞台布左上）
    if at is not None:
        return at[0], at[1], at[0] + w, at[1] + PLAQUE["h"]
    x1 = charts.S["wide"]["margin"][1]
    cy = core.h0(cv) / 2
    return x1 - w, cy - PLAQUE["h"] / 2, x1, cy + PLAQUE["h"] / 2


def plaque(cv, tid: str, tok: dict, lose: bool) -> None:
    """称号名牌：指名金属的边、enamel 压深的牌面、左端一枚 ≥ 9u 的母题、21u 的称号名（族字体）；两端的收头每个称号一种
    （Title.plaque）。牌下一道分档的软影压在页眉布上。它替代铂金那枚 15u 的织唛。"""
    spec = CANVAS[tid]
    w, name, face, u = plaque_size(cv, tid)
    x0, y0, x1, y1 = plaque_box(cv, tid)
    mt = metal(tid, lose)
    body = RS._mix(DEEP, tok["enamel"], .62)
    L = core.layer(cv, (x0 - 4, y0 - 3, x1 + 5, y1 + 6))
    shape = art.plaque_shape(spec.plaque, x0, y0, x1, y1)
    core.soft_shadow(L, shape, .5, .8, (.34, .2, .1))
    L.fill(shape, mt["hi"])                               # 金属边：上半受光、下半背光
    L.fill(_lower_half(shape, (y0 + y1) / 2 + 2), mt["low"])
    L.fill(art.plaque_shape(spec.plaque, x0, y0, x1, y1, PLAQUE["edge"]), body)
    L.line(_closed(art.plaque_shape(spec.plaque, x0, y0, x1, y1, PLAQUE["edge"] + 1.5)), 1 / 3, RS._mix(body, tok["accent"], .55),
           cap=False)
    mx = x0 + PLAQUE["slot"] / 2 + 3.5
    spec.motif(L, mx, (y0 + y1) / 2, 9.2, tok)
    L.commit()
    core.redraw(cv)
    tx, cy = x0 + PLAQUE["slot"] + 4.5, (y0 + y1) / 2
    with core.own_text():
        if face:
            face.draw(tx, cy, name, u, tok["ink"])
        else:
            cv.text(tx, cy, name, u, tok["ink"])
    cv.skin_tag = {"box": (x0, y0, x1, y1), "face": body, "ink": tok["ink"], "u": u}
    if u != PLAQUE["u"][0]:
        core.state(cv, "plaque_small", u=u)
    core.gif_keep(cv, body, tok["ink"])


def _closed(pts: list) -> list:
    return list(pts) + [pts[0]]


def _lower_half(pts: list, ym: float) -> list:
    """多边形在 y ≥ ym 的那一半（Sutherland–Hodgman 裁一刀）。"""
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        a, b = y0 >= ym, y1 >= ym
        if a:
            out.append((x0, y0))
        if a != b:
            t = (ym - y0) / (y1 - y0)
            out.append((x0 + (x1 - x0) * t, ym))
    return out


# ---------------------------------------------------------------- 胶囊母题（钻石）/ 冲孔（铂金）
def capsule_motif(cv, lay: dict, X0: float, Y0: float, X1: float, Y1: float, tok: dict) -> None:
    """钻石胶囊的母题：画在尖角里（胶囊轮廓之内，不占字的留白）。两行的胶囊尖角更深、字离尖角更近：母题不跟着放大，
    并且整枚退到字的左 / 右缘 1.2u 之外。"""
    spec = CANVAS[lay["tid"]]
    half = (Y1 - Y0) / 2
    q = half * RS.CAP["point"]
    cy = (Y0 + Y1) / 2
    r = min(q * .52, half * .34, 3.4)
    room = min(lay["left"], lay["right"]) - 1.2           # 尖端到字之间能用的宽
    c = min(q * .72, room - r)                            # 母题中心离尖端多远：右缘不越过 room
    L = Layer(cv.img, cv.k, (X0, Y0, X1, Y1))
    for end in spec.cap_ends:
        spec.motif(L, X0 + c if end == "l" else X1 - c, cy, r, tok)
    L.commit()
    core.redraw(cv)


def capsule_punch(cv, lay: dict, X0: float, Y0: float, X1: float, Y1: float, tok: dict, lose: bool) -> None:
    """铂金基座：胶囊上的家族冲孔（platinum.Base.punch）。"""
    PLATINUM[lay["tid"]].punch(cv, lay, X0, Y0, X1, Y1, tok, lose)
    core.redraw(cv)


def punch_pad(tid: str) -> tuple:
    """冲孔的胶囊左 / 右端各多留多少（u）。"""
    return PLATINUM[tid].pad


def plat_frame(cv, w: float, h: float, cut: float, tid: str, tok: dict, lose: bool) -> None:
    """铂金基座的整卡部分（report_skin.Skin.frame 调，在织布纹之后、织唛和细边之前）：家族的接缝 + 左页边的家族边带。"""
    if core.bare():                                       # 量装饰离字多远时：这一遍按原来的铂金接缝画
        RS._seam(cv, tok)
        return
    PLATINUM[tid].frame(cv, w, h, tok, lose)
    core.redraw(cv)


# ---------------------------------------------------------------- Z3 / Z5 行
def row_plan(rows: list) -> dict:
    """{id(行): "hero" | "full" | "quiet"}：本队里装备了钻石画布称号、且计分的行。开关关着 → 空。"hero" = 本队第一名
    （画布是他的时这一行是称号自己的版式；画布没画成 → 按 "full"）；其余持有者带行装饰，≥ ROW["quiet_at"] 行时都降成安静版。"""
    if not enabled():
        return {}
    own = RS.owner_row(rows)
    deco = [r for r in rows if r.get("mine", True) and r.get("scored") and r.get("fame") in CANVAS]
    crowded = sum(1 for r in deco if r is not own) >= ROW["quiet_at"]
    return {id(r): ("hero" if r is own else ("quiet" if crowded else "full")) for r in deco}


def row_hero(cv, r: dict, q: dict, three: bool, g: dict, lang: str) -> dict | None:
    """主角行的版式（D2）：称号自己给这一行的几条基线、名字的字号、名次和评分条谁来画。不是画布主人 → None。
    g["hero"] == "compact"：这张卡加高会超过高度上限 → 称号给不加高的版式（记成替代状态）。"""
    if not owns_canvas(cv, r):
        return row_own(cv, r, q, g)
    spec = cv.ground["spec"]
    compact = g.get("hero") == "compact"
    q2 = spec.hero(cv, r, dict(q), three, lang, compact)
    if q2 is None:
        return None
    d = g.get("dims")

    def full(qq):
        if d and r.get("mine") and r.get("scored"):
            return qq["y_seam"] + qq.get("dims_dy", d["dy"]) + charts.dims_height(d) + qq.get("dims_pad", d["pad"])
        return qq["row"]
    cv.hero_grow = max(0.0, full(q2) + q2["gap"] - full(q) - q["gap"])
    if compact:
        core.state(cv, "compact")
    return q2


def own_variant(tid: str | None) -> str:
    """这个称号的持有者不是第一名时自己那一行用哪一种做法："A" / "B"（OWN_ROW_BY_TITLE 里有就用它的，没有用 OWN_ROW）。"""
    return OWN_ROW_BY_TITLE.get(tid, OWN_ROW)


def _own(spec, mode: str | None) -> bool:
    """这一行走不走行模块（变体 B）：这个称号选了 B、这一行是完整版（不是安静版）、称号登记了行模块。"""
    return spec is not None and spec.own is not None and mode == "full" and own_variant(spec.tid) == "B"


def row_own(cv, r: dict, q: dict, g: dict) -> dict | None:
    """变体 B：不是第一名的持有者那一行的版式覆盖（只换名次 / 评分条谁来画和字的色值；基线、字号、行高不动）。"""
    spec = CANVAS.get(r.get("fame"))
    if not _own(spec, (g.get("deco") or {}).get(id(r))):
        return None
    q2 = spec.own.geo(cv, r, dict(q))
    if q2 is not None:
        q2["own"] = True
    return q2


def under_box(cv, slot: dict) -> tuple | None:
    """row_under 会画到的范围（u；charts._row_under 出错回滚用）。这一行没有行底构造 → None。"""
    r = slot["row"]
    if r.get("fame") not in CANVAS:
        return None
    x0, y0, x1, y1 = slot["box"]
    if owns_canvas(cv, r):
        return 0, core.h0(cv), core.DIV_X - 1, y1 + 8
    return x0 - 10, y0 - 3, x1 + 9, y1 + 2


def row_under(cv, slot: dict, mode: str, lose: bool) -> dict | None:
    """行底下的构造（charts._rows_rift 在画这一行的字之前调）。主角行：称号的面（返回 {"face", "dims_face"}，之后这一行的
    半透明线按它预混）；其余持有者的行：名字底下的底托（D6；安静版不画），变体 B 是信息带底下的一块面（同样返回面色）。"""
    r = slot["row"]
    tid = r.get("fame")
    spec = CANVAS.get(tid)
    if spec is None:
        return None
    tok = RS.tokens(tid, lose)
    if owns_canvas(cv, r):
        out = spec.under(cv, slot, tok, lose)
        core.redraw(cv)
        if out:
            core.note_under(cv, out["box"])
            cv.hero = dict(out, row=r)
        return out
    if mode == "quiet":
        return None
    if _own(spec, mode) and slot["q"].get("own"):          # 变体 B：信息带底下一块本族的面（之后这一行的字按它预混）
        out = spec.own.under(cv, slot, tok, lose)
        core.redraw(cv)
        if out:
            core.note_under(cv, out["box"])
        return out
    spec.row_under(cv, slot, tok, lose, "full")
    core.redraw(cv)
    return None


def lane_free(cv, r: dict) -> bool:
    """这一行的左页边空不空（行装饰的小名次组合放在那里）。钻石画布的贯穿线（Title.lane：远古之怒的水、灵魂羁绊的绳经过
    的行）和铂金基座的家族边带（platinum.Base.lane：烽火的绗缝带、誓约的缎带都是整卡高）占着的行，页边让给它们。"""
    g = getattr(cv, "ground", None)
    if g:
        fn = g["spec"].lane
        return not (fn and fn(cv, r))
    if (getattr(cv, "skin", None) or {}).get("base"):
        base = PLATINUM.get(getattr(getattr(cv, "skin_used", None), "tid", None))
        return not (base and base.lane and base.lane(cv, r))
    return True


def row_deco(cv, slot: dict, mode: str, lose: bool) -> None:
    """一行画完字之后：主角行 → 记下这一行的位置（名次组合、评分条等构造在卡定高后由 Title.build 画，它们要进动图）；
    其余持有者的行 → 行装饰（D6：评分条换成本族的做法，起头一个本族的小件；安静版只有评分条），可以带行内小动效。"""
    r = slot["row"]
    tid = r["fame"]
    spec = CANVAS[tid]
    tok = RS.tokens(tid, lose)
    if owns_canvas(cv, r):
        cv.hero_slot = slot
        try:
            spec.over(cv, slot, tok, lose)
        except Exception:
            cv.canvas_broken = True                  # 主角行没画成 = 这张画布不成立：canvas() 时整张卡走退路
            raise
        core.redraw(cv)
        return
    m2 = "quiet" if mode == "quiet" else ("full" if lane_free(cv, r) else "nolane")
    own = _own(spec, mode) and bool(slot["q"].get("own"))
    n0 = len(getattr(cv, "row_stages", ()))
    fx = (spec.own.deco if own else spec.row_deco)(cv, slot, tok, lose, m2)
    core.redraw(cv)
    core.row_stages_done(cv, n0)
    slot["deco"] = {"mode": m2, "variant": "B" if own else "A"}
    if fx:
        if not hasattr(cv, "row_fx"):
            cv.row_fx = []
        cv.row_fx.append((r, fx))


# ---------------------------------------------------------------- 整卡（卡定高之后）
# 宗师整卡的耗时上限（PM 12-27）：从铺底（ground）算起超过这么多秒，这张卡不要称号层，按退路重画（退下来的那张 = 开关关着的同一张卡），
# 记日志。正常每张多 0.7 秒左右；这一道只防机器很慢或某张卡的几何异常时一张卡卡住出图。
PAINT_BUDGET = 5.0
log = logging.getLogger(__name__)


# 同一时间只画一张宗师卡（PM 12-28）：机器人在线程池里并发出卡（discord_bot.PLAYER_WORKERS），线上只有 2 个共享 vCPU，
# 几张宗师卡一起画会互相抢 CPU，单张就可能超过 PAINT_BUDGET 退回原画法。锁从 ground() 铺底之前拿，到 canvas() 画完卡底
# 放开（中间的主角行、各行装饰都在锁里）；放不到 canvas() 的那些退路——铺底出错、主角行没画成、卡超高退一级、
# 整卡出错——在 suspended()（退路重画都走它）和 charts.render_card 的收尾里放开。普通卡（默认卡 / 铂金 / 钻石）不碰这把锁。
# 同一条线程里已经拿着（同一张卡超高后重排，ground 会再调一次）→ 不再拿。排队超过 PAINT_WAIT 秒 → 这张卡按退路重画，记日志。
PAINT_WAIT = 4 * PAINT_BUDGET
_PAINT_LOCK = threading.Lock()
_HELD = threading.local()                                 # .tid = 这条线程现在拿着锁在画的宗师称号（None = 没拿）


def _paint_acquire(tid: str) -> None:
    if getattr(_HELD, "tid", None) is not None:
        return
    t = time.monotonic()
    if not _PAINT_LOCK.acquire(timeout=PAINT_WAIT):
        log.warning("宗师画布 %s 排队等了 %.1f 秒还没轮到（同一时间只画一张），这张卡按退路重画", tid, time.monotonic() - t)
        raise TimeoutError(f"宗师画布 {tid} 排队超时 {PAINT_WAIT:.1f}s")
    _HELD.tid = tid


def paint_held() -> bool:
    """这条线程现在是不是拿着宗师画布的锁。"""
    return getattr(_HELD, "tid", None) is not None


def paint_release() -> None:
    """放开这条线程拿着的宗师画布锁（没拿着 → 什么都不做；可以重复调）。"""
    if getattr(_HELD, "tid", None) is None:
        return
    _HELD.tid = None
    _PAINT_LOCK.release()


@contextlib.contextmanager
def suspended():
    """core.suspended（这一段按开关关着出图）；进来之前先放开这条线程拿着的宗师画布锁：退路重画的那一张不画宗师画布。"""
    paint_release()
    with core.suspended():
        yield


def _over_budget(cv, tid: str, where: str) -> None:
    t0 = getattr(cv, "paint_t0", None)
    if t0 is None:
        return
    spent = time.monotonic() - t0
    if spent > PAINT_BUDGET:
        log.warning("宗师画布 %s %s已用 %.1f 秒，超过上限 %.1f 秒，这张卡按退路重画", tid, where, spent, PAINT_BUDGET)
        raise TimeoutError(f"宗师画布 {tid} 超时 {spent:.1f}s")


def canvas(cv, w: float, h: float, cut: float, tid: str, tok: dict, lose: bool) -> None:
    """钻石画布在卡定高之后画的全部（report_skin.Skin.frame）：页眉布纹 → 称号的页眉构造（D1：下沿轮廓、落进数据区的
    那一处）→ 称号名牌 → 指名金属的外框 → 称号的贯穿线 / 主角行组合 / 卡底（Title.build，返回瞬间的画法）。"""
    spec = CANVAS[tid]
    if spec.paint_canvas is not None:                     # 宗师：整张卡底自己画；画完（或出错）放开排队的锁
        try:
            if getattr(cv, "canvas_broken", False):
                raise RuntimeError("钻石画布的主角行没画成，整张卡按退路重画")
            _over_budget(cv, tid, "画卡底之前")
            spec.paint_canvas(cv, w, h, cut, tok, lose)
            _over_budget(cv, tid, "画完卡底")
            core.redraw(cv)
            cv.sig_main = None
        finally:
            paint_release()
        return
    if getattr(cv, "canvas_broken", False):
        raise RuntimeError("钻石画布的主角行没画成，整张卡按退路重画")
    RS._weave(cv, tid, lose)
    spec.header(cv, w, h, tok, lose)
    core.redraw(cv)
    plaque(cv, tid, tok, lose)
    core.frame(cv, w, h, cut, tid, tok, lose)
    cv.sig_main = spec.build(cv, w, h, tok, lose)
    core.redraw(cv)


def release(cv) -> None:
    """出完图（charts.render_card 返回前）：把画布上捕获了 cv 的闭包拆掉，画布不用等循环垃圾回收就能释放。"""
    if core.KEEP.get():
        return
    for name in ("sig", "sig_main", "radar_mark", "ground_patch"):
        if getattr(cv, name, None) is not None:
            setattr(cv, name, None)
    for name in ("row_fx", "row_stages"):
        if getattr(cv, name, None):
            setattr(cv, name, [])


def finish(cv, w: float, h: float) -> None:
    """出图前的收尾（charts.render_card）：把画布的瞬间和各行的小动效收成一个 cv.sig（charts 的动图只认 core.Moment）。"""
    main = getattr(cv, "sig_main", None)
    fx = getattr(cv, "row_fx", None) or []
    rd = getattr(cv, "radar", None)
    rows = {}
    if rd:
        for i, r in enumerate(rd["rows"]):
            for rr, f in fx:
                if rr is r:
                    rows[i] = f
    if not main and not rows:
        return
    core.reframe(cv)
    g = getattr(cv, "ground", None)
    tid = g["tid"] if g else fx[0][0]["fame"]

    def patches(kind, p, scale, who=None):
        if kind == "r":
            return rows[who](p, scale)
        return main(kind, p, scale)
    cv.sig = moment(tid, patches, main=bool(main), rows=tuple(sorted(rows)))
