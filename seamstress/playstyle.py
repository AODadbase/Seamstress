"""评分 v4（SV 4）：按本局打法定权重、强项加成、致命短板、分布校准（George 2026-12-27）。

只用于召唤师峡谷 5v5（`score8` 的 `sr` 档案、整局评分，不用于领先曲线的分钟快照）。
斗魂、大乱斗和其他模式仍走 `score8._totals` 的原逻辑。

四层，都在内部 0–100 上做（显示 3.0–16.0 的换算仍只在 `score8.disp`）：

1. **打法**：不按位置死套权重，看这名玩家本局八维里哪种打法的核心维（取其中最好的两维）平均最高，
   归到 6 种打法之一；总权重 = (1 − MIX) × 分路权重 + MIX × 打法权重。光挨打不算强项：存活不到 50 分时
   承伤按 49 封顶参与归类。所有核心维都低于 `NO_STRENGTH` 的人只给「无明显强项」，权重同样按归到的打法算。
2. **强项加成**：打法核心维里最好两维的**不封顶**分（43 杀和 15 杀在封顶分里都是 100）超过 `PEAK_AT` 的部分
   × `PEAK_K`；再加「小维度全场第一 / 第二」（打法核心维 + 击杀 / 输出，第一每项 +3、领先第二名越多越高，
   第二每项 +1.2，合计封顶 `BEST_CAP`）。
3. **致命短板**（不被平均掉）：每 10 分钟死亡超过同分路中位数的部分 × `DEATH_SLOPE`，KDA < 1 再扣、< 0.6 再扣，
   整体 × `FATAL_K`；每条命输出分或参团率分高时最多减半（`OFFSET_K`，刺客 / 突进位死得多但换得多）。
4. **分布校准**：表现指数按分路各一张分位表（`CAL`）映射到目标分布（显示均值 10.0、σ 2.5）；
   最低一档以下指数压缩到 0（不会一堆人并列 3.0）；输的人超过 14.0 的部分减半。

系数和分位表来自 OP.GG 公开对局（2026-12-27，铁到钻石，每个分路 ≥ 800 人；脚本与报告在网络盘
`score-rework/`）。OP.GG 没有视野得分、减伤、治疗护盾和时间线，**视野打法的权重与分位表是临时值**，
等 Riot Match-V5 数据复核。
"""
from __future__ import annotations

import math

DIMS = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
MIX = 0.6                    # 打法权重占比（其余是分路权重）
PEAK_AT, PEAK_K = 70.0, 0.35
UNCAP = 160.0                # 不封顶分的上限
BEST_FIRST, BEST_SECOND, BEST_CAP = 3.0, 1.2, 9.0
FATAL_K, DEATH_SLOPE, DEATH_THR = 1.5, 15.0, 1.0
KDA_PEN = ((1.0, 5.0), (0.6, 4.0))      # KDA 低于这个就扣这么多（累加）
OFFSET_K, OFFSET_FROM, OFFSET_SPAN = 0.5, 55.0, 35.0
NO_STRENGTH = 55.0
LOSE_KNEE = (14.0 - 3.0) / 0.13          # 显示 14.0 对应的内部分
LOSE_K = 0.5
TANK_NEEDS_SURVIVE = 50.0


def _w(**k) -> dict:
    s = sum(k.values())
    return {d: k.get(d, 0.0) / s for d in DIMS}


# 打法：(核心维, 八维权重)。临时：vision（视野游走）
ARCH = {
    "carry":     (("dmg", "farm", "kda"), _w(dmg=.26, farm=.20, kda=.20, survive=.16, support=.07, map=.04, cc=.03, tank=.04)),
    "bruiser":   (("dmg", "tank"),        _w(dmg=.21, tank=.21, kda=.15, survive=.12, farm=.12, support=.09, cc=.06, map=.04)),
    "frontline": (("tank", "cc"),         _w(tank=.26, cc=.17, support=.15, kda=.13, survive=.10, dmg=.09, map=.05, farm=.05)),
    "engage":    (("cc", "support"),      _w(cc=.25, support=.22, kda=.13, tank=.12, map=.12, survive=.07, dmg=.05, farm=.04)),
    "enchanter": (("support", "survive"), _w(support=.30, map=.17, survive=.15, kda=.15, cc=.08, dmg=.07, tank=.04, farm=.04)),
    "vision":    (("map", "support"),     _w(map=.28, support=.22, kda=.15, survive=.11, cc=.10, dmg=.07, tank=.04, farm=.03)),
}
ARCH_NAMES = {
    "zh": {"carry": "输出核心", "bruiser": "战士", "frontline": "前排", "engage": "开团", "enchanter": "保排",
           "vision": "视野游走", "none": "无明显强项"},
    "en": {"carry": "Carry", "bruiser": "Bruiser", "frontline": "Frontline", "engage": "Engage", "enchanter": "Enchanter",
           "vision": "Vision & roam", "none": "No clear strength"},
}
# 「全场最好」看的小维度（按维度）
BEST_SUBS = {"kda": ("kills", "kda_ratio"), "dmg": ("dmg_pm", "dmg_share"), "farm": ("gold_pm", "cs_pm"),
             "tank": ("tank_pm", "taken_pm"), "cc": ("cc_pm",), "support": ("kp", "assists", "heal_shield"),
             "map": ("vis_pm", "wards_pm"), "survive": ("alive",)}

