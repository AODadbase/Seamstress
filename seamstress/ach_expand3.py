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

import re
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
# 2.3.0 先只跑计数（PM 2026-12-19）；图标补齐后（PR 80）上线，已攒的计数当场补发。
PENDING_ROWS: list = []
PENDING_IDS: tuple = ()
BASE_ROWS = list(ROWS)
assert len(BASE_ROWS) == len({r[0] for r in BASE_ROWS}) == 6, len(BASE_ROWS)

# ---- ④c-2：每季 11 条（PM 2026-12-19 定案；seamstress-design/achv-expand/4c2-DATA.md §4）----
# George 原话：「白银海克斯选取 5 次解锁对应白银海克斯的成就，25 次二级，100 次三级，黄金、棱彩同理」
# → 每季三族（白银 / 黄金 / 棱彩海克斯各自的总选取次数 5 / 25 / 100），档位 = 海克斯稀有度；
# 加 2 条集齐类（本季 10 / 30 个海克斯到图鉴 I 级）。季表（augments.SEASONS）每加一行，目录自动多 11 条；往季的保留。
# 每个海克斯自己的图鉴（I / II / III）不进目录、不发币、不算分母：见 codex()。
LEVELS = (5, 25, 100)                       # 图鉴 / 按档累计的 I / II / III 门槛
ROMAN = ("I", "II", "III")
TIER_NAMES = {   # 稀有度 → (中文名, English, 中文档名, English 档名)
    "silver": ("银光常客", "Silver Regular", "白银", "Silver"),
    "gold": ("金光常客", "Gold Regular", "黄金", "Gold"),
    "prism": ("棱彩常客", "Prismatic Regular", "棱彩", "Prismatic"),
}
CODEX_ROWS = ((10, GLD, "海克斯小有所成", "Augment Adept"), (30, PRM, "海克斯了然于胸", "Augment Savant"))


def season_id(sk: str) -> str:
    """季 key → 成就 id 里用的样子（"k16.24" → "k16_24"）。"""
    return re.sub(r"[^a-z0-9]", "_", str(sk).lower())[:16]


def season_label(row) -> str:
    """季表一行 → 给人看的期名（起始版本，"16.24"）。"""
    return str(row[0])


def season_rows(table=None) -> list:
    out = []
    for row in (AUG.SEASONS if table is None else table) or ():
        try:
            lo, _hi, sk = row
        except (TypeError, ValueError):
            continue
        if not (isinstance(sk, str) and sk and AUG._ver(lo)):
            continue
        sid, lab = season_id(sk), season_label(row)
        for rar, (zh, en, zr, er) in TIER_NAMES.items():
            for i, need in enumerate(LEVELS):
                out.append((f"kiwi_tier_{sid}_{rar}_{i + 1}", f"kiwi_tier_{rar}@{sid}", "a_games", rar, False,
                            f"{zh} {ROMAN[i]} · {lab}", f"{en} {ROMAN[i]} · {lab}",
                            f"海克斯大乱斗 {lab} 期累计选 {need} 次{zr}海克斯",
                            f"Pick {er} augments {need} times in ARAM: Mayhem season {lab}",
                            f"kiwi_tier_{sid}_{rar}", need))
        for need, rar, zh, en in CODEX_ROWS:
            out.append((f"kiwi_codex_{sid}_{need}", f"kiwi_codex@{sid}", "a_games", rar, False,
                        f"{zh} · {lab}", f"{en} · {lab}",
                        f"海克斯大乱斗 {lab} 期有 {need} 个海克斯的图鉴到 I 级（各选 {LEVELS[0]} 次）",
                        f"Get {need} augments to codex level I (picked {LEVELS[0]} times each) in ARAM: Mayhem season {lab}",
                        f"kiwi_codex_{sid}", need))
    return out


ROWS = BASE_ROWS + season_rows()
assert len(ROWS) == len({r[0] for r in ROWS}), "④c 成就 id 重复"
IDS = tuple(r[0] for r in ROWS)

