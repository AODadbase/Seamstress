"""小窗基类（R-007 PR D1）：赛后战报小窗、押注小窗共用的窗口生命周期 + 默认位置算法。

两部分：
1. `place()`：纯函数，算小窗左上角放哪（测试直接喂数据）；`work_areas()` / `client_rect()` 读本机的屏幕工作区和英雄联盟客户端矩形，
   全部换算到 pywebview `create_window(x=, y=)` 用的那套坐标（下面「坐标系」）。
2. `MiniWindow`：无边框、置顶、不抢焦点的 pywebview 小窗。建 / 作废 / 退场兜底销毁 / 位置记忆 / evaluate_js 合并 / 后台循环（watch）。
   子类给 KEY（设置键前缀）、PAGE、SIZE、EXIT_MS；「显示时」`on_shown()`、「隐藏时」`on_hidden(why)` 两个钩子，基类自己不碰子类的内容。

坐标系（pywebview ≥ 6；真机风险最大的一块，见 2.4.0 真机清单 W13 / W14 / M13）
- 统一用「逻辑坐标」：以主屏左上角为原点、y 向下，单位 = pywebview 的逻辑像素。
- Windows：pywebview 启动时 `SetProcessDPIAware()`（系统 DPI 感知），`create_window` 的 x / y / 宽高乘 `GetDpiForWindow / 96`
  （系统感知的进程里 = 系统 DPI）再交给 WinForms，`moved` 事件除回去。本进程里 `GetWindowRect` / `GetMonitorInfo` 拿到的都是同一套
  「系统 DPI 下的物理像素」，所以换算只有一步：逻辑 = 原生 / (系统 DPI / 96)（`from_native`）。混合 DPI 的副屏由系统虚拟化成同一套坐标，
  不再单独乘副屏的缩放。不用 `DwmGetWindowAttribute(EXTENDED_FRAME_BOUNDS)`：它永远给真物理像素，不受 DPI 虚拟化，和别的值对不上。
  pywebview < 6 不做缩放（没有 `Screen.physical_x`）→ 系数取 1。
- Mac：Quartz（`CGWindowListCopyWindowInfo` 的 `kCGWindowBounds`）本来就是「主屏左上原点、y 向下」的点坐标，原样用；
  `NSScreen.visibleFrame` 是左下原点、y 向上，翻一次：`top = 主屏高 − (y + h)`（`mac_flip`）。pywebview 在 Mac 上把 y 换算成
  「相对 `window.screen` 那块屏的左上」，所以建窗口时把主屏（NSScreen.screens()[0]，原点 0,0）当 `screen=` 传进去，x / y 就是全局逻辑坐标；
  `moved` 事件给的 y 是相对窗口当前所在屏的高度算的（副屏上不对），存位置时改读原生窗口 frame 再翻。
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass

from . import config as config_mod

log = logging.getLogger(__name__)

GAP = 8                        # 小窗和客户端之间的间隙（逻辑 px）
MARGIN = 8                     # 小窗离屏幕工作区边缘的留白
CORNERS = ("top-right", "top-left", "bottom-right", "bottom-left")
# 客户端两侧都放不下时退到屏幕哪个角（PM RULING-prD1 第 2 条：没有真实选人截图对比之前保持右上角，由 George 真机看过再定，见真机清单 W16）
CORNER = "top-right"
MOVE_SAVE_SECS = 1.0           # 拖动停下 1 秒后才存位置


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    def overlap(self, o: "Rect") -> float:
        dx = min(self.right, o.right) - max(self.x, o.x)
        dy = min(self.bottom, o.bottom) - max(self.y, o.y)
        return dx * dy if dx > 0 and dy > 0 else 0.0

    def contains(self, o: "Rect") -> bool:
        return o.x >= self.x and o.y >= self.y and o.right <= self.right and o.bottom <= self.bottom

    def ok(self) -> bool:
        return all(isinstance(v, (int, float)) and v == v and abs(v) < 1e7 for v in (self.x, self.y, self.w, self.h)) \
            and self.w > 0 and self.h > 0


def _rects(items) -> list[Rect]:
    out = []
    for s in items or ():
        try:
            r = s if isinstance(s, Rect) else Rect(*s) if isinstance(s, (tuple, list)) else \
                Rect(getattr(s, "x"), getattr(s, "y"), getattr(s, "width"), getattr(s, "height"))
        except Exception:
            continue
        if r.ok():
            out.append(r)
    return out


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if hi < lo else max(lo, min(v, hi))


def _best(screens: list[Rect], r: Rect) -> Rect | None:
    """和 r 重叠面积最大的屏（没有重叠 → None；一样大取先列出的）。"""
    best, area = None, 0.0
    for s in screens:
        a = s.overlap(r)
        if a > area:
            best, area = s, a
    return best


def _corner(s: Rect, w: float, h: float, m: float, corner: str) -> tuple[int, int]:
    if s.w < w + 2 * m or s.h < h + 2 * m:          # 极小屏：放不下留白，左上角对齐屏的左上（不变式的唯一例外）
        return int(s.x), int(s.y)
    right, bottom = "right" in corner, "bottom" in corner
    x = s.right - w - m if right else s.x + m
    y = s.bottom - h - m if bottom else s.y + m
    return int(x), int(y)


def client_usable(c: Rect | None, screens: list[Rect]) -> Rect | None:
    """客户端矩形能不能拿来贴边：有效、和某块屏重叠、不是铺满整块屏（全屏 / 最大化到整屏）。"""
    if c is None or not c.ok():
        return None
    s = _best(screens, c)
    if s is None:
        return None
    if c.x <= s.x and c.y <= s.y and c.right >= s.right and c.bottom >= s.bottom:
        return None
    return c


def place(w: float, h: float, screens, client=None, remembered=None, *, gap: float = GAP, margin: float = MARGIN,
          corner: str = CORNER) -> tuple[int, int] | None:
    """小窗左上角（逻辑坐标）；None = 交给 pywebview 居中（取屏失败 / 数据不对）。

    screens：此刻存在的每块屏的**工作区**（去掉任务栏 / 菜单栏 / 程序坞），主屏放第一个；client：客户端矩形或 None；
    remembered：记住的左上角 (x, y) 或 None。顺序（SCOPE §3 + PM RULING-prD1 第 2 / 3 条）：
    1. 记住的位置（屏幕绝对坐标）：和它重叠最多的屏 → 夹进那块屏（留 margin）；一块都不重叠（那块屏断开了 / 分辨率变了）→ 丢掉，往下走。
    2. 贴客户端右侧外面：客户端所在的屏（重叠最多）放得下就用；y 和客户端上沿对齐、夹进屏内。
    3. 贴客户端左侧外面：同上。
    4. 屏幕角（常量 CORNER，默认右上）：客户端所在的屏（客户端全屏时也是它那块屏）；拿不到客户端 / 最小化 → 主屏。
    不变式：结果矩形完全在某块此刻存在的屏的工作区内（极小屏除外：左上角对齐屏的左上）。"""
    try:
        w, h = float(w), float(h)
        scr = _rects(screens)
        if not scr or not (w > 0 and h > 0):
            return None
        m = float(margin)
        if remembered is not None:
            px, py = remembered
            if isinstance(px, (int, float)) and isinstance(py, (int, float)) and not isinstance(px, bool) \
                    and not isinstance(py, bool) and px == px and py == py:
                s = _best(scr, Rect(px, py, w, h))
                if s is not None:
                    if s.w < w + 2 * m or s.h < h + 2 * m:
                        return _corner(s, w, h, m, "top-left")
                    return int(_clamp(px, s.x + m, s.right - w - m)), int(_clamp(py, s.y + m, s.bottom - h - m))
        cl = _rects([client]) if client is not None else []
        c = client_usable(cl[0] if cl else None, scr)
        # 客户端全屏（铺满整块屏）时不贴边，但仍落在它所在的那块屏的角上（QA 低-8：原来退到主屏）；拿不到 / 最小化 → 主屏
        s = _best(scr, c if c is not None else cl[0]) if (c is not None or cl) else None
        s = s or scr[0]
        if c is not None and s.w >= w + 2 * m and s.h >= h + 2 * m:
            y = _clamp(c.y, s.y + m, s.bottom - h - m)
            x = c.right + gap
            if x >= s.x + m and x + w <= s.right - m:
                return int(x), int(y)
            x = c.x - gap - w
            if x >= s.x + m and x + w <= s.right - m:
                return int(x), int(y)
        return _corner(s, w, h, m, corner if corner in CORNERS else CORNER)
    except Exception:
        log.debug("计算小窗位置失败", exc_info=True)
        return None


# ---------------------------------------------------------------- 坐标换算（纯函数，单元测试覆盖）
def from_native(r: Rect, scale: float) -> Rect:
    """Windows：本进程原生坐标（系统 DPI 下的像素）→ pywebview 逻辑坐标。"""
    k = scale if scale and scale > 0 else 1.0
    return Rect(r.x / k, r.y / k, r.w / k, r.h / k)


def mac_flip(x: float, y: float, w: float, h: float, main_h: float) -> Rect:
    """Mac：Cocoa（主屏左下原点、y 向上）→ 逻辑坐标（主屏左上原点、y 向下）。"""
    return Rect(x, main_h - (y + h), w, h)


def win_scale() -> float:
    """Windows 上 pywebview 的坐标缩放系数 = 系统 DPI / 96（pywebview < 6 不缩放 → 1）。"""
    if sys.platform != "win32":
        return 1.0
    try:
        from webview.screen import Screen
        if not hasattr(Screen, "physical_x"):
            return 1.0
    except Exception:
        return 1.0
    try:
        from ctypes import windll
        try:
            dpi = windll.user32.GetDpiForSystem()
        except AttributeError:                      # Windows 10 1607 之前
            hdc = windll.user32.GetDC(0)
            dpi = windll.gdi32.GetDeviceCaps(hdc, 88)   # LOGPIXELSX
            windll.user32.ReleaseDC(0, hdc)
        return (dpi or 96) / 96.0
    except Exception:
        return 1.0


def _win_work_areas() -> list[Rect]:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    out: list[tuple[bool, Rect]] = []
    proc_t = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, _hdc, _rc, _lp):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcWork
            out.append((bool(mi.dwFlags & 1), Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)))
        return 1
    user32.EnumDisplayMonitors(None, None, proc_t(cb), 0)
    k = win_scale()
    out.sort(key=lambda t: not t[0])                  # MONITORINFOF_PRIMARY 放第一个
    return [from_native(r, k) for _p, r in out]


def _mac_work_areas() -> list[Rect]:
    import AppKit
    scr = list(AppKit.NSScreen.screens() or [])
    if not scr:
        return []
    main_h = scr[0].frame().size.height             # screens()[0] = 带菜单栏的主屏，原点 (0, 0)
    out = []
    for s in scr:
        v = s.visibleFrame()
        out.append(mac_flip(v.origin.x, v.origin.y, v.size.width, v.size.height, main_h))
    return out


def work_areas() -> list[Rect]:
    """此刻每块屏的工作区（逻辑坐标，主屏第一个）。取不到 → []。"""
    try:
        if sys.platform == "win32":
            return _win_work_areas()
        if sys.platform == "darwin":
            return _mac_work_areas()
    except Exception:
        log.debug("读取屏幕工作区失败", exc_info=True)
    return []


def webview_screens() -> list[Rect]:
    """pywebview 给的整屏（不扣任务栏）。Mac 上它是 Cocoa 坐标（左下原点），翻成逻辑坐标。"""
    try:
        import webview
        scr = _rects(list(getattr(webview, "screens", None) or []))
    except Exception:
        return []
    if sys.platform == "darwin" and scr:
        main_h = scr[0].h
        scr = [mac_flip(s.x, s.y, s.w, s.h, main_h) for s in scr]
    elif sys.platform == "win32" and scr:
        k = win_scale()                                # Screen.Bounds 是系统 DPI 下的原生像素：换成逻辑坐标（review 建议 5）
        scr = [from_native(s, k) for s in scr]
    return scr


WIN_CLIENT_CLASS = "RCLIENT"                       # LeagueClientUx.exe 的渲染窗口类名
MAC_CLIENT_OWNERS = ("LeagueClientUx", "LeagueClient")


def _win_client_rect() -> Rect | None:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(WIN_CLIENT_CLASS, None)
    if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    rc = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return None
    return from_native(Rect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top), win_scale())


def mac_pick_client(infos) -> Rect | None:
    """从 CGWindowListCopyWindowInfo 的结果里挑客户端窗口：属主是客户端进程、layer 0、面积最大。只读 bounds / owner，不读标题
    （读标题才要「屏幕录制」权限）。纯函数，测试直接喂字典。"""
    best, area = None, 0.0
    for d in infos or ():
        try:
            owner = str(d.get("kCGWindowOwnerName") or "")
            if not owner.startswith(MAC_CLIENT_OWNERS) or int(d.get("kCGWindowLayer", 0) or 0) != 0:
                continue
            b = d.get("kCGWindowBounds") or {}
            r = Rect(float(b.get("X", 0)), float(b.get("Y", 0)), float(b.get("Width", 0)), float(b.get("Height", 0)))
        except Exception:
            continue
        if r.ok() and r.w * r.h > area and r.w >= 400 and r.h >= 300:      # 小于 400×300 的是弹出层 / 托盘，不是主窗口
            best, area = r, r.w * r.h
    return best


def _mac_client_rect() -> Rect | None:
    import Quartz
    infos = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
    return mac_pick_client([dict(d) for d in (infos or [])])


def client_rect() -> Rect | None:
    """英雄联盟客户端窗口（逻辑坐标）；没开 / 最小化 / 取不到 → None。"""
    try:
        if sys.platform == "win32":
            return _win_client_rect()
        if sys.platform == "darwin":
            return _mac_client_rect()
    except Exception:
        log.debug("读取客户端窗口位置失败", exc_info=True)
    return None


def opacity_from(g: dict, key: str, default: float = 0.85, lo: float = 0.4) -> float:
    """小窗不透明度设置（{KEY}_opacity，lo–1）。"""
    try:
        v = float(g.get(key, default) or default)
    except (TypeError, ValueError):
        v = default
    return round(max(lo, min(1.0, v)), 2)


# ---------------------------------------------------------------- 尺寸自检 / 拖边缩放（纯函数部分）
# 2026-12-27 George：Windows 上赛后小窗弹出来不够大，底部被盖住。CI 真 Windows（pywebview 6.2.1 + WebView2，96 DPI）实测：
# 请求 436×308，页面可见区 420×269——winforms.BrowserForm 先按默认「可调边框 + 标题栏」样式设 Size，再改成无边框，
# WinForms 保留的是客户区，整窗缩掉了边框和标题栏那 16×39（缩放 125% / 150% 时更多）。建好后再 resize 一次就对（实测 536×388 → 536×388）。
# Mac（WKWebView 按内容区建窗）实测 436×308 = 436×308，不受影响。所以：Windows 上 shown 时补一次 resize；
# 所有平台页面加载后再量一次可见区（FIT_*），还小就按比例补一次、再量，仍不对就记日志停手（不循环）。
FIT_TOL = 1                    # 可见区比请求小超过 1 CSS px 才算不够（取整误差不算）
FIT_WAIT = 0.35                # 窗口出现 / 补过之后等多久再量（WebView 重新排版）
EDGES = ("n", "s", "e", "w", "ne", "nw", "se", "sw")


def short_of(got, want) -> bool:
    """页面可见区 got=(innerWidth, innerHeight) 比请求的 want=(w, h) 小（任一边差超过 FIT_TOL）。got 不对 → False（量不到不乱补）。"""
    try:
        gw, gh = float(got[0]), float(got[1])
    except (TypeError, ValueError, IndexError):
        return False
    if not (gw > 0 and gh > 0):
        return False
    return gw < want[0] - FIT_TOL or gh < want[1] - FIT_TOL


FIT_MAX = 1.5                  # 自检最多把窗口补到请求的 1.5 倍（量错了也不会一下撑满屏幕）


def fit_target(got, want, cur=None, cap=None) -> tuple[int, int]:
    """可见区不够时要把窗口（逻辑尺寸）补到多大。cur = 窗口此刻的逻辑大小（取不到 → 当作 = 请求的大小）：
    目标 = 请求 × 窗口 / 可见区（「逻辑 px / CSS px」的实测比例；边框被扣掉时比例 1，DPI 不一致时 ≠ 1）。
    不比请求的小，不超过请求的 FIT_MAX 倍，也不超过 cap=(w, h)（屏幕工作区）。"""
    gw, gh = max(1.0, float(got[0])), max(1.0, float(got[1]))
    cw, ch = (float(cur[0]), float(cur[1])) if cur else (float(want[0]), float(want[1]))
    tw = max(want[0], round(want[0] * cw / gw)) if gw < want[0] - FIT_TOL else want[0]
    th = max(want[1], round(want[1] * ch / gh)) if gh < want[1] - FIT_TOL else want[1]
    tw, th = min(tw, int(want[0] * FIT_MAX)), min(th, int(want[1] * FIT_MAX))
    if cap:
        tw, th = min(tw, int(cap[0])), min(th, int(cap[1]))
    return int(tw), int(th)


def inside(r: Rect, bound: Rect | None) -> Rect:
    """把 r 平移进 bound（工作区）；比 bound 还大的那一边贴 bound 的左 / 上。尺寸不变。"""
    if bound is None:
        return r
    x = bound.x if r.w >= bound.w else _clamp(r.x, bound.x, bound.right - r.w)
    y = bound.y if r.h >= bound.h else _clamp(r.y, bound.y, bound.bottom - r.h)
    return Rect(x, y, r.w, r.h)


def resize_rect(start: Rect, edge: str, dx: float, dy: float, min_wh, max_wh, bound: Rect | None = None) -> Rect:
    """拖边 / 拖角之后的新矩形（start 和 dx / dy、min / max、bound 同一套单位）。被拖的边跟着指针走，对边 / 对角不动；
    宽高夹在 [min, max]；bound（工作区）给了就不让被拖的边出界（对边在哪儿，能长多少就到哪儿为止）。edge 不认识 → 原样。"""
    e = edge if edge in EDGES else ""
    min_w, min_h = float(min_wh[0]), float(min_wh[1])
    max_w, max_h = max(min_w, float(max_wh[0])), max(min_h, float(max_wh[1]))
    x, y, w, h = start.x, start.y, start.w, start.h
    if "e" in e:
        hi = max_w if bound is None else max(min_w, min(max_w, bound.right - start.x))
        w = _clamp(start.w + dx, min_w, hi)
    elif "w" in e:
        hi = max_w if bound is None else max(min_w, min(max_w, start.right - bound.x))
        w = _clamp(start.w - dx, min_w, hi)
        x = start.right - w
    if "s" in e:
        hi = max_h if bound is None else max(min_h, min(max_h, bound.bottom - start.y))
        h = _clamp(start.h + dy, min_h, hi)
    elif "n" in e:
        hi = max_h if bound is None else max(min_h, min(max_h, start.bottom - bound.y))
        h = _clamp(start.h - dy, min_h, hi)
        y = start.bottom - h
    return Rect(round(x), round(y), round(w), round(h))


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e6


# ---------------------------------------------------------------- 窗口生命周期
class MiniWindow:
    """一个小窗。线程规则（2.2.1 review r1 #1、tester r1 P1，照搬战报小窗）：
    - evaluate_js 一律丢到守护线程、页面 loaded 之前不发（pywebview 会同步等 loaded）；上一次还没返回时只留最新一条（`_js` 合并）。
    - open / close / hide 都 `_gen += 1`；正在建的窗口建好发现 gen 变了就销毁（BP 开始时窗口正在建，不会挂在 BP 上）。
    - close(why)：页面先播退场，EXIT_MS[why] + 0.3 秒后兜底销毁；hide()：立即销毁。隐藏 = 销毁窗口（不留隐藏的 WebView 进程，页面的计时器自然停）。
    - 所有后台工作（推送、计时）只挂在 `watch()` 上：循环条件是窗口还活着（gen 没变）；关掉 / 隐藏时第一件事就让它退出。"""

    KEY = ""                     # 设置键前缀：{KEY}_x / {KEY}_y（位置记忆，屏幕绝对坐标）、{KEY}_opacity（OPACITY_SETTING 时）
    TITLE = "Seamstress"
    PAGE = ""                    # ui/ 下的页面
    SIZE = (304, 368)            # 逻辑像素；固定，不随内容改（pywebview 的 resize 在三个平台上表现不一）
    EXIT_MS: dict = {}           # why -> 页面退场秒数
    MARGIN = MARGIN
    ANCHOR_CLIENT = True         # 没有记住的位置时贴客户端（False = 交给 pywebview 居中）
    WORK_AREA = True             # True = 用工作区（扣任务栏 / 菜单栏）；False = pywebview 的整屏
    ON_TOP = True                # 置顶
    TRANSPARENT = True
    OPACITY_SETTING = False      # True = 页面不透明度读 {KEY}_opacity；False = 固定不透明
    MAC_GLOBAL_XY = True         # Mac：建窗口传 screen=主屏、moved 改读原生 frame（全局坐标）。战报小窗为 False：照 2.3.x 的读法（见 overlay.Overlay）
    LOG_NAME = "小窗"
    CLOSE_JS = "miniClose"       # 页面上的退场函数：window.<CLOSE_JS>(why)
    FIT = True                   # 加载后量页面可见区，不够就补一次（见模块中部「尺寸自检」）
    RESIZABLE = False            # 页面四边四角能拖着改大小（resize_begin / move / end）；大小记在 {KEY}_w / {KEY}_h
    MIN_SIZE = (0, 0)            # 拖动缩放的下限 / 上限（逻辑 px）；上限还会被屏幕工作区夹住
    MAX_SIZE = (10000, 10000)

    def __init__(self, app):
        self.app = app
        self.win = None
        self.lock = threading.RLock()
        self.closing = ""                      # "" / 退场原因
        self._gen = 0
        self._loaded = False
        self._move_timer: threading.Timer | None = None
        self._js_busy = False                  # 有一条 evaluate_js 在路上
        self._js_next: str | None = None       # 路上那条回来之前又来的（只留最新的）
        self.screens_fn = None                 # 测试 / 平台注入：() -> [Rect]
        self.client_fn = None                  # () -> Rect | None
        self.js_count = 0                      # 实际发出去的 evaluate_js 次数（测试 / 性能量）
        self.want: tuple[int, int] | None = None   # 这一代窗口请求的大小（逻辑 px）
        self.fit: dict | None = None           # 最近一次尺寸自检的结果：{"want", "got", "fixed", "after"}（测试 / 日志）
        self.fit_wait = FIT_WAIT
        self._rz: dict | None = None           # 正在拖边缩放：{"edge", "start", "bound", "k", "min", "max", "last"}（原生单位）
        self._rz_pending: Rect | None = None   # Mac：主线程还没应用的最新一帧
        self._rz_seq = 0                       # 每次按下热区 +1：松手晚到的旧 move / end 对不上号就忽略

    # ---- 设置 ----
    @property
    def g(self) -> dict:
        return self.app.cfg.general

    def opacity(self) -> float:
        return opacity_from(self.g, f"{self.KEY}_opacity") if self.OPACITY_SETTING else 1.0

    def available(self) -> bool:
        if getattr(self.app, "browser_mode", False) or not getattr(self.app, "window_ok", False):
            return False
        try:
            import webview  # noqa: F401
            return True
        except Exception:
            return False

    @property
    def visible(self) -> bool:
        return self.win is not None

    def alive(self, gen: int) -> bool:
        """gen 这一代窗口还在（没被关 / 隐藏 / 换掉）。watch 循环和计时都只认它。"""
        return gen == self._gen

    # ---- 钩子（子类覆盖） ----
    def on_shown(self) -> None:
        """「显示时」：窗口建好（还没加载完页面）。"""

    def on_loaded(self) -> None:
        """页面加载完（evaluate_js 从这时起才发）。"""

    def on_hidden(self, why: str) -> None:
        """「隐藏时」：窗口已经没了（退场完 / 立即隐藏 / 被系统关掉）。基类不碰子类的内容，要清缓存、停动图在这里做。"""

    # ---- 位置 ----
    def remembered(self) -> tuple | None:
        x, y = self.g.get(f"{self.KEY}_x"), self.g.get(f"{self.KEY}_y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool) and not isinstance(y, bool):
            return int(x), int(y)
        return None

    def _screens(self) -> list[Rect]:
        if self.screens_fn is not None:
            return list(self.screens_fn() or [])
        if self.WORK_AREA:
            return work_areas() or webview_screens()
        return webview_screens()

    def _client(self):
        if not self.ANCHOR_CLIENT:
            return None
        return (self.client_fn or client_rect)()

    def _place(self, w: int, h: int) -> tuple[int | None, int | None]:
        p = self.remembered()
        if p is None and not self.ANCHOR_CLIENT:
            return None, None
        try:
            xy = place(w, h, self._screens(), self._client(), p, margin=self.MARGIN)
        except Exception:
            log.debug("读取屏幕大小失败", exc_info=True)
            xy = None
        return xy if xy is not None else (None, None)

    def reset_position(self) -> None:
        try:
            keys = {f"{self.KEY}_x": None, f"{self.KEY}_y": None}
            if self.RESIZABLE:
                keys.update({f"{self.KEY}_w": None, f"{self.KEY}_h": None})
            config_mod.save_settings(self.app.cfg, keys, None)
        except Exception:
            log.debug("清除小窗位置失败", exc_info=True)

    # ---- 建 / 关 ----
    def url(self) -> str:
        """页面地址带 `?theme=<ui_theme>`（R-007 PR D2）：页面首帧就按主题画（和主窗口、押注小窗同一做法）。
        值是收过形状的设置（"" = 格温 / "ink" / "blue-white"）；押注小窗有自己同样写法的覆盖。"""
        theme = config_mod._clean_general("ui_theme", self.g.get("ui_theme", ""))
        return self.app.url + self.PAGE + "?theme=" + theme

    def _create_kwargs(self, w: int, h: int, x, y) -> dict:
        kw = dict(width=w, height=h, x=x, y=y, resizable=False, frameless=True, easy_drag=True, on_top=self.ON_TOP,
                  focus=False, transparent=self.TRANSPARENT, background_color="#000000", shadow=False)
        if sys.platform == "darwin" and x is not None and self.MAC_GLOBAL_XY:
            try:                                       # 见模块注释：Mac 上 x / y 相对 screen= 那块屏；传主屏 = 全局坐标
                import webview
                if webview.screens:
                    kw["screen"] = webview.screens[0]
            except Exception:
                pass
        return kw

    def _open(self, gen: int, size: tuple[int, int] | None = None) -> bool:
        """建窗口（调用方已经 _gen += 1 并把 gen 传进来）。建好之前 gen 变了 → 销毁。"""
        if not self.available():
            log.info("%s：窗口组件不可用，跳过", self.LOG_NAME)
            return False
        import webview
        w, h = size or self.SIZE
        x, y = self._place(w, h)
        try:
            win = webview.create_window(self.TITLE, self.url(), **self._create_kwargs(w, h, x, y))
        except Exception:
            log.exception("%s创建失败", self.LOG_NAME)
            return False
        with self.lock:
            stale = gen != self._gen
            if not stale:
                self.win, self._loaded, self.closing = win, False, ""
                self._js_busy, self._js_next = False, None
                self.want, self.fit, self._rz, self._rz_pending = (int(w), int(h)), None, None, None
        if stale:
            self._destroy(win)
            return False
        try:
            win.events.loaded += self._on_loaded
            win.events.moved += self._on_moved
            win.events.closed += lambda *a: self._on_closed(win)
        except Exception:
            pass
        if sys.platform == "win32":                    # 见「尺寸自检」：WinForms 建窗时缩掉了边框那一圈，出现时按请求的大小再设一次
            try:
                win.events.shown += lambda *a: self._win_restore(win, int(w), int(h))
            except Exception:
                pass
        self.on_shown()
        return True

    def close(self, why: str = "user") -> None:
        """页面先播退场，后端过一会儿兜底销毁。幂等；窗口还没建好时作废正在建的那个。"""
        with self.lock:
            if self.closing:
                return
            if self.win is None:
                self._gen += 1
                return
            self.closing = why
            gen = self._gen
        self._js(self.close_code(why), force=True)
        t = threading.Timer(self.EXIT_MS.get(why, 0.22) + 0.3, self._finish, (gen,))
        t.daemon = True
        t.start()

    def close_code(self, why: str) -> str:
        """通知页面播退场的那一句（子类可以把最后一份状态一起带上，免得和推送抢顺序）。"""
        return f"window.{self.CLOSE_JS} && window.{self.CLOSE_JS}({why!r})"

    def _finish(self, gen: int) -> None:
        with self.lock:
            if gen != self._gen:
                return
            self._gen += 1                             # 关掉之后 watch 循环立刻退出
            w, self.win = self.win, None
            why, self.closing = self.closing, ""
        if w is not None:
            self._destroy(w)
            log.info("%s已关闭", self.LOG_NAME)
        self.on_hidden(why or "closed")

    def hide(self) -> None:
        """立即关（退出程序 / 关掉设置）。"""
        with self.lock:
            self._gen += 1
            w, self.win = self.win, None
            self.closing = ""
        if w is not None:
            self._destroy(w)
        self.on_hidden("hide")

    @staticmethod
    def _destroy(w) -> None:
        try:
            w.destroy()
        except Exception:
            pass

    def _on_closed(self, win) -> None:
        with self.lock:
            if self.win is not win:
                return
            self._gen += 1
            self.win, self.closing = None, ""
        self.on_hidden("closed")

    def _on_loaded(self, *a):
        self._loaded = True
        self.apply_native()
        if self.FIT:
            with self.lock:
                gen, win, want = self._gen, self.win, self.want
            if win is not None and want:
                threading.Thread(target=self._fit, args=(gen, win, want), daemon=True, name=f"mini-{self.KEY}-fit").start()
        self.on_loaded()

    # ---- 尺寸自检 ----
    def _win_restore(self, win, w: int, h: int) -> None:
        try:
            win.resize(w, h)
        except Exception:
            log.debug("%s：出现时补设大小失败", self.LOG_NAME, exc_info=True)

    @staticmethod
    def _measure(win):
        try:
            r = win.evaluate_js("[window.innerWidth, window.innerHeight]")
            return [float(r[0]), float(r[1])] if isinstance(r, (list, tuple)) and len(r) >= 2 else None
        except Exception:
            return None

    def _fit(self, gen: int, win, want: tuple[int, int]) -> None:
        """页面加载后：量可见区（CSS px），比请求的小 → 按比例补一次大小、挪回工作区、再量；还不对就记日志停手。只补一次，不循环。"""
        time.sleep(self.fit_wait)
        if not self.alive(gen) or self.win is not win:
            return
        got = self._measure(win)
        rec = {"want": list(want), "got": got, "fixed": None, "after": None}
        self.fit = rec
        if got is None:
            log.debug("%s：量不到页面可见区，跳过尺寸自检", self.LOG_NAME)
            return
        if not short_of(got, want):
            log.info("%s：页面可见区 %d×%d（请求 %d×%d）", self.LOG_NAME, got[0], got[1], want[0], want[1])
            return
        nr = self._native_rect()
        cap = cur = None
        if nr is not None and nr[2] > 0:
            cur = (nr[0].w / nr[2], nr[0].h / nr[2])          # 窗口此刻（逻辑 px）
            if nr[1] is not None:
                cap = (nr[1].w / nr[2], nr[1].h / nr[2])      # 工作区（逻辑 px）
        tw, th = fit_target(got, want, cur, cap)
        log.warning("%s：页面可见区 %d×%d 小于请求的 %d×%d，补到 %d×%d", self.LOG_NAME, got[0], got[1], want[0], want[1], tw, th)
        try:
            win.resize(tw, th)
        except Exception:
            log.warning("%s：补大小失败", self.LOG_NAME, exc_info=True)
            rec["fixed"] = False
            return
        time.sleep(self.fit_wait)
        if not self.alive(gen) or self.win is not win:
            return
        self._keep_inside()
        after = self._measure(win)
        rec["after"] = after
        rec["fixed"] = after is not None and not short_of(after, want)
        if rec["fixed"]:
            log.info("%s：补过之后可见区 %d×%d", self.LOG_NAME, after[0], after[1])
        else:
            log.warning("%s：补过一次可见区仍是 %s（请求 %d×%d），不再调整", self.LOG_NAME, after, want[0], want[1])

    def _keep_inside(self) -> None:
        """窗口补大 / 拖大后要整块留在所在屏的工作区里：出界就平移回来（尺寸不变）。"""
        nr = self._native_rect()
        if nr is None or nr[1] is None:
            return
        r, bound, _k = nr
        r2 = inside(r, bound)
        if (r2.x, r2.y) != (r.x, r.y):
            self._native_set(r2)

    # ---- 原生矩形（拖边缩放 / 自检挪位用；单位 = 原生：Windows 物理像素，Mac 点；左上原点、y 向下） ----
    def _native_rect(self):
        """(窗口矩形, 所在屏工作区, 原生单位 / 逻辑 px)；取不到 → None。测试可覆盖 native_fn。"""
        fn = getattr(self, "native_fn", None)
        if fn is not None:
            return fn()
        w = self.win
        if w is None:
            return None
        try:
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                hwnd = w.native.Handle.ToInt32()
                rc = wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
                    return None

                class MONITORINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                                ("dwFlags", wintypes.DWORD)]
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                bound = None
                hmon = user32.MonitorFromWindow(hwnd, 2)              # MONITOR_DEFAULTTONEAREST
                if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                    b = mi.rcWork
                    bound = Rect(b.left, b.top, b.right - b.left, b.bottom - b.top)
                try:
                    k = (user32.GetDpiForWindow(hwnd) or 96) / 96.0
                except AttributeError:
                    k = win_scale()
                return Rect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top), bound, k
            if sys.platform == "darwin":
                import AppKit
                n = w.native
                f = n.frame()
                main_h = AppKit.NSScreen.screens()[0].frame().size.height
                r = mac_flip(f.origin.x, f.origin.y, f.size.width, f.size.height, main_h)
                scr = n.screen()
                bound = None
                if scr is not None:
                    v = scr.visibleFrame()
                    bound = mac_flip(v.origin.x, v.origin.y, v.size.width, v.size.height, main_h)
                return r, bound, 1.0
        except Exception:
            log.debug("%s：读窗口矩形失败", self.LOG_NAME, exc_info=True)
        return None

    def _native_set(self, r: Rect) -> None:
        fn = getattr(self, "native_set_fn", None)
        if fn is not None:
            fn(r)
            return
        w = self.win
        if w is None:
            return
        try:
            if sys.platform == "win32":
                from ctypes import windll
                SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010            # 不抢焦点、不改层级（和 pywebview 自己的 resize 一样直接 SetWindowPos）
                windll.user32.SetWindowPos(w.native.Handle.ToInt32(), None, int(r.x), int(r.y), int(r.w), int(r.h),
                                           SWP_NOZORDER | SWP_NOACTIVATE)
            elif sys.platform == "darwin":
                with self.lock:
                    queued = self._rz_pending is not None
                    self._rz_pending = r
                if queued:                                               # 主线程还没处理上一帧：只换成最新的，不排队
                    return
                import AppKit
                from PyObjCTools import AppHelper
                gen = self._gen

                def apply():
                    with self.lock:
                        q, self._rz_pending = self._rz_pending, None
                        cur = self.win
                    if q is None or cur is not w or gen != self._gen:      # 换了窗口 / 关了：这一帧作废
                        return
                    n = cur.native
                    main_h = AppKit.NSScreen.screens()[0].frame().size.height
                    n.setFrame_display_(AppKit.NSMakeRect(q.x, main_h - (q.y + q.h), q.w, q.h), True)
                AppHelper.callAfter(apply)
        except Exception:
            log.debug("%s：设窗口矩形失败", self.LOG_NAME, exc_info=True)

    # ---- 拖边缩放（页面四边四角的热区调这三个；Windows / Mac 都由页面算位移、后端直接设原生矩形） ----
    def remembered_size(self) -> tuple[int, int] | None:
        w, h = self.g.get(f"{self.KEY}_w"), self.g.get(f"{self.KEY}_h")
        if _num(w) and _num(h) and w > 0 and h > 0:
            return int(w), int(h)
        return None

    def resize_begin(self, edge: str, vw=None, vh=None):
        """按下热区：记下起点矩形，返回这次拖动的序号（> 0；不能拖 → False）。vw / vh = 页面此刻的可见区（CSS px）：
        原生单位 / CSS px 的比例就从它量（DPI 不一致时也对得上）。move / end 带上序号，对不上（上一次拖动晚到的）就忽略。"""
        if not self.RESIZABLE or edge not in EDGES:
            return False
        with self.lock:
            if self.win is None or self.closing:
                return False
        nr = self._native_rect()
        if nr is None:
            return False
        r, bound, k = nr
        try:
            css = r.w / float(vw) if _num(vw) and vw > 0 else k
        except (TypeError, ValueError, ZeroDivisionError):
            css = k
        mn = (self.MIN_SIZE[0] * k, self.MIN_SIZE[1] * k)
        mx = (self.MAX_SIZE[0] * k, self.MAX_SIZE[1] * k)
        if bound is not None:
            mx = (min(mx[0], bound.w), min(mx[1], bound.h))
        with self.lock:
            self._rz_seq += 1
            self._rz = {"edge": edge, "start": r, "bound": bound, "k": k, "css": css or k, "min": mn, "max": mx, "last": r,
                        "seq": self._rz_seq}
            return self._rz_seq

    @staticmethod
    def _seq_ok(z, seq) -> bool:
        return seq is None or (_num(seq) and int(seq) == z["seq"])

    def resize_move(self, dx, dy, seq=None) -> bool:
        """拖动中：dx / dy = 指针离按下时移动了多少（屏幕 CSS px）。"""
        try:
            dx, dy = float(dx), float(dy)
        except (TypeError, ValueError):
            return False
        if not (dx == dx and dy == dy):
            return False
        with self.lock:
            z = self._rz
            if z is None or self.win is None or self.closing or not self._seq_ok(z, seq):
                return False
            r = resize_rect(z["start"], z["edge"], dx * z["css"], dy * z["css"], z["min"], z["max"], z["bound"])
            if r == z["last"]:
                return True
            z["last"] = r
        self._native_set(r)
        return True

    def resize_end(self, seq=None) -> tuple[int, int] | None:
        """松手 / 取消：记住大小（逻辑 px）。没在拖 / 序号对不上 → None。"""
        with self.lock:
            z = self._rz
            if z is None or not self._seq_ok(z, seq):
                return None
            self._rz = None
        r, k = z["last"], z["k"] or 1.0
        size = (int(round(r.w / k)), int(round(r.h / k)))
        if (r.w, r.h) != (z["start"].w, z["start"].h):
            try:
                config_mod.save_settings(self.app.cfg, {f"{self.KEY}_w": size[0], f"{self.KEY}_h": size[1]}, None)
            except Exception:
                log.debug("保存小窗大小失败", exc_info=True)
            log.info("%s：大小改成 %d×%d", self.LOG_NAME, *size)
        return size

    def edge_hover(self, on: bool) -> None:
        """Mac：指针停在缩放热区上时关掉 pywebview 的原生「按住任意处拖窗口」（不然拖边时窗口会跟着跑）；离开再打开。
        Windows 的拖窗口在页面里（customize.js），页面在热区里按下时自己挡住，不用这里。"""
        if sys.platform != "darwin" or self.win is None:
            return
        try:
            from webview.platforms.cocoa import BrowserView
            inst = BrowserView.instances.get(self.win.uid)
            if inst is not None:
                inst.easy_drag = not on
        except Exception:
            log.debug("%s：切换拖窗口失败", self.LOG_NAME, exc_info=True)

    def _on_moved(self, x, y, *a):
        """拖动时会连续触发：停下来 1 秒后再存（屏幕绝对坐标）。"""
        x, y = self._native_pos(x, y)
        if self._move_timer:
            self._move_timer.cancel()

        def save():
            try:
                config_mod.save_settings(self.app.cfg, {f"{self.KEY}_x": int(x), f"{self.KEY}_y": int(y)}, None)
            except Exception:
                log.debug("保存小窗位置失败", exc_info=True)
        self._move_timer = threading.Timer(MOVE_SAVE_SECS, save)
        self._move_timer.daemon = True
        self._move_timer.start()

    def _native_pos(self, x, y):
        """Mac：moved 事件的 y 按窗口所在屏的高度算（副屏上不是全局坐标）→ 改读原生 frame 换算（见模块注释）。"""
        if sys.platform != "darwin" or not self.MAC_GLOBAL_XY:
            return x, y
        try:
            import AppKit
            f = self.win.native.frame()                # pywebview cocoa：native = NSWindow
            main_h = AppKit.NSScreen.screens()[0].frame().size.height
            r = mac_flip(f.origin.x, f.origin.y, f.size.width, f.size.height, main_h)
            return r.x, r.y
        except Exception:
            return x, y

    # ---- 页面调用 ----
    def _js(self, code: str, force: bool = False) -> bool:
        """不等结果、不占调用线程（evaluate_js 在 WebView2 上会同步等页面返回）。页面还没加载完就不发（它加载后自己会取一次）。
        合并：上一条还在路上时只记下最新一条，回来后再发（防止 WebView2 卡住时线程越堆越多）。force = 退场通知，不被合并吃掉。"""
        with self.lock:
            w = self.win
            if w is None or not self._loaded:
                return False
            if self._js_busy and not force:
                self._js_next = code
                return True
            if not force:
                self._js_busy = True
            gen = self._gen

        def run(c):
            while True:
                try:
                    self.js_count += 1
                    w.evaluate_js(c)
                except Exception:
                    log.debug("%s evaluate_js 失败", self.LOG_NAME, exc_info=True)
                if force:
                    return
                with self.lock:
                    c, self._js_next = self._js_next, None
                    if c is None or gen != self._gen or self.win is not w:
                        self._js_busy = False
                        return
        threading.Thread(target=run, args=(code,), daemon=True, name=f"mini-{self.KEY}-js").start()
        return True

    # ---- 后台循环 ----
    def watch(self, fn, every: float, gen: int | None = None, name: str = "watch", wake: threading.Event | None = None):
        """后台循环：每 every 秒（或 wake 被置位时）调一次 fn()；fn 返回数字 = 下一次最多等几秒。gen 变了（窗口关了 / 隐藏了 / 换了）立即退出。"""
        gen = self._gen if gen is None else gen

        def loop():
            wait = every
            while self.alive(gen):
                if wake is not None:
                    wake.wait(max(0.0, wait))
                    wake.clear()
                else:
                    time.sleep(max(0.0, wait))
                if not self.alive(gen):
                    return
                try:
                    r = fn()
                except Exception:
                    log.debug("%s 后台循环出错", self.LOG_NAME, exc_info=True)
                    r = None
                wait = min(every, r) if isinstance(r, (int, float)) and r >= 0 else every
        t = threading.Thread(target=loop, daemon=True, name=f"mini-{self.KEY}-{name}")
        t.start()
        return t

    # ---- 原生属性 ----
    def apply_native(self) -> None:
        """不穿透鼠标（小窗要能点）；Mac：客户端全屏时也显示在上面。"""
        w = self.win
        if w is None:
            return
        try:
            native = w.native
            if sys.platform == "win32":
                from ctypes import windll
                hwnd = native.Handle.ToInt32()
                GWL_EXSTYLE, WS_EX_TRANSPARENT = -20, 0x20
                ex = windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex & ~WS_EX_TRANSPARENT)
            elif sys.platform == "darwin":
                from PyObjCTools import AppHelper

                def apply():
                    native.setIgnoresMouseEvents_(False)
                    native.setCollectionBehavior_((1 << 0) | (1 << 8))   # CanJoinAllSpaces | FullScreenAuxiliary
                AppHelper.callAfter(apply)
        except Exception:
            log.warning("设置%s窗口属性失败", self.LOG_NAME, exc_info=True)

    # 兼容旧名
    def apply_clickthrough(self) -> None:
        self.apply_native()
