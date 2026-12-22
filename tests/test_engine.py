"""音频引擎：直接切歌（不淡入淡出）、没声音自动换歌、切歌判断不联网。"""
import os
import time

import pytest

from seamstress import audio, config, netease


class FakeBackend:
    def __init__(self):
        self.gains, self.plays, self.pauses, self.levels = [], 0, 0, []
        self.player = "cloudmusic.exe"

    def ext_prepare(self, gain=0.0):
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


class Clock:
    """假时钟：替换 audio 模块里的 time（引擎里 time.monotonic() 和 _tick 的 now 是同一个时间）。"""
    def __init__(self, t=1000.0):
        self.t = t

    def monotonic(self):
        return self.t

    def time(self):
        return time.time()

    def sleep(self, s):
        self.t += s


def fake_clock(monkeypatch, t=1000.0):
    clk = Clock(t)
    monkeypatch.setattr(audio, "time", clk)
    return clk


def step_until(eng, t, t_end, dt=0.03, until=None):
    """按音频线程的节奏（每 dt 秒一轮）把引擎从 t 推到 t_end（PR D：切歌 / 单曲循环是一段静音过渡，不能一下跳过去）。
    用了 fake_clock 时假时钟跟着走。until(t)：返回真就提前停。返回停下时的时间。"""
    clk = audio.time if isinstance(audio.time, Clock) else None
    while t < t_end:
        if clk is not None:
            clk.t = t
        eng._tick(dt, t)
        if until and until(t):
            return t
        t += dt
    return t


