import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress.beat import BeatTracker


def synth(tr, bpm=120, seconds=10, start=0.0):
    beat = 60 / bpm
    t = start
    while t < start + seconds:
        k = int(round((t - start) / beat))
        dist = abs((t - start) - k * beat)
        accent = 1.0 if k % 4 == 0 else 0.55
        lv = 0.15 + accent * math.exp(-dist / 0.05)
        tr.feed(t, lv)
        t += 0.023
    return beat


def test_finds_bar_starts():
    tr = BeatTracker()
    beat = synth(tr)
    a = tr.analyze(10.0)
    assert a is not None and abs(a["period"] - beat) < 0.03
    # 120 BPM：小节开头在 0, 2, 4, 6, 8 秒
    tr._cache = None
    assert tr.is_cut_point(8.0) is True
    tr._cache = None
    assert tr.is_cut_point(9.0) is False


def test_no_data_returns_none():
    tr = BeatTracker()
    assert tr.is_cut_point(1.0) is None
