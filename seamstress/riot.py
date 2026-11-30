"""与 Riot 官方本地接口通信（只读，不注入、不改内存，符合 Riot 第三方应用政策）。

- LCU API：客户端阶段（大厅/匹配/BP/结算）。凭据从 LeagueClientUx 进程参数或 lockfile 读取。
- Live Client Data API：https://127.0.0.1:2999 ，对局内事件和玩家存活状态。
"""
from __future__ import annotations

import base64
import logging
import os
import re
import threading
import time
from typing import Callable

import requests
import urllib3

from .detector import GameDetector, IN_GAME_PHASES, Moment

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
log = logging.getLogger(__name__)

LIVE = "https://127.0.0.1:2999/liveclientdata"


def find_lcu_credentials(league_path: str) -> tuple[int, str] | None:
    """返回 (port, password)。优先读进程命令行，其次读 lockfile。"""
    try:
        import psutil
        for proc in psutil.process_iter(["name", "cmdline"]):
            if (proc.info.get("name") or "").lower() in ("leagueclientux.exe", "leagueclientux"):
                cmd = " ".join(proc.info.get("cmdline") or [])
                port = re.search(r"--app-port=(\d+)", cmd)
                token = re.search(r"--remoting-auth-token=([\w-]+)", cmd)
                if port and token:
                    return int(port.group(1)), token.group(1)
    except Exception as e:  # 权限不足等
        log.debug("读取进程参数失败：%s", e)
    lock = os.path.join(league_path, "lockfile")
    if os.path.exists(lock):
        try:
            with open(lock, encoding="utf-8") as f:
                parts = f.read().strip().split(":")
            return int(parts[2]), parts[3]
        except Exception as e:
            log.debug("读取 lockfile 失败：%s", e)
    return None


class LcuClient:
    def __init__(self, league_path: str):
        self.league_path = league_path
        self.base = ""
        self.s = requests.Session()
        self.s.verify = False

    def connect(self) -> bool:
        cred = find_lcu_credentials(self.league_path)
        if not cred:
            self.base = ""
            return False
        port, pw = cred
        self.base = f"https://127.0.0.1:{port}"
        token = base64.b64encode(f"riot:{pw}".encode()).decode()
        self.s.headers["Authorization"] = f"Basic {token}"
        return True

    def get(self, path: str):
        if not self.base and not self.connect():
            raise ConnectionError("LCU 未连接")
        try:
            r = self.s.get(self.base + path, timeout=2)
        except requests.RequestException:
            self.base = ""
            raise
        r.raise_for_status()
        return r.json()

    def phase(self) -> str:
        return str(self.get("/lol-gameflow/v1/gameflow-phase"))

    def set_game_music_mute(self, mute: bool) -> bool | None:
        """改英雄联盟自己的游戏设置：只静音“音乐”，技能/语音/环境音不变。
        返回修改前的静音状态；失败返回 None。对下一次进入游戏生效。"""
        data = self.get("/lol-game-settings/v1/game-settings")
        vkey = next((k for k in data if k.lower() == "volume"), None)
        if not vkey or not isinstance(data[vkey], dict):
            log.warning("没找到游戏音量设置，无法自动关闭游戏音乐")
            return None
        mkey = next((k for k in data[vkey] if k.lower() == "musicmute"), "MusicMute")
        before = bool(data[vkey].get(mkey, False))
        if before != mute:
            r = self.s.patch(self.base + "/lol-game-settings/v1/game-settings", json={vkey: {mkey: mute}}, timeout=3)
            r.raise_for_status()
            try:
                self.s.post(self.base + "/lol-game-settings/v1/save", timeout=3)
            except Exception:
                pass
        return before

    def end_of_game_result(self) -> str | None:
        """兜底：从结算数据里判断输赢。返回 'victory' / 'defeat' / None。"""
        try:
            data = self.get("/lol-end-of-game/v1/eog-stats-block")
        except Exception:
            return None
        for t in data.get("teams", []):
            if t.get("isPlayerTeam"):
                return "victory" if t.get("isWinningTeam") else "defeat"
        stats = (data.get("localPlayer") or {}).get("stats") or {}
        if stats.get("WIN"):
            return "victory"
        if stats.get("LOSE"):
            return "defeat"
        return None


