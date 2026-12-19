"""主线 3 第 ④c-2 期（seamstress/augments.py 海克斯表 + seamstress/ach_expand3.py 每季 11 条 + 图鉴）。

- 海克斯表：解析客户端 cherry-augments.json（坏条目、kEventChoice 丢掉），读到就写缓存，读不到用缓存；
- 每季 11 条的 META：按稀有度累计选取、图鉴 I 级个数；表里查不到的海克斯照常计数但不算，读到表后自动补；
- 补发：读到表 / 季表补一行之后跑 META，成就补上，币只发一次；
- 图鉴接口：只算收藏（不进成就目录），按级别排序、按档筛选、分页，不报表里的总数。
"""
import json
import os

import pytest

from seamstress import ach_expand3 as X3
from seamstress import achgen as A
from seamstress import augments as AUG
from seamstress import coins
from seamstress.app import CoinHub
from seamstress.postgame import GameCtx, HallOfFame, PlayerLine, Report

VER = "16.24.846.9498"
# 合成的海克斯表（客户端 cherry-augments.json 的形状；名字是假的）
RAW = [
    {"id": 1, "nameTRA": "Alpha", "rarity": "kSilver", "augmentLargeIconPath": "/lol-game-data/assets/ASSETS/UX/Cherry/Augments/Icons/A_large.png"},
    {"id": 2, "nameTRA": "Bravo", "rarity": "kSilver", "augmentSmallIconPath": "/lol-game-data/assets/ASSETS/UX/Cherry/Augments/Icons/B_small.png"},
    {"id": 11, "nameTRA": "Golf", "rarity": "kGold", "augmentLargeIconPath": "/lol-game-data/assets/x/../../etc/passwd.png"},
    {"id": 12, "nameTRA": "Hotel", "rarity": "kGold"},
    {"id": 13, "nameTRA": "India", "rarity": "kGold"},
    {"id": 21, "nameTRA": "Papa", "rarity": "kPrismatic"},
    {"id": 341, "nameTRA": "Gain an Augment slot", "rarity": "kEventChoice"},
    {"id": 0, "nameTRA": "zero", "rarity": "kGold"},
    {"id": 30, "nameTRA": "   ", "rarity": "kGold"},
    {"id": 31, "nameTRA": "Bad rarity", "rarity": "kPlatinum"},
    "junk", None,
]


@pytest.fixture(autouse=True)
def _state(monkeypatch):
    monkeypatch.setattr(AUG, "_client_version", "")
    monkeypatch.setattr(AUG, "SEASONS", (("16.24", None, "k16.24"),))
    monkeypatch.setattr(AUG, "_table", {})
    yield


def table():
    AUG.set_table(AUG.parse_table(RAW))


def pl(key, *, team=100, me=False, win=True, augs=()):
    return PlayerLine(key=key, name=key, champion="Gwen", champion_id=887, team=team, mine=team == 100, me=me,
                      win=win if team == 100 else not win, puuid=f"pu-{key}", augments=list(augs))


def game(me=(), *, win=True, version=VER, gid=1):
    me_p = pl("me", me=True, win=win, augs=me)
    rest = [pl(f"a{i}", win=win) for i in range(4)] + [pl(f"e{i}", team=200, win=win) for i in range(5)]
    rep = Report(game_id=gid, mode="KIWI", length=900, win=win, players=[me_p] + rest, queue_id=2400)
    rep.score8 = {"na": [], "unrated": "", "remake": False}
    rep.match = {"info": {"gameId": gid, "gameVersion": version, "participants": []}}
    rep.ctx = GameCtx(rep)
    return me_p, rep.ctx, rep


def play(st, picks, version=VER):
    for i, ids in enumerate(picks):
        p, g, _ = game(me=ids, version=version, gid=i + 1)
        st["kx"] = X3.advance(st, p, g)
    return st


# ---------------------------------------------------------------- 海克斯表
def test_parse_table_keeps_only_real_augments():
    t = AUG.parse_table(RAW)
    assert set(t) == {1, 2, 11, 12, 13, 21}                                     # kEventChoice / 0 / 空名 / 坏档 / 非 dict 丢掉
    assert t[1] == {"name": "Alpha", "rarity": "silver", "icon": RAW[0]["augmentLargeIconPath"]}
    assert t[2]["icon"].endswith("B_small.png")                                 # 没有大图用小图
    assert t[11]["icon"] == "" and t[12]["icon"] == ""                          # ".." 路径挡掉；没有路径 = ""
    assert t[21]["rarity"] == "prism"
    assert AUG.parse_table(None) == {} and AUG.parse_table({"a": 1}) == {}


