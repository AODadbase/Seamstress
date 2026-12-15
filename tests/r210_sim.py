"""R210 测试用的对局模拟器（固定种子）：一局召唤师峡谷按分钟推进，产出三份**客户端原样形状**的数据——

- `eog`：/lol-end-of-game/v1/eog-stats-block（大写下划线 stats，teams[].players[]）
- `match`：/lol-match-history/v1/games/{id}（V4 形状：participants[].stats、participantIdentities、timeline.lane/role）
- `timeline`：/lol-match-history/v1/game-timelines/{id}（V4：frames[].participantFrames{"1"…}、events[]）；
  v5=True 时是 Riot Match-V5 形状（info.frames、damageStats、timeEnemySpentControlled，participants 带 challenges）

击杀有坐标（分路 / 野区 / 龙坑）、打野 gank、辅助游走、龙 / 先锋 / 大龙、推塔、插眼 / 排眼事件；结算数和时间线一致。
"""
from __future__ import annotations

import random

POS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
V4_LANE = {"TOP": ("TOP", "SOLO"), "JUNGLE": ("JUNGLE", "NONE"), "MIDDLE": ("MIDDLE", "SOLO"),
           "BOTTOM": ("BOTTOM", "DUO_CARRY"), "UTILITY": ("BOTTOM", "DUO_SUPPORT")}
# 分路典型点位（蓝方视角会对称到红方）
SPOT = {"TOP": (1500, 10500), "MID": (7400, 7400), "BOT": (10500, 1500), "JG": (4200, 6800), "DRAGON": (9866, 4414),
        "BARON": (5007, 10471), "HERALD": (5007, 10471)}
HOME_ZONE = {"TOP": "TOP", "JUNGLE": "JG", "MIDDLE": "MID", "BOTTOM": "BOT", "UTILITY": "BOT"}
# 每分钟：伤害、承伤、减伤、补刀、金币、控制分、视野分、插眼、队友治疗、护盾
ARCH = {"TOP": (620, 1000, 850, 7.0, 395, 0.9, 0.7, 0.32, 0, 0), "JUNGLE": (500, 950, 750, 5.9, 380, 0.9, 1.1, 0.4, 0, 0),
        "MIDDLE": (780, 680, 250, 7.4, 405, 0.8, 0.75, 0.3, 0, 0), "BOTTOM": (820, 600, 170, 7.9, 420, 0.4, 0.7, 0.35, 0, 0),
        "UTILITY": (320, 580, 300, 1.2, 270, 1.4, 2.3, 1.0, 120, 110)}
NAMES = ("Sona酱", "缝纫机", "Lux", "下路炮台", "格温宝宝", "Enemy1", "Enemy2", "Enemy3", "Enemy4", "Enemy5")


def _mirror(pt, team):
    return pt if team == 100 else (14870 - pt[0], 14980 - pt[1])


