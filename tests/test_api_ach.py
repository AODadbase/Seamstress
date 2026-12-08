"""A.4 #10 / #18–#21 针织成就接口（P4c）：外壳 {ok,data} / {ok,error,extra}、与 P0 夹具逐层同键、B.0.9 隐藏不泄露、
筛选 / 排序 / 分页语义、ach_list p95 < 60 ms（N=170 → 5795 条）。也是 test_visibility 的接口部分（gate P4a）。"""
import json
import os
import random
import statistics
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as F  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import champs as C  # noqa: E402
from seamstress import titles as T  # noqa: E402
from seamstress.app import ach_api, envelope  # noqa: E402
from seamstress.postgame import HallOfFame  # noqa: E402

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ui")


def fx(name):
    return json.load(open(os.path.join(UI, name + ".json"), encoding="utf-8"))


def call(hof, name, a=None):
    return envelope(ach_api, hof, name, a or {})


@pytest.fixture(scope="module")
def hof(tmp_path_factory):
    """N=170，打了 300 局真实对局（我 + 4 个队友、随机英雄），再给一个英雄开封 + 彩蛋、一个已触发的手写隐藏。"""
    cat = A.synthetic_champs(170)
    h = HallOfFame(str(tmp_path_factory.mktemp("ach") / "hall_of_fame.json"), champs=cat)
    h._save = lambda: None
    rnd = random.Random(5)
    pool = [F.report(10 + i, seed=i, win=i % 3 != 0, party=("sona", "jinx"), kills=40, me_penta=int(i == 3))
            for i in range(12)]
    for i in range(300):
        rep = pool[i % len(pool)]
        rep.game_id, rep.t, rep.new_party = 1000 + i, F.ts(2026, 1, 1, 12) + i * 3000, []
        for p in rep.players:
            p.unlocked, p.new_hidden = [], []
            if p.mine:
                p.champion_id = rnd.choice((1, 2, 3, 7, 8, 9, 13, 14, 15, 20))
        h.record(rep)
    me = next(st for st in h.data["players"].values() if st.get("me"))
    for b in C.GENERIC_IDS[:6]:
        me["ach"].setdefault(f"{b}@1", {"t": 1700000000, "game": 0})
    me["ach"]["cs_secret@1"] = {"t": 1700000500, "game": 1290}
    me["ach"]["hx_pi"] = {"t": 1700000600, "game": 1295}
    return h


def me(h):
    return next(st for st in h.data["players"].values() if st.get("me"))


def keys_match(mine, want, path="data"):
    """逐层同键：dict 键集合相同；list 比第一个元素。"""
    if isinstance(want, dict):
        assert isinstance(mine, dict) and set(mine) == set(want), (path, sorted(set(mine) ^ set(want)))
        for k in want:
            if want[k] is not None and mine[k] is not None and k not in ("facets", "fame", "obj", "cat", "rarity"):
                keys_match(mine[k], want[k], f"{path}.{k}")
    elif isinstance(want, list) and want and isinstance(want[0], (dict, list)):
        assert isinstance(mine, list) and mine, path
        keys_match(mine[0], want[0], f"{path}[0]")


