"""五杀之王（hf_fleece，宗师 · 财运族）——锻铁王座的宗师画布（R5f，George 12-22 定）。

整张卡是一块黑的锻铁：外框四条锻铁边、四个铆钉角片、左右框内沿一道烧红的受光面、卡底一道血铁炉口槽和一排圆头栏杆；
刊头是一块烧红的背光板（下沿 −4° 斜切，右段压着称号名「五杀之王 / PENTA KING」），背光板在王座后面往下补成炉口光；
王座是一整块黑剪影（骨白描边），最下一级台面往右伸到中缝；中缝是从背光板下沿落下来、一级一级收窄的一束血铁光，落在下框上
摊开。主角行是唯一受光的台面（上沿骨白、下沿血铁立面），其余各行之间三级往暗处退的台阶面；右栏雷达挂在一块铁板上。

画法（规格 SPEC-R5f.md，原型 full5f/pk5f.py）：
- 刊头加高：页眉版式参数 grow = 44u（24u 刊头 + 20u 加高）、撤回到 24u（= R5d，王座回到 R5d 的大小）；字标右移 6u、
  下移 12u，信息条下移 29u（charts.HEAD_LAYOUT）。主角行各块相对默认版式下移 3–6u，名字放得下就排 21u，行高 + 10u。
- 卡底整张在出图前（Title.canvas）按原型的顺序算好：先按「不加高」的坐标画（主角行、各行、雷达铁板、卡底都往上挪
  20u），在主角行上沿骨白之上切开、把切口上一行像素竖着延伸 20u，再按新地面画王座——和原型逐步相同。
- 字底下的两块面（主角行台面、雷达铁板）在写字之前画（Title.under / charts 的雷达垫底钩子），之后的半透明线 / 面按
  它们预混；整张卡底只铺在「还是写字之前的样子」的像素上（core.ground_ref），字标连软光重新压在卡底上。
- 卡上所有胶囊压成锻铁的单色（原型 reink：按亮度映射到 铁板 → 冷灰 → 骨白，不透明度不动）。
只用 Pillow（CI 不装 numpy）。坐标单位 u，画布 cv.k 像素 / u（= 6）。
"""
from __future__ import annotations

import functools
import logging
import math
import os
from typing import TYPE_CHECKING

from .. import charts
from . import core

log = logging.getLogger(__name__)
if TYPE_CHECKING:
    from PIL import Image

TID = "hf_fleece"
_rgb = charts._rgb


def _c(s: str) -> tuple:
    return tuple(_rgb(s)[:3])


# ---------------------------------------------------------------- 颜色（SPEC §1.0）
BLACK = (0, 0, 0)
HOT = _c("#8C1219")          # 烧红
IRON = _c("#5E0E12")         # 血铁
BLOOD = _c("#3A090D")
BONE = _c("#ECE8E0")         # 骨白
IRON_F = _c("#463B3B")       # 锻铁面
IRON_HI = _c("#6E625E")      # 锻铁受光
IRON_LO = _c("#1C1516")
LOSE_BAN = _c("#2A2324")
LOSE_IRON = (64, 58, 59)
DIMRIM = (78, 70, 72)
PANEL = _c("#2A2022")
STEP_LIT = _c("#2E2426")
PLATE = _c("#1A1214")
TREAD = _c("#3A3031")
SLOT = _c("#5E0E12")
SLOT_LOSE = _c("#1E1A1B")
TOP_C, SIDE_C, FRONT_C = IRON_HI, IRON_F, BLACK
DARK = {"hero": _c("#161112"), "riser": _c("#211B1C"), "tread": _c("#1C1819"), "panel": _c("#1A1516"),
        "seam": _c("#262021"), "lip": _c("#2A2526"), "ban_dark": _c("#1E1819"), "title": _c("#9A9294")}
REINK = (PLATE, (150, 140, 138), _c("#F5F7FF"))     # 胶囊压色：铁板 → 冷灰 → 骨白
# 原型抠字时雷达那一块换的色值（圈线从偏蓝的灰换成暖灰），PM 12-22：用 charts.use_tint 照搬
SEG_TINT = {"faint": "#5E5658"}                # 原型整卡把 faint 换成暖灰：网格 / 圈线 / 事件竖线（charts.seg_tint 的雷达和曲线两段）

# ---------------------------------------------------------------- 版式（SPEC §0、§2）
W_U = 550
MH = 24                       # 刊头（R5d）
HG = 10                       # 主角行加高
GROW = 20.0                   # R5f 在 R5d 之上再加高的一段
CUT_UP = 0.5                  # 切口在主角行上沿骨白之上 0.5u
MOVE_META = 5
ROAST_XR = 148.0                             # 全队一句话最远到这里（王座剪影左缘 155.2 再让出描边和 6u）；放不下这张卡就不画这一句
HEAD = {"grow": MH + GROW, "grow_back": float(MH), "mark_dx": 6.0, "mark_dy": MH / 2, "roast_xr": ROAST_XR}
# 主角行各块相对默认版式下移多少（u；字标 / 刊头之外）：名次、称号栏、评分 +3，英雄行、短评、评分条 / 维度条 +6；
# 名字放得下 21u 时中线 +2.5（重排），放不下原字号整块 +3
HERO = {"d_name": 2.5, "d_name_sm": 3.0, "d_title": 3.0, "d_score": 3.0, "d_champ": 6.0, "d_cm": 6.0, "d_low": 6.0}
FRW = {"l": 8.0, "r": 6.0, "t": 5.0, "b": 6.0}
SEAMX = 312.5
HERO_R = 309.0
PX0, PX1 = 316.0, 541.0
RISER_X0 = 47.0
TITLE_DX_EN = -3.0
S4 = math.tan(math.radians(4.0))
LIP_W = 7 / 3
SLOT_H = 4.0
TEXT_CLEAR = 6.5
SPIKE_H = (5.5, 3.0, 8.5, 4.0, 10.0, 2.6, 6.5, 3.6, 9.0, 2.2, 7.0, 4.6)
SPIKE_GAP = (1.2, 4.0, 1.0, 2.6, 6.0, 1.4, 3.2, 1.0, 5.0, 2.0, 1.6, 7.0)
SPIKE_SKIP_SEAM = 20.0
BAR_W, KNOB_R = 1.8, 1.7
CORNER_W = 8.0
TH_X0, TH_X1 = 128.0, 309.0
TH_FLOOR, TH_TOP = 71.4, 0.8
RUN_H = 3.5
LIP_P5_CLEAR = 20.5
POST_TIP = 100.0
SX = (TH_FLOOR - TH_TOP) / POST_TIP          # R5d 的横向比例（加高后王座宽度不变）
ARCH_DIM = .35
SS = 4                                       # 多边形 / 圆的超采样（画布 6 px/u × 4）
FONT_EN = "report-penta.ttf"                 # Grenze Gotisch Black 的子集（只有 PENTA KING 这几个字形；OFL，见 seamstress/ui/assets/licenses/FONTS-NOTICE.txt）


def title_name(lang: str) -> str:
    """刊头上的称号名：名人堂目录里的名字（英文全大写；report-penta.ttf 只收这几个字母，见 tools/subset_font.PENTA_WORD）。"""
    from .. import fame_catalog
    name = fame_catalog.BY_ID[TID]["zh" if lang == "zh" else "en"]
    return name if lang == "zh" else name.upper()


def ban_yb(x: float) -> float:
    """刊头背光板下沿（−4° 斜切）。"""
    return 48.0 - S4 * (x - 319)


def ban_yt(x: float) -> float:
    return ban_yb(x) - 34.0


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def snap(v: float) -> float:
    """对齐到导出像素（1/3 u）。"""
    return round(v * 3) / 3


