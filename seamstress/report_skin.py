"""名人堂分层战报 ② 期：黑铁 / 铂金整卡皮肤 + 四档称号胶囊（hof-report-skins/PLAN.md §11–§15，phase2/BRIEF.md、REVIEW.md）。

只读 title_visual（三色 token = enamel / accent / ink）；所有尺寸是 charts 的 u（逻辑像素，导出 ×3）。画四样东西：
- 页眉布（y < 45u）：enamel 和卡底平涂混合（胜 .40 / 负 .30），底边一道 2u accent 接缝，接缝在结果字标下方断开；
  铂金及以上在接缝下面多一道 1u 冷银滚边。
- 织唛（右上角）：「我」装备的称号名，族字体 15u，签高 20u，从卡片顶缝垂下来（顶上一道针脚、右下折角），右缘对齐页眉边距。
  纹章方垫这一期不画（emblem_slot）。铂金及以上签边用冷银。
- 四档胶囊：每行「本局称号」文字的外框，形状跟这位玩家装备的称号档位（SHARED-DATA §4），没装备的行保持纯文字。
- 铂金细边：沿卡片剪口轮廓、画在轮廓里面的 1.5u 冷银金属边（上亮下暗）。黑铁没有。

挂法：`charts.render_card(..., skin=skin_for(rows) or False)`（按次传入，不改全局 charts.SKIN）。ground 只铺页眉布；接缝、滚边、
织唛、细边都在 frame 里画（字标的位置从画布上读 cv.mark_span，不再自己估）。ground 出错 → 这张卡整张不带皮（frame 也不调）；
frame 出错 → 不带皮重画。胶囊由 charts._rows_rift 在带 `fame` 的行上调用 `layout()` / `capsule()`，和整卡皮肤无关。
整卡装饰只画在页眉和外框上，不压任何选手行（PLAN §14）。钻石 / 宗师的整卡皮肤是 ③ 期，在那之前按铂金画；胶囊四档都画。
负场三色去饱和（title_visual.colors(lose=True)），输赢一律按 lost(head) 判断。只用 Pillow（CI 不装 numpy）。
"""
from __future__ import annotations

import math
import os

from . import charts, title_visual as V

# ---------------------------------------------------------------- 颜色
NAVY = charts._rgb(charts.S["surface3"])           # 卡底
DEEP = (0x07, 0x0B, 0x1C)
WHITE = (255, 255, 255)
STEEL = (0x2A, 0x31, 0x48)                          # 黑铁胶囊：中性钢灰面
TEXT_HI = charts._rgb(charts.S["text"])
LAVENDER = charts._rgb(charts.S["lavender"])
PRISM = tuple(charts._rgb(charts.S[k]) for k in ("gwen", "lavender", "mist")) + ((0xF4, 0xA9, 0xC8), charts._rgb(charts.S["gold"]))
NEED = 4.5                                          # 胶囊字、织唛字的对比度下限

# ---------------------------------------------------------------- 页眉布
# mix = enamel 占比（其余是卡底）：暖色族不再像另一张卡拼上去，蓝族（集结）在胜场仍比卡底亮一档（REVIEW 有全 105 个的 ΔE）。
HEAD = {"h": 45, "mix": .40, "mix_lose": .30, "seam": 2, "gap": 3, "piping": 1}   # gap = 接缝在字标两侧多让出的 u；piping = 铂金滚边

# ---------------------------------------------------------------- 织唛（从顶缝垂下来的一枚签）
# u / h = 字号 / 签高；pad = 左右内边距；face = 签底里 enamel 的占比（其余 DEEP）；stitch = 顶上针脚的 y、线宽、针距（针 / 空）；
# fold / fold_mix = 右下折角的直角边长、折起那片里描边色的占比；slot = ③ 期纹章方垫的宽度
TAG = {"u": 15, "h": 20, "pad": 7, "stroke": 1, "face": .70, "stitch": (4, .8, (2.2, 1.6)), "stitch_a": .55, "fold": 4,
       "fold_mix": .35, "slot": 18.5}

