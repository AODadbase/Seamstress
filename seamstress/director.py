"""决定什么时候放什么。

两类场景：
- 状态场景（“底色”）：大厅、匹配中、BP/载入、峡谷常态，以及对局结束后的胜利/战败。
  由当前阶段决定，一直有效。
- 事件场景：一血、小龙、大龙、团灭、五杀……只在事件发生后短时间内有效。

切歌规则（数字都可以在设置里改）：
1. 阶段变化（大厅 / 匹配 / BP / 进峡谷）马上换：最多等 phase_cut_max_wait（默认 4 秒）找小节开头。
   胜负结算直接切；之后回到大厅 / 开始匹配都不切，让胜负歌放完整首；只有进入选人（BP）才提前切（2.0.3 WS3）。
2. 事件按优先级：比正在放的更重要 → 立刻打断；同级 → 当前这首至少放 min_play_seconds（默认 20 秒）；
   更低 → 等当前事件歌放完。等了 event_max_delay（默认 8 秒）还轮不到就作废。
3. 切换点：大事件（团灭 / 五杀，优先级 ≥ 70）最多等 1.5 秒找小节开头，其他事件最多 3 秒，等不到也照样切。
4. 事件歌放完后直接接回当前阶段的“底色”音乐。
"""
from __future__ import annotations

import logging
import threading
import time

from .config import Config
from .detector import IN_GAME_PHASES, PHASE_TO_MOMENT, Moment

log = logging.getLogger(__name__)

RESULTS = ("victory", "defeat")
MAJOR_PRIORITY = 70      # 团灭、五杀、胜负：大事件，几乎马上切
MAJOR_CUT_WAIT = 1.5     # 大事件最多等这么久找小节开头
EVENT_CUT_WAIT = 3.0     # 其他事件最多等这么久找小节开头
END_PHASES = ("WaitingForStats", "PreEndOfGame", "EndOfGame")
RESULT_CUT_SCENES = ("champ_select", "rift")   # 胜负歌只在进入选人（或直接进游戏）时提前切


