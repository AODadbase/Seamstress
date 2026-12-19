"""主线 3 第 ④c-1 期（seamstress/augments.py + seamstress/ach_expand3.py）：海克斯大乱斗的海克斯成就 + 数据层。

- 解析：真实（已匿名）海克斯大乱斗夹具里 10 个人都读得到海克斯（每人 3–4 个），两种键名都行，缺键 / 0 / 坏数据不出错；
  结算里没有时用对局详情补；matchdata 规范化保留 playerAugment 字段；
- 季：默认按大版本号，版本区间表可以覆盖；版本号来源（对局详情 → 客户端版本 → 存档里最近一季）；
- 状态 st["kx"]：纯函数、只记"我"的海克斯大乱斗、重开不记、有上限、坏存档不出错；
- 5 条成就各有正例反例；每个海克斯的图鉴本期没有目录条目、不解锁；
- 调试模式：连上客户端时存候选增强符文表（假 LCU），关掉不存，出错只记日志。
"""
import json
import os
import re

import pytest

from seamstress import ach_expand3 as X3
from seamstress import achgen as A
from seamstress import augments as AUG
from seamstress import broadcast as B
from seamstress import fame_catalog as F
from seamstress import matchdata
from seamstress import postgame as P
from seamstress import titles as T
from seamstress.postgame import GameCtx, HallOfFame, PlayerLine, Report

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "kiwi_game.json")
VER = "16.24.846.9498"


@pytest.fixture(scope="module")
def kiwi():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(autouse=True)
def _no_client_version(monkeypatch):
    monkeypatch.setattr(AUG, "_client_version", "")
    monkeypatch.setattr(AUG, "SEASONS", ())


@pytest.fixture(scope="module")
def cat():
    return A.build(A.synthetic_champs(170))


def pl(key, *, team=100, me=False, win=True, augs=(), **kw):
    return PlayerLine(key=key, name=key, champion="Gwen", champion_id=887, team=team, mine=team == 100, me=me,
                      win=win if team == 100 else not win, puuid=f"pu-{key}", augments=list(augs), **kw)


def game(me=(), allies=(), enemies=(), *, mode="KIWI", win=True, version=VER, surrender=False, gid=1):
    s = {"GAME_ENDED_IN_EARLY_SURRENDER": 1} if surrender else {}
    me_p = pl("me", me=True, win=win, augs=me, s=s)
    al = [pl(f"a{i}", win=win, augs=allies[i] if i < len(allies) else ()) for i in range(4)]
    en = [pl(f"e{i}", team=200, win=win, augs=enemies[i] if i < len(enemies) else ()) for i in range(5)]
    rep = Report(game_id=gid, mode=mode, length=900, win=win, players=[me_p] + al + en, queue_id=2400 if mode == "KIWI" else 450)
    rep.score8 = {"na": [], "unrated": "", "remake": False}
    if version is not None:
        rep.match = {"info": {"gameId": gid, "gameVersion": version, "participants": []}}
    rep.ctx = GameCtx(rep)
    return me_p, rep.ctx, rep


# ---------------------------------------------------------------- 解析
def test_fixture_every_player_has_augments(kiwi):
    rep = P.parse(kiwi["eog"])
    assert rep.mode == "KIWI" and len(rep.players) == 10
    for p in rep.players:
        assert 3 <= len(p.augments) <= 4, (p.name, p.augments)
        assert all(isinstance(a, int) and a > 0 for a in p.augments)
    by = {p.puuid: p.augments for p in rep.players}
    assert by["P00"] == [2083, 1195, 1326, 3118] and by["P10"] == [1013, 1041, 1358]
    assert sum(len(v) for v in by.values()) == 36


