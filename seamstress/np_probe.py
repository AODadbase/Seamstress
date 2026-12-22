"""PR D：读「网易云现在在放哪首、放到哪」的守护线程（只在切歌前后的过渡窗口里跑）。

音频线程不能等：media_win.read 自己要 join 最多 0.6 秒，窗口标题要枚举窗口。所以读都放在这里的一个守护线程里做，
音频线程每轮只调 want()（续命 + 选读的快慢）和 latest() / latest_gsmtc()（取最新结果），从不阻塞。

识别顺序：系统媒体控制（GSMTC，media_win：歌名 / 歌手 / 在不在放 / 进度 / 时长）→ 读不到时窗口标题（每 0.5 秒最多一次，
只有「歌名 - 歌手」）→ 都没有时调用方按时间算。

- 线程只有一个：上一个还活着（哪怕卡在一次读里）就不再起新的；media_win 自己也不叠读取线程。
- 没人续命（want）超过 LINGER 秒，线程自己结束：过渡结束后不会一直读。
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

FAST = 0.25          # 过渡中：每 0.25 秒读一次 GSMTC
SLOW = 1.0           # 快到结尾（预计结束前几秒）：每秒读一次，给淡出时间一个新鲜的进度
TITLE_EVERY = 0.5    # GSMTC 读不到时，窗口标题最多每 0.5 秒读一次
LINGER = 1.5         # 这么久没人 want() 就停


@dataclass
class Reading:
    source: str                          # "gsmtc" / "title"
    title: str = ""
    artist: str = ""
    playing: bool | None = None
    position: float | None = None        # 秒（pos_at 那一刻的位置）
    duration: float | None = None
    pos_at: float | None = None          # time.monotonic()
    at: float = 0.0                      # time.monotonic()：开始读的时刻（读数反映的是这一刻或稍后的状态）
    window: str = ""                     # 窗口标题原文（source == "title"）

    def pos_now(self, now: float) -> float | None:
        """推算 now 这一刻的位置（在放才往前走）。"""
        if self.position is None:
            return None
        if self.playing and self.pos_at is not None:
            return self.position + max(0.0, now - self.pos_at)
        return self.position


def _default_media(player: str):
    from . import media_win
    return lambda: media_win.read(player)


def _default_title():
    from . import netease
    return netease.now_playing_title


class NowPlayingProbe:
    def __init__(self, player: str, read_media: Callable | None = None, read_title: Callable | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.player = player
        self._read_media = read_media or _default_media(player)
        self._read_title = read_title or _default_title()
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._until = 0.0
        self._fast = False
        self._last: Reading | None = None
        self._last_gsmtc: Reading | None = None
        self._title_at = -1e9
        self.reads = 0               # 读了几次（GSMTC + 标题，日志 / 测试用）
        self.ok_at = -1e9            # 最近一次读成功的时刻（读数的 at）
        self.threads_started = 0

    # ---------- 音频线程调用（不阻塞） ----------
    def want(self, fast: bool = True, now: float | None = None) -> None:
        """要读：续命 LINGER 秒；线程没在跑就起一个（上一个还活着就不起）。"""
        now = self._clock() if now is None else now
        with self._lock:
            self._until = now + LINGER
            self._fast = fast
            alive = self._thread is not None and self._thread.is_alive()
            if alive:
                return
            t = threading.Thread(target=self._run, daemon=True, name="np-probe")
            self._thread = t
            self.threads_started += 1
        try:
            t.start()
        except Exception as e:
            log.debug("起读取线程失败：%s", e)
            with self._lock:
                self._thread = None

    def latest(self) -> Reading | None:
        return self._last

    def latest_gsmtc(self) -> Reading | None:
        return self._last_gsmtc

    def ok_since(self, t: float) -> bool:
        """t 之后有没有读成功过（GSMTC 有歌名 / 在不在放，或窗口标题）。"""
        return self.ok_at >= t

    # ---------- 读一轮（线程里；测试里也可以直接调） ----------
    def poll_once(self) -> Reading | None:
        now = self._clock()
        st = None
        try:
            st = self._read_media()
        except Exception as e:
            log.debug("读系统媒体控制出错：%s", e)
        self.reads += 1
        r = None
        if st is not None and (getattr(st, "title", "") or getattr(st, "playing", None) is not None):
            r = Reading("gsmtc", title=st.title or "", artist=st.artist or "", playing=st.playing,
                        position=st.position, duration=st.duration,
                        pos_at=getattr(st, "pos_at", None) if st.position is not None else None,
                        at=getattr(st, "at", 0.0) or now)
            self._last_gsmtc = r
        elif now - self._title_at >= TITLE_EVERY:
            self._title_at = now
            t = None
            try:
                t = self._read_title()
            except Exception as e:
                log.debug("读窗口标题出错：%s", e)
            self.reads += 1
            if t:
                r = Reading("title", title=t, window=t, at=now)
        if r is not None:
            self._last = r
            self.ok_at = max(self.ok_at, r.at)
        return r

    def _run(self):
        try:
            while True:
                with self._lock:
                    if self._clock() > self._until:
                        self._thread = None
                        return
                    fast = self._fast
                t0 = self._clock()
                self.poll_once()
                gap = (FAST if fast else SLOW) - (self._clock() - t0)
                if gap > 0:
                    time.sleep(gap)
        except Exception:
            log.debug("读取线程出错", exc_info=True)
            with self._lock:
                self._thread = None
