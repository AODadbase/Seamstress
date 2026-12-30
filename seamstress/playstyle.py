"""评分 v4（SV 4）：按本局打法定权重、强项加成、致命短板、分布校准（George 2026-12-27）。

只用于召唤师峡谷 5v5（`score8` 的 `sr` 档案、整局评分，不用于领先曲线的分钟快照）。
斗魂、大乱斗和其他模式仍走 `score8._totals` 的原逻辑。

四层，都在内部 0–100 上做（显示 3.0–16.0 的换算仍只在 `score8.disp`）：

1. **打法**（7 种）：不按位置死套权重，看这名玩家**本局在全场做了什么**：输出、经济、击杀、承伤、控制、治疗护盾、视野、
   助攻各自 ÷ 全场平均（`signature`；视野 / 治疗护盾按「突出」算，见 `SIG_REF`），每种打法取它几项特征的平均
   （前排 / 战士取几何平均：两项都要有；刺客要「用不多的输出换击杀、自己不挨打」），softmax 混合成占比（`mix`，边界上
   分数连续不跳）；总权重 = (1 − MIX) × 分路权重 + MIX × 按占比混合的打法权重。存活、KDA 是结果不是打法，不参与识别；
   光挨打不算强项：承伤按存活渐变计入（`tank_gate`，存活 30 → 0、55 → 全算）。标签取占比最大且有强项的打法
   （占比 ≥ `LABEL_MIN` 的也可），都没有 → 「无明显强项」。
2. **强项加成**：取**所有打法里最强的一组**（与混合占比无关：多做一件事改变了打法，强项加成不会因此变少）：
   核心维里最好两维的**不封顶**分超过 `PEAK_AT` 的部分 × `PEAK_K`，加「小维度全场第一 / 第二」（第一每项 +3、领先
   第二名越多越高、并列时等于第二名的 +1.2，连续不跳；还要比同分路常态好：小维度分 60 → 80 渐变，辅助插眼 / 助攻
   全场最多不算；合计封顶 `BEST_CAP`）。
3. **致命短板**（不被平均掉）：每 10 分钟死亡超过同分路中位数的部分 × `DEATH_SLOPE`；KDA 不到 1 / 0.6 时按差几个
   「击杀 + 助攻」渐变扣（死得少的人整体减轻，多一个助攻不跳分）；整体 × `FATAL_K`；每条命输出分（非辅助还看参团率）
   高时最多减半（`OFFSET_K`，刺客 / 突进位死得多但换得多；辅助参团率天然高，不算）。
3½. **对位**（`lane_edge`）：和同分路对手逐维比发育 / KDA / 输出 / 承伤，压过对手加、被压扣，校准后封顶 +0.8 / −0.6。
4. **分布校准**：表现指数按分路各一张分位表（`CAL`，含无分路的合并表 `""`）映射到目标分布（显示均值 10.0、σ 2.5，
   上尾 p95 / p98 / p99 单独定）；最低一档以下压缩到 0、最高一档以上压缩到 100（不会并列 3.0 / 16.0）；
   输的人超过 14.0 的部分减半。

系数和分位表来自 Riot Match-V5 去名对局（calib-data 分支，NA，铁到王者 510 局；偶数局拟合、奇数局验证），
早期版本用 OP.GG 公开对局（478 局，缺视野 / 减伤 / 治疗护盾）。脚本 `tools/score_calib.py`，报告在网络盘 `score-rework/`。
"""
from __future__ import annotations

import math

