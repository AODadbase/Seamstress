"""赛后播报称号（2.0.3 WS3）：200 多个，每个有明确的触发条件（只看本局真实数据）和优先级。

分配（`assign(rep)`）：
1. 对每个人、每个称号判断条件；满足的记一个候选，值 = 优先级 + 贴合度（0–1，越能代表这个人这一局越高）。
2. 全场所有候选按值从高到低，依次给还没拿到称号的人发还没被发出去的称号（同一局内不重复）——
   每个人拿到的是"别人没更有资格拿走的"最贴合的那个；稀有表现（五杀、偷大龙……）一定先发。
3. 兜底：每维一组"本局强项"称号（优先级 1，按这个人八维评分里最强的一维贴合），再加 20 个无条件称号（优先级 0），
   斗魂竞技场 16 人也一定每人一个、不重复。

优先级：9 传说（五杀、抢大龙、无伤 10 杀……）> 8 史诗 > 7 精英 > 6 突出 > 5 亮眼 > 4 扎实 > 3 位置 / 局势 > 2 情境 > 1 强项兜底 > 0 通用兜底。
文案：英雄联盟赛事解说的口吻，短、硬、专业；中英两版，说明（dzh / den）就是触发条件，给"详情"按钮和测试用。
数据：PlayerLine 字段 + LCU 结算原始字段（p.s）+ Live Client 事件整理出的 p.tl（没有事件时这些条件不会触发）。
R210：评分类称号改看八维（score8.py）：KDA / 输出 / 承伤 / 发育 / 支援 / 控制 / 地图控制 / 存活。称号 id 和总数（215）不变：
"视野"一组（rate_vision、base_vision_*）改配"地图控制"，rate_survive 改配"存活"维度（不再只限无视野模式），
roamer（游走支援）改配"支援"维度第一；六维全能 / 三项登顶 / 全能选手按八维重算门槛。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

POS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
ICON = {"legend": "🏆", "kill": "⚔️", "dmg": "🔥", "tank": "🛡️", "heal": "💠", "farm": "💰", "cc": "⛓️",
        "vision": "👁️", "obj": "🏰", "life": "🕰️", "team": "🤝", "lane": "🧭", "mode": "🎲", "rating": "📊", "base": "▪️",
        "roast": "🧂"}


@dataclass(frozen=True)
class Title:
    id: str
    prio: int
    cat: str
    zh: str
    en: str
    dzh: str
    den: str
    cond: Callable
    score: Callable

    @property
    def icon(self) -> str:
        return ICON.get(self.cat, "▪️")


# ---------------------------------------------------------------- 本局数据（条件函数用）
class X:
    def __init__(self, rep):
        from . import postgame as P
        self.rep = rep
        self.len = max(1.0, float(rep.length or 0))
        self.mins = self.len / 60
        self.mode = rep.mode or ""
        self.rift = self.mode in ("CLASSIC", "SWIFTPLAY", "")
        self.aram = self.mode in P.ARAM_MODES
        self.arena = self.mode == "CHERRY"
        self.urf = self.mode in ("URF", "ARURF")
        self.events = rep.thread is not None
        self.all = list(rep.players)
        self.groups: dict = {}
        for p in self.all:
            self.groups.setdefault(self.g(p), []).append(p)
        self.ctx = rep.ctx
        self._dead = {id(p): P.dead_time(p, rep) for p in self.all}

    # 分组 / 对位
    def g(self, p):
        return p.sub if (self.arena and p.sub) else p.team

    def team(self, p) -> list:
        return self.groups.get(self.g(p), [p])

    def foes(self, p) -> list:
        return [q for q in self.all if self.g(q) != self.g(p)]

    def opp(self, p):
        """对位（同位置的敌方）；没有位置信息 / 斗魂 → None。"""
        if not p.pos or self.arena:
            return None
        return next((q for q in self.foes(p) if q.pos == p.pos), None)

    # 排名（1 = 最高；并列算同名次）
    def trank(self, p, f) -> int:
        v = f(p)
        return 1 + sum(1 for q in self.team(p) if f(q) > v)

    def grank(self, p, f) -> int:
        v = f(p)
        return 1 + sum(1 for q in self.all if f(q) > v)

    def tlast(self, p, f) -> bool:
        v = f(p)
        return len(self.team(p)) > 1 and all(f(q) >= v for q in self.team(p))

    def share(self, p, f) -> float:
        tot = sum(f(q) for q in self.team(p))
        return f(p) / tot if tot > 0 else 0.0

    def gmax(self, f) -> float:
        return max((f(q) for q in self.all), default=0.0)

    def rel(self, p, f) -> float:
        m = self.gmax(f)
        return max(0.0, min(1.0, f(p) / m)) if m > 0 else 0.0

    def tkills(self, p) -> int:
        return sum(q.kills for q in self.team(p))

    def fkills(self, p) -> int:
        return sum(q.kills for q in self.foes(p))

    def kp(self, p) -> float:
        tk = self.tkills(p)
        return min(1.0, (p.kills + p.assists) / tk) if tk > 0 else 0.0

    def dead(self, p) -> float:
        return self._dead.get(id(p), 0.0)

    def deficit(self, p) -> int:
        return int(((self.ctx.deficit if self.ctx else {}) or {}).get(p.team, 0))

    def lead(self, p) -> int:
        return int(((self.ctx.lead if self.ctx else {}) or {}).get(p.team, 0))


def s(p, *keys) -> float:
    for k in keys:
        v = (p.s or {}).get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return 0.0


def has(p, *keys) -> bool:
    return any(isinstance((p.s or {}).get(k), (int, float)) and not isinstance((p.s or {}).get(k), bool) for k in keys)


def tl(p, k, d=0):
    return (p.tl or {}).get(k, d)


def ranked(p) -> list:
    """有名次的维度的名次（读不到的维度名次是 0，不算）。"""
    return [r for r in (p.ranks or {}).values() if r]


# 常用取值
DMG = lambda p: p.damage                                  # noqa: E731
TAKEN = lambda p: p.taken + p.mitigated                   # noqa: E731
GOLD = lambda p: p.gold                                   # noqa: E731
CS = lambda p: p.cs                                       # noqa: E731
CC = lambda p: p.cc                                       # noqa: E731
VIS = lambda p: p.vision                                  # noqa: E731
KILLS = lambda p: p.kills                                 # noqa: E731
ASSISTS = lambda p: p.assists                             # noqa: E731
DEATHS = lambda p: p.deaths                               # noqa: E731
HEALT = lambda p: max(0.0, p.heal_team - p.shield_team)   # noqa: E731
SHIELD = lambda p: p.shield_team                          # noqa: E731
MAGIC = lambda p: s(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS", "magicDamageDealtToChampions")         # noqa: E731
PHYS = lambda p: s(p, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS", "physicalDamageDealtToChampions")    # noqa: E731
TRUE = lambda p: s(p, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS", "trueDamageDealtToChampions")            # noqa: E731
CRIT = lambda p: s(p, "LARGEST_CRITICAL_STRIKE", "largestCriticalStrike")                        # noqa: E731
LVL = lambda p: s(p, "LEVEL", "CHAMP_LEVEL", "champLevel")                                       # noqa: E731
JG = lambda p: s(p, "NEUTRAL_MINIONS_KILLED", "neutralMinionsKilled")                             # noqa: E731
JG_ENEMY = lambda p: s(p, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE", "neutralMinionsKilledEnemyJungle")  # noqa: E731
WARDS = lambda p: s(p, "WARD_PLACED", "wardsPlaced")                                              # noqa: E731
WKILL = lambda p: s(p, "WARD_KILLED", "wardsKilled")                                              # noqa: E731
PINKS = lambda p: s(p, "VISION_WARDS_BOUGHT_IN_GAME", "visionWardsBoughtInGame")                  # noqa: E731
TOWERS = lambda p: s(p, "TURRETS_KILLED", "turretsKilled", "turretKills")                        # noqa: E731
INHIBS = lambda p: s(p, "BARRACKS_KILLED", "inhibitorKills")                                      # noqa: E731
OBJ = lambda p: s(p, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES", "damageDealtToObjectives") or p.turrets  # noqa: E731
CCT = lambda p: s(p, "TOTAL_TIME_CROWD_CONTROL_DEALT", "totalTimeCCDealt")                       # noqa: E731
SPELLS = lambda p: sum(s(p, f"SPELL{i}_CAST", f"spell{i}Casts") for i in (1, 2, 3, 4))           # noqa: E731
ULTS = lambda p: s(p, "SPELL4_CAST", "spell4Casts")                                               # noqa: E731
SELFHEAL = lambda p: max(0.0, s(p, "TOTAL_HEAL", "totalHeal") - s(p, "TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates"))  # noqa: E731
LONGEST = lambda p: s(p, "LONGEST_TIME_SPENT_LIVING", "longestTimeSpentLiving")                  # noqa: E731


def kda(p) -> float:
    return (p.kills + p.assists) / max(1, p.deaths)


def cl(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


TITLES: list[Title] = []


def T(tid, prio, cat, zh, en, dzh, den, cond, score=None):
    TITLES.append(Title(tid, prio, cat, zh, en, dzh, den, cond, score or (lambda p, x: 0.5)))


# =====================================================================================================
# 9 / 8：传说与史诗
# =====================================================================================================
T("double_penta", 9, "legend", "双五杀", "Double Pentakill", "一局两次五杀", "Two pentakills in one game",
  lambda p, x: p.pentas >= 2, lambda p, x: 1.0)
T("penta_closer", 9, "legend", "五杀定局", "Pentakill Closer", "五杀，且赢下比赛", "Pentakill and the win",
  lambda p, x: p.pentas == 1 and p.win, lambda p, x: 1.0)
T("penta_defiant", 9, "legend", "逆境五杀", "Pentakill in Defeat", "五杀，但输掉比赛", "Pentakill in a lost game",
  lambda p, x: p.pentas == 1 and not p.win, lambda p, x: 1.0)
T("flawless_slaughter", 9, "legend", "无伤屠戮", "Flawless Slaughter", "零死亡且 10 杀以上", "10+ kills without dying",
  lambda p, x: p.deaths == 0 and p.kills >= 10, lambda p, x: cl(p.kills / 20))
T("baron_heist", 9, "obj", "虎口夺龙", "Baron Heist", "抢下敌方的大龙", "Stole a Baron",
  lambda p, x: tl(p, "baron_steals") >= 1, lambda p, x: 1.0)
T("elder_heist", 9, "obj", "远古截杀", "Elder Snipe", "抢下敌方的远古龙", "Stole an Elder Dragon",
  lambda p, x: tl(p, "elder_steals") >= 1, lambda p, x: 1.0)
T("twenty_bodies", 9, "kill", "二十斩", "Twenty Down", "单局 20 杀以上", "20+ kills",
  lambda p, x: p.kills >= 20, lambda p, x: cl(p.kills / 30))
T("legendary_spree", 9, "kill", "超神连杀", "Legendary Spree", "最长连杀 8 次以上", "Killing spree of 8+",
  lambda p, x: p.spree >= 8, lambda p, x: cl(p.spree / 15))
T("hexagon", 8, "rating", "八维全能", "Complete Package", "八维名次平均不超过 2（全场前列）", "Average rank of 2 or better across the eight stats",
  lambda p, x: len(x.all) >= 6 and len(ranked(p)) >= 6 and sum(ranked(p)) <= 2 * len(ranked(p)),
  lambda p, x: cl(1 - sum(ranked(p)) / (4 * len(ranked(p)))))
T("triple_crown", 8, "rating", "三项登顶", "Three-Way Leader", "八维里至少 3 项全场第一", "Top of the game in 3+ of the eight stats",
  lambda p, x: len(x.all) >= 6 and sum(1 for r in ranked(p) if r == 1) >= 3,
  lambda p, x: cl(sum(1 for r in ranked(p) if r == 1) / 8))
T("dragon_heist", 8, "obj", "截龙", "Dragon Snipe", "抢下敌方的元素龙", "Stole a dragon",
  lambda p, x: tl(p, "dragon_steals") >= 1, lambda p, x: 0.9)
T("deathless", 8, "life", "零死亡", "Untouched", "零死亡，击杀 + 助攻 10 次以上", "No deaths with 10+ takedowns",
  lambda p, x: p.deaths == 0 and p.kills + p.assists >= 10 and p.kills < 10, lambda p, x: cl((p.kills + p.assists) / 30))
T("harvester", 8, "kill", "收割机器", "Reaping Machine", "单局 15–19 杀", "15 to 19 kills",
  lambda p, x: 15 <= p.kills < 20, lambda p, x: cl(p.kills / 20))
T("heart_of_team", 8, "team", "团队之魂", "Heart of the Team", "30 次助攻以上", "30+ assists",
  lambda p, x: p.assists >= 30, lambda p, x: cl(p.assists / 45))
T("comeback_core", 8, "team", "翻盘核心", "Comeback Core", "最多落后 8 个人头以上仍赢下，本人参团率 ≥ 55%",
  "Won from 8+ kills down with 55%+ kill participation",
  lambda p, x: p.win and x.deficit(p) >= 8 and x.kp(p) >= 0.55, lambda p, x: cl(x.deficit(p) / 15))
T("fountain_of_life", 8, "heal", "治疗之泉", "Font of Healing", "给队友的治疗 + 护盾 25,000 以上", "25,000+ healing and shielding on allies",
  lambda p, x: p.heal_team >= 25000, lambda p, x: cl(p.heal_team / 40000))
T("serial_triples", 8, "kill", "连环三杀", "Serial Triples", "两次以上三杀（没有四杀 / 五杀）", "Two or more triple kills, no quadra or penta",
  lambda p, x: p.triples >= 2 and p.quadras == 0 and p.pentas == 0, lambda p, x: cl(p.triples / 4))
T("elder_slayer", 8, "obj", "远古龙之焰", "Elder Flame", "亲手击杀远古龙", "Last-hit the Elder Dragon",
  lambda p, x: tl(p, "elders") >= 1 and tl(p, "elder_steals") == 0, lambda p, x: 0.8)

# =====================================================================================================
# 7：精英
# =====================================================================================================
T("quadra_finisher", 7, "kill", "四杀收官", "Quadra Finisher", "四杀，且赢下比赛", "Quadra kill and the win",
  lambda p, x: p.quadras >= 1 and p.pentas == 0 and p.win, lambda p, x: cl(0.7 + 0.15 * p.quadras))
T("quadra_unrewarded", 7, "kill", "败局四杀", "Quadra in Defeat", "四杀，但输掉比赛", "Quadra kill in a lost game",
  lambda p, x: p.quadras >= 1 and p.pentas == 0 and not p.win, lambda p, x: cl(0.7 + 0.15 * p.quadras))
T("team_firepower", 7, "dmg", "全队火力", "Team Firepower", "对英雄伤害占全队 40% 以上", "40%+ of the team's champion damage",
  lambda p, x: len(x.team(p)) >= 3 and x.share(p, DMG) >= 0.40, lambda p, x: cl(x.share(p, DMG) / 0.55))
T("top_dmg_won", 7, "dmg", "全场火力第一", "Damage Leader in Victory", "对英雄伤害全场第一，且赢下比赛", "Most champion damage in the game, and the win",
  lambda p, x: p.win and x.grank(p, DMG) == 1 and p.damage > 0, lambda p, x: x.share(p, DMG))
T("top_dmg_lost", 7, "dmg", "孤军火力", "Lone Firepower", "对英雄伤害全场第一，但输掉比赛", "Most champion damage in the game, but lost",
  lambda p, x: not p.win and x.grank(p, DMG) == 1 and p.damage > 0, lambda p, x: x.share(p, DMG))
T("the_wall", 7, "tank", "不倒之墙", "Unbreakable Wall", "承伤全队第一且死亡不超过 3 次", "Most damage absorbed on the team with 3 deaths or fewer",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, TAKEN) == 1 and p.deaths <= 3, lambda p, x: x.share(p, TAKEN))
T("engage_tank", 7, "tank", "开团前排", "Engage Tank", "承伤和控制都是全队第一", "Top of the team in damage absorbed and crowd control",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, TAKEN) == 1 and x.trank(p, CC) == 1 and p.cc > 0,
  lambda p, x: cl((x.share(p, TAKEN) + x.share(p, CC)) / 1.2))
T("juggernaut", 7, "tank", "重装主宰", "Juggernaut", "承伤全队第一，对英雄伤害全队前二", "Top damage absorbed and top-two damage on the team",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, TAKEN) == 1 and x.trank(p, DMG) <= 2,
  lambda p, x: cl((x.share(p, TAKEN) + x.share(p, DMG)) / 0.9))
T("cc_master", 7, "cc", "控制大师", "Crowd Control Master", "控制时长全场第一且 60 秒以上", "Most crowd control in the game, 60s+",
  lambda p, x: x.grank(p, CC) == 1 and p.cc >= 60, lambda p, x: cl(p.cc / 150))
T("initiator", 7, "cc", "团战发起者", "Teamfight Initiator", "控制时长全队第一（30 秒以上），参团率 75% 以上",
  "Most crowd control on the team (30s+) with 75%+ kill participation",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, CC) == 1 and p.cc >= 30 and x.kp(p) >= 0.75, lambda p, x: x.kp(p))
T("vision_domination", 7, "vision", "视野统治", "Vision Domination", "召唤师峡谷分均视野得分 2.5 以上", "2.5+ vision score per minute on the Rift",
  lambda p, x: x.rift and x.mins >= 15 and p.vision / x.mins >= 2.5, lambda p, x: cl(p.vision / x.mins / 4))
T("kda_master", 7, "kill", "无瑕 KDA", "Spotless KDA", "KDA 10 以上（死过至少一次）", "KDA of 10+ with at least one death",
  lambda p, x: p.deaths >= 1 and kda(p) >= 10, lambda p, x: cl(kda(p) / 20))
T("omnipresent", 7, "team", "全图支援", "Everywhere at Once", "参团率 85% 以上（全队 15 杀以上）", "85%+ kill participation (team has 15+ kills)",
  lambda p, x: x.tkills(p) >= 15 and x.kp(p) >= 0.85, lambda p, x: x.kp(p))
T("duelist", 7, "kill", "单挑王", "Duel King", "3 次以上无助攻击杀", "3+ kills with no assists",
  lambda p, x: x.events and tl(p, "solo_kills") >= 3, lambda p, x: cl(tl(p, "solo_kills") / 6))
T("cs_machine", 7, "farm", "补刀精算", "Last-Hit Precision", "召唤师峡谷分均补刀 9 以上", "9+ CS per minute on the Rift",
  lambda p, x: x.rift and x.mins >= 20 and p.cs / x.mins >= 9, lambda p, x: cl(p.cs / x.mins / 11))
T("all_rounder", 7, "rating", "全能选手", "Do-It-All", "八维每一项都在全场前 4", "Top 4 in the game in all eight stats",
  lambda p, x: len(x.all) >= 8 and len(ranked(p)) >= 6 and max(ranked(p)) <= 4, lambda p, x: cl(1 - sum(ranked(p)) / (5 * len(ranked(p)))))
T("lane_crusher", 7, "lane", "对位碾压", "Lane Bully", "对英雄伤害是对位的 2 倍以上，且击杀更多", "Double the lane opponent's damage, and more kills",
  lambda p, x: (o := x.opp(p)) is not None and p.damage >= 2 * max(1, o.damage) and p.kills > o.kills,
  lambda p, x: cl(p.damage / max(1, x.opp(p).damage) / 4))
T("ace_maker", 7, "team", "团灭制造者", "Ace Maker", "参与打出两次以上团灭", "Part of two or more aces",
  lambda p, x: x.events and tl(p, "aces") >= 2, lambda p, x: cl(tl(p, "aces") / 4))
T("late_hypercarry", 7, "dmg", "后期大核", "Late-Game Hypercarry", "35 分钟以上的长局，对英雄伤害全队第一并赢下", "Top team damage in a 35+ minute win",
  lambda p, x: p.win and x.mins >= 35 and x.trank(p, DMG) == 1, lambda p, x: x.share(p, DMG))

# =====================================================================================================
# 6：突出
# =====================================================================================================
T("main_carry", 6, "dmg", "主C", "Primary Carry", "对英雄伤害全队第一，占比 30%–40%", "Top team damage at 30–40% share",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, DMG) == 1 and 0.30 <= x.share(p, DMG) < 0.40, lambda p, x: x.share(p, DMG) / 0.4)
T("blitz_firepower", 6, "dmg", "速推火力", "Blitz Firepower", "22 分钟内赢下，对英雄伤害全队第一", "Top team damage in a win under 22 minutes",
  lambda p, x: p.win and x.mins < 22 and x.rift and x.trank(p, DMG) == 1, lambda p, x: x.share(p, DMG))
T("hardest_target", 6, "tank", "全场最硬", "Hardest Target", "承伤全场第一，且赢下比赛", "Most damage absorbed in the game, and the win",
  lambda p, x: p.win and x.grank(p, TAKEN) == 1, lambda p, x: x.rel(p, TAKEN))
T("holding_line", 6, "tank", "苦撑防线", "Holding the Line", "承伤全场第一，但输掉比赛", "Most damage absorbed in the game in a loss",
  lambda p, x: not p.win and x.grank(p, TAKEN) == 1, lambda p, x: x.rel(p, TAKEN))
T("frontline_pillar", 6, "tank", "前排砥柱", "Frontline Bedrock", "承伤占全队 35% 以上", "35%+ of the team's damage absorbed",
  lambda p, x: len(x.team(p)) >= 3 and x.share(p, TAKEN) >= 0.35, lambda p, x: cl(x.share(p, TAKEN) / 0.5))
T("mitigation_master", 6, "tank", "减伤大师", "Mitigation Master", "自我减免伤害全场第一", "Most self-mitigated damage in the game",
  lambda p, x: x.grank(p, lambda q: q.mitigated) == 1 and p.mitigated > 0, lambda p, x: x.rel(p, lambda q: q.mitigated))
T("lifeline", 6, "heal", "妙手回春", "Miracle Hands", "给队友治疗全场第一且 8,000 以上", "Most ally healing in the game, 8,000+",
  lambda p, x: x.grank(p, HEALT) == 1 and HEALT(p) >= 8000 and p.heal_team < 25000, lambda p, x: cl(HEALT(p) / 20000))
T("barrier", 6, "heal", "护盾屏障", "Barrier Specialist", "给队友护盾全场第一且 5,000 以上", "Most ally shielding in the game, 5,000+",
  lambda p, x: x.grank(p, SHIELD) == 1 and p.shield_team >= 5000 and p.heal_team < 25000, lambda p, x: cl(p.shield_team / 15000))
T("economy_core", 6, "farm", "经济核心", "Economy Core", "经济占全队 28% 以上", "28%+ of the team's gold",
  lambda p, x: len(x.team(p)) >= 3 and x.share(p, GOLD) >= 0.28, lambda p, x: cl(x.share(p, GOLD) / 0.35))
T("gold_baron", 6, "farm", "经济领跑", "Gold Leader", "经济全场第一，且赢下比赛", "Most gold in the game, and the win",
  lambda p, x: p.win and x.grank(p, GOLD) == 1, lambda p, x: x.rel(p, GOLD))
T("unconverted_lead", 6, "farm", "经济未兑现", "Unspent Advantage", "经济全场第一，但输掉比赛", "Most gold in the game in a loss",
  lambda p, x: not p.win and x.grank(p, GOLD) == 1, lambda p, x: x.rel(p, GOLD))
T("counter_jungler", 6, "farm", "反野专家", "Counter-Jungler", "在敌方野区打了 20 个以上野怪", "20+ monsters taken from the enemy jungle",
  lambda p, x: JG_ENEMY(p) >= 20, lambda p, x: cl(JG_ENEMY(p) / 50))
T("cc_core", 6, "cc", "控制链核心", "CC Chain Core", "控制时长占全队 40% 以上", "40%+ of the team's crowd control",
  lambda p, x: len(x.team(p)) >= 3 and p.cc >= 20 and x.share(p, CC) >= 0.40, lambda p, x: cl(x.share(p, CC) / 0.6))
T("map_awareness", 6, "vision", "全图视野", "Map Awareness", "视野得分全场第一（召唤师峡谷）", "Best vision score in the game (Rift)",
  lambda p, x: x.rift and x.grank(p, VIS) == 1 and p.vision > 0, lambda p, x: x.rel(p, VIS))
T("ward_hunter", 6, "vision", "清眼猎手", "Ward Breaker", "排眼全场第一且 10 个以上", "Most wards cleared in the game, 10+",
  lambda p, x: x.grank(p, WKILL) == 1 and WKILL(p) >= 10, lambda p, x: cl(WKILL(p) / 25))
T("siege_engine", 6, "obj", "推进核心", "Siege Engine", "对建筑 / 目标伤害全场第一（召唤师峡谷）", "Most objective damage in the game (Rift)",
  lambda p, x: x.rift and x.grank(p, OBJ) == 1 and OBJ(p) > 0, lambda p, x: x.rel(p, OBJ))
T("tower_breaker", 6, "obj", "拔塔专家", "Tower Breaker", "亲手推掉 3 座以上防御塔", "Took down 3+ turrets",
  lambda p, x: TOWERS(p) >= 3, lambda p, x: cl(TOWERS(p) / 6))
T("baron_secured", 6, "obj", "大龙到手", "Baron Secured", "亲手击杀大龙", "Last-hit Baron Nashor",
  lambda p, x: tl(p, "barons") >= 1 and tl(p, "baron_steals") == 0, lambda p, x: cl(tl(p, "barons") / 2))
T("dragon_control", 6, "obj", "控龙者", "Dragon Control", "亲手击杀两条以上元素龙", "Last-hit two or more drakes",
  lambda p, x: tl(p, "drakes") >= 2, lambda p, x: cl(tl(p, "drakes") / 4))
T("assist_master", 6, "team", "助攻领袖", "Assist Leader", "助攻 20–29 次", "20 to 29 assists",
  lambda p, x: 20 <= p.assists < 30, lambda p, x: cl(p.assists / 30))
T("split_threat", 6, "obj", "单带牵制", "Split-Push Threat", "参团率 45% 以下，但对建筑伤害全队第一（召唤师峡谷）",
  "Under 45% kill participation with the team's top objective damage (Rift)",
  lambda p, x: x.rift and x.kp(p) < 0.45 and x.trank(p, OBJ) == 1 and OBJ(p) > 0, lambda p, x: x.share(p, OBJ))
T("aggro_support", 6, "dmg", "进攻型辅助", "Aggressive Support", "辅助位，对英雄伤害全队前二", "Support with top-two team damage",
  lambda p, x: p.pos == "UTILITY" and len(x.team(p)) >= 3 and x.trank(p, DMG) <= 2, lambda p, x: x.share(p, DMG) / 0.3)
T("carry_jungler", 6, "dmg", "野区主C", "Carry Jungler", "打野位，对英雄伤害全队第一", "Jungler with the team's top damage",
  lambda p, x: p.pos == "JUNGLE" and x.trank(p, DMG) == 1, lambda p, x: x.share(p, DMG))
T("top_carry", 6, "dmg", "上路大C", "Top Lane Carry", "上单位，对英雄伤害全队第一", "Top laner with the team's top damage",
  lambda p, x: p.pos == "TOP" and x.trank(p, DMG) == 1, lambda p, x: x.share(p, DMG))
T("mid_core", 6, "dmg", "中路大C", "Mid Lane Carry", "中单位，对英雄伤害全队第一", "Mid laner with the team's top damage",
  lambda p, x: p.pos == "MIDDLE" and x.trank(p, DMG) == 1, lambda p, x: x.share(p, DMG))
T("bot_cannon", 6, "dmg", "下路主炮", "Bot Lane Cannon", "下路 ADC 位，对英雄伤害全队第一", "Bot laner with the team's top damage",
  lambda p, x: p.pos == "BOTTOM" and x.trank(p, DMG) == 1, lambda p, x: x.share(p, DMG))
T("one_crit", 6, "dmg", "一击定音", "Decisive Strike", "单次暴击 1,500 以上", "A single critical strike of 1,500+",
  lambda p, x: CRIT(p) >= 1500, lambda p, x: cl(CRIT(p) / 2500))
T("lane_dominance", 6, "lane", "对线压制", "Lane Dominance", "补刀比对位多 40 以上（召唤师峡谷）", "40+ CS ahead of the lane opponent (Rift)",
  lambda p, x: x.rift and (o := x.opp(p)) is not None and p.pos != "UTILITY" and p.cs - o.cs >= 40, lambda p, x: cl((p.cs - x.opp(p).cs) / 100))
T("xp_lead", 6, "lane", "等级压制", "Level Lead", "比对位高 2 级以上", "2+ levels above the lane opponent",
  lambda p, x: (o := x.opp(p)) is not None and has(p, "LEVEL", "CHAMP_LEVEL", "champLevel") and LVL(p) - LVL(o) >= 2,
  lambda p, x: cl((LVL(p) - LVL(x.opp(p))) / 4))
T("stomp_carry", 6, "team", "碾压局核心", "Stomp Leader", "赢下比赛且人头领先 15 以上，参团率全队第一",
  "Won by 15+ kills with the team's top kill participation",
  lambda p, x: p.win and x.tkills(p) - x.fkills(p) >= 15 and x.trank(p, lambda q: x.kp(q)) == 1, lambda p, x: x.kp(p))
T("first_strike_win", 6, "kill", "一血开局", "First Blood, First Win", "拿下一血并赢下比赛", "Drew first blood and won",
  lambda p, x: tl(p, "fb") and p.win, lambda p, x: 0.6)
T("abyss_king", 6, "mode", "深渊之王", "King of the Abyss", "极地大乱斗里对英雄伤害全场第一", "Most champion damage in an ARAM",
  lambda p, x: x.aram and x.grank(p, DMG) == 1, lambda p, x: x.rel(p, DMG))
T("arena_champion", 6, "mode", "斗魂之王", "Arena Victor", "斗魂竞技场取胜，对英雄伤害全场前三", "Won Arena with top-three damage",
  lambda p, x: x.arena and p.win and x.grank(p, DMG) <= 3, lambda p, x: x.rel(p, DMG))
T("early_double", 6, "kill", "前期连杀", "Early Multi-Kill", "开局 5 分钟内完成双杀以上", "Multi-kill in the first 5 minutes",
  lambda p, x: tl(p, "early_multi"), lambda p, x: 0.7)

# =====================================================================================================
# 5：亮眼
# =====================================================================================================
T("triple_breaker", 5, "kill", "三杀破阵", "Triple Breaker", "三杀，且赢下比赛", "Triple kill and the win",
  lambda p, x: p.triples == 1 and p.quadras == 0 and p.pentas == 0 and p.win, lambda p, x: 0.6)
T("triple_counter", 5, "kill", "三杀反扑", "Triple Counterpunch", "三杀，但输掉比赛", "Triple kill in a lost game",
  lambda p, x: p.triples == 1 and p.quadras == 0 and p.pentas == 0 and not p.win, lambda p, x: 0.6)
T("rampage", 5, "kill", "暴走", "Rampage", "最长连杀 5–7 次", "Killing spree of 5 to 7",
  lambda p, x: 5 <= p.spree < 8, lambda p, x: cl(p.spree / 8))
T("efficient_fighter", 5, "kill", "高效作战", "Efficient Fighter", "KDA 6–10（死过至少一次）", "KDA of 6 to 10 with at least one death",
  lambda p, x: p.deaths >= 1 and 6 <= kda(p) < 10, lambda p, x: cl(kda(p) / 10))
T("clean_exit", 5, "life", "安然撤退", "Clean Exit", "15 分钟以上的对局里零死亡", "No deaths in a 15+ minute game",
  lambda p, x: p.deaths == 0 and x.mins >= 15 and p.kills + p.assists < 10, lambda p, x: 0.6)
T("glass_cannon", 5, "dmg", "孤注火力", "All Offense", "对英雄伤害全队第一，承伤全队最少", "Top team damage with the least damage absorbed",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, DMG) == 1 and x.tlast(p, TAKEN), lambda p, x: x.share(p, DMG))
T("arcane_torrent", 5, "dmg", "法术洪流", "Arcane Torrent", "魔法伤害占自己伤害 80% 以上，且对英雄伤害全队前二",
  "80%+ magic damage and top-two team damage",
  lambda p, x: p.damage > 0 and MAGIC(p) / p.damage >= 0.8 and x.trank(p, DMG) <= 2, lambda p, x: cl(MAGIC(p) / p.damage))
T("steel_pressure", 5, "dmg", "物理碾压", "Steel Pressure", "物理伤害占自己伤害 85% 以上，且对英雄伤害全队前二",
  "85%+ physical damage and top-two team damage",
  lambda p, x: p.damage > 0 and PHYS(p) / p.damage >= 0.85 and x.trank(p, DMG) <= 2, lambda p, x: cl(PHYS(p) / p.damage))
T("true_damage", 5, "dmg", "真实伤害", "True Damage", "真实伤害占自己伤害 25% 以上", "25%+ of damage dealt as true damage",
  lambda p, x: p.damage >= 5000 and TRUE(p) / p.damage >= 0.25, lambda p, x: cl(TRUE(p) / p.damage / 0.5))
T("crit_specialist", 5, "dmg", "暴击专家", "Crit Specialist", "单次暴击 1,000–1,499", "A critical strike of 1,000 to 1,499",
  lambda p, x: 1000 <= CRIT(p) < 1500, lambda p, x: cl(CRIT(p) / 1500))
T("gold_efficiency", 5, "dmg", "金币效率", "Gold Efficiency", "每块金币打出的伤害全场第一", "Best damage per gold in the game",
  lambda p, x: p.gold > 0 and x.grank(p, lambda q: q.damage / q.gold if q.gold > 0 else 0) == 1, lambda p, x: 0.7)
T("silent_firepower", 5, "dmg", "隐形火力", "Silent Firepower", "对英雄伤害全队前二，但击杀不超过 2", "Top-two team damage with 2 kills or fewer",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, DMG) <= 2 and p.kills <= 2, lambda p, x: x.share(p, DMG) / 0.35)
T("precision_reaper", 5, "kill", "精准收割", "Precision Reaper", "击杀全队第一，但对英雄伤害全队第三以后", "Most kills on the team with third-or-lower damage",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, KILLS) == 1 and p.kills > 0 and x.trank(p, DMG) >= 3, lambda p, x: x.share(p, KILLS))
T("sustain", 5, "tank", "生生不息", "Unkillable Sustain", "自我治疗全场第一", "Most self-healing in the game",
  lambda p, x: x.grank(p, SELFHEAL) == 1 and SELFHEAL(p) > 0, lambda p, x: x.rel(p, SELFHEAL))
T("human_shield", 5, "tank", "以身为盾", "Human Shield", "承伤全队第一，死亡 8 次以上", "Most damage absorbed on the team with 8+ deaths",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, TAKEN) == 1 and p.deaths >= 8, lambda p, x: x.share(p, TAKEN))
T("steady_farmer", 5, "farm", "稳定发育", "Steady Harvest", "召唤师峡谷分均补刀 7.5–9", "7.5 to 9 CS per minute on the Rift",
  lambda p, x: x.rift and x.mins >= 15 and 7.5 <= p.cs / x.mins and not (x.mins >= 20 and p.cs / x.mins >= 9),
  lambda p, x: cl(p.cs / x.mins / 9))
T("max_level", 5, "farm", "等级封顶", "Level Capped", "升到 18 级", "Reached level 18",
  lambda p, x: LVL(p) >= 18, lambda p, x: 0.6)
T("level_edge", 5, "farm", "等级领先", "Level Advantage", "等级全场最高（17 级以下）", "Highest level in the game (below 18)",
  lambda p, x: has(p, "LEVEL", "CHAMP_LEVEL", "champLevel") and 0 < LVL(p) < 18 and x.grank(p, LVL) == 1, lambda p, x: 0.55)
T("jungle_harvester", 5, "farm", "野区收割", "Jungle Reaper", "打野怪 150 以上", "150+ jungle monsters",
  lambda p, x: JG(p) >= 150, lambda p, x: cl(JG(p) / 250))
T("lean_impact", 5, "team", "以少博多", "Lean and Lethal", "经济全队最少，参团率 60% 以上", "Least gold on the team with 60%+ kill participation",
  lambda p, x: len(x.team(p)) >= 3 and x.tlast(p, GOLD) and x.kp(p) >= 0.6, lambda p, x: x.kp(p))
T("engage_support", 5, "cc", "开团辅助", "Engage Support", "辅助位，控制时长全队第一", "Support with the team's most crowd control",
  lambda p, x: p.pos == "UTILITY" and x.trank(p, CC) == 1 and p.cc > 0, lambda p, x: x.share(p, CC))
T("time_freezer", 5, "cc", "时间冻结", "Time Freezer", "总控制时长（含减速）全场第一", "Most total crowd control dealt in the game",
  lambda p, x: x.grank(p, CCT) == 1 and CCT(p) > 0, lambda p, x: x.rel(p, CCT))
T("ward_architect", 5, "vision", "布眼专家", "Ward Architect", "插眼全场第一且 25 个以上", "Most wards placed in the game, 25+",
  lambda p, x: x.grank(p, WARDS) == 1 and WARDS(p) >= 25, lambda p, x: cl(WARDS(p) / 50))
T("pink_discipline", 5, "vision", "真眼常备", "Control Ward Discipline", "购买 6 个以上控制守卫", "Bought 6+ control wards",
  lambda p, x: PINKS(p) >= 6, lambda p, x: cl(PINKS(p) / 12))
T("long_survivor", 5, "life", "屹立不倒", "Long Survivor", "最长一条命 20 分钟以上", "Stayed alive 20+ minutes in one life",
  lambda p, x: p.deaths >= 1 and LONGEST(p) >= 1200, lambda p, x: cl(LONGEST(p) / 2400))
T("rock_solid", 5, "life", "磐石", "Rock Solid", "20 分钟以上的对局里存活时间占 95% 以上（死过）", "Alive 95%+ of a 20+ minute game (with deaths)",
  lambda p, x: x.mins >= 20 and p.deaths >= 1 and 1 - x.dead(p) / x.len >= 0.95, lambda p, x: 1 - x.dead(p) / x.len)
T("first_blood", 5, "kill", "拔得头筹", "Opening Kill", "拿下一血（输掉比赛）", "Drew first blood (in a loss)",
  lambda p, x: tl(p, "fb") and not p.win, lambda p, x: 0.5)
T("first_brick", 5, "obj", "首塔", "First Tower Down", "推掉本局第一座防御塔", "Took the game's first turret",
  lambda p, x: tl(p, "first_tower"), lambda p, x: 0.55)
T("inhib_breaker", 5, "obj", "水晶终结", "Inhibitor Breaker", "亲手推掉两座以上水晶", "Destroyed 2+ inhibitors",
  lambda p, x: INHIBS(p) >= 2, lambda p, x: cl(INHIBS(p) / 3))
T("tempo_player", 5, "team", "节奏担当", "Tempo Setter", "参团率 70% 以上（未达“无处不在”）", "70%+ kill participation (short of Everywhere at Once)",
  lambda p, x: x.tkills(p) >= 10 and x.kp(p) >= 0.70 and not (x.tkills(p) >= 15 and x.kp(p) >= 0.85), lambda p, x: x.kp(p))
T("solo_top", 5, "lane", "上路单杀", "Top Lane Solo Kill", "上单位，拿到无助攻击杀", "Top laner with a kill and no assists",
  lambda p, x: x.events and p.pos == "TOP" and 1 <= tl(p, "solo_kills") < 3, lambda p, x: 0.55)
T("solo_mid", 5, "lane", "中路单杀", "Mid Lane Solo Kill", "中单位，拿到无助攻击杀", "Mid laner with a kill and no assists",
  lambda p, x: x.events and p.pos == "MIDDLE" and 1 <= tl(p, "solo_kills") < 3, lambda p, x: 0.55)
T("lane_won_game_lost", 5, "lane", "赢线输局", "Won Lane, Lost Game", "补刀和伤害都超过对位，但输掉比赛", "Out-farmed and out-damaged the lane opponent in a loss",
  lambda p, x: not p.win and (o := x.opp(p)) is not None and p.pos != "UTILITY" and p.cs > o.cs + 15 and p.damage > o.damage,
  lambda p, x: 0.5)
T("ability_engine", 5, "mode", "技能倾泻", "Spell Barrage", "无限火力里技能释放全场第一", "Most abilities cast in an URF game",
  lambda p, x: x.urf and x.grank(p, SPELLS) == 1, lambda p, x: x.rel(p, SPELLS))
T("arena_survivor", 5, "mode", "斗魂幸存者", "Arena Survivor", "斗魂竞技场里死亡全场最少", "Fewest deaths in an Arena game",
  lambda p, x: x.arena and all(p.deaths <= q.deaths for q in x.all), lambda p, x: 0.55)
T("abyss_wall", 5, "mode", "深渊壁垒", "Abyss Bulwark", "极地大乱斗里承伤全场第一", "Most damage absorbed in an ARAM",
  lambda p, x: x.aram and x.grank(p, TAKEN) == 1, lambda p, x: x.rel(p, TAKEN))
T("swift_win", 5, "team", "闪电胜局", "Swift Victory", "20 分钟内赢下（召唤师峡谷），参团率全队第一", "Won in under 20 minutes on the Rift with the team's top kill participation",
  lambda p, x: x.rift and p.win and x.mins < 20 and x.trank(p, lambda q: x.kp(q)) == 1, lambda p, x: x.kp(p))
T("marathon_win", 5, "team", "持久战胜者", "Marathon Winner", "45 分钟以上的长局赢下，承伤或伤害全队第一", "Won a 45+ minute game with the team's top damage or tankiness",
  lambda p, x: p.win and x.mins >= 45 and (x.trank(p, DMG) == 1 or x.trank(p, TAKEN) == 1), lambda p, x: 0.6)

# 位置 / 模式专属的亮点
T("jungle_objectives", 7, "obj", "资源掌控", "Objective Lock", "打野位，亲手拿下大龙 / 小龙 / 先锋合计 3 个以上", "Jungler who last-hit 3+ epic monsters",
  lambda p, x: p.pos == "JUNGLE" and tl(p, "drakes") + tl(p, "barons") + tl(p, "heralds") + tl(p, "elders") >= 3,
  lambda p, x: cl((tl(p, "drakes") + tl(p, "barons") + tl(p, "heralds")) / 6))
T("double_guard", 6, "heal", "双重守护", "Double Guard", "给队友治疗和护盾都在 5,000 以上", "5,000+ ally healing and 5,000+ ally shielding",
  lambda p, x: HEALT(p) >= 5000 and p.shield_team >= 5000 and p.heal_team < 25000, lambda p, x: cl(p.heal_team / 25000))
T("killer_support", 6, "kill", "杀手辅助", "Killer Support", "辅助位，8 杀以上", "Support with 8+ kills",
  lambda p, x: p.pos == "UTILITY" and p.kills >= 8, lambda p, x: cl(p.kills / 15))
T("safe_carry", 6, "dmg", "安全输出位", "Safe Carry", "下路 ADC 位，伤害全队前二且死亡不超过 2", "Bot laner with top-two team damage and 2 deaths or fewer",
  lambda p, x: p.pos == "BOTTOM" and x.trank(p, DMG) <= 2 and p.deaths <= 2, lambda p, x: x.share(p, DMG) / 0.35)
T("frontline_support", 5, "tank", "前排辅助", "Frontline Support", "辅助位，承伤全队第一", "Support with the team's most damage absorbed",
  lambda p, x: p.pos == "UTILITY" and x.trank(p, TAKEN) == 1, lambda p, x: x.share(p, TAKEN))
T("jungle_vision", 5, "vision", "野区视野", "Jungle Vision", "打野位，视野得分全队第一（召唤师峡谷）", "Jungler with the team's best vision score (Rift)",
  lambda p, x: x.rift and p.pos == "JUNGLE" and x.trank(p, VIS) == 1 and p.vision > 0, lambda p, x: x.share(p, VIS))
T("roaming_mid", 5, "team", "中路游走", "Roaming Mid", "中单位，参团率 70% 以上", "Mid laner with 70%+ kill participation",
  lambda p, x: p.pos == "MIDDLE" and x.tkills(p) >= 10 and x.kp(p) >= 0.7, lambda p, x: x.kp(p))
T("solo_jungle", 5, "lane", "野区单杀", "Jungle Solo Kill", "打野位，拿到无助攻击杀", "Jungler with a kill and no assists",
  lambda p, x: x.events and p.pos == "JUNGLE" and 1 <= tl(p, "solo_kills") < 3, lambda p, x: 0.55)
T("solo_bot", 5, "lane", "下路单杀", "Bot Lane Solo Kill", "下路 ADC 位，拿到无助攻击杀", "Bot laner with a kill and no assists",
  lambda p, x: x.events and p.pos == "BOTTOM" and 1 <= tl(p, "solo_kills") < 3, lambda p, x: 0.55)
T("lone_wolf", 5, "kill", "独行者", "Solo Act", "8 杀以上，助攻不超过 2", "8+ kills with 2 assists or fewer",
  lambda p, x: p.kills >= 8 and p.assists <= 2, lambda p, x: cl(p.kills / 15))
T("war_of_attrition", 5, "tank", "鏖战前排", "Attrition Tank", "40 分钟以上的长局，承伤全队第一", "Most damage absorbed on the team in a 40+ minute game",
  lambda p, x: x.mins >= 40 and x.trank(p, TAKEN) == 1, lambda p, x: x.share(p, TAKEN))
T("abyss_medic", 5, "mode", "深渊医者", "Abyss Medic", "极地大乱斗里给队友治疗 + 护盾全场第一", "Most ally healing and shielding in an ARAM",
  lambda p, x: x.aram and x.grank(p, lambda q: q.heal_team) == 1 and p.heal_team > 0, lambda p, x: x.rel(p, lambda q: q.heal_team))
T("in_sync", 5, "mode", "默契搭档", "Duo in Sync", "斗魂竞技场取胜，参团率 60% 以上", "Won Arena with 60%+ kill participation",
  lambda p, x: x.arena and p.win and x.kp(p) >= 0.6, lambda p, x: x.kp(p))
T("abyss_rampage", 5, "mode", "深渊连斩", "Abyss Rampage", "极地大乱斗里击杀全场第一（至少 10 杀）", "Most kills in an ARAM (10+)",
  lambda p, x: x.aram and x.grank(p, KILLS) == 1 and p.kills >= 10, lambda p, x: x.rel(p, KILLS))
T("urf_frenzy", 5, "mode", "无限狂欢", "URF Frenzy", "无限火力里对英雄伤害全场第一", "Most champion damage in an URF game",
  lambda p, x: x.urf and x.grank(p, DMG) == 1, lambda p, x: x.rel(p, DMG))

# =====================================================================================================
# 4：扎实（八维评分单项第一 + 常见亮点）
# =====================================================================================================
_AXZ = {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "cc": "控制", "vision": "地图控制", "support": "支援", "survive": "存活"}
_AXE = {"kda": "KDA", "dmg": "damage", "tank": "tank", "farm": "economy", "cc": "control", "vision": "map control", "support": "support",
        "survive": "survival"}
# 称号 id 的轴名 → 八维（score8.DIMS）里的维度；"vision" 一组（2.0.3 的视野）改配"地图控制"
_DIM = {"kda": "kda", "dmg": "dmg", "tank": "tank", "farm": "farm", "cc": "cc", "vision": "map", "support": "support", "survive": "survive"}
_AX = {"kda": ("战斗评分第一", "Top Combat Rating"), "dmg": ("输出评分第一", "Top Damage Rating"),
       "tank": ("承伤评分第一", "Top Durability Rating"), "farm": ("发育评分第一", "Top Economy Rating"),
       "cc": ("控制评分第一", "Top Control Rating"), "vision": ("地图控制评分第一", "Top Map Control Rating"),
       "survive": ("存活评分第一", "Top Survival Rating")}
for _k, (_zh, _en) in _AX.items():
    T(f"rate_{_k}", 4, "rating", _zh, _en, f"八维「{_AXZ[_k]}」评分全场第一", f"Best {_AXE[_k]} rating in the game",
      (lambda d: lambda p, x: (p.ranks or {}).get(d) == 1 and (p.six or {}).get(d, 0) > 0)(_DIM[_k]),
      (lambda d: lambda p, x: cl((p.six or {}).get(d, 0) / 100))(_DIM[_k]))
T("rotation_master", 4, "mode", "技能循环", "Rotation Master", "技能释放全场第一且 400 次以上", "Most abilities cast in the game, 400+",
  lambda p, x: not x.urf and x.grank(p, SPELLS) == 1 and SPELLS(p) >= 400, lambda p, x: x.rel(p, SPELLS))
T("ult_frequency", 4, "mode", "大招频出", "Ultimate Uptime", "大招释放 15 次以上", "Cast the ultimate 15+ times",
  lambda p, x: ULTS(p) >= 15, lambda p, x: cl(ULTS(p) / 30))
T("herald_taker", 4, "obj", "先锋到手", "Herald Secured", "亲手击杀峡谷先锋", "Last-hit the Rift Herald",
  lambda p, x: tl(p, "heralds") >= 1, lambda p, x: 0.5)
T("drake_taker", 4, "obj", "元素龙到手", "Drake Secured", "亲手击杀一条元素龙", "Last-hit a drake",
  lambda p, x: tl(p, "drakes") == 1, lambda p, x: 0.45)
T("ace_part", 4, "team", "团灭参与", "Ace Contributor", "参与打出一次团灭", "Part of an ace",
  lambda p, x: x.events and tl(p, "aces") == 1, lambda p, x: 0.45)
T("solid_kda", 4, "kill", "稳健交换", "Solid Trades", "KDA 4–6", "KDA of 4 to 6",
  lambda p, x: p.deaths >= 1 and 4 <= kda(p) < 6, lambda p, x: cl(kda(p) / 6))
T("kp_solid", 4, "team", "团队协同", "Team Glue", "参团率 60%–70%", "60 to 70% kill participation",
  lambda p, x: x.tkills(p) >= 8 and 0.60 <= x.kp(p) < 0.70, lambda p, x: x.kp(p))
T("second_gun", 4, "dmg", "第二火力点", "Second Gun", "对英雄伤害全队第二，占比 25% 以上", "Second on the team in damage with a 25%+ share",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, DMG) == 2 and x.share(p, DMG) >= 0.25, lambda p, x: x.share(p, DMG) / 0.3)
T("second_line", 4, "tank", "副坦", "Secondary Frontline", "承伤全队第二，占比 25% 以上", "Second on the team in damage absorbed with a 25%+ share",
  lambda p, x: len(x.team(p)) >= 3 and x.trank(p, TAKEN) == 2 and x.share(p, TAKEN) >= 0.25, lambda p, x: x.share(p, TAKEN) / 0.3)
T("lane_even", 4, "lane", "均势对线", "Even Lane", "补刀与对位相差不到 10，伤害相差不到 15%", "Within 10 CS and 15% damage of the lane opponent",
  lambda p, x: (o := x.opp(p)) is not None and p.pos != "UTILITY" and abs(p.cs - o.cs) < 10 and abs(p.damage - o.damage) <= 0.15 * max(p.damage, o.damage, 1),
  lambda p, x: 0.45)
T("heal_support", 4, "heal", "后排守护", "Backline Guardian", "给队友治疗 + 护盾全队第一且 3,000 以上", "Most ally healing and shielding on the team, 3,000+",
  lambda p, x: x.trank(p, lambda q: q.heal_team) == 1 and p.heal_team >= 3000, lambda p, x: cl(p.heal_team / 12000))
T("vision_support", 4, "vision", "视野支援", "Vision Support", "视野得分全队第一（召唤师峡谷）", "Best vision score on the team (Rift)",
  lambda p, x: x.rift and x.trank(p, VIS) == 1 and p.vision > 0, lambda p, x: x.share(p, VIS))
T("objective_focus", 4, "obj", "目标意识", "Objective Focus", "对建筑 / 目标伤害全队第一", "Most objective damage on the team",
  lambda p, x: x.trank(p, OBJ) == 1 and OBJ(p) > 0, lambda p, x: x.share(p, OBJ))
T("kill_leader", 4, "kill", "击杀领跑", "Kill Leader", "击杀全队第一（至少 5 杀）", "Most kills on the team (5+)",
  lambda p, x: x.trank(p, KILLS) == 1 and p.kills >= 5, lambda p, x: x.share(p, KILLS))
T("farm_leader", 4, "farm", "发育领跑", "Farm Leader", "补刀全队第一", "Most CS on the team",
  lambda p, x: x.trank(p, CS) == 1 and p.cs > 0, lambda p, x: x.share(p, CS))
T("cc_leader", 4, "cc", "控制担当", "Control Anchor", "控制时长全队第一（至少 20 秒）", "Most crowd control on the team (20s+)",
  lambda p, x: x.trank(p, CC) == 1 and p.cc >= 20, lambda p, x: x.share(p, CC))
T("comeback_part", 4, "team", "逆风坚持", "Held Through the Deficit", "最多落后 5 个人头以上仍赢下", "Won after trailing by 5+ kills",
  lambda p, x: p.win and x.deficit(p) >= 5, lambda p, x: cl(x.deficit(p) / 10))
T("lead_lost", 4, "team", "优势未守住", "Lead Slipped Away", "一度领先 5 个人头以上却输掉", "Lost after leading by 5+ kills",
  lambda p, x: not p.win and x.lead(p) >= 5, lambda p, x: cl(x.lead(p) / 10))

# =====================================================================================================
# 3：位置 × 胜负（有位置信息时，每个人至少满足一个）+ 局势
# =====================================================================================================
_POS = {
    "TOP": (("上路掌控者", "Top Lane Control"), ("上路坚守", "Top Lane Holdout")),
    "JUNGLE": (("节奏发动机", "Tempo Engine"), ("野区周旋", "Jungle Grinder")),
    "MIDDLE": (("中路枢纽", "Mid Lane Hub"), ("中路坚持", "Mid Lane Resolve")),
    "BOTTOM": (("下路火炮", "Bot Lane Battery"), ("下路苦战", "Bot Lane Struggle")),
    "UTILITY": (("守护者", "Guardian"), ("辅助坚守", "Steadfast Support")),
}
for _p, ((_wz, _we), (_lz, _le)) in _POS.items():
    _pz = {"TOP": "上单", "JUNGLE": "打野", "MIDDLE": "中单", "BOTTOM": "下路 ADC", "UTILITY": "辅助"}[_p]
    T(f"pos_{_p.lower()}_w", 3, "lane", _wz, _we, f"{_pz}位赢下比赛", f"Won as {_p.lower()}",
      (lambda q: lambda p, x: p.pos == q and p.win)(_p), lambda p, x: cl(x.kp(p)))
    T(f"pos_{_p.lower()}_l", 3, "lane", _lz, _le, f"{_pz}位输掉比赛", f"Lost as {_p.lower()}",
      (lambda q: lambda p, x: p.pos == q and not p.win)(_p), lambda p, x: cl(x.kp(p)))
T("lone_operator", 3, "team", "独立作战", "Lone Operator", "参团率 30% 以下（全队 15 杀以上，召唤师峡谷）", "Under 30% kill participation (team has 15+ kills, Rift)",
  lambda p, x: x.rift and x.tkills(p) >= 15 and x.kp(p) < 0.30, lambda p, x: 1 - x.kp(p))
T("roamer", 4, "rating", "游走支援", "Roamer", "八维「支援」评分全场第一（参团、治疗护盾、Gank / 支援归因）",
  "Best support rating in the game (kill participation, heals and shields, ganks and roams)",
  lambda p, x: (p.ranks or {}).get("support") == 1 and (p.six or {}).get("support", 0) > 0,
  lambda p, x: cl((p.six or {}).get("support", 0) / 100))
T("cold_game_anchor", 3, "life", "冷局定心", "Cold Game Anchor", "全场击杀 20 以下的对局里死亡全队最少", "Fewest team deaths in a game with under 20 total kills",
  lambda p, x: sum(q.kills for q in x.all) < 20 and all(p.deaths <= q.deaths for q in x.team(p)), lambda p, x: 0.4)
T("bloodbath_survivor", 3, "life", "血战幸存", "Bloodbath Survivor", "全场击杀 70 以上的对局里死亡全队最少", "Fewest team deaths in a game with 70+ total kills",
  lambda p, x: sum(q.kills for q in x.all) >= 70 and all(p.deaths <= q.deaths for q in x.team(p)), lambda p, x: 0.5)
T("defeat_top_kda", 3, "kill", "败局亮点", "Bright Spot in Defeat", "输掉比赛，但 KDA 全队最高", "Best KDA on a losing team",
  lambda p, x: not p.win and len(x.team(p)) >= 3 and x.trank(p, kda) == 1, lambda p, x: cl(kda(p) / 6))
T("victory_anchor", 3, "team", "胜局基石", "Victory Anchor", "赢下比赛，死亡全队最少", "Fewest deaths on a winning team",
  lambda p, x: p.win and len(x.team(p)) >= 3 and all(p.deaths <= q.deaths for q in x.team(p)), lambda p, x: 0.4)
T("fighting_blind", 2, "vision", "盲区作战", "In the Dark", "20 分钟以上的峡谷对局里分均视野得分低于 0.4", "Under 0.4 vision score per minute in a 20+ minute Rift game",
  lambda p, x: x.rift and x.mins >= 20 and p.vision / x.mins < 0.4, lambda p, x: 0.3)
T("high_risk", 2, "life", "刀尖起舞", "Living Dangerously", "死亡全场最多（至少 10 次）", "Most deaths in the game (10+)",
  lambda p, x: p.deaths >= 10 and x.grank(p, DEATHS) == 1, lambda p, x: cl(p.deaths / 15))
T("all_in", 2, "life", "逢战必上", "Always All-In", "死亡 8 次以上，参团率 60% 以上", "8+ deaths with 60%+ kill participation",
  lambda p, x: p.deaths >= 8 and x.kp(p) >= 0.6, lambda p, x: x.kp(p))
T("first_to_fall", 2, "life", "首当其冲", "Point Man", "本局第一个阵亡", "First death of the game",
  lambda p, x: tl(p, "fb_victim"), lambda p, x: 0.3)
T("turret_pressure", 2, "life", "深入敌塔", "Deep Dive", "被防御塔击杀两次以上", "Killed by turrets twice or more",
  lambda p, x: tl(p, "by_turret") >= 2, lambda p, x: 0.3)
T("quiet_game", 2, "team", "低调出场", "Low Profile", "击杀 + 助攻全队最少", "Fewest takedowns on the team",
  lambda p, x: len(x.team(p)) >= 3 and all(p.kills + p.assists <= q.kills + q.assists for q in x.team(p)), lambda p, x: 0.2)

# =====================================================================================================
# 1：强项兜底（6 组 × 胜负 × 评分高低；"视野"一组配地图控制）——按这个人自己最强的一维贴合
# =====================================================================================================
_BASE = {
    "kda":    (("战斗高效", "Combat Efficient"), ("交战稳定", "Steady Skirmisher"), ("逆境战斗", "Fought Uphill"), ("顶住交火", "Stayed in the Fight")),
    "dmg":    (("火力输出", "Firepower"), ("持续输出", "Sustained Damage"), ("败局火力", "Damage in Defeat"), ("持续施压", "Kept the Pressure On")),
    "tank":   (("坚实前排", "Solid Frontline"), ("吸收伤害", "Soaked It Up"), ("顶住压力", "Absorbed the Pressure"), ("前排消耗", "Frontline Attrition")),
    "farm":   (("资源转化", "Resource Converter"), ("稳定经济", "Stable Economy"), ("经济支撑", "Economic Backbone"), ("发育受限", "Starved of Resources")),
    "cc":     (("控场能手", "Zone Controller"), ("控制补位", "Utility Fill"), ("控制支撑", "Control Under Fire"), ("控制牵制", "Disruptor")),
    "vision": (("视野掌控", "Vision Control"), ("视野布控", "Ward Coverage"), ("视野坚守", "Vision Holdout"), ("视野布防", "Ward Line")),
}
for _k, variants in _BASE.items():
    for _i, (_zh, _en) in enumerate(variants):
        win, hi = _i in (0, 1), _i in (0, 2)
        T(f"base_{_k}_{_i}", 1, "base", _zh, _en,
          f"{'赢下' if win else '输掉'}比赛，「{_AXZ[_k]}」评分{'不低于' if hi else '低于'} 10.8（自己最强的一维优先）",
          f"{'Won' if win else 'Lost'} with a {_AXE[_k]} rating {'of 10.8+' if hi else 'under 10.8'} (strongest stat first)",
          (lambda d, w, h: lambda p, x: p.win == w and ((p.six or {}).get(d, 0) >= 60) == h)(_DIM[_k], win, hi),
          (lambda d: lambda p, x: cl((p.six or {}).get(d, 0) / 100) * (1 + 0.3 * (0 < (p.ranks or {}).get(d, 10) <= 3)))(_DIM[_k]))

# =====================================================================================================
# 0：通用兜底（无条件；20 个 ≥ 斗魂 16 人，保证每人都有、不重复）
# =====================================================================================================
for _i, (_zh, _en) in enumerate((
        ("峡谷行者", "Rift Walker"), ("战线一员", "On the Line"), ("团队拼图", "Key Piece"), ("全程在线", "Ever-Present"),
        ("稳步推进", "Steady Advance"), ("沉着应战", "Composed"), ("战术执行", "Executing the Plan"), ("协同作战", "In Formation"),
        ("坚持到底", "Played It Out"), ("全程参战", "In the Fray"), ("默默付出", "Quiet Work"), ("临场应变", "Adaptive"),
        ("全局视角", "Big Picture"), ("伺机而动", "Waiting for the Opening"), ("阵地守望", "Holding Position"), ("队伍底盘", "Team Foundation"),
        ("局势观察", "Reading the Game"), ("节奏跟随", "On Tempo"), ("稳扎稳打", "Measured Approach"), ("各司其职", "Role Player"))):
    T(f"any_{_i:02d}", 0, "base", _zh, _en, "通用兜底：其他称号都已发出", "Fallback when every fitting title is taken",
      lambda p, x: True, (lambda i: lambda p, x: 0.5 - i / 100)(_i))

BY_ID: dict[str, Title] = {t.id: t for t in TITLES}
if len(BY_ID) != len(TITLES):
    raise RuntimeError("duplicate broadcast title id")
FALLBACK = tuple(t.id for t in TITLES if t.prio == 0)


# ---------------------------------------------------------------- 模式适用范围（R210 rework）
# 称号只发给适用的模式：视野 / 资源 / 对线 / 分路类只在召唤师峡谷（score8 的 sr 档案）；斗魂没有经济和补刀；
# 评分类（rate_* / base_* / 八维全能…）对应的维度本局不计分（n/a）时不发。
SR_CATS = ("vision", "obj", "lane")
SR_IDS = frozenset({"cs_machine", "steady_farmer", "counter_jungler", "jungle_harvester", "farm_leader", "carry_jungler",
                    "engage_support", "roaming_mid", "turret_pressure", "lone_operator", "swift_win", "roamer", "any_00"})
ARENA_OFF = frozenset({"comeback_core", "comeback_part", "lead_lost", "stomp_carry", "ace_maker", "ace_part", "marathon_win",
                       "cold_game_anchor", "bloodbath_survivor", "economy_core", "lean_impact", "omnipresent"})
ALL_DIMS = frozenset({"hexagon", "triple_crown", "all_rounder"})


def title_dim(tid: str) -> str:
    """评分类称号对应的维度（rate_kda → kda，base_vision_2 → map）；不是评分类 → ""。"""
    parts = tid.split("_")
    if parts[0] in ("rate", "base") and len(parts) >= 2:
        return _DIM.get(parts[1], "")
    return "support" if tid == "roamer" else ""


def profile_of(rep) -> str:
    m = getattr(rep, "score8", None) or {}
    if m.get("profile"):
        return m["profile"]
    from . import score8
    return score8.profile_of(rep.mode or "", getattr(rep, "queue_id", 0))


def allowed(t: Title, profile: str, na=()) -> bool:
    if profile != "sr" and (t.cat in SR_CATS or t.id in SR_IDS):
        return False
    if profile == "arena" and (t.cat == "farm" or t.id in ARENA_OFF):
        return False
    d = title_dim(t.id)
    if d and d in na:
        return False
    if t.id in ALL_DIMS and na:
        return False                                   # "八维全能"一类：有维度不计分的模式不发
    return True


def valid_ids(profile: str, na=()) -> list:
    return [t.id for t in TITLES if allowed(t, profile, na)]


# ---------------------------------------------------------------- 分配
def candidates(rep, x: X | None = None) -> list:
    """[(值, 称号 id, 玩家下标)]，值 = 优先级 + 贴合度。条件 / 贴合度函数出错按不满足处理（读不到的数据不误触发）。
    本模式不适用的称号（`allowed`）不参与。"""
    x = x or X(rep)
    out = []
    prof = profile_of(rep)
    na = set((getattr(rep, "score8", None) or {}).get("na") or ())
    titles = [t for t in TITLES if allowed(t, prof, na)]
    for i, p in enumerate(x.all):
        for t in titles:
            try:
                if not t.cond(p, x):
                    continue
                sc = cl(t.score(p, x))
            except (TypeError, ValueError, ZeroDivisionError, AttributeError, KeyError):
                continue
            out.append((t.prio + sc, t.id, i))
    return out


def assign(rep) -> dict:
    """给全场每个人写 `p.btitle`（同一局内不重复）。返回 {玩家下标: 称号 id}。需要先算好八维（postgame.rank_six）。"""
    x = X(rep)
    cand = candidates(rep, x)
    cand.sort(key=lambda c: (-c[0], c[1], c[2]))           # 值相同按 id / 下标定序：结果确定可复现
    used, got = set(), {}
    for _v, tid, i in cand:
        if i in got or tid in used:
            continue
        got[i] = tid
        used.add(tid)
        if len(got) == len(x.all):
            break
    for i, p in enumerate(x.all):                           # 理论上到不了（20 个无条件称号）；超过 20 人时兜底
        if i not in got:
            tid = next((f for f in FALLBACK if f not in used), FALLBACK[i % len(FALLBACK)])
            got[i] = tid
            used.add(tid)
        p.btitle = got[i]
    return got


_ROAST: dict | None = None


def roast_titles() -> dict:
    """毒舌称号（round 4；文案在 roast_titles.json，由 roast.py 按后段玩家的数据发）：{id: Title}。只是本局的播报称号——
    不在 `TITLES` 里，不参与普通称号的分配、适用范围表和任何计数。"""
    global _ROAST
    if _ROAST is None:
        from . import roast
        out = {}
        for ln in roast.load_titles():
            dzh, den = roast.HOW.get(ln["trigger"], ("", ""))
            out[ln["id"]] = Title(ln["id"], -1, "roast", ln["zh"], ln["en"], dzh, den, lambda p, x: False, lambda p, x: 0.0)
        _ROAST = out
    return _ROAST


def lookup(tid: str) -> Title | None:
    """称号 id → Title（普通播报称号或毒舌称号）；不认识 → None。"""
    tid = str(tid or "")
    return BY_ID.get(tid) or (roast_titles().get(tid) if tid.startswith("rt-") else None)


def is_roast(tid: str) -> bool:
    return str(tid or "").startswith("rt-") and lookup(tid) is not None


def text(tid: str, lang: str) -> str:
    t = lookup(tid)
    return (t.zh if lang == "zh" else t.en) if t else ""


def how(tid: str, lang: str) -> str:
    t = lookup(tid)
    return (t.dzh if lang == "zh" else t.den) if t else ""


def icon(tid: str) -> str:
    t = lookup(tid)
    return t.icon if t else ICON["base"]
