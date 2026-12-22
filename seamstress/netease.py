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

TYPE_NAMES = {"song": "歌曲", "playlist": "歌单", "album": "专辑"}

# 赛事经典曲目预设（ID 已在网易云核实存在）
PENTAKILL_ALBUMS = ("2891046", "35889032", "178441727")
# 2.0.2 及以前的默认值：还停在这些默认值上的用户自动换成新默认（library.Library._migrate_defaults）
OLD_PRESETS: dict[str, tuple[str, str]] = {
    "lobby": ("playlist", "2472410487"),
    "pentakill": ("song", "2065576853"),
}

PRESETS: dict[str, tuple[str, str, str]] = {
    # moment: (type, id, 显示名)
    # 2.0.3 WS3：大厅 = Arcane S2《Spin The Wheel》（官方原声专辑 265971287 里的条目，核对记录见 gates/WS3.md）
    "lobby":        ("song", "2684869167", "Spin The Wheel"),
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
    "solo_kill":    ("song", "400162853", "Silver Scrapes"),
    "double_kill":  ("song", "1480322977", "Take Over"),
    "triple_kill":  ("song", "506196018", "Legends Never Die"),
    "quadra_kill":  ("song", "1396151812", "Phoenix"),
    # 2.0.3 WS3：五杀 = Pentakill 乐队的三张录音室专辑（Smite and Ignite / II: Grasp of the Undying / III: Lost Chapter）
    "pentakill":    ("albums", ",".join(PENTAKILL_ALBUMS), "Pentakill 乐队专辑"),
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


def _secs(ms) -> float:
    """网易云的时长（毫秒）→ 秒，保留到毫秒（PR D 复审：原来 int(dt/1000) 向下取整，静音过渡的结束时间估计会早最多 1 秒）。
    显示的地方自己取整。"""
    try:
        return round(max(0.0, float(ms or 0)) / 1000, 3)
    except (TypeError, ValueError):
        return 0.0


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
                            _secs(t.get("dt") or t.get("duration"))))
        elif kind == "albums":          # 多张专辑（逗号分隔，按顺序拼起来）：五杀默认的 Pentakill 专辑合集
            for aid in [x for x in str(id_).split(",") if x.strip()]:
                out.extend(tracks_of("album", aid.strip(), force=force))
            if not out:
                raise RuntimeError("no tracks")
        elif kind == "album":
            d = requests.get(f"https://music.163.com/api/album/{id_}", headers=_H, timeout=6).json()
            for t in (d.get("album") or {}).get("songs") or d.get("songs") or []:
                out.append((str(t["id"]), t.get("name", ""), [a.get("name", "") for a in t.get("artists") or t.get("ar") or []],
                            _secs(t.get("dt") or t.get("duration"))))
        else:
            d = requests.get("https://music.163.com/api/song/detail",
                             params={"ids": f"[{id_}]"}, headers=_H, timeout=6).json()
            for t in d.get("songs") or []:
                out.append((str(t["id"]), t.get("name", ""), [a.get("name", "") for a in t.get("artists") or t.get("ar") or []],
                            _secs(t.get("dt") or t.get("duration"))))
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
                                     _secs(t.get("duration") or t.get("dt")))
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


def single(kind: str, id_: str) -> tuple[str, str]:
    """网易云客户端一次只能放一个歌单 / 专辑：多专辑合集（albums）交给客户端时只放第一张。"""
    if kind == "albums":
        return "album", (str(id_).split(",") or [""])[0].strip()
    return kind, str(id_)


def orpheus_url(kind: str, id_: str) -> str:
    kind, id_ = single(kind, id_)
    payload = json.dumps({"type": kind, "id": str(id_), "cmd": "play"}, separators=(",", ":"))
    return "orpheus://" + base64.b64encode(payload.encode()).decode()


PLAYER_PROCS = ("cloudmusic.exe", "neteasemusic")
launched_by_us = None      # None：还没打开过；True：网易云是 Seamstress 打开的；False：本来就开着
exiting = False            # Seamstress 正在退出：不再隐身网易云窗口
commanded = False          # 这次运行里指挥过网易云放歌（退出时不管是不是我们打开的，都必须让它停声）


def _owner_file() -> str:
    from . import config as config_mod
    return os.path.join(config_mod.app_dir(), "netease_owner.json")


def _player_procs():
    import psutil
    return [p for p in psutil.process_iter(["name", "create_time"])
            if (p.info.get("name") or "").lower().startswith("cloudmusic")]


