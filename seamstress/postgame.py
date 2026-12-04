"""赛后战报：读客户端结算数据（eog-stats-block），给队友安排称号 / 隐藏称号 / 成就，发到 Discord。

数据全部来自英雄联盟客户端自己的结算界面（LCU，只读），和结算页上大家都能看到的内容一样，
不读内存、不碰游戏进程。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field

import requests

log = logging.getLogger(__name__)

WEBHOOK_RE = re.compile(r"^https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+/?$")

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
           "hidden": "隐藏称号", "ach": "成就解锁", "enemy": "对面", "footer": "Seamstress 赛后战报",
           "you": "（我）", "sample": "（测试消息，这是一局示例数据）"},
    "en": {"victory": "Victory", "defeat": "Defeat", "dmg": "dmg", "taken": "taken", "heal": "heal",
           "hidden": "Hidden title", "ach": "Achievements unlocked", "enemy": "Enemy team",
           "footer": "Seamstress post-game report", "you": " (me)", "sample": "(Test message with sample data)"},
}


def _lang(lang: str) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


# ---------- 解析结算数据 ----------
def _stat(s: dict, *keys, default=0.0) -> float:
    for k in keys:
        v = s.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return float(default)


@dataclass
class PlayerLine:
    key: str                  # puuid（没有时用名字），成就按它记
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
    gold: float = 0
    cs: float = 0
    cc: float = 0             # 控制时长（秒）
    turrets: float = 0
    vision: float = 0
    pentas: int = 0
    quadras: int = 0
    spree: int = 0
    title: str = ""           # 普通称号 id
    mvp: bool = False
    hidden: list = field(default_factory=list)
    unlocked: list = field(default_factory=list)


@dataclass
class Report:
    game_id: int
    mode: str
    length: float             # 秒
    win: bool
    players: list
    sample: bool = False

    @property
    def mine(self) -> list:
        return [p for p in self.players if p.mine]

    @property
    def others(self) -> list:
        return [p for p in self.players if not p.mine]


def parse(eog: dict, champ_names: dict | None = None) -> Report | None:
    """把 /lol-end-of-game/v1/eog-stats-block 整理成 Report；数据不完整返回 None。"""
    if not isinstance(eog, dict):
        return None
    teams = eog.get("teams") or []
    if not teams:
        return None
    champ_names = champ_names or {}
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
            champ = p.get("championName") or champ_names.get(cid) or (f"#{cid}" if cid else "?")
            me = bool((me_puuid and puuid == me_puuid) or (me_sid and p.get("summonerId") == me_sid))
            players.append(PlayerLine(
                key=puuid or gname, name=str(gname), champion=str(champ), champion_id=cid,
                team=int(t.get("teamId") or p.get("teamId") or 0), mine=mine, me=me, win=twin,
                kills=int(_stat(s, "CHAMPIONS_KILLED", "kills")),
                deaths=int(_stat(s, "NUM_DEATHS", "deaths")),
                assists=int(_stat(s, "ASSISTS", "assists")),
                damage=_stat(s, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions"),
                taken=_stat(s, "TOTAL_DAMAGE_TAKEN", "totalDamageTaken"),
                mitigated=_stat(s, "TOTAL_DAMAGE_SELF_MITIGATED", "damageSelfMitigated"),
                heal=_stat(s, "TOTAL_HEAL", "totalHeal"),
                heal_team=_stat(s, "TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates")
                          + _stat(s, "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES", "totalDamageShieldedOnTeammates"),
                gold=_stat(s, "GOLD_EARNED", "goldEarned"),
                cs=_stat(s, "MINIONS_KILLED", "totalMinionsKilled") + _stat(s, "NEUTRAL_MINIONS_KILLED", "neutralMinionsKilled"),
                cc=_stat(s, "TIME_CCING_OTHERS", "timeCCingOthers"),
                turrets=_stat(s, "TOTAL_DAMAGE_DEALT_TO_TURRETS", "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "damageDealtToTurrets"),
                vision=_stat(s, "VISION_SCORE", "visionScore"),
                pentas=int(_stat(s, "PENTA_KILLS", "pentaKills")),
                quadras=int(_stat(s, "QUADRA_KILLS", "quadraKills")),
                spree=int(_stat(s, "LARGEST_KILLING_SPREE", "largestKillingSpree")),
            ))
    if not players:
        return None
    if my_win is None:
        st = (local.get("stats") or {})
        my_win = bool(st.get("WIN"))
        for p in players:          # 找不到“我方”标记时，按自己所在队伍算
            if p.me:
                for q in players:
                    q.mine = q.team == p.team
    length = _stat(eog, "gameLength", default=0)
    if length > 10000:          # 有的版本是毫秒
        length /= 1000
    return Report(game_id=int(eog.get("gameId") or 0), mode=str(eog.get("gameMode") or ""),
                  length=length, win=bool(my_win), players=players)


# ---------- 称号 ----------
# 每局按队内表现排名，每人一个不重复的称号。score 越接近 1 越贴切；need 是最低门槛。
TITLES = {
    "carry":    {"zh": "输出机器", "en": "Damage Machine", "icon": "🔥"},
    "tank":     {"zh": "人肉沙包", "en": "Punching Bag", "icon": "🛡️"},
    "healer":   {"zh": "奶妈本妈", "en": "Team Mom", "icon": "💚"},
    "slayer":   {"zh": "人头收割者", "en": "Head Collector", "icon": "🗡️"},
    "helper":   {"zh": "助攻之王", "en": "Assist King", "icon": "🤝"},
    "rich":     {"zh": "峡谷富哥", "en": "Big Spender", "icon": "💰"},
    "cc":       {"zh": "控制狂魔", "en": "Control Freak", "icon": "🧊"},
    "wrecker":  {"zh": "拆迁办主任", "en": "Demolition Crew", "icon": "🏗️"},
    "eyes":     {"zh": "真眼大师", "en": "All-Seeing Eye", "icon": "👁️"},
    "survivor": {"zh": "苟命专家", "en": "Survivor", "icon": "🐢"},
    "courier":  {"zh": "峡谷快递员", "en": "Delivery Service", "icon": "📦"},
    "vibes":    {"zh": "气氛组", "en": "Vibe Check", "icon": "🎉"},
}

HIDDEN = {
    "penta":      {"zh": "五杀传说", "en": "Pentakill Legend", "icon": "🌟"},
    "deathless":  {"zh": "不死之身", "en": "Untouchable", "icon": "😇"},
    "one_man":    {"zh": "一个人的战争", "en": "One-Man Army", "icon": "⚔️"},
    "tragic":     {"zh": "虽败犹荣", "en": "Tragic Hero", "icon": "🥀"},
    "pacifist":   {"zh": "和平主义者", "en": "Pacifist", "icon": "🕊️"},
    "wall":       {"zh": "叹息之墙", "en": "The Wall", "icon": "🧱"},
    "fountain":   {"zh": "生命之泉", "en": "Fountain of Life", "icon": "⛲"},
    "godlike":    {"zh": "超神", "en": "Godlike", "icon": "⚡"},
    "respawn":    {"zh": "复活币用光了", "en": "Out of Extra Lives", "icon": "💀"},
    "tourist":    {"zh": "峡谷观光客", "en": "Sightseer", "icon": "📸"},
}

ACHIEVEMENTS = {
    "debut":       {"zh": "初次登场", "en": "Debut", "icon": "🎬", "hidden": False},
    "regular":     {"zh": "老面孔（50 局）", "en": "Regular (50 games)", "icon": "🎟️", "hidden": False},
    "aram_20":     {"zh": "大乱斗常客（20 局）", "en": "ARAM Regular (20 games)", "icon": "❄️", "hidden": False},
    "streak_5":    {"zh": "五连胜", "en": "5 Wins in a Row", "icon": "🔥", "hidden": False},
    "million":     {"zh": "累计百万伤害", "en": "Million Damage Club", "icon": "💥", "hidden": False},
    "big_hit":     {"zh": "单局八万伤害", "en": "80k Damage Game", "icon": "🎯", "hidden": False},
    "big_heal":    {"zh": "单局为队友治疗三万", "en": "30k Team Healing", "icon": "🩹", "hidden": False},
    "penta":       {"zh": "五杀！", "en": "Pentakill!", "icon": "🌟", "hidden": True},
    "flawless":    {"zh": "零死亡胜利", "en": "Flawless Victory", "icon": "💎", "hidden": True},
    "tilt":        {"zh": "心态崩了（五连败）", "en": "Tilted (5 Losses in a Row)", "icon": "🌀", "hidden": True},
    "speedrun":    {"zh": "速通（15 分钟内获胜）", "en": "Speedrun (win under 15 min)", "icon": "⏱️", "hidden": True},
    "marathon":    {"zh": "马拉松（超过 45 分钟）", "en": "Marathon (over 45 min)", "icon": "🏃", "hidden": True},
}


def _share(v: float, top: float) -> float:
    return v / top if top > 0 else 0.0


def assign_titles(rep: Report) -> None:
    """给每个队伍的成员分配称号（同队不重复），并标出 MVP 和隐藏称号。"""
    by_team: dict[int, list] = {}
    for p in rep.players:
        by_team.setdefault(p.team, []).append(p)
    rift = rep.mode in ("CLASSIC", "SWIFTPLAY", "")
    all_top_dmg = max((p.damage for p in rep.players), default=0)
    for team in by_team.values():
        mx = lambda f: max((f(p) for p in team), default=0)  # noqa: E731
        top = {k: mx(f) for k, f in {
            "dmg": lambda p: p.damage, "taken": lambda p: p.taken + p.mitigated, "heal": lambda p: p.heal_team,
            "kills": lambda p: p.kills, "assists": lambda p: p.assists, "gold": lambda p: p.gold,
            "cc": lambda p: p.cc, "turrets": lambda p: p.turrets, "vision": lambda p: p.vision,
            "deaths": lambda p: p.deaths}.items()}
        cand = []
        for p in team:
            kda = (p.kills + p.assists) / max(1, p.deaths)
            rules = {
                "carry": (_share(p.damage, top["dmg"]), p.damage > 0),
                "tank": (_share(p.taken + p.mitigated, top["taken"]), p.taken > 0),
                "healer": (_share(p.heal_team, top["heal"]), p.heal_team >= 3000),
                "slayer": (_share(p.kills, top["kills"]), p.kills >= 5),
                "helper": (_share(p.assists, top["assists"]), p.assists >= 8),
                "rich": (_share(p.gold, top["gold"]) * 0.95, p.gold > 0),
                "cc": (_share(p.cc, top["cc"]), p.cc >= 20),
                "wrecker": (_share(p.turrets, top["turrets"]), rift and p.turrets >= 3000),
                "eyes": (_share(p.vision, top["vision"]), rift and p.vision >= 20),
                "survivor": (min(1.0, kda / 6) if p.deaths <= 2 else 0, p.deaths <= 2),
                "courier": (_share(p.deaths, top["deaths"]), p.deaths >= 7),
            }
            for tid, (score, ok) in rules.items():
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
            if not p.title:
                p.title = "vibes"
        # MVP：输出、承伤、治疗、参团的综合分
        team_k = max(1, sum(p.kills for p in team))

        def perf(p):
            return (0.4 * _share(p.damage, top["dmg"]) + 0.2 * _share(p.taken + p.mitigated, top["taken"])
                    + 0.15 * _share(p.heal_team, top["heal"]) + 0.25 * (p.kills + p.assists) / team_k
                    - 0.03 * p.deaths)
        if len(team) > 1:
            max(team, key=perf).mvp = True
        team_dmg = sum(p.damage for p in team) or 1
        for p in team:
            h = []
            if p.pentas:
                h.append("penta")
            if p.deaths == 0 and p.kills + p.assists >= 10:
                h.append("deathless")
            if len(team) >= 4 and p.damage / team_dmg >= 0.40:
                h.append("one_man")
            if not p.win and p.damage > 0 and p.damage == all_top_dmg:
                h.append("tragic")
            if p.kills == 0 and p.assists >= 15:
                h.append("pacifist")
            if p.taken + p.mitigated >= 100000:
                h.append("wall")
            if p.heal_team >= 20000:
                h.append("fountain")
            if p.spree >= 8:
                h.append("godlike")
            if p.deaths >= 15:
                h.append("respawn")
            if len(team) >= 4 and rep.length >= 600 and p.damage / team_dmg < 0.08:
                h.append("tourist")
            p.hidden = h


# ---------- 成就（按玩家累计，存在本地） ----------
class History:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}
        self.data.setdefault("games", [])
        self.data.setdefault("players", {})

    def seen(self, game_id: int) -> bool:
        return bool(game_id) and any(g.get("id") == game_id for g in self.data["games"])

    def record(self, rep: Report) -> None:
        """记下这一局，给我方每个人更新累计数据并解锁成就（写进 p.unlocked）。"""
        with self.lock:
            if rep.sample or self.seen(rep.game_id):
                return
            self.data["games"].append({"id": rep.game_id, "mode": rep.mode, "win": rep.win,
                                       "len": round(rep.length), "t": int(time.time())})
            self.data["games"] = self.data["games"][-500:]
            for p in rep.mine:
                st = self.data["players"].setdefault(p.key, {"unlocked": {}})
                st["name"] = p.name
                st["games"] = st.get("games", 0) + 1
                st["wins"] = st.get("wins", 0) + (1 if p.win else 0)
                st["streak"] = (max(0, st.get("streak", 0)) + 1) if p.win else (min(0, st.get("streak", 0)) - 1)
                st["damage"] = st.get("damage", 0) + p.damage
                if rep.mode in ("ARAM", "KIWI"):
                    st["aram"] = st.get("aram", 0) + 1
                checks = {
                    "debut": st["games"] >= 1,
                    "regular": st["games"] >= 50,
                    "aram_20": st.get("aram", 0) >= 20,
                    "streak_5": st["streak"] >= 5,
                    "million": st["damage"] >= 1_000_000,
                    "big_hit": p.damage >= 80000,
                    "big_heal": p.heal_team >= 30000,
                    "penta": p.pentas > 0,
                    "flawless": p.win and p.deaths == 0,
                    "tilt": st["streak"] <= -5,
                    "speedrun": p.win and 0 < rep.length < 900,
                    "marathon": rep.length > 2700,
                }
                for aid, ok in checks.items():
                    if ok and aid not in st["unlocked"]:
                        st["unlocked"][aid] = int(time.time())
                        p.unlocked.append(aid)
            self._save()

    def _save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            log.warning("保存战报记录失败", exc_info=True)


# ---------- Discord ----------
def _fmt(n: float) -> str:
    return f"{int(round(n)):,}"


def _title_text(p: PlayerLine, lang: str) -> str:
    t = TITLES.get(p.title, TITLES["vibes"])
    s = f"{t['icon']} {t[lang]}"
    return ("👑 MVP · " + s) if p.mvp else s


def discord_payload(rep: Report, lang: str = "zh", show_enemy: bool = True) -> dict:
    lang = _lang(lang)
    tx = TEXT[lang]
    mode = MODE_NAMES[lang].get(rep.mode, rep.mode or "?")
    mins, secs = divmod(int(rep.length), 60)
    head = f"{'🏆' if rep.win else '💔'} {tx['victory'] if rep.win else tx['defeat']} · {mode} · {mins}:{secs:02d}"
    fields = []
    mine = sorted(rep.mine, key=lambda p: (-p.mvp, -p.damage))
    for p in mine:
        name = f"{_title_text(p, lang)} — {p.name}{tx['you'] if p.me else ''} · {p.champion}"
        val = (f"**{p.kills}/{p.deaths}/{p.assists}** · ⚔️ {_fmt(p.damage)} {tx['dmg']} · "
               f"🛡️ {_fmt(p.taken)} {tx['taken']} · 💚 {_fmt(p.heal)} {tx['heal']}")
        if p.hidden:
            colon, sep = ("：", "、") if lang == "zh" else (": ", ", ")
            val += "\n✨ " + tx["hidden"] + colon + sep.join(f"{HIDDEN[h]['icon']} {HIDDEN[h][lang]}" for h in p.hidden)
        fields.append({"name": name[:256], "value": val[:1024], "inline": False})
    unlocks = [(p, a) for p in mine for a in p.unlocked]
    if unlocks:
        lines = [f"{ACHIEVEMENTS[a]['icon']} **{p.name}** · {ACHIEVEMENTS[a][lang]}" + (" 🔓" if ACHIEVEMENTS[a]["hidden"] else "")
                 for p, a in unlocks]
        fields.append({"name": "🎖️ " + tx["ach"], "value": "\n".join(lines)[:1024], "inline": False})
    if show_enemy and rep.others:
        lines = [f"{_title_text(p, lang)} · {p.champion} · {p.kills}/{p.deaths}/{p.assists} · ⚔️ {_fmt(p.damage)}"
                 for p in sorted(rep.others, key=lambda p: -p.damage)]
        fields.append({"name": tx["enemy"], "value": "\n".join(lines)[:1024], "inline": False})
    embed = {"title": head[:256], "color": 0x3BA55D if rep.win else 0xED4245,
             "fields": fields[:25], "footer": {"text": tx["footer"]}}
    if rep.sample:
        embed["description"] = tx["sample"]
    return {"username": "Seamstress", "embeds": [embed]}


def valid_webhook(url: str) -> bool:
    return bool(WEBHOOK_RE.match(str(url or "").strip()))


def post_discord(url: str, payload: dict, timeout: float = 8) -> tuple[bool, str]:
    url = str(url or "").strip()
    if not valid_webhook(url):
        return False, "bad_url"
    try:
        r = requests.post(url, json=payload, timeout=timeout)
    except requests.RequestException as e:
        return False, f"network: {e.__class__.__name__}"
    if r.status_code in (200, 204):
        return True, ""
    return False, f"HTTP {r.status_code}"


# ---------- 示例数据（设置页“发送测试”用） ----------
def sample_report() -> Report:
    def pl(name, champ, team, mine, me, win, k, d, a, dmg, taken, heal, heal_team=0, cc=0, gold=12000):
        return PlayerLine(key=name, name=name, champion=champ, champion_id=0, team=team, mine=mine, me=me,
                          win=win, kills=k, deaths=d, assists=a, damage=dmg, taken=taken, mitigated=taken * 0.4,
                          heal=heal, heal_team=heal_team, gold=gold, cc=cc)
    ps = [
        pl("示例玩家", "Lux", 100, True, True, True, 14, 3, 22, 48210, 18400, 2100, cc=55),
        pl("队友A", "Sona", 100, True, False, True, 3, 4, 31, 21050, 16200, 9800, 14200),
        pl("队友B", "Malphite", 100, True, False, True, 6, 5, 25, 26700, 52300, 4100, cc=60),
        pl("队友C", "Jinx", 100, True, False, True, 15, 6, 12, 39900, 21800, 3100, gold=15500),
        pl("队友D", "Garen", 100, True, False, True, 7, 9, 14, 24500, 41800, 8800),
        pl("Enemy1", "Ezreal", 200, False, False, False, 9, 8, 13, 41000, 22000, 2000),
        pl("Enemy2", "Nami", 200, False, False, False, 2, 9, 20, 15000, 19000, 7000, 12000),
        pl("Enemy3", "Sion", 200, False, False, False, 5, 10, 15, 22000, 61000, 6000, cc=70),
        pl("Enemy4", "Zed", 200, False, False, False, 10, 12, 6, 30000, 25000, 3000),
        pl("Enemy5", "Brand", 200, False, False, False, 1, 6, 18, 33000, 17000, 1000),
    ]
    rep = Report(game_id=0, mode="ARAM", length=1234, win=True, players=ps, sample=True)
    assign_titles(rep)
    ps[0].unlocked = ["debut"]
    return rep


class PostGame:
    """App 用：每局结束时处理一次结算数据。"""

    def __init__(self, cfg, history_path: str):
        self.cfg = cfg
        self.history = History(history_path)
        self.last: Report | None = None

    def handle(self, eog: dict, champ_names: dict | None = None) -> Report | None:
        rep = parse(eog, champ_names)
        if not rep:
            return None
        if self.history.seen(rep.game_id):
            return None
        assign_titles(rep)
        self.history.record(rep)
        self.last = rep
        me = next((p for p in rep.players if p.me), None)
        if me:
            log.info("本局战报：%s %d/%d/%d，伤害 %s，承伤 %s，治疗 %s", me.champion, me.kills, me.deaths, me.assists,
                     _fmt(me.damage), _fmt(me.taken), _fmt(me.heal))
        g = self.cfg.general
        if g.get("discord_report") and g.get("discord_webhook") and rep.mode not in ("PRACTICETOOL", "TUTORIAL"):
            ok, err = post_discord(g["discord_webhook"],
                                   discord_payload(rep, g.get("language", "zh"), g.get("discord_enemy", True)))
            log.info("战报已发到 Discord" if ok else "发送 Discord 战报失败：%s", err)
        return rep

    def send_test(self, url: str) -> tuple[bool, str]:
        rep = self.last or sample_report()
        g = self.cfg.general
        return post_discord(url, discord_payload(rep, g.get("language", "zh"), g.get("discord_enemy", True)))
