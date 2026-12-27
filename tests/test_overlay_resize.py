"""赛后小窗：弹出尺寸自检 + 四边四角拖动缩放（2026-12-27 George：「Windows 上小窗不够大、底部被盖住，以后不能再犯；能拖边角缩放」）。

病因（CI 真 Windows 实测，pywebview 6.2.1 + WebView2，96 DPI）：请求 436×308，页面可见区 420×269——WinForms 先按带边框的样式设 Size、
再改无边框，保留客户区，整窗少了边框 + 标题栏。修法和这里测的东西：
- Windows：窗口 shown 时按请求的大小再 resize 一次（真窗口的回归在 tests/test_realwin_overlay.py，CI 两个平台真建窗口量）；
- 所有平台：页面加载后量可见区，比请求的小就按「逻辑 px / CSS px」实测比例补一次（模拟 DPI 不一致：真机没复现，这里用假窗口），
  补完再量，还不对就记日志停手，不循环；补大后挪回工作区；
- 拖边缩放的几何（纯函数）、上下限、工作区夹边、记住的大小校验，两种小窗（战报 / 押注）同一套自检。
"""
from __future__ import annotations

import sys
import types

import pytest

from tests import mini_fakes as F  # noqa: E402
from seamstress import miniwin as M  # noqa: E402
from seamstress import overlay as OV  # noqa: E402
from seamstress import config as C  # noqa: E402

R = M.Rect


# ---------------------------------------------------------------- 纯函数：拖边几何
@pytest.mark.parametrize("edge,dx,dy,want", [
    ("e", 50, 999, R(100, 100, 486, 308)),          # 右边：只改宽，dy 不管
    ("s", 999, 40, R(100, 100, 436, 348)),          # 下边：只改高
    ("w", -30, 0, R(70, 100, 466, 308)),            # 左边：右边不动，x 跟着走
    ("n", 0, -20, R(100, 80, 436, 328)),            # 上边：下边不动
    ("se", 64, 46, R(100, 100, 500, 354)),
    ("nw", -64, -46, R(36, 54, 500, 354)),
    ("ne", 10, 10, R(100, 110, 446, 298)),
    ("sw", 10, 10, R(110, 100, 426, 318)),
])
def test_resize_rect_moves_only_the_dragged_edges(edge, dx, dy, want):
    start = R(100, 100, 436, 308)
    got = M.resize_rect(start, edge, dx, dy, (300, 200), (2000, 2000))
    assert got == want
    # 对边 / 对角不动
    if "w" not in edge:
        assert got.x == start.x
    if "e" not in edge:
        assert got.right == start.right
    if "n" not in edge:
        assert got.y == start.y
    if "s" not in edge:
        assert got.bottom == start.bottom


def test_resize_rect_clamps_to_min_max_and_keeps_the_opposite_edge():
    start = R(100, 100, 436, 308)
    mn, mx = OV.MIN_SIZE, OV.MAX_SIZE
    small = M.resize_rect(start, "nw", 5000, 5000, mn, mx)
    assert (small.w, small.h) == mn and (small.right, small.bottom) == (start.right, start.bottom)
    big = M.resize_rect(start, "se", 5000, 5000, mn, mx)
    assert (big.w, big.h) == mx and (big.x, big.y) == (start.x, start.y)


def test_resize_rect_stays_inside_the_work_area():
    bound = R(0, 0, 1920, 1040)
    start = R(1400, 700, 436, 308)
    r = M.resize_rect(start, "se", 900, 900, (392, 278), (872, 616), bound)
    assert bound.contains(r) and (r.x, r.y) == (1400, 700) and r.right == 1920 and r.bottom == 1040
    start = R(30, 20, 436, 308)
    r = M.resize_rect(start, "nw", -900, -900, (392, 278), (872, 616), bound)
    assert bound.contains(r) and r.x == 0 and r.y == 0 and (r.right, r.bottom) == (start.right, start.bottom)


