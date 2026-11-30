"""后台播放网易云的歌：Seamstress 自己下载并播放，不用唤起网易云客户端（不会把它弹到前面）。

只对能免费播放的歌有效（会员歌只给 30 秒试听、或在你所在地区没有版权的歌拿不到地址），
这些歌会标成 failed，引擎改用网易云客户端播放。
下载的文件缓存在 音乐/Seamstress/cache/stream，最多占 600 MB，超过就删最早的。
"""
from __future__ import annotations

import logging
import os
import threading
import time

import requests

from . import config as config_mod

log = logging.getLogger(__name__)

API = "https://music.163.com/api/song/enhance/player/url"
HEADERS = {"Referer": "https://music.163.com/",
           "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
MAX_CACHE = 600 * 1024 * 1024
MIN_BYTES = 100 * 1024


def cache_dir() -> str:
    d = os.path.join(config_mod.app_dir(), "cache", "stream")
    os.makedirs(d, exist_ok=True)
    return d


class Streamer:
    def __init__(self, session=None):
        self.s = session or requests.Session()
        self.s.headers.update(HEADERS)
        self.lock = threading.Lock()
        self.loading: set[str] = set()
        self.failed: dict[str, str] = {}      # sid -> 原因（vip / unavailable / error）
        self.sem = threading.Semaphore(2)

    def path(self, sid: str) -> str:
        return os.path.join(cache_dir(), f"{sid}.mp3")

    def get(self, sid: str) -> str | None:
        p = self.path(sid)
        if os.path.isfile(p):
            try:
                os.utime(p)            # 最近用过：清缓存时最后删
            except OSError:
                pass
            return p
        return None

    def status(self, sid: str) -> str:
        if sid in self.failed:
            return "failed"
        if os.path.isfile(self.path(sid)):
            return "ready"
        return "loading" if sid in self.loading else "none"

    def request(self, sid: str):
        """开始在后台下载（已经有 / 正在下 / 失败过就什么都不做）。"""
        sid = str(sid)
        with self.lock:
            if sid in self.loading or sid in self.failed or os.path.isfile(self.path(sid)):
                return
            self.loading.add(sid)
        threading.Thread(target=self._fetch, args=(sid,), daemon=True, name="stream").start()

    def _fetch(self, sid: str):
        with self.sem:
            try:
                url, why = self._url(sid)
                if not url:
                    self.failed[sid] = why
                    log.info("后台播放：歌曲 %s 拿不到播放地址（%s），这首改用网易云客户端", sid, why)
                    return
                tmp = self.path(sid) + ".part"
                n = 0
                with self.s.get(url, stream=True, timeout=15) as r:
                    r.raise_for_status()
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(64 * 1024):
                            f.write(chunk)
                            n += len(chunk)
                if n < MIN_BYTES:
                    os.remove(tmp)
                    self.failed[sid] = "short"
                    return
                os.replace(tmp, self.path(sid))
                log.info("后台播放：歌曲 %s 已缓存（%.1f MB）", sid, n / 1048576)
                self._trim()
            except Exception as e:
                self.failed[sid] = "error"
                log.info("后台播放：下载歌曲 %s 失败（%s），这首改用网易云客户端", sid, e)
            finally:
                with self.lock:
                    self.loading.discard(sid)

    def _url(self, sid: str) -> tuple[str | None, str]:
        r = self.s.get(API, params={"ids": f"[{sid}]", "br": 320000}, timeout=10)
        r.raise_for_status()
        data = (r.json().get("data") or [{}])[0]
        if data.get("freeTrialInfo"):
            return None, "vip"   # 只给试听片段：会员歌
        if not data.get("url") or data.get("code") not in (200, None):
            return None, "unavailable"
        return str(data["url"]), ""

    def _trim(self):
        try:
            d = cache_dir()
            files = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".mp3")]
            files.sort(key=lambda p: os.path.getmtime(p))
            total = sum(os.path.getsize(p) for p in files)
            while files and total > MAX_CACHE:
                p = files.pop(0)
                total -= os.path.getsize(p)
                os.remove(p)
        except OSError:
            pass