# ---------------------------------------------------------------- 外壳与夹具同键
def test_envelope_and_fixture_shapes(hof):
    r = call(hof, "ach_list", {"kind": "personal", "collapse": True})
    assert r["ok"] is True and set(r) == {"ok", "data"}
    keys_match(r["data"], fx("ach_list.personal")["data"])
    assert set(r["data"]["facets"]) == set(fx("ach_list.personal")["data"]["facets"]) == {"cat", "rarity", "status"}
    flat = call(hof, "ach_list", {"kind": "all", "collapse": False})["data"]
    keys_match(flat, fx("ach_list.flat")["data"])
    assert "ladder" not in flat["items"][0]
    keys_match(call(hof, "ach_champs", {})["data"], fx("ach_champs.twelve")["data"])
    keys_match(call(hof, "ach_champ", {"cid": 1})["data"], fx("ach_champ.open")["data"])
    sealed = call(hof, "ach_champ", {"cid": 170})["data"]
    keys_match(sealed, fx("ach_champ.sealed")["data"])
    assert sealed["special"] == [{"sealed": True, "need": 5, "have": A.generic_unlocked(me(hof)["ach"], 170)}]
    assert sealed["secret"] is None
    got = sorted((v["t"], a) for a, v in me(hof)["ach"].items()
                 if v["game"] and not (hof.data["detail"].get(str(v["game"])) or {"slim": True}).get("slim"))
    keys_match(call(hof, "ach_get", {"id": got[-1][1]})["data"], fx("ach_get.got")["data"])
    keys_match(call(hof, "ach_get", {"id": "kills_10k"})["data"], fx("ach_get.ladder")["data"])
    for bad in ({"name": "ach_champ", "a": {"cid": 99999}}, {"name": "ach_champ", "a": {"cid": "x"}},
                {"name": "ach_get", "a": {"id": "nope"}}, {"name": "ach_get", "a": {"id": "hx_needle"}}):
        assert call(hof, bad["name"], bad["a"]) == {"ok": False, "error": "unknown"} == fx("ach_champ.unknown")


def test_hall_of_fame_v3_summary(hof):
    j = hof.to_json()
    want = fx("hall_of_fame.normal")["data"]
    assert set(want) <= set(j) and not (set(j) & LEGACY_10)          # M4：旧窗口兼容字段已删
    keys_match(j["ach"], want["ach"])
    assert len(j["recent"]) <= 12
    assert {k["id"] for k in j["ach"]["kinds"]} == {"personal", "team", "champion"}
    st = me(hof)
    assert [k["total"] for k in j["ach"]["kinds"]] == list(A.totals(hof.cat, set(st["ach"]), A.appeared_of(st)).values())
    assert sum(t["total"] for t in j["ach"]["tiers"].values()) == sum(k["total"] for k in j["ach"]["kinds"])
    assert j["ach"]["hidden_found"] == A.hidden_found(st["ach"]) >= 2
    assert all(h["unlocked"] for h in j["hidden"]) and j["hidden_found"] == len(j["hidden"])


# M4（gate P4c / P4d / P9）：U4 换掉旧窗口以后删掉的 #10 旧字段；test_legacy_hof.py 随之删除，留下的约束在下面
LEGACY_10 = {"ach_found", "ach_total", "party_found", "party_total", "hidden_total", "games", "wins"}
UI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seamstress", "ui")


def ui_reads_10() -> set:
    """#10 的读者 = 针织成就整页（stitchwork.js 的 S.hof / H）与 recap.js 的名字查询（HOFv()）。"""
    import re
    sw = open(os.path.join(UI_DIR, "stitchwork.js"), encoding="utf-8").read()
    rc = open(os.path.join(UI_DIR, "recap.js"), encoding="utf-8").read()
    keys = set(re.findall(r"\bS\.hof\.([A-Za-z_]\w*)", sw)) | set(re.findall(r"\bH\.([A-Za-z_]\w*)", sw))
    keys |= set(re.findall(r"\(HOFv\(\) \|\| \{\}\)\.([A-Za-z_]\w*)", rc)) | set(re.findall(r"\bH\.([A-Za-z_]\w*)", rc))
    assert {"ach", "hidden", "party", "titles", "modes"} <= keys
    return keys


