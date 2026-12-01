import base64, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import netease, config


def test_parse_links():
    assert netease.parse_link("https://music.163.com/song?id=506196018&userid=1") == ("song", "506196018")
    assert netease.parse_link("https://music.163.com/#/playlist?id=3063886556") == ("playlist", "3063886556")
    assert netease.parse_link("分享歌单：https://music.163.com/playlist?app_version=9.0&id=2472410487&userid=5 (来自@网易云音乐)") == ("playlist", "2472410487")
    assert netease.parse_link("https://y.music.163.com/m/song?id=29401226") == ("song", "29401226")
    assert netease.parse_link("song:123") == ("song", "123")
    assert netease.parse_link("hello") is None


def test_orpheus_url():
    u = netease.orpheus_url("playlist", "3063886556")
    assert u.startswith("orpheus://")
    assert json.loads(base64.b64decode(u[len("orpheus://"):])) == {"type": "playlist", "id": "3063886556", "cmd": "play"}


def test_presets_applied():
    cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    assert cfg.moments["baron"].netease_id == "506196018"
    assert cfg.moments["champ_select"].netease_type == "playlist"
    assert all(m.netease_id for m in cfg.moments.values())


def test_client_switch_never_steals_focus(monkeypatch):
    """用网易云客户端换歌：你在游戏里时，一定启动窗口拦截；网易云本来开着就放回后面，没开就藏回托盘。"""
    import ctypes
    import types
    from seamstress import netease as ne
    calls = []
    monkeypatch.setattr(ne, "_user32", lambda: types.SimpleNamespace(GetForegroundWindow=lambda: 42))
    monkeypatch.setattr(ne, "_window_process_name", lambda h: "league of legends.exe")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(
        shell32=types.SimpleNamespace(ShellExecuteW=lambda *a: calls.append("open"))), raising=False)
    monkeypatch.setattr(ne, "_suppress_windows", lambda prev, name, hide=True, secs=None: calls.append((hide, secs)))
    monkeypatch.setattr(ne, "_minimize_when_shown", lambda prev: calls.append("min"))

    class SyncThread:
        def __init__(self, target, args=(), kwargs=None, **_): self.f, self.a, self.k = target, args, kwargs or {}
        def start(self): self.f(*self.a, **self.k)
    monkeypatch.setattr("threading.Thread", SyncThread)

    monkeypatch.setattr(ne, "_netease_window_visible_now", lambda: True)
    ne._play_windows_background("orpheus://x", fresh=False)
    assert calls == ["open", (False, ne.SUPPRESS_SECS)]          # 本来开着：不藏，但不让它抢焦点
    calls.clear()
    monkeypatch.setattr(ne, "_netease_window_visible_now", lambda: False)
    ne._play_windows_background("orpheus://x", fresh=False)
    assert calls == ["open", (True, ne.SUPPRESS_SECS)]           # 在托盘里：藏回去
    calls.clear()
    ne._play_windows_background("orpheus://x", fresh=True)
    assert calls == ["open", (True, ne.FRESH_SUPPRESS_SECS)]     # 新开：盯得更久
