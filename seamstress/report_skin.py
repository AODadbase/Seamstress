"""名人堂分层战报 ② 期：铂金整卡皮肤 + 四档称号胶囊（hof-report-skins/PLAN.md §11–§15，phase2/BRIEF.md、REVIEW.md，
TIER-PERKS-1218.md）。

只读 title_visual（三色 token = enamel / accent / ink）；所有尺寸是 charts 的 u（逻辑像素，导出 ×3）。
- **画布归属**（第 3 轮，PM 2026-12-19）：整卡皮肤只给本队第一名（胜 = MVP / 负 = SVP），而且他装备的称号是铂金及以上
  （SKIN_TIERS）。第一名是黑铁 / 没装备 / 不认识的称号 → 默认卡；画布不往下传给第二名。黑铁只有胶囊。
- 页眉布（y < 45u）：enamel 和卡底平涂混合（胜 .40 / 负 .30），上面织一层**家族布纹**（CLOTH：锋刃斜纹、集结人字纹……，
  程序生成、静态、按家族缓存遮罩），布纹按字形挖空（字标、信息条、全队一句话周围 1u 内不织），底边 2u accent 接缝在字标
  下方断开，接缝下 1u 冷银滚边。
- 织唛：画布主人装备的称号名（族字体 15u，签高 20u），**缝在信息条右边**、和信息条同一中线，两端折边各一道竖向针脚；
  信息条整体左移让出签宽 + TAG["gap"]（ground 记 cv.meta_reserve，charts 读）。和信息条墨迹的间距 ≥ 6u（有测试）。
- 四档胶囊：每行「本局称号」文字的外框，形状跟这位玩家装备的称号档位（SHARED-DATA §4），没装备的行保持纯文字。
- 铂金细边：沿卡片剪口轮廓、画在轮廓里面的 1.5u 冷银金属边（上亮下暗）。

挂法：`charts.render_card(..., skin=skin_for(rows) or False)`（按次传入，不改全局 charts.SKIN）。ground 铺页眉布并量织唛宽；
布纹、接缝、滚边、织唛、细边都在 frame 里画（字标的位置从画布上读 cv.mark_span）。ground 出错 → 这张卡整张不带皮（frame 也
不调）；frame 出错 → 不带皮重画。胶囊由 charts._rows_rift 在带 `fame` 的行上调用 `layout()` / `capsule()`，和整卡皮肤无关。
整卡装饰只画在页眉和外框上，不压任何选手行（PLAN §14）。钻石 / 宗师的整卡皮肤是 ③ 期，在那之前按铂金画；胶囊四档都画。
负场三色去饱和（title_visual.colors(lose=True)），输赢一律按 lost(head) 判断。只用 Pillow（CI 不装 numpy）。
"""
from __future__ import annotations

import functools
import itertools
import logging
import math
import os

from . import charts, title_visual as V

log = logging.getLogger(__name__)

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
HEAD = {"h": 45, "mix": .40, "mix_lose": .30, "seam": 2, "gap": 3, "piping": 1}   # gap = 接缝在字标两侧多让出的 u；piping = 滚边


def head_h(cv=None):
    """这张卡的页眉高（u）。版式可以在画布上另给：cv.head_h（[refresh r3] 拼旗的刊头是 96u）；没给 = HEAD["h"]（原值、原类型）。
    按画布读、不改全局——线上 4 线程同时出图，改 HEAD / core.H0 会串到别的卡上。"""
    v = getattr(cv, "head_h", None) if cv is not None else None
    return HEAD["h"] if v is None else v

# ---------------------------------------------------------------- 织唛（缝在信息条右边的一枚签）
# u / h = 字号 / 签高；pad = 字到折边的留白；end = 两端折边宽（折进去的那一截，里面走一道竖针脚）；gap = 签左缘到信息条右缘
# （信息条整体左移让出来；墨迹间距实测 ≥ 6u）；face = 签底里 enamel 的占比（其余 DEEP）；stitch = 针脚线宽、针距（针 / 空）；
# shadow = 签下沿压在布上的一道影（u、DEEP 占比）；slot = ③ 期纹章方垫的宽度
TAG = {"u": 15, "h": 20, "pad": 6, "end": 3.2, "gap": 10, "stroke": 1, "face": .70, "stitch": (.7, (1.6, 1.2)), "stitch_a": .55,
       "fold": .22, "shadow": (1.0, .45), "slot": 18.5}

# ---------------------------------------------------------------- 铂金：细边 / 滚边 / 签边（冷白金属，不发光）
METAL = {"w": 1.5, "hi": (0xD9, 0xE1, 0xEA), "lo": (0x8E, 0x9A, 0xA8)}
SKIN_TIERS = ("T2", "T1", "T0")                     # 画布交给第一名的门槛：铂金及以上（黑铁只有胶囊）；钻石 / 宗师 ③ 期另画，先按铂金
METAL_TIERS = SKIN_TIERS                            # 旧名字（测试 / 出图脚本在用）

