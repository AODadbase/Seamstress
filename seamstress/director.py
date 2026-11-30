"""决定什么时候放什么。

两类场景：
- 状态场景（“底色”）：大厅、匹配中、BP/载入、峡谷常态，以及对局结束后的胜利/战败。
  由当前阶段决定，一直有效。
- 事件场景：一血、小龙、大龙、团灭、五杀……只在事件发生后短时间内有效。

切歌规则（都可在 config.toml 的 [general] 里调）：
1. 一首歌至少放 min_play_seconds（默认 60 秒）才允许切走，避免短时间内疯狂换歌；
   放完（或放满时长）后，再按当时所处的阶段选歌。
2. 事件发生后，必须在 event_max_delay（默认 10 秒）内等到合适的切换点才切，否则这次不切。
3. 切换点：实时分析正在播放的声音，在小节开头或停顿处切换（分析不出节奏时直接切）。
4. 事件歌放完后回到当前阶段的“底色”音乐。
"""
from __future__ import annotations

import logging
import threading
import time

from .config import Config
from .detector import IN_GAME_PHASES, PHASE_TO_MOMENT, Moment

log = logging.getLogger(__name__)

RESULTS = ("victory", "defeat")
END_PHASES = ("WaitingForStats", "PreEndOfGame", "EndOfGame")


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
            if self.manual_stop or self.engine.busy:
                return
            cur = self.engine.current_id
            max_delay = float(g.get("event_max_delay", 10))
            if self.event and now - self.event[1] > max_delay:
                log.info("【%s】已经过去 %d 秒仍不能切歌，这次不切", self.cfg.moments[self.event[0]].name, int(max_delay))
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

            # 正在放事件歌：没有新事件、阶段也没变，就让它放完
            if self._is_event(cur) and not self.event and base == self.event_base:
                return
            # 新事件不如正在放的事件重要
            if self.event and self._is_event(cur) and m.priority < self.cfg.moments[cur].priority:
                return

            if now - self.engine.started_at < float(g.get("min_play_seconds", 60)):
                return  # 当前这首放得还不够久

            if t_ev is not None:
                self._play(cand, why, deadline=t_ev + max_delay, drop=True)
            else:
                self._play(cand, "（阶段变化）", deadline=now + float(g.get("phase_cut_max_wait", 20)))

    def _play(self, mid: str, why: str, now_mode: bool = False, deadline: float | None = None, drop: bool = False):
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
            if self.manual_stop:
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
            self.engine.play(self.cfg.moments[mid])

    def stop(self):
        with self.lock:
            self.manual_stop = True
            self.engine.stop_music(notify=False)
