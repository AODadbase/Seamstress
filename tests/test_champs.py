"""B.14.0 / B.14.4：英雄目录、缓存、覆盖表、闪现格、@名字 → @cid 迁移。"""
import json
import os

import pytest

from seamstress import champs

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "champion_summary.json")


def summary():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


class FakeLcu:
    def __init__(self, rows=None, fail=False):
        self.rows, self.fail, self.calls = rows, fail, []

    def get(self, path):
        self.calls.append(path)
        if self.fail:
            raise ConnectionError("LCU 未连接")
        return self.rows


def test_fixture_only_ids_aliases_names_roles():
    rows = summary()
    assert all(set(r) == {"id", "alias", "name", "roles"} for r in rows)        # 不含任何图片字段
    assert any(r["id"] <= 0 for r in rows)


def test_load_170_from_lcu_and_skip_nonpositive(tmp_path):
    lcu = FakeLcu(summary())
    cat = champs.load(lcu, str(tmp_path / "champions.json"), now=1733300000)
    assert len(cat) == 170 and cat.source == "lcu" and lcu.calls == [champs.SUMMARY_PATH]
    assert -1 not in cat.by_id and min(cat.ids()) > 0
    assert cat.name(887) == "Gwen" and cat.tags(887) == ["fighter", "assassin"] and cat.primary(145) == "marksman"
    assert cat.cid_of("Gwen") == 887 and cat.cid_of("Kaisa") == 145 and cat.cid_of("nobody") == 0


def test_empty_roles_default_fighter():
    cat = champs.Catalog([{"id": 9001, "alias": "Newbie", "name": "新英雄", "roles": []},
                          {"id": 9002, "alias": "Odd", "name": "Odd", "roles": ["Weird", "MAGE"]}])
    assert cat.primary(9001) == "fighter" and cat.tags(9001) == []
    assert cat.tags(9002) == ["mage"]                         # 未知标签丢掉，大小写归一
    assert cat.primary(424242) == "fighter" and cat.name(424242) == "#424242"


def test_cache_written_then_used_when_lcu_down(tmp_path):
    path = str(tmp_path / "champions.json")
    champs.load(FakeLcu(summary()), path, now=111)
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    assert d["v"] == 1 and d["t"] == 111 and len(d["champs"]) == 170
    cat = champs.load(FakeLcu(fail=True), path)
    assert cat.source == "cache" and len(cat) == 170 and cat.t == 111
    cat = champs.load(FakeLcu(rows=[]), path)                  # LCU 返回空也用缓存
    assert cat.source == "cache"


def test_never_connected_is_empty(tmp_path):
    cat = champs.load(FakeLcu(fail=True), str(tmp_path / "none.json"))
    assert len(cat) == 0 and cat.source == "none" and cat.all_instance_ids() == []
    (tmp_path / "bad.json").write_text("{oops", encoding="utf-8")
    assert len(champs.load(None, str(tmp_path / "bad.json"))) == 0


def test_new_champion_adds_24():
    rows = summary()
    base = champs.Catalog(rows)
    more = champs.Catalog(rows + [{"id": 804, "alias": "Yunara", "name": "Yunara", "roles": ["marksman"]}])
    assert len(more) == 171 and champs.PER_CHAMP == 24
    assert len(base.all_instance_ids()) == 170 * 24 and len(more.all_instance_ids()) == 171 * 24
    new = set(more.all_instance_ids()) - set(base.all_instance_ids())
    assert len(new) == 24 and all(i.endswith("@804") for i in new)
    assert len(set(more.all_instance_ids())) == 171 * 24


def test_generic_ids_keep_2_0_1_bases():
    from seamstress import titles
    old = {a[0] for a in titles.ACHIEVEMENTS if a[6]}             # 2.0.1 的 8 个 per_champ 基础 id
    assert old <= set(champs.GENERIC_IDS) and len(champs.GENERIC_IDS) == 21
    assert len(set(champs.GENERIC_IDS + champs.SPECIAL_IDS)) == 24


