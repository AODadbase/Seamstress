"""P4c 测试共用：真实形状的 v2 对局（10 人满统计 + Live Client 事件 → parse / mark_party / apply_timeline / assign_titles），
以及 2.0.1 形状的 hall_of_fame.json。不是测试文件。"""
import datetime as dt
import json
import random
import time

from seamstress import postgame

POS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
ITEMS = [3078, 3053, 6333, 3047, 3065, 3742, 3364]


def ts(y, m, d, hh=15, mm=0):
    return time.mktime(dt.datetime(y, m, d, hh, mm).timetuple())


def player(name, cid, pos, k, d, a, *, rnd, penta=0):
    s = {"CHAMPIONS_KILLED": k, "NUM_DEATHS": d, "ASSISTS": a,
         "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": rnd.randint(9000, 52000), "TOTAL_DAMAGE_TAKEN": rnd.randint(12000, 60000),
         "TOTAL_HEAL": rnd.randint(1000, 15000), "TOTAL_HEAL_ON_TEAMMATES": rnd.randint(0, 9000),
         "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES": rnd.randint(0, 4000), "GOLD_EARNED": rnd.randint(8000, 18000),
         "MINIONS_KILLED": rnd.randint(20, 260), "NEUTRAL_MINIONS_KILLED": rnd.randint(0, 160),
         "TIME_CCING_OTHERS": rnd.randint(5, 70), "VISION_SCORE": rnd.randint(10, 95), "WARD_PLACED": rnd.randint(4, 30),
         "WARD_KILLED": rnd.randint(0, 12), "TURRETS_KILLED": rnd.randint(0, 3), "BARRACKS_KILLED": rnd.randint(0, 1),
         "TOTAL_DAMAGE_DEALT_TO_TURRETS": rnd.randint(0, 9000), "TOTAL_DAMAGE_SELF_MITIGATED": rnd.randint(3000, 30000),
         "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": rnd.randint(2000, 25000), "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS": rnd.randint(2000, 25000),
         "TRUE_DAMAGE_DEALT_TO_CHAMPIONS": rnd.randint(0, 5000), "LARGEST_CRITICAL_STRIKE": rnd.randint(0, 1400),
         "DOUBLE_KILLS": rnd.randint(0, 3), "TRIPLE_KILLS": rnd.randint(0, 1), "QUADRA_KILLS": 0, "PENTA_KILLS": penta,
         "LARGEST_KILLING_SPREE": rnd.randint(0, 8), "LEVEL": rnd.randint(13, 18),
         "SPELL1_CAST": rnd.randint(40, 260), "SPELL2_CAST": rnd.randint(20, 120), "SPELL3_CAST": rnd.randint(20, 160),
         "SPELL4_CAST": rnd.randint(3, 20), "SUMMON_SPELL1_CAST": rnd.randint(1, 6), "SUMMON_SPELL2_CAST": rnd.randint(1, 6),
         "TOTAL_TIME_SPENT_DEAD": d * 25, "LONGEST_TIME_SPENT_LIVING": rnd.randint(200, 900)}
    for i, it in enumerate(ITEMS):
        s[f"ITEM{i}"] = it
    return {"riotIdGameName": name, "riotIdTagLine": "CN1", "puuid": "pu-" + name, "championId": cid,
            "selectedPosition": pos, "spell1Id": 4, "spell2Id": 14, "stats": s}


def eog(game_id, *, mine_names, their_names, mine_cids, their_cids, win=True, length=1854, mode="CLASSIC", seed=0,
        me_kda=None, me_penta=0):
    rnd = random.Random(seed)
    mine = []
    for i, (n, c) in enumerate(zip(mine_names, mine_cids)):
        k, d, a = me_kda if (i == 0 and me_kda) else (rnd.randint(2, 14), rnd.randint(1, 9), rnd.randint(4, 20))
        mine.append(player(n, c, POS[i], k, d, a, rnd=rnd, penta=me_penta if i == 0 else 0))
    theirs = [player(n, c, POS[i], rnd.randint(1, 12), rnd.randint(2, 10), rnd.randint(2, 15), rnd=rnd)
              for i, (n, c) in enumerate(zip(their_names, their_cids))]
    return {"gameId": game_id, "gameMode": mode, "gameLength": length, "localPlayer": {"puuid": "pu-" + mine_names[0]},
            "teams": [{"teamId": 100, "isPlayerTeam": True, "isWinningTeam": win, "players": mine},
                      {"teamId": 200, "isPlayerTeam": False, "isWinningTeam": not win, "players": theirs}]}


