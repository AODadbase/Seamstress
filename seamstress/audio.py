"""音频控制：
1. 把 LOL 的声音渐变到目标音量（Windows 用音量合成器的程序会话，macOS 用 Core Audio 进程 Tap）；
2. 播放音乐：配置了文件/文件夹就用内置播放器（pygame），否则唤起你自己的播放器；
3. 结束后渐变恢复。

所有音频操作都在这一个线程里执行。
"""
from __future__ import annotations

import logging
import os
import queue
import random
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .beat import BeatTracker
from .config import Config, MomentConfig

log = logging.getLogger(__name__)

AUDIO_EXT = {".mp3", ".ogg", ".wav", ".flac"}
TICK = 0.03
SWITCH_MS = 400
EXTERNAL_UNKNOWN_LENGTH = 90  # 外部播放器无法得知歌曲长度时，duration=0 按 90 秒处理


def make_backend(general: dict):
    if sys.platform == "darwin":
        from .volume_mac import MacBackend
        return MacBackend(general)
    from .volume_win import WinBackend
    return WinBackend(general)


class Ramp:
    def __init__(self, value: float):
        self.value = value
        self.target = value
        self.rate = 1.0

    def set(self, target: float, ms: float):
        self.target = target
        diff = abs(target - self.value)
        self.rate = diff / (ms / 1000) if ms > 0 and diff > 0 else 1e9

    def tick(self, dt: float) -> bool:
        """返回值是否发生了变化。"""
        if self.value == self.target:
            return False
        step = self.rate * dt
        if abs(self.target - self.value) <= step:
            self.value = self.target
        else:
            self.value += step if self.target > self.value else -step
        return True

    @property
    def done(self) -> bool:
        return self.value == self.target


@dataclass
class Playback:
    cfg: MomentConfig
    files: list[str] = field(default_factory=list)
    external: bool = False
    started_external: bool = False
    end_at: float | None = None       # None = 一直播放（状态型）或按曲目结束
    until_track_end: bool = False
    stopping: bool = False
    notify: bool = True
    idx: int = 0
    netease: tuple[str, str] | None = None   # 让网易云客户端播放的歌曲/歌单
    started_at: float = 0.0
    track_end: float | None = None           # 当前这首网易云单曲预计结束的时间（歌单场景用来接下一首）
    label: str = ""


