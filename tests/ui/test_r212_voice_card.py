"""R212 fix：设置 › 战报 › 语音播报 卡片。S7："没有中文语音"的提示只在本来要念中文时出现；邀请链接的权限值和代码一致。"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
from seamstress import voice as V  # noqa: E402

ZH = {"id": "zh1", "name": "Microsoft Huihui Desktop", "lang": "zh-CN", "engine": "sapi"}
EN = {"id": "en1", "name": "Microsoft Zira Desktop", "lang": "en-US", "engine": "sapi"}


def status(lang, lang_note, no_zh=True):
    return {"ok": True, "data": {"on": True, "ready": True, "missing": [], "deps": {"discord": True, "nacl": True, "davey": True, "opus": True},
                                 "engine": "sapi", "voices": [EN] if no_zh else [ZH, EN], "voice": EN if lang == "en" else ZH,
                                 "lang": lang, "lang_note": lang_note, "no_zh": no_zh, "user": "234567890123456789",
                                 "invite_perms": V.INVITE_PERMS, "last": {}, "running": False}}


env = TS.env


@pytest.mark.parametrize("ui,lang,note,shown", [
    ("zh", "en", "no_zh", True),          # 中文界面、自动 → 没有中文声音才改英文：提示
    ("en", "en", "", False),              # 英文界面本来就念英文：机器上没有中文声音也不提示
    ("ja", "en", "", False),
    ("zh", "zh", "", False),
])
def test_no_zh_note_only_when_chinese_was_wanted(env, ui, lang, note, shown):
    P = TS.page(env, w=1100, h=720, lang=ui, voice_status=status(lang, note))
    P.S["general"].update(voice_enabled=True, discord_mode="bot", discord_bot_token="x" * 30)
    TS.open_sec(P, "report")
    P.p.wait_for_selector(".vc-perms", state="attached", timeout=5000)
    P.p.wait_for_function("() => document.querySelector('.vc-perms').textContent.length > 0")
    got = P.js("() => ({note: document.querySelector('.vc-note').textContent, perms: document.querySelector('.vc-perms').textContent})")
    assert bool(got["note"]) is shown, got
    assert str(V.INVITE_PERMS) in got["perms"]
    assert not P.errs
    P.close()
