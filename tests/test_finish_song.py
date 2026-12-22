"""2.4.2「歌尽量放完」（George 2026-12-22）：换场景时先让当前这首放完；只有团灭 / 五杀 / 胜负立刻打断。"""
import os
import time

import pytest

from seamstress import config as config_mod
from seamstress.detector import Moment
from seamstress.director import MINOR_QUEUE_SECS, Director

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Eng:
    """假音频引擎：记下导演的每次请求；continues 默认 False（新场景里没有正在放的这首）。"""

    def __init__(self, clk):
        self.clk, self.calls, self.current_id, self.started_at, self.busy = clk, [], None, 0.0, False
        self.same = set()
        self.paused = False

    @property
    def played(self):
        return [c[0] for c in self.calls]

    def play(self, m, at_cut=False, deadline=None, drop_on_timeout=False, force=False):
        self.calls.append((m.id, at_cut, deadline))
        self.current_id = m.id
        self.started_at = self.clk()

    def continues(self, m):
        return m.id in self.same

    def stop_music(self, notify=False):
        self.current_id = None

    def jump(self, mid, sid):
        self.calls.append(("jump:" + sid, False, None))

    def pause_music(self):
        self.paused = True

    def resume_music(self):
        self.paused = False

    def song_ends(self, d):
        """当前这首放完了：模拟音频线程 —— 阶段歌问 handoff_moment，事件 / 胜负歌问 resume_moment。"""
        cur = self.current_id
        m = d.cfg.moments[cur]
        nxt = d.handoff_moment(cur) if m.phase else d.resume_moment()
        if nxt is not None and nxt.id != cur:
            self.calls.append((nxt.id, False, None))
            self.current_id = nxt.id
            self.started_at = self.clk()
        elif not m.phase:
            self.current_id = None
        return nxt


@pytest.fixture
def dj():
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    t = [1000.0]
    clk = lambda: t[0]          # noqa: E731
    eng = Eng(clk)
    d = Director(cfg, eng, clock=clk)
    return d, eng, cfg, t


def step(d, t, secs, phase=None):
    t[0] += secs
    if phase:
        d.on_phase(phase)
    d.tick()


def test_default_wait_is_180():
    assert config_mod.DEFAULT_GENERAL["phase_cut_max_wait"] == 180
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    assert cfg.general["phase_cut_max_wait"] == 180


def test_quick_queue_is_skipped_and_lobby_song_finishes(dj):
    """George 的例子：大厅 → 匹配 10 秒 → BP。匹配歌一次都不放，大厅这首放完直接接 BP。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    assert eng.played == ["lobby"]
    step(d, t, 60, "Matchmaking")
    assert eng.current_id == "lobby"
    step(d, t, 10, "ChampSelect")
    for _ in range(20):
        step(d, t, 2)
    assert eng.played == ["lobby"]                   # 还在放大厅那首
    assert eng.song_ends(d).id == "champ_select"
    assert eng.played == ["lobby", "champ_select"]
    assert "matchmaking" not in eng.played


def test_phase_song_keeps_playing_when_phase_unchanged(dj):
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    assert eng.song_ends(d) is None                  # 阶段没变：接同场景下一首（引擎自己挑）
    assert eng.current_id == "lobby"


def test_cap_cuts_at_bar_start(dj):
    """不知道这首什么时候结束（网易云整张歌单 / 拿不到时长）：等满 phase_cut_max_wait 就在小节开头切。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    step(d, t, 5, "Matchmaking")
    step(d, t, 179)
    assert eng.current_id == "lobby"
    step(d, t, 1.5)
    mid, at_cut, deadline = eng.calls[-1]
    assert mid == "matchmaking" and at_cut and deadline is not None and 0 < deadline - t[0] <= 4.0


def test_cap_counts_from_first_phase_change(dj):
    """目标场景中途又变（匹配 → BP）：上限不重新计时。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    step(d, t, 1, "Matchmaking")
    step(d, t, 100, "ChampSelect")
    step(d, t, 81)
    assert eng.played[-1] == "champ_select"


def test_user_cap_respected(dj):
    d, eng, cfg, t = dj
    cfg.general["phase_cut_max_wait"] = 15
    step(d, t, 0, "Lobby")
    step(d, t, 1, "Matchmaking")
    step(d, t, 14)
    assert eng.current_id == "lobby"
    step(d, t, 1)
    assert eng.current_id == "matchmaking"


def test_same_song_in_new_scene_switches_right_away(dj):
    """新场景里也有正在放的这首：马上换场景（歌接着放，不打断）。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    eng.same.add("matchmaking")
    step(d, t, 3, "Matchmaking")
    assert eng.played[-1] == "matchmaking"


