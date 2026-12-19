"""针织成就目录生成器（B.11–B.14；v3 数据驱动）与 B.0.9 可见性规则。

完整目录 = 2.0.1 的 149 个（titles.ACHIEVEMENTS，其中 8 个 per_champ 按英雄展开）
         + titles.ACH_V2（B.1 / B.2 / B.3 / B.4 / B.5 / B.7 / B.8 / B.9 / B.10）
         + 本文件生成：B.12 个人补充、B.13 组队、B.14 英雄
         + ach_hidden（B.12.4 的 65 个 hx_*、B.13.7 的 19 个 tx_*；判定在 ach_hidden.SPECIAL / META，P4b）
         + 主线 3：新手首档（ach_standard.FIRST_TIERS，src S.1）、④a 新成就（ach_expand，src S.4）、
           ④b 排位 / 战报数据 / 惨剧（ach_expand2，src S.5）、④c-1 海克斯大乱斗的海克斯成就（ach_expand3，src S.6）。
英雄数 N 运行时来自 champs.Catalog；`counts(n)` 用 n 个合成英雄算 B.11 计数表。

每个条目是 dict：id family kind cat rarity hidden zh en dzh den counter need cid scope tier tiers glyph src（+ also）。
- family 是显式字段（B.0.5：任何代码都不从 id 字符串推族 / 图标）；glyph = 图标查找键（默认 = family；
  B.13.1 / B.13.2 用对应组排称号的字形；B.14 由 UI 叠英雄头像补丁）。
- scope = "champ" 表示 counter 是 players[me].champ_c[cid] 里的 15 个按英雄计数之一（champs.CHAMP_COUNTERS）。

import 时做跨命名空间 id 唯一性断言（B.0.5 v4 / review-1 B5）：成就 ∪ TITLES ∪ HIDDEN ∪ PARTY ∪ RESERVED，
重复即 `RuntimeError("id collision: …")`；名人堂 `hf_*` 由 P5 的 fame_catalog 通过 `check_unique(extra=…)` 接入，
这里先保证没有成就 id 用 `hf_` 前缀。
"""
from __future__ import annotations

import math

from . import ach_expand as X
from . import ach_expand2 as X2
from . import ach_expand3 as X3
from . import ach_hidden as H
from . import ach_standard as S
from . import champs as C
from . import titles as T
from .titles import RESERVED          # noqa: F401  re-export（P1 偏离 1：titles.RESERVED 是唯一一份，这里不再抄）

SIL, GLD, PRM = T.SIL, T.GLD, T.PRM
TIERS = (SIL, GLD, PRM)
TEAM_CATS = ("a_friend", "a_party")
CHAMP_CAT = "a_champ"
HX_CAT = "a_special"                  # hx_* 归"名场面"（B.12.4 没写分类）
TX_CAT = "a_party"


def kind_of(cat: str) -> str:
    """B.0.11：a_friend / a_party → team；a_champ → champion；其余 personal。"""
    return "team" if cat in TEAM_CATS else "champion" if cat == CHAMP_CAT else "personal"


def _e(aid, family, cat, rarity, zh, en, dzh, den, counter, need, *, hidden=False, cid=0, scope="", glyph=None,
       src="", also=None) -> dict:
    d = {"id": aid, "family": family, "kind": kind_of(cat), "cat": cat, "rarity": rarity, "hidden": bool(hidden),
         "zh": zh, "en": en, "dzh": dzh, "den": den, "counter": counter, "need": int(need), "cid": int(cid),
         "scope": scope, "glyph": glyph or family, "src": src}
    if also:
        d["also"] = also
    return d


# =====================================================================================================
# B.12 个人补充（116 = 36 + 9 + 6 + 65）
# =====================================================================================================
def _b12() -> list:
    out = []
    # B.12.1 称号族 200 / 500 档（18 × 2）
    for t in T.TITLES:
        fam = T.title_family(t[0])
        cat, _i, counter, zd, ed = T.FAMILY_META[fam]
        for need, zt, et, rar in ((200, "{t} ×200", "{t} ×200", GLD), (500, "{t} ×500", "{t} ×500", PRM)):
            out.append(_e(T.tier_id(fam, need), fam, cat, rar, zt.format(t=t[2]), et.format(t=t[3]),
                          zd.format(n=f"{need:,}"), T.en_count(ed, need), counter, need, src="B.12.1"))
    # B.12.2 闪现 + Q/W/E 释放（9）
    for base, counter, tiers, zd, ed in (
        ("flash", "flash_casts", [(100, "闪现入门", "Flash Initiate", SIL), (1000, "闪现大师", "Flash Master", GLD),
                                  (5000, "闪现至尊", "Flash Supreme", PRM)], "累计用闪现 {n} 次", "Flash {n} times in total"),
        ("qcast", "qcast", [(20_000, "起手式", "Opening Move", GLD), (100_000, "十万起手", "A Hundred Thousand Openers", PRM)],
         "累计释放 Q 技能 {n} 次", "Cast Q {n} times in total"),
        ("wcast", "wcast", [(20_000, "第二式", "Second Form", GLD), (100_000, "十万二式", "A Hundred Thousand Seconds", PRM)],
         "累计释放 W 技能 {n} 次", "Cast W {n} times in total"),
        ("ecast", "ecast", [(20_000, "第三式", "Third Form", GLD), (100_000, "十万三式", "A Hundred Thousand Thirds", PRM)],
         "累计释放 E 技能 {n} 次", "Cast E {n} times in total"),
    ):
        for need, zh, en, rar in tiers:
            out.append(_e(T.tier_id(base, need), base, "a_fight", rar, zh, en, zd.format(n=f"{need:,}"),
                          T.en_count(ed, need), counter, need, src="B.12.2"))
    # B.12.3 贷款（6，3 个隐藏）
    for aid, fam, rar, hid, zh, en, counter, need, dz, de in (
        ("loan_1", "loan", SIL, False, "第一张欠条", "First IOU", "loan_count", 1, "借过 1 次 SS币", "Borrow coins once"),
        ("loan_clean_1", "loan_clean", SIL, False, "当场还清", "Paid on the Spot", "loan_clean", 1,
         "借款当局就赢回，只付 1 枚手续费", "Win a loan back in the same game and pay only the 1-coin fee"),
        ("loan_clean_10", "loan_clean", GLD, False, "借力打力", "Borrowed Luck", "loan_clean", 10,
         "10 次借款当局就赢回", "Win a loan back in the same game 10 times"),
        ("loan_max", "loan_max", SIL, True, "满额借款", "Maxed Out", "loan_max", 1, "一次借到额度上限", "Borrow up to your full limit"),
        ("loan_capped", "loan_capped", GLD, True, "利息封顶", "Interest Capped", "loan_capped", 1,
         "某笔欠款的利息涨到封顶", "Let a debt's interest reach its cap"),
        ("loan_comeback", "loan_comeback", PRM, True, "以借翻盘", "Leveraged Comeback", "loan_comeback", 1,
         "借款那一局净赢不少于借款额的 5 倍", "Net at least five times the loan in the game you borrowed for"),
    ):
        out.append(_e(aid, fam, "a_coin", rar, zh, en, dz, de, counter, need, hidden=hid, src="B.12.3"))
    # B.12.4 手写隐藏 hx_*（65，判定在 ach_hidden）
    for aid, rar, zh, en, dz, de in H.HX:
        out.append(_e(aid, aid, HX_CAT, rar, zh, en, dz, de, aid, 1, hidden=True, src="B.12.4"))
    return out


# =====================================================================================================
# B.13 组队（1167 = 29 + 492 + 343 + 32 + 120 + 60 + 72 + 19）
# =====================================================================================================
PTX_TIERS = {SIL: ((10, SIL), (50, SIL), (200, GLD), (500, GLD)),
             GLD: ((5, SIL), (20, GLD), (60, GLD), (150, PRM)),
             PRM: ((3, GLD), (10, GLD), (25, PRM), (60, PRM))}

SIZES = {"duo": 2, "trio": 3, "five": 5}
SIZE_NAMES = {"duo": ("双排", "Duo"), "trio": ("三排", "Trio"), "five": ("五排", "Five-Stack")}
# B.13.2 排除表（条件本身锁死人数、或该人数下不可能）
PTS_EXCLUDE = {
    "duo": ("triple_party", "triple_threat", "level_sync", "no_tower_win", "weekend_warriors",
            "duo_win", "trio_win", "quad_win", "five_stack", "five_stack_loss"),
    "trio": ("duo_win", "trio_win", "quad_win", "five_stack", "five_stack_loss", "arena_duo"),
    "five": ("duo_win", "trio_win", "quad_win", "five_stack", "five_stack_loss", "arena_duo",
             "carried_by_random", "kill_monopoly", "carry_randoms", "passengers"),
}
ROMAN = ("I", "II", "III", "IV", "V")

