"""押注小窗后端（R-007 PR D1，seamstress/bets_mini.py）：用真的 PartySync + 本地模拟中转跑选人 → 开局。

覆盖：下注 / 撤回（1.5 秒撤回期，到点只调一次 bet_place）/ 借币（确认后免撤回期；关掉确认时自动借；超额度）/ 加满 300 /
「已锁定」只在 bet_state 真是 locked 时出现 / 窗口以任何方式消失时撤回期里的注作废 + 主窗口提示（开局、点 ×、选人取消、关掉设置、
退出程序）/ 离线 / × 后这一次选人不再弹、下一次照弹 / 隐藏后零 evaluate_js、零状态计算、后台线程退出 / 摘要没变不推送 /
新接口和 PARTY_APIS 同一套本机来源校验 / /ui-tokens.css 与 index.html 逐字相同 / 退场时长与 token 一致 / 进入选人到建窗口的耗时。"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
pytest.importorskip("websockets")
pytest.importorskip("websocket")

from seamstress import bets_mini as BM, coins as C, config  # noqa: E402
from seamstress.miniwin import Rect  # noqa: E402
from tests import mini_fakes as F  # noqa: E402
from test_party import Cli, MockRelay, p2_ready, open_round, all_phase, wait  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def adv(self, s):
        self.t += s


@pytest.fixture
def relay():
    r = MockRelay()
    yield r


@pytest.fixture
def duo(tmp_path, relay):
    url = relay.start()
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
    assert m.win is not None, "选人开盘时应该弹出"
    m._on_loaded()
    return rnd


def placed(cli, market):
    return int(cli.coins.escrow_view().get(market, 0) or 0)


def fire(m, secs=BM.UNDO_SECS + 0.01):
    m.clk.adv(secs)
    m.step()


@pytest.fixture
def ann(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    yield m, a, b
    m.hide()


# ---------------------------------------------------------------- 弹出条件
def test_default_is_one_constant_and_off(monkeypatch, duo, tmp_path):
    assert config.BETS_MINI_DEFAULT is False and config.DEFAULT_GENERAL["bets_mini"] is config.BETS_MINI_DEFAULT
    assert {"bets_mini", "bets_mini_x", "bets_mini_y"} <= set(config.SETTINGS_GENERAL_KEYS)
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    a.cfg.general.pop("bets_mini")
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert m.win is None and not m.made                   # 默认关：不弹
    a.cfg.general["bets_mini"] = True
    m.recheck()
    assert m.win is not None


def test_pops_up_only_when_betting_is_open(ann):
    m, a, b = ann
    m.on_phase("Lobby")
    assert m.win is None
    a.cfg.general["bets_enabled"] = False
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert m.win is None
    a.cfg.general["bets_enabled"] = True
    m.recheck()
    assert m.win is not None
    kw = m.made[0].kw
    assert kw["focus"] is False and kw["on_top"] and (kw["width"], kw["height"]) == (304, 368) and (kw["x"], kw["y"]) == (1608, 180)
    assert m.made[0].url.endswith("bets_mini.html?theme=" + config._clean_general("ui_theme", a.cfg.general.get("ui_theme")))


def test_not_open_yet_rechecks_every_second_in_process(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.on_phase("ChampSelect")                             # a 先进选人，b 还在大厅：PartySync 还没开盘
    assert m.win is None and m._arm_thread is not None and m._arm_thread.is_alive()
    all_phase([a, b], "ChampSelect")
    assert wait(lambda: m.win is not None, 6)             # 复查（1 秒一次，进程内）开盘后弹出
    assert F.wait_until(lambda: not m._arm_thread.is_alive(), 2.0)
    m.hide()


def test_arm_loop_stops_when_leaving_champ_select(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.on_phase("ChampSelect")                             # b 还在大厅：没开盘，复查线程在等
    t = m._arm_thread
    assert t.is_alive()
    m.on_phase("Lobby")
    m._arm_kick.set()
    t.join(2.0)
    assert not t.is_alive()


# ---------------------------------------------------------------- 下注 / 撤回
def test_stage_waits_the_undo_period_then_places_once(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    calls = []
    orig = a.p.bet_place
    a.p.bet_place = lambda *x: (calls.append(x), orig(*x))[1]
    v = m.stage("dmg", 50)["view"]
    pend = next(x for x in v["markets"] if x["id"] == "dmg")["pending"]
    assert pend["add"] == 50 and v["left"]["dmg"] == 1500 and v["undo_ms"] == 1500
    assert a.coins.balance == 1200 and placed(a, "dmg") == 0          # 撤回期里：没扣币、没发
    m.clk.adv(1.2)
    m.step()
    assert not calls
    fire(m, 0.31)
    assert calls == [("dmg", 50, False)] and placed(a, "dmg") == 50 and a.coins.balance == 1150
    for _ in range(5):
        fire(m)
    assert len(calls) == 1                                             # 到点只发一次
    assert wait(lambda: (b.p.snap or {}).get("bets", {}).get(a.pid, {}).get("dmg") == 50)
    mk = next(x for x in m.view()["markets"] if x["id"] == "dmg")
    assert mk["mine"] == 50 and mk["pending"] is None


def test_undo_sends_nothing(ann, relay):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("tank", 100)
    m.clk.adv(0.7)
    r = m.undo("tank")
    assert r["undone"]
    fire(m, 5)
    assert a.coins.balance == 1200 and placed(a, "tank") == 0
    assert not any(mk["pending"] for mk in m.view()["markets"])
    assert m.undo("tank")["undone"] is False


def test_one_pending_per_market_other_markets_free(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 10)
    with pytest.raises(C.CoinError) as e:
        m.stage("dmg", 50)
    assert e.value.code == "pending"
    m.stage("both", 10)
    fire(m)
    assert placed(a, "dmg") == 10 and placed(a, "both") == 10


def test_raise_to_max_and_over_max(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 300)
    fire(m)
    assert placed(a, "dmg") == 300
    with pytest.raises(C.CoinError) as e:
        m.stage("dmg", 10)
    assert e.value.code == "max_stake"
    with pytest.raises(C.CoinError) as e:
        m.stage("dmg", True)
    assert e.value.code == "bad_amount"
    with pytest.raises(C.CoinError):
        m.stage("nope", 10)


# ---------------------------------------------------------------- 借币
def test_borrow_confirm_skips_the_undo_period(monkeypatch, duo, tmp_path):
    a, b = duo
    a.coins.data["balance"] = 30
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    r = m.stage("tank", 50)
    assert r["borrow"]["need"] == 20 and r["borrow"]["err"] == "" and r["borrow"]["room"] > 0
    assert not any(mk["pending"] for mk in r["view"]["markets"])      # 还没确认：没进撤回期
    m.borrow("tank", 50)                                               # 确认 = 直接发
    assert placed(a, "tank") == 50 and a.coins.balance == 0 and a.coins.view()["loan"]["pending"]["amount"] == 20
    m.hide()


# ---------------------------------------------------------------- 借币确认幂等（2.4.0 压测 B1）
def _borrow_setup(monkeypatch, duo, tmp_path, bal=30):
    a, b = duo
    a.coins.data["balance"] = bal
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    calls = []
    orig = a.p.bet_place
    a.p.bet_place = lambda *x: (calls.append(x), orig(*x))[1]
    return a, m, calls


def test_borrow_confirm_twice_places_once(monkeypatch, duo, tmp_path):
    """同一次确认提交两次（双击 / 连按回车）：第二次 borrow_used，只下一注、只借一次。"""
    a, m, calls = _borrow_setup(monkeypatch, duo, tmp_path)
    tok = m.stage("tank", 50)["borrow"]["tok"]
    assert tok
    m.borrow("tank", 50, tok)
    with pytest.raises(C.CoinError) as e:
        m.borrow("tank", 50, tok)
    assert e.value.code == "borrow_used"
    assert len(calls) == 1 and placed(a, "tank") == 50 and a.coins.view()["loan"]["pending"]["amount"] == 20
    m.hide()


@pytest.mark.parametrize("n", [2, 8])
def test_borrow_confirm_concurrent_submits_place_once(monkeypatch, duo, tmp_path, n):
    """n 个请求同时带着同一次确认到达（后端慢）：恰好一个成功，其余 borrow_used；币和借款只动一次。"""
    a, m, calls = _borrow_setup(monkeypatch, duo, tmp_path)
    tok = m.stage("tank", 50)["borrow"]["tok"]
    orig = a.p.bet_place
    a.p.bet_place = lambda *x: (time.sleep(0.05), orig(*x))[1]          # 下注慢：并发请求一定在第一笔落账前到达
    ok, errs, go = [], [], threading.Event()

    def one():
        go.wait()
        try:
            m.borrow("tank", 50, tok)
            ok.append(1)
        except C.CoinError as e:
            errs.append(e.code)
    ts = [threading.Thread(target=one) for _ in range(n)]
    [t.start() for t in ts]
    go.set()
    [t.join(5) for t in ts]
    assert len(ok) == 1 and errs == ["borrow_used"] * (n - 1), (ok, errs)
    assert len(calls) == 1 and placed(a, "tank") == 50 and a.coins.view()["loan"]["pending"]["amount"] == 20
    m.hide()


def test_borrow_confirm_rejects_wrong_or_stale_tokens(monkeypatch, duo, tmp_path):
    """确认号对不上、金额对不上、同盘口新确认把旧号作废、窗口换过一轮（gen）：都 borrow_used，一注不下。"""
    a, m, calls = _borrow_setup(monkeypatch, duo, tmp_path)
    t1 = m.stage("tank", 50)["borrow"]["tok"]
    with pytest.raises(C.CoinError) as e:
        m.borrow("tank", 50, "forged")
    assert e.value.code == "borrow_used"
    t2 = m.stage("tank", 50)["borrow"]["tok"]                          # 号在上一下被认领作废了：重新确认才有新号
    assert t2 != t1
    t3 = m.stage("tank", 100)["borrow"]["tok"]                         # 同盘口又弹了一次确认：t2 作废
    for tok, add in ((t2, 50), (t3, 50)):
        with pytest.raises(C.CoinError) as e:
            m.borrow("tank", add, tok)
        assert e.value.code == "borrow_used"
    t4 = m.stage("tank", 50)["borrow"]["tok"]
    with m.lock:
        m._gen += 1                                                    # 窗口收起又打开（open / close / hide 都会 +1）
    with pytest.raises(C.CoinError) as e:
        m.borrow("tank", 50, t4)
    assert e.value.code == "borrow_used"
    assert calls == [] and placed(a, "tank") == 0 and a.coins.balance == 30
    m.hide()


def test_borrow_confirm_rejects_a_different_amount(monkeypatch, duo, tmp_path):
    """确认的是 50，拿同一个确认号提交 80：borrow_used，一注不下（PM 审 #127 变异 1）。"""
    a, m, calls = _borrow_setup(monkeypatch, duo, tmp_path)
    tok = m.stage("tank", 50)["borrow"]["tok"]
    with pytest.raises(C.CoinError) as e:
        m.borrow("tank", 80, tok)
    assert e.value.code == "borrow_used"
    assert calls == [] and placed(a, "tank") == 0 and a.coins.balance == 30
    m.hide()


