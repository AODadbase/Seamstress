"""2.0.3 WS4 复核：称号 / 成就名跨系统唯一、隐藏成就名不出现在可见文案里、英文 n = 1 不用复数。

系统 = 名人堂（fame_catalog）、赛后播报（broadcast）、队内称号（titles.TITLES）、隐藏称号（titles.HIDDEN）、
组排称号（titles.PARTY）、成就（achgen 全目录，含隐藏与英雄专属）。名字按去首尾空白、不区分大小写比较；
同一成就族的分档（同 family）可以同名，其余一律不许撞名。有意共用的名字只能写进 ALLOW（目前为空）。
"""
import re
from collections import defaultdict

import pytest

from seamstress import achgen as A
from seamstress import broadcast as B
from seamstress import fame_catalog as F
from seamstress import titles as T

ALLOW: set = set()        # 有意跨系统共用的名字（小写）；加之前先在 style-guide.md 写明理由


@pytest.fixture(scope="module")
def catalog():
    return A.build(A.synthetic_champs(170)).entries


def _owners(catalog) -> list:
    """(owner, zh, en)：owner 相同的条目视为同一个名字的合法重复（同族分档）。"""
    rows = [(("fame", t[0]), t[1], t[2]) for t in F.TITLES]
    rows += [(("broadcast", t.id), t.zh, t.en) for t in B.TITLES]
    rows += [(("team", t[0]), t[2], t[3]) for t in T.TITLES]
    rows += [(("hidden_title", t[0]), t[2], t[3]) for t in T.HIDDEN]
    rows += [(("party", t[0]), t[2], t[3]) for t in T.PARTY]
    rows += [(("ach", e["family"]), e["zh"], e["en"]) for e in catalog]
    return rows


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_names_unique_across_systems(catalog, lang):
    by = defaultdict(set)
    for owner, zh, en in _owners(catalog):
        by[(zh if lang == "zh" else en).strip().lower()].add(owner)
    bad = {k: sorted(v) for k, v in by.items() if len(v) > 1 and k not in ALLOW}
    assert not bad, f"{lang} name collisions: {bad}"


def test_allowlist_is_justified():
    assert ALLOW == set()


def test_fame_titles_do_not_reuse_tier_names():
    tiers = {"白银", "黄金", "棱彩", "silver", "gold", "prismatic", "prism"}
    assert not [t[0] for t in F.TITLES if t[1].lower() in tiers or t[2].lower() in tiers]


def _hidden_names(catalog) -> list:
    """隐藏成就的名字（英雄彩蛋是「Ahri·不屈」这样的全名，另见 test_champion_egg_suffix_is_not_a_title_name）。"""
    return sorted({(e["id"].partition("@")[0], n) for e in catalog if A.is_hidden(e["id"]) for n in (e["zh"], e["en"])})


def _visible_strings(catalog) -> list:
    out = []
    for e in catalog:
        if not A.is_hidden(e["id"]):
            out += [(e["id"], e[k]) for k in ("zh", "en", "dzh", "den")]
    out += [(t[0], s) for t in F.TITLES for s in t[1:3]]
    out += [(t.id, s) for t in B.TITLES for s in (t.zh, t.en, t.dzh, t.den)]
    out += [(t[0], s) for t in T.TITLES + T.HIDDEN + T.PARTY for s in t[2:6]]
    return out


def _leaks(hidden, visible) -> list:
    bad = []
    for hid, n in hidden:
        pat = re.compile(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])" if n.isascii() else re.escape(n), re.I)
        bad += [(hid, n, sid, s) for sid, s in visible if isinstance(s, str) and pat.search(s)]
    return bad


def test_no_visible_name_or_description_contains_a_hidden_achievement_name(catalog):
    assert _leaks(_hidden_names(catalog), _visible_strings(catalog)) == []


def test_no_ui_string_contains_a_hidden_achievement_name(catalog):
    U = pytest.importorskip("i18n_util")
    if not U.NODE:
        pytest.skip("node not installed")
    values = U.load_values()
    visible = [(f"{lang}.{k}", v) for lang, d in values.items() for k, v in d.items()]
    assert _leaks(_hidden_names(catalog), visible) == []


def test_champion_egg_suffix_is_not_a_title_name(catalog):
    """彩蛋后缀（不屈 / Unbowed …）是普通词，可以出现在句子里，但不能单独当别的称号 / 成就名。"""
    eggs = {re.split(r"·|: ", e[k], maxsplit=1)[-1].lower() for e in catalog if e["cid"] and A.is_hidden(e["id"]) for k in ("zh", "en")}
    names = {n.strip().lower(): o for o, zh, en in _owners(catalog) if o[0] != "ach" or not o[1].startswith("cs_secret") for n in (zh, en)}
    assert not {n: names[n] for n in eggs if n in names}


def test_leak_check_catches_an_injected_name(catalog):
    hid = _hidden_names(catalog)
    name = dict(hid)["hx_elder_heist"]
    assert _leaks(hid, [("bc", f"{name} in the broadcast")])


PLURAL_AFTER_ONE = re.compile(r"(?<![\d.,])\b1 (?:[A-Za-z:+-]+ ){0,3}?(?:times|[A-Za-z]+s)\b")


def test_english_descriptions_use_singular_for_one(catalog):
    bad = [(e["id"], e["den"]) for e in catalog if PLURAL_AFTER_ONE.search(e["den"])]
    assert not bad, bad
    assert all(PLURAL_AFTER_ONE.search(k.format(n=1)) for k in T.EN_ONE)      # 规则本身能抓住旧句
    assert T.en_count("Steal Baron {n} times", 1) == "Steal Baron once"
    assert T.en_count("Steal Baron {n} times", 3) == "Steal Baron 3 times"
    assert T.en_count("Kill Baron {n} times", 10_000) == "Kill Baron 10,000 times"
