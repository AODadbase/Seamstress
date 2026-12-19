"""B.11 计数表与生成器（achgen，P4a）：逐行计数、排除表、英雄档位向量、名字模板、稀有度分布、确定性、
旧 id 仍能找到、计数项都有来源、名人堂成就只认 coins.FAME_TOTAL。"""
import json
import math
import os
from collections import Counter

import pytest

from seamstress import ach_hidden as H
from seamstress import achgen as A
from seamstress import champs as C
from seamstress import coins
from seamstress import titles as T

FIXT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


@pytest.fixture(scope="module")
def cat170():
    return A.build(A.synthetic_champs(170))


@pytest.fixture(scope="module")
def real():
    with open(os.path.join(FIXT, "champion_summary.json"), encoding="utf-8") as f:
        return A.build(C.Catalog(json.load(f)))


def by_src(cat, src):
    return [e for e in cat.entries if e["src"] == src]


# ---------------------------------------------------------------- B.11 计数表

def test_counts_table():
    # 主线 3 ①：+20 新手首档；④a：+34 个人（7 隐藏）+ 1 组队；④b：+69 个人（11 隐藏）；④c-1：+7 个人（2 隐藏）
    assert A.counts(170) == {"personal": 665, "team": 1168, "champion": 4103, "hidden": 287}
    assert sum(v for k, v in A.counts(170).items() if k != "hidden") == 5936          # 1857 + 24N
    assert A.counts(0) == {"personal": 665, "team": 1168, "champion": 23, "hidden": 117}
    c171 = A.counts(171)
    assert c171["champion"] == 4103 + 24 and c171["hidden"] == 287 + 1
    assert c171["personal"] == 665 and c171["team"] == 1168
    for n in (1, 2, 57):
        assert A.counts(n)["champion"] == 24 * n + 23


def test_counts_with_real_champion_fixture(real):
    assert len(real.champs) == 170
    assert real.counts() == {"personal": 665, "team": 1168, "champion": 4103, "hidden": 287}


# (来源, 种类, 数量, 其中隐藏)；B.11 逐行
ROWS = [
    ("2.0.1", "personal", 141, 0), ("B.1", "personal", 66, 0), ("B.2", "personal", 63, 0), ("B.3", "personal", 31, 0),
    ("B.4", "personal", 17, 0), ("B.5", "personal", 9, 0), ("B.7", "personal", 40, 16), ("B.9", "personal", 38, 3),
    ("B.10", "personal", 4, 0), ("B.12.1", "personal", 36, 0), ("B.12.2", "personal", 9, 0), ("B.12.3", "personal", 6, 3),
    ("B.12.4", "personal", 65, 65),
    ("B.8", "team", 29, 1), ("B.13.1", "team", 492, 0), ("B.13.2", "team", 343, 0), ("B.13.3", "team", 32, 0),
    ("B.13.4", "team", 120, 0), ("B.13.5", "team", 60, 0), ("B.13.6", "team", 72, 0), ("B.13.7", "team", 19, 10),
    ("B.14.1", "champion", 21 * 170, 0), ("B.14.2", "champion", 2 * 170, 0), ("B.14.3", "champion", 170, 170),
    ("B.14.5", "champion", 23, 0),
    ("S.1", "personal", 20, 0),                       # 主线 3 ①：新手首档
    ("S.4", "personal", 34, 7), ("S.4", "team", 1, 0),  # 主线 3 ④a：大乱斗系列 + 名人堂在等的成就（同步组排是组队）
    ("S.5", "personal", 69, 11),                      # 主线 3 ④b：排位 18 + 战报数据 31 + 惨剧 / 行为 20
    ("S.6", "personal", 17, 1),                       # 主线 3 ④c-1：海克斯成就 6 条；④c-2：每季 11 条（季表 1 行）
]


@pytest.mark.parametrize("src,kind,n,hidden", ROWS)
def test_b11_rows(cat170, src, kind, n, hidden):
    es = [e for e in by_src(cat170, src) if e["kind"] == kind]
    assert len(es) == n
    assert sum(e["hidden"] for e in es) == hidden


def test_rows_cover_everything(cat170):
    assert sum(r[2] for r in ROWS) == len(cat170) == 5936
    assert {(e["src"], e["kind"]) for e in cat170.entries} == {(r[0], r[1]) for r in ROWS}


# ---------------------------------------------------------------- B.13 生成规则