DIMS = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
MIX = 0.6                    # 打法权重占比（其余是分路权重）
PEAK_AT, PEAK_K = 70.0, 0.35
UNCAP = 160.0                # 不封顶分的上限
BEST_FIRST, BEST_SECOND, BEST_CAP = 3.0, 1.2, 9.0
BEST_NORM = (60.0, 80.0)
FATAL_K, DEATH_SLOPE, DEATH_THR = 1.5, 15.0, 1.0
# (KDA 起点, 渐变宽度, 满额)：差多少个「击杀 + 助攻」才到起点，按 宽度 × max(死亡, 5) 个渐变扣满（累加）。
# 按个数而不是比值渐变：死 2 次时多一个助攻 KDA 就涨 0.5，按比值会一步走完；死得少（< KDA_DEATHS_FULL）整体再按比例减轻
KDA_PEN = ((1.0, 1.0, 5.0), (0.6, 0.6, 4.0))
KDA_DEATHS_FULL = 4.0
OFFSET_K, OFFSET_FROM, OFFSET_SPAN = 0.5, 55.0, 35.0
NO_STRENGTH = 50.0
LOSE_KNEE = (14.0 - 3.0) / 0.13          # 显示 14.0 对应的内部分
LOSE_K = 0.5
TANK_NEEDS_SURVIVE = 50.0             # 旧 archetype(d) 路径用
TANK_GATE = (30.0, 55.0)              # 存活维从 30 到 55：承伤算强项的比例从 0 渐变到 1（光挨打不算强项；送的人不标前排）


def tank_gate(surv) -> float:
    if surv is None:
        return 1.0
    lo, hi = TANK_GATE
    return max(0.0, min(1.0, (surv - lo) / (hi - lo)))
# 对线对比：逐维差（内部分）→ 表现指数 ±（在校准前加，两头照样被压缩、不会顶到 16.0）；
# 中段约合显示 +0.8 / −0.6（分位表中段斜率约 0.7；压过对手给的比被压扣的略多）
LANE_W = {"farm": .30, "kda": .30, "dmg": .25, "tank": .15}
LANE_DEAD, LANE_FULL = 8.0, 40.0
LANE_UP, LANE_DOWN = 0.8 / 0.13 / 0.7, 0.6 / 0.13 / 0.7
LANE_CAP = (0.8 / 0.13, 0.6 / 0.13)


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
    "assassin":  (("kda", "dmg"),         _w(kda=.28, dmg=.20, support=.14, survive=.12, map=.08, farm=.08, cc=.05, tank=.05)),
}
ARCH_NAMES = {
    "zh": {"carry": "输出核心", "bruiser": "战士", "frontline": "前排", "engage": "开团", "enchanter": "保排",
           "vision": "视野游走", "assassin": "刺客", "none": "无明显强项"},
    "en": {"carry": "Carry", "bruiser": "Bruiser", "frontline": "Frontline", "engage": "Engage", "enchanter": "Enchanter",
           "vision": "Vision & roam", "assassin": "Assassin", "none": "No clear strength"},
}
# 「全场最好」看的小维度（按维度）
BEST_SUBS = {"kda": ("kills", "kda_ratio"), "dmg": ("dmg_pm", "dmg_share"), "farm": ("gold_pm", "cs_pm"),
             "tank": ("tank_pm", "taken_pm"), "cc": ("cc_pm",), "support": ("kp", "assists", "heal_shield"),
             "map": ("vis_pm", "wards_pm"), "survive": ("alive",)}

# 分位表：{分路: ((表现指数, 目标内部分), …)}，按指数升序。由 tools/score_calib.py 从校准样本生成。
from .playstyle_cal import CAL, GAP_K, RESCALE  # noqa: E402  由 tools/score_calib.py 生成
CAL_PCTS = (1, 2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98, 99)
CAL_MU, CAL_SD = 53.8, 19.2              # 目标：显示均值 10.0、σ 2.5
# 上尾目标单独定（正态的 p99 = 显示 15.8，最高 1% 会挤在 15.8–16.0 并列）：p95 14.1、p98 14.8、p99 15.2，再往上压缩到 16.0
CAL_TARGET = {95: 85.0, 98: 90.5, 99: 93.5}
TOP_SOFT = 2.5                           # 上尾压缩的放缓倍数（越大越不容易挤到 16.0）


