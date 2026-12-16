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


# ---------------------------------------------------------------- 时间线：V4 / LCU / V5 → V5
# 真实客户端（LCU）返回的时间线没人抓到过样本，所以这里**宽进**：V5（info.frames、damageStats）、V4 / LCU
# （顶层 frames；每个事件把所有字段都带上，没有的填 "" / 0 / (0, 0)）两种都收；事件类型不分大小写 / 下划线；
# id 可以是字符串；participantFrames 可以是字典或列表。认不出的事件原样留着（评分只看认识的几种）。
EVENT_TYPES = ("CHAMPION_KILL", "ELITE_MONSTER_KILL", "BUILDING_KILL", "WARD_PLACED", "WARD_KILL", "TURRET_PLATE_DESTROYED",
               "CHAMPION_SPECIAL_KILL", "DRAGON_SOUL_GIVEN", "GAME_END", "ITEM_PURCHASED", "LEVEL_UP", "SKILL_LEVEL_UP")
_ETYPE = {t.replace("_", ""): t for t in EVENT_TYPES}
_ID_KEYS = ("killerId", "victimId", "creatorId", "participantId", "teamId", "killerTeamId")
MONSTERS = {"DRAGON": "DRAGON", "ELDERDRAGON": "DRAGON", "BARONNASHOR": "BARON_NASHOR", "BARON": "BARON_NASHOR",
            "RIFTHERALD": "RIFTHERALD", "HERALD": "RIFTHERALD", "HORDE": "HORDE", "VOIDGRUB": "HORDE", "VOIDGRUBS": "HORDE",
            "ATAKHAN": "ATAKHAN"}


def _key(v) -> str:
    return "".join(ch for ch in str(v or "").upper() if ch.isalnum())


def _to_int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _event(e: dict) -> dict:
    out = {k: v for k, v in e.items() if v not in ("", None)}
    out["type"] = _ETYPE.get(_key(e.get("type") or e.get("eventType")), str(e.get("type") or e.get("eventType") or "").upper())
    out["timestamp"] = _num(e.get("timestamp")) or _to_int(e.get("timestamp"))
    for k in _ID_KEYS:
        if k in out:
            out[k] = _to_int(out[k])
    if "assistingParticipantIds" in out:
        ids = out["assistingParticipantIds"]
        out["assistingParticipantIds"] = [x for x in (_to_int(a) for a in ids) if x > 0] if isinstance(ids, (list, tuple)) else []
    pos = out.get("position")
    if not (isinstance(pos, dict) and _num(pos.get("x")) is not None and _num(pos.get("y")) is not None
            and (pos.get("x") or pos.get("y"))):
        out.pop("position", None)                      # LCU：没有坐标的事件写成 (0, 0)
    if out["type"] == "ELITE_MONSTER_KILL":
        mk = _key(out.get("monsterType"))
        if mk == "ELDERDRAGON":
            out["monsterSubType"] = "ELDER_DRAGON"
        out["monsterType"] = MONSTERS.get(mk, str(out.get("monsterType") or "").upper())
        out["monsterSubType"] = str(out.get("monsterSubType") or "").upper()
    if out["type"] == "BUILDING_KILL":
        bt, lt = _key(out.get("buildingType")), _key(out.get("laneType"))
        out["buildingType"] = "TOWER_BUILDING" if "TOWER" in bt or "TURRET" in bt else "INHIBITOR_BUILDING" if "INHIB" in bt else str(out.get("buildingType") or "").upper()
        out["laneType"] = {"TOPLANE": "TOP_LANE", "TOP": "TOP_LANE", "MIDLANE": "MID_LANE", "MID": "MID_LANE", "MIDDLE": "MID_LANE",
                           "BOTLANE": "BOT_LANE", "BOT": "BOT_LANE", "BOTTOM": "BOT_LANE"}.get(lt, "")
    return out


