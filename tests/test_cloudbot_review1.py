"""云端机器人 · 审查第 1 轮（CLOUDBOT-REVIEW-1）的修复：每条一个（或几个）测试。

B1 Riot 临时错误 ≠ 对局结束；B2 战报只发到结束时（或结束前 10 分钟内）真的在语音里的人的频道；S1 安装脚本；S3 日志；S4 云端让路
（客户端带 guild_id、中转 mock 的 dg 记录、云端带 skip_if_guild_posted）；S5 重连后重建语音状态；S6 结束待查的对局不把人挂住；
建议 1 / 2 / 3 / 6 / 8 / 9。中转（Worker）那一侧（S2 / S4 / S7 / 建议 4）在 tests/relay_cloud_test.mjs 里（test_relay_cloud.py 调起）。"""
import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import time
import types

import pytest

POSIX_ONLY = pytest.mark.skipif(os.name != "posix", reason="Linux 服务器上的部署脚本 / 权限检查：需要 POSIX bash 和 os.geteuid，Windows runner 上不适用")

from cloudbot import config as C, main as M, presence as PR, riot as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_cloudbot_main as TM  # noqa: E402

G, G2 = "111111111111111111", "222222222222222222"
A, B, C3 = "300000000000000001", "300000000000000002", "300000000000000003"
VC1, VC2, VC3 = "400000000000000001", "400000000000000002", "400000000000000003"
LA = {"puuid": "pa", "region": "na1"}
LB = {"puuid": "pb", "region": "na1"}
LC = {"puuid": "pc", "region": "na1"}
LOL = [{"name": "League of Legends", "type": 0}]
UNK = PR.UNKNOWN


def rich(state, start=1765900000000, details="Summoner's Rift (Ranked)"):
    return [{"name": "League of Legends", "type": 0, "state": state, "details": details, "start": start}]


def cur(gid, *puuids):
    return {"gameId": gid, "platformId": "NA1", "gameStartTime": 1765900000000, "participants": [{"puuid": p} for p in puuids or ("pa",)]}


def match(gid=7, *puuids):
    return {"info": {"gameId": gid, "platformId": "NA1", "participants": [{"puuid": p} for p in puuids or ("pa",)]}}


def drive(m, t0, t1, ans, step=5):
    """把 due() 的任务按 ans(job, t) 回答直到 t1；match 任务用 ans 的返回值当 MatchDto。→ [(t, Ready)]。"""
    out = []
    for t in range(t0, t1, step):
        for j in m.due(t):
            if j.kind == "match":
                r = m.on_match(j, ans(j, t), None, t)
                if r:
                    out.append((t, r))
            else:
                m.on_spectator(j, ans(j, t), t)
    return out


def in_voice(m, *who, t=0):
    for g, u, vc, l in who:
        m.voice(g, u, vc, l, t)
        m.presence(g, u, LOL, l, t)


# ======================================================================= B1
def test_b1_one_transient_error_mid_game_still_reports():
    """审查的复现（test_qa_transient_lost）：第 1200 秒 503 一次、1750 秒结束 → 以前 reports=[]，现在照发。"""
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA))

    def ans(j, t):
        if j.kind == "match":
            return match(7) if t > 1750 + 60 else None
        if j.kind == "poll" and t == 1200:
            return UNK                                     # Riot 出错一次
        return cur(7) if t < 1750 else None
    rs = drive(m, 0, 4000, ans)
    assert len(rs) == 1 and rs[0][1].channels == {(G, VC1): [A]} and not m.gave_up
    assert 1750 <= rs[0][0] - 60 <= 1750 + 120             # 结束是按真正的 404 判断的


def test_b1_unknown_keeps_the_60s_rhythm_and_gives_up_after_30_minutes():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA))
    m.on_spectator(m.due(0)[0], cur(7), 0)
    polls = []
    for t in range(60, 60 + 3000, 5):
        for j in m.due(t):
            if j.kind == "spectator":                      # 放弃以后：回到普通检测
                assert m.gave_up
                m.on_spectator(j, None, t)
                continue
            assert j.kind == "poll"
            polls.append(t)
            m.on_spectator(j, UNK, t)
    assert polls[:3] == [60, 120, 180]                     # 出错也按原节奏（对局中 60 秒）
    assert len(m.gave_up) == 1 and m.gave_up[0].reason == "unknown" and not m.games
    assert 60 + PR.UNKNOWN_MAX_S <= polls[-1] <= 60 + PR.UNKNOWN_MAX_S + 60
    # 放弃以后这个人回到普通检测（10 分钟一次）
    mem = m.members[(G, A)]
    assert mem.game is None and (mem.next_check is not None or mem.inflight)


