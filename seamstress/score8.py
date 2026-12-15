"""八维评分 v2（2.1.0 R210，George 2026-12-15 的规格）。

八个大维度：KDA、输出、承伤、发育、支援、控制、地图控制、存活。每个大维度由若干小维度合成：

1. 小维度原值 → 0–100：按**分路基线**（p50 → 50 分，p90 → 90 分，分段线性，封顶 100；越小越好的倒过来；差值类以 0 为 50 分）。
   基线来自公开的分路平均数（R210.md 有出处与表），`Baselines.get()` 留了按英雄 / 段位 / 对位细分的钩子（2.1.1 接
   OP.GG / 自有汇总数据；现在不联网）。不是召唤师峡谷 5v5（大乱斗、斗魂、自定义没分路）→ 基线取**本局全场**
   （中位数 = 50 分，中位数 + 1.28σ = 90 分）。
2. 大维度 = 小维度加权平均；读不到的小维度（没有时间线、没有 challenges、全场都是 0）不参与，权重按剩下的重新分配。
   跨维度共享的小维度（每死输出、每死承伤、经济输出 / 承伤转化比、死亡数、击杀数）在主维度按原权重、在副维度按
   `SECONDARY`（0.5）或更低的副权重计入。
3. 总分 = 八维按**分路权重**（ROLE_W）加权；某一维比对位高出 15 分以上，这一维的权重最多再放大 50%（"支援远高于对位
   则支援影响更高"，对八维一视同仁），再归一。英雄级修正（奶妈治疗、大招刷分…）留钩子 `champ_factor`，现在恒为 1。
4. 时间线（有的话）：对线期 = 开局到**任意一座防御塔被推**；团战 = 击杀事件按时间窗 + 距离聚类、人数够才算；
   分段伤害 / 承伤 / 控制按每分钟快照相减（1 分钟精度）；Gank / 支援按击杀坐标 → 分路、助攻者、时间、是否龙团归因。
5. 全队评分曲线：每分钟用快照（截至该分钟的击杀、经济、补刀、伤害、插眼、资源）跑同一套评分，取全队平均。

公式与表格同步写在 gates/R210.md（网络盘）；改权重要同步那份文档（tests/test_score8.py 会检查每维权重合计 = 1）。
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from . import matchdata

DIMS = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
SV = 3                     # game_detail["sv"]：3 = 八维评分；2 = 2.0.3 六维复合评分；没有 = 原始数值
SECONDARY = 0.5            # 共享小维度在副维度里的权重系数
NAMES = {"zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "support": "支援", "cc": "控制",
                "map": "地图控制", "survive": "存活"},
         "en": {"kda": "KDA", "dmg": "Damage", "tank": "Tank", "farm": "Economy", "support": "Support", "cc": "Control",
                "map": "Map control", "survive": "Survival"}}
ICON = {"kda": "🎯", "dmg": "🔥", "tank": "🛡️", "farm": "🌾", "support": "🤝", "cc": "⛓️", "map": "🗺️", "survive": "🕰️"}
ROLE_ZH = {"TOP": "上单", "JUNGLE": "打野", "MIDDLE": "中单", "BOTTOM": "ADC", "UTILITY": "辅助", "": "未知"}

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

# 时间线规则
TF_GAP_MS = 15000          # 团战聚类：相邻击杀 ≤ 15 秒
TF_DIST = 3000             # …且离上一次击杀 ≤ 3000 码
TF_MIN_KILLS, TF_MIN_PEOPLE = 3, 6     # ≥ 3 次击杀，或 ≥ 2 次击杀且 ≥ 6 人卷入
TF_PAD = (10000, 5000)     # 团战时间窗：第一次击杀前 10 秒到最后一次后 5 秒
LANE_FALLBACK = 14 * 60    # 一座塔都没倒（投降 / 短局）→ 对线期按 14 分钟算
NEAR_MS, NEAR_DIST = 15000, 3000       # 支援时"附近阵亡"：前后 15 秒、3000 码内
EPIC_MS, EPIC_DIST = 60000, 3500       # 龙团：击杀离一次史诗野怪击杀 ≤ 60 秒、≤ 3500 码
MAP_W, MAP_H = 14870.0, 14980.0        # 召唤师峡谷坐标范围
CURVE_START = 5                        # 评分曲线从第 5 分钟开始（更早的每分钟率太吵）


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


class GV:
    def __init__(self, rep, match=None, timeline=None):
        from . import postgame as P
        self.rep = rep
        self.mode = rep.mode or ""
        self.length = max(60.0, float(rep.length or 0))
        self.mins = self.length / 60.0
        self.snapshot = False
        self.cut = None                                # 快照：只看这个时间（毫秒）之前的事件
        arena = self.mode == "CHERRY"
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
            pv = PV(p=p, i=i, role=pos if pos in ROLES else "", group=(p.sub if arena and p.sub else p.team),
                    pid=int((m or {}).get("participantId") or 0), f=f)
            pv.dead = P.dead_time(p, rep)
            self.pvs.append(pv)
        self.rift = self.mode in ("CLASSIC", "SWIFTPLAY", "") and len(self.pvs) == 10 and \
            sorted(Counter(pv.group for pv in self.pvs).values()) == [5, 5]
        if self.rift:
            _infer_roles(self.pvs)
        self.role_based = self.rift and sum(1 for pv in self.pvs if pv.role) >= 8
        for pv in self.pvs:
            pv.opp = next((q for q in self.pvs if q.group != pv.group and q.role and q.role == pv.role), None) if self.rift else None
            if pv.role == "UTILITY":
                pv.adc = next((q for q in self.pvs if q.group == pv.group and q.role == "BOTTOM"), None)
        self.groups: dict = {}
        for pv in self.pvs:
            self.groups.setdefault(pv.group, []).append(pv)
        self.tl = None
        self.lane_end = None
        self.lane_src = ""
        self.fights: list = []
        self.kills: list = []
        self.monsters: list = []
        self.has_dmg_frames = False
        if timeline and self.rift and all(pv.pid for pv in self.pvs):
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


def _infer_roles(pvs: list) -> None:
    """峡谷缺位置时按队补：带惩戒（或打野怪最多）= 打野；剩下补刀最少 = 辅助。其余仍未知（用通用基线）。"""
    for g in {pv.group for pv in pvs}:
        team = [pv for pv in pvs if pv.group == g]
        if all(pv.role for pv in team):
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
    p = e.get("position")
    if not isinstance(p, dict):
        return None
    x, y = p.get("x"), p.get("y")
    return (float(x), float(y)) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else None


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
    v = (pf.get("damageStats") or {}).get(key)
    return float(v) if isinstance(v, (int, float)) else None


def _analyze(gv: GV) -> None:
    frames = gv.tl["info"]["frames"]
    by_pid = {pv.pid: pv for pv in gv.pvs}
    events = [e for f in frames for e in f["events"]]
    gv.has_dmg_frames = any(_dmg(_pf(f, pv.pid), "totalDamageDoneToChampions") is not None for f in frames[1:] for pv in gv.pvs[:1])
    # 对线期结束 = 任意一座防御塔被推（BUILDING_KILL / TOWER_BUILDING）
    tower = next((e for e in events if e.get("type") == "BUILDING_KILL" and str(e.get("buildingType", "")).upper() == "TOWER_BUILDING"), None)
    if tower:
        gv.lane_end, gv.lane_src = float(tower.get("timestamp") or 0) / 1000.0, "first_tower"
    else:
        gv.lane_end, gv.lane_src = min(LANE_FALLBACK, gv.length), "fallback_14"
    for e in events:
        if e.get("type") == "CHAMPION_KILL" and by_pid.get(int(e.get("victimId") or 0)):
            gv.kills.append({"t": float(e.get("timestamp") or 0), "killer": by_pid.get(int(e.get("killerId") or 0)),
                             "victim": by_pid[int(e["victimId"])],
                             "assists": [by_pid[a] for a in e.get("assistingParticipantIds") or [] if a in by_pid],
                             "pos": _pos(e)})
        elif e.get("type") == "ELITE_MONSTER_KILL":
            k = by_pid.get(int(e.get("killerId") or 0))
            team = int(e.get("killerTeamId") or (k.p.team if k else 0))
            gv.monsters.append({"t": float(e.get("timestamp") or 0), "team": team, "type": str(e.get("monsterType") or ""),
                                "who": [x for x in [k] + [by_pid[a] for a in e.get("assistingParticipantIds") or [] if a in by_pid] if x],
                                "pos": _pos(e), "assists_known": "assistingParticipantIds" in e})
    for m in gv.monsters:
        if not m["assists_known"] and m["pos"]:
            _near_monster(gv, m, frames)
    _fights(gv)
    _gank(gv)
    _phase(gv, frames)


def _near_monster(gv: GV, m: dict, frames: list) -> None:
    """V4 时间线的史诗野怪事件没有助攻者：本队在前后 60 秒、3500 码内有击杀 / 助攻的人，以及最近一帧站在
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
            gv.fights.append({"t0": c[0]["t"] - TF_PAD[0], "t1": c[-1]["t"] + TF_PAD[1], "kills": len(c),
                              "who": {id(x) for k in c for x in [k["killer"], *k["assists"]] if x}})


