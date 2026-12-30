"""本地测试用中转：与 relay/src/index.js 同一协议（proto 2），逐条对照见 tests/relay_parity.md。

`RoomCore` 是一个房间的纯逻辑（无网络）：`hello / msg / close` 返回要发出的 [(连接, 消息 dict)]，
`tests/test_relay_parity.py` 用同一份脚本分别喂给它和 node 里的 index.js，逐条比较输出。
`MockRelay` 用 websockets 把它包成真的中转；`MockRelay(proto=1)` 模拟 2.0.1 的旧中转（只认 hello/leader/play/stop）。

2.2 flow：`ping_body()` = Worker 的 /ping 回执；`FakeHttpRelay` = Worker 的 HTTP 设置接口（/discord/setup、/discord/official/*、
Authorization: Link 的 /discord/post 与 /discord/voice）的内存版，当 requests 的替身给 Python 侧测试用（对照表 relay_parity.md §4；
Worker 本身的这些路由在 tests/relay_official_test.mjs 里测）。
"""
import asyncio
import json
import os
import re
import threading
import time

import websockets

PROTO = 2
MAX_PEERS = 8
MAX_MSG = 8192
ROUND_RE = re.compile(r"^(\d{1,24}|cs-[0-9a-f]{12})$")
MAX_SAFE_INTEGER = 2 ** 53 - 1     # JS Number.MAX_SAFE_INTEGER（hof_sync.round，B1 ④）
GAME_RE = re.compile(r"^\d{1,24}$")
PID_RE = re.compile(r"^[0-9a-f]{16}$")
WH_RE = re.compile(r"^[0-9a-f]{12}$")
TITLE_RE = re.compile(r"^hf_[a-z0-9_]{1,21}$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MARKETS = ("dmg", "tank", "both")
AMOUNT_MAX = 1000000
LOCK_STALE_MS = 30 * 60 * 1000
OPEN_STALE_MS = 2 * 60 * 60 * 1000
KEEP_ROUNDS = 2
KEEP_DAYS = 2
HOLDS_MAX = 16
FORWARD = ("profile", "settle", "bal", "debrief")


def js_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def jsstr(v) -> str:
    """JS `String(v)`（数字 / 布尔 / null 按 JS 的写法）。"""
    if v is None:
        return "null"
    if v is True or v is False:
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, dict):
        return "[object Object]"
    if isinstance(v, list):
        return ",".join("" if x is None else jsstr(x) for x in v)
    return str(v)


def s64(v) -> str:
    """JS `String(v == null ? "" : v).slice(0, 64)`（按 UTF-16 码元截断）。"""
    s = "" if v is None else jsstr(v)
    return s.encode("utf-16-le")[:128].decode("utf-16-le", errors="ignore")


def _str(v) -> str:
    """JS `String(v || "")`。"""
    return jsstr(v) if v else ""


def _int(v) -> bool:
    """JS `Number.isInteger(v)`（JSON 里的 5.0 也算）。"""
    return (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer())


def amount_of(v) -> int:
    return int(v) if _int(v) and 0 <= v <= AMOUNT_MAX else -1


