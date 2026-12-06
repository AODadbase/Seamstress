"""手写成就：B.12.4 的 65 个 `hx_*`（个人，全部隐藏）+ B.13.7 不需要中转的 19 个 `tx_*`（组队，10 个隐藏）。

- 数据（id / 档位 / 是否隐藏 / 名字 / 说明）：`HX`、`TX`（P4a）。
- 判定（P4b）：`SPECIAL[id](p, g, st) -> bool`（每局，只对"我"，79 个）+ `META[id](st, ctx) -> int`（5 个：
  听歌 / 塔罗 / 余额 / 好友天数）。两张表的键合起来正好是 84 个 id（`CHECKS`）。
- 英雄彩蛋（B.14.3 / B.14.4）：`secret_rule(cat)` 返回给 `achgen.champ_counts(secret_rule=…)` 用的 fn(p, g, cid)。
- 农历除夕表 `LUNAR_EVE`（2027–2036）。

判定读到的状态（`st` 是本局记录**之前**的玩家状态，只读）：
- P4c 维护：`hist`（最近 12 局；每条除 B.0.4 的字段外，追加 `hist_fields(p, g)` 的 `kda / enemy_pids / ally_pids`）、
  `counters`（`cur_win_streak` / `cur_lose_streak`）、`champ_c[cid]`（`games` / `wins`）。
- 本文件维护：`st["hx"]`，由 `advance(st, p, g)` 算出新值（纯函数），P4c 在每局判定**之后**写回。
  `hx` 只存"今天"和少量滚动数据（见 `advance`），大小有上限。

口径（Amendment 7 / gate P4a 第 4 条）：
- "天"一律按 07:00 换日，本文件的"天"都取**开局时间**所在的 07:00 日（开局 = 结束 − 时长）；
- 时钟窗口按开局的本地时钟（`tx_all_nighter` 02:00–05:00）；条件原文写了"结束"的按结束时钟
  （`hx_halloween`、`hx_sunrise`），`hx_lunch` 开局与结束都在 12:00–13:00；
- 日历日期类（`tx_valentine`、`hx_spring_eve`、`hx_new_year`、`hx_christmas`、`hx_friday13`、`hx_leap_day`、
  `hx_date_kd`）按开局时间所在的 07:00 日；`hx_spring_eve` 的"20:00 后" = 除夕 20:00 至次日 07:00 之间开局。
- "开黑成员"含我；B.13.7 里的"好友"按 B.13 总则（不依赖队友装 Seamstress）= 开黑成员，用 pid 识别。
- 读不到的统计项按"没有"：需要某个原始统计项的条件，在它缺失时不成立（不会误触发）。

B.13.7 需要中转的 11 个 `tx_*` 推迟到 2.0.3：不在这里，只登记在 `titles.RESERVED`。
全部 need = 1，计数项 = 自己的 id。
"""
from __future__ import annotations

SIL, GLD, PRM = "silver", "gold", "prism"

