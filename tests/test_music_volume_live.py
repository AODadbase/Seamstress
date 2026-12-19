"""R-007 B1：播放条配乐音量的实时接口 music_volume_live（DESIGN-V4 §4）。

拖动时界面每 60ms 至多调一次：只改内存里的 general.music_volume（audio.py 每轮循环都读它，内置播放器马上用上），不落盘；
松手后界面再 settings_patch 落盘（那条已有测试覆盖）。值夹到 0–1；不是数字 → bad_value，什么都不改。
"""
import json

import pytest

from test_flow_fix2 import appdir, call, make_app  # noqa: F401  （appdir 是 fixture）


def test_live_volume_sets_memory_only(appdir):  # noqa: F811
    a = make_app()
    call(a, "settings_patch", {"path": "general.music_volume", "value": .8})
    before = (appdir / "settings.json").read_text(encoding="utf-8")
    r = call(a, "music_volume_live", {"value": .35})
    assert r == {"ok": True, "data": .35}
    assert a.cfg.general["music_volume"] == .35
    assert (appdir / "settings.json").read_text(encoding="utf-8") == before          # 不落盘
    assert json.loads(before)["general"]["music_volume"] == .8


@pytest.mark.parametrize("v,want", [(-1, 0.0), (0, 0.0), (1.7, 1.0), ("0.5", .5), (.12345, .123)])
def test_live_volume_clamps(appdir, v, want):  # noqa: F811
    a = make_app()
    assert call(a, "music_volume_live", {"value": v}) == {"ok": True, "data": want}
    assert a.cfg.general["music_volume"] == want


@pytest.mark.parametrize("v", ["abc", None, float("nan"), [1]])
def test_live_volume_bad_value(appdir, v):  # noqa: F811
    a = make_app()
    old = a.cfg.general["music_volume"]
    r = call(a, "music_volume_live", {"value": v})
    assert r["ok"] is False and r["error"] == "bad_value" and r["extra"]["key"] == "music_volume"
    assert a.cfg.general["music_volume"] == old


@pytest.mark.parametrize("ext", [True, False])
def test_state_reports_external_player(appdir, ext):  # noqa: F811
    """state 带 external：外接播放器（网易云客户端等）在放时为 True，界面据此禁用播放条音量；没在放 = False。"""
    import types
    from seamstress.app import LogBuffer
    a = make_app()
    pb = types.SimpleNamespace(external=ext, stopping=False, label="Song")
    a.status, a.logs, a.update_info, a.sync = {"lcu": True, "phase": "Lobby", "game": False}, LogBuffer(), {}, {}
    a.engine = types.SimpleNamespace(current=pb, current_id="lobby", paused=False, level=0, waiting=[], progress=lambda: (1.0, 2.0),
                                     tracker=types.SimpleNamespace(_cache={}))
    a.installer = types.SimpleNamespace(state={})
    a.party = types.SimpleNamespace(state=lambda: {})
    a.coinhub = types.SimpleNamespace(state_view=lambda c=None: {})
    a._update_busy = lambda: False
    a._debrief_state = lambda: {}
    r = call(a, "state", {})
    assert r["ok"] and r["data"]["external"] is ext and r["data"]["track"] == "Song"
    a.engine.current_id = None
    assert call(a, "state", {})["data"]["external"] is False
