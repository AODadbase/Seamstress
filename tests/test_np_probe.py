"""PR D：np_probe（识别线程）和 media_win 新增的 pos_at / can_seek。
识别顺序：系统媒体控制（GSMTC）→ 窗口标题 → 都没有时调用方按时间算；读卡住时不叠线程；没人要了线程自己停。"""
import asyncio
import datetime as dt
import logging
import sys
import threading
import time
import types

import pytest

from seamstress import media_win as mw
from seamstress import np_probe as npp


class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def st(title="Awaken", artist="Valerie", playing=True, position=10.0, duration=200.0, at=100.0, pos_at=None):
    return mw.MediaState(title=title, artist=artist, playing=playing, position=position, duration=duration,
                         at=at, pos_at=pos_at if pos_at is not None else at)


def test_gsmtc_first_title_only_when_gsmtc_missing():
    clk = Clock()
    media = [st()]
    titles = []
    p = npp.NowPlayingProbe("cloudmusic.exe", read_media=lambda: media[0],
                            read_title=lambda: titles.append(clk.t) or "Awaken - Valerie", clock=clk)
    r = p.poll_once()
    assert r.source == "gsmtc" and r.title == "Awaken" and r.position == 10.0 and titles == []
    assert p.latest() is r and p.latest_gsmtc() is r and p.ok_since(99.0)
    media[0] = None                                         # GSMTC 读不到 → 窗口标题
    clk.t = 101.0
    r2 = p.poll_once()
    assert r2.source == "title" and r2.window == "Awaken - Valerie" and r2.at == 101.0 and titles == [101.0]
    assert p.latest() is r2 and p.latest_gsmtc() is r          # 上一次的 GSMTC 读数还留着（估计结束时间用）
    clk.t = 101.2                                           # 窗口标题最多每 0.5 秒一次
    assert p.poll_once() is None and titles == [101.0]
    clk.t = 101.6
    assert p.poll_once().source == "title" and len(titles) == 2


def test_nothing_readable_means_time_fallback():
    clk = Clock()
    p = npp.NowPlayingProbe("x", read_media=lambda: None, read_title=lambda: None, clock=clk)
    assert p.poll_once() is None and p.latest() is None and not p.ok_since(0.0)


def test_read_errors_are_swallowed():
    def boom():
        raise OSError("RPC")
    p = npp.NowPlayingProbe("x", read_media=boom, read_title=boom, clock=Clock())
    assert p.poll_once() is None and p.latest() is None


def test_gsmtc_playing_state_without_title_counts():
    """GSMTC 有会话、读到「没在放」但没有歌名：也算读到了（单曲循环判断网易云离开这首要用）。"""
    p = npp.NowPlayingProbe("x", read_media=lambda: st(title="", playing=False), read_title=lambda: None, clock=Clock())
    r = p.poll_once()
    assert r.source == "gsmtc" and r.playing is False


def test_pos_now_extrapolates_only_while_playing():
    r = npp.Reading("gsmtc", position=10.0, pos_at=100.0, playing=True, at=100.5)
    assert r.pos_now(102.0) == pytest.approx(12.0)
    r.playing = False
    assert r.pos_now(102.0) == 10.0
    assert npp.Reading("title").pos_now(1.0) is None


def test_stuck_read_never_stacks_threads(monkeypatch):
    """读卡住（media_win 自己最多等 0.6 秒，但这里模拟整个读都卡着）：一直 want() 也只有一个读取线程。"""
    gate = threading.Event()
    calls = []

    def stuck():
        calls.append(1)
        gate.wait(5)
        return None
    p = npp.NowPlayingProbe("x", read_media=stuck, read_title=lambda: None)
    n0 = threading.active_count()
    for _ in range(20):
        p.want(fast=True)
        time.sleep(0.005)
    assert p.threads_started == 1 and threading.active_count() <= n0 + 1 and len(calls) == 1
    gate.set()


def test_thread_stops_when_nobody_wants_it(monkeypatch):
    monkeypatch.setattr(npp, "LINGER", 0.1)
    monkeypatch.setattr(npp, "FAST", 0.01)
    reads = []
    p = npp.NowPlayingProbe("x", read_media=lambda: reads.append(1) or st(), read_title=lambda: None)
    p.want(fast=True)
    for _ in range(200):
        if p._thread is None:
            break
        time.sleep(0.01)
    assert p._thread is None and reads
    n = len(reads)
    time.sleep(0.05)
    assert len(reads) == n                                   # 停了就不再读
    p.want(fast=True)                                        # 再要：起一个新的
    for _ in range(100):
        if len(reads) > n:
            break
        time.sleep(0.01)
    assert len(reads) > n and p.threads_started == 2


