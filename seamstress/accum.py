"""R211：本机评分校准数据（`score_accum.json`，只在这台电脑上，**不上传**）。

每评一局，把全场每个人的小维度原值累加进匿名的格子里：
    键 = 版本 | 模式档案 | 分路 | 英雄 id | 段位档        （没有名字、puuid、对局 id）
    值 = {"t": 最后一局的日期（天）, "n": 局数, "s": {小维度: [样本数, 原值之和]}}
英雄 id = 0 的格子是"这个分路所有人"（含本机玩家）；英雄格子**不含本机玩家自己**——
否则一个人把自己常玩的英雄打得好，会把那个英雄的期望抬高、反过来压自己的分。

- **版本衰减** `weight()`：当前版本 1.0，每隔一个版本 ×0.85（约 4 个版本减半），≥ 24 个版本或 ≥ 365 天 = 0。
- **清理** `purge()`：启动时和每次保存前，删掉 ≥ 365 天 / ≥ 24 个版本的格子；格子数超过 `MAX_CELLS` 时先删最旧的。
- **版本迁移**：文件带 `v`；旧版本按 `MIGRATIONS` 逐级升级；比本程序新的文件改名留底后重新开始（不覆盖看不懂的数据）。
- **留底文件**（`.bad-<时间>` / `.v<N>.bak`）：最多留一份（新的替掉旧的），启动时超过一年的删掉，"清除积累数据"全部删掉；
  没写完的临时文件（`.tmp`）启动时超过一小时的删掉。写盘用独立临时文件 + 跨进程锁（`atomic`），两个 App 同时保存也写不坏。
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time

from . import atomic

log = logging.getLogger(__name__)

V = 1
DAY = 86400.0
MAX_AGE_DAYS = 365
MAX_PATCHES = 24                 # 一年大约 24 个版本
DECAY = 0.85                     # 每个版本的权重系数
PATCH_DAYS = 14.0                # 跨赛季（大版本号变了）时按日期折算版本数
MAX_CELLS = 3000
TIER_BUCKETS = ("low", "mid", "high", "apex")            # 黑铁–白银 / 黄金–铂金 / 翡翠–钻石 / 大师以上；未知 = ""
TMP_STALE_S = 3600.0             # 启动时删掉超过这么久的临时文件（更新的可能是另一个 App 正在写）
MIGRATIONS: dict = {}            # {旧版本号: 函数(data) -> 下一版本的 data}；v1 是第一版，暂时为空


def patch_of(game_version) -> str:
    """"16.24.123.4567" → "16.24"；认不出 → ""。"""
    parts = str(game_version or "").split(".")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{int(parts[0])}.{int(parts[1])}"
    return ""


def tier_bucket(t) -> str:
    """段位值（0 = 黑铁 IV … 5 = 翡翠 IV … 7 = 大师）→ 档；None → ""。"""
    if not isinstance(t, (int, float)):
        return ""
    return "low" if t < 3 else "mid" if t < 5 else "high" if t < 7 else "apex"


def patch_gap(now_patch: str, patch: str, age_days: float) -> float:
    """两个版本之间隔了几个版本。同一个大版本号：小版本号之差；跨赛季或认不出：按日期（14 天一个版本）。"""
    a, b = now_patch.split("."), patch.split(".")
    if len(a) == 2 and len(b) == 2 and a[0] == b[0]:
        return float(max(0, int(a[1]) - int(b[1])))
    by_date = float(max(0, round(age_days / PATCH_DAYS)))
    if not now_patch or not patch:
        return by_date
    return max(1.0, by_date)


def weight(now_patch: str, patch: str, age_days: float) -> float:
    """这个格子现在的权重：0.85 ^ 相隔版本数；≥ 24 个版本或 ≥ 365 天 → 0。"""
    if age_days >= MAX_AGE_DAYS:
        return 0.0
    d = patch_gap(now_patch, patch, max(0.0, age_days))
    return 0.0 if d >= MAX_PATCHES else DECAY ** d


_BACKUP = re.compile(r"\.bad-(\d{1,12})|\.v\d{1,6}\.bak")


def _rm(path: str) -> int:
    try:
        os.remove(path)
        return 1
    except OSError:
        return 0


def _key(patch: str, mode: str, role: str, champ: int, bucket: str) -> str:
    return f"{patch}|{mode}|{role}|{int(champ)}|{bucket}"


class Store:
    def __init__(self, path: str | None, clock=time.time):
        self.path = path
        self.clock = clock
        self.lock = threading.RLock()
        self.data = self._load()
        self.purge_files()
        if self.purge():
            self.save()

    # ---- 存储 ----
    def _empty(self) -> dict:
        return {"v": V, "cells": {}}

    def _load(self) -> dict:
        if not self.path:
            return self._empty()
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("cells"), dict):
                raise ValueError("bad score_accum.json")
        except FileNotFoundError:
            return self._empty()
        except Exception:
            log.warning("score_accum.json 读不了，备份后重建", exc_info=True)
            self._aside(f".bad-{int(self.clock())}")
            return self._empty()
        v = d.get("v")
        v = v if isinstance(v, int) and not isinstance(v, bool) else 0
        if v > V:
            log.warning("score_accum.json 是更新的版本（v%s），留底后重新开始", v)
            self._aside(f".v{v}.bak")
            return self._empty()
        try:
            while v < V:
                d = MIGRATIONS[v](d)
                v = int(d["v"])
        except Exception:
            log.warning("score_accum.json 升级失败（v%s），留底后重新开始", v, exc_info=True)
            self._aside(f".v{v}.bak")
            return self._empty()
        cells = {}
        for k, c in d["cells"].items():
            if (isinstance(k, str) and k.count("|") == 4 and isinstance(c, dict) and isinstance(c.get("t"), (int, float))
                    and isinstance(c.get("n"), (int, float)) and isinstance(c.get("s"), dict)):
                s = {m: [float(x[0]), float(x[1])] for m, x in c["s"].items()
                     if isinstance(x, list) and len(x) == 2 and all(isinstance(y, (int, float)) and math.isfinite(y) for y in x)}
                cells[k] = {"t": int(c["t"]), "n": int(c["n"]), "s": s}
        return {"v": V, "cells": cells}

    def _aside(self, suffix: str) -> None:
        """看不懂的文件改名留底；之前的留底先删掉（最多留一份）。"""
        for f in self._files(backups=True, temps=False):
            _rm(f)
        try:
            os.replace(self.path, self.path + suffix)
        except OSError:
            pass

    def _files(self, backups: bool = True, temps: bool = True) -> list:
        """这个文件的留底 / 临时文件（完整路径）。"""
        if not self.path:
            return []
        d, base = os.path.split(os.path.abspath(self.path))
        try:
            names = os.listdir(d)
        except OSError:
            return []
        out = []
        for n in names:
            if backups and _BACKUP.fullmatch(n[len(base):] if n.startswith(base) else ""):
                out.append(os.path.join(d, n))
            elif temps and atomic.is_temp_of(self.path, n):
                out.append(os.path.join(d, n))
        return out

    def purge_files(self) -> int:
        """启动时：超过一年的留底、超过一小时的临时文件删掉；留底多于一份时只留最新的。返回删掉的个数。"""
        now = self.clock()
        n = 0
        backs = []
        for f in self._files():
            m = _BACKUP.fullmatch(f[len(os.path.abspath(self.path)):])
            try:
                t = float(m.group(1)) if m and m.group(1) else os.path.getmtime(f)
            except OSError:
                continue
            if m is None:
                if now - t > TMP_STALE_S:
                    n += _rm(f)
            elif now - t >= MAX_AGE_DAYS * DAY:
                n += _rm(f)
            else:
                backs.append((t, f))
        for _t, f in sorted(backs, reverse=True)[1:]:
            n += _rm(f)
        return n

    def save(self) -> bool:
        if not self.path:
            return True
        with self.lock:
            self.purge()
            text = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
            ok = atomic.write_text(self.path, text)      # 在锁里写：同一进程的 learn / clear 不会交错
        if not ok:
            log.warning("保存评分校准数据失败")
        return ok

    def clear(self) -> bool:
        """设置里的"清除积累数据"：清空并立刻写盘，留底 / 临时文件一起删掉。返回是否写盘成功。"""
        with self.lock:
            self.data = self._empty()
            ok = self.save()
            for f in self._files():
                _rm(f)
        return ok

    def today(self) -> int:
        return int(self.clock() // DAY)

    def newest_patch(self) -> str:
        best, key = "", (-1, -1)
        for k in self.data["cells"]:
            p = k.split("|", 1)[0].split(".")
            if len(p) == 2 and p[0].isdigit() and p[1].isdigit() and (int(p[0]), int(p[1])) > key:
                key, best = (int(p[0]), int(p[1])), k.split("|", 1)[0]
        return best

    def purge(self, now_patch: str = "") -> int:
        """删掉过期（≥ 365 天 / ≥ 24 个版本）的格子，再把总数压到 MAX_CELLS（先删最旧的）。返回删掉的个数。"""
        with self.lock:
            cells = self.data["cells"]
            now_patch = now_patch or self.newest_patch()
            today = self.today()
            dead = [k for k, c in cells.items() if weight(now_patch, k.split("|", 1)[0], today - c["t"]) <= 0.0]
            for k in dead:
                del cells[k]
            over = len(cells) - MAX_CELLS
            if over > 0:
                old = sorted(cells, key=lambda k: (cells[k]["t"], cells[k]["n"], k))[:over]
                for k in old:
                    del cells[k]
                dead += old
            return len(dead)

    # ---- 写 ----
    def add(self, patch: str, mode: str, bucket: str, rows: list) -> None:
        """一局：rows = [{"role", "champ", "me", "vals": {小维度: 原值}}]。之后调用方自己 save()。"""
        day = self.today()
        with self.lock:
            cells = self.data["cells"]
            for r in rows:
                vals = {m: float(v) for m, v in (r.get("vals") or {}).items() if isinstance(v, (int, float)) and math.isfinite(v)}
                if not vals:
                    continue
                champs = [0] if r.get("me") or not int(r.get("champ") or 0) else [0, int(r["champ"])]
                for champ in champs:
                    c = cells.setdefault(_key(patch, mode, str(r.get("role") or ""), champ, bucket), {"t": day, "n": 0, "s": {}})
                    c["t"] = max(int(c["t"]), day)
                    c["n"] += 1
                    for m, v in vals.items():
                        s = c["s"].setdefault(m, [0.0, 0.0])
                        s[0] += 1
                        s[1] = round(s[1] + v, 4)

    # ---- 读 ----
    def mean(self, now_patch: str, mode: str, role: str, champ: int, mid: str) -> tuple[float, float]:
        """(有效样本数, 加权平均)：所有版本 / 段位档的格子按 `weight()` 加权合并。没有 → (0, 0)。"""
        today = self.today()
        tail = f"|{mode}|{role}|{int(champ)}|"
        n = tot = 0.0
        with self.lock:
            for k, c in self.data["cells"].items():
                if tail not in k:
                    continue
                parts = k.split("|")
                if parts[1] != mode or parts[2] != role or parts[3] != str(int(champ)):
                    continue
                s = c["s"].get(mid)
                if not s or s[0] <= 0:
                    continue
                w = weight(now_patch, parts[0], today - c["t"])
                n += w * s[0]
                tot += w * s[1]
        return (n, tot / n) if n > 0 else (0.0, 0.0)

    def stats(self) -> dict:
        with self.lock:
            cells = self.data["cells"]
            per = {"arena": 16}                    # 每局记几个人（分路格子 = 全场；斗魂 16 人，其他 10 人）；约数，只用于显示 / 诊断
            players = sum(c["n"] / per.get(k.split("|")[1], 10) for k, c in cells.items() if k.split("|")[3] == "0")
            return {"cells": len(cells), "games": int(round(players))}
