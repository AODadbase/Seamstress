"""E.3 v2：positions.pick —— 候选键 × 别名、嵌套、lane+role、全缺、探针日志只记一次且不含名字 / puuid。"""
import logging

import pytest

from seamstress.postgame import positions

ALIASES = {"TOP": "TOP", "TOPLANE": "TOP", "JUNGLE": "JUNGLE", "JUNGLER": "JUNGLE", "JG": "JUNGLE",
           "MID": "MIDDLE", "MIDDLE": "MIDDLE", "MIDLANE": "MIDDLE", "BOT": "BOTTOM", "BOTTOM": "BOTTOM", "ADC": "BOTTOM",
           "CARRY": "BOTTOM", "DUO_CARRY": "BOTTOM", "SUPPORT": "UTILITY", "UTILITY": "UTILITY", "SUP": "UTILITY",
           "DUO_SUPPORT": "UTILITY"}


@pytest.fixture(autouse=True)
def _fresh_probe():
    positions.probed.clear()
    yield
    positions.probed.clear()


def test_every_candidate_key_and_alias():
    for source, keys in positions.KEYS.items():
        for k in keys:
            for raw, want in ALIASES.items():
                assert positions.pick({k: raw}, source) == want, (source, k, raw)
                assert positions.pick({k.upper(): raw.lower()}, source) == want, (source, k, raw)   # 大小写不敏感


def test_key_order_and_invalid_values_fall_through():
    o = {"detectedTeamPosition": "NONE", "selectedPosition": "", "teamPosition": "INVALID", "individualPosition": "JG",
         "position": "TOP"}
    assert positions.pick(o, "eog") == "JUNGLE"
    assert positions.pick({"position": "TOP", "assignedPosition": "MID"}, "champ_select") == "MIDDLE"
    assert positions.pick({"position": "FILL", "selectedPosition": "ADC"}, "champ_select") == "BOTTOM"
    assert positions.pick({"teamPosition": 3, "position": "SUP"}, "eog") == "UTILITY"     # 非字符串当无效


def test_nested_stats_and_player():
    assert positions.pick({"stats": {"TEAMPOSITION": "MIDDLE"}}, "eog") == "MIDDLE"
    assert positions.pick({"player": {"selectedPosition": "SUPPORT"}}, "eog") == "UTILITY"
    assert positions.pick({"teamPosition": "TOP", "stats": {"teamPosition": "BOTTOM"}}, "eog") == "TOP"  # 顶层优先
    assert positions.pick({"stats": {"x": {"teamPosition": "TOP"}}}, "eog") == ""                    # 只认一层


def test_lane_role_combo_role_first():
    assert positions.pick({"lane": "BOTTOM", "role": "DUO_SUPPORT"}, "eog") == "UTILITY"
    assert positions.pick({"lane": "BOTTOM", "role": "DUO_CARRY"}, "eog") == "BOTTOM"
    assert positions.pick({"lane": "BOTTOM", "role": "DUO"}, "eog") == "BOTTOM"        # role 无效再看 lane
    assert positions.pick({"lane": "MIDDLE", "role": "SOLO"}, "eog") == "MIDDLE"
    assert positions.pick({"role": "SUPPORT"}, "eog") == "UTILITY"


def test_all_missing_returns_empty():
    for o in ({}, None, [], "TOP", {"championId": 1}, {"position": "NONE"}, {"lane": "NONE", "role": "NONE"}):
        assert positions.pick(o, "eog") == ""
    assert positions.chain({}, "", "") == ""


def test_chain_fallback_order():
    assert positions.chain({"teamPosition": "TOP"}, "MIDDLE", "BOTTOM") == "TOP"
    assert positions.chain({"teamPosition": ""}, "MIDDLE", "BOTTOM") == "MIDDLE"
    assert positions.chain({}, "", "SUPPORT") == "UTILITY"
    assert positions.chain({}, "INVALID", "NONE") == ""


def test_probe_logged_once_per_source_without_names(caplog):
    obj = {"riotIdGameName": "GEORGE", "puuid": "SECRET-PUUID-1", "summonerName": "SONA", "teamPosition": "MIDDLE",
           "stats": {"LANE": "MID", "CHAMPIONS_KILLED": 3}}
    with caplog.at_level(logging.INFO, logger="seamstress.postgame"):
        for _ in range(3):
            positions.pick(obj, "eog")
        positions.pick({"assignedPosition": "TOP"}, "champ_select")
        positions.pick({"position": "JUNGLE"}, "liveclient")
        positions.pick({"position": "JUNGLE"}, "liveclient")
    lines = [r.getMessage() for r in caplog.records if "位置探针" in r.getMessage()]
    assert len(lines) == 3
    eog_line = next(l for l in lines if "[eog]" in l)
    assert "teamPosition" in eog_line and "MIDDLE" in eog_line and "stats.LANE" in eog_line
    for secret in ("GEORGE", "SONA", "SECRET-PUUID-1"):
        assert secret not in "\n".join(lines)
    assert set(positions.probed) == {"eog", "champ_select", "liveclient"}
