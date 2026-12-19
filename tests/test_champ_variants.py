"""客户端英雄表里的模式变体（如怀旧服 Jade_Alistar = 60012）：不进英雄目录、不生成单独的英雄成就；
用变体打的局不算到正式英雄上（George 2026-12-19）。"""
import json

from seamstress import achgen as A
from seamstress import champs as C

ROWS = [
    {"id": -1, "alias": "None", "name": "None", "roles": []},
    {"id": 1, "alias": "Annie", "name": "Annie", "roles": ["mage"]},
    {"id": 12, "alias": "Alistar", "name": "Alistar", "roles": ["tank"]},
    {"id": 60001, "alias": "Jade_Annie", "name": "Annie", "roles": ["mage"]},
    {"id": 60012, "alias": "Jade_Alistar", "name": "Alistar", "roles": ["tank", "support"]},
]


def test_variants_leave_the_catalog():
    cat = C.Catalog(ROWS, "lcu")
    assert cat.ids() == [1, 12] and cat.cid_of("Alistar") == 12
    a = A.build(cat)
    assert not [e for e in a.entries if e["cid"] >= C.VARIANT_MIN_ID]
    assert sum(1 for e in a.entries if e["cid"] == 12) == C.PER_CHAMP


def test_old_cache_with_variant_rows_is_cleaned(tmp_path):
    p = tmp_path / "champions.json"
    p.write_text(json.dumps({"v": 1, "t": 1, "champs": ROWS}), encoding="utf-8")
    assert C.load_cache(str(p)).ids() == [1, 12]


def test_variant_game_not_credited_to_base_champion():
    from seamstress import postgame as P
    eog = {"gameId": 1, "gameMode": "CLASSIC", "gameLength": 1500, "localPlayer": {"puuid": "me"},
           "teams": [{"teamId": 100, "isWinningTeam": True, "players": [
               {"puuid": "me", "championId": 60012, "championName": "Alistar", "riotIdGameName": "x", "stats": {}}]},
                     {"teamId": 200, "isWinningTeam": False, "players": []}]}
    rep = P.parse(eog, champ_names={12: "Alistar"})
    me = [p for p in rep.players if p.me][0]
    assert me.champion_id == 60012                                               # 不换成 12：正式英雄的计数不涨
    assert not [e for e in A.build(C.Catalog(ROWS, "lcu")).entries if e["cid"] == me.champion_id]
