"""R212 fix 4+: QA should-fix items (abort, lead-ins by band, bottom-two roast, names in the spoken language, macOS voices,
IPC timeout, no-zh note, invite permissions). Offline: fake discord module, fake TTS engine, fake IPC pipe."""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import test_r212_voice as T  # noqa: E402
from seamstress import commentary as C, tts, voice as V, voice_script as VS  # noqa: E402


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


def _wait_for(pred, t=5.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


# ================================================================ S1：中止
def _start(vc, rep):
    th = threading.Thread(target=vc.run, args=(rep,), daemon=True)
    th.start()
    return th


def test_abort_mid_play_stops_leaves_and_closes():
    lib = T.lib_with(hang=True)                     # 放不完：只有中止能让它停
    vc = T.cast(lib=lib)
    th = _start(vc, T.rift(8, win=True))
    assert _wait_for(lambda: any(e[0] == "play" for e in lib.log))
    t0 = time.monotonic()
    assert vc.abort("phase:ChampSelect", wait=3.0) is True
    th.join(3)
    assert not th.is_alive() and time.monotonic() - t0 < 2.0
    names = [e[0] for e in lib.log]
    assert names[-3:] == ["stop", "leave", "close"]
    assert vc.last["code"] == "aborted" and not vc.running


def test_abort_during_connect_and_during_stagger():
    lib = T.lib_with(connect_hang=True)
    vc = T.cast(lib=lib)
    th = _start(vc, T.rift(8, win=True))
    assert _wait_for(lambda: any(e[0] == "join" for e in lib.log))
    vc.abort("phase:GameStart", wait=3.0)
    th.join(3)
    assert vc.last["code"] == "aborted" and lib.log[-1][0] == "close"

    lib = T.lib_with()
    vc = T.cast(lib=lib)
    rep = T.rift(8, win=True)
    me = next(p for p in rep.players if p.me)
    rep.peers = {"0000", me.key}                     # 我排第二 → 先等 3 秒
    assert sorted(rep.peers).index(me.key) == 1
    th = _start(vc, rep)
    assert _wait_for(lambda: vc.running)
    time.sleep(0.3)
    t0 = time.monotonic()
    vc.abort("phase:ChampSelect", wait=3.0)
    th.join(3)
    assert time.monotonic() - t0 < 1.0 and vc.last["code"] == "aborted"
    assert not any(e[0] == "login" for e in lib.log)     # 还没连网关就停了


def test_quit_abort_finishes_within_about_two_seconds_even_if_leave_hangs():
    lib = T.lib_with(hang=True)

    class SlowVC(T.FakeVC):
        async def disconnect(self, force=False):
            self.lib.log.append(("leave",))
            await asyncio.sleep(30)
    lib.vc = SlowVC(lib, hang=True)
    vc = T.cast(lib=lib)
    th = _start(vc, T.rift(8, win=True))
    assert _wait_for(lambda: any(e[0] == "play" for e in lib.log))
    t0 = time.monotonic()
    vc.abort("quit", wait=2.5, quick=True)
    took = time.monotonic() - t0
    th.join(1)
    assert not th.is_alive() and took < 2.3
    assert [e[0] for e in lib.log][-2:] == ["leave", "close"]


def test_abort_without_a_broadcast_is_a_no_op_and_phases_filter():
    vc = T.cast()
    assert vc.abort("quit", wait=1.0) is False
    hits = []
    vc.abort = lambda why="", wait=0.0, quick=False: hits.append(why)
    for ph in ("Lobby", "Matchmaking", "ReadyCheck", "EndOfGame", "ChampSelect", "GameStart", "InProgress"):
        vc.on_phase(ph)
    assert hits == ["phase:ChampSelect", "phase:GameStart", "phase:InProgress"]


def test_broadcast_cancel_before_start_and_after_end():
    ev = threading.Event()
    ev.set()
    lib = T.lib_with()
    assert V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 5, lib=lib, ctl={"abort": ev}) == "aborted"
    assert V.cancel({}, "x") is False
    ctl = {"abort": threading.Event()}
    assert V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 5, lib=T.lib_with(), ctl=ctl) == "ok"
    assert V.cancel(ctl, "late") is False                 # 已经结束：什么也不做


def test_app_wires_abort_into_phase_changes_and_shutdown():
    src = open(os.path.join(os.path.dirname(HERE), "seamstress", "app.py"), encoding="utf-8").read()
    assert "v.on_phase(ph)" in src
    assert 'self.voice.abort("quit", wait=2.5, quick=True)' in src
    assert src.index('self.voice.abort("quit"') < src.index("self.director.shutdown()")
    assert "aborted" in V.RESULTS
