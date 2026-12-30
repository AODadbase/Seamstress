"""程序入口：后台识别 + 音频线程 + 本地网页界面。

界面是 seamstress/ui/index.html，由本机 127.0.0.1 上的小服务器提供。
装了 pywebview 时显示在独立窗口里（像普通 App），否则自动用默认浏览器打开。

2.2 flow（简化使用流程）新接口：discord_setup / discord_official_start / discord_official_poll / discord_official_channels
（官方机器人 + 自带机器人一步连接）、clip_peek（剪贴板识别）、pl_suggest_name、settings_patch（设置页自动保存）；
pl_create 多了 scene / items，pl_add 多了 items。中转地址一律 config.relay_url()。
"""
from __future__ import annotations

import collections
import json
import logging
import math
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import coins as coins_mod
from . import config as config_mod
from . import library as library_mod
from . import netease
from . import party as party_mod
from . import players
from . import postgame as postgame_mod
from . import presets as presets_mod
from . import sources
from . import updater
from .audio import AudioEngine
from .director import Director
from .riot import Watcher

log = logging.getLogger("seamstress")

APP_NAME = "Seamstress"
from .version import APP_VERSION  # noqa: E402,F401  P9：版本号只在 version.py 一处（app.APP_VERSION 照旧可用）
FALLBACK_AFTER = 30   # 独立窗口多少秒没出来，就用 Edge/Chrome 小窗兜底
PORT = 47231          # 固定端口：用来防止重复打开，也让 Pengu 插件能检测到程序是否在运行

GROUPS = [   # 组名是界面翻译用的 key
    ("client", ["lobby", "matchmaking", "champ_select"]),
    ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
    ("fight", ["solo_kill", "double_kill", "triple_kill", "quadra_kill", "pentakill",
               "last_alive", "ally_wipe", "enemy_wipe"]),
    ("result", ["victory", "defeat"]),
]


def _check_value(key: str, value, default):
    """settings_patch 的值按默认值的类型检查（2.2 fix QA-1 H4）。不对 → ApiError("bad_value", key=key)。"""
    bad = ApiError("bad_value", key=key)
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise bad
    elif isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise bad
        try:
            f = float(value)
        except (TypeError, ValueError):
            raise bad from None
        if f != f or f in (float("inf"), float("-inf")):
            raise bad
        value = int(f) if isinstance(default, int) and f == int(f) and not isinstance(value, float) else f
    elif isinstance(default, list):
        if not isinstance(value, list):
            raise bad
        if key == "discord_hooks" and not all(isinstance(h, dict) for h in value):
            raise bad
    elif isinstance(default, str):
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise bad
    return value


# 2.2 fix S9：英文场景名（和 ui/i18n.js 的 SCENE_NAMES.en 一致）
SCENE_NAMES_EN = {"lobby": "Lobby", "matchmaking": "Matchmaking", "champ_select": "Draft / Loading", "rift": "On the Rift",
                  "first_blood": "First Blood", "dragon": "Dragon", "voidgrubs": "Voidgrubs", "baron": "Baron",
                  "elder_dragon": "Elder Dragon", "last_alive": "Still here", "ally_wipe": "Team wiped", "enemy_wipe": "Enemy wiped",
                  "solo_kill": "Solo kill", "double_kill": "Double kill", "triple_kill": "Triple kill", "quadra_kill": "Quadra kill",
                  "pentakill": "Pentakill", "victory": "Victory", "defeat": "Defeat"}


class ApiError(Exception):
    """业务错误（A.4 v4 外壳）：`raise ApiError("insufficient", need=40, loan_room=420)`
    → `{"ok": false, "error": "insufficient", "extra": {"need": 40, "loan_room": 420}}`。业务函数一律不返回 {"ok": false}。"""

    def __init__(self, code: str, **extra):
        super().__init__(code)
        self.code = str(code)
        self.extra = extra


def envelope(fn, *args, **kw) -> dict:
    """调用接口函数并包成 A.4 外壳：成功 {ok:true,data}；ApiError → {ok:false,error:code,extra?}；
    其他异常 → {ok:false,error:str(e)}。"""
    try:
        return {"ok": True, "data": fn(*args, **kw)}
    except (ApiError, coins_mod.CoinError) as e:      # coins.CoinError 与 ApiError 同形（P2）
        out = {"ok": False, "error": e.code}
        if e.extra:
            out["extra"] = e.extra
        return out
    except Exception as e:
        return {"ok": False, "error": str(e)}


ACH_APIS = ("ach_list", "ach_champs", "ach_champ", "ach_get", "aug_codex")       # aug_codex：④c-2 海克斯图鉴


def ach_api(hof, name: str, a: dict):
    """A.4 #18–#21（P4c）。cid 不在英雄目录 / 成就不存在或是未触发的隐藏 → ApiError("unknown")。"""
    a = a or {}
    if name == "ach_list":
        return hof.ach_list(a)
    if name == "aug_codex":
        return hof.aug_codex(a)
    if name == "ach_champs":
        return hof.ach_champs(a)
    if name == "ach_champ":
        out = hof.ach_champ(a.get("cid"))
    elif name == "ach_get":
        out = hof.ach_get(a.get("id"))
    else:
        raise ApiError("unknown")
    if out is None:
        raise ApiError("unknown")
    return out


def wire_catalog(postgame, lcu=None, app_dir: str | None = None, watcher=None, debug: bool = False, on_table=None):
    """英雄目录与 items.json（P4c，Amendment 7 / gate P1 + gate P4b 条件 5）：先问 LCU（成功写缓存），否则用缓存。
    目录 → HallOfFame（成就目录、@名字 → @cid）、ach_hidden.configure（五辅助 / 五射手）、赛后 parse 的英雄名；
    items → ach_hidden 的鞋表。lcu=None = 启动时只读缓存。
    主线 3 ④c-1：连上客户端时读客户端版本（海克斯计数的「季」在对局详情没取到时用）；debug（调试模式）开着时
    把候选的增强符文数据表存到 app_dir/debug/augment_tables.json（只在本机，不上传；失败只记日志）。"""
    from . import ach_hidden
    from . import champs as champs_mod
    d = app_dir or config_mod.app_dir()
    cat = champs_mod.load(lcu, os.path.join(d, "champions.json"))
    items = champs_mod.load_items(lcu, os.path.join(d, "items.json"))
    ach_hidden.configure(champs=cat if len(cat) else None, items=items)
    if len(cat):
        postgame.hof.set_champs(cat)
        if watcher is not None:
            watcher.champ_names = {cid: cat.name(cid) for cid in cat.ids()}
    if lcu is not None:                  # 放在英雄目录之后、单独线程：客户端卡住时不拖慢目录加载（reviewer 2026-12-19）
        import threading
        threading.Thread(target=wire_augments, args=(lcu, d, debug, on_table), name="augments", daemon=True).start()
    else:                                # ④c-2：启动时先用缓存的海克斯表
        from . import augments
        augments.load_cached(os.path.join(d, augments.TABLE_CACHE))
    return cat, items


def wire_augments(lcu, app_dir: str, debug: bool = False, on_table=None) -> None:
    """④c-1：客户端版本 + 调试模式下存候选增强符文表；④c-2：读海克斯表（名字 / 稀有度 / 图标）并缓存，
    读到后调 on_table()（跑一次 META：按档累计 / 集齐类的成就当场补发）。任何出错只记日志，不影响英雄目录。"""
    from . import augments
    try:
        augments.read_client_version(lcu)
        if augments.load_table(lcu, os.path.join(app_dir, augments.TABLE_CACHE)) and on_table is not None:
            on_table()
        if debug:
            augments.dump_tables(lcu, os.path.join(app_dir, "debug", augments.DUMP_NAME))
    except Exception:
        log.debug("增强符文表 / 客户端版本读取出错", exc_info=True)


COIN_APIS = ("coins", "loan_repay")
# 2.2 flow：设置页的一步连接 / 剪贴板识别（App._flow_api）
FLOW_APIS = ("discord_setup", "discord_official_start", "discord_official_poll", "discord_official_channels", "clip_peek",
             "discord_official_link", "discord_official_unlink",       # 2.2 fix：发给管理员的链接 / 换服务器时吊销 key
             "discord_official_code",                                    # 机器人已在服务器里：/连接软件 的连接码
             "discord_official_pending", "discord_official_pending_drop")   # 2.2 fix R2-S4：等管理员授权的待办存在后端（重启后接着等）
# R2-S4：发给管理员后等他点链接的待办（verifier + 开始时间）存在数据目录的小文件里，1 小时过期；不进 settings / 预设 / 日志。
OFFICIAL_PENDING_FILE = "official_pending.json"
OFFICIAL_PENDING_S = 3600
# 轮询官方授权时，这些错误再等也不会变好：界面立刻停下来说人话（QA-2 N1）
OFFICIAL_POLL_FATAL = ("bad_verifier", "official_not_enabled", "no_relay", "old_relay", "bad_state", "expired")
VOICE_APIS = ("voice_status", "voice_preview", "voice_test", "voice_detect_user",          # R212：设置 › 战报 › 语音播报
              "voice_ai_voices", "voice_ai_test")                                       # R214：AI 版（Azure 声音列表 / 测试 AI）


def voice_api(vc, postgame, name: str, a: dict):
    """语音播报的设置页接口。a["general"] = 设置页草稿里的值（还没保存也按它来）。vc = None（初始化失败）→ 只报不可用。"""
    a = a or {}
    if vc is None:
        return {"ok": False, "error": "unavailable", "missing": ["deps"], "voices": [], "deps": {}}
    v = vc.view(a.get("general"))
    if name == "voice_status":
        return v.status()
    if name == "voice_detect_user":
        u = v.detect_user(save=False)
        return {"ok": bool(u), **u}
    if name == "voice_ai_voices":
        return v.ai_voices()
    rep = getattr(postgame, "last", None)
    if name == "voice_preview":
        return v.preview(rep)
    if name == "voice_ai_test":
        return v.ai_test(rep)
    return v.test(rep)
AI_COMMENTS_APIS = ("ai_comments_last", "ai_comments_test")


def ai_comments_api(postgame, cfg, name: str, a: dict) -> dict:
    """AI 短评的设置页接口。a["general"] = 设置页草稿（密钥还没保存也按它试）。"""
    from . import ai_comments
    rep = getattr(postgame, "last", None)
    if name == "ai_comments_last":
        return {"ok": True, **ai_comments.last(rep)}
    g = {**(getattr(cfg, "general", None) or {}), **((a or {}).get("general") or {})}
    return ai_comments.test(rep, g)
DEBRIEF_APIS = ("debrief_list", "debrief", "debrief_chart")                    # A.4 #24 #25（P8，E.9b）；R210 评分图
from .bets_mini import BETS_MINI_APIS, bets_mini_api                            # noqa: E402（R-007 PR D1 押注小窗）
PARTY_APIS = ("party_view", "bet_place", "bet_preview", "coin_board",            # A.4 #2–#4 #23（P6）
              "friends", "friend_profile", "friend_view_log")                   # A.4 #6 #7 #11（P6，gate P1 ④）


def debrief_api(hub, name: str, a: dict):
    """组队战报接口（P8）。今日没有组排对局 → none；round 不在今日列表 → unknown（走 v4 外壳）。"""
    from .debrief import DebriefError
    a = a or {}
    if name == "debrief_list":
        return hub.list_view()
    try:
        if name == "debrief_chart":
            return hub.chart(a.get("round"), str(a.get("kind") or ""), "zh" if a.get("lang") == "zh" else "en")
        return hub.view(a.get("round"))
    except DebriefError as e:
        raise ApiError(e.code) from None


def party_api(party, hub, name: str, a: dict):
    """组排接口（P6）。party = PartySync（带 coins / friends / hof），hub = CoinHub（META）。"""
    a = a or {}
    if name == "party_view":
        return party.party_view()
    if name == "bet_preview":
        return party.bet_preview(a.get("market"), a.get("add"))
    if name == "bet_place":
        return party.bet_place(a.get("market"), a.get("add"), bool(a.get("borrow")))
    if name == "coin_board":
        return party.coin_board()
    fr = party.friends
    if fr is None:
        raise ApiError("unknown")
    online = party.online_pids()
    wr = party._wr_me()
    if name == "friends":
        return fr.list_view(online, wr)
    if name == "friend_profile":
        out = fr.profile_view(str(a.get("pid") or ""), online, wr, party.coins.day() if party.coins else None)
        if out is None:
            raise ApiError("unknown")
        return out
    if name == "friend_view_log":
        fr.log_view()
        if hub is not None:
            hub.settle()                  # "串门"类 META（friend_views）
        return {}
    raise ApiError("unknown")
FAME_APIS = ("fame_view", "fame_buy", "fame_equip", "fame_rematch", "fame_route")      # A.4 #12–#15（P5）；fame_route = 称号详情页
AUG_ICON_MISS_S = 600             # ④c-2：海克斯官方图标拿不到时，多久内不再问客户端
AUG_ICON_MAX = 2_000_000          # 单个图标的大小上限（字节）
META_ROUNDS = 3                   # META 解锁发币 → 又是币事件 → 再跑 META，最多 3 轮（同 HallOfFame._meta_pass）


