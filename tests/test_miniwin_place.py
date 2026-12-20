"""小窗默认位置（miniwin.place，R-007 PR D1 / PM RULING-prD1 第 2、3 条）：贴客户端右侧外 → 左侧外 → 屏幕角常量；
记住的位置是屏幕绝对坐标；拿不到客户端 / 多屏 / 记住的位置在已断开的屏上 → 结果一定完全在某块屏的工作区里。
另：Windows DPI（1.25 / 1.5）和 Mac y 翻转的换算，Mac 客户端窗口挑选，平台冒烟（CI 的 Windows / Mac 上真调）。"""
from __future__ import annotations

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import miniwin as M  # noqa: E402
from seamstress.miniwin import Rect  # noqa: E402

W, H = 304, 368                                       # 押注小窗
FHD = Rect(0, 0, 1920, 1040)                          # 1920×1080，任务栏 40


def inside_some(xy, screens, w=W, h=H):
    r = Rect(xy[0], xy[1], w, h)
    return any(s.contains(r) for s in screens)


def test_right_of_the_client_when_it_fits():
    c = Rect(320, 180, 1280, 720)                     # 1920 屏 + 1280 客户端居中：右边正好空 320 = 304 + 8 + 8
    assert M.place(W, H, [FHD], c) == (1608, 180)


def test_left_of_the_client_when_the_right_side_is_full():
    c = Rect(600, 180, 1280, 720)                     # 客户端靠右：右边放不下，左边放得下
    assert M.place(W, H, [FHD], c) == (600 - 8 - W, 180)


def test_corner_when_neither_side_fits():
    c = Rect(160, 70, 1600, 900)                      # 1920 屏 + 1600 客户端：两边都放不下 → 右上角
    assert M.CORNER == "top-right"
    assert M.place(W, H, [FHD], c) == (1920 - W - 8, 8)


@pytest.mark.parametrize("corner,want", [("top-right", (1608, 8)), ("top-left", (8, 8)),
                                         ("bottom-right", (1608, 1040 - H - 8)), ("bottom-left", (8, 1040 - H - 8))])
def test_corner_is_a_constant(corner, want):
    assert M.place(W, H, [FHD], None, corner=corner) == want


def test_no_client_means_primary_screen_corner():
    side = Rect(1920, 0, 1280, 984)
    assert M.place(W, H, [FHD, side], None) == (1608, 8)


def test_client_top_is_clamped_into_the_work_area():
    c = Rect(320, 800, 1280, 720)                     # 客户端被拖得很低（下半截出屏）：小窗不跟着出屏
    x, y = M.place(W, H, [FHD], c)
    assert x == 1608 and y == 1040 - H - 8


def test_minimized_or_fullscreen_client_is_ignored():
    assert M.place(W, H, [FHD], Rect(0, 0, 1920, 1040)) == (1608, 8)     # 铺满整块屏
    assert M.place(W, H, [FHD], Rect(-32000, -32000, 160, 28)) == (1608, 8)   # Windows 最小化窗口的位置
    assert M.place(W, H, [FHD], Rect(0, 0, 0, 0)) == (1608, 8)


def test_client_on_a_left_secondary_screen_with_negative_coordinates():
    left = Rect(-2560, 0, 2560, 1400)
    c = Rect(-2560 + 480, 240, 1600, 900)
    x, y = M.place(W, H, [FHD, left], c)
    assert (x, y) == (c.right + 8, 240) and inside_some((x, y), [left])


def test_client_on_a_screen_stacked_above():
    top = Rect(0, -1080, 1920, 1080)
    c = Rect(320, -900, 1280, 720)
    assert M.place(W, H, [FHD, top], c) == (1608, -900)


def test_client_spanning_two_screens_uses_the_one_it_mostly_covers():
    right = Rect(1920, 0, 1920, 1040)
    c = Rect(1700, 100, 1280, 720)                    # 大半在右边那块
    x, y = M.place(W, H, [FHD, right], c)
    assert inside_some((x, y), [right]) and (x, y) == (1700 + 1280 + 8, 100)