# ---------------------------------------------------------------- 胶囊（SHARED-DATA §4；u = 当前字号）
# h = 一行胶囊高；pad = 字到边的横向留白；cut = 切角（× 高）；bw = 边宽（不小于 bw_min）；hair / hair_a = 内细线的内缩（× bw）和
# 白色不透明度（只给黑铁 / 铂金）；point = 尖头长（× 半高）；half2 = 两行胶囊的半行高（× u，压小是为了离短评远一点）；
# half2_max / ink_gap = 两行胶囊按字形让位的上限（× u，再大就挤到短评）和字形墨迹到内边的留白（× u）；
# u2 = 两行时字号缩到多少（× u）：胶囊外形照原字号算（不长高、不挤短评），字小一号，上下左右才有气口（PM 12-27：两行英文贴边）；
# bl = 铂金左下切角相对右上的比例；glow_* = 宗师外辉（模糊半径 × u、不透明度、留边 × u）
CAP = {"h": 1.52, "pad": .46, "cut": .3, "bw": .09, "bw_min": 1.2 / charts.SCALE, "hair": 2.6, "hair_a": .18,
       "point": .62, "half2": .60, "half2_max": .70, "ink_gap": .04, "u2": .88, "bl": .7, "glow_blur": .22, "glow_a": 44, "glow_pad": 1.0}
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


def owner_row(rows: list) -> dict | None:
    """画布归属：本队第一名（行已按队内显示顺序排好；斗魂 = 我方小队）。没计分的不算。"""
    return next((r for r in rows if r.get("mine", True) and r.get("scored")), None)


def skin_for(rows: list) -> "Skin | None":
    """整卡皮肤给本队第一名，且他装备的称号 ≥ 铂金（SKIN_TIERS）；否则 None（默认卡，逐字节不变）。
    第一名是黑铁 / 没装备时不往下找第二名（TIER-PERKS-1218：避免「这是谁的皮」说不清）。"""
    r = owner_row(rows)
    tid = r.get("fame") if r else None
    return Skin(tid) if tid in V.TITLES and V.TITLES[tid].tier in SKIN_TIERS else None


# ---------------------------------------------------------------- 线上整卡 = r13 拼旗（战报 UI 翻新，George 12-30 定稿）
# 真实发出去的卡（postgame.card_bundle → Discord / 云端机器人；称号详情页的试穿预览同一条路）都从 card_skin 拿皮肤：
# FlagSkin(skin_for(rows), *FLAG_ARGS)，原来的名人堂皮肤（铂金及以上第一名）当 inner 套在拼旗里。拼旗只接 Discord 横版
# 维度条卡；竖版 / 斗魂 / 本机小窗 / 出错 / 超高由 report_flag.card 退回 inner（= 原来的卡）。
# 运维开关（环境变量，出卡时现读；整个进程生效，给运维回滚用，不是按请求的开关）：
# - SEAMSTRESS_REPORT_FLAG=0 / off / false / no = 整卡回滚：card_skin 就是 skin_for，雷达也回到轮换（charts.radar_spin），
#   card_bundle 的 PNG 和 GIF 和 main 逐字节相同（test_report_prod_flag.MAIN_BUNDLE）。只要设这一个。
# - SEAMSTRESS_RADAR_SPIN=1 / on / true / yes = 只回滚雷达（叠放 → 轮换），拼旗卡照旧。
# 代码里的常量：FLAG_CARD = False 只关拼旗（雷达看 charts.RADAR_SPIN），给测试和本地对照用。
FLAG_CARD = True
FLAG_ENV = charts.REPORT_FLAG_ENV               # "SEAMSTRESS_REPORT_FLAG"
FLAG_ARGS = ("r8", "A", "game", "r13")


def flag_on() -> bool:
    """线上整卡用不用 r13 拼旗：模块常量开着，并且环境变量没有关掉它。"""
    if charts.env_switch(FLAG_ENV) is False:
        return False
    return bool(FLAG_CARD)


def card_skin(rows: list):
    """线上整卡用的皮肤（传给 charts.render_card(..., skin=card_skin(rows) or False)）。开关关着 → skin_for(rows)（原来的卡）；
    开着 → FlagSkin(skin_for(rows), "r8", "A", "game", "r13")。拼旗模块导不进来（没装 Pillow）→ 原来的皮肤。"""
    inner = skin_for(rows)
    if not flag_on():
        return inner
    try:
        from . import report_flag
    except ImportError:
        return inner
    return report_flag.FlagSkin(inner, *FLAG_ARGS)


_FAMILY_WARNED: set = set()                      # 已经记过缺失的族字体文件


