"""2.4.1 PR B：Windows 音量备份（.volume_backup.json）——外部播放器（网易云）音量被我们改过时，崩溃 / 被结束 / 卡死后下次启动还原。

用假的音频会话（不需要 pycaw / Windows）。「被杀」= 直接丢掉 WinBackend 对象、不调还原；「下次启动」= 新建一个 WinBackend 调 _recover_backup。
"""
import importlib.util
import json
import os
import struct
import time

import pytest

from seamstress import volume_win as vw

G = {"game_processes": ["League of Legends.exe"], "client_processes": ["LeagueClientUx.exe"], "external_player_process": "cloudmusic.exe"}


def f32(v):
    return struct.unpack("f", struct.pack("f", v))[0]      # Windows 存的是 float32：读回来和设的值有很小的误差


class Vol:
    def __init__(self, v):
        self.v = f32(v)
        self.sets = 0

    def GetMasterVolume(self):
        return self.v

    def SetMasterVolume(self, v, _ctx):
        self.v = f32(v)
        self.sets += 1


class Sess:
    def __init__(self, name, pid, v, iid=None):
        self.name, self.pid, self.SimpleAudioVolume, self.State = name, pid, Vol(v), 1
        self.InstanceIdentifier = iid or "%s/%s" % (name, pid)


class System:
    """假的系统音量合成器：会话列表可以随时增删（播放器开 / 关）。"""
    def __init__(self, *sess):
        self.sess = list(sess)

    def backend(self):
        b = vw.WinBackend(G)
        b._sessions = lambda: [(s, s.name, s.pid) for s in self.sess]
        return b

    def vols(self, name="cloudmusic.exe"):
        return [round(s.SimpleAudioVolume.v, 4) for s in self.sess if s.name == name]     # 4 位小数：吃掉 float32 的误差


@pytest.fixture(autouse=True)
def state_file(tmp_path, monkeypatch):
    f = str(tmp_path / ".volume_backup.json")
    monkeypatch.setattr(vw, "STATE_FILE", f)
    return f


def read(f):
    with open(f, encoding="utf-8") as h:
        return json.load(h)


# ---------- 正常路径 ----------
def test_gain_one_never_touches_or_backs_up(state_file):
    """倍率 1：不写备份、不改音量（升级后默认就是这样）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.ext_set_gain(1.0)
    assert not os.path.exists(state_file)
    b.ext_restore()
    assert sysm.vols() == [.7] and not os.path.exists(state_file)


def test_backup_written_before_volume_changes(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    seen = []
    orig = vw.WinBackend._save_backup

    def spy(self):
        seen.append(sysm.vols())                 # 写备份的那一刻，音量还没改
        return orig(self)
    b._save_backup = lambda: spy(b)
    b.ext_set_gain(.5)
    assert seen == [[.7]] and sysm.vols() == [.35]
    d = read(state_file)["ext:cloudmusic.exe"]
    assert list(d["vols"].values()) == [pytest.approx(.7)] and abs(d["at"] - time.time()) < 5
    b.ext_restore()
    assert sysm.vols() == [.7] and not os.path.exists(state_file)


def test_atomic_write_leaves_no_tmp(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.ext_set_gain(.5)
    assert not os.path.exists(state_file + ".tmp")


def test_multiple_sessions_each_restored(state_file):
    """多个会话（两个窗口 / 同一进程两个会话）：各记各的原音量、各自还原；中途新出现的会话也记上。"""
    sysm = System(Sess("cloudmusic.exe", 10, .7, "a"), Sess("cloudmusic.exe", 10, .4, "b"))
    b = sysm.backend()
    b.ext_set_gain(.5)
    assert sysm.vols() == [.35, .2]
    sysm.sess.append(Sess("cloudmusic.exe", 22, .35))       # 新进程：Windows 给它的是这个程序上一次的音量（已被压低）
    b.ext_set_gain(.5)
    assert len(read(state_file)["ext:cloudmusic.exe"]["vols"]) == 3          # 新会话的原音量也先写进备份
    b.ext_restore()
    assert sysm.vols() == [.7, .4, .4]                       # 新进程按已记的最小原音量（不比用户任何一个会话更响）


# ---------- 审查 PR B 阻断 2：中途新出现的会话不能把压低后的音量当原音量 ----------
@pytest.mark.parametrize("gains", [(0.0,), (.2,), (.2, .5)])
def test_new_session_mid_play_uses_same_pid_original(state_file, gains):
    """会话 A 原音量 .8；压低（淡入从 0 起 / 播放器音量 20%）后同一进程冒出会话 B，Windows 给 B 的是压低后的值。
    B 的原音量要按 A 的 .8 记，不能按它现在的值；之后再改倍率、还原，A、B 都回到 .8（审查里的复现：原来 B 停在 .16）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8, "a"))
    b = sysm.backend()
    b.ext_prepare(gain=0.0)
    for g in gains:
        b.ext_set_gain(g)
    sysm.sess.append(Sess("cloudmusic.exe", 10, sysm.vols()[0], "b"))
    b.ext_set_gain(.5)
    assert sysm.vols() == [.4, .4]                           # 没有被压两次
    b.ext_restore()
    assert sysm.vols() == [.8, .8] and not os.path.exists(state_file)


def test_new_session_other_pid_uses_min_original(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .6, "a"), Sess("cloudmusic.exe", 11, .9, "b"))
    b = sysm.backend()
    b.ext_set_gain(.1)
    sysm.sess.append(Sess("cloudmusic.exe", 30, .09))
    b.ext_set_gain(.1)
    b.ext_restore()
    assert sysm.vols() == [.6, .9, .6]


def test_new_session_before_touching_uses_its_own_volume(state_file):
    """还没改过音量（倍率 1）：新会话的现值就是用户的原音量。"""
    sysm = System(Sess("cloudmusic.exe", 10, .6))
    b = sysm.backend()
    b.ext_set_gain(1.0)
    sysm.sess.append(Sess("cloudmusic.exe", 30, .3))
    b.ext_set_gain(.5)
    assert sysm.vols() == [.3, .15]
    b.ext_restore()
    assert sysm.vols() == [.6, .3]


def test_mute_prepare_then_restore(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .6))
    b = sysm.backend()
    b.ext_prepare(gain=0.0)
    assert sysm.vols() == [0.0] and list(read(state_file)["ext:cloudmusic.exe"]["vols"].values()) == [pytest.approx(.6)]
    b.ext_set_gain(.5)
    assert sysm.vols() == [.3]
    b.shutdown()
    assert sysm.vols() == [.6] and not os.path.exists(state_file)


