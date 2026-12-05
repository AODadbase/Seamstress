"""E.7 压注结算（P3）：设计稿例子、并列、最大余数、手续费、双冠零和、作废、模式边界、只认锁定快照、
pairs 守恒、digest，以及 1000 组随机注码的属性测试（含 preview == settle）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hashlib
import json
import random

import pytest

from seamstress import bets, coins
from seamstress.postgame import PlayerLine, Report
from coin_clock import Clock, at  # noqa: E402

ME, SONA, JINX, MU, FAR = "a1b2c3d4e5f60718", "5b0a7e11c2d3f405", "9c8d7e6f5a4b3c21", "0f1e2d3c4b5a6978", "77aa88bb99cc00dd"
NAMES = {ME: "George", SONA: "Sona酱", JINX: "金克斯大王", MU: "木木", FAR: "对面"}


def line(pid, *, me=False, mine=True, party=True, dmg=10000, tank=10000, sub=0, s=None):
    return PlayerLine(key=pid, name=NAMES.get(pid, pid), champion="X", champion_id=1, team=100 if mine else 200,
                      mine=mine, me=me, win=True, damage=dmg, taken=tank, mitigated=0, party=party, sub=sub,
                      s=dict(s or {}))


def report(players, mode="CLASSIC"):
    return Report(game_id=7302948811, mode=mode, length=1800, win=True, players=players)


def snap(stakes, locked=True, rnd="7302948811"):
    """stakes：{pid: {"dmg":…,"tank":…,"both":…}}"""
    return {"round": rnd, "locked": locked, "lock_ts": 1, "ts": 2,
            "bets": {p: {"name": NAMES.get(p, p), "dmg": v.get("dmg", 0), "tank": v.get("tank", 0),
                         "both": v.get("both", 0), "ts": 1} for p, v in stakes.items()}}


def pid_of(p):
    return p.key


def settle(stakes, players, **kw):
    return bets.settle(snap(stakes, **{k: v for k, v in kw.items() if k in ("locked", "rnd")}),
                       report(players, kw.get("mode", "CLASSIC")), pid_of)


def market(out, m):
    return next((x for x in out["markets"] if x["id"] == m), None)


def lines(out, m):
    return {ln["pid"]: (ln["delta"], ln["fee"]) for ln in market(out, m)["lines"]}


def team(top_dmg=ME, top_tank=None, n=3):
    pids = [ME, SONA, JINX, MU, "1111111111111111"][:n]
    return [line(p, me=p == ME, dmg=50000 if p == top_dmg else 10000 + i,
                 tank=60000 if p == top_tank else 20000 + i) for i, p in enumerate(pids)]


# ---------------------------------------------------------------- 设计稿例子（E.7 预览 / A.4 #3）

def test_design_example_plus76_then_plus86():
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}, JINX: {"dmg": 100}}, team(ME))
    mk = market(out, "dmg")
    assert lines(out, "dmg") == {ME: (76, 4), SONA: (-30, 0), JINX: (-50, 0)}       # 毛 +80、手续费 4、到手 +76
    assert mk["pairs"] == [[SONA, ME, 30], [JINX, ME, 50]] and mk["winners"] == [ME]       # 按 (from, to) 排序
    assert not mk["refund"] and not mk["void"]
    st = {ME: 50, SONA: 30, JINX: 100}
    p0 = bets.preview(st, ME, "dmg", 0)
    assert (p0["gross_if_right"], p0["fee_if_right"], p0["win_if_right"]) == (80, 4, 76)
    p1 = bets.preview(st, ME, "dmg", 10, names=NAMES)
    assert (p1["stake"], p1["gross_if_right"], p1["fee_if_right"], p1["win_if_right"], p1["net_if_right"],
            p1["delta"], p1["lose_max"]) == (60, 90, 4, 86, 86, 10, 60)           # 再压 10 → 毛 +90、到手 +86（多 10）
    assert sorted((f["pid"], f["name"], f["amount"]) for f in p1["from"]) == [(SONA, "Sona酱", 30), (JINX, "金克斯大王", 60)]
    # 与 econ_sim 的设计稿算例一致
    d, fee, pairs = bets.settle_market({"1": 50, "2": 30, "3": 100}, {"1"})
    assert (d["1"], fee["1"], pairs) == (76, 4, [("2", "1", 30), ("3", "1", 50)])


def test_preview_alone_and_lose_max_sum_over_winners():
    assert bets.preview({ME: 0}, ME, "dmg", 50) == {"stake": 50, "gross_if_right": 0, "fee_if_right": 0, "win_if_right": 0,
                                                    "net_if_right": 0, "delta": 0, "lose_max": 0, "from": []}
    p = bets.preview({SONA: 30, JINX: 40}, ME, "dmg", 60)
    assert p["lose_max"] == 60                                   # min(60, 30 + 40)：并列时两人同时索取
    p = bets.preview({SONA: 10, JINX: 20}, ME, "both", 100)
    assert p["lose_max"] == 60 and p["gross_if_right"] == 30     # both：对方索取 2 × 本金；我从他们那最多拿 s_l
    lines_ = bets.stake_lines({ME: 50, SONA: 30, JINX: 100}, "dmg")
    assert lines_[ME] == {"win_if_right": 76, "lose_max": 50}
    assert lines_[SONA] == {"win_if_right": 57, "lose_max": 30}  # A.4 #2 例子：Sona 30 → +57


# ---------------------------------------------------------------- 并列、最大余数、确定性

def test_ties_both_count_as_top():
    ps = team(ME)
    ps[1].damage = ps[0].damage                                  # Sona 与我并列输出第一
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 50}, JINX: {"dmg": 60}}, ps)
    assert set(market(out, "dmg")["winners"]) == {ME, SONA}
    assert lines(out, "dmg") == {ME: (29, 1), SONA: (29, 1), JINX: (-60, 0)}        # 60 按 50:50 分，各 30


def test_largest_remainder_and_pid_tiebreak():
    d, fee, pairs = bets.settle_market({"c": 50, "a": 50, "b": 50, "l": 100}, {"a", "b", "c"})
    assert pairs == [("l", "a", 34), ("l", "b", 33), ("l", "c", 33)]                 # 余 1 枚：余数相同 → pid 小者
    d, fee, pairs = bets.settle_market({"a": 10, "b": 70, "l": 50}, {"a", "b"})
    # 索取 10 / 50，C = 60 > 50：10·50/60 = 8.33 → 8，50·50/60 = 41.67 → 41，余 1 给余数大的 b
    assert pairs == [("l", "a", 8), ("l", "b", 42)]


def test_result_independent_of_input_order():
    rng = random.Random(3)
    stakes = {ME: {"dmg": 70, "tank": 30}, SONA: {"dmg": 20, "both": 40}, JINX: {"dmg": 90, "tank": 10}, MU: {"both": 15}}
    ps = team(SONA, top_tank=JINX, n=4)
    base = settle(stakes, ps)
    for _ in range(20):
        sh = dict(sorted(stakes.items(), key=lambda _: rng.random()))
        pl = sorted(ps, key=lambda _: rng.random())
        assert settle(sh, pl) == base


# ---------------------------------------------------------------- 退还 / 手续费

def test_nobody_right_all_right_lone_bettor_refund_no_fee():
    out = settle({SONA: {"dmg": 50}, JINX: {"dmg": 30}}, team(ME))             # 无人押中
    assert market(out, "dmg")["refund"] and lines(out, "dmg") == {SONA: (0, 0), JINX: (0, 0)}
    ps = team(ME)
    ps[1].damage = ps[0].damage
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}}, ps)                     # 全员押中
    assert market(out, "dmg")["refund"] and lines(out, "dmg") == {ME: (0, 0), SONA: (0, 0)}
    out = settle({ME: {"dmg": 50}}, team(ME))                                   # 只有一个人押
    assert market(out, "dmg")["refund"] and lines(out, "dmg") == {ME: (0, 0)} and market(out, "dmg")["pairs"] == []


@pytest.mark.parametrize("gross,fee", [(1, 1), (2, 1), (19, 1), (20, 1), (39, 1), (40, 2), (80, 4), (90, 4), (300, 15)])
def test_fee_floor_5pct_min1_not_above_gross(gross, fee):
    d, f, pairs = bets.settle_market({"w": 300, "l": gross}, {"w"})
    assert f == {"w": fee, "l": 0} and d == {"w": gross - fee, "l": -gross}


def test_fee_constants_come_from_coins():
    assert bets.BET_FEE is coins.BET_FEE and bets.BET_FEE_MIN is coins.BET_FEE_MIN
    assert bets.MAX_STAKE is coins.MAX_STAKE and bets.MIN_STAKE is coins.MIN_STAKE
    assert bets.BOTH_CLAIM == 2 and not hasattr(bets, "BOTH_BONUS")


# ---------------------------------------------------------------- 双冠零和

def test_both_zero_sum_claims_2x():
    ps = team(ME, top_tank=ME)
    out = settle({ME: {"both": 50}, SONA: {"both": 300}, JINX: {"both": 40}}, ps)
    assert lines(out, "both") == {ME: (133, 7), SONA: (-100, 0), JINX: (-40, 0)}    # 2 × 50 = 100 与 40，毛 140
    assert sum(d for d, f in lines(out, "both").values()) == -7


def test_lone_both_bettor_gets_nothing():
    out = settle({ME: {"both": 300}}, team(ME, top_tank=ME))
    assert lines(out, "both") == {ME: (0, 0)} and market(out, "both")["refund"]


# ---------------------------------------------------------------- 作废 / 只认锁定快照 / 重开 / 不在我方

def test_top_value_zero_voids_market_and_both():
    ps = team(ME, top_tank=SONA)
    for p in ps:
        p.damage = 0
    out = settle({ME: {"dmg": 50, "tank": 20, "both": 30}, SONA: {"dmg": 30, "tank": 40, "both": 10}}, ps)
    for m in ("dmg", "both"):
        mk = market(out, m)
        assert mk["void"] and mk["refund"] and mk["pairs"] == [] and all(d == f == 0 for d, f in lines(out, m).values())
    assert not market(out, "tank")["void"] and lines(out, "tank") == {SONA: (19, 1), ME: (-20, 0)}


def test_only_locked_snapshot_counts():
    stakes = {ME: {"dmg": 50}, SONA: {"dmg": 30}}
    out = settle(stakes, team(ME), locked=False)
    assert all(mk["refund"] and mk["void"] for mk in out["markets"]) and lines(out, "dmg") == {ME: (0, 0), SONA: (0, 0)}
    out = bets.settle(None, report(team(ME)), pid_of)
    assert out["markets"] == [] and out["round"] == ""


def test_early_surrender_refunds_everything():
    ps = team(ME)
    ps[2].s["GAME_ENDED_IN_EARLY_SURRENDER"] = 1
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}}, ps)
    assert lines(out, "dmg") == {ME: (0, 0), SONA: (0, 0)} and market(out, "dmg")["refund"]


def test_entries_not_on_my_side_are_ignored():
    ps = team(ME) + [line(FAR, mine=False, party=False, dmg=99999)]
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}, FAR: {"dmg": 300}}, ps)
    assert set(lines(out, "dmg")) == {ME, SONA} and lines(out, "dmg")[ME] == (29, 1)


def test_stakes_clamped_to_max_stake():
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 10 ** 6}, JINX: {"dmg": -5}}, team(ME))
    assert {ln["pid"]: ln["stake"] for ln in market(out, "dmg")["lines"]} == {ME: 50, SONA: 300}
    assert bets.clamp_stake(301) == 300 and bets.clamp_stake("50") == 0 and bets.clamp_stake(True) == 0
    assert bets.clamp_stake(float("nan")) == 0 and bets.clamp_stake(12.7) == 12


def test_five_stack_top_is_non_seamstress_player_refunds():
    ps = team(ME, n=5)
    ps[4].damage = 90000                                         # 第一是没装 Seamstress 的人（快照里没有他）
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}}, ps)
    assert market(out, "dmg")["refund"] and lines(out, "dmg") == {ME: (0, 0), SONA: (0, 0)}


def test_two_stack_settles_normally():
    ps = team(SONA, n=2)
    out = settle({ME: {"dmg": 40}, SONA: {"dmg": 40}}, ps)
    assert lines(out, "dmg") == {SONA: (38, 2), ME: (-40, 0)}


def test_non_party_teammates_do_not_count_for_top():
    ps = team(ME) + [line("2222222222222222", party=False, dmg=99999)]   # 我方路人（不在开黑里）
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}}, ps)
    assert lines(out, "dmg")[ME] == (29, 1)


# ---------------------------------------------------------------- 模式边界

@pytest.mark.parametrize("mode", ["CLASSIC", "ARAM", "KIWI", "URF", "NEXUSBLITZ", "ONEFORALL", "SWIFTPLAY", "CHERRY"])
def test_open_modes(mode):
    assert bets.mode_reason(mode) == ""


@pytest.mark.parametrize("mode,qt,qid", [("STRAWBERRY", "", 1810), ("CLASSIC", "CUSTOM", None), ("CLASSIC", "", 0),
                                         ("PRACTICETOOL", "", None), ("TUTORIAL", "", None), ("SOMETHING_NEW", "", 420)])
def test_closed_modes(mode, qt, qid):
    assert bets.mode_reason(mode, qt, qid) == "mode"


def test_strawberry_settles_as_full_refund():
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}}, team(ME), mode="STRAWBERRY")
    assert all(mk["refund"] and mk["void"] for mk in out["markets"]) and lines(out, "dmg") == {ME: (0, 0), SONA: (0, 0)}


def test_cherry_same_subteam_counts_only_my_subteam():
    ps = [line(ME, me=True, dmg=30000, sub=3), line(SONA, dmg=20000, sub=3),
          line(JINX, mine=True, party=False, dmg=90000, sub=5)]          # 别的小队（eog 同属一大队）
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}, JINX: {"dmg": 100}}, ps, mode="CHERRY")
    assert lines(out, "dmg") == {ME: (29, 1), SONA: (-30, 0)}            # JINX 不在我方小队 → 条目忽略
    assert not bets.cherry_split(report(ps, "CHERRY"))


def test_cherry_party_split_across_subteams_closes():
    ps = [line(ME, me=True, dmg=30000, sub=3), line(SONA, dmg=20000, sub=4)]
    assert bets.cherry_split(report(ps, "CHERRY"))
    out = settle({ME: {"dmg": 50}, SONA: {"dmg": 30}}, ps, mode="CHERRY")
    assert all(mk["refund"] for mk in out["markets"])


# ---------------------------------------------------------------- 输出格式 / digest / 本机入账

def test_output_shape_and_digest_ignores_names():
    out = settle({ME: {"dmg": 50, "tank": 20}, SONA: {"dmg": 30}, JINX: {"dmg": 100, "tank": 40}}, team(ME, top_tank=JINX))
    assert set(out) == {"round", "markets", "digest"} and out["round"] == "7302948811"
    for mk in out["markets"]:
        assert set(mk) == {"id", "winners", "refund", "void", "lines", "pairs"}
        assert all(set(ln) == {"pid", "name", "stake", "delta", "fee"} for ln in mk["lines"])
        assert mk["pairs"] == sorted(mk["pairs"])
    canon = json.loads(json.dumps(out))
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in ("name", "digest")}
        return [strip(v) for v in o] if isinstance(o, list) else o
    want = hashlib.sha1(json.dumps(strip(canon), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                        .encode()).hexdigest()[:12]
    assert out["digest"] == want and len(want) == 12
    renamed = json.loads(json.dumps(out))
    for mk in renamed["markets"]:
        for ln in mk["lines"]:
            ln["name"] = "别的名字"
    assert bets.digest(renamed) == out["digest"]                 # 名字来源不同不影响 digest
    other = settle({ME: {"dmg": 60, "tank": 20}, SONA: {"dmg": 30}, JINX: {"dmg": 100, "tank": 40}}, team(ME, top_tank=JINX))
    assert other["digest"] != out["digest"]


def test_matches_p0_settle_fixture():
    import make_ui_fixtures as gen
    S = gen.SETTLE
    ps = [line(gen.P_ME, me=True, dmg=20000, tank=10000), line(gen.P_SONA, dmg=15000, tank=9000),
          line(gen.P_JINX, dmg=41000, tank=9500), line(gen.P_MU, dmg=12000, tank=9800),
          line("3333333333333333", dmg=8000, tank=30000)]       # tank 第一是没装 Seamstress 的路人
    st = {gen.P_ME: {"dmg": 50, "tank": 20}, gen.P_SONA: {"dmg": 30}, gen.P_JINX: {"dmg": 100, "both": 30},
          gen.P_MU: {"tank": 40}}
    out = bets.settle(snap(st), report(ps), pid_of)
    # gate P3 条件 1：夹具就是真实输出——整份逐字段相等（含顺序与 digest；名字按夹具的 nm()）
    names = {l["pid"]: l["name"] for m in S["markets"] for l in m["lines"]}
    for m in out["markets"]:
        for l in m["lines"]:
            l["name"] = names[l["pid"]]
    assert out == S
    assert gen.settle_digest(out) == bets.digest(out) == S["digest"]          # 夹具的独立 digest 实现与 bets 一致
    for variant in ("refund_all", "void"):                                     # 整局退还的派生夹具也是真 digest
        f = json.load(open(os.path.join(gen.OUT, f"debrief.{variant}.json"), encoding="utf-8"))["data"]["game"]["bets"]
        assert f["digest"] == bets.digest(f) and all(m["refund"] and m["void"] for m in f["markets"])


def test_mine_feeds_coins_settle_round(tmp_path):
    c = coins.Coins(str(tmp_path / "coins.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.data["balance"] = 1200
    c.take_stake("7302948811", "dmg", 50)
    c.take_stake("7302948811", "tank", 20)
    out = settle({ME: {"dmg": 50, "tank": 20}, SONA: {"dmg": 30, "tank": 60}, JINX: {"dmg": 100}}, team(ME, top_tank=SONA))
    m = bets.mine(out, ME)
    assert m == {"deltas": {"dmg": 76, "tank": -20}, "fees": {"dmg": 4}}
    r = c.settle_round(out["round"], m["deltas"], m["fees"])
    assert c.balance == 1200 + 76 - 20 and r["net"] == 56 and r["fee"] == 4
    assert c.view()["log"][0]["amount"] == 60                    # 显示行：毛赢 80 − 输 20
    assert bets.my_pairs(out, ME) == [[SONA, ME, 30], [JINX, ME, 50], [ME, SONA, 20]]


# ---------------------------------------------------------------- 1000 组随机属性测试

def _flow(pairs, q):
    return sum(a for f, t, a in pairs if t == q) - sum(a for f, t, a in pairs if f == q)


def test_property_1000_random_rounds():
    rng = random.Random(20261204)
    pool = [ME, SONA, JINX, MU, "1111111111111111"]
    for case in range(1000):
        n = rng.randint(2, 5)
        pids = pool[:n]
        ps = [line(p, me=p == ME, dmg=rng.choice([0, 5000, 10000, 10000, 20000]) if case % 50 == 0 else
                   rng.choice([8000, 10000, 10000, 15000, 30000]),
                   tank=rng.choice([9000, 12000, 12000, 25000])) for p in pids]
        stakes = {}
        for p in pids:
            if rng.random() < 0.8:
                stakes[p] = {m: rng.choice([0, 0, 10, 20, 30, 50, 70, 100, 150, 300, 500]) for m in coins.MARKETS}
        out = settle(stakes, ps)
        tot_d = tot_f = 0
        for mk in out["markets"]:
            k = bets.CLAIM[mk["id"]]
            for ln in mk["lines"]:
                q, d, f, s = ln["pid"], ln["delta"], ln["fee"], ln["stake"]
                tot_d += d
                tot_f += f
                assert _flow(mk["pairs"], q) - f == d                      # 对每人 Σ流入 − Σ流出 − fee = delta
                assert d >= -s and 0 < s <= coins.MAX_STAKE                # 无人亏损超过本金
                g = sum(a for _, t, a in mk["pairs"] if t == q)
                assert f == coins.bet_fee(g)                               # fee ≥ 1 当且仅当赢到了币
                assert f == 0 or q in mk["winners"]                        # 输家不收手续费
            if mk["refund"]:
                assert mk["pairs"] == [] and all(l["delta"] == 0 for l in mk["lines"])
            # preview(add=0) == 把这个人设为唯一押中者时的实际结算（含每人 win_if_right，M12）
            st = {ln["pid"]: ln["stake"] for ln in mk["lines"]}
            sl = bets.stake_lines(st, mk["id"])
            for q in st:
                pv = bets.preview(st, q, mk["id"], 0)
                d, f, pr = bets.settle_market(st, {q}, k)
                assert (pv["win_if_right"], pv["fee_if_right"]) == (d[q], f[q]) == (sl[q]["win_if_right"], f[q])
                assert pv["gross_if_right"] == _flow(pr, q)
                assert pv["lose_max"] == sl[q]["lose_max"] == min(st[q], sum(k * v for p, v in st.items() if p != q))
        assert tot_d == -tot_f                                             # Σdelta = −Σfee
        # 把某个人做成真实的唯一第一，走完整 settle：与 preview 一致
        q = rng.choice(pids)
        if q in stakes and stakes[q]["dmg"] > 0:
            ps2 = [line(p, me=p == ME, dmg=60000 if p == q else 10000, tank=10000) for p in pids]
            real = settle(stakes, ps2)
            st = {p: min(v["dmg"], 300) for p, v in stakes.items() if v["dmg"] > 0}
            pv = bets.preview(st, q, "dmg", 0)
            assert lines(real, "dmg")[q] == (pv["win_if_right"], pv["fee_if_right"])