def events(mine_names, their_names, *, kills=210, seed=0):
    """满额的 Live Client 事件：≥ 200 个击杀（kill_tl 截到 200）、≥ 80 个物件事件（events 截到 80）。"""
    rnd = random.Random(seed)
    ev = [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.0}]
    t = 60.0
    for i in range(kills):
        t += rnd.uniform(3, 12)
        a, b = (mine_names, their_names) if rnd.random() < 0.55 else (their_names, mine_names)
        ev.append({"EventName": "ChampionKill", "EventTime": round(t, 2), "KillerName": rnd.choice(a),
                   "VictimName": rnd.choice(b), "Assisters": rnd.sample(a, 2)})
    t = 120.0
    kinds = ["DragonKill", "HeraldKill", "BaronKill", "TurretKilled", "InhibKilled"]
    for i in range(90):
        t += rnd.uniform(5, 20)
        k = kinds[i % len(kinds)]
        e = {"EventName": k, "EventTime": round(t, 2), "KillerName": rnd.choice(mine_names + their_names), "Stolen": "False"}
        if k == "DragonKill":
            e["DragonType"] = "Fire"
        if k == "TurretKilled":
            e["TurretKilled"] = "Turret_T2_L_03_A"
        if k == "InhibKilled":
            e["InhibKilled"] = "Barracks_T2_L1"
        ev.append(e)
    return ev


def live(mine_names, their_names, *, party=(), seed=0, kills=210):
    return {"events": events(mine_names, their_names, seed=seed, kills=kills),
            "players": [{"riotIdGameName": n, "team": "ORDER"} for n in mine_names]
            + [{"riotIdGameName": n, "team": "CHAOS"} for n in their_names],
            "party": {"puuids": ["pu-" + n for n in party]}}


MINE = ["me", "sona", "jinx", "lee", "garen"]
THEIRS = ["e0", "e1", "e2", "e3", "e4"]


def report(game_id, *, t=None, mine_cids=(887, 37, 222, 64, 86), their_cids=(157, 17, 103, 5, 412), party=("sona",),
           win=True, length=1854, mode="CLASSIC", seed=0, me_kda=None, me_penta=0, mine_names=None, champ_names=None,
           timeline=True, kills=210):
    """真实管线：parse → mark_party → apply_timeline → assign_titles；rep.t = 结束时间。"""
    mn = list(mine_names or MINE)
    e = eog(game_id, mine_names=mn, their_names=THEIRS, mine_cids=mine_cids, their_cids=their_cids, win=win,
            length=length, mode=mode, seed=seed, me_kda=me_kda, me_penta=me_penta)
    lv = live(mn, THEIRS, party=party, seed=seed, kills=kills) if timeline else {"party": {"puuids": ["pu-" + n for n in party]}}
    rep = postgame.parse(e, champ_names or {})
    postgame.mark_party(rep, lv.get("party"))
    postgame.apply_timeline(rep, lv.get("events"), lv.get("players"))
    postgame.assign_titles(rep)
    rep.t = float(t if t is not None else ts(2026, 12, 5, 15))
    return rep


