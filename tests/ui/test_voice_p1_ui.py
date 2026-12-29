"""2026-12-28 语音播报第一阶段：连上官方机器人时，只替用户打开一次「每局结束后发送战报到 Discord」，说一句，并把开关拨过去。"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
import test_flow_fix3_ui as X  # noqa: E402
import test_shell as TS  # noqa: E402
from ui_wait import quiet  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

DONE = {"ok": True, "data": {"ok": True, "key": "k" * 32, "guild_id": "g1", "guild_name": "Friday Squad",
                             "channels": F.GUILDS[0]["channels"], "system_channel_id": "c3"}}


def _link(env, **general):
    P = F.page(env, general=dict({"discord_mode": "official", "discord_report": False}, **general), discord_official_poll=DONE)
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_selector("#setbody .fx-notthis", timeout=5000)
    return P


def _switch_on(P):
    return P.js("""() => { const r = [...document.querySelectorAll('#setbody .fr')].find(x => x.textContent.includes('每局结束后发送战报到 Discord'));
                          const i = r && r.querySelector('input[type=checkbox]'); return i ? i.checked : null; }""")


def test_linking_turns_reports_on_once_and_says_so(env):
    P = _link(env)
    assert X.wait_patch(P, "general.discord_report", True) and X.wait_patch(P, "general.discord_report_auto", True)
    assert "已帮你打开「每局结束后发送战报到 Discord」" in X.txt(P, "#setbody .fx-offbox")
    assert _switch_on(P) is True
    P.close()


def test_already_on_is_not_touched(env):
    P = _link(env, discord_report=True)
    quiet(P.p, 300, "本来就开着：不该再发 settings_patch 去开")
    assert not [a for a in X.calls(P, "settings_patch") if a["path"] in ("general.discord_report", "general.discord_report_auto")]
    assert "已帮你打开" not in X.txt(P, "#setbody .fx-offbox")
    P.close()


def test_user_who_turned_it_off_before_is_left_alone(env):
    P = _link(env, discord_report_auto=True)
    quiet(P.p, 300, "用户以前自己关过：不该再发 settings_patch 去开")
    assert not [a for a in X.calls(P, "settings_patch") if a["path"] == "general.discord_report"]
    assert "已帮你打开" not in X.txt(P, "#setbody .fx-offbox")
    P.close()