class CoinHub:
    """SS币接线（P4d，Amendment 7 / gate P2 + gate P3 / P4b / P4c）：启动礼包、每日规则调用点、赛后结算、
    META 的触发时机、接口 coins / loan_repay / state 的币字段。App 只调用这里，测试不必起整个 App。

    coins = coins.Coins；hof = postgame.HallOfFame；friends_path = friends.json（META 的好友类计数）。"""

    def __init__(self, coins, hof, friends_path: str | None = None, friends=None):
        self.coins = coins
        self.hof = hof
        self.friends_path = friends_path
        self.friends = friends            # P6（gate P4d）：与 PartySync 共享的 friends.Friends 实例
        self.general: dict = {}           # App 接上 cfg.general（loan_confirm）
        self.on_duel = None               # P6：fame_rematch 扣款后把重赛注发到中转 on_duel(round, title, amount, rematch)
        self.lock = threading.RLock()
        self.game_music = 0.0             # 本局期间实际放歌的秒数（Report.music_sec）
        self._in_game = False
        coins.limit_source = self.limit_source
        hof.meta_ctx = self.meta_ctx

    # ---- 额度 / META 上下文 ----
    def limit_source(self):
        """E.6b 额度来源：称号部分 = 拥有的名人堂称号按档（P5）；成就部分 = 我已解锁成就按档计数（含隐藏，不含每好友里程碑）。
        由 Coins.limit() 在币的锁里调用，所以直接读 coins.data（RLock，同一线程）。"""
        from . import fame
        f = self.coins.data["fame"]
        gifts = set(f.get("gifts") or ())                # 发的免费称号不算额度
        return fame.owned_tiers([t for t in f.get("owned") or () if t not in gifts]), self.hof.ach_tiers()

    def _friends(self) -> tuple[dict, int]:
        if self.friends is not None:
            with self.friends.lock:
                import copy as _copy
                return _copy.deepcopy(self.friends.data["friends"]), int(self.friends.data.get("views", 0) or 0)
        if not self.friends_path:
            return {}, 0
        try:
            with open(self.friends_path, encoding="utf-8") as f:
                d = json.load(f)
            fr = d.get("friends") if isinstance(d, dict) else None
            return (fr if isinstance(fr, dict) else {}), int((d or {}).get("views", 0) or 0)
        except Exception:
            return {}, 0

    def meta_ctx(self, coins_view: dict | None = None) -> dict:
        fr, views = self._friends()
        return {"coins": coins_view if coins_view is not None else self.coins.meta_view(),
                "friends": fr, "friend_views": views}

    # ---- META：币事件 / 发牌 / 听歌落盘 / 换日之前 ----
    def _pay_meta(self, ctx: dict | None) -> list:
        """跑一次 META；新解锁走 unlocks()（一批一条流水），发了币就再跑，直到没有新解锁（最多 3 轮；gate P4c 条件 4）。"""
        got = []
        for _ in range(META_ROUNDS):
            new = self.hof.check_meta(ctx if ctx is not None else self.meta_ctx())
            if not new:
                break
            got += new
            self.coins.unlocks([self.hof.unlock_item(a) for a in new], source="meta")   # 非对局解锁：不写"本局"
            ctx = None                    # 之后用发完币的最新值
        return got

    def meta_now(self) -> list:
        """不等币事件，马上跑一次 META 并发币（④c-2：读到海克斯表后，按档累计 / 集齐类当场补发；已解锁的不会重复发）。"""
        with self.lock:
            return self._pay_meta(None)

    def settle(self) -> list:
        """币有改动（落盘过）→ 跑 META；07:00 换日清零之前留的快照 → 先用旧一天的值跑一次（gate P4b）。"""
        with self.lock:
            got = []
            for _ in range(META_ROUNDS + 1):
                snaps, due = self.coins.take_meta()
                if not snaps and not due:
                    break
                for snap in snaps:
                    got += self._pay_meta(self.meta_ctx(snap))
                if due:
                    got += self._pay_meta(None)
            return got

    # ---- 启动 / 退出 ----
    def start(self) -> int:
        """启动：legacy_done 为假时发一次礼包（2.0.1 升级且礼包没领 → 老裁缝礼包；否则开张礼），然后 launch()。"""
        with self.lock:
            got = 0
            backfill = self.hof.legacy_pending()
            got += self.coins.welcome(backfill)            # 已领过（legacy_done）→ 0；backfill None → 开张礼 1200；补解锁不逐个发币
            if backfill is not None:
                self.hof.claim_legacy()                    # welcome 成功以后（或 coins.json 早已领过）才标记
            std = self.hof.std_pending()                   # 主线 3 ①：难度标准升级补记的新手首档，一条流水
            if std:
                self.hof.claim_std()                       # 先标记再发币：中途崩溃最多少发几十币，不会重复发
                got += self.coins.unlocks([self.hof.unlock_item(a) for a in std], source="meta")
            got += self.coins.launch()
            self.free_titles()
            self.settle()
            return got

    def free_titles(self) -> list:
        """免费黑铁称号（名人堂分层，George 2026-12-18 08:38）：峡谷新兵装上就有；新锐 = 走完新手教程（onboard_v ≥ 1，
        跳过不算；老存档升级时已确认过播放器的直接发）；兵线行者 = 记录到第 1 局。幂等，启动 / 每局 / 设置改了都调。
        存档迁移（fame.v 1 → 2）：已拥有的称号一律保留，不退币也不补差价（战友等改成付费的照旧在手）。"""
        from . import fame_catalog as FC
        g = self.general or {}
        with self.hof.lock:                              # 取锁顺序 CoinHub.lock → hof.lock（start / after_game 已持有 CoinHub.lock）
            me = self.hof._me() or {}
            games = int((me.get("counters") or {}).get("games", 0) or 0)
        with self.lock:
            want = [FC.FREE_INSTALL]
            migrate = self.coins.fame_migrated() < 2
            if int(g.get("onboard_v", 0) or 0) >= 1 or (migrate and g.get("player_confirmed")):
                want.append(FC.FREE_TUTORIAL)
            if games >= 1:
                want.append(FC.FREE_FIRST_GAME)
            names = {t: (FC.BY_ID[t]["zh"], FC.BY_ID[t]["en"]) for t in want}
            try:
                new = self.coins.grant_titles(want, names)
                if migrate:
                    self.coins.mark_fame_migrated(2)
            except Exception:
                log.warning("发免费名人堂称号失败", exc_info=True)
                return []
            if new:
                log.info("发免费名人堂称号：%s", ", ".join(new))
            return new

    def flush(self) -> None:
        with self.lock:
            self.coins.flush()

    # ---- 每日规则的调用点 ----
    def tarot(self, cards) -> int:
        with self.lock:
            got = self.coins.tarot(cards=list(cards or ()))
            self.settle()                  # 每次 tarot() 之后都跑 META（同一天第二次发牌不发币，hx_fated 仍要判）
            return got

    def tick(self, playing: bool, in_game: bool = False, seconds: float = 1.0) -> int:
        """App 每秒调一次：真正在播放时 music_tick；对局中放歌的秒数记进 game_music（新一局开始时清零）。"""
        with self.lock:
            if in_game and not self._in_game:
                self.game_music = 0.0
            self._in_game = bool(in_game)
            if not playing:
                return 0
            if in_game:
                self.game_music += seconds
            got = self.coins.music_tick(seconds)
            self.settle()                  # 只在落盘过（发币 / 满 60 秒）时真的跑 META
            return got

    def after_game(self, rep) -> int:
        """赛后（HallOfFame.record 之后）：party_game（提前投降只看 bets.early_surrender）+ 本局"我"的首次解锁一条流水。"""
        from . import bets
        from . import titles as T
        me = next((p for p in rep.players if p.me), None)
        if me is None:
            return 0
        with self.lock:
            n = len(rep.party) if me.party else 1
            got = self.coins.party_game(n, bets.early_surrender(rep))
            items = [self.hof.unlock_item(a) for a in me.unlocked]
            items += [{"id": h, "kind": "personal", "rarity": T.rarity(h), "handwritten": False} for h in me.new_hidden]
            if me.party:
                items += [{"id": t, "kind": "personal", "rarity": T.rarity(t), "handwritten": False} for t in rep.new_party]
            if items:
                got += self.coins.unlocks(items)
            self.free_titles()
            self.settle()
            return got

    # ---- 接口 ----
    # ---- 名人堂称号（P5，A.4 #12–#15）----
    party = None   # P6 接上：() -> {"round", "state": open|locked|closed, "me": pid, "view": party_view, "status": fame_view.status}

    def _party(self) -> dict:
        try:
            return dict(self.party() or {}) if self.party else {}
        except Exception:
            log.warning("party 状态出错", exc_info=True)
            return {}

    def fame_view(self) -> dict:
        from . import fame
        ctx = fame.AchCtx.of(self.hof)
        st = self.coins.fame_state()
        return fame.view(st, self.coins.balance, self.coins.debt(), self.coins.day(), ctx, self._party().get("status"))

    def fame_api(self, name: str, a: dict):
        from . import fame
        from . import fame_catalog as FC
        if name == "fame_view":
            return self.fame_view()
        if name == "fame_route":                       # 称号详情页：点进去才算这一个称号的解锁路线
            tid = str(a.get("id") or "")
            if FC.get(tid) is None:
                raise ApiError("unknown")
            return fame.route(tid, fame.AchCtx.of(self.hof), self.coins.fame_state().get("owned") or ())
        if name == "fame_buy":
            with self.lock:
                fame.buy(self.coins, fame.AchCtx.of(self.hof), str(a.get("id") or ""))
                self.settle()                          # 购买是币事件：fame_buy_* 等 META（可能再发解锁币）
                return {"balance": self.coins.balance, "view": self.fame_view()}
        if name == "fame_equip":
            fame.equip(self.coins, str(a.get("id") or ""))
            if getattr(self, "titles", None) is not None:      # 离线称号：换装尽快同步
                self.titles.poke()
            return {"view": self.fame_view()}
        if name == "fame_rematch":
            title = str(a.get("title") or "")
            st = self.coins.fame_state()
            hold = fame.holds_today(st.get("holds") or {}, self.coins.day()).get(title)
            if FC.get(title) is None or not hold or st.get("equipped") != title:
                raise ApiError("no_duel")
            p = self._party()
            if p.get("state") == "locked":
                raise ApiError("locked")
            if p.get("state") != "open" or not p.get("round"):
                raise ApiError("closed")
            if hold.get("pid") == p.get("me"):
                raise ApiError("no_duel")                 # 占有者自己不重赛（自动跟注在 P6）
            with self.lock:
                cost = fame.rematch_cost(title, hold)
                borrow = bool(a.get("borrow"))
                if not self.general.get("loan_confirm", True):    # 关掉借款确认：与下注同一规则，自动借
                    borrow = True
                out = self.coins.duel_stake(str(p["round"]), title, cost, borrow=borrow, rematch=True)
                self.settle()
            if self.on_duel is not None:
                self.on_duel(str(p["round"]), title, int(out.get("amount", cost)), True)
            return {"balance": self.coins.balance, "view": self._party().get("view") or {}}
        raise ApiError("unknown")

    def allin(self) -> list:
        """coin_allin（titles.EXTERNAL）：下注后余额正好为 0（下注前 ≥ 100）→ 计数 +1，解锁按 META 发币（P6）。"""
        with self.lock:
            new = self.hof.bump_external("coin_allin")
            if new:
                self.coins.unlocks([self.hof.unlock_item(x) for x in new], source="meta")
            self.settle()
            return new

    def api(self, name: str, a: dict):
        a = a or {}
        if name in FAME_APIS:
            return self.fame_api(name, a)
        if name == "coins":
            return self.coins.view()
        if name == "loan_repay":
            out = self.coins.repay(a.get("amount"))
            self.settle()
            return out
        raise ApiError("unknown")

    def state_view(self, cseq=None) -> dict:
        self.settle()                      # 运行中跨 07:00 的补发启动币也是币事件
        try:
            cseq = None if cseq is None else int(cseq)
        except (TypeError, ValueError):
            cseq = None
        return self.coins.state_view(cseq)


def window_theme(cfg) -> tuple[str, str]:
    """R-007 PR A：建窗口时用的 (地址后缀 "?theme=…", 原生窗口底色)，按设置里的 ui_theme。格温也带上 "?theme="（空值），
    这样首帧不会被 localStorage 里别的旧值带偏。"""
    t = config_mod._clean_general("ui_theme", (getattr(cfg, "general", None) or {}).get("ui_theme", ""))
    return "?theme=" + t, config_mod.UI_THEME_WINDOW_BG.get(t, config_mod.UI_THEME_WINDOW_BG[""])


def window_look(cfg) -> str:
    """round9 PR-2：建窗口时地址上的 "&look=…"（接在 window_theme 的 "?theme=…" 后面），按设置里的 ui_look。经典也带上空值，
    这样 <head> 的首帧脚本不会被 localStorage 里别的旧值带偏（和主题同一做法）。"""
    v = config_mod._clean_general("ui_look", (getattr(cfg, "general", None) or {}).get("ui_look", ""))
    return "&look=" + v


def ui_dir() -> str:
    return os.path.join(config_mod.resource_dir(), "seamstress", "ui")


_TOKENS_CACHE: dict = {}


def ui_tokens_css() -> str:
    """R-007 PR D1：`/ui-tokens.css` = index.html 的 :root、墨白、蓝白三块 token 表（加上 @supports 里的 linear() 缓动）原样拼起来。
    小窗页面 <link> 它，不在页面里再抄一份 token（单一事实来源；也不新增 .css 文件进 ui/，棘轮不会漏数）。按 index.html 的修改时间缓存。"""
    path = os.path.join(ui_dir(), "index.html")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return ""
    if _TOKENS_CACHE.get("mt") == mt:
        return _TOKENS_CACHE["css"]
    with open(path, encoding="utf-8") as f:
        s = f.read()
    parts = []
    for rx in (r"(?m)^:root\{.*?\n\}", r"@supports \(transition-timing-function:linear\(0,1\)\)\{.*?\n\}",
               r'(?m)^html\[data-theme="ink"\]\{.*?\n\}', r'(?m)^html\[data-theme="blue-white"\]\{.*?\n\}'):
        m = re.search(rx, s, re.S)
        if m:
            parts.append(m.group(0))
    css = "/* 由 index.html 原样抽出（app.ui_tokens_css）；不要在这里改 token */\n" + "\n".join(parts) + "\n"
    _TOKENS_CACHE.update(mt=mt, css=css)
    return css


def open_path(p: str):
    if sys.platform == "darwin":
        subprocess.run(["open", p])
    else:
        os.startfile(p)  # type: ignore[attr-defined]


