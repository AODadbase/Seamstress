"""退出 Seamstress 时网易云必须停声（George 12-20：退出后进程没了，网易云还在放）。

日志证据：三次退出都是"正在退出…"之后 15 秒"退出超时，强制结束进程"，中间音频线程一行收尾都没有 ——
退出卡在让音频线程收尾之前的某一步（恢复网易云窗口要同步等网易云的界面线程），强制结束时网易云还在放。
"""
import json
import sys
import threading
import time
import types

import pytest

from seamstress import app, audio, netease


@pytest.fixture(autouse=True)
def _no_live_hard_exit_timer(module_threading):
    """App.shutdown 会起一个 15 秒后 os._exit(0) 的兜底定时器（app.py _hard_exit）。在测试里它会在别的用例跑到一半时
    以 0 码杀掉整个 pytest（12-20 CI 假绿）。这里让 app 看到的 Timer 记下自己，用例结束时全部取消并等它退出，
    再断言没有残留的定时器线程。"""
    made = []

    class _Timer(threading.Timer):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            made.append(self)
    module_threading(app, Timer=_Timer)
    yield made
    for t in made:
        t.cancel()
    for t in made:
        if t.is_alive():
            t.join(1)
    assert not [t for t in made if t.is_alive()], "用例结束后还有 app 的定时器线程活着"


def test_shutdown_hard_exit_timer_is_cancelled_after_test(_no_live_hard_exit_timer, monkeypatch):
    """钉住上面的保护：shutdown 真的起了兜底定时器，而它被本文件的夹具接住了（不是漏到进程里的真定时器）。"""
    monkeypatch.setattr(netease, "uncloak_all", lambda *a, **k: None)
    monkeypatch.setattr(app.updater, "launch_pending", lambda: False)
    _bare_app([]).shutdown()
    assert [t.interval for t in _no_live_hard_exit_timer] == [15]


@pytest.fixture(autouse=True)
def _fresh_netease(monkeypatch):
    monkeypatch.setattr(netease, "launched_by_us", None)
    monkeypatch.setattr(netease, "commanded", False)
    monkeypatch.setattr(netease, "exiting", False)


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
    # 第七轮审查 4：先暂停（ext_pause_verified 自己确认在放、按了会等渐弱），再还原音量——不再先还原（会比用户设的大声响一阵）
    assert e.backend.calls == ["pause_verified", "restore", "shutdown"] and e.restored


def test_backend_without_verified_pause_still_waits_fade_before_restoring(monkeypatch):
    """没有 ext_pause_verified 的后端：按暂停、等渐弱过去、再还原音量，退出时不出声。"""
    slept = []
    monkeypatch.setattr(audio.time, "sleep", lambda s: slept.append(s))
    netease.commanded = True
    e = _engine()
    e.backend.ext_pause_verified = None
    e.backend.FADE_SECS = 1.5
    e._hard_restore()
    assert e.backend.calls == ["pause", "restore", "shutdown"] and slept == [1.5]
    assert e.backend.pause_sent and e.restored


# ---------- 第七轮审查 2：Mac 上音量 0 时退出，网易云没有声音 ----------
class _FakeTap:
    def __init__(self, events):
        self.events, self.alive, self.pids = events, True, [7]

    def set(self, g):
        self.events.append(("gain", g))

    def close(self):
        self.events.append("close")
        self.alive = False


