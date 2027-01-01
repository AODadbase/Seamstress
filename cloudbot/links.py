"""绑定表：Discord 用户 → {riot_id, puuid, region}。绑定 / 解绑都在中转（斜杠命令、OAuth），这里只读：
GET <RELAY_URL>/cloud/links?guild=<服务器 id>，`Authorization: Bearer <CLOUD_SECRET>`。每个服务器缓存 60 秒（REVIEW-1 建议 5：
/解绑 最多 1 分钟后云端就不再带上他；中转不推送变更，60 秒一次的请求量很小）；
中转连不上时继续用旧表（没有旧表 → 当没人绑定），1 分钟后再试。绑定表只在内存里，不写盘、不进日志。

服务器设置（2027-01-01，/语音）：同一个回复里的 settings 字段（{"voice": {"on": bool}, "voice_cap": {...}, "alias": ...}）。
回复里没有这个字段（旧中转 / 中转那次没读到）→ 用上一次的；从来没有过 → 当「开」。关着的服务器另存一份到 off_file
（权限 600，只有服务器号，不进日志），云端重启后中转暂时连不上也不会又开始念。"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time

import requests

log = logging.getLogger(__name__)

TTL_S = 60.0
RETRY_S = 60.0
SNOWFLAKE_RE = re.compile(r"^\d{15,21}$")


class LinkCache:
    def __init__(self, relay: str, secret: str, session=None, clock=time.monotonic, ttl: float = TTL_S, off_file: str | None = None):
        self.relay, self.secret = str(relay or "").rstrip("/"), str(secret or "")
        self.session = session or requests.Session()
        self.clock, self.ttl = clock, ttl
        self.cache: dict = {}                # guild → (到期时刻, {user_id: rec})
        self.settings: dict = {}             # guild → 中转最后一次给的服务器设置
        self.settings_at: dict = {}          # guild → 最后一次从中转拿到设置的时刻（clock）
        self.lock = threading.Lock()
        self.off_file = off_file
        self.off: set = self._load_off()     # 关着语音的服务器（上一次已知值，落盘）

    # ---------------------------------------------------------------- 服务器设置
    def guild_settings(self, guild_id) -> dict:
        """这个服务器的设置（跟绑定表一起取、一起缓存）。读不到 → 上一次的；从来没有 → {}。"""
        gid = str(guild_id)
        self.get(gid)
        with self.lock:
            return dict(self.settings.get(gid) or {})

    def fresh_settings(self, guild_id, max_age: float = 300.0) -> dict | None:
        """这个服务器的设置，只要最近 max_age 秒内真从中转拿到过（/代称 用：中转连不上太久就当没配，不拿旧的词发）；否则 None。"""
        gid = str(guild_id)
        self.get(gid)
        with self.lock:
            at = self.settings_at.get(gid)
            if at is None or self.clock() - at > max_age:
                return None
            return dict(self.settings.get(gid) or {})

    def voice_on(self, guild_id) -> bool:
        gid = str(guild_id)
        self.get(gid)
        with self.lock:
            if gid in self.settings:
                v = self.settings[gid].get("voice")
                return not (isinstance(v, dict) and v.get("on") is False)
            return gid not in self.off                       # 这次进程还没从中转读到过：用落盘的上一次已知值

    def _set_settings(self, gid: str, st: dict) -> None:
        v = st.get("voice")
        off = isinstance(v, dict) and v.get("on") is False
        with self.lock:
            self.settings[gid] = st
            self.settings_at[gid] = self.clock()
            was = gid in self.off
            if off == was:
                return
            (self.off.add if off else self.off.discard)(gid)
            snapshot = sorted(self.off)
        log.info("语音开关：服务器 %s 现在是%s", guild_tag(gid), "关" if off else "开")
        self._save_off(snapshot)

    def _load_off(self) -> set:
        if not self.off_file:
            return set()
        try:
            with open(self.off_file, encoding="utf-8") as f:
                d = json.load(f)
            return {str(x) for x in (d.get("off") or []) if SNOWFLAKE_RE.match(str(x))}
        except (OSError, ValueError, AttributeError):
            return set()

    def _save_off(self, guilds: list) -> None:
        if not self.off_file:
            return
        tmp = self.off_file + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"off": guilds}, f)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.off_file)
        except OSError as e:
            log.info("记不下关着语音的服务器（%s）", e.__class__.__name__)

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
        st = j.get("settings")
        if isinstance(st, dict):                               # 没有这个字段（旧中转 / 那次没读到）→ 不动上一次的
            self._set_settings(gid, st)
        out = {}
        for rec in j.get("links") or []:
            if isinstance(rec, dict) and SNOWFLAKE_RE.match(str(rec.get("user_id") or "")) and rec.get("puuid"):
                out[str(rec["user_id"])] = {"riot_id": str(rec.get("riot_id") or ""), "puuid": str(rec["puuid"]),
                                            "region": str(rec.get("region") or ""), "via": str(rec.get("via") or "")}
        return out


def guild_tag(guild_id) -> str:
    """日志里的服务器：散列前 8 位（和中转的写法一样），不写服务器号。"""
    return hashlib.sha256(("gs|" + str(guild_id)).encode()).hexdigest()[:8]
