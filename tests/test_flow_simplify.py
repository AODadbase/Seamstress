"""2.2 flow（简化使用流程）后端：官方中转 / relay_url 与老配置迁移、官方机器人（Link key）与自带机器人一步连接、
剪贴板识别、歌单托盘接口（pl_create scene/items、pl_add items、pl_suggest_name）、settings_patch、部署令牌页与错误人话、
语音在官方模式下的提示。中转用 tests/mock_relay.py 的 FakeHttpRelay（Worker 本身见 relay_official_test.mjs）。"""
import json
import os
import sys
import types
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import FakeHttpRelay, state_of  # noqa: E402

from seamstress import app as app_mod  # noqa: E402
from seamstress import clipboard as C  # noqa: E402
from seamstress import config as config_mod  # noqa: E402
from seamstress import discord_bot as D  # noqa: E402
from seamstress import library as library_mod  # noqa: E402
from seamstress import relay_deploy  # noqa: E402
from seamstress.app import App, envelope  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OFFICIAL = "https://relay.example.workers.dev"
MINE = "https://seamstress-relay.mine.workers.dev"
GUILD, GUILD2 = "111122223333444455", "999988887777666655"
CH, CH2, CH_OTHER = "234567890123456789", "234567890123456790", "234567890123456700"
TOKEN = "MTA" + "a" * 23 + ".Gx_yz1.abcdefghijklmnopqrstuvwxyz0"
VERIFIER = "0123456789abcdef" * 4          # 2.2 fix B1：本机的 verifier；授权链接里的 state = sha256(verifier) 前 32 hex
STATE = state_of(VERIFIER)


def fake_relay(**kw):
    return FakeHttpRelay(OFFICIAL, guilds={GUILD: {"name": "Tea", "channels": [{"id": CH, "name": "general"}, {"id": CH2, "name": "news"}]},
                                           GUILD2: {"name": "Other", "channels": [{"id": CH_OTHER, "name": "x"}]}},
                         bots={TOKEN: {"app_id": "600000000000000001", "bot_name": "My Bot", "guilds": [GUILD, GUILD2]}}, **kw)


