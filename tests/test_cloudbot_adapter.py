"""云端机器人：match-v5 + timeline → postgame.Report（cloudbot/adapter.py），以及发给中转的 match_id 和客户端一致。
样例：tests/fixtures/match_v5_sample.json（官方 MatchDto / TimelineDto 字段，数值由 r210_sim 生成）。"""
import copy
import json
import os

import pytest

from cloudbot import adapter as A
from seamstress import discord_bot as D, postgame as P

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "match_v5_sample.json"), encoding="utf-8"))
G = {"discord_mode": "bot", "discord_bot_token": "x" * 30, "discord_channel_id": "400000000000000001", "language": "zh",
     "relay_mode": "custom", "party_relay": "https://relay.example.workers.dev"}


def parts():
    return FIX["match"]["info"]["participants"]


def build(linked, match=None, timeline="default", lang="zh"):
    m = match or FIX["match"]
    tl = FIX["timeline"] if timeline == "default" else timeline
    return A.build_report(copy.deepcopy(m), copy.deepcopy(tl), linked, lang)


def test_fixture_is_official_shape():
    m, t = FIX["match"], FIX["timeline"]
    assert m["metadata"]["matchId"] == "NA1_5300000001" and m["info"]["gameId"] == 5300000001
    p = parts()[0]
    for k in ("puuid", "riotIdGameName", "riotIdTagline", "championName", "teamPosition", "summoner1Id", "item0",
              "totalDamageDealtToChampions", "visionScore", "win", "challenges"):
        assert k in p, k
    kinds = {e["type"] for f in t["info"]["frames"] for e in f["events"]}
    assert {"CHAMPION_KILL", "ELITE_MONSTER_KILL", "BUILDING_KILL", "CHAMPION_SPECIAL_KILL"} <= kinds


def test_report_from_match_v5_scores_and_titles():
    a, c = parts()[0]["puuid"], parts()[2]["puuid"]
    rep = build([a, c])
    assert rep.game_id == 5300000001 and rep.mode == "CLASSIC" and rep.queue_id == 420
    assert len(rep.players) == 10 and len(rep.mine) == 5 and rep.win is True
    assert not any(p.me for p in rep.players)                    # 云端没有"我"
    assert {p.key for p in rep.players if p.party} == {a, c}      # 同队的绑定者 = 开黑队友
    assert P.rated(rep) and rep.score8["src"] == {"match": True, "timeline": True}
    assert all(p.title and p.btitle and p.role for p in rep.mine)
    assert sum(1 for p in rep.mine if p.mvp) == 1
    assert rep.thread and rep.kill_tl
    assert rep.t == FIX["match"]["info"]["gameEndTimestamp"] / 1000
    me0 = next(p for p in rep.players if p.key == a)
    assert me0.name == parts()[0]["riotIdGameName"] and me0.tag == "NA1" and me0.pos == "TOP"
    assert me0.items == [parts()[0][f"item{i}"] for i in range(7)] and me0.spells == [parts()[0]["summoner1Id"], parts()[0]["summoner2Id"]]


def test_perspective_follows_the_linked_players_team():
    red = [p["puuid"] for p in parts() if p["teamId"] == 200][:2]
    rep = build(red)
    assert {p.team for p in rep.mine} == {200} and rep.win is False
    solo = build([parts()[0]["puuid"]])
    assert not any(p.party for p in solo.players)                # 只有一个人：没有组队
    nobody = build([])
    assert {p.team for p in nobody.mine} == {100}


def test_live_events_conversion():
    ev = A.live_events(FIX["timeline"], FIX["match"])
    kills = [e for e in ev if e["EventName"] == "ChampionKill"]
    n = sum(1 for f in FIX["timeline"]["info"]["frames"] for e in f["events"] if e["type"] == "CHAMPION_KILL")
    assert len(kills) == n and all(e["VictimName"] for e in kills)
    assert sum(1 for e in ev if e["EventName"] == "FirstBlood") == 1
    towers = [e for e in ev if e["EventName"] == "TurretKilled"]
    assert towers and all(P._structure_team(e["TurretKilled"]) in (100, 200) for e in towers)
    # 被推的建筑属于 teamId 那一队 → 推它的是另一队
    first = next(e for f in FIX["timeline"]["info"]["frames"] for e in f["events"] if e["type"] == "BUILDING_KILL")
    assert P._structure_team(towers[0]["TurretKilled"]) == (200 if first["teamId"] == 100 else 100)
    assert sum(1 for e in ev if e["EventName"] == "FirstBrick") <= 1
    drag = [e for e in ev if e["EventName"] in ("DragonKill", "BaronKill", "HeraldKill")]
    assert drag and all(e["Stolen"] == "False" for e in drag)


