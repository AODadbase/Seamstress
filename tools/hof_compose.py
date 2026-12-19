"""U4-icons：系列字形 = 一个基底字形 + 一个系列标记（tools/gen_hof_icons.py 的输入）。

同一系列（例如"称号上升"t*、组排人数 pm_*、组排合计 pg_*、好友 fr_*）共用一个标记，读成一组；同一个基底在系列里复用时，
标记就是区分记号（gate U4 PM 裁定 1）。基底可以是 game-icons 名字（合成结果仍是 CC-BY-3.0 派生，写进 hof_icons.js），
也可以是 hof_glyphs_seam.SEAM 里的自绘字形（结果写进 hof_icons_seam.js）。
标记一律 Seamstress 自绘：粗线 ≥ 44、间隙 ≥ 30（512 网格），四周先垫一圈纸色晕边，压在基底上读成"缝上去的小布标"。
"""
from __future__ import annotations


INK, PAPER = "#000", "#fff"
HALO = 34                    # 标记四周的纸色晕边（512 网格）


def _ln(d, w, c=INK):
    return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'


# ---- 标记（中心在 (cx, cy)，大小 s = 1 时约 150 见方） ----
def m_rise(cx=402, cy=402, s=1.0):
    """上升：一个粗的向上 V 形针脚（"Rising" 称号系）。"""
    d = f"M{cx - 62 * s:.0f} {cy + 34 * s:.0f}L{cx:.0f} {cy - 34 * s:.0f}L{cx + 62 * s:.0f} {cy + 34 * s:.0f}"
    return _ln(d, 46 * s + 2 * HALO, PAPER) + _ln(d, 46 * s)


def m_heart(cx=404, cy=404, s=1.0):
    d = (f"M{cx:.0f} {cy + 62 * s:.0f}C{cx - 20 * s:.0f} {cy + 44 * s:.0f} {cx - 82 * s:.0f} {cy + 10 * s:.0f} {cx - 82 * s:.0f} {cy - 22 * s:.0f}"
         f"C{cx - 82 * s:.0f} {cy - 62 * s:.0f} {cx - 34 * s:.0f} {cy - 78 * s:.0f} {cx:.0f} {cy - 40 * s:.0f}"
         f"C{cx + 34 * s:.0f} {cy - 78 * s:.0f} {cx + 82 * s:.0f} {cy - 62 * s:.0f} {cx + 82 * s:.0f} {cy - 22 * s:.0f}"
         f"C{cx + 82 * s:.0f} {cy + 10 * s:.0f} {cx + 20 * s:.0f} {cy + 44 * s:.0f} {cx:.0f} {cy + 62 * s:.0f}Z")
    return (f'<path d="{d}" fill="{PAPER}" stroke="{PAPER}" stroke-width="{2 * HALO}" stroke-linejoin="round"/>'
            f'<path d="{d}" fill="{INK}"/>')


def m_star(cx=404, cy=404, s=1.0):
    """四角星（赢）：胖一点的芒，40px 下不会断。"""
    r, k = 84 * s, .34
    d = (f"M{cx:.0f} {cy - r:.0f}Q{cx + r * k:.0f} {cy - r * k:.0f} {cx + r:.0f} {cy:.0f}Q{cx + r * k:.0f} {cy + r * k:.0f} {cx:.0f} {cy + r:.0f}"
         f"Q{cx - r * k:.0f} {cy + r * k:.0f} {cx - r:.0f} {cy:.0f}Q{cx - r * k:.0f} {cy - r * k:.0f} {cx:.0f} {cy - r:.0f}Z")
    return (f'<path d="{d}" fill="{PAPER}" stroke="{PAPER}" stroke-width="{2 * HALO}" stroke-linejoin="round"/>'
            f'<path d="{d}" fill="{INK}"/>')