def test_direct_stage_voids_the_open_borrow_confirm(monkeypatch, duo, tmp_path):
    """弹出借币确认后，同一盘口改成直接下注（余额够的小额）：旧确认号作废（PM 审 #127 变异 2）。"""
    a, m, calls = _borrow_setup(monkeypatch, duo, tmp_path)
    tok = m.stage("tank", 50)["borrow"]["tok"]
    r = m.stage("tank", 10)                                            # 余额 30 够：直接进撤回期
    assert "borrow" not in r
    m.undo("tank")                                                     # 撤回这笔，盘口空出来：只剩旧确认号能不能用的问题
    with pytest.raises(C.CoinError) as e:
        m.borrow("tank", 50, tok)
    assert e.value.code == "borrow_used"
    assert calls == [] and placed(a, "tank") == 0 and a.coins.balance == 30
    m.hide()


def test_borrow_without_token_still_only_once(monkeypatch, duo, tmp_path):
    """不带确认号的旧调用方式（测试 / 脚本）：仍只按这次确认认领一次。"""
    a, m, calls = _borrow_setup(monkeypatch, duo, tmp_path)
    m.stage("tank", 50)
    m.borrow("tank", 50)
    with pytest.raises(C.CoinError):
        m.borrow("tank", 50)
    with pytest.raises(C.CoinError):
        m.borrow("dmg", 50)                                            # 这个盘口没有弹过确认
    assert len(calls) == 1 and placed(a, "tank") == 50
    m.hide()