def test_resize_rect_ignores_unknown_edges():
    start = R(1, 2, 300, 200)
    assert M.resize_rect(start, "x", 50, 50, (1, 1), (999, 999)) == start


# ---------------------------------------------------------------- 纯函数：自检
def test_short_of_and_fit_target():
    assert M.short_of([420, 269], (436, 308))                   # CI 真 Windows 实测的那一组
    assert M.short_of([436, 269], (436, 308))                   # 宽够、只有高不够（真机上高度被裁得更多，PM 1227 变异）
    assert M.short_of([420, 308], (436, 308))                   # 高够、只有宽不够
    assert not M.short_of([435.5, 307.4], (436, 308))           # 取整误差不算
    assert not M.short_of(None, (436, 308)) and not M.short_of([0, 0], (436, 308)) and not M.short_of(["a", 1], (436, 308))
    # 真病因（窗口本身被缩成 420×269、页面也是 420×269，比例 1）：正好补回请求的大小，不多补（reviewer 1227 P2）
    assert M.fit_target([420, 269], (436, 308), cur=(420, 269)) == (436, 308)
    # 只有一边不够：只补那一边
    assert M.fit_target([436, 269], (436, 308), cur=(436, 269)) == (436, 308)
    assert M.fit_target([436, 269], (436, 308)) == (436, 353)
    assert M.fit_target([420, 308], (436, 308)) == (453, 308)
    # 取不到窗口大小：当作窗口 = 请求的大小
    assert M.fit_target([420, 269], (436, 308)) == (453, 353)
    # DPI 不一致（系统 120 / 显示器 150：窗口是请求的大小，可见区 = 请求 × 0.8）：按比例放大到 545×385
    assert M.fit_target([348.8, 246.4], (436, 308), cur=(436, 308)) == (545, 385)
    # 量出来小得离谱：最多补到请求的 1.5 倍；再被工作区夹
    assert M.fit_target([20, 10], (436, 308)) == (654, 462)
    assert M.fit_target([218, 154], (436, 308), cap=(600, 400)) == (600, 400)


def test_inside_moves_back_without_resizing():
    b = R(0, 0, 1920, 1040)
    assert M.inside(R(1700, 900, 436, 308), b) == R(1484, 732, 436, 308)
    assert M.inside(R(-50, -10, 436, 308), b) == R(0, 0, 436, 308)
    assert M.inside(R(10, 10, 3000, 308), b).x == 0


# ---------------------------------------------------------------- 记住的大小
@pytest.mark.parametrize("g,want", [
    ({}, (436, 308)),
    ({"overlay_w": None, "overlay_h": 400}, (436, 308)),
    ({"overlay_w": 0, "overlay_h": 300}, (436, 308)),
    ({"overlay_w": -5, "overlay_h": -5}, (436, 308)),
    ({"overlay_w": "600", "overlay_h": 400}, (436, 308)),
    ({"overlay_w": True, "overlay_h": 400}, (436, 308)),
    ({"overlay_w": float("nan"), "overlay_h": 400}, (436, 308)),
    ({"overlay_w": 600, "overlay_h": 420}, (600, 420)),
    ({"overlay_w": 100, "overlay_h": 100}, OV.MIN_SIZE),            # 手改得太小：夹到下限
    ({"overlay_w": 5000, "overlay_h": 5000}, OV.MAX_SIZE),          # 太大：夹到上限
])
def test_remembered_size_is_validated(g, want):
    assert OV.size_for(g) == want


def test_remembered_size_fits_the_current_screen():
    g = {"overlay_w": 860, "overlay_h": 610}
    assert OV.size_for(g, [(0, 0, 1920, 1080)]) == (860, 610)
    assert OV.size_for(g, [(0, 0, 800, 600)]) == (800, 600)             # 换了小显示器 / 分辨率变小
    # 记住的左上角在副屏（小）上：按副屏夹；左上角不在任何屏上：按最大那块
    scr = [(0, 0, 1920, 1080), (1920, 0, 700, 500)]
    assert OV.size_for(g, scr, at=(2000, 10)) == (700, 500)
    assert OV.size_for(g, scr, at=(9000, 10)) == (860, 610)


