"""P4d 币接线（Amendment 7 / gate P2、P3、P4b、P4c）：接口 coins / loan_repay / state 的币字段与 P0 夹具逐层同键；
三种启动（新安装开张礼 1200 / 2.0.1 升级老裁缝礼包，补解锁不逐个发币 / 已领过）；老裁缝礼包防中途退出；
听歌暂停不计、10 分钟 +2；提前投降不发 party_game；一局多个解锁一条流水；META 的触发时机（换日前、第二次发牌）
与 META 解锁发币；贷款额度的成就部分。"""
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as F  # noqa: E402
from coin_clock import Clock, at, balance_log_ok  # noqa: E402

from seamstress import app as app_mod  # noqa: E402
from seamstress import coins  # noqa: E402
from seamstress import titles as T  # noqa: E402
from seamstress.app import App, CoinHub, envelope  # noqa: E402
from seamstress.postgame import HallOfFame  # noqa: E402

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ui")
NAMES = {887: "格温", 37: "娑娜", 222: "金克斯", 64: "李青", 86: "盖伦"}
BASE_ROW = {"t", "kind", "amount", "bal", "zh", "en"}


def fx(name):
    return json.load(open(os.path.join(UI, name + ".json"), encoding="utf-8"))


def mk(tmp_path, t=None, hof=None):
    clk = Clock(t if t is not None else at(2026, 12, 4, 12))
    hof = hof if hof is not None else HallOfFame(str(tmp_path / "hall_of_fame.json"))
    hub = CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=clk), hof, str(tmp_path / "friends.json"))
    return hub, clk


def reopen(tmp_path, clk):
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    return CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=clk), hof, str(tmp_path / "friends.json"))


def kinds(hub):
    return [e["kind"] for e in hub.coins.data["log"]]


def call(hub, name, a=None):
    return envelope(hub.api, name, a or {})


def keys_like(mine: dict, want: dict, path="data"):
    """逐层同键；log 行按同 kind 的夹具行比（夹具里没有这个 kind → 至少有基本 6 键）。"""
    assert set(mine) == set(want), (path, sorted(set(mine) ^ set(want)))
    for k, v in want.items():
        if isinstance(v, dict) and isinstance(mine[k], dict) and k != "pending":
            keys_like(mine[k], v, f"{path}.{k}")
    if "log" in want:
        by_kind = {r["kind"]: set(r) for r in want["log"]}
        assert mine["log"]
        for r in mine["log"]:
            assert set(r) == by_kind[r["kind"]] if r["kind"] in by_kind else BASE_ROW <= set(r), (path, r)
    if "rules" in want:
        assert [set(r) for r in mine["rules"]] == [set(r) for r in want["rules"]]


def A_reward(aid, hof):
    it = hof.unlock_item(aid)
    return coins.unlock_reward(it["kind"], it["rarity"], handwritten=it["handwritten"], ach_id=aid)


def put_debt(hub, principal=100):
    ln = hub.coins.data["loan"]
    ln.update(principal=principal, orig=principal, since=int(hub.coins.clock()) - 7200,
              last_charge_day=hub.coins.data["day"])


# ---------------------------------------------------------------- 接口与夹具同键（A.4 #1 #5 #22）
def test_coins_and_loan_repay_shapes(tmp_path):
    hub, _clk = mk(tmp_path)
    hub.start()
    r = call(hub, "coins")
    assert r["ok"] is True and set(r) == {"ok", "data"}
    keys_like(r["data"], fx("coins.normal")["data"])
    keys_like(r["data"], fx("coins.new_user")["data"])
    assert r["data"]["log"][-1]["kind"] == "start" and r["data"]["balance"] == 1210     # 1200 + 10（开张礼不算"赚到"，gate P4d）
    # loan_repay：没欠款 / 金额不对 / 余额不够 / 部分 / 全部（省略 amount）
    assert call(hub, "loan_repay") == fx("loan_repay.nothing_owed")
    put_debt(hub, 100)
    assert call(hub, "loan_repay", {"amount": -3}) == fx("loan_repay.bad_amount")
    assert call(hub, "loan_repay", {"amount": "10"}) == fx("loan_repay.bad_amount")
    part = call(hub, "loan_repay", {"amount": 30})
    keys_like(part["data"], fx("loan_repay.partial")["data"])
    assert part["data"]["loan"]["debt"] == 70 and part["data"]["balance"] == 1180
    bal = hub.coins.data["balance"]
    hub.coins.data["balance"] = 5
    bad = call(hub, "loan_repay", {"amount": 50})
    assert bad["ok"] is False and bad["error"] == fx("loan_repay.insufficient")["error"] and bad["extra"] == {"need": 45}
    hub.coins.data["balance"] = bal
    full = call(hub, "loan_repay")
    keys_like(full["data"], fx("loan_repay.full")["data"])
    assert full["data"]["loan"]["debt"] == 0 and hub.coins.data["balance"] == 1110
    assert call(hub, "nope") == {"ok": False, "error": "unknown"}


