"""宗师画布同一时间只画一张（PM 12-28：report_diamond._PAINT_LOCK）。只用 PIL（CI 没装 numpy）。

背景：机器人在线程池里并发出卡（discord_bot.PLAYER_WORKERS = 4），线上 2 个共享 vCPU。4 线程压测 501 张卡时，一张五杀之王
因为和别的宗师卡抢 CPU 超过 PAINT_BUDGET（5 秒），退回了原画法。现在宗师画布排队画，钉住的东西：
- 并发：4 条线程混着出宗师卡和普通卡，宗师画布从不重叠（同时在画的最多 1 张），没有一张因为超时 / 排队退路；
- 普通卡（默认卡、钻石卡）不碰这把锁：一张宗师卡拿着锁停住时，普通卡照样出完（用事件判断，不靠计时）；
- 排队的时间不算进 PAINT_BUDGET（假时钟：排队「等了 100 秒」，轮到以后照样画成）；
- 排队超过 PAINT_WAIT：这张卡退回开关关着的同一张卡，记中文日志，锁和线程状态都放干净；
- 画到一半出错（铺底、主角行、卡底、整卡排版）：锁放开，下一张宗师卡（另一条线程）照样画成。
开关关着的逐字节快照（test_report_diamond.MAIN_SHA）不受影响：开关关着时不拿锁，render_card 的收尾什么都不调
（test_diamond_off_inert 盯着）。
"""
from __future__ import annotations

import dataclasses
import logging
import os
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PIL = pytest.importorskip("PIL")

import test_report_diamond as TD  # noqa: E402
from seamstress import charts  # noqa: E402
from seamstress import report_diamond as RD  # noqa: E402

H = TD.H
TID = "hf_fleece"
JOIN = 300                    # 等一条线程出完卡的上限（秒）：只防挂死，不是计时断言（CI 的 Windows / macOS 很慢）
FALLBACK_LOGS = ("超过上限", "排队等了")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for rep in ("win", "lose"):                            # 夹具先在主线程里建好（TD.REPS 是普通 dict）
        TD.rep_of(rep)
    monkeypatch.setattr(RD, "ENABLED", True)
    yield
    assert not RD._PAINT_LOCK.locked(), "用例结束时宗师画布的锁还被拿着"
    assert not RD.paint_held()


def fames_of(tid):
    return (tid, None, H.OTHER["T3"], None, None)


def render(tid, rep="win", lang="zh", motion=""):
    png, info, _rows = H.render(TD.rep_of(rep), list(fames_of(tid)), lang, motion, True, "wide", None, dict(H.DIMS))
    return png, info


def painted(info) -> bool:
    """这张卡画成了宗师画布（退路那张不带 diamond_state）。"""
    return info.get("diamond_state") in RD.CANVAS[TID].states


def in_thread(fn):
    box: dict = {}

    def run():
        try:
            box["out"] = fn()
        except BaseException as e:                         # noqa: BLE001  交给断言
            box["err"] = e
        finally:
            box["held"] = RD.paint_held()                  # 这条线程出完卡以后还拿不拿着锁
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, box


def joined(t, box):
    t.join(JOIN)
    assert not t.is_alive(), "线程没在时限内出完卡"
    if "err" in box:
        raise box["err"]
    assert box["held"] is False
    return box["out"]


class SpyLock:
    """包住一把真锁：记下谁来拿过（线程 id），第一次有人来拿时置 waiting。"""

    def __init__(self):
        self.inner = threading.Lock()
        self.waiting = threading.Event()
        self.who: list = []

    def acquire(self, blocking=True, timeout=-1):
        self.who.append(threading.get_ident())
        self.waiting.set()
        return self.inner.acquire(blocking, timeout)

    def release(self):
        self.inner.release()

    def locked(self):
        return self.inner.locked()


def spec_with(monkeypatch, **kw):
    spec = RD.CANVAS[TID]
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(spec, **kw))
    return spec


def fallback_logs(caplog) -> list:
    return [r.getMessage() for r in caplog.records if any(m in r.getMessage() for m in FALLBACK_LOGS)]


