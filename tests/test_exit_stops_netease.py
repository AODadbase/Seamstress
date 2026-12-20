"""退出 Seamstress 时网易云必须停声（George 12-20：退出后进程没了，网易云还在放）。

日志证据：三次退出都是"正在退出…"之后 15 秒"退出超时，强制结束进程"，中间音频线程一行收尾都没有 ——
退出卡在让音频线程收尾之前的某一步（恢复网易云窗口要同步等网易云的界面线程），强制结束时网易云还在放。
"""
import json
import threading
import time
import types

import pytest

from seamstress import app, audio, netease


@pytest.fixture(autouse=True)
def _fresh_netease(monkeypatch):
    monkeypatch.setattr(netease, "launched_by_us", None)
    monkeypatch.setattr(netease, "commanded", False)


class _Backend:
    def __init__(self):
        self.calls = []

    def ext_restore(self):
        self.calls.append("restore")

    def ext_pause(self):
        self.calls.append("pause")

    def ext_pause_verified(self):
        self.calls.append("pause_verified")

    def shutdown(self):
        self.calls.append("shutdown")


def _engine():
    e = audio.AudioEngine.__new__(audio.AudioEngine)
    e.backend, e.sfx_chan, e.current = _Backend(), None, None
    return e


def test_ours_is_closed(monkeypatch):
    quit = []
    monkeypatch.setattr(netease, "quit_player", lambda: quit.append(1))
    netease.launched_by_us = True
    e = _engine()
    e._hard_restore()
    assert quit == [1] and e.restored


def test_commanded_but_not_ours_is_paused_and_verified(monkeypatch):
    """以前：launched_by_us 是 None（比如重启后没认出来）、当前又不是外部播放 → 什么都不做，网易云一直响。"""
    monkeypatch.setattr(audio.time, "sleep", lambda s: None)
    netease.commanded = True
    e = _engine()
    e._hard_restore()
    assert e.backend.calls == ["restore", "pause_verified", "shutdown"] and e.restored


def test_never_touched_netease_is_left_alone(monkeypatch):
    monkeypatch.setattr(netease, "quit_player", lambda: (_ for _ in ()).throw(AssertionError("不该关")))
    e = _engine()
    e._hard_restore()
    assert e.backend.calls == ["shutdown"] and e.restored


# ---------- 退出顺序：先停声，其他步骤卡住也不影响 ----------
class _Rec:
    def __init__(self, log, name, hang=None):
        self.log, self.name, self.hang = log, name, hang
        self.restored = False

    def __getattr__(self, attr):
        def f(*a, **k):
            self.log.append(f"{self.name}.{attr}")
            if attr == "join":
                self.restored = True
            return None
        return f


def _bare_app(order):
    a = app.App.__new__(app.App)
    a._shut = False
    a._exit_t0 = 0.0
    a.engine = _Rec(order, "engine")
    a.director = _Rec(order, "director")
    a.party = _Rec(order, "party")
    a.voice = None
    a.coinhub = _Rec(order, "coinhub")
    a.watcher = _Rec(order, "watcher")
    a.overlay = _Rec(order, "overlay")
    a._pull_ui_pending = lambda: None
    return a


def test_engine_told_to_stop_before_anything_that_can_hang(monkeypatch):
    order = []
    monkeypatch.setattr(netease, "uncloak_all", lambda *a, **k: order.append(("uncloak", k.get("timeout"))))
    monkeypatch.setattr(app.updater, "launch_pending", lambda: False)
    a = _bare_app(order)
    a.shutdown()
    assert order[0] == "engine.shutdown"
    assert order.index("engine.shutdown") < order.index(("uncloak", 2.0)) < order.index("party.stop")
    assert all(k == 2.0 for x in order if isinstance(x, tuple) for _, k in [x])   # 退出时恢复窗口都限时


