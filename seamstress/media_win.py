"""Windows 媒体控制（GlobalSystemMediaTransportControls，GSMTC）：读外部播放器（网易云等）在系统媒体控件里的状态。

用处（2.4.1）：
- PR B：播放器音量调得很小（< 5%）时，音量表读不出它在不在放 → 按暂停 / 继续前先问这里，不再临时把音量抬起来出声。
- PR D：切歌时看它真正在放哪首、放到哪（比窗口标题准）。

可选依赖 winrt-runtime / winrt-Windows.Media.Control / winrt-Windows.Foundation / winrt-Windows.Foundation.Collections
（requirements.txt，只在 Windows 装）。没装、不是 Windows、系统里找不到这个播放器的会话、读超时 → 一律返回 None，调用方退回原来的办法。

超时（第六轮审查阻断）：pywinrt ≥ 3.2 里取消一个正在 await 的 WinRT 操作，会先 cancel() 再继续等它真正结束，
asyncio.wait_for 又会等里面的协程收尾——所以 wait_for 给不了真正的上限。现在每次读都放在一个守护线程里跑，
调用方只 join(TIMEOUT)：没读完就返回 None，那个线程自己卡着（守护线程，不挡退出）；它没结束之前不再起新的线程。
"""
from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)

TIMEOUT = 0.6               # 单次读取最多等这么久（在音频线程 / 退出兜底里调用，不能卡住）


@dataclass
class MediaState:
    title: str = ""
    artist: str = ""
    playing: bool | None = None          # True 在放 / False 暂停或停止 / None 读不到
    position: float | None = None        # 秒（播放器上次报告时的位置）
    duration: float | None = None
    at: float = 0.0                      # time.monotonic()：读到这份状态的时间


_warned = False
_lock = threading.Lock()
_busy = False                            # 有一个读取线程还没结束（可能卡在 WinRT 里）：不再起新的
_seen_aumids: set[str] = set()           # 日志里记过的会话 AUMID（每个只记一次：真机上核对网易云的 AUMID）
_stuck_noted = False                     # 「读取卡住」已经记过一次（读成功一次后清掉，下次再卡住再记）
STUCK_MSG = "媒体控制读取卡住，暂时按记的状态判断"


def _note_stuck() -> None:
    global _stuck_noted
    if not _stuck_noted:
        _stuck_noted = True
        log.info(STUCK_MSG)


def _app_match(aumid: str, player: str) -> bool:
    a, p = (aumid or "").lower(), (player or "").lower()
    stem = p[:-4] if p.endswith(".exe") else p
    return bool(stem) and stem in a


def _note_aumid(aumid: str) -> None:
    if aumid not in _seen_aumids:
        _seen_aumids.add(aumid)
        log.info("系统媒体控制里的会话：%s", aumid or "（空）")      # INFO：应用的日志文件只记 INFO 以上（真机上核对网易云的 AUMID）


async def _read(player: str, props: bool = True) -> MediaState | None:
    """props=False：只读播放状态（快路径，不取曲目信息 / 进度条，判断在不在放用）。"""
    from winrt.windows.media.control import (  # type: ignore
        GlobalSystemMediaTransportControlsSessionManager as Manager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
    )
    mgr = await Manager.request_async()
    for s in mgr.get_sessions():
        aumid = getattr(s, "source_app_user_model_id", "") or ""
        _note_aumid(aumid)
        if not _app_match(aumid, player):
            continue
        st = MediaState(at=time.monotonic())
        try:
            info = s.get_playback_info()
            code = info.playback_status
            st.playing = True if code == Status.PLAYING else False if code in (Status.PAUSED, Status.STOPPED) else None
        except Exception:
            pass
        if not props:
            return st
        try:
            p = await s.try_get_media_properties_async()
            st.title, st.artist = p.title or "", p.artist or ""
        except Exception:
            pass
        try:
            tl = s.get_timeline_properties()
            st.position = tl.position.total_seconds() if hasattr(tl.position, "total_seconds") else None
            st.duration = tl.end_time.total_seconds() if hasattr(tl.end_time, "total_seconds") else None
        except Exception:
            pass
        return st
    return None


def _worker(player: str, props: bool, box: dict) -> None:
    global _busy
    rt = None
    try:
        try:
            import winrt.runtime as rt        # type: ignore  # 新线程：自己进 MTA（不碰 comtypes）
            rt.init_apartment(rt.MTA)
        except Exception:
            rt = None                         # 没装（下面 _read 会报 ImportError）/ 已经初始化过：照常往下读

        async def _main():
            return await _read(player, props)
        box["v"] = asyncio.run(_main())
    except BaseException as e:               # noqa: BLE001  线程里的异常交给调用方判断
        box["e"] = e
    finally:
        if rt is not None:
            try:
                rt.uninit_apartment()
            except Exception:
                pass
        with _lock:
            _busy = False


def read(player: str, props: bool = True) -> MediaState | None:
    """读一次，最多等 TIMEOUT 秒。拿不到返回 None（不抛异常）。"""
    global _busy, _warned, _stuck_noted
    if sys.platform != "win32":
        return None
    with _lock:
        if _busy:
            log.debug("上一次读系统媒体控制还没结束，这次不读")
            _note_stuck()
            return None
        _busy = True
    box: dict = {}
    t = threading.Thread(target=_worker, args=(player, props, box), daemon=True, name="media-win")
    try:
        t.start()
    except Exception as e:
        with _lock:
            _busy = False
        log.debug("读系统媒体控制失败：%s", e)
        return None
    t.join(TIMEOUT)
    if t.is_alive():
        log.debug("读系统媒体控制超过 %.1f 秒，不等了", TIMEOUT)
        _note_stuck()
        return None
    _stuck_noted = False                     # 这次在时限内读完了：恢复了
    e = box.get("e")
    if isinstance(e, ImportError):
        if not _warned:
            _warned = True
            log.info("系统媒体控制组件不可用（%s）：用音量表 / 窗口标题判断播放器状态", e)
        return None
    if e is not None:
        log.debug("读系统媒体控制失败：%s", e)
        return None
    return box.get("v")


def playing(player: str) -> bool | None:
    """播放器在不在放（快路径：不取曲目信息和进度）。读不到 None。"""
    st = read(player, props=False)
    return st.playing if st else None


def prewarm() -> None:
    """程序一启动就在守护线程里调（第八轮审查 2）：先把 winrt 投影包导入好、读一次系统媒体控制，
    之后音频线程启动还原 / 暂停前判断时不会因为第一次导入、第一次连 GSMTC 慢而超时（读成 None）。没装 winrt / 不是 Windows：什么也不做。"""
    if sys.platform != "win32":
        return
    try:
        import winrt.windows.media.control  # type: ignore  # noqa: F401
    except Exception:
        return
    try:
        read("", props=False)
    except Exception:
        pass
