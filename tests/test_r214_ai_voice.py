"""R214（2.1.4）AI 赛后语音：DeepSeek 写词 + Azure 配音（可切换）。全部离线：HTTP 一律换成假的（`ai_voice.transport`），
用量文件放在 pytest 的临时目录，不碰真实数据目录；不靠睡眠 / 计时（慢的 Windows / mac CI 也稳）。

覆盖：经典版不变、AI 全流程、退回经典版的各种原因、缺 key 的组合、每日上限（真实对局 / 试听分开）、换日、key 不出现在
日志和状态里、提示词不带评分口径、输出检查、截止时刻、设置清洗、设置页接口。"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import sys
import time
import types
import urllib.error

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from seamstress import ai_voice as AV, commentary as C, config as config_mod, score8, tts, voice as V, voice_script as VS  # noqa: E402
from tests.test_r212_voice import TOKEN, USER, FakeEngine, games, lib_with, rift, sine_wav  # noqa: E402


@pytest.fixture(autouse=True)
def _ai_voice_v1(monkeypatch):
    """这个文件测的是 AI 语音 v1（一段纯文本）：在 AI_VOICE_V2=0 下跑（回滚那一套要一直能用）；v2 见 tests/test_ai_voice_v2.py。"""
    from seamstress import ai_voice as _av
    monkeypatch.setattr(_av, "V2_DEFAULT", False)

DS_KEY = "sk-deepseek-SECRET-0123456789abcdef"
AZ_KEY = "azure0SECRET0key0123456789abcdef"
ZH_TEXT = "这局赢得漂亮！中路这波节奏带得真好，打野全场都在帮忙。最后两位兄弟，下把记得别送了，好吗？"
EN_TEXT = "What a win! Mid carried the tempo all game long. The last two, maybe stop feeding next time, okay?"


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


class FakeHTTP:
    """假的 HTTP：按地址分 DeepSeek / Azure 合成 / Azure 声音列表；每一路可以指定状态码、异常或回复。"""

    def __init__(self):
        self.calls = []
        self.text = ZH_TEXT
        self.ds = 200                  # 状态码，或一个要抛的异常
        self.tts = 200
        self.voices = 200
        self.ds_raw = None             # 直接给回复体（坏 JSON 用）
        self.wav = None                # 直接给 Azure 的回复体；None = 按字数造一段 WAV
        self.speed = 1.0               # Azure 念多快（>1 = 比估计快）

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": dict(headers), "body": body, "timeout": timeout})
        if "deepseek" in url:
            if isinstance(self.ds, BaseException):
                raise self.ds
            if self.ds != 200:
                return self.ds, b'{"error":{"message":"nope"}}'
            if self.ds_raw is not None:
                return 200, self.ds_raw
            return 200, json.dumps({"choices": [{"message": {"role": "assistant", "content": self.text}}],
                                    "usage": {"prompt_tokens": 900, "completion_tokens": 120}}).encode("utf-8")
        if url.endswith("/voices/list"):
            if isinstance(self.voices, BaseException):
                raise self.voices
            if self.voices != 200:
                return self.voices, b""
            return 200, json.dumps([
                {"ShortName": "en-US-AvaNeural", "LocalName": "Ava", "Locale": "en-US", "Gender": "Female"},
                {"ShortName": "zh-CN-YunxiNeural", "LocalName": "云希", "Locale": "zh-CN", "Gender": "Male"},
                {"ShortName": "ja-JP-NanamiNeural", "LocalName": "七海", "Locale": "ja-JP", "Gender": "Female"},
                {"ShortName": "zh-CN-XiaoxiaoNeural", "LocalName": "晓晓", "Locale": "zh-CN", "Gender": "Female"}]).encode("utf-8")
        if isinstance(self.tts, BaseException):
            raise self.tts
        if self.tts != 200:
            return self.tts, b""
        if self.wav is not None:
            return 200, self.wav
        ssml = body.decode("utf-8")
        text = re.sub(r"<[^>]+>", "", ssml)
        lang = "zh" if "xml:lang='zh" in ssml else "en"
        sec = VS.estimate(text, lang) / self.speed
        m = re.search(r"rate='\+(\d+)%'", ssml)
        if m:
            sec /= 1 + int(m.group(1)) / 100
        return 200, sine_wav(sec, 24000)

    def of(self, kind):
        """kind = text（写台词）/ judge（语义判定，ai_judge）/ tts / voices。"""
        from seamstress import ai_judge
        if kind in ("text", "judge"):
            ds = [c for c in self.calls if "deepseek" in c["url"]]
            is_judge = lambda c: json.loads(c["body"].decode("utf-8"))["messages"][0]["content"] in ai_judge.JUDGE_PROMPT.values()  # noqa: E731
            return [c for c in ds if is_judge(c) == (kind == "judge")]
        key = {"tts": "/cognitiveservices/v1", "voices": "/voices/list"}[kind]
        return [c for c in self.calls if c["url"].endswith(key)]


@pytest.fixture
def http(monkeypatch):
    h = FakeHTTP()
    monkeypatch.setattr(AV, "transport", h)
    return h


class Day:
    def __init__(self, d="2026-12-16"):
        self.d = d

    def __call__(self):
        return self.d


@pytest.fixture
def usage(tmp_path):
    return AV.Usage(str(tmp_path / "ai_usage.json"), today=Day())


def ai_general(**over):
    g = {"voice_engine_mode": "ai", "ai_deepseek_key": DS_KEY, "ai_azure_key": AZ_KEY, "ai_azure_region": "eastasia",
         "ai_daily_cap": 30}
    g.update(over)
    return g


def cast(general=None, usage=None, engine=None):
    g = {"language": "zh", "voice_enabled": True, "voice_user_id": USER, "discord_bot_token": TOKEN, "voice_volume": 0.8}
    g.update(general or {})
    return V.VoiceCast(types.SimpleNamespace(general=g), lib=lib_with(), engine=engine or FakeEngine(), usage=usage)


def win_rep():
    return rift(8, win=True)


# ================================================================ 经典版不变
@pytest.mark.parametrize("extra", [{}, {"voice_engine_mode": "classic", "ai_deepseek_key": DS_KEY, "ai_azure_key": AZ_KEY,
                                        "ai_azure_region": "eastasia"}])
def test_classic_mode_is_unchanged(http, usage, extra):
    rep = win_rep()
    vc = cast(extra, usage)
    eng, voice, lang, _ = vc.choose()
    assert (eng, voice, lang) == vc._choose_classic()[:3]
    s1, c1 = vc.make_clip(rep, lang, eng, voice, 0.8)
    s2, c2 = cast(extra, usage)._classic_clip(rep, lang, eng, voice, 0.8)
    assert s1 == s2 and c1.pcm == c2.pcm and "ai" not in s1
    assert vc.run(rep) == "ok"
    assert vc.last["text"] == VS.build(rep, "zh")["text"] and "ai" not in vc.last and "ai_error" not in vc.last
    assert http.calls == [] and usage.day()["games"] == 0
    st = vc.status()
    assert st["ai"]["mode"] == "classic" and st["ai"]["used_today"] == 0 and st["ai"]["last_fallback"] is None


def test_default_settings():
    d = config_mod.DEFAULT_GENERAL
    assert d["voice_engine_mode"] == "classic" and d["ai_daily_cap"] == 30
    assert d["ai_deepseek_key"] == d["ai_azure_key"] == d["ai_azure_region"] == d["ai_azure_voice"] == ""
    assert set(config_mod.NEW_GENERAL_KEYS_2_1_4) <= set(config_mod.SETTINGS_GENERAL_KEYS)
    assert "ai_deepseek_model" not in config_mod.SETTINGS_GENERAL_KEYS          # 隐藏：只在 config.toml 里改
    s = AV.settings({})
    assert s["mode"] == "classic" and s["cap"] == AV.DEFAULT_CAP and s["model"] == AV.DEEPSEEK_MODEL == "deepseek-flash"
    assert AV.settings({"ai_deepseek_model": "deepseek-x"})["model"] == "deepseek-x"


def test_settings_cleaning(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    (tmp_path / "settings.json").write_text(json.dumps({"general": {"language": "zh"}}), encoding="utf-8")
    cfg = config_mod.load(str(tmp_path / "config.toml"))
    assert cfg.general["voice_engine_mode"] == "classic"
    config_mod.save_settings(cfg, {"voice_engine_mode": "gpt", "ai_daily_cap": 999, "ai_azure_region": " East Asia ",
                                   "ai_deepseek_key": f"  {DS_KEY}\n", "ai_azure_voice": " zh-CN-YunxiNeural "})
    g = cfg.general
    assert g["voice_engine_mode"] == "classic" and g["ai_daily_cap"] == 200 and g["ai_azure_region"] == "eastasia"
    assert g["ai_deepseek_key"] == DS_KEY and g["ai_azure_voice"] == "zh-CN-YunxiNeural"
    config_mod.save_settings(cfg, {"ai_daily_cap": "x", "voice_engine_mode": "ai"})
    assert g["ai_daily_cap"] == 30 and g["voice_engine_mode"] == "ai"
    config_mod.save_settings(cfg, {"ai_daily_cap": -5})
    assert g["ai_daily_cap"] == 0
    from seamstress import presets as PR
    for k in config_mod.NEW_GENERAL_KEYS_2_1_4:                                 # key 是机密：绝不进预设
        assert k in PR.EXCLUDE and k not in PR.GENERAL


# ================================================================ AI 全流程
def test_ai_full_path(http, usage, tmp_path):
    C.set_history(str(tmp_path / "h.json"))
    rep = win_rep()
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok"
    last = vc.last
    assert last["code"] == "ok" and last["ai"] == "ai" and last["ai_error"] == ""
    assert last["text"] == ZH_TEXT and 0 < last["seconds"] <= VS.MAX_S
    (ds,), (az,) = http.of("text"), http.of("tts")
    body = json.loads(ds["body"].decode("utf-8"))
    assert ds["url"] == AV.DEEPSEEK_URL and body["model"] == "deepseek-flash" and body["stream"] is False
    assert body["thinking"] == {"type": "disabled"} and AV.DEEPSEEK_THINKING_OFF == {"thinking": {"type": "disabled"}}
    assert ds["headers"]["Authorization"] == "Bearer " + DS_KEY and ds["timeout"] <= AV.TEXT_TIMEOUT_S
    assert az["url"] == "https://eastasia.tts.speech.microsoft.com/cognitiveservices/v1"
    assert az["headers"]["Ocp-Apim-Subscription-Key"] == AZ_KEY
    assert az["headers"]["X-Microsoft-OutputFormat"] == "riff-24khz-16bit-mono-pcm"
    assert az["headers"]["Content-Type"] == "application/ssml+xml" and az["headers"]["User-Agent"].startswith("Seamstress/")
    assert "zh-CN-YunxiNeural" in az["body"].decode("utf-8") and az["timeout"] <= AV.TTS_TIMEOUT_S
    assert vc.lib.log[-4:][1][0] == "play"
    d = usage.day()
    assert len(http.of("judge")) == 1                   # 语义判定也是一次 DeepSeek 请求，用量照算（假 HTTP 两次都回 900 / 120）
    assert d == {"games": 1, "preview": 0, "tok_in": 1800, "tok_out": 240, "chars": AV.billable_chars(ZH_TEXT), "reports": 0}
    st = vc.status()["ai"]
    assert st["used_today"] == 1 and st["est_cny_today"] > 0 and st["text_ready"] and st["tts_ready"]
    assert st["voice"] == "zh-CN-YunxiNeural" and st["last_fallback"] is None
    assert C._history.last(rep.game_id + 1, AV.HIST_KEY)                      # 播出去了：开头记进历史，下几局让模型避开
    system, user = AV.prompt(win_rep(), "zh", recent=C._history.last(rep.game_id + 1, AV.HIST_KEY))
    assert AV.opener(ZH_TEXT) in user


def test_ai_english_and_chosen_voice(http, usage):
    http.text = EN_TEXT
    vc = cast(ai_general(language="en", ai_azure_voice="en-US-AvaNeural"), usage)
    assert vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai"
    assert "en-US-AvaNeural" in http.of("tts")[0]["body"].decode("utf-8")
    # 选的声音和台词语言不一致 → 用这门语言的默认声音
    assert AV.voice_for(AV.settings(ai_general(ai_azure_voice="en-US-AvaNeural")), "zh") == "zh-CN-YunxiNeural"


def test_ai_works_without_a_system_voice(http, usage):
    vc = cast(ai_general(), usage, engine=FakeEngine(vs=[]))
    assert vc.status()["missing"] == [] and vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai"


def test_azure_too_long_speeds_up_once_then_falls_back(http, usage):
    long_text = "这一波团战打得非常精彩，" * 7 + "下把继续。"
    http.text = long_text
    vc = cast(ai_general(), usage)
    http.speed = 0.85                                       # 念得比估计慢：超过 20 秒 → 加快语速再合成一次
    assert vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai"
    assert len(http.of("tts")) == 2 and "prosody rate='+" in http.of("tts")[1]["body"].decode("utf-8")
    http.calls.clear()
    http.speed = 0.4                                         # 加快了也还超 → 这一局用经典版
    vc2 = cast(ai_general(), usage)                          # 加快了也还超 → 系统声音念 AI 台词（QA m7）
    assert vc2.run(win_rep()) == "ok" and vc2.last["ai"] == "ai_text" and vc2.last["text"] == long_text
    assert vc2.status()["ai"]["last_fallback"]["reason"] == "tts_too_long"


# ================================================================ 退回经典版
FAILS = [
    ("ds", 401, "text_http_401", "bad_key"),
    ("ds", 402, "text_http_402", "quota"),
    ("ds", 429, "text_http_429", "quota"),
    ("ds", 500, "text_http_500", "net"),
    ("ds", 400, "text_http_400", "bad_output"),
    ("ds", socket.timeout("t"), "text_timeout", "timeout"),
    ("ds", urllib.error.URLError(socket.timeout("t")), "text_timeout", "timeout"),
    ("ds", urllib.error.URLError(OSError("refused")), "text_net", "net"),
    ("ds", ConnectionResetError("reset"), "text_net", "net"),
    ("tts", 401, "tts_http_401", "bad_key"),
    ("tts", 429, "tts_http_429", "quota"),
    ("tts", 503, "tts_http_503", "net"),
    ("tts", 404, "tts_http_404", "bad_region"),
    ("tts", urllib.error.URLError(socket.gaierror("no host")), "tts_dns", "bad_region"),
    ("tts", TimeoutError("t"), "tts_timeout", "timeout"),
]


@pytest.mark.parametrize("side,fail,reason,code", FAILS)
def test_every_ai_failure_falls_back_to_classic(http, usage, side, fail, reason, code, caplog):
    caplog.set_level(logging.DEBUG)
    setattr(http, side, fail)
    rep = win_rep()
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok"                                               # 照样播：经典版
    last = vc.last
    if side == "tts":                                                        # AI 台词已经写好：系统声音念它（QA m7）
        assert last["ai"] == "ai_text" and last["ai_error"] == code and last["text"] == ZH_TEXT
    else:
        assert last["ai"] == "ai_fallback:" + reason and last["ai_error"] == code
        assert last["text"] == VS.build(rep, "zh")["text"]
    fb = vc.status()["ai"]["last_fallback"]
    assert fb["reason"] == reason and fb["error"] == code and fb.get("sys", False) == (side == "tts")
    assert DS_KEY not in caplog.text and AZ_KEY not in caplog.text            # key 永远不进日志


@pytest.mark.parametrize("raw,reason", [
    (b"not json", "text_bad_json"),
    (json.dumps({"choices": []}).encode(), "text_bad_json"),
])
def test_bad_json_falls_back(http, usage, raw, reason):
    http.ds_raw = raw
    vc = cast(ai_general(), usage)
    assert vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai_fallback:" + reason and vc.last["ai_error"] == "bad_output"


@pytest.mark.parametrize("text,reason", [
    ("## 全场最佳\n中路打得好！", "text_markdown"),
    ("- 中路很强\n- 下路很菜", "text_markdown"),
    ("", "text_empty"),
    ("这局中路评分最高，因为输出权重大。", "text_score_words"),
    ("Mid was great this game, nice job everyone.", "text_lang"),
    ("这把中路展现了统治级的实力，令人印象深刻。下路继续加油。", "text_ai_ese"),
    ("中路虽然死了好几次，但是伤害真的很高。下路就别说了。", "text_ai_ese"),
])
def test_bad_output_falls_back(http, usage, text, reason):
    http.text = text
    rep = win_rep()
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:" + reason
    assert vc.last["text"] == VS.build(rep, "zh")["text"]
    assert usage.day()["games"] == 1 and usage.day()["tok_in"] == 900       # 模型回了话就算花了钱


def test_bad_audio_falls_back(http, usage):
    http.wav = b"RIFF....garbage"
    vc = cast(ai_general(), usage)
    assert vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai_text"                     # 系统声音念 AI 台词（QA m7）
    assert vc.status()["ai"]["last_fallback"]["reason"] == "tts_bad_audio"


def test_fallback_without_zh_system_voice_picks_classic_language(http, usage):
    """Azure 配音时台词语言不看系统声音；退回经典版时按 2.1.2 的规则重新挑（没有中文声音 → 英文）。"""
    http.ds = 401
    eng = FakeEngine(vs=[tts.Voice("en1", "Zira", "en-US", "fake")])
    vc = cast(ai_general(), usage, engine=eng)
    assert vc.choose()[2] == "zh"
    rep = win_rep()
    assert vc.run(rep) == "ok" and vc.last["text"] == VS.build(rep, "en")["text"]


# ================================================================ 缺 key 的组合
def test_missing_deepseek_key_uses_pool_text_with_azure(http, usage):
    rep = win_rep()
    vc = cast(ai_general(ai_deepseek_key=""), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_voice"
    assert vc.last["text"] == VS.build(rep, "zh")["text"]
    assert http.of("text") == [] and len(http.of("tts")) == 1 and usage.day()["games"] == 1


def test_missing_azure_uses_system_voice_for_ai_text(http, usage):
    eng = FakeEngine()
    vc = cast(ai_general(ai_azure_region=""), usage, engine=eng)
    assert vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai_text" and vc.last["text"] == ZH_TEXT
    assert http.of("tts") == [] and eng.calls[-1][0] == ZH_TEXT


def test_both_keys_missing_is_classic_with_reason(http, usage):
    rep = win_rep()
    vc = cast(ai_general(ai_deepseek_key="", ai_azure_key=""), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:no_key" and vc.last["ai_error"] == "no_key"
    assert vc.last["text"] == VS.build(rep, "zh")["text"] and http.calls == []


# ================================================================ 每日上限 / 换日
def test_daily_cap(http, usage):
    usage.add("game")
    usage.add("game")
    vc = cast(ai_general(ai_daily_cap=2), usage)
    rep = win_rep()
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:cap" and vc.last["ai_error"] == "cap"
    assert http.calls == [] and vc.last["text"] == VS.build(rep, "zh")["text"]
    assert vc.status()["ai"]["used_today"] == 2 and vc.status()["ai"]["cap"] == 2
    vc0 = cast(ai_general(ai_daily_cap=0), usage)                             # 0 = 不限
    assert vc0.run(rep) == "ok" and vc0.last["ai"] == "ai" and usage.day()["games"] == 3


def test_preview_cap_is_separate(http, usage):
    for _ in range(AV.PREVIEW_CAP):
        usage.add("preview")
    assert usage.allowed("game", 30) and not usage.allowed("preview", 30)
    assert not usage.allowed("preview", 0)                                    # 不限的只是真实对局
    vc = cast(ai_general(), usage)
    assert vc.ai_test()["error"] == "cap" and http.calls == []
    assert vc.run(win_rep(), test=True) == "ok" and vc.last["ai"] == "ai_fallback:cap"     # 试播也算试听
    assert usage.day()["games"] == 0


def test_test_run_counts_as_preview(http, usage):
    vc = cast(ai_general(), usage)
    assert vc.run(V._SampleRep(vc.cfg), test=True) == "ok" and vc.last["ai"] == "ai"
    assert usage.day()["preview"] == 1 and usage.day()["games"] == 0
    assert len(http.of("text")) == 1                                          # 没有对局：写一句测试语


def test_day_rollover_and_pruning(tmp_path):
    day = Day("2026-12-16")
    u = AV.Usage(str(tmp_path / "ai_usage.json"), today=day)
    u.add("game", tok_in=10, tok_out=5, chars=30)
    u.add("", chars=20)
    assert u.day() == {"games": 1, "preview": 0, "tok_in": 10, "tok_out": 5, "chars": 50, "reports": 0}
    day.d = "2026-12-17"                                                      # 过了午夜：新的一天从 0 开始
    assert u.day()["games"] == 0 and u.allowed("game", 1)
    for i in range(10):
        day.d = f"2027-01-{i + 1:02d}"
        u.add("game")
    with open(u.path, encoding="utf-8") as f:
        data = json.load(f)
    assert len(data["days"]) == AV.KEEP_DAYS and "2026-12-16" not in data["days"]


def test_usage_survives_a_corrupt_file(tmp_path):
    p = tmp_path / "ai_usage.json"
    p.write_text("{oops", encoding="utf-8")
    u = AV.Usage(str(p), today=Day())
    assert u.day()["games"] == 0 and u.allowed("game", 1)
    u.add("game")
    assert u.day()["games"] == 1


def test_cost_estimate():
    assert AV.est_cny({"tok_in": 0, "tok_out": 0, "chars": 0}) == 0
    one = AV.est_cny({"tok_in": 1_000_000, "tok_out": 0, "chars": 0})
    assert one == round(AV.USD_PER_M_IN * AV.CNY_PER_USD, 2)
    assert AV.est_cny({"tok_in": 900, "tok_out": 120, "chars": 60}) > 0


# ================================================================ key 不外泄
def test_keys_never_in_status_or_bridge_results(http, usage, caplog):
    from seamstress import app as A
    caplog.set_level(logging.DEBUG)
    vc = cast({}, usage)
    pg = types.SimpleNamespace(last=None)
    http.ds = 401
    draft = {"general": ai_general()}
    outs = [A.voice_api(vc, pg, "voice_status", draft), A.voice_api(vc, pg, "voice_ai_voices", draft),
            A.voice_api(vc, pg, "voice_ai_test", draft)]
    http.voices = 401
    outs.append(A.voice_api(vc, pg, "voice_ai_voices", draft))
    blob = json.dumps(outs, ensure_ascii=False)
    assert DS_KEY not in blob and AZ_KEY not in blob
    assert "SECRET" not in blob and "SECRET" not in caplog.text
    assert AV.mask(DS_KEY) == "***ef" and AV.mask("") == "(none)" and AV.mask("short") == "***"


# ================================================================ 提示词：只带公开的东西，不带评分口径
SCALE_RE = re.compile(r"\d+\.\d|\b100\b|基线|baseline", re.I)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_prompt_has_no_scale_and_names_everyone(lang):
    weights = {f"{w:.2f}" for w in score8.LOBBY_W.values()} | {f"{score8.DISP_MIN}", f"{score8.DISP_MAX}"}
    for mode, rep in games():
        if VS.eligible(rep):
            continue
        system, user = AV.prompt(rep, lang)
        both = system + "\n" + user
        assert not VS.has_score_words(both), (mode, both)
        assert not SCALE_RE.search(both), (mode, both)
        assert not any(w in both for w in weights)
        for p in rep.players:                                                  # 内部分 / 显示分都不发
            if p.total:
                assert f"{float(p.total):.1f}" not in both
        rows = AV.facts(rep, lang)
        assert rows and all(r["call"] in user for r in rows)
        pos = [user.index(r["call"]) for r in rows]
        assert pos == sorted(pos)                                              # 先说排在前面的
        if mode == "aram":
            assert ("大乱斗" if lang == "zh" else "ARAM") in system
        if mode == "arena":
            assert ("斗魂" if lang == "zh" else "Arena") in system


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_prompt_persona_tone_examples_and_ban_list(lang):
    for mode, rep in games():
        if VS.eligible(rep):
            continue
        system, user = AV.prompt(rep, lang)
        assert AV.PERSONA[lang] in system
        for w in AV.AI_ESE_ZH[:AV.BAN_SHOWN["zh"]] if lang == "zh" else AV.AI_ESE_EN[:AV.BAN_SHOWN["en"]]:
            assert w in system, w
        shown = AV.style_examples(mode, lang, per=AV.STYLE_SHOWN)
        assert 7 <= len(shown) <= 9
        for _t, zh, en in shown:
            assert (zh if lang == "zh" else en) in system
            assert VS.mode_ok({"zh": zh, "en": en, "mode": "any"}, mode)
        if lang == "en":
            assert not re.search(r"[㐀-鿿]", system)                                  # 英文提示词里不夹中文例句
        else:
            assert " / They" not in system                                          # 中文语音只给中文例句
        # 每个人带自己的语气；不再写死"前三夸、后两个毒舌"（斗魂小队人数按数据）
        rows = AV.facts(rep, lang)
        key = "语气：" if lang == "zh" else "tone: "
        assert user.count(key) == len(rows)
        assert "前三" not in system and "first three" not in system and "last two" not in system
        for r in rows:
            assert r["tone"] in ("praise", "tease", "roast")
        if mode == "arena":
            assert ("说几个人" if lang == "zh" else "how many players") in system


def test_voice_tone_matches_the_report_comment_tone():
    from seamstress import ai_comments as AC
    for _mode, rep in games():
        if VS.eligible(rep):
            continue
        rows = AV.facts(rep, "zh")
        ps = C.eligible(rep)
        assert len(rows) == len(ps)
        for r, p in zip(rows, ps):
            assert r["tone"] == AC._tone(rep, p) == AV.tone_of(rep, p)


def test_clean_rejects_ai_ese():
    for bad, lang in [("中路这把发挥稳定，功不可没。", "zh"), ("总的来说，这把大家都辛苦了。", "zh"), ("大家下把加油。", "zh"),
                      ("Amazing game from mid.", "en"),
                      ("Great teamwork overall, keep it up!", "en"), ("A truly impressive performance from mid.", "en")]:
        with pytest.raises(AV.AIError) as e:
            AV.clean(bad, lang)
        assert e.value.detail == "text_ai_ese", bad
    assert AV.clean(ZH_TEXT, "zh") == ZH_TEXT and AV.clean(EN_TEXT, "en") == EN_TEXT


def test_prompt_team_line_only_on_bad_loss():
    rep = rift(3, win=False)
    rep.team_comment = {"zh": "全队梦游的一局。", "en": "A team-wide sleepwalk."}
    assert "全队都打得差" in AV.prompt(rep, "zh")[1] and "全队梦游的一局" in AV.prompt(rep, "zh")[1]
    rep.win = True
    assert "全队都打得差" not in AV.prompt(rep, "zh")[1]


# ================================================================ 输出检查
def test_clean_output():
    assert AV.clean("「" + ZH_TEXT + "」", "zh") == ZH_TEXT
    assert AV.clean("中路打得太好了🔥大家辛苦", "zh") == "中路打得太好了大家辛苦。"
    assert AV.clean(EN_TEXT, "en") == EN_TEXT
    assert AV.clean("`中路`打得**真好**。", "zh") == "中路打得真好。"                       # QA m6：加粗 / 代码记号去掉就行
    for bad, lang in [("## 标题\n中路很强。", "zh"), ("- 中路很强。", "zh"), ("中路[链接](http://x)很强。", "zh"),
                      ("Your score was high.", "en"), ("中路得分很高。", "zh"), ("   ", "zh"), ("中路 great。", "en"),
                      ("Nice game.", "zh")]:
        with pytest.raises(AV.AIError) as e:
            AV.clean(bad, lang)
        assert e.value.code == "bad_output", bad
    long = "第一句话说得很长很长很长很长很长很长很长很长。" * 8
    out = AV.clean(long, "zh")
    assert out.endswith("。") and VS.estimate(out, "zh") <= VS.MAX_S and long.startswith(out)
    with pytest.raises(AV.AIError):                                           # 一句就超、没法在句末截
        AV.clean("很长" * 200, "zh")


# ================================================================ 截止时刻（不靠真实计时）
def test_past_deadline_never_calls_the_network(http):
    s = AV.settings(ai_general())
    with pytest.raises(AV.AIError) as e:
        AV.deepseek_chat(s, "sys", "user", deadline=time.monotonic() - 1)
    assert e.value.code == "timeout" and http.calls == []
    with pytest.raises(AV.AIError) as e:
        AV.azure_tts(s, "你好", "zh-CN-YunxiNeural", deadline=time.monotonic() - 1)
    assert e.value.code == "timeout" and http.calls == []


def test_timeouts_are_capped_by_deadline(http):
    s = AV.settings(ai_general())
    AV.deepseek_chat(s, "sys", "user", deadline=time.monotonic() + 3600)
    assert http.calls[-1]["timeout"] <= AV.TEXT_TIMEOUT_S
    AV.deepseek_chat(s, "sys", "user", deadline=time.monotonic() + 3)
    assert http.calls[-1]["timeout"] <= 3


def test_run_passes_its_deadline_to_the_ai_path(http, usage, monkeypatch):
    seen = []
    orig = AV.ai_script

    def spy(rep, lang, s, budget_s=VS.TARGET_S, deadline=None, on_tokens=None):
        seen.append(deadline)
        return orig(rep, lang, s, budget_s, deadline, on_tokens)
    monkeypatch.setattr(AV, "ai_script", spy)
    t0 = time.monotonic()
    vc = cast(ai_general(), usage)
    assert vc.run(win_rep()) == "ok"
    assert seen and seen[0] is not None and seen[0] <= time.monotonic() + V.DEADLINE_S and seen[0] >= t0


# ================================================================ 设置页接口
def test_bridge_voices_and_test(http, usage, monkeypatch):
    from seamstress import app as A
    played = []
    monkeypatch.setattr(tts, "play_local", lambda pcm: played.append(len(pcm)) or True)
    assert {"voice_ai_voices", "voice_ai_test"} <= set(A.VOICE_APIS)
    vc = cast({}, usage)
    pg = types.SimpleNamespace(last=None)
    r = A.voice_api(vc, pg, "voice_ai_voices", {"general": ai_general()})
    assert r["ok"] and r["error"] == "" and [v["id"] for v in r["voices"]][:2] == ["zh-CN-YunxiNeural", "zh-CN-XiaoxiaoNeural"]
    assert all(set(v) == {"id", "name", "lang", "gender"} for v in r["voices"])
    assert "ja-JP-NanamiNeural" not in {v["id"] for v in r["voices"]}
    assert A.voice_api(vc, pg, "voice_ai_voices", {"general": ai_general(ai_azure_key="")})["error"] == "no_key"
    http.voices = 401
    assert A.voice_api(vc, pg, "voice_ai_voices", {"general": ai_general()})["error"] == "bad_key"
    t = A.voice_api(vc, pg, "voice_ai_test", {"general": ai_general()})
    assert t["ok"] and t["text"] == ZH_TEXT and t["voice"] == "zh-CN-YunxiNeural" and t["seconds"] > 0 and played
    assert usage.day()["preview"] == 1 and usage.day()["games"] == 0
    assert A.voice_api(vc, pg, "voice_ai_test", {"general": ai_general(ai_deepseek_key="", ai_azure_key="")})["error"] == "no_key"
    http.ds = 402
    assert A.voice_api(vc, pg, "voice_ai_test", {"general": ai_general()})["error"] == "quota"
    http.ds = 200
    pg.last = win_rep()                                                         # 有能播的最近一局：写这一局
    t = A.voice_api(vc, pg, "voice_ai_test", {"general": ai_general()})
    assert t["ok"]
    assert "我们这一队" in json.loads(http.of("text")[-1]["body"])["messages"][1]["content"]
    st = A.voice_api(vc, pg, "voice_status", {"general": ai_general()})
    assert set(st["ai"]) >= {"mode", "text_ready", "tts_ready", "cap", "used_today", "preview_used_today", "est_cny_today",
                             "voice", "last_fallback"}
    assert st["ai"]["mode"] == "ai" and st["ai"]["preview_used_today"] == 2     # DeepSeek 拒绝（402）的那次没花钱、不算


def test_preview_in_ai_mode_uses_ai_path(http, usage, monkeypatch):
    monkeypatch.setattr(tts, "play_local", lambda pcm: True)
    vc = cast(ai_general(), usage)
    r = vc.preview(win_rep())
    assert r["ok"] and r["ai"] == "ai" and r["text"] == ZH_TEXT and r["voice"] == "zh-CN-YunxiNeural"
    assert usage.day()["preview"] == 1 and usage.day()["games"] == 0
    r = vc.preview(None)                                                       # 没有对局：DeepSeek 写一句测试语
    assert r["ok"] and r["text"] == ZH_TEXT and len(http.of("text")) == 2
    r = cast(ai_general(ai_deepseek_key=""), usage).preview(None)             # 只有 Azure：念示例句
    assert r["ok"] and r["text"] == V.SAMPLE["zh"] and r["voice"] == "zh-CN-YunxiNeural" and r["ai"] == "ai_voice"
    r = cast({}, usage).preview(None)                                          # 经典版：和以前一样
    assert r["ok"] and "ai" not in r and r["voice"] == "Huihui"


# ================================================================ 评审修复轮：一口气的解说，不是点名册
FLOW_ZH = ("输得不冤。星妈奶了一整局，奶不过对面；洛每次先冲进去，回头一看没人。烬伤害打了，人头全归别人。"
           "最离谱的是劫，零助攻，单机版。石头人死了十次，碎成沙了。")


def test_voice_request_temperature(http, usage):
    http.text = ZH_TEXT
    vc = cast(ai_general(), usage)
    assert vc.run(rift(5, win=True)) == "ok"
    body = json.loads(http.of("text")[0]["body"])
    assert body["temperature"] == AV.TEMPERATURE == 1.3 and "response_format" not in body          # 评审第 2 轮：先 1.3


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_voice_prompt_is_one_flowing_bit(lang):
    for mode, rep in games():
        if VS.eligible(rep):
            continue
        system, user = AV.prompt(rep, lang)
        assert AV.flow(lang, rep.game_id) in system and AV.FLOW_BAD[lang] in system
        assert sum(x in system for x in AV.FLOW_EXAMPLE[lang]) == 1                  # 每局只给一套
        if lang == "zh":
            for w in ("不是点名", "每个人至少提到一次", "包袱", "别原样念", "最离谱的是"):
                assert w in system, w
            assert "每人就一句" not in system and "十个字上下" not in system
        else:
            for w in ("not reading a roll call", "Each player needs one mention", "punchline", "riff on it"):
                assert w in system, w
            assert "one short line per player" not in system
        for p in C.eligible(rep):                                                     # 称呼变短：不再给"某某的某某"
            if VS.who(p, lang) != VS.champ_spoken(p.champion, lang, getattr(p, "champion_id", 0) or 0):
                assert VS.who(p, lang) not in user
        for r in AV.facts(rep, lang):
            assert len(r["call"]) <= VS.NAME_MAX["zh" if lang == "zh" else "en"] or r["call"] == r["champ"]
            if r["line"]:
                assert r["line"] in user and (f"卡片：{r['line']}" in user if lang == "zh" else f"card: {r['line']}" in user)
        assert ("别原样念" in system) if lang == "zh" else ("don't read it out" in system)


def test_rollcall_is_rejected_and_flow_passes(monkeypatch):
    monkeypatch.setattr(AV, "flow_copied", lambda *a: 0)    # 这里只测其他检查；示范本身当然"照抄了示范"
    names = ["老王", "索拉卡", "小鱼", "洛", "大饼", "烬", "豆豆", "劫", "阿杰", "墨菲特"]
    roll = "输了。老王的索拉卡奶不住。小鱼的洛没人跟。大饼的烬零杀。豆豆的劫单机。阿杰的墨菲特碎了。"
    with pytest.raises(AV.AIError) as e:
        AV.clean(roll, "zh", names=names)
    assert e.value.detail == "text_rollcall"
    assert AV.clean(FLOW_ZH, "zh", names=names) == FLOW_ZH
    en_roll = "We lost. AOD on Soraka healed. Rakan went in. Jhin had zero kills. Zed had zero assists. Malphite died."
    with pytest.raises(AV.AIError):
        AV.clean(en_roll, "en", names=["AOD", "Soraka", "Rakan", "Jhin", "Zed", "Malphite"])
    assert AV.clean(EN_TEXT, "en", names=["AOD", "Soraka"]) == EN_TEXT                # 没名字起句：照过


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_flow_examples_pass_the_checks_themselves(lang, monkeypatch):
    """示范不能教模型写出会被拦下的东西：每一套都要过 clean（含点名册检查），英文英雄名起句不超过 2 句，没有固定口头禅。"""
    monkeypatch.setattr(AV, "flow_copied", lambda *a: 0)    # 这里只测其他检查；示范本身当然"照抄了示范"
    assert len(AV.FLOW_EXAMPLE[lang]) == 2
    for ex, names in zip(AV.FLOW_EXAMPLE[lang], AV.FLOW_NAMES[lang]):
        body = ex.split("\n")[1]
        assert AV.clean(body, lang, names=names) == body
        for prof in ("sr", "aram", "arena"):
            assert VS.mode_ok({"zh": body, "en": body, "mode": "any"}, prof), prof
        sents = [m.group(0).strip() for m in AV._SENT_RE[lang].finditer(body)]
        starts = sum(1 for x in sents if any(x.startswith(n) for n in names))
        assert not AV.rollcall(body, lang, names)
        assert (starts + 1) / (len(sents) + 1) < AV.ROLLCALL_SHARE                    # 模型照着写、再加一句英雄名起句也过得去
        if lang == "en":
            assert starts <= 2 and len(sents) >= 6, (starts, sents)
        for w in ("散会", "某某", "的劫", "的石头人"):
            assert w not in body
    roll = AV.FLOW_BAD[lang].split("：" if lang == "zh" else "): ", 1)[1].strip()
    names = ("老王", "索拉卡", "小鱼", "洛", "大饼", "烬", "豆豆", "劫", "阿杰", "墨菲特") if lang == "zh" else \
        ("AOD", "Soraka", "Rakan", "Jhin", "Zed", "Malphite")
    assert AV.rollcall(roll, lang, names)                                            # 反例确实是点名册


def test_flow_example_rotates_by_game():
    picks = {AV.flow("zh", f"NA1_{i}") for i in range(20)}
    assert len(picks) == 2 and AV.flow("zh", "NA1_7") == AV.flow("zh", "NA1_7")


def test_parroting_the_card_is_rejected(monkeypatch):
    monkeypatch.setattr(AV, "flow_copied", lambda *a: 0)    # 这里只测其他检查；示范本身当然"照抄了示范"
    card = ["劫零助攻，桥上单机玩得挺开心。", "石头人死了十次，碎成沙了。", "星妈奶到最后。"]
    parrot = "输了。劫零助攻，桥上单机玩得挺开心。石头人死了十次，碎成沙了。就这样。"
    with pytest.raises(AV.AIError) as e:
        AV.clean(parrot, "zh", card=card)
    assert e.value.detail == "text_parrot"
    assert AV.clean(FLOW_ZH, "zh", card=card) == FLOW_ZH                             # 接着梗说、不原样念：照过
    one = "输了。劫零助攻，桥上单机玩得挺开心。别的不说了。"
    assert AV.clean(one, "zh", card=card) == one                                      # 只撞一句：不算


def test_ai_script_feeds_card_and_names_to_the_checks(http, usage):
    rep = rift(5, win=False)
    rows = AV.facts(rep, "zh")
    lines = [r["line"] for r in rows if len(r["line"]) >= 5][:2]
    if len(lines) < 2:
        pytest.skip("not enough card lines")
    http.text = "输了。" + "".join(VS._ensure_end(x, "zh") for x in lines) + "散会。"
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:text_parrot"


def test_arena_count_guard_ignores_stat_counts():
    """斗魂不许写人数，但"死了五次 / 五个人头 / five deaths"是数据，不是人数（中档模型常这么写，以前整段被当成人数退回）。"""
    for ok in ("Died five times. As a backpack.", "Five deaths, two kills.", "Lulu died five times."):
        assert not VS.ARENA_COUNT_EN.search(ok), ok
    for bad in ("The two of you carried.", "A duo that never fought.", "Three players, one brain."):
        assert VS.ARENA_COUNT_EN.search(bad), bad
    assert not VS.ARENA_COUNT_ZH.search("拿了五个人头") and VS.ARENA_COUNT_ZH.search("你们两个人打得不错")


def test_voice_script_copying_the_examples_is_rejected_but_one_shared_phrase_is_fine():
    """语音示范被整段搬（换几个名字也算）→ text_copied；和示范撞一个普通短语不拦。"""
    import pytest
    from seamstress import ai_voice as A
    for lg in ("zh", "en"):
        for ex in A.FLOW_EXAMPLE[lg]:
            assert A.flow_copied(ex.split("\n", 1)[1], lg) >= 2
    assert A.flow_copied("赢得轻松。盖伦一次没死，金克丝收人头，璐璐的盾全队都吃到了。最惨的是瞎子，七次白给。", "zh") == 0
    assert A.flow_copied("Clean win. Garen never died, and Jinx kept picking up kills. Lee Sin though, seven deaths.", "en") <= 1
    near = "Easy one, and Garen's fists did most of it: one death. Jinx trailed, picking up kills. Nobody's getting off this bus."
    with pytest.raises(A.AIError) as e:
        A.clean(near, "en")
    assert e.value.detail == "text_copied"


def test_voice_copy_check_ignores_phrases_that_only_name_the_same_champion():
    """这局正好有石头人 / 星妈：正常说他们的稿子不能因为示范里也有这俩英雄就被整段退回。"""
    from seamstress import ai_voice as A
    assert A.flow_copied("赢了。石头人死了三次，星妈奶了一整局，瞎子一直在野区转。", "zh") == 0
    assert A.flow_copied("Malphite took ten deaths and Soraka healed all game; we still won.", "en") <= 1


def test_ai_script_checks_the_numbers_against_this_game(http, usage):
    """线上那条路（ai_script）要把这局的 K/D/A 交给 clean 核对：评测自己调 clean，接线断了评测看不出来。"""
    rep = rift(5, win=False)
    rows = AV.facts(rep, "zh")
    r = next((x for x in rows if x.get("call")), None)
    if r is None:
        pytest.skip("no named player")
    tail = "这局输得不冤，大家回去练练团战。散会。"
    http.text = f"输了。{r['call']}拿了{int(r['k']) + 7}个人头，还是没救回来。" + tail
    vc = cast(ai_general(), usage)
    assert vc.run(rep) == "ok" and vc.last["ai"] == "ai_fallback:text_numbers"
    http.text = f"输了。{r['call']}拿了{int(r['k']) + 7 - 7}个人头，还是没救回来。" + tail
    vc = cast(ai_general(), usage)
    vc.run(rep)
    assert vc.last["ai"] != "ai_fallback:text_numbers"


def test_settings_status_says_when_the_saved_voice_was_replaced(usage):
    """存档里是白名单外的声音 → 设置页状态带 voice_replaced（设置页靠它显示「已换成默认声音」）。"""
    assert cast(ai_general(ai_azure_voice="zh-CN-XiaoshuangNeural"), usage).ai_status()["voice_replaced"] is True
    assert cast(ai_general(ai_azure_voice="zh-CN-YunjianNeural"), usage).ai_status()["voice_replaced"] is False


def test_billable_chars_counts_chinese_characters_twice():
    """Azure 账单：汉字一个算 2 个计费字符，其余（字母、数字、标点、空格）算 1 个（PM 01-01：以前按 len 记，中文少记一半）。"""
    assert AV.billable_chars("") == 0 and AV.billable_chars(None) == 0
    assert AV.billable_chars("Hi, Jinx!") == 9
    assert AV.billable_chars("锤哥十八个助攻。") == 7 * 2 + 1
    assert AV.billable_chars("AOD 的 Jinx。") == 3 + 1 + 2 + 1 + 4 + 1
    assert AV.billable_chars(ZH_TEXT) > len(ZH_TEXT)
    # 扩展 A、兼容汉字（U+F900「豈」，写成转义免得编辑器归一化成基本区）、扩展 B、日文汉字：都是 2 个
    for ch in ("\u3400", "\uf900", "\ufa0e", "\U00020000", "漢"):
        assert AV.billable_chars(ch) == 2, hex(ord(ch))
    for ch in ("あ", "ア", "한", "。", "，", "Ａ", "〇"):    # 假名、韩文、全角标点、全角字母：1 个
        assert AV.billable_chars(ch) == 1, ch


def test_ai_clip_reports_billable_chars_for_each_synthesis(monkeypatch):
    """ai_clip 每合成一次就按计费字符记一次：念超时长加快语速重念的那次也算（Azure 两次都收钱）。"""
    import types
    seen, calls = [], []
    monkeypatch.setattr(AV, "azure_tts", lambda s, text, vid, deadline=None, rate="": calls.append(rate) or b"wav")
    monkeypatch.setattr(AV.tts, "to_pcm48", lambda wav, vol: b"pcm")
    secs = iter([AV.VS.MAX_S + 5, AV.VS.MAX_S - 1])
    monkeypatch.setattr(AV.tts, "pcm_seconds", lambda pcm: next(secs) + AV.tts.LEAD_S + AV.tts.TAIL_S)
    s = AV.settings({"ai_azure_key": "k" * 32, "ai_azure_region": "eastus"})
    AV.ai_clip("锤哥十八个助攻。", "zh", s, on_chars=seen.append)
    rate = calls[1]
    assert len(calls) == 2 and rate.startswith("+")
    # 第二次加速重念：<prosody rate='…'> 和 </prosody> 也计费（除了 <speak>、<voice>，SSML 标记都算）
    assert seen == [15, 15 + len(f"<prosody rate='{rate}'>") + len("</prosody>")]


def test_billable_tts_counts_escapes_and_prosody_but_not_speak_or_voice():
    assert AV.billable_tts("A&B") == len("A&amp;B")
    assert AV.billable_tts("锤哥", "+20%") == 4 + len("<prosody rate='+20%'>") + len("</prosody>")
    whole = AV.ssml("锤哥", "zh-CN-YunxiNeural")
    assert AV.billable_tts("锤哥") == 4 < AV.billable_chars(whole)      # <speak>、<voice> 不算
