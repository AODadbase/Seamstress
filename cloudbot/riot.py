"""Riot API 客户端（云端机器人用；同步，跑在一条工作线程里）。

- 区域路由：平台（na1 / euw1 / kr …）→ spectator-v5、summoner-v4 用平台主机；match-v5 用大区主机（americas / europe / asia / sea）。
- 限流：个人密钥（Personal / Development Key）是每 1 秒 20 次、每 2 分钟 100 次（按整个应用算）。`RateLimiter` 在本地先排队，
  发出去的请求永远不超过这两个窗口；生产密钥的额度更大，用 RIOT_RATE 环境变量改（见 config.py）。
- 429：按 `Retry-After`（秒）整体暂停（所有请求一起等），然后重试；没有这个头 → 指数退避 1、2、4 秒。最多重试 `MAX_RETRIES` 次。
- 5xx / 连不上：退避后重试同样次数；404 = 没有（不在对局里 / 对局详情还没出来）→ None。
- REVIEW-1 B1：重试完还不行（5xx、连不上、429 用完、200 但不是 JSON）→ `RiotUnavailable`，**不**返回 None：
  调用方要能分清"Riot 明确说没有"（404）和"这次不知道"，后者不能当成对局结束。
- 401 / 403：密钥无效、过期（开发密钥 24 小时过期），或没有这个接口的权限（403）→ `RiotAuthError`，调用方记一次日志。

不记任何请求地址里的 puuid（日志只写接口名和状态码）。
"""
from __future__ import annotations

import collections
import logging
import threading
import time
from urllib.parse import quote

import requests

log = logging.getLogger(__name__)

REGIONAL = {
    "na1": "americas", "br1": "americas", "la1": "americas", "la2": "americas",
    "euw1": "europe", "eun1": "europe", "tr1": "europe", "ru": "europe", "me1": "europe",
    "kr": "asia", "jp1": "asia",
    "oc1": "sea", "ph2": "sea", "sg2": "sea", "th2": "sea", "tw2": "sea", "vn2": "sea",
}
PLATFORMS = tuple(REGIONAL)
PERSONAL_LIMITS = ((20, 1.0), (100, 120.0))
MAX_RETRIES = 3
TIMEOUT = 10.0


class RiotAuthError(Exception):
    """密钥无效 / 过期 / 没有这个接口的权限（401、403）。"""


class RiotUnavailable(Exception):
    """这次没拿到确定的答案（5xx / 连不上 / 429 重试用完）：不等于 404。"""


def platform_of(region: str, default: str = "na1") -> str:
    r = str(region or "").strip().lower()
    return r if r in REGIONAL else default


def regional_of(platform: str) -> str:
    return REGIONAL.get(str(platform or "").lower(), "americas")


def match_id_of(platform: str, game_id) -> str:
    """match-v5 的对局 id："NA1_5300000001"（只用来查 Riot；发给中转的 match_id 是纯数字 gameId，见 adapter.match_id）。"""
    return f"{str(platform).upper()}_{int(game_id)}"


def parse_limits(spec: str):
    """"20:1,100:120" → ((20, 1.0), (100, 120.0))；认不出 → 个人密钥的默认值。"""
    try:
        out = tuple((int(n), float(s)) for n, s in (part.split(":") for part in str(spec).split(",") if part.strip()))
        return out if out and all(n > 0 and s > 0 for n, s in out) else PERSONAL_LIMITS
    except (TypeError, ValueError):
        return PERSONAL_LIMITS


class RateLimiter:
    """滑动窗口：每个 (次数, 秒) 窗口里最多这么多次。`acquire()` 阻塞到可以发为止；`pause(s)` = 429 之后整体暂停。
    clock / sleep 可注入（测试用假时钟）。线程安全。"""

    def __init__(self, limits=PERSONAL_LIMITS, clock=time.monotonic, sleep=time.sleep):
        self.limits = tuple(limits)
        self.clock, self.sleep = clock, sleep
        self.hist = collections.deque()
        self.until = 0.0
        self.lock = threading.Lock()

    def _wait_for(self, now: float) -> float:
        w = max(0.0, self.until - now)
        span = max(s for _n, s in self.limits)
        while self.hist and self.hist[0] <= now - span:
            self.hist.popleft()
        for n, s in self.limits:
            recent = [t for t in self.hist if t > now - s]
            if len(recent) >= n:
                w = max(w, recent[-n] + s - now)
        return w

    def acquire(self) -> float:
        """→ 一共等了多少秒。"""
        waited = 0.0
        while True:
            with self.lock:
                now = self.clock()
                w = self._wait_for(now)
                if w <= 0:
                    self.hist.append(now)
                    return waited
            self.sleep(w)
            waited += w

    def try_acquire(self) -> float:
        """不阻塞：能发 → 记一次、返回 0；不能 → 还要等几秒（> 0）。/最近对战 在 asyncio 里等，不占 Riot 工作线程。"""
        with self.lock:
            now = self.clock()
            w = self._wait_for(now)
            if w <= 0:
                self.hist.append(now)
                return 0.0
            return w

    def headroom(self) -> int:
        """现在每个窗口里还剩几次（取最小的）；暂停中 → 0。/最近对战 用它给自动战报让路。"""
        with self.lock:
            now = self.clock()
            if self.until > now:
                return 0
            return min(n - sum(1 for t in self.hist if t > now - s) for n, s in self.limits)

    def pause(self, seconds: float) -> None:
        with self.lock:
            self.until = max(self.until, self.clock() + max(0.0, float(seconds)))


