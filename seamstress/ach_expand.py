"""主线 3 第 ④a 期新成就（规格 seamstress-design/achv-expand/SPEC.md §5.1–§5.3、§10.5；skill seamstress-achv-skill）。

两块，全部新 id（不改任何现有 id / 门槛），src 标 "S.4"：
- 名人堂称号在等的成就（fame_catalog 里标 ★ 的条件要换成它们；条件由名人堂线程改）：
  双远古、四杀零死、一局两次四杀（隐藏）、午夜四杀（隐藏）、双冠虚空（隐藏）、单局押注净赢 1,000、
  以借翻盘 ×3（长期目标 beyond，名人堂只能放进任一组）、同步组排（组队）。
  「四杀 20 次」不新造：目录里已有 quadras_20（四杀常客，原档位黄金、显示棱彩），名人堂直接引用它。
- 大乱斗系列：普通大乱斗 14 条（族展开 19 条）、海克斯大乱斗 5 条、隐藏 3 条。合计 8 + 19 + 5 + 3 = 35 条。

范围口径（SPEC §2.1 / §4）：
- 「大乱斗」= gameMode ARAM（不含海克斯大乱斗）；「海克斯大乱斗」= gameMode KIWI（sub mayhem，只在本机判定）。
  例外：aram_games_3 是现有「打 N 局大乱斗」族（计数项 aram = postgame.ARAM_MODES，含 KIWI）的新首档，沿用该族口径。
- 连胜只数同一范围里的局：大乱斗连胜中间夹着别的模式的局不打断，也不算进去（海克斯同理）。

计数来源（和 titles 的三张表同一套签名，achgen.per_game / meta / counter_sources 接进来，只对"我"跑）：
- `COUNTERS[name](p, g) -> int`        每局累加；
- `SPECIAL[id](p, g, st) -> bool`       每局判断，st 是本局记录**之前**的状态（只读）；为真则计数项（= id）+1；
- `META[id](st, ctx) -> int`            绝对值，counters[id] = max(old, value)。
本文件自己的状态 `st["ax"]`：由 `advance(st, p, g)` 算出新值（纯函数），postgame 在每局判定**之后**写回（同 ach_hidden.advance）。

mode / sub / stateless / beyond 由 ach_standard 统一套用：这里的 ARAM_COUNTERS / MAYHEM_COUNTERS / RIFT_COUNTERS /
STATELESS / BEYOND 由 ach_standard 并进它的同名集合。海克斯大乱斗的条目不标 stateless（只在本机判定，不进云端「本局达成」）。
"""
from __future__ import annotations

from . import titles as T

SIL, GLD, PRM = T.SIL, T.GLD, T.PRM
SRC = "S.4"
MARK = 32                    # 召唤师技能 id：标记（雪球）

