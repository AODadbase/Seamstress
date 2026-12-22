"""PR D 第二轮复审：歌里的安静段 / 开头安静 / Mac 暂停 / 补发安全阀 / 换歌作废补发 / 用户自己暂停 / Mac 出声即恢复（默认关）。

确定性用例，假时钟。Mac 的音量表用 ScriptMac：按 0.03 秒一个采样，从上次读到现在（暂停中不读时 tap 会攒着，和真的一样）。
"""
import logging
import random

import pytest

from seamstress import audio, netease
from tests import test_xfade_fuzz as F
from tests.test_engine import fake_clock, make
from tests.test_xfade_engine import FakeProbe, RecBackend, gs, run, unmutes

DT = audio.TICK


class ScriptMac(RecBackend):
    """Mac：音量表读 tap 增益之前的值。loud(t) 说 t 这一刻网易云有没有声。"""
    METERS_PRE_GAIN = True

    def __init__(self, clk, loud):
        super().__init__(clk)
        self.loud, self.last = loud, None

    def music_levels(self, external, now):
        t0 = now - DT if self.last is None else self.last
        self.last = now
        n = max(1, int(round((now - t0) / DT)))
        return [(t, 0.2 if self.loud(t) else 0.0) for t in (now - DT * k for k in range(n - 1, -1, -1))]