@pytest.fixture
def appdir(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    return tmp_path


@pytest.fixture
def official(monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", OFFICIAL + "/")
    return OFFICIAL


def use(monkeypatch, relay):
    """把 requests 换成假中转（discord_bot / relay_deploy 都走 requests.*）。"""
    monkeypatch.setattr(requests, "request", relay.request)
    monkeypatch.setattr(requests, "get", relay.get)
    monkeypatch.setattr(requests, "post", relay.post)
    return relay


def make_app(appdir):
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    a = App.__new__(App)
    a.cfg, a.libs = cfg, {}
    a.engine = types.SimpleNamespace(current_id=None, _music_path=lambda m: "", play=lambda *x, **k: None)
    a.overlay = types.SimpleNamespace(in_game=False, apply_clickthrough=lambda: None)
    return a


def call(a, name, args=None):
    return envelope(a.api, name, args or {})


# ================================================================ config：relay_url / 迁移
def test_relay_url_modes(official):
    assert config_mod.relay_url({}) == OFFICIAL                                       # 新用户：官方
    assert config_mod.relay_url({"party_relay": MINE + "/"}) == MINE                  # 没选过 + 填过 = custom（老配置）
    assert config_mod.relay_url({"relay_mode": "custom", "party_relay": MINE}) == MINE
    assert config_mod.relay_url({"relay_mode": "official", "party_relay": MINE}) == OFFICIAL
    assert config_mod.relay_url({"relay_mode": "custom", "party_relay": "  "}) == OFFICIAL   # custom 但没填 → 官方
    assert config_mod.relay_mode_of({}) == "official" and config_mod.relay_mode_of({"party_relay": MINE}) == "custom"


def test_relay_url_without_official_relay(monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", "")
    assert config_mod.OFFICIAL_RELAY == "" and config_mod.relay_url({}) == ""
    assert config_mod.relay_url({"relay_mode": "custom", "party_relay": MINE}) == MINE


def test_old_config_with_party_relay_migrates_to_custom(appdir):
    (appdir / "settings.json").write_text(json.dumps({"general": {"party_relay": MINE, "rules_v": 2}}), encoding="utf-8")
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    assert cfg.general["relay_mode"] == "custom" and config_mod.relay_url(cfg.general) == MINE
    assert json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]["relay_mode"] == "custom"


def test_new_user_defaults_to_official_and_writes_nothing(appdir):
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    assert config_mod.relay_mode_of(cfg.general) == "official"
    assert "relay_mode" not in json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]
    a = make_app(appdir)
    assert a._settings_json()["general"]["relay_mode"] == "official"        # 界面拿到的是生效值


def test_explicit_choice_is_kept_and_party_relay_alone_means_custom(appdir):
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    config_mod.save_settings(cfg, {"relay_mode": "official", "party_relay": MINE})
    assert cfg.general["relay_mode"] == "official"
    assert config_mod.load(os.path.join(ROOT, "config.toml")).general["relay_mode"] == "official"   # 不会被迁移改回 custom
    config_mod.save_settings(cfg, {"party_relay": MINE + "/x"})              # 只填地址（加入朋友的中转）→ custom
    assert cfg.general["relay_mode"] == "custom"


def test_new_keys_cleaned_and_whitelisted():
    for k in config_mod.NEW_GENERAL_KEYS_2_2:
        assert k in config_mod.SETTINGS_GENERAL_KEYS and k in config_mod.DEFAULT_GENERAL
    c = config_mod._clean_general
    assert c("relay_mode", "nope") == "" and c("relay_mode", "custom") == "custom"
    assert c("discord_mode", "official") == "official" and c("discord_mode", "x") == "webhook"
    assert c("discord_link_key", " " + "AB" * 16 + " ") == "ab" * 16 and c("discord_link_key", "xyz") == ""
    assert c("discord_guild_name", "g" * 300) == "g" * 100
    from seamstress import presets
    for k in ("relay_mode", "discord_link_key", "discord_guild_name", "discord_channel_name"):
        assert k in presets.EXCLUDE


# ================================================================ discord_bot：official 模式
def test_configured_and_auth_header(official):
    key = "ab" * 16
    g = {"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH}
    assert D.configured(g) and D.auth_header(g) == "Link " + key
    assert not D.configured({**g, "discord_link_key": ""}) and not D.configured({**g, "discord_official_channel_id": ""})
    # 2.2 fix（QA-1 #1）：官方模式不认自带机器人那一套频道
    assert not D.configured({**g, "discord_official_channel_id": "", "discord_channel_id": CH})
    bot = {"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_channel_id": CH}
    assert D.configured(bot) and D.auth_header(bot) == "Bot " + TOKEN        # 不再需要 app_id / public_key
    assert not D.configured({**bot, "discord_mode": "webhook"})


def test_configured_needs_a_relay(monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", "")
    g = {"discord_mode": "official", "discord_link_key": "ab" * 16, "discord_official_channel_id": CH}
    assert not D.configured(g)
    assert D.configured({**g, "relay_mode": "custom", "party_relay": MINE})


def test_post_with_link_goes_to_the_official_relay(official, monkeypatch):
    relay = use(monkeypatch, fake_relay())
    key = relay.authorize(STATE, GUILD)
    g = {"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH, "discord_app_id": "600000000000000001",
         "discord_public_key": "ab" * 32}
    ok, err, info = D.post_info(g, {"v": 1, "channel_id": CH, "app_id": "", "public_key": ""})
    assert ok and err == "" and info["key"] == "a" * 24
    assert relay.calls[-1] == ("POST", "/discord/post", "Link " + key) and relay.posts == [(GUILD, CH)]
    ok, err, _ = D.post_info(g, {"v": 1, "channel_id": CH_OTHER})
    assert not ok and err == "channel_not_linked"
    assert "channel_not_linked" in D.ERRORS_2_2


def test_bundle_official_has_no_own_app_ids():
    import ws3_games as G
    from seamstress import postgame as P
    rep = G.game(8, "CLASSIC")
    P.assign_titles(rep)
    own = {"discord_app_id": "600000000000000001", "discord_public_key": "ab" * 32, "discord_channel_id": CH, "discord_radar": False,
           "discord_official_channel_id": CH2}
    b = D.bundle(rep, {**own, "discord_mode": "official", "discord_link_key": "cd" * 16}, player_images=False)
    assert b["app_id"] == "" and b["public_key"] == "" and "cd" * 16 not in json.dumps(b)     # key 只在请求头里
    assert b["channel_id"] == CH2                                             # 官方机器人自己的频道
    b = D.bundle(rep, {**own, "discord_mode": "bot"}, player_images=False)
    assert b["app_id"] == "600000000000000001" and b["channel_id"] == CH    # 自带机器人：填了照旧带（中转核对）；自己的频道


def test_setup_and_official_helpers(monkeypatch):
    relay = use(monkeypatch, fake_relay())
    j = D.setup(OFFICIAL, "Bot " + TOKEN)
    assert j["ok"] and j["app_id"] == "600000000000000001" and [x["id"] for x in j["guilds"]] == [GUILD, GUILD2]
    assert relay.calls[-1] == ("POST", "/discord/setup", "Bot " + TOKEN)
    assert D.setup(OFFICIAL, "nope") == {"ok": False, "error": "bad_token"}
    assert D.setup("", TOKEN) == {"ok": False, "error": "no_relay"}
    assert D.setup(OFFICIAL, "Bot" + "z" * 30 + ".a.b")["error"] in ("bad_token",)
    assert D.official_poll(OFFICIAL, VERIFIER) == {"pending": True}
    assert D.official_poll(OFFICIAL, "zz")["error"] == "bad_verifier"
    assert D.official_poll(OFFICIAL, STATE)["error"] == "bad_verifier"        # 只有 state（链接里那个）取不到
    key = relay.authorize(STATE, GUILD2)
    j = D.official_poll(OFFICIAL, VERIFIER)
    assert j["ok"] and j["key"] == key and j["guild_name"] == "Other" and j["channels"][0]["id"] == CH_OTHER
    assert D.official_channels(OFFICIAL, key)["guild_id"] == GUILD2
    assert D.official_channels(OFFICIAL, "0" * 32) == {"error": "bad_link", "ok": False}
    assert D.official_channels(OFFICIAL, "x")["error"] == "bad_link"


def test_helpers_on_old_or_unreachable_relay(monkeypatch):
    use(monkeypatch, fake_relay(old=True))
    assert D.setup(OFFICIAL, TOKEN) == {"ok": False, "error": "old_relay"}

    def down(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(requests, "request", down)
    assert D.setup(OFFICIAL, TOKEN)["error"] == "network"


def test_relay_caps_and_official_flag(monkeypatch):
    use(monkeypatch, fake_relay())
    caps = D.relay_caps(OFFICIAL)
    assert caps["official"] is True and caps["setup"] == 1 and caps["voice"] is True
    assert D.relay_official(OFFICIAL)
    use(monkeypatch, fake_relay(official=False))
    assert not D.relay_official(OFFICIAL)


# ================================================================ App：一步连接接口
def test_discord_setup_api_passes_through_and_remembers_app_id(appdir, official, monkeypatch):
    relay = use(monkeypatch, fake_relay())
    a = make_app(appdir)
    r = call(a, "discord_setup", {"token": TOKEN})
    assert r["ok"] and r["data"]["ok"] and r["data"]["bot_name"] == "My Bot" and r["data"]["guilds"][0]["channels"][0] == {"id": CH, "name": "general"}
    assert a.cfg.general["discord_app_id"] == "600000000000000001"
    assert relay.calls[-1][:2] == ("POST", "/discord/setup")
    assert call(a, "discord_setup", {"token": "x"})["data"] == {"ok": False, "error": "bad_token"}


def test_discord_official_start_poll_channels(appdir, official, monkeypatch):
    relay = use(monkeypatch, fake_relay())
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda u: opened.append(u) or True)
    a = make_app(appdir)
    r = call(a, "discord_official_start")["data"]
    assert r["ok"] and len(r["verifier"]) == 64 and "state" not in r
    st = state_of(r["verifier"])
    assert opened == [f"{OFFICIAL}/discord/official/start?state={st}"]       # 链接里只有 state，没有 verifier
    assert r["verifier"] not in opened[0]
    assert call(a, "discord_official_poll", {"verifier": r["verifier"]})["data"] == {"pending": True}
    key = relay.authorize(st, GUILD)
    assert call(a, "discord_official_poll", {"state": st})["data"] == {"ok": False, "error": "bad_verifier", "fatal": True}   # 拿 state 抢不到
    j = call(a, "discord_official_poll", {"verifier": r["verifier"]})["data"]
    assert j["ok"] and j["key"] == key and [c["id"] for c in j["channels"]] == [CH, CH2]
    assert a.cfg.general["discord_link_key"] == key and a.cfg.general["discord_official_guild_name"] == "Tea"     # 存下了
    saved = json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]
    assert saved["discord_link_key"] == key
    j = call(a, "discord_official_channels")["data"]
    assert j["ok"] and j["guild_name"] == "Tea" and relay.calls[-1][1] == "/discord/official/channels"
    # 选好频道 → official 模式就能发
    call(a, "settings_patch", {"path": "general.discord_official_channel_id", "value": CH})
    call(a, "settings_patch", {"path": "discord_mode", "value": "official"})
    assert D.configured(a.cfg.general)


def test_discord_official_start_refuses_without_official_relay(appdir, monkeypatch):
    monkeypatch.setattr("webbrowser.open", lambda u: pytest.fail("must not open a browser"))
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", "")
    a = make_app(appdir)
    assert call(a, "discord_official_start")["data"] == {"ok": False, "error": "no_relay"}
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", OFFICIAL)
    use(monkeypatch, fake_relay(official=False))
    assert call(a, "discord_official_start")["data"] == {"ok": False, "error": "official_not_enabled"}


# ================================================================ 剪贴板识别
@pytest.mark.parametrize("text,kind,value", [
    ("https://discord.com/api/webhooks/123456789012345678/" + "A" * 68, "webhook", "https://discord.com/api/webhooks/123456789012345678/" + "A" * 68),
    ("看这个 https://ptb.discord.com/api/webhooks/123456789012345678/abc_DEF-ghi123456789012 好了", "webhook",
     "https://ptb.discord.com/api/webhooks/123456789012345678/abc_DEF-ghi123456789012"),
    ("https://canary.discordapp.com/api/v10/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz", "webhook",
     "https://canary.discordapp.com/api/v10/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz"),
    ("来一起用 Seamstress！中转：https://Seamstress-Relay.abc-12.workers.dev/ 填到设置里", "relay", "https://seamstress-relay.abc-12.workers.dev"),
    (TOKEN, "bot_token", TOKEN),
    ("  Bot " + TOKEN + "\n", "bot_token", TOKEN),
    ("aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5oQ7_", "cf_token", "aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5oQ7_"),
    ("0123456789abcdef0123456789abcdef01234567", None, ""),                     # git 提交号：不是令牌
    ("aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5oQ7_ 还有别的字", None, ""),         # 令牌只认整段
    ("https://example.com/workers.dev", None, ""),
    ("https://evil.workers.dev.example.com", None, ""),
    ("", None, ""), (None, None, ""), ("随便一段话", None, ""),
])
def test_classify(text, kind, value):
    assert C.classify(text) == {"kind": kind, "value": value}


def test_peeker_reports_each_value_once_and_checks_relays():
    clip = ["https://a.workers.dev"]
    pings = []
    p = C.Peeker(reader=lambda: clip[0], relay_check=lambda u: pings.append(u) or u == "https://a.workers.dev")
    assert p.peek() == {"kind": "relay", "value": "https://a.workers.dev"}
    assert p.peek() == {"kind": None, "value": ""}                           # 同一个值只报一次
    clip[0] = "https://b.workers.dev"
    assert p.peek() == {"kind": None, "value": ""} and pings == ["https://a.workers.dev", "https://b.workers.dev"]   # 不是中转
    assert p.peek() == {"kind": None, "value": ""} and len(pings) == 2      # 不再问第二次
    clip[0] = TOKEN
    assert p.peek(ignore=[TOKEN]) == {"kind": None, "value": ""}            # 已经填在设置里了
    clip[0] = None
    assert p.peek() == {"kind": None, "value": ""}
    assert all(TOKEN not in h for h in p.seen)                              # 只记哈希


def test_read_text_unsupported_platform(monkeypatch):
    monkeypatch.setattr(C.sys, "platform", "linux")
    assert C.read_text() is None


def test_read_text_mac_uses_pbpaste(monkeypatch):
    monkeypatch.setattr(C.sys, "platform", "darwin")
    seen = []
    monkeypatch.setattr(C.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or types.SimpleNamespace(returncode=0, stdout="hé".encode()))
    assert C.read_text() == "hé" and seen == [["pbpaste"]]
    monkeypatch.setattr(C.subprocess, "run", lambda cmd, **kw: (_ for _ in ()).throw(FileNotFoundError()))
    assert C.read_text() is None


def test_clip_peek_api(appdir, official, monkeypatch):
    a = make_app(appdir)
    a._clip = C.Peeker(reader=lambda: OFFICIAL + "/", relay_check=lambda u: pytest.fail("own relay must not be offered"))
    assert call(a, "clip_peek")["data"] == {"kind": None, "value": ""}      # 当前在用的中转：不报
    a._clip = C.Peeker(reader=lambda: "https://friend.workers.dev", relay_check=lambda u: True)
    assert call(a, "clip_peek")["data"] == {"kind": "relay", "value": "https://friend.workers.dev"}
    assert call(a, "clip_peek")["data"]["kind"] is None


# ================================================================ 歌单托盘 / settings_patch
def test_pl_create_with_scene_and_items(appdir):
    a = make_app(appdir)
    items = [{"id": "9001", "name": "New", "artist": "X", "dur": 200}, {"id": "9001", "name": "dup"}, {"id": "local:zz", "name": "no"}]
    r = call(a, "pl_create", {"scene": "baron", "items": items})
    assert r["ok"], r
    p = r["data"]
    assert p["name"] == "大龙歌单" and p["songs"] == ["9001"] and a.lib.songs["9001"]["name"] == "New"
    assert p["scene"]["id"] == "baron" and p["scene"]["type"] == "playlist" and a.lib.scenes["baron"] == {"type": "playlist", "ref": p["id"]}
    assert "scene" not in a.lib.playlists[p["id"]]                           # 回执里的 scene 不写进库
    assert call(a, "pl_suggest_name", {"scene": "baron"})["data"] == {"name": "大龙歌单 2"}
    p2 = call(a, "pl_create", {"scene": "baron"})["data"]
    assert p2["name"] == "大龙歌单 2"
    assert call(a, "pl_suggest_name", {"scene": "baron"})["data"] == {"name": "大龙歌单 3"}
    assert not call(a, "pl_create", {"scene": "nope", "name": "x"})["ok"]
    assert len([x for x in a.lib.playlists.values() if x["name"] == "x"]) == 0   # 场景不对：什么都没建
    assert not call(a, "pl_suggest_name", {"scene": "nope"})["ok"]
    # 不带 scene：和以前一样
    p3 = call(a, "pl_create", {"name": "Mine", "songs": ["9001"]})["data"]
    assert p3["name"] == "Mine" and p3["songs"] == ["9001"] and "scene" not in p3


def test_pl_add_items(appdir):
    a = make_app(appdir)
    p = call(a, "pl_create", {"name": "T"})["data"]
    a.lib.add_song("1", "One", "A", 100)
    r = call(a, "pl_add", {"id": p["id"], "songs": ["1"], "items": [{"id": "2", "name": "Two", "artist": "B", "dur": "180"},
                                                                    {"id": "1", "name": "renamed"}, {"id": "2"}]})
    assert r["data"]["songs"] == ["1", "2"] and a.lib.songs["2"]["dur"] == 180 and a.lib.songs["1"]["name"] == "One"
    r = call(a, "pl_add", {"id": p["id"], "items": [{"id": "3", "name": "Three"}]})
    assert r["data"]["songs"] == ["1", "2", "3"]


def test_settings_patch(appdir):
    a = make_app(appdir)
    s = call(a, "settings_patch", {"path": "general.overlay_opacity", "value": 0.5})
    assert s["ok"] and s["data"]["general"]["overlay_opacity"] == 0.5
    assert json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]["overlay_opacity"] == 0.5   # 立即落盘
    s = call(a, "settings_patch", {"path": "relay_mode", "value": "custom"})
    assert s["data"]["general"]["relay_mode"] == "custom"
    s = call(a, "settings_patch", {"path": "moments.baron.cooldown", "value": 33})
    assert s["data"]["moments"]["baron"]["cooldown"] == 33
    for bad in ("general.not_a_key", "moments.nope.cooldown", "moments.baron.music", "", "a.b.c.d"):
        assert call(a, "settings_patch", {"path": bad, "value": 1}) == {"ok": False, "error": "bad_path"}, bad


def test_relay_deploy_switches_to_custom(appdir, monkeypatch, module_threading):
    a = make_app(appdir)
    a.relay_job = {"active": False}
    monkeypatch.setattr(relay_deploy, "deploy", lambda token, progress=None: MINE)

    class T:
        def __init__(self, target, **kw):
            self.t = target

        def start(self):
            self.t()
    module_threading(app_mod, Thread=T)                 # 只换 app 看到的那一份，不动标准库
    a._relay_deploy("x" * 40)
    assert a.cfg.general["relay_mode"] == "custom" and config_mod.relay_url(a.cfg.general) == MINE


# ================================================================ 部署：令牌页 / 人话
def test_token_page_is_prefilled():
    u = urlsplit(relay_deploy.TOKEN_PAGE)
    assert u.netloc == "dash.cloudflare.com" and u.path == "/profile/api-tokens"
    q = parse_qs(u.query)
    assert json.loads(q["permissionGroupKeys"][0]) == [{"key": "workers_scripts", "type": "edit"}, {"key": "account_settings", "type": "read"}]
    assert q["accountId"] == ["*"] and q["zoneId"] == ["all"] and q["name"] == ["Seamstress"]
    assert "%5B%7B%22key%22" in relay_deploy.TOKEN_PAGE and unquote(relay_deploy.TOKEN_PAGE).count("workers_scripts") == 1


@pytest.mark.parametrize("code,detail,reason", [
    ("bad_token", "10000 Authentication error", "bad_token"),
    ("api", "10000 Authentication error", "bad_token"),
    ("api", "10034 Please verify your email address", "email_unverified"),
    ("api", "10063 You must set up a workers.dev subdomain", "subdomain"),
    ("api", "10037 Exceeded the limit of scripts", "limit"),
    ("bad_token", "9109 Invalid access token: token expired", "token_expired"),
    ("network", "", "network"), ("no_account", "", "no_account"), ("api", "500 boom", "api"),
])
def test_deploy_errors_in_plain_words(code, detail, reason):
    assert relay_deploy.reason(code, detail) == reason
    zh, en = relay_deploy.explain(code, detail, "zh"), relay_deploy.explain(code, detail, "en")
    assert zh == relay_deploy.MESSAGES[reason][0] and en == relay_deploy.MESSAGES[reason][1]


def test_relay_state_carries_the_message(appdir):
    a = make_app(appdir)
    a.relay_job = {"active": False, "step": "upload", "error": "api", "detail": "10034 verify your email", "url": ""}
    j = call(a, "relay_state")["data"]
    assert j["message"] == relay_deploy.MESSAGES["email_unverified"][0] and a.relay_job.get("message") is None


# ================================================================ 组排 / 语音
def test_party_uses_relay_url(official, monkeypatch):
    from seamstress import party
    cfg = types.SimpleNamespace(general={"party_sync": True})
    p = party.PartySync.__new__(party.PartySync)
    p.cfg = cfg
    assert p.relay_enabled                                                   # 新用户：官方中转
    cfg.general.update(relay_mode="custom", party_relay="")
    assert p.relay_enabled                                                   # custom 没填 → 退回官方
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", "")
    assert not p.relay_enabled                                               # 还没有官方中转、自己的也没填 → 不连


def test_voice_status_flags_official_without_own_bot():
    from seamstress import voice as V
    vc = V.VoiceCast(types.SimpleNamespace(general={"discord_mode": "official", "voice_enabled": True}), lib=object(),
                     engine=types.SimpleNamespace(name="fake", voices=lambda: []))
    st = vc.status()
    assert st["official_no_voice"] is True and "token" in st["missing"]
    vc.cfg.general["discord_bot_token"] = TOKEN
    assert vc.status()["official_no_voice"] is False
    vc.cfg.general.update(discord_mode="bot", discord_bot_token="")
    assert vc.status()["official_no_voice"] is False


# ================================================================ 集成（flow/simplify 合并后的接缝）
def test_settings_get_carries_official_relay(appdir, monkeypatch):
    """界面靠 SET.official_relay 判断官方中转在不在（空 = 退回自部署、官方机器人"即将推出"）。"""
    a = make_app(appdir)
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", "")
    assert call(a, "settings_get")["data"]["official_relay"] == ""
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", " " + OFFICIAL + "/ ")
    s = call(a, "settings_get")["data"]
    assert s["official_relay"] == OFFICIAL
    assert call(a, "settings_patch", {"path": "language", "value": "en"})["data"]["official_relay"] == OFFICIAL   # 自动保存回来的 SET 也有


def test_official_link_for_an_admin_keeps_the_verifier_local(appdir, official, monkeypatch):
    """2.2 fix B1："发给管理员"：discord_official_link 给 {verifier, url}，不开浏览器；url 里只有 state = sha256(verifier) 前 32 hex。
    看到这条链接的人拿 state 去 poll 拿不到 key；本机用 verifier 轮询（大小写不敏感）。"""
    relay = use(monkeypatch, fake_relay())
    monkeypatch.setattr("webbrowser.open", lambda u: pytest.fail("link must not open a browser"))
    a = make_app(appdir)
    r = call(a, "discord_official_link")["data"]
    assert r["ok"] and len(r["verifier"]) == 64 and r["url"] == f"{OFFICIAL}/discord/official/start?state={state_of(r['verifier'])}"
    assert r["verifier"] not in r["url"]
    v = r["verifier"]
    assert call(a, "discord_official_poll", {"verifier": v})["data"] == {"pending": True}
    key = relay.authorize(state_of(v), GUILD)
    assert call(a, "discord_official_poll", {"state": state_of(v)})["data"]["error"] == "bad_verifier"
    assert call(a, "discord_official_poll", {"verifier": "f" * 64})["data"] == {"pending": True}     # 别人的 verifier：什么都没有
    j = call(a, "discord_official_poll", {"verifier": v.upper()})["data"]
    assert j["ok"] and j["key"] == key and a.cfg.general["discord_link_key"] == key
    assert call(a, "discord_official_poll", {"verifier": "xyz"})["data"] == {"ok": False, "error": "bad_verifier", "fatal": True}
    two = {call(a, "discord_official_link")["data"]["verifier"] for _ in range(3)}
    assert len(two) == 3                                                      # 每次都是新的


def test_official_code_for_the_connect_command(appdir, official, monkeypatch):
    """机器人已经在服务器里：discord_official_code 给 {verifier, code}（code = state，用户在服务器里发 /连接软件 code:<code>），
    不开浏览器；记下待连接（重启也接着等）；本机用 verifier 轮询拿 key。"""
    relay = use(monkeypatch, fake_relay())
    monkeypatch.setattr("webbrowser.open", lambda u: pytest.fail("code must not open a browser"))
    a = make_app(appdir)
    r = call(a, "discord_official_code")["data"]
    assert r["ok"] and len(r["verifier"]) == 64 and r["code"] == state_of(r["verifier"]) and "url" not in r
    pend = call(a, "discord_official_pending")["data"]
    assert pend["verifier"] == r["verifier"] and pend["code"] == r["code"]   # 重启后界面还能显示连接码
    assert call(make_app(appdir), "discord_official_pending")["data"]["code"] == r["code"]
    assert call(a, "discord_official_poll", {"verifier": r["verifier"]})["data"] == {"pending": True}
    key = relay.authorize(r["code"], GUILD)                  # = 中转收到 /连接软件 code:<code>
    j = call(a, "discord_official_poll", {"verifier": r["verifier"]})["data"]
    assert j["ok"] and j["key"] == key and a.cfg.general["discord_link_key"] == key


def test_official_bot_stays_on_the_official_relay_when_party_uses_its_own(appdir, official, monkeypatch):
    """组排用自己的中转（relay_mode = custom）时，官方机器人的授权 / 轮询 / 频道 / 发战报仍然找官方中转（官方 token 只在那边）。"""
    relay = use(monkeypatch, fake_relay())
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda u: opened.append(u) or True)
    a = make_app(appdir)
    call(a, "settings_patch", {"path": "party_relay", "value": MINE})
    assert config_mod.relay_url(a.cfg.general) == MINE
    v = call(a, "discord_official_start")["data"]["verifier"]
    assert opened == [f"{OFFICIAL}/discord/official/start?state={state_of(v)}"]
    key = relay.authorize(state_of(v), GUILD)
    assert call(a, "discord_official_poll", {"verifier": v})["data"]["key"] == key
    assert call(a, "discord_official_channels")["data"]["guild_name"] == "Tea"
    g = {**a.cfg.general, "discord_mode": "official", "discord_official_channel_id": CH}
    assert config_mod.discord_relay(g) == OFFICIAL and config_mod.discord_relay({**g, "discord_mode": "bot"}) == MINE
    assert D.configured(g)
    ok, err, _ = D.post_info(g, {"v": 1, "channel_id": CH})
    assert ok and err == "" and relay.posts == [(GUILD, CH)]


