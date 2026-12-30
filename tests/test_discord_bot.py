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
from seamstress import charts  # noqa: E402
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
    """R210 round 2（ui-spec v5 §2.2）：主消息 = 整卡一张图 + 下拉框 + 一行按钮；没有文字标题 / 页脚 / emoji。
    整卡画不出来（没有图）→ 文字版：标题行 + 一人一行（名次 · 名字 · 称号 · 评分）+ `> 一句话`。"""
    from seamstress import charts, score8
    rep = game(seed, mode)
    arena = rep.mode == "CHERRY"
    msg = D.message(rep, lang)
    assert msg["flags"] == D.F_V2 and msg["allowed_mentions"] == {"parse": []}
    assert D.count_components(msg["components"]) <= 16 <= D.MAX_COMPONENTS
    assert D.text_total(msg) <= 1500 <= D.MAX_TEXT
    s = json.dumps(msg, ensure_ascii=False)
    assert "||" not in s and not P.EMOJI_RE.search(s) and "###" not in s and "## " not in s
    mine = D.members(rep)
    assert mine == P.squad(rep) and len(mine) == (2 if arena else 5)
    comps = msg["components"][0]["components"]
    assert msg["components"][0]["accent_color"] == P.accent(rep) and comps[0]["type"] == 10
    core = comps[0]["content"].split("\n")                 # 没有图 → 文字版
    assert core[0].startswith("**") and len(core) == 1 + len(mine) and not any(x.startswith("> ") for x in core)
    assert D.line_count(msg) <= 1 + len(mine) <= 20
    for p, ln in zip(mine, core[1:]):                      # 一人一行，行末是这名玩家的短评（不带任何标签）
        cm = P.DTEXT[lang]["cm_q"].format(s=P.md_escape(P.comment_of(p, rep, lang)))
        assert ln.startswith(f"`{p.grank}` **{P.name_text(p.name)}**") and ln.endswith(" · " + score8.disp_text(p.total) + " · " + cm)
        assert p.btitle and broadcast.text(p.btitle, lang) in ln
    sel = [c for c in walk(msg["components"]) if c.get("type") == 3]
    assert len(sel) == 1 and sel[0]["custom_id"] == "ss|{K}|0|s"
    rows = D.members_rows(rep, lang)                       # 下拉框 = list_order：峡谷 / 大乱斗 = 我们这一队；斗魂 = 全场
    assert len(rows) == (len(rep.players) if arena else len(mine))
    assert [o["value"] for o in sel[0]["options"]] == [str(i) for i in range(len(rows))]
    if not arena:
        assert [o["label"] for o in sel[0]["options"]] == [f"{p.grank} · {p.name.split('#')[0]}" for p in mine]
    for o, r in zip(sel[0]["options"], rows):
        assert o["description"].endswith(score8.disp_text(r["total"])) and r["title"] in o["description"] and len(o["description"]) <= 100
    btns = [c for c in walk(msg["components"]) if c.get("type") == 2]
    # 成就永远最后（2026-12-18：路人的隐藏称号不算，"我"没有成就时不出这个按钮）
    assert [b["custom_id"] for b in btns] == ([] if arena else ["ss|{K}|0|t"]) + (["ss|{K}|0|a"] if P.ach_count(rep) else [])
    if not arena:                                          # 2026-12-19：「全场 N 人」→「全场排名」（不带人数）
        assert btns[0]["label"] == ("全场排名" if lang == "zh" else "Full ranking")
    for word in ("敌方阵容", "Enemy team", "各维度最高", "SEAMSTRESS", "AI"):           # 其余内容不在主消息里
        assert word not in s
    # 有图：整卡一张图（带替代文字），0 个 Text Display，然后下拉框和按钮
    # 2026-12-19：即使 images 里还有旧的 matrix，也不再出 [八维对比]（m）按钮；[押注]（x）文案去掉「· 单挑」
    m2 = D.message(rep, lang, images=("card", "matrix"), extra=True, alt="ALT")
    inner = m2["components"][0]["components"]
    assert [c["type"] for c in inner] == [12, 1, 1] and D.text_total(m2) == 0
    assert inner[0]["items"] == [{"media": {"url": "{IMG}/card.png"}, "description": "ALT"}]
    assert [b["custom_id"][-1] for b in walk(m2["components"]) if b.get("type") == 2] == ([] if arena else ["t"]) + ["x"] + (["a"] if P.ach_count(rep) else [])
    assert [b["label"] for b in walk(m2["components"]) if b.get("type") == 2 and b["custom_id"][-1] == "x"] == [("押注" if lang == "zh" else "Bets")]
    # 署名：整卡（和走势）后面一行 -# 小字，在下拉框 / 按钮之前
    m4 = D.message(rep, lang, images=("card",), sign="-# SIGN")
    kinds = [(c["type"], c.get("content")) for c in m4["components"][0]["components"]]
    assert kinds[0][0] == 12 and kinds[1] == (10, "-# SIGN")
    assert D.message(rep, lang, images=("card",), ach=False)["components"][0]["components"][-1]["components"][-1]["custom_id"][-1] != "a"
    # 整卡失败但曲线分图画出来了：文字版 + 曲线
    m3 = D.message(rep, lang, images=("curve",))
    assert [c["type"] for c in m3["components"][0]["components"]][:2] == [10, 12]