def test_load_table_writes_cache_and_falls_back(tmp_path):
    path = str(tmp_path / AUG.TABLE_CACHE)

    class Lcu:
        def __init__(self, body=None, fail=False):
            self.body, self.fail = body, fail

        def get(self, p):
            assert p == AUG.TABLE_PATH
            if self.fail:
                raise ConnectionError("LCU 未连接")
            return self.body

    assert AUG.load_table(Lcu(RAW), path) == 6 and AUG.info(21)["name"] == "Papa"
    d = json.load(open(path, encoding="utf-8"))
    assert set(d["rows"]) == {"1", "2", "11", "12", "13", "21"} and "note" in d
    AUG.set_table({})
    assert AUG.load_table(Lcu(fail=True), path) == 6 and AUG.rarity_of(11) == "gold"     # 客户端读不到 → 用缓存
    AUG.set_table({})
    assert AUG.load_table(Lcu([]), path) == 6                                   # 空表不覆盖缓存
    assert AUG.load_cached(str(tmp_path / "nope.json")) == 0
    open(path, "w").write("{bad")
    AUG.set_table({})
    assert AUG.load_cached(path) == 0 and AUG.table() == {}


def test_patch_of():
    assert AUG.patch_of(VER) == "16.24" and AUG.patch_of("17") == "17.0" and AUG.patch_of("x") == "" and AUG.patch_of(None) == ""


# ---------------------------------------------------------------- 每季 11 条的 META
def test_tier_totals_and_codex_count():
    table()
    st = play({}, [[1, 11, 21, 99]] * 5 + [[2, 12, 21]] * 2)
    m = A.meta(st, {})
    assert m["kiwi_tier_k16_24_silver"] == 7 and m["kiwi_tier_k16_24_gold"] == 7 and m["kiwi_tier_k16_24_prism"] == 7
    assert m["kiwi_codex_k16_24"] == 3                                          # 1 / 11 / 21 各 5 次以上；99 不在表里不算
    assert X3.level_of(4) == 0 and X3.level_of(5) == 1 and X3.level_of(25) == 2 and X3.level_of(100) == 3 and X3.level_of(10 ** 6) == 3


def test_unknown_augments_count_later_when_table_arrives():
    st = play({}, [[1, 11, 21]] * 5)
    m = A.meta(st, {})
    assert m["kiwi_tier_k16_24_gold"] == 0 and m["kiwi_codex_k16_24"] == 0      # 还没读到表：不算
    table()
    m = A.meta(st, {})
    assert m["kiwi_tier_k16_24_gold"] == 5 and m["kiwi_codex_k16_24"] == 3      # 读到表：之前的局都算上


def test_other_seasons_do_not_feed_this_season():
    table()
    st = play({}, [[1, 11]] * 5, version="16.20.1")                             # 季表之前的版本 → 兜底季 "16"
    assert A.meta(st, {})["kiwi_tier_k16_24_silver"] == 0
    assert X3.season_counts(st, "16")["1"]["n"] == 5


# ---------------------------------------------------------------- 补发（HallOfFame + CoinHub，币只发一次）
def _record(hof, picks, version=VER, start=1):
    for i, ids in enumerate(picks):
        _p, _g, rep = game(me=ids, version=version, gid=start + i)
        for q in rep.players:
            q.key = q.puuid
        hof.record(rep)


def _hub(tmp_path):
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    return CoinHub(coins.Coins(str(tmp_path / "coins.json")), hof, str(tmp_path / "friends.json")), hof


def test_table_arrival_backfills_once(tmp_path):
    hub, hof = _hub(tmp_path)
    _record(hof, [[11, 12, 21]] * 5)
    got = hof._me()["ach"]
    assert not [a for a in got if a.startswith(("kiwi_tier_", "kiwi_codex_"))]
    bal0 = hub.coins.data["balance"]
    table()
    new = hub.meta_now()
    assert {"kiwi_tier_k16_24_gold_1", "kiwi_tier_k16_24_prism_1"} <= set(new) and "kiwi_tier_k16_24_gold_2" not in new   # 金 10 次
    assert not [a for a in new if a.startswith("kiwi_tier_k16_24_silver")]
    paid = hub.coins.data["balance"] - bal0
    want = sum(A.reward(hof.cat.get(a)) for a in new)
    assert paid == want == 6 + 30                                            # 金 I（6）+ 棱彩 I（30）
    assert hub.meta_now() == [] and hub.coins.data["balance"] - bal0 == paid  # 再跑一次：不重复发
    again = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    assert set(new) <= set(again._me()["ach"])