def simulate(seed: int = 1, minutes: float = 31.5, win100: bool | None = None, v5: bool = False, game_id: int = 7000000001):
    rng = random.Random(seed)
    win100 = rng.random() < 0.5 if win100 is None else win100
    end_ms = int(minutes * 60000)
    pids = list(range(1, 11))
    team = {p: 100 if p <= 5 else 200 for p in pids}
    role = {p: POS[(p - 1) % 5] for p in pids}
    skill = {p: rng.lognormvariate(0.15 if (team[p] == 100) == win100 else -0.15, 0.25) for p in pids}
    cum = {p: {"gold": 500.0, "xp": 0.0, "cs": 0.0, "jcs": 0.0, "dmg": 0.0, "taken": 0.0, "ctrl": 0.0} for p in pids}
    stat = {p: {"k": 0, "d": 0, "a": 0, "wp": 0, "wk": 0, "dead": 0.0, "longest": 0.0, "since": 0.0} for p in pids}
    frames, events = [], []
    alive_at = {p: 0 for p in pids}
    towers = {100: 0, 200: 0}
    t = 0

    def ev(e):
        events.append(e)
        return e

    def pos_of(zone, t_team):
        base = SPOT[zone]
        if zone in ("TOP", "MID", "BOT", "JG"):
            base = _mirror(base, t_team) if rng.random() < 0.5 else base
        return {"x": int(base[0] + rng.uniform(-700, 700)), "y": int(base[1] + rng.uniform(-700, 700))}

    def kill(ts, killer, victim, assists, pos):
        stat[killer]["k"] += 1
        stat[victim]["d"] += 1
        for a in assists:
            stat[a]["a"] += 1
        cum[killer]["gold"] += 300
        for a in assists:
            cum[a]["gold"] += 150 / max(1, len(assists))
        lvl = min(18, 1 + int(cum[victim]["xp"] / 1000))
        dead = min(60, 6 + lvl * 2.2 + ts / 60000 * 0.6)
        stat[victim]["longest"] = max(stat[victim]["longest"], ts / 1000 - stat[victim]["since"])
        stat[victim]["dead"] += dead
        stat[victim]["since"] = ts / 1000 + dead
        alive_at[victim] = ts + dead * 1000
        ev({"type": "CHAMPION_KILL", "timestamp": ts, "killerId": killer, "victimId": victim,
            "assistingParticipantIds": assists, "position": pos, "bounty": 300, "shutdownBounty": 0})

    def alive(p, ts):
        return alive_at[p] <= ts

    for m in range(0, int(minutes) + 2):
        ts0 = m * 60000
        if ts0 > end_ms:
            ts0 = end_ms
        # 帧（每分钟一个；最后一帧 = 结束时刻）
        pf = {}
        for p in pids:
            c = cum[p]
            d = {"participantId": p, "currentGold": int(c["gold"] * 0.15), "totalGold": int(c["gold"]), "xp": int(c["xp"]),
                 "level": min(18, 1 + int(c["xp"] / 1000)), "minionsKilled": int(c["cs"]), "jungleMinionsKilled": int(c["jcs"]),
                 "position": pos_of(HOME_ZONE[role[p]], team[p])}
            if v5:
                d["damageStats"] = {"totalDamageDoneToChampions": int(c["dmg"]), "totalDamageTaken": int(c["taken"]),
                                    "magicDamageDoneToChampions": int(c["dmg"] * 0.5), "physicalDamageDoneToChampions": int(c["dmg"] * 0.45),
                                    "trueDamageDoneToChampions": int(c["dmg"] * 0.05), "totalDamageDone": int(c["dmg"] * 4)}
                d["timeEnemySpentControlled"] = int(c["ctrl"])
                d["championStats"] = {"health": 1000, "armor": 50}
                d["goldPerSecond"] = 20
            pf[str(p)] = d
        frames.append({"timestamp": ts0, "participantFrames": pf, "events": []})
        if ts0 >= end_ms:
            break
        # 这一分钟的增长
        fight = m >= 15 and rng.random() < 0.35
        for p in pids:
            dm, tk, mi, cs, g, cc, vs, wd, ht, sh = ARCH[role[p]]
            k = skill[p] * rng.uniform(0.7, 1.3)
            early = 0.5 if m < 3 else 1.0
            boost = 1.8 if fight else 1.0
            cum[p]["dmg"] += dm * k * early * boost
            cum[p]["taken"] += tk * rng.uniform(0.7, 1.3) * early * boost
            cum[p]["ctrl"] += cc * 4 * k * boost
            if role[p] == "JUNGLE":
                cum[p]["jcs"] += cs * k * early
            else:
                cum[p]["cs"] += cs * k * early * (1 if m >= 1 else 0)
            cum[p]["gold"] += g * k * early
            cum[p]["xp"] += 600 * k * early
            n_w = int(wd * rng.uniform(0.5, 1.5) + rng.random())
            for _ in range(n_w):
                stat[p]["wp"] += 1
                ev({"type": "WARD_PLACED", "timestamp": ts0 + rng.randint(0, 59999), "creatorId": p, "wardType": "YELLOW_TRINKET"})
            if rng.random() < (0.35 if role[p] in ("UTILITY", "JUNGLE") else 0.1):
                stat[p]["wk"] += 1
                ev({"type": "WARD_KILL", "timestamp": ts0 + rng.randint(0, 59999), "killerId": p, "wardType": "YELLOW_TRINKET"})
        # 击杀：对线期（单杀 / gank / 游走）、之后团战
        n_k = rng.choice((0, 0, 1, 1, 2)) if m >= 3 and not fight else 0
        for _ in range(n_k):
            atk_team = 100 if rng.random() < (0.58 if win100 else 0.42) else 200
            lane = rng.choice(("TOP", "MID", "BOT", "BOT"))
            owners = [p for p in pids if team[p] == atk_team and HOME_ZONE[role[p]] == lane]
            victims = [p for p in pids if team[p] != atk_team and HOME_ZONE[role[p]] == lane]
            ts = ts0 + rng.randint(1000, 58000)
            killer = rng.choice(owners)
            victim = rng.choice(victims)
            if not alive(killer, ts) or not alive(victim, ts):
                continue
            assists = [p for p in owners if p != killer and rng.random() < 0.7]
            jg = next(p for p in pids if team[p] == atk_team and role[p] == "JUNGLE")
            if rng.random() < 0.45 and alive(jg, ts):
                assists.append(jg)                             # gank
            sup = next(p for p in pids if team[p] == atk_team and role[p] == "UTILITY")
            if lane != "BOT" and rng.random() < 0.25 and alive(sup, ts):
                assists.append(sup)                            # 辅助游走
            kill(ts, killer, victim, sorted(set(assists)), pos_of(lane, 100 if rng.random() < 0.5 else 200))
            if rng.random() < 0.15:                            # 反杀 / 换命
                kill(ts + 3000, victim if alive(victim, ts + 3000) else rng.choice(victims), killer, [], pos_of(lane, 100))
        if fight:
            atk_team = 100 if rng.random() < (0.62 if win100 else 0.38) else 200
            spot = rng.choice(("DRAGON", "BARON", "MID", "JG"))
            ts = ts0 + rng.randint(2000, 40000)
            fp = pos_of(spot, 100)
            for j in range(rng.randint(2, 5)):
                side = atk_team if rng.random() < 0.7 else (300 - atk_team)
                ks = [p for p in pids if team[p] == side and alive(p, ts + j * 4000)]
                vs = [p for p in pids if team[p] != side and alive(p, ts + j * 4000)]
                if not ks or not vs:
                    break
                k_ = rng.choice(ks)
                kill(ts + j * 4000, k_, rng.choice(vs), sorted(rng.sample([p for p in ks if p != k_], k=min(len(ks) - 1, rng.randint(1, 4)))),
                     {"x": fp["x"] + rng.randint(-600, 600), "y": fp["y"] + rng.randint(-600, 600)})
            if spot in ("DRAGON", "BARON"):
                mt = "DRAGON" if spot == "DRAGON" else ("BARON_NASHOR" if m >= 20 else "RIFTHERALD")
                ks = [p for p in pids if team[p] == atk_team]
                killer = next(p for p in ks if role[p] == "JUNGLE")
                e = {"type": "ELITE_MONSTER_KILL", "timestamp": ts + 25000, "killerId": killer, "monsterType": mt,
                     "position": {"x": SPOT[spot][0], "y": SPOT[spot][1]}}
                if v5:
                    e["killerTeamId"] = atk_team
                    e["assistingParticipantIds"] = [p for p in ks if p != killer and rng.random() < 0.7]
                ev(e)
        elif m in (6, 12, 18) and rng.random() < 0.8:
            atk_team = 100 if rng.random() < (0.6 if win100 else 0.4) else 200
            jg = next(p for p in pids if team[p] == atk_team and role[p] == "JUNGLE")
            e = {"type": "ELITE_MONSTER_KILL", "timestamp": ts0 + 30000, "killerId": jg,
                 "monsterType": "DRAGON" if m != 12 else "RIFTHERALD", "position": {"x": SPOT["DRAGON"][0], "y": SPOT["DRAGON"][1]}}
            if v5:
                e["killerTeamId"] = atk_team
                e["assistingParticipantIds"] = [p for p in pids if team[p] == atk_team and role[p] in ("BOTTOM", "UTILITY", "MIDDLE")]
            ev(e)
        # 推塔：第一座在 11–16 分钟
        if m >= 11 and rng.random() < (0.5 if m < 16 else 0.3) and sum(towers.values()) < 18:
            atk_team = 100 if rng.random() < (0.65 if win100 else 0.35) else 200
            towers[atk_team] += 1
            lane = rng.choice(("TOP_LANE", "MID_LANE", "BOT_LANE"))
            killer = rng.choice([p for p in pids if team[p] == atk_team])
            ev({"type": "BUILDING_KILL", "timestamp": ts0 + rng.randint(0, 59999), "killerId": killer,
                "teamId": 300 - atk_team, "buildingType": "TOWER_BUILDING", "laneType": lane, "towerType": "OUTER_TURRET",
                "assistingParticipantIds": [], "position": pos_of({"TOP_LANE": "TOP", "MID_LANE": "MID", "BOT_LANE": "BOT"}[lane], 300 - atk_team)})
    events.sort(key=lambda e: e["timestamp"])
    for e in events:
        i = min(len(frames) - 1, int(e["timestamp"] // 60000) + 1)
        frames[i]["events"].append(e)
    for p in pids:
        stat[p]["longest"] = max(stat[p]["longest"], end_ms / 1000 - stat[p]["since"])
    return _emit(seed, rng, game_id, end_ms, win100, team, role, cum, stat, frames, events, v5)


def _emit(seed, rng, game_id, end_ms, win100, team, role, cum, stat, frames, events, v5):
    mins = end_ms / 60000
    pids = sorted(team)
    team_k = {tm: sum(stat[p]["k"] for p in pids if team[p] == tm) for tm in (100, 200)}
    monsters = [e for e in events if e["type"] == "ELITE_MONSTER_KILL"]
    eog_teams = {100: [], 200: []}
    m_parts, idents = [], []
    for p in pids:
        dm, tk, mi, cs, g, cc, vs, wd, ht, sh = ARCH[role[p]]
        c, s = cum[p], stat[p]
        heal_t = ht * mins * rng.uniform(0.6, 1.4)
        shield = sh * mins * rng.uniform(0.6, 1.4)
        vision = vs * mins * rng.uniform(0.7, 1.3)
        mitig = mi * mins * rng.uniform(0.7, 1.3)
        objdmg = (2500 if role[p] == "JUNGLE" else 400) * mins * rng.uniform(0.6, 1.4) / 10
        turret = (250 if role[p] in ("TOP", "BOTTOM") else 120) * mins * rng.uniform(0.4, 1.4)
        st = {"CHAMPIONS_KILLED": s["k"], "NUM_DEATHS": s["d"], "ASSISTS": s["a"],
              "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": int(c["dmg"]), "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": int(c["dmg"] * 0.5),
              "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS": int(c["dmg"] * 0.45), "TRUE_DAMAGE_DEALT_TO_CHAMPIONS": int(c["dmg"] * 0.05),
              "TOTAL_DAMAGE_TAKEN": int(c["taken"]), "TOTAL_DAMAGE_SELF_MITIGATED": int(mitig),
              "TOTAL_HEAL": int(heal_t + 2000), "TOTAL_HEAL_ON_TEAMMATES": int(heal_t),
              "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES": int(shield), "GOLD_EARNED": int(c["gold"]),
              "MINIONS_KILLED": int(c["cs"]), "NEUTRAL_MINIONS_KILLED": int(c["jcs"]),
              "TIME_CCING_OTHERS": int(c["ctrl"] / 4), "TOTAL_TIME_CROWD_CONTROL_DEALT": int(c["ctrl"] * 3),
              "VISION_SCORE": int(vision), "WARD_PLACED": s["wp"], "WARD_KILLED": s["wk"],
              "VISION_WARDS_BOUGHT_IN_GAME": int(mins / (6 if role[p] == "UTILITY" else 14)),
              "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES": int(objdmg + turret), "TOTAL_DAMAGE_DEALT_TO_BUILDINGS": int(turret),
              "TOTAL_DAMAGE_DEALT_TO_TURRETS": int(turret), "TOTAL_TIME_SPENT_DEAD": int(s["dead"]),
              "LONGEST_TIME_SPENT_LIVING": int(s["longest"]), "LEVEL": min(18, 1 + int(c["xp"] / 1000)),
              "TURRETS_KILLED": 0, "LARGEST_KILLING_SPREE": min(s["k"], 3), "WIN": int((team[p] == 100) == win100)}
        puuid = f"puuid-{seed}-{p}"
        name, tag = NAMES[p - 1], "CN1"
        spells = [11, 4] if role[p] == "JUNGLE" else [4, 14 if role[p] != "UTILITY" else 3]
        eog_teams[team[p]].append({"puuid": puuid, "riotIdGameName": name, "riotIdTagLine": tag, "championId": 100 + p,
                                   "championName": f"Champ{p}", "teamId": team[p], "stats": st, "selectedPosition": role[p],
                                   "spell1Id": spells[0], "spell2Id": spells[1], "items": [0] * 7})
        v4 = {"kills": s["k"], "deaths": s["d"], "assists": s["a"], "totalDamageDealtToChampions": int(c["dmg"]),
              "physicalDamageDealtToChampions": int(c["dmg"] * 0.45), "magicDamageDealtToChampions": int(c["dmg"] * 0.5),
              "trueDamageDealtToChampions": int(c["dmg"] * 0.05), "totalDamageTaken": int(c["taken"]),
              "damageSelfMitigated": int(mitig), "totalHeal": int(heal_t + 2000), "goldEarned": int(c["gold"]),
              "totalMinionsKilled": int(c["cs"]), "neutralMinionsKilled": int(c["jcs"]), "timeCCingOthers": int(c["ctrl"] / 4),
              "totalTimeCrowdControlDealt": int(c["ctrl"] * 3), "visionScore": int(vision), "wardsPlaced": s["wp"],
              "wardsKilled": s["wk"], "visionWardsBoughtInGame": st["VISION_WARDS_BOUGHT_IN_GAME"],
              "damageDealtToObjectives": int(objdmg + turret), "damageDealtToTurrets": int(turret),
              "longestTimeSpentLiving": int(s["longest"]), "champLevel": st["LEVEL"], "turretKills": 0,
              "win": (team[p] == 100) == win100, "participantId": p}
        if v5:
            mine = [e for e in monsters if p == e["killerId"] or p in e.get("assistingParticipantIds", [])]
            v4.update({"totalHealsOnTeammates": int(heal_t), "totalDamageShieldedOnTeammates": int(shield),
                       "totalTimeSpentDead": int(s["dead"]), "damageDealtToBuildings": int(turret),
                       "detectorWardsPlaced": st["VISION_WARDS_BOUGHT_IN_GAME"],
                       "challenges": {"effectiveHealAndShielding": int((heal_t + shield) * 0.8),
                                      "killParticipation": round((s["k"] + s["a"]) / max(1, team_k[team[p]]), 3),
                                      "immobilizeAndKillWithAlly": int(c["ctrl"] / 400 * rng.uniform(0.5, 1.5)),
                                      "enemyChampionImmobilizations": int(c["ctrl"] / 80),
                                      "controlWardsPlaced": st["VISION_WARDS_BOUGHT_IN_GAME"],
                                      "saveAllyFromDeath": int(rng.random() * (3 if role[p] == "UTILITY" else 1.2)),
                                      "dragonTakedowns": sum(1 for e in mine if e["monsterType"] == "DRAGON"),
                                      "riftHeraldTakedowns": sum(1 for e in mine if e["monsterType"] == "RIFTHERALD"),
                                      "baronTakedowns": sum(1 for e in mine if e["monsterType"] == "BARON_NASHOR"),
                                      "maxCsAdvantageOnLaneOpponent": rng.randint(0, 40)}})
        lane, rl = V4_LANE[role[p]]
        m_parts.append({"participantId": p, "teamId": team[p], "championId": 100 + p, "spell1Id": spells[0], "spell2Id": spells[1],
                        "stats": v4, "timeline": {"participantId": p, "lane": lane, "role": rl}})
        idents.append({"participantId": p, "player": {"puuid": puuid, "gameName": name, "tagLine": tag, "summonerName": name}})
    eog = {"gameId": game_id, "gameMode": "CLASSIC", "gameLength": int(end_ms / 1000),
           "localPlayer": {"puuid": f"puuid-{seed}-1", "stats": {}},
           "teams": [{"teamId": 100, "isPlayerTeam": True, "isWinningTeam": win100, "players": eog_teams[100]},
                     {"teamId": 200, "isPlayerTeam": False, "isWinningTeam": not win100, "players": eog_teams[200]}]}
    teams = [{"teamId": tm, "win": "Win" if (tm == 100) == win100 else "Fail",
              "dragonKills": sum(1 for e in monsters if e["monsterType"] == "DRAGON" and _team_of(e, team) == tm),
              "baronKills": sum(1 for e in monsters if e["monsterType"] == "BARON_NASHOR" and _team_of(e, team) == tm),
              "riftHeraldKills": sum(1 for e in monsters if e["monsterType"] == "RIFTHERALD" and _team_of(e, team) == tm),
              "towerKills": sum(1 for e in events if e["type"] == "BUILDING_KILL" and e["teamId"] != tm)} for tm in (100, 200)]
    match = {"gameId": game_id, "gameDuration": int(end_ms / 1000), "gameMode": "CLASSIC", "queueId": 420, "mapId": 11,
             "gameVersion": "16.24.1", "participants": m_parts, "participantIdentities": idents, "teams": teams}
    if v5:
        tl = {"metadata": {"matchId": f"CN1_{game_id}"},
              "info": {"frameInterval": 60000, "gameId": game_id, "frames": frames,
                       "participants": [{"participantId": p, "puuid": f"puuid-{seed}-{p}"} for p in pids]}}
    else:
        tl = {"frameInterval": 60000, "frames": frames}
    return {"eog": eog, "match": match, "timeline": tl}


def _team_of(e, team):
    return e.get("killerTeamId") or team.get(e.get("killerId"), 0)