# 打法识别看「这局在全场做了什么」：每项 = 本人原始值 ÷ 全场平均（1.0 = 平均），不看分路基线
# （分路归一化后人人都在 50 附近，辅助会被认成输出核心）。存活、KDA 是结果不是打法，不参与识别。
SIG_SUBS = {"dmg": ("dmg_pm",), "gold": ("gold_pm",), "kill": ("kills",), "tank": ("tank_pm", "taken_pm"),
            "cc": ("cc_pm",), "heal": ("heal_shield",), "vis": ("vis_pm",), "ast": ("assists",)}
# 特征重复写 = 加倍：保排 / 视野主要看治疗护盾 / 视野本身（光助攻多的 ADC 不会被认成视野游走）；刺客看击杀
SIG = {"carry": ("dmg", "gold", "kill"), "bruiser": ("dmg", "tank"), "frontline": ("tank", "cc"),
       "engage": ("cc", "ast"), "enchanter": ("heal", "heal", "ast"), "vision": ("vis", "vis", "ast"),
       "assassin": ("kill", "kill", "ast")}
SIG_CAP = 3.0
SIG_GEO = frozenset({"frontline", "bruiser"})
# 只有少数人有的特征，除以全场平均会把人人都放大（Riot 510 局：辅助的视野人人约 2.1 倍、Leona 的治疗护盾中位 17/分也有 1.8 倍）：
# (平均的倍数, 下限)。视野按 2 倍全场平均算「突出」；治疗护盾至少按 120/分算（Lulu 中位 276、Soraka 935、Thresh 66）
SIG_REF = {"vis": (2.0, 0.0), "heal": (1.0, 120.0)}
SOFT_T = 0.10              # 打法混合的温度：两种打法识别分差 0.1 → 权重比 e : 1（边界上分数连续，不跳）
FIT_K = 3.0                # 打法占比里「按这种打法算的分」的分量（见 mix）
SOFT_MIN = 0.03            # 混合里占比小于这个的打法不算
LABEL_MIN = 0.2            # 标签：占比最大的打法没有强项时，占比 ≥ 这个的打法也可以拿来当标签


def signature(S, res: dict, i: int, pv=None) -> dict:
    """{特征: 本人 ÷ 全场平均}。读不到的特征不给。承伤按存活打折（tank_gate）；视野 / 治疗护盾按 SIG_REF 算突出程度。"""
    out = {}
    for f, mids in SIG_SUBS.items():
        for mid in mids:
            col = res["raw"].get(mid)
            if not col or col[i] is None:
                continue
            xs = [v for v in col if v is not None]
            mean = sum(xs) / len(xs) if xs else 0.0
            if len(xs) >= 4 and mean > 0:
                ref = max(mean * SIG_REF.get(f, (1.0, 0.0))[0], SIG_REF.get(f, (1.0, 0.0))[1])
                out[f] = max(0.0, min(SIG_CAP, col[i] / ref))
                break
    if "tank" in out:
        out["tank"] *= tank_gate(res["dims"][i].get("survive"))
    return out