def test_b1_unknown_spectator_and_match_dont_count_as_answers():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA))
    j = m.due(0)[0]
    m.on_spectator(j, UNK, 0)                               # 没在对局里时出错：按 10 分钟的节奏再问
    assert m.due(599) == [] and [x.kind for x in m.due(600)] == ["spectator"]
    # 英雄联盟刚关掉的"最后一次检查"出错：60 秒后再试，不丢
    m2 = PR.Machine()
    in_voice(m2, (G, A, VC1, LA))
    m2.on_spectator(m2.due(0)[0], None, 0)
    m2.presence(G, A, [], LA, 100)
    m2.on_spectator(m2.due(100)[0], UNK, 100)
    assert [x.kind for x in m2.due(160)] == ["spectator"]
    # 查 match-v5 时出错：不算次数
    m3 = PR.Machine()
    in_voice(m3, (G, A, VC1, LA))
    m3.on_spectator(m3.due(0)[0], cur(7), 0)
    m3.on_spectator(m3.due(60)[0], None, 60)
    tries = []
    for t in range(120, 120 + 1500, 5):
        for j in m3.due(t):
            if j.kind != "match":
                m3.on_spectator(j, None, t)
                continue
            tries.append(t)
            got = UNK if len(tries) <= 6 else match(7)
            r = m3.on_match(j, got, None, t)
            if r:
                tries.append("ready")
    assert tries[-1] == "ready" and not m3.gave_up


def test_b1_lookup_unknown_does_not_use_up_lookups():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    for t in range(0, 600, 5):
        for j in m.due(t):
            m.on_spectator(j, UNK, t)
    g = next(iter(m.games.values()))
    assert g.lookups == 0 and g.next_poll is not None


def test_b1_run_job_maps_errors_to_unknown():
    class Riot:
        def __init__(self, exc=None, val=None):
            self.exc, self.val = exc, val

        def active_game(self, *a):
            if self.exc:
                raise self.exc
            return self.val

        def match(self, *a):
            if self.exc:
                raise self.exc
            return self.val

        def timeline(self, *a):
            raise R.RiotUnavailable("timeline")

        def last_match_id(self, *a):
            return "NA1_7"
    spec = PR.Job("spectator", puuid="pa", platform="na1", member=(G, A))
    mj = PR.Job("match", puuid="pa", platform="na1", match_id="NA1_7")
    for exc in (R.RiotUnavailable("x"), R.RiotAuthError("401"), RuntimeError("boom")):
        bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=Riot(exc=exc), links=TM.FakeLinks({}))
        assert bot.run_job(spec) is PR.UNKNOWN
        assert bot.run_job(mj) == (PR.UNKNOWN, None)
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=Riot(val=None), links=TM.FakeLinks({}))
    assert bot.run_job(spec) is None and bot.run_job(mj) == (None, None)       # 404
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=Riot(val={"info": {}}), links=TM.FakeLinks({}))
    assert bot.run_job(mj) == ({"info": {}}, None)                              # 时间线出错：照发

    # 2026-12-18：密钥查进行中对局正常、只有这一局详情 403（某些轮换模式不开放）→ 不是 UNKNOWN、不报"密钥过期"
    class Split(Riot):
        def active_game(self, *a):
            return None

        def match(self, *a):
            raise R.RiotAuthError("match: HTTP 403")
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=Split(), links=TM.FakeLinks({}))
    assert bot.run_job(mj) == (PR.UNKNOWN, None)                                # 还没确认过密钥是好的：照旧
    assert bot.run_job(spec) is None
    # 2026-12-19 方案甲：交给状态机的是 FORBIDDEN（它改去中转取语音素材；没名单的局还是按 404 处理）
    assert bot.run_job(mj) == (PR.FORBIDDEN, None) and bot.auth_failed is False