def test_from_stats_keys_and_bad_data():
    assert AUG.from_stats({"PLAYER_AUGMENT_1": 5, "PLAYER_AUGMENT_2": 0, "PLAYER_AUGMENT_3": 7}) == [5, 7]
    assert AUG.from_stats({"playerAugment1": 9, "playerAugment4": 9.0, "playerAugment5": 12}) == [9, 12]   # 去重
    assert AUG.from_stats({"PLAYER_AUGMENT_1": 0, "playerAugment1": 4}) == []    # 大写键在：以它为准（0 = 空格）
    assert AUG.from_stats({"playerAugment1": "77", "playerAugment2": "x", "playerAugment3": True,
                           "playerAugment4": -3, "playerAugment5": 1.5, "playerAugment6": None}) == [77]
    assert AUG.from_stats({}) == [] and AUG.from_stats(None) == [] and AUG.from_stats([1, 2]) == []
    rep = P.parse({"teams": [{"teamId": 100, "isPlayerTeam": True, "players": [{"puuid": "x", "stats": {}}]}]})
    assert rep.players[0].augments == []                                         # 别的模式 / 旧客户端：没有键 → 空


def test_fill_from_match_when_eog_has_none(kiwi):
    eog = json.loads(json.dumps(kiwi["eog"]))
    for t in eog["teams"]:
        for p in t["players"]:
            for i in range(1, 7):
                p["stats"].pop(f"PLAYER_AUGMENT_{i}", None)
                p["stats"].pop(f"playerAugment{i}", None)
    rep = P.parse(eog)
    assert all(p.augments == [] for p in rep.players)
    P.attach_match(rep, {"match": kiwi["match"], "timeline": None})
    full = {p.puuid: p.augments for p in P.parse(kiwi["eog"]).players}
    assert {p.puuid: p.augments for p in rep.players} == full


def test_matchdata_keeps_augment_fields(kiwi):
    m = matchdata.normalize_match(kiwi["match"])
    assert m["info"]["gameVersion"] == VER and m["info"]["queueId"] == 2400
    for q in m["info"]["participants"]:
        assert all(f"playerAugment{i}" in q for i in range(1, 7))
        assert 3 <= len(AUG.from_stats(q)) <= 4


# ---------------------------------------------------------------- 季
def test_season_table_current_period_from_first_seen_version():
    """George 2026-12-19：季 = 海克斯大乱斗的一期大更新；当前这一期从第一次见到的 16.24 起（未核实），至今。"""
    import importlib
    real = importlib.reload(AUG).SEASONS
    assert real == (("16.24", None, "k16.24"),)
    assert AUG.season_of(VER, real) == "k16.24" and AUG.season_of("17.3", real) == "k16.24"
    assert AUG.season_of("16.20", real) == "16"                                  # 更早的按大版本兜底


def test_season_default_by_major_version():
    assert AUG.season_of(VER) == "16"
    assert AUG.season_of("17.1.1") == "17" and AUG.season_of("16") == "16"
    assert AUG.season_of("") == "" and AUG.season_of(None) == "" and AUG.season_of("abc") == ""


def test_season_table_override(monkeypatch):
    table = (("16.1", "16.12", "16a"), ("16.13", "16.24", "16b"), ("bad",), ("x", "y", "z"))
    assert AUG.season_of("16.5.1", table) == "16a" and AUG.season_of(VER, table) == "16b"
    assert AUG.season_of("17.1", table) == "17"                                  # 表里没覆盖 → 大版本号
    monkeypatch.setattr(AUG, "SEASONS", (("15.20", "16.3", "2026-winter"),))
    assert AUG.season_of("16.2.7") == "2026-winter" and AUG.season_of("15.24") == "2026-winter"
    p, g, _ = game(me=[1, 2, 3], version="16.2.1")
    st = {"kx": X3.advance({}, p, g)}
    assert st["kx"]["cur"] == "16.2" and X3.current_season(st) == "2026-winter"     # 存补丁，季现算