def test_settings_keep_the_size_keys_and_clean_them():
    assert "overlay_w" in C.SETTINGS_GENERAL_KEYS and "overlay_h" in C.SETTINGS_GENERAL_KEYS
    assert C._clean_general("overlay_w", 600.7) == 600
    for bad in (0, -1, "x", None, True, float("nan"), 1e9):
        assert C._clean_general("overlay_h", bad) is None


def test_scale_range_matches_the_page():
    """overlay.py 的 BASE / MIN_SCALE / MAX_SCALE 和 overlay.html 的 BW / BH / MIN_K / MAX_K 同一组数。"""
    import os
    import re
    html = open(os.path.join(os.path.dirname(OV.__file__), "ui", "overlay.html"), encoding="utf-8").read()
    m = re.search(r"const BW = (\d+), BH = (\d+), MIN_K = ([\d.]+), MAX_K = ([\d.]+);", html)
    assert m, "overlay.html 里找不到 BW / BH / MIN_K / MAX_K"
    assert (int(m[1]), int(m[2])) == OV.BASE and float(m[3]) == OV.MIN_SCALE and float(m[4]) == OV.MAX_SCALE
    # 0.9 倍下图里最小的字（1 倍约 10 CSS px）≥ 9 px（PM 1227 第 3 条）
    assert 10 * OV.MIN_SCALE >= 9


# ---------------------------------------------------------------- 窗口：Windows 出现时补设大小
def _overlay(monkeypatch, general=None, platform="linux", screens=((0, 0, 1920, 1080),)):
    made = F.install(monkeypatch, screens=[types.SimpleNamespace(x=x, y=y, width=w, height=h) for x, y, w, h in screens])
    saved: list = []
    monkeypatch.setattr(OV.config_mod, "save_settings", lambda cfg, g, m=None: (saved.append(dict(g)), cfg.general.update(g)))
    monkeypatch.setattr(M.config_mod, "save_settings", lambda cfg, g, m=None: (saved.append(dict(g)), cfg.general.update(g)))
    monkeypatch.setattr(M.sys, "platform", platform)
    ov = OV.Overlay(F.fake_app(general))
    ov.fit_wait = 0.01
    return ov, made, saved


def test_windows_restores_the_requested_size_when_shown(monkeypatch):
    ov, made, _ = _overlay(monkeypatch, platform="win32")
    try:
        assert ov.preview()
        w = made[0]
        assert w.resizes == []
        w.events.shown.fire()
        assert w.resizes == [(436, 308)]
    finally:
        ov.hide()


def test_mac_does_not_resize_on_show(monkeypatch):
    ov, made, _ = _overlay(monkeypatch, platform="darwin")
    try:
        ov.preview()
        assert len(made[0].events.shown) == 0
    finally:
        ov.hide()


def test_remembered_size_is_used_when_opening(monkeypatch):
    ov, made, _ = _overlay(monkeypatch, {"overlay_w": 600, "overlay_h": 420, "overlay_x": 1700, "overlay_y": 900})
    try:
        ov.preview()
        kw = made[0].kw
        assert (kw["width"], kw["height"]) == (600, 420)
        assert kw["x"] + 600 <= 1920 and kw["y"] + 420 <= 1080             # 位置按新大小夹回屏内
    finally:
        ov.hide()


# ---------------------------------------------------------------- 窗口：加载后自检
def _loaded(ov, w):
    w.events.loaded.fire()
    assert F.wait_until(lambda: ov.fit is not None and (ov.fit["fixed"] is not None or not M.short_of(ov.fit["got"], ov.fit["want"])), 3.0)