# B.13.4：base, 人数 / 条件说明, 5 档门槛, 中文名根, English root, 中文说明模板, English 说明模板
PG = [
    ("pg_duo", (10, 50, 200, 500, 1500), "双排", "Duo", "双排打满 {n} 局", "Play {n} duo games"),
    ("pg_trio", (10, 50, 200, 500, 1500), "三排", "Trio", "三排打满 {n} 局", "Play {n} trio games"),
    ("pg_quad", (10, 50, 150, 400, 1000), "四排", "Quad", "四排打满 {n} 局", "Play {n} four-stack games"),
    ("pg_five", (5, 25, 100, 300, 1000), "五排", "Five-Stack", "五排打满 {n} 局", "Play {n} five-stack games"),
    ("pg_duo_w", (5, 25, 100, 300, 800), "双排胜", "Duo Wins", "双排赢 {n} 局", "Win {n} duo games"),
    ("pg_trio_w", (5, 25, 100, 300, 800), "三排胜", "Trio Wins", "三排赢 {n} 局", "Win {n} trio games"),
    ("pg_five_w", (3, 15, 50, 150, 500), "五排胜", "Five-Stack Wins", "五排赢 {n} 局", "Win {n} five-stack games"),
    ("pg_kills", (500, 2500, 10_000, 50_000, 200_000), "合力击杀", "Squad Kills",
     "组排局里组排成员合计击杀 {n}", "{n} kills by your party in party games"),
    ("pg_assists", (1000, 5000, 20_000, 100_000, 400_000), "合力助攻", "Squad Assists",
     "组排局里组排成员合计助攻 {n}", "{n} assists by your party in party games"),
    ("pg_dmg", (1_000_000, 10_000_000, 50_000_000, 200_000_000, 1_000_000_000), "合力输出", "Squad Damage",
     "组排局里组排成员合计对英雄伤害 {n}", "{n} champion damage by your party in party games"),
    ("pg_heal", (100_000, 1_000_000, 5_000_000, 20_000_000, 100_000_000), "合力治疗", "Squad Healing",
     "组排局里组排成员合计给队友治疗和护盾 {n}", "{n} healing and shielding on allies by your party"),
    ("pg_pentas", (1, 3, 10, 25, 60), "组排五杀", "Squad Pentas", "组排局里组排成员合计五杀 {n} 次", "{n} pentakills by your party"),
    ("pg_quadras", (1, 10, 30, 100, 250), "组排四杀", "Squad Quadras", "组排局里组排成员合计四杀 {n} 次", "{n} quadra kills by your party"),
    ("pg_aces", (10, 50, 200, 600, 1500), "组排团灭", "Squad Aces", "组排局里我方打出 {n} 次团灭", "Your team aces the enemy {n} times in party games"),
    ("pg_fb", (5, 25, 100, 300, 800), "组排一血", "Squad First Bloods", "组排成员拿下 {n} 次一血", "Your party draws first blood {n} times"),
    ("pg_drakes", (25, 100, 400, 1200, 3000), "组排屠龙", "Squad Drakes", "组排成员合计击杀 {n} 条元素龙", "Your party last-hits {n} elemental drakes"),
    ("pg_barons", (5, 25, 100, 300, 800), "组排大龙", "Squad Barons", "组排成员合计击杀 {n} 次大龙", "Your party last-hits Baron {n} times"),
    ("pg_towers", (25, 150, 600, 2000, 5000), "组排推塔", "Squad Towers", "组排成员合计推掉 {n} 座塔", "Your party destroys {n} turrets"),
    ("pg_mvp", (10, 50, 200, 600, 1500), "组排 MVP", "Squad MVPs", "{n} 个组排局的 MVP 是组排成员", "A party member is MVP in {n} party games"),
    ("pg_days", (5, 20, 60, 150, 365), "组排日", "Party Days", "在 {n} 个不同的天打过组排局", "Play party games on {n} different days"),
    ("pg_night", (5, 25, 100, 250, 600), "夜间组排", "Night Rides", "{n} 个在 00:00 到 05:00 开局的组排局", "{n} party games started between 00:00 and 05:00"),
    ("pg_weekend", (10, 50, 200, 500, 1200), "周末组排", "Weekend Squad", "周末打 {n} 个组排局", "Play {n} party games on weekends"),
    ("pg_comebacks", (3, 15, 50, 150, 400), "组排翻盘", "Squad Comebacks", "组排局落后 5 个人头以上翻盘 {n} 次",
     "Win {n} party games after being 5+ kills behind"),
    ("pg_stomps", (3, 15, 50, 150, 400), "组排碾压", "Squad Stomps", "组排局以 20 个人头以上的优势赢 {n} 次",
     "Win {n} party games by 20+ kills"),
]
PG_RAR = (SIL, SIL, GLD, GLD, PRM)

RP_POS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
RP_ZH = {"TOP": "上", "JUNGLE": "野", "MIDDLE": "中", "BOTTOM": "下", "UTILITY": "辅"}
RP_EN = {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}
RP_PAIRS = tuple((RP_POS[i], RP_POS[j]) for i in range(5) for j in range(i + 1, 5))      # 10 个无序对

# B.13.6：模式 → (id 片段, 中文, English, 可行人数)
PM_MODES = {
    "CLASSIC": ("classic", "峡谷", "Rift", ("duo", "trio", "five")),
    "ARAM": ("aram", "大乱斗", "ARAM", ("duo", "trio", "five")),
    "KIWI": ("kiwi", "海克斯大乱斗", "ARAM: Mayhem", ("duo", "trio", "five")),
    "URF": ("urf", "无限火力", "URF", ("duo", "trio", "five")),
    "ONEFORALL": ("ofa", "克隆大作战", "One for All", ("duo", "trio", "five")),
    "NEXUSBLITZ": ("nexus", "极限闪击", "Nexus Blitz", ("duo", "trio", "five")),
    "SWIFTPLAY": ("swift", "快速匹配", "Swiftplay", ("duo", "trio", "five")),
    "CHERRY": ("arena", "斗魂竞技场", "Arena", ("duo",)),                  # 2 人一队
    "STRAWBERRY": ("swarm", "虫群", "Swarm", ("duo", "trio")),              # 最多 4 人
}
PM_ALIAS = {"ARURF": "URF"}
PM_TIERS = ((1, SIL), (10, GLD), (50, PRM))


def _pm_en(mode: str, size: str, need: int) -> str:
    """B.13.6 英文说明；need == 1 用单数（"Win an ARAM game as a duo"）。"One for All" 读作 won，用 a。"""
    if need != 1:
        return f"Win {need:,} {mode} games as a {size.lower()}"
    art = "an" if mode[0] in "AEIOU" and not mode.startswith("One") else "a"
    return f"Win {art} {mode} game as a {size.lower()}"


def _b13() -> list:
    out = []
    # B.8 好友（titles.ACH_V2 里，src B.8）由 build() 统一收进来；这里只生成 B.13.1–B.13.7
    for t in T.PARTY:                                        # B.13.1
        tid, zh, en = t[0], t[2], t[3]
        for need, rar in PTX_TIERS[T.PARTY_RARITY[tid]]:
            out.append(_e(f"ptx_{tid}_{need}", f"ptx_{tid}", "a_party", rar, f"{zh} ×{need}", f"{en} ×{need}",
                          f"组排时达成“{zh}” {need} 次", f"Earn “{en}” {need} times in party games",
                          f"ptc:{tid}", need, glyph=tid, src="B.13.1"))
    for size in SIZES:                                       # B.13.2
        sz, se = SIZE_NAMES[size]
        for t in T.PARTY:
            tid = t[0]
            if tid in PTS_EXCLUDE[size]:
                continue
            out.append(_e(f"pts_{tid}_{size}", f"pts_{tid}", "a_party", T.PARTY_RARITY[tid], f"{sz}{t[2]}",
                          f"{t[3]} ({se})", f"{sz}时达成“{t[2]}”", f"Earn “{t[3]}” in a {se.lower()} game",
                          f"pts:{tid}:{SIZES[size]}", 1, glyph=tid, src="B.13.2"))
    cats = {}
    for t in T.PARTY:
        cats.setdefault(T.PARTY_CAT[t[0]], []).append(t[0])
    for cat in ("pflow", "pkill", "pdmg", "plife", "pmode", "pfun", "pfarm", "pobj"):   # B.13.3
        n = len(cats[cat])
        zh, en = T.CATEGORY_NAMES[cat]
        for i, (pct, rar) in enumerate(((25, SIL), (50, GLD), (75, GLD), (100, PRM))):
            need = math.ceil(n * pct / 100)
            out.append(_e(f"ptc_{cat}_{pct}", f"ptc_{cat}", "a_party", rar, f"{zh}收藏 {ROMAN[i]}", f"{en} Collection {ROMAN[i]}",
                          f"达成 {need} 种不同的“{zh}”类组排称号", f"Earn {need} different {en} party titles",
                          f"ptcat_{cat}", need, src="B.13.3"))
    for base, needs, zr, er, zd, ed in PG:                    # B.13.4
        for i, (need, rar) in enumerate(zip(needs, PG_RAR)):
            out.append(_e(T.tier_id(base, need), base, "a_party", rar, f"{zr} {ROMAN[i]}", f"{er} {ROMAN[i]}",
                          zd.format(n=f"{need:,}"), T.en_count(ed, need), base, need, src="B.13.4"))
    for a, b in RP_PAIRS:                                    # B.13.5
        key = f"{a.lower()}_{b.lower()}"
        pz, pe = RP_ZH[a] + RP_ZH[b], f"{RP_EN[a]}-{RP_EN[b]}"
        for need, rar in ((10, SIL), (50, GLD), (200, GLD)):
            out.append(_e(f"rp_{key}_g{need}", f"rp_{key}_g", "a_party", rar, f"{pz}搭档 · {need} 局", f"{pe} Partners · {need} games",
                          f"和组排成员打{pz}组合 {need} 局", f"Play {need} games as a {pe} pair with a party member",
                          f"rp:{key}:g", need, src="B.13.5"))
        for need, rar in ((10, SIL), (50, GLD), (200, PRM)):
            out.append(_e(f"rp_{key}_w{need}", f"rp_{key}_w", "a_party", rar, f"{pz}连线 · {need} 胜", f"{pe} Link · {need} wins",
                          f"和组排成员打{pz}组合赢 {need} 局", f"Win {need} games as a {pe} pair with a party member",
                          f"rp:{key}:w", need, src="B.13.5"))
    for mode, (mk, mz, me, sizes) in PM_MODES.items():        # B.13.6
        for size in sizes:
            sz, se = SIZE_NAMES[size]
            for need, rar in PM_TIERS:
                out.append(_e(f"pm_{mk}_{size}_{need}", f"pm_{mk}_{size}", "a_party", rar, f"{mz}{sz}胜 · {need}",
                              f"{me} {se} Wins · {need}", f"{mz}{sz}赢 {need} 局", _pm_en(me, se, need),
                              f"pm:{mk}:{size}", need, src="B.13.6"))
    for aid, rar, hid, zh, en, dz, de in H.TX:               # B.13.7（判定在 ach_hidden）
        out.append(_e(aid, aid, TX_CAT, rar, zh, en, dz, de, aid, 1, hidden=hid, src="B.13.7"))
    return out


