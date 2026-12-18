"""E.6 SS币：07:00 换日、每日规则与上限、开张礼 / legacy、解锁奖励、流水、原子写、today_net、meta_view。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import glob
import json

import pytest

from seamstress import coins
from coin_clock import Clock, at, balance_log_ok  # noqa: E402

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ui")


def mk(tmp_path, t=None, **kw):
    clk = Clock(t if t is not None else at(2026, 12, 4, 12))
    c = coins.Coins(str(tmp_path / "coins.json"), clock=clk, **kw)
    return c, clk


def fixture(name):
    with open(os.path.join(UI, name + ".json"), encoding="utf-8") as f:
        return json.load(f)["data"]


# ---------------------------------------------------------------- 07:00 换日

def test_day_key_0700_boundary():
    assert coins.day_key(at(2026, 12, 4, 6, 59, 59)) == "2026-12-03"
    assert coins.day_key(at(2026, 12, 4, 7, 0, 0)) == "2026-12-04"
    assert coins.day_key(at(2026, 12, 5, 0, 30)) == "2026-12-04"          # 过了午夜仍是同一"天"
    assert coins.boundary_t("2026-12-04") == at(2026, 12, 4, 7)
    assert coins.next_boundary_t(at(2026, 12, 4, 6, 59)) == at(2026, 12, 4, 7)
    assert coins.next_boundary_t(at(2026, 12, 4, 7)) == at(2026, 12, 5, 7)


def test_launch_0659_then_0700_running_and_restart(tmp_path):
    c, clk = mk(tmp_path, at(2026, 12, 4, 6, 59))
    assert c.launch() == 10 and c.data["day"] == "2026-12-03"
    assert c.launch() == 0                                     # 同一天再启动不发
    clk.set(at(2026, 12, 4, 7, 0))                             # 运行中跨过 07:00
    assert c.balance == 20 and c.data["day"] == "2026-12-04"
    assert c.data["today"]["launch"] == 10
    assert c.launch() == 0                                     # 当天已经补发过
    clk.set(at(2026, 12, 5, 6, 0))                             # 跨午夜但没到 07:00：同一天
    assert c.balance == 20
    # 重新启动（新进程）：第二天 07:00 之后第一次启动发一次
    clk.set(at(2026, 12, 5, 8, 0))
    c2 = coins.Coins(c.path, clock=clk)
    assert c2.balance == 20 and c2.data["today"]["launch"] == 0
    assert c2.launch() == 10 and c2.balance == 30


def test_day_roll_resets_today_counters_and_today_net(tmp_path):
    c, clk = mk(tmp_path)
    c.tarot(); c.party_game(3); c.music_tick(1200)
    c.data["today_net"]["bets"] = -50
    assert c.data["today"]["tarot"] == 5 and c.today_net()["bets"] == -50
    clk.set(at(2026, 12, 5, 7, 0, 1))
    assert c.view()["rules"][1]["earned"] == 0
    assert c.data["today"] == {"launch": 0, "tarot": 0, "music_sec": 0, "music": 0, "party_game": 0, "unlock": 0}
    assert c.today_net() == {"day": "2026-12-05", "bets": 0, "duels": 0}


# ---------------------------------------------------------------- 每条规则的上限

def test_daily_caps(tmp_path):
    c, _ = mk(tmp_path)
    assert [c.launch() for _ in range(3)] == [10, 0, 0]
    assert [c.tarot() for _ in range(3)] == [5, 0, 0]
    assert [c.party_game(2) for _ in range(6)] == [8, 8, 8, 8, 8, 0]
    assert c.data["today"]["party_game"] == 40
    assert c.balance == 10 + 5 + 40


def test_party_game_needs_party_and_not_early_surrender(tmp_path):
    c, _ = mk(tmp_path)
    assert c.party_game(1) == 0
    assert c.party_game(5, early_surrender=True) == 0
    assert c.party_game(2) == 8


def test_music_per_full_10_minutes_cap_10_by_seconds(tmp_path):
    c, _ = mk(tmp_path)
    got = [c.music_tick(1) for _ in range(599)]
    assert sum(got) == 0                                       # 9 分 59 秒：不发
    assert c.music_tick(1) == 2                                # 满 10 分钟
    assert sum(c.music_tick(1) for _ in range(599)) == 0       # 不重复发
    assert c.music_tick(1) == 2
    assert c.music_tick(3 * 3600) == 6                         # 封顶 10
    assert c.music_tick(3600) == 0
    assert c.data["today"]["music"] == 10 and c.balance == 10
    assert c.data["music_total_sec"] == 1200 + 4 * 3600
    assert c.music_tick(0) == 0                                # 暂停不累加


# ---------------------------------------------------------------- 开张礼 / legacy

def test_start_gift_once_and_exclusive_with_legacy(tmp_path):
    c, _ = mk(tmp_path)
    assert c.fresh
    assert c.welcome() == 1200 and c.balance == 1200
    assert c.welcome() == 0
    assert c.welcome(legacy_backfill=[{"kind": "personal", "rarity": "prism"}]) == 0     # 互斥
    assert [e["kind"] for e in c.data["log"]] == ["start"]
    c2 = coins.Coins(c.path, clock=c.clock)                    # 重启后也不再发
    assert not c2.fresh and c2.welcome() == 0 and c2.balance == 1200


def test_legacy_half_of_backfill_capped_and_no_per_unlock_coins(tmp_path):
    c, _ = mk(tmp_path)
    back = [{"id": "kills_100", "kind": "personal", "rarity": "silver"}] * 10 \
        + [{"id": "x", "kind": "team", "rarity": "gold"}] * 5 + [{"id": "games_2000", "kind": "personal", "rarity": "prism"}]
    # 10×2 + 5×4 + 100 = 140 → 1200 + 70
    assert c.welcome(legacy_backfill=back) == 1270
    assert [e["kind"] for e in c.data["log"]] == ["legacy"]     # 补解锁不逐个发币
    assert c.data["today"]["unlock"] == 0
    assert c.welcome() == 0                                     # 与开张礼互斥
    assert coins.legacy_amount(0) == 1200 and coins.legacy_amount(1601) == 2000 and coins.legacy_amount(10 ** 6) == 2000
    assert coins.legacy_amount(5) == 1202                       # 一半向下取整
    huge = [{"kind": "hidden", "rarity": "prism", "handwritten": True}] * 40
    assert coins.Coins(str(tmp_path / "c2.json"), clock=c.clock).welcome(legacy_backfill=huge) == 2000


# ---------------------------------------------------------------- 解锁奖励

@pytest.mark.parametrize("kind,rarity,hand,want", [
    ("personal", "silver", False, 2), ("personal", "gold", False, 6), ("personal", "prism", False, 30),
    ("team", "silver", False, 1), ("team", "gold", False, 4), ("team", "prism", False, 20),
    ("champion", "silver", False, 0), ("champion", "gold", False, 2), ("champion", "prism", False, 12),
    ("team", "silver", True, 5), ("champion", "gold", True, 15), ("personal", "prism", True, 60),
    ("friend", "prism", False, 0), ("personal", "bronze", False, 0)])
def test_unlock_table(kind, rarity, hand, want):
    assert coins.unlock_reward(kind, rarity, handwritten=hand) == want


def test_flagship_100_replaces_tier_reward():
    assert len(coins.FLAGSHIP_IDS) == 10 and "ach_found_3000" in coins.FLAGSHIP_IDS
    for i in coins.FLAGSHIP_IDS:
        assert coins.unlock_reward("team", "prism", ach_id=i) == 100
    assert coins.unlock_reward("personal", "prism", ach_id="ach_found_300") == 30


def test_one_game_unlocks_merge_into_one_log_line(tmp_path):
    c, _ = mk(tmp_path)
    items = [{"id": f"a{i}", "kind": "personal", "rarity": "silver"} for i in range(10)] \
        + [{"id": "t1", "kind": "team", "rarity": "gold"}, {"id": "hx_1", "kind": "personal", "rarity": "gold", "handwritten": True},
           {"id": "pentas_50", "kind": "personal", "rarity": "prism"}, {"id": "c1", "kind": "champion", "rarity": "silver"}]
    assert c.unlocks(items) == 20 + 4 + 15 + 100 + 0
    assert len(c.data["log"]) == 1
    e = c.data["log"][0]
    assert e["kind"] == "unlock" and e["amount"] == 139 and "14" in e["zh"] and "+139" in e["zh"]
    assert c.data["today"]["unlock"] == 139
    assert c.unlocks([{"kind": "champion", "rarity": "silver"}]) == 0 and len(c.data["log"]) == 1   # 0 币不写流水
    assert c.unlocks([]) == 0


# ---------------------------------------------------------------- 手续费

@pytest.mark.parametrize("net,fee", [(0, 0), (-30, 0), (1, 1), (10, 1), (19, 1), (20, 1), (39, 1), (40, 2),
                                     (80, 4), (90, 4), (300, 15), (599, 29)])
def test_bet_fee_5pct_floor_min1_not_above_win(net, fee):
    assert coins.bet_fee(net) == fee
    assert coins.bet_fee(net) <= max(0, net)


# ---------------------------------------------------------------- 余额 / 流水 / 存储

def test_balance_never_negative_and_failed_spend_changes_nothing(tmp_path):
    c, _ = mk(tmp_path)
    c.launch()
    before = json.dumps(c.data, sort_keys=True)
    with pytest.raises(coins.CoinError) as e:
        c.take_stake("r1", "dmg", 50)
    assert e.value.code == "insufficient" and e.value.extra == {"need": 40, "loan_room": 200}
    with pytest.raises(coins.CoinError) as e:
        c.buy_title("hf_pin", 300)
    assert e.value.code == "insufficient" and e.value.extra == {"need": 290}
    assert json.dumps(c.data, sort_keys=True) == before and c.balance == 10


def test_stake_validation(tmp_path):
    c, _ = mk(tmp_path)
    c.welcome()
    for m, a, code in (("dmg", 0, "bad_amount"), ("dmg", 5, "bad_amount"), ("dmg", 10.5, "bad_amount"),
                       ("dmg", True, "bad_amount"), ("nope", 50, "bad_amount"), ("dmg", 301, "max_stake")):
        with pytest.raises(coins.CoinError) as e:
            c.take_stake("r1", m, a)
        assert e.value.code == code
    with pytest.raises(coins.CoinError) as e:
        c.take_stake("", "dmg", 50)
    assert e.value.code == "closed"
    c.take_stake("r1", "dmg", 200)
    with pytest.raises(coins.CoinError) as e:
        c.take_stake("r1", "dmg", 101)                         # 单盘累计 ≤ 300
    assert e.value.code == "max_stake"
    c.take_stake("r1", "dmg", 100)
    assert c.data["escrow"]["dmg"] == 300 and c.balance == 900


def test_settle_round_win_fee_refund_and_today_net(tmp_path):
    c, _ = mk(tmp_path)
    c.welcome()
    c.take_stake("r1", "dmg", 50)
    c.take_stake("r1", "tank", 30)
    out = c.settle_round("r1", {"dmg": 76, "tank": -30}, {"dmg": 4})
    assert (out["back"], out["net"], out["fee"]) == (126, 46, 4)
    assert c.balance == 1200 + 46
    kinds = [e["kind"] for e in c.data["log"]]
    assert kinds == ["start", "bet", "bet", "bet_settle", "bet_fee"]
    assert c.data["log"][-2]["amount"] == 130 and c.data["log"][-1]["amount"] == -4
    assert c.data["stats"]["fees"] == 4 and c.data["stats"]["won"] == 1 and c.data["stats"]["bets"] == 2
    assert c.today_net()["bets"] == 46
    c.take_stake("r2", "both", 20)
    c.settle_round("r2", None)                                  # 整局退还
    assert c.balance == 1246 and c.data["log"][-1]["kind"] == "bet_refund"
    assert c.data["escrow"] == {"round": "", "dmg": 0, "tank": 0, "both": 0, "t": 0}
    assert c.settle_round("r2", {"both": 5})["back"] == 0       # 已结算 / 不认识的 round：不动
    assert balance_log_ok(c.data)


def test_stake_on_new_round_refunds_unsettled_old_round(tmp_path):
    c, _ = mk(tmp_path)
    c.welcome()
    c.take_stake("cs-old", "dmg", 50)
    c.take_stake("r-new", "dmg", 20)
    assert c.data["escrow"]["round"] == "r-new" and c.data["escrow"]["dmg"] == 20
    assert c.balance == 1180 and "bet_refund" in [e["kind"] for e in c.data["log"]]


def test_log_capped_at_200_and_balance_invariant(tmp_path):
    c, clk = mk(tmp_path)
    for i in range(130):
        clk.add(86400)
        c.launch(); c.tarot()
    assert len(c.data["log"]) == 200
    assert balance_log_ok(c.data)
    assert c.view()["log"][0]["t"] >= c.view()["log"][-1]["t"]        # view：新的在前


def test_bad_json_is_backed_up_and_rebuilt(tmp_path):
    p = tmp_path / "coins.json"
    p.write_text("{not json", encoding="utf-8")
    c = coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 12)))
    assert c.balance == 0 and c.data["v"] == 1
    assert len(glob.glob(str(tmp_path / "coins.json.bad-*"))) == 1
    p.write_text(json.dumps({"v": 1, "balance": -5}), encoding="utf-8")       # 结构不对也重建
    assert coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 12))).balance == 0


def test_atomic_write_keeps_old_file_when_replace_fails(tmp_path, monkeypatch):
    c, _ = mk(tmp_path)
    c.welcome()
    good = (tmp_path / "coins.json").read_text(encoding="utf-8")
    assert json.loads(good)["balance"] == 1200
    assert not (tmp_path / "coins.json.tmp").exists()

    def boom(a, b):
        raise OSError("disk full")
    monkeypatch.setattr(coins.os, "replace", boom)
    c.launch()                                                  # 写盘失败：只记日志，不抛
    assert (tmp_path / "coins.json").read_text(encoding="utf-8") == good
    monkeypatch.undo()
    c.tarot()
    assert json.loads((tmp_path / "coins.json").read_text(encoding="utf-8"))["balance"] == 1215


def test_persist_roundtrip(tmp_path):
    c, clk = mk(tmp_path)
    c.welcome(); c.launch(); c.take_stake("r1", "dmg", 40)
    c2 = coins.Coins(c.path, clock=clk)
    assert c2.data == c.data


# ---------------------------------------------------------------- 接口形状（与 P0 夹具一致）

def test_view_matches_coins_fixture_shape(tmp_path):
    c, _ = mk(tmp_path)
    c.welcome(); c.launch()
    v, fx = c.view(), fixture("coins.normal")
    assert set(v) == set(fx)
    assert [r["id"] for r in v["rules"]] == [r["id"] for r in fx["rules"]]
    for a, b in zip(v["rules"], fx["rules"]):
        assert set(a) == set(b)
        assert {k: a[k] for k in a if k != "earned"} == {k: b[k] for k in b if k != "earned"}   # 数额 / 上限 == 夹具 == E.6
    assert set(v["loan"]) == set(fx["loan"]) and set(v["loan"]["parts"]) == set(fx["loan"]["parts"])
    fx_keys = {r["kind"]: set(r) for r in fx["log"]}
    for r in v["log"]:                                          # 同 kind 的显示行与夹具同键
        if r["kind"] in fx_keys:
            assert set(r) == fx_keys[r["kind"]], r["kind"]
    assert "bet_fee" not in fx_keys and fx_keys["bet_settle"] >= {"fee", "round"}
    assert v["day"] == "2026-12-04" and v["reset_hour"] == 7 and v["rules"][0]["earned"] == 10


def test_state_view_and_coin_events(tmp_path):
    c, _ = mk(tmp_path)
    s0 = c.state_view()
    assert set(s0) == {"coins", "debt", "coin_seq", "coin_events"} and s0["coin_events"] == []
    fx = fixture("state.coin_event")
    assert set(s0) <= set(fx)
    c.launch()
    seq = c.state_view()["coin_seq"]
    c.take_stake("r1", "dmg", 10)
    s = c.state_view(cseq=seq)
    assert s["coin_events"] == [{"seq": seq + 1, "amount": -10, "kind": "bet"}] and s["coins"] == 0


def test_meta_view_and_fame_total(tmp_path):
    assert coins.FAME_TOTAL == 105
    c, _ = mk(tmp_path)
    c.welcome()
    c.buy_title("hf_pin", 300, "斥候", "The Scout")
    with pytest.raises(coins.CoinError) as e:
        c.buy_title("hf_pin", 300)
    assert e.value.code == "owned"
    m = c.meta_view()
    assert m == {"balance": 900, "peak": 1200, "peak_earned": 0, "loan": {"loans": 0, "clean": 0, "max_hits": 0, "capped": 0, "comeback": 0},
                 "fame_bought": 1, "fame_owned": 1, "fame_won": 0, "fame_hold_days": 0, "music_sec": 0,      # P4a：META 用的字段
                 "tarot_days": 0, "tarot_run": 0, "launch_run": 0,
                 "music_today_sec": 0, "tarot_fated": 0, "tarot_midnight": 0, "rags": 0,     # P4b：手写隐藏的 META
                 "round_1k": 0}                                                             # 主线 3 ④a：coin_round_1k
    m["loan"]["loans"] = 99                                     # 只读：返回的是拷贝
    assert c.meta_view()["loan"]["loans"] == 0
    e = c.data["log"][-1]
    assert e["kind"] == "fame_buy" and e["amount"] == -300 and "斥候" in e["zh"] and "The Scout" in e["en"]


def test_coin_error_goes_through_api_envelope():
    from seamstress import app
    def f():
        raise coins.CoinError("insufficient", need=40, loan_room=420)
    assert app.envelope(f) == {"ok": False, "error": "insufficient", "extra": {"need": 40, "loan_room": 420}}


def test_grant_titles_free_and_not_counted_as_bought(tmp_path):
    """名人堂分层：发的免费称号进 owned 和 fame.gifts，0 币流水、不动余额；幂等；不算"买的"（称号数成就、贷款额度），
    "拥有全部"照算（fame_owned）。以前花钱买过的同一个称号不会被记成"发的"。"""
    c, _ = mk(tmp_path)
    c.welcome()
    bal = c.balance
    assert c.grant_titles(["hf_thimble", "hf_basting"]) == ["hf_thimble", "hf_basting"]
    assert c.grant_titles(["hf_thimble"]) == []
    f = c.fame_state()
    assert f["owned"] == ["hf_thimble", "hf_basting"] and f["gifts"] == ["hf_thimble", "hf_basting"] and c.balance == bal
    rows = [e for e in c.data["log"] if e["kind"] == "fame_gift"]
    assert len(rows) == 2 and all(e["amount"] == 0 for e in rows)
    c.buy_title("hf_spool", 300, "兵线行者", "Wave Walker")            # 老用户以前买过
    assert c.grant_titles(["hf_spool"]) == [] and "hf_spool" not in c.fame_state()["gifts"]
    m = c.meta_view()
    assert m["fame_bought"] == 1 and m["fame_owned"] == 3
    assert c.fame_migrated() == 1
    c.mark_fame_migrated()
    assert c.fame_migrated() == 2
