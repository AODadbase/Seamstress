"""客户端英雄表里的模式变体（如怀旧服 Jade_Alistar = 60012）：不进英雄目录、不生成单独的英雄成就；
对局里出现变体 id 时按正式英雄记；缓存里也带着变体表。"""
import json

import pytest

from seamstress import achgen as A
from seamstress import champs as C

ROWS = [
    {"id": -1, "alias": "None", "name": "None", "roles": []},
    {"id": 1, "alias": "Annie", "name": "Annie", "roles": ["mage"]},
    {"id": 9, "alias": "FiddleSticks", "name": "Fiddlesticks", "roles": ["mage"]},
    {"id": 12, "alias": "Alistar", "name": "Alistar", "roles": ["tank"]},
    {"id": 60001, "alias": "Jade_Annie", "name": "Annie", "roles": ["mage"]},
    {"id": 60009, "alias": "Jade_Fiddlesticks", "name": "Fiddlesticks", "roles": ["mage"]},
    {"id": 60012, "alias": "Jade_Alistar", "name": "Alistar", "roles": ["tank", "support"]},
    {"id": 70777, "alias": "Mystery_Thing", "name": "Mystery", "roles": []},
]


@pytest.fixture(autouse=True)
def _clean_map(monkeypatch):
    monkeypatch.setattr(C, "_VARIANTS", {})


def test_variants_leave_the_catalog_and_map_to_base():
    cat = C.Catalog(ROWS, "lcu")
    assert cat.ids() == [1, 9, 12]
    assert cat.variants == {60001: 1, 60009: 9, 60012: 12}                        # 同名对上；别名大小写不同也行
    assert C.canonical(60012) == 12 and C.canonical(12) == 12 and C.canonical(70777) == 70777 and C.canonical("x") == 0
    a = A.build(cat)
    assert not [e for e in a.entries if e["cid"] >= C.VARIANT_MIN_ID]
    assert sum(1 for e in a.entries if e["cid"] == 12) == C.PER_CHAMP


def test_cache_keeps_variant_map(tmp_path):
    p = str(tmp_path / "champions.json")
    C.save_cache(p, C.Catalog(ROWS, "lcu"))
    d = json.load(open(p, encoding="utf-8"))
    assert [c["id"] for c in d["champs"]] == [1, 9, 12] and d["variants"] == {"60001": 1, "60009": 9, "60012": 12}
    C._VARIANTS.clear()
    cat = C.load_cache(p)
    assert cat.ids() == [1, 9, 12] and C.canonical(60001) == 1


def test_old_cache_with_variant_rows_is_cleaned(tmp_path):
    p = tmp_path / "champions.json"
    p.write_text(json.dumps({"v": 1, "t": 1, "champs": ROWS}), encoding="utf-8")
    cat = C.load_cache(str(p))
    assert cat.ids() == [1, 9, 12] and C.canonical(60009) == 9


def test_game_with_variant_champion_counts_as_base():
    from seamstress import postgame as P
    C.Catalog(ROWS, "lcu")
    eog = {"gameId": 1, "gameMode": "CLASSIC", "gameLength": 1500, "localPlayer": {"puuid": "me"},
           "teams": [{"teamId": 100, "isWinningTeam": True, "players": [
               {"puuid": "me", "championId": 60012, "championName": "Alistar", "riotIdGameName": "x", "stats": {}}]},
                     {"teamId": 200, "isWinningTeam": False, "players": []}]}
    rep = P.parse(eog, champ_names={12: "Alistar"})
    me = [p for p in rep.players if p.me][0]
    assert me.champion_id == 12 and me.champion == "Alistar"
