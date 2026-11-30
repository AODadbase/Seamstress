"""网易云以外的播放器：Spotify 链接、独立歌曲库、放指定的歌。"""
import json
import os
import sys
import time

import pytest

from seamstress import audio, config as config_mod, library as library_mod, netease, sources

SP_TRACK = "4uLU6hMCjMI75M1A2tKUQC"
SP_LIST = "37i9dQZF1DXcBWIGoYBM5M"


class FakeResp:
    def __init__(self, text): self.text = text
    def raise_for_status(self): pass


class FakeSession:
    def __init__(self, data): self.data, self.urls = data, []

    def get(self, url, **kw):
        self.urls.append(url)
        page = json.dumps({"props": {"pageProps": {"state": {"data": {"entity": self.data}}}}})
        return FakeResp(f'<html><script id="__NEXT_DATA__" type="application/json">{page}</script></html>')


def test_spotify_parse():
    assert sources.spotify_parse(f"https://open.spotify.com/track/{SP_TRACK}?si=abc") == ("track", SP_TRACK)
    assert sources.spotify_parse(f"https://open.spotify.com/intl-zh/playlist/{SP_LIST}") == ("playlist", SP_LIST)
    assert sources.spotify_parse(f"spotify:album:{SP_LIST}") == ("album", SP_LIST)
    assert sources.spotify_parse("https://music.163.com/song?id=1") is None
    assert sources.spotify_uri("sp:" + SP_TRACK) == "spotify:track:" + SP_TRACK


def test_spotify_fetch_playlist():
    s = FakeSession({"name": "Mix", "trackList": [
        {"uri": "spotify:track:" + SP_TRACK, "title": "Rags", "subtitle": "Someone", "duration": 201000},
        {"uri": "spotify:episode:xxxxxxxxxxxxxxxxxxxxxx", "title": "播客"},   # 不是歌，跳过
    ]})
    name, rows = sources.spotify_fetch("playlist", SP_LIST, session=s)
    assert name == "Mix" and rows == [("sp:" + SP_TRACK, "Rags", "Someone", 201)]
    assert s.urls == [f"https://open.spotify.com/embed/playlist/{SP_LIST}"]


def test_spotify_fetch_single_track():
    s = FakeSession({"name": "Rags", "subtitle": "Someone", "duration": 1000, "uri": "spotify:track:" + SP_TRACK})
    name, rows = sources.spotify_fetch("track", SP_TRACK, session=s)
    assert rows[0][0] == "sp:" + SP_TRACK and rows[0][1] == "Rags"


def test_caps():
    assert sources.caps("netease")["search"] and sources.caps("spotify")["links"]
    assert not sources.caps("spotify")["search"] and sources.caps("spotify")["specific"]
    assert not any(sources.caps("qqmusic").values()) and not any(sources.caps("kugou").values())
    assert sources.caps("applemusic")["specific"] == (sys.platform == "darwin")


def test_play_item_spotify_plays_that_song(monkeypatch):
    calls = []
    monkeypatch.setattr(sources, "_osa", lambda script, timeout=15: calls.append(("osa", script)) or "")
    monkeypatch.setattr(netease, "play_uri_quietly", lambda uri, exe: calls.append(("uri", uri, exe)))
    monkeypatch.setattr(netease, "play", lambda *a: (_ for _ in ()).throw(AssertionError("不该叫网易云")))
    assert sources.play_item("spotify", "sp:" + SP_TRACK)
    if sys.platform == "darwin":
        assert calls == [("osa", f'tell application "Spotify" to play track "spotify:track:{SP_TRACK}"')]
    else:
        assert calls == [("uri", "spotify:track:" + SP_TRACK, "spotify.exe")]
    assert not sources.play_item("qqmusic", "x") and not sources.play_item("kugou", "x")


def test_am_rows_parse(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sources, "_osa", lambda s, timeout=15: "ABC\tSong\tArtist\t215\nbroken line\n")
    r = sources.am_search("song")
    assert r == [{"type": "song", "id": "am:ABC", "name": "Song", "artist": "Artist", "sub": "Artist",
                  "duration": 215, "cover": "", "vip": False}]
    monkeypatch.setattr(sources, "_osa", lambda s, timeout=15: "My List\nABC\tSong\tArtist\t215\n")
    assert sources.am_playlist_tracks("P1") == ("My List", [("am:ABC", "Song", "Artist", 215)])
    assert sources._q('a"b\\c') == '"a\\"b\\\\c"'


