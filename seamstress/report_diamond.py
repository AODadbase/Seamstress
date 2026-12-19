"""名人堂分层战报 ③a 期：钻石档试点，第 2 轮（hof-report-skins/PHASE3-PLAN.md；交审 phase3/pilot2/PILOT2.md）。

三个试点称号各有一个**自己的构造**（不是「铂金 + 外框 + 一根线」），都从称号自己的故事来（title_visual.TITLES[…].story）：
- 峡谷之星「全场最亮的那个人」：第一名那一行整行做成一块**受光的铭牌**（从外框内沿铺到分栏线，右上剪角，一圈金属边），
  左端是一面深色的星旗：名次数字在旗上，下面缝一颗大星，旗底剪成燕尾。页眉接缝是一道钉珠线。
  动图：光顺着星旗流下来，星亮一下，再一道斜光扫过名字那一栏。
- 灵魂羁绊「我和一个固定搭档」：页眉接缝整条是一根**两股捻绳**，钻到字标后面、从左页边垂下来，把第一名和搭档两个人的
  评分条系在一起（各用扎线扎一处）。没有搭档 → 绳只走页眉，绳头在字标右边收成一个绳圈。动图：一道张力沿绳传过去。
- 远古之怒「远古龙」：卡多出一截**下摆**（龙袍的海水江崖：立水斜纹 + 两排鳞形的浪），页眉接缝是盘金的双线。
  动图：浪后面涌起一道更高的浪，沿下摆推过去。
四层都挂在一个开关后面（ENABLED，默认关；关着时所有出图和 main 逐字节相同，有测试）：
1. 胶囊母题（capsule_motif）：两端收尖的胶囊尖角里一枚本称号的小母题（缝出来的星 / 平结 / 两片半叠的鳞）。
2. 行装饰（row_deco，不是第一名也有）：总评分条换成本族线迹 + 称号端点（长度仍 = 评分）、行左缘一段本族线迹的布边、
   名字后一枚小记号（名字太长放不下 → 挪到本行左页边）。≥ 3 行带装饰时非画布主人的行只留评分条线迹。
3. 画布（本队第一名是试点钻石时）：数据区底色（平涂，对默认藏青 OKLab ΔE ≥ .04）、指名金属的外框（斜接角，不贴角饰）、
   页眉旗尾（形状读 title_visual.HEADER）+ 称号自己的接缝、上面说的构造（row_under / CANVAS[…]["build"]）。
4. 动图里的「标志性瞬间」（cv.sig）：第 0 帧 = 静态图的落定状态，动的东西作用在落定状态上、播完回到落定状态；
   雷达转回第一名之前再短短呼应一次。

只在 **Discord 横版整卡**（维度条版、带结果字标、非斗魂）生效；竖版、本机小窗、斗魂退回铂金画法（report_skin.Skin.is_diamond）。
画法规则（PLAN §13）：全部程序自绘（布、线、绳、珠、金属边），没有粒子贴图；光从左上来；大面积一律平涂（动图是 256 色，渐变会断成
色带）；所有装饰离字形可见墨迹 ≥ 1u；动图里会动的区域避开字密的地方（每帧要重写的字节 ∝ 这一帧扫过的字形边数）。
只用 Pillow（CI 不装 numpy）。"""
from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import functools
import math
from typing import Callable

from . import charts, title_visual as V
from . import report_skin as RS

# ---------------------------------------------------------------- 开关（PM 12-19：钻石画布不得早于宗师上线）
# 胶囊母题、行装饰、画布、标志性瞬间全部读这一个开关。默认关：关着时任何出图都不进本模块的画法，和 main 逐字节相同（有测试）。
ENABLED = False
_SUSPEND = contextvars.ContextVar("diamond_suspend", default=False)


def enabled() -> bool:
    """钻石四层画不画。唯一的读法（report_skin._pilot / charts._row_plan 都经过这里）。"""
    return bool(ENABLED) and not _SUSPEND.get()


@contextlib.contextmanager
def suspended():
    """这一段里按「开关关着」出图（charts.render_card：钻石层把动图挤出默认档时，整张卡退回不带钻石层的画法）。"""
    tok = _SUSPEND.set(True)
    try:
        yield
    finally:
        _SUSPEND.reset(tok)


GOLD = charts._rgb(charts.S["gold"])
WHITE = (255, 255, 255)
SS = 2                                              # 小图层再超采样 2 倍（画布本身已是导出的 2 倍）→ 导出后 4 × 4 抗锯齿
_mix = RS._mix
_W = charts.S["wide"]

# 外框（u；都落在导出整像素上：1/3u = 1 px）：外暗线 → 3u 金属倒角带 → 暗槽 → 称号色嵌线
FRAME = {"dark": 2 / 3, "bevel": 3.0, "groove": 1 / 3, "hair": 1 / 3}
FW = sum(FRAME.values())                            # 外框总宽
LANE_X = (FW + _W["margin"][0] + 3.6) / 2           # 左页边（外框内沿和名次数字之间那条窄道）的中线
# 行装饰：bar_h = 评分条线迹的总高；bar_dy = 线迹中线比评分缝线低多少（短评的降部在缝线上面 2.3u，线迹整体往下让）；
# end / end_dy = 端点母题的半径 / 圆心比缝线低多少（挂在评分位置下面）；mark = 名字后记号的半径 / 离名字的距离；
# edge_w = 行左缘那段线迹布边的宽；halo = 按字形挖空的外扩；quiet_at = 带装饰的行数到这个数，非主人行降为安静版
ROW = {"bar_h": 3.0, "bar_dy": .5, "end": 2.7, "end_dy": 1.7, "mark": 3.2, "mark_gap": 5.0, "edge_w": 4.4, "edge_x": FW + 3.0,
       "halo": 1.0, "quiet_at": 3}
# 页眉旗尾：页眉布不铺到右边，在 cut 处收成本族的旗尾（最远伸到 tip）；织唛整体左移 tag 让出来
TAIL = {"cut": _W["margin"][1] - 4.0, "tip": _W["w"] - 7.0, "tag": 12.0}
# 评分条 / 行装饰的颜色离金色（「本队该维最高」）太近时改用 ink：OKLab ΔE < de，或色相差 < hue°（REVIEW 必改 6）
GOLD_NEAR = {"de": .15, "hue": 40.0}
# 标志性瞬间（动图）：gap = 字标扫完之后停多久再播；tail = 播完之后这一段至少还剩多久；echo_n = 呼应几帧（雷达转回第一名的
# 过渡帧之前紧挨着播）。tiers = 体积超限时依次降到的档：m = 主瞬间几帧、step = 每帧 ms、echo = 要不要呼应（None = 整个不播，
# 卡停在静态图的落定状态）；rich = 预算放宽（≥ rich_at 字节）时才用的档：更密的帧 + 每次雷达换人都呼应一次（PM 12-19：
# 只量、不上线，默认预算仍是 1 MB）；pad = 每帧切块四周多带的 u
SIG = {"gap": 900, "tail": 400, "echo_n": 6,
       "tiers": ({"m": 12, "step": 80, "echo": "owner"}, {"m": 12, "step": 80, "echo": None}, {"m": 8, "step": 120, "echo": None}, None),
       "rich": {"m": 24, "step": 40, "echo": "every"}, "rich_at": 2 * 1024 * 1024, "pad": 2}


@dataclasses.dataclass(frozen=True)
class Moment:
    """标志性瞬间的协议：charts.sig_plan / _motion_gif / _gif_encode 只认这几个字段（REVIEW 必改 15）。
    patches(kind, p, scale) → [((x, y) 导出像素, RGB 图)]：kind = "m"（主瞬间）/ "e"（呼应），p ∈ (0, 1) 是进度；
    返回这一帧相对落定状态改到的几小块。p → 0 / 1 时必须回到落定状态（帧 0 = 静态图，不擦掉重画）。"""
    tid: str
    patches: Callable[[str, float, int], list]
    tiers: tuple
    rich: dict
    rich_at: int
    gap: int
    tail: int
    echo_n: int
    mate: object = None


_MOMENT_SIG = ("tiers", "rich", "rich_at", "gap", "tail", "echo_n")


def _ease(t: float) -> float:
    """缓入缓出（smootherstep）：首尾速度为 0。"""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


def _span(p: float, a: float, b: float) -> float:
    """p 落在 [a, b] 里的进度（0–1，线性）。"""
    return max(0.0, min(1.0, (p - a) / (b - a))) if b > a else float(p >= b)


# ---------------------------------------------------------------- 颜色
def _lch(L: float, C: float, h: float) -> tuple:
    return V.from_oklab(L, C * math.cos(math.radians(h)), C * math.sin(math.radians(h)))


def delta_e(a: tuple, b: tuple) -> float:
    """OKLab 欧氏色差。"""
    return math.dist(V.to_oklab(a), V.to_oklab(b))


def _hue(c: tuple) -> float:
    _L, a, b = V.to_oklab(c)
    return math.degrees(math.atan2(b, a)) % 360


def gold_like(c: tuple) -> bool:
    """这个颜色会不会被读成金色维度条：对 S["gold"] 的 OKLab ΔE < .15，或色相差 < 40°。"""
    dh = abs(_hue(c) - _hue(GOLD)) % 360
    return delta_e(c, GOLD) < GOLD_NEAR["de"] or min(dh, 360 - dh) < GOLD_NEAR["hue"]


def row_colors(tok: dict) -> dict:
    """行装饰用的颜色。body = 线迹 / 布边 / 记号的主体：称号 accent；accent 离金色太近（gold_like）→ 改用 ink（浅色），accent 只留在
    端点上。second = 双股线迹（捻线 / 绳）的另一股：同色往 enamel 压深——粉 / 白相间读成拐杖糖，同色深浅两股才像绳。"""
    near = gold_like(tok["accent"])
    body = tok["ink"] if near else tok["accent"]
    return {"body": body, "second": _mix(body, tok["enamel"], .62), "end": tok["accent"], "near_gold": near}


def _snap(c: tuple) -> tuple:
    """大面积底色的每个通道都落在 4 的倍数上。Pillow 往固定调色板上量化时按每通道 6 位（4 级一格）查最近色：缩小出来的字边
    会带一圈比底色高 1–3 级的像素，底色在格子底部时它们和底色同格、并成一个色号；否则掉进隔壁格，每个字边多出一圈色号变化
    （实测整卡 GIF 第 0 帧差 10–20 KB）。"""
    return tuple(v - v % 4 for v in c)


# 数据区底色（平涂）：按底布材质（title_visual.TITLES[…].material）给 OKLCH 目标值（L, C, h），胜 / 负各一组。
# 默认藏青 = (.248, .076, 270°)。门槛（REVIEW 必改 2）：对默认藏青 ΔE 胜 ≥ .04、负 ≥ .03；不比藏青暗太多（雷达叠图的半透明填充
# 压在越暗的底上，动图里每帧变化的像素越多、越费字节）；muted 字 ≥ 4.5、曲线和置顶雷达线 ≥ 3（test_contrast_on_diamond_ground）。
GROUND = {
    "brocade": {"win": (.262, .118, 263), "lose": (.258, .108, 264)},     # 峡谷之星：织锦的宝蓝——比藏青更饱和、更蓝
    "linen":   {"win": (.250, .082, 304), "lose": (.250, .066, 296)},     # 灵魂羁绊：染过的亚麻，藏青往绛紫偏
    "kesi":    {"win": (.228, .040, 262), "lose": (.230, .034, 266)},     # 远古之怒：龙袍的石青——发黑的青，橙铜色压在上面最干净
}