def _gank(gv: GV) -> None:
    """支援 / Gank 归因：击杀者或助攻者不在自己的分路区域 → 一次支援。
    权重 = 时间权重 ×（龙团 1.5）；被支援的本路队友在前后 15 秒内阵亡 → ×0.5；支援者自己在附近阵亡 → ×0.5，
    并记进他的"支援阵亡"（发育维度的扣分项）。对线期内的离线击杀 / 助攻另记"游走"（地图控制）。"""
    for pv in gv.pvs:
        pv.tf.update(gank=0.0, gank_ev=[], roam=0, roam_death=0.0, gank_lanes=Counter())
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
        epic = any(abs(m["t"] - t) <= EPIC_MS and _dist(m["pos"], k["pos"]) <= EPIC_DIST for m in gv.monsters)
        for x in inv:
            if z in HOME.get(x.role, ()) or not x.role:
                continue
            if gv.lane_end is not None and t / 1000.0 < gv.lane_end:
                x.tf["roam"] += 1
            helped = [y for y in inv if y is not x and z in HOME.get(y.role, ())]
            if z == "JG":
                mate = next((y for y in inv if y is not x and y.role == k["victim"].role), None)
                if mate and mate not in helped:
                    helped.append(mate)
            owners = [y for y in gv.team(x) if y is not x and z in HOME.get(y.role, ())]
            w = time_weight(t / 1000.0) * (1.5 if epic else 1.0)
            if not helped:
                w *= 0.5                          # 本路没人参与：算游走击杀，支援分减半
            if any(v in (helped or owners) and abs(dt - t) <= NEAR_MS for dt, v, _p in deaths):
                w *= 0.5                          # 支援时本路队友也阵亡
            if any(v is x and abs(dt - t) <= NEAR_MS and _dist(p, k["pos"]) <= NEAR_DIST for dt, v, p in deaths):
                w *= 0.5                          # 支援时自己阵亡：支援分减半，并扣发育
                x.tf["roam_death"] += time_weight(t / 1000.0)
            x.tf["gank"] += w
            x.tf["gank_ev"].append((t, z, w, [y.i for y in helped]))
            x.tf["gank_lanes"][z] += 1


