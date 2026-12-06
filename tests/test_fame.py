"""P5 名人堂商店 + 单挑（E.10 / E.11，A.4 #12–#15，F.1 test_fame）。

目录 104（46 / 36 / 22，起步 12 个无条件）、价格与基础注、名字不撞；每条解锁条件都能解析且引用存在；
条件满足 / 不满足 / 隐藏成就不泄露；购买的错误码与原子写；`resolve` 三条规则；`duel_settle` 名次和、四级平局、
弃权、只剩 1 人、提前投降作废、0 注参赛、Σdelta == −Σfee 且按 pairs 对账、输家只付 min(s_l, s_w)；重赛费翻倍与
300 封顶、重赛借款；holds 合并取最大 gameId、跨 07:00 失效；round 级借款收尾（压注 + 单挑合计）；
接口与 P0 夹具同键；`hf_seam_ripper` 在 2.0.1 升级后是 locked（B.0.2）；额度的称号部分。"""
import json
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as HF  # noqa: E402
from coin_clock import Clock, at, balance_log_ok  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import champs as CH  # noqa: E402
from seamstress import coins  # noqa: E402
from seamstress import fame  # noqa: E402
from seamstress import fame_catalog as FC  # noqa: E402
from seamstress import titles as T  # noqa: E402
from seamstress.app import CoinHub, envelope  # noqa: E402
from seamstress.postgame import HallOfFame, PlayerLine, Report  # noqa: E402

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ui")
GWEN = 887


def fx(name):
    return json.load(open(os.path.join(UI, name + ".json"), encoding="utf-8"))


def mk(tmp_path, t=None, hof=None):
    clk = Clock(t if t is not None else at(2026, 12, 4, 12))
    hof = hof if hof is not None else HallOfFame(str(tmp_path / "hall_of_fame.json"))
    hub = CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=clk), hof, str(tmp_path / "friends.json"))
    return hub, clk


def me_st(hof):
    st = hof._me()
    if st is None:
        st = hof.data["players"].setdefault("pu-me", {"name": "George", "me": True, "counters": {}, "ach": {}})
    return st


def grant(hof, *aids, counters=None):
    st = me_st(hof)
    for a in aids:
        st.setdefault("ach", {})[a] = {"t": 1, "game": 0}
    st.setdefault("counters", {}).update(counters or {})


def setbal(c, v):
    """把余额拨到 v，并补一条流水（保持 bal == 上一条 bal + amount）。"""
    with c.lock:
        c._move(int(v) - c.data["balance"], "test", "测试", "test", event=False)


def call(hub, name, a=None):
    return envelope(hub.api, name, a or {})


def same_keys(mine, want, path="data"):
    assert set(mine) == set(want), (path, sorted(set(mine) ^ set(want)))
    for k, v in want.items():
        if isinstance(v, dict) and isinstance(mine.get(k), dict):
            same_keys(mine[k], v, f"{path}.{k}")


# ---------------------------------------------------------------- 目录
def test_catalog_counts_prices_and_starters():
    assert len(FC.TITLES) == len(FC.IDS) == len(set(FC.IDS)) == coins.FAME_TOTAL == 104
    by = {r: [t for t in FC.TITLES if t[3] == r] for r in FC.TIERS}
    assert [len(by[r]) for r in FC.TIERS] == [46, 36, 22]
    starters = [t[0] for t in FC.TITLES if not t[4]]
    assert len(starters) == 12 and all(FC.rarity(t) == A.SIL for t in starters)
    assert sum(1 for t in FC.TITLES if t[4]) == 92
    assert starters == ["hf_thimble", "hf_basting", "hf_spool", "hf_patch", "hf_pin", "hf_hem", "hf_button", "hf_tape",
                        "hf_chalk", "hf_knot", "hf_lint", "hf_apron"]
    for tid in FC.IDS:
        e = FC.get(tid)
        assert tid.startswith("hf_") and e["price"] == {"silver": 300, "gold": 800, "prism": 2400}[e["rarity"]]
        assert e["duel_base"] == {"silver": 30, "gold": 80, "prism": 150}[e["rarity"]]
    assert FC.REMATCH_CAP == coins.MAX_STAKE == 300


def test_names_do_not_clash_with_achievements_or_titles():
    cat = A.build(A.synthetic_champs(170))
    taken_zh = {e["zh"] for e in cat.entries} | {t[2] for t in T.TITLES + T.HIDDEN + T.PARTY}
    taken_en = {e["en"].lower() for e in cat.entries} | {t[3].lower() for t in T.TITLES + T.HIDDEN + T.PARTY}
    zh = [t[1] for t in FC.TITLES]
    en = [t[2].lower() for t in FC.TITLES]
    assert len(set(zh)) == len(zh) and len(set(en)) == len(en)
    assert not (set(zh) & taken_zh), set(zh) & taken_zh
    assert not (set(en) & taken_en), set(en) & taken_en


