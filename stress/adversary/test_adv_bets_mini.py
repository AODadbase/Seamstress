"""对抗测试：押注小窗后端（seamstress/bets_mini.py）。用真 PartySync + 本地模拟中转（和 tests/test_bets_mini.py 同一套夹具）。

跑：cd /home/user/seamstress && python -m pytest -q -p no:cacheprovider stress/adversary/test_adv_bets_mini.py
期望全部 PASS = 没弄坏；标 `BROKEN:` 的断言失败 = 弄坏了（失败信息里写了实际值）。
"""
from __future__ import annotations

import json
import os
import random
import sys
import threading
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
pytest.importorskip("websockets")
pytest.importorskip("websocket")

from seamstress import bets_mini as BM, coins as C  # noqa: E402
from seamstress.miniwin import Rect  # noqa: E402
from tests import mini_fakes as F  # noqa: E402
from test_party import Cli, MockRelay, p2_ready, open_round, all_phase, wait  # noqa: E402

SEED = int(os.environ.get("ADV_SEED", "20261221"))


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.lk = threading.Lock()

    def __call__(self):
        with self.lk:
            return self.t

    def adv(self, s):
        with self.lk:
            self.t += s


@pytest.fixture
def duo(tmp_path):
    r = MockRelay()
    url = r.start()
    w = {"members": ["Ann", "Bob"]}
    a, b = Cli(url, "Ann", tmp_path, w), Cli(url, "Bob", tmp_path, w)
    assert p2_ready([a, b])
    yield a, b
    a.stop()
    b.stop()


def make_mini(monkeypatch, cli, tmp_path, threads=False, **gen):
    made = F.install(monkeypatch)
    monkeypatch.setattr(BM.config_mod, "save_settings", lambda *a, **k: None)
    cli.cfg.general.update(bets_mini=True, **gen)
    app = types.SimpleNamespace(cfg=cli.cfg, url="http://127.0.0.1:1/", window_ok=True, browser_mode=False, party=cli.p)
    clock = Clock()
    m = BM.BetsMini(app, cli.p, clock=clock, note_dir=str(tmp_path))
    m.threads = threads
    m.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
    m.client_fn = lambda: Rect(320, 180, 1280, 720)
    m.made, m.clk = made, clock
    return m


def enter_cs(m, clis):
    rnd = open_round(clis)
    m.on_phase("ChampSelect")
    assert m.win is not None
    m._on_loaded()
    return rnd


def placed(cli, market):
    return int(cli.coins.escrow_view().get(market, 0) or 0)


# ---------------------------------------------------------------- S1：借币确认连点两次
def test_S1_borrow_confirm_double_submit(monkeypatch, duo, tmp_path):
    """「借入并押」连点两次（页面 borrowGo 没有 BUSY 锁）：后端 borrow() 没有幂等，第二次照样下注、照样借。"""
    a, b = duo
    a.coins.data["balance"] = 30
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    r = m.stage("tank", 50)
    assert r["borrow"]["need"] == 20
    calls = []
    orig = a.p.bet_place
    a.p.bet_place = lambda *x: (calls.append(x), orig(*x))[1]
    errs = []

    def go():
        try:
            m.borrow("tank", 50)
        except C.CoinError as e:
            errs.append(e.code)
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    got = placed(a, "tank")
    loan = a.coins.view()["loan"]
    print("calls", calls, "errs", errs, "escrow tank", got, "balance", a.coins.balance, "loan", json.dumps(loan, ensure_ascii=False))
    m.hide()
    assert got == 50 and len(calls) == 1, f"BROKEN: 一次确认被下了 {len(calls)} 注，tank 押了 {got}（期望 50），借款 {loan}"


