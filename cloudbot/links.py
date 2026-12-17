"""绑定表：Discord 用户 → {riot_id, puuid, region}。绑定 / 解绑都在中转（斜杠命令、OAuth），这里只读：
GET <RELAY_URL>/cloud/links?guild=<服务器 id>，`Authorization: Bearer <CLOUD_SECRET>`。每个服务器缓存 60 秒（REVIEW-1 建议 5：
/解绑 最多 1 分钟后云端就不再带上他；中转不推送变更，60 秒一次的请求量很小）；
中转连不上时继续用旧表（没有旧表 → 当没人绑定），1 分钟后再试。绑定表只在内存里，不写盘、不进日志。"""
from __future__ import annotations

import logging
import re
import threading
import time

import requests

log = logging.getLogger(__name__)

TTL_S = 60.0
RETRY_S = 60.0
SNOWFLAKE_RE = re.compile(r"^\d{15,21}$")


class LinkCache:
    def __init__(self, relay: str, secret: str, session=None, clock=time.monotonic, ttl: float = TTL_S):
        self.relay, self.secret = str(relay or "").rstrip("/"), str(secret or "")
        self.session = session or requests.Session()
        self.clock, self.ttl = clock, ttl
        self.cache: dict = {}                # guild → (到期时刻, {user_id: rec})
        self.lock = threading.Lock()

    def peek(self, guild_id) -> dict | None:
        """缓存还新鲜 → 绑定表；否则 None（调用方再在线程里 `get`）。"""
        with self.lock:
            hit = self.cache.get(str(guild_id))
        return hit[1] if hit and hit[0] > self.clock() else None

    def get(self, guild_id) -> dict:
        gid = str(guild_id)
        fresh = self.peek(gid)
        if fresh is not None:
            return fresh
        links = self._fetch(gid)
        with self.lock:
            if links is None:
                old = (self.cache.get(gid) or (0, {}))[1]
                self.cache[gid] = (self.clock() + RETRY_S, old)
                return old
            self.cache[gid] = (self.clock() + self.ttl, links)
            return links

    def user(self, guild_id, user_id) -> dict | None:
        return self.get(guild_id).get(str(user_id))

    def drop(self, guild_id) -> None:
        with self.lock:
            self.cache.pop(str(guild_id), None)

    def _fetch(self, gid: str) -> dict | None:
        if not SNOWFLAKE_RE.match(gid):
            return {}
        try:
            r = self.session.get(self.relay + "/cloud/links", params={"guild": gid}, timeout=10,
                                 headers={"Authorization": "Bearer " + self.secret})
            j = r.json() if r.status_code == 200 else None
        except (requests.RequestException, ValueError) as e:
            log.info("取绑定表失败（%s），先用旧的", e.__class__.__name__)
            return None
        if not isinstance(j, dict) or not j.get("ok"):
            log.info("取绑定表失败（HTTP %s），先用旧的", getattr(r, "status_code", "?"))
            return None
        out = {}
        for rec in j.get("links") or []:
            if isinstance(rec, dict) and SNOWFLAKE_RE.match(str(rec.get("user_id") or "")) and rec.get("puuid"):
                out[str(rec["user_id"])] = {"riot_id": str(rec.get("riot_id") or ""), "puuid": str(rec["puuid"]),
                                            "region": str(rec.get("region") or ""), "via": str(rec.get("via") or "")}
        return out