def test_lol_and_ext_coexist(state_file):
    sysm = System(Sess("league of legends.exe", 5, .8), Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.apply_duck(.5, False)
    b.ext_set_gain(.5)
    d = read(state_file)
    assert d["league of legends.exe"] == pytest.approx(.8) and "ext:cloudmusic.exe" in d
    b.ext_restore()
    assert set(read(state_file)) == {"league of legends.exe"}
    b.apply_duck(1.0, True)
    assert not os.path.exists(state_file)


# ---------- 故障注入：被杀在不同时刻 ----------
def test_killed_after_backup_before_change(state_file):
    """写完备份、改音量之前被杀：下次启动还原 = 原值不变（已经相等就不设）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.ext_originals = {vw.WinBackend._skey(sysm.sess[0], 10): .7}
    b._ext_touched = True
    b._save_backup()
    del b
    s0 = sysm.sess[0].SimpleAudioVolume.sets
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.7] and sysm.sess[0].SimpleAudioVolume.sets == s0 and not os.path.exists(state_file)


def test_killed_after_change_before_restore(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .7), Sess("cloudmusic.exe", 10, .5, "x"))
    b = sysm.backend()
    b.ext_set_gain(.2)
    del b
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.7, .5] and not os.path.exists(state_file)


def test_killed_during_restore(state_file):
    """还原到一半（第一个会话还原了、第二个还没）被杀：下次启动把剩下的还原，已经对的不再设。"""
    sysm = System(Sess("cloudmusic.exe", 10, .7, "a"), Sess("cloudmusic.exe", 10, .5, "b"))
    b = sysm.backend()
    b.ext_set_gain(.2)
    sysm.sess[0].SimpleAudioVolume.v = .7                 # 还原只做了一半
    s0 = sysm.sess[0].SimpleAudioVolume.sets
    del b
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.7, .5] and sysm.sess[0].SimpleAudioVolume.sets == s0


def test_killed_mid_write_tmp_ignored(state_file):
    """写临时文件写到一半被杀：正式文件还是上一份完整的；半截临时文件删掉。"""
    sysm = System(Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.ext_set_gain(.2)
    with open(state_file + ".tmp", "w") as f:
        f.write('{"ext:cloudmusic.exe": {"at": 1')
    del b
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.7] and not os.path.exists(state_file + ".tmp") and not os.path.exists(state_file)


@pytest.mark.parametrize("raw", ["", '{"ext:cloudmusic.exe": {"at": 17', "not json", "[1, 2]", "null", '"x"',
                                 '{"ext:cloudmusic.exe": 0.5}', '{"ext:cloudmusic.exe": {"at": "x", "vols": {}}}',
                                 '{"ext:cloudmusic.exe": {"at": 1, "vols": [1]}}', '{"league of legends.exe": "abc"}',
                                 '{"league of legends.exe": 7}'])
def test_corrupt_backup_is_safe(state_file, raw):
    """空 / 半截 / 不是 JSON / 类型不对：不崩、不乱设音量，坏文件删掉。"""
    sysm = System(Sess("cloudmusic.exe", 10, .3), Sess("league of legends.exe", 5, .4))
    with open(state_file, "w") as f:
        f.write(raw)
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.3] and sysm.vols("league of legends.exe") == [.4]
    assert not os.path.exists(state_file)


# ---------- 下次启动时播放器没开 / 太久 ----------
def test_player_not_running_waits_then_restores(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.ext_set_gain(.2)
    del b
    sysm.sess = []                                        # 崩溃后网易云也关了
    nb = sysm.backend()
    nb._recover_backup()
    assert os.path.exists(state_file)                     # 备份留着
    sysm.sess = [Sess("cloudmusic.exe", 33, .14)]         # 重开：Windows 记住的是被改过的音量（新进程号，键对不上）
    nb.ext_prepare(gain=1.0)                            # 第一次看到它的会话（开始放歌前）
    assert sysm.vols() == [.7]
    nb.ext_set_gain(.5)                                   # 之后记下的原音量是还原后的 .7
    assert sysm.vols() == [.35]
    nb.ext_restore()
    assert sysm.vols() == [.7] and not os.path.exists(state_file)


def test_pending_survives_another_restart(state_file):
    sysm = System()
    with open(state_file, "w") as f:
        json.dump({"ext:cloudmusic.exe": {"at": time.time() - 3600, "vols": {"10|a": .6}}}, f)
    sysm.backend()._recover_backup()
    assert read(state_file)["ext:cloudmusic.exe"]["vols"] == {"10|a": .6}
    sysm.sess = [Sess("cloudmusic.exe", 11, .1)]
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.6] and not os.path.exists(state_file)


@pytest.mark.parametrize("age", [8 * 86400, -3600])
def test_stale_or_future_backup_dropped(state_file, age):
    sysm = System(Sess("cloudmusic.exe", 10, .3))
    with open(state_file, "w") as f:
        json.dump({"ext:cloudmusic.exe": {"at": time.time() - age, "vols": {"10|cloudmusic.exe/10": .9}}}, f)
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.3] and not os.path.exists(state_file)


def test_player_closed_mid_play_keeps_pending(state_file):
    """放歌中网易云被关（会话没了）再停歌：Windows 记着被改过的音量 → 留一条待还原，下次见到它再设回去。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(.25)
    sysm.sess = []
    b.ext_restore()
    assert "ext:cloudmusic.exe" in read(state_file)
    sysm.sess = [Sess("cloudmusic.exe", 40, .2)]
    b.ext_set_gain(1.0)
    assert sysm.vols() == [.8] and not os.path.exists(state_file)


# ---------- 降级：崩溃后装回 2.4.0 ----------
def _load_240():
    p = os.path.join(os.path.dirname(__file__), "fixtures", "volume_win_2_4_0.py")
    spec = importlib.util.spec_from_file_location("seamstress._volume_win_2_4_0", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_downgrade_to_2_4_0_reads_new_format(state_file, monkeypatch):
    """2.4.0 的代码读 2.4.1 写的备份：不报错；LOL 那几条照常还原；外部播放器那条被忽略（2.4.0 本来就不还原它）。"""
    old = _load_240()
    monkeypatch.setattr(old, "STATE_FILE", state_file)
    sysm = System(Sess("league of legends.exe", 5, .8), Sess("cloudmusic.exe", 10, .7))
    b = sysm.backend()
    b.apply_duck(.25, False)
    b.ext_set_gain(.5)
    assert sysm.vols("league of legends.exe") == [.2] and sysm.vols() == [.35]
    del b
    ob = old.WinBackend(G)
    ob._sessions = lambda: [(s, s.name, s.pid) for s in sysm.sess]
    warned = []
    monkeypatch.setattr(old.log, "warning", lambda *a, **k: warned.append(a))
    ob._recover_backup()
    assert not warned
    assert sysm.vols("league of legends.exe") == [.8]
    # 已知限制（写进发版说明）：2.4.0 不认识 ext: 那条，读完就删了文件 → 网易云停在被压低的 .35，要用户自己调回去
    assert sysm.vols() == [.35]
    assert not os.path.exists(state_file)


# ---------- 审查 PR B 3：崩溃后到下次启动之间用户自己调过，不覆盖 ----------
def test_recover_old_format_without_applied(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .2))
    with open(state_file, "w") as f:
        json.dump({"ext:cloudmusic.exe": {"at": time.time(), "vols": {"10|cloudmusic.exe/10": .7}}}, f)
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.7]


# ---------- 审查 PR B 4 / 8：LOL 恢复出错保留备份；别的播放器那条留着 ----------
def test_lol_restore_error_keeps_backup(state_file):
    with open(state_file, "w") as f:
        json.dump({"league of legends.exe": .8}, f)
    b = vw.WinBackend(G)

    def boom():
        raise OSError("COM not ready")
    b._sessions = boom
    b._recover_backup()
    assert read(state_file) == {"league of legends.exe": .8}


def test_other_player_entry_kept(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .5))
    other = {"at": time.time(), "vols": {"5|q": .9}, "applied": {}, "prev": {}}
    with open(state_file, "w") as f:
        json.dump({"ext:qqmusic.exe": other}, f)
    b = sysm.backend()
    b._recover_backup()
    assert read(state_file)["ext:qqmusic.exe"]["vols"] == {"5|q": .9}
    b.ext_set_gain(.5)
    b.ext_restore()
    assert set(read(state_file)) == {"ext:qqmusic.exe"}


# ---------- 审查 PR B 阻断 1 / PM：音量压到几乎 0 时判断有没有在放，且绝不出声 ----------
class Tracked(Vol):
    hist: list = []

    def SetMasterVolume(self, v, _ctx):
        Tracked.hist.append(f32(v))
        super().SetMasterVolume(v, _ctx)


def _quiet_backend(monkeypatch, media):
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.sess[0].SimpleAudioVolume = Tracked(.8)
    b = sysm.backend()
    b.ext_set_gain(0.0)
    Tracked.hist = []
    pressed, metered = [], []
    monkeypatch.setattr(media_win, "playing", lambda player: media)
    monkeypatch.setattr(vw, "press_play_pause", lambda: pressed.append(1))
    monkeypatch.setattr(b, "_ext_sounding", lambda secs=.4: metered.append(1) or False)
    monkeypatch.setattr(vw.time, "sleep", lambda secs: None)     # 按了暂停后等渐弱（FADE_SECS）：测试里不真等
    return sysm, b, pressed, metered


@pytest.mark.parametrize("media,want_pause_press,want_play_press", [(True, 1, 0), (False, 0, 1)])
def test_quiet_player_asks_media_control(monkeypatch, state_file, media, want_pause_press, want_play_press):
    """音量 < 5%：不看音量表（读成没在放会按反），问系统媒体控制。"""
    sysm, b, pressed, metered = _quiet_backend(monkeypatch, media)
    b.ext_pause()
    assert len(pressed) == want_pause_press and not metered
    pressed.clear()
    monkeypatch.setattr(__import__("seamstress.media_win", fromlist=["x"]), "playing", lambda player: media)
    b.ext_play()
    assert len(pressed) == want_play_press