def test_game_version_sources(monkeypatch):
    p, g, _ = game(me=[1, 2, 3])
    assert X3.game_version(g) == VER
    p, g, _ = game(me=[1, 2, 3], version=None)
    assert X3.game_version(g) == "" and X3.season_of_game(g, {}) == ""
    assert X3.advance({}, p, g) == {"cur": "", "v": {}}                          # 版本认不出、存档里也没有 → 不记
    assert X3.season_of_game(g, {"kx": {"cur": "16.3", "v": {"16.3": {"1": {"n": 1}}}}}) == "16"  # 存档里最近一局的补丁
    AUG.set_client_version("17.2.600.1")
    assert X3.game_version(g) == "17.2.600.1" and X3.season_of_game(g, {}) == "17"

    class Lcu:
        def get(self, path):
            assert path == AUG.GAME_VERSION_PATH
            return "16.3.1.2"
    assert AUG.read_client_version(Lcu()) == "16.3.1.2"
    AUG.set_client_version("garbage")
    assert AUG.client_version() == ""


# ---------------------------------------------------------------- 状态
def test_advance_counts_picks_and_wins_and_is_pure():
    st = {}
    p, g, _ = game(me=[10, 20, 30])
    st["kx"] = X3.advance(st, p, g)
    p, g, _ = game(me=[10, 40, 50, 60], win=False)
    nxt = X3.advance(st, p, g)
    assert st["kx"] == {"cur": "16.24", "v": {"16.24": {"10": {"n": 1, "w": 1}, "20": {"n": 1, "w": 1}, "30": {"n": 1, "w": 1}}}}
    assert nxt["v"]["16.24"]["10"] == {"n": 2, "w": 1} and len(nxt["v"]["16.24"]) == 6
    json.dumps(nxt)                                                              # 能存盘


def test_advance_ignores_other_modes_remakes_and_empty():
    st = {"kx": {"cur": "16.24", "v": {"16.24": {"10": {"n": 1, "w": 1}}}}}
    for kw in ({"mode": "ARAM"}, {"mode": "CLASSIC"}, {"surrender": True}, {}):
        p, g, _ = game(me=[] if not kw else [10, 11, 12], **kw)
        assert X3.advance(st, p, g) == st["kx"], kw


def test_advance_bounds(monkeypatch):
    monkeypatch.setattr(X3, "PATCHES_KEEP", 3)
    st = {}
    for i, ver in enumerate(("13.1", "14.1", "15.1", "16.1", "14.1")):
        p, g, _ = game(me=[100 + i, 200, 300], version=ver)
        st["kx"] = X3.advance(st, p, g)
    assert list(st["kx"]["v"]) == ["15.1", "16.1", "14.1"] and st["kx"]["cur"] == "14.1"   # 最多 N 个补丁，最早用过的先丢
    monkeypatch.setattr(X3, "IDS_PER_PATCH", 5)
    p, g, _ = game(me=[1, 2, 3, 4])
    a = X3.advance({}, p, g)
    p, g, _ = game(me=[1, 5, 6, 7])
    a = X3.advance({"kx": a}, p, g)
    assert set(a["v"]["16.24"]) == {"1", "2", "3", "4", "5"} and a["v"]["16.24"]["1"]["n"] == 2   # 满了：新的不记，老的照加
    big = {"kx": {"cur": "16.24", "v": {"16.24": {str(i): {"n": i, "w": 0} for i in range(1, 20)}}}}
    assert set(X3._kx(big)["v"]["16.24"]) == {"15", "16", "17", "18", "19"}     # 坏存档超上限：留选得最多的
    assert X3._kx({"kx": {"v": {"16.24": {"9": {"n": 10 ** 12, "w": 10 ** 12}}}}})["v"]["16.24"]["9"] == {"n": X3.CAP, "w": X3.CAP}


def test_corrupt_saves():
    for bad in (None, [], "x", {"v": [1]}, {"v": {"16.24": [1]}}, {"v": {"": {}, "x" * 40: {}, "16.024": {}, "16": {}}},
                {"cur": 5, "v": None}, {"s": [1]}, {"s": {"": {}, "x" * 40: {}, "abc": {"1": {"n": 1}}}}):
        assert X3._kx({"kx": bad}) == {"cur": "", "v": {}}, bad
    a = X3._kx({"kx": {"cur": "nope", "v": {"16.24": {"12": {"n": "3", "w": 9}, "-4": {"n": 1}, "abc": {"n": 1}, "0": {"n": 1},
                                                       "13": {"n": 0, "w": 0}, "14": "x", "15": {"n": float("inf")}}}}})
    assert a == {"cur": "16.24", "v": {"16.24": {"12": {"n": 3, "w": 3}}}}       # w ≤ n；cur 不在存档里 → 最近的补丁
    p, g, _ = game(me=[12])
    assert X3.advance({"kx": "garbage"}, p, g)["v"]["16.24"] == {"12": {"n": 1, "w": 1}}


