"""2026-12-19：客户端（官方机器人模式）已经在这个服务器发过这一局 → 云端不发文字，但照样进语音念。
以前云端连语音一起让路，而官方模式的客户端自己进不了语音 → 开着软件反而没人念。
PM 条件：两头都认领 voice_claim（先认领到的念）；时效（结束 3 分钟内、人还在频道、没进下一局）；guild_posted 不出第二份文字战报。"""
from __future__ import annotations

import asyncio
import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import adapter, main as M, presence as PR  # noqa: E402
import test_cloudbot_main as TM  # noqa: E402
import test_r212_voice as RV  # noqa: E402
from seamstress import discord_bot as D, tts, voice as V  # noqa: E402

G, A, B, VC = TM.G, TM.A, TM.B, TM.VC


def _rep():
    return adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])


def _match(end_s_ago: float):
    m = dict(TM.FIX["match"])
    m["info"] = dict(m["info"], gameEndTimestamp=int((time.time() - end_s_ago) * 1000))
    return m


def _bot(monkeypatch, post_result, members=(A,), claim=True):
    """poster 返回 post_result；语音频道里坐着 members；voice_claim 返回 claim。→ (bot, posted, voice_log, claims)"""
    posted, claims = [], []
    bot = M.CloudBot(TM.cfg(VOICE="1", VOICE_CLEAR_ONLY="0"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}),
                     poster=lambda rep, ch, gid="": posted.append(ch) or post_result)
    lib = RV.make_lib()
    ch = RV.FakeChannel(lib, VC)
    ch.members = [types.SimpleNamespace(id=u, bot=False) for u in members]
    guild = RV.FakeGuild({})
    guild.id = G
    guild.get_channel = lambda cid: ch if cid == VC else None
    bot.lib = lib
    bot.client.get_guild = lambda gid: guild if gid == G else None
    clip = tts.Clip(pcm=b"\0" * 3840, seconds=0.05, voice=tts.Voice("x", "x", "en-US", "fake"), text="hi")
    monkeypatch.setattr(V, "cloud_clip", lambda g, r, u: ({"text": "hi", "skip": ""}, clip, lambda code: None))
    monkeypatch.setattr(D, "voice_claim", lambda relay, token, ch_id, mid, **kw: claims.append((ch_id, mid)) or claim)
    rep = _rep()
    monkeypatch.setattr(adapter, "build_report", lambda *a: rep)
    return bot, posted, lib.log, claims


def _deliver(bot, end_s_ago=20.0, users=(A,)):
    ready = PR.Ready(PR.Game(key=("na1", 1), platform="na1"), _match(end_s_ago), None, {(G, VC): [str(u) for u in users]}, [TM.PA])
    asyncio.run(bot.deliver(ready))


def test_guild_posted_still_speaks_but_posts_no_second_text(monkeypatch):
    bot, posted, log, claims = _bot(monkeypatch, M.GUILD_POSTED)
    _deliver(bot)
    assert posted == [VC]                                   # 只问了一次中转（它回 guild_posted，没发第二份文字）
    assert [e[0] for e in log] == ["join", "play", "leave"]
    assert claims == [(str(VC), "5300000001")]               # 云端念之前先认领


def test_real_relay_guild_posted_reply_maps_to_voice_only(monkeypatch):
    """_post 真的走中转：中转回 dup + guild_posted → GUILD_POSTED（不发文字、不补发每人图片）。"""
    calls = []
    monkeypatch.setattr(D, "post_info", lambda g, data, **k: calls.append(data) or (True, "duplicate", {"reason": "guild_posted"}))
    monkeypatch.setattr(D, "upload_players", lambda *a, **k: calls.append("upload") or (True, ""))
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    assert bot._post(_rep(), str(VC), str(G)) == M.GUILD_POSTED
    assert len(calls) == 1 and calls[0]["skip_if_guild_posted"] is True


def test_channel_dup_still_claims_voice_and_yields_if_taken(monkeypatch):
    """2026-12-28：这个频道已经有人发过文字（或文字没发出去）→ 语音照样去认领；别人已经念过（认领不到）→ 不进频道。"""
    bot, posted, log, claims = _bot(monkeypatch, "", claim=False)
    _deliver(bot)
    assert claims == [(str(VC), "5300000001")] and log == []


def test_client_own_bot_spoke_first_cloud_yields(monkeypatch):
    """客户端用自己的机器人先认领了这个语音频道 + 这一局 → 云端认领不到 → 不进频道。"""
    bot, posted, log, claims = _bot(monkeypatch, M.GUILD_POSTED, claim=False)
    _deliver(bot)
    assert claims == [(str(VC), "5300000001")] and log == []


def test_cloud_spoke_first_client_yields():
    """反方向：云端已经认领 → 客户端的 play_in 认领不到 → not_first，不进频道（客户端用同一个 claim 协议）。"""
    lib = RV.lib_with()
    code = V.broadcast(RV.TOKEN, int(RV.USER), b"\0" * 3840, 0.1, time.monotonic() + 5, lib=lib, claim=lambda ch, g="": False)
    assert code == "not_first"
    assert "join" not in [e[0] for e in lib.log]


def test_stale_game_is_not_spoken(monkeypatch):
    bot, posted, log, claims = _bot(monkeypatch, M.GUILD_POSTED)
    _deliver(bot, end_s_ago=M.VOICE_FRESH_S + 30)
    assert log == [] and claims == []


def test_players_who_left_the_channel_are_not_spoken_to(monkeypatch):
    bot, posted, log, claims = _bot(monkeypatch, M.POSTED, members=(B,))   # 频道里只剩别人
    _deliver(bot, users=(A,))
    assert log == [] and claims == []


def test_players_already_in_the_next_game_are_not_spoken_to(monkeypatch):
    bot, posted, log, claims = _bot(monkeypatch, M.GUILD_POSTED)
    bot.machine.members[(str(G), str(A))] = types.SimpleNamespace(game=("na1", 2))
    _deliver(bot)
    assert log == [] and claims == []


def test_match_end_ms():
    assert M.match_end_ms({"info": {"gameEndTimestamp": 123}}) == 123
    assert M.match_end_ms({"info": {"gameStartTimestamp": 1000, "gameDuration": 60}}) == 61000
    assert M.match_end_ms({}) == 0 and M.match_end_ms(None) == 0
    assert M.match_end_ms({"info": {"gameEndTimestamp": "x"}}) == 0


def test_stale_log_carries_the_delay(monkeypatch, caplog):
    import logging
    caplog.set_level(logging.INFO)
    bot, posted, log, claims = _bot(monkeypatch, M.GUILD_POSTED)
    _deliver(bot, end_s_ago=M.VOICE_FRESH_S + 30)
    msg = " ".join(r.getMessage() for r in caplog.records)
    assert "stale" in msg and f"结束后 {int(M.VOICE_FRESH_S + 30)}" in msg