class LogBuffer(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines: collections.deque = collections.deque(maxlen=300)
        self.seq = 0
        self.buf_lock = threading.Lock()   # 注意：不能叫 self.lock，那是 logging 自己的锁，覆盖了会死锁

    def emit(self, record):
        with self.buf_lock:
            self.seq += 1
            self.lines.append((self.seq, self.format(record)))

    def since(self, n: int):
        with self.buf_lock:
            return self.seq, [t for s, t in self.lines if s > n]


class App:
    def __init__(self):
        self.cfg = config_mod.load()
        self.status = {"lcu": False, "phase": "None", "game": False}
        self.logs = LogBuffer()
        self.quit_event = threading.Event()
        self.window_ok = False
        self._setup_logging()
        self.engine = AudioEngine(self.cfg, on_finished=lambda mid: self.director.on_finished(mid))
        self.libs: dict[str, library_mod.Library] = {}   # 每个播放器一个独立的歌曲库
        self.engine.library = self.lib
        try:
            config_mod.migrate_fight(self.cfg, self.lib)
        except Exception:
            log.warning("团战时刻显示开关迁移失败", exc_info=True)
        self.installer = updater.Installer()
        self.update_info: dict = {}
        self.update_checker = None
        self.just_updated = self._just_updated()
        self.sync_lock = threading.Lock()
        self.sync = {"active": False, "seq": 0, "name": "", "done": 0, "total": 0, "error": "", "result": None}
        self.director = Director(self.cfg, self.engine)
        self.engine.resume_target = self.director.resume_moment
        self.engine.handoff_target = self.director.handoff_moment
        self.postgame = postgame_mod.PostGame(self.cfg, os.path.join(config_mod.app_dir(), "hall_of_fame.json"))
        try:
            wire_catalog(self.postgame)           # 启动时用缓存的 champions.json / items.json
        except Exception:
            log.warning("读取英雄目录缓存失败", exc_info=True)
        d = config_mod.app_dir()
        from . import friends as friends_mod
        self.friends = friends_mod.Friends(os.path.join(d, "friends.json"))      # 与 PartySync 共享（gate P4d）
        self.coinhub = CoinHub(coins_mod.Coins(os.path.join(d, "coins.json")), self.postgame.hof,
                               os.path.join(d, "friends.json"), friends=self.friends)
        self.coinhub.general = self.cfg.general
        self.postgame.music_sec = lambda: self.coinhub.game_music
        self.postgame.on_recorded = self.coinhub.after_game
        try:
            self.coinhub.start()                  # 开张礼 / 老裁缝礼包（只一次）+ 今日开张
            self._augments_loaded()               # ④c-2：缓存的海克斯表 / 新季表行 → 启动时就补发（已解锁的不重复）
        except Exception:
            log.warning("SS币启动出错", exc_info=True)
        from .overlay import Overlay
        self.overlay = Overlay(self)              # 赛后战报小窗（2.2.1 起不再显示对局中的实时承伤 / 治疗）

        def on_loaded(b):
            self.director.on_loaded(b)
            try:
                self.overlay.set_game(b)
            except Exception:
                log.exception("对局小窗出错")
            bm = getattr(self, "bets_mini", None)
            if bm is not None:
                try:
                    bm.set_game(b)                        # 进了峡谷：押注小窗再兜一次收起
                except Exception:
                    log.debug("押注小窗出错", exc_info=True)
        def on_phase(ph):
            self.director.on_phase(ph)
            try:
                self.overlay.on_phase(ph)                 # 进入下一次英雄选择 → 赛后小窗让开
            except Exception:
                log.debug("赛后小窗出错", exc_info=True)
            bm = getattr(self, "bets_mini", None)
            if bm is not None:
                try:
                    bm.on_phase(ph)                       # 选人 → 押注小窗（条件满足才弹）；开局 → 收起
                except Exception:
                    log.debug("押注小窗出错", exc_info=True)
            v = getattr(self, "voice", None)              # R212 fix：新的一局开始（选英雄 / 载入 / 游戏中）→ 正在播的语音立刻停
            if v is not None:
                try:
                    v.on_phase(ph)
                except Exception:
                    log.debug("中止语音播报出错", exc_info=True)
        self.watcher = Watcher(self.cfg, on_phase, self.director.on_moment,
                               lambda d: self.status.update(d), on_loaded,
                               on_postgame=self.postgame.handle,
                               on_lcu=lambda lcu: wire_catalog(self.postgame, lcu, watcher=self.watcher,
                                                                  debug=bool(self.cfg.general.get("debug_mode")),
                                                                  on_table=self._augments_loaded))
        self.watcher.on_postgame_early = self.postgame.warm      # R211 fix：OP.GG 取数和等对局详情同时进行
        from .riot import LcuClient
        self.party = party_mod.PartySync(self.cfg, self.lib, self.engine, self.director,
                                         lambda: LcuClient(self.cfg.general["league_path"]), APP_VERSION,
                                         coins=self.coinhub.coins, friends=self.friends, hof=self.postgame.hof,
                                         key_path=os.path.join(config_mod.app_dir(), "party_key"))
        self.party.hub = self.coinhub
        from . import title_cloud                  # 2.5.0 离线称号：我装备的称号同步到官方中转 + 大厅阶段预取队友的
        self.titles = title_cloud.TitleCloud(self.cfg, self.coinhub.coins, config_mod.app_dir())
        self.party.titles = self.titles
        from .bets_mini import BetsMini
        self.bets_mini = BetsMini(self, self.party)     # R-007 PR D1：选人时的押注小窗（撤回期在后端；押注逻辑仍全在 PartySync）
        self.party.loaded = lambda: bool(self.watcher.loaded)
        self.party.live_ok = lambda: bool(self.status.get("game"))
        self.coinhub.party = self.party.fame_party
        self.coinhub.on_duel = self.party.send_duel
        self.postgame.before_record = self.party.settle_game
        from . import debrief as debrief_mod
        self.debrief = debrief_mod.Debriefs(os.path.join(d, "debriefs.json"), party=self.party,
                                            hof=self.postgame.hof, coins=self.coinhub.coins, cfg=self.cfg)
        self.party.on_debrief = self.debrief.on_msg
        self.presets = presets_mod.Presets(os.path.join(d, "my_presets.json"))     # H.1 我的预设（P9）
        self.postgame.on_recorded = self._on_recorded
        try:                                       # R212：赛后语音播报（可选组件缺了也只是不播）
            from . import voice as voice_mod
            self.voice = voice_mod.VoiceCast(self.cfg, save=lambda d: config_mod.save_settings(self.cfg, d, None))
            self.postgame.voice = self.voice
        except Exception:
            log.warning("语音播报初始化失败", exc_info=True)
            self.voice = None
        self.engine.party = self.party
        from .stream import Streamer
        self.engine.stream = Streamer()

    def _close_minis(self) -> None:
        """退出前关掉所有小窗（R-007 D1 review B1）。pywebview 要**所有**窗口都关掉才退出事件循环（WinForms on_close 数
        BrowserView.instances，Cocoa windowWillClose_ 数 instances）：只销毁主窗口时，押注小窗还开着 → 进程不退、App.shutdown()
        不会被调用，小窗的后台循环照常把撤回期里的注发出去。所以 quit / 主窗口 closing 都先调这里：押注小窗作废没发出的注、
        写下次启动的提示、停线程、销毁窗口；战报小窗立即收起。都幂等（App.shutdown() 里那次调用留作兜底）。"""
        bm = getattr(self, "bets_mini", None)
        if bm is not None:
            try:
                bm.shutdown()
            except Exception:
                log.debug("退出时关押注小窗出错", exc_info=True)
        ov = getattr(self, "overlay", None)
        if ov is not None:
            try:
                ov.hide()
            except Exception:
                log.debug("退出时关赛后小窗出错", exc_info=True)

    def _on_main_closing(self, *_):
        """主窗口 closing（系统关窗 / Alt+F4 / 任务栏关闭）：先取设置页没保存的改动，再关小窗（同 quit）。不返回 False = 不拦关窗。"""
        try:
            self._pull_ui_pending()
        except Exception:
            log.debug("关窗口前取界面未保存的设置失败", exc_info=True)
        self._close_minis()

    def _show_party(self) -> bool:
        """押注小窗「完整押注页 ›」：主窗口到前面、切到组排页（用户点的，可以拿焦点）。"""
        ok = bool(self.api("show", {}))
        w = getattr(self, "window", None)
        if w is not None and getattr(self, "window_ok", False):
            def go():
                try:
                    w.evaluate_js("window.NAV && NAV.page !== 'party' && NAV.go('party', 'click')")
                except Exception:
                    log.debug("切到组排页失败", exc_info=True)
            threading.Thread(target=go, daemon=True, name="show-party").start()
        return ok

    def _debrief_state(self) -> dict:
        """A.4 #1′：debrief_rev / debrief_new（还没接上 Debriefs 时为 0 / ""）。"""
        d = getattr(self, "debrief", None)
        return d.state_view() if d is not None else {"debrief_rev": 0, "debrief_new": ""}

    def _on_recorded(self, rep):
        """赛后（HallOfFame.record 之后）：先发币（party_game / 本局解锁），再生成组队战报并发本机 debrief 消息；
        赛后战报小窗在自己的线程里画图、弹出（不拖 Discord 战报）。"""
        try:
            self.coinhub.after_game(rep)
        finally:
            try:
                self.debrief.on_game(rep)
            except Exception:
                log.warning("生成组队战报出错", exc_info=True)
            ov = getattr(self, "overlay", None)
            if ov is not None and hasattr(ov, "on_report"):
                threading.Thread(target=self._overlay_report, args=(ov, rep), daemon=True, name="overlay").start()

    @staticmethod
    def _overlay_report(ov, rep):
        try:
            ov.on_report(rep)
        except Exception:
            log.warning("赛后战报小窗出错", exc_info=True)

    def _lib_for(self, pid: str):
        if pid not in players.PLAYERS:
            return None
        if pid not in self.libs:
            self.libs[pid] = library_mod.Library(pid)
        return self.libs[pid]

    def _replay_current(self):
        """场景绑定被整体改过（出厂恢复 / 回退到预设 / 撤销）：正在放的场景马上换成新选的音乐。"""
        cur = self.engine.current_id
        if cur and cur in self.cfg.moments:
            try:
                self.engine.play(self.cfg.moments[cur], force=True)
            except Exception:
                log.debug("换成新绑定的音乐失败", exc_info=True)

    def _after_settings(self):
        """设置改了以后的副作用（与 settings_save 同一份）：关掉赛后小窗开关 → 正开着的小窗马上关。"""
        try:
            if self.overlay.in_game and not self.cfg.general.get("overlay", True):
                self.overlay.hide()
        except Exception:
            log.debug("更新赛后小窗失败", exc_info=True)
        bm = getattr(self, "bets_mini", None)
        if bm is not None:
            try:
                bm.recheck()                     # 关掉押注小窗 / 押注 → 立即收起；选人中打开 → 马上复查
            except Exception:
                log.debug("更新押注小窗失败", exc_info=True)

    def _save_settings(self, general: dict | None, moments: dict | None) -> dict:
        """settings_save / settings_patch 共用：落盘 → 副作用（小窗、换播放器）→ 新的 SET。"""
        old_player = players.current(self.cfg.general)
        config_mod.save_settings(self.cfg, general, moments)
        self._after_settings()
        if general and "onboard_v" in general:          # 走完新手教程（含「再看一遍」走完；向导走 settings_save）→ 新锐
            if self.coinhub.free_titles():
                self.coinhub.settle()                     # 称号数类 META（名人堂全集等）马上结算
        new_player = players.current(self.cfg.general)
        if new_player != old_player:
            self._set_backend_player(new_player)
            self._activate_library()
            log.info("播放器改为 %s（换用它自己的歌曲库）", new_player)
        return self._settings_json()

    def _settings_patch(self, path: str, value) -> dict:
        """2.2 flow：path = "general.<键>"（或直接 "<键>"）/ "moments.<场景>.<键>"；只认设置页能改的键，别的 → bad_path。
        2.2 fix（QA-1 H4）：值的类型不对（数字键给了 "abc"、列表键给了字符串……）→ ApiError("bad_value", key=…)，不落盘。"""
        parts = str(path or "").split(".")
        if parts[0] == "general" and len(parts) == 2:
            parts = parts[1:]
        if len(parts) == 1 and parts[0] in config_mod.SETTINGS_GENERAL_KEYS:
            return self._save_settings({parts[0]: _check_value(parts[0], value, config_mod.DEFAULT_GENERAL.get(parts[0]))}, None)
        if (len(parts) == 3 and parts[0] == "moments" and parts[1] in self.cfg.moments
                and parts[2] in config_mod.SETTINGS_MOMENT_KEYS):
            return self._save_settings(None, {parts[1]: {parts[2]: _check_value(parts[2], value, config_mod.DEFAULT_MOMENT.get(parts[2]))}})
        raise ApiError("bad_path")

    def _music_volume_live(self, value, key: str = "music_volume") -> float:
        """R-007 B1（DESIGN-V4 §4）：配乐音量的实时接口。值夹到 0–1，写进内存里的 general.music_volume（audio.py 每轮循环都读它），
        不落盘（拖动时每秒十几次，落盘交给松手后的 settings_patch）。不是有限的数字（含 True / False、"inf"、NaN）→ ApiError("bad_value")。
        review S-4：值同时记进 cfg.live_music_volume——拖动中别的设置落盘、apply_settings 从盘上重读时不会把音量拉回旧值；
        关窗口时（_pull_ui_pending）界面没交出来的话由后端补一次落盘。"""
        if isinstance(value, bool):
            raise ApiError("bad_value", key=key)
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise ApiError("bad_value", key=key)
        if not math.isfinite(v):            # NaN / ±inf
            raise ApiError("bad_value", key=key)
        v = round(max(0.0, min(1.0, v)), 3)
        if key == "music_volume_ext":           # 2.4.1：外接播放器时播放条调的是它（audio.py 下一轮循环就把增益设下去）
            self.cfg.live_music_volume_ext = v
            self.cfg.general["music_volume_ext"] = v
            return v
        self.cfg.live_music_volume = v
        self.cfg.general["music_volume"] = v
        return v

    def _pull_ui_pending(self, timeout: float = 1.0) -> int:
        """2.2 fix（REVIEW-1 S2 / QA-1 #4）：关窗口 / 退出前，把设置页自动保存还没发出去的改动（600ms 防抖内）从界面取过来直接写。
        evaluate_js 放在单独的线程里、最多等 timeout 秒：有的平台 closing 回调占着界面线程，取不到就算了（界面自己还有 pagehide 兜底）。"""
        w = getattr(self, "window", None)
        if w is None or not getattr(self, "window_ok", False):
            return self._flush_live_volume()
        box: dict = {}

        def run():
            try:
                box["v"] = w.evaluate_js("window.FLOW && FLOW.takePending ? JSON.stringify(FLOW.takePending()) : '[]'")
            except Exception:
                log.debug("取界面未保存的设置失败", exc_info=True)
        th = threading.Thread(target=run, daemon=True, name="ui-pending")
        th.start()
        th.join(timeout)
        n = self._apply_ui_pending(box.get("v"))
        return n + self._flush_live_volume()

    def _flush_live_volume(self) -> int:
        """R-007 B1（review S-4）：播放条的实时音量还没落盘（界面没来得及交出来，或 evaluate_js 取不到）→ 补写一次。返回写了几条。"""
        n = 0
        for attr, key in (("live_music_volume", "music_volume"), ("live_music_volume_ext", "music_volume_ext")):
            v = getattr(self.cfg, attr, None)
            if v is None:
                continue
            try:
                self._settings_patch("general." + key, v)
                n += 1
            except Exception:
                log.debug("实时音量 %s 写不进去", key, exc_info=True)
        return n

    def _apply_ui_pending(self, raw) -> int:
        """[[path, value], …]（JSON 字符串或列表）→ 逐条 settings_patch。坏的条目跳过。返回写了几条。"""
        try:
            items = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            return 0
        n = 0
        for it in items if isinstance(items, list) else []:
            if isinstance(it, (list, tuple)) and len(it) == 2 and isinstance(it[0], str):
                try:
                    self._settings_patch(it[0], it[1])
                    n += 1
                except Exception:
                    log.debug("界面未保存的设置写不进去：%s", it[0], exc_info=True)
        return n

    def _pl_name(self, sid: str, base=None) -> str:
        """歌单建议名（2.2 fix S9 / QA-1 #3）：界面按自己的语言算好的 base（plx_auto）优先；没有 → 中文界面"<场景名>歌单"，
        其他语言 "<英文场景名> mix"（moments 的 name 是中文）。重名加序号。"""
        base = " ".join(str(base or "").split())[:60]
        if not base:
            if str(self.cfg.general.get("language") or "zh") == "zh":
                base = self.cfg.moments[sid].name + "歌单"
            else:
                base = SCENE_NAMES_EN.get(sid, sid) + " mix"
        return self.lib.unique_name(base)

    def _scene_set(self, sid: str, kind: str, ref: str) -> dict:
        lib, mom = self.lib, self.cfg.moments
        lib.set_scene(sid, kind, ref)
        if self.engine.current_id == sid:
            # 正在放（或试听）这个场景：马上换成新选的音乐
            self.engine.play(mom[sid], force=True)
        k, label = lib.scene_label(sid)
        log.info("【%s】换成%s「%s」", mom[sid].name, "歌单" if k == "playlist" else "", label)
        return self._moment_json(mom[sid])

    # ---------- 2.2 fix R2-S4：等管理员授权的待办（verifier 只在本机这个小文件里，不写日志）----------
    def _off_pending_path(self) -> str:
        return os.path.join(config_mod.app_dir(), OFFICIAL_PENDING_FILE)

    def _off_pending(self) -> dict | None:
        """→ {"verifier", "t0"（秒）, "code"} | None（没有 / 过期 / 读不懂；过期的顺手删掉）。code 非空 = 等 /连接软件。"""
        from . import discord_bot
        path = self._off_pending_path()
        try:
            with open(path, encoding="utf-8") as f:
                p = json.load(f)
        except (OSError, ValueError):
            return None
        ok = (isinstance(p, dict) and discord_bot.VERIFIER_RE.match(str(p.get("verifier") or ""))
              and isinstance(p.get("t0"), (int, float)) and 0 <= time.time() - p["t0"] < OFFICIAL_PENDING_S)
        if not ok:
            self._off_pending_set(None)
            return None
        code = str(p.get("code") or "")
        return {"verifier": str(p["verifier"]), "t0": float(p["t0"]), "code": code if discord_bot.STATE_RE.match(code) else ""}

    def _off_pending_set(self, verifier: str | None, code: str = "") -> None:
        from . import atomic
        path = self._off_pending_path()
        if not verifier:
            try:
                os.remove(path)
            except OSError:
                pass
            return
        if not atomic.write_text(path, json.dumps({"verifier": verifier, "t0": time.time(), **({"code": code} if code else {})})):
            log.warning("等管理员授权的待办没存上（重启后需要重新发链接）")

    # ---------- 2.2 flow：一步连接（Discord）/ 剪贴板识别 ----------
    def _flow_api(self, name: str, a: dict):
        from . import discord_bot
        g = self.cfg.general
        relay = config_mod.relay_url(g)
        # 官方机器人只在官方中转：组排用自己的中转时，授权 / 轮询 / 频道列表仍找官方中转（没有官方中转 → relay_url）
        off_relay = config_mod.discord_relay({**g, "discord_mode": "official"})
        if name == "discord_setup":         # 自带机器人：token → 中转查应用、设交互端点、列服务器 / 频道（原样返回）
            out = discord_bot.setup(relay, str(a.get("token") or g.get("discord_bot_token") or ""))
            if out.get("ok") and discord_bot.SNOWFLAKE_RE.match(str(out.get("app_id") or "")):
                # 顺手记下应用 id（邀请链接 / 语音"从 Discord 读取"用；不再让用户填）
                config_mod.save_settings(self.cfg, {"discord_app_id": str(out["app_id"])}, None)
            return out
        if name in ("discord_official_start", "discord_official_link", "discord_official_code"):
            # 官方机器人（2.2 fix B1，PKCE 式）：本机生成 verifier，链接里只放 state = sha256(verifier) 前 32 hex；
            # 轮询必须带 verifier（只在这台电脑上），看到链接的旁人拿不到 key。
            # start = 用系统浏览器打开授权页（自己是管理员）；link = 只给链接（"发给管理员"，界面复制成一段话）。
            import webbrowser
            if not off_relay.startswith("https://"):
                return {"ok": False, "error": "no_relay"}
            if name == "discord_official_code":
                # 2026-12-22（George：复制连接码有时报错）：连接码本机生成，/连接软件 走的是用户自己的 Discord 到中转，
                # 本机先 ping 中转不说明什么，国内网络一抖反而直接失败。这里不再预先 ping：马上出码，界面轮询时再看中转
                # （明确回"官方机器人没开"→ 轮询报错停下；一直连不上 → 界面 60 秒后提示检查网络）。
                verifier, state = discord_bot.new_verifier()
                self._off_pending_set(verifier, state)   # 连接码也记下：重启后还显示"等 /连接软件"
                return {"ok": True, "verifier": verifier, "code": state}
            st = discord_bot.relay_official_status(off_relay)
            if st == "unreachable":          # 2026-12-19：连不上中转（网络）≠ 官方机器人没开
                return {"ok": False, "error": "relay_unreachable"}
            if st != "ok":
                return {"ok": False, "error": "official_not_enabled"}
            verifier, state = discord_bot.new_verifier()
            url = f"{off_relay}/discord/official/start?state={state}"
            if name == "discord_official_start":
                webbrowser.open(url)
                return {"ok": True, "verifier": verifier}
            self._off_pending_set(verifier)     # R2-S4：管理员可能一小时后才点：重启软件也接着等
            return {"ok": True, "verifier": verifier, "url": url}
        if name == "discord_official_pending":
            p = self._off_pending()
            return {"ok": True, "pending": bool(p), **({"verifier": p["verifier"], "t0": int(p["t0"] * 1000), "code": p["code"]} if p else {})}
        if name == "discord_official_pending_drop":
            self._off_pending_set(None)
            return {"ok": True}
        if name == "discord_official_poll":
            verifier = str(a.get("verifier") or "").strip().lower()
            out = discord_bot.official_poll(off_relay, verifier)
            p = self._off_pending()
            if p and p["verifier"] == verifier and (out.get("ok") or out.get("error") in OFFICIAL_POLL_FATAL):
                self._off_pending_set(None)     # 拿到 key 了 / 这个待办再等也没用 → 清掉
            if out.get("ok") is False and out.get("error") in OFFICIAL_POLL_FATAL:
                out["fatal"] = True
            if out.get("ok") and discord_bot.LINK_RE.match(str(out.get("key") or "")):
                # key 只给这一次：马上存下（之后发战报 / 换频道都用它）。频道由界面选（优先系统频道）
                config_mod.save_settings(self.cfg, {"discord_link_key": out["key"],
                                                    "discord_official_guild_name": str(out.get("guild_name") or ""),
                                                    "discord_official_guild_id": str(out.get("guild_id") or ""),
                                                    "discord_official_channel_id": "", "discord_official_channel_name": ""}, None)
                log.info("官方机器人已连接到服务器")
            return out
        if name == "discord_official_channels":
            out = discord_bot.official_channels(off_relay, str(g.get("discord_link_key") or ""))
            # 2026-12-19：连不上官方中转 = 用户这边的网络，界面说"连不上 Seamstress 服务器"（network 留给 Webhook / 自建中转的文案）
            return dict(out, error="relay_unreachable") if out.get("error") == "network" else out
        if name == "discord_official_unlink":
            # 2.2 fix（REVIEW-1 建议 4）："换服务器"：先请中转吊销旧 key（连不上也照样在本机清掉），再清本机的 key / 官方频道
            key = str(g.get("discord_link_key") or "")
            out = discord_bot.official_unlink(off_relay, key) if key else {"ok": True}
            config_mod.save_settings(self.cfg, {"discord_link_key": "", "discord_official_channel_id": "",
                                                "discord_official_channel_name": "", "discord_official_guild_name": "",
                                                "discord_official_guild_id": ""}, None)
            return {"ok": True, "revoked": bool(out.get("ok"))}
        if name == "clip_peek":             # 窗口拿到焦点时：剪贴板里是不是设置要填的东西（同一个值只报一次）
            if getattr(self, "_clip", None) is None:
                from .clipboard import Peeker
                self._clip = Peeker()
            mine = [relay, g.get("party_relay"), g.get("discord_bot_token")] + [h.get("url") for h in postgame_mod.hooks(g)]
            return self._clip.peek(ignore=mine)
        raise KeyError(name)

    def _preset_api(self, name: str, a: dict):
        try:
            out = presets_mod.api(self.presets, self.cfg, self.lib, self._lib_for, name, a)
        except presets_mod.PresetError as e:
            raise ApiError(e.code, **e.extra) from None
        if name in ("preset_apply", "preset_undo"):
            self._after_settings()
            self._replay_current()
        return out

    @property
    def lib(self) -> library_mod.Library:
        """当前播放器的歌曲库（网易云、Spotify、Apple Music… 各自独立）。"""
        pid = players.current(self.cfg.general)
        if pid not in self.libs:
            self.libs[pid] = library_mod.Library(pid)
        return self.libs[pid]

    def _activate_library(self):
        lib = self.lib
        self.engine.library = lib
        if getattr(self, "party", None) is not None:
            self.party.lib = lib

    def _setup_logging(self):
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        self.logs.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        root.addHandler(self.logs)
        path = os.path.join(config_mod.app_dir(), "seamstress.log")
        try:
            fh = logging.FileHandler(path, encoding="utf-8")
        except OSError:
            alt = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")
            os.makedirs(alt, exist_ok=True)
            path = os.path.join(alt, "seamstress.log")
            fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
        fh.setLevel(logging.INFO)
        root.addHandler(fh)
        self.log_path = path
        log.info("===== Seamstress %s 启动（%s，%s）=====", APP_VERSION, sys.platform, sys.executable)
        log.info("日志文件：%s", path)

    # ---------- 界面调用的接口 ----------
    def _precheck(self, sid: str):
        """刚加进来的网易云歌：先在后台下载，顺便知道它能不能后台播放（会员 / 版权）。"""
        st = self.engine.stream
        if st is not None and str(sid).isdigit() and self.cfg.general.get("netease_bg", False):
            try:
                st.request(str(sid))
            except Exception:
                log.debug("预下载失败", exc_info=True)

    def _moment_json(self, m) -> dict:
        path = self.engine._music_path(m)
        local = bool(path and os.path.isdir(path) and any(
            os.path.splitext(f)[1].lower() in (".mp3", ".ogg", ".wav", ".flac") for f in os.listdir(path)))
        kind, label = self.lib.scene_label(m.id)
        sc = self.lib.scenes.get(m.id) or {}
        return {"id": m.id, "enabled": m.enabled, "local": local, "phase": m.phase,
                "type": kind, "ref": sc.get("ref", "") if kind else "", "label": label,
                "count": len(self.lib.scene_tracks(m.id)) if kind == "playlist" else 0,
                "tarot": self.lib.tarot_card(m.id)}

    def _set_backend_player(self, pid: str):
        b = self.engine.backend
        b.player = players.PLAYERS[pid]["mac"] if sys.platform == "darwin" else players.PLAYERS[pid]["win"].lower()

    def _settings_json(self) -> dict:
        g = self.cfg.general
        keys = config_mod.SETTINGS_GENERAL_KEYS
        gen = {k: g.get(k) for k in keys}
        gen["discord_hooks"] = postgame_mod.hooks(g)      # 旧版单个 Webhook 也算进来
        gen["discord_webhook"] = ""
        gen["relay_mode"] = config_mod.relay_mode_of(g)  # 2.2 flow：没选过的也给生效值（official / custom）
        return {"general": gen,
                "sys_lang": _sys_lang() if not g.get("language") else "",   # 基线 bug #2：新装时界面按系统语言选（WKWebView 的 navigator.languages 跟着 app 本地化走，不可靠）
                "official_relay": config_mod.official_relay(),   # 2.2 flow：官方中转地址；"" = 没有（界面退回自部署 / 官方机器人"即将推出"）
                "moments": {mid: {"enabled": m.enabled, "team": m.team, "game_volume": m.game_volume,
                                  "cooldown": m.cooldown, "phase": m.phase}
                            for mid, m in self.cfg.moments.items()},
                "groups": [{"group": gname, "ids": ids} for gname, ids in GROUPS],
                "hideable": list(config_mod.HIDEABLE_MOMENTS),
                "players": [{"id": k, "pick": sources.caps(k)["specific"]} for k in players.PLAYERS],
                "platform": sys.platform, "version": APP_VERSION, "config_path": self.cfg.path,
                "caps": {pid: sources.caps(pid) for pid in players.PLAYERS}}

    # ---------- 同步歌单（后台进行，同一时间只允许一个） ----------
    def _start_sync(self, label: str, fn):
        with self.sync_lock:
            if self.sync["active"]:
                raise RuntimeError("sync_busy")
            self.sync = {"active": True, "seq": self.sync["seq"] + 1, "name": label, "done": 0, "total": 0,
                         "error": "", "result": None}
            seq = self.sync["seq"]

        def progress(done, total):
            self.sync.update(done=int(done), total=int(total))

        def run():
            try:
                self.sync["result"] = fn(progress)
            except Exception as e:
                log.info("同步失败（%s）：%s", label, e)
                self.sync["error"] = str(e)
            finally:
                self.sync["active"] = False
        threading.Thread(target=run, daemon=True, name="sync").start()
        return {"started": True, "seq": seq}

    def _sync_playlist_job(self, nid: str, name: str, scene: str = "", source: str = "netease", kind: str = "playlist"):
        lib = self.lib

        def job(progress):
            nm = name
            if not nm and source == "netease":
                nm = netease.lookup_name("playlist", nid)
            elif not nm and source == "spotify":
                nm = sources.spotify_fetch(kind, nid)[0]
            p = lib.add_synced(nid, nm, progress, source=source, source_kind=kind)
            if scene and scene in self.cfg.moments:
                lib.set_scene(scene, "playlist", p["id"])
            return {"type": "playlist", "name": p["name"], "count": len(p["songs"]), "scene": scene}
        return self._start_sync(name or nid, job)

    relay_job: dict = {"active": False, "step": "", "error": "", "detail": "", "url": ""}

    def _relay_deploy(self, token: str):
        from . import relay_deploy
        if self.relay_job.get("active"):
            return {"started": False}
        self.relay_job = {"active": True, "step": "account", "error": "", "detail": "", "url": ""}

        def run():
            try:
                url = relay_deploy.deploy(token, progress=lambda k: self.relay_job.update(step=k))
                # 2.2 flow：部署了自己的中转 = 改用它（relay_mode = custom）
                config_mod.save_settings(self.cfg, {"party_relay": url, "relay_mode": "custom", "party_sync": True}, None)
                self.relay_job.update(url=url, step="done")
            except relay_deploy.DeployError as e:
                log.info("部署中转失败：%s", e)
                self.relay_job.update(error=e.code, detail=e.detail)
            except Exception as e:
                log.exception("部署中转出错")
                self.relay_job.update(error="api", detail=str(e)[:200])
            finally:
                self.relay_job["active"] = False
        threading.Thread(target=run, daemon=True, name="relay-deploy").start()
        return {"started": True}

    def api(self, name: str, a: dict):
        mom = self.cfg.moments
        lib = self.lib
        if name == "state":
            cur_pb = self.engine.current
            cur = self.engine.current_id
            seq, lines = self.logs.since(int(a.get("since", 0)))
            info = self.engine.tracker._cache or {}
            w = self.engine.waiting
            upd = self.update_info
            prog = getattr(self.engine, "progress", None)
            pos, dur = prog() if cur and prog else (0.0, 0.0)
            return {**self.status, "playing": cur, "paused": self.engine.paused,
                    "pos": round(pos, 2), "dur": round(dur, 2),            # 2.2 配乐屏缝线进度（秒；dur = 0 → 不知道时长）
                    "track": (cur_pb.label if cur_pb and not cur_pb.stopping else "") if cur else "",
                    "song": (getattr(cur_pb, "song", None) or "") if cur and cur_pb and not cur_pb.stopping else "",   # 2.4.1 播放列表高亮哪一行
                    "remote": bool(cur and cur_pb and getattr(cur_pb, "remote", False)),   # 2.4.1 播放列表：跟着队友放时不能点歌
                    "external": bool(cur and cur_pb and getattr(cur_pb, "external", False)),   # R-007 B1：外接播放器时播放条音量禁用
                    "level": round(self.engine.level, 3) if cur else 0,
                    "bpm": round(60 / info["period"]) if info.get("period") and info.get("confidence", 0) >= 1.6 else 0,
                    "waiting": w[0].id if w else "",
                    "update": upd if upd.get("newer") and not self._update_busy() else None,   # R-001：对局中不提示
                    "update_hold": upd if upd.get("newer") and self._update_busy() else None,   # 对局中：只给设置页那一行（置灰 + 原因）
                    "install": self.installer.state,
                    "just_updated": getattr(self, "just_updated", None),
                    "sync": self.sync,
                    "party": self.party.state(), "party_rev": getattr(self.party, "party_rev", 0),
                    "report_fail": getattr(getattr(self, "postgame", None), "report_fail", None),     # 2.2 fix R2-S1：赛后战报没发出去
                    "bets_mini_note": getattr(getattr(self, "bets_mini", None), "note", None),     # D1：押注小窗收起时有注没发出（主窗口提示）
                    "seq": seq, "logs": lines, **self.coinhub.state_view(a.get("cseq")),
                    **self._debrief_state()}
        if name == "relay_open":
            import webbrowser
            from . import relay_deploy
            page = {"signup": relay_deploy.SIGNUP_PAGE, "token": relay_deploy.TOKEN_PAGE}.get(a.get("page"))
            if page:
                webbrowser.open(page)
            return bool(page)
        if name == "relay_deploy":
            return self._relay_deploy(str(a.get("token") or ""))
        if name == "relay_state":
            job = dict(self.relay_job)
            if job.get("error"):                # 2.2 flow：错误码 → 一句人话（界面直接显示）
                from . import relay_deploy
                job["message"] = relay_deploy.explain(job["error"], job.get("detail", ""), self.cfg.general.get("language") or "zh")
                job["reason"] = relay_deploy.reason(job["error"], job.get("detail", ""))   # 2.2 fix S6：界面按它换主按钮
            return job
        if name == "fame_cloud_view":        # 2.5.0 离线称号：设置页的开关状态 / 被占用时的诊断码
            tc = getattr(self, "titles", None)
            if tc is None:
                return {"enabled": False, "status": "off", "code": ""}
            tc.poke()                         # 设置页打开 / 刚切开关：尽快同步一次（被占用后作者锁回给本人，不用等 6 小时；最快 1 分钟一次）
            return tc.view()
        if name == "relay_check":
            from . import relay_deploy
            return relay_deploy.check(str(a.get("url") or config_mod.relay_url(self.cfg.general)))
        if name == "relay_proto":           # P6：0 连不上 / 1 旧中转（需要重新部署）/ 2 新中转
            from . import relay_deploy
            return {"proto": relay_deploy.proto(str(a.get("url") or config_mod.relay_url(self.cfg.general)))}
        if name in FLOW_APIS:               # 2.2 flow：一步连接 / 剪贴板识别
            return self._flow_api(name, a)
        if name == "hall_of_fame":
            return self.postgame.hof.to_json()
        if name in ACH_APIS:
            return ach_api(self.postgame.hof, name, a)
        if name == "fame_report_preview":      # 称号详情页「试穿 · 赛后战报」：和真实发送同一条出图路（fame_preview.py）
            from . import fame_catalog as FC, fame_preview
            tid = str(a.get("id") or "")
            if FC.get(tid) is None:
                raise ApiError("unknown")
            lay = "tall" if str(self.cfg.general.get("discord_card_layout") or "wide") == "tall" else "wide"
            return fame_preview.preview(tid, a.get("mvp", True) is not False, "zh" if a.get("lang") == "zh" else "en", lay)
        if name in COIN_APIS or name in FAME_APIS:
            return self.coinhub.api(name, a)
        if name in PARTY_APIS:
            return party_api(self.party, self.coinhub, name, a)
        if name in BETS_MINI_APIS:          # R-007 PR D1：押注小窗。和 PARTY_APIS 同一个分发、同一个 do_POST 本机来源校验
            return bets_mini_api(self.bets_mini, name, a, self._show_party)
        if name in DEBRIEF_APIS:
            return debrief_api(self.debrief, name, a)
        if name == "hof_game":
            return self.postgame.hof.game(a.get("id"))
        if name == "discord_test":
            h = postgame_mod.target_hook(self.cfg.general)
            ok, err = self.postgame.send_test(str(a.get("url") or (h or {}).get("url") or ""))
            return {"ok": ok, "error": err}
        if name == "discord_bot_test":       # WS3：机器人模式测试发送（用设置页里还没保存的值）
            ok, err = self.postgame.send_bot_test(a)
            return {"ok": ok, "error": err}
        if name == "discord_bot_links":      # WS3：邀请链接 / 交互端点地址（设置页复制用）
            from . import discord_bot
            from .voice import INVITE_PERMS as VOICE_INVITE_PERMS
            return {"invite": discord_bot.invite_url(str(a.get("app_id") or "")),
                    "invite_voice": discord_bot.invite_url(str(a.get("app_id") or ""), VOICE_INVITE_PERMS),
                    "endpoint": discord_bot.endpoint_url(str(a.get("relay") or config_mod.relay_url(self.cfg.general))),
                    "perms": discord_bot.INVITE_PERMS}
        if name in AI_COMMENTS_APIS:         # 设置 › Discord › 短评由 AI 来写：上一局结果 / 试写一次
            return ai_comments_api(self.postgame, getattr(self, "cfg", None), name, a)
        if name in VOICE_APIS:               # R212：设置 › 战报 › 语音播报
            return voice_api(getattr(self, "voice", None), self.postgame, name, a)
        if name == "discord_bot_open":
            import webbrowser
            webbrowser.open("https://discord.com/developers/applications")
            return True
        if name == "overlay_report":         # 赛后小窗页面：full=True 带图（加载时一次），否则每秒取倒计时 / 退场状态
            return self.overlay.state(bool(a.get("full")), bool(a.get("hover")))
        if name == "overlay_hold":           # 鼠标停在小窗上 → 暂停计时
            self.overlay.hold(bool(a.get("on")))
            return True
        if name == "overlay_close":          # 点 ×
            self.overlay.close("user")
            return True
        if name == "overlay_preview":
            return self.overlay.preview()
        if name == "overlay_resize":         # 小窗四边四角拖动缩放：begin（edge + 页面可见区）/ move（dx, dy，屏幕 CSS px）/ end
            ph = a.get("phase")
            if ph == "begin":
                return self.overlay.resize_begin(str(a.get("edge") or ""), a.get("vw"), a.get("vh"))
            if ph == "move":
                return self.overlay.resize_move(a.get("dx"), a.get("dy"), a.get("seq"))
            return self.overlay.resize_end(a.get("seq")) is not None
        if name == "overlay_edge":           # 指针进 / 出缩放热区（Mac：暂时关掉按住拖窗口）
            self.overlay.edge_hover(bool(a.get("on")))
            return True
        if name == "score_data_clear":       # R211：设置 › 战报 ›"清除积累数据"（本机评分校准数据 + OP.GG 缓存）
            adj = getattr(self.postgame, "adjuster", None)
            if adj is None:
                return {"ok": False}
            if not adj.clear():               # 写盘失败：别告诉用户"已清除"
                log.warning("清除本机评分校准数据 / OP.GG 缓存时写盘失败")
                return {"ok": False}
            log.info("已清除本机评分校准数据和 OP.GG 缓存")
            return {"ok": True}
        if name == "discord_toggle":
            config_mod.save_settings(self.cfg, {"discord_report": bool(a.get("on"))}, None)
            return self._settings_json()
        if name == "discord_target":
            config_mod.save_settings(self.cfg, {"discord_target": str(a.get("name") or ""), "discord_report": True}, None)
            return self._settings_json()
        if name == "party_choose":
            self.party.choose(str(a.get("id") or ""))
            return True
        if name == "moments":
            gen = self.cfg.general
            if a.get("all"):              # 2.2 场景管理模式：连隐藏的场景一起给，每项带 shown / game_volume / team（不必再等 settings_get）
                return [{"group": g, "items": [{**self._moment_json(mom[i]), "shown": config_mod.moment_shown(gen, i),
                                                "game_volume": mom[i].game_volume, "team": mom[i].team} for i in ids]}
                        for g, ids in GROUPS]
            return [{"group": g, "items": [self._moment_json(mom[i]) for i in ids if config_mod.moment_shown(gen, i)]}
                    for g, ids in GROUPS]
        if name == "preview":             # 2.2 选歌面板：单击一行 = 试听这首（作为该场景放；只在网易云播放器下有效，见 AudioEngine.play_remote）
            self.director.preview(str(a.get("scene") or ""), str(a.get("ref") or ""), str(a.get("label") or ""))
            return True
        if name == "scene_queue":           # 2.4.1 播放器下方的播放列表
            scene = str(a.get("scene") or "")
            q = self.engine.scene_queue(scene) if scene in mom else {"songs": [], "current": "", "loop": False}
            kind, label = lib.scene_label(scene) if scene in mom else ("", "")
            return {**q, "kind": kind, "label": label}
        if name == "scene_jump":
            self.director.jump(str(a.get("scene") or ""), str(a.get("id") or ""))
            return True
        if name == "test":
            self.director.test(a["id"])
            return True
        if name == "pause":
            self.director.pause()
            return True
        if name == "resume":
            self.director.resume()
            return True
        if name == "stop":
            self.director.stop()
            return True
        # ---------- 歌曲库 / 歌单 ----------
        if name == "library":
            d = lib.to_json()
            st = self.engine.stream
            if st is not None and players.current(self.cfg.general) == "netease":
                d["nobg"] = {sid: why for sid, why in dict(st.failed).items() if sid in lib.songs}
            return d
        if name == "search":
            kind = a.get("kind", "song")
            pid = players.current(self.cfg.general)
            if pid == "applemusic":
                if kind == "playlist":
                    q = a.get("q", "").strip().lower()
                    return [p for p in sources.am_playlists() if q in p["name"].lower()]
                return sources.am_search(a.get("q", ""))
            if pid != "netease":
                return []
            return netease.search(a.get("q", ""), kind if kind in ("song", "playlist") else "song")
        if name == "add_link" and players.current(self.cfg.general) == "spotify":
            parsed = sources.spotify_parse(a.get("url", ""))
            if not parsed:
                raise ValueError("bad_link")
            kind, sid = parsed
            if kind == "track":
                nm, tracks = sources.spotify_fetch("track", sid)
                _, title, artist, dur = tracks[0]
                s = lib.add_song("sp:" + sid, title or nm, artist, dur)
                log.info("Spotify 歌曲库：加入「%s」", s["name"])
                return {"type": "song", "item": s}
            return {"type": "playlist", "job": self._sync_playlist_job(sid, "", a.get("scene", ""), "spotify", kind)}
        if name == "add_link" and players.current(self.cfg.general) != "netease":
            raise ValueError("bad_link")
        if name == "add_link":
            parsed = netease.parse_link(a.get("url", ""))
            if not parsed or parsed[0] == "album":
                raise ValueError("bad_link")
            kind, nid = parsed
            if kind == "song":
                info = netease.songs_info([nid]).get(nid) or (netease.lookup_name("song", nid), "", 0)
                s = lib.add_song(nid, *info)
                log.info("歌曲库：加入「%s」", s["name"])
                self._precheck(nid)
                return {"type": "song", "item": s}
            return {"type": "playlist", "job": self._sync_playlist_job(nid, "", a.get("scene", ""))}
        if name == "lib_add_song":
            s = lib.add_song(str(a["id"]), a.get("name", ""), a.get("artist", ""), int(a.get("dur") or 0))
            log.info("歌曲库：加入「%s」", s["name"])
            self._precheck(s["id"])
            return s
        if name == "lib_remove_song":
            for sid in a.get("ids") or [a.get("id")]:
                if sid:
                    lib.remove_song(str(sid))
            return True
        if name == "lib_set_kind":
            lib.set_kind(str(a["id"]), a.get("kind", "bgm"))
            return lib.songs.get(str(a["id"]))
        if name == "pl_create":
            # 2.2 flow：scene = 建好直接套用到这个场景（同 scene_set）；items = 歌单托盘里的歌（不在库里的先加进库）
            scene = str(a.get("scene") or "")
            if scene and scene not in mom:
                raise KeyError(scene)
            ids = [str(x) for x in a.get("songs") or []]
            ids += [x for x in lib.add_items(a.get("items")) if x not in ids]
            pname = a.get("name", "") or (self._pl_name(scene, a.get("base")) if scene else "")
            p = lib.create_playlist(pname, ids)
            log.info("新建歌单「%s」（%d 首）", p["name"], len(p["songs"]))
            if scene:
                return {**p, "scene": self._scene_set(scene, "playlist", p["id"])}
            return p
        if name == "pl_update":
            songs = a.get("songs")
            lib.update_playlist(a["id"], a.get("name"), [str(x) for x in songs] if songs is not None else None)
            return lib.playlists[a["id"]]
        if name == "pl_add":
            p = lib.playlists[a["id"]]
            if p["kind"] != "custom":
                raise ValueError("not_custom")
            new = [str(x) for x in a.get("songs") or []] + lib.add_items(a.get("items"))     # 2.2 flow：items
            lib.update_playlist(a["id"], None, p["songs"] + [x for i, x in enumerate(new) if x not in p["songs"] and x not in new[:i]])
            return lib.playlists[a["id"]]
        if name == "pl_suggest_name":       # 2.2 flow："<场景名>歌单"，重名加序号（2.2 fix S9：按界面语言；界面可传 base）
            sid = str(a.get("scene") or "")
            if sid not in mom:
                raise KeyError(sid)
            return {"name": self._pl_name(sid, a.get("base"))}
        if name == "pl_delete":
            lib.delete_playlist(a["id"])
            return True
        if name == "pl_refresh":
            pid = a["id"]
            pname = lib.playlists[pid]["name"]
            return self._start_sync(pname, lambda prog: {"type": "playlist", "name": pname,
                                                         "count": lib.refresh(pid, prog)})
        if name == "pl_sync" and players.current(self.cfg.general) == "applemusic":
            return self._sync_playlist_job(str(a.get("id") or ""), a.get("name") or "", a.get("scene", ""), "applemusic")
        if name == "pl_sync" and players.current(self.cfg.general) == "spotify":
            parsed = sources.spotify_parse(a.get("url") or a.get("id") or "")
            if not parsed or parsed[0] == "track":
                raise ValueError("bad_link")
            return self._sync_playlist_job(parsed[1], a.get("name") or "", a.get("scene", ""), "spotify", parsed[0])
        if name == "pl_sync":
            nid = str(a.get("id") or "")
            if not nid.isdigit():
                parsed = netease.parse_link(a.get("url") or nid)
                if not parsed or parsed[0] != "playlist":
                    raise ValueError("bad_link")
                nid = parsed[1]
            return self._sync_playlist_job(nid, a.get("name") or "", a.get("scene", ""))
        if name == "scene_set":
            sid = a["scene"]
            if sid not in mom:
                raise KeyError(sid)
            return self._scene_set(sid, a.get("type", ""), str(a.get("ref", "")))
        # ---------- 每日塔罗 ----------
        if name == "tarot":
            return lib.tarot_json()
        if name == "tarot_bind":
            lib.tarot_bind(str(a.get("playlist") or ""))
            t = lib.tarot_json()
            log.info("🔮 专属歌单：%s（今天抽了 %d 张牌）", t["playlist_name"] or "无", len(t["cards"]))
            return t
        if name == "tarot_assign":
            sid = a["scene"]
            if sid not in mom:
                raise KeyError(sid)
            card = a.get("card")
            lib.tarot_assign(sid, None if card is None else int(card))
            if self.engine.current_id == sid:
                self.engine.play(mom[sid], force=True)
            return lib.tarot_json()
        if name in ("tarot_deal", "tarot_clear"):
            if name == "tarot_deal":
                scenes = [str(x) for x in (a.get("scenes") or []) if str(x) in mom]
                changed = lib.tarot_deal(scenes)
                log.info("🔮 一键分配：%d 个场景分到了牌", len(changed))
                if changed:
                    assign = lib.tarot_json().get("assign") or {}
                    try:
                        self.coinhub.tarot([assign[sc] for sc in changed if sc in assign])
                    except Exception:
                        log.warning("塔罗发牌的 SS币出错", exc_info=True)
            else:
                changed = lib.tarot_clear()
                log.info("🔮 卸下了全部塔罗牌")
            cur = self.engine.current_id
            if cur in changed and cur in mom:
                self.engine.play(mom[cur], force=True)
            t = lib.tarot_json()
            t["changed"] = len(changed)
            return t
        if name == "reset":                 # A.4 #17：出厂恢复前自动快照，返回 undo（preset_undo 可撤销）
            token = self.presets.before_reset(self.cfg, lib)
            lib.reset_presets()
            self._replay_current()
            log.info("已恢复全部赛事预设")
            return {"undo": token}
        if name in presets_mod.PRESET_APIS:   # A.4 #16（H.1）
            return self._preset_api(name, a)
        # ---------- 设置 ----------
        if name == "settings_get":
            return self._settings_json()
        if name == "settings_save":
            return self._save_settings(a.get("general"), a.get("moments"))
        if name == "settings_patch":        # 2.2 flow：设置页自动保存，一次只改一个键
            return self._settings_patch(str(a.get("path") or ""), a.get("value"))
        if name == "music_volume_live":     # R-007 B1：播放条音量拖动中（≤ 每 60ms 一次）只改内存，内置播放器下一轮循环就用上；松手后界面再 settings_patch 落盘
            key = str(a.get("key") or "music_volume")
            if key not in ("music_volume", "music_volume_ext"):
                raise ApiError("bad_value", key="key")
            return self._music_volume_live(a.get("value"), key)
        if name == "player_test":
            pid = a.get("player", "netease")
            if pid not in players.PLAYERS:
                raise KeyError(pid)
            self._set_backend_player(pid)
            r = players.test(pid, self.engine.backend)
            self._set_backend_player(players.current(self.cfg.general))
            return r
        if name == "player_stop":
            pid = a.get("player", "netease")
            if pid not in players.PLAYERS:
                raise KeyError(pid)
            self._set_backend_player(pid)
            players.stop_test(pid, self.engine.backend)
            self._set_backend_player(players.current(self.cfg.general))
            return True
        # ---------- 更新 ----------
        if name == "update_check":
            info = updater.check(APP_VERSION)
            if not info.get("error") or not self.update_info.get("newer"):
                self.update_info = info
            return {**info, "hold": bool(info.get("newer")) and self._update_busy()}
        if name == "update_install":
            info = self.update_info if self.update_info.get("newer") else updater.check(APP_VERSION)
            if not info.get("newer"):
                return {"started": False}
            if self._update_busy():                       # 对局中不允许点更新（会断歌）
                return {"started": False, "reason": "in_game"}
            if not info.get("asset") or not info.get("sha256"):   # 2.3.1：没有可校验的安装包 → 手动下载（不打开国内常打不开的 GitHub）
                import webbrowser
                webbrowser.open(updater.manual_url(info, self.cfg.general.get("language") or "zh"))
                return {"started": False, "opened": True}

            def _ready():
                log.info("正在安装新版本，Seamstress 先退出，装完会自动重新打开")
                try:
                    with open(os.path.join(config_mod.app_dir(), updater.PENDING), "w", encoding="utf-8") as f:
                        json.dump({"from": APP_VERSION, "to": info.get("latest", "")}, f)
                except Exception:
                    log.debug("写更新标记失败", exc_info=True)
                threading.Timer(0.3, lambda: self.api("quit", {})).start()
            latest = str(info.get("latest") or "")
            self.installer.start(info["asset"], info.get("asset_name", ""), _ready,
                                 can_apply=lambda: not self._update_busy(), stop=self.quit_event,
                                 expect_size=int(info.get("size") or 0), sha256=info["sha256"],
                                 fallback=lambda: updater.relay_asset(latest))   # GitHub 下载失败 → 官方中转（哈希用中转那次响应的）
            return {"started": True}
        if name == "update_seen":
            if getattr(self, "browser_mode", False) and not self.window_ok:
                self._fallback_seen = self.just_updated     # 兜底小窗看到的：它可能马上被关掉（见 _drop_fallback_window）
            self.just_updated = None
            return True
        if name == "update_manual":                       # 2.3.1：检查 / 更新失败时的"手动下载"（中转上的安装包或下载网站）
            import webbrowser
            webbrowser.open(updater.manual_url(self.update_info, self.cfg.general.get("language") or "zh"))
            return True
        if name == "open_release":
            import webbrowser
            webbrowser.open((self.update_info or {}).get("url") or updater.PAGE)
            return True
        # ---------- 其他 ----------
        if name == "open_music":
            pid = players.current(self.cfg.general)
            d = os.path.join(config_mod.app_dir(), "music", *([] if pid == "netease" else [pid]))
            os.makedirs(d, exist_ok=True)
            for m in self.cfg.moments.values():
                mp = self.engine._music_path(m)
                if mp and mp.startswith(d):
                    os.makedirs(mp, exist_ok=True)
            open_path(d)
            return True
        if name == "open_log":
            open_path(self.log_path)
            return True
        if name == "show":
            if self.quit_event.is_set():
                return False            # 正在退出：别再开窗口，让新启动的那个等锁放开后接手
            w = getattr(self, "window", None)
            if w and getattr(self, "window_ok", False):
                try:
                    w.restore()
                    w.show()
                    self._raise_window(w)
                    return True
                except Exception:
                    pass
            if not getattr(self, "browser_mode", False):
                return True             # 窗口还在启动中，马上就会出来：不要另开一个浏览器窗口
            # 没有可用的窗口：重新打开独立窗口
            proc = getattr(self, "app_proc", None)
            if proc is None or proc.poll() is not None:
                self.open_app_window()
            return True
        if name == "diag":
            from . import riot
            lines = [f"Seamstress {APP_VERSION}  ({sys.platform}, Python {sys.version.split()[0]})",
                     f"程序位置：{sys.executable}",
                     f"日志文件：{self.log_path}",
                     f"窗口：{'独立窗口' if self.window_ok else '浏览器/应用模式'}",
                     f"播放器：{players.current(self.cfg.general)}"]
            lines += riot.diagnose(self.cfg.general.get("league_path", ""))
            lines += list(postgame_mod.positions.probed.values())      # E.3 位置探针（只有键名与位置类值）
            from . import radar
            lines.append(radar.diag())                                   # F.1 v6：radar: ok | <错误>
            if sys.platform == "win32":
                try:
                    import winreg
                    winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "orpheus").Close()
                    lines.append("网易云 orpheus:// 链接：已注册")
                except Exception:
                    lines.append("网易云 orpheus:// 链接：未注册（可能未安装网易云音乐客户端）")
            for l in lines:
                log.info("[诊断] %s", l)
            return lines
        if name == "quit":
            if self.quit_event.is_set():
                return True             # 已经在退出了：别再关一次窗口
            self.quit_event.set()
            proc = getattr(self, "app_proc", None)
            if proc is not None and proc.poll() is None:
                threading.Timer(0.5, proc.terminate).start()
            self._close_minis()                 # R-007 D1 review B1：先关小窗（撤回期里的注作废），再销毁主窗口
            w = getattr(self, "window", None)
            if w and self.window_ok:
                try:
                    w.destroy()
                except Exception:
                    pass
            return True
        if name == "win":
            w = getattr(self, "window", None)
            act = a.get("action")
            if not (w and self.window_ok):
                return False
            if act == "min":
                w.minimize()
            elif act == "max":
                if getattr(self, "_maxed", False):
                    w.restore()
                else:
                    w.maximize()
                self._maxed = not getattr(self, "_maxed", False)
            elif act == "close":
                return self.api("quit", {})
            return True
        if name == "open_config":
            open_path(self.cfg.path)
            return True
        raise KeyError(name)

    def _augments_loaded(self) -> None:
        hub = getattr(self, "coinhub", None)
        if hub is not None:
            try:
                hub.meta_now()
            except Exception:
                log.debug("读到海克斯表后补发出错", exc_info=True)

    # ---------- 本地网页服务器 ----------
    def augment_icon(self, aid: int) -> bytes | None:
        """④c-2：海克斯官方图标，和英雄头像一样只从本机拿：先看本地缓存，再向本机客户端要（路径来自海克斯表）；
        拿不到返回 None → 404，界面退回通用字形。不进仓库、不进安装包。"""
        from . import augments
        inf = augments.info(aid)
        if not inf or not inf["icon"]:
            return None
        miss = self.__dict__.setdefault("_aug_icon_miss", {})          # 拿不到的记 10 分钟：一页 60 个缺图不反复打客户端
        if time.time() - miss.get(int(aid), -1e9) < AUG_ICON_MISS_S:
            return None
        d = os.path.join(config_mod.app_dir(), "cache", "aug")
        path = os.path.join(d, f"{int(aid)}.png")
        try:
            with open(path, "rb") as f:
                return f.read()
        except OSError:
            pass
        data = None
        asked = False                    # 客户端连上了、而且真的问过（PM 2026-12-19：没连上不记缺失，连上后马上能取到）
        try:
            lcu = self.watcher.lcu
            if lcu.base or lcu.connect():
                for p in dict.fromkeys((inf["icon"], inf["icon"].lower())):     # 客户端的 game-data 路径有时只认小写
                    r = lcu.s.get(f"{lcu.base}{p}", timeout=3)
                    asked = True
                    if r.ok and r.content[:4] == b"\x89PNG" and len(r.content) <= AUG_ICON_MAX:
                        data = r.content
                        break
        except Exception:
            pass
        if not data and asked:
            miss[int(aid)] = time.time()
        if data:
            try:
                os.makedirs(d, exist_ok=True)
                with open(path, "wb") as f:
                    f.write(data)
            except OSError:
                pass
        return data

    def champion_icon(self, cid: int) -> bytes | None:
        """英雄头像：先看本地缓存，再向本机英雄联盟客户端要（C.0：不再从网上下载，都拿不到返回 None → 404，
        界面显示首字母布标）。"""
        d = os.path.join(config_mod.app_dir(), "cache", "champ")
        path = os.path.join(d, f"{cid}.png")
        try:
            with open(path, "rb") as f:
                return f.read()
        except OSError:
            pass
        data = None
        try:
            lcu = self.watcher.lcu
            if lcu.base or lcu.connect():
                r = lcu.s.get(f"{lcu.base}/lol-game-data/assets/v1/champion-icons/{cid}.png", timeout=3)
                if r.ok and r.content[:4] == b"\x89PNG":
                    data = r.content
        except Exception:
            pass
        if data:
            try:
                os.makedirs(d, exist_ok=True)
                with open(path, "wb") as f:
                    f.write(data)
            except OSError:
                pass
        return data

    def make_server(self) -> ThreadingHTTPServer:
        app = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code: int, body: bytes, ctype: str):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/api/ping"):
                    # 给 Pengu 插件检测用：只返回程序名，允许跨域读取
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(json.dumps({"app": APP_NAME}).encode())
                    return
                if self.path.split("?")[0] == "/ui-tokens.css":     # D1：小窗用的 token 表（只读，index.html 原样抽出）
                    return self._send(200, ui_tokens_css().encode("utf-8"), "text/css; charset=utf-8")
                m = re.match(r"^/aug/(\d{1,7})\.png$", self.path.split("?")[0])
                if m:
                    data = app.augment_icon(int(m.group(1)))
                    if data:
                        return self._send(200, data, "image/png")
                    return self._send(404, b"", "text/plain")
                m = re.match(r"^/champ/(\d{1,5})\.png$", self.path.split("?")[0])
                if m:
                    data = app.champion_icon(int(m.group(1)))
                    if data:
                        return self._send(200, data, "image/png")
                    return self._send(404, b"", "text/plain")
                rel = self.path.split("?")[0].lstrip("/") or "index.html"
                root = ui_dir()
                full = os.path.normpath(os.path.join(root, rel))
                if not full.startswith(root) or not os.path.isfile(full):
                    return self._send(404, b"not found", "text/plain")
                ctype = {"html": "text/html; charset=utf-8", "css": "text/css", "js": "application/javascript",
                         "svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg"}.get(full.rsplit(".", 1)[-1],
                                                                          "application/octet-stream")
                with open(full, "rb") as f:
                    self._send(200, f.read(), ctype)

            def _reject(self, code: int):
                # 拒绝之前先把请求体读掉（最多 1MB）：不读就回包、关连接，请求体若在关之后才到（客户端常把头和体分两次发），
                # 本机会回 RST；Windows 收到 RST 会丢掉已经收到的回包，客户端读到的是 WinError 10053 而不是 403 / 404
                # （12-28 查明：押注小窗那组接口测试在 Windows CI 上第三次偶发 ConnectionAbortedError 的根因）。
                # 超过 1MB 的不读（不让外来请求拖着本程序收大文件），照旧直接关。
                # 读最多等 2 秒：报了长度却不发体的请求不能一直占着这个线程，到点照样回 403 / 404 并关连接。
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if 0 < n <= 1 << 20:
                    try:
                        self.connection.settimeout(2.0)
                        self.rfile.read(n)
                    except OSError:                                   # socket.timeout 也是 OSError
                        pass
                return self._send(code, b"", "text/plain")

            def do_POST(self):
                if not self.path.startswith("/api/"):
                    return self._reject(404)
                # 只接受本程序自己页面发来的请求
                origin = self.headers.get("Origin")
                if origin and origin != f"http://127.0.0.1:{self.server.server_address[1]}":
                    return self._reject(403)
                n = int(self.headers.get("Content-Length") or 0)
                if self.path.startswith("/api/upload"):
                    # 导入本地音频：请求体就是文件本身，文件名 / 类型 / 时长放在网址参数里
                    from urllib.parse import parse_qs, urlparse
                    q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                    def _upload():
                        if n <= 0 or n > 200 * 1024 * 1024:
                            raise ValueError("bad_size")
                        data = self.rfile.read(n)
                        return app.lib.import_local(data, q.get("name", ""), q.get("kind", "bgm"),
                                                    float(q.get("dur") or 0))
                    res = envelope(_upload)
                    return self._send(200, json.dumps(res, ensure_ascii=False).encode(), "application/json; charset=utf-8")
                body = self.rfile.read(n)
                res = envelope(lambda: app.api(self.path[5:], json.loads(body or b"{}")))
                self._send(200, json.dumps(res, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        return bind_server(Handler)

    def _background_sync(self):
        """启动后：同步歌单 / 补全歌曲时长，然后（如果开着）检查更新。"""
        try:
            if self.lib.stale():
                self._start_sync("", lambda prog: self.lib.refresh_stale(progress=prog))
            else:
                self.lib.refresh_stale()
        except Exception:
            log.exception("同步歌单出错")

    def _start_update_check(self):
        """R-001：启动时单独线程查更新，不等歌单同步；失败共 3 次就停，不做定期轮询。"""
        if not self.cfg.general.get("auto_update", True):
            return None
        def _got(info):
            if not self.update_info.get("newer"):          # 用户已经手动查过 → 不覆盖
                self.update_info = info
        self.update_checker = updater.StartupCheck(APP_VERSION, _got, self.quit_event).start()
        return self.update_checker

    def _update_busy(self) -> bool:
        return updater.busy(getattr(self, "status", None) or {})

    def _just_updated(self):
        """上次是退出去更新的 → 新版第一屏给一次提示（Mac 可能要重新允许"录制系统音频"）。"""
        p = os.path.join(config_mod.app_dir(), updater.PENDING)
        try:
            with open(p, encoding="utf-8") as f:
                old = (json.load(f) or {}).get("from", "")
            os.remove(p)
        except FileNotFoundError:
            return None
        except Exception:
            log.debug("读更新标记失败", exc_info=True)
            return None
        if old and old != APP_VERSION:
            log.info("已从 %s 更新到 %s", old, APP_VERSION)
            return {"from": old, "to": APP_VERSION, "mac": sys.platform == "darwin"}
        return None

    def _coin_ticker(self):
        """每秒一次：播放器真正在播放（不是暂停 / 停止 / 淡出中）→ music_tick(1)；对局中放歌的秒数给 Report.music_sec。"""
        while not self.quit_event.wait(1.0):
            try:
                c = self.engine.current
                playing = c is not None and not c.stopping and not self.engine.paused
                self.coinhub.tick(playing, in_game=bool(self.watcher.loaded))
            except Exception:
                log.debug("听歌计时出错", exc_info=True)

    def shutdown(self):
        if getattr(self, "_shut", False):
            return
        self._shut = True
        log.info("正在退出…")
        try:                                         # 2.2 fix S2：托盘"退出"等：设置页防抖里还没落盘的改动先写下
            self._pull_ui_pending()
        except Exception:
            log.debug("退出前取界面未保存的设置失败", exc_info=True)
        # 兜底：不管哪一步卡住，15 秒后强制结束进程，免得进程残留导致下次打不开
        def _hard_exit():
            log.warning("退出超时，强制结束进程（卡在：%s）", self._exit_step)
            self._emergency_stop()
            updater.launch_pending()                 # 收尾卡住也照样去装（安装器 /CLOSEAPPLICATIONS 兜底）
            for h in logging.getLogger().handlers:
                try:
                    h.flush()
                except Exception:
                    pass
            os._exit(0)
        t = threading.Timer(15, _hard_exit)
        t.daemon = True
        t.start()
        netease.exiting = True                       # 从现在起不再隐身网易云窗口（否则换歌线程可能在恢复之后又把它藏起来）
        # 2.3.3：第一件事就让音频线程收尾（停本地声音、关 / 暂停网易云）。以前它排在恢复窗口、语音、组队之后，
        # 前面任何一步卡住（比如恢复网易云窗口时网易云没响应），15 秒后被强制结束，网易云就一直响着。
        self._step("停止播放")
        self.engine.shutdown()
        self._step("恢复网易云窗口")
        try:
            netease.uncloak_all("退出 Seamstress", timeout=2.0)   # 最多等 2 秒：网易云没响应也不卡住退出
        except Exception:
            pass
        self._step("中止语音播报")
        try:                                         # R212 fix：正在语音播报 → 停播、离开频道、关网关（约 2 秒内），机器人不留在频道里
            if getattr(self, "voice", None) is not None:
                self.voice.abort("quit", wait=2.5, quick=True)
        except Exception:
            log.debug("退出时中止语音播报出错", exc_info=True)
        self.director.shutdown()
        self._step("断开组队中转")
        self.party.stop()
        if getattr(self, "titles", None) is not None:
            self.titles.stop()
        self._step("等音频线程收尾")
        self.engine.join(timeout=8)
        if not getattr(self.engine, "restored", False):
            log.warning("音频线程 8 秒内没收尾完，直接停网易云")
            self._emergency_stop()
        self._step("恢复网易云窗口（第二次）")
        try:
            netease.uncloak_all("退出 Seamstress", timeout=2.0)   # 网易云还开着（不是我们打开的）：把它的窗口恢复正常
        except Exception:
            pass
        self._step("保存与恢复游戏设置")
        try:
            self.coinhub.flush()                  # 听歌秒数落盘（E.6 Amendment 7 / gate P2 第 9 条）
        except Exception:
            log.debug("保存 SS币失败", exc_info=True)
        self.watcher.restore_game_music()
        self.watcher.stop()
        self.overlay.hide()
        bm = getattr(self, "bets_mini", None)
        if bm is not None:
            bm.shutdown()                            # 撤回期里的注作废，提示留到下次启动
        self._step("收尾完成")
        updater.launch_pending()                     # R-001：Windows 更新——清理全做完，最后一步起安装器，随后进程结束

    _exit_step = "开始"
    _exit_t0 = 0.0

    def _step(self, name: str):
        """退出每一步记一行（带已用时间）：再卡住时日志能看出卡在哪一步。"""
        now = time.monotonic()
        if not self._exit_t0:
            self._exit_t0 = now
        self._exit_step = name
        log.info("退出：%s（%.1f 秒）", name, now - self._exit_t0)

    def _emergency_stop(self, wait: float = 3.0):
        """音频线程没能收尾（卡住 / 超时）时的兜底：不经过音频线程，直接让网易云停声。最多等 wait 秒。
        是我们打开的 → 关掉；不是但这次指挥过它 → 按一次暂停键（读不到状态时也按，宁可多按一次也不让它一直响）。"""
        if getattr(self.engine, "restored", False) or getattr(self, "_emergency_done", False):
            return
        self._emergency_done = True

        def run():
            try:
                if netease.launched_by_us:
                    log.warning("兜底：直接关闭由 Seamstress 打开的网易云")
                    netease.quit_player()
                elif netease.commanded and sys.platform == "win32":
                    backend = getattr(self.engine, "backend", None)
                    if getattr(backend, "pause_sent", False):
                        log.info("兜底：音频线程已经发过暂停键，不再按（再按会切回播放）")
                        return
                    import importlib
                    volume_win = importlib.import_module(".volume_win", __package__)
                    # 卡住的音频线程记的「它在不在放」（一个 bool，跨线程读没问题）：读不到媒体控制、音量又很小时按它判断，
                    # 不先把音量还原了再看音量表（第七轮审查 5）
                    known = getattr(backend, "_ext_state", None)
                    st = volume_win.ext_sounding_now(self.cfg.general, fallback=known if isinstance(known, bool) else None)
                    if st is False:
                        log.info("兜底：网易云已经没在出声，不用按暂停")
                        return
                    log.warning("兜底：直接给网易云按暂停")
                    volume_win.press_play_pause()
                    if st is True:
                        # 系统媒体控制说在放：音量还没还原（可能还压在 0），按完暂停、等渐弱过去再还原，退出时不出声
                        restore = getattr(volume_win, "ext_restore_now", None)
                        if restore:
                            time.sleep(getattr(getattr(volume_win, "WinBackend", None), "FADE_SECS", 1.5))
                            restore(self.cfg.general)
            except Exception:
                log.warning("兜底停网易云失败", exc_info=True)
        th = threading.Thread(target=run, daemon=True, name="emergency-stop")
        th.start()
        th.join(wait)

    @staticmethod
    def _raise_window(w):
        """把窗口抬到最前：Windows 对后台进程抢焦点有限制，置顶一下再取消最稳。"""
        try:
            w.on_top = True
            w.on_top = False
        except Exception:
            pass

    def _app_browser(self):
        """找一个支持 --app 独立窗口模式的浏览器（Edge 在 Windows 10/11 上自带）。"""
        cands = []
        if sys.platform == "win32":
            for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
                if base:
                    cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                              os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
        elif sys.platform == "darwin":
            cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                      "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        return next((c for c in cands if os.path.exists(c)), None)

    def _drop_fallback_window(self):
        """独立窗口终于出来了，而 15 秒兜底已经开了 Edge/Chrome 小窗 → 关掉小窗，只留一个 Seamstress。

        连点快捷方式时几个进程同时加载、抢 CPU，窗口很容易超过 15 秒，2.3.0 就会两个窗口都在。"""
        proc = getattr(self, "app_proc", None)
        self.browser_mode = False
        if proc is None:
            return
        seen = getattr(self, "_fallback_seen", None)
        if seen and not self.just_updated:
            self.just_updated = seen    # "已更新到 vX"被兜底小窗看掉了：留给独立窗口再提示一次
        n = kill_fallback_browser(proc)
        if n:
            log.info("窗口已显示，关掉兜底的浏览器窗口（只留一个；%d 个进程）", n)

    def open_app_window(self):
        import subprocess, webbrowser
        if getattr(self, "window_ok", False):
            return                      # 独立窗口已经在了：不再另开一个
        exe = self._app_browser()
        if not exe:
            webbrowser.open(self.url)
            return
        prof = fallback_profile_dir()
        os.makedirs(prof, exist_ok=True)
        args = [exe, f"--app={self.url}", f"--user-data-dir={prof}", "--window-size=1180,860",
                "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
        try:
            self.app_proc = subprocess.Popen(args)
            log.info("界面已在独立窗口中打开（%s）", os.path.basename(exe))
        except Exception as e:
            log.warning("打开独立窗口失败（%s），改用默认浏览器", e)
            webbrowser.open(self.url)
            return
        if getattr(self, "window_ok", False):
            # 竞态：看门狗刚查完 window_ok、独立窗口恰好这时出来（_drop_fallback_window 那时还看不到 app_proc）→ 这里补关
            self._drop_fallback_window()
            return
        def _wait():
            # 用户关掉这个窗口 = 退出 Seamstress
            self.app_proc.wait()
            if not self.window_ok and not self.quit_event.is_set():
                self.quit_event.set()
                try:
                    self.shutdown()
                finally:
                    os._exit(0)
        threading.Thread(target=_wait, daemon=True).start()

    def run(self):
        if _claim_info:
            log.info("单实例：%s；pid %d，版本 %s", _claim_info, os.getpid(), APP_VERSION)
        server = self.make_server()
        if server.server_address[1] != PORT and _ping_show():
            # 最后一道闸：锁没拦住（锁不可用 / 别的原因），但固定端口上已经有一个 Seamstress 在跑 → 把它叫出来，自己不开
            log.warning("固定端口已被另一个 Seamstress 占用（锁没拦住）：已叫出它的窗口，本进程退出")
            server.server_close()
            return
        if _pengu_fixed:
            log.info("已在本机重写 Pengu 插件的启动文件（以后从 Pengu 启动不再弹安全警告）")
        self.engine.start()
        self.director.start()
        self.watcher.start()
        self.party.start()
        self.titles.start()
        threading.Thread(target=self._coin_ticker, daemon=True, name="coins").start()
        threading.Thread(target=self._background_sync, daemon=True).start()
        self._start_update_check()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        self.url = url
        self.window_ok = False
        log.info("已启动。打开英雄联盟客户端即可，程序会自动识别关键节点。")
        try:
            import webview
        except Exception as e:
            log.warning("窗口组件不可用（%s），改用浏览器显示界面", e)
            webview = None
        if webview:
            try:
                # 无边框窗口：不要系统的白色标题栏，顶栏由界面自己画（可拖动，带最小化 / 最大化 / 关闭按钮）
                # R-007 PR A：首帧按设置里的主题画（打包版 WebView 不一定保留 localStorage）：窗口底色 = 该主题的 --bg，
                # 地址带上 ?theme=，index.html <head> 里的脚本在第一帧之前就套上 data-theme
                # round9 PR-2：再带上 &look=（配乐屏外观），首帧就套好 data-look
                url_t, bg = window_theme(self.cfg)
                url_t += window_look(self.cfg)
                self.window = webview.create_window("Seamstress", url + url_t, width=1180, height=860,
                                                    min_size=(960, 680), background_color=bg,
                                                    frameless=True, easy_drag=False)
                def _shown(*_):
                    if self.window_ok:
                        return
                    self.window_ok = True
                    if getattr(self, "app_proc", None) is not None:      # 别在窗口事件线程里等进程退出
                        threading.Thread(target=self._drop_fallback_window, daemon=True, name="drop-fallback").start()
                try:
                    self.window.events.shown += _shown
                    self.window.events.loaded += _shown
                except Exception:
                    self.window_ok = True
                try:                                 # 2.2 fix S2：关窗口前把设置页防抖里的改动取过来写下
                    self.window.events.closing += self._on_main_closing      # D1：顺带先关小窗（review B1）
                except Exception:
                    log.debug("窗口没有 closing 事件", exc_info=True)
                def _watchdog():
                    # 窗口迟迟不出来（WebView2 卡住等情况），先用浏览器顶上。
                    # 2.3.1：15 → 30 秒。连点快捷方式时几个进程同时加载抢 CPU，15 秒常常不够，兜底一开就是两个窗口；
                    # 真卡住的 WebView2 多等 15 秒代价很小，而且独立窗口后来出来了也会关掉兜底（_drop_fallback_window）。
                    if not self.quit_event.wait(FALLBACK_AFTER) and not self.window_ok:
                        log.warning("窗口 %d 秒内没有出现，改用独立浏览器窗口显示界面", FALLBACK_AFTER)
                        self.browser_mode = True
                        self.open_app_window()
                threading.Thread(target=_watchdog, daemon=True).start()
                if sys.platform == "win32":
                    harden_winforms_close()
                webview.start()
                try:
                    log.info("窗口组件：%s", getattr(webview, "renderer", "?") or "?")
                except Exception:
                    pass
                if self.window_ok:
                    # 用户关掉了窗口 = 退出
                    try:
                        self.shutdown()
                    except Exception:
                        log.exception("退出时出错")
                    return
                log.warning("窗口没能显示出来，改用浏览器显示界面")
            except Exception:
                log.exception("窗口启动失败，改用浏览器显示界面")
        # 没有可用窗口：用 Edge / Chrome 的“应用模式”开一个独立窗口；再不行才用默认浏览器
        self.browser_mode = True
        if not getattr(self, "app_proc", None):
            self.open_app_window()
        try:
            self.quit_event.wait()
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown()


def harden_winforms_close():
    """Windows：关窗口时别弹 .NET “未经处理的异常”对话框。

    pywebview 的关闭回调有时会跑两次（比如点了“退出”后窗口又收到一次关闭），
    第二次 del BrowserView.instances['master'] 就抛 KeyError('master')，.NET 会弹框。
    这里让关闭回调只执行一次、出错也吞掉，并把 WinForms 里其余没处理的异常记到日志里。"""
    try:
        from webview.platforms import winforms as wf
    except Exception as e:
        log.debug("winforms 不可用：%s", e)
        return
    try:
        class _Instances(dict):
            def __delitem__(self, k):
                self.pop(k, None)
        if not isinstance(wf.BrowserView.instances, _Instances):
            wf.BrowserView.instances = _Instances(wf.BrowserView.instances)
    except Exception as e:
        log.debug("替换 instances 失败：%s", e)
    try:
        form = wf.BrowserView.BrowserForm
        orig = form.on_close
        if not getattr(orig, "_seam_safe", False):
            def on_close(self, *a):
                if getattr(self, "_seam_closed", False):
                    return
                try:
                    self._seam_closed = True
                except Exception:
                    pass
                try:
                    orig(self, *a)
                except Exception:
                    log.debug("关闭窗口时出错（已忽略）", exc_info=True)
            on_close._seam_safe = True
            form.on_close = on_close
    except Exception as e:
        log.debug("包装 on_close 失败：%s", e)
    try:
        from System.Windows.Forms import Application, UnhandledExceptionMode
        from System.Threading import ThreadExceptionEventHandler
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException)

        def _on_err(sender, e):
            log.warning("窗口组件出错（已忽略）：%s", getattr(e, "Exception", e))
        Application.ThreadException += ThreadExceptionEventHandler(_on_err)
    except Exception as e:
        log.debug("设置 WinForms 异常处理失败：%s", e)


class _ExclusiveServer(ThreadingHTTPServer):
    """Windows 上 allow_reuse_address（SO_REUSEADDR）允许好几个进程同时绑同一个端口 → "端口被占 = 已在运行"就失效了。
    Windows 改用 SO_EXCLUSIVEADDRUSE 独占；其他系统的 SO_REUSEADDR 不会让两个进程同时监听，保持原样（重启时不卡 TIME_WAIT）。"""

    def server_bind(self):
        import socket
        if sys.platform == "win32":
            self.allow_reuse_address = False
            excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if excl is not None:
                try:
                    self.socket.setsockopt(socket.SOL_SOCKET, excl, 1)
                except OSError:
                    pass
        super().server_bind()


def bind_server(handler, port: int | None = None, wait: float = 3.0, poll: float = 0.25):
    """绑固定端口；被占着就多试几秒（更新重启 / 刚关掉的旧进程还没放端口），还不行才退到随机端口。"""
    port = PORT if port is None else port
    deadline = time.monotonic() + wait
    while True:
        try:
            return _ExclusiveServer(("127.0.0.1", port), handler)
        except OSError:
            if time.monotonic() >= deadline:
                log.warning("端口 %d 被占用，改用随机端口（Pengu 插件可能检测不到）", port)
                return _ExclusiveServer(("127.0.0.1", 0), handler)
            time.sleep(poll)


def fallback_profile_dir() -> str:
    """兜底 Edge/Chrome 小窗专用的 --user-data-dir。

    独立的用户目录 = 独立的浏览器进程：用户自己开着的 Edge/Chrome 不会把这个窗口"接过去"，我们才关得掉它。"""
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress", "window")


def kill_fallback_browser(proc, profile: str | None = None) -> int:
    """关掉兜底小窗：我们起的那个进程，加上命令行里带我们专用 --user-data-dir 的所有浏览器进程
    （浏览器的子进程 / 万一被同目录的旧实例接手的窗口），一个不留。返回结束了几个进程。"""
    profile = os.path.normcase(os.path.normpath(profile or fallback_profile_dir()))
    victims = {}
    try:
        import psutil
        try:
            root = psutil.Process(proc.pid)
            victims[root.pid] = root
            for c in root.children(recursive=True):
                victims[c.pid] = c
        except Exception:
            pass
        for p in psutil.process_iter(["cmdline"]):
            try:
                for arg in p.info.get("cmdline") or []:
                    if arg.startswith("--user-data-dir=") and \
                            os.path.normcase(os.path.normpath(arg.split("=", 1)[1].strip('"'))) == profile:
                        victims[p.pid] = p
                        break
            except Exception:
                continue
        victims.pop(os.getpid(), None)
        for p in victims.values():
            try:
                p.terminate()
            except Exception:
                pass
        psutil.wait_procs(list(victims.values()), timeout=3)
        return len(victims)
    except ImportError:
        if proc.poll() is None:
            proc.terminate()
            return 1
        return 0


def _ping_show(timeout: float = 1.0) -> bool:
    """问固定端口上的 Seamstress 要窗口：它确实是 Seamstress 并且把窗口叫出来了才算 True。"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=timeout) as r:
            if json.loads(r.read()).get("app") != APP_NAME:
                return False
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/show", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res = json.loads(r.read() or b"{}")
        return bool(res.get("ok") and res.get("data"))
    except Exception:
        return False


def already_running() -> bool:
    """如果已经有一个 Seamstress 在运行，就把它的窗口叫到前面，自己退出。"""
    return _ping_show()


_lock_denied = False         # 互斥量 ACCESS_DENIED：多半是有一个 Seamstress 以管理员身份在跑
_pengu_fixed = False         # 这次启动是否重写了 Pengu 插件的启动文件（日志此时还没配好，进 run() 再记）
_claim_info = ""             # 启动日志里记一行：这次是怎么拿到 / 没拿到单实例锁的（排查"又开了两个"用）
_instance_handle = None      # 单实例锁：进程活着就一直攥着，进程一退出系统自动释放（崩溃也不会留死锁）
LOCK_NAME = "Local\\Seamstress-SingleInstance"


def _try_instance_lock():
    """抢单实例锁。抢到返回句柄（要一直留着）；别的 Seamstress 占着返回 None；锁本身用不了返回 False。"""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.restype = wintypes.HANDLE
            k32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
            h = k32.CreateMutexW(None, False, LOCK_NAME)
            err = ctypes.get_last_error()
            if not h:
                # ERROR_ACCESS_DENIED：互斥量已经存在，只是建它的进程权限比我们高（比如以管理员身份开的）→ 也算有人在跑
                if err == 5:
                    global _lock_denied
                    _lock_denied = True
                    return None
                _lock_errors.append(f"CreateMutexW 失败（错误码 {err}）")
                return _win_file_lock()
            if err == 183:                      # ERROR_ALREADY_EXISTS：已经有一个在跑
                k32.CloseHandle(wintypes.HANDLE(h))
                return None
            return h
        except Exception as e:
            _lock_errors.append(f"互斥量出错：{e!r}")
            return _win_file_lock()
    try:
        import fcntl
        import tempfile
        path = os.path.join(tempfile.gettempdir(), f"seamstress-{os.getuid()}.lock")
        f = open(path, "a+")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return None
        return f
    except Exception as e:
        log.debug("单实例锁不可用：%s", e)
        return False


_lock_errors: list = []      # 锁出过什么错（写进启动日志）


def _win_file_lock():
    """Windows 第二道锁：互斥量用不了时，独占锁住 %LOCALAPPDATA%\\Seamstress\\instance.lock 的第一个字节。"""
    try:
        import msvcrt
        d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")
        os.makedirs(d, exist_ok=True)
        f = open(os.path.join(d, "instance.lock"), "a+")
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            f.close()
            return None
        return f
    except Exception as e:
        _lock_errors.append(f"文件锁出错：{e!r}")
        return False


def _allow_foreground():
    """Windows：允许已在运行的那个 Seamstress 把窗口抢到最前面（默认只有前台进程能这么做）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)     # ASFW_ANY
    except Exception:
        pass


def claim_instance(wait: float = 20.0, poll: float = 0.25) -> bool:
    """True = 这个进程就是唯一的 Seamstress，接着启动；False = 已有一个在跑（窗口已叫到前面），本进程该退出。

    连点快捷方式时，第一个进程可能还在加载、端口还没开，单靠 ping 端口拦不住；
    所以先抢系统级的锁（Windows 命名互斥量 / Mac 文件锁），抢不到就一直等，直到：
    · 老的那个把窗口叫出来了 → 退出；
    · 老的那个正好在退出（比如更新重启）、锁放开了 → 自己接手启动；
    · 等了 wait 秒还没结果 → 也退出，宁可不开也不开第二个。"""
    global _instance_handle, _claim_info
    _allow_foreground()
    t0 = time.monotonic()
    deadline = t0 + wait
    while True:
        h = _try_instance_lock()
        if h is False:                          # 锁用不了：退回旧办法，只看端口
            _claim_info = "锁不可用，只按端口判断：" + "; ".join(_lock_errors)
            return not already_running()
        if h is not None:
            _instance_handle = h
            _claim_info = f"拿到锁（等了 {time.monotonic() - t0:.1f} 秒）" + \
                (f"；{'; '.join(_lock_errors)}" if _lock_errors else "")
            return not already_running()        # 兜底：没有这把锁的旧版本占着端口
        if _ping_show():
            return False
        if time.monotonic() >= deadline:
            _stuck_instance(wait)
            return False
        time.sleep(poll)


STUCK_MSG = {   # 老进程攥着锁但叫不应：用户点了没反应，必须告诉他为什么、怎么办
    "zh": ("Seamstress 打不开", "Seamstress 已经在后台运行，但没有响应。\n\n请在{tool}里结束「Seamstress」，然后再打开。"),
    "en": ("Seamstress can't open", "Seamstress is already running in the background but isn't responding.\n\n"
                                    "Please end \"Seamstress\" in {tool}, then open it again."),
    "es": ("Seamstress no se puede abrir", "Seamstress ya se está ejecutando en segundo plano, pero no responde.\n\n"
                                           "Cierra «Seamstress» en {tool} y vuelve a abrirlo."),
    "ja": ("Seamstress を開けません", "Seamstress はバックグラウンドで動いていますが、応答がありません。\n\n"
                                    "{tool}で「Seamstress」を終了してから、もう一度開いてください。"),
    "ko": ("Seamstress를 열 수 없습니다", "Seamstress가 백그라운드에서 실행 중이지만 응답하지 않습니다.\n\n"
                                       "{tool}에서 'Seamstress'를 종료한 뒤 다시 열어 주세요."),
}
STUCK_ADMIN = {   # ACCESS_DENIED 时补一句原因
    "zh": "（可能之前以管理员身份打开过 Seamstress，普通方式打开的叫不动它。）",
    "en": "(Seamstress may have been opened as administrator earlier; a normal launch can't reach it.)",
    "es": "(Puede que Seamstress se haya abierto antes como administrador; al abrirlo de forma normal no se puede acceder a él.)",
    "ja": "（以前に Seamstress を管理者として開いた可能性があります。通常の起動ではそちらを呼び出せません。）",
    "ko": "(이전에 Seamstress를 관리자 권한으로 열었을 수 있습니다. 일반 실행으로는 그 창을 불러올 수 없습니다.)",
}
STUCK_TOOL = {
    "win32": {"zh": "任务管理器", "en": "Task Manager", "es": "el Administrador de tareas", "ja": "タスク マネージャー",
              "ko": "작업 관리자"},
    "darwin": {"zh": "“活动监视器”", "en": "Activity Monitor", "es": "el Monitor de Actividad", "ja": "アクティビティモニタ",
               "ko": "활성 상태 보기"},
}


def _ui_lang() -> str:
    """弹框用的语言：先看设置里选的界面语言，没有就看系统语言，都认不出用英文。"""
    try:
        with open(config_mod.settings_path(), encoding="utf-8") as f:     # 只读，不走 load()（它会迁移、回写）
            lang = str((json.load(f) or {}).get("language") or "")
        if lang in STUCK_MSG:
            return lang
    except Exception:
        pass
    return _sys_lang() or "en"


_SYS_LANG = None


def _sys_lang() -> str:
    """系统界面语言的两字母代码（zh / en / es / ja / ko）；认不出 = ""。zh-TW、zh-HK 也归 zh。
    进程内只读一次（settings_get 很频繁，macOS 分支要起 defaults 子进程）。"""
    global _SYS_LANG
    if _SYS_LANG is None:
        _SYS_LANG = _sys_lang_read()
    return _SYS_LANG


def _mac_ui_lang() -> str:
    """macOS 界面语言 = AppleLanguages 第一项（AppleLocale 是区域格式，不是界面语言）。"""
    out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=2).stdout
    for tok in out.replace("(", " ").replace(")", " ").replace(",", " ").split():
        tok = tok.strip().strip('"')
        if tok:
            return tok
    return ""