# ---- ach_standard 并进它的集合：全部 mode aram / sub mayhem；只在本机判定（不进 STATELESS）；没有 beyond ----
ARAM_COUNTERS = frozenset(r[9] for r in ROWS)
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
# ④c-2：按「补丁」（大.小 版本）分桶存，季在读的时候按 augments.SEASONS 现算。这样季表改了（补一行 / 改起点），
# 已经记下的局自动归到新的季里，对应的成就在下一次 META 时补发（已解锁的不会再发）。
# 2.3.0 / 2.3.1 的旧格式 {"s": {季 key: {...}}} 读的时候迁移：季表里的 key → 那一行的起始补丁；纯大版本号 "16" → "16.0"。
CAP = 100_000                # 单个计数上限
PATCHES_KEEP = 40            # 最多留几个补丁（约两年；最早记下的先丢）
IDS_PER_PATCH = 400          # 每个补丁最多记几个海克斯（池子约 150–200 个；超出的新 id 不记）
IDS_PER_SEASON = IDS_PER_PATCH   # 兼容旧名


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


def _clean_ids(ids) -> dict:
    clean = {}
    if not isinstance(ids, dict):
        return clean
    for k, v in ids.items():
        aid, r = _aid(k), _rec(v)
        if aid and r:
            clean[aid] = r
    if len(clean) > IDS_PER_PATCH:                          # 坏存档 / 旧上限：留选得最多的
        clean = dict(sorted(clean.items(), key=lambda kv: -kv[1]["n"])[:IDS_PER_PATCH])
    return clean


LEGACY_KEYS = {"k16.24": "16.24"}     # 2.3.0 / 2.3.1 发出去的季 key → 起始补丁（季表以后改了也照这个迁）


def _legacy_patch(sk: str) -> str:
    """旧格式的季 key → 补丁：2.3.x 的已知 key → 固定映射；季表里有这个 key → 那一行的起始版本；
    纯数字（大版本兜底）→ "N.0"；别的 → ""。"""
    if sk in LEGACY_KEYS:
        return LEGACY_KEYS[sk]
    for row in AUG.SEASONS:
        try:
            lo, _hi, key = row
        except (TypeError, ValueError):
            continue
        if key == sk:
            return AUG.patch_of(lo)
    return f"{int(sk)}.0" if sk.isdigit() and len(sk) <= 4 else ""


def _pkey(pk) -> str:
    """存档里的补丁键：规范的 "大.小"；别的 → ""。"""
    return pk if isinstance(pk, str) and len(pk) <= 9 and AUG.patch_of(pk) == pk else ""


def _merge(dst: dict, src: dict) -> None:
    for aid, r in src.items():
        o = dst.get(aid)
        dst[aid] = r if o is None else {"n": min(CAP, o["n"] + r["n"]), "w": min(CAP, o["w"] + r["w"])}


def _kx(st) -> dict:
    """存档里的 st["kx"]，坏数据丢掉：{"cur": 最近一局的补丁, "v": {补丁: {海克斯 id: {"n": 选取局数, "w": 其中胜场}}}}。"""
    a = (st or {}).get("kx")
    a = a if isinstance(a, dict) else {}
    patches: dict = {}
    raw = a.get("v") if isinstance(a.get("v"), dict) else {}
    for pk, ids in raw.items():
        pk, got = _pkey(pk), _clean_ids(ids)
        if pk and got:                                       # 空桶丢掉
            patches[pk] = got
    old = a.get("s") if isinstance(a.get("s"), dict) else {}
    cur = a.get("cur") if isinstance(a.get("cur"), str) else ""
    legacy: dict = {}
    for sk, ids in old.items():                              # 旧格式迁移：保持原来的先后，整体放在新格式前面（= 更早）
        pk = _legacy_patch(sk) if isinstance(sk, str) and 0 < len(sk) <= 16 else ""
        got = _clean_ids(ids) if pk else {}
        if not got:
            continue
        if pk in legacy:
            _merge(legacy[pk], got)
        else:
            legacy[pk] = got
        if cur == sk:
            cur = pk
    for pk, got in legacy.items():                           # 同一补丁新旧都有：合并，位置按新格式（更近）
        if pk in patches:
            _merge(got, patches[pk])
            patches[pk] = _clean_ids(got)
    patches = {**{pk: _clean_ids(g) for pk, g in legacy.items() if pk not in patches}, **patches}
    patches = dict(list(patches.items())[-PATCHES_KEEP:])
    cur = cur if cur in patches else (next(reversed(patches)) if patches else "")
    return {"cur": cur, "v": patches}


