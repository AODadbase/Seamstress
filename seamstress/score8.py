"""八维评分 v2（2.1.0 R210，George 2026-12-15 的规格；R210 rework 按评审 / 测试意见重做）。

八个大维度：KDA、输出、承伤、发育、支援、控制、地图控制、存活。每个大维度由若干小维度合成：

1. **模式档案**（`profile_of`）：召唤师峡谷 5v5（排位 / 匹配 / 灵活 / 冠军杯）= `sr`，按分路基线评分；大乱斗及变体
   （含海克斯大乱斗）= `aram`；斗魂竞技场 = `arena`；其余（无限火力、无尽狂潮、人机、自定义、认不出的）= `generic`。
   后三种没有分路：基线取**本局全场**（中位数 = 50 分，中位数 + 1.28σ = 90 分），不用峡谷的分路基线；
   不适用的小维度 / 大维度直接不计（写进 `meta["na"]`，显示"–"，不是 0 分），权重按剩下的重新归一。
   不到 5 分钟（重开）= 不评分。
2. 小维度原值 → 0–100：分路基线（p50 → 50 分，p90 → 90 分，分段线性，封顶 100；越小越好的倒过来；差值类以 0 为 50 分）。
   `Baselines.get()` 留了按英雄 / 段位 / 对位细分的钩子（2.1.1 接 OP.GG / 自有汇总；现在不联网）。
3. 大维度 = 小维度加权平均；读不到的小维度不参与。**只加分**的小维度（治疗 / 护盾、救下队友）只有在能把这一维拉高时
   才计入——没有治疗技能的英雄不会因此被扣分。承伤维再乘**死亡系数**（死得比同分路多 → 打折，送人头拿不到"承伤最高"）。
4. 总分：峡谷按**分路权重**（ROLE_W）加权，某一维比对位高出 15 分以上时这一维的权重最多再放大 50%；
   其余模式用统一权重 × "强项加成"（自己分数高的维度权重更大——坦克按承伤 / 控制算、法师按输出算，不需要英雄职业表）；
   斗魂另把**名次**按 35% 计入。
5. 时间线（峡谷，有的话）：对线期 = 开局到第一座防御塔被推（夹在 8:00–16:00）；Gank 只算**该路一塔前**离开本区的击杀 / 助攻，
   之后只算龙 / 先锋 / 巢虫 / 大龙团（打野在龙坑的击杀同样算）；对线期后的游走击杀属于"团战参与率"。
6. 领先曲线：每分钟用截至该分钟的快照跑同一套评分，并且**按该分钟全场水平归一**（两队都在 50 上下，没有随时间
   上涨的假象），画"我方平均 − 敌方平均"。

公式与表格同步写在 gates/R210.md（网络盘）；改权重要同步那份文档（tests/test_score8.py 会检查每维权重合计 = 1）。
"""
from __future__ import annotations

import bisect
import sys
import logging
import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from . import matchdata

log = logging.getLogger(__name__)

DIMS = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
SV = 3                     # game_detail["sv"]：3 = 八维评分；2 = 2.0.3 六维复合评分；没有 = 原始数值
SECONDARY = 0.5            # 共享小维度在副维度里的权重系数
NAMES = {"zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "support": "支援", "cc": "控制",
                "map": "地图控制", "survive": "存活"},
         "en": {"kda": "KDA", "dmg": "Damage", "tank": "Tank", "farm": "Economy", "support": "Support", "cc": "Control",
                "map": "Map control", "survive": "Survival"}}
ICON = {"kda": "🎯", "dmg": "🔥", "tank": "🛡️", "farm": "🌾", "support": "🤝", "cc": "⛓️", "map": "🗺️", "survive": "🕰️"}
ZONE_NAMES = {"zh": {"TOP": "上路", "MID": "中路", "BOT": "下路", "JG": "野区", "OBJ": "河道"},
              "en": {"TOP": "Top lane", "MID": "Mid lane", "BOT": "Bot lane", "JG": "Jungle", "OBJ": "River"}}

# 分路 → 八维在总分里的权重（每行合计 1）。辅助的输出 / 存活 / 发育权重低，支援 / 控制 / 地图控制高。
ROLE_W = {
    "TOP":     {"kda": .13, "dmg": .15, "tank": .16, "farm": .15, "support": .08, "cc": .10, "map": .08, "survive": .15},
    "JUNGLE":  {"kda": .13, "dmg": .11, "tank": .11, "farm": .12, "support": .18, "cc": .10, "map": .15, "survive": .10},
    "MIDDLE":  {"kda": .15, "dmg": .20, "tank": .07, "farm": .15, "support": .11, "cc": .09, "map": .10, "survive": .13},
    "BOTTOM":  {"kda": .15, "dmg": .22, "tank": .05, "farm": .18, "support": .06, "cc": .06, "map": .10, "survive": .18},
    "UTILITY": {"kda": .14, "dmg": .07, "tank": .09, "farm": .04, "support": .26, "cc": .15, "map": .20, "survive": .05},
    "":        {"kda": .15, "dmg": .15, "tank": .12, "farm": .13, "support": .12, "cc": .11, "map": .10, "survive": .12},
}
BOOST_GAP, BOOST_FULL, BOOST_MAX = 15.0, 50.0, 0.5     # 比对位高 15 分起放大，高 50 分时放大到 ×1.5

# ---------------------------------------------------------------- 模式档案
REMAKE_S = 300                         # 不到 5 分钟 = 重开：不评分
SR_MODES = ("CLASSIC", "SWIFTPLAY", "")
ARAM_MODES = ("ARAM", "KIWI")          # KIWI = 海克斯大乱斗（ARAM: Mayhem）
ARAM_MAPS = (12, 14)                   # 嚎哭深渊 / 屠夫之桥：认不出的队列只要在大乱斗地图上就按大乱斗算
ARAM_QUEUES = frozenset({65, 67, 100, 450, 720, 920, 2400})
ARENA_QUEUES = frozenset({1700, 1710, 1750})
BOT_QUEUES = frozenset({31, 32, 33, 800, 810, 820, 830, 840, 850, 870, 880, 890})
# 没有分路的模式：这些小维度不适用（对线期 / Gank / 打野 / 视野对位 / 史诗野怪）
LANE_METRICS = frozenset({"lane_cs", "lane_adv", "cs_team", "gank", "gank_pay", "roam", "roam_death", "vis_adv", "obj_part",
                          "neutral_pm", "dmg_late", "tank_late", "tf_part", "dmg_tf", "tank_tf", "cc_tf"})
ARENA_ONLY = frozenset({"dmg_duo", "stay"})
# 没有分路时八维的统一权重（不适用的维度去掉后重新归一）
LOBBY_W = {"kda": .20, "dmg": .22, "tank": .14, "farm": .10, "support": .12, "cc": .10, "map": .06, "survive": .12}
STRENGTH = (1.2, 1.1, 1.05, 1.0, 1.0, 0.95, 0.9, 0.8)        # 强项加成：自己第 1 高的维度 ×1.2 … 第 8 高 ×0.8
LOBBY_CENTER = 50.0                    # 全场口径（斗魂除外）总分的本局平均
ARENA_PLACE_W = 0.35                   # 斗魂：名次在总分里占 35%
ADJ_TOTAL_CAP = 8.0                    # R211：英雄 / 段位 / 对位修正合计对总分的影响上限（内部分）


@dataclass(frozen=True)
class Profile:
    id: str
    dims: tuple                        # 可能计分的维度（其余一律 n/a）
    skip: frozenset                    # 不适用的小维度
    lobby: bool                        # True = 基线取本局全场；False = 分路基线
    curve: bool                        # 画不画领先曲线


PROFILES = {
    "sr": Profile("sr", DIMS, ARENA_ONLY, False, True),
    # 每千经济承伤（R212 加回）只用于峡谷：PM 定这次斗魂 / 大乱斗 / 其他模式不动
    "aram": Profile("aram", ("kda", "dmg", "tank", "farm", "support", "cc", "survive"), LANE_METRICS | ARENA_ONLY | {"tank_gold"}, True, False),
    "arena": Profile("arena", ("kda", "dmg", "tank", "support", "cc", "survive"),
                     LANE_METRICS | {"dmg_gold", "tank_gold", "alive", "life_avg", "contrib", "dmg_share"}, True, False),
    "generic": Profile("generic", DIMS, LANE_METRICS | ARENA_ONLY | {"tank_gold"}, True, False),
}


def profile_of(mode: str, queue_id: int = 0, map_id: int = 0, sizes: list | None = None) -> str:
    """对局模式 → 档案 id。sizes = 各队人数（升序）；峡谷档案只给 5v5。"""
    mode = str(mode or "").upper()
    q = int(queue_id or 0)
    if mode == "CHERRY" or q in ARENA_QUEUES:
        return "arena"
    if mode in ARAM_MODES or q in ARAM_QUEUES or int(map_id or 0) in ARAM_MAPS:
        return "aram"
    if mode in SR_MODES and q not in BOT_QUEUES and (sizes is None or list(sizes) == [5, 5]):
        return "sr"
    return "generic"


# 时间线规则
TF_GAP_MS = 15000          # 团战聚类：相邻击杀 ≤ 15 秒
TF_DIST = 3000             # …且离上一次击杀 ≤ 3000 码
TF_MIN_KILLS, TF_MIN_PEOPLE = 3, 6     # ≥ 3 次击杀，或 ≥ 2 次击杀且 ≥ 6 人卷入
TF_PAD = (10000, 5000)     # 团战时间窗：第一次击杀前 10 秒到最后一次后 5 秒
LANE_FALLBACK = 14 * 60    # 一座塔都没倒（投降 / 短局）→ 对线期按 14 分钟算
LANE_MIN, LANE_MAX = 8 * 60, 16 * 60   # 对线期结束时间夹在 8:00–16:00（很早的越塔 / 很晚的一塔都不算数）
NEAR_MS, NEAR_DIST = 15000, 3000       # 支援时"附近阵亡"：前后 15 秒、3000 码内
EPIC_MS, EPIC_DIST = 60000, 3500       # 龙团：击杀离一次史诗野怪击杀 ≤ 60 秒、≤ 3500 码
EPIC_W = 1.5                           # 龙团支援权重
MAP_W, MAP_H = 14870.0, 14980.0        # 召唤师峡谷坐标范围
CURVE_START = 5                        # 曲线从第 5 分钟开始（更早的每分钟率太吵）
MONSTER_W = {"HORDE": 1 / 3}           # 史诗野怪参与率：一只巢虫算 1/3 个目标（三只一组）
MONSTER_KIND = {"DRAGON": "dragon", "HORDE": "grubs", "RIFTHERALD": "herald", "BARON_NASHOR": "baron", "ATAKHAN": "atakhan"}


def time_weight(t_s: float) -> float:
    """支援时间权重：开局 1.6，线性降到 30 分钟的 0.8（越前期越重要）。"""
    return max(0.8, min(1.6, 1.6 - 0.8 * t_s / 1800.0))


def zone(x: float, y: float) -> str:
    """坐标 → TOP / MID / BOT / JG（含河道）/ BASE。蓝方泉水在左下角。"""
    u, v = x / MAP_W, y / MAP_H
    if (u < 0.2 and v < 0.2) or (u > 0.8 and v > 0.8):
        return "BASE"
    if (u < 0.16 and v > 0.3) or (v > 0.84 and u < 0.7) or (u < 0.27 and v > 0.73):
        return "TOP"
    if (v < 0.16 and u > 0.3) or (u > 0.84 and v < 0.7) or (u > 0.73 and v < 0.27):
        return "BOT"
    if abs(u - v) < 0.1:
        return "MID"
    return "JG"


HOME = {"TOP": ("TOP",), "JUNGLE": ("JG",), "MIDDLE": ("MID",), "BOTTOM": ("BOT",), "UTILITY": ("BOT",), "": ()}
LANE_OF = {"TOP_LANE": "TOP", "MID_LANE": "MID", "BOT_LANE": "BOT"}


# ---------------------------------------------------------------- 视图
@dataclass
class PV:
    """一名玩家：PlayerLine + V5 形状的参与者字段 f + 时间线特征 tf。"""
    p: object
    i: int
    role: str = ""
    group: int = 0
    pid: int = 0
    f: dict = field(default_factory=dict)
    tf: dict = field(default_factory=dict)
    opp: "PV | None" = None
    adc: "PV | None" = None          # 辅助的"补刀对比"小维度用自家 ADC 的值
    dead: float | None = None        # 阵亡总时长（秒）；快照里没有
    afk: bool = False                # 全程挂机（没伤害、没补刀、没击杀助攻）：不计分
    place: int = 0                   # 斗魂：小队名次（1 = 冠军）；读不到 0


