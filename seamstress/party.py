"""组队同步：同一个 party 里都开着 Seamstress 的人，一起听同一首歌。

做法：
- 从客户端读到 party ID，算出一个房间码（party ID 的哈希，中转服务看不到原始 ID）；
- 连上你自己部署的中转（Cloudflare Worker，见 relay/），房间里每个人报一下：随机 ID、昵称、设置指纹、播放器；
- 大家设置完全一样：自动选一个人当“领队”；不一样：界面弹窗，让大家选用谁的设置；
- 领队这边照常按自己的设置选歌，每次让网易云换歌就把歌曲 ID 发到房间里；其他人（跟随者）收到后放同一首。
- 领队离开 / 关掉同步：跟随者回到自己的设置。

只有网易云能精确同步（按歌曲 ID 播放）；其他播放器的人只能看到房间，不跟随。
"""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import threading
import time
import uuid

log = logging.getLogger(__name__)

POLL_SECS = 2.0
PING_SECS = 25.0
PARTY_KEEP_PHASES = ("Lobby", "Matchmaking", "ReadyCheck", "ChampSelect", "GameStart", "InProgress", "Reconnect",
                     "WaitingForStats", "PreEndOfGame", "EndOfGame")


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
    for mid, m in sorted(cfg.moments.items()):
        tracks = sorted(lib.scene_tracks(mid)) if lib is not None else []
        fb = list(lib.scene_fallback(mid) or ()) if lib is not None else []
        data["scenes"][mid] = [bool(m.enabled), tracks, fb]
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


