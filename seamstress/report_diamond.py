"""名人堂分层战报 ③a 期：钻石档试点（hof-report-skins/PHASE3-PLAN.md；交审图 phase3/pilot/）。

本期只有三个钻石称号走这里（PILOT）：峡谷之星 / 灵魂羁绊 / 远古之怒；其余钻石和全部宗师仍按铂金画（report_skin）。
只在 **Discord 横版整卡**（维度条版、不带第一人称）生效；竖版、本机小窗、斗魂一律退回铂金画法（report_skin.Skin.is_diamond）。

钻石三层：
1. 胶囊母题（capsule_motif）：两端收尖的胶囊里，尖角处一枚本称号的小母题（星 / 结 / 鳞），不出胶囊轮廓。
2. 行装饰（row_deco，不是第一名也有）：总评分条换成家族线迹 + 称号端点；名字后一枚小记号；行底一层很淡的称号色布底。
   只动 cv.row_slots 给的位置；布底和记号按字形外扩 1u 挖空；一张卡 ≥ 3 行带装饰时，非画布主人的行只留评分条线迹（row_plan）。
3. 画布（第一名是试点钻石时）：铂金全部 + 数据区材质底布（ground）+ 字标后悬挂旗 + 材质外框和三角角饰（frame）+
   一个独一份的「标志性瞬间」（SIG；静态图 = 末帧，动图里在一圈开头播一次，见 charts._motion_gif 的 sig 档）。

画法规则（PLAN §13）：全部程序自绘（线、缝、鳞、布的变化），不做粒子贴图；光从左上来（亮边在上 / 左，影在下 / 右）；
标志性瞬间按字形挖空（字、数字上不透明度为 0）。底布纹理只用「横向连续」的结构（横棱 / 横向粗节 / 稀疏的短竖纱）：
GIF 按行做 LZW，斜纹、鳞纹这类每行相位都变的纹理第 0 帧要多 110–270 KB，横向结构只多约 20–40 KB（PILOT.md 有实测）。
只用 Pillow（CI 不装 numpy）。"""
from __future__ import annotations

import functools
import math
import random

from . import charts, title_visual as V
from . import report_skin as RS

GOLD = charts._rgb(charts.S["gold"])
WHITE = (255, 255, 255)
SS = 2                                              # 小图层再超采样 2 倍（画布本身已是导出的 2 倍）→ 导出后 4 × 4 抗锯齿

# 底布：tint = 往称号 enamel 偏多少；hi / lo = 纹理亮纱（混 accent）/ 暗纱（混 DEEP）的占比，亮度振幅约 ±5 / 255
GROUND = {"tint": .10, "keep_c": .96, "hi": .05, "lo": .20, "tex_x": charts.S["wide"]["seam_x"]}
# 外框（u；都落在导出整像素上：1/3u = 1 px）：外暗线 → 3u 倒角带 → 暗槽 → 内细线
FRAME = {"dark": 2 / 3, "bevel": 3.0, "groove": 1 / 3, "hair": 1 / 3, "gold": .68, "corner": 11.0}
# 行装饰：cloth = 行布底最左端的不透明度（向右渐隐到 cloth_to × 行宽处为 0）；bar_h = 评分条线迹的总高；end = 端点半径；
# mark = 名字后记号的半径 / 离名字的距离；halo = 按字形挖空的外扩
ROW = {"cloth": .11, "cloth_to": .86, "cloth_d": 40, "bar_h": 3.0, "end": 3.1, "mark": 3.4, "mark_gap": 5.0, "halo": 1.0, "quiet_at": 3}
# 悬挂旗（字标后面）：左右比字标墨迹多出 pad，垂到 drop（卡上的 y），底边形状按家族
BANNER = {"pad": 5.0, "drop": 51.0, "notch": 4.5, "edge": .55}
# 标志性瞬间：一遍 n 帧（含落定）、共 ms；tiers = 体积超限时依次降到的帧数（0 = 只留静态末帧）；pad = 动图小块四周多画的 u
SIG = {"n": 18, "ms": 1080, "tiers": (18, 10, 6, 0), "pad": 2}


def _mix(a, b, t: float) -> tuple:
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _ease(t: float) -> float:
    """缓入缓出（smootherstep）：标志性瞬间里所有位移都走它，首尾速度为 0。"""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


def _span(p: float, a: float, b: float) -> float:
    """p 落在 [a, b] 里的进度（0–1，线性）。"""
    return max(0.0, min(1.0, (p - a) / (b - a))) if b > a else float(p >= b)


def metal(tok: dict, lose: bool) -> dict:
    """外框金属：金和称号 accent 混合，上 / 左亮、下 / 右暗。负场金先压灰。"""
    gold = _mix(GOLD, (0xB4, 0xB8, 0xC4), .6) if lose else GOLD
    m = _mix(tok["accent"], gold, FRAME["gold"])
    return {"hi": _mix(m, WHITE, .45), "top": _mix(m, RS.DEEP, .12), "mid": _mix(m, RS.DEEP, .32), "low": _mix(m, RS.DEEP, .52),
            "lo": _mix(m, RS.DEEP, .66), "dark": _mix(RS.DEEP, m, .08)}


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


# ---------------------------------------------------------------- 母题（星 / 结 / 鳞）：胶囊、名字后记号、评分条端点、织唛方垫共用
def _star_pts(cx: float, cy: float, r: float, waist: float = .26, rot: float = 0.0) -> list:
    """四芒星：四个尖 r，腰 r × waist。"""
    out = []
    for i in range(8):
        a = rot + i * math.pi / 4
        rr = r if i % 2 == 0 else r * waist
        out.append((cx + rr * math.sin(a), cy - rr * math.cos(a)))
    return out


def _scale_pts(cx: float, cy: float, r: float, rot: float = 0.0) -> list:
    """一片鳞：上缘圆、下端收成一个钝尖（rot = 0 尖朝下；rot = −90° 尖朝右）。"""
    pts = []
    for i in range(13):                                   # 上半圆
        a = math.pi + i * math.pi / 12
        pts.append((.86 * r * math.cos(a), -.18 * r + .82 * r * math.sin(a)))
    pts += [(.80 * r, .22 * r), (.42 * r, .74 * r), (0, r), (-.42 * r, .74 * r), (-.80 * r, .22 * r)]
    c, s = math.cos(rot), math.sin(rot)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def _ring_pts(cx: float, cy: float, r: float, a0: float = 0.0, a1: float = 2 * math.pi, n: int = 28) -> list:
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def motif(L: _Layer, kind: str, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0,
          tight: float = 1.0) -> None:
    """在图层上画一枚母题（半径 r）。光从左上来：亮边 ink，主体 accent，压在下面的一股 / 一侧用 enamel 压暗。
    tight（只对结）：1 = 打紧；< 1 = 两个环还松着（标志性瞬间里收紧用）。"""
    acc, ink = tok["accent"], tok["ink"]
    if kind == "star":
        m, d = L.new()
        L.poly(d, _star_pts(cx, cy, r))
        L.paint(m, acc, alpha)
        m, d = L.new()                                    # 竖向那一道更亮（十字星的主光）
        L.poly(d, _star_pts(cx, cy, r, .13))
        L.paint(m, ink, alpha)
    elif kind == "knot":                                  # 两个互相套住的环：两股线各一色，交叠处一上一下
        rr, off, w = r * .60 / tight ** .5, r * .46 * (2 - tight), max(.5, r * .24)
        a, b = (cx - off, cy), (cx + off, cy)
        m, d = L.new()
        L.stroke(d, _ring_pts(*a, rr), w, cap=False)
        L.paint(m, acc, alpha)
        m, d = L.new()
        L.stroke(d, _ring_pts(*b, rr), w, cap=False)
        L.paint(m, ink, alpha)
        m, d = L.new()                                    # 左环在下方那个交点压回右环之上
        L.stroke(d, _ring_pts(*a, rr, .15, 1.05, 8), w, cap=False)
        L.paint(m, acc, alpha)
    elif kind == "scale":                                 # 一片鳞：accent 鳞身，根部（被上一片压住的那头）压暗，尖端一道 ink 亮缘
        c, s = math.cos(rot), math.sin(rot)

        def at(x, y):
            return cx + x * c - y * s, cy + x * s + y * c
        m, d = L.new()
        L.poly(d, _scale_pts(cx, cy, r, rot))
        L.paint(m, ink, alpha)
        m, d = L.new()                                    # 鳞身比外廓往根部缩一点 → 尖端露出亮缘
        L.poly(d, _scale_pts(*at(0, -.16 * r), r * .84, rot))
        L.paint(m, acc, alpha)
        m, d = L.new()
        L.poly(d, _scale_pts(*at(0, -.46 * r), r * .50, rot))
        L.paint(m, _mix(acc, tok["enamel"], .55), alpha)


