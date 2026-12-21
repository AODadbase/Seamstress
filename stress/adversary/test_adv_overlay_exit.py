"""对抗测试：赛后战报小窗（overlay.py）与退出流程（app._close_minis / App.shutdown）。

跑：cd /home/user/seamstress && python -m pytest -q -p no:cacheprovider stress/adversary/test_adv_overlay_exit.py -rA
"""
from __future__ import annotations

import os
import sys
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from seamstress import overlay as OV  # noqa: E402
from seamstress import bets_mini as BM  # noqa: E402
from tests import mini_fakes as F  # noqa: E402

FAKE_RP = {"head": {"win": True, "champion": "<img src=x onerror=alert(1)>"}, "radar": None, "trends": None,
           "card": "data:image/png;base64,AAAA", "card_motion": None, "game_id": 1, "theme": "gwen"}


def mk_overlay(monkeypatch):
    made = F.install(monkeypatch)
    monkeypatch.setattr(OV.config_mod, "save_settings", lambda *a, **k: None)
    monkeypatch.setattr(OV, "build_report", lambda *a, **k: dict(FAKE_RP))
    app = F.fake_app({"overlay": True, "overlay_secs": 60})
    ov = OV.Overlay(app)
    return ov, made, app


# ---------------------------------------------------------------- S10：退出后（小窗已关）赛后战报才画好
def test_S10_report_arrives_after_quit_closed_minis(monkeypatch):
    """App 的 quit：_close_minis() → ov.hide() → 销毁主窗口。pywebview 要所有窗口都关掉才退出事件循环、才会走到 App.shutdown()
    （那里才停音乐、起 15 秒兜底）。赛后战报在另一条线程里画（1–3 秒）：画完时 ov.on_report() 没有任何「正在退出」的判断 →
    又建了一个置顶小窗。期望：退出开始后不再建任何小窗。"""
    ov, made, app = mk_overlay(monkeypatch)
    ov.hide()                                         # = _close_minis() 里的 ov.hide()
    app.quit_event_set = True
    ov.on_report(types.SimpleNamespace())             # 画图线程这时才画完
    print("windows created after quit:", len(made), "win alive:", ov.win is not None, "deadline in", round(ov.deadline - time.monotonic(), 1), "s")
    ov.hide()
    assert not made, f"BROKEN: 退出开始后又建了 {len(made)} 个战报小窗（要等它 {ov.total} 秒倒计时关掉，进程才会走到 shutdown）"


def test_S10b_bets_mini_respects_shutdown_but_preview_does_not(monkeypatch):
    """对照组：押注小窗 shutdown() 之后 check() 不再弹（有 _shut）；但 preview() 没看 _shut。"""
    made = F.install(monkeypatch)
    app = F.fake_app({"bets_mini": True})
    app.party = None
    m = BM.BetsMini(app, None, note_dir=os.environ.get("TMPDIR", "/tmp"))
    m.threads = False
    m.shutdown()
    m.phase = "ChampSelect"
    opened_check = m.check()
    opened_prev = m.preview()
    print("after shutdown: check() ->", opened_check, "preview() ->", opened_prev, "windows:", len(made))
    m.hide()
    assert not opened_check
    assert not opened_prev, "BROKEN(轻): shutdown 之后 preview() 仍然建窗口"


# ---------------------------------------------------------------- S21：show() 在 close 退场中复用窗口 + 计时器
def test_S21_show_during_close_reuses_and_times_out(monkeypatch):
    ov, made, app = mk_overlay(monkeypatch)
    ov.show(dict(FAKE_RP), 1)
    w = ov.win
    ov._on_loaded()
    ov.close("phase")                                 # 进入下一次选人 → 退场 0.12+0.3 秒
    ov.phase = ""                                     # 秒退回大厅
    ov.show(dict(FAKE_RP), 1)                          # 退场中又来一份战报（重复投递 / 下一局）
    reused = ov.win is w
    time.sleep(0.6)
    mid = ov.win is not None
    ok = F.wait_until(lambda: ov.win is None, 3)
    print("reused", reused, "alive after old exit timer", mid, "closed by its own 1s timer", ok, "made", len(made))
    ov.hide()
    assert mid, "BROKEN: 旧的退场计时器把新战报的窗口关了"
    assert ok, "BROKEN: 新战报的倒计时没有关掉窗口"


def test_S21b_hold_never_released(monkeypatch):
    """页面发 hover 之后再也不来（WebView 卡住）：HOLD_TTL=3 秒后应当按移开处理，倒计时继续，窗口最终关掉。"""
    ov, made, app = mk_overlay(monkeypatch)
    monkeypatch.setattr(OV, "HOLD_TTL", 0.6)
    ov.show(dict(FAKE_RP), 1)
    ov._on_loaded()
    ov.state(hover=True)
    ok = F.wait_until(lambda: ov.win is None, 5)
    print("closed although hover never released:", ok)
    ov.hide()
    assert ok, "BROKEN: 悬停没释放时小窗永远不关"


def test_S21c_duplicate_report_concurrent(monkeypatch):
    """同一局的战报被投递两次、并发 on_report（两个线程）：最多留一个窗口，另一个要被销毁。"""
    made = F.install(monkeypatch, delay=0.05)
    monkeypatch.setattr(OV.config_mod, "save_settings", lambda *a, **k: None)
    monkeypatch.setattr(OV, "build_report", lambda *a, **k: dict(FAKE_RP))
    ov = OV.Overlay(F.fake_app({"overlay": True}))
    ts = [threading.Thread(target=ov.on_report, args=(object(),)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    live = [w for w in made if not w.destroyed]
    cur_ok = len(live) == 1 and ov.win is live[0]
    print("created", len(made), "live", len(live), "current is live", ov.win in live)
    ov.hide()
    assert cur_ok, f"BROKEN: 并发投递后留下 {len(live)} 个活窗口"