def _save_owner(procs) -> None:
    """记下"这个网易云是 Seamstress 打开的"（进程号 + 启动时间）：更新重启 / 从 Pengu 重新拉起后还认得。procs=None 清掉。"""
    import json
    try:
        if procs:
            with open(_owner_file(), "w", encoding="utf-8") as f:
                json.dump([[p.pid, round(float(p.info.get("create_time") or 0), 3)] for p in procs], f)
        elif os.path.exists(_owner_file()):
            os.remove(_owner_file())
    except Exception as e:
        log.debug("记录网易云归属失败：%s", e)


def load_owner() -> None:
    """启动时：上一个 Seamstress 打开的网易云还在跑（进程号和启动时间都对得上）→ 仍然算我们打开的，退出时一起关。"""
    global launched_by_us
    import json
    try:
        with open(_owner_file(), encoding="utf-8") as f:
            saved = {(int(a), round(float(b), 3)) for a, b in json.load(f)}
    except Exception:
        return
    try:
        alive = {(p.pid, round(float(p.info.get("create_time") or 0), 3)) for p in _player_procs()}
    except Exception:
        return
    if saved & alive:
        launched_by_us = True
        log.info("网易云是上一次 Seamstress 打开的（还在运行）：退出时一起关掉")
    else:
        _save_owner(None)


