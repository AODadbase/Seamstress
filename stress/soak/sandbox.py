"""2.4.0 发版前压力测试的沙箱（不是测试文件，不改产品代码）。

把一个**真的** seamstress.app.App 关进临时目录里跑：
- 数据目录 = 临时目录（config.app_dir 打桩），固定端口改 0（别和并行的 agent 抢 47231）；
- 假英雄联盟客户端 = 本机 HTTPS 服务 + lockfile（走产品自己的 find_lcu_credentials / LcuClient / requests），可断开、可返回半截 JSON / 5xx；
- Live Client（127.0.0.1:2999）= 挂在 watcher.live 这个 requests.Session 上的假 adapter；
- 中转 = tests/mock_relay.MockRelay（真 websocket），队友 Bob = 同进程里另一份 PartySync；
- 外网：requests 的 HTTPAdapter.send 改成路由（127.0.0.1 放行；登记过的假主机走假响应；其余一律 ConnectionError 并记一笔），
  socket.getaddrinfo 对非本机名字直接失败（websocket / urllib 也出不去）；
- pywebview = 假模块（tests/mini_fakes.FakeWin），建窗口后在后台线程里触发 loaded；
- 音频后端 = FakeBackend（Linux 上真后端要 comtypes / pycaw，起不来），网易云 quit / uncloak = 记调用。
"""
from __future__ import annotations

