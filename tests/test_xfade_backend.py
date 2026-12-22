"""PR D：静音过渡 + 真的 WinBackend（假的 pycaw 会话，见 test_volume_backup）。

后端集成：先写备份（fsync）再压低；过渡完放开（ext_restore：原音量、删备份）；中途新冒出来的会话按原音量处理；
静音中不会被 ext_observe 记成「停了」；用户之后在合成器里调低，下一次不会变大；备份写不成就不静音。
崩溃 / 退出：静音中退出，暂停之前音量从不 > 0；静音中进程被杀，下次 WinBackend 启动还原成「原音量」（不是 0）；兜底（emergency）路径。
"""
import json
import os

import pytest

from seamstress import audio, media_win, netease
from seamstress import volume_win as vw
from tests.test_engine import fake_clock, make
from tests.test_volume_backup import G, Sess, System, Vol, f32
from tests.test_xfade_engine import DT, FakeProbe, gs, run

DUR = 200


class Tracked(Vol):
    """记下每次设下去的音量（会话级），看「从来没高过」用。"""
    def __init__(self, v, hist):
        super().__init__(v)
        self.hist = hist

    def SetMasterVolume(self, v, _ctx):
        self.hist.append(f32(v))
        super().SetMasterVolume(v, _ctx)


@pytest.fixture(autouse=True)
def state_file(tmp_path, monkeypatch):
    f = str(tmp_path / ".volume_backup.json")
    monkeypatch.setattr(vw, "STATE_FILE", f)
    return f


def _fake_comtypes(monkeypatch):
    import sys
    import types
    monkeypatch.setitem(sys.modules, "comtypes", types.SimpleNamespace(CoInitialize=lambda: None))