# (id, 族, 分类, 档位, 隐藏, 中文, English, 中文说明, English 说明, 计数项, 门槛)
ROWS = [
    # ---- 名人堂在等的（SPEC §10.5）----
    ("sp_double_elder", "sp_double_elder", "a_special", GLD, False, "双远古", "Two Elders",
     "峡谷里我方一局拿下两条远古龙，两条你都参与了击杀（最后一击或助攻）",
     "Your team takes two Elder Dragons in one Rift game and you take part in both (last hit or assist)",
     "sp_double_elder", 1),
    ("sp_quadra_deathless", "sp_quadra_deathless", "a_special", PRM, False, "四杀零死", "Clean Quadra",
     "一局拿到四杀或五杀，且 0 死", "A quadra kill or better with no deaths", "sp_quadra_deathless", 1),
    ("hx_double_quadra", "hx_double_quadra", "a_special", PRM, True, "四杀双响", "Quadra Encore",
     "一局里拿到两次四杀（五杀那一次也算一次四杀）", "Two quadra kills in one game (a pentakill also counts as a quadra)",
     "hx_double_quadra", 1),
    ("hx_midnight_quadra", "hx_midnight_quadra", "a_special", PRM, True, "午夜四杀", "Midnight Quadra",
     "凌晨 0 点到 5 点结束的对局里拿到四杀或五杀", "A quadra kill or better in a game that ended between midnight and 5 AM",
     "hx_midnight_quadra", 1),
    ("hx_double_baron", "hx_double_baron", "a_special", PRM, True, "双冠虚空", "Double Baron",
     "一局亲手击杀两次大龙", "Last-hit Baron twice in one game", "hx_double_baron", 1),
    ("coin_round_1k", "coin_round_1k", "a_coin", GLD, False, "千币一局", "Thousand-Coin Game",
     "一局的押注和单挑合计净赢 1,000 以上（扣手续费后）", "Net 1,000+ from bets and duels in a single game (after fees)",
     "coin_round_1k", 1),
    ("loan_comeback_3", "loan_comeback", "a_coin", PRM, True, "以借翻盘 ×3", "Leveraged Comeback ×3",
     "3 次在借款那一局净赢不少于借款额的 5 倍", "Three times, net at least five times the loan in the game you borrowed for",
     "loan_comeback", 3),
    ("fr_sync_20", "fr_sync", "a_friend", GLD, False, "同步组排", "Synced Squad",
     "20 局组排里至少 3 名组排成员（含你）装了 Seamstress", "20 party games with at least 3 party members (you included) running Seamstress",
     "fr_sync", 20),
    # ---- 大乱斗 §5.1 ----
    ("aram_first_win", "aram_wins", "a_games", SIL, False, "深渊初胜", "First ARAM Win",
     "赢 1 局大乱斗", "Win an ARAM game", "aram_wins", 1),
    ("aram_games_3", "aram", "a_games", SIL, False, "桥上常客", "On the Bridge",
     "打 3 局大乱斗", "Play 3 ARAM games", "aram", 3),
    ("aram_kills_20", "aram_kills_20", "a_kill", SIL, False, "桥头屠夫", "Bridge Butcher",
     "一局大乱斗击杀 20 以上", "20+ kills in an ARAM game", "aram_kills20", 1),
    ("aram_kills_20_10", "aram_kills_20", "a_kill", GLD, False, "桥头屠夫 ×10", "Bridge Butcher ×10",
     "10 局大乱斗击杀 20 以上", "20+ kills in 10 ARAM games", "aram_kills20", 10),
    ("aram_ka_40", "aram_ka_40", "a_special", GLD, False, "混战之王", "King of the Brawl",
     "一局大乱斗击杀 + 助攻 40 以上", "40+ kills and assists in an ARAM game", "aram_ka_40", 1),
    ("aram_deathless_w", "aram_deathless_w", "a_special", GLD, False, "桥上无伤", "Spotless Bridge",
     "大乱斗 0 死并获胜", "Win an ARAM game with no deaths", "aram_deathless_w", 1),
    ("aram_heal_20k", "aram_heal_20k", "a_fight", GLD, False, "深渊回春", "Bridge Healer",
     "10 局大乱斗给队友治疗和护盾 20,000 以上", "20,000+ healing and shielding on allies in 10 ARAM games",
     "aram_heal20k", 10),
    ("aram_tank_top", "aram_tank_top", "a_fight", GLD, False, "断桥之盾", "Bridge Wall",
     "10 局大乱斗承伤全场第一并获胜", "Win 10 ARAM games while taking the most damage in the game",
     "aram_tank_top", 10),
    ("aram_mvp_1", "aram_mvp", "a_games", SIL, False, "深渊之星", "Abyss Star",
     "当 1 次大乱斗队内 MVP", "Be team MVP in an ARAM game", "aram_mvp", 1),
    ("aram_mvp_10", "aram_mvp", "a_games", GLD, False, "深渊之星 ×10", "Abyss Star ×10",
     "当 10 次大乱斗队内 MVP", "Be team MVP in 10 ARAM games", "aram_mvp", 10),
    ("aram_mvp_100", "aram_mvp", "a_games", PRM, False, "深渊之星 ×100", "Abyss Star ×100",
     "当 100 次大乱斗队内 MVP", "Be team MVP in 100 ARAM games", "aram_mvp", 100),
    ("aram_champs_20", "aram_champs", "a_games", SIL, False, "随机应变 I", "Roll With It I",
     "大乱斗用过 20 个不同的英雄", "Play 20 different champions in ARAM", "aram_champs", 20),
    ("aram_champs_60", "aram_champs", "a_games", GLD, False, "随机应变 II", "Roll With It II",
     "大乱斗用过 60 个不同的英雄", "Play 60 different champions in ARAM", "aram_champs", 60),
    ("aram_champs_120", "aram_champs", "a_games", PRM, False, "随机应变 III", "Roll With It III",
     "大乱斗用过 120 个不同的英雄", "Play 120 different champions in ARAM", "aram_champs", 120),
    ("aram_roles", "aram_roles", "a_games", GLD, False, "全职深渊", "Every Class",
     "大乱斗里战士、坦克、法师、刺客、射手、辅助六类英雄各赢 1 局（按英雄的主类型）",
     "Win an ARAM game with each class: fighter, tank, mage, assassin, marksman and support (by main class)",
     "aram_roles", 1),
    ("aram_eight_90", "aram_eight_90", "a_special", GLD, False, "八面玲珑", "Many Talents",
     "一局大乱斗八维里至少 4 项评分 14.7 以上", "Rated 14.7+ in at least 4 of the 8 stats in an ARAM game",
     "aram_eight_90", 1),
    ("aram_quick", "aram_quick", "a_special", GLD, False, "一桥到底", "Quick Crossing",
     "12 分钟内赢下一局大乱斗", "Win an ARAM game in under 12 minutes", "aram_quick", 1),
    ("aram_penta", "aram_penta", "a_special", PRM, False, "深渊五杀", "Abyss Penta",
     "大乱斗拿到五杀", "Get a pentakill in ARAM", "aram_penta", 1),
    ("aram_streak_5", "aram_streak_5", "a_special", GLD, False, "桥上连胜", "Bridge Streak",
     "大乱斗连胜 5 局（只数大乱斗的局）", "Win 5 ARAM games in a row (only ARAM games count)", "aram_streak_5", 1),
    # ---- 海克斯大乱斗 §5.2（只在本机判定）----
    ("kiwi_first_win", "kiwi_wins", "a_games", SIL, False, "海克斯初胜", "First Mayhem Win",
     "赢 1 局海克斯大乱斗", "Win an ARAM: Mayhem game", "kiwi_wins", 1),
    ("kiwi_mvp_10", "kiwi_mvp", "a_games", GLD, False, "海克斯之星", "Mayhem Star",
     "当 10 次海克斯大乱斗队内 MVP", "Be team MVP in 10 ARAM: Mayhem games", "kiwi_mvp", 10),
    ("kiwi_streak_3", "kiwi_streak_3", "a_special", SIL, False, "连锁反应", "Chain Reaction",
     "海克斯大乱斗连胜 3 局（只数海克斯大乱斗的局）", "Win 3 ARAM: Mayhem games in a row (only Mayhem games count)",
     "kiwi_streak_3", 1),
    ("kiwi_dmg_80k", "kiwi_dmg_80k", "a_special", GLD, False, "符文过载", "Overloaded",
     "一局海克斯大乱斗对英雄伤害 80,000 以上", "80,000+ champion damage in an ARAM: Mayhem game", "kiwi_dmg_80k", 1),
    ("kiwi_penta", "kiwi_penta", "a_special", PRM, False, "海克斯五杀", "Mayhem Penta",
     "海克斯大乱斗拿到五杀", "Get a pentakill in ARAM: Mayhem", "kiwi_penta", 1),
    # ---- 大乱斗隐藏 §5.3 ----
    ("hx_aram_pacifist", "hx_aram_pacifist", "a_special", GLD, True, "桥上和平", "Peace on the Bridge",
     "大乱斗获胜，自己 0 击杀、助攻 30 以上", "Win an ARAM game with zero kills and 30+ assists", "hx_aram_pacifist", 1),
    ("hx_aram_cold", "hx_aram_cold", "a_special", PRM, True, "冷桥", "Cold Bridge",
     "15 分钟以上的大乱斗，全场人头加起来不到 30", "An ARAM game of 15+ minutes with fewer than 30 kills in total",
     "hx_aram_cold", 1),
    ("hx_aram_snowstorm", "hx_aram_snowstorm", "a_special", GLD, True, "雪满桥头", "Snowstorm",
     "一局大乱斗用「标记」召唤师技能 25 次以上", "Use the Mark summoner spell 25+ times in an ARAM game",
     "hx_aram_snowstorm", 1),
]
IDS = tuple(r[0] for r in ROWS)
assert len(IDS) == len(set(IDS)) == 35, len(IDS)

