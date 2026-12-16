"""R214：设置 › 战报 › 语音播报 › 播报版本（经典 / AI 版）。

经典版：AI 字段全部隐藏，原有的行一行不少；AI 版：密钥是密码框（可显示）、声音列表来自 voice_ai_voices、
用量行来自 status()["ai"]、错误短码映射成短句。接口全部是桩（不联网）。
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

ZH = {"id": "zh1", "name": "Microsoft Huihui Desktop", "lang": "zh-CN", "engine": "sapi"}
VOICES = {"ok": True, "data": {"ok": True, "error": "", "voices": [
    {"id": "zh-CN-YunxiNeural", "name": "Yunxi", "lang": "zh-CN", "gender": "Male"},
    {"id": "zh-CN-XiaoxiaoNeural", "name": "Xiaoxiao", "lang": "zh-CN", "gender": "Female"},
    {"id": "zh-CN-YunjianNeural", "name": "Yunjian", "lang": "zh-CN", "gender": "Male"},
    {"id": "en-US-AndrewNeural", "name": "Andrew", "lang": "en-US", "gender": "Male"}]}}
CLASSIC_LABELS = {"zh": ["赛后语音播报", "状态", "你的 Discord 用户 ID", "什么时候播", "播报语言", "声音", "音量", "试听 · 现在试播"]}


def status(a):
    g = (a or {}).get("general") or {}
    return {"ok": True, "data": {"on": True, "ready": True, "missing": [], "deps": {}, "engine": "sapi", "voices": [ZH], "voice": ZH,
                                 "lang": "zh", "lang_note": "", "no_zh": False, "user": "234567890123456789", "invite_perms": 3197952,
                                 "last": {}, "running": False,
                                 "ai": {"mode": g.get("voice_engine_mode", "classic"), "text_ready": bool(g.get("ai_deepseek_key")),
                                        "tts_ready": bool(g.get("ai_azure_key") and g.get("ai_azure_region")), "cap": g.get("ai_daily_cap", 30),
                                        "used_today": 7, "preview_used_today": 2, "est_cny_today": 0.4213, "voice": "zh-CN-YunxiNeural",
                                        "last_fallback": ""}}}


env = TS.env


def open_voice(env, lang="zh", mode="classic", **stub):
    st = {"voice_status": status, "voice_ai_voices": VOICES, "discord_bot_links": {"ok": True, "data": {}}}
    st.update(stub)
    P = TS.page(env, w=1100, h=760, lang=lang, **st)
    P.S["general"].update(voice_enabled=True, discord_mode="bot", discord_bot_token="x" * 30, voice_engine_mode=mode,
                          ai_deepseek_key="sk-test", ai_azure_key="azkey", ai_azure_region="eastasia", ai_daily_cap=30)
    TS.open_sec(P, "report")
    P.p.wait_for_selector(".vc-seg", state="attached", timeout=5000)
    P.p.wait_for_function("() => document.querySelector('.vc-perms').textContent.length > 0")
    return P


VIS = """() => { const c = document.querySelector('.vc-seg').closest('.scard');
  return {labels: [...c.querySelectorAll(':scope > .fr')].filter(r => !r.hidden).map(r => r.querySelector('.lb b').textContent),
          ai: [...c.querySelectorAll('.fr.vc-ai')].map(r => r.getClientRects().length > 0),
          checked: [...document.querySelectorAll('.vc-seg [role=radio]')].map(b => b.dataset.m + ':' + b.getAttribute('aria-checked')),
          use: (c.querySelector('.vc-ai-use') || {}).textContent || ''}; }"""


def test_classic_hides_ai_fields_and_keeps_every_classic_row(env):
    P = open_voice(env)
    v = P.js(VIS)
    assert v["checked"] == ["classic:true", "ai:false"]
    assert v["ai"] and not any(v["ai"])
    assert [x for x in v["labels"] if x != "播报版本"] == CLASSIC_LABELS["zh"]
    assert v["use"] == ""
    assert "voice_ai_voices" not in TS.names(P)
    P.close()


def test_ai_mode_fields_keys_voices_and_usage(env):
    P = open_voice(env)
    P.p.click(".vc-seg [data-m=ai]")
    P.p.wait_for_function("() => document.querySelector('.vc-ai-use').textContent.length > 0")
    P.p.wait_for_function("() => [...document.querySelectorAll('.vc-ai select option')].some(o => o.value === 'zh-CN-YunjianNeural')")
    v = P.js(VIS)
    assert v["checked"] == ["classic:false", "ai:true"] and all(v["ai"])
    assert "7/30" in v["use"] and "¥0.42" in v["use"]
    # 声音列表来自 voice_ai_voices，按播报语言筛选；草稿里带着 AI 设置键
    opts = P.js("() => [...document.querySelectorAll('.vc-ai select option')].map(o => o.value)")
    assert "en-US-AndrewNeural" not in opts and opts[0] == "zh-CN-YunxiNeural"
    call = [a for n, a in P.calls if n == "voice_ai_voices"][-1]["general"]
    assert call["voice_engine_mode"] == "ai" and call["ai_azure_key"] == "azkey" and call["ai_azure_region"] == "eastasia"
    # 密钥是密码框，可切换显示
    assert P.js("() => [...document.querySelectorAll('.vc-key input')].map(i => i.type)") == ["password", "password"]
    P.p.click(".vc-key .vc-eye >> nth=0")
    assert P.js("() => [document.querySelector('.vc-key input').type, document.querySelector('.vc-eye').getAttribute('aria-pressed')]") == ["text", "true"]
    # 切回经典：AI 字段再次隐藏
    P.p.click(".vc-seg [data-m=classic]")
    assert not any(P.js(VIS)["ai"])
    P.close()


def test_ai_mode_order_and_copy(env):
    """QA m9 / m10：AI 那几行在音量下面、试听上面；系统声音改叫备用声音；说明不再写"不收费"；状态行报 Azure 的声音。"""
    P = open_voice(env, mode="ai")
    P.p.wait_for_function("() => document.querySelector('.vc-ai-use').textContent.length > 0")
    labels = P.js(VIS)["labels"]
    assert labels.index("音量") < labels.index("DeepSeek API Key") < labels.index("试听 · 现在试播")
    assert labels.index("你的 Discord 用户 ID") < labels.index("DeepSeek API Key")
    assert "备用声音（AI 出错时）" in labels and "声音" not in labels
    c = P.js("() => document.querySelector('.vc-seg').closest('.scard').textContent")
    assert "不收费" not in c and "Huihui" not in P.js("() => document.querySelector('.scard .status').textContent")
    P.p.click(".vc-seg [data-m=classic]")
    labels = P.js(VIS)["labels"]
    assert "声音" in labels and "不收费" in P.js("() => document.querySelector('.vc-seg').closest('.scard').textContent")
    P.close()


@pytest.mark.parametrize("code,want", [("bad_key", "密钥无效"), ("cap", "今天已到上限"), ("quota", "额度用完"), ("weird", "AI 出错")])
def test_ai_test_errors_map_to_short_messages(env, code, want):
    P = open_voice(env, mode="ai", voice_ai_test={"ok": True, "data": {"ok": False, "error": code}})
    P.p.click(".vc-ai .btn:not(.vc-eye)")
    P.p.wait_for_function("() => [...document.querySelectorAll('.vc-ai .vc-res')].some(e => e.textContent.includes('：'))")
    assert want in P.js("() => document.querySelector('.vc-ai .vc-res').textContent")
    P.close()


def test_ai_voices_error_shows_note_and_keeps_defaults(env):
    P = open_voice(env, mode="ai", voice_ai_voices={"ok": True, "data": {"ok": False, "voices": [], "error": "bad_region"}})
    P.p.wait_for_function("() => document.querySelector('.vc-ai-vnote').textContent.length > 0")
    assert "区域不对" in P.js("() => document.querySelector('.vc-ai-vnote').textContent")
    assert P.js("() => [...document.querySelectorAll('.vc-ai select option')].map(o => o.value)") == ["zh-CN-YunxiNeural", "zh-CN-XiaoxiaoNeural"]
    P.close()