# ======================================================================= B2
def test_b2_stale_channel_in_another_guild_is_not_used():
    """审查的复现：A 在 G、G2 都绑定了。昨天在 G2 的 VC3 待过，今天在 G 的 VC1 打 → 只发 G。"""
    m = PR.Machine()
    m.voice(G2, A, VC3, LA, 0)
    m.voice(G2, A, "", LA, 600)                            # 昨天离开
    t0 = 86400
    in_voice(m, (G, A, VC1, LA), t=t0)
    m.presence(G2, A, LOL, LA, t0)
    rs = drive(m, t0, t0 + 3000, lambda j, t: match(7) if j.kind == "match" else (cur(7) if t < t0 + 1500 else None))
    assert [r.channels for _t, r in rs] == [{(G, VC1): [A]}]


def test_b2_user_in_voice_now_wins_over_recent_channel_in_other_guild():
    m = PR.Machine()
    m.voice(G2, A, VC3, LA, 0)
    m.voice(G2, A, "", LA, 100)                            # 5 分钟前刚从 G2 出来
    in_voice(m, (G, A, VC1, LA), t=100)
    m.presence(G2, A, LOL, LA, 100)
    rs = drive(m, 100, 3000, lambda j, t: match(7) if j.kind == "match" else (cur(7) if t < 400 else None))
    assert [r.channels for _t, r in rs] == [{(G, VC1): [A]}]


def test_b2_teammate_not_in_voice_does_not_trigger_a_post():
    m = PR.Machine()
    m.voice(G, B, VC2, LB, 0)
    m.voice(G, B, "", LB, 10)                              # 上周待过 VC2（这里：很早以前）
    in_voice(m, (G, A, VC1, LA), t=5000)
    m.presence(G, B, LOL, LB, 5000)                        # B 在玩但不在语音
    rs = drive(m, 5000, 9000, lambda j, t: match(7, "pa", "pb") if j.kind == "match" else (cur(7, "pa", "pb") if t < 6500 else None))
    assert len(rs) == 1 and rs[0][1].channels == {(G, VC1): [A]} and rs[0][1].puuids == ["pa"]


def test_b2_left_voice_within_ten_minutes_before_the_end_still_counts():
    for left, expect in ((1500 - 590, {(G, VC1): [A, B]}), (1500 - 700, {(G, VC1): [A]})):
        m = PR.Machine()
        in_voice(m, (G, A, VC1, LA), (G, B, VC1, LB))
        m.on_spectator(m.due(0)[0], cur(7, "pa", "pb"), 0)
        for t in range(60, 1500, 60):
            for j in m.due(t):
                m.on_spectator(j, cur(7, "pa", "pb"), t)
            if t == (left // 60) * 60:
                m.voice(G, B, "", LB, left)
        for j in m.due(1500):
            m.on_spectator(j, None, 1500)                   # 结束
        ready = next(m.on_match(j, match(7, "pa", "pb"), None, 1560) for j in m.due(1560))
        assert ready.channels == expect, left


def test_b2_last_channel_is_forgotten_after_fifteen_minutes():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.voice(G, A, "", LA, 10)
    m.due(10 + PR.LAST_CHANNEL_TTL_S - 1)
    assert m.members[(G, A)].last_channel == VC1
    m.due(10 + PR.LAST_CHANNEL_TTL_S + 1)
    assert m.members[(G, A)].last_channel == "" and m.members[(G, A)].left_at is None


def test_b2_nobody_in_voice_at_the_end_means_no_match_fetch():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA))
    m.on_spectator(m.due(0)[0], cur(7), 0)
    m.voice(G, A, "", LA, 60)                              # 一开局就离开语音，打满 30 分钟
    for t in range(60, 1800, 60):
        for j in m.due(t):
            m.on_spectator(j, cur(7), t)
    for j in m.due(1800):
        m.on_spectator(j, None, 1800)
    assert not m.games and all(j.kind != "match" for t in range(1800, 3000, 5) for j in m.due(t))


