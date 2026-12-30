"""R211：评分的"期望修正"——按 英雄（在这个分路的常态）/ 对局段位 / 对线对位 调整**基线**，不改结果本身。

每个人、每个小维度一个系数 f（存成 ln f）：基线的 p50 / p90（/ p10）一起乘 f。差值型小维度（对线期补刀差、
经济 + 经验差）不乘系数，而是把"0 = 持平"平移到这个对位的预期差。玩家自己的数值不参与系数的计算，
所以"打得更好分数不会更低"仍然成立；没有任何数据时所有系数都是 1、平移都是 0，结果和 2.1.0 完全一样。

    ln f = clamp(英雄, ±ln 1.5) + clamp(段位, ±ln 1.15)，合计再 clamp 到 ±ln 1.6
    英雄 = (K_PRIOR × 先验 + n × 本机) / (K_PRIOR + n)
        先验：KDA / 击杀用 OP.GG（这个英雄在这个分路的 KDA 与场均击杀 ÷ 分路平均，全段位），没有就用英雄类型表；
              输出 / 承伤 / 控制 / 治疗用英雄类型表（`CLASS_SR`，随软件发布；类型来自 `champ_classes.json`）
        本机：`accum.Store` 里这个英雄在这个分路的加权平均 ÷ 这个分路所有人的加权平均（n = 有效样本数，随版本衰减）
    段位 = TIER_SLOPE[小维度] × (对局平均段位 − T_REF)        （分均补刀 / 经济 / 视野 / 眼）
    对位：边 e ∈ [−1, 1]（> 0 = 这个对位我占优）→ 对线期两个差值小维度的零点平移 e × MATCH_SHIFT × "好"值；
          劣势对位（e < 0）却打出对线优势 → 总分最多 + BONUS_MAX。两边的 e 互为相反数。
    总分：修正后的总分与不修正的总分之差封顶 ±TOTAL_CAP（`score8.rate` 里两种都算一遍）。

大乱斗 / 斗魂没有分路和对位：只按英雄类型（`CLASS_LOBBY`）和本机数据修正；其他模式不修正。
修正用到的全部系数存在对局记录里（`adj`，只在本机的 debriefs.json），不出现在 Discord / 图片 / 发给队友的任何内容里。
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading

from . import accum, opgg, score8

log = logging.getLogger(__name__)

V = 1
LN = math.log
CAP_CHAMP = LN(1.5)
CAP_KDA = LN(1.3)
CAP_TIER = LN(1.15)
CAP_ALL = LN(1.6)
CAP_LOBBY = LN(1.35)
TOTAL_CAP = score8.ADJ_TOTAL_CAP   # 所有修正合计对总分的影响上限（内部分）
SHARE_EXP = 0.65                 # 占比类小维度（伤害占比、团战占比…）只吃 65% 的系数
K_PRIOR = 15.0                   # 先验相当于多少局本机数据
MIN_LOCAL = 3.0                  # 英雄有效样本不到这个数：不用本机数据
MIN_ROLE = 30.0                  # 分路有效样本不到这个数：不用本机数据
T_REF = 5.5                      # 分路基线标定时的平均段位（翡翠 I / 钻石 IV 附近；0 = 黑铁 IV，每个大段 +1）
MIN_RANKED = 3                   # 至少 3 个人查得到段位才用段位修正
MATCH_SHIFT = 0.30               # 对位预期差 = e × 0.30 × 基线的"好"值
BONUS_MAX = 1.5                  # 劣势对位打出优势的加分上限（内部分）
WR_FULL = 0.06                   # 对位胜率偏离 50% 这么多 = 胜率这一项拉满
WR_SHRINK = 200.0                # 对位胜率向 50% 收缩的虚拟场次
WR_MIN_PLAY = 60
APEX_MATCH = 0.5                 # 大师以上：对位数据是全段位的，影响减半
OPGG_CONF = 1000.0               # OP.GG 英雄数据的置信度 = 场次 / (场次 + 1000)

# 段位斜率（每个大段的 ln 变化）：段位越高，补刀 / 经济 / 视野的常态越高
TIER_SLOPE = {"cs_pm": 0.030, "gold_pm": 0.015, "vis_pm": 0.020, "wards_pm": 0.020, "pinks_pm": 0.040, "wkill_pm": 0.030}

# 小维度 → (组, 指数)
GROUP = {
    "dmg_pm": ("dmg", 1.0), "dmg_late": ("dmg", 1.0), "dmg_gold": ("dmg", 1.0), "dmg_death": ("dmg", 1.0),
    "dmg_share": ("dmg", SHARE_EXP), "dmg_tf": ("dmg", SHARE_EXP), "dmg_duo": ("dmg", SHARE_EXP),
    "tank_pm": ("tank", 1.0), "taken_pm": ("tank", 1.0), "tank_death": ("tank", 1.0), "tank_late": ("tank", 1.0), "tank_gold": ("tank", 1.0),
    "tank_tf": ("tank", SHARE_EXP),
    "cc_pm": ("cc", 1.0), "cc_eff": ("cc", 1.0), "cc_all": ("cc", 1.0), "cc_tf": ("cc", SHARE_EXP),
    "kills": ("kills", 1.0), "assists": ("assists", 1.0), "heal_shield": ("heal", 1.0),
}
KDA_METRICS = ("kills", "deaths", "assists", "kda_ratio")
LOCAL_ONLY = ("deaths", "kda_ratio", "cs_pm", "gold_pm")          # 没有类型先验、只靠 OP.GG / 本机数据的小维度
ADJ_METRICS = tuple(GROUP) + LOCAL_ONLY
SHIFT_METRICS = ("lane_cs", "lane_adv")

# 英雄类型先验（ln）：这个类型在这个分路的中位数 ÷ 这个分路的中位数，来自真实对局（52 局峡谷 520 人，按样本数收缩后取整到 0.05）。
# 样本不到 5 的格子不写（= 0，不修正）。只看主类型（champ_classes.json 的第一个标签）。
CLASS_SR = {
    "dmg": {"JUNGLE": {"Tank": -0.10, "Mage": 0.10, "Marksman": 0.10},
            "MIDDLE": {"Tank": -0.10, "Mage": 0.05, "Fighter": -0.05},
            "BOTTOM": {"Mage": 0.10},
            "UTILITY": {"Tank": -0.15, "Mage": 0.35, "Support": -0.05}},
    "tank": {"TOP": {"Tank": 0.20, "Mage": -0.10},
             "JUNGLE": {"Tank": 0.25, "Marksman": -0.15, "Assassin": -0.05},
             "MIDDLE": {"Tank": 0.10, "Mage": -0.15, "Fighter": 0.15, "Assassin": 0.05},
             "BOTTOM": {"Fighter": 0.10},
             "UTILITY": {"Tank": 0.10, "Mage": -0.10, "Support": -0.05}},
    "cc": {"TOP": {"Tank": 0.40, "Fighter": -0.10},
           "JUNGLE": {"Tank": 0.30, "Assassin": -0.35, "Fighter": -0.05},
           "MIDDLE": {"Mage": 0.20, "Assassin": -0.40, "Fighter": -0.15},
           "BOTTOM": {"Mage": 0.40, "Marksman": -0.20},
           "UTILITY": {"Tank": 0.15, "Support": -0.05}},
    "kills": {"TOP": {"Tank": -0.10}, "JUNGLE": {"Tank": -0.20, "Marksman": 0.15}, "MIDDLE": {"Tank": -0.20},
              "UTILITY": {"Tank": -0.15, "Mage": 0.30, "Support": -0.15}},
    "assists": {"TOP": {"Tank": 0.15}, "JUNGLE": {"Assassin": -0.25}, "MIDDLE": {"Tank": 0.25, "Assassin": -0.25}},
    "heal": {"UTILITY": {"Support": 0.40}},
}
# 没有分路的模式（大乱斗 / 斗魂；基线 = 本局全场）：这个类型 ÷ 全场中位数（10 局大乱斗 + 6 局斗魂，样本小，收缩到约 60%）
CLASS_LOBBY = {
    "dmg": {"Tank": -0.20, "Support": -0.10},
    "tank": {"Tank": 0.30, "Fighter": 0.20, "Mage": -0.10, "Support": -0.15, "Marksman": -0.05},
    "cc": {"Tank": 0.30, "Support": 0.20, "Mage": 0.10, "Marksman": -0.15, "Fighter": -0.20, "Assassin": -0.30},
    "kills": {"Tank": -0.25, "Assassin": 0.15},
    "assists": {"Support": 0.20, "Assassin": -0.15},
}
LOBBY_PROFILES = ("aram", "arena")

_CLASSES: dict | None = None
_CLASS_LOCK = threading.Lock()


def classes() -> dict:
    """{英雄 id: (OP.GG 名, 主类型)}（随软件发布的静态表；读不了 → 空表 = 不做类型 / OP.GG 修正）。"""
    global _CLASSES
    with _CLASS_LOCK:
        if _CLASSES is None:
            out = {}
            try:
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "champ_classes.json"), encoding="utf-8") as f:
                    for cid, row in (json.load(f).get("champs") or {}).items():
                        out[int(cid)] = (str(row[0]), str(row[1][0]) if row[1] else "")
            except Exception:
                log.warning("champ_classes.json 读不了，不做英雄类型修正", exc_info=True)
                out = {}
            _CLASSES = out
        return _CLASSES


def _clamp(v: float, cap: float) -> float:
    return max(-cap, min(cap, v))


def tier_units(avg_rank) -> float | None:
    """对局平均段位 → 段位值（0 = 黑铁 IV，5 = 翡翠 IV，7 = 大师）；查到段位的人不到 3 个 → None。"""
    from . import matchdata
    if not isinstance(avg_rank, dict) or int(avg_rank.get("n") or 0) < MIN_RANKED:
        return None
    v = matchdata.tier_value(avg_rank.get("tier"), avg_rank.get("division"))
    return None if v is None else v / 4.0


def opgg_tier(t: float | None) -> str:
    return "" if t is None else opgg.TIERS[max(0, min(len(opgg.TIERS) - 1, int(t)))]


def mode_key(profile_id: str, mode: str) -> str:
    return "srq" if profile_id == "sr" and str(mode or "").upper() == "SWIFTPLAY" else profile_id


# ---------------------------------------------------------------- 各项来源
def class_log(profile_id: str, role: str, tag: str, mid: str) -> float:
    g = GROUP.get(mid)
    if not g or not tag:
        return 0.0
    if profile_id in LOBBY_PROFILES:
        if g[0] == "heal":
            return 0.0
        return float(CLASS_LOBBY.get(g[0], {}).get(tag, 0.0)) * g[1]
    return float(CLASS_SR.get(g[0], {}).get(role, {}).get(tag, 0.0)) * g[1]


def opgg_kda_logs(meta, analysis, og: str, pos: str) -> dict:
    """OP.GG → {"kills", "kda_ratio", "deaths"} 的 ln 系数（这个英雄 ÷ 分路平均，按场次收缩）。没有数据 → {}。
    只用分路强度表（全段位）：它没有段位参数，拿同段位的英雄 KDA 去比全段位的分路平均会把"段位"算进"英雄"里
    （黑铁的亚索 KDA 1.46、大师 1.77）。同段位的英雄分析只用在对位上。`analysis` 参数保留给调用方，不参与计算。"""
    out = {}
    try:
        rows, avg = (meta or {}).get(pos) or {}, ((meta or {}).get("avg") or {}).get(pos)
        row = rows.get(opgg.norm_name(og))
        kda = play = None
        if row and avg and avg[0] > 0 and avg[1] > 0:
            conf = row[0] / (row[0] + OPGG_CONF)
            if row[1] > 0:
                out["kills"] = _clamp(LN(row[1] / avg[0]) * conf, CAP_KDA)
            kda, play = row[2], row[0]
        if kda and play and avg and avg[1] > 0:
            v = _clamp(LN(kda / avg[1]) * play / (play + OPGG_CONF), CAP_KDA)
            out["kda_ratio"] = v
            out["deaths"] = -0.5 * v
    except Exception:
        log.debug("OP.GG KDA 数据解析出错", exc_info=True)
        return {}
    return out


def _wr(vs_a, vs_b, a: int, b: int):
    """a 对 b 的 (场次, a 的胜场)：先看 a 的表，再看 b 的表（取反）。没有 / 场次太少 → None。"""
    hit = (vs_a or {}).get(str(b))
    if hit and hit[0] >= WR_MIN_PLAY:
        return hit[0], hit[1]
    hit = (vs_b or {}).get(str(a))
    if hit and hit[0] >= WR_MIN_PLAY:
        return hit[0], hit[0] - hit[1]
    return None


def matchup_edge(a: int, b: int, an_a, an_b, tb_a, tb_b, pair, t: float | None) -> float | None:
    """对位边 e ∈ [−1, 1]（> 0 = a 占优），**总是从英雄 id 小的一方算**（调用方给 id 大的一方取反，保证两边严格相反）。
    胜率：同段位（英雄分析里的克制表）优先，其次全段位（对位指南的整张表）；按场次向 50% 收缩；占 30%。
    对线优势 / 线杀优势标记（对位指南，`pair` 是 a 的视角）：占 70%（对线 0.6 + 线杀 0.4）。没有任何对位数据 → None。"""
    if not a or not b or a == b:
        return None
    wr = _wr((an_a or {}).get("vs"), (an_b or {}).get("vs"), a, b) or _wr(tb_a, tb_b, a, b)
    have = False
    e = 0.0
    if wr:
        s = (wr[1] + 0.5 * WR_SHRINK) / (wr[0] + WR_SHRINK)
        e += 0.3 * _clamp((s - 0.5) / WR_FULL, 1.0)
        have = True
    if isinstance(pair, dict) and (pair.get("lane") or pair.get("solo")):
        e += 0.7 * (0.6 * _clamp(int(pair.get("lane") or 0), 1) + 0.4 * _clamp(int(pair.get("solo") or 0), 1))
        have = True
    if not have:
        return None
    if t is not None and t >= 7:
        e *= APEX_MATCH
    return round(_clamp(e, 1.0), 3)


def local_log(store, patch: str, mode: str, role: str, champ: int, mid: str) -> tuple[float, float]:
    """本机数据：(有效样本数, ln(英雄平均 ÷ 分路平均))。样本不够 / 算不出 → (0, 0)。"""
    if store is None or not champ:
        return 0.0, 0.0
    n, mean = store.mean(patch, mode, role, champ, mid)
    if n < MIN_LOCAL:
        return 0.0, 0.0
    rn, rmean = store.mean(patch, mode, role, 0, mid)
    if rn < MIN_ROLE or rmean <= 0 or mean <= 0:
        return 0.0, 0.0
    return n, _clamp(LN(mean / rmean), CAP_CHAMP)


# ---------------------------------------------------------------- 一局的修正表
def build(gv, avg_rank=None, client=None, store=None, patch: str = "") -> dict | None:
    """算出这一局每个人的系数。`gv` = score8.GV（只用分路 / 对位 / 模式档案）；`client` = opgg.Client 或 None；
    `store` = accum.Store 或 None。返回可以直接存进对局记录的 dict；这个模式不修正 → None。"""
    pid = gv.profile_id
    lobby = pid in LOBBY_PROFILES
    if pid != "sr" and not lobby:
        return None
    table = classes()
    t = None if lobby else tier_units(avg_rank)
    mkey = mode_key(pid, gv.mode)
    meta = client.get(opgg.k_meta()) if client and not lobby else None
    src = set()
    out = {}
    for pv in gv.pvs:
        champ = int(getattr(pv.p, "champion_id", 0) or 0)
        opp = int(getattr(pv.opp.p, "champion_id", 0) or 0) if pv.opp is not None else 0
        role = "" if lobby else pv.role
        if not champ or (not lobby and not role):
            continue
        key = entry_key(role, champ, opp)
        if key in out:
            continue
        og, tag = table.get(champ, ("", ""))
        pos = opgg.POS.get(role, "")
        an = client.get(opgg.k_an(og, pos, opgg_tier(t))) if client and og and pos else None
        ok = opgg_kda_logs(meta, an, og, pos) if (meta or an) and og and pos else {}
        f = {}
        for mid in ADJ_METRICS:
            if (mid in score8.ARENA_ONLY) != (pid == "arena") and mid in score8.ARENA_ONLY:
                continue
            cap = CAP_LOBBY if lobby else CAP_KDA if mid in KDA_METRICS else CAP_CHAMP
            prior = class_log(pid, role, tag, mid)
            if prior:
                src.add("class")
            if mid in ok:
                prior = ok[mid]
                src.add("opgg")
            n, loc = local_log(store, patch, mkey, role, champ, mid)
            if n > 0:
                prior = (K_PRIOR * prior + n * loc) / (K_PRIOR + n)
                src.add("local")
            v = _clamp(prior, cap)
            if abs(v) >= 0.0005:
                f[mid] = v
        if t is not None:
            for mid, slope in TIER_SLOPE.items():
                tv = _clamp(slope * (t - T_REF), CAP_TIER)
                if abs(tv) >= 0.0005:
                    f[mid] = f.get(mid, 0.0) + tv
                    src.add("tier")
        entry = {}
        f = {mid: round(_clamp(v, CAP_ALL), 3) for mid, v in f.items() if abs(v) >= 0.0005}
        if f:
            entry["f"] = f
        if client and not lobby and opp and opp != champ and og and pos:
            oog = table.get(opp, ("", ""))[0]
            if oog:
                tier = opgg_tier(t)
                lo, hi = ((champ, og), (opp, oog)) if champ < opp else ((opp, oog), (champ, og))
                e = matchup_edge(lo[0], hi[0], client.get(opgg.k_an(lo[1], pos, tier)), client.get(opgg.k_an(hi[1], pos, tier)),
                                 client.get(opgg.k_tb(lo[1], pos)), client.get(opgg.k_tb(hi[1], pos)),
                                 client.get(opgg.k_mu(lo[1], hi[1], pos)), t)
                if e:
                    entry["e"] = e if champ < opp else -e
                    src.add("matchup")
        if entry:
            out[key] = entry
    if not out:
        return None
    adj = {"v": V, "k": out, "src": sorted(src)}
    if t is not None:
        adj["t"] = round(t, 2)
    return adj


def entry_key(role: str, champ: int, opp: int) -> str:
    return f"{role}|{int(champ)}|{int(opp)}"


def jobs_for(gv, avg_rank=None) -> list:
    """这一局要向 OP.GG 取的条目：分路强度表 1 条 + 每人 1 条英雄分析 + 每条对线 1 条对位指南（只有峡谷）。"""
    if gv.profile_id != "sr":
        return []
    table = classes()
    tier = opgg_tier(tier_units(avg_rank))
    jobs, seen = [opgg.job_meta()], set()
    for pv in gv.pvs:
        champ = int(getattr(pv.p, "champion_id", 0) or 0)
        og, pos = table.get(champ, ("", ""))[0], opgg.POS.get(pv.role, "")
        if not og or not pos:
            continue
        if (og, pos) not in seen:
            seen.add((og, pos))
            jobs.append(opgg.job_analysis(og, pos, tier))
        opp = int(getattr(pv.opp.p, "champion_id", 0) or 0) if pv.opp is not None else 0
        oog = table.get(opp, ("", ""))[0]
        if oog and champ < opp and (og, oog, pos) not in seen:             # 一条对线只取一次（id 小的一方的视角）
            seen.add((og, oog, pos))
            jobs.append(opgg.job_guide(og, oog, pos))
    return jobs


# ---------------------------------------------------------------- score8 的基线
def scale_base(kind: str, base, lnf: float = 0.0, shift: float = 0.0):
    """基线 × e^lnf（hi / lo：每个分位点一起乘）；diff：零点和"好"值一起平移 shift。"""
    if kind == "diff":
        return (base[0] + shift, base[1] + shift) if shift else base
    if not lnf:
        return base
    k = math.exp(lnf)
    return tuple(x * k for x in base)


def _num(v) -> float | None:
    """修正表里的一个数：有限的数字 → float；别的（字符串、None、NaN、布尔）→ None（这一项不修正）。"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


