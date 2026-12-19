"""主线 3 第 ①（+ ①b）期：成就难度标准（seamstress/ach_standard.py）。

规格：seamstress-design/achv-expand/SPEC.md v2 §2–§3、§10、§11①。要点：
- 现有成就 id / 门槛一条都不改（只增不减），档位不符只改档位标签，原档位留在 rarity0；
- 长期目标（beyond）保留原样；名人堂条件不得单独引用 beyond，任一组 any(...) 里至少一项不是 beyond，同组不放同一条链；
- 新手首档：前 3 局 ≥ 3 项、前 10 局 ≥ 10 项；老存档升级只补记一次。
"""
import hashlib
import json

import pytest

from seamstress import ach_expand as X
from seamstress import ach_expand2 as X2
from seamstress import ach_standard as S
from seamstress import achgen as A
from seamstress import fame
from seamstress import fame_catalog as FC
from seamstress.postgame import HallOfFame

# 改动前（main c142264）N=170 合成英雄目录的 "id:need" 排序后 sha256：保证现有成就的 id 和门槛一条都没变
BEFORE_N, BEFORE_SHA = 5795, "4d04b95f560f05746cdff7bb11992ba99ce48e5853f71114cc1dfa3bde89f48e"


@pytest.fixture(scope="module")
def cat():
    return A.Catalog(A.synthetic_champs(170))


def test_existing_ids_and_thresholds_unchanged(cat):
    old = [e for e in cat.entries if e["src"] not in ("S.1", "S.4", "S.5")]   # S.1 新手首档、S.4 ④a、S.5 ④b 新成就都是新 id
    lines = sorted(f"{e['id']}:{e['need']}" for e in old)
    assert len(lines) == BEFORE_N
    assert hashlib.sha256("\n".join(lines).encode()).hexdigest() == BEFORE_SHA


def test_every_entry_has_standard_fields(cat):
    for e in cat.entries:
        assert e["rarity"] in (S.SIL, S.GLD, S.PRM)
        assert e["rarity0"] in (S.SIL, S.GLD, S.PRM)
        assert e["mode"] in ("general", "ranked", "aram", "party")
        assert isinstance(e["stateless"], bool) and isinstance(e["beyond"], bool)
        if e["kind"] == "team":
            assert e["mode"] == "party"


def test_tables_reference_real_ids(cat):
    ids = {e["id"] for e in cat.entries}
    assert set(S.RELABEL) <= ids and S.BEYOND <= ids and S.STATELESS <= ids
    assert not set(S.RELABEL) & S.BEYOND
    assert len(S.BEYOND) == 258 and X.BEYOND == {"loan_comeback_3"} and X.BEYOND <= S.BEYOND     # 256 条 + ④a 以借翻盘 ×3
    assert X2.BEYOND == {"rs_again_5"} and X2.BEYOND <= S.BEYOND                                   # + ④b 他又来了 ×5（PM 批）
    assert len(S.BEYOND - X.BEYOND - X2.BEYOND) == 256


ORDER = {"silver": 0, "gold": 1, "prism": 2}


def test_beyond_never_drops_and_relabel_applies(cat):
    for e in cat.entries:
        if e["beyond"]:
            assert ORDER[e["rarity"]] >= ORDER[e["rarity0"]], e["id"]          # 只会为了链条单调被抬平
        elif e["id"] in S.RELABEL:
            assert e["rarity"] == S.RELABEL[e["id"]], e["id"]
    g = cat.get("champ_games_200@1")
    assert (g["rarity0"], g["rarity"]) == ("prism", "gold")
    assert cat.get("cs_sig@1")["rarity"] == cat.get("cs_sig@1")["rarity0"]          # 招牌门槛因英雄而异，不动


def test_chains_never_go_down_in_tier(cat):
    chains = {}
    for e in cat.entries:
        chains.setdefault((e["family"], e["cid"], e["counter"]), []).append(e)
    for g in chains.values():
        g.sort(key=lambda e: (e["need"], e["id"]))
        if any(e["beyond"] for e in g):
            tiers = [ORDER[e["rarity"]] for e in g]
            assert tiers == sorted(tiers), [(e["id"], e["rarity"]) for e in g]


def test_economy_uses_original_tier(cat):
    e = cat.get("champ_games_200@1")
    assert A.unlock_item(e)["rarity"] == "prism"                                  # 发币按原档位
    assert A.econ_rarity(e) == "prism" and e["rarity"] == "gold"                  # 显示按新标签


def test_flagship_stays_prism(cat):
    from seamstress import coins
    for aid in coins.FLAGSHIP_IDS:
        assert cat.get(aid)["rarity"] == "prism", aid


def test_band_of():
    assert [S.band_of(g) for g in (1, 30, 31, 300, 301, 3000, 3001)] == \
        ["silver", "silver", "gold", "gold", "prism", "prism", "beyond"]


def test_first_tiers_are_new_lowest_silver_tier(cat):
    new = [e for e in cat.entries if e["src"] == "S.1"]
    assert len(new) == len(S.FIRST_TIERS) == 20
    for e in new:
        fam = [x for x in cat.entries if x["family"] == e["family"] and x["cid"] == 0]
        assert e["rarity"] == e["rarity0"] == "silver" and e["kind"] == "personal" and not e["hidden"]
        assert e["tier"] == 1 and min(x["need"] for x in fam) == e["need"], e["id"]
        assert len(fam) >= 2                                                            # 真是给已有族加的首档