def test_state_coin_fields(tmp_path):
    hub, _clk = mk(tmp_path)
    s0 = hub.state_view()
    assert set(s0) == {"coins", "debt", "coin_seq", "coin_events"} and s0["coin_events"] == []
    want = fx("state.coin_event")["data"]
    assert set(s0) <= set(want)
    seq = s0["coin_seq"]
    hub.start()
    s = hub.state_view(seq)
    assert s["coins"] == 1210 and s["debt"] == 0 and s["coin_seq"] > seq
    assert [e["kind"] for e in s["coin_events"]] == ["start", "launch"]                # 开张礼不触发 coin_peak_1000（gate P4d）
    assert all(set(e) == set(want["coin_events"][0]) for e in s["coin_events"])
    assert hub.state_view(s["coin_seq"])["coin_events"] == [] and hub.state_view("x")["coin_events"] == []


class _Lib:
    """App.api 的 tarot_deal 分支用的假歌曲库。"""

    def __init__(self):
        self.assign = {}

    def tarot_deal(self, scenes):
        out = []
        for i, sc in enumerate(scenes):
            if sc not in self.assign:
                self.assign[sc] = (3, 120)[i % 2]          # 一张大阿卡纳 + 一整组花色
                out.append(sc)
        return out

    def tarot_json(self):
        return {"cards": [], "assign": dict(self.assign)}


def _stub_app(hub):
    a = App.__new__(App)
    a.cfg = types.SimpleNamespace(moments={"victory": object(), "defeat": object()}, general={})
    a.libs = {"netease": _Lib()}
    a.coinhub = hub
    a.engine = types.SimpleNamespace(current=None, current_id=None, paused=False, waiting=[], level=0,
                                     tracker=types.SimpleNamespace(_cache={}))
    a.logs = app_mod.LogBuffer()
    a.status = {"lcu": False, "phase": "None", "game": False}
    a.update_info, a.sync = {}, {"active": False}
    a.installer = types.SimpleNamespace(state={"stage": "idle"})
    a.party = types.SimpleNamespace(state=lambda: {})
    return a


def test_app_api_branches(tmp_path):
    """App.api 真的接上了：coins / loan_repay 走 CoinHub；state 带四个币字段；tarot_deal 发牌后 tarot(本次的牌号)。"""
    hub, _clk = mk(tmp_path)
    hub.start()
    a = _stub_app(hub)
    st = envelope(a.api, "state", {"cseq": 0})["data"]
    assert {"coins", "debt", "coin_seq", "coin_events"} <= set(st) and st["coins"] == 1210
    assert envelope(a.api, "coins", {})["data"]["balance"] == 1210
    assert envelope(a.api, "loan_repay", {}) == {"ok": False, "error": "nothing_owed"}
    t = envelope(a.api, "tarot_deal", {"scenes": ["victory", "defeat", "nope"]})["data"]
    assert t["changed"] == 2 and hub.coins.data["balance"] == 1215
    assert hub.coins.data["streaks"]["tarot_cards"] == {hub.coins.data["day"]: [3]}      # 只记大阿卡纳
    assert envelope(a.api, "tarot_deal", {"scenes": ["victory"]})["data"]["changed"] == 0
    assert hub.coins.data["today"]["tarot"] == 5


