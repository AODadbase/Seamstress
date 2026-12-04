from datetime import datetime

import pytest

from seamstress import config as config_mod
from seamstress import library as library_mod
from seamstress import netease


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    monkeypatch.setattr(netease, "tracks_of", lambda *a, **k: [])
    lib = library_mod.Library()
    for i in range(30):
        lib.add_song(str(100 + i), f"S{i}", "A", 200)
    return lib


def test_day_starts_at_7am():
    D = library_mod.Library.tarot_day
    assert D(datetime(2026, 12, 4, 6, 59)) == "2026-12-03"
    assert D(datetime(2026, 12, 4, 7, 0)) == "2026-12-04"


def test_draw_is_daily_and_hidden(lib, tmp_path):
    p = lib.create_playlist("Mine", [str(100 + i) for i in range(30)])
    lib.tarot_bind(p["id"])
    t1 = lib.tarot_today("2026-12-04")
    assert len(t1["draw"]) == 22
    assert len({e["card"] for e in t1["draw"]}) == 22
    assert len({e["song"] for e in t1["draw"]}) == 22
    # 同一天不变，第二天重抽且清空分配
    again = library_mod.Library().tarot_today("2026-12-04")
    assert [e["song"] for e in again["draw"]] == [e["song"] for e in t1["draw"]]
    nxt = lib.tarot_today("2026-12-05")
    assert nxt["assign"] == {} and [e["song"] for e in nxt["draw"]] != [e["song"] for e in t1["draw"]]
    # 界面拿不到没翻开的歌
    assert all("song" not in c for c in lib.tarot_json()["cards"])


def test_small_playlist_fewer_cards(lib):
    p = lib.create_playlist("Few", ["100", "101", "102"])
    lib.tarot_bind(p["id"])
    j = lib.tarot_json()
    assert len(j["cards"]) == 3 and j["playlist_name"] == "Few"


def test_assign_overrides_scene_and_reveals(lib):
    p = lib.create_playlist("Mine", [str(100 + i) for i in range(10)])
    lib.set_scene("lobby", "song", "129")
    lib.tarot_bind(p["id"])
    t = lib.tarot_today()
    c0, c1 = t["draw"][0]["card"], t["draw"][1]["card"]
    lib.tarot_assign("lobby", c0)
    assert lib.scene_tracks("lobby") == [t["draw"][0]["song"]]
    assert lib.tarot_card("lobby") == c0
    # 同一张牌换到别的场景：原场景恢复
    lib.tarot_assign("victory", c0)
    assert lib.tarot_card("lobby") is None and lib.scene_tracks("lobby") == ["129"]
    lib.tarot_assign("lobby", c1)
    assert lib.pick("lobby") == t["draw"][1]["song"]
    cards = {c["card"]: c for c in lib.tarot_json()["cards"]}
    assert cards[c1]["song"]["name"].startswith("S") and "song" not in cards[c0]
    lib.tarot_assign("lobby", None)
    assert lib.scene_tracks("lobby") == ["129"]


def test_unbind_and_delete(lib):
    p = lib.create_playlist("Mine", ["100", "101"])
    lib.tarot_bind(p["id"])
    lib.tarot_assign("lobby", lib.tarot_today()["draw"][0]["card"])
    lib.delete_playlist(p["id"])
    assert lib.tarot_card("lobby") is None and lib.tarot_json()["cards"] == []
    with pytest.raises(KeyError):
        lib.tarot_bind("nope")


def test_empty_playlist_draws_later(lib):
    p = lib.create_playlist("Later", [])
    lib.tarot_bind(p["id"])
    assert lib.tarot_json()["cards"] == []
    with pytest.raises(ValueError):
        lib.tarot_assign("lobby", 0)
    lib.update_playlist(p["id"], song_ids=["100", "101"])
    assert len(lib.tarot_json()["cards"]) == 2


def test_tarot_scene_never_falls_back_to_playlist(lib):
    orig = lib.create_playlist("Orig", ["120", "121"])
    lib.playlists[orig["id"]]["netease_id"] = "999"
    lib.set_scene("ingame", "playlist", orig["id"])
    assert lib.scene_fallback("ingame") is not None
    p = lib.create_playlist("Mine", [str(100 + i) for i in range(10)])
    lib.tarot_bind(p["id"])
    lib.tarot_assign("ingame", lib.tarot_today()["draw"][0]["card"])
    # 放了塔罗：只放牌背后那首，不再整张歌单交给网易云（否则一首放完就跳回原歌单）
    assert lib.scene_fallback("ingame") is None
    lib.tarot_assign("ingame", None)
    assert lib.scene_fallback("ingame") is not None


def test_deal_and_clear(lib):
    p = lib.create_playlist("Few", ["100", "101", "102"])
    lib.tarot_bind(p["id"])
    c0 = lib.tarot_today()["draw"][0]["card"]
    lib.tarot_assign("lobby", c0)
    dealt = lib.tarot_deal(["lobby", "a", "b", "c", "d"])
    assert len(dealt) == 2 and "lobby" not in dealt          # 只剩 2 张牌，已有牌的场景不动
    a = lib.tarot["assign"]
    assert a["lobby"] == c0 and len(set(a.values())) == 3
    keys = sorted(a)
    assert sorted(lib.tarot_clear()) == keys
    assert lib.tarot["assign"] == {} and lib.tarot_card("lobby") is None
