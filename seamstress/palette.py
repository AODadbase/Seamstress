"""玩家色板（ui-spec v6.3 §3.0.1）：五个身份色 + 队伍平均线的中性色，分配规则，以及"分得清"的自动检查。

- 值只在这里登记一次（`PLAYER` / `AVG`），`charts.REPORT_STYLE` 和 `ui/index.html` 的 `:root` 与它逐个比对（测试）。
- `assign(rows, mode)`：同一局同一个人在走势 / 雷达 / 对比 / 排名色条 / App 里是同一个色。
  峡谷按分路（敌我同分路同色，靠实线 / 虚线区分）；大乱斗按队内名次；斗魂按队内顺序取 p-1 / p-2 / p-4。
- `report()`：两两 CIEDE2000（正常视觉 + Machado 2009 严重度 1.0 的三种二色视觉）和对底色的对比度；
  `check()` 按规格门槛返回不达标的条目（空 = 通过）。纯标准库，不依赖 Pillow。
"""
from __future__ import annotations

import math

PLAYER = {"p1": "#9CE1FF", "p2": "#FBA243", "p3": "#369C86", "p4": "#9A55F0", "p5": "#C64A2C"}
AVG = "#8C96B4"
TOKENS = {"p1": "--p-1", "p2": "--p-2", "p3": "--p-3", "p4": "--p-4", "p5": "--p-5", "pavg": "--p-avg"}
LANE = {"TOP": "p5", "JUNGLE": "p3", "MIDDLE": "p4", "BOTTOM": "p2", "UTILITY": "p1"}
ORDER = ("p1", "p2", "p3", "p4", "p5")
ARENA = ("p1", "p2", "p4", "p3", "p5")
LANE_SLOT = {"TOP": "top", "JUNGLE": "jungle", "MIDDLE": "mid", "BOTTOM": "bot", "UTILITY": "support"}
# 色名（下拉选项的说明里写，让人能按颜色找线）
NAMES = {"zh": {"p1": "天蓝", "p2": "橙", "p3": "青绿", "p4": "紫", "p5": "朱红", "pavg": "灰"},
         "en": {"p1": "sky blue", "p2": "orange", "p3": "teal", "p4": "purple", "p5": "vermilion", "pavg": "grey"}}
# 门槛（规格 §3.0.1 / 验收 C8）
MIN_CVD, MIN_NORMAL, MIN_CONTRAST, MIN_AVG, MIN_ACCENT = 20.0, 25.0, 3.0, 12.0, 15.0

# Machado, Oliveira & Fernandes 2009，严重度 1.0（线性 RGB 上的 3×3）
CVD = {
    "protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    "tritan": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900)),
}
VISIONS = ("normal", "deutan", "protan", "tritan")


def assign(rows: list, mode: str = "") -> list:
    """给每一行写上 `color`（"p1"…"p5"）。rows 可以是一队也可以是全场：按 `group`（队）分别分配，行内顺序 = 队内顺序。
    mode："arena" / "lane"（峡谷）/ "order"（大乱斗）；不传 → 有分路的按分路，否则按顺序。
    峡谷：分路对得上的先拿自己分路的色；分路缺失 / 同队重复的人按顺序拿剩下的色。"""
    groups: dict = {}
    for r in rows:
        groups.setdefault(r.get("group", 0), []).append(r)
    for rs in groups.values():
        kind = mode or ("lane" if any(LANE.get(str(r.get("role") or "").upper()) for r in rs) else "order")
        if kind == "arena":
            for i, r in enumerate(rs):
                r["color"] = ARENA[i % len(ARENA)]
            continue
        used: set = set()
        if kind == "lane":
            for r in rs:
                c = LANE.get(str(r.get("role") or "").upper())
                r["color"] = c if c and c not in used else ""
                used.add(r["color"])
        else:
            for r in rs:
                r["color"] = ""
        rest = [c for c in ORDER if c not in used]
        for r in rs:
            if not r["color"]:
                r["color"] = rest.pop(0) if rest else ORDER[len(used) % len(ORDER)]
                used.add(r["color"])
    return rows


def slots(rows: list, side: str) -> list:
    """走势下拉 / App 开关用的稳定名字：`us:top` / `them:support`；分路缺失或重复 → `us:p<n>`（n = 队内序号，1 起）。"""
    out, seen = [], set()
    for i, r in enumerate(rows):
        lane = LANE_SLOT.get(str(r.get("role") or "").upper())
        s = f"{side}:{lane}" if lane and lane not in seen else f"{side}:p{i + 1}"
        seen.add(lane)
        out.append(s)
    return out


# ---------------------------------------------------------------- 色差
def _rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def simulate(hex_: str, vision: str) -> tuple:
    """→ 线性 RGB（0–1）。vision = normal / deutan / protan / tritan。"""
    r, g, b = (_lin(c) for c in _rgb(hex_))
    if vision == "normal":
        return r, g, b
    m = CVD[vision]
    return tuple(min(1.0, max(0.0, m[i][0] * r + m[i][1] * g + m[i][2] * b)) for i in range(3))