# ---------------------------------------------------------------- 栅格（原型 gm_base / pk 的画法，Pillow 改写）
class Forge:
    """一张 RGB 卡底（img，k 像素 / u，宽 550u、高 h u）上的几种画法：硬边矩形（对齐 1/3 u，不抗锯齿）、抗锯齿多边形、
    遮罩上色。y0 = 这张图的上沿在卡上的 y（u；画局部时用）。"""

    def __init__(self, img, k: float, h: float, y0: float = 0.0):
        self.img, self.k, self.h, self.y0 = img, k, h, y0

    # 硬边矩形：四条边各自对齐 1/3 u 再取整到像素（原型 rect）
    def rect(self, x0, y0, x1, y1, col, alpha: float = 1.0) -> tuple:
        k = self.k
        ys, ye = round(snap(y0) * k) - round(self.y0 * k), round(snap(y1) * k) - round(self.y0 * k)
        xs, xe = round(snap(x0) * k), round(snap(x1) * k)
        W, H = self.img.size
        box = (max(0, xs), max(0, ys), min(W, xe), min(H, ye))
        if box[2] > box[0] and box[3] > box[1]:
            if alpha >= 1:
                self.img.paste(tuple(col), box)
            else:
                from PIL import Image
                self.img.paste(tuple(col), box, Image.new("L", (box[2] - box[0], box[3] - box[1]), round(255 * alpha)))
        return box

    def box_of(self, pts, pad: int = 1) -> tuple | None:
        """原型 poly 的外接框：整数 u，四周各放 1u，裁在卡内。"""
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bx = (math.floor(min(xs)) - pad, math.floor(min(ys)) - pad, math.ceil(max(xs)) + pad, math.ceil(max(ys)) + pad)
        bx = (max(bx[0], 0), max(bx[1], self.y0), min(bx[2], W_U), min(bx[3], self.y0 + self.h))
        return bx if bx[2] > bx[0] and bx[3] > bx[1] else None

    def mask(self, polys, box) -> "Image":
        """box（u）里几个多边形的并（L，k 像素 / u；超采样 SS 倍后整格平均）。"""
        from PIL import Image, ImageDraw
        k, s = self.k, self.k * SS
        w, h = round((box[2] - box[0]) * k), round((box[3] - box[1]) * k)
        m = Image.new("L", (w * SS, h * SS), 0)
        d = ImageDraw.Draw(m)
        for pts in polys:
            if len(pts) >= 3:
                d.polygon([((x - box[0]) * s, (y - box[1]) * s) for x, y in pts], fill=255)
        return m.reduce(SS)

    def paint(self, m, box, col, alpha: float = 1.0) -> None:
        """遮罩 m（左上角在卡上的 (box[0], box[1]) u）按 alpha 上色。伸出图外的部分裁掉。"""
        ox, oy = round(box[0] * self.k), round((box[1] - self.y0) * self.k)
        if alpha < 1:
            m = m.point(core.alpha_lut(alpha))
        if ox < 0 or oy < 0:
            m = m.crop((max(0, -ox), max(0, -oy), m.width, m.height))
            ox, oy = max(0, ox), max(0, oy)
        self.img.paste(tuple(col), (ox, oy), m)

    def poly(self, pts, col, alpha: float = 1.0) -> None:
        box = self.box_of(pts)
        if box is not None:
            self.paint(self.mask([pts], box), box, col, alpha)

    def line_mask(self, pts, w: float, box) -> "Image":
        """box 里一条折线（宽 w u，两端圆头；原型 cv2.polylines 的粗线）。box 可以是小数 u（原型的铆钉 / 线框就是）。"""
        from PIL import Image, ImageDraw
        k, s = self.k, self.k * SS
        bw, bh = math.ceil((box[2] - box[0]) * k), math.ceil((box[3] - box[1]) * k)
        m = Image.new("L", (bw * SS, bh * SS), 0)
        d = ImageDraw.Draw(m)
        q = [((x - box[0]) * s, (y - box[1]) * s) for x, y in pts]
        wd = max(1, round(w * s))
        d.line(q, fill=255, width=wd, joint="curve")
        r = wd / 2
        for x, y in (q[0], q[-1]):
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        return m.reduce(SS)

    def dot_mask(self, c, r: float, box) -> "Image":
        from PIL import Image, ImageDraw
        k, s = self.k, self.k * SS
        bw, bh = math.ceil((box[2] - box[0]) * k), math.ceil((box[3] - box[1]) * k)
        m = Image.new("L", (bw * SS, bh * SS), 0)
        x, y = (c[0] - box[0]) * s, (c[1] - box[1]) * s
        ImageDraw.Draw(m).ellipse([x - r * s, y - r * s, x + r * s, y + r * s], fill=255)
        return m.reduce(SS)

    def rivet(self, c, r: float, col, alpha: float) -> None:
        box = (c[0] - 4, c[1] - 4, c[0] + 4, c[1] + 4)
        self.paint(self.dot_mask(c, r, box), box, col, alpha)


@functools.lru_cache(maxsize=4)
def _kernel(r: int) -> tuple:
    """cv2 MORPH_ELLIPSE (2r+1)² 每一行的半宽（dy → dx）。"""
    return tuple((dy, int(round(r * math.sqrt(max(0.0, (r * r - dy * dy) / (r * r)))))) for dy in range(-r, r + 1))


def dilate(m, r: int):
    """L 遮罩按 cv2 的椭圆核（半径 r 像素）膨胀。先按每行的半宽横向取最大，再竖向错开取最大。"""
    from PIL import Image, ImageChops
    pad = Image.new("L", (m.width + 2 * r, m.height + 2 * r), 0)
    pad.paste(m, (r, r))
    rows = {}
    cur = pad
    for d in range(0, r + 1):
        if d:
            cur = ImageChops.lighter(cur, ImageChops.lighter(ImageChops.offset(pad, d, 0), ImageChops.offset(pad, -d, 0)))
        rows[d] = cur
    out = Image.new("L", pad.size, 0)
    for dy, dx in _kernel(r):
        out = ImageChops.lighter(out, ImageChops.offset(rows[dx], 0, dy))
    return out.crop((r, r, r + m.width, r + m.height))


def fill_holes(m):
    """遮罩里被形状围住的空洞（4 连通、从左上角灌不进去的地方）填满（原型 _fill_holes：只描外轮廓）。"""
    from PIL import Image, ImageChops, ImageDraw
    b = Image.new("L", (m.width + 2, m.height + 2), 0)
    b.paste(m.point(lambda v: 255 if v >= 128 else 0), (1, 1))
    ImageDraw.floodfill(b, (0, 0), 128)
    holes = b.crop((1, 1, b.width - 1, b.height - 1)).point(lambda v: 255 if v == 0 else 0)
    return ImageChops.lighter(m, holes)


# ---------------------------------------------------------------- 称号名（原型 glyphs / fit_glyphs / place）
def _font(lang: str):
    path = os.path.join(charts.font_dir(), "report-name.ttf" if lang == "zh" else FONT_EN)
    return path


def glyphs(s: str, u: float, path: str, k: float, ls: float = 0.0, bold: float = 0.0):
    from PIL import Image, ImageChops, ImageDraw, ImageFont
    f = ImageFont.truetype(path, round(u * k))
    pad = round(4 * k)
    ws = [f.getlength(ch) for ch in s]
    tw = sum(ws) + ls * k * (len(s) - 1)
    im = Image.new("L", (int(tw) + 2 * pad, int(u * k * 1.6) + 2 * pad), 0)
    d = ImageDraw.Draw(im)
    xx = pad
    for ch, w_ in zip(s, ws):
        d.text((xx, pad), ch, font=f, fill=255)
        xx += w_ + ls * k
    if bold:
        r = round(bold * k)
        src, out = im, im
        for dy, dx in _kernel(r):
            for x in range(-dx, dx + 1):
                out = ImageChops.lighter(out, ImageChops.offset(src, x, dy))
        im = out
    box = im.point(lambda v: 255 if v > 76 else 0).getbbox()            # 原型：M > .3 的行 / 列
    return im.crop(box) if box else im


def fit_glyphs(s, u, path, k, ls, bold, max_w):
    m = glyphs(s, u, path, k, ls, bold)
    if max_w and m.width / k > max_w:
        f = max_w / (m.width / k)
        m = glyphs(s, u * f, path, k, ls * f, bold * f)
    return m