# =====================================================================================================
# B.14 英雄里程碑（24 × N + 23）
# =====================================================================================================
_OLD = {a[0]: a for a in T.ACHIEVEMENTS if a[6]}           # 2.0.1 的 8 个 per_champ（‡，沿用真实基础 id 与名字）
# (基础 id, 档位, 计数项, 门槛, 中文名, English 名, 中文说明, English 说明)；名字为 None = 沿用 2.0.1
GENERIC = [
    ("champ_games_10", SIL, "games", 10, "{champ}·入门", "{champ} Initiate", "用{champ}打 10 局", "Play 10 games as {champ}"),
    ("champ_games", GLD, "games", 50, None, None, None, None),
    ("champ_games_100", GLD, "games", 100, "{champ}百场", "{champ} Centurion", "用{champ}打 100 局", "Play 100 games as {champ}"),
    ("champ_games_200", PRM, "games", 200, None, None, None, None),
    ("champ_games_500", PRM, "games", 500, "{champ}化身", "{champ} Incarnate", "用{champ}打 500 局", "Play 500 games as {champ}"),
    ("champ_wins_10", SIL, "wins", 10, "{champ}·十胜", "{champ} Ten Wins", "用{champ}赢 10 局", "Win 10 games as {champ}"),
    ("champ_wins", GLD, "wins", 30, None, None, None, None),
    ("champ_wins_50", GLD, "wins", 50, "{champ}五十胜", "{champ} Fifty Wins", "用{champ}赢 50 局", "Win 50 games as {champ}"),
    ("champ_wins_100", PRM, "wins", 100, None, None, None, None),
    ("champ_kills_100", SIL, "kills", 100, "{champ}·百斩", "{champ} Hundred Slain", "用{champ}累计 100 杀", "100 kills as {champ}"),
    ("champ_kills", GLD, "kills", 1000, None, None, None, None),
    ("champ_dmg", GLD, "dmg", 1_000_000, None, None, None, None),
    ("champ_dmg_5m", PRM, "dmg", 5_000_000, "{champ}五百万伤害", "{champ} Five Million", "用{champ}累计 5,000,000 伤害",
     "5,000,000 damage as {champ}"),
    ("champ_mvps_5", SIL, "mvps", 5, "{champ}·五次 MVP", "{champ} Five MVPs", "用{champ}当 5 次 MVP", "Team MVP 5 times as {champ}"),
    ("champ_mvps", GLD, "mvps", 20, None, None, None, None),
    ("champ_mvps_50", PRM, "mvps", 50, "{champ}招牌", "{champ} Signature", "用{champ}当 50 次 MVP", "Team MVP 50 times as {champ}"),
    ("champ_deathless_5", GLD, "deathless", 5, "{champ}不死", "{champ} Untouchable", "用{champ}0 死且击杀 + 助攻 ≥ 10 的局 5 次",
     "5 games as {champ} with no deaths and 10+ takedowns"),
    ("champ_quadras_1", SIL, "quadras", 1, "{champ}·四杀", "{champ} Quadra", "用{champ}拿到四杀", "A quadra kill as {champ}"),
    ("champ_quadras_5", GLD, "quadras", 5, "{champ}四杀手", "{champ} Quadra Hand", "用{champ}四杀 5 次", "5 quadra kills as {champ}"),
    ("champ_pentas_1", GLD, "pentas", 1, "{champ}·五杀", "{champ} Penta", "用{champ}拿到五杀", "A pentakill as {champ}"),
    ("champ_pentas", PRM, "pentas", 10, None, None, None, None),
]
assert tuple(g[0] for g in GENERIC) == C.GENERIC_IDS

SLOT_COUNTER = {"Q": "s1", "W": "s2", "E": "s3", "R": "s4"}
# B.14.3：主标签 → (定位壮举 zh, en, 条件 zh, en), (彩蛋 zh, en, 条件 zh, en)
TAG_RULES = {
    "marksman": (("{champ}·炮台", "{champ}: Artillery", "伤害占全队 30% 以上且死亡不超过 3", "30%+ of team damage with 3 deaths or fewer"),
                 ("{champ}·孤军", "{champ}: Army of One", "四杀以上、0 死并获胜", "A quadra kill or better, no deaths, and a win")),
    "mage": (("{champ}·奥术洪流", "{champ}: Arcane Torrent", "魔法伤害 35,000 以上", "35,000+ magic damage"),
             ("{champ}·星陨", "{champ}: Starfall", "魔法伤害 70,000 以上", "70,000+ magic damage")),
    "assassin": (("{champ}·无影", "{champ}: Unseen", "击杀 12 以上且死亡不超过 3", "12+ kills with 3 deaths or fewer"),
                 ("{champ}·一夜", "{champ}: One Night", "击杀 15 以上且 0 死", "15+ kills with no deaths")),
    "fighter": (("{champ}·前线", "{champ}: Frontline", "伤害和承伤都是我方前二并获胜", "Top two on your team in both damage and damage taken, and a win"),
                ("{champ}·不屈", "{champ}: Unbowed", "伤害和承伤都在 45,000 以上并获胜", "45,000+ damage dealt and taken, and a win")),
    "tank": (("{champ}·城墙", "{champ}: Rampart", "承伤加减免 80,000 以上且控制 30 秒以上", "80,000+ damage taken and mitigated with 30+ seconds of CC"),
             ("{champ}·不朽", "{champ}: Undying", "承伤加减免 150,000 以上、死亡不超过 3 并获胜",
              "150,000+ damage taken and mitigated, 3 deaths or fewer, and a win")),
    "support": (("{champ}·守望", "{champ}: Watchful", "助攻 20 以上，且视野得分 50 以上（大乱斗不看视野）",
                 "20+ assists with a vision score of 50+ (vision not needed in ARAM)"),
                ("{champ}·圣盾", "{champ}: Aegis", "助攻 30 以上且 0 死", "30+ assists with no deaths")),
}
SECRET_RULE_TEXT = {   # B.14.4 覆盖表里改写彩蛋条件时的说明（rule 名见 champs.OVERRIDES；判定在 ach_hidden.SECRET_RULES）
    "penta": ("拿到五杀", "Get a pentakill"),
    "deaths_10_win": ("死亡 10 次以上并获胜", "Die 10+ times and still win"),
    "blind_20min_vision5_win": ("20 分钟以上的对局视野得分不超过 5 并获胜", "Win a 20+ minute game with a vision score of 5 or less"),
    "multi_3": ("一局多杀（双杀及以上）3 次以上", "Three or more multikills (double or better) in one game"),
    "r_40": ("一局释放大招 40 次以上", "Cast your ultimate 40+ times in one game"),
    "utility_kills_12": ("打辅助位置击杀 12 以上", "12+ kills as support"),
    "e_60_win": ("一局释放 E 技能 60 次以上并获胜", "Cast E 60+ times in one game and win"),
    "r_10_win": ("一局释放大招 10 次以上并获胜", "Cast your ultimate 10+ times in one game and win"),
    "loss_deaths_8": ("输掉且死亡 8 次以上", "Lose with 8+ deaths"),
    "kda_444": ("K/D/A 恰好是 4/4/4", "Exactly 4/4/4"),
    "gold_20k": ("金币 20,000 以上", "20,000+ gold"),
    "music_90pct": ("这一局 Seamstress 实际放歌时长达到对局时长的 90%", "Seamstress played music for 90% of the game"),
}
OPEN_NEED = 5             # B.14.2：该英雄通用成就解锁 ≥ 5 个 → 开启专属与彩蛋


