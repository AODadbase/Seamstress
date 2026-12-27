"""好友（E.1 / E.2 / E.5）：pid、friends.json、组排统计与亲和度。

"好友" = 装了 Seamstress、和你同队开黑过的人。身份只用 pid（puuid 的哈希），puuid 不出本机：
本文件不记日志里的 puuid，也不把 puuid 写进 friends.json。
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import os
import threading
import time

from . import coins as _coins

log = logging.getLogger(__name__)

DAYS_MAX = 400          # duo.days 最多存 400 个
RECENT_MAX = 20         # duo.recent 最多 20 局
BET_DAYS = 7            # duo.bet_day 只留最近 7 个 day 键（07:00 界）
RESET_HOUR = 7          # 一天以本地 07:00 为界（与 SS币同一条线）


def pid(puuid: str) -> str:
    """E.1：pid = sha256("seamstress-pid:" + puuid) 的前 16 位；没有 puuid 时为 ""。"""
    puuid = str(puuid or "")
    if not puuid:
        return ""
    return hashlib.sha256(("seamstress-pid:" + puuid).encode()).hexdigest()[:16]


def js_len(s: str) -> int:
    """UTF-16 码元数，与中转 JS 的 msg.length 一致（emoji 计 2；E.4 v6 m11）。"""
    return len(str(s).encode("utf-16-le")) // 2


def day_key(t: float | None = None) -> str:
    """本地 07:00 为界的日期键（06:59 还算前一天）；就是 coins.day_key（本地墙钟相减，gate P2 条件 5）。"""
    return _coins.day_key(t)


def affinity(games: int, wins: int, wr_me: float) -> tuple[int, dict]:
    """E.5 亲和度（0–100）= 场次分 + 默契分；返回 (总分, {"games": 场次分, "synergy": 默契分})。

    场次分 = 60 × (1 − e^(−games/30))；默契分 = 40 × clamp(0.5 + 2.5 × (wr_duo − wr_me), 0, 1)，games < 5 时固定 20。
    Amendment 7 / gate P1：两部分各自四舍五入（half-up），总分 = 两个取整后的部分之和，
    所以 tooltip 两数相加永远等于总分（例 86 局 → 56.6 → 57 + 30 = 87）。"""
    games = max(0, int(games or 0))
    g = 60 * (1 - math.exp(-games / 30))
    if games < 5:
        syn = 20.0
    else:
        wr_duo = (wins or 0) / games
        syn = 40 * min(1.0, max(0.0, 0.5 + 2.5 * (wr_duo - float(wr_me or 0))))
    gi, si = int(math.floor(g + 0.5)), int(math.floor(syn + 0.5))
    return gi + si, {"games": gi, "synergy": si}


def main_role(roles: dict) -> str:
    roles = {k: v for k, v in (roles or {}).items() if k and v}
    if not roles:
        return ""
    return max(sorted(roles), key=lambda k: roles[k])


def _new_duo() -> dict:
    return {"games": 0, "wins": 0, "days": [], "cur_streak": 0, "best_streak": 0, "worst_streak": 0,
            "roles_me": {}, "roles_them": {}, "pairs": {}, "modes": {}, "ptitles": [],
            "bet_net": 0, "bet_won": 0, "bet_lost": 0, "bet_day": {}, "recent": []}


def _new_friend() -> dict:
    return {"name": "", "tag": "", "ver": "", "first_t": 0, "last_t": 0, "profile": None, "profile_t": 0,
            "duo": _new_duo()}


# 好友 tag 的来源，按优先级（gate P6 裁定 2）：profile.tag → eog riotIdTagLine → 房间 hello 的 tag → lobby gameTag。
TAG_SOURCES = ("profile", "eog", "hello", "lobby")


def _put_tag(f: dict, tag, src: str) -> bool:
    """按来源优先级写 `tag`：空值不覆盖已有值；低优先级的来源不覆盖高优先级来源写的值。`tag_src` 记来源。"""
    tag = str(tag or "").strip()[:16]
    if not tag or src not in TAG_SOURCES:
        return False
    rank = TAG_SOURCES.index(src)
    cur = f.get("tag_src")
    cur_rank = TAG_SOURCES.index(cur) if cur in TAG_SOURCES else (len(TAG_SOURCES) if not f.get("tag") else 1)
    if rank > cur_rank and f.get("tag"):
        return False
    if f.get("tag") == tag and f.get("tag_src") == src:
        return False
    f["tag"], f["tag_src"] = tag, src
    return True


def _line(p) -> dict:
    return {"champion": p.champion, "cid": p.champion_id, "k": p.kills, "d": p.deaths, "a": p.assists,
            "pos": getattr(p, "pos", "")}


class Friends:
    """friends.json（`config.app_dir()`，原子写，线程锁；E.2）。"""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self.data = self._load()

    # ---- 存储 ----
    @staticmethod
    def _empty() -> dict:
        return {"v": 1, "me": "", "friends": {}, "views": 0}

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("friends"), dict):
                raise ValueError("bad friends.json")
        except FileNotFoundError:
            return self._empty()
        except Exception:
            log.warning("friends.json 读不了，备份后重建", exc_info=True)
            try:
                os.replace(self.path, self.path + f".bad-{int(time.time())}")
            except OSError:
                pass
            return self._empty()
        base = self._empty()
        base.update(d)
        for f in base["friends"].values():
            for k, v in _new_friend().items():
                f.setdefault(k, v)
            for k, v in _new_duo().items():
                f["duo"].setdefault(k, v)
        return base

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            log.warning("保存好友失败", exc_info=True)

    # ---- 身份 ----
    def set_me(self, puuid: str) -> str:
        me = pid(puuid)
        if me and me != self.data.get("me"):
            with self.lock:
                self.data["me"] = me
                self._save()
        return me

    def get(self, fpid: str) -> dict | None:
        with self.lock:
            f = self.data["friends"].get(fpid)
            return copy.deepcopy(f) if f else None

    def _snapshot(self) -> dict:
        """在锁内深拷贝 friends（读接口用，避免 API 线程读时赛后线程在写；gate P1 条件 4）。"""
        with self.lock:
            return copy.deepcopy(self.data["friends"])

    # ---- 对局后 ----
    def record_game(self, rep, peers, wr_me: float = 0.5, t: float | None = None, ver: dict | None = None,
                    tags: dict | None = None) -> list[str]:
        """一局结束：我方开黑成员里 pid 出现在本局房间 peers（锁定快照 + 赛后在线者）里的人 → 写入 / 更新好友（E.1）。

        rep 是 postgame.Report（已 mark_party / assign_titles）；peers 是 pid 集合；wr_me 是我的总胜率；
        ver 可选 {pid: 版本号}；tags 可选 {pid: {"hello": tag, "lobby": tag}}（eog 没有 tag 时的回退，裁定 2）。
        返回本局更新到的好友 pid 列表。"""
        t = time.time() if t is None else t
        day = day_key(t)
        peers = {p for p in (peers or ()) if p}
        me_line = next((p for p in rep.players if p.me), None)
        if me_line is None:
            return []
        my_pid = pid(getattr(me_line, "puuid", "") or "")
        done = []
        with self.lock:
            if my_pid:
                self.data["me"] = my_pid
            for p in rep.players:
                if not (p.mine and p.party) or p.me:
                    continue
                fp = pid(getattr(p, "puuid", "") or "")
                if not fp or fp == my_pid or fp not in peers:
                    continue
                f = self.data["friends"].setdefault(fp, _new_friend())
                f["name"] = p.name
                _put_tag(f, getattr(p, "tag", ""), "eog")
                for src, tg in ((tags or {}).get(fp) or {}).items():
                    _put_tag(f, tg, src)
                if ver and ver.get(fp):
                    f["ver"] = str(ver[fp])
                f["first_t"] = f.get("first_t") or int(t)
                f["last_t"] = int(t)
                self._update_duo(f["duo"], rep, me_line, p, day, t)
                done.append(fp)
            if done:
                self._save()
        return done

    @staticmethod
    def _update_duo(d: dict, rep, me, them, day: str, t: float) -> None:
        win = bool(rep.win)
        d["games"] += 1
        d["wins"] += int(win)
        if day not in d["days"]:
            d["days"] = (d["days"] + [day])[-DAYS_MAX:]
        cur = d["cur_streak"]
        cur = (cur + 1 if cur > 0 else 1) if win else (cur - 1 if cur < 0 else -1)
        d["cur_streak"] = cur
        d["best_streak"] = max(d["best_streak"], cur if cur > 0 else 0)
        d["worst_streak"] = max(d["worst_streak"], -cur if cur < 0 else 0)
        mp, tp = getattr(me, "pos", ""), getattr(them, "pos", "")
        if mp:
            d["roles_me"][mp] = d["roles_me"].get(mp, 0) + 1
        if tp:
            d["roles_them"][tp] = d["roles_them"].get(tp, 0) + 1
        if mp and tp:
            key = f"{mp}+{tp}"            # 我的位置 + 他的位置（E.2 示例："MIDDLE+JUNGLE"）
            d["pairs"][key] = d["pairs"].get(key, 0) + 1
        if rep.mode:
            d["modes"][rep.mode] = d["modes"].get(rep.mode, 0) + 1
        d["ptitles"] = sorted(set(d["ptitles"]) | set(rep.party_titles or []))
        d["recent"] = ([{"game": rep.game_id, "t": int(t), "win": win, "mode": rep.mode,
                         "me": _line(me), "them": _line(them)}] + d["recent"])[:RECENT_MAX]

    # ---- 压注两两净额（E.7 第 6 步 / E.7b） ----
    def record_pairs(self, me: str, pairs, t: float | None = None) -> dict:
        """一局结算输出的 `pairs`（[from, to, amount]，压注与单挑都可以）里与我有关的条目，按对方 pid 累加进
        duo.bet_won（我从他那赢）/ bet_lost（输给他）/ bet_net / bet_day[07:00 日]（只留最近 7 个 day 键）。
        手续费不算在两两净额里。只累加已经是好友的人（record_game 先于本函数调用）。返回 {pid: 本次净额}。"""
        day = day_key(t)
        flow: dict = {}                                     # 对方 pid -> [赢, 输]
        for x in pairs or ():
            try:
                f, to, a = str(x[0]), str(x[1]), int(x[2])
            except (TypeError, ValueError, IndexError):
                continue
            if a <= 0 or f == to or not me or me not in (f, to):
                continue
            if to == me:
                flow.setdefault(f, [0, 0])[0] += a
            else:
                flow.setdefault(to, [0, 0])[1] += a
        done = {}
        with self.lock:
            for other, (w, lo) in sorted(flow.items()):
                fr = self.data["friends"].get(other)
                if not fr:
                    continue
                d = fr["duo"]
                d["bet_won"] += w
                d["bet_lost"] += lo
                d["bet_net"] = d["bet_won"] - d["bet_lost"]
                bd = d["bet_day"].setdefault(day, {"won": 0, "lost": 0})
                bd["won"] += w
                bd["lost"] += lo
                for k in sorted(d["bet_day"])[:-BET_DAYS]:
                    del d["bet_day"][k]
                done[other] = w - lo
            if done:
                self._save()
        return done

    # ---- 资料缓存（E.4） ----
    def set_profile(self, fpid: str, profile: dict, t: float | None = None) -> bool:
        """收到队友 `profile` 消息：只缓存已经是好友的人（不同时组排的好友只能看缓存）。"""
        if not fpid or fpid not in self.data["friends"] or not isinstance(profile, dict):
            return False
        prof = {k: v for k, v in profile.items() if k not in ("type", "puuid", "debt", "discord", "path")}
        with self.lock:
            f = self.data["friends"][fpid]
            strip = lambda d: {k: v for k, v in d.items() if k != "t"} if isinstance(d, dict) else d   # noqa: E731
            keys = ("name", "ver", "tag", "tag_src")
            before = (strip(copy.deepcopy(f.get("profile"))), {k: f.get(k) for k in keys})
            f["profile"], f["profile_t"] = prof, int(time.time() if t is None else t)
            for k in ("name", "ver"):
                if prof.get(k):
                    f[k] = str(prof[k])
            _put_tag(f, prof.get("tag"), "profile")
            if before == (strip(prof), {k: f.get(k) for k in keys}):
                return False      # 内容没变（队友重连 / 重新进房又发了一遍）：不落盘（profile_t 只在内存里更新）
            self._save()
        return True

    def set_tag(self, fpid: str, tag, src: str) -> bool:
        """房间 hello 的 tag / lobby 的 gameTag（只更新已经是好友的人；按 TAG_SOURCES 的优先级）。"""
        with self.lock:
            f = self.data["friends"].get(fpid)
            if not f or not _put_tag(f, tag, src):
                return False
            self._save()
            return True

    def log_view(self) -> int:
        """打开好友资料（friend_view_log，"串门"成就用）。"""
        with self.lock:
            self.data["views"] = int(self.data.get("views", 0)) + 1
            self._save()
            return self.data["views"]

    # ---- 给界面用（A.4 #6 / #7） ----
    def list_view(self, online=(), wr_me: float = 0.5) -> dict:
        online = set(online or ())
        rows = []
        for fp, f in self._snapshot().items():
            d = f["duo"]
            aff, parts = affinity(d["games"], d["wins"], wr_me)
            rows.append({"pid": fp, "name": f["name"], "tag": f["tag"], "online": fp in online,
                         "games": d["games"], "wins": d["wins"], "wr": round(d["wins"] / d["games"], 3) if d["games"] else 0.0,
                         "affinity": aff, "aff_parts": parts, "main_role": main_role(d["roles_them"]),
                         "party_titles": len(d["ptitles"]), "last_t": f["last_t"], "ver": f["ver"]})
        rows.sort(key=lambda r: -r["last_t"])
        return {"friends": rows}

    def profile_view(self, fpid: str, online=(), wr_me: float = 0.5, day: str | None = None) -> dict | None:
        """好友资料抽屉；不认识的 pid 返回 None（app 抛 ApiError("unknown")）。离线时 profile 是缓存，看 cached_t。"""
        f = self.get(fpid)
        if not f:
            return None
        d = f["duo"]
        aff, parts = affinity(d["games"], d["wins"], wr_me)
        day = day or day_key()
        bt = d["bet_day"].get(day) or {"won": 0, "lost": 0}
        return {"pid": fpid, "name": f["name"], "tag": f["tag"], "online": fpid in set(online or ()),
                "cached_t": f["profile_t"], "profile": copy.deepcopy(f["profile"]),
                "duo": {"games": d["games"], "wins": d["wins"],
                        "wr": round(d["wins"] / d["games"], 3) if d["games"] else 0.0,
                        "affinity": aff, "aff_parts": parts, "roles_me": dict(d["roles_me"]),
                        "roles_them": dict(d["roles_them"]), "modes": dict(d["modes"]),
                        "party_titles": list(d["ptitles"]), "bet_net": d["bet_net"], "bet_won": d["bet_won"],
                        "bet_lost": d["bet_lost"], "bet_today": {"won": bt.get("won", 0), "lost": bt.get("lost", 0)},
                        "recent": copy.deepcopy(d["recent"])}}