# ======================================================================= S5 / S6
def test_s6_spectator_returning_an_ended_game_does_not_park_the_member():
    """审查附录 A：B 在对局结束后才进语音，spectator 还返回刚结束的那局 → 以前 B 之后 5000 秒没有任何任务。"""
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    for j in m.due(0):
        m.on_spectator(j, cur(7, "pa"), 0)
    for j in m.due(60):
        m.on_spectator(j, None, 60)
    m.voice(G, B, VC1, LB, 70)
    m.presence(G, B, LOL, LB, 70)
    for j in m.due(70):
        m.on_spectator(j, cur(7, "pb"), 70)
    jobs = [(t, j.kind) for t in range(75, 5000, 5) for j in m.due(t) if j.puuid == "pb"]
    assert jobs and jobs[0][1] == "spectator"


def test_s5_reconnect_clears_people_who_left_voice_during_the_outage():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA), (G, B, VC1, LB))
    m.on_spectator(m.due(0)[0], None, 0)
    gone = m.left_voice_except(G, {A}, 100)
    assert gone == [B] and m.members[(G, B)].channel == "" and m.members[(G, A)].channel == VC1
    assert not m.members[(G, B)].eligible()


def test_s5_scan_guild_rebuilds_from_the_gateway_cache():
    links = TM.FakeLinks({G: {A: {"puuid": "pa", "region": "na1"}, B: {"puuid": "pb", "region": "na1"}}})
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=links)
    now = time.monotonic()
    for u, l in ((A, LA), (B, LB)):
        bot.machine.voice(G, u, VC1, l, now)
        bot.machine.presence(G, u, LOL, l, now)
    ma = types.SimpleNamespace(id=int(A), bot=False, activities=[TM.LOL])
    mb = types.SimpleNamespace(id=int(B), bot=False, activities=[])            # 断线期间离开语音、关了游戏
    guild = types.SimpleNamespace(id=int(G), voice_channels=[types.SimpleNamespace(id=int(VC1), members=[ma])], stage_channels=[],
                                  get_member=lambda uid: {int(A): ma, int(B): mb}.get(uid))
    asyncio.run(bot.scan_guild(guild))
    sa, sb = bot.machine.members[(G, A)], bot.machine.members[(G, B)]
    assert sa.channel == VC1 and sa.lol
    assert sb.channel == "" and not sb.eligible()          # REVIEW-2 R6：缓存里没有 activity 不喂（lol 留着，不在语音就不满足条件）


