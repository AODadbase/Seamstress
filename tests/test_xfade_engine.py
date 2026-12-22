"""PR D：引擎的静音过渡状态机（_xf_tick），假时钟 + 假识别（FakeProbe）。

覆盖：每个状态的进出、淡出开始时间（有进度读数时由它决定）、4 秒上限（INFO「加载超时，可能放出别的歌」）、
单曲循环等网易云离开 / 网易云自己循环 / 强制重发、暂停 / 跳歌 / 换场景 / 停止、music_fade 下不叠两层淡、
播放器音量 0 时全程为 0、增益不超过基础增益、Windows 平时不碰音量时过渡完放开、备份写不成就不静音、Mac 只靠时间。
"""
import logging

import pytest

from seamstress import audio, netease
from seamstress.np_probe import Reading
from tests.test_engine import FakeBackend, fake_clock, make, step_until

DT = audio.TICK
OUT = audio.XF_OUT_MS / 1000


class FakeProbe:
    def __init__(self):
        self.r = self.g = None
        self.ok_at = -1e9
        self.wants = []

    def want(self, fast=True, now=None):
        self.wants.append((audio.time.monotonic(), fast))

    def latest(self):
        return self.r

    def latest_gsmtc(self):
        return self.g

    def ok_since(self, t):
        return self.ok_at >= t

    def feed(self, r):
        self.r = r
        if r.source == "gsmtc":
            self.g = r
        self.ok_at = max(self.ok_at, r.at)


class RecBackend(FakeBackend):
    def __init__(self, clk, fail_backup=False):
        super().__init__()
        self.clk, self.g, self.hist, self.restores = clk, 1.0, [], 0
        self.fail_backup = fail_backup

    def ext_prepare(self, gain=0.0):
        self.g = gain
        self.hist.append((self.clk.t, gain))
        return False

    def ext_set_gain(self, g):
        if self.fail_backup and g < 1.0 and self.g >= 1.0:
            return False                       # 备份写不成：音量没改
        self.gains.append(g)
        self.g = g
        self.hist.append((self.clk.t, g))
        return True

    def ext_restore(self):
        self.restores += 1
        self.g = 1.0
        self.hist.append((self.clk.t, "restore"))


def gs(title, at, pos, playing=True, dur=200.0, artist=""):
    return Reading("gsmtc", title=title, artist=artist, playing=playing, position=pos, duration=dur, pos_at=at, at=at)