def test_b13_1_tiers_follow_title_rarity(cat170):
    assert Counter(T.PARTY_RARITY.values()) == {"silver": 56, "gold": 51, "prism": 16}
    for t in T.PARTY:
        es = sorted((e for e in by_src(cat170, "B.13.1") if e["family"] == f"ptx_{t[0]}"), key=lambda e: e["need"])
        want = {"silver": [(10, "silver"), (50, "silver"), (200, "gold"), (500, "gold")],
                "gold": [(5, "silver"), (20, "gold"), (60, "gold"), (150, "prism")],
                "prism": [(3, "gold"), (10, "gold"), (25, "prism"), (60, "prism")]}[T.PARTY_RARITY[t[0]]]
        assert [(e["need"], e["rarity0"]) for e in es] == want
        assert all(e["counter"] == f"ptc:{t[0]}" and e["glyph"] == t[0] for e in es)


def test_b13_2_exclusion_tables(cat170):
    want = {
        "duo": {"triple_party", "triple_threat", "level_sync", "no_tower_win", "weekend_warriors",
                "duo_win", "trio_win", "quad_win", "five_stack", "five_stack_loss"},
        "trio": {"duo_win", "trio_win", "quad_win", "five_stack", "five_stack_loss", "arena_duo"},
        "five": {"duo_win", "trio_win", "quad_win", "five_stack", "five_stack_loss", "arena_duo",
                 "carried_by_random", "kill_monopoly", "carry_randoms", "passengers"},
    }
    for size, ex in want.items():
        assert set(A.PTS_EXCLUDE[size]) == ex and ex <= set(T.PARTY_BY_ID)
        got = {e["id"][len("pts_"):-len(size) - 1] for e in by_src(cat170, "B.13.2") if e["id"].endswith("_" + size)}
        assert got == set(T.PARTY_BY_ID) - ex
        assert len(got) == {"duo": 113, "trio": 117, "five": 113}[size]
        assert all(cat170.get(f"pts_{tid}_{size}") is None for tid in ex)
    for e in by_src(cat170, "B.13.2"):                          # 档位 = 称号自身稀有度
        tid = e["family"][len("pts_"):]
        assert e["rarity0"] == T.PARTY_RARITY[tid] and e["need"] == 1


def test_b13_3_category_collection(cat170):
    sizes = Counter(T.PARTY_CAT.values())
    assert sizes == {"pflow": 24, "pkill": 24, "pdmg": 18, "plife": 13, "pmode": 12, "pfun": 12, "pfarm": 11, "pobj": 9}
    for c, n in sizes.items():
        es = sorted((e for e in by_src(cat170, "B.13.3") if e["family"] == f"ptc_{c}"), key=lambda e: e["need"])
        assert [(e["need"], e["rarity0"]) for e in es] == [(math.ceil(n * p / 100), r) for p, r in
                                                          ((25, "silver"), (50, "gold"), (75, "gold"), (100, "prism"))]


def test_b13_4_and_5(cat170):
    pg = by_src(cat170, "B.13.4")
    for base, needs, *_ in A.PG:
        es = sorted((e for e in pg if e["family"] == base), key=lambda e: e["need"])
        assert [e["need"] for e in es] == list(needs)
        assert [e["rarity0"] for e in es] == ["silver", "silver", "gold", "gold", "prism"]
        assert [e["zh"].rsplit(" ", 1)[1] for e in es] == ["I", "II", "III", "IV", "V"]
    assert cat170.get("pg_dmg_1000m")["need"] == 1_000_000_000 and cat170.get("pg_kills_2500")
    rp = by_src(cat170, "B.13.5")
    assert len({e["family"] for e in rp}) == 20
    assert [e["rarity0"] for e in rp if e["family"] == "rp_bottom_utility_w"] == ["silver", "gold", "prism"]
    assert [e["rarity0"] for e in rp if e["family"] == "rp_top_jungle_g"] == ["silver", "gold", "gold"]


def test_b13_6_only_feasible_sizes(cat170):
    pm = {e["family"] for e in by_src(cat170, "B.13.6")}
    assert {f for f in pm if f.startswith("pm_arena_")} == {"pm_arena_duo"}                 # 斗魂：2 人一队
    assert {f for f in pm if f.startswith("pm_swarm_")} == {"pm_swarm_duo", "pm_swarm_trio"}  # 虫群：最多 4 人
    assert len(pm) == 7 * 3 + 1 + 2
    assert all([e["rarity0"] for e in by_src(cat170, "B.13.6") if e["family"] == f] == ["silver", "gold", "prism"] for f in pm)


def test_b13_7_only_non_relay_tx(cat170):
    tx = by_src(cat170, "B.13.7")
    assert {e["id"] for e in tx} == {r[0] for r in H.TX} and len(tx) == 19
    assert not ({e["id"] for e in cat170.entries} & set(T.RESERVED_TX))
    assert not [e for e in cat170.entries if e["id"].startswith("pf_")]                    # B.13.8 推迟


