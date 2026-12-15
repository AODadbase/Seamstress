"""P0 合同夹具：tests/fixtures/ui/*.json 能被 json.load、外壳完整、覆盖 A.4 每个接口与错误码。"""
from __future__ import annotations

import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "fixtures", "ui")
sys.path.insert(0, HERE)
import make_ui_fixtures as gen  # noqa: E402
from detail_order import flat, order_problems  # noqa: E402

FILES = sorted(f for f in glob.glob(os.path.join(UI, "*.json")) if not os.path.basename(f).startswith("_"))

# A.4 接口（#8 hof_games 推迟到 2.0.3，不做夹具）
APIS = {"state", "party_view", "bet_preview", "bet_place", "coins", "friends", "friend_profile", "hof_game",
        "hall_of_fame", "friend_view_log", "fame_view", "fame_buy", "fame_equip", "fame_rematch",
        "preset_list", "preset_save", "preset_diff", "preset_apply", "preset_undo", "preset_delete", "preset_rename", "reset",
        "ach_list", "ach_champs", "ach_champ", "ach_get", "loan_repay", "coin_board", "debrief_list", "debrief",
        "debrief_chart"}                                    # R210

# A.4 写明的错误码
ERRORS = {
    "bet_place": {"closed", "locked", "insufficient", "bad_amount", "max_stake", "old_relay", "offline", "in_debt", "loan_limit"},
    "friend_profile": {"unknown"},
    "fame_buy": {"owned", "insufficient", "locked", "in_debt", "unknown"},
    "fame_equip": {"not_owned"},
    "fame_rematch": {"no_duel", "insufficient", "in_debt", "loan_limit", "closed", "locked"},
    "preset_save": {"full", "bad_name", "unknown"},
    "preset_diff": {"unknown"},
    "preset_rename": {"unknown", "bad_name"},
    "ach_champ": {"unknown"},
    "ach_get": {"unknown"},
    "loan_repay": {"nothing_owed", "insufficient", "bad_amount"},
    "debrief": {"none", "unknown"},
    "debrief_chart": {"unknown"},
}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def by_api():
    out: dict[str, dict[str, dict]] = {}
    for f in FILES:
        api, st = os.path.basename(f)[:-5].split(".", 1)
        out.setdefault(api, {})[st] = load(f)
    return out


def test_fixtures_in_sync_with_generator():
    files = gen.render()
    on_disk = {os.path.basename(f) for f in glob.glob(os.path.join(UI, "*.json"))}
    assert on_disk == set(files), "夹具与生成器不同步：运行 python3 tests/make_ui_fixtures.py"
    for name, text in files.items():
        with open(os.path.join(UI, name), encoding="utf-8") as fh:
            assert fh.read() == text, f"{name} 与生成器不同步"


def test_envelope_shape():
    # 一个测试循环全部文件（不按文件参数化，免得把 F.1 的测试数目标撑大）
    assert len(FILES) > 100
    for path in FILES:
        name = os.path.basename(path)
        env = load(path)
        assert isinstance(env, dict) and isinstance(env.get("ok"), bool), name
        if env["ok"]:
            assert set(env) == {"ok", "data"}, name
            if isinstance(env["data"], dict):
                assert "ok" not in env["data"], f"{name}: data 里不再放 ok（A.4 m21）"
        else:
            assert set(env) <= {"ok", "error", "extra"} and isinstance(env["error"], str) and env["error"], name
            if "extra" in env:
                assert isinstance(env["extra"], dict) and env["extra"], name


def test_every_api_covered_and_index_matches():
    apis = by_api()
    assert set(apis) == APIS
    idx = load(os.path.join(UI, "_index.json"))
    assert {a: sorted(s) for a, s in idx["apis"].items()} == {a: sorted(s) for a, s in apis.items()}


def test_error_codes_covered():
    apis = by_api()
    for api, codes in ERRORS.items():
        got = {e["error"] for e in apis[api].values() if not e["ok"]}
        assert codes <= got, (api, codes - got)
    ins = apis["bet_place"]["insufficient"]["extra"]
    assert set(ins) == {"need", "loan_room"}
    assert set(apis["fame_rematch"]["insufficient"]["extra"]) == {"need", "loan_room"}


