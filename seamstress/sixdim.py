"""六维复合评分（2.0.3 WS3）。

每一维不再是单个原始数值，而是 3–4 个常见对局分析子指标（op.gg / League of Graphs / Mobalytics 一类网站的口径：
分均伤害、伤害占比、参团率、分均补刀、经济占比、分均视野……）的加权合成，0–100 分。

- 只用 LCU 赛后结算（/lol-end-of-game/v1/eog-stats-block）里真有的字段，以及 Live Client 事件里能数出来的单杀；
  某个子指标全场 10 人都读不到（这个模式 / 这个客户端版本没有这一项）→ 这一项不参与，权重按剩下的重新分配。
- 归一化按**本局全场**（斗魂 16 人）：越大越好的指标 = 本人 / 全场最高；越小越好的（死亡率）= 1 − 本人 / 全场最高。
  所以 100 分 = 这一维每个子指标都是全场最好。
- 视野这一维在没有视野的模式（大乱斗 / 斗魂竞技场）换成"存活"（与 2.0.2 相同的轴位）。
- 公式表也写在 gates/WS3.md；改这里的权重要同步那张表（tests/test_sixdim.py 会比对权重和 = 1）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

SIX = ("kda", "dmg", "tank", "farm", "cc", "vision")
SV = 2          # game_detail["sv"]：2 = 六维是复合评分（0–100）；没有这个字段的旧记录是原始数值


def _st(p, *keys):
    """原始统计项；都没有 → None（这一项"读不到"）。"""
    s = getattr(p, "s", None) or {}
    for k in keys:
        v = s.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


@dataclass(frozen=True)
class Metric:
    id: str
    w: float                      # 权重（同一维内合计 1）
    hi: bool                      # True = 越大越好；False = 越小越好
    fn: Callable                  # fn(p, c) -> float | None
    zh: str
    en: str
    unit: str = ""                # 显示格式：""=整数 / "1"=一位小数 / "%"=百分比 / "s"=秒→分:秒 / "x"=倍数


class Ctx:
    """整局共用的数（分钟数、各队合计）。"""

    def __init__(self, rep):
        from . import postgame as P
        self.rep = rep
        self.length = max(1.0, float(rep.length or 0))
        self.mins = self.length / 60.0
        self.events = rep.thread is not None
        self.teams: dict = {}
        for p in rep.players:
            self.teams.setdefault(self.group(p), []).append(p)
        self._dead = {id(p): P.dead_time(p, rep) for p in rep.players}

    def group(self, p) -> int:
        return p.sub if (self.rep.mode == "CHERRY" and p.sub) else p.team

    def team(self, p) -> list:
        return self.teams.get(self.group(p), [p])

    def tsum(self, p, f) -> float:
        return sum(f(q) for q in self.team(p))

    def dead(self, p) -> float:
        return self._dead.get(id(p), 0.0)


def _share(p, c, f):
    tot = c.tsum(p, f)
    return f(p) / tot if tot > 0 else 0.0


def _pm(v, c):
    return None if v is None else v / c.mins


def _kp(p, c):
    tk = c.tsum(p, lambda q: q.kills)
    return min(1.0, (p.kills + p.assists) / tk) if tk > 0 else 0.0


def _longest(p, c):
    v = _st(p, "LONGEST_TIME_SPENT_LIVING", "longestTimeSpentLiving")
    if v is None:
        return None
    return c.length if p.deaths == 0 else min(v, c.length)       # 没死过时客户端常给 0：按整局算


def _self_heal(p, c):
    heal = _st(p, "TOTAL_HEAL", "totalHeal")
    if heal is None:
        return None
    mates = _st(p, "TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates") or 0.0
    return max(0.0, heal - mates) / c.mins


def _solo(p, c):
    return float((p.tl or {}).get("solo_kills", 0)) if c.events else None


def _level(p, c):
    return _st(p, "LEVEL", "CHAMP_LEVEL", "champLevel")


def _obj(p, c):
    v = _st(p, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES", "damageDealtToObjectives")
    if v is None:
        v = _st(p, "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "TOTAL_DAMAGE_DEALT_TO_TURRETS", "damageDealtToTurrets")
    return _pm(v, c)


M = Metric
METRICS: dict[str, tuple] = {
    "kda": (
        M("kda", 0.30, True, lambda p, c: (p.kills + p.assists) / max(1, p.deaths), "KDA", "KDA", "1"),
        M("kp", 0.30, True, _kp, "参团率", "Kill participation", "%"),
        M("dpm_death", 0.25, False, lambda p, c: p.deaths / c.mins * 10, "每 10 分钟死亡", "Deaths / 10 min", "1"),
        M("solo", 0.15, True, _solo, "单杀", "Solo kills"),
    ),
    "dmg": (
        M("dpm", 0.35, True, lambda p, c: p.damage / c.mins, "分均伤害", "Damage / min"),
        M("dmg_share", 0.30, True, lambda p, c: _share(p, c, lambda q: q.damage), "伤害占比", "Damage share", "%"),
        M("dmg_gold", 0.20, True, lambda p, c: p.damage / p.gold if p.gold > 0 else 0.0, "伤害 / 金币", "Damage per gold", "x"),
        M("obj_pm", 0.15, True, _obj, "分均目标伤害", "Objective damage / min"),
    ),
    "tank": (
        M("taken_pm", 0.35, True, lambda p, c: p.taken / c.mins, "分均承伤", "Damage taken / min"),
        M("mitig_pm", 0.25, True, lambda p, c: p.mitigated / c.mins, "分均减伤", "Self-mitigated / min"),
        M("taken_share", 0.25, True, lambda p, c: _share(p, c, lambda q: q.taken + q.mitigated), "承伤占比", "Damage taken share", "%"),
        M("self_heal", 0.15, True, _self_heal, "分均自我治疗", "Self-healing / min"),
    ),
    "farm": (
        M("cspm", 0.35, True, lambda p, c: p.cs / c.mins, "分均补刀", "CS / min", "1"),
        M("gold_share", 0.25, True, lambda p, c: _share(p, c, lambda q: q.gold), "经济占比", "Gold share", "%"),
        M("gpm", 0.20, True, lambda p, c: p.gold / c.mins, "分均金币", "Gold / min"),
        M("level", 0.20, True, _level, "等级", "Level"),
    ),
    "cc": (
        M("cc_pm", 0.45, True, lambda p, c: p.cc / c.mins, "分均控制时长", "CC score / min", "1"),
        M("cc_share", 0.25, True, lambda p, c: _share(p, c, lambda q: q.cc), "控制占比", "CC share", "%"),
        M("cc_dealt_pm", 0.15, True, lambda p, c: _pm(_st(p, "TOTAL_TIME_CROWD_CONTROL_DEALT", "totalTimeCCDealt"), c),
          "分均总控制", "Total CC dealt / min", "1"),
        M("util_pm", 0.15, True, lambda p, c: p.heal_team / c.mins, "分均队友治疗 + 护盾", "Ally heal + shield / min"),
    ),
    "vision": (
        M("vspm", 0.45, True, lambda p, c: p.vision / c.mins, "分均视野得分", "Vision score / min", "1"),
        M("wards_pm", 0.25, True, lambda p, c: _pm(_st(p, "WARD_PLACED", "wardsPlaced"), c), "分均插眼", "Wards placed / min", "1"),
        M("wkill_pm", 0.20, True, lambda p, c: _pm(_st(p, "WARD_KILLED", "wardsKilled"), c), "分均排眼", "Wards cleared / min", "1"),
        M("pinks", 0.10, True, lambda p, c: _st(p, "VISION_WARDS_BOUGHT_IN_GAME", "visionWardsBoughtInGame"),
          "真眼购买", "Control wards bought"),
    ),
    "survive": (
        M("alive_pct", 0.50, True, lambda p, c: max(0.0, 1 - c.dead(p) / c.length), "存活时间占比", "Time alive", "%"),
        M("life_avg", 0.25, True, lambda p, c: (c.length - c.dead(p)) / (p.deaths + 1), "平均每条命", "Average life", "s"),
        M("life_max", 0.25, True, _longest, "最长存活", "Longest life", "s"),
    ),
}
DIM_NAMES = {"zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "cc": "控制", "vision": "视野", "survive": "存活"},
             "en": {"kda": "KDA", "dmg": "Damage", "tank": "Tank", "farm": "Farm", "cc": "CC", "vision": "Vision", "survive": "Survival"}}
BY_ID = {m.id: m for ms in METRICS.values() for m in ms}


def dim_of(k: str, no_vision: bool) -> str:
    return "survive" if k == "vision" and no_vision else k


def rate(rep) -> None:
    """给全场每个人写 `p.six`（{轴: 0–100 整数}）和 `p.subs`（{轴: [(子指标 id, 原值, 0–1 分), …]}）。"""
    from . import postgame as P
    c = Ctx(rep)
    nv = P.no_vision(rep.mode)
    ps = list(rep.players)
    for p in ps:
        p.six, p.subs = {}, {}
    for k in SIX:
        metrics = METRICS[dim_of(k, nv)]
        raw = {}
        for m in metrics:
            vals = []
            for p in ps:
                try:
                    v = m.fn(p, c)
                except (TypeError, ValueError, ZeroDivisionError):
                    v = None
                vals.append(v)
            if any(v is not None for v in vals):           # 全场都读不到 → 不参与
                raw[m.id] = [0.0 if v is None else float(v) for v in vals]
        used = [m for m in metrics if m.id in raw]
        wsum = sum(m.w for m in used) or 1.0
        for i, p in enumerate(ps):
            score, subs = 0.0, []
            for m in used:
                col = raw[m.id]
                top = max(col)
                v = col[i]
                if m.hi:
                    n = (v / top) if top > 0 else 0.0
                else:
                    n = (1 - v / top) if top > 0 else 1.0
                n = max(0.0, min(1.0, n))
                score += m.w * n
                subs.append((m.id, round(v, 3), round(n, 3)))
            p.six[k] = int(round(100 * score / wsum)) if used else 0
            p.subs[k] = subs


def fmt(mid: str, v) -> str:
    """子指标原值的显示文字（Discord / 回顾页共用口径）。"""
    m = BY_ID.get(mid)
    v = float(v or 0)
    u = m.unit if m else ""
    if u == "%":
        return f"{round(v * 100)}%"
    if u == "1":
        return f"{v:.1f}"
    if u == "x":
        return f"{v:.2f}"
    if u == "s":
        return f"{int(v) // 60}:{int(v) % 60:02d}"
    return f"{v / 1000:.1f}k" if v >= 10000 else f"{round(v):,}"


def label(mid: str, lang: str) -> str:
    m = BY_ID.get(mid)
    return (m.zh if lang == "zh" else m.en) if m else mid


def compact(subs: dict) -> dict:
    """存进 debriefs.json 的紧凑形式：{轴: [[id, 原值, 0–100 分], …]}。"""
    return {k: [[mid, v, int(round(n * 100))] for mid, v, n in rows] for k, rows in (subs or {}).items()}