# ---------------- 每个播放器独立的歌曲库 ----------------
@pytest.fixture
def appdir(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    monkeypatch.setattr(netease, "tracks_of", lambda *a, **k: [("11", "A", ["X"], 200)])
    return tmp_path


def test_libraries_are_separate(appdir, monkeypatch):
    ne = library_mod.Library()
    sp = library_mod.Library("spotify")
    assert ne.playlists and not sp.playlists          # 预设歌单只给网易云（网易云的歌在 Spotify 放不了）
    sp.add_song("sp:" + SP_TRACK, "Rags", "Someone", 201)
    assert os.path.exists(appdir / "library-spotify.json")
    assert "sp:" + SP_TRACK not in library_mod.Library().songs
    assert "sp:" + SP_TRACK in library_mod.Library("spotify").songs


def test_spotify_playlist_sync(appdir, monkeypatch):
    monkeypatch.setattr(sources, "spotify_fetch", lambda kind, sid, session=None:
                        ("Mix", [("sp:" + SP_TRACK, "Rags", "Someone", 201)]))
    sp = library_mod.Library("spotify")
    p = sp.add_synced(SP_LIST, "Mix", source="spotify", source_kind="playlist")
    assert p["songs"] == ["sp:" + SP_TRACK] and p["source"] == "spotify"
    monkeypatch.setattr(netease, "songs_info", lambda ids: (_ for _ in ()).throw(AssertionError("不该查网易云")))
    sp.refresh_stale(max_age=0)


# ---------------- 引擎：放指定的歌，不是只按“播放” ----------------
class FakeBackend:
    def __init__(self): self.plays = 0
    def ext_prepare(self, mute=True): return False
    def ext_play(self): self.plays += 1
    def ext_pause(self): pass
    def ext_set_gain(self, g): pass
    def ext_restore(self): pass
    def apply_duck(self, v, settled): pass
    def music_levels(self, external, now): return []
    def shutdown(self): pass


class SpLib:
    tracks = {"rift": ["sp:" + SP_TRACK, "12345"], "baron": ["sp:" + SP_LIST]}
    def scene_tracks(self, s): return list(self.tracks.get(s, []))
    def scene_fallback(self, s): return None
    def scene_label(self, s): return ("playlist", s)
    def name(self, sid): return sid
    def dur(self, sid): return 200
    def local_path(self, sid): return None
    def is_sfx(self, sid): return False
    def has_music(self, s): return bool(self.tracks.get(s))


def make_engine(monkeypatch, player):
    cfg = config_mod.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    cfg.general["music_fade"] = False
    cfg.general["player"] = player
    items = []
    monkeypatch.setattr(sources, "play_item", lambda p, item: items.append((p, item)) or True)
    monkeypatch.setattr(netease, "play", lambda *a: (_ for _ in ()).throw(AssertionError("不该叫网易云")))
    monkeypatch.setattr(netease, "now_playing_title", lambda: None)
    eng = audio.AudioEngine(cfg, on_finished=lambda mid: None)
    eng.backend = FakeBackend()
    eng.library = SpLib()
    eng.mixer_ok = False
    return eng, cfg, items


def test_spotify_plays_the_requested_song(monkeypatch):
    eng, cfg, items = make_engine(monkeypatch, "spotify")
    eng._cmd_play(cfg.moments["rift"])
    # 只挑 Spotify 的歌（网易云的 12345 跳过），并且让 Spotify 放这一首，而不是只按“播放”
    assert items == [("spotify", "sp:" + SP_TRACK)] and eng.backend.plays == 0
    eng._cmd_play(cfg.moments["baron"])
    assert items[-1] == ("spotify", "sp:" + SP_LIST)


def test_music_folder_per_player(monkeypatch):
    eng, cfg, _ = make_engine(monkeypatch, "spotify")
    m = cfg.moments["lobby"]
    assert eng._music_path(m).replace("\\", "/").endswith("music/spotify/lobby")
    cfg.general["player"] = "netease"
    assert eng._music_path(m) == cfg.resolve_path(m.music)


def test_qq_music_only_resumes_queue(monkeypatch):
    eng, cfg, items = make_engine(monkeypatch, "qqmusic")
    assert eng.has_music(cfg.moments["rift"])           # 没法指定歌：继续放它的队列
    eng._cmd_play(cfg.moments["rift"])
    assert not items and eng.backend.plays == 1