def test_legacy_season_format_migrates(monkeypatch):
    """2.3.0 / 2.3.1 存的是 {"s": {季 key: {...}}}：季表里的 key → 那一行的起始补丁，纯大版本号 → "N.0"；和新格式的同一补丁合并。"""
    monkeypatch.setattr(AUG, "SEASONS", (("16.24", None, "k16.24"),))
    old = {"cur": "k16.24", "s": {"16": {"5": {"n": 2, "w": 1}}, "k16.24": {"7": {"n": 3, "w": 2}, "8": {"n": 1, "w": 0}}},
           "v": {"16.24": {"7": {"n": 1, "w": 1}}}}
    a = X3._kx({"kx": old})
    assert a["cur"] == "16.24"
    assert a["v"]["16.24"] == {"7": {"n": 4, "w": 3}, "8": {"n": 1, "w": 0}} and a["v"]["16.0"] == {"5": {"n": 2, "w": 1}}
    st = {"kx": old}
    assert X3.season_counts(st)["7"] == {"n": 4, "w": 3} and X3.current_season(st) == "k16.24"
    p, g, _ = game(me=[7])
    nxt = X3.advance(st, p, g)
    assert "s" not in nxt and nxt["v"]["16.24"]["7"] == {"n": 5, "w": 4}            # 写回就是新格式


def test_season_table_change_regroups_recorded_games(monkeypatch):
    """季按补丁现算：季表补一行，已经记下的局自动归到新的季。"""
    monkeypatch.setattr(AUG, "SEASONS", ())
    st = {}
    for ver, ids in (("16.10.1", [1, 2]), ("16.12.1", [1, 3]), ("16.24.1", [4])):
        p, g, _ = game(me=ids, version=ver)
        st["kx"] = X3.advance(st, p, g)
    assert list(X3.seasons(st)) == ["16"] and X3.season_counts(st, "16")["1"]["n"] == 2
    monkeypatch.setattr(AUG, "SEASONS", (("16.10", "16.23", "k16.10"), ("16.24", None, "k16.24")))
    assert list(X3.seasons(st)) == ["k16.10", "k16.24"]
    assert X3.season_counts(st, "k16.10") == {"1": {"n": 2, "w": 2}, "2": {"n": 1, "w": 1}, "3": {"n": 1, "w": 1}}
    assert X3.current_season(st) == "k16.24" and meta("kiwi_aug_collect", st) == 1


# ---------------------------------------------------------------- 5 条成就
def meta(aid_counter, st):
    return X3.META[aid_counter](st, None)


def test_collect_counts_distinct_in_current_season():
    st = {}
    for k in range(3):
        p, g, _ = game(me=[k * 4 + i for i in range(1, 5)], win=k == 0)
        st["kx"] = X3.advance(st, p, g)
    assert meta("kiwi_aug_collect", st) == 12
    p, g, _ = game(me=[1, 2, 3], version="17.1")                                  # 新的一季从 0 数
    st["kx"] = X3.advance(st, p, g)
    assert meta("kiwi_aug_collect", st) == 3 and len(X3.season_counts(st, "16")) == 12 and X3.current_season(st) == "17"
    assert meta("kiwi_aug_collect", {}) == 0


