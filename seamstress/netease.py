"""网易云音乐：解析分享链接，并让本机已登录的网易云客户端播放。

不登录、不下载：用的是网页上“打开客户端播放”按钮同样的 orpheus:// 协议，
播放发生在你自己的客户端里，VIP、音质、版权都和平时一样。
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import sys

log = logging.getLogger(__name__)

TYPES = ("song", "playlist", "album")
TYPE_NAMES = {"song": "歌曲", "playlist": "歌单", "album": "专辑"}

# 赛事经典曲目预设（ID 已在网易云核实存在）
PRESETS: dict[str, tuple[str, str, str]] = {
    # moment: (type, id, 显示名)
    "lobby":        ("playlist", "2472410487", "S1-S16 英雄联盟全球总决赛主题曲"),
    "matchmaking":  ("playlist", "18365384913", "英雄联盟 LPL 赛事场间曲"),
    "champ_select": ("playlist", "3063886556", "英雄联盟比赛 BP 背景音乐"),
    "rift":         ("playlist", "2482201185", "英雄联盟战歌（BGM精选）"),
    "first_blood":  ("song", "400162853", "Silver Scrapes"),
    "dragon":       ("song", "400161902", "Edge of Infinity"),
    "voidgrubs":    ("song", "1342123502", "Awaken"),
    "baron":        ("song", "506196018", "Legends Never Die"),
    "elder_dragon": ("song", "1396151812", "Phoenix"),
    "last_alive":   ("song", "2629484268", "Heavy Is the Crown"),
    "ally_wipe":    ("song", "2754115754", "Sacrifice"),
    "enemy_wipe":   ("song", "1480322977", "Take Over"),
    "pentakill":    ("song", "2065576853", "Mortal Reminder - Pentakill"),
    "victory":      ("song", "29401226", "Warriors"),
    "defeat":       ("song", "1885486806", "Burn It All Down"),
}

_LINK_RE = re.compile(r"(song|playlist|album)\?(?:[^#\s]*&)?id=(\d+)")


def parse_link(text: str) -> tuple[str, str] | None:
    """支持：https://music.163.com/song?id=123、/#/playlist?id=、y.music.163.com/m/...、
    163cn.tv 短链接、或直接写 song:123 / playlist:123。"""
    text = (text or "").strip()
    if not text:
        return None
    m = re.fullmatch(r"(song|playlist|album)[:：](\d+)", text)
    if m:
        return m.group(1), m.group(2)
    m = _LINK_RE.search(text)
    if m:
        return m.group(1), m.group(2)
    short = re.search(r"https?://163cn\.tv/\w+", text)
    if short:
        try:
            import requests
            final = requests.get(short.group(0), timeout=5, allow_redirects=True).url
            m = _LINK_RE.search(final)
            if m:
                return m.group(1), m.group(2)
        except Exception as e:
            log.warning("短链接解析失败：%s", e)
    return None


def lookup_name(kind: str, id_: str) -> str:
    """查歌名/歌单名，只用于显示；失败就返回空。"""
    try:
        import requests
        h = {"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0"}
        if kind == "song":
            d = requests.get("https://music.163.com/api/song/detail",
                             params={"ids": f"[{id_}]"}, headers=h, timeout=5).json()
            s = d["songs"][0]
            return f"{s['name']} - {'/'.join(a['name'] for a in s.get('artists', []))}"
        if kind == "playlist":
            d = requests.get("https://music.163.com/api/v6/playlist/detail",
                             params={"id": id_, "n": 1}, headers=h, timeout=5).json()
            return d["playlist"]["name"]
        if kind == "album":
            d = requests.get(f"https://music.163.com/api/album/{id_}", headers=h, timeout=5).json()
            return d["album"]["name"]
    except Exception as e:
        log.debug("查询名称失败：%s", e)
    return ""


def song_duration(id_: str) -> int:
    try:
        import requests
        d = requests.get("https://music.163.com/api/song/detail", params={"ids": f"[{id_}]"},
                         headers=_H, timeout=5).json()
        return int(d["songs"][0].get("duration", 0) / 1000)
    except Exception as e:
        log.debug("查询时长失败：%s", e)
        return 0


def orpheus_url(kind: str, id_: str) -> str:
    payload = json.dumps({"type": kind, "id": str(id_), "cmd": "play"}, separators=(",", ":"))
    return "orpheus://" + base64.b64encode(payload.encode()).decode()


def play(kind: str, id_: str) -> None:
    url = orpheus_url(kind, id_)
    log.info("让网易云客户端播放%s %s", TYPE_NAMES.get(kind, kind), id_)
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", url], timeout=5)
        else:
            os.startfile(url)  # type: ignore[attr-defined]
    except Exception as e:
        log.warning("打开网易云客户端失败（是否已安装？）：%s", e)


_H = {"Referer": "https://music.163.com/", "User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
_SEARCH_TYPE = {"song": 1, "album": 10, "playlist": 1000}


def _cover(url: str | None) -> str:
    return (url.replace("http://", "https://") + "?param=96y96") if url else ""


def search(q: str, kind: str = "song", limit: int = 20) -> list[dict]:
    """网易云网页版使用的公开搜索接口（无需登录，非官方，可能变动）。"""
    import requests
    q = (q or "").strip()
    if not q:
        return []
    params = {"s": q, "type": _SEARCH_TYPE.get(kind, 1), "limit": limit, "offset": 0}
    url = "https://music.163.com/api/cloudsearch/pc"
    try:
        d = requests.get(url, params=params, headers=_H, timeout=8).json()
        if not d.get("result"):
            d = requests.post(url, data=params, headers=_H, timeout=8).json()
    except Exception as e:
        log.warning("搜索失败：%s", e)
        raise RuntimeError("搜索失败，请检查网络") from e
    r = d.get("result") or {}
    out: list[dict] = []
    if kind == "song":
        for s in r.get("songs") or []:
            al = s.get("al") or {}
            out.append({"type": "song", "id": str(s["id"]), "name": s.get("name", ""),
                        "sub": " / ".join(a.get("name", "") for a in s.get("ar") or []) + (f" · {al.get('name')}" if al.get("name") else ""),
                        "cover": _cover(al.get("picUrl")), "vip": s.get("fee") == 1,
                        "duration": int((s.get("dt") or 0) / 1000)})
    elif kind == "album":
        for a in r.get("albums") or []:
            out.append({"type": "album", "id": str(a["id"]), "name": a.get("name", ""),
                        "sub": f"{(a.get('artist') or {}).get('name', '')} · {a.get('size', 0)} 首",
                        "cover": _cover(a.get("picUrl")), "vip": False, "duration": 0})
    else:
        for p in r.get("playlists") or []:
            out.append({"type": "playlist", "id": str(p["id"]), "name": p.get("name", ""),
                        "sub": f"{(p.get('creator') or {}).get('nickname', '')} · {p.get('trackCount', 0)} 首 · 播放 {p.get('playCount', 0)}",
                        "cover": _cover(p.get("coverImgUrl")), "vip": False, "duration": 0})
    return out