# ---------------------------------------------------------------- 三种启动
def test_start_fresh_install_welcome_1200(tmp_path):
    hub, clk = mk(tmp_path)
    assert hub.start() == 1210
    assert kinds(hub) == ["start", "launch", "fame_gift"] and hub.coins.data["welcome"] == "start"   # 峡谷新兵：装上就有
    assert hub.coins.data["gift"] == 1200 and hub.coins.data["peak_earned"] == 10
    assert "coin_peak_1000" not in ((hub.hof._me() or {}).get("ach") or {})           # gate P4d 条件 2：开张礼不算"赚到"
    again = reopen(tmp_path, clk)                         # 已领过：同一天重启什么都不发
    assert again.start() == 0 and again.coins.data["balance"] == 1210 and kinds(again) == kinds(hub)


def test_start_upgrade_veteran_gift_without_per_unlock_coins(tmp_path):
    F.old_hof_201(str(tmp_path / "hall_of_fame.json"))
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    assert hof.upgraded and hof.backfill
    want = coins.legacy_amount(sum(coins.unlock_reward(b["kind"], b["rarity"], handwritten=b["handwritten"], ach_id=b["id"])
                                   for b in hof.backfill))
    assert 1200 < want <= 2000
    hub, clk = mk(tmp_path, hof=hof)
    hub.start()
    k = kinds(hub)
    assert k[:2] == ["legacy", "launch"] and "start" not in k
    back = {b["id"] for b in hof.backfill}
    meta_new = [a for a, v in hof._me()["ach"].items() if v["game"] == 0 and a not in back and v["t"] and a not in
                json.load(open(tmp_path / "hall_of_fame.2_0_1.bak.json"))["players"]["pu-me"]["ach"]]
    paid = sum(e["amount"] for e in hub.coins.data["log"] if e["kind"] == "unlock")
    assert paid == sum(A_reward(a, hof) for a in meta_new)                    # unlock 流水只有 META 新解锁，补解锁一个都没发
    assert hub.coins.data["log"][0]["amount"] == want and hub.coins.data["welcome"] == "legacy"
    # 补解锁不逐个发币：没有一条 unlock 流水带着补解锁的 id 数（META 的新解锁另算，见 test_meta_unlock_pays）
    assert hof.data["legacy"]["claimed"] is True
    again = reopen(tmp_path, clk)
    assert again.start() == 0 and kinds(again).count("legacy") == 1 and "start" not in kinds(again)


def test_veteran_gift_survives_exit_before_welcome(tmp_path):
    """gate P4c 条件 3：迁移已写盘、welcome() 之前进程退出 → 下次启动仍发老裁缝礼包，补解锁列表相同，只发一次。"""
    path = str(tmp_path / "hall_of_fame.json")
    F.old_hof_201(path)
    first = HallOfFame(path)                               # 迁移 + 写盘，然后"崩溃"：没有 welcome
    backfill = first.backfill
    del first
    hof = HallOfFame(path)
    assert not hof.backfill and not hof.upgraded           # 内存里的已经没了
    assert hof.legacy_pending() == backfill                # 但 hall_of_fame.json 的 legacy 键里还在
    assert hof.data["legacy"]["from"] == "2.0.1" and hof.data["legacy"]["games"] == 212
    hub, clk = mk(tmp_path, hof=hof)
    hub.start()
    want = coins.legacy_amount(sum(coins.unlock_reward(b["kind"], b["rarity"], handwritten=b["handwritten"], ach_id=b["id"])
                                   for b in backfill))
    assert kinds(hub)[0] == "legacy" and hub.coins.data["log"][0]["amount"] == want
    for _ in range(2):
        again = reopen(tmp_path, clk)
        again.start()
        assert kinds(again).count("legacy") == 1 and "start" not in kinds(again)
        assert again.hof.legacy_pending() is None


def test_welcome_paid_but_claim_not_saved(tmp_path):
    """coins.json 已经记了礼包、hall_of_fame.json 还没标记已领（两次写盘之间退出）→ 不再发，并补上标记。"""
    path = str(tmp_path / "hall_of_fame.json")
    F.old_hof_201(path)
    hof = HallOfFame(path)
    hub, clk = mk(tmp_path, hof=hof)
    hub.coins.welcome(hof.legacy_pending())
    again = reopen(tmp_path, clk)
    again.start()
    assert kinds(again).count("legacy") == 1 and again.hof.legacy_pending() is None