def test_message_fits_with_long_names_and_escapes_markdown():
    rep = game(5, "CLASSIC")
    for p in rep.players:
        p.name = "名" * 16 + p.name
    rep.mine[0].name = "**x** _y_ `z` [a](http://b) #h"
    for level in (3, 2, 1):
        msg = D.message(rep, "zh", level=level)
        assert D.text_total(msg) <= D.MAX_TEXT and D.count_components(msg["components"]) <= D.MAX_COMPONENTS
        core = msg["components"][0]["components"][0]["content"]                  # 文字里转义（下拉框 / 按钮的标签是纯文本，不用）
        assert r"\*\*x\*\* \_y\_ \`z\` \[" in core and "http://b" not in core and "名" * 15 + "…" in core   # D20；名字截到 16 个字符
        n_d = sum(1 for c in walk(msg["components"]) if c.get("type") == 2 and c["custom_id"].endswith("|d"))
        assert n_d == (0 if level == 3 else len(D.members(rep)))                 # 旧中转：每人一个"详情"按钮，一个不少
    rep.mine[1].name = "@everyone <@123456789012345678>"
    msg = D.message(rep, "zh")
    assert msg["allowed_mentions"] == {"parse": []}
    b = D.bundle(rep, dict(BOT))
    assert all(len(p["name"]) <= 32 for p in b["players"]) and D.text_total(b["alt"]["1"]) <= D.MAX_TEXT


def test_enforce_is_a_hard_guard():
    msg = {"flags": D.F_V2, "components": [{"type": 17, "components": [D._text("head"), D._text("x" * 3000), D._text("y" * 2000),
                                                                      D._text("-# foot")]}]}
    D.enforce(msg)
    comps = msg["components"][0]["components"]
    assert D.text_total(msg) <= D.TEXT_BUDGET and comps[0]["content"] == "head" and comps[-1]["content"] != "-# foot"
    assert comps[1]["content"].endswith("…")
    many = {"flags": D.F_V2, "components": [{"type": 17, "components": [D._text("t")] + [
        {"type": 1, "components": [D._btn("b", f"ss|{{K}}|{i}|d")]} for i in range(40)]}]}
    D.enforce(many)
    assert D.count_components(many["components"]) <= D.MAX_COMPONENTS
    ok = D.message(game(1, "CLASSIC"), "zh")
    before = json.dumps(ok, ensure_ascii=False)
    assert json.dumps(D.enforce(ok), ensure_ascii=False) == before              # 在上限内的消息不动


