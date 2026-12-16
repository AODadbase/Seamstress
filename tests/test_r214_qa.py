"""R214 QA (2.1.4)：AI 赛后语音的场景测试和评审发现。全部离线（HTTP 换成 test_r214_ai_voice 的 FakeHTTP）。

- 场景：峡谷胜 / 负、大乱斗、斗魂竞技场、重开；缺 DeepSeek key / 缺 Azure；401 / 429 / 超时 / 乱码 / 超长；到上限；中途换日。
- 安全：SSML 转义（名字 / 台词里的 < & ' "）、key 不在网址 / 异常 / 状态里、真实 urllib 传了 timeout。
- 已知问题用 xfail(strict=True) 标出来（见 gates/R214-qa.md）：修好之后这些测试会变成 XPASS → 失败，提醒把标记去掉。
"""
from __future__ import annotations

import http.client as httpc
import json
import logging
import os
import socket
import sys
import time
import types
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from seamstress import ai_voice as AV, commentary as C, tts, voice as V, voice_script as VS  # noqa: E402
from tests.test_r212_voice import FakeEngine, other, rift  # noqa: E402
from tests.test_r214_ai_voice import (AZ_KEY, DS_KEY, EN_TEXT, ZH_TEXT, Day, FakeHTTP, ai_general,  # noqa: E402
                                      cast)

ARAM_TEXT = "大乱斗这局打得热闹！大家团战都很积极，前排顶得住，后排也打得准。最后两位兄弟，下把少送两个，好吗？"


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


@pytest.fixture
def http(monkeypatch):
    h = FakeHTTP()
    monkeypatch.setattr(AV, "transport", h)
    return h


@pytest.fixture
def day():
    return Day("2026-12-16")


@pytest.fixture
def usage(tmp_path, day):
    return AV.Usage(str(tmp_path / "ai_usage.json"), today=day)


def eligible_other(mode):
    for s in range(1, 12):
        rep = other(s, mode)
        if not VS.eligible(rep):
            return rep
    pytest.skip(f"no eligible {mode} sample")


# ================================================================ 场景
@pytest.mark.parametrize("kind", ["sr_win", "sr_loss", "aram", "arena"])
def test_scenarios_ai_path(http, usage, kind):
    rep = {"sr_win": lambda: rift(5, win=True), "sr_loss": lambda: rift(5, win=False),
           "aram": lambda: eligible_other("ARAM"), "arena": lambda: eligible_other("CHERRY")}[kind]()
    http.text = ARAM_TEXT
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok", vc.last
    assert vc.last["ai"] == "ai" and vc.last["text"] == ARAM_TEXT
    sys_p, user_p = AV.prompt(rep, "zh")
    body = json.loads(http.of("text")[0]["body"])["messages"]
    assert body[0]["content"] == sys_p and body[1]["content"] == user_p
    assert ("赢了" if rep.win else "输了") in user_p
    if kind == "aram":
        assert "大乱斗" in sys_p and "对线" in sys_p                  # 规则里点名禁止
    if kind == "arena":
        assert "斗魂竞技场" in sys_p and "两人小队" in sys_p
        assert ("小队第" in user_p) == bool(VS._place_text(rep, "zh"))
    for r in AV.facts(rep, "zh"):
        assert r["call"] in user_p
    assert usage.day()["games"] == 1


def test_remake_is_skipped_and_not_counted(http, usage):
    rep = rift(5, win=False)
    rep.score8 = {**(rep.score8 or {}), "remake": True}
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "skip:remake"
    assert http.calls == [] and usage.day() == {k: 0 for k in AV.Usage.FIELDS}


def test_english_scenario(http, usage):
    http.text = EN_TEXT
    vc = cast(ai_general(language="en"), usage)
    assert vc.run(rift(6, win=False)) == "ok" and vc.last["ai"] == "ai" and vc.last["text"] == EN_TEXT
    assert "en-US-AndrewNeural" in http.of("tts")[0]["body"].decode()