# 分位表：{分路: ((表现指数, 目标内部分), …)}，按指数升序。由 tools/score_calib.py 从校准样本生成。
from .playstyle_cal import CAL, GAP_K, RESCALE  # noqa: E402  由 tools/score_calib.py 生成
CAL_PCTS = (1, 2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98, 99)
CAL_MU, CAL_SD = 53.8, 19.2              # 目标：显示均值 10.0、σ 2.5


def archetype(d: dict) -> str:
    """{维: 分} → 打法 id。"""
    d = dict(d)
    if d.get("tank") is not None and (d.get("survive") or 0.0) < TANK_NEEDS_SURVIVE:
        d["tank"] = min(d["tank"], TANK_NEEDS_SURVIVE - 1)
    best, bs = "carry", -1.0
    for name, (core, _w2) in ARCH.items():
        xs = sorted((d[k] for k in core if d.get(k) is not None), reverse=True)[:2]
        if xs and sum(xs) / len(xs) > bs:
            best, bs = name, sum(xs) / len(xs)
    return best


def _uncapped(kind: str, v: float, base) -> float | None:
    a, b = float(base[0]), float(base[1])
    if kind == "hi" and v > a and b > a:
        return 50 + 40 * (v - a) / (b - a)
    if kind == "lo" and v < a and a > b:
        return 50 + 40 * (a - v) / (a - b)
    if kind == "diff" and b != a and v > a:
        return 50 + 40 * (v - a) / (b - a)
    return None


def uncapped_dim(S, gv, res: dict, i: int, pv, dim: str, baselines) -> float | None:
    """这一维的不封顶分：封顶到 100 的小维度按基线外推（最多 UNCAP），再按原权重平均。只用来算强项加成。"""
    num = den = 0.0
    for mid, col in res["norms"].items():
        m = S.BY_ID[mid]
        if m.dim != dim or col[i] is None or m.bonus:
            continue
        w = m.weight(pv.role)
        if w <= 0:
            continue
        s = col[i]
        if s >= 99.9:
            base = baselines.get(mid, pv.role)
            v = res["raw"][mid][i]
            u = _uncapped(m.kind, v, base) if base and v is not None else None
            if u is not None:
                s = max(s, min(UNCAP, u))
        num += w * s
        den += w
    return num / den if den else None


def lobby_best(S, res: dict, i: int, arch: str) -> tuple[float, list]:
    """(加分, [全场第一的小维度 id])。只看这种打法的核心维 + 击杀 / 输出。"""
    dims = set(ARCH[arch][0]) | {"kda", "dmg"}
    b, firsts = 0.0, []
    for d in DIMS:
        if d not in dims:
            continue
        for mid in BEST_SUBS.get(d, ()):
            col = res["raw"].get(mid)
            if not col or col[i] is None:
                continue
            sign = -1.0 if S.BY_ID[mid].kind == "lo" else 1.0
            vals = sorted((sign * v for v in col if v is not None), reverse=True)
            me = sign * col[i]
            if len(vals) < 4 or (sign > 0 and me <= 0):
                continue
            if me >= vals[0]:
                lead = min(2.0, me / vals[1]) if sign > 0 and vals[1] > 0 else 1.0
                b += BEST_FIRST * lead
                firsts.append(mid)
            elif me >= vals[1]:
                b += BEST_SECOND
    return min(BEST_CAP, b), firsts