def test_without_timeline_still_rated():
    rep = build([parts()[0]["puuid"]], timeline=None)
    assert P.rated(rep) and rep.score8["src"] == {"match": True, "timeline": False} and rep.thread is None


def test_arena_has_an_anchor_for_squads():
    m = copy.deepcopy(FIX["match"])
    m["info"]["gameMode"], m["info"]["queueId"] = "CHERRY", 1700
    for i, p in enumerate(m["info"]["participants"]):
        p["playerSubteamId"], p["placement"] = i // 2 + 1, i // 2 + 1
        p["win"] = i // 2 < 2
    rep = build([m["info"]["participants"][2]["puuid"]], match=m, timeline=None)
    assert rep.mode == "CHERRY"
    me = [p for p in rep.players if p.me]
    assert len(me) == 1 and me[0].key == m["info"]["participants"][2]["puuid"]
    assert {p.sub for p in P.squad(rep)} == {2} and len(P.squad(rep)) == 2


def test_match_id_is_the_same_string_as_the_client():
    """客户端（LCU 结算 gameId）和云端（match-v5 info.gameId）发给中转的 match_id 是同一个十进制字符串，不是 "NA1_…"。"""
    r210 = json.load(open(os.path.join(ROOT, "tests", "fixtures", "r210_game.json"), encoding="utf-8"))
    client = P.parse(r210["eog"])
    P.assign_titles(client)
    cb = D.bundle(client, G, None, dedup=True, player_images=False, with_images=False)
    m = copy.deepcopy(FIX["match"])
    m["info"]["gameId"] = r210["eog"]["gameId"]
    m["metadata"]["matchId"] = f"NA1_{r210['eog']['gameId']}"
    cloud = build([parts()[0]["puuid"]], match=m, timeline=None)
    cl = D.bundle(cloud, G, None, dedup=True, player_images=False, with_images=False)
    assert cb["match_id"] == cl["match_id"] == str(r210["eog"]["gameId"]) == A.match_id(cloud)
    assert "_" not in cl["match_id"]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_full_bundle_like_the_client(lang):
    rep = build([parts()[0]["puuid"], parts()[1]["puuid"]], lang=lang)
    g = dict(G, language=lang)
    data = D.bundle(rep, g, None, dedup=True, player_images=False)
    assert data["match_id"] == "5300000001" and data["channel_id"] == "400000000000000001"
    assert "card" in data["images"] and "matrix" not in data["images"] and len(data["players"]) == 5   # 2026-12-19：对比表不再发
    assert data["app_id"] == "" and data["public_key"] == ""
    assert D.enforce(data["message"])


def test_cloud_report_settings_match_bundle_needs():
    from cloudbot import config as C
    cfg = C.load({"DISCORD_TOKEN": "t" * 30, "RELAY_URL": "https://r.example.workers.dev/", "CLOUD_SECRET": "s", "RIOT_API_KEY": "k",
                  "DEFAULT_REGION": "EUW1", "LANGUAGE": "en", "VOICE": "0"})
    assert cfg.missing() == [] and cfg.relay_url == "https://r.example.workers.dev" and cfg.default_region == "euw1"
    assert cfg.voice is False and cfg.language == "en"
    g = cfg.report_settings("400000000000000009")
    assert D.auth_header(g) == "Bot " + "t" * 30 and D.channel_id(g) == "400000000000000009" and D.configured(g)
    from seamstress import config as SC
    assert SC.discord_relay(g) == "https://r.example.workers.dev"
    assert set(C.load({}).missing()) == set(C.REQUIRED)
    assert "RELAY_URL（要以 https:// 开头）" in C.load({"RELAY_URL": "http://x"}).missing()
