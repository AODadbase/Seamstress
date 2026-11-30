"""播放/暂停是切换键：只在需要时按，按完没生效再补一次。"""
from seamstress import volume_win


def make(monkeypatch, states):
    b = volume_win.WinBackend.__new__(volume_win.WinBackend)
    seq = list(states)
    presses = []
    monkeypatch.setattr(b, "_ext_sounding", lambda secs=0.4: seq.pop(0))
    monkeypatch.setattr(volume_win, "press_play_pause", lambda: presses.append(1))
    monkeypatch.setattr(volume_win.time, "sleep", lambda s: None)
    return b, presses


def test_pause_when_already_paused_does_not_press(monkeypatch):
    b, presses = make(monkeypatch, [False])
    b.ext_pause()
    assert presses == []


def test_pause_presses_once(monkeypatch):
    b, presses = make(monkeypatch, [True, False])
    b.ext_pause()
    assert len(presses) == 1


def test_pause_never_presses_twice(monkeypatch):
    # 按完后网易云还在渐弱：不能补按，否则会按回播放
    b, presses = make(monkeypatch, [True, True, True])
    b.ext_pause()
    assert len(presses) == 1


def test_play_when_already_playing_does_not_press(monkeypatch):
    b, presses = make(monkeypatch, [True])
    b.ext_play()
    assert presses == []