def test_hall_of_fame_no_legacy_fields_and_ui_reads_present(hof, tmp_path):
    """#10 只剩 v3 字段：UI 读的键都在、不是 null，旧字段与 players[].achievements 一个都没有；
    输出里没有 null / NaN / undefined；"我"的占位键 k: 不输出；hidden[].first.key 不是 puuid。"""
    import math
    from seamstress import postgame
    reads = ui_reads_10()
    fresh = HallOfFame(str(tmp_path / "h.json"))
    fresh.data["players"][postgame.ME_PENDING] = {"name": "", "me": True, "counters": {}, "ach": {}}
    for h in (hof, fresh):
        j = envelope(h.to_json)["data"]
        assert not (reads & LEGACY_10) and not (set(j) & LEGACY_10)
        assert all(k in j and j[k] is not None for k in reads), reads - set(j)
        assert all("achievements" not in p for p in j["players"]) and all(p["name"] for p in j["players"])
        text = json.dumps(j, ensure_ascii=False)
        assert "undefined" not in text and "NaN" not in text and "pu-" not in text

        def walk(o, path="HOF"):
            if isinstance(o, dict):
                for k, v in o.items():
                    walk(v, f"{path}.{k}")
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    walk(v, f"{path}[{i}]")
            else:
                assert o is not None and not (isinstance(o, float) and math.isnan(o)), path
        walk(j)
        assert len(j["recent"]) <= 12 and all(isinstance(r["first"].get("t"), int) for r in j["recent"])
    assert envelope(fresh.to_json)["data"]["players"] == []


def test_hof_game_returns_slim_detail(hof):
    """M4：hof_game 不再把瘦身局变成 null（旧窗口规则）；stitchwork.js 按 g.slim 画瘦身计分板，null 只表示已清理。"""
    det = hof.data["detail"]
    gid, g = next((k, v) for k, v in det.items() if v.get("slim"))
    assert hof.game(gid) is g and hof.game(int(gid))["slim"] is True
    full = next(k for k, v in det.items() if not v.get("slim"))
    assert hof.game(full)["teams"] and hof.game(1) is None
    assert "g.slim" in open(os.path.join(UI_DIR, "stitchwork.js"), encoding="utf-8").read()


# ---------------------------------------------------------------- B.0.9：隐藏不泄露（接口部分）
def test_untriggered_hidden_never_leak(hof):
    st = me(hof)
    got = set(st["ach"])
    hidden_names = [(e["id"], e["zh"], e["en"]) for e in hof.cat.entries if e["hidden"] and e["id"] not in got]
    assert len(hidden_names) > 200
    everything = call(hof, "ach_list", {"kind": "all", "collapse": False, "limit": 120})["data"]
    seen = set()
    for off in range(0, everything["total"], 120):
        page = call(hof, "ach_list", {"kind": "all", "collapse": False, "limit": 120, "offset": off})["data"]
        seen |= {i["id"] for i in page["items"]}
    assert len(seen) == everything["total"]
    assert not [i for i, *_ in hidden_names if i in seen]
    for i, zh, en in hidden_names[:40] + [x for x in hidden_names if x[0].startswith("cs_secret")][:5]:
        for q in (zh, en.lower()):
            assert not [x for x in call(hof, "ach_list", {"kind": "all", "q": q, "collapse": False})["data"]["items"]
                        if x["id"] == i]
        assert call(hof, "ach_get", {"id": i})["error"] == "unknown"
    # 已触发的手写隐藏 / 彩蛋照常出现
    assert "hx_pi" in seen and "cs_secret@1" in seen
    assert call(hof, "ach_get", {"id": "hx_pi"})["data"]["hidden"] is True
    # facets 计数也不含未触发的隐藏：与可见规则一致
    vis = A.visible(hof.cat, got, A.appeared_of(st))
    assert everything["total"] == len(vis)
    assert sum(everything["facets"]["rarity"].values()) == len(vis)
    text = json.dumps(hof.to_json(), ensure_ascii=False)
    assert not [i for i, *_ in hidden_names if f'"{i}"' in text]
    assert not [t[0] for t in T.HIDDEN if t[0] not in hof.data["hidden"] and f'"id": "{t[0]}"' in text]


def test_visible_fast_matches_b09_rules(hof):
    st = me(hof)
    got = set(st["ach"])
    for app in (None, A.appeared_of(st), set()):
        assert [e["id"] for e in A.visible_fast(hof.cat, got, app)] == [e["id"] for e in A.visible(hof.cat, got, app)]


