"""设置 › 战报 › 战报内容："短评由 AI 来写"（report_ai_comments）。默认关；打开才显示 DeepSeek 密钥框；没有密钥时说明会用内置句子；
密钥和 AI 语音那一格是同一个 ai_deepseek_key（两格同步）。"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env


def patches(P, path):
    out = []
    for _ in range(50):
        out = [a["value"] for n, a in P.calls if n == "settings_patch" and a["path"] == path]
        if out:
            return out
        P.p.wait_for_timeout(100)
    return out


def test_toggle_shows_key_row_and_saves(env):
    P = F.page(env)
    TS.open_sec(P, "report")
    assert P.js("() => !!document.querySelector('#dc-ai-gen')")
    assert P.js("() => !document.querySelector('#dc-ai-gen input').checked")
    assert P.js("() => document.querySelector('#setbody .dc-ai-key').hidden")
    P.p.click("#dc-ai-gen .sw")
    assert P.js("() => !document.querySelector('#setbody .dc-ai-key').hidden")
    assert P.js("() => document.querySelector('#setbody .dc-ai-key .vc-ai-st').textContent.length > 0")   # 还没有密钥
    assert patches(P, "general.report_ai_comments") == [True]
    P.p.fill("#setbody .dc-ai-key input", "sk-test-0123456789")
    assert P.js("() => document.querySelector('#setbody .dc-ai-key .vc-ai-st').textContent") == ""
    assert patches(P, "general.ai_deepseek_key")[-1] == "sk-test-0123456789"
    assert not P.errs
    P.close()


def test_key_boxes_stay_in_sync_with_voice_card(env):
    P = F.page(env, general={"discord_mode": "bot", "voice_engine_mode": "ai", "report_ai_comments": True})
    TS.open_sec(P, "report")
    assert P.js("() => document.querySelectorAll('#setbody input.ds-key').length") == 2
    P.p.fill("#setbody .dc-ai-key input", "sk-sync-0123456789")
    assert P.js("() => [...document.querySelectorAll('#setbody input.ds-key')].map(i => i.value)") == ["sk-sync-0123456789"] * 2
    assert not P.errs
    P.close()


def _text(P, sel):
    for _ in range(30):
        s = P.js(f"() => (document.querySelector('#setbody .dc-ai-key {sel}') || {{}}).textContent || ''")
        if s:
            return s
        P.p.wait_for_timeout(100)
    return ""


def test_last_game_reason_and_try_once(env):
    P = F.page(env, general={"report_ai_comments": True, "ai_deepseek_key": "sk-test-0123456789"},
               ai_comments_last={"ok": True, "data": {"ok": True, "code": "fallback:text_http_401", "n": 0, "of": 5, "why": "bad_key"}},
               ai_comments_test={"ok": True, "data": {"ok": True, "code": "partial", "n": 4, "of": 5, "zh": "团战进场时机太准了", "en": "x", "error": ""}})
    TS.open_sec(P, "report")
    assert "密钥无效" in _text(P, ".vc-last")
    P.p.click("#setbody .dc-ai-key .btn")
    s = _text(P, ".vc-res")
    for _ in range(30):
        if "4/5" in s:
            break
        P.p.wait_for_timeout(100)
        s = _text(P, ".vc-res")
    assert "4/5" in s and "团战进场时机太准了" in s
    assert not P.errs
    P.close()


def test_try_once_without_a_game_says_so(env):
    P = F.page(env, general={"report_ai_comments": True, "ai_deepseek_key": "sk-test-0123456789"},
               ai_comments_last={"ok": True, "data": {"ok": True}},
               ai_comments_test={"ok": True, "data": {"ok": False, "error": "no_game"}})
    TS.open_sec(P, "report")
    assert P.js("() => document.querySelector('#setbody .dc-ai-key .vc-last').textContent") == ""
    P.p.click("#setbody .dc-ai-key .btn")
    for _ in range(30):
        if "打完一局" in _text(P, ".vc-res"):
            break
        P.p.wait_for_timeout(100)
    assert "打完一局" in _text(P, ".vc-res")
    assert not P.errs
    P.close()