def test_season_table_new_row_backfills_once(tmp_path, monkeypatch):
    """季表没覆盖的版本照常计数；补进季表（新加一行）后，那一季的条目出现并补发，币只发一次。"""
    table()
    hub, hof = _hub(tmp_path)
    _record(hof, [[11, 21]] * 6, version="16.20.3")                             # 16.20：季表里没有（兜底 "16"）
    assert not [a for a in hof._me()["ach"] if a.startswith("kiwi_tier_")]
    rows = (("16.18", "16.23", "k16.18"), ("16.24", None, "k16.24"))
    monkeypatch.setattr(AUG, "SEASONS", rows)
    monkeypatch.setattr(X3, "ROWS", X3.BASE_ROWS + X3.season_rows(rows))
    for k, fn in X3._season_meta(rows).items():
        monkeypatch.setitem(X3.META, k, fn)
    monkeypatch.setattr(A, "_STATIC", None)
    hub, hof = _hub(tmp_path)                                                   # 新版本启动：目录按新季表重建
    try:
        bal0 = hub.coins.data["balance"]
        new = hub.meta_now()
        assert {"kiwi_tier_k16_18_gold_1", "kiwi_tier_k16_18_prism_1"} <= set(new)
        assert hof.cat.get("kiwi_tier_k16_18_prism_1")["zh"] == "棱彩常客 I · 16.18"
        paid = hub.coins.data["balance"] - bal0
        assert paid == sum(A.reward(hof.cat.get(a)) for a in new) > 0
        assert hub.meta_now() == [] and hub.coins.data["balance"] - bal0 == paid
    finally:
        A._STATIC = None


# ---------------------------------------------------------------- 图鉴接口
def test_codex_levels_sort_filter_and_paging():
    table()
    st = play({}, [[1, 11, 21]] * 25 + [[2, 12, 13, 99]] * 5 + [[13]] * 2)
    c = X3.codex(st)
    assert c["season"] == "k16.24" and c["seasons"] == [{"key": "k16.24", "label": "16.24"}]
    assert c["levels"] == [5, 25, 100] and c["unknown"] == 1                     # 99 不在表里：只报个数
    assert [x["id"] for x in c["items"]] == [1, 11, 21, 13, 2, 12]              # 级别 ↓、次数 ↓、名字
    top = c["items"][2]
    assert top == {"id": 21, "name": "Papa", "rarity": "prism", "n": 25, "w": 25, "level": 2, "next": 100, "icon": False}
    assert c["counts"] == {"silver": [2, 1, 0], "gold": [3, 1, 0], "prism": [1, 1, 0]} and c["collected"] == 6
    assert "600" not in json.dumps(c) and "pool" not in c                       # 不报表里的总数
    g = X3.codex(st, rarity="gold")
    assert [x["id"] for x in g["items"]] == [11, 13, 12] and g["total"] == 3
    p = X3.codex(st, offset=2, limit=2)
    assert [x["id"] for x in p["items"]] == [21, 13] and p["total"] == 6 and p["offset"] == 2
    assert X3.codex(st, offset="x", limit=10 ** 9)["offset"] == 0
    assert len(X3.codex(st, limit=10 ** 9)["items"]) == 6
    e = X3.codex({})
    assert e["items"] == [] and e["season"] == "" and e["collected"] == 0


def test_codex_not_in_catalog():
    cat = A.build(A.synthetic_champs(3))
    assert not [e for e in cat.entries if e["id"].startswith("kiwi_aug_") and e["id"][9:10].isdigit()]


def test_hof_api(tmp_path):
    table()
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    _record(hof, [[1, 11]] * 5)
    c = hof.aug_codex({"rarity": "silver"})
    assert [x["id"] for x in c["items"]] == [1] and c["items"][0]["level"] == 1
    from seamstress.app import ach_api
    assert ach_api(hof, "aug_codex", {})["total"] == 2