def _fill(s, champ):
    return s.replace("{champ}", champ)


def _champ_entries(cat: C.Catalog, cid: int) -> list:
    name = cat.name(cid)
    out = []
    for base, rar, counter, need, zh, en, dz, de in GENERIC:
        if zh is None:                                       # ‡ 沿用 2.0.1 的名字与说明
            a = _OLD[base]
            zh, en, dz, de = a[2], a[3], a[7], a[8]
        out.append(_e(f"{base}@{cid}", f"champ_{counter}", CHAMP_CAT, rar, _fill(zh, name), _fill(en, name), _fill(dz, name),
                      _fill(de, name), counter, need, cid=cid, scope="champ", src="B.14.1"))
    sig = cat.signature(cid)
    # 覆盖表只给招牌名（"千针万剪"）时前面加英雄名，与默认 "{champ}·终极之道" 同一格式
    sz = sig["zh"] if "{champ}" in sig["zh"] else "{champ}·" + sig["zh"]
    se = sig["en"] if "{champ}" in sig["en"] else "{champ}: " + sig["en"]
    dz = f"用{{champ}}累计释放 {sig['slot']} 技能 {sig['need']:,} 次"
    de = f"Cast {sig['slot']} {sig['need']:,} times as {{champ}}"
    also = None
    if sig.get("flash"):
        dz += f"，并用{{champ}}闪现 {sig['flash']:,} 次"
        de += f" and Flash {sig['flash']:,} times as {{champ}}"
        also = {"counter": "flash", "need": int(sig["flash"])}
    out.append(_e(f"cs_sig@{cid}", "cs_sig", CHAMP_CAT, GLD, _fill(sz, name), _fill(se, name), _fill(dz, name), _fill(de, name),
                  SLOT_COUNTER[sig["slot"]], sig["need"], cid=cid, scope="champ", src="B.14.2", also=also))
    feat, egg = TAG_RULES[cat.primary(cid)]
    out.append(_e(f"cs_feat@{cid}", "cs_feat", CHAMP_CAT, GLD, _fill(feat[0], name), _fill(feat[1], name),
                  f"用{name}达成 5 次：{feat[2]}", f"Five times as {name}: {feat[3]}", "feat", 5, cid=cid, scope="champ",
                  src="B.14.2"))
    o = (C.OVERRIDES.get(cat.by_id[cid]["alias"]) or {}).get("secret") or {}
    ez, ee = o.get("zh"), o.get("en")
    ez = "{champ}·" + ez if ez else egg[0]
    ee = "{champ}: " + ee if ee else egg[1]
    cz, ce = SECRET_RULE_TEXT.get(o.get("rule") or "", (egg[2], egg[3]))
    out.append(_e(f"cs_secret@{cid}", "cs_secret", CHAMP_CAT, PRM, _fill(ez, name), _fill(ee, name),
                  f"用{name}：{cz}", f"As {name}: {ce}", "secret", 1, hidden=True, cid=cid, scope="champ", src="B.14.3"))
    return out


def _b14_static() -> list:
    out = []
    for need, rar in zip((1, 5, 20, 50, 100), (SIL, SIL, GLD, GLD, PRM)):
        out.append(_e(f"cm_open_{need}", "cm_open", CHAMP_CAT, rar, f"拆封 {need}", f"Unsealed {need}",
                      f"开启 {need} 个英雄的专属成就", T.en_count("Unseal the special achievements of {n} champions", need), "cm_open", need, src="B.14.5"))
    for need, rar in zip((1, 10, 50), (SIL, GLD, PRM)):
        out.append(_e(f"cm_sig_{need}", "cm_sig", CHAMP_CAT, rar, f"招牌收藏 {need}", f"Signatures {need}",
                      f"在 {need} 个英雄上拿到招牌技能", T.en_count("Earn the signature achievement on {n} champions", need), "cm_sig", need, src="B.14.5"))
    for need, rar in zip((1, 5, 20), (GLD, PRM, PRM)):
        out.append(_e(f"cm_secret_{need}", "cm_secret", CHAMP_CAT, rar, f"彩蛋猎人 {need}", f"Egg Hunter {need}",
                      f"发现 {need} 个英雄彩蛋", T.en_count("Find {n} champion easter eggs", need), "cm_secret", need, src="B.14.5"))
    tag_names = {"fighter": ("战士", "Fighter"), "tank": ("坦克", "Tank"), "mage": ("法师", "Mage"),
                 "assassin": ("刺客", "Assassin"), "marksman": ("射手", "Marksman"), "support": ("辅助", "Support")}
    for tag in C.TAGS:
        zh, en = tag_names[tag]
        for need, rar in ((5, SIL), (15, GLD)):
            out.append(_e(f"cm_tag_{tag}_{need}", f"cm_tag_{tag}", CHAMP_CAT, rar, f"{zh}名册 {need}", f"{en} Roster {need}",
                          f"{need} 个{zh}英雄解锁了“入门”", f"Unlock Initiate on {need} {en.lower()} champions",
                          f"cm_tag_{tag}", need, src="B.14.5"))
    return out


# =====================================================================================================
# 汇总
# =====================================================================================================
def _std_first() -> list:
    """主线 3 ①：新手首档（ach_standard.FIRST_TIERS）。新 id = tier_id(族, 门槛)；说明沿用该族的模板。"""
    out = []
    for fam, need, zh, en in S.FIRST_TIERS:
        if fam == "flash":
            cat, counter, zd, ed = S.FLASH_META
        else:
            cat, _icon, counter, zd, ed = T.FAMILY_META[fam]
        out.append(_e(T.tier_id(fam, need), fam, cat, SIL, zh, en, zd.format(n=T.need_text(counter, need, "zh")),
                      T.en_count(ed, need, T.need_text(counter, need, "en")), counter, need, src="S.1"))
    return out


def _expand() -> list:
    """主线 3 ④a：大乱斗系列和名人堂在等的成就（ach_expand.ROWS）。判定在 ach_expand 的 COUNTERS / SPECIAL / META。"""
    return [_e(aid, fam, cat, rar, zh, en, dz, de, counter, need, hidden=hid, src=X.SRC)
            for aid, fam, cat, rar, hid, zh, en, dz, de, counter, need in X.ROWS]


def _expand2() -> list:
    """主线 3 ④b：排位系列、战报数据、惨剧 / 行为（ach_expand2.ROWS）。判定在 ach_expand2 的 COUNTERS / SPECIAL / META。"""
    return [_e(aid, fam, cat, rar, zh, en, dz, de, counter, need, hidden=hid, src=X2.SRC)
            for aid, fam, cat, rar, hid, zh, en, dz, de, counter, need in X2.ROWS]


def _expand3() -> list:
    """主线 3 ④c-1：海克斯大乱斗的海克斯成就（ach_expand3.ROWS）。每个海克斯的图鉴本期只记数，不出条目。"""
    return [_e(aid, fam, cat, rar, zh, en, dz, de, counter, need, hidden=hid, src=X3.SRC)
            for aid, fam, cat, rar, hid, zh, en, dz, de, counter, need in X3.ROWS]


def _legacy() -> list:
    """2.0.1 的 141 个非 per_champ 条目（id / 计数项 / 门槛不变；turrets_* 已改指 turret_kills）。"""
    out = []
    for aid, _icon, zh, en, counter, need, per_champ, dzh, den in T.ACHIEVEMENTS:
        if per_champ:
            continue
        out.append(_e(aid, T.ACH_FAMILY[aid], T.ACH_CAT[aid], T.rarity(aid), zh, en, dzh, den, counter, need, src="2.0.1"))
    return out


def _v2() -> list:
    return [_e(a["id"], a["family"], a["cat"], a["rarity"], a["zh"], a["en"], a["dzh"], a["den"], a["counter"], a["need"],
               hidden=a["hidden"], src=a["src"]) for a in T.ACH_V2]


def _number(entries: list) -> None:
    """tier / tiers：同族（同英雄）里按门槛排的第几档 / 共几档（A.4 #18）。"""
    groups: dict = {}
    for e in entries:
        groups.setdefault((e["family"], e["cid"]), []).append(e)
    for g in groups.values():
        g.sort(key=lambda e: (e["need"], e["id"]))
        for i, e in enumerate(g):
            e["tier"], e["tiers"] = i + 1, len(g)