import collections
import io
import json
import logging
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get("SEAMSTRESS_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(1, TESTS)

import requests                       # noqa: E402
import requests.adapters              # noqa: E402

log = logging.getLogger("soak")

# ------------------------------------------------------------------ 证据收集
class Collector(logging.Handler):
    """收所有 WARNING 以上和所有带 exc_info 的日志（原样留文本）。"""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records: list[dict] = []
        self._lk = threading.Lock()          # 不能叫 lock：logging.Handler.handle() 自己就拿 self.lock
        self.tail = collections.deque(maxlen=4000)

    def emit(self, r):
        try:
            msg = r.getMessage()
        except Exception:
            msg = str(r.msg)
        line = f"{time.strftime('%H:%M:%S')} {r.levelname} {r.name} [{r.threadName}] {msg}"
        exc = ""
        if r.exc_info and r.exc_info[0] is not None:
            exc = "".join(traceback.format_exception(*r.exc_info))
        with self._lk:
            self.tail.append(line + ("\n" + exc if exc else ""))
            if r.levelno >= logging.WARNING or exc:
                self.records.append({"level": r.levelname, "name": r.name, "thread": r.threadName, "msg": msg,
                                     "exc": exc, "t": time.time()})

    def since(self, i: int) -> list[dict]:
        with self._lk:
            return list(self.records[i:])

    def mark(self) -> int:
        with self._lk:
            return len(self.records)

    def grep(self, s: str, start: int = 0) -> list[str]:
        with self._lk:
            return [x for x in list(self.tail)[start:] if s in x]


THREAD_EXC: list[str] = []


def _excepthook(args):
    THREAD_EXC.append(f"[{getattr(args.thread, 'name', '?')}] " +
                      "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))


threading.excepthook = _excepthook

# ------------------------------------------------------------------ 外网路由
_ORIG_SEND = requests.adapters.HTTPAdapter.send
_ORIG_GAI = socket.getaddrinfo
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Net:
    """requests 的统一出口。handlers[host] = fn(request) -> Response | raise。"""
    handlers: dict = {}
    blocked: collections.Counter = collections.Counter()
    calls: collections.Counter = collections.Counter()
    installed = False

    @classmethod
    def install(cls):
        if cls.installed:
            return
        cls.installed = True

        def send(self, request, **kw):
            from urllib.parse import urlsplit
            host = (urlsplit(request.url).hostname or "").lower()
            cls.calls[host] += 1
            h = cls.handlers.get(host)
            if h is not None:
                return h(request, **kw)
            if host in LOCAL_HOSTS:
                return _ORIG_SEND(self, request, **kw)
            cls.blocked[host] += 1
            raise requests.exceptions.ConnectionError(f"soak sandbox: no network to {host}")
        requests.adapters.HTTPAdapter.send = send

        def gai(host, *a, **k):
            if isinstance(host, (bytes, bytearray)):
                host = host.decode()
            if host is None or str(host).lower() in LOCAL_HOSTS or str(host).replace(".", "").isdigit():
                return _ORIG_GAI(host, *a, **k)
            cls.blocked["dns:" + str(host)] += 1
            raise socket.gaierror(-2, f"soak sandbox: no DNS for {host}")
        socket.getaddrinfo = gai


def make_response(request, status=200, body=b"", headers=None, raw=None):
    r = requests.Response()
    r.status_code = status
    r.url = request.url
    r.request = request
    r.headers.update(headers or {"Content-Type": "application/json"})
    if raw is not None:
        r.raw = raw
    else:
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        r.raw = io.BytesIO(body)
        r.headers.setdefault("Content-Length", str(len(body)))
    r.encoding = "utf-8"
    return r


# ------------------------------------------------------------------ 假 pywebview
class FakeWin:
    def __init__(self, title="", url="", **kw):
        self.title, self.url, self.kw = title, url, kw
        self.js: list = []
        self.destroyed = False
        self.native = None
        ev = types.SimpleNamespace()
        for n in ("loaded", "moved", "closed", "shown", "closing"):
            setattr(ev, n, _Ev())
        self.events = ev
        self.on_top = False

    def evaluate_js(self, s):
        self.js.append(s[:200])

    def destroy(self):
        self.destroyed = True

    def minimize(self):
        pass


class _Ev(list):
    def __iadd__(self, f):
        self.append(f)
        return self

    def fire(self, *a):
        for f in list(self):
            f(*a)


class FakeWebview(types.ModuleType):
    def __init__(self):
        super().__init__("webview")
        self.made: list[FakeWin] = []
        self.screens = []
        self.auto_load = True
        self.lock = threading.Lock()

    def create_window(self, title, url=None, **kw):
        w = FakeWin(title, url, **kw)
        with self.lock:
            self.made.append(w)
        if self.auto_load:
            def fire():
                time.sleep(0.02)
                if not w.destroyed:
                    w.events.loaded.fire()
            threading.Thread(target=fire, daemon=True, name="fakewv-load").start()
        return w

    def alive(self) -> list:
        with self.lock:
            return [w for w in self.made if not w.destroyed]


# ------------------------------------------------------------------ 假音频后端
class FakeBackend:
    def __init__(self, calls):
        self.calls = calls
        self.player = "cloudmusic.exe"
        self.pause_sent = False

    def init(self):
        self.calls.append("backend.init")

    def ext_prepare(self, mute=True):
        self.calls.append("backend.ext_prepare")
        return False

    def ext_play(self):
        self.calls.append("backend.ext_play")

    def ext_pause(self):
        self.calls.append("backend.ext_pause")
        self.pause_sent = True

    def ext_pause_verified(self):
        self.calls.append("backend.ext_pause_verified")
        self.pause_sent = True

    def ext_set_gain(self, g):
        pass

    def ext_restore(self):
        self.calls.append("backend.ext_restore")

    def apply_duck(self, v, settled):
        pass

    def music_levels(self, external, now):
        return []

    def shutdown(self):
        self.calls.append("backend.shutdown")


# ------------------------------------------------------------------ 假 LCU（HTTPS + lockfile）
_CERT = None


def _cert(dirpath):
    global _CERT
    if _CERT:
        return _CERT
    c, k = os.path.join(dirpath, "lcu.crt"), os.path.join(dirpath, "lcu.key")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=127.0.0.1", "-days", "2",
                    "-keyout", k, "-out", c], check=True, capture_output=True)
    _CERT = (c, k)
    return _CERT


PU = {"Me": "pu-me-0001", "Bob": "pu-bob-0002"}
PARTY_ID = "soak-party-1"