class RoomCore:
    """一个房间（Durable Object）的状态与消息处理。conn 可以是任何可哈希对象。"""

    def __init__(self, clock=None, rand=None):
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.rand = rand or (lambda n: os.urandom(n).hex()[:n])
        self.socks = {}           # conn -> attachment（hello 之前为 None），按接入顺序
        self.storage = {}

    # ---- 工具 ----
    def peers(self, except_=None):
        return [{k: v for k, v in a.items() if k != "sk"} for w, a in self.socks.items()
                if w is not except_ and a and a.get("id")]

    def _bcast(self, obj, except_=None):
        return [(w, obj) for w in list(self.socks) if w is not except_]

    def _peers_msg(self, closing=None):
        peers = self.peers(closing)
        leader = self.storage.get("leader")
        if leader and not any(p["id"] == leader for p in peers):
            leader = None
            self.storage.pop("leader", None)
        if not peers:
            self.storage.clear()
        return self._bcast({"type": "peers", "proto": PROTO, "peers": [dict(p) for p in peers],
                            "leader": leader, "ts": self.clock()}, closing)

    def _rounds(self):
        return self.storage.get("rounds") or {"cur": "", "rounds": {}}

    def _save_rounds(self, st):
        keys = sorted(st["rounds"], key=lambda k: -st["rounds"][k]["opened_ts"])
        for k in keys[KEEP_ROUNDS:]:
            if k != st["cur"]:
                del st["rounds"][k]
        self.storage["rounds"] = st

    def _live_equip(self, except_=None):
        return {p["pid"]: p["hof"] for p in self.peers(except_) if p.get("pid") and p.get("hof")}

    def _snapshot(self, st, extra=None):
        r = st["rounds"].get(st["cur"]) if st["cur"] else None
        snap = {"type": "bet_snapshot", "round": st["cur"] or "", "locked": bool(r and r["locked"]),
                "lock_ts": r["lock_ts"] if r else 0, "bets": json.loads(json.dumps(r["bets"])) if r else {},
                "duels": json.loads(json.dumps(r["duels"])) if r else {},
                "equip": dict(r["equip"]) if r and r["locked"] else self._live_equip(), "ts": self.clock()}
        snap.update(extra or {})
        return snap

    def _merge_holds(self, day, lst):
        allh = self.storage.get("holds") or {}
        cur = allh.get(day) or []
        for h in lst:
            i = next((j for j, x in enumerate(cur) if x["title"] == h["title"]), -1)
            if i < 0:
                cur.append(h)
            elif int(h["round"]) > int(cur[i]["round"]):
                cur[i] = h
        allh[day] = cur[:HOLDS_MAX]
        for k in sorted(allh, reverse=True)[KEEP_DAYS:]:
            del allh[k]
        self.storage["holds"] = allh

    # ---- 连接事件 ----
    def connect(self, conn) -> bool:
        if len(self.socks) >= MAX_PEERS:
            return False
        self.socks[conn] = None
        return True

    def close(self, conn):
        if conn not in self.socks:
            return []
        out = self._peers_msg(conn)
        self.socks.pop(conn, None)
        return [(w, m) for w, m in out if w is not conn]

    def msg(self, ws, text):
        """一条文本消息 → [(conn, dict)]；("close", conn) 表示关闭该连接（hello_err 之后）。"""
        if not isinstance(text, str) or js_len(text) > MAX_MSG:
            return []
        try:
            d = json.loads(text)
        except ValueError:
            return []
        if not isinstance(d, dict):
            return []
        now = self.clock()
        t = d.get("type")
        if t == "hello":
            pid = _str(d.get("pid"))
            pid = pid if PID_RE.match(pid) else ""
            kick = []
            sk = _str(d.get("sk"))
            sk = sk if re.match(r"^[0-9a-f]{32}$", sk) else ""
            if pid and sk:                                   # 同一台电脑同一账号（pid + sk 对上）：踢掉旧的幽灵连接（与 relay/src/index.js 一致）
                for w, a in list(self.socks.items()):
                    if w is not ws and (a or {}).get("pid") == pid and (a or {}).get("sk") == sk:
                        self.socks[w] = {}
                        kick.append(("close", w))
            if pid and any(p.get("pid") == pid for p in self.peers(ws)):
                return kick + [(ws, {"type": "hello_err", "reason": "dup_pid"}), ("close", ws)]
            proto = max(0, min(99, int(d["proto"]))) if _int(d.get("proto")) else 0
            hof = _str(d.get("hof"))
            lv = d.get("level")
            wh = _str(d.get("wh"))
            self.socks[ws] = {"id": s64(d.get("id")), "name": s64(d.get("name")), "setup": s64(d.get("setup")),
                              "player": s64(d.get("player")), "version": s64(d.get("version")), "pid": pid,
                              "tag": s64(d.get("tag")), "level": max(0, min(1000000, int(lv))) if _int(lv) else 0,
                              "proto": proto, "hof": hof if TITLE_RE.match(hof) else "",
                              "wh": wh if WH_RE.match(wh) else "", "sk": sk}
            out = kick + self._peers_msg()
            st = self._rounds()
            if st["cur"]:
                out.append((ws, self._snapshot(st)))
            holds = self.storage.get("holds") or {}
            for day in sorted(holds):
                out.append((ws, {"type": "hof_sync", "day": day, "holds": holds[day], "from": ""}))
            return out
        me = self.socks.get(ws) or {}
        if not me.get("id"):
            return []
        if t == "leader":
            lid = s64(d.get("id"))
            if not any(p["id"] == lid for p in self.peers()):
                return []
            self.storage["leader"] = lid
            return self._bcast({"type": "leader", "id": lid, "by": me["id"], "ts": now})
        if t in ("play", "stop"):
            if self.storage.get("leader") != me["id"]:
                return []
            d["from"], d["ts"] = me["id"], now
            return self._bcast(d, ws)
        if t == "hof_equip":
            hof = _str(d.get("hof"))
            self.socks[ws] = dict(me, hof=hof if TITLE_RE.match(hof) else "")
            out = self._peers_msg()
            st = self._rounds()
            if st["cur"] and not st["rounds"][st["cur"]]["locked"]:
                out += self._bcast(self._snapshot(st))
            return out
        if not me.get("pid"):
            return []
        if t in FORWARD:
            d["from"] = me["pid"]
            return self._bcast(d, ws)
        if t == "round_open":
            st = self._rounds()
            hint, prev = _str(d.get("hint")), _str(d.get("prev"))
            r = st["rounds"].get(st["cur"]) if st["cur"] else None
            opn = (not st["cur"] or not r or st["cur"] == prev or (r["locked"] and now - r["lock_ts"] > LOCK_STALE_MS)
                   or (not r["locked"] and now - r["opened_ts"] > OPEN_STALE_MS))
            if opn:
                rid = hint if GAME_RE.match(hint) else "cs-" + self.rand(12)
                if rid == prev or rid == st["cur"] or rid in st["rounds"]:      # B1 ②
                    rid = "cs-" + self.rand(12)
                st["cur"] = rid
                st["rounds"][rid] = {"opened_ts": now, "locked": False, "lock_ts": 0, "bets": {}, "duels": {}, "equip": {}}
                self._save_rounds(st)
                return self._bcast(self._snapshot(st))
            return [(ws, self._snapshot(st))]
        if t in ("bet", "duel"):
            rnd = _str(d.get("round"))
            amount = amount_of(d.get("amount"))
            if not ROUND_RE.match(rnd) or amount < 0:
                return []
            if t == "bet":
                if d.get("market") not in MARKETS:
                    return []
                key = d["market"]
            else:
                key = _str(d.get("title"))
                if not TITLE_RE.match(key):
                    return []
            st = self._rounds()
            r = st["rounds"].get(rnd)
            if amount == 0:
                if not r or r["locked"]:
                    return []
                hit = False
                if t == "bet":
                    b = r["bets"].get(me["pid"])
                    if b and b.get(key):
                        del b[key]
                        hit = True
                    if b is not None and not any(b.get(m) for m in MARKETS):
                        del r["bets"][me["pid"]]
                elif me["pid"] in (r["duels"].get(key) or {}):
                    del r["duels"][key][me["pid"]]
                    if not r["duels"][key]:
                        del r["duels"][key]
                    hit = True
                if not hit:
                    return []
                self._save_rounds(st)
                return self._bcast(self._snapshot(st)) if rnd == st["cur"] else []
            if rnd != st["cur"]:
                return [(ws, {"type": "bet_err", "reason": "round", "cur": st["cur"] or ""})]
            if r["locked"]:
                return [(ws, {"type": "bet_err", "reason": "locked", "cur": st["cur"]})]
            if t == "bet":
                b = r["bets"].get(me["pid"]) or {"name": me["name"], "dmg": 0, "tank": 0, "both": 0, "ts": 0}
                if amount < (b.get(key) or 0):
                    return []
                b[key], b["name"], b["ts"] = amount, me["name"], now
                r["bets"][me["pid"]] = b
            else:
                tt = r["duels"].get(key) or {}
                old = tt.get(me["pid"])
                if old and amount < old["amount"]:
                    return []
                tt[me["pid"]] = {"name": me["name"], "amount": amount,
                                 "rematch": bool(d.get("rematch")) or bool(old and old["rematch"]), "ts": now}
                r["duels"][key] = tt
            self._save_rounds(st)
            return self._bcast(self._snapshot(st))
        if t == "lock":
            st = self._rounds()
            r = st["rounds"].get(st["cur"]) if st["cur"] else None
            if not r or _str(d.get("round")) != st["cur"] or r["locked"]:
                return []
            r["locked"], r["lock_ts"], r["equip"] = True, now, self._live_equip()
            self._save_rounds(st)
            return self._bcast(self._snapshot(st))
        if t == "bet_rebind":
            st = self._rounds()
            old, new = _str(d.get("old")), _str(d.get("new"))
            r = st["rounds"].get(old)
            if st["cur"] != old or not old.startswith("cs-") or not GAME_RE.match(new) or not r or r["locked"]:
                return []
            del st["rounds"][old]
            st["rounds"][new] = r
            st["cur"] = new
            self._save_rounds(st)
            return self._bcast(self._snapshot(st, {"rebind": old}))
        if t == "hof_sync":
            day = _str(d.get("day"))
            hl = d.get("holds")
            if not DAY_RE.match(day) or not isinstance(hl, list):
                return []
            holds = []
            for h in hl[:HOLDS_MAX]:
                if not isinstance(h, dict):
                    continue
                stake = h.get("stake")
                if (TITLE_RE.match(_str(h.get("title"))) and PID_RE.match(_str(h.get("pid")))
                        and GAME_RE.match(jsstr(h.get("round")) if "round" in h else "undefined")
                        and int(jsstr(h["round"])) <= MAX_SAFE_INTEGER and _int(stake) and 0 <= stake <= AMOUNT_MAX):
                    holds.append({"title": str(h["title"]), "pid": str(h["pid"]), "round": int(jsstr(h["round"])),
                                  "stake": int(stake)})
            if not holds:
                return []
            self._merge_holds(day, holds)
            return self._bcast({"type": "hof_sync", "day": day, "holds": holds, "from": me["pid"]}, ws)
        return []