def game_version(g) -> str:
    """对局版本号：对局详情的 gameVersion；没有 → 这次连上客户端时读到的客户端版本；都没有 → ""。"""
    rep = _rep(g)
    m = getattr(rep, "match", None) if rep is not None else None
    v = ((m or {}).get("info") or {}).get("gameVersion") if isinstance(m, dict) else None
    return str(v) if v and AUG._ver(v) else AUG.client_version()


def patch_of_game(g, st=None) -> str:
    """这一局的补丁：按版本号；版本号拿不到 → 存档里最近一局的补丁；都没有 → ""（不记）。"""
    return AUG.patch_of(game_version(g)) or _kx(st)["cur"]


def season_of_game(g, st=None) -> str:
    """这一局的季 key（augments.SEASONS）；认不出 → ""。"""
    pk = patch_of_game(g, st)
    return AUG.season_of(pk) if pk else ""


def advance(st, p, g) -> dict:
    """本局记完之后 st["kx"] 的新值（纯函数，不改 st）。只记海克斯大乱斗、不是重开 / 早投、有海克斯、版本认得出的局。"""
    a = _kx(st)
    mine = augs(p)
    if not (_kiwi(g) and _real(g) and mine):
        return a
    pk = patch_of_game(g, st)
    if not pk:
        return a
    patches = a["v"]
    cur = dict(patches.pop(pk, {}))          # 重新放到最后 = 最近
    for aid in map(str, dict.fromkeys(mine)):
        r = cur.get(aid)
        if r is None:
            if len(cur) >= IDS_PER_PATCH:
                continue
            r = {"n": 0, "w": 0}
        r = {"n": min(CAP, r["n"] + 1), "w": min(CAP, r["w"] + (1 if p.win else 0))}
        cur[aid] = r
    patches[pk] = cur
    return {"cur": pk, "v": dict(list(patches.items())[-PATCHES_KEEP:])}


_memo: dict = {"key": None, "raw": None, "val": None}


def seasons(st) -> dict:
    """按季汇总：{季 key: {海克斯 id: {"n", "w"}}}，季按最近玩过的补丁排序（最近的在最后）。
    一次 META 会被每季 4 个计数项反复调：按（存档对象、季表）记住上一次的结果，存档换了（advance 返回新对象）就重算。"""
    raw = (st or {}).get("kx")
    if not isinstance(raw, dict):
        return _seasons(st)
    v = raw.get("v")
    key = (id(AUG.SEASONS), raw.get("cur"), id(raw.get("s")),
           tuple((k, len(x) if isinstance(x, dict) else -1) for k, x in v.items()) if isinstance(v, dict) else None)
    if _memo["key"] == key and _memo.get("raw") is raw:                    # 同一个存档对象（advance 每局返回新对象）
        return _memo["val"]
    val = _seasons(st)
    _memo.update(key=key, raw=raw, val=val)
    return val


def _seasons(st) -> dict:
    a = _kx(st)
    out: dict = {}
    order: dict = {}
    for i, (pk, ids) in enumerate(a["v"].items()):
        sk = AUG.season_of(pk)
        if not sk:
            continue
        _merge(out.setdefault(sk, {}), ids)
        order[sk] = i
    return {sk: out[sk] for sk in sorted(out, key=lambda k: order[k])}


def current_season(st) -> str:
    a = _kx(st)
    return AUG.season_of(a["cur"]) if a["cur"] else ""


def season_counts(st, season: str | None = None) -> dict:
    """某一季（默认最近一局所在的季）每个海克斯的 {"n", "w"}（键 = 海克斯 id 字符串）。"""
    sk = season if season is not None else current_season(st)
    return dict(seasons(st).get(sk) or {})


def _cur(st) -> dict:
    return season_counts(st)


META = {
    "kiwi_aug_collect": lambda st, ctx: len(_cur(st)),
    "kiwi_aug_loyal": lambda st, ctx: max((r["w"] for r in _cur(st).values()), default=0),
}


# ---------------------------------------------------------------- ④c-2：按档累计 / 集齐类的 META 与图鉴
def level_of(n: int) -> int:
    """选取次数 → 图鉴级别 0–3。"""
    return sum(1 for t in LEVELS if n >= t)


def tier_total(st, sk: str, rar: str) -> int:
    """某季里某个稀有度的海克斯一共选了几次（表里查不到稀有度的不算；读到表后自动补）。"""
    return sum(r["n"] for aid, r in season_counts(st, sk).items() if AUG.rarity_of(aid) == rar)