# ======================================================================= 建议 1 / 2 / 3 / 8 / 9
def test_suggestion1_voice_event_with_empty_activities_does_not_end_a_rich_game():
    links = TM.FakeLinks({G: {A: {"puuid": "pa", "region": "na1"}}})
    bot = M.CloudBot(TM.cfg(MEMBERS_INTENT="0"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=links)
    now = time.monotonic()
    bot.machine.voice(G, A, VC1, LA, now)
    bot.machine.presence(G, A, rich("In Game"), LA, now)
    assert bot.machine.in_game(G, A)
    me = types.SimpleNamespace(id=int(A), bot=False, guild=types.SimpleNamespace(id=int(G)), activities=[])
    asyncio.run(bot.client.on_voice_state_update(me, None, types.SimpleNamespace(channel=types.SimpleNamespace(id=int(VC2)))))
    g = next(iter(bot.machine.games.values()))
    assert g.ended is None and bot.machine.members[(G, A)].channel == VC2


def test_suggestion2_deliver_tasks_are_kept_referenced():
    riot = TM.FakeRiot()
    gate = []

    def poster(rep, ch, gid=""):
        gate.append(ch)
        return True
    bot, _ = TM.make_bot(riot=riot, poster=poster)

    async def go():
        t = time.monotonic() + 10_000
        me = TM.member(TM.A, [TM.LOL])
        await bot.client.on_voice_state_update(me, None, types.SimpleNamespace(channel=types.SimpleNamespace(id=TM.VC)))
        riot.game = {"gameId": 5300000001, "platformId": "NA1", "participants": [{"puuid": TM.PA}]}
        await bot.tick(t)
        riot.game = None
        await bot.tick(t + PR.FAST_S)
        await bot.tick(t + 2 * PR.FAST_S)
        assert len(bot.tasks) == 1                          # 发送中：引用留着
        for _ in range(200):
            if not bot.tasks:
                break
            await asyncio.sleep(0.05)
        assert not bot.tasks and gate == [str(TM.VC)]       # 发完：自己删掉
    asyncio.run(go())


def test_suggestion3_teammates_pending_rich_games_give_one_ready():
    m = PR.Machine()
    in_voice(m, (G, A, VC1, LA), (G, B, VC1, LB))
    for u, l in ((A, LA), (B, LB)):
        m.presence(G, u, rich("In Game"), l, 0)
    for t in range(0, 600, 5):                              # 两个人的 pending 对局都没问到 gameId
        for j in m.due(t):
            m.on_spectator(j, None, t)
    assert len(m.games) == 2
    for u, l in ((A, LA), (B, LB)):
        m.presence(G, u, rich("In Lobby"), l, 1500)
    fetches, readies = [], []
    for t in range(1500, 2200, 5):
        for j in m.due(t):
            if j.kind == "match":
                fetches.append(t)
                r = m.on_match(j, match(7, "pa", "pb"), None, t)
                if r:
                    readies.append(r)
    assert len(readies) == 1 and len(fetches) == 1 and not m.games      # 只查一遍，两个人的 pending 并成一份
    assert readies[0].channels == {(G, VC1): [A, B]} and readies[0].puuids == ["pa", "pb"]


def test_suggestion8_tft_is_not_league():
    assert PR.lol_activity(rich("In Game", details="Teamfight Tactics (Ranked)")) is None
    assert PR.lol_activity(rich("游戏中", details="云顶之弈")) is None
    assert PR.lol_activity(rich("In Game")) is not None
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game", details="Teamfight Tactics (Normal)"), LA, 0)
    assert m.due(0) == [] and not m.games


def test_suggestion9_remake_is_posted_but_not_spoken(monkeypatch):
    from cloudbot import adapter
    bot = M.CloudBot(TM.cfg(VOICE="1"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}),
                     poster=lambda rep, ch, gid="": True)
    spoke = []

    async def speak(rep, gid, ch, **kw):
        spoke.append(ch)
    bot.speak = speak
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    ready = PR.Ready(PR.Game(key=("na1", 1), platform="na1"), TM.FIX["match"], None, {(G, VC1): [A]}, [TM.PA])
    monkeypatch.setattr(adapter, "build_report", lambda *a: rep)
    asyncio.run(bot.deliver(ready))
    assert spoke == [VC1]
    rep.score8 = dict(rep.score8 or {}, remake=True)
    asyncio.run(bot.deliver(ready))
    assert spoke == [VC1]


# ======================================================================= S3 / 建议 6
def test_s3_debug_never_reaches_the_raw_gateway_logger(caplog):
    root = logging.getLogger()
    keep = (root.level, list(root.handlers), {n: logging.getLogger(n).level for n in M.QUIET_LOGGERS + ("cloudbot",)})
    try:
        M.setup_logging("DEBUG")
        assert logging.getLogger("cloudbot").getEffectiveLevel() == logging.DEBUG
        for n in ("discord.gateway", "discord", "discord.http", "urllib3"):
            assert logging.getLogger(n).getEffectiveLevel() >= logging.INFO, n
        caplog.set_level(logging.DEBUG, logger="cloudbot")
        logging.getLogger("discord.gateway").debug("WebSocket Event: %s", {"t": "PRESENCE_UPDATE", "d": {"user": {"id": B}}})
        assert not [r for r in caplog.records if B in r.getMessage()]
        M.setup_logging("WARNING")
        assert logging.getLogger("discord.gateway").getEffectiveLevel() == logging.WARNING
    finally:
        root.setLevel(keep[0])
        root.handlers[:] = keep[1]
        for n, lv in keep[2].items():
            logging.getLogger(n).setLevel(lv)


def test_suggestion6_secrets_are_scrubbed_from_the_environment():
    env = {"DISCORD_TOKEN": "t", "RELAY_URL": "https://x", "CLOUD_SECRET": "s", "RIOT_API_KEY": "k", "LANGUAGE": "zh"}
    cfg = C.load(dict(env))
    M.scrub_env(env)
    assert env == {"LANGUAGE": "zh"} and cfg.discord_token == "t" and cfg.riot_key == "k"


