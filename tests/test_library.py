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
