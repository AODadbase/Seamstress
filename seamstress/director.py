"""决定什么时候放什么。

两类场景：
- 状态场景（“底色”）：大厅、匹配中、BP/载入、峡谷常态，以及对局结束后的胜利/战败。
  由当前阶段决定，一直有效。
- 事件场景：一血、小龙、大龙、团灭、五杀……只在事件发生后短时间内有效。

切歌规则（数字都可以在设置里改；2.4.2「歌尽量放完」，George 2026-12-22）：
1. 阶段变化（大厅 / 匹配 / BP / 进峡谷，以及从胜负结算出去）不打断正在放的歌：记下目标场景，
   这首放到结尾时直接接目标场景的歌（中途一闪而过的场景，比如 10 秒的匹配，自然被跳过）。
   等了 phase_cut_max_wait（默认 180 秒）还没放完，或者不知道歌什么时候结束，就在小节开头切。
   胜负歌：回大厅 / 匹配都不限时，放完整首；进入选人（或直接进游戏）才开始计 180 秒。
   新场景里也有正在放的这首：马上换场景、歌接着放（不打断）。
2. 立刻打断的只有大事件：团灭 / 五杀（优先级 ≥ 70）和胜利 / 战败结算。
3. 其他事件（一血、小龙、大龙、多杀……）不打断任何正在放的歌（阶段歌、事件歌、胜负歌都一样）：排队到这首放完，
   事件发生后 60 秒内还在同一局就放，过了就作废；排队只留最新一个。例外：不知道阶段歌什么时候结束（整张歌单 /
   别的播放器的队列）或者正暂停着，小事件照旧马上放，免得永远不响。
   大事件之间按优先级：同级至少放 min_play_seconds（默认 20 秒）；被更重要的歌挡住时最多排 event_max_delay（默认 8 秒）。
4. 切换点：大事件最多等 1.5 秒找小节开头，其他最多 3 秒，等不到也照样切。
5. 事件歌放完后接排队的事件，没有就接回当前阶段的“底色”音乐。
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
RESULT_CUT_SCENES = ("champ_select", "rift")   # 胜负歌只在进入选人（或直接进游戏）时才开始计时
MINOR_QUEUE_SECS = 60.0  # 小事件排队等当前歌放完：最多 60 秒
BAR_CUT_WAIT = 4.0       # 阶段等满上限后，最多再等这么久找小节开头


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
        self.hold: tuple | None = None  # (目标场景, 开始计时的时间)：阶段变了，等当前这首放完
        self._paused_at: float | None = None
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
    def _major(self, mid: str) -> bool:
        return self.cfg.moments[mid].priority >= MAJOR_PRIORITY

    def _event_expired(self, now: float) -> bool:
        if not self.event:
            return False
        mid, t_ev, _ = self.event
        limit = float(self.cfg.general.get("event_max_delay", 8)) if self._major(mid) else MINOR_QUEUE_SECS
        return now - t_ev > limit

    def tick(self):
        with self.lock:
            g = self.cfg.general
            now = self.clock()
            if self.following:
                self.hold = None                    # 跟着领队：自己的等待作废，不跟完就马上切
                return
            if self.manual_stop or self.engine.busy:
                return
            if self._paused_at is not None and not self._engine_paused():
                self._paused_at = None              # 暂停后换了阶段、新歌已经在放（没按"继续"）：暂停时间作废
            cur = self.engine.current_id
            if self._event_expired(now):
                mid = self.event[0]
                log.info("【%s】排队太久还没轮到，这次不放了", self.cfg.moments[mid].name)
                self.event = None
            base = self.base_scene()
            if not self._enabled(base):
                base = None

            if base in RESULTS and cur not in RESULTS:
                self.event, self.hold = None, None
                self._play(base, "", now_mode=True)  # 胜负马上切（排着的事件都作废）
                return

            if self.event and self._tick_event(cur, now):
                return

            cand = base
            if cand is None:
                self.hold = None
                # 客户端关掉了：停掉阶段音乐
                if cur and self.phase == "None" and not self._is_event(cur):
                    self.engine.stop_music(notify=False)
                return
            if cand == cur:
                self.hold = None
                return
            m = self.cfg.moments[cand]
            if cur is None:
                self.hold = None
                self._play(cand, "", now_mode=True)
                return

            # 正在放事件歌：阶段没变就让它放完（放完 resume_moment 接回底色）
            if self._is_event(cur) and base == self.event_base:
                return

            # ---- 阶段变化（大厅 / 匹配 / BP / 进峡谷 / 从结算出去）：等当前这首放完 ----
            cont = getattr(self.engine, "continues", None)
            ck = getattr(self, "_cont_check", None)
            if cont and (ck is None or ck[0] != (cand, cur) or now - ck[1] >= 5):
                # 问引擎"新场景里有没有正在放的这首"（可能要读网易云窗口标题）：同一对场景 5 秒问一次，不每 0.2 秒都问
                self._cont_check = ((cand, cur), now)
                same = cont(m)
            else:
                same = False
            if same:
                self.hold = None                    # 新场景里也有这首：马上换场景，歌接着放
                self._play(cand, "（阶段变化，同一首接着放）", deadline=now + BAR_CUT_WAIT)
                return
            if cur in RESULTS and cand not in RESULT_CUT_SCENES:
                self.hold = None
                self._note_block(cand, "胜负歌放完整首再切")
                return                              # 回大厅 / 匹配中：不限时，放完后 resume_moment 接回底色
            if self._engine_paused():
                self.hold = None                    # 暂停着（又换了阶段）：没有在响的歌要保住，直接换
                self._play(cand, "（暂停中换了阶段）", now_mode=True)
                return
            if self.hold is None:
                self.hold = (cand, now)
            elif self.hold[0] != cand:
                self.hold = (cand, self.hold[1])    # 目标又变了（匹配 → BP）：计时不重来
            cap = float(g.get("phase_cut_max_wait", 180))
            waited = now - self.hold[1]
            if waited >= cap:
                self.hold = None
                self._play(cand, f"（当前这首等了 {int(cap)} 秒还没放完，在小节开头切）", deadline=now + BAR_CUT_WAIT)
                return
            self._note_block(cand, f"等【{self.cfg.moments[cur].name}】这首放完再切（最多 {int(cap)} 秒）")

    def _engine_paused(self) -> bool:
        return bool(getattr(self.engine, "paused", False))

    def _end_known(self) -> bool:
        fn = getattr(self.engine, "end_known", None)
        try:
            return bool(fn()) if fn else True
        except Exception:
            return True

    def _tick_event(self, cur: str | None, now: float) -> bool:
        """处理排着的事件。返回 True = 这次 tick 到此为止；False = 接着按阶段底色处理。"""
        cand, t_ev, why = self.event
        if cand == cur:
            self.event = None
            return True
        m = self.cfg.moments[cand]
        if cur is None:
            self._play(cand, why, now_mode=True)
            return True
        cur_m = self.cfg.moments[cur]
        major = self._major(cand)
        if self._is_event(cur) or cur in RESULTS:
            if not major:
                # 小事件也不打断事件歌 / 胜负歌：排到它放完（resume_moment 接上），60 秒内、同一局、只留最新
                self._note_block(cand, f"不打断正在放的【{cur_m.name}】，排队等它放完")
                return True
            if m.priority < cur_m.priority:
                self._note_block(cand, f"不如正在放的【{cur_m.name}】重要，排队等它放完")
                return True                     # 等它放完（resume_moment 会接上排队的事件；过期就作废）
            played = now - self.engine.started_at
            min_play = float(self.cfg.general.get("min_play_seconds", 20))
            if m.priority == cur_m.priority and played < min_play:
                self._note_block(cand, f"和【{cur_m.name}】同级，当前这首要先放够 {int(min_play)} 秒")
                return True
        elif not major and not self._engine_paused() and self._end_known():
            # 正在放阶段歌：小事件不打断，排到这首放完（handoff_moment 接上），60 秒内没轮到就作废。
            # 不知道这首什么时候结束（整张歌单 / 别的播放器的队列）或者正暂停着：等不到"放完"，照旧马上放
            self._note_block(cand, f"不打断正在放的【{cur_m.name}】，排队等这首放完")
            return False
        self.hold = None
        self._play(cand, why, deadline=now + (MAJOR_CUT_WAIT if major else EVENT_CUT_WAIT))
        return True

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
                self.event = None               # 一局结束：排着的事件都作废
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
            if self.event and self._major(self.event[0]) and self.cfg.moments[self.event[0]].priority > m.priority:
                return  # 已经有更重要的大事件在等（小事件排队只留最新一个）
            self.last_fired[mo.id] = now
            self.event = (mo.id, now, why)
            self.manual_stop = False
            log.info("识别到【%s】%s", m.name, why)

    def on_phase(self, phase: str):
        with self.lock:
            if phase in ("Home", "Lobby", "Matchmaking", "ChampSelect", "None"):
                self.result = None
                self.loaded = False
                self.event = None               # 不在对局里了：排着的事件只在同一局里有效
            if phase != self.phase:
                self.manual_stop = False
            self.phase = phase

    def on_loaded(self, loaded: bool):
        with self.lock:
            self.loaded = loaded
            if loaded:
                log.info("已进入峡谷")

    def _next_moment(self, cur_id: str | None):
        """当前这首放完时接什么：排着的事件（还没过期）优先，其次当前阶段的“底色”。"""
        if self.manual_stop or self.following:
            return None
        now = self.clock()
        if self._event_expired(now):
            self.event = None
        base = self.base_scene()
        if self.event and self.event[0] != cur_id:
            mid, _, why = self.event
            self.event = None
            self.event_base = base
            self.hold = None
            log.info("当前这首放完，接排队的【%s】%s", self.cfg.moments[mid].name, why)
            return self.cfg.moments[mid]
        if not self._enabled(base):
            return None
        self.hold = None
        return self.cfg.moments[base]

    def resume_moment(self):
        """事件歌 / 胜负歌放完时要接的场景（没有就返回 None，音乐正常结束）。"""
        with self.lock:
            return self._next_moment(None)

    def handoff_moment(self, cur_id: str):
        """阶段歌这一首放完了（音频线程在接同场景下一首之前问）：要换到别的场景就返回它，不换返回 None。"""
        with self.lock:
            if self.manual_stop or self.following:
                return None
            if not self.event and self.base_scene() == cur_id:
                return None
            m = self._next_moment(cur_id)
            return m if m is not None and m.id != cur_id else None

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
        if getattr(self, "hold", None):
            with self.lock:
                if self.hold:
                    self.hold = (self.hold[0], self.clock())   # 自己点的这首：等换场景的上限从现在重新算
        self.engine.jump(mid, sid)

    def stop(self):
        with self.lock:
            self.manual_stop = True
            self.engine.stop_music(notify=False)

    def pause(self):
        """界面上的“停止”：只是暂停，歌留在原处；暂停期间不自动换歌（阶段变化或新事件除外）。"""
        with self.lock:
            self._was_manual = self.manual_stop
            if self._paused_at is None:
                self._paused_at = self.clock()
            self.manual_stop = True
            self.engine.pause_music()

    def resume(self):
        with self.lock:
            self.manual_stop = getattr(self, "_was_manual", False)
            if self._paused_at is not None and self.hold:
                shift = self.clock() - max(self._paused_at, self.hold[1])   # 暂停的时间不算等待（暂停中才开始等的只扣开始之后那段）
                if shift > 0:
                    self.hold = (self.hold[0], self.hold[1] + shift)
            self._paused_at = None
            self.engine.resume_music()