def test_every_condition_parses_and_references_exist():
    assert FC.check(A.build(A.synthetic_champs(170))) == []
    assert FC.check() == []
    for tid, _zh, _en, _r, conds in FC.TITLES:
        for c in conds:
            q = FC.parse(c)
            if q["kind"] == "secret":
                assert q["alias"] == "Gwen"          # 夹具英雄目录里有（hof_fixtures 的 887）
    for bad in ("x:1", "a:", "f:kills:bronze", "n:weird:3", "own:silver:2", "n:all:x", "cs:"):
        with pytest.raises(ValueError):
            FC.parse(bad)
    with pytest.raises(RuntimeError, match="id collision"):
        A.check_unique(extra={"fame": list(FC.IDS) + ["kills_1000"]})


def test_family_first_is_lowest_threshold_of_tier():
    cat = A.build()
    e = FC.family_first(cat, "kills", A.GLD)
    golds = [x for x in cat.entries if x["family"] == "kills" and x["rarity"] == A.GLD]
    assert e["need"] == min(x["need"] for x in golds)
    assert FC.family_first(cat, "nope", A.GLD) is None


# ---------------------------------------------------------------- 条件求值
def test_conditions_satisfied_unsatisfied_and_progress(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    hof.set_champs(CH.Catalog([{"id": GWEN, "alias": "Gwen", "name": "格温", "roles": ["fighter"]}]))
    e = FC.family_first(hof.cat, "kills", A.GLD)
    grant(hof, counters={e["counter"]: e["need"] - 1})
    ctx = fame.AchCtx.of(hof)
    r = fame.req_rows("hf_shears", ctx)[0]
    assert r == {"kind": "family", "family": "kills", "tier": "gold", "id": e["id"], "zh": e["zh"], "en": e["en"],
                 "got": False, "have": e["need"] - 1, "need": e["need"]}
    assert not fame.is_unlocked("hf_shears", ctx) and fame.is_unlocked("hf_pin", ctx)
    grant(hof, e["id"], counters={e["counter"]: e["need"] + 5})
    ctx = fame.AchCtx.of(hof)
    assert fame.req_rows("hf_shears", ctx)[0]["got"] and fame.is_unlocked("hf_shears", ctx)
    # own:gold:3 + a:fame_hold_7
    assert [x["got"] for x in fame.req_rows("hf_crowned", ctx, ["hf_couture", "hf_cape"])] == [False, False]
    grant(hof, "fame_hold_7")
    ctx = fame.AchCtx.of(hof)
    assert not fame.is_unlocked("hf_crowned", ctx, ["hf_couture", "hf_cape", "hf_pin"])
    assert fame.is_unlocked("hf_crowned", ctx, ["hf_couture", "hf_cape", "hf_runway"])
    # cs:Gwen —— 格温的彩蛋（按 alias 找 cid）
    sec = fame.req_rows("hf_little_seamstress", ctx)[0]
    assert sec["kind"] == "secret" and sec["cid"] == GWEN and sec["zh"] == "格温的彩蛋" and not sec["got"]
    grant(hof, f"cs_secret@{GWEN}")
    assert fame.is_unlocked("hf_little_seamstress", fame.AchCtx.of(hof))
    # n:hidden:15
    hid = sorted(A.HIDDEN_LIST)[:15]
    row = fame.req_rows("hf_secret_keeper", fame.AchCtx.of(hof))[0]
    assert row["kind"] == "count" and row["need"] == 15
    grant(hof, *hid)
    assert fame.req_rows("hf_secret_keeper", fame.AchCtx.of(hof))[0]["got"]


def test_hidden_condition_does_not_leak_name(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    e = hof.cat.get("sp_hexagon")
    assert e["hidden"]
    row = fame.req_rows("hf_hexweave", ctx)[0]
    assert row["kind"] == "hidden" and "id" not in row and not row["got"]
    blob = json.dumps(fame.view({"owned": []}, 0, 0, "2026-12-04", ctx), ensure_ascii=False)
    for s in (e["id"], e["zh"], e["en"], e["dzh"], e["den"]):
        assert s not in blob
    grant(hof, "sp_hexagon")                                   # 触发后揭晓
    row = fame.req_rows("hf_hexweave", fame.AchCtx.of(hof))[0]
    assert row["kind"] == "ach" and row["id"] == "sp_hexagon" and row["got"]


def test_seam_ripper_locked_after_201_upgrade(tmp_path):
    """B.0.2：2.0.1 按塔伤害解锁的 turrets_* 已在迁移时撤销 → hf_seam_ripper（f:turrets:gold）是 locked。"""
    path = str(tmp_path / "hall_of_fame.json")
    HF.old_hof_201(path)
    hof = HallOfFame(path)
    got = set(A.got_of(hof._me()))
    assert not any(a.startswith("turrets_") for a in got)
    v = fame.view({"owned": []}, 2000, 0, "2026-12-04", fame.AchCtx.of(hof))
    row = next(c for c in v["catalog"] if c["id"] == "hf_seam_ripper")
    assert row["unlocked"] is False and row["req"][0]["family"] == "turrets" and row["req"][0]["got"] is False
    hub, _ = mk(tmp_path, hof=hof)
    hub.start()
    assert call(hub, "fame_buy", {"id": "hf_seam_ripper"}) == {"ok": False, "error": "locked"}


# ---------------------------------------------------------------- 接口：fame_view / fame_buy / fame_equip
def test_fame_view_shape_matches_fixture(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    r = call(hub, "fame_view")
    assert r["ok"] is True
    v = r["data"]
    want = fx("fame_view.partial")["data"]
    assert set(v) == set(want) and set(v["counts"]) == set(want["counts"])
    assert set(v["catalog"][0]) == set(want["catalog"][0])
    fam = next(x for c in want["catalog"] for x in c["req"] if x["kind"] == "family")
    mine = next(x for c in v["catalog"] for x in c["req"] if x["kind"] == "family")
    assert set(mine) == set(fam)
    hid_w = next(x for c in want["catalog"] for x in c["req"] if x["kind"] == "hidden")
    hid = next(x for c in v["catalog"] for x in c["req"] if x["kind"] == "hidden")
    assert set(hid) == set(hid_w)
    assert v["counts"] == {"owned": 0, "unlocked": 12, "total": 104} and v["blocked"] == "" and v["status"] is None
    assert [c["id"] for c in v["catalog"]] == list(FC.IDS) and v["balance"] == 1210


def test_buy_errors_and_atomic_write(tmp_path):
    hub, clk = mk(tmp_path)
    hub.start()
    assert call(hub, "fame_buy", {"id": "hf_nope"}) == fx("fame_buy.unknown")
    assert call(hub, "fame_buy", {"id": "hf_shears"}) == fx("fame_buy.locked")
    ok = call(hub, "fame_buy", {"id": "hf_pin"})
    assert ok["ok"] and set(ok["data"]) == set(fx("fame_buy.ok")["data"])
    assert set(ok["data"]["view"]) == set(fx("fame_buy.ok")["data"]["view"])
    assert call(hub, "fame_buy", {"id": "hf_pin"}) == fx("fame_buy.owned")
    # 原子写：重新从磁盘读，扣款 + owned + 流水都在
    disk = json.load(open(tmp_path / "coins.json", encoding="utf-8"))
    assert "hf_pin" in disk["fame"]["owned"] and disk["fame"]["stats"]["bought"] == 1
    buy = [e for e in disk["log"] if e["kind"] == "fame_buy"]
    assert len(buy) == 1 and buy[0]["amount"] == -300 and "大头针" in buy[0]["zh"] and "The Pin" in buy[0]["en"]
    assert balance_log_ok(disk)
    assert "fame_buy_1" in hub.hof._me()["ach"]               # 购买是币事件 → META（fame_buy_1）
    # 余额不够：不能借
    hub.coins.data["balance"] = 120
    r = call(hub, "fame_buy", {"id": "hf_hem"})
    assert r == {"ok": False, "error": "insufficient", "extra": {"need": 180}}
    assert set(r) == set(fx("fame_buy.insufficient")) and "loan_room" not in r["extra"]
    # 有欠款：不能买
    hub.coins.data["balance"] = 5000
    ln = hub.coins.data["loan"]
    ln.update(principal=50, orig=50, since=int(clk()) - 7200, last_charge_day=hub.coins.data["day"])
    assert call(hub, "fame_buy", {"id": "hf_hem"}) == fx("fame_buy.in_debt")
    v = call(hub, "fame_view")["data"]
    assert v["blocked"] == "debt" and v["counts"]["owned"] == 1


def test_equip_and_unequip(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    assert call(hub, "fame_equip", {"id": "hf_pin"}) == fx("fame_equip.not_owned")
    call(hub, "fame_buy", {"id": "hf_pin"})
    r = call(hub, "fame_equip", {"id": "hf_pin"})
    assert set(r["data"]) == set(fx("fame_equip.ok")["data"]) and r["data"]["view"]["equipped"] == "hf_pin"
    assert call(hub, "fame_equip", {"id": ""})["data"]["view"]["equipped"] == ""
    assert json.load(open(tmp_path / "coins.json", encoding="utf-8"))["fame"]["equipped"] == ""


def test_limit_source_title_part(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    assert hub.coins.limit()[1]["titles"] == 0
    hub.coins.data["fame"]["owned"] = ["hf_pin", "hf_hem", "hf_couture", "hf_fleece"]
    lim, parts = hub.coins.limit()
    assert parts["titles"] == 20 * 2 + 60 + 150 and lim == 200 + 250 + parts["achievements"]
    assert fame.owned_tiers(["hf_pin", "hf_couture", "hf_fleece", "hf_nope"]) == (1, 1, 1)


# ---------------------------------------------------------------- resolve（E.11 三条规则）
def test_resolve_rule1_single_owner_active():
    assert fame.resolve({"a": "hf_pin", "b": "hf_hem", "c": ""}, {}, {}) == {"a": "active", "b": "active", "c": "none"}


def test_resolve_rule3_first_collision_all_contested():
    eq = {"a": "hf_shears", "b": "hf_shears", "c": "hf_pin"}
    assert fame.resolve(eq, {}, {}) == {"a": "contested", "b": "contested", "c": "active"}
    assert fame.duelists(fame.resolve(eq, {}, {}), eq) == {"hf_shears": ["a", "b"]}
    # 占有者不在本局 → 无有效占有记录 → 全员 contested
    assert fame.resolve(eq, {"hf_shears": {"pid": "z", "round": 5, "stake": 30}}, {})["a"] == "contested"


def test_resolve_rule2_holder_active_others_lost_or_challenging():
    eq = {"h": "hf_shears", "x": "hf_shears", "y": "hf_shears"}
    holds = {"hf_shears": {"pid": "h", "round": 9, "stake": 30}}
    assert fame.resolve(eq, holds, {}) == {"h": "active", "x": "lost", "y": "lost"}
    duels = {"hf_shears": {"x": {"amount": 60, "rematch": True}}}
    assert fame.resolve(eq, holds, duels) == {"h": "contested", "x": "challenging", "y": "lost"}
    assert fame.duelists(fame.resolve(eq, holds, duels), eq) == {"hf_shears": ["h", "x"]}
    # 占有者卸下称号：剩下的人里没有占有者 → 只剩 1 人 active / ≥ 2 人重新强制单挑
    assert fame.resolve({"h": "", "x": "hf_shears"}, holds, {}) == {"h": "none", "x": "active"}
    assert fame.resolve({"h": "hf_pin", "x": "hf_shears", "y": "hf_shears"}, holds, {})["x"] == "contested"


# ---------------------------------------------------------------- duel_settle
def pl(pid, *, ranks=10, dmg=20000.0, k=5, d=5, a=5, mine=True, me=False, team=100):
    p = PlayerLine(key=pid, name=pid, champion="", champion_id=0, team=team, mine=mine, me=me, win=True,
                   kills=k, deaths=d, assists=a, damage=dmg)
    p.ranks = {"kda": ranks, "dmg": 0, "tank": 0, "farm": 0, "cc": 0, "vision": 0}
    return p


def rep(*players, mode="CLASSIC", early=False):
    r = Report(game_id=7302948811, mode=mode, length=1800, win=True, players=list(players))
    if early:
        r.early_surrender = True
    return r


PID = lambda p: p.key  # noqa: E731


def D(stakes, title="hf_shears", rnd="7302948811"):
    return {"title": title, "round": rnd, "stakes": stakes}


def zero_sum(res):
    fee = sum(ln["fee"] for ln in res["lines"])
    assert sum(ln["delta"] for ln in res["lines"]) == -fee
    net = {ln["pid"]: 0 for ln in res["lines"]}
    for f, t, x in res["pairs"]:
        net[f] -= x
        net[t] += x
    for ln in res["lines"]:
        assert ln["delta"] == net[ln["pid"]] - ln["fee"]


def test_duel_rank_sum_wins_and_fee():
    r = rep(pl("a", ranks=3, me=True), pl("b", ranks=5), pl("e", mine=False, team=200))
    res = fame.duel_settle(D({"a": 30, "b": 30}), r, PID)
    assert res["winner"] == "a" and not res["void"]
    assert res["scores"]["a"][0] == 3 and res["scores"]["b"][0] == 5
    assert res["pairs"] == [["b", "a", 30]]
    lines = {ln["pid"]: ln for ln in res["lines"]}
    assert lines["a"] == {"pid": "a", "stake": 30, "delta": 29, "fee": 1}       # 5% 最少 1
    assert lines["b"] == {"pid": "b", "stake": 30, "delta": -30, "fee": 0}
    assert set(res) == {"title", "round", "winner", "scores", "lines", "pairs", "void"}
    zero_sum(res)


def test_duel_loser_pays_min_of_stakes():
    r = rep(pl("a", ranks=3, me=True), pl("b", ranks=5), pl("c", ranks=8))
    res = fame.duel_settle(D({"a": 40, "b": 300, "c": 10}), r, PID)
    assert res["pairs"] == [["b", "a", 40], ["c", "a", 10]]
    lines = {ln["pid"]: ln for ln in res["lines"]}
    assert lines["a"]["delta"] == 50 - 2 and lines["a"]["fee"] == 2 and lines["b"]["delta"] == -40
    zero_sum(res)


@pytest.mark.parametrize("b_kw, winner", [
    ({"ranks": 3, "dmg": 30000.4}, "b"),                    # 1. 伤害高者
    ({"ranks": 3, "dmg": 20000.0, "k": 9}, "b"),            # 2. 参团率高者
    ({"ranks": 3, "dmg": 20000.0, "d": 2}, "b"),            # 3. 死亡少者
    ({"ranks": 3, "dmg": 20000.0}, "a"),                    # 4. pid 字典序小者
])
def test_duel_four_level_tiebreak(b_kw, winner):
    r = rep(pl("a", ranks=3, me=True), pl("b", **b_kw), pl("t", k=10, a=0))
    res = fame.duel_settle(D({"a": 30, "b": 30}), r, PID)
    assert res["winner"] == winner
    zero_sum(res)


def test_duel_forfeit_and_single_left():
    r = rep(pl("a", ranks=6, me=True), pl("b", ranks=4))
    res = fame.duel_settle(D({"a": 30, "b": 30, "gone": 30}), r, PID)
    assert res["winner"] == "b" and "gone" not in res["scores"]
    assert {ln["pid"]: ln["delta"] for ln in res["lines"]}["gone"] == 0       # 弃权：自己的客户端退还
    one = fame.duel_settle(D({"a": 80, "gone": 80}), r, PID)
    assert one["winner"] == "a" and not one["void"] and one["pairs"] == []
    assert all(ln["delta"] == 0 and ln["fee"] == 0 for ln in one["lines"])
    # 不同小队 / 对面的人也算不在"我方"
    r2 = rep(pl("a", me=True), pl("b", mine=False, team=200))
    assert fame.duel_settle(D({"a": 30, "b": 30}), r2, PID)["pairs"] == []


def test_duel_void_cases():
    r = rep(pl("a", ranks=3, me=True), pl("b", ranks=5))
    for res in (fame.duel_settle(D({"a": 30, "b": 30}), rep(pl("a", me=True), pl("b"), early=True), PID),
                fame.duel_settle(D({"a": 30, "b": 30}), rep(pl("a", me=True), pl("b"), mode="PRACTICETOOL"), PID),
                fame.duel_settle(None, r, PID),
                fame.duel_settle({**D({"a": 30, "b": 30}), "void": True}, r, PID),
                fame.duel_settle(D({"x": 30, "y": 30}), r, PID)):
        assert res["void"] is True and res["winner"] == "" and res["pairs"] == []
        assert all(ln["delta"] == 0 and ln["fee"] == 0 for ln in res["lines"])


def test_duel_zero_stake_participates():
    r = rep(pl("a", ranks=3, me=True), pl("b", ranks=5))
    res = fame.duel_settle(D({"a": 0, "b": 30}), r, PID)
    assert res["winner"] == "a" and res["pairs"] == [] and all(ln["delta"] == 0 for ln in res["lines"])
    res = fame.duel_settle(D({"a": 30, "b": 0}), r, PID)
    assert res["winner"] == "a" and res["pairs"] == []


def test_duel_property_zero_sum_1000():
    rng = random.Random(11)
    for _ in range(1000):
        n = rng.randint(2, 5)
        ps = [pl(f"p{i}", ranks=rng.randint(6, 40), dmg=rng.choice([10000.0, 20000.0, 31000.0]), k=rng.randint(0, 9),
                 d=rng.randint(0, 9), me=i == 0) for i in range(n)]
        stakes = {p.key: rng.choice([0, 10, 30, 60, 80, 150, 300]) for p in ps}
        if rng.random() < 0.2:
            stakes["gone"] = 30
        res = fame.duel_settle(D(stakes), rep(*ps), PID)
        zero_sum(res)
        w = res["winner"]
        for f, t, x in res["pairs"]:
            assert t == w and x == min(stakes[f], stakes[w])
        lines = {ln["pid"]: ln for ln in res["lines"]}
        assert lines[w]["fee"] == coins.bet_fee(sum(x for _f, _t, x in res["pairs"]))


# ---------------------------------------------------------------- 重赛、holds
def test_rematch_cost_doubles_and_caps():
    chain, stake = [], 30
    for _ in range(5):
        stake = fame.rematch_cost("hf_shears", {"pid": "h", "round": 1, "stake": stake})
        chain.append(stake)
    assert chain == [60, 120, 240, 300, 300]
    assert fame.rematch_cost("hf_fleece", {"stake": 150}) == 300
    assert fame.rematch_cost("hf_pin", {"stake": 0}) == 0
    assert fame.auto_stake("hf_couture", 1000) == 80 and fame.auto_stake("hf_couture", 25) == 25
    assert fame.auto_stake("hf_fleece", 1000, enabled=False) == 0 and fame.auto_stake("hf_pin", 0) == 0


def test_holds_merge_by_max_game_id_and_prune():
    h = {}
    assert fame.merge_hold(h, "2026-12-04", "hf_shears", {"pid": "a", "round": "7302948811", "stake": 30})
    assert not fame.merge_hold(h, "2026-12-04", "hf_shears", {"pid": "b", "round": 7302948800, "stake": 60})
    assert fame.merge_hold(h, "2026-12-04", "hf_shears", {"pid": "b", "round": 7302948900, "stake": 60})
    assert h["2026-12-04"]["hf_shears"] == {"pid": "b", "round": 7302948900, "stake": 60}
    assert not fame.merge_hold(h, "2026-12-04", "hf_shears", {"pid": "c", "round": "cs-123", "stake": 1})
    h["2026-12-01"] = {"hf_pin": {"pid": "x", "round": 1, "stake": 0}}
    h["2026-12-03"] = {"hf_pin": {"pid": "x", "round": 1, "stake": 0}}
    assert sorted(fame.prune_holds(h, "2026-12-04")) == ["2026-12-03", "2026-12-04"]


def _duel_round(hub, rnd, title, stakes, scores_rank, me="me"):
    """本机押注 → 结算 → 写回（模拟 P6 的锁定快照）。"""
    ps = [pl(p, ranks=scores_rank[p], me=(p == me)) for p in stakes]
    res = fame.duel_settle(D(stakes, title, rnd), rep(*ps), PID)
    out = fame.apply_result(hub.coins, res, me, hub.coins.day())
    return res, out


def test_duel_coins_holds_stats_and_expiry_after_0700(tmp_path):
    hub, clk = mk(tmp_path)
    hub.start()
    call(hub, "fame_buy", {"id": "hf_pin"})
    call(hub, "fame_equip", {"id": "hf_pin"})
    bal0 = hub.coins.balance
    hub.coins.duel_stake("100", "hf_pin", fame.auto_stake("hf_pin", bal0))
    assert hub.coins.balance == bal0 - 30
    res, out = _duel_round(hub, "100", "hf_pin", {"me": 30, "sona": 30}, {"me": 3, "sona": 9})
    assert res["winner"] == "me" and hub.coins.balance == bal0 + 29
    st = hub.coins.fame_state()
    day = hub.coins.day()
    assert st["holds"][day]["hf_pin"] == {"pid": "me", "round": 100, "stake": 30} and st["escrow"] is None
    assert st["stats"]["won"] == 1 and st["stats"]["hold_days"] == [day]
    rows = [r for r in call(hub, "coins")["data"]["log"] if r.get("round") == "100"]
    assert [r["kind"] for r in rows] == ["duel_settle"] and rows[0]["amount"] == 30 and rows[0]["fee"] == 1
    assert balance_log_ok(hub.coins.data)
    # 跨 07:00：占有只到当天 07:00
    clk.set(at(2026, 12, 5, 7, 1))
    assert hub.coins.day() != day
    assert fame.holds_today(hub.coins.fame_state()["holds"], hub.coins.day()) == {}
    eq = {"me": "hf_pin", "sona": "hf_pin"}
    assert fame.resolve(eq, fame.holds_today(hub.coins.fame_state()["holds"], hub.coins.day()))["me"] == "contested"


def test_duel_void_refunds_and_loss(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    bal0 = hub.coins.balance
    hub.coins.duel_stake("200", "hf_pin", 30)
    res = fame.duel_settle(D({"me": 30, "x": 30}, "hf_pin", "200"), rep(pl("me", me=True), pl("x"), early=True), PID)
    fame.apply_result(hub.coins, res, "me", hub.coins.day())
    assert hub.coins.balance == bal0 and hub.coins.fame_state()["holds"] == {}
    rows = [r for r in call(hub, "coins")["data"]["log"] if r.get("round") == "200"]
    assert [(r["kind"], r["amount"]) for r in rows] == [("duel_refund", 0)]
    hub.coins.duel_stake("201", "hf_pin", 30)
    _duel_round(hub, "201", "hf_pin", {"me": 30, "x": 30}, {"me": 9, "x": 3})
    assert hub.coins.balance == bal0 - 30 and hub.coins.fame_state()["stats"]["lost"] == 1
    rows = [r for r in call(hub, "coins")["data"]["log"] if r.get("round") == "201"]
    assert [(r["kind"], r["amount"]) for r in rows] == [("duel_settle", -30)]
    assert hub.coins.data["today_net"]["duels"] == -30


# ---------------------------------------------------------------- fame_rematch（A.4 #15）
def test_rematch_endpoint(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    call(hub, "fame_buy", {"id": "hf_pin"})
    call(hub, "fame_equip", {"id": "hf_pin"})
    assert call(hub, "fame_rematch", {"title": "hf_pin"}) == fx("fame_rematch.no_duel")
    day = hub.coins.day()
    hub.coins.fame_tx(lambda f: fame.merge_hold(f["holds"], day, "hf_pin", {"pid": "sona", "round": 9, "stake": 30}))
    assert call(hub, "fame_rematch", {"title": "hf_pin"}) == fx("fame_rematch.closed")
    party = {"state": "locked", "round": "300", "me": "me", "view": {"duels": []}}
    hub.party = lambda: party
    assert call(hub, "fame_rematch", {"title": "hf_pin"}) == fx("fame_rematch.locked")
    party["state"] = "open"
    bal = hub.coins.balance
    r = call(hub, "fame_rematch", {"title": "hf_pin"})
    assert r["ok"] and set(r["data"]) == set(fx("fame_rematch.ok")["data"]) and r["data"]["balance"] == bal - 60
    assert hub.coins.fame_state()["escrow"] == {"round": "300", "title": "hf_pin", "amount": 60, "rematch": True}
    party["me"] = "sona"                                                  # 占有者自己不能"重赛"
    assert call(hub, "fame_rematch", {"title": "hf_pin"})["error"] == "no_duel"


def test_rematch_borrow_errors(tmp_path):
    hub, clk = mk(tmp_path)
    hub.start()
    hub.coins.data["fame"].update(owned=["hf_fleece"], equipped="hf_fleece")
    day = hub.coins.day()
    hub.coins.fame_tx(lambda f: fame.merge_hold(f["holds"], day, "hf_fleece", {"pid": "sona", "round": 9, "stake": 150}))
    hub.party = lambda: {"state": "open", "round": "400", "me": "me"}
    hub.coins.data["balance"] = 280
    r = call(hub, "fame_rematch", {"title": "hf_fleece"})
    assert r["error"] == "insufficient" and set(r["extra"]) == set(fx("fame_rematch.insufficient")["extra"])
    assert r["extra"]["need"] == 20
    hub.coins.data["balance"] = 0
    real = hub.coins.limit_source
    hub.coins.limit_source = lambda: ((0, 0, 0), (0, 0, 0))              # 新人额度 200 < 300
    r = call(hub, "fame_rematch", {"title": "hf_fleece", "borrow": True})
    assert r["error"] == "loan_limit" and r["extra"] == {"need": 300, "loan_room": 200}
    hub.coins.limit_source = real
    hub.coins.data["balance"] = 280
    r = call(hub, "fame_rematch", {"title": "hf_fleece", "borrow": True})
    assert r["ok"] and hub.coins.data["loan"]["pending"] == {"round": "400", "amount": 20}
    hub.coins.data["loan"].update(principal=50, orig=50, since=int(clk()) - 7200, last_charge_day=day)
    hub.party = lambda: {"state": "open", "round": "401", "me": "me"}
    hub.coins.data["balance"] = 10
    assert call(hub, "fame_rematch", {"title": "hf_fleece", "borrow": True})["error"] == "in_debt"


# ---------------------------------------------------------------- round 级借款收尾（Amendment 7 / gate P2）
def test_round_level_loan_bets_lose_rematch_win_clean(tmp_path):
    """同一局压注输、重赛借款赢：合计 net > 0 → loan_clean（规则 2），只结算一次。"""
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    setbal(c, 100)
    c.take_stake("r1", "dmg", 50)
    c.duel_stake("r1", "hf_fleece", 200, borrow=True, rematch=True)       # 余额 50 → 借 150
    assert c.data["loan"]["pending"] == {"round": "r1", "amount": 150}
    c.settle_round("r1", {"dmg": -50}, finish=False)
    assert c.data["loan"]["pending"]                                       # 还没收尾
    out = c.settle_duel("r1", 200 - 10, 10)                               # 赢 200，手续费 10
    assert out["loan"]["kind"] == "loan_clean" and out["loan"]["repay"] == 150 and out["loan"]["fee"] == 1
    assert c.data["loan"]["pending"] is None and c.data["loan"]["principal"] == 0
    assert c.data["balance"] == 0 + 200 + 190 - 151
    assert [e["kind"] for e in c.data["log"]].count("loan_clean") == 1
    assert c.data["loan"]["stats"]["comeback"] == 0                       # net 140 < 5 × 150
    assert balance_log_ok(c.data)
    rows = coins.display_rows(c.data["log"])
    assert [r["kind"] for r in rows if r.get("round") == "r1"] == ["bet_settle", "duel_settle", "loan_clean"]


def test_round_level_loan_combined_net_not_positive_becomes_debt(tmp_path):
    """压注赢 20、重赛借款输 → 合计 net ≤ 0 → 规则 3（欠款），不会因压注那部分先赢就 loan_clean。"""
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    setbal(c, 60)
    c.take_stake("r2", "dmg", 50)
    c.duel_stake("r2", "hf_pin", 60, borrow=True, rematch=True)           # 借 50
    c.settle_round("r2", {"dmg": 20}, {"dmg": 1}, finish=False)
    out = c.settle_duel("r2", -60, 0)
    assert out["loan"]["kind"] == "loan_repay" and out["loan"]["fee"] == 0       # 合计 net = −40：back 70 先还本金 50
    assert "loan_clean" not in [e["kind"] for e in c.data["log"]] and c.data["loan"]["principal"] == 0
    assert balance_log_ok(c.data)


def test_round_level_loan_debt_and_comeback(tmp_path):
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    setbal(c, 0)
    c.duel_stake("r3", "hf_pin", 60, borrow=True, rematch=True)
    c.take_stake("r3", "dmg", 10, borrow=True)                            # 同一笔 pending：70
    assert c.data["loan"]["pending"] == {"round": "r3", "amount": 70} and c.data["loan"]["stats"]["loans"] == 1
    c.settle_round("r3", {"dmg": -10}, finish=False)
    out = c.settle_duel("r3", -60)
    assert out["loan"]["kind"] == "loan_debt" and c.data["loan"]["principal"] == 70 and c.data["balance"] == 0
    # comeback：借款那一局（压注 + 单挑）净赢 ≥ 5 × 借款额
    d = coins.Coins(str(tmp_path / "d.json"), clock=Clock(at(2026, 12, 4, 12)))
    d.welcome()
    setbal(d, 0)
    d.duel_stake("r4", "hf_pin", 30, borrow=True)
    d.take_stake("r4", "both", 10, borrow=True)
    d.settle_round("r4", {"both": 20}, {"both": 1}, finish=False)
    d.settle_duel("r4", 180, 0, finish=False)                             # 净 200 ≥ 5 × 40
    assert d.data["loan"]["stats"]["comeback"] == 0
    res = d.finish_round("r4")
    assert res["kind"] == "loan_clean" and d.data["loan"]["stats"]["comeback"] == 1


def test_round_level_void_both_parts(tmp_path):
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    setbal(c, 20)
    c.take_stake("r5", "dmg", 20)
    c.duel_stake("r5", "hf_pin", 30, borrow=True)
    c.settle_round("r5", None, finish=False)
    out = c.settle_duel("r5", 0, void=True)
    assert out["loan"]["kind"] == "loan_void" and c.data["balance"] == 20 and c.data["loan"]["principal"] == 0
    # 换 round 的兜底：旧 round 的单挑注也整笔退还、借款注销
    c.duel_stake("r6", "hf_pin", 30, borrow=True)
    c.take_stake("r7", "dmg", 10)
    assert c.data["fame"]["escrow"] is None and c.data["loan"]["pending"] is None and c.data["balance"] == 10
    assert balance_log_ok(c.data)


# ---------------------------------------------------------------- gate P5 的 P6 条件 1–4
def test_flavor_wired_for_every_title(tmp_path):
    from seamstress import fame_flavor
    assert set(FC.FLAVOR) == set(FC.IDS) and FC.FLAVOR is fame_flavor.FLAVOR
    for tid in FC.IDS:
        zh, en = FC.flavor(tid)
        assert isinstance(zh, str) and isinstance(en, str) and zh.strip() and en.strip(), tid
        assert len(zh) <= 24 and len(en) <= 60, tid
    # 与 Planner 定稿逐字一致（设计目录在时）
    src = "/mnt/project-files/seamstress-design/v2-party/fame_flavor.json"
    if os.path.exists(src):
        with open(src, encoding="utf-8") as f:
            want = json.load(f)
        assert {k: (v["zh"], v["en"]) for k, v in want.items()} == FC.FLAVOR
    hub, _ = mk(tmp_path)
    cards = hub.fame_view()["catalog"]
    assert len(cards) == 104 and all(c["flavor_zh"].strip() and c["flavor_en"].strip() for c in cards)


def test_bookmaker_named_kaipanren():
    assert FC.get("hf_bookmaker")["zh"] == "开盘人" and FC.get("hf_bookmaker")["en"] == "The Bookmaker"
    assert "暂定" not in (FC.__doc__ or "") and "大庄家" not in (FC.__doc__ or "")


def test_duel_kp_uses_d3_rounding_and_cap():
    from seamstress import postgame
    # 队伍 300 杀：a 参团 201/300 = 0.6700，b 200/300 = 0.6667；2 位小数都是 0.67 → 比到死亡这一级，b 死得少赢
    # （旧实现保留 4 位，会在参团率这一级判 a 赢）
    a = pl("a", ranks=3, dmg=20000.0, k=0, a=201, d=5, me=True)
    b = pl("b", ranks=3, dmg=20000.0, k=0, a=200, d=4)
    filler = pl("t", ranks=9, k=300, a=0)
    assert postgame.kp_of(a, 300) == postgame.kp_of(b, 300) == 0.67
    res = fame.duel_settle(D({"a": 30, "b": 30}), rep(a, b, filler), PID)
    assert res["scores"]["a"][2] == res["scores"]["b"][2] == 0.67 and res["winner"] == "b"
    # kp 封顶 1（击杀 + 助攻超过队伍击杀）
    c, d = pl("c", ranks=1, k=1, a=9, me=True), pl("d", ranks=9, k=1, a=0)
    res = fame.duel_settle(D({"c": 30, "d": 30}), rep(c, d), PID)
    assert res["scores"]["c"][2] == 1.0


def test_hold_stake_only_counts_present_duelists(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    r = rep(pl("me", ranks=3, me=True), pl("b", ranks=5))
    res = fame.duel_settle(D({"me": 30, "b": 30, "gone": 240}, rnd="901"), r, PID)
    assert "gone" not in res["scores"]
    day = hub.coins.day()
    fame.apply_result(hub.coins, res, "me", day)
    h = fame.holds_today(hub.coins.fame_state()["holds"], day)["hf_shears"]
    assert h["stake"] == 30 and fame.rematch_cost("hf_shears", h) == 60