# (id, 档位, 中文, English, 中文说明, English 说明)
HX = [
    ("hx_date_kd", SIL, "日历战绩", "Calendar Score", "击杀数等于今天的月份，死亡数等于今天的日期", "Kills equal today's month and deaths equal today's day"),
    ("hx_pi", GLD, "圆周率", "Pi Game", "K/D/A 恰好是 3/1/4", "Exactly 3/1/4"),
    ("hx_123", SIL, "一二三", "One-Two-Three", "K/D/A 恰好是 1/2/3", "Exactly 1/2/3"),
    ("hx_stairs", SIL, "台阶", "Staircase", "K/D/A 是连续递增或递减的三个整数，且都不小于 3", "K/D/A are three consecutive numbers, up or down, all 3 or more"),
    ("hx_zero_dmg_win", SIL, "零输出胜利", "Zero-Damage Win", "15 分钟以上的对局获胜，对英雄伤害不到 1,000", "Win a 15+ minute game with under 1,000 champion damage"),
    ("hx_mirror_self", SIL, "镜中人", "Mirror Self", "K/D/A 和上一局完全相同（不是 0/0/0）", "Same K/D/A as your previous game (not 0/0/0)"),
    ("hx_exact_gold", SIL, "整钱", "Exact Change", "金币 5,000 以上且正好是 1,000 的整数倍", "5,000+ gold, an exact multiple of 1,000"),
    ("hx_cs_66", SIL, "六六大顺", "Double Six", "补刀数正好是 66、166、266 或 366", "Exactly 66, 166, 266 or 366 CS"),
    ("hx_straight", GLD, "顺子", "Straight", "对英雄伤害里有连续 5 位递增的数字（如 23456）", "Champion damage contains five rising digits in a row (like 23456)"),
    ("hx_do_no_harm", SIL, "救死扶伤", "Do No Harm", "给队友的治疗和护盾超过对英雄伤害，且至少 10,000", "Heal and shield allies for more than your champion damage (10,000+)"),
    ("hx_punching_bag", SIL, "人肉沙包", "Human Punching Bag", "承伤是对英雄伤害的 10 倍以上（伤害至少 1,000）", "Take 10x the damage you deal (1,000+ damage dealt)"),
    ("hx_kills_40", PRM, "四十斩", "Forty Slain", "一局 40 杀以上", "40+ kills in one game"),
    ("hx_assists_50", GLD, "五十助攻", "Fifty Assists", "一局 50 次助攻以上", "50+ assists in one game"),
    ("hx_deaths20_win", GLD, "屡死屡战", "Twenty Deaths, Still Won", "死亡 20 次以上并获胜", "Die 20+ times and still win"),
    ("hx_dmg_150k", PRM, "十五万", "150K", "一局对英雄伤害 150,000 以上", "150,000+ champion damage in one game"),
    ("hx_cs_500", GLD, "五百刀", "Five Hundred CS", "一局补刀 500 以上", "500+ CS in one game"),
    ("hx_vision_200", PRM, "天眼", "Eye in the Sky", "一局视野得分 200 以上", "Vision score of 200+ in one game"),
    ("hx_taken_150k", GLD, "十五万承伤", "Absorbed 150K", "一局承伤 150,000 以上", "Take 150,000+ damage in one game"),
    ("hx_gold_40k", PRM, "四万金", "Forty Grand", "一局金币 40,000 以上", "40,000+ gold in one game"),
    ("hx_crit_3000", GLD, "三千暴击", "3,000 Crit", "单次暴击 3,000 以上", "A 3,000+ critical strike"),
    ("hx_shield_50k", GLD, "盾墙", "Shield Wall", "一局给队友护盾 50,000 以上", "Shield allies for 50,000+ in one game"),
    ("hx_heal_80k", GLD, "泉涌", "Wellspring", "一局给队友治疗和护盾 80,000 以上", "Heal and shield allies for 80,000+ in one game"),
    ("hx_flawless_penta", PRM, "完美五杀", "Flawless Penta", "五杀且 0 死", "A pentakill with no deaths"),
    ("hx_support_penta", GLD, "辅助五杀", "Support Penta", "打辅助位置拿到五杀", "A pentakill as support"),
    ("hx_debut_penta", PRM, "初见五杀", "Penta on Debut", "某个英雄的第一局就五杀", "A pentakill in your first game on a champion"),
    ("hx_stole_lost", SIL, "偷了也输", "Stole It, Lost Anyway", "你偷到大龙但输了", "Steal Baron and still lose"),
    ("hx_elder_heist", GLD, "远古神偷", "Elder Heist", "你偷到远古龙", "Steal the Elder Dragon"),
    ("hx_dragonslayer", GLD, "屠龙者", "Dragonslayer", "一局亲手击杀 4 条以上的龙（含远古）", "Last-hit 4+ dragons in one game (Elder included)"),
    ("hx_solo_baron", PRM, "单挑男爵", "Solo Baron", "没有任何助攻者，独自拿下大龙", "Take Baron with no assists"),
    ("hx_early_brick", GLD, "五分钟一塔", "Five-Minute Brick", "5 分钟内拿下一塔", "Take first tower within 5 minutes"),
    ("hx_auto_only", SIL, "平 A 大师", "Auto-Attack Only", "15 分钟以上的对局获胜，Q/W/E 合计不超过 10 次", "Win a 15+ minute game casting Q/W/E 10 times or fewer"),
    ("hx_summ_none", SIL, "召唤师？", "Summoner Who?", "20 分钟以上的对局获胜，两个召唤师技能一次都没用", "Win a 20+ minute game without using either summoner spell"),
    ("hx_penta_no_ult", PRM, "不开大的五杀", "Penta Without Ult", "五杀，而且一次大招都没放", "A pentakill without casting your ultimate"),
    ("hx_blink_blink", GLD, "闪来闪去", "Blink Blink", "一局用闪现 12 次以上", "Flash 12+ times in one game"),
    ("hx_give_take", SIL, "有来有回", "Give and Take", "你拿一血，紧接着第二个阵亡的就是你", "Draw first blood, then be the next one to die"),
    ("hx_back_from_dead", GLD, "起死回生", "Back from the Dead", "前 10 分钟死 4 次以上，最后 KDA 3 以上并获胜", "Die 4+ times in the first 10 minutes, finish with a KDA of 3+ and win"),
    ("hx_blitzed", SIL, "闪电战受害者", "Blitzed", "15 分钟内输掉（提前投降重开不算）", "Lose within 15 minutes (remakes don't count)"),
    ("hx_ninety", PRM, "九十分钟", "Ninety Minutes", "一局打满 75 分钟", "A game of 75+ minutes"),
    ("hx_one_trick10", GLD, "十连一招鲜", "Ten in a Row", "连续 10 局用同一个英雄", "Same champion ten games in a row"),
    ("hx_mvp5_row", PRM, "五连 MVP", "Five-Peat", "连续 5 局 MVP", "MVP five games in a row"),
    ("hx_streak_20", PRM, "二十连胜", "Twenty Straight", "连胜 20 局", "Win 20 in a row"),
    ("hx_lstreak_10", SIL, "十连败", "Ten Down", "连败 10 局（安慰奖）", "Lose 10 in a row (a consolation prize)"),
    ("hx_tide_turns", GLD, "否极泰来", "The Tide Turns", "连败 10 局以上后赢一局", "Win after losing ten or more in a row"),
    ("hx_five_roles_day", GLD, "一日五路", "Five Roles, One Day", "同一天里五个位置各打一局", "Play all five positions in one day"),
    ("hx_beginners_luck", SIL, "新手运", "Beginner's Luck", "某个英雄的前 3 局全胜", "Win your first three games on a champion"),
    ("hx_revenge", SIL, "复仇", "Revenge", "上一局输给的对手这一局又在对面，而你赢了", "Beat someone who was on the enemy team when you lost last game"),
    ("hx_you_again", SIL, "又是你", "You Again", "同一个路人连续 2 局都是你的队友", "The same stranger is your teammate two games in a row"),
    ("hx_fifteen_day", PRM, "一日十五局", "Fifteen in a Day", "同一天打满 15 局", "Play 15 games in one day"),
    ("hx_seven_for_seven", GLD, "七天不落", "Seven for Seven", "连续 7 天每天至少赢 1 局", "Win at least one game every day for 7 days"),
    ("hx_new_year", GLD, "新年第一胜", "First Win of the Year", "1 月 1 日获胜", "Win on January 1"),
    ("hx_halloween", SIL, "万圣夜", "Halloween Night", "10 月 31 日 18:00 以后结束的对局获胜", "Win a game ending after 18:00 on October 31"),
    ("hx_christmas", SIL, "圣诞裁缝", "Christmas Tailor", "12 月 25 日打满 3 局", "Play 3 games on December 25"),
    ("hx_spring_eve", GLD, "年夜饭局", "New Year's Eve Game", "农历除夕 20:00 以后获胜", "Win after 20:00 on Lunar New Year's Eve"),
    ("hx_friday13", SIL, "黑色星期五", "Friday the 13th", "13 号又是周五，0 死获胜", "Win with no deaths on a Friday the 13th"),
    ("hx_sunrise", SIL, "看日出", "Watched the Sunrise", "05:00 到 06:30 之间结束的对局获胜", "Win a game ending between 05:00 and 06:30"),
    ("hx_lunch", SIL, "午休局", "Lunch Break", "12:00 到 13:00 之间开始并结束，且获胜", "Win a game that starts and ends between 12:00 and 13:00"),
    ("hx_leap_day", PRM, "闰日", "Leap Day", "2 月 29 日获胜", "Win on February 29"),
    ("hx_six_same", GLD, "六个一样", "Six of a Kind", "结算时 6 个装备栏是同一件装备", "End the game with the same item in all six slots"),
    ("hx_barefoot", SIL, "赤脚大仙", "Barefoot", "峡谷 25 分钟以上、6 格满却没有鞋，并获胜", "Win a 25+ minute Rift game with six items and no boots"),
    ("hx_music_5h", GLD, "循环播放", "On Repeat", "一天里实际播放配乐 5 小时以上", "Play 5+ hours of music in one day"),
    ("hx_fated", SIL, "命中注定", "Fated", "连续 3 天抽到同一张塔罗主牌", "Draw the same major arcana three days in a row"),
    ("hx_midnight_tarot", SIL, "夜读塔罗", "Midnight Reading", "00:00 到 04:00 之间抽塔罗", "Draw tarot between 00:00 and 04:00"),
    ("hx_long_shot", GLD, "以小博双", "Long Shot", "“双冠”盘只押 10 就押中", "Win a Double Crown bet with a 10-coin stake"),
    ("hx_rags_riches", PRM, "白手起家", "Rags to Riches", "余额曾经不超过 10，之后没有欠款时回到 2,000 以上", "Get back to 2,000+ with no debt after dropping to 10 or less"),
    ("hx_net_zero", SIL, "白打工", "Net Zero", "一局三个盘口都压、没有退还，三盘合计正好不赚不赔", "Bet on all three markets with no refund and break exactly even"),
]