# ---------------------------------------------------------------- 铂金：细边 / 滚边 / 签边（冷白金属，不发光）
METAL = {"w": 1.5, "hi": (0xD9, 0xE1, 0xEA), "lo": (0x8E, 0x9A, 0xA8)}
METAL_TIERS = ("T2", "T1", "T0")                    # 钻石 / 宗师的整卡皮肤 ③ 期再做，先按铂金

# ---------------------------------------------------------------- 胶囊（SHARED-DATA §4；u = 当前字号）
# h = 一行胶囊高；pad = 字到边的横向留白；cut = 切角（× 高）；bw = 边宽（不小于 bw_min）；hair / hair_a = 内细线的内缩（× bw）和
# 白色不透明度（只给黑铁 / 铂金）；point = 尖头长（× 半高）；half2 = 两行胶囊的半行高（× u，压小是为了离短评远一点）；
# half2_max / ink_gap = 两行胶囊按字形让位的上限（× u，再大就挤到短评）和字形墨迹到内边的留白（× u）；
# bl = 铂金左下切角相对右上的比例；glow_* = 宗师外辉（模糊半径 × u、不透明度、留边 × u）
CAP = {"h": 1.52, "pad": .46, "cut": .3, "bw": .09, "bw_min": 1.2 / charts.SCALE, "hair": 2.6, "hair_a": .18,
       "point": .62, "half2": .60, "half2_max": .70, "ink_gap": .04, "bl": .7, "glow_blur": .22, "glow_a": 44, "glow_pad": 1.0}
# 面（竖向三段，各是 (底, enamel 占比)）
FACE = {"T3": ((STEEL, 0),),
        "T2": ((NAVY, .34), (NAVY, .22), (DEEP, .20)),
        "T1": ((NAVY, .40), (DEEP, .26), (DEEP, .18)),
        "T0": ((DEEP, .22), (DEEP, .14), (DEEP, .10))}
# 边：斜向两端（左上 → 右下），各是 (混入的颜色, 占比)；宗师是横向棱彩，不在这里
EDGE = {"T3": ((WHITE, .15), (NAVY, .25)), "T2": ((WHITE, .6), (NAVY, .3)), "T1": ((WHITE, .7), (NAVY, 0))}
EDGE_DIAG = .6                                      # 边的渐变方向：t = (1 − EDGE_DIAG)·x + EDGE_DIAG·y
SHAPE = {"T3": ("tr",), "T2": ("tr", "bl"), "T1": ("pt",), "T0": ("pt",)}
HAIR_TIERS = ("T3", "T2")                           # 钻石 / 宗师不叠内细线（细线 + 尖角 + 外辉 = 科幻 HUD，REVIEW M3）
GLOW_TIERS = ("T0",)                                # 外辉只留给宗师
ME_SCALE = {"smiley": 1.1, "serif": .96, "kai": .96}     # 「我」那一行的族字体：得意黑字面偏小，放大一点和正文同视觉大小
FAMILY_FONT = {"smiley": "report-name.ttf", "serif": "report-serif.otf", "kai": "report-kai.ttf"}


def _mix(a, b, t: float) -> tuple:
    """a → b 按 t 混合。"""
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def tokens(tid: str, lose: bool) -> dict:
    return {k: V._rgb(v) for k, v in V.colors(tid, lose).items()}


def lost(head: dict) -> bool:
    """负场：战败，或斗魂名次在「前 N 算胜」线以下。"""
    if head.get("result") == "lose":
        return True
    cut = int(head.get("win_cut") or 0)
    return head.get("result") == "place" and cut > 0 and int(head.get("place") or 0) > cut


def skin_for(rows: list) -> "Skin | None":
    """整卡皮肤跟「我」装备的名人堂称号走；没装备 / 不认识的称号 → None（默认卡，逐字节不变）。"""
    tid = next((r.get("fame") for r in rows if r.get("me")), None)
    return Skin(tid) if tid in V.TITLES else None


def family_font(tid: str) -> str | None:
    p = os.path.join(charts.font_dir(), FAMILY_FONT[V.FONT[V.TITLES[tid].family]])
    return p if os.path.exists(p) else None


