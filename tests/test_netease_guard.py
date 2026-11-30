"""网易云换歌时不让它弹出来：用假的 Windows 接口检查拦截逻辑。"""
import sys
import threading
import types

from seamstress import netease


class FakeU32:
    def __init__(self, game, wins):
        self.fg = game
        self.wins = wins            # hwnd -> [visible, iconic]
        self.calls = []

    def GetForegroundWindow(self):
        return self.fg

    def ShowWindow(self, h, cmd):
        self.calls.append(("show", h, cmd))
        if cmd == 0:
            self.wins[h][0] = False
        if cmd == 7:
            self.wins[h][1] = True
        return True

    def SetWindowPos(self, h, *a):
        self.calls.append(("bottom", h))
        return True


def run(monkeypatch, before, after, steal_focus):
    game = 100
    u = FakeU32(game, {h: list(v) for h, v in before.items()})
    monkeypatch.setattr(netease, "_user32", lambda: u)
    monkeypatch.setattr(netease, "_cm_pids", lambda: {1})
    monkeypatch.setattr(netease, "_cm_windows", lambda pids: {h: tuple(v) for h, v in u.wins.items()})
    monkeypatch.setattr(netease, "_window_process_name", lambda h: "league of legends.exe" if h == game else "cloudmusic.exe")
    focused = []
    monkeypatch.setattr(netease, "_force_foreground", lambda h: (focused.append(h), setattr(u, "fg", h)))

    def shell(*a):                       # 网易云收到链接：窗口状态变成 after，可能抢焦点
        for h, v in after.items():
            u.wins[h] = list(v)
        if steal_focus:
            u.fg = steal_focus
    fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(shell32=types.SimpleNamespace(ShellExecuteW=shell)))
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes)
    started = []
    real_thread = threading.Thread
    monkeypatch.setattr(threading, "Thread", lambda target, **k: started.append(target) or real_thread(target=lambda: None))
    t = [0.0]
    import time as _t
    monkeypatch.setattr(_t, "monotonic", lambda: t.__setitem__(0, t[0] + 1) or t[0])
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    netease._play_windows_background("orpheus://x")
    monkeypatch.undo()
    return u, focused, started


def test_hidden_window_is_hidden_again(monkeypatch):
    u, focused, started = run(monkeypatch, {5: (False, False)}, {5: (True, False)}, steal_focus=5)
    assert started
    import time
    # 在真实时间里跑守护：最多 8 次循环
    t = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: t.__setitem__(0, t[0] + 1) or t[0])
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setattr(netease, "_user32", lambda: u)
    monkeypatch.setattr(netease, "_cm_pids", lambda: {1})
    monkeypatch.setattr(netease, "_cm_windows", lambda pids: {h: tuple(v) for h, v in u.wins.items()})
    monkeypatch.setattr(netease, "_force_foreground", lambda h: (focused.append(h), setattr(u, "fg", h)))
    started[0]()
    assert ("show", 5, 0) in u.calls          # 收回托盘
    assert focused and focused[0] == 100      # 焦点还给游戏
    assert not u.wins[5][0]


def test_minimized_window_goes_back_to_minimized(monkeypatch):
    u, focused, started = run(monkeypatch, {5: (True, True)}, {5: (True, False)}, steal_focus=None)
    import time
    t = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: t.__setitem__(0, t[0] + 1) or t[0])
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setattr(netease, "_user32", lambda: u)
    monkeypatch.setattr(netease, "_cm_pids", lambda: {1})
    monkeypatch.setattr(netease, "_cm_windows", lambda pids: {h: tuple(v) for h, v in u.wins.items()})
    started[0]()
    assert ("show", 5, 7) in u.calls
    assert u.wins[5][1]