class RiotClient:
    def __init__(self, key: str, session=None, limiter: RateLimiter | None = None, sleep=time.sleep, retries: int = MAX_RETRIES):
        self.key = str(key or "").strip()
        self.session = session or requests.Session()
        self.limiter = limiter or RateLimiter()
        self.sleep = sleep
        self.retries = retries
        self.calls = 0                       # 真正发出去的请求数（测试 / 日志）

    def _get(self, host: str, path: str, what: str, params: dict | None = None):
        """→ JSON | None（404）。429 / 5xx / 连不上 → 退避重试；重试完还不行 → RiotUnavailable（B1：不当成 404）。"""
        url = f"https://{host}.api.riotgames.com{path}"
        for attempt in range(self.retries + 1):
            self.limiter.acquire()
            self.calls += 1
            try:
                r = self.session.get(url, headers={"X-Riot-Token": self.key}, params=params, timeout=TIMEOUT)
            except requests.RequestException as e:
                log.info("Riot %s 连不上（%s）", what, e.__class__.__name__)
                if attempt < self.retries:
                    self.sleep(2 ** attempt)
                continue
            code = r.status_code
            if code == 200:
                try:
                    return r.json()
                except ValueError:
                    log.info("Riot %s 返回的不是 JSON", what)
                    if attempt < self.retries:
                        self.sleep(2 ** attempt)
                    continue
            if code == 404:
                return None
            if code in (401, 403):
                raise RiotAuthError(f"{what}: HTTP {code}")
            if code == 429:
                try:
                    ra = float(r.headers.get("Retry-After") or 0)
                except (TypeError, ValueError):
                    ra = 0.0
                wait = ra if ra > 0 else float(2 ** attempt)
                log.info("Riot %s 被限流（%s），%.0f 秒后再试", what, r.headers.get("X-Rate-Limit-Type") or "?", wait)
                self.limiter.pause(wait)          # 所有请求一起等（下一次 acquire 会睡到那时）
                continue
            log.info("Riot %s HTTP %s", what, code)
            if attempt < self.retries:
                self.sleep(2 ** attempt)
        raise RiotUnavailable(what)

    # ---- 接口
    def active_game(self, puuid: str, platform: str):
        """spectator-v5：正在进行的对局（CurrentGameInfo：gameId、platformId、participants[].puuid …）；不在对局里（404）→ None；
        Riot 出错 → RiotUnavailable。"""
        return self._get(platform_of(platform), f"/lol/spectator/v5/active-games/by-summoner/{quote(puuid, safe='')}", "spectator")

    def match(self, match_id: str, platform: str):
        return self._get(regional_of(platform), f"/lol/match/v5/matches/{quote(match_id, safe='')}", "match")

    def timeline(self, match_id: str, platform: str):
        return self._get(regional_of(platform), f"/lol/match/v5/matches/{quote(match_id, safe='')}/timeline", "timeline")

    def last_match_id(self, puuid: str, platform: str, start_time: float | None = None) -> str:
        """这个人最近一局的 match-v5 id（富状态里拿不到 gameId 时退而求其次）；start_time = epoch 秒（只要这之后开始的）。"""
        params = {"start": 0, "count": 1}
        if start_time:
            params["startTime"] = int(start_time)
        ids = self._get(regional_of(platform), f"/lol/match/v5/matches/by-puuid/{quote(puuid, safe='')}/ids", "match ids", params)
        return str(ids[0]) if isinstance(ids, list) and ids else ""

    # ---- /最近对战（cloudbot/recent.py）
    def account(self, name: str, tag: str):
        """account-v1：Riot ID → {puuid, gameName, tagLine} | None（404）。任何大区主机都能查全球账号。"""
        return self._get("americas", f"/riot/account/v1/accounts/by-riot-id/{quote(name, safe='')}/{quote(tag, safe='')}", "account")

    def lol_region(self, puuid: str) -> str:
        """这个账号玩英雄联盟的服务器（na1 / kr …）；查不到 → ""。"""
        r = self._get("americas", f"/riot/account/v1/region/by-game/lol/by-puuid/{quote(puuid, safe='')}", "region")
        reg = str((r or {}).get("region") or "").lower()
        return reg if reg in REGIONAL else ""

    def match_ids(self, puuid: str, platform: str, count: int = 10, queue: int | None = None, type_: str = "") -> list:
        """最近 count 局的 match-v5 id（新的在前）。queue = 队列号；type_ = ranked / normal …（Riot 的 type 参数）。"""
        params = {"start": 0, "count": int(count)}
        if queue:
            params["queue"] = int(queue)
        if type_:
            params["type"] = type_
        ids = self._get(regional_of(platform), f"/lol/match/v5/matches/by-puuid/{quote(puuid, safe='')}/ids", "match ids", params)
        return [str(x) for x in ids] if isinstance(ids, list) else []