@pytest.mark.parametrize("sounding,want_sleep", [(True, True), (False, False)])
def test_hard_restore_at_gain_zero_pauses_before_restoring(monkeypatch, sounding, want_sleep):
    """Mac：tap 的音量表读增益之前的原始峰值，不用先还原就知道它在不在放 → 先暂停（tap 还压在 0）、等渐弱过去，再关 tap。
    以前 MacBackend 没有 _ext_quiet，走「先还原（关 tap = 原音量）、再暂停」：音量 0 时退出，网易云以原音量响一下。"""
    from seamstress import volume_mac
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    events = []
    b = volume_mac.MacBackend({"mac_external_player": "NeteaseMusic"})
    b.ext_tap = _FakeTap(events)
    monkeypatch.setattr(b, "_check", lambda tap: tap if tap and tap.alive else None)
    b.ext_set_gain(0.0)
    reads = iter([sounding, False])
    monkeypatch.setattr(b, "_sounding", lambda secs=.5: (events.append("meter"), next(reads))[1])
    monkeypatch.setattr(b, "_media_key", lambda: events.append("press"))
    monkeypatch.setattr(audio.time, "sleep", lambda secs: events.append(("sleep", secs)))
    netease.commanded = True
    e = audio.AudioEngine.__new__(audio.AudioEngine)
    e.backend, e.sfx_chan, e.current = b, None, None
    monkeypatch.setattr(e, "_stop_local", lambda: None)
    e._hard_restore()
    assert events[0] == ("gain", 0.0) and events[-1] == "close" and e.restored
    assert [x for x in events if isinstance(x, tuple) and x[0] == "gain"] == [("gain", 0.0)]   # 关 tap 之前一直压在 0
    if want_sleep:
        assert events[1:] == ["meter", "press", "meter", ("sleep", b.FADE_SECS), "close"], events
    else:
        assert events[1:] == ["meter", "close"], events                                      # 本来就没在出声：不按、不等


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


def _fake_volume_win(monkeypatch, sounding):
    pressed = []
    fake = types.ModuleType("seamstress.volume_win")
    fake.press_play_pause = lambda: pressed.append(1)
    fake.ext_sounding_now = lambda general, fallback=None: sounding
    monkeypatch.setitem(__import__("sys").modules, "seamstress.volume_win", fake)
    monkeypatch.setattr(app.sys, "platform", "win32")
    return pressed


def _emerg_app(pause_sent=False):
    a = app.App.__new__(app.App)
    a.cfg = types.SimpleNamespace(general={})
    a.engine = types.SimpleNamespace(restored=False, backend=types.SimpleNamespace(pause_sent=pause_sent))
    return a


@pytest.mark.parametrize("sounding,expect", [(True, [1]), (None, [1]), (False, [])])
def test_emergency_pause_only_when_sounding_or_unknown(monkeypatch, sounding, expect):
    """兜底不盲按：读到没声就不按（按了反而会开始放）；有声或读不到才按。"""
    pressed = _fake_volume_win(monkeypatch, sounding)
    netease.commanded = True
    _emerg_app()._emergency_stop()
    assert pressed == expect


def test_emergency_restores_volume_only_after_pressing(monkeypatch):
    """第六轮审查 2：系统媒体控制说在放（ext_sounding_now 返回 True、音量还没还原）：先按暂停、等渐弱，再 ext_restore_now。"""
    pressed = _fake_volume_win(monkeypatch, True)
    vw = __import__("sys").modules["seamstress.volume_win"]
    seq = []
    vw.press_play_pause = lambda: seq.append("press")
    vw.ext_restore_now = lambda general: seq.append("restore")
    monkeypatch.setattr(app.time, "sleep", lambda s: seq.append(("sleep", s)))
    netease.commanded = True
    _emerg_app()._emergency_stop()
    assert seq == ["press", ("sleep", 1.5), "restore"] and not pressed


@pytest.mark.parametrize("state", [True, False, None, "junk"])
def test_emergency_passes_stuck_engine_state_as_fallback(monkeypatch, state):
    """第七轮审查 5：兜底把卡住的音频线程记的 _ext_state（bool）交给 ext_sounding_now 当后备（读不到媒体控制、音量又很小时用）。"""
    _fake_volume_win(monkeypatch, False)
    vw = __import__("sys").modules["seamstress.volume_win"]
    got = []
    vw.ext_sounding_now = lambda general, fallback=None: got.append(fallback) or False
    netease.commanded = True
    a = _emerg_app()
    a.engine.backend._ext_state = state
    a._emergency_stop()
    assert got == [state if isinstance(state, bool) else None]


def test_emergency_does_not_press_again_after_audio_thread_paused(monkeypatch):
    """音频线程已经按过暂停、只是还没来得及置 restored：兜底再按会切回播放。"""
    pressed = _fake_volume_win(monkeypatch, True)
    netease.commanded = True
    _emerg_app(pause_sent=True)._emergency_stop()
    assert pressed == []


