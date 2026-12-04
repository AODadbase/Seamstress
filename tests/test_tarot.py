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


def _big(lib, n):
    for i in range(30, n):
        lib.add_song(str(100 + i), f"S{i}", "A", 200)
    return lib.create_playlist("Big", [str(100 + i) for i in range(n)])


def test_minor_suits_when_enough_songs(lib):
    p = _big(lib, 22 + 14 * 2 + 5)          # 够两组花色
    lib.tarot_bind(p["id"])
    t = lib.tarot_today()
    assert len(t["draw"]) == 22 + 28 and len({e["song"] for e in t["draw"]}) == 50
    assert lib.tarot_json()["suits"] == [0, 1]
    p2 = _big(lib, 22 + 56 + 3)
    lib.tarot_bind(p2["id"])
    assert len(lib.tarot_today()["draw"]) == 78 and lib.tarot_json()["suits"] == [0, 1, 2, 3]


def test_suit_as_playlist_and_single_minor_card(lib):
    p = _big(lib, 22 + 56)
    lib.tarot_bind(p["id"])
    t = lib.tarot_today()
    cups = [e for e in t["draw"] if 36 <= e["card"] < 50]
    lib.tarot_assign("ingame", 101)                     # 整组圣杯
    assert sorted(lib.scene_tracks("ingame")) == sorted(e["song"] for e in cups)
    assert lib.tarot_song("ingame") is None and lib.scene_fallback("ingame") is None
    lib.tarot_assign("baron", cups[0]["card"])          # 抽出一张圣杯放到别的场景
    assert lib.scene_tracks("baron") == [cups[0]["song"]]
    assert cups[0]["song"] not in lib.scene_tracks("ingame") and len(lib.scene_tracks("ingame")) == 13
    # 整组放出去后，一键分配不会再发这组里的牌
    dealt = lib.tarot_deal([f"s{i}" for i in range(80)])
    given = [lib.tarot["assign"][s] for s in dealt]
    assert not any(36 <= c < 50 for c in given) and 101 not in given
    # 放出来的歌翻开对应的那张牌
    sid = lib.pick("ingame")
    card = next(e["card"] for e in cups if e["song"] == sid)
    assert card in lib.tarot["revealed"]
    with pytest.raises(KeyError):
        lib.tarot_assign("x", 99)


def test_old_draw_gets_minor_cards(lib):
    p = _big(lib, 40)
    lib.tarot_bind(p["id"])
    t = lib.tarot_today()
    majors = [e for e in t["draw"] if e["card"] < 22]
    lib.tarot = {"playlist": p["id"], "day": t["day"], "draw": majors, "assign": {"lobby": majors[0]["card"]}, "revealed": []}
    t2 = lib.tarot_today()
    assert t2["assign"] == {"lobby": majors[0]["card"]} and len(t2["draw"]) == 36