def mix(sig: dict, fit: dict | None = None) -> dict:
    """{打法: 占比}（和为 1）。缺特征的打法不参加；一个特征都没有 → 全给 carry。"""
    sc = {}
    for a, fs in SIG.items():
        xs = [sig[f] for f in fs if f in sig]
        if len(xs) == len(fs) or (a == "carry" and len(set(f for f in fs if f in sig)) >= 2):
            # 两项都要有：前排 = 承伤 × 控制、战士 = 输出 × 承伤 取几何平均（控制高的法师、光挨打的人不会被认成前排）
            sc[a] = math.sqrt(max(0.0, xs[0]) * max(0.0, xs[1])) if a in SIG_GEO else sum(xs) / len(xs)
    if "assassin" in sc:
        # 刺客 = 用不多的输出换击杀、自己不挨打；输出比击杀更突出（输出核心）或很能扛（战士 / 前排）都不算
        kill, dmg, tank = min(2.0, sig.get("kill", 0.0)), sig.get("dmg", 0.0), sig.get("tank", 0.0)
        sc["assassin"] = (2 * kill + sig.get("ast", 0.0)) / 3       # 击杀封顶 2.0：高击杀的 ADC 不靠击杀数压过输出核心
        sc["assassin"] *= min(1.0, kill / (1.5 * dmg)) if dmg > 0 else 1.0
        sc["assassin"] -= 0.5 * max(0.0, tank - 1.0)
    if not sc:
        return {"carry": 1.0}
    if fit:                                    # 打法占比也看「按这种打法算这人的分」（÷ 100 × FIT_K）：多做一件事把占比推向
        sc = {a: v + FIT_K * fit.get(a, 0.0) / 100.0 for a, v in sc.items()}   # 自己更弱的打法时会被拉住，不掉分
    top = max(sc.values())
    e = {a: math.exp((v - top) / SOFT_T) for a, v in sc.items()}
    z = sum(e.values())
    p = {a: v / z for a, v in e.items() if v / z >= SOFT_MIN}
    z = sum(p.values())
    return {a: v / z for a, v in p.items()}


def archetype(d: dict, sig: dict | None = None) -> str:
    """打法 id。有 signature → 混合里占比最大的；只有 {维: 分}（旧调用 / 没有原始值）→ 按维度分。"""
    if sig:
        p = mix(sig)
        return max(p, key=p.get)
    d = dict(d)
    if d.get("tank") is not None and (d.get("survive") or 0.0) < TANK_NEEDS_SURVIVE:
        d["tank"] = 0.0                     # 归类时不算这一维（权重里照常参与）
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


def lobby_best(S, res: dict, i: int, arch: str, gate: float = 1.0, seconds: list | None = None) -> tuple[float, list]:
    """(加分, [全场第一的小维度 id])。只看这种打法的核心维 + 击杀 / 输出。并列第一 = 第二名的加分，领先越多越接近满额（连续）；承伤按存活打折。"""
    dims = set(ARCH[arch][0]) | {"kda", "dmg"}
    b, firsts = 0.0, []
    for d in DIMS:
        if d not in dims:
            continue
        g = gate if d == "tank" else 1.0        # 送的人挨打最多不算「全场第一」（按存活渐变，不一刀切）
        if g <= 0:
            continue
        for mid in BEST_SUBS.get(d, ()):
            col = res["raw"].get(mid)
            if not col or col[i] is None:
                continue
            # 全场第一还要比同分路常态好（辅助的插眼 / 助攻在全场本来就最多，不算强项）：小维度分 60 → 0，80 起拿满
            nc = (res.get("norms") or {}).get(mid)
            q = 1.0 if not nc or nc[i] is None else max(0.0, min(1.0, (nc[i] - BEST_NORM[0]) / (BEST_NORM[1] - BEST_NORM[0])))
            if q <= 0:
                continue
            sign = -1.0 if S.BY_ID[mid].kind == "lo" else 1.0
            vals = sorted((sign * v for v in col if v is not None), reverse=True)
            me = sign * col[i]
            if len(vals) < 4 or (sign > 0 and me <= 0):
                continue
            if me >= vals[0]:
                # 领先第二名的比例 lead：并列（lead = 1）= 第二名的加分，领先 10% 起拿满第一名的加分（× lead，最多 2）。连续，不跳
                lead = min(2.0, me / vals[1]) if sign > 0 and vals[1] > 0 else (2.0 if me > vals[1] else 1.0)
                ramp = min(1.0, (lead - 1.0) / 0.1)
                b += g * q * (BEST_SECOND + (BEST_FIRST * lead - BEST_SECOND) * ramp)
                if ramp > 0 and g * q >= 0.5:
                    firsts.append(mid)
                elif seconds is not None:          # 并列第一 / 领先太少：按第二名算，原因写「前二」
                    seconds.append(mid)
            elif me >= vals[1]:
                b += g * q * BEST_SECOND
                if seconds is not None:
                    seconds.append(mid)
    return min(BEST_CAP, b), firsts