def place(F: Forge, m, cx: float, cy: float, col, angle: float) -> tuple:
    from PIL import Image
    if angle:
        m = m.rotate(angle, resample=Image.BICUBIC, expand=True)
    k = F.k
    x0, y0 = round(cx * k - m.width / 2), round(cy * k - m.height / 2)
    F.paint(m, (x0 / k, y0 / k + 0.0), col)
    return x0 / k, y0 / k, (x0 + m.width) / k, (y0 + m.height) / k


# ---------------------------------------------------------------- 王座（r5d 的模型，SPEC §1.8）
STEP1, STEP2 = (84, 0, 6), (72, 6, 11.5)
LEG = (50, 64, 11.5, 18)
SEAT = (64, 18, 31)
SEAT_TOP = 37.0
ARM_IN, ARM_OUT, ARM_TOP = 34, 66, 50
POST_IN, POST_OUT, POST_TOP = 22, 34, 78
BACK_SPRING, BACK_APEX, FINIAL = 50, 94, 99


def _arch(xs, y0, apex, n=10):
    hgt = apex - y0
    r = (hgt * hgt + xs * xs) / (2 * xs)
    cx = xs - r
    a1 = math.asin(hgt / r)
    return [(cx + r * math.cos(a1 * i / n), y0 + r * math.sin(a1 * i / n)) for i in range(n + 1)]


def _mirror(pts):
    return [(-x, y) for x, y in pts]


@functools.lru_cache(maxsize=1)
def throne_model() -> dict:
    """王座（模型单位，x 对称、y 从地面往上 0–100）：sil = 整块黑剪影的各件，top / side / seat = 受光面 / 暗面 / 座面，lip = 座沿。"""
    sil, top, side = [], [], []
    for hw, y0, y1 in (STEP1, STEP2):
        sil.append([(-hw, y0), (hw, y0), (hw, y1), (-hw, y1)])
        top.append([(-hw + 1.5, y1 - 1.7), (hw - 1.5, y1 - 1.7), (hw - 1.5, y1), (-hw + 1.5, y1)])
    xi, xo, ly0, ly1 = LEG
    for s in (-1, 1):
        sil.append([(s * xi, ly0), (s * (xo + 4), ly0), (s * xo, ly1), (s * xi, ly1)])
        side.append([(s * xi, ly0), (s * (xi + 3.5), ly0), (s * (xi + 3.5), ly1), (s * xi, ly1)])
    hw, sy0, sy1 = SEAT
    sil.append([(-hw, sy0), (hw, sy0), (hw, sy1), (-hw, sy1)])
    arm_r = [(ARM_IN, sy1), (ARM_OUT, sy1), (ARM_OUT, ARM_TOP - 6), (ARM_OUT + 15, ARM_TOP - 10),
             (ARM_OUT + 5, ARM_TOP), (ARM_IN - 3, ARM_TOP), (ARM_IN - 3, ARM_TOP - 4), (ARM_IN, ARM_TOP - 4)]
    sil += [arm_r, _mirror(arm_r)]
    for s_ in (-1, 1):
        side.append([(s_ * ARM_IN, sy0), (s_ * (ARM_IN + 3), sy0), (s_ * (ARM_IN + 3), ARM_TOP - 1.9), (s_ * ARM_IN, ARM_TOP - 1.9)])
    top += [[(ARM_IN - 1.5, ARM_TOP - 1.9), (ARM_OUT + 3.6, ARM_TOP - 1.9), (ARM_OUT + 5, ARM_TOP), (ARM_IN - 1.5, ARM_TOP)]]
    top += [_mirror(top[-1])]
    post_r = [(POST_IN, sy1), (POST_OUT, sy1), (POST_OUT, POST_TOP), ((POST_IN + POST_OUT) / 2, POST_TIP), (POST_IN, POST_TOP)]
    sil += [post_r, _mirror(post_r)]
    pm = (POST_IN + POST_OUT) / 2
    for s in (-1, 1):
        side.append([(s * pm, POST_TIP), (s * POST_OUT, POST_TOP), (s * pm, POST_TOP)] if s > 0 else
                    [(s * pm, POST_TIP), (s * pm, POST_TOP), (s * POST_IN, POST_TOP)])
        xa = s * POST_IN
        side.append([(xa, SEAT_TOP), (xa + s * 2.6, SEAT_TOP), (xa + s * 2.6, POST_TOP), (xa, POST_TOP)])
    ar = _arch(POST_IN, BACK_SPRING, BACK_APEX)
    sil.append([(-POST_IN, sy1), (POST_IN, sy1)] + ar + _mirror(ar[::-1])[1:])
    sil.append([(-1.9, BACK_APEX - 3), (1.9, BACK_APEX - 3), (0, FINIAL)])
    side.append([(0, FINIAL), (1.9, BACK_APEX - 3), (0, BACK_APEX - 3)])
    side.append([(-1.3, SEAT_TOP + 3), (1.3, SEAT_TOP + 3), (1.3, BACK_SPRING + 14), (-1.3, BACK_SPRING + 14)])
    seat = [(-ARM_IN, sy1), (ARM_IN, sy1), (ARM_IN, SEAT_TOP), (-ARM_IN, SEAT_TOP)]
    lip = [(-ARM_IN, sy1 - .2), (ARM_IN, sy1 - .2), (ARM_IN, sy1 + 2.2), (-ARM_IN, sy1 + 2.2)]
    return {"sil": sil, "top": top, "side": side, "seat": seat, "lip": lip}


def throne(floor: float, top: float, sx: float | None = None) -> dict:
    """王座落到卡上：地面 floor、尖顶 top（u）；sx = 横向比例（None = 和竖向一样：R5d；R5f 加高后横向保持 R5d 的 SX）。
    scale = 竖向比例（负场拱顶暗线用它算横向范围——原型这样写，已知笔误，改了要重新给 George 看）。"""
    cx = (TH_X0 + TH_X1) / 2 - 4.0
    sy = (floor - top) / POST_TIP
    sx = sy if sx is None else sx
    m = throne_model()

    def T(p):
        return cx + p[0] * sx, floor - p[1] * sy
    x0 = cx + STEP1[0] * sx - 1
    run = [(x0, floor - RUN_H), (SEAMX + 2.5, floor - RUN_H), (SEAMX + 2.5, floor), (x0, floor)]
    faces = [([T(p) for p in q], "front") for q in m["sil"]] + [(run, "front")]
    faces += [([T(p) for p in m["seat"]], "seat")]
    faces += [([T(p) for p in q], "side") for q in m["side"]] + [([T(p) for p in q], "top") for q in m["top"]]
    pts = [p for f, kind in faces if f is not run for p in f]
    return {"faces": faces, "lip": [T(p) for p in m["lip"]], "run": run, "scale": sy, "cx": cx, "floor": floor,
            "box": (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))}


@functools.lru_cache(maxsize=8)
def _throne_rim(sil: tuple, box: tuple, k: float, r_px: int):
    """王座外轮廓那一圈（剪影并集 → 填洞 → 外扩 r_px 再减掉剪影）。只取决于几何和 k：一局里同一种版式（R5f / R5d × 胜负）
    算一次就够。填洞是逐像素的 floodfill，一次约 1.3 秒，这里缓存住（审查 I3）。返回的图只读，调用方不能改。"""
    from PIL import ImageChops
    F = Forge(None, k, 0.0)
    M = None
    for q in sil:                                         # 原型 union_mask：每件各自栅格化再取最大
        mq = F.mask([q], box)
        M = mq if M is None else ImageChops.lighter(M, mq)
    Mf = fill_holes(M)
    return ImageChops.subtract(dilate(Mf, r_px), Mf)


