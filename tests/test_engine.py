"""音频引擎：直接切歌（不淡入淡出）、没声音自动换歌、切歌判断不联网。"""
import os
import time

from seamstress import audio, config, netease


class FakeBackend:
    def __init__(self):
        self.gains, self.plays, self.pauses, self.levels = [], 0, 0, []
        self.player = "cloudmusic.exe"

    def ext_prepare(self, mute=True):
        return False

    def ext_play(self): self.plays += 1
    def ext_pause(self): self.pauses += 1
    def ext_set_gain(self, g): self.gains.append(g)
    def ext_restore(self): pass
    def apply_duck(self, v, settled): pass

    def music_levels(self, external, now):
        return [(now, lv) for lv in self.levels]

    def shutdown(self): pass


class FakeLib:
    def __init__(self):
        self.tracks = {"rift": ["1", "2", "3"], "baron": ["9"]}

    def scene_tracks(self, s): return list(self.tracks.get(s, []))
    def scene_fallback(self, s): return None
    def scene_label(self, s): return ("playlist", s)
    def name(self, sid): return "song" + sid
    def dur(self, sid): return 200
    def local_path(self, sid): return ("/music/" + sid[6:] + ".mp3") if sid.startswith("local:") else None
    def is_sfx(self, sid): return sid.startswith("local:fx")


