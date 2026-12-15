"""WS3 Discord 机器人：主消息（Components V2，干净、每人两个按钮）、详情 / 六维图包、交给中转的请求（假 Discord / 假中转）、
发送失败退回 Webhook、设置页的邀请链接 / 交互端点地址。"""
import base64
import json
import os
import sys
import types

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ws3_games as G  # noqa: E402

from seamstress import broadcast  # noqa: E402
from seamstress import discord_bot as D  # noqa: E402
from seamstress import postgame as P  # noqa: E402

TOKEN = "MTA" + "a" * 40 + ".Gx_yz-1"
APP, CHAN, PK = "123456789012345678", "234567890123456789", "ab" * 32
RELAY = "https://seamstress-relay.example.workers.dev"
BOT = {"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_app_id": APP, "discord_public_key": PK,
       "discord_channel_id": CHAN, "party_relay": RELAY, "language": "zh"}


class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body

    def json(self):
        if self._b is None:
            raise ValueError("no json")
        return self._b


class Sess:
    """假中转：记下每次请求，按顺序回放响应。"""

    def __init__(self, *resps, exc=None):
        self.resps, self.calls, self.exc = list(resps), [], exc

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        if self.exc:
            raise self.exc
        return self.resps.pop(0)


def game(seed, mode=None):
    rep = G.game(seed, mode)
    P.assign_titles(rep)
    return rep


def walk(o):
    if isinstance(o, dict):
        yield o
        for c in o.get("components") or []:
            yield from walk(c)
    elif isinstance(o, list):
        for c in o:
            yield from walk(c)


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("seed,mode", [(1, "CLASSIC"), (2, "ARAM"), (3, "CHERRY"), (4, None)])
def test_main_message_clean_and_within_limits(lang, seed, mode):
    rep = game(seed, mode)
    msg = D.message(rep, lang)
    assert msg["flags"] == D.F_V2 and msg["allowed_mentions"] == {"parse": []}
    assert D.count_components(msg["components"]) <= D.MAX_COMPONENTS
    assert D.text_total(msg) <= D.MAX_TEXT
    s = json.dumps(msg, ensure_ascii=False)
    assert "||" not in s                                   # George：不要灰色剧透块
    btns = [c for c in walk(msg["components"]) if c.get("type") == 2]
    mine = D.members(rep)
    assert len(btns) == 2 * len(mine) + 2                  # R210：最后一行 = 全场排名 + 成就（成就永远在最后）
    assert [b["custom_id"] for b in btns[-2:]] == ["ss|{K}|0|t", "ss|{K}|0|a"]
    for i in range(len(mine)):
        cids = [b["custom_id"] for b in btns[:-2] if b["custom_id"].startswith(f"ss|{{K}}|{i}|")]
        assert cids == [f"ss|{{K}}|{i}|r", f"ss|{{K}}|{i}|d"]
    labels = {b["label"] for b in btns}
    assert labels == ({"八维图", "详情", "全场排名", "成就"} if lang == "zh" else {"Eight stats", "Details", "Lobby ranking", "Achievements"})
    for p in mine:                                       # 每人的播报称号出现在主消息里
        assert p.btitle and broadcast.text(p.btitle, lang) in s


def test_message_fits_with_long_names():
    rep = game(5, "CLASSIC")
    for p in rep.players:
        p.name = "名" * 16 + p.name
    msg = D.message(rep, "zh")
    assert D.text_total(msg) <= D.MAX_TEXT and D.count_components(msg["components"]) <= D.MAX_COMPONENTS
    # 超长时裁剪不会删掉任何一个人的按钮
    assert sum(1 for c in walk(msg["components"]) if c.get("type") == 2) == 2 * len(D.members(rep)) + 2


def test_fit_drops_low_priority_first():
    blocks = [(D._text("head"), 0), (D._text("x" * 3000), 1), (D._text("y" * 2000), 4), (D._text("-# foot"), 5)]
    D._fit(blocks)
    assert [b["content"][:4] for b, _l in blocks] == ["head", "xxxx"]
    blocks = [(D._text("z" * 5000), 0)]
    D._fit(blocks)
    assert D._text_len(blocks) <= D.TEXT_BUDGET and blocks[0][0]["content"].endswith("…")


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_detail_short_and_full(lang):
    rep = game(7, "CLASSIC")
    p = D.members(rep)[0]
    short, full = D.detail(p, rep, lang)
    assert broadcast.text(p.btitle, lang) in short and broadcast.how(p.btitle, lang) in short
    assert len(short) <= 3900 and len(full) <= 3900
    from seamstress import score8
    for k in P.SIX:
        if k in (rep.score8 or {}).get("na", []):
            continue
        assert P.six_label(k, rep.mode, lang) in short
        for mid, raw, n in p.subs[k]:
            assert f"{score8.label(mid, lang)} `{score8.fmt(mid, raw)}` · {int(round(n * 100))}" in full
    assert score8.label("kp", lang) not in short           # 子指标只在展开后


