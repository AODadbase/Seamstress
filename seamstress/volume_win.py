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


def _emergency_backend(general: dict) -> "WinBackend":
    import comtypes
    comtypes.CoInitialize()
    b = WinBackend(general)
    b._keep_backup = True       # 只还原、不改备份文件：卡住的音频线程之后可能还会再压低音量，备份得留着给下次启动（第四轮审查 8）
    return b


def ext_sounding_now(general: dict, fallback: bool | None = None) -> bool | None:
    """在当前线程单独判断一次网易云在不在放（退出兜底用：音频线程可能卡着，不能借用它的 COM 对象）。
    先问系统媒体控制（media_win）：
    - 读到「在放」→ 返回 True，**音量先不还原**：调用方按完暂停、等渐弱过去再调 ext_restore_now
      （音量可能还压在 0：先还原再按，网易云会以原音量响 1–2 秒——PM：拉到 0 就要绝对安静，第六轮审查 2）；
    - 读到「没在放」→ 按备份还原音量（它没在出声，还原不会响），返回 False；
    - 读不到、播放器音量又很小（< METER_MIN）、调用方给了 fallback（卡住的音频线程记的 _ext_state）→ 按它判断，和上面一样
      （第七轮审查 5：不先还原音量再看音量表——那样网易云会以原音量响出来）；
    - 都没有 → 和以前一样：先按备份把音量还原（压低 / 0 时音量表读成「没在出声」就不会按暂停），再看音量表。"""
    try:
        from . import media_win
        state = media_win.playing(str(general["external_player_process"]).lower())
        b = _emergency_backend(general)
        if state is None and fallback is not None and b._ext_quiet():
            state = bool(fallback)
            log.info("兜底：读不到系统媒体控制，播放器音量很小：按音频线程记的状态判断它%s在放", "" if state else "没")
        if state is True:
            return True
        b._recover_backup()
        if state is False:
            return False
        return b._ext_sounding(0.4)
    except Exception:
        return None


def ext_restore_now(general: dict) -> None:
    """退出兜底：按备份把音量还原（备份文件不动，见 _emergency_backend）。ext_sounding_now 返回 True、按完暂停之后调。"""
    try:
        _emergency_backend(general)._recover_backup()
    except Exception as e:
        log.warning("兜底还原播放器音量失败：%s", e)