class LegacyCore(RoomCore):
    """2.0.1 的中转：只认 hello / leader / play / stop，hello 附件只存 5 项，peers 不带 proto。"""

    def _peers_msg(self, closing=None):
        out = super()._peers_msg(closing)
        for _w, m in out:
            m.pop("proto", None)
        return out

    def msg(self, ws, text):
        try:
            d = json.loads(text) if isinstance(text, str) and len(text) <= MAX_MSG else None
        except ValueError:
            return []
        if not isinstance(d, dict):
            return []
        if d.get("type") == "hello":
            self.socks[ws] = {k: s64(d.get(k)) for k in ("id", "name", "setup", "player", "version")}
            return self._peers_msg()
        if d.get("type") in ("leader", "play", "stop"):
            return super().msg(ws, text)
        return []


class MockRelay:
    def __init__(self, proto: int = 2):
        self.proto = proto
        self.rooms = {}          # code -> RoomCore
        self.port = None
        self.loop = None
        self.received = []       # 收到的每条消息（type, room）——测试用来断言"没发 play"等
        self.raw = []            # 收到的每条消息原文（解析后的 dict；P7 B1 回归用）

    def room(self, code):
        return self.rooms.setdefault(code, (RoomCore if self.proto >= 2 else LegacyCore)())

    @staticmethod
    async def _close_quiet(ws):
        try:
            await ws.close()
        except Exception:
            pass

    async def _deliver(self, out):
        for w, m in out:
            if w == "close":
                # 放到后台关：被踢的幽灵连接那头不回关闭帧时，close() 要等超时，不能卡住这条连接后面的消息
                asyncio.ensure_future(self._close_quiet(m))
                continue
            try:
                await w.send(json.dumps(m, ensure_ascii=False))
            except Exception:
                pass

    async def handler(self, ws):
        path = ws.request.path
        m = re.match(r"^/room/([a-f0-9]{16,64})$", path)
        if not m:
            await ws.close()
            return
        core = self.room(m.group(1))
        if not core.connect(ws):
            await ws.close()
            return
        try:
            async for msg in ws:
                try:
                    d = json.loads(msg)
                    self.received.append((d.get("type"), m.group(1)))
                    self.raw.append(d)
                except Exception:
                    pass
                await self._deliver(core.msg(ws, msg))
        finally:
            await self._deliver(core.close(ws))

    def start(self):
        ready = threading.Event()

        def run():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)

            async def main():
                async with websockets.serve(self.handler, "127.0.0.1", 0) as srv:
                    self.port = srv.sockets[0].getsockname()[1]
                    ready.set()
                    await asyncio.Future()
            self.loop.run_until_complete(main())
        threading.Thread(target=run, daemon=True).start()
        ready.wait(5)
        return f"http://127.0.0.1:{self.port}"