def fatal(S, gv, res: dict, i: int, pv, baselines) -> tuple[float, list]:
    """致命短板（内部分，已乘 FATAL_K）与原因 ["deaths", "kda"]。单独拿出来便于测试（PM：「死得多但换得多」要有测试）。"""
    deaths = S._n(pv, "deaths")
    kda = (S._n(pv, "kills") + S._n(pv, "assists")) / max(1.0, deaths)
    dpm = deaths / gv.mins * 10
    ref = (baselines.get("deaths", pv.role) or (1.8,))[0] or 1.8
    why = []
    over = max(0.0, dpm / ref - DEATH_THR)
    pen = DEATH_SLOPE * over
    if over > 0:
        why.append("deaths")
    ka = S._n(pv, "kills") + S._n(pv, "assists")
    for lim, span, full in KDA_PEN:
        short = lim * max(1.0, deaths) - ka
        if short > 0:
            pen += full * min(1.0, short / (span * max(deaths, 5.0))) * min(1.0, deaths / KDA_DEATHS_FULL)
            if "kda" not in why:
                why.append("kda")
    # 死得多但换得多（刺客 / 突进）减轻扣分。辅助的参团率天然就高，只看每条命的输出（George 的「辅助狂送但视野好」，目标分数待他确认）
    offs = ("dmg_death",) if pv.role == "UTILITY" else ("dmg_death", "kp")
    prod = max([x for x in (res["norms"].get(m, [None] * (i + 1))[i] for m in offs) if x is not None] or [0.0])
    off = OFFSET_K * min(1.0, max(0.0, (prod - OFFSET_FROM) / OFFSET_SPAN))
    pen *= FATAL_K * (1 - off)
    return pen, why


def index(S, gv, res: dict, i: int, pv, baselines) -> tuple[float, dict]:
    """(表现指数, 分解)。分解：arch / weak（核心维都不到 NO_STRENGTH）/ peak / best / firsts / pen / why。"""
    d = {k: v for k, v in res["dims"][i].items() if v is not None}
    rw0 = S.ROLE_W.get(pv.role, S.ROLE_W[""])

    def t_of(aw):
        ww = {k: (1 - MIX) * rw0[k] + MIX * aw[k] for k in d}
        z = sum(ww.values())
        return sum(ww[k] * d[k] for k in d) / z if z > 0 else 0.0
    p = mix(signature(S, res, i, pv), {a: t_of(ARCH[a][1]) for a in ARCH})
    arch = max(p, key=p.get)
    rw = S.ROLE_W.get(pv.role, S.ROLE_W[""])
    w = {k: (1 - MIX) * rw[k] + MIX * sum(q * ARCH[a][1][k] for a, q in p.items()) for k in d}
    tw = sum(w.values())
    t = sum(w[k] * d[k] for k in d) / tw if tw > 0 else 0.0
    gate = tank_gate(d.get("survive"))
    unc = {k: (uncapped_dim(S, gv, res, i, pv, k, baselines) or d[k]) for k in d}
    if "tank" in unc:
        unc["tank"] *= gate
    # 强项加成取所有打法里最强的那组（不按混合占比摊）：多做一件事改变了打法占比，也不会让强项加成变少
    peak, best, firsts, pdims, secs = 0.0, 0.0, [], [], []
    for a in ARCH:
        top = sorted(((unc[k], k) for k in ARCH[a][0] if k in unc), reverse=True)[:2]
        pk = PEAK_K * max(0.0, (sum(v for v, _ in top) / len(top) if top else 0.0) - PEAK_AT)
        sc = []
        b, f = lobby_best(S, res, i, a, gate, sc)
        if pk + b > peak + best:
            peak, best, firsts, secs = pk, b, f, sc
            pdims = [k for v, k in top if v > PEAK_AT] if pk > 0 else []
    pen, why = fatal(S, gv, res, i, pv, baselines)
    eff = {**d, **({"tank": d["tank"] * gate} if "tank" in d else {})}

    def strong(a):
        return any(k in eff for k in ARCH[a][0]) and max(eff[k] for k in ARCH[a][0] if k in eff) >= NO_STRENGTH
    # 标签：占比最大的打法有强项就用它；否则看混合里占比 ≥ LABEL_MIN 的其他打法；都没有 → 无明显强项
    shown = next((a for a in sorted(p, key=p.get, reverse=True) if (a == arch or p[a] >= LABEL_MIN) and strong(a)), None)
    if shown is None:                         # 再退一步：混合里（像的打法）核心维最强的那种，只要它有强项
        cand = max(p, key=lambda a: max([eff[k] for k in ARCH[a][0] if k in eff] or [0.0]))
        shown = cand if strong(cand) else None
    weak = shown is None
    return t + peak + best - pen, {"arch": "none" if weak else shown, "w_arch": arch, "mix": p, "peak": peak, "best": best,
                                   "firsts": firsts, "seconds": secs, "peak_dims": pdims, "pen": pen, "why": why}