def test_no_emergency_when_audio_finished(monkeypatch):
    monkeypatch.setattr(netease, "quit_player", lambda: (_ for _ in ()).throw(AssertionError("不该再关")))
    netease.launched_by_us = True
    a = _emerg_app()
    a.engine.restored = True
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


def test_no_cloak_after_exit_started(monkeypatch):
    """退出开始后，换歌线程不能在恢复窗口之后又把网易云藏起来（记录已清空，就会一直看不见）。"""
    monkeypatch.setattr(netease, "_cloak_api", lambda: (_ for _ in ()).throw(AssertionError("不该再隐身")))
    monkeypatch.setattr(netease, "_start_cloak_watch", lambda: None)
    netease.exiting = True
    netease._cloak(12345)


# ---------- 真实的 ext_pause_verified：用假音量表模拟网易云 ----------
class _Player:
    """假网易云：playing 时峰值 0.5；按暂停后 fade 秒内线性渐弱再静音；stuck=True 时媒体键不起作用。"""
    def __init__(self, playing=True, fade=0.5, stuck=False):
        self.playing, self.fade, self.stuck, self.presses, self.paused_at = playing, fade, stuck, 0, None

    def press(self):
        self.presses += 1
        if self.stuck:
            return
        if self.playing:
            self.playing, self.paused_at = False, time.monotonic()
        else:
            self.playing, self.paused_at = True, None

    def peak(self):
        if self.playing:
            return 0.5
        if self.paused_at is not None:
            left = self.fade - (time.monotonic() - self.paused_at)
            return max(0.0, 0.5 * left / self.fade) if left > 0 else 0.0
        return 0.0


def _real_backend(monkeypatch, player):
    from seamstress import volume_win as vw
    b = vw.WinBackend.__new__(vw.WinBackend)
    b.FADE_SECS = 0.6
    meter = types.SimpleNamespace(GetPeakValue=player.peak)
    monkeypatch.setattr(vw, "press_play_pause", player.press)
    pycaw_pkg = types.ModuleType("pycaw")
    pycaw_mod = types.ModuleType("pycaw.pycaw")
    pycaw_mod.IAudioMeterInformation = object
    pycaw_pkg.pycaw = pycaw_mod
    monkeypatch.setitem(__import__("sys").modules, "pycaw", pycaw_pkg)
    monkeypatch.setitem(__import__("sys").modules, "pycaw.pycaw", pycaw_mod)
    sess = types.SimpleNamespace(_ctl=types.SimpleNamespace(QueryInterface=lambda i: meter))
    b._ext = lambda: [sess]
    return b


def test_pause_verified_presses_once_through_fade(monkeypatch):
    """PM 复现的 bug：渐弱中复查读到声音就补按 → 按回播放。现在只按一次，结束时不在播放。"""
    p = _Player(fade=0.5)
    _real_backend(monkeypatch, p).ext_pause_verified()
    assert p.presses == 1 and not p.playing


def test_pause_verified_does_not_press_when_already_silent(monkeypatch):
    p = _Player(playing=False)
    b = _real_backend(monkeypatch, p)
    b.ext_pause_verified()
    assert p.presses == 0 and not p.playing and not b.pause_sent


def test_pause_verified_warns_when_media_key_ignored(monkeypatch, caplog):
    p = _Player(stuck=True)
    b = _real_backend(monkeypatch, p)
    with caplog.at_level("WARNING"):
        b.ext_pause_verified()
    assert p.presses == 1 and b.pause_sent                       # 不补按
    assert any("一直在出声" in r.getMessage() for r in caplog.records)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 没有 fork")
def test_forked_child_exits_normally_under_os_exit_guard():
    """conftest 的 os._exit 保护只管 pytest 主进程，fork 子进程正常结束仍是 0。"""
    import multiprocessing as mp
    p = mp.get_context("fork").Process(target=int)
    p.start()
    p.join(10)
    assert p.exitcode == 0