def family_font(tid: str) -> str | None:
    """这个称号族的字体文件；文件不在（打包漏了）→ None，调用方退回正文字体，每个文件记一次 warning（HARDENING F6）。"""
    p = os.path.join(charts.font_dir(), FAMILY_FONT[V.FONT[V.TITLES[tid].family]])
    if os.path.exists(p):
        return p
    if p not in _FAMILY_WARNED:
        _FAMILY_WARNED.add(p)
        log.warning("称号族字体缺失（%s），这一族的称号名 / 胶囊按正文字体画", p)
    return None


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
def layout(cv, tid: str, title: str, u: float, maxw: float, me: bool, motif: bool = False) -> dict | None:
    """排胶囊里的字：一行放得下就一行，否则按 charts._wrap2 折两行（第二行放不下末尾 …）。
    返回 {"lines", "w", "face", "tier", "half", "up", "down", "left", "right"}：up / down = 胶囊上下沿离首 / 末行墨迹中心
    多远；left / right = 胶囊比文字多出的左右宽度（u），调用方据此决定胶囊放在哪（英雄名优先，见 charts._rows_rift）。「我」那一行用族字体（缺字退正文字体）。
    不认识的称号 id（新版本的称号传到旧客户端）→ None，这一行照旧画纯文字。
    motif（③a 期，只有 Discord 横版整卡传 True）：试点钻石称号的胶囊在尖角里加本称号的小母题（report_diamond.capsule_motif）。"""
    if tid not in V.TITLES:
        return None
    tier = V.TITLES[tid].tier
    face = _face_for(cv, tid, title) if me else None
    meas = face or cv.ty
    u0 = u
    lines = charts._wrap2(meas, title, u, maxw)
    if len(lines) > 1:                                # 两行：折法不变、字小一号（外形仍按原字号 u0 算，见 CAP["u2"]）
        u = u0 * CAP["u2"]
    w = max(meas.width(ln, u) for ln in lines)
    if len(lines) == 1:
        up = down = u * CAP["h"] / 2
    else:                                             # 两行：半行高压到 half2；字形（英文降部 p / g / y）要更多就让到 half2_max 为止
        room = max(CAP["bw_min"], u0 * CAP["bw"]) + u0 * CAP["ink_gap"]
        lo, hi = u0 * CAP["half2"], u0 * CAP["half2_max"]
        up = min(hi, max(lo, -_ink(cv, face, lines[0], u)[0] + room))
        down = min(hi, max(lo, _ink(cv, face, lines[-1], u)[1] + room))
    half = max(up, down)
    q = _point(tier, half)
    pad = u0 * CAP["pad"]
    punch = bool(motif and tier == "T2" and _base(tid))      # 铂金基座：胶囊两端的家族冲孔（两端各多留一点）
    pl = pr = 0.0
    if punch:
        from . import report_diamond
        pl, pr = report_diamond.punch_pad(tid)
    return {"lines": lines, "w": w, "face": face, "tier": tier, "tid": tid, "u": u, "u0": u0, "half": half, "up": up, "down": down,
            "left": pad + q + pl, "right": pad + q + pr, "motif": bool(motif and tier == "T1" and _pilot(tid)), "punch": punch}


def _pilot(tid: str) -> bool:
    """这个称号现在画不画钻石层（胶囊母题 / 行装饰 / 画布 / 标志性瞬间）：是 ③a 期的试点称号，并且开关开着
    （report_diamond.enabled()，默认关）。钻石模块导不进来 → 不画（退回铂金画法）。"""
    pkg = charts._diamond_pkg()                           # 导不进来：只在第一次记一条 warning（charts._diamond_pkg）
    return bool(pkg) and pkg.enabled() and tid in pkg.PILOT


def _base(tid: str) -> bool:
    """这个称号现在画不画铂金基座的两个家族件（胶囊冲孔 / 左页边的家族边带）：登记在 report_diamond.PLATINUM，并且同一个
    开关开着。模块导不进来 → 不画。"""
    pkg = charts._diamond_pkg()
    return bool(pkg) and pkg.enabled() and tid in pkg.PLATINUM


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
    us = lay.get("u0", u)                             # 外形（切角、边宽）按原字号：两行时字小一号，胶囊不跟着变
    tok = tokens(lay["tid"], lose)
    X0, X1 = x - lay["left"], x + lay["w"] + lay["right"]
    Y0, Y1 = cys[0] - lay["up"], cys[-1] + lay["down"]
    c = us * CAP["h"] * CAP["cut"]
    bw = max(CAP["bw_min"], us * CAP["bw"])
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
    if lay.get("motif"):                              # 钻石试点：尖角里的小母题（画在胶囊轮廓之内，出错由 charts._capsule 整枚回滚）
        from . import report_diamond
        report_diamond.capsule_motif(cv, lay, X0, Y0, X1, Y1, tok)
    if lay.get("punch"):                              # 铂金基座：家族冲孔（孔里露出行底；出错同样整枚回滚）
        from . import report_diamond
        report_diamond.capsule_punch(cv, lay, X0, Y0, X1, Y1, tok, lose)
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
    shapes = getattr(cv, "cap_shapes", None)
    if isinstance(shapes, list):                      # 整卡自己画的画布（宗师）要按胶囊的真实外形 / 字形重新上色：只在它要的时候记
        shapes.append({"at": (ox, oy), "outer": outer, "glyph": glyph})
    return worst(fill)