def is_running() -> bool:
    try:
        import psutil
        return any((p.info.get("name") or "").lower() in PLAYER_PROCS for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def quit_player() -> None:
    """关掉网易云（只在它是 Seamstress 打开的时候调用）。网易云有好几个 cloudmusic.exe 进程，全部结束。"""
    try:
        if sys.platform == "darwin":
            subprocess.run(["osascript", "-e", 'tell application "NeteaseMusic" to quit'], timeout=5)
            return
        forget_cloaked()                    # 马上整个关掉：不去恢复窗口（网易云卡住时那一步会把退出卡死）
        import psutil

        def procs():
            return [p for p in psutil.process_iter(["name"])
                    if (p.info.get("name") or "").lower().startswith("cloudmusic")]
        ps = procs()
        log.info("正在关闭网易云（%d 个进程）…", len(ps))
        for p in ps:
            try:
                p.terminate()
            except Exception as e:
                log.info("结束进程 %s 失败：%s", p.pid, e)
        gone, alive = psutil.wait_procs(ps, timeout=2.5)
        if alive or procs():
            log.info("还有 %d 个网易云进程没退出，用 taskkill 强制结束", len(procs()))
            r = subprocess.run(["taskkill", "/F", "/T", "/IM", "cloudmusic.exe"], capture_output=True, timeout=8,
                               creationflags=0x08000000)   # CREATE_NO_WINDOW
            log.info("taskkill 返回 %s", r.returncode)
            time.sleep(0.5)
        left = procs()
        if left:
            log.warning("网易云还有 %d 个进程没关掉（可能权限不够）", len(left))
        else:
            log.info("已关闭由 Seamstress 打开的网易云音乐")
            _save_owner(None)
    except Exception as e:
        log.warning("关闭网易云失败：%s", e)


import threading as _threading
_PLAY_LOCK = _threading.Lock()


def play(kind: str, id_: str) -> None:
    global launched_by_us, commanded
    commanded = True
    kind, id_ = single(kind, id_)
    running = is_running()
    # Windows 上网易云关掉窗口后常常还留在托盘里（进程还在）：这时它的窗口是 Seamstress 叫出来的，也算我们打开的
    shown = running and (sys.platform != "win32" or _netease_window_visible())
    fresh = not shown
    if fresh and launched_by_us is not True:
        launched_by_us = True          # 网易云现在没开（或只在托盘里）：这次是 Seamstress 把它打开的，退出时一起关
        log.info("网易云%s：由 Seamstress 打开，会最小化，退出时一起关掉", "只在托盘里" if running else "没在运行")
    elif not fresh and launched_by_us is None:
        launched_by_us = False         # 第一次换歌时网易云本来就开着：退出时只暂停
        log.info("网易云本来就开着：退出时只暂停，不关掉它")
    fresh = fresh and launched_by_us is True
    url = orpheus_url(kind, id_)
    log.info("让网易云客户端播放%s %s", TYPE_NAMES.get(kind, kind), id_)
    try:
        if sys.platform == "darwin":
            # -g：在后台打开，不把网易云切到前面；-j：这次是我们新开的网易云，就隐藏着打开
            subprocess.run(["open", "-g", "-j", url] if fresh else ["open", "-g", url], timeout=5)
        else:
            # 放到后台线程：启动网易云 / 枚举窗口可能要几百毫秒，不能卡住音频线程

            def _bg():
                with _PLAY_LOCK:
                    try:
                        _play_windows_background(url, fresh)
                    except Exception as e:
                        log.warning("打开网易云客户端失败（是否已安装？）：%s", e)
                    if launched_by_us is True:
                        try:
                            _save_owner(_player_procs())        # 跨重启记住"是我们打开的"
                        except Exception:
                            pass
            _threading.Thread(target=_bg, daemon=True, name="netease-play").start()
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
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.restype = ctypes.c_int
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


def _netease_windows(include_iconic: bool = False, exe: str = "cloudmusic.exe") -> list:
    """网易云（cloudmusic.exe，或别的播放器 exe）当前可见、有标题的顶层窗口。"""
    import ctypes
    from ctypes import wintypes
    u = _user32()
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    try:
        import psutil
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower() == exe}
    except Exception:
        return []
    found = []

    def cb(hwnd, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(hwnd) and (include_iconic or not u.IsIconic(hwnd)) \
                and u.GetWindowTextLengthW(hwnd) > 0:
            found.append(hwnd)
        return True
    cbf = PROC(cb)
    u.EnumWindows(cbf, 0)
    return found


def _netease_window_visible() -> bool:
    try:
        return bool(_netease_windows(include_iconic=True))
    except Exception:
        return True                     # 判断不了：按“本来就开着”处理，不去关用户的网易云


def _minimize_when_shown(prev) -> None:
    """网易云是 Seamstress 刚打开的：等它的窗口出现就最小化，焦点还给原来的窗口。
    网易云启动时可能先出一个启动画面、再出主窗口，所以最小化后再盯 5 秒，把后出来的窗口也最小化。"""
    import time
    u = _user32()
    start = time.monotonic()
    deadline = start + 25
    done_at = None
    count = 0
    while time.monotonic() < deadline:
        time.sleep(0.15)
        try:
            found = _netease_windows()
        except Exception as e:
            log.info("找网易云窗口失败：%s", e)
            return
        if found:
            for h in found:
                u.ShowWindow(h, 6)            # SW_MINIMIZE
            count += len(found)
            if prev and _window_process_name(prev) not in _STEALERS:
                _force_foreground(prev)
            log.info("网易云是 Seamstress 打开的：已最小化 %d 个窗口（%.1f 秒）", len(found), time.monotonic() - start)
            if done_at is None:
                done_at = time.monotonic()
                deadline = min(deadline, done_at + 5)
    if not count:
        log.info("25 秒内没等到网易云的窗口出现，不再最小化")


# ---------- Windows：把网易云的窗口“隐身”（还在运行、照样出声，但看不见、不抢焦点） ----------
_CLOAKED: dict = {}          # 窗口句柄 -> 原来的扩展样式
_CLOAK_LOCK = _threading.Lock()
_SUPPRESSING = [0]           # 正在拦截的次数（拦截期间网易云抢到前台不算“你想看它”）
_WATCHING = [False]
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x80, 0x40000, 0x08000000


def _cloak_api():
    import ctypes
    from ctypes import wintypes
    u = _user32()
    if not getattr(u, "_cloak_ready", False):
        get = getattr(u, "GetWindowLongPtrW", None) or u.GetWindowLongW
        set_ = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
        get.argtypes = [wintypes.HWND, ctypes.c_int]
        get.restype = ctypes.c_ssize_t
        set_.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_.restype = ctypes.c_ssize_t
        u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
        u.SetLayeredWindowAttributes.restype = wintypes.BOOL
        u.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
        u.IsWindow.argtypes = [wintypes.HWND]
        ctypes.windll.gdi32.CreateRectRgn.restype = wintypes.HANDLE
        u._get_ex, u._set_ex, u._cloak_ready = get, set_, True
    return u


def _cloak_file() -> str:
    from . import config as config_mod
    return os.path.join(config_mod.app_dir(), "cloak.json")


def _save_cloaked() -> None:
    """记下隐身了哪些窗口：Seamstress 万一被强制结束，下次启动时把它们恢复，网易云不会一直看不见。"""
    import json
    try:
        with _CLOAK_LOCK:
            data = {str(k): v for k, v in _CLOAKED.items()}
        if data:
            with open(_cloak_file(), "w", encoding="utf-8") as f:
                json.dump(data, f)
        elif os.path.exists(_cloak_file()):
            os.remove(_cloak_file())
    except Exception:
        pass


def restore_stale_cloak() -> None:
    """启动时：上次 Seamstress 没正常退出、网易云窗口还隐身着，就恢复它们。"""
    import json
    if sys.platform != "win32":
        return
    try:
        with open(_cloak_file(), encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    with _CLOAK_LOCK:
        for k, v in data.items():
            _CLOAKED.setdefault(int(k), int(v))
    uncloak_all("上次没正常退出")


def _cloak(hwnd) -> None:
    """让这个窗口完全看不见：透明度 0、窗口区域为空、不在任务栏、不接受激活。进程照常运行、照常放歌。"""
    import ctypes
    if exiting:
        return
    try:
        u = _cloak_api()
        key = int(hwnd)
        ex = int(u._get_ex(hwnd, GWL_EXSTYLE))
        with _CLOAK_LOCK:                    # 锁里只动字典：改别的进程的窗口会同步等它的界面线程，网易云一卡，拿着锁的人就跟着卡
            new = key not in _CLOAKED
            if new:
                _CLOAKED[key] = ex
        if new:
            u._set_ex(hwnd, GWL_EXSTYLE, (ex | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW)
            _save_cloaked()
        u.SetLayeredWindowAttributes(hwnd, 0, 0, 2)                      # LWA_ALPHA = 0
        u.SetWindowRgn(hwnd, ctypes.windll.gdi32.CreateRectRgn(0, 0, 0, 0), False)
    except Exception as e:
        log.debug("隐身网易云窗口失败：%s", e)
    _start_cloak_watch()


def forget_cloaked() -> None:
    """只清掉隐身记录、不碰窗口（马上要把网易云整个关掉时用：没必要、也不该去等它的窗口）。"""
    with _CLOAK_LOCK:
        _CLOAKED.clear()
    _save_cloaked()


def uncloak_all(reason: str = "", timeout: float | None = None) -> bool:
    """把隐身的窗口恢复原样（你自己点开网易云 / 退出 Seamstress 时）。

    timeout：最多等这么久（退出时用）。恢复窗口要同步等网易云的界面线程，网易云卡住时会一直等；
    超时就不等了（放在后台线程里继续），返回 False。"""
    if sys.platform != "win32":
        return True
    if timeout is None:
        _uncloak_now(reason)
        return True
    t = _threading.Thread(target=_uncloak_now, args=(reason,), daemon=True, name="uncloak")
    t.start()
    t.join(timeout)
    if t.is_alive():
        log.warning("恢复网易云窗口超过 %.1f 秒没完成（网易云可能没响应），先不等了", timeout)
        return False
    return True


def _uncloak_now(reason: str = "") -> None:
    with _CLOAK_LOCK:
        items = list(_CLOAKED.items())
        _CLOAKED.clear()
    _save_cloaked()
    if not items:
        return
    try:
        u = _cloak_api()
        for h, ex in items:
            if not u.IsWindow(h):
                continue
            u.SetWindowRgn(h, None, True)
            if ex & WS_EX_LAYERED:
                u.SetLayeredWindowAttributes(h, 0, 255, 2)
            u._set_ex(h, GWL_EXSTYLE, ex)
            # 刷新边框，不移动、不激活；SWP_ASYNCWINDOWPOS：只投递不等待，网易云界面线程忙也不会把我们卡住
            u.SetWindowPos(h, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020 | 0x4000)
        log.info("网易云窗口恢复可见（%s）", reason or "恢复")
    except Exception as e:
        log.debug("恢复网易云窗口失败：%s", e)


def _start_cloak_watch() -> None:
    """你自己去点开网易云（托盘图标 / 任务栏）时，它会停在前台：停够 1.5 秒（且不是 Seamstress 换歌那几秒）就恢复可见。"""
    import time
    if _WATCHING[0]:
        return
    _WATCHING[0] = True

    def game_running() -> bool:
        try:
            import psutil
            return any((p.info.get("name") or "").lower() == "league of legends.exe" for p in psutil.process_iter(["name"]))
        except Exception:
            return True

    def run():
        hits = 0
        no_game = 0
        n = 0
        try:
            while True:
                time.sleep(0.5)
                n += 1
                with _CLOAK_LOCK:
                    any_cloaked = bool(_CLOAKED)
                if not any_cloaked:
                    hits = no_game = 0
                    continue
                if n % 10 == 0:
                    # 对局结束（游戏进程没了）10 秒后：网易云窗口恢复正常，你随时能打开
                    no_game = 0 if game_running() else no_game + 1
                    if no_game >= 2 and not _SUPPRESSING[0]:
                        uncloak_all("对局结束")
                        no_game = 0
                        continue
                if _SUPPRESSING[0]:
                    hits = 0
                    continue
                fg = _user32().GetForegroundWindow()
                if fg and _window_process_name(fg).startswith("cloudmusic"):
                    hits += 1
                    if hits >= 3:
                        uncloak_all("你点开了网易云")
                        hits = 0
                else:
                    hits = 0
        finally:
            _WATCHING[0] = False
    _threading.Thread(target=run, daemon=True, name="netease-cloak").start()


def _all_top_windows(prefix: str = "cloudmusic") -> list:
    """这个程序所有的顶层窗口（包括隐藏的）。"""
    import ctypes
    from ctypes import wintypes
    u = _user32()
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    try:
        import psutil
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower().startswith(prefix)}
    except Exception:
        return []
    found = []

    def cb(hwnd, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            found.append(hwnd)
        return True
    u.EnumWindows(PROC(cb), 0)
    return found


def _lock_foreground(lock: bool) -> bool:
    """借游戏的输入队列锁住前台：锁住期间别的程序（网易云）调用 SetForegroundWindow 会失败，抢不走焦点。
    你自己按 Alt / 点鼠标会自动解锁，不影响正常切换。"""
    import ctypes
    try:
        u = _user32()
        k = ctypes.windll.kernel32
        fg = u.GetForegroundWindow()
        fg_thread = u.GetWindowThreadProcessId(fg, None) if fg else 0
        me = k.GetCurrentThreadId()
        attached = bool(fg_thread and fg_thread != me and u.AttachThreadInput(me, fg_thread, True))
        try:
            return bool(u.LockSetForegroundWindow(1 if lock else 2))
        finally:
            if attached:
                u.AttachThreadInput(me, fg_thread, False)
    except Exception:
        return False



def _play_windows_background(url: str, fresh: bool = False) -> None:
    """让网易云换歌，但它的窗口完全不出现、也不抢焦点（照样出声，会员 / 版权歌也能放）。

    你不在看网易云 / Seamstress 时（比如在游戏里）：
    1. 先把网易云现有的窗口全部“隐身”（看不见、不在任务栏、不接受激活），
    2. 锁住前台，让网易云抢不走焦点，
    3. 再发换歌链接；接下来几秒里新冒出来的网易云窗口一创建就隐身，万一抢到前台就立刻还给游戏。
    你自己点开网易云时窗口会恢复可见。"""
    import ctypes
    u = _user32()
    prev = u.GetForegroundWindow()
    prev_name = _window_process_name(prev) if prev else ""
    if not prev or prev_name in _STEALERS:
        ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, 7)
        if fresh:
            _threading.Thread(target=_minimize_when_shown, args=(prev,), daemon=True, name="netease-min").start()
        return
    _SUPPRESSING[0] += 1
    try:
        for h in _all_top_windows():
            _cloak(h)
        locked = _lock_foreground(True)
        # SW_SHOWMINNOACTIVE(7)：如果需要新开网易云，就最小化且不激活地打开
        ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, 7)
    except Exception:
        _SUPPRESSING[0] -= 1
        raise
    _threading.Thread(target=_suppress_windows, args=(prev, prev_name),
                     kwargs={"secs": FRESH_SUPPRESS_SECS if fresh else SUPPRESS_SECS, "cloak": True, "locked": locked,
                             "counted": True},
                     daemon=True, name="netease-suppress").start()


SUPPRESS_SECS = 6
FRESH_SUPPRESS_SECS = 25      # 新开网易云：启动画面、主窗口可能要十几秒才陆续出来


def play_uri_quietly(url: str, exe: str) -> None:
    """Windows：让别的播放器（比如 Spotify）打开一个链接并播放，同样不让它的窗口跳出来、不抢游戏焦点。"""
    import ctypes
    u = _user32()
    prev = u.GetForegroundWindow()
    prev_name = _window_process_name(prev) if prev else ""
    try:
        shown = bool(_netease_windows(exe=exe))
    except Exception:
        shown = True
    ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, 7)
    if prev and not shown and prev_name not in (exe, "seamstress.exe"):
        _threading.Thread(target=_suppress_windows, args=(prev, prev_name, exe.rsplit(".", 1)[0]),
                         daemon=True, name="player-suppress").start()


