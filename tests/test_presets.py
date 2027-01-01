"""H.1 我的预设 + A.4 #16 #17（P9，gate P8 条件 4–7）：白名单、保存 / 回退 / 撤销、出厂恢复可撤销、上限与错误码、
坏 JSON 备份重建、不同播放器的场景绑定分开存、preset_rename（gate P9 裁定 4）、18 个 preset_* 夹具 + reset.ok 逐层同键、版本号三处一致、
主屏没有"恢复赛事预设"按钮。"""
import json
import os
import re
import types

import pytest

from seamstress import app as app_mod
from seamstress import config as config_mod
from seamstress import library as library_mod
from seamstress import party as party_mod
from seamstress import presets as PR
from seamstress import version as version_mod
from seamstress.app import App, envelope

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(ROOT, "tests", "fixtures", "ui")
UI = os.path.join(ROOT, "seamstress", "ui")

# H.1 白名单表原文（逐键）
H1_GENERAL = ("fade_out_ms fade_in_ms music_volume music_fade min_play_seconds event_max_delay phase_cut_max_wait "
              "beat_sync mute_game_music netease_bg stream_only overlay overlay_clickthrough overlay_opacity "
              "discord_report discord_enemy discord_target party_sync bets_enabled discord_coins fame_announce "
              "motion_level discord_radar loan_confirm debrief_auto overlay_secs").split()   # gate P9 裁定 1：25 个；2.2.1 加赛后小窗秒数
H1_EXCLUDE = ("language player player_confirmed league_path discord_hooks discord_webhook party_relay overlay_x overlay_y overlay_w overlay_h "
              "auto_update debug_mode rules_v onboard_v nav_page share_balance nav_hint_v "     # N1：一次性提示布片的版本
              "show_solo_kill show_double_kill show_triple_kill show_quadra_kill fight_v "     # WS3：团战时刻显示开关
              "discord_mode discord_bot_token discord_app_id discord_public_key discord_channel_id "
              "discord_comments discord_achievements discord_card_layout "
              "report_trends_visible "
              "opgg_ref score_learn "
              "voice_enabled voice_user_id voice_name voice_lang voice_volume voice_when "
              "title_frame ui_theme ui_look theme_hint_v manage_hint_v bg_form wave_style "
              "voice_engine_mode ai_deepseek_key ai_azure_key ai_azure_region ai_azure_voice ai_daily_cap report_ai_comments comment_alias "
              "relay_mode discord_link_key discord_guild_name discord_channel_name "
              "discord_official_channel_id discord_official_channel_name discord_official_guild_name discord_split_v relay_off_asked "
              "discord_guild_id discord_official_guild_id discord_official_voice_first discord_report_auto "
              "bets_mini bets_mini_x bets_mini_y "
              "fame_cloud music_volume_ext").split()  # 2.4.1 外部播放器音量（本机）  # 2.5.0 离线称号：上不上传是本机 / 本人的隐私选择  # R-007 D1：押注小窗开关 / 位置（本机）  # 2.2 flow：中转模式（本机）/ Link key（机密）  # R212：语音播报（本机选择）；round 4：面板走势开关（界面状态）；R211：联网查询 / 本机数据开关；R210 round 2：跟频道走；WS3：机器人（机密）
SECRET_HOOK = "https://discord.com/api/webhooks/123/SECRET-TOKEN"
SECRET_RELAY = "https://relay-secret.example.workers.dev"


