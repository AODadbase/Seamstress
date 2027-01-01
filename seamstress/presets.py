"""我的预设（H.1，A.4 #16 #17；P9）：把当前设置存成命名预设、回退到某个预设、5 分钟内撤销。

- 白名单 `INCLUDE`：general 25 个键（gate P9 裁定 1 加 `debrief_auto`）；moments 每个场景 `enabled team game_volume cooldown`；scenes = **当前播放器**
  歌曲库的场景绑定 `{scene: {type, ref}}`，按 `player` 分开存，应用时只应用当前播放器那一份。
  不含语言、播放器、路径、Webhook、中转地址、窗口坐标、自动更新、调试、`rules_v / onboard_v / nav_page / nav_hint_v`、
  `share_balance`（`EXCLUDE`，test_presets 断言两表不相交、并起来覆盖设置页的全部键）。
- 应用走 `config.save_settings` + `Library.set_scene`（与手动修改同一路径）；预设里引用的歌 / 歌单在歌曲库里
  已经没有 → 跳过，计入 `skipped`，保留现在的选择。
- 撤销：`my_presets.json` 只有一个 `undo` 位，`preset_apply` 与出厂恢复 `reset` 共用，后一次覆盖前一次；
  旧 token、超过 5 分钟的 token、用过的 token → `unknown`。
- 存储：`config.app_dir()/my_presets.json`，`{"v":1,"presets":[…],"undo":{token,t,snapshot}|null}`；
  `.tmp` + `os.replace` 原子写；坏文件改名 `.bak` 后重建。`ver` = `version.APP_VERSION`。
- `preset_rename {id,name}` → `{}`：只改名（gate P9 裁定 4）。
- 错误码（A.4 v4 外壳）：`unknown`（含 `preset_save` / `preset_rename` 带了不存在的 id）/ `full`（已 5 个）/ `bad_name`。
"""
from __future__ import annotations

import copy
import json
import logging
import os
import secrets
import threading
import time

from . import config as config_mod
from . import players
from .version import APP_VERSION

log = logging.getLogger(__name__)

V = 1
MAX = 5
NAME_MAX = 20
UNDO_SECS = 5            # 发布阻塞 B1：和界面"5 秒内可撤销"一致（以前 300 秒，布条消失后还能悄悄撤销）
UNDO_GRACE = 0.5         # 只补请求在路上的时间（前端按钮从收到响应起活 5 秒）；过了 5.5 秒一律拒绝
DEFAULT_NAME = "我的预设"

GENERAL = ("fade_out_ms", "fade_in_ms", "music_volume", "music_fade", "min_play_seconds", "event_max_delay",
           "phase_cut_max_wait", "beat_sync", "mute_game_music", "netease_bg", "stream_only", "overlay",
           "overlay_clickthrough", "overlay_opacity", "discord_report", "discord_enemy", "discord_target", "party_sync",
           "bets_enabled", "discord_coins", "fame_announce", "motion_level", "discord_radar", "loan_confirm", "debrief_auto",
           "overlay_secs")                       # 2.2.1：赛后小窗自动关闭秒数
MOMENT = tuple(config_mod.SETTINGS_MOMENT_KEYS)          # enabled team game_volume cooldown
RULES_V = 3     # 预设里切歌规则的版本：2.4.2「歌尽量放完」起为 3（phase_cut_max_wait 默认 4 → 180）


def _legacy_phase_wait(v) -> bool:
    try:
        return float(v) == 4
    except (TypeError, ValueError):
        return False


