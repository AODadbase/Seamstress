"""铂金 / 钻石战报基座的公共件（hof-report-skins/phase3/base/BASE.md）：开关、颜色和金色规则、局部超采样的小图层、
沿路径取点、指名金属的外框、动图里「落定状态上动一截」的切块、瞬间的协议。每个称号自己的东西在同目录的 hf_*.py 里。
只用 Pillow（CI 不装 numpy）。"""
from __future__ import annotations

import bisect
import contextlib
import contextvars
import dataclasses
import functools
import logging
import math
import threading
from typing import Callable

from .. import charts, title_visual as V
from .. import report_skin as RS

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 开关（PM 12-19：钻石画布不得早于宗师上线）
# 钻石四层（胶囊母题、行装饰、画布、标志性瞬间）和铂金基座的两件新东西（胶囊冲孔、左页边的家族边带）全部读这一个开关。
# 默认关：关着时任何出图都不进本目录的画法，和 main 逐字节相同（有测试）。开关本身在包的 __init__ 里（ENABLED）。
_SUSPEND = contextvars.ContextVar("diamond_suspend", default=False)


@contextlib.contextmanager
def suspended():
    """这一段里按「开关关着」出图（charts.render_card：称号层把动图挤出默认档时，整张卡退回不带这些层的画法）。"""
    tok = _SUSPEND.set(True)
    try:
        yield
    finally:
        _SUSPEND.reset(tok)


# 量「装饰离字多远」用（tests/test_report_diamond.py）：PROBE = "bare" 时所有装饰图层都不落到画布上（只留字底下的面：
# 铭牌 / 垫板 / 底托），和正常出图一比就是装饰的像素；OWN = 这一段里写的字是构造自己的字（名次组合、称号名牌），不算
# 「别人的字」。线上永远是 None / False。
PROBE = contextvars.ContextVar("diamond_probe", default=None)
OWN = contextvars.ContextVar("diamond_own_text", default=False)
# 出完图以后要不要留着画布上的瞬间画法（cv.sig 等）。它们是捕获了 cv 的闭包，和 cv 互相引用：留着的话整张画布
# （约 50 MB 的 RGBA）要等循环垃圾回收才释放。线上不留（出完图就拆开）；测试要在出图之后再调瞬间，才置 True
KEEP = contextvars.ContextVar("diamond_keep", default=False)


def bare() -> bool:
    return PROBE.get() == "bare"


@contextlib.contextmanager
def own_text():
    tok = OWN.set(True)
    try:
        yield
    finally:
        OWN.reset(tok)


GOLD = charts._rgb(charts.S["gold"])
WHITE = (255, 255, 255)
SS = 2                                              # 小图层再超采样 2 倍（画布本身已是导出的 2 倍）→ 导出后 4 × 4 抗锯齿
_mix = RS._mix
DEEP = RS.DEEP
_W = charts.S["wide"]
H0 = RS.HEAD["h"]


def h0(cv) -> float:
    """这张卡的页眉高（u）：cv.head_h，没给 = H0。H0 只是默认值，画的时候一律读这里（见 report_skin.head_h）。"""
    return RS.head_h(cv)

# 外框（u；都落在导出整像素上：1/3u = 1 px）：外暗线 → 3u 金属倒角带 → 暗槽 → 称号色嵌线
FRAME = {"dark": 2 / 3, "bevel": 3.0, "groove": 1 / 3, "hair": 1 / 3}
FW = sum(FRAME.values())                            # 外框总宽
# 版式里和称号构造对齐的几条线：都从 charts 的几何推，不写死（REVIEW2 C6）
GEO = charts._geo_wide(_W["margin"][0], _W["rank_col"][1], False)
RANK_CX = GEO["rank_cx"]                            # 名次数字的中线
STRIP = GEO["strip"]                                # 身份色条 (x0, x1)
NAME_X = GEO["name_x"]                              # 名字 / 评分条 / 维度条的左缘
COL_R = _W["rank_col"][1]                           # 左栏右缘（评分右对齐到这里）
DIV_X = _W["seam_x"]                                # 分栏线
LANE = (FW, RANK_CX - 7.0)                          # 左页边：外框内沿到名次数字墨迹左边
LANE_X = (LANE[0] + LANE[1]) / 2 + .5
PANEL_X = (FW + 1 / 3, COL_R + 6.0)                 # 主角行的面（铭牌 / 垫板）左右缘：外框内沿到分栏线前

# 评分条 / 行装饰的颜色离金色（「本队该维最高」）太近时改用 ink：OKLab ΔE < de，或色相差 < hue°
GOLD_NEAR = {"de": .15, "hue": 40.0}
# 标志性瞬间（动图）：gap = 字标扫完之后停多久再播；tail = 播完之后这一段至少还剩多久；echo_n = 呼应几帧；row_n = 雷达轮到
# 某个持有者时他那一行的小动效几帧（≤ 6）。主瞬间约 2 秒（第四轮：0.96 秒在 291 px 下看不见）——预算花在时长和幅度上，
# 不花在帧率上：tiers = 体积超限时依次降到的档，m = 主瞬间几帧、step = 每帧 ms（前几档 m × step 都 ≈ 2 秒，只是帧越来越疏）、
# echo = 呼应（"owner" = 只在雷达转回第一名之前；"every" = 每次换人之前）、rows = 播不播行内小动效；None = 整个不播，卡停在
# 落定状态。不播之前的最后一档是同一个动作的 1.2 秒版（6 帧 × 200 ms，第五轮加）：2 秒的版本再减帧，每帧走的距离就比动的
# 那一段还长、读成几下闪（test_moment_travel_is_continuous），所以这一档减的是时长；帧数比 8 帧那一档再少四分之一，字节约
# 少 16 %——放不下 8 帧的卡里有一部分放得下它，比整个不播强。
# rich = 预算 ≥ rich_at 字节时最前面多的一档（25 帧 × 80 ms + 每次换人都呼应 + 行内小动效；一圈 ≥ 4 次事件）。
# pad = 每帧切块四周多带的 u
SIG = {"gap": 900, "tail": 400, "echo_n": 6, "row_n": 5,
       "tiers": ({"m": 16, "step": 120, "echo": "owner", "rows": True}, {"m": 16, "step": 120, "echo": None, "rows": False},
                 {"m": 12, "step": 160, "echo": None, "rows": False}, {"m": 8, "step": 240, "echo": None, "rows": False},
                 {"m": 6, "step": 200, "echo": None, "rows": False}, None),
       "rich": {"m": 25, "step": 80, "echo": "every", "rows": True}, "rich_at": 3 * 512 * 1024, "pad": 2}


@dataclasses.dataclass(frozen=True)
class Moment:
    """标志性瞬间的协议：charts.sig_plan / _motion_gif / _gif_encode 只认这几个字段。
    patches(kind, p, scale, who=None) → [((x, y) 导出像素, RGB 图)]：kind = "m"（主瞬间）/ "e"（呼应）/ "r"（who 这个人
    那一行的小动效，who = 雷达里的行序号），p ∈ (0, 1) 是进度；返回这一帧相对落定状态改到的几小块。p → 0 / 1 时必须回到
    落定状态（帧 0 = 静态图，不擦掉重画）。main = 有没有主瞬间和呼应（只有行内小动效的卡没有）；rows = 哪些行有小动效。"""
    tid: str
    patches: Callable
    tiers: tuple
    rich: dict
    rich_at: int
    gap: int
    tail: int
    echo_n: int
    row_n: int = 5
    main: bool = True
    rows: tuple = ()
    mate: object = None


_MOMENT_SIG = ("tiers", "rich", "rich_at", "gap", "tail", "echo_n", "row_n")


