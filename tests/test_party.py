"""组队同步：两个客户端 + 本地模拟中转。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import os
import time
import types

import pytest

pytest.importorskip("websockets")
pytest.importorskip("websocket")

from seamstress import config, party            # noqa: E402
from mock_relay import MockRelay                 # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeLcu:
    def __init__(self, name, pid="party-123"):
        self.name, self.pid = name, pid

    def get(self, path):
        if path == "/lol-lobby/v2/lobby":
            return {"partyId": self.pid, "members": [{}, {}]}
        if path == "/lol-summoner/v1/current-summoner":
            return {"gameName": self.name}
        raise KeyError(path)


class FakeLib:
    def __init__(self, songs):
        self.songs = songs

    def scene_tracks(self, s): return list(self.songs) if s == "rift" else []
    def scene_fallback(self, s): return None


class FakeEngine:
    def __init__(self):
        self.current = None
        self.remote, self.stops = [], 0

    def play_remote(self, scene, kind, nid, label=""):
        self.remote.append((scene, kind, nid))

    def stop_music(self, notify=False):
        self.stops += 1


def client(relay, name, songs):
    cfg = config.load(os.path.join(ROOT, "config.toml"))
    cfg.general.update(party_sync=True, party_relay=relay, player="netease")
    director = types.SimpleNamespace(phase="Lobby", following=False)
    eng = FakeEngine()
    p = party.PartySync(cfg, FakeLib(songs), eng, director, lambda: FakeLcu(name), "test")
    p.start()
    return p, eng, director


def wait(cond, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def pb(scene, nid):
    return types.SimpleNamespace(cfg=types.SimpleNamespace(id=scene), netease=("song", nid), label="s" + nid,
                                 stopping=False, remote=False)


def test_same_setup_auto_leader_and_follow():
    url = MockRelay().start()
    a, ea, da = client(url, "Ann", ["1", "2"])
    b, eb, db = client(url, "Bob", ["1", "2"])
    try:
        assert wait(lambda: a.role in ("leader", "follower") and b.role in ("leader", "follower"))
        lead, follow = (a, b) if a.role == "leader" else (b, a)
        f_eng, f_dir = (eb, db) if follow is b else (ea, da)
        assert f_dir.following
        lead.on_netease(pb("baron", "2"))
        assert wait(lambda: f_eng.remote == [("baron", "song", "2")])
        lead.on_stop(pb("baron", "2"))
        assert wait(lambda: f_eng.stops == 1)
        # 跟随者自己的换歌不会发出去
        follow.on_netease(pb("rift", "1"))
        time.sleep(0.5)
        assert (ea if follow is b else eb).remote == []
    finally:
        a.stop(); b.stop()


def test_different_setup_needs_choice_then_new_leader():
    url = MockRelay().start()
    a, ea, da = client(url, "Ann", ["1"])
    b, eb, db = client(url, "Bob", ["7", "8"])
    try:
        assert wait(lambda: len(a.peers) == 2 and len(b.peers) == 2)
        time.sleep(0.5)
        assert a.role == "choose" and b.role == "choose" and not a.state()["same"]
        b.choose(b.me)                               # 大家选 Bob 的设置
        assert wait(lambda: a.role == "follower" and b.role == "leader")
        assert a.state()["leader_name"] == "Bob" and da.following
        b.on_netease(pb("rift", "8"))
        assert wait(lambda: ea.remote == [("rift", "song", "8")])
        b.stop()                                     # 领队离开：Ann 回到自己的设置
        assert wait(lambda: a.role == "solo" and not da.following)
    finally:
        a.stop(); b.stop()


def test_room_code_and_url():
    assert party.room_code("x") == party.room_code("x") and len(party.room_code("x")) == 32
    assert party.relay_ws_url("https://r.example.workers.dev/", "ab") == "wss://r.example.workers.dev/room/ab"
    assert party.relay_ws_url("r.example.dev", "ab") == "wss://r.example.dev/room/ab"


# ---------------------------------------------------------------- P1：ApiError 外壳（A.4 v4，M1）

def test_api_error_envelope():
    from seamstress import app as app_mod
    E = app_mod.ApiError

    def ok():
        return {"balance": 1230}

    def biz():
        raise E("insufficient", need=40, loan_room=420)

    def bare():
        raise E("closed")

    def boom():
        raise ValueError("boom")

    assert app_mod.envelope(ok) == {"ok": True, "data": {"balance": 1230}}
    assert app_mod.envelope(biz) == {"ok": False, "error": "insufficient", "extra": {"need": 40, "loan_room": 420}}
    assert app_mod.envelope(bare) == {"ok": False, "error": "closed"}            # 没有 extra 就省略
    assert app_mod.envelope(boom) == {"ok": False, "error": "boom"}
    assert app_mod.envelope(lambda: None) == {"ok": True, "data": None}
    assert isinstance(E("x"), Exception) and E("x").code == "x" and E("x").extra == {}


def test_api_error_over_http():
    """do_POST 真的输出这个外壳（起一个本机服务器，不开窗口）。"""
    import json as _json
    import threading as _th
    import urllib.request
    from seamstress import app as app_mod

    class Fake:
        def api(self, name, a):
            if name == "boom":
                raise RuntimeError("kaput")
            if name == "biz":
                raise app_mod.ApiError("unknown")
            return {"echo": a}

    fake = Fake()
    srv = app_mod.App.make_server(fake)
    t = _th.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        port = srv.server_address[1]

        def post(name, body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{name}", data=body, method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                return _json.loads(r.read())
        assert post("x", b'{"a":1}') == {"ok": True, "data": {"echo": {"a": 1}}}
        assert post("biz", b"{}") == {"ok": False, "error": "unknown"}
        assert post("boom", b"{}") == {"ok": False, "error": "kaput"}
        assert post("x", b"not json")["ok"] is False
    finally:
        srv.shutdown()
        srv.server_close()


# ================================================================ P6：proto 2（E.7 / E.7b / E.11）
import copy as _copy
import json
import json as _json
import logging as _logging

from seamstress import coins as C, fame, friends as F, postgame  # noqa: E402
from mock_relay import RoomCore                                  # noqa: E402
from test_postgame import eog as _eog                            # noqa: E402

PARTY_ID = "party-p6"
CODE = party.room_code(PARTY_ID)
PU = {"Ann": "pu-me", "Bob": "pu-sona", "Cat": "pu-jinx", "Dan": "pu-malph"}
PID = {n: F.pid(p) for n, p in PU.items()}


class Lcu2:
    """LCU 假客户端：lobby 成员（puuid / 名字）、当前召唤师、gameflow（gameId / 队列）、选人会话。"""

    def __init__(self, me, world):
        self.me, self.w = me, world

    def get(self, path):
        if path == "/lol-lobby/v2/lobby":
            return {"partyId": PARTY_ID, "members": [{"puuid": PU[n], "gameName": n, "gameTag": "T" + n,
                                                       "summonerLevel": 30} for n in self.w["members"]]}
        if path == "/lol-summoner/v1/current-summoner":
            return {"gameName": self.me, "tagLine": "T" + self.me, "summonerLevel": 30, "puuid": PU[self.me]}
        if path == "/lol-gameflow/v1/session":
            return {"gameData": {"gameId": self.w.get("gid", 0),
                                 "queue": {"type": self.w.get("qtype", "NORMAL"), "id": 430,
                                           "gameMode": self.w.get("mode", "CLASSIC")}}}
        if path == "/lol-champ-select/v1/session":
            return {"timer": {"adjustedTimeLeftInPhase": 61000}, "myTeam": []}
        raise KeyError(path)


def fast_connect(url):
    import websocket
    ws = websocket.create_connection(url, timeout=6, enable_multithread=True)
    ws.settimeout(0.05)                      # 测试：收消息的空等短一点
    return ws


class Cli:
    def __init__(self, relay_url, name, tmp, world, sync=False, start=True, bal=None, **gen):
        self.name, self.dir = name, tmp / name
        self.dir.mkdir(exist_ok=True)
        cfg = config.load(os.path.join(ROOT, "config.toml"))
        cfg.general.update(party_sync=sync, party_relay=relay_url, player="netease", **gen)
        self.director = types.SimpleNamespace(phase="Lobby", following=False)
        self.coins = C.Coins(str(self.dir / "coins.json"))
        self.coins.welcome(None)
        if bal is not None:
            self.coins.data["balance"] = bal
            self.coins._save()
        self.friends = F.Friends(str(self.dir / "friends.json"))
        self.eng = FakeEngine()
        self.p = party.PartySync(cfg, FakeLib(["1"]), self.eng, self.director, lambda: Lcu2(name, world), "2.0.2",
                                 coins=self.coins, friends=self.friends, connect=fast_connect)
        self.p.poll_secs = 0.1
        self.cfg = cfg
        if start:
            self.p.start()

    @property
    def pid(self):
        return PID[self.name]

    def stop(self):
        self.p.stop()


def room(relay):
    return relay.rooms.get(CODE)


def all_phase(clis, ph):
    for c in clis:
        c.director.phase = ph


def p2_ready(clis, n=None):
    n = n or len(clis)
    return wait(lambda: all(len(c.p.proto2_peers()) == n for c in clis))


def open_round(clis):
    all_phase(clis, "ChampSelect")
    assert wait(lambda: all(c.p.round for c in clis) and len({c.p.round for c in clis}) == 1)
    return clis[0].p.round


def raw_sent(relay):
    return relay.received


def make_rep(me_name, gid, party_names=("Ann", "Bob", "Cat"), early=False):
    e = _eog(game_id=gid, mode="CLASSIC")
    e["localPlayer"] = {"puuid": PU[me_name]}
    rep = postgame.parse(e)
    postgame.mark_party(rep, {"puuids": [PU[n] for n in party_names]})
    postgame.assign_titles(rep)
    if early:
        rep.early_surrender = True
    return rep


@pytest.fixture
def relay():
    return MockRelay()


def test_p6_three_clients_snapshot_consistent_lock_and_bet_err(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob", "Cat"]}
    a, b, c = (Cli(url, n, tmp_path, w) for n in ("Ann", "Bob", "Cat"))
    try:
        assert p2_ready([a, b, c])
        v = a.p.party_view()
        assert v["bets"]["state"] == "closed" and v["bets"]["reason"] == "phase"
        rnd = open_round([a, b, c])
        assert rnd.startswith("cs-") and a.p.bet_state() == ("open", "")
        a.p.bet_place("dmg", 50)
        b.p.bet_place("dmg", 30)
        c.p.bet_place("tank", 20)
        want = {a.pid: 50, b.pid: 30}
        assert wait(lambda: all({p: x.get("dmg") for p, x in (cl.p.snap or {}).get("bets", {}).items() if x.get("dmg")}
                                == want for cl in (a, b, c)))
        assert a.coins.balance == 1150 and a.coins.escrow_view()["dmg"] == 50
        m = {mk["id"]: mk for mk in a.p.party_view()["bets"]["markets"]}
        assert m["dmg"]["pool"] == 80 and m["dmg"]["mine"] == 50 and all(s["synced"] for s in m["dmg"]["stakes"])
        a.p.loaded = lambda: True                       # Live Client GameStart → 发 lock
        all_phase([a, b, c], "InProgress")
        assert wait(lambda: all(cl.p.bet_state()[0] == "locked" for cl in (a, b, c)))
        with pytest.raises(C.CoinError) as e:
            b.p.bet_place("dmg", 10)
        assert e.value.code == "locked" and b.coins.balance == 1170       # 锁后不扣款
        # 绕过本机检查直接发：中转回 bet_err{locked}
        b.p._send({"type": "bet", "round": rnd, "market": "dmg", "amount": 99})
        assert wait(lambda: ("bet", CODE) in relay.received)
        assert room(relay).storage["rounds"]["rounds"][rnd]["bets"][b.pid]["dmg"] == 30
    finally:
        for x in (a, b, c):
            x.stop()


def test_p6_new_peer_gets_snapshot_and_reconnect_restores(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        rnd = open_round([a, b])
        a.p.bet_place("both", 40)
        assert wait(lambda: (b.p.snap or {}).get("bets", {}).get(a.pid, {}).get("both") == 40)
        w["members"].append("Cat")
        c = Cli(url, "Cat", tmp_path, w)
        c.director.phase = "ChampSelect"
        assert wait(lambda: c.p.round == rnd and (c.p.snap or {}).get("bets", {}).get(a.pid, {}).get("both") == 40)
        # 断线重连：hello 后收到快照，本机注仍在
        a.p._close()
        assert wait(lambda: a.p.connected and a.p.round == rnd and a.p._snap_mine()["both"] == 40)
        assert a.coins.escrow_view()["both"] == 40
        c.stop()
    finally:
        a.stop(); b.stop()


def test_p6_old_relay_closed_old_relay(tmp_path):
    relay = MockRelay(proto=1)
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        assert wait(lambda: len(a.p.peers) == 2 and a.p.proto == 1)
        all_phase([a, b], "ChampSelect")
        time.sleep(0.4)
        v = a.p.party_view()
        assert v["bets"]["state"] == "closed" and v["bets"]["reason"] == "old_relay" and v["relay"]["proto"] == 1
        with pytest.raises(C.CoinError) as e:
            a.p.bet_place("dmg", 10)
        assert e.value.code == "old_relay" and a.coins.balance == 1200
        assert a.p.coin_board()["relay"] == "old" and [r["me"] for r in a.p.coin_board()["rows"]] == [True]
        # 旧中转丢弃 debrief / bal 等新消息：不报错
        assert a.p.send_debrief({"round": "1", "ach": []})
        time.sleep(0.3)
        assert b.p.debriefs == {}
    finally:
        a.stop(); b.stop()


def test_p6_old_client_not_counted(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w)
    cfg = config.load(os.path.join(ROOT, "config.toml"))
    cfg.general.update(party_sync=True, party_relay=url, player="netease")
    old = party.PartySync(cfg, FakeLib(["1"]), FakeEngine(), types.SimpleNamespace(phase="ChampSelect", following=False),
                          lambda: FakeLcu("Bob", PARTY_ID), "2.0.1")

    def hello_201():                                   # 2.0.1 客户端：hello 只有 5 项，没有 pid / proto
        old._send({"type": "hello", "id": old.me, "name": "Bob", "setup": old.fingerprint(), "player": "netease",
                   "version": "2.0.1"})
        old._sent_fp = old.fingerprint()
    old._hello = hello_201
    old.start()
    try:
        assert wait(lambda: len(a.p.peers) == 2)
        a.director.phase = "ChampSelect"
        time.sleep(0.3)
        v = a.p.party_view()
        assert v["bets"]["reason"] == "not_party"
        bob = next(m for m in v["members"] if m["name"] == "Bob")
        assert bob["seamstress"] and bob["old"] and bob["fame"] is None
    finally:
        a.stop(); old.stop()


def test_p6_sync_off_still_bets_no_play(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w, sync=False), Cli(url, "Bob", tmp_path, w, sync=False)
    try:
        assert a.p.relay_enabled and not a.p.sync_enabled and a.p.role == "off"
        assert p2_ready([a, b])
        open_round([a, b])
        a.p.bet_place("dmg", 10)
        assert wait(lambda: (b.p.snap or {}).get("bets", {}).get(a.pid, {}).get("dmg") == 10)
        a.p.on_netease(pb("rift", "1"))
        time.sleep(0.3)
        assert not any(t in ("play", "leader") for t, _ in relay.received)
        assert a.p.party_view()["relay"] == {"configured": True, "connected": True, "proto": 2, "error": "",
                                              "sync": False}
    finally:
        a.stop(); b.stop()


def test_p6_cancel_path_champselect_matchmaking_champselect(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    fallback = []
    for x in (a, b):
        orig = x.coins._void_round
        x.coins._void_round = lambda r, orig=orig: (fallback.append(r), orig(r))
    try:
        assert p2_ready([a, b])
        old = open_round([a, b])
        a.p.bet_place("dmg", 50)
        b.p.bet_place("tank", 30)
        a.coins.data["fame"]["owned"] = ["hf_thimble"]
        assert wait(lambda: len((a.p.snap or {}).get("bets", {})) == 2)
        all_phase([a, b], "Matchmaking")                    # 秒退后重新排队
        assert wait(lambda: a.p.cancelled and b.p.cancelled)
        assert a.coins.balance == 1200 and b.coins.balance == 1200
        assert a.p.party_view()["bets"]["state"] == "cancelled"
        assert wait(lambda: room(relay).storage["rounds"]["rounds"][old]["bets"] == {})   # amount:0 删掉了旧记录
        new = open_round([a, b])
        assert new != old and a.p.party_view()["bets"]["markets"] == []
        a.p.bet_place("dmg", 20)
        assert wait(lambda: (b.p.snap or {}).get("bets", {}).get(a.pid, {}).get("dmg") == 20)
        assert fallback == []                               # 正常取消路径不走 take_stake 的换 round 兜底
        kinds = [e["kind"] for e in a.coins.data["log"]]
        assert "bet_refund" in kinds
    finally:
        a.stop(); b.stop()


def test_p6_offline_bet_does_not_debit(tmp_path):
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://127.0.0.1:9", "Ann", tmp_path, w, start=False)
    a.p.director.phase = "ChampSelect"
    a.p.party_id, a.p.party_size = "lobby-1", 2           # 在组排房间里、却连不上中转，才是"离线"（没进房间 = solo，基线 bug #6）
    with pytest.raises(C.CoinError) as e:
        a.p.bet_place("dmg", 10)
    assert e.value.code == "offline" and a.coins.balance == 1200
    assert a.p.party_view()["bets"]["reason"] == "offline"
    a.cfg.general["party_relay"] = ""
    assert a.p.party_view()["bets"]["reason"] == "no_relay"
    a.cfg.general["bets_enabled"] = False
    assert a.p.party_view()["bets"]["reason"] == "disabled"


class DropBets(RoomCore):
    """丢掉某个 pid 的 bet（模拟中转没收到）。"""
    drop = ""

    def msg(self, ws, text):
        d = _json.loads(text)
        me = self.socks.get(ws) or {}
        if d.get("type") == "bet" and me.get("pid") == self.drop and d.get("amount", 0) > 0:
            return []
        return super().msg(ws, text)


def test_p6_unsynced_2s_refund(tmp_path, relay):
    url = relay.start()
    core = relay.rooms[CODE] = DropBets()
    core.drop = PID["Ann"]
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        open_round([a, b])
        a.p.bet_place("dmg", 40)
        st = a.p.party_view()["bets"]["markets"][0]["stakes"]
        assert [s["synced"] for s in st if s["me"]] == [False]          # 发送中
        assert a.coins.balance == 1160
        assert wait(lambda: a.coins.balance == 1200, 5)                  # 2 秒无回显 → 退回差额
        assert any(e["kind"] == "bet_unsynced" for e in a.coins.data["log"])
        assert a.coins.escrow_view()["dmg"] == 0
    finally:
        a.stop(); b.stop()


def _lock_both(clis):
    for c in clis:
        c.p.loaded = lambda: True
    all_phase(clis, "InProgress")
    assert wait(lambda: all(c.p.bet_state()[0] == "locked" for c in clis))


def test_p6_settle_end_to_end_zero_sum_pairs_and_excess_refund(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob", "Cat"], "gid": 0}
    a, b, c = (Cli(url, n, tmp_path, w) for n in ("Ann", "Bob", "Cat"))
    try:
        assert p2_ready([a, b, c])
        rnd = open_round([a, b, c])
        a.p.bet_place("dmg", 50)                              # Ann 伤害第一（45000）
        b.p.bet_place("dmg", 30)
        c.p.bet_place("dmg", 100)
        assert wait(lambda: len((a.p.snap or {}).get("bets", {})) == 3)
        # 本机比快照多出来的 10（中转没收到）：结算时退回
        a.coins.take_stake(rnd, "tank", 10)
        _lock_both([a, b, c])
        gid = 7302948811
        all_phase([a, b, c], "EndOfGame")
        res = {}
        for cl in (a, b, c):
            rep = make_rep(cl.name, gid)
            # 先让他们成为好友（record_game 在 settle 前）：好友 = 锁定快照 ∪ 在线者
            res[cl.name] = cl.p.settle_game(rep)
            assert rep.peers == {a.pid, b.pid, c.pid} and rep.bets is not None
        digests = {r["bets"]["digest"] for r in res.values()}
        assert len(digests) == 1                                         # 各端结果一致
        bals = {cl.name: cl.coins.balance for cl in (a, b, c)}
        assert bals["Ann"] == 1200 + 76 and bals["Bob"] == 1200 - 30 and bals["Cat"] == 1200 - 50
        assert sum(bals.values()) == 3600 + 76 - 80                      # Σdelta = −Σfee
        assert any(e["kind"] == "bet_unsynced" for e in a.coins.data["log"])
        fa = a.friends.get(b.pid)["duo"]
        assert fa["bet_won"] == 30 and fa["bet_lost"] == 0 and fa["games"] == 1
        assert b.friends.get(a.pid)["duo"]["bet_lost"] == 30
        assert a.p.party_view()["bets"]["state"] == "settled"
        last = a.p.party_view()["last"]
        assert last["round"] == str(gid) and last["my_delta"] == 76
        # 同一局再结算一次（重复 eog）：不再动币、不重复累加
        a.p.settle_game(make_rep("Ann", gid))
        assert a.coins.balance == 1276 and a.friends.get(b.pid)["duo"]["bet_won"] == 30
        # 回到大厅：放下这一 round，下一次 round_open 的 prev = 它
        all_phase([a, b, c], "Lobby")
        assert wait(lambda: a.p.round == "" and a.p.prev_round == rnd)
    finally:
        for x in (a, b, c):
            x.stop()


def test_p6_temp_round_rebind_and_alias(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"], "gid": 0}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        tmp = open_round([a, b])
        assert tmp.startswith("cs-")
        a.p.bet_place("dmg", 20)
        b.p.bet_place("dmg", 20)
        assert wait(lambda: len((b.p.snap or {}).get("bets", {})) == 2)
        w["gid"] = 555000111                                       # 拿到真实 gameId → bet_rebind
        assert wait(lambda: a.p.round == "555000111" and b.p.round == "555000111")
        assert not a.p.cancelled and a.coins.escrow_view()["round"] == "555000111"     # 不是取消
        assert a.coins.balance == 1180
    finally:
        a.stop(); b.stop()


def test_p6_rebind_lost_alias_still_settles(tmp_path):
    """bet_rebind 丢了：锁定快照还是 cs-…，round_alias 让它仍能和 eog gameId 对上。"""
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    tmp = "cs-0123456789ab"
    a.coins.take_stake(tmp, "dmg", 30)
    snap = {"type": "bet_snapshot", "round": tmp, "locked": True, "lock_ts": 1, "ts": 1, "equip": {}, "duels": {},
            "bets": {a.pid: {"name": "Ann", "dmg": 30, "tank": 0, "both": 0, "ts": 1},
                     PID["Bob"]: {"name": "Bob", "dmg": 30, "tank": 0, "both": 0, "ts": 1}}}
    a.p.round, a.p.locked_snaps[tmp] = tmp, snap
    a.p.round_alias[tmp] = "99887766"
    rep = make_rep("Ann", 99887766, ("Ann", "Bob"))
    out = a.p.settle_game(rep)
    assert out["bets"]["round"] == "99887766" and a.coins.balance == 1200 + 29
    assert a.coins.escrow_view()["round"] == ""


def test_p6_no_locked_snapshot_refunds(tmp_path):
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    a.coins.take_stake("4242", "dmg", 30, borrow=False)
    rep = make_rep("Ann", 4242, ("Ann", "Bob"))
    out = a.p.settle_game(rep)
    assert a.coins.balance == 1200 and out["bets"]["markets"][0]["refund"] and out["bets"]["markets"][0]["void"]


def test_p6_bal_forward_hidden_crossday_and_no_debt(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w)
    b = Cli(url, "Bob", tmp_path, w, share_balance=False)
    try:
        assert p2_ready([a, b])
        assert wait(lambda: b.pid in a.p.board and a.pid in b.p.board)      # 进房立即收到彼此的 bal
        assert a.p.board[b.pid]["hidden"] and not b.p.board[a.pid]["hidden"]
        assert b.p.board[a.pid]["bal"] == 1200
        # 新人进房：马上收到所有人的 bal
        w["members"].append("Cat")
        c = Cli(url, "Cat", tmp_path, w)
        assert wait(lambda: {a.pid, b.pid} <= set(c.p.board))
        # 跨日：对方 day 与本机不同 → today 视为 0
        a.p._on_bal({"type": "bal", "bal": 900, "today": -300, "day": "1999-01-01", "from": c.pid})
        assert a.p.board[c.pid]["today"] == 0 and a.p.board[c.pid]["bal"] == 900
        # bal 不带欠款：只有 bal / today / day
        a.coins.data["loan"]["principal"] = 300
        msg = {"type": "bal", **a.p._my_bal()}
        assert set(msg) == {"type", "bal", "today", "day"} and msg["bal"] == a.coins.balance
        c.stop()
        assert wait(lambda: c.pid not in a.p.board)                      # 离开房间的人从榜上移除
    finally:
        a.stop(); b.stop()


def test_p6_profile_forwarded_and_cached_for_friends(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        b.friends.data["friends"][a.pid] = F._new_friend()               # Ann 已是 Bob 的好友
        a.p.hof = types.SimpleNamespace(profile=lambda: {"games": 3, "wins": 2, "main_role": "", "roles": {},
                                                           "top_champs": [], "ach_found": 1, "ach_total": 10,
                                                           "titles_found": 18, "showcase": []},
                                        cat=None, win_rate=lambda: 0.5)
        assert p2_ready([a, b])
        assert wait(lambda: b.friends.get(a.pid)["profile"].get("games") == 3)
        prof = b.friends.get(a.pid)["profile"]
        assert prof["pid"] == a.pid and "puuid" not in _json.dumps(prof)
    finally:
        a.stop(); b.stop()


def test_p6_debrief_forward_from_not_stored(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    got = []
    b.p.on_debrief = got.append
    try:
        assert p2_ready([a, b])
        assert a.p.send_debrief({"round": "123", "ach": [], "coin": {"hidden": True, "delta": 0, "fee": 0}})
        assert wait(lambda: got)
        assert got[0]["from"] == a.pid and got[0]["round"] == "123" and ("123", a.pid) in b.p.debriefs
        assert "debrief" not in _json.dumps(room(relay).storage)
        assert not a.p.send_debrief({"round": "1", "ach": ["x" * 7000]})   # > 6000 不发
    finally:
        a.stop(); b.stop()


def test_p6_dup_pid_hello_rejected(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w)
    try:
        b = Cli(url, "Bob", tmp_path, w)
        assert p2_ready([a, b])
        dup = Cli(url, "Ann", tmp_path / "Bob", w)                       # 同一个账号的第二个 Seamstress
        assert wait(lambda: dup.p.error == "dup_pid")
        assert len([p for p in a.p.peers if p.get("pid") == a.pid]) == 1
        dup.stop(); b.stop()
    finally:
        a.stop()


def test_p6_hof_equip_duel_auto_stake_snapshot_and_hof_sync(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    for x in (a, b):
        x.coins.data["fame"]["owned"] = ["hf_thimble"]
        x.coins.data["fame"]["equipped"] = "hf_thimble"
        x.coins._save()
    try:
        assert p2_ready([a, b])
        assert wait(lambda: all(p.get("hof") == "hf_thimble" for p in a.p.proto2_peers()))   # peers 带 hof
        rnd = open_round([a, b])
        # 今天第一次撞 → 全员 contested，开窗自动押 min(基础注 30, 余额)
        assert wait(lambda: all(x.coins.escrow_view()["duel"] and x.coins.escrow_view()["duel"]["amount"] == 30
                                for x in (a, b)))
        assert wait(lambda: set(((a.p.snap or {}).get("duels") or {}).get("hf_thimble", {})) == {a.pid, b.pid})
        v = a.p.party_view()
        assert v["duels"][0]["title"] == "hf_thimble" and v["duels"][0]["state"] == "pending"
        assert {m["pid"]: m["fame"]["state"] for m in v["members"]} == {a.pid: "contested", b.pid: "contested"}
        assert a.coins.balance == 1170
        _lock_both([a, b])
        snap = a.p.locked_snaps[rnd]
        assert snap["equip"] == {a.pid: "hf_thimble", b.pid: "hf_thimble"}
        # 锁后单挑被拒（中转 bet_err locked；本机 fame_rematch 走 CoinHub 的 locked）
        a.p._send({"type": "duel", "round": rnd, "title": "hf_thimble", "amount": 60})
        time.sleep(0.3)
        assert room(relay).storage["rounds"]["rounds"][rnd]["duels"]["hf_thimble"][a.pid]["amount"] == 30
        # 锁后换装：快照里的 equip 冻结
        a.coins.data["fame"]["owned"].append("hf_pin")
        a.coins.data["fame"]["equipped"] = "hf_pin"
        assert wait(lambda: any(p.get("hof") == "hf_pin" for p in b.p.proto2_peers()))
        assert b.p.locked_snaps[rnd]["equip"][a.pid] == "hf_thimble"
        a.coins.data["fame"]["equipped"] = "hf_thimble"
        all_phase([a, b], "EndOfGame")
        gid = 31337
        reps = {}
        for x in (a, b):
            rep = reps[x.name] = make_rep(x.name, gid, ("Ann", "Bob"))
            x.p.settle_game(rep)
            assert rep.duels and rep.duels[0]["title"] == "hf_thimble" and not rep.duels[0]["void"]
            if x is a:
                # 先结算的赢家会发 hof_sync：模拟它在 Bob 结算之前就到了。Bob 的 resolve 必须仍用锁定时的占有记录，
                # 否则本局赢家被当成占有者，Bob 那边单挑消失（两端结果不一致）
                r0 = rep.duels[0]
                b.coins.fame_tx(lambda f: fame.merge_hold(f.setdefault("holds", {}), b.coins.day(), "hf_thimble",
                                                          {"pid": r0["winner"], "round": gid, "stake": 30}))
        win = rep.duels[0]["winner"]
        assert reps["Ann"].duels[0]["winner"] == win
        # 没有锁定时的记录（重启）：去掉本局及以后的 gameId
        assert "hf_thimble" not in b.p._holds_at_lock("cs-000000000000", str(gid))
        assert "hf_thimble" in b.p._holds_at_lock("cs-000000000000", str(gid + 1))
        assert win in (a.pid, b.pid)
        assert a.coins.balance + b.coins.balance == 2400 - 1                  # 输家付 30，赢家手续费 1
        for x in (a, b):
            h = fame.holds_today(x.coins.fame_state()["holds"], x.coins.day())["hf_thimble"]
            assert h == {"pid": win, "round": gid, "stake": 30}
        assert a.friends.get(b.pid)["duo"]["bet_won"] + a.friends.get(b.pid)["duo"]["bet_lost"] == 30
        # 新人进房：中转下发 hof_sync
        w["members"].append("Cat")
        c = Cli(url, "Cat", tmp_path, w)
        assert wait(lambda: "hf_thimble" in fame.holds_today(c.coins.fame_state()["holds"], c.coins.day()))
        # 中转清房（deleteAll 清掉 holds）后，占有者重新连上时重发 hof_sync（minor 9）
        c.stop()
        room(relay).storage.pop("holds", None)
        (a if win == a.pid else b).p._close()
        assert wait(lambda: "hf_thimble" in str(room(relay).storage.get("holds")))
    finally:
        a.stop(); b.stop()


def test_p6_holder_auto_follows_rematch(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    day = a.coins.day()
    for x in (a, b):
        x.coins.data["fame"]["owned"] = ["hf_thimble"]
        x.coins.data["fame"]["equipped"] = "hf_thimble"
        x.coins._save()
        x.coins.fame_tx(lambda f: fame.merge_hold(f["holds"], day, "hf_thimble", {"pid": PID["Ann"], "round": 5, "stake": 30}))
    try:
        assert p2_ready([a, b])
        rnd = open_round([a, b])
        time.sleep(0.4)
        # 占有者在场、没人押重赛：Ann active，Bob lost，没有单挑注
        st = {m["pid"]: m["fame"]["state"] for m in b.p.party_view()["members"]}
        assert st == {a.pid: "active", b.pid: "lost"} and b.coins.escrow_view()["duel"] is None
        assert b.p.fame_status()["state"] == "lost" and b.p.fame_status()["rematch_cost"] == 60
        # Bob 押 60 重赛（CoinHub.fame_rematch 的同一条路径：duel_stake + send_duel）
        b.coins.duel_stake(rnd, "hf_thimble", 60, rematch=True)
        b.p.send_duel(rnd, "hf_thimble", 60, True)
        assert wait(lambda: (a.coins.escrow_view()["duel"] or {}).get("amount") == 60)    # 占有者自动跟注 min(X, 余额)
        assert wait(lambda: {m["pid"]: m["fame"]["state"] for m in a.p.party_view()["members"]}
                    == {a.pid: "contested", b.pid: "challenging"})
    finally:
        a.stop(); b.stop()


def test_p6_bets_disabled_duel_zero_stake_still_contested(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w, bets_enabled=False)
    b = Cli(url, "Bob", tmp_path, w)
    for x in (a, b):
        x.coins.data["fame"]["owned"] = ["hf_thimble"]
        x.coins.data["fame"]["equipped"] = "hf_thimble"
        x.coins._save()
    try:
        assert p2_ready([a, b])
        open_round([a, b])
        assert wait(lambda: a.coins.escrow_view()["duel"] is not None and b.coins.escrow_view()["duel"] is not None)
        assert a.coins.escrow_view()["duel"]["amount"] == 0 and a.coins.balance == 1200
        assert a.p.party_view()["bets"]["reason"] == "disabled"
    finally:
        a.stop(); b.stop()


def test_p6_puuid_never_leaves_and_size_limits(tmp_path, relay, caplog):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    sent = []
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        with caplog.at_level(_logging.DEBUG):
            assert p2_ready([a, b])
            open_round([a, b])
            a.p.bet_place("dmg", 10)
            assert wait(lambda: (b.p.snap or {}).get("bets", {}).get(a.pid))
        core = room(relay)
        blob = _json.dumps(core.storage, ensure_ascii=False) + _json.dumps(list(core.socks.values()), ensure_ascii=False)
        for pu in PU.values():
            assert pu not in blob and pu not in caplog.text
        assert a.pid in blob
        # 发送前自查 8192
        assert not a.p._send({"type": "profile", "x": "y" * 9000})
        big = {"type": "profile", "pid": a.pid, "showcase": [f"a{i}" * 40 for i in range(200)],
               "top_champs": [{"cid": i, "name": "n" * 200} for i in range(5)]}
        fit = party.fit_profile(big)
        assert party.js_len(party.dumps(fit)) <= party.PROFILE_MAX
    finally:
        a.stop(); b.stop()


def test_p6_window_mode_and_custom_closed(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"], "mode": "STRAWBERRY"}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        all_phase([a, b], "ChampSelect")
        assert wait(lambda: a.p.party_view()["bets"]["reason"] == "mode")
        w["mode"], w["qtype"] = "CLASSIC", "CUSTOM"
        time.sleep(0.4)
        assert a.p.party_view()["bets"]["reason"] == "mode"
        w["qtype"] = "NORMAL"
        assert wait(lambda: a.p.party_view()["bets"]["state"] == "open")
    finally:
        a.stop(); b.stop()


def test_p6_different_hints_adopt_relay_round(tmp_path, relay):
    url = relay.start()
    wa, wb = {"members": ["Ann", "Bob"], "gid": 111}, {"members": ["Ann", "Bob"], "gid": 222}
    a, b = Cli(url, "Ann", tmp_path, wa), Cli(url, "Bob", tmp_path, wb)
    try:
        assert p2_ready([a, b])
        rnd = open_round([a, b])
        assert rnd in ("111", "222") and a.p.round == b.p.round == rnd
    finally:
        a.stop(); b.stop()


def test_p6_bet_preview_validates_like_bet_place(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w, bal=20)
    try:
        assert p2_ready([a, b])
        open_round([a, b])
        for add, code in ((5, "bad_amount"), (301, "max_stake"), ("x", "bad_amount"), (0, "bad_amount")):
            for fn in (a.p.bet_preview, lambda m, x: a.p.bet_place(m, x)):
                with pytest.raises(C.CoinError) as e:
                    fn("dmg", add)
                assert e.value.code == code
        b.p.bet_place("dmg", 20)
        assert wait(lambda: (a.p.snap or {}).get("bets", {}).get(b.pid))
        pv = a.p.bet_preview("dmg", 50)
        assert pv["stake"] == 50 and pv["gross_if_right"] == 20 and pv["fee_if_right"] == 1 and pv["borrow"] == 0
        with pytest.raises(C.CoinError) as e:
            b.p.bet_place("dmg", 30)                                 # 余额 0，不借 → insufficient
        assert e.value.code == "insufficient" and e.value.extra["need"] == 30
        assert b.p.bet_preview("dmg", 30)["borrow"] == 30
    finally:
        a.stop(); b.stop()


def test_p6_postgame_settles_before_record_and_game_detail(tmp_path):
    """PostGame.handle：before_record（压注 / 单挑结算、Report.peers、好友）在 HallOfFame.record 之前，
    结果进 game_detail.bets / duels（D.3）；赛后顺序 record_game → settle → settle_round → record_pairs。"""
    from seamstress.app import CoinHub
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    pg = postgame.PostGame(types.SimpleNamespace(general={}), str(tmp_path / "hof.json"))
    hub = CoinHub(a.coins, pg.hof, friends=a.friends)
    a.p.hub, a.p.hof = hub, pg.hof
    order = []
    rf, rp = a.friends.record_game, a.friends.record_pairs
    a.friends.record_game = lambda *x, **k: (order.append("record_game"), rf(*x, **k))[1]
    a.friends.record_pairs = lambda *x, **k: (order.append("record_pairs"), rp(*x, **k))[1]
    sr = a.coins.settle_round
    a.coins.settle_round = lambda *x, **k: (order.append("settle_round"), sr(*x, **k))[1]
    rec = pg.hof.record
    pg.hof.record = lambda rep: (order.append("hof.record"), rec(rep))[1]
    pg.before_record = a.p.settle_game
    gid = 424242
    a.coins.take_stake(str(gid), "dmg", 30)
    a.coins.data["fame"]["owned"] = ["hf_thimble"]
    a.p.round = str(gid)
    a.p.locked_snaps[str(gid)] = {"round": str(gid), "locked": True, "lock_ts": 1, "ts": 1,
                                  "equip": {PID["Ann"]: "hf_thimble", PID["Bob"]: "hf_thimble"},
                                  "duels": {"hf_thimble": {PID["Ann"]: {"name": "Ann", "amount": 0, "rematch": False}}},
                                  "bets": {PID["Ann"]: {"name": "Ann", "dmg": 30}, PID["Bob"]: {"name": "Bob", "dmg": 30}}}
    e = _eog(game_id=gid, mode="CLASSIC")
    rep = pg.handle(e, None, {"party": {"puuids": [PU["Ann"], PU["Bob"]]}})
    assert order == ["record_game", "settle_round", "record_pairs", "hof.record"]
    assert rep.peers == {PID["Ann"], PID["Bob"]}
    g = pg.hof.game(gid)
    assert g["bets"]["digest"] == rep.bets["digest"] and g["duels"][0]["title"] == "hf_thimble"
    assert a.coins.data["today_net"]["bets"] == 29 and a.friends.get(PID["Bob"])["duo"]["bet_won"] == 30
    assert "pu-" not in json.dumps(g.get("bets")) and "pu-" not in json.dumps(g.get("duels"))


def test_p6_fame_rematch_sends_duel_via_hub(tmp_path):
    from seamstress.app import CoinHub, envelope
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    pg = postgame.PostGame(types.SimpleNamespace(general={}), str(tmp_path / "hof.json"))
    hub = CoinHub(a.coins, pg.hof, friends=a.friends)
    sent = []
    a.p._send = lambda o: sent.append(o) or True
    hub.on_duel = a.p.send_duel
    hub.party = lambda: {"round": "77", "state": "open", "me": a.pid, "view": {}, "status": None}
    a.coins.data["fame"]["owned"], a.coins.data["fame"]["equipped"] = ["hf_pin"], "hf_pin"
    day = a.coins.day()
    a.coins.fame_tx(lambda f: fame.merge_hold(f["holds"], day, "hf_pin", {"pid": PID["Bob"], "round": 9, "stake": 30}))
    r = envelope(hub.api, "fame_rematch", {"title": "hf_pin"})
    assert r["ok"] and sent == [{"type": "duel", "round": "77", "title": "hf_pin", "amount": 60, "rematch": True}]


# ================================================================ P7 条件 1：B1（连续两局，gameflow 仍报上一局的 gameId）

def test_p7_b1_back_to_back_games_stale_gameid_opens_new_round(tmp_path, relay):
    """第一局 gameId 111 结算完回大厅；第二局进选人时 gameflow 还报 111。修复前：两端发
    round_open{hint:111, prev:111}，中转把 111 重开一遍，两端都当成旧 round 忽略 → 永远"正在开盘…"。"""
    url = relay.start()
    w = {"members": ["Ann", "Bob"], "gid": 111}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        first = open_round([a, b])
        assert first == "111"
        a.p.bet_place("dmg", 20)
        b.p.bet_place("dmg", 20)
        assert wait(lambda: len((b.p.snap or {}).get("bets", {})) == 2)
        _lock_both([a, b])
        all_phase([a, b], "EndOfGame")
        for cl in (a, b):
            cl.p.settle_game(make_rep(cl.name, 111, ("Ann", "Bob")))
        all_phase([a, b], "Lobby")
        assert wait(lambda: a.p.round == "" and b.p.round == "" and a.p.prev_round == "111" == b.p.prev_round)
        sent_before = len(relay.raw)
        for cl in (a, b):
            cl.p.loaded = lambda: False                       # 新一局还没进游戏
        all_phase([a, b], "ChampSelect")                     # gameflow 仍报 111（陈旧）
        assert wait(lambda: a.p.round and b.p.round and a.p.round == b.p.round, secs=6), \
            (a.p.round, b.p.round, a.p.party_view()["bets"])
        second = a.p.round
        assert second != "111" and second.startswith("cs-")
        assert a.p.party_view()["bets"]["state"] == "open"
        a.p.bet_place("dmg", 30)
        assert wait(lambda: (b.p.snap or {}).get("bets", {}).get(a.pid, {}).get("dmg") == 30)
        time.sleep(0.4)
        # 不会拿陈旧的 111 去 bet_rebind，也不会发 hint == prev 的 round_open
        later = relay.raw[sent_before:]
        assert not [m for m in later if m.get("type") == "bet_rebind" and m.get("new") == "111"]
        assert not [m for m in later if m.get("type") == "round_open" and m.get("hint") and m.get("hint") == m.get("prev")]
        assert a.p.round == second and not a.p.cancelled
    finally:
        a.stop(); b.stop()


def test_p7_b1_snapshot_of_prev_triggers_one_reopen(tmp_path):
    """B1 ③：开了窗、round 还是空，收到 round == prev 的快照 → 重发一次 round_open{hint:"", prev}（每窗最多一次）。"""
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    a.director.phase = "ChampSelect"
    a.p.prev_round, a.p._opened = "111", True
    snap = {"type": "bet_snapshot", "round": "111", "locked": False, "ts": 1, "equip": {}, "duels": {}, "bets": {}}
    for _ in range(3):
        a.p._on_snapshot(dict(snap))
    sent = []
    while not a.p.out.empty():
        sent.append(json.loads(a.p.out.get_nowait()))
    assert [m for m in sent if m["type"] == "round_open"] == [{"type": "round_open", "hint": "", "prev": "111"}]
    assert a.p.round == ""


def test_p7_b1_flow_cleared_and_hint_waits_for_poll(tmp_path):
    """B1 ①：离开 窗口 ∪ 赛后 时清空 flow；进选人后先完成一次 _poll_flow 才发 round_open；hint == prev → ""。"""
    w = {"members": ["Ann", "Bob"], "gid": 111}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    a.p.flow.update(game_id=111, mode="CLASSIC")
    a.p.window_reason = lambda ignore_disabled=False: ""
    a.director.phase = "Lobby"
    a.p.tick()
    assert a.p.flow["game_id"] == 0 and a.p.flow["mode"] == "" and not a.p._flow_fresh
    a.p.prev_round = "111"
    a.director.phase = "ChampSelect"
    a.p.tick()                                                # 还没读本阶段的 gameflow：不开盘
    assert not a.p._opened and a.p.out.empty()
    a.p._poll_flow(Lcu2("Ann", w), "ChampSelect")
    a.p.tick()
    m = json.loads(a.p.out.get_nowait())
    assert m == {"type": "round_open", "hint": "", "prev": "111"}
    a.p.round = "cs-0123456789ab"                              # 陈旧的 111 不拿来 rebind
    a.p._maybe_rebind()
    assert a.p.out.empty() and "cs-0123456789ab" not in a.p.round_alias


# ================================================================ P7 条件 2：锁定时的占有记录落盘

def test_p7_lock_holds_persisted_restart_same_duel_result(tmp_path):
    """3 人装同一称号，占有者 Ann 在场；Bob 押了重赛、Cat 没押（规则 2：Ann vs Bob，Cat lost）。
    Ann 先结算，她的 hof_sync 在 Bob / Cat 结算之前就到了；Cat 在锁定后、结算前重启 → 判出的单挑与没重启的 Bob 相同。"""
    import hashlib
    names = ("Ann", "Bob", "Cat")
    w = {"members": list(names)}
    title, gid = "hf_thimble", 777000123
    cl = {n: Cli("http://x", n, tmp_path, w, start=False) for n in names}
    day = cl["Ann"].coins.day()
    for n, x in cl.items():
        x.p._set_puuid(PU[n])
        x.coins.data["fame"]["owned"] = [title]
        x.coins.data["fame"]["equipped"] = title
        x.coins._save()
        x.coins.fame_tx(lambda f: fame.merge_hold(f["holds"], day, title, {"pid": PID["Ann"], "round": 5, "stake": 30}))
    rnd = str(gid)
    cl["Ann"].coins.duel_stake(rnd, title, 60)
    cl["Bob"].coins.duel_stake(rnd, title, 60, rematch=True)
    snap = {"type": "bet_snapshot", "round": rnd, "locked": True, "lock_ts": 1, "ts": 1, "bets": {},
            "equip": {PID[n]: title for n in names},
            "duels": {title: {PID["Ann"]: {"name": "Ann", "amount": 60, "rematch": False, "ts": 1},
                              PID["Bob"]: {"name": "Bob", "amount": 60, "rematch": True, "ts": 1}}}}
    for x in cl.values():
        x.p.round = rnd
        x.p._on_snapshot(_copy.deepcopy(snap))
        assert x.coins.lock_holds_get(rnd)[title]["pid"] == PID["Ann"]          # 落盘了
    all_phase(cl.values(), "EndOfGame")
    reps = {n: make_rep(n, gid, names) for n in names}
    cl["Ann"].p.settle_game(reps["Ann"])
    r0 = reps["Ann"].duels[0]
    assert sorted(r0["scores"]) == sorted([PID["Ann"], PID["Bob"]])            # Cat 不在单挑里（规则 2）
    for n in ("Bob", "Cat"):                                                  # 赢家的 hof_sync 先到
        c = cl[n].coins
        c.fame_tx(lambda f, c=c: fame.merge_hold(f["holds"], c.day(), title, {"pid": r0["winner"], "round": gid, "stake": 60}))
    cl["Bob"].p.settle_game(reps["Bob"])
    # Cat 重启：内存里的锁定快照、lock_holds 都没了；中转在重连时把锁定快照再发一次
    cl["Cat"].stop()
    cat2 = Cli("http://x", "Cat", tmp_path, w, start=False)
    cat2.p._set_puuid(PU["Cat"])
    cat2.director.phase = "EndOfGame"
    assert cat2.p.lock_holds == {} and cat2.coins.lock_holds_get(rnd)[title]["pid"] == PID["Ann"]
    cat2.p._on_snapshot(_copy.deepcopy(snap))
    assert cat2.coins.lock_holds_get(rnd)[title]["pid"] == PID["Ann"]          # 没被现在的记录覆盖
    cat2.p.settle_game(reps["Cat"])

    def dg(r):
        return hashlib.sha256(json.dumps(r.duels, sort_keys=True).encode()).hexdigest()
    assert len(reps["Cat"].duels) == len(reps["Bob"].duels) == len(reps["Ann"].duels) == 1
    assert reps["Cat"].duels[0]["winner"] == reps["Bob"].duels[0]["winner"] == r0["winner"]
    assert dg(reps["Cat"]) == dg(reps["Bob"]) == dg(reps["Ann"])
    assert cat2.coins.lock_holds_get(rnd) is None                              # 结算完删掉
    # 对照：没有落盘时的旧兜底会把 Ann 的占有记录一起丢掉 → 规则 3，三人都进单挑（判出的人数不同）
    assert fame.resolve(snap["equip"], {}, snap["duels"])[PID["Cat"]] == "contested"


def test_p7_lock_holds_keep_two_rename_and_drop(tmp_path):
    c = C.Coins(str(tmp_path / "coins.json"))
    c.welcome(None)
    for r in ("cs-000000000001", "2", "3"):
        assert c.lock_holds_put(r, {"hf_pin": {"pid": "a" * 16, "round": 1, "stake": 0}})
    assert c.lock_holds_get("cs-000000000001") is None and c.lock_holds_get("3") is not None    # 最多 2 个
    assert not c.lock_holds_put("3", {})                                                       # 已有不覆盖
    c.lock_holds_put("cs-00000000000a", {"x": {}})
    c.rebind("cs-00000000000a", "99")
    assert c.lock_holds_get("99") == {"x": {}} and c.lock_holds_get("cs-00000000000a") is None
    c2 = C.Coins(str(tmp_path / "coins.json"))
    assert c2.lock_holds_get("99") == {"x": {}}                                                # 在磁盘上
    c2.lock_holds_drop("99", "nope")
    assert c2.lock_holds_get("99") is None


# ================================================================ P7 条件 3：好友 tag（hello / lobby 接线）

def test_p7_friend_tag_from_hello_when_eog_has_none(tmp_path):
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    a.p.peers = [{"id": "x1", "pid": a.pid, "tag": "TAnn", "proto": 2}, {"id": "x2", "pid": PID["Bob"], "tag": "HB", "proto": 2}]
    a.p.lobby = [{"pid": PID["Bob"], "name": "Bob", "tag": "LB", "level": 30, "role": ""}]
    assert a.p._peer_tags() == {PID["Bob"]: {"hello": "HB", "lobby": "LB"}}
    rep = make_rep("Ann", 4243, ("Ann", "Bob"))
    for p in rep.players:
        p.tag = ""
    a.p.settle_game(rep)
    assert a.friends.get(PID["Bob"])["tag"] == "HB"
    a.p._on_profile({"type": "profile", "from": PID["Bob"], "pid": PID["Bob"], "name": "Bob", "tag": "PB"})
    assert a.friends.get(PID["Bob"])["tag"] == "PB"
    a.p._set_lobby([{"puuid": PU["Bob"], "gameName": "Bob", "gameTag": "LB2"}])
    assert a.friends.get(PID["Bob"])["tag"] == "PB"


# ================================================================ P7 条件 4：puuid 发送守卫

def test_p7_send_guard_rejects_puuid(tmp_path, caplog):
    w = {"members": ["Ann", "Bob"]}
    a = Cli("http://x", "Ann", tmp_path, w, start=False)
    a.p._set_puuid(PU["Ann"])
    a.p._set_lobby([{"puuid": PU["Bob"], "gameName": "Bob"}])
    rep = make_rep("Ann", 5151, ("Ann", "Bob"))
    a.p.settle_game(rep)
    while not a.p.out.empty():
        a.p.out.get_nowait()
    eog_pu = next(p.puuid for p in rep.players if not p.mine)
    caplog.set_level(_logging.WARNING, logger="seamstress.party")
    assert not a.p.send_debrief({"round": "5151", "players": [{"pid": PID["Bob"], "key": PU["Bob"]}]})
    assert not a.p._send({"type": "profile", "pid": a.pid, "key": PU["Ann"]})
    assert not a.p._send({"type": "debrief", "round": "1", "x": [eog_pu]})
    assert a.p.out.empty()
    assert all(PU["Ann"] not in r.getMessage() and PU["Bob"] not in r.getMessage() for r in caplog.records)
    assert any("debrief" in r.getMessage() for r in caplog.records)
    assert a.p._send({"type": "debrief", "round": "1", "players": [{"pid": PID["Bob"]}]})   # 只有 pid：照发


# ---------------------------------------------------------------- 多人同时使用（2026-12-27 修复）
class LateSummoner(Lcu2):
    """连上中转的那一刻还读不到当前召唤师（客户端刚启动）：前几次 current-summoner 报错。"""

    def __init__(self, me, world, fail=3):
        super().__init__(me, world)
        self.fail = fail

    def get(self, path):
        if path == "/lol-summoner/v1/current-summoner" and self.fail > 0:
            self.fail -= 1
            raise RuntimeError("not ready")
        return super().get(path)


def test_hello_resent_when_pid_arrives_after_connect(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w)
    b = Cli(url, "Bob", tmp_path, w, start=False)
    late = LateSummoner("Bob", w)
    b.p.lcu_factory = lambda: late
    b.p.start()
    try:
        # Bob 先以"没有 pid"的样子进房，读到账号后必须补报：Ann 那边要认出他是 proto 2 的 Seamstress
        assert p2_ready([a, b])
        assert b.pid in a.p.online_pids()
        rows = {m["name"]: m for m in a.p.party_view()["members"]}
        assert rows["Bob"]["seamstress"] and not rows["Bob"]["old"]
    finally:
        a.stop(); b.stop()


def test_same_process_reconnect_replaces_ghost(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w)
    b = Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        # 断网：旧连接留在中转里没被回收（幽灵）；同一个进程（同 id）重连不能被 dup_pid 拒掉
        ghost = b.p.ws
        b.p.ws = None
        b.p._next_try = 0
        assert wait(lambda: b.p.ws is not None and b.p.ws is not ghost)
        assert wait(lambda: len(b.p.proto2_peers()) == 2 and b.p.error == "")
        assert len([p for p in a.p.peers if p.get("pid") == b.pid]) == 1
    finally:
        a.stop(); b.stop()


def test_unsynced_waits_until_bet_sent_and_echo_drained(tmp_path):
    """party 线程被慢的客户端卡住：注还在发送队列里 / 回显还没读，不能按"没送达"退回。"""
    clock = [1000.0]
    c = Cli("ws://127.0.0.1:1", "Ann", tmp_path, {"members": ["Ann", "Bob"]}, start=False)
    p = c.p
    p.clock = lambda: clock[0]
    p.ws = object()                                   # 当作已连上（不真的收发）
    p.round = "123"
    c.coins.take_stake("123", "dmg", 50)
    bal = c.coins.balance
    p._unsynced["dmg"] = (50, clock[0])
    p.snap = {"round": "123", "bets": {}}
    clock[0] += 5                                     # 5 秒过去了，但这期间一直没读过中转（_drained_t 还是 0）
    p._check_unsynced(clock[0])
    assert "dmg" in p._unsynced
    assert c.coins.balance == bal
    p._drained_t = clock[0]                           # 读空过一次、仍然没有回显 → 这才退回
    p._check_unsynced(clock[0])
    assert "dmg" not in p._unsynced and c.coins.balance == bal + 50


def test_fingerprint_cached():
    calls = []

    class CountLib(FakeLib):
        def scene_tracks(self, s):
            calls.append(s)
            return super().scene_tracks(s)
    cfg = config.load(os.path.join(ROOT, "config.toml"))
    p = party.PartySync(cfg, CountLib(["1"]), FakeEngine(), types.SimpleNamespace(phase="Lobby", following=False),
                        lambda: None, "t")
    fp = p.fingerprint()
    n = len(calls)
    for _ in range(50):
        assert p.fingerprint() == fp
    assert len(calls) == n


def test_set_profile_unchanged_does_not_write(tmp_path):
    f = F.Friends(str(tmp_path / "friends.json"))
    fp = "0123456789abcdef"
    f.data["friends"][fp] = {"name": "Bob", "duo": {}}
    saves = []
    orig = f._save
    f._save = lambda: (saves.append(1), orig())
    prof = {"type": "profile", "pid": fp, "name": "Bob", "tag": "NA1", "ver": "2.4.1", "t": 1}
    assert f.set_profile(fp, prof) is True
    assert f.set_profile(fp, dict(prof, t=2)) is False          # 重连又发一遍：不落盘
    assert f.set_profile(fp, dict(prof, ver="2.5.0", t=3)) is True
    assert len(saves) == 2


def test_relay_kick_needs_secret():
    """房间里的人看得到别人的 pid / id，但看不到 sk：冒名的 hello 踢不掉别人，只会被 dup_pid 拒绝。"""
    core = RoomCore()
    victim, attacker, again = object(), object(), object()
    for w in (victim, attacker, again):
        core.connect(w)
    pid, sk = "0123456789abcdef", "a" * 32
    core.msg(victim, _json.dumps({"type": "hello", "id": "v1", "pid": pid, "proto": 2, "sk": sk}))
    assert all("sk" not in p for p in core.peers())
    out = core.msg(attacker, _json.dumps({"type": "hello", "id": "v1", "pid": pid, "proto": 2, "sk": "b" * 32}))
    assert ("close", victim) not in out and any(m == {"type": "hello_err", "reason": "dup_pid"} for _, m in out)
    out = core.msg(again, _json.dumps({"type": "hello", "id": "v1", "pid": pid, "proto": 2, "sk": sk}))
    assert ("close", victim) in out and [p["pid"] for p in core.peers()] == [pid]


class _Tmo(Exception):
    pass


_Tmo.__name__ = "WebSocketTimeoutException"


class FakeWs:
    """_pump 用的假连接：记下发出去的；recv 先吐 inbox 里的，空了就超时（flood=True 时永远有消息）。"""

    def __init__(self, flood=False):
        self.sent, self.inbox, self.flood, self.t = [], [], flood, 0.5

    def send(self, s):
        self.sent.append(s)

    def recv(self):
        if self.inbox:
            return self.inbox.pop(0)
        if self.flood:
            return '{"type":"pong"}'
        raise _Tmo()

    def settimeout(self, t):
        self.t = t

    def gettimeout(self):
        return self.t


def _bare(tmp_path, clock):
    c = Cli("ws://127.0.0.1:1", "Ann", tmp_path, {"members": ["Ann", "Bob"]}, start=False)
    p = c.p
    p.clock = lambda: clock[0]
    p._sent_key = p._hello_key()                      # 不要 hello 干扰
    p.round = "123"
    p.snap = {"round": "123", "bets": {}}
    return c, p


def test_bet_waiting_in_queue_not_refunded(tmp_path):
    """注在发送队列里等了 3 秒才发出（party 线程卡在慢的客户端上）：从发出那一刻重新计时，不能退。"""
    clock = [1000.0]
    c, p = _bare(tmp_path, clock)
    p.ws = FakeWs()
    c.coins.take_stake("123", "dmg", 50)
    bal = c.coins.balance
    p._unsynced["dmg"] = (50, clock[0])
    p._send({"type": "bet", "round": "123", "market": "dmg", "amount": 50})
    clock[0] += 3.0                                   # 队列里等了 3 秒
    p._pump(time.monotonic())                         # 这时才真正发出，并且读空了一次
    assert any('"bet"' in s for s in p.ws.sent)
    p._check_unsynced(clock[0])
    assert "dmg" in p._unsynced and c.coins.balance == bal
    clock[0] += 1.0
    p._pump(time.monotonic())
    p._check_unsynced(clock[0])
    assert "dmg" in p._unsynced and c.coins.balance == bal      # 发出后才 1 秒
    clock[0] += 1.5
    p._pump(time.monotonic())
    p._check_unsynced(clock[0])
    assert "dmg" not in p._unsynced                   # 发出 2.5 秒、读空过仍没有回显 → 才退


def test_flooded_socket_still_counts_as_drained(tmp_path):
    """每轮都读满 64 条（消息很多）：连续几轮读满也算读空过，M5 不会一直挂起。"""
    clock = [1000.0]
    c, p = _bare(tmp_path, clock)
    p.ws = FakeWs(flood=True)
    for i in range(party.FULL_DRAIN_ROUNDS):
        assert getattr(p, "_drained_t", 0.0) == 0.0
        clock[0] += 1
        p._pump(time.monotonic())
    assert p._drained_t == clock[0]
    assert p.ws.t == 0.5                              # 读完把超时还原


def test_party_key_persists_and_private(tmp_path):
    path = str(tmp_path / "party_key")
    k = party.load_key(path)
    assert len(k) == 32 and party.load_key(path) == k                 # 重启后还是同一把
    if os.name == "posix":
        assert os.stat(path).st_mode & 0o777 == 0o600
    assert party.load_key(None) != party.load_key(None)               # 没有路径：每次随机（只在内存）


def test_restart_replaces_ghost_via_saved_key(tmp_path, relay):
    url = relay.start()
    w = {"members": ["Ann", "Bob"]}
    a = Cli(url, "Ann", tmp_path, w)
    b = Cli(url, "Bob", tmp_path, w)
    try:
        assert p2_ready([a, b])
        ghost_core = room(relay)
        # Bob 崩溃：连接留在中转里（不关），重启后是新进程（新 id），同一把本机密钥
        b.p._halt.set()
        b2 = Cli(url, "Bob", tmp_path, w, start=False)
        b2.p._sk = b.p._sk
        assert b2.p.me != b.p.me
        b2.p.start()
        assert wait(lambda: len(b2.p.proto2_peers()) == 2 and b2.p.error == "")
        assert wait(lambda: len([p for p in a.p.peers if p.get("pid") == b.pid]) == 1
                    and any(p["id"] == b2.p.me for p in a.p.peers))
        assert all("sk" not in p for p in ghost_core.peers())
        b2.stop()
    finally:
        a.stop(); b.stop()


def test_fingerprint_ignores_tarot():
    class TarotLib(FakeLib):
        def __init__(self, songs, drawn):
            super().__init__(songs)
            self.drawn = drawn

        def scene_tracks(self, s):                    # 今天抽到的塔罗优先（每个人自己随机）
            return [self.drawn] if s == "rift" else []

        def base_tracks(self, s):
            return list(self.songs) if s == "rift" else []

        def base_fallback(self, s):
            return None
    cfg = config.load(os.path.join(ROOT, "config.toml"))
    a = party.setup_fingerprint(cfg, TarotLib(["1", "2"], "1"), "netease")
    b = party.setup_fingerprint(cfg, TarotLib(["1", "2"], "2"), "netease")
    c = party.setup_fingerprint(cfg, TarotLib(["1", "3"], "1"), "netease")
    assert a == b and a != c


def test_baseline6_not_in_party_is_not_offline(tmp_path):
    """基线 bug #6：从没进组排房间（所以从没连过中转）时，押注原因是 solo，不是 offline（界面上的「重连中 · 连接已断开」）。"""
    a = Cli("http://127.0.0.1:9", "Ann", tmp_path, {"members": []}, start=False)
    assert a.p.party_id == "" and a.p.ws is None
    assert a.p.window_reason() == "solo"
    assert a.p.party_view()["bets"]["reason"] == "solo"
    with pytest.raises(C.CoinError) as e:                 # 下注入口和 window_reason 一致：没进房间 = closed，不是 offline
        a.p.bet_place("dmg", 10)
    assert e.value.code == "closed"
    a.p.party_id, a.p.party_size = "lobby-1", 2           # 进了房间却连不上：才是 offline
    assert a.p.window_reason() == "offline"
