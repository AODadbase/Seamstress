"""B.0.5 跨命名空间 id 唯一性（P1 骨架；P4a 接上 achgen 的生成结果与 import 时断言，F.1）。

现在能查的命名空间：2.0.1 成就 ∪ TITLES ∪ HIDDEN ∪ PARTY ∪ RESERVED（2.0.3 预留）。
P4a 要补：achgen 生成的全部成就、名人堂 `hf_*`、`family` 字段、achgen import 时抓到人为注入的冲突。
"""
import os
from collections import Counter

from seamstress import titles as T

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ach_ids_2_0_1.txt")


def namespaces() -> dict:
    """命名空间 → id 列表。P4a 在这里追加 achgen / fame_catalog。"""
    return {"ach": [a[0] for a in T.ACHIEVEMENTS], "titles": [t[0] for t in T.TITLES],
            "hidden": [t[0] for t in T.HIDDEN], "party": [t[0] for t in T.PARTY], "reserved": sorted(T.RESERVED)}


def collisions(ns: dict) -> list:
    """返回 [(id, [命名空间…])]，命名空间内重复也算。"""
    where: dict = {}
    for name, ids in ns.items():
        for i in ids:
            where.setdefault(i, []).append(name)
    return sorted((i, w) for i, w in where.items() if len(w) > 1)


def test_no_collisions_across_namespaces():
    bad = collisions(namespaces())
    assert bad == [], "id collision: " + ", ".join(f"{i} in {w}" for i, w in bad)


def test_collision_detector_catches_injected_duplicate():
    ns = namespaces()
    ns["ach"] = ns["ach"] + ["dmg_200k"]                       # B5：dmg_200k 只属于 PARTY
    assert ("dmg_200k", ["ach", "party"]) in collisions(ns)
    ns2 = {"a": ["x", "x"]}
    assert collisions(ns2) == [("x", ["a", "a"])]


def test_known_facts():
    party = {t[0] for t in T.PARTY}
    assert "dmg_200k" in party and "dmg_100k" in {t[0] for t in T.HIDDEN}
    ach = {a[0] for a in T.ACHIEVEMENTS}
    assert "dmg_200k" not in ach and "dmg_250k" not in party | {t[0] for t in T.HIDDEN}   # B.1 新档用 dmg_250k


def test_reserved_registered():
    assert len(T.RESERVED_TX) == 11 and len(T.RESERVED_PF) == 12 and len(T.RESERVED) == 23
    assert all(i.startswith("tx_") for i in T.RESERVED_TX) and all(i.startswith("pf_") for i in T.RESERVED_PF)
    every = {i for ids in namespaces().values() if ids is not None for i in ids} - set(T.RESERVED)
    assert not (set(T.RESERVED) & every)                      # 预留 id 不出现在任何现有表里


def test_2_0_1_ids_still_present():
    with open(FIX, encoding="utf-8") as f:
        old = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    assert len(old) == 149 and len(set(old)) == 149
    assert set(old) <= {a[0] for a in T.ACHIEVEMENTS}
    assert Counter(old).most_common(1)[0][1] == 1