# ---------------------------------------------------------------- B.14 英雄

def test_each_champion_has_24_with_tier_vector(cat170):
    by: dict = {}
    for e in cat170.entries:
        if e["cid"]:
            by.setdefault(e["cid"], []).append(e)
    assert len(by) == 170
    for cid, es in by.items():
        assert len(es) == 24
        assert Counter(e["rarity0"] for e in es) == {"silver": 5, "gold": 12, "prism": 7}
        assert sorted(e["id"] for e in es) == sorted(C.per_champ_ids(cid))
        assert all(e["kind"] == "champion" and e["cat"] == "a_champ" and e["scope"] == "champ" for e in es)
        assert [e["hidden"] for e in es if e["id"].startswith("cs_secret@")] == [True]
        assert sum(e["hidden"] for e in es) == 1


def test_generic_21_matches_b14_1(cat170):
    g = [e for e in cat170.entries if e["cid"] == 1 and e["src"] == "B.14.1"]
    assert Counter(e["rarity0"] for e in g) == {"silver": 5, "gold": 10, "prism": 6}
    shipped = {a[0]: a for a in T.ACHIEVEMENTS if a[6]}                  # ‡ 2.0.1：基础 id、计数项、门槛、名字沿用
    assert len(shipped) == 8
    for base, a in shipped.items():
        e = cat170.get(f"{base}@1")
        assert e["need"] == a[5] and e["zh"] == a[2].format(champ="Champ1")
        assert {"damage": "dmg"}.get(a[4], a[4]) == e["counter"]          # 按英雄计数用 15 个短键（dmg）


def test_overrides_and_tag_rules(real):
    cat = real.champs
    gwen, yone, yasuo = cat.cid_of("Gwen"), cat.cid_of("Yone"), cat.cid_of("Yasuo")
    sig = real.get(f"cs_sig@{gwen}")
    assert (sig["counter"], sig["need"], sig["rarity0"]) == ("s1", 5000, "gold") and "千针万剪" in sig["zh"]
    y = real.get(f"cs_sig@{yone}")
    assert y["also"] == {"counter": "flash", "need": 300} and "闪现 300" in y["dzh"]
    assert "0/10 强势期" in real.get(f"cs_secret@{yasuo}")["zh"]
    assert "拿到五杀" in real.get(f"cs_secret@{gwen}")["dzh"]                 # 只改条件，名字沿用主标签默认
    plain = next(c for c in cat.ids() if cat.by_id[c]["alias"] not in C.OVERRIDES)
    d = real.get(f"cs_sig@{plain}")
    assert (d["counter"], d["need"]) == ("s4", 300) and "终极之道" in d["zh"]
    tag = cat.primary(plain)
    assert real.get(f"cs_feat@{plain}")["zh"].endswith(A.TAG_RULES[tag][0][0].split("{champ}")[1])
    assert real.get(f"cs_feat@{plain}")["need"] == 5


def test_b14_5_static_23(cat170):
    s = by_src(cat170, "B.14.5")
    assert len(s) == 23 and all(e["cid"] == 0 for e in s)
    assert [e["rarity0"] for e in s if e["family"] == "cm_open"] == ["silver", "silver", "gold", "gold", "prism"]
    assert [e["rarity0"] for e in s if e["family"] == "cm_sig"] == ["silver", "gold", "prism"]
    assert [e["rarity0"] for e in s if e["family"] == "cm_secret"] == ["gold", "prism", "prism"]
    assert len({e["family"] for e in s if e["family"].startswith("cm_tag_")}) == 6


# ---------------------------------------------------------------- 文本、分布、确定性、计数项来源

def test_name_templates_fully_substituted(real):
    for e in real.entries:
        for k in ("zh", "en", "dzh", "den"):
            assert e[k] and "{" not in e[k] and "}" not in e[k], (e["id"], k, e[k])


def test_rarity_distribution_within_3pp(cat170):
    want = {"personal": {"silver": 36, "gold": 38, "prism": 26}, "team": {"silver": 37, "gold": 45, "prism": 17}}
    for kind, dist in want.items():
        es = [e for e in cat170.entries if e["kind"] == kind]
        got = Counter(e["rarity0"] for e in es)
        for r, pct in dist.items():
            assert abs(100 * got[r] / len(es) - pct) <= 3, (kind, r, got)
    assert {e["rarity0"] for e in cat170.entries} == {"silver", "gold", "prism"}            # 只有三档
    hid = Counter(e["rarity0"] for e in cat170.entries if e["hidden"] and e["kind"] != "champion" and e["src"] not in ("S.4", "S.5", "S.6"))
    assert hid == {"silver": 37, "gold": 35, "prism": 26}                                   # 隐藏 ≠ 棱彩
    hid4 = Counter(e["rarity0"] for e in by_src(cat170, "S.4") if e["hidden"])
    assert hid4 == {"gold": 2, "prism": 5}                                                  # ④a：桥上和平 / 雪满桥头 + 5 个棱彩
    hid5 = Counter(e["rarity0"] for e in by_src(cat170, "S.5") if e["hidden"])
    assert hid5 == {"gold": 8, "prism": 3}                                                  # ④b：定级之夜 / 躺着也赢 ×10 / 他又来了 ×5 棱彩
    hid6 = Counter(e["rarity0"] for e in by_src(cat170, "S.6") if e["hidden"])
    assert hid6 == {"gold": 1}                                                  # ④c-1：四人同款 黄金（三个就够改为白银、不隐藏）


