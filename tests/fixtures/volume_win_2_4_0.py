# 2.4.0 原样的 volume_win.py（tests/test_volume_backup.py 用它实测：崩溃后装回 2.4.0 读新格式备份文件不出错）。不要改。
"""Windows：用音量合成器里每个程序独立的音频会话（pycaw）控制音量。"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import time

from .config import app_dir

log = logging.getLogger(__name__)
STATE_FILE = os.path.join(app_dir(), ".volume_backup.json")
VK_MEDIA_PLAY_PAUSE = 0xB3


def press_play_pause():
    try:
        u = ctypes.windll.user32
        u.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 1, 0)
        u.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 1 | 2, 0)
    except Exception as e:
        log.warning("发送媒体键失败：%s", e)


def ext_sounding_now(general: dict) -> bool | None:
    """在当前线程单独读一次网易云有没有在出声（退出兜底用：音频线程可能卡着，不能借用它的 COM 对象）。"""
    try:
        import comtypes
        comtypes.CoInitialize()
        return WinBackend(general)._ext_sounding(0.4)
    except Exception:
        return None


class WinBackend:
    def __init__(self, general: dict):
        g = general
        self.lol_names = {n.lower() for n in list(g["game_processes"]) + list(g["client_processes"])}
        self.player = str(g["external_player_process"]).lower()
        self.originals: dict[int, tuple[str, float]] = {}
        self.ext_original: float | None = None
        self._meters: list = []
        self._meters_key = None
        self._meters_at = 0.0

    def init(self):
        import comtypes
        comtypes.CoInitialize()
        self._recover_backup()

    def _sessions(self):
        from pycaw.pycaw import AudioUtilities
        out = []
        for s in AudioUtilities.GetAllSessions():
            try:
                if s.Process:
                    out.append((s, s.Process.name().lower(), s.ProcessId))
            except Exception:
                continue
        return out

    # ---------- LOL ----------
    def apply_duck(self, value: float, settled_at_full: bool):
        changed = False
        for s, name, pid in self._sessions():
            if name not in self.lol_names:
                continue
            vol = s.SimpleAudioVolume
            if pid not in self.originals:
                if settled_at_full:
                    continue
                self.originals[pid] = (name, vol.GetMasterVolume())
                changed = True
            vol.SetMasterVolume(max(0.0, min(1.0, self.originals[pid][1] * value)), None)
        if settled_at_full and self.originals:
            self.originals.clear()
            changed = True
        if changed:
            self._save_backup()

    def _save_backup(self):
        try:
            if self.originals:
                with open(STATE_FILE, "w", encoding="utf-8") as f:
                    json.dump({name: v for name, v in self.originals.values()}, f)
            elif os.path.exists(STATE_FILE):
                os.remove(STATE_FILE)
        except Exception as e:
            log.debug("保存音量备份失败：%s", e)

    def _recover_backup(self):
        if not os.path.exists(STATE_FILE):
            return
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            for s, name, _ in self._sessions():
                if name in data:
                    s.SimpleAudioVolume.SetMasterVolume(float(data[name]), None)
            os.remove(STATE_FILE)
            log.info("已恢复上次未还原的 LOL 音量")
        except Exception as e:
            log.warning("恢复音量备份失败：%s", e)

    # ---------- 外部播放器 ----------
    def _ext(self):
        return [s for s, name, _ in self._sessions() if name == self.player]

    def ext_prepare(self, mute: bool = True) -> bool:
        """mute=True：把播放器音量先降到 0（用于淡入）。返回它是否已经在播放。"""
        playing = False
        for s in self._ext():
            vol = s.SimpleAudioVolume
            if self.ext_original is None:
                self.ext_original = vol.GetMasterVolume()
            if mute:
                vol.SetMasterVolume(0.0, None)
            playing = playing or s.State == 1
        return playing

    def _ext_sounding(self, secs: float = 0.4) -> bool | None:
        """播放器现在有没有在出声（在 secs 秒内反复看音量表，躲开歌曲里很短的安静处）。读不到返回 None。"""
        try:
            from pycaw.pycaw import IAudioMeterInformation
            meters = [s._ctl.QueryInterface(IAudioMeterInformation) for s in self._ext()]
        except Exception:
            return None
        if not meters:
            return False
        end = time.monotonic() + secs
        while True:
            try:
                if max(m.GetPeakValue() for m in meters) > 0.001:
                    return True
            except Exception:
                return None
            if time.monotonic() >= end:
                return False
            time.sleep(0.03)

    def _press_until(self, want_sound: bool) -> None:
        """播放/暂停是同一个切换键：先看现在的状态，需要才按，只按一次。"""
        state = self._ext_sounding()
        if state is None:                 # 读不到状态：只能按一次
            press_play_pause()
            return
        if state == want_sound:
            log.info("播放器已经是%s状态，不用按键", "播放" if want_sound else "暂停")
            return
        # 只按一次。不要“没生效再补按”：网易云暂停时声音会渐弱一小会儿，补按会把它又按成播放
        press_play_pause()

    def ext_play(self):
        self._press_until(True)

    def ext_pause(self):
        self._press_until(False)

    pause_sent = False             # 退出时已经发过暂停键（兜底看到就不再按，免得按回播放）
    FADE_SECS = 1.5                # 网易云暂停后声音会渐弱一会儿：过了这段再复查

    def ext_pause_verified(self):
        """退出时用：按暂停（先确认它在放才按，只按一次），过了渐弱期再复查；还一直有声就写警告日志。

        不补按：_ext_sounding 一读到声音就返回 True，渐弱中补按会把网易云按回播放（见 _press_until 的注释）。
        也不把它的音量调成 0：Windows 会记住应用音量，用户下次自己开网易云会以为坏了。"""
        state = self._ext_sounding()
        if state is False:
            log.info("播放器已经没在出声，不用按暂停")
            return
        self.pause_sent = True
        press_play_pause()
        time.sleep(self.FADE_SECS)
        if self._ext_steady(0.8):
            log.warning("按了暂停，过了 %.1f 秒网易云还一直在出声（媒体键可能被别的程序接走了）", self.FADE_SECS)

    def _ext_steady(self, secs: float) -> bool:
        """secs 秒内每次采样都有声 = 还在放（和 _ext_sounding 相反：要持续有声才算）。读不到算 False。"""
        try:
            from pycaw.pycaw import IAudioMeterInformation
            meters = [s._ctl.QueryInterface(IAudioMeterInformation) for s in self._ext()]
            if not meters:
                return False
            end = time.monotonic() + secs
            while True:
                if max(m.GetPeakValue() for m in meters) <= 0.001:
                    return False
                if time.monotonic() >= end:
                    return True
                time.sleep(0.05)
        except Exception:
            return False

    def ext_set_gain(self, gain: float):
        sess = self._ext()
        if self.ext_original is None and sess:
            self.ext_original = sess[0].SimpleAudioVolume.GetMasterVolume()
        if self.ext_original is None:
            return
        for s in sess:
            s.SimpleAudioVolume.SetMasterVolume(self.ext_original * gain, None)

    def ext_restore(self):
        self.ext_set_gain(1.0)
        self.ext_original = None

    # ---------- 节拍分析用的音量表 ----------
    def music_levels(self, external: bool, now: float):
        """正在放音乐的那个程序（网易云或本程序自己）的瞬时峰值。"""
        key = "ext" if external else "self"
        if key != self._meters_key or now - self._meters_at > 2.0:
            self._meters, self._meters_key, self._meters_at = [], key, now
            try:
                from pycaw.pycaw import IAudioMeterInformation
            except Exception:
                return []
            me = os.getpid()
            for s, name, pid in self._sessions():
                if (external and name == self.player) or (not external and pid == me):
                    try:
                        self._meters.append(s._ctl.QueryInterface(IAudioMeterInformation))
                    except Exception:
                        pass
        if not self._meters:
            return []
        try:
            return [(now, max(m.GetPeakValue() for m in self._meters))]
        except Exception:
            self._meters = []
            return []

    def shutdown(self):
        self.apply_duck(1.0, False)
        self.apply_duck(1.0, True)
        if self.ext_original is not None:
            self.ext_restore()