# ======================================================================= S4（云端 + 客户端 + mock 中转）
def test_s4_cloud_posts_with_guild_and_skip_flag_and_yields(monkeypatch):
    from cloudbot import adapter
    from seamstress import discord_bot as D
    seen = []

    def fake_post_info(g, data, timeout=20, session=None, players=None):
        seen.append(data)
        return True, "duplicate", {"reason": "guild_posted"}
    monkeypatch.setattr(D, "post_info", fake_post_info)
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    assert bot._post(rep, VC1, G) == M.GUILD_POSTED        # 让路：不发文字（语音照常，见 test_cloud_voice_when_client_posted.py）
    assert seen[0]["guild_id"] == G and seen[0]["skip_if_guild_posted"] is True and seen[0]["match_id"] == "5300000001"


def _rep():
    from cloudbot import adapter
    from seamstress import discord_bot as D
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    return rep, D


def test_s4_client_bundle_carries_the_guild_of_the_selected_channel(monkeypatch):
    rep, D = _rep()
    monkeypatch.setattr(D, "player_pack", lambda *a, **k: [])
    base = {"discord_radar": False, "language": "en"}
    bot = dict(base, discord_mode="bot", discord_channel_id=VC2, discord_guild_id=G)
    off = dict(base, discord_mode="official", discord_official_channel_id=VC2, discord_official_guild_id=G2)
    assert D.bundle(rep, bot, dedup=True, with_images=False, player_images=False)["guild_id"] == G
    assert D.bundle(rep, off, dedup=True, with_images=False, player_images=False)["guild_id"] == G2
    assert "guild_id" not in D.bundle(rep, bot, dedup=False, with_images=False, player_images=False)    # 手动重发 / 测试
    assert "guild_id" not in D.bundle(rep, dict(base, discord_mode="webhook", discord_guild_id=G), dedup=True,
                                      with_images=False, player_images=False)
    assert "guild_id" not in D.bundle(rep, dict(bot, discord_guild_id="nope"), dedup=True, with_images=False, player_images=False)


def test_s4_settings_keep_the_guild_ids():
    from seamstress import config as config_mod
    for k in ("discord_guild_id", "discord_official_guild_id"):
        assert config_mod.DEFAULT_GENERAL[k] == "" and k in config_mod.NEW_GENERAL_KEYS_2_2
    assert config_mod.discord_guild({"discord_mode": "bot", "discord_guild_id": G}) == G
    assert config_mod.discord_guild({"discord_mode": "official", "discord_official_guild_id": G2, "discord_guild_id": G}) == G2
    assert config_mod.discord_guild({"discord_mode": "bot", "discord_guild_id": "x"}) == ""


def test_s4_mock_relay_records_guild_posts_like_the_worker():
    from mock_relay import FakeHttpRelay
    from seamstress import discord_bot as D
    MINE = "https://mine.example.workers.dev"
    TOKEN, CLOUD = "Bot " + "b" * 30, "Bot " + "o" * 30
    TXT, TXT2 = "500000000000000001", "500000000000000002"
    relay = FakeHttpRelay(MINE, official=True, guilds={G: {"name": "G", "channels": [{"id": TXT, "name": "post"}]},
                                                        G2: {"name": "G2", "channels": [{"id": TXT2, "name": "x"}]}})
    p = lambda auth, body: relay.post(MINE + "/discord/post", headers={"Authorization": auth}, json=body).json()   # noqa: E731
    assert p(TOKEN, {"channel_id": TXT, "match_id": "7", "guild_id": G})["ok"]
    assert p(CLOUD, {"channel_id": VC1, "match_id": "7", "guild_id": G, "skip_if_guild_posted": True}) == \
        {"ok": True, "dup": True, "reason": "guild_posted"}
    # 别的局 / 别的服务器 / 客户端谎报服务器：云端照发
    assert not p(CLOUD, {"channel_id": VC1, "match_id": "8", "guild_id": G, "skip_if_guild_posted": True}).get("dup")
    assert not p(CLOUD, {"channel_id": VC3, "match_id": "7", "guild_id": G2, "skip_if_guild_posted": True}).get("dup")
    assert p(TOKEN, {"channel_id": TXT2, "match_id": "9", "guild_id": G})["ok"]
    assert not p(CLOUD, {"channel_id": VC1, "match_id": "9", "guild_id": G, "skip_if_guild_posted": True}).get("dup")
    # Link：中转按 key 知道服务器
    key = relay.authorize("s" * 32, G)
    assert p("Link " + key, {"channel_id": TXT, "match_id": "10"})["ok"]
    assert p(CLOUD, {"channel_id": VC1, "match_id": "10", "guild_id": G, "skip_if_guild_posted": True}).get("reason") == "guild_posted"
    # post_info 把 reason 交给调用方
    g = {"discord_mode": "bot", "discord_bot_token": "o" * 30, "discord_channel_id": VC1, "relay_mode": "custom", "party_relay": MINE}
    ok, err, info = D.post_info(g, {"v": 1, "channel_id": VC1, "match_id": "7", "guild_id": G, "skip_if_guild_posted": True}, session=relay)
    assert (ok, err, info.get("reason")) == (True, "duplicate", "guild_posted")


