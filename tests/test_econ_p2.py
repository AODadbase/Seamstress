"""E.6c（P2 部分）：coins.py 常量 == 定稿表 == tools/econ_sim.py 的 `final`；econ_sim selftest；final 冒烟。

`BOTH_CLAIM` 在 P3 的 test_econ_p3，`PRICE / DUEL_BASE / REMATCH_CAP / FAME_TOTAL 与目录一致` 在 P5 的 test_econ_p5。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import importlib.util
import time

import pytest

from seamstress import coins

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_PATH = os.path.join(ROOT, "tools", "econ_sim.py")


@pytest.fixture(scope="module")
def sim():
    spec = importlib.util.spec_from_file_location("econ_sim", SIM_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["econ_sim"] = mod                  # dataclass 需要在 sys.modules 里找到模块
    spec.loader.exec_module(mod)
    return mod


def test_constants_equal_e6c_final_table():
    # E.6c "定稿数值一览"逐项
    assert (coins.START, coins.LAUNCH, coins.TAROT) == (1200, 10, 5)
    assert (coins.MUSIC, coins.MUSIC_SEC, coins.MUSIC_CAP) == (2, 600, 10)
    assert (coins.PARTY_GAME, coins.PARTY_GAME_CAP) == (8, 40)
    assert coins.UNLOCK == {"personal": {"silver": 2, "gold": 6, "prism": 30}, "team": {"silver": 1, "gold": 4, "prism": 20},
                            "champion": {"silver": 0, "gold": 2, "prism": 12}, "hidden": {"silver": 5, "gold": 15, "prism": 60},
                            "friend": {"silver": 0, "gold": 0, "prism": 0}}
    assert coins.FLAGSHIP == 100
    assert (coins.MIN_STAKE, coins.MAX_STAKE) == (10, 300)
    assert (coins.BET_FEE, coins.BET_FEE_MIN) == (0.05, 1)
    assert not hasattr(coins, "BOTH_BONUS")
    assert coins.LOAN_BASE == 200 and coins.LOAN_PER_TITLE == (20, 60, 150) and coins.LOAN_PER_ACH == (0.2, 0.5, 2)
    assert (coins.LOAN_CAP, coins.LOAN_FEE, coins.LOAN_RATE, coins.LOAN_INTEREST_CAP) == (1500, 1, 0.10, 0.5)
    assert (coins.AUTO_REPAY, coins.ONE_LOAN) == (0.5, True)
    assert (coins.LEGACY_BASE, coins.LEGACY_CAP, coins.RESET_HOUR, coins.LOG_MAX) == (1200, 2000, 7, 200)
    assert coins.FAME_TOTAL == 105


def test_constants_equal_econ_sim_final(sim):
    p = sim.SETS["final"]
    assert p["start"] == coins.START and p["launch"] == coins.LAUNCH and p["tarot"] == coins.TAROT
    assert p["music_per10"] == coins.MUSIC and p["music_cap"] == coins.MUSIC_CAP
    assert p["party_game"] == coins.PARTY_GAME and p["party_cap"] == coins.PARTY_GAME_CAP
    for kind in ("personal", "team", "champion", "hidden"):
        assert tuple(p["unlock"][kind]) == tuple(coins.UNLOCK[kind][t] for t in coins.TIERS), kind
    assert p["min_stake"] == coins.MIN_STAKE and p["max_stake"] == coins.MAX_STAKE
    assert p["fee_rate"] == coins.BET_FEE and p["fee_min"] == coins.BET_FEE_MIN
    assert p["loan_base"] == coins.LOAN_BASE and tuple(p["loan_per_title"]) == coins.LOAN_PER_TITLE
    assert tuple(p["loan_per_ach"]) == coins.LOAN_PER_ACH and p["loan_cap"] == coins.LOAN_CAP
    assert p["interest"] == coins.LOAN_RATE and p["interest_cap"] == coins.LOAN_INTEREST_CAP
    assert p["interest_cap_on_orig"] is True                       # 封顶按原始本金（E.6b v4）
    assert p["interest_cap_total"] is True                         # 按累计已计利息封顶（Amendment 7 / gate P2）
    assert p["auto_repay"] == coins.AUTO_REPAY and p["fee"] == coins.LOAN_FEE and p["one_loan"] is coins.ONE_LOAN
    assert sim.TITLE_COUNT == (46, 36, 22)                         # final：E.10 三档时代的 104 个（对照组）
    assert sum(sim.SETS["hof4"]["title_count"]) == coins.FAME_TOTAL  # 名人堂分层：四档 105 个


def test_loan_rules_match_sim(sim):
    # 额度与计息：coins 的整数实现与模拟器同一口径
    pl = sim.Player(pid=1, gambler=False, games_mean=3, online_p=0.7, skill_dmg=0, skill_tank=0)
    pl.titles, pl.n_ach = [5, 2, 0], [300, 150, 30]
    assert pl.loan_limit(sim.SETS["final"]) == coins.loan_limit((5, 2, 0), (300, 150, 30))[0] == 615
    pl.debt_principal = pl.debt = pl.debt_orig = 33
    interest = 0
    for _ in range(12):
        sim.daily_interest(pl, sim.SETS["final"], {})
        interest += coins.interest_charge(33, interest, 33)
    assert pl.debt_interest == interest == 16                        # 4/天，封顶 floor(33 × 0.5)


def test_interest_cap_counts_charged_interest_like_sim(sim):
    # Amendment 7 / gate P2 条件 1：欠 100、每天还掉 4（先利息）——模拟器与 coins 都按"累计计过的利息"封顶
    p = sim.SETS["final"]
    pl = sim.Player(pid=1, gambler=False, games_mean=3, online_p=0.7, skill_dmg=0, skill_tank=0)
    pl.debt_principal = pl.debt = pl.debt_orig = 100
    principal, unpaid, total = 100, 0, 0
    for _ in range(30):
        sim.daily_interest(pl, p, {})
        add = coins.interest_charge(principal, total, 100)
        unpaid, total = unpaid + add, total + add
        pl._repay(min(4, pl.debt))
        r = min(4, unpaid + principal)
        ri = min(r, unpaid)
        unpaid, principal = unpaid - ri, principal - (r - ri)
        assert (pl.debt_interest_total, pl.debt_interest, pl.debt_principal) == (total, unpaid, principal)
    assert total == 50                                               # 不是旧口径的 166
    old = sim.SETS["final_v4_unpaid_cap"]                            # 旧口径留作对照
    q = sim.Player(pid=2, gambler=False, games_mean=3, online_p=0.7, skill_dmg=0, skill_tank=0)
    q.debt_principal = q.debt = q.debt_orig = 100
    for _ in range(30):
        sim.daily_interest(q, old, {})
        q._repay(min(4, q.debt))
    assert q.debt_interest_total > 50


def test_bet_fee_matches_sim_settlement(sim):
    d, fee, pairs = sim.settle_market({1: 50, 2: 30, 3: 100}, {1}, fee_rate=0.05, fee_min=1, with_pairs=True)
    gross = sum(a for f, t, a in pairs if t == 1)
    assert gross == 80 and fee[1] == coins.bet_fee(gross) == 4 and d[1] == 76


def test_econ_sim_selftest(sim, capsys):
    sim.selftest(n=600)
    assert "selftest ok" in capsys.readouterr().out


# 设计目录里 Amendment 7 之前（按未还利息封顶）那一版的 sha256。P3 按 gate P2 条件 1 先在仓库副本里改了口径；
# Planner 更新设计目录原稿之前，原稿仍是这一版，此时跳过逐字节比对（gates/P3.md 偏离 1）。
def test_tools_copy_is_verbatim():
    """仓库副本与设计目录原稿逐字节相同（gate P3 条件 2：只保留逐字节比对）。"""
    design = "/mnt/project-files/seamstress-design/v2-party/econ_sim.py"
    if not os.path.exists(design):
        pytest.skip("设计目录不在本机")
    with open(design, "rb") as a, open(SIM_PATH, "rb") as b:
        assert a.read() == b.read()


def test_final_smoke_20_groups_100_days(sim):
    t0 = time.time()
    sim.SRC.clear()
    players, snap, debt_snap, stats = sim.simulate(sim.SETS["final"], groups=20, days=100, seed=1)
    assert time.time() - t0 < 10
    n = len(players)
    assert n == 100
    assert 250 <= sim.pct(snap[100], 0.5) <= 1500
    assert sum(1 for x in debt_snap[100] if x > 0) / n < 0.10
    assert sum(pl.dry_days for pl in players) / (n * 100) < 0.02
    stake = [pl.stake_sum / pl.bets for pl in players if pl.bets]
    assert 50 <= sim.pct(stake, 0.5) <= 200
