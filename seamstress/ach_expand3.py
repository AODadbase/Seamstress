"""主线 3 第 ④c-1 期：海克斯大乱斗的海克斯成就（seamstress-design/achv-expand/4c-PLAN.md；PM 2026-12-19 定案）。

PM 定案（覆盖 4c-PLAN）：
- 「一控一杀」删掉：本机结算和对局历史都没有 challenges，不做。
- 海克斯图鉴（每个海克斯 I / II / III）本期**只做数据层**：每季每个海克斯的选取 / 胜场记在 st["kx"]，
  没有目录条目、没有解锁、界面上什么都不露。④c-2 拿到名字和稀有度后再出条目，并按这里的计数自动补发。
  任何地方都不从 id 的千位推测稀有度。
- 「季」= augments.SEASONS 版本区间表：海克斯大乱斗每期大更新一行（George 2026-12-19）；表里没覆盖的旧版本按大版本号兜底。计数存在季 key 下。
- 本期 6 条只用海克斯 id 的成就（mode aram，sub mayhem，只在本机判定，不进云端 stateless），src "S.6"。

数据：PlayerLine.augments（postgame.parse 从结算 PLAYER_AUGMENT_1..6 读；结算里没有时 attach_match 用对局详情补）。
「撞款」「三人同款」要看全场 10 个人的海克斯；收藏 / 本命只记"我"。

计数来源和 ach_expand / ach_expand2 同一套：`COUNTERS[name](p, g)`、`SPECIAL[id](p, g, st)`（st = 本局之前）、`META[id](st, ctx)`。
本文件的状态 `st["kx"]` 由 `advance(st, p, g)` 算出（纯函数），postgame 在每局判定之后写回；重开 / 早投（_real）不记。
META 在 advance 之后算（HallOfFame._meta_pass），所以收藏 / 本命这一局就能解锁。
"""
from __future__ import annotations

from collections import Counter

from . import augments as AUG
from . import titles as T
from .ach_expand import _int, _kiwi, _real

SIL, GLD, PRM = T.SIL, T.GLD, T.PRM
SRC = "S.6"
THREE = 3                    # 「三个就够」：正好选了 3 个海克斯
TRIPLE = 4                   # 「四人同款」：全场至少这么多人选了同一个海克斯（3 人约每 3–4 局一次，太常见）

# (id, 族, 分类, 档位, 隐藏, 中文, English, 中文说明, English 说明, 计数项, 门槛)
ROWS = [
    ("kiwi_aug_collect_10", "kiwi_aug_collect", "a_games", SIL, False, "海克斯收藏 I", "Augment Collector I",
     "本期海克斯大乱斗里选过 10 种不同的海克斯", "Pick 10 different augments in ARAM: Mayhem this season",
     "kiwi_aug_collect", 10),
    ("kiwi_aug_collect_100", "kiwi_aug_collect", "a_games", GLD, False, "海克斯收藏 II", "Augment Collector II",
     "本期海克斯大乱斗里选过 100 种不同的海克斯", "Pick 100 different augments in ARAM: Mayhem this season",
     "kiwi_aug_collect", 100),
    ("kiwi_aug_same", "kiwi_aug_same", "a_games", GLD, False, "撞款", "Great Minds",
     "10 局海克斯大乱斗里你和队友选了同一个海克斯并获胜",
     "Win 10 ARAM: Mayhem games where you and a teammate picked the same augment", "kiwi_aug_same", 10),
    ("kiwi_aug_loyal", "kiwi_aug_loyal", "a_games", GLD, False, "本命海克斯", "Signature Augment",
     "本期用同一个海克斯赢 10 局海克斯大乱斗", "Win 10 ARAM: Mayhem games with the same augment this season",
     "kiwi_aug_loyal", 10),
    ("hx_kiwi_four_same", "hx_kiwi_four_same", "a_special", GLD, True, "四人同款", "Everyone Wants It",
     "一局海克斯大乱斗里全场有 4 个以上的玩家选了同一个海克斯",
     "4 or more players in one ARAM: Mayhem game pick the same augment", "hx_kiwi_four_same", 1),
    ("kiwi_three_win", "kiwi_three_win", "a_special", SIL, False, "三个就够", "Three's Enough",
     "海克斯大乱斗只选了 3 个海克斯就赢了", "Win an ARAM: Mayhem game with only 3 augments picked",
     "kiwi_three_win", 1),
]
# 2.3.0 先不进目录（PM 2026-12-19）：5 个新族还没有图标，CI 的图标检查不许放宽。判定和计数照常跑、照常存，
# 下一个 PR 补图标时把 ROWS 换成 PENDING_ROWS，已攒的计数当场补发。
PENDING_ROWS = ROWS
ROWS: list = []
PENDING_IDS = tuple(r[0] for r in PENDING_ROWS)
assert len(PENDING_IDS) == len(set(PENDING_IDS)) == 6, len(PENDING_IDS)
IDS = tuple(r[0] for r in ROWS)

# ---- ach_standard 并进它的集合：全部 mode aram / sub mayhem；只在本机判定（不进 STATELESS）；没有 beyond ----
ARAM_COUNTERS = frozenset(r[9] for r in PENDING_ROWS)
MAYHEM_COUNTERS = ARAM_COUNTERS
STATELESS: frozenset = frozenset()
BEYOND: frozenset = frozenset()


# ---------------------------------------------------------------- 判定
def augs(p) -> list:
    """一个人的海克斯 id（PlayerLine.augments；坏数据 → []）。"""
    v = getattr(p, "augments", None)
    return [a for a in v if isinstance(a, int) and not isinstance(a, bool) and a > 0] if isinstance(v, list) else []