def moment(tid: str, patches: Callable, **kw) -> Moment:
    return Moment(tid=tid, patches=patches, **{n: SIG[n] for n in _MOMENT_SIG}, **kw)


def ease(t: float) -> float:
    """缓入缓出（smootherstep）：首尾速度为 0。"""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


def span(p: float, a: float, b: float) -> float:
    """p 落在 [a, b] 里的进度（0–1，线性）。"""
    return max(0.0, min(1.0, (p - a) / (b - a))) if b > a else float(p >= b)


def bump(p: float, a: float, b: float) -> float:
    """p 在 [a, b] 里从 0 涨到 1 再落回 0（两头速度为 0）。"""
    return math.sin(math.pi * span(p, a, b)) ** 2


def swell(p: float) -> float:
    """呼应的幅度：从 0 起、到 0 止，而且起止那两帧贴着 0（sin⁴：两头的速度和加速度都是 0）。呼应只有 SIG["echo_n"] 帧，
    用 bump（sin²）时第一帧已经是峰值的两成，细的东西（绳、旗边）挪这么多就整条都变了，看上去是「跳」进去的。"""
    return math.sin(math.pi * max(0.0, min(1.0, p))) ** SWELL_EXP


SWELL_EXP = 4


def spring(t: float, k: float = 2.5, damp: float = 4.0) -> float:
    """被拉一下松手：t = 0 时 1，带着衰减来回摆到 0（机械动件的回弹）。"""
    t = max(0.0, min(1.0, t))
    return math.cos(2 * math.pi * k * t) * math.exp(-damp * t) * (1 - t)


# ---------------------------------------------------------------- 颜色
def lch(L: float, C: float, h: float) -> tuple:
    return V.from_oklab(L, C * math.cos(math.radians(h)), C * math.sin(math.radians(h)))


def to_lch(c: tuple) -> tuple:
    L, a, b = V.to_oklab(c)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def delta_e(a: tuple, b: tuple) -> float:
    """OKLab 欧氏色差。"""
    return math.dist(V.to_oklab(a), V.to_oklab(b))


def hue(c: tuple) -> float:
    return to_lch(c)[2]


def gold_like(c: tuple) -> bool:
    """这个颜色会不会被读成金色维度条：对 S["gold"] 的 OKLab ΔE < .15，或色相差 < 40°。"""
    dh = abs(hue(c) - hue(GOLD)) % 360
    return delta_e(c, GOLD) < GOLD_NEAR["de"] or min(dh, 360 - dh) < GOLD_NEAR["hue"]


def row_colors(tok: dict) -> dict:
    """排在金色维度条旁边的线迹（评分条、行里的记号）用的颜色。body = 主体：称号 accent；accent 离金色太近（gold_like）→ 改用
    ink（浅色），accent 只留在端点上。second = 双股线迹的另一股：同色往 enamel 压深。
    这条规则只管数据旁边的线；页眉和页边的构造（绳、下摆）不归它管（REVIEW2 bug 3）。"""
    near = gold_like(tok["accent"])
    body = tok["accent"]
    if near:                                               # 墨色自己也可能贴着金色（暖色的浅墨）：往白里退到 ΔE 过线为止
        body = tok["ink"]
        for i in range(1, 11):
            if delta_e(body, GOLD) >= GOLD_NEAR["de"]:
                break
            body = _mix(tok["ink"], WHITE, i / 10)
    return {"body": body, "second": _mix(body, tok["enamel"], .62), "end": tok["accent"], "near_gold": near}


def snap(c: tuple) -> tuple:
    """大面积底色的每个通道都落在 4 的倍数上。Pillow 往固定调色板上量化时按每通道 6 位（4 级一格）查最近色：缩小出来的字边
    会带一圈比底色高 1–3 级的像素，底色在格子底部时它们和底色同格、并成一个色号；否则掉进隔壁格，每个字边多出一圈色号变化
    （实测整卡 GIF 第 0 帧差 10–20 KB）。"""
    return tuple(v - v % 4 for v in c)


def grey(c: tuple) -> float:
    """Pillow "L" 的灰度（遮罩灰度验收按它量）。"""
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


# 外框金属：每个称号指名一种（title_visual.DIAMOND[…].metal），不拿金色和称号色取平均
METAL = {"platinum": (0xE2, 0xE9, 0xF4), "rose_gold": (0xE8, 0xB0, 0xA0), "bronze": (0xC8, 0x8E, 0x56)}


def metal(tid: str, lose: bool) -> dict:
    """外框金属的几档明暗：上 / 左亮、下 / 右暗。负场金属先压灰（保留一点色相）。"""
    m = METAL[V.DIAMOND[tid]["metal"]]
    if lose:
        g = round(.3 * m[0] + .5 * m[1] + .2 * m[2])
        m = _mix(m, (g, g, g + 6), .62)
    return {"hi": _mix(m, WHITE, .55), "top": m, "mid": _mix(m, DEEP, .26), "low": _mix(m, DEEP, .48),
            "lo": _mix(m, DEEP, .64), "dark": _mix(DEEP, m, .10)}


# ---------------------------------------------------------------- 小图层（局部超采样）
@functools.lru_cache(maxsize=512)
def alpha_lut(alpha: float) -> tuple:
    """遮罩乘不透明度的查找表：和 m.point(lambda v: round(v * alpha)) 逐字节相同（Pillow 对 L 图给 lambda 时也是先按 0–255
    算出这张表）。一张钻石卡要乘几百次，每次现算 256 次 lambda 占出图时间约 0.5 %（审查 PR 120 加固第 1 条）。"""
    return tuple(round(v * alpha) for v in range(256))


def shrink(im, size: tuple):
    """超采样的小图缩回图层大小。整数倍（图层都是）→ Image.reduce：和 BOX 一样是整格取平均，快三倍
    （四舍五入的做法不同，个别像素差 1 级）；不是整数倍 → BOX。"""
    from PIL import Image
    f = im.width // size[0] if size[0] else 0
    if f >= 1 and im.size == (size[0] * f, size[1] * f):
        return im.reduce(f) if f > 1 else im
    return im.resize(size, Image.BOX)