# ---- ach_standard 并进它的同名集合（mode / sub / stateless / beyond）----
ARAM_COUNTERS = frozenset({
    "aram_wins", "aram_kills20", "aram_ka_40", "aram_deathless_w", "aram_heal20k", "aram_tank_top", "aram_mvp",
    "aram_champs", "aram_roles", "aram_eight_90", "aram_quick", "aram_penta", "aram_streak_5",
    "hx_aram_pacifist", "hx_aram_cold", "hx_aram_snowstorm",
    "kiwi_wins", "kiwi_mvp", "kiwi_streak_3", "kiwi_dmg_80k", "kiwi_penta"})
MAYHEM_COUNTERS = frozenset({"kiwi_wins", "kiwi_mvp", "kiwi_streak_3", "kiwi_dmg_80k", "kiwi_penta"})
RIFT_COUNTERS = frozenset({"sp_double_elder", "hx_double_baron"})
# 只靠这一局就能判定的（云端 1.5 步「本局达成」）。双远古要 Live Client 事件里的助攻者（同 hx_elder_heist 的口径）
STATELESS = frozenset({
    "sp_double_elder", "sp_quadra_deathless", "hx_double_quadra", "hx_midnight_quadra", "hx_double_baron",
    "aram_ka_40", "aram_deathless_w", "aram_eight_90", "aram_quick", "aram_penta",
    "hx_aram_pacifist", "hx_aram_cold", "hx_aram_snowstorm"})