def test_quiet_player_falls_back_to_last_known_state(monkeypatch, state_file):
    """媒体控制也读不到：按我们自己记的上一次状态（发了链接 = 在放）→ 暂停按一次；再继续再按一次。"""
    sysm, b, pressed, metered = _quiet_backend(monkeypatch, None)
    b._ext_state = True
    b.ext_pause()
    assert pressed == [1] and b._ext_state is False
    b.ext_pause()                                          # 已经暂停：不按（不会按回播放）
    assert pressed == [1]
    b.ext_play()
    assert pressed == [1, 1] and not metered


@pytest.mark.parametrize("media", [True, False, None])
def test_gain_zero_never_raises_volume(monkeypatch, state_file, media):
    """PM：音量拉到 0 = 绝对安静。增益 0 时暂停 / 继续 / 退出前确认，任何路径都不会把会话音量设到高于 0。"""
    sysm, b, pressed, metered = _quiet_backend(monkeypatch, media)
    b._ext_state = True
    for f in (b.ext_pause, b.ext_play, b.ext_pause, b.ext_play, b.ext_pause_verified):
        f()
    assert not metered                                     # 音量表（读的是调过音量之后的值）一次都没用来判断
    assert b.pause_sent if pressed else True
    b.ext_set_gain(0.0)
    b.ext_prepare(gain=1.0)
    assert all(v == 0.0 for v in Tracked.hist), Tracked.hist
    assert sysm.vols() == [0.0]


def test_loud_player_still_uses_meter(monkeypatch, state_file):
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(.5)
    asked = []
    monkeypatch.setattr(media_win, "playing", lambda player: asked.append(1))
    monkeypatch.setattr(vw, "press_play_pause", lambda: None)
    monkeypatch.setattr(b, "_ext_sounding", lambda secs=.4: True)
    b.ext_pause()
    assert not asked


def test_pause_verified_quiet_presses_by_media_state(monkeypatch, state_file):
    """第六轮审查 2：退出时音量还在 0（用户原来的音量就 < 5%，或者走安静路径）：ext_pause_verified 不看音量表、不复查、不抬音量。"""
    sysm, b, pressed, metered = _quiet_backend(monkeypatch, True)
    b.ext_pause_verified()
    assert pressed == [1] and b.pause_sent and not metered and b._ext_state is False
    assert all(v == 0.0 for v in Tracked.hist)


# ---------- 第六轮审查 2：退出（音量 0）时不出声 ----------
def _fake_comtypes(monkeypatch):
    import sys
    import types
    monkeypatch.setitem(sys.modules, "comtypes", types.SimpleNamespace(CoInitialize=lambda: None))


@pytest.mark.parametrize("media", [True, None])
def test_hard_restore_at_gain_zero_pauses_before_restoring(monkeypatch, state_file, media):
    """引擎退出（_hard_restore）时播放器音量还在 0：先暂停、等渐弱过去，再还原原音量——暂停之前会话音量从没高于 0。
    （以前先还原、再看音量表、再按：网易云以原音量响 1–2 秒）"""
    from test_engine import make
    from seamstress import audio, netease
    sysm, b, pressed, metered = _quiet_backend(monkeypatch, media)
    events = Tracked.hist = []
    b._ext_state = True                                    # 媒体控制读不到时：记的是「在放」
    monkeypatch.setattr(vw, "press_play_pause", lambda: events.append("press"))
    monkeypatch.setattr(audio.time, "sleep", lambda secs: events.append(("sleep", secs)))
    eng, cfg, _ = make(monkeypatch)
    eng.backend = b
    monkeypatch.setattr(netease, "launched_by_us", None)
    monkeypatch.setattr(netease, "commanded", True)
    eng._hard_restore()
    i = events.index("press")
    assert all(v == 0.0 for v in events[:i]), events
    assert events[i + 1] == ("sleep", b.FADE_SECS) and sysm.vols() == [.8] and b.pause_sent and eng.restored
    assert not metered


@pytest.mark.parametrize("gain", [.1, .2])
def test_hard_restore_low_volume_pauses_before_restoring(monkeypatch, state_file, gain):
    """第七轮审查 4：退出时音量调得小但不到 5%（音量表可信）：也先确认在放、按暂停、等渐弱过去，再还原原音量——
    以前先还原再按，网易云会比用户设的大声响 1–2 秒。"""
    from test_engine import make
    from seamstress import audio, netease
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(gain)
    low = round(.8 * gain, 4)
    events = []
    monkeypatch.setattr(b, "_ext_sounding", lambda secs=.4: events.append(("meter", sysm.vols())) or True)
    monkeypatch.setattr(b, "_ext_steady", lambda secs: False)
    monkeypatch.setattr(vw, "press_play_pause", lambda: events.append(("press", sysm.vols())))
    monkeypatch.setattr(audio.time, "sleep", lambda secs: events.append(("sleep", secs, sysm.vols())))
    eng, cfg, _ = make(monkeypatch)
    eng.backend = b
    monkeypatch.setattr(netease, "launched_by_us", None)
    monkeypatch.setattr(netease, "commanded", True)
    eng._hard_restore()
    assert events == [("meter", [low]), ("press", [low]), ("sleep", b.FADE_SECS, [low])], events
    assert sysm.vols() == [.8] and b.pause_sent and eng.restored


def test_pause_verified_quiet_waits_fade_only_when_pressed(monkeypatch, state_file):
    """第七轮审查 4：ext_pause_verified 走安静路径时，按了键也等渐弱过去再返回（调用方接着就还原音量）；没按不等。"""
    sysm, b, pressed, metered = _quiet_backend(monkeypatch, True)
    slept = []
    monkeypatch.setattr(vw.time, "sleep", lambda secs: slept.append(secs))
    b.ext_pause_verified()
    assert pressed == [1] and slept == [b.FADE_SECS]
    monkeypatch.setattr(__import__("seamstress.media_win", fromlist=["x"]), "playing", lambda player: False)
    b.ext_pause_verified()
    assert pressed == [1] and slept == [b.FADE_SECS]


# ---------- 第七轮审查 1：音量 0 时停歌，网易云渐弱的那一段也听不到 ----------
@pytest.mark.parametrize("fade", [False, True])
def test_stop_at_volume_zero_restores_only_after_fade(monkeypatch, state_file, fade):
    """音量 0 时停止：按暂停之后网易云还会渐弱 FADE_SECS 秒。会话音量要一直是 0，过了渐弱期才还原原音量。"""
    from test_engine import make
    from seamstress import audio, media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.sess[0].SimpleAudioVolume = Tracked(.8)
    Tracked.hist = []
    pressed = []
    clock = [1000.0]                                       # 假时钟：引擎里的 time.monotonic 和 _tick 的 now 走同一个时间
    monkeypatch.setattr(audio.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(media_win, "playing", lambda player: True)
    monkeypatch.setattr(vw, "press_play_pause", lambda: pressed.append(clock[0]))
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    eng.backend = b = sysm.backend()
    cfg.general["music_volume_ext"] = 0.0
    cfg.general["music_fade"] = fade
    eng._cmd_play(cfg.moments["rift"])
    i = 0
    while eng.current and i < 400:                         # 放一会儿，再停（淡出 / 不淡出）
        clock[0] += .03
        eng._tick(0.03, clock[0])
        i += 1
        if i == 20:
            eng._begin_stop(notify=False)
    assert eng.current is None and pressed, "停歌时该按暂停"
    assert all(v == 0.0 for v in Tracked.hist), Tracked.hist
    stop_t = pressed[0]
    vols = []
    for _ in range(150):
        clock[0] += .03
        eng._tick(0.03, clock[0])
        vols.append((clock[0] - stop_t, sysm.vols()[0]))
    early = [v for dt, v in vols if dt < b.FADE_SECS]
    assert early and all(v == 0.0 for v in early), vols[:5]
    assert vols[-1][1] == .8                               # 渐弱过去之后还原成原音量


def test_new_external_play_during_restore_wait_cancels_restore(monkeypatch, state_file):
    """停歌后在等渐弱（还没还原）时又放了外部播放器：取消那次还原，新的一首按滑条的音量放（不会被还原成原音量）。"""
    from test_engine import make
    from seamstress import audio, media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    monkeypatch.setattr(media_win, "playing", lambda player: True)
    monkeypatch.setattr(vw, "press_play_pause", lambda: None)
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    eng.backend = sysm.backend()
    cfg.general["music_volume_ext"] = 0.0
    eng._cmd_play(cfg.moments["rift"])
    t = time.monotonic()
    eng._tick(0.03, t)
    eng._begin_stop(notify=False)
    eng._tick(0.03, t + .03)
    assert eng.current is None and eng.ext_restore_at
    eng._cmd_play(cfg.moments["baron"])
    assert eng.ext_restore_at is None
    for i in range(2, 120):
        eng._tick(0.03, t + .03 * i)
    assert sysm.vols() == [0.0]


@pytest.mark.parametrize("media,want,restored", [(True, True, False), (False, False, True)])
def test_emergency_asks_media_before_restoring(monkeypatch, state_file, media, want, restored):
    """退出兜底（ext_sounding_now）：先问系统媒体控制。在放 → 先不还原（调用方按完暂停、渐弱后 ext_restore_now）；
    没在放 → 还原（不会响）。都不看音量表；备份文件一直留着（_keep_backup）。"""
    from seamstress import media_win
    _fake_comtypes(monkeypatch)
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(0.0)
    monkeypatch.setattr(vw.WinBackend, "_sessions", lambda self: [(x, x.name, x.pid) for x in sysm.sess])
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: (_ for _ in ()).throw(AssertionError("不该看音量表")))
    monkeypatch.setattr(media_win, "playing", lambda player: media)
    assert vw.ext_sounding_now(G) is want
    assert sysm.vols() == ([.8] if restored else [0.0]) and os.path.exists(state_file)
    vw.ext_restore_now(G)
    assert sysm.vols() == [.8] and os.path.exists(state_file)