def normalize_timeline(raw) -> dict | None:
    """`{"info": {"frameInterval", "frames": [{timestamp, participantFrames{"1": …}, events[]}], "participants"}}`。
    帧少于 2 个（没法切分）→ None。事件按 timestamp 排序；ELITE_MONSTER_KILL 补 killerTeamId（V4 / LCU 没有）。"""
    if not isinstance(raw, dict):
        return None
    src = next((raw[k] for k in ("info", "timeline") if isinstance(raw.get(k), dict) and isinstance(raw[k].get("frames"), list)), raw)
    frames = src.get("frames")
    if not isinstance(frames, list) or len(frames) < 2:
        return None
    interval = _num(src.get("frameInterval")) or 60000.0
    out = []
    team_of = {}
    for i, f in enumerate(frames):
        if not isinstance(f, dict):
            continue
        pf = {}
        raw_pf = f.get("participantFrames") or {}
        items = raw_pf.items() if isinstance(raw_pf, dict) else ((str(x.get("participantId")), x) for x in raw_pf if isinstance(x, dict))
        for k, v in items:
            if isinstance(v, dict):
                pid = _to_int(v.get("participantId")) or _to_int(k)
                if pid > 0:
                    pf[str(pid)] = dict(v, participantId=pid)
        evs = sorted((_event(e) for e in f.get("events") or [] if isinstance(e, dict)), key=lambda e: e["timestamp"])
        ts = _num(f.get("timestamp"))
        out.append({"timestamp": ts if ts is not None else i * interval, "participantFrames": pf, "events": evs})
    if len(out) < 2:
        return None
    out.sort(key=lambda f: f["timestamp"])
    if 0 < out[-1]["timestamp"] < 6000:                # 时间写成了秒（一局不可能只有 6 秒）
        for f in out:
            f["timestamp"] *= 1000.0
            for e in f["events"]:
                e["timestamp"] *= 1000.0
    parts = [dict(p) for p in src.get("participants") or [] if isinstance(p, dict)]
    for p in parts:
        pid = _to_int(p.get("participantId"))
        team_of[pid] = _to_int(p.get("teamId")) or (100 if pid <= 5 else 200)
    for f in out:
        for e in f["events"]:
            if e.get("type") == "ELITE_MONSTER_KILL" and not e.get("killerTeamId"):
                k = _to_int(e.get("killerId"))
                if k:
                    e["killerTeamId"] = team_of.get(k) or (100 if k <= 5 else 200)
    return {"info": {"frameInterval": interval, "frames": out, "participants": parts},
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
MATCH_TRIES, MATCH_WAIT = 3, 2.0              # 对局历史常在结算后几秒才写进去：峡谷最多再等 2 × 2 秒；其他模式不等
RANK_FAILS = 2                                # 段位连续查不到 2 次就不再查
RANK_JOIN = 3.0                               # 对局详情到手后，最多再等段位线程 3 秒
PREFETCH_WAIT = {"sr": 8.0}                   # 赛后流程最多为这份数据等多久（秒）；没列出的模式 1.5 秒


def _profile(mode: str, queue_id: int = 0) -> str:
    from . import score8
    return score8.profile_of(mode, queue_id)


def _ranks(lcu, puuids, out: dict, on_rank=None) -> None:
    ranks, fails = [], 0
    for pu in list(dict.fromkeys(x for x in puuids or () if x))[:16]:
        try:
            ranks.append(solo_rank(lcu.get(f"/lol-ranked/v1/ranked-stats/{pu}")))
            fails = 0
        except Exception:
            ranks.append(None)
            fails += 1
            if fails >= RANK_FAILS:
                break
    out["rank"] = average_rank(ranks)
    if on_rank is not None:
        on_rank(out["rank"])


def fetch_lcu(lcu, game_id: int, puuids=(), wait=None, tries: int | None = None, mode: str = "", queue_id: int = 0,
              raw: dict | None = None, on_rank=None) -> dict:
    """{"match": V5 | None, "timeline": V5 | None, "rank": {...} | None}。每一项失败都只是 None，不抛。
    wait(秒) 用来等待重试（测试传假的；None = time.sleep）。

    只有召唤师峡谷才取时间线 / 段位、才重试；大乱斗、斗魂和其他模式只试一次对局详情，不等。
    段位在另一条线程里和对局详情**同时**查，不串行。raw = 调试用：把客户端的原始返回放进这个字典（不改动）。
    on_rank(段位) = 段位一查完就回调（R211 fix：OP.GG 提前取数要用段位档，不用等对局详情）。"""
    import threading
    wait = wait or time.sleep
    out = {"match": None, "timeline": None, "rank": None}
    if not game_id:
        return out
    rift = _profile(mode, queue_id) == "sr"
    tries = max(1, tries if tries is not None else (MATCH_TRIES if rift else 1))
    rk = None
    if rift and puuids:
        rk = threading.Thread(target=_ranks, args=(lcu, puuids, out, on_rank), daemon=True, name="postgame-rank")
        rk.start()
    for i in range(tries):
        try:
            got = lcu.get(f"/lol-match-history/v1/games/{int(game_id)}")
            if raw is not None:
                raw["match"] = got
            out["match"] = normalize_match(got)
        except Exception as e:
            log.debug("对局详情还没好（%s）", e)
        if out["match"]:
            break
        if i + 1 < tries:
            wait(MATCH_WAIT)
    if out["match"]:                                   # 对局详情里的模式 / 队列比调用方传的可靠
        info = out["match"]["info"]
        rift = _profile(info.get("gameMode") or mode, _to_int(info.get("queueId")) or queue_id) == "sr"
    if rift:
        try:
            got = lcu.get(f"/lol-match-history/v1/game-timelines/{int(game_id)}")
            if raw is not None:
                raw["timeline"] = got
            out["timeline"] = normalize_timeline(got)
        except Exception as e:
            log.info("读不到本局时间线（%s），评分退回结算数据", e)
        if rk is None:
            pus = puuids or [p.get("puuid") for p in (out["match"] or {"info": {"participants": []}})["info"]["participants"] if p.get("puuid")]
            if pus:
                rk = threading.Thread(target=_ranks, args=(lcu, pus, out, on_rank), daemon=True, name="postgame-rank")
                rk.start()
    if rk is not None:
        rk.join(RANK_JOIN)
    log.info("赛后数据：对局详情 %s，时间线 %s，平均段位 %s", "有" if out["match"] else "无",
             "有" if out["timeline"] else "无", rank_text(out["rank"]))
    return out


class Prefetch:
    """赛后数据在**另一条线程**里取（不占赛后流程）：进入结算阶段就开始，结算数据到手时取现成的结果，最多再等
    `PREFETCH_WAIT`（峡谷 8 秒，其余模式 1.5 秒）；超时就用已经拿到的部分（没拿到的按 None，评分退回结算数据）。"""

    def __init__(self, lcu, game_id: int, puuids=(), mode: str = "", queue_id: int = 0, wait=None):
        import threading
        self.game_id, self.mode, self.queue_id = int(game_id or 0), str(mode or ""), int(queue_id or 0)
        self.out: dict = {}
        self.raw: dict = {}
        self.rank = None
        self.rank_done = threading.Event()        # 段位查完了（或这一局不查 / 管线结束了）
        self._th = threading.Thread(target=self._run, args=(lcu, list(puuids or ()), wait), daemon=True, name="postgame-data")
        self._th.start()

    def _got_rank(self, rank) -> None:
        self.rank = rank
        self.rank_done.set()

    def _run(self, lcu, puuids, wait) -> None:
        try:
            self.out = fetch_lcu(lcu, self.game_id, puuids, wait=wait, mode=self.mode, queue_id=self.queue_id, raw=self.raw,
                                 on_rank=self._got_rank)
        except Exception:
            log.warning("赛后数据管线出错", exc_info=True)
        finally:
            if not self.rank_done.is_set():
                self.rank = (self.out or {}).get("rank")
                self.rank_done.set()

    def rank_wait(self, timeout: float) -> tuple[bool, dict | None]:
        """(段位查完了没有, 平均段位)。最多等 timeout 秒。"""
        done = self.rank_done.wait(max(0.0, timeout))
        return done, (self.rank if done else None)

    def result(self, timeout: float | None = None) -> dict:
        if timeout is None:
            timeout = PREFETCH_WAIT.get(_profile(self.mode, self.queue_id), 1.5)
        self._th.join(max(0.0, timeout))
        if self._th.is_alive():
            log.info("赛后数据还没取完，先用结算数据评分")
        return dict(self.out)


def dump_raw(path: str, eog, raw: dict | None) -> bool:
    """调试：把上一局的结算块 + 客户端原始对局详情 / 时间线写到本机文件（含真实名字和 puuid，**只留在本机**，
    软件不会上传；需要时由用户自己发给开发者）。写失败只记日志。"""
    import json
    import os
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"note": "Seamstress debug dump: raw LCU data of the last game. Contains real names / puuids; kept on this machine only.",
                       "t": int(time.time()), "eog": eog, "match": (raw or {}).get("match"), "timeline": (raw or {}).get("timeline")},
                      f, ensure_ascii=False)
        os.replace(tmp, path)
        log.info("调试：上一局的客户端原始数据已写到 %s（只在本机）", path)
        return True
    except Exception:
        log.warning("写调试数据失败", exc_info=True)
        return False