def codex_level1(st, sk: str) -> int:
    """某季有几个（表里收录的）海克斯到了图鉴 I 级。"""
    return sum(1 for aid, r in season_counts(st, sk).items() if r["n"] >= LEVELS[0] and AUG.info(aid))


def _season_meta(table=None) -> dict:
    out = {}
    for row in (AUG.SEASONS if table is None else table) or ():
        try:
            _lo, _hi, sk = row
        except (TypeError, ValueError):
            continue
        if not (isinstance(sk, str) and sk):
            continue
        sid = season_id(sk)
        for rar in TIER_NAMES:
            out[f"kiwi_tier_{sid}_{rar}"] = (lambda sk, rar: lambda st, ctx: tier_total(st, sk, rar))(sk, rar)
        out[f"kiwi_codex_{sid}"] = (lambda sk: lambda st, ctx: codex_level1(st, sk))(sk)
    return out


META.update(_season_meta())
META = {k: _guard(k, fn, 0) for k, fn in META.items()}


CODEX_PAGE = 60                  # 一页最多几条（界面懒加载）
CODEX_PAGE_MAX = 200


def codex(st, season: str | None = None, rarity: str | None = None, offset=0, limit=CODEX_PAGE) -> dict:
    """海克斯图鉴（PM 2026-12-19：只算收藏，不发币，不进成就分母，单独一页；只显示已收集数量，不显示表里的总数）。
    season 不给 = 最近一局所在的季；rarity = silver / gold / prism / None（全部）；按 级别 ↓、选取 ↓、名字 排。
    表里查不到的海克斯照常计数，只报个数（unknown），不出条目。"""
    rarity = rarity if isinstance(rarity, str) else None
    all_s = seasons(st)
    sk = season if isinstance(season, str) and season in all_s else current_season(st)
    ids = all_s.get(sk) or {}
    rows, unknown = [], 0
    counts = {r: [0, 0, 0] for r in TIER_NAMES}
    for aid, r in ids.items():
        inf = AUG.info(aid)
        if not inf:
            unknown += 1
            continue
        lv = level_of(r["n"])
        for i in range(lv):
            counts[inf["rarity"]][i] += 1
        rows.append({"id": int(aid), "name": inf["name"], "rarity": inf["rarity"], "n": r["n"], "w": r["w"], "level": lv,
                     "next": LEVELS[lv] if lv < len(LEVELS) else None, "icon": bool(inf["icon"])})
    if rarity in TIER_NAMES:
        rows = [x for x in rows if x["rarity"] == rarity]
    rows.sort(key=lambda x: (-x["level"], -x["n"], x["name"].lower(), x["id"]))
    try:
        off = max(0, int(offset or 0))
        lim = max(1, min(CODEX_PAGE_MAX, int(limit or CODEX_PAGE)))
    except (TypeError, ValueError, OverflowError):
        off, lim = 0, CODEX_PAGE
    labels = {row[2]: season_label(row) for row in AUG.SEASONS if len(row) == 3}
    return {"season": sk, "seasons": [{"key": k, "label": labels.get(k, k)} for k in reversed(list(all_s))],
            "levels": list(LEVELS), "counts": counts, "collected": sum(c[0] for c in counts.values()),
            "picked": len(rows) if rarity in TIER_NAMES else len(ids) - unknown, "unknown": unknown,
            "total": len(rows), "offset": off, "items": rows[off:off + lim]}


_past: dict = {"key": None, "val": frozenset()}


def past_ids() -> frozenset:
    """往季（不是季表最后一行的季）的按档累计 / 集齐类成就 id：没拿到的不再出现、不进分母（往季计数不会再涨）；
    拿到的照常显示。季表只有一行时为空。"""
    key = (id(AUG.SEASONS), id(ROWS))
    if _past["key"] != key:
        rows = [r for r in AUG.SEASONS if isinstance(r, tuple) and len(r) == 3 and isinstance(r[2], str) and r[2]]
        live = season_id(rows[-1][2]) if rows else ""
        val = set()
        for r in ROWS:
            m = re.match(r"^kiwi_(?:tier|codex)_([a-z0-9_]+?)_(?:silver|gold|prism|\d+)", r[0])
            fam_season = r[1].partition("@")[2]
            if m and fam_season and fam_season != live:
                val.add(r[0])
        _past.update(key=key, val=frozenset(val))
    return _past["val"]