# ---------------------------------------------------------------- 族字体排字（缺字 / 缺文件 → None，调用方退回正文字体）
class _Face:
    """一款族字体在某个字号下的量宽 / 截断 / 画字；接口和 charts._Type 的 width / fit 对齐，好交给 charts._wrap2。"""

    def __init__(self, cv, path: str, scale: float):
        self.cv, self.path, self.scale = cv, path, scale

    def font(self, u: float):
        return self.cv.ty.font(self.path, u * self.scale)

    def width(self, s: str, u: float) -> float:
        return self.font(u).getlength(str(s or "")) / self.cv.k

    def fit(self, s: str, u: float, maxw: float, keep: int = 4) -> str:
        s = str(s or "")
        if self.width(s, u) <= maxw:
            return s
        while len(s) > keep and self.width(s + "…", u) > maxw:
            s = s[:-1]
        return s.rstrip() + "…"

    def baseline(self, u: float) -> float:
        """基线相对墨迹垂直中心的偏移（像素）：按「国」的墨迹框对中（同一款字体所有行同一条基线）。"""
        _l, t, _r, b = self.font(u).getbbox("国", anchor="ls")
        return -(t + b) / 2

    def draw(self, x: float, cy: float, s: str, u: float, fill, d=None) -> None:
        """y = 墨迹垂直中心。d = 画到别的 ImageDraw 上（量字形遮罩用），坐标照旧按 u。"""
        (d or self.cv.d).text((x * self.cv.k, cy * self.cv.k + self.baseline(u)), s, font=self.font(u), fill=fill, anchor="ls")


def _face_for(cv, tid: str, s: str, scale: float | None = None) -> _Face | None:
    """scale = None：「我」那一行的胶囊（按族放大）；织唛按 1。"""
    path = family_font(tid)
    if not path or any(cv.ty.missing(path, ch) for ch in str(s)):
        return None
    return _Face(cv, path, ME_SCALE[V.FONT[V.TITLES[tid].family]] if scale is None else scale)


# ---------------------------------------------------------------- 胶囊
def layout(cv, tid: str, title: str, u: float, maxw: float, me: bool) -> dict | None:
    """排胶囊里的字：一行放得下就一行，否则按 charts._wrap2 折两行（第二行放不下末尾 …）。
    返回 {"lines", "w", "face", "tier", "half", "up", "down", "left", "right"}：up / down = 胶囊上下沿离首 / 末行墨迹中心
    多远；left / right = 胶囊比文字多出的左右宽度（u），调用方据此决定胶囊放在哪（英雄名优先，见 charts._rows_rift）。「我」那一行用族字体（缺字退正文字体）。
    不认识的称号 id（新版本的称号传到旧客户端）→ None，这一行照旧画纯文字。"""
    if tid not in V.TITLES:
        return None
    tier = V.TITLES[tid].tier
    face = _face_for(cv, tid, title) if me else None
    meas = face or cv.ty
    lines = charts._wrap2(meas, title, u, maxw)
    w = max(meas.width(ln, u) for ln in lines)
    if len(lines) == 1:
        up = down = u * CAP["h"] / 2
    else:                                             # 两行：半行高压到 half2；字形（英文降部 p / g / y）要更多就让到 half2_max 为止
        room = max(CAP["bw_min"], u * CAP["bw"]) + u * CAP["ink_gap"]
        lo, hi = u * CAP["half2"], u * CAP["half2_max"]
        up = min(hi, max(lo, -_ink(cv, face, lines[0], u)[0] + room))
        down = min(hi, max(lo, _ink(cv, face, lines[-1], u)[1] + room))
    half = max(up, down)
    q = _point(tier, half)
    pad = u * CAP["pad"]
    return {"lines": lines, "w": w, "face": face, "tier": tier, "tid": tid, "u": u, "half": half, "up": up, "down": down,
            "left": pad + q, "right": pad + q}


