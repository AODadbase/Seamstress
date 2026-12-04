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


def test_champselect_gameid_yes_no_logged_once(caplog):
    """G 风险 1：第一次进选人时记"gameId 是否非 0"（是 / 否），只记一次，不写 gameId 本身。"""
    _reset()
    with caplog.at_level(logging.INFO, logger="seamstress.riot"):
        assert riot.log_gameid_once({"gameData": {"gameId": 7302948811}}, {"gameId": 0})
        assert not riot.log_gameid_once({"gameData": {"gameId": 1}}, {"gameId": 5})
    lines = [r.getMessage() for r in caplog.records if "[keys]" in r.getMessage()]
    assert lines == ["[keys] champselect.gameId>0: gameflow=yes, champ_select=no"]
    assert "7302948811" not in "\n".join(lines)
    _reset()
    with caplog.at_level(logging.INFO, logger="seamstress.riot"):
        caplog.clear()
        riot.log_gameid_once(None, {"gameId": 12})                 # 接口读不到 / 键缺失 → no
        riot.log_gameid_once(None, None)
    lines = [r.getMessage() for r in caplog.records if "[keys]" in r.getMessage()]
    assert lines == ["[keys] champselect.gameId>0: gameflow=no, champ_select=yes"]


def test_watcher_logs_gameid_on_first_champselect(caplog):
    """Watcher 第一次进 ChampSelect 时读 gameflow + champ-select 会话各一次；之后不再读。"""
    import types
    _reset()

    class Lcu:
        base = "x"

        def __init__(self):
            self.calls, self.phase_v = [], "ChampSelect"

        def phase(self):
            return self.phase_v

        def get(self, path):
            self.calls.append(path)
            if path == "/lol-gameflow/v1/session":
                return {"gameData": {"gameId": 0, "queue": {}}}
            if path == "/lol-champ-select/v1/session":
                return {"gameId": 99, "myTeam": []}
            if path == "/lol-lobby/v2/lobby":
                return {"members": []}
            raise KeyError(path)

    cfg = types.SimpleNamespace(general={"league_path": "", "mute_game_music": False})
    w = riot.Watcher(cfg, on_phase=lambda p: None, on_moment=lambda m: None, on_status=lambda s: None)
    w.lcu = Lcu()
    with caplog.at_level(logging.INFO, logger="seamstress.riot"):
        w._poll_phase()
        w.lcu.phase_v = "Lobby"
        w._poll_phase()
        w.lcu.phase_v = "ChampSelect"
        w._poll_phase()
    assert w.lcu.calls.count("/lol-champ-select/v1/session") == 1
    lines = [r.getMessage() for r in caplog.records if "gameId>0" in r.getMessage()]
    assert lines == ["[keys] champselect.gameId>0: gameflow=no, champ_select=yes"]
