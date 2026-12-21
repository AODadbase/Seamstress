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
    """名人堂分层（REGROUP.md）：105 个，黑铁 45 / 铂金 33 / 钻石 18 / 宗师 9；只有 3 个免费黑铁没有条件，其余都要先达成再买。"""
    assert len(FC.TITLES) == len(FC.IDS) == len(set(FC.IDS)) == coins.FAME_TOTAL == 105
    by = {r: [t for t in FC.TITLES if t[3] == r] for r in FC.FAME_TIERS}
    assert [len(by[r]) for r in FC.FAME_TIERS] == [45, 33, 18, 9]
    starters = [t[0] for t in FC.TITLES if not t[4]]
    assert starters == list(FC.FREE) == ["hf_thimble", "hf_basting", "hf_spool"]
    assert all(FC.tier(t) == FC.T3 and FC.get(t)["free"] for t in starters)
    assert FC.get("hf_knot")["req"] and not FC.get("hf_knot")["free"]          # 战友改成付费（组排一档）
    for tid in FC.IDS:
        e = FC.get(tid)
        assert tid.startswith("hf_") and e["price"] == {"T3": 300, "T2": 900, "T1": 2400, "T0": 4800}[e["tier"]]
        assert e["duel_base"] == {"T3": 30, "T2": 90, "T1": 150, "T0": 240}[e["tier"]]
        if e["tier"] == FC.T2:
            assert len(e["req"]) >= 2, tid                                    # 铂金 2–3 个成就
    assert FC.REMATCH_CAP == coins.MAX_STAKE == 300
    # 老称号的 E.10 三档（贷款额度、横幅特效还读它）不变：升档的 4 个保持原值，乱斗之王按档位推出棱彩
    assert [FC.rarity(t) for t in ("hf_loom", "hf_couture", "hf_dragon_robe", "hf_baron_mantle", "hf_aram_king")] == \
        [A.SIL, A.GLD, A.GLD, A.GLD, A.PRM]
    assert FC.check() == []


def test_price_may_float_within_tier_but_not_cross(monkeypatch):
    """档内可以浮动，越过相邻档的基准价 → import 自检报错。"""
    monkeypatch.setattr(FC, "PRICE_OF", {"hf_cape": 1200})
    FC._self_check()
    monkeypatch.setattr(FC, "PRICE_OF", {"hf_cape": 2400})
    with pytest.raises(RuntimeError):
        FC._self_check()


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
    golds = [x for x in cat.entries if x["family"] == "kills" and x["rarity0"] == A.GLD]   # 按原档位（主线 3 ①）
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
    assert not fame.is_unlocked("hf_shears", ctx) and not fame.is_unlocked("hf_pin", ctx)
    grant(hof, "wkill_50")                                     # 斥候：排眼新手
    assert fame.is_unlocked("hf_pin", fame.AchCtx.of(hof))
    grant(hof, e["id"], counters={e["counter"]: e["need"] + 5})
    ctx = fame.AchCtx.of(hof)
    assert fame.req_rows("hf_shears", ctx)[0]["got"] and fame.is_unlocked("hf_shears", ctx)
    # a:fame_hold_7 + own:T2:3（铂金或更高档）+ a:fame_duel_10
    assert [x["got"] for x in fame.req_rows("hf_crowned", ctx, ["hf_couture", "hf_cape"])] == [False, False, False]
    grant(hof, "fame_hold_7", "fame_duel_10")
    ctx = fame.AchCtx.of(hof)
    assert not fame.is_unlocked("hf_crowned", ctx, ["hf_couture", "hf_cape", "hf_pin"])       # 黑铁不算
    assert fame.is_unlocked("hf_crowned", ctx, ["hf_couture", "hf_cape", "hf_runway"])        # 钻石 + 铂金 ×2
    # cs:Gwen —— 格温的彩蛋（按 alias 找 cid）
    sec = fame.req_rows("hf_little_seamstress", ctx)[0]
    assert sec["kind"] == "secret" and sec["cid"] == GWEN and sec["zh"] == "格温的彩蛋" and not sec["got"]
    grant(hof, f"cs_secret@{GWEN}")
    assert not fame.is_unlocked("hf_little_seamstress", fame.AchCtx.of(hof))   # 宗师：还要彩蛋猎人 5
    grant(hof, "cm_secret_5")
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
    assert v["counts"] == {"owned": 1, "unlocked": 1, "total": 105} and v["blocked"] == "" and v["status"] is None
    assert [c["id"] for c in v["catalog"]] == list(FC.IDS) and v["balance"] == 1210
    first = v["catalog"][0]                                    # 峡谷新兵：装上就有，免费、不能买
    assert first["owned"] and first["free"] and first["tier"] == "T3" and first["req"][0]["kind"] == "free"


