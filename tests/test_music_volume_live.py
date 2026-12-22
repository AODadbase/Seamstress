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


@pytest.mark.parametrize("v", ["abc", None, float("nan"), [1], True, False, "inf", float("inf"), "-inf"])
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


def test_live_volume_survives_other_settings_save(appdir):  # noqa: F811
    """review S-4：拖动中（只发了 live、还没 settings_patch）别的设置落盘 → apply_settings 从盘上重读 general 时，配乐音量不跳回盘上的旧值。
    之后松手的 settings_patch 明确写了 music_volume → 以它为准，实时值作废。"""
    a = make_app()
    call(a, "settings_patch", {"path": "general.music_volume", "value": .8})
    call(a, "music_volume_live", {"value": .35})
    assert call(a, "settings_patch", {"path": "general.fade_out_ms", "value": 900})["ok"]
    assert a.cfg.general["music_volume"] == .35                                         # 内存：仍是拖动中的值
    assert json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]["music_volume"] == .8   # 盘：还没写
    call(a, "settings_patch", {"path": "general.music_volume", "value": .4})
    assert a.cfg.live_music_volume is None and a.cfg.general["music_volume"] == .4
    call(a, "settings_patch", {"path": "general.fade_out_ms", "value": 800})
    assert a.cfg.general["music_volume"] == .4


def test_live_volume_flushed_on_close(appdir):  # noqa: F811
    """review S-4：关窗口时（_pull_ui_pending）界面没交出音量（拖动中、evaluate_js 取不到）→ 后端把实时值补写一次；没有实时值就什么都不写。"""
    a = make_app()
    call(a, "settings_patch", {"path": "general.music_volume", "value": .8})
    a.window = None
    assert a._pull_ui_pending() == 0
    call(a, "music_volume_live", {"value": .2})
    assert a._pull_ui_pending() == 1
    assert json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]["music_volume"] == .2
    assert a.cfg.live_music_volume is None
    assert a._pull_ui_pending() == 0


# ---------------- 2.4.1 PR B：外部播放器音量（general.music_volume_ext） ----------------
def test_ext_volume_default_is_one(appdir):  # noqa: F811
    """老设置里没有这个键：默认 1.0（= 不动播放器音量，升级后听感不变）。"""
    a = make_app()
    assert a.cfg.general["music_volume_ext"] == 1.0


def test_live_ext_volume_memory_only_and_separate(appdir):  # noqa: F811
    a = make_app()
    call(a, "settings_patch", {"path": "general.music_volume", "value": .8})
    before = (appdir / "settings.json").read_text(encoding="utf-8")
    assert call(a, "music_volume_live", {"value": .4, "key": "music_volume_ext"}) == {"ok": True, "data": .4}
    assert a.cfg.general["music_volume_ext"] == .4 and a.cfg.general["music_volume"] == .8
    assert (appdir / "settings.json").read_text(encoding="utf-8") == before


@pytest.mark.parametrize("key", ["volume", "general.music_volume", 1, "music_volume_ext2"])
def test_live_volume_bad_key(appdir, key):  # noqa: F811
    a = make_app()
    r = call(a, "music_volume_live", {"value": .4, "key": key})
    assert r["ok"] is False and r["error"] == "bad_value" and r["extra"]["key"] == "key"
    assert a.cfg.general["music_volume_ext"] == 1.0


def test_live_ext_bad_value_names_its_key(appdir):  # noqa: F811
    a = make_app()
    r = call(a, "music_volume_live", {"value": "abc", "key": "music_volume_ext"})
    assert r["ok"] is False and r["extra"]["key"] == "music_volume_ext"


def test_live_ext_volume_survives_other_save_and_flushes_on_close(appdir):  # noqa: F811
    a = make_app()
    a.window = None
    call(a, "music_volume_live", {"value": .3, "key": "music_volume_ext"})
    assert call(a, "settings_patch", {"path": "general.fade_out_ms", "value": 900})["ok"]
    assert a.cfg.general["music_volume_ext"] == .3
    call(a, "music_volume_live", {"value": .6})
    assert a._pull_ui_pending() == 2                                        # 两个键都补写
    g = json.loads((appdir / "settings.json").read_text(encoding="utf-8"))["general"]
    assert g["music_volume_ext"] == .3 and g["music_volume"] == .6
    assert a.cfg.live_music_volume_ext is None and a.cfg.live_music_volume is None
    assert a._pull_ui_pending() == 0


def test_ext_volume_patch_clamps(appdir):  # noqa: F811
    a = make_app()
    assert call(a, "settings_patch", {"path": "general.music_volume_ext", "value": .25})["ok"]
    assert a.cfg.general["music_volume_ext"] == .25
