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
NETEASE_LOAD_SECS = 1.5      # 网易云收到链接到真正出声大约要这么久
SILENCE_SKIP_SECS = 8        # 网易云这么久没出声：这首多半放不了（地区版权 / 会员），换一首
EXT_COLD_SECS = 30.0         # 播放器音量 < 100%、网易云的音频会话迟迟没出现（冷启动慢）：最多补设这么久
EXT_COLD_EVERY = 0.05        # 补设的间隔（音量 0 的前 5 秒每轮都补）
EXT_COLD_EVERY_MAC = 0.25    # Mac 的补设间隔（第八轮审查 3）：补设 = 找一遍进程、网易云在就起一次 lolduck，不每轮都做
EXTERNAL_UNKNOWN_LENGTH = 90
SFX_DUCK = 0.3               # 放音效时，正在放的 BGM 压到这么大
SFX_DUCK_MS = 250
SFX_RESTORE_MS = 800  # 外部播放器无法得知歌曲长度时，duration=0 按 90 秒处理

# PR D：网易云切歌 / 单曲循环的静音过渡（防网易云在我们发下一首之前插放它自己队列里的歌，见 _xf_tick）
XF_OUT_MS = 500              # 淡到 0 用 0.5 秒（PM 要求 3：有进度时淡出不早于真正结束前 0.6 秒 = 0.5 秒淡出 + 0.1 秒余量）
XF_IN_MS = 150               # 确认放的是要的那首后 150 毫秒淡回来
XF_CAP = 4.0                 # 静音最多这么久：到了无论如何淡回来（记一行「加载超时」）
XF_MARGIN_POS = 0.1          # 有系统媒体控制的进度时：真正结束前 0.1 秒增益已经是 0（淡出从结束前 0.6 秒开始）
XF_MARGIN_EST = 0.5          # 只靠估计（时间 / Windows 的出声时刻）时多留 0.5 秒
XF_MARGIN_ONSET_PRE = 0.5   # Mac：音量表读 tap 增益之前的值，出声时刻 + 精确时长（毫秒）。第二轮复审 3：歌开头有安静段时出声时刻会晚，0.15 → 0.5 秒
XF_POS_AGREE = 0.5           # 进度读数要两次对得上（推出来的开始时刻相差 ≤ 0.5 秒、位置真的往前走了）才信
XF_POS_CLAMP = 0.5           # 按进度算的结束最多比 track_end 晚 0.5 秒（timeline 不更新 / 乱跳时不会一直不淡出）
XF_PROBE_LEAD = 8.0          # 按时间估计的结束前 8 秒开始读系统媒体控制（每秒一次），给淡出时间一个新鲜的进度
XF_LEAVE_FORCE = 1.2         # 单曲循环：静音后这么久还没看到网易云离开这首，就强制重发
XF_LEAVE_SURE = 1.0          # 复审 3：单曲循环过了（可信的）结束时间这么久 → 旧的那遍一定放完了（只有窗口标题时据此确认）
XF_MQ_SHOTS = (0.35, 0.65, 0.95)   # 复审 1：单曲循环刚恢复、听到没声（旧的那遍现在才放完）后这几个时刻补发
XF_FADE_WATCH = 8.0          # 单曲循环没按进度确认就恢复后，这么久里听到没声就补发
XF_WATCH = 8.0               # 复审 3：平时发出去的歌，最多读这么久识别看它什么时候开始放
XF_ANCHOR_OK = 1.0           # 复审 3：窗口标题夹出来的开始时刻误差 ≤ 1 秒才拿来估计结束（否则按时间）
XF_LEAVE_SURE_TIME = 3.3     # 同上，结束时间只靠时间估计（早了最多一个加载时间 ≈ 3 秒 + 网易云离开前的 0.3 秒）
XF_LEAVE_AFTER_POS = 0.35    # 单曲循环、结束时间来自系统媒体控制的进度：结束后这么久（网易云 0–0.3 秒内会离开这首）也强制重发
XF_TIME_CONFIRM = 3.0        # 读不到网易云在放什么（Mac / Windows 读不到）：发送后这么久按时间当作已经换好
XF_LOOP_RESEND = 0.3         # 只靠时间的单曲循环：估计结束后 0.3 秒第一次重发
XF_LOOP_TRAIN = (0.6, 2.4, 0.3)   # 第一轮复审 1(b)：之后静音中从估计结束后 0.6 秒到 2.4 秒每 0.3 秒再发一次（还在放 / 已在加载这首时网易云忽略）
XF_RELOOP_AFTER = 1.0        # 第一轮复审 1(a)：只靠时间确认的单曲循环，恢复音量后 1 秒再补发一次（已经在放这首时网易云忽略）
XF_ONSET_QUIET = 0.1         # 没声要持续这么久，之后的有声才算出声（歌里一下的停顿不算）
XF_ONSET_WIN = 3.5           # 发送后这么久之内「先没声、再有声」才算这次发送的出声时刻（加载最多约 3 秒）
XF_HOLD_EVERY = 0.1          # 静音期间每 0.1 秒补设一次增益（中途新冒出来的会话也压住）
XF_ONSET_CUT = 1.0           # 第二轮复审 1(b)：发送后这么久之内开始没声（网易云真的切过去了）才认后面的出声；更晚才开始的没声 = 歌里的安静段，不算
XF_ONSET_INTRO = 1.0         # 第二轮复审 3：出声前的没声从发送后不久开始 → 这首最晚在「没声开始 + 1 秒」就开始了（歌开头有一段安静时出声时刻会晚）
XF_RESUME_GRACE = 0.5        # 第二轮复审 2：继续后这么久里的音量表不看（暂停期间 tap 攒下的没声 / 网易云继续时从没声淡入）
XF_MQ_LATE = 0.5             # 第二轮复审 1(a)：恢复后的没声监视最晚到「旧的那遍一定放完了」再加这么久
XF_MQ_LATE_POST = 1.5         # 同上，Windows（增益之后的音量表、多半只有窗口标题）：多留 1.5 秒（fuzz 实测 0.5 秒时只有窗口标题的单曲循环变差）
XF_RAW_LATER = 1.0           # 第二轮复审 1：恢复后按时间补发的同一首之后听到的出声，最多把这首的开始时刻往后挪 1 秒（往前不限）
XF_RS_CHECK = 4.0            # 第二轮复审 5：在放中的这首补发后这么久里看系统媒体控制的进度是不是被重放打回了开头
# 第二轮复审 9：Mac 换歌（被接受的那次发送）后听到「有声 → 没声 → 有声」就马上恢复音量，不等发送后 3 秒。
# 只在网易云换歌加载时先断声才安全（不断声时旧的那首放完的没声 + 别的歌开始出声看起来一样）：George 在 Mac 上确认之前关着
XF_MAC_ONSET_UNMUTE = False
XF_STATES = ("fading", "wait_leave", "confirm")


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
    last_sound: float = 0.0                  # 最近一次听到网易云出声的时间（检测放不了的歌）
    skips: int = 0
    remote: bool = False                     # 组队同步：跟着领队放的（不自己换下一首）
    song: str | None = None                  # 歌曲库里的歌（网易云 ID / local:xxx / sp:xxx / am:xxx）
    item: str | None = None                  # 让别的播放器（Spotify / Apple Music）放的这一首
    loading: str | None = None               # 后台播放：正在下载这首网易云的歌
    client: bool = False                     # 场景里没有能后台放的歌：这次允许用网易云客户端（窗口会被藏起来）
    loading_since: float = 0.0
    guard_at: float = 0.0                    # 塔罗单曲循环：下次检查网易云是不是自己跳到别的歌的时间
    reloop_at: float = 0.0                   # 单曲循环（macOS 读不到网易云窗口标题）：放完后再补发一次同一首的时间
    guard_miss: int = 0                      # 单曲循环：连续几次拉回后标题仍对不上（曲名和窗口标题写法不同）→ 不再拉回
    sent_at: float = 0.0                     # PR D：最近一次把这首发给网易云的时间（比这早的识别读数不算）
    onset: float | None = None               # PR D：听到这首开始出声的时刻（估计结束时间用；只在音量表可信时记）
    onset_ok: bool = False
    onset_quiet: float = 0.0                 # 发送后开始没声的时刻（0 = 还没）
    onset_from: float = 0.0                  # PR D 复审：最近一次发送（含静音中的补发）的时刻：之后 XF_ONSET_WIN 秒内「先没声再有声」= 出声时刻
    anchor_err: float | None = None          # 复审 3：track_end 的开始时刻最多早了多少（None = 发送时刻，早一个加载时间）
    onset_armed: bool = False                # 这次发送还没看到出声（一次发送只认一次出声，歌开头的安静段不会把出声时刻往后拖）
    onset_q: float = 0.0                     # 第二轮复审 3：记下出声时刻的那段没声从什么时候开始
    onset_heard: bool = False                # 第二轮复审 9：这次发送之后、没声之前听到过声音（= 网易云在放的东西被切断了）
    onset_cut: bool = False                  # 记下的出声时刻之前听到过「有声 → 没声」
    onset_send: float = 0.0                  # 记下的出声时刻属于哪次发送
    onset_raw: bool = False                  # 这次是按时间补发的同一首（_onset_arm raw=True）
    onset_was_raw: bool = False              # 记下的出声时刻属于按时间补发的那种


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
        self.bad_songs: set[str] = set()    # 这次运行中发现放不了的歌
        self.levels_ok = False              # 能读到播放器的音量表（读不到就不做“没声音”检测）
        self.resume_target = None           # 由 App 设置：事件歌放完后要回到的场景（返回 MomentConfig 或 None）
        self.handoff_target = None          # 由 App 设置：阶段歌一首放完时要不要换场景（参数：当前场景 id；返回 MomentConfig 或 None）
        self.waiting: tuple | None = None   # (moment, deadline, drop_on_timeout)：等小节开头再切
        self.last_cut_info = ""
        self.level = 0.0
        self.party = None                   # 由 App 设置：组队同步（领队换歌时通知它）
        self.sfx_duck = Ramp(1.0)           # 放音效时压低 BGM 的倍率
        self.sfx_chan = None
        self.sfx_label = ""
        self.stream = None                  # 由 App 设置：后台播放网易云的歌（Streamer）
        self.prefetched: dict[str, str] = {}   # 场景 -> 提前下载好的下一首
        self.paused_at: float | None = None    # 用户按了“停止”（暂停）：这首停在原处，按“继续”从这里接着放
        self._jump_gen = 0                     # 2.4.1 播放列表：连点几行只放最后点的那首（排队里更早的 jump 作废）
        self._jump_lock = threading.Lock()
        self._ext_vol_applied = 1.0            # 2.4.1：上次用到的播放器音量（变了就立刻重设一次增益）
        self._ext_retry_at = self._ext_retry_until = 0.0   # 开播后前几秒补设增益（网易云的音频会话出声后才有）
        self._ext_cold_until = 0.0             # 第七轮审查 3：音量 < 100% 时，网易云的会话一直没出现（冷启动慢）就一直补设，最多到这个时间
        # PR D：切歌 / 单曲循环的静音过渡（_xf_tick）。增益 = music × sfx_duck × 播放器音量 × xf
        self.xf = Ramp(1.0)
        self._probe = None                     # np_probe.NowPlayingProbe（Windows 才有；False = 不用，测试注入假的）
        self._xf_since = 0.0                   # 这首开始读识别的时间（之后有没有读成功过 = 能不能靠识别确认）
        self._xf_since_key = None
        self._xf_force = self._xf_release = self._xf_dirty = False
        self._xf_hold_at = 0.0
        self._xf_retargeted = False
        self._xf_exp = None                    # 场景 → (曲目, 每首拆好的歌名)：判断同场景有没有同名歌用的缓存
        self._np_memo = None                   # 上一次 _np_match 的结果（同一个读数不重复比）
        self._mq_until = 0.0                   # 复审 1：Mac 只靠时间的单曲循环恢复后这段时间里，听到没声（旧的那遍其实现在才放完）就补发
        self._mq_since = 0.0
        self._mq_shots: list[float] = []
        self._mq_at = 0.0                      # 恢复后听到没声（补发的起因）的时刻
        self._mq_sid = None                    # 第二轮复审 6：恢复后的补发（_mq_* / reloop_at）是给哪首歌的（换了别的歌就作废）
        self._meter_sound = False              # 最近一个音量表采样有声（第二轮复审 9：发送那一刻网易云在出声）
        self._meter_from = 0.0                 # 第二轮复审 2：比这早的音量表采样不看（继续之后：暂停期间攒下的 / 网易云从没声淡入）
        self._rs_check = None                  # 第二轮复审 5：[歌, 补发时刻, 补发前推出来的开始时刻, 时长]：看这次补发有没有把在放的这首打回开头
        self._no_resend = False                # 看到过补发把在放的这首打回开头：这次运行里不再按时间补发（静音中每 0.3 秒 / 恢复后）
        self._np_watch = None                  # 复审 3：[歌, 发送时刻, 看到几时, 最近读到「还不是它」的时刻]：平时发的歌什么时候开始放
        self._gs_last = None                   # 复审 4：最近看到的系统媒体控制读数（进度要两次对得上才信）
        self._gs_hist: list = []
        self.xf_timeouts = 0                   # 4 秒上限强制淡回来的次数（日志 / 测试）
        self.xf_log: list[tuple] = []          # 最近的过渡记录（测试 / 排查用，最多 50 条）
        self._xf_clear()

    # ---------- 对外接口（任意线程） ----------
    def play(self, m: MomentConfig, at_cut: bool = False, deadline: float | None = None,
             drop_on_timeout: bool = False, force: bool = False):
        """at_cut=True：等到正在放的音乐的小节开头（或停顿处）再切换；
        到 deadline 还没等到：drop_on_timeout 为真就放弃，否则直接切。"""
        self.q.put(("play", (m, at_cut, deadline, drop_on_timeout, force)))

    def play_remote(self, scene: str, kind: str, nid: str, label: str = ""):
        """组队同步：跟着领队放这首（只在用网易云时有效）。"""
        self.q.put(("remote", (scene, kind, nid, label)))

    def jump(self, scene: str, sid: str):
        """2.4.1 播放列表：在正在放的场景里切到这首，之后照场景规则接着放（不是试听）。"""
        with self._jump_lock:
            self._jump_gen += 1
            gen = self._jump_gen
        self.q.put(("jump", (scene, sid, gen)))

    def stop_music(self, notify: bool = False):
        self.q.put(("stop", notify))

    def pause_music(self):
        self.q.put(("pause", None))

    def resume_music(self):
        self.q.put(("resume", None))

    @property
    def paused(self) -> bool:
        return self.paused_at is not None and self.current is not None and not self.current.stopping

    restored = False               # 退出收尾（停本地声音、关 / 暂停网易云）做完了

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

    def progress(self) -> tuple[float, float]:
        """当前这首的 (已放秒数, 总长秒数)，给配乐屏的缝线进度（2.2 UI 刷新）。不知道时长（外部播放器、歌单整张交给网易云）→ (0, 0)。"""
        pb = self.current
        if not pb or pb.stopping or self.pending or not pb.song or self.library is None or not pb.track_end:
            return 0.0, 0.0
        try:
            d = float(self.library.dur(pb.song) or 0)
        except Exception:
            return 0.0, 0.0
        if d <= 0:
            return 0.0, 0.0
        pad = NETEASE_LOAD_SECS if pb.external else 0.2
        now = self.paused_at if self.paused_at is not None else time.monotonic()
        return max(0.0, min(d, now - (pb.track_end - d - pad))), d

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
                        m, at_cut, deadline, drop, *rest = arg
                        force = bool(rest and rest[0])
                        if self._try_sfx(m):
                            continue
                        if self.waiting and self.waiting[0].id != m.id:
                            log.info("♪ 取消等待【%s】，改为【%s】", self.waiting[0].name, m.name)
                        if at_cut and not force and self.current and not self.current.stopping \
                                and self.cfg.general.get("beat_sync", True) and not self._would_continue(m):
                            dl = deadline or time.monotonic() + 10
                            self.waiting = (m, dl, drop)
                            log.info("♪ 【%s】等音乐的小节开头再切（最多 %.1f 秒）", m.name, max(0.0, dl - time.monotonic()))
                        else:
                            self.waiting = None
                            self._cmd_play(m, force=force)
                    elif cmd == "remote":
                        self.waiting = None
                        self._cmd_remote(*arg)
                    elif cmd == "stop":
                        if self.waiting:
                            log.info("♪ 取消等待【%s】（停止播放）", self.waiting[0].name)
                        self.waiting = None
                        self._begin_stop(notify=arg)
                    elif cmd == "jump":
                        self._cmd_jump(*arg)
                    elif cmd == "pause":
                        self._pause()
                    elif cmd == "resume":
                        self._resume()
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
        lib = self.library
        if cur and not cur.stopping and cur.song and lib is not None and cur.song in lib.scene_tracks(m.id) \
                and not lib.is_sfx(cur.song):
            return lib.name(cur.song)
        if not (cur and not cur.stopping and cur.external and cur.netease and self._use_netease()):
            return None
        if cur.netease[0] == "song" and lib is not None and cur.netease[1] in lib.scene_tracks(m.id):
            return lib.name(cur.netease[1])
        fb = lib.scene_fallback(m.id) if lib is not None else None
        if fb and tuple(fb) == tuple(cur.netease):
            return cur.label or "当前歌单"
        if cur.netease[0] != "song" and lib is not None:
            # 当前放的是整个歌单：用网易云窗口标题对一下歌曲库里的歌名（只查本地，不联网，不卡音频线程）
            from . import netease
            title = netease.now_playing_title()
            if title:
                nt = "".join(title.lower().split())
                for sid in lib.scene_tracks(m.id):
                    name = lib.name(sid)
                    if name and nt.startswith("".join(name.lower().split()) + "-"):
                        return name
        return None

    def _would_continue(self, m: MomentConfig) -> bool:
        return bool(self._continue_song(m))

    def continues(self, m: MomentConfig) -> bool:
        """任意线程：换到场景 m 时正在放的这首能不能接着放（导演用来决定阶段变化要不要等这首放完）。"""
        try:
            return self._would_continue(m)
        except Exception:
            return False

    def end_known(self) -> bool:
        """任意线程：正在放的这首放完时引擎会不会问 handoff_target（知道它什么时候结束）。
        不知道的：网易云整张歌单、Spotify / Apple Music 自己的队列、没有时长的歌、跟着领队放的。"""
        pb = self.current
        if not pb or pb.stopping or self.pending or not pb.cfg.phase:
            return True                     # 没在放 / 事件歌（按 end_at 结束，会问 resume_target）
        if pb.remote:
            return False
        if not pb.external:
            return True                     # 本地 / 后台下载的文件：内置播放器放完就会问
        return bool(pb.song and pb.track_end)

    def _handoff(self, pb: Playback) -> bool:
        """阶段歌这一首放完了：导演说要换场景（阶段已经变了 / 有排队的事件）就换过去，返回 True；否则 False 接同场景下一首。"""
        if pb.remote or self.handoff_target is None:
            return False
        try:
            nxt = self.handoff_target(pb.cfg.id)
        except Exception:
            log.exception("handoff_target 出错")
            return False
        if nxt is None or nxt.id == pb.cfg.id:
            return False
        log.info("■ %s 这首放完，换到【%s】", pb.cfg.name, nxt.name)
        self.waiting = None
        self._cmd_play(nxt, force=True)     # 新场景从新歌开始，不沿用刚放完的这首
        return True

    def _ext_volume(self) -> float:
        """2.4.1：外部播放器音量（0–1，默认 1 = 不改）。坏值当 1。"""
        try:
            v = float(self.cfg.general.get("music_volume_ext", 1.0))
        except (TypeError, ValueError):
            return 1.0
        return max(0.0, min(1.0, v)) if v == v else 1.0

    def _fade(self) -> bool:
        """换歌时要不要对播放器音量淡入淡出（默认关：直接切）。"""
        return bool(self.cfg.general.get("music_fade", False))

    def _use_netease(self) -> bool:
        return str(self.cfg.general.get("player") or "netease") == "netease"

    def _cmd_play(self, m: MomentConfig, force: bool = False):
        """force=True：同一个场景也重新开始（试听 / 刚换了这个场景的音乐），不沿用正在放的歌。"""
        g = self.cfg.general
        if not force and self.current and not self.current.stopping and self.current.cfg.id == m.id and not self.pending:
            return
        pb = self._make_playback(m)
        self.duck.set(m.game_volume, g["fade_out_ms"])
        same = None if force else self._continue_song(m)
        cur = self.current
        if not same and not force and cur and not cur.stopping and cur.external and pb.external \
                and not pb.netease and not cur.netease and not pb.item and not cur.item:
            # 非网易云播放器：放的都是播放器里当前的队列，换场景时没必要先淡出再淡入
            same = cur.label or "播放器当前歌曲"
        if same:
            # 正在放的这首就在新场景能放的歌里：不换歌，接着放
            cur = self.current
            pb.netease, pb.track_end, pb.label, pb.song = cur.netease, cur.track_end, cur.label, cur.song
            pb.item = cur.item
            pb.loading, pb.loading_since = cur.loading, cur.loading_since
            pb.external, pb.files, pb.idx = cur.external, cur.files, cur.idx
            pb.started_external = cur.started_external
            pb.sent_at, pb.onset, pb.onset_ok, pb.onset_quiet = cur.sent_at, cur.onset, cur.onset_ok, cur.onset_quiet
            pb.onset_from, pb.onset_armed, pb.anchor_err = cur.onset_from, cur.onset_armed, cur.anchor_err
            pb.guard_at, pb.reloop_at = cur.guard_at, cur.reloop_at
            pb.started_at = time.monotonic()
            if not m.phase:
                pb.end_at = (cur.track_end + 0.5) if cur.track_end else pb.end_at
            self.current, self.pending, self.waiting = pb, None, None
            self.music.set(1.0, g["fade_out_ms"] if self._fade() else 0)
            log.info("▶ %s：当前歌曲「%s」也在这个场景里，继续播放", m.name, same)
            return
        if self.current is None or not self._fade():
            self._start(pb)                 # 默认：直接切，不动播放器音量
        else:
            log.info("♪ 淡出切换：%s → %s", self.current.cfg.name, m.name)
            self.pending = pb
            self.music.set(0.0, SWITCH_MS)

    def _cmd_remote(self, scene: str, kind: str, nid: str, label: str):
        if not self._use_netease():
            return
        cur = self.current
        if cur and not cur.stopping and cur.netease == (kind, nid) and not self.pending:
            return                          # 已经在放这首
        moms = self.cfg.moments
        m = moms.get(scene) or moms.get("lobby") or next(iter(moms.values()))
        pb = Playback(cfg=m, external=True, remote=True, netease=(kind, nid),
                      label=label or (self.library.name(nid) if self.library is not None and kind == "song" else nid))
        if kind == "song" and self.library is not None:
            self._set_song(pb, nid)          # 能后台播放就后台播放
            pb.label = label or pb.label
        self.duck.set(m.game_volume, self.cfg.general["fade_out_ms"])
        self.pending = None
        self._start(pb)
        pb.end_at = None                    # 什么时候换歌由领队决定

    def _notify_party(self, fn: str, pb: Playback):
        party = self.party
        if party is None:
            return
        try:
            getattr(party, fn)(pb)
        except Exception:
            log.exception("组队同步回调出错")

    def _make_playback(self, m: MomentConfig) -> Playback:
        pb = Playback(cfg=m)
        path = self._music_path(m)
        if path and os.path.isdir(path):
            pb.files = [os.path.join(path, f) for f in os.listdir(path)
                        if os.path.splitext(f)[1].lower() in AUDIO_EXT]
            random.shuffle(pb.files)
        elif path and os.path.isfile(path):
            pb.files = [path]
        elif path:
            log.warning("找不到音乐：%s，改用外部播放器", path)
        if not pb.files or not self.mixer_ok:
            pb.files = []
            pb.external = True
            if self.library is not None:
                sid = self._pick(m.id)
                if sid:
                    self._set_song(pb, sid)
                elif self._use_netease():
                    tarot = self._tarot(m.id)
                    csid = self._pick_client(m.id) if (self._stream_only() or tarot) else None
                    if not csid and tarot and tarot.isdigit():
                        csid = tarot          # 塔罗那首之前被判成放不了：还是放它，绝不退回原来的歌单
                    fb = self.library.scene_fallback(m.id)
                    if csid:
                        # 场景里的歌都放不了后台（会员 / 版权）：与其没声音，不如用客户端放（窗口会被藏起来）
                        self._set_song(pb, csid)
                        pb.client = True
                        log.info("♫ %s：没有能后台播放的歌，用网易云客户端放「%s」", m.name, pb.label)
                    elif fb:
                        pb.netease = fb
                        pb.label = self.library.scene_label(m.id)[1]
                        pb.client = True
        if not m.phase:
            if m.duration > 0:
                pb.end_at = time.monotonic() + m.duration
            elif pb.song and pb.track_end:
                pb.end_at = pb.track_end + 0.5
            elif pb.external:
                known = (pb.track_end - time.monotonic()) if pb.track_end else 0
                pb.end_at = time.monotonic() + (known + 1 if known > 0 else EXTERNAL_UNKNOWN_LENGTH)
            else:
                pb.until_track_end = True
        return pb

    def _stream_ok(self) -> bool:
        return bool(self.stream is not None and self.mixer_ok and self._use_netease()
                    and self.cfg.general.get("netease_bg", False))

    def _player(self) -> str:
        return str(self.cfg.general.get("player") or "netease")

    def _music_path(self, m: MomentConfig) -> str:
        """场景的本地音乐文件夹。每个播放器各用各的：网易云是 music/<场景>，其他是 music/<播放器>/<场景>。"""
        p = m.music
        if p and self._player() != "netease" and not os.path.isabs(p) and p.replace("\\", "/").startswith("music/"):
            p = "music/" + self._player() + "/" + p.replace("\\", "/")[6:]
        return self.cfg.resolve_path(p)

    def _set_song(self, pb: Playback, sid: str):
        rev = getattr(self.library, "tarot_reveal", None)
        if rev and not pb.remote:
            try:
                rev(pb.cfg.id, sid)         # 塔罗牌背后的歌放出来了：牌就翻开（界面上能看到是哪首）
            except Exception:
                log.exception("翻开塔罗牌出错")
        pb.song = sid
        pb.label = self.library.name(sid) if self.library is not None else sid
        pb.loading = None
        pb.item = None
        path = self.library.local_path(sid) if self.library is not None else None
        if path:
            # 导入的本地 BGM：用内置播放器放
            pb.netease, pb.external, pb.files, pb.idx = None, False, [path], 0
        elif not self._use_netease():
            # Spotify / Apple Music：让播放器放这一首
            pb.netease, pb.item, pb.external, pb.files = None, sid, True, []
        elif self._stream_ok() and self.stream.status(sid) != "failed":
            # 后台播放：Seamstress 自己放，不唤起网易云窗口
            pb.netease, pb.external, pb.idx = ("song", sid), False, 0
            cached = self.stream.get(sid)
            if cached:
                pb.files = [cached]
            else:
                pb.files, pb.loading, pb.loading_since = [], sid, time.monotonic()
                self.stream.request(sid)
        else:
            pb.netease, pb.external, pb.files = ("song", sid), True, []
        self._arm_track_end(pb)

    def _prefetch(self, scene: str, avoid: str | None):
        """提前下载这个场景的下一首，换歌时就不用等。"""
        if not self._stream_ok():
            return
        nxt = self._pick(scene, avoid=avoid, use_prefetch=False)
        if nxt and not nxt.startswith("local:"):
            self.prefetched[scene] = nxt
            self.stream.request(nxt)

    def _loaded(self, pb: Playback, now: float):
        """后台播放的歌下载好了就开始放；拿不到（会员 / 版权）就改用网易云客户端。"""
        st = self.stream.status(pb.loading)
        if st == "ready":
            pb.files, pb.loading = [self.stream.get(pb.song)], None
            self._play_file(pb)
            self._arm_track_end(pb)
            if not pb.cfg.phase and pb.cfg.duration <= 0 and pb.track_end and not pb.remote:
                pb.end_at = pb.track_end + 0.5
            self._notify_party("on_netease", pb)
            log.info("♫ 后台播放「%s」", pb.label)
            self._prefetch(pb.cfg.id, pb.song)
        elif st == "failed" or now - pb.loading_since > 30:
            if self._stream_only() and not pb.remote:
                nxt = self._pick(pb.cfg.id, avoid=pb.song)
                if nxt and nxt != pb.song:
                    log.info("♫「%s」不能后台播放（会员 / 版权），换一首「%s」", pb.label, self.library.name(nxt))
                    self._set_song(pb, nxt)
                    if pb.files:
                        self._play_file(pb)
                        self._arm_track_end(pb)
                        self._notify_party("on_netease", pb)
                    elif pb.external:
                        self._stop_local()
                        self._start_external(pb)
                    return
                log.info("♫ 这个场景没有能后台播放的歌了，只好用网易云客户端放「%s」", pb.label)
                pb.client = True
            else:
                log.info("♫「%s」不能后台播放，改用网易云客户端", pb.label)
            pb.loading, pb.external, pb.files = None, True, []
            self._stop_local()
            self._start_external(pb)
            if not pb.cfg.phase and pb.cfg.duration <= 0 and pb.track_end and not pb.remote:
                pb.end_at = pb.track_end + 0.5

    def _anchor(self, pb: Playback, start: float, err: float | None = None):
        """这首在 start 开始放（出声时刻 / 被接受的那次发送）：track_end 按它重新算（和 _arm_track_end 一样的含义：开始 + 时长 + 加载余量）。
        err：真正开始最多比 start 晚多少（None = 不知道，按一次加载算）。"""
        pb.anchor_err = err
        if pb.song and self.library is not None:
            try:
                d = float(self.library.dur(pb.song) or 0)
            except Exception:
                d = 0.0
            if d > 0:
                pb.track_end = start + d + (NETEASE_LOAD_SECS if pb.external else 0.2)

    def _arm_track_end(self, pb: Playback):
        """从真正开始放的这一刻算歌曲结束时间（网易云多留 1.5 秒缓冲）。"""
        pb.anchor_err = None
        if pb.song and self.library is not None:
            d = self.library.dur(pb.song)
            pad = NETEASE_LOAD_SECS if pb.external else 0.2
            pb.track_end = (time.monotonic() + d + pad) if d else None
        pb.last_sound = time.monotonic()

    def _ext_play(self, pb: Playback):
        """让外部播放器放 pb 指定的东西（网易云的歌 / 歌单，或 Spotify / Apple Music 的歌）。"""
        sent = False
        if pb.netease:
            sent = self._netease_play(pb)
        elif pb.item:
            from . import sources
            self._arm_track_end(pb)
            sources.play_item(self._player(), pb.item)
            sent = True
        mark = getattr(self.backend, "ext_sent_play", None)
        if sent:
            self._mark_ext_paused(None, playing=True)
        if sent and mark:
            mark()          # 真发出去了才记「它在放」（音量很小、读不到媒体控制时，按暂停要靠这个；只后台播放那条没发，不算）

    def _netease_play(self, pb: Playback) -> bool:
        from . import netease
        if self._stream_only() and not pb.client:
            # 只后台播放：绝不唤起网易云客户端（它一收到链接就会弹窗口）
            log.info("♫「%s」只能用网易云客户端放，已设置为只后台播放，这次不放", pb.label or pb.netease[1])
            return False
        self._arm_track_end(pb)
        if pb.song != self._mq_sid:
            self._mq_drop(pb)                   # 第二轮复审 6：发的是别的歌：给上一首的恢复后补发 / 没声监视作废
        netease.play(*pb.netease)
        pb.sent_at = time.monotonic()
        pb.onset = None
        self._onset_arm(pb, pb.sent_at)
        self._xf_on_send(pb)
        if self._xf_state == "idle":
            # 复审 3：平时发出去的歌（开始放 / 跳歌 / 拉回）：读几秒识别看它什么时候开始放（有进度的第一个读数就停）
            self._np_watch = [pb.song, pb.sent_at, pb.sent_at + XF_WATCH, 0.0]
        self._notify_party("on_netease", pb)
        return True

    def _mq_drop(self, pb: Playback | None = None):
        """恢复后的补发 / 没声监视（单曲循环用）作废：换了别的歌、换了场景。"""
        self._mq_until, self._mq_since, self._mq_shots, self._mq_sid = 0.0, 0.0, [], None
        if pb is not None:
            pb.reloop_at = 0.0

    def _onset_arm(self, pb: Playback, now: float, raw: bool = False):
        """刚发了一次（_netease_play / 静音中的补发 / 恢复后的补发）：之后「先没声、再有声」的那一刻记成这首的出声时刻
        （估计结束时间的第二来源）。音量表读的是增益之后的值（Windows）时，只有一直没静音、增益 ≥ 5% 才可信。"""
        if raw and pb.onset_armed and pb.onset_quiet and now - pb.onset_from <= XF_ONSET_WIN:
            return      # 第二轮复审 9：上一次发送之后已经没声了（网易云在加载那次）：这次补发多半被忽略，出声仍算上一次的
        pb.onset_from, pb.onset_quiet, pb.onset_armed = now, 0.0, True
        pb.onset_heard = self._meter_sound          # 发送那一刻（最近一个采样）有声：之后没声 = 网易云把在放的东西切断了
        pb.onset_raw = raw                      # 按时间补发的同一首（多半被忽略）：要先听到「有声 → 没声」（网易云真的切了）才认
        pb.onset_ok = True                      # 增益之后的音量表：_tick 里一看到增益 < 5% / 在静音过渡就作废

    def _next_song(self, pb: Playback):
        """歌单场景：这首放完了，接着放同一个场景里的下一首（直接切歌，不淡出）。"""
        sid = self._pick(pb.cfg.id, avoid=pb.song)
        tarot = self._tarot(pb.cfg.id)
        if not sid and tarot and pb.external and self._use_netease() and tarot.isdigit():
            sid = tarot                     # 塔罗那首：就算之前被判成放不了也接着循环，不让网易云自己跳回原歌单
        if not sid and pb.song and self._loops(pb) and pb.external and self._use_netease() and pb.song.isdigit():
            sid = pb.song                   # 单曲场景：同理，接着循环这一首
        if not sid:
            pb.track_end = None
            if not pb.external:
                pb.song = None              # 本地这首放完了也没别的：从头再放
            return
        self._switch_song(pb, sid)
        log.info("♫ %s：下一首「%s」", pb.cfg.name, self.library.name(sid))

    def _switch_song(self, pb: Playback, sid: str):
        """同一个场景里换到 sid：外部播放器 → 外部播放器原地换歌；其余（本地 / 后台播放）新起一个 Playback。"""
        nxt = Playback(cfg=pb.cfg)
        self._set_song(nxt, sid)
        if nxt.external and pb.external:
            self._set_song(pb, sid)
            self._ext_play(pb)
        else:
            nxt.started_external = pb.started_external
            self._start(nxt)

    def scene_queue(self, scene: str) -> dict:
        """2.4.1 播放列表：场景能放的歌（不含音效，按歌单顺序）、正在放的那首、是否单曲循环。任意线程只读。"""
        lib = self.library
        if lib is None:
            return {"songs": [], "current": "", "loop": False}
        try:
            ids = [t for t in lib.scene_tracks(scene) if not lib.is_sfx(t)]
        except Exception:
            ids = []
        pb = self.current
        cur = pb.song if pb and not pb.stopping and pb.cfg.id == scene and pb.song else ""
        tarot, hidden = False, 0
        card = getattr(lib, "tarot_card", None)
        if card and card(scene) is not None:
            # 今天的塔罗：没翻开的牌背后的歌不告诉界面（library.tarot_json 同一条规矩）——只列翻开过的和正在放的
            tarot = True
            seen = lib.tarot_revealed_songs() if hasattr(lib, "tarot_revealed_songs") else set()
            shown = [t for t in ids if t in seen or t == cur]
            hidden, ids = len(ids) - len(shown), shown
        songs = []
        for sid in ids:
            info = (getattr(lib, "songs", None) or {}).get(sid) or {}
            songs.append({"id": sid, "name": lib.name(sid), "artist": str(info.get("artist") or ""), "dur": int(info.get("dur") or 0),
                          "ok": self._playable(sid)})
        loop = (len(ids) == 1 and not hidden) or (bool(cur) and cur == self._tarot(scene))
        return {"songs": songs, "current": cur or "", "loop": loop, "tarot": tarot, "hidden": hidden,
                "remote": bool(pb and pb.remote and pb.cfg.id == scene)}

    def _cmd_jump(self, scene: str, sid: str, gen: int | None = None):
        if gen is not None and gen != self._jump_gen:
            return                          # 后面又点了别的行：这一次作废（不让网易云连着换十次歌）
        pb = self.current
        if not pb or pb.stopping or pb.cfg.id != scene or pb.remote or self.library is None or self.pending or self.waiting:
            # 正在等小节开头切到别的场景（waiting）/ 正在交叉切换（pending）：场景马上要换，不插队、也不把排着的场景切换丢掉
            log.info("♫ 播放列表切歌：【%s】现在没在放或马上要换场景，忽略", scene)
            return
        if sid == pb.song:
            return
        if sid not in self.library.scene_tracks(scene) or self.library.is_sfx(sid) or not self._playable(sid):
            log.info("♫ 播放列表切歌：「%s」不在【%s】里或放不了，忽略", sid, pb.cfg.name)
            return
        was_paused = self.paused_at is not None
        if was_paused:
            # 暂停中点了一首：从这首开始放。不按"继续"键、也不取消内置播放器的暂停——那会先把旧歌放出来
            # （外部播放器一两秒；后台播放的新歌还没下载好时，一直放到下载完）。计时照"继续"往后挪，新歌的指令自己会开始播放
            # 游戏声音照"继续"马上压：新歌还在下载时，游戏声音会比新歌早一会儿变小——这是有意的。
            # 把"压"推迟到下好开始放时，要在连点别的歌 / 换场景 / 再暂停继续 / 下载失败改用客户端各条路上都跟着，试过太容易漏
            self._resume(play_ext=False, play_local=False)
        pb.skips = 0
        self._switch_song(pb, sid)
        cur = self.current
        if was_paused and cur is not None and not cur.external:
            if not cur.files:
                self._stop_local()          # 新歌还在下载：先静着，下好了 _loaded → _play_file 开始放（play() 本身会解除暂停）
            # else 已缓存的本地文件（_switch_song → _start 已经 _play_file）：不 unpause 旧歌，靠 _play_file 里的 mixer.music.play() 清掉暂停态——
            # pygame-ce ≥ 2.x（SDL_mixer 2.x）的 Mix_PlayMusic 会重置暂停标志；换到不清暂停的 mixer 版本时这里要先 unpause 再 load/play
        if cur is not pb and cur is not None and not pb.cfg.phase and pb.cfg.duration > 0:
            cur.end_at = cur.end_at or pb.end_at   # 定长事件场景：新起的 Playback 沿用原来的结束时间（_start 只给"放完这一首"的事件场景设）
        if cur is pb and not pb.stopping:   # 外部播放器原地换歌：计时照新歌重来（_start 新起的 Playback 自己会设）
            now = time.monotonic()
            pb.started_at = now
            pb.guard_at = now + NETEASE_LOAD_SECS + 2
            if not pb.cfg.phase and pb.cfg.duration <= 0 and pb.track_end:
                pb.end_at = pb.track_end + 0.5
        log.info("♫ %s：从播放列表切到「%s」", pb.cfg.name, self.library.name(sid))

    def has_music(self, m: MomentConfig) -> bool:
        """这个场景有没有能放的东西（本地文件 / 歌曲库里的歌或歌单 / QQ音乐、酷狗当前的队列）。"""
        path = self._music_path(m)
        if path and os.path.isdir(path) and any(os.path.splitext(f)[1].lower() in AUDIO_EXT for f in os.listdir(path)):
            return True
        if path and os.path.isfile(path):
            return True
        if self.library is None:
            return True
        if any(t.startswith("local:") for t in self.library.scene_tracks(m.id)):
            return True
        from . import sources
        if not sources.caps(self._player())["specific"]:
            return True                 # QQ音乐 / 酷狗：只能放它当前的队列
        return self.library.has_music(m.id)

    def _playable(self, sid: str) -> bool:
        lib = self.library
        if sid in self.bad_songs:
            return False
        if sid.startswith("local:"):
            return self.mixer_ok and lib.local_path(sid) is not None
        if self._stream_only() and self.stream.status(sid) == "failed":
            return False                    # 只后台播放：放不了的歌跳过，不唤起网易云
        if self._use_netease():
            return sid.isdigit()
        from . import sources
        pfx = {"spotify": "sp:", "applemusic": "am:"}.get(self._player())
        return bool(pfx and sid.startswith(pfx) and sources.caps(self._player())["specific"])

    def _stream_only(self) -> bool:
        return self._stream_ok() and bool(self.cfg.general.get("stream_only", True))

    def _pick(self, scene: str, avoid: str | None = None, use_prefetch: bool = True) -> str | None:
        """从场景能放的歌里随机挑一首 BGM（不挑音效；不用网易云时只挑本地文件）。"""
        lib = self.library
        if lib is None:
            return None
        tracks = lib.scene_tracks(scene)
        good = [t for t in tracks if self._playable(t) and not lib.is_sfx(t)]
        pre = self.prefetched.pop(scene, None) if use_prefetch else None
        if pre and pre in good and pre != avoid and self.stream is not None and self.stream.status(pre) == "ready":
            return pre
        choices = [t for t in good if t != avoid] or good
        return random.choice(choices) if choices else None

    def _tarot(self, scene: str) -> str | None:
        """今天这个场景放了塔罗牌：牌背后那首歌（一整天单曲循环）。"""
        fn = getattr(self.library, "tarot_song", None)
        try:
            return fn(scene) if fn else None
        except Exception:
            return None

    def _loops(self, pb: Playback) -> bool:
        """这一首要单曲循环：今天的塔罗歌，或者场景只设了这一首（单曲场景）。"""
        sid = pb.song or (pb.netease[1] if pb.netease and pb.netease[0] == "song" else None)
        if not sid or self.library is None:
            return False
        if sid == self._tarot(pb.cfg.id):
            return True
        try:
            bgm = [t for t in self.library.scene_tracks(pb.cfg.id) if not self.library.is_sfx(t)]
        except Exception:
            return False
        return bgm == [sid]

    def _tarot_guard(self, pb: Playback, now: float):
        """单曲循环（塔罗歌 / 单曲场景）：网易云客户端一首放完会自己接着放它队列里的歌（往往是原来的歌单），发现了就拉回这一首。
        不循环的场景里网易云自己换了歌：界面上的歌名改成它真正在放的那首（George 2026-12-17：歌名必须和正在放的一致）。"""
        if not (pb.external and pb.netease and pb.netease[0] == "song" and not pb.remote and not pb.stopping
                and not self.pending and now >= pb.guard_at and now - pb.started_at > 5):
            return
        if self._xf_state != "idle":
            return                          # PR D：静音过渡中（发歌、确认都在这时）不拉回
        pb.guard_at = now + 4
        if pb.track_end and pb.track_end - NETEASE_LOAD_SECS <= now < pb.track_end + 3:
            return                          # 一首放完前后几秒：网易云自己接下一首、我们重发都在这时，别把过渡当成"跑掉了"
        r = self._guard_reading(now)
        sid0 = pb.song or pb.netease[1]
        name = self.library.name(sid0)
        if r is None or not name:
            return
        title = r.window or (f"{r.title} - {r.artist}" if r.artist else r.title)

        def same(t):
            # PR D：用 songmatch 比（只有 True 算同一首；None = 分不出，什么也不做）
            return self._np_match(r, t, pb.cfg.id) if t else None
        m = same(sid0)
        if m is None:
            return
        if m:
            pb.guard_miss = 0
            if pb.label != name or not pb.track_end:          # 跑到场景外又回来了：歌名、时长都恢复
                pb.label = name
                if not pb.track_end and self.library.dur(pb.song or pb.netease[1]):
                    self._arm_track_end(pb)
            return
        if self._loops(pb):
            if r.source == "gsmtc" and r.playing is False:
                return                      # 网易云暂停着（用户自己暂停的）：不算跑掉
            pb.guard_miss += 1
            if pb.guard_miss > 3:
                if pb.guard_miss == 4:
                    log.info("♫ 拉回了几次，网易云的标题「%s」还是对不上「%s」（可能是曲名写法不同），不再拉回", title, name)
                return
            log.info("♫ 网易云自己换到了「%s」，拉回单曲循环「%s」", title, name)
            self._ext_play(pb)              # 经 _ext_play：真发出去了也记「它在放」（第七轮审查 8）
            if pb.sent_at:
                self._np_watch = [pb.song, pb.sent_at, pb.sent_at + XF_WATCH, 0.0]   # 复审 3：看拉回的这首什么时候开始放
            return
        # 不循环的场景里网易云自己换了歌：歌名、进度都改成它真正在放的那首（George 2026-12-17：显示必须和正在放的一致）
        sid = next((t for t in self.library.scene_tracks(pb.cfg.id) if t.isdigit() and same(t) is True), None)
        if sid and sid != pb.song:
            log.info("♫ 网易云自己换到了「%s」", title)
            pb.song, pb.netease, pb.label = sid, ("song", sid), self.library.name(sid)
            self._arm_track_end(pb)           # 刚发现时这首大约才开始几秒：从现在算结束时间
            return
        real = (r.title if r.source == "gsmtc" else title.rsplit(" - ", 1)[0]).strip()
        if not sid and real and real != pb.label:
            log.info("♫ 网易云自己换到了场景以外的「%s」", title)
            pb.label = real
            pb.track_end = None               # 不知道这首多长：进度条显示"未知时长"，也不按旧歌的时间切歌

    def _guard_reading(self, now: float):
        """单曲循环守卫要的「网易云在放什么」：识别线程正好在跑、读数新鲜（2 秒内）就用它（系统媒体控制有歌手，比窗口标题准）；
        否则照旧读一次窗口标题（只枚举窗口，不碰 media_win，不会卡音频线程）。"""
        probe = self._probe or None
        r = probe.latest() if probe else None
        if r is not None and 0 <= now - r.at <= 2.0 and (r.title or r.window):
            return r
        from . import netease
        from .np_probe import Reading
        t = netease.now_playing_title()
        return Reading("title", title=t, window=t, at=now) if t else None

    def _pick_client(self, scene: str, avoid: str | None = None) -> str | None:
        """后台放不了时的退路：场景里网易云的歌（包括会员 / 版权受限的），交给客户端放。"""
        lib = self.library
        if lib is None:
            return None
        good = [t for t in lib.scene_tracks(scene) if t.isdigit() and t not in self.bad_songs and not lib.is_sfx(t)]
        choices = [t for t in good if t != avoid] or good
        return random.choice(choices) if choices else None

    def _check_silence(self, pb: Playback, now: float):
        """网易云收到链接后一直没出声：多半是这首在你的地区放不了（版权）或需要会员。换一首，别干等。"""
        if not (self.levels_ok and pb.external and pb.netease and not pb.stopping and not self.pending) or pb.remote:
            return
        if self._xf_state != "idle" or self.xf.value < 1.0:
            return                          # PR D：静音过渡中音量表读不到声音是我们压的，不算放不了
        orig = getattr(self.backend, "ext_originals", None) or {}
        ev = self._ext_volume()
        if ev < 1.0 and ev * (min(orig.values()) if orig and sys.platform == "win32" else 1.0) < 0.05:
            return                          # 实际音量几乎 0（倍率 × 网易云在合成器里的原音量）：音量表读不到声音不代表放不了（别把歌误判成坏的）
        if now - max(pb.last_sound, pb.started_at) < SILENCE_SKIP_SECS:
            return
        if pb.netease[0] == "song":
            self.bad_songs.add(pb.netease[1])
        pb.skips += 1
        if pb.skips > 3:
            pb.last_sound = now + 60        # 连续换了几首都没声音：可能是你暂停了网易云，先不管了
            log.info("网易云连续几首都没有声音，可能是暂停了或没登录，先不再自动换歌")
            return
        nxt = self._pick(pb.cfg.id, avoid=pb.netease[1] if pb.netease[0] == "song" else None)
        log.info("♫ 网易云 %d 秒没有声音：「%s」可能在你的地区放不了或需要会员，换一首%s", SILENCE_SKIP_SECS,
                 pb.label, f"「{self.library.name(nxt)}」" if nxt else "（这个场景没有别的歌了）")
        if nxt:
            self._set_song(pb, nxt)
            self._ext_play(pb)              # 同上（第七轮审查 8）
            if not pb.cfg.phase and pb.cfg.duration <= 0 and pb.track_end:
                pb.end_at = pb.track_end + 0.5
        else:
            pb.last_sound = now + 60

    # ---------- 音效（叠在 BGM 上放） ----------
    def _try_sfx(self, m: MomentConfig) -> bool:
        """事件场景里有导入的音效：随机挑到音效就立刻叠着放，不换 BGM。挑到 BGM 就照常切歌。"""
        lib = self.library
        if m.phase or lib is None or not self.mixer_ok:
            return False
        items = [t for t in lib.scene_tracks(m.id) if self._playable(t)]
        if not any(lib.is_sfx(t) for t in items):
            return False
        sid = random.choice(items)
        if not lib.is_sfx(sid):
            return False
        self._play_sfx(m, sid)
        return True

    def _play_sfx(self, m: MomentConfig, sid: str):
        import pygame
        path = self.library.local_path(sid)
        try:
            snd = pygame.mixer.Sound(path)
            snd.set_volume(float(self.cfg.general.get("music_volume", 0.8)))
            if self.sfx_chan is not None:
                self.sfx_chan.stop()
            self.sfx_chan = snd.play()
        except Exception as e:
            log.warning("音效播放失败 %s：%s", path, e)
            return
        self.sfx_label = self.library.name(sid)
        if self.current and not self.current.stopping:
            self.sfx_duck.set(SFX_DUCK, SFX_DUCK_MS)
        log.info("🔔 %s：音效「%s」（BGM 先压低，放完恢复）", m.name, self.sfx_label)

    def _tick_sfx(self, dt: float) -> bool:
        ch = self.sfx_chan
        if ch is not None:
            try:
                busy = ch.get_busy()
            except Exception:
                busy = False
            if not busy:
                self.sfx_chan, self.sfx_label = None, ""
                if self.sfx_duck.target != 1.0:
                    self.sfx_duck.set(1.0, SFX_RESTORE_MS)
        return self.sfx_duck.tick(dt)

    def _start(self, pb: Playback):
        g = self.cfg.general
        prev = self.current
        self._xf_retargeted = False             # PR D：过渡中把新的这首发给了网易云 → 改成确认它（_xf_on_send）
        if self.paused_at is not None:
            self.paused_at = None           # 暂停时来了新的音乐：直接放新的
            if not pb.external:
                try:
                    import pygame
                    pygame.mixer.music.unpause()
                except Exception:
                    pass
        self.current = pb
        self.pending = None
        pb.started_at = time.monotonic()
        self.tracker.reset()
        if not pb.external:
            if prev and prev.external:
                self._stop_external(prev)
            if pb.files:
                self._play_file(pb)
                if pb.song:
                    self._arm_track_end(pb)
                if pb.netease:
                    self._notify_party("on_netease", pb)
                    self._prefetch(pb.cfg.id, pb.song)
            # 还在下载：上一首本地音乐先接着放，下好了马上切
        else:
            if prev and not prev.external:
                self._stop_local()
            if prev and prev.external:
                pb.started_external = prev.started_external  # 外部播放器继续放
                if (pb.netease or pb.item) and (pb.netease, pb.item) != (prev.netease, prev.item):
                    self._ext_play(pb)
                    pb.started_external = True
            else:
                self._start_external(pb)
        if not pb.cfg.phase and pb.cfg.duration <= 0 and (pb.external or pb.song) and pb.track_end:
            pb.end_at = pb.track_end + 0.5        # 事件歌：放完这一首
        if self._fade():
            self.music.value = 0.0
            self.music.set(1.0, g["fade_out_ms"])
        else:
            self.music.value = self.music.target = 1.0
        if self._xf_retargeted:
            self._xf_music = self._xf_music or self._fade()   # 确认后交给 music 的淡入（不叠两层）
        else:
            self._xf_reset()
        src = (f"后台播放：{pb.label}" if pb.netease and not pb.external
               else f"网易云：{pb.label or pb.netease[1]}" if pb.netease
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

    def _pause(self):
        pb = self.current
        if not pb or pb.stopping or self.paused_at is not None:
            return
        self.waiting = None
        if self.pending is not None and self._xf_state == "confirm" and self._xf_want is None:
            # 复审 6：静音过渡里排着换场景（music_fade 的淡出中，还没发新场景的歌），暂停把排队的取消了：
            # 退回「已经静音、还没发」——继续后照常接（阶段变了换场景 / 单曲循环 / 下一首），4 秒上限从继续那一刻重新算，
            # 不会拿着空的歌名等到上限再放出声音。music 的淡出也作废（静音中，听不出来）
            self._xf_state, self._xf_loop, self._xf_want = "fading", bool(self._loops(pb)), pb.song
            self._xf_recap = True
            self.music.value = self.music.target = 1.0
        self.pending = None
        self.paused_at = time.monotonic()
        if pb.external:
            if self._stream_only() and not pb.client:
                pass
            else:
                self._mark_ext_paused(self.backend.ext_pause())
        else:
            try:
                import pygame
                pygame.mixer.music.pause()
            except Exception:
                pass
        self.duck.set(1.0, self.cfg.general["fade_in_ms"])       # 暂停期间游戏声音恢复
        log.info("⏸ 暂停【%s】%s", pb.cfg.name, f"「{pb.label}」" if pb.label else "")

    def _resume(self, play_ext: bool = True, play_local: bool = True):
        pb = self.current
        if self.paused_at is None or not pb or pb.stopping:
            self.paused_at = None
            return
        gap = time.monotonic() - self.paused_at
        self.paused_at = None
        # 暂停的这段时间不算：歌曲结束 / 场景结束的时间都往后挪
        for f in ("started_at", "end_at", "track_end", "last_sound", "loading_since", "guard_at", "reloop_at", "sent_at", "onset",
                  "onset_from", "onset_quiet", "onset_q", "onset_send"):
            v = getattr(pb, f)
            if v:
                setattr(pb, f, v + gap)
        # PR D：过渡中暂停 = 冻结（暂停期间增益不动），时间点一起往后挪；暂停之前的识别读数不再算
        for f in ("_xf_t0", "_xf_end", "_xf_mute_at", "_xf_sent_at", "_xf_first_sent", "_xf_unmute_at", "_xf_since",
                  "_xf_train_at", "_xf_quiet_at", "_xf_other_at", "_xf_back_at"):
            v = getattr(self, f)
            if v:
                setattr(self, f, v + gap)
        self._xf_sends = [v + gap for v in self._xf_sends]
        # 第二轮复审 2：恢复后的没声监视 / 补发也往后挪；暂停期间（Mac tap 攒下的）和继续后 0.5 秒里的音量表不看
        # （网易云继续时从没声淡入，不能当成「旧的那遍放完了」/ 出声前的没声）
        now = time.monotonic()
        if self._mq_until:
            self._mq_until += gap
        self._mq_shots = [v + gap for v in self._mq_shots]
        self._mq_since = 0.0
        self._xf_qrun = None
        pb.onset_quiet = 0.0
        if self._rs_check:
            self._rs_check[1] += gap
            self._rs_check[2] += gap
        self._meter_from = now + XF_RESUME_GRACE
        if self._xf_state != "idle":
            self._xf_ignore_before = time.monotonic()
        if self._xf_recap:
            self._xf_recap = False
            if self._xf_mute_at is not None:
                self._xf_mute_at = time.monotonic()
        if pb.external:
            if play_ext and not (self._stream_only() and not pb.client):
                self.backend.ext_play()
                self._mark_ext_paused(None, playing=True)
        elif play_local:
            try:
                import pygame
                pygame.mixer.music.unpause()
            except Exception:
                pass
        self.duck.set(pb.cfg.game_volume, self.cfg.general["fade_out_ms"])
        log.info("▶ 继续【%s】%s", pb.cfg.name, f"「{pb.label}」" if pb.label else "")

    def _begin_stop(self, notify: bool):
        self.paused_at = None
        if not self.current:
            return
        self.pending = None
        self._xf_abort()                # PR D：过渡中停止 = 保持静音，暂停后由 ext_restore_at 还原
        self.current.stopping = True
        self.current.notify = notify
        g = self.cfg.general
        self.music.set(0.0, g["fade_in_ms"] if self._fade() else 0)
        self.duck.set(1.0, g["fade_in_ms"])
        log.info("■ %s 结束，恢复游戏声音", self.current.cfg.name)
        self._notify_party("on_stop", self.current)

    # ---------- 外部播放器 ----------
    def _start_external(self, pb: Playback):
        if self._stream_only() and not pb.client:
            return                      # 只后台播放：不碰网易云客户端
        self._xf_reset()                # PR D：静音过渡作废，下面 ext_prepare 一步设成开始时的增益
        ev = self._ext_volume()
        # 第十轮审查 1：一步设成开始时的增益（不先压到 0 再设目标：网易云已经在放时会断几毫秒）。
        # 淡入 = 从 0 开始；不淡入淡出 = 一开始就是满进度（music 这时可能还没置 1）→ 音效压低 × 播放器音量。
        # 增益 = 1（播放器音量 100%、没在压低）：Windows 不碰播放器音量；启动还原没做完时（接过备份里的原音量）直接设回原音量
        playing = self.backend.ext_prepare(gain=0.0 if self._fade() else self.sfx_duck.value * ev)
        # 停歌后还在等渐弱、没还原：这里接着设播放器音量，那次还原不用了（只有走到这里才取消；只后台播放时上面就返回了，
        # 那次还原照常到点做，第八轮审查 6）
        self.ext_restore_at = None
        self._mark_ext_paused(None, playing=True)
        if ev < 1.0 and not self._fade():
            # 2.4.1（审查 PR B 6）：播放器音量 < 100% 时，出声之前就设好（不然第一轮循环之前会有一下原音量）——
            # 上面 ext_prepare 已经一步设成了目标增益（第十轮审查 1），这里只记下、并在会话出现之前接着补设
            self._ext_vol_applied = ev
            self._ext_retry_at, self._ext_retry_until = 0.0, time.monotonic() + 5.0
        # 第七轮审查 3：网易云冷启动可能 5 秒以后才出声（才有会话）——音量 < 100% 时，会话出现之前一直补设（最多 EXT_COLD_SECS 秒）
        self._ext_cold_until = time.monotonic() + EXT_COLD_SECS if ev < 1.0 else 0.0
        if pb.netease or pb.item:
            self._ext_play(pb)          # 指定歌曲/歌单，播放器会切过去并开始播放
            pb.started_external = True
        elif not playing:
            self.backend.ext_play()
            self._mark_ext_paused(None, playing=True)
            pb.started_external = True

    def _mark_ext_paused(self, pressed, playing: bool = False):
        """第八轮审查 1：记下我们最后一次给外部播放器按暂停的时间（backend._paused_at；发了播放就清掉）。
        退出（_hard_restore）时刚按过暂停、网易云还在渐弱：不再看它在不在放（音量表会听到渐弱的尾巴、再按一次 = 按回播放；
        媒体控制说「已经暂停」就不按也不等 = 渐弱的尾巴以原音量响出来），等渐弱过去再还原。
        pressed：ext_pause 的返回值——False = 后端确认它本来就没在放、没按（不用等）；None / True = 按了（或不知道）。
        Windows / Mac 后端自己按了暂停也会记（_press_until / MacBackend.ext_pause），这里再记一次给没有这个字段的后端。"""
        if playing:
            self.backend._paused_at = None
        elif pressed is not False and not getattr(self.backend, "_keep_muted", False):
            self.backend._paused_at = time.monotonic()   # Mac 暂停没成功、tap 一直静音（_keep_muted）：不算按成了，退出时照常再试

    def _stop_external(self, pb: Playback):
        if pb.started_external:
            self._mark_ext_paused(self.backend.ext_pause())
        # 第七轮审查 1：网易云按暂停后还会渐弱 FADE_SECS 秒左右——等渐弱完了再还原音量（音量 0 时停歌，尾巴也听不到）。
        # 一律等（不分音量）：音量 100% 时还原本来就不改什么，多等一会儿无害。这之前又开始放外部播放器（_start_external）会取消还原、
        # 自己设好音量；换成本地音乐 / 什么都不放时到点照常还原（见 _tick）
        self.ext_restore_at = time.monotonic() + getattr(self.backend, "FADE_SECS", 1.5) + 0.3

    def _apply_duck(self):
        settled = self.duck.done and self.duck.value >= 1.0
        self.backend.apply_duck(self.duck.value, settled)

    def _ext_fade_until(self, fade: float) -> float:
        """我们刚按过暂停、网易云可能还在渐弱：渐弱结束的时间（time.monotonic）；没在渐弱返回 0。
        = 最后一次按暂停 + FADE_SECS + 0.3，和停歌时定的还原时间（ext_restore_at）取晚的那个。"""
        at = getattr(self.backend, "_paused_at", None)
        if not isinstance(at, (int, float)) or isinstance(at, bool):
            return 0.0
        hold = at + fade + 0.3
        pending = getattr(self, "ext_restore_at", None)
        if pending and pending >= at:
            hold = max(hold, pending)
        return hold

    def _ext_lowered(self) -> bool:
        f = getattr(self.backend, "ext_lowered", None)
        try:
            return bool(f()) if f else False
        except Exception:
            return False

    def _ext_session_present(self, now: float | None = None) -> bool:
        """播放器的音量已经接上了：Windows 记下了会话的原音量；Mac 的 tap 接上了。
        第九轮 / 第十轮审查：Mac 的 tap 刚 Popen 时 alive（poll() 还是 None），网易云还没出声的话 lolduck 马上以 2 退出——
        只算还活着、而且打出过 “ready” 或音量行的 tap（Tap.ready），不然第一次起 lolduck 就把冷启动补设停了。
        now：不用（保留参数，调用方不变）。"""
        b = self.backend
        if getattr(b, "ext_originals", None):
            return True
        tap = getattr(b, "ext_tap", None)
        if tap is None or not bool(getattr(tap, "alive", False)):
            return False
        return getattr(tap, "ready", False) is True

    def _ext_session_missing(self, now: float | None = None) -> bool:
        """冷启动补设用：后端能说出「还没接上」（Windows 有 ext_originals 表、Mac 有 ext_tap）而且确实还没接上。"""
        b = self.backend
        orig = getattr(b, "ext_originals", None)
        if isinstance(orig, dict):
            return not orig
        if sys.platform == "darwin" and hasattr(b, "ext_tap"):
            return not self._ext_session_present(now)
        return False

    def _hard_restore(self):
        from . import netease
        self._stop_local()
        if self.sfx_chan is not None:
            try:
                self.sfx_chan.stop()
            except Exception:
                pass
        # 规则：这次运行里指挥过网易云放歌（或当前就是外部播放），退出时它必须停声 —— 是我们打开的就关掉，不是就暂停
        if netease.launched_by_us:
            log.info("网易云是 Seamstress 打开的，一起关掉")
            netease.quit_player()          # 网易云是我们打开的：一起关掉（没在运行时什么也不做）
            if sys.platform == "darwin" and self._ext_lowered():
                # 只有 Mac（osascript quit）会渐弱；Windows 的 quit_player 是 terminate()，进程直接没了，不用等（第九轮审查 3）
                # 第八轮审查 8：音量压低着时，关网易云它也可能渐弱一下——等渐弱过去再在 shutdown 里还原音量
                time.sleep(getattr(self.backend, "FADE_SECS", 1.5))
        elif netease.launched_by_us is False or netease.commanded or (self.current and self.current.external):
            log.info("暂停播放器（它本来就开着，不关掉）")
            # 一律先暂停、等渐弱过去，再还原音量（第六轮审查 2、第七轮审查 2 / 4）：先还原再暂停的话，网易云会以原音量
            # （比用户设的大）响 1–2 秒——PM：拉到 0 就要绝对安静，调小了也不能突然变大。
            fade = getattr(self.backend, "FADE_SECS", 1.5)
            try:
                hold = self._ext_fade_until(fade)
                now = time.monotonic()
                if now < hold:
                    # 第八轮审查 1：刚停歌 / 暂停（我们刚按过暂停）、网易云还在渐弱：不再看它在不在放、不再按——
                    # 音量表会听到渐弱的尾巴、再按一次 = 按回播放；媒体控制已经说「暂停了」= 不按也不等，尾巴以原音量响出来。
                    # 等渐弱过去（和停歌时定的还原时间取晚的那个）再还原
                    log.info("刚按过暂停，网易云还在渐弱：等 %.1f 秒再还原音量", hold - now)
                    self.backend.pause_sent = True
                    time.sleep(max(0.0, hold - now))
                elif getattr(self.backend, "METERS_PRE_GAIN", False):
                    # Mac：音量表读的是 tap 增益之前的原始峰值，不用还原也判断得了它在不在放 → 先暂停（tap 还按我们的增益压着），
                    # 渐弱过去再关 tap
                    if self.backend.ext_pause() is not False:
                        time.sleep(fade)
                else:
                    pause = getattr(self.backend, "ext_pause_verified", None)
                    if pause:
                        pause()            # Windows：先确认它在放才按、只按一次；按了会等渐弱（音量很小时按媒体控制 / 记的状态判断，不抬音量）
                    else:
                        self.backend.pause_sent = True
                        self.backend.ext_pause()
                        time.sleep(fade)
            except Exception:
                log.warning("退出时暂停播放器出错", exc_info=True)
            self.ext_restore_at = None
            try:
                self.backend.ext_restore()
            except Exception:
                pass
        self.restored = True
        self.backend.shutdown()

    # ---------- PR D：切歌 / 单曲循环的静音过渡 ----------
    # 网易云一首放完，如果我们的下一首还没发到，它会接着放自己队列里的歌（往往是原来的歌单），要 1–2 秒才被我们的下一首换掉。
    # 做法：这首最后 0.5 秒把网易云的音量淡到 0（有进度时在真正结束前 0.1 秒到 0） → 发下一首（单曲循环：等网易云离开这首再重发同一首）→ 识别到网易云在放
    # 要的那首（系统媒体控制 → 窗口标题 → 时间）→ 150 毫秒淡回来。静音最多 4 秒。只管网易云客户端，Spotify / Apple Music 不变。
    #
    # 状态：idle →（快结束）fading →（静音了）发下一首 / 单曲循环 wait_leave → confirm →（确认 / 时间 / 4 秒上限）fade_in → idle
    def _xf_clear(self):
        self._xf_state = "idle"
        self._xf_t0 = 0.0                  # 开始淡出的时间
        self._xf_end = 0.0                 # 估计的真正结束时间
        self._xf_err = 0.0                 # src == "anchor"：结束时间最多早了多少
        self._xf_src = ""                  # 估计从哪来：pos（系统媒体控制进度）/ onset（出声时刻 + 时长）/ time（发送时间 + 时长）
        self._xf_mute_at = None            # 淡到 0 的时间（4 秒上限从这里算）
        self._xf_sent_at = 0.0             # 最近一次发送
        self._xf_first_sent = 0.0          # 这次过渡第一次发送（只靠时间时按它算 3 秒）
        self._xf_want = None               # 要确认的那首
        self._xf_loop = False              # 单曲循环（重发同一首）
        self._xf_left = False              # 看到网易云离开了这首（单曲循环）
        self._xf_old_after_send = False    # 重发之后还读到旧的那遍在放（重发被忽略了）：之后看到它离开要再发一次
        self._xf_resends = 0
        self._xf_train_at = 0.0            # 只靠时间的单曲循环：静音中下一次补发的时间（0 = 不补发）
        self._xf_sends: list[float] = []   # 这次过渡里每次发送的时间（单曲循环按「被接受的那次」重新定 track_end）
        self._xf_quiet_at = None           # Mac：过渡中第一次听到没声的时刻（音量表读增益之前的值）
        self._xf_qrun = None               # Mac：过渡中现在这段没声从什么时候开始（None = 现在有声）
        self._xf_back_at = 0.0             # Mac：过渡中最近一次「没声满 0.1 秒之后又有声」的时刻（旧的那遍结尾安静、放完后网易云接了别的歌）
        self._xf_other_at = 0.0            # 发送之后最近一次读到「还不是要的那首」的时刻（只有窗口标题时按它定 track_end）
        self._xf_timed = False             # 单曲循环按时间重发（读不到识别）：静音中补发、恢复后补发、按被接受的那次定 track_end
        self._xf_nomute = False            # 备份写不成：这次不静音（和以前一样直接切）
        self._xf_music = False             # 过渡中换了场景、music_fade 开着：确认后交给 music 的淡入
        self._xf_ignore_before = 0.0       # 比这早的识别读数不算（暂停 / 继续之后）
        self._xf_unmute_at = None
        self._xf_recap = False             # 复审 6：暂停取消了排队的换场景：继续时 4 秒上限重新算

    @property
    def xf_state(self) -> str:
        return self._xf_state

    def _xf_handles(self, pb: Playback) -> bool:
        """这首由静音过渡来接下一首：网易云客户端放的单曲（只后台播放、不许用客户端时网易云不归我们管）。"""
        return bool(pb.external and pb.netease and pb.netease[0] == "song" and not (self._stream_only() and not pb.client))

    def _xf_get_probe(self):
        if self._probe is None and sys.platform == "win32":
            try:
                from .np_probe import NowPlayingProbe
                self._probe = NowPlayingProbe(str(self.cfg.general.get("external_player_process") or "cloudmusic.exe").lower())
            except Exception:
                log.debug("起不了识别线程", exc_info=True)
                self._probe = False
        return self._probe or None

    def _xf_expect(self, sid: str, scene: str):
        """要比对的那首：(sid, 场景, 歌名, 歌手, 时长, 同场景里有没有同名歌)。按 (歌名, 场景曲目) 缓存，不每轮都拆一遍歌名。"""
        lib = self.library
        name = lib.name(sid) if lib is not None else ""
        info = (getattr(lib, "songs", None) or {}).get(sid) or {}
        artist = str(info.get("artist") or "")
        try:
            dur = float(lib.dur(sid) or 0) if lib is not None else 0.0
        except Exception:
            dur = 0.0
        amb = False
        try:
            from . import songmatch
            tracks = tuple(lib.scene_tracks(scene))
            cache = self._xf_exp if isinstance(self._xf_exp, dict) else {}
            keys = cache.get(scene)
            if keys is None or keys[0] != tracks:
                keys = (tracks, {t: songmatch.split_version(lib.name(t) or "") for t in tracks})
                if len(cache) > 32:
                    cache.clear()
                cache[scene] = keys
                self._xf_exp = cache
            key = keys[1].get(sid) or songmatch.split_version(name or "")
            amb = any(t != sid and k == key for t, k in keys[1].items())
        except Exception:
            pass
        return (sid, scene, name, artist, dur, amb)

    def _np_match(self, r, sid: str | None, scene: str) -> bool | None:
        """识别读数 r 是不是 sid 那首。True 确认；False 明确不是；None 分不出（引擎只把 True 当确认）。"""
        if r is None or not sid:
            return None
        memo = self._np_memo
        if memo and memo[0] is r and memo[1] == sid and memo[2] == scene:
            return memo[3]
        from . import songmatch
        _, _, name, artist, dur, amb = self._xf_expect(sid, scene)
        if not name:
            res = None
        elif r.source == "title":
            res = songmatch.window_title_match(r.window or r.title, name, artist, dur, amb)
        else:
            res = songmatch.same_song(r.title, r.artist, r.duration, name, artist, dur, amb)
        self._np_memo = (r, sid, scene, res)
        return res

    def _gs_note(self, probe):
        """记下识别线程新交上来的系统媒体控制读数（最近 16 个），给 _pos_trusted 比对。"""
        r = probe.latest_gsmtc() if probe else None
        if r is None or r is self._gs_last:
            return r
        self._gs_last = r
        self._gs_hist.append(r)
        del self._gs_hist[:-16]
        return r

    def _pos_trusted(self, r) -> bool:
        """复审 4：进度读数可信 = 之前还有一个同一首、在放的读数，两个推出来的开始时刻（pos_at - position）相差 ≤ 0.5 秒，
        而且位置真的往前走了。timeline 卡住不更新（位置不动）/ last_updated_time 不对（开始时刻一直在漂）都不信。"""
        if r is None or r.position is None or r.pos_at is None or r.playing is not True:
            return False
        start = r.pos_at - r.position
        for o in self._gs_hist:
            if o is r or o.at > r.at - 0.05 or o.playing is not True or o.position is None or o.pos_at is None \
                    or o.title != r.title or o.artist != r.artist:
                continue
            if r.position - o.position >= 0.1 and abs((o.pos_at - o.position) - start) <= XF_POS_AGREE:
                return True
        return False

    def _xf_end_est(self, pb: Playback, now: float, probe) -> tuple[float, str]:
        """这首真正结束的时间。越靠后的来源越优先：时间估计 < 出声时刻 + 时长 < 系统媒体控制的进度（pos_at 往前推）。
        进度要两次读数对得上才用（_pos_trusted），而且最多比 track_end 晚 0.5 秒（复审 4）。"""
        r = self._gs_note(probe)
        if r is not None and r.playing and r.position is not None and r.duration and r.pos_at is not None \
                and r.at >= pb.sent_at + 0.1 and r.position <= r.duration + 1.0 and self._np_match(r, pb.song, pb.cfg.id) is True \
                and self._pos_trusted(r):
            start = r.pos_at - r.position
            if pb.sent_at - 0.5 <= start <= now + 0.1:
                # 开始时刻合理（发送之后）：track_end 按它和歌库时长重新定（发送时定的 track_end 没算加载时间）
                self._anchor(pb, start, 0.1)
            end = r.pos_at + (r.duration - r.position)
            if pb.track_end:
                end = min(end, pb.track_end + XF_POS_CLAMP)   # 系统媒体控制的时长不对（比歌库长）时不会一直不淡出
            return end, "pos"
        if pb.onset is not None and self.library is not None:
            try:
                d = float(self.library.dur(pb.song) or 0)
            except Exception:
                d = 0.0
            if d > 0:
                return self._onset_start(pb) + d, "onset"
        if pb.anchor_err is not None and pb.anchor_err <= XF_ANCHOR_OK:
            return pb.track_end - NETEASE_LOAD_SECS, "anchor"     # 只有窗口标题时夹出来的开始时刻（误差 ≤ 1 秒）
        return pb.track_end - NETEASE_LOAD_SECS, "time"

    def _onset_too_late(self, pb: Playback, t: float) -> bool:
        """第二轮复审 1：按时间补发的同一首（多半被忽略）之后听到的「有声 → 没声 → 有声」可能只是歌里的安静段：
        这种出声只许把这首的开始时刻往后挪 XF_RAW_LATER 秒以内（往前挪不限）。被接受了、真的开始得更晚时，估计早一点只会早淡出。"""
        if XF_RAW_LATER is None or not pb.track_end or self.library is None or not getattr(self.backend, "METERS_PRE_GAIN", False):
            return False
        try:
            d = float(self.library.dur(pb.song) or 0)
        except Exception:
            return False
        if d <= 0:
            return False
        q = pb.onset_quiet
        start = min(t, q) if not pb.onset_heard else min(t, q + XF_ONSET_INTRO)
        return start > pb.track_end - d - NETEASE_LOAD_SECS + XF_RAW_LATER

    def _onset_start(self, pb: Playback) -> float:
        """第二轮复审 3：按出声时刻估计这首什么时候开始。歌开头有一段安静时出声时刻比真正开始晚（结束估计晚 = 淡出晚、放出别的歌）；
        出声前的没声是发送后不久开始的（网易云切过去 / 本来就停着，第二轮复审 1(b) 只认这种），真正开始最晚在「没声开始 + 1 秒」
        （加载更久时估计早一点 = 淡出早一点，不会晚）。"""
        o = pb.onset
        if not getattr(self.backend, "METERS_PRE_GAIN", False):
            # Windows（增益之后的音量表）：只靠窗口标题的单曲循环按「出声时刻估计的结束 + 1 秒」确认，估计提前反而会在旧的那遍
            # 还没放完时恢复（fuzz 实测变差），照旧按出声时刻
            return o
        if o is not None and pb.onset_q and pb.onset_was_raw and not pb.onset_cut:
            # 按时间补发的同一首、补发时已经没声：可能是被忽略了（这首已经在放开头的安静段 / 在加载之前那次），出声时刻晚了一段开头；
            # 也可能网易云停着、这次才被接受（真正开始在没声之后一个加载时间）。分不出来：按没声开始算（只会早，不会晚）
            return min(o, pb.onset_q)
        if XF_ONSET_INTRO and pb.onset_q and o is not None:
            o = min(o, pb.onset_q + XF_ONSET_INTRO)
        return o

    def _xf_push(self):
        """马上把当前增益设下去（淡到 0、发送之前用：发出去的那一刻一定已经静音）。"""
        ok = self.backend.ext_set_gain(self.music.value * self.sfx_duck.value * self._ext_volume() * self.xf.value)
        self._xf_dirty = False
        self._xf_hold_at = time.monotonic() + XF_HOLD_EVERY
        self._xf_gain_result(ok)

    def _xf_gain_result(self, ok):
        """ext_set_gain 返回 False = 音量备份写不成、这次没改音量：这次过渡不静音（和以前一样直接切），记日志。"""
        if ok is False and self.xf.value < 1.0 and self._xf_state in XF_STATES and not self._xf_nomute:
            self._xf_nomute = True
            self.xf.value = self.xf.target = 1.0
            log.warning("♫ 写不了音量备份：这次换歌不静音（网易云可能会插放一两秒别的歌）")

    def _xf_tick(self, pb: Playback, now: float, dt: float) -> bool:
        """每轮调一次（暂停中不调）。返回 True = 换了场景（self.current 变了），调用方这一轮到此为止。"""
        st = self._xf_state
        if st == "idle":
            if not self._xf_maybe_begin(pb, now):
                return False
            st = self._xf_state
        if pb.stopping:
            self._xf_abort()
            return False
        if st == "fade_in":
            if self.xf.tick(dt):
                self._xf_dirty = True
            if self.xf.done:
                self._xf_finish(pb, now)
            return False
        probe = self._xf_get_probe()
        if probe:
            probe.want(fast=True)
        if self.xf.tick(dt):
            self._xf_dirty = True
        if self._xf_mute_at is None and (self.xf.value <= 0.0 or (self._xf_nomute and now >= self._xf_t0 + XF_OUT_MS / 1000)):
            self._xf_mute_at = now
            if self._xf_dirty:
                self._xf_push()          # 发送之前一定已经设成 0
        if self._xf_mute_at is not None and now >= self._xf_mute_at + XF_CAP and st in ("wait_leave", "confirm"):
            name = self.library.name(self._xf_want) if self.library is not None and self._xf_want else ""
            log.info("♫ 加载超时，可能放出别的歌：静音 %.0f 秒还没认出网易云在放「%s」（%s），先恢复音量", XF_CAP, name, self._xf_want)
            self.xf_timeouts += 1
            self._xf_fade_in(now, "timeout")
            return False
        detect = bool(probe) and probe.ok_since(self._xf_since)
        self._gs_note(probe)
        r = probe.latest() if probe else None
        if st == "fading":
            if self._xf_mute_at is None:
                return False
            if self.pending is not None:
                self._xf_after_handoff(now, "fading")     # 已经排着换场景（music_fade 的淡出中）：不再发下一首，等它
                return False
            if self._handoff(pb):
                self._xf_after_handoff(now, "fading")
                return True
            if self._xf_loop:
                self._xf_state = "wait_leave"
                log.info("♫ 单曲循环「%s」：已静音，等网易云放完这首再重发", pb.label)
                return self._xf_wait_leave(pb, now, detect, r)
            return self._xf_send(pb, now)
        if st == "wait_leave":
            return self._xf_wait_leave(pb, now, detect, r)
        # confirm
        cur = self.current
        if cur is None or cur.stopping:
            return False
        if self._xf_loop and self._xf_timed and self._xf_quiet_at is not None and self._xf_sends \
                and self._xf_quiet_at > self._xf_sends[-1] and now >= self._xf_quiet_at + XF_MQ_SHOTS[0]:
            # Mac：补发都发完了旧的那遍才放完（听到没声）→ 网易云这时才会接受：再发一次
            self._xf_resend_raw(cur, now)
        elif self._xf_loop and self._xf_timed and self._xf_back_at and self._xf_sends \
                and self._xf_back_at > self._xf_sends[-1] and now >= self._xf_back_at + 0.05:
            # 第二轮复审 1：结尾有一段安静的歌，「第一次没声」比旧的那遍真正放完早，上面那条之后的补发都还被忽略；
            # 没声之后又有声、之后还没发过 = 网易云接着放了点什么（多半是别的歌；是要的那首时网易云忽略）：再发一次
            self._xf_resend_raw(cur, now)
        if self._xf_loop and self._xf_train_at and now >= self._xf_train_at:
            # 只靠时间（复审 1(b)）：估计结束后 0.6–2.4 秒每 0.3 秒再发一次。估计早了（旧的那遍还在放）时前面几次会被忽略，
            # 旧的那遍一放完、网易云跳到别的歌 / 停下，0.3 秒内就会收到；已经在加载 / 在放这首时网易云忽略，无害
            lo, hi, every = XF_LOOP_TRAIN
            self._xf_train_at = self._xf_train_at + every
            if self._xf_train_at > self._xf_end + hi + 1e-6:
                self._xf_train_at = 0.0
            self._xf_resend_raw(cur, now)
        if XF_MAC_ONSET_UNMUTE and not detect and getattr(self.backend, "METERS_PRE_GAIN", False) and self._xf_want \
                and cur.song == self._xf_want and cur.onset is not None and cur.onset_cut and self._xf_sends \
                and cur.onset_send >= self._xf_sends[0] - 1e-6 \
                and (not self._xf_loop or (self._xf_quiet_at is not None and cur.onset_send >= self._xf_quiet_at)):
            # 第二轮复审 9（默认关）：Mac 这次过渡里的发送之后听到「有声 → 没声 → 有声」= 网易云断声换到了要的那首、开始出声：
            # 马上恢复，不等发送后 3 秒。单曲循环还要这次发送在旧的那遍放完（没声）之后（旧的那遍放完的没声 + 别的歌出声不算）
            log.info("♫ 听到网易云换歌后开始出声：恢复音量")
            self._xf_fade_in(now, "onset")
            return False
        if detect:
            if r is not None and self._xf_confirms(cur, r):
                self._xf_confirm(cur, r, now)
                return False
            if r is not None and r.at >= self._xf_sent_at and (
                    r.playing is False or self._np_match(r, self._xf_want, cur.cfg.id) is not True):
                self._xf_other_at = max(self._xf_other_at, r.at)   # 发送之后最近一次读到「还不是这首」的时刻
            if self._xf_loop and r is not None and r.at >= max(self._xf_sent_at + 0.1, self._xf_ignore_before):
                if self._xf_is_left(cur, r):
                    if self._xf_old_after_send and self._xf_resends < 3:
                        # 强制重发那次网易云还在放旧的那遍（被忽略了），现在才离开：再发一次
                        self._xf_left = True
                        log.info("♫ 单曲循环「%s」：网易云现在才放完这首，再发一次", cur.label)
                        self._next_song(cur)
                elif r.source == "gsmtc" and r.playing and self._np_match(r, self._xf_want, cur.cfg.id) is True:
                    p = r.pos_now(r.at)
                    if p is not None and p > (r.at - self._xf_sent_at) + 1.5:
                        self._xf_old_after_send = True
            return False
        if now >= self._xf_first_sent + XF_TIME_CONFIRM and not detect:
            self._xf_fade_in(now, "time")
        return False

    def _np_watch_tick(self, pb: Playback, now: float):
        """复审 3：平时（不在过渡中）发出去的歌（拉回、恢复后补发、过渡没确认就恢复了）：读识别看它什么时候开始放——
        先读到「还不是它」、再读到它 = 在这两次之间开始的（误差 ≤ 1 秒才用）→ 按它定 track_end。系统媒体控制有进度时由 _xf_end_est 定。"""
        w = self._np_watch
        if not w or w[0] != pb.song or now > w[2]:
            self._np_watch = None
            return
        probe = self._probe or None          # 不为这个起识别线程（第一次过渡时才起）
        if not probe:
            self._np_watch = None
            return
        probe.want(fast=True)
        r = probe.latest()
        if r is None or r.at < max(w[1], self._xf_ignore_before):
            return
        if r.source == "gsmtc" and r.position is not None:
            self._np_watch = None
            return
        m = self._np_match(r, pb.song, pb.cfg.id)
        if m is True and r.playing is not False:
            if w[3] and r.at - w[3] <= XF_ANCHOR_OK:
                self._anchor(pb, w[3], r.at - w[3])
                pb.onset = None
            self._np_watch = None
        elif m is False or r.playing is False:
            w[3] = max(w[3], r.at)

    def _xf_maybe_begin(self, pb: Playback, now: float) -> bool:
        if self._np_watch:
            self._np_watch_tick(pb, now)
        if not (pb.cfg.phase and pb.song and pb.track_end and not pb.remote and not pb.stopping and not self.pending
                and self._xf_handles(pb) and self.music.done):
            return False
        probe = self._xf_get_probe()
        if probe and now >= pb.track_end - NETEASE_LOAD_SECS - XF_PROBE_LEAD:
            key = (pb.song, pb.sent_at)
            if self._xf_since_key != key:
                self._xf_since_key, self._xf_since = key, now
            probe.want(fast=False)
        end, src = self._xf_end_est(pb, now, probe)
        margin = XF_MARGIN_POS if src == "pos" else (
            XF_MARGIN_ONSET_PRE if src == "onset" and getattr(self.backend, "METERS_PRE_GAIN", False) else XF_MARGIN_EST)
        if now < end - XF_OUT_MS / 1000 - margin:
            return False
        self._xf_clear()
        self._xf_state, self._xf_t0, self._xf_end, self._xf_src = "fading", now, end, src
        self._xf_err = (pb.anchor_err or 0.0) if src == "anchor" else 0.0
        self._xf_want, self._xf_loop = pb.song, bool(self._loops(pb))
        left = end - margin - now
        if left <= TICK:
            self.xf.value = self.xf.target = 0.0          # 已经晚了（音频线程卡过 / 估计突然提前）：立刻静音
            self._xf_dirty = True
        else:
            self.xf.set(0.0, min(XF_OUT_MS, left * 1000))
        self._xf_note("begin", now, src=src, end=end, loop=self._xf_loop)
        log.info("♫「%s」快放完了（按%s估计还剩 %.1f 秒）：网易云先静音再%s", pb.label,
                 {"pos": "系统媒体控制的进度", "onset": "出声时刻", "anchor": "窗口标题换歌的时刻", "time": "时间"}[src], max(0.0, end - now),
                 "重发这首" if self._xf_loop else "换下一首")
        return True

    def _xf_note(self, what: str, now: float, **kw):
        self.xf_log.append((what, now, kw))
        del self.xf_log[:-50]

    def _xf_send(self, pb: Playback, now: float) -> bool:
        """静音了：换下一首（_next_song → _ext_play → _xf_on_send 进 confirm）。"""
        self._next_song(pb)
        if self._xf_state == "fading":
            # 没发出去（这个场景没别的歌了）：淡回来
            self._xf_fade_in(now, "nothing")
        return self.current is not pb

    def _xf_after_handoff(self, now: float, was: str):
        """阶段变了、换了场景：新场景的歌发出去了（_start → _xf_on_send 已经进 confirm）就接着等确认；
        music_fade 开着时新场景先排队（pending，淡出 0.4 秒后才 _start）：保持静音等它发；其余（本地 / 后台播放，_start 已经复位）不用管。"""
        if self._xf_state != was:
            return
        if self.pending is not None:
            self._xf_state, self._xf_want = "confirm", None
            self._xf_sent_at = self._xf_first_sent = now
            self._xf_loop = False
            return
        self._xf_fade_in(now, "handoff")

    def _xf_is_left(self, pb: Playback, r) -> bool:
        if r.source == "gsmtc" and r.playing is False:
            return True
        return self._np_match(r, self._xf_want, pb.cfg.id) is False

    def _xf_wait_leave(self, pb: Playback, now: float, detect: bool, r) -> bool:
        """单曲循环：这首没放完时网易云会忽略重放 → 等它离开这首（标题变了 / 不在放）再重发；
        同一首、位置回到开头 = 网易云自己在单曲循环 → 直接确认，不重发。静音后 1.2 秒还没离开就强制重发。
        读不到识别：按时间在估计结束后 0.3 秒重发（1.5 秒再补一次）。"""
        if detect:
            left = selfloop = False
            if r is not None and r.at >= max(self._xf_t0, self._xf_ignore_before):
                left = self._xf_is_left(pb, r)
                if not left and r.source == "gsmtc" and r.playing and self._np_match(r, self._xf_want, pb.cfg.id) is True:
                    p = r.pos_now(r.at) if self._pos_trusted(r) else None
                    selfloop = p is not None and (p <= 1.0 or p < r.at - self._xf_t0 - 0.1)
            if selfloop:
                log.info("♫ 单曲循环「%s」：网易云自己从头放了，不用重发", pb.label)
                self._xf_sent_at = self._xf_first_sent = now
                pb.sent_at = max(pb.sent_at, r.at - 0.1)      # 之前那遍的读数不再拿来估计结束时间
                self._xf_confirm(pb, r, now)
                return False
            force_at = self._xf_mute_at + XF_LEAVE_FORCE
            if self._xf_src == "pos":
                force_at = min(force_at, self._xf_end + XF_LEAVE_AFTER_POS)
            if not left and now < force_at:
                return False
            self._xf_left = left
            if not left:
                log.info("♫ 单曲循环「%s」：静音 %.1f 秒还没看到网易云离开这首，强制重发", pb.label, now - self._xf_mute_at)
        elif now < self._xf_end + XF_LOOP_RESEND:
            return False
        else:
            self._xf_timed = True
        if self.pending is not None:
            self._xf_after_handoff(now, "wait_leave")
            return False
        if self._handoff(pb):
            self._xf_after_handoff(now, "wait_leave")
            return True
        forced = detect and not self._xf_left
        self._next_song(pb)
        if self._xf_state == "wait_leave":
            self._xf_fade_in(now, "nothing")
        elif forced and self._xf_state == "confirm" and self.current is pb:
            # 复审 3：强制重发、没看到离开 → 这次多半被忽略了（旧的那遍还在放）：之后看到它离开就再发一次
            self._xf_old_after_send = True
            if not (r is not None and r.source == "gsmtc" and r.position is not None):
                # 只有窗口标题（看不到进度、也看不出网易云停下了）：和只靠时间一样静音中每 0.3 秒补发（还在放 / 在加载这首时网易云忽略）
                self._xf_train_at = now + XF_LOOP_TRAIN[2]
        return self.current is not pb

    def _xf_resend_raw(self, pb: Playback, now: float):
        """静音中 / 恢复后按时间补发同一首：不重新定 track_end（网易云可能忽略了），只记下发送时间、等出声。"""
        from . import netease
        if self._no_resend:
            self._xf_train_at = 0.0
            return
        self._rs_arm(pb, now)
        netease.play(*pb.netease)
        self._xf_sends.append(now)
        self._onset_arm(pb, now, raw=True)
        self._xf_note("resend", now, sid=pb.song)

    # ---------- 第二轮复审 5 / 7：补发的安全阀 ----------
    # 整个方案靠「网易云在放这首时忽略重放同一首」。如果它其实会从头重放，每次按时间补发都会让歌卡一下：
    # Windows 有系统媒体控制的进度时，补发前记下这一遍的开始时刻，补发后 4 秒里看到进度被打回开头（开始时刻跳到补发之后、
    # 而旧的这一遍还远没放完）→ 这次运行里不再按时间补发（静音中每 0.3 秒的补发、恢复后的补发），记一行 INFO
    def _rs_arm(self, pb: Playback, now: float):
        probe = self._probe or None
        r = self._gs_note(probe) if probe else None
        if r is None or now - r.at > 3.0 or r.playing is not True or r.position is None or r.pos_at is None \
                or not self._pos_trusted(r) or self._np_match(r, pb.song, pb.cfg.id) is not True:
            return
        start = r.pos_at - r.position
        d = r.duration or (float(self.library.dur(pb.song) or 0) if self.library is not None else 0.0)
        if d <= 0 or now - start < 2.0 or start + d < now + 1.5:
            return                          # 刚开始 / 快放完：从头重放和网易云自己循环分不出来，不看
        self._rs_check = [pb.song, now, start, d]

    def _rs_tick(self, now: float):
        c = self._rs_check
        pb = self.current
        probe = self._probe or None
        if not probe or pb is None or pb.song != c[0] or now > c[1] + XF_RS_CHECK:
            self._rs_check = None
            return
        probe.want(fast=True)
        r = self._gs_note(probe)
        if r is None or r.at < c[1] + 0.1 or r.playing is not True or r.position is None or r.pos_at is None \
                or self._np_match(r, c[0], pb.cfg.id) is not True:
            return
        start = r.pos_at - r.position
        if abs(start - c[2]) <= XF_POS_AGREE:
            self._rs_check = None           # 接着放：补发被忽略了（正常）
        elif c[1] - 0.2 <= start < c[2] + c[3] - 1.0 and self._pos_trusted(r):
            self._rs_check = None
            self._no_resend = True
            self._xf_train_at = 0.0
            self._mq_shots = []
            pb.reloop_at = 0.0
            log.info("♫ 网易云把补发的「%s」从头重放了（不是忽略）：这次运行里不再按时间补发（静音中 / 恢复后）", pb.label)

    def _ext_user_paused(self, now: float, since: float) -> bool:
        """第二轮复审 7：Windows 上有新鲜的系统媒体控制读数说网易云停在歌中间（不在放、位置不在开头也不在结尾）
        = 用户自己在网易云里按了暂停：恢复后的补发不能把它又放起来。读不到 / 不新鲜时照旧补发。"""
        if getattr(self.backend, "METERS_PRE_GAIN", False):
            return False
        probe = self._probe or None
        r = probe.latest_gsmtc() if probe else None
        if r is None or r.at < since or r.playing is not False or r.position is None:
            return False
        p, d = r.pos_now(r.at), r.duration or 0.0
        if p is not None and p >= 1.0 and (not d or p <= d - 1.5):
            log.info("♫ 网易云被暂停在歌中间（多半是在网易云里按的）：不补发")
            return True
        return False

    def _xf_on_send(self, pb: Playback):
        """_netease_play 刚把 pb 发给网易云：过渡中就改成确认这首（跳歌 / 换场景 / 下一首 / 重发），4 秒上限不延长。"""
        if self._xf_state not in XF_STATES:
            return
        now = time.monotonic()
        self._xf_retargeted = True
        if self._xf_loop and pb.song == self._xf_want and self._xf_state in ("wait_leave", "confirm"):
            self._xf_resends += 1
            self._xf_old_after_send = False
        else:
            if self._xf_state != "fading" or pb.song != self._xf_want:
                self._xf_loop = False
            self._xf_want, self._xf_left, self._xf_resends, self._xf_train_at = pb.song, False, 1, 0.0
            self._xf_old_after_send = False
            self._xf_first_sent = 0.0
            self._xf_sends = []
        self._xf_sent_at = now
        self._xf_other_at = 0.0
        self._xf_sends.append(now)
        if self._xf_loop and pb.song == self._xf_want and not self._xf_train_at and self._xf_timed:
            lo = XF_LOOP_TRAIN[0]
            self._xf_train_at = max(now + 0.05, self._xf_end + lo)
        if not self._xf_first_sent:
            self._xf_first_sent = now
        self._xf_state = "confirm"
        self._xf_note("send", now, sid=pb.song)

    def _xf_confirms(self, pb: Playback, r) -> bool:
        """读数 r 能不能确认网易云在放要的那首：比发送晚 0.1 秒以上、在放、歌对得上（只认 True）、位置合理
        （不比发送以来的时间多出 1.5 秒以上 = 不是旧的那次的尾巴；单曲循环必须有位置，或者看到过它离开）。"""
        if r.at < max(self._xf_sent_at + 0.1, self._xf_ignore_before):
            return False
        if r.source == "gsmtc" and r.playing is not True:
            return False
        if self._np_match(r, self._xf_want, pb.cfg.id) is not True:
            return False
        p = r.pos_now(r.at)
        if p is not None and p > (r.at - self._xf_sent_at) + 1.5:
            return False                    # 位置比发送以来的时间多出 1.5 秒以上：旧的那遍的尾巴（不管可不可信都不确认）
        if p is not None and self._pos_trusted(r):
            return True
        if self._xf_loop and not self._xf_left:
            # 复审 3：只有窗口标题（没有进度）、没看到离开（网易云停下了 / 自己从头放，标题看不出来）：读数晚于「旧的那遍一定放完了」
            # 的时刻就确认。结束时间可信（进度 / 出声时刻）= 结束后 1 秒；只靠时间（估计早了最多一个加载时间）= 结束后 3.3 秒
            sure = XF_LEAVE_SURE if self._xf_src in ("pos", "onset") else (
                XF_LEAVE_SURE + self._xf_err if self._xf_src == "anchor" else XF_LEAVE_SURE_TIME)
            return r.at >= self._xf_end + sure
        return True

    def _xf_confirm(self, pb: Playback, r, now: float):
        if r is not None and r.source == "title" and pb.song == self._xf_want and self._xf_sent_at:
            # 复审 3：只有窗口标题（没有进度）：这首在「发送」和「最近一次读到还不是它」里晚的那个之后才开始放 → track_end 按它定
            # （开始得更晚也只会让下一次淡出早一点，不会晚）
            lo = max(self._xf_sent_at, self._xf_other_at)
            if self._xf_loop and not self._xf_other_at:
                # 单曲循环、发送之后一直读到这首（网易云可能在发送之前就自己从头放了）：最早可能在旧的那遍结束时就开始了
                lo = min(lo, self._xf_end - 0.2)
            self._anchor(pb, lo, (r.at - lo) if self._xf_other_at else None)
        if r is not None:
            pb.sent_at = max(pb.sent_at, r.at - 0.1)          # 确认之前的读数（旧的那遍的尾巴）不再拿来估计结束时间
        if r is not None and r.source == "gsmtc" and r.position is not None and r.pos_at is not None and r.playing \
                and pb.song == self._xf_want:
            # 用系统媒体控制的进度重新校准这首的结束时间（track_end = 真正结束 + 加载余量，和 _arm_track_end 一样的含义）
            d = r.duration or 0.0
            lib_d = float(self.library.dur(pb.song) or 0) if self.library is not None else 0.0
            if not (d > 0 and (lib_d <= 0 or abs(d - lib_d) <= 3)):
                d = lib_d
            start = r.pos_at - r.position
            if d > 0 and self._xf_t0 - 0.5 <= start <= now + 0.1:   # 复审 4：开始时刻不合理（timeline 卡住 / 旧的）就不按它校准
                pb.track_end = start + d + NETEASE_LOAD_SECS
                if not pb.cfg.phase and pb.cfg.duration <= 0:
                    pb.end_at = pb.track_end + 0.5
        log.info("♫ 认出网易云在放「%s」（%s）：恢复音量", pb.label, "系统媒体控制" if r is not None and r.source == "gsmtc" else "窗口标题")
        self._xf_fade_in(now, "confirm", by_title=r is not None and r.source == "title")

    def _xf_loop_timed_done(self, pb: Playback, now: float):
        """只靠时间的单曲循环恢复音量（复审 1）：track_end 只按「看起来被网易云接受了」的那次发送重新定——
        这次过渡里看到了出声（_anchor 已经定好）就不动；Mac 听到旧的那遍放完了（没声）→ 那之后的第一次发送；
        都没有 → 最后一次发送（之前的可能被忽略了：宁可估计晚一点由下一轮的补发兜住，也不让误差一轮轮往前累积）。
        再在恢复后 1 秒补发一次（网易云已经在放这首时忽略；在放别的歌时把它拉回来）。"""
        sends = self._xf_sends or [self._xf_first_sent or now]
        q = self._xf_quiet_at
        acc = next((t for t in sends if q is not None and t >= q - TICK), None)
        if not (pb.onset is not None and pb.onset >= (acc if acc is not None else sends[0]) + 0.15):
            # 出声时刻在「被接受的那次发送」之前 = 旧的那遍放完后网易云自己接的别的歌开始出声，不是这首
            if acc is None:
                acc = sends[-1]
            pb.onset = None
            self._anchor(pb, acc)
        if not self._no_resend:
            pb.reloop_at = now + XF_RELOOP_AFTER
            self._mq_sid = pb.song

    def _xf_fade_in(self, now: float, why: str, by_title: bool = False):
        cur = self.current
        if self._xf_loop and cur is not None and cur.song == self._xf_want and (why in ("time", "timeout") or by_title):
            # 单曲循环没按进度确认就恢复了：之后 8 秒里听到没声（旧的那遍其实现在才放完）就补发（Windows 用增益之后的音量表，
            # 恢复后增益够大才看）
            # 第二轮复审 1(a)：只看到「旧的那遍一定放完了」（结束估计 + 1 秒，只靠时间 / 窗口标题时 + 3.3 秒）再加 0.5 秒
            # （Windows 1.5 秒）为止：
            # 之后听到的没声是这一遍歌里的安静段，不能再当成旧的那遍放完（否则 track_end 晚 3–8 秒，下一遍结尾放出别的歌）
            # Mac 的出声时刻也可能差一个加载时间（补发被忽略 / 歌开头有安静段），一律按 3.3 秒算
            sure = XF_LEAVE_SURE_TIME if self._xf_src in ("time", "anchor") or getattr(self.backend, "METERS_PRE_GAIN", False) \
                else XF_LEAVE_SURE
            late = XF_MQ_LATE if getattr(self.backend, "METERS_PRE_GAIN", False) else XF_MQ_LATE_POST
            self._mq_until = min(now + XF_FADE_WATCH, self._xf_end + sure + late)
            self._mq_since, self._mq_shots, self._mq_sid = 0.0, [], cur.song
        if why in ("timeout", "time") and cur is not None and cur.song == self._xf_want and self._xf_sent_at:
            self._np_watch = [cur.song, self._xf_sent_at, now + XF_WATCH, self._xf_other_at]
        if self._xf_timed and self._xf_loop and why in ("time", "timeout") and self.current is not None \
                and self.current.song == self._xf_want:
            self._xf_loop_timed_done(self.current, now)
        self._xf_state = "fade_in"
        self._xf_unmute_at = now
        self._xf_note("unmute", now, why=why, muted=(now - self._xf_mute_at) if self._xf_mute_at is not None else 0.0)
        if self._xf_music and self._fade():
            # 过渡中换了场景、music_fade 开着：xf 直接回 1，由 music 的淡入负责出声（不叠两层淡入）
            self.music.value = 0.0
            self.music.set(1.0, self.cfg.general["fade_out_ms"])
            self.xf.value = self.xf.target = 1.0
        else:
            self.xf.set(1.0, XF_IN_MS)
        self._xf_dirty = True

    def _xf_finish(self, pb: Playback, now: float):
        self._xf_clear()
        self._xf_force = self._xf_release = True     # 增益回到基础值；基础增益 = 1（Windows 平时不碰播放器音量）时 ext_restore 放开
        pb.guard_at = max(pb.guard_at, now + 3)

    def _xf_abort(self):
        """停止：退出过渡，保持现在的音量（静音中就一直静音），停下后 _stop_external 暂停、ext_restore_at 到点还原。"""
        if self._xf_state != "idle":
            log.info("♫ 过渡中停止播放：保持静音，暂停后再还原音量")
        self._xf_clear()
        self.xf.set(self.xf.value, 0)

    def _xf_reset(self):
        """新开始放（_start / _start_external）：过渡作废，xf 回 1，并强制设一次增益（基础增益 = 1 的 Windows 会放开音量）。"""
        if self._xf_state != "idle" or self.xf.value < 1.0:
            self._xf_clear()
            self.xf.value = self.xf.target = 1.0
            self._xf_force = self._xf_release = True

    # ---------- 每帧 ----------
    def _tick(self, dt: float, now: float):
        duck_changed = self.duck.tick(dt)
        music_changed = self.music.tick(dt)
        sfx_changed = self._tick_sfx(dt)
        scan = now - self._last_scan > 1.0
        if duck_changed or scan:
            self._last_scan = now
            self._apply_duck()

        pb = self.current
        if self.paused_at is not None and pb and not pb.stopping:
            if pb.external and getattr(self.backend, "METERS_PRE_GAIN", False):
                self.backend.music_levels(True, now)   # 第二轮复审 2：Mac 的 tap 暂停中也照样取走（不攒到继续以后再读）
            return                          # 暂停中：不换歌、不检测没声音、不结束场景
        # 实时节拍分析：喂入正在播放的音乐的音量
        if pb and not pb.stopping:
            # 2.4.1：外部播放器的峰值也喂给 backend（Windows：让「它在不在放」跟上用户自己在网易云里的暂停 / 继续，第六轮审查 3）
            observe = getattr(self.backend, "ext_observe", None) if pb.external else None
            pre = bool(getattr(self.backend, "METERS_PRE_GAIN", False))
            for t, lv in self.backend.music_levels(pb.external, now):
                self.tracker.feed(t, lv)
                self.level = lv
                if lv > 0.003:
                    pb.last_sound = now
                    self.levels_ok = True
                if observe:
                    observe(lv, now)
                if t < self._meter_from:
                    continue                    # 第二轮复审 2：继续之前（暂停中攒下的）/ 刚继续时网易云从没声淡入：不拿来判断
                self._meter_sound = lv > 0.003
                if pre and self._xf_state in XF_STATES and t >= self._xf_t0:
                    if lv <= 0.003:
                        if self._xf_quiet_at is None:
                            self._xf_quiet_at = t       # Mac：过渡中第一次听到没声（旧的那遍大约放完了）
                        if self._xf_qrun is None:
                            self._xf_qrun = t
                    else:
                        if self._xf_qrun is not None and t - self._xf_qrun >= XF_ONSET_QUIET:
                            self._xf_back_at = t        # 没声之后又有声：网易云放起了什么（别的歌 / 要的那首）
                        self._xf_qrun = None
                if t <= self._mq_until and self._xf_state == "idle" and pb.song == self._mq_sid and (pre or (
                        self.xf.value >= 1.0 and self.music.value * self.sfx_duck.value * self._ext_volume() >= 0.05)):
                    # Mac、只靠时间的单曲循环刚恢复：估计早了的话旧的那遍现在才放完（没声）→ 网易云接着放别的歌。没声满 0.1 秒就在
                    # 0.35 / 0.65 / 0.95 秒后各补发一次（还在放这首 / 在加载时网易云忽略）。
                    # 第二轮复审 1(a)：只看到「旧的那遍一定放完了」为止（_xf_fade_in 定的 _mq_until），之后的没声是这一遍歌里的安静段
                    if lv > 0.003:
                        self._mq_since = 0.0
                    elif not self._mq_since:
                        self._mq_since = t
                    elif t - self._mq_since >= XF_ONSET_QUIET and not self._mq_shots:
                        self._mq_shots = [self._mq_since + d for d in XF_MQ_SHOTS]
                        self._mq_at = self._mq_since
                        self._mq_until = 0.0
                        # 这首（下一遍）最早从这里开始：track_end 按它定（宁早勿晚）
                        pb.onset = None
                        self._anchor(pb, self._mq_since)
                        if not pre and self._probe:
                            self._probe.want(fast=True)   # 第二轮复审 7：补发前看一眼网易云是不是被用户自己暂停了
                if pb.onset_ok and pb.onset_armed and pb.external:
                    # PR D：这首开始出声的时刻（发送后先没声、再有声）。音量表读增益之后的值时，中途静音过就不可信。
                    # 复审 1：每次发送（含静音中的补发）只认一次；看到了就按它重新定 track_end（= 这次发送被网易云接受了）
                    if not pre and (self.xf.value < 1.0 or self._xf_state != "idle"
                                    or self.music.value * self.sfx_duck.value * self._ext_volume() < 0.05):
                        pb.onset_ok = False
                    elif t > pb.onset_from + XF_ONSET_WIN:
                        pb.onset_armed = False
                    elif lv <= 0.003:
                        if pb.onset_quiet:
                            pass
                        elif t - pb.onset_from > XF_ONSET_CUT:
                            # 第二轮复审 1(b)：发送后 1 秒以上才开始没声 = 网易云没有切过去（这次发送被忽略了），这是歌里的安静段：
                            # 不再等这次发送的出声（否则安静段结束会被当成出声，track_end 晚好几秒）
                            pb.onset_armed = False
                        else:
                            pb.onset_quiet = t
                    elif pb.onset_quiet and t - pb.onset_quiet >= XF_ONSET_QUIET and t - pb.onset_from >= 0.15:
                        pb.onset_armed = False
                        if not (pb.onset_raw and self._xf_state == "idle" and self._onset_too_late(pb, t)):
                            pb.onset = t
                            pb.onset_q, pb.onset_cut, pb.onset_send = pb.onset_quiet, pb.onset_heard, pb.onset_from
                            pb.onset_was_raw = pb.onset_raw
                            self._anchor(pb, self._onset_start(pb), 0.05)
                    elif pb.onset_quiet:
                        pb.onset_quiet = 0.0    # 没声不够久（歌里的停顿 / 换歌之间的一下）：不算
                    else:
                        pb.onset_heard = True   # 发送之后、没声之前有声（网易云在放东西）
            self._check_silence(pb, now)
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
                    log.info("【%s】没等到合适的切换点，这次不切歌", m.name)
                else:
                    log.info("♪ 没等到小节开头，直接切到【%s】", m.name)
                    self._cmd_play(m)
        if self.ext_restore_at and now >= self.ext_restore_at:
            # 第八轮审查 6：又开始放外部播放器时 _start_external 已经把它清掉了；还在这里 = 没有谁接着设播放器音量
            # （换成本地音乐 / 什么都不放 / 只后台播放），到点一律还原
            self.ext_restore_at = None
            self.backend.ext_restore()

        if not pb:
            return
        if pb.loading and not pb.stopping:
            self._loaded(pb, now)
        if self._xf_tick(pb, now, dt):
            return                          # PR D：静音过渡里换了场景
        vol = float(self.cfg.general["music_volume"])
        if pb.external:
            # 关掉淡入淡出、播放器音量 100% 时，Windows 上完全不碰播放器音量（Mac 还需要它来接管声音做节拍分析）。
            # 2.4.1 播放器音量（general.music_volume_ext，默认 1.0 = 升级后听感不变）：是淡入淡出的终点，不是再乘一层——
            # 增益 = 淡入淡出进度 × 音效压低 × 播放器音量，播放器在系统音量合成器里的原音量 × 这个增益；停 / 退出 / 崩溃后都还原成原音量
            # 审查 PR B 阻断 1：Windows 上不淡出时停歌，music 一下变 0 —— 别跟着把播放器音量设成 0（接下来要靠音量表判断它在不在放来按暂停，
            # 那个音量表读的是调过音量之后的值），停下后 ext_restore 还原原音量。Mac 的音量表读 tap 的原始峰值，照旧立刻压到 0（2.4.0 行为）
            ev = self._ext_volume()
            # 冷启动（第七轮审查 3 / 第八轮审查 3）：播放器的会话（Windows）/ tap（Mac）还没有 → 音量 < 100% 时一直补设到 EXT_COLD_SECS。
            # Mac 每次补设要找一遍进程（网易云在的话还会起一次 lolduck）：每 EXT_COLD_EVERY_MAC 秒一次，不每轮都试
            mac = sys.platform == "darwin"
            cold = now < self._ext_cold_until and self._ext_session_missing(now)
            early = ev < 1.0 and (now < self._ext_retry_until or cold) and now >= self._ext_retry_at
            if pb.stopping and not self._fade() and sys.platform == "win32":
                pass
            elif not pb.client and self._stream_only():
                pass                        # 只后台播放：没让网易云客户端放，不碰它的音量（第八轮审查 6）
            elif early or sfx_changed or ev != self._ext_vol_applied or self._xf_dirty or self._xf_force \
                    or (self.xf.value < 1.0 and now >= self._xf_hold_at) or ((music_changed or scan) and (
                    self._fade() or mac or self.sfx_duck.value < 1.0 or ev < 1.0)):
                # PR D：再乘静音过渡的 xf（淡到 0 / 静音中每 0.1 秒补设 / 淡回来）
                base = self.music.value * self.sfx_duck.value * ev
                untouched = sys.platform == "win32" and not (self._fade() or self.sfx_duck.value < 1.0 or ev < 1.0) \
                    and self.music.value >= 1.0
                if self._xf_release and untouched and self.xf.value >= 1.0 and self._xf_state == "idle":
                    # 平时不碰播放器音量（基础增益 = 1）：过渡结束就放开（ext_restore：设回原音量、删备份）。
                    # 不放开的话，用户之后在音量合成器里调低网易云，下次静音结束会按旧的原音量设回去 = 突然变大（PR B 硬规则）
                    self.backend.ext_restore()
                else:
                    self._xf_gain_result(self.backend.ext_set_gain(base * self.xf.value))
                self._xf_dirty = self._xf_force = self._xf_release = False
                self._xf_hold_at = now + (EXT_COLD_EVERY_MAC if mac else XF_HOLD_EVERY)   # Mac 补设要找进程：慢一点
                self._ext_vol_applied = ev
                if early:                   # 刚开始放、播放器的会话可能还没出现：补设到会话出现为止（审查第二轮 9）
                    # 前 5 秒：音量 0 每轮都补（会话一出现就压到 0，第六轮审查 6），其余每 0.05 秒；
                    # 之后会话还没出现（网易云冷启动慢）：每 EXT_COLD_EVERY 秒补一次，到 EXT_COLD_SECS 为止（第七轮审查 3）。
                    # 补设 = 枚举一遍系统的音频会话（pycaw），一次约几毫秒：每 0.05 秒一次够快，也不会占满音频线程。
                    # Mac：一律每 EXT_COLD_EVERY_MAC 秒（第八轮审查 3）
                    every = EXT_COLD_EVERY_MAC if mac else (
                        0.0 if ev <= 0.0 and now < self._ext_retry_until else EXT_COLD_EVERY)
                    self._ext_retry_at = now + every
                    if self._ext_session_present(now):   # Mac：tap 打出 ready / 音量行才算（第九轮 / 第十轮审查）
                        self._ext_retry_until = self._ext_cold_until = 0.0
        else:
            try:
                import pygame
                pygame.mixer.music.set_volume(vol * self.music.value * self.sfx_duck.value)
                busy = pygame.mixer.music.get_busy()
            except Exception:
                busy = False
            if not busy and not pb.stopping and not self.pending and not pb.loading and pb.files \
                    and now - pb.started_at > 1.0:
                if pb.song and pb.cfg.phase and not pb.remote:
                    if self._handoff(pb):
                        return
                    self._next_song(pb)
                    if self.current is pb and not pb.song:
                        self._play_file(pb)
                    return
                if pb.until_track_end:
                    self._begin_stop(notify=True)
                else:
                    if pb.cfg.phase and not pb.remote and self._handoff(pb):
                        return                  # 本地文件夹的阶段歌这首放完：阶段变了就换场景
                    pb.idx += 1
                    self._play_file(pb)

        # 切换到新的节点
        if self.pending and self.music.done and self.music.value == 0.0:
            self._start(self.pending)
            return

        if pb.cfg.phase and pb.external and pb.song and pb.track_end and not pb.remote and not pb.stopping \
                and not self.pending and not self._xf_handles(pb):
            # PR D：网易云客户端放的单曲由上面的静音过渡（_xf_tick）接下一首 / 单曲循环；这里只剩 Spotify / Apple Music
            # （提前 0.3 秒）和只后台播放时的网易云（不碰客户端）
            # 单曲循环（塔罗歌 / 单曲场景）：同一首再发一次给网易云，它在这首还没放完时会忽略，所以等它放完再发
            # （原来只有塔罗歌这样等：单曲场景提前 0.3 秒重发被忽略，网易云就自己跳到队列里别的歌，界面却还显示这一首）
            # 只有网易云会忽略重放；Spotify / Apple Music 照旧提前 0.3 秒。_loops 只在快放完时才算（它要复制场景曲目表）
            if now >= pb.track_end - 0.3:
                loop = bool(pb.netease) and self._loops(pb)
                if now >= pb.track_end + (0.5 if loop else -0.3):
                    if self._handoff(pb):
                        return
                    self._next_song(pb)
                    if loop and sys.platform != "win32" and self.current is pb and pb.netease:
                        pb.reloop_at = now + 5    # macOS 没法读网易云在放什么：5 秒后再补发一次（还在放这首时会被忽略，无害）
                        self._mq_sid = pb.song
        if self._rs_check:
            self._rs_tick(now)
        if self._mq_shots and now >= self._mq_shots[0]:
            self._mq_shots.pop(0)
            if self._xf_state == "idle" and not pb.stopping and not self.pending and self._xf_handles(pb) and pb.song \
                    and pb.song == self._mq_sid and not self._no_resend and not self._ext_user_paused(now, self._mq_at):
                from . import netease
                self._rs_arm(pb, now)
                netease.play(*pb.netease)
                self._onset_arm(pb, now, raw=True)
                if not self._np_watch:
                    self._np_watch = [pb.song, now, now + XF_WATCH, 0.0]
            else:
                self._mq_shots = []
        if pb.reloop_at and now >= pb.reloop_at and not pb.stopping and not self.pending:
            pb.reloop_at = 0.0
            if pb.external and pb.netease and pb.netease[0] == "song" and self.current is pb and self._xf_state == "idle" \
                    and not (self._xf_handles(pb) and (self._no_resend or self._ext_user_paused(now, now - 2.0))):
                from . import netease
                if self._xf_handles(pb):
                    self._rs_arm(pb, now)
                netease.play(*pb.netease)
                if self._xf_handles(pb):
                    self._onset_arm(pb, now, raw=True)    # 复审 1(a)：这次被接受了（之前在放别的歌）→ 出声时刻重新定 track_end
                    self._np_watch = [pb.song, now, now + XF_WATCH, 0.0]
        if pb.cfg.phase:
            self._tarot_guard(pb, now)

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