def test_party_view_states():
    pv = by_api()["party_view"]
    # E.9 组排页 11 个状态
    for st in ("no_relay", "old_relay", "solo", "lobby", "open", "locked", "settling", "settled", "cancelled",
               "reconnecting", "error"):
        assert st in pv
    states = {e["data"]["bets"]["state"] for e in pv.values() if e["ok"]}
    assert states == {"closed", "open", "locked", "settling", "settled", "cancelled"}
    reasons = {e["data"]["bets"]["reason"] for e in pv.values() if e["ok"] and e["data"]["bets"]["state"] == "closed"}
    assert {"no_relay", "old_relay", "solo", "not_party", "mode", "disabled", "offline"} <= reasons
    ribbon = {m["fame"]["state"] for e in pv.values() if e["ok"] for m in e["data"]["members"] if m.get("fame")}
    assert {"active", "contested", "lost", "challenging", "none"} <= ribbon
    duel_states = {d["state"] for e in pv.values() if e["ok"] for d in e["data"]["duels"]}
    assert duel_states == {"pending", "locked", "settled", "void"}
    for e in pv.values():
        if e["ok"]:
            d = e["data"]
            assert isinstance(d["balance"], int)
            for k in ("relay", "phase", "me_pid", "board_rev", "members", "bets", "last", "balance", "duels", "fame_day"):
                assert k in d
            assert set(d["relay"]) == {"configured", "connected", "proto", "error", "sync"}


def test_party_view_open_matches_design_example():
    """设计稿算例：George 50 / Sona 30 / 金克斯 100 → 毛 +80、手续费 4、到手 +76（E.7）。"""
    m = by_api()["party_view"]["open"]["data"]["bets"]["markets"][0]
    assert (m["id"], m["gross_if_right"], m["fee_if_right"], m["win_if_right"]) == ("dmg", 80, 4, 76)
    per = {s["name"]: s["win_if_right"] for s in m["stakes"]}
    assert per == {"George": 76, "Sona酱": 57, "金克斯大王": 76}


def test_settlement_invariants():
    """夹具里的结算输出也满足 Σdelta = −Σfee 与 pairs 对账（E.7 第 5 步）。"""
    for mk in gen.SETTLE["markets"] + [gen.DUEL]:
        lines = mk["lines"]
        assert sum(l["delta"] for l in lines) == -sum(l["fee"] for l in lines)
        for l in lines:
            flow = sum(a for f, t, a in mk["pairs"] if t == l["pid"]) - sum(a for f, t, a in mk["pairs"] if f == l["pid"])
            assert flow - l["fee"] == l["delta"]


def test_game_detail_v2_fields():
    g = by_api()["hof_game"]["v2"]["data"]
    assert g["v"] == 2 and "thread" not in g          # MJ3：hall_of_fame 的 detail 不含 thread
    for k in ("score", "obj", "kill_tl", "events", "bets", "fame", "duels"):
        assert k in g
    p = g["teams"][0]["players"][0]
    for k in ("pos", "tag", "kp", "share", "vision", "wards", "wkills", "cs_min", "turrets", "magic", "phys", "true",
              "heal_team", "shield", "cc", "dead", "dead_est", "crit", "multi", "mitigated", "pid", "items", "casts", "summ"):
        assert k in p, k
    v1 = by_api()["hof_game"]["v1"]["data"]
    assert "v" not in v1 and "pos" not in v1["teams"][0]["players"][0]


DEBRIEF_MATE_STATES = {"ok", "waiting", "missing", "no_app", "old", "offline"}


def test_debrief_degraded_states():
    db = by_api()["debrief"]
    seen = {m["state"] for e in db.values() if e["ok"] for m in e["data"]["mates"]}
    assert seen == DEBRIEF_MATE_STATES
    assert db["no_timeline"]["data"]["game"]["thread"] is None and "timeline" in db["no_timeline"]["data"]["missing"]
    off = db["offline"]["data"]
    assert off["board"] is None and not off["relay"]["connected"]
    assert all(m["state"] in ("offline", "no_app") for m in off["mates"] if not m["me"])
    assert all(mk["refund"] for mk in off["bets"]["markets"])
    hid = db["share_hidden"]["data"]
    assert any(r["bal"] is None for r in hid["board"]["before"])
    assert any(m["coin"] and m["coin"]["hidden"] and m["coin"]["before"] is None for m in hid["mates"])
    assert db["no_bets"]["data"]["bets"] is None and db["no_bets"]["data"]["duels"] is None
    assert db["arena"]["data"]["game"]["mode"] == "CHERRY" and len(db["arena"]["data"]["game"]["teams"]) == 8