def test_loyal_wins_with_same_augment_same_season():
    st = {}
    for i in range(10):
        p, g, _ = game(me=[7, 100 + i, 200 + i], win=True)
        st["kx"] = X3.advance(st, p, g)
    assert meta("kiwi_aug_loyal", st) == 10
    st2 = {}
    for i in range(10):                                                          # 输的局不算胜场
        p, g, _ = game(me=[7, 8, 9], win=i != 0)
        st2["kx"] = X3.advance(st2, p, g)
    assert meta("kiwi_aug_loyal", st2) == 9 and X3.season_counts(st2)["7"] == {"n": 10, "w": 9}
    st3 = {}
    for i, ver in enumerate(["16.1"] * 5 + ["17.1"] * 5):                         # 跨季不累计
        p, g, _ = game(me=[7, 8, 9], version=ver)
        st3["kx"] = X3.advance(st3, p, g)
    assert meta("kiwi_aug_loyal", st3) == 5


def test_same_with_teammate():
    c = X3.COUNTERS["kiwi_aug_same"]
    p, g, _ = game(me=[1, 2, 3], allies=[[9, 3]])
    assert c(p, g) == 1
    p, g, _ = game(me=[1, 2, 3], allies=[[9, 3], [1]])
    assert c(p, g) == 1                                                          # 一局最多 +1
    p, g, _ = game(me=[1, 2, 3], allies=[[9, 3]], win=False)
    assert c(p, g) == 0                                                          # 输了不算
    p, g, _ = game(me=[1, 2, 3], enemies=[[1, 2]])
    assert c(p, g) == 0                                                          # 和对面撞不算
    p, g, _ = game(me=[1, 2, 3], allies=[[3]], mode="ARAM")
    assert c(p, g) == 0
    p, g, _ = game(me=[1, 2, 3], allies=[[3]], surrender=True)
    assert c(p, g) == 0
    p, g, _ = game(me=[], allies=[[3], [3]])
    assert c(p, g) == 0


def test_four_same_whole_game():
    s = X3.SPECIAL["hx_kiwi_four_same"]
    p, g, _ = game(me=[1, 2, 3], allies=[[5], [5]], enemies=[[5], [5, 6]])       # 我不在里面也算（全场）
    assert s(p, g, {})
    p, g, _ = game(me=[1, 2, 3], allies=[[1], [1]], enemies=[[1]], win=False)
    assert s(p, g, {})                                                           # 输了也算
    p, g, _ = game(me=[1, 2, 3], allies=[[1]], enemies=[[1], [3, 4]])            # 3 人不够
    assert not s(p, g, {})
    p, g, _ = game(me=[1], allies=[[1], [1]], enemies=[[1]], mode="ARAM")
    assert not s(p, g, {})
    p, g, _ = game(me=[1], allies=[[1], [1]], enemies=[[1]], surrender=True)
    assert not s(p, g, {})


def test_four_same_on_fixture(kiwi):
    rep = P.parse(kiwi["eog"])
    rep.ctx = GameCtx(rep)
    p = rep.players[0]
    assert not X3.SPECIAL["hx_kiwi_four_same"](p, rep.ctx, {})                 # 这局最多两人撞款（6 对）
    from collections import Counter
    c = Counter(a for q in rep.players for a in q.augments)
    assert sorted(v for v in c.values() if v > 1) == [2] * 6
    # 同队撞款：只有输的一队（200）有两对 → 那一队的人输了，不算
    assert sum(X3.COUNTERS["kiwi_aug_same"](q, rep.ctx) for q in rep.players) == 0
    for q in rep.players:
        q.win = not q.win
    assert {q.puuid for q in rep.players if X3.COUNTERS["kiwi_aug_same"](q, rep.ctx)} == {"P00", "P03", "P01", "P04"}


def test_three_augments_and_win():
    s = X3.SPECIAL["kiwi_three_win"]
    assert s(*game(me=[1, 2, 3])[:2], {})
    assert not s(*game(me=[1, 2, 3], win=False)[:2], {})
    assert not s(*game(me=[1, 2, 3, 4])[:2], {})
    assert not s(*game(me=[1, 2])[:2], {})
    assert not s(*game(me=[1, 2, 3], mode="ARAM")[:2], {})
    assert not s(*game(me=[1, 2, 3], surrender=True)[:2], {})