def index(S, gv, res: dict, i: int, pv, baselines) -> tuple[float, dict]:
    """(表现指数, 分解)。分解：arch / weak（核心维都不到 NO_STRENGTH）/ peak / best / firsts / pen / why。"""
    d = {k: v for k, v in res["dims"][i].items() if v is not None}
    arch = archetype(d)
    rw = S.ROLE_W.get(pv.role, S.ROLE_W[""])
    aw = ARCH[arch][1]
    w = {k: (1 - MIX) * rw[k] + MIX * aw[k] for k in d}
    tw = sum(w.values())
    t = sum(w[k] * d[k] for k in d) / tw if tw > 0 else 0.0
    core = [(uncapped_dim(S, gv, res, i, pv, k, baselines) or d[k]) for k in ARCH[arch][0] if k in d]
    top = sorted(core, reverse=True)[:2]
    peak = PEAK_K * max(0.0, (sum(top) / len(top) if top else 0.0) - PEAK_AT)
    best, firsts = lobby_best(S, res, i, arch)
    deaths = S._n(pv, "deaths")
    kda = (S._n(pv, "kills") + S._n(pv, "assists")) / max(1.0, deaths)
    dpm = deaths / gv.mins * 10
    ref = (baselines.get("deaths", pv.role) or (1.8,))[0] or 1.8
    why = []
    over = max(0.0, dpm / ref - DEATH_THR)
    pen = DEATH_SLOPE * over
    if over > 0:
        why.append("deaths")
    for lim, p in KDA_PEN:
        if kda < lim:
            pen += p
            if "kda" not in why:
                why.append("kda")
    prod = max([x for x in (res["norms"].get("dmg_death", [None] * (i + 1))[i], res["norms"].get("kp", [None] * (i + 1))[i]) if x is not None]
               or [0.0])
    off = OFFSET_K * min(1.0, max(0.0, (prod - OFFSET_FROM) / OFFSET_SPAN))
    pen *= FATAL_K * (1 - off)
    weak = not core or max(d[k] for k in ARCH[arch][0] if k in d) < NO_STRENGTH
    return t + peak + best - pen, {"arch": "none" if weak else arch, "w_arch": arch, "peak": peak, "best": best,
                                   "firsts": firsts, "pen": pen, "why": why}


def calibrate(role: str, x: float) -> float:
    """表现指数 → 内部 0–100（分路分位表；最低一档以下指数压缩）。"""
    k = CAL.get(role) or CAL.get("")
    if not k:
        return max(0.0, min(100.0, x))
    if x <= k[0][0]:
        x0, y0 = k[0]
        s = max(1e-6, k[2][0] - k[0][0]) * 1.5
        return max(0.0, y0 * math.exp(-(x0 - x) / s))
    if x >= k[-1][0]:
        (x0, y0), (x1, y1) = k[-2], k[-1]
    else:
        j = next(j for j in range(1, len(k)) if x <= k[j][0])
        (x0, y0), (x1, y1) = k[j - 1], k[j]
    y = y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 != x0 else y0
    return max(0.0, min(100.0, y))


def final(role: str, x: float, win: bool) -> float:
    y = calibrate(role, x)
    if not win and y > LOSE_KNEE:
        y = LOSE_KNEE + LOSE_K * (y - LOSE_KNEE)
    return y


def apply(S, gv, res: dict, baselines) -> tuple[list, list]:
    """(新总分, 每人分解 brk)。分解里的 peak / best / pen 换成显示量纲（× 0.13，一位小数），给详情页和评语用。"""
    tots, brks = [], []
    for i, pv in enumerate(gv.pvs):
        if pv.afk or all(v is None for v in res["dims"][i].values()):
            tots.append(0.0)
            brks.append({})
            continue
        x, b = index(S, gv, res, i, pv, baselines)
        x += baselines.bonus(pv, gv, S._lane_score(res["norms"], i, pv.role))     # R211 对位加分照旧
        win = bool(getattr(pv.p, "win", False))
        tots.append(final(pv.role, x, win))
        k = S.DISP_K
        brks.append({"arch": b["arch"], "peak": round((b["peak"] + b["best"]) * k, 1), "pen": round(b["pen"] * k, 1),
                     "firsts": b["firsts"], "why": b["why"]})
    return tots, brks


def breakdown_text(brk: dict, lang: str) -> str:
    """「打法：输出核心 · 强项 +1.8 · 短板 −2.4」。没有分解 → ""。"""
    if not brk or not brk.get("arch"):
        return ""
    zh = lang == "zh"
    parts = [("打法：" if zh else "Style: ") + ARCH_NAMES["zh" if zh else "en"].get(brk["arch"], brk["arch"])]
    if brk.get("peak", 0) >= 0.1:
        parts.append(("强项 +" if zh else "Strengths +") + f"{brk['peak']:.1f}")
    if brk.get("pen", 0) >= 0.1:
        parts.append(("短板 −" if zh else "Weak spots −") + f"{brk['pen']:.1f}")
    return " · ".join(parts)


def th(t3: float, profile: str) -> float:
    """旧（v3）总分门槛 → 这一局该用的门槛：峡谷（v4 总分）按同百分位换算，其他模式原样。"""
    if profile != "sr" or not RESCALE:
        return t3
    k = RESCALE
    if t3 <= k[0][0]:
        return k[0][1]
    for (x0, y0), (x1, y1) in zip(k, k[1:]):
        if t3 <= x1:
            return y0 + (y1 - y0) * (t3 - x0) / (x1 - x0)
    return k[-1][1]


def gap(g3: float, profile: str) -> float:
    """旧总分差门槛（「高于平均多少」）→ v4：峡谷按 σ 之比放大。"""
    return g3 * GAP_K if profile == "sr" else g3
