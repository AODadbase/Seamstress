"""R210 tester suite: scenario robustness (must pass) + known defects as strict xfails (see gates/R210-test.md).

Real-match tests need raw Riot JSON in $R210_REAL_DIR (default /tmp/riot; not in the repo: real names) and skip without it.
"""
from __future__ import annotations

import copy
import math
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from seamstress import charts, discord_bot as B, postgame as P, radar, score8 as S  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402
from tests.r210_tester import harness as H  # noqa: E402

ROOT = os.path.join(HERE, "..", "..")
REAL = [m for m in H.real_ids()]
need_real = pytest.mark.skipif(not REAL, reason="no raw Riot data in $R210_REAL_DIR")


def rep_of(g, match=True, timeline=True, rank=None, mut=None):
    g = copy.deepcopy(g)
    if mut:
        mut(g)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"] if match else None, "timeline": g["timeline"] if timeline else None, "rank": rank})
    P.assign_titles(rep)
    return rep


def check(rep):
    for p in rep.players:
        assert 0 <= p.total <= 100 and math.isfinite(p.total)
        assert set(p.six) == set(S.DIMS) and all(isinstance(v, int) and 0 <= v <= 100 for v in p.six.values())
        assert 1 <= p.trank <= len(rep.players)
    assert sum(1 for p in rep.mine if p.mvp) == 1


def frames(g):
    return g["timeline"]["info"]["frames"]


def strip(*types):
    def mut(g):
        for f in frames(g):
            f["events"] = [e for e in f["events"] if e.get("type") not in types]
    return mut


def set_mode(mode):
    def mut(g):
        g["eog"]["gameMode"] = mode
        g["match"]["gameMode"] = mode
    return mut


def names(vals):
    def mut(g):
        for i, p in enumerate(q for t in g["eog"]["teams"] for q in t["players"]):
            p["riotIdGameName"] = vals[i % len(vals)]
    return mut


def afk(g):
    p = g["eog"]["teams"][0]["players"][2]
    p["stats"] = {k: 0 for k in p["stats"]}
    st = g["match"]["participants"][2]["stats"]
    for k, v in list(st.items()):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            st[k] = 0


BASE = SIM.simulate(seed=3, v5=True)


# ================================================================ robustness (pass)
@pytest.mark.parametrize("minutes", [3.5, 4.9, 15.0, 52.0, 75.0])
@pytest.mark.parametrize("v5", [True, False])
def test_game_lengths(minutes, v5):
    rep = rep_of(SIM.simulate(seed=5, minutes=minutes, v5=v5))
    check(rep)
    c = P.curve_of(rep)
    assert (c is None) == (minutes < 5)
    for img in (charts.render_rank(charts.rank_rows_from_report(rep)), radar.render(rep, radar.members_for(rep))):
        assert img and len(img) <= 1024 * 1024


@pytest.mark.parametrize("mode", ["ARAM", "CHERRY", "URF", "NEXUSBLITZ", "TFT", ""])
def test_non_rift_modes_score_without_timeline(mode):
    rep = rep_of(BASE, mut=set_mode(mode))
    check(rep)
    assert rep.score8["role_based"] == (mode == "") and (rep.score8["curve"] is None) == (mode != "")


@pytest.mark.parametrize("mut", [strip("BUILDING_KILL"), strip("ELITE_MONSTER_KILL"), strip("CHAMPION_KILL"),
                                 strip("BUILDING_KILL", "ELITE_MONSTER_KILL", "CHAMPION_KILL", "WARD_PLACED", "WARD_KILL"),
                                 lambda g: frames(g).__setitem__(slice(None), frames(g)[:1]),
                                 lambda g: [f.__setitem__("participantFrames", {}) for f in frames(g)],
                                 lambda g: [e.pop("position", None) for f in frames(g) for e in f["events"]],
                                 lambda g: [f.__setitem__("events", None) for f in frames(g)],
                                 lambda g: g["match"].__setitem__("gameId", 42),
                                 lambda g: [p.__setitem__("puuid", "") for t in g["eog"]["teams"] for p in t["players"]],
                                 afk, names(["Same Name"]), names([""]), names(["🔥😈👑🧵✨🪡🎀🔥"]), names(["龍龘靐齉爩鱻麤龗灪吁龖厵滟爨癵驫"]),
                                 names(["**a**_b_`c`||d||", "# hi", "[x](http://a.b)", "@everyone"])])