class WinBackend:
    def __init__(self, general: dict):
        g = general
        self.lol_names = {n.lower() for n in list(g["game_processes"]) + list(g["client_processes"])}
        self.player = str(g["external_player_process"]).lower()
        self.originals: dict[int, tuple[str, float]] = {}
        # 2.4.1：外部播放器每个音频会话各自的原音量（会话键 → 音量）。网易云可能同时有几个会话，各记各的、各自还原
        self.ext_originals: dict[str, float] = {}
        self._ext_touched = False      # 这次运行里改过播放器的音量（备份里要有它，退出 / 崩溃后还原）
        self._ext_adopted = False      # ext_originals 是从待还原的备份接过来的（会话这会儿还压着）：第九轮审查 4
        self._ext_pending: dict | None = None   # 上次没还原、这次启动时播放器还没开的备份：第一次看到它的会话再还原
        self._ext_other: dict = {}              # 备份里别的播放器的那几条（改过外部播放器设置）：原样留着
        self._ext_saved: dict[str, float] = {}  # 已经写进备份（fsync 过）的原音量：变了才重写，平时拖滑条 / 淡入淡出不写盘
        self._save_fail_until = 0.0             # 备份刚写失败：这之前不再试
        self._pending_poll_at = 0.0             # 待还原的备份：下次去看播放器有没有出现的时间
        self._keep_backup = False               # 退出兜底用的临时对象：不写 / 不删备份文件
        # 播放器现在在不在放（我们最后一次让它处于的状态 + 音频线程每轮的音量表）：音量很小又读不到媒体控制时用。
        # players.py 的「测试播放器」按钮会从界面线程调 ext_play / ext_pause 写它：只是一个 bool 的赋值，最后写的为准，无害
        self._ext_state: bool | None = None
        self._ext_gain_now = 1.0                # 上次设下去的增益（音量表只在 ≥ METER_MIN 时可信）
        self._ext_silent_since: float | None = None   # ext_observe：从什么时候起一直没声
        self._ext_obs_at = 0.0                  # ext_observe：上次看音量表的时间
        self._ext_hold_until = 0.0              # 刚发了播放：这之前没声不算（网易云加载歌曲要一会儿）
        self._ext_own, self._ext_own_at = 0.0, -1e9   # ext_observe：没改过音量时它自己的音量（定时读）
        self._meters: list = []
        self._meters_key = None
        self._meters_at = 0.0
        self._paused_at: float | None = None    # 我们最后一次按暂停的时间（发了播放清掉）：退出时网易云可能还在渐弱（第八轮审查 1）
        self._recover_tries = 0                 # 启动还原：读不到媒体控制时还要再读几次（第八轮审查 2）
        # 进程号 → (进程名（小写）, 创建时间, 上次核对的时间)：补设时不用每次都重新查进程名（第八轮审查 5）；
        # 命中时核对创建时间，进程退出 / 号被复用就重新查（第九轮审查 2）——第十轮审查 4：只有名字是我们要改音量的程序
        # （播放器 / LOL / 备份里别的播放器）每次都核对；别的程序每个进程号最多每秒核对一次（补设每 0.05 秒一次，不用每次都查）
        self._names: dict[int, tuple[str, float, float]] = {}

    def init(self):
        import comtypes
        comtypes.CoInitialize()
        self._recover_backup(pause_playing=True)

    def _sessions(self):
        from pycaw.pycaw import AudioUtilities
        out = []
        names = {}
        now = time.monotonic()
        acted = self._acted_names()
        for s in AudioUtilities.GetAllSessions():
            try:
                pid = s.ProcessId
                if not pid:
                    continue                        # 系统声音（进程号 0）
                if getattr(s, "State", None) == self.SESSION_EXPIRED:
                    continue                        # 进程已经退出的会话（第九轮审查 2）：当它不在了（ext_restore 的 gone / 待还原靠这个）
                cached = self._names.get(pid)
                if cached and cached[0] not in acted and 0 <= now - cached[2] < self.NAME_RECHECK_SECS:
                    names[pid] = cached             # 不是我们要改音量的程序、刚核对过：直接用
                    out.append((s, cached[0], pid))
                    continue
                ctime = self._proc_ctime(pid) if cached else None
                if cached and ctime is not None and cached[1] == ctime:
                    name = cached[0]                # 缓存命中：还是同一个进程（创建时间对得上）
                else:
                    # 第一次见到这个进程 / 缓存里的进程已经退出（号可能被别的进程复用了）：查一次进程名（psutil）。
                    # 进程没了 pycaw 的 Process 是 None：跳过（不能按旧名字把死进程的会话、或复用了号的别的程序当成网易云）
                    p = s.Process
                    if not p:
                        continue
                    name = p.name().lower()
                    try:
                        ctime = p.create_time()
                    except Exception:
                        ctime = None                # 读不到创建时间：不缓存，下次照样查名字
                if ctime is not None:
                    names[pid] = (name, ctime, now)
                out.append((s, name, pid))
            except Exception:
                continue
        self._names = names                         # 只留这次还在的进程
        return out

    SESSION_EXPIRED = 2         # AudioSessionStateExpired：会话所属的进程已经退出
    NAME_RECHECK_SECS = 1.0     # 不是我们要改音量的程序：缓存的进程名最多这么久核对一次创建时间（第十轮审查 4）

    def _acted_names(self) -> set[str]:
        """我们会去改音量的程序名（小写）：外部播放器、LOL、备份里别的播放器（_ext_other_recover）。
        这些程序的缓存每次都核对创建时间：进程号被复用时绝不能把别的程序当成它们去改音量。"""
        out = {self.player} | self.lol_names
        out.update(k[len(self.EXT_KEY):] for k in self._ext_other)
        return out

    @staticmethod
    def _proc_ctime(pid: int) -> float | None:
        """进程的创建时间（校验进程名缓存：进程号被复用时创建时间不同）。进程没了 / 读不到 → None。
        psutil.Process(pid) 构造时本来就要读创建时间（它用这个识别进程），比 .name() 便宜。"""
        try:
            import psutil
            return psutil.Process(pid).create_time()
        except Exception:
            return None

    # ---------- LOL ----------
    def apply_duck(self, value: float, settled_at_full: bool):
        self._ext_pending_poll()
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

    EXT_KEY = "ext:"            # 备份文件里外部播放器那一条的键前缀（"ext:cloudmusic.exe"）：和 LOL 的进程名分开
    EXT_MAX_AGE = 7 * 86400     # 外部播放器的备份最多留 7 天：太久以后再改回去，会把用户自己后来调好的音量覆盖掉
    EXT_SAME = 0.01             # 两个音量差在这以内算同一个值（Windows 存的是 float32，读回来会有很小的误差）
    METER_MIN = 0.05            # 播放器音量低于这个时音量表读不准（读的是调过音量之后的值）：改问系统媒体控制
    SILENT_SECS = 2.0           # ext_observe：音量可信时连续这么久没声 = 没在放（用户自己在网易云里暂停 / 歌单放完）

    @property
    def ext_original(self) -> float | None:
        """兼容旧调用：记下过原音量（= 这次改过 / 准备改播放器音量）时，返回第一个会话的原音量。"""
        return next(iter(self.ext_originals.values()), None)

    def _ext_entry(self) -> dict | None:
        if self.ext_originals and self._ext_touched:
            return {"at": time.time(), "vols": dict(self.ext_originals)}
        return self._ext_pending

    def _save_backup(self) -> bool:
        """LOL 被压低的原音量 + 外部播放器被我们改过的原音量（2.4.1：淡入淡出 / 播放器音量滑条）写进 .volume_backup.json。
        崩溃 / 被强制结束后，下次启动 init → _recover_backup 按它还原：Windows 会记住每个程序的音量，不还原用户会以为播放器坏了。
        格式：LOL 的仍是「进程名: 音量」（2.4.0 读得懂）；外部播放器一条是「ext:进程名: {"at": 时间, "vols": {会话键: 原音量}}」。
        我们只会把播放器音量往下调（原音量 × 0–1），所以只在原音量变了（第一次改、新会话）时写一次，拖滑条 / 淡入淡出不写盘。
        2.4.0 只按会话的进程名查键，"ext:…" 不会和任何进程名相同，它会忽略这条（不报错、不动 LOL 那几条）。
        先写临时文件、fsync、再 os.replace（原子写）：写到一半被杀，留下的仍是上一份完整的备份。调用方先保存、再改音量；
        返回 False = 没写成（杀毒 / 索引占着文件等），调用方这次不改音量，下次再试。"""
        if self._keep_backup:
            return True
        try:
            data: dict = {name: v for name, v in self.originals.values()}
            data.update(self._ext_other)
            e = self._ext_entry()
            if e:
                data[self.EXT_KEY + self.player] = e
            if data:
                tmp = STATE_FILE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, STATE_FILE)
            elif os.path.exists(STATE_FILE):
                os.remove(STATE_FILE)
            return True
        except Exception as e:
            log.warning("保存音量备份失败：%s", e)
            return False

    def _drop_backup(self, why: str):
        log.warning("音量备份文件%s，删掉不用（不改任何音量）", why)
        if self._keep_backup:
            return
        for f in (STATE_FILE, STATE_FILE + ".tmp"):
            try:
                os.remove(f)
            except OSError:
                pass

    def _recover_backup(self, pause_playing: bool = False):
        """启动时：上次没还原的音量（崩溃 / 被结束）还原回去。坏文件（空、半截、不是 JSON、类型不对）→ 记日志、删掉，不改任何音量。
        读会话出错（COM 一时不可用等）→ 文件原样留着，下次启动再试（和 2.4.0 一样）。
        pause_playing（音频线程启动时）：网易云还压在比原来低的音量（音量 0 / 20% 时崩溃）、而且在放 → 直接还原会突然变大声：
        先按暂停，等渐弱过去（FADE_SECS）再还原——不在这里等，交给 _ext_pending_poll 到点还原，不挡住音频线程启动
        （第七轮审查 5、第八轮审查 4）。音量很小、读不到媒体控制（冷启动时第一次读 winrt 常常超时）：先不还原，
        之后的待还原轮询再读几次（RECOVER_TRIES），都读不到才还原（第八轮审查 2）。"""
        if not self._keep_backup:
            try:
                os.remove(STATE_FILE + ".tmp")      # 上次写到一半的临时文件：没换上去，不用
            except OSError:
                pass
        if not os.path.exists(STATE_FILE):
            return
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            self._drop_backup("读不了（%s）" % type(e).__name__)
            return
        if not isinstance(data, dict):
            self._drop_backup("格式不对")
            return
        lol = {k: v for k, v in data.items() if not k.startswith(self.EXT_KEY)}
        try:
            sessions = self._sessions()
            done = []
            for s, name, _ in sessions:
                v = lol.get(name)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1:
                    s.SimpleAudioVolume.SetMasterVolume(float(v), None)
                    done.append(name)
        except Exception as e:
            log.warning("恢复 LOL 音量失败（备份留着，下次启动再试）：%s", e)
            return
        if done:
            log.info("已恢复上次未还原的 LOL 音量（%s）", "、".join(sorted(set(done))))
        for k, v in data.items():                   # 别的播放器（崩溃后改过外部播放器设置）的那条：留着（同样受 7 天限制）
            if k.startswith(self.EXT_KEY) and k != self.EXT_KEY + self.player:
                ok = self._ext_backup_ok(v)
                if ok:
                    self._ext_other[k] = ok
        self._ext_pending = self._ext_backup_ok(data.get(self.EXT_KEY + self.player))
        try:
            if self._ext_pending and pause_playing:
                self._recover_tries = self.RECOVER_TRIES
                self._recover_or_pause()
            elif self._ext_pending:
                self._ext_recover()                 # 播放器开着 → 现在还原；没开 → 留着，之后每 2 秒看一次（apply_duck）
            self._ext_other_recover()
        except Exception as e:
            log.warning("还原外部播放器音量出错（备份留着，之后再试）：%s", e)
            return                                  # 不让启动失败（音频线程会因此起不来）
        self._save_backup()                         # 只剩还在等的那几条（或者删掉文件）

    RECOVER_TRIES = 4          # 启动还原：音量很小又读不到媒体控制时，最多读这么多次（启动一次 + 之后待还原轮询每 2 秒一次，约 6 秒）

    def _recover_or_pause(self):
        """启动还原（以及之后的待还原轮询）：先看要不要先暂停（_ext_pause_before_recover）。
        按了暂停 → 渐弱过去再还原；判断不了、还能再读 → 留着下次轮询再读；其余 → 现在还原（播放器没开就继续等它出现）。"""
        r = self._ext_pause_before_recover() if self._recover_tries > 0 else False
        if r is None:
            self._recover_tries -= 1
            if self._recover_tries > 0:
                log.info("读不到系统媒体控制，先不还原网易云的音量，%.0f 秒后再读", 2.0)
                self._pending_poll_at = time.monotonic() + 2.0
                return
            log.info("一直读不到系统媒体控制：直接还原上次没还原的音量")
        self._recover_tries = 0                 # 只在启动那一刻判断（播放器那时没开：之后它自己出现就照常还原，不去按用户刚放的歌）
        if r is True:
            self._pending_poll_at = time.monotonic() + self.FADE_SECS    # 渐弱过去再还原（apply_duck → _ext_pending_poll）
            return
        self._ext_recover()

    def _ext_lowered_vs(self, items) -> bool:
        """待还原的那条备份里，有会话现在比它的原音量低（还原会变大声）。"""
        vols = self._ext_pending["vols"]
        fallback = min(vols.values())
        if any(k in vols for _, k in items):
            items = [(s, k) for s, k in items if k in vols]
        for s, k in items:
            try:
                if s.SimpleAudioVolume.GetMasterVolume() < vols.get(k, fallback) - self.EXT_SAME:
                    return True
            except Exception:
                return True
        return False

    def _ext_pause_before_recover(self) -> bool | None:
        """启动还原前：播放器开着、现在的音量比备份里的原音量低（还原会变大声）、而且在放 → 按一次暂停，返回 True
        （调用方渐弱过去再还原）。判断在不在放：先问系统媒体控制；读不到时，音量不是很小就看音量表（读得准），
        音量很小（< METER_MIN）就返回 None（调用方过一会儿再读，第八轮审查 2）。
        播放器没开 / 不比原音量低 / 没在放 → False（马上还原，和以前一样）。"""
        try:
            items = self._ext_items_raw()
            if not items or not self._ext_lowered_vs(items):
                return False
            quiet = self._ext_quiet()
            from . import media_win
            state = media_win.playing(self.player)
            if state is None:
                if quiet:
                    return None
                state = self._ext_sounding(0.4)
            if state is not True:
                return False
        except Exception:
            return False
        log.info("网易云还压在比原来小的音量、正在放：先暂停，渐弱过去再还原上次没还原的音量")
        press_play_pause()
        self._ext_state = False
        self._paused_at = time.monotonic()
        return True

    def _ext_backup_ok(self, ext) -> dict | None:
        if ext is None:
            return None
        try:
            at = float(ext["at"])
            vols = {str(k): float(v) for k, v in ext["vols"].items()}
        except Exception:
            log.warning("外部播放器的音量备份格式不对，丢掉")
            return None
        vols = {k: v for k, v in vols.items() if 0 <= v <= 1}
        if not vols:
            return None
        if not (0 <= time.time() - at <= self.EXT_MAX_AGE):
            log.info("外部播放器的音量备份已超过 7 天（或时间不对），丢掉，不再还原")
            return None
        return {"at": at, "vols": vols}

    def _ext_recover(self) -> bool:
        """把等着还原的外部播放器音量设回去。播放器没开 → False（继续等）。
        - 会话键对得上：按它自己的原音量；对不上（播放器重开过，Windows 记住的是被我们改过的音量）：按备份里最小的那个原音量。
          只要有一个对得上，就只动对得上的（别的会话可能本来就正常）。
        - 现在已经等于原音量：不动。
        - 现在比原音量还高：我们只会往下调，这是用户后来自己调的 → 不覆盖。
          （比原音量低的一律当成我们压的还原——分不出用户是不是又往下调过，宁可还原，也不让网易云一直停在被压低的音量。）"""
        if not self._ext_pending:
            return True
        items = self._ext_items_raw()
        if not items:
            return False
        if not self._ext_recover_items(items):
            return False
        self._ext_pending = None
        self._save_backup()
        return True

    def _ext_recover_items(self, items) -> bool:
        p = self._ext_pending
        vols = p["vols"]
        fallback = min(vols.values())       # 键对不上时按最小的原音量：不会比用户原来的任何一个会话更响
        if any(k in vols for _, k in items):
            items = [(s, k) for s, k in items if k in vols]
        n = kept = 0
        for s, key in items:
            want = vols.get(key, fallback)
            try:
                vol = s.SimpleAudioVolume
                cur = vol.GetMasterVolume()
                if abs(cur - want) <= 1e-3:
                    continue
                if cur > want + self.EXT_SAME:
                    kept += 1               # 用户在这期间自己调高了：以用户为准
                    continue
                vol.SetMasterVolume(want, None)
                n += 1
            except Exception as e:
                log.warning("还原外部播放器音量失败：%s", e)
                return False                        # 下次再试（备份还在）
        log.info("已还原上次没还原的 %s 音量（%d 个会话：改了 %d 个，用户调高过的 %d 个没动）", self.player, len(items), n, kept)
        return True

    # ---------- 外部播放器 ----------
    @staticmethod
    def _skey(s, pid) -> str:
        """会话键：进程号 + 会话实例标识（同一个进程可能有几个会话）。读不到实例标识就只用进程号。"""
        try:
            iid = s.InstanceIdentifier
        except Exception:
            iid = None
        return "%s|%s" % (pid, iid or "")

    def _ext_pending_poll(self):
        """上次没还原、播放器那时没开的备份：音频线程每 ≤ 1 秒扫一次（apply_duck），播放器一出现就还原——
        不管这次是不是由 Seamstress 来放网易云（第四轮审查 2）。最多每 2 秒试一次。"""
        if not (self._ext_pending or self._ext_other_pending()):
            return
        now = time.monotonic()
        if now < self._pending_poll_at:
            return
        self._pending_poll_at = now + 2.0
        old = lambda e: not (0 <= time.time() - float(e.get("at", 0)) <= self.EXT_MAX_AGE)   # 开着很多天：超过 7 天的也丢掉
        if self._ext_pending and old(self._ext_pending):
            self._ext_pending = None
            self._save_backup()
        for k in [k for k, e in self._ext_other.items() if old(e)]:
            del self._ext_other[k]
            self._save_backup()
        try:
            if self._ext_pending and self._recover_tries > 0:
                self._recover_or_pause()            # 启动时读不到媒体控制：再读一次（第八轮审查 2）
            elif self._ext_pending:
                self._ext_recover()
            self._ext_other_recover()
        except Exception as e:
            log.debug("待还原的播放器音量这次没还原成：%s", e)

    def _ext_other_pending(self) -> bool:
        return bool(self._ext_other)

    def _ext_other_recover(self):
        """备份里别的播放器的那几条（崩溃后在设置里换了外部播放器）：照样等它的进程出现再还原（第四轮审查 5）。"""
        for k in list(self._ext_other):
            name = k[len(self.EXT_KEY):]
            items = [(s, self._skey(s, pid)) for s, n, pid in self._sessions() if n == name]
            if not items:
                continue
            saved = self._ext_pending, self.player
            self._ext_pending, self.player = self._ext_other[k], name
            try:
                done = self._ext_recover_items(items)
            finally:
                self._ext_pending, self.player = saved
            if done:
                del self._ext_other[k]
                self._save_backup()

    def _ext_items_raw(self):
        return [(s, self._skey(s, pid)) for s, name, pid in self._sessions() if name == self.player]

    def _ext_items(self):
        """外部播放器的会话 [(会话, 键)]（马上要改它们的音量）。还有上次没还原的备份时：直接接过备份里的原音量
        （第九轮审查 4：不先还原再压下去——启动还原还在等渐弱 / 等媒体控制时开始放网易云，先还原会以原音量响一下）。"""
        if self._ext_pending:
            items = self._ext_items_raw()
            if not items or not self._ext_adopt(items):
                return []       # 播放器没开 / 读会话出错：先别碰它，不然会把还压着的音量当原音量记下（第三轮审查 2）
            return items
        return self._ext_items_raw()

    def _ext_adopt(self, items) -> bool:
        """把待还原的备份（_ext_pending）接过来当这些会话的原音量（ext_originals），记成改过（_ext_touched），丢掉待还原那条。
        和 _ext_recover_items 同样的规则：会话键对得上按它自己的原音量；对不上（播放器重开过）按备份里最小的那个；
        只要有一个对得上，对不上的那几个按它们现在的音量（本来就正常）；现在比原音量还高 = 用户后来自己调高的，以现在的为准。
        备份文件里原来那条（同样的原音量）留到下一次往下调时由 _ext_apply 重写（先写后改）：中途崩溃照样按原音量还原；
        停止 / 退出时 ext_restore 按 ext_originals 设回真正的原音量。"""
        vols = self._ext_pending["vols"]
        fallback = min(vols.values())
        matched = any(k in vols for _, k in items)
        adopted = {}
        try:
            for s, key in items:
                if key in self.ext_originals:
                    continue
                cur = s.SimpleAudioVolume.GetMasterVolume()
                if matched and key not in vols:
                    want = cur
                else:
                    want = vols.get(key, fallback)
                    if cur > want + self.EXT_SAME:
                        want = cur          # 用户在这期间自己调高了：以用户为准
                adopted[key] = want
        except Exception as e:
            log.warning("读外部播放器音量失败（备份留着，之后再试）：%s", e)
            return False
        log.info("开始放 %s 时上次的音量还没还原：直接按备份里的原音量接着调（%d 个会话），不先还原", self.player, len(adopted))
        self.ext_originals.update(adopted)
        self._ext_touched = self._ext_adopted = True
        self._ext_saved = {}                # 下次往下调之前按 ext_originals 重写备份
        self._ext_pending = None
        self._recover_tries = 0             # 不用再等媒体控制 / 渐弱后还原了
        return True

    def _ext(self):
        """只读音量表 / 状态用（不改音量）：不必等待还原，直接看所有会话（第四轮审查 3：还原出错时不能读成「没在出声」而漏按暂停）。"""
        return [s for s, _ in self._ext_items_raw()]

    def _ext_note(self, items) -> bool:
        """记下会话的原音量。返回有没有新记的会话。
        已经在改音量时（_ext_touched）新冒出来的会话：Windows 给新会话的是这个程序上一次的音量 = 我们压低后的值，不能当原音量 →
        用同一进程已记的原音量，没有就用已记的最小值（审查 PR B 阻断 2；不比用户任何一个会话更响）。
        放歌中用户在音量合成器里改了网易云：不去猜（低增益下反推会放大误差，见审查第二轮 7），下一次设增益时按我们的值盖回去——
        这个音量现在由播放条上的滑块管。"""
        new = False
        for s, key in items:
            if key in self.ext_originals:
                continue
            if self._ext_touched and self.ext_originals:
                pid = key.split("|", 1)[0]
                same = [v for k, v in self.ext_originals.items() if k.split("|", 1)[0] == pid]
                self.ext_originals[key] = same[0] if same else min(self.ext_originals.values())   # 不比用户任何一个会话更响
            else:
                self.ext_originals[key] = s.SimpleAudioVolume.GetMasterVolume()
            new = True
        return new

    def _ext_apply(self, items, gain: float) -> bool:
        """把每个会话设成 原音量 × gain（只会往下调）。第一次往下调 / 有新会话的原音量还没写进备份 → 先写（fsync），写不成这次不改
        （淡入时 prepare 的那次没写成：从原音量开始放，等写成了再按淡入进度压下去——宁可响一点，也不留下没有备份的低音量）。"""
        if abs(gain - 1.0) > 1e-6 and not self._ext_touched:
            self._ext_touched = True
        # 只有往下调才需要先有备份；设回原音量（还原）永远不等备份（第三轮审查 1：还原时写备份失败不能挡住还原）
        if self._ext_touched and gain < 1.0 - 1e-6 and self._ext_saved != self.ext_originals:
            now = time.monotonic()
            if now < self._save_fail_until:
                return False                        # 刚写失败过：1 秒内不再试（不每轮都开文件、刷日志）
            if not self._save_backup():
                self._save_fail_until = now + 1.0
                if self._ext_saved == {} and not self._ext_adopted:
                    self._ext_touched = False       # 一次都没写成：当没改过，下次再试
                    # （接过备份的原音量时不能这样：会话还压在上次的低音量，备份里这条得一直留着，第九轮审查 4）
                return False
            self._save_fail_until = 0.0
            self._ext_saved = dict(self.ext_originals)
        for s, k in items:
            s.SimpleAudioVolume.SetMasterVolume(max(0.0, min(1.0, self.ext_originals[k] * gain)), None)
        if items:
            self._ext_gain_now = gain
            if self._ext_adopted and gain >= 1.0 - 1e-6:
                # 接过来的原音量已经设回去了（= 那次待还原做完了）：和没改过一样，备份里那条删掉（第九轮审查 4）
                self._ext_adopted = self._ext_touched = False
                self._ext_saved = {}
                self._save_backup()
        return True

    def ext_prepare(self, gain: float = 0.0) -> bool:
        """开始放之前把播放器音量一步设成开始时的增益（每个会话 = 原音量 × gain）。返回它是否已经在播放。
        gain = 0：淡入（从 0 开始）；< 1：不淡入淡出、播放器音量 < 100% → 直接设成目标（第十轮审查 1：不先压到 0 再设目标，
        网易云已经在放时那样会断几毫秒）。先记下原音量（原子写备份）再往下调：中途崩溃下次启动能还原；备份写不成这次不改。
        gain = 1：不碰播放器音量；只有刚接过待还原备份的原音量（会话还压在上次的低音量）时设回原音量（第九轮审查 4）。
        接过备份时也是从压着的音量直接设到原音量 × gain，不会先以原音量响一下。"""
        adopting = bool(self._ext_pending)
        items = self._ext_items()
        self._ext_note(items)
        if items and (gain < 1.0 - 1e-6 or (adopting and not self._ext_pending)):
            self._ext_apply(items, max(0.0, min(1.0, gain)))
        playing = any(s.State == 1 for s, _ in items)
        if items:
            self._ext_state = playing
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

    def _press_until(self, want_sound: bool) -> bool:
        """播放/暂停是同一个切换键：先看现在的状态，需要才按，只按一次。
        音量表读的是调过音量之后的值：播放器音量被压得很小（滑条调到 < 5% / 淡入刚开始）时会读成「没在出声」，
        暂停就不按、继续反而按成暂停（审查 PR B 阻断 1）。这时不靠音量表（也不为了读它把音量抬起来出声——PM：拉到 0 就要绝对安静）：
        先问系统媒体控制（media_win），读不到就按我们自己记的上一次状态；都没有才按一次（和读不到音量表时一样）。"""
        if self._ext_quiet():
            from . import media_win
            state = media_win.playing(self.player)
            how = "系统媒体控制"
            if state is None:
                state, how = self._ext_state, "上次记的状态"
            if state is not None:
                log.info("播放器音量很小，按%s判断它%s在放", how, "" if state else "没")
        else:
            state = self._ext_sounding()
        pressed = state != want_sound     # 读不到状态（None）：只能按一次
        if want_sound:
            self._paused_at = None
        if pressed:
            # 只按一次。不要“没生效再补按”：网易云暂停时声音会渐弱一小会儿，补按会把它又按成播放
            press_play_pause()
            if not want_sound:
                self._paused_at = time.monotonic()
        else:
            log.info("播放器已经是%s状态，不用按键", "播放" if want_sound else "暂停")
        self._ext_state = want_sound
        self._ext_silent_since = None
        if want_sound:
            self._ext_hold_until = time.monotonic() + 3.0     # 刚继续：开头几秒没声不算「没在放」
        return pressed

    def _ext_quiet(self) -> bool:
        """播放器有会话、而且全都被压到 METER_MIN 以下（音量表读不准）。"""
        try:
            vols = [s.SimpleAudioVolume.GetMasterVolume() for s, _ in self._ext_items_raw()]
        except Exception:
            return False
        return bool(vols) and max(vols) < self.METER_MIN

    def ext_play(self):
        self._press_until(True)

    def ext_pause(self) -> bool:
        """返回有没有按（False = 它本来就没在放，没按）。"""
        return self._press_until(False)

    def ext_sent_play(self):
        """我们刚让播放器放了东西（发了网易云链接 / Spotify 等的播放指令）。"""
        self._ext_state = True
        self._paused_at = None
        self._ext_silent_since = None
        self._ext_hold_until = time.monotonic() + 3.0

    def ext_observe(self, level: float, now: float):
        """音频线程每轮读到的播放器峰值（_tick 里本来就在读，不多读）：让 _ext_state 跟上用户自己在网易云里暂停 / 继续、
        歌放完自己停了这些我们不知道的变化（第六轮审查 3）。只在设下去的音量 ≥ METER_MIN 时算数（太小音量表读成没声）：
        有声 → 在放；连续 SILENT_SECS 秒没声 → 没在放。"""
        if self.ext_originals:
            vol = self._ext_gain_now * max(self.ext_originals.values())
        else:                                       # 没改过它的音量：看它自己的音量（用户可能本来就调得很小），最多每 2 秒读一次
            if now - self._ext_own_at > 2.0:
                self._ext_own_at = now
                try:
                    self._ext_own = max((s.SimpleAudioVolume.GetMasterVolume() for s, _ in self._ext_items_raw()), default=0.0)
                except Exception:
                    self._ext_own = 0.0
            vol = self._ext_own
        if vol < self.METER_MIN or now - self._ext_obs_at > 1.0:
            self._ext_silent_since = None           # 音量不可信 / 中间断过（暂停、换成本地音乐）：重新计时
        self._ext_obs_at = now
        if vol < self.METER_MIN:
            return
        if level > 0.003:
            self._ext_state = True
            self._ext_silent_since = None
        elif now >= self._ext_hold_until:
            if self._ext_silent_since is None:
                self._ext_silent_since = now
            elif now - self._ext_silent_since >= self.SILENT_SECS:
                if self._ext_state is not False:
                    log.info("播放器已经 %.0f 秒没声音：记成没在放", self.SILENT_SECS)
                self._ext_state = False

    pause_sent = False             # 退出时已经发过暂停键（兜底看到就不再按，免得按回播放）
    FADE_SECS = 1.5                # 网易云暂停后声音会渐弱一会儿：过了这段再复查

    def ext_pause_verified(self):
        """退出时用：按暂停（先确认它在放才按，只按一次），过了渐弱期再复查；还一直有声就写警告日志。

        不补按：_ext_sounding 一读到声音就返回 True，渐弱中补按会把网易云按回播放（见 _press_until 的注释）。
        也不把它的音量调成 0：Windows 会记住应用音量，用户下次自己开网易云会以为坏了。
        音量很小（< METER_MIN，比如用户原来的音量就这么小）：音量表读不准，走 _press_until 的安静判断（不抬音量），不复查。
        按了键就等渐弱期过去再返回（两条路都是）：调用方（_hard_restore）接着就还原音量，渐弱的尾巴不能以原音量响出来（第七轮审查 4）。"""
        if self._ext_quiet():
            self.pause_sent = True
            if self._press_until(False):
                time.sleep(self.FADE_SECS)
            return
        state = self._ext_sounding()
        if state is False:
            log.info("播放器已经没在出声，不用按暂停")
            return
        self.pause_sent = True
        press_play_pause()
        self._paused_at = time.monotonic()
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

    def ext_lowered(self) -> bool:
        """我们现在把播放器音量压在原音量以下（退出关网易云前要不要等渐弱，第八轮审查 8）。"""
        return bool(self.ext_originals) and self._ext_touched and self._ext_gain_now < 1.0 - 1e-6

    def ext_set_gain(self, gain: float) -> bool:
        """每个会话 = 它自己的原音量 × gain。第一次见到的会话先记原音量；要改成非 1 之前先把原音量写进备份。
        返回 False = 要往下调、但音量备份写不成，这次没改音量（PR D：调用方这次切歌就不静音）；其余 True
        （包括播放器现在没有会话——没在出声，不用压）。"""
        items = self._ext_items()
        self._ext_note(items)
        if not self.ext_originals:
            return True
        return self._ext_apply(items, gain) is not False

    def ext_restore(self):
        live = {k for _, k in self._ext_items_raw()} if self._ext_touched else set()
        self.ext_set_gain(1.0)
        gone = {k: v for k, v in self.ext_originals.items() if k not in live}
        if self._ext_touched and gone:
            # 改过音量的会话已经没了（播放器中途关掉 / 重开）：Windows 记住的是被我们改过的音量 → 留一条待还原，下次看到它的会话再设回去。
            # 记全部会话的原音量（不只没了的）：还活着的会话键对得上、已经是原音量会跳过，也不会被按别的会话的原音量抬高（第五轮审查 1）
            self._ext_pending = {"at": time.time(), "vols": dict(self.ext_originals)}
        self.ext_originals = {}
        self._ext_saved = {}
        self._ext_adopted = False
        if self._ext_touched:
            self._ext_touched = False
            self._save_backup()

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
