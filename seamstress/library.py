"""歌曲库与歌单（保存在 library.json）。

- songs：用户添加过的网易云歌曲（id、歌名、歌手、时长）
- playlists：歌单。三种来源：
    preset  赛事预设（同步自网易云歌单）
    synced  用户同步的网易云歌单（可刷新）
    custom  用户自己在软件里建的歌单
  同一个歌单可以给多个场景用。
- scenes：每个场景用的是一首歌（song）还是一个歌单（playlist）。
- 本地文件也是 songs 里的一首（id 以 local: 开头，文件复制在 音乐/Seamstress/music/imported 里），分两种：
    bgm  和网易云的歌一样参与选歌、切换、进歌单
    sfx  音效：触发时立刻放，压低正在放的 BGM，放完再恢复（只用于事件，不当阶段音乐）
- 2.2 flow：歌单托盘（ui/plbasket.js）一次交一批歌：add_items() 把不在库里的先加进库；unique_name() 给建议的歌单名去重。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import threading
import time
import uuid
from datetime import datetime, timedelta

from . import config as config_mod

log = logging.getLogger(__name__)
_lock = threading.RLock()


LOCAL_EXT = (".mp3", ".ogg", ".wav", ".flac")


def path(player: str = "netease") -> str:
    """每个播放器一个独立的歌曲库：网易云是 library.json，其他是 library-<播放器>.json。"""
    name = "library.json" if player == "netease" else f"library-{player}.json"
    return os.path.join(config_mod.app_dir(), name)


def imported_dir() -> str:
    return os.path.join(config_mod.app_dir(), "music", "imported")


DEFAULTS_V = 2          # 2.0.3：大厅 / 五杀新默认（_migrate_defaults）
DUR_MS_TRIES = 3        # PR D 第二轮复审 4：整数秒时长一次性改成毫秒，最多试这么多次启动（断网时）
DUR_MS_MAX = 2000       # 一次最多查这么多首（20 个请求）


def _dur(v) -> float | int:
    """歌曲时长（秒）。PR D 复审：网易云的时长按毫秒存（float，保留 3 位小数），整数秒的老数据照旧是 int。
    显示的地方（界面 fmt / mmss）自己向下取整。"""
    try:
        f = round(max(0.0, float(v or 0)), 3)
    except (TypeError, ValueError):
        return 0
    return int(f) if f == int(f) else f


def preset_pid(nid: str) -> str:
    """预设歌单的 id：preset-<网易云 id>；多专辑合集（逗号分隔）用 - 连起来。"""
    return "preset-" + str(nid).replace(",", "-")


class Library:
    def __init__(self, player: str = "netease"):
        self.player = player
        self.songs: dict[str, dict] = {}
        self.playlists: dict[str, dict] = {}
        self.scenes: dict[str, dict] = {}
        self.tarot: dict = {}
        self.load()

    # ---------- 读写 ----------
    def load(self):
        data = {}
        try:
            with open(path(self.player), encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            pass
        except Exception as e:
            log.warning("读取歌曲库失败：%s", e)
        self.songs = data.get("songs", {})
        self.playlists = data.get("playlists", {})
        self.scenes = data.get("scenes", {})
        self.tarot = data.get("tarot", {}) or {}
        self.defaults_v = int(data.get("defaults_v") or 0)
        self.dur_ms = int(data.get("dur_ms") or 0)
        fresh = not data
        changed = self._ensure_presets() if self.player == "netease" else False
        if fresh and self.player == "netease":
            changed |= self._migrate_links()
        if self.player == "netease" and self.defaults_v < DEFAULTS_V:
            if not fresh:
                self._migrate_defaults()
            self.defaults_v = DEFAULTS_V
            changed = True
        if changed:
            self.save()

    def save(self):
        with _lock:
            tmp = path(self.player) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"songs": self.songs, "playlists": self.playlists, "scenes": self.scenes,
                           "tarot": self.tarot, "defaults_v": getattr(self, "defaults_v", 0),
                           "dur_ms": getattr(self, "dur_ms", 0)},
                          f, ensure_ascii=False, indent=1)
            os.replace(tmp, path(self.player))

    def _migrate_defaults(self) -> None:
        """2.0.3（WS3）：大厅 / 五杀换了新默认。只改还停在旧默认值上的场景；用户自己换过的不动。"""
        from .netease import OLD_PRESETS, PRESETS
        for scene, (kind, nid) in OLD_PRESETS.items():
            sc = self.scenes.get(scene) or {}
            old_ref = f"preset-{nid}" if kind == "playlist" else nid
            want = "playlist" if kind == "playlist" else "song"
            if sc.get("type") == want and sc.get("ref") == old_ref:
                nk, new_id, _name = PRESETS[scene]
                self.scenes[scene] = ({"type": "song", "ref": new_id} if nk == "song"
                                      else {"type": "playlist", "ref": preset_pid(new_id)})
                log.info("场景【%s】还是旧默认，换成 2.0.3 的新默认", scene)

    def _ensure_presets(self) -> bool:
        """赛事预设：预设歌单作为“预设”歌单出现，预设单曲加进歌曲库；没设置过的场景默认用预设。"""
        from .netease import PRESETS
        changed = False
        for scene, (kind, nid, name) in PRESETS.items():
            if kind in ("playlist", "album", "albums"):
                pid = preset_pid(nid)
                if pid not in self.playlists:
                    self.playlists[pid] = {"id": pid, "name": name, "kind": "preset", "netease_id": nid,
                                           "songs": [], "synced_at": 0}
                    if kind != "playlist":
                        self.playlists[pid]["netease_kind"] = kind
                    changed = True
                if scene not in self.scenes:
                    self.scenes[scene] = {"type": "playlist", "ref": pid}
                    changed = True
            else:
                if nid not in self.songs:
                    self.songs[nid] = {"id": nid, "name": name, "artist": "", "dur": 0, "preset": True}
                    changed = True
                if scene not in self.scenes:
                    self.scenes[scene] = {"type": "song", "ref": nid}
                    changed = True
        return changed

    def _migrate_links(self) -> bool:
        """旧版 links.json（每个场景一个网易云链接）→ 歌曲库。"""
        saved = config_mod.load_links()
        changed = False
        for scene, e in saved.items():
            if not e or not e.get("id"):
                self.scenes[scene] = {"type": "", "ref": ""}
                changed = True
                continue
            kind, nid, name = e.get("type"), str(e["id"]), e.get("name", "")
            if kind == "song":
                self.songs.setdefault(nid, {"id": nid, "name": name, "artist": "", "dur": _dur(e.get("dur"))})
                self.scenes[scene] = {"type": "song", "ref": nid}
            elif kind in ("playlist", "album"):
                pid = f"synced-{nid}" if kind == "playlist" else f"album-{nid}"
                self.playlists.setdefault(pid, {"id": pid, "name": name or nid, "kind": "synced",
                                                "netease_id": nid, "netease_kind": kind, "songs": [], "synced_at": 0})
                self.scenes[scene] = {"type": "playlist", "ref": pid}
            changed = True
        return changed

    # ---------- 歌曲 ----------
    def add_song(self, sid: str, name: str, artist: str = "", dur: float = 0) -> dict:
        with _lock:
            s = self.songs.get(sid) or {"id": sid}
            s.update({"name": name or s.get("name", sid), "artist": artist or s.get("artist", ""),
                      "dur": _dur(dur or s.get("dur"))})
            s.pop("preset", None) if s.get("preset") and artist else None
            self.songs[sid] = s
            self.save()
            return s

    # ---------- 本地文件 ----------
    def import_local(self, data: bytes, filename: str, kind: str = "bgm", dur: float = 0) -> dict:
        """把一个本地音频文件复制进来，加进歌曲库。同一个文件导入两次只算一首。"""
        base, ext = os.path.splitext(os.path.basename(filename or "audio"))
        ext = ext.lower()
        if ext not in LOCAL_EXT:
            raise ValueError("bad_format")
        if not data:
            raise ValueError("empty_file")
        h = hashlib.sha1(data).hexdigest()[:12]
        sid = "local:" + h
        os.makedirs(imported_dir(), exist_ok=True)
        fname = h + ext
        full = os.path.join(imported_dir(), fname)
        if not os.path.exists(full):
            with open(full, "wb") as f:
                f.write(data)
        with _lock:
            s = self.songs.get(sid) or {"id": sid}
            s.update(name=s.get("name") or base[:120] or fname, artist="", local=True, file=fname,
                     kind="sfx" if kind == "sfx" else "bgm", dur=int(round(float(dur or 0))) or s.get("dur", 0))
            self.songs[sid] = s
            self.save()
        log.info("导入本地%s「%s」（%d 秒）", "音效" if s["kind"] == "sfx" else " BGM", s["name"], s["dur"])
        return s

    def set_kind(self, sid: str, kind: str):
        with _lock:
            s = self.songs.get(sid)
            if s and s.get("local"):
                s["kind"] = "sfx" if kind == "sfx" else "bgm"
                self.save()

    def local_path(self, sid: str) -> str | None:
        s = self.songs.get(sid) or {}
        if not s.get("local"):
            return None
        full = os.path.join(imported_dir(), s.get("file", ""))
        return full if os.path.isfile(full) else None

    def is_sfx(self, sid: str) -> bool:
        s = self.songs.get(sid) or {}
        return bool(s.get("local")) and s.get("kind") == "sfx"

    def remove_song(self, sid: str):
        with _lock:
            gone = self.songs.pop(sid, None)
            if gone and gone.get("local") and gone.get("file"):
                try:
                    os.remove(os.path.join(imported_dir(), gone["file"]))   # 我们自己复制的那份
                except OSError:
                    pass
            for p in self.playlists.values():
                if p["kind"] == "custom" and sid in p["songs"]:
                    p["songs"].remove(sid)
            for sc in self.scenes.values():
                if sc.get("type") == "song" and sc.get("ref") == sid:
                    sc.update(type="", ref="")
            self.save()

    # ---------- 歌单 ----------
    def create_playlist(self, name: str, song_ids: list[str]) -> dict:
        with _lock:
            pid = "custom-" + uuid.uuid4().hex[:8]
            p = {"id": pid, "name": name or "我的歌单", "kind": "custom",
                 "songs": [s for s in song_ids if s in self.songs]}
            self.playlists[pid] = p
            self.save()
            return p

    def unique_name(self, base: str) -> str:
        """2.2 flow：不和已有歌单重名的名字：base → base 2 → base 3 …"""
        base = str(base or "").strip() or "我的歌单"
        with _lock:
            names = {str(p.get("name") or "") for p in self.playlists.values()}
        if base not in names:
            return base
        n = 2
        while f"{base} {n}" in names:
            n += 1
        return f"{base} {n}"

    def add_items(self, items) -> list[str]:
        """2.2 flow：歌单托盘交上来的歌 [{id, name, artist, dur}]：不在库里的先加进库（已在库里的不动）。返回这些歌的 id（按顺序、去重）。"""
        out: list[str] = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            sid = str(it.get("id") or "").strip()
            if not sid or sid in out:
                continue
            if sid not in self.songs:
                if sid.startswith("local:"):          # 本地文件只能经 import_local 进库
                    continue
                try:
                    dur = _dur(it.get("dur"))
                except (TypeError, ValueError):
                    dur = 0
                self.add_song(sid, str(it.get("name") or "")[:200], str(it.get("artist") or "")[:200], dur)
            out.append(sid)
        return out

    def update_playlist(self, pid: str, name: str | None = None, song_ids: list[str] | None = None):
        with _lock:
            p = self.playlists[pid]
            if name:
                p["name"] = name
            if song_ids is not None and p["kind"] == "custom":
                p["songs"] = [s for s in song_ids if s in self.songs]
            self.save()

    def delete_playlist(self, pid: str):
        with _lock:
            self.playlists.pop(pid, None)
            if self.tarot.get("playlist") == pid:
                self.tarot = {}
            for sc in self.scenes.values():
                if sc.get("type") == "playlist" and sc.get("ref") == pid:
                    sc.update(type="", ref="")
            self.save()

    def add_synced(self, netease_id: str, name: str, progress=None, source: str = "netease",
                   source_kind: str = "playlist") -> dict:
        """同步一个外部歌单（网易云 / Spotify 歌单或专辑 / Apple Music 歌单）。"""
        with _lock:
            pid = f"synced-{netease_id}" if source == "netease" else f"{source}-{netease_id}"
            p = self.playlists.get(pid) or {"id": pid, "kind": "synced", "songs": [], "synced_at": 0}
            if source == "netease":
                p["netease_id"] = netease_id
            else:
                p.update(source=source, source_id=netease_id, source_kind=source_kind)
            p["name"] = name or p.get("name") or netease_id
            self.playlists[pid] = p
            self.save()
        self.refresh(pid, progress)
        return self.playlists[pid]

    def refresh(self, pid: str, progress=None) -> int:
        """从网易云重新拉取同步歌单的曲目。返回歌曲数；拉取失败抛 RuntimeError("sync_failed")。"""
        from . import netease
        p = self.playlists.get(pid)
        if not p or p["kind"] not in ("preset", "synced"):
            return len(p["songs"]) if p else 0
        src = p.get("source", "netease")
        if src == "netease":
            kind = p.get("netease_kind", "playlist")
            tracks = netease.tracks_of(kind, p["netease_id"], force=True, progress=progress)
        else:
            from . import sources
            if progress:
                progress(0, 1)
            try:
                if src == "spotify":
                    _, rows = sources.spotify_fetch(p.get("source_kind", "playlist"), p["source_id"])
                else:
                    _, rows = sources.am_playlist_tracks(p["source_id"])
            except Exception as e:
                log.info("同步歌单失败：%s", e)
                rows = []
            tracks = [(sid, name, [artist], dur) for sid, name, artist, dur in rows]
        if not tracks:
            raise RuntimeError("sync_failed")
        with _lock:
            p["songs"] = []
            for sid, name, artists, dur in tracks:
                s = self.songs.get(sid) or {"id": sid}
                s.update(name=name or s.get("name") or "", artist=" / ".join(a for a in artists if a) or s.get("artist", ""),
                         dur=_dur(dur or s.get("dur")))
                s.setdefault("from_playlist", True)
                self.songs[sid] = s
                p["songs"].append(sid)
            p["synced_at"] = int(time.time())
            self.save()
        log.info("歌单「%s」已同步：%d 首", p["name"], len(p["songs"]))
        return len(p["songs"])

    def stale(self, max_age: int = 6 * 3600) -> list[str]:
        return [pid for pid, p in self.playlists.items()
                if p["kind"] in ("preset", "synced") and time.time() - p.get("synced_at", 0) > max_age]

    def refresh_stale(self, max_age: int = 6 * 3600, progress=None):
        """后台：补全还没同步过 / 太久没同步的歌单，以及没有时长信息的歌曲。"""
        from . import netease
        todo = self.stale(max_age)
        for n, pid in enumerate(todo):
            if progress:
                progress(n, len(todo))
            try:
                self.refresh(pid)
            except Exception as e:
                log.debug("同步歌单失败：%s", e)
        missing = [sid for sid, s in self.songs.items()
                   if sid.isdigit() and (not s.get("dur") or not s.get("artist") or not s.get("name"))]
        # PR D 第二轮复审 4：2.4.2 之前存的时长是整数秒（向下取整，最多早 1 秒）。单曲 / 自定义场景里的歌不跟歌单一起同步，
        # 不会自己变成毫秒：一次性把整数秒的网易云歌重新查一遍（和上面补全一样批量查，每 100 首一个请求）。
        # 查到了一部分就算做过（真正整秒长的歌、网易云下架的歌不会每次启动都再查）；一首都没查到（断网）下次启动再试，最多试 DUR_MS_TRIES 次
        upgrade = []
        if self.player == "netease" and getattr(self, "dur_ms", 0) < DUR_MS_TRIES:
            upgrade = [sid for sid, s in self.songs.items()
                       if sid.isdigit() and sid not in missing and s.get("dur") and float(s["dur"]) == int(float(s["dur"]))]
            upgrade = upgrade[:DUR_MS_MAX]
        if missing or upgrade:
            info = netease.songs_info(missing + upgrade)
            with _lock:
                for sid, (name, artist, dur) in info.items():
                    if sid in self.songs:
                        old = self.songs[sid]
                        old.update(name=name or old.get("name", ""), artist=artist or old.get("artist", ""),
                                   dur=_dur(dur or old.get("dur", 0)))
                if self.player == "netease" and getattr(self, "dur_ms", 0) < DUR_MS_TRIES:
                    got = sum(1 for sid in upgrade if sid in info)
                    self.dur_ms = DUR_MS_TRIES if (got or not upgrade) else self.dur_ms + 1
                    log.info("歌曲时长改成毫秒：整数秒的 %d 首查到 %d 首", len(upgrade), got)
                self.save()
        elif self.player == "netease" and getattr(self, "dur_ms", 0) < DUR_MS_TRIES:
            with _lock:
                self.dur_ms = DUR_MS_TRIES          # 没有要升级的：记下做过了
                self.save()

    # ---------- 场景 ----------
    def set_scene(self, scene: str, kind: str, ref: str):
        with _lock:
            self.scenes[scene] = {"type": kind, "ref": ref}
            self.save()

    def replace_scenes(self, scenes: dict):
        """整份换回场景绑定（P9：preset_undo 恢复到应用 / 出厂恢复之前，多出来的场景也去掉）。"""
        with _lock:
            self.scenes = {str(k): {"type": str((v or {}).get("type") or ""), "ref": str((v or {}).get("ref") or "")}
                           for k, v in (scenes or {}).items()}
            self.save()

    def reset_presets(self):
        with _lock:
            self.scenes = {}
            self._ensure_presets()
            self.save()

    def scene_label(self, scene: str) -> tuple[str, str]:
        """(类型, 显示名)：用于卡片。"""
        sc = self.scenes.get(scene) or {}
        if sc.get("type") == "song" and sc.get("ref") in self.songs:
            return "song", self.songs[sc["ref"]].get("name", "")
        if sc.get("type") == "playlist" and sc.get("ref") in self.playlists:
            return "playlist", self.playlists[sc["ref"]].get("name", "")
        return "", ""

    def scene_tracks(self, scene: str) -> list[str]:
        """这个场景可以放的歌（song id 列表）。歌单还没同步时为空。今天抽到的塔罗牌优先。"""
        ts = self.tarot_tracks(scene)
        if ts:
            return ts
        sc = self.scenes.get(scene) or {}
        if sc.get("type") == "song" and sc.get("ref"):
            return [sc["ref"]]
        if sc.get("type") == "playlist" and sc.get("ref") in self.playlists:
            return list(self.playlists[sc["ref"]]["songs"])
        return []

    def scene_fallback(self, scene: str) -> tuple[str, str] | None:
        """歌单还没同步下来时，直接让网易云放整个歌单。今天放了塔罗牌的场景只放牌背后那首，不退回原来的歌单。"""
        if self.tarot_card(scene) is not None:
            return None
        sc = self.scenes.get(scene) or {}
        p = self.playlists.get(sc.get("ref", "")) if sc.get("type") == "playlist" else None
        if p and p.get("netease_id"):
            return p.get("netease_kind", "playlist"), p["netease_id"]
        return None

    def has_music(self, scene: str) -> bool:
        return bool(self.scene_tracks(scene) or self.scene_fallback(scene))

    def pick(self, scene: str, avoid: str | None = None) -> str | None:
        tracks = self.scene_tracks(scene)
        if not tracks:
            return None
        choices = [t for t in tracks if t != avoid] or tracks
        sid = random.choice(choices)
        self.tarot_reveal(scene, sid)
        return sid

    def dur(self, sid: str) -> float:
        """时长（秒，网易云的歌精确到毫秒；不知道 = 0）。"""
        return _dur((self.songs.get(sid) or {}).get("dur"))

    def name(self, sid: str) -> str:
        s = self.songs.get(sid) or {}
        return s.get("name") or sid

    # ---------- 每日塔罗 ----------
    # 用户把一个歌单绑定为“专属歌单”。每天从里面抽 min(22, 歌数) 首，每首藏在一张大阿卡纳牌背后；
    # 歌够多时再每 14 首加一组小阿卡纳花色（最多四组，56 张），整组可以当临时歌单放到场景上；
    # 用户只看得到牌名，把喜欢的牌拖到场景上，当天这个场景就放那张牌背后的歌。
    # 一天从早上 7 点算起（打到半夜不会突然换牌）。
    ARCANA = 22
    DAY_START_HOUR = 7

    @classmethod
    def tarot_day(cls, now: datetime | None = None) -> str:
        now = now or datetime.now()
        return (now - timedelta(hours=cls.DAY_START_HOUR)).strftime("%Y-%m-%d")

    def tarot_bind(self, pid: str):
        with _lock:
            if pid and pid not in self.playlists:
                raise KeyError(pid)
            self.tarot = {"playlist": pid} if pid else {}
            self.save()

    def _tarot_draw(self, day: str, pid: str) -> list[dict]:
        songs = [s for s in dict.fromkeys(self.playlists[pid]["songs"]) if not self.is_sfx(s)]
        rng = random.Random(f"{day}|{pid}")
        n = min(self.ARCANA, len(songs))
        picked = rng.sample(songs, n)
        cards = sorted(rng.sample(range(self.ARCANA), n))
        rng.shuffle(picked)
        draw = [{"card": c, "song": s} for c, s in zip(cards, picked)]
        return draw + self._tarot_minor(day, pid, draw)

    def _tarot_minor(self, day: str, pid: str, draw: list[dict]) -> list[dict]:
        """小阿卡纳：大阿卡纳发完后歌单里还剩的歌，每够 14 首就多一组花色（权杖、圣杯、宝剑、星币的顺序），每组 14 张。"""
        used = {e["song"] for e in draw}
        rest = [s for s in dict.fromkeys(self.playlists[pid]["songs"]) if not self.is_sfx(s) and s not in used]
        k = min(self.SUITS, len(rest) // self.SUIT_SIZE)
        if not k:
            return []
        rng = random.Random(f"{day}|{pid}|minor")
        picked = rng.sample(rest, k * self.SUIT_SIZE)
        return [{"card": self.ARCANA + i, "song": sid} for i, sid in enumerate(picked)]

    def tarot_today(self, day: str | None = None) -> dict:
        """今天的牌（必要时重新抽）。没绑定歌单或歌单是空的就返回没有牌。"""
        day = day or self.tarot_day()
        with _lock:
            t = self.tarot
            pid = t.get("playlist", "")
            if not pid or pid not in self.playlists:
                return t
            if t.get("day") != day or not t.get("draw"):
                draw = self._tarot_draw(day, pid)
                if draw or t.get("day"):
                    self.tarot = t = {"playlist": pid, "day": day, "draw": draw, "assign": {}, "revealed": [], "v": 2}
                    self.save()
            elif t.get("v") != 2:
                # 旧版本今天抽的只有大阿卡纳：保留今天的牌和摆放，补上小阿卡纳
                majors = [e for e in t["draw"] if e["card"] < self.ARCANA]
                t["draw"] = majors + self._tarot_minor(day, pid, majors)
                t["v"] = 2
                self.save()
            return t

    # 牌号：0–21 大阿卡纳；22–77 小阿卡纳（22 + 花色×14 + 点数，点数 0=王牌 … 9=十，10 侍从，11 骑士，12 王后，13 国王）；
    # 100–103 一整组花色（当临时歌单放到场景上）。
    SUITS = 4
    SUIT_SIZE = 14
    SUIT_BASE = 100

    @classmethod
    def tarot_suit_of(cls, card: int) -> int | None:
        if card >= cls.SUIT_BASE:
            return card - cls.SUIT_BASE
        if card >= cls.ARCANA:
            return (card - cls.ARCANA) // cls.SUIT_SIZE
        return None

    def _tarot_entry(self, card: int) -> dict | None:
        for e in self.tarot.get("draw") or []:
            if e["card"] == card:
                return e
        return None

    def tarot_suits(self) -> list[int]:
        """今天有哪些完整的花色。"""
        have = {e["card"] for e in self.tarot.get("draw") or [] if e["card"] >= self.ARCANA}
        return [s for s in range(self.SUITS)
                if all(self.ARCANA + s * self.SUIT_SIZE + r in have for r in range(self.SUIT_SIZE))]

    def _tarot_valid(self, card: int) -> bool:
        if card >= self.SUIT_BASE:
            return card - self.SUIT_BASE in self.tarot_suits()
        return self._tarot_entry(card) is not None

    def tarot_assign(self, scene: str, card: int | None):
        """把一张牌（或一整组花色）放到场景上（card=None 拿下来）。一张牌只能在一个场景上。"""
        with _lock:
            t = self.tarot_today()
            if not t.get("draw"):
                raise ValueError("tarot_empty")
            assign = t.setdefault("assign", {})
            if card is None:
                assign.pop(scene, None)
            else:
                if not self._tarot_valid(card):
                    raise KeyError(card)
                for k in [k for k, v in assign.items() if v == card]:
                    del assign[k]
                assign[scene] = card
            self.save()

    def tarot_deal(self, scenes: list[str]) -> list[str]:
        """一键分配：把还没用的单张牌随机发给还没放牌的场景（整组花色不发；已经整组放出去的花色里的牌也不发）。
        牌不够就发到没牌为止。返回分到牌的场景。"""
        with _lock:
            t = self.tarot_today()
            if not t.get("draw"):
                raise ValueError("tarot_empty")
            assign = t.setdefault("assign", {})
            used = set(assign.values())
            suits_out = {v - self.SUIT_BASE for v in used if v >= self.SUIT_BASE}
            free = [e["card"] for e in t["draw"] if e["card"] not in used and self.tarot_suit_of(e["card"]) not in suits_out]
            random.shuffle(free)
            todo = [s for s in dict.fromkeys(scenes) if s not in assign]
            dealt = []
            for sc, c in zip(todo, free):
                assign[sc] = c
                dealt.append(sc)
            self.save()
            return dealt

    def tarot_clear(self) -> list[str]:
        """一键卸下所有已经放上的牌。返回原来有牌的场景。"""
        with _lock:
            assign = self.tarot.get("assign") or {}
            had = list(assign)
            assign.clear()
            self.save()
            return had

    def tarot_card(self, scene: str) -> int | None:
        t = self.tarot
        if t.get("day") != self.tarot_day():
            return None
        c = (t.get("assign") or {}).get(scene)
        return c if c is not None and self._tarot_valid(c) else None

    def tarot_song(self, scene: str) -> str | None:
        """场景上放的是单张牌：牌背后那首（一整天单曲循环）。整组花色返回 None。"""
        c = self.tarot_card(scene)
        e = self._tarot_entry(c) if c is not None and c < self.SUIT_BASE else None
        return e["song"] if e else None

    def tarot_tracks(self, scene: str) -> list[str]:
        """场景上的塔罗能放的歌：单张牌就是那一首；整组花色是这组 14 张牌背后的歌（被单独抽出去放到别的场景的牌除外）。"""
        c = self.tarot_card(scene)
        if c is None:
            return []
        if c < self.SUIT_BASE:
            e = self._tarot_entry(c)
            return [e["song"]] if e else []
        s = c - self.SUIT_BASE
        out = {v for k, v in (self.tarot.get("assign") or {}).items() if k != scene}
        cards = [self.ARCANA + s * self.SUIT_SIZE + r for r in range(self.SUIT_SIZE)]
        songs = [self._tarot_entry(x)["song"] for x in cards if x not in out and self._tarot_entry(x)]
        return songs or [self._tarot_entry(x)["song"] for x in cards if self._tarot_entry(x)]

    def tarot_reveal(self, scene: str, sid: str | None = None):
        """牌背后的歌第一次放出来以后，牌就“翻开”了。"""
        c = self.tarot_card(scene)
        if c is None:
            return
        if c >= self.SUIT_BASE:
            e = next((e for e in self.tarot.get("draw") or [] if e["song"] == sid
                      and self.tarot_suit_of(e["card"]) == c - self.SUIT_BASE), None) if sid else None
            if e is None:
                return
            c = e["card"]
        with _lock:
            rev = self.tarot.setdefault("revealed", [])
            if c not in rev:
                rev.append(c)
                self.save()

    def tarot_revealed_songs(self) -> set:
        """今天已经翻开的牌背后的歌（播放列表只列这些，没翻开的不告诉界面）。"""
        rev = set(self.tarot.get("revealed") or [])
        return {e["song"] for e in self.tarot.get("draw") or [] if e.get("card") in rev and e.get("song")}

    def tarot_json(self) -> dict:
        """给界面：只给牌号和已经翻开的歌，没翻开的歌不告诉界面。"""
        t = self.tarot_today()
        pid = t.get("playlist", "")
        p = self.playlists.get(pid) or {}
        rev = set(t.get("revealed") or [])
        cards = []
        for e in t.get("draw") or []:
            c = {"card": e["card"]}
            if e["card"] in rev:
                s = self.songs.get(e["song"]) or {}
                c["song"] = {"name": s.get("name") or e["song"], "artist": s.get("artist", "")}
            cards.append(c)
        return {"playlist": pid if p else "", "playlist_name": p.get("name", ""),
                "playlist_count": len(p.get("songs") or []), "day": t.get("day", ""),
                "cards": cards, "suits": self.tarot_suits(), "assign": dict(t.get("assign") or {})}

    def to_json(self) -> dict:
        return {"songs": self.songs, "playlists": self.playlists, "scenes": self.scenes}
