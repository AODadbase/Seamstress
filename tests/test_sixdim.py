"""WS3 六维复合评分：权重、归一化、缺字段重新分配权重、没有视野的模式、名次 / 回顾页数据。"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ws3_games as G  # noqa: E402

from seamstress import postgame as P  # noqa: E402
from seamstress import sixdim as S  # noqa: E402


def test_weights_sum_to_one_and_ids_unique():
    for k, ms in S.METRICS.items():
        assert abs(sum(m.w for m in ms) - 1) < 1e-9, k
        assert 3 <= len(ms) <= 4
    ids = [m.id for ms in S.METRICS.values() for m in ms]
    assert len(ids) == len(set(ids))
    assert set(S.METRICS) == set(P.SIX) | {"survive"}


@pytest.mark.parametrize("seed", range(30))
def test_ratings_in_range_and_ranks_follow(seed):
    rep = G.game(seed)
    P.rank_six(rep)
    for k in P.SIX:
        vals = [p.six[k] for p in rep.players]
        assert all(0 <= v <= 100 for v in vals)
        for p in rep.players:
            assert p.ranks[k] == 1 + sum(1 for v in vals if v > p.six[k])
            assert len(p.subs[k]) >= 2 and all(0 <= n <= 1 for _id, _v, n in p.subs[k])


def test_best_everywhere_scores_100():
    rep = G.game(1, "CLASSIC")
    rep.thread = []
    god = rep.players[0]
    for f, v in (("kills", 40), ("assists", 40), ("deaths", 0), ("damage", 1e6), ("taken", 1e6), ("mitigated", 1e6),
                 ("gold", 1e6), ("cs", 2000), ("cc", 5000), ("vision", 900), ("heal_team", 1e6)):
        setattr(god, f, v)
    god.tl["solo_kills"] = 30
    for k in ("WARD_PLACED", "WARD_KILLED", "VISION_WARDS_BOUGHT_IN_GAME", "LEVEL", "TOTAL_TIME_CROWD_CONTROL_DEALT",
              "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES", "TOTAL_HEAL"):
        god.s[k] = 1e7
    god.s["TOTAL_HEAL_ON_TEAMMATES"] = 0
    P.rank_six(rep)
    assert god.six["kda"] == 100 and god.six["tank"] == 100 and god.six["farm"] == 100 and god.six["vision"] == 100
    assert all(r == 1 for r in god.ranks.values())


def test_missing_metric_dropped_and_reweighted():
    rep = G.game(2, "CLASSIC")
    for p in rep.players:
        p.s.pop("WARD_PLACED"); p.s.pop("WARD_KILLED"); p.s.pop("VISION_WARDS_BOUGHT_IN_GAME")
    rep.thread = None
    P.rank_six(rep)
    for p in rep.players:
        assert [m for m, *_ in p.subs["vision"]] == ["vspm"]                 # 只剩分均视野
        assert [m for m, *_ in p.subs["kda"]] == ["kda", "kp", "dpm_death"]  # 没有事件 → 没有单杀
    best = max(rep.players, key=lambda q: q.vision)
    assert best.six["vision"] == 100                                       # 权重重新分配到剩下的一项


def test_no_vision_mode_uses_survival():
    rep = G.game(4, "ARAM")
    P.rank_six(rep)
    assert [m for m, *_ in rep.players[0].subs["vision"]] == ["alive_pct", "life_avg", "life_max"]


def test_monotonic_in_damage():
    rep = G.game(9, "CLASSIC")
    P.rank_six(rep)
    p = rep.players[3]
    before = p.six["dmg"]
    rep2 = copy.deepcopy(rep)
    rep2.players[3].damage *= 1.5
    P.rank_six(rep2)
    assert rep2.players[3].six["dmg"] >= before


def test_detail_and_debrief_carry_breakdown():
    from seamstress import debrief
    rep = G.game(6, "CLASSIC")
    P.assign_titles(rep)
    g = P.game_detail(rep, with_thread=True)
    assert g["sv"] == 2
    p0 = P.detail_players(g)[0]
    assert set(p0["sub"]) == set(P.SIX) and all(0 <= r[2] <= 100 for rows in p0["sub"].values() for r in rows)
    assert "sub" not in P.detail_players(P.game_detail(rep))[0]           # 名人堂那份不带拆解
    six = debrief.six_block(g)
    assert six["rated"] and len(six["subs"]) == 10 and six["bt"][0]["id"] == p0["bt"]
    assert six["sub_names"]["zh"]["dpm"] == "分均伤害"


@pytest.mark.parametrize("mid,v,out", [("kp", 0.734, "73%"), ("cspm", 8.26, "8.3"), ("dmg_gold", 1.234, "1.23"),
                                       ("life_max", 754, "12:34"), ("dpm", 812.4, "812"), ("taken_pm", 12345, "12.3k")])
def test_fmt(mid, v, out):
    assert S.fmt(mid, v) == out
