"""2026-12-28 语音播报第一阶段，测试员的端到端场景：客户端用本机客户端的 36 位 UUID puuid（和真软件一样）→ 假中转 → 云端。
以前这一路每局都断在素材校验上（客户端打不出包）。每个场景只许一行「播报结果」，而且不带名字 / puuid / 对局号 / 频道号。"""
import asyncio
import logging
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import pytest
import test_hextech_voice_relay as HX
import test_voice_phase1 as P1
from test_hextech_voice_relay import relay  # noqa: F401  （fixture）
from mock_relay import state_of
from seamstress import discord_bot as D, voice_relay as VR
G, GAME, CH = HX.G, HX.GAME, HX.CH

def client_posts_lcu(relay, rep=None):
    key = relay.authorize(state_of("0" * 64), str(G))
    g = {"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH,
         "discord_official_guild_id": str(G), "language": "zh"}
    rep = rep or P1.lcu_rep()
    data = D.bundle(rep, g, dedup=True, player_images=False)
    assert "voice_report" in data and "voice_report_v2" in data
    ok, err, info = D.post_info(g, data)
    assert ok and (str(G), str(GAME)) in relay.vr, (ok, err, info)
    return data, rep

def outcome_lines(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("播报结果：")]

def check_private(lines, rep=None):
    bad = [str(GAME), str(G), str(HX.VC), CH] + [p["puuid"] for p in HX.PARTS] + [p["riotIdGameName"] for p in HX.PARTS]
    if rep is not None:
        bad += [p.puuid for p in rep.players] + [p.name for p in rep.players]
    for ln in lines:
        for b in bad:
            assert b not in ln, (b, ln)
        assert re.fullmatch(r"播报结果：[a-z0-9_]+ 队列=\d+ 路径=(match|vr|-) 结束后=(\d+|\?)", ln), ln

def test_e2e_lcu_uuid_client_cloud_speaks(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    data, rep = client_posts_lcu(relay)
    assert all(len(p.puuid) == 36 for p in rep.players)
    bot, log, spoken, claims = HX._cloud(monkeypatch)
    asyncio.run(HX._run_game(bot, HX.spectator_game(), time.monotonic()))
    assert bot.paths == ["cloud"]
    assert [e[0] for e in log] == ["join", "play", "leave"], log
    assert claims == [(str(HX.VC), str(GAME))]
    assert spoken
    lines = outcome_lines(caplog)
    assert len(lines) == 1 and lines[0].startswith("播报结果：ok ")
    check_private(lines, rep)
    msgs = " ".join(r.getMessage() for r in caplog.records)
    for p in rep.players:
        assert p.puuid not in msgs

def test_e2e_lcu_client_claim_taken(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    client_posts_lcu(relay)
    bot, log, spoken, claims = HX._cloud(monkeypatch, claim=False)
    asyncio.run(HX._run_game(bot, HX.spectator_game(), time.monotonic()))
    assert log == []
    lines = outcome_lines(caplog)
    assert len(lines) == 1 and lines[0].startswith("播报结果：not_first ")
    check_private(lines)

def test_e2e_renamed_mvp(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    data, rep = client_posts_lcu(relay)
    vr = VR.parse(data["voice_report"])
    mvp_rid = next(p["u"] for p in vr["p"] if p["m"])
    mvp = next(p for p in HX.PARTS if VR.rid_key(p["riotIdGameName"], "NA1") == mvp_rid)
    game = HX.spectator_game()
    for p in game["participants"]:
        if p["puuid"] == mvp["puuid"]:
            p["riotId"] = "Renamed#NA1"
    bot, log, spoken, claims = HX._cloud(monkeypatch)
    asyncio.run(HX._run_game(bot, game, time.monotonic()))
    assert log and log[0][0] == "join"
    # PM 复核 1：MVP 对不上名单不再整局不念 → 念不点 MVP 的经典版（他的名字不出现，也不拿别人顶替 MVP）
    lines = outcome_lines(caplog)
    assert len(lines) == 1 and lines[0].startswith("播报结果：ok "), lines
    assert spoken and mvp["riotIdGameName"] not in spoken[0] and "Renamed" not in spoken[0]
    assert "MVP 对不上名单，念不点 MVP 的经典版" in " ".join(r.getMessage() for r in caplog.records)
    check_private(lines)

def test_e2e_renamed_teammate(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    data, rep = client_posts_lcu(relay)
    vr = VR.parse(data["voice_report"])
    mvp_rid = next(p["u"] for p in vr["p"] if p["m"])
    other = next(p for p in HX.PARTS if p["teamId"] == 100 and p["puuid"] != HX.PA and VR.rid_key(p["riotIdGameName"], "NA1") != mvp_rid)
    game = HX.spectator_game()
    for p in game["participants"]:
        if p["puuid"] == other["puuid"]:
            p["riotId"] = "Renamed#NA1"
    bot, log, spoken, claims = HX._cloud(monkeypatch)
    asyncio.run(HX._run_game(bot, game, time.monotonic()))
    assert [e[0] for e in log] == ["join", "play", "leave"]
    assert "Renamed" not in spoken[0]
    lines = outcome_lines(caplog)
    assert len(lines) == 1 and lines[0].startswith("播报结果：ok ")

def test_e2e_no_vr(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    bot, log, spoken, claims = HX._cloud(monkeypatch)
    asyncio.run(HX._run_game(bot, HX.spectator_game(), time.monotonic()))
    t0 = bot.t0
    import cloudbot.presence as PR
    async def rest():
        for i in range(1, PR.VR_TRIES):
            await bot.tick(t0 + PR.FAST_S + PR.VR_FIRST_S + i * PR.VR_RETRY_S)
    asyncio.run(rest())
    lines = outcome_lines(caplog)
    assert len(lines) == 1, lines
    check_private(lines)

def test_e2e_nobody_in_voice(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    client_posts_lcu(relay)
    bot, log, spoken, claims = HX._cloud(monkeypatch, members=())
    asyncio.run(HX._run_game(bot, HX.spectator_game(), time.monotonic()))
    lines = outcome_lines(caplog)
    assert log == [] and len(lines) == 1, lines
    check_private(lines)
