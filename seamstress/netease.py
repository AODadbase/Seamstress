"""网易云音乐：解析分享链接，并让本机已登录的网易云客户端播放。

不登录、不下载：用的是网页上“打开客户端播放”按钮同样的 orpheus:// 协议，
播放发生在你自己的客户端里，VIP、音质、版权都和平时一样。
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import time
import sys

log = logging.getLogger(__name__)

TYPES = ("song", "playlist", "album")
TYPE_NAMES = {"song": "歌曲", "playlist": "歌单", "album": "专辑"}

# 赛事经典曲目预设（ID 已在网易云核实存在）
PRESETS: dict[str, tuple[str, str, str]] = {
    # moment: (type, id, 显示名)
    "lobby":        ("playlist", "2472410487", "S1-S16 英雄联盟全球总决赛主题曲"),
    "matchmaking":  ("playlist", "18365384913", "英雄联盟 LPL 赛事场间曲"),
    "champ_select": ("playlist", "3063886556", "英雄联盟比赛 BP 背景音乐"),
    "rift":         ("playlist", "2482201185", "英雄联盟战歌（BGM精选）"),
    "first_blood":  ("song", "400162853", "Silver Scrapes"),
    "dragon":       ("song", "400161902", "Edge of Infinity"),
    "voidgrubs":    ("song", "1342123502", "Awaken"),
    "baron":        ("song", "506196018", "Legends Never Die"),
    "elder_dragon": ("song", "1396151812", "Phoenix"),
    "last_alive":   ("song", "2629484268", "Heavy Is the Crown"),
    "ally_wipe":    ("song", "2754115754", "Sacrifice"),
    "enemy_wipe":   ("song", "1480322977", "Take Over"),
    "pentakill":    ("song", "2065576853", "Mortal Reminder - Pentakill"),
    "victory":      ("song", "29401226", "Warriors"),
    "defeat":       ("song", "1885486806", "Burn It All Down"),
}

_LINK_RE = re.compile(r"(song|playlist|album)\?(?:[^#\s]*&)?id=(\d+)")


def parse_link(text: str) -> tuple[str, str] | None:
    """支持：https://music.163.com/song?id=123、/#/playlist?id=、y.music.163.com/m/...、
    163cn.tv 短链接、或直接写 song:123 / playlist:123。"""
    text = (text or "").strip()
    if not text:
        return None
    m = re.fullmatch(r"(song|playlist|album)[:：](\d+)", text)
    if m:
        return m.group(1), m.group(2)
    m = _LINK_RE.search(text)
    if m:
        return m.group(1), m.group(2)
    short = re.search(r"https?://163cn\.tv/\w+", text)
    if short:
        try:
            import requests
            final = requests.get(short.group(0), timeout=5, allow_redirects=True).url
            m = _LINK_RE.search(final)
            if m:
                return m.group(1), m.group(2)
        except Exception as e:
            log.warning("短链接解析失败：%s", e)
    return None


def lookup_name(kind: str, id_: str) -> str:
    """查歌名/歌单名，只用于显示；失败就返回空。"""
    try:
        import requests
        h = {"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0"}
        if kind == "song":
            d = requests.get("https://music.163.com/api/song/detail",
                             params={"ids": f"[{id_}]"}, headers=h, timeout=5).json()
            s = d["songs"][0]
            return f"{s['name']} - {'/'.join(a['name'] for a in s.get('artists', []))}"
        if kind == "playlist":
            d = requests.get("https://music.163.com/api/v6/playlist/detail",
                             params={"id": id_, "n": 1}, headers=h, timeout=5).json()
            return d["playlist"]["name"]
        if kind == "album":
            d = requests.get(f"https://music.163.com/api/album/{id_}", headers=h, timeout=5).json()
            return d["album"]["name"]
    except Exception as e:
        log.debug("查询名称失败：%s", e)
    return ""


def song_duration(id_: str) -> int:
    try:
        import requests
        d = requests.get("https://music.163.com/api/song/detail", params={"ids": f"[{id_}]"},
                         headers=_H, timeout=5).json()
        return int(d["songs"][0].get("duration", 0) / 1000)
    except Exception as e:
        log.debug("查询时长失败：%s", e)
        return 0


# ---------- “当前这首在不在新歌单里” ----------
_TRACKS: dict = {}          # (kind, id) -> (取到的时间, [(song_id, 歌名, [歌手])])
_TRACKS_TTL = 1800


def tracks_of(kind: str, id_: str, force: bool = False, progress=None) -> list:
    """歌单 / 专辑 / 单曲里的歌：[(song_id, 歌名, [歌手…], 时长秒)]，缓存半小时。
    progress(done, total)：同步进度（界面上的进度条用）。"""
    key = (kind, str(id_))
    hit = _TRACKS.get(key)
    if hit and not force and time.time() - hit[0] < _TRACKS_TTL:
        return hit[1]
    out = []
    try:
        import requests
        if kind == "playlist":
            d = requests.get("https://music.163.com/api/v6/playlist/detail",
                             params={"id": id_, "n": 1000}, headers=_H, timeout=6).json()
            pl = d.get("playlist") or {}
            names = {t["id"]: t for t in pl.get("tracks") or []}
            ids = [t["id"] for t in pl.get("trackIds") or []] or list(names)
            missing = [i for i in ids if i not in names]
            if progress:
                progress(len(ids) - len(missing), len(ids))
            for i in range(0, len(missing), 100):      # tracks 只带前一部分，剩下的补查
                chunk = missing[i:i + 100]
                dd = requests.get("https://music.163.com/api/song/detail",
                                  params={"ids": json.dumps(chunk)}, headers=_H, timeout=8).json()
                for t in dd.get("songs") or []:
                    names[t["id"]] = t
                if progress:
                    progress(len(ids) - len(missing) + min(len(missing), i + 100), len(ids))
            for i in ids:
                t = names.get(i) or {}
                out.append((str(i), t.get("name", ""), [a.get("name", "") for a in (t.get("ar") or t.get("artists") or [])],
                            int((t.get("dt") or t.get("duration") or 0) / 1000)))
        elif kind == "album":
            d = requests.get(f"https://music.163.com/api/album/{id_}", headers=_H, timeout=6).json()
            for t in (d.get("album") or {}).get("songs") or d.get("songs") or []:
                out.append((str(t["id"]), t.get("name", ""), [a.get("name", "") for a in t.get("artists") or t.get("ar") or []],
                            int((t.get("dt") or t.get("duration") or 0) / 1000)))
        else:
            d = requests.get("https://music.163.com/api/song/detail",
                             params={"ids": f"[{id_}]"}, headers=_H, timeout=6).json()
            for t in d.get("songs") or []:
                out.append((str(t["id"]), t.get("name", ""), [a.get("name", "") for a in t.get("artists") or t.get("ar") or []],
                            int((t.get("dt") or t.get("duration") or 0) / 1000)))
    except Exception as e:
        log.debug("读取歌单曲目失败：%s", e)
        return hit[1] if hit else []
    _TRACKS[key] = (time.time(), out)
    return out


def songs_info(ids: list) -> dict:
    """批量查歌曲信息：{id: (歌名, 歌手, 时长秒)}。"""
    out = {}
    try:
        import requests
        for i in range(0, len(ids), 100):
            chunk = [int(x) for x in ids[i:i + 100] if str(x).isdigit()]
            if not chunk:
                continue
            d = requests.get("https://music.163.com/api/song/detail",
                             params={"ids": json.dumps(chunk)}, headers=_H, timeout=8).json()
            for t in d.get("songs") or []:
                out[str(t["id"])] = (t.get("name", ""),
                                     " / ".join(a.get("name", "") for a in t.get("artists") or t.get("ar") or []),
                                     int((t.get("duration") or t.get("dt") or 0) / 1000))
    except Exception as e:
        log.debug("查询歌曲信息失败：%s", e)
    return out


def _norm(t: str) -> str:
    return "".join(t.lower().split())


def now_playing_title() -> str | None:
    """网易云当前在放的歌（窗口标题“歌名 - 歌手”）。拿不到返回 None。"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        import psutil
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower() == "cloudmusic.exe"}
        if not pids:
            return None
        u = _user32()
        titles = []
        PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
                    if " - " in buf.value:
                        titles.append(buf.value)
            return True
        ctypes.windll.user32.EnumWindows(PROC(cb), 0)
        return titles[0] if titles else None
    except Exception as e:
        log.debug("读取网易云窗口标题失败：%s", e)
        return None


