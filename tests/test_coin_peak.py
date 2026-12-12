"""gate P4d 条件 2（PM 硬性条件 2）：`coin_peak_*` 改成"赚到"口径（Amendment 7 / gate P4d）。

peak_earned = 历史最高的（余额 − 当前欠款 − gift），下限 0；gift = welcome() 实际发的礼包；缺 gift 时从流水补。
新安装 / 老裁缝礼包 2,000 都不会立即解锁；自己赚到正好 1,000 才解锁（999 不解锁）；借来的币不算；
META 发币的流水不写"本局"。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as F  # noqa: E402
from coin_clock import Clock, at  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import coins  # noqa: E402
from seamstress.app import CoinHub  # noqa: E402
from seamstress.postgame import HallOfFame  # noqa: E402


def mk(tmp_path, hof=None):
    clk = Clock(at(2026, 12, 4, 12))
    hof = hof if hof is not None else HallOfFame(str(tmp_path / "hall_of_fame.json"))
    return CoinHub(coins.Coins(str(tmp_path / "coins.json"), clock=clk), hof, str(tmp_path / "friends.json")), clk


def got(hub):
    return set(A.got_of(hub.hof._me() or {}))


def earn(hub, n):
    """自己赚 n 枚（走真实收入路径，之后跑 META）。"""
    with hub.coins.lock:
        hub.coins._income(n, "test", "测试收入", "test income")
        hub.coins._save()
    hub.settle()


def test_fresh_install_not_unlocked(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()
    assert hub.coins.balance == 1210 and hub.coins.data["gift"] == 1200
    assert "coin_peak_1000" not in got(hub)
    assert not [e for e in hub.coins.data["log"] if e["kind"] == "unlock"]
    assert hub.coins.meta_view()["peak_earned"] == 10


def test_veteran_gift_2000_not_unlocked(tmp_path):
    F.old_hof_201(str(tmp_path / "hall_of_fame.json"))
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    hub, _ = mk(tmp_path, hof=hof)
    hub.coins.welcome([{"id": "games_2000", "kind": "personal", "rarity": "prism", "handwritten": False}] * 20)
    assert hub.coins.data["gift"] == 2000 and hub.coins.data["welcome"] == "legacy"
    hub.start()
    assert hub.coins.balance >= 2010 and "coin_peak_1000" not in got(hub)


def test_unlocks_at_exactly_1000_earned(tmp_path):
    hub, _ = mk(tmp_path)
    hub.start()                                                    # 1210，earned 10
    earn(hub, 989)
    assert hub.coins.balance - hub.coins.data["gift"] == 999 and "coin_peak_1000" not in got(hub)
    earn(hub, 1)
    assert "coin_peak_1000" in got(hub)
    rows = [e for e in hub.coins.data["log"] if e["kind"] == "unlock"]
    assert rows and rows[-1]["zh"].startswith("解锁 1 个成就") and "本局" not in rows[-1]["zh"]


def test_spending_then_reearning_keeps_peak(tmp_path):
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    with c.lock:
        c._income(600, "test", "t", "t")
        c._save()
    assert c.data["peak_earned"] == 600
    c.buy_title("hf_pin", 300, "斥候", "The Scout")
    assert c.data["peak_earned"] == 600 and c.meta_view()["peak_earned"] == 600


def test_borrowed_coins_do_not_count(tmp_path):
    """借款让余额暂时变高（同一 round 压注已结算、单挑还没结算、借款还没收尾）时不算赚到。"""
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    with c.lock:                                                   # 没有礼包（gift 0），自己赚了 300
        c._income(300, "test", "t", "t")
        c._save()
    assert c.data["peak_earned"] == 300
    c.take_stake("r1", "dmg", 300)
    c.duel_stake("r1", "hf_fleece", 200, borrow=True)              # 借 200（新人额度）
    c.settle_round("r1", {"dmg": 190}, {"dmg": 10}, finish=False)
    assert c.data["balance"] == 490 and c.data["loan"]["pending"]["amount"] == 200
    assert c.data["peak_earned"] == 300                            # 490 里有 200 是借来的（不减就是 490）
    c.settle_duel("r1", -200)                                      # 合计 net −10 → 还本金
    assert c.data["balance"] == 290 and c.debt() == 0 and c.data["peak_earned"] == 300
    # 借款转欠款后余额不变、欠款增加 → 赚到的反而少了，peak 不动
    with c.lock:
        c._income(800, "test", "t", "t")
        c._save()
    assert c.data["peak_earned"] == 1090


def test_borrowed_balance_bump_not_counted_pure(tmp_path):
    """直接构造：余额 2,500、欠款 400、gift 1,200 → 赚到 900，不解锁；还清欠款后余额 2,100 → 900，仍不解锁。"""
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    with c.lock:
        c._income(1300, "test", "t", "t")
        c.data["loan"].update(principal=400, orig=400, since=int(c.clock()) - 7200, last_charge_day=c.data["day"])
        c._save()
    assert c.data["balance"] == 2500 and c.data["peak_earned"] == 900
    c.repay()
    assert c.data["balance"] == 2100 and c.data["peak_earned"] == 900
    assert A.meta({}, {"coins": c.meta_view()})["coin_peak"] == 900


def test_gift_backfilled_from_log_when_missing(tmp_path):
    p = tmp_path / "c.json"
    c = coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome()
    c.launch()
    d = json.load(open(p, encoding="utf-8"))
    del d["gift"], d["peak_earned"]
    json.dump(d, open(p, "w", encoding="utf-8"))
    c2 = coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 13)))
    assert c2.data["gift"] == 1200 and c2.meta_view()["peak_earned"] == 0          # 还没落盘过：0
    c2.tarot([3])
    assert c2.data["peak_earned"] == 15
    # 老裁缝礼包同理
    d["log"] = [dict(e, kind="legacy", amount=1700) if e["kind"] == "start" else e for e in d["log"]]
    json.dump(d, open(p, "w", encoding="utf-8"))
    assert coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 13))).data["gift"] == 1700
    # 流水里都没有 → 0（welcome 记着 start 时按开张礼）
    d["log"] = [e for e in d["log"] if e["kind"] not in ("start", "legacy")]
    d.pop("welcome", None)
    json.dump(d, open(p, "w", encoding="utf-8"))
    assert coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 13))).data["gift"] == 0
    d["welcome"] = "start"
    json.dump(d, open(p, "w", encoding="utf-8"))
    assert coins.Coins(str(p), clock=Clock(at(2026, 12, 4, 13))).data["gift"] == 1200


def test_meta_unlock_row_wording(tmp_path):
    c = coins.Coins(str(tmp_path / "c.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.unlocks([{"id": "app_music_10", "kind": "personal", "rarity": "silver"}], source="meta")
    c.unlocks([{"id": "kills_100", "kind": "personal", "rarity": "silver"}])
    meta, game = [e for e in c.data["log"] if e["kind"] == "unlock"]
    assert meta["zh"] == "解锁 1 个成就 +2" and meta["en"] == "1 achievements unlocked +2"
    assert game["zh"] == "本局解锁 1 个成就 +2"