class Watcher(threading.Thread):
    """后台线程：轮询客户端阶段 + 对局数据，回调给 Director。"""

    def __init__(self, cfg, on_phase: Callable[[str], None], on_moment: Callable[[Moment], None],
                 on_status: Callable[[dict], None], on_loaded: Callable[[bool], None] = lambda b: None):
        super().__init__(daemon=True, name="watcher")
        self.cfg = cfg
        self.on_phase = on_phase
        self.on_moment = on_moment
        self.on_status = on_status
        self.on_loaded = on_loaded
        self.loaded = False
        self.music_muted_port = None       # 已对哪次客户端连接关闭过游戏音乐
        self.music_mute_before: bool | None = None
        self.lcu = LcuClient(cfg.general["league_path"])
        self.live = requests.Session()
        self.live.verify = False
        self._stop = threading.Event()
        self.phase = "None"
        self.detector: GameDetector | None = None
        self.result_seen = False

    def stop(self):
        self._stop.set()

    def run(self):
        interval = float(self.cfg.general.get("poll_interval", 0.5))
        last_phase_poll = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last_phase_poll >= 1.0:
                last_phase_poll = now
                self._poll_phase()
            if self.phase in IN_GAME_PHASES or self.phase == "None":
                self._poll_live()
            self._stop.wait(interval)

    def _poll_phase(self):
        try:
            phase = self.lcu.phase()
            lcu_ok = True
        except Exception:
            phase, lcu_ok = "None", False
        if phase != self.phase:
            log.info("客户端阶段：%s -> %s", self.phase, phase)
            prev, self.phase = self.phase, phase
            if phase in IN_GAME_PHASES and prev not in IN_GAME_PHASES:
                self.detector = GameDetector()
                self.result_seen = False
            if phase not in IN_GAME_PHASES and self.loaded:
                self.loaded = False
                self.on_loaded(False)
            if phase in ("WaitingForStats", "PreEndOfGame", "EndOfGame") and not self.result_seen:
                res = self.lcu.end_of_game_result()
                if res:
                    self.result_seen = True
                    self.on_moment(Moment(res, detail="LCU 结算"))
            self.on_phase(phase)
        self.on_status({"lcu": lcu_ok, "phase": phase})
        if lcu_ok and self.cfg.general.get("mute_game_music", True) and self.music_muted_port != self.lcu.base:
            self.music_muted_port = self.lcu.base
            try:
                before = self.lcu.set_game_music_mute(True)
                if before is not None:
                    if self.music_mute_before is None:
                        self.music_mute_before = before
                    log.info("已关闭英雄联盟自带的游戏音乐（技能音效不受影响，下一局生效）")
            except Exception as e:
                log.warning("关闭游戏音乐失败：%s", e)

    def restore_game_music(self):
        """退出时把游戏音乐设置还原（客户端还开着的话）。"""
        if self.music_mute_before is False:
            try:
                self.lcu.set_game_music_mute(False)
                log.info("已恢复英雄联盟游戏音乐设置")
            except Exception as e:
                log.warning("恢复游戏音乐设置失败：%s", e)

    def _poll_live(self):
        try:
            events = self.live.get(f"{LIVE}/eventdata", timeout=1).json().get("Events", [])
            players = self.live.get(f"{LIVE}/playerlist", timeout=1).json()
            active = self.live.get(f"{LIVE}/activeplayername", timeout=1).json()
        except Exception:
            self.on_status({"game": False})
            return
        if not isinstance(players, list):  # 加载界面时会返回错误对象
            return
        self.on_status({"game": True})
        max_id = max((int(e.get("EventID", -1)) for e in events), default=-1)
        if self.detector is None or max_id < self.detector.last_event_id:  # 新的一局
            self.detector = GameDetector()
            self.result_seen = False
        if not self.loaded and any(e.get("EventName") == "GameStart" for e in events):
            self.loaded = True        # 真正进入峡谷（加载界面结束）
            self.on_loaded(True)
        for m in self.detector.update(events, players, str(active)):
            if m.id in ("victory", "defeat"):
                if self.result_seen:
                    continue
                self.result_seen = True
            self.on_moment(m)