def _suppress_windows(prev, prev_name: str, prefix: str = "cloudmusic", hide: bool = True,
                      secs: float | None = None, cloak: bool = False, locked: bool = False,
                      counted: bool = False) -> None:
    """Seamstress 刚让网易云换歌、而网易云原本没有开着窗口：接下来几秒里，网易云的窗口一要显示 / 抢前台，
    就立刻藏起来（SW_HIDE，回到托盘），并把焦点还给原来的窗口。
    用系统的窗口事件钩子，在窗口刚显示的那一刻就处理，尽量不让它画出来。只管这几秒，之后你自己打开网易云不受影响。"""
    import ctypes
    import time
    from ctypes import wintypes
    u = _user32()
    EVENT_SYSTEM_FOREGROUND, EVENT_OBJECT_CREATE, EVENT_OBJECT_SHOW = 0x0003, 0x8000, 0x8002
    WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS = 0x0000, 0x0002
    OBJID_WINDOW = 0
    Proc = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG, wintypes.LONG,
                              wintypes.DWORD, wintypes.DWORD)
    count = [0]

    u.GetAncestor.restype = wintypes.HWND
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]

    def handle(hwnd):
        # 只管网易云的顶层窗口（子窗口藏了会把它的界面弄坏）
        if not hwnd or u.GetAncestor(hwnd, 2) != hwnd or not _window_process_name(hwnd).startswith(prefix):
            return
        if cloak:
            _cloak(hwnd)                            # 看不见、不接受激活
        if hide:
            u.ShowWindow(hwnd, 0)                   # SW_HIDE：藏回托盘
        else:
            # 你自己开着的窗口：不藏，放到最底下且不激活（SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE）
            u.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x0013)
        if prev and u.GetForegroundWindow() != prev:
            _force_foreground(prev)
        count[0] += 1

    def cb(hook, event, hwnd, id_obj, id_child, thread, ms):
        try:
            if event == EVENT_OBJECT_CREATE:
                # 窗口刚创建、还没显示：先隐身，显示出来也看不见
                if cloak and id_obj == OBJID_WINDOW and id_child == 0 and hwnd and u.GetAncestor(hwnd, 2) == hwnd \
                        and _window_process_name(hwnd).startswith(prefix):
                    _cloak(hwnd)
            elif hide and id_obj == OBJID_WINDOW and id_child == 0 and u.IsWindowVisible(hwnd) \
                    and u.GetWindowTextLengthW(hwnd) > 0:
                handle(hwnd)
            elif event == EVENT_SYSTEM_FOREGROUND:
                handle(hwnd)
        except Exception:
            pass
    proc = Proc(cb)
    u.SetWinEventHook.restype = wintypes.HANDLE
    u.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, Proc, wintypes.DWORD,
                                  wintypes.DWORD, wintypes.DWORD]
    hooks = [u.SetWinEventHook(ev, ev, None, proc, 0, 0, WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
             for ev in (EVENT_SYSTEM_FOREGROUND, EVENT_OBJECT_SHOW) + ((EVENT_OBJECT_CREATE,) if cloak else ())]
    msg = wintypes.MSG()
    end = time.monotonic() + (secs or SUPPRESS_SECS)
    try:
        while time.monotonic() < end:
            # 钩子的回调靠消息循环送进来；顺便每 20 毫秒兜底查一次前台
            while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
            fg = u.GetForegroundWindow()
            if fg and fg != prev:
                handle(fg)
            time.sleep(0.02)
    finally:
        for h in hooks:
            if h:
                u.UnhookWinEvent(h)
        if locked:
            _lock_foreground(False)
        if counted:
            _SUPPRESSING[0] = max(0, _SUPPRESSING[0] - 1)
    if count[0]:
        log.info("%s 换歌时想弹出窗口：已%s %d 次，焦点留在%s", prefix, "藏回托盘" if hide else "放回后面", count[0],
                 "游戏" if "league of legends" in prev_name else (prev_name or "原来的窗口"))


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
                        "duration": _secs(s.get("dt"))})
    else:
        for p in r.get("playlists") or []:
            out.append({"type": "playlist", "id": str(p["id"]), "name": p.get("name", ""),
                        "sub": (p.get('creator') or {}).get('nickname', ''), "count": p.get("trackCount", 0),
                        "cover": _cover(p.get("coverImgUrl")), "vip": False, "duration": 0})
    return out