@pytest.mark.parametrize("kind", ["overlay", "bets"])
def test_fit_check_fixes_once_and_measures_again(monkeypatch, tmp_path, kind):
    """两种小窗同一套自检：可见区小了（CI 真 Windows 那组：少 16×39）→ 补一次，补完可见区够了就停。"""
    if kind == "overlay":
        ov, made, _ = _overlay(monkeypatch)
        ov.preview()
    else:
        from seamstress import bets_mini as B
        made = F.install(monkeypatch, screens=[types.SimpleNamespace(x=0, y=0, width=1920, height=1080)])
        monkeypatch.setattr(M.sys, "platform", "linux")
        ov = B.BetsMini(F.fake_app({"bets_mini": True}), party=types.SimpleNamespace(), note_dir=str(tmp_path))
        ov.fit_wait = 0.01
        ov.threads = False
        ov._gen += 1
        assert ov._open(ov._gen)
    try:
        w = made[0]
        want = tuple(ov.want)
        w.inner = (want[0] - 16, want[1] - 39)
        w.on_resize = lambda win, a, b: setattr(win, "inner", (a - 16, b - 39))
        _loaded(ov, w)
        assert len(w.resizes) == 1 and ov.fit["fixed"] is True
        assert ov.fit["after"][0] >= want[0] and ov.fit["after"][1] >= want[1]
    finally:
        ov.hide()


def test_fit_check_simulated_dpi_mismatch(monkeypatch):
    """模拟 DPI 不一致（系统 DPI 120、显示器 150：页面按 1.5 排版，窗口按 1.25 建 → 可见区只有请求的 0.8）：按比例补到 545×385。"""
    ov, made, _ = _overlay(monkeypatch)
    try:
        ov.preview()
        w = made[0]
        w.inner = (436 * 0.8, 308 * 0.8)
        w.on_resize = lambda win, a, b: setattr(win, "inner", (a * 0.8, b * 0.8))
        _loaded(ov, w)
        assert w.resizes == [(545, 385)] and ov.fit["fixed"] is True
    finally:
        ov.hide()


def test_fit_check_gives_up_after_one_try(monkeypatch, caplog):
    """补过一次还不对：记日志停手，不循环（PM 1227 第 2 条）。"""
    ov, made, _ = _overlay(monkeypatch)
    try:
        ov.preview()
        w = made[0]
        w.inner = (420, 269)                                   # resize 不起作用
        with caplog.at_level("WARNING"):
            _loaded(ov, w)
            import time
            time.sleep(0.1)
        assert len(w.resizes) == 1 and ov.fit["fixed"] is False
        assert any("不再调整" in r.message for r in caplog.records)
    finally:
        ov.hide()


def test_fit_check_is_quiet_when_the_size_is_right(monkeypatch):
    ov, made, _ = _overlay(monkeypatch)
    try:
        ov.preview()
        w = made[0]
        w.inner = (436, 308)
        w.events.loaded.fire()
        assert F.wait_until(lambda: ov.fit is not None, 2.0)
        assert w.resizes == [] and ov.fit["fixed"] is None
    finally:
        ov.hide()


def test_fit_check_moves_the_grown_window_back_on_screen(monkeypatch):
    """补大之后出了工作区（窗口贴在右下角）→ 平移回来，尺寸不变；多屏时按窗口所在那块屏。"""
    ov, made, _ = _overlay(monkeypatch)
    try:
        ov.preview()
        w = made[0]
        rect = {"r": R(1500, 760, 436, 308)}
        sets = []
        ov.native_fn = lambda: (rect["r"], R(1920, 0, 1280, 1024), 1.0)     # 副屏
        rect["r"] = R(1920 + 900, 760, 436, 308)

        def grow(win, a, b):
            rect["r"] = R(rect["r"].x, rect["r"].y, a, b)
            win.inner = (a, b)
        w.inner = (420, 269)
        w.on_resize = grow
        ov.native_set_fn = lambda r: (sets.append(r), rect.update(r=r))
        _loaded(ov, w)
        assert sets and R(1920, 0, 1280, 1024).contains(sets[-1]) and (sets[-1].w, sets[-1].h) == (453, 353)
    finally:
        ov.hide()


