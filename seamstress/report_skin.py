"""名人堂分层战报 ② 期：黑铁 / 铂金整卡皮肤 + 四档称号胶囊（hof-report-skins/PLAN.md §11–§15，phase2/BRIEF.md）。

只读 title_visual（三色 token = enamel / accent / ink）；所有尺寸是 charts 的 u（逻辑像素，导出 ×3）。画四样东西：
- 页眉布（y < 45u）：enamel 和卡底平涂混合，底边一道 2u accent 接缝，接缝在结果字标下方断开。
- 织唛（右上角）：「我」装备的称号名，族字体，enamel 压暗的签底 + 1u accent 描边。纹章方垫这一期不画（emblem_slot）。
- 四档胶囊：每行「本局称号」文字的外框，形状跟这位玩家装备的称号档位（SHARED-DATA §4），没装备的行保持纯文字。
- 铂金细边：沿卡片剪口轮廓、画在轮廓里面的 1.5u 冷银金属边（上亮下暗）。黑铁没有。

挂法：`charts.render_card(..., skin=skin_for(rows))`（按次传入，不改全局 charts.SKIN）；胶囊由 charts._rows_rift 在带 `fame`
的行上调用 `layout()` / `capsule()`。整卡装饰只画在页眉和外框上，不压任何选手行（PLAN §14）。钻石 / 宗师的整卡皮肤是 ③ 期，
在那之前按铂金画（页眉布 + 织唛 + 金属细边）；胶囊四档都画。负场三色去饱和（title_visual.colors(lose=True)）。
只用 Pillow（CI 不装 numpy）。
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
HEAD = {"h": 45, "L": .315, "C": .065, "L_lose": .29, "C_lose": .025, "seam": 2, "gap": 3}   # 页眉布 = 称号色相上的固定 OKLCH 明度 / 彩度，不随底色漂     # gap = 接缝在字标两侧多让出的 u

# ---------------------------------------------------------------- 织唛
TAG = {"u": 14, "h": 18, "top": 2, "pad": 7, "right": 14, "stroke": 1, "face": .70, "slot": 18.5}   # face = enamel 占比（其余是 DEEP）

# ---------------------------------------------------------------- 铂金细边
METAL = {"w": 1.5, "hi": (0xD9, 0xE1, 0xEA), "lo": (0x8E, 0x9A, 0xA8)}
METAL_TIERS = ("T2", "T1", "T0")                    # 钻石 / 宗师的整卡皮肤 ③ 期再做，先按铂金

# ---------------------------------------------------------------- 胶囊（SHARED-DATA §4；u = 当前字号）
CAP = {"h": 1.52, "pad": .46, "cut": .3, "bw": .09, "bw_min": 1.2 / charts.SCALE, "hair": 2.6, "hair_a": .18,
       "point": .62, "tab": .3, "tab_w": .16, "glow_blur": .22, "glow_a": 44, "half2": .66, "bl": .7}
# 面（竖向三段，各是 (底, enamel 占比)）、边（斜向两端）、外辉；None = 没有
FACE = {"T3": ((STEEL, 0),),
        "T2": ((NAVY, .34), (NAVY, .22), (DEEP, .20)),
        "T1": ((NAVY, .40), (DEEP, .26), (DEEP, .18)),
        "T0": ((DEEP, .22), (DEEP, .14), (DEEP, .10))}
SHAPE = {"T3": ("tr",), "T2": ("tr", "bl"), "T1": ("pt",), "T0": ("pt", "tab")}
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

    def draw(self, x: float, cy: float, s: str, u: float, fill) -> None:
        """y = 墨迹垂直中心：按「国」的墨迹框对中（同一款字体所有行同一条基线）。"""
        f = self.font(u)
        _l, t, _r, b = f.getbbox("国", anchor="ls")
        self.cv.d.text((x * self.cv.k, cy * self.cv.k - (t + b) / 2), s, font=f, fill=fill, anchor="ls")


def _face_for(cv, tid: str, s: str, scale: float | None = None) -> _Face | None:
    """scale = None：「我」那一行的胶囊（按族放大）；织唛按 1。"""
    path = family_font(tid)
    if not path or any(cv.ty.missing(path, ch) for ch in str(s)):
        return None
    return _Face(cv, path, ME_SCALE[V.FONT[V.TITLES[tid].family]] if scale is None else scale)


# ---------------------------------------------------------------- 胶囊
def layout(cv, tid: str, title: str, u: float, maxw: float, me: bool) -> dict | None:
    """排胶囊里的字：一行放得下就一行，否则按 charts._wrap2 折两行。返回 {"lines", "w", "face", "left", "right", "tier"}；
    left / right = 胶囊比文字多出的左右宽度（u），调用方据此让开英雄名。「我」那一行用族字体（缺字退正文字体）。
    不认识的称号 id（新版本的称号传到旧客户端）→ None，这一行照旧画纯文字。"""
    if tid not in V.TITLES:
        return None
    tier = V.TITLES[tid].tier
    face = _face_for(cv, tid, title) if me else None
    meas = face or cv.ty
    lines = charts._wrap2(meas, title, u, maxw)
    w = max(meas.width(ln, u) for ln in lines)
    h = u * CAP["h"]
    half = h / 2 if len(lines) == 1 else u * CAP["half2"]
    q = _point(tier, half)
    pad = u * CAP["pad"]
    return {"lines": lines, "w": w, "face": face, "tier": tier, "tid": tid, "u": u, "half": half,
            "left": pad + q + (u * CAP["tab"] if "tab" in SHAPE[tier] else 0), "right": pad + q}


def _point(tier: str, half: float) -> float:
    """尖头档（钻石 / 宗师）的尖长 = .62 × 半高；其余 0。"""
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
    """等距色标 → 1 × n 的竖向色带（RGB）。"""
    from PIL import Image
    col = Image.new("RGB", (1, max(1, n)))
    seg = len(stops) - 1
    col.putdata([stops[0] if seg == 0 else _mix(stops[min(seg - 1, int(t))], stops[min(seg - 1, int(t)) + 1], t - min(seg - 1, int(t)))
                 for t in (i / max(1, n - 1) * seg for i in range(max(1, n)))])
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
    e0, e1 = {"T3": (_mix(a, WHITE, .15), _mix(a, NAVY, .25)), "T2": (_mix(a, WHITE, .6), _mix(a, NAVY, .3)),
              "T1": (_mix(a, WHITE, .7), a)}[tier]
    gx = Image.linear_gradient("L").transpose(Image.Transpose.TRANSPOSE).resize((w, h))
    gy = Image.linear_gradient("L").resize((w, h))
    t = Image.blend(gx, gy, .6)                        # 左上亮 → 右下暗：t = .4·x + .6·y
    return Image.composite(Image.new("RGB", (w, h), e1), Image.new("RGB", (w, h), e0), t), face


def capsule(cv, lay: dict, x: float, cys: list, lose: bool) -> float:
    """在 (x = 文字左缘, cys = 每行墨迹中心) 画胶囊和字。返回字对面的实测最差对比度（量的是字底下胶囊面的真实像素）。"""
    from PIL import Image, ImageDraw, ImageFilter
    k, u, tier = cv.k, lay["u"], lay["tier"]
    tok = tokens(lay["tid"], lose)
    X0, X1 = x - lay["left"], x + lay["w"] + lay["right"]
    Y0, Y1 = cys[0] - lay["half"], cys[-1] + lay["half"]
    c = u * CAP["h"] * CAP["cut"]
    bw = max(CAP["bw_min"], u * CAP["bw"])
    g = math.ceil(u) if tier in ("T1", "T0") else 1   # 外辉留边
    ox, oy = math.floor((X0 - g) * k), math.floor((Y0 - g) * k)
    size = (math.ceil((X1 + g) * k) - ox, math.ceil((Y1 + g) * k) - oy)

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
    if tier == "T0":                                  # 宗师侧标：面里左侧一根竖向棱彩短条
        tx = round((X0 + bw * 2.2 + _point(tier, lay["half"])) * k) - ox
        strip = _ramp(list(PRISM[::-1]), size[1]).resize((max(1, round(u * CAP["tab_w"] * k)), size[1]))
        layer.paste(strip, (tx, 0), inner.crop((tx, 0, tx + strip.width, size[1])))
    hair = mask(bw * CAP["hair"], line=.3)
    hair.paste(0, (0, 0, *size), Image.eval(inner, lambda v: 255 - v))
    layer.paste(WHITE, (0, 0, *size), hair.point(lambda v: round(v * CAP["hair_a"])))
    region = cv.img.crop((ox, oy, ox + size[0], oy + size[1]))
    if tier in ("T1", "T0"):                          # 外辉：钻石 accent、宗师薰衣草，很克制
        glow = outer.filter(ImageFilter.GaussianBlur(u * CAP["glow_blur"] * k)).point(lambda v: v * CAP["glow_a"] // 255)
        region.paste((tok["accent"] if tier == "T1" else LAVENDER) + (255,), (0, 0, *size), glow)
    region.paste(layer, (0, 0), outer)
    cv.img.paste(region, (ox, oy))
    cv.d = ImageDraw.Draw(cv.img)
    # 字色：字底下的面实测，ink → 正文白 → 深色，取第一个 ≥ 4.5 的（都不够取最好的）
    under = []
    for cy, ln in zip(cys, lay["lines"]):
        w = (lay["face"] or cv.ty).width(ln, u)
        box = (round(x * k) - ox, round((cy - u * .5) * k) - oy, round((x + w) * k) - ox, round((cy + u * .5) * k) - oy)
        under += [col for _n, col in layer.crop(box).getcolors(max(1, (box[2] - box[0]) * (box[3] - box[1]))) or []]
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
    """一次出卡用的皮肤（charts 的 ground / frame 钩子）。本身不存状态：这一张卡的负场、色带色记在画布上（cv.skin）。"""

    def __init__(self, tid: str, emblem_slot=None):
        self.tid = tid
        self.tier = V.TITLES[tid].tier
        self.emblem_slot = emblem_slot               # ③ 期：织唛左侧的纹章方垫（callable(cv, x0, y0, x1, y1)）；None = 不留

    def ground(self, cv, rows, head) -> None:
        lose = lost(head)
        tok = tokens(self.tid, lose)
        L, C = (HEAD["L_lose"], HEAD["C_lose"]) if lose else (HEAD["L"], HEAD["C"])
        band = charts._rgb(V.oklch(L, C, V.HUES[self.tid]))
        cv.skin = {"lose": lose, "band": band}
        H, sw = HEAD["h"], HEAD["seam"]
        cv.rect(0, 0, cv.w, H, band)
        a, b = _mark_span(cv, head)
        cv.rect(0, H, a - HEAD["gap"], H + sw, tok["accent"])
        cv.rect(b + HEAD["gap"], H, cv.w, H + sw, tok["accent"])

    def frame(self, cv, w, h, cut) -> None:
        lose = getattr(cv, "skin", {}).get("lose", False)
        tok = tokens(self.tid, lose)
        if self.tier in METAL_TIERS:
            _metal(cv, w, h, cut)
        _tag(cv, self.tid, tok, w - cut - TAG["right"], self.emblem_slot)


def _mark_span(cv, head: dict) -> tuple:
    """结果字标的左右（u），在字标画出来之前按字形框估：胜 / 负是 charts.mark_layers 的加粗 + 描边 + 劈口错位，其余是平涂展示字。"""
    wide = charts.S["wide"]
    x, lg = wide["margin"][0], wide["lg"]
    lang = getattr(cv, "lang", "zh")
    word = charts._result_word(head, lang)
    path = charts.font_path("display", 400)
    if head.get("result") in ("win", "lose") and path:
        M = charts.MARK
        px = round(lg * M["size"] * cv.k)
        mu = px / 30
        l, _t, r, _b = cv.ty.font(path, px / cv.k).getbbox(word)
        grow = max(1, int(M["bold"] * mu)) + max(2, int(M["outline"] * mu))
        return x, x + (r - l + 2 * grow + (M["cut"]["off"][0] * mu if head["result"] == "win" else 0)) / cv.k
    return x, x + cv.ty.width(word, lg, "display", ls=1)


def _tag(cv, tid: str, tok: dict, x1: float, emblem_slot) -> None:
    """织唛：从顶边垂下来的一枚签，右对齐到 x1。签底 = enamel 压暗，字 = ink（族字体，缺字退正文字体），1u accent 描边。"""
    name = _title_name(tid, getattr(cv, "lang", "zh"))
    u, th, pad, sw = TAG["u"], TAG["h"], TAG["pad"], TAG["stroke"]
    face = _face_for(cv, tid, name, 1)
    tw = (face or cv.ty).width(name, u)
    slot = TAG["slot"] if emblem_slot else 0
    x0 = x1 - slot - pad - tw - pad
    body = _mix(DEEP, tok["enamel"], TAG["face"])
    y0 = TAG["top"]                                    # 离开卡边：整枚签完整可见，四边都有描边，不被外框线切
    cv.rect(x0, y0, x1, y0 + th, tok["accent"])
    cv.rect(x0 + sw, y0 + sw, x1 - sw, y0 + th - sw, body)
    if emblem_slot:
        emblem_slot(cv, x0 + sw, y0 + sw, x0 + slot, y0 + th - sw)
    tx, cy = x0 + slot + pad, y0 + th / 2
    if face:
        face.draw(tx, cy, name, u, tok["ink"])
    else:
        cv.text(tx, cy, name, u, tok["ink"])
    cv.skin_tag = {"box": (x0, y0, x1, y0 + th), "face": body, "ink": tok["ink"]}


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