def draw_throne(F: Forge, TH: dict, lit: bool = True, flash: bool = False, lose: bool = False) -> None:
    """原型 draw_r5d：外轮廓一圈骨白（腿间的缝不描），剪影一件件压黑，受光面 / 暗面 / 座面，座沿一道骨白。"""
    from PIL import ImageChops
    sil = [p for p, kind in TH["faces"] if kind == "front"]
    r_px = max(1, round((1.0 if lose else 1.2) * F.k))
    pad = r_px / F.k + 2
    x0, y0, x1, y1 = (min(p[0] for q in sil for p in q), min(p[1] for q in sil for p in q),
                      max(p[0] for q in sil for p in q), max(p[1] for q in sil for p in q))
    box = (max(0, math.floor(x0 - pad)), max(F.y0, math.floor(y0 - pad)), min(W_U, math.ceil(x1 + pad)),
           min(F.y0 + F.h, math.ceil(y1 + pad)))
    rim = _throne_rim(tuple(tuple(q) for q in sil), box, F.k, r_px)
    if lose:
        sc, cx, fl = TH["scale"], TH["cx"], TH["floor"]
        ax0, ax1 = cx - POST_IN * sc + .2, cx + POST_IN * sc - .2
        k = F.k
        r0 = max(0, int((fl - BACK_SPRING * sc) * k)) - round(box[1] * k)
        c0, c1 = int(ax0 * k) - round(box[0] * k), int(ax1 * k) + 1 - round(box[0] * k)
        from PIL import Image
        cut = Image.new("L", rim.size, 0)
        if r0 > 0 and c1 > c0:
            cut.paste(255, (max(0, c0), 0, min(rim.width, c1), min(rim.height, r0)))
        arch = ImageChops.multiply(rim, cut)
        rest = ImageChops.subtract(rim, arch)
        F.paint(rest, box, BONE, .8)
        F.paint(arch, box, BONE, ARCH_DIM)
    else:
        F.paint(rim, box, BONE, 1.0 if lit else .7)
    for q in sil:
        F.poly(q, FRONT_C)
    for q, kind in TH["faces"]:
        if kind in ("seat", "top"):
            F.poly(q, BONE if flash else TOP_C)
        elif kind == "side":
            F.poly(q, SIDE_C)
    F.poly(TH["lip"], IRON if flash else BONE, .9 if lose else 1.0)


# ---------------------------------------------------------------- 卡底的各块（SPEC §1.1–§1.3）
def hero_plate(F: Forge, yh: float, bottom: float, win: bool, twice: bool = True) -> None:
    """主角行台面：一块受光的面 + 上沿骨白 + 下沿 4u 血铁立面（原型 ground_K4 画一遍上沿骨白、ground_K7 再压一遍）。"""
    F.rect(41, yh - .9, HERO_R, bottom + 1.2, STEP_LIT if win else DARK["hero"])
    for _ in range(2 if twice else 1):
        F.rect(FRW["l"] + 4, yh - 2.6, HERO_R, yh - .9, BONE if win else DIMRIM, .95 if win else .5)
    yb = bottom + 1.2
    F.rect(RISER_X0, yb, HERO_R, yb + 4.0, IRON if win else DARK["riser"])


def hero_plate_box(yh: float, bottom: float) -> tuple:
    return FRW["l"] + 4, yh - 2.6, HERO_R, bottom + 5.2


def panel_pts(y0: float, y1: float) -> list:
    """雷达铁板（左上斜切 6u）：y0 / y1 = 雷达那一团字的墨迹上 / 下沿外扩 3.5u，对齐 1/3 u。"""
    y0, y1 = snap(y0 - 3.5), snap(y1 + 3.5)
    x0, x1 = PX0 + 3, PX1
    return [(x0 + 6, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0 + 6)]


CORNER_L = (34, 44, 30, 34)                  # 四角（左上、右上、左下、右下）三角角片的直角边长


def corner_tri(i: int, h: float, pad: float = 0.0) -> list:
    """第 i 个角的三角角片（外扩 pad u）。"""
    L = CORNER_L[i] + pad
    cx, sx = (0, 1) if i in (0, 2) else (W_U, -1)
    cy, sy = (0, 1) if i < 2 else (h, -1)
    return [(cx - sx * pad, cy - sy * pad), (cx + sx * L, cy - sy * pad), (cx - sx * pad, cy + sy * L)]


def corners5(F: Forge, h: float, win: bool, bottom: bool = True, skip=()) -> None:
    cs = [((0, 0), (34, 0), (0, 34), 1, 1), ((W_U, 0), (W_U - 44, 0), (W_U, 44), -1, 1)]
    if bottom:
        cs += [((0, h), (30, h), (0, h - 30), 1, -1), ((W_U, h), (W_U - 34, h), (W_U, h - 34), -1, -1)]
    for i, ((cx, cy), p1, p2, sx, sy) in enumerate(cs):
        if i in skip:                                      # 这个角上有字（短卡右栏最后一行）：角片不画，不和字撞（审查 I4）
            continue
        F.poly([(cx, cy), p1, p2], IRON_F)
        L = abs(p1[0] - cx)
        F.rivet((cx + sx * .27 * L, cy + sy * .27 * L), 2.1, IRON_HI if win else LOSE_IRON, 1.0)


def corners_forged(F: Forge, h: float, win: bool, skip=()) -> None:
    bev = IRON if win else DARK["lip"]
    w, b = CORNER_W, 1.8
    for i, ((cx, cy), L, sx, sy) in enumerate((((0, 0), 34, 1, 1), ((W_U, 0), 44, -1, 1), ((0, h), 30, 1, -1),
                                               ((W_U, h), 34, -1, -1))):
        if i in skip:
            continue
        def X(d, cx=cx, sx=sx):
            return cx + sx * d

        def Y(d, cy=cy, sy=sy):
            return cy + sy * d
        F.poly([(X(0), Y(0)), (X(L), Y(0)), (X(L - w), Y(w)), (X(w), Y(w)), (X(w), Y(L - w)), (X(0), Y(L))], IRON_F)
        F.poly([(X(L - w), Y(w)), (X(w), Y(w)), (X(w), Y(L - w)), (X(w - b), Y(L - w + b)), (X(w - b), Y(w - b)),
                (X(L - w + b), Y(w - b))], bev)
        F.poly([(X(0), Y(0)), (X(2.4), Y(0)), (X(0), Y(2.4))], IRON_HI)
        for dx, dy in ((w * .5, w * .5), (L - w * .9, w * .45), (w * .45, L - w * .9)):
            F.rivet((X(dx), Y(dy)), 1.7, BONE if win else DIMRIM, .85)


def rail_polys(floor: float, clear, x_from: float, x_to: float) -> list:
    """卡底的锻铁栏杆（原型 pk5c.rail_polys）：clear(x0, x1) → 这一段上面离字最近的那一行在地面以上多高（u；没有字 = 很大）。"""
    out, x, i = [], x_from, 0
    while True:
        hh = SPIKE_H[i % len(SPIKE_H)] * .8
        gap = SPIKE_GAP[i % len(SPIKE_GAP)] + 3.0
        i += 1
        xa, xb = x - KNOB_R, x + KNOB_R
        if xb > x_to:
            break
        if abs(x - SEAMX) < SPIKE_SKIP_SEAM:
            x += gap + 2 * KNOB_R
            continue
        hh = min(hh, clear(xa, xb) - .2)
        if hh < 2 * KNOB_R + 1.2:
            x += gap + 2 * KNOB_R
            continue
        ky = floor - hh + KNOB_R
        knob = [(x + KNOB_R * math.cos(2 * math.pi * j / 14), ky + KNOB_R * math.sin(2 * math.pi * j / 14)) for j in range(14)]
        bar = [(x - BAR_W / 2, ky), (x + BAR_W / 2, ky), (x + BAR_W / 2, floor + .4), (x - BAR_W / 2, floor + .4)]
        foot = [(x - 2.4, floor - 1.6), (x + 2.4, floor - 1.6), (x + 2.4, floor + .4), (x - 2.4, floor + .4)]
        lit = [(x - BAR_W / 2, ky), (x - BAR_W / 2 + .7, ky), (x - BAR_W / 2 + .7, floor + .4), (x - BAR_W / 2, floor + .4)]
        out.append((bar, lit, hh, knob, foot))
        x += gap + 2 * KNOB_R
    return out


