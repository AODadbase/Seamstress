"""小窗基类 MiniWindow 的生命周期（R-007 PR D1）：不抢焦点地建窗口、正在建时被关、退场兜底销毁、立即隐藏、
「显示时 / 隐藏时」钩子、拖动停 1 秒才存位置（键名 {KEY}_x / {KEY}_y、屏幕绝对坐标）、evaluate_js 合并、watch 循环随关闭退出。"""
from __future__ import annotations

import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import miniwin as M  # noqa: E402
from seamstress.miniwin import Rect  # noqa: E402
from tests import mini_fakes as F  # noqa: E402


class Demo(M.MiniWindow):
    KEY = "demo"
    PAGE = "demo.html"
    SIZE = (304, 368)
    EXIT_MS = {"user": 0.05, "phase": 0.02}

    def __init__(self, app):
        super().__init__(app)
        self.events = []

    def on_shown(self):
        self.events.append("shown")

    def on_hidden(self, why):
        self.events.append(("hidden", why))

    def open(self):
        with self.lock:
            self._gen += 1
            gen = self._gen
        return self._open(gen)


@pytest.fixture
def made(monkeypatch):
    return F.install(monkeypatch)


@pytest.fixture
def saved(monkeypatch):
    out = []
    monkeypatch.setattr(M.config_mod, "save_settings", lambda cfg, g, m: out.append(g))
    return out


@pytest.fixture
def mw(made, saved):
    d = Demo(F.fake_app())
    d.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
    d.client_fn = lambda: Rect(320, 180, 1280, 720)
    yield d
    d.hide()


def test_window_never_takes_focus_and_sits_next_to_the_client(mw, made):
    assert mw.open()
    kw = made[0].kw
    assert kw["focus"] is False and kw["on_top"] is True and kw["frameless"] and not kw["resizable"]
    assert (kw["width"], kw["height"]) == (304, 368) and (kw["x"], kw["y"]) == (1608, 180)
    assert made[0].url.endswith("/demo.html") and mw.events == ["shown"]


def test_remembered_position_wins_over_the_client(mw, made):
    mw.g.update(demo_x=50, demo_y=60)
    mw.open()
    assert (made[0].kw["x"], made[0].kw["y"]) == (50, 60)


def test_no_screens_means_pywebview_centers_it(mw, made):
    mw.screens_fn = lambda: []
    mw.open()
    assert made[0].kw["x"] is None and made[0].kw["y"] is None


def test_closed_while_being_created_is_destroyed(monkeypatch, saved):
    made = F.install(monkeypatch, delay=0.3)
    d = Demo(F.fake_app())
    d.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
    t = threading.Thread(target=d.open)
    t.start()
    time.sleep(0.05)
    d.close("phase")                                   # 还没建好：作废
    t.join()
    assert d.win is None and made[0].destroyed and d.events == []


def test_close_lets_the_page_play_its_exit_then_destroys(mw, made):
    mw.open()
    mw._on_loaded()
    mw.close("user")
    mw.close("user")                                   # 幂等
    assert F.wait_until(lambda: any("miniClose('user')" in j for j in made[0].js))
    assert not made[0].destroyed and mw.closing == "user"
    assert F.wait_until(lambda: made[0].destroyed, timeout=1.0)
    assert mw.win is None and mw.events == ["shown", ("hidden", "user")]
    assert sum("miniClose" in j for j in made[0].js) == 1


def test_hide_is_immediate(mw, made):
    mw.open()
    mw.hide()
    assert made[0].destroyed and mw.win is None and mw.events[-1] == ("hidden", "hide")


def test_closed_by_the_system_calls_the_hidden_hook(mw, made):
    mw.open()
    made[0].events.closed.fire()
    assert mw.win is None and mw.events[-1] == ("hidden", "closed")


def test_position_is_saved_once_after_dragging_stops(mw, made, saved, monkeypatch):
    monkeypatch.setattr(M, "MOVE_SAVE_SECS", 0.1)
    mw.open()
    for i in range(5):
        made[0].events.moved.fire(100 + i, 200 + i)
        time.sleep(0.02)
    assert F.wait_until(lambda: saved, timeout=1.0)
    time.sleep(0.15)
    assert saved == [{"demo_x": 104, "demo_y": 204}]


def test_no_evaluate_js_before_the_page_loaded(mw, made):
    mw.open()
    assert mw._js("x()") is False
    time.sleep(0.05)
    assert made[0].js == []


def test_evaluate_js_is_coalesced_while_one_is_in_flight(mw, made):
    """WebView2 卡住时（evaluate_js 同步等页面）：在路上的那条回来之前只留最新一条，不会一条一个线程地堆起来。"""
    mw.open()
    mw._on_loaded()
    made[0].js_delay = 0.15
    before = threading.active_count()
    for i in range(20):
        mw._js(f"push({i})")
    assert threading.active_count() - before <= 1
    assert F.wait_until(lambda: made[0].js and made[0].js[-1] == "push(19)", timeout=2.0)
    assert made[0].js == ["push(0)", "push(19)"]


def test_watch_loop_stops_when_the_window_goes_away(mw):
    mw.open()
    n = []
    t = mw.watch(lambda: n.append(1), 0.02, name="t")
    assert F.wait_until(lambda: len(n) >= 3)
    mw.hide()
    t.join(0.5)
    assert not t.is_alive()
    k = len(n)
    time.sleep(0.1)
    assert len(n) == k
    assert not [th for th in threading.enumerate() if th.name.startswith("mini-demo-t")]


def test_watch_wakes_early_on_the_event(mw):
    mw.open()
    ev = threading.Event()
    n = []
    mw.watch(lambda: n.append(time.monotonic()), 5.0, name="w", wake=ev)
    t0 = time.monotonic()
    ev.set()
    assert F.wait_until(lambda: n, timeout=1.0) and n[0] - t0 < 0.5


def test_opacity_is_fixed_unless_the_subclass_opts_in(mw):
    assert mw.opacity() == 1.0
    mw.OPACITY_SETTING = True
    mw.g["demo_opacity"] = 0.1
    assert mw.opacity() == 0.4


def test_reset_position_clears_both_keys(mw, saved):
    mw.reset_position()
    assert saved == [{"demo_x": None, "demo_y": None}]


def test_unavailable_without_a_window_toolkit(mw, made):
    mw.app.browser_mode = True
    assert not mw.open() and not made