def test_remake_message_is_one_line():
    rep = game(1, "CLASSIC")
    rep.length = 200
    P.assign_titles(rep)
    assert rep.score8["remake"] and not P.rated(rep)
    msg = D.message(rep, "zh", images=("card", "curve"))
    s = json.dumps(msg, ensure_ascii=False)
    assert "重开" in s and '"type": 12' not in s and '"type": 2,' not in s and '"type": 3,' not in s
    assert D.line_count(msg) == 2 and msg["components"][0]["accent_color"] == P.ACCENT["none"]
    b = D.bundle(rep, dict(BOT))
    assert b["images"] == {} and b["players"] == [] and b["comments"]["status"] in ("failed", "ok")
    pl, files = P.webhook_v2(rep, "zh", {})
    assert files == [] and len(pl["components"]) == 1 and "重开" in json.dumps(pl, ensure_ascii=False)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_detail_short_and_full(lang):
    """下拉框回执的文字：`**称号** · 条件` + `> 一句话` + 逐维一行 `输出 **14.8** · 队内 1 · 全场 #1/10`；展开后多出小维度的原值。"""
    from seamstress import charts, score8
    rep = game(7, "CLASSIC")
    rows = D.members_rows(rep, lang)
    p = D.members(rep)[0]
    r = rows[0]
    assert r["key"] == p.key
    short, full = D.detail(r, p, rep, lang, rows, P.comment_of(p, rep, lang))
    lines = short.split("\n")
    assert lines[0] == f"**{broadcast.text(p.btitle, lang)}** · {broadcast.how(p.btitle, lang)}"
    assert lines[1] == "> " + P.md_escape(rep.comments[lang][p.key])
    assert len(short) <= 3900 and len(full) <= 3900
    axes = [k for k in P.SIX if k not in (rep.score8 or {}).get("na", [])]
    from seamstress import playstyle
    bl = playstyle.breakdown_text(p.brk, lang)              # 评分 v4：峡谷有一行「打法 · 强项 · 短板」
    assert bl and lines[2] == "-# " + bl
    assert len(lines) == 3 + len(axes)
    for k, ln in zip(axes, lines[3:]):
        lab = charts.AXIS_SHORT[lang][k]
        team_rank = 1 + sum(1 for q in P.squad(rep) if q.six[k] > p.six[k])
        want = f"{lab} **{score8.disp_text(p.six[k])}** · " + ("队内 %d · 全场 #%d/10" if lang == "zh" else "team %d · game #%d/10") % (team_rank, p.ranks[k])
        assert ln == want
        for mid, raw, _n in p.subs[k]:
            name, text = score8.sub_text(mid, raw, lang, {"k": p.kills, "d": p.deaths, "a": p.assists})
            line = f"-# {name} {text}"
            assert (line in full) == (mid not in score8.PUBLIC_HIDE)
    assert score8.label("kp", lang) not in short           # 小维度只在展开后
    assert "/100" not in full and "0–100" not in full and not P.EMOJI_RE.search(full)
    # 未评分（挂机）：只有称号 + 一句"未评分"
    r2 = dict(r, scored=False)
    assert D.detail(r2, p, rep, lang, rows)[0].endswith(D.BTEXT[lang]["unrated"])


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
    assert w == 1200 and h == 900                       # 单人雷达卡：400u × 300u，导出 ×3
    assert TOKEN not in json.dumps(b)                   # token 只放在请求头里
    assert set(b["labels"]) == {"radar_title", "radar", "expand", "collapse", "expired", "no_image", "matrix_title"}
    assert set(b["images"]) == {"card"} and set(b["alt"]) == {"1", "2", "3", "4"}      # 2026-12-19：不再有维度对比图
    cw, ch = Image.open(io.BytesIO(base64.b64decode(b["images"]["card"]))).size
    # 横版整卡（方案乙，带维度条）：550u × ≤ dims.max_h
    assert cw == 1650 and ch <= 3 * charts.S["wide"]["dims"]["max_h"] and b["card"]["layout"] == "wide" and b["card"]["h"] * 3 == ch
    gal = b["message"]["components"][0]["components"][0]
    assert gal["type"] == 12 and gal["items"][0]["media"]["url"] == "{IMG}/card.png" and gal["items"][0]["description"]
    assert gal["items"][0]["description"].count("「") == 5 and "短评：" in gal["items"][0]["description"]
    assert b["comments"] == {"status": "ok", "lang": "zh"} and b["card"]["comment_rows"] == 5 and b["card"]["rev"] == "cm"
    assert all(p["comment"] and p["comment"] in gal["items"][0]["description"] for p in b["players"])
    assert [p["comment"] for p in b["players"]] == [rep.comments["zh"][p.key] for p in D.members(rep)]   # 语音播报读同一句
    assert "match_id" not in b and D.bundle(rep, dict(BOT), dedup=True)["match_id"] == str(rep.game_id)
    assert b["mtext"] == ""                             # 2026-12-19：各维最高两行不再生成（旧中转的 m 路由收空串）
    nb = D.bundle(rep, {**BOT, "discord_radar": False})
    assert all(p["png"] == "" for p in nb["players"]) and nb["images"] == {}
    assert nb["message"]["components"][0]["components"][0]["type"] == 10          # 关了图 → 文字版
    tall = D.bundle(rep, {**BOT, "discord_card_layout": "tall"})
    tw, th = Image.open(io.BytesIO(base64.b64decode(tall["images"]["card"]))).size
    # 竖版也带维度条 + 本队雷达（第 2 个 PR；reviewer 1219 字号 17u、雷达 R 86u 后峡谷 5 人全有短评 = 1360u）：上限 = 实际 + 20u
    assert tw == 1200 and th <= 3 * 1380 and tall["card"]["layout"] == "tall"
    off = D.bundle(rep, {**BOT, "discord_comments": "off", "discord_achievements": "off"})
    assert off["comments"]["status"] == "off" and off["card"]["comment_rows"] == 0 and off["card"]["rev"] == "base"
    assert off["card"]["h"] < b["card"]["h"] <= charts.REPORT_STYLE["card_wide"]["dims"]["max_h"] and off["ach"] == "" and off["has_ach"] is False
    assert D.bundle(rep, {**BOT, "discord_ai_line": "off"})["card"]["comment_rows"] == 0          # 旧键按同值迁移
    assert all(p["comment"] == "" for p in off["players"]) and "|0|a" not in json.dumps(off["message"])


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
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (sent.append(data), (True, "", {}))[1])
    monkeypatch.setattr(P, "post_discord", lambda *a, **kw: pytest.fail("webhook must not be used"))
    pg = _pg(tmp_path, dict(BOT))
    assert pg.send(game(9, "CLASSIC")) == (True, "")
    assert sent and sent[0]["message"]["flags"] == D.F_V2