def test_debrief_contract_fields():
    for st, e in by_api()["debrief"].items():
        if not e["ok"]:
            continue
        d = e["data"]
        ps = [p for t in d["game"]["teams"] for p in t["players"]]
        for k in ("round", "rev", "t", "index", "of", "game", "me_pid", "relay", "mates", "six", "kp", "bets", "duels",
                  "board", "missing"):
            assert k in d, (st, k)
        assert len(d["six"]["values"]) == len(ps) == len(d["six"]["norm"]) == len(d["six"]["ranks"])
        assert set(d["six"]) >= {"axes", "labels", "values", "norm", "ranks", "first", "mvp", "mvp_enemy", "est"}
        for m in d["mates"]:
            assert 0 <= m["idx"] < len(ps) and ps[m["idx"]]["name"] == m["name"], (st, m["name"])
            assert set(m["summary"]) == {"kda", "kp", "rank_sum", "alive", "alive_est", "net", "ach_n", "title_n"}
            assert len(m["ach"]) <= 12
        th = d["game"].get("thread")
        if th is not None:
            assert len([e_ for e_ in th if e_[1] == "kill"]) == len(d["game"]["kill_tl"])
            assert th == sorted(th, key=lambda e_: e_[0]) and len(th) <= 300
    assert by_api()["debrief"]["ach12"]["data"]["mates"][1]["ach_more"] == 2


def test_debrief_list_states():
    dl = by_api()["debrief_list"]
    assert len(dl["twenty"]["data"]["items"]) == 20 and dl["empty"]["data"]["items"] == []
    assert any(not i["ready"] for i in dl["waiting"]["data"]["items"])


def test_state_light_fields():
    for e in by_api()["state"].values():
        d = e["data"]
        for k in ("coins", "debt", "party_rev", "coin_seq", "coin_events", "debrief_rev", "debrief_new"):
            assert k in d
        assert isinstance(d["coins"], int) and d["coins"] >= 0


# ---------------------------------------------------------------- P1：关闭 P0 的条件 1–5、7

WINDOW = {"ChampSelect", "GameStart", "InProgress"}
POST = {"WaitingForStats", "PreEndOfGame", "EndOfGame"}


def _closed_reason(d):
    """A.4 #2 Amendment 7 的判定顺序里，从夹具能观察到的条件（disabled / mode 看不到，单独处理）。"""
    r, mem = d["relay"], d["members"]
    peers2 = [m for m in mem if m["seamstress"] and not m["old"] and m["pid"]]
    order = [("no_relay", not r["configured"]),
             ("offline", r["configured"] and not r["connected"]),
             ("old_relay", r["connected"] and r["proto"] == 1),
             ("solo", len(mem) <= 1),
             ("not_party", len(peers2) < 2),
             ("phase", d["phase"] not in WINDOW)]
    return next((code for code, hit in order if hit), "mode")


def test_party_view_state_reason_order():
    """条件 1：每个 party_view 夹具的 phase / state / reason 都满足 Amendment 7 的判定顺序。"""
    pv = by_api()["party_view"]
    assert pv["lobby"]["data"]["bets"]["reason"] == "phase"
    assert pv["duel_void"]["data"]["bets"]["state"] == "settled"
    for st, e in pv.items():
        if not e["ok"]:
            continue
        d, b = e["data"], e["data"]["bets"]
        if b["state"] in ("settled", "settling"):
            assert d["phase"] in POST, st
        elif b["state"] in ("locked", "cancelled"):
            assert d["phase"] not in POST, st
        elif b["state"] == "open":
            assert d["phase"] in WINDOW and b["reason"] == "" and d["relay"]["connected"] and d["relay"]["proto"] == 2, st
            assert _closed_reason(d) == "mode", st          # 能观察到的关闭条件一个都不成立
        else:
            assert b["state"] == "closed", st
            assert b["round"] == "" and b["timer"] is None and b["markets"] == [], st
            if b["reason"] != "disabled":
                assert b["reason"] == _closed_reason(d), (st, b["reason"], _closed_reason(d))
        if b["state"] != "closed":
            assert b["reason"] == "", st
    assert {e["data"]["bets"]["reason"] for e in pv.values() if e["ok"]} >= {"phase", "disabled", "mode"}