def test_showcase_rarest_newest(hof):
    sc = A.showcase(hof.cat, me(hof))
    assert len(sc) == 6 and all(i in me(hof)["ach"] for i in sc)
    ranks = [A._RANK[hof.cat.get(i)["rarity"]] for i in sc]
    assert ranks == sorted(ranks, reverse=True)


# ---------------------------------------------------------------- 筛选 / 排序 / 分页
def test_filters_and_status(hof):
    st = me(hof)
    d = call(hof, "ach_list", {"kind": "personal", "status": "got", "collapse": False, "limit": 120})["data"]
    assert d["items"] and all(i["got"] and i["kind"] == "personal" for i in d["items"])
    d = call(hof, "ach_list", {"kind": "personal", "status": "progress", "collapse": False, "limit": 120})["data"]
    assert d["items"] and all(not i["got"] and 0 < i["have"] < i["need"] for i in d["items"])
    d = call(hof, "ach_list", {"kind": "personal", "status": "locked", "collapse": False, "limit": 120})["data"]
    assert d["items"] and all(not i["got"] and i["have"] == 0 for i in d["items"])
    d = call(hof, "ach_list", {"kind": "team", "tiers": ["prism"], "collapse": False})["data"]
    assert d["items"] and all(i["rarity"] == "prism" and i["kind"] == "team" for i in d["items"])
    assert call(hof, "ach_list", {"tiers": []})["data"]["total"] == call(hof, "ach_list", {})["data"]["total"]
    d = call(hof, "ach_list", {"cat": "a_kill", "collapse": False})["data"]
    assert d["items"] and {i["cat"] for i in d["items"]} == {"a_kill"} and d["facets"]["cat"]["a_kill"] == d["total"]
    assert len(d["facets"]["cat"]) > 1                                  # facets 不受 cat 自己的筛选影响
    a = call(hof, "ach_list", {"q": "PENTA", "collapse": False, "limit": 120})["data"]
    b = call(hof, "ach_list", {"q": "penta", "collapse": False, "limit": 120})["data"]
    assert a["total"] == b["total"] > 0
    d = call(hof, "ach_list", {"kind": "champion", "cid": 1, "collapse": False, "limit": 120})["data"]
    assert d["items"] and {i["cid"] for i in d["items"]} == {1}
    assert {i["id"] for i in d["items"]} >= {"cs_sig@1", "cs_feat@1", "cs_secret@1"}    # 已开封 + 已触发的彩蛋
    tag = hof.cat.champs.primary(2)
    d = call(hof, "ach_list", {"kind": "champion", "tag": tag, "collapse": False, "limit": 120})["data"]
    assert d["items"] and all(tag in hof.cat.champs.tags(i["cid"]) for i in d["items"])
    # 没出现过的英雄不进列表（A.4 #10：21 × 已出现英雄）
    d = call(hof, "ach_list", {"kind": "champion", "collapse": False, "limit": 120})["data"]
    assert not [i for i in d["items"] if i["cid"] and i["cid"] not in A.appeared_of(st)]


def test_collapse_sort_and_paging(hof):
    d = call(hof, "ach_list", {"kind": "personal", "collapse": True, "limit": 120})["data"]
    fams = [(i["family"], i["cid"]) for i in d["items"]]
    assert len(fams) == len(set(fams))
    lad = next(i for i in d["items"] if i["family"] == "kills")
    assert [x["id"] for x in lad["ladder"]][0] == "kills_100" and lad["id"] == next(x["id"] for x in lad["ladder"] if not x["got"])
    # near：未解锁按 have/need 降序，已解锁排最后
    d = call(hof, "ach_list", {"kind": "personal", "sort": "near", "collapse": False, "limit": 120,
                               "offset": 0})["data"]
    open_ = [i["have"] / i["need"] for i in d["items"] if not i["got"]]
    assert open_ == sorted(open_, reverse=True)
    last = call(hof, "ach_list", {"kind": "personal", "sort": "near", "collapse": False, "limit": 1,
                                  "offset": d["total"] - 1})["data"]["items"][0]
    assert last["got"]
    rec = call(hof, "ach_list", {"sort": "recent", "collapse": False, "limit": 50})["data"]["items"]
    assert [i["t"] for i in rec] == sorted((i["t"] for i in rec), reverse=True)
    tier = call(hof, "ach_list", {"sort": "tier", "collapse": False, "limit": 50})["data"]["items"]
    assert {i["rarity"] for i in tier} == {"prism"}
    names = call(hof, "ach_list", {"sort": "name", "lang": "en", "collapse": False, "limit": 50})["data"]["items"]
    assert [i["en"].lower() for i in names] == sorted(i["en"].lower() for i in names)
    assert len(call(hof, "ach_list", {"limit": 999})["data"]["items"]) == 120        # limit ≤ 120
    end = call(hof, "ach_list", {"offset": 10_000})["data"]
    assert end["items"] == [] and end["total"] > 0 and end["offset"] == 10_000


