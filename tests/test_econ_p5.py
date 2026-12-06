"""E.6c（P5 部分）：`PRICE / DUEL_BASE / REMATCH_CAP` == 定稿 == econ_sim `final`；名人堂目录各档数量与 econ_sim
的可购买上限（46 / 36 / 22）一致；`fame_catalog` 数量 == `coins.FAME_TOTAL`（v6 一致性测试）；单挑的钱
（输家付 min(s_l, s_w)、赢家 5% 手续费最少 1）与 econ_sim.run_duels 同一算法；重赛费与模拟同口径。"""
import os
import random
import sys
import importlib.util
from collections import Counter

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import coins, fame  # noqa: E402
from seamstress import fame_catalog as FC  # noqa: E402
from seamstress.postgame import PlayerLine, Report  # noqa: E402

SIM_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "econ_sim.py")


@pytest.fixture(scope="module")
def sim():
    spec = importlib.util.spec_from_file_location("econ_sim", SIM_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["econ_sim"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_fame_catalog_count_equals_fame_total():
    assert len(FC.TITLES) == len(FC.BY_ID) == coins.FAME_TOTAL == 104


def test_constants_match_final(sim):
    p = sim.SETS["final"]
    assert tuple(FC.PRICE[t] for t in FC.TIERS) == tuple(p["price"]) == (300, 800, 2400)
    assert tuple(FC.DUEL_BASE[t] for t in FC.TIERS) == tuple(p["duel_base"]) == (30, 80, 150)
    assert FC.REMATCH_CAP == p["rematch_cap"] == coins.MAX_STAKE == 300
    assert fame.PRICE is FC.PRICE and fame.DUEL_BASE is FC.DUEL_BASE and fame.REMATCH_CAP == FC.REMATCH_CAP
    assert (coins.BET_FEE, coins.BET_FEE_MIN) == (p["fee_rate"], p["fee_min"]) == (0.05, 1)
    assert p["duels"] is True


def test_tier_counts_match_sim_shop(sim):
    c = Counter(FC.rarity(t) for t in FC.IDS)
    big = sim.Player.__new__(sim.Player)
    big.ach_total = lambda: 10 ** 6
    assert sim.eligible(big) == (c["silver"], c["gold"], c["prism"]) == (46, 36, 22)


def _pl(pid, ranks, me=False):
    p = PlayerLine(key=pid, name=pid, champion="", champion_id=0, team=100, mine=True, me=me, win=True, damage=1000.0)
    p.ranks = {"kda": ranks}
    return p


def test_duel_money_matches_sim_rules(sim):
    """同一组注码与同一个赢家：fame.duel_settle 的每人净额 == econ_sim.run_duels 的余额变化（含手续费）。"""
    p = sim.SETS["final"]
    rng = random.Random(3)
    for _ in range(500):
        n = rng.randint(2, 5)
        stakes = {f"p{i}": rng.choice([0, 10, 30, 80, 150, 240, 300]) for i in range(n)}
        ranks = {q: i + 1 for i, q in enumerate(rng.sample(sorted(stakes), n))}
        res = fame.duel_settle({"title": "hf_pin", "round": "1", "stakes": stakes},
                               Report(game_id=1, mode="CLASSIC", length=1800, win=True,
                                      players=[_pl(q, ranks[q], me=(q == "p0")) for q in stakes]), lambda x: x.key)
        win = min(stakes, key=lambda q: ranks[q])
        assert res["winner"] == win
        # econ_sim.run_duels 的结算段（同一公式逐行重写）
        sw, gross, want = stakes[win], 0, {}
        for q in stakes:
            if q != win:
                pay = min(stakes[q], sw)
                want[q] = -pay
                gross += pay
        fee = min(gross, max(p["fee_min"], int(gross * p["fee_rate"]))) if gross > 0 else 0
        want[win] = gross - fee
        assert {ln["pid"]: ln["delta"] for ln in res["lines"]} == want


def test_rematch_cost_matches_sim(sim):
    p = sim.SETS["final"]
    for last in (0, 10, 30, 80, 150, 151, 300):
        assert fame.rematch_cost("hf_pin", {"stake": last}) == min(2 * last, p["rematch_cap"])