def _ink(cv, face, s: str, u: float) -> tuple:
    """一行字墨迹的上下（u，相对墨迹垂直中心 cy；上为负）。"""
    k = cv.k
    if face:
        runs, base = [(face.font(u), s)], face.baseline(u)
    else:
        runs, base = [(f, t) for f, t, _r in cv.ty.runs(s, u, "sans", 400)], u * charts.REPORT_FONTS["ink"]["sans"] * k
    boxes = [f.getbbox(t, anchor="ls") for f, t in runs if t.strip()] or [(0, 0, 0, 0)]
    return (base + min(b[1] for b in boxes)) / k, (base + max(b[3] for b in boxes)) / k


def bounds(lay: dict, x: float, cys: list) -> tuple:
    """胶囊连外辉占的框（u）：capsule() 只动这个框里的像素，charts 出错回滚也按它。"""
    g = glow_pad(lay)
    return x - lay["left"] - g, cys[0] - lay["up"] - g, x + lay["w"] + lay["right"] + g, cys[-1] + lay["down"] + g


def glow_pad(lay: dict) -> float:
    return math.ceil(lay["u"] * CAP["glow_pad"]) if lay["tier"] in GLOW_TIERS else 1


def _point(tier: str, half: float) -> float:
    """尖头档（钻石 / 宗师）的尖长 = CAP["point"] × 半高；其余 0。"""
    return half * CAP["point"] if "pt" in SHAPE[tier] else 0.0


def _shape(tier: str, X0, Y0, X1, Y1, ins: float, c: float) -> list:
    cuts = SHAPE[tier]
    if "pt" in cuts:
        m, q = (Y0 + Y1) / 2, ((Y1 - Y0) / 2 - ins) * CAP["point"]
        return [(X0 + ins, m), (X0 + ins + q, Y0 + ins), (X1 - ins - q, Y0 + ins), (X1 - ins, m), (X1 - ins - q, Y1 - ins),
                (X0 + ins + q, Y1 - ins)]
    cc = c - ins * .4                                # 切角随内缩略收，内外两圈的斜边平行
    pts = [(X0 + ins, Y0 + ins)]
    pts += [(X1 - ins - cc, Y0 + ins), (X1 - ins, Y0 + ins + cc)] if "tr" in cuts else [(X1 - ins, Y0 + ins)]
    pts += [(X1 - ins, Y1 - ins)]
    pts += [(X0 + ins + cc * CAP["bl"], Y1 - ins), (X0 + ins, Y1 - ins - cc * CAP["bl"])] if "bl" in cuts else [(X0 + ins, Y1 - ins)]
    return pts


def _ramp(stops, n: int):
    """等距色标 → 1 × n 的竖向色带（RGB）：两端是首尾色标，中间线性插值（逐段 linear_gradient，不逐像素算）。"""
    from PIL import Image
    n = max(1, n)
    if len(stops) == 1:
        return Image.new("RGB", (1, n), tuple(stops[0]))
    col = Image.new("RGB", (1, n))
    seg = len(stops) - 1
    edges = [round(i * (n - 1) / seg) for i in range(seg + 1)]
    for i in range(seg):
        a, b = edges[i], edges[i + 1] + (1 if i == seg - 1 else 0)
        if b <= a:
            continue
        t = Image.linear_gradient("L").resize((1, b - a), Image.BILINEAR)
        lo, hi = Image.new("RGB", (1, b - a), tuple(stops[i])), Image.new("RGB", (1, b - a), tuple(stops[i + 1]))
        col.paste(Image.composite(hi, lo, t), (0, a))
    return col


def _paint(tier: str, tok: dict, size: tuple):
    """胶囊的边色层和面色层（RGB，size 大小）。"""
    from PIL import Image
    w, h = size
    e = tok["enamel"]
    face = _ramp([_mix(base, e, k) for base, k in FACE[tier]], h).resize((w, h), Image.BILINEAR)
    if tier == "T0":                                  # 宗师：棱彩边，横向五色
        edge = _ramp(list(PRISM), w).transpose(Image.Transpose.TRANSPOSE).resize((w, h), Image.BILINEAR)
        return edge, face
    a = tok["accent"]
    e0, e1 = (_mix(a, col, k) for col, k in EDGE[tier])
    gx = Image.linear_gradient("L").transpose(Image.Transpose.TRANSPOSE).resize((w, h))
    gy = Image.linear_gradient("L").resize((w, h))
    t = Image.blend(gx, gy, EDGE_DIAG)                 # 左上亮 → 右下暗
    return Image.composite(Image.new("RGB", (w, h), e1), Image.new("RGB", (w, h), e0), t), face


