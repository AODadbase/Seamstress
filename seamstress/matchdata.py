"""赛后数据管线（2.1.0 R210）：完整对局详情 + 时间线 + 对局平均段位。

数据源有两条，产出**同一种形状**（Riot Match-V5 `MatchDto` / `TimelineDto` 的子集），评分（score8.py）只认这一种：

1. 软件开着（2.1.0）：本机客户端 LCU
   - `GET /lol-match-history/v1/games/{gameId}`          → 旧 Match-V4 形状（participants[].stats、participantIdentities、
                                                           participants[].timeline.lane/role、teams[].win = "Win"/"Fail"）
   - `GET /lol-match-history/v1/game-timelines/{gameId}` → V4 时间线（frames[].participantFrames{"1": …}、frames[].events[]）；
                                                           新客户端可能已是 V5（info.frames、damageStats），两种都收
   - `GET /lol-ranked/v1/ranked-stats/{puuid}`           → queueMap.RANKED_SOLO_5x5.tier / division
2. 常驻服务（2.1.1，以后）：Riot API `match/v5/matches/{matchId}` 与 `/timeline` 直接就是 V5，`normalize_*` 原样收下。

两条都拿不到（客户端还没写进对局历史、自定义模式没有时间线……）→ `from_eog()` 用结算数据（eog-stats-block）拼出
同形状的参与者字段；时间线为 None，评分里依赖时间线的小维度不参与（权重按剩下的重新分配）。

字段对照、哪些是代替项，写在 gates/R210.md。
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 结算（eog）字段 → V5 参与者字段
# eog 的 stats 是大写下划线（CHAMPIONS_KILLED），有的客户端版本是驼峰；两种都认。
EOG_TO_V5 = {
    "kills": ("CHAMPIONS_KILLED", "kills"),
    "deaths": ("NUM_DEATHS", "deaths"),
    "assists": ("ASSISTS", "assists"),
    "totalDamageDealtToChampions": ("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions"),
    "physicalDamageDealtToChampions": ("PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS", "physicalDamageDealtToChampions"),
    "magicDamageDealtToChampions": ("MAGIC_DAMAGE_DEALT_TO_CHAMPIONS", "magicDamageDealtToChampions"),
    "trueDamageDealtToChampions": ("TRUE_DAMAGE_DEALT_TO_CHAMPIONS", "trueDamageDealtToChampions"),
    "totalDamageTaken": ("TOTAL_DAMAGE_TAKEN", "totalDamageTaken"),
    "damageSelfMitigated": ("TOTAL_DAMAGE_SELF_MITIGATED", "damageSelfMitigated"),
    "totalHeal": ("TOTAL_HEAL", "totalHeal"),
    "totalHealsOnTeammates": ("TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates"),
    "totalDamageShieldedOnTeammates": ("TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES", "totalDamageShieldedOnTeammates"),
    "goldEarned": ("GOLD_EARNED", "goldEarned"),
    "totalMinionsKilled": ("MINIONS_KILLED", "totalMinionsKilled"),
    "neutralMinionsKilled": ("NEUTRAL_MINIONS_KILLED", "neutralMinionsKilled"),
    "timeCCingOthers": ("TIME_CCING_OTHERS", "timeCCingOthers"),
    "totalTimeCCDealt": ("TOTAL_TIME_CROWD_CONTROL_DEALT", "totalTimeCCDealt", "totalTimeCrowdControlDealt"),
    "visionScore": ("VISION_SCORE", "visionScore"),
    "wardsPlaced": ("WARD_PLACED", "wardsPlaced"),
    "wardsKilled": ("WARD_KILLED", "wardsKilled"),
    "visionWardsBoughtInGame": ("VISION_WARDS_BOUGHT_IN_GAME", "visionWardsBoughtInGame"),
    "damageDealtToObjectives": ("TOTAL_DAMAGE_DEALT_TO_OBJECTIVES", "damageDealtToObjectives"),
    "damageDealtToBuildings": ("TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "damageDealtToBuildings"),
    "damageDealtToTurrets": ("TOTAL_DAMAGE_DEALT_TO_TURRETS", "damageDealtToTurrets"),
    "totalTimeSpentDead": ("TOTAL_TIME_SPENT_DEAD", "TIME_SPENT_DEAD", "totalTimeSpentDead"),
    "longestTimeSpentLiving": ("LONGEST_TIME_SPENT_LIVING", "longestTimeSpentLiving"),
    "champLevel": ("LEVEL", "CHAMP_LEVEL", "champLevel"),
    "turretKills": ("TURRETS_KILLED", "turretsKilled", "turretKills"),
}
# V4（LCU 对局历史）stats 里名字和 V5 不同的字段
V4_RENAME = {"totalTimeCrowdControlDealt": "totalTimeCCDealt"}
NUM = (int, float)


def _num(v):
    return float(v) if isinstance(v, NUM) and not isinstance(v, bool) else None


def from_eog_stats(s: dict) -> dict:
    """eog stats → V5 参与者字段（只放读得到的）。"""
    out = {}
    s = s if isinstance(s, dict) else {}
    for k5, keys in EOG_TO_V5.items():
        for k in keys:
            v = _num(s.get(k))
            if v is not None:
                out[k5] = v
                break
    return out


# ---------------------------------------------------------------- 对局详情：V4 / V5 → V5
def _v4_position(tl: dict) -> str:
    lane, role = str((tl or {}).get("lane") or "").upper(), str((tl or {}).get("role") or "").upper()
    if lane in ("MID", "MIDDLE"):
        return "MIDDLE"
    if lane == "TOP":
        return "TOP"
    if lane == "JUNGLE":
        return "JUNGLE"
    if lane in ("BOTTOM", "BOT"):
        return "UTILITY" if "SUPPORT" in role else "BOTTOM" if "CARRY" in role else ""
    return ""


def normalize_match(raw) -> dict | None:
    """LCU（V4 形状）或 Riot API（V5）对局详情 → V5 子集 `{"metadata": {...}, "info": {...}}`；认不出返回 None。"""
    if not isinstance(raw, dict):
        return None
    if isinstance(raw.get("info"), dict) and isinstance(raw["info"].get("participants"), list):
        info = dict(raw["info"])
        info["participants"] = [dict(p) for p in info["participants"] if isinstance(p, dict)]
        dur = _num(info.get("gameDuration")) or 0.0
        # V5：2020-10 之后 gameDuration 是秒；之前是毫秒（有 gameEndTimestamp 才是秒）
        if "gameEndTimestamp" not in info and dur > 30000:
            dur /= 1000
        info["gameDuration"] = dur
        return {"metadata": dict(raw.get("metadata") or {}), "info": info, "source": raw.get("source") or "v5"}
    parts = raw.get("participants")
    if not isinstance(parts, list) or not parts:
        return None
    ident = {}
    for it in raw.get("participantIdentities") or []:
        if isinstance(it, dict):
            ident[it.get("participantId")] = it.get("player") or {}
    out_p = []
    for p in parts:
        if not isinstance(p, dict):
            continue
        st = dict(p.get("stats") or {})
        for a, b in V4_RENAME.items():
            if a in st and b not in st:
                st[b] = st.pop(a)
        pl = ident.get(p.get("participantId")) or {}
        q = {k: v for k, v in st.items() if not isinstance(v, (dict, list))}
        q.update({"participantId": int(p.get("participantId") or 0), "teamId": int(p.get("teamId") or 0),
                  "championId": int(p.get("championId") or 0),
                  "puuid": str(pl.get("puuid") or ""),
                  "riotIdGameName": str(pl.get("gameName") or pl.get("summonerName") or ""),
                  "riotIdTagline": str(pl.get("tagLine") or ""),
                  "summoner1Id": int(p.get("spell1Id") or 0), "summoner2Id": int(p.get("spell2Id") or 0),
                  "teamPosition": _v4_position(p.get("timeline") or {}),
                  "win": bool(st.get("win"))})
        if isinstance(st.get("challenges"), dict):
            q["challenges"] = dict(st["challenges"])
        out_p.append(q)
    teams = []
    for t in raw.get("teams") or []:
        if not isinstance(t, dict):
            continue
        teams.append({"teamId": int(t.get("teamId") or 0), "win": str(t.get("win")).lower() in ("win", "true"),
                      "objectives": {"baron": {"kills": int(t.get("baronKills") or 0)},
                                     "dragon": {"kills": int(t.get("dragonKills") or 0)},
                                     "riftHerald": {"kills": int(t.get("riftHeraldKills") or 0)},
                                     "tower": {"kills": int(t.get("towerKills") or 0), "first": bool(t.get("firstTower"))},
                                     "inhibitor": {"kills": int(t.get("inhibitorKills") or 0)}}})
    dur = _num(raw.get("gameDuration")) or 0.0
    if dur > 30000:
        dur /= 1000
    info = {"gameId": int(raw.get("gameId") or 0), "gameDuration": dur, "gameMode": str(raw.get("gameMode") or ""),
            "queueId": int(raw.get("queueId") or 0), "mapId": int(raw.get("mapId") or 0),
            "gameVersion": str(raw.get("gameVersion") or ""), "participants": out_p, "teams": teams}
    return {"metadata": {"participants": [p["puuid"] for p in out_p]}, "info": info, "source": "lcu-v4"}


# ---------------------------------------------------------------- 时间线：V4 / V5 → V5
def normalize_timeline(raw) -> dict | None:
    """`{"info": {"frameInterval", "frames": [{timestamp, participantFrames{"1": …}, events[]}], "participants"}}`。
    帧少于 2 个（没法切分）→ None。事件按 timestamp 排序；ELITE_MONSTER_KILL 补 killerTeamId（V4 没有）。"""
    if not isinstance(raw, dict):
        return None
    src = raw.get("info") if isinstance(raw.get("info"), dict) else raw
    frames = src.get("frames")
    if not isinstance(frames, list) or len(frames) < 2:
        return None
    out = []
    team_of = {}
    for f in frames:
        if not isinstance(f, dict):
            continue
        pf = {}
        raw_pf = f.get("participantFrames") or {}
        items = raw_pf.items() if isinstance(raw_pf, dict) else ((str(x.get("participantId")), x) for x in raw_pf if isinstance(x, dict))
        for k, v in items:
            if isinstance(v, dict):
                pid = int(v.get("participantId") or k or 0)
                if pid > 0:
                    pf[str(pid)] = dict(v, participantId=pid)
        evs = sorted((dict(e) for e in f.get("events") or [] if isinstance(e, dict)), key=lambda e: _num(e.get("timestamp")) or 0)
        out.append({"timestamp": _num(f.get("timestamp")) or 0.0, "participantFrames": pf, "events": evs})
    if len(out) < 2:
        return None
    out.sort(key=lambda f: f["timestamp"])
    parts = [dict(p) for p in src.get("participants") or [] if isinstance(p, dict)]
    for p in parts:
        team_of[int(p.get("participantId") or 0)] = int(p.get("teamId") or (100 if int(p.get("participantId") or 0) <= 5 else 200))
    for f in out:
        for e in f["events"]:
            if e.get("type") == "ELITE_MONSTER_KILL" and not e.get("killerTeamId"):
                k = int(e.get("killerId") or 0)
                if k:
                    e["killerTeamId"] = team_of.get(k) or (100 if k <= 5 else 200)
    return {"info": {"frameInterval": _num(src.get("frameInterval")) or 60000.0, "frames": out, "participants": parts},
            "source": "v5" if "info" in raw else "lcu"}


# ---------------------------------------------------------------- 对局平均段位
TIERS = ("IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER")
DIVS = ("IV", "III", "II", "I")
APEX = 7                                    # MASTER 起没有小段
TIER_ZH = {"IRON": "黑铁", "BRONZE": "青铜", "SILVER": "白银", "GOLD": "黄金", "PLATINUM": "铂金", "EMERALD": "翡翠",
           "DIAMOND": "钻石", "MASTER": "大师", "GRANDMASTER": "宗师", "CHALLENGER": "王者"}


def tier_value(tier: str, div: str = "") -> float | None:
    t = str(tier or "").upper()
    if t not in TIERS:
        return None
    i = TIERS.index(t)
    if i >= APEX:
        return APEX * 4 + (i - APEX) * 4.0
    d = str(div or "").upper()
    return i * 4 + (DIVS.index(d) if d in DIVS else 0)


def tier_of(v: float) -> dict:
    v = max(0.0, float(v))
    if v >= APEX * 4:
        i = min(len(TIERS) - 1, APEX + int(round((v - APEX * 4) / 4)))
        return {"tier": TIERS[i], "division": ""}
    i = int(round(v))
    return {"tier": TIERS[min(APEX - 1, i // 4)], "division": DIVS[i % 4]}


def solo_rank(stats) -> tuple[str, str] | None:
    """`/lol-ranked/v1/ranked-stats/{puuid}` → (tier, division)；单双排没定级 → 灵活组排；都没有 → None。"""
    if not isinstance(stats, dict):
        return None
    qm = stats.get("queueMap") if isinstance(stats.get("queueMap"), dict) else {}
    qs = {q.get("queueType"): q for q in stats.get("queues") or [] if isinstance(q, dict)}
    for qt in ("RANKED_SOLO_5x5", "RANKED_FLEX_SR"):
        q = qm.get(qt) or qs.get(qt) or {}
        if str(q.get("tier") or "").upper() in TIERS:
            return str(q["tier"]).upper(), str(q.get("division") or "").upper()
    return None


def average_rank(ranks: list) -> dict | None:
    """[(tier, div) | None] → {"tier", "division", "n"}（n = 有段位的人数）；没人有段位 → None（"未知"）。"""
    vals = [tier_value(*r) for r in ranks if r]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    out = tier_of(sum(vals) / len(vals))
    out["n"] = len(vals)
    return out


def rank_text(r: dict | None, lang: str = "zh") -> str:
    if not r:
        return "未知" if lang == "zh" else "unknown"
    t = r.get("tier", "")
    name = TIER_ZH.get(t, t) if lang == "zh" else t.title()
    return f"{name} {r.get('division')}".strip() if r.get("division") else name


# ---------------------------------------------------------------- LCU 拉取
MATCH_TRIES, MATCH_WAIT = 6, 3.0              # 对局历史常在结算后几秒才写进去：最多等约 15 秒


def fetch_lcu(lcu, game_id: int, puuids=(), wait=None, tries: int = MATCH_TRIES) -> dict:
    """{"match": V5 | None, "timeline": V5 | None, "rank": {...} | None}。每一项失败都只是 None，不抛。
    wait(秒) 用来等待重试（测试传假的；None = time.sleep）。"""
    wait = wait or time.sleep
    out = {"match": None, "timeline": None, "rank": None}
    if not game_id:
        return out
    for i in range(max(1, tries)):
        try:
            out["match"] = normalize_match(lcu.get(f"/lol-match-history/v1/games/{int(game_id)}"))
        except Exception as e:
            log.debug("对局详情还没好（%s）", e)
        if out["match"]:
            break
        if i + 1 < tries:
            wait(MATCH_WAIT)
    try:
        out["timeline"] = normalize_timeline(lcu.get(f"/lol-match-history/v1/game-timelines/{int(game_id)}"))
    except Exception as e:
        log.info("读不到本局时间线（%s），评分退回结算数据", e)
    if out["match"] and not puuids:
        puuids = [p.get("puuid") for p in out["match"]["info"]["participants"] if p.get("puuid")]
    ranks = []
    for pu in list(dict.fromkeys(x for x in puuids or () if x))[:16]:
        try:
            ranks.append(solo_rank(lcu.get(f"/lol-ranked/v1/ranked-stats/{pu}")))
        except Exception:
            ranks.append(None)
    out["rank"] = average_rank(ranks)
    log.info("赛后数据：对局详情 %s，时间线 %s，平均段位 %s", "有" if out["match"] else "无",
             "有" if out["timeline"] else "无", rank_text(out["rank"]))
    return out