def test_ach_champs_and_champ(hof):
    d = call(hof, "ach_champs", {})["data"]
    assert d["total"] == 170 and len(d["items"]) == 170
    assert [i["games"] for i in d["items"]] == sorted((i["games"] for i in d["items"]), reverse=True)
    one = next(i for i in d["items"] if i["cid"] == 1)
    assert one["gate"]["open"] and one["gate"]["have"] >= 5 and one["secrets"] == 1
    assert one["visible"] == 21 + 2 + 1 and one["found"] == sum(1 for a in me(hof)["ach"] if a.endswith("@1"))
    assert call(hof, "ach_champs", {"q": "champ17"})["data"]["items"][0]["cid"] == 17
    t = call(hof, "ach_champs", {"tag": "tank"})["data"]["items"]
    assert t and all("tank" in i["tags"] for i in t)
    prog = call(hof, "ach_champs", {"sort": "progress"})["data"]["items"]
    assert [i["found"] / i["visible"] for i in prog] == sorted((i["found"] / i["visible"] for i in prog), reverse=True)
    c = call(hof, "ach_champ", {"cid": 1})["data"]
    assert len(c["generic"]) == 21 and [i["id"] for i in c["special"]] == ["cs_sig@1", "cs_feat@1"]
    assert c["secret"]["id"] == "cs_secret@1" and c["override"] is False


def test_ach_get_first_and_pruned(hof):
    st = me(hof)
    meta = next(a for a, v in st["ach"].items() if v["game"] == 0 and hof.cat.get(a))
    assert call(hof, "ach_get", {"id": meta})["data"]["first"] == {"t": st["ach"][meta]["t"], "game": 0, "pruned": False}
    pr = next((a for a, v in st["ach"].items() if v["game"] and str(v["game"]) not in hof.data["detail"] and hof.cat.get(a)),
              None)
    if pr:
        f = call(hof, "ach_get", {"id": pr})["data"]["first"]
        assert f["pruned"] is True and "detail" not in f
    assert call(hof, "ach_get", {"id": "kills_10k"})["data"]["first"] is None


# ---------------------------------------------------------------- 性能
def test_ach_list_p95_under_60ms(hof):
    assert len(hof.cat) == 5795
    rnd = random.Random(1)
    queries = []
    for _ in range(80):
        queries.append({"kind": rnd.choice(["all", "personal", "team", "champion"]), "collapse": rnd.random() < 0.7,
                        "sort": rnd.choice(A.SORTS), "status": rnd.choice(["all", "got", "progress", "locked"]),
                        "tiers": rnd.sample(["silver", "gold", "prism"], rnd.randint(0, 2)),
                        "q": rnd.choice(["", "", "五杀", "a", "Squad"]), "offset": rnd.choice([0, 60, 600]), "limit": 60})
    times = []
    for q in queries:
        t = time.perf_counter()
        r = call(hof, "ach_list", q)
        times.append(time.perf_counter() - t)
        assert r["ok"]
    times.sort()
    p95 = times[int(len(times) * 0.95) - 1]
    print(f"\nach_list（5795 条）p95 = {p95 * 1000:.1f} ms，中位数 {statistics.median(times) * 1000:.1f} ms")
    assert p95 < 0.060