def m_squad(cx=396, cy=404, s=1.0):
    """组排合计：两颗并肩的人头（头 + 肩），后一颗错开（"我们这一队"）。"""
    out_p, out_i = "", ""
    for dx, dy in ((34, -18), (-34, 8)):
        x, y = cx + dx * s, cy + dy * s
        head = f'<circle cx="{x:.0f}" cy="{y - 40 * s:.0f}" r="{32 * s:.0f}"/>'
        body = f'<path d="M{x - 58 * s:.0f} {y + 62 * s:.0f}Q{x - 58 * s:.0f} {y + 2 * s:.0f} {x:.0f} {y + 2 * s:.0f}Q{x + 58 * s:.0f} {y + 2 * s:.0f} {x + 58 * s:.0f} {y + 62 * s:.0f}Z"/>'
        out_p += f'<g fill="{PAPER}" stroke="{PAPER}" stroke-width="{2 * HALO if dx > 0 else 30}" stroke-linejoin="round">{head}{body}</g>'
        out_i += f'<g fill="{INK}">{head}{body}</g>'
        if dx > 0:                         # 后一颗先画（被前一颗压住）
            out_p, out_i = out_p + out_i, ""
    return out_p + out_i


def m_stack(cx=398, cy=404, s=1.0):
    """收集：三片错开叠起的布样（"一套"）。"""
    out = ""
    for k in (2, 1, 0):                    # 后面的先画，前面的压上去（各自带一圈纸色晕边）
        x, y = cx - 22 * s + k * 22 * s, cy - 42 * s + k * 22 * s
        r = f'<rect x="{x - 56 * s:.0f}" y="{y - 46 * s:.0f}" width="{112 * s:.0f}" height="{92 * s:.0f}" rx="{14 * s:.0f}"'
        out += f'{r} fill="{PAPER}" stroke="{PAPER}" stroke-width="{2 * HALO if k == 2 else 30}"/>{r} fill="{INK}"/>'
    return out


def pips(n, y=460, r=28, gap=30):
    """组排人数：底部一排 n 颗纽扣点（2 / 3 / 4 / 5）。"""
    w = n * 2 * r + (n - 1) * gap
    x0 = 256 - w / 2 + r
    out = f'<rect x="{x0 - r - HALO:.0f}" y="{y - r - HALO:.0f}" width="{w + 2 * HALO:.0f}" height="{2 * r + 2 * HALO:.0f}" rx="{r + HALO}" fill="{PAPER}"/>'
    for i in range(n):
        out += f'<circle cx="{x0 + i * (2 * r + gap):.0f}" cy="{y}" r="{r}" fill="{INK}"/>'
    return out


def m_coin(cx=404, cy=404, s=1.0):
    """币：四孔纽扣（SKILL §5.12：四孔只给币）。"""
    r = 78 * s
    out = f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r + HALO:.0f}" fill="{PAPER}"/><circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r:.0f}" fill="{INK}"/>'
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        out += f'<circle cx="{cx + dx * 26 * s:.0f}" cy="{cy + dy * 26 * s:.0f}" r="{15 * s:.0f}" fill="{PAPER}"/>'
    return out


def _dots(n):
    def f(cx=404, cy=404, s=1.0):
        pts = [(cx - 44 * s + i * 88 * s / max(1, n - 1), cy + 44 * s - i * 88 * s / max(1, n - 1)) for i in range(n)]
        r = 34 * s if n == 2 else 30 * s
        return "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r + HALO:.0f}" fill="{PAPER}"/>' for x, y in pts) + \
            "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.0f}" fill="{INK}"/>' for x, y in pts)
    return f


def m_no(cx=404, cy=404, s=1.0):
    """没用：粗的圆圈斜杠（"没放大招""没用召唤师技能"）。"""
    r = 66 * s
    d = f"M{cx - r * .7:.0f} {cy + r * .7:.0f}L{cx + r * .7:.0f} {cy - r * .7:.0f}"
    return (f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r + 18 * s + HALO:.0f}" fill="{PAPER}"/>'
            f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r:.0f}" fill="none" stroke="{INK}" stroke-width="{36 * s:.0f}"/>' + _ln(d, 36 * s))


