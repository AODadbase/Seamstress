"""与 Riot 官方本地接口通信（只读，不注入、不改内存，符合 Riot 第三方应用政策）。

- LCU API：客户端阶段（大厅/匹配/BP/结算）。凭据从 LeagueClientUx 进程参数或 lockfile 读取。
- Live Client Data API：https://127.0.0.1:2999 ，对局内事件和玩家存活状态。
"""
from __future__ import annotations

import base64
import json
import logging
import os
import sys
import re
import threading
import time
from typing import Callable

import requests
import urllib3

from .detector import GameDetector, IN_GAME_PHASES, Moment

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
log = logging.getLogger(__name__)

LIVE = "https://127.0.0.1:2999/liveclientdata"


_CLIENT_NAMES = ("leagueclientux.exe", "leagueclientux", "leagueclient.exe", "leagueclient",
                 "leagueclientuxrender.exe")
_last_hint = {"msg": ""}


def _hint(msg: str):
    """同一条提示只记一次，避免刷屏。"""
    if _last_hint["msg"] != msg:
        _last_hint["msg"] = msg
        log.info(msg)


_keys_logged: set[str] = set()


def log_keys_once(tag: str, obj) -> bool:
    """M0 调试：每个来源只记一次对象的**键名**（不记值），用来核对真实客户端的字段名。

    obj 是 dict 时记它的键；是 list 时记所有元素键名的并集（例：eog 的全部玩家对象）。
    返回本次是否写了日志。"""
    if tag in _keys_logged:
        return False
    items = obj if isinstance(obj, list) else [obj]
    keys = sorted({str(k) for it in items if isinstance(it, dict) for k in it})
    if not keys:
        return False
    _keys_logged.add(tag)
    log.info("[keys] %s: %s", tag, ", ".join(keys))
    return True


def log_eog_keys(eog) -> None:
    """记下 eog 玩家对象与其 stats 的键名（各一次）。"""
    if not isinstance(eog, dict):
        return
    players = [p for t in (eog.get("teams") or []) if isinstance(t, dict)
               for p in (t.get("players") or []) if isinstance(p, dict)]
    log_keys_once("eog.player", players)
    log_keys_once("eog.player.stats", [p.get("stats") for p in players])


GAMEID_TAG = "champselect.gameId>0"
CS_POLL_SECS = 3.0           # 选人会话位置采集（E.3）
LIVE_POS_SECS = 30.0         # 对局中 Live Client playerlist 位置缓存（E.3）


def champ_select_positions(cs, pos: dict | None = None, spells: dict | None = None) -> tuple[dict, dict]:
    """/lol-champ-select/v1/session → ({puuid: 位置}, {puuid: [spell1Id, spell2Id]})。位置经 positions.pick(…,
    "champ_select")（同时写一次该来源的探针日志）；拿不到的人不覆盖已有值。"""
    from .postgame import positions
    pos, spells = dict(pos or {}), dict(spells or {})
    if not isinstance(cs, dict):
        return pos, spells
    for m in cs.get("myTeam") or []:
        if not isinstance(m, dict) or not m.get("puuid"):
            continue
        v = positions.pick(m, "champ_select")
        if v:
            pos[m["puuid"]] = v
        sp = [m.get("spell1Id"), m.get("spell2Id")]
        if all(isinstance(x, int) and not isinstance(x, bool) for x in sp):
            spells[m["puuid"]] = sp
    return pos, spells


def live_positions(players) -> dict:
    """Live Client /playerlist → {"riotIdGameName#riotIdTagLine"（小写）: 位置}（positions.pick(…, "liveclient")）。"""
    from .postgame import positions
    out = {}
    for p in players or []:
        if not isinstance(p, dict):
            continue
        name, tag = p.get("riotIdGameName") or "", p.get("riotIdTagLine") or ""
        if not name:
            rid = str(p.get("riotId") or "")
            name, _, tag = rid.partition("#")
        if not name:
            continue
        v = positions.pick(p, "liveclient")
        if v:
            out[f"{name}#{tag}".lower()] = v
    return out


