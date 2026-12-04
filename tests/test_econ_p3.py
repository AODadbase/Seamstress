"""E.6c（P3 部分）：`BOTH_CLAIM` == 定稿 == econ_sim `final`；`econ_sim.settle_market` 与 `bets.settle_market`
对 500 组随机注码结果一致（模拟用的就是正式算法，含手续费与 pairs）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import importlib.util
import random

import pytest

from seamstress import bets, coins

SIM_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "econ_sim.py")


@pytest.fixture(scope="module")
def sim():
    spec = importlib.util.spec_from_file_location("econ_sim", SIM_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["econ_sim"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_both_claim_constant(sim):
    assert bets.BOTH_CLAIM == 2 == sim.SETS["final"]["both_claim"]
    assert sim.SETS["final"]["both_bonus"] == 0.0 and sim.SETS["final"]["lr_round"] is True
    assert bets.CLAIM == {"dmg": 1, "tank": 1, "both": bets.BOTH_CLAIM}


def test_settle_market_matches_sim_500_random(sim):
    rng = random.Random(5)
    p = sim.SETS["final"]
    for _ in range(500):
        k = rng.randint(1, 6)
        st = {q: rng.choice([10, 20, 30, 50, 70, 100, 150, 220, 300]) for q in rng.sample(range(100), k)}
        win = {q for q in st if rng.random() < 0.4}
        for m in coins.MARKETS:
            mult = p["both_claim"] if m == "both" else 1
            d, fee, pairs = sim.settle_market(st, win, claim_mult=mult, fee_rate=p["fee_rate"], fee_min=p["fee_min"],
                                              with_pairs=True, lr_round=p["lr_round"])
            key = lambda q: f"{q:03d}"                         # 零填充：字符串序 == 整数序（余数平局按 pid）
            d2, fee2, pairs2 = bets.settle_market({key(q): s for q, s in st.items()}, {key(q) for q in win}, bets.CLAIM[m])
            assert d2 == {key(q): v for q, v in d.items()}
            assert fee2 == {key(q): v for q, v in fee.items()}
            assert pairs2 == sorted((key(a), key(b), x) for a, b, x in pairs)