def now_playing_in(kind: str, id_: str, last_song: str | None = None) -> str | None:
    """当前在放的歌如果在 (kind, id_) 里，返回歌名；否则 None。
    last_song：上一次让网易云放的单曲 id（拿不到窗口标题时用它判断）。"""
    tracks = tracks_of(kind, id_)
    if not tracks:
        return None
    title = now_playing_title()
    if title:
        nt = _norm(title)
        for sid, name, artists, *_ in tracks:
            if name and (nt == _norm(f"{name} - {'/'.join(artists)}") or nt.startswith(_norm(name) + "-")):
                return name
        return None
    if last_song:
        for sid, name, *_ in tracks:
            if sid == str(last_song):
                return name or sid
    return None


def orpheus_url(kind: str, id_: str) -> str:
    payload = json.dumps({"type": kind, "id": str(id_), "cmd": "play"}, separators=(",", ":"))
    return "orpheus://" + base64.b64encode(payload.encode()).decode()


PLAYER_PROCS = ("cloudmusic.exe", "neteasemusic")
launched_by_us = None      # None：还没打开过；True：网易云是 Seamstress 打开的；False：本来就开着


def is_running() -> bool:
    try:
        import psutil
        return any((p.info.get("name") or "").lower() in PLAYER_PROCS for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def quit_player() -> None:
    """关掉网易云（只在它是 Seamstress 打开的时候调用）。"""
    try:
        if sys.platform == "darwin":
            subprocess.run(["osascript", "-e", 'tell application "NeteaseMusic" to quit'], timeout=5)
            return
        import psutil
        procs = [p for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower() == "cloudmusic.exe"]
        for p in procs:
            p.terminate()
        psutil.wait_procs(procs, timeout=3)
        log.info("已关闭由 Seamstress 打开的网易云音乐")
    except Exception as e:
        log.debug("关闭网易云失败：%s", e)


import threading as _threading
_PLAY_LOCK = _threading.Lock()


def play(kind: str, id_: str) -> None:
    global launched_by_us
    if launched_by_us is None:
        launched_by_us = not is_running()
    url = orpheus_url(kind, id_)
    log.info("让网易云客户端播放%s %s", TYPE_NAMES.get(kind, kind), id_)
    try:
        if sys.platform == "darwin":
            # -g：在后台打开，不把网易云切到前面
            subprocess.run(["open", "-g", url], timeout=5)
        else:
            # 放到后台线程：启动网易云 / 枚举窗口可能要几百毫秒，不能卡住音频线程
            import threading

            def _bg():
                with _PLAY_LOCK:
                    try:
                        _play_windows_background(url)
                    except Exception as e:
                        log.warning("打开网易云客户端失败（是否已安装？）：%s", e)
            threading.Thread(target=_bg, daemon=True, name="netease-play").start()
    except Exception as e:
        log.warning("打开网易云客户端失败（是否已安装？）：%s", e)


# ---------- Windows：让网易云在后台换歌，不抢游戏的焦点 ----------
_STEALERS = ("cloudmusic.exe", "seamstress.exe")


_U32 = None


def _user32():
    """带正确参数类型的 user32（64 位下窗口句柄不能当 int 传）。"""
    global _U32
    if _U32 is None:
        import ctypes
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        for f in ("SetForegroundWindow", "BringWindowToTop", "IsIconic", "IsWindowVisible"):
            getattr(u, f).argtypes = [wintypes.HWND]
            getattr(u, f).restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u.AttachThreadInput.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        u.EnumWindows.restype = wintypes.BOOL
        _U32 = u
    return _U32


def _window_process_name(hwnd) -> str:
    import ctypes
    from ctypes import wintypes
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        import psutil
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return ""


def _force_foreground(hwnd) -> None:
    """把焦点还给原来的窗口（游戏 / 客户端）。借用当前前台线程的输入队列，绕过系统的抢焦点限制。"""
    import ctypes
    u = _user32()
    k = ctypes.windll.kernel32
    fg = u.GetForegroundWindow()
    fg_thread = u.GetWindowThreadProcessId(fg, None)
    me = k.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and u.AttachThreadInput(me, fg_thread, True))
    try:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)          # SW_RESTORE
        u.SetForegroundWindow(hwnd)
        u.BringWindowToTop(hwnd)
    finally:
        if attached:
            u.AttachThreadInput(me, fg_thread, False)