def test_emergency_without_media_restores_then_meters(monkeypatch, state_file):
    """读不到媒体控制：和以前一样，先还原、再看音量表。"""
    from seamstress import media_win
    _fake_comtypes(monkeypatch)
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)
    monkeypatch.setattr(vw.WinBackend, "_sessions", lambda self: [(x, x.name, x.pid) for x in sysm.sess])
    seen = []
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: seen.append(sysm.vols()) or True)
    monkeypatch.setattr(media_win, "playing", lambda player: None)
    assert vw.ext_sounding_now(G) is True and seen == [[.8]]


@pytest.mark.parametrize("fallback,want,restored", [(True, True, False), (False, False, True)])
def test_emergency_without_media_uses_engine_state_when_quiet(monkeypatch, state_file, fallback, want, restored):
    """第七轮审查 5：读不到媒体控制、音量还压在 0：按卡住的音频线程记的状态判断——在放就先不还原（调用方按完、等渐弱再还原），
    不再先还原音量再看音量表（那样网易云会以原音量响出来）。"""
    from seamstress import media_win
    _fake_comtypes(monkeypatch)
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)
    monkeypatch.setattr(vw.WinBackend, "_sessions", lambda self: [(x, x.name, x.pid) for x in sysm.sess])
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: (_ for _ in ()).throw(AssertionError("不该看音量表")))
    monkeypatch.setattr(media_win, "playing", lambda player: None)
    assert vw.ext_sounding_now(G, fallback=fallback) is want
    assert sysm.vols() == ([.8] if restored else [0.0])


def test_emergency_fallback_ignored_when_volume_not_quiet(monkeypatch, state_file):
    """音量不小（音量表可信）：后备状态不用，照旧还原、看音量表。"""
    from seamstress import media_win
    _fake_comtypes(monkeypatch)
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(.5)
    monkeypatch.setattr(vw.WinBackend, "_sessions", lambda self: [(x, x.name, x.pid) for x in sysm.sess])
    seen = []
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: seen.append(sysm.vols()) or False)
    monkeypatch.setattr(media_win, "playing", lambda player: None)
    assert vw.ext_sounding_now(G, fallback=True) is False and seen == [[.8]]


@pytest.mark.parametrize("media,paused", [(True, True), (False, False)])
def test_startup_recover_pauses_silent_player_before_restoring(monkeypatch, state_file, media, paused):
    """第七轮审查 5：音量 0 时崩溃，下次启动时网易云还在「静音地放」：媒体控制说在放 → 先按暂停，渐弱过去（FADE_SECS）再还原，
    不在启动里干等（交给 apply_duck 的待还原轮询）。没在放 → 和以前一样马上还原。（读不到：见下一个用例）"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)                      # 「崩溃」：音量停在 0，备份留着
    clock = [500.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(vw.time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("启动时不该干等")))
    monkeypatch.setattr(media_win, "playing", lambda player: media)
    pressed = []
    monkeypatch.setattr(vw, "press_play_pause", lambda: pressed.append(sysm.vols()))
    b = sysm.backend()
    b._recover_backup(pause_playing=True)
    if not paused:
        assert pressed == [] and sysm.vols() == [.8]
        return
    assert pressed == [[0.0]] and sysm.vols() == [0.0] and b._ext_state is False
    clock[0] += b.FADE_SECS - .1
    b.apply_duck(1.0, True)
    assert sysm.vols() == [0.0]                           # 还在渐弱：不还原
    clock[0] += .2
    b.apply_duck(1.0, True)
    assert sysm.vols() == [.8] and not os.path.exists(state_file)


@pytest.mark.parametrize("later", [True, False, None])
def test_startup_recover_retries_media_read_while_quiet(monkeypatch, state_file, later):
    """第八轮审查 2：冷启动时第一次读媒体控制（第一次导入 winrt）常常超过 0.6 秒 → None。音量还压在 0：先不还原，
    之后的待还原轮询（每 2 秒）再读：读到在放 → 按暂停、渐弱过去再还原；读到没在放 → 还原；一直读不到 → 约 6 秒后还原。
    这期间会话音量一直是 0。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)
    clock = [500.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    reads = []
    answers = iter([None, None, later, later, later])
    monkeypatch.setattr(media_win, "playing", lambda player: reads.append(clock[0]) or next(answers))
    pressed = []
    monkeypatch.setattr(vw, "press_play_pause", lambda: pressed.append(sysm.vols()))
    b = sysm.backend()
    b._recover_backup(pause_playing=True)
    assert sysm.vols() == [0.0] and os.path.exists(state_file) and len(reads) == 1
    seen = []
    for i in range(1, 60):                                # 12 秒，每 0.2 秒一次 apply_duck（音频线程每 ≤ 1 秒扫一次）
        clock[0] = 500.0 + .2 * i
        b.apply_duck(1.0, True)
        seen.append((round(clock[0] - 500, 1), sysm.vols()[0]))
    restored_at = next(t for t, v in seen if v == .8)
    assert all(v == 0.0 for t, v in seen if t < restored_at)
    if later is True:
        assert pressed == [[0.0]] and len(reads) == 3
        assert 4 + b.FADE_SECS - .01 <= restored_at <= 4 + b.FADE_SECS + .5    # 第三次读（4 秒）按暂停，渐弱过去才还原
    elif later is False:
        assert pressed == [] and len(reads) == 3 and 4 <= restored_at <= 4.5
    else:
        assert pressed == [] and len(reads) == b.RECOVER_TRIES and 6 <= restored_at <= 6.5   # 一直读不到：约 6 秒后还原
    assert not os.path.exists(state_file)


@pytest.mark.parametrize("window", ["fade", "media"])
def test_scene_during_startup_recover_adopts_backup_originals(monkeypatch, state_file, window):
    """第九轮审查 4：启动还原还没做完（按了暂停在等渐弱 / 读不到媒体控制在等再读）时场景开始放网易云：
    以前 _ext_items 先把它还原成原音量、ext_set_gain 再压下去（中间以原音量响一下）。现在直接接过备份里的原音量：
    会话音量从头到尾不超过 原音量 × 增益；备份文件一直有原音量（中途崩溃照样还原）；停止时还原成真正的原音量。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)                      # 「崩溃」：音量停在 0，备份里原音量 .8
    clock = [500.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(media_win, "playing", lambda player: True if window == "fade" else None)
    monkeypatch.setattr(vw, "press_play_pause", lambda: None)
    b = sysm.backend()
    b._recover_backup(pause_playing=True)
    assert sysm.vols() == [0.0] and b._ext_pending
    assert (b._recover_tries > 0) == (window == "media")
    seen = []
    vol = sysm.sess[0].SimpleAudioVolume
    orig_set = vol.SetMasterVolume
    vol.SetMasterVolume = lambda v, ctx: (seen.append(round(v, 4)), orig_set(v, ctx))
    clock[0] += .5
    b.ext_prepare(gain=0.0)                              # 引擎：淡入时 gain=0（见 audio._start_external）
    b.ext_set_gain(.25)
    assert seen and max(seen) <= .2 + 1e-4, seen          # 没有先还原成 .8
    assert sysm.vols() == [.2] and b._ext_pending is None and b._recover_tries == 0
    assert list(b.ext_originals.values()) == [pytest.approx(.8)]
    assert list(read(state_file)["ext:cloudmusic.exe"]["vols"].values()) == [pytest.approx(.8)]
    for i in range(1, 30):                                # 之后的待还原轮询（等渐弱 / 再读媒体控制）不再还原
        clock[0] += .2
        b.apply_duck(1.0, True)
    assert max(seen) <= .2 + 1e-4 and sysm.vols() == [.2]
    nb = sysm.backend()                                   # 这时崩溃：下次启动照样按原音量还原
    nb._recover_backup()
    assert sysm.vols() == [.8]
    vol.v = f32(.2)
    b.ext_restore()                                       # 正常停止：还原成真正的原音量
    assert sysm.vols() == [.8] and not os.path.exists(state_file)


def test_adopt_then_failed_save_keeps_ext_entry_on_unrelated_save(monkeypatch, state_file):
    """第十轮审查 2（_ext_apply 里 `and not self._ext_adopted` 那条）：接过待还原备份的原音量之后，第一次往下调时写备份失败——
    不能当成「没改过」（_ext_touched 清掉）：会话还压在上次的低音量，之后别的地方（压低 LOL）重写备份时
    外部播放器那条（原音量 .8）必须还在，不然这时崩溃下次启动就没法还原了。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)                      # 「崩溃」：音量停在 0，备份里原音量 .8
    monkeypatch.setattr(media_win, "playing", lambda player: True)
    monkeypatch.setattr(vw, "press_play_pause", lambda: None)
    b = sysm.backend()
    b._recover_backup(pause_playing=True)                 # 按了暂停、等渐弱：还没还原
    assert sysm.vols() == [0.0] and b._ext_pending
    real_save = b._save_backup
    fails = [1]

    def flaky():
        if fails:
            fails.pop()
            return False                                  # 杀毒 / 索引占着文件：这一次没写成
        return real_save()
    b._save_backup = flaky
    b.ext_prepare(gain=.25)                               # 接过原音量 → 第一次往下调 → 写备份失败：这次不改
    assert not fails and b._ext_adopted and b._ext_touched
    assert sysm.vols() == [0.0]                           # 还压着（没以原音量响）
    sysm.sess.append(Sess("league of legends.exe", 30, .9))
    b.apply_duck(.5, False)                               # 别的原因重写备份（压低 LOL）
    d = read(state_file)
    assert d["league of legends.exe"] == pytest.approx(.9)
    assert list(d["ext:cloudmusic.exe"]["vols"].values()) == [pytest.approx(.8)]
    assert b._ext_touched
    nb = sysm.backend()                                   # 这时崩溃：下次启动照样按原音量还原
    nb._recover_backup()
    assert sysm.vols() == [.8]