def test_overrides_33_in_fixture_and_valid():
    aliases = {r["alias"] for r in summary()}
    assert len(champs.OVERRIDES) == 33
    for alias, o in champs.OVERRIDES.items():
        assert alias in aliases, alias
        assert o["slot"] in champs.SLOTS and isinstance(o["need"], int) and o["need"] > 0, alias
        assert o["zh"] and o["en"], alias
        if "secret" in o:
            assert o["secret"]["rule"], alias
    assert champs.OVERRIDES["Yone"]["slot"] == "Q" and champs.OVERRIDES["Yone"]["need"] == 5000
    assert champs.OVERRIDES["Yone"]["flash"] == 300
    assert [a for a, o in champs.OVERRIDES.items() if "flash" in o] == ["Yone"]
    assert champs.OVERRIDES["Kaisa"]["slot"] == "W" and champs.OVERRIDES["Kaisa"]["need"] == 1000


def test_signature_default_and_override():
    cat = champs.Catalog(summary())
    assert cat.signature(cat.cid_of("Olaf")) == champs.SIG_DEFAULT              # 默认 R 300
    yone = cat.signature(cat.cid_of("Yone"))
    assert (yone["slot"], yone["need"], yone["flash"], yone["en"]) == ("Q", 5000, 300, "Q-Flash Devotee")


@pytest.mark.parametrize("obj,want", [({"spell1Id": 4, "spell2Id": 14}, 1), ({"spell1Id": 11, "spell2Id": 4}, 2),
                                      ({"spell1Id": 11, "spell2Id": 14}, 0), ({}, 0), (None, 0),
                                      ({"spell1Id": "4"}, 0), ({"spell1Id": True}, 0)])
def test_flash_slot(obj, want):
    assert champs.flash_slot(obj) == want


def test_migrate_at_name_to_cid():
    ach = {"champ_games@Aatrox": {"t": 5, "first": {"t": 5, "game": 1}},
           "champ_pentas@格温": {"t": 9, "first": {"t": 9, "game": 2}},
           "champ_wins@Unknown": {"t": 3},
           "champ_kills@266": {"t": 1},
           "games_10": {"t": 2}}
    out, moved = champs.migrate_ach_ids(ach, {"Aatrox": 266, "格温": 887})
    assert moved == 2
    assert out["champ_games@266"] == ach["champ_games@Aatrox"]            # got / first 不变
    assert out["champ_pentas@887"]["first"] == {"t": 9, "game": 2}
    assert "champ_wins@Unknown" in out and "champ_kills@266" in out and "games_10" in out    # 找不到 cid 保留原样
    assert not any(k.endswith("@Aatrox") or k.endswith("@格温") for k in out)
    # 撞键时保留更早的那条
    out2, _ = champs.migrate_ach_ids({"champ_games@266": {"t": 50}, "champ_games@Aatrox": {"t": 5}}, {"Aatrox": 266})
    assert out2 == {"champ_games@266": {"t": 5}}


@pytest.mark.parametrize("items,want", [
    # 撞键时保留 t 更小的那条：两种输入顺序结果相同（gate P1 条件 3）
    ([("champ_games@Aatrox", {"t": 50}), ("champ_games@266", {"t": 5})], {"t": 5}),
    ([("champ_games@266", {"t": 5}), ("champ_games@Aatrox", {"t": 50})], {"t": 5}),
    ([("champ_games@Aatrox", {"t": 5}), ("champ_games@266", {"t": 50})], {"t": 5}),
    ([("champ_games@266", {"t": 50}), ("champ_games@Aatrox", {"t": 5})], {"t": 5}),
    # t 相同时保留原来就是 @cid 的那条
    ([("champ_games@Aatrox", {"t": 7, "src": "name"}), ("champ_games@266", {"t": 7, "src": "cid"})], {"t": 7, "src": "cid"}),
    ([("champ_games@266", {"t": 7, "src": "cid"}), ("champ_games@Aatrox", {"t": 7, "src": "name"})], {"t": 7, "src": "cid"}),
])
def test_migrate_collision_order_independent(items, want):
    out, moved = champs.migrate_ach_ids(dict(items), {"Aatrox": 266})
    assert out == {"champ_games@266": want} and moved == 1


def test_champ_counters_15():
    assert len(champs.CHAMP_COUNTERS) == 15 and len(set(champs.CHAMP_COUNTERS)) == 15