class Director:
    def __init__(self, cfg: Config, engine, clock=time.monotonic):
        self.cfg = cfg
        self.engine = engine
        self.clock = clock
        self.lock = threading.RLock()
        self.phase = "None"
        self.loaded = False             # 已经从加载界面进入峡谷
        self.result: str | None = None  # 本局结果（victory / defeat）
        self.event: tuple | None = None  # (moment_id, 发生时间, 说明)
        self.event_base: str | None = None  # 当前事件歌开始时的底色
        self.last_fired: dict[str, float] = {}
        self.manual_stop = False
        self.following = False          # 组队同步：跟随领队时自己不选歌
        self._halt = threading.Event()

    # ---------- 后台循环 ----------
    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="director").start()

    def shutdown(self):
        self._halt.set()

    def _loop(self):
        while not self._halt.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("调度出错")
            self._halt.wait(0.2)

    # ---------- 底色 ----------
    def base_scene(self) -> str | None:
        p = self.phase
        if self.result and (p in IN_GAME_PHASES or p in END_PHASES):
            return self.result
        if p in ("InProgress", "Reconnect"):
            return "rift" if self.loaded else "champ_select"
        if p in END_PHASES:
            return self.result
        return PHASE_TO_MOMENT.get(p)

    def _enabled(self, mid: str | None) -> bool:
        return bool(mid) and mid in self.cfg.moments and self.cfg.moments[mid].enabled

    def _is_event(self, mid: str | None) -> bool:
        return bool(mid) and mid in self.cfg.moments and not self.cfg.moments[mid].phase and mid not in RESULTS

    # ---------- 每 0.2 秒决定一次 ----------
    def tick(self):
        with self.lock:
            g = self.cfg.general
            now = self.clock()
            if self.manual_stop or self.following or self.engine.busy:
                return
            cur = self.engine.current_id
            max_delay = float(g.get("event_max_delay", 8))
            if self.event and now - self.event[1] > max_delay:
                log.info("【%s】排队 %d 秒还没轮到，这次不放了", self.cfg.moments[self.event[0]].name, int(max_delay))
                self.event = None
            base = self.base_scene()
            if not self._enabled(base):
                base = None

            if self.event:
                cand, t_ev, why = self.event
            else:
                cand, t_ev, why = base, None, ""

            if cand is None:
                # 客户端关掉了：停掉阶段音乐
                if cur and self.phase == "None" and not self._is_event(cur):
                    self.engine.stop_music(notify=False)
                return
            if cand == cur:
                self.event = None
                return

            m = self.cfg.moments[cand]
            if cur is None:
                self._play(cand, why, now_mode=True)
                return
            cur_m = self.cfg.moments[cur]
            played = now - self.engine.started_at
            min_play = float(g.get("min_play_seconds", 20))

            # 正在放事件歌：没有新事件、阶段也没变，就让它放完
            if self._is_event(cur) and not self.event and base == self.event_base:
                return

            if t_ev is not None:
                # ---- 事件 ----
                if self._is_event(cur) or cur in RESULTS:
                    if m.priority < cur_m.priority:
                        self._note_block(cand, f"不如正在放的【{cur_m.name}】重要，排队等它放完")
                        return                      # 不如正在放的重要：等它放完（事件过期就作废）
                    if m.priority == cur_m.priority and played < min_play:
                        self._note_block(cand, f"和【{cur_m.name}】同级，当前这首要先放够 {int(min_play)} 秒")
                        return                      # 同级事件接连发生：至少放够 min_play 才换，避免来回切
                major = m.priority >= MAJOR_PRIORITY
                self._play(cand, why, deadline=now + (MAJOR_CUT_WAIT if major else EVENT_CUT_WAIT))
                return

            # ---- 阶段变化（大厅 / 匹配 / BP / 进峡谷 / 结算）----
            if cand in RESULTS:
                self._play(cand, why, now_mode=True)  # 胜负马上切
                return
            if cur in RESULTS and cand not in RESULT_CUT_SCENES:
                self._note_block(cand, "胜负歌放完整首再切（进入选人才提前切）")
                return                              # 回大厅 / 匹配中：胜负歌放完；放完后 tick 自然接回底色
            self._play(cand, "（阶段变化）", deadline=now + float(g.get("phase_cut_max_wait", 4)))

    def _note_block(self, mid: str, why: str):
        """同一个被挡住的原因只记一次日志。"""
        key = (mid, why)
        if getattr(self, "_last_block", None) != key:
            self._last_block = key
            log.info("【%s】暂不切：%s", self.cfg.moments[mid].name, why)

    def _play(self, mid: str, why: str, now_mode: bool = False, deadline: float | None = None, drop: bool = False):
        now = self.clock()
        last = getattr(self, "_last_req", None)
        if last and last[0] == mid and now - last[1] < 3:
            return                      # 刚请求过，音频线程还没来得及处理：别重复请求
        self._last_req = (mid, now)
        m = self.cfg.moments[mid]
        log.info("切换到【%s】%s%s", m.name, why, "" if now_mode else "，等待合适的切换点…")
        self.event_base = self.base_scene()
        if self.event and self.event[0] == mid:
            self.event = None
        if now_mode:
            self.engine.play(m)
        else:
            self.engine.play(m, at_cut=True, deadline=deadline, drop_on_timeout=drop)

    # ---------- 来自 Watcher ----------
    def on_moment(self, mo: Moment):
        with self.lock:
            m = self.cfg.moments.get(mo.id)
            if not m:
                return
            who = {"ally": "我方", "enemy": "敌方"}.get(mo.team or "", "")
            if mo.is_self:
                who = "我自己"
            why = f"（{who}{' ' + mo.detail if mo.detail else ''}）" if (who or mo.detail) else ""
            if mo.id in RESULTS:
                self.result = mo.id
                self.manual_stop = False
                log.info("识别到【%s】", m.name)
                return
            want = m.team
            ok = (want == "any"
                  or (want == "self" and mo.is_self)
                  or (want == "involved" and (mo.is_self or mo.involved))
                  or (want == "ally" and mo.team == "ally")
                  or (want == "enemy" and mo.team == "enemy"))
            if not ok:
                log.info("识别到【%s】%s，不符合设置（%s），不切歌", m.name, why, want)
                return
            if not m.enabled:
                log.info("识别到【%s】%s（已关闭）", m.name, why)
                return
            from .config import moment_shown
            if not moment_shown(self.cfg.general, mo.id):
                log.info("识别到【%s】%s（已隐藏：配乐屏 › 管理场景 里可以打开）", m.name, why)
                return
            has = getattr(self.engine, "has_music", None)
            if has and not has(m):
                log.info("识别到【%s】%s，但这个场景没有设置音乐，不切歌", m.name, why)
                return
            now = self.clock()
            if now - self.last_fired.get(mo.id, -1e9) < m.cooldown:
                return
            if self.event and self.cfg.moments[self.event[0]].priority > m.priority:
                return  # 已经有更重要的事件在等
            self.last_fired[mo.id] = now
            self.event = (mo.id, now, why)
            self.manual_stop = False
            log.info("识别到【%s】%s", m.name, why)

    def on_phase(self, phase: str):
        with self.lock:
            if phase in ("Home", "Lobby", "Matchmaking", "ChampSelect", "None"):
                self.result = None
                self.loaded = False
            if phase != self.phase:
                self.manual_stop = False
            self.phase = phase

    def on_loaded(self, loaded: bool):
        with self.lock:
            self.loaded = loaded
            if loaded:
                log.info("已进入峡谷")

    def resume_moment(self):
        """事件歌放完时要回到的“底色”场景（没有就返回 None，音乐正常结束）。"""
        with self.lock:
            if self.manual_stop or self.following:
                return None
            base = self.base_scene()
            return self.cfg.moments[base] if self._enabled(base) else None

    def on_finished(self, mid: str):
        """一段音乐放完了：下一次 tick 会按当时的阶段选歌。"""

    # ---------- 界面 ----------
    def test(self, mid: str):
        with self.lock:
            log.info("试听【%s】", self.cfg.moments[mid].name)
            self.manual_stop = True     # 试听期间不自动切歌，直到阶段变化或新事件
            self.engine.play(self.cfg.moments[mid], force=True)   # 再点一次试听 = 重新开始（用最新的音乐设置）

    def preview(self, mid: str, sid: str, label: str = ""):
        """2.2 选歌面板：单击一行试听歌曲库里的某一首（不改场景设置）。和"试听"一样，试听期间不自动切歌。"""
        if not sid or mid not in self.cfg.moments:
            return
        with self.lock:
            log.info("试听【%s】「%s」", self.cfg.moments[mid].name, label or sid)
            self.manual_stop = True
            self.engine.play_remote(mid, "song", sid, label)

    def jump(self, mid: str, sid: str):
        """2.4.1 播放列表：在正在放的场景里切到这首（不改场景设置，不停自动切歌）。"""
        if not sid or mid not in self.cfg.moments:
            return
        self.engine.jump(mid, sid)

    def stop(self):
        with self.lock:
            self.manual_stop = True
            self.engine.stop_music(notify=False)

    def pause(self):
        """界面上的“停止”：只是暂停，歌留在原处；暂停期间不自动换歌（阶段变化或新事件除外）。"""
        with self.lock:
            self._was_manual = self.manual_stop
            self.manual_stop = True
            self.engine.pause_music()

    def resume(self):
        with self.lock:
            self.manual_stop = getattr(self, "_was_manual", False)
            self.engine.resume_music()