def test_remembered_position_is_absolute_and_kept():
    c = Rect(320, 180, 1280, 720)
    assert M.place(W, H, [FHD], c, remembered=(100, 200)) == (100, 200)      # 客户端在哪都不影响记住的位置


def test_remembered_position_partly_off_screen_is_pulled_back():
    assert M.place(W, H, [FHD], None, remembered=(1800, 900)) == (1920 - W - 8, 1040 - H - 8)
    assert M.place(W, H, [FHD], None, remembered=(-100, -50)) == (8, 8)


def test_remembered_position_on_a_disconnected_screen_is_dropped():
    c = Rect(320, 180, 1280, 720)
    assert M.place(W, H, [FHD], c, remembered=(2500, 300)) == (1608, 180)    # 副屏拔掉了 → 走贴客户端
    assert M.place(W, H, [FHD], None, remembered=(-1500, 300)) == (1608, 8)


def test_remembered_position_moves_with_its_screen_when_resolution_shrinks():
    small = Rect(0, 0, 1366, 728)
    assert inside_some(M.place(W, H, [small], None, remembered=(1600, 200)), [small])


def test_tiny_screen_and_bad_input():
    tiny = Rect(0, 0, 300, 300)
    assert M.place(W, H, [tiny], None) == (0, 0)
    assert M.place(W, H, [], None) is None
    assert M.place(W, H, None, None) is None
    assert M.place(W, H, [Rect(0, 0, float("nan"), 10)], None) is None
    assert M.place(W, H, [FHD], "garbage") == (1608, 8)                       # 客户端数据不对：当没有
    assert M.place(W, H, [FHD], None, remembered=("a", None)) == (1608, 8)
    assert M.place(W, H, [FHD], None, remembered=(True, False)) == (1608, 8)


def test_accepts_pywebview_screen_objects():
    import types
    s = types.SimpleNamespace(x=0, y=0, width=1920, height=1080)
    assert M.place(W, H, [s], None) == (1608, 8)


def test_random_layouts_always_land_inside_a_screen():
    """2000 组随机布局（负坐标副屏、上下叠放、不同尺寸；有 / 没有客户端；有 / 没有记住的位置，含落在屏外的）：结果完全在某块屏的工作区里。"""
    rnd = random.Random(20261220)
    sizes = [(1280, 720), (1366, 728), (1440, 860), (1536, 824), (1920, 1040), (2560, 1400), (3840, 2120), (1024, 728)]
    for _ in range(2000):
        n = rnd.randint(1, 3)
        scr = [Rect(0, 0, *rnd.choice(sizes))]
        for _k in range(n - 1):
            w, h = rnd.choice(sizes)
            base = rnd.choice(scr)
            side = rnd.choice(("l", "r", "t", "b"))
            off = rnd.randint(-400, 400)
            x, y = {"l": (base.x - w, base.y + off), "r": (base.right, base.y + off),
                    "t": (base.x + off, base.y - h), "b": (base.x + off, base.bottom)}[side]
            scr.append(Rect(x, y, w, h))
        client = None
        if rnd.random() < .8:
            s = rnd.choice(scr)
            cw, ch = rnd.choice([(1024, 576), (1280, 720), (1600, 900), (1920, 1080)])
            client = Rect(s.x + rnd.randint(-200, int(s.w)), s.y + rnd.randint(-100, int(s.h)), cw, ch)
        rem = None
        if rnd.random() < .5:
            rem = (rnd.randint(-6000, 6000), rnd.randint(-3000, 3000))
        xy = M.place(W, H, scr, client, rem)
        assert xy is not None
        assert inside_some(xy, scr), (scr, client, rem, xy)


