"""R211：OP.GG 参考数据（公开的 MCP 接口，JSON-RPC over HTTP）。

- **只在一局结束之后**调用，只查这一局出现的英雄 / 对位；发出去的只有 英雄名 / 分路 / 段位档——
  不带 Riot ID、puuid、对局 id、任何用户信息；User-Agent 和 `client_app` 都是固定的 "Seamstress/<版本>"
  （同一个版本的所有用户完全一样，按 OP.GG 服务说明的要求报应用名）。
- **克制**：最多 `WORKERS` = 2 个请求同时进行，相邻两次请求至少隔 `SPACING` 秒；每次请求有总时限 `DEADLINE`
  （墙钟，含一点一点往外滴的响应体），到点就放弃，不占着位置拖后面的战报。
- 结果缓存在本机 `opgg_cache.json`：24 小时内一定不重取；同一版本内一直用（最多 `SAME_PATCH_TTL`）；
  换版本后旧数据仍可用到 `STALE_MAX`，同时后台重取。失败也缓存（24 小时内不再试同一条）。
- **不拖赛后流程**：`gather()` 最多等 `budget` 秒（默认 2.5，上限 3）；没等到的条目本局按"没有数据"算，
  后台线程继续把缓存填上，下一局就有了。
- **彻底隔离**：这里的任何错误（断网、超时、格式变了、被拒）都只是"没有数据"，不向上抛。
  连续失败 `BREAK_FAILS` 次后歇 `BREAK_S` 秒；每天最多 `DAILY_CAP` 次请求。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time

from . import atomic
from .version import APP_VERSION

log = logging.getLogger(__name__)

URL = "https://mcp-api.op.gg/mcp"
UA = f"Seamstress/{APP_VERSION}"                  # 如实的应用名 / 版本；不含任何用户信息
CLIENT_APP = f"Seamstress/{APP_VERSION}"          # OP.GG 的服务说明请调用方用 `client_app` 报应用名和版本；所有用户相同
V = 1
DAY = 86400.0
MIN_TTL = DAY                                     # 24 小时内不重取（包括失败的条目）
SAME_PATCH_TTL = 21 * DAY                         # 同一版本内最多用这么久
NO_PATCH_TTL = 7 * DAY                            # 读不到版本号时
STALE_MAX = 45 * DAY                              # 过期但还能用（后台重取）；再老就丢
MAX_ENTRIES = 3000
BUDGET_MAX = 3.0
HTTP_TIMEOUT = (2.0, 3.0)                         # 单次请求（连接, 每次读取）
DEADLINE = 6.0                                    # 单次请求的总时限（墙钟，从发出到读完响应体）
HARD_GRACE = 1.0                                  # 传输自己没在时限内收场时，再给这么多秒，之后不再等它（结果丢掉）
MAX_BYTES = 512 * 1024
WORKERS = 2                                       # 同时最多 2 个请求
SPACING = 0.25                                    # 相邻两次请求开始之间至少隔这么久（秒）
PER_GAME_CAP = 20                                 # 一局最多发这么多次请求
DAILY_CAP = 300
BREAK_FAILS, BREAK_S = 3, 1800.0

POS = {"TOP": "top", "JUNGLE": "jungle", "MIDDLE": "mid", "BOTTOM": "adc", "UTILITY": "support"}
TIERS = ("iron", "bronze", "silver", "gold", "platinum", "emerald", "diamond", "master", "grandmaster", "challenger")

ANALYSIS_FIELDS = ["data.summary.positions[].name", "data.summary.positions[].stats.{kda,play,win_rate}",
                   "data.summary.positions[].counters[].{champion_id,play,win}",
                   "data.weak_counters[].{champion_id,play,win}", "data.strong_counters[].{champion_id,play,win}"]
META_FIELDS = [f"data.positions.{p}[].{{champion,play,kill,win_rate,kda}}" for p in ("top", "jungle", "mid", "adc", "support")]


# ---------------------------------------------------------------- 解析
class ParseError(ValueError):
    pass


class ToolError(ValueError):
    """服务器正常回答了，但这个请求没有数据（JSON-RPC error / isError，例如英雄名认不出、这个对位没数据）。
    不算"连不上"：不计入熔断。"""


_NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_STR = json.JSONDecoder()


def parse_compact(text: str):
    """OP.GG 的紧凑文本：若干行 `class 名: 字段,字段`，空行，然后一个构造式 `名(值, …)`。→ 嵌套 dict / list。
    直接是 JSON 的（对位指南）原样解析。认不出来 → ParseError。"""
    if not isinstance(text, str) or len(text) > 4 * MAX_BYTES:
        raise ParseError("bad text")
    s = text.strip()
    if s[:1] in "{[":
        try:
            return json.loads(s)
        except ValueError as e:
            raise ParseError(str(e)) from None
    head, sep, body = s.partition("\n\n")
    if not sep:
        raise ParseError("no body")
    classes = {}
    for line in head.splitlines():
        m = re.fullmatch(r"class (\w+):\s*(.*)", line.strip())
        if m:
            classes[m.group(1)] = [f for f in m.group(2).split(",") if f]
    pos = 0
    n = len(body)

    def ws():
        nonlocal pos
        while pos < n and body[pos] in " \n\t\r":
            pos += 1

    def value(depth: int):
        nonlocal pos
        if depth > 40:
            raise ParseError("too deep")
        ws()
        if pos >= n:
            raise ParseError("eof")
        c = body[pos]
        if c == '"':
            try:
                v, pos = _STR.raw_decode(body, pos)
            except ValueError as e:
                raise ParseError(str(e)) from None
            return v
        if c == "[":
            pos += 1
            return seq("]", depth)
        m = _NUM.match(body, pos)
        if m:
            pos = m.end()
            t = m.group(0)
            return float(t) if any(x in t for x in ".eE") else int(t)
        m = _NAME.match(body, pos)
        if not m:
            raise ParseError(f"unexpected {c!r} at {pos}")
        name = m.group(0)
        pos = m.end()
        if name in ("null", "true", "false"):
            return {"null": None, "true": True, "false": False}[name]
        ws()
        if pos >= n or body[pos] != "(":
            raise ParseError(f"expected ( after {name}")
        pos += 1
        vals = seq(")", depth)
        fields = classes.get(name)
        return dict(zip(fields, vals)) if fields is not None and len(fields) == len(vals) else {"_": vals}

    def seq(close: str, depth: int) -> list:
        nonlocal pos
        out = []
        ws()
        if pos < n and body[pos] == close:
            pos += 1
            return out
        while True:
            out.append(value(depth + 1))
            ws()
            if pos >= n:
                raise ParseError("eof in list")
            if body[pos] == ",":
                pos += 1
                continue
            if body[pos] == close:
                pos += 1
                return out
            raise ParseError(f"unexpected {body[pos]!r} at {pos}")

    return value(0)


def norm_name(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _f(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _vs(rows, into: dict) -> None:
    for r in rows if isinstance(rows, list) else ():
        if not isinstance(r, dict):
            continue
        cid, play, win = _f(r.get("champion_id")), _f(r.get("play")), _f(r.get("win"))
        if cid and play and play > 0 and win is not None and 0 <= win <= play:
            into[str(int(cid))] = [int(play), int(win)]


def extract_analysis(obj, pos: str) -> dict | None:
    """英雄分析 → {"kda", "play", "wr", "vs": {对手 id: [场次, 我方胜场]}}；这个分路没有数据 → None。"""
    data = (obj or {}).get("data") if isinstance(obj, dict) else None
    summ = (data or {}).get("summary") if isinstance(data, dict) else None
    want = pos.upper()
    hit = next((p for p in (summ or {}).get("positions") or [] if isinstance(p, dict) and str(p.get("name") or "").upper() == want), None)
    st = (hit or {}).get("stats")
    if not isinstance(st, dict) or not _f(st.get("kda")) or not _f(st.get("play")):
        return None
    vs: dict = {}
    _vs(hit.get("counters"), vs)
    _vs(data.get("weak_counters"), vs)
    _vs(data.get("strong_counters"), vs)
    return {"kda": _f(st.get("kda")), "play": int(_f(st.get("play"))), "wr": _f(st.get("win_rate")), "vs": vs}


def extract_meta(obj) -> dict | None:
    """分路强度表 → {分路: {规范化英雄名: [场次, 场均击杀, KDA]}, "avg": {分路: [场均击杀, KDA]}}（按场次加权的分路平均）。"""
    ps = ((obj or {}).get("data") or {}).get("positions") if isinstance(obj, dict) else None
    if not isinstance(ps, dict):
        return None
    out, avg = {}, {}
    for pos in POS.values():
        rows = {}
        for r in ps.get(pos) or []:
            if not isinstance(r, dict):
                continue
            play, kill, kda = _f(r.get("play")), _f(r.get("kill")), _f(r.get("kda"))
            name = norm_name(r.get("champion"))
            if name and play and play >= 200 and kill is not None and kda:
                rows[name] = [int(play), round(kill / play, 3), kda]
        if len(rows) >= 10:
            tot = sum(v[0] for v in rows.values())
            out[pos] = rows
            avg[pos] = [round(sum(v[0] * v[1] for v in rows.values()) / tot, 3), round(sum(v[0] * v[2] for v in rows.values()) / tot, 3)]
    if not out:
        return None
    out["avg"] = avg
    return out


def extract_guide(obj, me_name: str, opp_name: str) -> tuple[dict | None, dict | None]:
    """对位指南 → (本英雄对所有对手的 {对手 id: [场次, 胜场]}, 这一对的 {"lane": ±1/0, "solo": ±1/0})。"""
    data = (obj or {}).get("data") if isinstance(obj, dict) else None
    if not isinstance(data, dict):
        return None, None
    vs: dict = {}
    _vs(data.get("counters"), vs)
    me, opp = norm_name(obj.get("my_champion") or me_name), norm_name(obj.get("opponent_champion") or opp_name)

    def side(v) -> int:
        k = norm_name(v)
        return 0 if not k or me == opp else 1 if k == me else -1 if k == opp else 0

    pair = {"lane": side(data.get("lane_advantage_champion")), "solo": side(data.get("lane_solo_kill_advantage_champion"))}
    return (vs or None), pair


# ---------------------------------------------------------------- 请求
def http_post(body: dict, deadline: float = DEADLINE):
    """默认传输：一次 JSON-RPC 调用 → 返回 JSON（dict）。出错抛异常（由 Client 接住）。
    总时限 `deadline` 秒（墙钟）：响应体分块读，每块之间看一次表，慢慢滴的服务器到点就断。"""
    import requests
    end = time.monotonic() + max(0.1, float(deadline))
    r = requests.post(URL, json=body, timeout=(HTTP_TIMEOUT[0], min(HTTP_TIMEOUT[1], max(0.1, end - time.monotonic()))), stream=True,
                      headers={"content-type": "application/json", "accept": "application/json, text/event-stream", "user-agent": UA})
    try:
        r.raise_for_status()
        buf = bytearray()
        read1 = getattr(r.raw, "read1", None)
        while True:
            if time.monotonic() >= end:
                raise TimeoutError("OP.GG response over the deadline")
            chunk = read1(65536, decode_content=True) if read1 else r.raw.read(4096, decode_content=True)
            if not chunk:
                break
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise ValueError("response too large")
    finally:
        r.close()
    text = bytes(buf).decode("utf-8", "replace").strip()
    if text.startswith("event:") or text.startswith("data:"):          # text/event-stream：取最后一个 data 行
        lines = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = lines[-1] if lines else ""
    return json.loads(text)


def tool_text(res) -> str:
    """JSON-RPC 结果 → 工具返回的文本；error → ValueError。"""
    if isinstance(res, dict) and res.get("error"):
        raise ToolError(str(res.get("error"))[:200])
    if not isinstance(res, dict) or not isinstance(res.get("result"), dict):
        raise ValueError("bad response")
    if res["result"].get("isError"):
        raise ToolError("tool error")
    for c in res["result"].get("content") or []:
        if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str):
            return c["text"]
    raise ValueError("no text")


def _call(name: str, args: dict) -> dict:
    if CLIENT_APP:
        args = dict(args, client_app=CLIENT_APP)
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}


def k_meta() -> str:
    return "meta"


def k_an(og: str, pos: str, tier: str) -> str:
    return f"an|{og}|{pos}|{tier or 'all'}"


def k_tb(og: str, pos: str) -> str:
    return f"tb|{og}|{pos}"


def k_mu(a: str, b: str, pos: str) -> str:
    return f"mu|{a}|{b}|{pos}"


class Client:
    """磁盘缓存 + 后台取数。`post(body) -> dict` 可注入（测试 / 离线）；`enabled()` 为假时什么都不发，也不读缓存。"""

    def __init__(self, path: str | None, enabled=lambda: True, post=None, clock=time.time):
        self.path = path
        self.enabled = enabled
        self.post = post or http_post
        self.clock = clock
        self.lock = threading.RLock()
        self.flying: dict = {}                     # 缓存键 → threading.Event（正在取）
        self.sem = threading.BoundedSemaphore(WORKERS)
        self.gen = 0                               # clear() 加一：清除之前发出去的请求回来后不再写进缓存
        self.next_at = 0.0                         # 下一个请求最早什么时候开始（monotonic，SPACING）
        self.fails = 0
        self.until = 0.0                           # 熔断到这个时刻
        self.calls = 0                             # 本进程发出的请求数（测试 / 诊断）
        self.dropped = 0                           # 载入时丢掉的过期条目数
        self.data = self._load()

    # ---- 存储 ----
    def _empty(self) -> dict:
        return {"v": V, "day": "", "n": 0, "e": {}}

    def _load(self) -> dict:
        if not self.path:
            return self._empty()
        try:
            d = json.loads(atomic.read_text(self.path))
            if not isinstance(d, dict) or d.get("v") != V or not isinstance(d.get("e"), dict):
                raise ValueError("bad cache")
            now = self.clock()                     # 启动时就丢掉超过 STALE_MAX 的条目
            e = {k: e for k, e in d["e"].items() if isinstance(e, dict) and isinstance(e.get("t"), (int, float))
                 and 0 <= now - e["t"] < STALE_MAX}
            self.dropped = len(d["e"]) - len(e)
            return {"v": V, "day": str(d.get("day") or ""), "n": int(d.get("n") or 0), "e": e}
        except FileNotFoundError:
            return self._empty()
        except Exception:
            log.info("OP.GG 缓存读不了，重建")
            return self._empty()
        finally:
            self._rm_temps(stale_s=3600.0)

    def _rm_temps(self, stale_s: float = 0.0) -> None:
        """没写完留下的临时文件（`opgg_cache.json.*.tmp` / 旧的 `.tmp`）：超过 stale_s 秒的删掉。"""
        try:
            d = os.path.dirname(os.path.abspath(self.path))
            for n in os.listdir(d):
                f = os.path.join(d, n)
                if atomic.is_temp_of(self.path, n) and time.time() - os.path.getmtime(f) >= stale_s:
                    os.remove(f)
        except OSError:
            pass

    def save(self) -> None:
        if not self.path:
            return
        with self.lock:
            now = self.clock()
            e = {k: v for k, v in self.data["e"].items() if now - v["t"] < STALE_MAX}
            if len(e) > MAX_ENTRIES:
                e = dict(sorted(e.items(), key=lambda kv: -kv[1]["t"])[:MAX_ENTRIES])
            self.data["e"] = e
            text = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
            return atomic.write_text(self.path, text)          # 在锁里写：clear 和后台保存不会交错

    def clear(self) -> bool:
        """清空缓存（每天的请求计数保留：清除不能绕过 DAILY_CAP）；正在飞的请求回来后不再写入。返回是否写盘成功。"""
        with self.lock:
            self.gen += 1
            self.data = dict(self._empty(), day=self.data.get("day", ""), n=self.data.get("n", 0))
            ok = self.save()
            if self.path:
                self._rm_temps()
        return ok

    # ---- 读 ----
    def fresh(self, key: str, patch: str) -> bool:
        e = self.data["e"].get(key)
        if not e:
            return False
        age = self.clock() - e["t"]
        if age < 0:
            return False
        if age < MIN_TTL:
            return True
        if not patch:                              # 不知道当前版本：按一周算
            return age < NO_PATCH_TTL
        return e.get("p") == patch and age < SAME_PATCH_TTL

    def get(self, key: str):
        """缓存里的数据（没过 `STALE_MAX` 就给，新不新鲜不管）；没有 / 上次失败 → None。停用时永远 None。"""
        try:
            if not self.enabled():
                return None
            with self.lock:
                e = self.data["e"].get(key)
                return e.get("d") if e and 0 <= self.clock() - e["t"] < STALE_MAX else None
        except Exception:
            return None

    # ---- 取 ----
    def _put(self, key: str, data, patch: str, gen: int | None = None) -> None:
        with self.lock:
            if gen is not None and gen != self.gen:  # 发出之后被清除过：丢掉
                return
            old = self.data["e"].get(key)
            if data is None and old and old.get("d") is not None and self.clock() - old["t"] < STALE_MAX:
                old["r"] = self.clock()            # 重取失败：留着旧数据，只记下试过了
                return
            self.data["e"][key] = {"t": self.clock(), "p": patch, "d": data}

    def _recent_try(self, key: str) -> bool:
        e = self.data["e"].get(key)
        return bool(e and 0 <= self.clock() - float(e.get("r") or 0) < MIN_TTL)

    def _allow(self) -> bool:
        with self.lock:
            now = self.clock()
            if now < self.until:
                return False
            day = time.strftime("%Y-%m-%d", time.gmtime(now))
            if self.data["day"] != day:
                self.data["day"], self.data["n"] = day, 0
            if self.data["n"] >= DAILY_CAP:
                return False
            self.data["n"] += 1
            self.calls += 1
            return True

    def _note(self, ok: bool) -> None:
        with self.lock:
            self.fails = 0 if ok else self.fails + 1
            if self.fails >= BREAK_FAILS:
                self.until = self.clock() + BREAK_S
                self.fails = 0
                log.info("OP.GG 连续失败，暂停 %d 分钟", BREAK_S // 60)

    def _space(self) -> float:
        """相邻两次请求开始之间至少隔 SPACING 秒。返回这次请求排到的开始时刻（monotonic）。"""
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next_at)
            self.next_at = at + SPACING
        while True:                                # Windows 的 sleep 可能比 monotonic 早醒一个时钟刻度（约 15 ms）
            left = at - time.monotonic()
            if left <= 0:
                return at
            time.sleep(left)

    def _post(self, body: dict):
        """带硬时限的一次请求：传输在 DEADLINE + HARD_GRACE 内没回来就不等了（那条线程自己收场，结果丢掉）。"""
        box: dict = {}

        def go():
            try:
                box["r"] = self.post(body)
            except BaseException as e:      # noqa: BLE001 — 原样交给调用方
                box["e"] = e
        th = threading.Thread(target=go, daemon=True, name="opgg-http")
        th.start()
        th.join(DEADLINE + HARD_GRACE)
        if th.is_alive():
            raise TimeoutError("OP.GG request over the deadline")
        if "e" in box:
            raise box["e"]
        return box.get("r")

    def _run(self, job: dict, patch: str, done: threading.Event, gen: int | None = None) -> None:
        """一个后台任务 = 一次请求；结果写进 1–2 个缓存键。永不抛。"""
        gen = self.gen if gen is None else gen
        try:
            with self.sem:
                self._space()
                if gen != self.gen or not self._allow():
                    return
                kind = job["kind"]
                try:
                    if kind == "meta":
                        txt = tool_text(self._post(_call("lol_list_lane_meta_champions", {"position": "all", "desired_output_fields": META_FIELDS})))
                        out = {k_meta(): extract_meta(parse_compact(txt))}
                    elif kind == "an":
                        args = {"game_mode": "ranked", "champion": job["og"], "position": job["pos"], "desired_output_fields": ANALYSIS_FIELDS}
                        if job["tier"]:
                            args["tier"] = job["tier"]
                        txt = tool_text(self._post(_call("lol_get_champion_analysis", args)))
                        out = {k_an(job["og"], job["pos"], job["tier"]): extract_analysis(parse_compact(txt), job["pos"])}
                    else:
                        txt = tool_text(self._post(_call("lol_get_lane_matchup_guide", {"position": job["pos"], "my_champion": job["og"],
                                                                                    "opponent_champion": job["opp"]})))
                        vs, pair = extract_guide(parse_compact(txt), job["og"], job["opp"])
                        out = {k_tb(job["og"], job["pos"]): vs, k_mu(job["og"], job["opp"], job["pos"]): pair}
                    self._note(True)
                except ToolError as e:                 # 服务器在，只是没有这条数据：缓存"没有"，不算故障
                    log.info("OP.GG 没有这条数据（%s）：%s", job.get("kind"), str(e)[:120])
                    out = {k: None for k in job["keys"]}
                except Exception as e:
                    log.info("OP.GG 请求失败（%s）：%s", job.get("kind"), str(e)[:120])
                    self._note(False)
                    out = {k: None for k in job["keys"]}
                for k, d in out.items():
                    self._put(k, d, patch, gen)
        except Exception:
            log.debug("OP.GG 后台任务出错", exc_info=True)
        finally:
            with self.lock:
                for k in job["keys"]:
                    self.flying.pop(k, None)
            done.set()

    def gather(self, jobs: list, patch: str = "", budget: float = 2.5) -> int:
        """把还不新鲜的条目放到后台去取，最多等 `budget` 秒（≤ 3）。返回这次启动的请求数。永不抛、永不超时。"""
        try:
            if not self.enabled() or not jobs:
                return 0
            waits, started = [], 0
            with self.lock:
                for job in jobs:
                    keys = job["keys"]
                    if all(self.fresh(k, patch) or self._recent_try(k) for k in keys):
                        continue
                    fly = next((self.flying[k] for k in keys if k in self.flying), None)
                    if fly is not None:
                        waits.append(fly)
                        continue
                    if started >= PER_GAME_CAP or self.clock() < self.until:
                        continue
                    ev = threading.Event()
                    for k in keys:
                        self.flying[k] = ev
                    waits.append(ev)
                    started += 1
                    threading.Thread(target=self._run, args=(job, patch, ev, self.gen), daemon=True, name="opgg").start()
            if started:
                threading.Thread(target=self._save_after, args=(list(waits),), daemon=True, name="opgg-save").start()
            end = time.monotonic() + max(0.0, min(BUDGET_MAX, float(budget)))
            for ev in waits:
                left = end - time.monotonic()
                if left <= 0:
                    break
                ev.wait(left)
            return started
        except Exception:
            log.debug("OP.GG gather 出错", exc_info=True)
            return 0

    def _save_after(self, waits: list) -> None:
        for ev in waits:
            ev.wait(DEADLINE + HARD_GRACE + 30)
        self.save()


def job_meta() -> dict:
    return {"kind": "meta", "keys": [k_meta()]}


def job_analysis(og: str, pos: str, tier: str) -> dict:
    return {"kind": "an", "og": og, "pos": pos, "tier": tier, "keys": [k_an(og, pos, tier)]}


def job_guide(og: str, opp: str, pos: str) -> dict:
    return {"kind": "mu", "og": og, "opp": opp, "pos": pos, "keys": [k_tb(og, pos), k_mu(og, opp, pos)]}