def make(monkeypatch):
    cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    cfg.general["music_fade"] = False
    played = []
    monkeypatch.setattr(netease, "play", lambda kind, id_: played.append((kind, id_)))
    monkeypatch.setattr(netease, "now_playing_title", lambda: None)
    monkeypatch.setattr(netease, "tracks_of", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不该联网")))
    eng = audio.AudioEngine(cfg, on_finished=lambda mid: None)
    eng.backend = FakeBackend()
    eng.library = FakeLib()
    eng.mixer_ok = False
    return eng, cfg, played


def test_switch_is_direct_without_fades(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    assert eng.current.cfg.id == "rift" and eng.music.value == 1.0
    eng._cmd_play(cfg.moments["baron"])
    assert eng.current.cfg.id == "baron" and eng.pending is None   # 不再先淡出等 0
    assert played[-1] == ("song", "9")
    eng._tick(0.03, time.monotonic())
    if os.name == "nt":
        assert not eng.backend.gains                                 # Windows 上不碰播放器音量


def test_silent_song_is_skipped(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.backend.levels = [0.2]
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    eng._tick(0.03, t)
    assert eng.levels_ok
    first = eng.current.netease[1]
    eng.backend.levels = [0.0]
    eng._tick(0.03, t + audio.SILENCE_SKIP_SECS + 1)
    assert first in eng.bad_songs
    assert eng.current.netease[1] != first and len(played) == 2


def test_event_song_hands_back_to_phase_music(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.resume_target = lambda: cfg.moments["rift"]
    eng._cmd_play(cfg.moments["baron"])
    eng.current.end_at = time.monotonic() - 1
    eng._tick(0.03, time.monotonic())
    assert eng.current.cfg.id == "rift" and not eng.current.stopping


def test_remote_follow_and_leader_hook(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    sent = []
    eng.party = type("P", (), {"on_netease": lambda s, pb: sent.append(("play", pb.netease)),
                               "on_stop": lambda s, pb: sent.append(("stop", None))})()
    eng._cmd_play(cfg.moments["rift"])
    assert sent and sent[-1][0] == "play"                 # 领队换歌会通知组队同步
    eng._cmd_remote("baron", "song", "42", "x")
    pb = eng.current
    assert pb.remote and pb.netease == ("song", "42") and played[-1] == ("song", "42") and pb.end_at is None
    n = len(played)
    eng._cmd_remote("baron", "song", "42", "x")           # 同一首：不重复
    pb.track_end = time.monotonic() - 1
    eng._tick(0.03, time.monotonic())
    assert len(played) == n                               # 跟随时不自己接下一首
    eng._begin_stop(notify=False)
    assert sent[-1][0] == "stop"


class FakePygame:
    """只模拟用到的 pygame.mixer 部分。"""
    def __init__(self):
        self.loaded, self.music_busy, self.sounds = [], True, []
        self.stops = self.pauses = self.unpauses = 0
        pg = self

        class Music:
            def load(self, f): pg.loaded.append(f)
            def set_volume(self, v): pg.music_vol = v
            def play(self): pg.music_busy = True
            def stop(self): pg.music_busy = False; pg.stops += 1
            def pause(self): pg.pauses += 1
            def unpause(self): pg.unpauses += 1
            def get_busy(self): return pg.music_busy

        class Chan:
            busy = True
            def get_busy(self): return Chan.busy
            def stop(self): Chan.busy = False

        class Sound:
            def __init__(self, path): pg.sounds.append(path)
            def set_volume(self, v): pass
            def play(self): Chan.busy = True; return Chan()

        self.Chan = Chan
        self.mixer = type("M", (), {"music": Music(), "Sound": Sound})()


def test_local_bgm_mixes_with_netease(monkeypatch):
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.library.tracks["rift"] = ["local:a"]
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    assert not pb.external and pb.song == "local:a" and pg.loaded == ["/music/a.mp3"] and not played
    eng.library.tracks["rift"] = ["local:a", "5"]
    pg.music_busy = False                       # 本地这首放完：接下一首（网易云）
    pb.started_at -= 5
    eng._tick(0.03, time.monotonic())
    assert eng.current.external and played[-1] == ("song", "5")


def test_sfx_plays_over_bgm_and_restores(monkeypatch):
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng._cmd_play(cfg.moments["rift"])
    bgm = eng.current
    eng.library.tracks["baron"] = ["local:fx1"]
    assert eng._try_sfx(cfg.moments["baron"])
    assert eng.current is bgm and pg.sounds == ["/music/fx1.mp3"] and eng.sfx_duck.target == audio.SFX_DUCK
    for _ in range(20):
        eng._tick(0.03, time.monotonic())
    assert eng.sfx_duck.value == audio.SFX_DUCK and eng.backend.gains[-1] == audio.SFX_DUCK
    pg.Chan.busy = False                         # 音效放完：BGM 回来
    for _ in range(40):
        eng._tick(0.03, time.monotonic())
    assert eng.sfx_duck.value == 1.0 and eng.backend.gains[-1] == 1.0
    assert not eng._try_sfx(cfg.moments["rift"])  # 阶段场景不放音效


class FakeStream:
    def __init__(self):
        self.st, self.req = {}, []

    def status(self, sid): return self.st.get(sid, "none")
    def get(self, sid): return f"/cache/{sid}.mp3" if self.st.get(sid) == "ready" else None
    def request(self, sid):
        self.req.append(sid)
        self.st.setdefault(sid, "loading")


def test_background_playback_never_opens_netease(monkeypatch):
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.library.tracks["rift"] = ["1"]
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    assert pb.loading == "1" and not pb.external and not played          # 先下载，不唤起网易云
    eng.stream.st["1"] = "ready"
    eng._tick(0.03, time.monotonic())
    assert pg.loaded == ["/cache/1.mp3"] and pb.loading is None and not played


def test_unstreamable_song_is_skipped(monkeypatch):
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.library.tracks["rift"] = ["1", "2"]
    eng.stream.st["2"] = "ready"
    eng.stream.st["1"] = "loading"
    monkeypatch.setattr(eng, "_pick", lambda scene, avoid=None, use_prefetch=True: "2" if avoid == "1" else "1")
    eng._cmd_play(cfg.moments["rift"])
    eng.stream.st["1"] = "failed"                     # 会员歌：后台放不了
    eng._tick(0.03, time.monotonic())
    assert eng.current.song == "2" and pg.loaded[-1] == "/cache/2.mp3" and not played


def test_stream_off_uses_client(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    cfg.general["netease_bg"] = False
    eng._cmd_play(cfg.moments["rift"])
    assert eng.current.external and played


def test_default_never_opens_netease_client(monkeypatch):
    """模拟一整局：大厅 → 峡谷 → 各种事件 → 胜利，歌有能后台放的、会员歌、地区限制、还没同步的歌单。
    默认设置下一次都不能给网易云客户端发链接，也不能按媒体键。"""
    import random as rnd
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    lib = eng.library
    lib.tracks = {"lobby": ["11", "12", "13"], "rift": ["21", "22", "23", "24"], "baron": ["31", "32"],
                  "dragon": ["41", "42"], "first_blood": ["51"], "victory": ["61", "62"]}
    fails = {"12", "23", "24", "31", "42", "62"}          # 会员 / 地区限制
    rng = rnd.Random(1)
    t = time.monotonic()
    for scene in ["lobby", "matchmaking", "rift", "dragon", "rift", "baron", "first_blood", "rift", "victory"] * 3:
        eng._cmd_play(cfg.moments[scene])
        for _ in range(30):
            for sid in list(eng.stream.st):
                if eng.stream.st[sid] == "loading":
                    eng.stream.st[sid] = "failed" if sid in fails else "ready"
            if rng.random() < 0.2:
                pg.music_busy = False                    # 一首放完
                if eng.current:
                    eng.current.started_at -= 5
            t += 0.5
            eng._tick(0.5, t)
            pg.music_busy = True
    eng._cmd_remote("rift", "playlist", "555", "")       # 组队领队放了整个歌单
    eng._tick(0.03, t + 1)
    assert played == []                                  # 从没唤起网易云客户端
    assert eng.backend.plays == 0                        # 也没按过媒体键
    assert any(f.startswith("/cache/") for f in pg.loaded)
    assert not any(f"/cache/{x}.mp3" in pg.loaded for x in fails)


def test_scene_with_only_vip_songs_uses_hidden_client(monkeypatch):
    """场景里的歌全都后台放不了：不能没声音，改用网易云客户端（窗口会被藏起来）。"""
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.library.tracks["baron"] = ["31"]
    eng._cmd_play(cfg.moments["baron"])
    assert eng.current.loading == "31" and not played
    eng.stream.st["31"] = "failed"
    eng._tick(0.03, time.monotonic())
    assert played == [("song", "31")] and eng.current.client
    # 下次再进这个场景：已经知道放不了，直接用客户端
    played.clear()
    eng._cmd_play(cfg.moments["rift"]); eng._cmd_play(cfg.moments["baron"])
    assert ("song", "31") in played


def test_unsynced_playlist_uses_client(monkeypatch):
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.library.tracks["baron"] = []
    eng.library.scene_fallback = lambda s: ("playlist", "999") if s == "baron" else None
    eng._cmd_play(cfg.moments["baron"])
    assert played == [("playlist", "999")]


def test_default_uses_netease_client(monkeypatch):
    """默认：网易云的歌（包括会员 / 版权歌）交给网易云客户端放，不自己下载。"""
    eng, cfg, played = make(monkeypatch)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general.pop("netease_bg", None)
    eng._cmd_play(cfg.moments["baron"])
    assert played == [("song", "9")] and not eng.stream.st


def test_preview_again_restarts_with_new_music(monkeypatch):
    """正在试听某个场景时换了它的音乐：再放一次（force）要换成新选的歌，不能沿用旧的。"""
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["baron"] = ["9"]
    eng._cmd_play(cfg.moments["baron"])
    assert played[-1] == ("song", "9")
    eng.library.tracks["baron"] = ["7"]                  # 用户把大龙改成歌单里的另一首
    eng._cmd_play(cfg.moments["baron"])                  # 普通触发：同一场景不重放
    assert played[-1] == ("song", "9")
    eng._cmd_play(cfg.moments["baron"], force=True)      # 试听 / 改了音乐：重放
    assert played[-1] == ("song", "7") and eng.current.song == "7"


def test_play_command_accepts_force(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.play(cfg.moments["baron"], force=True)
    cmd, arg = eng.q.get_nowait()
    assert cmd == "play" and arg[-1] is True


def test_tarot_song_is_pulled_back_when_netease_wanders(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tarot_song = lambda s: "2" if s == "rift" else None
    eng.library.tracks["rift"] = ["2"]
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    assert pb.netease == ("song", "2") and played[-1] == ("song", "2")
    n = len(played)
    pb.started_at -= 10
    monkeypatch.setattr(netease, "now_playing_title", lambda: "song2 - 歌手")
    eng._tarot_guard(pb, time.monotonic())
    assert len(played) == n                      # 还在放塔罗歌：不动
    pb.guard_at = 0
    monkeypatch.setattr(netease, "now_playing_title", lambda: "原歌单的歌 - 别人")
    eng._tarot_guard(pb, time.monotonic())
    assert played[-1] == ("song", "2") and len(played) == n + 1


def test_pause_keeps_song_and_resume_continues(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    song, n_played, end = pb.netease, len(played), pb.track_end
    eng._pause()
    assert eng.paused and eng.backend.pauses == 1 and eng.current is pb
    t0 = time.monotonic()
    eng._tick(0.05, t0 + 999)                    # 暂停期间时间过去很久也不换歌
    assert eng.current is pb and len(played) == n_played
    eng.paused_at -= 30                          # 假装暂停了 30 秒
    eng._resume()
    assert not eng.paused and eng.backend.plays >= 1 and pb.netease == song and len(played) == n_played
    assert pb.track_end >= end + 29              # 歌曲结束时间往后挪了


def test_single_song_scene_loops_after_track_end(monkeypatch):
    """单曲场景（如大厅只设了 Awaken）：放完要等网易云真的放完再重发同一首，不能提前 0.3 秒重发（会被忽略，网易云自己跳到别的歌）。"""
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    assert pb.netease == ("song", "5") and eng._loops(pb)
    n = len(played)
    eng._tick(0.03, pb.track_end - 0.2)          # 还没放完：不重发
    assert len(played) == n
    eng._tick(0.03, pb.track_end + 0.6)          # 放完了：重发同一首
    assert played[-1] == ("song", "5") and len(played) == n + 1 and eng.current.netease == ("song", "5")


def test_single_song_still_loops_when_marked_bad(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    eng.bad_songs.add("5")
    n = len(played)
    eng._tick(0.03, pb.track_end + 0.6)
    assert played[-1] == ("song", "5") and len(played) == n + 1


def test_playlist_scene_is_not_a_loop(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    assert not eng._loops(eng.current)


def test_single_song_pulled_back_when_netease_wanders(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    pb.started_at -= 10
    n = len(played)
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Legends Never Die - Against The Current")
    eng._tarot_guard(pb, time.monotonic())
    assert played[-1] == ("song", "5") and len(played) == n + 1 and pb.label == "song5"


def test_playlist_label_follows_what_netease_really_plays(monkeypatch):
    """歌单场景里网易云自己换了歌：界面歌名要跟着改成真正在放的那首。"""
    eng, cfg, played = make(monkeypatch)
    monkeypatch.setattr(audio.random, "choice", lambda xs: xs[0])     # 固定先放 "1"
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    pb.started_at -= 10
    n = len(played)
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Legends Never Die - Against The Current")
    eng._tarot_guard(pb, time.monotonic())
    assert len(played) == n and pb.label == "Legends Never Die" and pb.track_end is None   # 场景外的歌：时长未知
    pb.guard_at = 0
    monkeypatch.setattr(netease, "now_playing_title", lambda: "song3 - 歌手")              # 场景里的另一首：歌名和进度都跟过去
    eng._tarot_guard(pb, time.monotonic())
    assert len(played) == n and pb.song == "3" and pb.label == "song3" and pb.track_end and eng.progress()[1] == 200


def test_single_song_pullback_gives_up_on_title_mismatch(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    pb.started_at -= 10
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Awaken (feat. X) - Riot")
    n = len(played)
    for _ in range(6):
        pb.guard_at = 0
        eng._tarot_guard(pb, time.monotonic())
    assert len(played) == n + 3


def test_single_song_mac_resends_again(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    t = pb.track_end + 0.6
    eng._tick(0.03, t)
    n = len(played)
    assert pb.reloop_at
    pb.track_end = t + 200                # 重发后这首从头放（测试里的 t 是假时间）
    eng._tick(0.03, t + 5.1)
    assert len(played) == n + 1 and played[-1] == ("song", "5") and not pb.reloop_at


def test_spotify_single_song_keeps_early_restart(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    pb.netease = None                     # 不是网易云：不用等放完
    called = []
    monkeypatch.setattr(eng, "_next_song", lambda p: called.append(p))
    eng._tick(0.03, pb.track_end - 0.2)
    assert called


def test_label_and_length_come_back_after_offscene_detour(monkeypatch):
    """网易云跑到场景外的歌又回到原来那首：歌名、时长都要恢复（否则歌单场景再也不换歌）。"""
    eng, cfg, played = make(monkeypatch)
    monkeypatch.setattr(audio.random, "choice", lambda xs: xs[0])
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    pb.started_at -= 10
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Outside - X")
    eng._tarot_guard(pb, time.monotonic())
    assert pb.label == "Outside" and pb.track_end is None
    pb.guard_at = 0
    monkeypatch.setattr(netease, "now_playing_title", lambda: "song1 - 歌手")
    eng._tarot_guard(pb, time.monotonic())
    assert pb.label == "song1" and pb.track_end


def test_guard_ignores_the_seconds_around_track_end(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    pb.started_at -= 10
    label = pb.label
    monkeypatch.setattr(netease, "now_playing_title", lambda: "Outside - X")
    eng._tarot_guard(pb, pb.track_end + 1)
    assert pb.label == label


# ---------- 2.4.1 播放列表：scene_queue / jump ----------
def test_scene_queue_lists_tracks_and_current(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    q = eng.scene_queue("rift")
    assert [s["id"] for s in q["songs"]] == ["1", "2", "3"] and q["current"] == eng.current.song and not q["loop"]
    assert all(s["ok"] for s in q["songs"]) and q["songs"][0]["name"] == "song1"
    assert eng.scene_queue("baron")["loop"] and eng.scene_queue("baron")["current"] == ""


def test_jump_switches_in_scene_and_keeps_scene_rules(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    other = next(t for t in ["1", "2", "3"] if t != eng.current.song)
    eng.jump("rift", other)
    cmd, arg = eng.q.get_nowait()
    eng._cmd_jump(*arg)
    assert eng.current.song == other and played[-1] == ("song", other) and not eng.current.remote
    assert eng.current.track_end                                       # 照常按时长接下一首


def test_jump_rapid_clicks_play_only_last(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    n0 = len(played)
    seq = ["1", "2", "3"] * 3 + ["2"]
    if eng.current.song == "2":
        seq[-1] = "3"
    for sid in seq:                                                    # 快速连点 10 次
        eng.jump("rift", sid)
    while not eng.q.empty():
        cmd, arg = eng.q.get_nowait()
        eng._cmd_jump(*arg)
    assert len(played) == n0 + 1 and played[-1] == ("song", seq[-1]) and eng.current.song == seq[-1]


def test_jump_ignored_when_scene_changed_or_song_not_in_scene(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    eng.jump("rift", "2" if eng.current.song != "2" else "3")
    eng._cmd_play(cfg.moments["baron"])                                 # 点行的同时场景切走了
    n0 = len(played)
    cmd, arg = eng.q.get_nowait()
    eng._cmd_jump(*arg)
    assert len(played) == n0 and eng.current.cfg.id == "baron"
    eng.jump("baron", "1")                                              # 不在这个场景里（例如歌单同步途中被删）
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert len(played) == n0


def test_jump_while_paused_resumes(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    eng._pause()
    other = "2" if eng.current.song != "2" else "3"
    eng.jump("rift", other)
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.paused_at is None and eng.current.song == other


def test_jump_keeps_waiting_scene_change(monkeypatch):
    """等小节开头切到别的场景时点了一行：不插队，也不把排着的场景切换丢掉。"""
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    eng.waiting = (cfg.moments["baron"], time.monotonic() + 5, False)
    n0 = len(played)
    eng.jump("rift", "2" if eng.current.song != "2" else "3")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert len(played) == n0 and eng.waiting and eng.waiting[0].id == "baron"


def test_jump_while_paused_external_does_not_press_play(monkeypatch):
    """外部播放器暂停中点一首：不按"继续"键（否则旧歌先响一两秒），直接放新歌；计时从新歌重来。"""
    eng, cfg, played = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    eng._pause()
    plays = eng.backend.plays
    other = "2" if eng.current.song != "2" else "3"
    eng.jump("rift", other)
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.backend.plays == plays and played[-1] == ("song", other) and eng.paused_at is None
    assert eng.current.guard_at > time.monotonic() and time.monotonic() - eng.current.started_at < 1


def test_jump_in_event_scene_rearms_end(monkeypatch):
    """事件场景（放完这一首就结束）里切歌：结束时间按新歌算。"""
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["baron"] = ["9", "8"]
    m = cfg.moments["baron"]
    assert not m.phase and m.duration <= 0
    eng._cmd_play(m)
    eng.current.end_at = time.monotonic() + 3                           # 假装旧歌快放完了
    other = "8" if eng.current.song != "8" else "9"
    eng.jump("baron", other)
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.current.end_at > time.monotonic() + 100


def test_scene_queue_hides_unrevealed_tarot(monkeypatch):
    """今天的塔罗整组花色：没翻开的牌背后的歌不列出来，只列翻开过的和正在放的。"""
    eng, cfg, played = make(monkeypatch)
    lib = eng.library
    lib.tarot_card = lambda s: 100 if s == "rift" else None
    lib.tarot_revealed_songs = lambda: {"2"}
    lib.tarot_song = lambda s: None
    q = eng.scene_queue("rift")
    assert [x["id"] for x in q["songs"]] == ["2"] and q["tarot"] and q["hidden"] == 2


def test_jump_to_local_song_keeps_fixed_event_end(monkeypatch):
    """定长事件场景（duration > 0）里切到本地歌（新起一个 Playback）：结束时间沿用，不会一直放下去。"""
    eng, cfg, played = make(monkeypatch)
    eng.library.tracks["baron"] = ["9", "local:bgm1"]
    m = cfg.moments["baron"]
    m.duration = 30
    eng.mixer_ok = True
    monkeypatch.setattr(eng, "_play_file", lambda pb: None)
    monkeypatch.setattr(eng, "_pick", lambda *a, **k: "9")
    eng._cmd_play(m)
    end = eng.current.end_at
    assert end
    eng.jump("baron", "local:bgm1")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.current.song == "local:bgm1" and eng.current.end_at == end


def test_jump_while_paused_to_undownloaded_stream_song_stays_silent(monkeypatch):
    """后台播放、暂停中点了一首还没下载的歌：不取消暂停（旧歌不出声），旧歌停掉；下好了才放新歌。
    定长事件场景（duration > 0）：暂停的这段时间不算，新歌沿用往后挪过的结束时间。"""
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.stream.st["1"] = "ready"
    eng.library.tracks["baron"] = ["1", "2"]
    m = cfg.moments["baron"]
    m.duration, m.game_volume = 30, .3
    monkeypatch.setattr(eng, "_pick", lambda *a, **k: "1")
    eng._cmd_play(m)
    old = eng.current
    assert old.song == "1" and pg.loaded == ["/cache/1.mp3"] and eng.duck.target == .3
    end0 = old.end_at
    assert end0 and end0 > time.monotonic() + 25
    eng._pause()
    assert pg.pauses == 1 and eng.duck.target == 1.0
    eng.paused_at -= 5                                                  # 暂停了 5 秒
    eng.jump("baron", "2")                                              # "2" 不在缓存里
    eng._cmd_jump(*eng.q.get_nowait()[1])
    pb = eng.current
    assert pb is not old and pb.song == "2" and pb.loading == "2" and not pb.files
    assert pg.unpauses == 0 and not pg.music_busy and pg.stops >= 1     # 旧歌停了，没有被"继续"出来
    assert eng.paused_at is None and not played
    assert abs(pb.end_at - (end0 + 5)) < .5                 # 暂停的 5 秒不算
    eng._tick(0.03, time.monotonic())                                   # 还没下好：仍静着
    assert not pg.music_busy and pb.loading == "2"
    eng.stream.st["2"] = "ready"                                        # 下好了：放新歌
    eng._tick(0.03, time.monotonic())
    assert pg.loaded[-1] == "/cache/2.mp3" and pg.music_busy and pb.loading is None


def _paused_stream(monkeypatch):
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.stream.st["1"] = eng.stream.st["3"] = "ready"                  # "2" 不在缓存里
    eng.library.tracks["baron"] = ["1", "2", "3"]
    m = cfg.moments["baron"]
    m.game_volume = .3
    monkeypatch.setattr(eng, "_pick", lambda *a, **k: "1")
    eng._cmd_play(m)
    eng._pause()
    assert eng.duck.target == 1.0
    return eng, pg


def test_jump_while_paused_to_undownloaded_song_ducks_right_away(monkeypatch):
    """暂停中点了还没下载的歌：游戏声音照"继续"马上压（有意的：新歌晚一会儿才响，但不在各条路上跟着推迟的"压"）。"""
    eng, pg = _paused_stream(monkeypatch)
    eng.jump("baron", "2")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.current.loading == "2" and not pg.music_busy
    assert eng.duck.target == .3


def test_jump_while_paused_then_jump_again_while_loading_keeps_duck(monkeypatch):
    """暂停 → 点还没下载的 A → A 下载中又点已缓存的 B：B 在放，游戏声音是这个场景的音量（不会一直不压）。"""
    eng, pg = _paused_stream(monkeypatch)
    eng.jump("baron", "2")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    eng.jump("baron", "3")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.current.song == "3" and pg.loaded[-1] == "/cache/3.mp3" and pg.music_busy
    eng._tick(0.03, time.monotonic())
    assert eng.duck.target == .3


def test_jump_while_paused_to_cached_stream_song_plays_it(monkeypatch):
    """后台播放、暂停中点了一首已经缓存的歌：直接放新歌（play() 自己解除暂停），不先 unpause 旧歌。"""
    import sys
    eng, cfg, played = make(monkeypatch)
    pg = FakePygame(); monkeypatch.setitem(sys.modules, "pygame", pg)
    eng.mixer_ok = True
    eng.stream = FakeStream()
    cfg.general["netease_bg"] = True
    eng.stream.st["1"] = eng.stream.st["2"] = "ready"
    monkeypatch.setattr(eng, "_pick", lambda *a, **k: "1")
    eng._cmd_play(cfg.moments["rift"])
    eng._pause()
    cfg.moments["rift"].game_volume = .3
    eng.jump("rift", "2")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.current.song == "2" and pg.loaded[-1] == "/cache/2.mp3" and pg.music_busy and pg.unpauses == 0
    assert eng.duck.target == .3                                        # 新歌马上响：照"继续"压游戏声音


def _jumped_loading(monkeypatch):
    """_paused_stream → 暂停中点了还没下载的 "2"：新歌在下载、静着，游戏声音已照"继续"压到 .3。"""
    eng, pg = _paused_stream(monkeypatch)
    eng.jump("baron", "2")
    eng._cmd_jump(*eng.q.get_nowait()[1])
    assert eng.current.loading == "2" and not pg.music_busy and eng.duck.target == .3
    return eng, pg


def test_jump_while_paused_then_pause_again_waits_for_resume(monkeypatch):
    """点歌后（还在下载）又暂停：下好了也不放、游戏声音不压；继续以后才放，游戏声音回到场景音量。"""
    eng, pg = _jumped_loading(monkeypatch)
    eng._pause()
    assert eng.duck.target == 1.0
    eng.stream.st["2"] = "ready"
    eng._tick(0.03, time.monotonic())
    assert "/cache/2.mp3" not in pg.loaded and not pg.music_busy and eng.current.loading == "2"
    assert eng.duck.target == 1.0
    eng._resume()
    eng._tick(0.03, time.monotonic())
    assert pg.loaded[-1] == "/cache/2.mp3" and pg.music_busy and eng.current.loading is None
    assert eng.duck.target == .3


def test_jump_while_paused_download_failed_falls_back_and_keeps_duck(monkeypatch):
    """点歌后新歌下载失败：换一首能放的接着放，游戏声音仍是场景音量。"""
    eng, pg = _jumped_loading(monkeypatch)
    eng.stream.st["2"] = "failed"
    eng._tick(0.03, time.monotonic())
    assert eng.current.song == "1" and pg.loaded[-1] == "/cache/1.mp3" and pg.music_busy
    assert eng.duck.target == .3


def test_jump_while_paused_then_other_scene_uses_its_volume(monkeypatch):
    """点歌后（还在下载）换了场景：游戏声音跟新场景的音量走，不留在旧场景的 .3。"""
    eng, pg = _jumped_loading(monkeypatch)
    rift = eng.cfg.moments["rift"]
    rift.game_volume = .6
    eng._cmd_play(rift)
    for _ in range(3):
        eng._tick(0.03, time.monotonic())
    assert eng.duck.target == .6