# ---------------------------------------------------------------- a. 并发：宗师画布从不重叠，没有超时退路
def stress(monkeypatch, n_rounds=3, workers=4, dwell=0.05):
    """4 条线程混着出宗师卡和普通卡 → (每张卡的 (tid, info), 同时在画的宗师画布最多几张)。
    同时在画 = 从宗师铺底（paint_ground，排到队以后）到画完卡底（paint_canvas）；dwell = 铺底里多停一会儿，把重叠的窗口
    拉开一点（去掉锁时必定看得见重叠；算在预算里，远小于 5 秒）。"""
    from concurrent.futures import ThreadPoolExecutor
    gate = threading.Lock()
    active: set = set()
    peak = [0]
    spec = RD.CANVAS[TID]

    def ground(cv, lose):
        with gate:
            active.add(threading.get_ident())
            peak[0] = max(peak[0], len(active))
        time.sleep(dwell)
        return spec.paint_ground(cv, lose)

    def canvas(cv, *a):
        try:
            return spec.paint_canvas(cv, *a)
        finally:
            with gate:
                active.discard(threading.get_ident())
    monkeypatch.setitem(RD.CANVAS, TID, dataclasses.replace(spec, paint_ground=ground, paint_canvas=canvas))
    jobs = []
    for rnd in range(n_rounds):
        for rep in ("win", "lose"):
            for lang in ("zh", "en"):
                jobs.append((TID, rep, lang))
                jobs.append(((None, "hf_couture", H.OTHER["T1"])[(rnd + len(jobs)) % 3], rep, lang))

    def one(job):
        try:
            return job[0], render(*job)[1]
        finally:
            with gate:
                active.discard(threading.get_ident())
    with ThreadPoolExecutor(workers) as ex:
        got = list(ex.map(one, jobs))
    return got, peak[0]


def test_concurrent_grandmaster_paints_never_overlap_and_never_fall_back(monkeypatch, caplog):
    with caplog.at_level(logging.INFO):
        got, peak = stress(monkeypatch)
    gm = [info for tid, info in got if tid == TID]
    assert len(gm) == 12 and len(got) == 24
    assert peak == 1, f"同时在画的宗师画布最多 {peak} 张（应当是 1）"
    assert not fallback_logs(caplog), fallback_logs(caplog)
    assert all(painted(info) for info in gm), [info.get("diamond_state") for info in gm]


# ---------------------------------------------------------------- b. 普通卡不等这把锁
@pytest.mark.parametrize("ordinary", [None, "hf_couture"])
def test_ordinary_card_does_not_wait_for_a_grandmaster_paint(monkeypatch, ordinary):
    """一张宗师卡拿着锁停在铺底里：普通卡（默认卡 / 钻石卡）在另一条线程里照样出完，一次都没来拿锁。"""
    monkeypatch.setattr(RD, "PAINT_BUDGET", 3600.0)       # 停住的那张宗师卡不因为停住而超时（这条只看普通卡）
    spy = SpyLock()
    monkeypatch.setattr(RD, "_PAINT_LOCK", spy)
    entered, go = threading.Event(), threading.Event()
    spec = RD.CANVAS[TID]

    def ground(cv, lose):
        entered.set()
        assert go.wait(JOIN)
        return spec.paint_ground(cv, lose)
    spec_with(monkeypatch, paint_ground=ground)
    gt, gbox = in_thread(lambda: render(TID))
    try:
        assert entered.wait(JOIN)
        assert spy.locked() and len(spy.who) == 1
        nt, nbox = in_thread(lambda: render(ordinary))
        nt.join(JOIN)
        assert not nt.is_alive(), "宗师卡拿着锁的时候，普通卡没出完（在等这把锁？）"
        png, info = joined(nt, nbox)
        assert png and not go.is_set() and gt.is_alive() and spy.locked()   # 普通卡出完的时候，宗师卡还拿着锁停着
        assert len(spy.who) == 1                         # 普通卡一次都没来拿锁
    finally:
        go.set()
    png, info = joined(gt, gbox)
    assert png and painted(info)


# ---------------------------------------------------------------- c. 排队的时间不算预算
def test_queue_wait_does_not_count_toward_the_budget(monkeypatch, caplog):
    """锁被别人拿着；这张宗师卡排队期间（假时钟）过了 100 秒，远超 PAINT_BUDGET：轮到以后照样画成，预算从轮到它算起。"""
    off = [0.0]
    monkeypatch.setattr(RD, "time", types.SimpleNamespace(monotonic=lambda: time.monotonic() + off[0]))
    spy = SpyLock()
    monkeypatch.setattr(RD, "_PAINT_LOCK", spy)
    t0s: list = []
    spec = RD.CANVAS[TID]

    def ground(cv, lose):
        t0s.append(cv.paint_t0)
        return spec.paint_ground(cv, lose)
    spec_with(monkeypatch, paint_ground=ground)
    spy.inner.acquire()                                  # 别的卡正在画
    try:
        t, box = in_thread(lambda: render(TID))
        assert spy.waiting.wait(JOIN)                    # 这张卡已经在排队
        off[0] += 100.0                                  # 排队「等了」100 秒
        t_turn = RD.time.monotonic()
    finally:
        spy.inner.release()
    with caplog.at_level(logging.WARNING):
        png, info = joined(t, box)
    assert png and painted(info), info.get("diamond_state")
    assert not fallback_logs(caplog), fallback_logs(caplog)
    assert t0s and min(t0s) >= t_turn                    # 预算的起点在轮到它之后


