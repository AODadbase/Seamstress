"""E.6b 贷款：额度、借差额、同局合并、in_debt / loan_limit、同局结算三规则、07:00 单利与封顶、离线补算、
自动 / 手动还款、欠款时不能买称号、余额永不为负、坏 JSON。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import glob
import json
import random

import pytest

from seamstress import coins
from coin_clock import Clock, at, balance_log_ok  # noqa: E402


def mk(tmp_path, t=None, bal=0, limit=None):
    clk = Clock(t if t is not None else at(2026, 12, 4, 12))
    src = (lambda: limit) if limit else None
    c = coins.Coins(str(tmp_path / "coins.json"), clock=clk, limit_source=src)
    if bal:
        c.data["balance"] = bal
    return c, clk


def err(fn, *a, **kw):
    with pytest.raises(coins.CoinError) as e:
        fn(*a, **kw)
    return e.value.code, e.value.extra


def make_debt(c, principal, rnd="r-debt"):
    """余额 0，借 principal 全押，输光 → 欠款 = principal。"""
    c.data["balance"] = 0
    c.take_stake(rnd, "dmg", principal, borrow=True)
    c.settle_round(rnd, {"dmg": -principal})
    assert c.debt() == principal


# ---------------------------------------------------------------- 额度

def test_limit_formula():
    assert coins.loan_limit() == (200, {"base": 200, "titles": 0, "achievements": 0})
    # 例：5 白银 + 2 黄金称号、300 白银 / 150 黄金 / 30 棱彩成就 → 200 + 100 + 120 + 60 + 75 + 60 = 615
    assert coins.loan_limit((5, 2, 0), (300, 150, 30)) == (615, {"base": 200, "titles": 220, "achievements": 195})
    assert coins.loan_limit((1, 1, 1), (1, 1, 0))[0] == 200 + 230 + 0          # floor(0.2 + 0.5) = 0
    assert coins.loan_limit((1, 1, 1), (3, 1, 0))[0] == 200 + 230 + 1          # floor(0.6 + 0.5) = 1（整数算，无浮点误差）
    assert coins.loan_limit((46, 36, 22), (5000, 3000, 800))[0] == 1500        # 封顶


def test_limit_source_and_loan_room(tmp_path):
    c, _ = mk(tmp_path, limit=((5, 2, 0), (300, 150, 30)))
    assert c.loan_view()["limit"] == 615 and c.loan_room("r1") == 615
    c.data["balance"] = 100
    c.take_stake("r1", "dmg", 300, borrow=True)
    assert c.loan_room("r1") == 415 and c.loan_view()["pending"] == {"round": "r1", "amount": 200}


# ---------------------------------------------------------------- 借款

def test_insufficient_without_borrow_carries_need_and_room(tmp_path):
    c, _ = mk(tmp_path, bal=20)
    assert err(c.take_stake, "r1", "dmg", 60) == ("insufficient", {"need": 40, "loan_room": 200})
    assert c.balance == 20 and c.data["loan"]["pending"] is None


def test_borrow_only_the_difference_and_merge_in_same_round(tmp_path):
    c, _ = mk(tmp_path, bal=20)
    out = c.take_stake("r1", "dmg", 60, borrow=True)
    assert out == {"balance": 0, "borrowed": 40, "loan": {"round": "r1", "amount": 40}}
    out = c.take_stake("r1", "tank", 30, borrow=True)            # 锁定前追加，再借合并成同一笔
    assert out["borrowed"] == 30 and out["loan"] == {"round": "r1", "amount": 70}
    assert c.data["loan"]["stats"]["loans"] == 1
    assert [e["kind"] for e in c.data["log"]] == ["loan_take", "bet", "loan_take", "bet"]
    assert c.debt() == 0                                         # 结算前不算欠款
    assert c.balance == 0 and balance_log_ok(c.data)


def test_loan_limit_and_max_hits(tmp_path):
    c, _ = mk(tmp_path, bal=0)
    assert err(c.take_stake, "r1", "dmg", 210, borrow=True) == ("loan_limit", {"need": 210, "loan_room": 200})
    c.take_stake("r1", "dmg", 150, borrow=True)
    assert err(c.take_stake, "r1", "tank", 60, borrow=True) == ("loan_limit", {"need": 60, "loan_room": 50})
    c.take_stake("r1", "tank", 50, borrow=True)
    assert c.data["loan"]["stats"]["max_hits"] == 1


def test_in_debt_cannot_borrow_but_can_bet_with_balance(tmp_path):
    c, _ = mk(tmp_path)
    make_debt(c, 40)
    c.data["balance"] = 30
    assert err(c.take_stake, "r2", "dmg", 50, borrow=True) == ("in_debt", {"need": 20, "loan_room": 0})
    assert err(c.take_stake, "r2", "dmg", 50) == ("insufficient", {"need": 20, "loan_room": 0})
    assert c.loan_room("r2") == 0
    c.take_stake("r2", "dmg", 30)                               # 照常用余额下注
    assert c.balance == 0


# ---------------------------------------------------------------- 同局结算三规则

def test_loan_settle_pure():
    assert coins.loan_settle(0, 100, 50) == {"kind": "", "repay": 0, "fee": 0, "debt": 0, "to_bal": 100}
    assert coins.loan_settle(40, 60, 0, void=True) == {"kind": "loan_void", "repay": 40, "fee": 0, "debt": 0, "to_bal": 20}
    assert coins.loan_settle(40, 136, 76) == {"kind": "loan_clean", "repay": 40, "fee": 1, "debt": 0, "to_bal": 95}
    assert coins.loan_settle(40, 10, -50) == {"kind": "loan_debt", "repay": 10, "fee": 0, "debt": 30, "to_bal": 0}
    assert coins.loan_settle(40, 60, 0) == {"kind": "loan_repay", "repay": 40, "fee": 0, "debt": 0, "to_bal": 20}


def test_same_round_win_back_pays_principal_plus_1(tmp_path):
    c, _ = mk(tmp_path, bal=20)
    c.take_stake("r1", "dmg", 60, borrow=True)
    out = c.settle_round("r1", {"dmg": 76}, {"dmg": 4})
    assert out["loan"]["kind"] == "loan_clean" and out["loan"]["fee"] == 1
    assert c.balance == 20 + 76 - 1 and c.debt() == 0
    assert c.data["loan"]["pending"] is None and c.data["loan"]["stats"]["clean"] == 1
    e = c.data["log"][-1]
    assert e["kind"] == "loan_clean" and e["amount"] == -41 and "40" in e["zh"] and "1" in e["en"]
    assert balance_log_ok(c.data)


def test_win_back_judged_after_fee(tmp_path):
    # 只赢回 1 枚、又被收 1 枚手续费 → net = 0 → 规则 3：还本金，不收贷款手续费，不成欠款
    c, _ = mk(tmp_path, bal=0)
    c.take_stake("r1", "dmg", 20, borrow=True)
    out = c.settle_round("r1", {"dmg": 0}, {"dmg": 1})
    assert out["net"] == 0 and out["loan"]["kind"] == "loan_repay" and out["loan"]["fee"] == 0
    assert c.balance == 0 and c.debt() == 0 and c.data["loan"]["stats"]["clean"] == 0


def test_refund_or_void_cancels_loan_with_no_fee(tmp_path):
    c, _ = mk(tmp_path, bal=20)
    c.take_stake("r1", "dmg", 60, borrow=True)
    out = c.settle_round("r1", {"dmg": 0})                       # 无人押中 / 重开：退还
    assert out["loan"]["kind"] == "loan_void" and out["loan"]["fee"] == 0
    assert c.balance == 20 and c.debt() == 0
    c.take_stake("r2", "dmg", 60, borrow=True)
    c.settle_round("r2", {"dmg": 50}, {"dmg": 2}, void=True)     # 作废：忽略 delta
    assert c.balance == 20 and c.debt() == 0 and c.data["log"][-1]["kind"] == "loan_void"


def test_loss_repays_what_it_can_and_rest_becomes_debt(tmp_path):
    c, clk = mk(tmp_path, bal=20)
    c.take_stake("r1", "dmg", 60, borrow=True)
    out = c.settle_round("r1", {"dmg": -50})
    assert out["loan"] == {"kind": "loan_debt", "repay": 10, "fee": 0, "debt": 30, "to_bal": 0}
    ln = c.data["loan"]
    assert (ln["principal"], ln["interest"], ln["orig"], ln["since"]) == (30, 0, 30, int(clk()))
    assert c.balance == 0 and c.debt() == 30
    assert c.data["log"][-1]["kind"] == "loan_debt" and c.data["log"][-1]["bal"] == 0
    v = c.loan_view()
    assert v["debt"] == 30 and v["interest_cap"] == 15 and v["next_charge_t"] == at(2026, 12, 5, 7)
    assert balance_log_ok(c.data)


# ---------------------------------------------------------------- 利息

def test_simple_interest_10pct_ceil_no_compound(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 100)
    for day in range(5, 8):                                      # 12-05 / 06 / 07 的 07:00
        clk.set(at(2026, 12, day, 7, 0, 1))
        c.balance
    assert c.data["loan"]["interest"] == 30                      # 10 × 3，不复利（不是 10 + 11 + 12）
    (tmp_path / "x").mkdir()
    c2, clk2 = mk(tmp_path / "x")
    make_debt(c2, 33)
    clk2.set(at(2026, 12, 5, 8))
    assert c2.data["loan"]["interest"] == 0 and c2.debt() == 33 + 4   # 3.3 → 向上取整 4


def test_under_one_hour_boundary_not_charged(tmp_path):
    c, clk = mk(tmp_path, t=at(2026, 12, 5, 6, 30))
    make_debt(c, 100)
    clk.set(at(2026, 12, 5, 7, 5))
    assert c.debt() == 100                                       # 06:30 借、07:00 换日：不足 1 小时不计
    clk.set(at(2026, 12, 6, 7, 5))
    assert c.debt() == 110                                       # 下一次照常
    (tmp_path / "b").mkdir()
    c2, clk2 = mk(tmp_path / "b", t=at(2026, 12, 5, 5, 59))
    make_debt(c2, 100)
    clk2.set(at(2026, 12, 5, 7, 1))
    assert c2.debt() == 110                                      # 正好 61 分钟：计


def test_interest_cap_50pct_of_original_principal(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 100)
    clk.set(at(2026, 12, 5, 8))
    assert c.debt() == 110 and c.data["loan"]["interest"] == 10
    c.data["balance"] = 60
    c.repay(60)                                                  # 先利息 10，后本金 50
    ln = c.data["loan"]
    assert (ln["principal"], ln["interest"], ln["orig"]) == (50, 0, 100)
    assert c.loan_view()["interest_cap"] == 50                   # 封顶按原始本金，还款后不变
    for day in range(6, 30):
        clk.set(at(2026, 12, day, 8))
        c.balance
    # 累计计过的利息 10 + 5 × 8 = 50 到顶后不再涨（封顶按原始本金，不是 25）；还掉的 10 不让封顶"回血"
    assert ln["interest_total"] == 50 and ln["interest"] == 40 and ln["principal"] == 50
    assert ln["stats"]["capped"] == 1
    assert [e["kind"] for e in c.data["log"]].count("loan_capped") == 1


def test_offline_catch_up_three_days_one_merged_line(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 100)
    n0 = len(c.data["log"])
    clk.set(at(2026, 12, 7, 9))                                  # 关机 3 天后启动：错过 12-05 / 06 / 07 三个 07:00
    c2 = coins.Coins(c.path, clock=clk)
    assert c2.data["loan"]["interest"] == 30
    new = c2.data["log"][n0:]
    assert [e["kind"] for e in new] == ["loan_interest"]
    assert new[0]["amount"] == 30 and "3 天" in new[0]["zh"] and "+30" in new[0]["zh"]
    on_disk = json.loads((tmp_path / "coins.json").read_text(encoding="utf-8"))
    assert on_disk["loan"]["interest"] == 30                     # 启动时补算后立即落盘
    clk.set(at(2026, 12, 7, 20))
    assert coins.Coins(c.path, clock=clk).data["loan"]["interest"] == 30     # 同一天再启动不重复计


def test_offline_catch_up_respects_cap(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 20)                                             # 每天 2，封顶 10
    clk.set(at(2026, 12, 20, 9))
    c2 = coins.Coins(c.path, clock=clk)
    assert c2.data["loan"]["interest"] == 10 and c2.debt() == 30
    assert c2.data["loan"]["stats"]["capped"] == 1


# ---------------------------------------------------------------- 还款

def test_auto_repay_half_of_positive_income_interest_first(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 30)
    clk.set(at(2026, 12, 5, 8))
    assert c.debt() == 33                                        # 本金 30 + 利息 3
    assert c.launch() == 10
    assert c.balance == 5 and c.debt() == 28                     # 10 的一半 = 5：先还利息 3，再还本金 2
    assert (c.data["loan"]["interest"], c.data["loan"]["principal"]) == (0, 28)
    c.tarot()                                                    # 5 → ceil(2.5) = 3
    assert c.balance == 7 and c.debt() == 25
    assert [e["kind"] for e in c.data["log"][-4:]] == ["launch", "loan_repay", "tarot", "loan_repay"]
    assert balance_log_ok(c.data)


def test_auto_repay_from_bet_net_win(tmp_path):
    c, _ = mk(tmp_path)
    make_debt(c, 100)
    c.data["balance"] = 50
    c.take_stake("r9", "dmg", 50)
    c.settle_round("r9", {"dmg": 38}, {"dmg": 2})
    assert c.debt() == 100 - 19 and c.balance == 50 + 38 - 19


def test_auto_repay_clears_debt_and_resets(tmp_path):
    c, _ = mk(tmp_path)
    make_debt(c, 10)
    c.unlocks([{"kind": "personal", "rarity": "prism"}])        # +30 → 自动还 min(10, 15)
    assert c.debt() == 0 and c.balance == 20
    ln = c.data["loan"]
    assert (ln["orig"], ln["since"], ln["last_charge_day"]) == (0, 0, "")
    assert c.loan_view()["interest_cap"] == 0 and c.loan_view()["next_charge_t"] == 0


def test_manual_repay_partial_full_and_errors(tmp_path):
    c, _ = mk(tmp_path)
    assert err(c.repay) == ("nothing_owed", {})
    make_debt(c, 120)
    c.data["balance"] = 100
    assert err(c.repay, 0)[0] == "bad_amount"
    assert err(c.repay, -5)[0] == "bad_amount"
    assert err(c.repay, "10")[0] == "bad_amount"
    out = c.repay(50)
    assert out["balance"] == 50 and out["loan"]["debt"] == 70 and set(out) == {"balance", "loan"}
    assert err(c.repay) == ("insufficient", {"need": 20})        # 全部 = 70，余额 50
    c.data["balance"] = 100
    out = c.repay()
    assert out["balance"] == 30 and out["loan"]["debt"] == 0
    assert err(c.repay) == ("nothing_owed", {})
    c.data["balance"] = 500
    make_debt(c, 10, rnd="r-x")
    c.data["balance"] = 500
    assert c.repay(999)["loan"]["debt"] == 0                     # 多给按欠款数收


def test_fame_buy_in_debt(tmp_path):
    c, _ = mk(tmp_path)
    make_debt(c, 40)
    c.data["balance"] = 5000
    assert err(c.buy_title, "hf_pin", 300) == ("in_debt", {})
    assert c.balance == 5000 and c.data["fame"]["owned"] == []


# ---------------------------------------------------------------- 余额永不为负 / 坏 JSON

def test_balance_never_negative_random_walk(tmp_path):
    rng = random.Random(7)
    c, clk = mk(tmp_path, bal=300)
    for i in range(1500):
        clk.add(rng.choice([60, 3600, 6 * 3600, 86400]))
        op = rng.random()
        try:
            if op < 0.35:
                rnd = f"r{i // 3}"
                c.take_stake(rnd, rng.choice(coins.MARKETS), rng.choice([10, 20, 50, 100, 150, 300]),
                             borrow=rng.random() < 0.7)
            elif op < 0.6:
                esc = c.data["escrow"]
                if esc["round"]:
                    ds = {m: rng.randint(-esc[m], 2 * esc[m]) for m in coins.MARKETS if esc[m]}
                    fs = {m: coins.bet_fee(v) for m, v in ds.items()}
                    c.settle_round(esc["round"], {m: v - fs[m] for m, v in ds.items()}, fs, void=rng.random() < 0.05)
            elif op < 0.75:
                c.repay(rng.choice([None, 1, 10, 50]))
            elif op < 0.85:
                c.buy_title(f"hf_{i}", rng.choice([300, 800]))
            else:
                rng.choice([c.launch, c.tarot, lambda: c.party_game(3), lambda: c.music_tick(900)])()
        except coins.CoinError:
            pass
        d = c.data
        assert d["balance"] >= 0 and d["loan"]["principal"] >= 0 and d["loan"]["interest"] >= 0
        assert d["loan"]["interest"] <= int(d["loan"]["orig"] * coins.LOAN_INTEREST_CAP) or d["loan"]["principal"] == 0
    assert balance_log_ok(c.data)


def test_bad_json_backup_keeps_loan_file_recoverable(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 40)
    (tmp_path / "coins.json").write_text('{"v":1,"balance":', encoding="utf-8")
    c2 = coins.Coins(c.path, clock=clk)
    assert c2.debt() == 0 and c2.balance == 0
    bad = glob.glob(str(tmp_path / "coins.json.bad-*"))
    assert len(bad) == 1 and open(bad[0], encoding="utf-8").read() == '{"v":1,"balance":'