# ---------------------------------------------------------------- 每日规则的调用点
def test_music_pause_not_counted_and_ten_minutes_plus_two(tmp_path):
    hub, clk = mk(tmp_path)
    hub.start()
    b0 = hub.coins.data["balance"]
    for _ in range(900):
        hub.tick(False)                                   # 暂停 / 停止：不调 music_tick
    assert hub.coins.data["today"]["music_sec"] == 0
    for i in range(600):
        hub.tick(True)
        if i == 598:
            assert hub.coins.data["balance"] == b0        # 599 秒：还没到
    assert hub.coins.data["balance"] == b0 + 2 and hub.coins.data["today"]["music"] == 2
    hub.flush()
    assert json.load(open(tmp_path / "coins.json"))["today"]["music_sec"] == 600


def test_game_music_seconds_for_report(tmp_path):
    hub, _clk = mk(tmp_path)
    for _ in range(5):
        hub.tick(True, in_game=False)                     # 对局外放的歌不算
    for _ in range(30):
        hub.tick(True, in_game=True)
    for _ in range(10):
        hub.tick(False, in_game=True)                     # 对局中暂停
    hub.tick(True, in_game=False)
    assert hub.game_music == 30                           # 对局结束后保留到赛后结算
    hub.tick(True, in_game=True)                          # 下一局开始：清零
    assert hub.game_music == 1


def _play(hub, gid, **kw):
    kw.setdefault("kills", 30)
    kw.setdefault("champ_names", NAMES)
    rep = F.report(gid, **kw)
    hub.hof.record(rep)
    return rep


def test_early_surrender_no_party_game(tmp_path):
    hub, _clk = mk(tmp_path)
    hub.start()
    rep = _play(hub, 1, party=("sona",))
    rep.early_surrender = True                            # bets.early_surrender(rep) 是唯一判定
    hub.after_game(rep)
    assert hub.coins.data["today"]["party_game"] == 0 and "party_game" not in kinds(hub)
    rep2 = _play(hub, 2, party=("sona",), seed=2)
    rep2.players[0].s["GAME_ENDED_IN_EARLY_SURRENDER"] = True
    hub.after_game(rep2)
    assert hub.coins.data["today"]["party_game"] == 0
    hub.after_game(_play(hub, 3, party=("sona",), seed=3))
    assert hub.coins.data["today"]["party_game"] == 8
    hub.after_game(_play(hub, 4, party=(), seed=4))       # 单排：不发
    assert hub.coins.data["today"]["party_game"] == 8


def test_one_log_row_per_game_unlocks(tmp_path):
    hub, _clk = mk(tmp_path)
    hub.start()
    rep = _play(hub, 1, party=("sona",))
    me = next(p for p in rep.players if p.me)
    assert len(me.unlocked) >= 2
    items = [hub.hof.unlock_item(a) for a in me.unlocked]
    items += [{"id": h, "kind": "personal", "rarity": T.rarity(h), "handwritten": False} for h in me.new_hidden]
    items += [{"id": t, "kind": "personal", "rarity": T.rarity(t), "handwritten": False} for t in rep.new_party]
    assert me.new_hidden or rep.new_party                                      # 首次隐藏 / 组队称号按 personal 一起发
    want = sum(coins.unlock_reward(i["kind"], i["rarity"], handwritten=i["handwritten"], ach_id=i["id"]) for i in items)
    n0 = len(hub.coins.data["log"])
    hub.after_game(rep)
    rows = [e for e in hub.coins.data["log"][n0:] if e["kind"] == "unlock"]
    assert len(rows) >= 1 and rows[0]["amount"] == want                       # 本局全部首次解锁合成一条
    assert f"{len(items)} " in rows[0]["zh"]
    assert len(rows) <= 1 + 3                                                  # 其余只可能是 META 解锁（每轮一条）
    assert balance_log_ok(hub.coins.data)


def test_loan_limit_achievement_part(tmp_path):
    hub, _clk = mk(tmp_path)
    hub.start()
    assert hub.coins.view()["loan"]["parts"]["achievements"] == 0 and hub.coins.view()["loan"]["limit"] == 200
    hub.after_game(_play(hub, 1, party=("sona",)))
    tiers = hub.hof.ach_tiers()
    assert sum(tiers) == len(hub.hof._me()["ach"]) > 0
    lim, parts = coins.loan_limit((0, 0, 0), tiers)
    v = hub.coins.view()["loan"]
    assert v["limit"] == lim and v["parts"] == parts and parts["titles"] == 0


