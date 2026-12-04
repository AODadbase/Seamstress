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
