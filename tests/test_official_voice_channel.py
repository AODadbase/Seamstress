"""George 2026-12-19：官方机器人「我所在的语音频道」（客户端一侧）：设置键、bundle 带 voice_first / voice_user_id、
回执里实际发到的频道用于之后的编辑 / 补图、用官方应用 id 向本机 Discord 认人。中转一侧见 relay_official_test.mjs。"""
import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import OFFICIAL_APP_ID, FakeHttpRelay, state_of  # noqa: E402

from seamstress import config as config_mod  # noqa: E402
from seamstress import discord_bot as D  # noqa: E402

OFFICIAL = "https://relay.example.workers.dev"
GUILD = "111122223333444455"
CH, VC = "234567890123456789", "234567890123456711"
ME = "123456789012345678"


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", OFFICIAL + "/")
    r = FakeHttpRelay(OFFICIAL, guilds={GUILD: {"name": "Tea", "channels": [{"id": CH, "name": "general"}]}})
    for name in ("request", "get", "post"):
        monkeypatch.setattr(requests, name, getattr(r, name))
    return r


def g_of(relay, **kw):
    key = relay.authorize(state_of("0" * 64), GUILD)
    return dict({"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH,
                 "discord_official_guild_id": GUILD}, **kw)


def test_setting_key_is_cleaned_and_kept_with_the_bot_settings():
    assert config_mod.DEFAULT_GENERAL["discord_official_voice_first"] is False
    assert "discord_official_voice_first" in config_mod.SETTINGS_GENERAL_KEYS
    assert config_mod._clean_general("discord_official_voice_first", 1) is True
    assert config_mod._clean_general("discord_official_voice_first", "") is False
    from seamstress import presets
    assert "discord_official_voice_first" in presets.EXCLUDE


def test_voice_target_only_for_official_with_a_snowflake():
    base = {"discord_mode": "official", "discord_official_voice_first": True, "voice_user_id": ME}
    assert D.voice_target(base) == ME
    assert D.voice_target(dict(base, discord_official_voice_first=False)) == ""
    assert D.voice_target(dict(base, discord_mode="bot")) == ""
    for bad in ("", "abc", "1" * 30, "12 34"):
        assert D.voice_target(dict(base, voice_user_id=bad)) == ""


def test_post_goes_to_my_voice_channel_and_follow_ups_use_it(relay):
    relay.voice[ME] = (GUILD, VC)
    g = g_of(relay, discord_official_voice_first=True, voice_user_id=ME)
    data = {"v": 1, "channel_id": CH}
    vt = D.voice_target(g)
    data.update(voice_first=True, voice_user_id=vt)
    ok, err, info = D.post_info(g, data)
    assert ok and err == "" and info["channel_id"] == VC and info["voice_channel"] is True
    assert relay.posts == [(GUILD, VC)]
    # 不在语音里 → 发到原来选的频道，回执里就是它
    relay.voice.clear()
    ok, err, info = D.post_info(g, dict(data, match_id="2"))
    assert ok and info["channel_id"] == CH and "voice_channel" not in info


def test_old_relay_without_channel_in_the_receipt_falls_back_to_the_setting(relay, monkeypatch):
    class Old:
        status_code = 200

        def json(self):
            return {"ok": True, "key": "a" * 24, "message_id": "345678901234567890"}
    g = g_of(relay)
    monkeypatch.setattr(requests, "post", lambda *a, **k: Old())
    ok, err, info = D.post_info(g, {"v": 1, "channel_id": CH})
    assert ok and info["channel_id"] == CH


def test_upload_players_uses_the_channel_it_was_sent_to(relay, monkeypatch):
    seen = {}

    class R:
        status_code = 200

        def json(self):
            return {"ok": True}
    monkeypatch.setattr(D, "player_pack", lambda rep, g: [{"png": "x", "pages": [], "reply": []}])
    monkeypatch.setattr(requests, "post", lambda url, json=None, **k: seen.update(url=url, body=json) or R())
    g = g_of(relay)
    ok, _ = D.upload_players(g, object(), {"key": "k" * 24, "message_id": "345678901234567890", "channel_id": VC})
    assert ok and seen["body"]["channel_id"] == VC
    ok, _ = D.upload_players(g, object(), {"key": "k" * 24, "message_id": "345678901234567890"})
    assert seen["body"]["channel_id"] == CH                     # 老回执：按设置


def test_learn_voice_user_asks_the_desktop_app_with_the_official_app_id(relay):
    g = g_of(relay, discord_official_voice_first=True)
    asked, saved = [], []
    uid = D.learn_voice_user(g, save=saved.append, ipc=lambda app: asked.append(app) or {"id": ME, "name": "me"})
    assert uid == ME and asked == [OFFICIAL_APP_ID] and saved == [{"voice_user_id": ME}] and g["voice_user_id"] == ME
    # 已经知道 → 不再问
    assert D.learn_voice_user(g, save=saved.append, ipc=lambda app: asked.append(app)) == ME and len(asked) == 1
    # 没选这个选项 / 问不到 → ""，什么都不存
    g2 = g_of(relay)
    assert D.learn_voice_user(g2, save=saved.append, ipc=lambda app: {"id": ME}) == ""
    g3 = g_of(relay, discord_official_voice_first=True)
    assert D.learn_voice_user(g3, save=saved.append, ipc=lambda app: {}) == "" and len(saved) == 1


def test_bundle_carries_the_voice_target():
    import ws3_games as G
    from seamstress import postgame as P
    rep = G.game(8, "CLASSIC")
    P.assign_titles(rep)
    g = {"discord_mode": "official", "discord_official_channel_id": CH, "discord_official_voice_first": True,
         "voice_user_id": ME, "discord_radar": False, "language": "en"}
    out = D.bundle(rep, g, player_images=False)
    assert out["voice_first"] is True and out["voice_user_id"] == ME and out["channel_id"] == CH
    out = D.bundle(rep, dict(g, discord_official_voice_first=False), player_images=False)
    assert "voice_first" not in out and "voice_user_id" not in out
