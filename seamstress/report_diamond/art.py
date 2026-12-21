"""铂金 / 钻石战报的主视觉零件：路径数据 + 画法（BASE.md D7：主视觉零件用精修过的路径数据画，不在运行时拼矩形）。

路径数据写成 SVG 的 path 语法（M / L / C / Q / Z，绝对坐标），在各自的设计网格上手调过；运行时只做三件事：拍平成多边形、
摆到卡上（平移 / 缩放 / 旋转）、按色贴。所有零件都是平涂分档（没有渐变：动图是 256 色），光从左上来。
禁用题材对照（ui-skill §5.12）：这里只有布、线、绳、结、鳞、浪、石、旗、窗；没有眼睛、骷髅、火焰爆炸、放射线圆。"""
from __future__ import annotations

import functools
import math

from .core import DEEP, WHITE, Layer, Path, _mix, alpha_lut, arc, shrink

# ---------------------------------------------------------------- 路径数据 → 多边形
_ARGS = {"M": 2, "L": 2, "C": 6, "Q": 4, "Z": 0}


@functools.lru_cache(maxsize=None)
def outline(d: str, n: int = 10) -> tuple:
    """path 数据 → 若干闭合多边形（每条子路径一个）。贝塞尔每段拍平成 n 小段。"""
    toks = d.replace(",", " ").split()
    polys, cur, i, cmd = [], [], 0, None
    x = y = 0.0
    while i < len(toks):
        if toks[i] in _ARGS:
            cmd = toks[i]
            i += 1
            if cmd == "Z":
                if len(cur) >= 3:
                    polys.append(tuple(cur))
                cur = []
                continue
        a = [float(v) for v in toks[i:i + _ARGS[cmd]]]
        i += _ARGS[cmd]
        if cmd == "M":
            if len(cur) >= 3:
                polys.append(tuple(cur))
            cur = [(a[0], a[1])]
            x, y = a
            cmd = "L"
        elif cmd == "L":
            cur.append((a[0], a[1]))
            x, y = a
        elif cmd == "C":
            for j in range(1, n + 1):
                t = j / n
                u = 1 - t
                cur.append((u ** 3 * x + 3 * u * u * t * a[0] + 3 * u * t * t * a[2] + t ** 3 * a[4],
                            u ** 3 * y + 3 * u * u * t * a[1] + 3 * u * t * t * a[3] + t ** 3 * a[5]))
            x, y = a[4], a[5]
        elif cmd == "Q":
            for j in range(1, n + 1):
                t = j / n
                u = 1 - t
                cur.append((u * u * x + 2 * u * t * a[0] + t * t * a[2], u * u * y + 2 * u * t * a[1] + t * t * a[3]))
            x, y = a[2], a[3]
    if len(cur) >= 3:
        polys.append(tuple(cur))
    return tuple(polys)


def place(polys, ox: float, oy: float, sx: float = 1.0, sy: float | None = None, rot: float = 0.0, pivot: tuple = (0, 0),
          shear: float = 0.0) -> list:
    """把设计网格上的多边形摆到卡上：先绕 pivot 缩放（sx, sy；sx < 0 = 左右翻）、按 y 错切（x += shear·(y − pivot_y)）、
    旋转 rot（弧度），再把 pivot 放到 (ox, oy)。"""
    sy = sx if sy is None else sy
    c, s = math.cos(rot), math.sin(rot)
    px, py = pivot
    out = []
    for p in polys:
        q = []
        for x, y in p:
            x, y = (x - px) * sx, (y - py) * sy
            x += shear * y
            q.append((ox + x * c - y * s, oy + x * s + y * c))
        out.append(q)
    return out


# ---------------------------------------------------------------- 路径数据（设计网格，y 朝下）
# 卷头浪（海水江崖的浪头）：网格 24 × 16，基线 y = 16。左边一道鼓起来的浪背，浪尖往右卷回来，卷出一个圆的空腔。
CURL = ("M 0 16 C 2.2 9.4 7.6 2.2 14.6 1.6 C 19.6 1.2 23.6 4.6 23.6 8.8 C 23.6 12.2 20.6 14.4 18 13.4 "
        "C 16.2 12.7 15.9 10.6 17.4 9.9 C 18.9 9.2 19.4 7.2 17.6 6.2 C 14.4 4.6 11.2 7.6 10.8 11.4 C 10.6 13.6 11.2 15.2 12.4 16 Z")