# ================================================================ 2.2 flow：HTTP 设置接口的假中转
DISCORD_V = 5
SETUP_V = 1
LINK_RE = re.compile(r"^[0-9a-f]{32}$")
STATE_RE = re.compile(r"^[0-9a-f]{32}$")
VERIFIER_RE = re.compile(r"^[0-9a-f]{64}$")       # 2.2 fix B1：poll 只认 verifier（state = sha256(verifier) 前 32 hex）


def state_of(verifier: str) -> str:
    import hashlib
    return hashlib.sha256(verifier.encode()).hexdigest()[:32]
SNOWFLAKE_RE = re.compile(r"^\d{15,21}$")
ACH_BY_MAX = 10


def ach_rid(s) -> str:
    """= Worker 的 achRid：Riot ID 去空白、小写。"""
    return re.sub(r"\s+", "", str(s or "")).lower()


def ach_by_of(v) -> dict:
    """= Worker 的 achByOf（2026-12-18 每人版"成就"）：键 ach_rid、≤ 64；值是非空字符串、截到 3900；最多 10 份（先看前 40 个键）。"""
    out: dict = {}
    if not isinstance(v, dict):
        return out
    for k, t in list(v.items())[:4 * ACH_BY_MAX]:
        rid = ach_rid(k)
        if rid and len(rid) <= 64 and isinstance(t, str) and t:
            out[rid] = t[:3900]
        if len(out) >= ACH_BY_MAX:
            break
    return out


