"""R210 round 3（ui-spec v6.2）：并列按显示的分、每人走势、维度明细、下拉回执、旧中转降级、事件标签锚定、对比图列头两行、
分路 / 位置全称、App 面板的数据。短评线池的测试在 test_commentary_pool.py，中转（node）在 relay_discord_test.mjs。"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ws3_games as G  # noqa: E402
from seamstress import charts, debrief, discord_bot as D, postgame as P, score8 as S  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

TOKEN = "MTA" + "a" * 40 + ".Gx_yz-1"
BOT = {"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_app_id": "123456789012345678", "discord_public_key": "ab" * 32,
       "discord_channel_id": "234567890123456789", "party_relay": "https://seamstress-relay.example.workers.dev", "language": "zh"}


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


@pytest.fixture(scope="module")
def rep():
    return rift()


@pytest.fixture(scope="module")
def bundle(rep):
    return D.bundle(rep, dict(BOT))


def size(png):
    from PIL import Image
    return Image.open(io.BytesIO(png)).size


def walk(o):
    if isinstance(o, list):
        for x in o:
            yield from walk(x)
    elif isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)


# ================================================================ 并列：显示的分相同 = 同一名次（复测 3）
def _tied_pair():
    """两个不同的内部分，显示出来是同一个数。"""
    for i in range(600, 800):
        a, b = i / 10, i / 10 + 0.3
        if a != b and S.disp_text(a) == S.disp_text(b):
            return a, b
    raise AssertionError("no pair")


def test_equal_displayed_scores_share_a_rank():
    a, b = _tied_pair()
    assert S.rank_display([80.0, b, a, 30.0]) == [1, 2, 2, 4]                  # 并列占位：下一名跳过
    assert S.rank_display([a, b]) == [1, 1] and S.rank_display([a, b, 70], [True, False, True])[1] == 0
    assert S.rank_display([b, a, 80.0, 30.0]) == [2, 2, 1, 4]                  # 和输入顺序无关


def test_tied_players_show_the_same_rank_on_every_surface(rep):
    a, b = _tied_pair()
    g = P.game_detail(rep, with_thread=True)
    mine = g["teams"][0]["players"]
    order = sorted(mine, key=lambda p: -p["tot"])
    order[1]["tot"], order[2]["tot"] = b, a                                     # 第 2、3 名显示成同一个分
    order[0]["tot"], order[3]["tot"], order[4]["tot"] = 90.0, 40.0, 35.0
    for p in g["teams"][1]["players"]:
        p["tot"] = 20.0
    rows = charts.rank_rows_from_game(g, "mine", None, "zh")                     # 整卡 / 排名图 / 对比图 / 走势图的行
    assert [r["rank"] for r in rows] == [1, 2, 2, 4, 5] and [r["name"] for r in rows[1:3]] == [order[1]["name"], order[2]["name"]]
    assert S.disp_text(rows[1]["total"]) == S.disp_text(rows[2]["total"])
    assert [r["trank"] for r in rows] == [1, 2, 2, 4, 5]                           # 全场名次也并列
    six = debrief.six_block(g)                                                   # App 面板
    idx = {p["name"]: i for i, p in enumerate(debrief.flat(g))}
    assert [six["grank"][idx[p["name"]]] for p in order] == [1, 2, 2, 4, 5]
    assert [six["trank"][idx[p["name"]]] for p in order] == [1, 2, 2, 4, 5]
    opts = D._select(rows, "zh")["components"][0]["options"]                     # 下拉框
    assert [o["label"].split(" · ")[0] for o in opts] == ["1", "2", "2", "4", "5"]
    assert charts.render_card(rows, charts.head_from_game(g, "zh"), "zh", None) and charts.render_matrix(rows, g["axes"], "zh")


def test_panel_badges_carry_the_team_rank_not_the_slot():
    src = open(os.path.join(os.path.dirname(__file__), "..", "seamstress", "ui", "debrief.js"), encoding="utf-8").read()
    fn = src[src.index("function button(slot, me"):src.index("function nameEl(")]
    assert "RANK_NO.has(slot) ? RANK_NO.get(slot)" in fn and "six.grank" in src
    assert "${bt.icon" not in src                                                # 标题行不再带 emoji


# ================================================================ 每人走势（§3.7）
def test_player_curves_end_on_the_shown_score_and_share_one_range(rep):
    c = P.curve_of(rep)
    assert c["status"] == "ok" and set(c["players"]) >= {p.key for p in P.squad(rep)}
    for p in P.squad(rep):
        ys = c["players"][p.key]
        assert len(ys) == len(c["minutes"]) and ys[-1] == S.disp(p.total)        # 终点 = 整卡上那个分
        assert all(3.0 <= y <= 16.0 for y in ys)
    lo, hi = c["y_range"]
    every = [y for p in P.squad(rep) for y in c["players"][p.key]]
    assert lo <= min(every) and hi >= max(every) and hi - lo >= P.TREND_MIN_SPAN - 1e-9
    assert P.trend_range([[9.0, 9.2], [9.1, 9.3]])[1] - P.trend_range([[9.0, 9.2], [9.1, 9.3]])[0] >= 3.0
    assert P.curve_of(rift(timeline=False)) is None or not (P.curve_of(rift(timeline=False)) or {}).get("players")


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_trends_image_size_order_and_anchored_labels(rep, lang):
    """round 4（v6.3）：一张图、一个坐标系（323u，任何视图同尺寸）；细节在 test_r210_round4.py。这里留事件标签的锚定。"""
    rows = charts.rank_rows_from_report(rep, "all", lang)
    mine = [r for r in rows if r["mine"]]
    c = P.curve_of(rep)
    info: dict = {}
    png = charts.render_trends(rows, c, lang, info)
    T = charts.REPORT_STYLE["trends"]
    assert size(png) == (T["w"] * 3, T["h"] * 3) and info["h"] <= 350 and len(png) <= 150 * 1024
    assert size(charts.render_trends(mine[:3], c, lang)) == (1650, 969)          # 人数 < 5 / 只有自家：画布不变
    alt = charts.trends_alt(rows, c, lang)
    assert alt and len(alt) <= 1000 and all(str(r["name"]).split("#")[0] in alt for r in mine)
    for r in mine:
        assert f"→ {S.disp_text(r['total'])}" in alt
    # 事件标签：三种锚法，和刻度同一个 x，误差 ≤ 1u；不出道；相邻间距 ≥ gap
    for ln in info["lanes"]:
        if ln["anchor"] == "m":
            assert abs(ln["lx"] + ln["w"] / 2 - (ln["x"] + ln["xl"]) / 2) <= 1
        elif ln["anchor"] == "l":
            assert abs(ln["lx"] - ln["x"]) <= 1
        elif ln["anchor"] == "r":
            assert abs(ln["lx"] + ln["w"] - ln["xl"]) <= 1
        else:
            assert ln["anchor"] == "edge"
        assert ln["lx"] >= T["plot"][0] - 1 and ln["lx"] + ln["w"] <= 550
    assert charts.render_trends(rows, None, lang) is None and charts.render_trends(rows, dict(c, players={}), lang) is None


def test_place_lane_never_pushes_a_label_off_its_tick():
    ty = charts._Type(1)
    import random
    rnd = random.Random(7)
    for _ in range(60):
        xs = sorted(rnd.uniform(180, 470) for _ in range(rnd.randint(1, 7)))
        evs = [(x, rnd.choice(["龙", "大龙", "先锋", "一塔", "Dragon", "Baron"])) for x in xs]
        out = charts.place_lane(ty, evs, 176, 478, 13, 8)
        assert out and all(o["anchor"] in ("m", "l", "r", "edge") for o in out)
        for o in out:
            want = {"m": (o["x"] + o["xl"]) / 2 - o["w"] / 2, "l": o["x"], "r": o["xl"] - o["w"]}.get(o["anchor"])
            if want is not None:
                assert abs(o["lx"] - want) <= 1 and o["lx"] >= 176 - 1e-6 and o["lx"] + o["w"] <= 478 + 1e-6
        for p, q in zip(out, out[1:]):
            assert q["lx"] - (p["lx"] + p["w"]) >= 8 - 1e-6
        assert sorted(x for x, _ in evs)[0] >= out[0]["x"] - 1e-6 and len(out) <= len(evs)


# ================================================================ 维度明细（§3.3.5、§4 players[].dims）
def test_dims_model_lists_every_sub_dimension_with_raw_value_and_score(rep):
    m = rep.score8
    axes = [k for k in m["axes"] if k not in set(m["na"] or ())]
    counts = set()
    for p in rep.players:
        dims = P.player_dims(rep, p, "zh")
        assert [d["axis"] for d in dims] == axes
        counts.add(tuple(len(d["subs"]) for d in dims))
        for d in dims:
            assert set(d) == {"axis", "label", "score_display", "subs"} and d["score_display"] == S.disp(p.six[d["axis"]])
            for sb in d["subs"]:
                assert set(sb) == {"key", "name", "score_display", "raw_text"} and sb["name"] and sb["raw_text"]
                assert sb["score_display"] is None or 3.0 <= sb["score_display"] <= 16.0
                assert sb["name"] != sb["key"] and not re.search(r"[a-z]_[a-z]", sb["name"])     # 名称是人话，不是内部 id
    assert len(counts) == 1 and sum(next(iter(counts))) >= 30                    # 每个人的行数相同；峡谷八维 30+ 个小项
    en = P.player_dims(rep, rep.players[0], "en")
    assert all(not re.search(r"[一-鿿]", sb["name"] + sb["raw_text"]) for d in en for sb in d["subs"])
    s = json.dumps([P.player_dims(rep, p, lg) for p in rep.players for lg in ("zh", "en")], ensure_ascii=False)
    for bad in ("权重", "基线", "weight", "baseline", "0–100", "/100"):
        assert bad not in s


@pytest.mark.parametrize("mode,pages", [(None, 2), ("ARAM", 1), ("CHERRY", 1)])
def test_subdims_pages_fit_the_frame(mode, pages):
    rp = rift() if mode is None else other(11, mode)
    me = next(p for p in rp.players if p.me)
    for lang in ("zh", "en"):
        rows = charts.rank_rows_from_report(rp, "all" if mode == "CHERRY" else "mine", lang)
        row = next(r for r in rows if r["me"])
        dims = P.player_dims(rp, me, lang)
        info: dict = {}
        pngs = charts.render_subdims(row, dims, lang, info)
        assert len(pngs) == pages == len(info["pages"]) and not info.get("overflow"), (mode, lang, info)
        for png, pg in zip(pngs, info["pages"]):
            w, h = size(png)
            assert w == 1650 and h <= 1050 and h == round(pg["h"] * 3) and len(png) <= 150 * 1024
            assert pg["pitch"] in charts.REPORT_STYLE["subdims"]["pitch"]
        drawn = sum(len(d["subs"]) for pg in charts.subdims_pages(dims) for col in pg["cols"] for d in col)
        assert drawn == sum(len(d["subs"]) for d in dims)                        # 一个小项都不丢
        alts = charts.subdims_alt(row, dims, lang)
        assert len(alts) == pages and all(0 < len(a) <= 1000 for a in alts)
    assert charts.render_subdims(row, [], "zh") == []


# ================================================================ Discord：主消息、下拉回执、旧中转（§2.2、§2.4）
def test_main_message_is_card_then_trends_then_select_then_buttons(rep, bundle):
    comps = bundle["message"]["components"][0]["components"]
    assert [c["type"] for c in comps] == [12, 12, 1, 10, 1, 1]                   # 整卡 → 走势 → 走势下拉（v6.3）→ 署名 → 下拉 → 按钮
    assert comps[3]["content"].startswith("-# 由 ") and comps[3]["content"].endswith(" 的 Seamstress 发出")
    assert comps[0]["items"][0]["media"]["url"] == "{IMG}/card.png" and comps[1]["items"][0]["media"]["url"] == "{IMG}/trends.png"
    assert len(comps[0]["items"]) == len(comps[1]["items"]) == 1                 # 两个独立的单项 Gallery
    assert comps[1]["items"][0]["description"].startswith("每人走势") and len(comps[1]["items"][0]["description"]) <= 1000
    assert comps[2]["components"][0]["custom_id"] == "ss|{K}|0|l"
    sel = comps[4]["components"][0]
    assert sel["type"] == 3 and sel["placeholder"] == "查看某人：雷达 · 8 个维度和各自的小项评分 · 称号"
    assert bundle["v"] == 5 and set(bundle["images"]) == {"card", "trends"}           # 2.3：对比表不再随主消息出
    assert D.count_components(bundle["message"]) <= 40
    en = D.bundle(rep, dict(BOT, language="en"), player_images=False)["message"]["components"][0]["components"]
    assert en[4]["components"][0]["placeholder"] == "Pick a player: radar · 8 dimensions with sub-scores · title"


def test_tall_layout_moves_trends_behind_a_button(rep):
    b = D.bundle(rep, dict(BOT, discord_card_layout="tall"), player_images=False)
    comps = b["message"]["components"][0]["components"]
    assert [c["type"] for c in comps] == [12, 10, 1, 1] and "trends" in b["images"]       # 署名跟在整卡后
    first = comps[3]["components"][0]
    assert first["custom_id"] == "ss|{K}|0|v" and first["label"] == "每人走势"
    old = b["alt"]["3"]["components"][0]["components"]                           # 旧中转不认识这个按钮
    assert not any(x.get("custom_id", "").endswith("|v") for x in walk(old))


@pytest.mark.parametrize("mode", ["ARAM", "CHERRY"])
def test_no_trends_outside_the_rift_or_without_a_timeline(mode):
    b = D.bundle(other(5, mode), dict(BOT), player_images=False)
    assert "trends" not in b["images"] and "trends" not in json.dumps(b["message"])
    b = D.bundle(rift(timeline=False), dict(BOT), player_images=False)
    assert "trends" not in b["images"] and "trends" not in json.dumps(b["message"])


def test_dropdown_reply_is_radar_then_breakdown_pages_then_title(rep, bundle):
    rows = D.members_rows(rep, "zh")
    assert len(bundle["players"]) == len(rows) == 5
    for i, (pl, r) in enumerate(zip(bundle["players"], rows)):
        assert len(pl["pages"]) == 2 and all(base64.b64decode(x)[:4] == b"\x89PNG" for x in pl["pages"])
        rp = pl["reply"]
        assert [c["type"] for c in rp] == [12, 12, 12, 10]
        assert [c["items"][0]["media"]["url"] for c in rp[:3]] == [f"{{IMG}}/{i}.png", f"{{IMG}}/{i}p1.png", f"{{IMG}}/{i}p2.png"]
        assert rp[1]["items"][0]["description"] and len(rp[1]["items"][0]["description"]) <= 1000
        assert rp[3]["content"].startswith(f"**{r['title']}**") and len(rp[3]["content"]) <= 130
        s = json.dumps(rp, ensure_ascii=False)
        assert "展开" not in s and "custom_id" not in s                           # 没有逐维文字、没有展开按钮
        assert D.count_components(rp) <= 40 and D.text_total({"components": rp}) <= 4000
    assert len(json.dumps(bundle)) < 8 * 1024 * 1024


def test_reply_falls_back_to_text_when_the_pages_cannot_be_drawn(rep):
    rows = D.members_rows(rep, "zh")
    me = next(p for p in rep.players if p.key == rows[0]["key"])
    dims = P.player_dims(rep, me, "zh")
    rp = D.reply(0, rows[0], dims, "zh", True, 0)
    assert rp[0]["type"] == 12 and rp[-1]["type"] == 10 and rp[-1]["content"].startswith("**")
    body = rp[1:-1]
    assert [c["type"] for c in body] == [10, 17] * len(dims)                     # 每个维度：标题行 + 折叠块
    assert all(c.get("spoiler") is True for c in body if c["type"] == 17)
    assert re.fullmatch(r"\*\*.+\*\* \d+\.\d", body[0]["content"])
    line = body[1]["components"][0]["content"].split("\n")[0]
    assert re.search(r" · (\d+\.\d|–)$", line)
    assert D.count_components(rp) <= 40 and D.text_total({"components": rp}) <= 4000
    un = dict(rows[0], scored=False)
    assert D.reply(0, un, [], "zh", False, 0) == [{"type": 10, "content": D.BTEXT["zh"]["unrated"]}]


def test_older_relay_gets_the_previous_reply_and_no_new_fields(rep, bundle):
    v3 = D.downgrade(bundle, 3)
    assert v3["v"] == 3 and "alt" not in v3 and all("pages" not in pl and "reply" not in pl for pl in v3["players"])
    assert all(pl["short"] and pl["png"] for pl in v3["players"])                # 旧回执：雷达卡 + 逐维文字
    comps = v3["message"]["components"][0]["components"]
    assert [c["type"] for c in comps] == [12, 12, 10, 1, 1] and "trends" in v3["images"]   # 走势图只是一张图，旧中转照发
    assert comps[3]["components"][0]["placeholder"] == "查看某人：雷达 · 八维 · 称号条件"
    v2 = D.downgrade(bundle, 2)
    assert "trends" not in v2["images"] and "trends" not in json.dumps(v2["message"]) and D.count_components(v2["message"]) <= 40
    assert bundle["v"] == 5 and "pages" in bundle["players"][0]                  # 原包不被改动
    v4 = D.downgrade(bundle, 4)                                                  # round 3 的中转：没有走势下拉，其余照旧
    c4 = v4["message"]["components"][0]["components"]
    assert v4["v"] == 4 and "trend" not in v4 and [c["type"] for c in c4] == [12, 12, 10, 1, 1] and "pages" in v4["players"][0]
    assert not any(str(x.get("custom_id", "")).endswith("|l") for x in walk(v4["message"]))


def test_webhook_sends_trends_as_the_second_gallery(rep):
    payload, files = P.webhook_v2(rep, "zh", {})
    names = [n for n, _b in files]
    tr = P.trends_name(rep)
    assert names[0].startswith("card-") and names[1] == tr and "matrix.png" not in names
    a = payload["components"][0]["components"]
    assert [c["type"] for c in a[:2]] == [12, 12] and a[1]["items"][0]["media"]["url"] == "attachment://" + tr
    assert payload["attachments"][1]["description"].startswith("每人走势")
    p2, f2 = P.webhook_v2(other(5, "ARAM"), "zh", {})
    assert not any(n.startswith("trends-") for n, _b in f2)


# ================================================================ 文字：分路 / 位置全称，名字两行（§2.7、§3.3.3）
def test_roles_and_zones_are_written_in_full(rep):
    assert charts.ROLE_SHORT["en"] == {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}
    assert [S.zone_name(z, "zh") for z in ("TOP", "JG", "MID", "BOT", "OBJ")] == ["上路", "野区", "中路", "下路", "河道"]
    assert [S.zone_name(z, "en") for z in ("TOP", "JG", "MID", "BOT", "OBJ")] == ["Top lane", "Jungle", "Mid lane", "Bot lane", "River"]
    rows = D.members_rows(rep, "zh")
    p = next(q for q in rep.players if q.key == rows[0]["key"])
    p.gank_lanes = {"TOP": 2, "BOT": 1, "OBJ": 1, "JG": 1}
    for lang, want in (("zh", "上路 2 · 下路 1 · 河道 1 · 野区 1"), ("en", "Top lane 2 · Bot lane 1 · River 1 · Jungle 1")):
        _short, full = D.detail(D.members_rows(rep, lang)[0], p, rep, lang, D.members_rows(rep, lang))
        assert want in full and not re.search(r"\b(TOP|BOT|MID|JUNGLE|RIVER|JG|OBJ)\b", full)
    p.gank_lanes = {}


def test_matrix_header_names_wrap_onto_two_lines():
    ty = charts._Type(1)
    fit = lambda s: ty.width(s, 13) <= 60                                        # noqa: E731
    assert charts.name_lines(ty, "缝纫机", 13, 60) == ["缝纫机"]
    two = charts.name_lines(ty, "下路炮台真的长", 13, 60)
    assert len(two) == 2 and abs(len(two[0]) - len(two[1])) <= 1 and "".join(two) == "下路炮台真的长"    # 纯中文两行等长，不留孤字
    assert charts.name_lines(ty, "Hide on bush", 13, 60)[0] in ("Hide on", "Hide")                           # 在空格处断
    cut = charts.name_lines(ty, "SuperLongSummonerNameThatNeverEnds", 13, 60)
    assert len(cut) == 2 and cut[1].endswith("…") and all(fit(x) for x in cut)
    assert charts.name_lines(ty, "", 13, 60) == ["?"]


# ================================================================ App 面板的数据（§3.5）
def test_panel_model_has_ranks_dims_and_trend(rep):
    g = P.game_detail(rep, with_thread=True)
    six = debrief.six_block(g)
    ps = debrief.flat(g)
    n_mine = len(g["teams"][0]["players"])
    assert len(six["grank"]) == len(six["trank"]) == len(ps) and sorted(six["grank"][:n_mine]) == sorted(six["grank"][:n_mine])
    assert set(six["grank"][:n_mine]) <= set(range(1, n_mine + 1)) and 1 in six["grank"][:n_mine]
    for lg in ("zh", "en"):
        assert len(six["dims"][lg]) == len(ps)
        d0 = six["dims"][lg][0]
        assert [d["axis"] for d in d0] == [k for k in six["axes"] if k not in six["na"]]
        assert all(sb["raw_text"] and sb["name"] for d in d0 for sb in d["subs"])
    by_key = {p.key: p for p in rep.players}
    for i, p in enumerate(ps[:n_mine]):                                          # 面板里的小项分 = Discord 明细图里的
        want = P.player_dims(rep, by_key[p["key"]], "zh")
        assert [(d["axis"], d["score_display"], [(s["key"], s["raw_text"], s["score_display"]) for s in d["subs"]]) for d in six["dims"]["zh"][i]] \
            == [(d["axis"], d["score_display"], [(s["key"], s["raw_text"], s["score_display"]) for s in d["subs"]]) for d in want]
    tr = six["trend"]
    # round 4（v6.3）：走势 = 12 条可选的线（每人 + 两条队伍平均），面板自己画；终点分 = 这个人的显示分
    assert tr and len(tr["lines"]) == len(ps) + 2 and {ln["cls"] for ln in tr["lines"]} == {"us", "them", "avg"}
    for ln in tr["lines"]:
        if ln["cls"] != "avg":
            assert len(ln["ys"]) == len(tr["minutes"]) and ln["ys"][-1] == ln["final"] == S.disp(ps[ln["idx"]]["tot"])
            assert (ln["idx"] < n_mine) == (ln["side"] == "us") and ln["color"] == six["color"][ln["idx"]]
    aram = debrief.six_block(P.game_detail(other(5, "ARAM"), with_thread=True))
    assert aram["trend"] is None and aram["dims"] and "trends" in debrief.Debriefs.CHARTS
    old = debrief.six_block({"teams": [{"players": [{"name": "a", "six": {"kda": 3}}]}]})                    # 旧记录：不出新字段也不报错
    assert old["dims"] is None and old["trend"] is None and old["grank"] == [0]


def test_panel_strings_for_the_new_blocks_exist_in_every_language():
    src = open(os.path.join(os.path.dirname(__file__), "..", "seamstress", "ui", "i18n.js"), encoding="utf-8").read()
    assert src.count("db_trends:") == 5 and src.count("db_trends_hint:") == 5 and src.count("db_dd_label:") == 5
    js = open(os.path.join(os.path.dirname(__file__), "..", "seamstress", "ui", "debrief.js"), encoding="utf-8").read()
    assert "buildTrends(b, M)" in js and "aria-expanded" in js[js.index("function dimList"):js.index("function buildTrends")]