# ---------------------------------------------------------------- 家族布纹（页眉布上织的一层，程序生成、静态）
# 每个家族一种织物，和家族调性对应（REVIEW 第 3 轮）。图元按 u 画在 2 倍超采样上再 BOX 缩回画布分辨率；遮罩按
# （家族, 宽, 高, 分辨率）缓存，一个进程每个家族只算一次，之后每张卡只做两次贴色（布纹_hi / 布纹_lo）。
# hi = 纱线高光（混 accent），lo = 织物阴影（混 DEEP）；amt = (hi 占比, lo 占比)，负场再乘 CLOTH_LOSE。
# 布纹按字形挖空：页眉里已经画了东西（字标、信息条、全队一句话）的像素和它们外扩 CLOTH_HALO u 内都不织（特效同规则）。
CLOTH = {
    "blade":    ("斜纹", (.12, .30)),       # 锋刃：45° 右上斜纹，一刀一刀的方向感
    "rally":    ("人字纹", (.13, .32)),     # 集结：人字形一列列并排，像队列
    "epic":     ("菱格提花", (.12, .36)),   # 史诗：菱格 + 格心小菱，像织锦的大纹样
    "ward":     ("绗缝格", (.16, .36)),     # 守护：斜方格绗缝（棉甲 / 被面），缝线压出鼓起的格
    "fortune":  ("细条纹", (.12, .30)),     # 财运：银行家西装的细条纹 + 粉笔暗双线
    "bond":     ("格纹", (.12, .26)),       # 羁绊：苏格兰格纹（一族一格），横竖带交叠
    "arcane":   ("水波纹", (.13, .32)),     # 奥术：水洗绸的云水纹，慢波起伏
    "stitch":   ("刺子绣", (.14, .30)),     # 缝纫：十字刺子绣，格点上一针横一针竖
    "hallowed": ("网眼", (.12, .34)),       # 圣洁：错位小网眼（蕾丝的底），清
    "weave":    ("方平", (.10, .24)),       # 编织：方平组织，横竖三纱一块交替
}
CLOTH_LOSE = .8
CLOTH_HALO = 1.0
CLOTH_SS = 2


def _bar(d, x0, y0, x1, y1, w, s, fill=255) -> None:
    """一段宽 w（u）的直线（多边形，平头）。s = 每 u 像素数。"""
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n * w / 2, dx / n * w / 2
    d.polygon([((x0 + nx) * s, (y0 + ny) * s), ((x1 + nx) * s, (y1 + ny) * s), ((x1 - nx) * s, (y1 - ny) * s),
               ((x0 - nx) * s, (y0 - ny) * s)], fill=fill)


def _dash(d, x0, y0, x1, y1, w, on, off, s) -> None:
    n = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / n, (y1 - y0) / n
    t = 0.0
    while t < n:
        e = min(n, t + on)
        _bar(d, x0 + ux * t, y0 + uy * t, x0 + ux * e, y0 + uy * e, w, s)
        t += on + off


def _twill(hi, lo, W, H, s):
    """斜纹：45° 右上斜的纱，周期 4u；每根纱下侧贴一道细阴影（3/1 斜纹的沟）。"""
    c = -H
    while c < W + H:
        _bar(hi, c, H, c + H, 0, 1.3, s)
        _bar(lo, c + 1.9, H, c + 1.9 + H, 0, .7, s)
        c += 4.0


def _herringbone(hi, lo, W, H, s):
    """人字纹：8u 一列，相邻两列斜纱方向相反（周期 3.2u），列缝一道暗线。"""
    from PIL import Image, ImageDraw
    col, p = 8.0, 3.2
    cw, ch = math.ceil(col * s), math.ceil(H * s)
    tiles = []
    for sgn in (1, -1):
        th, tl = Image.new("L", (cw, ch), 0), Image.new("L", (cw, ch), 0)
        dh, dl = ImageDraw.Draw(th), ImageDraw.Draw(tl)
        c = -H - col
        while c < col + H:
            y0, y1 = (H, 0) if sgn > 0 else (0, H)
            _bar(dh, c, y0, c + H, y1, 1.1, s)
            _bar(dl, c + 1.6, y0, c + 1.6 + H, y1, .5, s)
            c += p
        tiles.append((th, tl))
    x, i = 0.0, 0
    while x < W:
        th, tl = tiles[i % 2]
        hi.im_.paste(th, (round(x * s), 0))
        lo.im_.paste(tl, (round(x * s), 0))
        _bar(lo, x, 0, x, H, .6, s)
        x += col
        i += 1