# 一局"普通"对局的计数（偏保守：低于 est_model 的均值）
TYPICAL = {"games": 1, "wins": 0.5, "kills": 5, "assists": 8, "damage": 18_000, "taken": 20_000, "gold": 9_000,
           "cs": 90, "vision": 8, "wards": 4, "deaths": 6, "heal_team": 2_000, "cc": 18, "spells": 200, "ults": 9,
           "summs": 5, "flash_casts": 2, "turret_kills": 0.6, "doubles": 0.5, "party_games": 0}


def unlocked_after(cat, n):
    c = {k: v * n for k, v in TYPICAL.items()}
    return [e["id"] for e in cat.entries if e["scope"] != "champ" and c.get(e["counter"], 0) >= e["need"]]


def test_new_player_pacing(cat):
    assert len(unlocked_after(cat, 3)) >= 3
    assert len(unlocked_after(cat, 10)) >= 10


# ---------------------------------------------------------------- 名人堂：长期目标规则与任一组
def test_fame_catalog_passes_checks():
    assert FC.check() == []


def test_allowlist_is_exactly_the_current_violations(monkeypatch):
    monkeypatch.setattr(FC, "BEYOND_ALLOW", frozenset())
    bad = FC.check()
    assert len(bad) == 2 and all("long-term" in b for b in bad)
    assert {b.split(":")[0] for b in bad} == {"hf_five_spools", "hf_midnight"}


def with_titles(monkeypatch, conds):
    monkeypatch.setattr(FC, "TITLES", (("hf_test", "测试", "Test", A.PRM, tuple(conds)),))


def test_single_beyond_condition_is_rejected(monkeypatch):
    with_titles(monkeypatch, ["a:pentas_50"])
    assert any("long-term" in b for b in FC.check())


def test_any_group_rules(monkeypatch):
    with_titles(monkeypatch, ["any(a:pentas_50|a:hx_flawless_penta)"])          # 一条 beyond + 一条可达 → 可以
    assert FC.check() == []
    with_titles(monkeypatch, ["any(a:pentas_50|a:streak_15)"])                  # 全是 beyond → 不行
    assert any("every option" in b for b in FC.check())
    with_titles(monkeypatch, ["any(a:pentas_10|a:pentas_25)"])                  # 同一条链 → 不行
    assert any("same achievement chain" in b for b in FC.check())


@pytest.mark.parametrize("cond", ["any(a:kills_100)", "any(a:a|a:b|a:c|a:d|a:e)", "any(any(a:x|a:y)|a:z)"])
def test_any_parse_errors(cond):
    with pytest.raises(ValueError):
        FC.parse(cond)


def test_any_req_row_picks_closest_option(cat):
    ctx = fame.AchCtx(cat, {"ach": {}, "counters": {"kills": 900, "pentas": 3}})
    row = fame.req_row("any(a:kills_1000|a:pentas_10)", ctx)
    assert row["kind"] == "any" and row["got"] is False and row["best"] == 0
    assert (row["have"], row["need"]) == (900, 1000) and len(row["options"]) == 2
    assert row["zh"].startswith("任一：")
    ctx = fame.AchCtx(cat, {"ach": {"pentas_10": {"t": 1}}, "counters": {"kills": 900, "pentas": 10}})
    row = fame.req_row("any(a:kills_1000|a:pentas_10)", ctx)
    assert row["got"] is True and row["best"] == 1


# ---------------------------------------------------------------- 老存档升级补记
def old_save(path, counters):
    data = {"v": 2, "games": [], "hidden": {}, "party": {}, "titles": {}, "detail": {},
            "players": {"me#1": {"me": True, "name": "me", "counters": counters, "ach": {"games_10": {"t": 1, "game": 1}},
                                 "hx": {}}}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def test_upgrade_backfills_first_tiers_once(tmp_path):
    path = str(tmp_path / "hall_of_fame.json")
    old_save(path, {"games": 12, "kills": 80, "wins": 6})
    h = HallOfFame(path)
    pend = h.std_pending()
    assert {"games_3", "kills_10", "wins_1"} <= set(pend)
    assert "games_10" not in pend                                                    # 已有的不重复
    assert all(h._me()["ach"][a]["game"] == 0 for a in pend)                         # 非对局解锁
    h.claim_std()
    assert h.std_pending() == []
    again = HallOfFame(path)
    assert again.std_pending() == [] and again.data["std"] == S.V


def test_fresh_install_has_nothing_to_backfill(tmp_path):
    h = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    assert h.std_pending() == []


def test_upgrade_waits_until_me_is_known(tmp_path):
    path = str(tmp_path / "hall_of_fame.json")
    old_save(path, {"games": 12, "kills": 80, "wins": 6})
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["players"]["me#1"]["me"] = False                                            # 还没认出本人
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    h = HallOfFame(path)
    assert h.std_pending() == [] and "std" not in h.data                             # 不提前标记
    h._save()                                                                        # 别处触发保存也不丢补记
    data["players"]["me#1"]["me"] = True
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    again = HallOfFame(path)
    assert {"games_3", "kills_10", "wins_1"} <= set(again.std_pending()) and again.data["std"] == S.V


def test_econ_rarity_switch():
    e = {"rarity": "prism", "rarity0": "silver"}
    assert A.econ_rarity(e) == "silver" and A.econ_rarity(e, "new") == "prism"
    old, new = A.tier_shares("old"), A.tier_shares("new")
    assert set(old) == {"personal", "team"} and all(abs(sum(v) - 1) < 1e-9 for v in (*old.values(), *new.values()))