def _num(v) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else 0.0


def _is_afk(f: dict, mins: float) -> bool:
    if mins < 5:
        return False
    return (_num(f.get("totalDamageDealtToChampions")) <= 0 and _num(f.get("kills")) + _num(f.get("assists")) <= 0
            and _num(f.get("totalMinionsKilled")) + _num(f.get("neutralMinionsKilled")) < mins)


class GV:
    def __init__(self, rep, match=None, timeline=None):
        from . import postgame as P
        self.rep = rep
        self.mode = rep.mode or ""
        self.length = max(60.0, float(rep.length or 0))
        self.mins = self.length / 60.0
        self.snapshot = False
        self.cut = None                                # 快照：只看这个时间（毫秒）之前的事件
        info = (match or {}).get("info") if isinstance(match, dict) else None
        info = info if isinstance(info, dict) else {}
        self.queue = int(_num(info.get("queueId")) or _num(getattr(rep, "queue_id", 0)))
        arena = profile_of(self.mode, self.queue) == "arena"
        mp = _match_index(match)
        self.pvs: list[PV] = []
        for i, p in enumerate(rep.players):
            m = _find(mp, p)
            f = matchdata.from_eog_stats(getattr(p, "s", None) or {})
            if m:
                for k, v in m.items():
                    if k == "challenges" and isinstance(v, dict):
                        f["challenges"] = dict(v)
                    elif isinstance(v, (int, float)) and not isinstance(v, bool):
                        f[k] = float(v)
            # PlayerLine 上的核心数（测试 / 示例数据只有这些）
            for k, v in (("kills", p.kills), ("deaths", p.deaths), ("assists", p.assists),
                         ("totalDamageDealtToChampions", p.damage), ("totalDamageTaken", p.taken),
                         ("damageSelfMitigated", p.mitigated), ("goldEarned", p.gold), ("timeCCingOthers", p.cc),
                         ("visionScore", p.vision)):
                f.setdefault(k, float(v or 0))
            if "totalMinionsKilled" not in f and "neutralMinionsKilled" not in f:
                f["totalMinionsKilled"] = float(p.cs or 0)
            if "totalHealsOnTeammates" not in f and "totalDamageShieldedOnTeammates" not in f and p.heal_team:
                f["totalHealsOnTeammates"] = float(max(0.0, p.heal_team - p.shield_team))
                f["totalDamageShieldedOnTeammates"] = float(p.shield_team or 0)
            pos = p.pos if p.pos in ROLES else str((m or {}).get("teamPosition") or (m or {}).get("individualPosition") or "").upper()
            sub = int(p.sub or _num((m or {}).get("playerSubteamId")))
            pv = PV(p=p, i=i, role=pos if pos in ROLES else "", group=(sub if arena and sub else p.team),
                    pid=int(_num((m or {}).get("participantId"))), f=f)
            pv.dead = P.dead_time(p, rep)
            pv.afk = _is_afk(f, self.mins)
            pv.place = int(_num(f.get("subteamPlacement")) or _num(f.get("placement"))
                           or _num((p.s or {}).get("PLAYER_SUBTEAM_PLACEMENT")) or _num((p.s or {}).get("SUBTEAM_PLACEMENT")))
            self.pvs.append(pv)
        self.groups: dict = {}
        for pv in self.pvs:
            self.groups.setdefault(pv.group, []).append(pv)
        sizes = sorted(len(v) for v in self.groups.values())
        self.profile_id = profile_of(self.mode, self.queue, int(_num(info.get("mapId"))), sizes)
        self.rift = self.profile_id == "sr" and len(self.pvs) == 10
        if self.rift:
            _infer_roles(self.pvs, timeline)
        else:
            for pv in self.pvs:
                pv.role = ""                           # 没有分路的模式：位置字段（斗魂 / 大乱斗偶尔会带）一律不用
        self.role_based = self.rift and sum(1 for pv in self.pvs if pv.role) >= 8
        if self.profile_id == "sr" and not self.role_based:
            self.profile_id = "generic"                # 峡谷但分路不全（自定义 / 人数不齐）：不套分路基线
        self.profile = PROFILES[self.profile_id]
        self.remake = self.length < REMAKE_S and float(rep.length or 0) > 0
        for pv in self.pvs:
            pv.opp = next((q for q in self.pvs if q.group != pv.group and q.role and q.role == pv.role), None) if self.role_based else None
            if pv.role == "UTILITY":
                pv.adc = next((q for q in self.pvs if q.group == pv.group and q.role == "BOTTOM"), None)
        self.tl = None
        self.lane_end = None
        self.lane_src = ""
        self.lane_ends: dict = {}
        self.fights: list = []
        self.kills: list = []
        self.monsters: list = []
        self.towers: list = []
        self.wards: dict = {}
        self.has_dmg_frames = False
        if timeline and self.role_based and all(pv.pid for pv in self.pvs) and not self.remake:
            self.tl = timeline
            _analyze(self)

    def team(self, pv) -> list:
        return self.groups.get(pv.group, [pv])

    def foes(self, pv) -> list:
        return [q for q in self.pvs if q.group != pv.group]


def _match_index(match):
    if not isinstance(match, dict):
        return []
    return [p for p in (match.get("info") or {}).get("participants") or [] if isinstance(p, dict)]


def _find(parts: list, p):
    if not parts:
        return None
    if p.puuid:
        hit = next((m for m in parts if m.get("puuid") and m.get("puuid") == p.puuid), None)
        if hit:
            return hit
    hit = [m for m in parts if int(m.get("championId") or 0) == p.champion_id and int(m.get("teamId") or 0) == p.team]
    return hit[0] if len(hit) == 1 else None


LANE_WIN = (90_000, 600_000)       # 按站位推分路：1:30–10:00 的每分钟坐标
LANE_SHARE = 0.4                   # 每人在自己那条路（野区）待的帧占比至少这么多，才算"位置对得上"
LANE_SAMPLES = 4                   # 每人至少这么多个有效坐标帧
ZONE_ROLE = {"TOP": "TOP", "JG": "JUNGLE", "MID": "MIDDLE", "BOT": "BOT"}   # BOT 两个人：补刀少的是辅助


def _zone_shares(pv, frames: list) -> dict | None:
    """对线期站位分布 {TOP/JG/MID/BOT: 占比}；泉水不算。有效帧不够 → None。"""
    c: Counter = Counter()
    for f in frames:
        t = _num(f.get("timestamp"))
        if LANE_WIN[0] <= t <= LANE_WIN[1]:
            xy = _pos(_pf(f, pv.pid))
            z = zone(*xy) if xy else ""
            if z in ZONE_ROLE:
                c[z] += 1
    n = sum(c.values())
    return {z: c[z] / n for z in ZONE_ROLE} if n >= LANE_SAMPLES else None


def _lanes_from_timeline(team: list, frames: list) -> bool:
    """自定义等没有位置的峡谷局：按对线期站位给一队补齐 5 个位置。已知位置不动；
    只有补出来正好上 / 野 / 中 / 下 / 辅各一人、且每人都在自己那条路待够 LANE_SHARE 才写入，否则一个都不改。"""
    from itertools import permutations
    free = [pv for pv in team if not pv.role]
    if len(team) != 5 or not free or not all(pv.pid for pv in team):
        return False
    known_bot = [pv for pv in team if pv.role in ("BOTTOM", "UTILITY")]
    slots = [r for r in ("TOP", "JUNGLE", "MIDDLE") if r not in {pv.role for pv in team}] + ["BOT"] * (2 - len(known_bot))
    if len(slots) != len(free):
        return False                                   # 已知位置有重复（两个上单之类）：不猜
    shares = {pv.pid: _zone_shares(pv, frames) for pv in free}
    if any(v is None for v in shares.values()):
        return False
    home = {"TOP": "TOP", "JUNGLE": "JG", "MIDDLE": "MID", "BOT": "BOT"}

    def fit(pv, r):
        s = shares[pv.pid][home[r]]
        if r == "JUNGLE" and 11 in (getattr(pv.p, "spells", None) or []):
            s += 1.0                                   # 惩戒 = 打野，几乎不会错
        return s

    best = max(set(permutations(slots)), key=lambda perm: sum(fit(pv, r) for pv, r in zip(free, perm)))
    if any(shares[pv.pid][home[r]] < LANE_SHARE and not (r == "JUNGLE" and fit(pv, r) >= 1.0)
           for pv, r in zip(free, best)):
        return False
    got = dict(zip((pv.pid for pv in free), best))
    bots = [pv for pv in free if got[pv.pid] == "BOT"] + known_bot
    cs = lambda q: q.f.get("totalMinionsKilled", 0) + q.f.get("neutralMinionsKilled", 0)
    if len(bots) == 2 and not known_bot:
        sup, adc = sorted(bots, key=cs)
        got[sup.pid], got[adc.pid] = "UTILITY", "BOTTOM"
    elif len(bots) == 2:
        k = known_bot[0]
        other = next(pv for pv in bots if pv is not k)
        got[other.pid] = "UTILITY" if k.role == "BOTTOM" else "BOTTOM"
    for pv in free:
        pv.role = got[pv.pid]
    return True


def _infer_roles(pvs: list, timeline=None) -> None:
    """峡谷缺位置时按队补。有时间线（自定义也有）→ 先按对线期站位补齐整队（_lanes_from_timeline，对不上就不改）；
    补不齐 → 老规则：带惩戒（或打野怪最多）= 打野；剩下补刀最少 = 辅助。其余仍未知（用通用基线）。"""
    frames = ((timeline or {}).get("info") or {}).get("frames") if isinstance(timeline, dict) else None
    for g in {pv.group for pv in pvs}:
        team = [pv for pv in pvs if pv.group == g]
        if all(pv.role for pv in team):
            continue
        if isinstance(frames, list) and frames and _lanes_from_timeline(team, frames):
            continue
        have = {pv.role for pv in team if pv.role}
        free = [pv for pv in team if not pv.role]
        if "JUNGLE" not in have and free:
            smite = [pv for pv in free if 11 in (getattr(pv.p, "spells", None) or [])]
            j = smite[0] if len(smite) == 1 else max(free, key=lambda q: q.f.get("neutralMinionsKilled", 0))
            if smite or j.f.get("neutralMinionsKilled", 0) >= 30:
                j.role = "JUNGLE"
                free.remove(j)
        if "UTILITY" not in have and len(free) >= 2:
            s = min(free, key=lambda q: q.f.get("totalMinionsKilled", 0) + q.f.get("neutralMinionsKilled", 0))
            s.role = "UTILITY"


# ---------------------------------------------------------------- 时间线分析
def _pos(e) -> tuple[float, float] | None:
    p = e.get("position") if isinstance(e, dict) else None
    if not isinstance(p, dict):
        return None
    x, y = p.get("x"), p.get("y")
    if not (isinstance(x, (int, float)) and isinstance(y, (int, float))) or (x == 0 and y == 0):
        return None                                    # LCU 把没有坐标的事件写成 (0, 0)
    return (float(x), float(y))


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1]) if a and b else float("inf")


def _frame_at(frames: list, t_ms: float) -> dict:
    """时间 ≤ t 的最后一帧（帧按分钟）。"""
    best = frames[0]
    for f in frames:
        if f["timestamp"] <= t_ms + 1:
            best = f
        else:
            break
    return best


def _pf(frame: dict, pid: int) -> dict:
    return (frame.get("participantFrames") or {}).get(str(pid)) or {}


def _dmg(pf: dict, key: str) -> float | None:
    v = (pf.get("damageStats") or {}).get(key) if isinstance(pf.get("damageStats"), dict) else None
    return float(v) if isinstance(v, (int, float)) else None