def calibrate(role: str, x: float) -> float:
    """表现指数 → 内部 0–100（分路分位表；最低一档以下指数压缩）。"""
    k = CAL.get(role) or CAL.get("")
    if math.isnan(x):
        return 0.0
    if math.isinf(x):
        return 100.0 if x > 0 else 0.0
    if not k:
        return max(0.0, min(100.0, x))
    if x <= k[0][0]:
        x0, y0 = k[0]
        s = max(1e-6, k[2][0] - k[0][0]) * 1.5
        return max(0.0, y0 * math.exp(-(x0 - x) / s))
    if x >= k[-1][0]:                         # 最高一档以上同样压缩（斜率连续，逼近 100 但不并列封顶）
        (x0, y0), (x1, y1) = k[-2], k[-1]
        slope = (y1 - y0) / (x1 - x0) if x1 > x0 else 1.0
        room = max(0.0, 100.0 - y1)
        return y1 + room * (1 - math.exp(-(x - x1) * slope / (TOP_SOFT * room))) if room > 0 and slope > 0 else min(100.0, y1)
    else:
        j = next(j for j in range(1, len(k)) if x <= k[j][0])
        (x0, y0), (x1, y1) = k[j - 1], k[j]
    y = y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 != x0 else y0
    return max(0.0, min(100.0, y))


def lane_edge(gv, res: dict, i: int, pv) -> tuple[float, list]:
    """对线对比（George 2026-12-27）：和同分路对手逐维比（发育 / KDA / 输出 / 承伤），−1…1，以及明显胜出 / 落后的维度。
    差不到 LANE_DEAD 分不算；差 LANE_FULL 分算满。没有对手（无分路、对手挂机）→ (0, [])。"""
    opp = getattr(pv, "opp", None)
    if opp is None or getattr(opp, "afk", False):
        return 0.0, []
    try:
        j = next(j for j, q in enumerate(gv.pvs) if q is opp)
    except StopIteration:
        return 0.0, []
    me, op = res["dims"][i], res["dims"][j]
    num = den = 0.0
    dims = []
    for k, w in LANE_W.items():
        a, b = me.get(k), op.get(k)
        if a is None or b is None:
            continue
        g = a - b
        s = 0.0 if abs(g) < LANE_DEAD else math.copysign(min(1.0, (abs(g) - LANE_DEAD) / (LANE_FULL - LANE_DEAD)), g)
        if s:
            dims.append((k, round(s, 2)))
        num += w * s
        den += w
    return (num / den if den else 0.0), dims


