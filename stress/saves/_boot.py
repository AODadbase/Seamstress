"""压力测试「存档升级与损坏」共用：选代码版本（STRESS_SRC）、把数据目录指到临时目录、按 App.__init__ 的顺序起持久化相关部件。
不是产品代码；只在 stress/saves/ 下用。"""
from __future__ import annotations

import json
import os
import sys

SRC = os.environ.get("STRESS_SRC", "/home/user/seamstress")
if SRC not in sys.path:
    sys.path.insert(0, SRC)
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = os.environ.get("STRESS_TMP", "/tmp/stress-saves")
GOLDEN = os.path.join(TMP, "golden")
PROFILES = ("new", "mid", "heavy")

# 存档文件 → 产品代码约定的坏文件备份名（前缀匹配）；None = 缓存文件，坏了可以从客户端重新取，不要求备份
BACKUP_RULE = {
    "hall_of_fame.json": None,            # 产品代码里没有坏文件备份（只有 2.0.1 迁移的 hall_of_fame.2_0_1.bak.json）
    "coins.json": "coins.json.bad-",
    "friends.json": "friends.json.bad-",
    "settings.json": "settings.json.corrupt-",
    "debriefs.json": "debriefs.json.bad-",
    "my_presets.json": "my_presets.json.bak",
}
CACHE_FILES = ("augments_table.json", "champions.json", "items.json")
DATA_FILES = ("hall_of_fame.json", "coins.json", "friends.json", "settings.json", "config.toml",
              "debriefs.json", "my_presets.json")


def point_app_dir(d: str) -> None:
    from seamstress import config
    config.app_dir = lambda: d


class Clock:
    def __init__(self, t: float):
        self.t = float(t)

    def __call__(self) -> float:
        return self.t


def boot(d: str, clock, *, with_table=None, quiet=True):
    """按 App.__init__ 的顺序：config.load → PostGame(hall_of_fame.json) → wire_catalog（缓存的英雄目录 / 海克斯表）
    → Friends → CoinHub(Coins) → hub.start() → _augments_loaded（meta_now）→ Debriefs → Presets。
    with_table：假 LCU 的 cherry-augments.json 行（模拟连上客户端后 wire_augments 读到表 → on_table → meta_now）。
    返回 dict 部件。"""
    import logging
    if quiet:
        logging.disable(logging.CRITICAL)
    reset_process_state()
    point_app_dir(d)
    from seamstress import app as A
    from seamstress import coins as C
    from seamstress import config
    from seamstress import debrief as D
    from seamstress import friends as F
    from seamstress import postgame as P
    from seamstress import presets as PR
    cfg = config.load()
    pg = P.PostGame(cfg, os.path.join(d, "hall_of_fame.json"))
    try:
        A.wire_catalog(pg, None, app_dir=d)
    except Exception:
        logging.getLogger("stress").warning("wire_catalog", exc_info=True)   # App 里同样被 try 包住
    fr = F.Friends(os.path.join(d, "friends.json"))
    hub = A.CoinHub(C.Coins(os.path.join(d, "coins.json"), clock=clock), pg.hof, os.path.join(d, "friends.json"), friends=fr)
    hub.general = cfg.general
    try:                                    # App.__init__ 同样包了 try（SS币启动出错只记日志）
        hub.start()
        if hasattr(hub, "meta_now"):          # 2.4.0：App._augments_loaded（启动时用缓存的海克斯表补发）
            hub.meta_now()
    except Exception:
        logging.getLogger("stress").warning("coinhub.start", exc_info=True)
        if os.environ.get("STRESS_STRICT_START"):
            raise
    if with_table is not None:
        _feed_table(d, hub, with_table)
    deb = D.Debriefs(os.path.join(d, "debriefs.json"), party=None, hof=pg.hof, coins=hub.coins, cfg=cfg)
    pr = PR.Presets(os.path.join(d, "my_presets.json"))
    return {"cfg": cfg, "pg": pg, "hof": pg.hof, "hub": hub, "coins": hub.coins, "friends": fr, "debrief": deb, "presets": pr}