def log_cherry_keys(eog) -> None:
    """E.7 Amendment 7 / gate P3 第 6 条：斗魂竞技场的 eog 小队键名探针（只记一次，只有键名）。"""
    if not isinstance(eog, dict) or str(eog.get("gameMode") or "").upper() != "CHERRY":
        return
    players = [p for t in (eog.get("teams") or []) if isinstance(t, dict)
               for p in (t.get("players") or []) if isinstance(p, dict)]
    log_keys_once("eog.cherry.player", players)
    log_keys_once("eog.cherry.team", [t for t in eog.get("teams") or [] if isinstance(t, dict)])


def _game_id_of(obj, *path) -> int:
    for k in path:
        obj = obj.get(k) if isinstance(obj, dict) else None
    return int(obj) if isinstance(obj, (int, float)) and not isinstance(obj, bool) else 0


def log_gameid_once(gameflow_session, champ_select_session) -> bool:
    """G 风险 1 / E.7 v6：第一次进选人时记一次"选人阶段 gameId 是否非 0"（只记是 / 否，不记 gameId 本身）。"""
    if GAMEID_TAG in _keys_logged:
        return False
    _keys_logged.add(GAMEID_TAG)
    gf = _game_id_of(gameflow_session, "gameData", "gameId") > 0
    cs = _game_id_of(champ_select_session, "gameId") > 0
    log.info("[keys] %s: gameflow=%s, champ_select=%s", GAMEID_TAG, "yes" if gf else "no", "yes" if cs else "no")
    return True