def rails(F: Forge, floor: float, clear, win: bool) -> list:
    """栏杆：剪影压黑 → 受光那一窄条 → 其余锻铁面（原型 ground_K5 的 R4b）。返回 (每根的高度, 每根杆的中心 x)。"""
    from PIL import ImageChops
    res = []
    rs = rail_polys(floor, clear, FRW["l"] + 24.0, W_U - FRW["r"] - 26.0)
    for bar, lit, hh, knob, foot in rs:
        res += [(bar, lit), (knob, [knob[j] for j in (6, 7, 8, 9, 10)]), (foot, foot[:1] * 3)]
    if not res:
        return [], []
    xs = [p[0] for r_ in res for p in r_[0]]
    y = floor - 3.2
    for xa, xb in ((min(xs), SEAMX - SPIKE_SKIP_SEAM), (SEAMX + SPIKE_SKIP_SEAM, max(xs))):
        if xb > xa:
            bar = [(xa, y), (xb, y), (xb, y + 1.2), (xa, y + 1.2)]
            res.append((bar, bar))
    box = (max(0, math.floor(min(xs)) - 2), math.floor(floor - 12), min(W_U, math.ceil(max(xs)) + 2), math.ceil(floor + 2))
    M = Lm = None
    for poly_, lit_ in res:
        a, b = F.mask([poly_], box), F.mask([lit_], box)
        M = a if M is None else ImageChops.lighter(M, a)
        Lm = b if Lm is None else ImageChops.lighter(Lm, b)
    F.paint(M, box, BLACK)
    F.paint(Lm, box, IRON_HI if win else LOSE_IRON)
    F.paint(ImageChops.subtract(M, Lm), box, IRON_F if win else DARK["lip"])
    return [round(r_[2], 2) for r_ in rs], [round((r_[0][0][0] + r_[0][1][0]) / 2, 3) for r_ in rs]


def backdrop_pts(bx0: float) -> list:
    return [(bx0, ban_yb(bx0) - 10.4), (SEAMX - 2.5, ban_yb(SEAMX - 2.5) - 10.4), (SEAMX - 2.5, TH_FLOOR), (bx0, TH_FLOOR)]


# ---------------------------------------------------------------- 整张卡底
def build_ground(geo: dict, k: float, banner: str = "lit", lift: float = 0.0):
    """→ (卡底 RGB，k 像素 / u，宽 550u、高 geo["h"]；信息 dict)。geo 全是卡上的最终坐标（加高之后）：
    h、grow（实际刊头加高：44 = R5f / 24 = R5d）、win、lang、hero (y, bottom)、rows [行顶 y]、panel（雷达铁板的
    多边形或 None）、mark_ink / meta_ink（u 的墨迹框或 None）、clear(x0, x1, floor)（栏杆上方离字的高度）、p5（离左右
    内沿 ≤ 20.5u 的 p5 身份色像素 [(x, y) u]）。R5f 先按不加高的坐标画（切口以下往上挪 20u），切开延伸，再画王座。"""
    from PIL import Image
    win = geo["win"]
    band = GROW if geo["grow"] > MH else 0.0
    h = geo["h"] - band
    up = (lambda y: y - band)                             # 切口以下：最终坐标 → 不加高的坐标
    G = Image.new("RGB", (round(W_U * k), round(h * k)), BLACK)
    F = Forge(G, k, h)
    yh, bottom = up(geo["hero"][0]), up(geo["hero"][1])
    floor = h - FRW["b"]
    info = {}
    face = BONE if banner == "flash" else ((LOSE_BAN if not win else DARK["ban_dark"]) if (banner == "dark" or not win) else HOT)
    # ---- K4：主角行台面、行间台阶、雷达铁板
    F.rect(41, yh - .9, HERO_R, bottom + 1.2, STEP_LIT if win else DARK["hero"])
    F.rect(FRW["l"] + 4, yh - 2.6, HERO_R, yh - .9, BONE if win else DIMRIM, .95 if win else .5)
    yb = bottom + 1.2
    F.rect(RISER_X0, yb, HERO_R, yb + 4.0, IRON if win else DARK["riser"])
    for i, ry in enumerate(geo["rows"][2:], 1):
        y1 = up(ry) - 1.8
        F.rect(41, y1 - 3.0, HERO_R - 14 * i, y1, TREAD if win else DARK["tread"])
    for pts in geo.get("panels") or ():
        F.poly([(x, up(y)) for x, y in pts], PANEL if win else DARK["panel"])
    # ---- 中缝：9 段一级级收窄（胜：血铁 + 骨白芯；负：暗铁）；刊头那一段烧红
    ys0 = ban_yb(SEAMX) - 1
    for i in range(9):
        ya, yb_ = lerp(ys0, floor, i / 9), lerp(ys0, floor, (i + 1) / 9)
        w = lerp(5.0, 2.0, i / 8) if win else lerp(2.4, 1.2, i / 8)
        F.rect(SEAMX - w / 2, ya, SEAMX + w / 2, yb_, IRON if win else DARK["seam"])
        if win:
            cw = lerp(5 / 3, 0, i / (9 * .62))
            if cw >= 1 / 3 - 1e-6:
                F.rect(SEAMX - .4 - cw / 2, ya, SEAMX - .4 + cw / 2, yb_, BONE)
    if win:
        F.rect(SEAMX - 2.5, ys0, SEAMX + 2.5, yh - 3.0, HOT)
        F.rect(SEAMX - .4 - 5 / 6, ys0, SEAMX - .4 + 5 / 6, yh - 3.0, BONE)
    me = geo.get("meta_ink")
    if me is not None and me[0] - 3 < SEAMX + 2.5:          # 英文对局信息伸到中缝边上：刊头这一段的右沿让开它 3u
        F.rect(snap(me[0] - 3.0), ban_yb(SEAMX) + .5, SEAMX + 3.0, me[3] + 3.0, BLACK)
    # ---- 锻铁框 + 四角三角 + 落点
    for r_ in ((0, 0, W_U, FRW["t"]), (0, 0, FRW["l"], h), (W_U - FRW["r"], 0, W_U, h), (0, h - FRW["b"], W_U, h)):
        F.rect(*r_, IRON_F)
    F.rect(0, 0, W_U, 1.6, IRON_HI)
    F.rect(0, h - 2.2, W_U, h, IRON_LO)
    corners5(F, h, win, skip=geo.get("corner_skip", ()))
    yb0, yb1 = floor + 1 / 3, h - 2.2
    if win:
        F.rect(SEAMX - 42, yb0, SEAMX + 42, yb1, BLOOD)
        F.rect(SEAMX - 17, yb0, SEAMX + 17, yb1, IRON)
    else:
        F.rect(SEAMX - 17, yb0, SEAMX + 17, yb1, DARK["lip"])
    # ---- 刊头背光板
    mi = geo.get("mark_ink")
    bx0 = max(118.0, (mi[2] + 3.0) if mi else 0)
    info["banner_x0"] = bx0
    bp = [(bx0 + 6, -1), (W_U, -1), (W_U, ban_yb(W_U)), (bx0, ban_yb(bx0))]
    F.poly(bp, face)
    if win and banner == "lit":
        F.poly([(bx0 + 1.2, ban_yb(bx0 + 1.2) - 10), (W_U, ban_yb(W_U) - 10), (W_U, ban_yb(W_U)), (bx0, ban_yb(bx0))], IRON)
    lb = (bx0 - 2, 0, bx0 + 9, 70)
    F.paint(F.line_mask([bp[0], bp[3]], 1.6, lb), lb, BONE if (win and banner != "dark") else DIMRIM, .9 if win else .6)
    F.rect(0, 0, W_U, FRW["t"], IRON_F)
    F.rect(0, 0, W_U, 1.6, IRON_HI)
    # ---- 称号名（−4°，套色错位 1u 的黑影）
    lang = geo["lang"]
    tc = 438.0 if lang == "zh" else 438.0 + TITLE_DX_EN
    tcol = IRON if banner == "flash" else (BONE if win else DARK["title"])
    cyb = (ban_yt(tc) + ban_yb(tc)) / 2
    if lang == "zh":
        m = fit_glyphs(title_name("zh"), 29 * .8, _font("zh"), k, 3.2 * .8, .55 * .8, 176)
        cy = cyb + 1.0
    else:
        m = fit_glyphs(title_name("en"), 31 * .86, _font("en"), k, 1.6 * .86, 0, 184)
        cy = cyb + .3
    ang = math.degrees(math.atan(S4))
    if banner != "flash":
        place(F, m, tc + 1.0, cy + 1.0, BLACK, ang)
    info["title_box"] = place(F, m, tc, cy, tcol, ang)
    corners5(F, h, win, bottom=False)                        # 上面两个三角角片压在背光板 / 称号名上
    # ---- K5：框内沿烧红受光面、炉口槽、栏杆、锻铁角片
    lip_col = HOT if win else DARK["lip"]
    lips = (F.rect(FRW["l"] - LIP_W, FRW["t"], FRW["l"], floor, lip_col),
            F.rect(W_U - FRW["r"], FRW["t"], W_U - FRW["r"] + LIP_W, floor, lip_col))
    F.rect(FRW["l"], snap(floor - SLOT_H), W_U - FRW["r"], floor, SLOT if win else SLOT_LOSE)
    clear = geo.get("clear")
    if clear is not None:
        info["rails"], info["rail_x"] = rails(F, floor, lambda a, b: clear(a, b, floor + band), win)
        info["rail_floor"] = floor + band                    # 卡上的最终坐标（切口以下整体下移了刊头带）
    corners_forged(F, h, win, skip=geo.get("corner_skip", ()))
    # ---- K7：p5 身份色离内沿 < 20.5u 的那一段内沿换回锻铁；炉口光、中缝左半、背光板左沿竖线、主角行上沿、骨白芯
    if win:
        info["lip_cut"] = _lip_cut(F, lips, [(x, up(y) if y >= TH_FLOOR - CUT_UP + band else y) for x, y in geo.get("p5") or ()])
    TH5 = throne(TH_FLOOR - lift, TH_TOP - lift)
    F.poly(backdrop_pts(bx0), face)
    ys0 = ban_yb(SEAMX) - 1
    xr = SEAMX + .5 if me is None else min(SEAMX + .5, snap(me[0] - 3.0))
    if win:
        F.rect(SEAMX - 2.5, ys0, xr, TH_FLOOR - RUN_H, face)
    vb = (bx0 - 2, 0, bx0 + 3, TH_FLOOR + 1)
    F.paint(F.line_mask([(bx0, ban_yb(bx0)), (bx0, TH_FLOOR)], 1.6, vb), vb, BONE if (win and banner != "dark") else DIMRIM,
            .9 if win else .6)
    if not band:                                             # R5d：王座就画在这里（不加高）
        draw_throne(F, TH5, lit=win and banner != "dark", flash=banner == "flash", lose=not win)
        info["throne"] = TH5
    F.rect(FRW["l"] + 4, yh - 2.6, HERO_R, yh - .9, BONE if win else DIMRIM, .95 if win else .5)
    if win:
        cw = 5 / 3
        ry0 = min(p[1] for p in TH5["run"])
        F.rect(SEAMX - .4 - cw / 2, ry0 - 1.2, SEAMX - .4 + cw / 2, yh + 1.0, BONE if banner != "flash" else IRON)
    if not band:
        return G, info
    # ---- R5f：在主角行上沿骨白之上切开，切口上一行竖着延伸 20u；修中缝骨白芯；按新地面画王座
    c = int(round((TH_FLOOR - CUT_UP) * k))
    n = int(round(band * k))
    T = Image.new("RGB", (G.width, G.height + n), BLACK)
    T.paste(G.crop((0, 0, G.width, c)), (0, 0))
    T.paste(G.crop((0, c - 1, G.width, c)).resize((G.width, n)), (0, c))
    T.paste(G.crop((0, c, G.width, G.height)), (0, c + n))
    if win:
        cw = 5 / 3
        xa, xb = SEAMX - .4 - cw / 2 - .3, SEAMX - .4 + cw / 2 + .3
        r0, r1 = int((TH_FLOOR - RUN_H - 1.2 - .3) * k), int(round((TH_FLOOR + band - RUN_H - 1.2) * k))
        c0, c1 = int(xa * k), int(round(xb * k)) + 1
        T.paste(T.crop((c0 - 1, r0, c0, r1)).resize((c1 - c0, r1 - r0)), (c0, r0))
    Ft = Forge(T, k, h + band)
    THt = throne(TH_FLOOR + band - lift, TH_TOP - lift, SX)
    draw_throne(Ft, THt, lit=win and banner != "dark", flash=banner == "flash", lose=not win)
    info["throne"] = THt
    return T, info