def _rep(g):
    return getattr(g, "_rep", None) if g is not None else None


def _players(g) -> list:
    return list(getattr(g, "all", None) or [])


def _same_with_mate(p, g) -> bool:
    mine = set(augs(p))
    return bool(mine) and any(mine & set(augs(q)) for q in _players(g) if q is not p and q.team == p.team)


def _triple(g) -> bool:
    c = Counter(a for q in _players(g) for a in set(augs(q)))
    return bool(c) and max(c.values()) >= TRIPLE


COUNTERS = {
    "kiwi_aug_same": lambda p, g: int(_kiwi(g) and _real(g) and p.win and _same_with_mate(p, g)),
}

SPECIAL = {
    "hx_kiwi_four_same": lambda p, g, st: _kiwi(g) and _real(g) and _triple(g),
    "kiwi_three_win": lambda p, g, st: _kiwi(g) and _real(g) and p.win and len(augs(p)) == THREE,
}


def _guard(name, fn, empty):
    def run(*a):
        try:
            return fn(*a)
        except Exception:
            import logging
            logging.getLogger(__name__).debug("④c 成就判定 %s 出错", name, exc_info=True)
            return empty
    run.__name__ = f"kx_{name}"
    return run


COUNTERS = {k: _guard(k, fn, 0) for k, fn in COUNTERS.items()}
SPECIAL = {k: _guard(k, fn, False) for k, fn in SPECIAL.items()}


# ---------------------------------------------------------------- 状态 st["kx"]
CAP = 100_000                # 单个计数上限
SEASONS_KEEP = 3             # 最多留几季（最早记下的先丢）
IDS_PER_SEASON = 400         # 每季最多记几个海克斯（池子约 150–200 个；超出的新 id 不记）


def _aid(k) -> str:
    """存档里的海克斯 id 键：正整数的十进制字符串（JSON 的键本来就是字符串）。"""
    a = AUG._id(k)
    return str(a) if a else ""


def _rec(v) -> dict | None:
    if not isinstance(v, dict):
        return None
    n, w = min(CAP, _int(v.get("n"))), min(CAP, _int(v.get("w")))
    if n <= 0:
        return None
    return {"n": n, "w": min(w, n)}


def _kx(st) -> dict:
    """存档里的 st["kx"]，坏数据丢掉：{"cur": 最近一局的季, "s": {季: {海克斯 id: {"n": 选取局数, "w": 其中胜场}}}}。"""
    a = (st or {}).get("kx")
    a = a if isinstance(a, dict) else {}
    seasons = {}
    raw = a.get("s") if isinstance(a.get("s"), dict) else {}
    for sk, ids in raw.items():
        if not (isinstance(sk, str) and 0 < len(sk) <= 16) or not isinstance(ids, dict):
            continue
        clean = {}
        for k, v in ids.items():
            aid, r = _aid(k), _rec(v)
            if aid and r:
                clean[aid] = r
        if len(clean) > IDS_PER_SEASON:                     # 坏存档 / 旧上限：留选得最多的
            clean = dict(sorted(clean.items(), key=lambda kv: -kv[1]["n"])[:IDS_PER_SEASON])
        seasons[sk] = clean
    seasons = dict(list(seasons.items())[-SEASONS_KEEP:])
    cur = a.get("cur")
    cur = cur if isinstance(cur, str) and cur in seasons else (next(reversed(seasons)) if seasons else "")
    return {"cur": cur, "s": seasons}


def game_version(g) -> str:
    """对局版本号：对局详情的 gameVersion；没有 → 这次连上客户端时读到的客户端版本；都没有 → ""。"""
    rep = _rep(g)
    m = getattr(rep, "match", None) if rep is not None else None
    v = ((m or {}).get("info") or {}).get("gameVersion") if isinstance(m, dict) else None
    return str(v) if v and AUG._ver(v) else AUG.client_version()


def season_of_game(g, st=None) -> str:
    """这一局的季 key：按版本号查 augments.SEASONS；版本号拿不到 → 存档里最近一局的季；都没有 → ""（不记）。"""
    return AUG.season_of(game_version(g)) or _kx(st)["cur"]


def advance(st, p, g) -> dict:
    """本局记完之后 st["kx"] 的新值（纯函数，不改 st）。只记海克斯大乱斗、不是重开 / 早投、有海克斯、季认得出的局。"""
    a = _kx(st)
    mine = augs(p)
    if not (_kiwi(g) and _real(g) and mine):
        return a
    sk = season_of_game(g, st)
    if not sk:
        return a
    seasons = a["s"]
    cur = dict(seasons.pop(sk, {}))          # 重新放到最后 = 最近
    for aid in map(str, dict.fromkeys(mine)):
        r = cur.get(aid)
        if r is None:
            if len(cur) >= IDS_PER_SEASON:
                continue
            r = {"n": 0, "w": 0}
        r = {"n": min(CAP, r["n"] + 1), "w": min(CAP, r["w"] + (1 if p.win else 0))}
        cur[aid] = r
    seasons[sk] = cur
    a["s"] = dict(list(seasons.items())[-SEASONS_KEEP:])
    a["cur"] = sk
    return a


def season_counts(st, season: str | None = None) -> dict:
    """④c-2 用：某一季（默认最近一季）每个海克斯的 {"n", "w"}（键 = 海克斯 id 字符串）。"""
    a = _kx(st)
    return dict(a["s"].get(season if season is not None else a["cur"]) or {})


def _cur(st) -> dict:
    return season_counts(st)


META = {
    "kiwi_aug_collect": lambda st, ctx: len(_cur(st)),
    "kiwi_aug_loyal": lambda st, ctx: max((r["w"] for r in _cur(st).values()), default=0),
}