def test_augment_icon_only_from_local_client(tmp_path, monkeypatch):
    from seamstress import app as app_mod
    from seamstress import config as config_mod
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    table()

    class R:
        def __init__(self, ok, content):
            self.ok, self.content = ok, content

    class S:
        def __init__(self):
            self.urls = []

        def get(self, url, timeout=None):
            self.urls.append(url)
            return R(url.endswith("a_large.png"), b"\x89PNG....")              # 只认小写路径

    class Lcu:
        base = "https://127.0.0.1:1"
        s = S()

        def connect(self):
            return True

    fake = type("App", (), {"watcher": type("W", (), {"lcu": Lcu()})()})()
    data = app_mod.App.augment_icon(fake, 1)
    assert data == b"\x89PNG...." and os.path.isfile(tmp_path / "cache" / "aug" / "1.png")
    assert Lcu.s.urls == ["https://127.0.0.1:1" + RAW[0]["augmentLargeIconPath"],
                          "https://127.0.0.1:1" + RAW[0]["augmentLargeIconPath"].lower()]
    Lcu.s.urls.clear()
    assert app_mod.App.augment_icon(fake, 1) == data and Lcu.s.urls == []       # 第二次走本地缓存
    assert app_mod.App.augment_icon(fake, 12) is None and Lcu.s.urls == []      # 表里没有图标路径 → 不请求
    assert app_mod.App.augment_icon(fake, 99) is None                           # 表里没有


# ---------------------------------------------------------------- review 修正
SHIPPED_KEYS = ("k16.24",)     # 发出去的季 key：永远不改、不删（成就 id 里带它），只能往后加


def test_shipped_season_keys_never_change():
    import importlib
    real = importlib.reload(AUG).SEASONS
    keys = [r[2] for r in real]
    assert keys[:len(SHIPPED_KEYS)] == list(SHIPPED_KEYS)
    assert len({X3.season_id(k) for k in keys}) == len(keys)                    # 变成 id 后也不撞
    assert X3.LEGACY_KEYS == {"k16.24": "16.24"}


def test_legacy_migration_keeps_order_and_survives_season_table_change(monkeypatch):
    old = {"s": {"16": {"5": {"n": 2, "w": 1}}, "k16.24": {"7": {"n": 3, "w": 2}}}}
    a = X3._kx({"kx": old})
    assert list(a["v"]) == ["16.0", "16.24"] and a["cur"] == "16.24"             # 原来的先后不变；没有 cur → 最近的
    assert X3.current_season({"kx": old}) == "k16.24"
    monkeypatch.setattr(AUG, "SEASONS", (("16.20", None, "k16.20"),))            # 季表以后改了：旧 key 照固定映射迁
    assert X3._kx({"kx": old})["v"]["16.24"] == {"7": {"n": 3, "w": 2}}


def test_past_season_unearned_rows_leave_the_denominator(monkeypatch):
    rows = (("16.24", "17.2", "k16.24"), ("17.3", None, "k17.3"))
    monkeypatch.setattr(AUG, "SEASONS", rows)
    monkeypatch.setattr(X3, "ROWS", X3.BASE_ROWS + X3.season_rows(rows))
    monkeypatch.setattr(A, "_STATIC", None)
    try:
        cat = A.build(A.synthetic_champs(3))
        past = X3.past_ids()
        assert len(past) == 11 and all("_k16_24_" in a for a in past)
        got = {"kiwi_tier_k16_24_gold_1"}
        vis = {e["id"] for e in A.visible(cat, got)}
        assert "kiwi_tier_k16_24_gold_1" in vis and not (past - got) & vis          # 往季：拿到的照常显示，没拿到的不出现
        assert "kiwi_tier_k17_3_gold_1" in vis                                     # 当季照常
        fast = {e["id"] for e in A.visible_fast(cat, got)}
        assert fast == vis
        assert A.status(cat.get("kiwi_tier_k16_24_prism_3"), got) == "absent"
    finally:
        A._STATIC = None


def test_codex_never_reports_table_size():
    big = {i: {"name": f"N{i}", "rarity": ("silver", "gold", "prism")[i % 3], "icon": ""} for i in range(1, 501)}
    AUG.set_table(big)
    st = play({}, [[1, 2, 3]] * 6)
    c = X3.codex(st)

    def nums(o):
        if isinstance(o, dict):
            for v in o.values():
                yield from nums(v)
        elif isinstance(o, list):
            for v in o:
                yield from nums(v)
        elif isinstance(o, int) and not isinstance(o, bool):
            yield o
    assert len(AUG.table()) not in set(nums(c)) and c["total"] == 3