_STATIC: list | None = None


def _static() -> list:
    global _STATIC
    if _STATIC is None:
        _STATIC = _legacy() + _v2() + _b12() + _b13() + _b14_static() + _std_first() + _expand() + _expand2() + _expand3()
    return _STATIC


class Catalog:
    """完整目录（只读）。champs = champs.Catalog（英雄目录，可为空）。"""

    def __init__(self, champs: C.Catalog | None = None):
        self.champs = champs if champs is not None else C.Catalog(())
        entries = [dict(e) for e in _static()]
        for cid in self.champs.ids():
            entries.extend(_champ_entries(self.champs, cid))
        for e in entries:                    # 主线 3 ①：档位标签 / mode / sub / stateless / beyond（rarity0 = 原档位）
            S.apply(e)
        S.monotone(entries)
        _number(entries)
        self.entries = entries
        self.by_id = {e["id"]: e for e in entries}
        if len(self.by_id) != len(entries):
            dup = sorted({e["id"] for e in entries if sum(1 for x in entries if x["id"] == e["id"]) > 1})
            raise RuntimeError("id collision: " + ", ".join(dup))

    def __len__(self) -> int:
        return len(self.entries)

    def get(self, aid: str) -> dict | None:
        return self.by_id.get(aid)

    def resolve(self, aid: str) -> dict | None:
        """按 id 找定义；2.0.1 的 per_champ 基础 id（`champ_games` 等）和 `基础@cid` 都能找到（没有该英雄时返回模板）。"""
        e = self.by_id.get(aid)
        if e is not None:
            return e
        base, _sep, _who = aid.partition("@")
        if base in C.GENERIC_IDS or base in C.SPECIAL_IDS:
            g = next((x for x in GENERIC if x[0] == base), None)
            return {"id": base, "family": f"champ_{g[2]}" if g else base, "kind": "champion", "cat": CHAMP_CAT,
                    "counter": g[2] if g else "", "need": g[3] if g else 1, "scope": "champ", "template": True}
        return None

    def counts(self) -> dict:
        out = {"personal": 0, "team": 0, "champion": 0, "hidden": 0}
        for e in self.entries:
            out[e["kind"]] += 1
            out["hidden"] += int(e["hidden"])
        return out

    def hidden_ids(self) -> set:
        return {e["id"] for e in self.entries if e["hidden"]}

    def families(self, include_hidden: bool = False) -> list:
        """全部族（UI 图标契约，m15）：[{family, kind, cat, glyph, tiers}]，按首次出现排序。
        默认不含 B.0.10 手写隐藏成就的族（它们的族名就是 id，列出来等于泄露）；图标打包工具需要时传 include_hidden。"""
        seen: dict = {}
        for e in self.entries:
            if not include_hidden and e["id"] in HIDDEN_LIST:
                continue
            seen.setdefault(e["family"], {"family": e["family"], "kind": e["kind"], "cat": e["cat"], "glyph": e["glyph"],
                                          "tiers": e["tiers"]})
        return list(seen.values())


def build(champs: C.Catalog | None = None) -> Catalog:
    return Catalog(champs)


def synthetic_champs(n: int) -> C.Catalog:
    """n 个合成英雄（id 1..n，主标签轮流）：给 counts(n) 与测试用。"""
    return C.Catalog([{"id": i, "alias": f"Champ{i}", "name": f"Champ{i}", "roles": [C.TAGS[(i - 1) % len(C.TAGS)]]}
                      for i in range(1, int(n) + 1)])


def counts(n_champs: int) -> dict:
    """B.11 计数表：{"personal","team","champion","hidden"}（N=170 → 525 / 1167 / 4103 / 268）。"""
    return Catalog(synthetic_champs(n_champs)).counts()


def families(include_hidden: bool = False) -> list:
    return Catalog().families(include_hidden)


# =====================================================================================================
# B.0.10 手写隐藏名单（98）与 B.0.9 可见性
# =====================================================================================================
HIDDEN_LIST = frozenset(e["id"] for e in _static() if e["hidden"])
EGG = "cs_secret"
SEALED_BASES = ("cs_sig", "cs_feat")


def is_hidden(aid: str) -> bool:
    """ACH_HIDDEN = HIDDEN_LIST ∪ {cs_secret@*}。"""
    return aid in HIDDEN_LIST or aid.partition("@")[0] == EGG


def _cid(aid: str) -> int:
    base, sep, who = aid.partition("@")
    return int(who) if sep and who.isdigit() else 0


def generic_unlocked(got, cid: int) -> int:
    ids = {f"{b}@{int(cid)}" for b in C.GENERIC_IDS}
    return sum(1 for a in got if a in ids)


def opened(got, cid: int) -> bool:
    """B.14.2：该英雄通用成就解锁 ≥ 5 个 → 专属拆封、彩蛋可以触发。"""
    return generic_unlocked(got, cid) >= OPEN_NEED


def opened_champs(got) -> set:
    by: dict = {}
    gen = set(C.GENERIC_IDS)
    for a in got:
        base, sep, who = a.partition("@")
        if sep and who.isdigit() and base in gen:
            by[int(who)] = by.get(int(who), 0) + 1
    return {cid for cid, n in by.items() if n >= OPEN_NEED}


def status(e: dict, got) -> str:
    """B.0.9：absent（触发前完全不出现）/ sealed（英雄专属未拆封：只显示封口卡）/ visible。"""
    if e["id"] in got:
        return "visible"
    if is_hidden(e["id"]) or e["id"] in X3.past_ids():       # ④c-2：往季没拿到的按档 / 集齐类不再出现
        return "absent"
    base = e["id"].partition("@")[0]
    if base in SEALED_BASES and not opened(got, e["cid"]):
        return "sealed"
    return "visible"


def can_trigger(aid: str, got) -> bool:
    """专属与彩蛋只在开启后才能解锁（B.14.2 / B.14.3：未开启时即使条件满足也不触发）。"""
    base = aid.partition("@")[0]
    if base in SEALED_BASES or base == EGG:
        return opened(got, _cid(aid))
    return True


def visible(cat: Catalog, got, appeared=None) -> list:
    """列表 / 搜索 / 筛选 / 分母用的可见条目（不含 sealed、不含未触发的隐藏）。
    英雄通用 21 个只列出现过的英雄（appeared = 玩过的 cid 集合；None = 全部）；已解锁的总是列出。"""
    got = set(got or ())
    app = None if appeared is None else {int(c) for c in appeared}
    out = []
    for e in cat.entries:
        if e["id"] not in got:
            if status(e, got) != "visible":
                continue
            if app is not None and e["cid"] and e["cid"] not in app:
                continue
        out.append(e)
    return out


def totals(cat: Catalog, got, appeared=()) -> dict:
    """分母（A.4 #10 m2）：personal / team = 非隐藏 + 已发现隐藏；champion = 21 × 出现过的英雄 + 2 × 已开启 + 已发现彩蛋 + 23。"""
    out = {"personal": 0, "team": 0, "champion": 0}
    for e in visible(cat, got, appeared):
        out[e["kind"]] += 1
    return out


def hidden_found(got) -> int:
    """针织成就页头"已发现隐藏成就 N 个"（没有分母）。"""
    return sum(1 for a in got or () if is_hidden(a))


def visible_hidden_titles(seen) -> list:
    """隐藏称号（titles.HIDDEN 82 个）同一规则：没触发过的不出现；页头只写已发现数。"""
    seen = set(seen or ())
    return [t for t in T.HIDDEN if t[0] in seen]


# =====================================================================================================
# 计数（B.13 组队、B.14 按英雄、B.13.3 / B.14.5 的 META）；P4c 把它们接进 HallOfFame（只对"我"）
# =====================================================================================================
def _pos(q) -> str:
    return getattr(q, "pos", "") or ""