def test_uncloak_gives_up_when_netease_hangs(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(netease.sys, "platform", "win32")
    monkeypatch.setattr(netease, "_uncloak_now", lambda reason="": gate.wait(10))
    t = time.monotonic()
    assert netease.uncloak_all("退出", timeout=0.2) is False
    assert time.monotonic() - t < 1
    gate.set()


def test_emergency_stop_when_audio_thread_did_not_finish(monkeypatch):
    quit = []
    monkeypatch.setattr(netease, "quit_player", lambda: quit.append(1))
    netease.launched_by_us = True
    a = app.App.__new__(app.App)
    a.engine = types.SimpleNamespace(restored=False)
    a._emergency_stop()
    a._emergency_stop()                          # 只做一次
    assert quit == [1]


def test_emergency_stop_presses_pause_for_commanded_player(monkeypatch):
    pressed = []
    fake = types.ModuleType("seamstress.volume_win")
    fake.press_play_pause = lambda: pressed.append(1)
    monkeypatch.setitem(__import__("sys").modules, "seamstress.volume_win", fake)
    monkeypatch.setattr(app.sys, "platform", "win32")
    netease.commanded = True
    a = app.App.__new__(app.App)
    a.engine = types.SimpleNamespace(restored=False)
    a._emergency_stop()
    assert pressed == [1]


def test_no_emergency_when_audio_finished(monkeypatch):
    monkeypatch.setattr(netease, "quit_player", lambda: (_ for _ in ()).throw(AssertionError("不该再关")))
    netease.launched_by_us = True
    a = app.App.__new__(app.App)
    a.engine = types.SimpleNamespace(restored=True)
    a._emergency_stop()


# ---------- "是我们打开的"跨重启保留 ----------
class _P:
    def __init__(self, pid, ct):
        self.pid, self.info = pid, {"name": "cloudmusic.exe", "create_time": ct}


def test_owner_survives_restart(monkeypatch, tmp_path):
    f = tmp_path / "netease_owner.json"
    monkeypatch.setattr(netease, "_owner_file", lambda: str(f))
    procs = [_P(100, 1700000000.123), _P(101, 1700000000.5)]
    netease._save_owner(procs)
    assert json.loads(f.read_text())
    monkeypatch.setattr(netease, "_player_procs", lambda: procs)
    netease.load_owner()                          # 新进程（更新重启 / Pengu 拉起）
    assert netease.launched_by_us is True


def test_owner_not_trusted_after_netease_restarted(monkeypatch, tmp_path):
    f = tmp_path / "netease_owner.json"
    monkeypatch.setattr(netease, "_owner_file", lambda: str(f))
    netease._save_owner([_P(100, 1700000000.123)])
    monkeypatch.setattr(netease, "_player_procs", lambda: [_P(100, 1800000000.0)])   # 同号不同启动时间：用户自己开的
    netease.load_owner()
    assert netease.launched_by_us is None and not f.exists()


def test_cloak_does_not_hold_lock_while_touching_window(monkeypatch, tmp_path):
    """隐身时改网易云窗口样式要同步等它的界面线程；拿着锁去等，退出时恢复窗口就跟着卡死。"""
    monkeypatch.setattr(netease, "_cloak_file", lambda: str(tmp_path / "cloak.json"))
    monkeypatch.setattr(netease, "_start_cloak_watch", lambda: None)
    held = []

    class U:
        def _get_ex(self, h, i):
            held.append(netease._CLOAK_LOCK.locked())
            return 0

        def _set_ex(self, h, i, v):
            held.append(netease._CLOAK_LOCK.locked())

        def SetLayeredWindowAttributes(self, *a):
            pass

        def SetWindowRgn(self, *a):
            pass
    monkeypatch.setattr(netease, "_cloak_api", lambda: U())
    fake_gdi = types.SimpleNamespace(CreateRectRgn=lambda *a: 0)
    import ctypes
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(gdi32=fake_gdi), raising=False)
    netease._cloak(12345)
    netease.forget_cloaked()
    assert held == [False, False]