# 长期目标：以借翻盘本身约 1/2,000 局，3 次约 6,000 局（SPEC §10.4）。名人堂只能放进任一组 any(...)
BEYOND = frozenset({"loan_comeback_3"})


# ---------------------------------------------------------------- 判定
def _aram(g) -> bool:
    """普通大乱斗（不含海克斯大乱斗）。"""
    return g is not None and g.mode == "ARAM"


def _kiwi(g) -> bool:
    """海克斯大乱斗（gameMode KIWI，和 titles.COUNTERS_V2["kiwi"] 同一口径）。"""
    return g is not None and g.mode == "KIWI"


def _quadra_plus(p) -> bool:
    return p.quadras >= 1 or p.pentas >= 1


def mark_casts(p) -> int:
    """「标记」（雪球，id 32）那一格的 SUMMON_SPELL{1,2}_CAST；没带或不知道在哪一格 → 0。"""
    sp = list(getattr(p, "spells", None) or [])
    for i in (1, 2):
        if len(sp) >= i and isinstance(sp[i - 1], (int, float)) and int(sp[i - 1]) == MARK:
            return int(T.s0(p, f"SUMMON_SPELL{i}_CAST", f"summoner{i}Casts"))
    return 0


def _high_dims(p, floor: float = 90) -> int:
    """八维（内部 0–100）里不低于 floor 的项数；90 = 显示量纲 14.7（score8.disp）。没评分的局全是 0。"""
    return sum(1 for v in (getattr(p, "six", None) or {}).values()
               if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= floor)


def _installed_in_party(p, g) -> int:
    """组排成员（含我）里装了 Seamstress 的人数（同 titles.installed：看本局房间 peers，我自己算装了）。"""
    if not T.party_size(p, g):
        return 0
    return sum(1 for q in T._party(g) if T.installed(q, g))


def _int(v) -> int:
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _keys(v) -> list:
    """存档里的英雄列表：只留 int（cid）和 str（名字），坏数据不让整局计数出错。"""
    return [x for x in v if isinstance(x, (int, str)) and not isinstance(x, bool)] if isinstance(v, list) else []


def _ax(st) -> dict:
    a = (st or {}).get("ax")
    a = a if isinstance(a, dict) else {}
    return {"aram_w": _int(a.get("aram_w")), "kiwi_w": _int(a.get("kiwi_w")),
            "aram_cids": _keys(a.get("aram_cids")), "aram_win_cids": _keys(a.get("aram_win_cids"))}


def _real(g) -> bool:
    """不是重开 / 早投（对面重开时我方也会记成胜利）。"""
    if g is None:
        return True
    from .ach_hidden import _early_surrender
    return not _early_surrender(g)


def _champ_key(p):
    cid = int(p.champion_id or 0)
    return cid if cid > 0 else str(p.champion or "")


COUNTERS = {
    "aram_wins": lambda p, g: int(_aram(g) and _real(g) and p.win),
    "aram_kills20": lambda p, g: int(_aram(g) and p.kills >= 20),
    "aram_heal20k": lambda p, g: int(_aram(g) and p.heal_team >= 20_000),
    "aram_tank_top": lambda p, g: int(_aram(g) and p.win and T.is_top(p, g.all, "taken")),
    "aram_mvp": lambda p, g: int(_aram(g) and bool(p.mvp)),
    "kiwi_wins": lambda p, g: int(_kiwi(g) and _real(g) and p.win),
    "kiwi_mvp": lambda p, g: int(_kiwi(g) and bool(p.mvp)),
    "fr_sync": lambda p, g: int(_installed_in_party(p, g) >= 3),
}

