import pytest

from seamstress import config as config_mod
from seamstress import library as library_mod
from seamstress import netease


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    monkeypatch.setattr(netease, "tracks_of", lambda kind, id_, force=False, progress=None:
                        [("11", "Song A", ["X"], 200), ("12", "Song B", ["Y"], 180)])
    return library_mod.Library()


def test_presets_visible(lib):
    # 预设歌单和预设单曲都在歌曲库里，场景默认指向它们
    assert any(p["kind"] == "preset" for p in lib.playlists.values())
    sid = netease.PRESETS["baron"][1]
    assert sid in lib.songs
    assert lib.scenes["baron"] == {"type": "song", "ref": sid}
    assert lib.scenes["lobby"] == {"type": "song", "ref": netease.PRESETS["lobby"][1]}     # WS3：Spin The Wheel
    assert lib.scenes["matchmaking"]["type"] == "playlist"


def test_custom_playlist_shared_and_delete(lib):
    lib.add_song("99", "Mine", "Me", 100)
    p = lib.create_playlist("Mix", ["99", netease.PRESETS["baron"][1], "nope"])
    assert p["songs"] == ["99", netease.PRESETS["baron"][1]]
    lib.set_scene("dragon", "playlist", p["id"])
    lib.set_scene("baron", "playlist", p["id"])
    assert set(lib.scene_tracks("dragon")) == {"99", netease.PRESETS["baron"][1]}
    lib.remove_song("99")
    assert lib.scene_tracks("baron") == [netease.PRESETS["baron"][1]]
    lib.delete_playlist(p["id"])
    assert lib.scene_label("dragon") == ("", "")


def test_sync_and_persist(lib, tmp_path):
    p = lib.add_synced("555", "Ranked")
    assert p["songs"] == ["11", "12"] and lib.songs["11"]["artist"] == "X"
    again = library_mod.Library()
    assert again.playlists["synced-555"]["songs"] == ["11", "12"]


def test_reset_presets_keeps_library(lib):
    p = lib.create_playlist("Mix", [])
    lib.set_scene("baron", "playlist", p["id"])
    lib.reset_presets()
    assert lib.scenes["baron"]["type"] == "song"
    assert p["id"] in lib.playlists


def test_refresh_failure_raises(lib, monkeypatch):
    monkeypatch.setattr(netease, "tracks_of", lambda *a, **k: [])
    pid = next(p for p in lib.playlists if p.startswith("preset-"))
    with pytest.raises(RuntimeError):
        lib.refresh(pid)


def test_import_local(lib, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(netease, "songs_info", lambda ids: asked.extend(ids) or {})
    s = lib.import_local(b"RIFFxxxx", "Victory Horn.wav", "sfx", 3.4)
    assert s["id"].startswith("local:") and s["kind"] == "sfx" and s["dur"] == 3 and s["name"] == "Victory Horn"
    assert lib.local_path(s["id"]) and lib.is_sfx(s["id"])
    assert lib.import_local(b"RIFFxxxx", "again.wav", "sfx")["id"] == s["id"]     # 同一个文件只算一首
    lib.set_kind(s["id"], "bgm")
    assert not lib.is_sfx(s["id"])
    for p in lib.playlists.values():
        p["synced_at"] = 9e12
    lib.refresh_stale()
    assert not any(i.startswith("local:") for i in asked)    # 本地文件不去网易云查
    with pytest.raises(ValueError):
        lib.import_local(b"x", "doc.txt")
    path = lib.local_path(s["id"])
    lib.remove_song(s["id"])
    import os
    assert not os.path.exists(path)


# ---------- PR D 复审 1(c)：时长按毫秒记 ----------
def test_netease_secs_keeps_milliseconds():
    assert netease._secs(215893) == 215.893
    assert netease._secs(None) == 0.0 and netease._secs("x") == 0.0 and netease._secs(-5) == 0.0


def test_tracks_of_and_search_keep_ms(monkeypatch):
    class R:
        def __init__(self, d): self.d = d
        def json(self): return self.d
    songs = {"songs": [{"id": 1, "name": "A", "ar": [{"name": "X"}], "dt": 215893}]}
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: R(songs))
    netease._TRACKS.clear()
    assert netease.tracks_of("song", "1")[0][3] == 215.893
    assert netease.songs_info(["1"])["1"][2] == 215.893
    monkeypatch.setattr(requests, "get", lambda *a, **k: R({"result": {"songs": [
        {"id": 1, "name": "A", "ar": [{"name": "X"}], "al": {}, "dt": 215893}]}}))
    assert netease.search("A")[0]["duration"] == 215.893