def _ids(v) -> list:
    out = []
    for a in v if isinstance(v, (list, tuple)) else ():
        try:
            out.append(int(a))
        except (TypeError, ValueError):
            pass
    return out


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _analyze(gv: GV) -> None:
    frames = gv.tl["info"]["frames"]
    by_pid = {pv.pid: pv for pv in gv.pvs}
    events = [e for f in frames for e in (f.get("events") or []) if isinstance(e, dict)]
    gv.has_dmg_frames = any(_dmg(_pf(f, pv.pid), "totalDamageDoneToChampions") is not None for f in frames[1:] for pv in gv.pvs[:1])
    for pv in gv.pvs:
        gv.wards[pv.pid] = ([], [])
    for e in events:
        typ = e.get("type")
        t = _num(e.get("timestamp"))
        if typ == "CHAMPION_KILL" and by_pid.get(_int(e.get("victimId"))):
            gv.kills.append({"t": t, "killer": by_pid.get(_int(e.get("killerId"))), "victim": by_pid[_int(e.get("victimId"))],
                             "assists": [by_pid[a] for a in _ids(e.get("assistingParticipantIds")) if a in by_pid],
                             "pos": _pos(e)})
        elif typ == "ELITE_MONSTER_KILL":
            k = by_pid.get(_int(e.get("killerId")))
            team = _int(e.get("killerTeamId")) or (k.p.team if k else 0)
            assists = _ids(e.get("assistingParticipantIds"))
            gv.monsters.append({"t": t, "team": team, "type": str(e.get("monsterType") or "").upper(),
                                "sub": str(e.get("monsterSubType") or "").upper(),
                                "who": [x for x in [k] + [by_pid[a] for a in assists if a in by_pid] if x],
                                "pos": _pos(e), "assists_known": bool(assists)})
        elif typ == "BUILDING_KILL" and str(e.get("buildingType") or "").upper() == "TOWER_BUILDING":
            pos = _pos(e)
            lane = LANE_OF.get(str(e.get("laneType") or "").upper()) or (zone(*pos) if pos else "")
            # teamId = 被推的那座塔属于哪一队；推塔方是另一队
            gv.towers.append({"t": t, "lane": lane if lane in ("TOP", "MID", "BOT") else "", "lost": _int(e.get("teamId"))})
        elif typ == "WARD_PLACED" and _int(e.get("creatorId")) in gv.wards:
            gv.wards[_int(e.get("creatorId"))][0].append(t)
        elif typ == "WARD_KILL" and _int(e.get("killerId")) in gv.wards:
            gv.wards[_int(e.get("killerId"))][1].append(t)
    gv.kills.sort(key=lambda k: k["t"])
    gv.monsters.sort(key=lambda m: m["t"])
    gv.towers.sort(key=lambda b: b["t"])
    # 对线期结束 = 任意一座防御塔被推，夹在 8:00–16:00；一座都没倒 → 14 分钟（短局取整局）
    if gv.towers:
        gv.lane_end, gv.lane_src = max(LANE_MIN, min(LANE_MAX, gv.towers[0]["t"] / 1000.0)), "first_tower"
    else:
        gv.lane_end, gv.lane_src = min(LANE_FALLBACK, gv.length), "fallback_14"
    gv.lane_end = min(gv.lane_end, gv.length)
    for z in ("TOP", "MID", "BOT"):
        own = next((b["t"] / 1000.0 for b in gv.towers if b["lane"] == z), None)
        gv.lane_ends[z] = min(gv.length, max(gv.lane_end, min(LANE_MAX, own if own is not None else LANE_MAX)))
    gv.lane_ends["JG"] = gv.lane_end
    for m in gv.monsters:
        if not m["assists_known"] and m["pos"]:
            _near_monster(gv, m, frames)
    _fights(gv)
    _gank(gv)
    _phase(gv, frames)


def _near_monster(gv: GV, m: dict, frames: list) -> None:
    """V4 / LCU 时间线的史诗野怪事件没有助攻者：本队在前后 60 秒、3500 码内有击杀 / 助攻的人，以及最近一帧站在
    龙坑 3500 码内的人，都算参与。"""
    who = list(m["who"])
    for k in gv.kills:
        if abs(k["t"] - m["t"]) <= EPIC_MS and _dist(k["pos"], m["pos"]) <= EPIC_DIST:
            who += [x for x in [k["killer"], *k["assists"]] if x and x.p.team == m["team"]]
    f = _frame_at(frames, m["t"])
    for pv in gv.pvs:
        if pv.p.team == m["team"] and _dist(_pos(_pf(f, pv.pid)), m["pos"]) <= EPIC_DIST:
            who.append(pv)
    m["who"] = list({id(x): x for x in who}.values())


def _fights(gv: GV) -> None:
    """击杀聚类成团战（时间窗 + 距离 + 人数）。"""
    cl: list = []
    for k in gv.kills:
        last = cl[-1][-1] if cl else None
        if last and k["t"] - last["t"] <= TF_GAP_MS and _dist(k["pos"], last["pos"]) <= TF_DIST:
            cl[-1].append(k)
        else:
            cl.append([k])
    for c in cl:
        people = {id(x) for k in c for x in [k["killer"], k["victim"], *k["assists"]] if x}
        if len(c) >= TF_MIN_KILLS or (len(c) >= 2 and len(people) >= TF_MIN_PEOPLE):
            first: dict = {}                       # 主线 3 ④b：这场团战里每一队第一个阵亡的人（id(pv)；成就「冲锋号」用）
            for k in c:
                if k["victim"] is not None:
                    first.setdefault(k["victim"].group, id(k["victim"]))
            gv.fights.append({"t0": c[0]["t"] - TF_PAD[0], "t1": c[-1]["t"] + TF_PAD[1], "kills": len(c), "first_dead": first,
                              "who": {id(x) for k in c for x in [k["killer"], *k["assists"]] if x},
                              "in": {id(x) for k in c for x in [k["killer"], k["victim"], *k["assists"]] if x},
                              "groups": {x.group for k in c for x in [k["killer"], k["victim"], *k["assists"]] if x}})


def _gank(gv: GV) -> None:
    """支援 / Gank 归因（George 的规则 + 评审 2.2）：

    - **Gank**（`gank_ev`）：只在**该路一塔前**（野区 / 河道按全场第一座塔）。击杀者或助攻者不在自己的分路区域 → 一次。
      权重 = 时间权重 ×（龙团 1.5）；本路没有队友参与 → ×0.5；被支援的本路队友在前后 15 秒内阵亡 → ×0.5；
      支援者自己在附近阵亡 → ×0.5，并记进"支援中阵亡"（发育维度的扣分项）。同时记"游走"（地图控制）。
    - **龙团**（`obj_ev`）：任何时间，击杀离一次史诗野怪击杀 ≤ 60 秒 / 3500 码 → 参与者每人每个目标记一次
      （时间权重 × 1.5），**不看本区**——打野在龙坑 / 大龙坑的击杀同样算。
    - 对线期后其余的离线击杀不算支援：它们在参团率 / 团战参与率 / 助攻里。"""
    for pv in gv.pvs:
        pv.tf.update(gank=0.0, gank_ev=[], obj_ev=[], roam=0, roam_death=0.0, gank_lanes=Counter())
    deaths = [(k["t"], k["victim"], k["pos"]) for k in gv.kills]
    for k in gv.kills:
        if not k["pos"] or not k["killer"]:
            continue
        z = zone(*k["pos"])
        if z == "BASE":
            continue
        team = k["killer"].group
        inv = [x for x in [k["killer"], *k["assists"]] if x.group == team]
        t = k["t"]
        mi = next((i for i, m in enumerate(gv.monsters)
                   if abs(m["t"] - t) <= EPIC_MS and _dist(m["pos"], k["pos"]) <= EPIC_DIST), None)
        laning = t / 1000.0 < gv.lane_ends.get(z, gv.lane_end or LANE_FALLBACK)
        for x in inv:
            if not x.role:
                continue
            away = z not in HOME.get(x.role, ())
            helped = [y for y in inv if y is not x and z in HOME.get(y.role, ())]
            if z == "JG":
                mate = next((y for y in inv if y is not x and y.role == k["victim"].role), None)
                if mate and mate not in helped:
                    helped.append(mate)
            if laning and away:
                x.tf["roam"] += 1
                owners = [y for y in gv.team(x) if y is not x and z in HOME.get(y.role, ())]
                w = time_weight(t / 1000.0) * (EPIC_W if mi is not None else 1.0)
                if not helped:
                    w *= 0.5                          # 本路没人参与：算游走击杀，支援分减半
                if any(v in (helped or owners) and abs(dt - t) <= NEAR_MS for dt, v, _p in deaths):
                    w *= 0.5                          # 支援时本路队友也阵亡
                if any(v is x and abs(dt - t) <= NEAR_MS and _dist(p, k["pos"]) <= NEAR_DIST for dt, v, p in deaths):
                    w *= 0.5                          # 支援时自己阵亡：支援分减半，并扣发育
                    x.tf["roam_death"] += time_weight(t / 1000.0)
                x.tf["gank_ev"].append((t, z, w, [y.i for y in helped]))
                x.tf["gank_lanes"][z] += 1
                if mi is not None:
                    x.tf.setdefault("_obj_seen", set()).add(mi)
            elif mi is not None and mi not in x.tf.setdefault("_obj_seen", set()):
                x.tf["_obj_seen"].add(mi)
                x.tf["obj_ev"].append((t, "OBJ", time_weight(t / 1000.0) * EPIC_W, []))
                x.tf["gank_lanes"]["OBJ"] += 1
    for pv in gv.pvs:
        pv.tf.pop("_obj_seen", None)
        pv.tf["gank"] = sum(w for _t, _z, w, _h in pv.tf["gank_ev"]) + sum(w for _t, _z, w, _h in pv.tf["obj_ev"])