class World:
    """客户端此刻的状态（驱动脚本改它，假 LCU / Live / Bob 读它）。"""

    def __init__(self):
        self.phase = "Lobby"
        self.gid = 0
        self.mode = "CLASSIC"
        self.queue_id = 420
        self.qtype = "RANKED_SOLO_5x5"
        self.game = None                 # {"eog", "match", "timeline"}
        self.eog_ready = False
        self.members = ["Me", "Bob"]
        self.live_events: list = []
        self.live_ok = False
        self.lock = threading.RLock()
        # 故障
        self.lcu_down = False            # 服务直接拒绝（连接重置）
        self.half_json: set = set()      # 这些路径（前缀）返回半截 JSON
        self.status: dict = {}           # 路径前缀 -> HTTP 状态码
        self.delay: dict = {}            # 路径前缀 -> 秒
        self.hits: collections.Counter = collections.Counter()
        self.game_settings = {"Volume": {"MusicMute": False, "MasterVolume": 0.8}}
        self.augments = [{"id": 1001 + i, "nameTRA": f"海克斯{i}", "rarity": ("kSilver", "kGold", "kPrismatic")[i % 3],
                          "augmentLargeIconPath": f"/lol-game-data/assets/aug/{i}.png"} for i in range(40)]

    def _fault(self, path):
        for p, s in self.delay.items():
            if path.startswith(p):
                time.sleep(s)
        for p, st in self.status.items():
            if path.startswith(p):
                return ("status", st)
        for p in self.half_json:
            if path.startswith(p):
                return ("half", None)
        return None

    def route(self, method: str, path: str):
        """→ (status, obj)；obj 是 JSON 可序列化的。"""
        self.hits[path.split("?")[0]] += 1
        g = self.game or {}
        if path == "/lol-gameflow/v1/gameflow-phase":
            return 200, self.phase
        if path == "/lol-gameflow/v1/session":
            teams = {}
            if g:
                ps = [p for t in g["eog"]["teams"] for p in t["players"]]
                teams = {"teamOne": [{"puuid": p["puuid"]} for p in ps[: len(ps) // 2]],
                         "teamTwo": [{"puuid": p["puuid"]} for p in ps[len(ps) // 2:]]}
            return 200, {"phase": self.phase, "gameData": {"gameId": self.gid,
                                                           "queue": {"type": self.qtype, "id": self.queue_id, "gameMode": self.mode},
                                                           **teams}, "map": {"gameMode": self.mode}}
        if path == "/lol-champ-select/v1/session":
            if self.phase != "ChampSelect":
                return 404, {"errorCode": "RPC_ERROR", "message": "No active delegate"}
            return 200, {"gameId": self.gid, "timer": {"adjustedTimeLeftInPhase": 61000, "phase": "BAN_PICK"},
                         "myTeam": [{"puuid": PU["Me"], "assignedPosition": "middle", "spell1Id": 4, "spell2Id": 14},
                                    {"puuid": PU["Bob"], "assignedPosition": "utility", "spell1Id": 4, "spell2Id": 3}]}
        if path == "/lol-lobby/v2/lobby":
            if self.phase in ("None", "Home"):
                return 404, {"message": "LOBBY_NOT_FOUND"}
            return 200, {"partyId": PARTY_ID, "members": [{"puuid": PU[n], "gameName": n, "gameTag": "S" + n,
                                                           "summonerName": n, "summonerLevel": 30} for n in self.members]}
        if path == "/lol-summoner/v1/current-summoner":
            return 200, {"gameName": "Me", "tagLine": "SMe", "summonerLevel": 30, "puuid": PU["Me"], "displayName": "Me"}
        if path == "/lol-end-of-game/v1/eog-stats-block":
            if self.phase in ("WaitingForStats", "PreEndOfGame", "EndOfGame") and self.eog_ready and g:
                return 200, g["eog"]
            return 404, {"message": "no eog"}
        if path.startswith("/lol-match-history/v1/games/"):
            return (200, g["match"]) if g and g.get("match") else (404, {})
        if path.startswith("/lol-match-history/v1/game-timelines/"):
            return (200, g["timeline"]) if g and g.get("timeline") else (404, {})
        if path.startswith("/lol-ranked/v1/ranked-stats/"):
            return 200, {"queueMap": {"RANKED_SOLO_5x5": {"tier": "GOLD", "division": "II"}}}
        if path == "/lol-game-data/assets/v1/champion-summary.json":
            return 200, [{"id": -1, "name": "None"}] + [{"id": i, "name": f"英雄{i}", "alias": f"Champ{i}", "roles": ["mage"]}
                                                        for i in range(1, 220)]
        if path == "/lol-game-data/assets/v1/items.json":
            return 200, [{"id": 3006, "categories": ["Boots"]}, {"id": 3020, "categories": ["Boots"]}]
        if path == "/lol-game-data/assets/v1/cherry-augments.json":
            return 200, self.augments
        if path == "/lol-patch/v1/game-version":
            return 200, "16.24.1.1234"
        if path == "/lol-game-settings/v1/game-settings":
            if method == "PATCH":
                return 200, self.game_settings
            return 200, self.game_settings
        if path == "/lol-game-settings/v1/save":
            return 204, None
        if path.startswith("/lol-game-data/assets/aug/"):
            return 404, {}
        return 404, {"errorCode": "RESOURCE_NOT_FOUND", "message": path}


class FakeLcuServer:
    def __init__(self, world: World, root: str):
        self.world = world
        self.root = root
        self.lol_dir = os.path.join(root, "lol")
        os.makedirs(self.lol_dir, exist_ok=True)
        self.password = "soakpw"
        self.srv = None
        self.port = 0
        self.patched: list = []

    def start(self):
        world = self.world
        pw = self.password

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _do(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                if world.lcu_down:
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except Exception:
                        pass
                    return
                import base64
                if self.headers.get("Authorization") != "Basic " + base64.b64encode(f"riot:{pw}".encode()).decode():
                    return self._send(401, b'{"message":"bad auth"}')
                path = self.path.split("?")[0]
                f = world._fault(path)
                if f and f[0] == "status":
                    return self._send(f[1], b'{"httpStatus":%d,"message":"injected"}' % f[1])
                if method == "PATCH" and path == "/lol-game-settings/v1/game-settings":
                    try:
                        world.game_settings.update(json.loads(body or b"{}"))
                    except Exception:
                        pass
                st, obj = world.route(method, path)
                raw = b"" if obj is None else json.dumps(obj, ensure_ascii=False).encode()
                if f and f[0] == "half" and raw:
                    raw = raw[: max(1, len(raw) // 2)]
                self._send(st, raw)

            def _send(self, code, raw):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                if raw:
                    self.wfile.write(raw)

            def do_GET(self):
                self._do("GET")

            def do_PATCH(self):
                self._do("PATCH")

            def do_POST(self):
                self._do("POST")

            def do_PUT(self):
                self._do("PUT")

        crt, key = _cert(self.root)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(crt, key)
        self.srv.socket = ctx.wrap_socket(self.srv.socket, server_side=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="fake-lcu").start()
        self.write_lockfile()
        return self

    def write_lockfile(self):
        with open(os.path.join(self.lol_dir, "lockfile"), "w") as f:
            f.write(f"LeagueClient:4242:{self.port}:{self.password}:https")

    def remove_lockfile(self):
        try:
            os.remove(os.path.join(self.lol_dir, "lockfile"))
        except FileNotFoundError:
            pass

    def stop(self):
        if self.srv:
            self.srv.shutdown()
            self.srv.server_close()


# ------------------------------------------------------------------ 假 Live Client（挂在 watcher.live 上）
class LiveAdapter(requests.adapters.BaseAdapter):
    def __init__(self, world: World):
        super().__init__()
        self.world = world

    def send(self, request, **kw):
        w = self.world
        if not w.live_ok:
            raise requests.exceptions.ConnectionError("live client not running")
        path = request.url.split("/liveclientdata", 1)[-1]
        if path.startswith("/eventdata"):
            return make_response(request, 200, {"Events": list(w.live_events)})
        if path.startswith("/playerlist"):
            ps = []
            g = w.game or {}
            for t in (g.get("eog") or {}).get("teams", []):
                for p in t["players"]:
                    ps.append({"riotIdGameName": p.get("riotIdGameName", ""), "riotIdTagLine": p.get("riotIdTagLine", ""),
                               "summonerName": p.get("riotIdGameName", ""), "team": "ORDER" if t["teamId"] == 100 else "CHAOS",
                               "position": p.get("selectedPosition", ""), "isDead": False, "championName": p.get("championName", "")})
            return make_response(request, 200, ps)
        if path.startswith("/activeplayername"):
            return make_response(request, 200, json.dumps("Me#SMe"))
        return make_response(request, 404, {})

    def close(self):
        pass


# ------------------------------------------------------------------ 对局数据
def make_game(seed: int, mode: str, gid: int, remake: bool = False) -> dict:
    """排位 / 乱斗：r210_sim 的峡谷模拟（乱斗改模式名、地图）；斗魂：16 人 8 小队。本机 = Me（puuid 换成 PU["Me"]），Bob 是队友。"""
    import r210_sim
    if mode == "CHERRY":
        return _arena_game(seed, gid)
    mins = 3.2 if remake else (14 + seed % 20 if mode == "CLASSIC" else 12 + seed % 8)
    g = r210_sim.simulate(seed=seed, minutes=mins, game_id=gid)
    eog, match = g["eog"], g["match"]
    old_me, old_bob = f"puuid-{seed}-1", f"puuid-{seed}-2"
    rename = {old_me: PU["Me"], old_bob: PU["Bob"]}
    for t in eog["teams"]:
        for p in t["players"]:
            if p["puuid"] in rename:
                p["riotIdGameName"] = "Me" if p["puuid"] == old_me else "Bob"
                p["riotIdTagLine"] = "SMe" if p["puuid"] == old_me else "SBob"
                p["puuid"] = rename[p["puuid"]]
    eog["localPlayer"]["puuid"] = PU["Me"]
    for idt in match["participantIdentities"]:
        pl = idt["player"]
        if pl["puuid"] in rename:
            pl["gameName"] = "Me" if pl["puuid"] == old_me else "Bob"
            pl["puuid"] = rename[pl["puuid"]]
    if mode == "ARAM":
        eog["gameMode"] = match["gameMode"] = "ARAM"
        match["queueId"], match["mapId"] = 450, 12
        eog["queueId"] = 450
        for t in eog["teams"]:
            for p in t["players"]:
                p.pop("selectedPosition", None)
    else:
        eog["queueId"] = 420
    if remake:
        for t in eog["teams"]:
            for p in t["players"]:
                p["stats"]["GAME_ENDED_IN_EARLY_SURRENDER"] = 1
    return g


def _arena_game(seed: int, gid: int) -> dict:
    import random
    rng = random.Random(seed)
    ps = []
    names = ["Me", "Bob"] + [f"Arena{i}" for i in range(14)]
    for i in range(16):
        k, d, a = rng.randint(0, 15), rng.randint(0, 12), rng.randint(0, 15)
        st = {"CHAMPIONS_KILLED": k, "NUM_DEATHS": d, "ASSISTS": a, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": rng.randint(8000, 60000),
              "TOTAL_DAMAGE_TAKEN": rng.randint(8000, 60000), "TOTAL_HEAL": rng.randint(0, 20000), "GOLD_EARNED": rng.randint(5000, 15000),
              "LEVEL": 15, "WIN": 1 if i < 2 and seed % 2 == 0 else 0, "PLAYER_AUGMENT_1": 1001 + rng.randint(0, 39),
              "PLAYER_AUGMENT_2": 1001 + rng.randint(0, 39), "PLAYER_AUGMENT_3": 1001 + rng.randint(0, 39),
              "PLAYER_AUGMENT_4": 1001 + rng.randint(0, 39), "TOTAL_TIME_SPENT_DEAD": rng.randint(0, 100)}
        pu = PU.get(names[i], f"pu-arena-{seed}-{i}")
        ps.append({"puuid": pu, "riotIdGameName": names[i], "riotIdTagLine": "S" + names[i], "championId": 1 + rng.randint(0, 150),
                   "championName": f"Champ{i}", "teamId": 100 if i < 8 else 200, "stats": st, "playerSubteamId": i // 2 + 1,
                   "items": [0] * 7, "spell1Id": 0, "spell2Id": 0})
    eog = {"gameId": gid, "gameMode": "CHERRY", "gameLength": 900 + seed % 300, "queueId": 1700,
           "localPlayer": {"puuid": PU["Me"]},
           "teams": [{"teamId": 100, "isPlayerTeam": True, "isWinningTeam": seed % 2 == 0, "players": ps[:8]},
                     {"teamId": 200, "isPlayerTeam": False, "isWinningTeam": False, "players": ps[8:]}]}
    return {"eog": eog, "match": None, "timeline": None}


def live_events(game: dict) -> list:
    """Live Client 的事件：GameStart + 几次击杀（本机名字 Me）+ 结束。"""
    ev = [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.05}]
    others = [p["riotIdGameName"] for t in game["eog"]["teams"] for p in t["players"]][2:]
    for i in range(6):
        ev.append({"EventID": i + 1, "EventName": "ChampionKill", "EventTime": 60.0 * (i + 2),
                   "KillerName": "Me" if i % 2 == 0 else others[i % len(others)],
                   "VictimName": others[(i + 3) % len(others)] if i % 2 == 0 else "Me", "Assisters": []})
    ev.append({"EventID": 9, "EventName": "FirstBlood", "EventTime": 125.0, "Recipient": "Me"})
    return ev


# ------------------------------------------------------------------ 队友 Bob（同进程的另一份 PartySync）
class BobLcu:
    def __init__(self, world):
        self.w = world

    def get(self, path):
        if path == "/lol-summoner/v1/current-summoner":
            return {"gameName": "Bob", "tagLine": "SBob", "summonerLevel": 30, "puuid": PU["Bob"]}
        st, obj = self.w.route("GET", path)
        if st >= 400:
            raise KeyError(path)
        return obj


# ------------------------------------------------------------------ 沙箱
class Sandbox:
    def __init__(self, root=None, relay=True, bets=True, overlay=True, general=None, bob=True, prefix="ss-soak-"):
        self.tmp = root or tempfile.mkdtemp(prefix=prefix)
        os.environ["TMPDIR"] = os.path.join(self.tmp, "tmp")
        os.makedirs(os.environ["TMPDIR"], exist_ok=True)
        tempfile.tempdir = os.environ["TMPDIR"]
        self.data = os.path.join(self.tmp, "data")
        os.makedirs(self.data, exist_ok=True)
        shutil.copy(os.path.join(ROOT, "config.toml"), self.data)
        self.collector = Collector()
        root_log = logging.getLogger()
        root_log.addHandler(self.collector)
        root_log.setLevel(logging.DEBUG)
        Net.install()
        self.world = World()
        self.lcu = FakeLcuServer(self.world, self.tmp).start()
        self.webview = FakeWebview()
        sys.modules["webview"] = self.webview
        self.calls: list = []          # 退出顺序 / 网易云 / 后端的调用记录
        self.want_relay, self.want_bets, self.want_overlay = relay, bets, overlay
        self.general = dict(general or {})
        self.want_bob = bob
        self.relay = None
        self.bob = None
        self.app = None
        self.server = None

    # ---- 产品模块打桩（只换外部依赖，不碰产品逻辑）----
    def _patch(self):
        from seamstress import config, netease, app as A
        config.app_dir = lambda: self.data
        A.PORT = 0
        calls = self.calls

        def uncloak_all(reason="", timeout=None):
            calls.append("netease.uncloak_all")
            return True

        def quit_player():
            calls.append("netease.quit_player")
        netease.uncloak_all = uncloak_all
        netease.quit_player = quit_player
        netease.is_running = lambda: False

        def play_bg(url, fresh=False):              # Windows 上是 ShellExecute + 窗口隐身；这里只记一笔（play() 本身的逻辑照跑）
            calls.append("netease.play_bg")
        netease._play_windows_background = play_bg
        self._orig_exit = os._exit

    def boot(self, start_threads=True):
        self._patch()
        from seamstress import app as A
        if self.want_relay:
            from mock_relay import MockRelay
            self.relay = MockRelay()
            self.relay_url = self.relay.start()
        t0 = time.perf_counter()
        a = A.App()
        self.t_init = time.perf_counter() - t0
        self.app = a
        g = a.cfg.general
        g.update(league_path=self.lcu.lol_dir, auto_update=False, overlay=self.want_overlay, bets_mini=self.want_bets,
                 party_relay=self.relay_url if self.relay else "", relay_mode="custom" if self.relay else "",
                 party_sync=False, discord_report=False, opgg_ref=False, voice_enabled=False)
        g.update(self.general)
        a.engine.backend = FakeBackend(self.calls)
        a.watcher.lcu.league_path = self.lcu.lol_dir      # LcuClient 建的时候记下了 league_path
        a.watcher.live.mount("https://127.0.0.1:2999", LiveAdapter(self.world))
        a.party.poll_secs = 0.2
        try:                                           # 2.3.3 没有 miniwin / 押注小窗（性能对比时同一个沙箱跑两个版本）
            from seamstress.miniwin import Rect
            for mw in (a.overlay, getattr(a, "bets_mini", None)):
                if mw is not None:
                    mw.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
                    mw.client_fn = lambda: Rect(320, 180, 1280, 720)
        except ImportError:
            pass
        if start_threads:
            self.start_threads()
        return a

    def start_threads(self):
        a = self.app
        self.server = a.make_server()
        threading.Thread(target=self.server.serve_forever, daemon=True, name="app-http").start()
        a.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        a.window = self.webview.create_window("Seamstress", a.url)
        a.window_ok, a.browser_mode = True, False
        if hasattr(a, "_on_main_closing"):              # 和 App.run() 一样挂上主窗口 closing（系统关窗 → 先关小窗）
            a.window.events.closing += a._on_main_closing
        a.engine.start()
        a.director.start()
        a.party.start()
        threading.Thread(target=a._coin_ticker, daemon=True, name="coins").start()
        if self.want_bob and self.relay:
            self._start_bob()

    def _start_bob(self):
        from seamstress import coins as C, config, friends as F, party
        d = os.path.join(self.tmp, "bob")
        os.makedirs(d, exist_ok=True)
        cfg = config.load(os.path.join(ROOT, "config.toml"))
        cfg.general.update(party_sync=False, party_relay=self.relay_url, relay_mode="custom", player="netease")
        self.bob_dir = types.SimpleNamespace(phase="Lobby", following=False)
        coins = C.Coins(os.path.join(d, "coins.json"))
        coins.welcome(None)
        lib = types.SimpleNamespace(scene_tracks=lambda s: [], scene_fallback=lambda s: None)
        eng = types.SimpleNamespace(current=None, play_remote=lambda *a, **k: None, stop_music=lambda *a, **k: None)
        self.bob = party.PartySync(cfg, lib, eng, self.bob_dir, lambda: BobLcu(self.world), "2.4.0",
                                   coins=coins, friends=F.Friends(os.path.join(d, "friends.json")))
        self.bob.poll_secs = 0.2
        self.bob.start()

    # ---- 驱动 ----
    def poll(self, n=1, gap=0.05):
        """跑 n 次产品自己的阶段轮询（Watcher._poll_phase / _poll_live，和 run() 里的同一组函数）。"""
        w = self.app.watcher
        for _ in range(n):
            w._poll_phase()
            if w.phase in ("GameStart", "InProgress", "Reconnect") or w.phase == "None":
                w._poll_live()
            if self.bob is not None:
                self.bob_dir.phase = self.world.phase if self.world.phase not in ("None",) else "None"
            time.sleep(gap)

    def set_phase(self, ph, polls=2):
        self.world.phase = ph
        self.poll(polls)

    def wait(self, cond, secs=10.0, step=0.05, poll=True):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if cond():
                return True
            if poll:
                self.poll(1, gap=step)
            else:
                time.sleep(step)
        return bool(cond())

    # ---- 观测 ----
    @staticmethod
    def threads() -> list:
        return [t for t in threading.enumerate()]

    @staticmethod
    def thread_names() -> collections.Counter:
        return collections.Counter(t.name for t in threading.enumerate())

    @staticmethod
    def live_timers() -> list:
        return [t for t in threading.enumerate() if isinstance(t, threading.Timer) and t.is_alive()]

    def minis(self) -> dict:
        a = self.app
        bm = getattr(a, "bets_mini", None)
        return {"overlay": a.overlay.win is not None, "bets_mini": bm is not None and bm.win is not None,
                "fake_windows_alive": len([w for w in self.webview.alive() if w is not a.window])}

    def rss_mb(self) -> float:
        import psutil
        return psutil.Process().memory_info().rss / 1e6

    def stop(self):
        try:
            if self.bob:
                self.bob.stop()
        except Exception:
            pass
        try:
            if self.server:
                self.server.shutdown()
                self.server.server_close()
        except Exception:
            pass
        try:
            self.lcu.stop()
        except Exception:
            pass
        logging.getLogger().removeHandler(self.collector)