def test_coin_board_relay_states():
    """条件 2：coin_board 都带 relay；old / none 只有我一行、vs 空；offline 保留最后一份榜 + stale_t。"""
    cb = by_api()["coin_board"]
    assert {"old_relay", "no_relay", "offline"} <= set(cb)
    for st, e in cb.items():
        d = e["data"]
        assert d["relay"] in ("ok", "old", "offline", "none"), st
        assert ("stale_t" in d) == (d["relay"] == "offline"), st
        if d["relay"] in ("old", "none"):
            assert len(d["rows"]) == 1 and d["rows"][0]["me"] and d["rows"][0]["mark"] == "" and d["vs"] == [], st
    assert cb["old_relay"]["data"]["relay"] == "old" and cb["no_relay"]["data"]["relay"] == "none"
    off = cb["offline"]["data"]
    assert len(off["rows"]) >= 3 and any(not r["me"] for r in off["rows"]) and off["stale_t"] > 0
    assert {r["mark"] for r in off["rows"]} >= {"most", "least"}


def test_debrief_kp_range_and_keys():
    """条件 3：0 ≤ kp ≤ 1，键都是我方下标。"""
    for st, e in by_api()["debrief"].items():
        if not e["ok"]:
            continue
        d = e["data"]
        mine = set(range(len(d["game"]["teams"][0]["players"])))
        assert d["kp"], st
        for k, v in d["kp"].items():
            assert int(k) in mine and 0 <= v <= 1, (st, k, v)
        for p in flat(d["game"]):
            assert 0 <= p["kp"] <= 1, (st, p["name"])


def test_long_names_consistent():
    """条件 4：long_names 的 mates 名字与 game.players[idx] 一致，而且真的长。"""
    d = by_api()["debrief"]["long_names"]["data"]
    ps = flat(d["game"])
    names = {m["name"] for m in d["mates"]}
    assert gen.LONG20 in names and gen.LONG60 in names
    for m in d["mates"]:
        assert ps[m["idx"]]["name"] == m["name"]


def test_other_exception_fixtures():
    """条件 5：preset_save.unknown、ach_list / hall_of_fame 的"其他异常"外壳（error 是消息、没有 extra）。"""
    apis = by_api()
    assert apis["preset_save"]["unknown"] == {"ok": False, "error": "unknown"}
    for api in ("ach_list", "hall_of_fame"):
        e = apis[api]["error"]
        assert e["ok"] is False and "extra" not in e and ":" in e["error"], api


def test_fixture_player_order_matches_d3():
    """条件 7：夹具里每一局都按 D.3 Amendment 7 的顺序排（与真实 game_detail 同一个检查，见 test_postgame）。"""
    games = [("hof_game." + st, e["data"]) for st, e in by_api()["hof_game"].items() if e["ok"]]
    games += [("debrief." + st, e["data"]["game"]) for st, e in by_api()["debrief"].items() if e["ok"]]
    for name, g in games:
        assert order_problems(g) == [], name
    for st, e in by_api()["debrief"].items():
        if e["ok"]:
            d = e["data"]
            n_mine = len(d["game"]["teams"][0]["players"])
            assert d["six"]["mvp"] < n_mine and (d["six"]["mvp_enemy"] == -1 or d["six"]["mvp_enemy"] >= n_mine), st
            th = d["game"].get("thread") or []
            n = len(flat(d["game"]))
            for ev in th:
                assert all(-1 <= i < n for i in [ev[3], ev[5]] + ev[4]), (st, ev)


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def test_affinity_fixtures_match_e5():
    # gate P1 条件 2（E.5 Amendment 7）：带 aff_parts 的行：场次分 = floor(60(1−e^(−g/30)) + 0.5)，
    # g < 5 时默契分 == 20，两部分之和 == affinity。只有 affinity 的 friend / duo 也必须落在同一公式的可能范围内。
    import math
    with_parts = only_total = 0
    for f in FILES:
        for d in _walk(load(f)):
            if "affinity" not in d or "games" not in d:
                continue
            g = d["games"]
            gp = math.floor(60 * (1 - math.exp(-g / 30)) + 0.5)
            if "aff_parts" in d:
                with_parts += 1
                p = d["aff_parts"]
                assert p["games"] == gp, f
                if g < 5:
                    assert p["synergy"] == 20, f
                assert 0 <= p["synergy"] <= 40 and p["games"] + p["synergy"] == d["affinity"], f
            else:
                only_total += 1
                if g < 5:
                    assert d["affinity"] == gp + 20, f
                assert gp <= d["affinity"] <= gp + 40, f
    assert with_parts >= 6 and only_total >= 10