def test_fit_check_stops_when_the_window_closes(monkeypatch):
    ov, made, _ = _overlay(monkeypatch)
    ov.fit_wait = 0.2
    ov.preview()
    w = made[0]
    w.inner = (420, 269)
    w.events.loaded.fire()
    ov.hide()
    import time
    time.sleep(0.35)
    assert w.resizes == [] and ov.fit is None


# ---------------------------------------------------------------- 窗口：拖边缩放
def _drag(monkeypatch, start=R(100, 100, 545, 385), k=1.25, bound=R(0, 0, 2400, 1300), general=None):
    ov, made, saved = _overlay(monkeypatch, general)
    ov.preview()
    state = {"r": start}
    sets: list = []
    ov.native_fn = lambda: (state["r"], bound, k)
    ov.native_set_fn = lambda r: (sets.append(r), state.update(r=r))
    return ov, made, saved, sets


def test_drag_corner_resizes_in_native_units_and_remembers_logical_size(monkeypatch):
    """Windows 125%：原生 545×385 = 逻辑 436×308；页面可见区 436 CSS px → 1 CSS px = 1.25 原生 px。"""
    ov, made, saved, sets = _drag(monkeypatch)
    try:
        assert ov.resize_begin("se", 436, 308)
        assert ov.resize_move(80, 40)
        assert sets[-1] == R(100, 100, 645, 435)
        assert ov.resize_move(80, 40) and len(sets) == 1             # 同一位置不重复设
        assert ov.resize_end() == (516, 348)
        assert saved[-1] == {"overlay_w": 516, "overlay_h": 348} and ov.size == (516, 348)
        assert ov.resize_end() is None                                   # 已经松手：第二次 end 什么也不做
    finally:
        ov.hide()


def test_drag_respects_the_scale_range(monkeypatch):
    ov, made, saved, sets = _drag(monkeypatch, k=1.0, start=R(100, 100, 436, 308))
    try:
        ov.resize_begin("nw", 436, 308)
        ov.resize_move(1000, 1000)
        assert (sets[-1].w, sets[-1].h) == OV.MIN_SIZE and (sets[-1].right, sets[-1].bottom) == (536, 408)
        ov.resize_move(-5000, -5000)
        assert (sets[-1].w, sets[-1].h) == (536, 408)                    # 左 / 上被工作区（0, 0）挡住
        ov.resize_end()
    finally:
        ov.hide()


def test_drag_uses_the_measured_css_ratio_not_the_dpi(monkeypatch):
    """DPI 不一致：原生 545 宽，但页面可见区只有 349 CSS px → 1 CSS px = 1.5625 原生 px（按实测，不按 GetDpiForWindow）。"""
    ov, made, saved, sets = _drag(monkeypatch)
    try:
        ov.resize_begin("e", 348.8, 246.4)
        ov.resize_move(64, 0)
        assert sets[-1].w == 645
        ov.resize_end()
    finally:
        ov.hide()


def test_drag_without_a_window_or_after_close_does_nothing(monkeypatch):
    ov, made, saved, sets = _drag(monkeypatch)
    assert not ov.resize_begin("zz", 1, 1)                               # 不认识的边
    ov.close("user")
    assert not ov.resize_begin("se", 436, 308)                           # 正在退场
    ov.hide()
    assert not ov.resize_move(10, 10) and ov.resize_end() is None and sets == [] and saved == []


def test_close_mid_drag_leaves_no_stuck_state(monkeypatch):
    ov, made, saved, sets = _drag(monkeypatch)
    ov.resize_begin("se", 436, 308)
    ov.resize_move(10, 10)
    ov.hide()                                                            # 游戏开局 / 被系统关掉
    ov.preview()
    assert ov._rz is None and not ov.resize_move(50, 50)
    ov.hide()


def test_reset_position_also_forgets_the_size(monkeypatch):
    ov, made, saved = _overlay(monkeypatch, {"overlay_w": 600, "overlay_h": 420})
    ov.reset_position()
    assert saved[-1] == {"overlay_x": None, "overlay_y": None, "overlay_w": None, "overlay_h": None}