def final(role: str, x: float, win: bool, edge: float = 0.0) -> float:
    y = calibrate(role, x)
    if edge:                                  # 对位：在校准前加（两头照样压缩），实际影响再夹到 +0.8 / −0.6 显示分以内
        d = calibrate(role, x + (LANE_UP if edge > 0 else LANE_DOWN) * edge) - y
        y = max(0.0, min(100.0, y + max(-LANE_CAP[1], min(LANE_CAP[0], d))))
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
        edge, ldims = lane_edge(gv, res, i, pv)
        y = final(pv.role, x, win, edge)
        tots.append(y)
        # 分解按校准后的实际影响写（拿掉这一项后最终分差多少），不是校准前的加减量
        k = S.DISP_K
        up = y - final(pv.role, x - b["peak"] - b["best"], win, edge)
        down = final(pv.role, x + b["pen"], win, edge) - y
        lane = y - final(pv.role, x, win, 0.0)
        brks.append({"arch": b["arch"], "peak": round(max(0.0, up) * k, 1), "pen": round(max(0.0, down) * k, 1),
                     "lane": round(lane * k, 1), "lane_dims": ldims, "firsts": b["firsts"],
                     "seconds": b.get("seconds", []), "peak_dims": b.get("peak_dims", []), "why": b["why"]})
    return tots, brks


# 分解里「为什么」的说法（George 2026-12-30：详情里写清楚为什么加分、为什么扣分）
FIRST_NAMES = {
    "zh": {"kills": "击杀最多", "kda_ratio": "KDA 最高", "dmg_pm": "分均伤害最高", "dmg_share": "伤害占比最高",
           "gold_pm": "分均经济最高", "cs_pm": "补刀最多", "tank_pm": "分均承伤最高", "taken_pm": "承伤最多",
           "cc_pm": "控制最多", "kp": "参团率最高", "assists": "助攻最多", "heal_shield": "治疗护盾最多",
           "vis_pm": "视野得分最高", "wards_pm": "插眼最多", "alive": "存活时间最长"},
    "en": {"kills": "most kills", "kda_ratio": "best KDA", "dmg_pm": "most damage/min", "dmg_share": "top damage share",
           "gold_pm": "most gold/min", "cs_pm": "most CS", "tank_pm": "most tanked/min", "taken_pm": "most damage taken",
           "cc_pm": "most CC", "kp": "top kill participation", "assists": "most assists", "heal_shield": "most heals & shields",
           "vis_pm": "best vision score", "wards_pm": "most wards", "alive": "longest alive"},
}
SUB_NAMES = {   # 「全场前二」用的小项名
    "zh": {"kills": "击杀", "kda_ratio": "KDA", "dmg_pm": "分均伤害", "dmg_share": "伤害占比", "gold_pm": "分均经济", "cs_pm": "补刀",
           "tank_pm": "分均承伤", "taken_pm": "承伤", "cc_pm": "控制", "kp": "参团率", "assists": "助攻", "heal_shield": "治疗护盾",
           "vis_pm": "视野得分", "wards_pm": "插眼", "alive": "存活时间"},
    "en": {"kills": "kills", "kda_ratio": "KDA", "dmg_pm": "damage/min", "dmg_share": "damage share", "gold_pm": "gold/min",
           "cs_pm": "CS", "tank_pm": "tanked/min", "taken_pm": "damage taken", "cc_pm": "CC", "kp": "kill participation",
           "assists": "assists", "heal_shield": "heals & shields", "vis_pm": "vision score", "wards_pm": "wards", "alive": "time alive"},
}
WHY_NAMES = {"zh": {"deaths": "死得太多", "kda": "KDA 太低"}, "en": {"deaths": "too many deaths", "kda": "KDA too low"}}
DIM_NAMES = {"zh": {"farm": "发育", "kda": "KDA", "dmg": "输出", "tank": "承伤", "cc": "控制", "support": "团队贡献",
                    "map": "视野", "survive": "生存"},
             "en": {"farm": "farm", "kda": "KDA", "dmg": "damage", "tank": "tanking", "cc": "CC", "support": "teamplay",
                    "map": "vision", "survive": "survival"}}
