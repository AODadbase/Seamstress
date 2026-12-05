"""手写成就：B.12.4 的 65 个 `hx_*`（个人，全部隐藏）+ B.13.7 不需要中转的 19 个 `tx_*`（组队，10 个隐藏）。

P4a 只放**数据**（id / 档位 / 是否隐藏 / 名字 / 说明），让 achgen 的 B.11 计数表、可见性规则和 id 唯一性
从第一天就是完整的；**判定函数**（`SPECIAL`，含 `LUNAR_EVE` 农历除夕表、英雄彩蛋 `SECRET_RULES`）由 P4b 填进本文件，
测试 `test_ach_hidden.py` 也在 P4b。P4b 填好之前，这 84 个成就的计数项不会增加（不会误触发）。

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

# P4b：{id: fn(p, g, st) -> bool}。P4a 留空 → 这 84 个成就暂时不会触发（不会误触发）。
SPECIAL: dict = {}