def _sys_lang_read() -> str:
    code = ""
    try:
        if sys.platform == "win32":
            import ctypes
            import locale
            code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        else:
            import locale
            if sys.platform == "darwin":
                code = _mac_ui_lang()
            code = code or os.environ.get("LANG", "") or (locale.getlocale()[0] or "")
    except Exception:
        pass
    code = code.strip().lower()[:2]
    return code if code in STUCK_MSG else ""


def _stuck_instance(waited: float):
    """等满了还叫不出老窗口：写日志 + 弹系统提示框，不能让用户点了没反应。"""
    _crash_report(f"launch: another Seamstress holds the single-instance lock but did not answer /api/show "
                  f"within {waited:.0f}s; this launch exits", name="launch.log")
    lang = _ui_lang()
    title, body = STUCK_MSG[lang]
    tool = STUCK_TOOL.get(sys.platform, STUCK_TOOL["win32"])[lang]
    text = body.format(tool=tool)
    if _lock_denied:
        text += "\n\n" + STUCK_ADMIN[lang]
    _message_box(title, text)


def register_url_scheme():
    """Windows：注册 seamstress:// 链接，Pengu 插件靠它唤起本程序（只写当前用户的注册表）。"""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        import winreg
        cmd = f'"{sys.executable}" "%1"'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\seamstress") as k:
            winreg.SetValueEx(k, None, 0, winreg.REG_SZ, "URL:Seamstress")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\seamstress\shell\open\command") as k:
            winreg.SetValueEx(k, None, 0, winreg.REG_SZ, cmd)
    except Exception as e:
        log.debug("注册 seamstress:// 失败：%s", e)