# ---------------------------------------------------------------- S2：撤回期到点 与 GameStart 同时到达
@pytest.mark.parametrize("rep", range(int(os.environ.get("ADV_REPS", "30"))))
def test_S2_deadline_races_game_start(monkeypatch, duo, tmp_path, rep):
    """两个线程同时：watch 线程 step()（到点 → bet_place）、watcher 线程 on_phase('GameStart')（作废 + 收起）。
    不变式：这一注要么押上（escrow=50 且不在作废提示里），要么作废（escrow=0 且在作废提示里），二者必居其一、不能都发生/都不发生。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    m.stage("dmg", 50)
    m.clk.adv(BM.UNDO_SECS + 0.001)
    rnd = random.Random(SEED + rep)
    bar = threading.Barrier(2)

    def t1():
        bar.wait()
        time.sleep(rnd.random() * 0.002)
        m.step()

    def t2():
        bar.wait()
        time.sleep(rnd.random() * 0.002)
        m.on_phase("GameStart")
    ts = [threading.Thread(target=t1), threading.Thread(target=t2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    got = placed(a, "dmg")
    lost = [x for x in ((m.note or {}).get("lost") or []) if x["market"] == "dmg"]
    m.hide()
    assert (got == 50) != bool(lost), f"BROKEN: escrow={got} note={m.note}"


# ---------------------------------------------------------------- S3：× 和 stage 并发
@pytest.mark.parametrize("rep", range(int(os.environ.get("ADV_REPS", "30"))))
def test_S3_close_races_stage(monkeypatch, duo, tmp_path, rep):
    """点筹码（stage，HTTP 线程）和点 ×（user_close，另一个 HTTP 线程）同时到：之后再走 10 秒，不能有注发出去。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    rnd = random.Random(SEED * 7 + rep)
    bar = threading.Barrier(2)
    res = {}

    def t1():
        bar.wait()
        time.sleep(rnd.random() * 0.003)
        try:
            res["stage"] = m.stage("both", 10)
        except C.CoinError as e:
            res["stage"] = e.code

    def t2():
        bar.wait()
        time.sleep(rnd.random() * 0.003)
        m.user_close()
    ts = [threading.Thread(target=t1), threading.Thread(target=t2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    for _ in range(10):
        m.clk.adv(1.0)
        m.step()
    got = placed(a, "both")
    m.hide()
    assert got == 0, f"BROKEN: 关掉之后仍发出 {got}（stage={res.get('stage')!r}）"


# ---------------------------------------------------------------- S4：两局间隔极短（真线程、真计时器）
def test_S4_stale_exit_timer_does_not_kill_next_window(monkeypatch, duo, tmp_path):
    """上一局 GameStart 的收起计时器（lost：3.32+0.3 秒）还没到点，就又进了下一次选人。旧计时器不能把新窗口销毁 / 不能让新窗口一直不弹。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None, 3)
    m._on_loaded()
    m.stage("dmg", 10)
    m.on_phase("GameStart")                     # 有注作废 → close("lost")，计时器 3.62 秒
    first = m.made[0]
    m.on_phase("Lobby")
    all_phase([a, b], "Lobby")
    time.sleep(0.3)
    open_round([a, b])
    m.on_phase("ChampSelect")                   # 新一次选人：旧窗口还在退场
    ok = F.wait_until(lambda: m.win is not None and m.win is not first and not m.closing, 8)
    w2 = m.win
    time.sleep(1.0)
    alive = m.win is w2 and w2 is not None and not getattr(w2, "destroyed", True)
    print("made", len(m.made), "first.destroyed", first.destroyed, "w2", w2, "alive", alive)
    m.shutdown()
    assert ok and alive, "BROKEN: 新一次选人里的押注小窗没弹出来 / 被旧计时器关掉"


def test_S4b_requeue_while_cancel_exit_plays(monkeypatch, duo, tmp_path):
    """更现实的版本：选人里别人秒退 → 回到匹配（Matchmaking），小窗播「本局取消」退场（2.62+0.3 秒）；这期间又匹配上进了选人。
    期望：新一次选人小窗照弹。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None, 3)
    m._on_loaded()
    first = m.win
    all_phase([a, b], "Matchmaking")
    m.on_phase("Matchmaking")
    assert F.wait_until(lambda: m.closing == "cancel", 5), m.closing
    t0 = time.monotonic()
    time.sleep(0.8)
    open_round([a, b])
    m.on_phase("ChampSelect")
    ok = F.wait_until(lambda: m.win is not None and m.win is not first, 8)
    print("closing seen after", round(time.monotonic() - t0, 2), "s; new window:", ok, "made", len(m.made))
    m.shutdown()
    assert ok, "BROKEN: 「本局取消」退场期间又进选人 → 这一次选人押注小窗一直不弹（复查线程看到旧窗口还在就退出了）"


# ---------------------------------------------------------------- S5：秒退重排（离开选人后 VOID_WAIT 之内又进选人）
def test_S5_requeue_within_void_wait(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    m.stage("dmg", 10)
    m.on_phase("Lobby")                         # 秒退：撤回期作废
    m.clk.adv(0.5)
    m.step()
    m.on_phase("ChampSelect")                   # 0.5 秒后又进选人（同一个窗口还开着）
    m.clk.adv(BM.VOID_WAIT_SECS + 1)
    m.step()
    v = m.view()
    print("phase", v["phase"], "closing", m.closing, "win", m.win is not None, "note", m.note)
    still = m.win is not None and not m.closing
    m.hide()
    assert placed(a, "dmg") == 0
    assert still and v["phase"] in ("cs", "offline"), f"BROKEN: 重进选人后小窗状态 {v['phase']} closing={m.closing!r}"


# ---------------------------------------------------------------- S7：整数 / 类型边界（经 bets_mini_api，参数形状和 JSON 进来的一样）
BAD_ADDS = ["10", 10.0, -10, 0, True, False, None, 2 ** 63, 10 ** 30, float("nan"), float("inf"), [10], {"n": 10}, "1e2", -0.0, 301]
BAD_MARKETS = ["DMG", "", None, ["dmg"], {"a": 1}, "dmg ", "dmg\u200b", 1, "__proto__"]


def test_S7_integer_and_type_bounds(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    out = []
    for add in BAD_ADDS:
        for api in ("bets_mini_stage", "bets_mini_borrow"):
            try:
                r = BM.bets_mini_api(m, api, {"market": "dmg", "add": add})
                out.append((api, repr(add), "OK", bool(r.get("borrow"))))
            except C.CoinError as e:
                out.append((api, repr(add), "CoinError", e.code))
            except Exception as e:                     # noqa: BLE001
                out.append((api, repr(add), type(e).__name__, str(e)[:60]))
    for mk in BAD_MARKETS:
        for api in ("bets_mini_stage", "bets_mini_undo", "bets_mini_borrow"):
            try:
                BM.bets_mini_api(m, api, {"market": mk, "add": 10})
                out.append((api, repr(mk), "OK", ""))
            except C.CoinError as e:
                out.append((api, repr(mk), "CoinError", e.code))
            except Exception as e:                     # noqa: BLE001
                out.append((api, repr(mk), type(e).__name__, str(e)[:60]))
    for _ in range(3):
        m.clk.adv(2)
        m.step()
    for row in out:
        print(row)
    esc = {k: placed(a, k) for k in BM.MARKETS}
    print("escrow", esc, "balance", a.coins.balance)
    m.hide()
    accepted = [r for r in out if r[2] == "OK" and r[0] != "bets_mini_undo"]
    crashed = [r for r in out if r[2] not in ("OK", "CoinError")]
    assert not accepted and sum(esc.values()) == 0, f"BROKEN: 坏参数被接受 {accepted} escrow={esc}"
    assert not crashed, f"BROKEN(轻)：坏参数抛出非 CoinError 异常（接口返回 500 而不是明确错误码）：{crashed}"


# ---------------------------------------------------------------- S9：推送与关闭同时（evaluate_js 打到已销毁的窗口）
def test_S9_push_races_hide(monkeypatch, duo, tmp_path):
    """watch 线程正在 push / 合并发送 evaluate_js 时窗口被 hide()：统计「窗口销毁之后还收到的 evaluate_js」条数（不应该有）。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    after = []
    orig_install_win = F.FakeWin.evaluate_js

    def ev(self, s):
        if self.destroyed:
            after.append(s[:40])
        return orig_install_win(self, s)
    monkeypatch.setattr(F.FakeWin, "evaluate_js", ev)
    rounds = 0
    for i in range(40):
        if m.win is None:
            open_round([a, b]) if not a.p.round else None
            m.dismissed = -1
            m.on_phase("Lobby")
            m.on_phase("ChampSelect")
            if m.win is None:
                continue
            m._on_loaded()
        m.win.js_delay = 0.002
        stop = threading.Event()

        def spam():
            while not stop.is_set():
                m.push(force=True)
        t = threading.Thread(target=spam)
        t.start()
        time.sleep(0.01)
        m.hide()
        stop.set()
        t.join()
        rounds += 1
    time.sleep(0.2)
    print("rounds", rounds, "js after destroy", len(after), after[:3])
    assert rounds > 5
    assert not after, f"BROKEN(轻)：窗口销毁后仍有 {len(after)} 条 evaluate_js 打到旧窗口"


# ---------------------------------------------------------------- S11：坏的 bets_mini_note.json
@pytest.mark.parametrize("body", [
    '{"id": "abc", "lost": []}',
    '{"id": 1, "lost": [{"market": "dmg", "add": "50x"}]}',
    '{"id": 1, "lost": [{"market": "dmg", "add": 1e400}]}',
    '{"id": NaN, "lost": []}',
    '{"id": 1, "lost": [{"market": "dmg", "add": 50}]}',
    '[1,2,3]',
    'not json',
    '',
])
def test_S11_corrupt_note_file(tmp_path, body):
    (tmp_path / BM.NOTE_FILE).write_text(body, encoding="utf-8")
    app = types.SimpleNamespace(cfg=types.SimpleNamespace(general={}), url="", window_ok=True, browser_mode=False, party=None)
    try:
        m = BM.BetsMini(app, None, note_dir=str(tmp_path))
        res = ("ok", m.note)
    except Exception as e:                              # noqa: BLE001
        res = ("crash", f"{type(e).__name__}: {e}")
    left = os.path.exists(tmp_path / BM.NOTE_FILE)
    print(repr(body), "->", res, "file left:", left)
    assert res[0] == "ok", f"BROKEN: 坏提示文件让 BetsMini() 构造抛异常（App 启动会失败）：{res[1]}"


# ---------------------------------------------------------------- S2b：大量随机交错（压力）
def test_S2b_random_interleaving_soak(monkeypatch, duo, tmp_path):
    """真线程 watch 循环 + 随机 stage / undo / borrow / 阶段切换，跑 ~6 秒。账：escrow 之和 == 进过 bet_place 且成功的金额之和；
    没有任何一个盘口超过 300；没有负余额以外的异常。"""
    a, b = duo
    a.coins.data["balance"] = 2000
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None, 3)
    m._on_loaded()
    ok_amt = {k: 0 for k in BM.MARKETS}
    lk = threading.Lock()
    orig = a.p.bet_place

    def bp(mk, add, borrow=False):
        r = orig(mk, add, borrow)
        with lk:
            ok_amt[mk] += add
        return r
    a.p.bet_place = bp
    rnd = random.Random(SEED)
    errs = []
    end = time.monotonic() + 6
    stop = threading.Event()

    def clicker(k):
        rr = random.Random(SEED + k)
        while not stop.is_set():
            mk = rr.choice(BM.MARKETS)
            op = rr.random()
            try:
                if op < 0.5:
                    m.stage(mk, rr.choice([10, 50, 100]))
                elif op < 0.8:
                    m.undo(mk)
                else:
                    m.borrow(mk, 10)
            except C.CoinError:
                pass
            except Exception as e:                       # noqa: BLE001
                errs.append(repr(e))
            time.sleep(rr.random() * 0.05)
    ts = [threading.Thread(target=clicker, args=(k,)) for k in range(3)]
    [t.start() for t in ts]
    while time.monotonic() < end:
        time.sleep(rnd.random() * 0.8)
        if rnd.random() < 0.15:
            m.dismissed = -1
            m.on_phase("Lobby")
            m.on_phase("ChampSelect")
            m.recheck()
            if m.win is not None and not m._loaded:
                m._on_loaded()
    stop.set()
    [t.join() for t in ts]
    m.on_phase("GameStart")
    time.sleep(0.5)
    esc = {k: placed(a, k) for k in BM.MARKETS}
    print("escrow", esc, "bet_place ok", ok_amt, "errs", errs[:5], "balance", a.coins.balance)
    m.shutdown()
    assert not errs, f"BROKEN: 非 CoinError 异常 {errs[:3]}"
    assert all(v <= 300 for v in esc.values()), f"BROKEN: 单盘超过 300：{esc}"