def _phase(gv: GV, frames: list) -> None:
    """按每分钟快照切：对线期结束时的补刀 / 经济 + 经验差，对线期后分均伤害 / 承伤，团战伤害 / 承伤 / 控制。"""
    le_ms = (gv.lane_end or LANE_FALLBACK) * 1000.0
    f_le, f_end = _frame_at(frames, le_ms), frames[-1]
    end_ms = max(f_end["timestamp"], 1.0)
    for pv in gv.pvs:
        a = _pf(f_le, pv.pid)
        pv.tf["lane_cs"] = float(a.get("minionsKilled", 0) or 0) + float(a.get("jungleMinionsKilled", 0) or 0)
        pv.tf["lane_gx"] = float(a.get("totalGold", 0) or 0) + float(a.get("xp", 0) or 0)
        pv.tf["lane_k"] = sum(1 for k in gv.kills if k["t"] < le_ms and k["killer"] is pv)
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
        pv.tf["tf_n"] = sum(1 for fi in gv.fights if id(pv) in fi["who"])
        if not gv.fights:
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


# ---------------------------------------------------------------- 快照（评分曲线）
def snapshot_facts(gv: GV, pv: PV, t_ms: float) -> dict:
    """截至 t 的字段（与结算字段同名），只放时间线里真有的。"""
    frames = gv.tl["info"]["frames"]
    f = _pf(_frame_at(frames, t_ms), pv.pid)
    out = {"kills": float(sum(1 for k in gv.kills if k["t"] <= t_ms and k["killer"] is pv)),
           "deaths": float(sum(1 for k in gv.kills if k["t"] <= t_ms and k["victim"] is pv)),
           "assists": float(sum(1 for k in gv.kills if k["t"] <= t_ms and pv in k["assists"])),
           "goldEarned": float(f.get("totalGold", 0) or 0),
           "totalMinionsKilled": float(f.get("minionsKilled", 0) or 0),
           "neutralMinionsKilled": float(f.get("jungleMinionsKilled", 0) or 0),
           "champLevel": float(f.get("level", 0) or 0)}
    for key, k5 in (("totalDamageDoneToChampions", "totalDamageDealtToChampions"), ("totalDamageTaken", "totalDamageTaken")):
        v = _dmg(f, key)
        if v is not None:
            out[k5] = v
    evs = [e for fr in frames for e in fr["events"] if float(e.get("timestamp") or 0) <= t_ms]
    out["wardsPlaced"] = float(sum(1 for e in evs if e.get("type") == "WARD_PLACED" and int(e.get("creatorId") or 0) == pv.pid))
    out["wardsKilled"] = float(sum(1 for e in evs if e.get("type") == "WARD_KILL" and int(e.get("killerId") or 0) == pv.pid))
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


def _cs_vs_team(pv, gv):
    """（本人 − 敌方非辅助平均补刀）+（本人 − 自家非辅助平均补刀），每分钟；辅助用自家 ADC 的值。"""
    src = pv.adc if pv.role == "UTILITY" else pv
    if src is None or (pv.role == "UTILITY" and src is pv):
        return None
    mine = CS(src)
    if mine is None:
        return None
    own = [CS(q) or 0.0 for q in gv.team(src) if q.role != "UTILITY" and q is not src]
    foe = [CS(q) or 0.0 for q in gv.foes(src) if q.role != "UTILITY"]
    if not own or not foe:
        return None
    return ((mine - sum(foe) / len(foe)) + (mine - sum(own) / len(own))) / gv.mins


def _kp(pv, gv):
    v = fv(pv, "killParticipation") if not gv.snapshot else None
    if v is not None:
        return min(1.0, v)
    tk = sum(_n(q, "kills") for q in gv.team(pv))
    return min(1.0, (_n(pv, "kills") + _n(pv, "assists")) / tk) if tk > 0 else 0.0