class Layer:
    """在 img（画布分辨率 k，左上角 = 卡上的 origin u）的 box（u）里画：遮罩画在 SS 倍上，BOX 缩回后按色贴到暂存块，commit 一次贴回。"""

    def __init__(self, img, k: float, box: tuple, origin: tuple = (0, 0), ss: int = SS, keep: tuple | None = None,
                 surface: bool = False):
        """keep = (挖空遮罩, 它左上角在卡上的画布像素坐标)：之后 paint 默认都乘上它（字形上不透明度 0）。
        surface = 这一层是字底下的面（字可以压在上面）；其余都是装饰（离字 ≥ 1u）。"""
        ox, oy = origin
        self.img, self.k, self.ss, self.surface = img, k, ss, surface
        self.px = (max(0, math.floor((box[0] - ox) * k)), max(0, math.floor((box[1] - oy) * k)),
                   min(img.width, math.ceil((box[2] - ox) * k)), min(img.height, math.ceil((box[3] - oy) * k)))
        self.size = (max(1, self.px[2] - self.px[0]), max(1, self.px[3] - self.px[1]))
        self.s = k * ss
        self.ux, self.uy = ox + self.px[0] / k, oy + self.px[1] / k
        self.region = img.crop((self.px[0], self.px[1], self.px[0] + self.size[0], self.px[1] + self.size[1]))
        self.keep = None
        if keep is not None:
            kx, ky = self.px[0] + round(ox * k) - keep[1][0], self.px[1] + round(oy * k) - keep[1][1]
            self.keep = keep[0].crop((kx, ky, kx + self.size[0], ky + self.size[1]))      # 出了遮罩范围的部分 = 0（不画）

    def new(self):
        from PIL import Image, ImageDraw
        m = Image.new("L", (self.size[0] * self.ss, self.size[1] * self.ss), 0)
        return m, ImageDraw.Draw(m)

    def pt(self, x: float, y: float) -> tuple:
        # 取到 1e-4 px：Pillow 画线 / 多边形时把坐标截成整数，同一个点在整卡上画和在动图的小块上画（原点不同）浮点误差
        # 差 1e-15，正好落在整数上的坐标会一个截成 85、一个截成 86——落定帧和静态图就差半个像素
        return round((x - self.ux) * self.s, 4), round((y - self.uy) * self.s, 4)

    def poly(self, d, pts, fill: int = 255) -> None:
        if len(pts) >= 3:
            d.polygon([self.pt(x, y) for x, y in pts], fill=fill)

    def stroke(self, d, pts, w: float, fill: int = 255, cap: bool = True) -> None:
        """折线：宽 w（u），圆接头；cap = 两端补圆头。"""
        q = [self.pt(x, y) for x, y in pts]
        wd = max(1, round(w * self.s))
        if len(q) > 1:
            d.line(q, fill=fill, width=wd, joint="curve")
        if cap and q:
            r = wd / 2
            for x, y in (q[0], q[-1]):
                d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    def dot(self, d, x: float, y: float, r: float, fill: int = 255) -> None:
        cx, cy = self.pt(x, y)
        d.ellipse([cx - r * self.s, cy - r * self.s, cx + r * self.s, cy + r * self.s], fill=fill)

    def rect(self, d, x0: float, y0: float, x1: float, y1: float, fill: int = 255) -> None:
        self.poly(d, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill)

    def paint(self, m, color, alpha: float = 1.0, keep=True) -> None:
        """keep：True = 用图层自带的挖空遮罩（没有就不挖）；False = 不挖；也可以直接给一张遮罩。"""
        from PIL import ImageChops
        if m.size != self.size:
            m = shrink(m, self.size)
        if alpha < 1:
            m = m.point(alpha_lut(alpha)) if m.mode == "L" else m.point(lambda v: round(v * alpha))
        keep = self.keep if keep is True else (None if keep is False else keep)
        if keep is not None:
            m = ImageChops.multiply(m, keep)
        self.region.paste(tuple(color) + (255,), (0, 0), m)

    def _local(self, groups, pad: float):
        """只在这几组点（超采样像素坐标）的包围盒上开遮罩：(遮罩, 画笔, 挪过的点, 包围盒在图层里的输出像素框)；包围盒
        落在图层外 → None。包围盒按输出像素对齐、整数平移，栅格化和缩回的结果与在整层的遮罩上画逐像素相同——只是不再
        为每一笔开一张整层大的遮罩（钻石卡出图的主要开销之一）。"""
        from PIL import Image, ImageDraw
        xs = [x for q in groups for x, _y in q]
        ys = [y for q in groups for _x, y in q]
        if not xs:
            return None
        ss = self.ss
        bx0, by0 = max(0, math.floor((min(xs) - pad) / ss)), max(0, math.floor((min(ys) - pad) / ss))
        bx1, by1 = min(self.size[0], math.ceil((max(xs) + pad) / ss)), min(self.size[1], math.ceil((max(ys) + pad) / ss))
        if bx1 <= bx0 or by1 <= by0:
            return None
        m = Image.new("L", ((bx1 - bx0) * ss, (by1 - by0) * ss), 0)
        dx, dy = bx0 * ss, by0 * ss
        moved = [[(x - dx, y - dy) for x, y in q] for q in groups] if dx or dy else groups
        return m, ImageDraw.Draw(m), moved, (bx0, by0, bx1, by1)

    def _paint_local(self, m, box: tuple, color, alpha: float, keep) -> None:
        from PIL import ImageChops
        size = (box[2] - box[0], box[3] - box[1])
        if m.size != size:
            m = shrink(m, size)
        if alpha < 1:
            m = m.point(alpha_lut(alpha)) if m.mode == "L" else m.point(lambda v: round(v * alpha))
        keep = self.keep if keep is True else (None if keep is False else keep)
        if keep is not None:
            m = ImageChops.multiply(m, keep.crop(box))
        self.region.paste(tuple(color) + (255,), box[:2], m)

    def fill(self, pts, color, alpha: float = 1.0, keep=True) -> None:
        """一个多边形直接上色（最常用的一步）。"""
        self.fills([pts], color, alpha, keep)

    def fills(self, polys, color, alpha: float = 1.0, keep=True) -> None:
        got = self._local([[self.pt(x, y) for x, y in p] for p in polys if len(p) >= 3], 2.0)
        if got is None:
            return
        m, d, groups, box = got
        for q in groups:
            d.polygon(q, fill=255)
        self._paint_local(m, box, color, alpha, keep)

    def line(self, pts, w: float, color, alpha: float = 1.0, cap: bool = True, keep=True) -> None:
        wd = max(1, round(w * self.s))
        got = self._local([[self.pt(x, y) for x, y in pts]], wd + 2.0)
        if got is None:
            return
        m, d, (q,), box = got
        if len(q) > 1:
            d.line(q, fill=255, width=wd, joint="curve")
        if cap and q:
            r = wd / 2
            for x, y in (q[0], q[-1]):
                d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        self._paint_local(m, box, color, alpha, keep)

    def commit(self) -> None:
        if PROBE.get() == "bare" and not self.surface:
            return
        self.img.paste(self.region, self.px[:2])


class Seq:
    """一个图层里按先后一笔压一笔地画很多小块（鳞、绳股）：直接画在一张超采样的彩色小图上（连同一张覆盖遮罩），
    最后整张缩一次、贴一次——比每一笔建一张遮罩快一个量级，先后关系（后画的压住先画的）原样保留。"""

    def __init__(self, L: Layer, bg: tuple):
        from PIL import Image, ImageDraw
        self.L = L
        size = (L.size[0] * L.ss, L.size[1] * L.ss)
        self.rgb, self.cov = Image.new("RGB", size, tuple(bg)), Image.new("L", size, 0)
        self.d, self.dc = ImageDraw.Draw(self.rgb), ImageDraw.Draw(self.cov)

    def poly(self, pts, color) -> None:
        q = [self.L.pt(x, y) for x, y in pts]
        self.d.polygon(q, fill=tuple(color))
        self.dc.polygon(q, fill=255)

    def commit(self, alpha: float = 1.0) -> None:
        L = self.L
        m = shrink(self.cov, L.size)
        if alpha < 1:
            m = m.point(alpha_lut(alpha)) if m.mode == "L" else m.point(lambda v: round(v * alpha))
        L.region.paste(shrink(self.rgb, L.size), (0, 0), m)


def redraw(cv) -> None:
    from PIL import ImageDraw
    cv.d = ImageDraw.Draw(cv.img)


def layer(cv, box: tuple, keep: tuple | None = None, ss: int = SS, surface: bool = False) -> Layer:
    return Layer(cv.img, cv.k, box, keep=keep, ss=ss, surface=surface)


class Path:
    """一条折线按弧长取点：pt(s, t) = 沿线走 s、再往左法线方向偏 t 的点（s 出了两头按端点的切线延长）。"""

    def __init__(self, pts: list):
        self.pts = pts
        self.cum = [0.0]
        self.tan = []                                      # 每一小段的单位切线（frame_at 每个点都要用：先算好）
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = math.hypot(x1 - x0, y1 - y0)
            self.cum.append(self.cum[-1] + n)
            n = n or 1e-9
            self.tan.append(((x1 - x0) / n, (y1 - y0) / n))
        self.total = self.cum[-1]

    def frame_at(self, s: float) -> tuple:
        """→ (x, y, 切线 tx, ty)。"""
        if s <= 0:
            i = 0
        elif s >= self.total:
            i = len(self.pts) - 2
        else:
            i = bisect.bisect_right(self.cum, s) - 1
        x0, y0 = self.pts[i]
        tx, ty = self.tan[i]
        d = s - self.cum[i]
        return x0 + tx * d, y0 + ty * d, tx, ty

    def pt(self, s: float, t: float = 0.0) -> tuple:
        x, y, tx, ty = self.frame_at(s)
        return x + ty * t, y - tx * t

    def sub(self, s0: float, s1: float, step: float = .5) -> list:
        n = max(1, math.ceil((s1 - s0) / step))
        return [self.pt(s0 + (s1 - s0) * i / n) for i in range(n + 1)]


