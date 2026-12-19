"""海克斯大乱斗（KIWI）的增强符文：数据层（主线 3 ④c-1，seamstress-design/achv-expand/4c-PLAN.md + PM 12-19 定案）。

- `from_stats(s)`：结算块 stats `PLAYER_AUGMENT_1..6`（或驼峰 `playerAugment1..6`）/ 对局详情 participants[].stats 里的
  海克斯 id，0 = 空格子；只要正整数，同一个人去重，保持顺序。
- 「季」= 可配置的版本区间表 `SEASONS` → 季 key；表里没覆盖的版本按大版本号（"16.24.846.9498" → "16"）。
  任何 id 语义都不写死季；④c-2 的图鉴条目从这里的季 key 和每季计数（ach_expand3 的 st["kx"]）生成。
- 只有 id，没有名字和稀有度：**不从 id 的千位推测稀有度**（④c-2 拿到客户端的增强符文表后再接）。
- 调试模式：连上客户端时把候选的增强符文数据表原样存到 app_dir()/debug/augment_tables.json（只在本机，不上传），
  用来核实表名（`dump_tables`）。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time

log = logging.getLogger(__name__)

SLOTS = 6
KEYS = tuple((f"PLAYER_AUGMENT_{i}", f"playerAugment{i}") for i in range(1, SLOTS + 1))
ID_MAX = 10_000_000                     # 合理的海克斯 id 上限（坏数据挡掉）


def _id(v) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        if isinstance(v, str) and v.strip().isdigit():
            v = int(v.strip())
        else:
            return 0
    try:
        n = int(v)
    except (OverflowError, ValueError):
        return 0
    return n if 0 < n < ID_MAX and n == v else 0


def from_stats(s) -> list:
    """一个人的海克斯 id 列表（按格子顺序，去掉 0 / 缺的 / 坏的，去重）。"""
    if not isinstance(s, dict):
        return []
    out = []
    for keys in KEYS:
        for k in keys:
            if k in s:
                a = _id(s.get(k))
                if a and a not in out:
                    out.append(a)
                break
    return out


# ---------------------------------------------------------------- 季
# 季 = 海克斯大乱斗的一期大更新（换城邦、换海克斯池；George 2026-12-19）。一期一行：(起始版本, 结束版本（含，None = 至今）, 季 key)。
# 版本按 (大, 小) 比较。新的一期 = 把上一行的结束版本填上、再加一行，不用改成就代码；旧期的计数和已解锁保留，不再增长。
# 表里没覆盖的版本（更早的）按大版本号兜底（"16.10" → "16"）。
# 当前这一期的起点 16.24 是 2026-12-19 第一次在真实对局里见到的版本，**未核实这一期实际从哪个版本开始**；核实后改这一行的起点。
SEASONS: tuple = (("16.24", None, "k16.24"),)


def _ver(v) -> tuple | None:
    m = re.match(r"^\s*(\d{1,4})(?:\.(\d{1,4}))?", str(v or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 0)


def season_of(version, table=None) -> str:
    """对局版本号 → 季 key；认不出 → ""。table 不给 = 模块的 SEASONS。"""
    v = _ver(version)
    if v is None:
        return ""
    for row in (SEASONS if table is None else table) or ():
        try:
            lo, hi, key = row
        except (TypeError, ValueError):
            continue
        a, b = _ver(lo), (_ver(hi) if hi is not None else (9999, 9999))
        if a is not None and b is not None and a <= v <= b and isinstance(key, str) and key:
            return key[:16]
    return str(v[0])


# 客户端版本（连上客户端时读 /lol-patch/v1/game-version）：结算块里没有版本号，对局详情没取到时用它
_client_version = ""
GAME_VERSION_PATH = "/lol-patch/v1/game-version"


def set_client_version(v) -> None:
    global _client_version
    _client_version = str(v or "")[:40] if _ver(v) else ""


def client_version() -> str:
    return _client_version


def read_client_version(lcu) -> str:
    try:
        set_client_version(lcu.get(GAME_VERSION_PATH))
    except Exception as e:
        log.debug("读客户端版本失败：%s", e)
    return _client_version


# ---------------------------------------------------------------- 调试：存候选增强符文表
# 客户端 game-data 插件的候选表（④c-2 前核实用）：
# - cherry-augments.json：斗魂竞技场（Cherry）的增强符文表，确定存在，看海克斯大乱斗是不是共用它；
# - kiwi-augments.json / kiwi/augments.json：海克斯大乱斗的内部代号是 KIWI（gameMode），按 cherry 的命名猜；
# - mayhem-augments.json / aram-augments.json：按对外名字猜；
# - augments.json：通用名。
# 另外存 /lol-patch/v1/game-version，方便对上版本。
CANDIDATE_PATHS = (
    "/lol-game-data/assets/v1/cherry-augments.json",
    "/lol-game-data/assets/v1/kiwi-augments.json",
    "/lol-game-data/assets/v1/kiwi/augments.json",
    "/lol-game-data/assets/v1/mayhem-augments.json",
    "/lol-game-data/assets/v1/aram-augments.json",
    "/lol-game-data/assets/v1/augments.json",
    GAME_VERSION_PATH,
)
DUMP_NAME = "augment_tables.json"
_dump_lock = threading.Lock()


def _status_of(e) -> int | None:
    r = getattr(e, "response", None)
    code = getattr(r, "status_code", None)
    return code if isinstance(code, int) else None


def dump_tables(lcu, path: str, paths=CANDIDATE_PATHS) -> bool:
    """调试模式：把每个候选路径的结果（status + body，或出错信息）写到 path（JSON，只在本机，不上传）。
    lcu 只要有 get(path) -> 已解析的 JSON（HTTP 错误抛带 response.status_code 的异常，同 riot.LcuClient）。
    写失败 / 全部失败只记日志；返回是否写成了文件。"""
    out = {}
    for p in paths:
        try:
            body = lcu.get(p)
            out[p] = {"status": 200, "body": body}
        except Exception as e:
            out[p] = {"status": _status_of(e), "error": f"{type(e).__name__}: {e}"[:300]}
    ok = [p for p, r in out.items() if r.get("status") == 200]
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with _dump_lock:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"note": "Seamstress debug dump: candidate augment tables from the local League client. "
                                   "Kept on this machine only; never uploaded.",
                           "t": int(time.time()), "results": out}, f, ensure_ascii=False)
            os.replace(tmp, path)
        log.info("调试：候选增强符文表已写到 %s（只在本机）；有数据的：%s", path, ", ".join(ok) or "无")
        return True
    except Exception:
        log.warning("写增强符文调试数据失败", exc_info=True)
        return False