class AudioEngine(threading.Thread):
    def __init__(self, cfg: Config, on_finished: Callable[[str], None]):
        super().__init__(daemon=True, name="audio")
        self.cfg = cfg
        self.on_finished = on_finished
        self.q: queue.Queue = queue.Queue()
        self.duck = Ramp(1.0)       # LOL 音量倍率
        self.music = Ramp(0.0)      # 音乐音量倍率
        self.current: Playback | None = None
        self.pending: Playback | None = None
        self.backend = make_backend(cfg.general)
        self.ext_restore_at: float | None = None
        self._last_scan = 0.0
        self._halt = threading.Event()
        self.mixer_ok = False
        self.tracker = BeatTracker()
        self.library = None                 # 由 App 设置：歌曲库 / 歌单
        self.resume_target = None           # 由 App 设置：事件歌放完后要回到的场景（返回 MomentConfig 或 None）
        self.waiting: tuple | None = None   # (moment, deadline, drop_on_timeout)：等小节开头再切
        self.last_cut_info = ""
        self.level = 0.0

    # ---------- 对外接口（任意线程） ----------
    def play(self, m: MomentConfig, at_cut: bool = False, deadline: float | None = None,
             drop_on_timeout: bool = False):
        """at_cut=True：等到正在放的音乐的小节开头（或停顿处）再切换；
        到 deadline 还没等到：drop_on_timeout 为真就放弃，否则直接切。"""
        self.q.put(("play", (m, at_cut, deadline, drop_on_timeout)))

    def stop_music(self, notify: bool = False):
        self.q.put(("stop", notify))

    def shutdown(self):
        self.q.put(("shutdown", None))

    @property
    def busy(self) -> bool:
        """正在等待切换点或正在交叉淡化。"""
        return bool(self.waiting or self.pending)

    @property
    def started_at(self) -> float:
        c = self.current
        return c.started_at if c and not c.stopping else 0.0

    @property
    def current_id(self) -> str | None:
        c = self.current
        if self.pending:
            return self.pending.cfg.id
        return c.cfg.id if c and not c.stopping else None

    # ---------- 线程主体 ----------
    def run(self):
        self.backend.init()
        try:
            import pygame
            pygame.mixer.init()
            self.mixer_ok = True
        except Exception as e:
            log.warning("内置播放器初始化失败（只能用外部播放器）：%s", e)
        last = time.monotonic()
        while True:
            try:
                while True:
                    cmd, arg = self.q.get_nowait()
                    if cmd == "play":
                        m, at_cut, deadline, drop = arg
                        if at_cut and self.current and not self.current.stopping \
                                and self.cfg.general.get("beat_sync", True) and not self._would_continue(m):
                            self.waiting = (m, deadline or time.monotonic() + 10, drop)
                        else:
                            self.waiting = None
                            self._cmd_play(m)
                    elif cmd == "stop":
                        self.waiting = None
                        self._begin_stop(notify=arg)
                    elif cmd == "shutdown":
                        self._hard_restore()
                        return
            except queue.Empty:
                pass
            now = time.monotonic()
            dt, last = now - last, now
            try:
                self._tick(dt, now)
            except Exception:
                log.exception("音频线程出错")
            time.sleep(TICK)

    # ---------- 播放控制 ----------
    def _continue_song(self, m: MomentConfig) -> str | None:
        """新场景能放的歌里正好有当前这首？返回歌名；否则 None。"""
        cur = self.current
        if not (cur and not cur.stopping and cur.external and cur.netease and self._use_netease()):
            return None
        lib = self.library
        if cur.netease[0] == "song" and lib is not None and cur.netease[1] in lib.scene_tracks(m.id):
            return lib.name(cur.netease[1])
        fb = lib.scene_fallback(m.id) if lib is not None else None
        if fb and tuple(fb) == tuple(cur.netease):
            return cur.label or "当前歌单"
        if fb:
            from . import netease
            last_song = cur.netease[1] if cur.netease[0] == "song" else None
            return netease.now_playing_in(fb[0], fb[1], last_song)
        return None

    def _would_continue(self, m: MomentConfig) -> bool:
        return bool(self._continue_song(m))

    def _use_netease(self) -> bool:
        return str(self.cfg.general.get("player") or "netease") == "netease"

    def _cmd_play(self, m: MomentConfig):
        g = self.cfg.general
        if self.current and not self.current.stopping and self.current.cfg.id == m.id and not self.pending:
            return
        pb = self._make_playback(m)
        self.duck.set(m.game_volume, g["fade_out_ms"])
        same = self._continue_song(m)
        cur = self.current
        if not same and cur and not cur.stopping and cur.external and pb.external \
                and not pb.netease and not cur.netease:
            # 非网易云播放器：放的都是播放器里当前的队列，换场景时没必要先淡出再淡入
            same = cur.label or "播放器当前歌曲"
        if same:
            # 正在放的这首就在新场景能放的歌里：不换歌，接着放
            cur = self.current
            pb.netease, pb.track_end, pb.label = cur.netease, cur.track_end, cur.label
            pb.external, pb.files = True, []
            pb.started_external = cur.started_external
            pb.started_at = time.monotonic()
            if not m.phase:
                pb.end_at = (cur.track_end + 0.5) if cur.track_end else pb.end_at
            self.current, self.pending, self.waiting = pb, None, None
            self.music.set(1.0, g["fade_out_ms"])
            log.info("▶ %s：当前歌曲「%s」也在这个场景里，继续播放", m.name, same)
            return
        if self.current is None:
            self._start(pb)
        else:
            log.info("♪ 淡出切换：%s → %s", self.current.cfg.name, m.name)
            self.pending = pb
            self.music.set(0.0, SWITCH_MS)

    def _make_playback(self, m: MomentConfig) -> Playback:
        pb = Playback(cfg=m)
        path = self.cfg.resolve_path(m.music)
        if path and os.path.isdir(path):
            pb.files = [os.path.join(path, f) for f in os.listdir(path)
                        if os.path.splitext(f)[1].lower() in AUDIO_EXT]
            random.shuffle(pb.files)
        elif path and os.path.isfile(path):
            pb.files = [path]
        elif path:
            log.warning("找不到音乐：%s，改用外部播放器", path)
        if not pb.files or not self.mixer_ok:
            pb.external = True
            if self._use_netease() and self.library is not None:
                sid = self.library.pick(m.id)
                if sid:
                    self._set_song(pb, sid)
                else:
                    fb = self.library.scene_fallback(m.id)
                    if fb:
                        pb.netease = fb
                        pb.label = self.library.scene_label(m.id)[1]
        if not m.phase:
            if m.duration > 0:
                pb.end_at = time.monotonic() + m.duration
            elif pb.external:
                known = (pb.track_end - time.monotonic()) if pb.track_end else 0
                pb.end_at = time.monotonic() + (known + 1 if known > 0 else EXTERNAL_UNKNOWN_LENGTH)
            else:
                pb.until_track_end = True
        return pb

    def _set_song(self, pb: Playback, sid: str):
        pb.netease = ("song", sid)
        pb.label = self.library.name(sid) if self.library is not None else sid
        d = self.library.dur(sid) if self.library is not None else 0
        pb.track_end = (time.monotonic() + d) if d else None

    def _next_song(self, pb: Playback):
        """歌单场景：这首放完了，接着放同一个场景里的下一首（网易云直接切歌，不淡出）。"""
        sid = self.library.pick(pb.cfg.id, avoid=pb.netease[1] if pb.netease else None) if self.library else None
        if not sid:
            pb.track_end = None
            return
        self._set_song(pb, sid)
        from . import netease
        netease.play(*pb.netease)
        log.info("♫ %s：下一首「%s」", pb.cfg.name, pb.label)

    def _start(self, pb: Playback):
        g = self.cfg.general
        prev = self.current
        self.current = pb
        self.pending = None
        pb.started_at = time.monotonic()
        self.tracker.reset()
        if not pb.external:
            if prev and prev.external:
                self._stop_external(prev)
            self._play_file(pb)
        else:
            if prev and not prev.external:
                self._stop_local()
            if prev and prev.external:
                pb.started_external = prev.started_external  # 外部播放器继续放
                if pb.netease and pb.netease != prev.netease:
                    from . import netease
                    netease.play(*pb.netease)
                    pb.started_external = True
            else:
                self._start_external(pb)
        self.music.value = 0.0
        self.music.set(1.0, g["fade_out_ms"])
        src = (f"网易云：{pb.label or pb.netease[1]}" if pb.netease
               else "外部播放器" if pb.external else os.path.basename(pb.files[0]))
        log.info("▶ %s（%s）", pb.cfg.name, src)

    def _play_file(self, pb: Playback):
        import pygame
        f = pb.files[pb.idx % len(pb.files)]
        try:
            pygame.mixer.music.load(f)
            pygame.mixer.music.set_volume(0.0)
            pygame.mixer.music.play()
        except Exception as e:
            log.error("播放失败 %s：%s", f, e)

    def _stop_local(self):
        try:
            import pygame
            pygame.mixer.music.stop()
        except Exception:
            pass

    def _begin_stop(self, notify: bool):
        if not self.current:
            return
        self.pending = None
        self.current.stopping = True
        self.current.notify = notify
        g = self.cfg.general
        self.music.set(0.0, g["fade_in_ms"])
        self.duck.set(1.0, g["fade_in_ms"])
        log.info("■ %s 结束，恢复游戏声音", self.current.cfg.name)

    # ---------- 外部播放器 ----------
    def _start_external(self, pb: Playback):
        playing = self.backend.ext_prepare()
        self.ext_restore_at = None
        if pb.netease:
            from . import netease
            netease.play(*pb.netease)   # 指定歌曲/歌单，客户端会切过去并开始播放
            pb.started_external = True
        elif not playing:
            self.backend.ext_play()
            pb.started_external = True

    def _stop_external(self, pb: Playback):
        if pb.started_external:
            self.backend.ext_pause()
        self.ext_restore_at = time.monotonic() + 0.5

    def _apply_duck(self):
        settled = self.duck.done and self.duck.value >= 1.0
        self.backend.apply_duck(self.duck.value, settled)

    def _hard_restore(self):
        from . import netease
        self._stop_local()
        if netease.launched_by_us and netease.is_running():
            netease.quit_player()          # 网易云是我们打开的：一起关掉
        elif self.current and self.current.external and self.current.started_external:
            self.backend.ext_pause()       # 本来就开着：只暂停
            time.sleep(0.3)
        self.backend.shutdown()

    # ---------- 每帧 ----------
    def _tick(self, dt: float, now: float):
        duck_changed = self.duck.tick(dt)
        music_changed = self.music.tick(dt)
        scan = now - self._last_scan > 1.0
        if duck_changed or scan:
            self._last_scan = now
            self._apply_duck()

        pb = self.current
        # 实时节拍分析：喂入正在播放的音乐的音量
        if pb and not pb.stopping:
            for t, lv in self.backend.music_levels(pb.external, now):
                self.tracker.feed(t, lv)
                self.level = lv
        if self.waiting:
            m, deadline, drop = self.waiting
            cut = self.tracker.is_cut_point(now)
            if not pb or pb.stopping or cut is None or cut:
                self.waiting = None
                self.last_cut_info = ("无法分析节奏，直接切换" if cut is None and pb else
                                      "在小节开头切换" if cut else "")
                if self.last_cut_info:
                    log.info("♪ %s", self.last_cut_info)
                self._cmd_play(m)
            elif now >= deadline:
                self.waiting = None
                if drop:
                    log.info("【%s】%s 秒内没等到合适的切换点，这次不切歌", m.name,
                             self.cfg.general.get("event_max_delay", 10))
                else:
                    self._cmd_play(m)
        if self.ext_restore_at and now >= self.ext_restore_at:
            self.ext_restore_at = None
            if not (pb and pb.external and not pb.stopping):
                self.backend.ext_restore()

        if not pb:
            return
        vol = float(self.cfg.general["music_volume"])
        if pb.external:
            if music_changed or scan:
                self.backend.ext_set_gain(self.music.value)
        else:
            try:
                import pygame
                pygame.mixer.music.set_volume(vol * self.music.value)
                busy = pygame.mixer.music.get_busy()
            except Exception:
                busy = False
            if not busy and not pb.stopping and not self.pending:
                if pb.until_track_end:
                    self._begin_stop(notify=True)
                else:
                    pb.idx += 1
                    self._play_file(pb)

        # 切换到新的节点
        if self.pending and self.music.done and self.music.value == 0.0:
            self._start(self.pending)
            return

        if pb.cfg.phase and pb.netease and pb.netease[0] == "song" and pb.track_end \
                and now >= pb.track_end - 0.3 and not pb.stopping and not self.pending:
            self._next_song(pb)

        if pb.end_at and now >= pb.end_at and not pb.stopping and not self.pending:
            nxt = None
            if not pb.cfg.phase and self.resume_target:
                try:
                    nxt = self.resume_target()
                except Exception:
                    log.exception("resume_target 出错")
            if nxt is not None and nxt.id != pb.cfg.id:
                # 事件歌放完：直接接回当前阶段的音乐（同一首就不动，不同就快速交叉），不再整段淡出再淡入
                log.info("■ %s 结束，回到【%s】", pb.cfg.name, nxt.name)
                pb.end_at = None
                self._cmd_play(nxt)
            else:
                self._begin_stop(notify=True)

        if pb.stopping and self.music.done and self.music.value == 0.0:
            if pb.external:
                self._stop_external(pb)
            else:
                self._stop_local()
            self.current = None
            if pb.notify:
                try:
                    self.on_finished(pb.cfg.id)
                except Exception:
                    log.exception("on_finished 回调出错")