def test_library_stores_ms_duration_and_keeps_old_ints(lib, monkeypatch):
    monkeypatch.setattr(netease, "tracks_of", lambda kind, id_, force=False, progress=None:
                        [("21", "Song C", ["Z"], 215.893)])
    lib.add_synced("777", "Exact")
    assert lib.songs["21"]["dur"] == 215.893 and lib.dur("21") == 215.893
    s = lib.add_song("22", "Old", "Me", 200)                     # 老数据 / 整秒：照样是 int
    assert s["dur"] == 200 and isinstance(s["dur"], int) and lib.dur("22") == 200
    assert lib.add_song("23", "Ms", "Me", "180.25")["dur"] == 180.25
    assert lib.add_song("24", "Bad", "Me", "x")["dur"] == 0
    assert lib.add_items([{"id": "25", "name": "T", "dur": 99.5}]) == ["25"] and lib.dur("25") == 99.5
    lib2 = library_mod.Library()                                 # 存盘再读回来：还是毫秒
    assert lib2.dur("21") == 215.893


def test_int_second_durations_upgraded_once(lib, monkeypatch):
    """第二轮复审 4：老数据里整数秒的网易云歌（单曲 / 自定义场景，不跟歌单同步）一次性重新查成毫秒；做过了就不再查。
    断网（一首都没查到）下次启动再试，最多 DUR_MS_TRIES 次；只查到一部分也算做过（下架的歌不会每次都查）。"""
    for p in lib.playlists.values():
        p["synced_at"] = 9e12                                   # 不同步歌单，只看补全 / 升级
    lib.add_song("31", "Single", "Me", 200)
    lib.add_song("32", "Custom", "Me", 181.5)                   # 已经是毫秒：不查
    lib.add_song("33", "Gone", "Me", 90)                        # 网易云查不到（下架）
    lib.add_song("local:x", "Local", "", 10)
    lib.dur_ms = 0
    asked = []
    calls = {"n": 0}

    def offline(ids):
        calls["n"] += 1
        asked.append(list(ids))
        return {}
    monkeypatch.setattr(netease, "songs_info", offline)
    lib.refresh_stale()
    assert "31" in asked[-1] and "33" in asked[-1] and "32" not in asked[-1] and "local:x" not in asked[-1]
    assert lib.dur_ms == 1 and lib.dur("31") == 200             # 断网：没改，下次再试
    assert library_mod.Library().dur_ms == 1                    # 存盘了

    def online(ids):
        calls["n"] += 1
        asked.append(list(ids))
        return {"31": ("Single", "Me", 200.457)}
    monkeypatch.setattr(netease, "songs_info", online)
    lib.refresh_stale()
    assert lib.dur("31") == 200.457 and lib.dur_ms == library_mod.DUR_MS_TRIES
    lib.refresh_stale()
    assert "33" not in asked[-1] and "31" not in asked[-1] if asked else True   # 做过了：不再查（「33」查不到也不会每次启动都查）
    assert sum("33" in a for a in asked) == 2
    assert library_mod.Library().dur_ms == library_mod.DUR_MS_TRIES


def test_int_second_upgrade_gives_up_after_tries(lib, monkeypatch):
    for p in lib.playlists.values():
        p["synced_at"] = 9e12
    lib.add_song("41", "Single", "Me", 200)
    lib.dur_ms = 0
    calls = []
    monkeypatch.setattr(netease, "songs_info", lambda ids: calls.append(list(ids)) or {})
    for _ in range(library_mod.DUR_MS_TRIES + 2):
        lib.refresh_stale()
    assert sum("41" in c for c in calls) == library_mod.DUR_MS_TRIES     # 有上限：断网时最多试这么多次
