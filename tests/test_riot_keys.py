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
    # P6：选人阶段每 3 秒另读一次选人会话采集位置（E.3），所以这里只断言 gameId 日志只打一次、gameflow 只读一次
    assert w.lcu.calls.count("/lol-gameflow/v1/session") == 1
    lines = [r.getMessage() for r in caplog.records if "gameId>0" in r.getMessage()]
    assert lines == ["[keys] champselect.gameId>0: gameflow=no, champ_select=yes"]


# ---------------------------------------------------------------- P6：选人 / 对局中的位置采集（E.3，gate P1 ①）
def test_champ_select_positions_and_spells():
    cs = {"myTeam": [{"puuid": "pu-a", "assignedPosition": "middle", "spell1Id": 4, "spell2Id": 14},
                     {"puuid": "pu-b", "assignedPosition": "", "position": "SUP", "spell1Id": 4, "spell2Id": 7},
                     {"puuid": "pu-c", "assignedPosition": ""},
                     {"assignedPosition": "TOP"}]}
    pos, sp = riot.champ_select_positions(cs)
    assert pos == {"pu-a": "MIDDLE", "pu-b": "UTILITY"} and sp == {"pu-a": [4, 14], "pu-b": [4, 7]}
    # 之后拿不到的人不覆盖已有值
    pos2, _ = riot.champ_select_positions({"myTeam": [{"puuid": "pu-a", "assignedPosition": ""}]}, pos, sp)
    assert pos2["pu-a"] == "MIDDLE"
    assert riot.champ_select_positions(None) == ({}, {})


def test_live_positions_keyed_by_riot_id():
    pl = [{"riotIdGameName": "Ann", "riotIdTagLine": "CN1", "position": "JUNGLE"},
          {"riotId": "Bob#X", "position": "BOTTOM"}, {"riotIdGameName": "Cat", "position": "NONE"}, "junk"]
    assert riot.live_positions(pl) == {"ann#cn1": "JUNGLE", "bob#x": "BOTTOM"}


def test_watcher_collects_and_passes_positions_to_postgame():
    import types
    _reset()

    class Lcu:
        base = "x"

        def __init__(self):
            self.phase_v = "ChampSelect"

        def phase(self):
            return self.phase_v

        def get(self, path):
            if path == "/lol-champ-select/v1/session":
                return {"gameId": 0, "myTeam": [{"puuid": "pu-me", "assignedPosition": "UTILITY", "spell1Id": 4,
                                                 "spell2Id": 3}]}
            if path == "/lol-end-of-game/v1/eog-stats-block":
                return {"gameMode": "CHERRY", "teams": [{"players": [{"puuid": "pu-me", "playerSubteamId": 2}]}]}
            if path == "/lol-gameflow/v1/session":
                return {"gameData": {"gameId": 0, "queue": {}}}
            return {}

    got = {}
    cfg = types.SimpleNamespace(general={"league_path": "", "mute_game_music": False})
    w = riot.Watcher(cfg, on_phase=lambda p: None, on_moment=lambda m: None, on_status=lambda s: None,
                     on_postgame=lambda data, names, live: got.update(live))
    w.lcu = Lcu()
    w._poll_phase()
    assert w.cs_positions == {"pu-me": "UTILITY"} and w.cs_spells == {"pu-me": [4, 3]}
    w._cache_live_positions([{"riotIdGameName": "Me", "riotIdTagLine": "T", "position": "SUPPORT"}])
    w._cache_live_positions([{"riotIdGameName": "Me", "riotIdTagLine": "T", "position": "TOP"}])   # 30 秒内不重复
    assert w.live_positions == {"me#t": "UTILITY"}
    w._fetch_postgame()
    assert got["positions"] == {"cs": {"pu-me": "UTILITY"}, "live": {"me#t": "UTILITY"}}
    assert got["spells"] == {"pu-me": [4, 3]}
    assert "eog.cherry.player" in riot._keys_logged                  # 斗魂小队键名探针
