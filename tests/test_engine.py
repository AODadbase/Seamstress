"""音频引擎：直接切歌（不淡入淡出）、没声音自动换歌、切歌判断不联网。"""
import os
import time

from seamstress import audio, config, netease


class FakeBackend:
    def __init__(self):
        self.gains, self.plays, self.pauses, self.levels = [], 0, 0, []
        self.player = "cloudmusic.exe"

    def ext_prepare(self, mute=True):
        return False

    def ext_play(self): self.plays += 1
    def ext_pause(self): self.pauses += 1
    def ext_set_gain(self, g): self.gains.append(g)
    def ext_restore(self): pass
    def apply_duck(self, v, settled): pass

    def music_levels(self, external, now):
        return [(now, lv) for lv in self.levels]

    def shutdown(self): pass


class FakeLib:
    def __init__(self):
        self.tracks = {"rift": ["1", "2", "3"], "baron": ["9"]}

    def scene_tracks(self, s): return list(self.tracks.get(s, []))
    def scene_fallback(self, s): return None
    def scene_label(self, s): return ("playlist", s)
    def name(self, sid): return "song" + sid
    def dur(self, sid): return 200


def make(monkeypatch):
    cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    cfg.general["music_fade"] = False
    played = []
    monkeypatch.setattr(netease, "play", lambda kind, id_: played.append((kind, id_)))
    monkeypatch.setattr(netease, "now_playing_title", lambda: None)
    monkeypatch.setattr(netease, "tracks_of", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不该联网")))
    eng = audio.AudioEngine(cfg, on_finished=lambda mid: None)
    eng.backend = FakeBackend()
    eng.library = FakeLib()
    eng.mixer_ok = False
    return eng, cfg, played


def test_switch_is_direct_without_fades(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    assert eng.current.cfg.id == "rift" and eng.music.value == 1.0
    eng._cmd_play(cfg.moments["baron"])
    assert eng.current.cfg.id == "baron" and eng.pending is None   # 不再先淡出等 0
    assert played[-1] == ("song", "9")
    eng._tick(0.03, time.monotonic())
    if os.name == "nt":
        assert not eng.backend.gains                                 # Windows 上不碰播放器音量


def test_silent_song_is_skipped(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.backend.levels = [0.2]
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    eng._tick(0.03, t)
    assert eng.levels_ok
    first = eng.current.netease[1]
    eng.backend.levels = [0.0]
    eng._tick(0.03, t + audio.SILENCE_SKIP_SECS + 1)
    assert first in eng.bad_songs
    assert eng.current.netease[1] != first and len(played) == 2


def test_event_song_hands_back_to_phase_music(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.resume_target = lambda: cfg.moments["rift"]
    eng._cmd_play(cfg.moments["baron"])
    eng.current.end_at = time.monotonic() - 1
    eng._tick(0.03, time.monotonic())
    assert eng.current.cfg.id == "rift" and not eng.current.stopping