def _heal_shield(pv, gv):
    v = fv(pv, "effectiveHealAndShielding")
    if v is None:
        a, b = fv(pv, "totalHealsOnTeammates"), fv(pv, "totalDamageShieldedOnTeammates")
        if a is None and b is None:
            return None
        v = (a or 0.0) + (b or 0.0)
    return v / gv.mins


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
    """史诗野怪（龙 / 先锋 / 大龙 / 虚空巢虫）参与率：时间线 ELITE_MONSTER_KILL 的击杀者 + 助攻者；
    没有时间线 → challenges 的 dragon / riftHerald / baron Takedowns ÷ 本队史诗野怪数。"""
    if gv.tl is not None:
        ms = [m for m in gv.monsters if m["team"] == pv.p.team and (gv.cut is None or m["t"] <= gv.cut)]
        if not ms:
            return None
        return sum(1 for m in ms if pv in m["who"]) / len(ms)
    if gv.snapshot:
        return None
    ch = pv.f.get("challenges") or {}
    keys = ("dragonTakedowns", "riftHeraldTakedowns", "baronTakedowns")
    if not any(isinstance(ch.get(k), (int, float)) for k in keys):
        return None
    mine = sum(float(ch.get(k) or 0) for k in keys)
    team = max(mine, max((sum(float((q.f.get("challenges") or {}).get(k) or 0) for k in keys) for q in gv.team(pv)), default=0.0))
    return mine / team if team > 0 else None


def _alive(pv, gv):
    return None if pv.dead is None else max(0.0, 1.0 - pv.dead / gv.length)


def _life_avg(pv, gv):
    return None if pv.dead is None else (gv.length - pv.dead) / (_n(pv, "deaths") + 1)


@dataclass(frozen=True)
class Metric:
    id: str
    dim: str
    w: float                              # 主维度权重（同维合计 1）
    kind: str                             # hi 越大越好 / lo 越小越好 / diff 有正负，0 = 50 分
    fn: Callable
    zh: str
    en: str
    unit: str = ""                        # 显示："" 整数 / "1" 一位小数 / "%" / "s" 秒 / "x" 两位小数
    also: tuple = ()                      # 副维度 ((维, 系数), …)：副权重 = w × 系数
    rw: tuple = ()                        # 分路覆盖权重 ((分路, w), …)
    late: bool = False                    # 依赖第一轮结果（gank_pay / contrib）

    def weight(self, role: str) -> float:
        return dict(self.rw).get(role, self.w)


