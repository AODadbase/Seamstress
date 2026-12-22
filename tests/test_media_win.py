"""2.4.1：seamstress/media_win.py（系统媒体控制）。在 CI / Linux 上没有 winrt：只测匹配规则、「读不到一律 None、不抛异常」和超时上限。"""
import builtins
import logging
import sys
import threading
import time

import pytest

from seamstress import media_win as mw


def test_app_match():
    assert mw._app_match("cloudmusic.exe", "cloudmusic.exe")
    assert mw._app_match("C:\\Program Files\\NetEase\\CloudMusic\\cloudmusic.exe", "CloudMusic.exe")
    assert mw._app_match("NetEase.CloudMusic_xyz!App", "cloudmusic.exe")
    assert not mw._app_match("Spotify.exe", "cloudmusic.exe")
    assert not mw._app_match("", "cloudmusic.exe") and not mw._app_match("x", "")


def test_not_windows_returns_none(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert mw.read("cloudmusic.exe") is None and mw.playing("cloudmusic.exe") is None


def test_missing_winrt_returns_none(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    real = builtins.__import__

    def no_winrt(name, *a, **k):
        if name.startswith("winrt"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_winrt)
    assert mw.read("cloudmusic.exe") is None


def test_errors_and_timeouts_return_none(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")

    async def boom(player, props=True):
        raise OSError("RPC unavailable")
    monkeypatch.setattr(mw, "_read", boom)
    assert mw.read("cloudmusic.exe") is None

    async def slow(player, props=True):
        import asyncio
        await asyncio.sleep(.5)
    monkeypatch.setattr(mw, "_read", slow)
    monkeypatch.setattr(mw, "TIMEOUT", .05)
    assert mw.read("cloudmusic.exe") is None


@pytest.fixture(autouse=True)
def _not_busy():
    mw._last_ok.clear()
    yield
    for _ in range(500):                                   # 这个测试留下的读取线程收尾（不影响下一个测试）
        if not mw._busy:
            break
        time.sleep(.01)


def test_blocking_read_is_bounded_and_not_stacked(monkeypatch):
    """第六轮审查阻断：WinRT 操作取消后还会继续等它结束（不可取消）。模拟一个卡住线程、不理取消的读取：
    read() 在 TIMEOUT 后返回 None；卡着期间再调直接返回 None，不再起新的读取线程；卡住的那个结束后又能正常读。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mw, "TIMEOUT", .2)
    gate, started = threading.Event(), []

    async def stuck(player, props=True):
        started.append(threading.current_thread().name)
        gate.wait(10)                                      # 阻塞整个线程（事件循环也卡住，取消不起作用）
        return mw.MediaState(playing=True)
    monkeypatch.setattr(mw, "_read", stuck)
    t = time.monotonic()
    assert mw.playing("cloudmusic.exe") is None
    assert time.monotonic() - t < .2 + .3
    n = threading.active_count()
    t = time.monotonic()
    assert mw.read("cloudmusic.exe") is None and mw.playing("cloudmusic.exe") is None
    assert time.monotonic() - t < .05                      # 卡着的时候立刻返回
    assert len(started) == 1 and threading.active_count() == n
    gate.set()
    for _ in range(200):
        if not mw._busy:
            break
        time.sleep(.01)
    assert mw.playing("cloudmusic.exe") is True and len(started) == 2


def test_playing_uses_fast_path(monkeypatch):
    """playing() 只读播放状态，不取曲目信息 / 进度（那两个是额外的 WinRT 异步调用）。"""
    monkeypatch.setattr(sys, "platform", "win32")
    seen = []

    async def fake(player, props=True):
        seen.append(props)
        return mw.MediaState(playing=False)
    monkeypatch.setattr(mw, "_read", fake)
    assert mw.playing("cloudmusic.exe") is False and seen == [False]
    assert mw.read("cloudmusic.exe").playing is False and seen == [False, True]


def test_missing_winrt_logs_real_error_once(monkeypatch, caplog):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mw, "_warned", False)

    async def no_mod(player, props=True):
        raise ImportError("DLL load failed while importing _winrt")
    monkeypatch.setattr(mw, "_read", no_mod)
    with caplog.at_level(logging.INFO, logger="seamstress.media_win"):
        assert mw.read("cloudmusic.exe") is None and mw.read("cloudmusic.exe") is None
    msgs = [r.getMessage() for r in caplog.records if "组件不可用" in r.getMessage()]
    assert len(msgs) == 1 and "DLL load failed" in msgs[0]


def test_session_aumids_logged_once(caplog):
    """第七轮审查 6：AUMID 记在 INFO（应用的日志文件只记 INFO 以上），每个只记一次。"""
    mw._seen_aumids.discard("NetEase.CloudMusic!App-test")
    with caplog.at_level(logging.INFO, logger="seamstress.media_win"):
        mw._note_aumid("NetEase.CloudMusic!App-test")
        mw._note_aumid("NetEase.CloudMusic!App-test")
    hits = [r for r in caplog.records if "NetEase.CloudMusic!App-test" in r.getMessage()]
    assert len(hits) == 1 and hits[0].levelno == logging.INFO


def test_stuck_worker_logged_once_at_info_and_reset_on_recovery(monkeypatch, caplog):
    """第七轮审查 7：读取线程卡住时在 INFO 记一次「媒体控制读取卡住，暂时按记的状态判断」（卡着期间再读不重复记）；
    恢复（又在时限内读完一次）后清掉，下次再卡住再记一次。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mw, "TIMEOUT", .1)
    monkeypatch.setattr(mw, "_stuck_noted", False)
    gate = threading.Event()

    async def stuck(player, props=True):
        gate.wait(10)
        return mw.MediaState(playing=True)

    def count():
        return sum(r.getMessage() == "媒体控制读取卡住，暂时按记的状态判断" and r.levelno == logging.INFO for r in caplog.records)

    def wait_idle():
        for _ in range(300):
            if not mw._busy:
                return
            time.sleep(.01)
    with caplog.at_level(logging.INFO, logger="seamstress.media_win"):
        monkeypatch.setattr(mw, "_read", stuck)
        assert mw.playing("cloudmusic.exe") is None        # 超时
        assert mw.playing("cloudmusic.exe") is None        # 还卡着（不起新线程）
        assert mw.playing("cloudmusic.exe") is None
        assert count() == 1
        gate.set()
        wait_idle()
        assert mw.playing("cloudmusic.exe") is True and count() == 1     # 恢复：不再记
        gate.clear()
        assert mw.playing("cloudmusic.exe") is None        # 又卡住：再记一次
        assert count() == 2
        gate.set()
        wait_idle()


# ---------- 第八轮审查 2：程序一启动就预读一次（音频线程启动还原时第一次读不超时） ----------
def test_prewarm_imports_then_reads_once(monkeypatch):
    import types
    monkeypatch.setattr(sys, "platform", "win32")
    for name in ("winrt", "winrt.windows", "winrt.windows.media", "winrt.windows.media.control"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    got = []
    monkeypatch.setattr(mw, "read", lambda player, props=True: got.append((player, props)))
    mw.prewarm()
    assert got == [("", False)]


def test_prewarm_harmless_without_winrt_or_off_windows(monkeypatch):
    got = []
    monkeypatch.setattr(mw, "read", lambda *a, **k: got.append(1))
    monkeypatch.setattr(sys, "platform", "darwin")
    mw.prewarm()
    monkeypatch.setattr(sys, "platform", "win32")
    real = builtins.__import__

    def no_winrt(name, *a, **k):
        if name.startswith("winrt"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_winrt)
    mw.prewarm()
    assert got == []


def test_app_prewarms_media_on_daemon_thread(monkeypatch):
    from seamstress import app
    monkeypatch.setattr(app.sys, "platform", "win32")
    done = threading.Event()

    def boom():
        done.set()
        raise RuntimeError("winrt 坏了")
    monkeypatch.setattr(mw, "prewarm", boom)
    t = app._prewarm_media()
    assert t is not None and t.daemon
    t.join(2)
    assert done.is_set() and not t.is_alive()             # 出错也只是记日志，不抛到主线程
    monkeypatch.setattr(app.sys, "platform", "darwin")
    assert app._prewarm_media() is None


def test_main_prewarms_before_app_starts():
    import inspect
    from seamstress import app
    src = inspect.getsource(app.main)
    assert src.index("_prewarm_media()") < src.index("App().run()")


def _hold_busy(monkeypatch, props_seen=None):
    """起一个卡住的读取（占着 _busy），返回放开它的 Event。"""
    gate = threading.Event()

    async def stuck(player, props=True):
        if props_seen is not None:
            props_seen.append(props)
        gate.wait(10)
        return mw.MediaState(playing=True)
    monkeypatch.setattr(mw, "_read", stuck)
    return gate


def test_busy_returns_fresh_cached_state_without_stuck_log(monkeypatch, caplog):
    """PR D 复审 5：识别线程正在读（占着 _busy）时，PR B 的暂停判断拿 0.5 秒内读成功过的那份，不返回 None、也不记「读取卡住」。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mw, "TIMEOUT", .3)
    monkeypatch.setattr(mw, "_stuck_noted", False)

    async def ok(player, props=True):
        return mw.MediaState(title="song", playing=False)
    monkeypatch.setattr(mw, "_read", ok)
    st = mw.read("cloudmusic.exe")
    assert st.playing is False
    gate = _hold_busy(monkeypatch)
    th = threading.Thread(target=mw.read, args=("cloudmusic.exe",), daemon=True)   # 另一个线程（识别线程）的读取卡着
    th.start()
    for _ in range(100):
        if mw._busy:
            break
        time.sleep(.005)
    with caplog.at_level(logging.DEBUG, logger="seamstress.media_win"):
        assert mw.playing("cloudmusic.exe") is False                 # 快路径也可以用带曲目信息的那份
        assert mw.read("cloudmusic.exe") is st
        assert mw.read("Spotify.exe") is None                        # 别的播放器：没有缓存
    assert not [r for r in caplog.records if r.getMessage() == mw.STUCK_MSG]
    gate.set()
    th.join(2)


def test_busy_stale_cache_none_and_stuck_only_after_timeout(monkeypatch, caplog):
    """缓存超过 0.5 秒不用；另一个读取还没超过 TIMEOUT 时不算卡住（不记日志），超过了才记「读取卡住」。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mw, "TIMEOUT", .3)
    monkeypatch.setattr(mw, "_stuck_noted", False)
    mw._last_ok[("cloudmusic.exe", True)] = (mw.MediaState(playing=True), time.monotonic() - 1.0)
    seen = []
    gate = _hold_busy(monkeypatch, seen)
    th = threading.Thread(target=mw.read, args=("cloudmusic.exe",), daemon=True)
    th.start()
    for _ in range(100):
        if mw._busy:
            break
        time.sleep(.005)
    with caplog.at_level(logging.INFO, logger="seamstress.media_win"):
        assert mw.read("cloudmusic.exe") is None                     # 缓存太旧
        assert not [r for r in caplog.records if r.getMessage() == mw.STUCK_MSG]
        time.sleep(.35)
        assert mw.read("cloudmusic.exe") is None                     # 那次读已经超过 TIMEOUT：真的卡住
        assert len([r for r in caplog.records if r.getMessage() == mw.STUCK_MSG]) == 1
    assert len(seen) == 1                                            # 没有叠读取线程
    gate.set()
    th.join(2)


def test_props_request_does_not_get_fast_path_cache(monkeypatch):
    """要曲目信息的读取（识别线程）不拿快路径（没有歌名 / 进度）的缓存。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mw, "TIMEOUT", .3)
    mw._last_ok[("cloudmusic.exe", False)] = (mw.MediaState(playing=True), time.monotonic())
    gate = _hold_busy(monkeypatch)
    th = threading.Thread(target=mw.read, args=("cloudmusic.exe", False), daemon=True)
    th.start()
    for _ in range(100):
        if mw._busy:
            break
        time.sleep(.005)
    assert mw.read("cloudmusic.exe", props=True) is None
    assert mw.read("cloudmusic.exe", props=False).playing is True
    gate.set()
    th.join(2)
