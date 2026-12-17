"""2.2 flow 第三轮修复（REVIEW-2 / QA-2）的后端：
R2-S1 赛后战报没发出去 → report_fail（state 带给界面）、限流回执带 scope；R2-S4 等管理员授权的待办存在后端（重启后接着等、
verifier 不进 settings / 日志、1 小时过期）；QA-2 N1 轮询的终止性错误标 fatal 并清掉待办；REVIEW-2 建议 3 apply_settings 在锁里；
R2-S3 relay_off_asked 设置键（只认 https、不进预设）。relay 的限流数值本身见 tests/relay_official_test.mjs（test_relay_official.py 跑）。"""
import contextlib
import json
import logging
import os
import sys
import time
import types

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import FakeHttpRelay, state_of  # noqa: E402
from test_discord_bot import BOT, game  # noqa: E402
from test_flow_fix2 import CH, GUILD, OFFICIAL, _use, appdir, call, make_app, official  # noqa: E402,F401

from seamstress import app as app_mod  # noqa: E402
from seamstress import atomic  # noqa: E402
from seamstress import config as config_mod  # noqa: E402
from seamstress import discord_bot as D  # noqa: E402
from seamstress import postgame as P  # noqa: E402


# ================================================================ REVIEW-2 建议 3：apply_settings 在锁里
def test_apply_settings_runs_inside_the_lock(appdir, monkeypatch):
    held = {"n": 0}
    real_lock, real_apply = atomic.file_lock, config_mod.apply_settings

    @contextlib.contextmanager
    def lock(path, *a, **k):
        with real_lock(path, *a, **k) as got:
            held["n"] += 1
            try:
                yield got
            finally:
                held["n"] -= 1
    seen = []
    cfg = config_mod.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    monkeypatch.setattr(atomic, "file_lock", lock)
    monkeypatch.setattr(config_mod, "apply_settings", lambda cfg, data: (seen.append(held["n"]), real_apply(cfg, data))[1])
    config_mod.save_settings(cfg, {"discord_target": "abc"})
    assert seen and all(n >= 1 for n in seen) and cfg.general["discord_target"] == "abc"


# ================================================================ R2-S4：等管理员授权的待办存在后端
def _relay(monkeypatch):
    return _use(monkeypatch, FakeHttpRelay(OFFICIAL, guilds={GUILD: {"name": "Tea", "channels": [{"id": CH, "name": "g"}],
                                                                    "system_channel_id": CH}}))


def test_admin_pending_survives_a_restart(appdir, official, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    relay = _relay(monkeypatch)
    a = make_app()
    assert call(a, "discord_official_pending")["data"] == {"ok": True, "pending": False}
    v = call(a, "discord_official_link")["data"]["verifier"]
    # 重启：新的 App（界面的 localStorage 没了也一样）
    b = make_app()
    p = call(b, "discord_official_pending")["data"]
    assert p["pending"] is True and p["verifier"] == v and abs(p["t0"] / 1000 - time.time()) < 5
    # verifier 不进 settings.json、不进日志
    sj = appdir / "settings.json"
    assert not sj.exists() or v not in sj.read_text(encoding="utf-8")
    assert v not in caplog.text
    assert (appdir / app_mod.OFFICIAL_PENDING_FILE).exists()
    # 管理员点了 → 轮询拿到 key → 待办清掉
    key = relay.authorize(state_of(v), GUILD)
    j = call(b, "discord_official_poll", {"verifier": v})["data"]
    assert j["ok"] and j["key"] == key
    assert call(b, "discord_official_pending")["data"]["pending"] is False
    assert not (appdir / app_mod.OFFICIAL_PENDING_FILE).exists()


def test_admin_pending_expires_and_can_be_dropped(appdir, official, monkeypatch):
    _relay(monkeypatch)
    a = make_app()
    call(a, "discord_official_link")
    assert call(a, "discord_official_pending_drop")["data"] == {"ok": True}
    assert call(a, "discord_official_pending")["data"]["pending"] is False
    call(a, "discord_official_link")
    f = appdir / app_mod.OFFICIAL_PENDING_FILE
    d = json.loads(f.read_text())
    d["t0"] = time.time() - app_mod.OFFICIAL_PENDING_S - 5                  # 一小时以前发的
    f.write_text(json.dumps(d))
    assert call(a, "discord_official_pending")["data"]["pending"] is False and not f.exists()
    f.write_text("not json")                                                 # 坏文件 = 没有
    assert call(a, "discord_official_pending")["data"]["pending"] is False


def test_self_authorize_does_not_leave_a_pending(appdir, official, monkeypatch):
    _relay(monkeypatch)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: True)
    a = make_app()
    assert call(a, "discord_official_start")["data"]["ok"]
    assert call(a, "discord_official_pending")["data"]["pending"] is False   # 自己授权：十分钟内的事，不跨重启