def test_buy_errors_and_atomic_write(tmp_path):
    hub, clk = mk(tmp_path)
    hub.start()
    grant(hub.hof, "wkill_50", "taken_100k")                   # 斥候、守线人的条件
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
    assert len(buy) == 1 and buy[0]["amount"] == -300 and "斥候" in buy[0]["zh"] and "The Scout" in buy[0]["en"]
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
    assert v["blocked"] == "debt" and v["counts"]["owned"] == 2              # 斥候 + 免费的峡谷新兵


def test_equip_and_unequip(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    grant(hub.hof, "wkill_50")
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
    assert fame.auto_stake("hf_cape", 1000) == 90 and fame.auto_stake("hf_cape", 25) == 25
    assert fame.auto_stake("hf_couture", 1000) == 150 and fame.auto_stake("hf_aram_king", 1000) == 240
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
    grant(hub.hof, "wkill_50")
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
def test_titles_have_names_only(tmp_path):
    """WS4：称号只有名字（中 / 英），一句话描述已整体删除；名字两种语言各自不重复。"""
    assert not hasattr(FC, "FLAVOR") and not hasattr(FC, "flavor")
    zh = [FC.get(t)["zh"] for t in FC.IDS]
    en = [FC.get(t)["en"] for t in FC.IDS]
    assert len(set(zh)) == len(set(en)) == 105
    assert all(z.strip() and len(z) <= 6 for z in zh) and all(e.strip() and len(e) <= 22 for e in en)
    hub, _ = mk(tmp_path)
    cards = hub.fame_view()["catalog"]
    assert len(cards) == 105 and not any(k.startswith("flavor") for c in cards for k in c)


def test_bookmaker_named_the_house():
    assert FC.get("hf_bookmaker")["zh"] == "庄家" and FC.get("hf_bookmaker")["en"] == "The House"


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


# ---------------------------------------------------------------- 免费黑铁与存档迁移（名人堂分层）
def test_free_titles_install_tutorial_first_game(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    f = hub.coins.fame_state()
    assert f["owned"] == [FC.FREE_INSTALL] and f["v"] == 2               # 装上就有；新用户也写迁移版本
    assert hub.coins.limit()[1]["titles"] == 0                           # 发的不算贷款额度
    assert call(hub, "fame_buy", {"id": FC.FREE_TUTORIAL}) == fx("fame_buy.locked")   # 免费称号不卖
    hub.general = {"player_confirmed": True}                             # 跳过教程：确认过播放器也不给（迁移之后）
    assert hub.free_titles() == []
    hub.general = {"onboard_v": 1}                                       # 走完教程（含「再看一遍」走完）
    assert hub.free_titles() == [FC.FREE_TUTORIAL]
    grant(hub.hof, counters={"games": 1})                                # 记录到第 1 局
    assert hub.free_titles() == [FC.FREE_FIRST_GAME] and hub.free_titles() == []
    assert "fame_buy_1" not in (hub.hof._me().get("ach") or {})          # 发的不算"拥有 1 个称号"（没买过）


def test_migration_keeps_owned_and_gives_tutorial_to_confirmed_players(tmp_path):
    """老存档（三档时代，fame 没有 v）：已拥有的一律保留，不退币也不补差价；确认过播放器的老用户直接发新锐。"""
    hub, clk = mk(tmp_path)
    hub.coins.welcome()
    hub.coins.data["fame"]["owned"] = ["hf_knot", "hf_seamstress"]      # 战友（现在要买）、终裁之剪（宗师降钻石）
    hub.coins.data["fame"]["equipped"] = "hf_seamstress"
    hub.coins._save()
    bal = hub.coins.balance
    hub2 = CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=clk), hub.hof, str(tmp_path / "friends.json"))
    hub2.general = {"player_confirmed": True}
    hub2.start()
    f = hub2.coins.fame_state()
    assert f["owned"][:2] == ["hf_knot", "hf_seamstress"] and f["equipped"] == "hf_seamstress"
    assert set(f["owned"]) == {"hf_knot", "hf_seamstress", FC.FREE_INSTALL, FC.FREE_TUTORIAL} and f["v"] == 2
    assert not [e for e in hub2.coins.data["log"] if e["kind"] in ("fame_refund", "refund") and e["amount"] > 0]
    assert hub2.coins.balance >= bal                                     # 只多了今日开张，没有退币
    assert hub2.coins.limit()[1]["titles"] == 20 + 150                   # 买过的照算额度（E.10 档位：战友白银、终裁之剪棱彩）