def party_counts(p, g, st=None) -> dict:
    """B.13.1 / B.13.2 / B.13.4 / B.13.5 / B.13.6 一局的增量（只对"我"、只在组排局；只返回非 0 项）。"""
    n = T.party_size(p, g)
    if not n:
        return {}
    pt = T._party(g)
    win = bool(p.win)
    out: dict = {}

    def add(k, v=1):
        if v:
            out[k] = out.get(k, 0) + int(v)

    size = {2: "duo", 3: "trio", 5: "five"}.get(n)
    for tid in g.party_titles:                               # B.13.1 / B.13.2
        if tid in T.PARTY_BY_ID:
            add(f"ptc:{tid}")
            if size and tid not in PTS_EXCLUDE[size]:
                add(f"pts:{tid}:{n}")
    add({2: "pg_duo", 3: "pg_trio", 4: "pg_quad", 5: "pg_five"}[n])
    if win and size:
        add(f"pg_{size}_w")
    add("pg_kills", sum(q.kills for q in pt))
    add("pg_assists", sum(q.assists for q in pt))
    add("pg_dmg", round(sum(q.damage for q in pt)))
    add("pg_heal", round(sum(q.heal_team for q in pt)))
    add("pg_pentas", sum(q.pentas for q in pt))
    add("pg_quadras", sum(q.quadras for q in pt))
    add("pg_aces", g.aces.get(g.my_team, 0))
    add("pg_fb", sum(1 for q in pt if q.tl.get("fb")))
    add("pg_drakes", sum(int(q.tl.get("drakes", 0)) for q in pt))
    add("pg_barons", sum(int(q.tl.get("barons", 0)) for q in pt))
    add("pg_towers", sum(int(T.s0(q, "TURRETS_KILLED")) for q in pt))
    add("pg_mvp", int(any(q.mvp for q in pt)))
    start = T._time.localtime(T.end_t(g) - max(0.0, float(g.length or 0)))
    add("pg_night", int(start.tm_hour < 5))
    import datetime as _dt
    add("pg_weekend", int(_dt.date.fromisoformat(T.day_of(T.end_t(g))).weekday() >= 5))
    add("pg_comebacks", int(win and g.deficit.get(g.my_team, 0) >= 5))
    add("pg_stomps", int(win and g.kill_diff >= 20))
    mp = _pos(p)                                             # B.13.5：每种组合每局最多 +1
    if mp:
        combos = set()
        for q in pt:
            qp = _pos(q)
            if q is p or not qp or qp == mp:
                continue
            a, b = sorted((mp, qp), key=RP_POS.index)
            combos.add(f"{a.lower()}_{b.lower()}")
        for k in combos:
            add(f"rp:{k}:g")
            if win:
                add(f"rp:{k}:w")
    mode = PM_ALIAS.get(g.mode, g.mode)                      # B.13.6
    if win and size and mode in PM_MODES and size in PM_MODES[mode][3]:
        add(f"pm:{PM_MODES[mode][0]}:{size}")
    return out


def _pg_days(p, g, st) -> bool:
    """B.13.4 pg_days：今天（07:00 界）第一次打组排局。st["party_days"] 由 P4c 维护。"""
    return bool(T.party_size(p, g)) and T.day_of(T.end_t(g)) not in set((st or {}).get("party_days") or [])


SPECIAL = {"pg_days": _pg_days}


def _feat(tag: str, p, g) -> bool:
    """B.14.3 定位壮举（每局判断，满足 → 该英雄 feat +1）。"""
    if tag == "marksman":
        return g is not None and T.share(p, g, "damage") >= 0.30 and p.deaths <= 3
    if tag == "mage":
        return T.s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS") >= 35000
    if tag == "assassin":
        return p.kills >= 12 and p.deaths <= 3
    if tag == "tank":
        return p.taken + p.mitigated >= 80000 and p.cc >= 30
    if tag == "support":
        return p.assists >= 20 and (p.vision >= 50 or bool(g and g.aram))
    tm = T.team(p, g) if g is not None else [p]               # fighter（roles 为空也按它）
    top2 = lambda attr: sum(1 for q in tm if getattr(q, attr) > getattr(p, attr)) < 2   # noqa: E731
    return p.win and p.damage > 0 and p.taken > 0 and top2("damage") and top2("taken")


def champ_counts(p, g, st, cat: C.Catalog, secret_rule=None) -> dict:
    """B.14 一局在本英雄上的增量 {计数项: 值}（champs.CHAMP_COUNTERS 里的 15 个）。
    secret_rule(p, g, cid) -> bool = ach_hidden.secret_rule(cat)（P4b）；彩蛋只在该英雄开启后才计（B.14.3）。"""
    cid = int(p.champion_id or 0)
    out = {"games": 1, "wins": int(p.win), "kills": p.kills, "dmg": round(p.damage), "mvps": int(p.mvp),
           "deathless": int(p.deaths == 0 and p.kills + p.assists >= 10), "quadras": p.quadras, "pentas": p.pentas,
           "s1": round(T.s0(p, "SPELL1_CAST")), "s2": round(T.s0(p, "SPELL2_CAST")), "s3": round(T.s0(p, "SPELL3_CAST")),
           "s4": round(T.s0(p, "SPELL4_CAST")), "flash": T.flash_casts(p), "feat": int(_feat(cat.primary(cid), p, g)),
           "secret": 0}
    got = set(((st or {}).get("ach") or {}).keys())
    if secret_rule is not None and opened(got, cid):
        out["secret"] = int(bool(secret_rule(p, g, cid)))
    return {k: v for k, v in out.items() if v}


def _ach_got(st) -> set:
    return set(((st or {}).get("ach") or {}).keys())


def _count_base(st, base) -> int:
    return sum(1 for a in _ach_got(st) if a.partition("@")[0] == base)


def _cm_tag(tag):
    def fn(st, ctx):
        cat = (ctx or {}).get("champs")
        if cat is None:
            return 0
        return sum(1 for a in _ach_got(st) if a.partition("@")[0] == "champ_games_10" and cat.primary(_cid(a)) == tag)
    return fn


def _ptcat(cat_id):
    return lambda st, ctx: sum(1 for t in ((st or {}).get("party_seen") or []) if T.PARTY_CAT.get(t) == cat_id)


META = {
    "cm_open": lambda st, ctx: len(opened_champs(_ach_got(st))),
    "cm_sig": lambda st, ctx: _count_base(st, "cs_sig"),
    "cm_secret": lambda st, ctx: _count_base(st, EGG),
    **{f"cm_tag_{tag}": _cm_tag(tag) for tag in C.TAGS},
    **{f"ptcat_{c}": _ptcat(c) for c in sorted(set(T.PARTY_CAT.values()))},
}

PARTY_COUNTERS = frozenset(
    [f"ptc:{t[0]}" for t in T.PARTY]
    + [f"pts:{t[0]}:{SIZES[s]}" for s in SIZES for t in T.PARTY if t[0] not in PTS_EXCLUDE[s]]
    + [b[0] for b in PG if b[0] != "pg_days"]
    + [f"rp:{a.lower()}_{b.lower()}:{k}" for a, b in RP_PAIRS for k in "gw"]
    + [f"pm:{v[0]}:{s}" for v in PM_MODES.values() for s in v[3]])


def counter_sources() -> dict:
    """计数项 → 来源（测试：目录里每个 counter 都必须有来源，B.11）。"""
    src: dict = {}
    for k in T.BUILTIN:
        src[k] = "builtin"
    for k in T.EXTERNAL:
        src[k] = "external"
    for k in T.COUNTERS:
        src[k] = "COUNTERS"
    for k in list(T.COUNTERS_V2) + list(X.COUNTERS) + list(X2.COUNTERS) + list(X3.COUNTERS):
        src[k] = "COUNTERS_V2"
    for k in PARTY_COUNTERS:
        src[k] = "party_counts"
    for k in list(T.SPECIAL) + list(SPECIAL) + list(X.SPECIAL) + list(X2.SPECIAL) + list(X3.SPECIAL):
        src[k] = "SPECIAL"
    for k in list(T.META) + list(META) + list(H.META) + list(X.META) + list(X2.META) + list(X3.META):
        src[k] = "META"
    for k in H.SPECIAL:
        src[k] = "SPECIAL"
    return src


def per_game(p, g, st) -> dict:
    """"我"这一局的全部新计数增量（COUNTERS_V2 + 组队 + SPECIAL，含 ach_hidden.SPECIAL、ach_expand / ach_expand2 的表）。P4c 接进 HallOfFame。"""
    out: dict = {}
    if not p.me:
        return out
    for table in (T.COUNTERS_V2, X.COUNTERS, X2.COUNTERS, X3.COUNTERS):
        for k, fn in table.items():
            v = fn(p, g)
            if v:
                out[k] = out.get(k, 0) + v
    for k, v in party_counts(p, g, st).items():
        out[k] = out.get(k, 0) + v
    for table in (T.SPECIAL, SPECIAL, H.SPECIAL, X.SPECIAL, X2.SPECIAL, X3.SPECIAL):
        for k, fn in table.items():
            if fn(p, g, st):
                out[k] = out.get(k, 0) + 1
    return out


def meta(st, ctx) -> dict:
    """全部 META 的当前值（counters[k] = max(old, value) 由调用方做）。"""
    return {k: int(fn(st, ctx)) for table in (T.META, META, H.META, X.META, X2.META, X3.META) for k, fn in table.items()}


# =====================================================================================================
# B.0.5 跨命名空间唯一性（import 时断言）
# =====================================================================================================
def namespaces(extra: dict | None = None) -> dict:
    ach = [e["id"] for e in _static()] + list(C.GENERIC_IDS) + list(C.SPECIAL_IDS)
    ns = {"ach": ach, "titles": [t[0] for t in T.TITLES], "hidden": [t[0] for t in T.HIDDEN],
          "party": [t[0] for t in T.PARTY], "reserved": sorted(RESERVED)}
    ns.update(extra or {})
    return ns


def collisions(ns: dict) -> list:
    where: dict = {}
    for name, ids in ns.items():
        for i in ids:
            where.setdefault(i, []).append(name)
    return sorted((i, w) for i, w in where.items() if len(w) > 1)