def _cm_pids() -> set:
    try:
        import psutil
        return {p.pid for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower() == "cloudmusic.exe"}
    except Exception:
        return set()


def _cm_windows(pids: set) -> dict:
    """网易云的所有顶层窗口：{hwnd: (可见, 最小化)}。"""
    import ctypes
    from ctypes import wintypes
    u = _user32()
    out = {}
    if not pids:
        return out
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            out[hwnd] = (bool(u.IsWindowVisible(hwnd)), bool(u.IsIconic(hwnd)))
        return True
    u.EnumWindows(PROC(cb), 0)
    return out


def _play_windows_background(url: str) -> None:
    """让网易云换歌但不出现在前面。

    网易云收到 orpheus:// 链接后会把自己的主窗口显示 / 还原并激活。做法：
    换歌前记下网易云每个窗口的状态，换歌后的几秒内高频检查，
    凡是“本来隐藏 / 最小化、现在冒出来”的窗口立刻按原样收回去（隐藏没有动画，看不到闪），
    焦点被抢了就还给原来的窗口（游戏 / 客户端）。"""
    import ctypes
    import threading
    import time
    u = _user32()
    prev = u.GetForegroundWindow()
    prev_name = _window_process_name(prev) if prev else ""
    pids = _cm_pids()
    before = _cm_windows(pids) if pids else {}
    fresh = not pids                      # 网易云还没开：这次是新启动，等久一点
    # SW_SHOWMINNOACTIVE(7)：如果需要新开网易云，就最小化且不激活地打开
    ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, 7)
    if prev_name == "cloudmusic.exe":
        return                            # 用户正在用网易云，不干预

    def guard():
        deadline = time.monotonic() + (25 if fresh else 8)
        cur_pids = pids
        suppressed = 0
        last_scan = 0.0
        while time.monotonic() < deadline:
            time.sleep(0.01)
            if (not cur_pids or fresh) and time.monotonic() - last_scan > 0.4:
                last_scan = time.monotonic()
                cur_pids = _cm_pids() or cur_pids
            now = _cm_windows(cur_pids)
            for h, (vis, ico) in now.items():
                was = before.get(h)
                if vis and (was is None or not was[0]):
                    u.ShowWindow(h, 0)                     # SW_HIDE：本来不可见的窗口冒出来了，收回托盘
                    suppressed += 1
                elif vis and was and was[1] and not ico:
                    u.ShowWindow(h, 7)                     # SW_SHOWMINNOACTIVE：本来最小化的被还原了
                    suppressed += 1
            fg = u.GetForegroundWindow()
            if prev and fg and fg != prev and fg in now:
                if before.get(fg, (False, False))[0] and not before[fg][1]:
                    # 本来就开着（在游戏后面）的窗口被激活：压到最底层
                    u.SetWindowPos(fg, 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # HWND_BOTTOM, NOSIZE|NOMOVE|NOACTIVATE
                _force_foreground(prev)
                suppressed += 1
        if suppressed:
            log.info("网易云换歌时想弹到前面，已拦下 %d 次（焦点留在%s）", suppressed,
                     "原窗口" if prev else "当前窗口")
    threading.Thread(target=guard, daemon=True, name="netease-guard").start()


_H = {"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
_SEARCH_TYPE = {"song": 1, "album": 10, "playlist": 1000}


def _cover(url: str | None) -> str:
    return (url.replace("http://", "https://") + "?param=96y96") if url else ""


def search(q: str, kind: str = "song", limit: int = 20) -> list[dict]:
    """网易云网页版使用的公开搜索接口（无需登录，非官方，可能变动）。"""
    import requests
    q = (q or "").strip()
    if not q:
        return []
    params = {"s": q, "type": _SEARCH_TYPE.get(kind, 1), "limit": limit, "offset": 0}
    url = "https://music.163.com/api/cloudsearch/pc"
    try:
        d = requests.get(url, params=params, headers=_H, timeout=8).json()
        if not d.get("result"):
            d = requests.post(url, data=params, headers=_H, timeout=8).json()
    except Exception as e:
        log.warning("搜索失败：%s", e)
        raise RuntimeError("搜索失败，请检查网络") from e
    r = d.get("result") or {}
    out: list[dict] = []
    if kind == "song":
        for s in r.get("songs") or []:
            al = s.get("al") or {}
            out.append({"type": "song", "id": str(s["id"]), "name": s.get("name", ""),
                        "artist": " / ".join(a.get("name", "") for a in s.get("ar") or []),
                        "sub": " / ".join(a.get("name", "") for a in s.get("ar") or []) + (f" · {al.get('name')}" if al.get("name") else ""),
                        "cover": _cover(al.get("picUrl")), "vip": s.get("fee") == 1,
                        "duration": int((s.get("dt") or 0) / 1000)})
    else:
        for p in r.get("playlists") or []:
            out.append({"type": "playlist", "id": str(p["id"]), "name": p.get("name", ""),
                        "sub": (p.get('creator') or {}).get('nickname', ''), "count": p.get("trackCount", 0),
                        "cover": _cover(p.get("coverImgUrl")), "vip": False, "duration": 0})
    return out