INCLUDE = {"general": GENERAL, "moments": MOMENT, "scenes": ("type", "ref")}
# 设置页能改、但不进预设的键（H.1 "不包含"列；理由见那张表）
EXCLUDE = ("language", "player", "player_confirmed", "league_path", "discord_hooks", "discord_webhook", "party_relay",
           "overlay_x", "overlay_y", "overlay_w", "overlay_h", "auto_update", "debug_mode", "rules_v", "onboard_v", "nav_page", "share_balance",
           "nav_hint_v",
           # R210 round 2：Discord 战报的版式 / 一句话 / 成就开关（跟频道走，不跟预设走）
           "discord_comments", "discord_achievements", "discord_card_layout",
           "report_trends_visible",      # round 4：面板走势图的开关状态（界面状态）
           "opgg_ref", "score_learn",    # R211：联网查询 / 本机数据的开关是这台电脑的选择，不跟预设走
           # R212：语音播报（用户 ID、这台电脑上的系统声音都是本机的选择）
           "voice_enabled", "voice_user_id", "voice_name", "voice_lang", "voice_volume", "voice_when",
           "title_frame",                # 2.2：称号外框开 / 只缎带 / 关是这台电脑的显示偏好
           "bg_form", "wave_style",      # 配乐背景形态 / 音浪风格：这台电脑的显示偏好
           "ui_theme",                   # 界面主题（墨白 / 蓝白）也是这台电脑的显示偏好
           "ui_look",                    # round9：配乐屏外观（丝绸 / 海报）同上，是这台电脑的显示偏好
           "bets_mini", "bets_mini_x", "bets_mini_y",   # R-007 PR D1：押注小窗开关 / 位置是这台电脑的选择
           "theme_hint_v",               # R-007 PR A：新主题一次性提示看过没有（界面状态）
           "manage_hint_v",              # 2.2：场景管理模式一次性提示看过没有（界面状态）
           # R214：AI 语音（key 是机密，绝不进预设；版本 / 区域 / 声音 / 上限也是这台电脑的选择）
           "voice_engine_mode", "ai_deepseek_key", "ai_azure_key", "ai_azure_region", "ai_azure_voice", "ai_daily_cap",
           "report_ai_comments",         # AI 战报短评：要这台电脑上的 DeepSeek 密钥，跟着密钥走
           "comment_alias",              # 自定义代称：圈内的说法，只存这台电脑的设置文件，不跟预设分享出去
           "fame_cloud",                 # 2.5.0 离线称号：上不上传是这台电脑 / 这个人的隐私选择，不跟预设走
           "music_volume_ext",           # 2.4.1 外部播放器音量：和这台电脑上网易云在音量合成器里的音量相乘，是本机的设置
           # WS3：团战时刻显示开关 + 迁移标记 + Discord 机器人（token 等是机密，绝不进预设）
           "show_solo_kill", "show_double_kill", "show_triple_kill", "show_quadra_kill", "fight_v",
           "discord_mode", "discord_bot_token", "discord_app_id", "discord_public_key", "discord_channel_id",
           # 2.2 flow：中转模式是这台电脑的选择；Link key 是机密；服务器 / 频道名跟着机器人设置走
           "relay_mode", "discord_link_key", "discord_guild_name", "discord_channel_name",
           # 2.2 fix：官方机器人自己的一套频道 + 拆分迁移标记
           "discord_official_channel_id", "discord_official_channel_name", "discord_official_guild_name", "discord_split_v",
           "relay_off_asked",             # R2-S3：官方中转上线提示问过没有（界面状态）
           "discord_guild_id", "discord_official_guild_id",   # 云端机器人 S4：所选服务器 id 跟着机器人设置走
           "discord_official_voice_first",                    # 2026-12-19：发到我所在的语音频道（跟着官方机器人设置走）
           "discord_report_auto")                             # 2026-12-28：替用户开过一次战报开关（界面状态）


class PresetError(LookupError):
    """与 app.ApiError 同形（code / extra），由 app.envelope 输出成 {ok:false,error:code}。"""

    def __init__(self, code: str, **extra):
        super().__init__(code)
        self.code = code
        self.extra = extra


# ---------------------------------------------------------------- 纯函数
def clean_name(name) -> str:
    s = " ".join(str(name if name is not None else "").split())
    if not s or len(s) > NAME_MAX:
        raise PresetError("bad_name")
    return s


def snapshot(cfg, lib, areas=("general", "moments", "scenes")) -> dict:
    """当前设置的白名单快照；scenes 只取当前播放器（lib.player）。"""
    out = {}
    if "general" in areas:
        out["general"] = {k: copy.deepcopy(cfg.general.get(k)) for k in GENERAL}
    if "moments" in areas:
        out["moments"] = {mid: {"enabled": bool(m.enabled), "team": str(m.team), "game_volume": float(m.game_volume),
                                "cooldown": float(m.cooldown)} for mid, m in cfg.moments.items()}
    if "scenes" in areas and lib is not None:
        out["scenes"] = {lib.player: {sc: {"type": str((v or {}).get("type") or ""),
                                           "ref": str((v or {}).get("ref") or "")}
                                      for sc, v in lib.scenes.items() if sc in cfg.moments}}
    return out


def scene_str(v) -> str:
    v = v or {}
    return f"{v.get('type')}:{v.get('ref')}" if v.get("type") else ""


def ref_ok(lib, v) -> bool:
    """预设里这条场景绑定能不能用：空绑定（不放音乐）总能用；歌 / 歌单必须还在歌曲库里。"""
    kind, ref = (v or {}).get("type") or "", (v or {}).get("ref") or ""
    if not kind:
        return True
    if kind == "song":
        return ref in lib.songs
    if kind == "playlist":
        return ref in lib.playlists
    return False