def m_snow(cx=404, cy=404, s=1.0):
    """大乱斗（PR 65 大乱斗系列 aram_* / hx_aram_*）：粗的六臂雪花（三道圆头粗线交叉），读成"雪地那张图"。"""
    import math
    r, w = 74 * s, 40 * s
    d = "".join(f"M{cx - r * math.cos(math.radians(a)):.0f} {cy - r * math.sin(math.radians(a)):.0f}"
                f"L{cx + r * math.cos(math.radians(a)):.0f} {cy + r * math.sin(math.radians(a)):.0f}" for a in (90, 30, 150))
    return _ln(d, w + 2 * HALO, PAPER) + _ln(d, w)


def m_bolt(cx=404, cy=404, s=1.0):
    """海克斯大乱斗（PR 65 kiwi_*）：一道胖闪电（"乱斗 / 过载"），和大乱斗的雪花成对。"""
    p = [(30, -100), (-62, 18), (-4, 18), (-34, 100), (66, -26), (8, -26), (50, -100)]
    d = "M" + "L".join(f"{cx + x * s:.0f} {cy + y * s:.0f}" for x, y in p) + "Z"
    return (f'<path d="{d}" fill="{PAPER}" stroke="{PAPER}" stroke-width="{2 * HALO + 20 * s:.0f}" stroke-linejoin="round"/>'
            f'<path d="{d}" fill="{INK}" stroke="{INK}" stroke-width="{20 * s:.0f}" stroke-linejoin="round"/>')


MARKS = {"no": m_no, "snow": m_snow, "bolt": m_bolt, "rise": m_rise, "heart": m_heart, "star": m_star, "squad": m_squad, "stack": m_stack, "coin": m_coin, "x2": _dots(2), "x3": _dots(3)}
CORNER_K = .46               # gi:/seam: 角标的缩放


def corner(body: str, cx=404, cy=404, k=CORNER_K) -> str:
    """任意字形当角标：缩到 k，先画一遍纸色粗描边当晕边，再画墨。"""
    t = f"translate({cx - 256 * k:.1f} {cy - 256 * k:.1f}) scale({k})"
    w = 2 * HALO / k
    return (f'<g transform="{t}" color="{PAPER}" fill="{PAPER}" stroke="{PAPER}" stroke-width="{w:.0f}" stroke-linejoin="round">{body}</g>'
            f'<g transform="{t}">{body}</g>')


def place(body: str, k: float, tx: float, ty: float) -> str:
    return f'<g transform="translate({tx:.1f} {ty:.1f}) scale({k})">{body}</g>'


def parts(name: str) -> tuple[str, list[str]]:
    """"base+mark+mark" → (base, [marks])；gi:<名字> / seam:<名字> 是拿别的字形当角标。"""
    b, *m = name.split("+")
    return b, m


def compose(base_body: str, mark: str, resolve=None) -> str:
    """mark："rise" / "heart" / "star" / "squad" / "stack"（右下角布标，基底缩到 .82 靠左上）、
    "pips2..5"（底部一排点，基底缩到 .76 居中靠上）、"pips3+star" 之类可以用 + 叠加（星在右上）。"""
    ms = mark.split("+")
    head = ms[0]
    if head.startswith("pips"):
        k = .76
        out = place(base_body, k, 256 - 256 * k, 0) + pips(int(head[4:]))
    elif head.endswith("@tl"):                # 基底的要紧部分在右下（例如布带上的第一针）时，布标改钉在左上
        k = .82
        out = place(base_body, k, 512 - 512 * k, 512 - 512 * k) + _mark(head[:-3], resolve, 108, 108)
    else:
        k = .82
        out = place(base_body, k, 0, 0) + _mark(head, resolve)
    for extra in ms[1:]:
        out += _mark(extra, resolve, 420, 96, .8)
    return out


def _mark(m, resolve, cx=404, cy=404, s=1.0):
    if ":" in m:
        return corner(resolve(m.split(":", 1)[1]), cx, cy, CORNER_K * s)
    return MARKS[m](cx=cx, cy=cy, s=s)
