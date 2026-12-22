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
    """估计的结束比真正结束早 1 秒：有系统媒体控制的进度读数时由它决定（真正结束前 0.6 秒 = 0.5 秒淡出 + 0.1 秒余量），不会在估计的结尾前就把正常的歌淡掉。"""
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    real_end = est + 1.0
    song_start = real_end - 200
    run(eng, clk, pb.sent_at + audio.XF_WATCH + DT)
    assert probe.wants                                      # 复审 3：刚发出去时读几秒，看它什么时候开始放
    probe.wants.clear()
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
    assert t - begin_at(eng) >= OUT - DT - 1e-6             # 淡了 0.5 秒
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
    assert eng.xf_state == "wait_leave"                     # 复审 4：一个进度读数不信（可能是卡住的 timeline）
    probe.feed(gs("song5", real_end + 0.32, 0.27))          # 第二个读数对得上、位置往前走了
    run(eng, clk, real_end + 0.34)
    assert eng.xf_state == "fade_in" and len(sends) == n and unmutes(eng)[-1][2]["why"] == "confirm"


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
    """只有窗口标题（没有进度）：静音后 1.2 秒还没看到离开就强制重发；标题不能单独确认循环（同名），要看到离开过，
    或者（复审 3）读数晚于「旧的那遍一定放完了」的时刻：只靠时间估计时 = 估计结束后 3.3 秒（这里在 4 秒上限之前）。"""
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
    assert eng._xf_old_after_send                            # 复审 3：强制重发、没看到离开 → 之后看到离开要再发一次
    end = eng._xf_end
    assert eng._xf_src == "time"
    run(eng, clk, end + audio.XF_LEAVE_SURE_TIME - DT, feed=feed)
    assert eng.xf_state == "confirm"                         # 同名标题 + 没看到离开 + 旧的那遍可能还在：不当确认
    run(eng, clk, mute + audio.XF_CAP + 0.1, feed=feed)
    u = unmutes(eng)[-1]
    assert u[2]["why"] == "confirm" and end + audio.XF_LEAVE_SURE_TIME <= u[1] < mute + audio.XF_CAP
    assert eng.xf_timeouts == 0


def test_loop_title_only_onset_estimate_confirms_after_end_plus_1s(rig):
    """复审 3：只有窗口标题，但结束时间来自出声时刻（可信）：结束后 1 秒以后读到这首就确认（网易云停下 / 自己从头放，标题看不出离开）。"""
    eng, cfg, played, clk, probe, sends = rig
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")
    pb.onset = clk.t + 0.4                                   # 听到了出声
    real_end = pb.onset + 200

    def feed(t):
        probe.feed(Reading("title", title="song5 - 歌手", window="song5 - 歌手", at=t))
    run(eng, clk, real_end + 1, feed=feed, until=lambda t: eng.xf_state == "wait_leave")
    assert eng._xf_src == "onset" and eng._xf_end == pytest.approx(real_end)
    run(eng, clk, real_end + audio.XF_LEAVE_SURE - DT, feed=feed)
    assert eng.xf_state == "confirm"
    run(eng, clk, real_end + audio.XF_LEAVE_SURE + 2 * DT, feed=feed)
    assert unmutes(eng)[-1][2]["why"] == "confirm" and eng.xf_timeouts == 0


def test_loop_title_only_forced_then_leave_resends_again(rig):
    """复审 3：强制重发被忽略（旧的那遍还在），之后标题变了（离开）→ 再发一次，再读到这首就确认（看到离开过）。"""
    eng, cfg, played, clk, probe, sends = rig
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")
    title = ["song5 - 歌手"]

    def feed(t):
        probe.feed(Reading("title", title=title[0], window=title[0], at=t))
    run(eng, clk, est + 1, feed=feed, until=lambda t: eng.xf_state == "wait_leave")
    mute = eng._xf_mute_at
    n = len(sends)
    run(eng, clk, mute + audio.XF_LEAVE_FORCE + DT, feed=feed)
    assert len(sends) == n + 1
    title[0] = "外面的歌 - 别人"
    run(eng, clk, clk.t + 0.1, feed=feed)
    assert len(sends) == n + 2 and eng._xf_left
    title[0] = "song5 - 歌手"
    run(eng, clk, clk.t + 0.1, feed=feed)
    assert unmutes(eng)[-1][2]["why"] == "confirm"


