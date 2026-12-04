"""M0 / P0：riot.py 的一次性键名日志（只记键名、不记值、每个来源一次）。"""
import logging

from seamstress import riot


def _reset():
    riot._keys_logged.clear()


def test_eog_keys_logged_once_without_values(caplog):
    _reset()
    eog = {"teams": [{"players": [
        {"puuid": "SECRET-PUUID-123", "summonerName": "George", "selectedPosition": "MIDDLE",
         "stats": {"CHAMPIONS_KILLED": 12, "TOTAL_TIME_SPENT_DEAD": 99}},
        {"puuid": "OTHER", "summonerName": "Sona酱", "teamPosition": "UTILITY", "stats": {"ASSISTS": 20}},
    ]}]}
    with caplog.at_level(logging.INFO, logger="seamstress.riot"):
        riot.log_eog_keys(eog)
        riot.log_eog_keys(eog)          # 第二次不再记
    lines = [r.getMessage() for r in caplog.records if "[keys]" in r.getMessage()]
    assert len(lines) == 2
    text = "\n".join(lines)
    assert "eog.player: puuid, selectedPosition, stats, summonerName, teamPosition" in text
    assert "eog.player.stats: ASSISTS, CHAMPIONS_KILLED, TOTAL_TIME_SPENT_DEAD" in text
    for value in ("SECRET-PUUID-123", "George", "Sona酱", "MIDDLE", "UTILITY", "99"):
        assert value not in text


def test_gameflow_keys_once_and_empty_skipped(caplog):
    _reset()
    with caplog.at_level(logging.INFO, logger="seamstress.riot"):
        assert riot.log_keys_once("gameflow.session.gameData", None) is False
        assert riot.log_keys_once("gameflow.session.gameData", {}) is False
        assert riot.log_keys_once("gameflow.session.gameData", {"gameId": 7302948811, "queue": {"id": 420}})
        assert riot.log_keys_once("gameflow.session.gameData", {"gameId": 1}) is False
    lines = [r.getMessage() for r in caplog.records if "[keys]" in r.getMessage()]
    assert lines == ["[keys] gameflow.session.gameData: gameId, queue"]