@pytest.fixture
def rig(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    clk = fake_clock(monkeypatch)
    monkeypatch.setattr(audio.random, "choice", lambda xs: xs[0])
    sends = []
    monkeypatch.setattr(netease, "play", lambda kind, id_: (played.append((kind, id_)), sends.append((clk.t, id_, eng.backend.g))))
    eng.backend = RecBackend(clk)
    probe = FakeProbe()
    eng._probe = probe
    return eng, cfg, played, clk, probe, sends


def start(eng, cfg, clk, scene="rift"):
    eng._cmd_play(cfg.moments[scene])
    pb = eng.current
    return pb, pb.track_end - audio.NETEASE_LOAD_SECS


def run(eng, clk, t_end, until=None, feed=None):
    """推到 t_end；feed(t) 每轮先调（给识别读数）。"""
    t = clk.t
    while t < t_end:
        clk.t = t
        if feed:
            feed(t)
        eng._tick(DT, t)
        if until and until(t):
            return t
        t += DT
    clk.t = t
    return t


def begin_at(eng):
    return next(e[1] for e in eng.xf_log if e[0] == "begin")


def unmutes(eng):
    return [e for e in eng.xf_log if e[0] == "unmute"]


# ---------- 淡出什么时候开始（PM 要求 3） ----------
def test_position_reading_decides_fade_start_not_estimate(rig):
    """估计的结束比真正结束早 1 秒：有系统媒体控制的进度读数时由它决定（真正结束前 0.7 秒），不会在估计的结尾前就把正常的歌淡掉。"""
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    real_end = est + 1.0
    song_start = real_end - 200
    run(eng, clk, est - 8 - DT)
    assert not probe.wants                                  # 离结尾还远：不读
    fed = []

    def feed(t):
        if probe.wants and (not fed or t - fed[-1] >= 1.0):   # 识别线程每秒给一个新读数
            fed.append(t)
            probe.feed(gs("song1", t, t - song_start))
    run(eng, clk, est - 1.1 + 2 * DT, feed=feed)
    assert eng.xf.value == 1.0 and eng.xf_state == "idle"     # 按估计早该淡了；进度说还有 1.6 秒，不淡
    assert probe.wants[0][0] >= est - 8 - DT and probe.wants[0][1] is False   # 估计结束前 8 秒开始慢读
    run(eng, clk, real_end + 1, feed=feed, until=lambda t: eng.xf_state != "idle")
    b = begin_at(eng)
    assert real_end - OUT - audio.XF_MARGIN_POS - 1e-6 <= b <= real_end - OUT - audio.XF_MARGIN_POS + DT
    assert eng.xf_log[-1][2]["src"] == "pos"


def test_estimate_used_without_reading(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    run(eng, clk, est, until=lambda t: eng.xf_state != "idle")
    b = begin_at(eng)
    assert est - OUT - audio.XF_MARGIN_EST - 1e-6 <= b <= est - OUT - audio.XF_MARGIN_EST + DT
    assert eng.xf_log[-1][2]["src"] == "time"


def test_stale_reading_from_before_send_ignored(rig):
    """读数比这次发送还早（上一首的）：不拿来估计结束时间。"""
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    probe.feed(gs("song1", pb.sent_at - 1, 0.0))
    assert eng._xf_end_est(pb, clk.t, probe)[1] == "time"


# ---------- fading → 发送 → confirm → fade_in → idle ----------
def test_playlist_full_cycle(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    t = run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    assert eng.xf_state == "confirm" and sends[-1][1] == "2"
    assert sends[-1][2] == 0.0                              # 发出去的那一刻已经静音
    assert t - begin_at(eng) >= OUT - DT - 1e-6             # 淡了 0.6 秒
    ts = sends[-1][0]
    run(eng, clk, ts + 0.5)
    probe.feed(gs("song1", ts + 0.4, 199.0))                # 旧的那首：不算
    probe.feed(gs("song2 (Live)", ts + 0.45, 0.2))          # 版本不同：不算
    run(eng, clk, ts + 0.7)
    assert eng.xf_state == "confirm" and eng.xf.value == 0.0
    probe.feed(gs("song2", ts + 0.05, 0.0))                 # 比发送晚不到 0.1 秒：不算
    run(eng, clk, ts + 0.8)
    assert eng.xf_state == "confirm"
    probe.feed(gs("song2", ts + 0.8, 0.3))
    run(eng, clk, ts + 0.85)
    assert eng.xf_state == "fade_in"
    run(eng, clk, ts + 0.85 + audio.XF_IN_MS / 1000 + 2 * DT)
    assert eng.xf_state == "idle" and eng.xf.value == 1.0 and eng.backend.g == 1.0
    assert eng.current.track_end == pytest.approx((ts + 0.8 - 0.3) + 200 + audio.NETEASE_LOAD_SECS)   # 按进度重新校准
    u = unmutes(eng)[-1][2]
    assert u["why"] == "confirm" and u["muted"] < 1.0


def test_fade_in_takes_150ms_and_gain_rises_monotonically(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    ts = sends[-1][0]
    probe.feed(gs("song2", ts + 0.3, 0.1))
    run(eng, clk, ts + 1.0)
    gains = [g for t, g in eng.backend.hist if isinstance(g, float) and t >= ts]
    assert gains == sorted(gains) and gains[-1] == 1.0
    ramp = [g for g in gains if 0 < g < 1]
    assert 3 <= len(ramp) <= 6                               # 150 毫秒 ≈ 5 轮


def test_cap_forces_unmute_and_logs_info(rig, caplog):
    caplog.set_level(logging.INFO, logger="seamstress.audio")
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    mute_at = eng._xf_mute_at

    def feed(t):
        probe.feed(gs("外面的歌", t, 5.0))                   # 识别一直读得到，但一直是别的歌
    run(eng, clk, mute_at + audio.XF_CAP + 0.5, feed=feed)
    u = unmutes(eng)[-1][2]
    assert u["why"] == "timeout" and u["muted"] == pytest.approx(audio.XF_CAP, abs=DT + 1e-6)
    assert eng.xf_timeouts == 1 and eng.xf.value == 1.0
    rec = [r for r in caplog.records if "加载超时，可能放出别的歌" in r.getMessage()]
    assert len(rec) == 1 and rec[0].levelno == logging.INFO and "song2" in rec[0].getMessage() and "（2）" in rec[0].getMessage()


def test_time_confirm_when_nothing_readable(rig):
    eng, cfg, played, clk, probe, sends = rig
    eng._probe = False                                      # 读不到识别（Mac / Windows 读不到）
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    ts = sends[-1][0]
    run(eng, clk, ts + audio.XF_TIME_CONFIRM - 2 * DT)
    assert eng.xf_state == "confirm" and eng.xf.value == 0.0
    run(eng, clk, ts + audio.XF_TIME_CONFIRM + DT)
    assert unmutes(eng)[-1][2]["why"] == "time"


# ---------- 单曲循环 ----------
def loop_rig(rig):
    eng, cfg, played, clk, probe, sends = rig
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")
    real_end = est + 0.8
    s0 = real_end - 200

    def feed_s(t):
        probe.feed(gs("song5", t, min(200.0, t - s0)))
    run(eng, clk, est - 2, feed=feed_s)
    run(eng, clk, real_end, feed=feed_s, until=lambda t: eng.xf_state == "wait_leave")
    assert eng.xf_state == "wait_leave" and eng.xf.value == 0.0
    return eng, clk, probe, sends, real_end


def test_loop_waits_for_netease_to_leave_then_resends(rig):
    eng, cfg, played, clk, probe, sends = rig
    eng, clk, probe, sends, real_end = loop_rig(rig)
    n = len(sends)
    run(eng, clk, real_end + 0.1)
    assert len(sends) == n                                  # 还在这首：不重发（会被网易云忽略）
    probe.feed(gs("外面的歌", real_end + 0.15, 0.0))           # 网易云跳到了别的歌
    run(eng, clk, real_end + 0.2)
    assert len(sends) == n + 1 and sends[-1][1] == "5" and sends[-1][2] == 0.0 and eng.xf_state == "confirm"
    ts = sends[-1][0]
    run(eng, clk, ts + 0.6)
    assert eng.xf_state == "confirm"
    probe.feed(gs("song5", ts + 0.6, 0.2))
    run(eng, clk, ts + 0.65)
    assert eng.xf_state == "fade_in" and len(sends) == n + 1


def test_loop_netease_self_loop_confirms_without_resend(rig):
    eng, cfg, played, clk, probe, sends = rig
    eng, clk, probe, sends, real_end = loop_rig(rig)
    n = len(sends)
    run(eng, clk, real_end + 0.2)
    assert eng.xf_state == "wait_leave" and len(sends) == n
    probe.feed(gs("song5", real_end + 0.2, 0.15))           # 同一首、位置回到开头：网易云自己在单曲循环
    run(eng, clk, real_end + 0.25)
    assert eng.xf_state == "fade_in" and len(sends) == n


def test_loop_stopped_counts_as_left(rig):
    eng, cfg, played, clk, probe, sends = rig
    eng, clk, probe, sends, real_end = loop_rig(rig)
    n = len(sends)
    probe.feed(gs("song5", real_end + 0.1, 200.0, playing=False))
    run(eng, clk, real_end + 0.15)
    assert len(sends) == n + 1


def test_loop_forced_resend_then_resend_again_after_leaving(rig):
    """一直读到旧的那遍：有进度时结束后 0.35 秒强制重发；重发后还读到旧的那遍在放（被忽略了）、之后它离开 → 再发一次。"""
    eng, cfg, played, clk, probe, sends = rig
    eng, clk, probe, sends, real_end = loop_rig(rig)
    n = len(sends)
    end = eng._xf_end
    run(eng, clk, end + audio.XF_LEAVE_AFTER_POS - DT)
    assert len(sends) == n
    run(eng, clk, end + audio.XF_LEAVE_AFTER_POS + DT)
    assert len(sends) == n + 1
    ts = sends[-1][0]
    probe.feed(gs("song5", ts + 0.2, 199.9))                 # 旧的那遍还在（重发被忽略）
    run(eng, clk, ts + 0.25)
    assert len(sends) == n + 1
    probe.feed(gs("外面的歌", ts + 0.5, 0.0))
    run(eng, clk, ts + 0.55)
    assert len(sends) == n + 2 and eng.xf_state == "confirm"


def test_loop_no_resend_again_when_left_before_send(rig):
    """强制重发时网易云已经离开了（读到的一直是别的歌 = 我们的那首还在加载）：不要再发（可能把加载打断）。"""
    eng, cfg, played, clk, probe, sends = rig
    eng, clk, probe, sends, real_end = loop_rig(rig)
    n = len(sends)
    probe.feed(gs("外面的歌", real_end + 0.1, 0.0))
    run(eng, clk, real_end + 0.2)
    assert len(sends) == n + 1
    ts = sends[-1][0]
    for k in range(1, 8):
        probe.feed(gs("外面的歌", ts + 0.25 * k, 0.25 * k))
        run(eng, clk, ts + 0.25 * k + DT)
    assert len(sends) == n + 1


def test_loop_title_only_forces_after_1_2s(rig):
    """只有窗口标题（没有进度）：静音后 1.2 秒还没看到离开就强制重发；标题不能单独确认循环（同名），要看到离开过。"""
    eng, cfg, played, clk, probe, sends = rig
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")

    def feed(t):
        probe.feed(Reading("title", title="song5 - 歌手", window="song5 - 歌手", at=t))
    run(eng, clk, est + 1, feed=feed, until=lambda t: eng.xf_state == "wait_leave")
    mute = eng._xf_mute_at
    n = len(sends)
    run(eng, clk, mute + audio.XF_LEAVE_FORCE - DT, feed=feed)
    assert len(sends) == n
    run(eng, clk, mute + audio.XF_LEAVE_FORCE + DT, feed=feed)
    assert len(sends) == n + 1 and eng.xf_state == "confirm"
    run(eng, clk, mute + 3.0, feed=feed)
    assert eng.xf_state == "confirm"                         # 同名标题 + 没看到离开：不当确认
    run(eng, clk, mute + audio.XF_CAP + 0.1, feed=feed)
    assert unmutes(eng)[-1][2]["why"] == "timeout"


def test_loop_mac_time_only(rig, monkeypatch):
    eng, cfg, played, clk, probe, sends = rig
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng._probe = None
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")
    n = len(sends)
    run(eng, clk, est + 6, until=lambda t: eng.xf_state == "idle" and eng.xf_log and eng.xf.value == 1.0 and unmutes(eng))
    assert eng._probe is None                               # Mac 不起识别
    assert [s[0] - est for s in sends[n:]] == pytest.approx(list(audio.XF_LOOP_RESEND), abs=DT + 1e-6)
    assert unmutes(eng)[-1][2]["why"] == "time" and unmutes(eng)[-1][2]["muted"] <= audio.XF_CAP


# ---------- 打断：暂停 / 跳歌 / 换场景 / 停止 ----------
def test_pause_freezes_and_resume_shifts(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    ts, mute = sends[-1][0], eng._xf_mute_at
    run(eng, clk, ts + 1.0)
    eng._pause()
    h = len(eng.backend.hist)
    probe.feed(gs("song2", clk.t + 0.1, 0.3))               # 暂停前后的读数：继续之后不算
    run(eng, clk, clk.t + 30)
    assert len(eng.backend.hist) == h and eng.xf_state == "confirm" and eng.xf.value == 0.0   # 暂停中增益不动
    eng.paused_at = clk.t - 30
    eng._resume()
    assert eng._xf_mute_at == pytest.approx(mute + 30) and eng._xf_sent_at == pytest.approx(ts + 30)
    run(eng, clk, clk.t + 0.5)
    assert eng.xf_state == "confirm"                        # 暂停前的读数不当确认
    probe.feed(gs("song2", clk.t, 1.3))
    run(eng, clk, clk.t + 0.1)
    assert eng.xf_state == "fade_in"


def test_jump_during_mute_confirms_new_song_cap_not_extended(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    mute = eng._xf_mute_at
    run(eng, clk, clk.t + 1.0)
    eng._cmd_jump("rift", "3")
    assert sends[-1][1] == "3" and sends[-1][2] == 0.0 and eng.xf_state == "confirm" and eng._xf_want == "3"
    probe.feed(gs("song2", clk.t + 0.5, 0.2))               # 上一首（我们后来不要了）：不算
    run(eng, clk, mute + audio.XF_CAP + 0.1)
    assert eng._xf_mute_at == mute and unmutes(eng)[-1][2]["why"] == "timeout"


@pytest.mark.parametrize("fade", [False, True])
def test_handoff_during_transition(rig, fade):
    """阶段变了：静音后先问 _handoff，换场景就确认新场景那首。music_fade 开着：确认后 xf 直接回 1，由 music 的淡入出声（不叠两层）。"""
    eng, cfg, played, clk, probe, sends = rig
    cfg.general["music_fade"] = fade
    eng.library.tracks["champ_select"] = ["7"]
    pb, est = start(eng, cfg, clk)
    run(eng, clk, clk.t + cfg.general["fade_out_ms"] / 1000 + 0.1)     # 开场的 music 淡入走完
    eng.handoff_target = lambda cur: cfg.moments["champ_select"]
    run(eng, clk, est + 5, until=lambda t: sends[-1][1] == "7")
    assert eng.xf_state == "confirm" and eng._xf_want == "7" and sends[-1][2] == 0.0
    ts = sends[-1][0]
    run(eng, clk, ts + 0.4)
    assert eng.xf_state == "confirm" and eng.xf.value == 0.0
    t_conf = clk.t
    probe.feed(gs("song7", ts + 0.4, 0.2))
    run(eng, clk, ts + 0.45)
    assert eng.current.cfg.id == "champ_select"
    run(eng, clk, t_conf + cfg.general["fade_out_ms"] / 1000 + 0.3)
    after = [g for t, g in eng.backend.hist if isinstance(g, float) and t >= t_conf - DT]
    assert after == sorted(after) and after[-1] == 1.0
    steps = [b - a for a, b in zip(after, after[1:])]
    if fade:
        assert eng.xf.value == 1.0 and max(steps) < 0.1     # music 慢慢淡入（不是 xf 的 150 毫秒）
        assert len([g for g in after if 0 < g < 1]) > 10
    else:
        assert len([g for g in after if 0 < g < 1]) <= 6    # 只走 xf 的 150 毫秒


def test_stop_during_mute_keeps_silent_then_pauses(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    h = len(eng.backend.hist)
    eng._begin_stop(notify=False)
    assert eng.xf_state == "idle" and eng.xf.value == 0.0
    run(eng, clk, clk.t + 1.0)
    later = [g for t, g in eng.backend.hist[h:]]
    assert all(g == 0.0 for g in later if isinstance(g, float))
    assert eng.current is None and eng.backend.pauses == 1 and eng.ext_restore_at


def test_new_playback_resets_xf_and_forces_gain(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    eng._begin_stop(notify=False)
    run(eng, clk, clk.t + 0.5)
    assert eng.current is None and eng.xf.value == 0.0
    eng._cmd_play(cfg.moments["rift"])                       # _start_external：复位
    assert eng.xf.value == 1.0 and eng._xf_force
    run(eng, clk, clk.t + 0.1)
    assert eng.backend.g == 1.0


def test_silence_check_and_guard_skip_during_transition(rig, monkeypatch):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    cur = eng.current
    eng.levels_ok = True
    cur.last_sound = cur.started_at = clk.t - 60
    eng._check_silence(cur, clk.t)
    assert not eng.bad_songs
    monkeypatch.setattr(netease, "now_playing_title", lambda: (_ for _ in ()).throw(AssertionError("过渡中不读")))
    cur.guard_at = 0
    eng._tarot_guard(cur, clk.t)


# ---------- 增益 ----------
def _cycle(eng, cfg, clk, probe, sends):
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    ts = sends[-1][0]
    probe.feed(gs("song2", ts + 0.4, 0.1))
    run(eng, clk, ts + 1.5)


def test_volume_zero_is_zero_throughout(rig):
    eng, cfg, played, clk, probe, sends = rig
    cfg.general["music_volume_ext"] = 0.0
    _cycle(eng, cfg, clk, probe, sends)
    assert all(g == 0.0 for t, g in eng.backend.hist if isinstance(g, float))
    assert eng.backend.restores == 0


def test_gain_never_above_base(rig):
    eng, cfg, played, clk, probe, sends = rig
    cfg.general["music_volume_ext"] = 0.3
    _cycle(eng, cfg, clk, probe, sends)
    gs_ = [g for t, g in eng.backend.hist if isinstance(g, float)]
    assert max(gs_) <= 0.3 + 1e-9 and 0.0 in gs_ and gs_[-1] == pytest.approx(0.3)
    assert eng.backend.restores == 0                         # 基础增益 < 1：不放开（照旧按滑条管着）


def test_windows_untouched_releases_after_transition(rig, monkeypatch):
    """Windows、播放器音量 100%、不淡入淡出（平时不碰播放器音量）：过渡完 ext_restore 放开，之后不再碰。"""
    eng, cfg, played, clk, probe, sends = rig
    monkeypatch.setattr(audio.sys, "platform", "win32")
    _cycle(eng, cfg, clk, probe, sends)
    assert eng.backend.restores == 1 and eng.backend.hist[-1][1] == "restore"
    h = len(eng.backend.hist)
    run(eng, clk, clk.t + 5)
    assert len(eng.backend.hist) == h


def test_backup_failure_means_no_mute(rig, caplog):
    caplog.set_level(logging.WARNING, logger="seamstress.audio")
    eng, cfg, played, clk, probe, sends = rig
    eng.backend = RecBackend(clk, fail_backup=True)
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    assert sends[-1][1] == "2" and eng.xf.value == 1.0 and eng.backend.g == 1.0
    assert any("写不了音量备份" in r.getMessage() for r in caplog.records)


def test_music_fade_ramp_blocks_transition_start(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    eng.music.value, eng.music.target = 0.5, 1.0
    eng.music.rate = 0.0                                     # 假装 music 还在淡（不走）
    run(eng, clk, est + 0.5)
    assert eng.xf_state == "idle" and eng.xf.value == 1.0


def test_spotify_and_stream_only_untouched(rig):
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    pb.netease = None                                       # Spotify / Apple Music
    assert not eng._xf_handles(pb)
    run(eng, clk, pb.track_end)
    assert not eng.xf_log and eng.xf.value == 1.0


def test_queued_scene_change_mid_fade_sends_only_new_scene(rig):
    """淡出中来了换场景（music_fade 开着：先排队 pending）：静音后不再发同场景的下一首，等新场景那首发出去再确认它。"""
    eng, cfg, played, clk, probe, sends = rig
    cfg.general["music_fade"] = True
    eng.library.tracks["champ_select"] = ["7"]
    pb, est = start(eng, cfg, clk)
    run(eng, clk, est, until=lambda t: eng.xf_state == "fading")
    n = len(sends)
    eng._cmd_play(cfg.moments["champ_select"])
    assert eng.pending is not None
    run(eng, clk, clk.t + 1.5)
    assert [s[1] for s in sends[n:]] == ["7"] and sends[-1][2] == 0.0
    assert eng.xf_state == "confirm" and eng._xf_want == "7"