def test_nothing_playing_starts_right_away(dj):
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    eng.current_id = None                            # 放完了也没下一首 / 被别处停掉
    step(d, t, 1, "Matchmaking")
    assert eng.played[-1] == "matchmaking"


def test_client_closed_stops_right_away(dj):
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    step(d, t, 1, "None")
    assert eng.current_id is None


def _in_game(d, t):
    d.on_phase("InProgress")
    d.on_loaded(True)
    step(d, t, 0)
    assert d.engine.played == ["rift"]


def test_entering_rift_waits_for_bp_song(dj):
    d, eng, cfg, t = dj
    step(d, t, 0, "ChampSelect")
    step(d, t, 60, "InProgress")
    d.on_loaded(True)
    step(d, t, 30)
    assert eng.current_id == "champ_select"
    assert eng.song_ends(d).id == "rift"


@pytest.mark.parametrize("mid,team", [("pentakill", "ally"), ("ally_wipe", "ally"), ("enemy_wipe", "enemy")])
def test_major_events_cut_in(dj, mid, team):
    d, eng, cfg, t = dj
    _in_game(d, t)
    assert eng.current_id == "rift"
    d.on_moment(Moment(mid, team, is_self=True, involved=True)); step(d, t, 0.2)
    assert eng.calls[-1][0] == mid and eng.calls[-1][1]     # 大事件：小节开头切（最多 1.5 秒）


@pytest.mark.parametrize("result", ["victory", "defeat"])
def test_result_cuts_in_and_drops_queued_events(dj, result):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 0.2)
    assert d.event is not None
    d.on_moment(Moment(result)); step(d, t, 0.2)
    assert eng.played[-1] == result and d.event is None


@pytest.mark.parametrize("mid", ["first_blood", "dragon", "baron"])
def test_minor_event_waits_for_song_end(dj, mid):
    """一血 / 小龙 / 大龙不打断峡谷这首，排到这首放完再放，60 秒内有效。"""
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment(mid, "ally", is_self=True, involved=True)); step(d, t, 0.2)
    for _ in range(10):
        step(d, t, 3)
    assert eng.current_id == "rift"
    assert eng.song_ends(d).id == mid                # 这首放完：接排队的事件
    assert d.event is None
    nxt = eng.song_ends(d)                           # 事件歌放完：回峡谷
    assert nxt.id == "rift"


def test_minor_event_expires_after_60s(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 0.2)
    step(d, t, MINOR_QUEUE_SECS + 1)
    assert d.event is None
    assert eng.song_ends(d) is None                  # 过期了：峡谷接下一首


def test_minor_event_queue_keeps_newest(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 5)
    d.on_moment(Moment("voidgrubs", "ally")); step(d, t, 5)
    assert d.event[0] == "voidgrubs"
    assert eng.song_ends(d).id == "voidgrubs"


def test_minor_event_dropped_when_game_ends(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 1)
    step(d, t, 1, "Lobby")
    assert d.event is None


