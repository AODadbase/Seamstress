from seamstress import netease


def test_now_playing_in_by_title(monkeypatch):
    monkeypatch.setattr(netease, "tracks_of", lambda k, i: [("1", "Legends Never Die", ["Against The Current"]),
                                                            ("2", "Warriors", ["Imagine Dragons"])])
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Warriors - Imagine Dragons")
    assert netease.now_playing_in("playlist", "x") == "Warriors"
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Something Else - Nobody")
    assert netease.now_playing_in("playlist", "x") is None


def test_now_playing_in_by_last_song(monkeypatch):
    monkeypatch.setattr(netease, "tracks_of", lambda k, i: [("506196018", "Legends Never Die", ["ATC"])])
    monkeypatch.setattr(netease, "now_playing_title", lambda: None)
    assert netease.now_playing_in("playlist", "x", last_song="506196018") == "Legends Never Die"
    assert netease.now_playing_in("playlist", "x", last_song="1") is None
