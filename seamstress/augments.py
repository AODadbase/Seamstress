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
# 季 key（第三列）发出去就**永远不改、不删**：成就 id 里带它（kiwi_tier_k16_24_…），改了等于换一批新成就、同样的局再发一次币
# （tests/test_ach_expand3_c2.py 的 SHIPPED_KEYS 钉住）。只能改起止版本、往后加行。
# 新的一期：把上一行的结束版本填上再加一行。新一期开始后、发版加行之前打的局会先算在上一期（上一期的成就可能因此多拿），
# 加行后这些局归到新一期、新一期的成就按它们补发（同一条成就不会发两次）。所以新一期的行最好在大更新那个版本之前就发出去。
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


# ---------------------------------------------------------------- ④c-2：海克斯表（名字 / 稀有度 / 图标）
# George 2026-12-19 的导出核实：只有 cherry-augments.json 可用（600 条），斗魂竞技场和海克斯大乱斗混在一张表里、
# 没有区分模式的字段；kiwi / mayhem / aram / augments 都是 400。所以「本季海克斯池」= 实际选到过的，不按表划分母。
# 每次连上客户端读一次（不论调试模式），只留 id / 名字 / 稀有度 / 图标路径，缓存到 app_dir/augments_table.json；
# 下次启动先用缓存。名字跟客户端语言。kEventChoice（多一个槽、属性铁砧之类的选项）不是海克斯，丢掉。
TABLE_PATH = "/lol-game-data/assets/v1/cherry-augments.json"
TABLE_CACHE = "augments_table.json"
RARITY = {"kSilver": "silver", "kGold": "gold", "kPrismatic": "prism"}
TABLE_MAX = 5000                       # 合理的条数上限（坏数据挡掉）
_ICON_RE = re.compile(r"^/lol-game-data/assets/[A-Za-z0-9_./-]{1,200}\.png$")
_table: dict = {}                      # 海克斯 id(int) → {"name", "rarity", "icon"}
_table_lock = threading.Lock()


def parse_table(body) -> dict:
    """客户端 cherry-augments.json → {id: {"name", "rarity", "icon"}}；坏条目跳过，不抛。"""
    out = {}
    if not isinstance(body, list):
        return out
    for x in body[:TABLE_MAX]:
        if not isinstance(x, dict):
            continue
        aid, rar = _id(x.get("id")), RARITY.get(x.get("rarity"))
        name = x.get("nameTRA")
        if not aid or not rar or not isinstance(name, str) or not name.strip():
            continue
        icon = ""
        for k in ("augmentLargeIconPath", "augmentSmallIconPath"):
            v = x.get(k)
            if isinstance(v, str) and _ICON_RE.match(v) and ".." not in v:
                icon = v
                break
        out[aid] = {"name": name.strip()[:80], "rarity": rar, "icon": icon}
    return out


def set_table(t: dict) -> None:
    global _table
    with _table_lock:
        _table = dict(t or {})


def table() -> dict:
    return _table


def info(aid) -> dict | None:
    """某个海克斯的 {"name", "rarity", "icon"}；表里没有（还没读到表 / 新海克斯客户端表还没收录）→ None。"""
    return _table.get(_id(aid))


def rarity_of(aid) -> str:
    r = info(aid)
    return r["rarity"] if r else ""


def _write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def load_cached(path: str) -> int:
    """启动时：读缓存的海克斯表（没有 / 坏 → 不动当前表）。返回条数。"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        rows = d.get("rows") if isinstance(d, dict) else None
        t = parse_table([{**v, "id": int(k) if str(k).isdigit() else k} for k, v in rows.items()
                         if isinstance(v, dict)] if isinstance(rows, dict) else None)
    except Exception:                    # 坏缓存（含超深嵌套的 RecursionError）：当没有
        return 0
    if t:
        set_table(t)
    return len(t)


def _cache_rows(t: dict) -> dict:
    inv = {v: k for k, v in RARITY.items()}
    return {str(a): {"nameTRA": r["name"], "rarity": inv[r["rarity"]], "augmentLargeIconPath": r["icon"]}
            for a, r in t.items()}


def load_table(lcu, path: str) -> int:
    """连上客户端时：读 cherry-augments.json；读到了 → 换掉当前表并写缓存；读不到 → 用缓存。返回当前表条数。"""
    t = {}
    try:
        t = parse_table(lcu.get(TABLE_PATH))
    except Exception as e:
        log.debug("读海克斯表失败：%s", e)
    if not t:
        return load_cached(path) or len(_table)
    set_table(t)
    try:
        _write_json(path, {"note": "Seamstress cache of the local League client's augment table (names follow the "
                                   "client language). Kept on this machine only.",
                           "t": int(time.time()), "rows": _cache_rows(t)})
    except Exception:
        log.debug("写海克斯表缓存失败", exc_info=True)
    log.info("海克斯表：%d 条", len(t))
    return len(t)


def patch_of(version) -> str:
    """版本号 → "大.小"（"16.24.846.9498" → "16.24"；只有大版本 → "16.0"）；认不出 → ""。"""
    v = _ver(version)
    return f"{v[0]}.{v[1] or 0}" if v else ""