def test_codex_garbage_params_and_bad_cache(tmp_path):
    table()
    st = play({}, [[1, 11]] * 5)
    for r in ([], {}, 5, None, "nope"):
        assert X3.codex(st, rarity=r)["total"] == 2
    path = tmp_path / AUG.TABLE_CACHE
    path.write_text("[" * 100000)
    assert AUG.load_cached(str(path)) == 0
    path.write_text(json.dumps({"rows": {"5": {"id": 999, "nameTRA": "X", "rarity": "kGold"}}}))
    assert AUG.load_cached(str(path)) == 1 and AUG.info(5)["name"] == "X" and AUG.info(999) is None   # 键为准


def test_augment_icon_miss_is_remembered(tmp_path, monkeypatch):
    from seamstress import app as app_mod
    from seamstress import config as config_mod
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    table()
    calls = []

    class Lcu:
        base = "https://127.0.0.1:1"

        class s:
            @staticmethod
            def get(url, timeout=None):
                calls.append(url)
                return type("R", (), {"ok": False, "content": b""})()

        def connect(self):
            return True

    fake = type("App", (), {"watcher": type("W", (), {"lcu": Lcu()})()})()
    assert app_mod.App.augment_icon(fake, 1) is None and len(calls) == 2
    assert app_mod.App.augment_icon(fake, 1) is None and len(calls) == 2         # 10 分钟内不再问


def test_regroup_keeps_paid_past_season_and_shows_it_complete(tmp_path, monkeypatch):
    """PM：新一期的季表行发出去之后，上一期已经发的成就永不收回；那些局改归新一期后，上一期已获得的条目显示完成态。"""
    table()
    hub, hof = _hub(tmp_path)
    _record(hof, [[11, 21]] * 6, version="17.3.1")                              # 大更新后、发版加行前：先算在 k16.24
    me = hof._me()
    assert {"kiwi_tier_k16_24_gold_1", "kiwi_tier_k16_24_prism_1"} <= set(me["ach"])
    rows = (("16.24", "17.2", "k16.24"), ("17.3", None, "k17.3"))
    monkeypatch.setattr(AUG, "SEASONS", rows)
    monkeypatch.setattr(X3, "ROWS", X3.BASE_ROWS + X3.season_rows(rows))
    for k, fn in X3._season_meta(rows).items():
        monkeypatch.setitem(X3.META, k, fn)
    monkeypatch.setattr(A, "_STATIC", None)
    try:
        hub, hof = _hub(tmp_path)
        new = hub.meta_now()
        assert {"kiwi_tier_k17_3_gold_1", "kiwi_tier_k17_3_prism_1"} <= set(new)    # 新一期按这些局补发
        me = hof._me()
        assert {"kiwi_tier_k16_24_gold_1", "kiwi_tier_k16_24_prism_1"} <= set(me["ach"])   # 上一期的不收回
        assert A.meta(me, {})["kiwi_tier_k16_24_gold"] == 0                         # 现算的上一期计数归零……
        it = A.item(hof.cat.get("kiwi_tier_k16_24_gold_1"), me)
        assert it["got"] and it["have"] >= it["need"]                               # ……但已获得的显示完成态
        assert me["counters"]["kiwi_tier_k16_24_gold"] >= 5                         # 计数只增不减
        assert hub.meta_now() == []
    finally:
        A._STATIC = None


def test_augment_icon_no_miss_when_client_not_connected(tmp_path, monkeypatch):
    """PM 2026-12-19：客户端没连上时不记缺失——先开软件后开客户端，图鉴页图标马上能取到。"""
    from seamstress import app as app_mod
    from seamstress import config as config_mod
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    table()
    state = {"up": False, "calls": 0}

    class Lcu:
        @property
        def base(self):
            return "https://127.0.0.1:1" if state["up"] else ""

        class s:
            @staticmethod
            def get(url, timeout=None):
                state["calls"] += 1
                return type("R", (), {"ok": True, "content": b"\x89PNG-ok"})()

        def connect(self):
            return state["up"]

    fake = type("App", (), {"watcher": type("W", (), {"lcu": Lcu()})()})()
    assert app_mod.App.augment_icon(fake, 1) is None and state["calls"] == 0     # 没连上：不问、不记
    state["up"] = True
    assert app_mod.App.augment_icon(fake, 1) == b"\x89PNG-ok"                    # 连上后马上取到