def capsule_motif(cv, lay: dict, X0: float, Y0: float, X1: float, Y1: float, tok: dict) -> None:
    """钻石胶囊的母题：画在尖角里（胶囊轮廓之内，不占字的留白）。星只在右尖；结、鳞左右各一。
    两行的胶囊尖角更深、字离尖角更近：母题不跟着放大，并且整枚退到字的左 / 右缘 1.2u 之外。"""
    kind = PILOT[lay["tid"]]["motif"]
    half = (Y1 - Y0) / 2
    q = half * RS.CAP["point"]
    cy = (Y0 + Y1) / 2
    r = min(q * .52, half * .34, 3.4)
    room = min(lay["left"], lay["right"]) - 1.2           # 尖端到字之间能用的宽

    def at(c: float, ext: float) -> float:                # 母题中心离尖端多远：想放在 c，但右缘（c + ext）不越过 room
        return min(c, room - ext)
    L = _Layer(cv.img, cv.k, (X0, Y0, X1, Y1))
    if kind == "star":
        motif(L, "star", X1 - at(q * .60, r * 1.25), cy, r * 1.25, tok)
    elif kind == "knot":
        c = at(q * .86, r * .92 * 1.32)
        for x in (X0 + c, X1 - c):
            motif(L, "knot", x, cy, r * .92, tok)
    else:
        c = at(q * .66, r * 1.05)
        motif(L, "scale", X0 + c, cy, r * 1.05, tok, rot=math.pi / 2)
        motif(L, "scale", X1 - c, cy, r * 1.05, tok, rot=-math.pi / 2)
    L.commit()
    _redraw(cv)


def tag_slot(tid: str):
    """织唛左端的方垫里画本称号的母题（report_skin._tag 的 emblem_slot 回调）。"""
    def draw(cv, x0, y0, x1, y1):
        tok = RS.tokens(tid, RS.lost(getattr(cv, "head", None) or {}))
        cv.rect(x0, y0, x1, y1, _mix(RS.DEEP, tok["enamel"], .46))
        cv.rect(x1 - 1 / 3, y0, x1, y1, _mix(RS.DEEP, tok["enamel"], .85))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        L = _Layer(cv.img, cv.k, (x0, y0, x1, y1))
        kind = PILOT[tid]["motif"]
        motif(L, kind, cx, cy, {"star": 6.6, "knot": 6.2, "scale": 5.6}[kind], tok, rot=math.pi if kind == "scale" else 0)
        L.commit()
        _redraw(cv)
        cv.tag_slot = (x0, y0, x1, y1)
    return draw


