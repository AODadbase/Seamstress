"""George 2026-12-20「语音播报在打完比赛很久后才出现」：官方机器人模式下普通队列以前一律等 match-v5
（发现结束后 60 秒才第一次查，Riot 常要 1–3 分钟才出详情）。现在云端先取软件随战报交的语音素材，取到马上念；
取不到（没人开着软件 / 旧版本 / 中转连不上）就在第一次查 match-v5 的时刻回到原来的节奏，不比以前晚。"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import main as M, presence as PR  # noqa: E402
import test_cloudbot_main as TM  # noqa: E402
import test_hextech_voice_relay as H  # noqa: E402
from seamstress import voice_relay as VR  # noqa: E402


def _vr():
    return VR.parse(H._good())


def _speak_vr(m, t):
    [job] = m.due(t + PR.VR_FIRST_S)
    assert job.kind == "vr"
    return m.on_vr(job, {str(H.G): {"vr": _vr(), "t": 1}}, t + PR.VR_FIRST_S)


def _match(gid=None):
    parts = [{"puuid": p["puuid"], "teamId": p["teamId"]} for p in H.PARTS]
    return {"info": {"gameId": gid or H.GAME, "platformId": "NA1", "participants": parts}}


def test_vr_first_then_match_v5_only_skips_the_voice():
    """顺序 1：素材先到（念）→ match-v5 照原节奏到（照常交给 deliver，但标了 voiced：只发文字不再念）。"""
    m, t = H._machine_game(queue=420, fast=True)
    g = next(iter(m.games.values()))
    assert g.vr and not g.vr_only
    ready = _speak_vr(m, t)
    assert ready is not None and ready.match is None and ready.channels == {(str(H.G), str(H.VC)): [str(H.A)]}
    assert len(m.games) == 1 and m.gave_up == []                         # 只抢语音：这一局还在，match-v5 照常
    assert not m.was_voiced("na1", H.GAME, H.G)                           # 取到不算念过：真念出来 CloudBot 才记
    m.mark_voiced("na1", H.GAME, H.G, t + PR.VR_FIRST_S + 5)
    assert m.due(t + PR.MATCH_DELAYS[0] - 1) == []
    [job] = m.due(t + PR.MATCH_DELAYS[0])                                  # 和以前同一时刻查 match-v5
    assert job.kind == "match"
    r2 = m.on_match(job, _match(), None, t + PR.MATCH_DELAYS[0])
    assert r2 is not None and r2.channels == {(str(H.G), str(H.VC)): [str(H.A)]}
    assert r2.vr_seen and str(H.G) in r2.vr_seen and m.was_voiced("NA1", H.GAME, str(H.G))
    assert m.games == {}


def test_match_v5_first_then_vr_is_dropped():
    """顺序 2：match-v5 先到（照常念）→ 这一局交出去了，后到的素材不再去取（中转里 15 分钟后自己过期）。"""
    m, t = H._machine_game(queue=420, fast=True)
    g = next(iter(m.games.values()))
    g.next_vr = None                                                       # 素材一直没取到 / 还没轮到
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    r = m.on_match(job, _match(), None, t + PR.MATCH_DELAYS[0])
    assert r is not None and not m.was_voiced("na1", H.GAME, H.G) and m.games == {}
    assert m.nudge(str(H.G), str(H.GAME), t + 61) == ""                    # 之后中转再通知：没在跟踪，丢掉


def test_two_guilds_one_with_vr_one_without():
    """顺序 3：甲服务器有素材（先念），乙没有（走 match-v5 念）。"""
    m, t = H._machine_game(queue=420, fast=True)
    g = next(iter(m.games.values()))
    g2 = "999999999999999999"
    g.channels[(g2, "888888888888888888")] = ["777777777777777777"]
    [job] = m.due(t + PR.VR_FIRST_S)
    assert set(job.guilds) == {str(H.G), g2}
    ready = m.on_vr(job, {str(H.G): {"vr": _vr(), "t": 1}}, t + PR.VR_FIRST_S)
    assert set(ready.channels) == {(str(H.G), str(H.VC))}
    m.mark_voiced("na1", H.GAME, H.G, t + PR.VR_FIRST_S)
    now = t + PR.VR_FIRST_S
    for _ in range(PR.VR_TRIES - 1):                                       # 乙一直取不到
        now += PR.VR_RETRY_S
        jobs = [j for j in m.due(now) if j.kind == "vr"]
        if not jobs:
            break
        assert jobs[0].guilds == (g2,)
        m.on_vr(jobs[0], {}, now)
    assert len(m.games) == 1 and not g.vr
    [job] = m.due(max(now, t + PR.MATCH_DELAYS[1]))
    assert job.kind == "match"
    r2 = m.on_match(job, _match(), None, max(now, t + PR.MATCH_DELAYS[1]))
    assert set(r2.channels) == {(str(H.G), str(H.VC)), (g2, "888888888888888888")}
    assert m.was_voiced("na1", H.GAME, H.G) and not m.was_voiced("na1", H.GAME, g2)


def test_no_vr_is_exactly_the_old_schedule():
    m, t = H._machine_game(queue=420, fast=True)
    now = t + PR.VR_FIRST_S
    seen = []
    while now <= t + PR.MATCH_DELAYS[0]:
        for job in m.due(now):
            seen.append((round(now - t), job.kind))
            if job.kind == "vr":
                m.on_vr(job, {}, now)
            else:
                m.on_match(job, None, None, now)
        now += 1
    assert (PR.MATCH_DELAYS[0], "match") in seen                           # 第一次查 match-v5 还是结束后 60 秒
    assert m.gave_up == []


def test_fast_off_keeps_the_old_behaviour():
    m, t = H._machine_game(queue=420, fast=False)
    assert not next(iter(m.games.values())).vr
    assert m.due(t + PR.VR_FIRST_S) == []
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    assert job.kind == "match"


def test_arena_never_uses_the_relay():
    m, t = H._machine_game(queue=1700, fast=True)
    assert not next(iter(m.games.values())).vr


def test_voice_fast_env():
    assert TM.cfg().voice_fast is True
    assert TM.cfg(VOICE_FAST="0").voice_fast is False


def test_cloud_machine_gets_fast_from_config():
    on = M.CloudBot(TM.cfg(VOICE="1"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    off = M.CloudBot(TM.cfg(VOICE="1", VOICE_FAST="0"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    assert on.machine.vr_fast is True and off.machine.vr_fast is False


# ---------------------------------------------------------------- 中转通知（nudge）
def _live(m, t0):
    """开局、在打（还没判结束）的一局 → (machine, 下一次普通轮询的时刻)。"""
    link = {"puuid": H.PA, "region": "na1"}
    m.voice(H.G, H.A, H.VC, link, t0)
    m.presence(H.G, H.A, [{"name": "League of Legends"}], link, t0)
    [job] = m.due(t0)
    cur = H.spectator_game()
    cur["gameQueueConfigId"] = 420
    m.on_spectator(job, cur, t0 + 1)
    return cur


def test_note_for_an_untracked_game_or_guild_is_ignored():
    m = PR.Machine(fast=True)
    _live(m, 0)
    assert m.nudge(str(H.G), "123", 5) == ""                              # 没在跟踪的局
    assert m.nudge("999999999999999999", str(H.GAME), 5) == ""            # 这一局里没有这个服务器的人
    assert m.nudge(str(H.G), "abc", 5) == ""
    assert PR.Machine(fast=True, vr_on=False).nudge(str(H.G), str(H.GAME), 5) == ""


def test_note_then_spectator_lags_30s_still_speaks():
    """PM 补充 2：通知先到，spectator 晚 30 秒才查不到 → 照常结束、马上取、念；素材不会被当成"结束前写入"。"""
    m = PR.Machine(fast=True)
    cur = _live(m, 0)
    g = next(iter(m.games.values()))
    alive0 = g.last_alive
    t = 20.0                                                               # 对局在 t 结束、软件发帖、中转通知
    assert m.nudge(str(H.G), str(H.GAME), t) == "poll"
    [job] = m.due(t)
    assert job.kind == "poll" and job.nudge
    m.on_spectator(job, cur, t + 1)                                        # spectator 还说在打
    assert g.ended is None and g.last_alive == alive0                      # 不更新 last_alive
    assert m.due(t + 19) == []
    [job] = m.due(t + PR.NUDGE_GAPS[1])
    assert job.nudge
    m.on_spectator(job, cur, t + PR.NUDGE_GAPS[1])                        # 20 秒后还在
    [job] = m.due(t + PR.NUDGE_GAPS[2])
    assert job.nudge
    m.on_spectator(job, None, t + PR.NUDGE_GAPS[2])                       # 40 秒后查不到了 = 结束
    assert g.ended == t + PR.NUDGE_GAPS[2] and g.last_alive == alive0
    [job] = m.due(t + PR.NUDGE_GAPS[2])                                    # 有通知：不等 VR_FIRST_S，马上取
    assert job.kind == "vr"
    assert m.on_vr(job, {str(H.G): {"vr": _vr(), "t": 1}}, t + PR.NUDGE_GAPS[2] + 1) is not None


def test_note_spam_is_bounded():
    """PM 补充 1：同一局通知触发的 spectator 查询最多 len(NUDGE_GAPS) 次；之后回到普通轮询（照常更新 last_alive）。"""
    m = PR.Machine(fast=True)
    cur = _live(m, 0)
    g = next(iter(m.games.values()))
    polls, now = 0, 5.0
    for _ in range(130):
        m.nudge(str(H.G), str(H.GAME), now)
        for job in m.due(now):
            if job.kind == "poll" and job.nudge:
                polls += 1
            m.on_spectator(job, cur, now)
        now += 1
    assert polls == len(PR.NUDGE_GAPS)
    assert g.last_alive is not None and g.last_alive > 5 + PR.NUDGE_GAPS[-1]   # 次数用完后的普通轮询照常更新


def test_note_after_end_fetches_now():
    m, t = H._machine_game(queue=420, fast=True)
    assert m.due(t + 1) == []
    assert m.nudge(str(H.G), str(H.GAME), t + 2) == "fetch"
    [job] = m.due(t + 2)
    assert job.kind == "vr"
    assert m.nudge(str(H.G), str(H.GAME), t + 3) == "wait"


# ---------------------------------------------------------------- 版本错配（PM 条件 5）：每一格都等于今天
def _bundle():
    from seamstress import discord_bot as D
    g = {"discord_mode": "official", "discord_link_key": "a" * 32, "discord_official_channel_id": H.CH,
         "discord_official_guild_id": "111122223333444455", "language": "zh"}
    return D.bundle(H.client_rep(), g, dedup=True, player_images=False)


def test_new_client_old_relay_still_gets_a_v1_report():
    """旧中转只认 voice_report 且只收第 1 版：新客户端的 voice_report 仍是原样的第 1 版（海克斯大乱斗照念），第 2 版另放一个字段。"""
    data = _bundle()
    v1, v2 = data["voice_report"], data["voice_report_v2"]
    assert v1["v"] == 1 and "pf" not in v1 and all(set(p) == {"u", "r", "m", "b", "t", "c", "h"} for p in v1["p"])
    assert VR.parse(v1) == v1
    assert v2["v"] == 2 and VR.parse(v2) == v2 and [p["u"] for p in v2["p"]] == [p["u"] for p in v1["p"]]


def test_new_client_old_cloud_gets_v1_only(monkeypatch):
    """旧云端取素材不带 v：中转只给第 1 版（旧云端的 parse 只认第 1 版）。"""
    from mock_relay import FakeHttpRelay
    r = FakeHttpRelay(H.ORIGIN, guilds={})
    data = _bundle()
    assert r.save_vr(str(H.G), "42", data["voice_report"], data["voice_report_v2"])
    old = r.get(H.ORIGIN + f"/cloud/voice_report?guild={H.G}&match=42", headers={"Authorization": "Bearer " + r.cloud_secret})
    assert old.json()["vr"]["v"] == 1


def test_old_client_new_cloud_is_unchanged():
    """旧客户端只给海克斯大乱斗交第 1 版：新云端取到 → 经典版（和今天一样）；别的队列取不到 → match-v5 原节奏（见上面）。"""
    vr = VR.parse(H._good())
    assert vr["v"] == 1 and not VR.has_numbers(vr)


def test_v2_does_not_make_the_classic_script_longer():
    """PM 补充 5：同一局第 2 版和第 1 版还原出来的经典版台词一样长（数字只给 AI 版当事实用）。"""
    from seamstress import voice_script as VS
    rep = H.client_rep()
    v1, v2 = VR.pack(rep), VR.pack2(rep)
    r1, _ = VR.rebuild(VR.parse(v1), H.roster(), H.GAME, 2400, [H.PA])
    r2, _ = VR.rebuild(VR.parse(v2), H.roster(), H.GAME, 2400, [H.PA])
    for lg in ("zh", "en"):
        assert len(VS.build(r2, lg)["text"]) <= len(VS.build(r1, lg)["text"])


def test_v2_profile_must_match_the_queue():
    d = VR.pack2(H.client_rep())
    assert d["pf"] == "aram"
    rep, why = VR.rebuild(VR.parse(d), H.roster(), H.GAME, 420, [H.PA])     # 峡谷队列却说是大乱斗档案
    assert rep is None and why == "profile"


def test_note_while_a_regular_poll_is_in_flight_counts():
    """reviewer 3：通知到的时候普通轮询正在问 → 这一次就算通知后的第一次（查到还在不更新 last_alive）。"""
    m = PR.Machine(fast=True)
    cur = _live(m, 0)
    g = next(iter(m.games.values()))
    alive0 = g.last_alive
    [job] = m.due(1 + PR.FAST_S)                                           # 普通轮询发出去了
    assert m.nudge(str(H.G), str(H.GAME), 1 + PR.FAST_S + 1) == "poll"
    m.on_spectator(job, cur, 1 + PR.FAST_S + 2)                            # 回来说还在
    assert g.last_alive == alive0 and g.nudges == 2


def test_new_match_schedule_and_env():
    assert PR.MATCH_DELAYS[:3] == (20.0, 40.0, 70.0) and PR.MATCH_DELAYS[-1] == 480.0
    assert TM.cfg(MATCH_DELAYS="60,120,240,480").match_delays == (60.0, 120.0, 240.0, 480.0)
    for bad in ("", "x", "120,60", "0,5", "5,5", ",".join(["10"] * 11)):
        assert TM.cfg(MATCH_DELAYS=bad).match_delays == ()
    bot = M.CloudBot(TM.cfg(VOICE="1", MATCH_DELAYS="60,120"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    assert bot.machine.match_delays == (60.0, 120.0)


def test_v1_only_with_ai_on_leaves_voice_to_match_v5(monkeypatch):
    """reviewer 阻塞 2 / PM：只有第 1 版而云端开着 AI → 不拿经典版顶替（match-v5 那份用 AI 念）；2400（vr_only）照今天用经典版。"""
    import asyncio
    bot = M.CloudBot(TM.cfg(VOICE="1", DEEPSEEK_API_KEY="sk-x"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    assert bot.cfg.ai_on
    spoke = []

    async def speak(*a, **k):
        spoke.append(k.get("classic"))
        return "ok"
    monkeypatch.setattr(bot, "speak", speak)
    g = PR.Game(key=("na1", H.GAME), platform="na1", game_id=H.GAME, queue_id=420, roster=H.roster(), mode="rich")
    g.ended = __import__("time").monotonic()
    vr1 = VR.parse(H._good())
    ready = PR.Ready(g, None, None, {(str(H.G), str(H.VC)): [str(H.A)]}, [H.PA], vr={str(H.G): {"vr": vr1, "t": 0}})
    asyncio.run(bot.deliver(ready))
    assert spoke == [] and not bot.machine.was_voiced("na1", H.GAME, H.G)
    g.vr_only, g.queue_id = True, 2400
    asyncio.run(bot.deliver(ready))
    assert spoke == [True]


def test_marked_voiced_only_after_it_was_actually_spoken(monkeypatch):
    """reviewer 阻塞 1：取到素材但没念成（人走了 / 合成失败）→ 不记，match-v5 照常念；念成了 → 记。"""
    import asyncio
    bot = M.CloudBot(TM.cfg(VOICE="1"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    codes = ["empty", "ok"]

    async def speak(*a, **k):
        return codes.pop(0)
    monkeypatch.setattr(bot, "speak", speak)
    g = PR.Game(key=("na1", H.GAME), platform="na1", game_id=H.GAME, queue_id=420, roster=H.roster(), mode="rich")
    g.ended = __import__("time").monotonic()
    vr2 = VR.parse(VR.pack2(H.client_rep()))
    ready = PR.Ready(g, None, None, {(str(H.G), str(H.VC)): [str(H.A)]}, [H.PA], vr={str(H.G): {"vr": vr2, "t": 0}})
    g.queue_id = 450
    asyncio.run(bot.deliver(ready))
    assert not bot.machine.was_voiced("na1", H.GAME, H.G)
    asyncio.run(bot.deliver(ready))
    assert bot.machine.was_voiced("na1", H.GAME, H.G)


def test_match_v5_speak_is_skipped_once_voiced(monkeypatch):
    """match-v5 那份到了：这个服务器已经用素材念出来 → speak 在拿到锁之后看到 skip_if 为真，不念（只发文字）。"""
    import asyncio
    import types
    from seamstress import voice as V
    bot = M.CloudBot(TM.cfg(VOICE="1"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    ch = types.SimpleNamespace(members=[types.SimpleNamespace(id=1, bot=False)])
    guild = types.SimpleNamespace(get_channel=lambda cid: ch)
    bot.client.get_guild = lambda gid: guild
    monkeypatch.setattr(bot, "stale", lambda *a, **k: "")
    monkeypatch.setattr(V, "cloud_clip", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不该合成")))
    code = asyncio.run(bot.speak(H.client_rep(), H.G, H.VC, skip_if=lambda: True))
    assert code == "voiced"
