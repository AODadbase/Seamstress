"""WS3 配乐：默认歌（大厅 Spin The Wheel / 五杀 Pentakill 专辑）+ 老用户迁移、胜负歌放完整首、团战时刻默认隐藏。"""
import json
import os

import pytest

from seamstress import config as config_mod
from seamstress import library as library_mod
from seamstress import netease
from seamstress.detector import Moment
from seamstress.director import Director

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------- 默认歌（核对记录：gates/WS3.md）
def test_new_defaults_are_the_verified_entries():
    assert netease.PRESETS["lobby"] == ("song", "2684869167", "Spin The Wheel")
    kind, ids, _ = netease.PRESETS["pentakill"]
    assert kind == "albums" and ids.split(",") == ["2891046", "35889032", "178441727"]
    assert netease.single("albums", ids) == ("album", "2891046")        # 交给网易云客户端时只放第一张
    assert netease.single("song", "1") == ("song", "1")


def test_albums_tracks_concatenate(monkeypatch):
    calls = []

    class R:
        def __init__(self, aid):
            self.aid = aid

        def json(self):
            return {"album": {"songs": [{"id": int(self.aid) * 10 + i, "name": f"t{i}", "artists": [{"name": "Pentakill"}],
                                         "dt": 200000} for i in range(2)]}}

    import requests
    monkeypatch.setattr(requests, "get", lambda url, **kw: (calls.append(url), R(url.rsplit("/", 1)[1]))[1])
    netease._TRACKS.clear()
    out = netease.tracks_of("albums", "1,2,3")
    assert [t[0] for t in out] == ["10", "11", "20", "21", "30", "31"]
    assert [c.rsplit("/", 1)[1] for c in calls] == ["1", "2", "3"]