def reset_process_state():
    """同一进程里反复"启动"时，把产品代码的进程级状态恢复成新进程的样子（真 App 每次启动都是新进程）：
    海克斯表 / 客户端版本 / ach_expand3 的缓存。不清的话上一份存档读到的表会漏到下一份。"""
    from seamstress import augments as AUG
    if hasattr(AUG, "set_table"):
        AUG.set_table({})
    if hasattr(AUG, "_client_version"):
        AUG._client_version = ""
    from seamstress import ach_expand3 as X3
    if hasattr(X3, "_memo"):
        X3._memo.update(key=None, raw=None, val=None)


def _feed_table(d, hub, rows):
    from seamstress import app as A
    from seamstress import augments as AUG

    class FakeLcu:
        def get(self, path):
            if path == AUG.TABLE_PATH:
                return rows
            if path.endswith("game-version"):
                return "16.24.846.9498"
            raise RuntimeError(path)
    A.wire_augments(FakeLcu(), d, False, on_table=hub.meta_now)


def aug_rows(ids):
    """假 cherry-augments.json：id → 稀有度轮流 银 / 金 / 棱彩。"""
    rar = ("kSilver", "kGold", "kPrismatic")
    return [{"id": a, "nameTRA": f"Aug{a}", "rarity": rar[a % 3],
             "augmentLargeIconPath": f"/lol-game-data/assets/aug/{a}.png"} for a in ids]


AUG_IDS = list(range(1001, 1181))


def snapshot(d: str) -> dict:
    out = {}
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                out[n] = f.read()
    return out


def me_of(hofdata: dict) -> dict:
    for st in (hofdata.get("players") or {}).values():
        if isinstance(st, dict) and st.get("me"):
            return st
    return {}


def facts_from_dir(d: str) -> dict:
    """从磁盘上的存档里取要核对的事实（用 json 直接读，不经过产品代码）。"""
    f = {}
    try:
        with open(os.path.join(d, "hall_of_fame.json"), encoding="utf-8") as fh:
            h = json.load(fh)
        me = me_of(h)
        f["ach"] = sorted((me.get("ach") or {}).keys())
        f["ach_rec"] = me.get("ach") or {}
        f["games"] = int((me.get("counters") or {}).get("games", 0) or 0)
        f["hidden"] = sorted((h.get("hidden") or {}).keys())
        f["party"] = sorted((h.get("party") or {}).keys())
        f["titles"] = h.get("titles") or {}
        f["kx"] = me.get("kx")
    except Exception as e:
        f["hof_err"] = repr(e)
    try:
        with open(os.path.join(d, "coins.json"), encoding="utf-8") as fh:
            c = json.load(fh)
        f["balance"] = c.get("balance")
        f["log"] = c.get("log") or []
        f["owned"] = sorted((c.get("fame") or {}).get("owned") or [])
        f["equipped"] = (c.get("fame") or {}).get("equipped")
        f["loan"] = c.get("loan")
        f["gift"] = c.get("gift")
        f["legacy_done"] = c.get("legacy_done")
    except Exception as e:
        f["coins_err"] = repr(e)
    return f


def kx_totals(kx) -> dict:
    """kx（2.3.3 的 {"s": {季: {id: {n,w}}}} 或 2.4.0 的 {"v": {补丁: …}}）→ {海克斯 id: (n 总和, w 总和)}。"""
    tot = {}
    if not isinstance(kx, dict):
        return tot
    for key in ("s", "v"):
        for _sk, ids in (kx.get(key) or {}).items():
            for a, r in (ids or {}).items():
                n, w = tot.get(a, (0, 0))
                tot[a] = (n + int(r.get("n", 0)), w + int(r.get("w", 0)))
    return tot