def _num_eq(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def diff(preset: dict, cfg, lib) -> list:
    """当前 → 预设的差异行 `{area, key, now, preset}`（general 按键；moments 的键是 `<场景>.<字段>`；
    scenes 的值写成 `type:ref`，空绑定为 ""；引用不到的歌 / 歌单不算差异，因为应用时会跳过）。"""
    now = snapshot(cfg, lib)
    out = []
    for k in GENERAL:
        if k in (preset.get("general") or {}) and not _num_eq(now["general"].get(k), preset["general"][k]):
            out.append({"area": "general", "key": k, "now": now["general"].get(k), "preset": preset["general"][k]})
    for mid, d in (preset.get("moments") or {}).items():
        cur = now["moments"].get(mid)
        if cur is None:
            continue
        for f in MOMENT:
            if f in d and not _num_eq(cur[f], d[f]):
                out.append({"area": "moments", "key": f"{mid}.{f}", "now": cur[f], "preset": d[f]})
    if lib is not None:
        mine = (preset.get("scenes") or {}).get(lib.player) or {}
        cur = now["scenes"][lib.player]
        for sc, v in mine.items():
            if sc in cfg.moments and ref_ok(lib, v) and scene_str(cur.get(sc)) != scene_str(v):
                out.append({"area": "scenes", "key": sc, "now": scene_str(cur.get(sc)), "preset": scene_str(v)})
    return out


# ---------------------------------------------------------------- 存储 + 操作
class Presets:
    def __init__(self, path: str, clock=time.time, version: str = APP_VERSION):
        self.path = path
        self.clock = clock
        self.version = version
        self.lock = threading.RLock()
        self.data = self._load()

    @staticmethod
    def _empty() -> dict:
        return {"v": V, "presets": [], "undo": None}

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("presets"), list) \
                    or not all(isinstance(p, dict) and p.get("id") for p in d["presets"]):
                raise ValueError("bad my_presets.json")
        except FileNotFoundError:
            return self._empty()
        except Exception:
            log.warning("my_presets.json 读不了，改名 .bak 后重建", exc_info=True)
            try:
                os.replace(self.path, self.path + ".bak")
            except OSError:
                pass
            return self._empty()
        out = self._empty()
        out["presets"] = d["presets"][:MAX]
        out["undo"] = d.get("undo") if isinstance(d.get("undo"), dict) else None
        return out

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _get(self, pid) -> dict:
        p = next((x for x in self.data["presets"] if x["id"] == str(pid or "")), None)
        if p is None:
            raise PresetError("unknown")
        return p

    def _new_id(self) -> str:
        used = {p["id"] for p in self.data["presets"]}
        n = 1
        while f"p{n}" in used:
            n += 1
        return f"p{n}"

    # ---- #16 ----
    def list_view(self, player: str | None = None) -> dict:
        with self.lock:
            rows = []
            for p in self.data["presets"]:
                sc = p.get("scenes") or {}
                n_sc = len(sc.get(player) or {}) if player else sum(len(v or {}) for v in sc.values())
                rows.append({"id": p["id"], "name": p["name"], "t": int(p["t"]), "ver": p.get("ver") or "",
                             "sizes": {"general": len(p.get("general") or {}), "moments": len(p.get("moments") or {}),
                                       "scenes": n_sc}})
            return {"presets": rows, "max": MAX}

    def save(self, cfg, lib, name=None, pid=None) -> dict:
        """新建（无 id）或用当前设置覆盖（带 id；name 省略 = 保留原名）。其他播放器的场景绑定保留。"""
        with self.lock:
            old = self._get(pid) if pid not in (None, "") else None
            if old is not None and (name is None or name == ""):
                nm = old["name"]
            else:
                nm = clean_name(DEFAULT_NAME if name is None and old is None else name)
            if old is None and len(self.data["presets"]) >= MAX:
                raise PresetError("full")
            snap = snapshot(cfg, lib)
            scenes = dict((old or {}).get("scenes") or {})
            scenes.update(snap.get("scenes") or {})
            rec = {"id": old["id"] if old else self._new_id(), "name": nm, "t": int(self.clock()), "ver": self.version,
                   "rules_v": RULES_V, "general": snap["general"], "moments": snap["moments"], "scenes": scenes}
            if old is not None:
                self.data["presets"][self.data["presets"].index(old)] = rec
            else:
                self.data["presets"].append(rec)
            self._save()
            return {"id": rec["id"]}

    def diff_view(self, cfg, lib, pid) -> dict:
        with self.lock:
            p = copy.deepcopy(self._get(pid))
        rows = diff(p, cfg, lib)
        return {"changes": rows, "count": len(rows)}

    def _live(self, u) -> bool:
        return bool(u) and self.clock() - float(u.get("t") or 0) <= UNDO_SECS + UNDO_GRACE

    def _remember(self, snap: dict) -> str:
        """写入唯一的撤销位（旧 token 作废）。上一次的撤销窗口还没过时（如 5 秒内连按两次恢复出厂），
        保留那份更早的快照（只补上它没拍到的区域）：撤销回到连串操作之前，而不是第一次操作之后（发布备注 2）。"""
        t = self.clock()
        old = self.data.get("undo")
        if self._live(old):
            snap = {**snap, **copy.deepcopy(old.get("snapshot") or {})}
        token = f"u_{int(t)}_{secrets.token_hex(3)}"
        self.data["undo"] = {"token": token, "t": t, "snapshot": snap}
        self._save()
        return token

    def apply(self, cfg, lib, pid) -> dict:
        """回退到预设：先快照（撤销用），再 save_settings + set_scene；引用不到的歌 / 歌单跳过并计数。"""
        with self.lock:
            p = copy.deepcopy(self._get(pid))
            token = self._remember(snapshot(cfg, lib))
        gen = {k: v for k, v in (p.get("general") or {}).items() if k in GENERAL}
        if int(p.get("rules_v") or 0) < RULES_V and _legacy_phase_wait(gen.get("phase_cut_max_wait")):
            gen["phase_cut_max_wait"] = 180     # 2.4.2 之前存的预设还带着旧默认 4：别把"歌尽量放完"关回去
        mom = {mid: {f: v for f, v in d.items() if f in MOMENT}
               for mid, d in (p.get("moments") or {}).items() if mid in cfg.moments}
        config_mod.save_settings(cfg, gen, mom)
        skipped = 0
        if lib is not None:
            for sc, v in ((p.get("scenes") or {}).get(lib.player) or {}).items():
                if sc not in cfg.moments:
                    continue
                if not ref_ok(lib, v):
                    skipped += 1
                    continue
                if scene_str(lib.scenes.get(sc)) != scene_str(v):
                    lib.set_scene(sc, v.get("type") or "", v.get("ref") or "")
        log.info("回退到我的预设「%s」（跳过 %d 个已不在歌曲库的引用）", p["name"], skipped)
        return {"skipped": skipped, "undo": token}

    def before_reset(self, cfg, lib) -> str:
        """出厂恢复（#17）之前：快照 scenes 与 moments，返回撤销 token。"""
        with self.lock:
            return self._remember(snapshot(cfg, lib, areas=("moments", "scenes")))

    def undo(self, cfg, lib_for, token) -> dict:
        """5 秒内（UNDO_SECS + 在途余量）、且是最近一次的 token 才有效；用过即作废。lib_for(player) → 那个播放器的歌曲库。"""
        with self.lock:
            u = self.data.get("undo") or {}
            if not token or u.get("token") != str(token) or not self._live(u):
                raise PresetError("unknown")
            snap = copy.deepcopy(u.get("snapshot") or {})
            self.data["undo"] = None
            self._save()
        if "general" in snap or "moments" in snap:
            config_mod.save_settings(cfg, snap.get("general"), snap.get("moments"))
        for player, scenes in (snap.get("scenes") or {}).items():
            lib = lib_for(player)
            if lib is not None:
                lib.replace_scenes(scenes)
        log.info("已撤销上一次回退 / 恢复")
        return {}

    def rename(self, pid, name) -> dict:
        """只改名、不改设置，也不动 `t` / `ver`（gate P9 裁定 4）。"""
        with self.lock:
            p = self._get(pid)
            p["name"] = clean_name(name)
            self._save()
            return {}

    def delete(self, pid) -> dict:
        with self.lock:
            p = self._get(pid)
            self.data["presets"].remove(p)
            self._save()
            return {}


PRESET_APIS = ("preset_list", "preset_save", "preset_diff", "preset_apply", "preset_undo", "preset_delete",
               "preset_rename")


def api(store: Presets, cfg, lib, lib_for, name: str, a: dict):
    """A.4 #16。lib = 当前播放器的歌曲库。"""
    a = a or {}
    if name == "preset_list":
        return store.list_view(players.current(cfg.general))
    if name == "preset_save":
        return store.save(cfg, lib, a.get("name"), a.get("id"))
    if name == "preset_diff":
        return store.diff_view(cfg, lib, a.get("id"))
    if name == "preset_apply":
        return store.apply(cfg, lib, a.get("id"))
    if name == "preset_undo":
        return store.undo(cfg, lib_for, a.get("undo"))
    if name == "preset_delete":
        return store.delete(a.get("id"))
    if name == "preset_rename":
        return store.rename(a.get("id"), a.get("name"))
    raise PresetError("unknown")