def _lozenge(hi, lo, W, H, s):
    """菱格提花：16 × 12u 菱形格的细亮线，格心一枚小实心菱形（暗）。"""
    cw, ch = 16.0, 12.0
    y, r = -ch, 0
    while y < H + ch:
        x = -cw + (cw / 2 if r % 2 else 0)
        while x < W + cw:
            pts = [(x, y - ch / 2), (x + cw / 2, y), (x, y + ch / 2), (x - cw / 2, y)]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                _bar(hi, *a, *b, .55, s)
            m = 2.2
            lo.polygon([(x * s, (y - m) * s), ((x + m * 1.3) * s, y * s), (x * s, (y + m) * s), ((x - m * 1.3) * s, y * s)], fill=255)
            x += cw
        y += ch / 2
        r += 1


def _quilt(hi, lo, W, H, s):
    """绗缝格：12u 斜方格上的平针缝线（亮虚线）；缝线两侧压下去的阴影（暗，之后整张模糊）= 鼓起来的棉格。"""
    c = -H
    while c < W + H:
        for y0, y1 in ((H, 0), (0, H)):
            _bar(lo, c, y0, c + H, y1, 2.4, s)
            _dash(hi, c, y0, c + H, y1, .6, 2.0, 1.4, s)
        c += 12.0


def _pinstripe(hi, lo, W, H, s):
    """细条纹：6u 一道细亮竖线（2/3u = 导出 2 像素，落在整像素上，不出粗细不匀）；每三道之间一组很淡的暗双线（粉笔条）。"""
    t = 2 / 3
    x, i = 3.0, 0
    while x < W:
        hi.rectangle([x * s, 0, (x + t) * s - 1, H * s], fill=255)
        if i % 3 == 1:
            for o in (2 + t, 3 + t):
                lo.rectangle([(x + o) * s, 0, (x + o + 1 / 3) * s - 1, H * s], fill=255)
        x += 6
        i += 1


def _tartan(hi, lo, W, H, s):
    """格纹：22u 一个循环；6u 宽暗带横竖交叠（交叠处更暗），中间两道细亮线。"""
    rep = 22.0
    x = 0.0
    while x < W + rep:
        lo.rectangle([x * s, 0, (x + 6) * s - 1, H * s], fill=150)
        _bar(hi, x + 13, 0, x + 13, H, .8, s)
        _bar(hi, x + 16, 0, x + 16, H, .4, s)
        x += rep
    y = -4.0
    while y < H + rep:
        lo.rectangle([0, y * s, W * s, (y + 6) * s - 1], fill=150)
        _bar(hi, 0, y + 13, W, y + 13, .8, s)
        _bar(hi, 0, y + 16, W, y + 16, .4, s)
        y += rep


def _moire(hi, lo, W, H, s):
    """水波纹：3.6u 间距的细纱沿两层慢波起伏，相位随行缓慢漂移（水洗绸的云水纹）；每根纱下一道影。"""
    lam = 70.0
    y0, j = -4.0, 0
    while y0 < H + 4:
        ph = .9 * math.sin(j * .55)
        pts = [(x, y0 + 1.5 * math.sin(2 * math.pi * x / lam + ph) + .7 * math.sin(2 * math.pi * x / (lam * .37) + ph * 2))
               for x in range(int(W) + 3)]
        for a, b in itertools.pairwise(pts):
            _bar(hi, *a, *b, .5, s)
            _bar(lo, a[0], a[1] + 1.3, b[0], b[1] + 1.3, .6, s)
        y0 += 3.6
        j += 1


def _sashiko(hi, lo, W, H, s):
    """十字刺子绣：6u 方格，每个格点一针横一针竖（3.2u 长），横针下一道细影。"""
    y = 3.0
    while y < H + 6:
        x = 3.0
        while x < W + 6:
            _bar(hi, x - 1.6, y, x + 1.6, y, .6, s)
            _bar(hi, x, y - 1.6, x, y + 1.6, .6, s)
            _bar(lo, x - 1.6, y + .7, x + 1.6, y + .7, .45, s)
            x += 6.0
        y += 6.0


def _eyelet(hi, lo, W, H, s):
    """网眼：8 × 7u 错位小孔（暗圆，半径 1.1u），孔下缘一道亮弧（被针挑起的布边）。"""
    y, r = 3.5, 0
    while y < H + 7:
        x = 4.0 + (4.0 if r % 2 else 0)
        while x < W + 8:
            rr = 1.1
            lo.ellipse([(x - rr) * s, (y - rr) * s, (x + rr) * s, (y + rr) * s], fill=255)
            hi.arc([(x - rr - .5) * s, (y - rr - .5) * s, (x + rr + .5) * s, (y + rr + .5) * s], 20, 160, fill=255,
                   width=max(1, round(.5 * s)))
            x += 8.0
        y += 7.0
        r += 1