def check_unique(extra: dict | None = None) -> None:
    """重复 → RuntimeError("id collision: …")。extra 例：{"fame": [名人堂 hf_* id]}（P5 接入）。"""
    bad = collisions(namespaces(extra))
    if bad:
        raise RuntimeError("id collision: " + ", ".join(f"{i} in {'/'.join(w)}" for i, w in bad))
    hf = [i for i in namespaces()["ach"] if i.startswith("hf_")]
    if hf:
        raise RuntimeError("id collision: achievement ids must not use the hf_ prefix: " + ", ".join(hf))


check_unique()


# =====================================================================================================
# P4c：针织成就接口（A.4 #10 ach 摘要、#18 ach_list、#19 ach_champs、#20 ach_champ、#21 ach_get）
# 纯函数：cat = Catalog，st = players[me]（可为 {}），detail = hall_of_fame.json 的 detail（ach_get 用）。
# 可见性与 B.0.9 的 status() / visible() 同一规则（test_visibility 断言两者一致），这里为 p95 < 60ms 做了一次性预算。
# =====================================================================================================
SORTS = ("near", "recent", "tier", "name")
LIST_LIMIT, LIST_MAX = 60, 120
_RANK = {SIL: 0, GLD: 1, PRM: 2}
GENERIC_BY_BASE = {g[0]: g for g in GENERIC}
SPECIAL_SRC = ("B.7", "B.12.4", "B.13.7", "B.14.2", "B.14.3")     # 一次性的"名场面"类（非阶梯）


def is_special(e: dict) -> bool:
    """④a / ④b / ④c（S.4 / S.5 / S.6）里计数项就是自己 id 的单局判定也算名场面；同一批里的阶梯（深渊之星 ×N 等）不算。"""
    return e.get("src") in SPECIAL_SRC or (e.get("src") in (X.SRC, X2.SRC, X3.SRC) and e.get("counter") == e["id"] and e.get("need") == 1)


def reward(e: dict) -> int:
    """解锁奖励（E.6 表，coins.unlock_reward）：手写隐藏 = B.0.10 名单（98）；旗舰棱彩 100。"""
    from .coins import unlock_reward
    return unlock_reward(e["kind"], e["rarity"], handwritten=e["id"] in HIDDEN_LIST, ach_id=e["id"])


ECON_RARITY = "old"     # 经济口径开关："old" = 原档位 rarity0；"new" = 新显示档位 rarity。econ_sim 第四档的 --ach-rarity 由名人堂 ①b 接


def econ_rarity(e: dict, mode: str | None = None) -> str:
    """经济口径的档位（发币、贷款额度、名人堂 n:prism 计数）。默认按原档位 rarity0。
    主线 3 ① 只改显示的档位标签；经济要不要跟着改，等 econ_sim 第四档（2×2：价格 × 本开关）跑过、PM 批了再说。"""
    if (mode or ECON_RARITY) == "new":
        return e.get("rarity", "")
    return e.get("rarity0") or e.get("rarity", "")


def tier_shares(mode: str, kinds=("personal", "team")) -> dict:
    """各 kind 可达成就（不含 beyond）按经济口径的档位占比 {kind: (白银, 黄金, 棱彩)}，按条数算、不按解锁频率加权。
    供 econ_sim --ach-rarity new 缩放 tier_draw 的黄金 / 棱彩概率（新占比 / 旧占比）。"""
    cat = build(None)
    out = {}
    for k in kinds:
        n = [0, 0, 0]
        for e in cat.entries:
            if e["kind"] == k and not e.get("beyond"):
                r = econ_rarity(e, mode)
                n[{"silver": 0, "gold": 1, "prism": 2}.get(r, 0)] += 1
        tot = sum(n) or 1
        out[k] = tuple(x / tot for x in n)
    return out


def unlock_item(e: dict) -> dict:
    """coins.unlocks() / welcome() 的条目格式（档位按经济口径 econ_rarity）。"""
    return {"id": e["id"], "kind": e["kind"], "rarity": econ_rarity(e), "handwritten": e["id"] in HIDDEN_LIST}


def got_of(st) -> dict:
    return (st or {}).get("ach") or {}


def champ_c_of(st) -> dict:
    return (st or {}).get("champ_c") or {}


def appeared_of(st) -> set:
    """出现过的英雄：champ_c 里有记录的 cid ∪ 已解锁成就里的 cid。"""
    out = set()
    for k in champ_c_of(st):
        try:
            out.add(int(k))
        except (TypeError, ValueError):
            pass
    for a in got_of(st):
        c = _cid(a)
        if c:
            out.add(c)
    return out


def have_of(e: dict, st) -> int:
    if e["scope"] == "champ":
        return int((champ_c_of(st).get(str(e["cid"])) or {}).get(e["counter"], 0) or 0)
    return int((((st or {}).get("counters") or {}).get(e["counter"], 0)) or 0)


def visible_fast(cat: Catalog, got, appeared=None, *, kind=None, cid=None) -> list:
    """与 visible() 同一规则（未触发的隐藏不出现、未拆封的专属不出现、英雄通用只列出现过的英雄），一次算完 opened。"""
    opened = opened_champs(got)
    past = X3.past_ids()
    out = []
    for e in cat.entries:
        if kind and e["kind"] != kind:
            continue
        if cid is not None and e["cid"] != cid:
            continue
        if e["id"] not in got:
            if e["hidden"] or e["id"] in past:
                continue
            c = e["cid"]
            if c and e["id"].partition("@")[0] in SEALED_BASES and c not in opened:
                continue
            if appeared is not None and c and c not in appeared:
                continue
        out.append(e)
    return out


def item(e: dict, st, got=None) -> dict:
    got = got_of(st) if got is None else got
    rec = got.get(e["id"])
    return {"id": e["id"], "family": e["family"], "kind": e["kind"], "cat": e["cat"], "rarity": e["rarity"],
            "tier": e["tier"], "tiers": e["tiers"], "zh": e["zh"], "en": e["en"], "dzh": e["dzh"], "den": e["den"],
            # 已获得的一律显示完成态（④c-2 PM：局改归新一期后，上一期的进度不能「已获得但进度条退回去」）
            "have": max(have_of(e, st), e["need"]) if rec is not None else have_of(e, st), "need": e["need"], "got": rec is not None,
            "t": int((rec or {}).get("t", 0) or 0), "hidden": e["hidden"], "special": is_special(e),
            "reward": reward(e), "cid": e["cid"], "unit": "s" if e["counter"] in T.SECONDS_COUNTERS else ""}


def _ladder(group: list, got) -> list:
    return [{"id": x["id"], "need": x["need"], "rarity": x["rarity"], "got": x["id"] in got} for x in group]


def _card_key(family: str) -> str:
    """折叠成一张卡的键：组排称号的 ptx_X（×次数）和 pts_X（人数）是同一张卡。"""
    return "pt:" + family[4:] if family.startswith(("ptx_", "pts_")) else family


def _sizes(group: list, got) -> list:
    """人数变体：[{id, size: 2 / 3 / 5, rarity, got}]，按人数排。"""
    return sorted(({"id": x["id"], "size": SIZES[x["id"].rsplit("_", 1)[1]], "rarity": x["rarity"], "got": x["id"] in got}
                   for x in group), key=lambda r: r["size"])


def _rep_of(group: list, got) -> dict:
    """同族折叠时的代表：第一个没解锁的档；全解锁了取最高档。"""
    return next((x for x in group if x["id"] not in got), group[-1])


def _status(e, st, got) -> str:
    if e["id"] in got:
        return "got"
    return "progress" if have_of(e, st) > 0 else "locked"