# (id, 档位, 隐藏, 中文, English, 中文说明, English 说明)
TX = [
    ("tx_ten_day_pact", SIL, False, "十日之约", "Ten-Day Pact", "和同一个好友在 10 个不同的天各赢至少 1 局", "Win with the same friend on 10 different days"),
    ("tx_every_lane", GLD, False, "五路齐全", "Every Lane Covered", "五黑，五个人位置各不相同，并获胜", "Win a five-stack covering all five positions"),
    ("tx_two_pentas_night", PRM, False, "双五杀之夜", "Night of Two Pentas", "同一天的组队局里两个不同的开黑成员各拿过五杀", "Two different party members get pentakills on the same day"),
    ("tx_hundred_days", PRM, False, "百日同行", "Hundred Days Together", "和某个好友一起玩过 100 个不同的天", "Play with a friend on 100 different days"),
    ("tx_rotating_captain", GLD, False, "轮值队长", "Rotating Captain", "同一天的组队局里 3 个不同的开黑成员各拿过 MVP", "Three different party members are MVP on the same day"),
    ("tx_first_collab", SIL, False, "初次合作", "First Collaboration", "和新好友的第一局组排就获胜", "Win your first game with a new friend"),
    ("tx_all_friends_day", GLD, False, "全员到齐", "Everyone Showed Up", "一天内和 4 个以上不同的好友各组排过", "Play with 4+ different friends in one day"),
    ("tx_convoy8", GLD, False, "八连胜车队", "Eight-Win Convoy", "同一组开黑成员连胜 8 局", "The same party wins eight in a row"),
    ("tx_map_control", GLD, False, "全图资源", "Map Control", "同一局开黑成员合计拿下大龙、远古、先锋和 4 条以上元素龙", "Your party takes Baron, Elder, Herald and 4+ drakes in one game"),
    ("tx_valentine", SIL, True, "情人节双排", "Valentine Duo", "2 月 14 日双排获胜", "Win a duo game on February 14"),
    ("tx_copy_paste", PRM, True, "复制粘贴", "Copy Paste", "五黑五个人 K/D/A 完全相同（至少 1 杀）", "All five party members finish with the same K/D/A (1+ kills)"),
    ("tx_golden_five", PRM, True, "金身五黑", "Golden Five", "五黑全员 0 死获胜", "Win a five-stack where nobody dies"),
    ("tx_penta_interrupted", GLD, True, "抢五杀", "Penta Interrupted", "好友四杀后 10 秒内你抢走了下一个人头", "Take the next kill within 10 seconds of a friend's quadra kill"),
    ("tx_five_supports", GLD, True, "五辅助", "Five Supports", "五黑，五个人用的都是辅助英雄", "A five-stack where every champion is a support"),
    ("tx_five_marksmen", GLD, True, "五射手", "Five Marksmen", "五黑，五个人用的都是射手英雄", "A five-stack where every champion is a marksman"),
    ("tx_misery_convoy", SIL, True, "难兄难弟车队", "Misery Convoy", "同一组开黑成员连败 10 局", "The same party loses ten in a row"),
    ("tx_all_nighter", GLD, True, "通宵五黑", "All-Nighter Five", "五黑在 02:00 到 05:00 之间开局并获胜", "Win a five-stack started between 02:00 and 05:00"),
    ("tx_marathon_session", GLD, True, "车轮战", "Marathon Session", "一天打满 15 局组队局", "Play 15 party games in one day"),
    ("tx_avengers", GLD, True, "复仇者联盟", "Avengers", "一局里 5 次以上：开黑成员阵亡后 10 秒内，另一个开黑成员击杀了凶手", "Five times in one game, a party member avenges another within 10 seconds"),
]