def _basket(hi, lo, W, H, s):
    """方平：6u 方块棋盘，横块三根横纱、竖块三根竖纱，块缝一道淡暗线。"""
    b = 6.0
    for j in range(int(H // b) + 2):
        for i in range(int(W // b) + 2):
            x0, y0 = i * b, j * b
            for q in range(3):
                o = (q + .5) * b / 3
                if (i + j) % 2:
                    _bar(hi, x0 + .5, y0 + o, x0 + b - .5, y0 + o, .9, s)
                else:
                    _bar(hi, x0 + o, y0 + .5, x0 + o, y0 + b - .5, .9, s)
            lo.rectangle([x0 * s, y0 * s, (x0 + b) * s - 1, (y0 + .4) * s], fill=160)
            lo.rectangle([x0 * s, y0 * s, (x0 + .4) * s, (y0 + b) * s - 1], fill=160)


WEAVES = {"blade": _twill, "rally": _herringbone, "epic": _lozenge, "ward": _quilt, "fortune": _pinstripe, "bond": _tartan,
          "arcane": _moire, "stitch": _sashiko, "hallowed": _eyelet, "weave": _basket}
BLUR = {"ward": 1.0}                                # 绗缝的阴影要软（u）


@functools.lru_cache(maxsize=16)
def cloth_masks(family: str, w: float, h: float, k: float) -> tuple:
    """(hi, lo) 两张 L 遮罩，画布分辨率（k 像素 / u）、w × h u。按家族缓存（只读，调用方不要改它们）。"""
    from PIL import Image, ImageDraw, ImageFilter
    s = k * CLOTH_SS
    big = (math.ceil(w * s), math.ceil(h * s))
    hi, lo = Image.new("L", big, 0), Image.new("L", big, 0)
    dh, dl = ImageDraw.Draw(hi), ImageDraw.Draw(lo)
    dh.im_, dl.im_ = hi, lo                         # 人字纹按列贴整块
    WEAVES[family](dh, dl, w, h, s)
    if family in BLUR:
        lo = lo.filter(ImageFilter.GaussianBlur(BLUR[family] * s))
    size = (math.ceil(w * k), math.ceil(h * k))
    return hi.resize(size, Image.BOX), lo.resize(size, Image.BOX)


def cloth_colors(tid: str, lose: bool) -> dict:
    """页眉布的底色 / 纱线高光色 / 阴影色。"""
    tok = tokens(tid, lose)
    band = _mix(NAVY, tok["enamel"], HEAD["mix_lose" if lose else "mix"])
    a_hi, a_lo = CLOTH[V.TITLES[tid].family][1]
    f = CLOTH_LOSE if lose else 1
    return {"band": band, "hi": _mix(band, tok["accent"], a_hi * f), "lo": _mix(band, DEEP, a_lo * f)}


def _weave(cv, tid: str, lose: bool) -> None:
    """在页眉布上织布纹。只织「还是平涂底色」的像素，已经画上去的字标 / 信息条 / 一句话外扩 CLOTH_HALO u 内不织。"""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    k = cv.k
    col = cloth_colors(tid, lose)
    hi, lo = cloth_masks(V.TITLES[tid].family, cv.w, head_h(cv), k)
    box = (0, 0, hi.width, hi.height)
    region = cv.img.crop(box)
    flat = Image.new("RGB", hi.size, col["band"])
    used = ImageChops.difference(region.convert("RGB"), flat).convert("L").point(lambda v: 255 if v else 0)
    # 挖空外扩：降到每 u 一格量「这一格有没有字」，外扩一格，再平滑放大回来（不在整张大图上跑大核 MaxFilter）
    n = max(1, round(CLOTH_HALO))
    small = used.resize((max(1, round(hi.width / k)), max(1, round(hi.height / k))), Image.BOX).point(lambda v: 255 if v else 0)
    small = small.filter(ImageFilter.MaxFilter(2 * n + 1))
    keep = ImageChops.invert(small.resize(hi.size, Image.BILINEAR))
    keep = ImageChops.multiply(keep, ImageChops.invert(used))
    for c, m in ((col["lo"], lo), (col["hi"], hi)):
        region.paste(c + (255,), (0, 0), ImageChops.multiply(m, keep))
    cv.img.paste(region, box[:2])
    cv.d = ImageDraw.Draw(cv.img)


# ---------------------------------------------------------------- 整卡皮肤
class Skin:
    """一次出卡用的皮肤（charts 的 ground / frame 钩子）。本身不存状态：输赢每次按 lost(cv.head) 现算，色带色记在 cv.skin。

    ③ 期（基座，BASE.md）：登记了的钻石称号在 Discord 横版整卡上画钻石画布（report_diamond.CANVAS：底色、金属外框、
    页眉构造和称号名牌、主角行的版式、贯穿线、卡底、标志性瞬间）；登记了的铂金称号多画两个家族件（report_diamond.PLATINUM：
    胶囊冲孔、左页边的家族边带）——都只在同一个开关开着时（report_diamond.enabled()，每次现读）；其余称号、以及竖版 /
    本机小窗 / 斗魂仍是原来的铂金画法。新的这一层出错 → charts 用 fallback() 换成同一称号原来的铂金皮肤整卡重画
    （再错才回默认卡）。plain = True：强制原来的铂金画法。"""

    def __init__(self, tid: str, emblem_slot=None, plain: bool = False):
        if V.TITLES[tid].tier not in SKIN_TIERS:
            raise ValueError(f"{tid} 是黑铁称号：黑铁不接管画布（只有胶囊）")
        self.tid = tid
        self.tier = V.TITLES[tid].tier
        self.emblem_slot = emblem_slot               # 织唛左侧的纹章方垫（callable(cv, x0, y0, x1, y1)）；None = 不留
        self.plain = plain

    @property
    def diamond(self) -> bool:
        return self.tier in ("T1", "T0") and not self.plain and _pilot(self.tid)       # 宗师画布同一个注册表（report_diamond.CANVAS）

    @property
    def base(self) -> bool:
        """铂金基座的家族件（③ 期第 3 轮）：登记了的铂金称号、开关开着、不是强制的原画法。"""
        return self.tier == "T2" and not self.plain and _base(self.tid)

    def fallback(self) -> "Skin | None":
        """这张皮肤画坏了退到哪一张：钻石画布 / 铂金基座 → 同一称号原来的铂金画法；原画法 → None（默认卡）。"""
        return Skin(self.tid, self.emblem_slot, plain=True) if (self.diamond or self.base) else None

    def _scope(self, cv) -> bool:
        """新东西只画在 Discord 横版整卡上（维度条版、带结果字标），斗魂除外。竖版不调皮肤；本机小窗（不带维度条 /
        不画字标）和斗魂走原来的铂金画法。"""
        head = getattr(cv, "head", None) or {}
        return bool(getattr(cv, "dims", False) and getattr(cv, "team", False) and getattr(cv, "has_mark", False)
                    and head.get("profile") != "arena")

    def is_diamond(self, cv) -> bool:
        """这张卡上画不画钻石画布（页眉构造垂到主角行的称号，主角行还得是本队第一行：report_diamond.owner_on_top）。"""
        if not (self._scope(cv) and self.diamond):
            return False
        from . import report_diamond
        return report_diamond.owner_on_top(cv, self.tid)

    def is_base(self, cv) -> bool:
        """这张卡上画不画铂金基座的家族件。"""
        return self._scope(cv) and self.base

    def ground(self, cv, rows, head) -> None:
        """页眉布（平涂底色）：画布刚建好、什么都还没画时铺。顺便量好织唛占的宽，charts 让信息条左移（cv.meta_reserve）。
        钻石画布：页眉以下换成称号的底色（之后的线 / 面按它预混），织唛换成更大的称号名牌。"""
        lose = lost(head)
        band = cloth_colors(self.tid, lose)["band"]
        cv.skin = {"lose": lose, "band": band}
        dia = self.is_diamond(cv)
        reserve = None
        if dia:
            from . import report_diamond
            reserve = report_diamond.ground(cv, self.tid, lose)
        cv.skin["diamond"] = dia                     # frame 按铺底时的判断走（两次调用之间开关不会变，但别靠它）
        cv.skin["base"] = (not dia) and self.is_base(cv)
        if cv.skin["base"]:
            cv.diamond_layers = True                 # 铂金基座的家族件也算称号层：动图掉档时整张卡退回原画法（charts 的硬线）
        if dia and report_diamond.whole_card(self.tid):
            cv.meta_reserve = reserve                # 宗师画布：页眉也是它自己铺的，不盖页眉布
            return
        cv.rect(0, 0, cv.w, head_h(cv), band)
        cv.meta_reserve = reserve if reserve is not None else _tag_size(cv, self.tid, self.emblem_slot)[0] + TAG["gap"]

    def frame(self, cv, w, h, cut) -> None:
        """布纹 + 接缝 + 滚边 + 织唛 + 细边：卡已定高、导出前画。输赢按 head 现算（不依赖 ground 留下的状态）。
        钻石画布：整套换成 report_diamond.canvas（页眉构造、称号名牌、金属外框、称号的贯穿线和卡底；动图要的东西记在
        cv.sig_main）。铂金基座：接缝换成家族的做法，左页边多一条家族边带。"""
        lose = lost(getattr(cv, "head", None) or {})
        tok = tokens(self.tid, lose)
        sk = getattr(cv, "skin", {})
        xr = charts.S["wide"]["margin"][1]
        if sk.get("diamond") and hasattr(cv, "ground"):
            from . import report_diamond
            report_diamond.canvas(cv, w, h, cut, self.tid, tok, lose)
        elif sk.get("base"):
            from . import report_diamond
            _weave(cv, self.tid, lose)
            report_diamond.plat_frame(cv, w, h, cut, self.tid, tok, lose)
            _tag(cv, self.tid, tok, xr, self.emblem_slot)
            _metal(cv, w, h, cut)
        else:
            _weave(cv, self.tid, lose)
            _seam(cv, tok)
            _tag(cv, self.tid, tok, xr, self.emblem_slot)
            _metal(cv, w, h, cut)                     # 细边最后画
        cv.line_blend = head_h(cv) + HEAD["seam"] + HEAD["piping"]       # charts._framed：页眉这一段的外框明线真半透明


def _seam(cv, tok: dict) -> None:
    """页眉底边的 accent 接缝 + 下面一道冷银滚边，都在结果字标下方断开（字标的实际墨迹左右 = cv.mark_span）。"""
    H, sw, gap = head_h(cv), HEAD["seam"], HEAD["gap"]
    a, b = getattr(cv, "mark_span", (0, 0))
    for x0, x1 in ((0, a - gap), (b + gap, cv.w)):
        if x1 > x0:
            cv.rect(x0, H, x1, H + sw, tok["accent"])
            cv.rect(x0, H + sw, x1, H + sw + HEAD["piping"], METAL["hi"])


def _tag_size(cv, tid: str, emblem_slot) -> tuple:
    """织唛 (宽, 名字, 族字体)：两端折边 + 留白 + 字宽（+ 纹章方垫）。"""
    name = _title_name(tid, getattr(cv, "lang", "zh"))
    face = _face_for(cv, tid, name, 1)
    tw = (face or cv.ty).width(name, TAG["u"])
    return 2 * (TAG["end"] + TAG["pad"]) + tw + (TAG["slot"] if emblem_slot else 0), name, face


def tag_box(cv, tid: str, x1: float, emblem_slot=None) -> tuple:
    """织唛的框 (x0, y0, x1, y1)：右缘 x1，和信息条同一中线（charts 记的 cv.meta_cy）。"""
    w = _tag_size(cv, tid, emblem_slot)[0]
    S = charts.S["wide"]
    ink = charts.REPORT_FONTS["ink"]
    cy = getattr(cv, "meta_cy", S["head_y"] + S["lg"] * ink["display"] - S["xs"] * ink["num"])
    return x1 - w, cy - TAG["h"] / 2, x1, cy + TAG["h"] / 2


def _tag(cv, tid: str, tok: dict, x1: float, emblem_slot) -> None:
    """织唛：两端折边缝在页眉布上的一枚签（端折标），和信息条同一中线、右对齐到 x1。签底 = enamel 压暗，字 = ink（族字体，
    缺字退正文字体），1u 冷银描边（上亮下暗）；两端折边比签面暗一档，各走一道竖向平针；下沿一道很淡的影压在布上。"""
    _w, name, face = _tag_size(cv, tid, emblem_slot)
    x0, y0, x1, y1 = tag_box(cv, tid, x1, emblem_slot)
    sw, e, pad = TAG["stroke"], TAG["end"], TAG["pad"]
    body = _mix(DEEP, tok["enamel"], TAG["face"])
    sh, sa = TAG["shadow"]
    band = getattr(cv, "skin", {}).get("band") or cloth_colors(tid, lost(getattr(cv, "head", None) or {}))["band"]
    cv.rect(x0 + sw, y1, x1 + sh * .5, y1 + sh, _mix(band, DEEP, sa))
    mid = y0 + (y1 - y0) * .55
    cv.rect(x0, y0, x1, mid, METAL["hi"])           # 描边：上亮下暗两段
    cv.rect(x0, mid, x1, y1, METAL["lo"])
    cv.rect(x0 + sw, y0 + sw, x1 - sw, y1 - sw, body)
    fold = _mix(body, DEEP, TAG["fold"])
    st_w, dash = TAG["stitch"]
    st_c = _mix(body, tok["ink"], TAG["stitch_a"])
    for a, b in ((x0 + sw, x0 + e), (x1 - e, x1 - sw)):
        cv.rect(a, y0 + sw, b, y1 - sw, fold)
        xm = (a + b) / 2
        cv.line(xm, y0 + sw + .8, xm, y1 - sw - .8, st_c, st_w, dash=dash)
    slot = TAG["slot"] if emblem_slot else 0
    if emblem_slot:
        emblem_slot(cv, x0 + e, y0 + sw, x0 + e + slot, y1 - sw)
    tx, cy = x0 + e + slot + pad, (y0 + y1) / 2
    if face:
        face.draw(tx, cy, name, TAG["u"], tok["ink"])
    else:
        cv.text(tx, cy, name, TAG["u"], tok["ink"])
    cv.skin_tag = {"box": (x0, y0, x1, y1), "face": body, "ink": tok["ink"], "u": TAG["u"]}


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