def test_s4_ui_saves_the_guild_id_with_the_channel():
    js = open(os.path.join(ROOT, "seamstress", "ui", "flowset.js"), encoding="utf-8").read()
    assert "gid: 'discord_guild_id'" in js and "gid: 'discord_official_guild_id'" in js
    assert "setG(keys.gid, src.guildId())" in js and "guildId: () => gg.id" in js
    assert "setG(OFF_KEYS.gid, r.guild_id || '')" in js
    assert "BOT.gidTried" in js                              # 以前连好的：后台补一次服务器 id


# ======================================================================= S1
def _read(name):
    return open(os.path.join(ROOT, "cloudbot", name), encoding="utf-8").read()


def test_s1_install_keeps_code_root_owned_and_hardens_the_unit():
    ins = _read("install.sh")
    assert "--add safe.directory" not in ins and "git config --global" not in ins   # 只对管理员自己的本地源仓库单条命令 -c
    assert 'chown -R root:root "$DIR"' in ins and "go-w" in ins
    assert not re.search(r'chown -R "\$USER_NAME[^"]*" "\$DIR"', ins)
    for line in ("ProtectSystem=strict", "ProtectHome=yes", "NoNewPrivileges=yes", "PrivateTmp=yes", "ReadWritePaths=${STATE}",
                 "StateDirectory=seamstress-cloudbot", "CapabilityBoundingSet=", "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX",
                 "PrivateDevices=yes", "LockPersonality=yes"):
        assert line in ins, line
    assert "MemoryDenyWriteExecute=yes" not in ins
    assert "core.fsmonitor=false" in ins and "core.hooksPath=/dev/null" in ins
    assert "SEAMSTRESS_REF" in ins and "checkout -q --force --detach FETCH_HEAD" in ins
    assert "clear" in ins                                    # CLOUD_SECRET 打印后提示清屏


@POSIX_ONLY
@pytest.mark.parametrize("name", ["install.sh", "update.sh", "register.sh"])
def test_s1_scripts_are_wrapped_in_main_against_truncation(name):
    src = _read(name).rstrip()
    assert src.splitlines()[-1] == 'main "$@"' and "\nmain() {" in src
    assert "--add safe.directory" not in src and "git config --global" not in src
    r = subprocess.run(["bash", "-n", os.path.join(ROOT, "cloudbot", name)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    # 截断：只要最后一行没下载到，什么都不执行
    cut = src[: src.rindex('main "$@"')]
    r = subprocess.run(["bash", "-c", cut + "\necho NOT_RUN_YET"], capture_output=True, text=True)
    assert "NOT_RUN_YET" in r.stdout and "要用" not in r.stderr


@pytest.mark.parametrize("name", ["update.sh", "register.sh"])
def test_s1_root_scripts_refuse_a_code_dir_not_owned_by_root(name):
    src = _read(name)
    assert '! -user root -o \\( ! -type l -perm /0022 \\)' in src and "exit 1" in src   # REVIEW-2 R4：属组 / 其他人可写也拒绝
    if name == "update.sh":
        assert "chown -R seamstress" not in src and "core.hooksPath=/dev/null" in src
        assert "/etc/seamstress-cloudbot.ref" in src
