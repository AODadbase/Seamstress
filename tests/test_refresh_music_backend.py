"""2.2 UI 刷新 A 的后端部分：manage_hint_v 设置键、试听接口（Director.preview）、配乐屏进度（AudioEngine.progress）、隐藏场景标记。"""
import os
import time

import pytest

from seamstress import audio as audio_mod
from seamstress import config as config_mod
from seamstress.director import Director

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_manage_hint_v_is_a_registered_clean_general_key():
    assert config_mod.DEFAULT_GENERAL["manage_hint_v"] == 0
    assert "manage_hint_v" in config_mod.NEW_GENERAL_KEYS_2_2
    assert config_mod._clean_general("manage_hint_v", "1") == 1
    assert config_mod._clean_general("manage_hint_v", -5) == 0
    assert config_mod._clean_general("manage_hint_v", 10 ** 6) == 99


def test_manage_hint_v_survives_save_and_load(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "settings_path", lambda: str(tmp_path / "settings.json"))
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    config_mod.save_settings(cfg, general={"manage_hint_v": 1})
    assert config_mod.load_settings()["general"]["manage_hint_v"] == 1
    assert config_mod.load(os.path.join(ROOT, "config.toml")).general["manage_hint_v"] == 1


def test_hidden_kill_scenes_report_shown_flag():
    g = dict(config_mod.DEFAULT_GENERAL)
    assert not config_mod.moment_shown(g, "solo_kill")
    g["show_solo_kill"] = True
    assert config_mod.moment_shown(g, "solo_kill") and config_mod.moment_shown(g, "lobby")


class Eng:
    def __init__(self):
        self.remote = []

    def play_remote(self, mid, kind, ref, label=""):
        self.remote.append((mid, kind, ref, label))


def test_preview_plays_the_song_for_that_scene_without_changing_settings():
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    before = vars(cfg.moments["lobby"]).copy()
    eng = Eng()
    d = Director(cfg, eng, clock=time.monotonic)
    d.preview("lobby", "123", "Song")
    assert eng.remote == [("lobby", "song", "123", "Song")] and d.manual_stop
    assert vars(cfg.moments["lobby"]) == before
    d.preview("nope", "1"); d.preview("lobby", "")
    assert len(eng.remote) == 1


class Lib:
    def dur(self, sid):
        return 200.0


class PB:
    def __init__(self, end, external=False):
        self.song, self.track_end, self.external, self.stopping = "s1", end, external, False


@pytest.mark.parametrize("paused", [False, True])
def test_progress_from_track_end(paused):
    e = audio_mod.AudioEngine.__new__(audio_mod.AudioEngine)
    now = time.monotonic()
    e.library, e.pending = Lib(), None
    e.paused_at = now if paused else None
    e.current = PB(now + 150.2)                # 还剩 150 秒（+ 0.2 秒缓冲）→ 已放 50 秒
    pos, dur = e.progress()
    assert dur == 200.0 and abs(pos - 50) < 0.5
    e.current = None
    assert e.progress() == (0.0, 0.0)