class PartySync(threading.Thread):
    """后台线程：盯着 party，连中转，收发消息。"""

    def __init__(self, cfg, lib, engine, director, lcu_factory, version: str, connect=None):
        super().__init__(daemon=True, name="party")
        self.cfg = cfg
        self.lib = lib
        self.engine = engine
        self.director = director
        self.lcu_factory = lcu_factory
        self.version = version
        self._connect = connect or self._ws_connect
        self.me = uuid.uuid4().hex[:12]
        self.name = ""
        self.party_id = ""
        self.party_size = 0
        self.ws = None
        self.ws_url = ""
        self.out: queue.Queue = queue.Queue()
        self.peers: list[dict] = []
        self.leader: str | None = None
        self.last_play: dict | None = None    # 领队：最近一次发出去的歌；跟随者：最近一次收到的
        self.error = ""
        self._halt = threading.Event()
        self._plock = threading.RLock()
        self._next_try = 0.0
        self._backoff = 2.0
        self._last_ping = 0.0
        self._asked_auto = None

    # ---------- 对外 ----------
    def stop(self):
        self._halt.set()
        self._close()

    @property
    def enabled(self) -> bool:
        g = self.cfg.general
        return bool(g.get("party_sync", True)) and bool(str(g.get("party_relay") or "").strip())

    @property
    def role(self) -> str:
        """off / solo（房间里只有自己）/ choose（等大家选）/ leader / follower / unsupported（不是网易云）"""
        if not self.enabled or not self.ws:
            return "off"
        if len(self.peers) < 2:
            return "solo"
        if not self.leader or not any(p["id"] == self.leader for p in self.peers):
            return "choose"
        if self.leader == self.me:
            return "leader"
        return "follower" if self._my_player() == "netease" else "unsupported"

    def state(self) -> dict:
        role = self.role
        lead = next((p for p in self.peers if p["id"] == self.leader), None)
        mine = self.fingerprint()
        return {"enabled": self.enabled, "connected": bool(self.ws), "role": role, "me": self.me,
                "leader": self.leader or "", "leader_name": (lead or {}).get("name", ""),
                "same": len({p.get("setup") for p in self.peers}) <= 1,
                "peers": [{"id": p["id"], "name": p.get("name") or "?", "player": p.get("player", ""),
                           "same": p.get("setup") == mine, "me": p["id"] == self.me} for p in self.peers],
                "error": self.error if self.enabled else ""}

    def choose(self, leader_id: str):
        if any(p["id"] == leader_id for p in self.peers):
            self._send({"type": "leader", "id": leader_id})

    def on_netease(self, pb):
        """音频线程：领队让网易云放了一首歌。"""
        if self.role != "leader" or getattr(pb, "remote", False) or not pb.netease:
            return
        msg = {"type": "play", "scene": pb.cfg.id, "kind": pb.netease[0], "id": str(pb.netease[1]),
               "label": pb.label or ""}
        self.last_play = msg
        self._send(msg)

    def on_stop(self, pb):
        """音频线程：领队这边停了。"""
        if self.role != "leader" or getattr(pb, "remote", False):
            return
        self.last_play = None
        self._send({"type": "stop"})

    @property
    def following(self) -> bool:
        return self.role == "follower"

    # ---------- 内部 ----------
    def _my_player(self) -> str:
        return str(self.cfg.general.get("player") or "netease")

    def fingerprint(self) -> str:
        try:
            return setup_fingerprint(self.cfg, self.lib, self._my_player())
        except Exception:
            return ""

    def _send(self, obj: dict):
        self.out.put(json.dumps(obj, ensure_ascii=False))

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
            self.peers, self.leader = [], None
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
                if now - last_poll >= POLL_SECS:
                    last_poll = now
                    if lcu is None:
                        lcu = self.lcu_factory()
                    self._poll_party(lcu)
                    self._ensure_connection(now)
                if self.ws is not None:
                    self._pump(now)
                else:
                    self._halt.wait(0.3)
            except Exception as e:
                log.info("组队同步出错：%s", e)
                self.error = str(e)[:120]
                self._close()
                self._halt.wait(1.0)

    def _poll_party(self, lcu):
        phase = str(getattr(self.director, "phase", "None"))
        try:
            lobby = lcu.get("/lol-lobby/v2/lobby")
        except Exception:
            lobby = None
        if isinstance(lobby, dict) and lobby.get("partyId"):
            pid = str(lobby["partyId"])
            size = len(lobby.get("members") or [])
            if pid != self.party_id:
                log.info("组队同步：party %s…（%d 人）", pid[:6], size)
            self.party_id, self.party_size = pid, size
        elif phase not in PARTY_KEEP_PHASES and self.party_id:
            # 回到主页 / 关了客户端：party 没了（对局中读不到 lobby 是正常的，保留）
            self.party_id, self.party_size = "", 0
        if not self.name:
            try:
                me = lcu.get("/lol-summoner/v1/current-summoner")
                self.name = str(me.get("gameName") or me.get("displayName") or "")[:32]
            except Exception:
                pass

    def _ensure_connection(self, now: float):
        want = ""
        if self.enabled and self.party_id and self.party_size >= 2:
            want = relay_ws_url(self.cfg.general.get("party_relay", ""), room_code(self.party_id))
        elif self.enabled and self.party_id and self.ws is not None and self.party_size >= 1:
            want = self.ws_url      # 对局中读不到人数：保持已有连接
        if self.ws is not None and want != self.ws_url:
            log.info("组队同步：离开房间")
            self._close()
        if not want or self.ws is not None or now < self._next_try:
            if not want:
                self.error = ""
            return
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
        self._hello()

    def _hello(self):
        self._send({"type": "hello", "id": self.me, "name": self.name, "setup": self.fingerprint(),
                    "player": self._my_player(), "version": self.version})
        self._sent_fp = self.fingerprint()

    def _pump(self, now: float):
        ws = self.ws
        # 设置改了：重新报一次指纹
        if getattr(self, "_sent_fp", None) != self.fingerprint():
            self._hello()
        while True:
            try:
                msg = self.out.get_nowait()
            except queue.Empty:
                break
            ws.send(msg)
        if now - self._last_ping > PING_SECS:
            self._last_ping = now
            ws.send(json.dumps({"type": "ping"}))
        try:
            data = ws.recv()
        except Exception as e:
            if type(e).__name__ in ("WebSocketTimeoutException", "TimeoutError", "timeout"):
                return
            raise
        if not data:
            raise ConnectionError("中转断开了")
        try:
            self._on_msg(json.loads(data))
        except (ValueError, TypeError):
            pass

    def _on_msg(self, d: dict):
        t = d.get("type")
        if t == "peers":
            with self._plock:
                before = {p["id"] for p in self.peers}
                self.peers = [p for p in d.get("peers") or [] if isinstance(p, dict) and p.get("id")]
                self.leader = d.get("leader") or None
            names = "、".join(p.get("name") or "?" for p in self.peers)
            log.info("组队同步：房间里 %d 人（%s）", len(self.peers), names)
            self._after_change(new_peer=bool({p["id"] for p in self.peers} - before - {self.me}))
        elif t == "leader":
            with self._plock:
                self.leader = d.get("id") or None
            lead = next((p for p in self.peers if p["id"] == self.leader), {})
            log.info("组队同步：统一使用【%s】的设置", lead.get("name") or "?")
            self._after_change(new_peer=True)
        elif t == "play" and self.role == "follower" and d.get("from") == self.leader:
            self.last_play = d
            self._follow_play(d)
        elif t == "stop" and self.role == "follower" and d.get("from") == self.leader:
            self.last_play = None
            log.info("组队同步：领队停了")
            self.engine.stop_music(notify=False)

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
