"""2027-01-01 /语音（/voice）：按服务器开关云端语音播报、每日 AI 语音上限。
关着：总入口 speak 之前就停——不写 AI 稿、不合成、不认领、不进频道、不发「念不了改发文字」；文字战报照发；每局每个频道一行 voice_off。
到了上限：不调 AI，改念经典台词。开关跟绑定表一起从中转来（60 秒缓存），读不到用上一次的，从来没读到过当开；关着的服务器落盘（600）。
测试里的服务器号都是假的（test_cloudbot_main 的 G / 下面的 FAKE_*）。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import stat
import sys
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import links as L, main as M, presence as PR  # noqa: E402
import test_cloudbot_main as TM  # noqa: E402
import test_cloud_voice_when_client_posted as CP  # noqa: E402
import test_voice_outcomes as VO  # noqa: E402
from seamstress import discord_bot as D, voice as V, voice_relay as VR  # noqa: E402

FAKE_A, FAKE_B = "111100002222333344", "111100002222333355"


# ======================================================================= 绑定表里的 settings
class FakeResp:
    def __init__(self, j, status=200):
        self.j, self.status_code = j, status

    def json(self):
        return self.j


class FakeSession:
    def __init__(self):
        self.replies = []

    def get(self, url, params=None, timeout=None, headers=None):
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _cache(tmp_path, clock=None):
    s = FakeSession()
    t = [0.0]
    c = L.LinkCache("https://relay.example.workers.dev", "s3", session=s, clock=clock or (lambda: t[0]),
                    off_file=str(tmp_path / "voice_off.json"))
    return c, s, t


def _links(voice=None):
    j = {"ok": True, "links": []}
    if voice is not None:
        j["settings"] = {"voice": {"on": voice, "t": 1}}
    return FakeResp(j)


def test_settings_follow_the_relay_and_fall_back_to_last_known(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    c, s, t = _cache(tmp_path)
    s.replies = [_links()]                                     # 旧中转 / 从没设过：开
    assert c.voice_on(FAKE_A) is True
    t[0] += 61
    s.replies = [_links(False)]
    assert c.voice_on(FAKE_A) is False
    t[0] += 61
    import requests                                            # 中转连不上：用上一次的（关）
    s.replies = [requests.ConnectionError("down")]
    assert c.voice_on(FAKE_A) is False
    t[0] += 61
    s.replies = [FakeResp({"ok": True, "links": []})]          # 回复里没有 settings（那次没读到）：也不动
    assert c.voice_on(FAKE_A) is False
    t[0] += 61
    s.replies = [_links(True)]
    assert c.voice_on(FAKE_A) is True
    text = caplog.text
    assert "语音开关：服务器 " in text and FAKE_A not in text   # 日志里只有散列


def test_off_list_survives_a_restart_and_is_private(tmp_path):
    c, s, t = _cache(tmp_path)
    s.replies = [_links(False)]
    assert c.voice_on(FAKE_A) is False
    path = tmp_path / "voice_off.json"
    if os.name != "nt":                                        # Windows 没有 POSIX 权限位（云端只跑在 Linux 上）
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert json.loads(path.read_text()) == {"off": [FAKE_A]}
    c2, s2, _ = _cache(tmp_path)                               # 重启，中转暂时连不上
    import requests
    s2.replies = [requests.ConnectionError("down"), requests.ConnectionError("down")]
    assert c2.voice_on(FAKE_A) is False and c2.voice_on(FAKE_B) is True
    s2.replies = [_links(True)]
    c2.cache.clear()
    assert c2.voice_on(FAKE_A) is True
    assert json.loads(path.read_text()) == {"off": []}


# ======================================================================= 关着：总入口就停
class OffLinks(TM.FakeLinks):
    def __init__(self, on=False):
        super().__init__({})
        self.on = on

    def voice_on(self, guild):
        return self.on


def _spy(monkeypatch, bot):
    """数每一处会花钱 / 出声的调用：AI 稿 + 合成（cloud_clip）、经典合成、Azure、认领、进频道、「念不了改发文字」。"""
    n = {"cloud_clip": 0, "classic_clip": 0, "azure": 0, "claim": 0, "play_in": 0, "text_later": 0, "quota": 0}

    def count(k, ret=None):
        def f(*a, **k2):
            n[k] += 1
            return ret() if callable(ret) else ret
        return f
    real_cloud = V.cloud_clip
    monkeypatch.setattr(V, "cloud_clip", lambda *a, **k: (n.__setitem__("cloud_clip", n["cloud_clip"] + 1), real_cloud(*a, **k))[1])
    real_classic = V.classic_clip
    monkeypatch.setattr(V, "classic_clip", lambda *a, **k: (n.__setitem__("classic_clip", n["classic_clip"] + 1), real_classic(*a, **k))[1])
    monkeypatch.setattr(D, "voice_claim", count("claim", True))
    monkeypatch.setattr(bot, "azure_clip", count("azure"))
    monkeypatch.setattr(bot, "text_later", count("text_later"))
    monkeypatch.setattr(bot, "voice_quota", count("quota", {"ok": True}))

    async def play_in(*a, **k):
        n["play_in"] += 1
        return "ok"
    monkeypatch.setattr(V, "play_in", play_in)
    return n


def test_off_match_path_spends_nothing_and_writes_one_line(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    bot.links = OffLinks()
    n = _spy(monkeypatch, bot)
    CP._deliver(bot)
    assert posted == [TM.VC]                                   # 文字战报照发
    assert all(v == 0 for v in n.values()), n
    assert log == []                                           # 没进频道
    assert VO.outcomes(caplog) == ["voice_off"]
    assert str(TM.G) not in caplog.text


def test_off_even_when_the_bot_is_still_in_the_voice_channel(monkeypatch, caplog):
    """PM：上一局刚念完、机器人还没退出频道时，关着也不得出声。"""
    caplog.set_level(logging.INFO)
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED, members=(TM.A, 999))
    ch = bot.client.get_guild(TM.G).get_channel(TM.VC)
    ch.members.append(types.SimpleNamespace(id=bot.client.user.id if getattr(bot.client, "user", None) else 1, bot=True))
    bot.links = OffLinks()
    n = _spy(monkeypatch, bot)
    CP._deliver(bot)
    assert n["play_in"] == 0 and n["cloud_clip"] == 0 and n["classic_clip"] == 0 and log == []
    assert VO.outcomes(caplog) == ["voice_off"]


def _vr_ready(vr_only):
    import test_hextech_voice_relay as HX
    vr = VR.parse(HX._good())
    r = VO._vr_ready({str(TM.G): {"vr": vr, "t": 0}}, vr_only=vr_only, roster=HX.roster())
    return PR.Ready(r.game, None, None, r.channels, [HX.PA], vr=r.vr)


def test_off_hextech_and_fast_path(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    bot = VO._bot(**VO.PMC.AZ)
    bot.links = OffLinks()
    n = _spy(monkeypatch, bot)
    asyncio.run(bot.deliver_vr(_vr_ready(True)))               # 只靠素材（海克斯大乱斗）：这一路就是结局 → 一行
    assert VO.outcomes(caplog) == ["voice_off"]
    asyncio.run(bot.deliver_vr(_vr_ready(False)))              # 快速播报：后面还有对局详情，这一路不写
    assert VO.outcomes(caplog) == ["voice_off"]
    assert all(v == 0 for v in n.values()), n


def test_on_still_speaks(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    bot.links = OffLinks(on=True)
    monkeypatch.setattr(D, "voice_claim", lambda *a, **k: True)
    CP._deliver(bot)
    assert [e[0] for e in log] == ["join", "play", "leave"] and VO.outcomes(caplog) == ["ok"]


# ======================================================================= 上限：改念经典台词
def _ai_bot(monkeypatch, quota):
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    monkeypatch.setattr(type(bot.cfg), "ai_on", property(lambda self: True))
    n = {"cloud": 0, "classic": 0}
    from seamstress import tts
    clip = tts.Clip(pcm=b"\0" * 3840, seconds=0.05, voice=tts.Voice("x", "x", "en-US", "azure"), text="hi")
    monkeypatch.setattr(V, "cloud_clip", lambda *a: (n.__setitem__("cloud", n["cloud"] + 1), ({"text": "hi", "skip": ""}, clip, lambda c: None))[1])
    monkeypatch.setattr(V, "classic_clip", lambda *a: (n.__setitem__("classic", n["classic"] + 1), ({"text": "hi", "skip": ""}, clip))[1])
    monkeypatch.setattr(D, "voice_claim", lambda *a, **k: True)
    asked = []
    monkeypatch.setattr(bot, "voice_quota", lambda gid, match="", peek=False: asked.append((str(gid), peek)) or quota)
    return bot, n, asked, log


def test_over_the_daily_cap_reads_classic_lines(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    bot, n, asked, log = _ai_bot(monkeypatch, {"ok": False, "used": 20, "cap": 20})
    CP._deliver(bot)
    assert asked == [(str(TM.G), False)] and n == {"cloud": 0, "classic": 1}
    assert "ai_fallback:guild_cap" in caplog.text and VO.outcomes(caplog) == ["ok"]


def test_under_the_cap_or_old_relay_uses_ai(monkeypatch, caplog):
    for q in ({"ok": True, "used": 1, "cap": 20}, None):
        bot, n, asked, log = _ai_bot(monkeypatch, q)
        CP._deliver(bot)
        assert n == {"cloud": 1, "classic": 0}, (q, n)


def test_relay_says_off_before_the_cache_does(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    bot, n, asked, log = _ai_bot(monkeypatch, {"ok": False, "off": True})
    CP._deliver(bot)
    assert n == {"cloud": 0, "classic": 0} and log == [] and VO.outcomes(caplog) == ["voice_off"]


def test_quota_only_peeks_when_ai_is_off(monkeypatch):
    """不写 AI 稿（经典版）：只问开关、不记条数。"""
    bot, n, asked, log = _ai_bot(monkeypatch, {"ok": False, "used": 5, "cap": 5})
    monkeypatch.setattr(type(bot.cfg), "ai_on", property(lambda self: False))
    CP._deliver(bot)
    assert asked == [(str(TM.G), True)]


def test_relay_off_beats_the_no_azure_text(monkeypatch, caplog):
    """第 1 轮 reviewer：缓存还说开、中转已经关了，又没配 Azure → 不发「念不了改发文字」，写 voice_off（不是 no_azure）。"""
    caplog.set_level(logging.INFO)
    bot, n, asked, log = _ai_bot(monkeypatch, {"ok": False, "off": True})
    monkeypatch.setattr(type(bot.cfg), "silent", property(lambda self: True), raising=False)
    sent = []
    monkeypatch.setattr(bot, "text_later", lambda *a, **k: sent.append(1))
    CP._deliver(bot)
    assert sent == [] and VO.outcomes(caplog) == ["voice_off"] and asked == [(str(TM.G), True)]


def test_held_text_is_not_sent_after_voice_was_turned_off(monkeypatch, caplog):
    """第 1 轮 reviewer：快速通道没念成、留着的文字版，补发前管理员关了语音 → 不发。"""
    caplog.set_level(logging.INFO)
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    bot.links = OffLinks()
    ch = bot.client.get_guild(TM.G).get_channel(TM.VC)
    sends = []

    async def send(*a, **k):
        sends.append(1)
    ch.send = send
    from cloudbot import adapter
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    assert asyncio.run(bot.text_instead(rep, str(TM.G), ch, str(TM.VC), script={"text": "hi"})) is False
    assert sends == [] and "关了语音播报" in caplog.text


def test_voice_off_is_a_documented_outcome():
    assert "voice_off" in M.OUTCOME_CODES


# ======================================================================= PM 变异复核补的
def test_switch_read_error_means_on(monkeypatch, caplog):
    """读开关抛异常 → 照常念（和以前一样），日志写「读不到语音开关，当开」。"""
    caplog.set_level(logging.INFO)
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)

    class Broken(TM.FakeLinks):
        def voice_on(self, guild):
            raise RuntimeError("boom")
    bot.links = Broken({})
    monkeypatch.setattr(D, "voice_claim", lambda *a, **k: True)
    CP._deliver(bot)
    assert [e[0] for e in log] == ["join", "play", "leave"] and VO.outcomes(caplog) == ["ok"]
    assert "读不到语音开关，当开" in caplog.text


def test_quota_is_asked_with_this_games_match_id(monkeypatch):
    """同一局只记一次靠的是局号：云端问中转时带的 match 就是这一局的局号（快速通道和对局详情一样）。"""
    from cloudbot import adapter
    bot, n, asked, log = _ai_bot(monkeypatch, {"ok": True})
    got = []
    monkeypatch.setattr(bot, "voice_quota", lambda gid, match="", peek=False: got.append(match) or {"ok": True})
    CP._deliver(bot)
    rep = adapter.build_report(TM.FIX["match"], TM.FIX["timeline"], [TM.PA])
    assert got == [adapter.match_id(rep)] and got[0]


def test_voice_quota_sends_match_and_logs_slow_requests(monkeypatch, caplog):
    import requests
    caplog.set_level(logging.INFO)
    bot, *_ = CP._bot(monkeypatch, M.POSTED)
    bot.voice_quota = M.CloudBot.voice_quota_real.__get__(bot)  # 用真的（conftest 默认换成了离线版）
    sent = []
    clock = [100.0]
    monkeypatch.setattr(M.time, "monotonic", lambda: clock[0])

    def post(url, json=None, timeout=None, headers=None):
        sent.append(json)
        clock[0] += 1.5
        return FakeResp({"ok": True, "used": 1, "cap": 0})
    monkeypatch.setattr(requests, "post", post)
    assert bot.voice_quota(TM.G, "NA1_5300000001") == {"ok": True, "used": 1, "cap": 0}
    assert sent == [{"guild": str(TM.G), "match": "NA1_5300000001", "peek": False}]
    assert "问中转语音开关 / 上限用了 1.5 秒" in caplog.text and str(TM.G) not in caplog.text
