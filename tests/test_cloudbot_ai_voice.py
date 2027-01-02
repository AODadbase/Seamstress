"""云端机器人的 AI 版语音：env 里的 DeepSeek / Azure 密钥 → voice.cloud_clip（和客户端同一套 make_clip），出错退回经典版。
HTTP 全换成假的（ai_voice.transport），不连 DeepSeek / Azure / Discord。"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import adapter, config as C  # noqa: E402
from seamstress import ai_voice as AV, commentary as CM, voice as V  # noqa: E402
from tests.test_r212_voice import FakeEngine  # noqa: E402
from tests.test_r214_ai_voice import AZ_KEY, DS_KEY, Day, FakeHTTP  # noqa: E402


@pytest.fixture(autouse=True)
def _ai_voice_v1(monkeypatch):
    """这个文件测的是 AI 语音 v1（一段纯文本）：在 AI_VOICE_V2=0 下跑（回滚那一套要一直能用）；v2 见 tests/test_ai_voice_v2.py。"""
    from seamstress import ai_voice as _av
    monkeypatch.setattr(_av, "V2_DEFAULT", False)

FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "match_v5_sample.json"), encoding="utf-8"))
BASE = {"DISCORD_TOKEN": "t" * 30, "RELAY_URL": "https://r.workers.dev", "CLOUD_SECRET": "s", "RIOT_API_KEY": "RGAPI-x"}


@pytest.fixture(autouse=True)
def _no_history():
    CM.set_history(None)
    yield
    CM.set_history(None)


@pytest.fixture
def http(monkeypatch):
    h = FakeHTTP()
    monkeypatch.setattr(AV, "transport", h)
    return h


@pytest.fixture
def usage(tmp_path):
    return AV.Usage(str(tmp_path / "ai_usage.json"), today=Day())


def rep():
    m = FIX["match"]
    puuid = m["metadata"]["participants"][0]
    pa = {"puuid": puuid, "discord_id": "1" * 18, "riot_id": "A#1"}
    return adapter.build_report(m, FIX["timeline"], [pa])


def g_of(**env):
    return C.load({**BASE, **env}).report_settings("9" * 18)


def test_config_ai_keys_from_env():
    c = C.load({**BASE, "DEEPSEEK_API_KEY": DS_KEY, "AZURE_SPEECH_KEY": AZ_KEY, "AZURE_SPEECH_REGION": "EastUS",
                "AI_DAILY_CAP": "500"})
    assert c.ai_on and c.azure_region == "eastus" and c.ai_daily_cap == 200
    g = c.report_settings("9" * 18)
    assert g["voice_engine_mode"] == "ai" and g["ai_deepseek_key"] == DS_KEY and g["ai_azure_key"] == AZ_KEY
    assert AV.text_ready(AV.settings(g)) and AV.tts_ready(AV.settings(g))
    assert not C.load(BASE).ai_on and C.load(BASE).report_settings("1")["voice_engine_mode"] == "classic"
    assert not C.load({**BASE, "DEEPSEEK_API_KEY": DS_KEY, "VOICE_AI": "0"}).ai_on
    assert not C.load({**BASE, "AZURE_SPEECH_KEY": AZ_KEY}).ai_on              # Azure 没区域不算


def test_full_ai_deepseek_writes_azure_speaks(http, usage):
    script, clip, settle = V.cloud_clip(g_of(DEEPSEEK_API_KEY=DS_KEY, AZURE_SPEECH_KEY=AZ_KEY, AZURE_SPEECH_REGION="eastus"),
                                        rep(), usage=usage, engine=FakeEngine())
    assert script["ai"] == "ai" and clip is not None and clip.voice.engine == "azure"
    assert http.of("text") and http.of("tts")
    settle("ok")
    assert usage.day()["games"] == 1


def test_not_played_releases_the_daily_slot(http, usage):
    script, clip, settle = V.cloud_clip(g_of(DEEPSEEK_API_KEY=DS_KEY, AZURE_SPEECH_KEY=AZ_KEY, AZURE_SPEECH_REGION="eastus"),
                                        rep(), usage=usage, engine=FakeEngine())
    settle("empty")
    assert usage.day()["games"] == 0


def test_deepseek_only_uses_espeak_voice(http, usage):
    script, clip, _ = V.cloud_clip(g_of(DEEPSEEK_API_KEY=DS_KEY), rep(), usage=usage, engine=FakeEngine())
    assert script["ai"] == "ai_text" and clip is not None and clip.voice.engine != "azure"
    assert http.of("text") and not http.of("tts")


def test_azure_only_reads_classic_lines(http, usage):
    script, clip, _ = V.cloud_clip(g_of(AZURE_SPEECH_KEY=AZ_KEY, AZURE_SPEECH_REGION="eastus"), rep(), usage=usage,
                                   engine=FakeEngine())
    assert script["ai"] == "ai_voice" and clip.voice.engine == "azure"
    assert not http.of("text") and http.of("tts")


def test_bad_key_falls_back_to_classic(http, usage):
    http.ds = 401
    http.tts = 401
    script, clip, settle = V.cloud_clip(g_of(DEEPSEEK_API_KEY=DS_KEY, AZURE_SPEECH_KEY=AZ_KEY, AZURE_SPEECH_REGION="eastus"),
                                        rep(), usage=usage, engine=FakeEngine())
    assert script["ai"].startswith("ai_fallback:") and clip is not None and clip.voice.engine != "azure"
    settle("ok")


def test_no_keys_is_classic_without_http(http):
    script, clip, settle = V.cloud_clip(g_of(), rep(), engine=FakeEngine())
    assert "ai" not in script and clip is not None and not http.calls
    settle("ok")


def test_daily_cap_falls_back(http, usage):
    g = g_of(DEEPSEEK_API_KEY=DS_KEY, AZURE_SPEECH_KEY=AZ_KEY, AZURE_SPEECH_REGION="eastus", AI_DAILY_CAP="1")
    _, _, settle = V.cloud_clip(g, rep(), usage=usage, engine=FakeEngine())
    settle("ok")
    script, clip, _ = V.cloud_clip(g, rep(), usage=usage, engine=FakeEngine())
    assert script["ai"] == "ai_fallback:cap" and clip is not None