M = Metric
METRICS: tuple = (
    # KDA：K / D / A；辅助的助攻权重更高、死亡更低（OP.GG 英雄 / 对位修正留给 2.1.1）
    M("kills", "kda", .35, "hi", lambda pv, gv: _pm(fv(pv, "kills"), gv, 10), "击杀 / 10 分钟", "Kills / 10 min", "1",
      also=(("farm", .3),), rw=(("UTILITY", .15), ("JUNGLE", .30))),
    M("deaths", "kda", .35, "lo", lambda pv, gv: _pm(fv(pv, "deaths"), gv, 10), "死亡 / 10 分钟", "Deaths / 10 min", "1",
      also=(("survive", SECONDARY),), rw=(("UTILITY", .25),)),
    M("assists", "kda", .30, "hi", lambda pv, gv: _pm(fv(pv, "assists"), gv, 10), "助攻 / 10 分钟", "Assists / 10 min", "1",
      rw=(("UTILITY", .60), ("JUNGLE", .35))),
    # 输出
    M("dmg_pm", "dmg", .20, "hi", lambda pv, gv: _pm(DMG(pv), gv), "总输出 / 分", "Champion damage / min"),
    M("dmg_share", "dmg", .20, "hi", lambda pv, gv: _share(pv, gv, DMG), "伤害占比", "Damage share", "%"),
    M("dmg_late", "dmg", .15, "hi", _tl("dmg_late"), "对线期后输出 / 分", "Damage / min after laning"),
    M("dmg_gold", "dmg", .15, "hi", lambda pv, gv: DMG(pv) / _n(pv, "goldEarned") if DMG(pv) is not None and _n(pv, "goldEarned") > 0 else None,
      "经济输出转化比", "Damage per gold", "x", also=(("farm", SECONDARY),)),
    M("dmg_tf", "dmg", .15, "hi", _tf_share("tf_dmg"), "团战输出占比", "Teamfight damage share", "%"),
    M("dmg_death", "dmg", .15, "hi", lambda pv, gv: None if DMG(pv) is None else DMG(pv) / max(1.0, _n(pv, "deaths")),
      "每死输出", "Damage per death", also=(("survive", SECONDARY),)),
    # 承伤
    M("tank_pm", "tank", .20, "hi", lambda pv, gv: _pm(TANK(pv), gv), "总承伤 / 分（含减免）", "Damage absorbed / min"),
    M("taken_pm", "tank", .20, "hi", lambda pv, gv: _pm(fv(pv, "totalDamageTaken"), gv), "实际承伤 / 分", "Damage taken / min"),
    M("tank_death", "tank", .15, "hi", lambda pv, gv: None if TANK(pv) is None else TANK(pv) / max(1.0, _n(pv, "deaths")),
      "每死承伤", "Damage absorbed per death", also=(("survive", SECONDARY),)),
    M("tank_gold", "tank", .15, "hi", lambda pv, gv: TANK(pv) / _n(pv, "goldEarned") if TANK(pv) is not None and _n(pv, "goldEarned") > 0 else None,
      "经济承伤转化比", "Damage absorbed per gold", "x", also=(("farm", SECONDARY),)),
    M("tank_late", "tank", .15, "hi", _tl("tank_late"), "对线期后承伤 / 分", "Damage taken / min after laning"),
    M("tank_tf", "tank", .15, "hi", _tf_share("tf_tank"), "团战承伤占比", "Teamfight damage-taken share", "%"),
    # 发育
    M("cs_pm", "farm", .25, "hi", lambda pv, gv: _pm(CS(pv), gv), "分均补刀", "CS / min", "1", rw=(("UTILITY", .10),)),
    M("lane_cs", "farm", .18, "diff", _lane_cs, "对线期补刀差（一塔前）", "CS lead at first tower", rw=(("UTILITY", 0.0),)),
    M("cs_team", "farm", .15, "diff", _cs_vs_team, "补刀对比全场（除辅助）", "CS vs. lobby (non-support)", "1"),
    M("turret_pm", "farm", .12, "hi", lambda pv, gv: _pm(fv(pv, "damageDealtToTurrets", "damageDealtToBuildings"), gv),
      "对塔伤害 / 分", "Turret damage / min"),
    M("neutral_pm", "farm", .05, "hi", _neutral, "中立资源伤害 / 分", "Epic-objective damage / min"),
    M("lane_adv", "farm", .10, "diff", _lane_adv, "对线期经济 + 经验差", "Gold + XP lead at first tower"),
    M("roam_death", "farm", .10, "lo", _tl("roam_death"), "支援中阵亡（加权）", "Deaths while roaming (weighted)", "1"),
    # 支援
    M("heal_shield", "support", .25, "hi", _heal_shield, "有效治疗 + 护盾 / 分", "Effective heal + shield / min",
      rw=(("TOP", .10), ("JUNGLE", .10), ("MIDDLE", .10), ("BOTTOM", .10), ("UTILITY", .30))),
    M("kp", "support", .20, "hi", _kp, "参团率（亲和）", "Kill participation", "%"),
    M("gank", "support", .30, "hi", lambda pv, gv: None if (gv.tl is None or gv.snapshot) else pv.tf.get("gank", 0.0) / gv.mins * 10,
      "Gank / 支援（加权，每 10 分钟）", "Ganks & assists away from lane (weighted / 10 min)", "1"),
    M("gank_pay", "support", .15, "hi", lambda pv, gv: pv.tf.get("gank_pay"), "被支援分路的表现", "How the helped lanes played",
      late=True),
    M("save_ally", "support", .10, "hi", lambda pv, gv: None if gv.snapshot else fv(pv, "saveAllyFromDeath"), "救下队友", "Allies saved",
      rw=(("TOP", .05), ("JUNGLE", .05), ("MIDDLE", .05), ("BOTTOM", .05))),
    # 控制
    M("cc_pm", "cc", .35, "hi", lambda pv, gv: _pm(fv(pv, "timeCCingOthers"), gv), "控制得分 / 分", "CC score / min", "1"),
    M("cc_eff", "cc", .30, "hi", lambda pv, gv: None if gv.snapshot else _pm(fv(pv, "immobilizeAndKillWithAlly"), gv, 10),
      "有效控制（控制后击杀，/10 分钟）", "Immobilize-and-kill / 10 min", "1"),
    M("cc_all", "cc", .10, "hi", lambda pv, gv: _pm(fv(pv, "totalTimeCCDealt"), gv), "总控制时长（含减速）/ 分", "Total CC incl. slows / min", "1"),
    M("cc_tf", "cc", .25, "hi", _tf_share("tf_cc"), "团战控制占比", "Teamfight CC share", "%"),
    # 地图控制
    M("vis_pm", "map", .20, "hi", lambda pv, gv: _pm(fv(pv, "visionScore") if not gv.snapshot else None, gv), "分均视野得分", "Vision score / min", "1"),
    M("wards_pm", "map", .12, "hi", lambda pv, gv: _pm(fv(pv, "wardsPlaced"), gv), "分均插眼", "Wards placed / min", "1"),
    M("pinks_pm", "map", .10, "hi", lambda pv, gv: None if gv.snapshot else _pinks(pv, gv), "分均真眼", "Control wards / min", "1"),
    M("wkill_pm", "map", .12, "hi", lambda pv, gv: _pm(fv(pv, "wardsKilled"), gv), "分均排眼", "Wards cleared / min", "1"),
    M("roam", "map", .12, "hi", lambda pv, gv: None if (gv.tl is None or gv.snapshot)
      else pv.tf.get("roam", 0) / max(1.0, (gv.lane_end or LANE_FALLBACK) / 60.0) * 10,
      "游走率（对线期离线击杀 / 助攻，每 10 分钟）", "Roams during laning (/10 min)", "1"),
    M("vis_adv", "map", .12, "diff", lambda pv, gv: None if gv.snapshot else _vis_adv(pv, gv), "视野对位压制", "Vision lead over lane opponent", "%"),
    M("obj_part", "map", .22, "hi", _obj_part, "龙 / 先锋 / 大龙参与率", "Epic-monster participation", "%"),
    # 存活
    M("alive", "survive", .35, "hi", lambda pv, gv: None if gv.snapshot else _alive(pv, gv), "存活时间占比", "Time alive", "%"),
    M("life_avg", "survive", .25, "hi", lambda pv, gv: None if gv.snapshot else _life_avg(pv, gv), "平均每条命", "Average life", "s"),
    M("contrib", "survive", .40, "hi", lambda pv, gv: pv.tf.get("contrib"), "存活贡献（存活 × 其他维度）", "Survival × impact", "1",
      late=True),
)
BY_ID = {m.id: m for m in METRICS}

