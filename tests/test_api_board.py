"""E.7b 小队 SS币榜（A.4 #23，P6）：字段、排序、最多 / 最少（并列、只有 1 个公开者）、未公开排最后、
relay 四种状态（ok / old / offline + stale_t / none）、vs 来自本机好友库 pairs、board_rev 递增；
以及组排接口（party_view / bet_* / friends / friend_profile / friend_view_log）与 P0 夹具同键。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
import types

import pytest

from seamstress import app as app_mod, coins as C, config, friends as F, party

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(ROOT, "tests", "fixtures", "ui")
ME, SONA, JINX, MU = "a1b2c3d4e5f60718", "5b0a7e11c2d3f405", "9c8d7e6f5a4b3c21", "0f1e2d3c4b5a6978"


def fx(name):
    with open(os.path.join(FX, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


DYNAMIC = {"roles_me", "roles_them", "modes", "profile", "scores", "roles", "equip", "bets", "duels_by"}


def same_keys(mine, want, path="data"):
    assert set(mine) == set(want), (path, sorted(set(mine) ^ set(want)))
    for k, v in want.items():
        if k in DYNAMIC:
            continue
        if isinstance(v, dict) and isinstance(mine.get(k), dict):
            same_keys(mine[k], v, f"{path}.{k}")
        if isinstance(v, list) and v and isinstance(v[0], dict) and isinstance(mine.get(k), list) and mine[k]:
            same_keys(mine[k][0], v[0], f"{path}.{k}[0]")


def peer(pid, name, proto=2, hof=""):
    return {"id": "id" + pid[:4], "name": name, "pid": pid, "proto": proto, "version": "2.0.2", "hof": hof}


def mk(tmp_path, *, share=True, bal=1240):
    cfg = config.load(os.path.join(ROOT, "config.toml"))
    cfg.general.update(party_relay="https://relay.example", party_sync=False, share_balance=share)
    coins = C.Coins(str(tmp_path / "coins.json"))
    coins.welcome(None)
    coins.data["balance"] = bal
    fr = F.Friends(str(tmp_path / "friends.json"))
    p = party.PartySync(cfg, None, types.SimpleNamespace(current=None), types.SimpleNamespace(phase="Lobby"),
                        lambda: None, "2.0.2", coins=coins, friends=fr)
    p.me_pid, p.name, p.party_id = ME, "George", "party"
    p.flow["mode"] = "CLASSIC"
    p.ws, p.proto = object(), 2
    p.peers = [peer(ME, "George"), peer(SONA, "Sona酱"), peer(MU, "阿木")]
    p.lobby = [{"pid": ME, "name": "George", "tag": "CN1", "level": 212, "role": "MIDDLE"},
               {"pid": SONA, "name": "Sona酱", "tag": "0001", "level": 88, "role": "UTILITY"},
               {"pid": MU, "name": "阿木", "tag": "MU", "level": 57, "role": "JUNGLE"}]
    return p


def bal(p, pid, b, today=0, hidden=False):
    msg = {"type": "bal", "from": pid}
    msg.update({"hidden": True} if hidden else {"bal": b, "today": today, "day": p.coins.day()})
    p._on_msg(msg)


def test_board_rows_sorted_marks_and_fixture_shape(tmp_path):
    p = mk(tmp_path)
    r0 = p.board_rev
    bal(p, SONA, 2310, 120)
    bal(p, MU, 80, -140)
    assert p.board_rev == r0 + 2                                       # 每次收到 bal +1
    out = p.coin_board()
    same_keys(out, fx("coin_board.three")["data"])
    assert [r["pid"] for r in out["rows"]] == [SONA, ME, MU]
    assert [r["mark"] for r in out["rows"]] == ["most", "", "least"]
    assert out["rows"][1] == {"pid": ME, "name": "George", "bal": 1240, "today": 0, "me": True, "mark": ""}
    assert out["relay"] == "ok" and out["share"] is True and "stale_t" not in out


def test_board_ties_and_single_public(tmp_path):
    p = mk(tmp_path)
    bal(p, SONA, 1240)
    bal(p, MU, 50)
    rows = p.coin_board()["rows"]
    assert [r["mark"] for r in rows] == ["most", "most", "least"]       # 并列都标
    (tmp_path / "q").mkdir()
    q = mk(tmp_path / "q", share=False)
    bal(q, SONA, 999)
    bal(q, MU, 0, hidden=True)
    rows = q.coin_board()["rows"]
    assert [r["pid"] for r in rows] == [SONA, MU, ME]                   # 公开者在前，未公开的按 lobby 后排
    assert all(r["mark"] == "" for r in rows)                           # 只有 1 个公开者：不标
    hid = [r for r in rows if r.get("hidden")]
    assert {r["pid"] for r in hid} == {MU, ME} and all(r["bal"] is None and r["today"] is None for r in hid)
    assert rows[0]["pid"] == SONA                                       # 未公开排最后
    assert q.coin_board()["share"] is False


def test_board_me_hidden_matches_fixture(tmp_path):
    p = mk(tmp_path, share=False)
    p.peers = [peer(ME, "George"), peer(SONA, "Sona酱")]
    bal(p, SONA, 2310, 120)
    out = p.coin_board()
    want = fx("coin_board.me_hidden")["data"]
    same_keys(out, want)
    assert out["rows"][-1] == {"pid": ME, "name": "George", "bal": None, "today": None, "me": True, "mark": "",
                               "hidden": True}


def test_board_relay_states(tmp_path):
    p = mk(tmp_path)
    bal(p, SONA, 2310, 120)
    p.cfg.general["party_relay"] = ""
    out = p.coin_board()
    assert out["relay"] == "none" and [r["me"] for r in out["rows"]] == [True] and out["vs"] == []
    same_keys(out, fx("coin_board.no_relay")["data"])
    p.cfg.general["party_relay"] = "https://relay.example"
    p.proto = 1
    out = p.coin_board()
    assert out["relay"] == "old" and len(out["rows"]) == 1 and out["vs"] == []
    p.proto = 2
    p._stale = None
    p.ws = None                                                         # 从没连上过就是 offline
    out = p.coin_board()
    assert out["relay"] == "offline" and out["stale_t"] == 0 and len(out["rows"]) == 1
    p.ws = types.SimpleNamespace(close=lambda: None)
    p._close()                                                          # 断线：保留最后一份榜
    out = p.coin_board()
    same_keys(out, fx("coin_board.offline")["data"])
    assert out["relay"] == "offline" and out["stale_t"] > 0
    assert [r["pid"] for r in out["rows"]] == [SONA, ME, MU]           # 阿木还没发过 bal：未公开，排最后


def test_board_vs_from_friend_pairs_and_fees_today(tmp_path):
    p = mk(tmp_path)
    p.peers.append(peer(JINX, "金克斯大王"))
    for fp, name in ((SONA, "Sona酱"), (JINX, "金克斯大王")):
        p.friends.data["friends"][fp] = dict(F._new_friend(), name=name)
    p.friends.record_pairs(ME, [[SONA, ME, 30], [ME, JINX, 50], [MU, ME, 7]])
    p.friends.data["friends"][SONA]["duo"]["games"] = 86
    out = p.coin_board()
    assert [v["pid"] for v in out["vs"]] == [JINX, SONA]                # 按 abs(all_net) 降序；阿木不是好友
    s = next(v for v in out["vs"] if v["pid"] == SONA)
    assert (s["today_won"], s["today_lost"], s["today_net"], s["all_net"], s["games"]) == (30, 0, 30, 30, 86)
    j = next(v for v in out["vs"] if v["pid"] == JINX)
    assert j["today_net"] == -50 and j["all_net"] == -50
    rnd = "100"
    p.coins.take_stake(rnd, "dmg", 50)
    p.coins.settle_round(rnd, {"dmg": 76}, {"dmg": 4})
    p.coins.duel_stake("101", "hf_pin", 30)
    p.coins.settle_duel("101", 28, 2)
    assert p.coin_board()["fees_today"] == 6


def test_board_rev_bumps_on_peer_changes_and_settle(tmp_path):
    p = mk(tmp_path)
    bal(p, SONA, 10)
    r = p.board_rev
    p._on_msg({"type": "peers", "proto": 2, "peers": [peer(ME, "George")], "leader": None})   # Sona 离开
    assert p.board_rev > r and SONA not in p.board
    assert [x["pid"] for x in p.coin_board()["rows"]] == [ME]


def test_board_api_envelope(tmp_path):
    p = mk(tmp_path)
    out = app_mod.envelope(app_mod.party_api, p, None, "coin_board", {})
    assert out["ok"] and out["data"]["relay"] == "ok"


# ---------------------------------------------------------------- 组排接口与夹具同键
def test_party_view_shapes_match_fixtures(tmp_path):
    p = mk(tmp_path)
    p.director.phase = "Lobby"
    v = p.party_view()
    same_keys(v, fx("party_view.lobby")["data"])
    assert v["bets"]["state"] == "closed" and v["bets"]["reason"] == "phase"
    assert [m["pid"] for m in v["members"]] == [ME, SONA, MU] and v["members"][0]["me"]
    p.director.phase = "ChampSelect"
    p.round = "7302948811"
    p.snap = {"round": "7302948811", "locked": False, "bets": {SONA: {"name": "Sona酱", "dmg": 30, "tank": 0, "both": 0}},
              "duels": {}, "equip": {}}
    p.coins.take_stake("7302948811", "dmg", 50)
    p._opened = True
    v = p.party_view()
    same_keys(v, fx("party_view.open")["data"])
    m = v["bets"]["markets"][0]
    assert m["id"] == "dmg" and m["pool"] == 80 and m["mine"] == 50
    assert m["stakes"][0]["me"] and m["stakes"][0]["synced"] is False   # 本机已扣、中转还没回显


def test_bet_apis_shapes(tmp_path):
    p = mk(tmp_path)
    p.director.phase = "ChampSelect"
    p.round, p._opened = "7302948811", True
    p.snap = {"round": "7302948811", "locked": False, "duels": {}, "equip": {},
              "bets": {SONA: {"name": "Sona酱", "dmg": 30}, JINX: {"name": "金克斯大王", "dmg": 100}}}
    p.peers.append(peer(JINX, "金克斯大王"))
    sent = []
    p._send = lambda o: sent.append(o) or True
    pv = app_mod.envelope(app_mod.party_api, p, None, "bet_preview", {"market": "dmg", "add": 50})
    same_keys(pv["data"], fx("bet_preview.ok")["data"])
    assert pv["data"]["gross_if_right"] == 80 and pv["data"]["win_if_right"] == 76          # 设计稿例子
    ok = app_mod.envelope(app_mod.party_api, p, None, "bet_place", {"market": "dmg", "add": 50})
    same_keys(ok["data"], fx("bet_place.ok")["data"])
    assert sent[-1] == {"type": "bet", "round": "7302948811", "market": "dmg", "amount": 50}
    pv = app_mod.envelope(app_mod.party_api, p, None, "bet_preview", {"market": "dmg", "add": 10})
    assert pv["data"]["gross_if_right"] == 90 and pv["data"]["win_if_right"] == 86 and pv["data"]["delta"] == 10
    bad = app_mod.envelope(app_mod.party_api, p, None, "bet_place", {"market": "dmg", "add": 5000})
    assert bad == {"ok": False, "error": "max_stake"}


def test_allin_counter(tmp_path):
    from seamstress import postgame
    p = mk(tmp_path, bal=100)
    hof = postgame.HallOfFame(str(tmp_path / "hof.json"))
    hub = app_mod.CoinHub(p.coins, hof, friends=p.friends)
    p.hub = hub
    p.director.phase = "ChampSelect"
    p.round, p._opened = "55", True
    p.snap = {"round": "55", "locked": False, "duels": {}, "equip": {}, "bets": {}}
    p._send = lambda o: True
    p.bet_place("dmg", 100)                                             # 下注前 100、下注后 0
    me = hof._me() or hof.data["players"].get("k:")
    assert me["counters"]["coin_allin"] == 1 and "coin_allin" in me["ach"]


def test_friends_apis_shapes(tmp_path):
    p = mk(tmp_path)
    p.friends.data["friends"][SONA] = dict(F._new_friend(), name="Sona酱", tag="0001", ver="2.0.2")
    lst = app_mod.envelope(app_mod.party_api, p, None, "friends", {})
    same_keys(lst["data"]["friends"][0], fx("friends.list")["data"]["friends"][0])
    assert lst["data"]["friends"][0]["online"] is True                  # online 来自房间 peers
    pr = app_mod.envelope(app_mod.party_api, p, None, "friend_profile", {"pid": SONA})
    same_keys(pr["data"], fx("friend_profile.online")["data"])
    assert app_mod.envelope(app_mod.party_api, p, None, "friend_profile", {"pid": "x"}) == fx("friend_profile.unknown")
    v0 = p.friends.data["views"]
    assert app_mod.envelope(app_mod.party_api, p, None, "friend_view_log", {}) == fx("friend_view_log.ok")
    assert p.friends.data["views"] == v0 + 1