def arc(cx: float, cy: float, r: float, a0: float, a1: float, n: int = 12) -> list:
    """圆弧上的点（角度制，y 朝下：90° 在正下方）。"""
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def inset(w: float, h: float, cut: float, d: float) -> list:
    """外框剪口轮廓往里收 d（45° 剪口的两个顶点按 d·(√2 − 1) 推）。"""
    e = d * (math.sqrt(2) - 1)
    return [(d, d), (w - cut - e, d), (w - d, cut + e), (w - d, h - d), (d, h - d)]


# ---------------------------------------------------------------- 底、挖空
def ground_ref(cv, box_px: tuple):
    """box（画布像素）里「字底下」的样子：底色平涂 + 行底下已经画的东西（铭牌、垫板；row_under 存在 cv.under_refs）。
    行装饰和标志性瞬间拿它判断哪些像素是字。"""
    from PIL import Image
    ref = Image.new("RGB", (box_px[2] - box_px[0], box_px[3] - box_px[1]), tuple(cv.face))
    for (bx, by, _bx1, _by1), im in getattr(cv, "under_refs", ()):
        ref.paste(im, (bx - box_px[0], by - box_px[1]))
    return ref


def keep_mask(cv, box_px: tuple, ref=None, halo: float = 1.0):
    """挖空遮罩（L，255 = 可以画）：box 里和底（ref，默认 ground_ref）不同的像素算「已经画了东西」，外扩 halo u 后都不许画。
    外扩在每 u 一格的小图上做（同 report_skin._weave），不在大图上跑大核。"""
    from PIL import Image, ImageChops, ImageFilter
    region = cv.img.crop(box_px).convert("RGB")
    ref = ref if ref is not None else ground_ref(cv, box_px)
    used = ImageChops.difference(region, ref).convert("L").point(lambda v: 255 if v else 0)
    n = max(1, round(halo))
    small = used.resize((max(1, round(used.width / cv.k)), max(1, round(used.height / cv.k))), Image.BOX).point(lambda v: 255 if v else 0)
    small = small.filter(ImageFilter.MaxFilter(2 * n + 1))
    keep = ImageChops.invert(small.resize(used.size, Image.BILINEAR)).point(lambda v: 255 if v >= 250 else 0)
    return ImageChops.multiply(keep, ImageChops.invert(used))


def box_px(cv, box: tuple) -> tuple:
    k = cv.k
    return (max(0, math.floor(box[0] * k)), max(0, math.floor(box[1] * k)), min(cv.img.width, math.ceil(box[2] * k)),
            min(cv.img.height, math.ceil(box[3] * k)))


def note_under(cv, box: tuple) -> None:
    """记下行底下刚画好的这一块（之后的挖空拿它当「底」）。"""
    px = box_px(cv, box)
    if not hasattr(cv, "under_refs"):
        cv.under_refs = []
    cv.under_refs.append((px, cv.img.crop(px).convert("RGB")))


def gif_keep(cv, *colors) -> None:
    """这张卡的动图调色板里要原样留一格的颜色（charts._gif_palette 的 extra）：称号色的细线面积小，不留格会被并成邻近的橙 / 灰。"""
    have = getattr(cv, "gif_colors", None)
    if have is None:
        have = cv.gif_colors = []
    for c in colors:
        if tuple(c[:3]) not in have:
            have.append(tuple(c[:3]))


def gif_flat(cv, box: tuple, color: tuple) -> None:
    """调色板采样时把这一块当成平涂（它的几个颜色已经用 gif_keep 留了格）：大块的暖色会让中位切分往暖色多分格。"""
    if not hasattr(cv, "gif_flat") or cv.gif_flat is None:
        cv.gif_flat = []
    cv.gif_flat.append((tuple(box), tuple(color)))


def state(cv, name: str, **more) -> None:
    """这张卡的构造落在哪个状态（D9：完整 / 设计过的替代状态）。render_card 写进 info["diamond_state"]，替代状态记日志。"""
    st = getattr(cv, "dstate", None)
    if st is None:
        st = cv.dstate = {"state": "full", "notes": []}
    if name != "full":
        st["state"] = name
        st["notes"].append(dict(more, state=name))
        charts.log.info("钻石画布走替代状态 %s %s", name, more or "")


def soft_shadow(L: Layer, pts: list, dx: float = .6, dy: float = .9, steps: tuple = (.42, .26, .12), color: tuple = DEEP,
                keep=True) -> None:
    """分档的软影：同一个形往右下错开三次，越远越淡（平涂三档，不用模糊——256 色下模糊会断成色带）。先画最远的。"""
    for i in range(len(steps), 0, -1):
        L.fill([(x + dx * i, y + dy * i) for x, y in pts], color, steps[i - 1], keep)


def panel_shadow(L: Layer, polys: list, edge: tuple, dx: float = .6, dy: float = .9, steps: tuple = (.42, .26, .12),
                 color: tuple = DEEP) -> None:
    """一大块面（主角行的垫板）的分档软影：和 soft_shadow 画出来逐像素相同，只是不把整块面的遮罩铺三遍——面本身（不透明，
    紧接着就画）会盖住 edge = (x, y) 左上方的全部，影子只可能露在右边一条（x ≥ edge.x）和下边一条（y ≥ edge.y）里。
    edge 取整 u（两条互不重叠）。"""
    xs = [x for p in polys for x, _y in p]
    ys = [y for p in polys for _x, y in p]
    n = len(steps)
    ex, ey = math.floor(edge[0]), math.floor(edge[1])
    x1, y1 = max(xs) + dx * n + 1, max(ys) + dy * n + 1
    for box in ((ex, min(ys) - 1, x1, ey), (min(xs) - 1, ey, x1, y1)):
        S = Layer(L.region, L.k, box, (L.ux, L.uy), ss=L.ss, surface=L.surface)
        for i in range(n, 0, -1):
            S.fills([[(x + dx * i, y + dy * i) for x, y in p] for p in polys], color, steps[i - 1], False)
        S.commit()


def soft_light(L: Layer, cx: float, cy: float, rx: float, ry: float, color: tuple, amt: float, steps: int = 4, keep=True) -> None:
    """软边的一团光：几个同心椭圆由外到内一档档加亮（≥ 3 档平涂的色阶，没有硬边的亮矩形）。amt = 最里面那一档的不透明度。"""
    for i in range(steps):
        f = 1 - i / steps
        m, d = L.new()
        x, y = L.pt(cx, cy)
        d.ellipse([x - rx * f * L.s, y - ry * f * L.s, x + rx * f * L.s, y + ry * f * L.s], fill=255)
        L.paint(m, color, amt / steps * 1.6 if i else amt / steps, keep)


