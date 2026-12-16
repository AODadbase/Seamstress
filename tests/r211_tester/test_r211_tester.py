"""R211 tester suite (independent QA of 2.1.1 expectation adjustments). Offline, synthetic games only, no /tmp.

Passing tests = properties that hold. `xfail(strict=True)` tests pin defects found in gates/R211-qa.md:
they turn into failures (XPASS) once the defect is fixed, so whoever fixes it flips the marker.
"""
from __future__ import annotations

import copy
import json
import os
import random
import threading
import time

import pytest

from seamstress import accum, adjust as A, opgg, postgame as P, score8 as S
from tests import r210_sim as SIM

RANK = {"tier": "GOLD", "division": "II", "n": 8}
CHAMPS = (122, 64, 103, 51, 412, 516, 121, 238, 222, 117)       # Darius Lee Ahri Caitlyn Thresh / Ornn Kha'Zix Zed Jinx Lulu
BUMPS = (("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions", 1.35), ("NUM_DEATHS", "deaths", 0.5),
         ("MINIONS_KILLED", "totalMinionsKilled", 1.2), ("VISION_SCORE", "visionScore", 1.4),
         ("TIME_CCING_OTHERS", "timeCCingOthers", 1.6), ("ASSISTS", "assists", 1.5), ("CHAMPIONS_KILLED", "kills", 1.5))


def game(seed=3):
    g = copy.deepcopy(SIM.simulate(seed, minutes=30.0, v5=True))
    ps = [p for t in g["eog"]["teams"] for p in t["players"]]
    mp = dict(zip([p["championId"] for p in ps], CHAMPS))
    for p in ps:
        p["championId"] = mp[p["championId"]]
    for p in g["match"]["participants"]:
        p["championId"] = mp[p["championId"]]
    return g


def rated(g, adj):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": RANK})
    rep.adj = adj
    P.rank_six(rep)
    return rep


def random_table(g, rnd):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": RANK})
    gv = S.GV(rep, rep.match, None)
    k = {}
    for pv in gv.pvs:
        f = {m: round(rnd.uniform(-A.CAP_ALL, A.CAP_ALL), 3) for m in A.ADJ_METRICS if rnd.random() < 0.6}
        e = round(rnd.uniform(-1, 1), 3)
        k[A.entry_key(pv.role, pv.p.champion_id, pv.opp.p.champion_id if pv.opp else 0)] = {"f": f, "e": e}
    return {"v": A.V, "k": k, "src": ["class"]}


def bump(g, idx, k_eog, k_v5, k):
    g = copy.deepcopy(g)
    ps = [p for t in g["eog"]["teams"] for p in t["players"]]
    cid = ps[idx]["championId"]
    old = ps[idx]["stats"].get(k_eog) or 0
    new = int(old * k) if k_eog == "NUM_DEATHS" else old * k
    if new == old:
        return None
    ps[idx]["stats"][k_eog] = new
    for p in g["match"]["participants"]:
        if p["championId"] == cid:
            st = p.get("stats", p)
            if k_v5 in st:
                st[k_v5] = new
    return g


# ---------------------------------------------------------------- properties that hold
@pytest.mark.parametrize("seed", [3, 8])
def test_monotone_under_random_tables_for_every_player_and_stat(seed):
    """Same correction table: raising one player's damage / CS / vision / CC / K / A or lowering deaths never lowers
    that player's total, and never by more than plain 2.1.0 scoring does (gold is excluded: dmg-per-gold is a ratio)."""
    g = game(seed)
    adj = random_table(g, random.Random(seed))
    a0, p0 = rated(g, adj), rated(g, None)
    bad = []
    for idx in range(10):
        for k_eog, k_v5, k in BUMPS:
            gb = bump(g, idx, k_eog, k_v5, k)
            if gb is None:
                continue
            da = rated(gb, adj).players[idx].total - a0.players[idx].total
            dp = rated(gb, None).players[idx].total - p0.players[idx].total
            if da < min(-0.05, dp - 0.05):
                bad.append((idx, k_eog, round(da, 2), round(dp, 2)))
    assert not bad