def test_send_bot_failure_falls_back_to_webhook(tmp_path, monkeypatch):
    hook = "https://discord.com/api/webhooks/1/abc"
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (False, "bad_token", {}))
    got = []
    monkeypatch.setattr(P, "post_discord", lambda url, pl, png=None, **kw: (got.append((url, pl, kw)), (True, ""))[1])
    pg = _pg(tmp_path, {**BOT, "discord_hooks": [{"name": "x", "url": hook}], "discord_radar": False})
    assert pg.send(game(10, "CLASSIC")) == (True, "")
    assert got[0][0] == hook and "embeds" in got[0][1] and got[0][2]["v2"][0]["flags"] == P.F_V2


def test_send_webhook_mode_never_calls_bot(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "post", lambda *a, **kw: pytest.fail("bot must not be used in webhook mode"))
    monkeypatch.setattr(P, "post_discord", lambda url, pl, png=None, **kw: (True, ""))
    pg = _pg(tmp_path, {**BOT, "discord_mode": "webhook", "discord_hooks": [{"name": "x", "url": "https://discord.com/api/webhooks/1/abc"}],
                        "discord_radar": False})
    assert pg.send(game(11, "CLASSIC")) == (True, "")


def test_send_bot_test_uses_unsaved_values(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (seen.append((g, data)), (True, "", {}))[1])
    pg = _pg(tmp_path, {"language": "en", "discord_mode": "webhook"})
    assert pg.send_bot_test({k: BOT[k] for k in ("discord_bot_token", "discord_app_id", "discord_public_key",
                                                 "discord_channel_id", "party_relay")}) == (True, "")
    g, data = seen[0]
    assert g["discord_mode"] == "bot" and data["channel_id"] == CHAN and pg.cfg.general["discord_mode"] == "webhook"
    assert pg.send_bot_test({"party_relay": ""}) == (False, "no_relay")
    # 2.2 flow：缺什么就报什么（没 token → bad_token；没频道 → bad_channel），界面翻成对应的人话
    assert pg.send_bot_test({"party_relay": RELAY}) == (False, "bad_token")
    assert pg.send_bot_test({"party_relay": RELAY, "discord_bot_token": BOT["discord_bot_token"]}) == (False, "bad_channel")


def test_bot_settings_not_in_presets():
    from seamstress import presets
    for k in ("discord_mode", "discord_bot_token", "discord_app_id", "discord_public_key", "discord_channel_id"):
        assert k in presets.EXCLUDE