def test_loop_mac_time_only(rig, monkeypatch):
    eng, cfg, played, clk, probe, sends = rig
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    eng._probe = None
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")
    n = len(sends)
    run(eng, clk, est + 6, until=lambda t: eng.xf_state == "idle" and eng.xf_log and eng.xf.value == 1.0 and unmutes(eng))
    assert eng._probe is None                               # Mac 不起识别
    lo, hi, every = audio.XF_LOOP_TRAIN
    train = [lo + every * k for k in range(int(round((hi - lo) / every)) + 1)]
    # 复审 1(b)：估计结束后 0.3 秒第一次重发，之后静音中 0.6–2.4 秒每 0.3 秒再发
    assert [s[0] - est for s in sends[n:]] == pytest.approx([audio.XF_LOOP_RESEND] + train, abs=DT + 1e-6)
    assert all(s[2] == 0.0 for s in sends[n:])
    u = unmutes(eng)[-1]
    assert u[2]["why"] == "time" and u[2]["muted"] <= audio.XF_CAP
    # 复审 1(a)：恢复音量后 1 秒再补发一次
    m = len(sends)
    run(eng, clk, u[1] + audio.XF_RELOOP_AFTER - DT)
    assert len(sends) == m
    run(eng, clk, u[1] + audio.XF_RELOOP_AFTER + DT)
    assert len(sends) == m + 1 and sends[-1][1] == "5" and sends[-1][2] == 1.0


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


# ---------- 第一轮复审（5 分）后补的确定性用例 ----------
def test_stale_position_guard_old_tail_never_confirms_loop(rig):
    """复审 7：单曲循环重发后读到同一首、在放、进度也「可信」（两次对得上、往前走），但位置比发送以来的时间多出 1.5 秒以上
    = 旧的那遍的尾巴 / 卡住的 timeline：绝不确认。把 _xf_confirms 改成任何位置都收的话这条会失败。"""
    eng, cfg, played, clk, probe, sends = rig
    eng, clk, probe, sends, real_end = loop_rig(rig)
    probe.feed(gs("外面的歌", real_end + 0.15, 0.0))
    run(eng, clk, real_end + 0.2)
    assert eng.xf_state == "confirm"
    ts = sends[-1][0]
    for k in range(1, 6):                                   # 两两对得上、往前走，但开始时刻在发送之前 3 秒
        at = ts + 0.25 * k
        probe.feed(gs("song5", at, (at - ts) + 3.0))
        run(eng, clk, at + DT)
        assert eng.xf_state == "confirm", k
    at = ts + 1.6
    run(eng, clk, at)
    assert eng.xf_state == "confirm"
    probe.feed(gs("song5", at, 0.3))                        # 看到过离开 + 位置合理：一个读数就确认
    run(eng, clk, at + DT)
    assert eng.xf_state == "fade_in" and unmutes(eng)[-1][2]["why"] == "confirm"


def test_pre_pause_readings_ignored_after_resume(rig):
    """复审 7：暂停中读到的（在继续之前的）读数，就算比（往后挪过的）发送时间晚，也不拿来确认。
    去掉 _xf_ignore_before 的话这条会失败。"""
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    ts = sends[-1][0]
    run(eng, clk, ts + 0.5)
    eng._pause()
    clk.t += 30
    probe.feed(gs("song2", clk.t - 0.2, 0.3))               # 暂停中读到的：at = 发送 + 30.3 秒（挪过以后比发送晚）
    eng._resume()
    assert eng._xf_sent_at == pytest.approx(ts + 30, abs=DT)
    assert probe.r.at >= eng._xf_sent_at + 0.1 and probe.r.at < eng._xf_ignore_before
    run(eng, clk, clk.t + 0.3)
    assert eng.xf_state == "confirm" and eng.xf.value == 0.0
    probe.feed(gs("song2", clk.t, 0.4))
    run(eng, clk, clk.t + DT)
    assert eng.xf_state == "fade_in"