def test_tutorial_title_via_settings_save_like_the_wizard(tmp_path, monkeypatch):
    """向导走完时 index.html 调 settings_save {general: {player_confirmed, language, onboard_v}}（新手教程线程 PR #50）；
    跳过只写 player_confirmed。走同一个 App._save_settings 路径：走完 → 新锐，跳过 → 没有。"""
    import types
    from seamstress import config as config_mod
    from seamstress.app import App
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    a = App.__new__(App)
    a.cfg, a.libs = config_mod.load(os.path.join(root, "config.toml")), {}
    a.engine = types.SimpleNamespace(current_id=None, _music_path=lambda m: "", play=lambda *x, **k: None)
    a.overlay = types.SimpleNamespace(in_game=False, apply_clickthrough=lambda: None)
    hub, _ = mk(tmp_path)
    hub.general = a.cfg.general
    a.coinhub = hub
    hub.start()                                                   # 新装：迁移时还没确认播放器 → 只有峡谷新兵
    assert envelope(a.api, "settings_save", {"general": {"player_confirmed": True, "language": "zh"}})["ok"]   # 跳过
    assert FC.FREE_TUTORIAL not in hub.coins.fame_state()["owned"]
    assert envelope(a.api, "settings_save", {"general": {"player_confirmed": True, "language": "zh", "onboard_v": 1}})["ok"]
    assert FC.FREE_TUTORIAL in hub.coins.fame_state()["owned"]


@pytest.mark.parametrize("state", ["plain", "debt", "duel_escrow", "equipped_moved", "equipped_renamed"])
def test_migration_old_three_tier_saves(tmp_path, state):
    """PM 正式审 a：老三档存档在各种状态下升级（fame.v 1 → 2）：已拥有 / 已装备的不丢，不退不补，余额和欠款不变；
    重复加载不重复发新锐；升档 / 改名的称号 id 不变照常装备。"""
    hub, clk = mk(tmp_path)
    hub.coins.welcome()
    f = hub.coins.data["fame"]
    f["owned"] = ["hf_pin", "hf_couture", "hf_grandmaster", "hf_basting"]    # 新锐以前花钱买过
    f["equipped"] = {"equipped_moved": "hf_couture", "equipped_renamed": "hf_grandmaster"}.get(state, "hf_pin")
    f.pop("v", None)
    if state == "debt":
        hub.coins.data["loan"].update(principal=80, orig=80, since=int(clk()) - 3600, last_charge_day=hub.coins.data["day"])
    hub.coins._save()
    if state == "duel_escrow":
        hub.coins.duel_stake("77", "hf_pin", 30)
    before = json.load(open(tmp_path / "coins.json", encoding="utf-8"))
    for _ in range(2):                                                   # 升级后启动两次
        h = CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=clk), hub.hof, str(tmp_path / "friends.json"))
        h.general = {"player_confirmed": True}
        h.start()
    after = json.load(open(tmp_path / "coins.json", encoding="utf-8"))
    fa = after["fame"]
    assert fa["v"] == 2 and fa["equipped"] == before["fame"]["equipped"]
    assert fa["owned"][:4] == before["fame"]["owned"] and len(fa["owned"]) == len(set(fa["owned"])) == 5   # + 峡谷新兵
    assert fa.get("gifts") == [FC.FREE_INSTALL]                         # 新锐是买的，不算发的，也不重复发
    assert after["loan"]["principal"] <= before["loan"]["principal"] and fa.get("escrow") == before["fame"].get("escrow")   # 只有开张收入的自动还款
    gained = after["balance"] - before["balance"]
    assert 0 <= gained <= 20 and not [e for e in after["log"] if "refund" in e["kind"]]     # 只有今日开张，没退没补
    assert FC.get("hf_grandmaster")["zh"] == "百相" and FC.tier("hf_couture") == FC.T1


