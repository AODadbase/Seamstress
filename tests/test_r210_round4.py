"""R210 round 4（ui-spec v6.3）：走势图一张图一个坐标系 + 可选的 12 条线、玩家色板（色差自动检查）、走势下拉与中转合成。
毒舌称号 / 全队一句话在 test_roast.py，面板下钻在 test_debrief_drill.py。"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ws3_games as G  # noqa: E402
from seamstress import charts, discord_bot as D, palette as PAL, postgame as P, score8 as S  # noqa: E402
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
def layers(rep):
    return charts.trend_layers(charts.rank_rows_from_report(rep, "all", "zh"), P.curve_of(rep), "zh")


@pytest.fixture(scope="module")
def team_layers(rep):
    """发到 Discord 的那套图层（2026-12-19 起没有「我」）——中转重画的就是它。"""
    return charts.trend_layers(charts.rank_rows_from_report(rep, "all", "zh"), P.curve_of(rep), "zh", me_mark=False)


@pytest.fixture(scope="module")
def bundle(rep):
    return D.bundle(rep, dict(BOT))


def walk(o):
    if isinstance(o, list):
        for x in o:
            yield from walk(x)
    elif isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)


# ================================================================ 色板（§3.0.1，验收 C8 / C9）
def test_ciede2000_matches_the_reference_pair():
    assert abs(PAL.de2000((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485)) - 2.0425) < 1e-4       # Sharma 2005 第 1 对
    assert abs(PAL.de2000((50.0, 2.5, 0.0), (73.0, 25.0, -18.0)) - 27.1492) < 1e-4                 # 第 17 对
    assert PAL.de2000((60.0, 10.0, 10.0), (60.0, 10.0, 10.0)) == 0


def test_palette_passes_the_contrast_gates_for_every_kind_of_vision():
    assert PAL.check() == []
    rep_ = PAL.report()
    assert rep_["min"]["normal"] >= 25 and min(rep_["min"][v] for v in ("deutan", "protan", "tritan")) >= 20
    assert abs(rep_["min"]["normal"] - 28.4) < 0.3 and abs(rep_["min"]["deutan"] - 20.7) < 0.3     # 规格表里的值
    assert abs(rep_["min"]["protan"] - 21.9) < 0.3 and abs(rep_["min"]["tritan"] - 21.2) < 0.3
    assert all(min(c) >= 3.0 for c in rep_["contrast"].values()) and rep_["avg"] >= 12 and rep_["accent"] >= 15
    # 检查本身是有牙的：旧的 --thread-4 / --thread-5 在绿色弱下是同一个色
    assert PAL.delta("#F2B48A", "#A6D98C", "deutan") < 5
    assert PAL.check({**PAL.PLAYER, "p5": "#F2B48A", "p3": "#A6D98C"})


def test_palette_values_are_registered_once():
    css = open(os.path.join(ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    root = css[css.index(":root"):css.index("}", css.index(":root"))]
    for k, tok in PAL.TOKENS.items():
        want = PAL.AVG if k == "pavg" else PAL.PLAYER[k]
        m = re.search(re.escape(tok) + r":\s*(#[0-9A-Fa-f]{6})", root)
        assert m and m.group(1).upper() == want.upper(), tok
        assert charts.REPORT_STYLE[k].upper() == want.upper() and charts.REPORT_STYLE["tok"][k] == tok
    assert PAL.PLAYER == {"p1": "#9CE1FF", "p2": "#FBA243", "p3": "#369C86", "p4": "#9A55F0", "p5": "#C64A2C"} and PAL.AVG == "#8C96B4"
    pal = charts.REPORT_STYLE["palette"]
    assert pal["lane"] == {"top": 5, "jungle": 3, "mid": 4, "bot": 2, "support": 1} and pal["arena"] == [1, 2, 4]


def test_colour_assignment_by_mode(rep):
    rows = charts.rank_rows_from_report(rep, "all", "zh")
    lane = {"TOP": "p5", "JUNGLE": "p3", "MIDDLE": "p4", "BOTTOM": "p2", "UTILITY": "p1"}
    assert all(r["color"] == lane[r["role"]] for r in rows) and len(rows) == 10            # 同分路敌我同色
    for side in (True, False):
        assert len({r["color"] for r in rows if r["mine"] == side}) == 5
    mine = charts.rank_rows_from_report(rep, "mine", "zh")                               # 只取自家 / 从存档读：同一个人同一个色
    by = {r["name"]: r["color"] for r in rows}
    assert all(by[r["name"]] == r["color"] for r in mine)
    saved = charts.rank_rows_from_game(P.game_detail(rep, with_thread=True), "all", None, "zh")
    assert {r["name"]: r["color"] for r in saved} == by
    # 分路缺失 / 重复：能对上的先拿，剩下的按顺序补，同队不重复
    odd = [{"role": "TOP", "group": 0}, {"role": "TOP", "group": 0}, {"role": "", "group": 0}, {"role": "MIDDLE", "group": 0},
           {"role": "UTILITY", "group": 0}]
    PAL.assign(odd)
    assert odd[0]["color"] == "p5" and odd[3]["color"] == "p4" and odd[4]["color"] == "p1" and len({r["color"] for r in odd}) == 5
    aram = charts.rank_rows_from_report(other(2, "ARAM"), "mine", "zh")                  # 大乱斗：按队内名次
    assert [r["color"] for r in aram] == ["p1", "p2", "p3", "p4", "p5"][:len(aram)]
    arena = charts.rank_rows_from_report(other(3, "CHERRY"), "mine", "zh")               # 斗魂：p-1 / p-2 / p-4
    assert [r["color"] for r in arena] == ["p1", "p2", "p4"][:len(arena)]


def _has(png, hex_, tol=10, least=30):
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    want = tuple(int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    n = 0
    for _cnt, px in im.getcolors(1 << 24):
        if max(abs(a - b) for a, b in zip(px, want)) <= tol:
            n += _cnt
    return n >= least


def test_identity_colours_reach_every_chart(rep):
    rows = charts.rank_rows_from_report(rep, "mine", "zh")
    head = charts.head_from_report(rep, "zh")
    axes = head["axes"]
    card = charts.render_card(rows, head, "zh", P.curve_of(rep))
    matrix = charts.render_matrix(rows, axes, "zh")
    rank = charts.render_rank(rows, "zh", 10, "mine", head)
    for png in (card, matrix, rank):
        assert all(_has(png, PAL.PLAYER[c]) for c in PAL.ORDER)                          # 五个人五个色条
    for r in rows:
        radar = charts.render_radar_card(r, rows, axes, "zh")
        assert _has(radar, PAL.PLAYER[r["color"]], least=200)                            # 多边形 = 这个人的色
        assert not _has(radar, charts.REPORT_STYLE["gwen"], tol=4, least=200)            # 系列图里"我"不再用格温蓝


# ================================================================ 走势图（§3.7，验收 B11）
def test_every_player_has_a_curve_ending_on_the_displayed_score(rep):
    c = P.curve_of(rep)
    assert len(c["players"]) == 10 and set(c["avg"]) == {"us", "them"}
    for p in rep.players:
        ys = c["players"][p.key]
        assert len(ys) == len(c["minutes"]) and abs(ys[-1] - S.disp(p.total)) < 1e-6
    for side, mine in (("us", True), ("them", False)):
        ends = [c["players"][p.key][-1] for p in rep.players if p.mine == mine]
        assert abs(c["avg"][side][-1] - sum(ends) / len(ends)) <= 0.011 and len(c["avg"][side]) == len(c["minutes"])
    assert abs(round(c["avg"]["us"][-1] - c["avg"]["them"][-1], 1) - c["final"]) <= 0.1001   # 两条平均线之差 = 领先曲线终点
    lo, hi = c["y_range"]
    every = [y for ys in list(c["players"].values()) + list(c["avg"].values()) for y in ys]
    assert lo <= min(every) and hi >= max(every) and 3.0 <= lo < hi <= 16.0 and lo * 2 == int(lo * 2)
    assert not (P.curve_of(other(2, "ARAM")) or {}).get("players")


def test_one_chart_twelve_lines_default_view(rep, layers):
    v = layers["view"]
    slots = [ln["slot"] for ln in v["lines"]]
    assert len(slots) == 12 and slots[0] == "avg:us" and slots[6] == "avg:them"
    assert set(slots[1:6]) == {"us:top", "us:jungle", "us:mid", "us:bot", "us:support"}
    assert set(slots[7:]) == {"them:top", "them:jungle", "them:mid", "them:bot", "them:support"}
    assert v["default"] == slots[:7]                                                     # 我方 5 人 + 两条平均；敌方个人默认不画
    by = {ln["slot"]: ln for ln in v["lines"]}
    for lane in ("top", "jungle", "mid", "bot", "support"):
        assert by["us:" + lane]["color"] == by["them:" + lane]["color"]                 # 同分路同色，靠实线 / 虚线分
    assert sum(1 for ln in v["lines"] if ln["me"]) == 1 and sum(1 for ln in v["lines"] if ln["gold"]) >= 1
    assert all(not ln["gold"] for ln in v["lines"] if ln["side"] == "them" or ln["cls"] == "avg")
    T = charts.REPORT_STYLE["trends"]
    assert (T["w"], T["h"], tuple(T["plot"])) == (550, 323, (50, 372, 60, 298))
    assert T["width"] == {"us": 1.8, "me": 3.0, "them": 1.6, "avg": 3.6} and T["dash"] == {"them": (5, 3), "avg": (8, 5)}
    info: dict = {}
    png = charts.render_trends(None, None, "zh", info, layers=layers)
    from PIL import Image
    assert Image.open(io.BytesIO(png)).size == (1650, 969) and len(png) <= 150 * 1024
    assert sorted(info["shown"]) == sorted(slots[:7]) and len(info["legend"]) == 7


def test_y_axis_and_canvas_do_not_depend_on_the_selection(rep, layers):
    from PIL import Image
    slots = [ln["slot"] for ln in layers["view"]["lines"]]
    seen = set()
    for show in (None, slots, slots[7:], [slots[3]], []):
        info: dict = {}
        png = charts.render_trends(None, None, "zh", info, show=show, layers=layers)
        assert Image.open(io.BytesIO(png)).size == (1650, 969) and len(png) <= 150 * 1024
        seen.add((tuple(info["y_range"]), tuple(info["ticks"])))
        assert len(info["legend"]) == (7 if show is None else len(show))
    assert len(seen) == 1 and len(next(iter(seen))[1]) <= 6


def test_legend_is_sorted_by_final_score_and_never_overlaps(layers):
    slots = [ln["slot"] for ln in layers["view"]["lines"]]
    by = {ln["slot"]: ln for ln in layers["view"]["lines"]}
    G_ = charts.REPORT_STYLE["trends"]["legend"]
    for show in (None, slots, slots[5:], slots[::2]):
        info: dict = {}
        charts.trend_compose(layers, show, info)
        leg = info["legend"]
        finals = [by[e["slot"]]["final"] for e in leg]
        assert finals == sorted(finals, reverse=True)
        ys = [e["y"] for e in leg]
        assert all(b - a >= G_["lh"] - 1e-6 for a, b in zip(ys, ys[1:]))
        assert ys[0] >= G_["top"] - 1e-6 and ys[-1] <= G_["bottom"] + 1e-6


def test_spread_labels_is_the_isotonic_fit():
    f = charts.spread_labels
    assert f([], 15.5, 58, 300) == [] and f([100.0], 15.5, 58, 300) == [100.0]
    assert f([100, 200], 15.5, 58, 300) == [100, 200]                                    # 不挤 → 不动
    out = f([100, 101, 102], 15.5, 58, 300)
    assert [round(b - a, 6) for a, b in zip(out, out[1:])] == [15.5, 15.5] and abs(sum(out) / 3 - 101) < 1e-9   # 整组居中
    out = f([290, 295, 299], 15.5, 58, 300)
    assert out[-1] <= 300 and out[0] >= 58 and out[1] - out[0] >= 15.5
    out = f([40, 41], 15.5, 58, 300)
    assert out == [58, 73.5]
    twelve = f([150 + i * 0.1 for i in range(12)], 15.5, 58, 300)
    assert twelve[0] >= 58 and twelve[-1] <= 300 and all(b - a >= 15.5 - 1e-9 for a, b in zip(twelve, twelve[1:]))
    import random
    rnd = random.Random(4)
    for _ in range(200):
        ys = sorted(rnd.uniform(60, 298) for _ in range(rnd.randint(1, 12)))
        out = f(ys, 15.5, 58, 300)
        assert all(b - a >= 15.5 - 1e-9 for a, b in zip(out, out[1:])) and out[0] >= 58 - 1e-9 and out[-1] <= 300 + 1e-9
        assert out == f(ys, 15.5, 58, 300)


def test_trend_step_keeps_at_most_six_ticks():
    assert charts.trend_step(5.0, 14.5) == 2.0 and charts.trend_step(8.0, 11.0) == 1.0 and charts.trend_step(9.0, 12.0) == 1.0
    assert charts.trend_step(9.5, 12.5) == 1.0 and charts.trend_step(3.0, 16.0) == 3.0 and charts.trend_step(9.0, 11.5) == 0.5


def test_trends_alt_writes_only_the_lines_drawn(rep):
    rows = charts.rank_rows_from_report(rep, "all", "zh")
    c = P.curve_of(rep)
    alt = charts.trends_alt(rows, c, "zh")
    assert alt.startswith("每人走势") and len(alt) <= 1000 and "我方平均" in alt and "敌方平均" in alt
    enemy = [r["name"] for r in rows if not r["mine"]]
    assert not any(n in alt for n in enemy)
    one = charts.trends_alt(rows, c, "zh", ["them:top"])
    assert sum(n in one for n in enemy) == 1 and "我方平均" not in one
    assert charts.trends_alt(rows, c, "en").startswith("Rating by minute")


def test_afk_player_keeps_a_slot_but_has_no_line():
    rep = rift(4)
    quitter = next(p for p in rep.players if p.mine and not p.me)
    quitter.afk = True
    rows = charts.rank_rows_from_report(rep, "all", "zh")
    c = P.curve_of(rep)
    assert quitter.key not in c["players"]
    L = charts.trend_layers(rows, c, "zh")
    ln = next(x for x in L["view"]["lines"] if x["row"] is not None and x["row"]["name"] == quitter.name)
    assert ln["ys"] is None and ln["final"] is None and len(L["view"]["lines"]) == 12
    opt = next(o for o in charts.trend_options(L["view"], "zh") if o["value"] == ln["slot"])
    assert "–" in opt["description"] or "–" in opt["label"]
    assert charts.render_trends(None, None, "zh", layers=L)


# ================================================================ 走势下拉（§2.2 / §2.4，验收 B13）
def test_trend_select_options(rep, layers, bundle):
    opts = charts.trend_options(layers["view"], "zh")
    assert [o["value"] for o in opts] == [ln["slot"] for ln in layers["view"]["lines"]] and len(opts) == 12
    assert [o["default"] for o in opts] == [True] * 7 + [False] * 5
    assert opts[0]["label"] == "我方平均" and opts[6]["label"] == "敌方平均" and all(o["label"].startswith("敌 · ") for o in opts[7:])
    assert sum("（我）" in o["label"] for o in opts) == 1
    assert all(len(o["label"]) <= 100 and len(o["description"]) <= 100 for o in opts)
    names = set(PAL.NAMES["zh"].values())
    for o in opts:                                                                       # 说明里有色名和实线 / 虚线
        assert any(n in o["description"] for n in names) and ("实线" in o["description"] or "虚线" in o["description"])
    assert all("虚线" in o["description"] for o in opts[6:]) and all("实线" in o["description"] for o in opts[:6])
    en = charts.trend_options(charts.trend_view(P.curve_of(rep), charts.rank_rows_from_report(rep, "all", "en"), "en"), "en")
    assert en[0]["label"] == "Our avg" and en[6]["label"] == "Opp avg" and all("solid" in o["description"] or "dashed" in o["description"] for o in en)
    comps = bundle["message"]["components"][0]["components"]
    sel = comps[2]["components"][0]
    assert sel["custom_id"] == "ss|{K}|0|l" and sel["min_values"] == 0 and sel["max_values"] == 12 and sel["placeholder"] == "走势图显示谁（可多选）"
    assert [o["value"] for o in sel["options"]] == [o["value"] for o in opts] and sum(bool(o.get("default")) for o in sel["options"]) == 7
    assert sel["options"][0]["label"] == "本队平均" and not any("我" in o["label"] + o["description"] for o in sel["options"])  # 发到 Discord：不用第一人称
    assert D.count_components(bundle["message"]) <= 40


def test_no_trend_select_without_the_chart(rep):
    for r in (other(2, "ARAM"), other(3, "CHERRY"), rift(5, timeline=False)):
        b = D.bundle(r, dict(BOT), player_images=False)
        assert "trend" not in b and not any(str(x.get("custom_id", "")).endswith("|l") for x in walk(b["message"]))
    tall = D.bundle(rep, dict(BOT, discord_card_layout="tall"), player_images=False)     # 竖版：按钮后面是默认图 + 同一个下拉
    assert not any(str(x.get("custom_id", "")).endswith("|l") for x in walk(tall["message"])) and tall.get("trend")
    payload, files = P.webhook_v2(rep, "zh", {})                                         # Webhook：只有默认视图，没有下拉
    assert not any(x.get("type") == 3 and x.get("max_values", 1) > 1 for x in walk(payload))


def test_trend_pack_is_what_the_relay_needs(bundle, layers):
    tr = bundle["trend"]
    pk = tr["pack"]
    assert pk["w"] == 1650 and pk["h"] == 969 and len(pk["lines"]) == 12 == len(tr["options"]) and len(pk["key"]) == 3
    assert [ln["slot"] for ln in pk["lines"]] == [o["value"] for o in tr["options"]]
    assert set(tr["labels"]) >= {"placeholder", "picked", "none", "fail", "alt", "sep"}
    assert all(o["short"] and "alt" in o for o in tr["options"])
    assert len(json.dumps(tr)) <= 1_500_000                                               # 图层包（压过的像素）不到 1.5 MB
    assert TOKEN not in json.dumps(tr) and "puuid" not in json.dumps(tr)


def _node():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    return node


def test_relay_redraws_the_picked_lines_like_the_app_does(bundle, team_layers, tmp_path):
    """中转按所选的线合成的 PNG = 软件自己画的那张（逐像素，误差 ≤ 3 级）；交互回执、缓存名、空选择、坏包都在 mjs 里断言。"""
    node = _node()
    src = tmp_path / "bundle.json"
    src.write_text(json.dumps(bundle), encoding="utf-8")
    r = subprocess.run([node, os.path.join(ROOT, "tests", "relay_trend_test.mjs"), str(src), str(tmp_path)], capture_output=True, text=True)
    out = json.loads(r.stdout)
    assert out["fail"] == [] and r.returncode == 0, out["fail"]
    assert len(out["pass"]) >= 11
    from PIL import Image, ImageChops
    for name, d in out["draws"].items():
        got = Image.open(tmp_path / (name + ".png"))
        assert got.size == (1650, 969) and d["bytes"] <= 1024 * 1024
        want = charts.trend_compose(team_layers, d["values"]).convert("RGB")
        ext = ImageChops.difference(got.convert("RGB"), want).getextrema()
        assert max(hi for _lo, hi in ext) <= 3, (name, ext)
    reply = out["replies"]["some"]["data"]["components"]
    assert reply[0]["content"].startswith("-# 走势 · 已选 3 条：") and len(reply[0]["content"]) <= 300
    assert out["replies"]["none"]["data"]["components"][0]["content"] == "-# 没有选中任何线。"


def test_trend_toggle_state_is_a_setting_but_not_a_preset(tmp_path, monkeypatch):
    """面板走势开关的状态：存进设置（按 slot，跨对局沿用），不进预设；形状不对的值收成默认。"""
    from seamstress import config, presets
    assert "report_trends_visible" in config.SETTINGS_GENERAL_KEYS and config.DEFAULT_GENERAL["report_trends_visible"] is None
    assert "report_trends_visible" in presets.EXCLUDE
    monkeypatch.setattr(config, "settings_path", lambda: str(tmp_path / "settings.json"))
    cfg = type("C", (), {"general": dict(config.DEFAULT_GENERAL), "moments": {}})()
    config.save_settings(cfg, {"report_trends_visible": ["us:mid", "them:bot", 7, "avg:us"] + ["x"] * 20})
    assert cfg.general["report_trends_visible"][:3] == ["us:mid", "them:bot", "avg:us"] and len(cfg.general["report_trends_visible"]) == 12
    config.save_settings(cfg, {"report_trends_visible": []})
    assert cfg.general["report_trends_visible"] == []                      # 清空 = 记住"一条都不显示"
    config.save_settings(cfg, {"report_trends_visible": "all"})
    assert cfg.general["report_trends_visible"] is None