def test_borrow_over_the_limit_says_so(monkeypatch, duo, tmp_path):
    a, b = duo
    a.coins.data["balance"] = 0
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path)
    monkeypatch.setattr(a.coins, "limit", lambda: (20, {}))
    enter_cs(m, [a, b])
    r = m.stage("dmg", 50)
    assert r["borrow"]["err"] == "loan_limit" and r["borrow"]["room"] == 20
    with pytest.raises(C.CoinError) as e:
        m.borrow("dmg", 50)
    assert e.value.code == "loan_limit" and a.coins.balance == 0
    m.hide()


def test_loan_confirm_off_borrows_automatically_after_the_undo_period(monkeypatch, duo, tmp_path):
    a, b = duo
    a.coins.data["balance"] = 30
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path, loan_confirm=False)
    enter_cs(m, [a, b])
    r = m.stage("dmg", 50)
    assert "borrow" not in r and next(x for x in r["view"]["markets"] if x["id"] == "dmg")["pending"]["borrow"] is True
    fire(m)
    assert placed(a, "dmg") == 50 and a.coins.balance == 0
    m.hide()


# ---------------------------------------------------------------- 「已锁定」
def test_game_start_says_game_on_not_locked(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    all_phase([a, b], "GameStart")
    m.on_phase("GameStart")
    assert a.p.bet_state()[0] == "open"                                # 中转还没锁（主窗口这时还能下注）
    assert F.wait_until(lambda: any("miniClose('lock'" in j for j in m.made[0].js))
    v = json.loads(re.search(r"miniClose\('lock', (.*)\)$", next(j for j in m.made[0].js if "miniClose" in j)).group(1))
    assert v["phase"] == "game" and v["locked"] is False and v["closing"] == "lock"


def test_locked_only_when_bet_state_is_locked(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    for c in (a, b):
        c.p.loaded = lambda: True
    all_phase([a, b], "InProgress")
    assert wait(lambda: a.p.bet_state()[0] == "locked")
    assert m.view(closing="lock")["locked"] is True


# ---------------------------------------------------------------- 窗口消失 → 没发出的注作废 + 主窗口提示
def test_game_start_voids_pending_and_keeps_coins(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 50)
    fire(m)
    m.stage("dmg", 100)                                                # 加注还在撤回期
    m.stage("tank", 10)
    m.clk.adv(0.5)
    all_phase([a, b], "GameStart")
    m.on_phase("GameStart")
    fire(m, 5)
    assert placed(a, "dmg") == 50 and placed(a, "tank") == 0 and a.coins.balance == 1150
    assert m.note["why"] == "lock" and sorted((x["market"], x["add"]) for x in m.note["lost"]) == [("dmg", 100), ("tank", 10)]
    assert F.wait_until(lambda: any("miniClose('lost'" in j for j in m.made[0].js))
    v = m.view()
    assert v["phase"] == "game" and {x["market"] for x in v["lost"]} == {"dmg", "tank"}
    assert m.EXIT_MS["lost"] > m.EXIT_MS["lock"]


def test_user_close_voids_and_dismisses_this_champ_select_only(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("both", 20)
    m.user_close()
    fire(m, 5)
    assert placed(a, "both") == 0 and a.coins.balance == 1200 and m.note["why"] == "user"
    assert F.wait_until(lambda: m.win is None, 1.5)
    m.check()
    assert m.win is None                                               # 这一次选人不再弹
    m.on_phase("Lobby")
    m.on_phase("ChampSelect")                                          # 下一次选人照弹
    assert m.win is not None


def test_champ_select_cancel_voids_pending_and_shows_the_refund(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 50)
    fire(m)
    m.view()
    m.stage("tank", 30)
    all_phase([a, b], "Matchmaking")                                   # 有人秒退
    m.on_phase("Matchmaking")
    assert m.note["why"] == "cancel" and m.note["lost"] == [{"market": "tank", "add": 30}]
    assert wait(lambda: a.p.bet_state()[0] == "cancelled")
    m.step()
    assert m.closing == "cancel" and m._void == {"dmg": 50}
    assert F.wait_until(lambda: any("miniClose('cancel'" in j for j in m.made[0].js))
    assert a.coins.balance == 1200 and placed(a, "tank") == 0


def test_cancel_not_confirmed_closes_without_claiming_a_refund(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.on_phase("Lobby")
    m.party.bet_state = lambda: ("closed", "phase")
    m.clk.adv(BM.VOID_WAIT_SECS + 0.1)
    m.step()
    assert m.closing == "phase" and m._void is None


def test_setting_off_hides_and_voids(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 10)
    a.cfg.general["bets_mini"] = False
    m.recheck()
    assert m.win is None and m.made[0].destroyed and m.note["why"] == "off"
    fire(m, 5)
    assert placed(a, "dmg") == 0


def test_window_closed_by_the_system_voids(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 10)
    m.made[0].events.closed.fire()
    assert m.win is None and m.note["why"] == "closed"
    fire(m, 5)
    assert placed(a, "dmg") == 0


def test_quit_voids_and_the_note_survives_a_restart(ann, tmp_path):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("both", 40)
    m.shutdown()
    assert m.win is None and m.note["why"] == "quit" and os.path.exists(tmp_path / BM.NOTE_FILE)
    fire(m, 5)
    assert placed(a, "both") == 0 and a.coins.balance == 1200
    m2 = BM.BetsMini(m.app, a.p, note_dir=str(tmp_path))
    assert m2.note["why"] == "quit" and m2.note["lost"] == [{"market": "both", "add": 40}]
    assert not os.path.exists(tmp_path / BM.NOTE_FILE)                # 只提示一次


# ---------------------------------------------------------------- 离线
def test_offline_state_and_failed_send_takes_nothing(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 50)
    a.p._connect = lambda url: (_ for _ in ()).throw(OSError("no network"))     # 断开后连不回去
    a.p._close()
    v = m.view()
    assert v["phase"] == "offline" and v["reason"] == "offline" and not v["can_bet"]
    fire(m)
    mk = next(x for x in m.view()["markets"] if x["id"] == "dmg")
    assert mk["err"]["code"] == "offline" and placed(a, "dmg") == 0 and a.coins.balance == 1200
    with pytest.raises(C.CoinError) as e:
        m.stage("tank", 10)
    assert e.value.code == "offline"
    m.clk.adv(BM.ERR_SECS + 0.1)
    m.step()
    assert next(x for x in m.view()["markets"] if x["id"] == "dmg")["err"] is None


# ---------------------------------------------------------------- 推送：摘要比对，没变不推；隐藏后什么都不做
def test_push_only_when_the_digest_changes(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    assert m.push()
    n = m.push_count
    for _ in range(10):
        m.clk.adv(BM.PUSH_SECS)
        m.push()
    assert m.push_count == n                                            # 没变：不推
    m.stage("dmg", 50)
    m.clk.adv(BM.PUSH_SECS)
    m.push()
    assert m.push_count == n + 1
    m.clk.adv(0.3)
    m.push()
    assert m.push_count == n + 1                                         # 剩余时间不算变化（页面自己按下发的时长走线）


def test_hidden_means_zero_evaluate_js_zero_state_reads_and_no_threads(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None)
    m._on_loaded()
    assert F.wait_until(lambda: m.push_count >= 1)
    reads = []
    orig = a.p.party_view
    a.p.party_view = lambda: (reads.append(1), orig())[1]
    win = m.win
    m.user_close()
    assert F.wait_until(lambda: m.win is None, 2.0)
    names = lambda: [t.name for t in threading.enumerate() if t.name.startswith("mini-bets_mini")]   # noqa: E731
    assert F.wait_until(lambda: not [n for n in names() if not n.endswith("-js")], 1.0), names()
    js, rd, views = len(win.js), len(reads), m.view_count
    time.sleep(1.0)                                                     # 4 个推送周期
    assert len(win.js) == js and len(reads) == rd and m.view_count == views


def test_page_never_polls():
    """bets_mini.html：没有 setInterval；请求只有加载时的 bets_mini_state 和按钮 / 悬停触发的那几个。"""
    src = open(os.path.join(ROOT, "seamstress", "ui", "bets_mini.html"), encoding="utf-8").read()
    assert "setInterval" not in src
    calls = set(re.findall(r"api\('([a-z_]+)'", src))
    assert calls == {"bets_mini_state", "bets_mini_stage", "bets_mini_undo", "bets_mini_borrow", "bets_mini_close",
                     "bets_mini_full", "bet_preview"}


# ---------------------------------------------------------------- 接口防护（PM 追加 D）
def test_new_apis_go_through_the_same_local_check():
    """BETS_MINI_APIS 和 PARTY_APIS 走同一个 do_POST（只认本程序页面的 Origin）→ 同一个 app.api 分发；GET 不执行任何接口。"""
    import urllib.error
    import urllib.request
    from seamstress import app as app_mod
    assert set(BM.BETS_MINI_APIS).isdisjoint(app_mod.PARTY_APIS)
    hits = []

    class Fake:
        def api(self, name, a):
            hits.append(name)
            return {"ok": name}

    srv = app_mod.App.make_server(Fake())
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    port = srv.server_address[1]

    def call(name, origin=None, method="POST"):
        h = {"Content-Type": "application/json"}
        if origin:
            h["Origin"] = origin
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{name}", data=b"{}" if method == "POST" else None,
                                     headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    try:
        for name in BM.BETS_MINI_APIS + app_mod.PARTY_APIS:
            assert call(name, origin="http://evil.example") == 403, name
            assert call(name, origin="http://127.0.0.1:1") == 403, name             # 别的本机端口也不行
            assert call(name, method="GET") == 404, name
        assert hits == []
        for name in BM.BETS_MINI_APIS:
            assert call(name, origin=f"http://127.0.0.1:{port}") == 200
        assert hits == list(BM.BETS_MINI_APIS)
    finally:
        srv.shutdown()
        srv.server_close()


def test_every_bets_mini_api_is_dispatched_only_from_app_api():
    import inspect
    from seamstress import app as app_mod
    src = inspect.getsource(app_mod)
    assert src.count("bets_mini_api(") == 1 and "if name in BETS_MINI_APIS:" in src
    get_src = inspect.getsource(app_mod.App.make_server)
    do_get = get_src[get_src.index("def do_GET"):get_src.index("def do_POST")]
    assert "app.api(" not in do_get and "bets_mini" not in do_get


def test_ui_tokens_css_is_the_index_tables_verbatim():
    from seamstress import app as app_mod
    css = app_mod.ui_tokens_css()
    idx = open(os.path.join(ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    for rx in (r"(?m)^:root\{.*?\n\}", r'(?m)^html\[data-theme="ink"\]\{.*?\n\}', r'(?m)^html\[data-theme="blue-white"\]\{.*?\n\}'):
        assert re.search(rx, idx, re.S).group(0) in css
    assert "--surface-1-solid" in css and "--d-enter-title-delay" in css


def test_exit_times_match_the_tokens():
    idx = open(os.path.join(ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    root = re.search(r"(?m)^:root\{.*?\n\}", idx, re.S).group(0)
    tok = {k: float(v) / 1000 for k, v in re.findall(r"(--d-[\w-]+):(\d+)ms", root)}
    base, edge, toast = tok["--d-base"], tok["--d-edge"], tok["--d-toast"]
    want = {"user": base, "phase": base, "preview": base, "lock": edge + base, "lost": edge + toast + base, "cancel": toast + base}
    assert {k: round(v, 3) for k, v in BM.EXIT_MS.items()} == {k: round(v, 3) for k, v in want.items()}
    assert tok["--d-toast-act"] == BM.ERR_SECS


# ---------------------------------------------------------------- 预览 / 进入选人到出现
def test_preview_is_a_sample_and_closes_itself(monkeypatch, duo, tmp_path):
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path)
    assert m.preview()
    v = m.view()
    assert v["phase"] == "preview" and not v["can_bet"] and [x["pool"] for x in v["markets"]] == [120, 40, 0]
    m._on_loaded()
    with pytest.raises(C.CoinError):
        m.stage("dmg", 10)
    m.clk.adv(BM.PREVIEW_SECS + 0.1)
    m.step()
    assert m.closing == "preview"
    m.hide()


def test_time_from_champ_select_to_window(monkeypatch, duo, tmp_path):
    """进入选人 → 建窗口（后端部分）。真机上再加 watcher 的 1 秒轮询和 WebView 启动，见 PR-BODY / 真机清单 W15。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    open_round([a, b])
    t0 = time.monotonic()
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None, 2.0)
    dt = time.monotonic() - t0
    assert dt < 1.5 and m.t_open is not None            # 后端部分实测几毫秒；放宽到 1.5 秒给 Windows CI 留余量（review 小问题）
    print(f"\n[perf] 进入选人 → create_window：{dt * 1000:.1f} ms")
    m.hide()


# ================================================================ CHECK-1（review B1 / B2、QA 中-2 / 中-3 / 中-4 / 低-1、review 建议 3 / 7）
class _MainWin:
    """主窗口替身：destroy 时记下那一刻押注小窗还在不在。"""

    def __init__(self, m):
        self.m, self.seen = m, None

    def destroy(self):
        self.seen = {"mini_win": self.m.win, "mini_destroyed": all(w.destroyed for w in self.m.made), "note": self.m.note}


def _bare_app(m, cli):
    from seamstress import app as app_mod
    a = app_mod.App.__new__(app_mod.App)
    a.cfg = cli.cfg
    a.libs = {__import__('seamstress.players', fromlist=['x']).current(cli.cfg.general): None}
    a.quit_event = threading.Event()
    a.app_proc = None
    a.window_ok = True
    a.bets_mini = m
    a.overlay = types.SimpleNamespace(hide=lambda: None)
    a._pull_ui_pending = lambda *x: 0
    a.window = _MainWin(m)
    return a


@pytest.mark.parametrize("path", ["quit", "closing"])
def test_real_quit_path_closes_the_mini_before_the_main_window(ann, tmp_path, path):
    """review B1：走真实的退出路径（App.api('quit') / 主窗口 closing 事件）。主窗口销毁**之前**押注小窗已经作废撤回期里的注、
    写好下次启动的提示、销毁窗口；之后推进时钟也不扣币；下次启动读到提示（why=quit）。"""
    from seamstress import app as app_mod
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("both", 40)
    A = _bare_app(m, a)
    if path == "quit":
        assert app_mod.App.api(A, "quit", {}) is True
        seen = A.window.seen
    else:
        A._on_main_closing()
        seen = {"mini_win": m.win, "mini_destroyed": all(w.destroyed for w in m.made), "note": m.note}
    assert seen is not None and seen["mini_win"] is None and seen["mini_destroyed"], seen
    assert seen["note"]["why"] == "quit" and seen["note"]["lost"] == [{"market": "both", "add": 40}]
    assert os.path.exists(tmp_path / BM.NOTE_FILE)
    fire(m, 5)
    assert placed(a, "both") == 0 and a.coins.balance == 1200
    m.check()
    assert m.win is None                                                # 退出中不会再弹
    m2 = BM.BetsMini(m.app, a.p, note_dir=str(tmp_path))
    assert m2.note["why"] == "quit" and m2.note["lost"] == [{"market": "both", "add": 40}]


def test_real_quit_with_threads_sends_nothing(monkeypatch, duo, tmp_path):
    """review B1（真时钟、后台线程开着）：退出后撤回期到点也不发。"""
    from seamstress import app as app_mod
    a, b = duo
    before = set(threading.enumerate())                                 # 只看这个小窗起的线程（别的用例留下的不算）
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None)
    m._on_loaded()
    m.stage("dmg", 50)
    app_mod.App.api(_bare_app(m, a), "quit", {})
    time.sleep(BM.UNDO_SECS + 0.6)
    assert placed(a, "dmg") == 0 and a.coins.balance == 1200 and m.note["why"] == "quit"
    names = lambda: [t.name for t in set(threading.enumerate()) - before   # noqa: E731
                     if t.name.startswith("mini-bets_mini") and not t.name.endswith("-js")]
    assert F.wait_until(lambda: not names(), 3.0), names()


def test_stage_racing_game_start_never_sends(ann):
    """review B2 / QA 中-3：stage 校验通过之后、写进撤回期之前开局 → 不写、不发，进主窗口提示（和同一次收起作废的注并在一条里）。"""
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("tank", 10)
    orig = a.p.bet_preview

    def preview(*x):
        r = orig(*x)
        all_phase([a, b], "GameStart")
        m.on_phase("GameStart")
        return r
    a.p.bet_preview = preview
    with pytest.raises(C.CoinError) as e:
        m.stage("dmg", 50)
    a.p.bet_preview = orig
    assert e.value.code == "closed" and not m._pending
    fire(m, 5)
    assert placed(a, "dmg") == 0 and placed(a, "tank") == 0 and a.coins.balance == 1200
    assert m.note["why"] == "lock" and sorted((x["market"], x["add"]) for x in m.note["lost"]) == [("dmg", 50), ("tank", 10)]


def test_due_while_the_window_is_closing_is_void(ann):
    """QA 中-3：收起期间（任何退场动画中）到点的注一律作废、主窗口提示，不发。"""
    m, a, b = ann
    enter_cs(m, [a, b])
    with m.lock:                                                       # 模拟「已经写进撤回期，随后窗口开始收起」
        m._pid += 1
        m._pending["dmg"] = {"add": 50, "borrow": False, "deadline": m.clk() + BM.UNDO_SECS, "id": m._pid}
    m.close("phase")
    assert m.closing == "phase"
    fire(m, 5)
    assert placed(a, "dmg") == 0 and a.coins.balance == 1200
    assert m.note["why"] == "phase" and m.note["lost"] == [{"market": "dmg", "add": 50}]


def test_stage_racing_game_start_realtime(monkeypatch, duo, tmp_path):
    """QA 中-3 的原始复现（真时钟、lost 退场 3.32 秒比撤回期长）：撞在开局那一刻点的筹码不会在开局后发出。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    open_round([a, b])
    m.on_phase("ChampSelect")
    assert F.wait_until(lambda: m.win is not None)
    m._on_loaded()
    m.stage("tank", 10)
    orig = a.p.bet_preview

    def preview(*x):
        r = orig(*x)
        m.on_phase("GameStart")
        return r
    a.p.bet_preview = preview
    with pytest.raises(C.CoinError):
        m.stage("dmg", 50)
    a.p.bet_preview = orig
    time.sleep(BM.UNDO_SECS + 0.8)
    try:
        assert placed(a, "dmg") == 0 and placed(a, "tank") == 0
        assert {x["market"] for x in m.note["lost"]} == {"dmg", "tank"}
    finally:
        m.hide()


class _Guarded(dict):
    """只许持锁时读写（review 建议 3：_err 在 watch 线程和 HTTP 线程里都会改）。"""

    def __init__(self, lock):
        super().__init__()
        self.lk = lock

    def _chk(self):
        assert self.lk._is_owned(), "没持锁就读写了 _err"

    def items(self):
        self._chk()
        return super().items()

    def pop(self, *a):
        self._chk()
        return super().pop(*a)

    def __setitem__(self, k, v):
        self._chk()
        super().__setitem__(k, v)

    def __iter__(self):
        self._chk()
        return super().__iter__()


def test_err_is_only_touched_under_the_lock(ann):
    m, a, b = ann
    enter_cs(m, [a, b])
    m._err = _Guarded(m.lock)
    a.p._connect = lambda url: (_ for _ in ()).throw(OSError("no network"))
    m.stage("dmg", 50)
    a.p._close()
    fire(m)                                                             # 到点发送失败 → 写 _err
    assert next(x for x in m.view()["markets"] if x["id"] == "dmg")["err"]["code"] == "offline"
    m.push(force=True)
    m.clk.adv(BM.ERR_SECS + 0.1)
    m.step()                                                            # 过期清掉
    assert "dmg" not in dict.keys(m._err)


def test_cross_market_shortfall_asks_to_borrow_right_away(monkeypatch, duo, tmp_path):
    """QA 中-2：余额 400，伤害 300 在撤回期里，再点承伤 300 → 当场弹借币确认（差 200），不是 1.5 秒后报余额不足。
    借入并押后，撤回期里那一笔到点也按借款发：两笔都押上，只借差额 200。"""
    a, b = duo
    a.coins.data["balance"] = 400
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path)
    enter_cs(m, [a, b])
    m.stage("dmg", 300)
    v = m.view()
    assert v["avail"] == 100 and v["balance"] == 400
    r = m.stage("tank", 300)
    assert r["borrow"]["need"] == 200 and r["borrow"]["err"] == "" and "tank" not in m._pending
    m.borrow("tank", 300)
    assert placed(a, "tank") == 300
    fire(m)
    assert placed(a, "dmg") == 300 and a.coins.balance == 0
    assert all(x["err"] is None for x in m.view()["markets"])


def test_cross_market_shortfall_without_confirm_borrows_both(monkeypatch, duo, tmp_path):
    a, b = duo
    a.coins.data["balance"] = 400
    a.coins._save()
    m = make_mini(monkeypatch, a, tmp_path, loan_confirm=False)
    enter_cs(m, [a, b])
    m.stage("dmg", 300)
    assert "borrow" not in m.stage("tank", 300)                        # 关了借款确认：照旧自动借
    fire(m)
    assert placed(a, "dmg") == 300 and placed(a, "tank") == 300


def test_back_to_lobby_shows_the_refund_not_champ_select(ann):
    """QA 中-4：全队回大厅（PartySync 同一拍里 cancel 又清掉 cancelled，bet_state() 只见到 closed）→ 小窗按「本局取消、已退回」收起，
    等确认的那一两秒也不再画成「选人中 / 还没押」。"""
    m, a, b = ann
    enter_cs(m, [a, b])
    m.stage("dmg", 50)
    fire(m)
    m.view()
    m.stage("tank", 20)
    all_phase([a, b], "Lobby")
    m.on_phase("Lobby")
    assert m.note["why"] == "cancel" and m.note["lost"] == [{"market": "tank", "add": 20}]
    v = m.view()
    assert v["phase"] == "leaving" and not v["can_bet"], v["phase"]
    assert next(x for x in v["markets"] if x["id"] == "dmg")["mine"] == 50
    assert wait(lambda: a.p.prev_round and not a.p.round and a.coins.balance == 1200)
    assert a.p.bet_state()[0] != "cancelled"                            # 回大厅：看不到 cancelled（QA 实测只见 closed）
    m.step()
    assert m.closing == "cancel" and m._void == {"dmg": 50}
    assert F.wait_until(lambda: any("miniClose('cancel'" in j for j in m.made[0].js))
    assert m.view(closing="cancel")["phase"] == "void"


def test_preview_open_when_champ_select_starts_still_pops_the_real_one(monkeypatch, duo, tmp_path):
    """QA 低-1：设置页「预览位置」开着时进入选人：预览收起后，真的押注小窗照样出现。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    m.clock = time.monotonic
    monkeypatch.setattr(BM, "PREVIEW_SECS", 0.6)
    assert m.preview()
    m._on_loaded()
    open_round([a, b])
    m.on_phase("ChampSelect")
    try:
        assert F.wait_until(lambda: m.win is not None and not m.preview_mode, 5)
        assert len(m.made) == 2 and m.made[0].destroyed
    finally:
        m.hide()


def test_setting_off_starts_no_recheck_thread(monkeypatch, duo, tmp_path):
    """review 建议 7：押注小窗关着（默认）时进选人不起复查线程；打开时由 recheck() 起。"""
    a, b = duo
    m = make_mini(monkeypatch, a, tmp_path, threads=True)
    a.cfg.general["bets_mini"] = False
    m.on_phase("ChampSelect")
    assert m._arm_thread is None
    a.cfg.general["bets_mini"] = True
    m.recheck()
    assert m._arm_thread is not None
    m.on_phase("Lobby")
    assert F.wait_until(lambda: not m._arm_thread.is_alive(), 3)