def test_broken_data_only_skips_itself():
    p, g, _ = game(me=[1, 2, 3])
    p.augments = "oops"
    assert X3.COUNTERS["kiwi_aug_same"](p, g) == 0 and not X3.SPECIAL["kiwi_three_win"](p, g, {})
    g.all = None
    assert X3.SPECIAL["hx_kiwi_four_same"](p, g, {}) is False


# ---------------------------------------------------------------- 目录
WANT = {   # id → (档位, 隐藏, 门槛, 计数项)
    "kiwi_aug_collect_10": ("silver", False, 10, "kiwi_aug_collect"),
    "kiwi_aug_collect_100": ("gold", False, 100, "kiwi_aug_collect"),
    "kiwi_aug_same": ("gold", False, 10, "kiwi_aug_same"),
    "kiwi_aug_loyal": ("gold", False, 10, "kiwi_aug_loyal"),
    "hx_kiwi_four_same": ("gold", True, 1, "hx_kiwi_four_same"),
    "kiwi_three_win": ("silver", False, 1, "kiwi_three_win"),
}


SEASON_WANT = {   # ④c-2：季表 1 行（k16.24）→ 11 条
    **{f"kiwi_tier_k16_24_{r}_{i + 1}": (r, False, n, f"kiwi_tier_k16_24_{r}")
       for r in ("silver", "gold", "prism") for i, n in enumerate((5, 25, 100))},
    "kiwi_codex_k16_24_10": ("gold", False, 10, "kiwi_codex_k16_24"),
    "kiwi_codex_k16_24_30": ("prism", False, 30, "kiwi_codex_k16_24"),
}


def test_catalog_rows(cat):
    assert set(X3.IDS) == set(WANT) | set(SEASON_WANT) and len(SEASON_WANT) == 11
    assert {e["id"] for e in cat.entries if e["src"] == "S.6"} == set(WANT) | set(SEASON_WANT)
    for aid, (rar, hid, need, counter) in {**WANT, **SEASON_WANT}.items():
        e = cat.get(aid)
        assert (e["rarity"], e["rarity0"], e["hidden"], e["need"], e["counter"]) == (rar, rar, hid, need, counter), aid
        assert (e["mode"], e["sub"], e["stateless"], e["beyond"], e["roast"], e["kind"]) == \
            ("aram", "mayhem", False, False, False, "personal"), aid
        assert e["zh"] and e["en"] and e["dzh"] and e["den"], aid
        assert "海克斯大乱斗" in e["dzh"] and "ARAM: Mayhem" in e["den"], aid
    assert A.HIDDEN_LIST >= {"hx_kiwi_four_same"} and "kiwi_three_win" not in A.HIDDEN_LIST
    src = A.counter_sources()
    assert all(cat.get(a)["counter"] in src for a in {**WANT, **SEASON_WANT})
    own = set(X3.COUNTERS) | set(X3.SPECIAL) | set(X3.META)
    from seamstress import ach_expand as X, ach_expand2 as X2
    old = set(T.COUNTERS) | set(T.COUNTERS_V2) | set(T.SPECIAL) | set(T.META) | set(A.H.SPECIAL) | set(A.H.META) \
        | set(X.COUNTERS) | set(X.SPECIAL) | set(X.META) | set(X2.COUNTERS) | set(X2.SPECIAL) | set(X2.META) \
        | set(A.SPECIAL) | set(A.META)
    assert not own & old
    fam = [e["id"] for e in sorted((e for e in cat.entries if e["family"] == "kiwi_aug_collect"), key=lambda e: e["tier"])]
    assert fam == ["kiwi_aug_collect_10", "kiwi_aug_collect_100"]
    fam = [(e["id"], e["tier"], e["tiers"]) for e in cat.entries if e["family"] == "kiwi_tier_prism@k16_24"]
    assert sorted(fam) == [(f"kiwi_tier_k16_24_prism_{i}", i, 3) for i in (1, 2, 3)]                # 一季一族，三级
    for r in ("silver", "gold", "prism"):                                       # 同一族三级都在同一档（PM：族不跨档）
        assert {e["rarity"] for e in cat.entries if e["family"] == f"kiwi_tier_{r}@k16_24"} == {r}
    e = cat.get("kiwi_tier_k16_24_gold_2")
    assert (e["zh"], e["en"]) == ("金光常客 II · 16.24", "Gold Regular II · 16.24")
    assert e["dzh"] == "海克斯大乱斗 16.24 期累计选 25 次黄金海克斯"


