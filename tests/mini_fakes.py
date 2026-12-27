"""小窗测试共用的假 pywebview（不是测试文件）：create_window 记下参数、返回一个能记 evaluate_js 的假窗口。"""
from __future__ import annotations

import sys
import threading
import time
import types


class _Ev(list):
    def __iadd__(self, f):
        self.append(f)
        return self

    def fire(self, *a):
        for f in list(self):
            f(*a)


class FakeWin:
    def __init__(self, title="", url="", **kw):
        self.title, self.url, self.kw = title, url, kw
        self.js: list[str] = []
        self.destroyed = False
        self.js_delay = 0.0
        self.native = None
        self.inner = None                  # (innerWidth, innerHeight)：设了就让「量可见区」的那句 evaluate_js 返回它（尺寸自检用）
        self.resizes: list[tuple[int, int]] = []
        self.on_resize = None              # resize 时的回调（模拟窗口变大后可见区跟着变）
        self._lk = threading.Lock()
        ev = types.SimpleNamespace()
        for n in ("loaded", "moved", "closed", "shown"):
            setattr(ev, n, _Ev())
        self.events = ev

    def evaluate_js(self, s):
        if self.js_delay:
            time.sleep(self.js_delay)
        with self._lk:
            self.js.append(s)
        if "innerWidth" in s and self.inner is not None:
            return list(self.inner)
        return None

    def resize(self, w, h, *a):
        self.resizes.append((int(w), int(h)))
        if self.on_resize:
            self.on_resize(self, int(w), int(h))

    def destroy(self):
        self.destroyed = True


def install(monkeypatch, screens=None, delay: float = 0.0):
    """把 sys.modules['webview'] 换成假的；返回 made（建过的 FakeWin 列表）。"""
    made: list[FakeWin] = []

    def create_window(title, url=None, **kw):
        if delay:
            time.sleep(delay)
        w = FakeWin(title, url, **kw)
        made.append(w)
        return w
    fake = types.SimpleNamespace(create_window=create_window, screens=list(screens or []))
    monkeypatch.setitem(sys.modules, "webview", fake)
    return made


def fake_app(general: dict | None = None):
    g = {"language": "zh", "overlay": True}
    g.update(general or {})
    return types.SimpleNamespace(cfg=types.SimpleNamespace(general=g), url="http://127.0.0.1:1/", window_ok=True,
                                 browser_mode=False, postgame=None)


def wait_until(cond, timeout=2.0, step=0.01):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(step)
    return bool(cond())