# ---------------------------------------------------------------- d. 排队超时：干净地退回
def test_queue_timeout_falls_back_cleanly(monkeypatch, caplog):
    """排队超过 PAINT_WAIT：这张卡 = 开关关着的同一张卡，记中文日志；这条线程不留着锁，锁放开以后下一张照样画成。"""
    monkeypatch.setattr(RD, "ENABLED", False)
    off_png, _ = render(TID)
    monkeypatch.setattr(RD, "ENABLED", True)
    monkeypatch.setattr(RD, "PAINT_WAIT", 0.3)
    spy = SpyLock()
    monkeypatch.setattr(RD, "_PAINT_LOCK", spy)
    spy.inner.acquire()                                  # 别的卡一直占着
    try:
        with caplog.at_level(logging.WARNING):
            png, info = joined(*in_thread(lambda: render(TID)))
    finally:
        spy.inner.release()
    assert png == off_png and not painted(info)
    msgs = [r.getMessage() for r in caplog.records if "排队等了" in r.getMessage()]
    assert msgs and TID in msgs[0] and "按退路重画" in msgs[0]
    assert not any("超过上限" in r.getMessage() for r in caplog.records)
    assert not spy.locked()
    png, info = joined(*in_thread(lambda: render(TID)))   # 锁放开了：下一张（另一条线程）照样画成
    assert painted(info)


# ---------------------------------------------------------------- e. 画到一半出错：锁放开，下一张照样画
def _boom(*a, **k):
    raise RuntimeError("测试：宗师画布出错")


@pytest.mark.parametrize("where", ["paint_ground", "over", "paint_canvas", "layout"])
def test_failure_mid_paint_releases_the_lock(monkeypatch, caplog, where):
    """铺底出错 / 主角行没画成（canvas_broken）/ 卡底出错 / 铺底之后整卡排版出错（render_card 返回 None）：
    出错的那条线程不留着锁；下一张宗师卡在另一条线程里照样画成（锁漏了的话它会排队超时退路）。"""
    monkeypatch.setattr(RD, "PAINT_WAIT", 30.0)
    if where == "layout":
        real = charts._head_layout
        calls = [0]

        def head_layout(cv, mark):                       # 铺底之后的第二次调用（_card_wide 里排版那一处）出错
            calls[0] += 1
            if calls[0] == 2:
                raise RuntimeError("测试：整卡排版出错")
            return real(cv, mark)
        monkeypatch.setattr(charts, "_head_layout", head_layout)
    else:
        spec_with(monkeypatch, **{where: _boom})
    with caplog.at_level(logging.WARNING):
        png, info = joined(*in_thread(lambda: render(TID)))
    assert not painted(info)
    assert (png is None) == (where == "layout")
    assert not RD._PAINT_LOCK.locked()
    monkeypatch.undo()                                   # 画法复原，再出下一张
    monkeypatch.setattr(RD, "ENABLED", True)
    monkeypatch.setattr(RD, "PAINT_WAIT", 30.0)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        png, info = joined(*in_thread(lambda: render(TID)))
    assert png and painted(info)
    assert not fallback_logs(caplog)


def test_same_thread_relayout_does_not_deadlock(monkeypatch):
    """同一张卡超高后重排（ground 在同一条线程里再调一次）：不再拿锁（不可重入的锁不会把自己锁死），画完放开。"""
    monkeypatch.setitem(charts.S["wide"]["dims"], "max_h", 705)   # 刊头加高撤回：_card_wide 重排一遍（test_hf_fleece 同一招）
    spy = SpyLock()
    monkeypatch.setattr(RD, "_PAINT_LOCK", spy)
    png, info = joined(*in_thread(lambda: render(TID)))
    assert png and info["diamond_state"] == "head_back"
    assert len(spy.who) == 1 and not spy.locked()


def test_switch_off_never_takes_the_lock(monkeypatch):
    spy = SpyLock()
    monkeypatch.setattr(RD, "_PAINT_LOCK", spy)
    monkeypatch.setattr(RD, "ENABLED", False)
    png, info = render(TID)
    assert png and not painted(info) and spy.who == []