def _crash_report(exc_text: str, name: str = "crash.log") -> str:
    """把错误写进日志文件，返回文件路径。"""
    path = ""
    for d in (os.path.join(os.path.expanduser("~"), "Music", "Seamstress"),
              os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")):
        try:
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, name)
            with open(path, "a", encoding="utf-8") as f:
                import time
                f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{exc_text}\n")
            break
        except Exception:
            continue
    return path


def _message_box(title: str, msg: str):
    """系统原生提示框（Windows MessageBox / Mac osascript），出错就算了。"""
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, title, 0x10 | 0x10000)     # MB_ICONERROR | MB_SETFOREGROUND
        elif sys.platform == "darwin":
            subprocess.run(["osascript", "-e", f'display alert {json.dumps(title)} message {json.dumps(msg)}'])
    except Exception:
        pass


def _error_dialog(msg: str):
    _message_box("Seamstress 启动失败", msg)


def _prewarm_media():
    """Windows：守护线程里预先导入 / 读一次系统媒体控制（media_win.prewarm），音频线程启动还原时第一次读不会超时（第八轮审查 2）。"""
    if sys.platform != "win32":
        return None
    def run():
        try:
            from . import media_win
            media_win.prewarm()
        except Exception:
            log.debug("预读系统媒体控制失败", exc_info=True)
    try:
        t = threading.Thread(target=run, daemon=True, name="media-prewarm")
        t.start()
        return t
    except Exception:
        return None


