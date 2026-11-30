"""macOS：系统没有“每个程序单独的音量”，所以用 macOS 14.2+ 的 Core Audio 进程 Tap。

辅助程序 lolduck（mac/lolduck.swift 编译而来）会把指定进程的声音静音并接管，
再按我们给的倍率重新播放出来，从而实现“只把 LOL 的声音渐变到 0”。
Tap 只在需要压低时存在；它一退出（包括本程序崩溃），系统会立刻恢复原声，所以不会卡在静音。
"""
from __future__ import annotations

import collections
import logging
import os
import subprocess
import threading
import time

import psutil

from .config import resource_dir

log = logging.getLogger(__name__)

APPLESCRIPT_PLAYERS = {"spotify": "Spotify", "music": "Music"}


def helper_path() -> str:
    return os.path.join(resource_dir(), "mac", "lolduck")


def find_pids(prefixes: list[str]) -> list[int]:
    pre = [p.lower() for p in prefixes]
    out = []
    for p in psutil.process_iter(["name"]):
        n = (p.info.get("name") or "").lower()
        if any(n.startswith(x) for x in pre):
            out.append(p.pid)
    return sorted(out)


class Tap:
    """一个 lolduck tap 子进程。"""

    def __init__(self, pids: list[int], gain: float):
        self.pids = pids
        self.proc = subprocess.Popen(
            [helper_path(), "tap", *map(str, pids)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self.levels: collections.deque = collections.deque(maxlen=400)
        threading.Thread(target=self._read, daemon=True).start()
        self.set(gain)

    def _read(self):
        """lolduck 每 25 毫秒输出一行 “l 0.523”：被接管声音的原始峰值（不受音量倍率影响）。"""
        try:
            for line in self.proc.stdout:
                if line.startswith("l "):
                    try:
                        self.levels.append((time.monotonic(), float(line[2:])))
                    except ValueError:
                        pass
        except Exception:
            pass

    def drain(self):
        out = []
        while self.levels:
            out.append(self.levels.popleft())
        return out

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def error(self) -> str:
        try:
            return (self.proc.stderr.read() or "").strip() if self.proc.stderr else ""
        except Exception:
            return ""

    def set(self, gain: float):
        if not self.alive:
            return
        try:
            self.proc.stdin.write(f"g {gain:.4f}\n")
            self.proc.stdin.flush()
        except Exception:
            pass

    def close(self):
        if self.alive:
            try:
                self.proc.stdin.write("q\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=1)
            except Exception:
                self.proc.kill()


class MacBackend:
    def __init__(self, general: dict):
        self.lol_prefixes = list(general.get("mac_game_processes") or ["League of Legends", "LeagueClient"])
        self.player = str(general.get("mac_external_player") or "NeteaseMusic")
        self.lol_tap: Tap | None = None
        self.ext_tap: Tap | None = None
        self.ext_gain = 0.0
        self._warned = False
        self._keep_muted = False   # 暂停没成功：先让 tap 一直静音，保证“停止”真的听不到

    def init(self):
        if not os.path.exists(helper_path()):
            log.warning("找不到 mac/lolduck，无法压低 LOL 音量。请用 run_mac.sh 启动（会自动编译）。")

    def _start_tap(self, pids: list[int], gain: float) -> Tap | None:
        if not pids or not os.path.exists(helper_path()):
            return None
        try:
            return Tap(pids, gain)
        except Exception as e:
            log.warning("启动 lolduck 失败：%s", e)
            return None

    def _check(self, tap: Tap | None) -> Tap | None:
        if tap and not tap.alive:
            err = tap.error()
            code = tap.proc.returncode
            if code != 2 and not self._warned:  # 2 = 这些进程还没有发出声音，正常
                self._warned = True
                log.warning("lolduck 退出（%s）：%s。请确认 系统设置 > 隐私与安全性 > "
                            "屏幕与系统录音 里已允许“终端”/本程序录制系统音频。", code, err)
            return None
        return tap

    # ---------- LOL ----------
    def apply_duck(self, value: float, settled_at_full: bool):
        if settled_at_full:
            if self.lol_tap:
                self.lol_tap.close()
                self.lol_tap = None
            return
        pids = find_pids(self.lol_prefixes)
        self.lol_tap = self._check(self.lol_tap)
        if self.lol_tap and self.lol_tap.pids != pids:
            self.lol_tap.close()
            self.lol_tap = None
        if not self.lol_tap:
            self.lol_tap = self._start_tap(pids, value)
        if self.lol_tap:
            self.lol_tap.set(value)

    # ---------- 外部播放器 ----------
    def _osascript(self, script: str) -> str:
        try:
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3)
            return r.stdout.strip()
        except Exception as e:
            log.debug("osascript 失败：%s", e)
            return ""

    def _apple_app(self) -> str | None:
        return APPLESCRIPT_PLAYERS.get(self.player.lower())

    def _is_playing(self) -> bool:
        app = self._apple_app()
        if app:
            if not find_pids([app]):
                return False
            return self._osascript(f'tell application "{app}" to get player state as string') == "playing"
        pids = find_pids([self.player])
        if not pids or not os.path.exists(helper_path()):
            return False
        r = subprocess.run([helper_path(), "running", *map(str, pids)], capture_output=True, text=True)
        return r.stdout.strip() == "1"

    def ext_prepare(self, mute: bool = True) -> bool:
        self._keep_muted = False
        playing = self._is_playing()
        self.ext_gain = 0.0 if mute else 1.0
        self.ext_tap = self._check(self.ext_tap) or self._start_tap(find_pids([self.player]), self.ext_gain)
        if self.ext_tap:
            self.ext_tap.set(self.ext_gain)
        return playing

    def _media_key(self):
        if os.path.exists(helper_path()):
            subprocess.run([helper_path(), "playpause"], timeout=3)

    def ext_play(self):
        app = self._apple_app()
        if app:
            self._osascript(f'tell application "{app}" to play')
        else:
            self._media_key()

    def _sounding(self, secs: float = 0.5) -> bool | None:
        """播放器这会儿有没有在出声（看 lolduck 读到的原始峰值，不受静音倍率影响）。None = 没法判断。"""
        tap = self._check(self.ext_tap)
        if not tap:
            pids = find_pids([self.player])
            if not pids:
                return False
            if not os.path.exists(helper_path()):
                return None
            tap = self.ext_tap = self._start_tap(pids, self.ext_gain)
            if not tap:
                return None
        t0 = time.monotonic()
        end = t0 + secs
        while time.monotonic() < end:
            time.sleep(0.05)
            if not tap.alive:
                return False if tap.proc.returncode == 2 else None   # 2 = 进程没在出声
        return any(lv > 0.003 for t, lv in list(tap.levels) if t >= t0)

    def _menu_pause(self) -> bool:
        """媒体键没送到网易云时：点它菜单栏里的“暂停”（需要“辅助功能”权限）。"""
        script = (f'tell application "System Events" to tell process "{self.player}"\n'
                  '  repeat with mb in menu bar items of menu bar 1\n'
                  '    try\n'
                  '      repeat with mi in menu items of menu 1 of mb\n'
                  '        set n to name of mi\n'
                  '        if n is not missing value and (n contains "暂停" or n contains "Pause") then\n'
                  '          click mi\n'
                  '          return "ok"\n'
                  '        end if\n'
                  '      end repeat\n'
                  '    end try\n'
                  '  end repeat\n'
                  'end tell')
        return self._osascript(script) == "ok"

    def ext_pause(self):
        app = self._apple_app()
        if app:
            self._osascript(f'tell application "{app}" to pause')
            return
        # 网易云等：媒体键是“播放/暂停”切换，按之前先确认它真的在出声，按完再确认停了，
        # 否则会把已经暂停的又按成播放（停一秒又继续放的原因）。
        before = self._sounding(0.4)
        if before is False:
            log.info("播放器已经没在出声，不用再按暂停")
            return
        self._media_key()
        if before is None:
            return
        if self._sounding(0.8) is False:
            return
        log.info("媒体键没让网易云停下（可能被别的 App 接走了），改点网易云菜单里的“暂停”")
        if self._menu_pause() and self._sounding(0.8) is False:
            return
        log.info("还是没停下：先把网易云静音，下次放歌时再恢复")
        self._keep_muted = True
        self.ext_set_gain(0.0)

    def ext_set_gain(self, gain: float):
        self.ext_gain = gain
        self.ext_tap = self._check(self.ext_tap)
        if not self.ext_tap:
            # 播放器刚开始出声时才有音频进程，这里补建 tap（节拍分析也需要它）
            self.ext_tap = self._start_tap(find_pids([self.player]), gain)
        if self.ext_tap:
            self.ext_tap.set(gain)

    def ext_restore(self):
        if self._keep_muted and self._check(self.ext_tap):
            return                  # 没暂停成功：保持静音（不然一放开 tap 声音就回来了）
        if self.ext_tap:
            self.ext_tap.close()
            self.ext_tap = None

    # ---------- 节拍分析 ----------
    def music_levels(self, external: bool, now: float):
        # 网易云：从接管它声音的 lolduck 读取峰值；本地文件在 Mac 上暂不分析
        if external and self.ext_tap and self.ext_tap.alive:
            return self.ext_tap.drain()
        return []

    def shutdown(self):
        self._keep_muted = False
        self.apply_duck(1.0, True)
        self.ext_restore()