# ---------- 第八轮审查 1：Mac 上停歌后马上退出，不再按一次（按回播放） ----------
def _mac_backend(monkeypatch, events, after_press=False):
    from seamstress import volume_mac
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    b = volume_mac.MacBackend({"mac_external_player": "NeteaseMusic"})
    b.ext_tap = _FakeTap(events)
    monkeypatch.setattr(b, "_check", lambda tap: tap if tap and tap.alive else None)
    b.ext_set_gain(0.0)
    state = {"sounding": True}

    def press():
        events.append("press")
        state["sounding"] = after_press
    monkeypatch.setattr(b, "_sounding", lambda secs=.5: (events.append("meter"), state["sounding"])[1])
    monkeypatch.setattr(b, "_media_key", press)
    monkeypatch.setattr(b, "_menu_pause", lambda: False)
    return b


def test_mac_quit_right_after_stop_waits_fade_without_pressing(monkeypatch):
    """Mac：停歌（按了暂停，网易云在渐弱）0.1 秒后退出：以前音量表（增益之前的原始峰值）听到渐弱 → 再按一次 = 按回播放。
    现在不看、不按，等渐弱过去（FADE_SECS + 0.3 − 0.1）再关 tap；关 tap 之前增益一直是 0。"""
    events = []
    b = _mac_backend(monkeypatch, events)
    clock = [100.0]
    monkeypatch.setattr(audio.time, "monotonic", lambda: clock[0])
    from seamstress import volume_mac
    monkeypatch.setattr(volume_mac.time, "monotonic", lambda: clock[0])
    e = audio.AudioEngine.__new__(audio.AudioEngine)
    e.backend, e.sfx_chan, e.current = b, None, None
    e._mark_ext_paused(b.ext_pause())                     # _stop_external 的那一下
    assert events.count("press") == 1 and b._paused_at == 100.0
    events.clear()
    clock[0] += .1
    monkeypatch.setattr(audio.time, "sleep", lambda secs: events.append(("sleep", round(secs, 2))))
    monkeypatch.setattr(e, "_stop_local", lambda: None)
    netease.commanded = True
    e._hard_restore()
    assert events == [("sleep", round(b.FADE_SECS + .2, 2)), "close"], events
    assert e.restored and b.pause_sent


def test_mac_pause_that_failed_is_retried_at_quit(monkeypatch):
    """Mac：暂停没成功（媒体键被接走、没有辅助功能权限 → 一直静音 _keep_muted）：不算按过，退出时照常再试一次。"""
    events = []
    b = _mac_backend(monkeypatch, events, after_press=True)
    e = audio.AudioEngine.__new__(audio.AudioEngine)
    e.backend, e.sfx_chan, e.current = b, None, None
    e._mark_ext_paused(b.ext_pause())
    assert b._keep_muted and b._paused_at is None
    events.clear()
    monkeypatch.setattr(audio.time, "sleep", lambda secs: events.append(("sleep", secs)))
    monkeypatch.setattr(e, "_stop_local", lambda: None)
    netease.commanded = True
    e._hard_restore()
    assert events[:2] == ["meter", "press"], events


@pytest.mark.parametrize("platform", ["darwin", "win32"])
@pytest.mark.parametrize("lowered", [True, False])
def test_quit_player_waits_fade_before_restoring_when_lowered(monkeypatch, lowered, platform):
    """第八轮审查 8：网易云是我们打开的（退出时关掉它）、音量压低着：关掉之后等渐弱过去再在 shutdown 里还原音量。没压低：不等。
    第九轮审查 3：只有 Mac（osascript quit）会渐弱；Windows 的 quit_player 是 terminate()，进程直接没了，不等。"""
    monkeypatch.setattr(audio.sys, "platform", platform)
    seq = []
    monkeypatch.setattr(netease, "quit_player", lambda: seq.append("quit"))
    monkeypatch.setattr(audio.time, "sleep", lambda s: seq.append(("sleep", s)))
    netease.launched_by_us = True
    e = _engine()
    e.backend.FADE_SECS = 1.5
    e.backend.ext_lowered = lambda: lowered
    e.backend.shutdown = lambda: seq.append("shutdown")
    e._hard_restore()
    assert seq == (["quit", ("sleep", 1.5), "shutdown"] if lowered and platform == "darwin" else ["quit", "shutdown"])