IDS = tuple(r[0] for r in HX) + tuple(r[0] for r in TX)



# =====================================================================================================
# P4b 判定
# =====================================================================================================
import datetime as _dt  # noqa: E402
import time as _time  # noqa: E402

from . import titles as T  # noqa: E402

POSITIONS = T.POSITIONS

# 农历除夕（春节前一天），2027–2036；表外年份不触发
LUNAR_EVE = {
    2027: "2027-02-05", 2028: "2028-01-25", 2029: "2029-02-12", 2030: "2030-02-02", 2031: "2031-01-22",
    2032: "2032-02-10", 2033: "2033-01-30", 2034: "2034-02-18", 2035: "2035-02-07", 2036: "2036-01-27",
}

# "鞋"：items.json 的 categories 含 "Boots"。configure(items=…) 用缓存的 items.json 覆盖；没有时用这张内置表
BOOTS_DEFAULT = frozenset({1001, 2422, 3005, 3006, 3009, 3010, 3013, 3020, 3047, 3111, 3117, 3158,
                           3170, 3171, 3172, 3173, 3174, 3175, 3176})
_CFG = {"champs": None, "boots": BOOTS_DEFAULT}


def configure(champs=None, items=None) -> None:
    """P4c 接线：champs = champs.Catalog（五辅助 / 五射手看主标签）；items = items.json 的列表（判断"鞋"）。"""
    if champs is not None:
        _CFG["champs"] = champs
    if items is not None:
        boots = {int(i["id"]) for i in items if isinstance(i, dict) and isinstance(i.get("id"), int)
                 and "Boots" in (i.get("categories") or [])}
        _CFG["boots"] = frozenset(boots) or BOOTS_DEFAULT


# ---------------------------------------------------------------- 小工具
def end_t(g) -> float:
    return T.end_t(g)


def start_t(g) -> float:
    """开局时间 = 结束时间 − 时长。"""
    return end_t(g) - max(0.0, float(getattr(g, "length", 0) or 0))


def gday(g) -> str:
    """本局所在的"天"：开局时间所在的 07:00 日。"""
    return T.day_of(start_t(g))


def _date(day: str) -> _dt.date:
    return _dt.date.fromisoformat(day)


def _md(g) -> tuple:
    d = _date(gday(g))
    return d.month, d.day


def _hm(t: float) -> int:
    lt = _time.localtime(t)
    return lt.tm_hour * 60 + lt.tm_min


def _rep(g):
    return getattr(g, "_rep", None) if g is not None else None


def _pid(q) -> str:
    return T._pid_of(q) or f"k:{q.key}"


def _party(g) -> list:
    return T._party(g)


def _size(p, g) -> int:
    return T.party_size(p, g)


def _hist(st) -> list:
    return T._hist(st)


def _ctr(st, k) -> int:
    return T._ctr(st, k)


def _hx(st, g) -> dict:
    """本局之前的 hx 状态；"今天"的字段只在同一天有效（换天视为空）。"""
    hx = dict((st or {}).get("hx") or {})
    new_day = hx.get("day") != gday(g)
    for k in ("n", "party_n"):
        hx[k] = 0 if new_day else int(hx.get(k, 0) or 0)
    for k in ("roles", "pentas", "mvps", "friends"):
        hx[k] = [] if new_day else list(hx.get(k) or [])
    return hx


def _has(p, *keys) -> bool:
    return T.S(p, *keys) is not None


def _kda3(p) -> tuple:
    return p.kills, p.deaths, p.assists


def _champ_c(st, cid) -> dict:
    cc = (st or {}).get("champ_c") or {}
    return cc.get(str(int(cid or 0))) or cc.get(int(cid or 0)) or {}


def _champ_rec(st, p) -> dict:
    """本局之前在这个英雄上的记录。gate P4b 条件 2：champ_c 里没有（2.0.1 的记录找不到 cid、还留在 st["champ"][名字]）
    → 按名字回退到 2.0.1 的记录，有记录就当作已经打过。"""
    c = _champ_c(st, p.champion_id)
    if c:
        return c
    legacy = (st or {}).get("champ") or {}
    return legacy.get(p.champion) or {}


def _early_surrender(g) -> bool:
    rep = _rep(g)
    if rep is None:
        return False
    from .bets import early_surrender
    return early_surrender(rep)


def _straight(n: int) -> bool:
    d = str(int(n))
    run = 1
    for a, b in zip(d, d[1:]):
        run = run + 1 if int(b) == int(a) + 1 else 1
        if run >= 5:
            return True
    return False


def _my_bets(g, p) -> list:
    """[(市场 dict, 我的那一行)]，只算本金 > 0 的。"""
    bets = getattr(g, "bets", None) if g is not None else None
    me = T._pid_of(p)
    out = []
    for m in (bets or {}).get("markets") or []:
        for ln in m.get("lines") or []:
            if str(ln.get("pid")) == me and int(ln.get("stake", 0) or 0) > 0:
                out.append((m, ln))
    return out


