"""网易云以外的播放器：能做什么、怎么加歌、怎么放指定的歌。

| 播放器 | 加歌 | 放指定的歌 |
|---|---|---|
| Spotify | 粘贴歌曲 / 专辑 / 歌单链接（Spotify 没有免登录的搜索接口） | Mac：AppleScript，后台播放；Windows：spotify: 链接（歌曲、专辑会直接开始放；歌单拆成一首首歌放） |
| Apple Music（Mac） | 搜索你资料库里的歌、导入你的歌单 | AppleScript，后台播放 |
| QQ音乐 / 酷狗 | 不能（没有公开的接口能让客户端放指定的歌） | 不能：只能播放 / 暂停它当前的队列；或者导入本地文件 |

歌曲在各自的歌曲库里用前缀区分：Spotify 是 sp:<id>，Apple Music 是 am:<persistent id>。
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import sys

import requests

log = logging.getLogger(__name__)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}

# 每个播放器支持什么（界面据此显示“添加歌曲”面板）
CAPS = {
    "netease":    {"search": True,  "links": True,  "playlists": True,  "specific": True},
    "spotify":    {"search": False, "links": True,  "playlists": True,  "specific": True},
    "applemusic": {"search": sys.platform == "darwin", "links": False, "playlists": sys.platform == "darwin",
                   "specific": sys.platform == "darwin"},
    "qqmusic":    {"search": False, "links": False, "playlists": False, "specific": False},
    "kugou":      {"search": False, "links": False, "playlists": False, "specific": False},
}


def caps(player: str) -> dict:
    return CAPS.get(player, CAPS["qqmusic"])


# ---------------- Spotify ----------------
_SP_RE = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?|spotify:)(track|album|playlist)[/:]([A-Za-z0-9]{22})")


def spotify_parse(text: str) -> tuple[str, str] | None:
    m = _SP_RE.search(text or "")
    return (m.group(1), m.group(2)) if m else None


def _find_entity(obj):
    """在嵌入页的 __NEXT_DATA__ 里找 entity（歌曲 / 专辑 / 歌单的信息）。"""
    if isinstance(obj, dict):
        if "entity" in obj and isinstance(obj["entity"], dict):
            return obj["entity"]
        for v in obj.values():
            r = _find_entity(v)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_entity(v)
            if r:
                return r
    return None


def _sp_track(t: dict) -> tuple[str, str, str, int] | None:
    uri = str(t.get("uri") or "")
    m = re.match(r"spotify:track:([A-Za-z0-9]{22})", uri)
    if not m:
        return None
    name = t.get("title") or t.get("name") or ""
    artist = t.get("subtitle") or " / ".join(a.get("name", "") for a in t.get("artists") or [] if isinstance(a, dict))
    dur = int((t.get("duration") or 0) / 1000)
    return "sp:" + m.group(1), str(name), str(artist), dur


def spotify_fetch(kind: str, sid: str, session=None) -> tuple[str, list[tuple[str, str, str, int]]]:
    """返回 (名字, [(sp:id, 歌名, 歌手, 秒)])。用 Spotify 的公开嵌入页，不需要登录。"""
    s = session or requests
    r = s.get(f"https://open.spotify.com/embed/{kind}/{sid}", headers=UA, timeout=10)
    r.raise_for_status()
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', r.text, re.S)
    if not m:
        raise ValueError("spotify_parse_failed")
    ent = _find_entity(json.loads(m.group(1))) or {}
    name = str(ent.get("name") or ent.get("title") or sid)
    items = ent.get("trackList") if kind != "track" else [ent]
    tracks = [x for x in (_sp_track(t) for t in items or [] if isinstance(t, dict)) if x]
    if kind == "track" and not tracks:
        tracks = [("sp:" + sid, name, str(ent.get("subtitle") or ""), int((ent.get("duration") or 0) / 1000))]
    return name, tracks


def spotify_uri(item: str) -> str:
    return "spotify:track:" + item[3:] if item.startswith("sp:") else item


# ---------------- Apple Music（Mac） ----------------
def _osa(script: str, timeout: int = 15) -> str:
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            log.info("AppleScript 出错：%s", r.stderr.strip()[:200])
        return r.stdout
    except Exception as e:
        log.info("AppleScript 失败：%s", e)
        return ""


def _q(text: str) -> str:
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _rows(out: str, n: int) -> list[list[str]]:
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= n:
            rows.append(parts[:n])
    return rows


def am_search(q: str, limit: int = 30) -> list[dict]:
    if sys.platform != "darwin" or not q.strip():
        return []
    out = _osa(f'''tell application "Music"
  set res to (search library playlist 1 for {_q(q)})
  set n to count of res
  if n > {limit} then set n to {limit}
  set out to ""
  repeat with i from 1 to n
    set t to item i of res
    set out to out & (persistent ID of t) & tab & (name of t) & tab & (artist of t) & tab & ((duration of t) as integer) & linefeed
  end repeat
  return out
end tell''')
    return [{"type": "song", "id": "am:" + pid, "name": name, "artist": artist, "sub": artist,
             "duration": int(float(dur or 0)), "cover": "", "vip": False}
            for pid, name, artist, dur in _rows(out, 4)]


def am_playlists() -> list[dict]:
    if sys.platform != "darwin":
        return []
    out = _osa('''tell application "Music"
  set out to ""
  repeat with p in user playlists
    set out to out & (persistent ID of p) & tab & (name of p) & tab & (count of tracks of p) & linefeed
  end repeat
  return out
end tell''')
    return [{"type": "playlist", "id": pid, "name": name, "count": int(c or 0), "sub": "Apple Music", "cover": "", "vip": False}
            for pid, name, c in _rows(out, 3)]


def am_playlist_tracks(pid: str) -> tuple[str, list[tuple[str, str, str, int]]]:
    out = _osa(f'''tell application "Music"
  set p to (first user playlist whose persistent ID is {_q(pid)})
  set out to (name of p) & linefeed
  repeat with t in tracks of p
    set out to out & (persistent ID of t) & tab & (name of t) & tab & (artist of t) & tab & ((duration of t) as integer) & linefeed
  end repeat
  return out
end tell''', timeout=60)
    lines = out.splitlines()
    if not lines:
        raise ValueError("sync_failed")
    return lines[0], [("am:" + a, b, c, int(float(d or 0))) for a, b, c, d in _rows("\n".join(lines[1:]), 4)]


# ---------------- 播放指定的歌 ----------------
def play_item(player: str, item: str) -> bool:
    """让播放器放这一首（或这个歌单）。不支持就返回 False。"""
    try:
        if player == "spotify":
            uri = spotify_uri(item)
            if sys.platform == "darwin":
                _osa(f'tell application "Spotify" to play track {_q(uri)}', timeout=8)
            else:
                from . import netease
                netease.play_uri_quietly(uri, "spotify.exe")
            log.info("让 Spotify 播放 %s", uri)
            return True
        if player == "applemusic" and sys.platform == "darwin" and item.startswith("am:"):
            _osa(f'tell application "Music" to play (first track of library playlist 1 whose persistent ID is {_q(item[3:])})',
                 timeout=8)
            log.info("让 Apple Music 播放 %s", item)
            return True
    except Exception as e:
        log.warning("让 %s 播放失败：%s", player, e)
    return False