@pytest.mark.parametrize("seed", [1, 2, 5])
def test_cap_and_ranges_hold_under_random_tables(seed):
    g = game(seed)
    adj = random_table(g, random.Random(100 + seed))
    a, p = rated(g, adj), rated(g, None)
    assert all(abs(x.total - y.total) <= S.ADJ_TOTAL_CAP + 1e-6 for x, y in zip(a.players, p.players))
    assert all(0 <= x.total <= 100 and all(v is None or 0 <= v <= 100 for v in x.six.values()) for x in a.players)
    assert a.score8["plain"] == [round(x.total, 1) for x in p.players]


def test_stored_table_rerates_bit_identically_after_json_roundtrip():
    g = game(4)
    adj = random_table(g, random.Random(4))
    a = rated(g, adj)
    b = rated(g, json.loads(json.dumps(a.score8["adj"])))
    assert [x.total for x in a.players] == [x.total for x in b.players] and [x.six for x in a.players] == [x.six for x in b.players]


def test_empty_or_foreign_tables_are_identical_to_2_1_0():
    g = game(6)
    ref = [x.total for x in rated(g, None).players]
    for adj in ({}, {"v": A.V, "k": {}}, {"v": 99, "k": {"TOP|1|2": {"f": {"dmg_pm": 0.4}}}}, {"v": A.V, "k": {"nobody|0|0": {"f": {"dmg_pm": 0.4}}}}):
        assert [x.total for x in rated(g, adj).players] == ref, adj


def test_store_contains_no_identifiers_after_learning(tmp_path):
    g = game(7)
    rep = rated(g, None)
    st = accum.Store(str(tmp_path / "score_accum.json"))
    ad = A.Adjuster(type("C", (), {"general": {}})(), str(tmp_path), store=st, client=opgg.Client(None, enabled=lambda: False))
    rep.match["info"]["gameVersion"] = "16.24.1.1"
    assert ad.learn(rep)
    txt = (tmp_path / "score_accum.json").read_text(encoding="utf-8")
    for p in rep.players:
        for s in (p.name, getattr(p, "puuid", ""), str(rep.game_id)):
            assert not s or len(s) < 4 or s not in txt


# ---------------------------------------------------------------- defects (see gates/R211-qa.md)
@pytest.mark.xfail(strict=True, reason="R211-qa S2: a non-numeric value inside an otherwise valid table makes every scoring stage fail -> game unrated")
def test_a_bad_value_inside_the_table_falls_back_to_unadjusted_scoring():
    g = game(9)
    adj = random_table(g, random.Random(9))
    k = next(iter(adj["k"]))
    adj["k"][k]["f"]["dmg_pm"] = "x"
    rep = rated(g, adj)
    assert not rep.score8.get("unrated") and rep.score8["src"]["match"]


@pytest.mark.xfail(strict=True, reason="R211-qa B1: .bad-* / .vN.bak backups are never purged and survive 'clear collected data'")
def test_clear_removes_backups_of_calibration_data(tmp_path):
    p = tmp_path / "score_accum.json"
    p.write_text("{broken", encoding="utf-8")
    st = accum.Store(str(p))
    (tmp_path / "score_accum.json.v7.bak").write_text("{}", encoding="utf-8")
    ad = A.Adjuster(type("C", (), {"general": {}})(), str(tmp_path), store=st, client=opgg.Client(str(tmp_path / "opgg_cache.json")))
    ad.clear()
    assert sorted(os.listdir(tmp_path)) <= ["opgg_cache.json", "score_accum.json"]


@pytest.mark.xfail(strict=True, reason="R211-qa S6: requests in flight during 'clear' write their results back into the cleared cache")
def test_clear_during_fetch_leaves_the_cache_empty(tmp_path):
    def slow(body):
        time.sleep(0.3)
        return {"jsonrpc": "2.0", "id": 1, "error": {"code": 1, "message": "no data"}}
    c = opgg.Client(str(tmp_path / "opgg_cache.json"), post=slow)
    c.gather([opgg.job_analysis("AHRI", "mid", "gold")], "16.24", 0.01)
    c.clear()
    end = time.time() + 5
    while c.flying and time.time() < end:
        time.sleep(0.02)
    assert c.data["e"] == {}


def test_backups_are_dated_and_detectable(tmp_path):
    """Helper fact for B1: the backup name carries the time it was made, so a startup purge can age it out."""
    p = tmp_path / "score_accum.json"
    p.write_text("[]", encoding="utf-8")
    accum.Store(str(p), clock=lambda: 1_800_000_000.0)
    assert (tmp_path / "score_accum.json.bad-1800000000").exists()