def ground_base(tid: str, lose: bool) -> tuple:
    return _snap(_lch(*GROUND[V.TITLES[tid].material]["lose" if lose else "win"]))


# 外框金属：每个称号指名一种（title_visual.DIAMOND[…].metal），不拿金色和称号色取平均（第 1 轮峡谷之星混出了卡其色）
METAL = {"platinum": (0xE2, 0xE9, 0xF4), "rose_gold": (0xE8, 0xB0, 0xA0), "bronze": (0xC8, 0x8E, 0x56)}


def metal(tid: str, lose: bool) -> dict:
    """外框金属的几档明暗：上 / 左亮、下 / 右暗。负场金属先压灰（保留一点色相）。"""
    m = METAL[V.DIAMOND[tid]["metal"]]
    if lose:
        g = round(.3 * m[0] + .5 * m[1] + .2 * m[2])
        m = _mix(m, (g, g, g + 6), .62)
    return {"hi": _mix(m, WHITE, .55), "top": m, "mid": _mix(m, RS.DEEP, .26), "low": _mix(m, RS.DEEP, .48),
            "lo": _mix(m, RS.DEEP, .64), "dark": _mix(RS.DEEP, m, .10)}


# ---------------------------------------------------------------- 小图层（局部超采样）
class _Layer:
    """在 img（画布分辨率 k，左上角 = 卡上的 origin u）的 box（u）里画：遮罩画在 SS 倍上，BOX 缩回后按色贴到暂存块，commit 一次贴回。"""

    def __init__(self, img, k: float, box: tuple, origin: tuple = (0, 0), ss: int = SS, keep: tuple | None = None):
        """keep = (挖空遮罩, 它左上角在卡上的画布像素坐标)：之后 paint 默认都乘上它（字形上不透明度 0）。"""
        ox, oy = origin
        self.img, self.k, self.ss = img, k, ss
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
        return (x - self.ux) * self.s, (y - self.uy) * self.s

    def poly(self, d, pts, fill: int = 255) -> None:
        d.polygon([self.pt(x, y) for x, y in pts], fill=fill)

    def stroke(self, d, pts, w: float, fill: int = 255, cap: bool = True) -> None:
        """折线：宽 w（u），圆接头；cap = 两端补圆头。"""
        q = [self.pt(x, y) for x, y in pts]
        wd = max(1, round(w * self.s))
        if len(q) > 1:
            d.line(q, fill=fill, width=wd, joint="curve")
        if cap:
            r = wd / 2
            for x, y in (q[0], q[-1]):
                d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    def dot(self, d, x: float, y: float, r: float, fill: int = 255) -> None:
        cx, cy = self.pt(x, y)
        d.ellipse([cx - r * self.s, cy - r * self.s, cx + r * self.s, cy + r * self.s], fill=fill)

    def paint(self, m, color, alpha: float = 1.0, keep=True) -> None:
        """keep：True = 用图层自带的挖空遮罩（没有就不挖）；False = 不挖；也可以直接给一张遮罩。"""
        from PIL import Image, ImageChops
        if m.size != self.size:
            m = m.resize(self.size, Image.BOX)
        if alpha < 1:
            m = m.point(lambda v: round(v * alpha))
        keep = self.keep if keep is True else (None if keep is False else keep)
        if keep is not None:
            m = ImageChops.multiply(m, keep)
        self.region.paste(tuple(color) + (255,), (0, 0), m)

    def commit(self) -> None:
        self.img.paste(self.region, self.px[:2])


def _redraw(cv) -> None:
    from PIL import ImageDraw
    cv.d = ImageDraw.Draw(cv.img)


class _Path:
    """一条折线按弧长取点：pt(s, t) = 沿线走 s、再往左法线方向偏 t 的点（s 出了两头按端点的切线延长）。"""

    def __init__(self, pts: list):
        self.pts = pts
        self.cum = [0.0]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(x1 - x0, y1 - y0))
        self.total = self.cum[-1]

    def frame_at(self, s: float) -> tuple:
        """→ (x, y, 切线 tx, ty)。"""
        cum, pts = self.cum, self.pts
        lo, hi = 0, len(cum) - 1
        if s <= 0:
            i = 0
        elif s >= self.total:
            i = len(pts) - 2
        else:
            while hi - lo > 1:
                mid = (lo + hi) // 2
                lo, hi = (mid, hi) if cum[mid] <= s else (lo, mid)
            i = lo
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        n = (cum[i + 1] - cum[i]) or 1e-9
        tx, ty = (x1 - x0) / n, (y1 - y0) / n
        d = s - cum[i]
        return x0 + tx * d, y0 + ty * d, tx, ty

    def pt(self, s: float, t: float = 0.0) -> tuple:
        x, y, tx, ty = self.frame_at(s)
        return x + ty * t, y - tx * t

    def sub(self, s0: float, s1: float, step: float = .5) -> list:
        n = max(1, math.ceil((s1 - s0) / step))
        return [self.pt(s0 + (s1 - s0) * i / n) for i in range(n + 1)]


# ---------------------------------------------------------------- 线迹（评分条、行左缘的布边、页眉接缝共用；每族一种）
def _st_chevron(L: _Layer, path: _Path, h: float, col: dict, s0: float = 0.0, s1: float | None = None, alpha: float = 1.0) -> None:
    """集结 · 人字针：一个个朝前的人字（和页眉人字纹同一个斜度）。"""
    s1 = path.total if s1 is None else s1
    m, d = L.new()
    s = s0 + .4
    while s + h * .5 <= s1 + 1e-6:
        L.stroke(d, [path.pt(s, h / 2 - .3), path.pt(s + h * .5, 0), path.pt(s, -h / 2 + .3)], .8)
        s += 4.2
    L.paint(m, col["body"], alpha)


def _st_lozenge(L: _Layer, path: _Path, h: float, col: dict, s0: float = 0.0, s1: float | None = None, alpha: float = 1.0) -> None:
    """史诗 · 菱针：一粒粒首尾相接的小菱形（和页眉菱格提花同一个菱）。"""
    s1 = path.total if s1 is None else s1
    m, d = L.new()
    ln, s = 4.6, s0 + .2
    while s + ln * .84 <= s1 + 1e-6:
        L.poly(d, [path.pt(s), path.pt(s + ln * .42, h / 2 - .15), path.pt(s + ln * .84), path.pt(s + ln * .42, -h / 2 + .15)])
        s += ln
    L.paint(m, col["body"], alpha)


def _cord(L: _Layer, path: _Path, w: float, col: dict, s0: float = 0.0, s1: float | None = None, pitch: float | None = None,
          phase: float = 0.0, lit: float = 0.0, shadow: tuple | None = None, alpha: float = 1.0, flat: bool = False) -> None:
    """两股捻绳（羁绊族的线迹；灵魂羁绊的绳也用它）：一节节斜着排的两色绳股（col["body"] / col["second"]），股与股之间一道暗槽，
    受光一侧（左上）一道高光。pitch = 一股沿绳的长度；phase 平移绳股（动图里「捻了半圈」）；lit = 整根提亮（张力经过时）。"""
    from PIL import ImageChops
    s1 = path.total if s1 is None else s1
    if s1 - s0 <= .2:
        return
    pitch = pitch or w * 1.25
    sl = w * .42                                          # 斜度：绳股的分界线沿绳前后各偏 sl
    ctr = path.sub(s0, s1, .6)
    if shadow:                                            # 绳压在布上的影（右下）
        m, d = L.new()
        L.stroke(d, [(x + .55, y + .7) for x, y in ctr], w + .2, cap=False)
        L.paint(m, shadow, .5 * alpha)
    body, db = L.new()
    L.stroke(db, ctr, w, cap=False)
    plies = [L.new(), L.new()]
    groove, dg = L.new()
    i0 = math.floor((s0 - sl - phase) / pitch) - 1
    i = i0
    while phase + i * pitch - sl < s1:
        a, b = phase + i * pitch, phase + (i + 1) * pitch
        quad = [path.pt(a - sl, w / 2 + .4), path.pt(a + sl, -w / 2 - .4), path.pt(b + sl, -w / 2 - .4), path.pt(b - sl, w / 2 + .4)]
        L.poly(plies[i % 2][1], quad)
        L.stroke(dg, [quad[0], quad[1]], .42, cap=False)
        i += 1
    A = _mix(col["body"], WHITE, .55 * lit)
    B = _mix(col["second"], WHITE, .55 * lit)
    for (pm, _pd), c in zip(plies, (A, B)):
        L.paint(ImageChops.multiply(pm, body), c, alpha)
    L.paint(ImageChops.multiply(groove, body), col.get("shade", RS.DEEP), .55 * alpha * (1 - .6 * lit))
    if flat:                                              # 细线迹（评分条 / 布边）：不画明暗两道边——3u 粗看不出来，白花字节
        return
    o = w * .3 * .7071                                    # 圆的：右下背光一道暗边，左上受光一道细高光
    lo, dl = L.new()
    L.stroke(dl, [(x + o, y + o) for x, y in ctr], w * .34, cap=False)
    L.paint(ImageChops.multiply(lo, body), RS.DEEP, .3 * alpha * (1 - .5 * lit))
    hl, dh = L.new()
    L.stroke(dh, [(x - o * .8, y - o * .8) for x, y in ctr], w * .2, cap=False)
    L.paint(ImageChops.multiply(hl, body), WHITE, (.3 + .3 * lit) * alpha)


def _seizing(L: _Layer, cx: float, cy: float, w: float, ax: tuple, offs: tuple, col: tuple, shade: tuple, spread: float = 0.0) -> None:
    """扎线（两根绳并在一起用细线缠几圈扎住）：沿绳的方向 ax（单位向量）在 offs 这几个位置各缠一圈，比绳宽一点、略斜。
    spread > 0 = 松开（各圈往两头散）。"""
    tx, ty = ax
    nx, ny = -ty, tx
    hw = w / 2 + .5
    sh, ds = L.new()
    m, d = L.new()
    for o in offs:
        o *= 1 + .45 * spread
        px, py = cx + tx * o, cy + ty * o
        seg = [(px - nx * hw - tx * .35, py - ny * hw - ty * .35), (px + nx * hw + tx * .35, py + ny * hw + ty * .35)]
        L.stroke(ds, [(x + .45, y + .55) for x, y in seg], 1.4)
        L.stroke(d, seg, 1.3)
    L.paint(sh, shade, .6)
    L.paint(m, col)


def _st_cord(L: _Layer, path: _Path, h: float, col: dict, s0: float = 0.0, s1: float | None = None, alpha: float = 1.0) -> None:
    """羁绊 · 捻线：评分条 / 布边上的一小段两股捻绳。"""
    _cord(L, path, h * .92, col, s0, s1, pitch=4.2, alpha=alpha, flat=True)


STITCH = {"rally": _st_chevron, "bond": _st_cord, "epic": _st_lozenge}


