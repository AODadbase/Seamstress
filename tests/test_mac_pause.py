"""Mac：暂停前后都确认网易云有没有在出声，不会把它按回播放。"""
import os, sys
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
