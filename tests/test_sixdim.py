"""WS3 六维复合评分（2.0.3；R210 起 postgame 改用 score8 八维，sixdim 只留给旧记录的显示与这份回归测试）：
权重、归一化、缺字段重新分配权重、没有视野的模式、名次。"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ws3_games as G  # noqa: E402

from seamstress import postgame as P  # noqa: E402
from seamstress import sixdim as S  # noqa: E402


def _rate(rep):
    """2.0.3 的 rank_six：sixdim.rate + 名次（并列同名次）。"""
    S.rate(rep)
    for k in S.SIX:
        vals = sorted((p.six[k] for p in rep.players), reverse=True)
        for p in rep.players:
            p.ranks = dict(p.ranks or {})
            p.ranks[k] = vals.index(p.six[k]) + 1


def test_weights_sum_to_one_and_ids_unique():
    for k, ms in S.METRICS.items():
        assert abs(sum(m.w for m in ms) - 1) < 1e-9, k
        assert 3 <= len(ms) <= 4
    ids = [m.id for ms in S.METRICS.values() for m in ms]
    assert len(ids) == len(set(ids))
    assert set(S.METRICS) == set(S.SIX) | {"survive"}


@pytest.mark.parametrize("seed", range(30))
def test_ratings_in_range_and_ranks_follow(seed):
    rep = G.game(seed)
    _rate(rep)
    for k in S.SIX:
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
    _rate(rep)
    assert god.six["kda"] == 100 and god.six["tank"] == 100 and god.six["farm"] == 100 and god.six["vision"] == 100
    assert all(r == 1 for r in god.ranks.values())


def test_missing_metric_dropped_and_reweighted():
    rep = G.game(2, "CLASSIC")
    for p in rep.players:
        p.s.pop("WARD_PLACED"); p.s.pop("WARD_KILLED"); p.s.pop("VISION_WARDS_BOUGHT_IN_GAME")
    rep.thread = None
    _rate(rep)
    for p in rep.players:
        assert [m for m, *_ in p.subs["vision"]] == ["vspm"]                 # 只剩分均视野
        assert [m for m, *_ in p.subs["kda"]] == ["kda", "kp", "dpm_death"]  # 没有事件 → 没有单杀
    best = max(rep.players, key=lambda q: q.vision)
    assert best.six["vision"] == 100                                       # 权重重新分配到剩下的一项


def test_no_vision_mode_uses_survival():
    rep = G.game(4, "ARAM")
    _rate(rep)
    assert [m for m, *_ in rep.players[0].subs["vision"]] == ["alive_pct", "life_avg", "life_max"]


def test_monotonic_in_damage():
    rep = G.game(9, "CLASSIC")
    _rate(rep)
    p = rep.players[3]
    before = p.six["dmg"]
    rep2 = copy.deepcopy(rep)
    rep2.players[3].damage *= 1.5
    _rate(rep2)
    assert rep2.players[3].six["dmg"] >= before


@pytest.mark.parametrize("mid,v,out", [("kp", 0.734, "73%"), ("cspm", 8.26, "8.3"), ("dmg_gold", 1.234, "1.23"),
                                       ("life_max", 754, "12:34"), ("dpm", 812.4, "812"), ("taken_pm", 12345, "12.3k")])
def test_fmt(mid, v, out):
    assert S.fmt(mid, v) == out
