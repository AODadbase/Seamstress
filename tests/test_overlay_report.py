"""赛后战报小窗（2.2.1）：内容（雷达卡 + 走势 PNG）、弹出 / 关闭时机（英雄选择 / 到时间 / 点 ×）、悬停暂停。

不开真窗口：把 webview.create_window 换成假的，只看 Overlay 的状态机。
"""
from __future__ import annotations

import os
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import overlay as OV, postgame as P  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402


def rift(seed=3, timeline=True):
    g = SIM.simulate(seed=seed, v5=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"] if timeline else None, "rank": None})
    P.assign_titles(rep)
    return rep


@pytest.fixture(scope="module")
def rep():
    return rift()


class FakeWin:
    def __init__(self, **kw):
        self.kw, self.js, self.destroyed = kw, [], False
        ev = types.SimpleNamespace()
        for n in ("loaded", "moved", "closed"):
            setattr(ev, n, _Ev())
        self.events = ev

    def evaluate_js(self, s):
        self.js.append(s)

    native = None

    def destroy(self):
        self.destroyed = True


class _Ev(list):
    def __iadd__(self, f):
        self.append(f)
        return self


@pytest.fixture
def ov(monkeypatch):
    made = []
    fake = types.SimpleNamespace(create_window=lambda *a, **kw: made.append(FakeWin(**kw)) or made[-1], screens=[])
    monkeypatch.setitem(sys.modules, "webview", fake)
    app = types.SimpleNamespace(cfg=types.SimpleNamespace(general={"overlay": True, "language": "zh", "overlay_secs": 60}),
                                url="http://127.0.0.1:1/", window_ok=True, browser_mode=False, postgame=None)
    o = OV.Overlay(app)
    o.made = made
    monkeypatch.setattr(OV.config_mod, "save_settings", lambda *a, **k: None)
    yield o
    o.hide()


def test_report_has_both_charts_on_the_rift(rep):
    rp = OV.build_report(rep, "zh")
    assert rp and rp["radar"].startswith("data:image/png;base64,") and rp["trends"].startswith("data:image/png;base64,")
    assert rp["card"].startswith("data:image/png;base64,")             # 排名整卡（右边一格可切换）
    h = rp["head"]
    me = next(p for p in rep.players if p.me)
    assert (h["k"], h["d"], h["a"]) == (me.kills, me.deaths, me.assists) and h["win"] == rep.win
    assert h["total"] is not None and 1 <= h["trank"] <= h["n_all"] == 10


def test_no_timeline_means_radar_only_and_a_narrow_window():
    rp = OV.build_report(rift(timeline=False), "en")
    assert rp and rp["radar"] and not rp["trends"] and rp["card"]       # 没有时间线：右边只有排名整卡（没有页签）
    assert OV._sized(rp) == OV._sized(dict(rp, card=None)) == OV._sized(None) == (436, 308)   # 一格三切换：大小固定


def test_unrated_game_does_not_pop_up(rep, monkeypatch):
    monkeypatch.setattr(P, "rated", lambda r: False)
    assert OV.build_report(rep, "zh") is None


class _FrozenTime:
    """只冻结 overlay 模块看到的 time.monotonic（倒计时用它）；sleep 等照常。CI 的 Mac runner 画图慢，
    从弹出到取状态可能超过 1 秒，用真时钟断言 59 < secs_left 会偶发失败。"""
    def __init__(self):
        self.now = time.monotonic()

    def monotonic(self):
        return self.now

    def __getattr__(self, k):
        return getattr(time, k)


def test_pops_up_after_the_game_and_closes_when_champ_select_starts(ov, rep, monkeypatch):
    clock = _FrozenTime()
    monkeypatch.setattr(OV, "time", clock)
    ov.on_report(rep)
    ov._on_loaded()
    assert len(ov.made) == 1 and ov.made[0].kw["width"] == 436 and ov.made[0].kw["on_top"] and ov.made[0].kw["focus"] is False
    s = ov.state(full=True)
    assert s["state"] == "report" and s["radar"] and s["trends"] and s["card"] and s["secs_left"] == 60 and s["secs_total"] == 60
    assert "radar" not in ov.state()                     # 每秒的轮询不带图
    ov.on_phase("ChampSelect")
    time.sleep(0.05)                                     # evaluate_js 在自己的线程里（不占 watcher 线程）
    assert ov.state()["closing"] == "phase" and "ovClose('phase')" in ov.made[0].js[-1]
    time.sleep(OV.EXIT_MS["phase"] + 0.45)
    assert ov.made[0].destroyed and ov.win is None


def test_no_pop_up_if_champ_select_already_started(ov, rep):
    ov.on_phase("ChampSelect")
    ov.on_report(rep)
    assert not ov.made


def test_setting_off_means_no_pop_up(ov, rep):
    ov.app.cfg.general["overlay"] = False
    ov.on_report(rep)
    assert not ov.made


def test_times_out_and_hover_pauses(ov, rep):
    rp = OV.build_report(rep, "zh")
    ov.show(rp, 1)
    ov.hold(True)
    time.sleep(1.3)
    assert ov.win is not None and not ov.state()["closing"]            # 鼠标停着：不关
    left = ov.state()["secs_left"]
    time.sleep(0.2)
    assert ov.state()["secs_left"] == left and ov.state()["held"]      # 计时停住
    ov.hold(False)
    time.sleep(left + 0.2)
    assert ov.state()["closing"] == "timeout" or ov.win is None
    time.sleep(OV.EXIT_MS["timeout"] + 0.4)
    assert ov.win is None and ov.made[0].destroyed


def test_user_close_is_idempotent(ov, rep):
    ov.show(OV.build_report(rep, "zh"), 60)
    ov._on_loaded()
    ov.close("user")
    ov.close("user")
    ov.on_phase("ChampSelect")
    time.sleep(0.05)
    assert ov.state()["closing"] == "user" and sum("ovClose" in j for j in ov.made[0].js) == 1


def test_preview_without_a_game_is_the_empty_state(ov):
    assert ov.preview()
    s = ov.state(full=True)
    assert s["state"] == "empty" and s["preview"] and s["secs_total"] == OV.PREVIEW_SECS and ov.made[0].kw["width"] == 436


def test_new_report_while_preview_is_open_reloads_the_same_window(ov, rep):
    ov.preview()
    ov._on_loaded()
    g0 = ov.state()["gen"]
    ov.show(OV.build_report(rep, "zh"), 60)
    time.sleep(0.05)
    assert len(ov.made) == 1 and "ovReload" in ov.made[0].js[-1] and ov.state()["gen"] != g0


def test_position_is_clamped_to_the_screen(ov, monkeypatch):
    ov.app.cfg.general.update(overlay_x=1800, overlay_y=900)
    sys.modules["webview"].screens = [types.SimpleNamespace(x=0, y=0, width=1920, height=1080)]
    assert ov._place(436, 308) == (1920 - 436, 1080 - 308)
    ov.app.cfg.general.update(overlay_x=600, overlay_y=40)
    assert ov._place(436, 308) == (600, 40)                           # 放得下就不动


def test_secs_setting_only_takes_the_offered_choices():
    assert OV.secs_setting({}) == 60 and OV.secs_setting({"overlay_secs": 120}) == 120
    assert OV.secs_setting({"overlay_secs": 7}) == 60 and OV.secs_setting({"overlay_secs": "x"}) == 60


def test_champ_select_while_the_window_is_being_created_cancels_it(ov, rep, monkeypatch):
    """测试员 P1：建窗口要一会儿，这期间进了英雄选择 → 建好就销毁，不在 BP 上挂 60 秒。"""
    import threading
    wv = sys.modules["webview"]
    real = wv.create_window

    def slow(*a, **kw):
        time.sleep(0.4)
        return real(*a, **kw)
    monkeypatch.setattr(wv, "create_window", slow)
    t = threading.Thread(target=ov.show, args=(OV.build_report(rep, "zh"), 60))
    t.start()
    time.sleep(0.1)
    ov.on_phase("ChampSelect")
    t.join()
    assert ov.win is None and ov.made[0].destroyed


def test_lost_mouseleave_does_not_pin_the_popup(ov, rep, monkeypatch):
    monkeypatch.setattr(OV, "HOLD_TTL", 0.4)
    ov.show(OV.build_report(rep, "zh"), 1)
    ov.hold(True)                                        # 之后再没有 hover 续上，也没有 hold(False)
    time.sleep(1.0)
    assert ov.win is not None                            # 还在悬停宽限里 + 剩下的秒数
    time.sleep(1.2)
    assert ov.state()["closing"] == "timeout" or ov.win is None


def test_preview_does_not_cut_a_real_report_short(ov, rep):
    ov.show(OV.build_report(rep, "zh"), 120)
    assert ov.preview()
    s = ov.state()
    assert not s["preview"] and s["secs_total"] == 120


def test_practice_tool_never_makes_a_report(rep, monkeypatch):
    monkeypatch.setattr(rep, "mode", "PRACTICETOOL")
    assert OV.build_report(rep, "zh") is None


def test_opacity_setting_reaches_the_page(ov, rep):
    ov.show(OV.build_report(rep, "zh"), 60)
    assert ov.state()["opacity"] == 0.85
    ov.app.cfg.general["overlay_opacity"] = 0.1
    assert ov.state()["opacity"] == 0.4
    assert ov.made[0].kw["transparent"] is True