# ---------------------------------------------------------------- 坐标换算
@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5])
def test_windows_dpi_round_trip(scale):
    """系统 DPI 感知的进程：GetWindowRect / rcWork 是原生坐标；pywebview 把 create_window 的 x 乘 scale。
    换算后贴右侧外面，pywebview 乘回去后正好在客户端右沿 + 8 逻辑像素。"""
    nat_screen = Rect(0, 0, 1920 * scale, 1040 * scale)
    nat_client = Rect(320 * scale, 180 * scale, 1280 * scale, 720 * scale)
    scr = [M.from_native(nat_screen, scale)]
    c = M.from_native(nat_client, scale)
    x, y = M.place(W, H, scr, c)
    assert abs(x * scale - (nat_client.right + 8 * scale)) <= scale        # 取整误差 ≤ 1 逻辑像素
    assert abs(y * scale - nat_client.y) <= scale
    assert (x + W) * scale <= nat_screen.right


def test_windows_125_percent_1080p_client_does_not_fit_on_the_right():
    """1920×1080 @125%（逻辑 1536）+ 1280 客户端居中：右边只有 128 → 左边也是 128 → 右上角（SCOPE §4.1 的已知情况）。"""
    k = 1.25
    scr = [M.from_native(Rect(0, 0, 1920, 1032), k)]
    c = M.from_native(Rect(320, 180, 1280, 720), k)
    assert M.place(W, H, scr, c) == (int(1920 / k - W - 8), 8)


def test_mac_flip_main_and_external_screens():
    main_h = 900
    vis_main = M.mac_flip(0, 0, 1440, 875, main_h)                # 菜单栏 25 在上、程序坞隐藏
    assert vis_main == Rect(0, 25, 1440, 875)
    above = M.mac_flip(0, 900, 1920, 1055, main_h)                # 外接屏摆在主屏上方（Cocoa y = 900）
    assert above.y == -1055
    dock_right = M.mac_flip(0, 0, 1380, 875, main_h)              # 程序坞在右侧：工作区窄一点
    assert M.place(W, H, [dock_right], None) == (1380 - W - 8, 25 + 8)


def test_mac_client_window_pick():
    infos = [
        {"kCGWindowOwnerName": "Finder", "kCGWindowLayer": 0, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 3000, "Height": 2000}},
        {"kCGWindowOwnerName": "LeagueClientUx", "kCGWindowLayer": 0, "kCGWindowBounds": {"X": 80, "Y": 90, "Width": 1280, "Height": 720}},
        {"kCGWindowOwnerName": "LeagueClientUx", "kCGWindowLayer": 0, "kCGWindowBounds": {"X": 10, "Y": 10, "Width": 200, "Height": 80}},
        {"kCGWindowOwnerName": "LeagueClientUx", "kCGWindowLayer": 25, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 1800, "Height": 900}},
        {"kCGWindowOwnerName": None, "kCGWindowBounds": None},
    ]
    assert M.mac_pick_client(infos) == Rect(80, 90, 1280, 720)
    assert M.mac_pick_client([]) is None and M.mac_pick_client(None) is None


def test_platform_smoke():
    """CI 的 Windows / Mac 上真调一次：没有英雄联盟 → None；工作区是逻辑坐标的矩形列表。都不抛异常。"""
    scr = M.work_areas()
    assert isinstance(scr, list) and all(isinstance(s, Rect) and s.ok() for s in scr)
    if sys.platform in ("win32", "darwin"):
        assert scr, "Windows / Mac 上至少要读到一块屏"
    c = M.client_rect()
    assert c is None or (isinstance(c, Rect) and c.ok())
    assert M.win_scale() >= 1.0 or sys.platform != "win32"
    assert isinstance(M.webview_screens(), list)


def test_fullscreen_client_on_a_secondary_screen_uses_that_screen():
    """QA 低-8：客户端全屏在副屏上 → 小窗落在副屏的角上（用户正在看的屏），不是主屏。"""
    right = Rect(1920, 0, 1920, 1080)
    assert M.place(W, H, [FHD, right], Rect(1920, 0, 1920, 1080)) == (1920 + 1920 - W - 8, 8)
    assert M.place(W, H, [FHD, right], Rect(-32000, -32000, 160, 28)) == (1608, 8)   # 最小化：仍是主屏
