"""match-v5（MatchDto）+ timeline（TimelineDto）→ `seamstress.postgame.Report`，之后的评分 / 称号 / 短评 / 画图全部复用客户端代码。

做法：把 MatchDto 拼成客户端结算数据（eog-stats-block）的形状交给 `postgame.parse`（它本来就认驼峰字段名），
把 timeline 的事件翻成 Live Client 事件交给 `postgame.apply_timeline`，再用 `postgame.attach_match` 挂上原样的 V5 详情和时间线
（score8 本来就收 V5：`matchdata.normalize_match` / `normalize_timeline`），最后 `postgame.assign_titles`。

**match_id 统一**：`rep.game_id = info.gameId`（纯数字，和客户端 LCU 的 gameId 是同一个数）。`discord_bot.bundle(dedup=True)`
发给中转的 `match_id = str(rep.game_id)`，客户端和云端对同一局给出同一个字符串（不是 match-v5 的 "NA1_123…"），
中转按 `dd:<频道>:<match_id>` 去重，同一局在同一个频道只发一次。语音认领（/discord/voice）同理。

**视角**：没有"我"。看谁绑定了：绑定的人最多的那一队（斗魂 = 那个小队）当"我们这一队"（rep.mine / 整卡上的那一队），
同队的绑定者是开黑队友（party；只有一个人时没有组队称号）。峡谷 / 大乱斗里所有人 `me = False`（整卡上不出"我"标记）；
斗魂里第一个绑定者 `me = True`（小队划分 `postgame.squad` 靠它）。

**降级（客户端独有、这里拿不到的）**：
- 名人堂 / 成就 / 本局首次解锁（`unlocked`、`new_hidden`、`hof_found`）、SS币、押注、单挑、
  房间成员（peers）、本局放歌秒数——都在用户自己电脑上，云端没有 → 战报里没有成就按钮内容 / 押注段落。
- 名人堂称号（fame）：2.5.0 起由 `main.CloudBot.fetch_titles` 从中转取本队绑定者装备的（离线称号），不在这里。
- 只给"我"的称号（titles 里 `p.me` 才判的那些）：云端没有"我"，不发。
- 对局平均段位（rep.avg_rank，客户端读 LCU ranked-stats）：要 10 次 league-v4 请求，云端不查 → 整卡上没有段位那一行。
- 评分期望修正（adjust：OP.GG 缓存 + 本机校准）：不用，按默认基线评分。
- 战报卡上的短评只用模板（commentary provider = template）。语音可以用 AI 版（env 里的 DeepSeek / Azure 密钥，voice.cloud_clip）。
- Live Client 事件里才有的：偷龙 / 偷大龙（`Stolen`）→ 一律当没偷；被防御塔 / 小兵处决（timeline 里 killerId = 0，分不出来）
  → 只当"死了"，不计 by_turret / by_minion；Ace 只在 timeline 有 KILL_ACE 时才有。
- 位置：用 V5 的 teamPosition / individualPosition（客户端还有选人阶段的位置，这里没有）。
"""
from __future__ import annotations

import logging

from seamstress import postgame as P

log = logging.getLogger(__name__)

DRAGON_TYPES = {"ELDER_DRAGON": "Elder", "FIRE_DRAGON": "Fire", "WATER_DRAGON": "Water", "EARTH_DRAGON": "Earth",
                "AIR_DRAGON": "Air", "HEXTECH_DRAGON": "Hextech", "CHEMTECH_DRAGON": "Chemtech"}
MONSTERS = {"BARON_NASHOR": "BaronKill", "RIFTHERALD": "HeraldKill", "HORDE": "HordeKill", "DRAGON": "DragonKill"}
LANES = {"TOP_LANE": "L0", "MID_LANE": "C", "BOT_LANE": "R"}


def _tag(p: dict) -> str:
    # 官方 MatchDto 是 riotIdTagline（小写 l）；有的封装写成 riotIdTagLine：两种都认
    return str(p.get("riotIdTagline") or p.get("riotIdTagLine") or "")


def _name(p: dict) -> str:
    return str(p.get("riotIdGameName") or p.get("summonerName") or "?")


def _group(p: dict, arena: bool) -> int:
    if arena:
        return int(p.get("playerSubteamId") or p.get("subteamId") or 0) or int(p.get("teamId") or 0)
    return int(p.get("teamId") or 0)