def ach_for(by: dict, rec: dict | None) -> str:
    """= Worker 的 achFor 的挑选：点按钮的人在这个服务器的绑定 rec {riot_id, puuid} → 先按 "p:" + friends.pid(puuid)，
    再按 ach_rid(riot_id)；对不上 → ""（中转回默认版 meta.ach）。"""
    import hashlib
    if not rec:
        return ""
    pu, rid = str(rec.get("puuid") or ""), str(rec.get("riot_id") or "")
    pk = "p:" + hashlib.sha256(("seamstress-pid:" + pu).encode()).hexdigest()[:16] if pu else ""
    return str((pk and by.get(pk)) or (rid and by.get(ach_rid(rid))) or "")


TOKEN_RE = re.compile(r"^Bot [\w.-]{20,200}$")


def ping_body(official: bool = False, discord: bool = True) -> dict:
    """relay/src/index.js 的 GET /ping（字段一一对应）。"""
    return {"app": "seamstress-relay", "ok": True, "proto": PROTO, "discord": discord,
            "discord_v": DISCORD_V if discord else 0, "discord_late": 1 if discord else 0, "discord_voice": 2 if discord else 0,
            "official": bool(discord and official), "setup_v": SETUP_V if discord else 0,
            **({"official_app_id": OFFICIAL_APP_ID} if discord and official else {})}


OFFICIAL_APP_ID = "500000000000000001"


class _Resp:
    def __init__(self, status, body):
        self.status_code, self.body, self.ok = status, body, status < 400

    def json(self):
        if isinstance(self.body, (dict, list)):
            return self.body
        raise ValueError("not json")