def _pg(appdir, monkeypatch, **general):
    """只带 send_bot_test 要用的东西的 PostGame（战报包换成最小的，不画图）。"""
    from seamstress import postgame as P
    monkeypatch.setattr(D, "bundle", lambda rep, g, *x, **k: {"v": 1, "channel_id": D.channel_id(g)})
    monkeypatch.setattr(D, "player_pack", lambda rep, g: [])
    pg = P.PostGame.__new__(P.PostGame)
    pg.cfg = types.SimpleNamespace(general=dict(general))
    pg.last, pg.hof = object(), types.SimpleNamespace(found=lambda: 0)
    return pg


def test_bot_test_official_mode_uses_the_link_key(appdir, official, monkeypatch):
    relay = use(monkeypatch, fake_relay())
    key = relay.authorize(STATE, GUILD)
    pg = _pg(appdir, monkeypatch, discord_mode="webhook")
    # 界面"发一条试试"：草稿里的值（还没落盘），带 discord_mode / discord_link_key / relay
    ok, err = pg.send_bot_test({"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH, "relay": OFFICIAL})
    assert (ok, err) == (True, "") and relay.calls[-1] == ("POST", "/discord/post", "Link " + key) and relay.posts == [(GUILD, CH)]
    assert pg.send_bot_test({"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH_OTHER}) == (False, "channel_not_linked")
    assert pg.send_bot_test({"discord_mode": "official", "discord_link_key": "", "discord_official_channel_id": CH}) == (False, "bad_link")
    assert pg.send_bot_test({"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": ""}) == (False, "bad_channel")
    # 官方模式不拿自带机器人的频道
    assert pg.send_bot_test({"discord_mode": "official", "discord_link_key": key, "discord_channel_id": CH}) == (False, "bad_channel")
    assert pg.cfg.general == {"discord_mode": "webhook"}                      # 测试不改设置


def test_bot_test_own_bot_needs_only_the_token(appdir, monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", "")
    relay = use(monkeypatch, FakeHttpRelay(MINE, official=False, bots={TOKEN: {"app_id": "600000000000000001", "bot_name": "B", "guilds": []}}))
    pg = _pg(appdir, monkeypatch)
    assert pg.send_bot_test({"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_channel_id": CH}) == (False, "no_relay")
    # 没有 app_id / public_key 也能发；relay = 界面算好的中转（自己的）
    ok, err = pg.send_bot_test({"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_channel_id": CH, "relay": MINE + "/"})
    assert (ok, err) == (True, "") and relay.calls[-1] == ("POST", "/discord/post", "Bot " + TOKEN) and relay.posts == [("", CH)]
    assert pg.send_bot_test({"discord_mode": "bot", "discord_bot_token": "", "discord_channel_id": CH, "relay": MINE}) == (False, "bad_token")
    ok, err = pg.send_bot_test({"discord_bot_token": TOKEN, "discord_channel_id": CH, "relay_mode": "custom", "party_relay": MINE})
    assert ok                                                                 # 没给 discord_mode → 按自带机器人


def test_discord_bot_test_api_passes_ui_args(appdir, official, monkeypatch):
    relay = use(monkeypatch, fake_relay())
    key = relay.authorize(STATE, GUILD)
    a = make_app(appdir)
    a.postgame = _pg(appdir, monkeypatch)
    r = call(a, "discord_bot_test", {"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH, "relay": OFFICIAL,
                                     "relay_mode": "official", "party_relay": ""})
    assert r == {"ok": True, "data": {"ok": True, "error": ""}}


def test_flow_error_codes_are_in_errors_and_translated():
    """ERRORS_2_2 并进了 ERRORS（test_ui_raw_keys 查 zh / en 的 dc_err_）；这里再查五种语言都有、且不是英文原文。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from i18n_util import NODE, load_values
    assert set(D.ERRORS_2_2) <= set(D.ERRORS) and len(set(D.ERRORS)) == len(D.ERRORS)
    if not NODE:
        pytest.skip("node not installed")
    v = load_values()
    for code in D.ERRORS_2_2:
        k = "dc_err_" + code
        assert all(k in v[lang] for lang in ("zh", "en", "es", "ja", "ko")), k
        assert all(v[lang][k] != v["en"][k] for lang in ("zh", "es", "ja", "ko")), k


def test_settings_patch_has_the_same_side_effects_as_settings_save(appdir, monkeypatch):
    """自动保存（settings_patch）与 settings_save 走同一个 _save_settings：落盘、赛后小窗（关掉开关 → 正开着的马上关）、换播放器（换后端 + 换歌曲库）。
    语言 / 动效 / 调试模式是界面自己的副作用（flowset.js after()，与原 saveSettings() 同一组）。"""
    for api, args in (("settings_patch", {"path": "general.player", "value": "spotify"}),
                      ("settings_save", {"general": {"player": "spotify"}})):
        a = make_app(appdir)
        call(a, "settings_patch", {"path": "player", "value": "netease"})
        call(a, "settings_patch", {"path": "overlay", "value": True})
        seen = []
        a.overlay = types.SimpleNamespace(in_game=True, show=lambda: seen.append("show"), hide=lambda: seen.append("hide"),
                                          apply_clickthrough=lambda: seen.append("click"))
        a._set_backend_player = lambda pid: seen.append(("player", pid))
        a._activate_library = lambda: seen.append("lib")
        out = call(a, api, args)["data"]
        assert out["general"]["player"] == "spotify", api
        assert seen == [("player", "spotify"), "lib"], (api, seen)          # 2.2.1：小窗开着、开关没变 → 不碰它
        seen.clear()
        call(a, api, {"path": "overlay", "value": False} if api == "settings_patch" else {"general": {"overlay": False}})
        assert seen == ["hide"], (api, seen)


# ================================================================ 2026-12-19：/ping 连不上 ≠ 官方机器人没开
class _Resp:
    def __init__(self, j):
        self._j = j

    def json(self):
        if isinstance(self._j, Exception):
            raise self._j
        return self._j


class _Seq:
    """依次返回 / 抛出 items 里的东西；记下每次的 timeout。"""
    def __init__(self, *items):
        self.items, self.timeouts = list(items), []

    def get(self, url, timeout=None):
        assert url == OFFICIAL + "/ping"
        self.timeouts.append(timeout)
        it = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(it, BaseException):
            raise it
        return _Resp(it)


class _Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


OK_PING = {"app": "seamstress-relay", "official": True}


def _status(sess, clk=None, per_call=0.0):
    clk = clk or _Clock()
    real_get = sess.get

    def get(url, timeout=None):            # 每次请求花掉 per_call 秒（最坏 = 连接 + 读取两段超时都用满）
        clk.t += min(per_call, timeout[0] + timeout[1])
        return real_get(url, timeout=timeout)
    sess.get = get
    return D.relay_official_status(OFFICIAL, sess, sleep=clk.sleep, clock=clk.now), clk


def test_ping_timeout_is_unreachable_after_three_tries_within_12s():
    s = _Seq(requests.Timeout("t"))
    st, clk = _status(s, per_call=3.0)
    assert st == "unreachable" and len(s.timeouts) == 3
    assert clk.t <= D.OFFICIAL_PING_DEADLINE and clk.slept == [0.5, 1.5]
    assert all(c <= 3.0 and r <= 4.0 for c, r in s.timeouts)


def test_ping_connection_error_is_unreachable_not_off():
    s = _Seq(requests.ConnectionError("reset"))
    st, _ = _status(s)
    assert st == "unreachable" and len(s.timeouts) == 3
    s = _Seq(ValueError("not json"))                 # 被拦成网页（不是 JSON）也算连不上
    assert _status(s)[0] == "unreachable"
    s = _Seq({"hello": "captive portal"})            # 回了 JSON 但不是中转
    assert _status(s)[0] == "unreachable"


def test_ping_official_false_is_off_without_retry():
    s = _Seq({"app": "seamstress-relay", "official": False})
    st, clk = _status(s)
    assert st == "off" and len(s.timeouts) == 1 and clk.slept == []
    s = _Seq({"app": "seamstress-relay"})            # 老中转没有 official 字段
    assert _status(s)[0] == "off"


def test_ping_fails_then_succeeds():
    s = _Seq(requests.ConnectionError("x"), requests.Timeout("y"), OK_PING)
    st, clk = _status(s)
    assert st == "ok" and len(s.timeouts) == 3 and clk.slept == [0.5, 1.5]
    s = _Seq(requests.ConnectionError("x"), OK_PING)
    assert _status(s)[0] == "ok"


def test_ping_slow_tries_shrink_to_fit_the_deadline():
    s = _Seq(requests.Timeout("t"))
    st, clk = _status(s, per_call=60.0)              # 每次都把连接 + 读取超时用满：整体仍不超过 12 秒
    assert st == "unreachable" and clk.t <= D.OFFICIAL_PING_DEADLINE + 0.01
    assert all(c + r <= 7.0 for c, r in s.timeouts)


def test_official_start_says_network_when_the_relay_is_unreachable(appdir, official, monkeypatch):
    """连不上中转 → relay_unreachable（界面："连不上 Seamstress 服务器"），不是 official_not_enabled。"""
    a = make_app(appdir)
    monkeypatch.setattr(D, "relay_official_status", lambda *x, **k: "unreachable")
    for name in ("discord_official_start", "discord_official_link"):
        assert call(a, name)["data"] == {"ok": False, "error": "relay_unreachable"}
    monkeypatch.setattr(D, "relay_official_status", lambda *x, **k: "off")
    assert call(a, "discord_official_start")["data"]["error"] == "official_not_enabled"


def test_official_code_does_not_ping_the_relay_first(appdir, official, monkeypatch):
    """2026-12-22：连接码本机生成，不预先 ping 中转（国内网络一抖不再直接报错）；中转连不上时照样出码、记下待连接。"""
    a = make_app(appdir)
    monkeypatch.setattr(D, "relay_official_status", lambda *x, **k: pytest.fail("code must not ping the relay"))
    r = call(a, "discord_official_code")["data"]
    assert r["ok"] and len(r["verifier"]) == 64 and r["code"] == state_of(r["verifier"])
    assert call(a, "discord_official_pending")["data"]["code"] == r["code"]
    # 轮询遇到网络错误：不是 fatal（界面接着等，60 秒后提示检查网络）
    monkeypatch.setattr(D, "official_poll", lambda *x, **k: {"ok": False, "error": "network", "detail": "ConnectTimeout"})
    j = call(a, "discord_official_poll", {"verifier": r["verifier"]})["data"]
    assert j["error"] == "network" and not j.get("fatal")
    assert call(a, "discord_official_pending")["data"]["pending"]            # 待连接还在


def test_relay_unreachable_has_plain_words_in_every_language():
    src = open(os.path.join(ROOT, "seamstress", "ui", "flowset.js"), encoding="utf-8").read()
    assert "relay_unreachable: () => t('dcx_err_relay_net')" in src
    assert "network: () => t('dcx_err_net')" in src             # Webhook 直连 Discord / 自建中转的 network 保持原文案
    i18n = open(os.path.join(ROOT, "seamstress", "ui", "i18n.js"), encoding="utf-8").read()
    assert i18n.count("dcx_err_relay_net:") == 5 and i18n.count("dcx_relay_connecting:") == 5
    assert i18n.count("dcx_wait_net:") == 5
    assert "if (OFF.netWarn) host.append(status('err', t('dcx_wait_net')))" in src and "NET_WARN_MS = 60e3" in src


def test_official_channels_network_error_is_relay_unreachable(appdir, official, monkeypatch):
    a = make_app(appdir)
    a.cfg.general["discord_link_key"] = "a" * 64
    monkeypatch.setattr(D, "official_channels", lambda *x, **k: {"ok": False, "error": "network", "detail": "ConnectTimeout"})
    assert call(a, "discord_official_channels")["data"]["error"] == "relay_unreachable"
    monkeypatch.setattr(D, "official_channels", lambda *x, **k: {"ok": False, "error": "bad_link"})
    assert call(a, "discord_official_channels")["data"]["error"] == "bad_link"


def test_baseline2_settings_get_carries_system_language_only_when_unset(appdir, monkeypatch):
    """基线 bug #2：没选过语言时 settings_get 带上后端读到的系统语言（新装界面默认用它），选过就不带。"""
    a = make_app(appdir)
    monkeypatch.setattr(app_mod, "_sys_lang", lambda: "zh")
    a.cfg.general["language"] = ""
    assert call(a, "settings_get")["data"]["sys_lang"] == "zh"
    a.cfg.general["language"] = "en"
    assert call(a, "settings_get")["data"]["sys_lang"] == ""