# 浪背上的一道水线（比外廓往里 1.6u 的一条细带；同一网格）：浪是一层层卷出来的
CURL_RIB = ("M 2.6 16 C 4.6 10.6 9 4.6 14.6 3.9 C 18.6 3.5 21.3 6 21.4 8.9 C 21.4 9.8 21 10.7 20.4 11.2 "
            "C 20.9 9.6 20.9 6.9 18.4 5.4 C 13.6 2.9 9.4 7.2 8.8 11.6 C 8.6 13.4 8.8 14.9 9.6 16 L 8.2 16 "
            "C 7.4 14.6 7.2 13.2 7.4 11.4 C 7.9 7.8 10.6 4.9 13.6 4.6 C 9.6 5.6 5.6 10.6 4.2 16 Z")
# 江崖：层叠的五块石——中峰在后（最高），两肩压在它脚前，最前面两块矮石。每块 = 受光面（左，古铜）+ 背光面（右，石青），
# 中间一条微折的脊；外廓是一级一级的石肩（没有竖直的边，也没有针一样的尖：那样读成冰晶）。网格 60 × 48，基线 y = 48。
# 每项 = (层, 受光面, 背光面)；ROCK_VEIN = 石面上的皴线（顺着外廓的短线，一层一组）
ROCK = (
    ("back", "M 21.5 48 L 22.6 38 L 22.2 31 L 24 29.6 L 24.8 21 L 26.4 19.6 L 27 11.4 L 28.8 9.6 L 29.4 3.6 L 31.6 0.8 L 31.2 13 L 32 27 L 31.4 48 Z",
     "M 31.6 0.8 L 34 3.4 L 34.8 9.8 L 36.6 11.6 L 37.2 19.6 L 38.8 21.4 L 39.6 30.6 L 41 32.4 L 41.6 48 L 31.4 48 L 32 27 L 31.2 13 Z"),
    ("mid", "M 7.4 48 L 8.6 40 L 8.2 35.6 L 10.2 34.2 L 11 27.4 L 12.8 26 L 13.6 19.8 L 15.8 17.4 L 16.4 30 L 15.8 48 Z "
            "M 37.6 48 L 38.6 38 L 38.2 32.6 L 40.2 31 L 41 23 L 42.8 21.4 L 43.4 15 L 45.6 12.6 L 46 27 L 45.4 48 Z",
     "M 15.8 17.4 L 18 20 L 18.8 26.4 L 20.6 28 L 21.4 35.4 L 23 37 L 23.8 48 L 15.8 48 L 16.4 30 Z "
     "M 45.6 12.6 L 47.8 15.2 L 48.6 22.2 L 50.4 24 L 51.2 32.4 L 52.8 34 L 53.6 48 L 45.4 48 L 46 27 Z"),
    ("fore", "M 0 48 L 1.4 43 L 3.6 41.6 L 4.6 37.4 L 7 35.6 L 7.4 42 L 7 48 Z M 50.6 48 L 51.8 42.6 L 53.6 41 L 54.4 37 L 56.4 35.6 L 56.8 42 L 56.4 48 Z",
     "M 7 35.6 L 9.2 37.8 L 10 41.6 L 11.8 43 L 12.6 48 L 7 48 L 7.4 42 Z M 56.4 35.6 L 58 37.6 L 58.6 41.6 L 59.6 43.4 L 60 48 L 56.4 48 L 56.8 42 Z"),
)
ROCK_VEIN = {"back": (((25.6, 30), (26.4, 22.6), (27.8, 20.8)), ((28.2, 40), (28.6, 31), (28.2, 24)), ((34.6, 14), (35.4, 22), (36.8, 24.4)),
                      ((36, 34), (37.2, 41))),
             "mid": (((11.6, 38), (12.4, 31), (13.4, 29.6)), ((19, 31), (19.8, 38.6)), ((41.6, 34), (42.4, 26), (43.6, 24.4)),
                     ((48.8, 27), (49.6, 35), (50.6, 36.6))),
             "fore": (((3.6, 45), (4.6, 41.4)), ((54.6, 45), (55.2, 40.6)))}