class FakeHttpRelay:
    """Worker 的 HTTP 设置接口（内存版）。bots = {token: {"app_id", "bot_name", "guilds": [guild id…]}}；
    guilds = {guild id: {"name", "channels": [{"id", "name"}]}}（已按 position 排好的文字频道）。
    `authorize(state, guild_id)` = 用户在 Discord 授权页点了"授权"、Worker 用 code 换回了这个服务器（之后带 verifier 的 poll 能取到 key）。"""

    def __init__(self, origin="https://relay.example.workers.dev", official=True, bots=None, guilds=None, old=False):
        self.origin, self.official, self.old = origin, official, old
        self.bots = bots or {}
        self.guilds = guilds or {}
        self.links: dict = {}           # key → guild id
        self.states: dict = {}          # state → {key, guild_id, guild_name}
        self.calls: list = []           # (method, path, Authorization)
        self.posts: list = []           # (guild id | "", channel id)
        self.guild_posts: set = set()   # 云端机器人 S4：(服务器, match_id) = Worker 的 dg:<服务器>:<局>
        self.ach_by: dict = {}          # 每条成功的 /discord/post 的 match_id → ach_by_of(包里的 ach_by)（Worker 存在 DO 的 "achby" 键）
        self.voice: dict = {}           # 2026-12-19：Discord 用户 id → (服务器, 语音频道)（Worker 问 /guilds/<服务器>/voice-states/<用户>）
        self.vr: dict = {}              # 方案甲：(服务器, match_id) → 规整后的 voice_report（Worker 的 vr:<服务器>:<局>，先写为准）
        self.vr_taken: set = set()      # 已被云端取走的 (服务器, match_id)：之后的写入丢弃
        self.vr_t: dict = {}            # (服务器, match_id) → 写入时刻（毫秒；/cloud/voice_report 的 t）
        self._n = 0

    # ---- 模拟 OAuth 回调
    def authorize(self, state: str, guild_id: str) -> str:
        self._n += 1
        key = f"{self._n:032x}"
        self.links[key] = guild_id
        self.states[state] = {"key": key, "guild_id": guild_id, "guild_name": self.guilds[guild_id]["name"]}
        return key

    # ---- requests 替身
    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def request(self, method, url, headers=None, json=None, **kw):
        from urllib.parse import parse_qs, urlsplit
        u = urlsplit(url)
        assert f"{u.scheme}://{u.netloc}" == self.origin, url
        auth = (headers or {}).get("Authorization", "")
        self.calls.append((method, u.path, auth))
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/ping":
            return _Resp(200, ping_body(self.official))
        if self.old and u.path in ("/discord/setup", "/discord/official/poll", "/discord/official/channels", "/discord/official/unlink"):
            return _Resp(404, "not found")
        if u.path == "/discord/setup" and method == "POST":
            if not TOKEN_RE.match(auth):
                return _Resp(401, {"error": "bad_token"})
            bot = self.bots.get(auth[4:])
            if not bot:
                return _Resp(401, {"error": "bad_token"})
            return _Resp(200, {"ok": True, "app_id": bot["app_id"], "bot_name": bot["bot_name"], "endpoint_set": True,
                               "guilds": [{"id": gid, "name": self.guilds[gid]["name"], "channels": list(self.guilds[gid]["channels"]),
                                           "system_channel_id": self.guilds[gid].get("system_channel_id", "")}
                                          for gid in bot["guilds"][:20]]})
        if u.path.startswith("/discord/official/") and not self.official:
            return _Resp(501, {"error": "official_not_enabled"})
        if u.path == "/discord/official/poll" and method == "GET":
            v = q.get("verifier", "")
            if not VERIFIER_RE.match(v):
                return _Resp(400, {"error": "bad_verifier"})
            got = self.states.pop(state_of(v), None)
            if not got:
                return _Resp(200, {"pending": True})
            return _Resp(200, {"ok": True, **got, "channels": list(self.guilds[got["guild_id"]]["channels"]),
                               "system_channel_id": self.guilds[got["guild_id"]].get("system_channel_id", "")})
        if u.path == "/discord/official/unlink" and method == "POST":
            key = str((json or {}).get("key") or "")
            if not LINK_RE.match(key):
                return _Resp(401, {"error": "bad_link"})
            self.links.pop(key, None)
            return _Resp(200, {"ok": True})
        if u.path == "/discord/official/channels" and method == "POST":
            key = str((json or {}).get("key") or "")
            gid = self.links.get(key) if LINK_RE.match(key) else None
            if not gid:
                return _Resp(401, {"error": "bad_link"})
            return _Resp(200, {"ok": True, "guild_id": gid, "guild_name": self.guilds[gid]["name"],
                               "channels": list(self.guilds[gid]["channels"]),
                               "system_channel_id": self.guilds[gid].get("system_channel_id", "")})
        if u.path == "/discord/voice" and method == "POST":
            if auth.startswith("Link "):
                return _Resp(501, {"error": "official_no_voice"})
            if (json or {}).get("peek") is True:          # discord_voice = 2：只查不认领（这个替身不记认领 → 永远没人念过）
                return _Resp(200, {"ok": True, "claimed": False})
            return _Resp(200, {"ok": True, "speak": True})
        if u.path == "/discord/post" and method == "POST":
            body = json or {}
            ch = str(body.get("channel_id") or "")
            mid = str(body.get("match_id") or "")
            skip = body.get("skip_if_guild_posted") is True
            want = str(body.get("guild_id") or "") if SNOWFLAKE_RE.match(str(body.get("guild_id") or "")) else ""

            def mark(guild):                    # S4：客户端发成功 → 记 dg；云端（skip）的帖子不记
                if mid and guild and not skip:
                    self.guild_posts.add((guild, mid))
                self.ach_by[mid] = ach_by_of(body.get("ach_by"))
            if auth.startswith("Link "):
                if not self.official:
                    return _Resp(501, {"error": "official_not_enabled"})
                gid = self.links.get(auth[5:])
                if not gid:
                    return _Resp(401, {"error": "bad_link"})
                in_voice = False
                uid = str(body.get("voice_user_id") or "")
                if body.get("voice_first") is True and SNOWFLAKE_RE.match(uid) and self.voice.get(uid, ("", ""))[0] == gid:
                    ch, in_voice = self.voice[uid][1], True      # 「我所在的语音频道」：Worker 核对过权限的那一路
                elif ch not in {c["id"] for c in self.guilds[gid]["channels"]}:
                    return _Resp(403, {"error": "channel_not_linked"})
                self.posts.append((gid, ch))
                mark(gid)
                out = {"ok": True, "key": "a" * 24, "message_id": "345678901234567890", "app_id": "500000000000000001", "channel_id": ch}
                if self.save_vr(gid, mid, body.get("voice_report"), body.get("voice_report_v2")):
                    out["voice_report"] = True
                if in_voice:
                    out["voice_channel"] = True
                return _Resp(200, out)
            if not TOKEN_RE.match(auth):
                return _Resp(401, {"error": "bad_token"})
            # 自带机器人：guild_id 要核对（频道确实在这个服务器里）；云端带 skip 时只影响自己，不核对。
            # REVIEW-2 R1：没带 guild_id（老客户端）→ 按频道查出它所在的服务器
            real = next((g for g, info in self.guilds.items() if ch in {c["id"] for c in info.get("channels", [])}), "")
            if skip:
                guild = want
            else:
                guild = real if (not want or real == want) else ""
            if skip and mid and guild and (guild, mid) in self.guild_posts:
                return _Resp(200, {"ok": True, "dup": True, "reason": "guild_posted"})
            self.posts.append((guild, ch))
            mark(guild)
            return _Resp(200, {"ok": True, "key": "b" * 24, "message_id": "345678901234567891", "app_id": "600000000000000001"})
        if u.path == "/cloud/voice_report" and method == "GET":
            if auth != "Bearer " + self.cloud_secret:
                return _Resp(403, {"error": "forbidden"})
            k = (q.get("guild", ""), q.get("match", ""))
            got = self.vr.pop(k, None)
            if got is None:
                return _Resp(404, {"error": "unknown"})
            self.vr_taken.add(k)
            v1, v2 = got if isinstance(got, tuple) else (got, None)
            out = (v2 or v1) if q.get("v") == "2" else v1         # 新云端 ?v=2：有第 2 版给第 2 版；旧云端只拿第 1 版
            t = self.vr_t.pop(k, 0)
            if out is None:
                return _Resp(404, {"error": "unknown"})
            return _Resp(200, {"ok": True, "vr": out, "t": t})
        return _Resp(404, "not found")

    cloud_secret = "c10ud-s3cret"

    notes: list = []                    # 快速播报：存成功后推给云端的 {t:"vr"} 通知（Worker 经 cloudjobs 的 WebSocket）

    def save_vr(self, guild: str, mid: str, v, v2=None) -> bool:
        """Worker 的 voiceReportOf + /vput：合规才存，先写为准，取走以后不再收（过期这里不模拟）。
        第 1 版（voice_report）和第 2 版（voice_report_v2）一起存；存成功 → notes 里记一条通知。"""
        import sys
        import os
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from seamstress import voice_relay
        k = (guild, mid)
        got = voice_relay.parse(v) if mid else None
        got = got if got is not None and got["v"] == 1 else None
        got2 = voice_relay.parse(v2) if mid else None
        got2 = got2 if got2 is not None and got2["v"] == 2 else None
        if (got is None and got2 is None) or k in self.vr or k in self.vr_taken:
            return False
        import time
        self.vr[k] = (got, got2)
        self.notes = list(self.notes) + [{"t": "vr", "guild": guild, "match": mid}]
        self.vr_t[k] = int(time.time() * 1000)
        return True