def capsule(cv, lay: dict, x: float, cys: list, lose: bool, clip: tuple | None = None) -> float:
    """在 (x = 文字左缘, cys = 每行墨迹中心) 画胶囊和字。clip = (上, 下)（u）：外辉只画在这一段里（本行、短评之上）。
    返回字对面的实测最差对比度（量的是字底下胶囊面的真实像素）。"""
    from PIL import Image, ImageDraw, ImageFilter
    k, u, tier = cv.k, lay["u"], lay["tier"]
    tok = tokens(lay["tid"], lose)
    X0, X1 = x - lay["left"], x + lay["w"] + lay["right"]
    Y0, Y1 = cys[0] - lay["up"], cys[-1] + lay["down"]
    c = u * CAP["h"] * CAP["cut"]
    bw = max(CAP["bw_min"], u * CAP["bw"])
    bx0, by0, bx1, by1 = bounds(lay, x, cys)
    ox, oy = math.floor(bx0 * k), math.floor(by0 * k)
    size = (math.ceil(bx1 * k) - ox, math.ceil(by1 * k) - oy)

    def mask(ins: float, line: float = 0):
        m = Image.new("L", size, 0)
        pts = [(px * k - ox, py * k - oy) for px, py in _shape(tier, X0, Y0, X1, Y1, ins, c)]
        if line:
            ImageDraw.Draw(m).line(pts + pts[:1], fill=255, width=max(1, round(line * k)))
        else:
            ImageDraw.Draw(m).polygon(pts, fill=255)
        return m
    outer, inner = mask(0), mask(bw)
    edge, face = _paint(tier, tok, size)
    layer = edge.copy()
    layer.paste(face, (0, 0), inner)
    if tier in HAIR_TIERS:                            # 黑铁 / 铂金：面里一道很淡的内细线（金属面的倒角）
        hair = mask(bw * CAP["hair"], line=.3)
        hair.paste(0, (0, 0, *size), Image.eval(inner, lambda v: 255 - v))
        layer.paste(WHITE, (0, 0, *size), hair.point(lambda v: round(v * CAP["hair_a"])))
    region = cv.img.crop((ox, oy, ox + size[0], oy + size[1]))
    if tier in GLOW_TIERS:                            # 外辉：宗师薰衣草，很克制；裁在本行里、胶囊左缘外 1u 内，不漏进短评和英雄栏
        glow = outer.filter(ImageFilter.GaussianBlur(u * CAP["glow_blur"] * k)).point(lambda v: v * CAP["glow_a"] // 255)
        if clip:
            top, bot = max(0, round(clip[0] * k) - oy), min(size[1], round(clip[1] * k) - oy)
            left = max(0, round((X0 - 1) * k) - ox)       # 左边也裁：不盖到英雄栏的字（降部）
            keep = Image.new("L", size, 0)
            if bot > top and size[0] > left:
                keep.paste(255, (left, top, size[0], bot))
            glow = Image.composite(glow, keep, keep)
        region.paste(LAVENDER + (255,), (0, 0, *size), glow)
    region.paste(layer, (0, 0), outer)
    cv.img.paste(region, (ox, oy))
    cv.d = ImageDraw.Draw(cv.img)
    # 字色：字形正下方的胶囊像素实测（先把字画成遮罩），ink → 正文白 → 深色，取第一个 ≥ 4.5 的（都不够取最好的）
    glyph = Image.new("L", size, 0)
    gd = ImageDraw.Draw(glyph)
    for cy, ln in zip(cys, lay["lines"]):
        if lay["face"]:
            lay["face"].draw(x - ox / k, cy - oy / k, ln, u, 255, d=gd)
        else:
            cv.ty.draw(gd, x - ox / k, cy - oy / k, ln, u, 255)
    under = layer.convert("RGBA")
    under.putalpha(glyph.point(lambda v: 255 if v >= 64 else 0))
    under = [col[:3] for _n, col in under.getcolors(size[0] * size[1]) or [] if col[3]]
    lum = [V.luminance(col) for col in under] or [V.luminance(tok["enamel"])]
    ext = [min(lum), max(lum)]

    def worst(fill) -> float:
        lf = V.luminance(fill)
        return min((max(lf, lv) + .05) / (min(lf, lv) + .05) for lv in ext)
    fill = next((col for col in (tok["ink"], TEXT_HI, DEEP) if worst(col) >= NEED), None) or max((tok["ink"], TEXT_HI, DEEP), key=worst)
    for cy, ln in zip(cys, lay["lines"]):
        if lay["face"]:
            lay["face"].draw(x, cy, ln, u, fill)
        else:
            cv.text(x, cy, ln, u, fill)
    return worst(fill)


# ---------------------------------------------------------------- 整卡皮肤
class Skin:
    """一次出卡用的皮肤（charts 的 ground / frame 钩子）。本身不存状态：输赢每次按 lost(cv.head) 现算，色带色记在 cv.skin。"""

    def __init__(self, tid: str, emblem_slot=None):
        self.tid = tid
        self.tier = V.TITLES[tid].tier
        self.emblem_slot = emblem_slot               # ③ 期：织唛左侧的纹章方垫（callable(cv, x0, y0, x1, y1)）；None = 不留

    def ground(self, cv, rows, head) -> None:
        """页眉布：画布刚建好、什么都还没画时铺。"""
        lose = lost(head)
        band = _mix(NAVY, tokens(self.tid, lose)["enamel"], HEAD["mix_lose" if lose else "mix"])
        cv.skin = {"lose": lose, "band": band}
        cv.rect(0, 0, cv.w, HEAD["h"], band)

    def frame(self, cv, w, h, cut) -> None:
        """接缝 + 滚边 + 织唛 + 细边：卡已定高、导出前画。输赢按 head 现算（不依赖 ground 留下的状态）。"""
        tok = tokens(self.tid, lost(getattr(cv, "head", None) or {}))
        metal = self.tier in METAL_TIERS
        _seam(cv, tok, metal)
        _tag(cv, self.tid, tok, charts.S["wide"]["margin"][1], self.emblem_slot, metal)
        if metal:                                     # 细边最后画：签的顶边收进金属边下面，像缝在卡边里
            _metal(cv, w, h, cut)
        cv.line_blend = HEAD["h"] + HEAD["seam"] + HEAD["piping"]       # charts._framed：页眉这一段的外框明线真半透明


def _seam(cv, tok: dict, metal: bool) -> None:
    """页眉底边的 accent 接缝，在结果字标下方断开（字标的实际墨迹左右 = cv.mark_span，charts._card_wide 记的）。
    铂金及以上在接缝下面多一道冷银滚边（同样断开）。"""
    H, sw, gap = HEAD["h"], HEAD["seam"], HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    spans = [(0, a - gap), (b + gap, cv.w)]
    for x0, x1 in spans:
        if x1 > x0:
            cv.rect(x0, H, x1, H + sw, tok["accent"])
            if metal:
                cv.rect(x0, H + sw, x1, H + sw + HEAD["piping"], METAL["hi"])


def _tag(cv, tid: str, tok: dict, x1: float, emblem_slot, metal: bool = False) -> None:
    """织唛：从卡片顶缝垂下来的一枚签（顶边贴着卡边、顶上一道针脚把它缝在页眉上，右下角折起一小角），右对齐到 x1。
    签底 = enamel 压暗，字 = ink（族字体，缺字退正文字体），1u 描边：黑铁 accent，铂金及以上冷银（上亮下暗）。"""
    name = _title_name(tid, getattr(cv, "lang", "zh"))
    u, th, pad, sw = TAG["u"], TAG["h"], TAG["pad"], TAG["stroke"]
    face = _face_for(cv, tid, name, 1)
    tw = (face or cv.ty).width(name, u)
    slot = TAG["slot"] if emblem_slot else 0
    x0 = x1 - slot - pad - tw - pad
    body = _mix(DEEP, tok["enamel"], TAG["face"])
    f = TAG["fold"]
    outline = [(x0, 0), (x1, 0), (x1, th - f), (x1 - f, th), (x0, th)]
    edge = METAL["hi"] if metal else tok["accent"]
    cv.poly(outline, fill=edge)
    cv.poly([(x0 + sw, 0), (x1 - sw, 0), (x1 - sw, th - f - sw * .4), (x1 - f - sw * .4, th - sw), (x0 + sw, th - sw)], fill=body)
    if metal:                                         # 冷银边下半段压暗一档：上亮下暗，和整卡细边同一套金属
        lo = th * .55
        cv.rect(x0, lo, x0 + sw, th, METAL["lo"])
        cv.poly([(x1 - sw, lo), (x1, lo), (x1, th - f), (x1 - f, th), (x0, th), (x0, th - sw), (x1 - f - sw * .4, th - sw),
                 (x1 - sw, th - f - sw * .4)], fill=METAL["lo"])
    # 折角：右下角折起来的一小片（签的背面翻上来，比签面亮一点），斜边一道描边色
    cv.poly([(x1 - f, th), (x1, th - f), (x1 - f, th - f)], fill=_mix(body, edge, TAG["fold_mix"]))
    cv.line(x1 - f, th, x1, th - f, METAL["lo"] if metal else tok["accent"], sw)
    sy, sw2, dash = TAG["stitch"]                    # 针脚：签顶上一道虚线，把签缝在页眉上
    cv.line(x0 + pad * .5, sy, x1 - pad * .5, sy, _mix(body, tok["ink"], TAG["stitch_a"]), sw2, dash=dash)
    if emblem_slot:
        emblem_slot(cv, x0 + sw, sy + sw2, x0 + slot, th - sw)
    tx, cy = x0 + slot + pad, (sy + sw2 + th - sw) / 2
    if face:
        face.draw(tx, cy, name, u, tok["ink"])
    else:
        cv.text(tx, cy, name, u, tok["ink"])
    cv.skin_tag = {"box": (x0, 0, x1, th), "face": body, "ink": tok["ink"], "u": u}


def _title_name(tid: str, lang: str) -> str:
    from . import fame_catalog as F
    return F.BY_ID[tid]["zh" if lang == "zh" else "en"]


def _metal(cv, w: float, h: float, cut: float) -> None:
    """铂金细边：沿外框剪口轮廓、画在轮廓里面的 1.5u 环（外轮廓 = charts 的剪口多边形，内轮廓逐边内缩 1.5u；45° 剪口的内缩顶点
    按 d·(√2 − 1) 推出），颜色上亮下暗两段。只在四条边和剪口附近的小块里贴，不建整张图大小的遮罩。"""
    from PIL import Image, ImageDraw
    k, d = cv.k, METAL["w"]
    e = d * (math.sqrt(2) - 1)
    outer = [(0, 0), (w - cut, 0), (w, cut), (w, h), (0, h)]
    inner = [(d, d), (w - cut - e, d), (w - d, cut + e), (w - d, h - d), (d, h - d)]
    W, H = round(w * k), round(h * k)
    m = math.ceil((d + 1) * k)
    mc = math.ceil((cut + d + 1) * k)
    boxes = [(0, 0, m, H), (W - m, 0, W, H), (0, 0, W, m), (0, H - m, W, H), (W - mc, 0, W, mc)]     # 左右上下四条 + 剪口
    col = _ramp([METAL["hi"], METAL["lo"]], H)
    for bx in boxes:
        bw_, bh_ = bx[2] - bx[0], bx[3] - bx[1]
        ring = Image.new("L", (bw_, bh_), 0)
        dr = ImageDraw.Draw(ring)
        dr.polygon([(x * k - bx[0], y * k - bx[1]) for x, y in outer], fill=255)
        dr.polygon([(x * k - bx[0], y * k - bx[1]) for x, y in inner], fill=0)
        cv.img.paste(col.crop((0, bx[1], 1, bx[3])).resize((bw_, bh_)), bx[:2], ring)
    cv.d = ImageDraw.Draw(cv.img)