# ---------------------------------------------------------------- 母题（缝出来的星 / 平结 / 两片半叠的鳞）
# 胶囊尖角、名字后记号、评分条端点、织唛方垫共用。画法都接 (L, cx, cy, r, tok, rot, alpha, pose)：pose 是动图里的姿态
# （星 = 芒伸长多少；结 = 松紧），静态图一律 0。
def _m_star(L: _Layer, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0, pose: float = 0.0) -> None:
    """缝出来的星（米字针）：八针从中心的针眼往外走——竖、横四针长（ink），斜向四针短（accent）；不是四芒凹星，也不是五角星。"""
    w = max(.5, r * .22)
    hole = r * .2
    for col, arms in ((tok["accent"], ((45, .56), (135, .56))), (tok["ink"], ((0, 1.0 + .45 * pose), (90, .8 + .3 * pose)))):
        m, d = L.new()
        for deg, ln in arms:
            a = rot + math.radians(deg)
            ux, uy = math.sin(a), -math.cos(a)
            for sg in (1, -1):
                L.stroke(d, [(cx + sg * ux * hole, cy + sg * uy * hole), (cx + sg * ux * r * ln, cy + sg * uy * r * ln)], w)
        L.paint(m, col, alpha)


def _m_knot(L: _Layer, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0, pose: float = 0.0) -> None:
    """平结（两根线互穿）：每根线对折成一个「细颈、圆头」的弯，A（accent）两条腿朝左、B（ink）两条腿朝右，各自的圆头套住
    对方的两条腿；交点一上一下。pose > 0 = 结还松着（两个头各自往外退）。"""
    w = max(.5, r * .2)
    c, s = math.cos(rot), math.sin(rot)
    g = .2 * pose * r
    leg, hx, hr, tail = .27 * r, .3 * r, .58 * r, 1.12 * r

    def P(x, y):
        return cx + x * c - y * s, cy + x * s + y * c

    def arc(sg, a0, a1, n=16):
        return [(sg * (hx + g + hr * math.cos(math.radians(a0 + (a1 - a0) * i / n))), hr * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
                for i in range(n + 1)]

    def rope(sg):
        return [(-sg * tail, -leg), (-sg * .2 * r, -leg)] + arc(sg, -150, 150) + [(-sg * .2 * r, leg), (-sg * tail, leg)]
    for line, col in ((rope(-1), tok["ink"]), (rope(1), tok["accent"])):
        m, d = L.new()
        L.stroke(d, [P(*p) for p in line], w)
        L.paint(m, col, alpha)
    m, d = L.new()                                        # B 压回 A 上面的三处：下面那条腿、头上的两处（一上一下）
    L.stroke(d, [P(.55 * r, leg), P(1.02 * r, leg)], w, cap=False)
    for a0, a1 in ((140, 172), (228, 262)):
        L.stroke(d, [P(*p) for p in arc(-1, a0 - 180, a1 - 180, 5)], w, cap=False)
    L.paint(m, tok["ink"], alpha)


def _scale_pts(cx: float, cy: float, r: float, rot: float) -> list:
    """一片鳞：上缘平、两肩圆、下端收成一个钝尖（rot = 0 尖朝下）。"""
    pts = [(-.8 * r, -.7 * r), (.8 * r, -.7 * r), (.86 * r, .0)]
    pts += [(.86 * r * math.cos(math.radians(a)), .1 * r + .9 * r * math.sin(math.radians(a))) for a in range(10, 80, 10)]
    pts += [(0, 1.02 * r)]
    pts += [(-.86 * r * math.cos(math.radians(a)), .1 * r + .9 * r * math.sin(math.radians(a))) for a in range(70, 0, -10)]
    pts += [(-.86 * r, .0)]
    c, s = math.cos(rot), math.sin(rot)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def _m_scales(L: _Layer, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0, pose: float = 0.0) -> None:
    """两片半叠的鳞（单片鳞脱离了「一排压一排」读成水滴）：后面一片压暗，前面一片 accent，各自下缘一道 ink 亮边。"""
    c, s = math.cos(rot), math.sin(rot)

    def at(x, y):
        return cx + x * c - y * s, cy + x * s + y * c
    rr = r * .66
    for (ox, oy), body in (((-.36 * r, -.2 * r), _mix(tok["accent"], tok["enamel"], .5)), ((.36 * r, .2 * r), tok["accent"])):
        x, y = at(ox, oy)
        m, d = L.new()
        L.poly(d, _scale_pts(x, y, rr, rot))
        L.paint(m, tok["ink"], alpha)
        m, d = L.new()                                    # 鳞身比外廓往根部缩一点 → 下缘露出亮边
        x2, y2 = at(ox, oy - .2 * rr)
        L.poly(d, _scale_pts(x2, y2, rr * .86, rot))
        L.paint(m, body, alpha)


# kind → (画法, 胶囊里放哪几头, 胶囊里的半径系数, 占的半宽系数, 织唛方垫里的半径, 评分条端点的朝向)
MOTIF = {
    "star":   {"draw": _m_star,   "cap_ends": ("r",),     "cap_r": 1.2, "half_w": 1.0, "tag_r": 6.4, "end_rot": 0.0},
    "knot":   {"draw": _m_knot,   "cap_ends": ("l", "r"), "cap_r": 1.0, "half_w": 1.05, "tag_r": 6.4, "end_rot": 0.0},
    "scales": {"draw": _m_scales, "cap_ends": ("l", "r"), "cap_r": 1.0, "half_w": 1.0, "tag_r": 5.8, "end_rot": 0.0},
}


def motif_of(tid: str) -> dict:
    return MOTIF[V.DIAMOND[tid]["motif"]]


def capsule_motif(cv, lay: dict, X0: float, Y0: float, X1: float, Y1: float, tok: dict) -> None:
    """钻石胶囊的母题：画在尖角里（胶囊轮廓之内，不占字的留白）。两行的胶囊尖角更深、字离尖角更近：母题不跟着放大，
    并且整枚退到字的左 / 右缘 1.2u 之外。"""
    mo = motif_of(lay["tid"])
    half = (Y1 - Y0) / 2
    q = half * RS.CAP["point"]
    cy = (Y0 + Y1) / 2
    r = min(q * .52, half * .34, 3.4) * mo["cap_r"]
    room = min(lay["left"], lay["right"]) - 1.2           # 尖端到字之间能用的宽
    c = min(q * .72, room - r * mo["half_w"])             # 母题中心离尖端多远：右缘不越过 room
    L = _Layer(cv.img, cv.k, (X0, Y0, X1, Y1))
    for end in mo["cap_ends"]:
        mo["draw"](L, X0 + c if end == "l" else X1 - c, cy, r, tok)
    L.commit()
    _redraw(cv)


def tag_slot(tid: str):
    """织唛左端的方垫里画本称号的母题（report_skin._tag 的 emblem_slot 回调）。"""
    def draw(cv, x0, y0, x1, y1):
        tok = RS.tokens(tid, RS.lost(getattr(cv, "head", None) or {}))
        cv.rect(x0, y0, x1, y1, _mix(RS.DEEP, tok["enamel"], .46))
        cv.rect(x1 - 1 / 3, y0, x1, y1, _mix(RS.DEEP, tok["enamel"], .85))
        mo = motif_of(tid)
        L = _Layer(cv.img, cv.k, (x0, y0, x1, y1))
        mo["draw"](L, (x0 + x1) / 2, (y0 + y1) / 2, mo["tag_r"], tok)
        L.commit()
        _redraw(cv)
        cv.tag_slot = (x0, y0, x1, y1)
    return draw


# ---------------------------------------------------------------- 底色、挖空
def ground(cv, tid: str, lose: bool) -> None:
    """数据区底色（页眉以下整张画布平涂）+ 之后所有半透明线 / 面都按它预混（cv.face）；记下雷达小画布怎么铺同一块底、
    卡底要不要多留一截（下摆）、行底下画什么（row_under 读 cv.ground）。"""
    base = ground_base(tid, lose)
    k = cv.k
    cv.img.paste(base + (255,), (0, round(RS.HEAD["h"] * k), cv.img.width, cv.img.height))
    cv.face = base

    def patch(sub, x0: float, y0: float) -> None:        # charts._radar_state：动图逐帧重画雷达的小画布（整块在数据区，平涂）
        sub.img.paste(base + (255,), (0, 0, sub.img.width, sub.img.height))
        sub.face = base
    cv.ground_patch = patch
    cv.ground_key = ("diamond", tid, lose, base)
    cv.ground = {"tid": tid, "lose": lose, "base": base}
    cv.foot = CANVAS[tid].get("foot", 0)
    cv.diamond_layers = True


def _ground_ref(cv, box_px: tuple):
    """box（画布像素）里「字底下」的样子：底色平涂 + 行底下已经画的东西（铭牌、燕尾旗；row_under 存在 cv.under_refs）。
    行装饰和标志性瞬间拿它判断哪些像素是字。"""
    from PIL import Image
    ref = Image.new("RGB", (box_px[2] - box_px[0], box_px[3] - box_px[1]), tuple(cv.face))
    for (bx, by, _bx1, _by1), im in getattr(cv, "under_refs", ()):
        ref.paste(im, (bx - box_px[0], by - box_px[1]))
    return ref


def _keep(cv, box_px: tuple, ref=None, halo: float = ROW["halo"]):
    """挖空遮罩（L，255 = 可以画）：box 里和底（ref，默认 _ground_ref）不同的像素算「已经画了东西」，外扩 halo u 后都不许画。
    外扩在每 u 一格的小图上做（同 report_skin._weave），不在大图上跑大核。"""
    from PIL import Image, ImageChops, ImageFilter
    region = cv.img.crop(box_px).convert("RGB")
    ref = ref if ref is not None else _ground_ref(cv, box_px)
    used = ImageChops.difference(region, ref).convert("L").point(lambda v: 255 if v else 0)
    n = max(1, round(halo))
    small = used.resize((max(1, round(used.width / cv.k)), max(1, round(used.height / cv.k))), Image.BOX).point(lambda v: 255 if v else 0)
    small = small.filter(ImageFilter.MaxFilter(2 * n + 1))
    keep = ImageChops.invert(small.resize(used.size, Image.BILINEAR)).point(lambda v: 255 if v >= 250 else 0)
    return ImageChops.multiply(keep, ImageChops.invert(used))


def _gif_keep(cv, *colors) -> None:
    """这张卡的动图调色板里要原样留一格的颜色（charts._gif_palette 的 extra）：称号色的细线面积小，不留格会被并成邻近的橙 / 灰。"""
    have = getattr(cv, "gif_colors", None)
    if have is None:
        have = cv.gif_colors = []
    for c in colors:
        if tuple(c[:3]) not in have:
            have.append(tuple(c[:3]))


# ---------------------------------------------------------------- 行装饰（自己那一行；不是第一名也有）
def row_plan(rows: list) -> dict:
    """{id(行): "full" | "quiet"}：本队里装备了试点钻石称号、且计分的行。开关关着 → 空。防杂：≥ ROW["quiet_at"] 行带装饰时，
    非画布主人的行降为安静版（只留评分条线迹）。"""
    if not enabled():
        return {}
    own = RS.owner_row(rows)
    deco = [r for r in rows if r.get("mine", True) and r.get("scored") and r.get("fame") in CANVAS]
    crowded = len(deco) >= ROW["quiet_at"]
    return {id(r): ("quiet" if crowded and r is not own else "full") for r in deco}


def _owns_canvas(cv, r: dict) -> bool:
    """这一行是不是这张钻石画布的主人（画布跟他的称号走）。"""
    g = getattr(cv, "ground", None)
    return bool(g and g["tid"] == r.get("fame") and RS.owner_row(getattr(cv, "team_rows", None) or []) is r)


def under_box(cv, slot: dict) -> tuple | None:
    """row_under 会画到的范围（u；charts._row_under 出错回滚用）。这一行没有行底构造 → None。"""
    r = slot["row"]
    if not CANVAS.get(r.get("fame"), {}).get("under") or not _owns_canvas(cv, r):
        return None
    return 0, RS.HEAD["h"], PLATE["x1"] + 2, slot["box"][3] + 3


def row_under(cv, slot: dict, mode: str, lose: bool):
    """行底下的构造（charts._rows_rift 在画这一行的字之前调）。只有画布主人自己那一行、且称号有行底构造（峡谷之星的铭牌）时画。
    slot = {"row", "box", "info", "rank_cx", "strip"}。返回这一行的底色（之后的半透明线按它预混），不画 → None。"""
    r = slot["row"]
    fn = CANVAS.get(r.get("fame"), {}).get("under")
    if not fn or not _owns_canvas(cv, r):
        return None
    tid = r["fame"]
    face, box = fn(cv, slot, RS.tokens(tid, lose), lose, tid)
    _redraw(cv)
    k = cv.k
    px = (max(0, math.floor(box[0] * k)), max(0, math.floor(box[1] * k)), min(cv.img.width, math.ceil(box[2] * k)),
          min(cv.img.height, math.ceil(box[3] * k)))
    if not hasattr(cv, "under_refs"):
        cv.under_refs = []
    cv.under_refs.append((px, cv.img.crop(px).convert("RGB")))
    cv.plate = {"row": r, "box": box, "face": face, "zone": min(slot["info"][1] - 2.0, slot["info"][0] + PLATE["zone"])}
    return face


def row_deco(cv, slot: dict, mode: str, lose: bool) -> None:
    """一行的装饰（mode = "full" / "quiet"），画在这一行的字之后，只用 slot 给的位置，不压任何字（离可见墨迹 ≥ 1u）：
    ① 评分条：默认的银色填充还原成底槽，换成本族线迹 + 称号端点。长度仍 = 评分，端点圆心的 x = 评分位置；评分太低、放不下一针
       时画一小截实心条，条不会消失。线迹整体比缝线低 ROW["bar_dy"]（短评的降部在缝线上面）。
    ② 行左缘（外框内沿到名次数字之间）一段竖着的本族线迹：这一行的布边。
    ③ 名字后面一枚小记号；名字太长、后面放不下 → 挪到左页边（名字那一层的高度）。灵魂羁绊的绳经过的行，页边让给绳。"""
    r = slot["row"]
    tid = r["fame"]
    tok = RS.tokens(tid, lose)
    fam = V.TITLES[tid].family
    mo = motif_of(tid)
    col = row_colors(tok)
    col["shade"] = _mix(tuple(cv.face), RS.DEEP, .6)
    k = cv.k
    _gif_keep(cv, col["body"], col["second"], col["end"])
    _x0, y0, x1, y1 = slot["box"]
    a, xe, b, sy = slot["bar"]
    h, er, mr = ROW["bar_h"], ROW["end"], ROW["mark"]
    full = mode == "full"
    plate = getattr(cv, "plate", None)
    lane_free = full and not _rope_passes(cv, r) and not (plate and plate["row"] is r)
    # ③ 先量：名字后那一小块是不是空的（还没画别的装饰）
    mark_at = None
    if full:
        mx, my = slot["name_end"] + ROW["mark_gap"] + mr, slot["name_cy"]
        spot = _Layer(cv.img, k, (mx - mr - 1, my - mr - 1, mx + mr + 1, my + mr + 1)).px
        if mx + mr + 1 < x1 and _keep(cv, spot).getextrema()[0] == 255:
            mark_at = (mx, my)
        elif lane_free:
            mark_at = (LANE_X + 1.6, my)
    # ① 评分条
    bx = (math.floor((a - .5) * k), math.floor((sy - 1.01) * k), math.ceil((b + .5) * k), math.ceil((sy + 1.01) * k))
    cv.img.paste(_ground_ref(cv, bx), bx[:2])
    cv.d.line([(a * k, sy * k), (b * k, sy * k)], fill=slot["track"], width=max(1, round(k)))
    yc = sy + ROW["bar_dy"]
    L = _Layer(cv.img, k, (a - 1, sy - 1.2, max(xe, a) + er + 1.2, sy + ROW["end_dy"] + er + .8))
    end = xe - er * .5                                    # 线迹收在端点里
    path = _Path([(a, yc), (max(end, a + .01), yc)])
    if end - a >= 4.0:
        STITCH[fam](L, path, h, col)
    elif xe > a:                                          # 评分很低：放不下一针 → 一小截实心条（数据不能因为装饰消失）
        m, d = L.new()
        L.poly(d, [(a, yc - 1), (xe, yc - 1), (xe, yc + 1), (a, yc + 1)])
        L.paint(m, col["body"])
    mo["draw"](L, xe, sy + ROW["end_dy"], er, tok, mo["end_rot"])
    L.commit()
    # ② 行左缘的布边（安静版不画；绳经过的行让给绳）
    if lane_free:
        ex = ROW["edge_x"]
        L = _Layer(cv.img, k, (ex - 2.5, y0, ex + 2.5, y1))
        STITCH[fam](L, _Path([(ex, y0 + 2.5), (ex, y1 - 2.5)]), ROW["edge_w"], col)
        L.commit()
    if mark_at:
        mx, my = mark_at
        L = _Layer(cv.img, k, (mx - mr - 1, my - mr - 1, mx + mr + 1, my + mr + 1))
        mo["draw"](L, mx, my, mr, tok)
        L.commit()
    _redraw(cv)
    slot["deco"] = {"mode": mode, "mark": mark_at, "edge": lane_free}


def _rope_passes(cv, r: dict) -> bool:
    """灵魂羁绊的绳沿左页边经过这一行吗（画布主人到搭档之间的行，含两头）。行装饰在画的时候绳还没画：按行的先后算。"""
    g = getattr(cv, "ground", None)
    if not g or CANVAS[g["tid"]].get("lane") is None:
        return False
    rows = getattr(cv, "team_rows", None) or []
    own = RS.owner_row(rows)
    mate = partner_row(rows, own) if own else None
    if not mate:
        return False
    i, j, n = (next((x for x, q in enumerate(rows) if q is t), -1) for t in (own, mate, r))
    return 0 <= i <= n <= j


# ---------------------------------------------------------------- 画布：页眉（旗尾 + 接缝）、外框
def _inset(w: float, h: float, cut: float, d: float) -> list:
    """外框剪口轮廓往里收 d（45° 剪口的两个顶点按 d·(√2 − 1) 推）。"""
    e = d * (math.sqrt(2) - 1)
    return [(d, d), (w - cut - e, d), (w - d, cut + e), (w - d, h - d), (d, h - d)]


def _tail_swallow(y0: float, y1: float, x0: float, x1: float) -> list:
    """燕尾：右端一个 V 形口。"""
    return [[(x0, y0), (x1, y0), (x0 + (x1 - x0) * .38, (y0 + y1) / 2), (x1, y1), (x0, y1)]]


def _tail_ribbons(y0: float, y1: float, x0: float, x1: float) -> list:
    """双带：上下两条带尾，一长一短，各自斜剪。"""
    ym, g, n = (y0 + y1) / 2, 1.0, 5.0
    return [[(x0, y0), (x1, y0), (x1 - n, ym - g), (x0, ym - g)], [(x0, ym + g), (x1 - 3.5 - n, ym + g), (x1 - 3.5, y1), (x0, y1)]]


def _tail_claw(y0: float, y1: float, x0: float, x1: float) -> list:
    """爪：三个朝右的趾，中间最长，每个趾上缘平、下缘往上收成尖。"""
    t = (y1 - y0) / 3
    out = []
    for i, ln in enumerate((.72, 1.0, .72)):
        ya, yb = y0 + i * t + (.6 if i else 0), y0 + (i + 1) * t - (.6 if i < 2 else 0)
        xt = x0 + (x1 - x0) * ln
        out.append([(x0, ya), (xt - 3, ya), (xt, ya + (yb - ya) * .3), (xt - 4.5, yb - (yb - ya) * .1), (x0, yb)])
    return out


HEAD_TAIL = {"swallowtail": _tail_swallow, "ribbons": _tail_ribbons, "claw": _tail_claw}


def head_tail(cv, tid: str, tok: dict, lose: bool) -> None:
    """页眉布的右端收成本族的旗尾（形状读 title_visual.HEADER；铂金的页眉布是一整条铺到头的）。织布纹之前画：旗尾仍是平涂的
    页眉布色，布纹随后只织在它上面；让出来的那一块是数据区底色。不进字标的外发光框（不花扫光帧的字节）。"""
    fn = HEAD_TAIL[V.HEADER[V.TITLES[tid].family]]
    H = RS.HEAD["h"]
    x0, x1 = TAIL["cut"], TAIL["tip"]
    band = cv.skin["band"]
    cv.rect(x0, 0, cv.w, H, cv.ground["base"])
    polys = fn(FW, H, x0, x1)
    L = _Layer(cv.img, cv.k, (x0 - 1, 0, cv.w, H + 2))
    m, d = L.new()                                        # 旗尾压在底上的影（右下）
    for p in polys:
        L.poly(d, [(x + .7, y + .8) for x, y in p])
    L.paint(m, RS.DEEP, .4)
    m, d = L.new()
    for p in polys:
        L.poly(d, p)
    L.paint(m, band)
    L.commit()
    _redraw(cv)
    cv.head_tail = (x0, x1)


def _seam_beads(L: _Layer, x0: float, x1: float, y: float, tok: dict, mt: dict, lit: float = 0.0) -> None:
    """峡谷之星 · 钉珠线：一根细的白金线上每 8u 钉一粒珠（高定礼服的钉珠边）。珠 = ink 色小圆 + 左上一点高光 + 右下一道影。"""
    m, d = L.new()
    L.poly(d, [(x0, y - 1 / 3), (x1, y - 1 / 3), (x1, y + 1 / 3), (x0, y + 1 / 3)])
    L.paint(m, _mix(tok["accent"], WHITE, .35 * lit))
    sh, ds = L.new()
    bd, dbd = L.new()
    hl, dh = L.new()
    x = x0 + 4.0
    while x < x1 - 2:
        L.dot(ds, x + .35, y + .45, 1.55)
        L.dot(dbd, x, y, 1.45 + .25 * lit)
        L.dot(dh, x - .42, y - .45, .5)
        x += 8.0
    L.paint(sh, RS.DEEP, .5)
    L.paint(bd, _mix(mt["top"], WHITE, .5 * lit))
    L.paint(hl, WHITE, .9)


def _seam_couched(L: _Layer, x0: float, x1: float, y: float, tok: dict, mt: dict, lit: float = 0.0) -> None:
    """远古之怒 · 盘金：两根并排的金属线贴着接缝走，每 9u 一道横着的钉线把它们压住（龙袍上的龙就是这么盘出来的）。"""
    for dy, c in ((-1.0, mt["top"]), (.85, mt["mid"])):
        m, d = L.new()
        L.poly(d, [(x0, y + dy - .6), (x1, y + dy - .6), (x1, y + dy + .6), (x0, y + dy + .6)])
        L.paint(m, c)
    m, d = L.new()
    x = x0 + 4.5
    while x < x1 - 1:
        L.poly(d, [(x - .5, y - 2.2), (x + .5, y - 2.2), (x + .5, y + 2.1), (x - .5, y + 2.1)])
        x += 9.0
    L.paint(m, tok["ink"])


def _seam_rope(L: _Layer, x0: float, x1: float, y: float, tok: dict, mt: dict | None, lit: float = 0.0, phase: float = 0.0,
               shadow: bool = True) -> None:
    """灵魂羁绊 · 捻绳：接缝整条就是那根两股绳（从右往左走：绳头在右，往字标后面去）。"""
    _cord(L, _Path([(x1, y), (x0, y)]), ROPE["w"], _rope_cols(tok), pitch=ROPE["pitch"], phase=phase, lit=lit,
          shadow=RS.DEEP if shadow else None)


# w = 绳粗；pitch = 一股沿绳的长度；seize = 扎线各圈离结点多远；y = 页眉里绳的中线；window = 动图里亮段的长度；
# eye = 没有搭档时绳头那个绳圈的 (半径, 绳粗, 让出的长度)
ROPE = {"w": 5.0, "pitch": 6.4, "seize": (-4.3, -2.7, 2.7, 4.3), "y": RS.HEAD["h"] + 1.5, "window": 90.0, "eye": (4.2, 2.8, 15.0)}


def _rope_cols(tok: dict) -> dict:
    """绳的两股（两个人）：同色一深一浅（row_colors：accent 离金色近时主体改用 ink）。wrap = 扎线的颜色（要和绳分得开）。"""
    rc = row_colors(tok)
    return {"body": rc["body"], "second": rc["second"], "wrap": tok["accent"] if rc["near_gold"] else tok["ink"],
            "shade": _mix(tok["enamel"], RS.DEEP, .6)}


SEAM = {"hf_couture": _seam_beads, "hf_twin_souls": _seam_rope, "hf_dragon_robe": _seam_couched}


def seam(cv, tid: str, tok: dict, lose: bool) -> None:
    """页眉接缝：每个称号自己的做法（钉珠线 / 捻绳 / 盘金），取代铂金的 2u accent 平接缝 + 冷银滚边。字标下方照旧断开
    （字标的实际墨迹左右 = cv.mark_span），右端收在旗尾的切口。"""
    H, gap = RS.HEAD["h"], RS.HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    y = ROPE["y"]
    cv.mark_snap = _mark_snapshot(cv)                     # 从这里往后画的（接缝、外框、构造）在字标扫光时保持静态，见 structure
    mt = metal(tid, lose)
    spans = [(FW, a - gap), (b + gap, TAIL["cut"] + 2.5)]
    if CANVAS[tid].get("lane"):                           # 绳做接缝：字标左边那一小截不画（绳在字标后面，从左页边钻出来）；
        spans = spans[1:]                                 # 没有搭档 → 绳头在字标右边收成一个绳圈，接缝从绳圈右边起
        if _rope_geo(cv) is None:
            spans = [(spans[0][0] + ROPE["eye"][2], spans[0][1])]
            cv.rope_eye = (b + gap, y)
    cv.seam_spans = [s for s in spans if s[1] - s[0] > 2]
    for x0, x1 in cv.seam_spans:
        cv.rect(x0, H, x1, H + 1 / 3, _mix(cv.skin["band"], RS.DEEP, .5))      # 页眉布的下沿压一道影：布叠在数据区上面
        L = _Layer(cv.img, cv.k, (x0 - 1, y - 4, x1 + 1, y + 4.5))
        SEAM[tid](L, x0, x1, y, tok, mt)
        L.commit()
    _redraw(cv)
    _gif_keep(cv, tok["accent"], tok["ink"], *(_rope_cols(tok)[n] for n in ("body", "second") if CANVAS[tid].get("lane")))


def frame(cv, w: float, h: float, cut: float, tid: str, tok: dict, lose: bool) -> None:
    """金属外框：外暗线 + 3u 倒角带（每一面三道：棱线 / 带身 / 收边；上、左受光，右、下背光）+ 暗槽 + 一道称号色嵌线。
    四个角是干净的斜接（相邻两面明暗不同，接缝自然是一条 45° 线），不另贴角饰。只画四条边带，不建整张图大小的遮罩。
    charts 默认那道 1u 明线不再画（cv.frame_line_off）。"""
    k = cv.k
    mt = metal(tid, lose)
    d0, d1 = FRAME["dark"], FRAME["dark"] + FRAME["bevel"]
    d2 = d1 + FRAME["groove"]
    d3 = d2 + FRAME["hair"]
    P0, P1, P2, P3, P4 = (_inset(w, h, cut, d) for d in (0, d0, d1, d2, d3))
    dr = cv.d

    def ring(a, b, fill):
        for i in range(5):
            j = (i + 1) % 5
            dr.polygon([(x * k, y * k) for x, y in (a[i], a[j], b[j], b[i])], fill=fill)
    ring(P0, P1, mt["dark"])
    e1, e2 = d0 + 1 / 3, d1 - 2 / 3
    Q1, Q2 = _inset(w, h, cut, e1), _inset(w, h, cut, e2)
    tones = ((mt["hi"], mt["top"], mt["mid"]), (mt["top"], mt["mid"], mt["low"]), (mt["low"], mt["lo"], mt["low"]),
             (mt["low"], mt["lo"], mt["mid"]), (mt["hi"], mt["top"], mt["mid"]))        # 上、剪口、右、下、左
    for i in range(5):
        j = (i + 1) % 5
        for (A, B), fill in zip(((P1, Q1), (Q1, Q2), (Q2, P2)), tones[i], strict=True):
            dr.polygon([(x * k, y * k) for x, y in (A[i], A[j], B[j], B[i])], fill=fill)
    ring(P2, P3, mt["dark"])
    inlay = V.DIAMOND[tid].get("inlay") or _mix(tok["accent"], RS.DEEP, .18)
    if lose and V.DIAMOND[tid].get("inlay"):
        inlay = _mix(inlay, RS.DEEP, .3)
    hair = (inlay, inlay, _mix(inlay, RS.DEEP, .35), _mix(inlay, RS.DEEP, .35), inlay)
    for i in range(5):
        j = (i + 1) % 5
        dr.polygon([(x * k, y * k) for x, y in (P3[i], P3[j], P4[j], P4[i])], fill=hair[i])
    _redraw(cv)
    cv.frame_line_off = True
    cv.frame_w = d3


# ---------------------------------------------------------------- 标志性瞬间：公共部分
class _Stage:
    """动图里一块会动的区域。settled = 落定状态（静态图）这一块的画布像素；每一帧 = 从里面切一小块（cut）、在副本上改几笔、
    缩到导出尺寸。切块按整 u 对齐、四周多带 SIG["pad"] u：缩出来和整卡缩完再裁逐像素相同（LANCZOS 的支撑 ≤ 1.5u）。"""

    def __init__(self, cv, box: tuple, h: float):
        k, pad = cv.k, SIG["pad"]
        W, H = math.floor(cv.w), math.floor(h)
        self.k = k
        self.box = (max(0, math.floor(box[0])), max(0, math.floor(box[1])), min(W, math.ceil(box[2])), min(H, math.ceil(box[3])))
        self.big = (max(0, self.box[0] - pad), max(0, self.box[1] - pad), min(W, self.box[2] + pad), min(H, self.box[3] + pad))
        self.px = tuple(round(v * k) for v in self.big)
        self.settled = cv.img.crop(self.px)

    def origin(self) -> tuple:
        return self.big[0], self.big[1]

    def cut(self, sub: tuple | None = None) -> "_Cut | None":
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
        return _Cut(self.settled.crop(rect), g, (bx0, by0, bx1, by1), rect, self.k)


class _Cut:
    """_Stage 里切出来的一小块：im = 画布像素（可改），g = 它在卡上的范围（u，含 pad），inner = 要交出去的范围，rect = 它在
    _Stage.settled 里的像素框（从同样大小的「另一个状态」图里取同一块用）。"""

    def __init__(self, im, g: tuple, inner: tuple, rect: tuple, k: float):
        self.im, self.g, self.inner, self.rect, self.k = im, g, inner, rect, k

    def origin(self) -> tuple:
        return self.g[0], self.g[1]

    def rows(self, alt, y0: float, y1: float) -> None:
        """把 alt（和 _Stage.settled 同大的另一个状态）的 [y0, y1)（u）这几行换进来。"""
        a, b = max(0, round((y0 - self.g[1]) * self.k)), min(self.im.height, round((y1 - self.g[1]) * self.k))
        if b > a:
            self.im.paste(alt.crop((self.rect[0], self.rect[1] + a, self.rect[2], self.rect[1] + b)), (0, a))

    def cols(self, alt, x0: float, x1: float, slant: float = 0.0) -> None:
        """把 alt 的 [x0, x1)（u）这几列换进来；slant = 上缘比下缘往右偏多少 u（一道斜的光）。"""
        from PIL import Image, ImageDraw
        k = self.k
        a, b = (x0 - self.g[0]) * k, (x1 - self.g[0]) * k
        src = alt.crop(self.rect)
        if not slant:
            a, b = max(0, round(a)), min(self.im.width, round(b))
            if b > a:
                self.im.paste(src.crop((a, 0, b, src.height)), (a, 0))
            return
        m = Image.new("L", self.im.size, 0)
        top, bot = (self.inner[1] - self.g[1]) * k, (self.inner[3] - self.g[1]) * k      # 斜度按 inner 的上下沿算
        sl = slant * k

        def xa(v, y):
            return v + sl * (bot - y) / max(1.0, bot - top)
        hgt = self.im.height
        ImageDraw.Draw(m).polygon([(xa(a, 0), 0), (xa(b, 0), 0), (xa(b, hgt), hgt), (xa(a, hgt), hgt)], fill=255)
        self.im.paste(src, (0, 0), m)

    def export(self, scale: int) -> tuple:
        """→ ((x, y) 导出像素, RGB 小块)：inner 那一段。"""
        from PIL import Image
        g, b = self.g, self.inner
        out = self.im.convert("RGB").resize(((g[2] - g[0]) * scale, (g[3] - g[1]) * scale), Image.LANCZOS)
        cx, cy = (b[0] - g[0]) * scale, (b[1] - g[1]) * scale
        return (b[0] * scale, b[1] * scale), out.crop((cx, cy, cx + (b[2] - b[0]) * scale, cy + (b[3] - b[1]) * scale))


# ---------------------------------------------------------------- 峡谷之星：受光的铭牌 + 星旗 + 追光
# x1 = 铭牌右缘；cut = 右上剪角；top / bottom = 比行框多出多少；lift = 板面比数据区底色亮多少（OKLCH L；上限由板上 muted
# 字的对比度 ≥ 4.5 定）；edge = 金属边宽；spine_x = 左端那面深色星旗的右缘（名次数字、身份色条在旗上；引号右缘 39u、
# 名字左缘 42u，各留 ≥ 1u）；notch = 旗底燕尾口的深度；star_r = 旗上那颗星的半径；sheen = 追光把板面再提亮多少；
# band = 斜光的宽；slant = 斜光的斜度（上缘比下缘靠右多少，× 那一栏的高）；pour / drop = 星旗上那道光把旗面往 accent 提多少 / 有多长；
# zone = 斜光扫的那一栏的高（名字 + 英雄两层，到短评上面为止）
PLATE = {"x1": _W["rank_col"][1] + 6.0, "cut": 7.0, "top": -.67, "bottom": .83, "lift": .078, "edge": 4 / 3,
         "spine_x": 40.5, "notch": 7.0, "star_r": 10.0, "sheen": .22, "band": 40.0, "slant": .6, "pour": .34, "drop": 34.0, "zone": 34.5,
         "tick": (1.2, 3.4, 5.0)}


def plate_face(tid: str, lose: bool) -> tuple:
    """铭牌的面色：数据区底色提亮一档（同色相）——被追光打亮的那一行。"""
    L, C, h = GROUND[V.TITLES[tid].material]["lose" if lose else "win"]
    return _snap(_lch(L + PLATE["lift"], C * .94, h))


def _plate_shape(x0: float, y0: float, x1: float, y1: float, d: float = 0.0) -> list:
    """铭牌的轮廓（右上剪角），往里收 d。"""
    c = PLATE["cut"]
    e = d * (math.sqrt(2) - 1)
    return [(x0 + d, y0 + d), (x1 - c - e, y0 + d), (x1 - d, y0 + c + e), (x1 - d, y1 - d), (x0 + d, y1 - d)]


def _couture_under(cv, slot: dict, tok: dict, lose: bool, tid: str) -> tuple:
    """铭牌：第一名整行垫一块亮一档的板，从外框内沿铺到分栏线前，右上剪角（卡自己的剪口语言），四周一圈金属边（上 / 左
    受光、下 / 右背光）。板的左端是一面深色的星旗：名次数字和身份色条在旗上，数字下面（维度条左边那块空处）缝一颗大星，
    旗底剪成燕尾（集结族的旗尾）。"""
    mt = metal(tid, lose)
    face = plate_face(tid, lose)
    y0, y1 = slot["box"][1] + PLATE["top"], slot["box"][3] + PLATE["bottom"]
    x0, x1, e = FW, PLATE["x1"], PLATE["edge"]
    out, inn = _plate_shape(x0, y0, x1, y1), _plate_shape(x0, y0, x1, y1, e)
    cv.rect(x0, y1, x1, y1 + 2 / 3, _mix(tuple(cv.face), RS.DEEP, .55))       # 板压在底上的影（下面）
    for i, tone in enumerate((mt["hi"], mt["top"], mt["low"], mt["lo"], mt["top"])):      # 上、剪角、右、下、左
        j = (i + 1) % 5
        cv.poly([out[i], out[j], inn[j], inn[i]], fill=tone)
    cv.poly(inn, fill=face)
    # 星旗
    sx0, sx1 = x0 + e, PLATE["spine_x"]
    sy0, sy1 = y0 + e, y1 - e
    n = PLATE["notch"]
    pen = _mix(RS.DEEP, tuple(cv.face), .34)
    cx = slot["rank_cx"]
    cv.poly([(sx0, sy0), (sx1, sy0), (sx1, sy1), ((sx0 + sx1) / 2, sy1 - n), (sx0, sy1)], fill=pen)
    cv.rect(sx1, sy0, sx1 + 1 / 3, sy1 - .5, _mix(pen, tok["accent"], .8))    # 旗的右缘一道 accent 细边
    star = (cx, (slot["info"][1] + 5 + sy1 - n - 2) / 2)
    L = _Layer(cv.img, cv.k, (sx0, star[1] - PLATE["star_r"] * 1.6, sx1, star[1] + PLATE["star_r"] * 1.6))
    _m_star(L, star[0], star[1], PLATE["star_r"], tok)
    L.commit()
    _gif_keep(cv, tok["accent"], tok["ink"], mt["top"])
    cv.pennant = {"box": (sx0, sy0, sx1, sy1), "star": star, "face": pen}
    return face, (x0, y0, x1 + .01, y1 + 2 / 3)


def _couture_build(cv, w: float, h: float, tid: str, tok: dict, lose: bool):
    """峡谷之星的画布（卡定高之后）：铭牌上的评分条加一排刻度（3–16 分每分一格，5 / 10 / 15 分长一点）；
    标志性瞬间 = 追光扫过铭牌。铭牌没画成（第一名没计分 / 行底构造出错）→ 只有底色和外框，没有瞬间。"""
    pl = getattr(cv, "plate", None)
    slot = next((s for s in cv.row_slots if pl and s["row"] is pl["row"]), None)
    if not slot:
        return None
    k = cv.k
    a, _xe, b, sy = slot["bar"]
    t0, t1, t2 = PLATE["tick"]
    L = _Layer(cv.img, k, (a - 1, sy, b + 1, sy + t2 + 1))
    m, d = L.new()
    for i in range(14):
        x = a + (b - a) * i / 13
        L.poly(d, [(x - 1 / 6, sy + t0), (x + 1 / 6, sy + t0), (x + 1 / 6, sy + (t2 if (i + 3) % 5 == 0 else t1)),
                   (x - 1 / 6, sy + (t2 if (i + 3) % 5 == 0 else t1))])
    L.paint(m, _mix(pl["face"], metal(tid, lose)["top"], .6), 1.0, _keep(cv, L.px))
    L.commit()
    _redraw(cv)
    return _couture_moment(cv, h, pl, tok)


def _exact(im, color: tuple):
    """im 里颜色正好是 color 的像素（L 遮罩）：平涂的面，不含画在上面的字和它们抗锯齿的边。"""
    from PIL import Image, ImageChops
    return ImageChops.difference(im.convert("RGB"), Image.new("RGB", im.size, tuple(color))).convert("L").point(lambda v: 0 if v else 255)


def _couture_moment(cv, h: float, pl: dict, tok: dict):
    """追光：一道光从页眉的钉珠线顺着星旗流下来，流过那颗星时星亮一下（四针长芒伸出去）；接着一道斜的光从星旗那头扫过
    铭牌的名字那一栏（板的上半：名字、称号、评分；不进维度条那一块——那里字密，每帧要重写的字节是上半的两倍）。
    只提亮「正好是旗面色 / 板面色」的像素：字、数字、胶囊和它们抗锯齿的边都不动。落定状态 = 静态图；动的只有光和星。
    呼应（雷达转回第一名）= 光只沿星旗再流一遍、星再亮一下。"""
    from PIL import Image, ImageDraw
    k = cv.k
    x0, y0, x1, y1 = pl["box"]
    e = PLATE["edge"]
    st = _Stage(cv, (x0, y0, x1, y1), h)
    ox, oy = st.origin()
    pen = cv.pennant
    sx, sy = pen["star"]
    px0, py0, px1, py1 = pen["box"]
    r = PLATE["star_r"]
    zy0, zy1 = y0 + e, pl["zone"]                         # 斜光扫的那一栏
    inside = Image.new("L", st.settled.size, 0)
    ImageDraw.Draw(inside).polygon([((x - ox) * k, (y - oy) * k) for x, y in
                                    _plate_shape(PLATE["spine_x"] + 1 / 3, y0, PLATE["x1"], zy1 + e, e)], fill=255)
    lit = st.settled.copy()
    lit.paste(_mix(pl["face"], WHITE, PLATE["sheen"]) + (255,), (0, 0), _exact(st.settled, pl["face"]))
    lit.paste(st.settled, (0, 0), inside.point(lambda v: 255 - v))
    lit.paste(_mix(pen["face"], tok["accent"], PLATE["pour"]) + (255,), (0, 0), _exact(st.settled, pen["face"]))
    band, slant = PLATE["band"], (zy1 - zy0) * PLATE["slant"]
    fx0, fx1 = PLATE["spine_x"] + 1 / 3, x1
    span = (fx1 - fx0) + band + slant
    drop, fall = PLATE["drop"], (py1 - py0) + PLATE["drop"]

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        tp = p if kind == "e" else _span(p, 0.0, .5)      # 星旗上的光：前沿从旗顶流到旗尾
        yh = py0 + fall * tp
        if 0 < tp < 1:
            fl = math.sin(math.pi * _span(yh, sy - r, sy + r + drop))          # 光流过星：四针长芒伸出去再收回
            ya, yb = max(py0, yh - drop), min(py1, yh)
            if fl > .02:
                ya, yb = min(ya, sy - r * 1.6), max(yb, sy + r * 1.6)
            c = st.cut((px0, ya, px1, yb))
            if c:
                c.rows(lit, yh - drop, yh)
                if fl > .02:
                    L = _Layer(c.im, k, (px0, sy - r * 1.55, px1, sy + r * 1.55), c.origin())
                    L.paint(Image.new("L", L.size, 255), _mix(pen["face"], tok["accent"], PLATE["pour"]))
                    _m_star(L, sx, sy, r, {"accent": _mix(tok["accent"], WHITE, .5 * fl), "ink": _mix(tok["ink"], WHITE, fl)}, pose=fl)
                    L.commit()
                out.append(c.export(scale))
        ts = _span(p, .34, 1.0) if kind == "m" else 0.0
        if 0 < ts < 1:
            head = fx0 - slant + span * ts                # 斜光前沿（下缘处）
            c = st.cut((max(fx0, head - band - 1), zy0, min(fx1, head + slant + 1), zy1))
            if c:
                c.cols(lit, head - band, head, slant)
                out.append(c.export(scale))
        return out
    return {"patches": patches}


# ---------------------------------------------------------------- 灵魂羁绊：一根绳把两个人的评分条系在一起
def partner_row(rows: list, own: dict) -> dict | None:
    """灵魂羁绊的搭档（PM 12-19）：① 行上带了共享的搭档字段（own["partner"] = 搭档那一行的 key；目前没有任何地方写它，
    等共享数据加字段）且那个人在本队、计分 → 他；② 否则本队里另一个装备羁绊族称号的人；③ 都没有 → None（绳不牵到别人行上）。"""
    mates = [r for r in rows if r.get("mine", True) and r.get("scored") and r is not own]
    want = own.get("partner")
    if want:
        hit = next((r for r in mates if r.get("key") == want), None)
        if hit:
            return hit
    for r in mates:
        t = r.get("fame")
        if t in V.TITLES and V.TITLES[t].family == "bond":
            return r
    return None


def _rope_geo(cv) -> dict | None:
    """绳在左栏怎么走：沿左页边从页眉垂下来，在第一名和搭档的评分条那个高度各分一股细绳接到评分条的起点（分叉处用扎线
    扎住）。没有搭档（或者哪一行没画出来）→ None。"""
    rows = [s["row"] for s in cv.row_slots]
    own = RS.owner_row(rows)
    mate = partner_row(rows, own) if own else None
    so = next((s for s in cv.row_slots if s["row"] is own), None)
    sm = next((s for s in cv.row_slots if s["row"] is mate), None)
    if not (so and sm):
        return None
    plan = row_plan(rows)
    two = sorted((so, sm), key=lambda q: q["bar"][3])
    # 这一行自己的评分条是捻线（带行装饰的羁绊族）→ 细绳直接接上去；否则停在评分条起点前面，再扎两圈
    cord = [plan.get(id(q["row"])) and V.TITLES[q["row"]["fame"]].family == "bond" for q in two]
    return {"mate": mate, "x": LANE_X, "top": RS.HEAD["h"], "ya": two[0]["bar"][3] + ROW["bar_dy"], "yb": two[1]["bar"][3] + ROW["bar_dy"],
            "ends": tuple(q["bar"][0] + (.6 if c else -.4) for q, c in zip(two, cord)), "tied": tuple(not c for c in cord)}


def _rope_draw(img, k: float, origin: tuple, geo: dict, tok: dict, face: tuple, lit: float = 0.0, phase: float = 0.0,
               pose: float = 0.0, yr: tuple | None = None) -> None:
    """画左栏那一段绳（落定：lit = phase = pose = 0）。yr = 只画这一段高度里的（动图里只重画亮段 / 下面那处扎线）。
    顺序：两股分出去的细绳 → 主绳 → 两处扎线（pose > 0 = 下面那处松开）。"""
    from PIL import Image
    col = _rope_cols(tok)
    lx, top, ya, yb = geo["x"], geo["top"], geo["ya"], geo["yb"]
    w, sz = ROPE["w"], ROPE["seize"][-1] + 1.6
    y0, y1 = (top, yb + sz) if yr is None else (max(top, yr[0]), min(yb + sz, yr[1]))
    if y1 <= y0:
        return
    shade = _mix(face, RS.DEEP, .7)
    bw = ROW["bar_h"] * .92
    for yy, xe in zip((ya, yb), geo["ends"]):             # 分出去的细绳（和评分条的捻线同粗、同捻距，接得上）
        if y0 - 3 < yy < y1 + 3:
            L = _Layer(img, k, (lx, yy - 3, xe + 1.5, yy + 3.2), origin)
            _cord(L, _Path([(lx, yy), (xe, yy)]), bw, col, pitch=4.2, phase=phase, lit=lit, shadow=shade, flat=True)
            L.commit()
    L = _Layer(img, k, (lx - w / 2 - 1, y0, lx + w / 2 + 1.5, y1), origin)
    _cord(L, _Path([(lx, top - 2), (lx, yb + sz - 1.2)]), w, col, s0=max(0.0, y0 - top + 2), s1=min(yb + sz - 1.2, y1) - top + 2,
          pitch=ROPE["pitch"], phase=phase, lit=lit, shadow=shade)
    L.commit()
    wrap = _mix(col["wrap"], WHITE, .5 * lit)
    for yy, xe, ps, tied in ((ya, geo["ends"][0], 0.0, geo["tied"][0]), (yb, geo["ends"][1], pose, geo["tied"][1])):
        if y0 - sz < yy < y1 + sz:                        # 扎线：把分出去的那一股扎在主绳上
            L = _Layer(img, k, (lx - w / 2 - 2, yy - sz, lx + w / 2 + 2.6, yy + sz), origin)
            _seizing(L, lx, yy, w, (0, 1), ROPE["seize"], wrap, shade, ps)
            L.commit()
            if tied:                                      # 搭档的评分条不是捻线：细绳在条的起点再扎两圈
                L = _Layer(img, k, (xe - 3.5, yy - 3.2, xe + 1.6, yy + 3.4), origin)
                _seizing(L, xe - 1.4, yy, bw, (1, 0), (-.9, .9), wrap, shade, ps)
                L.commit()
    if y0 <= top + 1:                                     # 绳从页眉布底下钻出来：布的下沿在绳上压一道影
        L = _Layer(img, k, (lx - w / 2, top, lx + w / 2, top + 2 / 3), origin)
        L.paint(Image.new("L", L.size, 255), RS.DEEP, .45, keep=False)
        L.commit()


def _twin_build(cv, w: float, h: float, tid: str, tok: dict, lose: bool):
    """灵魂羁绊的画布：页眉接缝那根绳钻到字标后面，从左页边垂下来，把第一名和搭档两个人的评分条系在一起（各用扎线扎一处）。
    没有搭档 → 绳只走页眉，绳头在字标右边收成一个绳圈（等着系另一个人）。只走页眉接缝、左页边（名次数字左边）和评分条
    起点左边那一小段，那里没有字。"""
    geo = _rope_geo(cv)
    face = tuple(cv.face)
    k = cv.k
    y = ROPE["y"]
    hx0, hx1 = cv.seam_spans[-1] if cv.seam_spans else (FW, FW)       # 页眉里字标右边那一段绳

    def hst():
        return _Stage(cv, (hx0, y - ROPE["w"] / 2 - 1.5, hx1 + 1, y + ROPE["w"] / 2 + 2), h)
    if geo is None:
        er, ew, _room = ROPE["eye"]
        ex, ey = hx0 - _room + er + ew / 2 + .6, y - 2.2
        box = (hx0 - _room - .5, ey - er - ew / 2 - 1, hx0, ey + er + ew / 2 + 1.6)
        col = _rope_cols(tok)
        shade = _mix(cv.skin["band"], RS.DEEP, .6)

        def eye(img, origin, lit=0.0, pose=0.0):
            """绳头收成一个绳圈（等着系另一个人）：细一号的绳绕一圈，圈口用扎线扎在主绳上。pose > 0 = 圈被拉小一点。"""
            L = _Layer(img, k, box, origin)
            rr = er * (1 - .2 * pose)
            cx = ex + (er - rr)
            ring = _Path([(cx + rr * math.cos(math.radians(a)), ey + rr * math.sin(math.radians(a))) for a in range(20, 381, 12)])
            _cord(L, ring, ew, col, pitch=3.6, lit=lit, shadow=shade)
            _seizing(L, ex + er + 2.2, y - .3, ROPE["w"] - .6, (1, 0), (-1.5, 0, 1.5), _mix(col["wrap"], WHITE, .5 * lit), shade, pose * .5)
            L.commit()
        st0 = _Stage(cv, box, h)                          # 绳圈画上去之前这一块的样子（动图里重画时垫在底下）
        eye(cv.img, (0, 0))
        _redraw(cv)
        cv.rope = {"mate": None, "knots": [(ex, ey)], "box": box}
        return _twin_moment(cv, tok, hst(), None, None, {"stage": _Stage(cv, box, h), "under": st0.settled, "draw": eye}, None)
    sz = ROPE["seize"][-1] + 1.6
    box = (geo["x"] - ROPE["w"] / 2 - 2, geo["top"], max(geo["ends"]) + 1.6, geo["yb"] + sz)
    st0 = _Stage(cv, box, h)

    def draw(img, origin, **kw):
        _rope_draw(img, k, origin, geo, tok, face, **kw)
    draw(cv.img, (0, 0))
    _redraw(cv)
    _gif_keep(cv, *(_rope_cols(tok)[n] for n in ("body", "second", "wrap")))
    cv.rope = {"mate": geo["mate"], "knots": [(geo["x"], geo["ya"]), (geo["x"], geo["yb"])], "box": box, "geo": geo}
    return _twin_moment(cv, tok, hst(), {"stage": _Stage(cv, box, h), "under": st0.settled, "draw": draw}, geo, None, geo["mate"])


def _twin_moment(cv, tok: dict, hst: _Stage, lane: dict | None, geo: dict | None, tie: dict | None, mate):
    """张力：一段提亮、捻紧了的绳沿着绳走——从页眉右端往左，钻过字标后面，沿左页边往下，经过第一名那处扎线到搭档那处；
    到头时搭档那处扎线被拉一下（松开一点再收紧）。没有搭档 → 只沿页眉走到绳圈，绳圈被拉小一下。落定状态 = 静态图；
    每一帧只换亮段进出的那一截。呼应（雷达转回第一名）= 只在左页边那一段走一遍（没有搭档：绳圈再紧一下）。
    lane / tie = {"stage", "under"（绳画上去之前这一块的样子）, "draw"}。"""
    k = cv.k
    y = ROPE["y"]
    hx0, hx1 = cv.seam_spans[-1] if cv.seam_spans else (FW, FW)
    win = ROPE["window"]
    alt_h: dict = {}
    alt_v: dict = {}

    def lit_h(ph: int):
        """页眉那段绳的亮版（两个相位轮着用：亮段里的绳股每帧挪半股，像在捻）。"""
        if ph not in alt_h:
            im = hst.settled.copy()
            L = _Layer(im, k, (hx0, y - ROPE["w"] / 2 - .2, hx1, y + ROPE["w"] / 2 + .2), hst.origin())
            _seam_rope(L, hx0, hx1, y, tok, None, lit=1.0, phase=ROPE["pitch"] * (.5 + .5 * ph), shadow=False)
            L.commit()
            alt_h[ph] = im
        return alt_h[ph]

    def lit_v(ph: int):
        if ph not in alt_v:
            im = lane["under"].copy()
            lane["draw"](im, lane["stage"].origin(), lit=1.0, phase=ROPE["pitch"] * (.5 + .5 * ph))
            alt_v[ph] = im
        return alt_v[ph]
    Lh = hx1 - hx0
    gap = (hx0 - LANE_X) * .5 if lane else 0.0            # 字标后面看不见的那一段，时间上照样走（走快一点）
    Lv = (geo["yb"] - geo["top"]) if lane else 0.0
    total = Lh + gap + Lv

    def patches(kind: str, p: float, scale: int) -> list:
        out = []
        ph = round(p * 997) % 2
        if lane and kind == "e":                          # 亮段在 p = 1（没有搭档：.8）时整段走出绳尾：播完就是落定状态，不跳
            head = Lh + gap + (Lv + win) * p
        elif kind == "e":
            head = -1.0
        else:
            head = (total + win) * _span(p, 0.0, 1.0 if lane else .8)
        tail = head - win
        if kind == "m" and head > 0 and tail < Lh:        # 页眉段（只有主瞬间走）：绳从右往左走，路程 s 对应 x = hx1 − s
            xa, xb = hx1 - min(head, Lh), hx1 - max(tail, 0.0)
            c = hst.cut((xa, hst.box[1], xb, hst.box[3]))
            if c:
                c.cols(lit_h(ph), xa, xb)
                out.append(c.export(scale))
        if lane:
            stg = lane["stage"]
            s0, s1 = tail - Lh - gap, head - Lh - gap
            sq = math.sin(math.pi * _span(p, .78, 1.0)) if kind == "m" else math.sin(math.pi * _span(p, .6, 1.0))
            kb = geo["yb"] - ROPE["seize"][-1] - 3.0
            if s1 > 0 and s0 < Lv:
                ya_, yb_ = geo["top"] + max(0.0, s0), geo["top"] + min(Lv, s1)
                if sq > .02:
                    yb_ = min(yb_, kb)
                if yb_ > ya_:
                    c = stg.cut((stg.box[0], ya_, stg.box[2], yb_))
                    if c:
                        c.rows(lit_v(ph), ya_, yb_)
                        out.append(c.export(scale))
            if sq > .02:                                  # 搭档的结被拉一下
                c = stg.cut((stg.box[0], kb, stg.box[2], stg.box[3]))
                if c:
                    c.im.paste(lane["under"].crop(c.rect), (0, 0))
                    lane["draw"](c.im, c.origin(), lit=.7 * sq, pose=.9 * sq, yr=(c.g[1], c.g[3]))
                    out.append(c.export(scale))
        elif tie:
            sq = math.sin(math.pi * _span(p, .55, 1.0)) if kind == "m" else math.sin(math.pi * p)
            if sq > .02:
                stg = tie["stage"]
                c = stg.cut()
                c.im.paste(tie["under"].crop(c.rect), (0, 0))
                tie["draw"](c.im, c.origin(), lit=.7 * sq, pose=.9 * sq)
                out.append(c.export(scale))
        return out
    return {"patches": patches, "mate": mate}


# ---------------------------------------------------------------- 远古之怒：下摆（海水江崖）
# foot = 卡底多留的高度；water = 立水（斜纹）的高；stripe = 每道斜纹的宽；slope = 斜纹每升 1u 往右走多少；scale_r = 平水
# 每片浪（半圆的鳞）的半径；rise = 后面一排比前面一排高多少；room = 浪上方留给涌浪的高度；swell = 涌浪的 (宽, 高)
HEM = {"foot": 30.0, "water": 13.0, "stripe": 4.0, "slope": .5, "scale_r": 7.0, "rise": 4.0, "room": 9.0, "swell": (104.0, 8.4)}


def hem_colors(tok: dict, lose: bool) -> list:
    """立水的四道一组（深 → 中 → 浅 → 中）：都从称号的 enamel / accent 来，平涂；最浅的一道也比 accent 深（不和金色维度条抢）。"""
    e, a = tok["enamel"], tok["accent"]
    return [_mix(e, RS.DEEP, .58), _mix(e, RS.DEEP, .2), _mix(e, a, .5), _mix(e, RS.DEEP, .2)]


def hem_height() -> float:
    return HEM["water"] + HEM["rise"] + HEM["scale_r"] + HEM["room"]


def _hem_draw(img, k: float, origin: tuple, x0: float, x1: float, yb: float, tok: dict, lose: bool, swell: float | None = None) -> None:
    """下摆（x0–x1，底边 yb）。从下往上：立水斜纹 → 一道压线 → 两排半叠的浪（鳞形的平水）。swell = 涌浪的浪峰在哪（x）：
    两排浪后面再涌起一道更高的浪（一个平涂的鼓包 + 浪脊一道亮边），画在浪的后面。"""
    cols = hem_colors(tok, lose)
    H = hem_height()
    L = _Layer(img, k, (x0, yb - H, x1, yb), origin, ss=1)
    yw = yb - HEM["water"]                                # 立水的上沿
    r = HEM["scale_r"]
    body, rim, inner = _mix(tok["enamel"], RS.DEEP, .5), tok["ink"], _mix(tok["enamel"], tok["accent"], .45)
    if swell is not None:
        sw_, sh_ = HEM["swell"]
        top = yw - HEM["rise"] - r
        pts = [(swell - sw_ / 2 + sw_ * i / 24, top + 1.5 - (sh_ + 1.5) * math.sin(math.pi * i / 24) ** 2) for i in range(25)]
        m, d = L.new()
        L.poly(d, [(pts[0][0], yw)] + pts + [(pts[-1][0], yw)])
        L.paint(m, cols[1])
        m, d = L.new()
        L.stroke(d, pts[3:-3], 1.1)
        L.paint(m, rim)
        m, d = L.new()
        L.stroke(d, [(x, y + 2.6) for x, y in pts[6:-6]], .8)
        L.paint(m, inner)
    sw, sl = HEM["stripe"], HEM["slope"]
    j0, j1 = math.floor((x0 - HEM["water"] * sl) / sw) - 1, math.ceil(x1 / sw) + 1
    for ci, c in enumerate(cols):
        m, d = L.new()
        for j in range(j0, j1):
            if j % len(cols) == ci:
                xa = j * sw
                L.poly(d, [(xa, yb), (xa + sw, yb), (xa + sw + HEM["water"] * sl, yw), (xa + HEM["water"] * sl, yw)])
        L.paint(m, c)
    for cy, off in ((yw - HEM["rise"], .5), (yw + .2, .0)):          # 后面一排先画，前面一排压在上面
        for col, f in ((rim, 1.0), (body, .86), (inner, .52), (body, .38)):
            m, d = L.new()
            x = (math.floor(x0 / (2 * r)) - 1 + off) * 2 * r
            while x < x1 + 2 * r:
                L.dot(d, x, cy, r * f)
                x += 2 * r
            m.paste(0, (0, max(0, round((cy - L.uy) * k)), m.width, m.height))      # 只要上半圆
            L.paint(m, col)
    m, d = L.new()                                        # 立水和浪之间一道压线
    L.poly(d, [(x0, yw - .1), (x1, yw - .1), (x1, yw + .9), (x0, yw + .9)])
    L.paint(m, tok["ink"])
    L.commit()


@functools.lru_cache(maxsize=8)
def _hem_strip(tid: str, lose: bool, wu: int, k: float, base: tuple):
    """整条下摆的落定状态（RGB，wu × hem_height() u，画布分辨率；只读，按称号缓存——下摆不随对局变）。"""
    from PIL import Image
    img = Image.new("RGBA", (round(wu * k), round(hem_height() * k)), tuple(base) + (255,))
    _hem_draw(img, k, (0, 0), 0, wu, hem_height(), RS.tokens(tid, lose), lose)
    return img.convert("RGB")


def _swell_width() -> float:
    """涌浪那一段的宽：取浪的周期的整数倍——每帧挪整数个周期，前面两排浪的相位不变，整段是同一张图平移。"""
    per = 2 * HEM["scale_r"]
    return math.ceil(HEM["swell"][0] / per) * per


@functools.lru_cache(maxsize=8)
def _hem_swell(tid: str, lose: bool, k: float, base: tuple):
    """涌浪经过时那一段下摆（RGB，_swell_width() 宽，从下摆顶到压线为止；立水不在里面——它不动）。只读，按称号缓存。"""
    from PIL import Image
    W, H = _swell_width(), hem_height()
    img = Image.new("RGBA", (round(W * k), round(H * k)), tuple(base) + (255,))
    _hem_draw(img, k, (0, 0), 0, W, H, RS.tokens(tid, lose), lose, swell=W / 2)
    return img.convert("RGB").crop((0, 0, img.width, round((H - HEM["water"] + .9) * k)))


def _dragon_build(cv, w: float, h: float, tid: str, tok: dict, lose: bool):
    """远古之怒的画布：卡底多出的那一截（cv.foot）铺成下摆。卡太高、没留出下摆（cv.foot = 0）→ 不画，也没有瞬间。"""
    if not getattr(cv, "foot", 0):
        return None
    k = cv.k
    x0, x1 = math.ceil(FW), math.floor(w - FW)
    yb = h - FW
    y0 = yb - hem_height()
    base = tuple(cv.face)
    cv.img.paste(_hem_strip(tid, lose, x1 - x0, k, base), (round(x0 * k), round(y0 * k)))
    _redraw(cv)
    cv.hem = {"box": (x0, y0, x1, yb), "water": yb - HEM["water"]}
    _gif_keep(cv, *hem_colors(tok, lose)[1:3], tok["ink"])
    st = _Stage(cv, (x0, y0, x1, yb - HEM["water"] + 1), h)
    W, per = _swell_width(), 2 * HEM["scale_r"]

    def patches(kind: str, p: float, scale: int) -> list:
        """涌浪：两排浪后面涌起一道更高的浪，从左推到右（呼应 = 从右退回左，走得快）。立水和前面两排浪不动，每帧只换
        浪峰经过的那一段；动的是形（浪涌起来、推过去），不是颜色扫过。"""
        t = p if kind == "m" else 1 - p
        left = -W + per * round((x1 - x0 + W) * t / per)   # 这一段的左缘（下摆自己的坐标）：周期的整数倍
        a, b = max(0, left), min(x1 - x0, left + W)
        c = st.cut((x0 + a, y0, x0 + b, yb)) if b > a else None
        if not c:
            return []
        tile = _hem_swell(tid, lose, k, base)
        gx, gy = c.origin()
        c.im.paste(tile.crop((round((a - left) * k), 0, round((b - left) * k), tile.height)), (round((x0 + a - gx) * k), round((y0 - gy) * k)))
        return [c.export(scale)]
    return {"patches": patches}


# 每个试点称号的画布：foot = 卡底多留的高度（下摆）；under = 画布主人那一行字底下的构造；build = 卡定高之后画的构造，
# 返回标志性瞬间（{"patches": (kind, p, scale) → [((x, y), RGB)]}）或 None；lane = 构造占不占左页边（占了，行装饰的布边让开）
CANVAS = {
    "hf_couture":     {"under": _couture_under, "build": _couture_build},
    "hf_twin_souls":  {"build": _twin_build, "lane": True},
    "hf_dragon_robe": {"build": _dragon_build, "foot": HEM["foot"]},
}
PILOT = tuple(CANVAS)


def _mark_snapshot(cv):
    mk = getattr(cv, "mark", None)
    if not mk:
        return None
    x, y = mk["pos"]
    box = (max(0, x), max(0, y), min(cv.img.width, x + mk["img"].width), min(cv.img.height, y + mk["img"].height))
    return box, cv.img.crop(box).convert("RGB")


def structure(cv, w: float, h: float, cut: float, tid: str, tok: dict, lose: bool) -> None:
    """外框 + 称号自己的构造 + 标志性瞬间（report_skin.Skin.frame 最后调）。动图要的东西记在 cv.sig；字标框里被接缝 / 外框 /
    构造压住的像素记在 cv.mark_hold：扫光时这些像素保持静态图的样子（外发光叠在珠子 / 绳股这种细花纹上，每个扫光帧
    都要把花纹重写一遍，实测最坏卡多 30 KB）。"""
    from PIL import Image, ImageChops
    snap = getattr(cv, "mark_snap", None)
    frame(cv, w, h, cut, tid, tok, lose)
    spec = CANVAS[tid]["build"](cv, w, h, tid, tok, lose)
    _redraw(cv)
    if snap:
        box, before = snap
        diff = ImageChops.difference(before, cv.img.crop(box).convert("RGB")).convert("L").point(lambda v: 255 if v else 0)
        k = cv.k

        def hold(scale: int, mbox: tuple):
            """字标框（导出像素 mbox）里属于外框 / 构造的像素（L 遮罩）。"""
            if not diff.getbbox():
                return None
            f = scale / k
            small = diff.resize((max(1, round(diff.width * f)), max(1, round(diff.height * f))), Image.BOX).point(lambda v: 255 if v else 0)
            m = Image.new("L", (mbox[2] - mbox[0], mbox[3] - mbox[1]), 0)
            m.paste(small, (round(box[0] * f) - mbox[0], round(box[1] * f) - mbox[1]))
            return m if m.getbbox() else None
        cv.mark_hold = hold
    if spec:
        cv.sig = Moment(tid=tid, patches=spec["patches"], mate=spec.get("mate"), **{n: SIG[n] for n in _MOMENT_SIG})
