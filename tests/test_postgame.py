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
            assert "champ_pentas@格温" in me.unlocked and "pentas_10" in me.unlocked
    hof = postgame.PostGame(cfg, path).hof.to_json()      # 重启后还在
    assert hof["hidden_total"] == 82 and len(hof["titles"]) == 18
    h = next(x for x in hof["hidden"] if x["id"] == "penta")
    assert h["unlocked"] and h["count"] == 13 and h["first"]["champion"] == "格温" and h["first"]["dmg"] == 45000
    assert not next(x for x in hof["hidden"] if x["id"] == "baron_thief")["unlocked"]
    meh = next(p for p in hof["players"] if p["me"])
    a = next(x for x in meh["achievements"] if x["id"] == "champ_pentas@格温")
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
    assert a["games_10"]["unlocked"] and a["games_10"]["rarity"] == "rare"
    assert a["streak_10"]["unlocked"] and a["streak_10"]["rarity"] == "legendary"
    assert a["deaths_500"]["hidden"] and not a["deaths_500"]["unlocked"]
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