SPECIAL = {
    # 双远古：postgame 在 DragonKill（DragonType elder）事件里给击杀者和每个助攻者 tl["elder_takes"] +1；
    # 助攻者和击杀者同队，所以「参与了两条」就是「我方拿了两条且两条都参与」。只有 Live Client 事件时才有。
    "sp_double_elder": lambda p, g, st: g is not None and g.rift and int(p.tl.get("elder_takes", 0) or 0) >= 2,
    "sp_quadra_deathless": lambda p, g, st: _quadra_plus(p) and p.deaths == 0,
    # 假设：Riot 的 QUADRA_KILLS 在一次五杀里也记一次四杀（多杀播报每一级都记一次），所以「四杀 + 五杀」同局 = quadras ≥ 2；
    # 如果实际五杀不记四杀，这样的局只少算、不会误发
    "hx_double_quadra": lambda p, g, st: p.quadras >= 2,
    "hx_midnight_quadra": lambda p, g, st: _quadra_plus(p) and T._local(g).tm_hour < 5,      # 同 sp_midnight_penta：按结束时间
    "hx_double_baron": lambda p, g, st: int(p.tl.get("barons", 0) or 0) >= 2,
    "aram_ka_40": lambda p, g, st: _aram(g) and p.kills + p.assists >= 40,
    "aram_deathless_w": lambda p, g, st: _aram(g) and _real(g) and p.win and p.deaths == 0,
    "aram_eight_90": lambda p, g, st: _aram(g) and _high_dims(p) >= 4,
    "aram_quick": lambda p, g, st: _aram(g) and _real(g) and p.win and 0 < float(g.length or 0) < 720,
    "aram_penta": lambda p, g, st: _aram(g) and p.pentas >= 1,
    "aram_streak_5": lambda p, g, st: _aram(g) and _real(g) and p.win and _ax(st)["aram_w"] + 1 >= 5,
    "kiwi_streak_3": lambda p, g, st: _kiwi(g) and _real(g) and p.win and _ax(st)["kiwi_w"] + 1 >= 3,
    "kiwi_dmg_80k": lambda p, g, st: _kiwi(g) and p.damage >= 80_000,
    "kiwi_penta": lambda p, g, st: _kiwi(g) and p.pentas >= 1,
    "hx_aram_pacifist": lambda p, g, st: _aram(g) and p.win and p.kills == 0 and p.assists >= 30,
    # 冷桥：要全场 10 人都在（少了人就数不准），15 分钟以上（排除重开 / 早投）
    "hx_aram_cold": lambda p, g, st: (_aram(g) and len(g.all) >= 10 and float(g.length or 0) >= 900
                                      and sum(q.kills for q in g.all) < 30),
    "hx_aram_snowstorm": lambda p, g, st: _aram(g) and mark_casts(p) >= 25,
}

CLASS_TAGS = ("Fighter", "Tank", "Mage", "Assassin", "Marksman", "Support")    # champ_classes.json 的六类


def _classes() -> dict:
    from .adjust import classes
    return classes()


def _aram_roles(st, ctx) -> int:
    """大乱斗赢过的英雄按主类型（champ_classes.json 第一个标签，随软件发布）覆盖了全部六类。表里没有的英雄不算。"""
    cl = _classes()
    won = {cl.get(c, ("", ""))[1] for c in _ax(st)["aram_win_cids"] if isinstance(c, int)}
    return int(set(CLASS_TAGS) <= won)


META = {
    "aram_champs": lambda st, ctx: len({c for c in _ax(st)["aram_cids"] if isinstance(c, int)}),
    "aram_roles": _aram_roles,
    "coin_round_1k": lambda st, ctx: T._coin(ctx, "round_1k"),     # coins.Coins：一局押注 + 单挑净赢 ≥ 1,000 的局数
}


# ---------------------------------------------------------------- 状态（postgame 接线）
AX_CIDS_MAX = 400


def advance(st, p, g) -> dict:
    """本局记完之后 st["ax"] 的新值（纯函数，不改 st）。
    {"aram_w": 大乱斗当前连胜, "kiwi_w": 海克斯大乱斗当前连胜, "aram_cids": 大乱斗用过的英雄, "aram_win_cids": 大乱斗赢过的英雄}
    英雄按 cid（没有 cid 时按名字）；连胜只在本模式的局里更新。"""
    ax = _ax(st)
    if not _real(g):                 # 重开 / 早投：连胜不延续也不清零，英雄不记
        return ax
    if _aram(g):
        ax["aram_w"] = ax["aram_w"] + 1 if p.win else 0
        k = _champ_key(p)
        if k and k not in ax["aram_cids"]:
            ax["aram_cids"] = (ax["aram_cids"] + [k])[-AX_CIDS_MAX:]
        if k and p.win and k not in ax["aram_win_cids"]:
            ax["aram_win_cids"] = (ax["aram_win_cids"] + [k])[-AX_CIDS_MAX:]
    elif _kiwi(g):
        ax["kiwi_w"] = ax["kiwi_w"] + 1 if p.win else 0
    return ax