def _lip_cut(F: Forge, lips: tuple, p5: list) -> int:
    """框内沿烧红面离 p5 身份色（曲线 / 雷达图例里的色块）不到 20.5u 的像素换回锻铁（原型：大乱斗卡的图例贴着右框）。"""
    if not p5:
        return 0
    k = F.k
    R = LIP_P5_CLEAR * k
    n = 0
    for (x0, y0, x1, y1) in lips:
        rows: dict = {}
        for px, py in p5:
            cx, cy = px * k, py * k
            for col in range(x0, x1):
                dx = abs(col - cx)
                if dx >= R:
                    continue
                dy = math.sqrt(R * R - dx * dx)
                a, b = max(y0, math.ceil(cy - dy)), min(y1, math.floor(cy + dy) + 1)
                if b > a:
                    lo, hi = rows.get(col, (a, b))
                    rows[col] = (min(lo, a), max(hi, b))
        for col, (a, b) in rows.items():
            F.img.paste(IRON_F, (col, a, col + 1, b))
            n += b - a
    return n


# ---------------------------------------------------------------- 接进钻石 / 宗师画布的框架（report_diamond.CANVAS）
def _forge(cv) -> Forge:
    return Forge(_Canvas(cv.img), cv.k, cv.img.height / cv.k)


class _Canvas:
    """把画布（RGBA）当成 Forge 的 RGB 图用：上色时补上不透明度 255。"""

    def __init__(self, img):
        self.im = img
        self.size = img.size

    def paste(self, col, box=None, mask=None):
        if isinstance(col, tuple) and len(col) == 3:
            col = col + (255,)
        self.im.paste(col, box, mask)


def _meta_by() -> float:
    """信息条的中线：默认（和字标同基线）再往下 MH + 5（原型 assemble3：整条随刊头下移 24u，再下移 5u 让开背光板的斜边）。"""
    w = charts.S["wide"]
    ink = charts.REPORT_FONTS["ink"]
    return w["head_y"] + w["lg"] * ink["display"] - w["xs"] * ink["num"] + MH + MOVE_META


def paint_ground(cv, lose: bool) -> float:
    """整张卡先铺黑（页眉也是），声明刊头版式（加高 44u、撤回 24u、字标 / 信息条换位）、雷达垫底和动图雷达的底。"""
    cv.img.paste(BLACK + (255,), (0, 0, cv.img.width, cv.img.height))
    cv.face = BLACK
    cv.head_layout = dict(HEAD, meta_by=_meta_by())
    cv.radar_under = _radar_under
    cv.seg_tint = {"radar": dict(SEG_TINT), "curve": dict(SEG_TINT)}
    cv.fleece = {"lose": lose, "panels": []}
    cv.cap_shapes = []                                    # report_skin.capsule 往这里记每枚胶囊的外形和字形（paint_canvas 重新上色用）
    cv.frame_line_off = True                              # 默认卡那道 1u 明线不画：外框是锻铁
    panel = DARK["panel"] if lose else PANEL

    def patch(sub, x0: float, y0: float) -> None:        # 动图逐帧重画雷达的小画布：黑底 + 同一块铁板
        sub.img.paste(BLACK + (255,), (0, 0, sub.img.width, sub.img.height))
        F = Forge(_Canvas(sub.img), sub.k, sub.img.height / sub.k)
        for pts in cv.fleece["panels"]:
            F.poly([(x - x0, y - y0) for x, y in pts], panel)
        sub.face = panel
    cv.ground_patch = patch
    cv.ground_key = ("grandmaster", TID, lose)
    core.gif_keep(cv, panel, STEP_LIT if not lose else DARK["hero"], HOT, IRON, BONE, IRON_F, IRON_HI)
    return 0.0


