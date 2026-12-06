"""B.0.5 跨命名空间 id 唯一性（P1 骨架 → P4a 完整，F.1）。

命名空间 = achgen 生成的全部成就（含 B.14 基础 id）∪ TITLES ∪ HIDDEN ∪ PARTY ∪ RESERVED（2.0.3 预留）；
名人堂 `hf_*` 由 P5 的 fame_catalog 经 `achgen.check_unique(extra=…)` 接入，这里断言成就不用 `hf_` 前缀。
另断言：每个条目都有显式 `family`、没有代码从 id 字符串推族；achgen 在 import 时就能抓到注入的冲突（B5）。
"""
import os
import re
import subprocess
import sys
from collections import Counter

import pytest

from seamstress import achgen as A
from seamstress import titles as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "ach_ids_2_0_1.txt")


def namespaces() -> dict:
    return A.namespaces()


def collisions(ns: dict) -> list:
    return A.collisions(ns)


def full_ids() -> list:
    return [e["id"] for e in A.build(A.synthetic_champs(170)).entries]


def test_no_collisions_across_namespaces():
    bad = collisions(namespaces())
    assert bad == [], "id collision: " + ", ".join(f"{i} in {w}" for i, w in bad)
    ids = full_ids()
    assert len(ids) == len(set(ids)) == 5795
    others = {t[0] for t in T.TITLES + T.HIDDEN + T.PARTY} | set(T.RESERVED)
    assert not (set(ids) & others)


def test_collision_detector_catches_injected_duplicate():
    ns = namespaces()
    ns["ach"] = ns["ach"] + ["dmg_200k"]                       # B5：dmg_200k 只属于 PARTY
    assert ("dmg_200k", ["ach", "party"]) in collisions(ns)
    assert collisions({"a": ["x", "x"]}) == [("x", ["a", "a"])]
    with pytest.raises(RuntimeError, match="id collision: dmg_200k"):
        A.check_unique(extra={"fame": ["hf_ok", "dmg_200k"]})
    A.check_unique(extra={"fame": ["hf_shears", "hf_pin"]})   # 名人堂 hf_* 与成就不相交


def test_achgen_import_time_assertion_catches_injection():
    """在一个新进程里往 titles.ACH_V2 注入一条与组队称号同名的成就，再 import achgen → RuntimeError。"""
    code = ("import seamstress.titles as T\n"
            "T.ACH_V2.append(dict(T.ACH_V2[0], id='dmg_200k'))\n"
            "try:\n"
            "    import seamstress.achgen\n"
            "except RuntimeError as e:\n"
            "    print('CAUGHT', e)\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert "CAUGHT id collision: dmg_200k" in out.stdout, out.stdout + out.stderr


def test_no_hf_prefix_in_achievements():
    assert not [i for i in full_ids() if i.startswith("hf_")]


def test_known_facts():
    party = {t[0] for t in T.PARTY}
    assert "dmg_200k" in party and "dmg_100k" in {t[0] for t in T.HIDDEN}
    ids = set(full_ids())
    assert "dmg_250k" in ids and "dmg_200k" not in ids and "dmg_100k" not in ids     # B.1 新档用 dmg_250k


def test_reserved_registered_and_reexported():
    assert A.RESERVED is T.RESERVED                            # P1 偏离 1：只有一份
    assert len(T.RESERVED_TX) == 11 and len(T.RESERVED_PF) == 12 and len(T.RESERVED) == 23
    assert all(i.startswith("tx_") for i in T.RESERVED_TX) and all(i.startswith("pf_") for i in T.RESERVED_PF)
    assert not (set(T.RESERVED) & set(full_ids()))             # 推迟到 2.0.3 的不生成


def test_every_entry_has_explicit_family():
    cat = A.build(A.synthetic_champs(3))
    assert all(isinstance(e["family"], str) and e["family"] for e in cat.entries)
    fam = {e["id"]: e["family"] for e in cat.entries}
    # 共用前缀的不同族（m1）：只能靠显式 family 区分，去掉 "_数字" 的正则会归错
    assert fam["cs_1000"] == "cs" and fam["cs_sig@1"] == "cs_sig" and fam["cs_secret@1"] == "cs_secret"
    assert fam["flash_100"] == "flash" and fam["grey_3600"] == "grey" and fam["champ_games@1"] == "champ_games"
    assert fam["champ_games_200@1"] == "champ_games" and fam["coin_gain_5k"] == "coin_gain"
    assert fam["ptx_comeback_3"] == "ptx_comeback" and fam["pg_dmg_1000m"] == "pg_dmg"
    # 同族内档位连续编号
    for f, n in Counter((e["family"], e["cid"]) for e in cat.entries).items():
        tiers = sorted(e["tier"] for e in cat.entries if (e["family"], e["cid"]) == f)
        assert tiers == list(range(1, n + 1))


def test_no_code_path_derives_family_from_id():
    """B.0.5 m1：Python 侧没有"去掉 _数字 后缀"推族的代码（UI 的 gi() 正则归 UI/UX 删）。"""
    pat = re.compile(r"""re\.sub\(\s*r?["']_\\d\+\$?["']""")
    for fn in ("titles.py", "achgen.py", "ach_hidden.py", "postgame.py", "champs.py"):
        src = open(os.path.join(ROOT, "seamstress", fn), encoding="utf-8").read()
        assert not pat.search(src), fn


def test_2_0_1_ids_still_present():
    with open(FIX, encoding="utf-8") as f:
        old = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    assert len(old) == 149 and len(set(old)) == 149
    assert set(old) <= {a[0] for a in T.ACHIEVEMENTS}
    assert Counter(old).most_common(1)[0][1] == 1


def test_fame_ids_registered_with_check_unique():
    """P5（Amendment 7 / gate P4a）：fame_catalog 在 import 时调用 check_unique(extra={"fame": hf_*})；
    名人堂这一组与成就 / 称号 / 预留 id 都不相交。"""
    from seamstress import fame_catalog as FC
    ns = A.namespaces(extra={"fame": list(FC.IDS)})
    assert ns["fame"] == list(FC.IDS) and collisions(ns) == []
    ids = set(full_ids()) | {t[0] for t in T.TITLES + T.HIDDEN + T.PARTY} | set(T.RESERVED)
    assert not (set(FC.IDS) & ids) and all(i.startswith("hf_") for i in FC.IDS)
    assert not any(i.startswith("hf_") for i in ids)