def test_bets_mini_is_not_resizable(monkeypatch):
    from seamstress import bets_mini as B
    assert B.BetsMini.RESIZABLE is False and B.BetsMini.FIT is True


def test_fit_check_uses_the_current_window_size(monkeypatch):
    """窗口被缩成 420×269（2026-12-27 的病）、页面也是 420×269：补回 436×308，不是 453×353。"""
    ov, made, _ = _overlay(monkeypatch)
    try:
        ov.preview()
        w = made[0]
        ov.native_fn = lambda: (R(100, 100, 420, 269), R(0, 0, 1920, 1040), 1.0)
        ov.native_set_fn = lambda r: None
        w.inner = (420, 269)
        w.on_resize = lambda win, a, b: setattr(win, "inner", (a, b))
        _loaded(ov, w)
        assert w.resizes == [(436, 308)] and ov.fit["fixed"] is True
    finally:
        ov.hide()


def test_late_move_or_end_from_an_old_drag_is_ignored(monkeypatch):
    """reviewer 1227 P1：每次按下一个序号；上一次拖动晚到的 move / end 对不上号，不能作用到这一次上。"""
    ov, made, saved, sets = _drag(monkeypatch, k=1.0, start=R(100, 100, 436, 308))
    try:
        s1 = ov.resize_begin("se", 436, 308)
        ov.resize_move(10, 10, s1)
        assert ov.resize_end(s1) == (446, 318)
        s2 = ov.resize_begin("w", 446, 318)
        assert s2 == s1 + 1
        assert not ov.resize_move(50, 50, s1)                         # 旧序号
        assert ov.resize_end(s1) is None and ov._rz is not None        # 旧 end 不清掉这一次
        assert ov.resize_move(-20, 0, s2) and sets[-1] == R(80, 100, 466, 318)
        assert ov.resize_end(s2) == (466, 318)
    finally:
        ov.hide()


def test_mac_frame_queued_for_an_old_window_is_dropped(monkeypatch):
    """reviewer 1227 P2：Mac 主线程还没应用的一帧属于已经关掉的窗口 → 作废，不设到新窗口 / 旧窗口上。"""
    calls = []
    fake_apphelper = types.SimpleNamespace(callAfter=lambda f: calls.append(f))
    frames = []

    class NS:
        def setFrame_display_(self, r, d):
            frames.append(r)
    appkit = types.SimpleNamespace(NSScreen=types.SimpleNamespace(screens=lambda: [types.SimpleNamespace(
        frame=lambda: types.SimpleNamespace(size=types.SimpleNamespace(height=1000)))]), NSMakeRect=lambda *a: a)
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setitem(sys.modules, "PyObjCTools", types.SimpleNamespace(AppHelper=fake_apphelper))
    monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", fake_apphelper)
    ov, made, _ = _overlay(monkeypatch, platform="darwin")
    ov.preview()
    made[0].native = NS()
    ov._native_set(R(0, 0, 500, 300))
    assert len(calls) == 1
    ov.hide()
    ov.preview()
    made[1].native = NS()
    calls[0]()                                                         # 旧窗口那一帧这时才轮到主线程
    assert frames == [] and ov._rz_pending is None
    ov._native_set(R(0, 0, 520, 320))
    calls[-1]()
    assert frames == [(0, 680, 520, 320)]
    ov.hide()


@pytest.mark.parametrize("inner,want_resize", [((436, 269), (436, 353)), ((420, 308), (453, 308))])
def test_fit_check_fixes_when_only_one_side_is_short(monkeypatch, inner, want_resize):
    """宽够、只有高不够（或反过来）也要补窗（PM 1227：只判断宽度的变异必须被抓到）。"""
    ov, made, _ = _overlay(monkeypatch)
    try:
        ov.preview()
        w = made[0]
        w.inner = inner
        w.on_resize = lambda win, a, b: setattr(win, "inner", (a, b))
        _loaded(ov, w)
        assert w.resizes == [want_resize] and ov.fit["fixed"] is True
    finally:
        ov.hide()