# 一片鳞（上缘平、两肩圆、下端收成钝尖）：网格以鳞心为原点，宽 2、高 2（−1…1）
SCALE = "M -0.86 -0.78 L 0.86 -0.78 C 0.94 -0.3 0.9 0.26 0.56 0.62 C 0.38 0.82 0.16 0.96 0 1 C -0.16 0.96 -0.38 0.82 -0.56 0.62 C -0.9 0.26 -0.94 -0.3 -0.86 -0.78 Z"
# 云肩的垂头（页眉下沿落进数据区的那一片）：一片放大的鳞，肩更宽；网格宽 2、上沿 y = 0、尖 y = 1
LOBE = "M -1 0 L 1 0 C 1 0.34 0.84 0.6 0.56 0.78 C 0.36 0.9 0.14 0.98 0 1 C -0.14 0.98 -0.36 0.9 -0.56 0.78 C -0.84 0.6 -1 0.34 -1 0 Z"
# 灯窗（烽火的胶囊冲孔）：圆拱窗，网格宽 2（−1…1）、高 3（拱顶 y = −1.5，窗台 y = 1.5）
LAMP_WINDOW = "M -1 1.5 L -1 -0.5 C -1 -1.06 -0.56 -1.5 0 -1.5 C 0.56 -1.5 1 -1.06 1 -0.5 L 1 1.5 Z"
# 窗里的一点灯光：一滴水滴形的灯苗（不是圆 + 放射线）
LAMP_FLAME = "M 0 -0.92 C 0.3 -0.42 0.6 -0.06 0.6 0.36 C 0.6 0.72 0.34 0.96 0 0.96 C -0.34 0.96 -0.6 0.72 -0.6 0.36 C -0.6 -0.06 -0.3 -0.42 0 -0.92 Z"


# ---------------------------------------------------------------- 拼布八角星（峡谷之星）
def star_facets(cx: float, cy: float, r: float, rot: float = 0.0) -> tuple:
    """拼布的八角星块（sawtooth star）：正中一块方布，四边各缝两片三角，八个尖两两成对、朝同一个方向旋（每边一片受光、
    一片背光）。块面大、尖是直角——缩到几个像素仍是一朵方正的星块，不是四长四短的闪光，也不是加号。
    → (受光的四片, 背光的四片, 中心方布, 方布里的小方)；r = 中心到尖的外接方的半边长。"""
    g = r / 2
    c, s = math.cos(rot), math.sin(rot)

    def P(x, y):
        x, y = (x - 2) * g, (y - 2) * g
        return cx + x * c - y * s, cy + x * s + y * c
    lit = [[P(1, 0), P(1, 1), P(2, 1)], [P(4, 1), P(3, 1), P(3, 2)], [P(3, 4), P(3, 3), P(2, 3)], [P(0, 3), P(1, 3), P(1, 2)]]
    dark = [[P(3, 0), P(3, 1), P(2, 1)], [P(4, 3), P(3, 3), P(3, 2)], [P(1, 4), P(1, 3), P(2, 3)], [P(0, 1), P(1, 1), P(1, 2)]]
    centre = [P(1, 1), P(3, 1), P(3, 3), P(1, 3)]
    eye = [P(1.45, 1.45), P(2.55, 1.45), P(2.55, 2.55), P(1.45, 2.55)]
    return lit, dark, centre, eye


def star(L: Layer, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0, pose: float = 0.0,
         lit=None, glow: float = 0.0) -> None:
    """拼布八角星块。pose = 动图里星张开多少（整体放大一点）；lit = 八片三角各自点亮了多少（0–1，顺时针；None = 全亮；
    没点到的压暗——「暗位点亮」，中间值是两色之间的过渡，不跳变）；glow = 点亮的片再往白提多少。"""
    r = r * (1 + .1 * pose)
    lit_, dark, centre, eye = star_facets(cx, cy, r, rot)
    lv = [1.0] * 8 if lit is None else [max(0.0, min(1.0, v)) for v in lit]
    hi, lo = _mix(tok["ink"], WHITE, .6 * glow), _mix(tok["accent"], WHITE, .45 * glow)
    dim_hi, dim_lo = _mix(tok["ink"], tok["enamel"], .62), _mix(tok["accent"], tok["enamel"], .66)
    order = [(lit_[0], hi, dim_hi), (dark[0], lo, dim_lo), (lit_[1], hi, dim_hi), (dark[1], lo, dim_lo), (lit_[2], hi, dim_hi),
             (dark[2], lo, dim_lo), (lit_[3], hi, dim_hi), (dark[3], lo, dim_lo)]
    for (tri, col, dim), v in zip(order, lv):
        L.fill(tri, _mix(dim, col, v), alpha)
    allv = sum(lv) / 8
    L.fill(centre, _mix(_mix(tok["ink"], tok["enamel"], .3), hi, allv), alpha)
    if r >= 3:
        L.fill(eye, _mix(dim_lo, lo, allv), alpha)