def test_star_titles_unlocked_with_final_conditions(tmp_path):
    """2026-12-19：成就线 ④a 的新成就到位，★ 称号换成最终条件后不再锁住（PENDING 清空）。"""
    assert FC.PENDING == frozenset()
    assert not any(FC.get(t)["pending"] for t in FC.IDS)
    req = {t: FC.get(t)["req"] for t in ("hf_dragon_robe", "hf_quartet", "hf_baron_crown", "hf_sharkskin", "hf_aram_king")}
    assert "any(a:hx_elder_heist|a:sp_double_elder)" in req["hf_dragon_robe"]
    assert "any(a:hx_double_quadra|a:sp_quadra_deathless)" in req["hf_quartet"] and "a:quadras_20" in req["hf_quartet"]
    assert "any(a:hx_solo_baron|a:hx_double_baron)" in req["hf_baron_crown"]
    assert "any(a:loan_comeback_3|a:coin_round_1k)" in req["hf_sharkskin"]
    assert req["hf_aram_king"] == ("a:aram_mvp_10", "a:aram_ka_40", "a:hx_aram_pacifist")


# ---------------------------------------------------------------- 称号详情页「解锁路线」（fame_route）
def _strings(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _strings(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from _strings(v)
    elif isinstance(o, str):
        yield o


def _lines(r):
    for c in r["cols"]:
        for x in (c["of"] if c["kind"] == "any" else [c]):
            if x["kind"] == "line":
                yield x


@pytest.mark.parametrize("state", ["fresh", "all_visible_got"])
def test_route_never_leaks_unreached_hidden(tmp_path, state):
    hof = HallOfFame(str(tmp_path / "h.json"))
    hof.set_champs(CH.Catalog([{"id": GWEN, "alias": "Gwen", "name": "格温", "roles": ["fighter"]}]))
    grant(hof)
    if state == "all_visible_got":                     # 看得见的全拿到、计数器拉满：往上一档也不能露出隐藏档
        vis = [e for e in hof.cat.entries if not e.get("hidden") and not e.get("template")]
        grant(hof, *[e["id"] for e in vis], counters={e["counter"]: 10 ** 6 for e in vis if e.get("counter")})
    ctx = fame.AchCtx.of(hof)
    hid = [e for e in hof.cat.entries if A.is_hidden(e["id"]) and e["id"] not in ctx.got]
    assert len(hid) >= len(A.HIDDEN_LIST)
    fams = {}
    for e in hof.cat.entries:
        fams.setdefault(e.get("family"), []).append(A.is_hidden(e["id"]))
    only_hidden = {f for f, hs in fams.items() if f and all(hs)}
    exact = {e["id"] for e in hid} | {e["zh"] for e in hid} | {e["en"] for e in hid} | only_hidden
    long_ = {s for e in hid for s in (e.get("dzh"), e.get("den")) if s}
    for tid in FC.IDS:
        r = fame.route(tid, ctx)
        ss = set(_strings(r))
        assert not (ss & exact), (tid, sorted(ss & exact)[:5])
        blob = json.dumps(r, ensure_ascii=False)
        assert not [s for s in long_ if s in blob], tid
        for ln in _lines(r):
            for n in [ln["target"], *ln["steps"]]:
                assert not (n["hidden"] and not n["got"]), (tid, n["id"])


def test_route_line_steps_same_counter_strictly_increasing(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    n_steps = 0
    for tid in FC.IDS:
        for ln in _lines(fame.route(tid, ctx)):
            t = hof.cat.get(ln["target"]["id"])
            nodes = [hof.cat.get(s["id"]) for s in ln["steps"]] + [t]
            assert all(x["family"] == t["family"] and x.get("counter") == t.get("counter") for x in nodes), tid
            needs = [x["need"] for x in nodes]
            assert all(a < b for a, b in zip(needs, needs[1:])), (tid, needs)
            ups = [u["need"] for u in ln["up"]]
            assert all(t["need"] < u for u in ups) and ups == sorted(ups), (tid, ups)
            assert all(x["id"] != tid for u in ln["up"] for x in u["titles"]), tid
            n_steps += len(ln["steps"])
    assert n_steps > 50
    # 百次 MVP：第一次 MVP 在最底下，目标在最顶上
    mvp = next(ln for ln in _lines(fame.route("hf_hexweave", ctx)) if ln["target"]["id"] == "mvp_100")
    assert mvp["steps"][0]["id"] == "mvp_1" and not mvp["got"]


def test_route_same_family_drawn_once(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    grant(hof, "loan_comeback", "loan_comeback_3")     # 揭晓后：同族两条件 → 线只画一次
    ctx = fame.AchCtx.of(hof)
    cols = fame.route("hf_sharkskin", ctx)["cols"]
    assert cols[0]["kind"] == "line" and cols[0]["target"]["id"] == "loan_comeback"
    grp = cols[2]
    assert grp["kind"] == "any" and grp["got"]
    lc3 = grp["of"][0]
    assert lc3["kind"] == "line" and lc3["target"]["id"] == "loan_comeback_3" and lc3["steps"] == []
    assert all(x["id"] != "hf_sharkskin" for u in cols[0]["up"] for x in u["titles"])   # 往上一档是自己的条件：不列自己
    assert fame._users_of(hof.cat)["loan_comeback_3"] == ["hf_sharkskin"] and cols[0]["up"] == []


def test_route_champion_family_chain_stays_per_champion(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    hof.set_champs(CH.Catalog([{"id": i, "alias": f"C{i}", "name": f"英雄{i}", "roles": ["fighter"]} for i in (1, 2, 3)]))
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    e = hof.cat.get("champ_games@2")
    ln = fame._line(e, ctx, set(), "hf_x")
    ids = [x["id"] for x in ln["steps"]] + [ln["target"]["id"]] + [u["id"] for u in ln["up"]]
    assert ids and all(i.endswith("@2") for i in ids), ids
    assert [x["id"] for x in ln["steps"]] == ["champ_games_10@2"]


def test_route_any_group_lists_known_options(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    grant(hof)
    cols = fame.route("hf_quartet", fame.AchCtx.of(hof))["cols"]
    grp = cols[0]
    assert grp["kind"] == "any" and not grp["got"]
    assert grp["of"][0] == {"kind": "sealed", "got": False}           # 双四杀（隐藏）没达成：只给封缄
    assert grp["of"][1]["kind"] == "line" and grp["of"][1]["target"]["id"] == "sp_quadra_deathless"   # 四杀零死点得进去
    grant(hof, "sp_quadra_deathless")
    assert fame.route("hf_quartet", fame.AchCtx.of(hof))["cols"][0]["got"]
    quad = cols[1]
    assert quad["target"]["id"] == "quadras_20" and quad["steps"][0]["id"] == "quadras_1"


def test_route_free_and_lineless_columns(tmp_path, monkeypatch):
    hof = HallOfFame(str(tmp_path / "h.json"))
    hof.set_champs(CH.Catalog([{"id": GWEN, "alias": "Gwen", "name": "格温", "roles": ["fighter"]}]))
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    assert fame.route("hf_thimble", ctx)["cols"] == fame.req_rows("hf_thimble", ctx)
    assert [c["kind"] for c in fame.route("hf_prism_thread", ctx)["cols"]][:2] == ["count", "count"]
    assert fame.route("hf_crowned", ctx, ["hf_couture"])["cols"][1]["kind"] == "own"
    sec = fame.route("hf_little_seamstress", ctx)["cols"][0]
    assert sec["kind"] == "secret" and sec["cid"] == GWEN
    grant(hof, "quadras_20", "triples_50", "sp_quadra_deathless")      # 条件全满足的称号临时设成「条件待开放」
    ctx = fame.AchCtx.of(hof)
    assert fame.is_unlocked("hf_quartet", ctx)
    t = FC.BY_ID["hf_quartet"]
    monkeypatch.setitem(FC.BY_ID, "hf_quartet", dict(t, pending=True))
    cols = fame.route("hf_quartet", ctx)["cols"]
    assert cols[-1]["kind"] == "pending" and not cols[-1]["got"] and len(cols) == len(t["req"]) + 1
    assert not fame.is_unlocked("hf_quartet", ctx) and [c["got"] for c in cols] == [r["got"] for r in fame.req_rows("hf_quartet", ctx)]


def test_route_reverse_lookup_covers_family_conditions(tmp_path):
    hof = HallOfFame(str(tmp_path / "h.json"))
    e = FC.family_first(hof.cat, "kills", A.GLD)
    assert "hf_shears" in fame._users_of(hof.cat)[e["id"]]                 # f:kills:gold 也算进反查
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    ups = [u for tid in FC.IDS for ln in _lines(fame.route(tid, ctx)) for u in ln["up"]]
    assert any(x["id"] == "hf_couture" for u in ups for x in u["titles"])


def test_fame_route_api(tmp_path):
    hub, _ = mk(tmp_path)
    grant(hub.hof)
    r = call(hub, "fame_route", {"id": "hf_quartet"})
    assert r["ok"] and r["data"]["id"] == "hf_quartet" and r["data"]["cols"][0]["kind"] == "any"
    bad = call(hub, "fame_route", {"id": "hf_nope"})
    assert not bad["ok"] and bad["error"] == "unknown"


ROUTE_SEED, ROUTE_SAVES = 20261221, int(os.environ.get("ROUTE_SAVES", 2000))


def test_route_random_saves_no_leak_and_matches_unlock(tmp_path):
    """L3 随机暴力：2,000 份随机存档（固定种子）。不变量：
    ① 没达成的隐藏成就的 id / 中英名 / 描述 / 只含隐藏档的族名都不出现；
    ② 每列的 got 和 req_rows 同一行一致（任一组逐项一致）；
    ③ 路线图「全部达成」⇔ 可购买（免费称号 ⇔ 已发到）；
    ④ 同一存档算两次结果相同。"""
    hof = HallOfFame(str(tmp_path / "h.json"))
    hof.set_champs(CH.Catalog([{"id": GWEN, "alias": "Gwen", "name": "格温", "roles": ["fighter"]}]))
    grant(hof)
    st = me_st(hof)
    ents = list(hof.cat.entries)
    counters = sorted({e["counter"] for e in ents if e.get("counter")})
    fams = {}
    for e in ents:
        fams.setdefault(e.get("family"), []).append(A.is_hidden(e["id"]))
    only_hidden = {f for f, hs in fams.items() if f and all(hs)}
    hidden = [e for e in ents if A.is_hidden(e["id"])]
    rnd = random.Random(ROUTE_SEED)
    seen = {"sealed": 0, "line": 0, "any": 0, "all_got": 0, "hidden_revealed": 0}
    for _ in range(ROUTE_SAVES):
        p = rnd.choice((0.0, 0.05, 0.3, 0.7, 0.95, 1.0))
        st["ach"] = {e["id"]: {"t": 1, "game": 0} for e in ents if rnd.random() < p}
        st["counters"] = {c: rnd.choice((0, 1, rnd.randint(0, 50), rnd.randint(0, 5000))) for c in counters if rnd.random() < 0.8}
        owned = [t for t in FC.IDS if rnd.random() < p]
        ctx = fame.AchCtx.of(hof)
        sealed = [e for e in hidden if e["id"] not in ctx.got]
        # 揭晓过的成就，它的族名可以出现（族名常和该族第一档的 id 同名，如 loan_comeback）
        shown = {e.get("family") for e in ents if e["id"] in ctx.got or not A.is_hidden(e["id"])}
        exact = ({e["id"] for e in sealed} | {e["zh"] for e in sealed} | {e["en"] for e in sealed} | only_hidden) - shown
        open_txt = "\x00".join(x for e in ents if e["id"] in ctx.got or not A.is_hidden(e["id"])
                               for x in (e.get("dzh"), e.get("den")) if x)
        long_ = [s for e in sealed for s in (e.get("dzh"), e.get("den")) if s and s not in open_txt]   # 被揭晓档的描述包含的不算
        blobs = []
        for tid in FC.IDS:
            r = fame.route(tid, ctx, owned)
            assert r == fame.route(tid, ctx, owned)
            ss = set(_strings(r))
            assert not (ss & exact), (tid, sorted(ss & exact)[:5])
            blobs.append("\x00".join(ss))
            rows = fame.req_rows(tid, ctx, owned)
            assert [c["got"] for c in r["cols"]] == [x["got"] for x in rows], tid
            for c, x in zip(r["cols"], rows):
                seen[c["kind"]] = seen.get(c["kind"], 0) + 1
                if c["kind"] == "any":
                    assert [o["got"] for o in c["of"]] == [o["got"] for o in x["of"]], tid
                for ln in ([c] if c["kind"] == "line" else [o for o in c.get("of", []) if o["kind"] == "line"]):
                    if ln["target"]["hidden"]:
                        seen["hidden_revealed"] += 1
                    t = hof.cat.get(ln["target"]["id"])
                    gaps = [x["need"] for x in fame._chain(hof.cat, t) if x["need"] > t["need"] and A.is_hidden(x["id"]) and x["id"] not in ctx.got]
                    assert not gaps or all(u["need"] < min(gaps) for u in ln["up"]), (tid, t["id"])   # 往上走到没揭晓的隐藏档就停
            all_got = all(c["got"] for c in r["cols"])
            seen["all_got"] += all_got
            want = tid in owned if FC.BY_ID[tid]["free"] else fame.is_unlocked(tid, ctx, owned)
            assert all_got == want, tid
        blob = "\x01".join(blobs)
        assert not [s for s in long_ if s in blob]
    # 随机存档真的覆盖到了各种情形
    assert min(seen["sealed"], seen["line"], seen["any"], seen["all_got"], seen["hidden_revealed"]) > 100, seen


def test_route_line_drops_steps_when_thresholds_not_increasing(tmp_path, monkeypatch):
    hof = HallOfFame(str(tmp_path / "h.json"))
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    t = hof.cat.get("quadras_20")
    q1 = hof.cat.get("quadras_1")
    twin = dict(q1, id="quadras_1b")                   # 同门槛的两档（目录里目前没有，防御用）
    monkeypatch.setattr(fame, "_chain", lambda cat, e: [q1, twin, t])
    ln = fame._line(t, ctx, set(), "hf_quartet")
    assert ln["kind"] == "line" and ln["steps"] == [] and ln["target"]["id"] == "quadras_20"
    monkeypatch.setattr(fame, "_chain", lambda cat, e: [q1, t])
    assert [x["id"] for x in fame._line(t, ctx, set(), "hf_quartet")["steps"]] == ["quadras_1"]


def test_route_up_stops_at_unrevealed_hidden_tier(tmp_path, monkeypatch):
    hof = HallOfFame(str(tmp_path / "h.json"))
    grant(hof)
    ctx = fame.AchCtx.of(hof)
    q1, q20 = hof.cat.get("quadras_1"), hof.cat.get("quadras_20")
    sec = dict(hof.cat.get(sorted(A.HIDDEN_LIST)[0]), need=10)   # 中间插一档没揭晓的隐藏档（目录里目前没有，防御用）
    monkeypatch.setattr(fame, "_chain", lambda cat, e: [q1, sec, q20])
    assert fame._line(q1, ctx, set(), "hf_x")["up"] == []
    monkeypatch.setattr(fame, "_chain", lambda cat, e: [q1, q20])
    assert [u["id"] for u in fame._line(q1, ctx, set(), "hf_x")["up"]] == ["quadras_20"]


# ---------------- 详情页解锁路线的不变量（PM 复审 r2 / r3：截图里出现「上层达成、下层没达成」「7 / 7 还没达成」）
def _walk(cols):
    for c in cols:
        if c["kind"] == "any":
            yield from _walk(c["of"])
        else:
            yield c


def _messy_ctx(seed):
    """故意不自洽的存档：成就随机发、计数器随机给，互不相干。"""
    cat = A.build()
    ents = [e for e in cat.entries if not e.get("template")]
    rnd = random.Random(seed)
    counters = sorted({e["counter"] for e in ents if e.get("counter")})
    st = {"ach": {e["id"]: {"t": 1, "game": 0} for e in ents if rnd.random() < .3},
          "counters": {c: rnd.choice((0, 1, rnd.randint(0, 60), rnd.randint(0, 6000))) for c in counters}}
    return fame.AchCtx(cat, st)


@pytest.mark.parametrize("seed", range(6))
def test_route_invariants_on_inconsistent_saves(seed):
    """不自洽的存档上路线图仍然：同族上层达成 ⇒ 下层全达成；已达成 ⇒ 进度满；进度满（非隐藏计数类）⇒ 已达成或待结算；
    待结算 ⇒ 没达成；条件全满足（只按已发成就）⇔ 可以买。"""
    ctx = _messy_ctx(seed)
    bad, settles = [], 0
    for tid in FC.IDS:
        r = fame.route(tid, ctx)
        for c in _walk(r["cols"]):
            if c["kind"] != "line":
                continue
            seq = c["steps"] + [c["target"]]
            for lo, hi in zip(seq, seq[1:]):
                if hi["got"] and not lo["got"]:
                    bad.append((tid, "上层达成下层没有", lo["id"], hi["id"]))
            for n in seq:
                settles += n["settle"]
                if n["got"] and n["have"] < n["need"]:
                    bad.append((tid, "达成但进度没满", n["id"]))
                if n["got"] and n["settle"]:
                    bad.append((tid, "达成又待结算", n["id"]))
                if not n["got"] and not n["settle"] and n["have"] >= n["need"] and not n["hidden"]:
                    bad.append((tid, "进度满了却既没达成也没待结算", n["id"]))
        if not FC.BY_ID[tid]["free"]:
            assert fame.is_unlocked(tid, ctx) == all(c["got"] for c in r["cols"]), tid
    assert not bad, bad[:8]
    assert settles, "这份存档里没有待结算的节点，测试没覆盖到"


def test_is_unlocked_identical_to_main():
    """PM 复审 r3：购买判据不动。把 main 上的 fame.py 原样载入，和本分支在 6 份不自洽存档 × 全部称号上逐个比 is_unlocked。"""
    import importlib.util
    import subprocess
    import tempfile
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        src = subprocess.run(["git", "show", "origin/main:seamstress/fame.py"], cwd=root, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("拿不到 origin/main（不在 git 仓库里）")
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "fame_main.py")
        open(f, "w", encoding="utf-8").write(src)
        spec = importlib.util.spec_from_file_location("seamstress.fame_main", f)
        M = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(M)
    diff = []
    for seed in range(6):
        ctx = _messy_ctx(seed)
        mctx = M.AchCtx(ctx.cat, ctx.st)
        for tid in FC.IDS:
            for owned in ((), tuple(FC.IDS[:20])):
                if fame.is_unlocked(tid, ctx, owned) != M.is_unlocked(tid, mctx, owned):
                    diff.append((seed, tid, bool(owned)))
    assert not diff, diff[:8]