# ---------------------------------------------------------------- 基线（p50, p90）；lo：(p50, 好)；diff：(0, 好)
# 初始值：League of Graphs / Mobalytics / op.gg 公开的分路平均（铂金–翡翠附近，2025 赛季）取整；见 R210.md。
_R = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")


def _rows(*vals):
    return dict(zip(_R, vals))


BASE: dict = {
    "kills": _rows((1.7, 3.0), (1.8, 3.2), (2.2, 3.8), (2.4, 4.0), (0.6, 1.4)),
    "deaths": _rows((1.9, 1.0), (1.8, 1.0), (1.8, 1.0), (1.8, 0.9), (2.0, 1.1)),
    "assists": _rows((2.0, 3.5), (3.0, 4.8), (2.5, 4.2), (2.4, 4.0), (4.0, 6.0)),
    "dmg_pm": _rows((650, 1000), (500, 800), (750, 1150), (750, 1150), (320, 550)),
    "dmg_share": _rows((.22, .30), (.17, .25), (.26, .34), (.27, .35), (.09, .15)),
    "dmg_late": _rows((800, 1250), (650, 1000), (900, 1400), (950, 1450), (380, 650)),
    "dmg_gold": _rows((1.6, 2.3), (1.3, 1.9), (1.9, 2.6), (1.6, 2.2), (2.0, 3.0)),
    "dmg_tf": _rows((.22, .30), (.17, .25), (.26, .34), (.27, .35), (.09, .15)),
    "dmg_death": _rows((4500, 9000), (3500, 7000), (5000, 10000), (5000, 10000), (2000, 4500)),
    "tank_pm": _rows((1600, 2600), (1500, 2300), (900, 1400), (700, 1100), (800, 1300)),
    "taken_pm": _rows((900, 1350), (850, 1250), (650, 950), (560, 850), (550, 850)),
    "tank_death": _rows((12000, 24000), (11000, 22000), (6500, 13000), (5000, 10000), (6000, 12000)),
    "tank_gold": _rows((3.6, 5.5), (3.6, 5.2), (2.2, 3.2), (1.6, 2.4), (3.1, 4.8)),
    "tank_late": _rows((1900, 3000), (1700, 2600), (1100, 1700), (900, 1400), (1000, 1600)),
    "tank_tf": _rows((.26, .36), (.24, .32), (.17, .24), (.14, .20), (.18, .26)),
    "cs_pm": _rows((6.8, 8.3), (5.8, 7.0), (7.2, 8.7), (7.6, 9.2), (1.2, 2.0)),
    "lane_cs": _rows((0, 15), (0, 12), (0, 15), (0, 15), (0, 10)),
    "cs_team": _rows((0, 0.8), (0, 0.5), (0, 1.2), (0, 1.5), (0, 1.5)),
    "turret_pm": _rows((180, 380), (60, 150), (120, 280), (170, 360), (40, 110)),
    "neutral_pm": _rows((60, 200), (700, 1000), (60, 200), (80, 250), (30, 120)),
    "lane_adv": _rows((0, 1200), (0, 1200), (0, 1200), (0, 1200), (0, 600)),
    "roam_death": _rows((0.5, 0.0), (0.8, 0.0), (0.5, 0.0), (0.5, 0.0), (0.6, 0.0)),
    "heal_shield": _rows((10, 40), (15, 50), (20, 80), (10, 40), (180, 350)),
    "kp": _rows((.45, .62), (.58, .72), (.52, .68), (.52, .68), (.60, .75)),
    "gank": _rows((.6, 1.5), (2.0, 3.5), (1.0, 2.2), (.5, 1.3), (1.2, 2.6)),
    "gank_pay": _rows((50, 70), (50, 70), (50, 70), (50, 70), (50, 70)),
    "save_ally": _rows((.2, 1.0), (.2, 1.0), (.2, 1.0), (.2, 1.0), (.5, 2.0)),
    "cc_pm": _rows((.9, 1.8), (.9, 1.7), (.8, 1.6), (.5, 1.0), (1.3, 2.4)),
    "cc_eff": _rows((.8, 1.8), (1.2, 2.4), (1.0, 2.0), (.4, 1.0), (2.0, 3.6)),
    "cc_all": _rows((12, 30), (10, 25), (12, 28), (8, 18), (15, 35)),
    "cc_tf": _rows((.22, .32), (.22, .32), (.20, .30), (.12, .20), (.26, .38)),
    "vis_pm": _rows((.6, .9), (1.1, 1.5), (.7, 1.0), (.65, .95), (2.2, 2.9)),
    "wards_pm": _rows((.30, .45), (.35, .55), (.30, .45), (.35, .50), (1.0, 1.4)),
    "pinks_pm": _rows((.06, .12), (.12, .20), (.07, .13), (.06, .12), (.20, .32)),
    "wkill_pm": _rows((.10, .20), (.20, .35), (.12, .22), (.12, .22), (.25, .42)),
    "roam": _rows((.5, 1.2), (2.5, 4.0), (1.0, 2.2), (.4, 1.0), (1.0, 2.2)),
    "vis_adv": _rows((0, .4), (0, .4), (0, .4), (0, .4), (0, .4)),
    "obj_part": _rows((.35, .60), (.80, 1.0), (.50, .75), (.55, .80), (.60, .85)),
    "alive": _rows((.91, .97), (.92, .97), (.92, .97), (.92, .97), (.91, .97)),
    "life_avg": _rows((300, 700), (300, 700), (300, 700), (300, 700), (300, 700)),
    "contrib": _rows((.45, .62), (.45, .62), (.45, .62), (.45, .62), (.45, .62)),
}