def _radar_under(cv, spec: dict) -> dict:
    """雷达块垫一块铁板（原型：雷达那一团字的墨迹上下各外扩 3.5u，左上斜切 6u）；圈线的暖灰走 cv.seg_tint["radar"]。"""
    lose = cv.fleece["lose"]
    (ty, ts), (ny, ns), u = spec["title"], spec["note"], spec["u"]
    up = core.ink_span(cv, ts, u)[0]
    down = core.ink_span(cv, ns, u)[1]
    pts = panel_pts(ty - up, ny + down)
    col = DARK["panel"] if lose else PANEL
    _forge(cv).poly(pts, col)
    cv.fleece["panels"].append(pts)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    core.note_under(cv, (math.floor(min(xs)) - 1, math.floor(min(ys)) - 1, math.ceil(max(xs)) + 1, math.ceil(max(ys)) + 1))
    return {"face": col}


def hero(cv, r: dict, q: dict, three: bool, lang: str, compact: bool) -> dict | None:
    """主角行：各块相对默认版式下移（名次 / 称号栏 / 评分 +3u，英雄行 / 短评 / 评分条 +6u），名字放得下排 21u（+2.5u）、
    放不下原字号 +3u；行高 + 10u（评分条以下 +6u、行间 +4u）。身份色条由 over 画（原型：从行顶下 1.5u 到英雄行下 7.5u）。
    compact（刊头撤回了卡高还超上限）→ 这张画布不成立（cv.canvas_broken），整张卡退一级重画。"""
    if compact:                                           # 刊头撤回到 R5d、主角行也不加高了还超高：这张卡不画宗师整卡，
        log.info("五杀之王：刊头撤回后卡还是超高，这张卡按退一级的画法出图（不因为称号层丢短评）")   # 退一级（charts.render_card）
        cv.canvas_broken = True
        core.state(cv, "compact")
        return None
    H_ = HERO
    big = core.name_big(cv, r, q, lang)
    if not big:
        core.state(cv, "name_sm")
    q = dict(q)
    y1, y2 = q["y1"], q["y2"]
    q.update(y1=y1 + (H_["d_name"] if big else H_["d_name_sm"]), sm=q["md"] if big else q["sm"],
             y2=y2 + H_["d_champ"], y_rank=q["y_rank"] + H_["d_title"], y_mid=q["y_mid"] + H_["d_title"],
             y_cap=(y1 + H_["d_title"], y2 + H_["d_title"]), y_score=q["y_score"] + H_["d_score"],
             y_field=q["y_field"] + H_["d_score"], y_seam=q["y_seam"] + H_["d_low"], row=q["row"] + H_["d_low"],
             gap=q["gap"] + HG - H_["d_low"], strip=None, fleece_strip=(q["strip"], y2 + H_["d_champ"] + 7.5))
    if "y_cm" in q:
        q["y_cm"] = q["y_cm"] + H_["d_cm"]
    return q


def under(cv, slot: dict, tok: dict, lose: bool) -> dict:
    """主角行台面（字之前画；之后这一行的半透明线按台面色预混）。"""
    y, full = slot["y"], slot["full"]
    hero_plate(_forge(cv), y, y + full, not lose)
    face = DARK["hero"] if lose else STEP_LIT
    return {"face": face, "dims_face": face, "box": hero_plate_box(y, y + full), "edge": y + full + 5.2}


def over(cv, slot: dict, tok: dict, lose: bool) -> None:
    """主角行的身份色条（原型：行顶下 1.5u 到英雄行下 7.5u，比默认长一截，跨名字 + 英雄两层）。"""
    q, r, y = slot["q"], slot["row"], slot["y"]
    got = q.get("fleece_strip")
    if not got or not (r.get("color") and r.get("scored")):
        return
    (sx0, sx1), yb = got
    cv.rect(sx0, y + 1.5, sx1, y + yb, cv.c(r["color"]))


def _nothing(*_a, **_k):
    return None


def _text_mask(cur, touched, box_px: tuple, lo: int = 61):
    """box 里的「字」：和写字之前不同、且最亮的通道 ≥ lo（≈ 原型字层不透明度 > .3；按默认卡最暗的字色 muted 算）。"""
    from PIL import ImageChops
    reg = cur.crop(box_px)
    r, g, b = reg.split()
    bright = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v >= lo else 0)
    return ImageChops.multiply(bright, touched.crop(box_px))


def _ink(cv, mask, box_px: tuple) -> tuple | None:
    bb = mask.getbbox()
    if bb is None:
        return None
    k = cv.k
    return ((box_px[0] + bb[0]) / k, (box_px[1] + bb[1]) / k, (box_px[0] + bb[2]) / k, (box_px[1] + bb[3]) / k)


def _clear_fn(cv, cur, touched, h: float):
    """栏杆用：clear(x0, x1, floor) → 这一段（x0–x1）上方离字 6.5u 以内的最低一行离地面多高（u）。只看地面以上 16u。"""
    k = cv.k
    W = cur.width
    floor = h - FRW["b"]
    y_top = max(0, math.floor((floor - 16) * k))
    y_bot = round(floor * k)
    m = _text_mask(cur, touched, (0, y_top, W, y_bot))
    low = {}                                              # 列 → 这一列最低的字像素（卡上的像素行）
    bb = m.getbbox()
    if bb is not None:
        flip = m.transpose(1)                             # 上下翻转：每列第一个非零 = 最低的字像素
        for c in range(bb[0], bb[2]):
            col = flip.crop((c, 0, c + 1, flip.height)).getbbox()
            if col is not None:
                low[c] = y_top + (flip.height - 1 - col[1])
    reach = _reach(TEXT_CLEAR * k)

    def clear(xa: float, xb: float, fl: float) -> float:
        c0, c1 = max(0, round(xa * k)), min(W, round(xb * k) + 1)
        fr = round(fl * k) - 1
        worst = -1
        for c, tr in low.items():
            dx = 0 if c0 <= c < c1 else min(abs(c - c0), abs(c - (c1 - 1)))
            if dx >= len(reach):
                continue
            worst = max(worst, min(tr + reach[dx], fr))
        if worst < 0:
            return 1e9
        return fl - (worst + 1) / k
    return clear


def _chamfer(m: int, n: int) -> float:
    """cv2.distanceTransform(DIST_L2, 5) 的距离（5 × 5 斜切模板：直 1、斜 1.4、马步 2.1969）：两点相差 (m, n) 像素。"""
    m, n = max(abs(m), abs(n)), min(abs(m), abs(n))
    best = math.inf
    for kn in range(0, n + 1):
        mm, nn = m - 2 * kn, n - kn
        if mm < 0:
            break
        best = min(best, 2.1969 * kn + 1.4 * min(mm, nn) + abs(mm - nn))
    return best


@functools.lru_cache(maxsize=4)
def _reach(R: float) -> tuple:
    """横向差 dx 像素时，一个字像素往下挡住多少行（距离 < R 的最大竖向差）。原型用 cv2 的近似距离，这里照它算。"""
    out = []
    for dx in range(int(R) + 2):
        dy = -1
        while _chamfer(dx, dy + 1) < R:
            dy += 1
        if dy < 0:
            break
        out.append(dy)
    return tuple(out)


