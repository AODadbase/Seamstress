"""支持的音乐播放器：选择、启动、试播。

- 网易云音乐：可以给每个场景指定具体的歌 / 歌单 / 专辑，也能搜索。
- Spotify：粘贴链接加歌，能放指定的歌；Apple Music（Mac）：搜你的资料库，能放指定的歌。
- QQ音乐 / 酷狗：只能控制播放 / 暂停，放的是它当前的队列（或导入本地文件）。详见 sources.py。
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time

log = logging.getLogger(__name__)

PLAYERS: dict[str, dict] = {
    "netease":    {"name": "网易云音乐", "win": "cloudmusic.exe", "mac": "NeteaseMusic",
                   "pick": True,  "win_uri": "orpheus://", "mac_app": "NeteaseMusic"},
    "qqmusic":    {"name": "QQ音乐",     "win": "QQMusic.exe",    "mac": "QQMusic",
                   "pick": False, "win_uri": "", "mac_app": "QQMusic"},
    "spotify":    {"name": "Spotify",    "win": "Spotify.exe",    "mac": "Spotify",
                   "pick": True,  "win_uri": "spotify:", "mac_app": "Spotify"},
    "applemusic": {"name": "Apple Music", "win": "AppleMusic.exe", "mac": "Music",
                   "pick": False, "win_uri": "", "mac_app": "Music"},
    "kugou":      {"name": "酷狗音乐",   "win": "KuGou.exe",      "mac": "KugouMusic",
                   "pick": False, "win_uri": "", "mac_app": "KugouMusic"},
}


def current(general: dict) -> str:
    p = str(general.get("player") or "netease")
    return p if p in PLAYERS else "netease"


def apply_to_general(general: dict) -> None:
    """把选中的播放器写进后端用的进程名。"""
    p = PLAYERS[current(general)]
    general["external_player_process"] = p["win"]
    general["mac_external_player"] = p["mac"]


def process_name(pid: str) -> str:
    p = PLAYERS[pid]
    return p["mac"] if sys.platform == "darwin" else p["win"]


def is_running(pid: str) -> bool:
    want = process_name(pid).lower()
    try:
        import psutil
        for proc in psutil.process_iter(["name"]):
            n = (proc.info.get("name") or "").lower()
            if n == want or (sys.platform == "darwin" and n.startswith(want)):
                return True
    except Exception:
        pass
    return False


def launch(pid: str) -> bool:
    """在后台打开播放器（不抢焦点）。成功发起返回 True。"""
    p = PLAYERS[pid]
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", "-g", "-a", p["mac_app"]], timeout=8, check=True)
            return True
        if p["win_uri"] and p["win_uri"] != "orpheus://":
            import ctypes
            ctypes.windll.shell32.ShellExecuteW(None, "open", p["win_uri"], None, None, 7)
            return True
    except Exception as e:
        log.debug("打开播放器失败：%s", e)
    return False


def _win_playing(exe: str) -> bool:
    try:
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        for s in AudioUtilities.GetAllSessions():
            try:
                if s.Process and s.Process.name().lower() == exe.lower():
                    if s.State == 1:
                        return True
                    m = s._ctl.QueryInterface(IAudioMeterInformation)
                    if m.GetPeakValue() > 0.005:
                        return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _mac_playing(pid: str) -> bool | None:
    app = PLAYERS[pid]["mac_app"]
    if app in ("Spotify", "Music"):
        try:
            r = subprocess.run(["osascript", "-e", f'tell application "{app}" to player state as string'],
                               capture_output=True, text=True, timeout=5)
            return r.stdout.strip() == "playing"
        except Exception:
            return None
    return None   # 其他播放器在 Mac 上没法直接问，只能请用户确认


def test(pid: str, backend) -> dict:
    """试播：打开播放器并开始播放，最多等 10 秒看它有没有出声。"""
    if pid not in PLAYERS:
        return {"ok": False, "code": "not_running", "msg": "未知的播放器"}
    if pid == "netease":
        from . import netease
        netease.play("song", netease.PRESETS["victory"][1])
    else:
        if not is_running(pid):
            launch(pid)
            for _ in range(30):
                time.sleep(0.3)
                if is_running(pid):
                    break
            time.sleep(1.5)
        if not is_running(pid):
            return {"ok": False, "running": False, "code": "not_running",
                    "msg": f"没能打开{PLAYERS[pid]['name']}。请先手动打开它（并在里面放过一首歌），再点一次试播。"}
        _play(pid, backend)
    playing = None
    for _ in range(20):
        time.sleep(0.5)
        if sys.platform == "win32":
            if _win_playing(process_name(pid)):
                playing = True
                break
        else:
            r = _mac_playing(pid)
            if r is not None:
                playing = r
                if r:
                    break
    running = is_running(pid)
    if playing:
        msg = f"{PLAYERS[pid]['name']}已经在播放了。听到声音了吗？"
    elif running:
        msg = f"{PLAYERS[pid]['name']}已打开，但没检测到声音。如果你听到了音乐，也可以直接确认。"
    else:
        msg = f"没能打开{PLAYERS[pid]['name']}。请确认已经安装并登录过。"
    code = "playing" if playing else "silent" if running else "not_running"
    return {"ok": bool(running), "running": running, "playing": bool(playing), "code": code, "msg": msg}


def _play(pid: str, backend) -> None:
    if sys.platform == "darwin" and PLAYERS[pid]["mac_app"] in ("Spotify", "Music"):
        subprocess.run(["osascript", "-e", f'tell application "{PLAYERS[pid]["mac_app"]}" to play'], timeout=5)
        return
    try:
        backend.ext_play()
    except Exception as e:
        log.debug("发送播放指令失败：%s", e)


def stop_test(pid: str, backend) -> None:
    if sys.platform == "darwin" and PLAYERS[pid]["mac_app"] in ("Spotify", "Music"):
        subprocess.run(["osascript", "-e", f'tell application "{PLAYERS[pid]["mac_app"]}" to pause'], timeout=5)
        return
    try:
        backend.ext_pause()
    except Exception:
        pass
