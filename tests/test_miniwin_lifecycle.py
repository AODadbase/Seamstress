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
    assert made[0].url.endswith("/demo.html?theme=") and mw.events == ["shown"]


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
    # 连续触发 5 次（中间不 sleep：Mac CI 机器慢，0.02 秒的 sleep 曾经睡过 0.1 秒的防抖窗口，存了两次）
    monkeypatch.setattr(M, "MOVE_SAVE_SECS", 0.3)
    mw.open()
    for i in range(5):
        made[0].events.moved.fire(100 + i, 200 + i)
    assert F.wait_until(lambda: saved, timeout=2.0)
    time.sleep(0.4)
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
    # 只看 push：加载后尺寸自检（_fit）过 FIT_WAIT 会直接 evaluate_js 量一次可见区，那一句不走 _js 合并，
    # 它和 push(19) 谁先到取决于机器快慢（12-28 PR 164 macOS CI：量可见区那句排到了 push(0) 和 push(19) 中间）
    pushes = lambda: [s for s in made[0].js if s.startswith("push(")]   # noqa: E731
    assert F.wait_until(lambda: pushes()[-1:] == ["push(19)"], timeout=2.0)
    assert pushes() == ["push(0)", "push(19)"]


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


# ---------------------------------------------------------------- CHECK-1 第 8 项：战报小窗的落点 / Mac 读法和 origin/main 一致（QA 低-6 / 低-7）
def _overlay(monkeypatch, screens, general, platform="linux"):
    import types
    from seamstress import overlay as O
    made = F.install(monkeypatch, screens=[types.SimpleNamespace(x=x, y=y, width=w, height=h) for x, y, w, h in screens])
    monkeypatch.setattr(O.config_mod, "save_settings", lambda *a, **k: None)
    monkeypatch.setattr(M.sys, "platform", platform)
    ov = O.Overlay(F.fake_app(general))
    ov.preview()
    return ov, made


@pytest.mark.parametrize("rem,want", [
    ((100, 200), (100, 200)),            # 记住的位置照用
    ((1800, 900), (1920 - 436, 1080 - 308)),   # 右下出屏：夹回（整屏、不留边）
    ((-500, -50), (0, 0)),               # 完全在屏外：夹到 screens[0] 的左上（旧版行为；改动前跳到右上角）
    ((2500, 300), (1920 - 436, 300)),    # 那块屏断开了：夹进 screens[0]（改动前落到右上角贴边）
])
def test_overlay_places_exactly_like_main(monkeypatch, rem, want):
    ov, made = _overlay(monkeypatch, [(0, 0, 1920, 1080)], {"overlay_x": rem[0], "overlay_y": rem[1]})
    try:
        assert (made[0].kw["x"], made[0].kw["y"]) == want
    finally:
        ov.hide()


def test_overlay_without_screens_keeps_the_remembered_xy(monkeypatch):
    ov, made = _overlay(monkeypatch, [], {"overlay_x": 2500, "overlay_y": 300})
    try:
        assert (made[0].kw["x"], made[0].kw["y"]) == (2500, 300)       # 改动前退回居中（None）
    finally:
        ov.hide()


def test_overlay_on_mac_reads_positions_like_main(monkeypatch):
    """Mac：战报小窗不传 screen=、moved 事件的 x / y 原样存（老用户存过的 overlay_x / _y 升级后不跳）。押注小窗照旧用全局坐标。"""
    import types
    from seamstress import overlay as O
    saved = []
    ov, made = _overlay(monkeypatch, [(0, 0, 1440, 900)], {"overlay_x": 100, "overlay_y": 200}, platform="darwin")
    monkeypatch.setattr(O.config_mod, "save_settings", lambda cfg, g, m: saved.append(g))
    monkeypatch.setattr(M, "MOVE_SAVE_SECS", 0.05)
    try:
        assert "screen" not in made[0].kw
        made[0].native = types.SimpleNamespace(frame=lambda: (_ for _ in ()).throw(AssertionError("不该读原生 frame")))
        made[0].events.moved.fire(300, 400)
        assert F.wait_until(lambda: saved, 1.0) and saved[-1] == {"overlay_x": 300, "overlay_y": 400}
    finally:
        ov.hide()
    d = Demo(F.fake_app({"demo_x": 10, "demo_y": 20}))
    d.screens_fn = lambda: [Rect(0, 0, 1440, 900)]
    d.client_fn = lambda: None
    assert d.open() and made[-1].kw.get("screen") is not None
    d.hide()


def test_webview_screens_are_logical_on_windows(monkeypatch):
    """review 建议 5：Windows 上 pywebview 的 Screen 是系统 DPI 下的原生像素，退回整屏时也换成逻辑坐标。"""
    import types
    F.install(monkeypatch, screens=[types.SimpleNamespace(x=0, y=0, width=2400, height=1350)])
    monkeypatch.setattr(M.sys, "platform", "win32")
    monkeypatch.setattr(M, "win_scale", lambda: 1.25)
    assert M.webview_screens() == [Rect(0, 0, 1920, 1080)]


# ---- R-007 PR D2：页面地址带主题（战报小窗 / 押注小窗两边都钉住） ----
@pytest.mark.parametrize("raw, want", [(None, ""), ("", ""), ("ink", "ink"), ("A", "ink"), ("blue-white", "blue-white"),
                                       ("B", "blue-white"), ("gwen", ""), ("nonsense", "")])
def test_both_mini_windows_carry_the_theme_in_their_url(tmp_path, raw, want):
    from seamstress import bets_mini, overlay
    g = {} if raw is None else {"ui_theme": raw}
    ov = overlay.Overlay(F.fake_app(dict(g)))
    bm = bets_mini.BetsMini(F.fake_app(dict(g)), note_dir=str(tmp_path))
    bm.threads = False
    assert ov.url() == "http://127.0.0.1:1/overlay.html?theme=" + want
    assert bm.url() == "http://127.0.0.1:1/bets_mini.html?theme=" + want


def test_overlay_window_is_created_with_the_theme_url(made, saved):
    from seamstress import overlay
    ov = overlay.Overlay(F.fake_app({"ui_theme": "blue-white"}))
    ov.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
    ov.client_fn = lambda: None
    with ov.lock:
        ov._gen += 1
        gen = ov._gen
    try:
        assert ov._open(gen)
        assert made[0].url == "http://127.0.0.1:1/overlay.html?theme=blue-white"
    finally:
        ov.hide()