def _long_shot(p, g, st) -> bool:
    for m, ln in _my_bets(g, p):
        if (m.get("id") == "both" and int(ln["stake"]) == 10 and not m.get("refund")
                and T._pid_of(p) in [str(w) for w in (m.get("winners") or [])]):
            return True
    return False


def _net_zero(p, g, st) -> bool:
    mb = _my_bets(g, p)
    return (len({m.get("id") for m, _ in mb}) == 3 and not any(m.get("refund") or m.get("void") for m, _ in mb)
            and sum(int(ln.get("delta", 0) or 0) for _, ln in mb) == 0)


# ---------------------------------------------------------------- B.12.4 hx_*（每局）
def _date_kd(p, g, st):
    m, d = _md(g)
    return p.kills == m and p.deaths == d


def _stairs(p, g, st):
    k, d, a = _kda3(p)
    return min(k, d, a) >= 3 and ((d - k == 1 and a - d == 1) or (k - d == 1 and d - a == 1))


def _mirror(p, g, st):
    h = _hist(st)
    return bool(h) and _kda3(p) != (0, 0, 0) and list(h[-1].get("kda") or []) == list(_kda3(p))


def _six_same(p, g, st):
    it = list(p.items or [])[:6]
    return len(it) == 6 and it[0] > 0 and len(set(it)) == 1


def _barefoot(p, g, st):
    it = list(p.items or [])[:6]
    return (bool(g and g.rift) and g.length >= 1500 and p.win and len(it) == 6 and all(x > 0 for x in it)
            and not any(x in _CFG["boots"] for x in it))


def _debut_penta(p, g, st):
    return p.pentas >= 1 and int(_champ_rec(st, p).get("games", 0) or 0) == 0


def _beginners_luck(p, g, st):
    c = _champ_rec(st, p)
    return p.win and int(c.get("games", 0) or 0) == 2 and int(c.get("wins", 0) or 0) == 2


def _auto_only(p, g, st):
    return (p.win and g is not None and g.length >= 900 and _has(p, "SPELL1_CAST")
            and T.s0(p, "SPELL1_CAST") + T.s0(p, "SPELL2_CAST") + T.s0(p, "SPELL3_CAST") <= 10)


def _summ_none(p, g, st):
    return (p.win and g is not None and g.length >= 1200 and _has(p, "SUMMON_SPELL1_CAST") and _has(p, "SUMMON_SPELL2_CAST")
            and T.s0(p, "SUMMON_SPELL1_CAST") + T.s0(p, "SUMMON_SPELL2_CAST") == 0)


def _back_from_dead(p, g, st):
    return p.win and int(p.tl.get("early_deaths", 0)) >= 4 and T.kda(p) >= 3


def _blitzed(p, g, st):
    return not p.win and g is not None and 0 < g.length < 900 and not _early_surrender(g)


def _revenge(p, g, st):
    h = _hist(st)
    if g is None or not p.win or not h or h[-1].get("win"):
        return False
    enemies = {T._pid_of(q) for q in g.all if q.team != p.team} - {""}
    return bool(enemies & set(h[-1].get("enemy_pids") or []))


def _strangers(p, g) -> set:
    return {T._pid_of(q) for q in T.team(p, g) if q is not p and not q.party and T._pid_of(q)}


def _you_again(p, g, st):
    h = _hist(st)
    return bool(h) and g is not None and bool(_strangers(p, g) & set(h[-1].get("ally_pids") or []))


def _five_roles_day(p, g, st):
    hx = _hx(st, g)
    return bool(p.pos) and set(POSITIONS) <= set(hx["roles"]) | {p.pos}


def _seven(p, g, st):
    if not p.win:
        return False
    d = _date(gday(g))
    wd = set(_hx(st, g).get("win_days") or [])
    return all((d - _dt.timedelta(days=i)).isoformat() in wd for i in range(1, 7))


def _christmas(p, g, st):
    return _md(g) == (12, 25) and int(_hx(st, g)["n"]) + 1 >= 3


def _spring_eve(p, g, st):
    if not p.win:
        return False
    day = gday(g)
    if LUNAR_EVE.get(_date(day).year) != day:
        return False
    hm = _hm(start_t(g))
    return hm >= 20 * 60 or hm < 7 * 60           # 除夕 20:00 至次日 07:00


def _friday13(p, g, st):
    d = _date(gday(g))
    return p.win and p.deaths == 0 and d.day == 13 and d.weekday() == 4


def _halloween(p, g, st):
    lt = _time.localtime(end_t(g))
    return p.win and (lt.tm_mon, lt.tm_mday) == (10, 31) and lt.tm_hour >= 18


def _sunrise(p, g, st):
    hm = _hm(end_t(g))
    return p.win and 5 * 60 <= hm <= 6 * 60 + 30


def _lunch(p, g, st):
    s, e = start_t(g), end_t(g)
    same = _time.localtime(s)[:3] == _time.localtime(e)[:3]
    return p.win and same and _hm(s) >= 12 * 60 and _hm(e) <= 13 * 60