def old_hof_201(path, *, mates=("sona", "jinx"), champ=None, extra_players=None):
    """2.0.1 形状的 hall_of_fame.json（基线 5c161fd 的 `_player` / `_record` 写出来的样子）：
    - 我（puuid 键）212 局，塔伤害累计很高，已解锁 games / wins / kills 阶梯、turrets_50/200/500（塔伤害误解锁）、
      两个 per_champ `@英雄名`（格温 30 局 / 李青 12 局）；
    - 老开黑队友（puuid 键）和一个没有 puuid 的队友（名字键）。没有 friends.json。"""
    def rec(name, champ_, cid, gid, t):
        return {"t": t, "game": gid, "mode": "CLASSIC", "win": True, "len": 1800, "name": name, "champion": champ_, "cid": cid,
                "mvp": False, "k": 5, "d": 3, "a": 9, "dmg": 20000, "taken": 18000, "heal": 3000, "gold": 11000}
    champ = champ or {"格温": {"cid": 887, "games": 30, "wins": 18, "kills": 210, "deaths": 90, "damage": 900000,
                               "mvps": 6, "pentas": 0, "quadras": 1, "turrets": 120000, "deathless": 4, "aram": 3},
                        "李青": {"cid": 64, "games": 12, "wins": 7, "kills": 80, "damage": 300000, "mvps": 2},
                        "Smolder": {"games": 3, "wins": 1, "kills": 9, "damage": 40000}}       # 没有 cid（2.0.1 早期记录）
    me_ach = {"games_10": {"t": 1700000000, "first": rec("me", "格温", 887, 11, 1700000000)},
              "games_50": {"t": 1700100000, "first": rec("me", "格温", 887, 51, 1700100000)},
              "games_100": {"t": 1700200000, "first": rec("me", "格温", 887, 101, 1700200000)},
              "wins_10": {"t": 1700000500, "first": rec("me", "格温", 887, 20, 1700000500)},
              "kills_100": {"t": 1700000600, "first": rec("me", "格温", 887, 21, 1700000600)},
              "turrets_50": {"t": 1699990000, "first": rec("me", "格温", 887, 1, 1699990000)},
              "turrets_200": {"t": 1699990000, "first": rec("me", "格温", 887, 1, 1699990000)},
              "turrets_500": {"t": 1699990100, "first": rec("me", "格温", 887, 2, 1699990100)},
              "champ_games@格温": {"t": 1700300000, "first": rec("me", "格温", 887, 150, 1700300000)},
              "champ_games@Smolder": {"t": 1700300500, "first": rec("me", "Smolder", 901, 160, 1700300500)}}
    players = {"pu-me": {"name": "me", "me": True,
                         "counters": {"games": 212, "wins": 118, "losses": 94, "kills": 1500, "deaths": 900, "assists": 2100,
                                      "turrets": 3_000_000, "pentas": 0, "mvps": 40, "cur_win_streak": 2,
                                      "cur_lose_streak": 0, "best_win_streak": 9, "best_lose_streak": 6, "champs": 3,
                                      "hidden_titles": 1, "party_titles": 1},
                         "champ": champ, "ach": me_ach, "hidden_seen": ["penta"], "party_seen": ["comeback"]}}
    for i, m in enumerate(mates):
        players[f"pu-{m}"] = {"name": m, "me": False,
                              "counters": {"games": 80 - i * 10, "wins": 40, "kills": 300},
                              "champ": {"娑娜": {"cid": 37, "games": 60, "wins": 31, "kills": 50, "damage": 400000}},
                              "ach": {"games_10": {"t": 1700000000, "first": rec(m, "娑娜", 37, 11, 1700000000)},
                                      "champ_games@娑娜": {"t": 1700300000, "first": rec(m, "娑娜", 37, 150, 1700300000)},
                                      "turrets_50": {"t": 1699990000, "first": rec(m, "娑娜", 37, 1, 1699990000)}}}
    players["路人王"] = {"name": "路人王", "me": False, "counters": {"games": 4, "wins": 2}, "champ": {}, "ach": {}}
    players.update(extra_players or {})
    d = {"games": list(range(1, 213)), "titles": {"carry": 40, "helper": 30},
         "hidden": {"penta": {"first": {**rec("me", "格温", 887, 77, 1700050000), "key": "pu-me"}, "count": 2}},
         "party": {"comeback": {"first": {"t": 1700060000, "game": 88, "mode": "CLASSIC", "win": True, "len": 1900,
                                          "members": [rec("me", "格温", 887, 88, 1700060000)]}, "count": 1}},
         "players": players, "detail": {}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return d