def main():
    if sys.platform not in ("win32", "darwin"):
        print("本程序只支持 Windows 和 macOS。")
        return
    # 无控制台的 exe 里 stdout/stderr 是 None，有些库往里写东西会直接崩
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    try:
        import faulthandler
        d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")
        os.makedirs(d, exist_ok=True)
        faulthandler.enable(open(os.path.join(d, "fault.log"), "a"))
    except Exception:
        pass
    try:
        if not claim_instance():
            return
        _prewarm_media()
        register_url_scheme()
        global _pengu_fixed
        from . import pengu
        _pengu_fixed = pengu.fix_launch_shortcut()   # 去掉 Pengu 启动时的"文件下载 - 安全警告"（只在 Windows 打包版）
        try:
            netease.restore_stale_cloak()
            netease.load_owner()               # 上一个 Seamstress 打开的网易云还在跑 → 退出时照样关掉（更新重启 / Pengu 重新拉起）
        except Exception:
            pass
        App().run()
        # 正常退出：不等别的线程（窗口组件 / 网络等可能卡住），直接结束进程，避免残留
        logging.shutdown()
        os._exit(0)
    except SystemExit:
        raise
    except BaseException:
        import traceback
        text = traceback.format_exc()
        path = _crash_report(text)
        last = text.strip().splitlines()[-1] if text.strip() else "未知错误"
        _error_dialog(f"{last}\n\n详细信息已保存到：\n{path}\n\n请将此文件发送给开发者。")