def _p5_pixels(cv, cur, touched, h: float) -> list:
    """离左右框内沿 ≤ 20.5u 的 p5 身份色像素（原型：straight 色和 p5 每通道差 < 18/255、不透明度 > .5）。"""
    from PIL import ImageChops
    k = cv.k
    p5 = tuple(_rgb(charts.S["p5"])[:3])
    out = []
    for x0, x1 in ((0, FRW["l"] + LIP_P5_CLEAR), (W_U - FRW["r"] - LIP_P5_CLEAR, W_U)):
        box = (round(x0 * k), 0, round(x1 * k), round(h * k))
        reg = cur.crop(box)
        chans = [c.point(lambda v, t=t: 255 if abs(v - t) < 18 else 0) for c, t in zip(reg.split(), p5)]
        m = ImageChops.multiply(ImageChops.multiply(ImageChops.multiply(chans[0], chans[1]), chans[2]), touched.crop(box))
        bb = m.getbbox()
        if bb is None:
            continue
        sub = m.crop(bb)
        w_ = sub.width
        for i, v in enumerate(sub.tobytes()):
            if v:
                out.append(((box[0] + bb[0] + i % w_ + .5) / k, (box[1] + bb[1] + i // w_ + .5) / k))
    return out


def reink(region):
    """原型 reink：按亮度（不线性化）把颜色映射到 铁板 → 冷灰 → 骨白。只看亮度，做成一张 256 级的表。"""
    from PIL import Image
    lum = region.convert("L", (.2126, .7152, .0722, 0))
    lut = [[], [], []]
    for v in range(256):
        L = v / 255
        t1 = min(1.0, max(0.0, (L - .20) / .36))
        t2 = min(1.0, max(0.0, (L - .62) / .28))
        for i in range(3):
            c = (REINK[0][i] * (1 - t1) + REINK[1][i] * t1) * (1 - t2) + REINK[2][i] * t2
            lut[i].append(int(c + .5))
    return Image.merge("RGB", [lum.point(lut[i]) for i in range(3)])


def _corner_skip(cv, touched, h: float) -> tuple:
    """下面两个角：三角角片外扩 TEXT_CLEAR u 的范围里有字 → 这个角不画（短卡右栏最后一行会落到右下角）。"""
    from PIL import ImageChops
    F = Forge(None, cv.k, h)
    out = []
    for i in (2, 3):
        tri = corner_tri(i, h, TEXT_CLEAR)
        box = F.box_of(tri, 0)
        if box is None:
            continue
        box = (box[0], box[1], box[2], min(box[3], h))
        m = F.mask([tri], box)
        px = tuple(round(v * cv.k) for v in box)
        t = touched.crop(px).resize(m.size)
        if ImageChops.multiply(m.point(lambda v: 255 if v else 0), t).getbbox():
            out.append(i)
    return tuple(out)


def paint_canvas(cv, w: float, h: float, cut: float, tok: dict, lose: bool) -> None:
    """卡定高之后：按原型算整张卡底（build_ground），铺在「还是写字之前的样子」的像素上；胶囊压成锻铁单色；字标连软光
    重新压在卡底上。"""
    from PIL import ImageChops, ImageDraw
    k = cv.k
    W, H = cv.img.width, round(h * k)
    cur = cv.img.crop((0, 0, W, H)).convert("RGB")
    ref = core.ground_ref(cv, (0, 0, W, H))
    r_, g_, b_ = ImageChops.difference(cur, ref).split()
    touched = ImageChops.lighter(ImageChops.lighter(r_, g_), b_).point(lambda v: 255 if v else 0)
    # 两栏之间默认那道 1u 分栏线不要（原型的字层按左右两栏分块平移，分栏线不在任何一块里：R5f 上这里只有中缝）
    sx = charts.S["wide"]["seam_x"]
    body = round(charts.S["wide"]["body_y"] * k)
    touched.paste(0, (math.floor((sx - 1) * k), body, math.ceil((sx + 1) * k), H))
    hs = getattr(cv, "hero_slot", None)
    slots = getattr(cv, "row_slots", None) or []
    hero_y = (hs["y"], hs["y"] + hs["full"]) if hs else (slots[0]["y"], slots[0]["y"] + slots[0]["full"])
    mk = getattr(cv, "mark", None)
    mark_ink = None
    if mk:
        a = mk["img"].getchannel("A").point(lambda v: 255 if v > 76 else 0).getbbox()
        if a:
            px, py = mk["pos"]
            mark_ink = ((px + a[0]) / k, (py + a[1]) / k, (px + a[2]) / k, (py + a[3]) / k)
    mb = (0, 0, round((ROAST_XR + 4) * k), round(72 * k))
    other = _ink(cv, _text_mask(cur, touched, mb), mb)       # 字标右边紧跟的全队一句话（原型的墨迹框也把它算进去）
    if other and mark_ink:
        mark_ink = (min(mark_ink[0], other[0]), min(mark_ink[1], other[1]), max(mark_ink[2], other[2]), max(mark_ink[3], other[3]))
    elif other:
        mark_ink = other
    tb = (round(125 * k), round(34 * k), W, round(72 * k))
    meta_ink = _ink(cv, _text_mask(cur, touched, tb), tb)
    lay = getattr(cv, "head_layout", None) or {}
    geo = {"h": h, "grow": lay.get("grow", 0.0), "win": not lose, "lang": getattr(cv, "lang", "zh"), "hero": hero_y,
           "rows": [s["y"] for s in slots], "panels": cv.fleece["panels"], "mark_ink": mark_ink, "meta_ink": meta_ink,
           "clear": _clear_fn(cv, cur, touched, h), "p5": _p5_pixels(cv, cur, touched, h) if not lose else [],
           "corner_skip": _corner_skip(cv, touched, h)}
    G, info = build_ground(geo, k)
    cv.fleece.update(info=info, geo={k_: v for k_, v in geo.items() if k_ not in ("clear",)})
    if getattr(cv, "no_grow", False):
        core.state(cv, "head_back", grow=lay.get("grow"))
    # 胶囊：只动胶囊自己的外形里面（report_skin 记下的 outer）；外辉（宗师很淡的薰衣草）原样留着，它画在同一块主角行台面上。外形里写上去的像素按亮度压成锻铁单色（原型
    # reink），胶囊上的字（glyph）一律骨白：有些称号的胶囊是深字压深底，只按亮度压会把字和底压成同一个铁色（测试 Bug 1）
    caps = getattr(cv, "cap_shapes", None) or []
    for c in caps:
        ox, oy = c["at"]
        bx = (ox, oy, ox + c["outer"].width, oy + c["outer"].height)
        cb = (max(0, bx[0]), max(0, bx[1]), min(W, bx[2]), min(H, bx[3]))
        if cb[2] <= cb[0] or cb[3] <= cb[1]:
            continue
        rel = (cb[0] - ox, cb[1] - oy, cb[2] - ox, cb[3] - oy)
        outer = ImageChops.multiply(c["outer"].crop(rel), touched.crop(cb))
        region = cur.crop(cb)
        region.paste(reink(region), (0, 0), outer)
        glyph = ImageChops.multiply(c["glyph"].crop(rel), outer)
        region.paste(REINK[2], (0, 0), glyph)
        cur.paste(region, cb[:2])
    cur.paste(G, (0, 0), ImageChops.invert(touched))
    if mk:                                                # 字标（连外发光）压回卡底上：原型是字层整块合成在卡底上
        px, py = mk["pos"]
        im = mk["img"]
        bx = (px, py, min(W, px + im.width), min(H, py + im.height))
        if bx[2] > bx[0] and bx[3] > bx[1]:
            reg = G.crop(bx).convert("RGBA")
            reg.alpha_composite(im.crop((0, 0, bx[2] - bx[0], bx[3] - bx[1])))
            cur.paste(reg.convert("RGB"), bx[:2], im.getchannel("A").crop((0, 0, bx[2] - bx[0], bx[3] - bx[1])).point(
                lambda v: 255 if v else 0))
    cv.img.paste(cur, (0, 0))
    cv.d = ImageDraw.Draw(cv.img)


TITLE = core.Title(tid=TID, ground={"win": (0.0, 0.0, 0.0), "lose": (0.0, 0.0, 0.0)}, hero=hero, under=under, over=over,
                   header=_nothing, build=_nothing, row_under=_nothing, row_deco=_nothing, motif=_nothing,
                   states=("full", "compact", "name_sm", "head_back"), paint_ground=paint_ground, paint_canvas=paint_canvas)
