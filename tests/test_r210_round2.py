"""R210 round 2（ui-spec v6）：每人一句短评——清洗与限长、整卡的三层行与卡高、先发后编辑（机器人 / Webhook）、
以及"评分标准不对外公布"（所有别人看得到的文字里不出现评分口径）。"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import shutil
import threading
import time
import types
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import ws3_games as G  # noqa: E402
from seamstress import charts, commentary as C, discord_bot as D, postgame as P, report_skin as RS, score8 as S  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = "MTA" + "a" * 40 + ".Gx_yz-1"
BOT = {"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_app_id": "123456789012345678", "discord_public_key": "ab" * 32,
       "discord_channel_id": "234567890123456789", "party_relay": "https://seamstress-relay.example.workers.dev", "language": "zh"}
HOOK = "https://discord.com/api/webhooks/1/abc"
MID = "345678901234567890"


def rift(seed=3, timeline=True):
    g = SIM.simulate(seed=seed, v5=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"] if timeline else None, "rank": None})
    P.assign_titles(rep)
    return rep


def other(seed, mode):
    rep = G.game(seed, mode)
    P.assign_titles(rep)
    return rep


def card(rep, lang="zh", layout="wide", comments=True):
    arena = rep.mode == "CHERRY"
    rows = charts.rank_rows_from_report(rep, "all" if arena else "mine", lang)
    info: dict = {}
    png = charts.render_card(rows, charts.head_from_report(rep, lang), lang, None if arena else P.curve_of(rep), layout, info, comments)
    return png, info, rows


# ================================================================ 清洗与限长（§2.6，验收 D6）
def test_limits_and_template_pool():
    """句子池本身的规格（词表、长度、覆盖、选句准确度）在 tests/test_commentary_pool.py；这里只留上限常数。"""
    assert C.MAX_LEN == {"zh": 18, "en": 36} and len(C.load_pool()) >= 100


def test_clean_comment_rules():
    assert C.clean_comment("被单杀四次还在硬打，下把换个英雄吧。") == "被单杀四次还在硬打，下把换个英雄吧。"          # 18 字 = 上限
    assert C.clean_comment("被单杀四次还在硬打，下把真该换个英雄吧。") == "被单杀四次还在硬打"                       # 19 字：截在分句标点，逗号去掉
    assert C.clean_comment("第一句很短。第二句就一直写一直写一直写一直写") == "第一句很短。"                          # 句末标点保留
    assert C.clean_comment("一二三四五六七八九十一二三四五六七八九十") == "一二三四五六七八九十一二三四五六七…"         # 没有标点：硬截
    assert C.clean_comment("短，" + "长" * 30) == "短，" + "长" * 15 + "…"                                              # 截完不足 5 字 → 硬截
    en = C.clean_comment("Solo-killed 4x, still forcing top lane every time.", "en")
    assert en == "Solo-killed 4x" and len(C.clean_comment("W" * 50, "en")) == 36
    assert C.clean_comment("打得 😀 不错 https://x.y/z @everyone <@123> <:a:1> 哈\n哈") == "打得 不错 哈 哈"
    assert C.clean_comment("Sona酱：这把像在梦游。", name="Sona酱#NA1") == "这把像在梦游。"
    assert C.clean_comment("sona, asleep at the wheel.", "en", "Sona") == "asleep at the wheel."
    assert C.clean_comment("*粗* _斜_ >引") == "*粗* _斜_ >引"                                                          # 图里画原文
    assert P.md_escape("*粗* _斜_") != "*粗* _斜_"                                                                      # Discord 文字里转义


def test_over_long_provider_is_asked_once_more_then_cut():
    rep = rift()
    calls = []

    class Long(C.Provider):
        name = "ai"

        def generate(self, game_ctx, player_ctx, tone="roast"):
            calls.append(bool(game_ctx.get("retry")))
            return "这一句写得实在是太长了，长到一行根本放不下。" if not game_ctx.get("retry") else "重写之后还是太长太长太长太长太长太长。"
    try:
        C.PROVIDERS["ai"] = Long
        C.set_provider("ai")
        out = C.assign(rep)
        assert calls[:2] == [False, True] and out["by"] == "ai" and out["status"] == "ok"
        assert all(len(s) <= 18 for s in out["zh"].values()) and set(out["zh"]) == {p.key for p in P.squad(rep)}
    finally:
        C.PROVIDERS["ai"] = C.AIProvider
        C.set_provider("template")


def test_who_gets_a_comment():
    rep = rift()
    assert set(rep.comments["zh"]) == {p.key for p in rep.mine} and not any(p.comment for p in rep.others)
    arena = other(3, "CHERRY")
    assert set(arena.comments["zh"]) == {p.key for p in P.squad(arena)} and len(arena.comments["zh"]) == 2      # 斗魂：只有我方两人
    aram = other(2, "ARAM")
    assert len(aram.comments["zh"]) == 5
    P.squad(rep)[-1].afk = True                                                                                 # 挂机没有短评
    assert len(C.assign(rep)["zh"]) == 4


# ================================================================ 整卡（§3.6，验收 A2 / B1b）
def size(png):
    from PIL import Image
    return Image.open(io.BytesIO(png)).size


def test_card_heights_follow_the_spec_table():
    rep = rift()
    png, info, rows = card(rep)
    assert info == {"w": 550, "h": 344, "layout": "wide", "comment_rows": 5, "rev": "cm", "roast": False} and size(png) == (1650, 1032)
    png0, info0, _ = card(rep, comments=False)
    assert info0["h"] == 284 and info0["comment_rows"] == 0 and info0["rev"] == "base" and size(png0) == (1650, 852)
    rows[1]["comment"] = rows[4]["comment"] = ""                               # 5 人里 2 人没有 → 那两行收回两层，不留空
    i2: dict = {}
    charts.render_card(rows, charts.head_from_report(rep, "zh"), "zh", P.curve_of(rep), "wide", i2)
    assert i2["h"] == 344 - 2 * 12 and i2["comment_rows"] == 3
    assert card(rep, layout="tall")[1]["h"] == 685 and card(rep, layout="tall", comments=False)[1]["h"] == 575
    assert card(rift(timeline=False))[1]["h"] == 344                           # 没有时间线：排名占满全宽，卡高不变
    for lang in ("zh", "en"):
        for r, lay in ((rep, "wide"), (rep, "tall"), (other(2, "ARAM"), "wide"), (other(3, "CHERRY"), "wide"), (other(3, "CHERRY"), "tall")):
            png, info, _ = card(r, lang, lay)
            w, h = size(png)
            assert png and len(png) <= 400 * 1024 and (w, h) == (info["w"] * 3, info["h"] * 3)
            if lay == "wide":
                assert w == 1650 and h <= 1050 and w / h >= 11 / 7
            else:
                assert w == 1200 and h <= 2160


def arena_rows(n_teams, k, mine=2, comments=True, short=None):
    """斗魂 n_teams 队 × k 人的行（我方 = 第 mine 名队）；short = (名次, 人数)：那一队缺人。"""
    rows, n_all = [], n_teams * k
    for place in range(1, n_teams + 1):
        for j in range(short[1] if short and short[0] == place else k):
            i = (place - 1) * k + j
            r = charts._row(f"玩家{place}{'甲乙丙丁'[j]}", "Aurelion Sol" if i % 5 == 0 else "格温", "", "开团先锋", 80 - i * 3.5, i + 1,
                            n_all, place == mine and j == 1, False, True, {a: 50 for a in S.DIMS}, {a: 0 for a in S.DIMS},
                            group=place, place=place, mine=place == mine)
            r["comment"] = "一路开团，决胜轮只差一口血。" if comments and place == mine else ""
            rows.append(r)
    return rows


def arena_head(n_teams, k, mine=2, cut=0):
    return charts._head("place", mine, "斗魂竞技场", "", "22:10", None, False, "arena", ["kda", "dmg", "tank", "support", "cc", "survive"],
                        n_teams, "zh", k, cut)


def test_arena_card_follows_team_count_and_team_size_from_data():
    """v6.1：队数 / 每队人数 / 前 N 线都按数据。我方每人一条三层行，其他队每队一行；卡高 = 规格 §3.6.3-4 的表。"""
    table = {(6, 3): (344, 314), (8, 3): (320, 290), (8, 2): (337, 317), (6, 2): (289, 269), (4, 3): (296, 266), (4, 2): (241, 221)}
    for (n, k), (h_cm, h_no) in table.items():
        head = arena_head(n, k)
        assert head["teams"] == n and head["team_size"] == k and head["win_cut"] == n // 2
        assert head["l1"] == ["斗魂竞技场", f"{n} 队", f"每队 {k} 人", "22:10"] and head["l2"] == [f"横线以上 = 前 {n // 2}"]
        for cm, want in ((True, h_cm), (False, h_no)):
            info: dict = {}
            png = charts.render_card(arena_rows(n, k, comments=cm), head, "zh", None, "wide", info)
            w, h = size(png)
            assert info["h"] == want and info["comment_rows"] == (k if cm else 0), (n, k, cm, info)
            assert (w, h) == (1650, want * 3) and want <= 350 and 550 / want >= 11 / 7 and len(png) <= 400 * 1024
        it: dict = {}
        png = charts.render_card(arena_rows(n, k), head, "zh", None, "tall", it)
        assert it["h"] == 56 + k * 74 + (k - 1) * 4 + (n - 1) * 50 + 14 <= 720 and size(png)[0] == 1200
        rk = charts.render_rank(arena_rows(n, k), "zh", n * k, "all", head)                 # 分图：同竖版几何、无短评
        assert size(rk) == (1200, 3 * (44 + k * 52 + (k - 1) * 4 + (n - 1) * 50 + 10))
    assert arena_head(6, 3, cut=2)["win_cut"] == 2 and arena_head(6, 3, cut=6)["win_cut"] == 3   # win 标志数得出来就按它
    # 我方在不同名次、某队缺人、自定义不满队：都画得出来，高度只跟队数 / 我方行数走
    for mine in (1, 3, 4, 6):
        i1: dict = {}
        assert charts.render_card(arena_rows(6, 3, mine), arena_head(6, 3, mine), "zh", None, "wide", i1) and i1["h"] == 344
    i2: dict = {}
    assert charts.render_card(arena_rows(6, 3, short=(4, 1)), arena_head(6, 3), "zh", None, "wide", i2) and i2["h"] == 344
    i3: dict = {}
    assert charts.render_card(arena_rows(3, 3, short=(2, 2)), arena_head(3, 3), "zh", None, "wide", i3)
    assert i3["h"] == 50 + 2 * 52 + 3 + 2 * 24 + 12 and i3["comment_rows"] == 2
    segs = charts.arena_segments(charts.arena_teams(arena_rows(8, 3, 2)), 4)
    assert [s[0] for s in segs] == ["other", "mine", "other", "other"] and [p for p, _ in segs[2][1]] == [3, 4]


def test_arena_card_only_my_team_has_comments():
    rep = other(3, "CHERRY")
    _png, info, rows = card(rep)
    k = sum(1 for r in rows if r["mine"])
    assert info["h"] == 337 and info["comment_rows"] == k == 2 and sum(1 for r in rows if r["comment"]) == 2
    assert all(r["mine"] for r in rows if r["comment"])
    assert card(rep, comments=False)[1]["h"] == 317
    mine = [r for r in rows if r["mine"]]
    mine[0]["comment"] = ""                                                    # 我方一人缺：那一行收回两层
    i2: dict = {}
    charts.render_card(rows, charts.head_from_report(rep, "zh"), "zh", None, "wide", i2)
    assert i2["h"] == 337 - 10 and i2["comment_rows"] == 1


def test_arena_matrix_has_two_groups_of_team_size_columns():
    axes = ["kda", "dmg", "tank", "support", "cc", "survive"]
    for k in (2, 3):
        rows = arena_rows(6, k)
        mine, top = [r for r in rows if r["mine"]], [r for r in rows if r["place"] == 1]
        png = charts.render_matrix(mine, axes, "zh", arena_head(6, k), top)
        assert size(png) == (1200, 771 if k == 3 else 723)                              # 6 列放不下「玩家1甲」→ 列头两行（+16u）


def test_comment_is_one_line_and_cut_by_width():
    from PIL import ImageFont  # noqa: F401
    ty = charts._Type(6)
    slot = 304 - 42
    assert ty.width("被单杀四次还在硬打，下把换个英雄吧。", 13) <= slot and ty.width("Shields so thick nobody saw HP move.", 13) <= slot
    assert ty.width("被单杀四次还在硬打，下把换个英雄吧。", 17) <= 340
    wide = "WWWW WWWW, WWWWWWWW WWWWWWWW WWWWWWWW"
    cut = charts.cm_fit(ty, wide, 13, 240)
    assert ty.width(cut, 13) <= 240 and cut == "WWWW WWWW"                     # 宽字母：按宽度截在分句标点
    hard = charts.cm_fit(ty, "W" * 36, 13, 240)
    assert hard.endswith("…") and ty.width(hard, 13) <= 240
    assert charts.cm_fit(ty, "一行\n两行", 13, 240) == "一行 两行"


def test_alt_text_carries_the_comments_and_stays_under_1000():
    rep = rift()
    _png, _info, rows = card(rep)
    head = charts.head_from_report(rep, "zh")
    alt = charts.card_alt(rows, head, "zh", P.curve_of(rep))
    assert alt.count("「") == 5 and alt.count("短评：") == 1 and all(r["comment"] in alt for r in rows) and len(alt) <= 1000
    assert charts.card_alt(rows, head, "zh", P.curve_of(rep), by_ai=True).count("短评（AI 生成）：") == 1
    assert "短评" not in charts.card_alt(rows, head, "zh", P.curve_of(rep), comments=False)
    for r in rows:
        r["name"], r["title"] = "名" * 60, "称" * 90
    long = charts.card_alt(rows, head, "zh", P.curve_of(rep))
    assert len(long) <= 1000


# ================================================================ 先发后编辑（§2.6，验收 B9）
class Slow(C.Provider):
    name = "ai"
    slow = True
    gate = threading.Event()
    text = {"zh": "晚到的短评 @here <@123> 来了。", "en": "Late line @everyone arrives."}

    def generate(self, game_ctx, player_ctx, tone="roast"):
        Slow.gate.wait(5)
        return Slow.text[game_ctx.get("lang") or "zh"]


@pytest.fixture
def slow(monkeypatch):
    Slow.gate = threading.Event()
    monkeypatch.setitem(C.PROVIDERS, "ai", Slow)
    monkeypatch.setattr(C, "WAIT_S", 0.05)
    C.set_provider("ai")
    yield Slow
    Slow.gate.set()
    C.set_provider("template")


def _pg(tmp_path, general):
    return P.PostGame(types.SimpleNamespace(general=general), str(tmp_path / "hof.json"))


def _join(name):
    for t in threading.enumerate():
        if t.name == name:
            t.join(60)          # 2026-12-19：重画整卡 GIF（维度条 + 雷达轮换）要 ~8 s


def test_fast_comments_go_out_with_the_first_post(tmp_path, monkeypatch):
    rep = rift()
    sent, edits = [], []
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (sent.append(data), (True, "", {"key": "a" * 24, "message_id": MID}))[1])
    monkeypatch.setattr(D, "edit", lambda *a, **kw: (edits.append(a), (True, ""))[1])
    assert _pg(tmp_path, dict(BOT)).send(rep) == (True, "")
    assert sent[0]["card"]["comment_rows"] == 5 and sent[0]["comments"]["status"] == "ok" and not edits
    assert not any(t.name == "report-edit" for t in threading.enumerate())


def test_bot_posts_bare_card_then_edits_once_without_mentions(tmp_path, monkeypatch, slow):
    rep = rift()
    for p in rep.mine:
        p.name = "@everyone"
    P.assign_titles(rep)
    assert rep.comments["status"] == "pending" and not rep.comments["zh"]
    posts = []

    class Sess:
        def post(self, url, json=None, timeout=None, headers=None):
            posts.append((url, json))
            return types.SimpleNamespace(status_code=200, json=lambda: {"ok": True, "key": "a" * 24, "message_id": MID, "edit": True})

        def get(self, url, timeout=None):
            return types.SimpleNamespace(json=lambda: {"discord": True, "discord_v": 3})
    monkeypatch.setattr(D, "requests", Sess())
    pg = _pg(tmp_path, dict(BOT))
    assert pg.send(rep, auto=True) == (True, "")
    first = posts[0][1]
    assert posts[0][0].endswith("/discord/post") and first["card"]["comment_rows"] == 0 and first["card"]["h"] == (718 if RS.flag_on() else 614)   # 2.3 维度条：每行 +4 条；战报 UI 翻新：r13 拼旗刊头 + 第 1 名布片，708；第 1 名短评两行（通栏 88 → 98u），718
    assert first["comments"]["status"] == "pending" and all(pl["comment"] == "" for pl in first["players"])
    assert rep.report_msg["id"] == MID and rep.report_msg["rev"] == "base"
    slow.gate.set()
    _join("commentary")
    _join("report-edit")
    assert len(posts) == 2 and posts[1][0].endswith("/discord/edit") and rep.report_msg["rev"] == "cm"
    e = posts[1][1]
    assert e["key"] == "a" * 24 and e["message_id"] == MID and e["channel_id"] == BOT["discord_channel_id"] and e["card"]
    assert size(__import__("base64").b64decode(e["card"]))[0] == 1650 and size(__import__("base64").b64decode(e["card"]))[1] > first["card"]["h"] * 3  # 重新画的整卡：5 行都带短评
    assert len(__import__("base64").b64decode(e["card"])) <= P.IMG_MAX
    msg = e["message"]
    assert msg["allowed_mentions"] == {"parse": []} and msg["flags"] == D.F_V2
    comps = msg["components"][0]["components"]
    assert comps[0]["type"] == 12 and comps[0]["items"][0]["media"]["url"] == "{IMG}/cardcm.png"      # 换了图名，下拉 / 按钮还在
    assert "晚到的短评 来了。" in comps[0]["items"][0]["description"] and "短评（AI 生成）：" in comps[0]["items"][0]["description"]
    assert comps[1] == first["message"]["components"][0]["components"][1] and comps[1]["items"][0]["media"]["url"] == "{IMG}/trends.png"
    ids = [c.get("custom_id") for row in comps[2:] for c in row.get("components", [])]             # 每人走势原样重发，不随短评换图
    first_ids = [c.get("custom_id") for row in first["message"]["components"][0]["components"][2:] for c in row.get("components", [])]
    sign = [c for c in comps[2:] if c["type"] == 10]                                                # 署名行编辑后还在（2026-12-19）
    assert len(sign) == 1 and sign[0]["content"] == P.sent_line(rep, "zh")                       # 不会 @ 人：allowed_mentions 为空
    assert ids == first_ids and ids[0] == "ss|{K}|0|s"
    assert "trends" in first["images"] and all("pages" not in pl and "png" not in pl for pl in e["players"])
    s = json.dumps(e, ensure_ascii=False)
    assert "@here" not in s and "<@123>" not in s and "AI 点评" not in s                           # 短评里的提及在清洗时就删掉了
    assert all("晚到的短评 来了。" in pl["short"] for pl in e["players"])
    assert pg.edit_comments(rep) == (False, "no_message") and len(posts) == 2                     # 只编辑一次
    assert rep.comments["received_at"] <= 120


def test_webhook_edit_replaces_the_attachment(tmp_path, monkeypatch, slow):
    rep = rift()
    calls = []

    def fake(method):
        def f(url, **kw):
            calls.append((method, url, kw))
            return types.SimpleNamespace(status_code=200, json=lambda: {"id": MID})
        return f
    monkeypatch.setattr(P.requests, "post", fake("POST"))
    monkeypatch.setattr(P.requests, "patch", fake("PATCH"))
    pg = _pg(tmp_path, {"language": "zh", "discord_hooks": [{"name": "x", "url": HOOK}]})
    assert pg.send(rep) == (True, "")
    m, url, kw = calls[0]
    assert m == "POST" and url == HOOK + "?wait=true&with_components=true"
    first = json.loads(kw["data"]["payload_json"])
    name = f"card-{rep.game_id}.gif"                                    # 2.2.x：整卡附件是动图
    tr = f"trends-{rep.game_id}.png"
    assert kw["files"]["files[0]"][2] == "image/gif" and kw["files"]["files[1]"][2] == "image/png"
    assert [a["filename"] for a in first["attachments"]] == [name, tr] and "「" not in first["attachments"][0]["description"]
    assert rep.report_msg["id"] == MID and rep.report_msg["v2"] is True
    slow.gate.set()
    _join("commentary")
    _join("report-edit")
    assert len(calls) == 2
    m, url, kw = calls[1]
    assert m == "PATCH" and url == f"{HOOK}/messages/{MID}?with_components=true"
    pl = json.loads(kw["data"]["payload_json"])
    cm = f"card-{rep.game_id}-cm.gif"
    assert pl["allowed_mentions"] == {"parse": []} and pl["flags"] == P.F_V2 and "username" not in pl
    assert [a["filename"] for a in pl["attachments"]] == [cm, tr] and name not in json.dumps(pl)  # 只列新图 → 旧整卡被删；走势还在
    assert pl["components"][0]["components"][1]["items"][0]["media"]["url"] == "attachment://" + tr
    assert kw["files"]["files[0]"][0] == cm and size(kw["files"]["files[0]"][1])[0] == 1650 and len(kw["files"]["files[0]"][1]) <= P.IMG_MAX
    assert pl["components"][0]["components"][0]["items"][0]["media"]["url"] == "attachment://" + cm
    assert "晚到的短评 来了。" in pl["attachments"][0]["description"] and len(pl["components"]) == len(first["components"])
    assert rep.report_msg["rev"] == "cm" and rep.report_msg["attachment"] == cm


def test_edit_retries_once_on_429_and_gives_up_after_120_seconds(tmp_path, monkeypatch, slow):
    codes, waits = [429, 200], []

    def patch(url, **kw):
        c = codes.pop(0)
        return types.SimpleNamespace(status_code=c, json=lambda: {"retry_after": 0.7})
    monkeypatch.setattr(P.requests, "patch", patch)
    assert P.edit_discord(HOOK, MID, {"flags": P.F_V2, "components": []}, [("card-1-cm.png", b"x")], sleep=waits.append) == (True, "")
    assert waits == [0.7] and not codes
    assert P.edit_discord(HOOK, "nope", {}, [])[0] is False
    # 第 121 秒才到 → 不编辑
    rep = rift()
    monkeypatch.setattr(C, "EDIT_S", 0.05)
    monkeypatch.setattr(D, "post_info", lambda g, data, **kw: (True, "", {"key": "a" * 24, "message_id": MID}))
    edits = []
    monkeypatch.setattr(D, "edit", lambda *a, **kw: (edits.append(a), (True, ""))[1])
    pg = _pg(tmp_path, dict(BOT))
    assert pg.send(rep) == (True, "")
    _join("report-edit")
    assert not edits and rep.comments["status"] == "late" and rep.report_msg["rev"] == "base"
    slow.gate.set()
    _join("commentary")
    assert not edits


def test_comments_setting_and_migration():
    from seamstress import config
    assert config.DEFAULT_GENERAL["discord_comments"] == "on"
    assert P.comments_setting({}) and not P.comments_setting({"discord_comments": "off"})
    assert not P.comments_setting({"discord_ai_line": "off"}) and P.comments_setting({"discord_ai_line": "off", "discord_comments": "on"})
    rep = rift()
    pack = P.card_bundle(rep, "zh", {"discord_comments": "off"})
    assert pack["status"] == "off" and pack["info"]["comment_rows"] == 0 and "「" not in pack["alt"]
    assert "「" not in P.text_fallback(rep, "zh", False) and P.text_fallback(rep, "zh").count("「") == 5


# ================================================================ 评分标准不对外公布（owner；验收 B1c / B1d / §9.3）
SCALE_PHRASES = ("0–100", "0-100", "0~100", "/ 100", "/100", "3.0–16.0", "3.0-16.0", "3–16", "3-16", "基线", "加权", "权重", "竖刻度",
                 "同分路平均", "平均分", "分路加权", "baseline", "weight", "out of 100", "out of 16", "0 to 100", "3.0 to 16.0",
                 "AI 点评", "AI comment", "AI 评价")


# 短评池里的日常说法（不是在解释评分口径）：扫描前先拿掉。池子本身另有测试（tests/test_commentary_pool.py）禁止写评分 / 名次数字。
IDIOMS = ("real weight to it", "pulled your weight", "dead weight")


def _scan(s: str) -> list:
    low = s.lower()
    for i in IDIOMS:
        low = low.replace(i, "")
    return [p for p in SCALE_PHRASES if p.lower() in low]


def visible_strings(rep, lang):
    """一局战报里别人看得到的全部文字：机器人三代主消息、下拉 / 按钮回执、Webhook V2、embed 降级、文字兜底、替代文字。"""
    out = []
    b = D.bundle(rep, {**BOT, "language": lang})
    out.append(json.dumps([b["message"], b["alt"], b["labels"]], ensure_ascii=False))
    out += [pl["short"] + "\n" + pl["full"] for pl in b["players"]] + [b["board"], b["ach"], b["extra"], b["mtext"]]
    v2, _files = P.webhook_v2(rep, lang, {})
    out.append(json.dumps(v2, ensure_ascii=False))
    pl, _f = P.with_images(rep, P.discord_payload(rep, lang), lang)
    out.append(json.dumps({k: v for k, v in pl.items() if k != "_plain"}, ensure_ascii=False) + json.dumps(pl.get("_plain"), ensure_ascii=False))
    out.append(P.text_fallback(rep, lang))
    return out


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_no_scoring_standard_in_anything_others_can_see(lang):
    reps = [rift(), rift(5, timeline=False), other(2, "ARAM"), other(3, "CHERRY"), P.sample_report()]
    for rep in reps:
        for s in visible_strings(rep, lang):
            hit = _scan(s)
            assert not hit, (hit, s[:300])
    # 图里画的固定文字（charts.TEXT / 轴名 / 分路）和短评模板
    fixed = json.dumps([charts.TEXT, charts.AXIS_SHORT, charts.ROLE_SHORT, D.BTEXT, [[ln["zh"], ln["en"]] for ln in C.load_pool()]], ensure_ascii=False).lower()
    fixed = fixed.replace("短评（ai 生成）", "").replace("(ai-generated)", "")
    for name in ("我方平均", "敌方平均", "队伍平均"):       # v6.3 走势图里两条队伍线的名字（线名，不是评分口径）
        fixed = fixed.replace(name, "")
    assert not _scan(fixed) and "平均" not in fixed, [w for w in ("平均",) if w in fixed] + _scan(fixed)
    # "average" 只许出现在短评里形容这个人这一局（"an average game"），不许出现在图的固定文字里
    assert "average" not in json.dumps([charts.TEXT, charts.AXIS_SHORT, charts.ROLE_SHORT, D.BTEXT]).lower()


def test_no_scoring_standard_in_the_app_panel_strings():
    """App 战报面板 / 回顾页的文案（i18n.js 里 db_* / rc_* / dc_* / set_dc_* 键，全部语言）不解释评分口径。"""
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    prog = ("const fs=require('fs'),vm=require('vm');const c={};vm.createContext(c);"
            "vm.runInContext(fs.readFileSync(process.argv[1],'utf8')+';globalThis.o=I18N',c);process.stdout.write(JSON.stringify(c.o))")
    i18n = json.loads(subprocess.run([node, "-e", prog, os.path.join(ROOT, "seamstress", "ui", "i18n.js")],
                                     capture_output=True, text=True, check=True).stdout)
    bad = []
    for lang, table in i18n.items():
        for k, v in table.items():
            if not k.startswith(("db_", "rc_", "dc_", "set_dc_", "s8_", "ax_")) or not isinstance(v, str):
                continue
            low = v.lower()
            bad += [(lang, k, p) for p in SCALE_PHRASES if p.lower() in low]
    assert not bad, bad[:20]


def test_card_layout_is_stored_per_target():
    """整卡版式按推送目标分别存：Webhook 自己写了就用它的，没写跟全局；机器人频道用全局。"""
    u1, u2 = "https://discord.com/api/webhooks/1/aaa", "https://discord.com/api/webhooks/2/bbb"
    g = {"discord_card_layout": "wide", "discord_hooks": [{"name": "a", "url": u1, "layout": "tall"}, {"name": "b", "url": u2},
                                                          {"name": "c", "url": u2 + "c", "layout": "sideways"}]}
    hs = P.hooks(g)
    assert hs[0]["layout"] == "tall" and "layout" not in hs[1] and "layout" not in hs[2]
    assert P.hook_general(g, u1)["discord_card_layout"] == "tall"
    assert P.hook_general(g, u2) is g and P.hook_general(g, "") is g
    assert g["discord_card_layout"] == "wide"


def test_select_keeps_my_team_when_the_lobby_is_over_25():
    rows = arena_rows(8, 4, mine=8)                       # 32 人，我方排在最后
    opts = D._select(rows, "zh", 6, True)["components"][0]["options"]
    vals = [int(o["value"]) for o in opts]
    assert len(opts) == 25 and vals == sorted(vals) and {28, 29, 30, 31} <= set(vals) and vals[:21] == list(range(21))
    assert len(D._select(arena_rows(6, 3), "zh", 6, True)["components"][0]["options"]) == 18
