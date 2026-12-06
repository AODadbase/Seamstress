"""赛后战报：解析结算数据、分配称号、成就、Discord 消息格式。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
import types

from seamstress import postgame  # noqa: E402


def _p(name, cid, k, d, a, dmg, taken, heal, **extra):
    s = {"CHAMPIONS_KILLED": k, "NUM_DEATHS": d, "ASSISTS": a, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": dmg,
         "TOTAL_DAMAGE_TAKEN": taken, "TOTAL_HEAL": heal, "GOLD_EARNED": 10000, "TOTAL_DAMAGE_SELF_MITIGATED": 0}
    s.update(extra)
    return {"riotIdGameName": name, "riotIdTagLine": "CN1", "puuid": "pu-" + name, "championId": cid, "stats": s}


def eog(game_id=123, win=True, length=1500, mode="ARAM"):
    mine = [_p("me", 99, 12, 2, 20, 45000, 20000, 3000, PENTA_KILLS=1),
            _p("sona", 37, 2, 4, 30, 15000, 15000, 9000, TOTAL_HEAL_ON_TEAMMATES=12000),
            _p("malph", 54, 5, 5, 22, 22000, 60000, 2000, TIME_CCING_OTHERS=50),
            _p("jinx", 222, 14, 7, 10, 40000, 22000, 2000),
            _p("garen", 86, 6, 12, 8, 18000, 40000, 9000)]
    theirs = [_p(f"e{i}", 1 + i, 5, 7, 10, 30000 - i * 1000, 25000, 3000) for i in range(5)]
    return {"gameId": game_id, "gameMode": mode, "gameLength": length,
            "localPlayer": {"puuid": "pu-me"},
            "teams": [{"teamId": 100, "isPlayerTeam": True, "isWinningTeam": win, "players": mine},
                      {"teamId": 200, "isPlayerTeam": False, "isWinningTeam": not win, "players": theirs}]}


def test_parse_and_titles():
    rep = postgame.parse(eog(), {99: "拉克丝"})
    assert rep and rep.win and rep.mode == "ARAM" and len(rep.mine) == 5 and len(rep.others) == 5
    me = next(p for p in rep.players if p.me)
    assert me.champion == "拉克丝" and me.damage == 45000 and me.heal == 3000
    postgame.assign_titles(rep)
    titles = [p.title for p in rep.mine]
    assert len(set(titles)) == 5, titles              # 同队不重复
    assert me.title == "carry"
    assert next(p for p in rep.mine if p.name == "malph").title == "tank"
    assert next(p for p in rep.mine if p.name == "sona").title == "healer"
    assert sum(p.mvp for p in rep.mine) == 1
    assert "penta" in me.hidden


def test_hidden_tragic_hero():
    rep = postgame.parse(eog(win=False))
    postgame.assign_titles(rep)
    me = next(p for p in rep.players if p.me)
    assert "tragic" in me.hidden          # 输了但全场伤害最高


def test_hall_of_fame_and_dedupe(tmp_path):
    path = str(tmp_path / "h.json")
    cfg = types.SimpleNamespace(general={"language": "zh"})
    pg = postgame.PostGame(cfg, path)
    rep = pg.handle(eog(game_id=1), {99: "格温"})
    me = next(p for p in rep.players if p.me)
    assert "penta" in me.hidden and "penta" in me.new_hidden
    assert pg.handle(eog(game_id=1)) is None            # 同一局不重复处理
    for gid in range(2, 14):                             # 一共 13 局，每局一次格温五杀
        rep = pg.handle(eog(game_id=gid), {99: "格温"})
        me = next(p for p in rep.players if p.me)
        assert "penta" not in me.new_hidden              # 只有第一次算“首次解锁”
        if gid == 10:
            assert "champ_pentas@99" in me.unlocked and "pentas_10" in me.unlocked     # B.14.0：@cid
    hof = postgame.PostGame(cfg, path).hof.to_json()      # 重启后还在
    assert hof["hidden_total"] == "?" and len(hof["titles"]) == 18          # B.0.9：不给隐藏称号总数（旧窗口兼容字段只是 "?"）
    h = next(x for x in hof["hidden"] if x["id"] == "penta")
    assert h["unlocked"] and h["count"] == 13 and h["first"]["champion"] == "格温" and h["first"]["dmg"] == 45000
    assert not any(x["id"] == "baron_thief" for x in hof["hidden"])        # 没触发过的隐藏称号不返回
    meh = next(p for p in hof["players"] if p["me"])
    a = next(x for x in meh["achievements"] if x["id"] == "champ_pentas@99")
    assert a["unlocked"] and a["count"] == 13 and a["need"] == 10    # 解锁后继续计数
    # 单排：随机队友不进名人堂
    assert all(p["me"] for p in hof["players"])


def _ev(i, name, t, **kw):
    return {"EventID": i, "EventName": name, "EventTime": t, **kw}


def test_timeline_and_party_titles(tmp_path):
    cfg = types.SimpleNamespace(general={"language": "zh"})
    pg = postgame.PostGame(cfg, str(tmp_path / "h.json"))
    evs = [_ev(0, "GameStart", 0)]
    i = 1
    for n in range(10):            # 开局被对面连杀 10 个
        evs.append(_ev(i, "ChampionKill", 60 + n, KillerName="e0", VictimName="garen" if n else "me")); i += 1
    evs.insert(1, _ev(99, "FirstBlood", 60, Recipient="e0"))
    evs.append(_ev(i, "ChampionKill", 400, KillerName="Turret_T2_L_03_A", VictimName="malph")); i += 1
    evs.append(_ev(i, "ChampionKill", 401, KillerName="Turret_T2_L_03_A", VictimName="malph")); i += 1
    evs.append(_ev(i, "BaronKill", 900, KillerName="me", Stolen="True")); i += 1
    for n in range(3):
        evs.append(_ev(i, "Ace", 1000 + n, Acer="jinx", AcingTeam="ORDER")); i += 1
    live = {"events": evs, "players": [{"riotIdGameName": n, "team": "ORDER"} for n in ("me", "sona", "malph", "jinx", "garen")]
            + [{"riotIdGameName": f"e{n}", "team": "CHAOS"} for n in range(5)],
            "party": {"puuids": ["pu-sona"], "names": ["jinx"]}}
    rep = pg.handle(eog(game_id=77), None, live)
    me = next(p for p in rep.players if p.me)
    assert {p.name for p in rep.party} == {"me", "sona", "jinx"}
    assert me.tl["fb_victim"] and "fb_victim" in me.hidden
    assert "baron_thief" in me.hidden
    assert "iron_head" in next(p for p in rep.players if p.name == "malph").hidden
    assert "comeback" in rep.party_titles and "ace_squad" in rep.party_titles and "penta_escort" in rep.party_titles
    assert "comeback" in rep.new_party
    hof = pg.hof.to_json()
    c = next(x for x in hof["party"] if x["id"] == "comeback")
    assert c["unlocked"] and {m["name"] for m in c["first"]["members"]} == {"me", "sona", "jinx"}
    assert {p["name"] for p in hof["players"]} == {"me", "sona", "jinx"}
    payload = postgame.discord_payload(rep, "zh")
    txt = json.dumps(payload, ensure_ascii=False)
    assert "大翻盘" in txt and "首次解锁" in txt


def test_all_title_conditions_run():
    """每个隐藏称号的条件都能在各种数据上跑，不报错。"""
    from seamstress import titles
    for e in (eog(), eog(win=False, length=500, mode="CLASSIC"), eog(length=3000)):
        rep = postgame.parse(e)
        postgame.assign_titles(rep)
        for p in rep.players:
            for tid, *_r, cond in titles.HIDDEN:
                cond(p, rep.ctx)


def test_discord_payload_limits():
    rep = postgame.parse(eog())
    postgame.assign_titles(rep)
    rep.players[0].unlocked = ["games_100", "champ_pentas@Gwen"]
    for lang in ("zh", "en", "ja"):
        es = postgame.discord_payload(rep, lang, hof_found=27)["embeds"]
        assert len(es) <= 10
        total = sum(len(e.get("title", "")) + len(e.get("description", "")) + len(e.get("footer", {}).get("text", ""))
                    + sum(len(f["name"]) + len(f["value"]) for f in e.get("fields", [])) for e in es)
        assert total < 6000
        assert all(len(e.get("description", "")) <= 4096 for e in es)
    zh = postgame.discord_payload(rep, "zh", show_enemy=False, hof_found=27)["embeds"]
    assert "胜利" in zh[0]["title"] and "极地大乱斗" in zh[0]["title"]
    assert zh[0]["thumbnail"]["url"].endswith("/99.png")
    assert "27/100" in zh[-1]["footer"]["text"]
    assert len(zh) == 3                                   # 总览 + 我方 + 高光（成就），没有对面
    assert "五杀传说" in zh[1]["description"]


def test_webhook_validation_and_sample():
    assert postgame.valid_webhook("https://discord.com/api/webhooks/123/abc-DEF_9")
    assert not postgame.valid_webhook("https://evil.com/api/webhooks/123/abc")
    ok, err = postgame.post_discord("http://discord.com/x", {})
    assert not ok and err == "bad_url"
    rep = postgame.sample_report()
    assert len({p.title for p in rep.mine}) == 5
    assert "测试" in postgame.discord_payload(rep)["embeds"][0]["description"]


def test_incomplete_data():
    assert postgame.parse({}) is None
    assert postgame.parse({"teams": []}) is None


def test_all_party_titles_and_counters_evaluate():
    from seamstress import titles as T
    for win in (True, False):
        rep = postgame.parse(eog(win=win), {99: "格温"})
        postgame.mark_party(rep, {"puuids": ["pu-sona", "pu-jinx"]})
        postgame.assign_titles(rep)
        g = rep.ctx
        for tid, *_r, cond in T.PARTY:
            assert isinstance(bool(cond(rep.party, g)), bool), tid      # 不报错
        for k, fn in T.COUNTERS.items():
            for p in rep.players:
                assert fn(p, g) >= 0, k
    assert len(T.PARTY) >= 100 and len(T.ACHIEVEMENTS) >= 100


def test_hof_achievements_have_rarity_and_hidden(tmp_path):
    cfg = types.SimpleNamespace(general={"language": "zh"})
    pg = postgame.PostGame(cfg, str(tmp_path / "h.json"))
    for gid in range(1, 12):
        pg.handle(eog(game_id=gid), {99: "格温"}, {"party": {"puuids": ["pu-sona"]}})
    j = pg.hof.to_json()
    me = next(p for p in j["players"] if p["me"])
    a = {x["id"]: x for x in me["achievements"]}
    assert a["games_10"]["unlocked"] and a["games_10"]["rarity"] == "silver"      # B.0.12：稀有 → 白银
    assert a["streak_10"]["unlocked"] and a["streak_10"]["rarity"] == "prism"     # 传说 → 棱彩
    assert not a["deaths_500"]["hidden"] and not a["deaths_500"]["unlocked"]     # B.0.9：阶梯族一律可见
    assert a["champs_20"]["count"] == 1
    assert j["party_total"] >= 100


def test_six_ranks_and_report_text():
    rep = postgame.parse(eog(mode="ARAM"), {99: "格温"})
    postgame.assign_titles(rep)
    me = next(p for p in rep.players if p.me)
    assert set(me.ranks) == set(postgame.SIX) and me.ranks["dmg"] == 1
    assert all(1 <= r <= 10 for p in rep.players for r in p.ranks.values())
    pl = postgame.discord_payload(rep, "zh")
    txt = json.dumps(pl, ensure_ascii=False)
    assert "六维" in txt and "存活" in txt and "视野 " not in txt       # 大乱斗用存活代替视野
    assert sum(postgame._embed_len(e) for e in pl["embeds"]) <= 6000
    rep2 = postgame.parse(eog(mode="CLASSIC"))
    postgame.assign_titles(rep2)
    assert "视野" in json.dumps(postgame.discord_payload(rep2, "zh"), ensure_ascii=False)


def test_survival_estimated_when_dead_time_missing():
    from seamstress import postgame as P
    rep = P.sample_report() if hasattr(P, "sample_report") else None
    if rep is None:
        return
    rep.mode = "ARAM"
    for i, p in enumerate(rep.players):
        p.s = {k: v for k, v in p.s.items() if "DEAD" not in k}
        p.s["LEVEL"] = 10 + i % 5
    P.rank_six(rep)
    ranks = {p.ranks["vision"] for p in rep.players}
    assert len(ranks) > 1          # 不再全员并列第一


# ---------------------------------------------------------------- P1：game_detail v2 + thread（D.3）
from detail_order import flat as _flat, order_problems  # noqa: E402

V2_KEYS = ("pos", "tag", "kp", "share", "vision", "wards", "wkills", "cs_min", "turrets", "magic", "phys", "true",
           "heal_team", "shield", "cc", "dead", "dead_est", "crit", "multi", "mitigated", "pid", "items", "casts", "summ")


def eog_v2(**kw):
    e = eog(**kw)
    for t in e["teams"]:
        for i, p in enumerate(t["players"]):
            p.update({"selectedPosition": ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")[i], "spell1Id": 4, "spell2Id": 14,
                      "items": [3078, 3053, 0, 0, 0, 0, 3364]})
            p["stats"].update({"WARD_PLACED": 9, "WARD_KILLED": 3, "TURRETS_KILLED": 1 + i % 2, "VISION_SCORE": 20 + i,
                               "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": 1000, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS": 2000,
                               "TRUE_DAMAGE_DEALT_TO_CHAMPIONS": 300, "LARGEST_CRITICAL_STRIKE": 812, "DOUBLE_KILLS": 2,
                               "SPELL1_CAST": 212, "SPELL2_CAST": 88, "SPELL3_CAST": 140, "SPELL4_CAST": 9,
                               "SUMMON_SPELL1_CAST": 3, "SUMMON_SPELL2_CAST": 2, "LEVEL": 16,
                               "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES": 500, "TOTAL_HEAL_ON_TEAMMATES": 700})
    e["teams"][0]["players"][0]["stats"]["TOTAL_TIME_SPENT_DEAD"] = 55     # 只有我给了死亡时长
    return e


def _rep(e, events=None, players=None, party=None):
    rep = postgame.parse(e, {99: "格温"})
    postgame.mark_party(rep, party or {"puuids": ["pu-sona", "pu-jinx"]})
    postgame.apply_timeline(rep, events, players)
    postgame.assign_titles(rep)
    return rep


def test_game_detail_v2_fields_and_values():
    rep = _rep(eog_v2(mode="CLASSIC"))
    g = postgame.game_detail(rep)
    assert g["v"] == 2 and "thread" not in g                   # MJ3：默认不带 thread
    for k in ("score", "obj", "kill_tl", "events", "bets", "fame", "duels"):
        assert k in g
    assert g["score"] == [39, 25] and g["bets"] is None and g["duels"] is None and g["fame"] == {}
    me = next(p for p in _flat(g) if p["me"])
    for k in V2_KEYS:
        assert k in me, k
    assert me["pos"] == "TOP" and me["tag"] == "CN1" and me["pid"] == postgame_friends_pid("pu-me")
    assert me["kp"] == round(32 / 39, 2) and 0 <= me["kp"] <= 1
    assert me["share"] == round(45000 / 140000, 2) and me["cs_min"] == 0.0
    assert me["multi"] == [2, 0, 0, 1] and me["casts"] == [212, 88, 140, 9] and me["summ"] == [[4, 3], [14, 2]]
    assert me["items"] == [3078, 3053, 0, 0, 0, 0, 3364] and me["shield"] == 500 and me["heal_team"] == 700
    assert (me["dead"], me["dead_est"]) == (55, False)
    other = next(p for p in _flat(g) if p["name"] == "sona")
    assert other["dead_est"] is True and other["dead"] > 0      # adadef1：没给死亡时长 → 估算
    assert g["obj"]["100"]["towers"] == 7 and g["obj"]["200"]["towers"] == 7    # 没 timeline → TURRETS_KILLED 之和
    json.dumps(g)                                               # 可序列化


def postgame_friends_pid(puuid):
    from seamstress import friends
    return friends.pid(puuid)


def test_v1_record_still_readable(tmp_path):
    """旧 v1 记录（没有 "v"、没有 v2 字段）照常读出来；players 展开同样成立。"""
    path = tmp_path / "h.json"
    v1 = {"id": 5, "t": 1, "mode": "ARAM", "len": 1200, "win": True, "no_vision": True, "party_titles": [],
          "teams": [{"team": 100, "mine": True, "win": True, "kills": 3, "gold": 1,
                     "players": [{"key": "k", "name": "me", "champion": "Lux", "cid": 99, "me": True, "party": False,
                                  "mvp": True, "title": "carry", "hidden": [], "k": 3, "d": 0, "a": 1, "dmg": 9, "taken": 1,
                                  "heal": 1, "gold": 1, "cs": 1, "level": 9, "six": {}, "ranks": {}}]}]}
    path.write_text(json.dumps({"games": [5], "detail": {"5": v1}}), encoding="utf-8")
    hof = postgame.HallOfFame(str(path))
    g = hof.game(5)
    assert g == v1 and g.get("v", 1) == 1 and postgame.detail_players(g)[0]["name"] == "me"
    assert "thread" not in g and g.get("thread") is None       # 旧记录 thread 缺省为 null


def test_new_record_saved_as_v2_without_thread(tmp_path):
    cfg = types.SimpleNamespace(general={"language": "zh"})
    pg = postgame.PostGame(cfg, str(tmp_path / "h.json"))
    evs = [_ev(1, "ChampionKill", 100, KillerName="me", VictimName="e0", Assisters=["sona"])]
    pg.handle(eog_v2(game_id=9), None, {"events": evs, "players": []})
    saved = json.loads((tmp_path / "h.json").read_text(encoding="utf-8"))["detail"]["9"]
    assert saved["v"] == 2 and "thread" not in saved and saved["kill_tl"] == [[100.0, 100]]


def _timeline():
    E = []
    i = 0

    def ev(name, t, **kw):
        nonlocal i
        i += 1
        E.append(_ev(i, name, t, **kw))
    ev("GameStart", 0)
    ev("ChampionKill", 61.04, KillerName="me", VictimName="e0", Assisters=["sona", "jinx"])
    ev("FirstBlood", 61.04, Recipient="me")
    ev("ChampionKill", 90, KillerName="e1", VictimName="garen", Assisters=[])
    ev("ChampionKill", 95, KillerName="Turret_T2_L_03_A", VictimName="malph", Assisters=[])
    ev("ChampionKill", 96, KillerName="Minion_T200L0S2N0003", VictimName="sona", Assisters=[])
    ev("ChampionKill", 97, KillerName="SRU_Gromp13.1.1", VictimName="jinx", Assisters=[])
    ev("Multikill", 99, KillerName="me", KillStreak=2)
    ev("DragonKill", 400, KillerName="jinx", DragonType="Fire", Stolen="False", Assisters=[])
    ev("DragonKill", 1500, KillerName="e2", DragonType="Elder", Stolen="True", Assisters=[])
    ev("HeraldKill", 600, KillerName="malph", Stolen="True", Assisters=[])
    ev("HordeKill", 350, KillerName="garen", Assisters=[])
    ev("BaronKill", 1300, KillerName="me", Stolen="False", Assisters=[])
    ev("TurretKilled", 700, KillerName="Minion_T100L0S1N0001", TurretKilled="Turret_T2_R_03_A", Assisters=[])
    ev("TurretKilled", 710, KillerName="jinx", TurretKilled="Turret_T2_C_05_A", Assisters=[])
    ev("InhibKilled", 1400, KillerName="e3", InhibKilled="Barracks_T1_L1", Assisters=[])
    ev("Ace", 1410, Acer="e3", AcingTeam="CHAOS")
    return E


LIVE_PLAYERS = [{"riotIdGameName": n, "team": "ORDER"} for n in ("me", "sona", "malph", "jinx", "garen")] + \
               [{"riotIdGameName": f"e{n}", "team": "CHAOS"} for n in range(5)]


def test_thread_shape_indices_and_kinds():
    rep = _rep(eog_v2(mode="CLASSIC"), _timeline(), LIVE_PLAYERS)
    g = postgame.game_detail(rep, with_thread=True)
    th, ps = g["thread"], _flat(g)
    idx = {p["name"]: i for i, p in enumerate(ps)}
    n = len(ps)
    assert th == sorted(th, key=lambda e: e[0]) and len(th) <= 300
    for t, kind, team, actor, assists, victim, flags in th:
        assert isinstance(t, float) and round(t, 1) == t and team in (0, 100, 200) and isinstance(flags, dict)
        assert all(-1 <= x < n for x in [actor, victim] + assists)
    kinds = {e[1] for e in th}
    assert kinds == {"kill", "fb", "multi", "drake", "elder", "herald", "horde", "baron", "tower", "inhib", "ace"}
    assert len([e for e in th if e[1] == "kill"]) == len(g["kill_tl"]) == 5
    first = next(e for e in th if e[1] == "kill")
    assert first == [61.0, "kill", 100, idx["me"], [idx["sona"], idx["jinx"]], idx["e0"], {}]
    assert next(e for e in th if e[1] == "fb")[3] == idx["me"]
    by = {e[6].get("by"): e for e in th if e[1] == "kill" and e[3] == -1}
    assert set(by) == {"turret", "minion", "monster"} and by["turret"][2] == 200 and by["turret"][5] == idx["malph"]
    assert next(e for e in th if e[1] == "multi")[6] == {"n": 2}
    assert next(e for e in th if e[1] == "drake")[6] == {"type": "fire"}
    assert next(e for e in th if e[1] == "elder")[6] == {"steal": True}
    assert next(e for e in th if e[1] == "herald")[6] == {"steal": True}
    towers = [e for e in th if e[1] == "tower"]
    assert towers[0][2:4] == [100, -1] and towers[0][6] == {"by": "minion"} and towers[1][3] == idx["jinx"]
    assert next(e for e in th if e[1] == "inhib")[2] == 200 and next(e for e in th if e[1] == "ace")[2] == 200
    assert [e[1] for e in g["events"]] == ["drake", "herald", "tower", "tower", "baron", "inhib", "ace", "elder"]
    o = g["obj"]
    assert o["100"]["first_blood"] and o["100"]["first_tower"] and not o["200"]["first_tower"]
    assert (o["100"]["drakes"], o["100"]["barons"], o["100"]["heralds"], o["100"]["towers"]) == (1, 1, 1, 2)
    assert o["200"]["inhibs"] == 1
    # 旧行为不变（称号用的 tl 统计）
    me = next(p for p in rep.players if p.me)
    assert me.tl["fb"] and me.tl["barons"] == 1 and me.tl["early_multi"]
    assert next(p for p in rep.players if p.name == "malph").tl["by_turret"] == 1


def test_thread_none_without_events():
    rep = _rep(eog_v2())
    g = postgame.game_detail(rep, with_thread=True)
    assert g["thread"] is None and g["kill_tl"] == [] and g["events"] == []


def test_thread_capped_at_300_keeps_my_side():
    evs = [_ev(i, "ChampionKill", 10 + i, KillerName="e0" if i % 2 else "me", VictimName="me" if i % 2 else "e0")
           for i in range(400)]
    rep = _rep(eog_v2(mode="CLASSIC"), evs, LIVE_PLAYERS)
    th = postgame.game_detail(rep, with_thread=True)["thread"]
    assert len(th) == 300 and sum(1 for e in th if e[2] == 100) == 200     # 先丢对面的小事件
    assert len(rep.kill_tl) == 200


def test_players_order_rules():
    """D.3 Amendment 7：① 我方在前、其余按 team 升序；② 队内伤害降序、相同保持 eog 顺序。"""
    e = eog_v2(mode="CLASSIC")
    e["teams"].reverse()                                   # eog 里敌方在前也一样
    for p in e["teams"][1]["players"]:
        p["stats"]["TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"] = 20000     # 我方全员同伤害 → 保持 eog 顺序
    g = postgame.game_detail(_rep(e))
    assert order_problems(g) == []
    assert [t["team"] for t in g["teams"]] == [100, 200] and g["teams"][0]["mine"]
    assert [p["name"] for p in g["teams"][0]["players"]] == ["me", "sona", "malph", "jinx", "garen"]
    assert [p["name"] for p in g["teams"][1]["players"]] == [f"e{i}" for i in range(5)]


def _arena_eog(split: bool):
    """斗魂：split=True 时 eog 只给两大队、靠 playerSubteamId 拆；否则 8 个 teamId。"""
    ps = []
    for i in range(16):
        p = _p("me" if i == 5 else f"a{i}", 1 + i, 3, 2, 1, 1000 * (i % 5 + 1), 100, 10)
        p["playerSubteamId"] = i // 2 + 1
        ps.append(p)
    if split:
        teams = [{"teamId": 100, "isPlayerTeam": True, "isWinningTeam": True, "players": ps[:8]},
                 {"teamId": 200, "isPlayerTeam": False, "isWinningTeam": False, "players": ps[8:]}]
    else:
        teams = [{"teamId": i // 2 + 1, "isPlayerTeam": i // 2 + 1 == 3, "isWinningTeam": i // 2 + 1 == 3,
                  "players": ps[i:i + 2]} for i in range(0, 16, 2)]
    return {"gameId": 1, "gameMode": "CHERRY", "gameLength": 900, "localPlayer": {"puuid": "pu-me"}, "teams": teams}


def test_players_order_arena_subteams():
    """③ 斗魂按小队分组，我的小队（3）在前，其余按小队 id 升序；mvp_enemy 的范围在小队以外。"""
    for split in (True, False):
        rep = _rep(_arena_eog(split), party={"puuids": []})
        g = postgame.game_detail(rep)
        assert order_problems(g) == [], split
        assert [t["team"] for t in g["teams"]] == [3, 1, 2, 4, 5, 6, 7, 8], split
        assert any(p["me"] for p in g["teams"][0]["players"]) and len(g["teams"][0]["players"]) == 2
        assert g["teams"][0]["mine"] and not any(t["mine"] for t in g["teams"][1:])
        assert len(_flat(g)) == 16


def test_parse_positions_and_hints():
    e = eog()
    e["teams"][0]["players"][0]["teamPosition"] = "MID"
    rep = postgame.parse(e, pos_hint={"cs": {"pu-sona": "SUPPORT"}, "live": {"malph#cn1": "TOP"}})
    pos = {p.name: p.pos for p in rep.players}
    assert pos["me"] == "MIDDLE" and pos["sona"] == "UTILITY" and pos["malph"] == "TOP" and pos["jinx"] == ""
