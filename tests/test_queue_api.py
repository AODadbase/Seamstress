"""2.4.1 播放列表：app.api 的 scene_queue（未知场景）、scene_jump，以及 state 里的 song / remote 两个字段。"""
import types

from test_flow_fix2 import appdir, call, make_app  # noqa: F401  （appdir 是 fixture）


def _state_app(pb, current_id="lobby"):
    from seamstress.app import LogBuffer
    a = make_app()
    a.status, a.logs, a.update_info, a.sync = {"lcu": True, "phase": "Lobby", "game": False}, LogBuffer(), {}, {}
    a.engine = types.SimpleNamespace(current=pb, current_id=current_id, paused=False, level=0, waiting=[], progress=lambda: (1.0, 2.0),
                                     tracker=types.SimpleNamespace(_cache={}))
    a.installer = types.SimpleNamespace(state={})
    a.party = types.SimpleNamespace(state=lambda: {})
    a.coinhub = types.SimpleNamespace(state_view=lambda c=None: {})
    a._update_busy = lambda: False
    a._debrief_state = lambda: {}
    return a


def test_state_reports_song_and_remote(appdir):  # noqa: F811
    pb = types.SimpleNamespace(external=False, stopping=False, label="Song", song="42", remote=True)
    a = _state_app(pb)
    d = call(a, "state", {})["data"]
    assert d["song"] == "42" and d["remote"] is True
    pb.remote = False
    assert call(a, "state", {})["data"]["remote"] is False
    pb.stopping = True                                                  # 正在收尾：不报歌（界面不高亮）
    assert call(a, "state", {})["data"]["song"] == ""
    pb.stopping, pb.song = False, None                                  # 本地文件夹（没有歌曲 id）
    assert call(a, "state", {})["data"]["song"] == ""
    a.engine.current_id = None                                          # 没在放
    d = call(a, "state", {})["data"]
    assert d["song"] == "" and d["remote"] is False


def test_scene_queue_unknown_scene_is_empty(appdir):  # noqa: F811
    a = make_app()
    asked = []
    a.engine = types.SimpleNamespace(scene_queue=lambda s: asked.append(s) or {"songs": [{"id": "1"}], "current": "1", "loop": False})
    r = call(a, "scene_queue", {"scene": "no_such_scene"})
    assert r["ok"] and r["data"]["songs"] == [] and r["data"]["current"] == "" and r["data"]["kind"] == "" and not asked
    r = call(a, "scene_queue", {})
    assert r["ok"] and r["data"]["songs"] == [] and not asked
    scene = next(iter(a.cfg.moments))
    r = call(a, "scene_queue", {"scene": scene})
    assert r["ok"] and asked == [scene] and r["data"]["songs"] == [{"id": "1"}] and "label" in r["data"]


def test_scene_jump_unknown_scene_or_empty_id_is_ignored(appdir):  # noqa: F811
    from seamstress.director import Director
    a = make_app()
    sent = []
    a.engine.jump = lambda s, i: sent.append((s, i))
    a.director = Director.__new__(Director)                             # 真的 Director.jump（只用到 cfg / engine）
    a.director.cfg, a.director.engine = a.cfg, a.engine
    scene = next(iter(a.cfg.moments))
    assert call(a, "scene_jump", {"scene": "no_such_scene", "id": "1"})["ok"]
    assert call(a, "scene_jump", {"scene": scene, "id": ""})["ok"]
    assert not sent
    assert call(a, "scene_jump", {"scene": scene, "id": "7"})["ok"]
    assert sent == [(scene, "7")]
