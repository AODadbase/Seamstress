"""gate P2 的 5 个条件（P3 关闭）：利息封顶按累计已计利息、显示行、next_charge_t、听歌计时落盘、墙钟换日。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
import time

import pytest

from seamstress import coins, friends
from coin_clock import Clock, at, balance_log_ok  # noqa: E402


def mk(tmp_path, t=None, bal=0):
    clk = Clock(t if t is not None else at(2026, 12, 4, 12))
    c = coins.Coins(str(tmp_path / "coins.json"), clock=clk)
    if bal:
        c.data["balance"] = bal
    return c, clk


def make_debt(c, principal, rnd="r-debt"):
    c.data["balance"] = 0
    c.take_stake(rnd, "dmg", principal, borrow=True)
    c.settle_round(rnd, {"dmg": -principal})
    assert c.debt() == principal


def disk(c):
    with open(c.path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 条件 1：利息封顶按"这笔欠款累计计过的利息"

def test_cap_counts_charged_interest_even_when_auto_repaid(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 100)
    for day in range(5, 35):                                     # 30 天，每天只有开黑 8 币收入（自动还 4）
        clk.set(at(2026, 12, day, 8) if day <= 31 else at(2027, 1, day - 31, 8))
        c.party_game(2)
    ln = c.data["loan"]
    assert ln["interest_total"] == 50                            # 累计利息 == floor(100 × 50%)，不是 166
    assert ln["stats"]["capped"] == 1
    assert [e["kind"] for e in c.data["log"]].count("loan_capped") == 1
    assert c.loan_view()["interest_total"] == 50 and c.loan_view()["interest_cap"] == 50
    assert balance_log_ok(c.data)


def test_interest_total_resets_when_debt_is_cleared_and_new_debt_starts_fresh(tmp_path):
    c, clk = mk(tmp_path)
    make_debt(c, 20)
    clk.set(at(2026, 12, 20, 8))
    c.balance
    assert c.data["loan"]["interest_total"] == 10 and c.data["loan"]["stats"]["capped"] == 1
    c.data["balance"] = 100
    c.repay()
    assert c.data["loan"]["interest_total"] == 0 and c.debt() == 0
    make_debt(c, 40, rnd="r2")
    clk.set(at(2026, 12, 21, 8))
    assert c.data["loan"]["interest"] == 0 and c.debt() == 44   # 新欠款从 0 起计
    clk.set(at(2026, 12, 31, 8))
    c.balance
    assert c.data["loan"]["interest_total"] == 20 and c.data["loan"]["stats"]["capped"] == 2   # 每笔欠款各一次


def test_interest_charge_pure_uses_total():
    assert coins.interest_charge(100, 0, 100) == 10
    assert coins.interest_charge(100, 45, 100) == 5
    assert coins.interest_charge(100, 50, 100) == 0
    assert coins.interest_charge(33, 0, 33) == 4 and coins.interest_cap(33) == 16


# ---------------------------------------------------------------- 条件 2：显示行与事件

def _rows(c):
    return c.view()["log"][::-1]                                 # 旧 → 新


def test_display_win_one_row_plus80_fee4_and_one_event(tmp_path):
    c, _ = mk(tmp_path, bal=1200)
    seq = c.state_view()["coin_seq"]
    c.take_stake("r1", "dmg", 50)
    c.settle_round("r1", {"dmg": 76}, {"dmg": 4})
    rows = _rows(c)
    assert [r["kind"] for r in rows] == ["bet_settle"]
    r = rows[0]
    assert (r["amount"], r["fee"], r["round"], r["bal"]) == (80, 4, "r1", 1276)
    assert "bet_fee" not in [r["kind"] for r in rows]
    ev = c.state_view(cseq=seq)["coin_events"]
    assert [(e["kind"], e["amount"]) for e in ev] == [("bet", -50), ("bet_settle", 80)] and ev[1]["fee"] == 4
    log = c.data["log"]                                          # 内部流水不变式仍成立，条目带 round
    assert [(e["kind"], e["amount"]) for e in log] == [("bet", -50), ("bet_settle", 130), ("bet_fee", -4)]
    assert all(e["round"] == "r1" for e in log) and balance_log_ok(c.data)


def test_display_all_lost_and_mixed(tmp_path):
    c, _ = mk(tmp_path, bal=1200)
    c.take_stake("r1", "dmg", 50)
    c.settle_round("r1", {"dmg": -50})
    assert [(r["kind"], r["amount"], r["fee"]) for r in _rows(c)] == [("bet_settle", -50, 0)]
    c.take_stake("r2", "dmg", 50)
    c.take_stake("r2", "tank", 30)
    c.settle_round("r2", {"dmg": 76, "tank": -30}, {"dmg": 4})   # 一盘毛赢 80、一盘输 30 → +50
    assert [(r["amount"], r["fee"]) for r in _rows(c)][-1] == (50, 4)
    assert balance_log_ok(c.data)


def test_display_refund_is_one_zero_row(tmp_path):
    c, _ = mk(tmp_path, bal=1200)
    seq = c.state_view()["coin_seq"]
    c.take_stake("r1", "dmg", 50)
    c.settle_round("r1", None)
    rows = _rows(c)
    assert [(r["kind"], r["amount"]) for r in rows] == [("bet_refund", 0)]
    assert "50" in rows[0]["zh"] and "50" in rows[0]["en"] and rows[0]["bal"] == 1200
    ev = c.state_view(cseq=seq)["coin_events"]
    assert [(e["kind"], e["amount"]) for e in ev] == [("bet", -50), ("bet_refund", 0)]


def test_display_pending_bet_row(tmp_path):
    c, _ = mk(tmp_path, bal=1200)
    c.take_stake("r1", "dmg", 50)
    rows = _rows(c)
    assert [(r["kind"], r["amount"], r.get("pending")) for r in rows] == [("bet", -50, True)]


def test_display_loan_won_back(tmp_path):
    c, _ = mk(tmp_path, bal=10)
    seq = c.state_view()["coin_seq"]
    c.take_stake("r1", "dmg", 50, borrow=True)                    # 借 40
    assert [r["kind"] for r in _rows(c)] == ["bet"]               # loan_take 不显示
    c.settle_round("r1", {"dmg": 76}, {"dmg": 4})
    rows = _rows(c)
    assert [(r["kind"], r["amount"]) for r in rows] == [("bet_settle", 80), ("loan_clean", -1)]
    assert "40" in rows[1]["zh"] and c.balance == 10 + 76 - 1
    ev = c.state_view(cseq=seq)["coin_events"]
    assert "loan_take" not in [e["kind"] for e in ev]             # 借款不播"赚币"
    assert [(e["kind"], e["amount"]) for e in ev] == [("bet", -50), ("bet_settle", 80), ("loan_clean", -1)]
    assert balance_log_ok(c.data)


def test_display_loan_lost(tmp_path):
    c, _ = mk(tmp_path, bal=10)
    seq = c.state_view()["coin_seq"]
    c.take_stake("r1", "dmg", 50, borrow=True)
    c.settle_round("r1", {"dmg": -50})
    rows = _rows(c)
    assert [(r["kind"], r["amount"]) for r in rows] == [("bet_settle", -50), ("loan_debt", 40)]
    assert rows[1]["bal"] == 0 and c.debt() == 40
    ev = c.state_view(cseq=seq)["coin_events"]
    assert [(e["kind"], e["amount"]) for e in ev] == [("bet", -50), ("bet_settle", -50)]
    assert balance_log_ok(c.data)


def test_display_loan_void(tmp_path):
    c, _ = mk(tmp_path, bal=10)
    c.take_stake("r1", "dmg", 50, borrow=True)
    c.settle_round("r1", {"dmg": 0})                             # 无人押中 → 作废
    assert [(r["kind"], r["amount"]) for r in _rows(c)] == [("bet_refund", 0)]
    assert c.balance == 10 and c.debt() == 0
    assert [e["kind"] for e in c.data["log"]] == ["loan_take", "bet", "bet_refund", "loan_void"]


def test_display_rows_keep_other_lines_and_order(tmp_path):
    c, _ = mk(tmp_path)
    c.welcome()
    c.take_stake("r1", "dmg", 50)
    c.launch()
    c.settle_round("r1", {"dmg": 30}, {"dmg": 1})
    rows = c.view()["log"]                                       # 新的在前
    assert [r["kind"] for r in rows] == ["bet_settle", "launch", "start"]
    assert set(rows[1]) == {"t", "kind", "amount", "bal", "zh", "en"}


# ---------------------------------------------------------------- 条件 3：next_charge_t

def test_next_charge_t_skips_grace_boundary(tmp_path):
    c, clk = mk(tmp_path, t=at(2026, 12, 5, 6, 30))
    make_debt(c, 100)
    assert c.loan_view()["next_charge_t"] == at(2026, 12, 6, 7)   # 12-05 07:00 在 1 小时宽限内，不计
    clk.set(at(2026, 12, 6, 7, 30))
    assert c.loan_view()["next_charge_t"] == at(2026, 12, 7, 7)
    (tmp_path / "b").mkdir()
    c2, _ = mk(tmp_path / "b", t=at(2026, 12, 5, 5, 59))
    make_debt(c2, 100)
    assert c2.loan_view()["next_charge_t"] == at(2026, 12, 5, 7)  # 61 分钟：照常计


def test_next_charge_t_zero_when_capped_or_no_debt(tmp_path):
    c, clk = mk(tmp_path)
    assert c.loan_view()["next_charge_t"] == 0
    make_debt(c, 20)
    clk.set(at(2026, 12, 20, 8))
    assert c.debt() == 30 and c.data["loan"]["interest_total"] == 10
    assert c.loan_view()["debt"] == 30 and c.loan_view()["next_charge_t"] == 0


# ---------------------------------------------------------------- 条件 4：听歌计时只改内存

def test_music_tick_writes_disk_only_every_60s_and_on_flush(tmp_path, monkeypatch):
    c, clk = mk(tmp_path)
    c.launch()
    saves = []
    real = c._save
    monkeypatch.setattr(c, "_save", lambda: (saves.append(1), real()))
    for _ in range(59):
        c.music_tick(1)
    assert saves == [] and disk(c)["today"]["music_sec"] == 0
    c.flush()
    assert saves == [1] and disk(c)["today"]["music_sec"] == 59
    c.flush()
    assert saves == [1]                                          # 没有新改动不再写
    for _ in range(60):
        c.music_tick(1)
    assert len(saves) == 2 and disk(c)["today"]["music_sec"] == 119   # 满 60 秒落盘一次


def test_music_tick_saves_on_coin_and_after_60s_wall_time(tmp_path):
    c, clk = mk(tmp_path)
    c.music_tick(30)
    assert not os.path.exists(c.path)                            # 30 秒：还没落过盘
    clk.add(61)
    c.music_tick(1)                                              # 距上次落盘满 60 秒
    assert disk(c)["today"]["music_sec"] == 31
    c.music_tick(569)                                            # 满 600 秒发币 → 立即落盘
    assert disk(c)["today"]["music"] == 2 and disk(c)["balance"] == 2


def test_music_seconds_survive_day_roll(tmp_path):
    c, clk = mk(tmp_path)
    c.music_tick(20)
    clk.set(at(2026, 12, 5, 7, 1))
    c.music_tick(1)                                              # 换日：先落盘（旧日计数已清零，总时长保留）
    d = disk(c)
    assert d["day"] == "2026-12-05" and d["music_total_sec"] >= 20


# ---------------------------------------------------------------- 条件 5：墙钟换日（夏令时）

@pytest.fixture
def new_york(monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("no tzset")
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_day_key_wall_clock_on_dst_days(new_york):
    # 2026-03-08 美东 02:00 → 03:00（春令时）；2026-11-01 02:00 → 01:00
    assert coins.day_key(at(2026, 3, 8, 6, 59)) == "2026-03-07"
    assert coins.day_key(at(2026, 3, 8, 7, 0)) == "2026-03-08"      # 旧实现（t − 7 真实小时）要到 08:00 才换
    assert coins.day_key(at(2026, 11, 1, 6, 59)) == "2026-10-31"
    assert coins.day_key(at(2026, 11, 1, 7, 0)) == "2026-11-01"     # 旧实现 06:00 就换了
    assert coins.boundary_t("2026-03-08") == at(2026, 3, 8, 7)
    assert coins.next_boundary_t(at(2026, 3, 8, 6)) == at(2026, 3, 8, 7)
    assert friends.day_key(at(2026, 3, 8, 7, 0)) == coins.day_key(at(2026, 3, 8, 7, 0))
