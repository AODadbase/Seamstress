"""2026-12-28 语音播报第一阶段（PM 要求）：每局每个要念的语音频道最后一行固定格式的「播报结果：<原因码>」，
不写玩家名、puuid、对局号、频道 / 服务器号、密钥。这里对盘点文档「不播报原因」表里云端能看到的每一条做故障注入，
确认原因码对、而且只出现一次。表里第 4、5、7、8 条（没 /绑定、国服、没开活动状态、短局漏检）云端根本看不到这一局，
记不了日志——那是第二阶段（软件触发）要解决的；第 2、3、11、13 条在软件端（见文件末尾和 relay_official_test.mjs）。

盘点文档：https://claude.ai/artifact/LhBwQ168VMvvVD6rhygP2p"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import adapter, main as M, presence as PR  # noqa: E402
import test_cloudbot_main as TM  # noqa: E402
import test_voice_pm_conditions as PMC  # noqa: E402
import test_cloud_voice_when_client_posted as CP  # noqa: E402
from seamstress import ai_voice as AI, voice as V, voice_relay as VR  # noqa: E402

GAME = 5300000001
FORBIDDEN = [str(GAME), str(TM.G), str(TM.VC), str(TM.A), str(TM.PA)] + [p["puuid"] for p in TM.FIX["match"]["info"]["participants"]] \
    + [p["riotIdGameName"] for p in TM.FIX["match"]["info"]["participants"]]


def outcomes(caplog) -> list:
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("播报结果：")]
    for ln in lines:
        assert re.fullmatch(r"播报结果：[a-z0-9_]+ 队列=\d+ 路径=(match|vr|-) 结束后=(\d+|\?)", ln), ln
        for bad in FORBIDDEN:
            assert bad not in ln, (bad, ln)                    # 不写名字 / puuid / 对局号 / 频道号
    return [ln.split()[0].split("：", 1)[1] for ln in lines]


@pytest.fixture
def cap(caplog):
    caplog.set_level(logging.INFO)
    return caplog


# ======================================================================= speak() 里的每一种结局
def _speak(monkeypatch, tmp_path, cap, **env):
    bot, rep, played, usage, script = PMC._speak_bot(monkeypatch, tmp_path, **env)
    return bot, rep, played, usage, script


def test_1_no_azure(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap)
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["no_azure"]


def test_ok_line(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, **PMC.AZ)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: PMC._clip("azure"))
    assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "ok"
    assert outcomes(cap) == ["ok"]


def test_19_azure_failed(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, **PMC.AZ)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["no_clear_voice"]


def test_19_azure_daily_cap(monkeypatch, tmp_path, cap):
    bot, rep, played, usage, _s = _speak(monkeypatch, tmp_path, cap, AZURE_DAILY_CHARS="100", **PMC.AZ)
    usage.add("", chars=90)
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["no_clear_voice"] and "AZURE_DAILY_CHARS=100" in cap.text


@pytest.mark.parametrize("code", ["no_permission", "no_e2ee", "connect_failed", "timeout", "busy", "play_failed", "no_opus"])
def test_6_19_20_play_codes(monkeypatch, tmp_path, cap, code):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, VOICE_CLEAR_ONLY="0")

    async def play_in(*a, **k):
        return code
    monkeypatch.setattr(V, "play_in", play_in)
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == [code]


def test_20_not_first(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, VOICE_CLEAR_ONLY="0")

    async def play_in(*a, **k):
        return "not_first"
    monkeypatch.setattr(V, "play_in", play_in)
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["not_first"]


def test_tts_failed(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, VOICE_CLEAR_ONLY="0")
    monkeypatch.setattr(V, "cloud_clip", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["tts_failed"]


def test_18_rule_skip(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, VOICE_CLEAR_ONLY="0")
    monkeypatch.setattr(V, "cloud_clip", lambda *a, **k: ({"text": "", "skip": "unrated"}, None, lambda c: None))
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["skip_unrated"]


def test_18_no_channel_and_empty(monkeypatch, tmp_path, cap):
    bot, rep, *_ = _speak(monkeypatch, tmp_path, cap, VOICE_CLEAR_ONLY="0")
    bot.client.get_guild = lambda gid: None
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    ch = types.SimpleNamespace(members=[types.SimpleNamespace(id=1, bot=True)])
    bot.client.get_guild = lambda gid: types.SimpleNamespace(get_channel=lambda cid: ch)
    asyncio.run(bot.speak(rep, TM.G, TM.VC))
    assert outcomes(cap) == ["no_channel", "empty"]


# ======================================================================= deliver()：时效、离开、下一局、文字失败
def test_17_stale_left_next_game(monkeypatch, cap):
    bot, *_ = CP._bot(monkeypatch, M.GUILD_POSTED)
    CP._deliver(bot, end_s_ago=M.VOICE_FRESH_S + 30)
    bot, *_ = CP._bot(monkeypatch, M.POSTED, members=(TM.B,))
    CP._deliver(bot, users=(TM.A,))
    bot, *_ = CP._bot(monkeypatch, M.GUILD_POSTED)
    bot.machine.members[(str(TM.G), str(TM.A))] = types.SimpleNamespace(game=("na1", 2))
    CP._deliver(bot)
    assert outcomes(cap) == ["stale", "left", "next_game"]


def test_16_text_failure_still_ends_with_a_voice_result(monkeypatch, cap):
    bot, posted, log, claims = CP._bot(monkeypatch, "", claim=True)
    CP._deliver(bot)
    assert claims and outcomes(cap) == ["ok"]


def _ready():
    g = PR.Game(key=("na1", GAME), platform="na1", game_id=GAME, queue_id=420, mode="rich")
    g.ended = time.monotonic() - 20
    return PR.Ready(g, TM.FIX["match"], TM.FIX["timeline"], {(str(TM.G), str(TM.VC)): [str(TM.A)]}, [TM.PA])


def _bot(**env):
    env.setdefault("VOICE", "1")
    return M.CloudBot(TM.cfg(**env), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}), poster=lambda *a, **k: M.POSTED)


def test_18_unreadable_practice_remake(monkeypatch, cap):
    bot = _bot()
    monkeypatch.setattr(bot, "fetch_titles", lambda r: None)
    build = adapter.build_report
    practice = build(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    practice.mode = "PRACTICETOOL"
    remake = build(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    remake.score8 = dict(remake.score8 or {}, remake=True)
    for rep in (None, practice, remake):
        monkeypatch.setattr(adapter, "build_report", lambda *a, _r=rep: _r)
        asyncio.run(bot.deliver(_ready()))
    assert outcomes(cap) == ["unreadable", "practice", "remake"]


def test_voice_off_writes_no_result(monkeypatch, cap):
    bot = _bot(VOICE="0")
    monkeypatch.setattr(adapter, "build_report", lambda *a: None)
    asyncio.run(bot.deliver(_ready()))
    assert outcomes(cap) == []


# ======================================================================= 状态机：没人听、Riot 出错、没数据、没素材
def test_listener_and_gave_up_reasons(cap):
    bot = _bot()
    bot.machine.no_listener.append(420)
    mk = lambda reason, q: types.SimpleNamespace(reason=reason, queue_id=q, game_id=GAME, platform="na1",   # noqa: E731
                                                 channels={(str(TM.G), str(TM.VC)): [str(TM.A)]})
    bot.machine.gave_up.extend([mk("unknown", 420), mk("no_vr", 2400), mk("no_match", 450)])
    bot._log_gave_up()
    assert outcomes(cap) == ["no_listener", "riot_error", "no_material", "no_data"]
    assert bot.machine.no_listener == [] and bot.machine.gave_up == []


def test_gave_up_after_voice_from_material_is_not_a_failure(cap):
    bot = _bot()
    g = types.SimpleNamespace(reason="no_match", queue_id=2400, game_id=GAME, platform="na1", channels={(str(TM.G), str(TM.VC)): []})
    bot.machine.was_voiced = lambda *a: True
    bot.machine.gave_up.append(g)
    bot._log_gave_up()
    assert outcomes(cap) == []


# ======================================================================= 软件交的素材：太早、对不上、这个服务器没有
def _vr_ready(vr_by_guild, vr_only=True, roster=None):
    g = PR.Game(key=("na1", GAME), platform="na1", game_id=GAME, queue_id=2400, mode="rich")
    g.ended = time.monotonic() - 20
    g.vr_only = vr_only
    g.roster = roster or {}
    return PR.Ready(g, None, None, {(str(TM.G), str(TM.VC)): [str(TM.A)]}, [TM.PA], vr=vr_by_guild)


def test_12_14_vr_missing_bad_early(cap):
    import test_hextech_voice_relay as HX
    bot = _bot(**PMC.AZ)
    asyncio.run(bot.deliver_vr(_vr_ready({})))                                       # 只能靠素材，这个服务器没有
    vr = VR.parse(HX._good())
    asyncio.run(bot.deliver_vr(_vr_ready({str(TM.G): {"vr": vr, "t": 0}}, roster={})))          # 名单对不上
    asyncio.run(bot.deliver_vr(_vr_ready({str(TM.G): {"vr": vr, "t": 1}})))                     # 写在结束前很久
    assert outcomes(cap) == ["no_material", "vr_bad_not_in_roster", "vr_early"]


# ======================================================================= 缺英雄名不交给 AI（「这把我方都没有英雄」）
def test_missing_champion_is_not_handed_to_the_ai(monkeypatch):
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    assert V.champs_known(rep, "zh")
    calls = []
    monkeypatch.setattr(V.VoiceCast, "make_clip", lambda self, *a, **k: calls.append("ai") or ({"text": "x", "ai": "ai"}, None))
    monkeypatch.setattr(V, "classic_clip", lambda g, r, engine=None: ({"text": "经典", "skip": "", "ai": "classic"}, None))
    monkeypatch.setattr(V.VoiceCast, "ai_on", lambda self: True)
    monkeypatch.setattr(V.VoiceCast, "choose", lambda self: ("eng", "voice", "zh", ""))
    from seamstress import postgame as P
    mate = next(p for p in P.squad(rep) if not p.me) if any(not p.me for p in P.squad(rep)) else P.squad(rep)[0]
    for bad in ("", "#904", "?"):
        mate.champion = bad
        assert not V.champs_known(rep, "zh")
        script, clip, settle = V.cloud_clip({"language": "zh"}, rep)
        assert script["ai"] == "ai_fallback:no_champ" and script["text"] == "经典"
    assert calls == []


# ======================================================================= 软件端（第 10、11 条）：素材为什么没交、中转收没收下
def test_11_client_logs_why_no_material(monkeypatch, caplog):
    import test_hextech_voice_relay as HX
    from seamstress import discord_bot as D
    caplog.set_level(logging.INFO, logger="seamstress.discord_bot")
    rep = HX.client_rep()
    rep.queue_id = 1700
    g = {"discord_mode": "official", "discord_link_key": "a" * 32, "discord_official_channel_id": HX.CH,
         "discord_official_guild_id": "111122223333444455", "language": "zh"}
    D.bundle(rep, g, dedup=True, player_images=False)
    msgs = [r.getMessage() for r in caplog.records if r.getMessage().startswith("语音素材")]
    assert msgs == ["语音素材：这一局没交给云端（arena）"]
    for p in rep.players:
        assert p.name not in msgs[0] and (not p.puuid or p.puuid not in msgs[0])


def test_pack_why_codes():
    import test_hextech_voice_relay as HX
    rep = HX.client_rep()
    why = []
    rep.sample = True
    assert VR.pack(rep, why) is None and why == ["sample"]
    rep.sample = False
    for p in rep.players:
        p.tag, p.puuid = "", "short"
    why = []
    assert VR.pack(rep, why) is None and why == ["no_id"]


# ======================================================================= reviewer / 测试员第 1 轮找到的问题（复现测试）
def test_mvp_pushed_into_the_bottom_two_by_a_drop_is_rejected():
    """5 人、MVP 第 3 名（合规）；第 5 名对不上名单被丢 → 4 人里 MVP 第 3 = 倒数第 2：会被同时夸和点名垫底 → 整份不念。"""
    roster = {f"P{i}".ljust(78, "x"): {"champ": 1, "team": 100, "name": f"N{i}#NA1"} for i in range(1, 6)}
    ps = [{"u": VR.rid_key(f"N{i}", "NA1"), "r": i, "m": 1 if i == 3 else 0} for i in range(1, 6)]
    del roster["P5".ljust(78, "x")]
    assert VR.match_roster(ps, roster) == ([], "mvp_rank")
    del roster["P4".ljust(78, "x")]
    roster["P5".ljust(78, "x")] = {"champ": 1, "team": 100, "name": "N5#NA1"}
    out, why = VR.match_roster(ps, roster)                                  # 丢的是第 4 名：4 人里 MVP 还是第 3（倒数第 2）
    assert why == "mvp_rank"
    ps2 = [dict(p, m=1 if p["r"] == 1 else 0) for p in ps]
    out, why = VR.match_roster(ps2, roster)
    assert why == "" and [p["r"] for p in out] == [1, 2, 3, 4]


def test_exception_inside_speak_still_writes_one_line(monkeypatch, cap):
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)

    async def boom(*a, **k):
        raise RuntimeError("discord blew up")
    monkeypatch.setattr(V, "play_in", boom)
    monkeypatch.setattr(bot, "speak", M.CloudBot.speak.__get__(bot))
    CP._deliver(bot)
    assert outcomes(cap) == ["error"]


def test_fast_path_then_match_writes_one_line(monkeypatch, cap):
    """快速播报那一路已经念了（mark_voiced）→ 对局详情那一路不再进 speak、不再写第二行。"""
    bot, posted, log, claims = CP._bot(monkeypatch, M.GUILD_POSTED)
    bot.machine.mark_voiced("na1", GAME, str(TM.G), time.monotonic())
    CP._deliver(bot)
    assert outcomes(cap) == [] and log == []


def test_fast_path_failure_is_not_a_result_when_match_follows(cap):
    """不是只靠素材的模式：素材对不上 / 太早不算结局（后面还有对局详情），不写行。"""
    import test_hextech_voice_relay as HX
    bot = _bot(**PMC.AZ)
    vr = VR.parse(HX._good())
    asyncio.run(bot.deliver_vr(_vr_ready({str(TM.G): {"vr": vr, "t": 0}}, vr_only=False, roster={})))
    asyncio.run(bot.deliver_vr(_vr_ready({str(TM.G): {"vr": vr, "t": 1}}, vr_only=False)))
    assert outcomes(cap) == []


def test_vr_path_is_labelled_vr(monkeypatch, cap):
    import test_hextech_voice_relay as HX
    bot = _bot(VOICE_CLEAR_ONLY="0")

    async def speak(*a, **k):
        M.outcome("ok", 2400, k.get("path"), None)
        return "ok"
    monkeypatch.setattr(bot, "speak", speak)
    vr = VR.parse(HX._good())
    asyncio.run(bot.deliver_vr(_vr_ready({str(TM.G): {"vr": vr, "t": 0}}, roster=HX.roster())))
    assert [r.getMessage() for r in cap.records if r.getMessage().startswith("播报结果")][0].split()[2] == "路径=vr"


def test_gave_up_writes_lines_only_for_guilds_not_voiced(cap):
    bot = _bot()
    G2 = 999999999999999999
    g = types.SimpleNamespace(reason="no_match", queue_id=450, game_id=GAME, platform="na1",
                              channels={(str(TM.G), str(TM.VC)): [], (str(G2), "1"): []})
    bot.machine.mark_voiced("na1", GAME, str(TM.G), time.monotonic())
    bot.machine.gave_up.append(g)
    bot._log_gave_up()
    assert outcomes(cap) == ["no_data"]


def test_no_listener_once_per_game():
    m = PR.Machine()
    for _ in range(2):                                            # 两个队友各自的 Game、同一局
        g = PR.Game(key=("na1", object()), platform="na1", game_id=GAME, queue_id=420, mode="rich")
        m.games[g.key] = g
        m._end(g, time.monotonic())
    assert m.no_listener == []                                    # 先等等：队友那份可能有人听
    m._flush_unheard(time.monotonic() + PR.NL_WAIT_S + 1)
    assert m.no_listener == [420]
    m._flush_unheard(time.monotonic() + PR.NL_WAIT_S + 999)
    assert m.no_listener == [420]                                 # 只写一次


def test_no_listener_not_written_when_a_teammate_copy_was_heard():
    """第 2 轮 reviewer 小意见：一个队友那份没人听、另一个那份有人听并交出 → 不写 no_listener（只有那边的频道结果）。"""
    m = PR.Machine()
    t0 = time.monotonic()
    a = PR.Game(key=("na1", object()), platform="na1", game_id=GAME, queue_id=420, mode="rich")
    b = PR.Game(key=("na1", object()), platform="na1", game_id=GAME, queue_id=420, mode="rich")
    m.games[a.key], m.games[b.key] = a, b
    m._end(a, t0)                                                 # a：没人在语音里
    m._flush_unheard(t0 + PR.NL_WAIT_S + 1)
    assert m.no_listener == []                                    # b 还在跟这一局（等对局详情）：继续等
    m.games.pop(b.key)
    m.delivered[("na1", GAME)] = (t0, {(str(TM.G), str(TM.VC))})  # b 交出了（有人听到）
    m._flush_unheard(t0 + PR.NL_WAIT_S + 2)
    assert m.no_listener == [] and not m._nl_wait


def test_no_listener_written_when_teammate_copy_gave_up_unheard():
    m = PR.Machine()
    t0 = time.monotonic()
    a = PR.Game(key=("na1", object()), platform="na1", game_id=GAME, queue_id=420, mode="rich")
    m.games[a.key] = a
    m._end(a, t0)
    m._flush_unheard(t0 + PR.NL_WAIT_S + 1)
    assert m.no_listener == [420]


def test_settings_key_for_the_one_time_auto_enable():
    from seamstress import config
    assert config.DEFAULT_GENERAL["discord_report_auto"] is False and "discord_report_auto" in config.SETTINGS_GENERAL_KEYS


def test_client_drops_only_a_teammate_without_tag():
    import test_voice_phase1 as P1
    from seamstress import voice_script as VS
    rep = P1.lcu_rep()
    mvp = VS.cast(rep)["mvp"]
    other = next(p for p in rep.players if p.mine and p is not mvp)
    other.tag = ""
    d = VR.pack(rep)
    assert d is not None and len(d["p"]) == 4 and [p["r"] for p in d["p"]] == [1, 2, 3, 4]
    mvp.tag = ""
    why = []
    assert VR.pack(rep, why) is None and why == ["no_id"]


# ======================================================================= reviewer 第 2 轮
def test_vr_only_one_guild_delivered_other_missing_writes_one_line_each():
    m = PR.Machine()
    g = PR.Game(key=("na1", GAME), platform="na1", game_id=GAME, queue_id=2400, mode="rich")
    g.channels = {("111", "1"): ["u1"], ("222", "2"): ["u2"]}
    g.vr, g.vr_only, g.vr_done, g.vr_tries = True, True, {"111"}, PR.VR_TRIES - 1
    m.games[g.key] = g
    job = PR.Job(kind="vr", game=g.key, guilds=("222",))
    m.on_vr(job, {}, time.monotonic())
    assert m.no_material == [2400]                                # 只有没取到素材的 222；111 在 deliver_vr 里写过


def test_remake_after_fast_path_does_not_add_a_line(monkeypatch, cap):
    bot = _bot()
    monkeypatch.setattr(bot, "fetch_titles", lambda r: None)
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    rep.score8 = dict(rep.score8 or {}, remake=True)
    monkeypatch.setattr(adapter, "build_report", lambda *a: rep)
    bot.machine.mark_voiced("na1", GAME, str(TM.G), time.monotonic())
    asyncio.run(bot.deliver(_ready()))
    assert outcomes(cap) == []


def test_own_claim_from_a_failed_fast_path_does_not_block_the_match_path(monkeypatch, cap):
    """第 2 轮 reviewer 小意见：快速通道认领了、没念成 → 对局详情那条再来时中转说「已有人认领」（其实是自己）→ 以前 not_first、谁都没念。
    现在：这台云端自己认领过的算自己的，照念；别人认领的照旧让路。"""
    from seamstress import discord_bot as D
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    relay_claims = []

    def relay(relay_url, token, ch_id, mid, **kw):              # 中转：第一个认领的赢，之后都是 False
        relay_claims.append(ch_id)
        return len(relay_claims) == 1
    monkeypatch.setattr(D, "voice_claim", relay)
    got = []

    async def play_in(lib, guild, ch, bot_id, pcm, seconds, deadline, claim=None, ctl=None):
        ok = claim(str(ch.id), str(guild.id))
        got.append(ok)
        if len(got) == 1:
            return "connect_failed"                            # 第一次（快速通道）认领后没进得了频道：还没出声
        return "ok" if ok else "not_first"
    monkeypatch.setattr(V, "play_in", play_in)
    CP._deliver(bot)
    CP._deliver(bot)
    assert got == [True, True] and relay_claims == [str(TM.VC)]  # 第二次不再问中转：是自己的
    assert outcomes(cap) == ["connect_failed", "ok"]
    bot._my_claims.clear()                                     # 换一台云端（没认领过）：中转说别人认领了 → 让路
    CP._deliver(bot)
    assert got[-1] is False and outcomes(cap)[-1] == "not_first"


@pytest.mark.parametrize("first", ["timeout", "play_failed", "error"])
def test_own_claim_is_not_reused_after_audio_may_have_started(monkeypatch, cap, first):
    """第 3 轮 reviewer：念到一半超时 / 播放失败 / 出错 → 可能已经出声了，下一条路不能再念一遍（照旧 not_first）。"""
    from seamstress import discord_bot as D
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    n = []
    monkeypatch.setattr(D, "voice_claim", lambda *a, **kw: n.append(1) or len(n) == 1)
    got = []

    async def play_in(lib, guild, ch, bot_id, pcm, seconds, deadline, claim=None, ctl=None):
        ok = claim(str(ch.id), str(guild.id))
        got.append(ok)
        if len(got) == 1:
            if first == "error":
                raise RuntimeError("boom")
            return first
        return "ok" if ok else "not_first"
    monkeypatch.setattr(V, "play_in", play_in)
    try:
        CP._deliver(bot)
    except RuntimeError:
        pass
    CP._deliver(bot)
    assert got == [True, False] and outcomes(cap)[-1] == "not_first"


def test_no_listener_not_written_when_a_teammate_copy_had_listeners_but_was_not_delivered():
    """第 3 轮 reviewer：队友那份结束时有人在听（之后没交出：没素材 / 放弃了，它自己写频道结果）→ 不再多写一行 no_listener。"""
    m = PR.Machine()
    t0 = time.monotonic()
    a = PR.Game(key=("na1", object()), platform="na1", game_id=GAME, queue_id=420, mode="rich")
    m.games[a.key] = a
    m._heard[("na1", GAME)] = t0                                  # 队友那份 _end 时有频道
    m._end(a, t0)
    m._flush_unheard(t0 + PR.NL_WAIT_S + 1)
    assert m.no_listener == []


def test_voiced_guild_skips_match_path_before_any_work(monkeypatch, cap):
    """PM 变异复核：快速播报已经念过的服务器 → 对局详情那条路在 say 里就停下：
    不做台词 / TTS，人走光了也不再多写一行（以前 speak 里的 stale / empty 会在检查「念过没」之前先写）。
    这一局这个频道的日志里正好一行。"""
    bot, posted, log, claims = CP._bot(monkeypatch, M.GUILD_POSTED)
    CP._deliver(bot)                                              # 第一条路念了：一行 ok
    assert outcomes(cap) == ["ok"]
    bot.machine.mark_voiced("na1", 5300000001, str(TM.G), time.monotonic())
    clips = []
    monkeypatch.setattr(V, "cloud_clip", lambda *a: clips.append(1) or ({"text": "", "skip": "x"}, None, lambda c: None))
    bot.client.get_guild(TM.G).get_channel(TM.VC).members = []    # 大家都离开了语音
    n = len(log)
    CP._deliver(bot)
    assert outcomes(cap) == ["ok"] and clips == [] and len(log) == n
