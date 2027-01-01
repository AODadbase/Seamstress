"""赛后战报：读客户端结算数据（eog-stats-block）+ 对局中记下的事件，
给每个人分配称号 / 隐藏称号，判断组队称号和累计成就，写进名人堂，并发到 Discord。

数据全部来自英雄联盟客户端的结算界面（LCU）和官方对局接口（Live Client Data，127.0.0.1:2999），
只读，不读内存、不碰游戏进程。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field

import requests

from . import augments as AUG
from . import titles as T

log = logging.getLogger(__name__)

WEBHOOK_RE = re.compile(r"^https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+/?$")
ARAM_MODES = ("ARAM", "KIWI")
WARM_RANK_WAIT = 3.0               # R211 fix：提前取 OP.GG 数据时最多等段位这么久（段位决定英雄分析的段位档）

MODE_NAMES = {
    "zh": {"CLASSIC": "召唤师峡谷", "ARAM": "极地大乱斗", "KIWI": "海克斯大乱斗", "CHERRY": "斗魂竞技场",
           "URF": "无限火力", "ARURF": "无限乱斗", "ONEFORALL": "克隆大作战", "NEXUSBLITZ": "极限闪击",
           "PRACTICETOOL": "训练模式", "TUTORIAL": "教程", "SWIFTPLAY": "快速匹配", "STRAWBERRY": "无尽狂潮"},
    "en": {"CLASSIC": "Summoner's Rift", "ARAM": "ARAM", "KIWI": "ARAM: Mayhem", "CHERRY": "Arena",
           "URF": "URF", "ARURF": "ARURF", "ONEFORALL": "One for All", "NEXUSBLITZ": "Nexus Blitz",
           "PRACTICETOOL": "Practice Tool", "TUTORIAL": "Tutorial", "SWIFTPLAY": "Swiftplay", "STRAWBERRY": "Swarm"},
}

TEXT = {
    "zh": {"victory": "胜利", "defeat": "失败", "dmg": "伤害", "taken": "承伤", "heal": "治疗",
           "hidden": "隐藏称号", "new": "🆕 针织成就首次解锁", "party": "组排称号", "ach": "成就解锁",
           "enemy": "敌方", "footer": "Seamstress 赛后战报", "you": "（我）",
           "sample": "（测试消息，使用示例数据）", "colon": "：", "sep": "、"},
    "en": {"victory": "Victory", "defeat": "Defeat", "dmg": "dmg", "taken": "taken", "heal": "heal",
           "hidden": "Hidden title", "new": "🆕 first time in Stitchwork", "party": "Party titles",
           "ach": "Achievements unlocked", "enemy": "Enemy team", "footer": "Seamstress post-game report",
           "you": " (me)", "sample": "(Test message with sample data)", "colon": ": ", "sep": ", "},
}


def _lang(lang: str) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


# ---------- 位置（E.3 v2）：字段名未知时的容错，riot.py 复用 ----------
class positions:
    """所有位置读取都走 `positions.pick(obj, source)`；拿不到就是 ""，不报错。"""

    VALID = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
    KEYS = {
        "eog": ("detectedTeamPosition", "selectedPosition", "teamPosition", "individualPosition", "position",
                "lane", "role", "assignedPosition"),
        "champ_select": ("assignedPosition", "position", "selectedPosition"),
        "liveclient": ("position",),
    }
    ALIASES = {
        "TOP": "TOP", "TOPLANE": "TOP",
        "JUNGLE": "JUNGLE", "JUNGLER": "JUNGLE", "JG": "JUNGLE",
        "MID": "MIDDLE", "MIDDLE": "MIDDLE", "MIDLANE": "MIDDLE",
        "BOT": "BOTTOM", "BOTTOM": "BOTTOM", "ADC": "BOTTOM", "CARRY": "BOTTOM", "DUO_CARRY": "BOTTOM",
        "SUPPORT": "UTILITY", "UTILITY": "UTILITY", "SUP": "UTILITY", "DUO_SUPPORT": "UTILITY",
    }
    NESTS = ("stats", "player")
    probed: dict = {}                # 来源 -> 探针日志那一行（diag 输出用）

    @classmethod
    def norm(cls, v) -> str:
        if not isinstance(v, str):
            return ""
        return cls.ALIASES.get(v.strip().upper(), "")

    @classmethod
    def _lookup(cls, obj: dict) -> dict:
        """键名大小写不敏感；顶层优先，再看一层 stats.* / player.*。"""
        out: dict = {}
        if not isinstance(obj, dict):
            return out
        for nest in cls.NESTS:
            sub = next((v for k, v in obj.items() if str(k).lower() == nest), None)
            if isinstance(sub, dict):
                for k, v in sub.items():
                    out.setdefault(str(k).lower(), v)
        for k, v in obj.items():
            out[str(k).lower()] = v
        return out

    @classmethod
    def pick(cls, obj, source: str = "eog") -> str:
        flat = cls._lookup(obj)
        if not flat:
            return ""
        cls._probe(source, obj, flat)
        keys = [k.lower() for k in cls.KEYS.get(source, cls.KEYS["eog"])]
        if "lane" in keys and "role" in keys and "lane" in flat and "role" in flat:
            keys.remove("role")                       # 老 API：lane + role 组合先看 role 再看 lane
            keys.insert(keys.index("lane"), "role")
        for k in keys:
            v = cls.norm(flat.get(k))
            if v:
                return v
        return ""

    @classmethod
    def chain(cls, eog_player, cs_pos: str = "", live_pos: str = "") -> str:
        """E.3 的三级来源：eog 玩家对象 → 选人会话 assignedPosition → Live Client playerlist；都没有 → ""。"""
        return cls.pick(eog_player, "eog") or cls.norm(cs_pos) or cls.norm(live_pos)

    @classmethod
    def _probe(cls, source: str, obj: dict, flat: dict) -> None:
        """每个来源每次启动只记一次：键名 + 看起来像位置的值（不记名字 / puuid）。"""
        if source in cls.probed:
            return
        keys = sorted({str(k) for k in obj} | {f"{n}.{k}" for n in cls.NESTS
                                                for k in (obj.get(n) if isinstance(obj.get(n), dict) else {})})
        vals = {}
        for k, v in flat.items():
            if any(s in k for s in ("name", "puuid", "riotid", "tag")):
                continue                              # 名字 / puuid 一律不记，哪怕碰巧全大写
            if isinstance(v, str) and (cls.norm(v) or (v.isupper() and len(v) <= 12 and v.replace("_", "").isalpha())):
                vals[k] = v
        line = f"位置探针[{source}] 键={keys} 位置类值={vals}"
        cls.probed[source] = line
        log.info(line)


def _norm(name) -> str:
    return str(name or "").strip().lower().split("#")[0]


# ---------- 数据结构 ----------
def _stat(s: dict, *keys, default=0.0) -> float:
    for k in keys:
        v = s.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return float(default)


def _new_tl() -> dict:
    return {"fb": False, "fb_victim": False, "by_turret": 0, "by_minion": 0, "by_monster": 0,
            "killed_by": Counter(), "kills_on": Counter(), "barons": 0, "baron_steals": 0,
            "dragon_steals": 0, "elders": 0, "aces": 0, "first_death": None, "early_multi": False,
            # P4a（B.2）：亲手击杀的元素龙（非远古）/ 峡谷先锋，FirstBrick 是不是我（及时间）
            "drakes": 0, "heralds": 0, "first_tower": False, "first_tower_t": None,
            # P4b（B.12.4 手写隐藏）：偷到的远古龙、无助攻的大龙、前 10 分钟阵亡数、是不是本局第二个击杀事件的受害者
            "elder_steals": 0, "solo_barons": 0, "early_deaths": 0, "second_victim": False,
            # WS3：没有助攻的击杀（六维 KDA 的"单杀"子指标；只有 Live Client 事件时才有）
            "solo_kills": 0,
            # 主线 3 ④a（双远古）：参与击杀的远古龙条数（最后一击或助攻；只有 Live Client 事件时才有）
            "elder_takes": 0}


@dataclass
class PlayerLine:
    key: str                  # puuid（没有时用名字），名人堂按它记
    name: str
    champion: str
    champion_id: int
    team: int                 # teamId
    mine: bool                # 是不是我这一队
    me: bool
    win: bool
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    damage: float = 0         # 对英雄伤害
    taken: float = 0          # 承受伤害
    mitigated: float = 0      # 自我减免
    heal: float = 0           # 总治疗（含自己）
    heal_team: float = 0      # 给队友的治疗 + 护盾
    shield_team: float = 0    # 给队友的护盾
    gold: float = 0
    cs: float = 0
    cc: float = 0             # 控制时长（秒）
    turrets: float = 0
    vision: float = 0
    pentas: int = 0
    quadras: int = 0
    triples: int = 0
    spree: int = 0
    s: dict = field(default_factory=dict)     # 原始统计
    tl: dict = field(default_factory=_new_tl)  # 对局事件里整理出的数据
    party: bool = False       # 我的开黑队友（含我）
    title: str = ""           # 普通称号 id
    mvp: bool = False
    hidden: list = field(default_factory=list)
    new_hidden: list = field(default_factory=list)   # 本局首次进名人堂的隐藏称号
    unlocked: list = field(default_factory=list)     # 本局解锁的成就（显示名）
    six: dict = field(default_factory=dict)          # R210：八维评分 0–100（键 = SIX = score8.DIMS；字段名沿用 2.0.3 的 six）
    brk: dict = field(default_factory=dict)          # 评分 v4 分解 {arch, peak, pen, firsts, why}（playstyle.apply；只有峡谷）
    subs: dict = field(default_factory=dict)         # 八维小维度 {维: [(id, 原值, 0–1 分)]}（score8.rate）
    total: float = 0.0                               # R210：总分 0–100（分路加权）
    trank: int = 0                                   # R210：总分全场名次
    role: str = ""                                   # R210：评分用的分路（位置链 + 对局详情 + 推断）
    gank_lanes: dict = field(default_factory=dict)   # R210：支援到的区域次数 {TOP/MID/BOT/JG/OBJ: n}
    grank: int = 0                                   # R210：总分队内名次（斗魂 = 小队内）；并列同名次，0 = 未评分
    afk: bool = False                                # R210：全程挂机（不计分）
    place: int = 0                                   # R210：斗魂小队名次（1 = 冠军），读不到 0
    comment: str = ""                                # R210：这名玩家的短评（commentary.py；整卡 / App / 语音播报读同一句；只有自家人有）
    btitle: str = ""                                 # WS3：赛后播报称号 id（broadcast.py）
    ranks: dict = field(default_factory=dict)        # 六维在全场 10 人里的名次（1 = 第一）
    # v2（D.3 / E.3）：玩家对象上原来丢掉的字段
    pos: str = ""             # TOP / JUNGLE / MIDDLE / BOTTOM / UTILITY / ""
    tag: str = ""             # riotIdTagLine
    puuid: str = ""
    sub: int = 0              # 斗魂竞技场的小队 id（playerSubteamId / subteamId），没有为 0
    items: list = field(default_factory=list)        # 7 个物品 id
    spells: list = field(default_factory=list)       # [spell1Id, spell2Id]（闪现 = 4）
    afx: dict = field(default_factory=dict)          # 主线 3 ④b：成就用的时间线事实（score8.ach_facts；只在内存里，没有时间线 = {}）
    augments: list = field(default_factory=list)     # 主线 3 ④c：海克斯大乱斗选的海克斯 id（结算 PLAYER_AUGMENT_1..6，0 = 空格；augments.from_stats）

    @property
    def tracked(self) -> bool:
        """名人堂只记录我和开黑队友。"""
        return self.me or self.party


@dataclass
class Report:
    game_id: int
    mode: str
    length: float             # 秒
    win: bool
    players: list
    sample: bool = False
    party_titles: list = field(default_factory=list)
    new_party: list = field(default_factory=list)
    ctx: "GameCtx | None" = None
    # v2（D.3）：apply_timeline 产出；没有 Live Client 事件时 thread 为 None
    thread: "list | None" = None     # [(t, kind, team, actor, [assist], victim, flags)]，actor 等是 PlayerLine 或 None
    kill_tl: list = field(default_factory=list)
    tl_events: list = field(default_factory=list)
    obj_tl: dict = field(default_factory=dict)
    bets: "dict | None" = None       # E.7 结算输出（P3 填）
    fame: dict = field(default_factory=dict)          # {pid: 本局生效称号 id}（P5 填）
    duels: "list | None" = None      # E.11 duel_settle 输出（P5 填）
    peers: "set | None" = None       # 本局房间里装了 Seamstress 的 pid（锁定快照 ∪ 赛后在线者；P6 填，B.8 用）
    t: float = 0.0                   # 对局结束时间（epoch 秒）；0 = 记录时的当前时间（B.7 / B.13 的日期类条件用）
    # P4b（B.12.4 / B.13.7 手写判定用，只在内存里，不写盘）：完整击杀 / 多杀事件（apply_timeline 填，不受 thread 截断影响）
    kills_ev: list = field(default_factory=list)     # [(EventTime, 击杀者 PlayerLine|None, 受害者 PlayerLine|None)]
    multi_ev: list = field(default_factory=list)     # [(EventTime, PlayerLine, 连杀数)]
    music_sec: float = 0.0           # 本局期间 Seamstress 实际放歌秒数（P4d 填；B.14.4 彩蛋 music_90pct）
    # R210：赛后数据管线（matchdata.py；V5 形状）与八维评分的整局结果（score8.rate）
    match: "dict | None" = None
    timeline: "dict | None" = None
    avg_rank: "dict | None" = None
    score8: dict = field(default_factory=dict)
    adj: "dict | None" = None        # R211：这一局的评分期望修正表（adjust.build；None = 不修正）。只存本机，不给别人看
    queue_id: int = 0                # 结算块 / 对局详情里的 queueId（模式档案用），没有为 0
    team_comment: dict = field(default_factory=dict)  # round 4：全队一句话 {"zh", "en", "id", "trigger", "by"}（roast.assign_team；没有 = {}）
    comments: dict = field(default_factory=dict)      # R210：{"zh": {玩家 key: 短评}, "en": {...}, "status", "by", "at"}（commentary.assign）
    report_msg: dict = field(default_factory=dict)    # R210 round 2：首发消息（短评晚到时编辑它）{"t0", "bot" | "hook", "id", "attachment", "rev"}
    bound: set = field(default_factory=set)          # 云端机器人：绑定了的玩家 key（puuid）；Discord 成就段只显示"我 / 开黑队友 / 绑定者"（ach_shown）
    roast_hide: set = field(default_factory=set)     # 主线 3 ④b：公开战报里不显示惨剧成就（roast）的玩家 key（单人短评开关 discord_comments 关掉的人）

    @property
    def mine(self) -> list:
        return [p for p in self.players if p.mine]

    @property
    def others(self) -> list:
        return [p for p in self.players if not p.mine]

    @property
    def party(self) -> list:
        return [p for p in self.players if p.party]


class GameCtx:
    """给称号条件用的整局信息。"""

    def __init__(self, rep: Report):
        self.length = rep.length
        self.mode = rep.mode
        self.rift = rep.mode in ("CLASSIC", "SWIFTPLAY", "")
        self.aram = rep.mode in ARAM_MODES
        self.all = rep.players
        self.teams: dict[int, list] = {}
        for p in rep.players:
            self.teams.setdefault(p.team, []).append(p)
        me = next((p for p in rep.players if p.me), None) or next((p for p in rep.players if p.mine), None)
        self.my_team = me.team if me else 100
        self.my_win = rep.win
        self.lead: dict[int, int] = {}       # 某队最多领先多少人头
        self.deficit: dict[int, int] = {}    # 某队最多落后多少人头
        self.aces: dict[int, int] = {}
        kills = {t: sum(p.kills for p in ps) for t, ps in self.teams.items()}
        others = [k for t, k in kills.items() if t != self.my_team]
        self.kill_diff = kills.get(self.my_team, 0) - (max(others) if others else 0)
        self._rep = rep

    # P4a：2.0.2 的成就计数要看结算输出 / 房间成员 / 本局组队称号 / 结束时间（读的时候再取，P6 可以后填）
    @property
    def bets(self):
        return getattr(self._rep, "bets", None)

    @property
    def peers(self):
        return getattr(self._rep, "peers", None)

    @property
    def party_titles(self) -> list:
        return list(getattr(self._rep, "party_titles", None) or [])

    @property
    def t(self) -> float:
        return float(getattr(self._rep, "t", 0) or 0)

    def team_kills(self, team: int) -> int:
        return sum(p.kills for p in self.teams.get(team, []))

    def kp(self, p) -> float:
        tk = self.team_kills(p.team)
        return (p.kills + p.assists) / tk if tk else 0.0


# ---------- 解析 ----------
def _items(p: dict, s: dict) -> list:
    raw = p.get("items")
    if not isinstance(raw, list):
        raw = [s.get(f"ITEM{i}", 0) for i in range(7)]
    out = [int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0 for x in raw[:7]]
    return out + [0] * (7 - len(out))


def _subteam(p: dict) -> int:
    for k in ("playerSubteamId", "subteamId", "subteam"):
        for src in (p, p.get("stats") or {}):
            v = src.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                return int(v)
    return 0


def parse(eog: dict, champ_names: dict | None = None, pos_hint: dict | None = None) -> Report | None:
    """把 /lol-end-of-game/v1/eog-stats-block 整理成 Report；数据不完整返回 None。

    pos_hint（可选，E.3 第 2、3 级位置来源）：{"cs": {puuid: 位置}, "live": {"名字#tag"（小写）: 位置}}。"""
    if not isinstance(eog, dict):
        return None
    teams = eog.get("teams") or []
    if not teams:
        return None
    champ_names = champ_names or {}
    pos_hint = pos_hint or {}
    cs_pos, live_pos = pos_hint.get("cs") or {}, pos_hint.get("live") or {}
    local = eog.get("localPlayer") or {}
    me_puuid = local.get("puuid") or ""
    me_sid = local.get("summonerId")
    players: list[PlayerLine] = []
    my_win = None
    for t in teams:
        mine = bool(t.get("isPlayerTeam"))
        twin = bool(t.get("isWinningTeam"))
        if mine:
            my_win = twin
        for p in t.get("players") or []:
            s = p.get("stats") or {}
            puuid = p.get("puuid") or ""
            gname = p.get("riotIdGameName") or p.get("gameName") or p.get("summonerName") or "?"
            cid = int(p.get("championId") or 0)
            champ = champ_names.get(cid) or p.get("championName") or (f"#{cid}" if cid else "?")
            me = bool((me_puuid and puuid == me_puuid) or (me_sid and p.get("summonerId") == me_sid))
            shield = _stat(s, "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES", "totalDamageShieldedOnTeammates")
            tag = str(p.get("riotIdTagLine") or p.get("tagLine") or "")
            rid = f"{gname}#{tag}".lower() if tag else str(gname).lower()
            pos = positions.chain(p, cs_pos.get(puuid, "") if puuid else "", live_pos.get(rid, ""))
            players.append(PlayerLine(
                key=puuid or str(gname), name=str(gname), champion=str(champ), champion_id=cid,
                team=int(t.get("teamId") or p.get("teamId") or 0), mine=mine, me=me, win=twin,
                kills=int(_stat(s, "CHAMPIONS_KILLED", "kills")),
                deaths=int(_stat(s, "NUM_DEATHS", "deaths")),
                assists=int(_stat(s, "ASSISTS", "assists")),
                damage=_stat(s, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions"),
                taken=_stat(s, "TOTAL_DAMAGE_TAKEN", "totalDamageTaken"),
                mitigated=_stat(s, "TOTAL_DAMAGE_SELF_MITIGATED", "damageSelfMitigated"),
                heal=_stat(s, "TOTAL_HEAL", "totalHeal"),
                heal_team=_stat(s, "TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates") + shield,
                shield_team=shield,
                gold=_stat(s, "GOLD_EARNED", "goldEarned"),
                cs=_stat(s, "MINIONS_KILLED", "totalMinionsKilled") + _stat(s, "NEUTRAL_MINIONS_KILLED", "neutralMinionsKilled"),
                cc=_stat(s, "TIME_CCING_OTHERS", "timeCCingOthers"),
                turrets=_stat(s, "TOTAL_DAMAGE_DEALT_TO_TURRETS", "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "damageDealtToTurrets"),
                vision=_stat(s, "VISION_SCORE", "visionScore"),
                pentas=int(_stat(s, "PENTA_KILLS", "pentaKills")),
                quadras=int(_stat(s, "QUADRA_KILLS", "quadraKills")),
                triples=int(_stat(s, "TRIPLE_KILLS", "tripleKills")),
                spree=int(_stat(s, "LARGEST_KILLING_SPREE", "largestKillingSpree")),
                s=s, pos=pos, tag=tag, puuid=str(puuid), sub=_subteam(p), items=_items(p, s),
                spells=[int(p.get("spell1Id") or 0), int(p.get("spell2Id") or 0)],
                augments=AUG.from_stats(s),
            ))
    if not players:
        return None
    if my_win is None:
        my_win = bool((local.get("stats") or {}).get("WIN"))
        for p in players:          # 找不到“我方”标记时，按自己所在队伍算
            if p.me:
                for q in players:
                    q.mine = q.team == p.team
    length = _stat(eog, "gameLength", default=0)
    if length > 10000:          # 有的版本是毫秒
        length /= 1000
    qid = eog.get("queueId")
    return Report(game_id=int(eog.get("gameId") or 0), mode=str(eog.get("gameMode") or ""),
                  length=length, win=bool(my_win), players=players,
                  queue_id=int(qid) if isinstance(qid, (int, float)) and not isinstance(qid, bool) else 0)


def mark_party(rep: Report, party: dict | None) -> None:
    """party: {"puuids": [...], "names": [...]}，开局前从房间里记下的成员。"""
    party = party or {}
    puuids = set(party.get("puuids") or [])
    names = {_norm(n) for n in party.get("names") or [] if n}
    for p in rep.mine:
        p.party = p.me or (p.key in puuids) or (_norm(p.name) in names)
    if len(rep.party) < 2:            # 单排：没有开黑队友
        for p in rep.players:
            p.party = False


THREAD_MAX, KILL_TL_MAX, EVENTS_MAX = 300, 200, 80
_EVENT_KINDS = ("drake", "elder", "baron", "herald", "tower", "inhib", "ace")   # D.3 events 只收这几种


def _structure_team(name: str) -> int:
    """建筑名 → 推掉它的一方：Turret_T1_* / Barracks_T1_* 属于 100 队（ORDER），所以是 200 推的。"""
    m = re.search(r"_T([12])_", str(name or ""))
    return {"1": 200, "2": 100}.get(m.group(1), 0) if m else 0


def apply_timeline(rep: Report, events: list | None, live_players: list | None) -> None:
    """用对局中官方接口的事件（击杀、一血、大龙、团灭……）补充每个人的数据。

    v2（D.3）：同一次遍历顺手产出 `rep.thread`（缝线时间轴，参与者是 PlayerLine）、`rep.kill_tl`、
    `rep.tl_events`、`rep.obj_tl`；没有事件时 thread 保持 None。"""
    ctx = rep.ctx or GameCtx(rep)
    rep.ctx = ctx
    if not events:
        return
    by_name: dict[str, PlayerLine] = {}
    for p in rep.players:
        by_name[_norm(p.name)] = p
    live_team: dict[str, int] = {}
    for lp in live_players or []:
        t = 100 if lp.get("team") == "ORDER" else 200 if lp.get("team") == "CHAOS" else 0
        for k in ("riotId", "riotIdGameName", "summonerName"):
            n = _norm(lp.get(k))
            if n:
                live_team[n] = t
                if n not in by_name:
                    # 结算里的名字和对局里的对不上时，按英雄匹配
                    champ = str(lp.get("championName") or "")
                    hit = next((p for p in rep.players if p.champion == champ), None)
                    if hit:
                        by_name[n] = hit

    def who(name):
        return by_name.get(_norm(name))

    def team_of(name):
        p = who(name)
        return p.team if p else live_team.get(_norm(name), 0)

    two = sorted(ctx.teams) == [100, 200]

    def other(team):
        return {100: 200, 200: 100}.get(team, 0) if two else 0

    thread: list = []
    kill_tl: list = []
    obj: dict = {}

    def ob(team) -> dict:
        return obj.setdefault(team, {"towers": 0, "inhibs": 0, "drakes": 0, "barons": 0, "heralds": 0,
                                     "first_blood": False, "first_tower": False})

    diff = 0                     # 100 队人头 - 200 队人头
    first_kill = True
    n_kills = 0
    kills_ev: list = []
    multi_ev: list = []
    last_victim = None
    any_tower = False
    evs = sorted((e for e in events if isinstance(e, dict)), key=lambda e: float(e.get("EventTime") or 0))
    for e in evs:
        name = e.get("EventName")
        traw = float(e.get("EventTime") or 0)       # 称号用原值（与 2.0.1 一致）
        t = round(traw, 1)                           # thread / kill_tl 存 1 位小数
        killer = str(e.get("KillerName") or "")
        kl = killer.lower()
        kp_ = who(killer)
        by = "" if kp_ else ("turret" if kl.startswith("turret") else "minion" if kl.startswith("minion")
              else "monster" if (kl.startswith("sru_") or "dragon" in kl or "baron" in kl or "herald" in kl) else "")
        if name == "ChampionKill":
            victim = who(e.get("VictimName"))
            vteam = victim.team if victim else team_of(e.get("VictimName"))
            n_kills += 1
            if victim:
                if n_kills == 2:
                    victim.tl["second_victim"] = True
                if traw <= 600:
                    victim.tl["early_deaths"] += 1
                if first_kill:
                    victim.tl["fb_victim"] = True
                if victim.tl["first_death"] is None:
                    victim.tl["first_death"] = traw
                if kl.startswith("turret"):
                    victim.tl["by_turret"] += 1
                elif kl.startswith("minion"):
                    victim.tl["by_minion"] += 1
                elif by == "monster":
                    victim.tl["by_monster"] += 1
                else:
                    if kp_:
                        victim.tl["killed_by"][kp_.key] += 1
                        kp_.tl["kills_on"][victim.key] += 1
            first_kill = False
            last_victim = victim
            if vteam == 100:
                diff -= 1
            elif vteam == 200:
                diff += 1
            ctx.lead[100] = max(ctx.lead.get(100, 0), diff)
            ctx.deficit[100] = max(ctx.deficit.get(100, 0), -diff)
            ctx.lead[200] = max(ctx.lead.get(200, 0), -diff)
            ctx.deficit[200] = max(ctx.deficit.get(200, 0), diff)
            actor = kp_ if (kp_ and not by) else None
            kills_ev.append((traw, actor, victim))
            team = actor.team if actor else other(vteam)
            assists = [q for q in (who(n) for n in (e.get("Assisters") or [])) if q]
            if actor is not None and not (e.get("Assisters") or []):
                actor.tl["solo_kills"] = actor.tl.get("solo_kills", 0) + 1
            thread.append((t, "kill", team, actor, assists, victim, {"by": by} if by else {}))
            kill_tl.append([t, team])
        elif name == "FirstBlood":
            p = who(e.get("Recipient"))
            if p:
                p.tl["fb"] = True
                ob(p.team)["first_blood"] = True
            thread.append((t, "fb", p.team if p else 0, p, [], last_victim, {}))
        elif name == "Multikill":
            p = kp_
            n = int(e.get("KillStreak") or 0)
            if p and traw < 300 and n >= 2:
                p.tl["early_multi"] = True
            if p:
                multi_ev.append((traw, p, n))
            thread.append((t, "multi", p.team if p else 0, p, [], None, {"n": n}))
        elif name == "Ace":
            p = who(e.get("Acer"))
            if p:
                p.tl["aces"] += 1
            at = 100 if e.get("AcingTeam") == "ORDER" else 200 if e.get("AcingTeam") == "CHAOS" else 0
            if at:
                ctx.aces[at] = ctx.aces.get(at, 0) + 1
            thread.append((t, "ace", at or (p.team if p else 0), p, [], None, {}))
        elif name in ("BaronKill", "DragonKill", "HeraldKill", "HordeKill"):
            p = kp_
            stolen = str(e.get("Stolen", "")).lower() == "true"
            dtype = str(e.get("DragonType", "")).lower()
            kind = {"BaronKill": "baron", "HeraldKill": "herald", "HordeKill": "horde"}.get(name) or \
                ("elder" if dtype == "elder" else "drake")
            fl = {"type": dtype} if kind == "drake" and dtype else {}
            if stolen and kind in ("drake", "elder", "baron", "herald"):
                fl["steal"] = True
            team = p.team if p else 0
            thread.append((t, kind, team, p, [], None, fl))
            if team:
                k_ = {"baron": "barons", "herald": "heralds", "drake": "drakes"}.get(kind)
                if k_:
                    ob(team)[k_] += 1
            if not p:
                continue
            if name == "BaronKill":
                p.tl["barons"] += 1
                p.tl["baron_steals"] += int(stolen)
                p.tl["solo_barons"] += int(not e.get("Assisters"))
            elif name == "DragonKill":
                p.tl["dragon_steals"] += int(stolen)
                if dtype == "elder":
                    p.tl["elders"] += 1
                    p.tl["elder_steals"] += int(stolen)
                    for q in {id(x): x for x in [p] + [who(n) for n in (e.get("Assisters") or [])] if x}.values():
                        q.tl["elder_takes"] = q.tl.get("elder_takes", 0) + 1
                else:
                    p.tl["drakes"] += 1
            elif name == "HeraldKill":
                p.tl["heralds"] += 1
        elif name == "FirstBrick":                  # 一塔只有一次（B.2 ftower / hx_early_brick）
            if kp_ and not by and not any(q.tl.get("first_tower") for q in rep.players):
                kp_.tl["first_tower"], kp_.tl["first_tower_t"] = True, traw
        elif name in ("TurretKilled", "InhibKilled"):
            tower = name == "TurretKilled"
            target = e.get("TurretKilled") if tower else e.get("InhibKilled")
            actor = kp_ if (kp_ and not by) else None
            team = actor.team if actor else _structure_team(target)
            thread.append((t, "tower" if tower else "inhib", team, actor, [], None, {"by": by} if by and not actor else {}))
            if team:
                ob(team)["towers" if tower else "inhibs"] += 1
                if tower and not any_tower:
                    ob(team)["first_tower"] = True
            any_tower = any_tower or tower
    rep.kill_tl = kill_tl[:KILL_TL_MAX]
    rep.kills_ev, rep.multi_ev = kills_ev, multi_ev
    rep.tl_events = [[t, k, team] for t, k, team, *_r in thread if k in _EVENT_KINDS][:EVENTS_MAX]
    rep.obj_tl = obj
    rep.thread = _cap_thread(thread, ctx.my_team)


def _cap_thread(thread: list, my_team: int) -> list:
    """≤ 300 条：先丢"非我方、不是推塔"的小事件（最新的先丢），还超就截尾。"""
    if len(thread) <= THREAD_MAX:
        return thread
    big = ("baron", "elder", "ace", "tower")
    extra = len(thread) - THREAD_MAX
    drop = set()
    for i in range(len(thread) - 1, -1, -1):
        if len(drop) >= extra:
            break
        ev = thread[i]
        if ev[2] != my_team and ev[1] not in big:
            drop.add(i)
    return [ev for i, ev in enumerate(thread) if i not in drop][:THREAD_MAX]


# ---------- 八维排名（R210；2.0.3 是六维）----------
# KDA / 输出 / 承伤 / 发育 / 支援 / 控制 / 地图控制 / 存活（score8.DIMS）。变量名 SIX / six 沿用，免得存档和接口改名。
from .score8 import DIMS as SIX  # noqa: E402
LEGACY_SIX = ("kda", "dmg", "tank", "farm", "cc", "vision")      # 2.0.3 及更早记录（没有 game["axes"]）的六轴
NO_VISION_MODES = ARAM_MODES + ("CHERRY",)
SIX_NAMES = {
    "zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "cc": "控制", "vision": "视野", "survive": "存活",
           "support": "支援", "map": "地图控制"},
    "en": {"kda": "KDA", "dmg": "Damage", "tank": "Tank", "farm": "Economy", "cc": "Control", "vision": "Vision",
           "survive": "Survival", "support": "Support", "map": "Map control"},
}
KILL_GOLD, ASSIST_GOLD = 300, 150     # 估算人头钱：结算数据里没有单独的击杀金币


def no_vision(mode: str) -> bool:
    return mode in NO_VISION_MODES


# 基础复活时间（秒，按等级 1–18）：结算数据里没有死亡时长时用它估算
_RESPAWN = (6, 6, 8, 8, 10, 12, 16, 21, 26, 32.5, 35, 37.5, 40, 42.5, 45, 47.5, 50, 52.5)


def dead_time(p: PlayerLine, rep: Report) -> float:
    """阵亡总时长。客户端给了就用；没给（很多模式的结算里没有这一项）就按死亡次数 × 等级复活时间估算，
    否则所有人存活时间都等于整局时长，存活名次会全部并列第一。"""
    v = _stat(p.s, "TOTAL_TIME_SPENT_DEAD", "TIME_SPENT_DEAD", "totalTimeSpentDead", default=-1)
    if v > 0 or (v == 0 and p.deaths == 0):
        return v
    lvl = int(_stat(p.s, "LEVEL", "CHAMP_LEVEL", "champLevel", default=0))
    if lvl <= 0:      # 没有等级就按整局时长粗估：大约每 1.3 分钟升 1 级
        lvl = int(rep.length / 78) + 1
    per = _RESPAWN[min(18, max(1, lvl)) - 1] * 0.75     # 死亡分散在整局里，平均按满级复活的 3/4 算
    return min(rep.length, p.deaths * per)


def six_values(p: PlayerLine, rep: Report) -> dict:
    """每一维最有代表性的原始数值（Discord"各维度最高"里写在评分后面）。"""
    alive = max(0.0, rep.length - dead_time(p, rep))
    team_k = sum(q.kills for q in rep.players if q.team == p.team)
    return {
        "kda": round((p.kills + p.assists) / max(1, p.deaths), 2),
        "dmg": round(p.damage),
        "tank": round(p.taken + p.mitigated),
        "farm": round(p.cs),
        "support": round(min(1.0, (p.kills + p.assists) / team_k), 2) if team_k else 0.0,
        "cc": round(p.cc),
        "map": round(p.vision),
        "survive": round(alive),
    }


def rank_six(rep: Report) -> None:
    """R210：八维评分（score8.rate：对局详情 + 时间线 + 段位，没有就退回结算数据）、总分与名次（并列取同一名次）。
    这一维全场都读不到 / 本模式不适用（rep.score8["na"]）→ 名次 0（显示"–"）。评分出任何错都不向上抛：
    score8.rate 自己逐级退回；这里再兜一层（八维全 n/a），称号、成就、SS币结算和战报照常进行。"""
    from . import score8
    try:
        try:
            from . import adjust
            base = adjust.baselines(getattr(rep, "adj", None))
        except Exception:                      # 修正表坏了：按不修正评分
            log.warning("评分期望修正表读不了，这一局不修正", exc_info=True)
            base = score8.DEFAULT_BASELINES
        meta = score8.rate(rep, rep.match, rep.timeline, rep.avg_rank, baselines=base)
    except Exception:
        log.warning("八维评分出错，本局不评分", exc_info=True)
        meta = score8._blank(None, rep, "error")
        rep.score8 = meta
    na = set(meta.get("na") or ())
    for k in SIX:
        vals = sorted((p.six[k] for p in rep.players), reverse=True)
        for p in rep.players:
            p.ranks[k] = 0 if k in na else vals.index(p.six[k]) + 1


def rated(rep: Report) -> bool:
    """本局有没有评分（重开 / 评分彻底失败 = False：不出排名、MVP、评分图）。"""
    m = rep.score8 or {}
    return bool(rep.players) and not m.get("unrated") and len(m.get("na") or ()) < len(SIX)


def squad(rep: Report) -> list:
    """战报里"我们这一队"：峡谷 / 大乱斗 = 我方全队；斗魂 = 我的小队。**唯一的显示顺序**（排名图、雷达、按钮、
    列表都用它）：总分降序 → MVP 在前 → KDA 维度分降序 → 名字；挂机 / 未计分的排最后。"""
    me = next((p for p in rep.players if p.me), None)
    ps = rep.mine
    if rep.mode == "CHERRY" and me is not None and me.sub:
        ps = [p for p in rep.players if p.sub == me.sub]
    return sorted(ps, key=team_order_key)


def team_order_key(p) -> tuple:
    return (bool(getattr(p, "afk", False)), -float(p.total or 0), not p.mvp, -int((p.six or {}).get("kda", 0) or 0), p.name)


def six_top(rep: Report) -> dict:
    """每个轴本局全场（斗魂 16 人）的最高值：> 0 = 这一维有数据；旧记录（原始数值）用它做归一化的分母。"""
    return {k: max((float((q.six or {}).get(k, 0) or 0) for q in rep.players), default=0.0) for k in SIX}


def six_norm(p: PlayerLine, top: dict, min_r: float = 0.06, scale: float = 100.0) -> list:
    """雷达半径（E.8b / D.7 同一口径）：八维评分是 0–100 的绝对分 → `six[k] / 100`（R210 rework：不再按本局最高归一，
    74 分就画到 74%）；最小 min_r；全场为 0 的轴（读不到 / 不适用）一律 0。scale = 0 → 旧口径 `six[k] / 全场最大`
    （2.0.3 之前的原始数值记录）。"""
    out = []
    for k in SIX:
        t = float(top.get(k, 0) or 0)
        den = scale if scale > 0 else t
        out.append(0.0 if t <= 0 or den <= 0 else max(min_r, min(1.0, float((p.six or {}).get(k, 0) or 0) / den)))
    return out


def six_label(k: str, mode: str, lang: str) -> str:
    """轴名。只有 2.0.3 旧记录的 "vision" 轴在无视野模式里叫"存活"。"""
    return SIX_NAMES[_lang(lang)]["survive" if k == "vision" and no_vision(mode) else k]


def assign_titles(rep: Report) -> None:
    """普通称号（同队不重复）、MVP、隐藏称号、组队称号，以及六维排名。"""
    g = rep.ctx or GameCtx(rep)
    rep.ctx = g
    rank_six(rep)
    for team in g.teams.values():
        cand = []
        for p in team:
            for tid, (score, ok) in T.title_scores(p, g).items():
                if ok and score > 0:
                    cand.append((score, tid, p))
        cand.sort(key=lambda c: -c[0])
        used_t, done = set(), set()
        for score, tid, p in cand:
            if id(p) in done or tid in used_t:
                continue
            p.title = tid
            used_t.add(tid)
            done.add(id(p))
        for p in team:
            p.title = p.title or "vibes"
        if len(team) > 1 and rated(rep):
            # R210：MVP = 队内八维总分最高（同分按伤害、再按原顺序）；重开 / 未评分的局没有 MVP
            max(team, key=lambda q: (q.total, q.damage)).mvp = True
    # WS3：赛后播报称号（200+ 个，全场不重复，必有兜底；Discord / 组队战报显示这个）
    try:
        from . import broadcast
        broadcast.assign(rep)
    except Exception:
        log.warning("播报称号分配出错", exc_info=True)
    # R210：每人一句话评价（中英各一份，存在 Report 上；Discord 与以后的语音播报读同一句）
    try:
        from . import commentary
        commentary.assign(rep)
    except Exception:
        log.warning("一句话评价生成出错", exc_info=True)
    # round 4：后段而且确实打得差的人 → 毒舌称号（只换本局播报称号）；输了而且全队都差 → 结果旁边的全队一句话
    try:
        from . import roast
        roast.assign_titles(rep)
        roast.assign_team(rep)
    except Exception:
        log.warning("毒舌称号 / 全队一句话出错", exc_info=True)
    for p in rep.players:
        out = []
        for tid, *_rest, cond in T.HIDDEN:
            try:
                if cond(p, g):
                    out.append(tid)
            except Exception:
                log.debug("隐藏称号 %s 判断出错", tid, exc_info=True)
        for hi, lo in T.SUPERSEDES.items():
            if hi in out and lo in out:
                out.remove(lo)
        p.hidden = out
    pt = rep.party
    rep.party_titles = []
    if len(pt) >= 2:
        for tid, *_rest, cond in T.PARTY:
            try:
                if cond(pt, g):
                    rep.party_titles.append(tid)
            except Exception:
                log.debug("组队称号 %s 判断出错", tid, exc_info=True)


# ---------- 名人堂（存本机） ----------
def _record(p: PlayerLine, rep: Report) -> dict:
    return {"t": int(time.time()), "game": rep.game_id, "mode": rep.mode, "win": p.win, "len": round(rep.length),
            "name": p.name, "champion": p.champion, "cid": p.champion_id, "mvp": p.mvp, "k": p.kills, "d": p.deaths, "a": p.assists,
            "dmg": round(p.damage), "taken": round(p.taken), "heal": round(p.heal), "gold": round(p.gold)}


def dead_estimated(p: PlayerLine) -> bool:
    """dead_time() 用的是估算值（客户端没给死亡时长）时为 True。"""
    v = _stat(p.s, "TOTAL_TIME_SPENT_DEAD", "TIME_SPENT_DEAD", "totalTimeSpentDead", default=-1)
    return not (v > 0 or (v == 0 and p.deaths == 0))


def _group(p: PlayerLine, arena: bool) -> int:
    return p.sub if (arena and p.sub) else p.team


def detail_teams(rep: Report) -> list:
    """`game_detail` 的 teams 顺序（D.3 Amendment 7）：[(team, [PlayerLine…]), …]。

    ① 我方在前，其余按 team 升序；② 队内按对英雄伤害原值降序，相同保持 eog 顺序（稳定排序）；
    ③ 斗魂竞技场按小队分组（eog 只给两大队时用 playerSubteamId / subteamId 拆开），我的小队在前。
    `game.players` 下标 = 这里依次展开的下标；thread / mates.idx / six 行都按它。"""
    arena = rep.mode == "CHERRY"
    me = next((p for p in rep.players if p.me), None) or next((p for p in rep.players if p.mine), None)
    my_g = _group(me, arena) if me else (rep.ctx.my_team if rep.ctx else 100)
    groups = sorted({_group(p, arena) for p in rep.players}, key=lambda g: (g != my_g, g))
    return [(g, sorted((p for p in rep.players if _group(p, arena) == g), key=lambda p: -p.damage)) for g in groups]


def detail_players(game: dict) -> list:
    """`game.players`：teams[].players 依次展开（v1 / v2 记录都成立）。"""
    return [p for t in (game or {}).get("teams") or [] for p in t.get("players") or []]


def kp_of(p, team_k: int) -> float:
    """D.3 `game_detail.kp` = min(1, (k + a) / 队伍击杀)，保留 2 位；队伍 0 杀为 0。单挑平局链（E.11
    Amendment 7 / gate P5）用同一个函数，单挑卡显示的数和判定用的数是同一个。"""
    return round(min(1.0, (p.kills + p.assists) / team_k), 2) if team_k else 0.0


def _detail_player(p: PlayerLine, rep: Report, team_k: int, team_dmg: float) -> dict:
    s = p.s
    mins = rep.length / 60 if rep.length > 0 else 0
    d = {"key": p.key, "name": p.name, "champion": p.champion, "cid": p.champion_id,
         "me": p.me, "party": p.party, "mvp": p.mvp, "title": p.title, "hidden": list(p.hidden) if p.tracked else [],   # 路人不记隐藏称号（2026-12-18）
         "bt": p.btitle,
         "k": p.kills, "d": p.deaths, "a": p.assists, "dmg": round(p.damage), "taken": round(p.taken),
         "heal": round(p.heal), "gold": round(p.gold), "cs": round(p.cs),
         "level": int(_stat(s, "LEVEL", "CHAMP_LEVEL")),
         "six": dict(p.six), "ranks": dict(p.ranks),
         # R210：总分、总分名次、评分用的分路
         "tot": p.total, "trk": p.trank, "role": p.role, "grk": p.grank,
         # v2
         "pos": p.pos, "tag": p.tag,
         "kp": kp_of(p, team_k),
         "share": round(p.damage / team_dmg, 2) if team_dmg else 0.0,
         "vision": round(p.vision),
         "wards": int(_stat(s, "WARD_PLACED", "wardsPlaced")),
         "wkills": int(_stat(s, "WARD_KILLED", "wardsKilled")),
         "cs_min": round(p.cs / mins, 1) if mins else 0.0,
         "turrets": int(_stat(s, "TURRETS_KILLED", "turretsKilled", "turretKills")),
         "magic": round(_stat(s, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS", "magicDamageDealtToChampions")),
         "phys": round(_stat(s, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS", "physicalDamageDealtToChampions")),
         "true": round(_stat(s, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS", "trueDamageDealtToChampions")),
         "heal_team": round(max(0.0, p.heal_team - p.shield_team)), "shield": round(p.shield_team),
         "cc": round(p.cc), "dead": round(dead_time(p, rep)), "dead_est": dead_estimated(p),
         "crit": round(_stat(s, "LARGEST_CRITICAL_STRIKE", "largestCriticalStrike")),
         "multi": [int(_stat(s, "DOUBLE_KILLS", "doubleKills")), p.triples, p.quadras, p.pentas],
         "mitigated": round(p.mitigated),
         "items": list(p.items or [0] * 7),
         "casts": [int(_stat(s, f"SPELL{i}_CAST", f"spell{i}Casts")) for i in (1, 2, 3, 4)],
         "summ": [[int(sid), int(_stat(s, f"SUMMON_SPELL{i + 1}_CAST", f"summoner{i + 1}Casts"))]
                  for i, sid in enumerate((list(p.spells) + [0, 0])[:2])]}
    if p.puuid:
        from .friends import pid as _pid
        d["pid"] = _pid(p.puuid)
    return d


def game_detail(rep: Report, with_thread: bool = False) -> dict:
    """一局的完整记录（双方所有人），回顾页 / 组队战报用（D.3 v2）。

    with_thread=False（默认，hall_of_fame.json 的 detail）不带 `thread`；debrief.py 传 True（v6 MJ3）。"""
    groups = detail_teams(rep)
    teams = []
    for tid, ps in groups:
        tk = sum(p.kills for p in ps)
        td = sum(p.damage for p in ps)
        teams.append({"team": tid, "mine": tid == groups[0][0] and any(p.mine for p in ps), "win": any(p.win for p in ps),
                      "kills": tk, "gold": round(sum(p.gold for p in ps)),
                      "players": [_detail_player(p, rep, tk, td) for p in ps]})
    flat = [p for _t, ps in groups for p in ps]
    index = {id(p): i for i, p in enumerate(flat)}

    def ix(p) -> int:
        return index.get(id(p), -1) if p is not None else -1

    others = [t["kills"] for t in teams[1:]]
    obj = {}
    for t in teams:
        o = dict(rep.obj_tl.get(t["team"]) or {"towers": 0, "inhibs": 0, "drakes": 0, "barons": 0, "heralds": 0,
                                                "first_blood": False, "first_tower": False})
        ps = groups[[g for g, _ in groups].index(t["team"])][1]
        if not o["towers"]:           # timeline 没有 TurretKilled：用结算的 TURRETS_KILLED 之和
            o["towers"] = int(sum(_stat(p.s, "TURRETS_KILLED", "turretsKilled", "turretKills") for p in ps))
        if not o["inhibs"]:
            o["inhibs"] = int(sum(_stat(p.s, "BARRACKS_KILLED", "inhibitorKills") for p in ps))
        obj[str(t["team"])] = o
    g = {"id": rep.game_id, "t": int(time.time()), "mode": rep.mode, "len": round(rep.length), "win": rep.win,
         "no_vision": no_vision(rep.mode),
         "party_titles": list(rep.party_titles), "teams": teams,
         # v2
         "v": 2, "score": [teams[0]["kills"] if teams else 0, max(others) if others else 0],
         "obj": obj, "kill_tl": [list(k) for k in rep.kill_tl], "events": [list(e) for e in rep.tl_events],
         "bets": rep.bets, "fame": dict(rep.fame), "duels": rep.duels,
         # WS3：六维是复合评分（0–100）；没有 sv 的旧记录是原始数值（回顾页据此决定怎么显示）
         # R210：sv 3 = 八维评分，axes 是轴顺序（没有 axes 的旧记录按 LEGACY_SIX）；s8 = 数据来源 / 对线期 / 段位
         "sv": 3, "axes": list(SIX), "s8": _s8_meta(rep),
         # 2026-12-27：scv 4 = 峡谷总分按打法 / 强项 / 短板 / 分位校准（playstyle.py）；没有 scv 的旧记录是 v3 总分
         "scv": int((rep.score8 or {}).get("scv") or 3)}
    if with_thread:
        # 子指标拆解 / 评分曲线只放进组队战报那份副本（debriefs.json），不进名人堂（hall_of_fame.json 的存储预算不动）
        from . import score8
        for (_tid, ps), t in zip(groups, teams):
            for p, d in zip(ps, t["players"]):
                d["sub"] = score8.compact(p.subs)
                if p.brk:
                    d["brk"] = dict(p.brk)
                d["bt"] = p.btitle
                if p.gank_lanes:
                    d["gl"] = dict(p.gank_lanes)
                # 一句话评价（Discord 与语音播报同一句）、挂机 / 斗魂名次
                cm = {lg: (rep.comments.get(lg) or {}).get(p.key, "") for lg in ("zh", "en")}
                if cm["zh"] or cm["en"]:
                    d["cm"] = cm
                if p.afk:
                    d["afk"] = True
                if p.place:
                    d["place"] = p.place
        g["curve"] = curve_of(rep)
        if (rep.score8 or {}).get("adj"):                      # R211：这一局用的期望修正表（只在本机的 debriefs.json；不进任何公开内容）
            g["adj"] = rep.score8["adj"]
        tc = getattr(rep, "team_comment", None) or {}
        if tc.get("zh") or tc.get("en"):                       # round 4：全队一句话（面板页眉 / 语音播报读同一句）
            g["team_comment"] = {k: str(tc.get(k) or "") for k in ("zh", "en", "id", "trigger")}
    if with_thread:
        g["thread"] = None if rep.thread is None else [
            [t, kind, team, ix(actor), [ix(a) for a in assists], ix(victim), dict(fl)]
            for t, kind, team, actor, assists, victim, fl in rep.thread]
    return g


def _s8_meta(rep: Report) -> dict:
    m = rep.score8 or {}
    out = {"na": list(m.get("na") or []), "rank": m.get("rank"), "src": dict(m.get("src") or {}),
           "lane_end": m.get("lane_end"), "fights": int(m.get("fights") or 0)}
    if m.get("profile") and m.get("profile") != "sr":
        out["profile"] = m["profile"]
    if m.get("unrated"):
        out["unrated"] = m["unrated"]
    return out


QUEUE_NAMES = {      # 队列细分名（只列常见的；没列的用模式名）
    "zh": {420: "单双排", 440: "灵活组排", 400: "匹配", 430: "匹配", 480: "快速匹配", 490: "匹配", 700: "冠军杯赛",
           450: "极地大乱斗", 2400: "海克斯大乱斗", 1700: "斗魂竞技场", 1710: "斗魂竞技场", 1750: "斗魂竞技场", 900: "无限乱斗", 1900: "无限火力"},
    "en": {420: "Ranked Solo", 440: "Ranked Flex", 400: "Normal", 430: "Normal", 480: "Swiftplay", 490: "Normal", 700: "Clash",
           450: "ARAM", 2400: "ARAM: Mayhem", 1700: "Arena", 1710: "Arena", 1750: "Arena", 900: "ARURF", 1900: "URF"},
}


def queue_label(rep: Report, lang: str = "zh") -> str:
    """战报抬头里的"这是什么局"：认识的队列用队列名（单双排 / 灵活组排…），否则用模式名。"""
    lang = _lang(lang)
    q = QUEUE_NAMES[lang].get(int(getattr(rep, "queue_id", 0) or 0))
    return q or MODE_NAMES[lang].get(rep.mode, rep.mode or "?")


LEAD_HALVES = (2, 3, 4, 6, 8, 10, 13)      # 领先曲线纵轴半幅（显示量纲的评分差，ui-spec §3.2）；最小 ±2.0，小噪声不放大
CURVE_EVENTS = ("first_tower", "dragon", "herald", "baron", "elder")      # 曲线上标的事件（规格：不标巢虫 / 厄塔汗 / 团灭）


def lead_range(lead: list) -> list:
    """领先曲线纵轴 [半幅, 步长]：对称、0 线居中；半幅 = max(|领先|) × 1.15 向上取到 LEAD_HALVES；刻度在 ±半幅 / 2。"""
    top = max((abs(float(v)) for v in lead or [0]), default=0.0) * 1.15
    half = next((h for h in LEAD_HALVES if h >= top), LEAD_HALVES[-1])
    return [half, half / 2]


def final_lead(rep: Report) -> float | None:
    """最终两队平均分差 F（显示量纲，一位小数）= 我方可计分玩家显示评分的平均 − 敌方同口径平均。
    和排名图 / 全场列表里的数字同源，可以手算。任一方没有可计分的人 → None。"""
    from . import score8
    a = [score8.disp(p.total) for p in rep.players if p.mine and not p.afk]
    b = [score8.disp(p.total) for p in rep.players if not p.mine and not p.afk]
    return round(sum(a) / len(a) - sum(b) / len(b), 1) if a and b else None


def curve_of(rep: Report) -> dict | None:
    """领先曲线（ui-spec §3.2 / §4 的 `curve.*`，全部是**显示量纲**的评分差）：
    {"minutes": [5, 6, …, 时长 / 60]（float，最后一项 = 对局结束时刻）, "lead": 我方 − 敌方（已按终点算法线性校正，末项 = final）,
     "final": F, "snap": 校正前的每分钟快照差, "y_half": 纵轴半幅, "us" / "them": 两队每分钟平均（显示量纲）,
     "events": [{t 秒, kind, mine: 我方拿的?}]（只留 CURVE_EVENTS）, "status": "ok"}。
    终点算法：Δ = F − snap[-1]；lead[i] = snap[i] + Δ × (t_i − t_0) / (t_end − t_0)；t_end 晚于最后一个快照 → 末尾追加 (t_end, F)，
    否则用 F 替换最后一点。没有时间线 / 本模式不画曲线 → None。"""
    from . import score8
    c = (rep.score8 or {}).get("curve")
    if not c:
        return None
    mine_t = next((p.team for p in rep.players if p.mine), 100)
    teams = c.get("teams") or {}
    other = next((k for k in teams if k != str(mine_t)), None)
    if str(mine_t) not in teams or other is None:
        return None
    us = [score8.disp(v) for v in teams[str(mine_t)]]
    them = [score8.disp(v) for v in teams[other]]
    ts = [float(t) for t in c["t"]]
    snap = [round(score8.disp_diff(a - b), 2) for a, b in zip(teams[str(mine_t)], teams[other])]
    if len(ts) < 2 or len(snap) != len(ts):
        return None
    final = final_lead(rep)
    if final is None:
        final = round(snap[-1], 1)
    t0, t_end = ts[0], max(ts[-1], float(rep.length or 0) / 60.0)
    d = final - snap[-1]
    lead = [round(v + d * (t - t0) / (t_end - t0), 2) for t, v in zip(ts, snap)]
    minutes = list(ts)
    if t_end > ts[-1] + 1e-9:
        minutes.append(round(t_end, 3))
        lead.append(final)
    else:
        lead[-1] = final
    events = [{"t": int(e.get("t") or 0), "kind": e.get("kind"), "mine": int(e.get("team") or 0) == mine_t}
              for e in (rep.score8 or {}).get("events") or [] if e.get("kind") in CURVE_EVENTS]
    out = {"minutes": minutes, "lead": lead, "final": final, "snap": snap, "y_half": lead_range(lead)[0], "us": us, "them": them,
           "events": events, "status": "ok"}
    try:
        out["players"], out["y_range"], out["avg"] = _player_curves(rep, c, ts, minutes)
    except Exception:
        log.warning("每人走势计算出错，本局不画", exc_info=True)
        out["players"], out["y_range"], out["avg"] = {}, None, {}
    return out


TREND_MIN_SPAN = 3.0        # 每人走势共享纵向范围的最小跨度（显示量纲；平稳局的小噪声不放大）


def trend_range(curves: list) -> list | None:
    """每人走势的共享纵向范围 [lo, hi]（ui-spec §3.7）：全部点的最小值向下、最大值向上取到 0.5；跨度不足 3.0 → 以中点向
    两侧补足再取到 0.5；夹在显示量纲 [3.0, 16.0] 里。"""
    import math
    from . import score8
    vals = [float(v) for c in curves for v in c or []]
    if not vals:
        return None
    lo, hi = math.floor(min(vals) * 2) / 2, math.ceil(max(vals) * 2) / 2
    if hi - lo < TREND_MIN_SPAN:
        mid = (lo + hi) / 2
        lo, hi = math.floor((mid - TREND_MIN_SPAN / 2) * 2) / 2, math.ceil((mid + TREND_MIN_SPAN / 2) * 2) / 2
    lo, hi = max(score8.DISP_MIN, lo), min(score8.DISP_MAX, hi)
    if hi - lo < TREND_MIN_SPAN:                     # 贴着上 / 下限：往另一侧补
        if lo <= score8.DISP_MIN:
            hi = min(score8.DISP_MAX, lo + TREND_MIN_SPAN)
        else:
            lo = max(score8.DISP_MIN, hi - TREND_MIN_SPAN)
    return [lo, hi]


def _player_curves(rep: Report, c: dict, ts: list, minutes: list) -> tuple[dict, list | None, dict]:
    """全场每个人的每分钟评分（ui-spec v6.3 §3.7 / §4 `players[].curve`）：{玩家 key: [显示量纲的分…]}，与 `minutes` 同长；
    另给两队每分钟平均 {"us": […], "them": […]}（只算有曲线的人）和纵轴范围（按全部 12 条线算，与显示哪几条无关）。
    和领先曲线同一份每分钟快照（每分钟全场平均移到同一水平，所以没有随时间上涨的趋势）；终点用同一个算法校正到这名玩家
    最终的显示评分（线性校正 + 追加结束时刻的点），所以右端 = 排名里的数。挂机 / 未计分的人没有曲线。斗魂不算。"""
    from . import score8
    each = c.get("players") or []
    if len(each) != len(ts) or not each or len(each[0]) != len(rep.players) or rep.mode == "CHERRY":
        return {}, None, {}
    out = {}
    side: dict = {"us": [], "them": []}
    t0, t_end = ts[0], minutes[-1]
    for i, p in enumerate(rep.players):
        if getattr(p, "afk", False):
            continue
        snap = [score8.DISP_MIN + float(row[i]) * score8.DISP_K for row in each]
        final = score8.disp(p.total)
        d = final - snap[-1]
        ys = [round(max(score8.DISP_MIN, min(score8.DISP_MAX, v + d * (t - t0) / max(1e-9, t_end - t0))), 2) for t, v in zip(ts, snap)]
        if len(minutes) > len(ts):
            ys.append(final)
        else:
            ys[-1] = final
        out[p.key] = ys
        side["us" if p.mine else "them"].append(ys)
    avg = {k: [round(sum(col) / len(col), 2) for col in zip(*v)] for k, v in side.items() if v}
    return out, trend_range(list(out.values()) + list(avg.values())), avg


# ---------- 针织成就存档 hall_of_fame.json（v2：P4c，B.0.2 / B.0.13 / B.14.0 / Amendment 7 gate P4b）----------
HOF_V = 2
DETAIL_KEEP = 100                 # 普通局（完整 game_detail）只留最近 100 局：v6 MJ3 定 120，P4c 实测满额单局 12.5 KB > 12 KB → 按 B.0.13 降到 100
KEPT_MAX = 400                    # 被首次记录引用、超出 DETAIL_KEEP 窗口的瘦身保留局：真正的硬上限（Amendment 7 / gate P4c 条件 2）
HIST_MAX, DAYS_KEEP, PARTY_DAYS_KEEP = 12, 21, 7
LEGACY_TURRETS = ("turrets_50", "turrets_200", "turrets_500")      # 2.0.1 按塔伤害解锁 → 迁移时撤销（B.0.2 M13）
# 瘦身保留局（v6 MJ3）：只留比分、10 人 KDA、六维名次与称号（约 2 KB）
SLIM_GAME_KEEP = ("id", "t", "mode", "len", "win", "no_vision", "party_titles", "teams", "v", "score")
SLIM_TEAM_KEEP = ("team", "mine", "win", "kills", "players")
SLIM_PLAYER_KEEP = ("name", "champion", "cid", "me", "party", "mvp", "title", "hidden", "k", "d", "a", "ranks")
# 2.0.1 的 st["champ"][名字] 里语义与 B.14 相同的键（B.14 的 deathless 条件不同，不带过来）；damage → dmg
LEGACY_CHAMP = {"games": "games", "wins": "wins", "kills": "kills", "mvps": "mvps", "quadras": "quadras",
                "pentas": "pentas", "damage": "dmg", "dmg": "dmg"}
MATE_CHAMP = ("games", "wins", "kills", "dmg", "mvps", "pentas")    # 队友：只够 2.0.1 的 8 个 per_champ 用
BAK_NAME = "hall_of_fame.2_0_1.bak.json"
ME_PENDING = "k:"                 # 第一局之前就有 META 解锁时"我"的占位键（第一局并进真正的键；P4d）


def _ach_rec(t, game) -> dict:
    """B.0.13：成就首次记录只存 {t, game}（game 0 = 非对局解锁）。"""
    return {"t": int(t or 0), "game": int(game or 0)}


def _slim_rec(v) -> dict:
    v = v if isinstance(v, dict) else {}
    first = v.get("first") if isinstance(v.get("first"), dict) else {}
    return _ach_rec(v.get("t", 0), v.get("game", first.get("game", 0)))


def _is_name_key(key: str, st: dict) -> bool:
    """2.0.1 的 players 键是 puuid，没有 puuid 时是名字。"""
    return str(key) == str(st.get("name", ""))


def _hx_pid(key: str, st: dict) -> str:
    """与 ach_hidden._pid 同一写法：有 puuid → friends.pid(puuid)；否则 "k:" + 名字。puuid 不写进 hx。"""
    from .friends import pid as _pid
    return f"k:{key}" if _is_name_key(key, st) else _pid(key)


def champ_rules(champs, cid: int) -> list:
    """我在某个英雄上的 24 条：(id, 计数项, 门槛, 第二条件 (计数项, 门槛) | None, 需要拆封)。不依赖英雄目录里有没有这个 cid。"""
    from . import achgen as A
    out = [(f"{b}@{cid}", g[2], g[3], None, False) for b, g in A.GENERIC_BY_BASE.items()]
    sig = champs.signature(cid)
    out.append((f"cs_sig@{cid}", A.SLOT_COUNTER[sig["slot"]], int(sig["need"]),
                ("flash", int(sig["flash"])) if sig.get("flash") else None, True))
    out.append((f"cs_feat@{cid}", "feat", 5, None, True))
    out.append((f"cs_secret@{cid}", "secret", 1, None, True))
    return out


class HallOfFame:
    """hall_of_fame.json。"我"跑 2.0.2 全部成就与计数；队友（tracked 但非 me）只跑 2.0.1 的 149 个与旧 COUNTERS（B.0.13）。"""

    def __init__(self, path: str, champs=None, friends_path: str | None = None):
        from . import champs as C
        self.path = path
        self.friends_path = friends_path or os.path.join(os.path.dirname(os.path.abspath(path)), "friends.json")
        self.lock = threading.Lock()
        self.meta_ctx = lambda: {}          # P4d：返回 {"coins": Coins.meta_view(), "friends": …, "friend_views": …}
        self.backfill: list = []            # 2.0.1 迁移时补解锁的条目（coins.welcome 的格式，P4d）
        self.upgraded = False               # 这次加载是不是 2.0.1 存档升级（且至少 1 局）
        self._set_cat(champs if champs is not None else C.Catalog(()))
        self._frozen = False                # 读不懂的原文件没能挪开：这次运行不写盘，绝不覆盖它
        exists = os.path.exists(path)
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
            if not isinstance(self.data, dict):
                raise ValueError("bad hall_of_fame.json")
        except FileNotFoundError:
            self.data = {}
        except OSError:                     # 打不开（被占用、没权限）：内容可能是好的，不挪也不写，这次运行按空记录
            self.data = {}
            self._frozen = True
            log.error("针织成就记录打不开：这次运行不保存针织成就，原文件保持不动", exc_info=True)
        except Exception:
            self.data = {}
            if exists:
                self._set_aside_corrupt()
        for k in ("games", "hidden", "party", "players", "titles", "detail"):
            self.data.setdefault(k, [] if k == "games" else {})
        dirty = False
        if int(self.data.get("v", 1) or 1) < HOF_V:
            if exists and self.data["players"]:
                self._backup()
                self._migrate()
            self.data["v"] = HOF_V
            dirty = exists
        me = self._me()
        if me is not None and "hx" not in me:
            self._prefill_hx(me)
            dirty = True
        dirty = self._std_upgrade() or dirty
        if dirty:
            self._save()

    def _std_upgrade(self) -> bool:
        """主线 3 ①：难度标准加了新手首档（新 id，门槛更低）。老存档第一次加载时按现有计数补记一次，
        记进 data["std_pending"]，由 App.start() 一次发币（非对局解锁，一条流水），不算任何一局、不进 Discord。"""
        from . import ach_standard as S
        if int(self.data.get("std", 0) or 0) >= S.V:
            return False
        me = self._me()
        if me is None:                       # 还不知道是谁：不标记，等有了本人再补记，避免别处保存后永远跳过
            return False
        new = self._unlock_plain(me, int(time.time()), 0)
        if new:
            self.data["std_pending"] = list(self.data.get("std_pending") or []) + new
        self.data["std"] = S.V
        return True

    def std_pending(self) -> list:
        """难度标准升级时补记、还没发币的成就 id。"""
        with self.lock:
            return [a for a in self.data.get("std_pending") or [] if isinstance(a, str)]

    def claim_std(self) -> None:
        with self.lock:
            if self.data.pop("std_pending", None) is not None:
                self._save()

    # ---------------------------------------------------------------- 英雄目录
    def _set_cat(self, champs) -> None:
        from . import ach_hidden as H
        from . import achgen as A
        self.cat = A.build(champs)
        self._lvl: dict = {}                # 成就 id → 保留级别（_protected 的缓存）
        self._plain = [(e["id"], e["counter"], e["need"]) for e in self.cat.entries if e["scope"] != "champ"]
        self._secret = H.secret_rule(champs)
        _ACH["cat"] = self.cat

    def set_champs(self, champs) -> int:
        """连上 LCU 拿到英雄目录后调用（P4c 接线）：重建目录；把之前找不到 cid 的 2.0.1 英雄记录 / @名字 成就迁移成 @cid。
        返回这次迁移的条数。"""
        with self.lock:
            self._set_cat(champs)
            n = 0
            for st in self.data["players"].values():
                n += self._resolve_names(st)
            if n:
                self._save()
            return n

    def _cid_map(self, st: dict) -> dict:
        out = {}
        for name, rec in (st.get("champ") or {}).items():
            cid = int((rec or {}).get("cid", 0) or 0) or self.cat.champs.cid_of(name)
            if cid > 0:
                out[name] = cid
        return out

    def _resolve_names(self, st: dict) -> int:
        """@名字 → @cid（champs.migrate_ach_ids）；"我"的 2.0.1 英雄记录能找到 cid 的并进 champ_c。"""
        from . import champs as C
        names = self._cid_map(st)
        moved = 0
        if st.get("ach"):
            st["ach"], moved = C.migrate_ach_ids(st["ach"], names)
        if st.get("me"):
            legacy = st.get("champ") or {}
            cc = st.setdefault("champ_c", {})
            for name in [n for n in legacy if n in names]:
                dst = cc.setdefault(str(names[name]), {})
                for k, v in legacy.pop(name).items():
                    if k in LEGACY_CHAMP and isinstance(v, (int, float)):
                        dst[LEGACY_CHAMP[k]] = dst.get(LEGACY_CHAMP[k], 0) + int(v)
                moved += 1
        return moved

    # ---------------------------------------------------------------- 2.0.1 → v2 迁移（只在首次加载时）
    def _set_aside_corrupt(self) -> None:
        """hall_of_fame.json 读不懂（截断、非 UTF-8、顶层不是对象……）：先把原文件改名成 hall_of_fame.json.corrupt-<时间>，
        再按空存档继续（2.4.0 压测 P-HOF：以前直接用空存档覆盖、不留备份）。改名失败就复制一份；复制也失败 → 这次运行不写盘，
        原文件原样留着。同一秒里出现多次时在名字后面加 -1、-2。"""
        base = f"{self.path}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
        dst, n = base, 0
        while os.path.exists(dst):
            n += 1
            dst = f"{base}-{n}"
        try:
            os.replace(self.path, dst)
            log.warning("针织成就记录读不懂：原文件已改名备份为 %s，按空记录继续", os.path.basename(dst))
            return
        except OSError:
            pass
        try:
            import shutil
            shutil.copy2(self.path, dst)
            log.warning("针织成就记录读不懂：改名失败，已复制备份为 %s，按空记录继续", os.path.basename(dst))
            return
        except OSError:
            pass
        self._frozen = True
        log.error("针织成就记录读不懂，且无法备份：这次运行不保存针织成就，原文件保持不动")

    def _backup(self) -> None:
        dst = os.path.join(os.path.dirname(os.path.abspath(self.path)), BAK_NAME)
        if os.path.exists(dst):
            return
        try:
            import shutil
            shutil.copyfile(self.path, dst)
        except OSError:
            log.warning("备份 2.0.1 针织成就记录失败", exc_info=True)

    def _migrate(self) -> None:
        """B.0.2 turrets 撤销、B.0.13 瘦身（first 只留 {t, game}、英雄只留 15 键）、B.14.0 @名字 → @cid；
        然后对"我"补一次解锁（backfill，给 P4d 的老裁缝礼包），再预填 hx.met（gate P4b 条件 1）。"""
        d = self.data
        for gid, g in list(d["detail"].items()):
            if isinstance(g, dict):
                g.pop("thread", None)
        for key, st in list(d["players"].items()):
            if not isinstance(st, dict):
                del d["players"][key]
                continue
            ach = {k: _slim_rec(v) for k, v in (st.get("ach") or {}).items()}
            bad = {k: ach.pop(k) for k in LEGACY_TURRETS if k in ach}
            if bad:
                st.setdefault("legacy_invalid", {}).update(bad)
            st["ach"] = ach
            champ = {}
            for name, rec in (st.get("champ") or {}).items():
                rec = rec if isinstance(rec, dict) else {}
                keep = {LEGACY_CHAMP[k]: int(v) for k, v in rec.items() if k in LEGACY_CHAMP and isinstance(v, (int, float))}
                if int(rec.get("cid", 0) or 0) > 0:
                    keep["cid"] = int(rec["cid"])
                champ[name] = keep
            st["champ"] = champ
            if not st.get("me"):
                for k in ("hx", "ax", "ax2", "kx", "hist", "champ_c", "days"):
                    st.pop(k, None)
                for name, rec in champ.items():
                    champ[name] = {k: v for k, v in rec.items() if k in MATE_CHAMP or k == "cid"}
            self._resolve_names(st)
        me = self._me()
        if me is None:
            return
        self.upgraded = int((me.get("counters") or {}).get("games", 0) or 0) >= 1
        now = int(time.time())
        new = self._unlock_me(me, now, 0, cids=[int(c) for c in (me.get("champ_c") or {})])
        self._apply_meta(me)
        new += self._unlock_plain(me, now, 0)
        self.backfill = [self.unlock_item(a) for a in new]
        if self.upgraded:                   # gate P4c 条件 3：补解锁列表落盘，welcome() 之前退出也不丢老裁缝礼包
            d["legacy"] = {"from": "2.0.1", "games": int((me.get("counters") or {}).get("games", 0) or 0),
                           "backfill": [dict(b) for b in self.backfill], "claimed": False}

    # ---------------------------------------------------------------- 老裁缝礼包（P4d，gate P4c 条件 3）
    def legacy_pending(self) -> list | None:
        """2.0.1 升级（≥ 1 局）且礼包还没领 → 补解锁条目列表（coins.welcome 的格式）；否则 None。"""
        with self.lock:
            lg = self.data.get("legacy")
            if not isinstance(lg, dict) or lg.get("claimed"):
                return None
            return [dict(b) for b in lg.get("backfill") or [] if isinstance(b, dict) and b.get("id")]

    def claim_legacy(self) -> None:
        """welcome() 成功以后（或 coins.json 已经领过）标记已领。"""
        with self.lock:
            lg = self.data.get("legacy")
            if isinstance(lg, dict) and not lg.get("claimed"):
                lg["claimed"] = True
                self._save()

    def ach_tiers(self) -> tuple[int, int, int]:
        """贷款额度的成就部分（E.6b，P4d）：我已解锁的成就按档 (白银, 黄金, 棱彩)，含隐藏，不含每好友里程碑。"""
        from . import achgen as A
        out = {A.SIL: 0, A.GLD: 0, A.PRM: 0}
        with self.lock:
            me = self._me() or {}
            for aid in me.get("ach") or {}:
                e = self._entry(aid)
                if e.get("kind") == "friend":
                    continue
                r = A.econ_rarity(e)        # 主线 3 ①：额度按原档位，改档位标签不动经济
                if r in out:
                    out[r] += 1
        return out[A.SIL], out[A.GLD], out[A.PRM]

    def _me(self) -> dict | None:
        return next((st for st in self.data["players"].values() if isinstance(st, dict) and st.get("me")), None)

    def _prefill_hx(self, me: dict) -> None:
        """gate P4b 条件 1：met = friends.json 的 pid ∪ 2.0.1 players 里所有非"我"的条目（puuid 只在内存里哈希）。
        超过 1000 个按 games 从多到少留；advance() 从列表头部丢旧的，所以 games 多的放后面。"""
        from . import ach_hidden as H
        score: dict = {}
        try:
            with open(self.friends_path, encoding="utf-8") as f:
                fr = (json.load(f) or {}).get("friends") or {}
            for pid_, row in (fr.items() if isinstance(fr, dict) else []):
                if pid_:
                    g = int((((row or {}).get("duo") or {}).get("games", 0)) or 0) if isinstance(row, dict) else 0
                    score[str(pid_)] = max(score.get(str(pid_), 0), g)
        except Exception:
            pass
        for key, st in self.data["players"].items():
            if not isinstance(st, dict) or st.get("me"):
                continue
            x = _hx_pid(key, st)
            if x:
                score[x] = max(score.get(x, 0), int((st.get("counters") or {}).get("games", 0) or 0))
        met = sorted(score, key=lambda k: (score[k], k))[-H.HX_MET_MAX:]
        me["hx"] = {"met": met}

    # ---------------------------------------------------------------- 解锁
    def _entry(self, aid: str) -> dict:
        """成就元数据（kind / rarity / hidden）；目录里没有的 @cid 实例按模板，2.0.1 @名字按旧表。"""
        from . import achgen as A
        e = self.cat.get(aid)
        if e is not None:
            return e
        base, _sep, _who = aid.partition("@")
        g = A.GENERIC_BY_BASE.get(base)
        if g is not None:                   # 显示档位按难度标准（主线 3 ①），发币 / 额度按原档位 rarity0
            from . import ach_standard as S
            return {"id": aid, "kind": "champion", "rarity": S.CHAMP_RELABEL.get(base, g[1]), "rarity0": g[1], "hidden": False}
        if base in ("cs_sig", "cs_feat", A.EGG):
            return {"id": aid, "kind": "champion", "rarity": A.PRM if base == A.EGG else A.GLD, "hidden": base == A.EGG}
        return {"id": aid, "kind": A.kind_of(T.ACH_CAT.get(base, "")), "rarity": T.rarity(base), "hidden": False}

    def unlock_item(self, aid: str) -> dict:
        from . import achgen as A
        return A.unlock_item(self._entry(aid))

    def _unlock_plain(self, st: dict, t: int, game: int) -> list:
        got = st.setdefault("ach", {})
        c = st.get("counters") or {}
        new = []
        for aid, counter, need in self._plain:
            if aid not in got and c.get(counter, 0) >= need:
                got[aid] = _ach_rec(t, game)
                new.append(aid)
        return new

    def _unlock_champ(self, st: dict, cid: int, t: int, game: int) -> list:
        from . import achgen as A
        got = st.setdefault("ach", {})
        cc = (st.get("champ_c") or {}).get(str(cid)) or {}
        new = []
        for aid, counter, need, also, gated in champ_rules(self.cat.champs, cid):
            if aid in got or cc.get(counter, 0) < need:
                continue
            if also and cc.get(also[0], 0) < also[1]:
                continue
            if gated and not A.opened(got, cid):
                continue
            got[aid] = _ach_rec(t, game)
            new.append(aid)
        return new

    def _unlock_me(self, st: dict, t: int, game: int, cids=()) -> list:
        new = self._unlock_plain(st, t, game)
        for cid in cids:
            if cid > 0:
                new += self._unlock_champ(st, cid, t, game)
        return new

    def _apply_meta(self, st: dict, ctx: dict | None = None) -> None:
        from . import achgen as A
        ctx = dict(ctx or {})
        ctx.setdefault("champs", self.cat.champs)
        c = st.setdefault("counters", {})
        try:
            vals = A.meta(st, ctx)
        except Exception:
            log.debug("META 计数出错", exc_info=True)
            return
        for k, v in vals.items():
            if v > c.get(k, 0):
                c[k] = v

    def check_meta(self, ctx: dict | None = None, game: int = 0) -> list:
        """B.0.3：对局后、币事件后都要跑（P4d 接线）。返回新解锁的 id（first.game = 0 → 非对局解锁）。"""
        with self.lock:
            me = self._me()
            st = me if me is not None else {"name": "", "me": True, "counters": {}, "ach": {}}
            new = self._meta_pass(st, ctx if ctx is not None else self._ctx(), int(time.time()), game)
            if new:
                if me is None:              # 还没打过对局（新安装）：先挂在占位键下，第一局时并进"我"的条目（P4d）
                    self.data["players"][ME_PENDING] = st
                self._save()
            return new

    def _ctx(self) -> dict:
        try:
            return dict(self.meta_ctx() or {})
        except Exception:
            log.debug("meta_ctx 出错", exc_info=True)
            return {}

    def _meta_pass(self, st: dict, ctx: dict, t: int, game: int) -> list:
        new = []
        for _ in range(3):                  # ach_found 依赖已解锁数：解锁后再算一次
            self._apply_meta(st, ctx)
            more = self._unlock_plain(st, t, game)
            new += more
            if not more:
                break
        return new

    # ---------------------------------------------------------------- 记一局
    def seen(self, game_id: int) -> bool:
        return bool(game_id) and game_id in self.data["games"]

    def record(self, rep: Report) -> None:
        """更新名人堂：隐藏称号 / 组队称号的首次记录和次数，玩家累计数据和成就。"""
        if rep.sample:
            return
        with self.lock:
            if self.seen(rep.game_id):
                return
            if rep.game_id:
                self.data["games"] = (self.data["games"] + [rep.game_id])[-1000:]
            d = self.data
            for p in rep.players:
                if not p.tracked:
                    continue
                d["titles"][p.title] = d["titles"].get(p.title, 0) + 1
                for h in p.hidden:
                    e = d["hidden"].get(h)
                    if not e:
                        d["hidden"][h] = {"first": {**_record(p, rep), "key": p.key}, "count": 1}
                        p.new_hidden.append(h)
                    else:
                        e["count"] = e.get("count", 0) + 1
            for tid in rep.party_titles:
                e = d["party"].get(tid)
                if not e:
                    d["party"][tid] = {"first": {"t": int(time.time()), "game": rep.game_id, "mode": rep.mode,
                                                 "win": rep.win, "len": round(rep.length),
                                                 "members": [_record(p, rep) for p in rep.party]}, "count": 1}
                    rep.new_party.append(tid)
                else:
                    e["count"] = e.get("count", 0) + 1
            for p in rep.players:
                if p.tracked:
                    if p.me:
                        self._player_me(p, rep)
                    else:
                        self._player_mate(p, rep)
            if rep.game_id:
                d["detail"][str(rep.game_id)] = game_detail(rep)
                self._prune()
            self._save()

    def _player_base(self, p: PlayerLine, rep: Report, st: dict) -> dict:
        """所有被记录的玩家都跑：2.0.1 的 COUNTERS、连胜连败、隐藏 / 组队称号收集。"""
        st["name"], st["me"] = p.name, bool(st.get("me") or p.me)
        c = st.setdefault("counters", {})
        g = rep.ctx
        for k, fn in T.COUNTERS.items():
            try:
                v = fn(p, g)
            except Exception:
                log.debug("成就计数 %s 出错", k, exc_info=True)
                continue
            if v:
                c[k] = c.get(k, 0) + v
        if p.win:
            c["cur_win_streak"], c["cur_lose_streak"] = c.get("cur_win_streak", 0) + 1, 0
        else:
            c["cur_win_streak"], c["cur_lose_streak"] = 0, c.get("cur_lose_streak", 0) + 1
        c["best_win_streak"] = max(c.get("best_win_streak", 0), c["cur_win_streak"])
        c["best_lose_streak"] = max(c.get("best_lose_streak", 0), c["cur_lose_streak"])
        seen = set(st.get("hidden_seen") or []) | set(p.hidden)
        st["hidden_seen"] = sorted(seen)
        c["hidden_titles"] = len(seen)
        if p.party:
            pseen = set(st.get("party_seen") or []) | set(rep.party_titles)
            st["party_seen"] = sorted(pseen)
            c["party_titles"] = len(pseen)
        return c

    def _player_mate(self, p: PlayerLine, rep: Report) -> None:
        """队友：只有 2.0.1 的 149 个成就（per_champ 按英雄名存、id 用 @cid）。不存 hx / hist / champ_c。"""
        st = self.data["players"].setdefault(p.key, {})
        c = self._player_base(p, rep, st)
        champ = st.setdefault("champ", {}).setdefault(p.champion, {})
        if p.champion_id > 0:
            champ["cid"] = p.champion_id
        for k, v in (("games", 1), ("wins", int(p.win)), ("kills", p.kills), ("dmg", round(p.damage)),
                     ("mvps", int(p.mvp)), ("pentas", p.pentas)):
            if v:
                champ[k] = champ.get(k, 0) + v
        c["champs"] = len(st["champ"])
        ach = st.setdefault("ach", {})
        t = int(time.time())
        for aid, _icon, _zh, _en, counter, need, per_champ, *_ in T.ACHIEVEMENTS:
            if per_champ:
                ck = LEGACY_CHAMP.get(counter, counter)
                for ch, cc in st["champ"].items():
                    who = cc.get("cid") or ch
                    key = f"{aid}@{who}"
                    if cc.get(ck, 0) >= need and key not in ach:
                        ach[key] = _ach_rec(t, rep.game_id)
                        if ch == p.champion:
                            p.unlocked.append(key)
            elif c.get(counter, 0) >= need and aid not in ach:
                ach[aid] = _ach_rec(t, rep.game_id)
                p.unlocked.append(aid)

    def _player_me(self, p: PlayerLine, rep: Report) -> None:
        """"我"：gate P4b 条件 3 的顺序——先用本局之前的 st 跑 per_game / champ_counts（连胜连败、champ_c、hist、hx 都还没动），
        再写回计数、hist 追加 B.0.4 字段 + hist_fields()，最后 hx = advance()；然后 META 与解锁。"""
        from . import ach_hidden as H
        from . import achgen as A
        players = self.data["players"]
        if p.key not in players and ME_PENDING in players:      # 第一局之前的 META 解锁（P4d）并进"我"
            players[p.key] = players.pop(ME_PENDING)
        st = players.setdefault(p.key, {})
        st["me"] = True
        if "hx" not in st:
            self._prefill_hx(st)
        g = rep.ctx
        cid = int(p.champion_id or 0)
        legacy = st.get("champ") or {}
        if cid > 0 and p.champion in legacy:          # 2.0.1 记录找不到 cid、这局看到了 → 先并进 champ_c（gate P4b 条件 2）
            from . import champs as C
            dst = st.setdefault("champ_c", {}).setdefault(str(cid), {})
            for k, v in legacy.pop(p.champion).items():
                if k in LEGACY_CHAMP and isinstance(v, (int, float)):
                    dst[LEGACY_CHAMP[k]] = dst.get(LEGACY_CHAMP[k], 0) + int(v)
            st["ach"], _n = C.migrate_ach_ids(st.get("ach") or {}, {p.champion: cid})
        try:
            inc = A.per_game(p, g, st)
        except Exception:
            log.warning("2.0.2 成就计数出错", exc_info=True)
            inc = {}
        cc_inc = {}
        if cid > 0:
            try:
                cc_inc = A.champ_counts(p, g, st, self.cat.champs, secret_rule=self._secret)
            except Exception:
                log.warning("英雄成就计数出错", exc_info=True)
        try:
            hist_x = H.hist_fields(p, g)
        except Exception:
            hist_x = {}
        # ---- 写回
        c = self._player_base(p, rep, st)
        for k, v in inc.items():
            c[k] = c.get(k, 0) + v
        champ_c = st.setdefault("champ_c", {})
        if cid > 0:
            cc = champ_c.setdefault(str(cid), {})
            for k, v in cc_inc.items():
                cc[k] = cc.get(k, 0) + v
        c["champs"] = len(champ_c) + len(st.get("champ") or {})
        end = T.end_t(g)
        day = T.day_of(end)
        hist = list(st.get("hist") or [])
        hist.append({"t": int(end), "day": day, "champ": p.champion, "cid": cid, "win": bool(p.win), "d": p.deaths,
                     "pentas": p.pentas, "mvp": bool(p.mvp), "role": p.pos, **hist_x})
        st["hist"] = hist[-HIST_MAX:]
        days = dict(st.get("days") or {})
        days[day] = int(days.get(day, 0) or 0) + 1
        st["days"] = {k: days[k] for k in sorted(days)[-DAYS_KEEP:]}
        st.setdefault("since", int(end))
        if p.win:
            if p.pos:
                rw = st.setdefault("role_wins", {})
                rw[p.pos] = rw.get(p.pos, 0) + 1
            cw = set(st.get("champ_wins_set") or [])
            cw.add(cid if cid > 0 else p.champion)
            st["champ_wins_set"] = sorted(cw, key=str)
        if rep.mode:
            st["modes_seen"] = sorted(set(st.get("modes_seen") or []) | {rep.mode})
        if T.party_size(p, g):
            pd = set(st.get("party_days") or []) | {day}
            st["party_days"] = sorted(pd)[-PARTY_DAYS_KEEP:]
        try:
            st["hx"] = H.advance(st, p, g)
        except Exception:
            log.warning("hx 状态更新出错", exc_info=True)
        try:                                          # 主线 3 ④a：大乱斗连胜 / 用过和赢过的英雄（ach_expand）
            from . import ach_expand as X
            st["ax"] = X.advance(st, p, g)
        except Exception:
            log.warning("ax 状态更新出错", exc_info=True)
        try:                                          # 主线 3 ④b：排位连胜 / 当天战绩、连续被对线单杀、上一局队内垫底（ach_expand2）
            from . import ach_expand2 as X2
            st["ax2"] = X2.advance(st, p, g)
        except Exception:
            log.warning("ax2 状态更新出错", exc_info=True)
        try:                                          # 主线 3 ④c：海克斯大乱斗每季每个海克斯的选取 / 胜场（ach_expand3；④c-2 的图鉴从这里来）
            from . import ach_expand3 as X3
            st["kx"] = X3.advance(st, p, g)
        except Exception:
            log.warning("kx 状态更新出错", exc_info=True)
        # ---- 解锁（本局的 first = {t, game}）
        t = int(time.time())
        new = self._unlock_me(st, t, rep.game_id, cids=[cid])
        new += self._meta_pass(st, self._ctx(), t, rep.game_id)
        p.unlocked.extend(new)

    # ---------------------------------------------------------------- 存储预算（B.0.13）
    def _protected(self) -> dict:
        """被首次记录引用的局 → 2 = 永不丢（棱彩 / 隐藏成就、隐藏称号、棱彩组队称号），1 = 超上限时可丢（黄金成就、其他组队称号）。
        白银成就不保留引用局。"""
        from . import achgen as A
        out: dict = {}

        def mark(gid, lvl):
            gid = str(gid or "")
            if gid and gid != "0" and out.get(gid, 0) < lvl:
                out[gid] = lvl
        for e in self.data["hidden"].values():
            mark((e.get("first") or {}).get("game"), 2)
        for tid, e in self.data["party"].items():
            mark((e.get("first") or {}).get("game"), 2 if T.PARTY_RARITY.get(tid) == A.PRM else 1)
        lvl = self._lvl
        for st in self.data["players"].values():
            for aid, v in (st.get("ach") or {}).items():
                x = lvl.get(aid)
                if x is None:
                    e = self._entry(aid)
                    x = lvl[aid] = 2 if (e["hidden"] or e["rarity"] == A.PRM) else 1 if e["rarity"] == A.GLD else 0
                if x:
                    mark((v or {}).get("game"), x)
        return out

    @staticmethod
    def _slim(g: dict) -> None:
        """原地瘦身：去掉 kill_tl / events / thread / obj / bets 等，每人只留 KDA、名次、称号（v6 MJ3）。"""
        if g.get("slim"):
            return
        for k in [k for k in g if k not in SLIM_GAME_KEEP]:
            del g[k]
        for t in g.get("teams") or []:
            for k in [k for k in t if k not in SLIM_TEAM_KEEP]:
                del t[k]
            t["players"] = [{k: q[k] for k in SLIM_PLAYER_KEEP if k in q} for q in t.get("players") or []]
        g["slim"] = True

    def _prune(self, keep: int = DETAIL_KEEP, kept_max: int = KEPT_MAX) -> None:
        """最近 keep 局保留完整 game_detail；更早的只留被首次记录引用的局，并瘦身（去掉 kill_tl / events / items / casts / summ）；
        瘦身保留局超过 kept_max 时（真正的硬上限，Amendment 7 / gate P4c 条件 2）：先按时间丢最旧的可丢引用
        （黄金成就 / 非棱彩组队称号），仍超过时再按时间丢最旧的棱彩 / 隐藏引用（ach_get 显示 pruned:true）。"""
        det = self.data["detail"]
        order = sorted(det, key=lambda gid: (det[gid].get("t", 0) if isinstance(det[gid], dict) else 0, gid), reverse=True)
        if len(order) <= keep:
            return
        prot = self._protected()
        old = []
        for gid in order[keep:]:
            if gid not in prot:
                del det[gid]
            else:
                self._slim(det[gid])
                old.append(gid)
        extra = len(old) - kept_max
        for lvl in (1, 2):                      # 先丢可丢的，再丢棱彩 / 隐藏；同一级里最旧的先丢
            for gid in reversed(old):
                if extra <= 0:
                    return
                if prot[gid] == lvl and gid in det:
                    del det[gid]
                    extra -= 1

    def game(self, game_id) -> dict | None:
        """`hof_game`：引用局的 detail 原样返回（瘦身局带 `"slim": true`，UI 只画名字 / 英雄 / KDA）；找不到 → None。"""
        g = self.data["detail"].get(str(game_id))
        return g if isinstance(g, dict) else None

    def _save(self):
        if self._frozen:
            return
        tmp = self.path + ".tmp"
        try:
            text = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))     # 去缩进（B.0.13）；dumps 走 C 编码器
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, self.path)
        except OSError:
            log.warning("保存针织成就记录失败", exc_info=True)

    def found(self) -> int:
        """名人堂里已收集的称号数（普通 18 个一开始就算）。"""
        return len(T.TITLES) + len(self.data["hidden"])

    # ---- P6：组排用（E.4 好友资料、我的总胜率、外部计数项）----
    def win_rate(self) -> float:
        """我的总胜率（亲和度的 wr_me，E.5）；没打过对局按 0.5。"""
        with self.lock:
            c = (self._me() or {}).get("counters") or {}
            g = int(c.get("games", 0) or 0)
            return (int(c.get("wins", 0) or 0) / g) if g else 0.5

    def profile(self) -> dict:
        """E.4 `profile` 消息的成就 / 战绩部分（name / tag / ver / level / t 由 party.py 补）。只有"我"的数据，
        不含 puuid、欠款、Discord、文件路径。"""
        from . import achgen as A
        with self.lock:
            st = self._me_view()
            c = st.get("counters") or {}
            roles = {r: int(c.get(f"role_{r}", 0) or 0) for r in positions.VALID if int(c.get(f"role_{r}", 0) or 0) > 0}
            champs = []
            for cid, cc in (st.get("champ_c") or {}).items():
                if not isinstance(cc, dict) or not str(cid).lstrip("-").isdigit():
                    continue
                champs.append({"cid": int(cid), "name": self.cat.champs.name(int(cid)) if self.cat.champs else "",
                               "games": int(cc.get("games", 0) or 0), "wins": int(cc.get("wins", 0) or 0)})
            champs.sort(key=lambda x: (-x["games"], x["cid"]))
            summ = A.summary(self.cat, st)
            found = sum(k["found"] for k in summ["kinds"])
            total = sum(k["total"] for k in summ["kinds"])
            return {"games": int(c.get("games", 0) or 0), "wins": int(c.get("wins", 0) or 0),
                    "main_role": max(roles, key=lambda r: (roles[r], r)) if roles else "", "roles": roles,
                    "top_champs": champs[:5], "ach_found": found, "ach_total": total,
                    "titles_found": self.found(), "showcase": A.showcase(self.cat, st, 6)}

    def bump_external(self, key: str, n: int = 1) -> list:
        """外部计数项（titles.EXTERNAL，例 coin_allin：P6 在 take_stake 之后判定）+n，并解锁达到门槛的成就。
        返回新解锁的 id（调用方按 META 那样发币，first.game = 0）。"""
        if key not in T.EXTERNAL:
            raise KeyError(key)
        with self.lock:
            me = self._me()
            st = me if me is not None else self.data["players"].setdefault(
                ME_PENDING, {"name": "", "me": True, "counters": {}, "ach": {}})
            c = st.setdefault("counters", {})
            c[key] = int(c.get(key, 0) or 0) + int(n)
            new = self._unlock_plain(st, int(time.time()), 0)
            self._save()
            return new

    # ---- 接口（A.4 #18–#21；app.ach_api 包外壳）----
    def _me_view(self) -> dict:
        return self._me() or {}

    def ach_list(self, a: dict | None = None) -> dict:
        from . import achgen as A
        with self.lock:
            return A.query_list(self.cat, self._me_view(), a)

    def ach_champs(self, a: dict | None = None) -> dict:
        from . import achgen as A
        with self.lock:
            return A.query_champs(self.cat, self._me_view(), a)

    def ach_champ(self, cid) -> dict | None:
        from . import achgen as A
        with self.lock:
            return A.query_champ(self.cat, self._me_view(), cid)

    def aug_codex(self, a: dict | None = None) -> dict:
        """④c-2 海克斯图鉴（ach_expand3.codex）：{season, rarity, offset, limit}。"""
        from . import ach_expand3 as X3
        a = a or {}
        with self.lock:
            return X3.codex(self._me_view(), a.get("season"), a.get("rarity"), a.get("offset", 0),
                            a.get("limit", X3.CODEX_PAGE))

    def ach_get(self, aid) -> dict | None:
        from . import achgen as A
        with self.lock:
            return A.query_get(self.cat, self._me_view(), aid, self.data["detail"])

    # ---- 给界面用（A.4 #10 v3 瘦身）----
    @staticmethod
    def _title_first(first: dict) -> dict:
        """hidden[].first 输出时 key（puuid）→ pid（名字键 → "k:名字"）；只改输出，存储不改。"""
        out = dict(first or {})
        k = out.get("key")
        if k:
            from .friends import pid as _pid
            out["key"] = k if str(k).startswith("k:") else f"k:{k}" if k == out.get("name") else _pid(k)
        return out

    def to_json(self) -> dict:
        from . import achgen as A
        with self.lock:
            return self._to_json(A)

    def _to_json(self, A) -> dict:
        d = self.data
        titles = [{"id": t[0], "icon": t[1], "zh": t[2], "en": t[3], "dzh": t[4], "den": t[5],
                   "count": d["titles"].get(t[0], 0)} for t in T.TITLES]

        def entry(tid, icon, zh, en, dzh, den, e, kind):
            cat = T.CATEGORY.get(tid, "")
            base = {"id": tid, "kind": kind, "rarity": T.rarity(tid), "cat": cat,
                    "catzh": T.CATEGORY_NAMES.get(cat, ("", ""))[0], "caten": T.CATEGORY_NAMES.get(cat, ("", ""))[1],
                    "unlocked": bool(e), "count": e.get("count", 0) if e else 0}
            if e:
                base.update({"icon": icon, "zh": zh, "en": en, "dzh": dzh, "den": den,
                             "first": self._title_first(e["first"]) if kind == "hidden" else e["first"]})
            return base
        # B.0.9：隐藏称号没触发过的不返回（也没有 hidden_total）
        hidden = [entry(*t[:6], d["hidden"][t[0]], "hidden") for t in T.HIDDEN if t[0] in d["hidden"]]
        party = [entry(*t[:6], d["party"].get(t[0]), "party") for t in T.PARTY]
        players = []
        me_st = None
        for key, st in d["players"].items():
            if key == ME_PENDING:          # 第一局之前的 META 占位条目不输出（gate P4d 条件 3）
                continue
            c = st.get("counters", {})
            players.append({"key": _hx_pid(key, st) if not str(key).startswith("k:") else key, "name": st.get("name", "?"),
                            "me": bool(st.get("me")), "games": c.get("games", 0), "wins": c.get("wins", 0)})
            if st.get("me"):
                me_st = st
        players.sort(key=lambda p: (not p["me"], -p["games"]))
        recent = [h for h in hidden + party if h["unlocked"]]
        if me_st is not None:
            # 最近解锁的成就（最多 12 个）：first 是存的 {t, game}，详情由 ach_get 现拼（#21）
            c = me_st.get("counters") or {}
            n_ach = 0
            for aid, rec in sorted((me_st.get("ach") or {}).items(), key=lambda kv: -int((kv[1] or {}).get("t", 0) or 0)):
                if n_ach >= 12:
                    break
                e = self.cat.get(aid)
                if e is None:
                    continue
                if e.get("scope") == "champ":
                    n = ((me_st.get("champ_c") or {}).get(str(e.get("cid", 0))) or {}).get(e["counter"], 0)
                else:
                    n = c.get(e["counter"], 0)
                rec = rec or {}
                recent.append({"id": aid, "kind": "ach", "family": e["family"], "rarity": e["rarity"], "cat": e["cat"],
                               "hidden": e["hidden"], "zh": e["zh"], "en": e["en"], "dzh": e["dzh"], "den": e["den"],
                               "cid": int(e.get("cid", 0) or 0), "count": max(int(n or 0), e["need"]), "need": e["need"],
                               "unlocked": True, "t": int(rec.get("t", 0) or 0), "owner": me_st.get("name", ""),
                               "first": {"t": int(rec.get("t", 0) or 0), "game": int(rec.get("game", 0) or 0)}})
                n_ach += 1
        recent.sort(key=lambda h: -((h.get("first") or {}).get("t") or 0))
        # A.4 #10 v3：旧窗口兼容字段（players[].achievements、ach_found / ach_total、party_found / party_total、
        # 顶层 games / wins、hidden_total）已在 M4 删除；modes 仍给回顾页查模式名（recap.js HOFv().modes）
        return {"titles": titles, "hidden": hidden, "hidden_found": len(hidden), "party": party, "players": players,
                "recent": recent[:12], "ach": A.summary(self.cat, me_st or {}), "modes": MODE_NAMES}


_ACH: dict = {"cat": None}            # 当前英雄目录对应的成就目录（Discord 成就行取名字用；HallOfFame 设置）


# ---------- Discord ----------
RARITY_TAG = {"zh": {"prism": "🌈 棱彩", "gold": "🥇 黄金", "silver": "🥈 白银"},       # v3（E.8 / B.0.12）三档
              "en": {"prism": "🌈 Prismatic", "gold": "🥇 Gold", "silver": "🥈 Silver"}}
DTEXT = {
    "zh": {"brand": "SEAMSTRESS · 赛后战报", "len": "时长", "kills": "人头", "gold": "经济", "mvp": "👑 本场 MVP",
           "top_dmg": "🔥 最高输出", "top_tank": "🛡️ 最高承伤", "team": "我方阵容", "enemy": "敌方阵容", "hl": "✨ 本局高光",
           "party": "👥 组排称号", "ach": "🎖️ 成就解锁", "ach_sum": "本局 {n} 个", "hof": "针织成就 · 已解锁 {n}", "me": "（我）", "new": "`✦ 首次解锁`", "cm_q": "「{s}」",
           "sample": "测试消息，使用示例数据。", "dmg": "伤害", "taken": "承伤", "heal": "治疗",
           "six": "八维", "best": "最高", "enemy_tag": "（敌）", "hidden": "隐藏称号", "ach_title": "本局成就 · {n}",
           # 报告反馈 1218：「全场 N 人」→「全场排名」（所有模式同名、不带人数）；粗体 = 发送者所在一方；图下署名（-# 小字）
           "board_title": "全场排名", "bold_is": "**粗体** = {name} 所在一方", "sent_by": "由 {name} 的 Seamstress 发出",
           "remake": "重开", "place": "第 {n} 名", "afk": "挂机", "remake_line": "重开局（不到 5 分钟），本局不计评分。",
           "extra": "押注",
           "total": "总分", "rank": "📊 对局平均段位", "board": "📋 全场评分排名", "ach_last": "🎖️ 本局成就（收起）",
           # E.8：SS币 / 名人堂 / 单挑
           "coins": "💰 SS币押注", "mk": {"dmg": "🔥 输出最高", "tank": "🛡️ 承伤最高", "both": "👑 双冠"},
           "no_bets": "无人押注", "no_winner": "无人押中，全部退还", "all_right": "全员押中，全部退还",
           "void0": "最高值为 0，作废并退还", "void_all": "本局不结算，全部退还", "fee": "手续费回收 {n} 🪙",
           "fame": "🎖️ 名人堂：", "q": "「{t}」", "duel": "⚔️ 名人堂单挑「{t}」",
           "duel_win": "{w} 胜 · 八维名次和 {a} vs {b}", "duel_coin": " · +{n} 🪙", "duel_fee": "（手续费 −{f}）",
           "duel_solo": "{w} 保有 · 对手不在本局，不转移 SS币",
           "duel_note": "今日「{t}」归 {w}；{l} 可更换称号或押 {x} 🪙 重赛",
           "duel_note0": "今日「{t}」归 {w}；{l} 可更换称号或重赛（不押注）",
           "duel_void": "⚔️ 名人堂单挑「{t}」作废（{why}）· 押注已退还",
           "why": {"early": "提前投降", "mode": "本模式不开盘", "absent": "单挑者都不在本局", "": "未锁定"}},
    "en": {"brand": "SEAMSTRESS · POST-GAME", "len": "Time", "kills": "Kills", "gold": "Gold", "mvp": "👑 MVP",
           "top_dmg": "🔥 Top damage", "top_tank": "🛡️ Most damage taken", "team": "Your team", "enemy": "Enemy team", "hl": "✨ Highlights",
           "party": "👥 Party titles", "ach": "🎖️ Achievements", "ach_sum": "{n} this game", "hof": "Stitchwork · {n} unlocked", "me": " (me)", "new": "`✦ NEW`", "cm_q": "“{s}”",
           "sample": "Test message with sample data.", "dmg": "dmg", "taken": "taken", "heal": "heal",
           "six": "Ratings", "best": "Best", "enemy_tag": " (opp)", "hidden": "Hidden titles", "ach_title": "Achievements · {n}",
           "board_title": "Full ranking", "bold_is": "**Bold** = {name}'s team", "sent_by": "Sent from {name}'s Seamstress",
           "remake": "Remake", "place": "Place {n}", "afk": "AFK", "remake_line": "Remake (under 5 minutes): no ratings this game.",
           "extra": "Bets",
           "total": "Total", "rank": "📊 Average lobby rank", "board": "📋 Lobby rating ranking", "ach_last": "🎖️ Achievements",
           "coins": "💰 SS coin bets", "mk": {"dmg": "🔥 Top damage", "tank": "🛡️ Most damage taken", "both": "👑 Double crown"},
           "no_bets": "no bets", "no_winner": "nobody called it, all refunded", "all_right": "everyone called it, all refunded",
           "void0": "top value was 0, void and refunded", "void_all": "no contest this game, all refunded",
           "fee": "{n} 🪙 in fees",
           "fame": "🎖️ Hall of Fame: ", "q": " \"{t}\"", "duel": "⚔️ Hall of Fame duel \"{t}\"",
           "duel_win": "{w} wins · rating rank sum {a} vs {b}", "duel_coin": " · +{n} 🪙", "duel_fee": " (fee −{f})",
           "duel_solo": "{w} holds it · opponent not in this game, no SS coins moved",
           "duel_note": "Today \"{t}\" belongs to {w}; {l} can switch titles or stake {x} 🪙 for a rematch",
           "duel_note0": "Today \"{t}\" belongs to {w}; {l} can switch titles or rematch (no stake)",
           "duel_void": "⚔️ Hall of Fame duel \"{t}\" void ({why}) · stakes refunded",
           "why": {"early": "early surrender", "mode": "mode not eligible", "absent": "no duelist in this game",
                   "": "never locked"}},
}


def _fmt(n: float) -> str:
    return f"{int(round(n)):,}"


def _k(n: float) -> str:
    n = float(n or 0)
    return f"{n / 1000:.1f}k" if n >= 1000 else str(int(round(n)))


def _bar(v: float, top: float, width: int = 8) -> str:
    full = round(width * v / top) if top > 0 else 0
    return "▰" * full + "▱" * (width - full)


def btitle_text(p: PlayerLine, lang: str, bold: bool = False) -> str:
    """WS3：播报称号（broadcast.py）；没有（旧数据）时退回 2.0.2 的普通称号。"""
    from . import broadcast
    if p.btitle and broadcast.lookup(p.btitle) is not None:
        ic, name = broadcast.icon(p.btitle), broadcast.text(p.btitle, lang)
    else:
        t = T.TITLE_BY_ID.get(p.title, T.TITLE_BY_ID["vibes"])
        ic, name = t[1], t[2] if lang == "zh" else t[3]
    return f"{ic} **{name}**" if bold else f"{ic} {name}"


def title_plain(p: PlayerLine, lang: str) -> str:
    """本局称号的文字（不带图标；Discord 文字 / 下拉框用）。"""
    from . import broadcast
    t = broadcast.lookup(p.btitle) if p.btitle else None
    if t is not None:                                          # 直接取文字：图标（含 ▪ 这类不算 emoji 的符号）不进战报文字
        return (t.zh if lang == "zh" else t.en).strip()
    return no_emoji(btitle_text(p, lang)).strip()


def _ach_info(key: str, champ_name: str = "") -> dict:
    """Discord 成就行：zh / en 名字、说明、档位。`基础@cid` 用当前英雄目录里的本地化英雄名（B.14.1 / gate P1）；
    目录里没有这个 cid 时用本局里这个英雄的名字；2.0.1 的 `@名字` 照旧。"""
    from . import achgen as A
    cat = _ACH.get("cat")
    e = cat.get(key) if cat is not None else None
    if e is not None:
        return {"zh": e["zh"], "en": e["en"], "dzh": e["dzh"], "den": e["den"], "rarity": e["rarity"]}
    base, _sep, who = key.partition("@")
    champ = champ_name or (f"#{who}" if who.isdigit() else who)
    if cat is None:
        cat = A.build()
    e = cat.get(base)
    if e is not None:
        return {"zh": e["zh"], "en": e["en"], "dzh": e["dzh"], "den": e["den"], "rarity": e["rarity"]}
    g = A.GENERIC_BY_BASE.get(base)
    if g is not None and g[4] is not None:
        f = lambda s: s.replace("{champ}", champ)        # noqa: E731
        from . import ach_standard as S
        return {"zh": f(g[4]), "en": f(g[5]), "dzh": f(g[6]), "den": f(g[7]), "rarity": S.CHAMP_RELABEL.get(base, g[1])}
    a = T.ACH_BY_ID.get(base)
    if a is not None:
        return {"zh": a[2].format(champ=champ), "en": a[3].format(champ=champ), "dzh": a[7], "den": a[8],
                "rarity": T.rarity(base)}
    return {"zh": key, "en": key, "dzh": "", "den": "", "rarity": "silver"}


def _ach_name(key: str, lang: str, champ_name: str = "") -> str:
    a = _ach_info(key, champ_name)
    return a["zh"] if lang == "zh" else a["en"]


def _medal(r: int) -> str:
    return {1: "🥇", 2: "🥈", 3: "🥉"}.get(r, f"#{r}")


def _six_line(p: PlayerLine, mode: str, lang: str) -> str:
    """WS3：轴名 + 复合评分 + 名次（前三用奖牌）。"""
    if not p.ranks:
        return ""
    sep = " · "
    return sep.join(f"{six_label(k, mode, lang)} `{int((p.six or {}).get(k, 0))}` {_medal(p.ranks[k])}"
                    for k in SIX if p.ranks.get(k))


SIX_ICON = {"kda": "🎯", "dmg": "🔥", "tank": "🛡️", "farm": "🌾", "support": "🤝", "cc": "⛓️", "map": "🗺️",
            "survive": "🕰️", "vision": "👁️"}


def _best_raw(p: PlayerLine, k: str, rep: Report, nv: bool) -> str:
    """"各维度最高"格子：评分 + 这一维最有代表性的原始数值。"""
    raw = six_values(p, rep).get(k, 0)
    return f"{int((p.six or {}).get(k, 0))} · {_six_value(k, raw)}"


def _six_value(k: str, v) -> str:
    if k == "survive":
        return f"{int(v) // 60}:{int(v) % 60:02d}"
    if k == "support":
        return f"{round(float(v) * 100)}%"
    return f"{v:.1f}" if k == "kda" else _k(v) if k in ("dmg", "tank") else str(v)


def _pid_names(rep: Report) -> tuple[dict, dict]:
    """(pid → PlayerLine, pid → 名字)：本局所有人（pid 由 puuid 算，与压注 / 单挑同口径）。"""
    from . import bets
    by = {}
    for p in rep.players:
        k = bets.default_pid_of(p)
        if k:
            by[k] = p
    return by, {k: p.name for k, p in by.items()}


def _fame_name(tid: str, lang: str) -> str:
    from . import fame_catalog as FC
    t = FC.get(tid)
    return (t["zh"] if lang == "zh" else t["en"]) if t else tid


def _signed(n: int) -> str:
    return f"+{n}" if n > 0 else f"−{-n}" if n < 0 else "0"


def _coin_lines(rep: Report, lang: str, names: dict) -> list:
    """E.8 SS币段落：[(结果行, 明细行 | None)]，每盘一组；赢家数字是扣完手续费的到手数。"""
    from . import bets
    tx = DTEXT[lang]
    res = rep.bets or {}
    by_m = {m["id"]: m for m in res.get("markets") or []}
    out = []
    for m in bets.MARKETS:
        head = tx["mk"][m]
        mk = by_m.get(m)
        nm = lambda ln: names.get(ln["pid"]) or ln.get("name") or "?"     # noqa: E731
        if mk is None:
            out.append((f"{head} · {tx['no_bets']}", None))
            continue
        if mk.get("void"):
            why = tx["void0"] if bets.void_reason(rep, m) == "zero" else tx["void_all"]     # 与 bets.settle 同一判定
            out.append((f"{head} · {why}", None))
            continue
        if mk.get("refund"):
            out.append((f"{head} · {tx['no_winner'] if not mk.get('winners') else tx['all_right']}", None))
            continue
        win = set(mk.get("winners") or ())
        ws = [ln for ln in mk["lines"] if ln["pid"] in win]
        ls = [ln for ln in mk["lines"] if ln["pid"] not in win]
        first = f"{head} · " + " · ".join(f"{nm(ln)} ✓ {_signed(int(ln['delta']))}" for ln in ws)
        detail = "-# " + " · ".join(f"{nm(ln)} {_signed(int(ln['delta']))}" for ln in ls) if ls else None
        out.append((first, detail))
    return out


def _duel_blocks(rep: Report, lang: str, names: dict) -> list:
    """E.8 单挑：[(标题行, 结果行 | None, 小字行 | None)]；作废时只有一行。"""
    from . import bets, fame
    tx = DTEXT[lang]
    out = []
    for r in rep.duels or []:
        t = _fame_name(r.get("title", ""), lang)
        nm = lambda pid: names.get(pid, "?")                              # noqa: E731
        if r.get("void") or not r.get("winner"):
            why = ("early" if bets.early_surrender(rep) else "mode" if bets.mode_reason(rep.mode)
                   else "absent" if r.get("lines") else "")
            out.append((tx["duel_void"].format(t=t, why=tx["why"][why]), None, None))
            continue
        w = r["winner"]
        sc = r.get("scores") or {}
        line = next((ln for ln in r.get("lines") or [] if ln["pid"] == w), {"delta": 0, "fee": 0})
        if len(sc) < 2:
            out.append((f"**{tx['duel'].format(t=t)}**", tx["duel_solo"].format(w=nm(w)), None))
            continue
        losers = sorted((p for p in sc if p != w), key=lambda p: (sc[p][0], p))
        res = tx["duel_win"].format(w=nm(w), a=sc[w][0], b=" / ".join(str(sc[p][0]) for p in losers))
        if int(line.get("delta") or 0) > 0:
            res += tx["duel_coin"].format(n=int(line["delta"]))
            if int(line.get("fee") or 0):
                res += tx["duel_fee"].format(f=int(line["fee"]))
        top = max([int(x.get("stake") or 0) for x in r.get("lines") or [] if x["pid"] in sc] + [0])
        x = fame.rematch_cost(r.get("title", ""), {"pid": w, "stake": top})
        sep = TEXT[lang]["sep"]
        note = tx["duel_note" if x > 0 else "duel_note0"].format(t=t, w=nm(w), l=sep.join(nm(p) for p in losers), x=x)
        out.append((f"**{tx['duel'].format(t=t)}**", res, "-# " + note))
    return out


MD_RE = re.compile(r"([\\*_~`|>\[\]#()])")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF⌀-⏿☀-➿⬀-⯿️‍\U000E0020-\U000E007F]")
NAME_MAX = 16               # 文字里玩家名的显示上限（ui-spec §2.7-6）
ACCENT = {"win": 0x5A79B6, "lose": 0x7D879C, "none": 0x5B6378}     # --team-us / --silver-lo / --faint（charts.REPORT_STYLE 同值）


def md_escape(s) -> str:
    """玩家名 / 一句话进 Discord 文字之前转义 markdown（`**`、`_`、反引号、`#`、`[链接]`…），不让它改变排版（D20）。"""
    return MD_RE.sub(r"\\\1", str(s or "")).replace("://", ":​//")


def no_emoji(s) -> str:
    """我们自己写进 Discord 的文字不带 emoji（ui-spec §2.7-1）：删掉 emoji，收拾多出来的空格。"""
    s = EMOJI_RE.sub("", str(s or ""))
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"(?m)^(\*\*|-# |> )[ \t]+", r"\1", s)        # 行首的 emoji 删掉后不留 "** 标题**"（那样不会加粗）
    s = re.sub(r"([、，,]) (?=\S)", lambda m: m.group(1) + ("" if m.group(1) in "、，" else " "), s)
    return "\n".join(ln.strip() if ln.strip() else "" for ln in s.split("\n")).replace("** **", "")


def name_text(name) -> str:
    """文字里的玩家名：去掉 #TAG、截到 16 个字符加 …、转义 markdown。"""
    s = str(name or "").split("#")[0].strip() or "?"
    return md_escape(s if len(s) <= NAME_MAX else s[:NAME_MAX - 1] + "…")