HX_SPECIAL = {
    "hx_date_kd": _date_kd,
    "hx_pi": lambda p, g, st: _kda3(p) == (3, 1, 4),
    "hx_123": lambda p, g, st: _kda3(p) == (1, 2, 3),
    "hx_stairs": _stairs,
    "hx_zero_dmg_win": lambda p, g, st: p.win and g is not None and g.length >= 900 and p.damage < 1000,
    "hx_mirror_self": _mirror,
    "hx_exact_gold": lambda p, g, st: p.gold >= 5000 and round(p.gold) % 1000 == 0,
    "hx_cs_66": lambda p, g, st: round(p.cs) in (66, 166, 266, 366),
    "hx_straight": lambda p, g, st: _straight(round(p.damage)),
    "hx_do_no_harm": lambda p, g, st: p.heal_team > p.damage and p.heal_team >= 10000,
    "hx_punching_bag": lambda p, g, st: p.damage >= 1000 and p.taken >= 10 * p.damage,
    "hx_kills_40": lambda p, g, st: p.kills >= 40,
    "hx_assists_50": lambda p, g, st: p.assists >= 50,
    "hx_deaths20_win": lambda p, g, st: p.deaths >= 20 and p.win,
    "hx_dmg_150k": lambda p, g, st: p.damage >= 150_000,
    "hx_cs_500": lambda p, g, st: p.cs >= 500,
    "hx_vision_200": lambda p, g, st: p.vision >= 200,
    "hx_taken_150k": lambda p, g, st: p.taken >= 150_000,
    "hx_gold_40k": lambda p, g, st: p.gold >= 40_000,
    "hx_crit_3000": lambda p, g, st: T.s0(p, "LARGEST_CRITICAL_STRIKE") >= 3000,
    "hx_shield_50k": lambda p, g, st: p.shield_team >= 50_000,
    "hx_heal_80k": lambda p, g, st: p.heal_team >= 80_000,
    "hx_flawless_penta": lambda p, g, st: p.pentas >= 1 and p.deaths == 0,
    "hx_support_penta": lambda p, g, st: p.pentas >= 1 and p.pos == "UTILITY",
    "hx_debut_penta": _debut_penta,
    "hx_stole_lost": lambda p, g, st: int(p.tl.get("baron_steals", 0)) >= 1 and not p.win,
    "hx_elder_heist": lambda p, g, st: int(p.tl.get("elder_steals", 0)) >= 1,
    "hx_dragonslayer": lambda p, g, st: int(p.tl.get("drakes", 0)) + int(p.tl.get("elders", 0)) >= 4,
    "hx_solo_baron": lambda p, g, st: int(p.tl.get("solo_barons", 0)) >= 1,
    "hx_early_brick": lambda p, g, st: bool(p.tl.get("first_tower")) and float(p.tl.get("first_tower_t") or 1e9) <= 300,
    "hx_auto_only": _auto_only,
    "hx_summ_none": _summ_none,
    "hx_penta_no_ult": lambda p, g, st: p.pentas >= 1 and _has(p, "SPELL4_CAST") and T.s0(p, "SPELL4_CAST") == 0,
    "hx_blink_blink": lambda p, g, st: T.flash_casts(p) >= 12,
    "hx_give_take": lambda p, g, st: bool(p.tl.get("fb")) and bool(p.tl.get("second_victim")),
    "hx_back_from_dead": _back_from_dead,
    "hx_blitzed": _blitzed,
    "hx_ninety": lambda p, g, st: g is not None and g.length >= 75 * 60,
    "hx_one_trick10": lambda p, g, st: len(_hist(st)) >= 9 and all(h.get("champ") == p.champion for h in _hist(st)[-9:]),
    "hx_mvp5_row": lambda p, g, st: p.mvp and len(_hist(st)) >= 4 and all(h.get("mvp") for h in _hist(st)[-4:]),
    "hx_streak_20": lambda p, g, st: p.win and _ctr(st, "cur_win_streak") + 1 >= 20,
    "hx_lstreak_10": lambda p, g, st: not p.win and _ctr(st, "cur_lose_streak") + 1 >= 10,
    "hx_tide_turns": lambda p, g, st: p.win and _ctr(st, "cur_lose_streak") >= 10,
    "hx_five_roles_day": _five_roles_day,
    "hx_beginners_luck": _beginners_luck,
    "hx_revenge": _revenge,
    "hx_you_again": _you_again,
    "hx_fifteen_day": lambda p, g, st: int(_hx(st, g)["n"]) + 1 >= 15,
    "hx_seven_for_seven": _seven,
    "hx_new_year": lambda p, g, st: p.win and _md(g) == (1, 1),
    "hx_halloween": _halloween,
    "hx_christmas": _christmas,
    "hx_spring_eve": _spring_eve,
    "hx_friday13": _friday13,
    "hx_sunrise": _sunrise,
    "hx_lunch": _lunch,
    "hx_leap_day": lambda p, g, st: p.win and _md(g) == (2, 29),
    "hx_six_same": _six_same,
    "hx_barefoot": _barefoot,
    "hx_long_shot": _long_shot,
    "hx_net_zero": _net_zero,
}


# ---------------------------------------------------------------- B.13.7 tx_*（每局，只在组队局）
def _members(p, g) -> list:
    return _party(g) if _size(p, g) else []


def _others(p, g) -> list:
    return [q for q in _members(p, g) if q is not p]


def _convoy_key(p, g) -> str:
    return "|".join(sorted(_pid(q) for q in _members(p, g)))


def _ten_day_pact(p, g, st):
    if not p.win or not _size(p, g):
        return False
    pact, day = _hx(st, g).get("pact") or {}, gday(g)
    return any(len(set(pact.get(_pid(q)) or []) | {day}) >= 10 for q in _others(p, g))


def _every_lane(p, g, st):
    ms = _members(p, g)
    return p.win and len(ms) == 5 and {q.pos for q in ms} == set(POSITIONS)


def _today_union(p, g, st, key, pred, need) -> bool:
    if not _size(p, g):
        return False
    now = {_pid(q) for q in _members(p, g) if pred(q)}
    return bool(now) and len(set(_hx(st, g)[key]) | now) >= need


def _first_collab(p, g, st):
    met = set(_hx(st, g).get("met") or [])
    return p.win and any(_pid(q) not in met for q in _others(p, g))