# ---------------------------------------------------------------- 数据区材质底布
def _tile_dupioni(hi, lo, W, H, s, rnd):
    """双宫绸（峡谷之星）：横向粗节——稀疏的、长短不一的梭形亮节，节下一道细影；节与节之间是平的。"""
    cw, ch = 96, 24                                       # 每格一个粗节（再密 GIF 第 0 帧就要多几十 KB）
    for j in range(int(H // ch)):
        for i in range(int(W // cw)):
            ln, th = rnd.choice((16, 24, 36, 50)), rnd.choice((2 / 3, 1.0, 1.0, 4 / 3))
            x, y = i * cw + rnd.uniform(0, cw - ln - 2), j * ch + rnd.randrange(1, ch - 3)
            hi.polygon([(x * s, (y + th / 2) * s), ((x + ln * .3) * s, y * s), ((x + ln * .7) * s, y * s), ((x + ln) * s, (y + th / 2) * s),
                        ((x + ln * .7) * s, (y + th) * s), ((x + ln * .3) * s, (y + th) * s)], fill=255)
            if rnd.random() < .4:
                lo.rectangle([(x + ln * .18) * s, (y + th) * s, (x + ln * .82) * s, (y + th + 1 / 3) * s - 1], fill=255)


def _tile_linen(hi, lo, W, H, s, rnd):
    """亚麻平纹（灵魂羁绊）：间距、粗细、深浅都不匀的纬纱（整行）+ 很稀的短经纱结（竖向短节），像手织布。"""
    y = 2.0
    while y < H - 2:
        th = rnd.choice((1 / 3, 1 / 3, 2 / 3))
        (hi if rnd.random() < .5 else lo).rectangle([0, y * s, W * s, (y + th) * s - 1], fill=rnd.choice((150, 200, 255)))
        y += th + rnd.choice((7, 9, 12, 15))
    for j in range(int(H // 32)):
        for i in range(int(W // 48)):
            x, y0 = i * 48 + rnd.randrange(2, 44) + rnd.choice((0, 1 / 3)), j * 32 + rnd.uniform(2, 22)
            (hi if rnd.random() < .5 else lo).rectangle([x * s, y0 * s, (x + 1 / 3) * s - 1, (y0 + rnd.choice((3, 4, 6))) * s], fill=230)


def _tile_kesi(hi, lo, W, H, s, rnd):
    """缂丝（远古之怒，龙袍的织法）：规则的横棱（12u 一道：一线亮纬、下面一线暗）+ 错位的短「水路」（通经断纬留下的小竖缝）。"""
    y = 2.0
    while y < H:
        hi.rectangle([0, y * s, W * s, (y + 1 / 3) * s - 1], fill=230)
        lo.rectangle([0, (y + 1 / 3) * s, W * s, (y + 2 / 3) * s - 1], fill=200)
        y += 12.0
    for j in range(int(H // 24)):
        for i in range(int(W // 96)):
            x, y0 = i * 96 + (48 if j % 2 else 0) + rnd.choice((2, 6, 10)), j * 24 + 4
            lo.rectangle([x * s, y0 * s, (x + 1 / 3) * s - 1, (y0 + 2.67) * s], fill=255)


MATERIAL = {"dupioni": (_tile_dupioni, 192, 96), "linen": (_tile_linen, 96, 96), "kesi": (_tile_kesi, 96, 48)}


@functools.lru_cache(maxsize=8)
def _tile(material: str, k: float) -> tuple:
    """(hi, lo) 两张 L 平铺遮罩（画布分辨率）。固定种子：同样的输入出同样的像素。"""
    from PIL import Image, ImageDraw
    fn, w, h = MATERIAL[material]
    size = (round(w * k), round(h * k))
    hi, lo = Image.new("L", size, 0), Image.new("L", size, 0)
    fn(ImageDraw.Draw(hi), ImageDraw.Draw(lo), w, h, k, random.Random(11))
    return hi, lo


def _oklab(c: tuple) -> tuple:
    def lin(v):
        v /= 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in c)
    l_ = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    m_ = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    s_ = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * l_ + .7936177850 * m_ - .0040720468 * s_, 1.9779984951 * l_ - 2.4285922050 * m_ + .4505937099 * s_,
            .0259040371 * l_ + .7827717662 * m_ - .8086757660 * s_)


def _from_oklab(L: float, a: float, b: float) -> tuple:
    l_, m_, s_ = L + .3963377774 * a + .2158037573 * b, L - .1055613458 * a - .0638541728 * b, L - .0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    lin = (4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s,
           -.0041960863 * l - .7034186147 * m + 1.7076147010 * s)

    def enc(v):
        v = min(1.0, max(0.0, v))
        return round(255 * (12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055))
    return tuple(enc(v) for v in lin)


def ground_base(enamel: tuple) -> tuple:
    """底布底色：卡底藏青往称号 enamel 偏 GROUND["tint"]——在 OKLab 里只偏色相（a / b），明度保持卡底的，彩度不低于卡底的
    keep_c 倍。直接按 RGB 混的话，暖色（远古之怒的橙褐）会把藏青冲成发灰的紫褐，看着脏；这样偏出来仍是一块干净的深色布。"""
    L0, a0, b0 = _oklab(RS.NAVY)
    _L1, a1, b1 = _oklab(enamel)
    t = GROUND["tint"]
    a, b = a0 + (a1 - a0) * t, b0 + (b1 - b0) * t
    c0, c = math.hypot(a0, b0), math.hypot(a, b) or 1e-9
    f = max(c, c0 * GROUND["keep_c"]) / c
    return _snap(_from_oklab(L0, a * f, b * f))


def _snap(c: tuple) -> tuple:
    """大面积底色的每个通道都落在 4 的倍数上。Pillow 往固定调色板上量化时按每通道 6 位（4 级一格）查最近色：缩小出来的字边
    会带一圈比底色高 1–3 级的像素，底色在格子底部时它们和底色同格、并成一个色号；底色在格子上半（余 2 / 3）时它们掉进隔壁格，
    每个字边多出一圈色号变化——实测整卡 GIF 第 0 帧差 20–40 KB（PILOT.md）。"""
    return tuple(v - v % 4 for v in c)


def ground_colors(tid: str, lose: bool) -> dict:
    tok = RS.tokens(tid, lose)
    base = ground_base(tok["enamel"])
    return {"base": base, "hi": _snap(_mix(base, tok["accent"], GROUND["hi"] + .02)), "lo": _snap(_mix(base, RS.DEEP, GROUND["lo"]))}


@functools.lru_cache(maxsize=6)
def _strip(tid: str, lose: bool, k: float, wpx: int):
    """整卡宽、一个平铺周期高的底布条（RGB，按称号着色）。只读，按称号缓存。"""
    from PIL import Image
    col = ground_colors(tid, lose)
    hi, lo = _tile(PILOT[tid]["material"], k)
    tile = Image.new("RGBA", hi.size, col["base"] + (255,))
    tile.paste(col["lo"] + (255,), (0, 0), lo)
    tile.paste(col["hi"] + (255,), (0, 0), hi)
    strip = Image.new("RGBA", (wpx, tile.height), col["base"] + (255,))        # RGBA：直接贴进画布，不逐次转换
    xe = min(wpx, round(GROUND["tex_x"] * k))             # 纹理只织在左栏（排名）；右栏（曲线 / 雷达）是同色平涂：
    for x in range(0, xe, tile.width):                    # 雷达在动图里逐帧重传，纹理铺在它下面每一帧都要跟着多传
        strip.paste(tile.crop((0, 0, min(tile.width, xe - x), tile.height)), (x, 0))
    return strip


def cloth_into(img, k: float, tid: str, lose: bool, origin: tuple, wpx: int, top: float = RS.HEAD["h"]) -> None:
    """把底布铺进 img（左上角 = 卡上的 origin u；卡上 y < top 的部分不铺）。相位按卡的坐标对齐：小画布上铺出来的和整卡逐像素相同。"""
    ox, oy = round(origin[0] * k), round(origin[1] * k)
    y = max(0, round(top * k) - oy)                       # img 里开始铺的那一行
    if ox >= round(GROUND["tex_x"] * k):                  # 整块都在右栏：平涂一次（雷达小画布每个状态都走这里）
        if y < img.height:
            img.paste(ground_colors(tid, lose)["base"] + (255,), (0, y, img.width, img.height))
        return
    strip = _strip(tid, lose, k, wpx)
    th = strip.height
    while y < img.height:
        sy = (oy + y - round(top * k)) % th
        n = min(th - sy, img.height - y)
        img.paste(strip.crop((ox, sy, ox + img.width, sy + n)), (0, y))
        y += n


def ground(cv, tid: str, lose: bool) -> None:
    """数据区底布（页眉以下整张画布）+ 之后所有半透明线 / 面都按底布色预混（cv.face）；记下雷达小画布怎么铺同一块布。"""
    col = ground_colors(tid, lose)
    cloth_into(cv.img, cv.k, tid, lose, (0, 0), cv.img.width)
    cv.face = col["base"]
    wpx = cv.img.width

    def patch(sub, x0: float, y0: float) -> None:        # charts._radar_state：动图逐帧重画雷达的小画布
        cloth_into(sub.img, sub.k, tid, lose, (x0, y0), wpx)
        sub.face = col["base"]
    cv.ground_patch = patch
    cv.ground_flat_x = GROUND["tex_x"]                    # 这条线往右是平涂：雷达小画布不用多画一圈
    cv.ground_key = ("diamond", tid, lose)
    cv.ground = {"tid": tid, "lose": lose, "base": col["base"]}


def _ground_ref(cv, box_px: tuple):
    """box（画布像素）里「什么都没画时」的底：钻石底布 / 默认卡底平涂。行装饰和标志性瞬间拿它判断哪些像素是字。"""
    from PIL import Image
    w, h = box_px[2] - box_px[0], box_px[3] - box_px[1]
    g = getattr(cv, "ground", None)
    ref = Image.new("RGBA", (w, h), tuple(cv.face) + (255,))
    if g:
        cloth_into(ref, cv.k, g["tid"], g["lose"], (box_px[0] / cv.k, box_px[1] / cv.k), cv.img.width)
    return ref.convert("RGB")


def _keep(cv, box_px: tuple, ref=None, halo: float = ROW["halo"], soft: bool = False):
    """挖空遮罩（L，255 = 可以画）：box 里和底（ref，默认 _ground_ref）不同的像素算「已经画了东西」，外扩 halo u 后都不许画。
    外扩在每 u 一格的小图上做（同 report_skin._weave），不在大图上跑大核。soft：外扩圈的外沿留 1u 渐变（大面积淡色用，
    免得挖空的边是一格一格的）；字形本身和外扩圈以内仍是 0。"""
    from PIL import Image, ImageChops, ImageFilter
    region = cv.img.crop(box_px).convert("RGB")
    ref = ref if ref is not None else _ground_ref(cv, box_px)
    used = ImageChops.difference(region, ref).convert("L").point(lambda v: 255 if v else 0)
    n = max(1, round(halo))
    small = used.resize((max(1, round(used.width / cv.k)), max(1, round(used.height / cv.k))), Image.BOX).point(lambda v: 255 if v else 0)
    small = small.filter(ImageFilter.MaxFilter(2 * n + 1))
    keep = ImageChops.invert(small.resize(used.size, Image.BILINEAR))
    if not soft:
        keep = keep.point(lambda v: 255 if v >= 250 else 0)
    return ImageChops.multiply(keep, ImageChops.invert(used))


def _gif_keep(cv, *colors) -> None:
    """这张卡的动图调色板里要原样留一格的颜色（charts._gif_palette 的 extra）：称号 accent / ink 的细线。"""
    have = getattr(cv, "gif_colors", None)
    if have is None:
        have = cv.gif_colors = []
    for c in colors:
        if tuple(c[:3]) not in have:
            have.append(tuple(c[:3]))


# ---------------------------------------------------------------- 行装饰（自己那一行；不是第一名也有）
def row_plan(rows: list) -> dict:
    """{id(行): "full" | "quiet"}：本队里装备了试点钻石称号、且计分的行。防杂：≥ ROW["quiet_at"] 行带装饰时，
    非画布主人的行降为安静版（只留评分条线迹）。"""
    own = RS.owner_row(rows)
    deco = [r for r in rows if r.get("mine", True) and r.get("scored") and r.get("fame") in PILOT]
    crowded = len(deco) >= ROW["quiet_at"]
    return {id(r): ("quiet" if crowded and r is not own else "full") for r in deco}


def _st_chevron(L, d, a: float, b: float, y: float, h: float) -> None:
    """集结 · 人字针：一个个朝右的人字（和页眉人字纹同一个斜度）。"""
    p, x = 3.4, a + .4
    while x + h * .5 <= b:
        L.stroke(d, [(x, y - h / 2 + .3), (x + h * .5, y), (x, y + h / 2 - .3)], .72)
        x += p


def _st_twist(L, d, a: float, b: float, y: float, h: float, phase: float = 0.0) -> None:
    """羁绊 · 双股捻线里的一股：正弦走线（另一股相位差半周，由调用方换色再画）。"""
    lam, amp = 8.0, h / 2 - .45
    n = max(2, int((b - a) * 3))
    pts = [(a + (b - a) * i / n, y + amp * math.sin(2 * math.pi * (a + (b - a) * i / n - a) / lam + phase)) for i in range(n + 1)]
    L.stroke(d, pts, .78)


def _st_lozenge(L, d, a: float, b: float, y: float, h: float) -> None:
    """史诗 · 菱针：一粒粒首尾相接的小菱形（和页眉菱格提花同一个菱）。"""
    ln, x = 4.6, a + .2
    while x + ln * .8 <= b:
        L.poly(d, [(x, y), (x + ln * .42, y - h / 2 + .15), (x + ln * .84, y), (x + ln * .42, y + h / 2 - .15)])
        x += ln


def row_deco(cv, slot: dict, mode: str, lose: bool) -> None:
    """一行的装饰（mode = "full" / "quiet"）。只画在 slot 给的位置：行框（布底）、名字墨迹之后（记号）、评分条（线迹 + 端点）。
    布底 / 记号按字形外扩 1u 挖空；评分条先把默认的银色填充还原成底槽，再走线迹（长度仍 = 评分，端点圆心 = 评分位置）。"""
    from PIL import Image, ImageChops, ImageDraw
    r = slot["row"]
    tid = r["fame"]
    tok = RS.tokens(tid, lose)
    fam = V.TITLES[tid].family
    kind = PILOT[tid]["motif"]
    k = cv.k
    _gif_keep(cv, tok["accent"])
    x0, y0, x1, y1 = slot["box"]
    a, xe, b, sy = slot["bar"]
    h, er, mr = ROW["bar_h"], ROW["end"], ROW["mark"]
    # 先量、先还原，再染布：名字后那一小块是不是空的；默认的 2u 银色评分条还原成底（底槽 1u 线照旧）
    mx, my = slot["name_end"] + ROW["mark_gap"] + mr, slot["name_cy"]
    ML = _Layer(cv.img, k, (mx - mr - 1, my - mr - 1, mx + mr + 1, my + mr + 1))
    mark_ok = mode == "full" and mx + mr + 1 < x1 and _keep(cv, ML.px).getextrema()[0] == 255
    bx = (math.floor((a - .5) * k), math.floor((sy - 1.01) * k), math.ceil((xe + .5) * k), math.ceil((sy + 1.01) * k))
    cv.img.paste(_ground_ref(cv, bx), bx[:2])
    cv.d.line([(a * k, sy * k), (b * k, sy * k)], fill=slot["track"], width=max(1, round(k)))
    if mode == "full" and (getattr(cv, "ground", None) or {}).get("tid") != tid:
        # 画布主人在自己的钻石画布上不叠布底（整张底布已经是他的称号色，再叠一层同色只多体积）
        # ③ 行布底：称号色很淡的一层，从左往右渐隐、四边羽化。等效于铺在字的下面：每个像素按它离底布色有多远减淡——
        # 和底布相同的像素染足，字形 / 数字 / 维度条里面（色差 ≥ ROW["cloth_d"]）不染，抗锯齿边缘按比例（不留一圈挖空的硬边）
        L = _Layer(cv.img, k, (x0, y0 + 1, x1, y1 - 1), ss=1)
        dr, dg, db = ImageChops.difference(L.region.convert("RGB"), _ground_ref(cv, L.px)).split()
        far = ImageChops.lighter(ImageChops.lighter(dr, dg), db)
        keep = far.point([max(0, round(255 * (1 - v / ROW["cloth_d"]))) for v in range(256)])
        # 不用渐变（256 色下会断成色带）：一块平涂的淡色布，左边是齐的布边，右边是抽了纱的毛边——一根根纬纱长短不一
        ramp = Image.new("L", L.size, 0)
        rd_ = ImageDraw.Draw(ramp)
        rnd = random.Random(1000 + round(y0))
        th = max(1, round(k * 2))                         # 一束纬纱 2u（再细 GIF 第 0 帧每行要多几 KB）
        wpx, hpx = L.size
        solid, fray = wpx * ROW["cloth_to"] * .55, wpx * ROW["cloth_to"] * .45
        yy = 0
        while yy < hpx:
            edge = yy < th or yy + th >= hpx              # 上下两根边纱淡一半
            rd_.rectangle([0, yy, round(solid + fray * rnd.random() ** 1.6), yy + th - 1], fill=round(255 * ROW["cloth"] * (.5 if edge else 1)))
            yy += th
        L.paint(ramp, _mix(tok["enamel"], tok["accent"], .35), 1.0, keep)
        L.commit()
    if mark_ok:                                           # ① 名字后的小记号：整枚都落在空处才画（碰到胶囊 / 「我」签就不画）
        ML = _Layer(cv.img, k, (mx - mr - 1, my - mr - 1, mx + mr + 1, my + mr + 1))
        motif(ML, kind, mx, my, mr, tok, rot=math.pi if kind == "scale" else 0)
        ML.commit()
    # ② 评分条：线迹（家族）+ 端点（称号）。长度仍 = 评分；端点圆心 = 评分位置
    L = _Layer(cv.img, k, (a - 1, sy - max(h / 2, er) - .5, min(b, xe + er) + 1, sy + max(h / 2, er) + .5))
    end = xe - er * .55                                   # 线迹收在端点里
    if end > a + 2:
        if fam == "bond":
            for ph, col in ((math.pi, _mix(tok["accent"], tok["enamel"], .45)), (0.0, tok["accent"])):
                m, d = L.new()
                _st_twist(L, d, a, end, sy, h, ph)
                L.paint(m, col)
        else:
            m, d = L.new()
            (_st_lozenge if fam == "epic" else _st_chevron)(L, d, a, end, sy, h)
            L.paint(m, tok["accent"])
    if xe - er > a:
        motif(L, kind, xe, sy, er, tok, rot=-math.pi / 2)
    L.commit()
    _redraw(cv)


# ---------------------------------------------------------------- 画布：悬挂旗、外框、角饰
def _inset(w: float, h: float, cut: float, d: float) -> list:
    """外框剪口轮廓往里收 d（45° 剪口的两个顶点按 d·(√2 − 1) 推）。"""
    e = d * (math.sqrt(2) - 1)
    return [(d, d), (w - cut - e, d), (w - d, cut + e), (w - d, h - d), (d, h - d)]


def banner(cv, tid: str, tok: dict, lose: bool) -> None:
    """字标后面的悬挂旗：页眉布在字标那一段垂下来一截旗尾（垂到 BANNER["drop"]），底边按家族剪（集结燕尾 / 羁绊双带 /
    史诗爪尖），没有流苏。旗身就是页眉布本身（同色、不另起一块色）——字标的外发光底下多一种底色，动图里每帧扫光要多 ~20 KB。
    旗尾画在字标底下：先画旗尾，再把 charts 记下的字标图层重新叠上去（这块区域里只有页眉布、底布和字标）。"""
    from PIL import Image
    mk = getattr(cv, "mark", None)
    if not mk:
        return
    k = cv.k
    a, b = cv.mark_span
    H = RS.HEAD["h"]
    x0, x1 = max(FRAME["dark"] + FRAME["bevel"] + 1, a - BANNER["pad"]), b + BANNER["pad"]
    yb, n = BANNER["drop"], BANNER["notch"]
    fam = V.TITLES[tid].family
    xm = (x0 + x1) / 2
    if fam == "rally":                                    # 燕尾
        tail = [(x1, yb), (xm, yb - n), (x0, yb)]
    elif fam == "bond":                                   # 双带：两条带尾，各自斜剪
        g = 1.2
        tail = [(x1, yb - n * .2), (xm + g, yb), (xm + g, yb - n), (xm - g, yb - n), (xm - g, yb), (x0, yb - n * .2)]
    else:                                                 # 爪尖：三个尖，中间最长
        q = (x1 - x0) / 6
        tail = [(x1, yb - n), (x1 - q, yb - n * .35), (x1 - 2 * q, yb - n), (xm, yb), (x0 + 2 * q, yb - n), (x0 + q, yb - n * .35),
                (x0, yb - n)]
    shape = [(x0, H), (x1, H)] + tail
    L = _Layer(cv.img, k, (x0 - 1, H, x1 + 2, yb + 2))
    band = cv.skin["band"]
    m, d = L.new()                                        # 旗尾右下的影（压在底布上）
    L.poly(d, [(x + .8, y + .9) for x, y in shape])
    L.paint(m, RS.DEEP, .34)
    m, d = L.new()
    L.poly(d, shape)
    L.paint(m, band)
    m, d = L.new()                                        # 两侧和底边的 accent 细边
    L.stroke(d, [(x0 + .5, H)] + [(min(max(x, x0 + .5), x1 - .5), y - .5) for x, y in reversed(tail)] + [(x1 - .5, H)], 2 / 3, cap=False)
    L.paint(m, _mix(band, tok["accent"], BANNER["edge"]))
    lay, pos = mk["img"], mk["pos"]                       # 字标重新叠回去
    ov = Image.new("RGBA", L.size, (0, 0, 0, 0))
    ov.paste(lay, (pos[0] - L.px[0], pos[1] - L.px[1]))
    L.region.alpha_composite(ov)
    L.commit()
    _redraw(cv)
    cv.banner_box = (x0, H, x1, yb)


def _corner_rally(L, x: float, y: float, sx: int, sy: int, c: float, mt: dict) -> None:
    """集结：燕尾角——沿两条边各伸出一段带燕尾口的角片，转角一粒菱形。"""
    t = FRAME["dark"] + FRAME["bevel"] + FRAME["groove"] + FRAME["hair"] + .4

    def P(u, v):
        return x + sx * u, y + sy * v
    for arm, col in ((lambda u, v: P(u, v), mt["top"]), (lambda u, v: P(v, u), mt["low"])):
        m, d = L.new()
        L.poly(d, [arm(0, 0), arm(c, 0), arm(c - 1.8, t / 2), arm(c, t), arm(0, t)])
        L.paint(m, col)
    m, d = L.new()
    q = t * .78
    L.poly(d, [P(t + 1.2, t + 1.2 - q), P(t + 1.2 + q, t + 1.2), P(t + 1.2, t + 1.2 + q), P(t + 1.2 - q, t + 1.2)])
    L.paint(m, mt["hi"])


def _corner_bond(L, x: float, y: float, sx: int, sy: int, c: float, mt: dict) -> None:
    """羁绊：绳结角——转角处两个互相套住的方环（一亮一暗）。"""
    def P(u, v):
        return x + sx * u, y + sy * v
    for o, col in ((1.2, mt["low"]), (4.6, mt["hi"])):
        m, d = L.new()
        s = c * .52
        L.stroke(d, [P(o, o), P(o + s, o), P(o + s, o + s), P(o, o + s), P(o, o)], 1.15, cap=False)
        L.paint(m, col)
    m, d = L.new()                                        # 暗环有一段压回亮环之上：套住
    L.stroke(d, [P(1.2 + c * .52, 4.2), P(1.2 + c * .52, 1.2 + c * .52)], 1.15, cap=False)
    L.paint(m, mt["low"])


def _corner_epic(L, x: float, y: float, sx: int, sy: int, c: float, mt: dict) -> None:
    """史诗：鳞甲角——转角包一块三角甲片，斜边是两片并排的尖鳞（尖朝卡里）；上面再叠一块小一号、亮一档的。"""
    def P(u, v):
        return x + sx * u, y + sy * v

    def plate(size: float, bulge: float):
        pts = [P(0, 0), P(size, 0)]
        A, M, B = (size, 0.0), (size / 2, size / 2), (0.0, size)
        for (ua, va), (ub, vb) in ((A, M), (M, B)):
            for i in range(1, 9):
                f = i / 8
                lift = bulge * (1 - abs(2 * f - 1)) ** .75 / math.sqrt(2)       # 每一段中间鼓出一个尖
                pts.append(P(ua + (ub - ua) * f + lift, va + (vb - va) * f + lift))
        return pts
    for size, bulge, col in ((c + .6, 3.0, mt["dark"]), (c, 2.6, mt["low"]), (c * .62 + .5, 2.1, mt["dark"]), (c * .62, 1.8, mt["hi"])):
        m, d = L.new()
        L.poly(d, plate(size, bulge))
        L.paint(m, col)


CORNER = {"rally": _corner_rally, "bond": _corner_bond, "epic": _corner_epic}


def frame(cv, w: float, h: float, cut: float, tid: str, tok: dict, lose: bool) -> None:
    """材质外框：外暗线 + 3u 金属倒角带（上 / 左亮，下 / 右暗，剪口那一面居中）+ 暗槽 + 内细线；左上、左下、右下三个角按家族
    加角饰（右上是剪口，不加）。只画四条边带和角，不建整张图大小的遮罩。charts 默认那道 1u 明线不再画（cv.frame_line_off）。"""
    k = cv.k
    mt = metal(tok, lose)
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
    # 倒角带每一面三道：外沿一道棱线、中间带身、里沿一道收边。上 / 左两面受光（棱线最亮），右 / 下两面背光（里沿带一点反光）
    e1, e2 = d0 + 1 / 3, d1 - 2 / 3
    Q1, Q2 = _inset(w, h, cut, e1), _inset(w, h, cut, e2)
    tones = ((mt["hi"], mt["top"], mt["mid"]), (mt["top"], mt["mid"], mt["low"]), (mt["low"], mt["lo"], mt["low"]),
             (mt["low"], mt["lo"], mt["mid"]), (mt["hi"], mt["top"], mt["mid"]))        # 上、剪口、右、下、左
    for i in range(5):
        j = (i + 1) % 5
        for (A, B), fill in zip(((P1, Q1), (Q1, Q2), (Q2, P2)), tones[i]):
            dr.polygon([(x * k, y * k) for x, y in (A[i], A[j], B[j], B[i])], fill=fill)
    ring(P2, P3, mt["dark"])
    hair = (mt["mid"], mt["low"], mt["lo"], mt["lo"], mt["mid"])
    for i in range(5):
        j = (i + 1) % 5
        dr.polygon([(x * k, y * k) for x, y in (P3[i], P3[j], P4[j], P4[i])], fill=hair[i])
    c = FRAME["corner"]
    fn = CORNER[V.TITLES[tid].family]
    for x, y, sx, sy in ((0, 0, 1, 1), (0, h, 1, -1), (w, h, -1, -1)):
        box = (min(x, x + sx * (c + 2)), min(y, y + sy * (c + 2)), max(x, x + sx * (c + 2)), max(y, y + sy * (c + 2)))
        L = _Layer(cv.img, k, box)
        fn(L, x, y, sx, sy, c, mt)
        L.commit()
    _redraw(cv)
    _gif_keep(cv, tok["accent"], tok["ink"])
    cv.frame_line_off = True
    cv.frame_w = d3

    def hold(scale: int, box: tuple):
        """字标框（导出像素 box）里属于外框的像素（L 遮罩）：动图扫光时这些像素保持静态图的样子（外框压在字标的光上面）。"""
        from PIL import Image, ImageDraw
        m = Image.new("L", (box[2] - box[0], box[3] - box[1]), 0)
        dd = ImageDraw.Draw(m)
        dd.polygon([(x * scale - box[0], y * scale - box[1]) for x, y in P0], fill=255)
        dd.polygon([(x * scale - box[0], y * scale - box[1]) for x, y in _inset(w, h, cut, d3 + 1 / 3)], fill=0)
        return m if m.getbbox() else None
    cv.mark_hold = hold


# ---------------------------------------------------------------- 标志性瞬间
def partner_row(rows: list, own: dict) -> dict | None:
    """灵魂羁绊的搭档（数据里没有「固定搭档」字段，本期约定）：同队里也装备羁绊族称号的人；没有 → 本队下一名计分的人。"""
    mates = [r for r in rows if r.get("mine", True) and r.get("scored") and r is not own]
    for r in mates:
        t = r.get("fame")
        if t in V.TITLES and V.TITLES[t].family == "bond":
            return r
    return mates[0] if mates else None


def _wipe_x(size: tuple, x0: float, x1: float):
    """横向擦除遮罩（L）：x ≤ x0 处 255，x0 → x1 线性降到 0，之后 0。"""
    from PIL import Image
    w, h = size
    m = Image.new("L", size, 0)
    a, b = max(0, min(w, round(x0))), max(0, min(w, round(x1)))
    if a > 0:
        m.paste(255, (0, 0, a, h))
    if b > a:
        m.paste(Image.linear_gradient("L").rotate(90, expand=True).resize((b - a, h)), (a, 0))
    return m


def _sig_star(cv, tid: str, tok: dict, lose: bool):
    """峡谷之星 · 星落织唛：一颗星从字标右上沿弧线划过页眉上沿、落进织唛的方垫。末帧 = 一条平针绣的星轨（针脚由短到长、
    由暗到亮，每针下面一道影）+ 方垫里的四芒星亮起四道细芒。动图：针头带着一小段亮尾走弧线，针脚在它身后一针一针落下，
    落进方垫时星放大弹一下、细芒伸出来。"""
    slot = getattr(cv, "tag_slot", None)
    if not slot:
        return None
    k = cv.k
    sx, sy = (slot[0] + slot[2]) / 2, (slot[1] + slot[3]) / 2
    _a, b = cv.mark_span
    p0 = (b + 16, 15.5)                                   # 起点：字标右上
    p1 = ((p0[0] + sx) / 2 + 10, -6.5)                    # 控制点：弧顶贴着页眉上沿（信息条在下面）
    p2 = (sx - 1.2, sy - 3.2)

    def at(u):
        return ((1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u * u * p2[0],
                (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u * u * p2[1])
    N = 400                                               # 按弧长取针脚
    acc, prev, lens = 0.0, at(0), [0.0]
    for i in range(1, N + 1):
        q = at(i / N)
        acc += math.hypot(q[0] - prev[0], q[1] - prev[1])
        lens.append(acc)
        prev = q

    def u_at(d):
        lo, hi = 0, N
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if lens[mid] <= d else (lo, mid)
        f = (d - lens[lo]) / max(1e-9, lens[hi] - lens[lo])
        return (lo + f) / N
    stitches, d = [], 0.0
    while True:                                           # 针脚越走越长（2.4 → 4.8u），像越落越快
        st = 2.4 + 2.4 * (d / acc)
        if d + st > acc - 3.0:
            break
        stitches.append((u_at(d), u_at(d + st)))
        d += st + 2.2
    box = (math.floor(p0[0] - 4), 2, math.ceil(slot[2] + 4), math.ceil(max(p0[1], slot[3]) + 5))
    thread, hot, shade = _mix(tok["accent"], tok["ink"], .25), tok["ink"], _mix(cv.skin["band"], RS.DEEP, .55)

    def rays(img, origin, land: float) -> None:
        """落进方垫：四道细芒伸出来，星弹一下（land 0 → 1；1 = 末帧）。"""
        pop = 1 + .35 * math.sin(math.pi * min(1.0, land * 1.6)) * (1 - land)
        ray = _ease(min(1.0, land * 1.5))
        L = _Layer(img, k, (slot[0], slot[1], slot[2], slot[3]), origin)
        m, dd = L.new()
        L.poly(dd, _star_pts(sx, sy, 6.6 * pop * (1 + .32 * ray), .09))
        L.paint(m, hot, .85 * ray)
        m, dd = L.new()
        L.poly(dd, _star_pts(sx, sy, 6.6 * pop * .62, .2, math.pi / 4))
        L.paint(m, _mix(tok["accent"], hot, .5), .8 * ray)
        L.commit()

    def final(img, origin, keep) -> None:
        for i, (u0, u1) in enumerate(stitches):           # 每一针一个小图层（整条弧一张大遮罩太慢）
            f = i / max(1, len(stitches) - 1)             # 越靠近织唛越亮、越粗
            pts = [at(u0 + (u1 - u0) * j / 4) for j in range(5)]
            w = .7 + .7 * f
            xs_, ys_ = [x for x, _ in pts], [y for _, y in pts]
            L = _Layer(img, k, (min(xs_) - 2, min(ys_) - 2, max(xs_) + 2.5, max(ys_) + 3), origin, keep=keep)
            m, dd = L.new()
            L.stroke(dd, [(x + .35, y + .75) for x, y in pts], w)
            L.paint(m, shade, .25 + .35 * f)              # 针脚下的影
            m, dd = L.new()
            L.stroke(dd, pts, w)
            L.paint(m, _mix(thread, hot, .05 + .65 * f), .34 + .66 * f)
            L.commit()
        rays(img, origin, 1.0)

    def anim(im, fin, origin, p: float, keep) -> None:
        head = _ease(_span(p, .0, .72))                   # 针头沿弧线的位置（弧长比例）
        hx, hy = at(u_at(head * acc))
        px = round((hx - origin[0]) * k)                  # 针头左边已经缝好的那一段 = 末帧的像素
        if px > 0:
            im.paste(fin.crop((0, 0, min(px, fin.width), fin.height)), (0, 0))
        if 0 < p < .78:                                   # 针头：一粒亮点 + 一小段渐细的亮尾
            L = _Layer(im, k, (hx - 14, hy - 5, hx + 3, hy + 5), origin, keep=keep)
            for j in range(6):
                m, dd = L.new()
                L.dot(dd, *at(u_at(max(0.0, head * acc - 1.9 * j))), 1.5 - .2 * j)
                L.paint(m, hot, (1 - j / 6) * (1 - _span(p, .70, .78)))
            L.commit()
        land = _span(p, .68, 1.0)
        if land > 0:
            rays(im, origin, land)
    return {"box": box, "final": final, "anim": anim, "ref": "band"}


def _sig_twin(cv, tid: str, tok: dict, lose: bool):
    """灵魂羁绊 · 双股线：两股线从第一名那一行沿卡的左边距垂到搭档那一行，一路互相缠绕，两头各打一个结。
    动图：上面的结先系紧，两股线一边缠一边往下走，到搭档那一行收紧成第二个结。只走左边距（名次数字左边），不碰数据。"""
    rows = [sl["row"] for sl in cv.row_slots]
    own = RS.owner_row(rows)
    mate = partner_row(rows, own) if own else None
    so = next((sl for sl in cv.row_slots if sl["row"] is own), None)
    sm = next((sl for sl in cv.row_slots if sl["row"] is mate), None)
    if not (so and sm):
        return None
    k = cv.k
    x = (cv.frame_w + so["box"][0] + 3.2) / 2             # 外框内细线和名次数字之间的那条窄道的中线
    amp = min(2.3, (so["box"][0] + 3.2 - cv.frame_w) / 2 - 1.0)
    ya, yb = so["rank_cy"], sm["rank_cy"]
    y0, y1 = ya + 4.5, yb - 4.5
    n_half = max(2, round((y1 - y0) / 6.5))               # 半周数取整：两头的线正好收进结里
    lam = (y1 - y0) * 2 / n_half
    box = (math.floor(x - 6), math.floor(ya - 7), math.ceil(x + 6), math.ceil(yb + 7))
    c1, c2 = tok["accent"], _mix(tok["ink"], tok["accent"], .15)
    shade = _mix(cv.face, RS.DEEP, .6)

    def sx_(yy, ph):
        return x + amp * math.sin(2 * math.pi * (yy - y0) / lam + ph)

    def final(img, origin, keep) -> None:
        L = _Layer(img, k, box, origin, keep=keep)
        n = max(2, int((y1 - y0) * 1.5))
        for ph, col in ((0.0, c1), (math.pi, c2)):
            pts = [(sx_(y0 + (y1 - y0) * i / n, ph), y0 + (y1 - y0) * i / n) for i in range(n + 1)]
            m, d = L.new()
            L.stroke(d, [(px + .5, py + .5) for px, py in pts], 1.25)
            L.paint(m, shade, .5)
            m, d = L.new()
            L.stroke(d, pts, 1.15)
            L.paint(m, col)
        for ph, col, odd in ((0.0, c1, 1), (math.pi, c2, 0)):      # 交点上下交替：该压在上面的那一股补一小段
            m, d = L.new()
            for j in range(1, n_half):
                if j % 2 == odd:
                    yc = y0 + j * lam / 2
                    L.stroke(d, [(sx_(yy, ph), yy) for yy in (yc - 1.6, yc - .8, yc, yc + .8, yc + 1.6)], 1.15, cap=False)
            L.paint(m, col)
        motif(L, "knot", x, ya, 3.6, tok)
        motif(L, "knot", x, yb, 3.6, tok)
        L.commit()

    def anim(im, fin, origin, p: float, keep) -> None:
        k1 = _ease(_span(p, .0, .16))                     # 上结系紧
        run = _ease(_span(p, .10, .80))                   # 线往下走
        k2 = _ease(_span(p, .76, 1.0))                    # 下结系紧

        def rows_(ya_, yb_):                              # 这一段直接取末帧的像素
            a_, b_ = max(0, round((ya_ - origin[1]) * k)), min(fin.height, round((yb_ - origin[1]) * k))
            if b_ > a_:
                im.paste(fin.crop((0, a_, fin.width, b_)), (0, a_))
        if run > 0:
            rows_(y0, y0 + (y1 - y0) * run)
        if k1 >= 1:
            rows_(box[1], y0)
        elif k1 > 0:
            L = _Layer(im, k, (box[0], box[1], box[2], y0), origin, keep=keep)
            motif(L, "knot", x, ya, 3.6, tok, alpha=min(1.0, k1 * 1.6), tight=.5 + .5 * k1)
            L.commit()
        if k2 > 0:
            L = _Layer(im, k, (box[0], y1, box[2], box[3]), origin, keep=keep)
            motif(L, "knot", x, yb, 3.6, tok, alpha=min(1.0, k2 * 1.6), tight=.5 + .5 * k2)
            L.commit()
    return {"box": box, "final": final, "anim": anim, "ref": "ground", "mate": mate}


def _sig_scales(cv, tid: str, tok: dict, lose: bool):
    """远古之怒 · 鳞摆：页眉布的下摆翻成三排龙鳞（贴着接缝那一排最实，越往上越淡），鳞缘一道余烬色的绣线。
    动图：一道余烬从左往右沿下摆烧过去，烧到哪里，哪里的鳞就从布里显出来；锋面上的鳞缘是亮白的，烧过之后冷却成 accent。
    只在页眉下半截（信息条下面），按字形挖空。"""
    from PIL import Image, ImageChops
    k = cv.k
    H = RS.HEAD["h"]
    _a, b = cv.mark_span
    xa = b + BANNER["pad"] + 3
    xb = cv.w - cv.frame_w - 1
    sw, sh = 9.0, 4.6                                     # 一片鳞宽 / 一排的高
    reach = (.62, .40, .22)                               # 三排各铺多远（占下摆宽度）：越往上越短，往右收进布里
    xb = xa + (xb - xa) * reach[0]
    box = (math.floor(xa - 2), math.floor(H - sh * 3 - 3), math.ceil(xb + 2), H)
    band = cv.skin["band"]
    hot, cool = tok["ink"], tok["accent"]
    body = _mix(band, RS.DEEP, .30)
    st: dict = {}

    def arc(cx, yb_):
        """一片鳞的下缘：朝下鼓的弧。"""
        return [(cx + sw / 2 * math.cos(math.pi * i / 10), yb_ - sh * .15 - sh * .85 * (1 - math.sin(math.pi * i / 10))) for i in range(11)]

    def final(img, origin, keep) -> None:
        L = _Layer(img, k, box, origin, keep=keep)
        edges = Image.new("L", L.size, 0)
        deep, bright = _mix(cool, tok["enamel"], .42), _mix(cool, GOLD, .55)
        bins = 4                                          # 鳞缘的颜色从左到右分 4 段：左边已经冷成深铜，越靠右越亮（余烬还没冷透）
        for j in (2, 1, 0):                               # 先画上排（被下排压住）
            fade = (1.0, .62, .30)[j]
            yb_ = H - j * sh
            mb, db = L.new()
            mes = [L.new() for _ in range(bins)]
            cx = xa + (sw / 2 if j % 2 else 0) + sw / 2
            while cx + sw / 2 <= xa + (xb - xa) * reach[j] / reach[0]:
                pts = arc(cx, yb_)
                L.poly(db, pts + [(cx + sw / 2, yb_ + .2), (cx - sw / 2, yb_ + .2)])
                q = min(bins - 1, int((cx - xa) / (xb - xa) * bins))
                L.stroke(mes[q][1], pts, .62 + .25 * (1 - j / 3), cap=False)
                cx += sw
            L.paint(mb, body, .55 * fade)
            for q, (me, _de) in enumerate(mes):
                me = me.resize(L.size, Image.BOX)
                L.paint(me, _mix(deep, bright, (q / (bins - 1)) ** 1.5), fade)
                edges = ImageChops.lighter(edges, me.point(lambda v, f=fade: round(v * f)))
        if L.keep is not None:
            edges = ImageChops.multiply(edges, L.keep)
        st["edges"], st["px"] = edges, L.px                # 鳞缘遮罩：动图里锋面上的亮线用
        L.commit()

    def anim(im, fin, origin, p: float, keep) -> None:
        span = xb - xa
        front = xa + span * (-.10 + 1.25 * _ease(_span(p, .0, .90)))      # 余烬锋面
        w = span * .05
        fx = (front - origin[0]) * k
        im.paste(fin, (0, 0), _wipe_x(im.size, fx - w * k, fx))           # 锋面左边 = 末帧；锋面处一段软边
        ex, ey = st["px"][0] - round(origin[0] * k), st["px"][1] - round(origin[1] * k)
        e = st["edges"]
        lx = (front - origin[0]) * k - ex                                 # 鳞缘遮罩坐标里的锋面
        glow = ImageChops.multiply(_wipe_x(e.size, lx - w * k * .2, lx + w * k * .5),
                                   ImageChops.invert(_wipe_x(e.size, lx - w * k * 2.2, lx - w * k * .2)))
        region = im.crop((ex, ey, ex + e.width, ey + e.height))
        region.paste(hot + (255,), (0, 0), ImageChops.multiply(e, glow))
        im.paste(region, (ex, ey))
    return {"box": box, "final": final, "anim": anim, "ref": "band"}


PILOT = {
    "hf_couture":     {"material": "dupioni", "motif": "star",  "sig": _sig_star},      # 峡谷之星（集结）
    "hf_twin_souls":  {"material": "linen",   "motif": "knot",  "sig": _sig_twin},      # 灵魂羁绊（羁绊）
    "hf_dragon_robe": {"material": "kesi",    "motif": "scale", "sig": _sig_scales},    # 远古之怒（史诗）
}


def head_ink(cv) -> None:
    """记下页眉里已经画了字的地方（织布纹之前调用）：标志性瞬间按它挖空。"""
    from PIL import Image
    k = cv.k
    box = (0, 0, cv.img.width, math.ceil(RS.HEAD["h"] * k))
    cv.head_keep = _keep(cv, box, Image.new("RGB", (box[2], box[3]), cv.skin["band"]))


def signature(cv, tid: str, tok: dict, lose: bool) -> None:
    """画标志性瞬间的末帧（静态图），并把动图要的东西记在 cv.sig：{"box", "frame"(p, scale) → 导出尺寸的 RGB 小块, "ms", "tiers"}。
    动图的每一帧 = 「没画瞬间的底」上按进度贴末帧的一部分 + 少量现画的小图层（针头、结、余烬锋面），不重画整条线。
    小块四周多带 SIG["pad"] u 再裁掉：缩小后的边缘像素和整卡逐像素一致。"""
    from PIL import Image, ImageChops
    spec = PILOT[tid]["sig"](cv, tid, tok, lose)
    if not spec:
        return
    k, pad = cv.k, SIG["pad"]
    x0, y0, x1, y1 = spec["box"]
    x0, y0, x1, y1 = math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1)     # 整 u：缩小比例处处是整数
    big = (max(0, x0 - pad), max(0, y0 - pad), min(math.floor(cv.w), x1 + pad), min(math.floor(cv.h), y1 + pad))
    bpx = tuple(round(v * k) for v in big)
    under = cv.img.crop(bpx)                              # 还没画标志性瞬间的这一块
    if spec["ref"] == "band":                             # 页眉：织布纹之前记下的字形遮罩（整条页眉）
        keep = (cv.head_keep, (0, 0))
    else:                                                 # 数据区：这一块里和底布不同的像素外扩 1u
        keep = (_keep(cv, bpx), bpx[:2])
    spec["final"](cv.img, (0, 0), keep)
    _redraw(cv)
    fin = cv.img.crop(bpx)

    ukw, ukh = bpx[2] - bpx[0], bpx[3] - bpx[1]
    refs: dict = {}

    def ref(which: str, scale: int):                      # 底 / 末帧这一整块：k 画布的 RGB + 导出尺寸的 RGB（各缩一次）
        key = (which, scale)
        if key not in refs:
            rgb = (under if which == "under" else fin).convert("RGB")
            refs[key] = (rgb, rgb.resize((round((big[2] - big[0]) * scale), round((big[3] - big[1]) * scale)), Image.LANCZOS))
        return refs[key]

    def frame_at(p: float, scale: int):
        """进度 p 的一帧。只缩小和「底」或「末帧」不同的那一小块（四周多带 pad u、按 u 对齐，缩出来和整块缩再裁逐像素相同），
        贴回事先缩好的底 / 末帧上——整块逐帧 LANCZOS 是这一段最贵的一步。"""
        im = under.copy()
        spec["anim"](im, fin, (big[0], big[1]), p, keep)
        rgb = im.convert("RGB")
        best = None
        for which in (("under", "fin") if p < .5 else ("fin", "under")):
            rk, ro = ref(which, scale)
            bb = ImageChops.difference(rgb, rk).getbbox()
            if bb is None:
                best = (0, None, ro)
                break
            a = max(0, bb[0] // k - pad) * k, max(0, bb[1] // k - pad) * k, min(ukw, (-(-bb[2] // k) + pad) * k), min(ukh, (-(-bb[3] // k) + pad) * k)
            area = (a[2] - a[0]) * (a[3] - a[1])
            if best is None or area < best[0]:
                best = (area, a, ro)
            if area * 3 <= ukw * ukh:                     # 够小了，不用再和另一张比
                break
        _area, a, ro = best
        out = ro.copy()
        if a is not None:
            f = scale / k
            part = rgb.crop(a).resize((round((a[2] - a[0]) * f), round((a[3] - a[1]) * f)), Image.LANCZOS)
            out.paste(part, (round(a[0] * f), round(a[1] * f)))
        cx, cy = round((x0 - big[0]) * scale), round((y0 - big[1]) * scale)
        return out.crop((cx, cy, cx + round((x1 - x0) * scale), cy + round((y1 - y0) * scale)))
    cv.sig = {"box": (x0, y0, x1, y1), "frame": frame_at, "ms": SIG["ms"], "tiers": SIG["tiers"], "tid": tid, "mate": spec.get("mate")}