@pytest.fixture
def mac(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    clk = fake_clock(monkeypatch)
    monkeypatch.setattr(audio.random, "choice", lambda xs: xs[0])
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    sends = []
    monkeypatch.setattr(netease, "play", lambda kind, id_: sends.append((clk.t, id_)))
    state = {"loud": lambda t: True}
    eng.backend = ScriptMac(clk, lambda t: state["loud"](t))
    eng._probe = False
    return eng, cfg, clk, sends, state


def _dur(eng, pb):
    return float(eng.library.dur(pb.song))


# ---------- 1(b)：补发之后过了 1 秒以上才开始的没声 = 歌里的安静段，不当出声 ----------
def test_quiet_gap_long_after_resend_not_taken_as_onset(mac):
    eng, cfg, clk, sends, state = mac
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    t0 = clk.t
    state["loud"] = lambda t: t >= t0 + 0.8                   # 发送后 0.8 秒开始出声
    run(eng, clk, t0 + 3)
    assert pb.onset == pytest.approx(t0 + 0.8, abs=DT + 1e-6)
    te = pb.track_end
    # 又发了一次（网易云在放这首：忽略），1.5 秒后歌里有 0.3 秒安静。普通发送和按时间的补发都一样不认
    for raw in (False, True):
        t1 = clk.t + 20
        run(eng, clk, t1)
        eng._onset_arm(pb, clk.t, raw=raw)
        state["loud"] = lambda t, t1=t1: not (t1 + 1.5 <= t < t1 + 1.8)
        run(eng, clk, t1 + 5)
        assert pb.track_end == te and pb.onset == pytest.approx(t0 + 0.8, abs=DT + 1e-6)
        assert not pb.onset_armed


def test_quiet_gap_soon_after_send_still_counts(mac):
    """对照：发送后不久开始没声（网易云切过去在加载）→ 照样认出声时刻（发送不是 raw 的普通发送）。"""
    eng, cfg, clk, sends, state = mac
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    t0 = clk.t
    state["loud"] = lambda t: not (t0 + 0.3 <= t < t0 + 1.2)  # 旧的还响 0.3 秒，然后没声，1.2 秒出声
    run(eng, clk, t0 + 3)
    assert pb.onset == pytest.approx(t0 + 1.2, abs=DT + 1e-6) and pb.onset_cut


# ---------- 3：歌开头有安静段时，出声时刻晚了 → 按「没声开始 + 1 秒」封顶 ----------
def test_silent_intro_caps_onset_based_start(mac):
    eng, cfg, clk, sends, state = mac
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    t0 = clk.t
    state["loud"] = lambda t: t >= t0 + 2.2                   # 加载 0.6 秒 + 开头 1.6 秒没声
    run(eng, clk, t0 + 4)
    assert pb.onset == pytest.approx(t0 + 2.2, abs=DT + 1e-6)
    start = pb.track_end - _dur(eng, pb) - audio.NETEASE_LOAD_SECS
    assert start == pytest.approx(pb.onset_q + audio.XF_ONSET_INTRO, abs=1e-6) and start < pb.onset
    end, src = eng._xf_end_est(pb, clk.t, None)
    assert src == "onset" and end == pytest.approx(start + _dur(eng, pb))


def test_raw_resend_during_silence_anchors_at_quiet_start(mac):
    """按时间补发、补发那一刻已经没声（可能是这首开头的安静段，补发被忽略了）：开始时刻按没声开始算（只早不晚）。
    在放的时候（idle）这种出声最多把开始时刻往后挪 XF_RAW_LATER 秒。"""
    eng, cfg, clk, sends, state = mac
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    t0 = clk.t
    state["loud"] = lambda t: t >= t0 + 0.5
    run(eng, clk, t0 + 3)
    # 往后挪太多（> 1 秒）：不认
    t1 = clk.t
    te = pb.track_end
    state["loud"] = lambda t: t < t1 or t >= t1 + 0.7
    run(eng, clk, t1 + DT)
    eng._onset_arm(pb, clk.t, raw=True)
    run(eng, clk, t1 + 2)
    assert pb.track_end == te and not pb.onset_was_raw
    # 往后挪 ≤ 1 秒：认，开始时刻 = 没声开始
    t2 = clk.t
    eng._anchor(pb, t2 - 0.5)
    state["loud"] = lambda t: t < t2 or t >= t2 + 0.7
    run(eng, clk, t2 + DT)
    eng._onset_arm(pb, clk.t, raw=True)
    q0 = clk.t
    run(eng, clk, t2 + 2)
    assert pb.onset_was_raw and not pb.onset_cut
    assert eng._onset_start(pb) == pytest.approx(pb.onset_q, abs=1e-6) and pb.onset_q <= q0 + DT + 1e-6
    assert pb.track_end == pytest.approx(pb.onset_q + _dur(eng, pb) + audio.NETEASE_LOAD_SECS)


# ---------- 1(a)：恢复后的没声监视只看到「旧的那遍一定放完了」为止 ----------
def test_silence_watch_closes_when_old_pass_surely_over(mac):
    eng, cfg, clk, sends, state = mac
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    now = clk.t + 50
    clk.t = now
    eng._xf_state, eng._xf_loop, eng._xf_want, eng._xf_src = "confirm", True, "5", "onset"
    eng._xf_end, eng._xf_mute_at, eng._xf_sent_at = now - 2.0, now - 3.0, now - 1.5
    eng._xf_fade_in(now, "time")
    assert eng._mq_sid == "5"
    assert eng._mq_until == pytest.approx(min(now + audio.XF_FADE_WATCH, now - 2.0 + audio.XF_LEAVE_SURE_TIME + audio.XF_MQ_LATE))
    run(eng, clk, now + 0.5)
    assert eng.xf_state == "idle"
    # 关了之后（新的一遍里 2–9 秒处）的安静段：不补发、不改 track_end
    te = pb.track_end
    t1 = eng._mq_until + 1
    run(eng, clk, t1)
    n = len(sends)
    state["loud"] = lambda t: not (t1 <= t < t1 + 0.4)
    run(eng, clk, t1 + 2)
    assert pb.track_end == te and not eng._mq_shots and len(sends) == n


# ---------- 2：Mac 暂停 ----------
def test_mac_pause_buffered_silence_does_not_reanchor(mac):
    """暂停中 tap 攒下的没声、继续时网易云从没声淡入（0.3 秒）：不当成旧的那遍放完 / 出声前的没声。
    track_end、没声监视、补发时刻都只按暂停的时长往后挪。"""
    eng, cfg, clk, sends, state = mac
    eng.library.tracks["lobby"] = ["5"]
    eng._cmd_play(cfg.moments["lobby"])
    pb = eng.current
    t0 = clk.t
    state["loud"] = lambda t: t >= t0 + 0.5
    run(eng, clk, t0 + 4)
    # 刚恢复：没声监视开着，恢复后的补发刚发过（出声时刻在等）
    now = clk.t
    eng._mq_until, eng._mq_sid = now + 5, "5"
    pb.reloop_at = now + 2
    eng._onset_arm(pb, now, raw=True)
    te, until, rel = pb.track_end, eng._mq_until, pb.reloop_at
    run(eng, clk, now + 0.5)
    eng._pause()
    p0 = clk.t
    state["loud"] = lambda t: t < p0 or t >= p0 + 3.0 + 0.3   # 暂停 3 秒，继续后 0.3 秒淡入
    run(eng, clk, p0 + 3.0)
    eng._resume()
    gap = clk.t - p0
    run(eng, clk, clk.t + 3)
    assert pb.track_end == pytest.approx(te + gap)
    assert eng._mq_until == pytest.approx(until + gap) and not eng._mq_shots
    assert pb.reloop_at in (0.0, pytest.approx(rel + gap))
    assert pb.onset == pytest.approx(t0 + 0.5 + gap, abs=DT + 1e-6)     # 出声时刻也只平移（没被继续时的淡入改掉）


def test_mac_tap_drained_while_paused(mac):
    eng, cfg, clk, sends, state = mac
    eng._cmd_play(cfg.moments["rift"])
    run(eng, clk, clk.t + 2)
    eng._pause()
    run(eng, clk, clk.t + 5)
    assert eng.backend.last == pytest.approx(clk.t - DT, abs=DT + 1e-6)   # 暂停中照样取走（不攒到继续以后）


# ---------- 6：发了别的歌 → 给上一首的补发作废 ----------
def test_other_song_send_clears_post_unmute_resends(rig_win):
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    now = clk.t
    eng._mq_until, eng._mq_shots, eng._mq_sid, pb.reloop_at = now + 5, [now + 1], pb.song, now + 1
    eng._netease_play(pb)                                   # 同一首（单曲循环重发）：不作废
    assert eng._mq_shots and pb.reloop_at
    eng._cmd_jump("rift", "2")                              # 播放列表点了别的歌
    assert eng.current.song == "2"
    assert not eng._mq_shots and eng._mq_until == 0.0 and eng.current.reloop_at == 0.0 and eng._mq_sid is None
    n = len(sends)
    run(eng, clk, now + 6)
    assert not [s for s in sends[n:] if s[1] == "1"]        # 旧那首不会再被补发


def test_scene_change_new_song_clears_post_unmute_resends(rig_win):
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    now = clk.t
    eng._mq_until, eng._mq_shots, eng._mq_sid, pb.reloop_at = now + 5, [now + 1], pb.song, now + 1
    eng._cmd_play(cfg.moments["baron"])
    assert eng.current.song == "9"
    assert not eng._mq_shots and eng._mq_until == 0.0 and eng._mq_sid is None
    n = len(sends)
    run(eng, clk, now + 6)
    assert not [s for s in sends[n:] if s[1] == "1"]


@pytest.fixture
def rig_win(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    clk = fake_clock(monkeypatch)
    monkeypatch.setattr(audio.random, "choice", lambda xs: xs[0])
    monkeypatch.setattr(audio.sys, "platform", "win32")
    sends = []
    monkeypatch.setattr(netease, "play", lambda kind, id_: sends.append((clk.t, id_)))
    eng.backend = RecBackend(clk)
    probe = FakeProbe()
    eng._probe = probe
    return eng, cfg, clk, probe, sends


# ---------- 7：用户自己在网易云里暂停了：恢复后的补发不把它放起来 ----------
@pytest.mark.parametrize("playing", [False, True, None])
def test_silence_watch_does_not_unpause_user_paused_netease(rig_win, caplog, playing):
    caplog.set_level(logging.INFO, logger="seamstress.audio")
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    run(eng, clk, clk.t + 10)
    now = clk.t
    eng._mq_shots, eng._mq_at, eng._mq_sid = [now + 0.35, now + 0.65], now - 0.1, pb.song
    if playing is not None:
        probe.feed(gs("song1", now, 50.0, playing=playing))   # 新鲜读数：停在歌中间（False）/ 在放（True）
    n = len(sends)
    run(eng, clk, now + 1)
    if playing is False:
        assert len(sends) == n and not eng._mq_shots
        assert any("被暂停在歌中间" in r.getMessage() for r in caplog.records)
    else:
        assert len(sends) == n + 2                          # 没有新鲜读数 / 在放：照旧补发


def test_paused_at_song_end_is_not_user_pause(rig_win):
    """网易云放完自己停下（位置在结尾）：不算用户暂停，照旧补发。"""
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    run(eng, clk, clk.t + 10)
    now = clk.t
    eng._mq_shots, eng._mq_at, eng._mq_sid = [now + 0.35], now - 0.1, pb.song
    probe.feed(gs("song1", now, 199.9, playing=False))
    n = len(sends)
    run(eng, clk, now + 1)
    assert len(sends) == n + 1


# ---------- 5：补发把在放的这首打回开头 → 这次运行里不再按时间补发 ----------
def _playing_readings(eng, probe, clk, start):
    for dt in (0.0, 0.5):
        t = clk.t + dt
        probe.feed(gs("song1", t, t - start))
        eng._gs_note(probe)


def test_resend_restart_trips_safety_valve(rig_win, caplog):
    caplog.set_level(logging.INFO, logger="seamstress.audio")
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    start = clk.t + 1.0
    run(eng, clk, start + 30)
    _playing_readings(eng, probe, clk, start)
    run(eng, clk, clk.t + 0.6)
    pb.reloop_at = clk.t                                    # 恢复后的补发（同一首）
    n = len(sends)
    run(eng, clk, clk.t + DT)
    assert len(sends) == n + 1 and eng._rs_check is not None
    ts = sends[-1][0]
    for k in range(4):                                      # 网易云从头重放了：开始时刻跳到补发之后
        t = ts + 0.6 + 0.3 * k
        run(eng, clk, t)
        probe.feed(gs("song1", t, t - (ts + 0.4)))
    run(eng, clk, clk.t + DT)
    assert eng._no_resend
    assert any("从头重放了" in r.getMessage() and r.levelno == logging.INFO for r in caplog.records)
    pb.reloop_at = clk.t
    eng._mq_shots, eng._mq_at, eng._mq_sid = [clk.t + 0.1], clk.t - 0.1, pb.song
    n = len(sends)
    run(eng, clk, clk.t + 1)
    assert len(sends) == n                                  # 恢复后的补发不再发
    eng._xf_loop, eng._xf_train_at = True, clk.t
    eng._xf_resend_raw(pb, clk.t)
    assert len(sends) == n and eng._xf_train_at == 0.0      # 静音中的补发也不再发


def test_resend_ignored_keeps_resending(rig_win):
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    start = clk.t + 1.0
    run(eng, clk, start + 30)
    _playing_readings(eng, probe, clk, start)
    run(eng, clk, clk.t + 0.6)
    pb.reloop_at = clk.t
    run(eng, clk, clk.t + DT)
    ts = sends[-1][0]
    for k in range(4):                                      # 接着放（补发被忽略，正常）
        t = ts + 0.6 + 0.3 * k
        run(eng, clk, t)
        probe.feed(gs("song1", t, t - start))
    run(eng, clk, clk.t + DT)
    assert not eng._no_resend and eng._rs_check is None


def test_self_loop_after_end_is_not_a_restart(rig_win):
    """补发在这首快放完时（< 1.5 秒）：从头放和网易云自己循环分不出来，不看。"""
    eng, cfg, clk, probe, sends = rig_win
    eng._cmd_play(cfg.moments["rift"])
    pb = eng.current
    start = clk.t + 1.0 - 199.0                             # 这一遍还剩 1 秒
    _playing_readings(eng, probe, clk, start)
    run(eng, clk, clk.t + 0.6)
    eng._rs_arm(pb, clk.t)
    assert eng._rs_check is None


# ---------- 9：Mac 换歌后听到出声就恢复（默认关） ----------
def _mac_playlist_once(monkeypatch, flag, cut=True, seed=3):
    monkeypatch.setattr(audio, "XF_MAC_ONSET_UNMUTE", flag)
    rng = random.Random(seed)
    eng, cfg, clk, sim, lib, sp = F._setup(monkeypatch, rng, dict(cut=cut, load=(1.0, 1.0)), None, mac=True)
    eng._cmd_play(cfg.moments["lobby"])
    t = clk.t
    foreign = 0.0
    while not unmutes(eng) or eng.xf_state != "idle":
        clk.t = t
        sim.step(t)
        eng._tick(DT, t)
        if sim.audible(t) and sim.cur.startswith("F") and eng.backend.g > 0:
            foreign += DT
        t += DT
        assert t < 1000 + 60
    return unmutes(eng)[-1][2], foreign


def test_mac_onset_unmute_off_by_default(monkeypatch):
    assert audio.XF_MAC_ONSET_UNMUTE is False
    u, foreign = _mac_playlist_once(monkeypatch, False)
    assert u["why"] == "time" and u["muted"] == pytest.approx(audio.XF_TIME_CONFIRM + 0.03, abs=0.05) and foreign == 0


def test_mac_onset_unmute_when_on(monkeypatch):
    """开着、网易云换歌时先断声：发送后「有声 → 没声 → 有声」就恢复，不等 3 秒。"""
    u, foreign = _mac_playlist_once(monkeypatch, True)
    assert u["why"] == "onset" and u["muted"] < 2.0 and foreign == 0