def test_single_song_scene_loops_after_track_end(monkeypatch):
    """单曲场景（如大厅只设了 Awaken）：放完要等网易云真的放完再重发同一首，不能在这首还没放完时重发（会被忽略，网易云自己跳到别的歌）。
    PR D：这里读不到网易云在放什么（不是 Windows）→ 按时间：估计结束（track_end - 加载余量）前静音，结束后 0.3 秒重发。"""
    eng, cfg, played = make(monkeypatch)
    fake_clock(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    assert pb.netease == ("song", "5") and eng._loops(pb)
    n = len(played)
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    t = step_until(eng, est - 5, est)                 # 还没放完：不重发，但已经静音
    assert len(played) == n and eng.xf.value == 0.0
    t = step_until(eng, t, est + audio.XF_LOOP_RESEND + 0.1)   # 放完了：重发同一首
    assert played[-1] == ("song", "5") and len(played) == n + 1 and eng.current.netease == ("song", "5")


def test_single_song_still_loops_when_marked_bad(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    fake_clock(monkeypatch)
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    eng.bad_songs.add("5")
    n = len(played)
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    step_until(eng, est - 3, est + audio.XF_LOOP_RESEND + 0.1)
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
    """Mac 读不到网易云在放什么：单曲循环在静音窗口里按时间重发——估计结束后 0.3 秒一次，之后 0.6–2.4 秒每 0.3 秒一次
    （已经换好 / 还在放时网易云会忽略；复审 1(b)），静音 4 秒以内一定恢复；恢复后 1 秒再补发一次（复审 1(a)，原来 reloop_at 的补发）。"""
    eng, cfg, played = make(monkeypatch)
    fake_clock(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    n = len(played)
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    lo, hi, every = audio.XF_LOOP_TRAIN
    k = int(round((hi - lo) / every)) + 1
    t = step_until(eng, est - 3, est + audio.XF_LOOP_RESEND - 0.05)
    assert len(played) == n and eng.xf.value == 0.0
    t = step_until(eng, t, est + audio.XF_LOOP_RESEND + 0.1)
    assert len(played) == n + 1 and played[-1] == ("song", "5")
    t = step_until(eng, t, est + hi + 0.1)
    assert len(played) == n + 1 + k and set(played[n:]) == {("song", "5")} and eng.xf.value == 0.0
    t = step_until(eng, t, est + 6, until=lambda _t: eng.xf_state == "idle" and eng.xf.value == 1.0)
    assert eng.xf_state == "idle" and eng.xf.value == 1.0 and len(played) == n + 1 + k
    unmute = [e for e in eng.xf_log if e[0] == "unmute"][-1]
    assert unmute[2]["why"] == "time" and unmute[2]["muted"] <= audio.XF_CAP
    assert pb.reloop_at == pytest.approx(unmute[1] + audio.XF_RELOOP_AFTER)
    step_until(eng, t, unmute[1] + audio.XF_RELOOP_AFTER + 0.1)
    assert len(played) == n + 2 + k and played[-1] == ("song", "5") and not pb.reloop_at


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


# ---------------- 2.4.1 PR B：外部播放器音量（general.music_volume_ext） ----------------
def _ext_playing(monkeypatch, platform="win32"):
    eng, cfg, played = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", platform)
    eng._cmd_play(cfg.moments["rift"])
    assert eng.current.external
    return eng, cfg


def test_ext_volume_default_never_touches_player_on_windows(monkeypatch):
    """倍率 1、淡入淡出关、Windows：和 2.4.0 一样完全不碰播放器音量（升级后听感和调用都不变）。"""
    eng, cfg = _ext_playing(monkeypatch)
    cfg.general.pop("music_volume_ext", None)
    t = time.monotonic()
    for i in range(5):
        eng._tick(0.03, t + i * .03)
    assert eng.backend.gains == []


def test_ext_volume_is_fade_end_not_multiplied(monkeypatch):
    """倍率 .5：增益 = 淡入进度 × 音效压低 × 倍率；不乘内置的 music_volume。"""
    eng, cfg = _ext_playing(monkeypatch)
    cfg.general["music_volume"] = .8
    cfg.general["music_volume_ext"] = .5
    eng._tick(0.03, time.monotonic())
    assert eng.backend.gains == [.5]
    eng._tick(0.03, time.monotonic())
    assert eng.backend.gains == [.5]                       # 没变就不重设
    cfg.general["music_volume_ext"] = .3                   # 拖动滑条：下一轮马上用上
    eng._tick(0.03, time.monotonic())
    assert eng.backend.gains[-1] == .3
    cfg.general["music_volume_ext"] = 1.0                  # 拖回 100%：设回原音量一次，之后不再碰
    eng._tick(0.03, time.monotonic())
    eng._tick(0.03, time.monotonic())
    assert eng.backend.gains[-1] == 1.0
    n = len(eng.backend.gains)
    eng._tick(0.03, time.monotonic())
    assert len(eng.backend.gains) == n


def test_ext_volume_with_fade(monkeypatch):
    eng, cfg = _ext_playing(monkeypatch)
    cfg.general["music_volume_ext"] = .5
    eng.music.value, eng.music.target = .4, .4
    eng._tick(0.03, time.monotonic())
    assert abs(eng.backend.gains[-1] - .2) < 1e-9


@pytest.mark.parametrize("bad", ["abc", None, float("nan"), -3, 7])
def test_ext_volume_bad_values(monkeypatch, bad):
    eng, cfg, _ = make(monkeypatch)
    cfg.general["music_volume_ext"] = bad
    want = {"abc": 1.0, None: 1.0, -3: 0.0, 7: 1.0}.get(bad, 1.0) if bad == bad else 1.0
    assert eng._ext_volume() == want


def test_silence_skip_off_when_ext_volume_near_zero(monkeypatch):
    """倍率调到几乎 0：音量表读不到声音不代表这首放不了，不换歌。"""
    eng, cfg, played = make(monkeypatch)
    cfg.general["music_volume_ext"] = .02
    eng.backend.levels = [0.2]
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    eng._tick(0.03, t)
    first = eng.current.netease[1]
    eng.backend.levels = [0.0]
    eng._tick(0.03, t + audio.SILENCE_SKIP_SECS + 1)
    assert first not in eng.bad_songs and eng.current.netease[1] == first


def test_ext_volume_applied_before_first_sound(monkeypatch):
    """审查 PR B 6：播放器音量 < 100% 时，开始放（发 orpheus 链接）之前就设好增益，不会有一下原音量。"""
    eng, cfg, played = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_volume_ext"] = .4
    order = []
    eng.backend.ext_set_gain = lambda g: order.append(("gain", g))
    eng.backend.ext_prepare = lambda gain=0.0: order.append(("gain", gain)) or False   # 第十轮审查 1：prepare 一步设好
    monkeypatch.setattr(netease, "play", lambda kind, id_: order.append(("play", id_)))
    eng._cmd_play(cfg.moments["rift"])
    assert order and order[0] == ("gain", .4) and any(o[0] == "play" for o in order), order


def test_stop_without_fade_never_zeroes_player_volume(monkeypatch):
    """审查 PR B 阻断 1：不淡出时停歌，music 一下变 0；之前会把播放器音量也设成 0，接着靠音量表判断「它在不在放」→ 读成没在放 → 不按暂停。
    现在停歌这一路不改增益，先暂停，0.5 秒后再还原原音量。"""
    eng, cfg = _ext_playing(monkeypatch)
    cfg.general["music_volume_ext"] = .5
    t = time.monotonic()
    eng._tick(0.03, t)
    assert eng.backend.gains == [.5]
    seq = []
    eng.backend.ext_set_gain = lambda g: seq.append(("gain", g))
    eng.backend.ext_pause = lambda: seq.append(("pause",))
    eng.backend.ext_restore = lambda: seq.append(("restore",))
    eng.current.started_external = True
    eng._begin_stop(notify=False)
    for i in range(40):
        eng._tick(0.03, t + .03 * (i + 1))
    assert ("gain", 0.0) not in seq and ("pause",) in seq, seq


def test_mac_stop_without_fade_mutes_tap_at_once(monkeypatch):
    """第二轮审查 1：Mac 的音量表读 tap 的原始峰值，停歌不淡出时照旧立刻把 tap 压到 0（和 2.4.0 一样，不多响一会儿）。"""
    eng, cfg = _ext_playing(monkeypatch, platform="darwin")
    t = time.monotonic()
    eng._tick(0.03, t)
    eng.current.started_external = True
    eng.backend.ext_pause = lambda: None
    eng._begin_stop(notify=False)
    eng._tick(0.03, t + .03)
    assert eng.backend.gains[-1] == 0.0


def test_ext_volume_retried_while_player_session_appears(monkeypatch):
    """第二轮审查 9：开播时网易云还没有音频会话（刚被我们打开），每 0.05 秒补设一次（第七轮审查 3：原来 0.2 秒），会话出现后就停。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_volume_ext"] = .4
    eng.backend.ext_originals = {}
    eng._cmd_play(cfg.moments["rift"])
    n0 = len(eng.backend.gains)
    t = time.monotonic()
    for i in range(10):                                   # 0.3 秒：0.05 秒一次（每轮 0.03 秒 → 隔一轮一次）
        eng._tick(0.03, t + .03 * i)
    n1 = len(eng.backend.gains)
    assert 4 <= n1 - n0 <= 6
    eng.backend.ext_originals = {"10|a": .8}              # 会话出现了
    for i in range(10, 60):
        eng._tick(0.03, t + .03 * i)
    n2 = len(eng.backend.gains)
    assert n2 - n1 <= 2
    for i in range(60, 200):                              # 之后（没有别的变化）不再每轮设
        eng._tick(0.03, t + .03 * i)
    assert len(eng.backend.gains) - n2 <= 5               # 只剩每秒一次的常规刷新


def test_silence_skip_uses_effective_level(monkeypatch):
    """第二轮审查 10：网易云在合成器里本来就很小（.2）× 倍率 .2 = .04：也不当成「放不了」。"""
    eng, cfg, played = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_volume_ext"] = .2
    eng.backend.ext_originals = {"1|a": .2}
    eng.backend.levels = [0.2]
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    eng._tick(0.03, t)
    first = eng.current.netease[1]
    eng.backend.levels = [0.0]
    eng._tick(0.03, t + audio.SILENCE_SKIP_SECS + 1)
    assert first not in eng.bad_songs


def test_ext_volume_zero_retried_every_tick_until_session(monkeypatch):
    """第六轮审查 6：播放器音量 0、开播时网易云还没有会话：前 5 秒每轮都补设（会话一出现就压到 0，不留 0.2 秒原音量）。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_volume_ext"] = 0.0
    eng.backend.ext_originals = {}
    eng._cmd_play(cfg.moments["rift"])
    n0 = len(eng.backend.gains)
    t = time.monotonic()
    for i in range(10):
        eng._tick(0.03, t + .03 * i)
    assert len(eng.backend.gains) - n0 == 10 and set(eng.backend.gains) == {0.0}
    eng.backend.ext_originals = {"10|a": .8}              # 会话出现了：不再每轮设
    eng._tick(0.03, t + .3)
    n1 = len(eng.backend.gains)
    for i in range(11, 40):
        eng._tick(0.03, t + .03 * i)
    assert len(eng.backend.gains) - n1 <= 2
    eng2, cfg2, _ = make(monkeypatch)                     # 一直没有会话：5 秒后接着补（第七轮审查 3），EXT_COLD_SECS 后才停
    cfg2.general["music_volume_ext"] = 0.0
    eng2.backend.ext_originals = {}
    eng2._cmd_play(cfg2.moments["rift"])
    t = time.monotonic()
    n = len(eng2.backend.gains)
    for i in range(20):
        eng2._tick(0.03, t + 6 + .03 * i)
    assert len(eng2.backend.gains) - n >= 8
    n = len(eng2.backend.gains)
    for i in range(20):
        eng2._tick(0.03, t + audio.EXT_COLD_SECS + 1 + .03 * i)
    assert len(eng2.backend.gains) - n <= 2


@pytest.mark.parametrize("fade", [False, True])
def test_ext_volume_cold_start_keeps_retrying_until_session(monkeypatch, fade):
    """第七轮审查 3：网易云冷启动超过 5 秒才有会话（才出声）：音量 < 100% 时一直补设（每 0.05 秒，不是每轮），
    会话一出现马上压下去，之后不再补；只有 ext_originals 的后端（Windows）这样补（Mac 补设要找进程、起 tap）。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_volume_ext"] = 0.0
    cfg.general["music_fade"] = fade
    eng.backend.ext_originals = {}
    eng._cmd_play(cfg.moments["rift"])
    eng.music.value = eng.music.target = 1.0              # 淡入已经结束（只剩补设会让增益落下去）
    t = time.monotonic()
    n = len(eng.backend.gains)
    for i in range(100):                                  # 12–15 秒：还没有会话
        eng._tick(0.03, t + 12 + .03 * i)
    k = len(eng.backend.gains) - n
    assert 40 <= k <= 70, k                               # 约每 0.05 秒一次（不是每轮 0.03 秒都枚举会话）
    eng.backend.ext_originals = {"10|a": .8}              # 15 秒时会话出现了
    eng._tick(0.03, t + 15.03)
    assert eng.backend.gains[-1] == 0.0
    n = len(eng.backend.gains)
    for i in range(30):
        eng._tick(0.03, t + 15.1 + .03 * i)
    assert len(eng.backend.gains) - n <= 2                # 之后只剩每秒一次的常规刷新


def test_ext_volume_cold_retry_only_below_full_and_with_session_table(monkeypatch):
    """音量 100%：会话出现时就是原音量，不用补。说不出「接上了没有」的后端（既没有 ext_originals 也没有 ext_tap）：不做长时间补设。
    （Mac 的 MacBackend 有 ext_tap：见 test_mac_cold_start_retries_every_quarter_second）"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_volume_ext"] = 1.0
    eng.backend.ext_originals = {}
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    n = len(eng.backend.gains)
    for i in range(30):
        eng._tick(0.03, t + 10 + .03 * i)
    assert len(eng.backend.gains) - n <= 1
    eng2, cfg2, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    cfg2.general["music_volume_ext"] = 0.0
    eng2._cmd_play(cfg2.moments["rift"])
    t = time.monotonic()
    n = len(eng2.backend.gains)
    for i in range(30):
        eng2._tick(0.03, t + 10 + .03 * i)
    assert len(eng2.backend.gains) - n <= 2


@pytest.mark.parametrize("where", ["loop_pull_back", "silence_skip"])
def test_direct_netease_resends_mark_player_playing(monkeypatch, where):
    """第七轮审查 8：单曲循环拉回、没声音换一首，这两处重发网易云链接也记「它在放」（backend.ext_sent_play）。"""
    eng, cfg, played = make(monkeypatch)
    order = []
    eng.backend = _MarkBackend(order)
    monkeypatch.setattr(netease, "play", lambda kind, id_: order.append("play"))
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    order.clear()
    if where == "loop_pull_back":
        monkeypatch.setattr(netease, "now_playing_title", lambda: "别的歌 - 歌手")
        monkeypatch.setattr(eng, "_loops", lambda pb: True)
        pb.track_end, pb.started_at = None, time.monotonic() - 10
        eng._tarot_guard(pb, time.monotonic())
    else:
        eng.levels_ok = True
        pb.last_sound = pb.started_at = time.monotonic() - audio.SILENCE_SKIP_SECS - 1
        eng._check_silence(pb, time.monotonic())
    assert order == ["play", "mark"], order


class _MarkBackend(FakeBackend):
    def __init__(self, log):
        super().__init__()
        self.log, self.seen = log, []

    def ext_sent_play(self): self.log.append("mark")
    def ext_observe(self, lv, now): self.seen.append(lv)


def test_ext_state_marked_only_after_play_sent(monkeypatch):
    """第六轮审查 3：「它在放」只在真发出播放指令之后记；只后台播放、这次没发链接 → 不记。"""
    eng, cfg, played = make(monkeypatch)
    order = []
    eng.backend = _MarkBackend(order)
    monkeypatch.setattr(netease, "play", lambda kind, id_: order.append("play"))
    eng._cmd_play(cfg.moments["rift"])
    assert eng.current.external and order == ["play", "mark"]
    order.clear()
    monkeypatch.setattr(eng, "_stream_only", lambda: True)
    eng._ext_play(eng.current)
    assert order == []


def test_tick_feeds_player_levels_to_backend(monkeypatch):
    """第六轮审查 3：音频线程本来就在读的播放器峰值，也交给 backend.ext_observe（不多读一次）；本地音乐不交。"""
    eng, cfg, played = make(monkeypatch)
    eng.backend = _MarkBackend([])
    eng.backend.levels = [0.2]
    eng._cmd_play(cfg.moments["rift"])
    eng._tick(0.03, time.monotonic())
    assert eng.backend.seen == [0.2]
    eng.current.external = False
    eng._tick(0.03, time.monotonic())
    assert eng.backend.seen == [0.2]


# ---------- 第八轮审查 3：Mac 冷启动——tap 起来之前每 0.25 秒补设一次 ----------
# 第九轮 / 第十轮审查：tap 刚 Popen 时 alive，网易云还没出声的话 lolduck 马上以 2 退出——打出 ready / 音量行（Tap.ready）才算接上
class _Tap:
    """假的 lolduck tap：ready = 打出过 “ready” / 音量行。die = 网易云还没出声：活一轮就以 2 退出（不打 ready）。"""

    def __init__(self, ready=False, die=False):
        self.alive, self.ready, self.die = True, ready, die
        self.proc = type("P", (), {"returncode": None})()

    def kill2(self):
        self.alive = False
        self.proc.returncode = 2


class _MacFake(FakeBackend):
    """和 MacBackend.ext_set_gain 一样：tap 死了就丢掉、补起一个新的（网易云没出声 → 新 tap 活一轮就退出）。"""
    def __init__(self):
        super().__init__()
        self.ext_tap = None
        self.sounding = False
        self.now = 0.0
        self.spawned = 0

    def ext_set_gain(self, g):
        self.gains.append(g)
        if self.ext_tap is not None and not self.ext_tap.alive:
            self.ext_tap = None
        if self.ext_tap is None:
            self.spawned += 1
            self.ext_tap = _Tap(die=not self.sounding)

    def ext_prepare(self, gain=0.0):
        self.ext_set_gain(gain)                           # MacBackend.ext_prepare 也是带着增益起 tap
        return False


def _mac_ticks(eng, b, t0, n=100, dt=.03):
    for i in range(n):
        b.now = t0 + dt * i
        eng._tick(dt, b.now)
        if b.ext_tap is not None and b.ext_tap.die and b.ext_tap.alive:
            b.ext_tap.kill2()                             # 活了一轮：lolduck 以 2 退出（网易云还没出声）
        elif b.ext_tap is not None and b.ext_tap.alive and not b.ext_tap.die:
            b.ext_tap.ready = True                        # 网易云在出声：活了一轮的 tap 打出了 “ready”


@pytest.mark.parametrize("start", [0.0, 12.0])
def test_mac_cold_start_retries_every_quarter_second(monkeypatch, start):
    """Mac：音量 < 100%、网易云还没出声：每次补设都会起一个 lolduck，它活一轮就以 2 退出——前 5 秒和之后（冷启动慢）都
    每 0.25 秒补设一次（不每轮都做），冷启动窗口不会因为 tap 刚起来那一下 alive 就被清掉；网易云出声后 tap 打出 ready
    就停（第十轮审查 3：不再按「活过 0.5 秒」算）；EXT_COLD_SECS 后也停。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng.backend = b = _MacFake()
    cfg.general["music_volume_ext"] = 0.0
    t = b.now = time.monotonic()
    eng._cmd_play(cfg.moments["rift"])                    # 这里就补设了一次（起了 tap）
    n = len(b.gains)
    _mac_ticks(eng, b, t + start)                         # 3 秒：网易云还没出声
    k = len(b.gains) - n
    assert 10 <= k <= 16, k                               # 约 12 次（外加每秒一次的常规刷新），不是 100 次
    assert b.spawned >= 10 and eng._ext_cold_until > 0    # 每次都起了 lolduck、都退了；冷启动窗口还在
    b.sounding = True                                     # 网易云开始出声：下一次补设起的 tap 站得住
    n = len(b.gains)
    _mac_ticks(eng, b, t + start + 3.0, n=30)             # 0.9 秒：tap 打出 ready 之后下一次补设看到就停
    assert b.ext_tap is not None and b.ext_tap.alive and not b.ext_tap.die and b.ext_tap.ready
    assert 1 <= len(b.gains) - n <= 5, len(b.gains) - n         # 起 tap 那一次（+ 可能还在 5 秒窗口里的一次）
    assert not eng._ext_session_missing(b.now)            # 站住了：接上了，不再补设
    n = len(b.gains)
    _mac_ticks(eng, b, t + start + 3.9)
    assert len(b.gains) - n <= 4                          # 只剩每秒一次的常规刷新


def test_mac_cold_start_tap_dies_with_code_2_keeps_retrying(monkeypatch):
    """第九轮审查 1：第一次补设起了 lolduck（Popen 刚返回 = alive），下一轮它以 2 退出：冷启动窗口（_ext_cold_until /
    _ext_retry_until）不能被清掉，之后照样每 0.25 秒补设（不是只剩每秒一次的常规扫描）。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng.backend = b = _MacFake()
    cfg.general["music_volume_ext"] = 0.0
    t = b.now = time.monotonic()
    eng._cmd_play(cfg.moments["rift"])                    # 开始放时就补设一次：起了 tap（Popen 刚返回）
    cold, retry = eng._ext_cold_until, eng._ext_retry_until
    b.now = t + .01
    eng._tick(.03, b.now)                                 # 补设 → 起 tap：这一轮它还 alive
    assert b.ext_tap is not None and b.ext_tap.alive and b.spawned >= 1
    assert eng._ext_cold_until == cold and eng._ext_retry_until == retry   # 还没站住：不算接上
    b.ext_tap.kill2()                                     # 以 2 退出
    at = []
    orig = b.ext_set_gain
    b.ext_set_gain = lambda g: (at.append(b.now), orig(g))
    _mac_ticks(eng, b, t + .04, n=200)                    # 6 秒（过了前 5 秒的补设窗口，冷启动窗口还在）
    assert eng._ext_cold_until == cold
    gaps = [round(y - x, 2) for x, y in zip(at, at[1:])]
    assert len(at) >= 20 and max(gaps) <= .27, gaps       # 一直每 0.25 秒补设一次


def test_mac_dead_tap_counts_as_missing(monkeypatch):
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng.backend = b = _MacFake()
    b.ext_tap = _Tap()
    assert eng._ext_session_missing(100.1)                # 刚起来、还没打出 ready：不算接上（第九轮审查 1）
    assert eng._ext_session_missing(110.0)                # 活多久都一样：没打出 ready 就不算（第十轮审查 3，不再有 0.5 秒兜底）
    b.ext_tap.ready = True
    assert not eng._ext_session_missing(100.05)           # 打出 ready / 音量行：马上算接上
    b.ext_tap.kill2()
    assert eng._ext_session_missing(100.6)                # 死了：不算
    b.ext_tap = type("T", (), {"alive": True})()          # 说不出接没接上：不算接上
    assert eng._ext_session_missing(100.6)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    eng.backend = FakeBackend()
    assert not eng._ext_session_missing()


@pytest.mark.parametrize("out,ready", [("ready\n", True), ("l 0.000\n", True), ("", False), ("garbage\n", False)])
def test_real_mac_tap_ready_on_ready_or_level_line(monkeypatch, out, ready):
    """volume_mac.Tap：读到 “ready” 或 “l …” 行才 ready（第十轮审查 3）；lolduck 什么都没打就退出（网易云没出声，以 2 退出）= 没接上。"""
    import io
    from seamstress import volume_mac

    class P:
        def __init__(self, *a, **k):
            self.stdout, self.stdin, self.stderr = io.StringIO(out), io.StringIO(), None

        def poll(self):
            return None
    monkeypatch.setattr(volume_mac.subprocess, "Popen", P)
    tap = volume_mac.Tap([1], 0.0)
    assert not hasattr(tap, "started") and not hasattr(volume_mac.Tap, "PROVEN_SECS")
    for _ in range(100):
        if tap.ready:
            break
        time.sleep(.01)
    time.sleep(.05)
    assert tap.ready is ready
    if out.startswith("l "):
        assert len(tap.levels) == 1


@pytest.mark.parametrize("ev,fade,want", [(0.3, False, 0.3), (1.0, False, 1.0), (1.0, True, 0.0), (0.0, False, 0.0), (0.3, True, 0.0)])
def test_start_external_prepares_with_target_gain(monkeypatch, ev, fade, want):
    """第十轮审查 1：ext_prepare 一步设成开始时的增益——淡入从 0 开始；不淡入淡出直接是 音效压低 × 播放器音量
    （不再先压到 0 再设目标：网易云已经在放时会断几毫秒）。之后 _start_external 不再另外 ext_set_gain。"""
    eng, cfg, _ = make(monkeypatch)
    got = []

    class B(FakeBackend):
        def ext_prepare(self, gain=0.0):
            got.append(gain)
            return False
    eng.backend = b = B()
    cfg.general["music_volume_ext"] = ev
    cfg.general["music_fade"] = fade
    eng._cmd_play(cfg.moments["rift"])
    assert got == [pytest.approx(want)] and b.gains == []


# ---------- 第八轮审查 6：只后台播放的场景不会吞掉待做的还原 ----------
class _RestoreFake(FakeBackend):
    def __init__(self):
        super().__init__()
        self.restores = 0

    def ext_restore(self):
        self.restores += 1


def test_stream_only_start_keeps_pending_restore(monkeypatch):
    """停了网易云（还原定在渐弱之后），接着开始一个只后台播放的外部场景（不碰网易云客户端，_start_external 直接返回）：
    以前 _tick 看到「当前是外部播放」就把待做的还原丢掉，网易云一直停在压低的音量。现在到点照常还原，也不再去设它的音量。"""
    eng, cfg, _ = make(monkeypatch)
    eng.backend = b = _RestoreFake()
    cfg.general["music_volume_ext"] = 0.3
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    eng._tick(0.03, t)
    eng._begin_stop(notify=False)
    eng._tick(0.03, t + .03)
    assert eng.current is None and eng.ext_restore_at
    monkeypatch.setattr(eng, "_stream_only", lambda: True)
    pb = audio.Playback(cfg=cfg.moments["baron"], external=True)
    eng._start_external(pb)
    eng.current = pb
    assert eng.ext_restore_at                             # 没人接着设音量：不取消
    n = len(b.gains)
    for i in range(2, 100):
        eng._tick(0.03, t + .03 * i)
    assert b.restores == 1 and eng.ext_restore_at is None
    assert len(b.gains) == n                              # 只后台播放：不碰网易云的音量


def test_external_start_cancels_pending_restore_and_clears_pause_mark(monkeypatch):
    """真正接着放外部播放器（_start_external 走完）：取消待做的还原，也清掉「刚按过暂停」（退出时照常判断、按暂停）。"""
    eng, cfg, _ = make(monkeypatch)
    eng.backend = b = _RestoreFake()
    eng._cmd_play(cfg.moments["rift"])
    eng._begin_stop(notify=False)
    eng._tick(0.03, time.monotonic())
    assert eng.ext_restore_at and b._paused_at
    eng._cmd_play(cfg.moments["baron"])
    assert eng.ext_restore_at is None and b._paused_at is None


def test_pause_marks_and_resume_clears(monkeypatch):
    eng, cfg, _ = make(monkeypatch)
    eng._cmd_play(cfg.moments["rift"])
    eng._pause()
    assert eng.backend.pauses == 1 and eng.backend._paused_at
    eng._resume()
    assert eng.backend._paused_at is None
    eng.backend.ext_pause = lambda: False                 # 后端确认本来就没在放、没按：不用等渐弱
    eng._pause()
    assert eng.backend._paused_at is None


# ---------- 第十轮审查 1：网易云已经在放时开始场景，播放器音量一步设到目标（不先掉到 0） ----------
class _WVol:
    def __init__(self, v, log):
        self.v, self.log = v, log

    def GetMasterVolume(self):
        return self.v

    def SetMasterVolume(self, v, _ctx):
        self.v = v
        self.log.append(round(v, 6))


class _WSess:
    def __init__(self, pid, v, log, iid):
        self.SimpleAudioVolume, self.State, self.InstanceIdentifier, self.pid = _WVol(v, log), 1, iid, pid


def _real_win(monkeypatch, tmp_path, vols=(.8,)):
    from seamstress import volume_win as vw
    monkeypatch.setattr(vw, "STATE_FILE", str(tmp_path / ".volume_backup.json"))
    monkeypatch.setattr(vw, "press_play_pause", lambda: (_ for _ in ()).throw(AssertionError("已经在放：不该按播放")))
    log = []
    sess = [_WSess(10, v, log, "s%d" % i) for i, v in enumerate(vols)]   # 网易云已经在放（State == 1）
    b = vw.WinBackend({"game_processes": ["League of Legends.exe"], "client_processes": ["LeagueClientUx.exe"],
                       "external_player_process": "cloudmusic.exe"})
    b._sessions = lambda: [(s, "cloudmusic.exe", s.pid) for s in sess]
    b.music_levels = lambda external, now: []
    return b, log


@pytest.mark.parametrize("vols", [(.8,), (.8, .5)])
def test_win_already_playing_start_sets_target_in_one_step(monkeypatch, tmp_path, vols):
    """真的 WinBackend + 假会话：网易云已经在放、播放器音量 30%、不淡入淡出 → 每个会话只设一次、直接是 原音量 × 0.3，
    前面没有 0（以前是 原音量 → 0 → 目标，网易云会断几毫秒）；接下来几轮补设也一直是同一个值。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    eng.backend, log = _real_win(monkeypatch, tmp_path, vols)
    cfg.general["music_volume_ext"] = .3
    eng._cmd_play(cfg.moments["rift"])
    want = [round(v * .3, 6) for v in vols]
    assert log == want, log
    t = time.monotonic()
    for i in range(10):
        eng._tick(.03, t + .03 * i)
    assert set(log) == set(want) and 0.0 not in log, log


def test_win_already_playing_start_with_fade_starts_at_zero(monkeypatch, tmp_path):
    """淡入：从 0 开始（第一次设的就是 0），之后往上走、不超过 原音量 × 播放器音量。"""
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    cfg.general["music_fade"] = True
    eng.backend, log = _real_win(monkeypatch, tmp_path)
    cfg.general["music_volume_ext"] = .3
    eng._cmd_play(cfg.moments["rift"])
    assert log == [0.0], log
    t = time.monotonic()
    for i in range(200):
        eng._tick(.03, t + .03 * i)
    assert len(log) > 2 and log == sorted(log) and max(log) <= round(.8 * .3, 6) + 1e-6, log