def test_missing_keys_matrix(http, usage):
    rep = rift(5, win=True)
    eng = FakeEngine()
    vc = cast(ai_general(ai_deepseek_key=""), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_voice" and http.of("text") == []
    vc = cast(ai_general(ai_azure_key=""), usage, engine=eng)
    vc.state["t_last"] = 0
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_text" and eng.calls[-1][0] == ZH_TEXT
    # 缺 Azure 而且系统也没有声音：不播，和经典版一样报 no_voice（不花钱）
    n = len(http.calls)
    vc = cast(ai_general(ai_azure_key=""), usage, engine=FakeEngine(vs=[]))
    assert vc.run(rep) == "no_voice" and len(http.calls) == n


@pytest.mark.parametrize("side,fail,reason", [
    ("ds", 401, "text_http_401"), ("ds", 429, "text_http_429"), ("ds", socket.timeout("t"), "text_timeout"),
    ("tts", 401, "tts_http_401"), ("tts", 429, "tts_http_429"), ("tts", socket.timeout("t"), "tts_timeout"),
])
def test_http_failures_fall_back_and_show_on_status(http, usage, side, fail, reason):
    setattr(http, side, fail)
    rep = rift(5, win=True)
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:" + reason
    assert vc.last["text"] == VS.build(rep, "zh")["text"]
    assert vc.status()["ai"]["last_fallback"]["reason"] == reason


@pytest.mark.parametrize("raw", [b"", b"<html>502 Bad Gateway</html>", b'{"choices":[{"message":{}}]}',
                                 b'{"choices":[{"message":{"content":null}}]}', b"[1,2,3]",
                                 b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":"x"}}'])
def test_garbage_bodies_fall_back(http, usage, raw):
    http.ds_raw = raw
    vc = cast(ai_general(), usage)
    assert vc.run(rift(5, win=True)) == "ok" and vc.last["ai"].startswith("ai_fallback:text_")
    assert vc.last["ai_error"] == "bad_output"


def test_over_long_output_is_cut_at_a_sentence_or_rejected(http, usage):
    http.text = "".join(f"第{i}位兄弟这局打得真不错，节奏带得很好。" for i in range(1, 11))
    vc = cast(ai_general(), usage)
    assert vc.run(rift(5, win=True)) == "ok" and vc.last["ai"] == "ai"
    assert VS.estimate(vc.last["text"], "zh") <= VS.MAX_S and vc.last["text"].endswith("。")
    http.text = "这" * 400                                             # 一句话就超：不要
    vc = cast(ai_general(), usage)
    assert vc.run(rift(5, win=True)) == "ok" and vc.last["ai"] == "ai_fallback:text_too_long"


def test_emoji_and_quotes_are_stripped(http, usage):
    http.text = "“这局中路打得太漂亮了🔥🔥，打野也很给力👍，最后两位下把加油！”"
    vc = cast(ai_general(), usage)
    assert vc.run(rift(5, win=True)) == "ok" and vc.last["ai"] == "ai"
    assert "🔥" not in vc.last["text"] and "👍" not in vc.last["text"] and "“" not in vc.last["text"]


# ================================================================ 上限 / 换日
def test_cap_reached_then_day_changes_mid_session(http, usage, day):
    vc = cast(ai_general(ai_daily_cap=1), usage)
    rep = rift(5, win=True)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai"
    vc.state["t_last"] = 0
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:cap"
    assert len(http.of("text")) == 1
    st = vc.status()["ai"]
    assert st["used_today"] == 1 and st["cap"] == 1
    day.d = "2026-12-17"                                               # 过了午夜，同一个会话里
    vc.state["t_last"] = 0
    assert vc.status()["ai"]["used_today"] == 0
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai"
    assert usage.day()["games"] == 1 and len(http.of("text")) == 2


def test_preview_does_not_touch_the_game_count(http, usage, monkeypatch):
    monkeypatch.setattr(tts, "play_local", lambda pcm: True)
    vc = cast(ai_general(ai_daily_cap=1), usage)
    for _ in range(3):
        assert vc.preview(rift(5, win=True))["ok"]
    assert usage.day()["games"] == 0 and usage.day()["preview"] == 3
    assert vc.run(rift(5, win=True)) == "ok" and vc.last["ai"] == "ai"


def test_rejected_request_is_not_counted(http, usage):
    http.ds = 401
    vc = cast(ai_general(), usage)
    vc.run(rift(5, win=True))
    assert usage.day()["games"] == 0


# ================================================================ 安全
NASTY = "<b>&amp;</b> ' \" ]]> <!-- x --> 中路打得好好好。"


def test_ssml_escapes_text_and_parses():
    doc = AV.ssml(NASTY, "zh-CN-YunxiNeural", rate="+10%")
    root = ET.fromstring(doc)
    text = "".join(root.itertext())
    assert text == NASTY
    assert root.find("{http://www.w3.org/2001/10/synthesis}voice").get("name") == "zh-CN-YunxiNeural"


def test_nasty_player_name_reaches_ssml_safely(http, usage):
    rep = rift(5, win=True)
    for p in rep.players:
        p.name = "<script>&'\"#NA1"
    http.text = ZH_TEXT
    vc = cast(ai_general(ai_deepseek_key=""), usage)                   # 句子池台词（带名字）→ Azure 念
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_voice"
    ET.fromstring(http.of("tts")[0]["body"].decode("utf-8"))


def test_keys_not_in_urls_errors_or_repr(http, usage, caplog):
    caplog.set_level(logging.DEBUG)
    s = AV.settings(ai_general())
    for c in [AV.deepseek_chat(s, "a", "b") and http.calls[-1]]:
        assert DS_KEY not in c["url"] and AZ_KEY not in c["url"]
    AV.azure_tts(s, "你好世界。", "zh-CN-YunxiNeural")
    assert all(DS_KEY not in c["url"] and AZ_KEY not in c["url"] for c in http.calls)
    for side in ("ds", "tts", "voices"):
        setattr(http, side, 401)
    for fn in (lambda: AV.deepseek_chat(s, "a", "b"), lambda: AV.azure_tts(s, "你好。", "zh-CN-YunxiNeural"),
               lambda: AV.azure_voices(s)):
        with pytest.raises(AV.AIError) as e:
            fn()
        blob = repr(e.value) + str(e.value) + repr(e.value.__dict__) + repr(e.value.__cause__) + repr(e.value.__context__)
        assert DS_KEY not in blob and AZ_KEY not in blob
    vc = cast(ai_general(), usage)
    vc.run(rift(5, win=True))
    assert DS_KEY not in json.dumps(vc.status(), default=str) and AZ_KEY not in json.dumps(vc.status(), default=str)
    assert DS_KEY not in caplog.text and AZ_KEY not in caplog.text


def test_real_urllib_transport_sets_timeouts(monkeypatch):
    seen = []

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return json.dumps({"choices": [{"message": {"content": ZH_TEXT}}]}).encode()

    def fake_urlopen(req, timeout=None):
        seen.append((req.full_url, timeout))
        return Resp()
    monkeypatch.setattr(AV, "transport", AV._urllib_transport)
    monkeypatch.setattr(AV.urllib.request, "urlopen", fake_urlopen)
    AV.deepseek_chat(AV.settings(ai_general()), "a", "b")
    assert seen and seen[0][1] is not None and 0 < seen[0][1] <= AV.TEXT_TIMEOUT_S
    assert seen[0][0] == AV.DEEPSEEK_URL


def test_region_cannot_inject_into_the_host():
    for bad in ("evil.com/x", "eastasia.evil.com", "east asia?x=1", "EASTASIA#"):
        s = AV.settings(ai_general(ai_azure_region=bad))
        assert s["region"] == "" or "." not in s["region"] and "/" not in s["region"]
    assert AV.settings(ai_general(ai_deepseek_key="sk-abc\r\nX-Evil: 1"))["ds_key"] == ""


# ================================================================ 提示词
def test_prompt_has_no_raw_numbers_beyond_kda():
    import re
    for _mode, rep in [("sr", rift(s)) for s in (1, 2, 3)]:
        if VS.eligible(rep):
            continue
        for lang in ("zh", "en"):
            system, user = AV.prompt(rep, lang)
            stripped = re.sub(r"\d+/\d+/\d+|Champ\d+|\bC\d+\b", "", user)        # KDA；模拟器的英雄名
            stripped = re.sub(r"(小队第|squad finished) ?\S+", "", stripped)
            stripped = re.sub(r"^\d+\. ", "", stripped, flags=re.M)
            stripped = re.sub(r"我们这一队 \d+ 人|Our team, \d+ players", "", stripped)
            assert not re.search(r"\d", stripped), stripped
            assert "不要" in system or "no profanity" in system


# ================================================================ 已知问题（xfail strict）
@pytest.mark.xfail(strict=True, reason="QA M1: http.client.HTTPException (IncompleteRead / BadStatusLine) is not caught "
                                       "by ai_voice._call and _ai_make only catches AIError → no classic fallback")
@pytest.mark.parametrize("exc", [httpc.IncompleteRead(b"partial"), httpc.BadStatusLine("x")])
def test_unexpected_transport_errors_still_fall_back(http, usage, exc):
    http.tts = exc
    vc = cast(ai_general(), usage)
    assert vc.run(rift(5, win=True)) == "ok"
    assert vc.last["ai"].startswith("ai_fallback:")


@pytest.mark.xfail(strict=True, reason="QA M2: AI budget (18 s) + stagger + gateway/connect + 20 s clip exceeds "
                                       "DEADLINE_S (40 s); a slow-but-successful AI path gets cut off mid-playback")
def test_ai_budget_leaves_room_for_playback():
    reserve = VS.MAX_S + 1.0 + V.STAGGER_MAX + 5.0                       # 念完 + 留白 + 错峰 + 连网关 / 进频道的典型值
    assert AV.AI_BUDGET_S + reserve <= V.DEADLINE_S


@pytest.mark.xfail(strict=True, reason="QA M3: VoiceCast.view() copies are made before _usage exists, so each settings-page "
                                       "call gets its own Usage (own lock) → concurrent read-modify-write loses counts")
def test_view_copies_share_one_usage_store(tmp_path, monkeypatch):
    monkeypatch.setattr(AV, "usage_path", lambda: str(tmp_path / "ai_usage.json"))
    vc = cast(ai_general(), None)
    v1, v2 = vc.view({"ai_daily_cap": 5}), vc.view({"ai_daily_cap": 6})
    assert v1.usage() is v2.usage() is vc.usage()


@pytest.mark.xfail(strict=True, reason="QA M3: two Usage objects on the same file lose an update (lock is per instance)")
def test_usage_lost_update_across_instances(tmp_path):
    p = str(tmp_path / "ai_usage.json")
    a, b = AV.Usage(p, today=Day()), AV.Usage(p, today=Day())
    orig = a._load

    def racing_load():
        data = orig()                      # a 读到 0
        b.add("game")                      # 另一条线程（另一个实例）此刻写了 1
        return data
    a._load = racing_load
    a.add("game")                          # a 基于旧数据写 1 → b 那一局丢了
    assert AV.Usage(p, today=Day()).day()["games"] == 2


@pytest.mark.xfail(strict=True, reason="QA m: a malformed row in ai_usage.json makes Usage.add raise forever, so the cap "
                                       "is never enforced that day")
def test_corrupt_row_does_not_disable_the_cap(tmp_path):
    p = tmp_path / "ai_usage.json"
    p.write_text(json.dumps({"days": {"2026-12-16": {"games": "x"}}}), encoding="utf-8")
    u = AV.Usage(str(p), today=Day())
    u.add("game")
    assert u.day()["games"] == 1


@pytest.mark.xfail(strict=True, reason="QA m: AI output is not checked with voice_script.mode_ok, so ARAM/Arena lines may "
                                       "use Rift-only words")
def test_aram_output_with_rift_words_is_rejected(http, usage):
    http.text = "这局峡谷打得真好，中路的兄弟节奏带满，打野全程在帮忙。最后两位兄弟，下把加油好吗？"
    vc = cast(ai_general(), usage)
    rep = eligible_other("ARAM")
    assert vc.run(rep) == "ok" and vc.last["ai"].startswith("ai_fallback:")


@pytest.mark.xfail(strict=True, reason="QA m: control characters from the model survive clean() and make the SSML invalid "
                                       "(Azure 400 → wasted call + fallback)")
def test_control_chars_are_removed_before_ssml():
    out = AV.clean("中路打得\x01好，大家\x0b辛苦了。", "zh")
    ET.fromstring(AV.ssml(out, "zh-CN-YunxiNeural"))