@pytest.fixture
def win(monkeypatch):
    eng, cfg, played = make(monkeypatch)
    clk = fake_clock(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    monkeypatch.setattr(audio.random, "choice", lambda xs: xs[0])
    hist = []
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.sess[0].SimpleAudioVolume = Tracked(.8, hist)
    b = sysm.backend()
    eng.backend = b
    probe = FakeProbe()
    eng._probe = probe
    sends = []
    monkeypatch.setattr(netease, "play", lambda kind, id_: (played.append((kind, id_)), sends.append((clk.t, id_, sysm.vols()))))
    pressed = []
    monkeypatch.setattr(vw, "press_play_pause", lambda: pressed.append((clk.t, sysm.vols())))
    monkeypatch.setattr(media_win, "playing", lambda player: None)
    return eng, cfg, clk, sysm, b, probe, sends, hist, pressed


def to_mute(eng, cfg, clk, sends, scene="rift"):
    eng._cmd_play(cfg.moments[scene])
    pb = eng.current
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    return pb, sends[-1][0]


def confirm(eng, clk, probe, ts, title="song2"):
    run(eng, clk, ts + 0.5)
    probe.feed(gs(title, clk.t, 0.3))
    run(eng, clk, clk.t + 0.5)


def read(f):
    with open(f, encoding="utf-8") as h:
        return json.load(h)


# ---------- 后端集成 ----------
def test_backup_before_mute_then_released(win, state_file, monkeypatch):
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    saved = []
    orig = vw.WinBackend._save_backup
    monkeypatch.setattr(b, "_save_backup", lambda: (saved.append((sysm.vols(), os.path.exists(state_file))), orig(b))[1])
    pb, ts = to_mute(eng, cfg, clk, sends)
    assert hist and min(hist) == 0.0
    assert saved and saved[0][0] == [.8]                   # 第一次往下调之前先写备份（那一刻音量还是原音量）
    assert sends[-1][2] == [0.0]                           # 发下一首的那一刻网易云已经是 0
    assert list(read(state_file)["ext:cloudmusic.exe"]["vols"].values()) == [pytest.approx(.8)]
    confirm(eng, clk, probe, ts)
    assert sysm.vols() == [.8] and not os.path.exists(state_file)      # 放开：原音量、备份删掉
    assert b.ext_originals == {} and not b._ext_touched
    assert max(hist) <= .8 + 1e-6


def test_observe_during_mute_never_marks_stopped(win):
    """静音中音量表读不到声音：ext_observe 不能把网易云记成「停了」（那样之后暂停 / 退出会按错）。"""
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    assert b._ext_state is True
    t = clk.t
    for i in range(150):                                   # 静音 4.5 秒，音量表一直是 0
        b.ext_observe(0.0, t + i * DT)
    assert b._ext_state is True


def test_new_session_mid_mute_is_muted_and_restored_to_original(win):
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    sysm.sess.append(Sess("cloudmusic.exe", 10, .5, "second"))    # 同一个进程新冒出来的会话
    run(eng, clk, clk.t + 0.15)
    assert sysm.vols() == [0.0, 0.0]                        # 0.1 秒内也被压住
    confirm(eng, clk, probe, ts)
    assert sysm.vols() == [.8, .8]                          # 按同一进程已记的原音量（不是它冒出来时的 .5）


def test_user_lowers_volume_after_release_no_louder_next_time(win):
    """放开以后用户在音量合成器里把网易云调低到 .4：下一次过渡按 .4 当原音量，结束时是 .4，从不超过 .4。"""
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    confirm(eng, clk, probe, ts)
    assert sysm.vols() == [.8]
    sysm.sess[0].SimpleAudioVolume.v = f32(.4)
    del hist[:]
    pb = eng.current
    est = pb.track_end - audio.NETEASE_LOAD_SECS
    n = len(sends)
    run(eng, clk, est + 5, until=lambda t: len(sends) > n)
    confirm(eng, clk, probe, sends[-1][0], title="song" + sends[-1][1])
    assert sysm.vols() == [.4] and max(hist) <= .4 + 1e-6 and min(hist) == 0.0


def test_backup_write_failure_means_no_mute(win, monkeypatch):
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    monkeypatch.setattr(b, "_save_backup", lambda: False)
    pb, ts = to_mute(eng, cfg, clk, sends)
    assert sends[-1][1] == "2"                             # 照样换下一首
    assert sysm.vols() == [.8] and not hist                # 但没动过音量（没有备份不压低）


def test_player_volume_below_100_keeps_slider_value(win, state_file):
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    cfg.general["music_volume_ext"] = 0.5
    pb, ts = to_mute(eng, cfg, clk, sends)
    confirm(eng, clk, probe, ts)
    assert sysm.vols() == [.4] and max(hist) <= .4 + 1e-6 and os.path.exists(state_file)   # 不放开：照旧按滑条


# ---------- 崩溃 / 退出 ----------
@pytest.mark.parametrize("media", [True, None])
def test_exit_during_mute_pauses_before_restoring(win, monkeypatch, media):
    """静音中退出（_hard_restore）：网易云在 0 时先暂停、等渐弱过去，再还原原音量——暂停之前会话音量从没 > 0。"""
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    monkeypatch.setattr(media_win, "playing", lambda player: media)
    monkeypatch.setattr(netease, "launched_by_us", None)
    monkeypatch.setattr(netease, "commanded", True)
    slept = []
    monkeypatch.setattr(vw.time, "sleep", lambda s: slept.append((s, sysm.vols())))
    del hist[:]
    eng._hard_restore()
    assert pressed and pressed[0][1] == [0.0] and slept and slept[0] == (b.FADE_SECS, [0.0])
    assert sysm.vols() == [.8] and eng.restored
    assert hist and hist[-1] == pytest.approx(.8) and all(v == 0.0 for v in hist[:-1])


@pytest.mark.parametrize("media", [False, True])
def test_crash_mid_mute_next_init_restores_original_not_zero(win, monkeypatch, state_file, media):
    """PM 要求 2：静音到一半进程被杀（备份文件在、网易云停在 0）。下次 WinBackend.init 还原成原音量 .8（不是 0）：
    网易云没在放 → 马上还原；还在放 → 先暂停，渐弱过去再还原（期间一直是 0）。"""
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    assert sysm.vols() == [0.0] and os.path.exists(state_file)
    del eng, b                                             # 「被杀」：不还原
    _fake_comtypes(monkeypatch)
    monkeypatch.setattr(media_win, "playing", lambda player: media)
    vclock = [500.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: vclock[0])
    b2 = sysm.backend()
    b2.init()
    if not media:
        assert sysm.vols() == [.8] and not pressed
    else:
        assert sysm.vols() == [0.0] and len(pressed) == 1 and pressed[0][1] == [0.0]
        vclock[0] += b2.FADE_SECS + .1
        b2.apply_duck(1.0, True)                           # 待还原轮询
        assert sysm.vols() == [.8]
    assert not os.path.exists(state_file)


@pytest.mark.parametrize("fallback,want,restored", [(True, True, False), (False, False, True)])
def test_emergency_path_during_mute(win, monkeypatch, state_file, fallback, want, restored):
    """音频线程卡死在静音中、退出走兜底（ext_sounding_now）：读不到媒体控制、音量又是 0 → 按卡住的线程记的状态：
    在放就先不还原（调用方按完暂停、渐弱后 ext_restore_now）；没在放直接还原。最后都是原音量。"""
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    _fake_comtypes(monkeypatch)
    monkeypatch.setattr(vw.WinBackend, "_sessions", lambda self: [(x, x.name, x.pid) for x in sysm.sess])
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: (_ for _ in ()).throw(AssertionError("不该看音量表")))
    assert vw.ext_sounding_now(G, fallback=fallback) is want
    assert sysm.vols() == ([.8] if restored else [0.0])
    vw.ext_restore_now(G)
    assert sysm.vols() == [.8]


def test_stop_during_mute_silent_until_pause_then_restore(win, monkeypatch):
    """静音中点停止：保持 0，按暂停，渐弱过去（ext_restore_at）才还原原音量。"""
    eng, cfg, clk, sysm, b, probe, sends, hist, pressed = win
    pb, ts = to_mute(eng, cfg, clk, sends)
    monkeypatch.setattr(media_win, "playing", lambda player: True)
    del hist[:]
    eng._begin_stop(notify=False)
    t0 = clk.t
    run(eng, clk, t0 + b.FADE_SECS + 0.1)
    assert pressed and pressed[-1][1] == [0.0]
    assert all(v == 0.0 for v in hist)
    run(eng, clk, t0 + b.FADE_SECS + 1.0)
    assert sysm.vols() == [.8]