def test_bundle_has_images_and_no_secrets():
    rep = game(8, "CLASSIC")
    b = D.bundle(rep, dict(BOT))
    assert b["channel_id"] == CHAN and b["app_id"] == APP and b["public_key"] == PK and b["ttl_days"] == D.TTL_DAYS
    assert len(b["players"]) == len(D.members(rep))
    png = base64.b64decode(b["players"][0]["png"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    from PIL import Image
    import io
    w, h = Image.open(io.BytesIO(png)).size
    assert w >= 900                                     # 高清单人图（3 倍）
    assert TOKEN not in json.dumps(b)                   # token 只放在请求头里
    assert set(b["labels"]) == {"radar_title", "expand", "collapse", "expired", "no_image"}
    nb = D.bundle(rep, {**BOT, "discord_radar": False})
    assert all(p["png"] == "" for p in nb["players"])


def test_post_success_and_request_shape():
    s = Sess(Resp(200, {"ok": True, "key": "a" * 24}))
    ok, err = D.post(BOT, {"channel_id": CHAN, "public_key": PK}, session=s)
    assert ok and err == ""
    c = s.calls[0]
    assert c["url"] == RELAY + "/discord/post" and c["headers"] == {"Authorization": "Bot " + TOKEN}


@pytest.mark.parametrize("resp,err", [
    (Resp(401, {"error": "bad_token"}), "bad_token"),
    (Resp(400, {"error": "public_key_mismatch"}), "public_key_mismatch"),
    (Resp(403, {"error": "discord", "status": 403}), "discord 403"),
    (Resp(404, None), "discord_not_enabled"),              # 旧中转：没有 /discord/ 路由
    (Resp(501, {"error": "discord_not_enabled"}), "discord_not_enabled"),
    (Resp(502, None), "HTTP 502"),
])
def test_post_errors(resp, err):
    ok, e = D.post(BOT, {"channel_id": CHAN}, session=Sess(resp))
    assert not ok and e == err
    assert e.split(" ")[0] in D.ERRORS or e.startswith("HTTP")


def test_post_local_validation_and_network():
    assert D.post({**BOT, "party_relay": "http://x"}, {"channel_id": CHAN}, session=Sess()) == (False, "no_relay")
    assert D.post({**BOT, "discord_bot_token": "short"}, {"channel_id": CHAN}, session=Sess()) == (False, "bad_settings")
    assert D.post(BOT, {"channel_id": "abc"}, session=Sess()) == (False, "bad_settings")
    assert D.post(BOT, {"channel_id": CHAN, "public_key": "zz"}, session=Sess()) == (False, "public_key_mismatch")
    ok, e = D.post(BOT, {"channel_id": CHAN}, session=Sess(exc=requests.ConnectionError()))
    assert not ok and e == "network: ConnectionError"


def test_configured_invite_endpoint():
    assert D.configured(BOT)
    assert not D.configured({**BOT, "discord_mode": "webhook"})
    assert not D.configured({**BOT, "discord_channel_id": "#general"})
    assert not D.configured({**BOT, "party_relay": ""})
    u = D.invite_url(APP)
    assert u == f"https://discord.com/oauth2/authorize?client_id={APP}&scope=bot&permissions=52224"
    assert D.INVITE_PERMS == 1024 | 2048 | 16384 | 32768     # 查看频道 / 发送消息 / 嵌入链接 / 附加文件
    assert D.invite_url("abc") == ""
    assert D.endpoint_url(RELAY + "/") == RELAY + "/discord/interactions"
    assert D.endpoint_url("http://insecure") == ""


def _pg(tmp_path, general):
    return P.PostGame(types.SimpleNamespace(general=general), str(tmp_path / "hof.json"))


def test_send_bot_ok_skips_webhook(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "post", lambda g, data, **kw: (sent.append(data), (True, ""))[1])
    monkeypatch.setattr(P, "post_discord", lambda *a, **kw: pytest.fail("webhook must not be used"))
    pg = _pg(tmp_path, dict(BOT))
    assert pg.send(game(9, "CLASSIC")) == (True, "")
    assert sent and sent[0]["message"]["flags"] == D.F_V2


def test_send_bot_failure_falls_back_to_webhook(tmp_path, monkeypatch):
    hook = "https://discord.com/api/webhooks/1/abc"
    monkeypatch.setattr(D, "post", lambda g, data, **kw: (False, "bad_token"))
    got = []
    monkeypatch.setattr(P, "post_discord", lambda url, pl, png=None, **kw: (got.append((url, pl)), (True, ""))[1])
    pg = _pg(tmp_path, {**BOT, "discord_hooks": [{"name": "x", "url": hook}], "discord_radar": False})
    assert pg.send(game(10, "CLASSIC")) == (True, "")
    assert got[0][0] == hook and "embeds" in got[0][1] and "||" not in json.dumps(got[0][1], ensure_ascii=False)


def test_send_webhook_mode_never_calls_bot(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "post", lambda *a, **kw: pytest.fail("bot must not be used in webhook mode"))
    monkeypatch.setattr(P, "post_discord", lambda url, pl, png=None, **kw: (True, ""))
    pg = _pg(tmp_path, {**BOT, "discord_mode": "webhook", "discord_hooks": [{"name": "x", "url": "https://discord.com/api/webhooks/1/abc"}],
                        "discord_radar": False})
    assert pg.send(game(11, "CLASSIC")) == (True, "")


def test_send_bot_test_uses_unsaved_values(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(D, "post", lambda g, data, **kw: (seen.append((g, data)), (True, ""))[1])
    pg = _pg(tmp_path, {"language": "en", "discord_mode": "webhook"})
    assert pg.send_bot_test({k: BOT[k] for k in ("discord_bot_token", "discord_app_id", "discord_public_key",
                                                 "discord_channel_id", "party_relay")}) == (True, "")
    g, data = seen[0]
    assert g["discord_mode"] == "bot" and data["channel_id"] == CHAN and pg.cfg.general["discord_mode"] == "webhook"
    assert pg.send_bot_test({"party_relay": ""}) == (False, "no_relay")
    assert pg.send_bot_test({"party_relay": RELAY}) == (False, "bad_settings")


def test_bot_settings_not_in_presets():
    from seamstress import presets
    for k in ("discord_mode", "discord_bot_token", "discord_app_id", "discord_public_key", "discord_channel_id"):
        assert k in presets.EXCLUDE
