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


def test_client_switch_never_steals_focus(monkeypatch, module_threading):
    """用网易云客户端换歌、你在游戏里：先把网易云所有窗口隐身、锁住前台，再发链接，然后盯着新窗口。"""
    import ctypes
    import types
    from seamstress import netease as ne
    calls = []
    monkeypatch.setattr(ne, "_user32", lambda: types.SimpleNamespace(GetForegroundWindow=lambda: 42))
    monkeypatch.setattr(ne, "_window_process_name", lambda h: "league of legends.exe")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(
        shell32=types.SimpleNamespace(ShellExecuteW=lambda *a: calls.append("open"))), raising=False)
    monkeypatch.setattr(ne, "_all_top_windows", lambda prefix="cloudmusic": [7, 8])
    monkeypatch.setattr(ne, "_cloak", lambda h: calls.append(("cloak", h)))
    monkeypatch.setattr(ne, "_lock_foreground", lambda lock: calls.append(("lock", lock)) or True)
    monkeypatch.setattr(ne, "_suppress_windows", lambda prev, name, **kw: calls.append(("guard", kw["secs"], kw["cloak"])))
    monkeypatch.setattr(ne, "_minimize_when_shown", lambda prev: calls.append("min"))

    class SyncThread:
        def __init__(self, target, args=(), kwargs=None, **_): self.f, self.a, self.k = target, args, kwargs or {}
        def start(self): self.f(*self.a, **self.k)
    module_threading(ne, "_threading", Thread=SyncThread)         # 只换 netease 看到的那一份，不动标准库

    ne._play_windows_background("orpheus://x", fresh=False)
    assert calls == [("cloak", 7), ("cloak", 8), ("lock", True), "open", ("guard", ne.SUPPRESS_SECS, True)]
    calls.clear()
    ne._play_windows_background("orpheus://x", fresh=True)
    assert calls[-1] == ("guard", ne.FRESH_SUPPRESS_SECS, True)       # 新开：盯得更久
    ne._SUPPRESSING[0] = 0


def test_uncloak_noop_off_windows():
    from seamstress import netease as ne
    ne.uncloak_all()                                                   # 非 Windows / 没隐身过：什么都不做