def _read_lockfile(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            parts = f.read().strip().split(":")
        return int(parts[2]), parts[3]
    except Exception as e:
        log.debug("读取 lockfile 失败（%s）：%s", path, e)
        return None


def _riot_install_dirs() -> list[str]:
    """从 Riot Client 自己的记录里读英雄联盟安装位置（装在非默认位置时也能找到）。"""
    out = []
    pd = os.environ.get("ProgramData", r"C:\ProgramData")
    try:
        with open(os.path.join(pd, "Riot Games", "RiotClientInstalls.json"), encoding="utf-8") as f:
            data = json.load(f)
        for k in (data.get("associated_client") or {}):
            out.append(k)
    except Exception:
        pass
    try:
        y = os.path.join(pd, "Riot Games", "Metadata", "league_of_legends.live",
                         "league_of_legends.live.product_settings.yaml")
        with open(y, encoding="utf-8") as f:
            for line in f:
                if "product_install_full_path" in line:
                    out.append(line.split(":", 1)[1].strip().strip('"'))
    except Exception:
        pass
    return [os.path.normpath(p) for p in out if p]


def _candidate_dirs(league_path: str) -> list[str]:
    dirs = [league_path]
    if sys.platform == "win32":
        dirs += _riot_install_dirs()
        for drive in "CDEFG":
            dirs.append(os.path.join(f"{drive}:\\", "Riot Games", "League of Legends"))
    return dirs


def find_lcu_credentials(league_path: str) -> tuple[int, str] | None:
    """返回 (port, password)。

    1. 读 LeagueClientUx 进程的命令行（客户端以管理员身份运行时会被系统拒绝）
    2. 找到客户端进程所在文件夹，读里面的 lockfile
    3. 配置里的 league_path、Riot Client 记录的安装位置、各盘的 Riot Games 文件夹
    """
    exe_dirs = []
    denied = False
    try:
        import psutil
        for proc in psutil.process_iter(["name"]):
            name = (proc.info.get("name") or "").lower()
            if name not in _CLIENT_NAMES:
                continue
            try:
                cmd = " ".join(proc.cmdline() or [])
                port = re.search(r"--app-port=(\d+)", cmd)
                token = re.search(r"--remoting-auth-token=([\w-]+)", cmd)
                if port and token:
                    return int(port.group(1)), token.group(1)
            except Exception:
                denied = True
            try:
                exe_dirs.append(os.path.dirname(proc.exe()))
            except Exception:
                denied = True
    except Exception as e:
        log.debug("枚举进程失败：%s", e)
    for d in exe_dirs:
        for cand in (d, os.path.dirname(d), os.path.join(os.path.dirname(d), "LeagueClient")):
            lock = os.path.join(cand, "lockfile")
            if os.path.exists(lock):
                cred = _read_lockfile(lock)
                if cred:
                    _hint(f"通过 lockfile 连接客户端：{cand}")
                    return cred
    for d in _candidate_dirs(league_path):
        lock = os.path.join(d, "lockfile")
        if os.path.exists(lock):
            cred = _read_lockfile(lock)
            if cred:
                _hint(f"通过 lockfile 连接客户端：{d}")
                return cred
    if exe_dirs or denied:
        _hint("发现英雄联盟客户端，但读不到连接信息。"
              "如果客户端是以管理员身份运行的，请也以管理员身份运行 Seamstress，"
              "或在“高级设置”里把 league_path 改成客户端里 lockfile 所在的文件夹。")
    return None


class LcuClient:
    def __init__(self, league_path: str):
        self.league_path = league_path
        self.base = ""
        self.s = requests.Session()
        self.s.verify = False
        self.s.trust_env = False      # 本机连接不要走系统代理（开了 VPN / 加速器时会连不上）

    def connect(self) -> bool:
        cred = find_lcu_credentials(self.league_path)
        if not cred:
            self.base = ""
            return False
        port, pw = cred
        self.base = f"https://127.0.0.1:{port}"
        token = base64.b64encode(f"riot:{pw}".encode()).decode()
        self.s.headers["Authorization"] = f"Basic {token}"
        return True

    def get(self, path: str):
        if not self.base and not self.connect():
            raise ConnectionError("LCU 未连接")
        try:
            r = self.s.get(self.base + path, timeout=2)
        except requests.RequestException:
            self.base = ""
            raise
        r.raise_for_status()
        return r.json()

    def phase(self) -> str:
        return str(self.get("/lol-gameflow/v1/gameflow-phase"))

    def set_game_music_mute(self, mute: bool) -> bool | None:
        """改英雄联盟自己的游戏设置：只静音“音乐”，技能/语音/环境音不变。
        返回修改前的静音状态；失败返回 None。对下一次进入游戏生效。"""
        data = self.get("/lol-game-settings/v1/game-settings")
        vkey = next((k for k in data if k.lower() == "volume"), None)
        if not vkey or not isinstance(data[vkey], dict):
            log.warning("没找到游戏音量设置，无法自动关闭游戏音乐")
            return None
        mkey = next((k for k in data[vkey] if k.lower() == "musicmute"), "MusicMute")
        before = bool(data[vkey].get(mkey, False))
        if before != mute:
            r = self.s.patch(self.base + "/lol-game-settings/v1/game-settings", json={vkey: {mkey: mute}}, timeout=3)
            r.raise_for_status()
            try:
                self.s.post(self.base + "/lol-game-settings/v1/save", timeout=3)
            except Exception:
                pass
        return before

    def end_of_game_result(self) -> str | None:
        """兜底：从结算数据里判断输赢。返回 'victory' / 'defeat' / None。"""
        try:
            data = self.get("/lol-end-of-game/v1/eog-stats-block")
        except Exception:
            return None
        for t in data.get("teams", []):
            if t.get("isPlayerTeam"):
                return "victory" if t.get("isWinningTeam") else "defeat"
        stats = (data.get("localPlayer") or {}).get("stats") or {}
        if stats.get("WIN"):
            return "victory"
        if stats.get("LOSE"):
            return "defeat"
        return None


class Watcher(threading.Thread):
    """后台线程：轮询客户端阶段 + 对局数据，回调给 Director。"""

    def __init__(self, cfg, on_phase: Callable[[str], None], on_moment: Callable[[Moment], None],
                 on_status: Callable[[dict], None], on_loaded: Callable[[bool], None] = lambda b: None,
                 on_postgame: Callable[[dict, dict, dict], None] | None = None,
                 on_lcu: Callable[["LcuClient"], None] | None = None):
        super().__init__(daemon=True, name="watcher")
        self.on_lcu = on_lcu                  # P4c：每次连上客户端调用一次（后台线程），加载英雄目录 / items.json
        self._lcu_seen_port = None
        self.cfg = cfg
        self.on_phase = on_phase
        self.on_moment = on_moment
        self.on_status = on_status
        self.on_loaded = on_loaded
        self.on_postgame = on_postgame
        self.on_postgame_early = None    # R211 fix：结算数据一到、对局详情还没到时调用 (eog, 英雄名, {"positions", "pre"})；不能阻塞
        self.postgame_busy = False
        self.champ_names: dict[int, str] = {}
        self.live_events: list = []           # 本局官方接口给出的全部事件（赛后战报用）
        self.live_players: list = []
        self.lobby_party: dict = {}           # 房间里的开黑成员
        self.game_party: dict = {}            # 开局时冻结的开黑成员
        self._last_lobby_poll = 0.0
        # P6（E.3 第 2、3 级位置来源，Amendment 7 / gate P1）：选人会话每 3 秒按 puuid 存位置与召唤师技能；
        # 对局中每 30 秒缓存 Live Client playerlist 的位置（按 "名字#tag" 小写）。赛后经 live["positions"] 交给 parse。
        self.cs_positions: dict = {}          # puuid -> 归一化位置
        self.cs_spells: dict = {}             # puuid -> [spell1Id, spell2Id]
        self.live_positions: dict = {}        # "riotIdGameName#riotIdTagLine"（小写）-> 归一化位置
        self._last_cs_poll = 0.0
        self._last_live_pos = 0.0
        self.loaded = False
        self.music_muted_port = None       # 已对哪次客户端连接关闭过游戏音乐
        self.music_mute_before: bool | None = None
        self.lcu = LcuClient(cfg.general["league_path"])
        self.live = requests.Session()
        self.live.trust_env = False
        self.live.verify = False
        self._halt = threading.Event()
        self.phase = "None"
        self.detector: GameDetector | None = None
        self.result_seen = False

    def stop(self):
        self._halt.set()

    def run(self):
        interval = float(self.cfg.general.get("poll_interval", 0.5))
        last_phase_poll = 0.0
        while not self._halt.is_set():
            now = time.monotonic()
            if now - last_phase_poll >= 1.0:
                last_phase_poll = now
                self._poll_phase()
            if self.phase in IN_GAME_PHASES or self.phase == "None":
                self._poll_live()
            self._halt.wait(interval)

    def _poll_phase(self):
        try:
            phase = self.lcu.phase()
            lcu_ok = True
        except Exception:
            phase, lcu_ok = "None", False
        if lcu_ok and phase in ("None", ""):
            phase = "Home"          # 客户端已连接、停在主页（没进房间）
        if phase != self.phase:
            log.info("客户端阶段：%s -> %s", self.phase, phase)
            prev, self.phase = self.phase, phase
            if phase == "ChampSelect" and prev != "ChampSelect":
                self.cs_positions, self.cs_spells, self.live_positions = {}, {}, {}
                self._last_cs_poll = 0.0
            if phase in IN_GAME_PHASES and prev not in IN_GAME_PHASES:
                self._last_live_pos = 0.0
                self.detector = GameDetector()
                self.result_seen = False
                self.game_party = dict(self.lobby_party)
                self.live_events, self.live_players = [], []
            sess = None
            if phase in ("ChampSelect",) + tuple(IN_GAME_PHASES) and (
                    "gameflow.session.gameData" not in _keys_logged
                    or (phase == "ChampSelect" and GAMEID_TAG not in _keys_logged)):
                try:
                    sess = self.lcu.get("/lol-gameflow/v1/session")
                    if isinstance(sess, dict):
                        log_keys_once("gameflow.session.gameData", sess.get("gameData"))
                except Exception:
                    log.debug("读取 gameflow session 失败", exc_info=True)
            if phase == "ChampSelect" and GAMEID_TAG not in _keys_logged:
                try:
                    cs = self.lcu.get("/lol-champ-select/v1/session")
                except Exception:
                    cs = None
                log_gameid_once(sess, cs)
            if phase not in IN_GAME_PHASES and self.loaded:
                self.loaded = False
                self.on_loaded(False)
            if phase in ("WaitingForStats", "PreEndOfGame", "EndOfGame") and not self.result_seen:
                res = self.lcu.end_of_game_result()
                if res:
                    self.result_seen = True
                    self.on_moment(Moment(res, detail="LCU 结算"))
            if phase == "EndOfGame" and self.on_postgame and not self.postgame_busy:
                self.postgame_busy = True
                threading.Thread(target=self._fetch_postgame, daemon=True, name="postgame").start()
            self.on_phase(phase)
        if lcu_ok and phase in ("Lobby", "Matchmaking", "ReadyCheck", "ChampSelect") \
                and time.monotonic() - self._last_lobby_poll >= 3:
            self._last_lobby_poll = time.monotonic()
            self._poll_lobby()
        if lcu_ok and phase == "ChampSelect" and time.monotonic() - self._last_cs_poll >= CS_POLL_SECS:
            self._last_cs_poll = time.monotonic()
            self._poll_champ_select()
        self.on_status({"lcu": lcu_ok, "phase": phase})
        if lcu_ok and self.on_lcu and self._lcu_seen_port != self.lcu.base:
            self._lcu_seen_port = self.lcu.base

            def _run(cb=self.on_lcu, lcu=self.lcu):
                try:
                    cb(lcu)
                except Exception:
                    log.warning("加载英雄目录出错", exc_info=True)
            threading.Thread(target=_run, daemon=True, name="catalog").start()
        if lcu_ok and self.cfg.general.get("mute_game_music", True) and self.music_muted_port != self.lcu.base:
            self.music_muted_port = self.lcu.base
            try:
                before = self.lcu.set_game_music_mute(True)
                if before is not None:
                    if self.music_mute_before is None:
                        self.music_mute_before = before
                    log.info("已关闭英雄联盟自带的游戏音乐（技能音效不受影响，下一局生效）")
            except Exception as e:
                log.warning("关闭游戏音乐失败：%s", e)

    def _poll_lobby(self):
        """记下房间里的开黑成员（组队称号要用）。"""
        try:
            lobby = self.lcu.get("/lol-lobby/v2/lobby")
        except Exception:
            return
        members = (lobby or {}).get("members") or [] if isinstance(lobby, dict) else []
        self.lobby_party = {
            "puuids": [m.get("puuid") for m in members if m.get("puuid")],
            "names": [m.get("gameName") or m.get("summonerName") for m in members
                      if m.get("gameName") or m.get("summonerName")],
        }

    def _poll_champ_select(self):
        """E.3 第 2 级：选人会话 myTeam[] 的 assignedPosition 与召唤师技能，按 puuid 存（puuid 只在本机内存）。"""
        try:
            cs = self.lcu.get("/lol-champ-select/v1/session")
        except Exception:
            return
        self.cs_positions, self.cs_spells = champ_select_positions(cs, self.cs_positions, self.cs_spells)

    def _cache_live_positions(self, players) -> None:
        """E.3 第 3 级：对局中每 30 秒缓存一次 Live Client playerlist 的位置。"""
        now = time.monotonic()
        if now - self._last_live_pos < LIVE_POS_SECS:
            return
        self._last_live_pos = now
        got = live_positions(players)
        if got:
            self.live_positions.update(got)

    def positions_hint(self) -> dict:
        """postgame.parse 的 pos_hint：{"cs": {puuid: 位置}, "live": {"名字#tag": 位置}}（Amendment 7 / gate P1）。"""
        return {"cs": dict(self.cs_positions), "live": dict(self.live_positions)}

    def _fetch_postgame(self):
        """结算界面出来后读完整结算数据（有时要过几秒才齐），交给战报模块。"""
        try:
            if not self.champ_names:
                try:
                    summary = self.lcu.get("/lol-game-data/assets/v1/champion-summary.json")
                    self.champ_names = {int(c["id"]): c["name"] for c in summary if int(c.get("id", -1)) > 0}
                except Exception:
                    log.debug("读取英雄名失败", exc_info=True)
            pre = self._prefetch()
            for _ in range(15):
                if self._halt.is_set():
                    return
                try:
                    data = self.lcu.get("/lol-end-of-game/v1/eog-stats-block")
                except Exception:
                    data = None
                if isinstance(data, dict) and data.get("teams") and any(t.get("players") for t in data["teams"]):
                    try:
                        log_eog_keys(data)
                        log_cherry_keys(data)
                    except Exception:
                        log.debug("记录 eog 键名失败", exc_info=True)
                    pre = self._prefetch_for(data, pre)
                    early = getattr(self, "on_postgame_early", None)
                    if early is not None:                      # R211 fix (S4)：OP.GG 取数和对局详情的等待同时进行
                        try:
                            early(data, self.champ_names, {"positions": self.positions_hint(), "pre": pre})
                        except Exception:
                            log.debug("赛后提前取数出错", exc_info=True)
                    extra = self._match_data(data, pre)
                    self.on_postgame(data, self.champ_names, {**extra, "events": list(self.live_events),
                                                              "players": list(self.live_players),
                                                              "party": dict(self.game_party),
                                                              "positions": self.positions_hint(),
                                                              "spells": dict(self.cs_spells)})
                    return
                self._halt.wait(2)
            log.info("没读到本局结算数据，跳过战报")
        except Exception:
            log.warning("处理赛后战报出错", exc_info=True)
        finally:
            self.postgame_busy = False

    def _prefetch(self):
        """R210：一进结算阶段就在另一条线程里取对局详情 / 时间线 / 段位（gameId、模式从 gameflow session 读）；
        读不到 gameId 就等结算数据到手再取（_match_data）。"""
        from . import matchdata
        try:
            sess = self.lcu.get("/lol-gameflow/v1/session")
            gd = (sess or {}).get("gameData") or {}
            gid = int(gd.get("gameId") or 0)
            q = gd.get("queue") or {}
            mode = str(q.get("gameMode") or ((sess or {}).get("map") or {}).get("gameMode") or "")
            pus = [p.get("puuid") for k in ("teamOne", "teamTwo") for p in gd.get(k) or [] if isinstance(p, dict) and p.get("puuid")]
            if gid:
                return matchdata.Prefetch(self.lcu, gid, pus, mode, int(q.get("id") or 0), wait=self._halt.wait)
        except Exception:
            log.debug("赛后数据预取没启动", exc_info=True)
        return None

    def _prefetch_for(self, eog: dict, pre=None):
        """结算数据到手时：预取没启动或不是这一局 → 现在启动。出错 → 原样返回。"""
        from . import matchdata
        try:
            gid = int(eog.get("gameId") or 0)
            if pre is None or pre.game_id != gid:
                puuids = [p.get("puuid") for t in eog.get("teams") or [] for p in t.get("players") or [] if p.get("puuid")]
                pre = matchdata.Prefetch(self.lcu, gid, puuids, str(eog.get("gameMode") or ""), int(eog.get("queueId") or 0),
                                         wait=self._halt.wait)
        except Exception:
            log.debug("赛后数据预取没启动", exc_info=True)
        return pre

    def _match_data(self, eog: dict, pre=None) -> dict:
        """R210：完整对局详情 + 时间线 + 10 人段位（matchdata；拿不到就是 None，评分退回结算数据）。
        数据在另一条线程里取，这里最多等 matchdata.PREFETCH_WAIT（峡谷 8 秒，其他模式 1.5 秒）。
        调试模式开着时，把客户端原始返回写到本机 debug/last_game_lcu.json（不上传）。"""
        from . import matchdata
        try:
            gid = int(eog.get("gameId") or 0)
            if pre is None or pre.game_id != gid:
                puuids = [p.get("puuid") for t in eog.get("teams") or [] for p in t.get("players") or [] if p.get("puuid")]
                pre = matchdata.Prefetch(self.lcu, gid, puuids, str(eog.get("gameMode") or ""), int(eog.get("queueId") or 0),
                                         wait=self._halt.wait)
            out = pre.result()
            if self.cfg.general.get("debug_mode"):
                from . import config as config_mod
                matchdata.dump_raw(os.path.join(config_mod.app_dir(), "debug", "last_game_lcu.json"), eog, pre.raw)
            return out
        except Exception:
            log.debug("赛后数据管线出错", exc_info=True)
            return {}

    def restore_game_music(self):
        """退出时把游戏音乐设置还原（客户端还开着的话）。"""
        if self.music_mute_before is False:
            try:
                self.lcu.set_game_music_mute(False)
                log.info("已恢复英雄联盟游戏音乐设置")
            except Exception as e:
                log.warning("恢复游戏音乐设置失败：%s", e)

    def _poll_live(self):
        try:
            events = self.live.get(f"{LIVE}/eventdata", timeout=1).json().get("Events", [])
            players = self.live.get(f"{LIVE}/playerlist", timeout=1).json()
            active = self.live.get(f"{LIVE}/activeplayername", timeout=1).json()
        except Exception:
            self.on_status({"game": False})
            return
        if not isinstance(players, list):  # 加载界面时会返回错误对象
            return
        self.on_status({"game": True})
        if events:
            self.live_events = events
        if players:
            self.live_players = players
            self._cache_live_positions(players)
        max_id = max((int(e.get("EventID", -1)) for e in events), default=-1)
        if self.detector is None or max_id < self.detector.last_event_id:  # 新的一局
            self.detector = GameDetector()
            self.result_seen = False
            self.live_events = events
        if not self.loaded and any(e.get("EventName") == "GameStart" for e in events):
            self.loaded = True        # 真正进入峡谷（加载界面结束）
            self.on_loaded(True)
        for m in self.detector.update(events, players, str(active)):
            if m.id in ("victory", "defeat"):
                if self.result_seen:
                    continue
                self.result_seen = True
            self.on_moment(m)


def diagnose(league_path: str) -> list[str]:
    """一步步检查能不能连上客户端，返回给“诊断”面板看的文字。"""
    out = []
    try:
        import psutil
        found = False
        for proc in psutil.process_iter(["name", "pid"]):
            name = (proc.info.get("name") or "").lower()
            if name not in _CLIENT_NAMES:
                continue
            found = True
            line = f"进程 {proc.info['name']} (pid {proc.info['pid']})"
            try:
                cmd = " ".join(proc.cmdline() or [])
                line += "：命令行可读，" + ("含端口和令牌" if "--remoting-auth-token" in cmd else "但没有端口/令牌")
            except Exception as e:
                line += f"：命令行读取被拒绝（{type(e).__name__}）"
            try:
                line += f"；位置 {os.path.dirname(proc.exe())}"
            except Exception as e:
                line += f"；位置读取被拒绝（{type(e).__name__}）"
            out.append(line)
        if not found:
            out.append("没有找到英雄联盟客户端进程（LeagueClientUx.exe）。请先打开客户端并登录。")
    except Exception as e:
        out.append(f"枚举进程失败：{e}")
    for d in _candidate_dirs(league_path):
        lock = os.path.join(d, "lockfile")
        if os.path.exists(lock):
            out.append(f"lockfile 存在：{lock}")
    cred = find_lcu_credentials(league_path)
    if not cred:
        out.append("结果：拿不到客户端连接信息。")
        return out
    port, pw = cred
    out.append(f"连接信息：端口 {port}")
    try:
        s = requests.Session(); s.verify = False; s.trust_env = False
        tok = base64.b64encode(f"riot:{pw}".encode()).decode()
        r = s.get(f"https://127.0.0.1:{port}/lol-gameflow/v1/gameflow-phase",
                  headers={"Authorization": f"Basic {tok}"}, timeout=3)
        out.append(f"客户端接口：HTTP {r.status_code}，当前阶段 {r.text.strip()}")
    except Exception as e:
        out.append(f"客户端接口连接失败：{type(e).__name__}: {e}")
    try:
        s = requests.Session(); s.verify = False; s.trust_env = False
        r = s.get(LIVE + "/activeplayername", timeout=2)
        out.append(f"对局接口（2999）：HTTP {r.status_code}")
    except Exception:
        out.append("对局接口（2999）：未开启（不在对局中时是正常的）")
    return out