def riot_id(p: PlayerLine) -> str:
    return name_text(p.name)


def score_text(p: PlayerLine, rep: Report) -> str:
    """显示用的评分（3.0–16.0，一位小数；换算只在 score8.disp）；未评分 / 挂机 → –。"""
    from . import score8
    return score8.disp_text(p.total) if rated(rep) and not getattr(p, "afk", False) else "–"


def accent(rep: Report) -> int:
    """消息左边的色条：胜 / 斗魂前一半 = --team-us，负 = --silver-lo，重开 = --faint。"""
    if (rep.score8 or {}).get("remake"):
        return ACCENT["none"]
    place = next((int(p.place or 0) for p in rep.players if p.me), 0) if rep.mode == "CHERRY" else 0
    good = (place and place <= max(1, len({(p.sub or p.team) for p in rep.players}) // 2)) or (not place and rep.win)
    return ACCENT["win" if good else "lose"]


def result_title(rep: Report, lang: str = "zh", bold: bool = False) -> str:
    """一行标题（整卡画不出来时的文字版 / 通知预览）：`胜利 · 排位单双 · 翡翠 IV · 31:30 · 人头 20 : 25`；重开 = `重开 · …`。
    和整卡页眉同一份数据（charts.head_from_report）。"""
    from . import charts
    lang = _lang(lang)
    head = charts.head_from_report(rep, lang)
    if (rep.score8 or {}).get("remake"):
        word = charts.TEXT[lang]["remake"]
        info = [queue_label(rep, lang), charts._clock(rep.length)]
    else:
        word = charts._result_word(head, lang)
        info = list(head.get("l1") or []) + ([] if head.get("profile") == "arena" else list(head.get("l2") or []))
    if lang == "en":
        word = word.title() if word.isalpha() else word
    return " · ".join([f"**{word}**" if bold else word] + [x for x in info if x])


def comment_of(p: PlayerLine, rep: Report, lang: str = "zh") -> str:
    """这名玩家的短评（commentary.assign 存在 rep.comments 里；整卡、App、语音播报读同一句）。没有 → ""。"""
    return str(((rep.comments or {}).get(_lang(lang)) or {}).get(p.key) or "")


def comments_setting(g: dict | None) -> bool:
    """设置 `discord_comments`（on / off；旧键 `discord_ai_line` 读到时按同值算）。"""
    g = g or {}
    v = g.get("discord_comments")
    if v in (None, ""):
        v = g.get("discord_ai_line", "on")
    return str(v or "on") != "off"


def comments_ready(rep: Report) -> bool:
    """短评已经到了（ok / partial），可以画。pending / failed / late → False。"""
    return str((rep.comments or {}).get("status") or "") in ("ok", "partial") or (
        "status" not in (rep.comments or {}) and bool((rep.comments or {}).get("zh")))


def ach_setting(g: dict | None, bot: bool) -> str:
    """设置 `discord_achievements`：button（机器人：最后一个按钮）/ bottom（Webhook：最后一段）/ off。两种写法在另一条通道上等价于"开"。"""
    v = str((g or {}).get("discord_achievements") or "")
    if v == "off":
        return "off"
    return "button" if bot else "bottom"


def core_lines(rep: Report, lang: str = "zh", comments: bool = True) -> list:
    """整卡画不出来时的文字版（ui-spec §2.2）：我们这一队按名次一人一行 `` `1` **名字**（我） · 称号 · 13.6 · 「短评」 ``
    （短评有才出，不加任何标签）。"""
    lang = _lang(lang)
    tx = DTEXT[lang]
    out = []
    say = comments and comments_ready(rep)
    for i, p in enumerate(squad(rep)):
        rk = (p.grank or i + 1) if rated(rep) and not p.afk else "–"
        cm = md_escape(comment_of(p, rep, lang)) if say and not p.afk else ""
        bits = [f"`{rk}` **{riot_id(p)}**{tx['me'] if p.me else ''}", title_plain(p, lang), tx["afk"] if p.afk else score_text(p, rep),
                tx["cm_q"].format(s=cm) if cm else ""]
        out.append(" · ".join(b for b in bits if b))
    return out


def comment_lines(rep: Report, lang: str = "zh") -> list:
    """embed 降级版 E2 的说明：每人一行 `` `1` 名字：短评 ``（只列有短评的人；≤ 5 × 40）。"""
    lang = _lang(lang)
    out = []
    if not comments_ready(rep):
        return out
    for i, p in enumerate(squad(rep)):
        cm = comment_of(p, rep, lang)
        if cm and not p.afk and rated(rep):
            out.append(f"`{p.grank or i + 1}` {riot_id(p)}{'：' if lang == 'zh' else ': '}{md_escape(cm)}")
    return out


def board_row(r: dict, lang: str) -> str:
    """10 人 / 16 人文字列表的一行（§2.7-4）：`` `#1   13.6` `` 固定 9 个字符 + 名字（敌）· 称号 · 英雄 · 分路。
    发送者所在一方（r["mine"]）的名字加粗；敌方常规字重并保留「（敌）」——粗细和（敌）两个形状信号都不靠颜色（手机不显示 ANSI 色）。"""
    from . import charts, score8
    code = f"{'#' + str(r['trank']):<3}  {score8.disp_text(r['total']):>4}" if r["scored"] and r["trank"] else "#–      –"
    nm = name_text(r["name"])
    who = f"**{nm}**" if r["mine"] else f"{nm}{DTEXT[lang]['enemy_tag']}"
    bits = [who] + [x for x in (r["title"], r["champion"], charts.ROLE_SHORT[lang].get(r["role"], "")) if x]
    return f"`{code}` " + " · ".join(bits).replace("） · ", "）· ")


def sender(rep: Report):
    """发出这份战报的人（本机 = rep.players 里的 me）；云端机器人没有「我」→ None。"""
    return next((p for p in rep.players if getattr(p, "me", False)), None)


def sent_line(rep: Report, lang: str = "zh") -> str:
    """图下署名（Discord 主消息 / Webhook 里整卡后面的 -# 小字）：「由 某某 的 Seamstress 发出」。名字 = 发送者本局的召唤师名
    （去 #TAG、截断、转义，name_text）。没有发送者（云端机器人）/ 示例消息 → ""。"""
    p = sender(rep)
    if p is None or rep.sample:
        return ""
    return "-# " + DTEXT[_lang(lang)]["sent_by"].format(name=name_text(p.name))


def board_text(rep: Report, lang: str = "zh", small: bool = True) -> str:
    """全场文字列表：第一行小字图例「**粗体** = 某某 所在一方」（某某 = 发送者，云端没有发送者时 = 本队第一名，不出现第一人称）→
    按全场名次一人一行（发送者一方名字加粗）→ 峡谷 / 大乱斗末行小字 = 人头 · 经济。标题由调用方加（tx["board_title"]）。
    small = False（embed 回退路径）：图例 / 末行不用 `-# `（embed 里旧客户端会显示成字面 -#），改成 _斜体_；组件 V2 照旧 -#。"""
    from . import charts
    lang = _lang(lang)
    tx = DTEXT[lang]
    rows = charts.rank_rows_from_report(rep, "all", lang)
    ref = sender(rep) or next(iter(squad(rep)), None)
    out = ["-# " + tx["bold_is"].format(name=name_text(ref.name))] if ref is not None and any(r["mine"] for r in rows) else []
    out += [board_row(r, lang) for r in rows]
    if rep.mode != "CHERRY" and rep.mine and rep.others:
        k = (sum(p.kills for p in rep.mine), sum(p.kills for p in rep.others))
        gd = (sum(p.gold for p in rep.mine), sum(p.gold for p in rep.others))
        tail = f"-# {tx['kills']} {k[0]} : {k[1]}"
        if gd[0] and gd[1]:
            tail += f" · {tx['gold']} {_k(gd[0])} : {_k(gd[1])}"
        out.append(tail)
    if not small:
        out = [f"_{ln[3:]}_" if ln.startswith("-# ") else ln for ln in out]
    return "\n".join(out)


def best_text(rep: Report, lang: str = "zh") -> tuple[str, str]:
    """("各维最高（自家）：…", "全场最高：…")：维度对比回执 / Webhook 剧透里的两行（名字已转义）。"""
    from . import charts
    lang = _lang(lang)
    head = charts.head_from_report(rep, lang)
    mine = charts.rank_rows_from_report(rep, "squad", lang)
    every = charts.rank_rows_from_report(rep, "all", lang)
    a, b = charts.best_lines(mine, head["axes"], lang, every, esc=name_text)
    return a[:200], b[:240]


# ---------- Discord「本局成就」段（2026-12-18 George 反馈重做：tier 带表情、每项一句说明、隐藏称号最前、不剧透、路人不记）----------
ACH_TX = {
    "zh": {"you": "⭐ 你的成就", "hid": "🎭 隐藏称号", "unl": "🔓 本局解锁", "party": "👥 组排称号", "more": "-# 另有 {n} 项",
           "new": "🆕 首次", "kind_h": "隐藏称号", "none_you": "-# 你本局没有新成就，下面是全队的。"},
    "en": {"you": "⭐ Your achievements", "hid": "🎭 Hidden titles", "unl": "🔓 Unlocked this game", "party": "👥 Party titles",
           "more": "-# +{n} more", "new": "🆕 New", "kind_h": "hidden title", "none_you": "-# Nothing new for you this game; here is the team's."},
}
ACH_CAP = {"hid": 5, "unl": 5, "party": 3}      # 每段最多列几项（其余"另有 N 项"）；再按字数 / 行数预算往下减
#   组排称号：前 3 项带说明，其余只把名字用"、"连成一行（旧版写法）；只有整段放不下时才写"另有 N 项"
_ACH_ORDER = {"prism": 0, "gold": 1, "silver": 2}
ACH_TIER = {"prism": "🌈", "gold": "🥇", "silver": "🥈"}   # 成就段只出档位表情，不写"棱彩 / 黄金 / 白银"（PM 2026-12-18）
# 档位奖牌是一行里唯一的奖牌：成就 / 称号自己的图标是奖牌类的，在成就段里换成别的（目录不动）
ACH_NO_MEDAL = {"🏅": "🎉", "🎖️": "📜", "🎖": "📜", "🥇": "🎉", "🥈": "🎉", "🥉": "🎉", "🏆": "🏁", "🏵️": "🌸", "🏵": "🌸"}


def _ach_wan(m) -> str:
    n = int(m.group(0).replace(",", ""))
    if n < 10000:
        return m.group(0)
    v = n / 10000
    return f"{v:g} 万" if v < 10000 else f"{v / 10000:g} 亿"


_ACH_ZH = [
    (r"（[^）]*）", ""), (r"\([^)]*\)", ""),
    (r"\d{1,3}(?:,\d{3})+|\d{5,}", _ach_wan),
    (r"(?<=[A-Za-z0-9])\s*≥\s*", " 至少 "), (r"\s*≥\s*", "至少 "),
    (r"(?<=[A-Za-z0-9])\s*≤\s*", " 不超过 "), (r"\s*≤\s*", "不超过 "),               # 符号写成白话（PM 2026-12-18：不用 ≥ / ≤）
    (r" (?=[，。、）])", ""),
    (r"万 (?=[次个局杀条以金])", "万"),
    (r"每位组排成员", "每人"), (r"组排队友加起来", "队友合计"), (r"组排队友", "队友"), (r"组排成员", "队友"),
    (r"加起来", "合计"), (r"的对局", "对局"), (r"召唤师峡谷", "峡谷"), (r"在峡谷 / 快速匹配", "峡谷"),
    (r"凌晨 0 点到 5 点之间", "凌晨 0–5 点"), (r"累计对英雄", "累计"),
    (r"，并且", "，"), (r"，而且", "且"), (r"并且", "且"), (r"同一个", "同一"), (r"(?<![\d落领另])一个(?!人头|队友)", "一"),
]
_ACH_EN = [(r"\s*\([^)]*\)", ""), (r"^party members\b", "Party"), (r"\s*≥\s*", " at least "), (r"\s*≤\s*", " at most ")]


def ach_explain(s: str, lang: str = "zh") -> str:
    """成就 / 称号的条件文案 → 战报里的一句说明（尽量 ≤ 16 个汉字 / 40 个字母）：去括号里的补充、数字写成"万"、
    "以上"写成 ≥、"组排队友 / 每位组排成员"写成"队友 / 每人"。只改写法，不改条件；改不短的照原文（宁长勿错）。"""
    s = str(s or "")
    for a, b in (_ACH_ZH if _lang(lang) == "zh" else _ACH_EN):
        s = re.sub(a, b, s, flags=re.I)
    return md_escape(re.sub(r"\s+", " ", s).strip(" ，,"))


def roast_privacy(rep: Report, g: dict | None) -> None:
    """主线 3 ④b：单人短评开关（`discord_comments`）关掉的人，公开战报的成就段不显示惨剧成就（ach_standard.ROAST；本机图鉴照记）。
    这台电脑只知道自己的开关，所以只管"我"；队友在成就段里只有 2.0.1 的旧成就（名人堂只给"我"跑新成就），不会出现惨剧。
    g = None（调用方没给设置）→ 不改上一次的结果。"""
    if g is None:
        return
    rep.roast_hide = set() if comments_setting(g) else {p.key for p in rep.players if p.me and p.key}


def _roast_hidden(p: PlayerLine, rep: Report, aid: str) -> bool:
    if not rep.roast_hide or p.key not in rep.roast_hide:
        return False
    from .ach_standard import ROAST
    return aid in ROAST


def ach_shown(p: PlayerLine, rep: Report) -> bool:
    """Discord 成就段只给"我 / 开黑队友"（名人堂也只记他们）和云端机器人的绑定者；路人（随机匹配的队友）不显示。"""
    return bool(p.tracked or (p.key and p.key in (rep.bound or ())))


def ach_rid(p: PlayerLine) -> str:
    """按 Riot ID 认人（中转用绑定表里的 riot_id 对上）：`名字#tag` 去空白、小写。"""
    rid = p.name if "#" in str(p.name) or not p.tag else f"{p.name}#{p.tag}"
    return re.sub(r"\s+", "", str(rid)).lower()


_PUUID_RE = re.compile(r"^[A-Za-z0-9_-]{40,100}$")


def ach_vid(p: PlayerLine) -> str:
    """"成就"每人版的键：有 puuid → `p:` + friends.pid(puuid)（16 hex，中转用绑定表里的 puuid 算同一个值对上；改名也对得上、
    中转不存 Riot ID / puuid）；没有 puuid（键是名字）→ ach_rid（中转按绑定的 riot_id 对）。"""
    from .friends import pid as _pid
    k = str(p.key or "")
    return "p:" + _pid(k) if _PUUID_RE.match(k) and k != str(p.name) else ach_rid(p)


def _ach_people(rep: Report) -> list:
    ps = squad(rep) if rep.mode == "CHERRY" else sorted(rep.mine, key=team_order_key)
    return [p for p in ps if ach_shown(p, rep)]


def _ach_items(rep: Report, lang: str) -> dict:
    """{"hid": [...], "unl": [...], "party": [...]}，每项 {"id", "whos": [PlayerLine…], "head": [图标 **名字**, 档位表情],
    "tail": [🆕 首次], "l2": 说明, "kind", "key": 排序键}。同一个隐藏称号 / 成就几个人同时拿到 → 合成一项，名字并列。
    排序：首次 → 档位（棱彩 → 黄金 → 白银）→ 队内名次。"""
    lang = _lang(lang)
    at = ACH_TX[lang]
    li = 2 if lang == "zh" else 3
    tag = ACH_TIER
    people = _ach_people(rep)
    order = {id(p): i for i, p in enumerate(people)}
    out: dict = {"hid": [], "unl": [], "party": []}
    seen: dict = {}

    def add(kind, iid, who, icon, name, rar, desc, new):
        it = seen.get((kind, iid))
        if it is not None:
            if who is not None:
                it["whos"].append(who)
            if new and not it["tail"]:
                it["tail"] = [at["new"]]
                it["key"] = (False,) + it["key"][1:]
            return
        it = seen[(kind, iid)] = {
            "id": iid, "whos": [who] if who is not None else [], "head": [f"{ACH_NO_MEDAL.get(icon, icon)} **{md_escape(name)}**".strip(), tag.get(rar, tag["silver"])],
            "tail": [at["new"]] if new else [], "l2": ach_explain(desc, lang), "kind": kind, "name": md_escape(name),
            "key": (not new, _ACH_ORDER.get(rar, 3), order.get(id(who), 0) if who is not None else 0)}
        out[kind].append(it)

    for p in people:
        for h in p.hidden:
            ht = T.HIDDEN_BY_ID.get(h)
            if ht:
                add("hid", h, p, ht[1], ht[li], T.rarity(h), ht[4 if lang == "zh" else 5], h in p.new_hidden)
        for a in p.unlocked:
            if _roast_hidden(p, rep, a):
                continue
            ad = _ach_info(a, p.champion)
            leg = T.ACH_BY_ID.get(a.partition("@")[0])
            add("unl", a, p, leg[1] if leg else "🔓", ad["zh"] if lang == "zh" else ad["en"], ad["rarity"],
                ad["dzh"] if lang == "zh" else ad["den"], False)
    if len([p for p in rep.party if ach_shown(p, rep)]) >= 2:
        for tid in rep.party_titles or ():
            t = T.PARTY_BY_ID.get(tid)
            if t:
                add("party", tid, None, t[1], t[li], T.rarity(tid), t[4 if lang == "zh" else 5], tid in rep.new_party)
    for k in out:
        out[k].sort(key=lambda x: x["key"])
    return out


def _ach_l1(it: dict, lang: str, whos=None, kind_tag: str = "") -> str:
    whos = it["whos"] if whos is None else whos
    names = TEXT[lang]["sep"].join(riot_id(p) for p in whos)
    return " · ".join(it["head"] + ([kind_tag] if kind_tag else []) + ([names] if names else []) + it["tail"])


def ach_count(rep: Report) -> int:
    """成就按钮上的数字 = 成就段的总项数（同一项几个人拿到算一项）；路人不算。"""
    return sum(len(v) for v in _ach_items(rep, "zh").values())


def _ach_render(head: str, secs: list, limit: int, lines: int | None, sep: str = "、") -> str:
    """secs = [(标题行, [(第一行, 说明[, 短名字])], 上限, "另有 N 项")]。轮流往每段里放一项（先满足靠前的段），每项两行：
    第一行 + `-# 说明`；放不下的记进"另有 N 项"。带短名字的段（组排称号）放满上限后，其余写成一行名字（用 sep 连起来、
    不带说明）；这一行放不下才退回"另有 N 项"。整段 ≤ limit 字、≤ lines 行，不会在列表中间截断出"…"。"""
    take = [0] * len(secs)
    tail = [False] * len(secs)

    def build(tk, tl=None) -> str:
        tl = tail if tl is None else tl
        rows = [head]
        for (title, items, _cap, more), n, t in zip(secs, tk, tl):
            rows += ["", title]
            for it in items[:n]:
                rows.append(it[0])
                if it[1]:
                    rows.append("-# " + it[1])
            if len(items) > n:
                rows.append(sep.join(it[2] for it in items[n:]) if t else more.format(n=len(items) - n))
        return "\n".join(rows)

    def ok(tk) -> bool:
        s = build(tk)
        return len(s) <= limit and (lines is None or s.count("\n") + 1 <= lines)

    while secs and not ok(take):                      # 连标题都放不下：从最后一段起整段不出
        secs, take = secs[:-1], take[:-1]
    tail = tail[:len(secs)]
    full = [False] * len(secs)
    while not all(full):
        for i, (_t, items, cap, _m) in enumerate(secs):
            if full[i]:
                continue
            if take[i] >= min(cap, len(items)):
                full[i] = True
                continue
            take[i] += 1
            if not ok(take):
                take[i] -= 1
                full[i] = True
    for i, (_t, items, cap, _m) in enumerate(secs):          # 名字行：段放满了上限、后面还有、每项都有短名字
        if take[i] >= min(cap, len(items)) and len(items) > take[i] and all(len(it) > 2 for it in items):
            tail[i] = True
            if not ok(take):
                tail[i] = False
    return build(take) if secs else head


def ach_text(rep: Report, lang: str = "zh", limit: int = 1500, viewer: str | None = None, lines: int | None = None) -> str:
    """成就段（永远在最后；机器人"成就"按钮 / Webhook 最后一段，两边同一个函数）：
    `**本局成就 · n**` → 隐藏称号 → 本局解锁 → 组排称号。每项一行（图标 **名字** · 🥇 · 玩家）+ 一行 `-#` 说明；
    档位只出表情（🌈 / 🥇 / 🥈，不写档位名），一行里只有这一个奖牌。每段最多 ACH_CAP 项、按 首次 → 档位 → 队内名次 排，
    其余写"另有 N 项"；组排称号前 3 项带说明，其余一行名字（"、"连）。不剧透、不带 `||`。
    viewer = 看的人的 ach_vid：他自己的隐藏称号 / 解锁放到最前面的"你的成就"段（后面各段不再重复他）；对不上 / 没有 → 默认版。
    没有成就 → ""。"""
    lang = _lang(lang)
    tx, at = DTEXT[lang], ACH_TX[lang]
    items = _ach_items(rep, lang)
    n = sum(len(v) for v in items.values())
    if not n:
        return ""
    head = f"**{tx['ach_title'].format(n=n)}**"
    secs = []
    rows = {k: [(it, None) for it in v] for k, v in items.items()}
    if viewer:
        isme = lambda p: ach_vid(p) == viewer                     # noqa: E731
        own = [it for k in ("hid", "unl") for it in items[k] if any(isme(p) for p in it["whos"])]
        if own:
            mine = [(_ach_l1(it, lang, [], at["kind_h"] if it["kind"] == "hid" else ""), it["l2"]) for it in own]
            secs.append((f"**{at['you']} · {len(own)}**", mine, ACH_CAP["hid"] + ACH_CAP["unl"], at["more"]))
            rows = {k: [(it, [p for p in it["whos"] if not isme(p)]) for it in v if not (it in own and len(it["whos"]) == 1)]
                    for k, v in items.items()}
    names = TEXT[lang]["sep"].join(riot_id(p) for p in rep.party if ach_shown(p, rep))
    for k in ("hid", "unl", "party"):
        if rows[k]:
            title = f"**{at[k]} · {len(rows[k])}**" + (f" · {names}" if k == "party" and names else "")
            secs.append((title, [(_ach_l1(it, lang, w), it["l2"]) + ((it["name"],) if k == "party" else ()) for it, w in rows[k]],
                         ACH_CAP[k], at["more"]))
    return _ach_render(head, secs, limit, lines, TEXT[lang]["sep"])


def ach_views(rep: Report, lang: str = "zh", limit: int = 1500) -> dict:
    """云端 / 机器人"成就"按钮的每人版本：{ach_vid: 文字}，只给本局有自己隐藏称号 / 解锁的人（我 / 开黑队友 / 绑定者）。
    中转按点按钮的人的绑定（/绑定 的 Riot ID）挑一份；没绑定 / 对不上 → 默认版 `ach`。"""
    out = {}
    for p in _ach_people(rep):
        if any(h in T.HIDDEN_BY_ID for h in p.hidden) or p.unlocked:
            rid = ach_vid(p)
            if rid and rid not in out:
                t = ach_text(rep, lang, limit, viewer=rid)
                if t:
                    out[rid] = t
    return out


def _mime(name: str) -> str:
    """附件的 content-type：整卡动图是 .gif，其余都是 PNG。"""
    return "image/gif" if str(name).lower().endswith(".gif") else "image/png"


def card_name(rep: Report, rev: str = "base", ext: str = "png") -> str:
    """整卡附件的文件名：`card-<match>.png`；短评晚到、编辑替换后 `card-<match>-cm.png`（换名字 Discord 才会换图）。
    ext = "gif"：动态字标版（2.2.x）。"""
    mid = re.sub(r"[^0-9A-Za-z]", "", str(rep.game_id or "")) or "0"
    return f"card-{mid}{'-cm' if rev == 'cm' else ''}.{ext}"


def card_bundle(rep: Report, lang: str = "zh", g: dict | None = None, comments: bool | None = None) -> dict:
    """整局图（机器人和 Webhook 共用，只画一次）：
    {"card": bytes | None, "motion": 同一张卡的 GIF 动图 | None（2.2.x）, "alt": 替代文字, "info": {"w","h","layout","comment_rows","rev"}, "comments": 这次画不画短评,
     "status": 规格的 comments.status, "curve": 整卡失败时的曲线分图 | None, "matrix": None, "best": ("", "")}。设置 `discord_radar` 关 / 没评分 → 图都是空的。
    comments：None = 按设置 `discord_comments` 且短评已到；False = 强制不画（首发的无短评卡）。
    报告反馈 1218（方案乙）：横版整卡带每人维度条 + 本队雷达叠图（dims），不再出维度对比图（matrix）和各维最高两行文字（best）——
    两个键留着、永远是空，旧调用不用改；render_matrix 仍给 App 复盘面板用。发到 Discord 的图都不出现第一人称（me_mark=False）。"""
    from . import charts, commentary, report_skin
    g = g or {}
    lang = _lang(lang)
    on = comments_setting(g)
    say = on and comments_ready(rep) and comments is not False
    out = {"card": None, "motion": None, "alt": "", "info": {}, "comments": say, "status": commentary.status(rep, on), "curve": None,
           "matrix": None, "best": ("", ""), "trends": None, "trends_alt": "", "layout": "wide", "trend": None}
    if not rated(rep) or (rep.score8 or {}).get("remake"):
        return out
    if not g.get("discord_radar", True):
        return out
    layout = out["layout"] = "tall" if str(g.get("discord_card_layout") or "wide") == "tall" else "wide"
    arena = rep.mode == "CHERRY"
    curve = None if arena else curve_of(rep)

    def trends():                                # 每人走势（v6.2）：只在峡谷且有时间线时有；画不出来 → 主消息里不出
        try:
            every = charts.rank_rows_from_report(rep, "all", lang)
            layers = charts.trend_layers(every, curve, lang, me_mark=False)
            t = charts.render_trends(every, curve, lang, layers=layers) if layers else None
            if t and len(t) <= IMG_MAX:
                out["trends"], out["trends_alt"] = t, charts.trends_alt(every, curve, lang, me_mark=False)
                # v6.3：走势下拉的选项 + 交给中转的图层包（按所选的线重画，不需要软件在线）
                out["trend"] = {"options": charts.trend_options(layers["view"], lang), "default": list(layers["view"]["default"]),
                                "y_range": [layers["view"]["lo"], layers["view"]["hi"]], "layers": layers}
        except Exception as e:
            log.warning("每人走势图生成失败：%s", e, exc_info=True)
    # 走势图和整卡互不依赖：走势在旁边一条线程里画（Pillow 的缩放 / 编码不占 GIL），整卡照常在本线程画；返回前等它画完，
    # 返回的内容和顺序画完全一样（出卡提速，第 2 个 PR）
    side = None
    if curve and curve.get("players"):
        side = threading.Thread(target=trends, name="card-trends", daemon=True)
        side.start()
    try:
        head = charts.head_from_report(rep, lang)
        rows = charts.rank_rows_from_report(rep, "all" if arena else "mine", lang, fame=rep.fame)
        info: dict = {}
        # 名人堂分层战报：整卡皮肤跟"我"装备的称号，每行胶囊跟那名玩家自己的称号（rep.fame 只有我和开黑队友）
        # 战报 UI 翻新：外面再套 r13 拼旗（report_skin.card_skin；总开关 report_skin.FLAG_CARD / 环境变量 SEAMSTRESS_REPORT_FLAG）
        skin = report_skin.card_skin(rows) or False             # 开关关着、没装备称号 → False：不落到模块级 charts.SKIN
        png = charts.render_card(rows, head, lang, curve, layout, info, comments=say, motion="gif", skin=skin,
                                 dims=True, me_mark=False)
        gif = info.pop("motion", None)
        info.pop("gif", None)
        if png and len(png) <= IMG_MAX:
            out["card"], out["info"] = png, info
            out["motion"] = gif if gif and len(gif) <= IMG_MAX else None      # 2.2.x：同一张卡的动图（胜 / 负字标扫光）
            out["alt"] = charts.card_alt([dict(r, me=False) for r in rows], head, lang, curve,
                                         by_ai=(rep.comments or {}).get("by") == "ai", comments=bool(info.get("comment_rows")))
    except Exception as e:                       # 画图失败不能影响战报本身
        log.warning("整卡生成失败：%s", e, exc_info=True)   # 带堆栈：整张卡丢了要查得到（12-19 macOS CI）
    if side is not None:
        side.join()
    if not out["card"] and curve:
        try:
            c = charts.render_curve(curve, lang, (rep.score8 or {}).get("lane_end"), me_mark=False)
            out["curve"] = c if c and len(c) <= IMG_MAX else None
        except Exception as e:
            log.info("曲线图生成失败：%s", e)
    return out


def player_dims(rep: Report, p, lang: str = "zh") -> list:
    """规格 `players[].dims`：这名玩家每个大维度下的小项（名称 · 原始值 · 小项分，显示量纲）。本局不计的轴不出；
    整局都读不到的小项不出，只有这个人读不到的写 –。未评分 / 重开 → []。"""
    from . import score8
    m = rep.score8 or {}
    if p is None or not rated(rep) or m.get("remake"):
        return []
    app = score8.applicable_subs([q.subs for q in rep.players])
    return score8.dims_detail(p.subs or {}, p.six or {}, m.get("axes") or SIX, m.get("na") or (), _lang(lang), app,
                              not getattr(p, "afk", False), counts={"k": p.kills, "d": p.deaths, "a": p.assists})


def trends_name(rep: Report) -> str:
    return f"trends-{re.sub(r'[^0-9A-Za-z_-]', '', str(rep.game_id or '0'))[:40] or '0'}.png"


IMG_MAX = 1024 * 1024       # 单张图的硬上限（超过就当没有）
F_V2 = 1 << 15              # IS_COMPONENTS_V2
V2_TEXT_MAX = 2000          # Webhook V2：所有 Text Display 合计（ui-spec §2.3；Discord 上限 4000）
ACH_HOOK_MAX = 900          # Webhook 成就段（V2 Container C / embed E4）的字数上限；实际再按整条消息剩下的预算减


def text_fallback(rep: Report, lang: str = "zh", comments: bool = True) -> str:
    """整卡画不出来时代替它的文字：标题行 + 一人一行（行末 `· 「短评」`）。"""
    lang = _lang(lang)
    tc = str((getattr(rep, "team_comment", None) or {}).get(lang) or "") if comments and comments_ready(rep) else ""
    return "\n".join([result_title(rep, lang, bold=True) + (" · " + md_escape(tc) if tc else "")] + core_lines(rep, lang, comments))


def webhook_v2(rep: Report, lang: str = "zh", g: dict | None = None, pack: dict | None = None, rev: str = "base") -> tuple[dict, list]:
    """Webhook 的 Components V2 版（ui-spec §2.3；请求要带 `?wait=true&with_components=true`）→ (payload, [(文件名, bytes)])：
    Container A = 整卡（画不出来 → 文字 + 曲线分图）+ 每人走势 + 署名小字；Container B = 「全场排名」文字列表（2026-12-19 起不再带维度对比图和各维最高）；
    Container C（最后）= 成就。2026-12-18 起 B / C 不再剧透（George："战报不需要模糊化的防止剧透处理"）。没有按钮 / 下拉（Webhook 发不了）。重开 = 一行。"""
    lang = _lang(lang)
    roast_privacy(rep, g)
    g = g or {}
    tx = DTEXT[lang]
    text = lambda c: {"type": 10, "content": c}                                     # noqa: E731
    gal = lambda n, alt="": {"type": 12, "items": [dict({"media": {"url": f"attachment://{n}"}}, **({"description": alt[:1000]} if alt else {}))]}  # noqa: E731
    files: list = []
    comps: list = []
    if (rep.score8 or {}).get("remake") or not rated(rep):
        body = [text(result_title(rep, lang, bold=True) + "\n" + (tx["remake_line"] if (rep.score8 or {}).get("remake") else "\n".join(core_lines(rep, lang))))]
        comps.append({"type": 17, "accent_color": accent(rep), "components": body})
    else:
        pack = pack or card_bundle(rep, lang, g)
        a = []
        if pack["card"]:
            moving = pack.get("motion")                        # 2.2.x：有动图就发动图（Discord 里自动播放）
            name = card_name(rep, rev, "gif" if moving else "png")   # 首发 card-<match>.png；短评晚到、编辑替换时 rev = "cm"
            a.append(gal(name, pack["alt"]))
            files.append((name, moving or pack["card"]))
        else:
            a.append(text(text_fallback(rep, lang, pack["comments"])))
            if pack["curve"]:
                a.append(gal("curve.png"))
                files.append(("curve.png", pack["curve"]))
        if pack.get("trends"):                                 # v6.2 每人走势：第二个单项 Gallery；编辑短评时原样重传
            a.append(gal(trends_name(rep), pack.get("trends_alt") or ""))
            files.append((trends_name(rep), pack["trends"]))
        sign = sent_line(rep, lang)                            # 署名写在文字里、不画进图（换图时这行不受影响）
        if sign:
            a.append(text(sign))
        if rep.sample:
            a.append(text("-# " + tx["sample"]))
        comps.append({"type": 17, "accent_color": accent(rep), "components": a})
        b = []
        if rep.mode != "CHERRY":
            b.append(text(f"**{tx['board_title']}**\n" + board_text(rep, lang)[:1300]))
        if b:
            comps.append({"type": 17, "accent_color": ACCENT["none"], "components": b})      # 2026-12-18：不再剧透（George）
        used = sum(len(c["content"]) for box in comps for c in box["components"] if c["type"] == 10)
        ach = ach_text(rep, lang, max(300, min(ACH_HOOK_MAX, V2_TEXT_MAX - used))) if ach_setting(g, False) != "off" else ""
        if ach:
            comps.append({"type": 17, "accent_color": ACCENT["none"], "components": [text(ach)]})
    payload = {"username": "Seamstress", "flags": F_V2, "components": comps, "allowed_mentions": {"parse": []}}
    if files:
        payload["attachments"] = [dict({"id": i, "filename": n}, **({"description": pack["alt"][:1000]} if n.startswith("card-") and pack.get("alt") else
                                              {"description": pack["trends_alt"][:1000]} if n.startswith("trends-") and pack.get("trends_alt") else {}))
                                  for i, (n, _b) in enumerate(files)]
    return payload, files


def discord_payload(rep: Report, lang: str = "zh", show_enemy: bool = True, hof_found: int | None = None,
                    coins: bool = True, fame: bool = True, g: dict | None = None, comments: bool | None = None) -> dict:
    """Webhook 的 embed 降级版（V2 请求被拒时发；ui-spec §2.3 (b)）的文字骨架：
    E1 = 标题行 + 我们这一队一人一行（行末 `· 「短评」`；with_images 挂上排名图后，E1 只留图、短评挪到带曲线的 E2，每人一行）；
    E3 = 全场排名（2026-12-19 起不带各维最高）；E4（最后）= 成就（2026-12-18 起都不剧透）。重开 = 一行。没有页脚、没有署名。
    show_enemy / hof_found / coins / fame 只为兼容旧调用（Webhook 不带这些段落）。"""
    lang = _lang(lang)
    roast_privacy(rep, g)
    g = g or {}
    tx = DTEXT[lang]
    remake = bool((rep.score8 or {}).get("remake"))
    color = accent(rep)
    if remake:
        es = [{"color": color, "description": result_title(rep, lang, bold=True) + "\n" + tx["remake_line"]}]
    else:
        comments = comments_setting(g) if comments is None else comments
        es = [{"color": color, "description": text_fallback(rep, lang, comments)[:4096]}]
        if rated(rep):
            if rep.mode != "CHERRY":                         # 2026-12-19：只剩「全场排名」，不再带各维最高
                es.append({"color": ACCENT["none"], "title": tx["board_title"], "description": board_text(rep, lang, small=False)[:1200]})
            if ach_setting(g, False) != "off":
                # 预算：整条 embed 文字 ≤ EMBED_TEXT、≤ EMBED_LINES 行（with_images 把 E1 换成图 + ≤ 400 字短评，按大的那个算）
                used = _total(es) + max(0, 400 - len(es[0].get("description", "")))
                left = sum(e.get("description", "").count("\n") + 1 for e in es)
                ach = ach_text(rep, lang, max(200, min(ACH_HOOK_MAX, EMBED_TEXT - used - 40)), lines=max(4, EMBED_LINES - left + 1))
                if ach:
                    head, _, rest = ach.partition("\n")
                    es.append({"color": ACCENT["none"], "title": head.strip("*"), "description": rest.lstrip("\n")})
    if rep.sample:
        es[-1]["footer"] = {"text": tx["sample"]}
    return enforce_webhook({"username": "Seamstress", "embeds": es, "allowed_mentions": {"parse": []}})


WEBHOOK_DESC = 4096


def enforce_webhook(payload: dict) -> dict:
    """发出去之前的硬性保证（每条 Webhook 路径都过这里）：≤ 10 个 embed、每段说明 ≤ 4096、合计 ≤ FIT_MAX。"""
    es = list(payload.get("embeds") or [])[:10]
    for e in es:
        if len(e.get("description", "")) > WEBHOOK_DESC:
            e["description"] = e["description"][:WEBHOOK_DESC - 1] + "…"
        if len(e.get("title", "")) > 256:
            e["title"] = e["title"][:255] + "…"
    _fit(es)
    payload["embeds"] = es
    return payload


def discord_full(rep: Report, lang: str = "zh", show_enemy: bool = True, hof_found: int | None = None,
                 coins: bool = True, fame: bool = True) -> dict:
    """完整分段（2.0.3 的 Webhook 版式）。R210 rework 起**不再整条发出**：机器人版按钮里的"押注 · 单挑" / "成就"
    文字从这里取段落（discord_bot.extra_text / ach_text）。coins = 设置 `discord_coins`（E.8 SS币段落）；fame = `fame_announce`
    （名字后的称号、顶部点名行、单挑段落）。整条战报不含任何 Riot 素材（C.0：不再嵌英雄头像缩略图）。"""
    from . import fame_catalog as FC
    lang = _lang(lang)
    tx = DTEXT[lang]
    li = 2 if lang == "zh" else 3
    color = 0x3BA55D if rep.win else 0xED4245
    mode = MODE_NAMES[lang].get(rep.mode, rep.mode or "?")
    mins, secs = divmod(int(rep.length), 60)
    mine = sorted(rep.mine, key=lambda p: -p.damage)
    others = sorted(rep.others, key=lambda p: -p.damage)
    mvp = next((p for p in mine if p.mvp), mine[0] if mine else None)
    ka, kb = sum(p.kills for p in mine), sum(p.kills for p in others)
    ga, gb = sum(p.gold for p in mine), sum(p.gold for p in others)
    result = ("🏆 " + TEXT[lang]["victory"]) if rep.win else ("💔 " + TEXT[lang]["defeat"])
    by_pid, names = _pid_names(rep)
    pid_of = {id(p): k for k, p in by_pid.items()}
    active = {k: t for k, t in (rep.fame or {}).items() if t and FC.get(t)} if fame else {}
    cuts = {"fee": [], "duel_note": [], "callout": [], "coin_detail": [], "name_title": []}

    # 1) 总览（v2：标题下第一行 = 名人堂点名，棱彩称号前加 ✨）
    desc = f"⏱️ {tx['len']} `{mins}:{secs:02d}`　⚔️ {tx['kills']} `{ka} : {kb}`　💰 {tx['gold']} `{_k(ga)} : {_k(gb)}`"
    if rep.mode in ("CLASSIC", "SWIFTPLAY", ""):
        from . import matchdata
        desc += f"\n{tx['rank']} `{matchdata.rank_text(rep.avg_rank, lang)}`"
    head = {"author": {"name": tx["brand"]}, "title": f"{result}  ·  {mode}", "color": color, "description": desc}
    called = [(p, active[pid_of[id(p)]]) for p in mine if pid_of.get(id(p)) in active]
    if called:
        call = tx["fame"] + " · ".join(
            f"{p.name}{'✨' if FC.rarity(t) == FC.PRM else ''}{tx['q'].format(t=_fame_name(t, lang))}" for p, t in called)
        head["description"] = call + "\n" + desc
        cuts["callout"].append((head, call, None))
    if rep.sample:
        head["description"] += "\n-# " + tx["sample"]
    if mine:
        head["fields"] = [{"name": tx["mvp"], "value": f"**{mvp.name}**\n{mvp.champion} · `{mvp.kills}/{mvp.deaths}/{mvp.assists}`", "inline": False}]
        allp = rep.players
        nv = no_vision(rep.mode)
        na = set((rep.score8 or {}).get("na") or ())
        for k in SIX:
            if not allp or not allp[0].six:
                break
            if k in na:
                continue
            best = max(allp, key=lambda q: (q.six.get(k, 0), q.total))
            vs = _best_raw(best, k, rep, nv)
            side = "" if best.mine else ("　" + tx["enemy_tag"])
            head["fields"].append({"name": f"{SIX_ICON[k]} {six_label(k, rep.mode, lang)} · {tx['best']}",
                                   "value": f"**{best.name}**{side}\n{best.champion} · `{vs}`", "inline": True})

    # 2) 我方阵容（adadef1：名字是 ### 标题；说明折进 ||剧透||）
    top = max((p.damage for p in mine), default=0)
    tot = sum(p.damage for p in mine) or 1
    blocks = []
    team = {"title": tx["team"], "color": color}
    for p in mine:
        tail = f"{tx['me'] if p.me else ''}{' 👑' if p.mvp else ''}"
        h_plain = f"### {p.name}{tail}"
        ft = active.get(pid_of.get(id(p), ""))
        h = f"### {p.name}{tx['q'].format(t=_fame_name(ft, lang))}{tail}" if ft else h_plain
        if ft:
            cuts["name_title"].append((team, h, h_plain))
        line = (f"{h}\n"
                f"{p.champion}　·　{btitle_text(p, lang, bold=True)}　·　{tx['total']} `{score_text(p, rep)}` {_medal(p.trank) if p.trank else ''}\n"
                f"`{p.kills:>2}/{p.deaths:>2}/{p.assists:>2}`　⚔️ `{_k(p.damage):>6}` {_bar(p.damage, top)} `{round(p.damage / tot * 100):>2}%`"
                f"　🛡️ `{_k(p.taken)}`　💚 `{_k(p.heal)}`")
        if p.ranks:
            line += f"\n-# {tx['six']}　{_six_line(p, rep.mode, lang)}"
        for hid in (p.hidden if ach_shown(p, rep) else ()):       # 路人不记：路人的隐藏称号不出（成就段同一规则）
            ht = T.HIDDEN_BY_ID[hid]
            line += (f"\n> {ht[1]} **{ht[li]}**　{RARITY_TAG[lang][T.rarity(hid)]}"
                     + (f"　{tx['new']}" if hid in p.new_hidden else ""))
        blocks.append(line)
    team["description"] = "\n\n".join(blocks)[:4096]
    embeds = [head, team]

    # 3) 高光：组队称号 + 成就
    hl = []
    if rep.party_titles:
        pnames = TEXT[lang]["sep"].join(p.name for p in rep.party)
        hl.append(f"**{tx['party']}** · {pnames}")
        order = {"prism": 0, "gold": 1, "silver": 2}
        pts = sorted(rep.party_titles, key=lambda tid: (tid not in rep.new_party, order[T.rarity(tid)]))
        for tid in pts[:6]:
            t = T.PARTY_BY_ID[tid]
            hl.append(f"{t[1]} **{t[li]}**　{RARITY_TAG[lang][T.rarity(tid)]}" + (f"　{tx['new']}" if tid in rep.new_party else ""))
        if len(pts) > 6:
            hl.append(TEXT[lang]["sep"].join(f"{T.PARTY_BY_ID[tid][1]} {T.PARTY_BY_ID[tid][li]}" for tid in pts[6:]))
    unlocks = [(p, a) for p in mine if ach_shown(p, rep) for a in p.unlocked]
    if unlocks:
        if hl:
            hl.append("")
        hl.append(f"**{tx['ach']}**　" + tx["ach_sum"].format(n=len(unlocks)))
        for p, a in unlocks:
            ad = _ach_info(a, p.champion)
            hl.append(f"{ad['zh'] if lang == 'zh' else ad['en']}　{RARITY_TAG[lang][ad['rarity']]} — **{p.name}**")
    # R210：高光（组队称号 + 成就）挪到整条战报的最后（见下面 7）
    hl_embed = {"title": tx["hl"], "color": 0xE8C77A, "description": "\n".join(hl)[:4096]} if hl else None

    # 4) 名人堂单挑（E.8：在币段落前，色 0xFFB3CF）
    fee_total = 0
    if fame and rep.duels:
        de = {"color": 0xFFB3CF}
        rows = []
        for head_ln, res_ln, note in _duel_blocks(rep, lang, names):
            rows.append(head_ln)
            if res_ln:
                rows.append(res_ln)
            if note:
                rows.append(note)
                cuts["duel_note"].append((de, note, None))
        de["description"] = "\n".join(rows)[:4096]
        embeds.append(de)
    if coins or fame:
        fee_total += sum(int(x.get("fee") or 0) for r in rep.duels or [] if not r.get("void") for x in r.get("lines") or [])

    # 5) SS币压注（E.8：有任何人下注时）
    if coins and rep.bets and rep.bets.get("markets"):
        ce = {"title": tx["coins"], "color": 0xE8C77A}
        rows = []
        for first, detail in _coin_lines(rep, lang, names):
            rows.append(first)
            if detail:
                rows.append(detail)
                cuts["coin_detail"].append((ce, detail, None))
        fee_total += sum(int(ln.get("fee") or 0) for m in rep.bets["markets"] for ln in m.get("lines") or [])
        if fee_total > 0:
            fl = "-# " + tx["fee"].format(n=fee_total)
            rows.append(fl)
            cuts["fee"].append((ce, fl, None))
        ce["description"] = "\n".join(rows)[:4096]
        embeds.append(ce)

    # 6) 对面
    if show_enemy and others:
        lines = [f"**{p.name}** · {p.champion} · {btitle_text(p, lang)}　"
                 f"`{p.kills:>2}/{p.deaths:>2}/{p.assists:>2}`　⚔️ `{_k(p.damage)}`"
                 + (f"\n-# {_six_line(p, rep.mode, lang)}" if p.ranks else "") for p in others]
        embeds.append({"title": tx["enemy"], "color": 0x4F545C, "description": "\n".join(lines)[:4096]})

    # 7) R210：全场评分排名（10 人）→ 本局高光 / 成就（最后）
    if any(p.trank for p in rep.players):
        embeds.append({"title": tx["board"], "color": 0x3E5FAE, "description": board_text(rep, lang, small=False)[:4096]})
    if hl_embed:
        embeds.append(hl_embed)

    last = embeds[-1]
    foot = tx["hof"].format(n=hof_found) if hof_found is not None else TEXT[lang]["footer"]
    last["footer"] = {"text": foot}
    _fit(embeds, cuts)
    last["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return {"username": "Seamstress", "embeds": embeds}


FIT_MAX = 5900       # Discord 一条消息所有 embed 合计 6000 字，留 100 余量
# _fit 的删减顺序（E.8）：手续费小字 → 单挑小字 → 顶部点名 → 压注明细 → 名字后的称号 → 截断
FIT_ORDER = ("fee", "duel_note", "callout", "coin_detail", "name_title")      # WS3：没有剧透说明小字了


def _embed_len(e: dict) -> int:
    n = len(e.get("title", "")) + len(e.get("description", "")) + len((e.get("footer") or {}).get("text", ""))
    n += len((e.get("author") or {}).get("name", ""))
    return n + sum(len(f["name"]) + len(f["value"]) for f in e.get("fields", []))


def _total(embeds: list) -> int:
    return sum(_embed_len(e) for e in embeds)


def _swap_line(e: dict, old: str, new: str | None) -> None:
    lines = e.get("description", "").split("\n")
    if old in lines:
        i = lines.index(old)
        if new is None:
            del lines[i]
        else:
            lines[i] = new
        e["description"] = "\n".join(lines)


def _fit(embeds: list, cuts: dict | None = None) -> None:
    """合计超过 FIT_MAX 时按 FIT_ORDER 一类一类删，删完一类还超才删下一类；最后才按行截断最长的说明
    （币 / 单挑段落不截：每盘的第一行结果永远保留）。cuts = {类: [(embed, 原行, 新行 | None)]}。"""
    if _total(embeds) <= FIT_MAX:
        return
    cuts = cuts or {}
    for stage in FIT_ORDER:
        for e, old, new in cuts.get(stage) or ():
            _swap_line(e, old, new)
        if _total(embeds) <= FIT_MAX:
            return
    keep = {id(e) for st in ("fee", "duel_note", "coin_detail") for e, _o, _n in cuts.get(st) or ()}
    while _total(embeds) > FIT_MAX:
        cands = [e for e in embeds if id(e) not in keep and e.get("description")] or [e for e in embeds if e.get("description")]
        if not cands:
            break
        e = max(cands, key=lambda x: len(x["description"]))
        lines = e["description"].split("\n")
        over = _total(embeds) - FIT_MAX
        if len(lines) > 1:
            e["description"] = "\n".join(lines[:-1]).rstrip()
        else:
            e["description"] = e["description"][: max(0, len(e["description"]) - max(over, 1))]


def valid_webhook(url: str) -> bool:
    return bool(WEBHOOK_RE.match(str(url or "").strip()))


RADAR_RETRY = (400, 413, 415)     # 附件被拒（消息没发出去）→ 立即改发纯文字一次；网络错误 / 超时 / 5xx 不重发


def with_images(rep: Report, payload: dict, lang: str = "zh", radar_on: bool = True, g: dict | None = None,
                comments: bool | None = None) -> tuple[dict, list]:
    """embed 降级版的图片 → (payload, [(文件名, bytes)])：分图 rank.png（E1 只留图）和 curve.png（E2 = 每人一行短评 + 曲线；
    没有曲线时 E2 只有短评）。embed 的大图框约 400 × 300，所以这里用 400u 的分图，不用整卡。任何一张画不出来 / 超过 1 MB
    都只是少一张；图被 Discord 拒收时 post_discord 改发 `_plain`（完整文字版）。"""
    from . import charts
    es = payload.get("embeds") or []
    if not radar_on or not es or not rated(rep) or (rep.score8 or {}).get("remake"):
        return payload, []
    lang = _lang(lang)
    files = []

    def make(name, fn):
        try:
            data = fn()
        except Exception as e:          # 画图失败不能影响战报本身
            log.info("%s 生成失败：%s", name, e)
            return None
        return data if data and len(data) <= IMG_MAX else None

    plain = json.loads(json.dumps({k: v for k, v in payload.items() if k != "attachments"}))     # 图被拒时重发的完整文字版
    head = charts.head_from_report(rep, lang)
    # 发到 Discord 的分图也不出现第一人称：行里不带「我」，曲线写「本队」
    if rep.mode == "CHERRY":
        rows = [dict(r, me=False) for r in charts.rank_rows_from_report(rep, "all", lang)]
        rank = make("rank.png", lambda: charts.render_arena(rows, lang, head))
    else:
        rows = [dict(r, me=False) for r in charts.rank_rows_from_report(rep, "mine", lang)]
        rank = make("rank.png", lambda: charts.render_rank(rows, lang, len(rep.players), "mine", head))
    curve = None if rep.mode == "CHERRY" else make("curve.png", lambda: charts.render_curve(curve_of(rep), lang, (rep.score8 or {}).get("lane_end"),
                                                                                          me_mark=False))
    if rank:
        say = comments_setting(g) if comments is None else comments
        quote = "\n".join(comment_lines(rep, lang)) if say else ""
        foot = es[0].pop("footer", None)
        es[0] = {"color": es[0].get("color", 0), "image": {"url": "attachment://rank.png"}}
        files.append(("rank.png", rank))
        if quote or curve:
            e2 = {"color": es[0]["color"]}
            if quote:
                e2["description"] = quote[:400]
            if curve:
                e2["image"] = {"url": "attachment://curve.png"}
            es.insert(1, e2)
        if foot:
            es[-1]["footer"] = foot
    elif curve:
        es.insert(1, {"color": es[0].get("color", 0), "image": {"url": "attachment://curve.png"}})
    if curve:
        files.append(("curve.png", curve))
    cap_lines(es)
    if files:
        payload["attachments"] = [{"id": i, "filename": n} for i, (n, _b) in enumerate(files)]
        payload["_plain"] = plain                            # 不发给 Discord：post_discord 取出来备用
    return payload, files


EMBED_LINES = 40            # embed 降级版所有说明合计的行数上限（R210-review 必修 7）
EMBED_TEXT = 2200           # embed 降级版文字合计（ui-spec A6）


def cap_lines(es: list, limit: int = EMBED_LINES) -> None:
    """行数超了 → 从最后一个带标题的段（成就，其次全场列表）的末尾起一行一行去掉，末行换成 …。
    兜底用：成就段按预算生成（ach_text 的 lines），正常不会走到这里。2026-12-18 起这两段不再是 `||剧透||`。"""
    count = lambda: sum(e.get("description", "").count("\n") + 1 for e in es)      # noqa: E731
    for e in reversed(es):
        d = e.get("description", "")
        if not e.get("title") or not d:
            continue
        lines = d.split("\n")
        while count() > limit and len(lines) > 2:
            lines.pop()
            if lines[-1] != "…":
                lines[-1] = "…"
            e["description"] = "\n".join(lines)
        if count() <= limit:
            return


def _strip_radar(payload: dict) -> dict:
    out = dict(payload)
    out.pop("attachments", None)
    es = [{k: v for k, v in e.items() if k != "image"} for e in payload.get("embeds") or []]
    keep = [e for e in es if e.get("title") or e.get("description")]
    for e in es:                                             # 只有图的 embed 去掉后，把它的页脚还给前一个
        if e not in keep and keep:
            for k in ("footer", "timestamp"):
                if k in e and k not in keep[-1]:
                    keep[-1][k] = e[k]
    out["embeds"] = keep
    out.pop("_plain", None)
    return out


V2_QUERY = "?wait=true&with_components=true"
V2_FALLBACK = (400, 403, 405, 413, 415, 422)      # V2 请求被拒（消息没发出去）→ 改发 embed 降级版；401 / 404 = Webhook 没了，429 = 限流，都不重发


def _multipart(url: str, payload: dict, files: list, timeout: float):
    if files:
        return requests.post(url, data={"payload_json": json.dumps(payload, ensure_ascii=False)},
                             files={f"files[{i}]": (n, b, _mime(n)) for i, (n, b) in enumerate(files)}, timeout=max(timeout, 15))
    return requests.post(url, json=payload, timeout=timeout)


def _msg_id(r) -> str:
    try:
        j = r.json()
        mid = str(j.get("id") or "") if isinstance(j, dict) else ""
    except Exception:
        return ""
    return mid if re.fullmatch(r"\d{15,21}", mid) else ""


def edit_discord(url: str, message_id: str, payload: dict, files: list, v2: bool = True, timeout: float = 15,
                 sleep=time.sleep) -> tuple[bool, str]:
    """编辑 Webhook 发出去的那条消息（短评晚到；ui-spec §2.6）：PATCH multipart，`attachments` 只列新图 → 旧图被 Discord 删除；
    重发完整组件树；一定带 `allowed_mentions: {"parse": []}`（编辑也不产生提及）。429 → 按 retry_after 重试一次。"""
    url = str(url or "").strip()
    if not valid_webhook(url) or not re.fullmatch(r"\d{15,21}", str(message_id or "")):
        return False, "bad_url"
    payload = dict(payload, allowed_mentions={"parse": []})
    payload["attachments"] = [dict(a) for a in payload.get("attachments") or [{"id": i, "filename": n} for i, (n, _b) in enumerate(files)]]
    target = f"{url.rstrip('/')}/messages/{message_id}" + ("?with_components=true" if v2 else "")
    try:
        for attempt in (0, 1):
            r = requests.patch(target, data={"payload_json": json.dumps(payload, ensure_ascii=False)},
                               files={f"files[{i}]": (n, b, _mime(n)) for i, (n, b) in enumerate(files)}, timeout=timeout)
            if r.status_code != 429 or attempt:
                break
            try:
                wait_s = float((r.json() or {}).get("retry_after") or 1.0)
            except Exception:
                wait_s = 1.0
            sleep(min(max(wait_s, 0.1), 30.0))
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}"
    return (True, "") if r.status_code in (200, 204) else (False, f"HTTP {r.status_code}")


def post_discord(url: str, payload: dict, timeout: float = 8, png: "bytes | list | None" = None,
                 v2: "tuple | None" = None, info: dict | None = None) -> tuple[bool, str]:
    """v2 = webhook_v2 的 (payload, files)：先发 Components V2 版（`?wait=true&with_components=true`）；被拒（V2_FALLBACK）
    → 改发 embed 降级版 payload（+ png 分图）。embed 版有图：multipart；只有 400 / 413 / 415 时去掉图、用纯文字**恰好**重发一次。
    网络错误、超时、5xx 不重发（可能已经发出去了，避免重复战报）；429 与其他状态照常返回失败。"""
    url = str(url or "").strip()
    if not valid_webhook(url):
        return False, "bad_url"
    payload = dict(payload)
    plain = payload.pop("_plain", None)                      # with_images 备好的完整文字版
    try:
        if v2 and v2[0]:
            r = _multipart(url.rstrip("/") + V2_QUERY, v2[0], list(v2[1] or []), timeout)
            if r.status_code in (200, 204):
                if info is not None:
                    info.update(id=_msg_id(r), v2=True)
                return True, ""
            if r.status_code not in V2_FALLBACK:
                return False, f"HTTP {r.status_code}"
            log.info("Webhook 不接受 Components V2（HTTP %s），改发 embed 版", r.status_code)
        files = [("radar.png", png)] if isinstance(png, (bytes, bytearray)) else list(png or [])
        if info is not None and "wait=" not in url:              # 要拿回消息 id（短评晚到时编辑它）
            url = url + ("&" if "?" in url else "?") + "wait=true"
        if files:
            r = _multipart(url, payload, files, timeout)
            if r.status_code in RADAR_RETRY:
                log.info("图片发送失败，已改发纯文字（HTTP %s）", r.status_code)
                r = requests.post(url, json=plain or _strip_radar(payload), timeout=timeout)
        else:
            r = requests.post(url, json=(plain or _strip_radar(payload)) if "attachments" in payload else payload, timeout=timeout)
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}"
    if r.status_code in (200, 204):
        if info is not None:
            info.update(id=_msg_id(r), v2=False)
        return True, ""
    return False, f"HTTP {r.status_code}"


# ---------- 示例数据（设置页“发送测试”用） ----------
def sample_report() -> Report:
    def pl(name, champ, team, mine, me, win, k, d, a, dmg, taken, heal, heal_team=0, cc=0, gold=12000, party=False):
        cids = {"Lux": 99, "Sona": 37, "Malphite": 54, "Jinx": 222, "Garen": 86, "Ezreal": 81, "Nami": 267,
                "Sion": 14, "Zed": 238, "Brand": 63}
        return PlayerLine(key=name, name=name, champion=champ, champion_id=cids.get(champ, 0), team=team, mine=mine, me=me,
                          win=win, kills=k, deaths=d, assists=a, damage=dmg, taken=taken, mitigated=taken * 0.4,
                          heal=heal, heal_team=heal_team, gold=gold, cc=cc, party=party,
                          s={"TOTAL_TIME_SPENT_DEAD": d * 24 + (k * 3) % 17})
    ps = [
        pl("示例玩家", "Lux", 100, True, True, True, 14, 0, 22, 48210, 18400, 2100, cc=55, gold=14200, party=True),
        pl("队友A", "Sona", 100, True, False, True, 3, 4, 31, 21050, 16200, 9800, 14200, gold=9800, party=True),
        pl("队友B", "Malphite", 100, True, False, True, 6, 5, 25, 26700, 52300, 4100, cc=60, gold=11800),
        pl("队友C", "Jinx", 100, True, False, True, 15, 6, 12, 39900, 21800, 3100, gold=15500),
        pl("队友D", "Garen", 100, True, False, True, 7, 9, 14, 24500, 41800, 8800, gold=12600),
        pl("Enemy1", "Ezreal", 200, False, False, False, 9, 8, 13, 41000, 22000, 2000),
        pl("Enemy2", "Nami", 200, False, False, False, 2, 9, 20, 15000, 19000, 7000, 12000, gold=9100),
        pl("Enemy3", "Sion", 200, False, False, False, 5, 10, 15, 22000, 61000, 6000, cc=70),
        pl("Enemy4", "Zed", 200, False, False, False, 10, 12, 6, 30000, 25000, 3000),
        pl("Enemy5", "Brand", 200, False, False, False, 1, 6, 18, 33000, 17000, 1000, gold=10400),
    ]
    rep = Report(game_id=0, mode="ARAM", length=1234, win=True, players=ps, sample=True)
    assign_titles(rep)
    ps[0].new_hidden = list(ps[0].hidden[:1])
    ps[0].unlocked = ["games_100"]
    rep.party_titles, rep.new_party = ["comeback", "ace_squad"], ["comeback"]
    return rep


def hooks(general: dict) -> list[dict]:
    """设置里的 Discord Webhook 列表（兼容旧版只有一个 discord_webhook 的写法）。"""
    out = []
    for h in general.get("discord_hooks") or []:
        if isinstance(h, dict) and valid_webhook(h.get("url", "")):
            d = {"name": str(h.get("name") or "Discord")[:40], "url": h["url"].strip()}
            if h.get("layout") in ("wide", "tall"):          # 整卡版式按推送目标分别存；没写 = 跟全局 discord_card_layout
                d["layout"] = h["layout"]
            out.append(d)
    old = str(general.get("discord_webhook") or "").strip()
    if old and valid_webhook(old) and not any(h["url"] == old for h in out):
        out.insert(0, {"name": "Discord", "url": old})
    return out


def hook_general(general: dict, url: str) -> dict:
    """发到这个 Webhook 时用的设置：它自己存了整卡版式就用它的，否则用全局的。"""
    lay = next((h.get("layout") for h in hooks(general) if h["url"] == str(url or "").strip()), None)
    return dict(general, discord_card_layout=lay) if lay else general


def target_hook(general: dict) -> dict | None:
    hs = hooks(general)
    want = general.get("discord_target") or ""
    return next((h for h in hs if h["name"] == want), hs[0] if hs else None)


def attach_match(rep: Report, live: dict | None) -> None:
    """R210：把赛后数据管线的结果（live["match"] / ["timeline"] / ["rank"]，LCU 或 Riot API 原样形状都行）
    规范成 V5 形状挂到 Report 上；对不上本局（gameId 不同）的对局详情丢掉。"""
    from . import matchdata
    live = live or {}
    m = matchdata.normalize_match(live.get("match"))
    if m and rep.game_id and int(m["info"].get("gameId") or 0) not in (0, rep.game_id):
        log.info("对局详情不是本局（%s ≠ %s），不用", m["info"].get("gameId"), rep.game_id)
        m = None
    rep.match = m
    rep.timeline = matchdata.normalize_timeline(live.get("timeline")) if m else None
    fill_augments(rep)
    rk = live.get("rank")
    rep.avg_rank = rk if isinstance(rk, dict) and rk.get("tier") else None


def fill_augments(rep: Report) -> None:
    """主线 3 ④c：结算块里没有海克斯的人，用对局详情 participants（按 puuid 对上）的 playerAugment1..6 补上。"""
    info = (rep.match or {}).get("info") if isinstance(rep.match, dict) else None
    parts = (info or {}).get("participants") if isinstance(info, dict) else None
    if not isinstance(parts, list):
        return
    by = {}
    for q in parts:
        if isinstance(q, dict) and q.get("puuid"):
            st = q.get("stats") if isinstance(q.get("stats"), dict) else q
            by[str(q["puuid"])] = AUG.from_stats(st)
    for p in rep.players:
        if not p.augments and p.puuid and by.get(p.puuid):
            p.augments = list(by[p.puuid])


class PostGame:
    """App 用：每局结束时处理一次结算数据。"""

    def __init__(self, cfg, path: str):
        self.cfg = cfg
        self.hof = HallOfFame(path)
        self.last: Report | None = None
        self.music_sec = lambda: 0.0       # P4d：本局期间实际放歌的秒数（App 的计时器；Report.music_sec，gate P4b）
        self.on_recorded = None            # P4d：记完成就之后调用 on_recorded(rep)（party_game / unlocks）
        self.before_record = None          # P6：记成就之前调用 before_record(rep)（压注 / 单挑结算、Report.peers、好友）
        self.voice = None                  # R212：语音播报（voice.VoiceCast；App 设置）。after_game 只开后台线程，不等
        # 2.2 fix R2-S1：赛后自动战报没发出去（被限流 / 连不上…）→ {"seq", "error", "scope", "t"}；App 的 state 带给界面（顶栏芯片 + toast）
        self.report_fail: dict | None = None
        self._fail_seq = 0
        try:                               # R211：评分期望修正（OP.GG 缓存 + 本机校准数据，和名人堂放一起）
            from . import adjust
            self.adjuster = adjust.Adjuster(cfg, os.path.dirname(os.path.abspath(path)) if path else None)
            self.adjuster.startup()        # 启动时清理过期（≥ 1 年 / ≥ 24 个版本）的本机数据和 OP.GG 缓存
        except Exception:
            log.warning("评分期望修正初始化失败，按不修正评分", exc_info=True)
            self.adjuster = None
        try:                               # R210 round 3：短评避开同一个人最近用过的句子（本机小文件，和名人堂放一起）
            from . import commentary
            commentary.set_history(os.path.join(os.path.dirname(os.path.abspath(path)), "commentary_history.json") if path else None)
        except Exception:
            log.debug("短评历史初始化失败", exc_info=True)

    def warm(self, eog: dict, champ_names: dict | None = None, live: dict | None = None) -> None:
        """R211 fix (S4)：结算数据一到（对局详情 / 段位还在路上）就在后台开始取这一局的 OP.GG 条目，
        和等对局详情的时间重叠；`handle()` 里的 `prepare()` 只等还没回来的。立刻返回，不抛。"""
        if self.adjuster is None or not (self.cfg.general or {}).get("opgg_ref", True):
            return
        live = live or {}

        def go():
            try:
                rep = parse(eog, champ_names, live.get("positions"))
                if not rep or self.hof.seen(rep.game_id) or rep.mode in ("PRACTICETOOL", "TUTORIAL"):
                    return
                known, rank = True, None
                pre = live.get("pre")
                if pre is not None and hasattr(pre, "rank_wait"):
                    known, rank = pre.rank_wait(WARM_RANK_WAIT)
                rep.match = rep.timeline = None
                rep.avg_rank = rank if isinstance(rank, dict) and rank.get("tier") else None
                n = self.adjuster.warm(rep, tiers_known=known)
                if n:
                    log.info("赛后提前向 OP.GG 取 %d 条参考数据", n)
            except Exception:
                log.debug("赛后提前取 OP.GG 数据出错", exc_info=True)
        threading.Thread(target=go, daemon=True, name="opgg-warm").start()

    def handle(self, eog: dict, champ_names: dict | None = None, live: dict | None = None) -> Report | None:
        live = live or {}
        rep = parse(eog, champ_names, live.get("positions"))
        if not rep or self.hof.seen(rep.game_id):
            return None
        mark_party(rep, live.get("party"))
        apply_timeline(rep, live.get("events"), live.get("players"))
        try:
            attach_match(rep, live)
        except Exception:                      # 对局详情 / 时间线的形状认不出来：按只有结算数据的局评分，战报照出
            log.warning("对局详情 / 时间线解析出错，这一局只用结算数据", exc_info=True)
            rep.match = rep.timeline = rep.avg_rank = None
        if self.adjuster is not None:          # R211：自己有时间上限（≤ 3 秒），出任何错都只是这一局不修正
            rep.adj = self.adjuster.prepare(rep)
        try:
            from . import commentary
            commentary.set_provider(str(self.cfg.general.get("commentary_provider") or "template"))
        except Exception:
            log.debug("设置评价 provider 失败", exc_info=True)
        try:                                   # 自定义代称（设置 › 战报；只在这台电脑上）：句子池和 AI 短评都读 rep.comment_alias
            from . import comment_alias
            rep.comment_alias = comment_alias.clean(self.cfg.general.get(comment_alias.SETTING))
        except Exception:
            rep.comment_alias = None
        assign_titles(rep)
        try:                                   # 2.2.x：AI 写的每人短评（设置开着 + 有 DeepSeek 密钥）；最多等 ai_comments.TIMEOUT_S，失败用句子池
            from . import ai_comments
            if self.cfg.general.get(ai_comments.SETTING):
                ai_comments.apply(rep, self.cfg.general)
        except Exception:
            log.warning("AI 短评出错，用句子池", exc_info=True)
        roast_privacy(rep, self.cfg.general or {})   # 主线 3 ④b：短评开关关掉 → 公开战报不显示我的惨剧成就
        try:
            rep.music_sec = float(self.music_sec() or 0)
        except Exception:
            log.debug("读取本局放歌秒数失败", exc_info=True)
        if rep.mode not in ("PRACTICETOOL", "TUTORIAL"):
            if self.before_record is not None:
                try:
                    self.before_record(rep)
                except Exception:
                    log.warning("赛后压注 / 单挑结算出错", exc_info=True)
            self.hof.record(rep)
            if self.adjuster is not None:
                self.adjuster.learn(rep)       # 评完之后才记进本机数据：这一局的期望不受它自己影响
            if self.on_recorded is not None:
                try:
                    self.on_recorded(rep)
                except Exception:
                    log.warning("赛后 SS币结算出错", exc_info=True)
        self.last = rep
        me = next((p for p in rep.players if p.me), None)
        if me:
            log.info("本局战报：%s %d/%d/%d，伤害 %s，承伤 %s，治疗 %s，称号 %s %s", me.champion, me.kills, me.deaths,
                     me.assists, _fmt(me.damage), _fmt(me.taken), _fmt(me.heal), me.title, ",".join(me.hidden))
        g = self.cfg.general
        if g.get("discord_report") and rep.mode not in ("PRACTICETOOL", "TUTORIAL"):
            self._auto_send(rep)
        if self.voice is not None:             # R212：主消息发完之后才开始（从不拖战报）；在自己的后台线程里，出任何错都只是这一局不播
            try:
                self.voice.after_game(rep)
            except Exception:
                log.warning("语音播报启动出错", exc_info=True)
        return rep

    def _auto_send(self, rep: Report) -> None:
        """赛后自动发战报。出错不能丢掉这一局（称号 / SS币已经记了，面板还要用 rep）；没发出去 → report_fail（R2-S1）。"""
        try:
            ok, err = self.send(rep, auto=True)
        except Exception:
            log.warning("发送 Discord 战报出错", exc_info=True)
            ok, err = False, "bundle"
        if not ok:
            self._report_failed(rep, err)
        else:
            self.report_fail = None            # 这一局发出去了：顶栏芯片恢复

    def _report_failed(self, rep: Report, err: str) -> None:
        """R2-S1：这一局的战报确实没发出去 → 记下来给界面（日志之外）。机器人的错误码优先（退回 Webhook 也失败时，
        用户更想知道的是"发得太快"而不是 Webhook 的错）。什么都没配（没有机器人也没有 Webhook）→ 不算失败，不提示。"""
        from . import discord_bot
        g = self.cfg.general
        if not discord_bot.configured(g) and not target_hook(g):
            return
        msg = rep.report_msg if isinstance(rep.report_msg, dict) else {}
        code = str(msg.get("bot_err") or err or "unknown").split(":")[0].strip() or "unknown"
        self._fail_seq = getattr(self, "_fail_seq", 0) + 1
        self.report_fail = {"seq": self._fail_seq, "error": code, "scope": str(msg.get("bot_scope") or ""), "t": time.time()}
        log.warning("这一局的战报没发出去（%s）", code)

    def send(self, rep: Report, url: str | None = None, auto: bool = False) -> tuple[bool, str]:
        """WS3：机器人模式（设置齐全）→ 经中转发带按钮的战报；没配好 / 发送失败 → 退回 Webhook（有的话）。
        短评（ui-spec §2.6）：发之前最多等 `commentary.WAIT_S` 秒；没到 → 先发不带短评的卡，`EDIT_S` 秒内到了再编辑原消息一次。"""
        from . import commentary, discord_bot
        g = self.cfg.general
        say = comments_setting(g) and rated(rep) and not (rep.score8 or {}).get("remake")
        if say and not commentary.wait(rep, commentary.WAIT_S):
            log.info("短评还没到，先发不带短评的战报")
        late = say and (rep.comments or {}).get("status") == "pending"
        rep.report_msg = {"t0": time.time()}
        err = ""
        if url is None and discord_bot.configured(g):
            # R210 final：主消息（整卡 + 走势）先发；每人的雷达卡 / 维度明细图在后台画好再补（旧中转：post_info 里当场画好一起发）
            try:
                if discord_bot.voice_target(g) == "" and g.get("discord_official_voice_first"):   # 「我所在的语音频道」还不知道你是谁
                    from . import config as config_mod
                    discord_bot.learn_voice_user(g, save=lambda d: config_mod.save_settings(self.cfg, d, None))
                dr = commentary.for_discord(rep, g)     # 官方机器人（Link 模式）：本机的代称不进这个服务器的战报，只认它自己的 /代称
                data = discord_bot.bundle(dr, g, self.hof.found(), dedup=auto, player_images=False)
                ok, err, info = discord_bot.post_info(g, data, players=lambda: discord_bot.player_pack(commentary.for_discord(rep, g), g))
            except Exception:
                log.warning("Discord 机器人战报打包出错，改用 Webhook", exc_info=True)
                ok, err, info = False, "bundle", {}
            if ok:
                log.info("战报已由 Discord 机器人发出" if not err else "这一局已经有人发到这个频道了，没有重复发")
                if err == "duplicate":
                    rep.report_msg["dup"] = True       # R212 fix：旧中转时语音播报据此让发出战报的那台电脑来播
                if not err and info.get("message_id") and info.get("key"):
                    rep.report_msg.update(bot=True, id=info["message_id"], key=info["key"], attachment="card", rev="base", v=info.get("v") or 3,
                                          channel=info.get("channel_id") or "")
                    if info.get("late"):
                        discord_bot.upload_players_later(g, lambda: commentary.for_discord(rep, g), info)
                    if late:
                        self._edit_later(rep)
                return True, ""
            log.info("Discord 机器人发送失败（%s），改用 Webhook", err)
            rep.report_msg["bot_err"] = err
            if info.get("scope"):
                rep.report_msg["bot_scope"] = info["scope"]
        hook = {"name": "Discord", "url": url} if url else target_hook(g)
        if not hook:
            return False, err or "bad_url"
        ok, err2 = self._post_hook(rep, hook["url"])
        if ok:
            log.info("战报已发到 Discord（%s）", hook["name"])
            if late and rep.report_msg.get("id"):
                self._edit_later(rep)
        else:
            log.info("发送 Discord 战报失败：%s", err2)
        return ok, err2

    def _post_hook(self, rep: Report, url: str) -> tuple[bool, str]:
        """Webhook：Components V2 版（整卡 + 剧透段）在前，embed 降级版（分图）备用；图只在需要时画。"""
        g = hook_general(self.cfg.general, url)
        lang = g.get("language", "zh")
        pack = card_bundle(rep, lang, g)
        v2 = webhook_v2(rep, lang, g, pack)
        pl, files = with_images(rep, self._payload(rep, lang, pack["comments"]), lang, bool(g.get("discord_radar", True)), g,
                                pack["comments"])
        info: dict = {}
        ok, err = post_discord(url, pl, png=files, v2=v2, info=info)
        if ok and info.get("id"):
            card = next((n for n, _b in v2[1] if n.startswith("card-")), "")
            rep.report_msg = dict(rep.report_msg or {"t0": time.time()}, hook=url, id=info["id"], v2=bool(info.get("v2")),
                                  attachment=card, rev=(pack.get("info") or {}).get("rev") or "base")
        return ok, err

    def _payload(self, rep: Report, lang: str, comments: bool | None = None) -> dict:
        return discord_payload(rep, lang, g=self.cfg.general, comments=comments)

    def _edit_later(self, rep: Report) -> None:
        """短评在首发之后才到：后台等到它（最多到首发后 EDIT_S 秒），然后编辑原消息**一次**——重新画整卡替换附件。
        超时 → `comments.status = "late"`，不再补（短评只留给语音）。"""
        from . import commentary

        def run():
            t0 = float((rep.report_msg or {}).get("t0") or time.time())
            got = commentary.wait(rep, max(0.0, t0 + commentary.EDIT_S - time.time()))
            st = rep.comments or {}
            st["received_at"] = round(float(st.get("at") or time.time()) - t0, 1)
            if not got or st.get("status") not in ("ok", "partial") or st["received_at"] > commentary.EDIT_S:
                if st.get("status") in ("pending", "ok", "partial"):
                    st["status"] = "late"
                log.info("短评超过 %d 秒没到，不再补进战报", commentary.EDIT_S)
                return
            try:
                ok, err = self.edit_comments(rep)
                if ok:
                    log.info("短评已补进战报")
                else:
                    log.info("短评补进战报失败：%s", err)
            except Exception:
                log.warning("编辑战报出错", exc_info=True)
        threading.Thread(target=run, name="report-edit", daemon=True).start()

    def edit_comments(self, rep: Report) -> tuple[bool, str]:
        """把带短评的整卡换进已经发出去的那条消息（机器人：经中转；Webhook：PATCH 原消息）。只做一次。"""
        from . import discord_bot
        g = self.cfg.general
        m = rep.report_msg or {}
        if not m.get("id") or m.get("rev") == "cm":
            return False, "no_message"
        if m.get("bot"):
            from . import commentary
            ok, err = discord_bot.edit(g, commentary.for_discord(rep, g), m)
        else:
            g = hook_general(g, m.get("hook", ""))
            lang = g.get("language", "zh")
            pack = card_bundle(rep, lang, g)
            if m.get("v2"):
                payload, files = webhook_v2(rep, lang, g, pack, rev="cm")
                payload.pop("username", None)
            else:
                payload, files = with_images(rep, self._payload(rep, lang, pack["comments"]), lang,
                                             bool(g.get("discord_radar", True)), g, pack["comments"])
                payload.pop("_plain", None)
                payload.pop("username", None)
            ok, err = edit_discord(m["hook"], m["id"], payload, files, v2=bool(m.get("v2")))
            if ok:
                m["attachment"] = next((n for n, _b in files if n.startswith("card-")), m.get("attachment", ""))
        if ok:
            m["rev"] = "cm"
        return ok, err

    def send_test(self, url: str) -> tuple[bool, str]:
        """设置页"发送测试"：上一局（没有就用示例数据），和真正的战报同一条路。"""
        return self._post_hook(self.last or sample_report(), url)

    def send_bot_test(self, overrides: dict | None = None) -> tuple[bool, str]:
        """设置页"发一条试试"：用正在编辑（可能还没落盘）的机器人设置发上一局 / 示例数据，不退回 Webhook。
        2.2 flow：overrides 可带 discord_mode（"official" = 官方机器人，用 Link key；否则按自带机器人，只要 token + 频道，
        不再要求 app_id / public_key）、discord_link_key、relay（界面算好的中转地址：official → 官方中转，自带 → relay_url）。
        出错码：no_relay / bad_link（官方没连上）/ bad_token（自带没填 token）/ bad_channel（没选频道），其余见 discord_bot.ERRORS。"""
        from . import discord_bot
        from .config import discord_relay, official_relay
        g = dict(self.cfg.general)
        over = overrides or {}
        g.update({k: v for k, v in over.items()
                  if k in ("discord_bot_token", "discord_app_id", "discord_public_key", "discord_channel_id", "party_relay",
                           "relay_mode", "discord_link_key", "discord_official_channel_id")})   # 2.2 flow：官方机器人 / 中转模式
        # 2.2 flow：草稿里选的是官方机器人（或已保存的是）→ 用 Link key 发；否则按自带机器人
        mode = over.get("discord_mode") if over.get("discord_mode") in ("bot", "official") else g.get("discord_mode")
        g["discord_mode"] = "official" if mode == "official" else "bot"
        relay = str(over.get("relay") or "").strip().rstrip("/")
        if relay.startswith("https://") and relay != discord_relay(g):
            # 界面给了别的中转（还没落盘的"用自己的中转"）：按它发。官方中转本身走 relay_mode = official 那条路
            if relay == official_relay():
                g["relay_mode"] = "official"
            else:
                g.update(relay_mode="custom", party_relay=relay)
        if not discord_relay(g).startswith("https://"):
            return False, "no_relay"
        if not discord_bot.auth_header(g):
            return False, "bad_link" if g["discord_mode"] == "official" else "bad_token"
        if not discord_bot.SNOWFLAKE_RE.match(discord_bot.channel_id(g)):
            return False, "bad_channel"
        if not discord_bot.configured(g):
            return False, "bad_settings"
        from . import commentary
        rep = commentary.for_discord(self.last or sample_report(), g)
        ok, err, info = discord_bot.post_info(g, discord_bot.bundle(rep, g, self.hof.found(), player_images=False),
                                              players=lambda: discord_bot.player_pack(rep, g))
        if ok and info.get("late"):
            discord_bot.upload_players_later(g, rep, info)
        return ok, err