# ---------------------------------------------------------------- 金属外框
def frame(cv, w: float, h: float, cut: float, tid: str, tok: dict, lose: bool) -> None:
    """金属外框：外暗线 + 3u 倒角带（每一面三道：棱线 / 带身 / 收边；上、左受光，右、下背光）+ 暗槽 + 一道称号色嵌线。
    四个角是干净的斜接（相邻两面明暗不同，接缝自然是一条 45° 线），不另贴角饰。只画四条边带，不建整张图大小的遮罩。
    charts 默认那道 1u 明线不再画（cv.frame_line_off）。"""
    k = cv.k
    mt = metal(tid, lose)
    d0, d1 = FRAME["dark"], FRAME["dark"] + FRAME["bevel"]
    d2 = d1 + FRAME["groove"]
    d3 = d2 + FRAME["hair"]
    P0, P1, P2, P3, P4 = (inset(w, h, cut, d) for d in (0, d0, d1, d2, d3))
    dr = cv.d

    def ring(a, b, fill):
        for i in range(5):
            j = (i + 1) % 5
            dr.polygon([(x * k, y * k) for x, y in (a[i], a[j], b[j], b[i])], fill=fill)
    ring(P0, P1, mt["dark"])
    e1, e2 = d0 + 1 / 3, d1 - 2 / 3
    Q1, Q2 = inset(w, h, cut, e1), inset(w, h, cut, e2)
    tones = ((mt["hi"], mt["top"], mt["mid"]), (mt["top"], mt["mid"], mt["low"]), (mt["low"], mt["lo"], mt["low"]),
             (mt["low"], mt["lo"], mt["mid"]), (mt["hi"], mt["top"], mt["mid"]))        # 上、剪口、右、下、左
    for i in range(5):
        j = (i + 1) % 5
        for (A, B), fill in zip(((P1, Q1), (Q1, Q2), (Q2, P2)), tones[i], strict=True):
            dr.polygon([(x * k, y * k) for x, y in (A[i], A[j], B[j], B[i])], fill=fill)
    ring(P2, P3, mt["dark"])
    inlay = V.DIAMOND[tid].get("inlay") or _mix(tok["accent"], DEEP, .18)
    if lose and V.DIAMOND[tid].get("inlay"):
        inlay = _mix(inlay, DEEP, .3)
    hair = (inlay, inlay, _mix(inlay, DEEP, .35), _mix(inlay, DEEP, .35), inlay)
    gif_keep(cv, inlay)                                    # 细细一圈：不留格的话负场压暗的嵌线在动图里会变回亮金
    for i in range(5):
        j = (i + 1) % 5
        dr.polygon([(x * k, y * k) for x, y in (P3[i], P3[j], P4[j], P4[i])], fill=hair[i])
    redraw(cv)
    cv.frame_line_off = True
    cv.frame_w = d3


# ---------------------------------------------------------------- 标志性瞬间：公共部分
class Stage:
    """动图里一块会动的区域。settled = 落定状态（静态图）这一块的画布像素；每一帧 = 从里面切一小块（cut）、在副本上改几笔、
    缩到导出尺寸。切块按整 u 对齐、四周多带 SIG["pad"] u：缩出来和整卡缩完再裁逐像素相同（LANCZOS 的支撑 ≤ 1.5u）。"""

    def __init__(self, cv, box: tuple, h: float | None = None):
        k, pad = cv.k, SIG["pad"]
        W, H = math.floor(cv.w), math.floor(h if h is not None else cv.img.height / k)
        self.k = k
        self.box = (max(0, math.floor(box[0])), max(0, math.floor(box[1])), min(W, math.ceil(box[2])), min(H, math.ceil(box[3])))
        self.big = (max(0, self.box[0] - pad), max(0, self.box[1] - pad), min(W, self.box[2] + pad), min(H, self.box[3] + pad))
        self.px = tuple(round(v * k) for v in self.big)
        self.settled = cv.img.crop(self.px)

    def origin(self) -> tuple:
        return self.big[0], self.big[1]

    def cut(self, sub: tuple | None = None) -> "Cut | None":
        """落定状态里 sub（u；默认整块）这一段的副本（连同四周的 pad）。sub 落在区域外 → None。"""
        pad = SIG["pad"]
        bx0, by0, bx1, by1 = self.box
        if sub:
            bx0, by0 = max(bx0, math.floor(sub[0])), max(by0, math.floor(sub[1]))
            bx1, by1 = min(bx1, math.ceil(sub[2])), min(by1, math.ceil(sub[3]))
        if bx1 <= bx0 or by1 <= by0:
            return None
        g = (max(self.big[0], bx0 - pad), max(self.big[1], by0 - pad), min(self.big[2], bx1 + pad), min(self.big[3], by1 + pad))
        rect = tuple(round((v - self.big[i % 2]) * self.k) for i, v in enumerate(g))
        return Cut(self.settled.crop(rect), g, (bx0, by0, bx1, by1), rect, self.k)


def row_stage(cv, box: tuple) -> Stage:
    """行内小动效的 Stage（在画小组合之前建：它的底 = 还没有小组合的这一块）。画一行的时候外框还没画（它在卡定高之后
    才画）：先记下来，出图前 reframe 把之后才画上去的像素补进它的底——否则动效那几帧会拿「还没有外框」的底把那一小段
    外框盖掉（第 5 轮量出来：别人的钻石画布上，页边小组合的动效擦掉 3–5.3u 那一截外框）。"""
    st = Stage(cv, box)
    st.after = None
    if not hasattr(cv, "row_stages"):
        cv.row_stages = []
    cv.row_stages.append(st)
    return st


def row_stages_done(cv, n0: int) -> None:
    """一行的装饰画完：这一行新建的 Stage 各记下「小组合刚画好」时这一块的样子（reframe 拿它找出之后才画上去的像素）。"""
    for st in getattr(cv, "row_stages", ())[n0:]:
        st.after = cv.img.crop(st.px)


def reframe(cv) -> None:
    """出图前：各行小动效的底里，补上这一行画完以后才画上去的东西（外框和它的内影）——这一块现在的像素和「小组合刚
    画好」时不同的地方，就是之后画的。"""
    from PIL import ImageChops
    for st in getattr(cv, "row_stages", ()):
        if st.after is None:
            continue
        now = cv.img.crop(st.px)
        late = ImageChops.difference(now.convert("RGB"), st.after.convert("RGB")).convert("L").point(lambda v: 255 if v else 0)
        if late.getbbox():
            st.settled.paste(now, (0, 0), late)
        st.after = None


class Cut:
    """Stage 里切出来的一小块：im = 画布像素（可改），g = 它在卡上的范围（u，含 pad），inner = 要交出去的范围，rect = 它在
    Stage.settled 里的像素框（从同样大小的「另一个状态」图里取同一块用）。"""

    def __init__(self, im, g: tuple, inner: tuple, rect: tuple, k: float):
        self.im, self.g, self.inner, self.rect, self.k = im, g, inner, rect, k

    def origin(self) -> tuple:
        return self.g[0], self.g[1]

    def layer(self, box: tuple | None = None, ss: int = SS) -> Layer:
        return Layer(self.im, self.k, box or self.g, self.origin(), ss=ss)

    def swap(self, alt) -> None:
        """整块换成 alt（和 Stage.settled 同大的另一个状态）里的同一块。"""
        self.im.paste(alt.crop(self.rect), (0, 0))

    def export(self, scale: int) -> tuple:
        """→ ((x, y) 导出像素, RGB 小块)：inner 那一段。"""
        from PIL import Image
        g, b = self.g, self.inner
        out = self.im.convert("RGB").resize(((g[2] - g[0]) * scale, (g[3] - g[1]) * scale), Image.LANCZOS)
        cx, cy = (b[0] - g[0]) * scale, (b[1] - g[1]) * scale
        return (b[0] * scale, b[1] * scale), out.crop((cx, cy, cx + (b[2] - b[0]) * scale, cy + (b[3] - b[1]) * scale))