def test_season_rows_follow_season_table():
    rows = X3.season_rows((("16.24", "17.4", "k16.24"), ("17.5", None, "k17.5"), ("bad",), ("x", None, "z"), ("17.9", None, "")))
    assert len(rows) == 22 and {r[0] for r in rows} >= {"kiwi_tier_k17_5_silver_1", "kiwi_codex_k17_5_30"}
    assert all(r[0].startswith(("kiwi_tier_", "kiwi_codex_")) for r in rows)

def test_no_per_augment_catalog_entries(cat):
    """海克斯图鉴本期只记数：目录里没有任何「某个海克斯」的条目（kiwi_aug_{季}_{id}_{级} 之类），一控一杀也没有。"""
    per = re.compile(r"kiwi_aug_\d")
    assert not [e["id"] for e in cat.entries if per.match(e["id"]) or "aug_" in e["id"] and e["id"] not in WANT]
    assert not [e["id"] for e in cat.entries if e["id"].startswith("kiwi_") and e["id"] not in WANT and e["id"] not in SEASON_WANT
                and e["src"] == "S.6"]
    assert not [e for e in cat.entries if "immobilize" in e["id"] or e["id"] in ("sp_cc_kill", "rs_cc_kill")]


def _all_names(cat):
    rows = [(("fame", t[0]), t[1], t[2]) for t in F.TITLES]
    rows += [(("broadcast", t.id), t.zh, t.en) for t in B.TITLES]
    rows += [(("title", t[0]), t[2], t[3]) for t in T.TITLES + T.HIDDEN + T.PARTY]
    rows += [(("ach", e["family"]), e["zh"], e["en"]) for e in cat.entries if e["src"] != "S.6"]
    with open(os.path.join(os.path.dirname(P.__file__), "roast_titles.json"), encoding="utf-8") as f:
        rows += [(("roast", x["id"]), x["zh"], x["en"]) for x in json.load(f)]
    return rows


def test_new_names_do_not_collide(cat):
    tiers = {"白银", "黄金", "棱彩", "黑铁", "铂金", "钻石", "宗师", "百相", "silver", "gold", "prism", "prismatic", "iron",
             "platinum", "diamond", "grandmaster"}
    taken = {}
    for owner, zh, en in _all_names(cat):
        for n in (zh, en):
            taken.setdefault(n.strip().lower(), set()).add(owner)
    for e in (x for x in cat.entries if x["src"] == "S.6"):
        for n in (e["zh"], e["en"]):
            k = n.strip().lower()
            assert not taken.get(k), (e["id"], n, taken.get(k))
            assert k not in tiers


# ---------------------------------------------------------------- 接线：HallOfFame
def test_hall_of_fame_records_kx_and_unlocks(tmp_path):
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    for gid in range(1, 4):
        p, g, rep = game(me=[gid * 10 + i for i in range(4)], allies=[[gid * 10]], gid=gid)
        for q in rep.players:
            q.key = q.puuid
        hof.record(rep)
    st = hof._me()
    assert len(st["kx"]["v"]["16.24"]) == 12 and st["kx"]["cur"] == "16.24"
    assert "kiwi_aug_collect_10" in st["ach"] and "kiwi_aug_collect_100" not in st["ach"]
    assert st["counters"]["kiwi_aug_same"] == 3 and st["counters"]["kiwi_aug_collect"] == 12
    assert not [a for a in st["ach"] if re.match(r"kiwi_aug_\d", a)]
    mates = [s for s in hof.data["players"].values() if isinstance(s, dict) and not s.get("me")]
    assert all("kx" not in s for s in mates)                                     # 只记"我"
    again = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    assert again._me()["kx"] == st["kx"]