def eog_of(match: dict, linked_puuids) -> dict | None:
    """MatchDto → 结算数据形状（postgame.parse 的输入）。linked_puuids = 绑定了的人（决定视角）。"""
    info = (match or {}).get("info") or {}
    parts = [p for p in info.get("participants") or [] if isinstance(p, dict)]
    if not parts:
        return None
    arena = str(info.get("gameMode") or "") == "CHERRY"
    linked = [str(x) for x in linked_puuids or () if x]
    count: dict = {}
    for p in parts:
        if p.get("puuid") in linked:
            g = _group(p, arena)
            count[g] = count.get(g, 0) + 1
    order = [_group(p, arena) for p in parts]
    mine = max(count, key=lambda g: (count[g], -order.index(g))) if count else order[0]
    anchor = next((p.get("puuid") for p in parts if p.get("puuid") in linked and _group(p, arena) == mine), "")
    teams: dict = {}
    for p in parts:
        g = _group(p, arena)
        t = teams.setdefault(g, {"teamId": g, "isPlayerTeam": g == mine, "isWinningTeam": bool(p.get("win")), "players": []})
        t["players"].append({
            "puuid": p.get("puuid") or "", "riotIdGameName": _name(p), "riotIdTagLine": _tag(p),
            "championId": int(p.get("championId") or 0), "championName": str(p.get("championName") or ""),
            "teamId": g, "teamPosition": p.get("teamPosition") or "", "individualPosition": p.get("individualPosition") or "",
            "playerSubteamId": int(p.get("playerSubteamId") or 0),
            "items": [int(p.get(f"item{i}") or 0) for i in range(7)],
            "spell1Id": int(p.get("summoner1Id") or 0), "spell2Id": int(p.get("summoner2Id") or 0),
            # V5 字段本来就是驼峰（kills / totalDamageDealtToChampions …），postgame._stat 两种名字都认
            "stats": {k: v for k, v in p.items() if isinstance(v, (int, float)) and not isinstance(v, bool)},
        })
    return {"gameId": int(info.get("gameId") or 0), "gameMode": str(info.get("gameMode") or ""),
            "gameLength": float(info.get("gameDuration") or 0), "queueId": info.get("queueId"),
            # 斗魂要一个"我"才分得出小队；其他模式不设（整卡上没有"我"标记）
            "localPlayer": {"puuid": anchor if arena else "", "stats": {}},
            "teams": list(teams.values())}