def test_deterministic():
    a, b = A.build(A.synthetic_champs(20)), A.build(A.synthetic_champs(20))
    assert [e["id"] for e in a.entries] == [e["id"] for e in b.entries]
    assert a.entries == b.entries


def test_every_counter_has_a_source(cat170):
    src = A.counter_sources()
    for e in cat170.entries:
        if e["scope"] == "champ":
            assert e["counter"] in C.CHAMP_COUNTERS, e["id"]
            if e.get("also"):
                assert e["also"]["counter"] in C.CHAMP_COUNTERS
        else:
            assert e["counter"] in src, e["id"]
    assert "P4b" not in set(src.values())                                                  # gate P4a 条件 1：待做集合为空
    assert {src[i] for i in H.IDS} == {"SPECIAL", "META"} and len(H.IDS) == 84


def test_flagship_ids_exist_and_are_prism(cat170):
    for aid in coins.FLAGSHIP_IDS:
        assert cat170.get(aid)["rarity"] == "prism", aid


def test_families_contract():
    fs = A.families()
    names = [f["family"] for f in fs]
    assert len(names) == len(set(names)) and all(f["glyph"] for f in fs)
    assert {"games", "turrets", "ptx_comeback", "pg_dmg", "cm_open"} <= set(names)
    assert not ({f["family"] for f in fs} & A.HIDDEN_LIST)                 # 隐藏条目的族不进图标清单


# ---------------------------------------------------------------- 旧 id 稳定（B.0.1）

def test_every_2_0_1_id_still_resolves(cat170):
    with open(os.path.join(FIXT, "ach_ids_2_0_1.txt"), encoding="utf-8") as f:
        old = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    shipped = {a[0]: a for a in T.ACHIEVEMENTS}
    assert len(old) == 149
    for aid in old:
        a = shipped[aid]
        if a[6]:                                                   # per_champ：每个英雄都有 基础@cid
            assert cat170.resolve(aid)["scope"] == "champ"
            assert all(cat170.get(f"{aid}@{cid}") for cid in (1, 85, 170))
            continue
        e = cat170.get(aid)
        assert e is not None, aid
        assert e["need"] == a[5] and e["zh"] == a[2] and e["en"] == a[3]
        assert e["counter"] == ("turret_kills" if a[4] == "turrets" else a[4])          # B.0.2 唯一例外
    assert {e["counter"] for e in cat170.entries if e["family"] == "turrets"} == {"turret_kills"}


def test_fame_all_uses_coins_constant(monkeypatch):
    assert T.META["fame_all"]({}, {"coins": {"fame_bought": coins.FAME_TOTAL - 1}}) == 0
    assert T.META["fame_all"]({}, {"coins": {"fame_bought": coins.FAME_TOTAL}}) == 1
    monkeypatch.setattr(coins, "FAME_TOTAL", 50)
    assert T.META["fame_all"]({}, {"coins": {"fame_bought": 50}}) == 1                     # 只认 coins.FAME_TOTAL
    src = open(T.__file__, encoding="utf-8").read() + open(A.__file__, encoding="utf-8").read()
    assert "104" not in src


def test_seconds_counters_read_as_hours():
    """gate U4 复审非阻塞："灰屏十小时"的说明 / 进度不再用秒：说明写时长，条目带 unit 's'（界面把进度写成小时）。"""
    from seamstress import achgen as A
    e = {x["id"]: x for x in A.Catalog().entries}
    assert e["grey_36k"]["dzh"] == "累计阵亡等待 10 小时" and e["grey_36k"]["den"] == "10 hours spent dead in total"
    assert e["grey_3600"]["den"] == "1 hour spent dead in total" and e["cc_600"]["dzh"] == "累计控制敌人 10 分钟"
    assert A.item(e["grey_36k"], {})["unit"] == "s"
    assert {A.item(x, {})["unit"] for x in e.values() if x["counter"] not in ("dead_sec", "cc")} == {""}
