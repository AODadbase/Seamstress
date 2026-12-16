"""UI 刷新 2.2（dev B）后端小改：coins.today_net、party_view.in_lobby（DESIGN §3.7）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import coins  # noqa: E402
from coin_clock import Clock, at  # noqa: E402
import test_api_board as B  # noqa: E402


def test_coins_today_net_is_earnings_plus_bets_and_duels(tmp_path):
    c = coins.Coins(str(tmp_path / "coins.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.welcome(None)
    c.launch()
    v = c.view()
    assert v["today_net"] == v["rules"][0]["earned"] == 10
    c.data["today_net"]["bets"] = -50
    c.data["today_net"]["duels"] = 8
    assert c.view()["today_net"] == 10 - 50 + 8


def test_coins_fixture_has_today_net():
    fx = B.fx("coins.normal")["data"]
    assert isinstance(fx["today_net"], int)


def test_party_view_in_lobby(tmp_path):
    p = B.mk(tmp_path)
    assert p.party_view()["in_lobby"] is True
    p.lobby = []
    v = p.party_view()
    assert v["in_lobby"] is False and [m["me"] for m in v["members"]] == [True]     # 没进大厅：只有自己一行
    assert B.fx("party_view.no_relay_nolobby")["data"]["in_lobby"] is False
    assert B.fx("party_view.open")["data"]["in_lobby"] is True