# ---------------------------------------------------------------- 调试模式：存候选增强符文表
class HttpErr(Exception):
    def __init__(self, code):
        super().__init__(f"{code} Client Error")
        self.response = type("R", (), {"status_code": code})()


class FakeLcu:
    def __init__(self, ok=None, fail_all=False):
        self.ok = ok if ok is not None else {"/lol-game-data/assets/v1/cherry-augments.json": [{"id": 1, "nameTRA": "x"}],
                                             AUG.GAME_VERSION_PATH: VER}
        self.fail_all = fail_all
        self.calls = []

    def get(self, path):
        self.calls.append(path)
        if self.fail_all:
            raise ConnectionError("LCU 未连接")
        if path in self.ok:
            return self.ok[path]
        raise HttpErr(404)


def test_dump_tables_writes_status_and_body(tmp_path):
    path = tmp_path / "debug" / AUG.DUMP_NAME
    lcu = FakeLcu()
    assert AUG.dump_tables(lcu, str(path))
    d = json.load(open(path, encoding="utf-8"))
    r = d["results"]
    assert set(r) == set(AUG.CANDIDATE_PATHS) and lcu.calls == list(AUG.CANDIDATE_PATHS)
    assert r["/lol-game-data/assets/v1/cherry-augments.json"] == {"status": 200, "body": [{"id": 1, "nameTRA": "x"}]}
    assert r["/lol-game-data/assets/v1/kiwi-augments.json"]["status"] == 404
    assert "never uploaded" in d["note"]
    assert AUG.dump_tables(FakeLcu(fail_all=True), str(path))                  # 全失败：照样写下每条的错误
    r = json.load(open(path, encoding="utf-8"))["results"]
    assert all(v["status"] is None and "ConnectionError" in v["error"] for v in r.values())
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert AUG.dump_tables(FakeLcu(), str(blocker / "debug" / AUG.DUMP_NAME)) is False   # 写不了：只记日志


def _pg(tmp_path):
    return P.PostGame(type("Cfg", (), {"general": {"language": "zh"}})(), str(tmp_path / "hall_of_fame.json"))


def _join_augments():
    import threading
    for t in threading.enumerate():
        if t.name == "augments":
            t.join(5)


@pytest.mark.parametrize("debug", [True, False])
def test_wire_catalog_dumps_only_in_debug_mode(tmp_path, debug):
    from seamstress import ach_hidden as H
    from seamstress import app
    saved = dict(H._CFG)
    try:
        lcu = FakeLcu()
        app.wire_catalog(_pg(tmp_path), lcu, str(tmp_path), debug=debug)
        _join_augments()                                                       # 存表在英雄目录之后的单独线程里
        out = tmp_path / "debug" / AUG.DUMP_NAME
        assert out.exists() is debug
        assert AUG.client_version() == VER                                     # 客户端版本两种情况都读
        if not debug:                                                          # ④c-2：不开调试也读海克斯表，但不读别的候选
            assert [c for c in lcu.calls if "augments" in c] == [AUG.TABLE_PATH]
        app.wire_catalog(_pg(tmp_path), FakeLcu(fail_all=True), str(tmp_path / "x"), debug=debug)   # LCU 全挂：不抛
        _join_augments()
        app.wire_catalog(_pg(tmp_path), None, str(tmp_path / "y"), debug=debug)                     # 启动时只读缓存：不碰 LCU
        assert not (tmp_path / "y" / "debug").exists()
    finally:
        H._CFG.clear()
        H._CFG.update(saved)


def test_no_rarity_guess_from_id_digits():
    """千位数推测稀有度不进任何判定：源码里没有对海克斯 id 做 // 1000 或取首位数字。"""
    for mod in (AUG, X3):
        src = open(mod.__file__, encoding="utf-8").read()
        body = src.split('"""', 2)[2]
        assert "// 1000" not in body and "% 1000" not in body and "[0] in" not in body, mod.__name__