class Adjusted(score8.Baselines):
    """带修正表的基线。`adj` 是 `build()` 的结果（或从对局记录里读回来的同一份）。"""
    adjusted = True

    def __init__(self, adj: dict):
        self.adj = adj if isinstance(adj, dict) else {}
        self.k = self.adj.get("k") if isinstance(self.adj.get("k"), dict) else {}

    def entry(self, role: str, champ: int, opp: int) -> dict:
        e = self.k.get(entry_key(role, champ, opp))
        return e if isinstance(e, dict) else {}

    def _f(self, e: dict, mid: str):
        f = e.get("f")
        return _num(f.get(mid)) if isinstance(f, dict) else None

    def lookup(self, mid: str, role: str, champ: int = 0, rank: dict | None = None, opp: int = 0):
        e = self.entry(role, champ, opp)
        if not e:
            return None
        row = score8.BASE.get(mid) or {}
        base = row.get(role)
        if base is None:
            return None
        m = score8.BY_ID.get(mid)
        if m is None:
            return None
        if m.kind == "diff":
            ev = _num(e.get("e"))
            if mid not in SHIFT_METRICS or not ev:
                return None
            return scale_base("diff", base, shift=_clamp(ev, 1.0) * MATCH_SHIFT * (base[1] - base[0]))
        lnf = self._f(e, mid)
        return scale_base(m.kind, base, _clamp(lnf, CAP_ALL)) if lnf else None

    def lobby(self, mid: str, kind: str, base, champ: int = 0):
        lnf = self._f(self.entry("", champ, 0), mid)
        return scale_base(kind, base, _clamp(lnf, CAP_LOBBY)) if lnf and kind != "diff" else base

    def bonus(self, pv, gv, lane: float | None) -> float:
        """劣势对位（e < 0）打出对线优势：+ BONUS_MAX × (−e) × clamp((对线分 − 50) / 30, 0, 1)。快照 / 没有对位数据 → 0。"""
        if gv.snapshot or lane is None or pv.opp is None:
            return 0.0
        e = _num(self.entry(pv.role, int(getattr(pv.p, "champion_id", 0) or 0), int(getattr(pv.opp.p, "champion_id", 0) or 0)).get("e"))
        if not e or e >= 0:
            return 0.0
        return BONUS_MAX * min(1.0, -e) * max(0.0, min(1.0, (lane - 50.0) / 30.0))


