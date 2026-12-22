"""Mac：暂停前后都确认网易云有没有在出声，不会把它按回播放。"""
import os, sys
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import volume_mac


def make(seq, menu_ok=False):
    b = volume_mac.MacBackend({})
    calls = {"key": 0, "menu": 0, "gain": []}
    it = iter(seq)
    b._sounding = lambda secs=0.5: next(it)
    b._media_key = lambda: calls.__setitem__("key", calls["key"] + 1)
    b._menu_pause = lambda: calls.__setitem__("menu", calls["menu"] + 1) or menu_ok
    b.ext_set_gain = lambda g: calls["gain"].append(g)
    return b, calls


def test_already_paused_no_key():
    b, c = make([False])
    b.ext_pause()
    assert c["key"] == 0


def test_key_works():
    b, c = make([True, False])
    b.ext_pause()
    assert c["key"] == 1 and c["menu"] == 0 and not b._keep_muted


def test_key_ignored_menu_works():
    b, c = make([True, True, False], menu_ok=True)
    b.ext_pause()
    assert c["key"] == 1 and c["menu"] == 1 and not b._keep_muted


def test_nothing_works_stays_muted():
    b, c = make([True, True, True], menu_ok=True)
    b.ext_pause()
    assert c["key"] == 1 and b._keep_muted and c["gain"] == [0.0]
    b.ext_tap = type("T", (), {"alive": True, "close": lambda s: (_ for _ in ()).throw(AssertionError)})()
    b._check = lambda t: t
    b.ext_restore()            # 保持静音：不关 tap


def test_dead_tap_respawn_throttled(monkeypatch):
    """PR D 复审 10：静音过渡每轮（0.03 秒）都设增益——tap 没了时最多每 0.25 秒试着起一次（找进程 + 起 lolduck），
    增益照样记下来，起好时用最新的。"""
    b = volume_mac.MacBackend({})
    clock = [100.0]
    monkeypatch.setattr(volume_mac.time, "monotonic", lambda: clock[0])
    finds, starts = [], []
    monkeypatch.setattr(volume_mac, "find_pids", lambda names: finds.append(clock[0]) or [])
    b._start_tap = lambda pids, gain: starts.append((clock[0], gain)) or None
    for k in range(20):                                     # 0.6 秒，每 0.03 秒设一次
        b.ext_set_gain(1.0 - k * 0.05)
        clock[0] += 0.03
    assert len(starts) == 3 and len(finds) == 3              # 100.0 / 100.27 / 100.54
    assert b.ext_gain == pytest.approx(0.05)

    class T:
        alive = True
        def __init__(self): self.gains = []
        def set(self, g): self.gains.append(g)
    tap = T()
    b._check = lambda t: t
    b._start_tap = lambda pids, gain: tap
    clock[0] += 1.0
    b.ext_set_gain(0.0)
    b.ext_set_gain(0.2)                                     # tap 在：每次都设，不再找进程
    assert tap.gains == [0.0, 0.2]
