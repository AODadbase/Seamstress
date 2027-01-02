"""PM 2026-12-20 对「只用听得懂的声音」（A）和「没开下一局就照常念」（B）的验收条件。

A：本来要用 espeak-ng 念的台词改交 Azure：Azure 正常 → 念；没配 → 不念；这次失败 → 不念；今天字数到上限 → 写日志、不念；
   VOICE_CLEAR_ONLY=0 → 回到以前（espeak-ng 照念）。任何一种失败都不拖文字战报。
B：45 分钟兜底从「这一局对这位玩家结束」算；「已开下一局」= 进了游戏内（选英雄不算）；人都走了不念；斗魂只看战报那一队；
   数据 40 分钟才到、没开下一局 → 照念。另外补 reviewer 第 2 轮的复现测试（斗魂早出局后下一局要被跟踪）。"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import adapter, config as C, main as M, presence as PR  # noqa: E402
import test_cloudbot_main as TM  # noqa: E402
from seamstress import ai_voice as AI, tts, voice as V  # noqa: E402
from test_cloudbot_presence import G, A, VC1, LA, LOL, MATCH, cur, rich  # noqa: E402

AZ = {"AZURE_SPEECH_KEY": "k" * 32, "AZURE_SPEECH_REGION": "eastasia"}


def _clip(engine: str):
    return tts.Clip(pcm=b"\0" * 3840, seconds=0.05, voice=tts.Voice("x", "x", "zh-CN", engine), text="t")


def _speak_bot(monkeypatch, tmp_path, **env):
    """一个能走完 speak 的 CloudBot：cloud_clip 给出 espeak-ng 的经典版；play_in 记下念的是哪个引擎。"""
    bot = M.CloudBot(TM.cfg(VOICE="1", **env), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    ch = types.SimpleNamespace(members=[types.SimpleNamespace(id=1, bot=False)])
    bot.client.get_guild = lambda gid: types.SimpleNamespace(get_channel=lambda cid: ch)
    bot.client.user = types.SimpleNamespace(id=9)
    usage = AI.Usage(str(tmp_path / "ai_usage.json"))
    monkeypatch.setattr(bot, "usage_file", lambda: usage)
    script = {"text": "赢了，开始论功行赏。最亮眼的是下路炮台的金克丝。", "skip": "", "ai": "classic"}
    monkeypatch.setattr(V, "cloud_clip", lambda g, rep, u=None, engine=None: (dict(script), _clip("espeak"), lambda code: None))
    played = []

    async def play_in(lib, guild, ch, uid, pcm, seconds, deadline, claim=None):
        played.append(pcm)
        return "ok"
    monkeypatch.setattr(V, "play_in", play_in)
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    return bot, rep, played, usage, script


# ---------------------------------------------------------------- A：只用听得懂的声音
def test_azure_ok_speaks_the_classic_script_and_counts_chars(monkeypatch, tmp_path):
    bot, rep, played, usage, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    az = _clip("azure")
    seen = []

    def ai_clip(text, lang, s, volume=1.0, deadline=None, on_chars=None, max_s=None):
        seen.append((text, deadline is not None))
        on_chars(len(text))
        return az
    monkeypatch.setattr(AI, "ai_clip", ai_clip)
    assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "ok"
    assert played == [az.pcm] and seen == [(script["text"], True)]       # 同一段台词、有超时
    assert usage.day()["chars"] == len(script["text"])


def test_azure_not_configured_means_no_voice(monkeypatch, tmp_path, caplog):
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AssertionError("没配 Azure 不该调")))
    with caplog.at_level(logging.INFO, logger="cloudbot"):
        assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "no_voice"
    assert played == [] and "没配 Azure" in caplog.text


def test_deepseek_only_skips_before_writing(monkeypatch, tmp_path):
    """PM 5：只配 DeepSeek 没配 Azure → 写词前就不念（不白花 DeepSeek、不占每日局数）。"""
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path, DEEPSEEK_API_KEY="sk-" + "x" * 30)
    assert bot.cfg.silent
    monkeypatch.setattr(V, "cloud_clip", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不该写词")))
    assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "no_voice" and played == []


def test_silent_flag():
    assert TM.cfg().silent and not TM.cfg(**AZ).silent and not TM.cfg(VOICE_CLEAR_ONLY="0").silent


def test_voice_ai_off_counts_and_caps_azure_chars_with_the_real_usage_file(monkeypatch, tmp_path):
    """PM 1：VOICE_AI=0 + Azure 时 AZURE_DAILY_CHARS 也要生效、也要记数（不替换 ai_usage / usage_file）。"""
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    bot = M.CloudBot(TM.cfg(VOICE="1", VOICE_AI="0", AZURE_DAILY_CHARS="700", **AZ), lib=TM.fake_lib(), riot=TM.FakeRiot(),
                     links=TM.FakeLinks({}))
    calls = []

    def ai_clip(text, lang, s, volume=1.0, deadline=None, on_chars=None, max_s=None):
        calls.append(len(text))
        on_chars(AI.billable_chars(text))                  # 和真的 ai_clip 同一口径：汉字 × 2
        return _clip("azure")
    monkeypatch.setattr(AI, "ai_clip", ai_clip)
    g = bot.cfg.report_settings(str(TM.VC))
    # 300 个汉字 = 600 计费字符：第一次 600 ≤ 700 念；第二次 600 + 600 > 700 不念（按 len 算是 300 + 300 ≤ 700，会多念一次）
    got = [bot.azure_clip(g, {"text": "字" * 300}) is not None for _ in range(3)]
    assert got == [True, False, False] and calls == [300]
    assert bot.usage_file().day()["chars"] == 600


def test_azure_daily_chars_cap_counts_chinese_as_two(monkeypatch, tmp_path):
    """上限按计费字符查：300 个汉字 = 600，上限 500 → 一次都不念（按 len 算是 300 ≤ 500，会念出去、超 Azure 额度）。"""
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    bot = M.CloudBot(TM.cfg(VOICE="1", VOICE_AI="0", AZURE_DAILY_CHARS="500", **AZ), lib=TM.fake_lib(), riot=TM.FakeRiot(),
                     links=TM.FakeLinks({}))
    calls = []
    monkeypatch.setattr(AI, "ai_clip", lambda text, *a, **k: calls.append(text) or _clip("azure"))
    g = bot.cfg.report_settings(str(TM.VC))
    before = bot.usage_file().day()["chars"]                  # 不假设是 0：有的平台用量文件不跟 STATE_DIRECTORY 走
    assert bot.azure_clip(g, {"text": "字" * 300}) is None
    assert calls == [] and bot.usage_file().day()["chars"] == before


def test_azure_daily_chars_cap_boundary(monkeypatch, tmp_path):
    """刚好等于上限还念，多 1 个计费字符就不念。"""
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    calls = []
    monkeypatch.setattr(AI, "ai_clip", lambda text, *a, **k: calls.append(text) or _clip("azure"))
    for extra, ok in ((0, True), (1, False)):
        bot = M.CloudBot(TM.cfg(VOICE="1", VOICE_AI="0", AZURE_DAILY_CHARS="1", **AZ), lib=TM.fake_lib(),
                         riot=TM.FakeRiot(), links=TM.FakeLinks({}))
        used = bot.usage_file().day()["chars"]
        bot.cfg.azure_daily_chars = used + 600 - extra            # 300 个汉字 = 600：上限 = 已用 + 600（刚好）/ + 599（差 1）
        g = bot.cfg.report_settings(str(TM.VC))
        assert (bot.azure_clip(g, {"text": "字" * 300}) is not None) is ok, extra
    assert len(calls) == 1


def test_azure_failure_this_time_means_no_voice(monkeypatch, tmp_path, caplog):
    bot, rep, played, usage, _s = _speak_bot(monkeypatch, tmp_path, **AZ)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    with caplog.at_level(logging.INFO, logger="cloudbot"):
        assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "no_voice"
    assert played == [] and "Azure 念经典版台词失败" in caplog.text


def test_azure_daily_chars_cap_logs_and_skips(monkeypatch, tmp_path, caplog):
    bot, rep, played, usage, script = _speak_bot(monkeypatch, tmp_path, AZURE_DAILY_CHARS="100", **AZ)
    usage.add("", chars=90)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AssertionError("到上限不该调")))
    with caplog.at_level(logging.INFO, logger="cloudbot"):
        assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "no_voice"
    assert played == [] and "AZURE_DAILY_CHARS=100" in caplog.text


def test_voice_clear_only_off_keeps_espeak(monkeypatch, tmp_path):
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path, VOICE_CLEAR_ONLY="0")
    assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "ok" and len(played) == 1


def test_clear_only_env_parsing():
    assert TM.cfg().voice_clear_only is True and TM.cfg().azure_daily_chars == 15000
    assert TM.cfg(VOICE_CLEAR_ONLY="0").voice_clear_only is False
    assert TM.cfg(AZURE_DAILY_CHARS="0").azure_daily_chars == 0
    assert TM.cfg(AZURE_DAILY_CHARS="abc").azure_daily_chars == 15000


def _ready(ended_ago: float, left_ago: float | None = None, queue=420, chans=None):
    g = PR.Game(key=("na1", 5300000001), platform="na1", game_id=5300000001, queue_id=queue, mode="rich")
    g.ended = time.monotonic() - ended_ago
    if left_ago is not None:
        g.left_at = time.monotonic() - left_ago
        g.left_by[(str(TM.G), str(TM.A))] = g.left_at
    return PR.Ready(g, TM.FIX["match"], TM.FIX["timeline"], chans or {(str(TM.G), str(TM.VC)): [str(TM.A)]}, [TM.PA])


def _deliver_bot(monkeypatch, speak_code="no_voice", tag=False, **env):
    order = []
    env.setdefault("VOICE", "1")
    bot = M.CloudBot(TM.cfg(**env), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}),
                     poster=lambda rep, ch, gid="": order.append(("post", str(gid)) if tag else "post") or M.POSTED)

    async def speak(rep, gid, *a, **k):
        if speak_code == "raise":
            raise RuntimeError("boom")
        order.append(("speak", str(gid)) if tag else "speak:" + speak_code)
        return speak_code
    monkeypatch.setattr(bot, "speak", speak)
    monkeypatch.setattr(M, "match_end_ms", lambda match: int(time.time() * 1000))
    return bot, order


def _nosleep(monkeypatch):
    waits = []

    async def sleep(s):
        waits.append(s)
    monkeypatch.setattr(M.asyncio, "sleep", sleep)
    return waits


def test_failed_voice_does_not_hold_the_text_report(monkeypatch):
    """平时（结束 60 秒以后才拿到数据）：先发文字再念，语音失败与文字无关。"""
    bot, order = _deliver_bot(monkeypatch)
    asyncio.run(bot.deliver(_ready(ended_ago=120)))
    assert order == ["post", "speak:no_voice"]


def test_early_data_speaks_first_and_posts_text_at_60s(monkeypatch):
    """S4：结束不到 60 秒就拿到数据 → 先念（语音失败也一样），文字等到结束后 60 秒发（给开着软件的客户端先发）。"""
    bot, order = _deliver_bot(monkeypatch)
    waits = []

    async def sleep(s):
        waits.append(s)
    monkeypatch.setattr(M.asyncio, "sleep", sleep)
    asyncio.run(bot.deliver(_ready(ended_ago=25)))
    assert order == ["speak:no_voice", "post"]
    assert len(waits) == 1 and 30 < waits[0] <= M.S4_TEXT_WAIT_S - 25 + 1


# ---------------------------------------------------------------- B：没开下一局就照常念
def _ch(*uids):
    return types.SimpleNamespace(members=[types.SimpleNamespace(id=u, bot=False) for u in uids])


def _bot():
    return M.CloudBot(TM.cfg(VOICE="1"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))


def test_data_at_40_minutes_without_a_next_game_still_speaks():
    bot = _bot()
    bot.machine.voice(G, A, VC1, LA, 0)
    end_ms = int((time.time() - 40 * 60) * 1000)
    assert bot.stale(_ch(A), G, [A], end_ms) == ""
    assert bot.stale(_ch(A), G, [A], int((time.time() - 46 * 60) * 1000)) == "stale"   # 兜底：45 分钟


def test_fresh_window_counts_from_when_the_player_left_arena():
    """斗魂早出局：从他离开游戏的时刻算，不从整场结束（match-v5 的 gameEndTimestamp）算。"""
    whole = int(time.time() * 1000)
    g = types.SimpleNamespace(left_at=time.monotonic() - 20 * 60)
    mine = M.player_end_ms(g, whole)
    assert abs((whole - mine) / 1000 - 20 * 60) < 2
    assert M.player_end_ms(types.SimpleNamespace(left_at=None), whole) == whole
    assert abs(M.player_end_ms(g, 0) - mine) <= 50        # 单调时钟换成墙钟每次现算，两次调用之间差 1 毫秒是常事（Windows CI 上见过）


def test_arena_deliver_uses_the_players_own_end(monkeypatch):
    bot, order = _deliver_bot(monkeypatch, "ok")
    seen = []

    async def speak(rep, gid, cid, users=None, end_ms=None, **k):
        seen.append(end_ms)
        return "ok"
    monkeypatch.setattr(bot, "speak", speak)
    asyncio.run(bot.deliver(_ready(ended_ago=120, left_ago=50 * 60, queue=1700)))
    assert time.time() - seen[0] / 1000 > 45 * 60                        # 50 分钟前离开 → 超过兜底（speak 里判 stale）
    asyncio.run(bot.deliver(_ready(ended_ago=120, queue=1700)))          # 没早出局：按整场结束算
    assert time.time() - seen[1] / 1000 < 5 * 60


def test_other_squads_early_exit_does_not_move_this_squads_end(monkeypatch):
    """审查：同一服务器两个小队，A 队 40 分钟前早出局；战报是 B 队的（打到最后）→ B 按整场结束算：先念再等 60 秒发文字，不算过期。"""
    bot, order = _deliver_bot(monkeypatch, "ok")
    waits = _nosleep(monkeypatch)
    r = _ready(ended_ago=25, left_ago=40 * 60, queue=1700, chans={(str(TM.G), str(TM.VC)): [str(TM.B)]})
    asyncio.run(bot.deliver(r))
    assert order == ["speak:ok", "post"] and waits and waits[0] > 30


def test_s4_text_wait_holds_even_without_voice(monkeypatch):
    """审查 1：VOICE=0（或重开局）也不能早于结束后 60 秒发文字（给开着软件的客户端先发）。"""
    bot, order = _deliver_bot(monkeypatch, VOICE="0")
    waits = _nosleep(monkeypatch)
    asyncio.run(bot.deliver(_ready(ended_ago=25)))
    assert order == ["post"] and waits and waits[0] > 30


def test_s4_speaks_in_every_guild_before_waiting(monkeypatch):
    """审查 2：几个服务器同时提前拿到数据 → 全部先念，只等一次到 60 秒，再发文字（第二个服务器的语音不等第一个的 60 秒）。"""
    bot, order = _deliver_bot(monkeypatch, "ok", tag=True)
    waits = _nosleep(monkeypatch)
    G2 = "222222222222222222"
    chans = {(str(TM.G), str(TM.VC)): [str(TM.A)], (G2, "1"): ["2"]}
    asyncio.run(bot.deliver(_ready(ended_ago=25, chans=chans)))
    assert order == [("speak", str(TM.G)), ("speak", G2), ("post", str(TM.G)), ("post", G2)]
    assert waits and waits[0] > 30                                       # 假的 sleep 不走钟：真实运行时第二次等待 ≈ 0


def test_voice_error_never_loses_the_text(monkeypatch):
    """审查 3 / 5：speak 抛错 → 文字照发（提前那一路和平时那一路都一样，几个服务器各自发）。"""
    G2 = "222222222222222222"
    chans = {(str(TM.G), str(TM.VC)): [str(TM.A)], (G2, "1"): ["2"]}
    for ago in (25, 120):
        bot, order = _deliver_bot(monkeypatch, "raise", tag=True)
        _nosleep(monkeypatch)
        asyncio.run(bot.deliver(_ready(ended_ago=ago, chans=chans)))
        assert order == [("post", str(TM.G)), ("post", G2)], ago


def test_voice_ai_off_still_uses_azure_for_the_classic_script(monkeypatch, tmp_path):
    """审查：VOICE_AI=0 只关 AI 写词；配了 Azure 照样用 Azure 念题库台词（不会因为「只用听得懂的声音」变成完全不念）。"""
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path, VOICE_AI="0", **AZ)
    az = _clip("azure")
    monkeypatch.setattr(AI, "ai_clip", lambda text, lang, s, volume=1.0, deadline=None, on_chars=None, max_s=None: az)
    assert asyncio.run(bot.speak(rep, TM.G, TM.VC)) == "ok" and played == [az.pcm]


def test_default_volume_is_louder():
    """George 2026-12-20：机器人声音有点小 → 默认音量 0.8 → 1.0（约 +2 dB），VOICE_VOLUME 仍可调。"""
    assert TM.cfg().voice_volume == 1.0
    assert TM.cfg(VOICE_VOLUME="0.6").voice_volume == 0.6


def test_everyone_left_the_voice_channel_does_not_speak():
    bot = _bot()
    bot.machine.voice(G, A, VC1, LA, 0)
    assert bot.stale(_ch(999), G, [A], None) == "left"


def test_champ_select_is_not_a_next_game():
    """「已开下一局」= 进了游戏内。选英雄（富状态 pregame）还要念。"""
    bot = _bot()
    m = bot.machine
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Champion Select"), LA, 10)
    assert m.members[(G, A)].game is None
    assert bot.stale(_ch(A), G, [A], None) == ""
    m.presence(G, A, rich("In Game"), LA, 20)
    assert bot.stale(_ch(A), G, [A], None) == "next_game"


def test_poll_mode_next_game_on_rich_presence_blocks_the_old_voice():
    """轮询跟踪的一局（spectator 判结束）结束后，富状态说已经在下一局的游戏里 → 上一局不念，而且不多问 spectator。"""
    bot = _bot()
    m = bot.machine
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)                                         # 只有「英雄联盟」，没有富状态文字 → 轮询
    [j] = m.due(0)
    m.on_spectator(j, cur(), 1)
    [j] = m.due(1 + PR.FAST_S)
    m.on_spectator(j, None, 1 + PR.FAST_S)                               # 结束
    assert m.members[(G, A)].game is None
    assert bot.stale(_ch(A), G, [A], None) == ""                         # 还没开下一局：数据到了照念
    calls = len(bot.riot.calls)
    m.presence(G, A, rich("In Game"), LA, 1 + PR.FAST_S + 30)            # 30 秒后进了下一局
    assert bot.stale(_ch(A), G, [A], None) == "next_game"
    assert len(bot.riot.calls) == calls


def test_arena_one_squad_in_next_game_other_not():
    bot = _bot()
    B = "300000000000000002"
    LB = {"riot_id": "Beta#NA1", "puuid": "puuid-b", "region": "na1"}
    bot.machine.voice(G, A, VC1, LA, 0)
    bot.machine.voice(G, B, VC1, LB, 0)
    bot.machine.members[(G, A)].game = ("na1", 1)                        # A 那队开了下一局
    assert bot.stale(_ch(A, B), G, [B], None) == ""                      # 战报是 B 那队的：照念
    assert bot.stale(_ch(A, B), G, [A], None) == "next_game"             # 战报是 A 那队的：不念


# ---------------------------------------------------------------- reviewer 第 2 轮：斗魂早出局后的下一局要被跟踪
def _arena(game_id=5300000001):
    c = cur(game_id, "puuid-a")
    c["gameQueueConfigId"] = 1700
    return c


def test_arena_early_leaver_next_game_is_tracked_after_lobby_ends():
    """早出局 → 离开游戏（轮询）→ 进下一局（富状态又是「游戏中」）→ 旧局的轮询这时才问到 None（整场结束）：
    旧局结束，新局要马上按富状态开始跟踪（以前 rich_done 把它当成旧局的残影，下一局完全没人跟）。"""
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 600)                          # 早出局、离开
    old = next(iter(m.games.values()))
    [j] = m.due(600)
    m.on_spectator(j, _arena(), 600)                                     # 整场还在打
    m.presence(G, A, rich("In Game"), LA, 640)                           # 已经进了下一局
    [j] = m.due(600 + PR.FAST_S)
    assert j.kind == "poll"
    m.on_spectator(j, None, 600 + PR.FAST_S)                             # 404（新局 spectator 还没出 / 旧局结束）
    assert old.ended == 600 + PR.FAST_S
    mem = m.members[(G, A)]
    assert mem.game is not None and mem.game != old.key and not mem.rich_done
    assert m.games[mem.game].ended is None


def test_poll_on_rich_leave_for_a_poll_game():
    """轮询跟踪的一局：富状态离开「游戏中」→ 立刻问 spectator，不等 60 秒。"""
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 300)                          # 斗魂 → 改成轮询
    [j] = m.due(300)
    m.on_spectator(j, _arena(), 300)
    m.presence(G, A, rich("In Game"), LA, 310)
    m.presence(G, A, rich("In Lobby"), LA, 320)
    assert [x.kind for x in m.due(320)] == ["poll"]


def test_report_channel_base_uses_left_at_for_early_eliminated_squad():
    """斗魂早出局的人离开游戏后又离开了语音：「结束前 10 分钟内在哪个频道」从他离开游戏那一刻往前算，文字照发到那个频道。"""
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 600)                          # 早出局
    m.voice(G, A, "", LA, 660)                                           # 一分钟后离开语音
    now = 600.0
    [j] = m.due(now)
    while now < 600 + 20 * 60:                                           # 整场又打了 20 分钟
        m.on_spectator(j, _arena(), now)
        now += PR.FAST_S
        [j] = m.due(now)
    m.on_spectator(j, None, now)
    g = next(iter(m.games.values()))
    [j] = [x for x in m.due(now + PR.MATCH_DELAYS[0]) if x.kind == "match"]
    ready = m.on_match(j, MATCH, None, now + PR.MATCH_DELAYS[0])
    assert ready is not None and (G, VC1) in ready.channels and g.left_at == 600


def test_bad_volume_falls_back_to_the_new_default():
    assert TM.cfg(VOICE_VOLUME="loud").voice_volume == 1.0


def test_arena_leave_polls_at_0_20_40_then_60():
    """PM 3：斗魂有人离开游戏 → spectator 按 0、20、40 秒问（spectator 常滞后二三十秒），之后回到 60 秒。"""
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 600)
    g = next(iter(m.games.values()))
    times = []
    t = 600.0
    for _ in range(4):
        [j] = [x for x in m.due(t) if x.kind == "poll"]
        times.append(t)
        m.on_spectator(j, _arena(), t)
        t = g.next_poll
    assert times == [600, 620, 640, 640 + PR.FAST_S]
    [j] = m.due(t)
    m.on_spectator(j, None, t)
    assert g.ended == t


def test_arena_last_squad_end_seen_within_20s():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 600)                          # 最后一队打完离开，spectator 还滞后
    g = next(iter(m.games.values()))
    [j] = m.due(600)
    m.on_spectator(j, _arena(), 600)
    [j] = m.due(620)
    m.on_spectator(j, None, 620)
    assert g.ended == 620                                                # 以前要到 660


def test_early_speak_still_respects_another_bots_voice_claim(monkeypatch):
    """PM 7：S4 提前念不看发文字的结果。同频道别的机器人（自建机器人走同一个中转）已经认领了这一局的语音 →
    中转按 服务器 + 语音频道 + 对局 记认领，不分哪个机器人 → 云端拿到 speak: false，不出声。"""
    import test_r212_voice as RV
    import seamstress.discord_bot as D
    lib = RV.make_lib()
    ch = RV.FakeChannel(lib, TM.VC)
    guild = RV.FakeGuild({TM.A: ch})
    guild.id = TM.G
    ch.members = [types.SimpleNamespace(id=TM.A, bot=False)]
    guild.get_channel = lambda cid: ch
    posted = []
    bot = M.CloudBot(TM.cfg(VOICE="1", VOICE_CLEAR_ONLY="0"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}),
                     poster=lambda rep, c, gid="": posted.append(c) or "")
    bot.lib = lib
    bot.client.get_guild = lambda gid: guild
    clip = tts.Clip(pcm=b"\0" * 3840, seconds=0.05, voice=tts.Voice("x", "x", "en-US", "fake"), text="hi")
    monkeypatch.setattr(V, "cloud_clip", lambda g, r, u=None, engine=None: ({"text": "hi", "skip": ""}, clip, lambda c: None))
    claims = []
    monkeypatch.setattr(D, "voice_claim", lambda relay, token, ch_id, mid, **kw: claims.append((ch_id, mid)) or False)
    monkeypatch.setattr(M, "match_end_ms", lambda match: int(time.time() * 1000))
    _nosleep(monkeypatch)
    asyncio.run(bot.deliver(_ready(ended_ago=25)))
    assert claims == [(str(TM.VC), "5300000001")]
    assert [e[0] for e in lib.log if e[0] == "play"] == []               # 没念
    assert posted == [str(TM.VC)]                                        # 文字照常去发（中转会按频道去重）


# ---------------------------------------------------------------- George 2026-12-27：念不了就发文字
def _run(bot, rep):
    """speak 之后把后台的文字版任务也跑完（文字版不占语音锁，放在后台任务里）。"""
    async def go():
        r = await bot.speak(rep, TM.G, TM.VC)
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
        return r
    return asyncio.run(go())


def _texting(bot, monkeypatch, claim=True, heard=None):
    from seamstress import discord_bot as DB
    sent = []

    async def send(text):
        sent.append(text)
    ch = types.SimpleNamespace(members=[types.SimpleNamespace(id=1, bot=False)], send=send)
    bot.client.get_guild = lambda gid: types.SimpleNamespace(get_channel=lambda cid: ch)
    claims = []
    monkeypatch.setattr(DB, "voice_claim", lambda relay, token, ch_id, mid, **k: claims.append(mid) or claim)
    bot._claims = claims
    peeks = []
    monkeypatch.setattr(DB, "voice_peek", lambda relay, token, ch_id, mid, **k: peeks.append(mid) or heard)
    bot._peeks = peeks
    monkeypatch.setattr(bot.cfg, "voice_text_wait", 0.0)
    return sent


def test_no_azure_posts_the_script_as_text(monkeypatch, tmp_path):
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch)
    assert _run(bot, rep) == "no_voice" and played == []
    assert len(sent) == 1 and "语音没配好" in sent[0] and len(sent[0].splitlines()[1]) > 5


def test_azure_failure_posts_the_same_script_as_text(monkeypatch, tmp_path):
    bot, rep, played, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    assert _run(bot, rep) == "no_voice"
    assert sent and sent[0].endswith(script["text"])
    assert "这次没念出来" in sent[0]                                  # 配了 Azure、这次没念成：不说「没配好」


def test_text_claim_never_takes_the_voice_claim(monkeypatch, tmp_path):
    # reviewer：文字版用单独的认领键，队友桌面端随后认领语音照样能念
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch)
    _run(bot, rep)
    assert sent and bot._claims and all(m.startswith("txt-") for m in bot._claims)
    assert all(len(m) <= 40 for m in bot._claims)


def test_text_fallback_respects_claim_and_switch(monkeypatch, tmp_path):
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch, claim=False)                 # 别人已经在这个频道播过
    _run(bot, rep)
    assert sent == []
    bot2, rep2, _p2, _u2, _s2 = _speak_bot(monkeypatch, tmp_path, VOICE_TEXT="0")
    sent2 = _texting(bot2, monkeypatch)
    _run(bot2, rep2)
    assert sent2 == [] and TM.cfg().voice_text is True and TM.cfg(VOICE_TEXT="0").voice_text is False


def test_text_fallback_send_error_is_only_logged(monkeypatch, tmp_path, caplog):
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    _texting(bot, monkeypatch)
    ch = bot.client.get_guild(1).get_channel(1)

    async def boom(text):
        raise RuntimeError("https://discord.com/api/secret")
    ch.send = boom
    with caplog.at_level(logging.INFO, logger="cloudbot"):
        assert _run(bot, rep) == "no_voice"
    assert "RuntimeError" in caplog.text and "secret" not in caplog.text


def test_text_is_not_sent_when_someone_already_spoke_this_game(monkeypatch, tmp_path):
    # PM：队友桌面端已经在这个频道把这局念了 → 云端不再发「语音没配好，改发文字」；只读查询，不认领
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch, heard=True)
    assert _run(bot, rep) == "no_voice"
    assert sent == [] and bot._claims == [] and bot._peeks == [adapter.match_id(rep)]


def test_text_waits_before_checking_and_never_holds_the_voice_lock(monkeypatch, tmp_path):
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(bot.cfg, "voice_text_wait", 0.3)
    order = []

    async def go():
        r = await bot.speak(rep, TM.G, TM.VC)
        order.append(("returned", len(sent), bot.voice_lock[str(TM.G)].locked()))
        await asyncio.gather(*list(bot.text_tasks))
        return r
    assert asyncio.run(go()) == "no_voice"
    assert order == [("returned", 0, False)] and len(sent) == 1        # speak 先返回、锁已放开，文字等一会儿才发
    assert TM.cfg().voice_text_wait == 20.0 and TM.cfg(VOICE_TEXT_WAIT="5").voice_text_wait == 5.0


def test_text_post_holds_only_the_script(monkeypatch, tmp_path):
    # PM：发进频道文字区的只有标题行 + 播报稿；密钥、原因码只进日志
    bot, rep, _p, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("bad_key", "tts_http_401")))
    _run(bot, rep)
    assert len(sent) == 1
    head, body = sent[0].split("\n", 1)
    assert head.startswith("-# 🔇 ") and body == script["text"][:1900]
    for secret in (bot.cfg.azure_key, bot.cfg.discord_token, "http_401", "bad_key", "tts_"):
        assert secret and secret not in sent[0]


def test_text_is_dropped_if_the_bot_closes_while_waiting(monkeypatch, tmp_path):
    # PM：关停之后不往频道发
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(bot.cfg, "voice_text_wait", 0.2)
    bot.client.is_closed = lambda: True
    assert _run(bot, rep) == "no_voice" and sent == [] and bot._peeks == []


def test_pending_text_task_is_cancelled_with_the_loop(monkeypatch, tmp_path):
    # client.run → asyncio.run：关停时把还在等的文字任务取消掉，不会关停后再发
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(bot.cfg, "voice_text_wait", 5.0)
    seen = []

    async def go():
        r = await bot.speak(rep, TM.G, TM.VC)
        seen.extend(bot.text_tasks)
        return r                                                     # 不等后台任务，直接结束（模拟关停）
    assert asyncio.run(go()) == "no_voice"
    assert seen and all(t.cancelled() for t in seen) and sent == []


def test_no_text_without_a_match_id(monkeypatch, tmp_path):
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path)
    sent = _texting(bot, monkeypatch)
    rep.game_id = 0
    _run(bot, rep)
    assert sent == [] and bot._claims == []


# ---------------------------------------------------------------- PM 12-30：快速播报那一路失败不抢先发文字
def _two_paths(bot, rep, fast_ok, detail_ok, monkeypatch):
    """先走快速播报（emit=False），再走对局详情（emit=True）；Azure 每一路成不成由参数定。认领按键只给第一次。"""
    from seamstress import discord_bot as DB
    sent = _texting(bot, monkeypatch)
    seen = set()
    monkeypatch.setattr(DB, "voice_claim", lambda relay, token, ch_id, mid, **k: not (mid in seen or seen.add(mid)))
    calls = iter([fast_ok, detail_ok])

    def ai_clip(*a, **k):
        if next(calls):
            return _clip("azure")
        raise AI.AIError("timeout", "tts")
    monkeypatch.setattr(AI, "ai_clip", ai_clip)

    async def go():
        a = await bot.speak(rep, TM.G, TM.VC, path="vr", emit=False)
        b = await bot.speak(rep, TM.G, TM.VC, path="match", emit=True)
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
        return a, b
    return asyncio.run(go()), sent


def test_fast_path_failure_then_detail_success_posts_no_text(monkeypatch, tmp_path):
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path, **AZ)
    (a, b), sent = _two_paths(bot, rep, False, True, monkeypatch)
    assert a == "no_voice" and b == "ok" and len(played) == 1
    assert sent == []                                                  # 没有「这次没念出来」


def test_both_paths_fail_posts_text_once(monkeypatch, tmp_path):
    bot, rep, played, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    (a, b), sent = _two_paths(bot, rep, False, False, monkeypatch)
    assert a == b == "no_voice" and played == []
    assert len(sent) == 1 and "这次没念出来" in sent[0] and sent[0].endswith(script["text"])


def test_fast_path_without_azure_still_posts_text_once(monkeypatch, tmp_path):
    # 没配 Azure：两路结果一样，快速那一路就发，详情那一路靠认领去重
    bot, rep, played, _u, _s = _speak_bot(monkeypatch, tmp_path)
    (a, b), sent = _two_paths(bot, rep, False, False, monkeypatch)
    assert a == b == "no_voice" and played == [] and len(sent) == 1 and "语音没配好" in sent[0]


def _give_up(bot, game_id):
    """对局详情一直没来：状态机把这一局放进 gave_up，调度那一轮写日志（在事件循环里）。"""
    bot.machine.gave_up.append(types.SimpleNamespace(game_id=game_id, platform="NA1", channels={}, queue_id=420, reason="no_data"))

    async def go():
        bot._log_gave_up()
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
    asyncio.run(go())


def test_fast_path_failure_then_details_never_come_posts_the_text(monkeypatch, tmp_path, caplog):
    # PM 12-30：快速那一路没念成、文字留给了详情，详情却放弃了 → 补发那条文字，不静默失败
    bot, rep, played, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    caplog.set_level("INFO")
    assert asyncio.run(bot.speak(rep, TM.G, TM.VC, path="vr", emit=False)) == "no_voice"
    assert sent == [] and "文字留给对局详情" in caplog.text
    _give_up(bot, rep.game_id)
    assert len(sent) == 1 and "这次没念出来" in sent[0] and sent[0].endswith(script["text"])
    assert bot.held_text == {}
    _give_up(bot, rep.game_id)                                          # 再放弃一次也不重复发
    assert len(sent) == 1


def test_held_text_is_taken_by_readable_details(monkeypatch, tmp_path):
    # 详情读出来了就由详情那一路定：之后即使这一局结束，也不补发
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    asyncio.run(bot.speak(rep, TM.G, TM.VC, path="vr", emit=False))
    real = adapter.build_report
    monkeypatch.setattr(adapter, "build_report", lambda *a, **k: types.SimpleNamespace(**{**rep.__dict__, "mode": "PRACTICETOOL"}))
    monkeypatch.setattr(bot, "_outcome_all", lambda *a, **k: None)
    ready = types.SimpleNamespace(vr=None, game=types.SimpleNamespace(game_id=rep.game_id), match={}, timeline={}, puuids=[], channels={})
    asyncio.run(bot.deliver(ready))
    assert bot.held_text == {} and bot.details_pending == set() and real
    _give_up(bot, rep.game_id)
    assert sent == []


def test_held_text_is_posted_when_the_game_ends_without_details(monkeypatch, tmp_path):
    # reviewer 12-30：Riot 403 → 只靠素材，素材取完这一局直接结束（不进 gave_up、也不 deliver）→ 也要补发
    bot, rep, _p, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    live = types.SimpleNamespace(game_id=int(rep.game_id))
    bot.machine.games[("na1", int(rep.game_id))] = live
    asyncio.run(bot.speak(rep, TM.G, TM.VC, path="vr", emit=False))

    async def tick_log():
        bot._log_gave_up()
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
    asyncio.run(tick_log())
    assert sent == [] and bot.held_text                                # 这一局还在等详情：不发
    bot.machine.games.pop(("na1", int(rep.game_id)))                   # 403 → 素材取完 → 直接结束
    asyncio.run(tick_log())
    assert len(sent) == 1 and sent[0].endswith(script["text"]) and bot.held_text == {}


def test_held_text_waits_while_details_are_running_and_survives_unreadable_details(monkeypatch, tmp_path):
    # 复审 12-30：详情交出了（这一局已经不在状态机里）、那一路还在跑 → 先别补发；详情读不出来 → 不丢，补发
    bot, rep, _p, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    asyncio.run(bot.speak(rep, TM.G, TM.VC, path="vr", emit=False))
    monkeypatch.setattr(bot, "_outcome_all", lambda *a, **k: None)
    ready = types.SimpleNamespace(vr=None, game=types.SimpleNamespace(game_id=rep.game_id), match={}, timeline={}, puuids=[], channels={})

    async def tick_log():
        bot._log_gave_up()
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
    bot.details_pending.add(str(rep.game_id))                          # tick 交出 Ready 时记下
    asyncio.run(tick_log())
    assert sent == [] and bot.held_text
    monkeypatch.setattr(adapter, "build_report", lambda *a, **k: (_ for _ in ()).throw(ValueError("x")))
    asyncio.run(bot.deliver(ready))                                    # 详情读不出来
    assert bot.details_pending == set() and bot.held_text
    asyncio.run(tick_log())
    assert len(sent) == 1 and sent[0].endswith(script["text"]) and bot.held_text == {}


def test_vr_only_delivery_for_another_server_does_not_drop_held_text(monkeypatch, tmp_path):
    # 复审 12-30：快速播报在服务器 A 没念成 → Riot 403 转只靠素材 → 服务器 B 的素材交出（也写 delivered）→ 这一局结束。
    # A 的文字不能因为 delivered 里有这一局就丢掉
    bot, rep, _p, _u, script = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    asyncio.run(bot.speak(rep, TM.G, TM.VC, path="vr", emit=False))
    bot.machine.delivered[("na1", int(rep.game_id))] = (0.0, {("B", 1)})

    async def tick_log():
        bot._log_gave_up()
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
    asyncio.run(tick_log())
    assert len(sent) == 1 and sent[0].endswith(script["text"]) and bot.held_text == {}


def test_tick_marks_details_running_before_its_own_flush(monkeypatch, tmp_path):
    # 交出详情 Ready 的那一轮 tick 里，deliver 任务还没开始跑、这一局已经不在状态机里 → 核对时也不能先补发
    bot, rep, _p, _u, _s = _speak_bot(monkeypatch, tmp_path, **AZ)
    sent = _texting(bot, monkeypatch)
    monkeypatch.setattr(AI, "ai_clip", lambda *a, **k: (_ for _ in ()).throw(AI.AIError("timeout", "tts")))
    asyncio.run(bot.speak(rep, TM.G, TM.VC, path="vr", emit=False))
    ready = types.SimpleNamespace(vr=None, game=types.SimpleNamespace(game_id=rep.game_id))
    monkeypatch.setattr(bot.machine, "due", lambda now: [types.SimpleNamespace(kind="match")])
    monkeypatch.setattr(bot, "run_job", lambda job: (None, None))
    key = ("na1", int(rep.game_id))
    bot.machine.games[key] = types.SimpleNamespace(game_id=int(rep.game_id))    # 这一局还在等详情
    monkeypatch.setattr(bot.machine, "on_match", lambda job, a, b, t: bot.machine.games.pop(key) and ready)  # 交出 Ready、移出状态机

    async def slow_deliver(r):
        await asyncio.sleep(0)
    monkeypatch.setattr(bot, "deliver", slow_deliver)

    async def go():
        await bot.tick(now=1.0)
        await asyncio.gather(*list(getattr(bot, "text_tasks", ())))
    asyncio.run(go())
    assert sent == [] and bot.held_text and str(rep.game_id) in bot.details_pending
