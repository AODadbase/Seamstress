"""2.2 flow 第二轮修复（REVIEW-1 / QA-1）的后端：settings.json 读-改-写加锁 + 原子写、坏文件不写回空设置（S1）；
官方 / 自带机器人两套频道与老配置迁移（QA-1 #1）；settings_patch 坏值的错误码（QA-1 H4）；歌单建议名按界面语言（S9）；
剪贴板中转地址的结尾边界（QA-1 #6）与令牌前缀排除（S7）；"换服务器"吊销 Link key；混用中转的提示（S3）；
关窗口时把界面没发出去的自动保存取过来写（S2）；部署错误的 reason（S6）。"""
import json
import os
import sys
import threading
import types

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import FakeHttpRelay, state_of  # noqa: E402

from seamstress import clipboard as C  # noqa: E402
from seamstress import config as config_mod  # noqa: E402
from seamstress import discord_bot as D  # noqa: E402
from seamstress.app import App, envelope  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OFFICIAL = "https://relay.example.workers.dev"
GUILD = "111122223333444455"
CH, CH2 = "234567890123456789", "234567890123456790"


@pytest.fixture
def appdir(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    return tmp_path


@pytest.fixture
def official(monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", OFFICIAL)
    return OFFICIAL


def load():
    return config_mod.load(os.path.join(ROOT, "config.toml"))


def make_app():
    a = App.__new__(App)
    a.cfg, a.libs = load(), {}
    a.engine = types.SimpleNamespace(current_id=None, _music_path=lambda m: "", play=lambda *x, **k: None)
    a.overlay = types.SimpleNamespace(in_game=False, apply_clickthrough=lambda: None)
    return a


def call(a, name, args=None):
    return envelope(a.api, name, args or {})


def saved(appdir):
    return json.loads((appdir / "settings.json").read_text(encoding="utf-8"))


# ================================================================ S1：读-改-写加锁、原子写、坏文件
def test_concurrent_saves_keep_every_key(appdir):
    """每条线程写不同的场景：读-改-写不加锁时，后写的会拿旧底稿把别人刚写的冲掉。"""
    cfg = load()
    ids = list(cfg.moments)[:16]
    errs = []

    def own(mid, n):
        try:
            for k in range(3):
                config_mod.save_settings(cfg, {"voice_user_id": f"{n}-{k}"}, {mid: {"cooldown": n}})
        except Exception as e:   # pragma: no cover
            errs.append(e)
    ths = [threading.Thread(target=own, args=(mid, 100 + n)) for n, mid in enumerate(ids)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    assert not errs
    mm = saved(appdir)["moments"]
    assert all(mm[mid]["cooldown"] == 100 + n for n, mid in enumerate(ids)), mm


def test_readers_never_see_a_half_written_file(appdir):
    cfg = load()
    big = [{"name": f"hook {i}", "url": "https://discord.com/api/webhooks/1/" + "x" * 300} for i in range(40)]
    stop = threading.Event()
    bad = []

    def reader():
        p = config_mod.settings_path()
        while not stop.is_set():
            try:
                with open(p, encoding="utf-8") as f:
                    txt = f.read()
            except (FileNotFoundError, PermissionError):
                continue
            try:
                json.loads(txt)
            except ValueError:
                bad.append(len(txt))
    th = threading.Thread(target=reader)
    th.start()
    try:
        for i in range(60):
            config_mod.save_settings(cfg, {"discord_hooks": big[: (i % 40) + 1]})
    finally:
        stop.set()
        th.join()
    assert not bad


def test_save_settings_writes_through_atomic(appdir, monkeypatch):
    from seamstress import atomic
    seen = []
    real = atomic.write_text
    cfg = load()
    monkeypatch.setattr(atomic, "write_text", lambda p, t: seen.append(p) or real(p, t))
    config_mod.save_settings(cfg, {"discord_target": "x"})
    assert seen == [config_mod.settings_path()]
    monkeypatch.setattr(atomic, "write_text", lambda p, t: False)
    with pytest.raises(OSError):
        config_mod.save_settings(cfg, {"discord_target": "y"})
    assert saved(appdir)["general"]["discord_target"] == "x"


def test_corrupt_settings_are_not_overwritten_with_nothing(appdir):
    cfg = load()
    config_mod.save_settings(cfg, {"discord_bot_token": "T" * 40, "party_relay": "https://mine.workers.dev", "language": "en"},
                             {"baron": {"cooldown": 42}})
    (appdir / "settings.json").write_text('{"general": {"discord_bot_token": "TT', encoding="utf-8")     # 写坏了
    config_mod.save_settings(cfg, {"discord_target": "new"})
    g = saved(appdir)["general"]
    # 底稿是本进程里已经生效的设置，不是空的：token / 中转 / 语言都还在，新键也写上了
    assert g["discord_bot_token"] == "T" * 40 and g["party_relay"] == "https://mine.workers.dev" and g["language"] == "en"
    assert g["discord_target"] == "new" and saved(appdir)["moments"]["baron"]["cooldown"] == 42
    backups = [n for n in os.listdir(appdir) if n.startswith("settings.json.corrupt-")]
    assert len(backups) == 1 and (appdir / backups[0]).read_text(encoding="utf-8").startswith('{"general"')
    # load_settings 遇到坏文件照旧返回 {}（启动用默认值），不抛
    (appdir / "settings.json").write_text("[1, 2", encoding="utf-8")
    assert config_mod.load_settings() == {}


# ================================================================ QA-1 #1：两套频道
def test_split_migration_moves_official_channel(appdir):
    (appdir / "settings.json").write_text(json.dumps({"general": {
        "rules_v": 2, "discord_mode": "official", "discord_link_key": "ab" * 16, "discord_channel_id": CH,
        "discord_channel_name": "post-game", "discord_guild_name": "Friday"}}), encoding="utf-8")
    g = load().general
    assert (g["discord_official_channel_id"], g["discord_official_channel_name"], g["discord_official_guild_name"]) == (CH, "post-game", "Friday")
    assert g["discord_channel_id"] == "" and g["discord_channel_name"] == "" and g["discord_guild_name"] == ""
    assert g["discord_split_v"] == 1
    # 再加载一次不再动（用户后来给自带机器人选了频道，不会被挪走）
    config_mod.save_settings(load(), {"discord_channel_id": CH2})
    g = load().general
    assert g["discord_channel_id"] == CH2 and g["discord_official_channel_id"] == CH


def test_split_migration_leaves_bot_channel(appdir):
    (appdir / "settings.json").write_text(json.dumps({"general": {
        "rules_v": 2, "discord_mode": "bot", "discord_bot_token": "x" * 40, "discord_channel_id": CH, "discord_channel_name": "r"}}),
        encoding="utf-8")
    g = load().general
    assert g["discord_channel_id"] == CH and g["discord_official_channel_id"] == "" and g["discord_split_v"] == 1


def test_modes_use_their_own_channel(official):
    g = {"discord_link_key": "ab" * 16, "discord_bot_token": "MTA" + "a" * 23 + ".Gx_yz1.abcdefghijklmnopqrstuvwxyz0",
         "discord_official_channel_id": CH, "discord_channel_id": CH2}
    assert D.channel_id({**g, "discord_mode": "official"}) == CH and D.channel_id({**g, "discord_mode": "bot"}) == CH2
    assert D.configured({**g, "discord_mode": "official"}) and D.configured({**g, "discord_mode": "bot"})
    assert not D.configured({**g, "discord_mode": "official", "discord_official_channel_id": ""})
    assert config_mod._clean_general("discord_official_channel_id", "c1") == ""          # 只认 snowflake
    from seamstress import presets
    for k in ("discord_official_channel_id", "discord_official_channel_name", "discord_official_guild_name", "discord_split_v"):
        assert k in config_mod.SETTINGS_GENERAL_KEYS and k in presets.EXCLUDE


# ================================================================ QA-1 H4：settings_patch 坏值
@pytest.mark.parametrize("path,value", [("moments.baron.cooldown", "abc"), ("general.overlay_opacity", "x"),
                                        ("discord_hooks", "https://x"), ("discord_hooks", ["a"]), ("overlay", "yes"),
                                        ("party_relay", 5), ("min_play_seconds", None), ("moments.baron.enabled", 1),
                                        ("fade_in_ms", float("nan"))])
def test_settings_patch_bad_values(appdir, path, value):
    a = make_app()
    before = (appdir / "settings.json").read_text(encoding="utf-8")
    r = call(a, "settings_patch", {"path": path, "value": value})
    assert r["ok"] is False and r["error"] == "bad_value" and r["extra"]["key"] == path.split(".")[-1]
    assert (appdir / "settings.json").read_text(encoding="utf-8") == before


def test_settings_patch_good_values_still_work(appdir):
    a = make_app()
    assert call(a, "settings_patch", {"path": "moments.baron.cooldown", "value": "33"})["ok"]
    assert a.cfg.moments["baron"].cooldown == 33
    assert call(a, "settings_patch", {"path": "min_play_seconds", "value": 12})["data"]["general"]["min_play_seconds"] == 12
    assert call(a, "settings_patch", {"path": "discord_hooks", "value": [{"name": "a", "url": ""}]})["ok"]
    assert call(a, "settings_patch", {"path": "party_relay", "value": None})["ok"]
    assert call(a, "settings_patch", {"path": "overlay_x", "value": None})["ok"]          # 默认 None 的键不查类型


# ================================================================ S9：歌单建议名按界面语言
def test_playlist_names_follow_the_ui_language(appdir):
    a = make_app()
    assert call(a, "pl_suggest_name", {"scene": "dragon"})["data"] == {"name": "小龙歌单"}
    call(a, "settings_patch", {"path": "language", "value": "en"})
    assert call(a, "pl_suggest_name", {"scene": "dragon"})["data"] == {"name": "Dragon mix"}
    p = call(a, "pl_create", {"scene": "dragon"})["data"]
    assert p["name"] == "Dragon mix"
    assert call(a, "pl_suggest_name", {"scene": "dragon"})["data"] == {"name": "Dragon mix 2"}
    # 界面给了 base（按它自己的语言算好）：后端只加序号
    assert call(a, "pl_suggest_name", {"scene": "dragon", "base": "  Mezcla de  Dragón "})["data"] == {"name": "Mezcla de Dragón"}
    assert call(a, "pl_create", {"scene": "baron", "base": "Dragon mix"})["data"]["name"] == "Dragon mix 2"
    from seamstress.app import SCENE_NAMES_EN
    assert set(SCENE_NAMES_EN) == set(config_mod.MOMENTS)


# ================================================================ 剪贴板（QA-1 #6 / S7）
@pytest.mark.parametrize("text,value", [
    ("中转：https://seamstress-relay.bob.workers.dev谢谢", "https://seamstress-relay.bob.workers.dev"),
    ("My relay is https://seamstress-relay.bob.workers.dev.", "https://seamstress-relay.bob.workers.dev"),
    ("（https://seamstress-relay.bob.workers.dev）", "https://seamstress-relay.bob.workers.dev"),
    ("https://seamstress-relay.bob.workers.dev/，谢谢", "https://seamstress-relay.bob.workers.dev"),
    ("https://a.workers.dev.evil.com", None), ("https://a.workers.dev-x.com", None), ("https://a.workers.devx", None),
])
def test_relay_address_boundaries(text, value):
    c = C.classify(text)
    assert (c["value"] if c["kind"] == "relay" else None) == value


@pytest.mark.parametrize("tok", ["ghp_aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5", "github_pat_aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1",
                                 "glpat-aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3k", "sk-aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5o",
                                 "xoxb-aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM", "AKIAaB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5",
                                 "aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5oQ7_xyz"])
def test_other_secrets_are_not_cloudflare_tokens(tok):
    assert C.classify(tok)["kind"] != "cf_token"


def test_cloudflare_token_still_recognized():
    t = "aB3dE5gH7jK9mN1pQ3sT5vX7zA9cE1gI3kM5oQ7_"
    assert len(t) == 40 and C.classify(t) == {"kind": "cf_token", "value": t}


# ================================================================ 换服务器：吊销 Link key
def _use(monkeypatch, relay):
    monkeypatch.setattr(requests, "request", relay.request)
    monkeypatch.setattr(requests, "get", relay.get)
    monkeypatch.setattr(requests, "post", relay.post)
    return relay


def test_unlink_revokes_at_the_relay_and_clears_locally(appdir, official, monkeypatch):
    relay = _use(monkeypatch, FakeHttpRelay(OFFICIAL, guilds={GUILD: {"name": "Tea", "channels": [{"id": CH, "name": "g"}],
                                                                   "system_channel_id": CH}}))
    a = make_app()
    v = call(a, "discord_official_link")["data"]["verifier"]
    key = relay.authorize(state_of(v), GUILD)
    j = call(a, "discord_official_poll", {"verifier": v})["data"]
    assert j["system_channel_id"] == CH
    call(a, "settings_patch", {"path": "discord_official_channel_id", "value": CH})
    call(a, "settings_patch", {"path": "discord_channel_id", "value": CH2})
    r = call(a, "discord_official_unlink")["data"]
    assert r == {"ok": True, "revoked": True} and key not in relay.links
    g = a.cfg.general
    assert g["discord_link_key"] == "" and g["discord_official_channel_id"] == "" and g["discord_official_guild_name"] == ""
    assert g["discord_channel_id"] == CH2                                     # 自带机器人那套不动
    # 中转连不上：本机照样清掉
    a2 = make_app()
    config_mod.save_settings(a2.cfg, {"discord_link_key": "cd" * 16})

    def down(*x, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(requests, "request", down)
    assert call(a2, "discord_official_unlink")["data"] == {"ok": True, "revoked": False} and a2.cfg.general["discord_link_key"] == ""


# ================================================================ S3：混用中转
def test_party_reports_relay_split_after_30_seconds(official):
    from seamstress import party
    now = [1000.0]
    p = party.PartySync.__new__(party.PartySync)
    p.cfg = types.SimpleNamespace(general={"party_sync": True})
    p.clock = lambda: now[0]
    p.ws, p.peers, p.party_size, p._split_t = object(), [{"id": "me"}], 3, 0
    assert p.relay_split("solo") is False
    now[0] += 29
    assert p.relay_split("solo") is False
    now[0] += 2
    assert p.relay_split("solo") is True
    p.party_size = 1                                                          # 不在队伍里：不提示，计时清零
    assert p.relay_split("solo") is False and p._split_t == 0
    p.party_size = 3
    assert p.relay_split("leader") is False


# ================================================================ S2：关窗口时界面没发出去的自动保存
def test_apply_ui_pending(appdir):
    a = make_app()
    n = a._apply_ui_pending(json.dumps([["general.discord_target", "x"], ["moments.baron.cooldown", 9], ["nope", 1], "junk",
                                        ["overlay", "notabool"]]))
    assert n == 2 and a.cfg.general["discord_target"] == "x" and a.cfg.moments["baron"].cooldown == 9
    assert a._apply_ui_pending("not json") == 0 and a._apply_ui_pending(None) == 0
    a.window, a.window_ok = types.SimpleNamespace(evaluate_js=lambda js: '[["general.discord_target", "y"]]'), True
    assert a._pull_ui_pending() == 1 and a.cfg.general["discord_target"] == "y"

    def hang(js):
        threading.Event().wait(5)
    a.window = types.SimpleNamespace(evaluate_js=hang)
    import time
    t0 = time.monotonic()
    assert a._pull_ui_pending(timeout=0.2) == 0 and time.monotonic() - t0 < 2      # 界面线程被占着：不卡住关窗口


# ================================================================ S6：部署错误给界面 reason
def test_relay_state_reason(appdir):
    a = make_app()
    a.relay_job = {"active": False, "step": "x", "error": "api", "detail": "Authentication error 10000", "url": ""}
    j = call(a, "relay_state")["data"]
    assert j["reason"] == "bad_token" and j["message"]
    a.relay_job = {"active": False, "step": "x", "error": "network", "detail": "", "url": ""}
    assert call(a, "relay_state")["data"]["reason"] == "network"