def exact(im, color: tuple):
    """im 里颜色正好是 color 的像素（L 遮罩）：平涂的面，不含画在上面的字和它们抗锯齿的边。"""
    from PIL import Image, ImageChops
    return ImageChops.difference(im.convert("RGB"), Image.new("RGB", im.size, tuple(color))).convert("L").point(lambda v: 0 if v else 255)


# ---------------------------------------------------------------- 主角行 / 行装饰共用
# 主角行的字（D2 的字号例外：名字 md = 21u）之间留多少。量的是墨迹：默认卡上名字（15u）最深的降部（中线下 9.17u）到英雄行
# （13u）最高的升部（拉丁字母中线上 5.67u，中文 6.17u），三层行 16 − 9.17 − 5.67 = 1.16u（中文英雄名 0.66u）、两层行
# 17.5 − … = 2.66u；英雄行到短评 16u（2.16u）。21u 的降部到中线下 12.83u，主角行的行距照这个数放大：最坏的字形对齐下
# 三层行 2.0u（中文英雄名 1.5u）、两层行 3.0u——不小于默认卡上同一对字的最坏情况（tests 里 TEXT 对 TEXT 逐对量）。
# name = 名字到英雄行的行距（三层 / 两层）；cm = 英雄行到短评；cap = 两行胶囊的行距（和默认卡一样，不跟着名字的行距拉开）；
# up / down = 名字放大以后墨迹最多能高出 / 低出它的中线多少（放得下常规的升部、降部和中日韩全角字；带下加符的 Ç / ş、
# 叠了上加符的大写字母放不下 → 这个名字不放大）
HERO_TEXT = {"name": {True: 20.5, False: 21.5}, "cm": 16.0, "cap": 16.0, "up": 11.2, "down": 13.2}
# 卡高到了上限、主角行不能加高时的版式（替代状态 compact）：行高、几条基线、评分条槽和维度条的位置都和默认行一样，名字
# 不放大（默认行的行距放不下 21u 的降部）；只有称号自己画的评分条往下挪 bar_dy（落进短评和维度条之间那段空里）
TIGHT = {"three": {"bar_dy": 2.0}, "two": {"bar_dy": 1.6}}


def hero_lines(y1: float, three: bool, bar_top: float, **more) -> dict:
    """主角行的几条基线（相对行顶）：名字中线 y1 → 英雄行 → 短评 → 评分条。bar_top = 评分条（含它的扎线 / 尺钩）的上沿
    比它的中线高多少：评分条上沿离上一行字的降部 ≥ 1u（13u 字的降部到中线下 8.17u）。胶囊 / 评分 / 场内名次以名字和英雄行
    的中点对齐，两行之间的距离和默认卡一样。"""
    ht = HERO_TEXT
    y2 = y1 + ht["name"][three]
    mid = math.floor(y1 + y2) / 2
    half = ht["cap"] / 2 if three else 8.75
    q = {"y1": y1, "y2": y2, "y_mid": mid, "y_cap": (mid - ht["cap"] / 2, mid + ht["cap"] / 2), "y_score": mid - half, "y_field": mid + half}
    last = y2
    if three:
        last = q["y_cm"] = y2 + ht["cm"]
    q["y_seam"] = math.ceil((last + 8.17 + 1.0 + bar_top) * 2) / 2
    q.update(more)
    return q


def hero_geo(cv, r: dict, q: dict, three: bool, lang: str, compact: bool, geo: dict, tight: dict | None = None) -> dict:
    """主角行的版式（各称号的 Title.hero 共用的那一半）：geo = 称号自己的几条基线；compact → tight（默认 TIGHT，不加高、
    名字不放大）。名字放不下大一号（太宽，或者墨迹高出 / 低出这一行给它留的空）→ 仍用原字号（替代状态 name_sm）。
    名次和评分条都由称号自己画。"""
    big = not compact and name_big(cv, r, q, lang)
    if not big:
        state(cv, "name_sm")
    if compact:
        q.update((tight or TIGHT)["three" if three else "two"], tight=True)
    else:
        q.update(geo["three" if three else "two"])
    q.update(rank=False, bar=False, sm=q["md"] if big else q["sm"])
    return q


def name_big(cv, r: dict, q: dict, lang: str) -> bool:
    """主角行的名字放不放得下大一号（md）：不截断、墨迹不出这一行给它留的空才放大；放不下 → 仍用原字号（D9 的替代状态
    "name_sm"，调用方记）。"""
    name, _alt = cv.ty.name(r["name"], r["champion"], lang)
    if r.get("bot"):
        name = r["champion"] or name
    wt = charts.REPORT_FONTS["name_weight"]
    if cv.ty.width(name, q["md"], weight=wt) > q["name_r"] - q["name_x"]:
        return False
    up, down = ink_span(cv, name, q["md"], weight=wt)
    return up <= HERO_TEXT["up"] and down <= HERO_TEXT["down"]


def ink_span(cv, s: str, u: float, font: str = "sans", weight: int = 400) -> tuple:
    """一行字的墨迹比它的中线高出 / 低出多少（u）：按字形的包围盒算（不画）。"""
    k = cv.k
    base = u * charts.REPORT_FONTS["ink"]["display" if font == "display" else "num" if font == "num" else "sans"]
    top, bot = 0.0, 0.0
    for f, t, _r in cv.ty.runs(s, u, font, weight):
        if not t.strip():
            continue
        _x0, y0, _x1, y1 = f.getbbox(t, anchor="ls")
        top, bot = min(top, y0), max(bot, y1)
    return -top / k - base, bot / k + base


def text_on(im, cv, origin: tuple, x: float, y: float, s: str, u: float, fill: tuple, font: str = "num", weight: int = 600,
            anchor: str = "m") -> None:
    """在一小块图（左上角 = 卡上的 origin u）上写字（动图帧里跟着构造一起动的名次数字）。动图帧是雷达线程池并行画的，
    所以不用 cv.ty（那是主线程的字体对象）：每个线程用自己的一份（type_here）。"""
    from PIL import ImageDraw
    with own_text():
        type_here(cv.k).draw(ImageDraw.Draw(im), x - origin[0], y - origin[1], s, u, fill, font, weight, anchor)


_TYPE_TL = threading.local()


def type_here(k: float):
    """当前线程自己的排字对象（charts._Type：字体对象按线程各一份，FreeType 的 face 不保证线程安全）。"""
    got = _TYPE_TL.__dict__
    if k not in got:
        got[k] = charts._Type(k)
    return got[k]


def name_chip(cv, slot: dict, tok: dict, kind: str) -> tuple:
    """行装饰（D6）里名字底下的底托：比行底深一档的一枚小牌，右端的收头按家族（art.plaque_shape 的 kind），下沿一道称号色
    细线。只垫在名字那一层底下（英雄行、胶囊都不碰）。返回它的框。"""
    q = slot["q"]
    y = slot["y"] + q["y1"]
    hh = q["sm"] / 2 + 2.6
    x0, x1 = q["name_x"] - 3.0, min(q["name_x"] + slot["name_w"] + 6.5, q["name_r"] + 4.0)
    face = tuple(cv.face)
    body = RS._mix(face, DEEP, .42)
    L = layer(cv, (x0 - 1, y - hh - 1, x1 + 1, y + hh + 1), surface=True)
    from . import art
    shape = art.plaque_shape(kind, x0, y - hh, x1, y + hh)
    if kind in ("swallow", "scallop"):                     # 只收右端：左端是直边（贴着身份色条）
        shape = [(x0, y - hh)] + [p for p in shape if p[0] > (x0 + x1) / 2] + [(x0, y + hh)]
    L.fill(shape, body)
    L.fill(_below(shape, y + hh - .5), RS._mix(body, tok["accent"], .6))
    L.commit()
    redraw(cv)
    return x0, y - hh, x1, y + hh