def live_events(timeline: dict | None, match: dict) -> list:
    """TimelineDto 的事件 → Live Client 事件（postgame.apply_timeline 的输入）。名字用 riotIdGameName（和 eog_of 一致）。"""
    info = (timeline or {}).get("info") or {}
    parts = ((match or {}).get("info") or {}).get("participants") or []
    names = {int(p.get("participantId") or 0): _name(p) for p in parts if isinstance(p, dict)}
    team = {int(p.get("participantId") or 0): int(p.get("teamId") or 0) for p in parts if isinstance(p, dict)}
    out: list = []
    first_tower = True
    n_struct = 0

    def nm(pid) -> str:
        return names.get(int(pid or 0), "")

    for f in info.get("frames") or []:
        for e in (f or {}).get("events") or []:
            if not isinstance(e, dict):
                continue
            typ, t = e.get("type"), float(e.get("timestamp") or 0) / 1000.0
            assist = [nm(x) for x in e.get("assistingParticipantIds") or [] if nm(x)]
            if typ == "CHAMPION_KILL":
                # killerId = 0：被防御塔 / 小兵 / 野怪处决，timeline 分不出是哪一种 → 不当任何人的击杀（降级）
                out.append({"EventName": "ChampionKill", "EventTime": t, "KillerName": nm(e.get("killerId")),
                            "VictimName": nm(e.get("victimId")), "Assisters": assist})
            elif typ == "CHAMPION_SPECIAL_KILL":
                kt = e.get("killType")
                if kt == "KILL_FIRST_BLOOD":
                    out.append({"EventName": "FirstBlood", "EventTime": t, "Recipient": nm(e.get("killerId"))})
                elif kt == "KILL_MULTI":
                    out.append({"EventName": "Multikill", "EventTime": t, "KillerName": nm(e.get("killerId")),
                                "KillStreak": int(e.get("multiKillLength") or 0)})
                elif kt == "KILL_ACE":
                    tm = team.get(int(e.get("killerId") or 0), 0)
                    out.append({"EventName": "Ace", "EventTime": t, "Acer": nm(e.get("killerId")),
                                "AcingTeam": "ORDER" if tm == 100 else "CHAOS" if tm == 200 else ""})
            elif typ == "ELITE_MONSTER_KILL":
                ev = MONSTERS.get(str(e.get("monsterType") or ""))
                if not ev:
                    continue
                d = {"EventName": ev, "EventTime": t, "KillerName": nm(e.get("killerId")), "Assisters": assist,
                     "Stolen": "False"}                     # timeline 没有"偷"的标记（降级）
                if ev == "DragonKill":
                    d["DragonType"] = DRAGON_TYPES.get(str(e.get("monsterSubType") or ""), "")
                out.append(d)
            elif typ == "BUILDING_KILL":
                tower = e.get("buildingType") == "TOWER_BUILDING"
                if not tower and e.get("buildingType") != "INHIBITOR_BUILDING":
                    continue
                n_struct += 1
                owner = "T1" if int(e.get("teamId") or 0) == 100 else "T2"     # teamId = 被推的建筑属于哪一队
                lane = LANES.get(str(e.get("laneType") or ""), "C")
                name = f"{'Turret' if tower else 'Barracks'}_{owner}_{lane}_{n_struct:02d}_A"
                killer = nm(e.get("killerId")) or "Minion_cloud"
                if tower and first_tower and nm(e.get("killerId")):
                    out.append({"EventName": "FirstBrick", "EventTime": t, "KillerName": killer})
                if tower:
                    first_tower = False
                out.append({"EventName": "TurretKilled" if tower else "InhibKilled", "EventTime": t, "KillerName": killer,
                            ("TurretKilled" if tower else "InhibKilled"): name, "Assisters": assist})
    return out


def build_report(match: dict, timeline: dict | None, linked_puuids, language: str = "zh", scope=None) -> P.Report | None:
    """MatchDto + TimelineDto（可以是 None）→ 打好分、分好称号的 Report；认不出 → None。
    scope = 这一局要发去的服务器 id（自动战报）→ 短评按这几个服务器的「频道历史」避开最近用过的句子并记下；
    None（/最近战绩 之类只看数据）→ 不读不记历史。"""
    eog = eog_of(match, linked_puuids)
    if not eog:
        return None
    rep = P.parse(eog)
    if rep is None:
        return None
    linked = {str(x) for x in linked_puuids or () if x}
    P.mark_party(rep, {"puuids": [p.key for p in rep.mine if p.key in linked]})
    rep.bound = {p.key for p in rep.mine if p.key in linked}      # 成就段只给绑定者（路人不显示；一个人绑定也算）
    try:
        P.apply_timeline(rep, live_events(timeline, match) if timeline else None, None)
    except Exception:
        log.warning("时间线事件整理出错，这一局只用对局详情", exc_info=True)
    try:
        P.attach_match(rep, {"match": match, "timeline": timeline})
    except Exception:
        log.warning("对局详情 / 时间线解析出错，这一局只用结算字段", exc_info=True)
        rep.match = rep.timeline = rep.avg_rank = None
    info = match.get("info") or {}
    end = info.get("gameEndTimestamp") or 0
    rep.t = float(end) / 1000.0 if end else 0.0
    try:
        from seamstress import commentary
        commentary.set_provider("template")
    except Exception:
        log.debug("设置短评 provider 失败", exc_info=True)
    if scope:
        import hashlib
        rep.comment_scope = "g" + hashlib.sha256(("|".join(sorted(str(x) for x in scope))).encode()).hexdigest()[:12]
        rep.channel_only = True                 # 云端只记频道历史（局的散列 + 句子 id），不在服务器上按玩家存东西
    else:
        rep.no_history = True
    P.assign_titles(rep)
    return rep


def match_id(rep: P.Report) -> str:
    """发给中转的 match_id（去重 / 语音认领用）：和客户端一样是 gameId 的十进制字符串。"""
    return str(int(rep.game_id or 0))