def test_mutations_never_crash(mut):
    rep = rep_of(BASE, mut=mut)
    check(rep)
    pay = P.discord_payload(rep, "zh")
    assert P._total(pay["embeds"]) <= 6000 and len(pay["embeds"]) <= 10
    b = B.bundle(rep, {"language": "zh", "discord_channel_id": "123456789012345678"})
    assert B.text_total(b["message"]) <= 4000 and B.count_components(b["message"]) <= 40


@pytest.mark.parametrize("rank", [None, {}, {"tier": None}, "garbage", {"tier": "CHALLENGER", "division": "", "n": 10},
                                  {"tier": "EMERALD", "division": "IV", "n": 3}])
def test_rank_missing_or_partial(rank):
    rep = rep_of(BASE, rank=rank)
    check(rep)
    assert "`" in P.discord_payload(rep, "zh")["embeds"][0]["description"]


def _worst(kind, lang):
    import test_postgame as TP
    return TP._worst(kind, lang)


@pytest.mark.parametrize("kind", ["bets", "fame"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_discord_limits_worst_case(kind, lang):
    rep, pay = _worst(kind, lang)
    es = pay["embeds"]
    assert len(es) <= 10 and P._total(es) <= 6000
    for e in es:
        assert len(e.get("title", "")) <= 256 and len(e.get("description", "")) <= 4096 and len(e.get("fields", [])) <= 25
        assert all(len(f["name"]) <= 256 and len(f["value"]) <= 1024 for f in e.get("fields", []))
    b = B.bundle(rep, {"language": lang, "discord_channel_id": "123456789012345678"}, hof_found=5795, with_images=False)
    assert B.text_total(b["message"]) <= 4000 and B.count_components(b["message"]) <= 40
    assert all(len(p["full"]) <= 3900 and len(p["short"]) <= 3900 for p in b["players"]) and len(b["ach"]) <= 3900


# ================================================================ defects (strict xfail: flips to XPASS when fixed)
@pytest.mark.xfail(strict=True, reason="D1: downgrade() re-inserts the achievement text without re-fitting -> > 4000 chars, Discord rejects")
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_old_relay_downgrade_stays_under_text_limit(lang):
    rep, _ = _worst("bets", lang)
    b = B.bundle(rep, {"language": lang, "discord_channel_id": "123456789012345678"}, hof_found=5795, with_images=False)
    assert B.text_total(B.downgrade(b)["message"]) <= B.MAX_TEXT


@pytest.mark.xfail(strict=True, reason="D2: debrief.js rank-table header grid is hard-coded to 6 columns; 8 axis glyphs wrap onto the first row")
def test_debrief_rank_header_grid_follows_axis_count():
    src = open(os.path.join(ROOT, "seamstress", "ui", "debrief.js"), encoding="utf-8").read()
    rule = re.search(r"\.db-rth \.gls\{[^}]*\}", src).group(0)
    assert "repeat(6," not in rule


@pytest.mark.xfail(strict=True, reason="D3: radar radius = score / lobby max per axis, though the chart says 'ratings 0-100'")
def test_radar_radius_is_absolute_0_100():
    rep = rep_of(BASE)
    p = max(rep.players, key=lambda q: q.six["kda"])
    assert p.six["kda"] < 95
    assert abs(P.six_norm(p, P.six_top(rep))[0] - p.six["kda"] / 100.0) < 0.02


@pytest.mark.xfail(strict=True, reason="D4: radar badge = member order (me, party, damage); rank image badge = rank order")
def test_rank_image_and_radar_number_the_same_player_the_same():
    rep = rep_of(BASE)
    assert [p.name for p in radar.members_for(rep)] == [r["name"] for r in charts.rank_rows_from_report(rep)]


@pytest.mark.xfail(strict=True, reason="D5: a fully AFK player (all zeros) keeps Survival ~65 and total ~30, above real feeders")
def test_afk_player_is_not_rewarded_for_survival():
    rep = rep_of(BASE, mut=afk)
    p = rep.mine[2]
    assert p.six["survive"] <= 30 and p.total <= 20


@pytest.mark.xfail(strict=True, reason="D6: remake (< 5 min) is rated and gets an MVP like a full game")
def test_remake_is_not_rated():
    rep = rep_of(SIM.simulate(seed=5, minutes=3.5, v5=True))
    assert not any(p.mvp for p in rep.players)


@pytest.mark.xfail(strict=True, reason="D7: ties get consecutive badge numbers in the rank image while the text shows the shared rank")
def test_rank_rows_keep_ties():
    from tests.r210_tester import render_cases as RC
    rep = RC.force_scores(rep_of(BASE), [70, 70, 70, 40, 40, 70, 40, 40, 55, 55])
    rows = charts.rank_rows_from_report(rep)
    assert rows[0]["mvp"]            # the gold #1 row should be the MVP


# ================================================================ real Match-V5 / Timeline-V5 (skipped without data)
def real_reps(timeline=True):
    out = []
    for mid in REAL:
        m, t = H.load(mid)
        if m["info"]["gameMode"] == "CLASSIC" and (t or not timeline):
            out.append(H.rated(m, t if timeline else None))
    return out


@need_real
def test_real_matches_rate_cleanly():
    reps = real_reps(False)
    assert len(reps) >= 6
    for rep in reps:
        check(rep)
        assert rep.score8["src"]["match"] and rep.score8["role_based"] and not rep.score8["na"]
    tot = [p.total for rep in reps for p in rep.players]
    sd = (sum((x - sum(tot) / len(tot)) ** 2 for x in tot) / len(tot)) ** 0.5
    assert 45 <= sum(tot) / len(tot) <= 60 and sd >= 10


@need_real
def test_real_void_grubs_count_as_objectives():
    for rep in real_reps():
        gv = S.GV(rep, rep.match, rep.timeline)
        assert any(m["type"] == "HORDE" and m["who"] for m in gv.monsters)


@need_real
@pytest.mark.xfail(strict=True, reason="D8: 'gank' counts every off-lane kill for the whole game; ~73% of events are after the laning phase")
def test_real_gank_events_are_mostly_laning_phase():
    pre = post = 0
    for rep in real_reps():
        gv = S.GV(rep, rep.match, rep.timeline)
        for pv in gv.pvs:
            for t, _z, _w, _h in pv.tf["gank_ev"]:
                pre, post = pre + (t / 1000 < gv.lane_end), post + (t / 1000 >= gv.lane_end)
    assert pre > post


@need_real
@pytest.mark.xfail(strict=True, reason="D9: curve snapshots are biased low early: both teams average ~34 at minute 5 and ~50 at the end")
def test_real_curve_has_no_time_trend():
    a, b = [], []
    for rep in real_reps():
        c = P.curve_of(rep)
        a.append((c["mine"][0] + c["enemy"][0]) / 2)
        b.append((c["mine"][-1] + c["enemy"][-1]) / 2)
    assert abs(sum(a) / len(a) - sum(b) / len(b)) < 6


@need_real
@pytest.mark.xfail(strict=True, reason="D10: tank baselines for MID / BOT / UTILITY are too low on real V5 data (means 61 / 66 / 71 vs TOP 50)")
def test_real_tank_axis_is_role_neutral():
    by = {r: [] for r in S.ROLES}
    for rep in real_reps():
        for p in rep.players:
            by[p.role].append(p.six["tank"])
    means = {r: sum(v) / len(v) for r, v in by.items()}
    assert max(means.values()) - min(means.values()) < 12
