"""对局中的透明小窗：置顶、无边框、不抢焦点，显示自己实时估算的承伤 / 治疗。

只是一个普通的置顶窗口，不注入游戏、不读内存。Windows 上游戏要用“无边框”或“窗口”模式，
独占全屏时任何窗口都盖不上去。
"""
from __future__ import annotations

import logging
import sys
import threading

from . import config as config_mod

log = logging.getLogger(__name__)

W, H = 268, 150


class Overlay:
    def __init__(self, app):
        self.app = app
        self.win = None
        self.lock = threading.Lock()
        self.in_game = False
        self._preview_timer: threading.Timer | None = None
        self._move_timer: threading.Timer | None = None

    @property
    def g(self) -> dict:
        return self.app.cfg.general

    def available(self) -> bool:
        if getattr(self.app, "browser_mode", False) or not getattr(self.app, "window_ok", False):
            return False
        try:
            import webview  # noqa: F401
            return True
        except Exception:
            return False

    # ---- 对局开始 / 结束 ----
    def set_game(self, on: bool) -> None:
        self.in_game = on
        if on and self.g.get("overlay", True):
            self.show()
        elif not on and not self._preview_timer:
            self.hide()

    def preview(self, secs: float = 20) -> bool:
        """不在对局里时先显示一会儿，方便拖到合适的位置。"""
        if not self.show():
            return False
        if self._preview_timer:
            self._preview_timer.cancel()

        def done():
            self._preview_timer = None
            if not self.in_game:
                self.hide()
        self._preview_timer = threading.Timer(secs, done)
        self._preview_timer.daemon = True
        self._preview_timer.start()
        return True

    def show(self) -> bool:
        with self.lock:
            if self.win is not None:
                return True
            if not self.available():
                log.info("对局小窗：窗口组件不可用，跳过")
                return False
            import webview
            x, y = self.g.get("overlay_x"), self.g.get("overlay_y")
            try:
                self.win = webview.create_window(
                    "Seamstress Live", self.app.url + "overlay.html", width=W, height=H,
                    x=int(x) if isinstance(x, (int, float)) else None, y=int(y) if isinstance(y, (int, float)) else None,
                    resizable=False, frameless=True, easy_drag=True, on_top=True, focus=False,
                    transparent=True, background_color="#000000", shadow=False)
            except Exception:
                log.exception("对局小窗创建失败")
                self.win = None
                return False
            try:
                self.win.events.loaded += self._on_loaded
                self.win.events.moved += self._on_moved
                self.win.events.closed += self._on_closed
            except Exception:
                pass
            log.info("对局小窗已显示")
            return True

    def hide(self) -> None:
        with self.lock:
            w, self.win = self.win, None
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass

    def _on_closed(self, *a):
        self.win = None

    def _on_loaded(self, *a):
        self.apply_clickthrough()

    def _on_moved(self, x, y, *a):
        # 拖动时会连续触发：停下来 1 秒后再保存位置
        if self._move_timer:
            self._move_timer.cancel()

        def save():
            try:
                config_mod.save_settings(self.app.cfg, {"overlay_x": int(x), "overlay_y": int(y)}, None)
            except Exception:
                log.debug("保存小窗位置失败", exc_info=True)
        self._move_timer = threading.Timer(1.0, save)
        self._move_timer.daemon = True
        self._move_timer.start()

    # ---- 鼠标穿透 ----
    def apply_clickthrough(self) -> None:
        w = self.win
        if w is None:
            return
        on = bool(self.g.get("overlay_clickthrough", False))
        try:
            native = w.native
            if sys.platform == "win32":
                from ctypes import windll
                hwnd = native.Handle.ToInt32()
                GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TRANSPARENT, LWA_ALPHA = -20, 0x80000, 0x20, 0x2
                ex = windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                if on:
                    windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT)
                    windll.user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)
                else:
                    windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex & ~WS_EX_TRANSPARENT)
            elif sys.platform == "darwin":
                from PyObjCTools import AppHelper

                def apply():
                    native.setIgnoresMouseEvents_(on)
                    # 能显示在全屏的游戏上面（全屏应用有自己的桌面空间）
                    native.setCollectionBehavior_((1 << 0) | (1 << 8))   # CanJoinAllSpaces | FullScreenAuxiliary
                AppHelper.callAfter(apply)
        except Exception:
            log.warning("设置小窗鼠标穿透失败", exc_info=True)