def query_list(cat: Catalog, st, a: dict | None = None) -> dict:
    """A.4 #18。规则：tiers 空 = 不筛；status got / progress（0 < have < need）/ locked（have == 0）；
    q 对 zh/en 名称与说明做大小写不敏感子串匹配（折叠时同族任一档命中即可）；near = have/need 降序、已解锁排最后；
    facets 按 kind / q / cid / tag 筛完、cat / tiers / status 之前的结果计数（筛选栏要显示别的选项有多少）。"""
    a = a or {}
    got = got_of(st)
    kind = a.get("kind") or "all"
    kind = None if kind == "all" else kind
    cid = a.get("cid")
    cid = int(cid) if cid not in (None, "") else None
    tag = a.get("tag") or None
    q = str(a.get("q") or "").strip().lower()
    tiers = [t for t in (a.get("tiers") or []) if t in _RANK]
    status = a.get("status") or "all"
    sort = a.get("sort") if a.get("sort") in SORTS else "near"
    collapse = bool(a.get("collapse", True))
    lang = "en" if a.get("lang") == "en" else "zh"
    try:
        offset = max(0, int(a.get("offset") or 0))
        limit = int(a.get("limit") or LIST_LIMIT)
    except (TypeError, ValueError):
        offset, limit = 0, LIST_LIMIT
    limit = max(1, min(LIST_MAX, limit))
    appeared = None if cid is not None else appeared_of(st)
    rows = visible_fast(cat, got, appeared, kind=kind, cid=cid)
    if tag:
        rows = [e for e in rows if e["cid"] and tag in cat.champs.tags(e["cid"])]
    sizes: dict = {}                     # 代表 id → 同称号的人数变体（pts_*），卡片第二行针脚
    if collapse:
        groups: dict = {}
        for e in rows:
            groups.setdefault((_card_key(e["family"]), e["cid"]), []).append(e)
        units = []
        for g in groups.values():
            g.sort(key=lambda x: (x["need"], x["id"]))
            xs = [x for x in g if not x["family"].startswith("pts_")]
            if xs and len(xs) < len(g):      # 组排称号：×次数（ptx_）一行 + 人数（pts_）一行合成一张卡（plan C.8 族折叠）
                rep = _rep_of(xs, got)
                sizes[rep["id"]] = [x for x in g if x["family"].startswith("pts_")]
                units.append((rep, xs))
            else:
                units.append((_rep_of(g, got), g))
    else:
        units = [(e, None) for e in rows]
    if q:
        def hit(x):
            return any(q in str(x[k]).lower() for k in ("zh", "en", "dzh", "den"))
        units = [u for u in units if any(hit(x) for x in (u[1] or [u[0]]) + sizes.get(u[0]["id"], []))]
    facets = {"cat": {}, "rarity": {s: 0 for s in TIERS}, "status": {"got": 0, "progress": 0, "locked": 0}}
    stat = {}
    for e, _g in units:
        s = stat[e["id"]] = _status(e, st, got)
        facets["cat"][e["cat"]] = facets["cat"].get(e["cat"], 0) + 1
        facets["rarity"][e["rarity"]] += 1
        facets["status"][s] += 1
    if a.get("cat"):
        units = [u for u in units if u[0]["cat"] == a["cat"]]
    if tiers:
        units = [u for u in units if u[0]["rarity"] in tiers]
    if status in ("got", "progress", "locked"):
        units = [u for u in units if stat[u[0]["id"]] == status]

    def t_of(e):
        return int((got.get(e["id"]) or {}).get("t", 0) or 0)

    if sort == "near":
        units.sort(key=lambda u: (u[0]["id"] in got, -(have_of(u[0], st) / u[0]["need"] if u[0]["need"] else 0), u[0]["id"]))
    elif sort == "recent":
        units.sort(key=lambda u: (-t_of(u[0]), u[0]["id"]))
    elif sort == "tier":
        units.sort(key=lambda u: (-_RANK[u[0]["rarity"]], u[0]["id"] in got, u[0]["id"]))
    else:
        units.sort(key=lambda u: (str(u[0][lang]).lower(), u[0]["id"]))
    page = units[offset:offset + limit]
    items = []
    for e, g in page:
        it = item(e, st, got)
        if g is not None:
            it["ladder"] = _ladder(g, got)
        if e["id"] in sizes:
            it["sizes"] = _sizes(sizes[e["id"]], got)
        items.append(it)
    return {"total": len(units), "offset": offset, "items": items, "facets": facets}


def query_champs(cat: Catalog, st, a: dict | None = None) -> dict:
    """A.4 #19：英雄索引（目录里的全部英雄）。"""
    a = a or {}
    got = got_of(st)
    cc = champ_c_of(st)
    q = str(a.get("q") or "").strip().lower()
    tag = a.get("tag") or None
    by: dict = {}
    for k in got:
        c = _cid(k)
        if c:
            by.setdefault(c, []).append(k)
    items = []
    for row in cat.champs.rows:
        c = row["id"]
        if q and q not in str(row["name"]).lower() and q not in str(row["alias"]).lower():
            continue
        if tag and tag not in (row["roles"] or [C.DEFAULT_TAG]):
            continue
        mine = by.get(c, [])
        gen = generic_unlocked(mine, c)
        is_open = gen >= OPEN_NEED
        eggs = int(f"{EGG}@{c}" in got)
        items.append({"cid": c, "alias": row["alias"], "name": cat.champs.name(c), "tags": cat.champs.tags(c),
                      "games": int((cc.get(str(c)) or {}).get("games", 0) or 0), "found": len(mine),
                      "visible": len(C.GENERIC_IDS) + (2 if is_open else 0) + eggs,
                      "gate": {"need": OPEN_NEED, "have": gen, "open": is_open},
                      "sig": f"cs_sig@{c}" in got, "secrets": eggs})
    sort = a.get("sort") or "games"
    if sort == "progress":
        items.sort(key=lambda r: (-r["found"] / r["visible"], r["name"]))
    elif sort == "name":
        items.sort(key=lambda r: str(r["name"]).lower())
    else:
        items.sort(key=lambda r: (-r["games"], str(r["name"]).lower()))
    return {"total": len(items), "items": items}



def query_champ(cat: Catalog, st, cid) -> dict | None:
    """A.4 #20；cid 不在英雄目录 → None（接口报 unknown）。"""
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return None
    row = cat.champs.by_id.get(cid)
    if row is None:
        return None
    got = got_of(st)
    gen = [cat.get(f"{b}@{cid}") for b in C.GENERIC_IDS]
    is_open = opened(got, cid)
    if is_open:
        special = [item(cat.get(f"cs_sig@{cid}"), st, got), item(cat.get(f"cs_feat@{cid}"), st, got)]
    else:
        special = [{"sealed": True, "need": OPEN_NEED, "have": generic_unlocked(got, cid)}]
    egg = f"{EGG}@{cid}"
    return {"cid": cid, "name": cat.champs.name(cid), "tags": cat.champs.tags(cid), "override": row["alias"] in C.OVERRIDES,
            "generic": [item(e, st, got) for e in gen], "special": special,
            "secret": item(cat.get(egg), st, got) if egg in got else None}


def query_get(cat: Catalog, st, aid: str, detail: dict | None = None) -> dict | None:
    """A.4 #21；不存在、或未触发的隐藏 → None（接口报 unknown，不泄露存在）。
    first = {t, game, pruned[, detail]}：game 0 = 非对局解锁（META / 迁移补解锁）；整局已被清理 → pruned:true。"""
    e = cat.get(str(aid or ""))
    got = got_of(st)
    if e is None or (e["hidden"] and e["id"] not in got):
        return None
    group = [x for x in visible_fast(cat, got, None, cid=e["cid"]) if x["family"] == e["family"]]
    group.sort(key=lambda x: (x["need"], x["id"]))
    out = item(e, st, got)
    out["ladder"] = _ladder(group or [e], got)
    if e["family"].startswith("ptx_"):
        pts = [x for x in visible_fast(cat, got, None, cid=e["cid"]) if x["family"] == "pts_" + e["family"][4:]]
        if pts:
            out["sizes"] = _sizes(pts, got)
    rec = got.get(e["id"])
    if rec is None:
        out["first"] = None
    else:
        gid = int(rec.get("game", 0) or 0)
        d = (detail or {}).get(str(gid)) if gid else None
        out["first"] = {"t": int(rec.get("t", 0) or 0), "game": gid, "pruned": bool(gid) and d is None}
        if d is not None:
            out["first"]["detail"] = d
    return out


def summary(cat: Catalog, st) -> dict:
    """A.4 #10 的 ach 摘要：total 只数可见的（不含未触发的隐藏、未拆封的专属，英雄只算出现过的）。"""
    got = got_of(st)
    rows = visible_fast(cat, got, appeared_of(st))
    kinds = {k: {"id": k, "found": 0, "total": 0} for k in ("personal", "team", "champion")}
    tiers = {t: {"found": 0, "total": 0} for t in TIERS}
    cats: dict = {}
    for e in rows:
        g = int(e["id"] in got)
        for bucket in (kinds[e["kind"]], tiers[e["rarity"]]):
            bucket["found"] += g
            bucket["total"] += 1
        c = cats.get(e["cat"])
        if c is None:
            zh, en = T.ACH_CAT_NAMES.get(e["cat"], (e["cat"], e["cat"]))
            c = cats[e["cat"]] = {"id": e["cat"], "kind": e["kind"], "zh": zh, "en": en, "found": 0, "total": 0}
        c["found"] += g
        c["total"] += 1
    return {"kinds": list(kinds.values()), "hidden_found": hidden_found(got), "tiers": tiers, "cats": list(cats.values())}


def showcase(cat: Catalog, st, n: int = 6) -> list:
    """E.4 好友展柜：已解锁里最稀有 + 最新的 n 个（未触发的隐藏本来就不在已解锁里）。"""
    got = got_of(st)
    rows = [(cat.get(a), v) for a, v in got.items()]
    rows = [(e, v) for e, v in rows if e is not None]
    rows.sort(key=lambda r: (-_RANK[r[0]["rarity"]], -int((r[1] or {}).get("t", 0) or 0), r[0]["id"]))
    return [e["id"] for e, _v in rows[:n]]