def test_prepare_unmuted_during_startup_recover_restores(monkeypatch, state_file):
    """播放器音量 100%、不淡入淡出（引擎之后不会再设增益）：开始放时接过原音量就直接设回去，备份删掉。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(0.0)
    monkeypatch.setattr(media_win, "playing", lambda player: True)
    monkeypatch.setattr(vw, "press_play_pause", lambda: None)
    b = sysm.backend()
    b._recover_backup(pause_playing=True)
    assert sysm.vols() == [0.0]
    b.ext_prepare(gain=1.0)
    assert sysm.vols() == [.8] and b._ext_pending is None and not os.path.exists(state_file)


def test_startup_recover_loud_player_media_read_not_retried(monkeypatch, state_file):
    """音量不小（音量表读得准）、读不到媒体控制：看音量表，没在出声 → 马上还原，不等。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(.5)
    monkeypatch.setattr(media_win, "playing", lambda player: None)
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: False)
    monkeypatch.setattr(vw, "press_play_pause", lambda: (_ for _ in ()).throw(AssertionError("不该按")))
    sysm.backend()._recover_backup(pause_playing=True)
    assert sysm.vols() == [.8]


@pytest.mark.parametrize("media,meter", [(True, None), (None, True)])
def test_startup_recover_low_volume_playing_pauses_first(monkeypatch, state_file, media, meter):
    """第八轮审查 4：音量 20% 时崩溃，下次启动网易云还在放（20%）：直接还原 = 歌放到一半突然变成 100%。
    媒体控制说在放（或读不到、音量表听到在放）→ 先暂停，渐弱过去再还原。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(.2)
    clock = [500.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(media_win, "playing", lambda player: media)
    metered = []
    monkeypatch.setattr(vw.WinBackend, "_ext_sounding", lambda self, secs=.4: metered.append(1) or meter)
    pressed = []
    monkeypatch.setattr(vw, "press_play_pause", lambda: pressed.append(sysm.vols()))
    b = sysm.backend()
    b._recover_backup(pause_playing=True)
    assert pressed == [[.16]] and sysm.vols() == [.16] and len(metered) == (media is None)
    clock[0] += b.FADE_SECS - .1
    b.apply_duck(1.0, True)
    assert sysm.vols() == [.16]
    clock[0] += .2
    b.apply_duck(1.0, True)
    assert sysm.vols() == [.8] and pressed == [[.16]]


def test_startup_recover_not_lowered_not_paused(monkeypatch, state_file):
    """备份里有一条、但网易云现在已经是原音量（用户自己调回去了）：还原不会变大声 → 不按暂停、不读媒体控制。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(.5)
    sysm.sess[0].SimpleAudioVolume.v = f32(.8)
    monkeypatch.setattr(media_win, "playing", lambda player: (_ for _ in ()).throw(AssertionError("不该读")))
    monkeypatch.setattr(vw, "press_play_pause", lambda: (_ for _ in ()).throw(AssertionError("不该按")))
    sysm.backend()._recover_backup(pause_playing=True)
    assert sysm.vols() == [.8]