def lab(lin: tuple) -> tuple:
    r, g, b = lin
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116          # noqa: E731
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def de2000(a: tuple, b: tuple) -> float:
    """CIEDE2000（Sharma, Wu & Dalal 2005）。"""
    L1, a1, b1 = a
    L2, a2, b2 = b
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt(Cm ** 7 / (Cm ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1 = math.degrees(math.atan2(b1, a1p)) % 360 if C1p else 0.0
    h2 = math.degrees(math.atan2(b2, a2p)) % 360 if C2p else 0.0
    dL, dC = L2 - L1, C2p - C1p
    if C1p * C2p == 0:
        dh = 0.0
    elif abs(h2 - h1) <= 180:
        dh = h2 - h1
    else:
        dh = h2 - h1 - 360 if h2 > h1 else h2 - h1 + 360
    dH = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dh / 2))
    Lm, Cpm = (L1 + L2) / 2, (C1p + C2p) / 2
    if C1p * C2p == 0:
        hm = h1 + h2
    elif abs(h1 - h2) <= 180:
        hm = (h1 + h2) / 2
    else:
        hm = (h1 + h2 + 360) / 2 if h1 + h2 < 360 else (h1 + h2 - 360) / 2
    T = (1 - 0.17 * math.cos(math.radians(hm - 30)) + 0.24 * math.cos(math.radians(2 * hm))
         + 0.32 * math.cos(math.radians(3 * hm + 6)) - 0.20 * math.cos(math.radians(4 * hm - 63)))
    dth = 30 * math.exp(-(((hm - 275) / 25) ** 2))
    Rc = 2 * math.sqrt(Cpm ** 7 / (Cpm ** 7 + 25.0 ** 7))
    Sl = 1 + 0.015 * (Lm - 50) ** 2 / math.sqrt(20 + (Lm - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cpm, 1 + 0.015 * Cpm * T
    Rt = -math.sin(math.radians(2 * dth)) * Rc
    return math.sqrt((dL / Sl) ** 2 + (dC / Sc) ** 2 + (dH / Sh) ** 2 + Rt * (dC / Sc) * (dH / Sh))


def delta(h1: str, h2: str, vision: str = "normal") -> float:
    return de2000(lab(simulate(h1, vision)), lab(simulate(h2, vision)))


def contrast(h1: str, h2: str) -> float:
    lum = lambda h: sum(k * _lin(c) for k, c in zip((0.2126, 0.7152, 0.0722), _rgb(h)))      # noqa: E731
    a, b = sorted((lum(h1), lum(h2)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def report(colors: dict | None = None, avg: str = AVG, faces: tuple = ("#141D45", "#0D1430"),
           accents: tuple = ("#E8C77A", "#C9B8F0")) -> dict:
    """{"pairs": {(a, b): {vision: ΔE}}, "min": {vision: 最小 ΔE}, "contrast": {色: [对每个底色]}, "avg": 平均线与五色的最小 ΔE,
    "accent": 五色与金 / 薰衣草的最小 ΔE（正常视觉）}。"""
    colors = dict(colors or PLAYER)
    keys = list(colors)
    pairs = {(a, b): {v: delta(colors[a], colors[b], v) for v in VISIONS} for i, a in enumerate(keys) for b in keys[i + 1:]}
    return {"pairs": pairs, "min": {v: min(p[v] for p in pairs.values()) for v in VISIONS},
            "contrast": {k: [contrast(c, f) for f in faces] for k, c in list(colors.items()) + [("pavg", avg)]},
            "avg": min(delta(avg, c, v) for c in colors.values() for v in VISIONS),
            "accent": min(delta(x, c) for x in accents for c in colors.values())}


def check(colors: dict | None = None, avg: str = AVG, **kw) -> list:
    """按规格门槛检查；返回不达标的说明（空列表 = 通过）。"""
    rep = report(colors, avg, **kw)
    bad = []
    for (a, b), d in rep["pairs"].items():
        for v in VISIONS:
            need = MIN_NORMAL if v == "normal" else MIN_CVD
            if d[v] < need:
                bad.append(f"{a}/{b} {v} ΔE {d[v]:.1f} < {need}")
    for k, cs in rep["contrast"].items():
        if min(cs) < MIN_CONTRAST:
            bad.append(f"{k} contrast {min(cs):.2f} < {MIN_CONTRAST}")
    if rep["avg"] < MIN_AVG:
        bad.append(f"avg ΔE {rep['avg']:.1f} < {MIN_AVG}")
    if rep["accent"] < MIN_ACCENT:
        bad.append(f"accent ΔE {rep['accent']:.1f} < {MIN_ACCENT}")
    return bad