def _below(pts: list, ym: float) -> list:
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        a, b = y0 >= ym, y1 >= ym
        if a:
            out.append((x0, y0))
        if a != b:
            t = (ym - y0) / (y1 - y0)
            out.append((x0 + (x1 - x0) * t, ym))
    return out


def clear_bar(cv, slot: dict) -> None:
    """把这一行默认的评分条填充还原成底槽（行装饰换成本族的评分条之前）。"""
    a, _xe, b, sy = slot["bar"]
    k = cv.k
    bx = (math.floor((a - .5) * k), math.floor((sy - 1.01) * k), math.ceil((b + .5) * k), math.ceil((sy + 1.01) * k))
    cv.img.paste(ground_ref(cv, bx), bx[:2])
    redraw(cv)
    cv.d.line([(a * k, sy * k), (b * k, sy * k)], fill=slot["track"], width=max(1, round(k)))


# 评分条一带的件（绳头 / 起头的扎线、尺头的星）离这一行的字至少多远（u）。量法和 tests 的 _clearance 一样：装饰 = 画之前 /
# 画之后有差别的像素（灰度差 > 2），字 = 墨迹灰度 > 40，往外长 CM_CLEAR 个 u（切比雪夫距离）。版式按「最深的降部 8.17u」排好了
# 评分条的位置，但扎线 / 星比条本身往上多出一截，正好在它上面的 g / j / p / q / y（短评、两层行的英雄行）会贴上去（HARDENING F3）
CM_CLEAR = 1.0
CM_MOST = 2.0                                       # 最多往下让这么多（u）：再往下就挨到维度条 / 下一行了，不再让


class _At:
    """把 charts._Type.draw 的画布像素坐标整数平移到一张小遮罩上（小数部分不动：字形的栅格化和画在整张画布上一样）。"""

    def __init__(self, d, ox: int, oy: int):
        self.d, self.ox, self.oy = d, ox, oy

    def text(self, xy, *a, **kw):
        return self.d.text((xy[0] - self.ox, xy[1] - self.oy), *a, **kw)


def row_ink(cv, slot: dict, px: tuple):
    """这一行写过的字（charts._rows_rift 记在 slot["ink"]：名字、英雄行、称号、评分、短评、维度条的字）在画布像素框 px 里的
    墨迹（L 遮罩），按原来的位置、字号、字体照画一遍。没记 → None。"""
    from PIL import Image, ImageDraw
    got = slot.get("ink")
    if not got:
        return None
    m = Image.new("L", (max(1, px[2] - px[0]), max(1, px[3] - px[1])), 0)
    d = _At(ImageDraw.Draw(m), px[0], px[1])
    for x, y, s, u, font, weight, anchor, ls in got:
        cv.ty.draw(d, x, y, s, u, 255, font, weight, anchor, ls)
    return m


def dilate(m, r: int):
    """L 遮罩按切比雪夫距离往外长 r 像素：逐像素等于 m.filter(ImageFilter.MaxFilter(2 * r + 1))（那个滤波在图边按边上的
    像素补齐，等于只在图里取窗口里的最大值；这里先横后竖各取一次窗口最大值，窗口出图的部分补 0，不改变最大值）。
    13×13 的 MaxFilter 在约 900×60 px 的一块上要 13 ms，这样不到 1 ms（审查 PR 120 加固第 1 条：cm_drop 不用让位时也要约 50 ms）。"""
    from PIL import Image, ImageChops
    w, h = m.size
    for horiz in (True, False):
        out = m
        for d in range(1, r + 1):
            for s in (d, -d):
                sh = Image.new("L", (w, h), 0)
                sh.paste(m, (s, 0) if horiz else (0, s))
                out = ImageChops.lighter(out, sh)
        m = out
    return m


def cm_drop(cv, slot: dict, box: tuple, paint: Callable, most: float = CM_MOST) -> float:
    """评分条一带的一件东西要往下让多少（u），才离这一行的字 ≥ CM_CLEAR。paint(img, origin, dy) = 把它往下挪 dy 画到 img 上
    （img 的左上角在卡上的 origin，u）；box（u）要包住它和它上面那一截字。先在 box 这一小块的拷贝上试画（画布不动）：
    够远 → 0.0（调用方照原位置画，和原来逐字节相同）；不够 → 按整像素往下让到够为止；让到 most 也不够（挨着的字在它
    下面）→ 0.0，不挪。"""
    from PIL import ImageChops
    px = box_px(cv, box)
    ink = row_ink(cv, slot, px)
    if ink is None:
        return 0.0
    text = ink.point(lambda v: 255 if v > 40 else 0)
    tb = text.getbbox()
    if not tb:
        return 0.0
    k = cv.k
    r = max(1, round(CM_CLEAR * k))
    reach = (tb[0] - r, tb[1] - r, tb[2] + r, tb[3] + r)      # 字的墨迹往外长 r 以后最多到哪（外面「离字 < 1u」一定是空的）
    near = []                                                   # 「离字 < 1u」的遮罩：真碰到可能相交时才算一次
    base = cv.img.crop(px)
    base_rgb = base.convert("RGB")
    origin = (px[0] / k, px[1] / k)

    def hit(dy: float) -> bool:
        im = base.copy()
        paint(im, origin, dy)
        orn = ImageChops.difference(im.convert("RGB"), base_rgb).convert("L").point(lambda v: 255 if v > 2 else 0)
        ob = orn.getbbox()
        if not ob or ob[0] >= reach[2] or ob[2] <= reach[0] or ob[1] >= reach[3] or ob[3] <= reach[1]:
            return False                                        # 装饰和字隔得比 1u 远：不用量
        if not near:
            near.append(dilate(text, r))
        return ImageChops.multiply(orn, near[0]).getbbox() is not None
    if not hit(0.0):
        return 0.0
    for n in range(1, math.floor(most * k) + 1):
        if not hit(n / k):
            return n / k
    if not getattr(cv, "cm_gave_up", False):                  # 让到底还碰：挨着的字在它下面（短评池里没有这种字），原地不动。
        cv.cm_gave_up = True                                    # 每张卡记一次，以后池子里加了文案出问题看得出来（审查建议第 4 条）
        log.info("行装饰让到 %.1fu 仍离这一行的字不到 %.0fu（第 %s 名那一行），原地不动", most, CM_CLEAR, slot["row"].get("rank"))
    return 0.0


def rrect(x0: float, y0: float, x1: float, y1: float, r: float, n: int = 6) -> list:
    """圆角矩形。"""
    return (arc(x1 - r, y0 + r, r, -90, 0, n) + arc(x1 - r, y1 - r, r, 0, 90, n) + arc(x0 + r, y1 - r, r, 90, 180, n)
            + arc(x0 + r, y0 + r, r, 180, 270, n))


def mark_over(cv, im, origin: tuple, before) -> None:
    """im（左上角 = 卡上的 origin u，和 before 同大）里刚画了压过结果字标的东西：把字标（连外发光）重新盖回去，只盖在
    刚才改过的像素上（别处的字标已经在底里，不叠第二遍）。"""
    from PIL import ImageChops
    mk = getattr(cv, "mark", None)
    if not mk:
        return
    k = cv.k
    ox, oy = round(origin[0] * k), round(origin[1] * k)
    px, py = mk["pos"]
    mw, mh = mk["img"].size
    if px >= ox + im.width or py >= oy + im.height or px + mw <= ox or py + mh <= oy:
        return
    changed = ImageChops.difference(im.convert("RGB"), before.convert("RGB")).convert("L").point(lambda v: 255 if v else 0)
    top = im.convert("RGBA")
    top.alpha_composite(mk["img"], (max(0, px - ox), max(0, py - oy)), (max(0, ox - px), max(0, oy - py)))
    im.paste(top.convert(im.mode), (0, 0), changed)