# ---------------------------------------------------------------- 平结（灵魂羁绊）
def knot(L: Layer, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0, pose: float = 0.0,
         cols: tuple | None = None, shade: tuple | None = None) -> None:
    """平结（两根线互穿）：每根线对折成一个「细颈、圆头」的弯，一根两条腿朝左、一根朝右，各自的圆头套住对方的两条腿；
    交点一上一下。r = 半宽（整个结宽 ≈ 2.3r、高 ≈ 1.3r）。pose > 0 = 结还松着（两个头各自往外退）。
    cols = 两根线的颜色（默认 ink / accent）；shade = 线压在底下那根上的暗边（r ≥ 4u 时画，线才分得出上下）。"""
    A, B = cols or (tok["ink"], tok["accent"])
    w = max(.5, r * .24)
    c, s = math.cos(rot), math.sin(rot)
    g = .22 * pose * r
    leg, hx, hr, tail = .27 * r, .3 * r, .58 * r, 1.14 * r

    def P(x, y):
        return cx + x * c - y * s, cy + x * s + y * c

    def bend(sg, a0, a1, n=16):
        return [(sg * (hx + g + hr * math.cos(math.radians(a0 + (a1 - a0) * i / n))), hr * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
                for i in range(n + 1)]

    def rope(sg):
        return [(-sg * tail, -leg), (-sg * .2 * r, -leg)] + bend(sg, -150, 150) + [(-sg * .2 * r, leg), (-sg * tail, leg)]
    edge = shade if (shade and r >= 4) else None
    for line, col in ((rope(-1), A), (rope(1), B)):
        pts = [P(*p) for p in line]
        if edge:
            L.line(pts, w + .7, edge, alpha * .8)
        L.line(pts, w, col, alpha)
    over = [[P(.55 * r, leg), P(1.02 * r, leg)]] + [[P(*p) for p in bend(-1, a0 - 180, a1 - 180, 5)] for a0, a1 in ((140, 172), (228, 262))]
    for seg in over:                                       # 第一根压回第二根上面的三处：下面那条腿、头上的两处（一上一下）
        if edge:
            L.line(seg, w + .7, edge, alpha * .8, cap=False)
        L.line(seg, w, A, alpha, cap=False)
    if r >= 4:                                             # 每根线上一道高光（线是圆的）
        for sg, col in ((-1, A), (1, B)):
            hl = [P(x, y - w * .22) for x, y in bend(sg, -128, -52, 6)]
            L.line(hl, w * .28, _mix(col, WHITE, .5), alpha * .8, cap=False)


# ---------------------------------------------------------------- 搓绳
_CIRCLE16 = tuple((math.cos(2 * math.pi * j / 16), math.sin(2 * math.pi * j / 16)) for j in range(16))


def rope(L: Layer, path: Path, w: float, cols: dict, s0: float = 0.0, s1: float | None = None, pitch: float | None = None,
         phase: float = 0.0, lit=0.0, shadow: tuple | None = None, alpha: float = 1.0, swell=None, cast: tuple | None = None) -> None:
    """两股搓绳：沿 path 一节一节排的斜椭圆绳股，两股两色（cols["a"] / cols["b"]，同色相一深一浅）。每一节鼓出绳的外缘
    （外廓是一节节的扇贝边，不是两条直线）；后一节压着前一节，股与股之间的分界是一道 S 形的弧；每一节在受光一侧有一道高光。
    w = 绳粗；pitch = 相邻两节沿绳的距离（默认 .56w）；phase 平移绳股（动图里「捻了一下」）；lit = 提亮（数，或 s → 数：
    张力经过的那一段）；shadow = 绳压在底上的影色，cast = 只有这一段弧长里的绳股投影（长绳分段画时，每一股只在一段里
    投一次影：重叠的那一圈不把影子叠深）；swell(s) → 这一处绳粗的倍数（被拉紧的那一段会变细）。
    一节压一节地直接画在一张超采样的彩色小图上（连同一张覆盖遮罩），整段只缩一次、贴一次。"""
    from PIL import Image, ImageDraw
    s1 = path.total if s1 is None else s1
    if s1 - s0 <= .2:
        return
    pitch = pitch or w * .56
    th = math.radians(52)                                  # 绳股和绳轴的夹角
    ct, st = math.cos(th), math.sin(th)

    memo = path.__dict__.setdefault("_cells", {})          # 同一根绳的同一节在卡上的位置不变（静态图、动图的每一帧都要用）

    def cell(si, grow=0.0, k=1.0):
        key = (w, pitch, si, grow, k)
        got = memo.get(key)
        if got is None:
            A, B = (w * .60 + grow) * k, pitch * .50 + grow    # 椭圆的长短半轴：长轴横过绳，短轴沿绳
            got = memo[key] = [path.pt(si + A * ca * ct - B * sa * st, A * ca * st + B * sa * ct) for ca, sa in _CIRCLE16]
        ux, uy, sc = L.ux, L.uy, L.s
        return [(round((x - ux) * sc, 4), round((y - uy) * sc, 4)) for x, y in got]

    i0 = math.floor((s0 - phase) / pitch)
    i1 = math.ceil((s1 - phase) / pitch)
    idx = [i for i in range(i0, i1 + 1) if s0 - 1e-6 <= phase + i * pitch <= s1 + 1e-6]
    if not idx:
        return
    kk = {i: (swell(phase + i * pitch) if swell else 1.0) for i in idx}
    if shadow:
        m, d = L.new()
        for i in idx:
            if cast is None or cast[0] <= phase + i * pitch < cast[1]:
                d.polygon([(x + .6 * L.s, y + .85 * L.s) for x, y in cell(phase + i * pitch, .1, kk[i])], fill=255)
        L.paint(m, shadow, .5 * alpha)
    groove = cols.get("shade", DEEP)
    size = (L.size[0] * L.ss, L.size[1] * L.ss)
    rgb, cov = Image.new("RGB", size, groove), Image.new("L", size, 0)
    d, dc = ImageDraw.Draw(rgb), ImageDraw.Draw(cov)
    hw = max(1, round(max(1 / 3, w * .09) * L.s))
    for i in idx:                                          # 一节一节按顺序画：后一节的暗边压在前一节上
        si = phase + i * pitch
        lt = lit(si) if callable(lit) else lit
        col = _mix(cols["a" if i % 2 == 0 else "b"], WHITE, .5 * lt)
        outer = cell(si, .42, kk[i])
        d.polygon(outer, fill=_mix(groove, col, .45 * lt))
        dc.polygon(outer, fill=255)
        d.polygon(cell(si, 0, kk[i]), fill=col)
        A = w * .60 * kk[i]
        hl = [L.pt(*path.pt(si + (x * ct - (-pitch * .16) * st), x * st + (-pitch * .16) * ct)) for x in (A * .12, A * .34, A * .56)]
        d.line(hl, fill=_mix(col, WHITE, .42 + .3 * lt), width=hw)
    m = shrink(cov, L.size)
    if alpha < 1:
        m = m.point(alpha_lut(alpha)) if m.mode == "L" else m.point(lambda v: round(v * alpha))
    L.region.paste(shrink(rgb, L.size), (0, 0), m)


def rope_long(img, k: float, origin: tuple, path: Path, w: float, cols: dict, s0: float = 0.0, s1: float | None = None,
              chunk: float = 96.0, only: tuple | None = None, clip: bool | None = None, **kw) -> None:
    """长绳分段画（每段一个小图层；相邻两段重叠的那一圈里画的是同一批绳股、同样的先后，接缝处逐像素一致；每一股只在
    自己那一段里投一次影）。only = (sa, sb)：只画这一段弧长（动图里只重画张力经过的那一截）；往小图上画时（动图的
    一小块）每一段还只画落在图里的那一截。分段的位置不变（重叠的那一圈画两遍，边缘的抗锯齿和整根画出来逐像素相同）。
    clip = 是否只画落在图里的那一截；None = 按图的宽度定（窄于 300u 的小图才裁）。试画（core.cm_drop 的小块，宽 300u 出头）
    给 True：主绳有 800u 长，整根画一遍约 20 ms，每张灵魂羁绊主角卡要试画 1–4 次（审查 PR 120 加固第 1 条）。"""
    s1 = path.total if s1 is None else s1
    # 这张图在卡上的范围，四周放宽一圈（一节绳股连影子伸不出 w + 2）：绳心落在这以外的绳股碰不到这张图
    rect = (origin[0] - w - 2, origin[1] - w - 2, origin[0] + img.width / k + w + 2, origin[1] + img.height / k + w + 2)
    small = img.width / k < 300 if clip is None else clip
    c = s0
    while c < s1 - 1e-6:
        c1 = min(s1, c + chunk)
        a, b = max(s0, c - 2 * w), min(s1, c1 + 2 * w)
        if only is not None:
            a, b = max(a, only[0]), min(b, only[1])
        if small and b - a > .2:                           # 动图的小块：这一段里只画落在这张图里的那一截
            n = max(1, math.ceil((b - a) / 2.0))
            inside = [a + (b - a) * i / n for i in range(n + 1) if _within(path.pt(a + (b - a) * i / n), rect)]
            a, b = (max(a, min(inside) - 2.5), min(b, max(inside) + 2.5)) if inside else (0.0, 0.0)
        if b - a > .2:
            pts = path.sub(a, b, 2.0)
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            box = (min(xs) - w, min(ys) - w, max(xs) + w + 1, max(ys) + w + 1.2)
            L = Layer(img, k, box, origin)
            rope(L, path, w, cols, a, b, cast=(c if c > s0 else -1e9, c1 if c1 < s1 else 1e9), **kw)
            L.commit()
        c = c1


def _within(p: tuple, rect: tuple) -> bool:
    return rect[0] <= p[0] <= rect[2] and rect[1] <= p[1] <= rect[3]


def whipping(L: Layer, path: Path, s: float, w: float, col: tuple, shade: tuple, n: int = 3, gap: float = 1.25, spread: float = 0.0) -> None:
    """扎线：细线绕着绳缠 n 圈（绳头不散、两段绳并在一起都靠它）。spread > 0 = 松开一点（各圈往两头散）。"""
    hw = w / 2 + .55
    for layer_col, off, a, lw in ((shade, (.4, .5), .6, 1.1), (col, (0, 0), 1.0, .95)):
        m, d = L.new()
        for i in range(n):
            o = (i - (n - 1) / 2) * gap * (1 + .5 * spread)
            a0, a1 = path.pt(s + o - .3, hw), path.pt(s + o + .3, -hw)
            L.stroke(d, [(a0[0] + off[0], a0[1] + off[1]), (a1[0] + off[0], a1[1] + off[1])], lw)
        L.paint(m, layer_col, a)


# ---------------------------------------------------------------- 鳞 / 浪 / 石（远古之怒）
def scale_pts(cx: float, cy: float, r: float, rot: float = 0.0) -> list:
    return place(outline(SCALE), cx, cy, r, rot=rot)[0]


def scales(L: Layer, cx: float, cy: float, r: float, tok: dict, rot: float = 0.0, alpha: float = 1.0, pose: float = 0.0,
           n: int | None = None) -> None:
    """鳞。r ≥ 5u：一小块鱼鳞地（三排，3 / 2 / 3 片，上排压着下排，每片下缘一道 ink 亮边）——鳞要成排才读得出，单片读成
    水滴；更小：退成一片（一道弧形的下缘），仍是同一个形。n 可以指定排数（1 = 单片）。pose = 动图里中间一排掀起多少。"""
    n = n if n is not None else (3 if r >= 5 else 1)
    c, s = math.cos(rot), math.sin(rot)

    def at(x, y):
        return cx + x * c - y * s, cy + x * s + y * c
    if n == 1:
        x, y = at(0, -.1 * r)
        L.fill(scale_pts(x, y, r * .92, rot), tok["ink"], alpha)
        x2, y2 = at(0, -.34 * r)
        L.fill(scale_pts(x2, y2, r * .74, rot), tok["accent"], alpha)
        return
    rr = r * .4                                            # 一片鳞的半宽
    deep = _mix(tok["accent"], tok["enamel"], .55)
    rows = ((.74 * r, (-1, 0, 1), tok["accent"]), (.02 * r - .2 * pose * r, (-.5, .5), deep), (-.7 * r, (-1, 0, 1), tok["accent"]))
    for oy, xs, body in rows:                              # 从下往上画：上排的鳞尖压在下排的鳞根上
        for ix in xs:
            x, y = at(ix * rr * 1.72, oy)
            L.fill(scale_pts(x, y, rr, rot), tok["ink"], alpha)
            x2, y2 = at(ix * rr * 1.72, oy - .2 * rr)
            L.fill(scale_pts(x2, y2, rr * .84, rot), body, alpha)


def curl(L: Layer, x: float, yb: float, h: float, cols: dict, flip: bool = False, rise: float = 1.0, keep=True) -> None:
    """一个卷头浪：左下角在 (x, yb)（基线），高 h（宽 = 1.5h）；flip = 朝左卷。cols = {"body", "rim", "rib"}：
    浪身、外廓一圈亮边（先画大一圈的亮形再画浪身）、浪背上的水线。rise = 动图里浪头抬起多少（1 = 落定）。"""
    k = h / 16
    sx = -k if flip else k
    ox = x + (24 * k if flip else 0)
    body = place(outline(CURL), ox, yb, sx, k * rise, pivot=(0, 16))
    L.fills(body, cols["rim"], 1.0, keep)
    L.fills(place(outline(CURL), ox + (-.5 if flip else .5) * k, yb, sx * .93, k * rise * .9, pivot=(0, 16)), cols["body"], 1.0, keep)
    L.fills(place(outline(CURL_RIB), ox, yb, sx, k * rise, pivot=(0, 16)), cols["rib"], 1.0, keep)


def rock(L: Layer, cx: float, yb: float, h: float, cols: dict, keep=True, wide: float = 1.0) -> None:
    """江崖：层叠的山石，底边中点 (cx, yb)，高 h；wide = 横向放宽的倍数（整块宽 = 1.25 h · wide）。从后往前画三层，
    每层 cols[层] = (受光面, 背光面, 皴线)；受光面的左上沿压一道 cols["edge"] 的亮线（石头的棱，不是整圈描边）。"""
    k = h / 48
    kx = k * wide
    ox = cx - 30 * kx

    def put(d):
        return place(outline(d), ox, yb, kx, k, pivot=(0, 48))
    for name, lit_d, dark_d in ROCK:
        lit, dark, vein = cols[name]
        faces = put(lit_d)
        L.fills([[(x - .45, y - .25) for x, y in p] for p in faces], cols["edge"], 1.0, keep)
        L.fills(faces, lit, 1.0, keep)
        L.fills(put(dark_d), dark, 1.0, keep)
        m, d = L.new()
        for ln in ROCK_VEIN[name]:
            L.stroke(d, [(ox + x * kx, yb + (y - 48) * k) for x, y in ln], .45)
        L.paint(m, vein, .8, keep)


# ---------------------------------------------------------------- 名牌两端的形（页眉里称号名的显示级处理）
def plaque_shape(kind: str, x0: float, y0: float, x1: float, y1: float, d: float = 0.0) -> list:
    """称号名牌的轮廓（往里收 d）。每个称号一种收头：swallow = 两端燕尾口（集结的旗）；eyelet = 两端半圆（挂绳的吊牌）；
    scallop = 两端各三道弧（鳞）；plain = 直角。"""
    x0, y0, x1, y1 = x0 + d, y0 + d, x1 - d, y1 - d
    h = y1 - y0
    ym = (y0 + y1) / 2
    if kind == "swallow":
        n = h * .22
        return [(x0, y0), (x1, y0), (x1 - n, ym), (x1, y1), (x0, y1), (x0 + n, ym)]
    if kind == "eyelet":
        r = h / 2
        return [(x0 + r, y0), (x1 - r, y0)] + arc(x1 - r, ym, r, -90, 90, 14)[1:] + [(x0 + r, y1)] + arc(x0 + r, ym, r, 90, 270, 14)[1:]
    if kind == "scallop":
        r = h / 6
        right = [p for i in range(3) for p in arc(x1 - r * .55, y0 + r * (2 * i + 1), r, -90, 90, 6)]
        left = [p for i in range(2, -1, -1) for p in arc(x0 + r * .55, y0 + r * (2 * i + 1), r, 90, 270, 6)]
        return [(x0 + r * .55, y0), (x1 - r * .55, y0)] + right + [(x1 - r * .55, y1), (x0 + r * .55, y1)] + left
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


PLAQUE_ENDS = ("plain", "swallow", "eyelet", "scallop")
