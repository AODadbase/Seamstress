"""押注小窗（R-007 PR D1）：组排进入选人、押注开盘时，在客户端旁边弹一个 304×368 的小窗，直接下注；开局自动收起。

押注逻辑一行不改（party.py / coins.py / bets.py 只调用）：这里多出来的只有「撤回期」——点了筹码先在这里放 1.5 秒（UNDO_SECS），
可以再点一次撤回；到点才调 `PartySync.bet_place`。撤回期放在后端而不是页面里：窗口在开局时会被销毁，页面里的计时器会无声消失；
后端持有就能保证「到点要么发出、要么明确作废」，也能用假时钟测（SCOPE §4.3）。

规则（PM RULING-prD1）：
- 用户看得到确认的注才算数：窗口以任何方式消失时（开局、点 ×、选人取消、关掉设置、退出程序），还在撤回期里的注一律作废、
  不发、不扣币，主窗口弹一条提示（`note`，app 的 state 带出去；退出程序时写进 bets_mini_note.json，下次启动再提示）。
- 借币确认（loan_confirm 开、余额不够）点「借入并押」= 已经确认过一次，直接发，不走撤回期（第 5 条）。
- 「已锁定」只在 bet_state() 真是 locked 时出现；小窗在 GameStart 就收起（比中转锁定早），这时只写「已开局」（追加 C）。
- 推送不轮询（第 7 条）：窗口开着时 `watch` 循环每 250ms 在进程内算一次状态摘要，变了才 evaluate_js 推给页面；
  页面只在加载、点按钮、悬停预览时请求。窗口一关循环就退出（隐藏后零请求、零 evaluate_js）。
- 押注小窗固定不透明（第 6 条），不跟战报小窗的不透明度设置。
- `bets_mini` 默认值只写在 config.BETS_MINI_DEFAULT 一处（追加 B：真机验过定位和不抢焦点才开）。
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time

from . import config as config_mod
from .coins import CoinError
from .miniwin import MiniWindow

log = logging.getLogger(__name__)

MARKETS = ("dmg", "tank", "both")
UNDO_SECS = 1.5              # 撤回期（业务常量，页面的撤回线时长由这里下发，不是动效 token）
PUSH_SECS = 0.25             # 进程内摘要比对的间隔
FULL_EVERY = 1.0             # 便宜的摘要（版本号 / 余额 / 阶段…）没变时，最多隔这么久也重算一次完整状态（兜住没加版本号的变化）
ARM_SECS = 1.0               # 选人中条件还不满足：每秒在进程内复查一次（不走 HTTP）
VOID_WAIT_SECS = 3.0         # 离开选人后等 PartySync 确认「本局取消」的最长时间（它 2 秒一拍）
ERR_SECS = 5.0               # 状态行上的错误停多久（= --d-toast-act）
PREVIEW_SECS = 20
HIDE_PHASES = ("GameStart", "InProgress", "Reconnect")
# 页面退场时长（秒）= token 算出来的：test_bets_mini.py 逐个对 index.html 的 :root
#   user / phase / preview：--d-base 淡出；lock：--d-edge 封口线缝完 + --d-base 淡出；
#   lost（开局时有注没发出）：--d-edge + 多停 --d-toast + --d-base；cancel（本局取消）：--d-toast + --d-base
EXIT_MS = {"user": 0.22, "phase": 0.22, "preview": 0.22, "lock": 0.92, "lost": 3.32, "cancel": 2.62}
NOTE_FILE = "bets_mini_note.json"


def enabled_setting(g: dict) -> bool:
    return bool(g.get("bets_mini", config_mod.BETS_MINI_DEFAULT))


class BetsMini(MiniWindow):
    KEY = "bets_mini"
    TITLE = "Seamstress Bets"
    PAGE = "bets_mini.html"
    SIZE = (304, 368)
    EXIT_MS = EXIT_MS
    LOG_NAME = "押注小窗"

    def __init__(self, app, party=None, clock=time.monotonic, note_dir: str | None = None):
        super().__init__(app)
        self._party = party
        self.clock = clock
        self.phase = ""
        self.session = 0                       # 第几次进入选人（点 × = 这一次不再弹；下一次照弹）
        self.dismissed = -1
        self._pending: dict = {}               # market -> {"add", "borrow", "deadline", "id"}
        self._pid = 0
        # 借币确认（stage 弹出、等用户点「借入并押」）：market -> {"tok", "add", "gen"}。borrow() 认领后立刻删掉 = 一次性确认号，
        # 同一次确认第二次提交（双击 / 连按回车 / 两个请求并发）一律拒绝（2.4.0 压测 B1）
        self._confirm: dict = {}
        self._err: dict = {}                   # market -> {"code", "extra", "until"}
        self._lost: list = []                  # 开局时作废的注（第 7 态）
        self._void: dict | None = None         # 本局取消时每个盘口退回多少（第 9 态）
        self._mine_last: dict = {}
        self._round_last = ""                  # 选人中最后一次看到的 round（回大厅时用它认出「本局已取消」，见 _cancel_seen）
        self._left_at = 0.0
        self._shut = False                     # 退出程序中：不再弹、不再复查
        self.preview_mode = False
        self._preview_until = 0.0
        self._wake = threading.Event()
        self._arm_kick = threading.Event()
        self._arm_thread: threading.Thread | None = None
        self._digest = None
        self._key = None
        self._key_t = 0.0
        self.threads = True                    # 测试可关：不起后台线程，直接调 check() / step()
        self.t_phase = 0.0                     # 进入选人的时刻（量「进入选人 → 小窗出现」）
        self.t_open: float | None = None
        self.view_count = 0
        self.push_count = 0
        self.note: dict | None = None          # 主窗口提示：{"id", "why", "lost": [{"market", "add"}]}
        self._note_seq = int(time.time() * 1000) % 1_000_000_000
        self._note_dir = note_dir
        self._load_note()

    # ---------------------------------------------------------------- 依赖
    @property
    def party(self):
        return self._party if self._party is not None else getattr(self.app, "party", None)

    def url(self) -> str:
        theme = config_mod._clean_general("ui_theme", self.g.get("ui_theme", ""))
        return self.app.url + self.PAGE + "?theme=" + theme      # 首帧就按主题画（和主窗口同一做法）

    # ---------------------------------------------------------------- 弹出条件
    def want_open(self) -> bool:
        g = self.g
        if self._shut or not enabled_setting(g) or not g.get("bets_enabled", True) or not self.available():
            return False
        if self.phase != "ChampSelect" or self.dismissed == self.session:
            return False
        p = self.party
        return p is not None and p.bet_state()[0] == "open"

    def check(self) -> bool:
        """复查一次：条件满足、窗口还没开 → 开。返回现在是否开着。"""
        if self.win is None and not self.closing and self.want_open():
            self.open_now()
        return self.win is not None

    def _arm(self) -> None:
        """选人中：条件满足就开；不满足每 ARM_SECS 在进程内复查（离开选人 / 已开 / 点过 × 就停）。"""
        if not self.threads:
            self.check()
            return
        with self.lock:
            if self._arm_thread is not None and self._arm_thread.is_alive():
                self._arm_kick.set()
                return
            t = threading.Thread(target=self._arm_loop, daemon=True, name="mini-bets_mini-arm")
            self._arm_thread = t
        t.start()

    def _arm_loop(self) -> None:
        while True:
            if self._shut or self.phase != "ChampSelect" or self.dismissed == self.session:
                return
            try:
                if self.check():
                    return                       # 开了：之后交给窗口自己的 watch 循环
            except Exception:
                log.debug("押注小窗复查出错", exc_info=True)
            self._arm_kick.wait(ARM_SECS)
            self._arm_kick.clear()

    def recheck(self) -> None:
        """设置改了：关掉 → 立即收起（没发出的注作废）；打开 → 选人中就复查。"""
        g = self.g
        if not enabled_setting(g) or not g.get("bets_enabled", True):
            if self.win is not None and not self.preview_mode:
                self.hide_now("off")
            return
        if self.phase == "ChampSelect":
            self._arm()

    # ---------------------------------------------------------------- 阶段
    def on_phase(self, ph: str) -> None:
        prev, self.phase = self.phase, ph or ""
        if self.phase == "ChampSelect":
            if prev != "ChampSelect":
                self.session += 1
                self.t_phase = self.clock()
                self.t_open = None
                self._left_at = 0.0
            if enabled_setting(self.g) and self.g.get("bets_enabled", True):
                self._arm()                      # 设置关着（默认）就不起复查线程；打开时由 recheck() 再起（review 建议 7）
        elif self.phase in HIDE_PHASES:
            self._leave_for_game()
        elif prev == "ChampSelect":
            lost = self._void_pending("cancel")
            if self.win is not None and not self.closing and not self.preview_mode:
                self._left_at = self.clock()
                self._wake.set()                 # watch 循环等 PartySync 确认「本局取消」（第 9 态），等不到就直接收起
            elif lost:
                log.info("押注小窗：离开选人，%d 笔撤回期里的注作废", len(lost))

    def set_game(self, on: bool) -> None:
        """进入峡谷（watcher.loaded）：再兜一次收起。"""
        if on:
            self._leave_for_game()

    def _leave_for_game(self) -> None:
        lost = self._void_pending("lock")
        if self.preview_mode:
            self.close("preview")
            return
        self.close("lost" if lost else "lock")

    # ---------------------------------------------------------------- 打开 / 关闭
    def open_now(self, preview: bool = False) -> bool:
        with self.lock:
            if self.win is not None:
                return True
            self._gen += 1
            gen = self._gen
            self._pending, self._err, self._lost, self._void = {}, {}, [], None
            self._round_last = ""
            self.preview_mode = preview
            self._preview_until = self.clock() + PREVIEW_SECS if preview else 0.0
            self._digest = self._key = None
        ok = self._open(gen)
        if ok:
            if not preview and self.t_phase:
                self.t_open = self.clock()
                log.info("押注小窗：进入选人 → 建好窗口 %.0f ms", (self.t_open - self.t_phase) * 1000)
            if self.threads:
                self.watch(self.step, PUSH_SECS, gen, name="push", wake=self._wake)
        return ok

    def preview(self) -> bool:
        """设置页「预览位置」：弹出 20 秒的样例小窗，方便拖到想要的位置。真的押注小窗开着时什么都不做。"""
        if not self.available():
            return False
        if self.win is not None:
            return True
        return self.open_now(preview=True)

    def close_code(self, why: str) -> str:
        try:
            v = json.dumps(self.view(closing=why), ensure_ascii=False, separators=(",", ":"))
        except Exception:
            v = "null"
        return f"window.miniClose && window.miniClose({why!r}, {v})"

    def user_close(self) -> bool:
        """点 ×：这一次选人不再弹；撤回期里的注作废（主窗口提示）。"""
        self._void_pending("user")
        if not self.preview_mode:
            self.dismissed = self.session
        self.close("user")
        return True

    def hide_now(self, why: str = "off") -> None:
        self._void_pending(why)
        self.hide()

    def shutdown(self) -> None:
        """退出程序：没发出的注作废，提示留到下次启动（bets_mini_note.json）；停复查线程、关小窗。幂等。
        app 在销毁主窗口**之前**调它（api quit / 主窗口 closing）：pywebview 要所有窗口都关掉才退出事件循环，小窗还开着时
        进程不会走到 App.shutdown()，撤回期里的注会照常到点发出（review B1）。"""
        self._shut = True
        self._arm_kick.set()
        self._void_pending("quit")
        self.hide()

    def on_hidden(self, why: str) -> None:
        was_preview = self.preview_mode
        self._void_pending("closed")             # 被系统关掉（Alt+F4）等：同一条规则
        with self.lock:
            self.preview_mode = False
            self._digest = self._key = None
        if was_preview and not self._shut and self.phase == "ChampSelect":
            self._arm()                          # 「预览位置」开着时进了选人：预览收起后再复查一次（QA 低-1）

    # ---------------------------------------------------------------- 撤回期
    def _void_pending(self, why: str) -> list:
        with self.lock:
            lost = [{"market": m, "add": p["add"]} for m, p in self._pending.items()]
            self._pending = {}
            self._confirm = {}
            if lost and why == "lock":
                self._lost = lost
            if lost:
                self._note_add(why, lost)
        return lost

    def _note_add(self, why: str, lost: list) -> None:
        """主窗口提示（调用方持锁）。同一次收起里又作废了一笔（收起动画中途到点 / stage 撞上收起）→ 并进同一条、换新 id 再提示一次。"""
        cur = self.note
        if cur and cur.get("why") == why and cur.get("gen") == self._gen:
            seen = {x["market"] for x in cur["lost"]}
            lost = cur["lost"] + [x for x in lost if x["market"] not in seen]
        self._note_seq += 1
        self.note = {"id": self._note_seq, "why": why, "lost": lost, "gen": self._gen}
        log.info("押注小窗：窗口收起（%s），%s 没发出，已作废、未扣币", why, ", ".join(f"{x['market']} +{x['add']}" for x in lost))
        if why == "quit":
            self._save_note()

    def _gone_why(self, gen: int | None = None) -> str:
        """窗口已经不在 / 正在收起（任何退场动画中）/ 换了一代 → 作废原因；还开着 → ""（调用方持锁）。"""
        if self.closing:
            return "lock" if self.closing == "lost" else self.closing
        if self.win is None or (gen is not None and gen != self._gen):
            return "quit" if self._shut else "closed"
        return ""

    def _fire_due(self, now: float) -> int:
        """撤回期到点 → bet_place。整段持锁：判断「窗口还开着」和真正发出之间不会插进收起（review B2 / QA 中-3、低-2）。
        收起期间（closing 有值，任何退场动画中）到点的注一律作废、进主窗口提示，不发。"""
        with self.lock:
            if not self._pending:
                return 0
            why = self._gone_why()
            if why:
                self._void_pending(why)
                return 0
            due = [(m, p) for m, p in self._pending.items() if p["deadline"] <= now]
            for m, p in due:
                self._pending.pop(m, None)
                try:
                    self.party.bet_place(m, int(p["add"]), bool(p["borrow"]))
                    self._err.pop(m, None)
                except CoinError as e:
                    self._err[m] = {"code": e.code, "extra": dict(e.extra or {}), "until": now + ERR_SECS}
                    log.info("押注小窗：%s +%d 没押上（%s），未扣币", m, p["add"], e.code)
                except Exception as e:                # noqa: BLE001
                    self._err[m] = {"code": "closed", "extra": {}, "until": now + ERR_SECS}
                    log.warning("押注小窗：下注出错（%s）", e)
            return len(due)

    def _require_open(self) -> dict:
        if self.win is None or self.closing or self.preview_mode or self._shut:
            raise CoinError("closed")
        v = self.view()
        if not v["can_bet"]:
            if v["reason"] == "offline":
                raise CoinError("offline")
            raise CoinError("locked" if v["state"] in ("locked", "settling", "settled") else "closed")
        return v

    @staticmethod
    def _args(market, add) -> tuple[str, int]:
        if market not in MARKETS or isinstance(add, bool) or not isinstance(add, int) or add <= 0:
            raise CoinError("bad_amount")
        return market, add

    def _avail(self, but: str = "") -> int:
        """余额减去撤回期里还没发出的注（跨盘口；but = 不算这个盘口）。借币判断、筹码「借」标都按它（QA 中-2）。"""
        try:
            bal = int(self.party.coins.balance)
        except Exception:
            bal = 0
        with self.lock:
            held = sum(int(p["add"]) for m, p in self._pending.items() if m != but and not p.get("borrow"))
        return max(0, bal - held)

    def stage(self, market, add) -> dict:
        """点筹码：校验（和 bet_place 同一套）→ 放进撤回期。余额不够且要确认借款 → 不放，返回借币确认的数据（第 5 态）。
        「余额」= 余额减去别的盘口撤回期里还没发出的注，所以跨盘口不够时当场就弹借币确认，而不是 1.5 秒后才报余额不足。
        校验和写入撤回期在同一把锁里再查一次窗口：校验之后、写入之前窗口开始收起（开局 / ×）→ 不写、作废并进主窗口提示（review B2）。"""
        market, add = self._args(market, add)
        with self.lock:
            gen = self._gen
        self._require_open()
        with self.lock:
            if market in self._pending:
                raise CoinError("pending")
        pv = self.party.bet_preview(market, add)          # bad_amount / max_stake 在这里报
        need = max(0, add - self._avail(market))
        borrow = False
        if need > 0:
            if self.g.get("loan_confirm", True):
                room = int(pv.get("loan_room") or 0)
                err = ""
                try:
                    if self.party.coins.debt() > 0:
                        err = "in_debt"
                except Exception:
                    pass
                if not err and need > room:
                    err = "loan_limit"
                tok = secrets.token_urlsafe(12)            # 新的一次确认：发新号，同盘口旧号作废（带 err 的也发：照常走 bet_place 报真实原因）
                with self.lock:
                    self._confirm[market] = {"tok": tok, "add": add, "gen": gen}
                return {"borrow": {"market": market, "add": add, "need": need, "room": room, "err": err, "tok": tok,
                                   "win": int(pv.get("win_if_right") or 0), "fee": int(pv.get("fee_if_right") or 0)},
                        "view": self.view()}
            borrow = True                                  # 关掉了借款确认：和 bet_place 一样自动借（仍有上限）
        with self.lock:
            why = self._gone_why(gen)
            if why or self.preview_mode or self.phase != "ChampSelect":
                if why and not self.preview_mode:
                    self._note_add(why, [{"market": market, "add": add}])
                raise CoinError("closed")
            if market in self._pending:
                raise CoinError("pending")
            self._pid += 1
            self._confirm.pop(market, None)                # 这个盘口改成直接下注了：之前没点的借币确认作废
            self._pending[market] = {"add": add, "borrow": borrow, "deadline": self.clock() + UNDO_SECS, "id": self._pid}
            self._err.pop(market, None)
        self._wake.set()
        return {"view": self.view()}

    def undo(self, market) -> dict:
        with self.lock:
            p = self._pending.pop(market, None)
        return {"undone": p is not None, "view": self.view()}

    def borrow(self, market, add, tok=None) -> dict:
        """借币确认里点「借入并押」：已经确认过一次，直接发（不走撤回期）。
        幂等（2.4.0 压测 B1）：只认 stage 刚发出的那一次确认，认领和下注在同一把锁里，认领即作废；没有确认、确认已用过、
        盘口 / 金额对不上、窗口已经换过一轮（gen）、页面带来的确认号对不上 → borrow_used，不下注、不借。
        tok 由页面带回；不带时（旧调用方、测试）只按盘口认领，同样只认一次。"""
        market, add = self._args(market, add)
        self._require_open()
        try:
            with self.lock:
                if self._gone_why():
                    raise CoinError("closed")
                c = self._confirm.pop(market, None)
                if (c is None or c["add"] != add or c["gen"] != self._gen
                        or (tok is not None and not secrets.compare_digest(str(tok), c["tok"]))):
                    log.info("押注小窗：借币确认重复或过期，已拒绝（%s）", market)
                    raise CoinError("borrow_used")
                self.party.bet_place(market, add, True)
                # 借币确认里写的差额 = 把别的盘口撤回期里的注也算上之后的差额（stage 的 _avail）：那几笔到点时也按借款发，
                # 否则这一笔先把余额用掉，它们 1.5 秒后反而报余额不足（QA 中-2）
                for p in self._pending.values():
                    p["borrow"] = True
        finally:
            self._wake.set()
        return {"view": self.view()}

    # ---------------------------------------------------------------- 后台：到点发出 + 摘要比对推送
    def step(self):
        """watch 循环每次调一次（测试直接调）。返回下一次最多等几秒（撤回期快到点时醒得早）。"""
        now = self.clock()
        self._fire_due(now)
        with self.lock:
            for m in [m for m, e in self._err.items() if e["until"] <= now]:
                self._err.pop(m, None)
        if self.win is not None and not self.closing:
            if self.preview_mode:
                if now >= self._preview_until:
                    self.close("preview")
                    return PUSH_SECS
            elif self._leaving():
                if self._cancel_seen():
                    self._void = {m: v for m, v in self._mine_last.items() if v > 0}
                    self.close("cancel")
                    return PUSH_SECS
                if now - self._left_at > VOID_WAIT_SECS:
                    self.close("phase")
                    return PUSH_SECS
            elif not enabled_setting(self.g) or not self.g.get("bets_enabled", True):
                self.hide_now("off")
                return PUSH_SECS
        self.push()
        with self.lock:
            nxt = [p["deadline"] - now for p in self._pending.values()]
        return max(0.0, min(nxt)) if nxt else PUSH_SECS

    def _leaving(self) -> bool:
        """离开了选人（不是开局）、还在等 PartySync 确认「本局取消」。"""
        return bool(self._left_at) and self.phase not in ("ChampSelect",) + HIDE_PHASES and not self.preview_mode

    def _cancel_seen(self) -> bool:
        """PartySync 已经把这一局取消、退回了。两种看法（QA 中-4）：
        - bet_state() == cancelled（去排队 / 匹配中时会停在这里）；
        - 回到大厅（Lobby / Home / None）时 PartySync 在同一拍里先 cancel 再把 cancelled 清掉，bet_state() 只会是 closed——
          这时看 prev_round：选人中那一局（_round_last）成了 prev_round、当前 round 已经不是它、它没有锁定也没有结算 = 已取消退回。"""
        p = self.party
        if p is None:
            return False
        try:
            if p.bet_state()[0] == "cancelled":
                return True
            r = self._round_last
            return bool(r) and getattr(p, "prev_round", "") == r and getattr(p, "round", "") != r \
                and getattr(p, "settled_round", "") != r and r not in (getattr(p, "locked_snaps", None) or {})
        except Exception:
            return False

    def _cheap_key(self):
        p = self.party
        try:
            st = p.bet_state()
            with self.lock:
                pk = tuple(sorted((m, x["id"]) for m, x in self._pending.items()))
                ek = tuple(sorted((m, e["code"]) for m, e in self._err.items()))
            return (getattr(p, "party_rev", 0), p.ws is not None, p.phase, st, p.round, p.coins.balance, len(p.lobby),
                    len(p.peers), self.phase, self.closing, self.preview_mode, getattr(p, "prev_round", ""), self._left_at,
                    pk, ek, bool(self._lost), self._void is not None,
                    self.g.get("language"), self.g.get("ui_theme"), self.g.get("motion_level"), self.g.get("loan_confirm"))
        except Exception:
            return None

    def push(self, force: bool = False) -> bool:
        """进程内摘要比对：便宜的摘要变了（或隔了 FULL_EVERY）才重算完整状态；完整状态变了才 evaluate_js。"""
        if self.win is None or not self._loaded:
            return False
        now = self.clock()
        key = self._cheap_key()
        if not force and key is not None and key == self._key and now - self._key_t < FULL_EVERY:
            return False
        self._key, self._key_t = key, now
        v = self.view()
        left = v.pop("left", {})
        s = json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if not force and s == self._digest:
            return False
        self._digest = s
        v["left"] = left
        self.push_count += 1
        return self._js("window.miniPush && window.miniPush(" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) + ")")

    # ---------------------------------------------------------------- 页面状态
    def _preview_view(self) -> dict:
        mk = [{"id": "dmg", "pool": 120, "k": 2, "mine": 0}, {"id": "tank", "pool": 40, "k": 1, "mine": 0},
              {"id": "both", "pool": 0, "k": 0, "mine": 0}]
        try:
            bal = int(self.party.coins.balance)
        except Exception:
            bal = 0
        return {"phase": "preview", "state": "open", "reason": "", "locked": False, "round": "", "can_bet": False,
                "balance": bal, "loan_room": 0, "markets": [dict(m, win=0, fee=0, pending=None, err=None) for m in mk],
                "team": [], "staked": 0}

    def view(self, closing: str | None = None) -> dict:
        """页面要的整份状态（bets_mini_state 的返回值、miniPush 的参数）。"""
        self.view_count += 1
        g = self.g
        closing = self.closing if closing is None else closing
        now = self.clock()
        base = {"lang": str(g.get("language") or "zh"), "motion": str(g.get("motion_level") or "full"),
                "theme": config_mod._clean_general("ui_theme", g.get("ui_theme", "")),
                "undo_ms": int(UNDO_SECS * 1000), "loan_confirm": bool(g.get("loan_confirm", True)),
                "closing": closing or "", "lost": list(self._lost), "void": dict(self._void) if self._void is not None else None,
                "min": 10, "max": 300}
        if self.preview_mode:
            base.update(self._preview_view())
            base["left"] = {}
            return base
        p = self.party
        try:
            pv = p.party_view()
        except Exception:
            log.debug("押注小窗：读组排状态失败", exc_info=True)
            pv = {"bets": {"state": "closed", "reason": "offline", "markets": [], "round": "", "loan_room": 0}, "balance": 0,
                  "members": []}
        b = pv.get("bets") or {}
        st, reason = b.get("state", "closed"), b.get("reason", "")
        mk = {m["id"]: m for m in b.get("markets") or []}
        pids_in: set = set()
        out = []
        with self.lock:
            pend = dict(self._pending)
            errs = dict(self._err)
        for mid in MARKETS:
            m = mk.get(mid) or {}
            stakes = m.get("stakes") or []
            pids_in |= {s.get("pid") for s in stakes if not s.get("me") and int(s.get("amount") or 0) > 0}
            pd = pend.get(mid)
            e = errs.get(mid)
            out.append({"id": mid, "pool": int(m.get("pool") or 0), "k": len(stakes), "mine": int(m.get("mine") or 0),
                        "win": int(m.get("win_if_right") or 0), "fee": int(m.get("fee_if_right") or 0),
                        "pending": {"add": pd["add"], "id": pd["id"], "borrow": pd["borrow"]} if pd else None,
                        "err": {"code": e["code"], "extra": e["extra"]} if e else None})
        in_cs = self.phase == "ChampSelect"
        if in_cs and st in ("open", "locked") and b.get("round"):
            self._mine_last = {m["id"]: m["mine"] for m in out}
            self._round_last = str(b.get("round") or "")
        if self.phase in HIDE_PHASES or closing in ("lock", "lost"):
            ph = "game"
        elif self._void is not None or closing == "cancel":
            ph = "void"
        elif self._leaving():
            # 离开了选人、PartySync 还没确认取消（最多 VOID_WAIT_SECS）：不再画成「选人中 / 还没押」（QA 中-4），
            # 盘口只显示选人里最后看到的「已押」，筹码收起
            ph = "leaving"
            for m in out:
                m.update(mine=int(self._mine_last.get(m["id"], 0) or 0), pending=None, err=None)
        elif st == "closed" and reason == "offline":
            ph = "offline"
        else:
            ph = "cs"
        team = [{"name": str(x.get("name") or ""), "in": x.get("pid") in pids_in}
                for x in pv.get("members") or [] if not x.get("me") and x.get("seamstress")]
        bal = int(pv.get("balance") or 0)
        held = sum(int(x["add"]) for x in pend.values() if not x.get("borrow"))
        base.update({"phase": ph, "state": st, "reason": reason if st == "closed" else "", "locked": st == "locked",
                     "round": b.get("round") or "", "balance": bal,
                     "avail": max(0, bal - held),          # 余额减去撤回期里还没发出的注：筹码「借」标按它（QA 中-2）
                     "loan_room": int(b.get("loan_room") or 0), "markets": out, "team": team[:4],
                     "staked": sum(1 for x in team if x["in"]),
                     "can_bet": ph == "cs" and st == "open" and bool(b.get("round")) and not closing,
                     "left": {m: max(0, int((x["deadline"] - now) * 1000)) for m, x in pend.items()}})
        return base

    # ---------------------------------------------------------------- 主窗口提示（退出程序时留到下次）
    def _note_path(self) -> str:
        return os.path.join(self._note_dir or config_mod.app_dir(), NOTE_FILE)

    def _save_note(self) -> None:
        try:
            from . import atomic
            atomic.write_text(self._note_path(), json.dumps(self.note, ensure_ascii=False))
        except Exception:
            log.debug("保存押注小窗提示失败", exc_info=True)

    def _load_note(self) -> None:
        try:
            with open(self._note_path(), encoding="utf-8") as f:
                n = json.load(f)
            os.remove(self._note_path())
        except FileNotFoundError:
            return
        except Exception:
            log.debug("读押注小窗提示失败", exc_info=True)
            return
        if isinstance(n, dict) and isinstance(n.get("lost"), list):
            self.note = {"id": int(n.get("id") or 1), "why": "quit",
                         "lost": [{"market": str(x.get("market")), "add": int(x.get("add") or 0)}
                                  for x in n["lost"] if isinstance(x, dict) and x.get("market") in MARKETS][:3]}


# ---------------------------------------------------------------- 接口（和 PARTY_APIS 走同一个 app.api 分发、同一个 do_POST 本机校验）
BETS_MINI_APIS = ("bets_mini_state", "bets_mini_stage", "bets_mini_undo", "bets_mini_borrow", "bets_mini_close",
                  "bets_mini_full", "bets_mini_preview", "bets_mini_reset_pos")


def bets_mini_api(mini: BetsMini, name: str, a: dict, show_party=None):
    a = a or {}
    if name == "bets_mini_state":
        return mini.view()
    if name == "bets_mini_stage":
        return mini.stage(a.get("market"), a.get("add"))
    if name == "bets_mini_undo":
        return mini.undo(a.get("market"))
    if name == "bets_mini_borrow":
        return mini.borrow(a.get("market"), a.get("add"), a.get("tok"))
    if name == "bets_mini_close":
        return mini.user_close()
    if name == "bets_mini_full":                 # 「完整押注页 ›」：主窗口到前面、切到组排页
        return bool(show_party and show_party())
    if name == "bets_mini_preview":
        return mini.preview()
    if name == "bets_mini_reset_pos":
        mini.reset_position()
        return True
    raise CoinError("unknown")
