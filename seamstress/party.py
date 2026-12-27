"""组排：同一个 party 里都开着 Seamstress 的人连到同一个中转房间。

2.0.1（proto 1）只有"一起听同一首歌"：
- 从客户端读到 party ID，算出一个房间码（party ID 的哈希，中转服务看不到原始 ID）；
- 连上你自己部署的中转（Cloudflare Worker，见 relay/），房间里每个人报一下：随机 ID、昵称、设置指纹、播放器；
- 大家设置完全一样：自动选一个人当"领队"；不一样：界面弹窗，让大家选用谁的设置；
- 领队这边照常按自己的设置选歌，每次让网易云换歌就把歌曲 ID 发到房间里；其他人（跟随者）收到后放同一首。

2.0.2（proto 2，E.7 / E.7b / E.11，P6）在同一条连接上加：
- hello 带 pid（puuid 的哈希；puuid 只在本机内存，不进任何消息 / 日志）/ tag / level / proto / 装备的称号；
- 压注：中转是 round 的唯一来源（round_open），bet / lock / bet_snapshot / bet_rebind / amount:0 取消；
  本机 escrow 与中转快照对账（synced、2 秒无回显 → bet_unsynced 退回），锁定快照 + eog → bets.settle；
- 名人堂单挑：hof_equip / duel / hof_sync，开窗自动押强制单挑注，占有者自动跟注，锁定快照 → fame.resolve；
- 币榜 bal、好友资料 profile、settle digest、组队战报 debrief 的转发；
- `relay_enabled`（配了中转地址就连）与 `sync_enabled`（同步放歌）拆开：关掉同步放歌照样能压注。

只有网易云能精确同步放歌（按歌曲 ID 播放）；其他播放器的人只能看到房间，不跟随。

2.2 flow：中转地址走 config.relay_url（默认官方中转；relay_mode = custom 才用自己填的 party_relay）。
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import queue
import re
import threading
import time
import uuid

from .config import relay_url as config_relay_url

log = logging.getLogger(__name__)

POLL_SECS = 2.0
PING_SECS = 25.0
PARTY_KEEP_PHASES = ("Lobby", "Matchmaking", "ReadyCheck", "ChampSelect", "GameStart", "InProgress", "Reconnect",
                     "WaitingForStats", "PreEndOfGame", "EndOfGame")
PROTO = 2
WINDOW_PHASES = ("ChampSelect", "GameStart", "InProgress")          # 压注窗口（E.7）
POST_PHASES = ("WaitingForStats", "PreEndOfGame", "EndOfGame")      # 结算中 / 已结算
IN_GAME_PHASES = ("GameStart", "InProgress", "Reconnect")
ROUND_RE = re.compile(r"^(\d{1,24}|cs-[0-9a-f]{12})$")
GAME_RE = re.compile(r"^\d{1,24}$")
PID_RE = re.compile(r"^[0-9a-f]{16}$")
MARKETS = ("dmg", "tank", "both")
MSG_MAX = 8192                  # 中转单条消息上限（JS 字符数 = UTF-16 码元）
PROFILE_MAX = 6000              # E.4：profile ≤ 6000 码元
DEBRIEF_MAX = 6000              # E.9b：debrief ≤ 6000 码元
ATTACH_MAX = 64                 # hello 附件每项 ≤ 64 字符（中转截断）
LOCK_FALLBACK_SECS = 150        # InProgress 持续 150 秒且 Live Client 一直不可用 → 发 lock（v6 m12）
UNSYNCED_SECS = 2.0             # 已扣款的注 2 秒没有回显 → bet_unsynced 退回（M5）
BAL_SECS = 60.0                 # bal 每 60 秒（余额变了才发，E.7b）
STALE_ESCROW_SECS = 24 * 3600   # 没拿到 eog 的旧 escrow 超过 24 小时 → 退还（E.7 掉线表）
LOCKED_KEEP = 4                 # 本机保留的锁定快照数
RECV_BATCH = 64                 # _pump 一轮最多读几条中转消息
FULL_DRAIN_ROUNDS = 3           # 连续这么多轮都读满 RECV_BATCH 条也算"读空过"（不让 M5 一直挂起）


class _Out(str):
    """发送队列里的一条消息：本身就是 JSON 字符串（测试 / 旧代码照常 json.loads），另外带上类型和盘口，
    _pump 发出时不用再解析字符串。"""
    kind = ""
    market = ""


def _out(s: str, obj: dict) -> "_Out":
    o = _Out(s)
    o.kind = str(obj.get("type") or "")
    o.market = str(obj.get("market") or "") if o.kind == "bet" else ""
    return o


def load_key(path: str | None) -> str:
    """本机的组排密钥（hello.sk，32 位十六进制）：存在 path（建的时候就是 0600），软件重启后不变，中转凭 pid + sk
    认出"同一台电脑上的同一个账号又连上来了"，踢掉崩溃 / 重启前留下的幽灵连接。只发给中转，不进日志、不上界面。
    path 为 None 或读写失败：只在内存里随机一把（等于以前的行为：重启后要等幽灵超时）。"""
    import os
    if path:
        try:
            with open(path, encoding="ascii") as f:
                k = f.read().strip()
            if re.fullmatch(r"[0-9a-f]{32}", k):
                return k
        except (OSError, ValueError):
            pass
    k = uuid.uuid4().hex
    if path:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as f:
                f.write(k)
        except OSError:
            log.info("组排：密钥文件写不了，本次只用内存里的")
    return k


def room_code(party_id: str) -> str:
    return hashlib.sha256(("seamstress:" + party_id).encode()).hexdigest()[:32]


def relay_ws_url(relay: str, code: str) -> str:
    r = (relay or "").strip().rstrip("/")
    if not r:
        return ""
    if r.startswith("https://"):
        r = "wss://" + r[8:]
    elif r.startswith("http://"):
        r = "ws://" + r[7:]
    elif not r.startswith(("ws://", "wss://")):
        r = "wss://" + r
    return f"{r}/room/{code}"


def setup_fingerprint(cfg, lib, player: str) -> str:
    """把“会影响放什么歌”的设置压成一个短指纹：播放器、各场景开关、各场景能放的歌。"""
    data = {"player": player, "scenes": {}}
    # 不看今天抽到的塔罗（base_*）：塔罗是每个人自己随机抽的，算进来两个人歌单一样也永远"设置不同"
    tracks_of = getattr(lib, "base_tracks", None) or getattr(lib, "scene_tracks", None)
    fb_of = getattr(lib, "base_fallback", None) or getattr(lib, "scene_fallback", None)
    for mid, m in sorted(cfg.moments.items()):
        tracks = sorted(tracks_of(mid)) if lib is not None else []
        fb = list(fb_of(mid) or ()) if lib is not None else []
        data["scenes"][mid] = [bool(m.enabled), tracks, fb]
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def js_len(s: str) -> int:
    """UTF-16 码元数（= 中转 JS 的 msg.length；emoji 计 2）。"""
    return len(str(s).encode("utf-16-le")) // 2


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def fit_profile(prof: dict, limit: int = PROFILE_MAX, rarity=None) -> dict:
    """E.4：profile 消息 ≤ 6000 码元；超了先按稀有度从低到高删 showcase，再截 top_champs。
    rarity(成就 id) -> silver | gold | prism（没有时一律按白银，按原顺序从前往后删）。"""
    prof = copy.deepcopy(prof)
    if js_len(dumps(prof)) <= limit:
        return prof
    rank = {"silver": 0, "gold": 1, "prism": 2}

    def rar(aid):
        try:
            return rank.get(rarity(aid) if rarity else "silver", 0)
        except Exception:
            return 0
    sc = list(prof.get("showcase") or [])
    while sc and js_len(dumps(prof)) > limit:
        sc.remove(min(sc, key=lambda a: (rar(a), sc.index(a))))
        prof["showcase"] = list(sc)
    tc = list(prof.get("top_champs") or [])
    while tc and js_len(dumps(prof)) > limit:
        tc.pop()
        prof["top_champs"] = list(tc)
    for k in ("roles", "name"):
        if js_len(dumps(prof)) > limit and k in prof:
            prof[k] = {} if k == "roles" else str(prof[k])[:16]
    return prof


class PartySync(threading.Thread):
    """后台线程：盯着 party，连中转，收发消息；proto 2 的压注 / 单挑 / 币榜 / 好友接线也在这里（P6）。

    coins = coins.Coins、friends = friends.Friends、hof = postgame.HallOfFame（都可以为 None：只有放歌同步）；
    hub = app.CoinHub（META / coin_allin 的发币），App 接上。`loaded()` = Live Client 的 GameStart 已出现，
    `live_ok()` = Live Client 可用；`on_debrief(msg)` 收到队友的组队战报消息（P8 用）。"""

    def __init__(self, cfg, lib, engine, director, lcu_factory, version: str, connect=None,
                 coins=None, friends=None, hof=None, clock=time.time, key_path: str | None = None):
        super().__init__(daemon=True, name="party")
        self.cfg = cfg
        self.lib = lib
        self.engine = engine
        self.director = director
        self.lcu_factory = lcu_factory
        self.version = version
        self._connect = connect or self._ws_connect
        self.coins = coins
        self.friends = friends
        self.hof = hof
        self.hub = None
        self.titles = None                    # 2.5.0 离线称号：title_cloud.TitleCloud（App 接上；None = 不做）
        self.clock = clock
        self.loaded = lambda: False
        self.live_ok = lambda: False
        self.on_debrief = None
        self.poll_secs = POLL_SECS
        self.me = uuid.uuid4().hex[:12]
        self._sk = load_key(key_path)         # hello.sk：本机密钥（重启不变），中转凭 pid + sk 认出断线 / 重启前的幽灵连接
        self._full_rounds = 0
        self.name = ""
        self.tag = ""
        self.level = 0
        self._puuid = ""                     # 只在内存；对外一律用 pid
        self._puuids: set = set()            # 本进程见过的 puuid（我、lobby、本局 eog；只在内存）：_send 的守卫
        self.me_pid = ""
        self.party_id = ""
        self.party_size = 0
        self.lobby: list[dict] = []          # [{pid, name, tag, level, role}]（puuid 只用来算 pid，不存）
        self.ws = None
        self.ws_url = ""
        self.out: queue.Queue = queue.Queue()
        self.peers: list[dict] = []
        self.leader: str | None = None
        self.error = ""
        self.proto = 0                        # 本进程最近一次握手得到的中转版本（0 = 还没连上过）
        self._halt = threading.Event()
        self._plock = threading.RLock()
        self._next_try = 0.0
        self._backoff = 2.0
        self._last_ping = 0.0
        self._asked_auto = None
        self._sent_fp = None
        # ---- 压注 / 单挑（E.7 / E.11）----
        self.flow = {"game_id": 0, "queue_type": "", "queue_id": None, "mode": "", "timer": None}
        self.round = ""                       # 中转快照给的当前 round（客户端一律采用快照里的 round）
        self.snap: dict | None = None         # 当前 round 的最新快照
        self.locked_snaps: dict = {}          # round -> 最后一个 locked=true 的快照
        self.lock_holds: dict = {}            # round -> 锁定那一刻本机的今日占有记录（结算 resolve 只认这一份）
        self.prev_round = ""                  # 上一次放弃（取消 / 结算完）的 round（round_open.prev）
        self.round_alias: dict = {}           # "cs-…" -> gameId（字符串）
        self.cancelled = False
        self._opened = False                  # 本次窗口已发过 round_open
        self._flow_fresh = False              # 本次窗口已完成一次 _poll_flow（B1：先读本阶段的 gameId 再开盘）
        self._reopen_sent = False             # 本次窗口已用过一次"收到 prev 的快照 → 重发 round_open"兜底
        self._unsynced: dict = {}             # market -> (本机绝对值, 下注时刻)
        self._auto_done: set = set()          # 已自动押过的 (round, title, amount)
        self._sent_hof = None
        self._inprog_since = 0.0
        self._lock_sent = ""
        self._rebind_sent: set = set()
        self.settled_round = ""
        self.last: dict | None = None         # party_view.last（上一局结算）
        self.last_duels: list = []            # 上一局单挑结果（E.11 输出 + 本机补的显示字段）
        self.digests: dict = {}               # round -> {pid: digest}（队友发来的）
        self.my_digest: dict = {}             # gameId -> 本机结算摘要
        # ---- 币榜 / 资料 / 战报 ----
        self.board: dict = {}                 # pid -> {bal, today, day, t, hidden, name}
        self.board_rev = 0
        self.party_rev = 0
        self._stale: dict | None = None       # 断线时的最后一份榜（offline）
        self._bal_sent = None
        self._bal_t = 0.0
        self._profile_sent: set = set()
        self.debriefs: dict = {}              # (round, pid) -> 消息
        self.bal_pre: dict = {}               # pid -> 他下注前最后一条 bal（m13：战报币榜的 before）
        self._my_pre: int | None = None       # 我第一次扣 escrow 之前的余额
        self.settle_ctx: dict = {}            # gameId -> 结算时给组队战报留的上下文（debrief.py 读，最多 4 局）

    # ---------- 对外：开关 ----------
    def stop(self):
        self._halt.set()
        self._close()

    @property
    def relay_enabled(self) -> bool:
        """配了中转地址就连（决定 WebSocket 是否建立、hello/profile/bet/duel/bal 是否收发；E.7 v4 M6）。"""
        return bool(config_relay_url(self.cfg.general))          # 2.2 flow：官方中转或自己的中转

    @property
    def sync_enabled(self) -> bool:
        """同步放歌：只决定是否发 leader/play/stop、是否跟随领队放歌。"""
        return self.relay_enabled and bool(self.cfg.general.get("party_sync", True))

    @property
    def enabled(self) -> bool:      # 2.0.1 的字段名：界面的"组队同步"开关 = 同步放歌
        return self.sync_enabled

    @property
    def connected(self) -> bool:
        return self.ws is not None

    @property
    def role(self) -> str:
        """off / solo（房间里只有自己）/ choose（等大家选）/ leader / follower / unsupported（不是网易云）"""
        if not self.sync_enabled or not self.ws:
            return "off"
        if len(self.peers) < 2:
            return "solo"
        if not self.leader or not any(p["id"] == self.leader for p in self.peers):
            return "choose"
        if self.leader == self.me:
            return "leader"
        return "follower" if self._my_player() == "netease" else "unsupported"

    SPLIT_SECS = 30

    def relay_split(self, role: str | None = None) -> bool:
        """2.2 fix（REVIEW-1 S3）：客户端里已经组了队（≥ 2 人），中转房间里却一直只有自己（≥ 30 秒）→ 队友多半连的是另一个中转
        （一个官方、一个自己的；或者各自的）。界面据此提示"把你的中转地址发给他 / 都改回官方"。"""
        role = role or self.role
        now = self.clock()
        if role == "solo" and self.party_size >= 2 and self.ws is not None:
            if not getattr(self, "_split_t", 0):
                self._split_t = now
            return now - self._split_t >= self.SPLIT_SECS
        self._split_t = 0
        return False

    def state(self) -> dict:
        role = self.role
        lead = next((p for p in self.peers if p["id"] == self.leader), None)
        mine = self.fingerprint()
        return {"enabled": self.enabled, "relay": self.relay_enabled, "connected": bool(self.ws), "role": role,
                "lobby": int(self.party_size or 0), "relay_split": self.relay_split(role),       # 2.2 fix S3
                "me": self.me, "leader": self.leader or "", "leader_name": (lead or {}).get("name", ""),
                "same": len({p.get("setup") for p in self.peers}) <= 1,
                "peers": [{"id": p["id"], "name": p.get("name") or "?", "player": p.get("player", ""),
                           "same": p.get("setup") == mine, "me": p["id"] == self.me} for p in self.peers],
                "error": self.error if self.relay_enabled else "", "party_rev": self.party_rev}

    def choose(self, leader_id: str):
        if self.sync_enabled and any(p["id"] == leader_id for p in self.peers):
            self._send({"type": "leader", "id": leader_id})

    def on_netease(self, pb):
        """音频线程：领队让网易云放了一首歌。"""
        if self.role != "leader" or getattr(pb, "remote", False) or not pb.netease:
            return
        msg = {"type": "play", "scene": pb.cfg.id, "kind": pb.netease[0], "id": str(pb.netease[1]),
               "label": pb.label or ""}
        self._send(msg)

    def on_stop(self, pb):
        """音频线程：领队这边停了。"""
        if self.role != "leader" or getattr(pb, "remote", False):
            return
        self._send({"type": "stop"})

    @property
    def following(self) -> bool:
        return self.role == "follower"

    # ---------- 内部：连接 ----------
    def _my_player(self) -> str:
        return str(self.cfg.general.get("player") or "netease")

    FP_TTL = 3.0                # 指纹缓存秒数：设置 / 歌单改了最多 3 秒后重新报（指纹随曲库变大，每次现算会卡）

    def fingerprint(self) -> str:
        """设置指纹（缓存 FP_TTL 秒）。party 线程每轮、界面每 250 ms 的 state() 都会读；现算一次是 O(曲库)，
        2000 首 × 19 个场景约 8 ms，并且一直占着 GIL，两个人在房间里时界面会一顿一顿的。"""
        now = time.monotonic()
        c = getattr(self, "_fp_cache", None)
        if c is not None and now - c[0] < self.FP_TTL:
            return c[1]
        try:
            fp = setup_fingerprint(self.cfg, self.lib, self._my_player())
        except Exception:
            fp = ""
        self._fp_cache = (now, fp)
        return fp

    def _send(self, obj: dict) -> bool:
        """排队发一条消息；超过 8192 码元的不发（E.7 v4 minor 8：发送前自查）。"""
        s = dumps(obj)
        if any(pu and pu in s for pu in (self._puuid, *self._puuids)):
            # gate P6 条件 4：puuid 永远不出本机（P8 debrief 去掉 key 之外的兜底）；日志只写消息类型
            log.warning("组排：消息 %s 含有 puuid，没有发送", obj.get("type"))
            return False
        if js_len(s) > MSG_MAX:
            log.warning("组排：消息 %s 超过 %d 字符，没有发送", obj.get("type"), MSG_MAX)
            return False
        self.out.put(_out(s, obj))
        return True

    @staticmethod
    def _ws_connect(url: str):
        import websocket   # websocket-client
        ws = websocket.create_connection(url, timeout=6, enable_multithread=True)
        ws.settimeout(0.5)
        return ws

    def _close(self):
        ws, self.ws = self.ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        with self._plock:
            was_following = self.leader and self.leader != self.me and len(self.peers) >= 2
            if ws is not None and self.peers:
                self._stale = {"t": int(self.clock()), "peers": [dict(p) for p in self.peers],
                               "board": copy.deepcopy(self.board)}
            self.peers, self.leader = [], None
            self._opened = False
            self._reopen_sent = False
            self._profile_sent = set()
        if was_following:
            self._release_follow()

    def _release_follow(self):
        if getattr(self.director, "following", False):
            self.director.following = False
            log.info("组队同步：不再跟随，回到自己的设置")

    def run(self):
        lcu = None
        last_poll = 0.0
        while not self._halt.is_set():
            now = time.monotonic()
            try:
                if now - last_poll >= self.poll_secs:
                    last_poll = now
                    if lcu is None:
                        lcu = self.lcu_factory()
                    self._poll_party(lcu)
                    self._ensure_connection(now)
                self.tick()
                if self.ws is not None:
                    self._pump(now)
                else:
                    self._halt.wait(0.3)
            except Exception as e:
                log.info("组队同步出错：%s", e)
                if self.error != "dup_pid":
                    self.error = str(e)[:120]
                self._close()
                self._halt.wait(1.0)

    def _poll_party(self, lcu):
        phase = self.phase
        try:
            lobby = lcu.get("/lol-lobby/v2/lobby")
        except Exception:
            lobby = None
        if isinstance(lobby, dict) and lobby.get("partyId"):
            pid = str(lobby["partyId"])
            members = [m for m in lobby.get("members") or [] if isinstance(m, dict)]
            size = len(members)
            if pid != self.party_id:
                log.info("组队同步：party %s…（%d 人）", pid[:6], size)
            self.party_id, self.party_size = pid, size
            self._set_lobby(members)
        elif phase not in PARTY_KEEP_PHASES and self.party_id:
            # 回到主页 / 关了客户端：party 没了（对局中读不到 lobby 是正常的，保留）
            self.party_id, self.party_size = "", 0
            self.lobby = []
            if self.titles is not None:              # 离线称号：散队了就别再预取
                self.titles.want([])
        if not self.name or not self._puuid:
            try:
                me = lcu.get("/lol-summoner/v1/current-summoner")
                self.name = str(me.get("gameName") or me.get("displayName") or "")[:32]
                self.tag = str(me.get("tagLine") or "")[:16]
                lv = me.get("summonerLevel")
                self.level = int(lv) if isinstance(lv, int) and not isinstance(lv, bool) else 0
                self._set_puuid(str(me.get("puuid") or ""))
            except Exception:
                pass
        if phase in WINDOW_PHASES or phase in POST_PHASES:
            self._poll_flow(lcu, phase)

    def _set_puuid(self, puuid: str):
        """E.1：pid = sha256("seamstress-pid:" + puuid)[:16]；puuid 只留在本机内存。"""
        from .friends import pid as _pid
        if not puuid or puuid == self._puuid:
            return
        self._puuid = puuid
        self._puuids.add(puuid)
        self.me_pid = _pid(puuid)
        if self.titles is not None:
            self.titles.set_me(self.me_pid)
        if self.friends is not None:
            try:
                self.friends.set_me(puuid)
            except Exception:
                log.debug("写 friends.me 失败", exc_info=True)

    def _set_lobby(self, members: list):
        from .friends import pid as _pid
        from .postgame import positions
        rows = []
        for m in members:
            pu = str(m.get("puuid") or "")
            if pu:
                self._puuids.add(pu)
            role = positions.norm(m.get("firstPositionPreference")) or positions.norm(m.get("assignedPosition"))
            lv = m.get("summonerLevel")
            rows.append({"pid": _pid(pu) if pu else "", "name": str(m.get("gameName") or m.get("summonerName") or "")[:32],
                         "tag": str(m.get("gameTag") or m.get("tagLine") or "")[:16],
                         "level": int(lv) if isinstance(lv, int) and not isinstance(lv, bool) else 0, "role": role})
        with self._plock:
            self.lobby = rows
        if self.titles is not None:                  # 离线称号：大厅阶段就把队友的称号取好（结算时不联网）
            room = self.online_pids()                # 在房间里的人自己会报称号，不用去中转查
            self.titles.want([r["pid"] for r in rows if r["pid"] and r["pid"] != self.me_pid and r["pid"] not in room])
        self._remember_tags("lobby", {r["pid"]: r["tag"] for r in rows if r["pid"] and r["tag"]})

    def _peer_tags(self) -> dict:
        """好友 tag 的回退来源（gate P6 裁定 2）：{pid: {"hello": 房间 hello 的 tag, "lobby": lobby gameTag}}。"""
        out: dict = {}
        with self._plock:
            for p in self.proto2_peers():
                if p.get("tag"):
                    out.setdefault(p["pid"], {})["hello"] = str(p["tag"])
            for r in self.lobby:
                if r.get("pid") and r.get("tag"):
                    out.setdefault(r["pid"], {})["lobby"] = str(r["tag"])
        out.pop(self.me_pid, None)
        return out

    def _remember_tags(self, src: str, tags: dict):
        if self.friends is None:
            return
        for p, tg in tags.items():
            if p and p != self.me_pid:
                try:
                    if self.friends.set_tag(p, tg, src):
                        self.party_rev += 1
                except Exception:
                    log.debug("写好友 tag 失败", exc_info=True)

    def _poll_flow(self, lcu, phase: str):
        """gameflow：gameId（round_open.hint / round_alias）、queue.type / queueId / gameMode（窗口的模式边界，
        E.7 Amendment 7 / gate P3 第 4 条）；选人阶段的剩余秒数。"""
        try:
            sess = lcu.get("/lol-gameflow/v1/session")
        except Exception:
            sess = None
        gd = (sess or {}).get("gameData") if isinstance(sess, dict) else None
        if isinstance(gd, dict):
            q = gd.get("queue") if isinstance(gd.get("queue"), dict) else {}
            gid = gd.get("gameId")
            self.flow.update(game_id=int(gid) if isinstance(gid, int) and not isinstance(gid, bool) and gid > 0 else 0,
                             queue_type=str(q.get("type") or ""), queue_id=q.get("id"),
                             mode=str(q.get("gameMode") or (sess.get("map") or {}).get("gameMode") or ""))
        timer = None
        if phase in WINDOW_PHASES:
            self._flow_fresh = True
        if phase == "ChampSelect":
            try:
                cs = lcu.get("/lol-champ-select/v1/session")
                t = ((cs or {}).get("timer") or {}).get("adjustedTimeLeftInPhase")
                timer = max(0, int(t) // 1000) if isinstance(t, (int, float)) else None
                gid = (cs or {}).get("gameId")
                if not self.flow["game_id"] and isinstance(gid, int) and gid > 0:
                    self.flow["game_id"] = gid
            except Exception:
                pass
        self.flow["timer"] = timer

    def _clear_flow(self):
        """B1（gate P6 条件 1 ①）：阶段离开 窗口 ∪ 赛后 时清空 gameflow 的读数，下一局进选人后重新读。"""
        self.flow.update(game_id=0, queue_type="", queue_id=None, mode="", timer=None)
        self._flow_fresh = False

    def _old_gid(self, gid) -> bool:
        """这个 gameId 是不是已经用过的旧 round（上一局 / 已锁定 / 已结算 / 已改名）：不能拿来开盘或 rebind。"""
        g = str(gid or "")
        if not g:
            return True
        return (g in (self.prev_round, self.settled_round) or g in self.locked_snaps
                or g in self.round_alias.values() and self.round_alias.get(self.round) != g)

    def _ensure_connection(self, now: float):
        want = ""
        if self.relay_enabled and self.party_id and self.party_size >= 2:
            want = relay_ws_url(config_relay_url(self.cfg.general), room_code(self.party_id))
        elif self.relay_enabled and self.party_id and self.ws is not None and self.party_size >= 1:
            want = self.ws_url      # 对局中读不到人数：保持已有连接
        if self.ws is not None and want != self.ws_url:
            log.info("组队同步：离开房间")
            self._close()
        if not want or self.ws is not None or now < self._next_try:
            if not want:
                self.error = ""
            return
        if self.error == "dup_pid":
            self.error = ""
        try:
            self.ws = self._connect(want)
        except Exception as e:
            self.error = str(e)[:120] or type(e).__name__
            self._next_try = now + self._backoff
            self._backoff = min(60.0, self._backoff * 2)
            log.info("组队同步：连不上中转（%s），%d 秒后重试", self.error, int(self._backoff))
            return
        self.ws_url, self.error, self._backoff, self._last_ping = want, "", 2.0, now
        while not self.out.empty():
            self.out.get_nowait()
        log.info("组队同步：已连上中转")
        self._stale = None
        self._hello()

    def _equipped(self) -> str:
        if self.coins is None:
            return ""
        try:
            return str(self.coins.fame_state().get("equipped") or "")
        except Exception:
            return ""

    def _hello_key(self) -> tuple:
        """hello 里会变的身份字段：任何一个变了都要重新报（尤其是连上时还没读到账号、pid 为空的情况）。"""
        return (self.fingerprint(), self.me_pid, self.name, self.tag, int(self.level))

    def _hello(self):
        hof = self._equipped()
        key = self._hello_key()
        self._send({"type": "hello", "id": self.me, "name": self.name, "setup": key[0],
                    "player": self._my_player(), "version": self.version,
                    "pid": self.me_pid, "tag": self.tag[:ATTACH_MAX], "level": int(self.level), "proto": PROTO,
                    "hof": hof, "wh": "", "sk": self._sk})
        self._sent_fp = key[0]
        self._sent_key = key
        self._sent_hof = hof

    def _pump(self, now: float):
        ws = self.ws
        # 设置改了 / 拿到了 pid（连上时账号还没读到）/ 名字变了：重新报一次。只比指纹的话，先连上、后读到账号的人
        # 永远是"没有 pid"的旧版样子，队友那边认不出他也开着 Seamstress。
        if getattr(self, "_sent_key", None) != self._hello_key():
            self._hello()
        sent_bet = False
        while True:
            try:
                msg = self.out.get_nowait()
            except queue.Empty:
                break
            ws.send(msg)
            if getattr(msg, "kind", "") == "bet":
                self._bet_sent(msg.market)
        if now - self._last_ping > PING_SECS:
            self._last_ping = now
            ws.send(json.dumps({"type": "ping"}))
        # 一次把已经到了的消息都读完：以前每轮只读一条，客户端（LCU）一慢，中转发来的快照就越积越多、越来越晚
        try:
            base = ws.gettimeout()
        except Exception:
            base = 0.5
        try:
            for i in range(RECV_BATCH):
                if i == 1:
                    ws.settimeout(0.01)
                try:
                    data = ws.recv()
                except Exception as e:
                    if type(e).__name__ in ("WebSocketTimeoutException", "TimeoutError", "timeout"):
                        self._drained_t = self.clock()   # 读空了：这一刻之前到的回显都已经处理过
                        self._full_rounds = 0
                        break
                    raise
                if not data:
                    raise ConnectionError("中转断开了")
                try:
                    self._on_msg(json.loads(data))
                except (ValueError, TypeError):
                    pass
            else:                                        # 这一轮读满了还没读空（消息很多）：连续几轮读满也算读空过
                self._full_rounds += 1
                if self._full_rounds >= FULL_DRAIN_ROUNDS:
                    self._drained_t = self.clock()
                    self._full_rounds = 0
        finally:
            if self.ws is ws:
                try:
                    ws.settimeout(base)
                except Exception:
                    pass

    # ---------- 收消息 ----------
    def _on_msg(self, d: dict):
        if not isinstance(d, dict):
            return
        t = d.get("type")
        if t == "peers":
            self._on_peers(d)
        elif t == "leader":
            with self._plock:
                self.leader = d.get("id") or None
            lead = next((p for p in self.peers if p["id"] == self.leader), {})
            log.info("组队同步：统一使用【%s】的设置", lead.get("name") or "?")
            self._after_change(new_peer=True)
        elif t == "play" and self.role == "follower" and d.get("from") == self.leader:
            self._follow_play(d)
        elif t == "stop" and self.role == "follower" and d.get("from") == self.leader:
            log.info("组队同步：领队停了")
            self.engine.stop_music(notify=False)
        elif t == "bet_snapshot":
            self._on_snapshot(d)
        elif t == "bet_err":
            self._on_bet_err(d)
        elif t == "hello_err":
            log.warning("组排：中转拒绝了 hello（%s）——同一个账号在房间里已经有一个 Seamstress", d.get("reason"))
            self.error = "dup_pid"
            self._next_try = time.monotonic() + 30.0          # 先别反复重连（对方还在房间里）
        elif t == "hof_sync":
            self._on_hof_sync(d)
        elif t == "bal":
            self._on_bal(d)
        elif t == "profile":
            self._on_profile(d)
        elif t == "settle":
            self._on_settle_msg(d)
        elif t == "debrief":
            self._on_debrief(d)

    def _on_peers(self, d: dict):
        with self._plock:
            before = {p.get("pid") or p["id"] for p in self.peers}
            self.peers = [p for p in d.get("peers") or [] if isinstance(p, dict) and p.get("id")]
            self.leader = d.get("leader") or None
            self.proto = PROTO if d.get("proto") == PROTO else 1
            now_ids = {p.get("pid") or p["id"] for p in self.peers}
            new_peer = bool(now_ids - before - {self.me, self.me_pid})
            gone = {p for p in self.board if p not in {q.get("pid") for q in self.peers}}
            for p in gone:
                self.board.pop(p, None)
            if gone or new_peer:
                self.board_rev += 1
            self.party_rev += 1
        self._remember_tags("hello", {p["pid"]: p["tag"] for p in self.proto2_peers() if p.get("tag")})
        if self.titles is not None:                  # 离线称号的兜底：房间里见过的称号（7 天）
            self.titles.seen([{"pid": p["pid"], "hof": p.get("hof") or ""} for p in self.proto2_peers() if p["pid"] != self.me_pid])
        names = "、".join(p.get("name") or "?" for p in self.peers)
        log.info("组队同步：房间里 %d 人（%s）", len(self.peers), names)
        self._after_change(new_peer=new_peer)
        if self.proto == PROTO and self.me_pid:
            first = not self._profile_sent
            if new_peer or first:
                self._send_profile()
                self._send_bal(force=True)
            if first:
                self.send_holds()          # 中转清房（deleteAll）后由占有者重发 hof_sync（minor 9）
            if not self._profile_sent:
                self._profile_sent = {""}

    def _after_change(self, new_peer: bool):
        role = self.role
        if role == "choose":
            # 大家设置一样（都用网易云）：不用问，ID 最小的人自动当领队
            fps = {p.get("setup") for p in self.peers}
            ok = [p for p in self.peers if p.get("player") == "netease"]
            if len(fps) == 1 and ok:
                pick = min(p["id"] for p in ok)
                if pick == self.me and self._asked_auto != tuple(sorted(p["id"] for p in self.peers)):
                    self._asked_auto = tuple(sorted(p["id"] for p in self.peers))
                    self.choose(self.me)
        if role == "follower":
            if not getattr(self.director, "following", False):
                self.director.following = True
                lead = next((p for p in self.peers if p["id"] == self.leader), {})
                log.info("组队同步：跟随【%s】放歌", lead.get("name") or "?")
        else:
            self._release_follow()
        if role == "leader" and new_peer:
            # 有新人进来 / 刚当上领队：把正在放的歌告诉大家
            pb = self.engine.current
            if pb and not pb.stopping and pb.netease:
                self.on_netease(pb)

    def _follow_play(self, d: dict):
        kind, nid = str(d.get("kind") or ""), str(d.get("id") or "")
        if kind not in ("song", "playlist") or not nid.isdigit():
            return
        log.info("组队同步：跟着领队放「%s」", d.get("label") or nid)
        self.engine.play_remote(str(d.get("scene") or ""), kind, nid, str(d.get("label") or "")[:120])

    # ---------- 房间成员 ----------
    @property
    def phase(self) -> str:
        return str(getattr(self.director, "phase", "None") or "None")

    def proto2_peers(self) -> list:
        """房间里 proto 2 且有 pid 的人（含我）。"""
        return [p for p in self.peers if p.get("pid") and PID_RE.match(str(p["pid"])) and p.get("proto") == PROTO]

    def online_pids(self) -> set:
        return {p["pid"] for p in self.proto2_peers()}

    def _names(self) -> dict:
        n = {r["pid"]: r["name"] for r in self.lobby if r.get("pid")}
        for p in self.proto2_peers():
            n.setdefault(p["pid"], p.get("name") or "")
        if self.me_pid:
            n.setdefault(self.me_pid, self.name)
        return n

    # ---------- 压注窗口（E.7 / A.4 #2 Amendment 7）----------
    def window_reason(self, ignore_disabled: bool = False) -> str:
        """`closed` 的 reason（按 A.4 #2 Amendment 7 的顺序）；"" = 窗口条件都满足。单挑与 bets_enabled 无关
        （ignore_disabled=True）。"""
        from . import bets
        if not ignore_disabled and not self.cfg.general.get("bets_enabled", True):
            return "disabled"
        if not self.relay_enabled:
            return "no_relay"
        if self.ws is None:
            # 基线 bug #6：只有在组排房间里（≥ 2 人）才连中转。没进房间 = 本来就不连，不是"断开 / 重连中"，按"只有你"算
            if not (self.party_id and self.party_size >= 2):
                return "solo"
            return "offline"
        if self.proto == 1:
            return "old_relay"
        if not self.party_id or len(self.peers) < 2:
            return "solo"
        if len(self.proto2_peers()) < 2 or not self.me_pid:
            return "not_party"
        if self.phase not in WINDOW_PHASES:
            return "phase"
        if bets.mode_reason(self.flow.get("mode") or "", self.flow.get("queue_type") or "", self.flow.get("queue_id")):
            return "mode"
        return ""

    def _round_locked(self, rnd: str) -> bool:
        return bool(rnd) and rnd in self.locked_snaps

    def bet_state(self) -> tuple[str, str]:
        """(state, reason)：settled | settling | locked | cancelled | open | closed（A.4 #2 Amendment 7）。"""
        ph = self.phase
        r = self.round
        if r and ph in POST_PHASES and self.settled_round == r:
            return "settled", ""
        if r and ph in POST_PHASES and self._round_locked(r):
            return "settling", ""
        if r and self._round_locked(r):
            return "locked", ""
        if self.cancelled:
            return "cancelled", ""
        why = self.window_reason()
        return ("open", "") if not why else ("closed", why)

    # ---------- 后台节拍：round_open / 取消 / lock / 对账 / 自动单挑 / bal ----------
    def tick(self):
        """party 线程每次循环调一次（测试可以直接调）。"""
        now = self.clock()
        ph = self.phase
        if ph not in WINDOW_PHASES and ph not in POST_PHASES and ph != "Reconnect":
            if self.flow.get("game_id") or self._flow_fresh:
                self._clear_flow()
        if self.coins is None:
            return
        self._note_pre()
        try:
            # 阶段离开窗口（锁定前）→ 取消；结算完 / 回到大厅 → 放下这一 round
            if ph not in WINDOW_PHASES and ph not in POST_PHASES and ph != "Reconnect":
                if self.round and self.round != self.settled_round and not self._round_locked(self.round):
                    self.cancel(self.round, "phase")
                elif self.round:
                    with self._plock:
                        self.prev_round, self.round, self.snap = self.round, "", None
                self._opened = False
                self._reopen_sent = False
                self._inprog_since = 0.0
                if ph in ("Lobby", "Home", "None") and self.cancelled:
                    self.cancelled = False
                    self.party_rev += 1
            if ph in WINDOW_PHASES and not self.window_reason(ignore_disabled=True):
                if not self._opened and self._flow_fresh:       # B1 ①：先完成本阶段的一次 _poll_flow
                    self._opened = True
                    hint = str(self.flow.get("game_id") or "") if self.flow.get("game_id") else ""
                    if hint == self.prev_round or self._old_gid(hint):
                        hint = ""                                 # hint == prev（陈旧 gameId）→ 让中转发 cs-
                    self._send({"type": "round_open", "hint": hint, "prev": self.prev_round})
                self._maybe_rebind()
                self._maybe_lock(now)
                self._check_unsynced(now)
                self._auto_duel()
            self._sync_hof()
            self._stale_escrow(now)
            if now - self._bal_t >= BAL_SECS:
                self._send_bal()
        except Exception:
            log.warning("组排节拍出错", exc_info=True)

    def _maybe_rebind(self):
        r, gid = self.round, self.flow.get("game_id") or 0
        if not self._flow_fresh or self._old_gid(gid):    # B1 ①：只用本阶段读到的、不是旧 round 的 gameId
            return
        if r.startswith("cs-") and gid:
            self.round_alias[r] = str(gid)
            if r not in self._rebind_sent:
                self._rebind_sent.add(r)
                self._send({"type": "bet_rebind", "old": r, "new": str(gid)})

    def _maybe_lock(self, now: float):
        r = self.round
        if not r or self._round_locked(r) or self._lock_sent == r:
            return
        ph = self.phase
        if ph == "InProgress":
            if not self._inprog_since:
                self._inprog_since = now
        else:
            self._inprog_since = 0.0
        go = bool(self.loaded())
        if not go and ph == "InProgress" and not self.live_ok() and now - self._inprog_since >= LOCK_FALLBACK_SECS:
            go = True
        if go:
            self._lock_sent = r
            self._send({"type": "lock", "round": r})

    def _bet_sent(self, m: str):
        """M5 的 2 秒从这条注真正发出去算（不是从排队算）：party 线程被慢的客户端卡住时，注可能在队列里等了好几秒。"""
        if m in self._unsynced:
            want, _t = self._unsynced[m]
            self._unsynced[m] = (want, self.clock())

    def _check_unsynced(self, now: float):
        """M5：已扣款的注 2 秒没有回显 → 退回差额（bet_unsynced），并重发一次本机认为的绝对值。"""
        if not self._unsynced or not self.round:
            return
        mine = self._snap_mine()
        esc = self.coins.escrow_view()
        for m, (want, t) in list(self._unsynced.items()):
            if mine.get(m, 0) >= want:
                self._unsynced.pop(m, None)
                continue
            # 从真正发出去、并且之后已经把中转的回显读空过 2 秒算起：party 线程被慢的客户端卡住时，
            # 注可能还没发出去 / 回显还在 socket 里没读，不能当成"没有送达"退回（否则本机退了、中转却记着这笔注）
            ref = t
            if now - ref < UNSYNCED_SECS:
                continue
            if self.ws is not None and getattr(self, "_drained_t", 0.0) < ref + UNSYNCED_SECS:
                continue
            self._unsynced.pop(m, None)
            if esc.get("round") != self.round:
                continue
            diff = int(esc.get(m, 0) or 0) - mine.get(m, 0)
            if diff > 0:
                got = self.coins.unstake(self.round, m, diff)
                log.info("组排：%s 盘 %d 没有送达中转，已退回", m, got)
                left = int(self.coins.escrow_view().get(m, 0) or 0)
                if left > 0:
                    self._send({"type": "bet", "round": self.round, "market": m, "amount": left})
                self.party_rev += 1
                self._hub_settle()

    def _stale_escrow(self, now: float):
        """E.7 掉线表：escrow 对应的局没拿到 eog、超过 24 小时 → 退还本金（可能与他人账面不一致，已接受）。"""
        esc = self.coins.escrow_view()
        rnds = {x for x in (esc.get("round"), (esc.get("duel") or {}).get("round")) if x}
        for r in rnds:
            if r == self.round:
                continue
            t = int(esc.get("t", 0) or 0)
            if t and now - t > STALE_ESCROW_SECS:
                log.info("组排：round %s 超过 24 小时没有结算，退还本金", r)
                self.coins.cancel_round(r)
                self.coins.lock_holds_drop(r)
                self._hub_settle()

    def _hub_settle(self):
        if self.hub is not None:
            try:
                self.hub.settle()
            except Exception:
                log.debug("META 出错", exc_info=True)

    # ---------- 快照 ----------
    def _on_snapshot(self, d: dict):
        rnd = str(d.get("round") or "")
        if not ROUND_RE.match(rnd):
            return
        cancel = ""
        first_lock = bool(d.get("locked")) and rnd not in self.locked_snaps and rnd not in self.lock_holds
        if first_lock and self.coins is not None and self.coins.lock_holds_get(rnd) is not None:
            first_lock = False                  # 重启前已经落盘：以落盘的那一份为准，不用现在的记录覆盖
        holds_now = self._holds_today() if first_lock and self.coins is not None else None
        with self._plock:
            if d.get("locked"):
                self.locked_snaps[rnd] = d
                while len(self.locked_snaps) > LOCKED_KEEP:
                    self.locked_snaps.pop(next(iter(self.locked_snaps)))
                if holds_now is not None:
                    # 先结算的队友会把本局的新占有者经 hof_sync 发过来；本局 resolve 必须用锁定时的占有记录，
                    # 否则后结算的客户端会把本局赢家当成占有者，单挑消失（各端结果不一致）
                    self.lock_holds[rnd] = holds_now
                    while len(self.lock_holds) > LOCKED_KEEP:
                        self.lock_holds.pop(next(iter(self.lock_holds)))
        if holds_now is not None:
            self.coins.lock_holds_put(rnd, holds_now)        # P7 条件 2：落盘，重启后 resolve 仍用这一份
        with self._plock:
            if rnd == self.round:
                self.snap = d
            elif self.round and (d.get("rebind") == self.round or self.round_alias.get(self.round) == rnd):
                old = self.round                                         # bet_rebind：不是取消
                self.round_alias[old] = rnd
                self.coins.rebind(old, rnd)
                if old in self.lock_holds:
                    self.lock_holds[rnd] = self.lock_holds.pop(old)
                self._unsynced = {}
                self.round, self.snap = rnd, d
                log.info("组排：临时 round 换成 gameId")
            elif (self._opened and self.phase in WINDOW_PHASES and not self._round_locked(self.round)
                  and rnd != self.prev_round):
                if self.round:
                    cancel = self.round                                  # 中转的 round 变了（不是 rebind）
                else:
                    self.round, self.snap, self.cancelled = rnd, d, False
            else:
                # B1 ③：开了窗还没有 round，中转却回了上一局（prev）→ 重发一次 round_open{hint:"", prev}
                if (self._opened and not self.round and rnd == self.prev_round and not self._reopen_sent
                        and self.phase in WINDOW_PHASES):
                    self._reopen_sent = True
                    self._send({"type": "round_open", "hint": "", "prev": self.prev_round})
                return
            self.party_rev += 1
        if cancel:
            self.cancel(cancel, "round")
            with self._plock:
                if not self.round and self._opened:
                    self.round, self.snap, self.cancelled = rnd, d, False
        self._check_unsynced(self.clock())
        self._auto_duel()

    def _on_bet_err(self, d: dict):
        log.info("组排：中转拒绝了这次下注（%s）", d.get("reason"))
        if d.get("reason") == "round" and self._opened and self.phase in WINDOW_PHASES:
            self._send({"type": "round_open", "hint": "", "prev": ""})   # 取一次最新快照

    def _snap_mine(self) -> dict:
        b = ((self.snap or {}).get("bets") or {}).get(self.me_pid) or {}
        from .bets import clamp_stake
        return {m: clamp_stake(b.get(m)) for m in MARKETS}

    # ---------- 取消（E.7 取消规则 v4 / v6 B1）----------
    def cancel(self, rnd: str, why: str = ""):
        """锁定前离开窗口 / 中转快照换了 round：本机退还该 round 的压注 + 单挑注（借款注销），状态 cancelled，
        并对每个有注的盘口发 bet{amount:0}、单挑发 duel{amount:0}，让中转删掉旧记录（只删不切换 cur）。"""
        if not rnd or self.coins is None:
            return
        snap_mine = self._snap_mine() if self.snap and self.snap.get("round") == rnd else {}
        snap_duels = {t for t, v in ((self.snap or {}).get("duels") or {}).items() if self.me_pid in (v or {})}
        res = self.coins.cancel_round(rnd)
        self.coins.lock_holds_drop(rnd)
        markets = set(res["bets"]) | {m for m, v in snap_mine.items() if v > 0}
        for m in MARKETS:
            if m in markets:
                self._send({"type": "bet", "round": rnd, "market": m, "amount": 0})
        titles = set(snap_duels) | ({res["duel"]["title"]} if res.get("duel") else set())
        for t in sorted(x for x in titles if x):
            self._send({"type": "duel", "round": rnd, "title": t, "amount": 0, "rematch": False})
        with self._plock:
            self.prev_round = rnd
            if self.round == rnd:
                self.round, self.snap = "", None
            self._unsynced = {}
            self.cancelled = True
            self.party_rev += 1
        log.info("组排：round 已取消（%s），注已退还", why or "?")
        self._hub_settle()
        self._send_bal()

    # ---------- 下注（A.4 #3 #4）----------
    def _check_open(self):
        from .coins import CoinError as ApiError      # 与 app.ApiError 同形，envelope 两个都认
        if not self.relay_enabled:
            raise ApiError("closed")
        if self.ws is None:
            raise ApiError("offline" if self.party_id and self.party_size >= 2 else "closed")   # 和 window_reason 一致（基线 bug #6）
        if self.proto == 1:
            raise ApiError("old_relay")
        st, _ = self.bet_state()
        if st in ("locked", "settling", "settled"):
            raise ApiError("locked")
        if st != "open" or not self.round:
            raise ApiError("closed")

    @staticmethod
    def _check_add(market, add, have: int):
        from . import coins as C
        from .coins import CoinError as ApiError      # 与 app.ApiError 同形，envelope 两个都认
        if market not in MARKETS or isinstance(add, bool) or not isinstance(add, int) or add <= 0:
            raise ApiError("bad_amount")
        if have + add < C.MIN_STAKE:
            raise ApiError("bad_amount")
        if have + add > C.MAX_STAKE:
            raise ApiError("max_stake")

    def _stakes(self, market: str) -> dict:
        """该盘口的 {pid: 本金}：快照里的人 + 本机 escrow（还没回显的也算我的）。"""
        from .bets import clamp_stake
        out = {p: clamp_stake((b or {}).get(market)) for p, b in ((self.snap or {}).get("bets") or {}).items()}
        esc = self.coins.escrow_view()
        if esc.get("round") == self.round and self.me_pid:
            out[self.me_pid] = max(out.get(self.me_pid, 0), int(esc.get(market, 0) or 0))
        return {p: s for p, s in out.items() if s > 0}

    def bet_preview(self, market, add) -> dict:
        """A.4 #3：先按 bet_place 的规则校验 add（E.7 Amendment 7 / gate P3 第 8 条），再用 bets.preview。"""
        from . import bets
        st = self._stakes(market) if market in MARKETS else {}
        self._check_add(market, add, st.get(self.me_pid, 0))
        out = bets.preview(st, self.me_pid, market, add, self._names())
        bal = self.coins.balance
        out["borrow"] = max(0, add - bal)
        out["loan_room"] = self.coins.loan_room(self.round)
        return out

    def bet_place(self, market, add, borrow=False) -> dict:
        """A.4 #4：offline / old_relay 时直接报错、不扣款（M5）；扣进 escrow 后发 bet（该盘绝对值）。"""
        self._check_open()
        have = self._stakes(market).get(self.me_pid, 0) if market in MARKETS else 0
        self._check_add(market, add, have)
        if not self.cfg.general.get("loan_confirm", True):
            borrow = True                       # 关掉借款确认：余额不够时自动借（仍有上限）
        before = self.coins.balance
        self._note_pre()                         # m13：第一次扣 escrow 之前的余额
        rnd = self.round
        res = self.coins.take_stake(rnd, market, int(add), borrow=bool(borrow))
        total = int(self.coins.escrow_view().get(market, 0) or 0)
        with self._plock:
            self._unsynced[market] = (total, self.clock())
            self.party_rev += 1
        self._send({"type": "bet", "round": rnd, "market": market, "amount": total})
        if res["balance"] == 0 and before >= 100 and self.hub is not None:      # coin_allin（titles.EXTERNAL）
            try:
                self.hub.allin()
            except Exception:
                log.debug("coin_allin 出错", exc_info=True)
        self._hub_settle()
        return {"balance": self.coins.balance, "loan": res["loan"], "view": self.party_view()}

    # ---------- 单挑（E.11）----------
    def _holds_today(self) -> dict:
        from . import fame
        return fame.holds_today(self.coins.fame_state().get("holds") or {}, self.coins.day())

    def _holds_at_lock(self, rnd: str, gid: str) -> dict:
        """结算用的占有记录：锁定那一刻的快照（内存 → coins.json `fame.lock_holds`，P7 条件 2）；
        都没有才用当前记录，但去掉本局及以后的 gameId。"""
        with self._plock:
            h = self.lock_holds.get(rnd, self.lock_holds.get(gid))
        if h is not None:
            return dict(h)
        if self.coins is not None:
            for r in (rnd, gid):
                h = self.coins.lock_holds_get(r) if r else None
                if h is not None:
                    return h
        try:
            g = int(gid)
        except (TypeError, ValueError):
            return self._holds_today()
        return {t: r for t, r in self._holds_today().items() if int((r or {}).get("round", -1)) < g}

    def _equip_now(self, snap: dict | None = None) -> dict:
        """快照里的 equip（锁定时冻结），只取房间里 proto 2 的人；我自己的用本机装备（中转可能还没收到 hof_equip）。"""
        snap = snap if snap is not None else self.snap
        eq = dict((snap or {}).get("equip") or {})
        if snap is None:
            eq = {p["pid"]: p.get("hof") or "" for p in self.proto2_peers()}
        if self.me_pid and not (snap or {}).get("locked"):
            eq[self.me_pid] = self._equipped()
        return {p: t for p, t in eq.items() if p}

    def _states(self, snap: dict | None = None) -> dict:
        from . import fame
        snap = snap if snap is not None else self.snap
        duels = {t: v for t, v in ((snap or {}).get("duels") or {}).items() if isinstance(v, dict)}
        return fame.resolve(self._equip_now(snap), self._holds_today(), duels)

    def _auto_duel(self):
        """开窗自动押强制单挑注（contested）：min(基础注, 余额)；占有者被挑战时自动跟注 min(X, 余额)。
        `bets_enabled=false` 或余额 0 → 注 0，照样参加争夺（0 注不发 duel 消息：中转只记 amount > 0）。"""
        from . import coins as C
        from . import fame
        r = self.round
        if not r or not self.me_pid or self._round_locked(r) or not self.snap or self.coins is None:
            return
        if self.window_reason(ignore_disabled=True):
            return
        states = self._states()
        if states.get(self.me_pid) != "contested":
            return
        title = self._equip_now().get(self.me_pid, "")
        enabled = bool(self.cfg.general.get("bets_enabled", True))
        esc = self.coins.escrow_view().get("duel") or {}
        have = int(esc.get("amount", 0) or 0) if esc.get("round") == r else 0
        if esc.get("round") == r and esc.get("title") != title:
            return                                         # 同一 round 换了称号：本局不再改（locked）
        bal = self.coins.balance + have
        hold = self._holds_today().get(title) or {}
        if hold.get("pid") == self.me_pid:
            x = max([int((v or {}).get("amount", 0) or 0) for p, v in ((self.snap.get("duels") or {}).get(title) or {}).items()
                     if p != self.me_pid and (v or {}).get("rematch")] + [0])
            amt = min(x, bal, C.MAX_STAKE) if enabled else 0
        else:
            amt = fame.auto_stake(title, bal, enabled)
        key = (r, title, amt)
        if key in self._auto_done or amt < have:
            return
        self._auto_done.add(key)
        try:
            self.coins.duel_stake(r, title, amt)
        except Exception as e:
            log.info("组排：自动单挑注没押上（%s）", getattr(e, "code", e))
            return
        if amt > 0:
            self._send({"type": "duel", "round": r, "title": title, "amount": amt, "rematch": False})
        self.party_rev += 1
        self._hub_settle()

    def send_duel(self, rnd: str, title: str, amount: int, rematch: bool):
        """fame_rematch（CoinHub）扣完款以后调用：把重赛注发到中转。"""
        if amount > 0:
            self._send({"type": "duel", "round": str(rnd), "title": str(title), "amount": int(amount),
                        "rematch": bool(rematch)})
        self.party_rev += 1

    def _sync_hof(self):
        """装备变了 → hof_equip（锁定后也可以换，结算只认锁定快照里的 equip）。"""
        if self.ws is None or self.proto != PROTO or not self.me_pid:
            return
        hof = self._equipped()
        if hof != self._sent_hof:
            self._sent_hof = hof
            self._send({"type": "hof_equip", "hof": hof})
            self.party_rev += 1

    def _on_hof_sync(self, d: dict):
        """收到占有记录：按 (day, title) 取 gameId 最大的合并进本机 coins.json.fame.holds（以本机为准，minor 9）。"""
        from . import fame
        if self.coins is None:
            return
        day = str(d.get("day") or "")
        rows = [h for h in d.get("holds") or [] if isinstance(h, dict)]
        if not day or not rows:
            return

        try:                                      # 先在拷贝上试：没有新东西就不落盘（每次重连 / 进房都会收到一遍）
            probe = (self.coins.fame_state() or {}).get("holds") or {}         # fame_state 已经是拷贝
            if not any(fame.merge_hold(probe, day, str(h.get("title") or ""), h)
                       for h in rows[:16] if str(h.get("title") or "")):
                return
        except Exception:
            log.debug("预检占有记录失败", exc_info=True)

        def fn(f):
            ch = False
            hs = f.setdefault("holds", {})
            for h in rows[:16]:
                t = str(h.get("title") or "")
                if t:
                    ch = fame.merge_hold(hs, day, t, h) or ch
            f["holds"] = fame.prune_holds(hs, self.coins.day())
            return ch
        try:
            if self.coins.fame_tx(fn):
                self.party_rev += 1
        except Exception:
            log.debug("合并占有记录失败", exc_info=True)

    def send_holds(self, force: bool = False):
        """把我今天的占有记录（我是占有者的）发给房间（hof_sync；新进房的人也会从中转拿到）。"""
        if self.coins is None or not self.me_pid:
            return
        day = self.coins.day()
        mine = [{"title": t, "pid": h["pid"], "round": int(h["round"]), "stake": int(h.get("stake", 0))}
                for t, h in sorted(self._holds_today().items()) if h.get("pid") == self.me_pid]
        if mine or force:
            self._send({"type": "hof_sync", "day": day, "holds": mine[:16]})

    # ---------- 赛后结算（E.7 第 6 步 / E.11 / Amendment 7 gate P3 / P5）----------
    # ---------- 组队战报的币榜 before（E.9b §7，m13）----------
    def _note_pre(self):
        """我身上没有任何注时，记下当前余额（= 下一次扣 escrow 之前的余额）。"""
        if self.coins is None:
            return
        esc = self.coins.escrow_view()
        if not any(int(esc.get(m, 0) or 0) > 0 for m in MARKETS) and not esc.get("duel"):
            self._my_pre = int(self.coins.balance)

    def _staked(self, pid: str) -> bool:
        """这个人在当前 round 的快照里有注（压注或单挑）。"""
        snap = self.snap or {}
        b = (snap.get("bets") or {}).get(pid) or {}
        if any(int((b or {}).get(m, 0) or 0) > 0 for m in MARKETS if isinstance(b, dict)):
            return True
        return any(int(((v or {}).get(pid) or {}).get("amount", 0) or 0) > 0
                   for v in (snap.get("duels") or {}).values() if isinstance(v, dict))

    def _duo_now(self, pids) -> dict:
        """{pid: {"games","wins","wr","affinity","streak"}}，读 friends.json 当前值（不是好友 → 0）。"""
        from .friends import affinity
        out = {}
        wr = self._wr_me()
        for fp in pids:
            f = self.friends.get(fp) if self.friends is not None and fp else None
            d = (f or {}).get("duo") or {}
            g, w = int(d.get("games", 0) or 0), int(d.get("wins", 0) or 0)
            out[fp] = {"games": g, "wins": w, "wr": round(w / g, 3) if g else 0.0,
                       "affinity": affinity(g, w, wr)[0], "streak": int(d.get("cur_streak", 0) or 0)}
        return out

    def _match_round(self, gid: str) -> str:
        """锁定快照的 round 只要等于 eog gameId，或等于它在 round_alias 里对应的 cs-…，就算匹配。"""
        cands = [self.round] + list(self.locked_snaps)
        for r in cands:
            if r and (r == gid or self.round_alias.get(r) == gid):
                return r
        esc = self.coins.escrow_view() if self.coins is not None else {}
        for r in (esc.get("round"), (esc.get("duel") or {}).get("round")):
            if r and (r == gid or self.round_alias.get(r) == gid):
                return r
        # round_alias 最晚在 eog 时写入：当前的临时 round 还没对上 gameId → 就是这一局
        for r in (self.round, esc.get("round"), (esc.get("duel") or {}).get("round")):
            if r and r.startswith("cs-") and r not in self.round_alias:
                self.round_alias[r] = gid
                return r
        return ""

    def settle_game(self, rep) -> dict:
        """PostGame.handle 在 HallOfFame.record 之前调用（rep 已 mark_party / assign_titles）。顺序（Amendment 7
        gate P3 / P5）：`Report.peers` → Friends.record_game → bets.settle → Coins.settle_round(finish=False) →
        fame.apply_result → round 级收尾 → Friends.record_pairs（只在本机 escrow 真的结掉时、每个 round 一次）。
        结果写进 rep.bets / rep.duels / rep.fame（进 game_detail）；然后发 settle / hof_sync / bal。"""
        from . import bets, fame
        out = {"round": "", "bets": None, "duels": []}
        if self.coins is None:
            return out
        gid = str(getattr(rep, "game_id", "") or "")
        cur = {str(getattr(p, "puuid", "") or "") for p in rep.players} - {""}
        if len(self._puuids) > 200:                    # 长时间运行：只留我和本局 eog 的
            self._puuids = {self._puuid} - {""}
        self._puuids |= cur
        me_line = next((p for p in rep.players if p.me), None)
        me = self.me_pid or (bets.default_pid_of(me_line) if me_line is not None else "")
        if not gid or not me:
            return out
        self._note_pre()
        if self._my_pre is None:                 # 本进程还没在无注时看过余额：余额 + escrow 里的本金
            esc = self.coins.escrow_view()
            self._my_pre = int(self.coins.balance) + sum(int(esc.get(m, 0) or 0) for m in MARKETS) + \
                int((esc.get("duel") or {}).get("amount", 0) or 0)
        mate_pids = [bets.default_pid_of(p) for p in bets.side(rep) if p.party and not p.me]
        mate_pids = [x for x in mate_pids if x]
        duo_before = self._duo_now(mate_pids)
        duo_seen: list = []
        with self._plock:
            rnd = self._match_round(gid)
            snap = self.locked_snaps.get(rnd) if rnd else None
            online = self.online_pids()
        # 离线称号撞车时按「锁定那一刻」的占有者判（本局单挑结算之前；所有客户端一致）
        holds_off = self._holds_at_lock(rnd, gid) if self.titles is not None else {}
        # ---- 房间 peers = 锁定快照里的人 ∪ 赛后在线者（E.1）；好友 ----
        peers = set(online)
        if snap:
            peers |= set(snap.get("bets") or {}) | set(snap.get("equip") or {})
            for v in (snap.get("duels") or {}).values():
                peers |= set(v or {})
        peers.discard("")
        rep.peers = peers
        if self.friends is not None:
            try:
                ver = {p["pid"]: p.get("version", "") for p in self.proto2_peers()}
                duo_seen = self.friends.record_game(rep, peers, self._wr_me(), ver=ver, tags=self._peer_tags()) or []
            except Exception:
                log.warning("记录好友出错", exc_info=True)
        if rnd and rnd != gid:
            self.round_alias[rnd] = gid
            self.coins.rebind(rnd, gid)             # 本机 escrow / 流水一律按 eog gameId（holds / game_detail 同）
        esc = self.coins.escrow_view()
        have_bets = esc.get("round") == gid and any(int(esc.get(m, 0) or 0) > 0 for m in MARKETS)
        have_duel = (esc.get("duel") or {}).get("round") == gid
        snap_g = dict(snap, round=gid) if snap else None
        my_pairs: list = []
        # ---- 压注（E.7 第 1–6 步）----
        res = None
        if snap_g and snap_g.get("bets"):
            res = bets.settle(snap_g, rep, None)
        elif have_bets:                             # 没有锁定快照 → 本局全部退还（只有我自己的注）
            res = bets.settle({"round": gid, "locked": False,
                               "bets": {me: {"name": self.name, **{m: int(esc.get(m, 0) or 0) for m in MARKETS}}}}, rep, None)
        if res is not None and not res["markets"]:
            res = None
        if have_bets:
            snap_me = ((snap_g or {}).get("bets") or {}).get(me) or {}
            for m in MARKETS:                       # 结算只认锁定快照：本地多出来的部分退回（bet_unsynced，M5）
                local = int(self.coins.escrow_view().get(m, 0) or 0)
                extra = local - bets.clamp_stake(snap_me.get(m)) if snap_g else 0
                if extra > 0:
                    self.coins.unstake(gid, m, extra)
                elif extra < 0:
                    log.warning("组排：锁定快照里我的 %s 注比本机多 %d（本人只按本地 escrow 入账）", m, -extra)
            mine = bets.mine(res or {}, me)
            if self.coins.escrow_view().get("round") == gid:
                self.coins.settle_round(gid, mine["deltas"], mine["fees"], void=res is None, finish=not have_duel)
            if res:
                my_pairs += bets.my_pairs(res, me)
        rep.bets = res
        # ---- 单挑（E.11）----
        duels_out, states, equip = [], {}, {}
        if snap_g:
            ours = {bets.default_pid_of(p) for p in bets.side(rep)} - {""}
            equip = {p: t for p, t in (snap_g.get("equip") or {}).items() if p in ours and t}
            dsn = {t: v for t, v in (snap_g.get("duels") or {}).items() if isinstance(v, dict)}
            states = fame.resolve(equip, self._holds_at_lock(rnd, gid), dsn)
            for title, pids in sorted(fame.duelists(states, equip).items()):
                stakes = {p: int(((dsn.get(title) or {}).get(p) or {}).get("amount", 0) or 0) for p in pids}
                duels_out.append(fame.duel_settle({"title": title, "round": gid, "stakes": stakes, "locked": True},
                                                  rep, None))
        mine_duel = next((r for r in duels_out if fame.my_line(r, me)), None)
        day = self.coins.day()
        if mine_duel is not None:
            fame.apply_result(self.coins, mine_duel, me, day, finish=True)
            my_pairs += [list(x) for x in mine_duel.get("pairs") or [] if me in (x[0], x[1])]
        elif have_duel:                             # 押了但本局没有我的单挑（换装 / 不在场 / 没有锁定快照）：退还
            self.coins.settle_duel(gid, void=True, finish=True)
        self.coins.finish_round(gid)
        self.coins.lock_holds_drop(rnd, gid)              # P7 条件 2：结算完就删
        for r in duels_out:                         # 别人的单挑：占有记录同样写（所有客户端结果一致）
            if r is mine_duel or r.get("void") or not r.get("winner"):
                continue
            here = r.get("scores") or {}
            top = max([int(x.get("stake") or 0) for x in r["lines"] if x["pid"] in here] + [0])
            self.coins.fame_tx(lambda f, r=r, top=top: fame.merge_hold(
                f.setdefault("holds", {}), day, r["title"], {"pid": r["winner"], "round": gid, "stake": top}))
        if (have_bets or have_duel) and self.friends is not None and my_pairs:
            try:
                self.friends.record_pairs(me, my_pairs)
            except Exception:
                log.warning("好友两两净额出错", exc_info=True)
        rep.duels = duels_out or None
        rep.fame = {p: equip[p] for p, st in states.items() if st == "active" and equip.get(p)}
        self._offline_titles(rep, peers, mate_pids, equip, holds_off)
        self._keep_ctx(gid, me, snap, online, res, mine_duel, equip, states, mate_pids, duo_before, duo_seen)
        # ---- 本机记录 / 广播 ----
        with self._plock:
            if rnd:
                self.locked_snaps.setdefault(gid, snap) if snap else None
            self.settled_round = self.round if self.round and self.round in (rnd, gid) else (rnd or gid)
            self.last = self._last_view(res, gid, me) if res else self.last
            if res:
                self.my_digest[gid] = res["digest"]
            self.last_duels = [dict(r) for r in duels_out]
            self.board_rev += 1
            self.party_rev += 1
        if res:
            self._send({"type": "settle", "round": gid, "digest": res["digest"]})
        if mine_duel and mine_duel.get("winner") == me:
            self.send_holds()
        self._hub_settle()
        self._send_bal(force=True)
        out.update(round=gid, bets=res, duels=duels_out)
        return out

    def _offline_titles(self, rep, peers: set, mate_pids: list, equip: dict | None = None, holds: dict | None = None):
        """离线称号（PR 2）：没进房间的开黑队友，用大厅阶段预取的 / 房间里见过的称号，只加进 rep.fame（显示）。
        **不联网**（titles.lookup 只读内存）；不进 states / duels / holds / 币。出错只记日志。"""
        if self.titles is None:
            return
        try:
            from . import fame
            off = [p for p in mate_pids if p and p not in peers and p not in rep.fame]
            if not off:
                return
            from . import fame_catalog as FC
            got = {p: t for p, t in self.titles.lookup(off).items() if FC.get(t)}
            online = {p: t for p, t in (equip or {}).items() if t}       # 在线的人装着的（含正在单挑 / 被挑战的）也算占用
            add = fame.merge_offline({**online, **rep.fame}, got, holds or {})
            if add:
                rep.fame = {**rep.fame, **add}
        except Exception:
            log.warning("离线称号合进战报出错", exc_info=True)

    def _keep_ctx(self, gid, me, snap, online, res, mine_duel, equip, states, mate_pids, duo_before, duo_seen):
        """给组队战报（debrief.py）留的结算上下文：房间里谁装了 / 什么版本、币榜 before、双人统计前后、我的称号前后。
        只有 pid，不含 puuid / 欠款。"""
        room = {}
        for p in self.peers:
            if p.get("pid"):
                room[p["pid"]] = int(p.get("proto") or 1)
        for x in set((snap or {}).get("bets") or {}) | set((snap or {}).get("equip") or {}):
            room.setdefault(x, PROTO)
        room.pop(me, None)
        share = bool(self.cfg.general.get("share_balance", True))
        names = self._names()
        rows = [{"pid": me, "name": self.name or names.get(me, ""), "bal": self._my_pre if share else None,
                 "hidden": not share}]
        for x in sorted(x for x, pr in room.items() if pr == PROTO and (x in online or x in ((snap or {}).get("bets") or {}))):
            b = self.bal_pre.get(x) or self.board.get(x) or {}
            hid = bool(b.get("hidden")) or not b
            rows.append({"pid": x, "name": names.get(x, ""), "bal": None if hid else b.get("bal"), "hidden": hid})
        my_delta, my_fee = 0, 0
        for m in (res or {}).get("markets") or []:
            for ln in m["lines"]:
                if ln["pid"] == me:
                    my_delta += int(ln["delta"])
                    my_fee += int(ln["fee"])
        if mine_duel is not None:
            ln = next((x for x in mine_duel.get("lines") or [] if x["pid"] == me), None) or {}
            my_delta += int(ln.get("delta", 0) or 0)
            my_fee += int(ln.get("fee", 0) or 0)
        tid = equip.get(me) or ""
        fame_b = {"id": tid, "state": states.get(me, "none")} if tid else None
        fame_a = None
        if tid:
            if mine_duel is not None and mine_duel.get("winner"):
                won = mine_duel["winner"] == me
                fame_a = {"id": tid, "state": "active" if won else "lost", "hold": won}
            else:
                st = states.get(me, "none")
                fame_a = {"id": tid, "state": st, "hold": st == "active"}
        ctx = {"t": int(self.clock()), "me": me, "relay": {"connected": self.ws is not None, "proto": int(self.proto)},
               "rstate": self.relay_status(), "room": room, "lobby": [m.get("pid") for m in self.lobby if m.get("pid")],
               "board_before": rows, "share": share,
               "coin": {"before": self._my_pre, "delta": my_delta, "fee": my_fee},
               "fame": {"before": fame_b, "after": fame_a} if tid else None,
               "duo_before": duo_before, "duo_after": self._duo_now(mate_pids), "duo_seen": sorted(duo_seen)}
        with self._plock:
            self.settle_ctx[gid] = ctx
            while len(self.settle_ctx) > 4:
                self.settle_ctx.pop(next(iter(self.settle_ctx)))

    def _last_view(self, res: dict, gid: str, me: str) -> dict:
        mk = []
        my = 0
        for m in res["markets"]:
            for ln in m["lines"]:
                if ln["pid"] == me:
                    my += ln["delta"]
            mk.append({"id": m["id"], "winners": list(m["winners"]), "refund": m["refund"],
                       "lines": [{"pid": ln["pid"], "name": ln["name"], "delta": ln["delta"], "fee": ln["fee"]}
                                 for ln in m["lines"]]})
        return {"round": gid, "t": int(self.clock()), "my_delta": my, "markets": mk}

    def _wr_me(self) -> float:
        try:
            return float(self.hof.win_rate()) if self.hof is not None else 0.5
        except Exception:
            return 0.5

    def _on_settle_msg(self, d: dict):
        rnd, dg, frm = str(d.get("round") or ""), str(d.get("digest") or ""), str(d.get("from") or "")
        if not rnd or not frm:
            return
        self.digests.setdefault(rnd, {})[frm] = dg
        mine = self.my_digest.get(rnd, "")
        if mine and dg and dg != mine:
            log.info("组排：队友 %s… 的结算摘要与本机不同（只记日志，不纠错）", frm[:6])

    # ---------- 币榜（E.7b / A.4 #23）----------
    def _my_bal(self) -> dict:
        tn = self.coins.today_net()
        return {"bal": int(self.coins.balance), "today": int(tn.get("bets", 0)) + int(tn.get("duels", 0)),
                "day": self.coins.day()}

    def _send_bal(self, force: bool = False):
        """bal：进房、peers 有新人、每次结算后、每 60 秒（变了才发）。不带欠款（E.6b）；关了 share_balance 只发 hidden。"""
        if self.coins is None or self.ws is None or self.proto != PROTO or not self.me_pid:
            return
        self._bal_t = self.clock()
        if not self.cfg.general.get("share_balance", True):
            msg = {"type": "bal", "hidden": True}
        else:
            msg = {"type": "bal", **self._my_bal()}
        if not force and msg == self._bal_sent:
            return
        self._bal_sent = msg
        self._send(msg)

    def _on_bal(self, d: dict):
        frm = str(d.get("from") or "")
        if not PID_RE.match(frm):
            return
        with self._plock:
            if d.get("hidden"):
                row = {"hidden": True, "bal": None, "today": None, "day": "", "t": int(self.clock())}
            else:
                try:
                    bal, today = max(0, int(d.get("bal") or 0)), int(d.get("today") or 0)
                except (TypeError, ValueError):
                    return
                day = str(d.get("day") or "")
                if self.coins is not None and day != self.coins.day():
                    today = 0                    # 跨日 / 跨时区：today 视为 0
                row = {"hidden": False, "bal": bal, "today": today, "day": day, "t": int(self.clock())}
            self.board[frm] = row
            if not self._staked(frm):            # m13：下注前最后一条 bal（他有注以后的 bal 不再覆盖）
                self.bal_pre[frm] = dict(row)
            self.board_rev += 1
            self.party_rev += 1

    def relay_status(self) -> str:
        if not self.relay_enabled:
            return "none"
        if self.ws is None:
            return "offline"
        return "old" if self.proto == 1 else "ok"

    def coin_board(self) -> dict:
        """A.4 #23（含 Amendment 7 的 relay / stale_t）。rows 只含房间里 proto 2 的成员（含我）。"""
        share = bool(self.cfg.general.get("share_balance", True))
        rel = self.relay_status()
        day = self.coins.day()
        me = self._my_bal()
        names = self._names()
        me_row = {"pid": self.me_pid, "name": self.name or names.get(self.me_pid, ""), "bal": me["bal"],
                  "today": me["today"], "me": True, "mark": ""}
        if not share:
            me_row.update(bal=None, today=None, hidden=True)
        rows, vs_pids, extra = [], [], {}
        if rel == "ok":
            others = [p for p in self.proto2_peers() if p["pid"] != self.me_pid]
            board = self.board
        elif rel == "offline" and self._stale:
            others = [p for p in self._stale["peers"] if p.get("pid") and p.get("proto") == PROTO
                      and p["pid"] != self.me_pid]
            board = self._stale["board"]
            extra["stale_t"] = self._stale["t"]
        else:
            others, board = [], {}
            if rel == "offline":
                extra["stale_t"] = 0
        for p in others:
            b = board.get(p["pid"]) or {}
            row = {"pid": p["pid"], "name": p.get("name") or names.get(p["pid"], ""), "me": False, "mark": ""}
            if b.get("hidden") or not b:
                row.update(bal=None, today=None, hidden=True)
            else:
                row.update(bal=b["bal"], today=b["today"] if b.get("day") == day else 0)
            rows.append(row)
            vs_pids.append(p["pid"])
        rows.append(me_row)
        pub = [r for r in rows if not r.get("hidden")]
        hid = [r for r in rows if r.get("hidden")]
        pub.sort(key=lambda r: (-r["bal"], not r["me"], r["pid"]))
        if len(pub) >= 2:
            hi, lo = max(r["bal"] for r in pub), min(r["bal"] for r in pub)
            if hi != lo:
                for r in pub:
                    r["mark"] = "most" if r["bal"] == hi else "least" if r["bal"] == lo else ""
        vs = []
        if self.friends is not None and rel in ("ok", "offline"):
            for fp in vs_pids:
                f = self.friends.get(fp)
                if not f:
                    continue
                dd = f["duo"]
                bt = dd["bet_day"].get(day) or {"won": 0, "lost": 0}
                vs.append({"pid": fp, "name": f.get("name") or names.get(fp, ""), "today_won": bt.get("won", 0),
                           "today_lost": bt.get("lost", 0), "today_net": bt.get("won", 0) - bt.get("lost", 0),
                           "all_won": dd["bet_won"], "all_lost": dd["bet_lost"], "all_net": dd["bet_net"],
                           "games": dd["games"]})
            vs.sort(key=lambda r: (-abs(r["all_net"]), r["pid"]))
        out = {"day": day, "share": share, "relay": rel, "rows": pub + hid, "vs": vs, "fees_today": self.coins.fees_today()}
        out.update(extra)
        return out

    # ---------- 好友资料（E.4）----------
    def _send_profile(self):
        if self.hof is None or not self.me_pid:
            return
        try:
            base = self.hof.profile()
        except Exception:
            log.debug("生成好友资料失败", exc_info=True)
            return
        prof = {"type": "profile", "pid": self.me_pid, "name": self.name, "tag": self.tag, "ver": self.version,
                "level": int(self.level), **base, "t": int(self.clock())}
        cat = getattr(self.hof, "cat", None)
        prof = fit_profile(prof, rarity=lambda a: ((cat.get(a) if cat is not None else None) or {}).get("rarity", "silver"))
        if self._send(prof):
            self._profile_sent = {p.get("pid") for p in self.proto2_peers()}

    def _on_profile(self, d: dict):
        frm = str(d.get("from") or "")
        if self.friends is None or not PID_RE.match(frm) or str(d.get("pid") or frm) != frm:
            return
        if self.friends.set_profile(frm, d):
            self.party_rev += 1

    # ---------- 组队战报（E.9b，P8 构建；这里只管收发）----------
    def send_debrief(self, msg: dict) -> bool:
        """本机结算完成后发一次（P8 负责内容与 ≤ 6000 的截断）；超过 6000 码元不发。"""
        m = dict(msg, type="debrief")
        if js_len(dumps(m)) > DEBRIEF_MAX:
            log.warning("组排：组队战报消息超过 %d 字符，没有发送", DEBRIEF_MAX)
            return False
        return self._send(m)

    def _on_debrief(self, d: dict):
        frm, rnd = str(d.get("from") or ""), str(d.get("round") or "")
        if not PID_RE.match(frm) or not rnd:
            return
        with self._plock:
            self.debriefs[(rnd, frm)] = d
            while len(self.debriefs) > 40:
                self.debriefs.pop(next(iter(self.debriefs)))
        if self.on_debrief is not None:
            try:
                self.on_debrief(d)
            except Exception:
                log.debug("处理组队战报消息出错", exc_info=True)

    # ---------- 组排页模型（A.4 #2 / #2′）----------
    def _members(self, states: dict, equip: dict) -> list:
        peers = {p["pid"]: p for p in self.proto2_peers()}
        old_names = {str(p.get("name") or "").lower(): p for p in self.peers if not p.get("pid") or p.get("proto") != PROTO}
        rows = []
        lobby = list(self.lobby) or ([{"pid": self.me_pid, "name": self.name, "tag": self.tag, "level": self.level,
                                       "role": ""}] if self.me_pid else [])
        wr = self._wr_me()
        from .friends import affinity
        for m in lobby:
            pid = m.get("pid") or ""
            me = bool(pid) and pid == self.me_pid
            peer = peers.get(pid)
            old = None if peer or me else old_names.get(str(m.get("name") or "").lower())
            friend = None
            if self.friends is not None and pid and not me:
                f = self.friends.get(pid)
                if f:
                    dd = f["duo"]
                    friend = {"games": dd["games"], "wins": dd["wins"], "affinity": affinity(dd["games"], dd["wins"], wr)[0]}
            seam = me or peer is not None or old is not None
            ver = self.version if me else (peer or old or {}).get("version", "") if seam else ""
            fm = None                       # 没装 / 旧版 / 没有装备称号 = null（A.4 #2′）
            t = equip.get(pid, "") if seam and old is None else ""
            if t:
                fm = {"id": t, "state": states.get(pid, "none")}
            rows.append({"pid": pid, "name": m.get("name") or "", "tag": m.get("tag") or "", "level": int(m.get("level") or 0),
                         "role": m.get("role") or "", "me": me, "seamstress": seam, "version": ver,
                         "old": old is not None, "friend": friend, "fame": fm})
        return rows

    def _duel_rows(self, states: dict, equip: dict) -> list:
        from . import fame
        ph = self.phase
        names = self._names()
        holds = self._holds_today()
        out = []
        if ph in POST_PHASES and self.last_duels:
            for r in self.last_duels:
                h = holds.get(r["title"])
                out.append({"title": r["title"], "state": "void" if r.get("void") else "settled", "round": str(r["round"]),
                            "rematch": False,
                            "members": [{"pid": ln["pid"], "name": names.get(ln["pid"], ""), "stake": ln["stake"],
                                         "me": ln["pid"] == self.me_pid} for ln in r["lines"]],
                            "holder": {"pid": h["pid"], "name": names.get(h["pid"], "")} if h else None,
                            "result": None if r.get("void") else {"winner": r["winner"], "scores": r["scores"],
                                                                  "lines": [{"pid": ln["pid"], "delta": ln["delta"]}
                                                                            for ln in r["lines"]]},
                            "rematch_cost": fame.rematch_cost(r["title"], h)})
            return out
        if not self.round:
            return out
        locked = self._round_locked(self.round)
        dsn = (self.snap or {}).get("duels") or {}
        for title, pids in sorted(fame.duelists(states, equip).items()):
            d = dsn.get(title) or {}
            h = holds.get(title)
            out.append({"title": title, "state": "locked" if locked else "pending", "round": self.round,
                        "rematch": any((v or {}).get("rematch") for v in d.values()),
                        "members": [{"pid": p, "name": names.get(p, ""), "stake": int((d.get(p) or {}).get("amount", 0)),
                                     "me": p == self.me_pid} for p in pids],
                        "holder": {"pid": h["pid"], "name": names.get(h["pid"], "")} if h else None,
                        "result": None, "rematch_cost": fame.rematch_cost(title, h)})
        return out

    def _markets(self) -> list:
        from . import bets
        names = self._names()
        unsynced = set(self._unsynced)
        snap_mine = self._snap_mine()
        out = []
        for m in MARKETS:
            st = self._stakes(m)
            if not st:
                continue
            each = bets.stake_lines(st, m)
            me = st.get(self.me_pid, 0)
            pv = bets.preview(st, self.me_pid, m, 0, names) if self.me_pid else {}
            out.append({"id": m, "pool": sum(st.values()), "mine": me,
                        "stakes": [{"pid": p, "name": names.get(p, ""), "amount": s, "me": p == self.me_pid,
                                    "synced": not (p == self.me_pid and (m in unsynced or snap_mine.get(m, 0) < s)),
                                    **each.get(p, {"win_if_right": 0, "lose_max": 0})}
                                   for p, s in sorted(st.items(), key=lambda kv: (kv[0] != self.me_pid, kv[0]))],
                        "win_if_right": pv.get("win_if_right", 0) if me else 0,
                        "gross_if_right": pv.get("gross_if_right", 0) if me else 0,
                        "fee_if_right": pv.get("fee_if_right", 0) if me else 0,
                        "from": pv.get("from", []) if me else [], "lose_max": pv.get("lose_max", 0) if me else 0})
        return out

    def party_view(self) -> dict:
        """A.4 #2 / #2′ 组排页完整模型。"""
        from . import coins as C
        from . import fame
        with self._plock:
            st, reason = self.bet_state()
            snap = self.snap
            if self.phase in POST_PHASES and self.round in self.locked_snaps:
                snap = self.locked_snaps[self.round]
            if snap:
                equip, states = self._equip_now(snap), self._states(snap)
            else:
                equip = {p["pid"]: p.get("hof") or "" for p in self.proto2_peers()}
                if self.me_pid:
                    equip[self.me_pid] = self._equipped()
                states = fame.resolve(equip, self._holds_today(), {})
            open_like = st in ("open", "locked", "settling", "settled", "cancelled") and bool(self.round)
            return {"relay": {"configured": self.relay_enabled, "connected": self.ws is not None, "proto": self.proto,
                              "error": self.error if self.relay_enabled else "", "sync": self.sync_enabled},
                    "phase": self.phase, "me_pid": self.me_pid, "board_rev": self.board_rev,
                    # UI 刷新 2.2 §3.7：客户端里有没有组排房间（区分"没进大厅"与"大厅里只有自己"）
                    "in_lobby": bool(self.lobby),
                    "members": self._members(states, equip),
                    "bets": {"state": st, "reason": reason, "round": self.round if st != "closed" else "",
                             "timer": self.flow.get("timer") if st == "open" and self.phase == "ChampSelect" else None,
                             "max_stake": C.MAX_STAKE, "min_stake": C.MIN_STAKE,
                             "loan_room": self.coins.loan_room(self.round),
                             "markets": self._markets() if open_like else []},
                    "last": copy.deepcopy(self.last), "balance": self.coins.balance,
                    "duels": self._duel_rows(states, equip) if st != "closed" or self.last_duels else [],
                    "fame_day": self.coins.day()}

    def fame_party(self) -> dict:
        """CoinHub.party 钩子（P5）：{"round","state","me","view","status"}。"""
        st, _ = self.bet_state()
        state = "open" if st == "open" and self.round else "locked" if st in ("locked", "settling", "settled") else "closed"
        return {"round": self.round, "state": state, "me": self.me_pid, "view": self.party_view(),
                "status": self.fame_status()}

    def fame_status(self) -> dict | None:
        """fame_view.status：我装备的称号今天归别人（lost）/ 本局单挑中（contested / challenging）时给出。"""
        from . import fame
        if self.coins is None or not self.me_pid:
            return None
        title = self._equipped()
        if not title:
            return None
        hold = self._holds_today().get(title)
        names = self._names()
        state = None
        if self.round and self.snap:
            state = self._states().get(self.me_pid)
        if state in (None, "active", "none"):
            if hold and hold.get("pid") != self.me_pid:
                state = "lost"
            elif state is None:
                return None
        if state in ("active", "none"):
            return None
        return {"state": state, "title": title,
                "holder": {"pid": hold["pid"], "name": names.get(hold["pid"], "")} if hold else None,
                "rematch_cost": fame.rematch_cost(title, hold)}