class Clock:
    def __init__(self, t=1_733_300_000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    cfg = config_mod.load(os.path.join(ROOT, "config.toml"))
    config_mod.save_settings(cfg, {"discord_hooks": [{"name": "群", "url": SECRET_HOOK}], "party_relay": SECRET_RELAY,
                                   "language": "en", "overlay_x": 77, "overlay_y": 88, "player_confirmed": True})
    libs = {}

    def lib_for(pid):
        if pid not in libs:
            libs[pid] = library_mod.Library(pid)
        return libs[pid]
    clk = Clock()
    store = PR.Presets(str(tmp_path / "my_presets.json"), clock=clk)
    ns = types.SimpleNamespace(cfg=cfg, lib_for=lib_for, store=store, clk=clk, tmp=tmp_path)
    ns.lib = lambda: lib_for(cfg.general.get("player") or "netease")
    ns.call = lambda name, a=None: envelope(PR.api, store, cfg, ns.lib(), lib_for, name, a or {})
    return ns


def fx(name):
    with open(os.path.join(FX, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def same_keys(mine, want, path="data"):
    if isinstance(want, dict):
        assert isinstance(mine, dict) and set(mine) == set(want), (path, mine, want)
        for k, v in want.items():
            same_keys(mine[k], v, f"{path}.{k}")
    elif isinstance(want, list) and want:
        assert isinstance(mine, list) and mine, path
        same_keys(mine[0], want[0], path + "[0]")


def ok(r):
    assert r["ok"] is True, r
    assert "ok" not in r["data"]                         # 成功时 data 里没有 ok（Amendment 7 / gate P0）
    return r["data"]


def err(r, code):
    assert r == {"ok": False, "error": code}, r


# ---------------------------------------------------------------- 白名单
def test_include_equals_h1_table():
    assert list(PR.INCLUDE["general"]) == H1_GENERAL and len(H1_GENERAL) == 26
    assert set(PR.INCLUDE["moments"]) == {"enabled", "team", "game_volume", "cooldown"}
    assert set(PR.INCLUDE["scenes"]) == {"type", "ref"}
    assert set(PR.EXCLUDE) == set(H1_EXCLUDE) and not set(PR.EXCLUDE) & set(PR.GENERAL)
    # 设置页能改的键：要么进预设，要么在"不包含"列，没有例外（gate P9 裁定 1）
    rest = set(config_mod.SETTINGS_GENERAL_KEYS) - set(PR.GENERAL) - set(PR.EXCLUDE)
    assert rest == set()
    assert set(PR.GENERAL) <= set(config_mod.SETTINGS_GENERAL_KEYS)     # 每个白名单键都能走 save_settings


def test_save_only_whitelisted_keys(env):
    d = ok(env.call("preset_save", {"name": "我的预设"}))
    assert d == {"id": "p1"}
    raw = (env.tmp / "my_presets.json").read_text(encoding="utf-8")
    for bad in (SECRET_HOOK, "SECRET-TOKEN", SECRET_RELAY, '"language"', '"overlay_x"', '"overlay_y"', '"player_confirmed"',
                '"player"', '"league_path"', '"share_balance"', '"auto_update"', '"debug_mode"', '"nav_page"'):
        assert bad not in raw, bad
    data = json.loads(raw)
    p = data["presets"][0]
    assert data["v"] == 1 and set(p) == {"id", "name", "t", "ver", "rules_v", "general", "moments", "scenes"}
    assert set(p["general"]) == set(H1_GENERAL)
    assert set(p["moments"]) == set(env.cfg.moments) and all(set(m) == set(PR.MOMENT) for m in p["moments"].values())
    assert list(p["scenes"]) == ["netease"] and set(p["scenes"]["netease"]) <= set(env.cfg.moments)
    assert p["ver"] == app_mod.APP_VERSION


# ---------------------------------------------------------------- 回退 / 跳过 / 撤销
def _change_everything(env):
    lib = env.lib()
    song = lib.add_song("9001", "Another", "X", 100)
    pl = lib.create_playlist("Mine", ["9001"])
    config_mod.save_settings(env.cfg, {"music_volume": 0.3, "motion_level": "lite", "discord_enemy": False},
                             {"pentakill": {"enabled": False, "cooldown": 99}})
    lib.set_scene("victory", "song", song["id"])
    lib.set_scene("baron", "playlist", pl["id"])
    return song, pl


def test_apply_restores_settings_and_scenes(env):
    before = PR.snapshot(env.cfg, env.lib())
    ok(env.call("preset_save", {"name": "A"}))
    _change_everything(env)
    diff = ok(env.call("preset_diff", {"id": "p1"}))
    keys = {(c["area"], c["key"]) for c in diff["changes"]}
    assert diff["count"] == len(diff["changes"]) >= 6
    assert {("general", "music_volume"), ("general", "motion_level"), ("moments", "pentakill.enabled"),
            ("moments", "pentakill.cooldown"), ("scenes", "victory"), ("scenes", "baron")} <= keys
    vic = next(c for c in diff["changes"] if c["key"] == "victory")
    assert vic["now"] == "song:9001" and vic["preset"] == PR.scene_str(before["scenes"]["netease"]["victory"])
    r = ok(env.call("preset_apply", {"id": "p1"}))
    assert r["skipped"] == 0 and r["undo"].startswith("u_")
    after = PR.snapshot(env.cfg, env.lib())
    assert after == before
    # 走的是 save_settings + set_scene：落盘的 settings.json / library.json 也一样
    st = json.loads((env.tmp / "settings.json").read_text(encoding="utf-8"))
    assert st["general"]["music_volume"] == before["general"]["music_volume"]
    assert st["moments"]["pentakill"]["enabled"] is before["moments"]["pentakill"]["enabled"]
    lj = json.loads((env.tmp / "library.json").read_text(encoding="utf-8"))
    assert lj["scenes"]["victory"] == before["scenes"]["netease"]["victory"]
    assert ok(env.call("preset_diff", {"id": "p1"})) == {"changes": [], "count": 0}
    # 机器相关 / 隐私的键没被动过
    assert env.cfg.general["language"] == "en" and env.cfg.general["party_relay"] == SECRET_RELAY


def test_apply_skips_deleted_song_and_playlist(env):
    song, pl = _change_everything(env)
    ok(env.call("preset_save", {"name": "B"}))                  # 预设引用 9001 与自建歌单
    lib = env.lib()
    lib.set_scene("victory", "", "")
    lib.set_scene("baron", "", "")
    lib.remove_song("9001")
    lib.delete_playlist(pl["id"])
    lib.set_scene("victory", "song", "400162853")               # 现在的选择
    r = ok(env.call("preset_apply", {"id": "p1"}))
    assert r["skipped"] == 2
    assert lib.scenes["victory"] == {"type": "song", "ref": "400162853"}   # 引用不到 → 保留现在的选择
    assert lib.scenes["baron"] == {"type": "", "ref": ""}
    # 差异里也不列引用不到的绑定
    assert not [c for c in ok(env.call("preset_diff", {"id": "p1"}))["changes"] if c["area"] == "scenes"]


def test_undo_restores_to_before_apply(env):
    ok(env.call("preset_save", {"name": "A"}))
    _change_everything(env)
    mid = PR.snapshot(env.cfg, env.lib())
    tok = ok(env.call("preset_apply", {"id": "p1"}))["undo"]
    assert PR.snapshot(env.cfg, env.lib()) != mid
    env.clk.t += 4.9
    assert ok(env.call("preset_undo", {"undo": tok})) == {}
    assert PR.snapshot(env.cfg, env.lib()) == mid
    err(env.call("preset_undo", {"undo": tok}), "unknown")        # 用过即作废


def test_undo_expires_after_5_seconds(env):
    """发布阻塞 B1：后端撤销窗口和界面一致是 5 秒（+0.5 秒在途余量），布条消失后迟到的 preset_undo 一律拒绝。"""
    assert PR.UNDO_SECS == 5 and PR.UNDO_GRACE <= 0.5
    ok(env.call("preset_save", {"name": "A"}))
    tok = ok(env.call("preset_apply", {"id": "p1"}))["undo"]
    env.clk.t += 5.6
    err(env.call("preset_undo", {"undo": tok}), "unknown")
    err(env.call("preset_undo", {}), "unknown")
    tok = ok(env.call("preset_apply", {"id": "p1"}))["undo"]
    env.clk.t += 120                                                # 以前 5 分钟内都能悄悄撤销
    err(env.call("preset_undo", {"undo": tok}), "unknown")


def test_single_undo_slot_newer_overwrites_older(env):
    ok(env.call("preset_save", {"name": "A"}))
    t1 = ok(env.call("preset_apply", {"id": "p1"}))["undo"]
    t2 = ok(env.call("preset_apply", {"id": "p1"}))["undo"]        # 同一秒也是不同 token
    assert t1 != t2
    err(env.call("preset_undo", {"undo": t1}), "unknown")
    ok(env.call("preset_undo", {"undo": t2}))
    data = json.loads((env.tmp / "my_presets.json").read_text(encoding="utf-8"))
    assert data["undo"] is None


# ---------------------------------------------------------------- #17 reset 可撤销（经 App.api，与 preset_apply 共用撤销位）
def _app(env):
    a = App.__new__(App)
    a.cfg, a.libs, a.presets = env.cfg, {}, env.store
    a.engine = types.SimpleNamespace(current_id=None)
    a.overlay = types.SimpleNamespace(in_game=False, apply_clickthrough=lambda: None)
    return a


def test_reset_returns_undo_and_is_undoable(env):
    a = _app(env)
    lib = a.lib
    lib.add_song("9001", "Another", "X", 100)
    lib.set_scene("lobby", "song", "9001")
    lib.set_scene("rift", "", "")
    before = dict(lib.scenes)
    r = envelope(a.api, "reset", {})
    same_keys(r, fx("reset.ok"))
    assert lib.scenes["lobby"] == {"type": "song", "ref": "2684869167"} and lib.scenes["lobby"] != before["lobby"]   # 恢复成出厂默认（WS3：Spin The Wheel）
    ok(envelope(a.api, "preset_undo", {"undo": r["data"]["undo"]}))
    assert a.lib.scenes == before
    assert json.loads((env.tmp / "library.json").read_text(encoding="utf-8"))["scenes"] == before


def test_reset_and_apply_share_one_undo_slot(env):
    a = _app(env)
    ok(envelope(a.api, "preset_save", {"name": "A"}))
    t_apply = ok(envelope(a.api, "preset_apply", {"id": "p1"}))["undo"]
    t_reset = ok(envelope(a.api, "reset", {}))["undo"]
    err(envelope(a.api, "preset_undo", {"undo": t_apply}), "unknown")       # reset 覆盖了 apply 的撤销位
    env.clk.t += 6
    err(envelope(a.api, "preset_undo", {"undo": t_reset}), "unknown")       # 过期
    t_reset2 = ok(envelope(a.api, "reset", {}))["undo"]
    t_apply2 = ok(envelope(a.api, "preset_apply", {"id": "p1"}))["undo"]
    err(envelope(a.api, "preset_undo", {"undo": t_reset2}), "unknown")      # apply 覆盖了 reset 的撤销位
    ok(envelope(a.api, "preset_undo", {"undo": t_apply2}))


def test_two_resets_inside_the_window_undo_to_the_original(env):
    """发布备注 2：5 秒内连做两次恢复出厂，撤销回到第一次之前的原配置（保留第一份快照），旧 token 作废。"""
    a = _app(env)
    lib = a.lib
    lib.add_song("9001", "Another", "X", 100)
    lib.set_scene("lobby", "song", "9001")
    before = dict(lib.scenes)
    t1 = ok(envelope(a.api, "reset", {}))["undo"]
    env.clk.t += 3
    t2 = ok(envelope(a.api, "reset", {}))["undo"]
    err(envelope(a.api, "preset_undo", {"undo": t1}), "unknown")
    env.clk.t += 4                                                  # 离第一次已 7 秒，离第二次 4 秒：第二个布条还在
    ok(envelope(a.api, "preset_undo", {"undo": t2}))
    assert a.lib.scenes == before
    # 窗口过了再恢复：重新拍快照（不会拿过期的旧快照）
    t3 = ok(envelope(a.api, "reset", {}))["undo"]
    env.clk.t += 6
    lib2 = a.lib
    lib2.set_scene("lobby", "", "")
    mid = dict(lib2.scenes)
    t4 = ok(envelope(a.api, "reset", {}))["undo"]
    err(envelope(a.api, "preset_undo", {"undo": t3}), "unknown")
    ok(envelope(a.api, "preset_undo", {"undo": t4}))
    assert a.lib.scenes == mid


# ---------------------------------------------------------------- 上限 / 名字 / 错误码 / 覆盖
def test_max_five_and_error_codes(env):
    for i in range(5):
        assert ok(env.call("preset_save", {"name": f"预设 {i + 1}"}))["id"] == f"p{i + 1}"
    err(env.call("preset_save", {"name": "第六个"}), "full")
    lst = ok(env.call("preset_list"))
    assert lst["max"] == 5 and [p["id"] for p in lst["presets"]] == ["p1", "p2", "p3", "p4", "p5"]
    ok(env.call("preset_save", {"id": "p3", "name": "覆盖"}))          # 满了也能覆盖
    assert [p["name"] for p in ok(env.call("preset_list"))["presets"]][2] == "覆盖"
    ok(env.call("preset_save", {"id": "p3"}))                           # 不给名字 = 保留原名
    assert ok(env.call("preset_list"))["presets"][2]["name"] == "覆盖"
    ok(env.call("preset_delete", {"id": "p2"}))
    assert ok(env.call("preset_save", {"name": "新"}))["id"] == "p2"     # 空出来的编号再用
    for name in ("preset_diff", "preset_apply", "preset_delete", "preset_rename"):
        err(env.call(name, {"id": "p9"}), "unknown")
        err(env.call(name, {}), "unknown")
    err(env.call("preset_save", {"id": "p9", "name": "x"}), "unknown")  # 带了不存在的 id
    err(env.call("preset_undo", {"undo": "u_1"}), "unknown")


def test_bad_names(env):
    for bad in ("", "   ", "字" * 21, "x" * 21):
        err(env.call("preset_save", {"name": bad}), "bad_name")
    assert ok(env.call("preset_save", {"name": "字" * 20}))["id"] == "p1"
    assert ok(env.call("preset_save", {"name": "  a   b "}))["id"] == "p2"
    assert ok(env.call("preset_list"))["presets"][1]["name"] == "a b"
    assert ok(env.call("preset_save", {}))["id"] == "p3"                  # 不给名字 → 默认"我的预设"
    assert ok(env.call("preset_list"))["presets"][2]["name"] == PR.DEFAULT_NAME


def test_rename_changes_only_the_name(env):
    """gate P9 裁定 4：preset_rename 只改名，设置、t、ver 都不变；名字规则与 preset_save 相同。"""
    ok(env.call("preset_save", {"name": "A"}))
    before = json.loads((env.tmp / "my_presets.json").read_text(encoding="utf-8"))["presets"][0]
    _change_everything(env)                                           # 当前设置已变，重命名也不能覆盖进去
    env.clk.t += 60
    assert ok(env.call("preset_rename", {"id": "p1", "name": "  夜里  听的 "})) == {}
    after = json.loads((env.tmp / "my_presets.json").read_text(encoding="utf-8"))["presets"][0]
    assert after == dict(before, name="夜里 听的")
    assert ok(env.call("preset_list"))["presets"][0]["name"] == "夜里 听的"
    for bad in ("", "   ", "字" * 21, None):
        err(env.call("preset_rename", {"id": "p1", "name": bad}), "bad_name")
    err(env.call("preset_rename", {"id": "p9", "name": "x"}), "unknown")
    err(env.call("preset_rename", {"name": "x"}), "unknown")
    assert ok(env.call("preset_list"))["presets"][0]["name"] == "夜里 听的"


# ---------------------------------------------------------------- 存储
def test_bad_json_backed_up_and_rebuilt(tmp_path):
    p = tmp_path / "my_presets.json"
    p.write_text("{not json", encoding="utf-8")
    s = PR.Presets(str(p))
    assert s.data == {"v": 1, "presets": [], "undo": None}
    assert (tmp_path / "my_presets.json.bak").read_text(encoding="utf-8") == "{not json"
    p.write_text(json.dumps({"v": 1, "presets": [{"name": "no id"}]}), encoding="utf-8")
    assert PR.Presets(str(p)).data["presets"] == []


def test_atomic_write(env, monkeypatch):
    ok(env.call("preset_save", {"name": "A"}))
    good = (env.tmp / "my_presets.json").read_text(encoding="utf-8")

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(PR.os, "replace", boom)
    with pytest.raises(OSError):
        env.store.save(env.cfg, env.lib(), "B")
    assert (env.tmp / "my_presets.json").read_text(encoding="utf-8") == good


def test_scenes_kept_per_player(env):
    lib_n = env.lib()
    lib_n.set_scene("victory", "song", "400162853")
    ok(env.call("preset_save", {"name": "A"}))
    config_mod.save_settings(env.cfg, {"player": "spotify"})
    lib_s = env.lib()
    assert lib_s.player == "spotify"
    lib_s.add_song("sp:abc", "Sp", "Y", 10)
    lib_s.set_scene("victory", "song", "sp:abc")
    ok(env.call("preset_save", {"id": "p1"}))                    # 覆盖：网易云那份保留，加上 Spotify 这份
    p = env.store.data["presets"][0]
    assert set(p["scenes"]) == {"netease", "spotify"}
    assert p["scenes"]["netease"]["victory"] == {"type": "song", "ref": "400162853"}
    assert p["scenes"]["spotify"]["victory"] == {"type": "song", "ref": "sp:abc"}
    assert ok(env.call("preset_list"))["presets"][0]["sizes"]["scenes"] == len(p["scenes"]["spotify"])
    # 在 Spotify 下应用：只动 Spotify 的歌曲库
    lib_s.set_scene("victory", "", "")
    lib_n.set_scene("victory", "", "")
    ok(env.call("preset_apply", {"id": "p1"}))
    assert lib_s.scenes["victory"] == {"type": "song", "ref": "sp:abc"}
    assert lib_n.scenes["victory"] == {"type": "", "ref": ""}


# ---------------------------------------------------------------- 夹具同键（18 个 preset_* + reset.ok）
def test_fixture_shapes(env):
    names = sorted(f[:-5] for f in os.listdir(FX) if f.startswith("preset_") and f.endswith(".json"))
    assert len(names) == 18
    same_keys(env.call("preset_list"), fx("preset_list.empty"))
    for k in range(5):
        r = env.call("preset_save", {"name": f"预设 {k + 1}"})
        if k == 1:
            same_keys(r, fx("preset_save.ok"))
    same_keys(env.call("preset_save", {"name": "x"}), fx("preset_save.full"))
    same_keys(env.call("preset_list"), fx("preset_list.full"))
    same_keys(env.call("preset_save", {"name": ""}), fx("preset_save.bad_name"))
    same_keys(env.call("preset_save", {"id": "nope", "name": "x"}), fx("preset_save.unknown"))
    _change_everything(env)
    same_keys(env.call("preset_diff", {"id": "p1"}), fx("preset_diff.ok"))
    same_keys(env.call("preset_diff", {"id": "nope"}), fx("preset_diff.unknown"))
    r = env.call("preset_apply", {"id": "p1"})
    same_keys(r, fx("preset_apply.ok"))
    same_keys(env.call("preset_apply", {"id": "nope"}), fx("preset_apply.unknown"))
    same_keys(env.call("preset_undo", {"undo": r["data"]["undo"]}), fx("preset_undo.ok"))
    same_keys(env.call("preset_undo", {"undo": r["data"]["undo"]}), fx("preset_undo.unknown"))
    same_keys(env.call("preset_rename", {"id": "p5", "name": "改名"}), fx("preset_rename.ok"))
    same_keys(env.call("preset_rename", {"id": "nope", "name": "x"}), fx("preset_rename.unknown"))
    same_keys(env.call("preset_rename", {"id": "p5", "name": ""}), fx("preset_rename.bad_name"))
    same_keys(env.call("preset_delete", {"id": "p5"}), fx("preset_delete.ok"))
    same_keys(env.call("preset_delete", {"id": "p5"}), fx("preset_delete.unknown"))
    for k in (4, 3, 2, 1):
        ok(env.call("preset_delete", {"id": f"p{k}"}))
    ok(env.call("preset_save", {"name": "我的预设"}))
    same_keys(env.call("preset_list"), fx("preset_list.one"))


def test_diff_fixture_rows_match_real_shape(env):
    """gate P9 偏离 3：preset_diff.ok 的每一行都是真实 diff 能产生的形状（general 键在白名单里，
    moments 行 = `<场景>.<字段>` 且值类型对得上，scenes 行 = 场景、值是 "type:ref" 或 ""）。"""
    rows = fx("preset_diff.ok")["data"]["changes"]
    assert fx("preset_diff.ok")["data"]["count"] == len(rows)
    assert {r["area"] for r in rows} == {"general", "moments", "scenes"}
    snap = PR.snapshot(env.cfg, env.lib())
    for r in rows:
        if r["area"] == "general":
            assert r["key"] in PR.GENERAL, r
            assert type(r["now"]) is type(r["preset"]), r
        elif r["area"] == "moments":
            mid, f = r["key"].split(".")
            assert mid in env.cfg.moments and f in PR.MOMENT, r
            want = type(snap["moments"][mid][f])
            for v in (r["now"], r["preset"]):
                assert isinstance(v, want) or (want is float and type(v) is int), r
        else:
            assert r["key"] in env.cfg.moments, r
            for v in (r["now"], r["preset"]):
                assert v == "" or re.fullmatch(r"(song|playlist):\S+", v), r
    # 真实 diff 的 moments 行也是这个形状
    ok(env.call("preset_save", {"name": "A"}))
    _change_everything(env)
    real = ok(env.call("preset_diff", {"id": "p1"}))["changes"]
    assert {r["key"] for r in real if r["area"] == "moments"} == {"pentakill.enabled", "pentakill.cooldown"}


# ---------------------------------------------------------------- 版本号（gate P8 条件 7）
def test_version_is_2_1_2_everywhere(env):
    v = app_mod.APP_VERSION
    assert v == version_mod.APP_VERSION == "2.5.0"
    spec = open(os.path.join(ROOT, "packaging", "Seamstress_mac.spec"), encoding="utf-8").read()
    assert re.search(r'"CFBundleShortVersionString":\s*"([^"]+)"', spec).group(1) == v
    iss = open(os.path.join(ROOT, "packaging", "seamstress.iss"), encoding="utf-8-sig").read()
    assert re.search(r'#define AppVer "([^"]+)"', iss).group(1) == v
    ok(env.call("preset_save", {"name": "A"}))
    assert ok(env.call("preset_list"))["presets"][0]["ver"] == v
    # hello 的 version：App 把 APP_VERSION 交给 PartySync，hello 发的就是它
    src = open(os.path.join(ROOT, "seamstress", "app.py"), encoding="utf-8").read()
    assert re.search(r"party_mod\.PartySync\(.{0,200}?APP_VERSION,", src, re.S)
    p = party_mod.PartySync(env.cfg, None, types.SimpleNamespace(current=None), types.SimpleNamespace(phase="None"),
                            lambda: None, v)
    p._send = lambda d: sent.append(d)
    sent = []
    p.me, p.name = "id-me", "me"
    p._hello()
    assert sent and sent[0]["type"] == "hello" and sent[0]["version"] == v


# ---------------------------------------------------------------- 主屏按钮（gate P8 条件 6）
def test_main_screen_reset_button_removed():
    src = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
    assert not re.search(r"<button[^>]*onclick=\"resetAll\(\)\"", src)
    # U8：出厂恢复只在 设置 › 高级 › 危险操作（shell.js dangerZone / factoryReset，gate P9 裁定 2）
    shell = open(os.path.join(UI, "shell.js"), encoding="utf-8").read()
    assert "async function factoryReset(" in shell and "api('reset')" in shell and "dangerZone(sec)" in src
    i18n = open(os.path.join(UI, "i18n.js"), encoding="utf-8").read()
    for k in ("reset_presets", "reset_confirm", "reset_done"):
        assert k + ":" in i18n