def rect(x0: float, y0: float, x1: float, y1: float) -> list:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# ---------------------------------------------------------------- 不是第一名时自己那一行的「行模块」（变体 B；report_diamond.OWN_ROW / OWN_ROW_BY_TITLE）
# 行模块（6b 起）= 三件小东西，三个称号同一种构成、各自的材质：一枚名次牌（名次数字坐在里面：旗 / 吊牌 / 补子）+ 名字底下
# 的一小件（不超过名字那一截）+ 本族的评分条。字号、几条基线、行高都和默认行一样（不加高）。第 5–6 轮它是信息带底下的
# 一整块面（BAND 那个框），两次盲测里都把第一眼从没有称号的第一名拉走——现在没有整条的面，左页边里也什么都不画。
# BAND 还留着当尺子：x0 = 名次牌最靠左能到哪（在左页边 platinum.LANE_R 右边，所以五张画布和默认卡上位置相同）；
# top = 名次牌 / 织标的上沿比行顶高多少；x1 / foot / clear = 信息带的右缘、下沿、离上一行主角面多远（测试里量范围用）
BAND = {"x0": 16.0, "x1": COL_R + 8.0, "top": .5, "foot": 4.2, "clear": 1.5}
# 行模块里各样东西之间最少留多少（u；tests 里按像素量）：rank = 名次数字的墨迹到名次牌的边、到牌里它下面的那样东西
# （燕尾口 / 牌脚的绳 / 立水），也是评分条到信息带里不带降部的字；above / score / comment = 第 5–6 轮整块面的几个间距（留着备查）
OWN_GAP = {"above": 1.0, "score": 5 / 3, "rank": 5 / 3, "comment": 5 / 3}


def band_box(cv, slot: dict, foot: float | None = None) -> tuple:
    """这一行信息带的范围（u；名次牌 / 织标的上沿取它的上沿）。紧跟在主角行下面的那一行：上沿让开主角面的下沿（远古之怒
    的鳞弧垂下来 4.4u）。"""
    q, y = slot["q"], slot["y"]
    yt = y - BAND["top"]
    hero = getattr(cv, "hero", None)
    if hero and hero.get("row") is not slot["row"]:
        low = hero.get("foot", hero["edge"])
        if low < y + 4:                                    # 主角面就在这一行的上面
            yt = max(yt, min(low + BAND["clear"], y))
    return BAND["x0"], yt, BAND["x1"], y + q["y_seam"] + q.get("bar_dy", 0) + (BAND["foot"] if foot is None else foot)


def stitches(L: Layer, pts: list, color: tuple, on: float = 2.0, off: float = 1.5, w: float = .5, alpha: float = 1.0) -> None:
    """沿折线的一道平针：一针一针的短线（针长 on、针距 off、线粗 w）。两头各留半个针距。"""
    P = Path(pts)
    m, d = L.new()
    s = off / 2
    while s + on <= P.total + 1e-6:
        L.stroke(d, [P.pt(s), P.pt(s + on)], w, cap=False)
        s += on + off
    L.paint(m, color, alpha)


def glint(L: Layer, x0: float, x1: float, y0: float, y1: float, p: float, amt: float = .5, w: float = 3.2) -> None:
    """行装饰的小动效：一道窄的亮带从 x0 走到 x1（p = 0–1；两头淡入淡出，p = 0 / 1 时什么都不画）。三档平涂，不是渐变光晕。"""
    a = amt * bump(p, 0, 1)
    if a <= .004:
        return
    xc = x0 + (x1 - x0) * p
    for hw, al in ((w / 2, .35), (w / 3, .5), (w / 7, .9)):
        L.fill(rect(max(x0, xc - hw), y0, min(x1, xc + hw), y1), WHITE, al * a)


@dataclasses.dataclass(frozen=True)
class Own:
    """一个钻石称号的行模块（变体 B）。geo(cv, row, q) → 这一行的版式覆盖（名次 / 评分条谁画、字压在浅色面上时的色值；
    几条基线和字号不许动）；under(cv, slot, tok, lose) → 字底下的小件（名字的底托 / 织标、名次牌的牌面），返回
    {"face"（这一行的字按它预混：没有整条的面时 = 卡的底色）, "dims_face", "box"}；
    deco(cv, slot, tok, lose, mode) → 字画完以后的名次牌和评分条（mode: "full" = 左页边空着；"nolane" = 页边被别人占着——
    行模块不在页边里画东西，两种 mode 画出来一样），可以返回行内小动效。"""
    geo: Callable
    under: Callable
    deco: Callable


# ---------------------------------------------------------------- 每个钻石称号登记的一条（REVIEW2 C6：一处登记，画法各在自己的文件里）
@dataclasses.dataclass(frozen=True)
class Title:
    """一个钻石称号的全部画法。charts / report_skin 只通过包的入口调它们；加一个称号 = 一个 hf_*.py + title_visual.DIAMOND 一行。
    ground = {"win" / "lose": (L, C, h)} 数据区底色（OKLCH；D5：可以动明度）；
    hero(cv, row, q, three, lang, compact) → 主角行的版式覆盖（D2；None = 这一行按默认版式；compact = 不许加高）；
    under(cv, slot, tok, lose) → 主角行字底下的面（返回 {"face", "dims_face", "box"} 或 None）；
    over(cv, slot, tok, lose) → 主角行的字画完以后画的东西（名次组合、评分条）；
    header(cv, tok, lose) → 页眉的构造（D1：下沿轮廓、落进数据区的那一处、接缝）；
    plaque = 称号名牌两端的形状（art.PLAQUE_ENDS 的键）；
    build(cv, w, h, tok, lose) → 卡定高之后画的构造（贯穿线、卡底），返回瞬间的 patches 或 None；
    foot(cv) → 卡底要多留的高度；
    row_under / row_deco(cv, slot, tok, lose, mode) → 不是第一名时自己那一行的装饰（D6），row_deco 可以返回行内小动效；
    radar_mark(sub, x, y, tok) → 右栏里主人那一格图例上的记号（D5）；
    lane(cv, row) → 这张画布的贯穿线占不占这一行的左页边（占了：那一行的行装饰不在页边放小组合）；None = 不占；
    own = 行模块（变体 B：不是第一名时自己那一行的重一档的做法，见 Own）；None = 这个称号只有行装饰；
    motif = 母题的画法（胶囊尖角 / 名牌 / 记号共用）；states = 这张画布可能落在的状态名（D9）；
    top = 页眉的构造一直垂到主角行（峡谷之星的奖旗）：主角行不是本队第一行时不画这张画布（中间那一行会被盖住）。"""
    tid: str
    ground: dict
    hero: Callable
    under: Callable
    over: Callable
    header: Callable
    build: Callable
    row_under: Callable
    row_deco: Callable
    motif: Callable
    plaque: str = "plain"
    foot: Callable | None = None
    radar_mark: Callable | None = None
    lane: Callable | None = None
    cap_ends: tuple = ("l", "r")
    states: tuple = ("full",)
    own: Own | None = None
    top: bool = False
    # 宗师画布（title_visual.GRANDMASTER）：整张卡自己画，不走钻石的页眉布 / 名牌 / 金属框。
    # paint_ground(cv, lose) → 替代 report_diamond.ground 的底色那一段（铺整张卡、声明页眉版式和雷达垫底），返回信息条要让出的宽；
    # paint_canvas(cv, w, h, cut, tok, lose) → 替代 report_diamond.canvas 的全部（卡定高之后的整张卡底）。None = 钻石的画法。
    paint_ground: Callable | None = None
    paint_canvas: Callable | None = None


def ground_base(spec: Title, lose: bool) -> tuple:
    return snap(lch(*spec.ground["lose" if lose else "win"]))
