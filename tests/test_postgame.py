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


def test_history_achievements_and_dedupe(tmp_path):
    path = str(tmp_path / "h.json")
    cfg = types.SimpleNamespace(general={"language": "zh"})
    pg = postgame.PostGame(cfg, path)
    rep = pg.handle(eog(game_id=1))
    me = next(p for p in rep.players if p.me)
    assert "debut" in me.unlocked and "penta" in me.unlocked
    assert pg.handle(eog(game_id=1)) is None           # 同一局不重复处理
    for gid in range(2, 6):
        rep = pg.handle(eog(game_id=gid))
    me = next(p for p in rep.players if p.me)
    assert "streak_5" in me.unlocked
    saved = json.load(open(path, encoding="utf-8"))
    assert saved["players"]["pu-me"]["games"] == 5
    pg2 = postgame.PostGame(cfg, path)                  # 重启后记录还在
    assert pg2.history.seen(3)


def test_discord_payload_limits():
    rep = postgame.parse(eog())
    postgame.assign_titles(rep)
    rep.players[0].unlocked = ["debut", "penta"]
    for lang in ("zh", "en", "ja"):
        p = postgame.discord_payload(rep, lang)
        e = p["embeds"][0]
        assert len(e["fields"]) <= 25
        assert all(len(f["value"]) <= 1024 and len(f["name"]) <= 256 for f in e["fields"])
        assert len(json.dumps(e, ensure_ascii=False)) < 6000
    zh = postgame.discord_payload(rep, "zh", show_enemy=False)["embeds"][0]
    assert "胜利" in zh["title"] and "极地大乱斗" in zh["title"]
    assert len(zh["fields"]) == 6                       # 5 人 + 成就


def test_webhook_validation_and_sample():
    assert postgame.valid_webhook("https://discord.com/api/webhooks/123/abc-DEF_9")
    assert not postgame.valid_webhook("https://evil.com/api/webhooks/123/abc")
    ok, err = postgame.post_discord("http://discord.com/x", {})
    assert not ok and err == "bad_url"
    rep = postgame.sample_report()
    assert len({p.title for p in rep.mine}) == 5
    assert postgame.discord_payload(rep)["embeds"][0]["description"]


def test_incomplete_data():
    assert postgame.parse({}) is None
    assert postgame.parse({"teams": []}) is None