@pytest.fixture
def appdir(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    monkeypatch.setattr(netease, "tracks_of", lambda *a, **k: [])
    return tmp_path


def test_fresh_install_gets_new_defaults(appdir):
    lib = library_mod.Library()
    assert lib.scenes["lobby"] == {"type": "song", "ref": "2684869167"}
    pid = library_mod.preset_pid("2891046,35889032,178441727")
    assert lib.scenes["pentakill"] == {"type": "playlist", "ref": pid}
    p = lib.playlists[pid]
    assert p["kind"] == "preset" and p["netease_kind"] == "albums"
    assert lib.scene_fallback("pentakill") == ("albums", "2891046,35889032,178441727")
    assert json.load(open(appdir / "library.json"))["defaults_v"] == library_mod.DEFAULTS_V


def _old_library(appdir, scenes):
    data = {"songs": {"2065576853": {"id": "2065576853", "name": "Mortal Reminder", "artist": "", "dur": 0, "preset": True}},
            "playlists": {"preset-2472410487": {"id": "preset-2472410487", "name": "S1-S16", "kind": "preset",
                                                "netease_id": "2472410487", "songs": [], "synced_at": 0}},
            "scenes": scenes}
    (appdir / "library.json").write_text(json.dumps(data), encoding="utf-8")


def test_upgrade_replaces_only_untouched_old_defaults(appdir):
    _old_library(appdir, {"lobby": {"type": "playlist", "ref": "preset-2472410487"},
                          "pentakill": {"type": "song", "ref": "2065576853"}})
    lib = library_mod.Library()
    assert lib.scenes["lobby"] == {"type": "song", "ref": "2684869167"}
    assert lib.scenes["pentakill"]["ref"] == library_mod.preset_pid(netease.PRESETS["pentakill"][1])
    assert "preset-2472410487" in lib.playlists          # 旧预设歌单留在库里（用户可能别处在用）
    # 迁移只做一次：之后用户自己选回旧歌也不会再被改
    lib.set_scene("lobby", "playlist", "preset-2472410487")
    assert library_mod.Library().scenes["lobby"] == {"type": "playlist", "ref": "preset-2472410487"}


def test_upgrade_keeps_custom_choices(appdir):
    _old_library(appdir, {"lobby": {"type": "song", "ref": "2065576853"},          # 自己把大厅换成了别的
                          "pentakill": {"type": "", "ref": ""}})                    # 自己清空了五杀
    lib = library_mod.Library()
    assert lib.scenes["lobby"] == {"type": "song", "ref": "2065576853"}
    assert lib.scenes["pentakill"] == {"type": "", "ref": ""}


# ---------------------------------------------------------------- 胜负歌放完整首（规则 6）
class Eng:
    def __init__(self, clk):
        self.clk, self.played, self.current_id, self.started_at, self.busy = clk, [], None, 0.0, False

    def play(self, m, at_cut=False, deadline=None, drop_on_timeout=False, force=False):
        self.played.append(m.id)
        self.current_id = m.id
        self.started_at = self.clk()

    def stop_music(self, notify=False):
        self.current_id = None


def _director():
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    t = [1000.0]
    clk = lambda: t[0]          # noqa: E731
    eng = Eng(clk)
    return Director(cfg, eng, clock=clk), eng, cfg, t


@pytest.mark.parametrize("result", ["victory", "defeat"])
@pytest.mark.parametrize("path", [("Lobby",), ("Lobby", "Matchmaking"), ("Matchmaking",), ("Home", "Lobby", "Matchmaking")])
def test_result_song_survives_lobby_and_queue(result, path):
    d, eng, cfg, t = _director()
    d.phase, d.loaded = "InProgress", True
    d.tick()
    d.on_moment(Moment(result)); d.tick()
    assert eng.played[-1] == result
    d.on_phase("EndOfGame"); d.tick()
    for ph in path:
        t[0] += 400                      # 远超 min_play_seconds 也不切
        d.on_phase(ph); d.tick()
        assert eng.current_id == result, ph
    eng.current_id = None; d.tick()      # 放完了 → 接回当前阶段
    assert eng.played[-1] == {"Lobby": "lobby", "Matchmaking": "matchmaking", "Home": None}.get(path[-1], eng.played[-1])


@pytest.mark.parametrize("wait", [1, 30, 300])
def test_result_song_waits_in_champ_select(wait):
    """2.4.2：进入选人也不立刻切胜负歌——放完（resume_moment 接 BP），最多等 phase_cut_max_wait 后在小节开头切。"""
    d, eng, cfg, t = _director()
    d.phase, d.loaded = "InProgress", True
    d.on_moment(Moment("victory")); d.tick()
    d.on_phase("EndOfGame"); d.on_phase("Lobby"); d.tick()
    t[0] += wait                                     # 在大厅待多久都不算（胜负歌回大厅不限时）
    d.on_phase("ChampSelect"); d.tick()
    assert eng.current_id == "victory"
    t[0] += cfg.general["phase_cut_max_wait"] - 1; d.tick()
    assert eng.current_id == "victory"
    t[0] += 2; d.tick()
    assert eng.played[-1] == "champ_select"          # 选人里等满上限：切


# ---------------------------------------------------------------- 团战时刻默认隐藏
HIDE = ("solo_kill", "double_kill", "triple_kill", "quadra_kill")


def test_fight_moments_hidden_by_default():
    g = dict(config_mod.DEFAULT_GENERAL)
    assert config_mod.HIDEABLE_MOMENTS == HIDE
    for mid in HIDE:
        assert g["show_" + mid] is False and not config_mod.moment_shown(g, mid)
    for mid in ("pentakill", "ally_wipe", "enemy_wipe", "last_alive", "lobby"):
        assert config_mod.moment_shown(g, mid)


def test_hidden_moment_does_not_fire_until_shown():
    d, eng, cfg, t = _director()
    cfg.general.update({f"show_{m}": False for m in HIDE})
    d.on_moment(Moment("double_kill", "ally", is_self=True))
    assert d.event is None
    cfg.general["show_double_kill"] = True
    d.on_moment(Moment("double_kill", "ally", is_self=True))
    assert d.event and d.event[0] == "double_kill"


class _Lib:
    def __init__(self, scenes, player="netease"):
        self.scenes, self.player = scenes, player


def test_migrate_fight_keeps_custom(appdir):
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    cfg.general["fight_v"] = 0
    pre = {m: {"type": "song", "ref": netease.PRESETS[m][1]} for m in HIDE}
    pre["triple_kill"] = {"type": "playlist", "ref": "custom-1"}            # 自己换过歌
    pre["quadra_kill"] = {"type": "", "ref": ""}                            # 清空了 = 没歌，也隐藏
    out = config_mod.migrate_fight(cfg, _Lib(pre))
    assert out == {"fight_v": 1, "show_solo_kill": False, "show_double_kill": False,
                   "show_triple_kill": True, "show_quadra_kill": False}
    assert config_mod.migrate_fight(cfg, _Lib(pre)) == {}                   # 只做一次
    saved = json.load(open(appdir / "settings.json"))["general"]
    assert saved["show_triple_kill"] is True and saved["fight_v"] == 1


def test_migrate_fight_other_player(appdir):
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    cfg.general["fight_v"] = 0
    out = config_mod.migrate_fight(cfg, _Lib({"solo_kill": {"type": "song", "ref": "spotify:track:x"}}, "spotify"))
    assert out["show_solo_kill"] is True and out["show_double_kill"] is False