def test_startup_recover_player_opened_later_not_paused(monkeypatch, state_file):
    """启动时网易云没开：之后它自己出现时照常还原，不去按用户刚放的歌（只在启动那一刻判断要不要先暂停）。"""
    from seamstress import media_win
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.backend().ext_set_gain(.2)
    gone = sysm.sess.pop()
    clock = [500.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(media_win, "playing", lambda player: True)
    monkeypatch.setattr(vw, "press_play_pause", lambda: (_ for _ in ()).throw(AssertionError("不该按")))
    b = sysm.backend()
    b._recover_backup(pause_playing=True)
    sysm.sess.append(gone)
    clock[0] += 2.1
    b.apply_duck(1.0, True)
    assert sysm.vols() == [.8]


# ---------- 第六轮审查 3：记的状态跟上音量表 ----------
def _observed(gain=.5, orig=.8):
    sysm = System(Sess("cloudmusic.exe", 10, orig))
    b = sysm.backend()
    b.ext_set_gain(gain)
    return b


def _feed(b, level, t0, secs, step=.1):
    t = t0
    while t <= t0 + secs + 1e-9:
        b.ext_observe(level, t)
        t += step
    return t


def test_observe_tracks_manual_pause_and_resume(state_file):
    """用户自己在网易云里暂停：连续 2 秒没声 → 记成没在放；又有声 → 在放。之后音量拉到 0 时按暂停 / 继续就不会按反。"""
    b = _observed()
    b._ext_state = None
    t = _feed(b, .2, 100.0, .3)
    assert b._ext_state is True
    t = _feed(b, 0.0, t, 1.5)
    assert b._ext_state is True                            # 不到 2 秒：歌里的安静段 / 换歌间隙
    t = _feed(b, 0.0, t, .8)
    assert b._ext_state is False
    _feed(b, .1, t, .1)
    assert b._ext_state is True


def test_observe_ignored_when_volume_too_low(state_file):
    """增益 < 5%（或原音量 × 增益 < 5%）时音量表读成没声：不能据此记成「没在放」。"""
    for gain, orig in ((0.0, .8), (.04, .8), (.5, .06)):
        b = _observed(gain, orig)
        b._ext_state = True
        _feed(b, 0.0, 100.0, 5)
        assert b._ext_state is True, (gain, orig)


def test_observe_untouched_player_uses_its_own_volume(state_file):
    """没改过它的音量（增益 1）：用户自己把网易云调到 2%：一样不可信。"""
    sysm = System(Sess("cloudmusic.exe", 10, .02))
    b = sysm.backend()
    b._ext_state = True
    _feed(b, 0.0, 100.0, 5)
    assert b._ext_state is True
    sysm.sess[0].SimpleAudioVolume.v = .5
    _feed(b, 0.0, 200.0, 3)
    assert b._ext_state is False


def test_observe_grace_after_play_and_gap_resets(state_file, monkeypatch):
    """刚发了播放：网易云加载歌的那几秒没声不算；中间断过（暂停 / 本地音乐）后重新计时。"""
    b = _observed()
    monkeypatch.setattr(vw.time, "monotonic", lambda: 100.0)
    b.ext_sent_play()
    _feed(b, 0.0, 100.0, 2.9)
    assert b._ext_state is True
    b2 = _observed()
    b2._ext_state = True
    _feed(b2, 0.0, 300.0, 1.5)
    _feed(b2, 0.0, 310.0, 1.5)                             # 隔了 10 秒才又看：不和前面连起来算
    assert b2._ext_state is True


# ---------- 第二轮审查 ----------
def test_one_write_per_touch_during_fade(state_file, monkeypatch):
    """淡入淡出 / 拖滑条一路改增益：原音量不变就不写盘（只第一次往下调时写一次，fsync）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    n = []
    real = vw.os.fsync
    monkeypatch.setattr(vw.os, "fsync", lambda fd: n.append(fd) or real(fd))
    for i in range(85):
        b.ext_set_gain(i / 84)
    assert len(n) == 1 and list(read(state_file)["ext:cloudmusic.exe"]["vols"].values()) == [pytest.approx(.8)]
    b.ext_restore()
    assert sysm.vols() == [.8]


def test_first_touch_after_prepare_unmuted_is_fsynced(state_file, monkeypatch):
    """不淡入（prepare(gain=1.0) 先记下原音量）之后第一次往下调：那次写盘也要 fsync（断电后文件不会是空的）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    n = []
    real = vw.os.fsync
    monkeypatch.setattr(vw.os, "fsync", lambda fd: n.append(fd) or real(fd))
    b.ext_prepare(gain=1.0)
    assert not n and not os.path.exists(state_file)
    b.ext_set_gain(.5)
    assert len(n) == 1 and os.path.exists(state_file)


def test_failed_backup_write_does_not_change_volume(state_file, monkeypatch):
    """备份写不进去（杀毒 / 索引占着文件）：这次不改音量；下次写成了再改。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    real = vw.os.replace

    tries = []

    def busy(a, c):
        tries.append(1)
        raise PermissionError("in use")
    monkeypatch.setattr(vw.os, "replace", busy)
    b.ext_set_gain(.2)
    assert sysm.vols() == [.8] and not os.path.exists(state_file)
    for _ in range(30):
        b.ext_set_gain(.2)                                # 1 秒内不再试（不每轮开文件 / 刷日志）
    assert sysm.vols() == [.8] and len(tries) == 1
    monkeypatch.setattr(vw.os, "replace", real)
    b._save_fail_until = 0.0                              # 过了 1 秒
    b.ext_set_gain(.2)
    assert sysm.vols() == [.16] and os.path.exists(state_file)
    del b
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.8]


def test_recover_keeps_user_raise_after_crash(state_file):
    """崩溃后用户把网易云调得比原音量还高：我们只会往下调，这是用户自己调的 → 不覆盖。"""
    sysm = System(Sess("cloudmusic.exe", 10, .6))
    b = sysm.backend()
    b.ext_set_gain(.5)
    del b
    sysm.sess[0].SimpleAudioVolume.v = f32(.9)
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.9] and not os.path.exists(state_file)


def test_recover_lowered_values_restored(state_file):
    """比原音量低的一律还原（分不出用户有没有又往下调过：宁可还原，也不让网易云一直停在被压低的音量）。播放器重开（键对不上）也一样。"""
    for cur in (.4, .3, .05, 0.0):
        sysm = System(Sess("cloudmusic.exe", 10, .8))
        b = sysm.backend()
        b.ext_set_gain(.5)
        del b
        sysm.sess = [Sess("cloudmusic.exe", 77, cur)]
        sysm.backend()._recover_backup()
        assert sysm.vols() == [.8], cur


def test_emergency_restore_then_late_audio_thread(state_file, monkeypatch):
    """退出兜底先按备份还原（ext_sounding_now），卡住的音频线程后来又走到 ext_restore：结果仍是原音量，不会被抬高。"""
    sysm = System(Sess("cloudmusic.exe", 10, .6))
    b = sysm.backend()
    b.ext_set_gain(.5)
    emergency = sysm.backend()
    emergency._recover_backup()
    assert sysm.vols() == [.6]
    b.ext_restore()
    assert sysm.vols() == [.6] and not os.path.exists(state_file)


def test_mixer_change_mid_play_follows_slider(state_file):
    """放歌中用户在音量合成器里改了网易云：这个音量由播放条滑块管，下次设增益时按我们的值盖回去；停歌后回到原音量。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(.5)
    sysm.sess[0].SimpleAudioVolume.v = f32(.1)
    b.ext_set_gain(.5)
    assert sysm.vols() == [.4]
    b.ext_restore()
    assert sysm.vols() == [.8]


def test_failed_write_never_blocks_restore(state_file, monkeypatch):
    """第三轮审查 1：停歌时冒出一个新会话、这时备份写失败：还原（设回原音量）不等备份，照样还原。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8, "a"))
    b = sysm.backend()
    b.ext_set_gain(.3)
    sysm.sess.append(Sess("cloudmusic.exe", 10, .24, "b"))

    def busy(a, c):
        raise PermissionError("in use")
    monkeypatch.setattr(vw.os, "replace", busy)
    b.ext_restore()
    assert sysm.vols() == [.8, .8]


def test_recover_error_does_not_record_lowered_as_original(state_file):
    """第三轮审查 2：有待还原的备份、读会话一时出错：这一轮不碰播放器，不把还压着的音量当原音量记下。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(.25)
    del b
    nb = sysm.backend()
    real = Vol.GetMasterVolume
    calls = []

    def flaky(self):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("COM busy")
        return real(self)
    Vol.GetMasterVolume = flaky
    try:
        nb._recover_backup()                               # 第一次读出错：备份留着
        assert sysm.vols() == [.2] and os.path.exists(state_file)
        nb.ext_set_gain(.5)                                # 下一次：先还原、再按真正的原音量 .8 算
    finally:
        Vol.GetMasterVolume = real
    assert sysm.vols() == [.4]
    nb.ext_restore()
    assert sysm.vols() == [.8] and not os.path.exists(state_file)


def test_recover_fallback_never_louder_than_user(state_file):
    """第三轮审查 4：播放器重开、键对不上时按最小的原音量还原（不会比用户原来的任何一个会话更响）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .4, "a"), Sess("cloudmusic.exe", 10, .9, "b"))
    b = sysm.backend()
    b.ext_set_gain(.1)
    del b
    sysm.sess = [Sess("cloudmusic.exe", 50, .04)]
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.4]


def test_pending_restored_when_player_opens_on_its_own(state_file, monkeypatch):
    """第四轮审查 2：崩溃时网易云也关了；之后用户自己打开网易云（Seamstress 不放外部播放器 / 只放本地）：
    音频线程每秒的扫描（apply_duck）看到它就还原，不用等 Seamstress 下次用网易云放歌。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b.ext_set_gain(.1)
    del b
    sysm.sess = []
    nb = sysm.backend()
    nb._recover_backup()
    nb.apply_duck(1.0, True)
    assert os.path.exists(state_file)
    sysm.sess = [Sess("cloudmusic.exe", 90, .08)]
    nb._pending_poll_at = 0.0
    nb.apply_duck(1.0, True)
    assert sysm.vols() == [.8] and not os.path.exists(state_file)


def test_meter_reads_during_failed_recovery(state_file, monkeypatch):
    """第四轮审查 3：待还原时读会话出错：判断在不在放仍然看得到网易云的会话（不会读成「没在放」而漏按暂停）。"""
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    b._ext_pending = {"at": time.time(), "vols": {"x|y": .9}}
    monkeypatch.setattr(b, "_ext_recover", lambda: False)
    assert len(b._ext()) == 1


def test_other_player_pending_restored(state_file):
    """第四轮审查 5：崩溃后在设置里把外部播放器换成了别的：网易云那条照样等它出现再还原。"""
    sysm = System(Sess("cloudmusic.exe", 10, .1))
    with open(state_file, "w") as f:
        json.dump({"ext:cloudmusic.exe": {"at": time.time(), "vols": {"10|cloudmusic.exe/10": .7}}}, f)
    g = dict(G, external_player_process="spotify.exe")
    b = vw.WinBackend(g)
    b._sessions = lambda: [(s, s.name, s.pid) for s in sysm.sess]
    b._recover_backup()
    assert sysm.vols() == [.7] and not os.path.exists(state_file)


def test_emergency_restore_keeps_backup_file(state_file):
    """第四轮审查 8：退出兜底的临时对象只还原、不删备份：卡住的音频线程之后再压低、然后进程被杀，下次启动仍能还原。"""
    sysm = System(Sess("cloudmusic.exe", 10, .6))
    b = sysm.backend()
    b.ext_set_gain(.5)
    e = sysm.backend()
    e._keep_backup = True
    e._recover_backup()
    assert sysm.vols() == [.6] and os.path.exists(state_file)
    b.ext_set_gain(.2)                                     # 卡住的音频线程醒来又压低
    del b                                                  # 然后被杀
    sysm.backend()._recover_backup()
    assert sysm.vols() == [.6] and not os.path.exists(state_file)


def test_session_vanishes_mid_play_live_one_not_raised(state_file):
    """第五轮审查 1：同一进程两个会话 a=.3、b=.8，压低后 b 没了、停歌；之后的轮询不能把还活着的 a 抬到 b 的 .8。"""
    sysm = System(Sess("cloudmusic.exe", 10, .3, "a"), Sess("cloudmusic.exe", 10, .8, "b"))
    b = sysm.backend()
    b.ext_set_gain(.5)
    sysm.sess = sysm.sess[:1]
    b.ext_restore()
    assert sysm.vols() == [.3]
    b._pending_poll_at = 0.0
    b.apply_duck(1.0, True)
    assert sysm.vols() == [.3] and not os.path.exists(state_file)


def test_recover_error_does_not_break_startup(state_file):
    """第五轮审查 2：启动时还原外部播放器出错，不让 init 抛出（音频线程起不来 = 没有音乐）；备份留着。"""
    with open(state_file, "w") as f:
        json.dump({"ext:cloudmusic.exe": {"at": time.time(), "vols": {"1|a": .7}}}, f)
    b = vw.WinBackend(G)
    calls = []

    def sess():
        calls.append(1)
        if len(calls) > 1:
            raise OSError("COM busy")
        return []
    b._sessions = sess
    b._recover_backup()
    assert os.path.exists(state_file)


def test_pending_expires_during_long_run(state_file):
    sysm = System()
    b = sysm.backend()
    b._ext_pending = {"at": time.time() - 8 * 86400, "vols": {"1|a": .7}}
    b.apply_duck(1.0, True)
    assert b._ext_pending is None


# ---------- 第八轮审查 1：停歌 / 暂停后马上退出，渐弱的尾巴也听不到 ----------
def _stop_then_quit(monkeypatch, how, ext_vol=0.0, media_after=True, meter=True):
    """音量 ext_vol 时放歌，停止（how="stop"）或暂停（how="pause"），0.1 秒后退出（_hard_restore）。
    媒体控制（media_after=True）在按了暂停之后马上说「已经暂停」；False = 读不到（按记的状态）。音量表还听得到渐弱（meter）。
    返回 (sysm, b, eng, events)。"""
    from test_engine import make
    from seamstress import audio, media_win, netease
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    sysm.sess[0].SimpleAudioVolume = Tracked(.8)
    Tracked.hist = []
    clock = [1000.0]
    events = []
    monkeypatch.setattr(audio.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    state = {"playing": True}

    def press():
        events.append(("press", round(clock[0], 2), sysm.vols()))
        state["playing"] = not state["playing"]
    monkeypatch.setattr(vw, "press_play_pause", press)
    monkeypatch.setattr(media_win, "playing", lambda player: state["playing"] if media_after else None)   # False：读不到（按记的状态）
    eng, cfg, _ = make(monkeypatch)
    monkeypatch.setattr(audio.sys, "platform", "win32")
    eng.backend = b = sysm.backend()
    monkeypatch.setattr(b, "_ext_sounding", lambda secs=.4: events.append(("meter",)) or meter)
    monkeypatch.setattr(b, "_ext_steady", lambda secs: False)
    cfg.general["music_volume_ext"] = ext_vol
    eng._cmd_play(cfg.moments["rift"])
    for _ in range(10):
        clock[0] += .03
        eng._tick(0.03, clock[0])
    if how == "stop":
        eng._begin_stop(notify=False)
        while eng.current:
            clock[0] += .03
            eng._tick(0.03, clock[0])
    else:
        eng._pause()
    assert [e[0] for e in events].count("press") == 1, events
    events.clear()

    def sleep(secs):
        events.append(("sleep", round(secs, 2), sysm.vols()))
        clock[0] += secs
    monkeypatch.setattr(audio.time, "sleep", sleep)
    monkeypatch.setattr(vw.time, "sleep", sleep)
    clock[0] += .1
    monkeypatch.setattr(netease, "launched_by_us", None)
    monkeypatch.setattr(netease, "commanded", True)
    eng._hard_restore()
    return sysm, b, eng, events


@pytest.mark.parametrize("how", ["stop", "pause"])
@pytest.mark.parametrize("media_after", [True, False])
def test_quit_right_after_stop_at_volume_zero_waits_fade(monkeypatch, state_file, how, media_after):
    """音量 0 时停止 / 暂停，0.1 秒后退出：以前 ext_pause_verified 看到「已经暂停」就不按也不等，立刻还原——渐弱的尾巴以原音量响出来。
    现在：不再判断、不再按，等到渐弱过去（按暂停 + FADE_SECS + 0.3）才还原；还原之前会话音量一直是 0。"""
    sysm, b, eng, events = _stop_then_quit(monkeypatch, how, media_after=media_after)
    want = round(b.FADE_SECS + .3 - .1 - (.03 if how == "stop" else 0), 2)
    assert [e[0] for e in events] == ["sleep"], events
    assert events[0][2] == [0.0] and abs(events[0][1] - want) <= .04, events
    assert all(v == 0.0 for v in Tracked.hist[:-1]) and sysm.vols() == [.8]
    assert b.pause_sent and eng.restored and eng.ext_restore_at is None


@pytest.mark.parametrize("how", ["stop", "pause"])
def test_quit_right_after_stop_loud_does_not_press_again(monkeypatch, state_file, how):
    """音量不小（音量表可信）：退出时音量表还听得到渐弱，以前会再按一次 = 把网易云按回播放。现在不看音量表、不按，等渐弱过去再还原。"""
    sysm, b, eng, events = _stop_then_quit(monkeypatch, how, ext_vol=.5, meter=True)
    assert [e[0] for e in events] == ["sleep"], events
    assert events[0][2] == [.4] and sysm.vols() == [.8]


def test_quit_long_after_pause_checks_normally(monkeypatch, state_file):
    """暂停之后过了渐弱期才退出：照常判断（媒体控制说已经暂停 → 不按、不等，直接还原）；继续之后退出：照常按暂停。"""
    sysm, b, eng, events = _stop_then_quit(monkeypatch, "pause")
    assert events[0][0] == "sleep"
    b._paused_at -= 3.0                                  # 再来一遍：当成暂停后 3 秒才退出
    events.clear()
    eng.restored = False
    sysm.sess[0].SimpleAudioVolume.v = 0.0
    eng._hard_restore()
    assert not [e for e in events if e[0] in ("sleep", "press")], events
    # 继续之后：_paused_at 清掉
    assert eng.current and eng.paused_at is not None
    eng._resume()
    assert b._paused_at is None


class _Proc:
    def __init__(self, table, pid, asked):
        self.table, self.pid, self.asked = table, pid, asked

    def name(self):
        self.asked.append(self.table[self.pid][0])
        return self.table[self.pid][0]

    def create_time(self):
        return self.table[self.pid][1]


class _S:
    """假的 pycaw 会话：Process 和 pycaw 一样，进程没了是 None；State 2 = AudioSessionStateExpired。"""
    def __init__(self, table, pid, asked, state=1):
        self.table, self.ProcessId, self.asked, self.State = table, pid, asked, state
        self.SimpleAudioVolume, self.InstanceIdentifier = Vol(.8), "iid%s" % pid

    @property
    def Process(self):
        return _Proc(self.table, self.ProcessId, self.asked) if self.ProcessId in self.table else None


def _fake_pycaw(monkeypatch, live, table):
    import sys
    import types
    mod = types.ModuleType("pycaw.pycaw")
    mod.AudioUtilities = types.SimpleNamespace(GetAllSessions=lambda: list(live))
    monkeypatch.setitem(sys.modules, "pycaw", types.ModuleType("pycaw"))
    monkeypatch.setitem(sys.modules, "pycaw.pycaw", mod)
    ctimes = []
    monkeypatch.setattr(vw.WinBackend, "_proc_ctime",
                        staticmethod(lambda pid: ctimes.append(pid) or (table[pid][1] if pid in table else None)))
    return ctimes


def test_session_names_cached_by_pid(monkeypatch, state_file):
    """第八轮审查 5：枚举会话时进程名按进程号缓存（补设每 0.05 秒一次，不每次都用 psutil 查名字）；进程没了就从缓存里删掉。
    第九轮审查 2：缓存命中时核对进程创建时间（比查名字便宜）。"""
    asked = []
    table = {10: ("CloudMusic.exe", 100.0), 20: ("League of Legends.exe", 200.0)}
    live = [_S(table, 0, asked), _S(table, 10, asked), _S(table, 20, asked)]
    ctimes = _fake_pycaw(monkeypatch, live, table)
    b = vw.WinBackend(G)
    for _ in range(5):
        got = [(n, p) for _, n, p in b._sessions()]
    assert got == [("cloudmusic.exe", 10), ("league of legends.exe", 20)]
    assert sorted(asked) == ["CloudMusic.exe", "League of Legends.exe"]
    assert len(ctimes) == 8                              # 之后 4 次 × 2 个进程：只核对创建时间
    live.pop(1)                                          # 进程号 10 先消失
    del table[10]
    b._sessions()
    table[10] = ("other.exe", 300.0)                     # 再被别的进程复用
    live.append(_S(table, 10, asked))
    assert ("other.exe", 10) in [(n, p) for _, n, p in b._sessions()]


def test_expired_session_of_dead_process_is_skipped(monkeypatch, state_file):
    """第九轮审查 2：网易云退出后它的会话还会留在枚举里（State 2 = Expired）。按缓存的名字它还像网易云：
    要当它不在了——ext_restore 才会留下待还原（gone），不会把音量设到死会话上就当还原完了。"""
    asked = []
    table = {10: ("cloudmusic.exe", 100.0)}
    live = [_S(table, 10, asked)]
    _fake_pycaw(monkeypatch, live, table)
    b = vw.WinBackend(G)
    b.ext_set_gain(.25)
    assert [round(live[0].SimpleAudioVolume.v, 4)] == [.2]
    live[0].State = 2                                    # 网易云关掉了：会话过期（进程号缓存里还有它）
    assert b._sessions() == []
    b.ext_restore()
    assert "ext:cloudmusic.exe" in read(state_file)      # 留了一条待还原：下次见到它再设回去
    assert b._ext_pending and list(b._ext_pending["vols"].values()) == [pytest.approx(.8)]


def test_pid_reuse_not_named_from_cache(monkeypatch, state_file):
    """第九轮审查 2：网易云的进程退出、会话还在枚举里（没标成 Expired），进程号又被别的程序复用：
    缓存里的创建时间对不上 → 重新查名字，不会把别的程序当成网易云去改它的音量。"""
    asked = []
    table = {10: ("cloudmusic.exe", 100.0)}
    sess = _S(table, 10, asked)
    live = [sess]
    _fake_pycaw(monkeypatch, live, table)
    b = vw.WinBackend(G)
    assert [n for _, n, _ in b._sessions()] == ["cloudmusic.exe"]
    table[10] = ("chrome.exe", 500.0)                    # 同一个进程号，换成了别的进程
    assert [n for _, n, _ in b._sessions()] == ["chrome.exe"]
    b.ext_set_gain(.25)
    assert sess.SimpleAudioVolume.sets == 0              # 没去改别的程序的音量
    clock = [time.monotonic() + 5]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    del table[10]                                        # 进程没了（读不到创建时间）、会话还在：
    assert b._sessions() == []                           # 过了核对间隔（第十轮审查 4：别的程序最多每秒核对一次）→ 跳过


def test_name_cache_rechecks_only_acted_names_every_time(monkeypatch, state_file):
    """第十轮审查 4：名字是我们要改音量的程序（网易云 / LOL）的进程号每次都核对创建时间；别的程序每个进程号最多每秒核对一次。
    别的程序的进程号被网易云复用：最多晚 1 秒认出来；网易云的进程号被别的程序复用：马上认出来，绝不去改它的音量。"""
    asked = []
    table = {10: ("CloudMusic.exe", 100.0), 20: ("League of Legends.exe", 200.0), 30: ("chrome.exe", 300.0)}
    live = [_S(table, 10, asked), _S(table, 20, asked), _S(table, 30, asked)]
    ctimes = _fake_pycaw(monkeypatch, live, table)
    clock = [1000.0]
    monkeypatch.setattr(vw.time, "monotonic", lambda: clock[0])
    b = vw.WinBackend(G)
    for i in range(10):                                  # 0.5 秒，每 0.05 秒一次
        clock[0] = 1000.0 + .05 * i
        b._sessions()
    assert sorted(set(ctimes)) == [10, 20] and len(ctimes) == 18    # chrome 没再核对
    clock[0] = 1001.0
    b._sessions()
    assert ctimes.count(30) == 1                         # 过了 1 秒：chrome 核对一次
    table[10] = ("chrome.exe", 900.0)                    # 网易云的进程号被别的程序复用：下一次就认出来
    clock[0] += .05
    assert ("chrome.exe", 10) in [(n, p) for _, n, p in b._sessions()]
    b.ext_set_gain(.25)
    assert live[0].SimpleAudioVolume.sets == 0
    table[30] = ("cloudmusic.exe", 950.0)                # chrome 的进程号被网易云复用：最多 1 秒后认出来
    clock[0] += 1.0
    assert ("cloudmusic.exe", 30) in [(n, p) for _, n, p in b._sessions()]


def test_ext_lowered_win(state_file):
    sysm = System(Sess("cloudmusic.exe", 10, .8))
    b = sysm.backend()
    assert not b.ext_lowered()
    b.ext_set_gain(.5)
    assert b.ext_lowered()
    b.ext_set_gain(1.0)
    assert not b.ext_lowered()
    b.ext_set_gain(0.0)
    b.ext_restore()
    assert not b.ext_lowered()


def test_ext_lowered_mac(monkeypatch):
    from seamstress import volume_mac
    b = volume_mac.MacBackend({})
    assert not b.ext_lowered()
    b.ext_tap, b.ext_gain = object(), .3
    assert b.ext_lowered()
    b.ext_gain = 1.0
    assert not b.ext_lowered()