def test_minor_event_plays_right_away_when_silent(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    eng.current_id = None
    d.on_moment(Moment("dragon", "ally")); step(d, t, 0.2)
    assert eng.played[-1] == "dragon"


def test_major_event_still_beats_minor_event_song(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 0.2)
    eng.song_ends(d)
    assert eng.current_id == "dragon"
    d.on_moment(Moment("pentakill", "ally", is_self=True)); step(d, t, 0.2)
    assert eng.played[-1] == "pentakill"


def test_pause_does_not_count_toward_cap(dj):
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    step(d, t, 1, "Matchmaking")
    step(d, t, 100)
    d.pause()
    step(d, t, 500)                                  # 暂停 500 秒
    d.resume()
    step(d, t, 70)
    assert eng.current_id == "lobby"                 # 实际只等了 170 秒
    step(d, t, 11)
    assert eng.played[-1] == "matchmaking"


def test_jump_resets_cap(dj):
    """等换场景时手动点了一首：马上生效（交给引擎），上限从点的那一刻重新算。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    step(d, t, 1, "Matchmaking")
    step(d, t, 150)
    d.jump("lobby", "42")
    assert eng.calls[-1][0] == "jump:42"
    step(d, t, 100)
    assert eng.current_id == "lobby"
    step(d, t, 81)
    assert eng.played[-1] == "matchmaking"


def test_following_leader_never_switches(dj):
    """组队跟随：自己的阶段和领队不同步时，自己不换场景，放完也不接自己的场景（领队说了算）。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    d.following = True
    step(d, t, 1, "ChampSelect")
    step(d, t, 400)
    assert eng.played == ["lobby"]
    assert d.handoff_moment("lobby") is None and d.resume_moment() is None


def test_migrate_only_old_default(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    toml = tmp_path / "config.toml"
    toml.write_text("[general]\nphase_cut_max_wait = 4\nrules_v = 2\n", encoding="utf-8")
    assert config_mod.load(str(toml)).general["phase_cut_max_wait"] == 180
    (tmp_path / "settings.json").unlink()
    toml.write_text("[general]\nphase_cut_max_wait = 30\nrules_v = 2\n", encoding="utf-8")
    assert config_mod.load(str(toml)).general["phase_cut_max_wait"] == 30


def test_migrate_from_v1_chain(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    toml = tmp_path / "config.toml"
    toml.write_text("[general]\nphase_cut_max_wait = 20\n", encoding="utf-8")
    cfg = config_mod.load(str(toml))
    assert cfg.general["phase_cut_max_wait"] == 180 and cfg.general["rules_v"] == 3


# ---------------------------------------------------------------- 音频引擎：阶段歌放完时换场景
from tests.test_engine import make  # noqa: E402


def test_engine_hands_off_at_track_end(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["1", "2"]
    eng.library.tracks["champ_select"] = ["7"]
    target = {"v": None}
    eng.handoff_target = lambda cur: target["v"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    eng._tick(0.03, pb.track_end - 5)
    assert eng.current.cfg.id == "lobby"
    target["v"] = cfg.moments["champ_select"]
    eng._tick(0.03, pb.track_end - 5)
    assert eng.current.cfg.id == "lobby"             # 还没放完：不换
    eng._tick(0.03, pb.track_end + 0.1)
    assert eng.current.cfg.id == "champ_select" and played[-1] == ("song", "7")


def test_engine_no_handoff_plays_next_in_scene(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["1", "2"]
    eng.handoff_target = lambda cur: None
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    first = pb.netease[1]
    eng._tick(0.03, pb.track_end + 0.1)
    assert eng.current.cfg.id == "lobby" and eng.current.netease[1] != first


def test_engine_remote_never_hands_off(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.handoff_target = lambda cur: cfg.moments["champ_select"]
    eng._cmd_play(cfg.moments["lobby"])
    eng.current.remote = True
    assert eng._handoff(eng.current) is False


def test_engine_local_folder_hands_off(monkeypatch, tmp_path):
    """本地文件夹的阶段歌（pb.song 为空）这首放完也要换场景，不能等满上限再被切。"""
    import sys
    from tests.test_engine import FakePygame
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    (tmp_path / "a.mp3").write_bytes(b"x"); (tmp_path / "b.mp3").write_bytes(b"x")
    monkeypatch.setattr(eng, "_music_path", lambda m: str(tmp_path) if m.id == "lobby" else "")
    eng.library.tracks["champ_select"] = ["7"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    assert not pb.external and pb.song is None and len(pg.loaded) == 1
    eng.handoff_target = lambda cur: cfg.moments["champ_select"]
    pg.music_busy = False
    pb.started_at -= 5
    eng._tick(0.03, time.monotonic())
    assert eng.current.cfg.id == "champ_select" and played[-1] == ("song", "7")


def test_engine_single_song_loop_hands_off(monkeypatch):
    """单曲场景（循环）放完：阶段变了就换场景，不再重发同一首。"""
    from tests.test_engine import fake_clock
    eng, cfg, played = make(monkeypatch)
    fake_clock(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng.library.tracks["champ_select"] = ["7"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    eng.handoff_target = lambda cur: cfg.moments["champ_select"]
    from tests.test_engine import step_until
    from seamstress import audio
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    t = step_until(eng, est - 5, est - 1.2)
    assert eng.current is pb and played[-1] == ("song", "5")      # 还没到结尾：不换
    step_until(eng, t, pb.track_end + 0.6, until=lambda _t: eng.current is not pb)
    assert eng.current.cfg.id == "champ_select" and played[-1] == ("song", "7")
    assert ("song", "5") not in played[played.index(("song", "5")) + 1:]       # 换场景，不再重发同一首


def test_phase_change_while_paused_switches_right_away(dj):
    """暂停中换了阶段：没有在响的歌要保住，直接换（和以前一样，不白等上限）。"""
    d, eng, cfg, t = dj
    step(d, t, 0, "Lobby")
    d.pause()
    t[0] += 100
    d.on_phase("Matchmaking")                        # 换阶段会解除"手动停"
    step(d, t, 0)
    assert eng.played[-1] == "matchmaking"
    eng.paused = False                               # 新歌开始放会解除暂停
    step(d, t, 1)
    assert d._paused_at is None


def test_minor_event_plays_when_song_end_unknown(dj):
    """不知道这首什么时候结束（整张歌单 / 别的播放器）：等不到"放完"，小事件照旧马上放。"""
    d, eng, cfg, t = dj
    _in_game(d, t)
    eng.end_known = lambda: False
    d.on_moment(Moment("dragon", "ally")); step(d, t, 0.2)
    assert eng.played[-1] == "dragon"


def test_engine_end_known(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    assert eng.end_known()                           # 没在放
    eng._cmd_play(cfg.moments["rift"])
    assert eng.end_known()                           # 网易云单曲，有时长
    eng.current.track_end = None
    assert not eng.end_known()                       # 不知道时长
    eng.current.track_end = 1.0; eng.current.remote = True
    assert not eng.end_known()                       # 跟着领队放的


def test_newer_minor_event_replaces_higher_minor(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("baron", "ally")); step(d, t, 5)
    d.on_moment(Moment("first_blood", "ally", is_self=True, involved=True)); step(d, t, 5)
    assert d.event[0] == "first_blood"


def test_minor_event_queued_behind_event_song_plays_after_it(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("enemy_wipe", "enemy")); step(d, t, 0.2)
    assert eng.current_id == "enemy_wipe"
    d.on_moment(Moment("dragon", "ally")); step(d, t, 5)
    assert eng.current_id == "enemy_wipe"
    assert eng.song_ends(d).id == "dragon"


def test_reconnect_keeps_hold_and_events(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 1)
    step(d, t, 1, "Reconnect")
    assert d.event is not None and eng.current_id == "rift"
    step(d, t, 1, "InProgress")
    assert eng.song_ends(d).id == "dragon"


def test_preset_from_before_242_does_not_restore_4(tmp_path, monkeypatch):
    from seamstress import presets as PR
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    store = PR.Presets(str(tmp_path / "my_presets.json"))
    store.save(cfg, None, name="old")
    p = store.data["presets"][0]
    p.pop("rules_v"); p["general"]["phase_cut_max_wait"] = 4          # 2.4.2 之前存的
    store.apply(cfg, None, p["id"])
    assert cfg.general["phase_cut_max_wait"] == 180
    cfg.general["phase_cut_max_wait"] = 4                              # 2.4.2 之后自己设成 4 再存：照用户的
    store.save(cfg, None, name="new")
    cfg.general["phase_cut_max_wait"] = 180
    store.apply(cfg, None, store.data["presets"][1]["id"])
    assert cfg.general["phase_cut_max_wait"] == 4


def test_minor_event_never_cuts_minor_event_song(dj):
    """PM 2026-12-22：事件歌之间也一样——一血歌在放时来了小龙，小龙排到一血歌放完再放。"""
    d, eng, cfg, t = dj
    _in_game(d, t)
    eng.current_id = None
    d.on_moment(Moment("first_blood", "ally", is_self=True, involved=True)); step(d, t, 0.2)
    assert eng.current_id == "first_blood"
    d.on_moment(Moment("dragon", "ally"))
    for _ in range(15):
        step(d, t, 2)                               # 远超 min_play_seconds 也不切
    assert eng.current_id == "first_blood"
    assert eng.song_ends(d).id == "dragon"


def test_minor_event_never_cuts_result_song(dj):
    d, eng, cfg, t = dj
    _in_game(d, t)
    d.on_moment(Moment("victory")); step(d, t, 0.2)
    d.on_moment(Moment("dragon", "ally")); step(d, t, 30)
    assert eng.current_id == "victory"


def test_missing_setting_falls_back_to_180(dj):
    """设置里没有 phase_cut_max_wait 这个键时按 180 秒，不是旧的 4 秒。"""
    d, eng, cfg, t = dj
    cfg.general.pop("phase_cut_max_wait")
    step(d, t, 0, "Lobby")
    step(d, t, 1, "Matchmaking")
    step(d, t, 179)
    assert eng.current_id == "lobby"
    step(d, t, 1.5)
    assert eng.played[-1] == "matchmaking"