LANE_NAMES = DIM_NAMES


def _zh(*bits) -> str:
    """中文和拉丁字母相邻处留一个空格（「全场 KDA 最高」「KDA 被对手压」）。"""
    out = ""
    for b in bits:
        if out and b and (out[-1].isascii() != b[0].isascii()) and out[-1] not in "（、；" and b[0] not in "）、；":
            out += " "
        out += b
    return out


def _why(items, zh: bool, sep: str | None = None) -> str:
    items = [x for x in items if x]
    sep = sep or ("、" if zh else ", ")
    return ("（" + sep.join(items) + "）" if zh else " (" + sep.join(items) + ")") if items else ""


def breakdown_text(brk: dict, lang: str) -> str:
    """「打法：输出核心 · 强项 +1.8（全场分均伤害最高）· 短板 −2.4（死得太多）· 对位 +0.4（KDA、发育压过对手）」。
    括号里是原因：强项 = 全场第一 / 前二的小项 + 打得高的核心维（每份加成都写，一组一句）；短板 = 死太多 / KDA 太低；对位 = 和对手差得明显的维度。没有分解 → ""。"""
    if not brk or not brk.get("arch"):
        return ""
    zh = lang == "zh"
    L = "zh" if zh else "en"
    parts = [("打法：" if zh else "Style: ") + ARCH_NAMES[L].get(brk["arch"], brk["arch"])]
    if brk.get("peak", 0) >= 0.3:                     # 太小的加分像噪音，不写
        # 强项的每一份加成都写，一组一句：全场第一 / 全场前二 / 核心维打得高；组内「、」，组间「；」
        groups = []
        fs = [x for x in (FIRST_NAMES[L].get(m) for m in brk.get("firsts") or ()) if x]
        if fs:
            groups.append(_zh("全场", "、".join(fs)) if zh else ", ".join(fs) + " in the lobby")
        sc = [x for x in (SUB_NAMES[L].get(m) for m in brk.get("seconds") or ()) if x]
        if sc:
            groups.append(_zh("、".join(sc), "全场前二") if zh else ", ".join(sc) + ": top 2 in the lobby")
        ds = [DIM_NAMES[L][k] for k in brk.get("peak_dims") or () if k in DIM_NAMES[L]]
        if ds:
            groups.append(_zh("、".join(ds), "突出") if zh else "strong " + ", ".join(ds))
        fs = groups
        parts.append(("强项 +" if zh else "Strengths +") + f"{brk['peak']:.1f}" + _why(fs, zh, "；" if zh else "; "))
    if brk.get("pen", 0) >= 0.1:
        parts.append(("短板 −" if zh else "Weak spots −") + f"{brk['pen']:.1f}"
                     + _why([WHY_NAMES[L].get(w) for w in brk.get("why") or ()], zh))
    ln = brk.get("lane", 0) or 0
    if abs(ln) >= 0.2:
        ds = sorted((d for d in brk.get("lane_dims") or () if (d[1] > 0) == (ln > 0)), key=lambda d: -abs(d[1]))
        names = [LANE_NAMES[L].get(k, k) for k, _ in ds]        # 同方向的维度全写（按差距大小排）
        tail = ""
        if names:
            tail = ("（" + _zh("、".join(names), "压过对手" if ln > 0 else "被对手压") + "）") if zh else \
                   (" (" + ", ".join(names) + (" ahead of opponent)" if ln > 0 else " behind opponent)"))
        parts.append(("对位 " if zh else "Matchup ") + ("+" if ln > 0 else "−") + f"{abs(ln):.1f}" + tail)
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