def _all_friends_day(p, g, st):
    if not _size(p, g):
        return False
    before = set(_hx(st, g)["friends"])
    return len(before) < 4 <= len(before | {_pid(q) for q in _others(p, g)})


def _convoy(win: bool, need: int):
    def fn(p, g, st):
        if not _size(p, g) or bool(p.win) != win:
            return False
        c = _hx(st, g).get("convoy") or {}
        return c.get("key") == _convoy_key(p, g) and int(c.get("w" if win else "l", 0) or 0) + 1 >= need
    return fn


def _map_control(p, g, st):
    ms = _members(p, g)
    tot = lambda k: sum(int(q.tl.get(k, 0)) for q in ms)       # noqa: E731
    return bool(ms) and tot("barons") >= 1 and tot("elders") >= 1 and tot("heralds") >= 1 and tot("drakes") >= 4


def _five_tag(tag: str):
    def fn(p, g, st):
        cat = _CFG["champs"]
        ms = _members(p, g)
        return cat is not None and len(ms) == 5 and all(cat.primary(int(q.champion_id or 0)) == tag
                                                        for q in ms if q.champion_id) and all(q.champion_id for q in ms)
    return fn


def _all_nighter(p, g, st):
    return p.win and _size(p, g) == 5 and 2 * 60 <= _hm(start_t(g)) < 5 * 60


def _penta_interrupted(p, g, st):
    rep = _rep(g)
    if rep is None or not _size(p, g):
        return False
    others = {id(q) for q in _others(p, g)}
    kills = sorted((e for e in (rep.kills_ev or []) if e[2] is not None and e[2].team != p.team), key=lambda e: e[0])
    for t, q, n in rep.multi_ev or []:
        if n != 4 or id(q) not in others:
            continue
        nxt = next((e for e in kills if e[0] > t), None)
        if nxt is not None and nxt[0] - t <= 10 and nxt[1] is p:
            return True
    return False


def _avengers(p, g, st):
    rep = _rep(g)
    if rep is None or not _size(p, g):
        return False
    ms = {id(q) for q in _members(p, g)}
    ev = list(rep.kills_ev or [])
    by_victim: dict = {}                     # 被开黑成员击杀的人 → [(时间, 击杀者)]（P4c：避免逐对比较）
    for t2, k2, v2 in ev:
        if k2 is not None and v2 is not None and id(k2) in ms:
            by_victim.setdefault(id(v2), []).append((t2, k2))
    n = 0
    for t, killer, victim in ev:
        if victim is None or id(victim) not in ms or killer is None or killer.team == p.team:
            continue
        if any(k2 is not victim and 0 <= t2 - t <= 10 for t2, k2 in by_victim.get(id(killer), ())):
            n += 1
    return n >= 5


TX_SPECIAL = {
    "tx_ten_day_pact": _ten_day_pact,
    "tx_every_lane": _every_lane,
    "tx_two_pentas_night": lambda p, g, st: _today_union(p, g, st, "pentas", lambda q: q.pentas >= 1, 2),
    "tx_rotating_captain": lambda p, g, st: _today_union(p, g, st, "mvps", lambda q: q.mvp, 3),
    "tx_first_collab": _first_collab,
    "tx_all_friends_day": _all_friends_day,
    "tx_convoy8": _convoy(True, 8),
    "tx_map_control": _map_control,
    "tx_valentine": lambda p, g, st: p.win and _size(p, g) == 2 and _md(g) == (2, 14),
    "tx_copy_paste": lambda p, g, st: (_size(p, g) == 5 and p.kills >= 1
                                       and len({_kda3(q) for q in _members(p, g)}) == 1),
    "tx_golden_five": lambda p, g, st: p.win and _size(p, g) == 5 and all(q.deaths == 0 for q in _members(p, g)),
    "tx_penta_interrupted": _penta_interrupted,
    "tx_five_supports": _five_tag("support"),
    "tx_five_marksmen": _five_tag("marksman"),
    "tx_misery_convoy": _convoy(False, 10),
    "tx_all_nighter": _all_nighter,
    "tx_marathon_session": lambda p, g, st: bool(_size(p, g)) and int(_hx(st, g)["party_n"]) + 1 >= 15,
    "tx_avengers": _avengers,
}

SPECIAL = {**HX_SPECIAL, **TX_SPECIAL}


# ---------------------------------------------------------------- META（绝对值；ctx["coins"] = Coins.meta_view()）
def _coin(ctx, k) -> int:
    return T._coin(ctx, k)


META = {
    "hx_music_5h": lambda st, ctx: int(_coin(ctx, "music_today_sec") >= 5 * 3600),
    "hx_fated": lambda st, ctx: int(_coin(ctx, "tarot_fated") >= 1),
    "hx_midnight_tarot": lambda st, ctx: int(_coin(ctx, "tarot_midnight") >= 1),
    "hx_rags_riches": lambda st, ctx: int(_coin(ctx, "rags") >= 1),
    "tx_hundred_days": lambda st, ctx: int(T._duo_max(ctx, lambda d: len(d.get("days") or [])) >= 100),
}

CHECKS = {**{k: ("SPECIAL", v) for k, v in SPECIAL.items()}, **{k: ("META", v) for k, v in META.items()}}


# ---------------------------------------------------------------- 状态（P4c 接线）
HX_PACT_MAX, HX_MET_MAX = 64, 1000


def hist_fields(p, g) -> dict:
    """P4c 往 st["hist"] 追加本局时，在 B.0.4 的字段之外加上这几个（不存 puuid，只存 pid）。"""
    return {"kda": list(_kda3(p)),
            "enemy_pids": sorted({T._pid_of(q) for q in (g.all if g is not None else []) if q.team != p.team} - {""}),
            "ally_pids": sorted(_strangers(p, g)) if g is not None else []}