# ================================================================ QA-2 N1：轮询的终止性错误
def test_poll_fatal_errors_are_marked_and_clear_the_pending(appdir, official, monkeypatch):
    relay = _relay(monkeypatch)
    a = make_app()
    v = call(a, "discord_official_link")["data"]["verifier"]
    assert call(a, "discord_official_poll", {"verifier": v})["data"] == {"pending": True}           # 普通的"还没好"不算
    relay.official = False                                                    # 中转主人关了官方机器人
    j = call(a, "discord_official_poll", {"verifier": v})["data"]
    assert j["ok"] is False and j["error"] == "official_not_enabled" and j["fatal"] is True
    assert call(a, "discord_official_pending")["data"]["pending"] is False
    j = call(a, "discord_official_poll", {"verifier": "zz"})["data"]
    assert j["error"] == "bad_verifier" and j["fatal"] is True

    def down(*x, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(requests, "request", down)
    j = call(a, "discord_official_poll", {"verifier": v})["data"]
    assert j["error"] == "network" and "fatal" not in j                      # 连不上：可能一会儿就好，接着等


# ================================================================ R2-S1：限流回执带 scope；赛后战报没发出去 → report_fail
class _Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body

    def json(self):
        return self._b


def test_post_info_reports_rate_limit_scope(monkeypatch):
    g = {"discord_mode": "official", "discord_link_key": "ab" * 16, "discord_official_channel_id": CH, "relay_mode": "official"}
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", OFFICIAL)
    sess = types.SimpleNamespace(
        get=lambda url, **k: _Resp(200, {"discord": True, "discord_v": 5, "official": True}),
        post=lambda url, **k: _Resp(429, {"error": "rate_limited", "scope": "channel", "limit": 40, "per": "hour", "retry_after": 900}))
    ok, err, info = D.post_info(g, {"v": 5, "channel_id": CH, "message": {}}, session=sess)
    assert (ok, err) == (False, "rate_limited") and info == {"scope": "channel", "retry_after": 900}


def _pg(tmp_path, general):
    return P.PostGame(types.SimpleNamespace(general=general), str(tmp_path / "hof.json"))


def test_rate_limited_auto_report_is_surfaced(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (False, "rate_limited", {"scope": "channel", "retry_after": 60}))
    pg = _pg(tmp_path, dict(BOT, discord_report=True))
    assert pg.report_fail is None
    pg._auto_send(game(21, "ARAM"))
    f = pg.report_fail
    assert f["error"] == "rate_limited" and f["scope"] == "channel" and f["seq"] == 1 and time.time() - f["t"] < 5
    pg._auto_send(game(22, "ARAM"))
    assert pg.report_fail["seq"] == 2                                         # 每局一条（界面按 seq 只弹一次）
    # 下一局发出去了 → 清掉（顶栏芯片恢复）
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (True, "", {}))
    pg._auto_send(game(23, "ARAM"))
    assert pg.report_fail is None


def test_bot_error_wins_over_webhook_error(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (False, "rate_limited", {"scope": "key"}))
    monkeypatch.setattr(P, "post_discord", lambda *a, **kw: (False, "HTTP 500"))
    pg = _pg(tmp_path, {**BOT, "discord_report": True, "discord_radar": False,
                        "discord_hooks": [{"name": "x", "url": "https://discord.com/api/webhooks/1/abc"}]})
    pg._auto_send(game(24, "CLASSIC"))
    assert pg.report_fail["error"] == "rate_limited" and pg.report_fail["scope"] == "key"


def test_nothing_configured_is_not_a_failure(tmp_path, monkeypatch):
    pg = _pg(tmp_path, {"discord_report": True, "discord_mode": "webhook", "discord_hooks": []})
    pg._auto_send(game(25, "CLASSIC"))
    assert pg.report_fail is None


def test_state_carries_report_fail(tmp_path):
    from test_api_coins import _stub_app, mk
    hub, _clk = mk(tmp_path)
    hub.start()
    a = _stub_app(hub)
    assert app_mod.envelope(a.api, "state", {"cseq": 0})["data"]["report_fail"] is None        # 没有 postgame 的桩也不出错
    a.postgame = types.SimpleNamespace(report_fail={"seq": 3, "error": "rate_limited", "scope": "channel", "t": 1.0})
    assert app_mod.envelope(a.api, "state", {"cseq": 0})["data"]["report_fail"]["seq"] == 3


# ================================================================ R2-S3：官方中转上线提示问过的地址
def test_relay_off_asked_key(appdir):
    assert config_mod.DEFAULT_GENERAL["relay_off_asked"] == ""
    assert "relay_off_asked" in config_mod.NEW_GENERAL_KEYS_2_2
    from seamstress import presets
    assert "relay_off_asked" in presets.EXCLUDE
    a = make_app()
    call(a, "settings_patch", {"path": "general.relay_off_asked", "value": OFFICIAL})
    assert a.cfg.general["relay_off_asked"] == OFFICIAL
    call(a, "settings_patch", {"path": "general.relay_off_asked", "value": "javascript:alert(1)"})
    assert a.cfg.general["relay_off_asked"] == ""