# ---------------------------------------------------------------- META 的触发时机（gate P4b）与 META 发币（gate P4c 条件 4）
def test_music_5h_unlocked_across_0700_without_games(tmp_path):
    """听满 5 小时、不打对局、跨过 07:00 → hx_music_5h 已解锁（换日清零 today 之前用旧一天的值跑 META）。"""
    hub, clk = mk(tmp_path, at(2026, 12, 5, 20))
    hub.start()
    hub.tick(True, seconds=5 * 3600 - 50)                 # 落盘 → META：还不够 5 小时
    hub.tick(True, seconds=50)                            # 正好 5 小时，但只在内存里（不到 60 秒、时钟没走）
    assert hub.coins.data["today"]["music_sec"] == 5 * 3600
    assert "hx_music_5h" not in hub.hof._me_view().get("ach", {})
    clk.set(at(2026, 12, 6, 7, 0, 1))                     # 跨过 07:00：轮询 state 时换日
    n0 = len(hub.coins.data["log"])
    hub.state_view(0)
    assert hub.coins.data["today"]["music_sec"] == 0      # 已清零
    me = hub.hof._me()
    assert me and "hx_music_5h" in me["ach"] and me["ach"]["hx_music_5h"]["game"] == 0
    rows = [e for e in hub.coins.data["log"][n0:] if e["kind"] == "unlock"]
    item = hub.hof.unlock_item("hx_music_5h")
    assert item["handwritten"] and rows and rows[0]["amount"] >= coins.unlock_reward(**{k: item[k] for k in ("kind", "rarity", "handwritten")}, ach_id="hx_music_5h")


def test_fated_on_second_deal_of_day_three(tmp_path):
    """第 3 天第二次发牌才凑上同一张大阿卡纳 → hx_fated 已解锁（第二次发牌不发币，但仍跑 META），并且发了解锁币。"""
    hub, clk = mk(tmp_path, at(2026, 12, 3, 12))
    hub.start()
    assert hub.tarot([7]) == 5
    clk.set(at(2026, 12, 4, 12))
    hub.tarot([7, 30])
    clk.set(at(2026, 12, 5, 12))
    assert hub.tarot([2]) == 5
    assert "hx_fated" not in hub.hof._me_view().get("ach", {})
    b0, n0 = hub.coins.data["balance"], len(hub.coins.data["log"])
    assert hub.tarot([7]) == 0                            # 同一天第二次：0 币
    assert "hx_fated" in hub.hof._me()["ach"]
    rows = [e for e in hub.coins.data["log"][n0:] if e["kind"] == "unlock"]
    want = coins.unlock_reward("personal", hub.hof.unlock_item("hx_fated")["rarity"], handwritten=True, ach_id="hx_fated")
    assert rows and rows[0]["amount"] >= want and hub.coins.data["balance"] >= b0 + want
    assert balance_log_ok(hub.coins.data)


def test_meta_unlock_pays_and_reruns(tmp_path, monkeypatch):
    """META 新解锁 → unlocks() 一批一条流水 → 再跑 META，直到没有新解锁（最多 3 轮）；迁移补解锁不走 unlocks()。"""
    hub, _clk = mk(tmp_path)
    hub.start()
    calls = []
    real = hub.hof.check_meta
    seq = [["hx_fated"], ["hx_midnight_tarot"], ["hx_rags_riches"], ["hx_music_5h"]]

    def fake(ctx=None, game=0):
        calls.append(ctx)
        real(ctx, game)
        return seq.pop(0) if seq else []
    monkeypatch.setattr(hub.hof, "check_meta", fake)
    n0 = len(hub.coins.data["log"])
    hub.coins.music_tick(60)                              # 落盘 = 该跑 META
    hub.settle()
    rows = [e for e in hub.coins.data["log"][n0:] if e["kind"] == "unlock"]
    assert len(rows) >= 3 and all(r["zh"].startswith("解锁 1 个") and "本局" not in r["zh"] for r in rows[:3])   # META 行不写"本局"
    assert len(calls) <= 3 + 3                            # 每次 settle 最多 3 轮