def test_audio_thread_never_blocks_on_probe():
    """want / latest 从不等读：读要 0.3 秒时 want() 也立刻返回。"""
    p = npp.NowPlayingProbe("x", read_media=lambda: time.sleep(0.3), read_title=lambda: None)
    t = time.monotonic()
    p.want()
    p.latest()
    p.want()
    assert time.monotonic() - t < 0.05


# ---------- media_win：pos_at（由 last_updated_time 推算）、can_seek（只记日志） ----------
def test_pos_at_from_last_updated_time():
    now = dt.datetime(2026, 12, 22, 12, 0, 10, tzinfo=dt.timezone.utc)
    assert mw.pos_at_from(500.0, now - dt.timedelta(seconds=3), now_utc=now) == pytest.approx(497.0)
    assert mw.pos_at_from(500.0, now + dt.timedelta(seconds=3), now_utc=now) == 500.0      # 在将来：不可信
    assert mw.pos_at_from(500.0, now - dt.timedelta(days=2), now_utc=now) == 500.0         # 太久：不可信
    assert mw.pos_at_from(500.0, None) == 500.0 and mw.pos_at_from(500.0, "x") == 500.0


def _fake_winrt(monkeypatch, sessions):
    class Status:
        PLAYING, PAUSED, STOPPED = 4, 5, 2

    class Manager:
        @staticmethod
        async def request_async():
            return types.SimpleNamespace(get_sessions=lambda: sessions)
    mod = types.ModuleType("winrt.windows.media.control")
    mod.GlobalSystemMediaTransportControlsSessionManager = Manager
    mod.GlobalSystemMediaTransportControlsSessionPlaybackStatus = Status
    for name in ("winrt", "winrt.windows", "winrt.windows.media"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "winrt.windows.media.control", mod)
    return Status


def _session(aumid, status, lut, can_seek):
    async def props():
        return types.SimpleNamespace(title="Awaken", artist="Valerie")
    tl = types.SimpleNamespace(position=dt.timedelta(seconds=42), end_time=dt.timedelta(seconds=210),
                               last_updated_time=lut)
    info = types.SimpleNamespace(playback_status=status,
                                 controls=types.SimpleNamespace(is_playback_position_enabled=can_seek))
    return types.SimpleNamespace(source_app_user_model_id=aumid, get_playback_info=lambda: info,
                                 try_get_media_properties_async=props, get_timeline_properties=lambda: tl)


def test_read_fills_pos_at_and_logs_can_seek(monkeypatch, caplog):
    Status = _fake_winrt(monkeypatch, [])
    lut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
    sess = [_session("NetEase.CloudMusic-test-pd!App", Status.PLAYING, lut, True)]
    _fake_winrt(monkeypatch, sess)
    mw._seek_noted.pop("NetEase.CloudMusic-test-pd!App", None)
    with caplog.at_level(logging.INFO, logger="seamstress.media_win"):
        s = asyncio.run(mw._read("cloudmusic.exe"))
        s2 = asyncio.run(mw._read("cloudmusic.exe"))
    assert s.title == "Awaken" and s.position == 42 and s.duration == 210 and s.playing is True
    assert s.pos_at == pytest.approx(time.monotonic() - 5, abs=0.5) and s.can_seek is True and s2.can_seek is True
    seek_logs = [r for r in caplog.records if "can_seek" in r.getMessage()]
    assert len(seek_logs) == 1 and seek_logs[0].levelno == logging.INFO      # 每个会话只记一次（变了再记）


def test_read_without_last_updated_time_uses_read_moment(monkeypatch):
    Status = _fake_winrt(monkeypatch, [])
    _fake_winrt(monkeypatch, [_session("cloudmusic.exe", Status.PAUSED, None, None)])
    s = asyncio.run(mw._read("cloudmusic.exe"))
    assert s.playing is False and s.pos_at == pytest.approx(time.monotonic(), abs=0.5) and s.can_seek is None


def test_docstrings_say_242():
    assert "2.4.1" not in (mw.__doc__ or "") and "2.4.2" in mw.__doc__
    import os
    req = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "requirements.txt"),
               encoding="utf-8").read()
    winrt_comment = next(ln for ln in req.splitlines() if "系统媒体控制" in ln)
    assert "2.4.2" in winrt_comment and "2.4.1" not in winrt_comment