def test_frozen_timeline_position_not_trusted(rig):
    """复审 4：timeline 卡住（位置不动、last_updated_time 不更新）：进度不拿来估计结束，单曲循环里位置 ≤ 1 秒也不当成网易云自己从头放。"""
    eng, cfg, played, clk, probe, sends = rig
    eng.library.tracks["lobby"] = ["5"]
    pb, est = start(eng, cfg, clk, "lobby")
    stamp = pb.sent_at + 1.0

    def feed(t):
        probe.feed(gs("song5", t, 0.2, dur=200.0) if False else
                   Reading("gsmtc", title="song5", artist="", playing=True, position=0.2, duration=200.0, pos_at=stamp, at=t))
    run(eng, clk, est + 1, feed=feed, until=lambda t: eng.xf_state != "idle")
    assert eng._xf_src == "time"                            # 不按「还剩 199.8 秒」的进度一直不淡
    run(eng, clk, clk.t + 0.5, feed=feed, until=lambda t: eng.xf_state == "wait_leave")
    n = len(sends)
    run(eng, clk, clk.t + 0.5, feed=feed)
    assert eng.xf_state == "wait_leave" and len(sends) == n    # 位置 0.2 也不当「自己从头放」直接确认

    # 「现在」当 last_updated_time：位置不动、推出来的开始时刻一直在漂 → 也不信
    r1 = Reading("gsmtc", title="song5", playing=True, position=0.2, duration=200.0, pos_at=clk.t, at=clk.t)
    r2 = Reading("gsmtc", title="song5", playing=True, position=0.2, duration=200.0, pos_at=clk.t + 0.5, at=clk.t + 0.5)
    eng._gs_hist[:] = [r1, r2]
    assert not eng._pos_trusted(r2)


def test_position_end_clamped_to_track_end(rig):
    """复审 4：按进度算的结束最多比 track_end 晚 0.5 秒（系统媒体控制的时长比歌库长时不会一直不淡出）。"""
    eng, cfg, played, clk, probe, sends = rig
    pb, est = start(eng, cfg, clk)
    s0 = pb.sent_at + 0.3

    def feed(t):
        probe.feed(gs("song1", t, t - s0, dur=202.8))       # 歌库 200 秒，系统媒体控制说 202.8 秒（3 秒内还算同一首）
    run(eng, clk, est - 1, feed=feed)
    end, src = eng._xf_end_est(pb, clk.t, probe)
    assert src == "pos" and end == pytest.approx(pb.track_end + audio.XF_POS_CLAMP)
    assert pb.track_end == pytest.approx(s0 + 200 + audio.NETEASE_LOAD_SECS, abs=0.01)   # 按读到的开始时刻重新定


def test_pause_with_queued_scene_change_sends_on_resume(rig, caplog):
    """复审 6：静音过渡里排着换场景（music_fade，还没发新场景的歌，要确认的歌 = 空）时暂停：排队的被取消，
    继续后照常接这个场景的下一首并确认，4 秒上限从继续那一刻重新算，不会拿空歌名撞上限再放出声。"""
    caplog.set_level(logging.INFO, logger="seamstress.audio")
    eng, cfg, played, clk, probe, sends = rig
    cfg.general["music_fade"] = True
    eng.library.tracks["champ_select"] = ["7"]
    pb, est = start(eng, cfg, clk)
    run(eng, clk, est, until=lambda t: eng.xf_state == "fading" and eng.xf.value < 0.15)
    eng._cmd_play(cfg.moments["champ_select"])              # 快静音时才来：先静音、新场景还在排队（music 淡出中）
    assert eng.pending is not None
    run(eng, clk, clk.t + 2, until=lambda t: eng.xf_state == "confirm")
    assert eng.xf_state == "confirm" and eng._xf_want is None and eng.pending is not None
    n = len(sends)
    eng._pause()
    assert eng.pending is None and eng.xf_state == "fading" and eng.music.value == 1.0
    clk.t += 10
    eng._resume()
    t0 = clk.t
    run(eng, clk, t0 + 0.2)
    assert len(sends) == n + 1 and sends[-1][1] == "2" and sends[-1][2] == 0.0 and eng._xf_want == "2"
    assert eng._xf_mute_at == pytest.approx(t0, abs=DT)
    run(eng, clk, t0 + 2.8)
    assert eng.xf_state == "confirm" and eng.xf.value == 0.0      # 还没认出来：静音（暂停前的 10 秒不算进 4 秒上限）
    run(eng, clk, t0 + 3.5)
    assert unmutes(eng)[-1][2]["why"] == "time" and eng.xf_timeouts == 0   # 读不到识别：发送后 3 秒按时间恢复
    assert not [r for r in caplog.records if "加载超时" in r.getMessage()]