def advance(st, p, g) -> dict:
    """本局记完之后 st["hx"] 的新值（纯函数，不改 st）。

    {"day": 开局所在 07:00 日, "n": 当天局数, "party_n": 当天组队局数, "roles": 当天打过的位置,
     "pentas" / "mvps": 当天组队局里拿过五杀 / MVP 的开黑成员 pid, "friends": 当天一起开黑过的 pid,
     "win_days": 最近 7 个有胜场的日子, "pact": {pid: 一起赢过的日子（最多 10 个）}（最多 64 个 pid）,
     "met": 一起开黑过的 pid（最多 1000）, "convoy": {"key": 开黑成员 pid 集合, "w": 连胜, "l": 连败}}"""
    hx = _hx(st, g)
    day = gday(g)
    out = {"day": day, "n": int(hx["n"]) + 1, "party_n": int(hx["party_n"]), "roles": list(hx["roles"]),
           "pentas": list(hx["pentas"]), "mvps": list(hx["mvps"]), "friends": list(hx["friends"]),
           "win_days": list(hx.get("win_days") or []), "pact": {k: list(v) for k, v in (hx.get("pact") or {}).items()},
           "met": list(hx.get("met") or []), "convoy": dict(hx.get("convoy") or {})}
    if p.pos and p.pos not in out["roles"]:
        out["roles"].append(p.pos)
    if p.win and day not in out["win_days"]:
        out["win_days"] = sorted(out["win_days"] + [day])[-7:]
    if _size(p, g):
        out["party_n"] += 1
        ms, others = _members(p, g), _others(p, g)
        for key, pred in (("pentas", lambda q: q.pentas >= 1), ("mvps", lambda q: q.mvp)):
            out[key] = sorted(set(out[key]) | {_pid(q) for q in ms if pred(q)})
        out["friends"] = sorted(set(out["friends"]) | {_pid(q) for q in others})
        out["met"] = (out["met"] + [x for x in sorted({_pid(q) for q in others}) if x not in out["met"]])[-HX_MET_MAX:]
        if p.win:
            for q in others:
                days = out["pact"].pop(_pid(q), [])
                out["pact"][_pid(q)] = sorted(set(days) | {day})[-10:]      # 重新插入 = 最近使用，超量丢最旧
            while len(out["pact"]) > HX_PACT_MAX:
                out["pact"].pop(next(iter(out["pact"])))
        key = _convoy_key(p, g)
        c = out["convoy"]
        same = c.get("key") == key
        out["convoy"] = {"key": key, "w": (int(c.get("w", 0)) + 1 if same else 1) if p.win else 0,
                         "l": (int(c.get("l", 0)) + 1 if same else 1) if not p.win else 0}
    return out


# ---------------------------------------------------------------- B.14.3 / B.14.4 英雄彩蛋
def _multis(p) -> int:
    return int(T.s0(p, "DOUBLE_KILLS")) + p.triples + p.quadras + p.pentas


SECRET_DEFAULT = {   # 主标签 → 默认彩蛋（achgen.TAG_RULES 的说明文字）
    "marksman": lambda p, g: (p.quadras >= 1 or p.pentas >= 1) and p.deaths == 0 and p.win,
    "mage": lambda p, g: T.s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS") >= 70_000,
    "assassin": lambda p, g: p.kills >= 15 and p.deaths == 0,
    "fighter": lambda p, g: p.damage >= 45_000 and p.taken >= 45_000 and p.win,
    "tank": lambda p, g: p.taken + p.mitigated >= 150_000 and p.deaths <= 3 and p.win,
    "support": lambda p, g: p.assists >= 30 and p.deaths == 0,
}
SECRET_RULES = {     # champs.OVERRIDES 里的 rule 短名（achgen.SECRET_RULE_TEXT 的说明文字）
    "penta": lambda p, g: p.pentas >= 1,
    "deaths_10_win": lambda p, g: p.deaths >= 10 and p.win,
    "blind_20min_vision5_win": lambda p, g: (p.win and g is not None and g.length >= 1200
                                             and _has(p, "VISION_SCORE", "visionScore") and p.vision <= 5),
    "multi_3": lambda p, g: _multis(p) >= 3,
    "r_40": lambda p, g: T.s0(p, "SPELL4_CAST") >= 40,
    "utility_kills_12": lambda p, g: p.pos == "UTILITY" and p.kills >= 12,
    "e_60_win": lambda p, g: T.s0(p, "SPELL3_CAST") >= 60 and p.win,
    "r_10_win": lambda p, g: T.s0(p, "SPELL4_CAST") >= 10 and p.win,
    "loss_deaths_8": lambda p, g: not p.win and p.deaths >= 8,
    "kda_444": lambda p, g: _kda3(p) == (4, 4, 4),
    "gold_20k": lambda p, g: p.gold >= 20_000,
    "music_90pct": lambda p, g: (g is not None and g.length > 0
                                 and float(getattr(_rep(g), "music_sec", 0) or 0) >= 0.9 * g.length),
}


def secret_rule(cat):
    """给 achgen.champ_counts(secret_rule=…)：fn(p, g, cid) -> bool。覆盖表有 rule 用它，否则按主标签默认。"""
    from . import champs as C

    def fn(p, g, cid):
        row = cat.by_id.get(int(cid)) if hasattr(cat, "by_id") else None
        rule = ((C.OVERRIDES.get((row or {}).get("alias", "")) or {}).get("secret") or {}).get("rule")
        f = SECRET_RULES.get(rule) if rule else SECRET_DEFAULT.get(cat.primary(int(cid)))
        return bool(f and f(p, g))
    return fn