def baselines(adj) -> score8.Baselines:
    ok = isinstance(adj, dict) and isinstance(adj.get("k"), dict) and adj["k"] and adj.get("v") == V
    return Adjusted(adj) if ok else score8.DEFAULT_BASELINES


# ---------------------------------------------------------------- App 用
class Adjuster:
    """PostGame 持有一个：每局 `prepare(rep)`（取 OP.GG、算修正表）→ 评分 → `learn(rep)`（把这一局记进本机数据）。
    两个设置：`opgg_ref`（使用 OP.GG 参考数据）、`score_learn`（本机评分校准数据）。任何错误都只是"这一局不修正"。"""

    def __init__(self, cfg, dirpath: str | None, client=None, store=None):
        self.cfg = cfg
        self.dir = dirpath
        self._client = client
        self._store = store
        self.lock = threading.Lock()

    def _on(self, key: str) -> bool:
        try:
            return bool(self.cfg.general.get(key, True))
        except Exception:
            return False

    def client(self):
        with self.lock:
            if self._client is None:
                self._client = opgg.Client(os.path.join(self.dir, "opgg_cache.json") if self.dir else None,
                                           enabled=lambda: self._on("opgg_ref"))
            return self._client

    def store(self):
        with self.lock:
            if self._store is None:
                self._store = accum.Store(os.path.join(self.dir, "score_accum.json") if self.dir else None)
            return self._store

    @staticmethod
    def patch(rep) -> str:
        m = getattr(rep, "match", None)
        return accum.patch_of(((m or {}).get("info") or {}).get("gameVersion")) if isinstance(m, dict) else ""

    def prepare(self, rep, budget: float = 2.5) -> dict | None:
        try:
            gv = score8.GV(rep, getattr(rep, "match", None), None)
            if gv.remake or (gv.profile_id != "sr" and gv.profile_id not in LOBBY_PROFILES):
                return None
            patch = self.patch(rep)
            client = self.client() if self._on("opgg_ref") else None
            store = self.store() if self._on("score_learn") else None
            if client is not None:
                client.gather(jobs_for(gv, getattr(rep, "avg_rank", None)), patch or (store.newest_patch() if store else ""), budget)
            return build(gv, getattr(rep, "avg_rank", None), client, store, patch or (store.newest_patch() if store else ""))
        except Exception:
            log.warning("评分期望修正出错，这一局不修正", exc_info=True)
            return None

    def warm(self, rep, tiers_known: bool = True) -> int:
        """R211-qa S4：一局刚结束、对局详情还在路上时，就把这一局要的 OP.GG 条目放到后台去取（不等）；
        之后 `prepare()` 只等还没回来的。tiers_known = 段位已经查到（或确定查不到）；没查到时不取跟段位有关的英雄分析
        （段位档不同，缓存键就不同，取了也白取）。返回启动的请求数。不抛。"""
        try:
            if not self._on("opgg_ref"):
                return 0
            gv = score8.GV(rep, getattr(rep, "match", None), None)
            if gv.remake or gv.profile_id != "sr":
                return 0
            jobs = jobs_for(gv, getattr(rep, "avg_rank", None))
            if not tiers_known:
                jobs = [j for j in jobs if j["kind"] != "an"]
            store = self.store() if self._on("score_learn") else None
            return self.client().gather(jobs, self.patch(rep) or (store.newest_patch() if store else ""), 0.0)
        except Exception:
            log.debug("提前取 OP.GG 数据出错", exc_info=True)
            return 0

    def learn(self, rep) -> bool:
        """评完分之后：把这一局全场的小维度原值记进本机数据（需要完整的对局详情和版本号；人机 / 重开 / 未评分的局不记）。"""
        try:
            if not self._on("score_learn"):
                return False
            meta = getattr(rep, "score8", None) or {}
            pid = str(meta.get("profile") or "")
            patch = self.patch(rep)
            if (meta.get("unrated") or meta.get("remake") or not patch or not (meta.get("src") or {}).get("match")
                    or (pid != "sr" and pid not in LOBBY_PROFILES) or int(getattr(rep, "queue_id", 0) or 0) in score8.BOT_QUEUES):
                return False
            rows = []
            for p in rep.players:
                if getattr(p, "afk", False) or getattr(p, "bot", False):
                    continue
                role = p.role if pid == "sr" else ""
                if pid == "sr" and not role:
                    continue
                vals = {}
                for rs in (p.subs or {}).values():
                    for mid, raw, _s in rs:
                        m = score8.BY_ID.get(mid)
                        if m is None or m.late or m.kind == "diff":
                            continue
                        v = float(raw)
                        base = (score8.BASE.get(mid) or {}).get(role) if pid == "sr" else None
                        if base and m.kind == "hi" and base[1] > 0:
                            v = min(v, 3.0 * base[1])                       # 离群值封顶：3 × p90
                        vals[mid] = v
                rows.append({"role": role, "champ": int(p.champion_id or 0), "me": bool(p.me), "vals": vals})
            if len(rows) < 6:
                return False
            store = self.store()
            store.add(patch, mode_key(pid, rep.mode), accum.tier_bucket(tier_units(getattr(rep, "avg_rank", None))), rows)
            store.save()
            return True
        except Exception:
            log.warning("记录评分校准数据出错", exc_info=True)
            return False

    def startup(self) -> None:
        """App 启动时：载入本机数据（载入时清理过期格子并写回）、OP.GG 缓存（载入时丢掉过期条目）。开关关着也清理。不抛。"""
        try:
            self.store()
            if self.dir and os.path.exists(os.path.join(self.dir, "opgg_cache.json")):
                c = self.client()
                if c.dropped:
                    c.save()
        except Exception:
            log.warning("启动时清理评分校准数据出错", exc_info=True)

    def clear(self) -> bool:
        """设置里的"清除积累数据"：本机评分校准数据（含留底文件）和 OP.GG 缓存一起清空。返回是否全部写盘成功。"""
        ok = True
        for obj in (self.store(), self.client()):
            try:
                ok = obj.clear() is not False and ok
            except Exception:
                ok = False
                log.warning("清除积累数据出错", exc_info=True)
        return ok

    def stats(self) -> dict:
        try:
            return self.store().stats()
        except Exception:
            return {"cells": 0, "games": 0}