def _phase(gv: GV, frames: list) -> None:
    """按每分钟快照切：对线期结束时的补刀 / 经济 + 经验差，对线期后分均伤害 / 承伤，团战伤害 / 承伤 / 控制。"""
    le_ms = (gv.lane_end or LANE_FALLBACK) * 1000.0
    f_le, f_end = _frame_at(frames, le_ms), frames[-1]
    end_ms = max(f_end["timestamp"], 1.0)
    for pv in gv.pvs:
        a = _pf(f_le, pv.pid)
        pv.tf["lane_cs"] = _num(a.get("minionsKilled")) + _num(a.get("jungleMinionsKilled"))
        pv.tf["lane_gx"] = _num(a.get("totalGold")) + _num(a.get("xp"))
        pv.tf["lane_k"] = sum(1 for k in gv.kills if k["t"] < le_ms and k["killer"] is pv)      # 留给 2.1.1 的对位加成
        pv.tf["lane_d"] = sum(1 for k in gv.kills if k["t"] < le_ms and k["victim"] is pv)
        if gv.has_dmg_frames:
            post_min = max(1.0, (end_ms - f_le["timestamp"]) / 60000.0)
            b = _pf(f_end, pv.pid)
            for key, out in (("totalDamageDoneToChampions", "dmg_late"), ("totalDamageTaken", "tank_late")):
                v0, v1 = _dmg(a, key) or 0.0, _dmg(b, key)
                if v1 is not None and end_ms - f_le["timestamp"] >= 120000:
                    pv.tf[out] = max(0.0, v1 - v0) / post_min
    # 团战：所有团战覆盖到的分钟（并集），每分钟增量相加
    mins = set()
    for fi in gv.fights:
        mins.update(range(int(max(0, fi["t0"]) // 60000), int(fi["t1"] // 60000) + 1))
    idx = {int(round(f["timestamp"] / 60000.0)): f for f in frames[:-1]}      # 最后一帧是结束时刻，不占整分钟位
    for pv in gv.pvs:
        pv.tf["tf_n"] = sum(1 for fi in gv.fights if id(pv) in fi["in"])
        if not gv.fights or not idx:
            continue
        acc = {"d": 0.0, "t": 0.0, "c": 0.0}
        ok = {"d": False, "t": False, "c": False}
        for m in mins:
            f0, f1 = idx.get(m), idx.get(m + 1) or (frames[-1] if m + 1 > max(idx) else None)
            if not f0 or not f1:
                continue
            p0, p1 = _pf(f0, pv.pid), _pf(f1, pv.pid)
            for key, slot in (("totalDamageDoneToChampions", "d"), ("totalDamageTaken", "t")):
                a, b = _dmg(p0, key), _dmg(p1, key)
                if a is not None and b is not None:
                    acc[slot] += max(0.0, b - a)
                    ok[slot] = True
            a, b = p0.get("timeEnemySpentControlled"), p1.get("timeEnemySpentControlled")
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                acc["c"] += max(0.0, b - a)
                ok["c"] = True
        for slot, out in (("d", "tf_dmg"), ("t", "tf_tank"), ("c", "tf_cc")):
            if ok[slot]:
                pv.tf[out] = acc[slot]


# ---------------------------------------------------------------- 快照（领先曲线）
def snapshot_facts(gv: GV, pv: PV, t_ms: float) -> dict:
    """截至 t 的字段（与结算字段同名），只放时间线里真有的。"""
    frames = gv.tl["info"]["frames"]
    f = _pf(_frame_at(frames, t_ms), pv.pid)
    out = {"kills": float(sum(1 for k in gv.kills if k["t"] <= t_ms and k["killer"] is pv)),
           "deaths": float(sum(1 for k in gv.kills if k["t"] <= t_ms and k["victim"] is pv)),
           "assists": float(sum(1 for k in gv.kills if k["t"] <= t_ms and pv in k["assists"])),
           "goldEarned": _num(f.get("totalGold")),
           "totalMinionsKilled": _num(f.get("minionsKilled")),
           "neutralMinionsKilled": _num(f.get("jungleMinionsKilled")),
           "champLevel": _num(f.get("level"))}
    for key, k5 in (("totalDamageDoneToChampions", "totalDamageDealtToChampions"), ("totalDamageTaken", "totalDamageTaken")):
        v = _dmg(f, key)
        if v is not None:
            out[k5] = v
    placed, killed = gv.wards.get(pv.pid) or ([], [])
    out["wardsPlaced"] = float(bisect.bisect_right(placed, t_ms))
    out["wardsKilled"] = float(bisect.bisect_right(killed, t_ms))
    return out


# ---------------------------------------------------------------- 小维度
def fv(pv: PV, *keys):
    """V5 字段（或 challenges 里的同名字段）；都没有 → None。"""
    ch = pv.f.get("challenges") or {}
    for k in keys:
        v = pv.f.get(k)
        if v is None:
            v = ch.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            return float(v)
    return None


def _n(pv, *keys) -> float:
    v = fv(pv, *keys)
    return 0.0 if v is None else v


def _pm(v, gv, per=1.0):
    return None if v is None else v / gv.mins * per


def _share(pv, gv, f):
    tot = sum(f(q) or 0.0 for q in gv.team(pv))
    v = f(pv)
    return None if v is None else (v / tot if tot > 0 else 0.0)


DMG = lambda pv: fv(pv, "totalDamageDealtToChampions")                                    # noqa: E731
TANK = lambda pv: (None if fv(pv, "totalDamageTaken") is None else _n(pv, "totalDamageTaken") + _n(pv, "damageSelfMitigated"))  # noqa: E731
CS = lambda pv: (None if fv(pv, "totalMinionsKilled", "neutralMinionsKilled") is None
                 else _n(pv, "totalMinionsKilled") + _n(pv, "neutralMinionsKilled"))     # noqa: E731


def _tl(key):
    return lambda pv, gv: None if (gv.tl is None or gv.snapshot) else pv.tf.get(key)


def _tf_share(key):
    def fn(pv, gv):
        if gv.tl is None or gv.snapshot or pv.tf.get(key) is None:
            return None
        tot = sum(q.tf.get(key) or 0.0 for q in gv.team(pv))
        return pv.tf[key] / tot if tot > 0 else 0.0
    return fn


def _kda_ratio(pv, gv):
    if fv(pv, "kills") is None:
        return None
    return (_n(pv, "kills") + _n(pv, "assists")) / max(1.0, _n(pv, "deaths"))


def _lane_cs(pv, gv):
    if gv.tl is not None and not gv.snapshot and pv.opp is not None:
        return pv.tf.get("lane_cs", 0.0) - pv.opp.tf.get("lane_cs", 0.0)
    if gv.snapshot:
        return None
    return fv(pv, "maxCsAdvantageOnLaneOpponent")


def _lane_adv(pv, gv):
    if gv.tl is None or gv.snapshot or pv.opp is None:
        return None
    return pv.tf.get("lane_gx", 0.0) - pv.opp.tf.get("lane_gx", 0.0)


def _cs_rel(pv, gv):
    """分均补刀 ÷ 自己分路的中位数（1.0 = 这个分路的平均水平）。"""
    v = CS(pv)
    b = DEFAULT_BASELINES.get("cs_pm", pv.role)
    return None if v is None or not b or b[0] <= 0 else v / gv.mins / b[0]


def _cs_vs_team(pv, gv):
    """补刀对比全场（除辅助）：每个人先除以自己分路的中位数再比——
    （本人 − 敌方非辅助平均）+（本人 − 自家其余非辅助平均）。平均水平的打野和平均水平的 ADC 都是 0（= 50 分）。
    辅助用自家 ADC 的值。"""
    src = pv.adc if pv.role == "UTILITY" else pv
    if src is None or (pv.role == "UTILITY" and src is pv):
        return None
    mine = _cs_rel(src, gv)
    if mine is None:
        return None
    own = [_cs_rel(q, gv) or 0.0 for q in gv.team(src) if q.role != "UTILITY" and q is not src]
    foe = [_cs_rel(q, gv) or 0.0 for q in gv.foes(src) if q.role != "UTILITY"]
    if not own or not foe:
        return None
    return (mine - sum(foe) / len(foe)) + (mine - sum(own) / len(own))


def _kp(pv, gv):
    v = fv(pv, "killParticipation") if not gv.snapshot else None
    if v is not None:
        return min(1.0, v)
    tk = sum(_n(q, "kills") for q in gv.team(pv))
    return min(1.0, (_n(pv, "kills") + _n(pv, "assists")) / tk) if tk > 0 else 0.0


def _heal_shield(pv, gv):
    if gv.snapshot:
        return None
    v = fv(pv, "effectiveHealAndShielding")
    if v is None:
        a, b = fv(pv, "totalHealsOnTeammates"), fv(pv, "totalDamageShieldedOnTeammates")
        if a is None and b is None:
            return None
        v = (a or 0.0) + (b or 0.0)
    return v / gv.mins


def _gank_rate(pv, gv):
    if gv.tl is None:
        return None
    if gv.cut is None:
        return pv.tf.get("gank", 0.0) / gv.mins * 10
    w = sum(w for key in ("gank_ev", "obj_ev") for t, _z, w, _h in pv.tf.get(key) or [] if t <= gv.cut)
    return w / gv.mins * 10


def _tf_part(pv, gv):
    """团战参与率：本队卷入的团战里，自己有击杀 / 助攻 / 阵亡的占比（对线期后的"支援"看这个）。"""
    if gv.tl is None:
        return None
    fs = [f for f in gv.fights if pv.group in f["groups"] and (gv.cut is None or f["t1"] <= gv.cut)]
    if len(fs) < (1 if gv.cut is None else 2):
        return None
    return sum(1 for f in fs if id(pv) in f["in"]) / len(fs)


def _neutral(pv, gv):
    o = fv(pv, "damageDealtToObjectives")
    if o is None:
        return None
    b = fv(pv, "damageDealtToBuildings", "damageDealtToTurrets") or 0.0
    return max(0.0, o - b) / gv.mins


def _pinks(pv, gv):
    return _pm(fv(pv, "controlWardsPlaced", "detectorWardsPlaced", "visionWardsBoughtInGame"), gv)


def _vis_adv(pv, gv):
    v = None if gv.snapshot else fv(pv, "visionScoreAdvantageLaneOpponent")
    if v is not None:
        return v
    if pv.opp is None or fv(pv, "visionScore") is None:
        return None
    o = _n(pv.opp, "visionScore")
    return (_n(pv, "visionScore") - o) / max(o, 1.0)


def _obj_part(pv, gv):
    """史诗野怪（龙 / 先锋 / 大龙 / 虚空巢虫 / 厄塔汗）参与率：时间线 ELITE_MONSTER_KILL 的击杀者 + 助攻者，一只巢虫算
    1/3 个目标；本队一个都没拿、对面拿了 → 0；双方都没有 → 不计。没有时间线 → challenges 的各类 Takedowns ÷ 本队最多。"""
    if gv.tl is not None:
        ms = [m for m in gv.monsters if gv.cut is None or m["t"] <= gv.cut]
        mine = [m for m in ms if m["team"] == pv.p.team]
        if not mine:
            return 0.0 if ms and gv.cut is None else None
        tot = sum(MONSTER_W.get(m["type"], 1.0) for m in mine)
        return sum(MONSTER_W.get(m["type"], 1.0) for m in mine if pv in m["who"]) / tot
    if gv.snapshot:
        return None
    ch = pv.f.get("challenges") or {}
    keys = ("dragonTakedowns", "riftHeraldTakedowns", "baronTakedowns", "voidMonsterKill")
    if not any(isinstance(ch.get(k), (int, float)) for k in keys):
        return None

    def cnt(q):
        c = q.f.get("challenges") or {}
        return sum(_num(c.get(k)) * (1 / 3 if k == "voidMonsterKill" else 1.0) for k in keys)
    mine = cnt(pv)
    team = max(mine, max((cnt(q) for q in gv.team(pv)), default=0.0))
    return mine / team if team > 0 else None


def _alive(pv, gv):
    return None if pv.dead is None else max(0.0, 1.0 - pv.dead / gv.length)


def _life_avg(pv, gv):
    return None if pv.dead is None else (gv.length - pv.dead) / (_n(pv, "deaths") + 1)


def _stay(pv, gv):
    """斗魂：撑到第几轮的代替——本人在场时长 ÷ 全场最长（被淘汰得越晚越高）。只有对局详情里有 timePlayed。"""
    v = fv(pv, "timePlayed")
    top = max((_n(q, "timePlayed") for q in gv.pvs), default=0.0)
    return None if v is None or top <= 0 else v / top


@dataclass(frozen=True)
class Metric:
    id: str
    dim: str
    w: float                              # 主维度权重（同维合计 1）
    kind: str                             # hi 越大越好 / lo 越小越好 / diff 有正负，0 = 50 分
    fn: Callable
    zh: str
    en: str
    unit: str = ""                        # 显示："" 整数 / "1" 一位小数 / "2" 两位小数 / "%" / "s" 秒 / "x" 两位小数
    also: tuple = ()                      # 副维度 ((维, 系数), …)：副权重 = w × 系数
    rw: tuple = ()                        # 分路覆盖权重 ((分路, w), …)
    late: bool = False                    # 依赖第一轮结果（gank_pay / contrib）
    bonus: bool = False                   # 只加分：只有能把这一维拉高时才计入

    def weight(self, role: str) -> float:
        return dict(self.rw).get(role, self.w)


M = Metric
METRICS: tuple = (
    # KDA：K / D / A + 比值；辅助的助攻权重更高、死亡更低（OP.GG 英雄 / 对位修正留给 2.1.1）
    M("kills", "kda", .25, "hi", lambda pv, gv: _pm(fv(pv, "kills"), gv, 10), "击杀 / 10 分钟", "Kills / 10 min", "1",
      also=(("farm", .3),), rw=(("UTILITY", .10), ("JUNGLE", .20))),
    M("deaths", "kda", .25, "lo", lambda pv, gv: _pm(fv(pv, "deaths"), gv, 10), "死亡 / 10 分钟", "Deaths / 10 min", "1",
      also=(("survive", SECONDARY),), rw=(("UTILITY", .20),)),
    M("assists", "kda", .25, "hi", lambda pv, gv: _pm(fv(pv, "assists"), gv, 10), "助攻 / 10 分钟", "Assists / 10 min", "1",
      rw=(("UTILITY", .45), ("JUNGLE", .30))),
    M("kda_ratio", "kda", .25, "hi", _kda_ratio, "KDA（(击杀 + 助攻) ÷ 死亡）", "KDA ratio", "1"),
    # 输出
    M("dmg_pm", "dmg", .20, "hi", lambda pv, gv: _pm(DMG(pv), gv), "总输出 / 分", "Champion damage / min"),
    M("dmg_share", "dmg", .20, "hi", lambda pv, gv: _share(pv, gv, DMG), "伤害占比", "Damage share", "%"),
    M("dmg_duo", "dmg", .20, "hi", lambda pv, gv: _share(pv, gv, DMG), "小队伤害占比", "Damage share within the team", "%"),
    M("dmg_late", "dmg", .15, "hi", _tl("dmg_late"), "对线期后输出 / 分", "Damage / min after laning"),
    M("dmg_gold", "dmg", .15, "hi", lambda pv, gv: DMG(pv) / _n(pv, "goldEarned") if DMG(pv) is not None and _n(pv, "goldEarned") > 0 else None,
      "经济输出转化比", "Damage per gold", "x"),
    M("dmg_tf", "dmg", .15, "hi", _tf_share("tf_dmg"), "团战输出占比", "Teamfight damage share", "%"),
    M("dmg_death", "dmg", .15, "hi", lambda pv, gv: None if DMG(pv) is None else DMG(pv) / max(1.0, _n(pv, "deaths")),
      "每死输出", "Damage per death", also=(("survive", SECONDARY),)),
    # 承伤（整维再乘死亡系数，见 tank_factor）。round 2：去掉"经济承伤转化比" tank_gold——真实数据（52 局峡谷 520 人）里它和
    # tank_pm 的相关 0.90（重复计分），而在承伤相同的前提下与金币的偏相关是 −0.55（无时间线 −0.74）：同样挨打、钱越少分越高。
    # 它的 0.10 权重给了 tank_pm（+0.05）和团战承伤占比（+0.05）。旧记录里的这一行仍能显示（RETIRED）。
    M("tank_pm", "tank", .20, "hi", lambda pv, gv: _pm(TANK(pv), gv), "总承伤 / 分（含减免）", "Damage absorbed / min"),
    M("taken_pm", "tank", .10, "hi", lambda pv, gv: _pm(fv(pv, "totalDamageTaken"), gv), "实际承伤 / 分", "Damage taken / min"),
    M("tank_death", "tank", .30, "hi", lambda pv, gv: None if TANK(pv) is None else TANK(pv) / max(1.0, _n(pv, "deaths")),
      "每死承伤", "Damage absorbed per death", also=(("survive", SECONDARY),)),
    # R212（George 2026-12-27）：「每千经济承伤」加回来，只加分不扣分（bonus：不会拉低承伤维；别人的这一项高了仍可能经全场居中 / 对位间接影响一点）——穷人挨打多不该靠它被扣，
    # 也不会像 round 2 那样拿钱少反而占便宜：只有它高于这一维当前平均时才计入。基线临时按 承伤/分 ÷ 金币/分 推，等 Riot 数据复核。
    M("tank_gold", "tank", .10, "hi", lambda pv, gv: TANK(pv) / _n(pv, "goldEarned") if TANK(pv) is not None and _n(pv, "goldEarned") > 0 else None,
      "每千经济承伤", "Damage absorbed per 1k gold", "x", bonus=True),
    M("tank_late", "tank", .15, "hi", _tl("tank_late"), "对线期后承伤 / 分", "Damage taken / min after laning"),
    M("tank_tf", "tank", .25, "hi", _tf_share("tf_tank"), "团战承伤占比", "Teamfight damage-taken share", "%"),
    # 发育（经济转化比只留在输出 / 承伤：经济越低转化比越高，放进发育会奖励穷人）
    M("cs_pm", "farm", .20, "hi", lambda pv, gv: _pm(CS(pv), gv), "分均补刀", "CS / min", "1", rw=(("UTILITY", .10),)),
    M("gold_pm", "farm", .15, "hi", lambda pv, gv: _pm(fv(pv, "goldEarned"), gv), "分均经济", "Gold / min"),
    M("lane_cs", "farm", .15, "diff", _lane_cs, "对线期补刀差（一塔前）", "CS lead at first tower", rw=(("UTILITY", 0.0),)),
    M("cs_team", "farm", .10, "diff", _cs_vs_team, "补刀对比全场", "CS vs. lobby", "x"),
    M("turret_pm", "farm", .10, "hi", lambda pv, gv: _pm(fv(pv, "damageDealtToTurrets", "damageDealtToBuildings"), gv),
      "对塔伤害 / 分", "Turret damage / min"),
    M("neutral_pm", "farm", .05, "hi", _neutral, "中立资源伤害 / 分", "Epic-objective damage / min"),
    M("lane_adv", "farm", .15, "diff", _lane_adv, "对线期经济 + 经验差", "Gold + XP lead at first tower"),
    M("roam_death", "farm", .10, "lo", _tl("roam_death"), "支援中阵亡", "Deaths while ganking", "1"),
    # 支援
    M("heal_shield", "support", .20, "hi", _heal_shield, "有效治疗 + 护盾 / 分", "Effective heal + shield / min",
      rw=(("UTILITY", .30),), bonus=True),
    M("kp", "support", .20, "hi", _kp, "参团率", "Kill participation", "%"),
    M("gank", "support", .25, "hi", _gank_rate, "Gank（一塔前）+ 龙团支援（每 10 分钟）",
      "Ganks before first tower + objective fights (/10 min)", "1"),
    M("gank_pay", "support", .10, "hi", lambda pv, gv: pv.tf.get("gank_pay"), "被支援分路的表现", "How the helped lanes played",
      late=True),
    M("tf_part", "support", .15, "hi", _tf_part, "团战参与率", "Teamfight presence", "%"),
    M("save_ally", "support", .10, "hi", lambda pv, gv: None if gv.snapshot else fv(pv, "saveAllyFromDeath"), "救下队友",
      "Allies saved", bonus=True),
    # 控制
    M("cc_pm", "cc", .35, "hi", lambda pv, gv: _pm(fv(pv, "timeCCingOthers"), gv), "控制得分 / 分", "CC score / min", "1"),
    M("cc_eff", "cc", .30, "hi", lambda pv, gv: None if gv.snapshot else _pm(fv(pv, "immobilizeAndKillWithAlly"), gv, 10),
      "有效控制（控制后击杀，/10 分钟）", "Immobilize-and-kill / 10 min", "1"),
    M("cc_all", "cc", .10, "hi", lambda pv, gv: _pm(fv(pv, "totalTimeCCDealt"), gv), "总控制时长（含减速）/ 分", "Total CC incl. slows / min", "1"),
    M("cc_tf", "cc", .25, "hi", _tf_share("tf_cc"), "团战控制占比", "Teamfight CC share", "%"),
    # 地图控制
    M("vis_pm", "map", .20, "hi", lambda pv, gv: _pm(fv(pv, "visionScore") if not gv.snapshot else None, gv), "分均视野得分", "Vision score / min", "2"),
    M("wards_pm", "map", .12, "hi", lambda pv, gv: _pm(fv(pv, "wardsPlaced"), gv), "分均插眼", "Wards placed / min", "2"),
    M("pinks_pm", "map", .10, "hi", lambda pv, gv: None if gv.snapshot else _pinks(pv, gv), "分均真眼", "Control wards / min", "2"),
    M("wkill_pm", "map", .12, "hi", lambda pv, gv: _pm(fv(pv, "wardsKilled"), gv), "分均排眼", "Wards cleared / min", "2"),
    M("roam", "map", .12, "hi", lambda pv, gv: None if (gv.tl is None or gv.snapshot)
      else pv.tf.get("roam", 0) / max(1.0, (gv.lane_end or LANE_FALLBACK) / 60.0) * 10,
      "游走率（对线期离线击杀 / 助攻，每 10 分钟）", "Roams during laning (/10 min)", "1"),
    M("vis_adv", "map", .12, "diff", lambda pv, gv: None if gv.snapshot else _vis_adv(pv, gv), "视野对位压制", "Vision lead over lane opponent", "%"),
    M("obj_part", "map", .22, "hi", _obj_part, "龙 / 先锋 / 巢虫 / 大龙参与率", "Epic-monster participation (incl. void grubs)", "%"),
    # 存活
    M("alive", "survive", .45, "hi", lambda pv, gv: None if gv.snapshot else _alive(pv, gv), "存活时间占比", "Time alive", "%"),
    M("life_avg", "survive", .35, "hi", lambda pv, gv: None if gv.snapshot else _life_avg(pv, gv), "平均每条命", "Average life", "s"),
    M("contrib", "survive", .20, "hi", lambda pv, gv: pv.tf.get("contrib"), "存活贡献", "Survival × impact", "p",
      late=True),
    M("stay", "survive", .45, "hi", _stay, "在场时长（撑到第几轮）", "Time in the tournament", "%"),
)
BY_ID = {m.id: m for m in METRICS}
# 原值本身就是内部分的小维度：不给别人看（Discord 展开、App 战报面板都跳过）
PUBLIC_HIDE = frozenset({"gank_pay", "contrib"})

# ---------------------------------------------------------------- 基线（p50, p90[, p10]）；lo：(p50, 好)；diff：(0, 好)
# 初始值来自公开的分路平均；R210 rework 用真实对局（NA 排位，Match-V5 + 时间线）校准过偏差大的几项（见 R210.md §5）。
_R = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")


def _rows(*vals):
    return dict(zip(_R, vals))


BASE: dict = {
    "kills": _rows((1.5, 3.3), (1.8, 3.8), (2.1, 4.0), (2.1, 4.4), (0.65, 1.7)),
    "deaths": _rows((1.9, 1.0), (1.7, 0.9), (1.8, 1.0), (1.95, 1.0), (1.9, 1.0)),
    "assists": _rows((1.6, 3.1), (2.4, 4.8), (1.7, 3.7), (2.0, 4.0), (4.2, 7.0)),
    "kda_ratio": _rows((1.8, 5.5), (2.6, 8.0), (2.1, 7.0), (2.2, 7.0), (2.7, 8.0)),
    "dmg_pm": _rows((720, 1150), (580, 1000), (720, 1150), (760, 1300), (340, 650)),
    "dmg_share": _rows((.22, .33), (.18, .27), (.225, .33), (.24, .35), (.10, .18)),
    "dmg_late": _rows((950, 1600), (850, 1600), (1000, 1750), (1080, 1950), (400, 850)),
    "dmg_gold": _rows((1.8, 2.5), (1.4, 2.15), (1.75, 2.6), (1.6, 2.4), (1.15, 2.0)),
    "dmg_tf": _rows((.21, .33), (.19, .30), (.215, .33), (.245, .37), (.095, .18)),
    "dmg_death": _rows((4100, 9500), (3800, 11000), (4400, 11500), (4000, 11000), (1900, 4400)),
    "tank_pm": _rows((1850, 3100), (1750, 3000), (1250, 2200), (1000, 1650), (1270, 2250)),
    "taken_pm": _rows((970, 1380), (970, 1340), (760, 1150), (680, 960), (710, 1120)),
    "tank_death": _rows((10800, 26000), (12000, 27000), (8300, 17500), (5700, 12000), (7000, 17000)),
    "tank_gold": _rows((4.7, 7.3), (4.1, 6.4), (3.0, 4.7), (2.15, 3.4), (4.3, 6.7)),
    "tank_late": _rows((1350, 1950), (1300, 1900), (1030, 1650), (960, 1380), (980, 1520)),
    "tank_tf": _rows((.24, .32), (.22, .31), (.175, .245), (.165, .235), (.19, .27)),
    "cs_pm": _rows((7.2, 9.0), (7.0, 8.5), (7.3, 8.6), (7.5, 9.3), (1.1, 1.7)),
    "gold_pm": _rows((395, 515), (430, 540), (415, 500), (465, 585), (295, 365)),
    "lane_cs": _rows((0, 30), (0, 20), (0, 28), (0, 28), (0, 10)),
    "cs_team": _rows((0, .50), (0, .50), (0, .35), (0, .35), (0, .35)),
    "turret_pm": _rows((260, 600), (25, 170), (205, 430), (230, 450), (25, 100)),
    "neutral_pm": _rows((25, 240), (800, 1500), (45, 260), (75, 370), (22, 165)),
    "lane_adv": _rows((0, 3000), (0, 2500), (0, 2600), (0, 2600), (0, 1800)),
    "roam_death": _rows((1.0, -1.0), (1.0, -1.0), (1.0, -1.0), (1.0, -1.0), (1.0, -1.0)),
    "heal_shield": _rows((90, 250), (90, 250), (90, 250), (90, 250), (180, 350)),
    "kp": _rows((.42, .64, .20), (.52, .72, .30), (.48, .68, .24), (.50, .69, .26), (.56, .72, .32)),
    # Gank：线上位置的中位数故意取在"本分路实测"与"打野实测"之间——支援是打野 / 辅助的本职，
    # 线上位置要比同分路平均多做不少才到 50 分（实测中位数：上 0.76 / 野 2.12 / 中 1.39 / 下 1.15 / 辅 1.37）
    "gank": _rows((1.3, 2.8), (2.1, 4.2), (1.9, 3.8), (1.6, 3.0), (1.4, 3.3)),
    "gank_pay": _rows((56, 73), (56, 73), (56, 73), (56, 73), (56, 73)),
    "tf_part": _rows((.60, .85), (.75, .95), (.72, .92), (.75, .95), (.80, .97)),
    "save_ally": _rows((.5, 2.0), (.5, 2.0), (.5, 2.0), (.5, 2.0), (.5, 2.0)),
    "cc_pm": _rows((.70, 1.6), (.80, 1.5), (.70, 1.5), (.35, 1.15), (1.25, 2.3)),
    "cc_eff": _rows((.5, 2.4), (1.6, 4.0), (.9, 2.7), (.3, 2.0), (2.3, 4.8)),
    "cc_all": _rows((6.7, 16), (15, 26), (6.6, 19), (3.7, 16), (5.5, 13)),
    "cc_tf": _rows((.155, .34), (.28, .47), (.14, .38), (.095, .33), (.165, .39)),
    "vis_pm": _rows((.72, 1.1), (.92, 1.35), (.64, .92), (.60, .90), (2.35, 3.2)),
    "wards_pm": _rows((.32, .42), (.17, .38), (.285, .41), (.285, .40), (.97, 1.32)),
    "pinks_pm": _rows((.02, .07), (.035, .12), (.02, .06), (.02, .06), (.11, .29)),
    "wkill_pm": _rows((.035, .10), (.12, .31), (.04, .13), (.06, .145), (.19, .42)),
    "roam": _rows((.4, 1.8), (2.3, 5.0), (1.3, 3.2), (.4, 2.0), (.75, 3.2)),
    "vis_adv": _rows((0, .6), (0, .7), (0, .8), (0, 1.0), (0, .5)),
    "obj_part": _rows((.25, .70), (.95, 1.05), (.33, .68), (.33, .70), (.50, .95)),
    "alive": _rows((.90, .972, .80), (.925, .985, .83), (.914, .978, .81), (.914, .97, .81), (.92, .975, .82)),
    "life_avg": _rows((245, 480), (290, 700), (265, 650), (230, 480), (240, 470)),
    "contrib": _rows((.46, .64), (.46, .64), (.46, .64), (.46, .64), (.46, .64)),
}
TIME_FLAT = frozenset({"dmg_share", "dmg_tf", "tank_tf", "cc_tf", "kp", "tf_part", "obj_part", "cs_team", "gank_pay", "contrib",
                       "alive", "vis_adv", "lane_cs", "lane_adv"})       # 快照里不需要按时间归一的小维度（占比 / 差值）


class Baselines:
    """基线查询。默认只有分路表；`champ` / `rank` / `opp` 是按英雄 / 段位 / 对位修正的钩子：
    子类覆盖 `lookup()` 返回 (p50, p90) 即可；返回 None 时退回分路表。R211 的修正在 `adjust.Adjusted`
    （英雄类型 / OP.GG / 本机数据 / 段位 / 对位）；`adjusted` 为真时 `rate()` 把修正对总分的影响封顶 ±ADJ_TOTAL_CAP。"""
    adjusted = False
    adj: dict | None = None

    def lookup(self, mid: str, role: str, champ: int = 0, rank: dict | None = None, opp: int = 0):
        return None

    def lobby(self, mid: str, kind: str, base, champ: int = 0):
        """没有分路的模式：本局全场基线 `base` 按英雄修正（默认不变）。"""
        return base

    def bonus(self, pv: "PV", gv: "GV", lane: float | None) -> float:
        """对位难度加分（`lane` = 这个人对线期两个差值小维度的平均分；没有 → None）。默认 0。"""
        return matchup_bonus(pv, gv)

    def get(self, mid: str, role: str, champ: int = 0, rank: dict | None = None, opp: int = 0):
        hit = self.lookup(mid, role, champ, rank, opp)
        if hit:
            return hit
        row = BASE.get(mid) or {}
        if role in row:
            return row[role]
        if not row:
            return None
        n = min(len(v) for v in row.values())
        return tuple(sum(v[i] for v in row.values()) / len(row) for i in range(n))


DEFAULT_BASELINES = Baselines()


def champ_factor(mid: str, champ: int, role: str) -> float:
    """分数上的英雄级乘数：恒为 1。R211 的英雄修正改的是**基线**（`adjust.Adjusted.lookup`），不乘在分数上。"""
    return 1.0


def matchup_bonus(pv: PV, gv: GV) -> float:
    """没有修正表时的对位加分：0（不加不减）。有 OP.GG 对位数据时走 `Baselines.bonus`（adjust.Adjusted）。"""
    return 0.0


def to100(kind: str, v: float, base) -> float:
    """原值 → 0–100（分段线性）。hi 的基线可以带第三个数 p10（→ 10 分）：离 0 很远的指标（存活占比、参团率）
    低于中位数时不再按 v / p50 线性给分。"""
    a, b = float(base[0]), float(base[1])
    if kind == "hi":
        lo = float(base[2]) if len(base) > 2 else None
        if v <= a:
            if lo is not None and 0 < lo < a:
                s = 10.0 + 40.0 * (v - lo) / (a - lo) if v >= lo else 10.0 * v / lo
            else:
                s = 50.0 * v / a if a > 0 else (50.0 if v >= 0 else 0.0)
        else:
            s = 50.0 + 40.0 * (v - a) / (b - a) if b > a else 100.0
    elif kind == "lo":
        if v <= a:
            s = 50.0 + 40.0 * (a - v) / (a - b) if a > b else 90.0
        else:
            s = 50.0 - 50.0 * (v - a) / a if a > 0 else 0.0
    else:
        s = 50.0 + 40.0 * (v - a) / (b - a) if b != a else 50.0
    return max(0.0, min(100.0, s)) if math.isfinite(s) else 50.0


def _median(xs: list) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _game_base(kind: str, vals: list):
    """没有分路的模式：本局全场为基线（中位数 = 50 分，中位数 ± 1.28σ = 90 分）。"""
    med = _median(vals)
    n = len(vals)
    mean = sum(vals) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / n)
    spread = max(sd * 1.28, abs(med) * 0.25, 1e-6)
    if kind == "hi":
        return (med, med + spread) if med > 0 else (max(spread, 1e-6), max(spread, 1e-6) * 2)
    if kind == "lo":
        return (max(med, 1e-6), max(0.0, med - spread))
    return (med, med + spread)


def tank_factor(pv: PV, gv: GV, baselines: "Baselines", lobby_med: float | None) -> float:
    """承伤维的死亡系数：死亡 / 10 分钟 ÷ 同分路中位数（没有分路的模式 ÷ 本局中位数）= r；
    系数 = clamp(1.2 − 0.2 r, 0.5, 1.0)。死得和别人一样多 → 不打折；多一倍 → ×0.8；3.5 倍 → ×0.5。"""
    d = _n(pv, "deaths") / gv.mins * 10
    ref = lobby_med if gv.profile.lobby else (baselines.get("deaths", pv.role) or (1.8,))[0]
    if not ref or ref <= 0:
        return 1.0
    return max(0.5, min(1.0, 1.2 - 0.2 * d / ref))


# ---------------------------------------------------------------- 评分
def _raw(gv: GV, late: bool) -> dict:
    """{metric_id: [每人原值或 None]}；全场都读不到 / 都是 0 → 不参与。"""
    out = {}
    for m in METRICS:
        if m.late != late or m.id in gv.profile.skip or m.dim not in gv.profile.dims:
            continue
        if m.id in ARENA_ONLY and gv.profile_id != "arena":
            continue
        vals = []
        for pv in gv.pvs:
            try:
                v = m.fn(pv, gv)
            except (TypeError, ValueError, ZeroDivisionError, KeyError, AttributeError, IndexError):
                v = None
            vals.append(float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None)
        if any(v is not None for v in vals) and (m.kind != "hi" or any((v or 0) > 0 for v in vals)):
            out[m.id] = vals
    return out


def _norms(gv: GV, raw: dict, baselines: Baselines, rank: dict | None) -> dict:
    out = {}
    for mid, vals in raw.items():
        m = BY_ID[mid]
        present = [v for v in vals if v is not None]
        gbase = _game_base(m.kind, present) if gv.profile.lobby else None
        bases = []
        for pv, v in zip(gv.pvs, vals):
            champ = int(getattr(pv.p, "champion_id", 0) or 0)
            if gbase:
                base = baselines.lobby(mid, m.kind, gbase, champ)
            else:
                base = baselines.get(mid, pv.role, champ, rank, int(getattr(pv.opp.p, "champion_id", 0) or 0) if pv.opp else 0)
            bases.append(base or _game_base(m.kind, present))
        k = 1.0
        if gv.snapshot and not gv.profile.lobby and m.kind != "diff" and mid not in TIME_FLAT:
            # 领先曲线的快照：按这一分钟全场相对各自分路基线的中位水平归一（前期伤害 / 分天然低于整局均值）
            rs = [v / b[0] for v, b in zip(vals, bases) if v is not None and b[0] > 0]
            k = _median(rs) if rs else 1.0
            k = k if k > 1e-9 else 1.0
        col = []
        for pv, v, base in zip(gv.pvs, vals, bases):
            if v is None:
                col.append(None)
            elif pv.afk:
                col.append(0.0)
            else:
                col.append(to100(m.kind, v / k, base) * champ_factor(mid, int(getattr(pv.p, "champion_id", 0) or 0), pv.role))
        out[mid] = col
    return out


def _dims(gv: GV, norms: dict, baselines: Baselines = DEFAULT_BASELINES) -> list:
    """每人 {维: 分数 | None}（None = 这一维没有任何可读小维度）。"""
    res = []
    dpm = [_n(q, "deaths") / gv.mins * 10 for q in gv.pvs]
    lobby_med = _median(dpm) if dpm else None
    for i, pv in enumerate(gv.pvs):
        acc = {d: [0.0, 0.0] for d in DIMS}
        extra = {d: [] for d in DIMS}
        for mid, col in norms.items():
            s = col[i]
            if s is None:
                continue
            m = BY_ID[mid]
            w = m.weight(pv.role)
            if w <= 0:
                continue
            if m.bonus:
                extra[m.dim].append((s, w))
                continue
            acc[m.dim][0] += w * s
            acc[m.dim][1] += w
            for d2, k in m.also:
                if d2 in gv.profile.dims:
                    acc[d2][0] += w * k * s
                    acc[d2][1] += w * k
        out = {}
        for d, (a, b) in acc.items():
            for s, w in sorted(extra[d], reverse=True):          # 只加分：比当前平均高才计入
                if b <= 0 or s > a / b:
                    a, b = a + w * s, b + w
            out[d] = a / b if b > 0 and d in gv.profile.dims else None
        if out["tank"] is not None:
            out["tank"] *= tank_factor(pv, gv, baselines, lobby_med)
        res.append(out)
    return res


def _place_score(pv: PV, gv: GV) -> float | None:
    n = len(gv.groups)
    return None if not pv.place or n < 2 else max(0.0, min(100.0, 100.0 * (n - pv.place) / (n - 1)))


LANE_SUBS = ("lane_cs", "lane_adv")                # 对线期的两个差值小维度（对位加分看它们的平均分）


def _lane_score(norms: dict | None, i: int, role: str) -> float | None:
    xs = [norms[mid][i] for mid in LANE_SUBS if norms and mid in norms and norms[mid][i] is not None and BY_ID[mid].weight(role) > 0]
    return sum(xs) / len(xs) if xs else None


def _totals(gv: GV, dims: list, norms: dict | None = None, baselines: Baselines = DEFAULT_BASELINES) -> tuple[list, list]:
    """(总分列表, 每人实际用的维度权重)。"""
    by = {id(pv): d for pv, d in zip(gv.pvs, dims)}
    tots, ws = [], []
    for i, (pv, d) in enumerate(zip(gv.pvs, dims)):
        if gv.profile.lobby:
            w = dict(LOBBY_W)
            order = sorted((k for k in DIMS if d[k] is not None), key=lambda k: -d[k])
            for j, k in enumerate(order):                                # 强项加成
                w[k] *= STRENGTH[min(j, len(STRENGTH) - 1)]
        else:
            w = dict(ROLE_W.get(pv.role, ROLE_W[""]))
            od = by.get(id(pv.opp)) if pv.opp is not None else None
            if od:
                for k in DIMS:
                    if d[k] is not None and od[k] is not None and d[k] - od[k] > BOOST_GAP:
                        w[k] *= 1 + BOOST_MAX * min(1.0, (d[k] - od[k] - BOOST_GAP) / (BOOST_FULL - BOOST_GAP))
        used = {k: w[k] for k in DIMS if d[k] is not None}
        tw = sum(used.values())
        t = sum(used[k] * d[k] for k in used) / tw if tw > 0 else 0.0
        if gv.profile_id == "arena":
            ps = _place_score(pv, gv)
            if ps is not None:
                t = ARENA_PLACE_W * ps + (1 - ARENA_PLACE_W) * t
        t = max(0.0, min(100.0, t + baselines.bonus(pv, gv, _lane_score(norms, i, pv.role))))
        tots.append(0.0 if pv.afk else t)
        ws.append({k: round(v / tw, 4) for k, v in used.items()} if tw > 0 else {})
    if gv.profile.lobby and gv.profile_id != "arena":
        # 全场口径（大乱斗 / 其他模式）：强项加成让每个人都偏向自己最高的几维，本局平均被抬到 56 左右。
        # 把本局计分玩家的平均移回 LOBBY_CENTER（只平移，不改名次与分差）；斗魂有名次分，保持原样。
        live = [t for pv, t in zip(gv.pvs, tots) if not pv.afk]
        if len(live) >= 4:
            shift = LOBBY_CENTER - sum(live) / len(live)
            tots = [0.0 if pv.afk else max(0.0, min(100.0, t + shift)) for pv, t in zip(gv.pvs, tots)]
    return tots, ws


def score(gv: GV, baselines: Baselines = DEFAULT_BASELINES, rank: dict | None = None) -> dict:
    """两轮：第一轮得出各维度与总分；第二轮补"被支援分路的表现"（gank_pay）和"存活贡献"（contrib），再合成。"""
    raw = _raw(gv, False)
    norms = _norms(gv, raw, baselines, rank)
    dims1 = _dims(gv, norms, baselines)
    tot1, _w = _totals(gv, dims1, norms, baselines)
    for pv, d in zip(gv.pvs, dims1):
        ev = [e for e in pv.tf.get("gank_ev") or [] if gv.cut is None or e[0] <= gv.cut]
        num = sum(w * (sum(tot1[j] for j in hs) / len(hs)) for _t, _z, w, hs in ev if hs)
        den = sum(w for _t, _z, w, hs in ev if hs)
        pv.tf["gank_pay"] = num / den if den > 0 else None
        alive = _alive(pv, gv) if not gv.snapshot else None
        others = [d[k] for k in DIMS if k != "survive" and d[k] is not None]
        pv.tf["contrib"] = alive * (sum(others) / len(others)) / 100.0 if alive is not None and others else None
    raw2 = _raw(gv, True)
    raw.update(raw2)
    norms.update(_norms(gv, raw2, baselines, rank))
    dims = _dims(gv, norms, baselines)
    tots, ws = _totals(gv, dims, norms, baselines)
    out = {"raw": raw, "norms": norms, "dims": dims, "totals": tots, "weights": ws, "brk": [{} for _ in gv.pvs], "scv": 3}
    if gv.profile_id == "sr" and not gv.snapshot:
        from . import playstyle                   # 评分 v4：峡谷整局总分按打法 / 强项 / 短板 / 分位校准
        out["v3"] = tots
        out["totals"], out["brk"] = playstyle.apply(sys.modules[__name__], gv, out, baselines)
        out["scv"] = 4
    return out


def _rank(vals: list) -> list:
    """名次（1 = 最高）；None 名次 0。**按显示值并列**（ui-spec §3.1）：显示的一位小数评分相同 = 同名次（`1 1 3 4 5`），
    不会出现"同样 8.7 却 #8 和 #9"。并列者之间谁排前面是显示顺序的事（postgame.team_order_key，按内部精确分），不影响名次数字。"""
    xs = [disp(v) for v in vals if v is not None]
    return [0 if v is None else 1 + sum(1 for x in xs if x > disp(v) + 1e-9) for v in vals]


def curve(gv: GV, baselines: Baselines = DEFAULT_BASELINES, rank: dict | None = None, start: int = CURVE_START) -> dict | None:
    """每分钟快照评分：{"t": [分钟…], "teams": {队: [全队平均…]}, "players": [[每人…] 每分钟]}。没有时间线 → None。
    每分钟的快照整体平移到全场平均 = 50，所以两队都在 50 上下、没有随时间上涨的趋势；两队之差（领先）不受平移影响。"""
    if gv.tl is None or not gv.profile.curve:
        return None
    frames = gv.tl["info"]["frames"]
    last = int(frames[-1]["timestamp"] // 60000)
    groups = sorted(gv.groups)
    if last < start or len(groups) != 2:
        return None
    full = [pv.f for pv in gv.pvs]
    dead = [pv.dead for pv in gv.pvs]
    keep = [(pv.tf.get("gank_pay"), pv.tf.get("contrib")) for pv in gv.pvs]
    ts, series, each = [], {g: [] for g in groups}, []
    try:
        gv.snapshot = True
        for m in range(start, last + 1):
            t = m * 60000.0
            gv.cut = t
            gv.mins = m
            for pv in gv.pvs:
                pv.f = snapshot_facts(gv, pv, t)
                pv.dead = None
            res = score(gv, baselines, rank)
            # 每分钟把全场平均移到 50：早期快照能用的小维度少、整体偏低（D9），曲线只表达"谁领先"，不表达绝对水平
            shift = 50.0 - sum(res["totals"]) / max(1, len(res["totals"]))
            tot = [max(0.0, min(100.0, x + shift)) for x in res["totals"]]
            ts.append(m)
            each.append([round(x, 1) for x in tot])
            for g in groups:
                vals = [tot[i] for i, pv in enumerate(gv.pvs) if pv.group == g]
                series[g].append(round(sum(vals) / len(vals), 1))
    finally:
        gv.snapshot, gv.cut, gv.mins = False, None, gv.length / 60.0
        for pv, f, d, (gp, cb) in zip(gv.pvs, full, dead, keep):
            pv.f, pv.dead = f, d
            pv.tf["gank_pay"], pv.tf["contrib"] = gp, cb
    return {"t": ts, "teams": {str(g): series[g] for g in groups}, "players": each}


def curve_events(gv: GV) -> list:
    """领先曲线上的事件：[{"t": 秒, "kind": first_tower / dragon / elder / grubs / herald / baron / atakhan, "team": 拿到的队}]。"""
    out = []
    if gv.towers:
        b = gv.towers[0]
        teams = sorted({pv.p.team for pv in gv.pvs})
        got = next((t for t in teams if t != b["lost"]), 0) if b["lost"] else 0
        out.append({"t": round(b["t"] / 1000.0), "kind": "first_tower", "team": got})
    for m in gv.monsters:
        kind = MONSTER_KIND.get(m["type"])
        if not kind:
            continue
        if kind == "dragon" and "ELDER" in m["sub"]:
            kind = "elder"
        out.append({"t": round(m["t"] / 1000.0), "kind": kind, "team": m["team"]})
    return sorted(out, key=lambda e: e["t"])


def _blank(gv: GV | None, rep, why: str) -> dict:
    """不评分（重开 / 彻底算不出来）：八维全 n/a、总分 0、名次 0。"""
    for p in rep.players:
        p.six = {d: 0 for d in DIMS}
        p.afx = {}
        p.subs, p.total, p.trank, p.grank = {}, 0.0, 0, 0
        p.brk = {}                              # 评过分后又变成重开 / 出错：不留旧的 v4 分解
        p.role = getattr(p, "role", "") or ""
        p.gank_lanes = {}
        p.afk, p.place = False, 0
    return {"axes": list(DIMS), "na": list(DIMS), "rank": None, "src": {"match": False, "timeline": False},
            "lane_end": None, "lane_src": "", "fights": 0, "role_based": False, "weights": [],
            "profile": gv.profile_id if gv else "generic", "remake": why == "remake", "unrated": why, "curve": None, "events": []}


def _stages(match, timeline):
    yield "timeline", match, timeline
    if timeline is not None:
        yield "match", match, None
    if match is not None:
        yield "eog", None, None


def rate(rep, match=None, timeline=None, rank=None, baselines: Baselines = DEFAULT_BASELINES) -> dict:
    """给全场每个人写 `p.six`（{维: 0–100 整数}，八维）、`p.subs`（{维: [(小维度 id, 原值, 0–1 分)]}）、
    `p.total`（总分 0–100，一位小数）、`p.trank`（全场名次）、`p.grank`（队内名次）、`p.role`；返回整局元数据（也写进 rep.score8）。

    **不向上抛**：带时间线算失败 → 不带时间线重算 → 只用结算数据重算 → 仍失败则本局不评分（八维 n/a）。每一级都记日志。"""
    gv = res = None
    used = None
    for stage, m, t in _stages(match, timeline):
        try:
            gv = GV(rep, m, t)
            used = m
            if gv.remake:
                break
            plain = score(gv, DEFAULT_BASELINES, rank) if baselines.adjusted else None
            res = score(gv, baselines, rank)
            if plain is not None:                  # 修正对总分的影响封顶（不修正的总分 ± ADJ_TOTAL_CAP）
                res["totals"] = [max(p0 - ADJ_TOTAL_CAP, min(p0 + ADJ_TOTAL_CAP, t)) for t, p0 in zip(res["totals"], plain["totals"])]
                res["plain"] = plain["totals"]
            break
        except Exception:
            log.warning("八维评分在「%s」这一级出错，退到下一级", stage, exc_info=True)
            gv = res = None
    if gv is None or res is None:
        meta = _blank(gv, rep, "remake" if gv is not None and gv.remake else "error")
        rep.score8 = meta
        return meta
    na = [d for d in DIMS if all(x[d] is None for x in res["dims"])]
    for i, pv in enumerate(gv.pvs):
        p = pv.p
        p.six = {d: (0 if res["dims"][i][d] is None else int(round(res["dims"][i][d]))) for d in DIMS}
        subs = {d: [] for d in DIMS}
        for mid, col in res["norms"].items():
            s = col[i]
            if s is None:
                continue
            m = BY_ID[mid]
            if m.weight(pv.role) <= 0:
                continue
            subs[m.dim].append((mid, round(res["raw"][mid][i], 3), round(s / 100.0, 3)))
        p.subs = {d: rows for d, rows in subs.items() if d not in na}
        p.total = round(res["totals"][i], 1)
        p.brk = dict(res["brk"][i]) if res.get("brk") and res["brk"][i] else {}
        p.role = pv.role
        p.gank_lanes = dict(pv.tf.get("gank_lanes") or {})
        p.afk = pv.afk
        p.place = pv.place
    for i, r in enumerate(_rank([pv.p.total for pv in gv.pvs])):
        gv.pvs[i].p.trank = r
    for ps in gv.groups.values():
        for pv, r in zip(ps, _rank([q.p.total for q in ps])):
            pv.p.grank = r
    meta = {"axes": list(DIMS), "na": na, "rank": rank,
            "src": {"match": bool(_match_index(used)), "timeline": gv.tl is not None},
            "lane_end": None if gv.lane_end is None else round(gv.lane_end), "lane_src": gv.lane_src,
            "fights": len(gv.fights), "role_based": gv.role_based, "profile": gv.profile_id, "remake": False, "unrated": "",
            "weights": res["weights"], "curve": None, "events": [], "scv": res.get("scv", 3)}
    if baselines.adjusted and res.get("plain") is not None:
        meta["adj"] = baselines.adj                # 这一局用的修正表：只存在本机的对局记录里，不给别人看
        meta["plain"] = [round(x, 1) for x in res["plain"]]
    try:
        meta["curve"] = curve(gv, baselines, rank)
        meta["events"] = curve_events(gv) if gv.tl is not None else []
    except Exception:                                  # 曲线失败不影响评分本身
        log.warning("领先曲线计算出错，本局不画曲线", exc_info=True)
        meta["curve"] = None
    try:
        ach_facts(gv, meta.get("curve"))
    except Exception:                                  # 成就用的事实算不出来：只是这些成就本局不判
        log.warning("成就用的时间线事实计算出错", exc_info=True)
        for pv in gv.pvs:
            pv.p.afx = {}
    rep.score8 = meta
    return meta


def ach_facts(gv: GV, curve_meta: dict | None = None) -> None:
    """主线 3 ④b：战报数据成就要的时间线事实，写进每人的 `p.afx`（只在内存里，不写盘）。
    只有峡谷、有时间线、分路齐（gv.tl 不是 None）时才有；没有 → {}（这些成就本局不判，不近似）。

    - lane_solo_by_opp：对线期（战报的 lane_end，开局到第一座塔）里被对位**单杀**（无助攻）的次数；没有对位 → 不写；
    - lane_cs_diff：对线期结束时补刀（含野怪）比对位多多少（负数 = 落后）；没有对位 → 不写；
    - lane_total_diff：对线期结束那一分钟的快照总分（领先曲线同一套）比对位高多少（内部分）；没有曲线 / 对位 → 不写；
    - fight_first：团战（战报的 _fights，TF_GAP_MS 聚类）里自己是本队第一个阵亡的场数；fights：团战场数；
    - killed_by_max：同一个敌人击杀自己的最多次数（时间线击杀事件）；fb：本局第一个英雄击杀是不是自己；
    - gold_lead：[(毫秒, 本队总经济 − 对面总经济)]，时间线每分钟一帧（只有两队时）。"""
    for pv in gv.pvs:
        pv.p.afx = {}
    if gv.tl is None or gv.remake:
        return
    frames = gv.tl["info"]["frames"]
    le_ms = (gv.lane_end or LANE_FALLBACK) * 1000.0
    groups = sorted(gv.groups)
    lead = {}
    if len(groups) == 2:
        for g in groups:
            other = groups[1] if g == groups[0] else groups[0]
            lead[g] = [(_num(f.get("timestamp")),
                        sum(_num(_pf(f, q.pid).get("totalGold")) for q in gv.groups[g])
                        - sum(_num(_pf(f, q.pid).get("totalGold")) for q in gv.groups[other])) for f in frames]
    c = curve_meta if isinstance(curve_meta, dict) else None
    snap = None
    if c and c.get("t") and c.get("players"):
        m = int((gv.lane_end or LANE_FALLBACK) // 60)
        ts = list(c["t"])
        at = max((i for i, t in enumerate(ts) if t <= m), default=None)
        if at is not None and at < len(c["players"]) and len(c["players"][at]) == len(gv.pvs):
            snap = c["players"][at]
    first_k = gv.kills[0]["killer"] if gv.kills else None
    for j, pv in enumerate(gv.pvs):
        fx: dict = {"fights": len(gv.fights),
                    "fight_first": sum(1 for fi in gv.fights if (fi.get("first_dead") or {}).get(pv.group) == id(pv)),
                    "fb": first_k is pv}
        by = Counter(id(k["killer"]) for k in gv.kills if k["victim"] is pv and k["killer"] is not None and k["killer"].group != pv.group)
        fx["killed_by_max"] = max(by.values(), default=0)
        if pv.opp is not None:
            o = pv.opp
            fx["lane_solo_by_opp"] = sum(1 for k in gv.kills if k["t"] < le_ms and k["victim"] is pv and k["killer"] is o
                                         and not k["assists"])
            fx["lane_cs_diff"] = _num(pv.tf.get("lane_cs")) - _num(o.tf.get("lane_cs"))
            if snap is not None:
                fx["lane_total_diff"] = float(snap[j]) - float(snap[gv.pvs.index(o)])
        if pv.group in lead:
            fx["gold_lead"] = lead[pv.group]
        pv.p.afx = fx


# ---------------------------------------------------------------- 显示
# 对外显示的评分量纲（round 2，owner："评分改成 3.0-16.0 的评分机制"）：**唯一的换算处**。内部计算、存档（six / tot / sub）
# 仍是 0–100；所有给人看的总分、维度分、小维度分、曲线分差都从这里过（JS 端同一组常数在 ui/recap.js 的 RECAP.disp）。
# 旧存档（sv 3）存的就是内部分，所以不用迁移，显示自动是新量纲。**名次按显示值算并列**（`_rank` / `rank_display`），排序仍按内部精确分。
DISP_MIN, DISP_MAX = 3.0, 16.0
DISP_K = (DISP_MAX - DISP_MIN) / 100.0             # 0.13


def disp(v) -> float:
    """内部 0–100 → 显示 3.0–16.0（一位小数）。"""
    return round(DISP_MIN + max(0.0, min(100.0, float(v or 0))) * DISP_K + 1e-9, 1)


def rank_display(totals: list, scored: list | None = None) -> list:
    """一组内部总分 → 名次（按显示值并列；未计分的 0）。charts 的行、旧存档重画都用它，和 `rate()` 写进 trank / grank 的口径一致。"""
    ok = [True] * len(totals) if scored is None else [bool(x) for x in scored]
    return _rank([t if o else None for t, o in zip(totals, ok)])


def disp_text(v) -> str:
    return f"{disp(v):.1f}"


def disp_diff(v) -> float:
    """内部分差 → 显示分差（领先曲线、两队平均差）：只乘比例，不加底分。"""
    return round(float(v or 0) * DISP_K, 2)


def signed_text(v) -> str:
    """显示量纲的带符号分差：`+0.8` / `−0.6` / `0.0`（U+2212；一位小数，.05 远离 0）。"""
    a = math.floor(abs(float(v or 0)) * 10 + 0.5 + 1e-9) / 10
    return f"+{a:.1f}" if v > 0 and a else (f"−{a:.1f}" if v < 0 and a else "0.0")


RETIRED: dict = {}      # 已退役的小维度：旧记录仍要能显示名字与原值（{id: (中文, 英文, 单位)}）


# 小维度的显示名（ui-spec v6.2 §3.3.5：中文全称 ≤ 10 字、英文全称；不写权重 / 基线 / 区间）。Metric 里的 zh / en 是内部说明用的旧名。
# 英文名按维度明细图的栏宽写短（名字放不下要在这张表里改短，图里不截断；规格 §3.3.5）
SUB_NAMES = {
    "kills": ("每 10 分钟击杀", "Kills per 10 min"), "deaths": ("每 10 分钟死亡", "Deaths per 10 min"),
    "assists": ("每 10 分钟助攻", "Assists per 10 min"), "kda_ratio": ("(击杀 + 助攻) ÷ 死亡", "(K + A) ÷ D"),
    "dmg_pm": ("每分钟伤害", "Damage/min"), "dmg_share": ("伤害占比", "Damage share"),
    "dmg_duo": ("小队伤害占比", "Team damage share"), "dmg_late": ("对线期后每分钟伤害", "Late damage/min"),
    "dmg_gold": ("每千金币伤害", "Damage per 1k gold"), "dmg_tf": ("团战伤害占比", "Fight damage share"),
    "dmg_death": ("平均每次死亡前伤害", "Damage per death"),
    "tank_pm": ("每分钟承伤（含减免）", "Taken + blocked/min"), "taken_pm": ("每分钟实际承受伤害", "Damage taken/min"),
    "tank_death": ("平均每次死亡前承伤", "Taken per death"), "tank_late": ("对线期后每分钟承伤", "Late taken/min"),
    "tank_tf": ("团战承伤占比", "Fight taken share"), "tank_gold": ("每千金币承伤", "Taken per 1k gold"),
    "cs_pm": ("每分钟补刀", "CS/min"), "gold_pm": ("每分钟金币", "Gold/min"), "lane_cs": ("对线期补刀差", "Lane CS lead"),
    "cs_team": ("补刀对比同分路", "CS vs. role average"), "turret_pm": ("每分钟推塔伤害", "Tower damage/min"),
    "neutral_pm": ("每分钟野怪与史诗伤害", "Monster damage/min"), "lane_adv": ("对线期经济与经验差", "Lane gold & XP lead"),
    "roam_death": ("支援途中阵亡", "Deaths on roams"),
    "heal_shield": ("每分钟有效治疗与护盾", "Heal & shield/min"), "kp": ("参团率", "Kill participation"),
    "gank": ("每 10 分钟支援", "Ganks per 10 min"), "gank_pay": ("被支援队友的表现", "Helped allies' rating"),
    "tf_part": ("团战参与率", "Fight participation"), "save_ally": ("救下队友", "Allies saved"),
    "cc_pm": ("每分钟控制得分", "CC score/min"), "cc_eff": ("每 10 分钟控制后击杀", "CC kills per 10 min"),
    "cc_all": ("每分钟控制与减速时长", "CC & slow time/min"), "cc_tf": ("团战控制占比", "Fight CC share"),
    "vis_pm": ("每分钟视野得分", "Vision score/min"), "wards_pm": ("每分钟插眼", "Wards placed/min"),
    "pinks_pm": ("每分钟真眼", "Control wards/min"), "wkill_pm": ("每分钟排眼", "Wards cleared/min"),
    "roam": ("每 10 分钟游走", "Roams per 10 min"), "vis_adv": ("视野对位差", "Vision vs. opponent"),
    "obj_part": ("史诗野怪参与率", "Objective presence"),
    "alive": ("存活时间占比", "Time alive"), "life_avg": ("平均每条命", "Average life"), "contrib": ("存活贡献", "Impact while alive"),
    "stay": ("在场时长", "Time in game"),
}
COUNT_SUBS = frozenset({"roam_death", "save_ally"})          # 原始值是次数：`2 次` / `2×`
MINUS = "−"                                                   # U+2212


def fmt(mid: str, v, lang: str = "") -> str:
    """小维度原始值的显示文字（≤ 7 个可见字符）：千分位、百分比、带符号差值（负号 U+2212）、时长 m:ss、次数。
    lang 只影响次数的写法（没给 = 不带量词，旧调用）。"""
    m = BY_ID.get(mid)
    v = float(v or 0)
    u = m.unit if m else (RETIRED.get(mid) or ("", "", ""))[2]
    diff = bool(m) and m.kind == "diff"
    sign = ("+" if v > 0 else MINUS if v < 0 else "") if diff else ""
    if mid in COUNT_SUBS:
        n = f"{v:.1f}".rstrip("0").rstrip(".")
        return f"{n} 次" if lang == "zh" else f"{n}×" if lang else n
    if mid == "gank_pay":                     # 原值是被支援分路的内部分 → 显示量纲
        return disp_text(v)
    if mid in ("dmg_gold", "tank_gold"):      # 每千金币伤害 / 承伤
        return f"{round(v * 1000):,}"
    if mid == "cs_team":                      # 相对同分路平均的差 → 百分比
        return f"{sign}{abs(round(v * 100))}%"
    if u == "%":
        return f"{sign}{abs(round(v * 100))}%" if diff else f"{round(v * 100)}%"
    if u == "p":
        return f"{round(v * 100)}"
    if u == "1":
        return f"{v:.1f}"
    if u == "2":
        return f"{v:.2f}"
    if u == "x":
        return f"{sign}{abs(v):.2f}"
    if u == "s":
        return f"{int(v) // 60}:{int(v) % 60:02d}"
    if diff:
        return f"{sign}{abs(round(v)):,}"
    return f"{v / 1000:.1f}k" if abs(v) >= 100000 else f"{round(v):,}"


def label(mid: str, lang: str) -> str:
    i = 0 if lang == "zh" else 1
    if mid in SUB_NAMES:
        return SUB_NAMES[mid][i]
    m = BY_ID.get(mid)
    if m is None and mid in RETIRED:
        return RETIRED[mid][i]
    return (m.zh if lang == "zh" else m.en) if m else mid


def applicable_subs(all_subs: list) -> dict:
    """本局适用的小维度 {维: [id…]}（METRICS 的顺序）：全场任何一个人有这一项就算适用。all_subs = 每人的
    {维: [(id, 原值, 分), …]}（PlayerLine.subs 或存档里的 compact 形式）。"""
    have: dict = {}
    for subs in all_subs:
        for d, rows in (subs or {}).items():
            have.setdefault(d, set()).update(r[0] for r in rows)
    order = [m.id for m in METRICS]
    return {d: sorted(ids, key=lambda x: order.index(x) if x in order else 99) for d, ids in have.items()}


KDA_COUNTS = {"kills": "k", "deaths": "d", "assists": "a"}
KDA_COUNT_NAMES = {"kills": ("击杀", "Kills"), "deaths": ("死亡", "Deaths"), "assists": ("助攻", "Assists")}


def sub_text(mid: str, raw, lang: str, counts: dict | None = None) -> tuple[str, str]:
    """(名字, 原值文字)。KDA 的三项给了 counts（{"k", "d", "a"} 本局总数）时显示总数（George 12-27：「直接写总击杀 / 死亡 / 助攻」）；
    打分仍按每 10 分钟算（长局不占便宜），只是不这样显示。"""
    if counts and mid in KDA_COUNTS and counts.get(KDA_COUNTS[mid]) is not None:
        return KDA_COUNT_NAMES[mid][0 if lang == "zh" else 1], str(int(counts[KDA_COUNTS[mid]]))
    return label(mid, lang), fmt(mid, raw, lang)


def dims_detail(subs: dict, six: dict, axes: list, na, lang: str = "zh", applicable: dict | None = None, scored: bool = True,
                unit: float = 1.0, counts: dict | None = None) -> list:
    """规格的 `players[].dims`（v6.2）：按轴顺序 [{"axis", "label", "score_display", "subs": [{"key", "name", "score_display",
    "raw_text"}]}]。subs 只含本模式适用的小项；这个人没有数据的小项照排，值写 `–`（score_display = None）——每个人的行数相同。
    分数都是显示量纲（3.0–16.0 一位小数）。不带权重、基线。subs 里每行 (id, 原值, 分)；unit = 分的满分（PlayerLine.subs 是 0–1 → 1；存档的 compact 形式是 0–100 → 100）。"""
    lang = "zh" if lang == "zh" else "en"
    na = set(na or ())
    out = []
    for k in axes:
        if k in na:
            continue
        mine = {r[0]: r for r in (subs or {}).get(k, [])}
        ids = (applicable or {}).get(k) or list(mine)
        rows = []
        for mid in ids:
            r = mine.get(mid)
            if r is None or not scored:
                rows.append({"key": mid, "name": sub_text(mid, 0, lang, counts)[0] if counts else label(mid, lang),
                             "score_display": None, "raw_text": "–"})
                continue
            sc = float(r[2])
            name, text = sub_text(mid, r[1], lang, counts)
            rows.append({"key": mid, "name": name, "score_display": disp(sc * 100 / unit), "raw_text": text})
        out.append({"axis": k, "label": dim_name(k, lang), "score_display": disp((six or {}).get(k, 0)) if scored else None, "subs": rows})
    return out


def dim_name(k: str, lang: str) -> str:
    return NAMES["zh" if lang == "zh" else "en"].get(k, k)


def zone_name(z: str, lang: str) -> str:
    return ZONE_NAMES["zh" if lang == "zh" else "en"].get(z, z)


def compact(subs: dict) -> dict:
    """存进 debriefs.json 的紧凑形式：{维: [[id, 原值, 0–100 分（一位小数；round 3 以前的记录是整数）], …]}。"""
    return {k: [[mid, v, round(n * 100, 1)] for mid, v, n in rows] for k, rows in (subs or {}).items()}