class Baselines:
    """基线查询。2.1.0 只有分路表；`champ` / `rank` / `opp` 是给 2.1.1（OP.GG / 自有汇总、按段位 / 英雄 / 对位）的钩子：
    子类覆盖 `lookup()` 返回 (p50, p90) 即可；返回 None 时退回分路表。"""

    def lookup(self, mid: str, role: str, champ: int = 0, rank: dict | None = None, opp: int = 0):
        return None

    def get(self, mid: str, role: str, champ: int = 0, rank: dict | None = None, opp: int = 0):
        hit = self.lookup(mid, role, champ, rank, opp)
        if hit:
            return hit
        row = BASE.get(mid) or {}
        if role in row:
            return row[role]
        if not row:
            return None
        a = [v[0] for v in row.values()]
        b = [v[1] for v in row.values()]
        return (sum(a) / len(a), sum(b) / len(b))


DEFAULT_BASELINES = Baselines()


def champ_factor(mid: str, champ: int, role: str) -> float:
    """英雄级修正（奶妈治疗、大招刷控制…）：要某英雄在某分路有足够样本后才启用（2.1.1），现在恒为 1。"""
    return 1.0


def matchup_bonus(pv: PV, gv: GV) -> float:
    """对位难度加成（"难打的对位打出了线杀 / 优势"）：需要 OP.GG 同段位对位数据，没有数据按 0（不加不减）。"""
    return 0.0


def to100(kind: str, v: float, base) -> float:
    """原值 → 0–100（分段线性）。"""
    a, b = float(base[0]), float(base[1])
    if kind == "hi":
        if v <= a:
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


def _game_base(kind: str, vals: list):
    """非峡谷 / 分路不全：本局全场为基线（中位数 = 50 分，中位数 ± 1.28σ = 90 分）。"""
    xs = sorted(vals)
    n = len(xs)
    med = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2
    mean = sum(xs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / n)
    spread = max(sd * 1.28, abs(med) * 0.25, 1e-6)
    if kind == "hi":
        return (med, med + spread) if med > 0 else (max(spread, 1e-6), max(spread, 1e-6) * 2)
    if kind == "lo":
        return (max(med, 1e-6), max(0.0, med - spread))
    return (med, med + spread)


# ---------------------------------------------------------------- 评分
def _raw(gv: GV, late: bool) -> dict:
    """{metric_id: [每人原值或 None]}；全场都读不到 / 都是 0 → 不参与。"""
    out = {}
    for m in METRICS:
        if m.late != late:
            continue
        vals = []
        for pv in gv.pvs:
            try:
                v = m.fn(pv, gv)
            except (TypeError, ValueError, ZeroDivisionError, KeyError, AttributeError):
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
        gbase = _game_base(m.kind, present) if not gv.role_based else None
        col = []
        for pv, v in zip(gv.pvs, vals):
            if v is None:
                col.append(None)
                continue
            base = gbase or baselines.get(mid, pv.role, int(getattr(pv.p, "champion_id", 0) or 0), rank,
                                          int(getattr(pv.opp.p, "champion_id", 0) or 0) if pv.opp else 0)
            if base is None:
                base = _game_base(m.kind, present)
            col.append(to100(m.kind, v, base) * champ_factor(mid, int(getattr(pv.p, "champion_id", 0) or 0), pv.role))
        out[mid] = col
    return out


def _dims(gv: GV, norms: dict) -> list:
    """每人 {维: 分数 | None}（None = 这一维没有任何可读小维度）。"""
    res = []
    for i, pv in enumerate(gv.pvs):
        acc = {d: [0.0, 0.0] for d in DIMS}
        for mid, col in norms.items():
            s = col[i]
            if s is None:
                continue
            m = BY_ID[mid]
            w = m.weight(pv.role)
            if w <= 0:
                continue
            acc[m.dim][0] += w * s
            acc[m.dim][1] += w
            for d2, k in m.also:
                acc[d2][0] += w * k * s
                acc[d2][1] += w * k
        res.append({d: (a / b if b > 0 else None) for d, (a, b) in acc.items()})
    return res


def _totals(gv: GV, dims: list) -> tuple[list, list]:
    """(总分列表, 每人实际用的维度权重)。"""
    by = {id(pv): d for pv, d in zip(gv.pvs, dims)}
    tots, ws = [], []
    for pv, d in zip(gv.pvs, dims):
        w = dict(ROLE_W.get(pv.role, ROLE_W[""]))
        od = by.get(id(pv.opp)) if pv.opp is not None else None
        if od:
            for k in DIMS:
                if d[k] is not None and od[k] is not None and d[k] - od[k] > BOOST_GAP:
                    w[k] *= 1 + BOOST_MAX * min(1.0, (d[k] - od[k] - BOOST_GAP) / (BOOST_FULL - BOOST_GAP))
        used = {k: w[k] for k in DIMS if d[k] is not None}
        tw = sum(used.values())
        t = sum(used[k] * d[k] for k in used) / tw if tw > 0 else 0.0
        t = max(0.0, min(100.0, t + matchup_bonus(pv, gv)))
        tots.append(t)
        ws.append({k: round(v / tw, 4) for k, v in used.items()} if tw > 0 else {})
    return tots, ws


def score(gv: GV, baselines: Baselines = DEFAULT_BASELINES, rank: dict | None = None) -> dict:
    """两轮：第一轮得出各维度与总分；第二轮补"被支援分路的表现"（gank_pay）和"存活贡献"（contrib），再合成。"""
    raw = _raw(gv, False)
    norms = _norms(gv, raw, baselines, rank)
    dims1 = _dims(gv, norms)
    tot1, _w = _totals(gv, dims1)
    for pv, d in zip(gv.pvs, dims1):
        ev = pv.tf.get("gank_ev") or []
        num = sum(w * (sum(tot1[j] for j in hs) / len(hs)) for _t, _z, w, hs in ev if hs)
        den = sum(w for _t, _z, w, hs in ev if hs)
        pv.tf["gank_pay"] = num / den if den > 0 else None
        alive = _alive(pv, gv) if not gv.snapshot else None
        others = [d[k] for k in DIMS if k != "survive" and d[k] is not None]
        pv.tf["contrib"] = alive * (sum(others) / len(others)) / 100.0 if alive is not None and others else None
    raw2 = _raw(gv, True)
    raw.update(raw2)
    norms.update(_norms(gv, raw2, baselines, rank))
    dims = _dims(gv, norms)
    tots, ws = _totals(gv, dims)
    return {"raw": raw, "norms": norms, "dims": dims, "totals": tots, "weights": ws}


def _rank(vals: list) -> list:
    """名次（1 = 最高，并列同名次）；None 名次 0。"""
    xs = [v for v in vals if v is not None]
    return [0 if v is None else 1 + sum(1 for x in xs if x > v + 1e-9) for v in vals]


def curve(gv: GV, baselines: Baselines = DEFAULT_BASELINES, rank: dict | None = None, start: int = CURVE_START) -> dict | None:
    """全队评分曲线：每分钟一个点 = 本队平均总分（快照评分）。没有时间线 → None。"""
    if gv.tl is None:
        return None
    frames = gv.tl["info"]["frames"]
    last = int(frames[-1]["timestamp"] // 60000)
    groups = sorted(gv.groups)
    if last < start or len(groups) != 2:
        return None
    full = [pv.f for pv in gv.pvs]
    dead = [pv.dead for pv in gv.pvs]
    ts, series = [], {g: [] for g in groups}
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
            ts.append(m)
            for g in groups:
                vals = [res["totals"][i] for i, pv in enumerate(gv.pvs) if pv.group == g]
                series[g].append(round(sum(vals) / len(vals), 1))
    finally:
        gv.snapshot, gv.cut, gv.mins = False, None, gv.length / 60.0
        for pv, f, d in zip(gv.pvs, full, dead):
            pv.f, pv.dead = f, d
    return {"t": ts, "teams": {str(g): series[g] for g in groups}}


def rate(rep, match=None, timeline=None, rank=None, baselines: Baselines = DEFAULT_BASELINES) -> dict:
    """给全场每个人写 `p.six`（{维: 0–100 整数}，八维）、`p.subs`（{维: [(小维度 id, 原值, 0–1 分)]}）、
    `p.total`（总分 0–100，一位小数）、`p.trank`（总分全场名次）、`p.role`；返回整局元数据（也写进 rep.score8）。"""
    gv = GV(rep, match, timeline)
    res = score(gv, baselines, rank)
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
        p.role = pv.role
        p.gank_lanes = dict(pv.tf.get("gank_lanes") or {})
    for i, r in enumerate(_rank([pv.p.total for pv in gv.pvs])):
        gv.pvs[i].p.trank = r
    meta = {"axes": list(DIMS), "na": na, "rank": rank,
            "src": {"match": bool(_match_index(match)), "timeline": gv.tl is not None},
            "lane_end": None if gv.lane_end is None else round(gv.lane_end), "lane_src": gv.lane_src,
            "fights": len(gv.fights), "role_based": gv.role_based,
            "weights": res["weights"]}
    try:
        meta["curve"] = curve(gv, baselines, rank)
    except Exception:                                  # 曲线失败不影响评分本身
        meta["curve"] = None
    rep.score8 = meta
    return meta


# ---------------------------------------------------------------- 显示
def fmt(mid: str, v) -> str:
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
    if m and m.kind == "diff":
        return f"{'+' if v > 0 else ''}{round(v):,}"
    return f"{v / 1000:.1f}k" if abs(v) >= 10000 else f"{round(v):,}"


def label(mid: str, lang: str) -> str:
    m = BY_ID.get(mid)
    return (m.zh if lang == "zh" else m.en) if m else mid


def dim_name(k: str, lang: str) -> str:
    return NAMES["zh" if lang == "zh" else "en"].get(k, k)


def compact(subs: dict) -> dict:
    """存进 debriefs.json 的紧凑形式：{维: [[id, 原值, 0–100 分], …]}。"""
    return {k: [[mid, v, int(round(n * 100))] for mid, v, n in rows] for k, rows in (subs or {}).items()}
