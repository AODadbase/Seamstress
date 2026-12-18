"""称号、隐藏称号、组排称号、累计成就的定义。

- 普通称号（18 个）：按队内排名分配，每人一个、同队不重复，图鉴里一开始就能看到。
- 隐藏称号（82 个）：满足特殊条件才出现；第一次被触发时记进名人堂（谁、哪个英雄、那局数据）。
- 组排称号（100 多个，都是隐藏的）：和组排队友一起达成；第一次达成时记进名人堂（队友、那局数据）。
- 累计成就（100 多个，一部分隐藏）：按次数累计，达到门槛解锁，之后继续计数（例：格温五杀 10 次解锁，第 13 次时显示 13）。

条件函数签名：cond(p, g) -> bool。p 是 postgame.PlayerLine，g 是 postgame.GameCtx。
读不到的统计项按“没有”处理，不会误触发。
"""
from __future__ import annotations


# ---------- 小工具 ----------
def S(p, *keys):
    """原始统计项；都没有时返回 None（用于“这个数据存在才判断”的条件）。"""
    for k in keys:
        v = p.s.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def s0(p, *keys) -> float:
    v = S(p, *keys)
    return 0.0 if v is None else v


def team(p, g):
    return g.teams.get(p.team, [p])


def share(p, g, attr):
    tot = sum(getattr(q, attr) for q in team(p, g))
    return getattr(p, attr) / tot if tot > 0 else 0.0


def kp(p, g):
    tk = sum(q.kills for q in team(p, g))
    return (p.kills + p.assists) / tk if tk > 0 else 0.0


def kda(p):
    return (p.kills + p.assists) / max(1, p.deaths)


def is_top(p, group, attr):
    v = getattr(p, attr)
    return v > 0 and all(v >= getattr(q, attr) for q in group)


def is_bottom(p, group, attr):
    v = getattr(p, attr)
    return all(v <= getattr(q, attr) for q in group)


def spells(p):
    return sum(s0(p, f"SPELL{i}_CAST") for i in range(1, 5))


def full_team(p, g):
    return len(team(p, g)) >= 4


# ---------- 普通称号（按队内排名分配） ----------
# (id, icon, 中文, English, 中文说明, English description)
TITLES = [
    ("carry", "🔥", "火力核心", "Firepower Core", "队内对英雄伤害最高", "Most champion damage on the team"),
    ("tank", "🛡️", "钢铁前排", "Iron Frontline", "队内承伤（含减免）最高", "Took the most damage on the team"),
    ("healer", "💚", "战地医师", "Combat Medic", "给队友的治疗和护盾最多", "Most healing and shielding on teammates"),
    ("slayer", "🗡️", "猎杀者", "The Slayer", "队内击杀最多（至少 5 杀）", "Most kills on the team (5+)"),
    ("helper", "🤝", "助攻核心", "Playmaker", "队内助攻最多（至少 8 次）", "Most assists on the team (8+)"),
    ("rich", "💰", "富甲峡谷", "Rift Magnate", "队内经济最高", "Most gold on the team"),
    ("cc", "🧊", "控场大师", "Zone Master", "队内控制时长最长（至少 20 秒）", "Most crowd control on the team (20s+)"),
    ("wrecker", "🏗️", "推塔先锋", "Tower Crusher", "召唤师峡谷里对防御塔伤害最高", "Most turret damage (Summoner's Rift)"),
    ("eyes", "👁️", "洞察之眼", "Watchful Eye", "召唤师峡谷里视野得分最高", "Best vision score (Summoner's Rift)"),
    ("farmer", "🌾", "补刀专家", "Last-Hit Expert", "队内补刀最多", "Most CS on the team"),
    ("jungle", "🐗", "野区主宰", "Jungle Ruler", "队内打野怪最多", "Most jungle monsters on the team"),
    ("shield", "🫧", "护盾核心", "Shield Core", "给队友的护盾最多", "Most shielding on teammates"),
    ("crit", "💥", "暴击之刃", "Crit Blade", "队内单次暴击最高", "Biggest critical strike on the team"),
    ("spammer", "⌨️", "技能风暴", "Spellstorm", "队内技能释放次数最多", "Cast the most abilities on the team"),
    ("survivor", "🐢", "生存专家", "Survivor", "死亡不超过 2 次且 KDA 不错", "2 deaths or fewer with a good KDA"),
    ("courier", "📦", "冲锋在前", "Daredevil", "队内死亡最多（至少 7 次）", "Most deaths on the team (7+)"),
    ("spectator", "👻", "灰屏观战", "Spectator Mode", "队内死亡等待时间最长", "Spent the longest time dead on the team"),
    ("vibes", "🎉", "无名英雄", "Unsung Hero", "其他称号均已分配", "Every other title was already assigned"),
]

# 普通称号的打分：(分数 0~1, 是否满足门槛)
def title_scores(p, g) -> dict:
    t = team(p, g)
    mx = lambda f: max((f(q) for q in t), default=0)  # noqa: E731

    def sh(f, need=True):
        top = mx(f)
        return ((f(p) / top) if top > 0 else 0.0, need and f(p) > 0)
    return {
        "carry": sh(lambda q: q.damage),
        "tank": sh(lambda q: q.taken + q.mitigated),
        "healer": sh(lambda q: q.heal_team, p.heal_team >= 3000),
        "slayer": sh(lambda q: q.kills, p.kills >= 5),
        "helper": sh(lambda q: q.assists, p.assists >= 8),
        "rich": (sh(lambda q: q.gold)[0] * 0.95, p.gold > 0),
        "cc": sh(lambda q: q.cc, p.cc >= 20),
        "wrecker": sh(lambda q: q.turrets, g.rift and p.turrets >= 3000),
        "eyes": sh(lambda q: q.vision, g.rift and p.vision >= 20),
        "farmer": (sh(lambda q: q.cs)[0] * 0.9, p.cs >= (150 if g.rift else 60)),
        "jungle": sh(lambda q: s0(q, "NEUTRAL_MINIONS_KILLED"), s0(p, "NEUTRAL_MINIONS_KILLED") >= 60),
        "shield": (sh(lambda q: q.shield_team)[0] * 0.92, p.shield_team >= 3000),
        "crit": (sh(lambda q: s0(q, "LARGEST_CRITICAL_STRIKE"))[0] * 0.9, s0(p, "LARGEST_CRITICAL_STRIKE") >= 600),
        "spammer": (sh(spells)[0] * 0.85, spells(p) >= 200),
        "survivor": (min(1.0, kda(p) / 6) if p.deaths <= 2 else 0, p.deaths <= 2),
        "courier": sh(lambda q: q.deaths, p.deaths >= 7),
        "spectator": (sh(lambda q: s0(q, "TOTAL_TIME_SPENT_DEAD"))[0] * 0.88, s0(p, "TOTAL_TIME_SPENT_DEAD") >= 120),
    }


# ---------- 隐藏称号 ----------
# (id, icon, 中文, English, 中文条件, English condition, cond(p, g))
HIDDEN = [
    # 击杀 / 连杀
    ("penta", "🌟", "五杀传说", "Pentakill Legend", "拿下五杀", "Get a pentakill", lambda p, g: p.pentas >= 1),
    ("double_penta", "🌠", "双重五杀", "Double Penta", "一局两次五杀", "Two pentakills in one game", lambda p, g: p.pentas >= 2),
    ("so_close", "😩", "功亏一篑", "One Short", "拿了四杀但没有五杀", "Quadra kill but no penta", lambda p, g: p.quadras >= 1 and p.pentas == 0),
    ("godlike", "⚡", "超神", "Godlike", "最大连杀达到 8", "Killing spree of 8+", lambda p, g: p.spree >= 8),
    ("legendary", "👑", "无人能挡", "Legendary", "最大连杀达到 15", "Killing spree of 15+", lambda p, g: p.spree >= 15),
    ("kills_25", "☠️", "屠戮", "Massacre", "一局 25 杀以上", "25+ kills", lambda p, g: p.kills >= 25),
    ("lone_wolf", "🐺", "独行侠", "Lone Wolf", "10 杀以上但 0 助攻", "10+ kills with no assists", lambda p, g: p.kills >= 10 and p.assists == 0),
    ("kill_stealer", "🦅", "收割时机", "Opportunist", "15 杀以上但伤害占比不到 15%", "15+ kills with under 15% of team damage",
     lambda p, g: p.kills >= 15 and full_team(p, g) and share(p, g, "damage") < 0.15),
    ("bully", "😈", "宿敌克星", "Tormentor", "同一个敌人被你杀了 6 次以上", "Killed the same enemy 6+ times",
     lambda p, g: max(p.tl["kills_on"].values(), default=0) >= 6),
    ("nemesis", "🥊", "宿敌", "Nemesis", "被同一个敌人杀了 5 次以上", "Killed by the same enemy 5+ times",
     lambda p, g: max(p.tl["killed_by"].values(), default=0) >= 5),
    ("first_blood", "🩸", "第一滴血", "First Blood", "拿下一血", "Draw first blood", lambda p, g: p.tl["fb"]),
    ("fb_victim", "🎁", "首个倒下", "First to Fall", "全场第一个阵亡", "First to die in the game", lambda p, g: p.tl["fb_victim"]),
    ("early_multi", "🚀", "先声夺人", "Early Strike", "开局 5 分钟内拿下多杀", "Multi-kill in the first 5 minutes", lambda p, g: p.tl["early_multi"]),
    ("ace_finisher", "🧹", "团灭终结者", "Ace Finisher", "两次以上打出团灭的最后一击", "Finished 2+ aces", lambda p, g: p.tl["aces"] >= 2),
    # 存活 / 死亡
    ("deathless", "😇", "不死之身", "Untouchable", "0 死且击杀 + 助攻 ≥ 10", "No deaths with 10+ takedowns",
     lambda p, g: p.deaths == 0 and p.kills + p.assists >= 10),
    ("immortal", "🛐", "无懈可击", "Immortal", "0 死且击杀 + 助攻 ≥ 25", "No deaths with 25+ takedowns",
     lambda p, g: p.deaths == 0 and p.kills + p.assists >= 25),
    ("saint", "🕊️", "圣人", "Saint", "0 杀 0 死，助攻 10 次以上", "0 kills, 0 deaths, 10+ assists",
     lambda p, g: p.kills == 0 and p.deaths == 0 and p.assists >= 10),
    ("pacifist", "☮️", "和平主义者", "Pacifist", "0 杀但助攻 15 次以上", "No kills but 15+ assists", lambda p, g: p.kills == 0 and p.assists >= 15),
    ("respawn", "💀", "屡仆屡起", "Endless Respawn", "一局死亡 15 次以上", "Died 15+ times", lambda p, g: p.deaths >= 15),
    ("kda_monster", "📈", "KDA 统治", "KDA Domination", "有死亡但 KDA ≥ 15", "KDA of 15+ (with at least one death)",
     lambda p, g: p.deaths >= 1 and kda(p) >= 15),
    ("grey_screen", "🖤", "漫长等待", "Long Wait", "死亡等待超过整局的 35%", "Dead for over 35% of the game",
     lambda p, g: g.length > 0 and s0(p, "TOTAL_TIME_SPENT_DEAD") >= g.length * 0.35),
    ("long_life", "🧘", "长线存活", "Long Haul", "连续存活超过 20 分钟", "Stayed alive 20+ minutes in a row",
     lambda p, g: s0(p, "LONGEST_TIME_SPENT_LIVING") >= 1200),
    ("steady", "🐕", "稳如磐石", "Rock Steady", "第一次阵亡在 25 分钟之后", "First death after 25 minutes",
     lambda p, g: p.tl["first_death"] is not None and p.tl["first_death"] >= 1500),
    ("iron_head", "🗼", "强行越塔", "Tower Diver", "被防御塔击杀 2 次以上", "Killed by turrets 2+ times", lambda p, g: p.tl["by_turret"] >= 2),
    ("minion_food", "🐛", "倒在兵线", "Fallen to Minions", "被小兵击杀", "Killed by minions", lambda p, g: p.tl["by_minion"] >= 1),
    ("monster_snack", "🐉", "倒在野区", "Fallen to Monsters", "被野怪或史诗野怪击杀", "Killed by a monster", lambda p, g: p.tl["by_monster"] >= 1),
    ("never_give_up", "💪", "越挫越勇", "Never Give Up", "死亡 10 次以上但赢了", "Died 10+ times and still won", lambda p, g: p.deaths >= 10 and p.win),
    # 伤害
    ("one_man", "⚔️", "以一敌众", "Against the Odds", "伤害占全队 40% 以上", "40%+ of team damage",
     lambda p, g: full_team(p, g) and share(p, g, "damage") >= 0.40),
    ("tragic", "🥀", "虽败犹荣", "Tragic Hero", "输了但全场伤害第一", "Lost but had the most damage of everyone",
     lambda p, g: not p.win and is_top(p, g.all, "damage")),
    ("lone_hero", "🦸", "孤军奋战", "Last Stand", "输了但伤害、承伤都是队内第一",
     "Lost but led the team in damage and damage taken",
     lambda p, g: not p.win and full_team(p, g) and is_top(p, team(p, g), "damage") and is_top(p, team(p, g), "taken")),
    ("dmg_50k", "📢", "伤害爆发", "Damage Surge", "对英雄伤害 5 万以上", "50k+ champion damage", lambda p, g: p.damage >= 50000),
    ("dmg_100k", "☢️", "十万火力", "100K Barrage", "对英雄伤害 10 万以上", "100k+ champion damage", lambda p, g: p.damage >= 100000),
    ("true_dmg", "🎯", "真实之力", "True Power", "真实伤害占自己伤害一半以上", "Over half your damage was true damage",
     lambda p, g: p.damage >= 10000 and s0(p, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS") >= p.damage * 0.5),
    ("pure_magic", "🔮", "纯粹奥术", "Pure Arcane", "95% 以上伤害是魔法伤害", "95%+ magic damage",
     lambda p, g: p.damage >= 10000 and s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS") >= p.damage * 0.95),
    ("pure_physical", "🪓", "纯粹物理", "Pure Steel", "95% 以上伤害是物理伤害", "95%+ physical damage",
     lambda p, g: p.damage >= 10000 and s0(p, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS") >= p.damage * 0.95),
    ("one_shot", "🔪", "一击毙命", "One Shot", "单次暴击 1500 以上", "A 1500+ critical strike",
     lambda p, g: s0(p, "LARGEST_CRITICAL_STRIKE") >= 1500),
    ("carried", "🛋️", "随队取胜", "Along to Victory", "赢了但伤害占比不到 10%", "Won with under 10% of team damage",
     lambda p, g: p.win and full_team(p, g) and g.length >= 600 and share(p, g, "damage") < 0.10),
    ("tourist", "📸", "游离战场", "On the Sidelines", "伤害占比不到 8%", "Under 8% of team damage",
     lambda p, g: full_team(p, g) and g.length >= 600 and share(p, g, "damage") < 0.08),
    ("value", "🏷️", "高效输出", "Efficient Damage", "每 1 金币打出 3.5 以上伤害", "3.5+ damage per gold",
     lambda p, g: p.gold >= 5000 and p.damage / p.gold >= 3.5),
    ("gold_sink", "🕳️", "蓄而未发", "Untapped Gold", "队内经济最高但伤害最低", "Most gold on the team but the least damage",
     lambda p, g: full_team(p, g) and is_top(p, team(p, g), "gold") and is_bottom(p, team(p, g), "damage")),
    ("glass_cannon", "🥂", "玻璃大炮", "Glass Cannon", "队内伤害最高，死亡也最多", "Most damage and most deaths on the team",
     lambda p, g: full_team(p, g) and p.deaths >= 6 and is_top(p, team(p, g), "damage") and is_top(p, team(p, g), "deaths")),
    ("objective", "🏛️", "目标猎手", "Objective Hunter", "对史诗目标伤害 3 万以上", "30k+ damage to objectives",
     lambda p, g: s0(p, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES") >= 30000),
    # 承伤 / 治疗
    ("wall", "🧱", "铜墙铁壁", "The Wall", "承伤 + 减免 10 万以上", "100k+ damage taken and mitigated",
     lambda p, g: p.taken + p.mitigated >= 100000),
    ("sponge", "🧽", "伤害海绵", "Damage Sponge", "承伤 8 万以上", "80k+ damage taken", lambda p, g: p.taken >= 80000),
    ("tumbler", "🪆", "百折不倒", "Unbreakable", "承伤 6 万以上但死亡不超过 2 次", "60k+ damage taken with 2 deaths or fewer",
     lambda p, g: p.taken >= 60000 and p.deaths <= 2),
    ("paper", "📄", "前压受挫", "Hard Knocks", "承伤不到 1 万却死了 8 次以上", "Under 10k damage taken but 8+ deaths",
     lambda p, g: p.taken > 0 and p.taken < 10000 and p.deaths >= 8),
    ("fountain", "⛲", "治愈之源", "Source of Healing", "给队友治疗 + 护盾 2 万以上", "20k+ healing and shielding on teammates",
     lambda p, g: p.heal_team >= 20000),
    ("vampire", "🧛", "嗜血", "Bloodthirst", "自我治疗 3 万以上", "30k+ self-healing",
     lambda p, g: p.heal - s0(p, "TOTAL_HEAL_ON_TEAMMATES") >= 30000),
    ("bubble", "🫧", "屏障大师", "Barrier Master", "给队友护盾 1.5 万以上", "15k+ shielding on teammates",
     lambda p, g: p.shield_team >= 15000),
    # 控制
    ("time_stop", "⏸️", "时间停止", "Time Stop", "控制别人 2 分钟以上", "2+ minutes of crowd control",
     lambda p, g: p.cc >= 120),
    # 经济 / 发育
    ("tycoon", "🏦", "万贯家财", "Tycoon", "经济 2.5 万以上", "25k+ gold", lambda p, g: p.gold >= 25000),
    ("broke", "🪙", "以少胜多", "Lean Victory", "全场经济最低但赢了", "Least gold of everyone and still won",
     lambda p, g: p.win and len(g.all) >= 8 and is_bottom(p, g.all, "gold")),
    ("cs_300", "🍞", "补刀之王", "Farm Lord", "补刀 300 以上", "300+ CS", lambda p, g: p.cs >= 300),
    ("cs_10", "⏱️", "每分钟十刀", "Ten Per Minute", "15 分钟以上的对局每分钟补刀 10 个", "10 CS per minute in a 15+ min game",
     lambda p, g: g.length >= 900 and p.cs / (g.length / 60) >= 10),
    ("jungle_thief", "🦝", "反野大师", "Jungle Invader", "在敌方野区打了 30 个以上野怪", "30+ monsters in the enemy jungle",
     lambda p, g: s0(p, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE") >= 30),
    ("vegan", "🥗", "不碰兵线", "Hands Off the Wave", "召唤师峡谷 20 分钟以上补刀不到 10", "Under 10 CS in a 20+ min Rift game",
     lambda p, g: g.rift and g.length >= 1200 and S(p, "MINIONS_KILLED") is not None and p.cs < 10),
    ("speed_18", "🆙", "火速满级", "Max Level Rush", "25 分钟内到 18 级", "Level 18 within 25 minutes",
     lambda p, g: 0 < g.length < 1500 and s0(p, "LEVEL", "CHAMP_LEVEL") >= 18),
    ("level_gap", "📉", "等级落后", "Level Gap", "比队内最高等级低 4 级以上", "4+ levels below your team's highest",
     lambda p, g: max(s0(q, "LEVEL", "CHAMP_LEVEL") for q in team(p, g)) - s0(p, "LEVEL", "CHAMP_LEVEL") >= 4
     and S(p, "LEVEL", "CHAMP_LEVEL") is not None),
    # 视野
    ("ward_40", "🕯️", "布眼大师", "Ward Master", "插眼 40 个以上", "Placed 40+ wards", lambda p, g: s0(p, "WARD_PLACED") >= 40),
    ("ward_hunter", "🔦", "排眼猎手", "Ward Hunter", "排眼 15 个以上", "Cleared 15+ wards", lambda p, g: s0(p, "WARD_KILLED") >= 15),
    ("vision_100", "🔭", "全知视野", "Omniscient", "视野得分 100 以上", "Vision score of 100+", lambda p, g: p.vision >= 100),
    ("blind", "🕶️", "盲目作战", "Fighting Blind", "召唤师峡谷 20 分钟以上一个眼都没插", "No wards in a 20+ min Rift game",
     lambda p, g: g.rift and g.length >= 1200 and S(p, "WARD_PLACED") == 0),
    # 推塔 / 目标
    ("tower_10k", "🔨", "破塔者", "Tower Smasher", "对防御塔伤害 1 万以上", "10k+ turret damage", lambda p, g: p.turrets >= 10000),
    ("tower_4", "🏚️", "推塔专家", "Tower Taker", "一局摧毁 4 座以上防御塔", "Destroyed 4+ turrets", lambda p, g: s0(p, "TURRETS_KILLED") >= 4),
    ("inhib_2", "💎", "水晶杀手", "Inhibitor Hunter", "一局摧毁 2 个以上水晶", "Destroyed 2+ inhibitors", lambda p, g: s0(p, "BARRACKS_KILLED") >= 2),
    ("baron_slayer", "🐲", "大龙杀手", "Baron Slayer", "亲手击杀大龙", "Last-hit Baron Nashor", lambda p, g: p.tl["barons"] >= 1),
    ("baron_thief", "🥷", "夺龙", "Baron Snatch", "抢下大龙", "Stole Baron Nashor", lambda p, g: p.tl["baron_steals"] >= 1),
    ("dragon_thief", "🦎", "抢龙", "Dragon Steal", "抢下小龙", "Stole a dragon", lambda p, g: p.tl["dragon_steals"] >= 1),
    ("elder", "🔥", "远古龙使者", "Elder's Chosen", "亲手击杀远古龙", "Last-hit the Elder Dragon", lambda p, g: p.tl["elders"] >= 1),
    # 技能
    ("keyboard", "⌨️", "千手", "Thousand Hands", "技能释放 800 次以上", "Cast abilities 800+ times", lambda p, g: spells(p) >= 800),
    ("ult_40", "💫", "大招不断", "Ult Unbound", "大招释放 40 次以上", "Cast your ultimate 40+ times", lambda p, g: s0(p, "SPELL4_CAST") >= 40),
    ("no_ult", "🙃", "大招未出", "Ult Unused", "10 分钟以上的对局一次大招都没放", "No ultimate cast in a 10+ min game",
     lambda p, g: g.length >= 600 and S(p, "SPELL4_CAST") == 0),
    ("flash_25", "✨", "闪烁不定", "Flicker", "召唤师技能用了 25 次以上", "Used summoner spells 25+ times",
     lambda p, g: s0(p, "SUMMON_SPELL1_CAST") + s0(p, "SUMMON_SPELL2_CAST") >= 25),
    # 趣味数字
    ("lucky_7", "🍀", "幸运七", "Lucky Seven", "战绩正好 7/7/7", "Exactly 7/7/7", lambda p, g: p.kills == p.deaths == p.assists == 7),
    ("ocd", "📐", "完美对称", "Symmetry", "击杀、死亡、助攻一样多", "Same number of kills, deaths and assists",
     lambda p, g: p.kills == p.deaths == p.assists > 0 and p.kills != 7),
    ("zero", "🫥", "隐形人", "Ghost", "10 分钟以上的对局 0/0/0", "0/0/0 in a 10+ min game",
     lambda p, g: g.length >= 600 and p.kills == p.deaths == p.assists == 0),
    ("everywhere", "🌐", "全场参战", "Everywhere", "参团率 90% 以上（全队至少 20 杀）", "90%+ kill participation (20+ team kills)",
     lambda p, g: sum(q.kills for q in team(p, g)) >= 20 and kp(p, g) >= 0.9),
    ("invisible", "🫣", "下落不明", "Missing in Action", "参团率不到 20%（全队至少 20 杀）", "Under 20% kill participation (20+ team kills)",
     lambda p, g: sum(q.kills for q in team(p, g)) >= 20 and kp(p, g) < 0.2),
    # 对局走势
    ("blitz", "⚡", "速决", "Swift End", "15 分钟内获胜", "Won in under 15 minutes", lambda p, g: p.win and 0 < g.length < 900),
    ("marathon", "🏃", "鏖战之王", "War of Attrition", "45 分钟以上的对局获胜", "Won a 45+ minute game", lambda p, g: p.win and g.length >= 2700),
    ("comeback_mvp", "🔄", "逆转之星", "Comeback Star", "落后 8 个人头以上翻盘，并且是队内 MVP",
     "Team MVP in a win after being 8+ kills behind",
     lambda p, g: p.win and p.mvp and g.deficit.get(p.team, 0) >= 8),
    ("no_surrender", "🏳️", "拒绝投降", "No Surrender", "投降输了但自己 KDA ≥ 5", "Lost to a surrender with a KDA of 5+",
     lambda p, g: not p.win and bool(s0(p, "GAME_ENDED_IN_SURRENDER", "GAME_ENDED_IN_EARLY_SURRENDER")) and kda(p) >= 5),
]

# ---------- 组排称号（和组排队友一起达成；cond(party, g) -> bool，party 是我方组排成员） ----------
# 每个都是“隐藏”的：第一次达成前图鉴里只显示分类和稀有度。
def _sum(pt, attr):
    return sum(getattr(p, attr) for p in pt)


def _ssum(pt, *keys):
    return sum(s0(p, *keys) for p in pt)


def _enemies(g):
    return [p for p in g.all if p.team != g.my_team]


def _ek(g):
    return sum(p.kills for p in _enemies(g))


def _surr(pt):
    return any(s0(p, "GAME_ENDED_IN_SURRENDER", "GAME_ENDED_IN_EARLY_SURRENDER") for p in pt)


def _top_game(pt, g, attr):
    best = max(g.all, key=lambda q: getattr(q, attr), default=None)
    return best is not None and getattr(best, attr) > 0 and any(best is p for p in pt)


def _lvl(p):
    return s0(p, "LEVEL", "CHAMP_LEVEL")


def _kda_t(p):
    return (p.kills, p.deaths, p.assists)


def _common_key(pt, field, need):
    keys = set.intersection(*[{k for k, v in p.tl[field].items() if v >= need} for p in pt]) if pt else set()
    return bool(keys)


def _night():
    import time as _t
    return _t.localtime().tm_hour < 5


def _weekend():
    import time as _t
    return _t.localtime().tm_wday >= 5


PARTY_CAT = {}
PARTY_RARITY = {}


def _P(cat, rar, tid, icon, zh, en, dzh, den, cond):
    PARTY_CAT[tid] = cat
    PARTY_RARITY[tid] = rar
    return (tid, icon, zh, en, dzh, den, cond)


# B.0.12：三档稀有度（v3）。规格写的 S / G / P 与本文件已有的统计函数 S() 撞名，所以用 SIL / GLD / PRM。
SIL, GLD, PRM = "silver", "gold", "prism"
PARTY = [
    # —— 对局走势 ——
    _P("pflow", PRM, "comeback", "🔄", "大翻盘", "The Comeback", "落后 8 个人头以上后翻盘获胜", "Won after being 8+ kills behind",
       lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) >= 8),
    _P("pflow", GLD, "thrown", "🫠", "被逆转", "Reversed", "领先 8 个人头以上被翻盘", "Lost after being 8+ kills ahead",
       lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) >= 8),
    _P("pflow", PRM, "comeback_15", "🌋", "绝地翻盘", "Miracle Comeback", "落后 15 个人头以上翻盘获胜", "Won after being 15+ kills behind",
       lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) >= 15),
    _P("pflow", PRM, "throw_15", "🎢", "惨痛逆转", "Epic Collapse", "领先 15 个人头以上还输了", "Lost after being 15+ kills ahead",
       lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) >= 15),
    _P("pflow", GLD, "rollercoaster", "🎠", "过山车", "Rollercoaster", "同一局里既领先过 5 个人头，也落后过 5 个人头", "Both 5+ kills ahead and 5+ behind at some point",
       lambda pt, g: g.lead.get(g.my_team, 0) >= 5 and g.deficit.get(g.my_team, 0) >= 5),
    _P("pflow", GLD, "stomp", "🦶", "碾压局", "Stomp", "以 20 个人头以上的优势获胜", "Won by 20+ kills",
       lambda pt, g: g.my_win and g.kill_diff >= 20),
    _P("pflow", SIL, "stomped", "🥴", "大比分落败", "Heavy Defeat", "以 20 个人头以上的劣势输掉", "Lost by 20+ kills",
       lambda pt, g: not g.my_win and g.kill_diff <= -20),
    _P("pflow", SIL, "wire_to_wire", "📏", "一路领先", "Wire to Wire", "赢了，并且全程没落后过人头", "Won without ever being behind on kills",
       lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) == 0 and g.team_kills(g.my_team) >= 5),
    _P("pflow", SIL, "never_ahead", "🌫️", "从未领先", "Never Ahead", "输了，并且全程没领先过人头", "Lost without ever leading on kills",
       lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) == 0),
    _P("pflow", SIL, "photo_finish", "📸", "险胜", "Photo Finish", "赢了，人头差在 2 个以内", "Won with kills within 2 of the enemy",
       lambda pt, g: g.my_win and abs(g.kill_diff) <= 2),
    _P("pflow", SIL, "heartbreak", "💔", "惜败", "Heartbreaker", "输了，人头差在 2 个以内", "Lost with kills within 2 of the enemy",
       lambda pt, g: not g.my_win and abs(g.kill_diff) <= 2),
    _P("pflow", GLD, "kills_dont_matter", "🎯", "人头不重要", "Kills Don't Matter", "人头比敌方少 5 个以上，但赢了", "Won while 5+ kills behind at the end",
       lambda pt, g: g.my_win and g.kill_diff <= -5),
    _P("pflow", GLD, "kills_lost", "🪙", "人头占优惜败", "Kills Up, Game Lost", "人头比敌方多 5 个以上，但输了", "Lost while 5+ kills ahead at the end",
       lambda pt, g: not g.my_win and g.kill_diff >= 5),
    _P("pflow", SIL, "enemy_ff", "🏳️", "迫降", "Forced Surrender", "敌方投降，我们赢了", "Won by enemy surrender",
       lambda pt, g: g.my_win and _surr(pt)),
    _P("pflow", SIL, "early_ff", "🚪", "提前投降", "Early Surrender", "20 分钟内投降输掉", "Surrendered before 20 minutes",
       lambda pt, g: not g.my_win and _surr(pt) and g.length < 1200),
    _P("pflow", SIL, "no_ff", "🧗", "坚持到最后", "To the Bitter End", "输了也没投，打满 30 分钟以上", "Lost a 30+ minute game without surrendering",
       lambda pt, g: not g.my_win and not _surr(pt) and g.length >= 1800),
    _P("pflow", GLD, "party_speedrun", "🏎️", "组排速攻", "Squad Blitz", "15 分钟内获胜（大乱斗 13 分钟）", "Won in under 15 minutes (13 in ARAM)",
       lambda pt, g: g.my_win and 0 < g.length < (780 if g.aram else 900)),
    _P("pflow", SIL, "party_marathon", "🕰️", "组排鏖战", "Endurance Squad", "一起打了 40 分钟以上", "Played a 40+ minute game together",
       lambda pt, g: g.length >= 2400),
    _P("pflow", GLD, "marathon_win", "🏃", "马拉松冠军", "Marathon Champions", "50 分钟以上的对局获胜", "Won a 50+ minute game",
       lambda pt, g: g.my_win and g.length >= 3000),
    _P("pflow", PRM, "ultra_marathon", "⏳", "一小时之战", "The Hour War", "一起打了 60 分钟以上", "Played a 60+ minute game together",
       lambda pt, g: g.length >= 3600),
    _P("pflow", SIL, "bloodbath", "🩸", "血战", "Bloodbath", "全场加起来 100 个人头以上", "100+ total kills in the game",
       lambda pt, g: sum(p.kills for p in g.all) >= 100),
    _P("pflow", GLD, "cold_war", "🧊", "冷战", "Cold War", "20 分钟以上的对局，全场人头不到 15 个", "Under 15 total kills in a 20+ minute game",
       lambda pt, g: g.length >= 1200 and sum(p.kills for p in g.all) < 15),
    _P("pflow", GLD, "one_sided", "🧱", "单方面压制", "One-Sided", "赢了，敌方全队不到 6 个人头", "Won with the enemy under 6 kills",
       lambda pt, g: g.my_win and _ek(g) <= 5 and g.length >= 600),
    _P("pflow", PRM, "clean_sheet", "🧼", "零封", "Clean Sheet", "赢了，敌方一个人头都没拿到", "Won without the enemy getting a single kill",
       lambda pt, g: g.my_win and _ek(g) == 0 and g.length >= 600),
    # —— 击杀 ——
    _P("pkill", PRM, "penta_escort", "🎖️", "五杀护航", "Penta Escort", "组排队友里有人拿下五杀", "A party member got a pentakill",
       lambda pt, g: any(p.pentas for p in pt)),
    _P("pkill", PRM, "double_penta_party", "🌠", "双人五杀", "Twin Pentas", "两个组排队友各拿一次五杀", "Two party members each got a pentakill",
       lambda pt, g: sum(1 for p in pt if p.pentas) >= 2),
    _P("pkill", GLD, "quadra_party", "4️⃣", "四杀齐鸣", "Quadra Chorus", "两个以上组排队友拿到四杀", "Two or more party members got a quadra kill",
       lambda pt, g: sum(1 for p in pt if p.quadras or p.pentas) >= 2),
    _P("pkill", GLD, "triple_party", "3️⃣", "三杀接力", "Triple Relay", "三个以上组排队友拿到三杀", "Three or more party members got a triple kill",
       lambda pt, g: sum(1 for p in pt if p.triples or p.quadras or p.pentas) >= 3),
    _P("pkill", GLD, "ace_squad", "💣", "团灭专场", "Ace Squad", "我方打出 3 次以上团灭", "Your team aced the enemy 3+ times",
       lambda pt, g: g.aces.get(g.my_team, 0) >= 3),
    _P("pkill", PRM, "ace_6", "☄️", "全歼之师", "Annihilation Squad", "我方打出 6 次以上团灭", "Your team aced the enemy 6+ times",
       lambda pt, g: g.aces.get(g.my_team, 0) >= 6),
    _P("pkill", GLD, "twin_stars", "♊", "双子星", "Twin Stars", "两个组排队友各拿 10 杀以上", "Two party members with 10+ kills each",
       lambda pt, g: sum(1 for p in pt if p.kills >= 10) >= 2),
    _P("pkill", PRM, "triple_threat", "🔱", "三叉戟", "Triple Threat", "三个组排队友各拿 10 杀以上", "Three party members with 10+ kills each",
       lambda pt, g: sum(1 for p in pt if p.kills >= 10) >= 3),
    _P("pkill", SIL, "everyone_scores", "🍰", "人人有份", "Everyone Scores", "每位组排成员都拿了 5 杀以上", "Every party member got 5+ kills",
       lambda pt, g: all(p.kills >= 5 for p in pt)),
    _P("pkill", GLD, "party_kills_50", "⚔️", "五十斩", "Fifty Slain", "组排队友加起来 50 杀以上", "Party members got 50+ kills combined",
       lambda pt, g: _sum(pt, "kills") >= 50),
    _P("pkill", PRM, "party_kills_80", "🗡️", "八十斩", "Eighty Slain", "组排队友加起来 80 杀以上", "Party members got 80+ kills combined",
       lambda pt, g: _sum(pt, "kills") >= 80),
    _P("pkill", GLD, "kill_monopoly", "🎩", "人头垄断", "Kill Monopoly", "组排队友拿了全队 80% 以上的人头（全队 20 杀以上）", "Party got 80%+ of team kills (20+ team kills)",
       lambda pt, g: g.team_kills(g.my_team) >= 20 and len(g.teams.get(g.my_team, [])) > len(pt) and _sum(pt, "kills") >= 0.8 * g.team_kills(g.my_team)),
    _P("pkill", GLD, "one_carry", "🎒", "独力扛鼎", "Carrying the Team", "一个人的击杀是其他组排队友加起来的 3 倍以上", "One member had 3x the kills of the other party members combined",
       lambda pt, g: (lambda ks: ks[0] >= 10 and ks[0] >= 3 * max(1, sum(ks[1:])))(sorted((p.kills for p in pt), reverse=True))),
    _P("pkill", SIL, "fb_party", "🩸", "一血抢跑", "First Blood Squad", "组排队友拿下一血", "A party member drew first blood",
       lambda pt, g: any(p.tl["fb"] for p in pt)),
    _P("pkill", SIL, "fb_gift_party", "🎁", "一血失守", "First Blood Conceded", "组排队友是全场第一个阵亡的", "A party member was the first to die",
       lambda pt, g: any(p.tl["fb_victim"] for p in pt)),
    _P("pkill", GLD, "spree_relay", "🔥", "连杀接力", "Spree Relay", "两个组排队友各打出 5 连杀以上", "Two party members each had a 5+ killing spree",
       lambda pt, g: sum(1 for p in pt if p.spree >= 5) >= 2),
    _P("pkill", GLD, "godlike_escort", "⚡", "超神护航", "Godlike Escort", "组排队友打出 8 连杀以上", "A party member had an 8+ killing spree",
       lambda pt, g: any(p.spree >= 8 for p in pt)),
    _P("pkill", SIL, "assist_kings", "🤝", "助攻天团", "Assist Kings", "每位组排成员都有 15 个以上助攻", "Every party member had 15+ assists",
       lambda pt, g: all(p.assists >= 15 for p in pt)),
    _P("pkill", GLD, "peace_win", "🕊️", "不战而胜", "Bloodless Victory", "赢了，但组排队友加起来不到 4 个人头", "Won with under 4 party kills combined",
       lambda pt, g: g.my_win and _sum(pt, "kills") <= 3 and g.length >= 900),
    _P("pkill", SIL, "mirror_kda", "🪞", "镜像", "Mirror Match", "两个组排队友的 KDA 一模一样", "Two party members ended with identical K/D/A",
       lambda pt, g: len({_kda_t(p) for p in pt}) < len(pt) and any(sum(_kda_t(p)) > 0 for p in pt)),
    _P("pkill", GLD, "even_split", "⚖️", "平分秋色", "Even Split", "组排队友击杀数都在 5 杀以上，而且相差不超过 1", "Every party member got 5+ kills, all within 1 of each other",
       lambda pt, g: min(p.kills for p in pt) >= 5 and max(p.kills for p in pt) - min(p.kills for p in pt) <= 1),
    _P("pkill", GLD, "shared_victim", "🎯", "集火目标", "Shared Target", "同一个敌人被每个组排队友都杀了 2 次以上", "Every party member killed the same enemy 2+ times",
       lambda pt, g: _common_key(pt, "kills_on", 2)),
    _P("pkill", SIL, "greedy_squad", "🍖", "人头优先", "Kill-Hungry", "每位组排成员击杀都比助攻多", "Every party member had more kills than assists",
       lambda pt, g: all(p.kills > p.assists for p in pt) and _sum(pt, "kills") >= 10),
    _P("pkill", SIL, "support_squad", "💐", "辅助天团", "Support Squad", "每位组排成员助攻都是击杀的两倍以上（10 助攻以上）", "Every party member had 2x assists vs kills (10+ assists)",
       lambda pt, g: all(p.assists >= 10 and p.assists >= 2 * p.kills for p in pt)),
    # —— 生存 ——
    _P("plife", GLD, "iron_squad", "🛡️", "铁桶阵", "Iron Squad", "赢了，并且每位组排成员都没超过 2 次死亡", "Won with every party member at 2 deaths or fewer",
       lambda pt, g: g.my_win and all(p.deaths <= 2 for p in pt)),
    _P("plife", PRM, "deathless_party", "😇", "全员不死", "No One Dies", "每位组排成员都是 0 死", "Every party member finished with 0 deaths",
       lambda pt, g: all(p.deaths == 0 for p in pt) and g.length >= 600),
    _P("plife", GLD, "immortal_duo", "👼", "不死二人组", "Immortal Duo", "两个组排队友都 0 死且击杀 + 助攻 ≥ 10", "Two party members with 0 deaths and 10+ takedowns",
       lambda pt, g: sum(1 for p in pt if p.deaths == 0 and p.kills + p.assists >= 10) >= 2),
    _P("plife", SIL, "feed_squad", "🍗", "代价高昂", "Costly Game", "组排成员加起来死了 30 次以上", "Party members died 30+ times combined",
       lambda pt, g: _sum(pt, "deaths") >= 30),
    _P("plife", GLD, "grey_party", "⚰️", "集体灰屏", "Shared Grey Screen", "组排成员加起来死了 45 次以上", "Party members died 45+ times combined",
       lambda pt, g: _sum(pt, "deaths") >= 45),
    _P("plife", SIL, "all_in_lost", "🌧️", "共渡难关", "Rough Game Together", "输了，并且每位组排成员死亡都比击杀多", "Lost with every party member dying more than killing",
       lambda pt, g: not g.my_win and all(p.deaths > p.kills for p in pt)),
    _P("plife", SIL, "same_deaths", "🔗", "同生共死", "Live and Die as One", "每位组排成员死亡次数一样（3 次以上）", "Every party member died the same number of times (3+)",
       lambda pt, g: len({p.deaths for p in pt}) == 1 and pt[0].deaths >= 3),
    _P("plife", SIL, "tower_divers", "🗼", "越塔突击队", "Dive Squad", "组排队友加起来被防御塔打死 3 次以上", "Party members died to turrets 3+ times combined",
       lambda pt, g: sum(p.tl["by_turret"] for p in pt) >= 3),
    _P("plife", GLD, "minion_snack", "🐜", "兵线失守", "Lost to Minions", "有组排队友被小兵打死", "A party member died to minions",
       lambda pt, g: any(p.tl["by_minion"] for p in pt)),
    _P("plife", GLD, "monster_snack_party", "🐗", "野区失手", "Lost to Monsters", "有组排队友被野怪打死", "A party member died to a jungle monster",
       lambda pt, g: any(p.tl["by_monster"] for p in pt)),
    _P("plife", GLD, "shared_nemesis", "👿", "共同的宿敌", "Shared Nemesis", "同一个敌人把每个组排队友都杀了 2 次以上", "The same enemy killed every party member 2+ times",
       lambda pt, g: _common_key(pt, "killed_by", 2)),
    _P("plife", SIL, "dead_time", "⌛", "漫长灰屏", "Long Grey Screen", "组排队友加起来死亡时间超过 10 分钟", "Party members spent 10+ minutes dead combined",
       lambda pt, g: _ssum(pt, "TOTAL_TIME_SPENT_DEAD") >= 600),
    _P("plife", GLD, "long_lived", "🐢", "全员长寿", "Long-Lived", "每位组排成员都有一次活了 10 分钟以上", "Every party member survived 10+ minutes in one life",
       lambda pt, g: all(s0(p, "LONGEST_TIME_SPENT_LIVING") >= 600 for p in pt)),
    # —— 输出 / 坦度 / 治疗 ——
    _P("pdmg", PRM, "dmg_sweep", "🏆", "伤害包揽", "Damage Sweep", "全场伤害前几名都是组排队友", "Party members hold the top damage spots in the game",
       lambda pt, g: len(pt) >= 2 and {id(p) for p in sorted(g.all, key=lambda q: -q.damage)[:len(pt)]} == {id(p) for p in pt}),
    _P("pdmg", SIL, "top_dmg_party", "💥", "全场火力", "Hardest Hitter", "全场伤害最高的是组排队友", "A party member dealt the most damage in the game",
       lambda pt, g: _top_game(pt, g, "damage")),
    _P("pdmg", SIL, "top_taken_party", "🧱", "全场最坚", "Biggest Wall", "全场承伤最高的是组排队友", "A party member took the most damage in the game",
       lambda pt, g: _top_game(pt, g, "taken")),
    _P("pdmg", SIL, "top_heal_party", "💚", "全场治疗", "Biggest Healer", "全场治疗最高的是组排队友", "A party member healed the most in the game",
       lambda pt, g: _top_game(pt, g, "heal")),
    _P("pdmg", GLD, "triple_crown", "👑", "三冠王", "Triple Crown", "全场伤害、承伤、治疗第一都是组排队友", "Party members top the game in damage, damage taken and healing",
       lambda pt, g: _top_game(pt, g, "damage") and _top_game(pt, g, "taken") and _top_game(pt, g, "heal")),
    _P("pdmg", GLD, "sword_shield", "🗡️", "矛与盾", "Spear and Shield", "一个组排队友队内伤害最高，另一个队内承伤最高", "One member led the team in damage, another in damage taken",
       lambda pt, g: (lambda t: any(is_top(p, t, "damage") for p in pt) and any(is_top(p, t, "taken") and not is_top(p, t, "damage") for p in pt))(team(pt[0], g))),
    _P("pdmg", SIL, "dmg_each_30k", "🔪", "人均三万", "30K Each", "每位组排成员伤害都在 3 万以上", "Every party member dealt 30,000+ damage",
       lambda pt, g: all(p.damage >= 30000 for p in pt)),
    _P("pdmg", GLD, "dmg_200k", "☢️", "二十万伤害", "200K Damage", "组排队友加起来伤害 20 万以上", "Party members dealt 200,000+ damage combined",
       lambda pt, g: _sum(pt, "damage") >= 200000),
    _P("pdmg", SIL, "sandbags", "🥊", "承伤铁军", "Damage Sponges", "组排队友加起来承伤 20 万以上", "Party members took 200,000+ damage combined",
       lambda pt, g: _sum(pt, "taken") >= 200000),
    _P("pdmg", GLD, "fortress", "🏰", "坚城", "Fortress", "组排队友加起来减免伤害 15 万以上", "Party members mitigated 150,000+ damage combined",
       lambda pt, g: _sum(pt, "mitigated") >= 150000),
    _P("pdmg", SIL, "nurses", "🩹", "医疗站", "Field Hospital", "组排队友给队友的治疗和护盾加起来 2 万以上", "Party members healed and shielded allies for 20,000+ combined",
       lambda pt, g: _sum(pt, "heal_team") >= 20000),
    _P("pdmg", GLD, "bubble_wrap", "🫧", "护盾网", "Shield Net", "组排队友给队友的护盾加起来 1.5 万以上", "Party members shielded allies for 15,000+ combined",
       lambda pt, g: _sum(pt, "shield_team") >= 15000),
    _P("pdmg", SIL, "cc_chain", "⛓️", "控制链", "CC Chain", "组排队友加起来控制时间 2 分钟以上", "Party members applied 2+ minutes of crowd control combined",
       lambda pt, g: _sum(pt, "cc") >= 120),
    _P("pdmg", GLD, "magic_and_steel", "🔮", "魔武双修", "Magic and Steel", "一个组排队友 80% 以上是魔法伤害，另一个 80% 以上是物理伤害", "One member dealt 80%+ magic damage, another 80%+ physical",
       lambda pt, g: any(p.damage >= 5000 and s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS") >= 0.8 * p.damage for p in pt)
       and any(p.damage >= 5000 and s0(p, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS") >= 0.8 * p.damage for p in pt)),
    _P("pdmg", GLD, "true_squad", "🎯", "真伤之师", "True Damage Squad", "组排队友加起来真实伤害 3 万以上", "Party members dealt 30,000+ true damage combined",
       lambda pt, g: _ssum(pt, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS") >= 30000),
    _P("pdmg", GLD, "crit_party", "🎲", "暴击时刻", "Critical Moment", "组排队友打出 2000 以上的暴击", "A party member landed a 2,000+ critical strike",
       lambda pt, g: any(s0(p, "LARGEST_CRITICAL_STRIKE") >= 2000 for p in pt)),
    _P("pdmg", SIL, "passengers", "🛋️", "队外助力", "Outside Help", "赢了，但组排队友伤害加起来不到全队 30%", "Won with the party under 30% of team damage",
       lambda pt, g: g.my_win and len(pt) >= 2 and len(g.teams.get(g.my_team, [])) >= 4
       and _sum(pt, "damage") < 0.3 * sum(q.damage for q in team(pt[0], g))),
    _P("pdmg", GLD, "carry_randoms", "🚚", "带队取胜", "Carried the Team", "赢了，组排队友（不超过 3 人）打了全队 75% 以上的伤害", "Won with a party of 3 or fewer dealing 75%+ of team damage",
       lambda pt, g: g.my_win and len(pt) <= 3 and len(g.teams.get(g.my_team, [])) >= 4
       and _sum(pt, "damage") >= 0.75 * sum(q.damage for q in team(pt[0], g))),
    # —— 推塔 / 目标 ——
    _P("pobj", GLD, "heist", "💼", "截龙行动", "Heist Crew", "我方抢下大龙或小龙", "Your team stole Baron or a dragon",
       lambda pt, g: any(p.tl["baron_steals"] or p.tl["dragon_steals"] for p in g.teams.get(g.my_team, []))),
    _P("pobj", PRM, "grand_heist", "🦹", "双龙劫", "Grand Heist", "组排队友一局抢下 2 条以上的龙（大龙 / 小龙）", "Party members stole 2+ Barons or dragons in one game",
       lambda pt, g: sum(p.tl["baron_steals"] + p.tl["dragon_steals"] for p in pt) >= 2),
    _P("pobj", SIL, "baron_party", "🐲", "大龙之师", "Baron Squad", "组排队友拿下大龙", "A party member killed Baron",
       lambda pt, g: any(p.tl["barons"] for p in pt)),
    _P("pobj", GLD, "elder_party", "🐉", "屠远古", "Elder Slayers", "组排队友拿下远古龙", "A party member killed the Elder Dragon",
       lambda pt, g: any(p.tl["elders"] for p in pt)),
    _P("pobj", SIL, "demolition", "🏚️", "攻城之师", "Siege Squad", "组排队友加起来推掉 6 座以上的塔", "Party members destroyed 6+ turrets combined",
       lambda pt, g: _sum(pt, "turrets") >= 6),
    _P("pobj", GLD, "inhib_party", "💎", "水晶破坏者", "Crystal Breakers", "组排队友加起来推掉 3 个以上水晶", "Party members destroyed 3+ inhibitors combined",
       lambda pt, g: _ssum(pt, "BARRACKS_KILLED") >= 3),
    _P("pobj", SIL, "objective_party", "🚩", "目标导向", "Objective Minded", "组排队友对目标的伤害加起来 6 万以上", "Party members dealt 60,000+ damage to objectives combined",
       lambda pt, g: _ssum(pt, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES") >= 60000),
    _P("pobj", SIL, "siege_party", "🏗️", "攻城车", "Siege Engines", "组排队友对建筑的伤害加起来 3 万以上", "Party members dealt 30,000+ damage to buildings combined",
       lambda pt, g: _ssum(pt, "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "TOTAL_DAMAGE_DEALT_TO_TURRETS") >= 30000),
    _P("pobj", GLD, "no_tower_win", "🙈", "无塔之胜", "Who Needs Towers", "赢了，但组排队友一座塔都没推", "Won without party members taking a single turret",
       lambda pt, g: g.my_win and len(pt) >= 3 and _sum(pt, "turrets") == 0 and _ssum(pt, "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "TOTAL_DAMAGE_DEALT_TO_TURRETS") > 0),
    # —— 发育 / 视野 ——
    _P("pfarm", SIL, "rich_party", "💰", "富甲一方", "Rich Squad", "每位组排成员都有 1.5 万以上金币", "Every party member earned 15,000+ gold",
       lambda pt, g: all(p.gold >= 15000 for p in pt)),
    _P("pfarm", SIL, "broke_party", "🪫", "经济困境", "Starved", "20 分钟以上的对局输了，每位组排成员金币都不到 8000", "Lost a 20+ minute game with every party member under 8,000 gold",
       lambda pt, g: not g.my_win and g.length >= 1200 and all(0 < p.gold < 8000 for p in pt)),
    _P("pfarm", SIL, "farmers", "🌾", "补刀联盟", "Farmers' Union", "组排队友加起来补刀 600 以上", "Party members got 600+ CS combined",
       lambda pt, g: _sum(pt, "cs") >= 600),
    _P("pfarm", GLD, "jungle_lords", "🌳", "野区霸主", "Jungle Lords", "组排队友加起来打了 200 个以上野怪", "Party members killed 200+ jungle monsters combined",
       lambda pt, g: _ssum(pt, "NEUTRAL_MINIONS_KILLED") >= 200),
    _P("pfarm", GLD, "invaders", "🦝", "反野突袭", "Invaders", "组排队友加起来在敌方野区打了 30 个以上野怪", "Party members killed 30+ enemy jungle monsters combined",
       lambda pt, g: _ssum(pt, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE") >= 30),
    _P("pfarm", SIL, "ward_party", "🕯️", "插眼团", "Ward Squad", "组排队友加起来插了 60 个以上的眼", "Party members placed 60+ wards combined",
       lambda pt, g: _ssum(pt, "WARD_PLACED") >= 60),
    _P("pfarm", GLD, "sweepers", "🔦", "排眼团", "Sweepers", "组排队友加起来排了 25 个以上的眼", "Party members cleared 25+ wards combined",
       lambda pt, g: _ssum(pt, "WARD_KILLED") >= 25),
    _P("pfarm", GLD, "vision_party", "🔭", "视野大师", "Vision Masters", "组排队友视野得分加起来 150 以上", "Party members had 150+ vision score combined",
       lambda pt, g: _ssum(pt, "VISION_SCORE") >= 150),
    _P("pfarm", SIL, "blind_party", "🕶️", "视野真空", "Lights Out", "峡谷 20 分钟以上，每位组排成员视野得分都不到 10", "Every party member under 10 vision score in a 20+ minute Rift game",
       lambda pt, g: g.rift and g.length >= 1200 and all(s0(p, "VISION_SCORE") < 10 for p in pt)),
    _P("pfarm", GLD, "max_level", "🎓", "全员满级", "Max Level Squad", "每位组排成员都到了 18 级", "Every party member reached level 18",
       lambda pt, g: all(_lvl(p) >= 18 for p in pt)),
    _P("pfarm", SIL, "level_sync", "🔢", "同步升级", "Level Sync", "三个以上组排队友等级一样", "Three or more party members finished at the same level",
       lambda pt, g: len(pt) >= 3 and len({_lvl(p) for p in pt}) == 1 and _lvl(pt[0]) > 0),
    # —— 阵容 / 模式 ——
    _P("pmode", PRM, "five_stack", "🖐️", "五排胜利", "Five-Stack Win", "五人组排赢了", "Won as a full five-stack",
       lambda pt, g: g.my_win and len(pt) >= 5),
    _P("pmode", SIL, "duo_win", "👯", "双排胜利", "Duo Win", "两个人双排赢了", "Won as a duo",
       lambda pt, g: g.my_win and len(pt) == 2),
    _P("pmode", SIL, "trio_win", "🍀", "三排胜利", "Trio Win", "三人组排赢了", "Won as a trio",
       lambda pt, g: g.my_win and len(pt) == 3),
    _P("pmode", GLD, "quad_win", "🀄", "四排胜利", "Quad Win", "四人组排赢了", "Won as a four-stack",
       lambda pt, g: g.my_win and len(pt) == 4),
    _P("pmode", SIL, "five_stack_loss", "🫂", "五排失利", "Five-Stack Loss", "五人组排输了", "Lost as a full five-stack",
       lambda pt, g: not g.my_win and len(pt) >= 5),
    _P("pmode", SIL, "rift_squad", "🗺️", "峡谷组排胜", "Rift Squad", "在召唤师峡谷组排获胜", "Won on Summoner's Rift with your party",
       lambda pt, g: g.my_win and g.rift),
    _P("pmode", SIL, "snowball_fight", "❄️", "雪球大战", "Snowball Fight", "大乱斗里全场人头 80 个以上", "80+ total kills in an ARAM game",
       lambda pt, g: g.aram and sum(p.kills for p in g.all) >= 80),
    _P("pmode", SIL, "urf_party", "🐟", "无限火力", "URF Party", "无限火力 / 无限乱斗组排获胜", "Won URF with your party",
       lambda pt, g: g.my_win and g.mode in ("URF", "ARURF")),
    _P("pmode", SIL, "clones", "🧬", "克隆军团", "Clone Army", "克隆大作战组排获胜", "Won One for All with your party",
       lambda pt, g: g.my_win and g.mode == "ONEFORALL"),
    _P("pmode", SIL, "arena_duo", "🏟️", "竞技场搭档", "Arena Partners", "在斗魂竞技场一起打了一局", "Played an Arena game together",
       lambda pt, g: g.mode == "CHERRY"),
    _P("pmode", SIL, "night_owls", "🦉", "深夜组排", "Night Owls", "凌晨 0 点到 5 点之间一起打完一局", "Finished a game together between midnight and 5 AM",
       lambda pt, g: _night()),
    _P("pmode", SIL, "weekend_warriors", "🎮", "周末出征", "Weekend Raid", "周末三个人以上组排获胜", "Won with a party of 3+ on a weekend",
       lambda pt, g: g.my_win and len(pt) >= 3 and _weekend()),
    # —— 趣味 ——
    _P("pfun", SIL, "mvp_party", "🌟", "MVP 在列", "MVP in the Party", "队内 MVP 是组排队友", "The team MVP was in the party",
       lambda pt, g: any(p.mvp for p in pt)),
    _P("pfun", SIL, "carried_by_random", "🦸", "路人 MVP", "Stranger MVP", "赢了，但 MVP 是路人", "Won, but the MVP wasn't in the party",
       lambda pt, g: g.my_win and not any(p.mvp for p in pt) and len(g.teams.get(g.my_team, [])) > len(pt)),
    _P("pfun", GLD, "inseparable", "🧲", "形影不离", "Inseparable", "每位组排成员参团率都在 60% 以上", "Every party member had 60%+ kill participation",
       lambda pt, g: all(g.kp(p) >= 0.6 for p in pt) and g.team_kills(g.my_team) >= 10),
    _P("pfun", PRM, "always_together", "💞", "寸步不离", "Joined at the Hip", "每位组排成员参团率都在 80% 以上", "Every party member had 80%+ kill participation",
       lambda pt, g: all(g.kp(p) >= 0.8 for p in pt) and g.team_kills(g.my_team) >= 15),
    _P("pfun", SIL, "sightseers", "📷", "各自为战", "Scattered", "每位组排成员参团率都不到 30%", "Every party member under 30% kill participation",
       lambda pt, g: g.team_kills(g.my_team) >= 10 and all(g.kp(p) < 0.3 for p in pt)),
    _P("pfun", GLD, "kda_party", "📈", "全员高 KDA", "KDA Squad", "赢了，每位组排成员 KDA 都在 5 以上", "Won with every party member at a KDA of 5+",
       lambda pt, g: g.my_win and all(kda(p) >= 5 for p in pt)),
    _P("pfun", SIL, "same_kills", "🎰", "整齐划一", "Lockstep", "每位组排成员击杀数一样（至少 3 杀）", "Every party member got the same number of kills (3+)",
       lambda pt, g: len({p.kills for p in pt}) == 1 and pt[0].kills >= 3),
    _P("pfun", GLD, "zero_hero", "🥚", "零记录", "Blank Slate", "有组排队友 0 杀 0 死 0 助攻", "A party member went 0/0/0",
       lambda pt, g: g.length >= 600 and any(p.kills == p.deaths == p.assists == 0 for p in pt)),
    _P("pfun", PRM, "lucky_sevens", "🎲", "777", "Lucky Sevens", "有组排队友正好 7 杀 7 死 7 助攻", "A party member went exactly 7/7/7",
       lambda pt, g: any(p.kills == p.deaths == p.assists == 7 for p in pt)),
    _P("pfun", SIL, "button_mashers", "⌨️", "技能洪流", "Spell Flood", "组排队友加起来放了 2000 次以上技能", "Party members cast 2,000+ abilities combined",
       lambda pt, g: sum(spells(p) for p in pt) >= 2000),
    _P("pfun", SIL, "ult_barrage", "🌀", "大招轰炸", "Ultimate Barrage", "组排队友加起来放了 60 次以上大招", "Party members cast their ultimates 60+ times combined",
       lambda pt, g: _ssum(pt, "SPELL4_CAST") >= 60),
    _P("pfun", GLD, "no_ults", "🚫", "大招沉默", "Silent Ults", "15 分钟以上的对局，每位组排成员大招都放了不到 3 次", "Every party member cast their ultimate fewer than 3 times in a 15+ minute game",
       lambda pt, g: g.length >= 900 and all(S(p, "SPELL4_CAST") is not None and s0(p, "SPELL4_CAST") < 3 for p in pt)),
]


# ---------- 累计成就 ----------
# (id, icon, 中文, English, 计数项, 门槛, 是否按英雄分开, 中文说明, English description)
# 计数项是 Hall of Fame 里每个玩家的累计数据（见 COUNTERS）；按英雄分开的会给每个英雄单独解锁（例：格温五杀 ×10）。
# 解锁后继续计数。隐藏成就解锁前只显示分类和稀有度，不显示条件和进度。
def _game_surr(p):
    return bool(s0(p, "GAME_ENDED_IN_SURRENDER", "GAME_ENDED_IN_EARLY_SURRENDER"))


# 每局给每个被记录的玩家加多少：fn(p, g) -> 数字（g 是 GameCtx，可能为 None）
COUNTERS = {
    "games": lambda p, g: 1,
    "wins": lambda p, g: int(p.win),
    "losses": lambda p, g: int(not p.win),
    "aram": lambda p, g: int(bool(g and g.aram)),
    "rift": lambda p, g: int(bool(g and g.rift)),
    "arena": lambda p, g: int(bool(g and g.mode == "CHERRY")),
    "urf": lambda p, g: int(bool(g and g.mode in ("URF", "ARURF"))),
    "party_games": lambda p, g: int(p.party),
    "party_wins": lambda p, g: int(p.party and p.win),
    "kills": lambda p, g: p.kills,
    "deaths": lambda p, g: p.deaths,
    "assists": lambda p, g: p.assists,
    "pentas": lambda p, g: p.pentas,
    "quadras": lambda p, g: p.quadras,
    "triples": lambda p, g: p.triples,
    "doubles": lambda p, g: int(s0(p, "DOUBLE_KILLS")),
    "first_bloods": lambda p, g: int(p.tl["fb"]),
    "fb_victims": lambda p, g: int(p.tl["fb_victim"]),
    "deathless": lambda p, g: int(p.deaths == 0 and bool(g and g.length >= 600)),
    "mvps": lambda p, g: int(p.mvp),
    "damage": lambda p, g: round(p.damage),
    "taken": lambda p, g: round(p.taken),
    "heal": lambda p, g: round(p.heal),
    "heal_team": lambda p, g: round(p.heal_team),
    "mitigated": lambda p, g: round(p.mitigated),
    "gold": lambda p, g: round(p.gold),
    "cs": lambda p, g: round(p.cs),
    "cc": lambda p, g: round(p.cc),
    "turrets": lambda p, g: round(p.turrets),
    "inhibs": lambda p, g: int(s0(p, "BARRACKS_KILLED")),
    "vision": lambda p, g: round(p.vision),
    "wards": lambda p, g: int(s0(p, "WARD_PLACED")),
    "ward_kills": lambda p, g: int(s0(p, "WARD_KILLED")),
    "barons": lambda p, g: p.tl["barons"],
    "baron_steals": lambda p, g: p.tl["baron_steals"],
    "dragon_steals": lambda p, g: p.tl["dragon_steals"],
    "elders": lambda p, g: p.tl["elders"],
    "aces": lambda p, g: p.tl["aces"],
    "turret_deaths": lambda p, g: p.tl["by_turret"],
    "minion_deaths": lambda p, g: p.tl["by_minion"] + p.tl["by_monster"],
    "comebacks": lambda p, g: int(p.win and g is not None and g.deficit.get(p.team, 0) >= 8),
    "thrown": lambda p, g: int(not p.win and g is not None and g.lead.get(p.team, 0) >= 8),
    "stomps": lambda p, g: int(bool(p.win and g is not None and g.kill_diff >= 20 and p.mine)),
    "surr_wins": lambda p, g: int(p.win and _game_surr(p)),
    "surr_losses": lambda p, g: int(not p.win and _game_surr(p)),
    "long_games": lambda p, g: int(bool(g and g.length >= 2400)),
    "quick_wins": lambda p, g: int(bool(p.win and g and 0 < g.length < (780 if g.aram else 900))),
    "feeds": lambda p, g: int(p.deaths >= 10),
    "kda10": lambda p, g: int(kda(p) >= 10 and p.kills + p.assists >= 10),
    "big_dmg": lambda p, g: int(p.damage >= 50000),
    "spree8": lambda p, g: int(p.spree >= 8),
    "zero_games": lambda p, g: int(p.kills == p.deaths == p.assists == 0 and bool(g and g.length >= 600)),
    "night": lambda p, g: int(__import__("time").localtime().tm_hour < 5),
    "t_carry": lambda p, g: int(p.title == "carry"),
    "t_tank": lambda p, g: int(p.title == "tank"),
    "t_healer": lambda p, g: int(p.title == "healer"),
    "t_eyes": lambda p, g: int(p.title == "eyes"),
    "t_spectator": lambda p, g: int(p.title == "spectator"),
    # B.0.2：推掉的塔数（turrets_* 族改指向它；旧的 "turrets" 是塔伤害，保留不用）
    "turret_kills": lambda p, g: int(s0(p, "TURRETS_KILLED")),
}
# 不是按局累加、由名人堂单独算的计数项：
#   hidden_titles 触发过的不同隐藏称号数 / champs 用过的不同英雄数 / party_titles 一起达成过的不同组排称号数
#   best_win_streak / best_lose_streak 最长连胜 / 连败

ACH_CAT = {}
ACH_RARITY = {}
ACH_HIDDEN = set()
ACH_CAT_NAMES = {
    "a_games": ("场次", "Games"), "a_kill": ("击杀", "Kills"), "a_fight": ("输出 / 坦度", "Damage / Tank"),
    "a_obj": ("资源 / 视野", "Objectives / Vision"), "a_flow": ("对局走势", "Game Flow"), "a_collect": ("收集", "Collection"),
    "a_champ": ("英雄专精", "Champion Mastery"), "a_fun": ("趣味", "Just for Fun"),
}


ACH_FAMILY = {}       # id -> 族（B.0.5：图标 / 归族只按这个显式字段，不从 id 字符串推）
FAMILY_META = {}      # 族 -> (分类, 图标, 计数项, 中文说明模板, English 说明模板)；B.1 加档沿用


def _A(cat, rar, aid, icon, zh, en, counter, need, dzh, den, per_champ=False, hidden=False, family=None):
    ACH_CAT[aid] = cat
    ACH_RARITY[aid] = rar
    ACH_FAMILY[aid] = family or aid
    if hidden:
        ACH_HIDDEN.add(aid)
    return (aid, icon, zh, en, counter, need, per_champ, dzh, den)


def tier_id(base: str, need: int) -> str:
    """阶梯 id（B.0.5）：`{base}_{need}`，≥10000 且整千用 k，整百万用 m。"""
    short = f"{need // 1_000_000}m" if need % 1_000_000 == 0 else f"{need // 1000}k" if need >= 10000 and need % 1000 == 0 else need
    return f"{base}_{short}"


# 以秒计的计数项：说明里的门槛写成时长（gate U4 复审非阻塞："灰屏十小时"的说明写 36,000 秒）；
# 进度条的单位由 achgen.item() 的 unit 字段带给界面（stitchwork.js qty()）
SECONDS_COUNTERS = {"dead_sec", "cc"}


def need_text(counter: str, need: int, lang: str) -> str:
    if counter not in SECONDS_COUNTERS:
        return f"{need:,}"
    if need < 3600:
        m = round(need / 60)
        return f"{m} 分钟" if lang == "zh" else f"{m} min"
    h = f"{need / 3600:.1f}".rstrip("0").rstrip(".")
    return f"{h} 小时" if lang == "zh" else f"{h} hour" + ("" if h == "1" else "s")


# 英文计数说明的单数句（2.0.3 复核 M3）：n = 1 时 "Steal Baron 1 times" 这类复数模板改用这里的句子；
# 键是复数模板原文，其余 n 照旧套模板。tests/test_copy_names.py 断言 n = 1 的英文说明里没有复数。
EN_ONE = {
    "Win {n} games": "Win a game",
    "{n} pentakills in total": "Get a pentakill",
    "{n} quadra kills in total": "Get a quadra kill",
    "{n} triple kills in total": "Get a triple kill",
    "Get first blood {n} times": "Get first blood once",
    "8+ killing spree in {n} games": "An 8+ killing spree in a game",
    "Finish {n} aces in total": "Finish an ace",
    "50,000+ champion damage in {n} games": "50,000+ champion damage in a game",
    "Kill Baron {n} times": "Kill Baron once",
    "Kill the Elder Dragon {n} times": "Kill the Elder Dragon once",
    "Steal Baron {n} times": "Steal Baron once",
    "Steal {n} dragons": "Steal a dragon",
    "Team MVP {n} times": "Be team MVP once",
    "{n} games with no deaths": "A game with no deaths",
    "KDA of 10+ in {n} games": "KDA of 10+ in a game",
    "{n} comebacks from 8+ kills behind": "A comeback from 8+ kills behind",
    "Win {n} games by 20+ kills": "Win a game by 20+ kills",
    "Win {n} games in under 15 minutes (13 in ARAM)": "Win a game in under 15 minutes (13 in ARAM)",
    "Finish {n} games between midnight and 5 AM": "Finish a game between midnight and 5 AM",
    "A 1,000+ critical strike in {n} games": "A 1,000+ critical strike in a game",
    "Take first tower {n} times": "Take first tower once",
    "{n} pentakills by your party": "A pentakill by your party",
    "{n} quadra kills by your party": "A quadra kill by your party",
    "Unseal the special achievements of {n} champions": "Unseal the special achievements of a champion",
    "Earn the signature achievement on {n} champions": "Earn the signature achievement on a champion",
    "Find {n} champion easter eggs": "Find a champion easter egg",
}


def en_count(template: str, need: int, text: str | None = None) -> str:
    """英文计数说明：need == 1 且 EN_ONE 有单数句时用它，否则 template.format(n=text 或千分位 need)。"""
    if need == 1 and template in EN_ONE:
        return EN_ONE[template]
    return template.format(n=f"{need:,}" if text is None else text)


def _tiers(cat, base, icon, counter, tiers, zh_desc, en_desc, hidden=False):
    """同一个计数项的几档成就。tiers: [(门槛, 中文名, English, 稀有度), ...]；说明里的 {n} 换成门槛。"""
    FAMILY_META.setdefault(base, (cat, icon, counter, zh_desc, en_desc))
    out = []
    for need, zh, en, rar in tiers:
        out.append(_A(cat, rar, tier_id(base, need), icon, zh, en, counter, need,
                      zh_desc.format(n=need_text(counter, need, "zh")), en_count(en_desc, need, need_text(counter, need, "en")), hidden=hidden, family=base))
    return out


ACHIEVEMENTS = [
    # —— 场次 ——
    *_tiers("a_games", "games", "🎟️", "games", [(10, "初来乍到", "Rookie", SIL), (50, "常客", "Regular", SIL), (100, "百场老兵", "Veteran", SIL),
            (300, "身经百战", "Battle-Hardened", GLD), (500, "五百场", "Five Hundred", GLD), (1000, "千场传奇", "Thousand-Game Legend", PRM)],
            "打满 {n} 局", "Play {n} games"),
    *_tiers("a_games", "wins", "🏅", "wins", [(10, "首战告捷", "First Wins", SIL), (50, "常胜将军", "Winner", SIL), (100, "百胜", "Hundred Wins", GLD),
            (300, "胜利收割机", "Victory Harvester", GLD), (500, "五百胜", "Five Hundred Wins", PRM)],
            "赢下 {n} 局", "Win {n} games"),
    *_tiers("a_games", "losses", "🌧️", "losses", [(50, "屡败屡战", "Never Quit", SIL), (200, "百折不挠", "Unbreakable Spirit", GLD)],
            "输掉 {n} 局", "Lose {n} games"),
    *_tiers("a_games", "aram", "❄️", "aram", [(50, "雪地常客", "Snow Regular", SIL), (100, "大乱斗老将", "ARAM Veteran", SIL),
            (300, "深渊老兵", "Abyss Veteran", GLD), (1000, "桥上的王", "King of the Bridge", PRM)],
            "打 {n} 局大乱斗", "Play {n} ARAM games"),
    *_tiers("a_games", "rift", "🗺️", "rift", [(50, "峡谷新人", "Rift Rookie", SIL), (100, "峡谷常客", "Rift Regular", SIL), (300, "峡谷之巅", "Rift Summit", GLD)],
            "打 {n} 局召唤师峡谷", "Play {n} Summoner's Rift games"),
    *_tiers("a_games", "arena", "🏟️", "arena", [(20, "竞技场新秀", "Arena Debut", SIL), (100, "角斗士", "Gladiator", GLD)],
            "打 {n} 局斗魂竞技场", "Play {n} Arena games"),
    *_tiers("a_games", "urf", "🐟", "urf", [(20, "火力全开", "Full Throttle", SIL)], "打 {n} 局无限火力", "Play {n} URF games"),
    *_tiers("a_games", "party", "🍻", "party_games", [(10, "组排入门", "Squad Up", SIL), (50, "组排老友", "Old Squad", SIL),
            (200, "铁血战友", "Brothers in Arms", GLD), (500, "终身战友", "Squad for Life", PRM)],
            "组排 {n} 局", "Play {n} games with a party"),
    *_tiers("a_games", "pwins", "🥂", "party_wins", [(25, "一起赢", "Win Together", SIL), (100, "黄金搭档", "Golden Partners", GLD)],
            "组排赢下 {n} 局", "Win {n} games with a party"),
    *_tiers("a_games", "streak", "🔥", "best_win_streak", [(5, "五连胜", "Five in a Row", GLD), (10, "十连胜", "Ten in a Row", PRM)],
            "连胜 {n} 局", "Win {n} games in a row"),
    *_tiers("a_games", "lstreak", "🥀", "best_lose_streak", [(5, "五连败", "Five-Game Slide", GLD)],
            "连输 {n} 局", "Lose {n} games in a row"),
    # —— 击杀 ——
    *_tiers("a_kill", "kills", "⚔️", "kills", [(100, "百人斩", "Hundred Slain", SIL), (500, "五百斩", "Five Hundred Slain", SIL),
            (1000, "千人斩", "Thousand Slain", GLD), (5000, "万夫莫敌", "Unstoppable", GLD), (10000, "万人斩", "Ten Thousand Slain", PRM)],
            "累计 {n} 次击杀", "{n} kills in total"),
    *_tiers("a_kill", "assists", "🤝", "assists", [(500, "好帮手", "Helping Hand", SIL), (2000, "助攻大师", "Assist Master", GLD),
            (10000, "万次助攻", "Ten Thousand Assists", PRM)],
            "累计 {n} 次助攻", "{n} assists in total"),
    *_tiers("a_kill", "pentas", "🌟", "pentas", [(1, "第一次五杀", "First Penta", GLD), (5, "五杀常客", "Penta Regular", GLD),
            (10, "五杀收藏家", "Penta Collector", PRM), (25, "五杀风暴", "Penta Storm", PRM), (50, "五杀至尊", "Penta Supreme", PRM)],
            "累计 {n} 次五杀", "{n} pentakills in total"),
    *_tiers("a_kill", "quadras", "4️⃣", "quadras", [(5, "四杀新手", "Quadra Rookie", SIL), (20, "四杀常客", "Quadra Regular", GLD),
            (50, "四杀大师", "Quadra Master", PRM)],
            "累计 {n} 次四杀", "{n} quadra kills in total"),
    *_tiers("a_kill", "triples", "3️⃣", "triples", [(10, "三杀新手", "Triple Rookie", SIL), (50, "三杀专家", "Triple Expert", GLD),
            (200, "三杀大师", "Triple Master", PRM)],
            "累计 {n} 次三杀", "{n} triple kills in total"),
    *_tiers("a_kill", "double", "✌️", "doubles", [(100, "双杀常客", "Double Regular", SIL), (500, "双杀大师", "Double Master", GLD)],
            "累计 {n} 次双杀", "{n} double kills in total"),
    *_tiers("a_kill", "fb", "🩸", "first_bloods", [(5, "见血", "Blood Drawn", SIL), (20, "一血猎人", "First Blood Hunter", GLD),
            (100, "一血之王", "First Blood King", PRM)],
            "拿 {n} 次一血", "Get first blood {n} times"),
    *_tiers("a_kill", "spree", "⚡", "spree8", [(10, "超神常客", "Godlike Regular", GLD), (50, "超神宗师", "Godlike Master", PRM)],
            "{n} 局打出 8 连杀以上", "8+ killing spree in {n} games"),
    *_tiers("a_kill", "aces", "🧹", "aces", [(10, "清场者", "Ace Closer", SIL), (50, "清场专家", "Cleanup Crew", GLD)],
            "累计 {n} 次打出团灭的最后一击", "Finish {n} aces in total"),
    # —— 输出 / 坦度 / 治疗 ——
    *_tiers("a_fight", "dmg", "💥", "damage", [(1_000_000, "百万伤害", "Million Damage", SIL), (5_000_000, "五百万伤害", "Five Million Damage", GLD),
            (10_000_000, "千万伤害", "Ten Million Damage", GLD), (50_000_000, "伤害至尊", "Damage Supreme", PRM)],
            "累计对英雄伤害 {n}", "{n} champion damage in total"),
    *_tiers("a_fight", "bigdmg", "☄️", "big_dmg", [(10, "五万俱乐部", "50K Club", GLD), (50, "五万常客", "50K Regular", PRM)],
            "{n} 局对英雄伤害超过 5 万", "50,000+ champion damage in {n} games"),
    *_tiers("a_fight", "taken", "🧱", "taken", [(1_000_000, "百万承伤", "Million Taken", SIL), (5_000_000, "五百万承伤", "Five Million Taken", GLD),
            (10_000_000, "人形城墙", "Living Wall", PRM)],
            "累计承伤 {n}", "{n} damage taken in total"),
    *_tiers("a_fight", "mitig", "🛡️", "mitigated", [(1_000_000, "百万减伤", "Million Mitigated", SIL), (5_000_000, "坚不可摧", "Indestructible", GLD)],
            "累计减免伤害 {n}", "{n} damage mitigated in total"),
    *_tiers("a_fight", "heal", "💚", "heal", [(500_000, "五十万治疗", "Half-Million Healing", SIL), (2_000_000, "两百万治疗", "Two Million Healing", GLD),
            (5_000_000, "生命之泉", "Fountain of Life", PRM)],
            "累计治疗 {n}", "{n} healing in total"),
    *_tiers("a_fight", "hteam", "🩹", "heal_team", [(200_000, "坚实后盾", "Team Medic", SIL), (1_000_000, "战地天使", "Field Angel", GLD)],
            "累计给队友的治疗和护盾 {n}", "{n} healing and shielding on allies in total"),
    *_tiers("a_fight", "cc", "⛓️", "cc", [(3600, "控制一小时", "An Hour of CC", SIL), (36000, "时光禁锢", "Timebinder", GLD)],
            "累计控制敌人 {n}", "{n} of crowd control in total"),
    # —— 资源 / 视野 ——
    *_tiers("a_obj", "gold", "💰", "gold", [(1_000_000, "百万富翁", "Millionaire", SIL), (5_000_000, "富可敌国", "Magnate", GLD)],
            "累计赚到 {n} 金币", "Earn {n} gold in total"),
    *_tiers("a_obj", "cs", "🌾", "cs", [(1000, "千刀", "Thousand CS", SIL), (10000, "万刀", "Ten Thousand CS", GLD), (50000, "补刀至尊", "Farming Supreme", PRM)],
            "累计补刀 {n}", "{n} CS in total"),
    *_tiers("a_obj", "turrets", "🗼", "turret_kills", [(50, "攻城兵", "Siege Soldier", SIL), (200, "攻城统领", "Siege Commander", GLD), (500, "推平一切", "Flatten Everything", PRM)],
            "累计推掉 {n} 座塔", "Destroy {n} turrets in total"),
    *_tiers("a_obj", "inhib", "💎", "inhibs", [(50, "水晶猎人", "Crystal Hunter", GLD)], "累计推掉 {n} 个水晶", "Destroy {n} inhibitors in total"),
    *_tiers("a_obj", "barons", "🐲", "barons", [(10, "大龙猎人", "Baron Stalker", SIL), (50, "大龙征服者", "Baron Conqueror", GLD)],
            "累计拿下 {n} 条大龙", "Kill Baron {n} times"),
    *_tiers("a_obj", "elders", "🐉", "elders", [(10, "远古之力", "Elder Power", GLD)], "累计拿下 {n} 条远古龙", "Kill the Elder Dragon {n} times"),
    *_tiers("a_obj", "bsteal", "🥷", "baron_steals", [(1, "虎口夺食", "The Steal", GLD), (5, "神偷", "Master Thief", PRM)],
            "抢下 {n} 次大龙", "Steal Baron {n} times"),
    *_tiers("a_obj", "dsteal", "🦹", "dragon_steals", [(1, "顺手牵龙", "Dragon Snatcher", SIL), (10, "盗龙大师", "Dragon Burglar", GLD)],
            "抢下 {n} 次小龙", "Steal {n} dragons"),
    *_tiers("a_obj", "vision", "🔭", "vision", [(1000, "明察秋毫", "Keen Eye", SIL), (5000, "全知之眼", "All-Seeing Eye", GLD)],
            "累计视野得分 {n}", "{n} vision score in total"),
    *_tiers("a_obj", "wards", "🕯️", "wards", [(500, "布眼者", "Ward Planter", SIL), (2000, "点灯人", "Lamplighter", GLD)],
            "累计插眼 {n} 个", "Place {n} wards in total"),
    *_tiers("a_obj", "wkill", "🔦", "ward_kills", [(200, "排眼专家", "Ward Sweeper", SIL)], "累计排眼 {n} 个", "Clear {n} wards in total"),
    # —— 对局走势 ——
    *_tiers("a_flow", "mvp", "👑", "mvps", [(10, "MVP 新星", "Rising MVP", SIL), (30, "MVP 常客", "MVP Regular", GLD),
            (100, "百次 MVP", "Hundred MVPs", PRM), (300, "MVP 之王", "King of MVPs", PRM)],
            "当 {n} 次队内 MVP", "Team MVP {n} times"),
    *_tiers("a_flow", "deathless", "😇", "deathless", [(3, "全身而退", "Clean Escape", SIL), (10, "不死传说", "Deathless Legend", GLD),
            (50, "永生者", "The Immortal", PRM)],
            "{n} 局零死亡", "{n} games with no deaths"),
    *_tiers("a_flow", "kda", "📈", "kda10", [(10, "KDA 大师", "KDA Master", GLD)], "{n} 局 KDA 达到 10 以上", "KDA of 10+ in {n} games"),
    *_tiers("a_flow", "comebacks", "🔄", "comebacks", [(5, "翻盘专家", "Comeback Specialist", GLD), (20, "逆转之王", "King of Comebacks", PRM)],
            "翻盘 {n} 次（落后 8 个人头以上获胜）", "{n} comebacks from 8+ kills behind"),
    *_tiers("a_flow", "thrown", "🫠", "thrown", [(5, "优势葬送", "Lead Squandered", GLD)],
            "被翻盘 {n} 次（领先 8 个人头以上输掉）", "Lose {n} games after being 8+ kills ahead"),
    *_tiers("a_flow", "stomp", "🦶", "stomps", [(10, "碾压者", "Stomper", SIL), (50, "推土机", "Bulldozer", GLD)],
            "{n} 局以 20 个人头以上的优势获胜", "Win {n} games by 20+ kills"),
    *_tiers("a_flow", "surrw", "🏳️", "surr_wins", [(20, "迫降专家", "Forcing the Surrender", SIL)], "敌方投降 {n} 次", "Enemy surrendered {n} times"),
    *_tiers("a_flow", "surrl", "🚪", "surr_losses", [(20, "提前离场", "Early Exit", SIL)], "投降输掉 {n} 局", "Surrender {n} games"),
    *_tiers("a_flow", "long", "🕰️", "long_games", [(10, "持久战专家", "Endurance Expert", SIL)], "打 {n} 局 40 分钟以上的对局", "Play {n} games of 40+ minutes"),
    *_tiers("a_flow", "quick", "🏎️", "quick_wins", [(10, "速攻专家", "Speedrunner", GLD)], "{n} 次 15 分钟内获胜（大乱斗 13 分钟）", "Win {n} games in under 15 minutes (13 in ARAM)"),
    # —— 收集 ——
    *_tiers("a_collect", "hidden", "🗝️", "hidden_titles", [(10, "初窥门径", "Curious", SIL), (30, "称号收藏家", "Title Collector", GLD),
            (50, "称号猎人", "Title Hunter", GLD), (82, "全图鉴", "Completionist", PRM)],
            "发现 {n} 个不同的隐藏称号", "Discover {n} different hidden titles"),
    *_tiers("a_collect", "ptitles", "🎏", "party_titles", [(10, "组排收藏家", "Squad Collector", SIL), (30, "组排图鉴", "Squad Encyclopedia", GLD),
            (60, "组排大全", "Squad Completionist", PRM)],
            "和组排队友达成 {n} 种不同的组排称号", "Earn {n} different party titles"),
    *_tiers("a_collect", "champs", "🧩", "champs", [(20, "英雄池", "Champion Pool", SIL), (50, "多面手", "Jack of All Trades", SIL),
            (100, "百变", "Shapeshifter", GLD), (150, "全英雄", "Full Roster", PRM)],
            "用 {n} 个不同的英雄打过对局", "Play {n} different champions"),
    *_tiers("a_collect", "tcarry", "🗡️", "t_carry", [(50, "核心火力", "Core Firepower", GLD)], "拿 {n} 次“火力核心”称号", "Earn the Firepower Core title {n} times"),
    *_tiers("a_collect", "ttank", "🪨", "t_tank", [(50, "前排支柱", "Frontline Pillar", GLD)], "拿 {n} 次“钢铁前排”称号", "Earn the Iron Frontline title {n} times"),
    *_tiers("a_collect", "theal", "⛑️", "t_healer", [(50, "守护之手", "Guardian Hand", GLD)], "拿 {n} 次“战地医师”称号", "Earn the Combat Medic title {n} times"),
    *_tiers("a_collect", "teyes", "👁️", "t_eyes", [(30, "视野支柱", "Vision Anchor", GLD)], "拿 {n} 次“洞察之眼”称号", "Earn the Watchful Eye title {n} times"),
    # —— 英雄专精（每个英雄单独解锁） ——
    _A("a_champ", GLD, "champ_games", "🎓", "{champ}专精", "{champ} Specialist", "games", 50, "用同一个英雄打 50 局", "50 games on the same champion", True),
    _A("a_champ", PRM, "champ_games_200", "📜", "{champ}本命", "{champ} One-Trick", "games", 200, "用同一个英雄打 200 局", "200 games on the same champion", True),
    _A("a_champ", GLD, "champ_wins", "🏆", "{champ}胜利专家", "{champ} Winner", "wins", 30, "用同一个英雄赢 30 局", "30 wins on the same champion", True),
    _A("a_champ", PRM, "champ_wins_100", "🏵️", "{champ}百胜", "{champ} Hundred Wins", "wins", 100, "用同一个英雄赢 100 局", "100 wins on the same champion", True),
    _A("a_champ", GLD, "champ_kills", "🔪", "{champ}千人斩", "{champ} Thousand Slain", "kills", 1000, "用同一个英雄累计 1000 杀", "1,000 kills on the same champion", True),
    _A("a_champ", GLD, "champ_mvps", "🌟", "{champ}MVP", "{champ} MVP", "mvps", 20, "用同一个英雄当 20 次 MVP", "Team MVP 20 times on the same champion", True),
    _A("a_champ", PRM, "champ_pentas", "👑", "{champ}五杀大师", "{champ} Penta Master", "pentas", 10, "用同一个英雄五杀 10 次", "10 pentakills on the same champion", True),
    _A("a_champ", GLD, "champ_dmg", "💢", "{champ}百万伤害", "{champ} Million Damage", "damage", 1_000_000, "用同一个英雄累计 100 万伤害", "1,000,000 damage on the same champion", True),
    # —— 趣味（隐藏） ——
    *_tiers("a_fun", "deaths", "💀", "deaths", [(500, "复生常客", "Frequent Respawner", SIL), (2000, "千死不悔", "Undeterred", GLD)],
            "累计阵亡 {n} 次", "Die {n} times in total"),
    *_tiers("a_fun", "fbv", "🎁", "fb_victims", [(10, "开局失守", "Early Casualty", SIL)], "{n} 次成为全场第一个阵亡的人", "Be the first to die {n} times"),
    *_tiers("a_fun", "feeds", "🍗", "feeds", [(10, "代价惨重", "Heavy Losses", SIL)], "{n} 局死亡 10 次以上", "Die 10+ times in {n} games"),
    *_tiers("a_fun", "tdeath", "🏯", "turret_deaths", [(20, "塔下常客", "Tower Regular", SIL)], "被防御塔打死 {n} 次", "Die to turrets {n} times"),
    *_tiers("a_fun", "mdeath", "🐜", "minion_deaths", [(5, "兵线陷阱", "Minion Trap", GLD)], "被小兵或野怪打死 {n} 次", "Die to minions or monsters {n} times"),
    *_tiers("a_fun", "zero", "🥚", "zero_games", [(3, "零记录专家", "Blank Slate Expert", GLD)], "{n} 局 0 杀 0 死 0 助攻", "Go 0/0/0 in {n} games"),
    *_tiers("a_fun", "night", "🦉", "night", [(10, "午夜鏖战", "Night Owl", SIL), (50, "彻夜不眠", "Sleepless", GLD)],
            "凌晨 0 点到 5 点之间打完 {n} 局", "Finish {n} games between midnight and 5 AM"),
    *_tiers("a_fun", "tspec", "📷", "t_spectator", [(20, "常驻观战席", "Spectator Regular", SIL)], "拿 {n} 次“灰屏观战”称号", "Earn the Spectator Mode title {n} times"),
]

# 隐藏称号分类（未解锁时只显示分类和稀有度）
CATEGORY = {'penta': 'kill', 'double_penta': 'kill', 'so_close': 'kill', 'godlike': 'kill', 'legendary': 'kill', 'kills_25': 'kill', 'lone_wolf': 'kill', 'kill_stealer': 'kill', 'bully': 'kill', 'nemesis': 'kill', 'first_blood': 'kill', 'fb_victim': 'kill', 'early_multi': 'kill', 'ace_finisher': 'kill', 'deathless': 'life', 'immortal': 'life', 'saint': 'life', 'pacifist': 'life', 'respawn': 'life', 'kda_monster': 'life', 'grey_screen': 'life', 'long_life': 'life', 'steady': 'life', 'iron_head': 'life', 'minion_food': 'life', 'monster_snack': 'life', 'never_give_up': 'life', 'one_man': 'dmg', 'tragic': 'dmg', 'lone_hero': 'dmg', 'dmg_50k': 'dmg', 'dmg_100k': 'dmg', 'true_dmg': 'dmg', 'pure_magic': 'dmg', 'pure_physical': 'dmg', 'one_shot': 'dmg', 'carried': 'dmg', 'tourist': 'dmg', 'value': 'dmg', 'gold_sink': 'dmg', 'glass_cannon': 'dmg', 'objective': 'dmg', 'wall': 'tank', 'sponge': 'tank', 'tumbler': 'tank', 'paper': 'tank', 'fountain': 'tank', 'vampire': 'tank', 'bubble': 'tank', 'time_stop': 'cc', 'tycoon': 'farm', 'broke': 'farm', 'cs_300': 'farm', 'cs_10': 'farm', 'jungle_thief': 'farm', 'vegan': 'farm', 'speed_18': 'farm', 'level_gap': 'farm', 'ward_40': 'vision', 'ward_hunter': 'vision', 'vision_100': 'vision', 'blind': 'vision', 'tower_10k': 'obj', 'tower_4': 'obj', 'inhib_2': 'obj', 'baron_slayer': 'obj', 'baron_thief': 'obj', 'dragon_thief': 'obj', 'elder': 'obj', 'keyboard': 'skill', 'ult_40': 'skill', 'no_ult': 'skill', 'flash_25': 'skill', 'lucky_7': 'fun', 'ocd': 'fun', 'zero': 'fun', 'everywhere': 'fun', 'invisible': 'fun', 'blitz': 'flow', 'marathon': 'flow', 'comeback_mvp': 'flow', 'no_surrender': 'flow'}
CATEGORY_NAMES = {
    "kill": ("击杀", "Kills"), "life": ("生存", "Survival"), "dmg": ("伤害", "Damage"), "tank": ("坦度 / 治疗", "Tank / Healing"),
    "cc": ("控制", "Control"), "farm": ("发育", "Economy"), "vision": ("视野", "Vision"), "obj": ("推塔 / 目标", "Objectives"),
    "skill": ("技能", "Abilities"), "fun": ("趣味", "Just for Fun"), "flow": ("对局走势", "Game Flow"),
    # 组排称号
    "pflow": ("对局走势", "Game Flow"), "pkill": ("击杀", "Kills"), "plife": ("生存", "Survival"),
    "pdmg": ("输出 / 坦度 / 治疗", "Damage / Tank / Heal"), "pobj": ("推塔 / 目标", "Objectives"),
    "pfarm": ("发育 / 视野", "Economy / Vision"), "pmode": ("阵容 / 模式", "Lineup / Mode"), "pfun": ("趣味", "Just for Fun"),
}
CATEGORY.update(PARTY_CAT)
CATEGORY_NAMES.update(ACH_CAT_NAMES)

# 稀有度（B.0.12）：原 传说 → prism 棱彩、史诗 → gold 黄金、稀有 → silver 白银（没列出的都是 silver）。
# 注意隐藏称号 id "legendary"（无人能挡）只是 id，不是稀有度。
PRISM = {"penta", "double_penta", "legendary", "immortal", "saint", "kills_25", "dmg_100k", "baron_thief", "comeback_mvp",
             "wall", "one_shot", "lucky_7", "time_stop", "speed_18", "vision_100", "inhib_2"}
GOLD = {"godlike", "lone_wolf", "kill_stealer", "bully", "early_multi", "ace_finisher", "deathless", "kda_monster", "long_life",
        "steady", "monster_snack", "one_man", "lone_hero", "true_dmg", "objective", "tumbler",
        "tycoon", "broke", "cs_10", "jungle_thief", "ward_hunter",
        "tower_4", "dragon_thief", "elder", "zero", "no_surrender",
        "pure_physical"}


# 同一类的高阶称号会盖掉低阶的（例如拿了“神仙下凡”就不再同时显示“不死之身”）
SUPERSEDES = {"double_penta": "penta", "immortal": "deathless", "legendary": "godlike", "dmg_100k": "dmg_50k",
              "wall": "sponge", "saint": "pacifist", "lucky_7": "ocd", "tragic": "lone_hero"}


def rarity(tid: str) -> str:
    if tid in PARTY_RARITY:
        return PARTY_RARITY[tid]
    if tid in ACH_RARITY:
        return ACH_RARITY[tid]
    return PRM if tid in PRISM else GLD if tid in GOLD else SIL


TITLE_BY_ID = {t[0]: t for t in TITLES}
HIDDEN_BY_ID = {t[0]: t for t in HIDDEN}
PARTY_BY_ID = {t[0]: t for t in PARTY}
ACH_BY_ID = {a[0]: a for a in ACHIEVEMENTS}

assert len(TITLES) + len(HIDDEN) == 100, (len(TITLES), len(HIDDEN))
assert len({t[0] for t in TITLES + HIDDEN}) == 100
assert len(PARTY) >= 100 and len({t[0] for t in PARTY}) == len(PARTY), len(PARTY)
assert not {t[0] for t in PARTY} & {t[0] for t in TITLES + HIDDEN}
assert len(ACHIEVEMENTS) >= 100 and len({a[0] for a in ACHIEVEMENTS}) == len(ACHIEVEMENTS), len(ACHIEVEMENTS)


# 2.0.3 预留 id（B.0.5 / B.13.7 / B.13.8）：现在不生成，但参与跨命名空间唯一性检查。
# P1 先在这里登记；P4a 的 achgen.RESERVED 以它为准（re-export），不另抄一份。
RESERVED_TX = ("tx_full_house", "tx_full_table", "tx_clean_sweep", "tx_first_clash", "tx_rematch_won", "tx_announcer",
               "tx_all_wrong", "tx_crown_tie", "tx_dead_heat", "tx_collective_debt", "tx_five_way_clash")
RESERVED_PF = ("pf_games_10", "pf_games_50", "pf_games_100", "pf_games_300", "pf_games_1000",
               "pf_wins_10", "pf_wins_50", "pf_wins_200", "pf_days_7", "pf_days_30", "pf_days_100", "pf_ptitles_25")
RESERVED = frozenset(RESERVED_TX + RESERVED_PF)


# =====================================================================================================
# 2.0.2 新增（P4a）：B.1 加档、B.2 新族、B.3 称号族、B.4 位置、B.5 模式、B.7 名场面、B.8 好友、B.9 币 / 陪伴 /
# 名人堂、B.10 收集。生成器部分（B.12 / B.13 / B.14）在 achgen.py；手写隐藏（hx_* / tx_*）在 ach_hidden.py。
#
# 三类计数来源（B.0.3，全部落在玩家 counters 里，成就仍是"计数 ≥ 门槛"）：
#   COUNTERS_V2[name](p, g)        每局累加（只对"我"跑，B.0.13；队友只跑上面的 COUNTERS）
#   SPECIAL[name](p, g, st) -> bool 每局判断、能看历史；st 是本局记录之前的玩家状态（只读）；为真则 +1
#   META[name](st, ctx) -> int      绝对值，counters[name] = max(old, value)
# st 用到的键（P4c 负责维护）：counters（含 cur_win_streak / cur_lose_streak）、ach、hist（最近 12 局
# [{t, day, champ, win, d, pentas, mvp, role}]）、days（{day_key: 局数}，21 天）、since、role_wins、
# champ_wins_set、party_seen；P4a 另加 modes_seen（玩过的 gameMode）、party_days（有组排局的 day_key）。
# ctx 的键：friends（friends.json 的 friends）、friend_views、wr_me、coins（Coins.meta_view()）、champs（英雄目录）。
# =====================================================================================================
import time as _time

now = _time.time          # 可替换的时钟（测试注入）；对局条件优先用 g.t（结束时间）

ACH_CAT_NAMES.update({
    "a_role": ("位置", "Roles"), "a_special": ("名场面", "Moments"), "a_friend": ("好友", "Friends"),
    "a_coin": ("SS币", "Coins"), "a_app": ("应用", "App"), "a_party": ("组排", "Party"),
})
CATEGORY_NAMES.update(ACH_CAT_NAMES)

POSITIONS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")

ACH_V2: list = []         # 2.0.2 新增条目（dict），achgen 汇总进完整目录


def _v(cat, rar, aid, family, zh, en, counter, need, dzh, den, hidden=False, src=""):
    ACH_CAT[aid] = cat
    ACH_RARITY[aid] = rar
    ACH_FAMILY[aid] = family
    if hidden:
        ACH_HIDDEN.add(aid)
    ACH_V2.append({"id": aid, "family": family, "cat": cat, "rarity": rar, "hidden": bool(hidden),
                   "zh": zh, "en": en, "dzh": dzh, "den": den, "counter": counter, "need": int(need), "src": src})


def _vt(cat, base, counter, tiers, zh_desc, en_desc, src):
    """新族的几档（id 走 tier_id）。tiers: [(门槛, 中文名, English, 稀有度)]。"""
    FAMILY_META.setdefault(base, (cat, "", counter, zh_desc, en_desc))
    for need, zh, en, rar in tiers:
        _v(cat, rar, tier_id(base, need), base, zh, en, counter, need,
           zh_desc.format(n=need_text(counter, need, "zh")), en_count(en_desc, need, need_text(counter, need, "en")), src=src)


def _vx(base, tiers, src="B.1"):
    """已有族加新档：分类 / 计数项 / 说明沿用该族（B.1）。"""
    cat, _icon, counter, zd, ed = FAMILY_META[base]
    for need, zh, en, rar in tiers:
        _v(cat, rar, tier_id(base, need), base, zh, en, counter, need, zd.format(n=need_text(counter, need, "zh")),
           en_count(ed, need, need_text(counter, need, "en")), src=src)


# ---------- B.1 现有阶梯加档（66） ----------
for _b, _t in [
    ("games", [(2000, "峡谷元老", "Rift Elder", PRM)]),
    ("wins", [(1000, "千胜", "Thousand Wins", PRM)]),
    ("losses", [(500, "败而不倒", "Still Standing", PRM)]),
    ("aram", [(500, "桥头堡", "Bridgehead", GLD)]),
    ("rift", [(500, "峡谷向导", "Rift Guide", GLD), (1000, "峡谷领主", "Rift Lord", PRM)]),
    ("arena", [(300, "斗魂冠军", "Arena Champion", PRM)]),
    ("urf", [(50, "火力不熄", "Endless Fire", GLD)]),
    ("party", [(1000, "千场组排", "Thousand-Game Squad", PRM)]),
    ("pwins", [(50, "并肩胜利", "Shoulder to Shoulder", SIL), (300, "胜利同盟", "Victory Alliance", PRM)]),
    ("streak", [(3, "三连胜", "Hat Trick", SIL), (7, "七连胜", "Seven Straight", GLD), (15, "十五连胜", "Unbeatable Fifteen", PRM)]),
    ("kills", [(2000, "两千斩", "Two Thousand Slain", GLD)]),
    ("assists", [(100, "搭把手", "Lending a Hand", SIL), (5000, "助攻机器", "Assist Machine", GLD)]),
    ("pentas", [(3, "五杀三连", "Penta Hat Trick", GLD)]),
    ("quadras", [(1, "第一次四杀", "First Quadra", SIL), (100, "四杀百次", "Hundred Quadras", PRM)]),
    ("triples", [(1, "第一次三杀", "First Triple", SIL)]),
    ("double", [(10, "双杀入门", "Double Trouble", SIL), (1000, "千次双杀", "Thousand Doubles", PRM)]),
    ("fb", [(1, "初尝鲜血", "First Taste", SIL)]),
    ("spree", [(1, "第一次超神", "First Godlike", SIL)]),
    ("aces", [(1, "第一次团灭", "First Ace", SIL), (100, "团灭百次", "Hundred Aces", PRM)]),
    ("dmg", [(250_000, "初露锋芒", "First Blade", SIL), (20_000_000, "两千万伤害", "Twenty Million", PRM)]),
    ("bigdmg", [(1, "五万伤害", "50K Game", SIL)]),
    ("taken", [(100_000, "皮糙肉厚", "Thick Skin", SIL), (20_000_000, "不动如山", "Immovable", PRM)]),
    ("heal", [(100_000, "急救员", "First Aid", SIL)]),
    ("hteam", [(5_000_000, "救世主", "Saviour", PRM)]),
    ("cc", [(600, "定身术", "Pinned Down", SIL), (100_000, "时空冻结", "Frozen Time", PRM)]),
    ("gold", [(100_000, "第一桶金", "First Pot of Gold", SIL), (10_000_000, "金库", "The Vault", PRM)]),
    ("cs", [(100_000, "十万刀", "Hundred Thousand CS", PRM)]),
    ("turrets", [(10, "第一块砖", "Brick by Brick", SIL), (1000, "千塔", "Thousand Towers", PRM)]),
    ("inhib", [(10, "破门者", "Gatebreaker", SIL), (200, "水晶粉碎机", "Crystal Crusher", PRM)]),
    ("barons", [(1, "第一条大龙", "First Baron", SIL), (100, "大龙克星", "Baron's Bane", PRM)]),
    ("elders", [(1, "远古初见", "First Elder", SIL), (30, "远古主宰", "Elder Sovereign", PRM)]),
    ("vision", [(10_000, "千里眼", "Far Sight", PRM)]),
    ("wards", [(5000, "灯海", "Sea of Lights", PRM)]),
    ("wkill", [(50, "排眼新手", "Ward Clearer", SIL), (1000, "黑暗使者", "Bringer of Darkness", GLD)]),
    ("mvp", [(1, "第一次 MVP", "First MVP", SIL)]),
    ("deathless", [(1, "毫发无伤", "Unscathed", SIL)]),
    ("kda", [(1, "完美数据", "Perfect Stats", SIL), (50, "KDA 之神", "God of KDA", PRM)]),
    ("comebacks", [(1, "第一次翻盘", "First Comeback", SIL)]),
    ("stomp", [(1, "第一次碾压", "First Stomp", SIL)]),
    ("long", [(50, "耐力王", "Iron Stamina", GLD)]),
    ("quick", [(1, "速战速决", "Quick Win", SIL), (50, "疾风之胜", "Lightning Wins", PRM)]),
    ("hidden", [(20, "渐入佳境", "Getting There", SIL)]),
    ("ptitles", [(20, "组排行家", "Squad Expert", GLD), (100, "组排全书", "Squad Almanac", PRM)]),
    ("champs", [(10, "英雄储备", "Starting Pool", SIL)]),
    ("deaths", [(5000, "五千次复活", "Five Thousand Respawns", PRM)]),
    ("night", [(1, "首场夜战", "First Late Night", SIL)]),
]:
    _vx(_b, _t)

# ---------- B.2 新阶梯族（26 族 63 个） ----------
for _cat, _b, _c, _t, _zd, _ed in [
    ("a_fight", "magic", "magic_dmg", [(1_000_000, "奥术学徒", "Arcane Apprentice", SIL), (5_000_000, "大法师", "Archmage", GLD),
                                        (20_000_000, "奥术至尊", "Arcane Supreme", PRM)],
     "累计对英雄魔法伤害 {n}", "{n} magic damage to champions in total"),
    ("a_fight", "phys", "phys_dmg", [(1_000_000, "磨刀石", "Whetstone", SIL), (5_000_000, "百炼钢", "Tempered Steel", GLD),
                                      (20_000_000, "兵器谱", "Weapon Master", PRM)],
     "累计对英雄物理伤害 {n}", "{n} physical damage to champions in total"),
    ("a_fight", "truedmg", "truedmg", [(100_000, "真实之刃", "True Edge", SIL), (1_000_000, "无视护甲", "Armor Means Nothing", GLD),
                                        (5_000_000, "真理", "The Truth", PRM)],
     "累计对英雄真实伤害 {n}", "{n} true damage to champions in total"),
    ("a_fight", "shield", "shield_team", [(100_000, "护盾学徒", "Shield Apprentice", SIL), (1_000_000, "金钟罩", "Golden Bell", GLD)],
     "累计给队友护盾 {n}", "{n} shielding on allies in total"),
    ("a_fight", "crit", "crit1k", [(1, "初次暴击", "First Crit", SIL), (10, "一刀千金", "Thousand-Point Cut", GLD), (50, "暴击艺术家", "Crit Artist", PRM)],
     "{n} 局单次暴击达到 1,000", "A 1,000+ critical strike in {n} games"),
    ("a_obj", "objdmg", "objdmg", [(1_000_000, "资源工", "Objective Worker", SIL), (10_000_000, "资源控", "Objective Control", GLD)],
     "累计对史诗目标伤害 {n}", "{n} damage to objectives in total"),
    ("a_fun", "grey", "dead_sec", [(3600, "灰屏一小时", "An Hour of Grey", SIL), (36000, "灰屏十小时", "Ten Grey Hours", GLD)],
     "累计阵亡等待 {n}", "{n} spent dead in total"),
    ("a_flow", "alive", "alive20", [(5, "长命", "Long Life", SIL), (25, "常青", "Evergreen", GLD)],
     "{n} 局连续存活 20 分钟以上", "Stay alive for 20+ minutes in a row in {n} games"),
    ("a_fight", "spells", "spells", [(10_000, "技能连发", "Spell Slinger", SIL), (100_000, "手速担当", "Fast Fingers", GLD),
                                      (500_000, "技能如潮", "Endless Casting", PRM)],
     "累计释放技能 {n} 次", "Cast abilities {n} times in total"),
    ("a_fight", "ults", "ults", [(1000, "大招常客", "Ult Regular", SIL), (10_000, "终极技艺", "Ultimate Craft", GLD)],
     "累计释放大招 {n} 次", "Cast your ultimate {n} times in total"),
    ("a_fight", "summs", "summs", [(1000, "召唤师", "Summoner", SIL), (10_000, "召唤大师", "Master Summoner", GLD)],
     "累计使用召唤师技能 {n} 次", "Use summoner spells {n} times in total"),
    ("a_obj", "invade", "invade", [(100, "入侵者", "Intruder", SIL), (1000, "野区掠夺者", "Jungle Raider", GLD)],
     "累计在敌方野区打 {n} 个野怪", "Take {n} monsters in the enemy jungle in total"),
    ("a_flow", "lvl18", "lvl18", [(10, "满级", "Max Level", SIL), (100, "十八级常客", "Level 18 Regular", GLD), (500, "满级之王", "Level Cap King", PRM)],
     "{n} 局升到 18 级", "Reach level 18 in {n} games"),
    ("a_obj", "rich", "rich20k", [(10, "腰缠万贯", "Deep Pockets", SIL), (50, "坐拥金山", "Richer Than Nations", GLD)],
     "{n} 局经济达到 20,000", "20,000+ gold in {n} games"),
    ("a_obj", "csmin", "csmin8", [(10, "稳定补刀", "Steady Farmer", SIL), (50, "补刀教科书", "Textbook Farming", GLD),
                                   (200, "刀刀入魂", "Every Last Hit", PRM)],
     "{n} 局峡谷 15 分钟以上的对局每分钟补刀 8 个以上", "8+ CS per minute in {n} Rift games of 15+ minutes"),
    ("a_flow", "kp", "kp70", [(20, "团队至上", "Team Player", SIL), (100, "无处不在", "Omnipresent", GLD), (300, "峡谷之心", "Heart of the Rift", PRM)],
     "{n} 局参团率 70% 以上（全队至少 10 杀）", "70%+ kill participation in {n} games (10+ team kills)"),
    ("a_fight", "share", "share35", [(10, "主力输出", "Main Carry", SIL), (50, "中流砥柱", "The Load-Bearer", GLD), (200, "一人一半", "Half the Team", PRM)],
     "{n} 局伤害占全队 35% 以上", "35%+ of your team's damage in {n} games"),
    ("a_obj", "visgame", "visgame", [(10, "视野担当", "Vision Duty", SIL), (50, "守夜人", "Night Watch", GLD)],
     "{n} 局视野得分 60 以上", "Vision score of 60+ in {n} games"),
    ("a_fight", "ccgame", "ccgame", [(10, "控场", "Crowd Controller", SIL), (50, "冰封王座", "Frozen Throne", GLD)],
     "{n} 局控制敌人 60 秒以上", "60+ seconds of crowd control in {n} games"),
    ("a_fight", "medic", "medic", [(10, "随队医生", "Team Doctor", SIL), (50, "生命线", "Lifeline", GLD)],
     "{n} 局给队友治疗和护盾 15,000 以上", "15,000+ healing and shielding on allies in {n} games"),
    ("a_fight", "bulwark", "bulwark", [(10, "壁垒", "Rampart", SIL), (50, "钢铁防线", "Iron Line", GLD)],
     "{n} 局承伤加减免 80,000 以上", "80,000+ damage taken and mitigated in {n} games"),
    ("a_flow", "top3six", "top3six", [(10, "全场最佳", "Best on Field", GLD), (50, "统治级", "Dominant", PRM)],
     "{n} 局六维里至少 3 项全场第一", "First in the game in 3+ of the six stats in {n} games"),
    ("a_obj", "towers3", "towers3", [(10, "推进器", "Pusher", SIL), (50, "攻城大师", "Siege Master", GLD)],
     "{n} 局推掉 3 座以上防御塔", "Destroy 3+ turrets in {n} games"),
    ("a_obj", "ftower", "ftower", [(1, "一塔", "First Brick", SIL), (10, "破塔先锋", "Tower Vanguard", GLD), (50, "首塔专家", "First Tower Expert", PRM)],
     "拿下 {n} 次一塔", "Take first tower {n} times"),
    ("a_obj", "heralds", "heralds", [(10, "先锋召唤师", "Herald Caller", SIL), (50, "先锋掌控者", "Herald Master", GLD)],
     "亲手击杀峡谷先锋 {n} 次", "Last-hit the Rift Herald {n} times"),
    ("a_obj", "drakes", "drakes", [(10, "屠龙学徒", "Drake Hunter", SIL), (100, "元素主宰", "Elemental Master", GLD), (500, "龙魂", "Dragon Soul", PRM)],
     "亲手击杀元素龙 {n} 条", "Last-hit {n} elemental drakes"),
]:
    _vt(_cat, _b, _c, _t, _zd, _ed, "B.2")

# ---------- B.3 普通称号族（31）：13 个尚无计数的称号 × 10/50，另 5 族各加一档 ----------
TITLE_FAMILY = {"carry": "tcarry", "tank": "ttank", "healer": "theal", "eyes": "teyes", "spectator": "tspec"}   # 其余 t<id>
B3_TITLES = ("slayer", "helper", "rich", "cc", "wrecker", "farmer", "jungle", "shield", "crit", "spammer", "survivor", "courier", "vibes")


def title_family(tid: str) -> str:
    return TITLE_FAMILY.get(tid, f"t{tid}")


def _title_tiers(tid, tiers, src):
    t = TITLE_BY_ID[tid]
    fam = title_family(tid)
    FAMILY_META.setdefault(fam, ("a_collect", "", f"t_{tid}", "拿 {n} 次“%s”称号" % t[2], "Earn the %s title {n} times" % t[3]))
    cat, _i, counter, zd, ed = FAMILY_META[fam]
    for need, zt, et, rar in tiers:
        _v(cat, rar, tier_id(fam, need), fam, zt.format(t=t[2]), et.format(t=t[3]), counter, need,
           zd.format(n=f"{need:,}"), en_count(ed, need), src=src)


for _tid in B3_TITLES:
    _title_tiers(_tid, [(10, "{t} ×10", "{t} ×10", SIL), (50, "{t} ×50", "{t} ×50", GLD)], "B.3")
for _tid in ("carry", "tank", "healer", "eyes"):
    _title_tiers(_tid, [(10, "{t} ×10", "{t} ×10", SIL)], "B.3")
_title_tiers("spectator", [(5, "{t} ×5", "{t} ×5", SIL)], "B.3")

# ---------- B.4 位置（a_role，17） ----------
ROLE_NAMES = {   # POS: (中文名, English, [(20 S), (100 G), (500 P)] 名字)
    "TOP": ("上单", "Top", [("上单新秀", "Top Laner"), ("孤岛之王", "King of the Island"), ("上路霸主", "Top Lane Overlord")]),
    "JUNGLE": ("打野", "Jungle", [("打野新秀", "Jungler"), ("野区之主", "Lord of the Jungle"), ("峡谷猎手", "Rift Hunter")]),
    "MIDDLE": ("中单", "Mid", [("中单新秀", "Mid Laner"), ("中路核心", "Mid Core"), ("中路之王", "King of Mid")]),
    "BOTTOM": ("下路", "Bot", [("下路新秀", "Bot Laner"), ("神射手", "Marksman"), ("下路之神", "God of Bot Lane")]),
    "UTILITY": ("辅助", "Support", [("辅助新秀", "Support"), ("守护天使", "Guardian Angel"), ("辅助之魂", "Soul of Support")]),
}
for _pos, (_zh, _en, _names) in ROLE_NAMES.items():
    _vt("a_role", f"role_{_pos.lower()}", f"role_{_pos}",
        [(n, z, e, r) for n, (z, e), r in zip((20, 100, 500), _names, (SIL, GLD, PRM))],
        "在峡谷 / 快速匹配打 {n} 局%s" % _zh, "Play {n} Summoner's Rift / Swiftplay games as %s" % _en, "B.4")
_vt("a_role", "role_all", "role_all", [(20, "五边形", "Pentagon", GLD), (100, "全能补位", "Fill Master", PRM)],
    "五个位置各打满 {n} 局", "Play {n} games in each of the five positions", "B.4")

# ---------- B.5 模式（a_games，9） ----------
for _b, _c, _t, _zd, _ed in [
    ("kiwi", "kiwi", [(20, "海克斯入门", "Mayhem Initiate", SIL), (100, "海克斯老手", "Mayhem Veteran", GLD)],
     "打 {n} 局海克斯大乱斗", "Play {n} ARAM: Mayhem games"),
    ("ofa", "ofa", [(10, "克隆大军", "Clone Legion", SIL)], "打 {n} 局克隆大作战", "Play {n} One for All games"),
    ("nexus", "nexus", [(10, "闪击手", "Blitzer", SIL)], "打 {n} 局极限闪击", "Play {n} Nexus Blitz games"),
    ("swarm", "swarm", [(10, "虫群幸存者", "Swarm Survivor", SIL)], "打 {n} 局虫群", "Play {n} Swarm games"),
    ("swift", "swift", [(20, "快速出击", "Quick Draw", SIL), (100, "快速匹配常客", "Swift Regular", GLD)],
     "打 {n} 局快速匹配", "Play {n} Swiftplay games"),
    ("modes", "modes", [(5, "多面玩家", "Mode Explorer", GLD), (8, "全模式", "Every Mode", PRM)],
     "玩过 {n} 种不同的游戏模式", "Play {n} different game modes"),
]:
    _vt("a_games", _b, _c, _t, _zd, _ed, "B.5")

# ---------- B.7 名场面（a_special，40，need 1，计数项 = 自己 id） ----------
# (id, 稀有度, 隐藏, 中文, English, 中文说明, English 说明)
B7 = [
    ("sp_both_crowns", GLD, False, "双冠王", "Double Crown", "伤害和承伤都是全场第一", "First in the game in both damage and damage taken"),
    ("sp_hexagon", PRM, True, "六边形战士", "Perfect Hexagon", "六维全部全场第一", "First in the game in all six stats"),
    ("sp_all_top3", GLD, False, "全面手", "All-Rounder", "六维全部进入全场前三", "Top 3 in the game in all six stats"),
    ("sp_all_last", PRM, True, "六维垫底", "Bottom of Everything", "六维全部全场最后一名", "Last in the game in all six stats"),
    ("sp_penta_loss", GLD, True, "败局五杀", "Penta in Defeat", "拿了五杀但输了", "Got a pentakill and still lost"),
    ("sp_penta_steal", PRM, True, "五杀窃取", "Penta Thief", "拿了五杀，伤害却不到全队 20%", "A pentakill with under 20% of team damage"),
    ("sp_penta_b2b", PRM, True, "连续五杀", "Back-to-Back Pentas", "连续两局都拿五杀", "Pentakills in two games in a row"),
    ("sp_redemption", GLD, False, "救赎", "Redemption", "上一局死了 10 次以上，这一局 0 死获胜", "Won with no deaths right after a 10+ death game"),
    ("sp_one_trick5", SIL, False, "专一", "Devoted", "连续 5 局用同一个英雄", "Same champion five games in a row"),
    ("sp_meta_answer", GLD, False, "版本答案", "Meta Answer", "同一个英雄连续 5 局全胜", "Five wins in a row on the same champion"),
    ("sp_random10", GLD, False, "十人十色", "Ten Faces", "最近 10 局用了 10 个不同的英雄", "Ten different champions in your last ten games"),
    ("sp_grinder", GLD, True, "不知疲倦", "The Grinder", "一天里打到第 10 局（07:00 为界）", "Play your tenth game of the day (day starts 07:00)"),
    ("sp_weekend15", GLD, False, "周末战士", "Weekend Warrior", "同一个周末（周六 07:00 到周一 07:00）打满 15 局", "Play 15 games in one weekend (Sat 07:00 to Mon 07:00)"),
    ("sp_opener", SIL, False, "开门红", "Strong Start", "当天第一局就获胜并拿到 MVP", "Win your first game of the day as MVP"),
    ("sp_midnight_penta", PRM, True, "午夜五杀", "Midnight Penta", "凌晨 0 点到 5 点结束的对局里拿到五杀", "A pentakill in a game that ended between midnight and 5 AM"),
    ("sp_anniversary", PRM, False, "一周年", "Anniversary", "第一次记录对局满一年后再打一局", "Play a game a full year after your first recorded one"),
    ("sp_no_kill_mvp", GLD, True, "零杀 MVP", "Zero-Kill MVP", "0 击杀拿 MVP 并获胜", "Won as MVP with zero kills"),
    ("sp_palindrome", SIL, True, "回文伤害", "Palindrome Damage", "对英雄伤害是回文数（1 万以上）", "Champion damage is a palindrome (10,000+)"),
    ("sp_round_dmg", PRM, True, "整整齐齐", "Perfectly Round", "对英雄伤害恰好是 1000 的整数倍（1 万以上）", "Champion damage is an exact multiple of 1,000 (10,000+)"),
    ("sp_carried", SIL, True, "负伤取胜", "Carried Home", "死了 10 次以上还赢了", "Won with 10+ deaths"),
    ("sp_dmg_no_kill", GLD, True, "有输出无击杀", "All Damage, No Kills", "我方伤害第一，却一个人头都没有", "Most damage on your team with zero kills"),
    ("sp_one_army", GLD, False, "一人成军", "One-Man Army", "我方承伤第一，同时给队友的治疗和护盾也是我方第一", "Most damage taken and most healing on allies on your team"),
    ("sp_lighthouse", GLD, False, "灯塔", "Lighthouse", "峡谷里视野得分达到每分钟 2.5", "Vision score of 2.5+ per minute on the Rift"),
    ("sp_cs_machine", PRM, False, "补刀机器", "CS Machine", "峡谷 20 分钟以上的对局每分钟补刀 10 个", "10+ CS per minute in a 20+ minute Rift game"),
    ("sp_hour_win", PRM, False, "一小时鏖战", "The Hour", "打满一小时并获胜", "Won a game of 60+ minutes"),
    ("sp_flawless35", PRM, False, "无伤通关", "Flawless Run", "35 分钟以上的对局 0 死", "No deaths in a 35+ minute game"),
    ("sp_double_dragon", GLD, False, "双龙戏珠", "Two Dragons", "同一局亲手拿下大龙和远古龙", "Last-hit both Baron and the Elder Dragon in one game"),
    ("sp_double_steal", PRM, True, "神偷双响", "Double Heist", "同一局抢下大龙和小龙", "Steal both Baron and a dragon in one game"),
    ("sp_triple_ace", PRM, False, "三次清场", "Triple Ace", "一局里 3 次打出团灭的最后一击", "Finish three aces in one game"),
    ("sp_alpha_omega", PRM, True, "首尾呼应", "Alpha and Omega", "同一局拿下一血和五杀", "First blood and a pentakill in the same game"),
    ("sp_shutout", GLD, False, "压制", "Lockdown", "15 分钟以上的对局获胜，敌方总共不超过 3 杀", "Won a 15+ minute game with the enemy at 3 kills or fewer"),
    ("sp_stop_loss", SIL, False, "止跌", "Losing Streak Broken", "连败 5 局以上后赢一局", "Win after losing five or more in a row"),
    ("sp_fall", SIL, True, "盛极而衰", "What Goes Up", "连胜 8 局以上后输一局", "Lose after winning eight or more in a row"),
    ("sp_hof_legend", GLD, False, "针织传说", "Stitchwork Legend", "这一局首次收集到一个棱彩隐藏称号", "Collect a Prismatic hidden title for the first time"),
    ("sp_three_titles", GLD, False, "一局三称号", "Triple Titled", "一局拿到 3 个以上隐藏称号", "Three or more hidden titles in one game"),
    ("sp_five_titles", PRM, True, "称号满载", "Title Hoarder", "一局拿到 5 个以上隐藏称号", "Five or more hidden titles in one game"),
    ("sp_mvp_x3", GLD, False, "三连 MVP", "MVP Hat Trick", "连续 3 局 MVP", "MVP three games in a row"),
    ("sp_champs_won50", GLD, False, "百家争鸣", "Fifty Champions Won", "用 50 个不同的英雄赢过", "Win with 50 different champions"),
    ("sp_all_roles_win", SIL, False, "全路胜者", "Win Anywhere", "五个位置各赢过至少 1 局", "Win at least one game in each of the five positions"),
    ("sp_snowman", SIL, False, "雪地不倒", "Snowbound", "大乱斗 0 死，击杀 + 助攻 15 以上", "No deaths and 15+ takedowns in ARAM"),
]
for _id, _r, _h, _zh, _en, _dz, _de in B7:
    _v("a_special", _r, _id, _id, _zh, _en, _id, 1, _dz, _de, hidden=_h, src="B.7")

# ---------- B.8 好友（a_friend，29） ----------
# (id, 族, 稀有度, 隐藏, 中文, English, 计数项, 门槛, 中文说明, English 说明)
B8 = [
    ("fr_count_1", "fr_count", SIL, False, "初识", "First Contact", "fr_count", 1, "有 1 个好友", "Have 1 friend"),
    ("fr_count_3", "fr_count", SIL, False, "三人成行", "Three Strong", "fr_count", 3, "有 3 个好友", "Have 3 friends"),
    ("fr_count_5", "fr_count", GLD, False, "五人成队", "Full Squad", "fr_count", 5, "有 5 个好友", "Have 5 friends"),
    ("fr_count_10", "fr_count", PRM, False, "战友如云", "Many Allies", "fr_count", 10, "有 10 个好友", "Have 10 friends"),
    ("fr_games_10", "fr_games", SIL, False, "老搭档", "Old Partner", "fr_games", 10, "和同一个好友组排 10 局", "Play 10 games with the same friend"),
    ("fr_games_50", "fr_games", SIL, False, "固定搭档", "Regular Crew", "fr_games", 50, "和同一个好友组排 50 局", "Play 50 games with the same friend"),
    ("fr_games_100", "fr_games", GLD, False, "百场之交", "Hundred-Game Bond", "fr_games", 100, "和同一个好友组排 100 局", "Play 100 games with the same friend"),
    ("fr_games_300", "fr_games", PRM, False, "生死之交", "Ride or Die", "fr_games", 300, "和同一个好友组排 300 局", "Play 300 games with the same friend"),
    ("fr_wins_25", "fr_wins", SIL, False, "一起赢 25", "Twenty-Five Together", "fr_wins", 25, "和同一个好友一起赢 25 局", "Win 25 games with the same friend"),
    ("fr_wins_100", "fr_wins", GLD, False, "百胜组合", "Hundred-Win Duo", "fr_wins", 100, "和同一个好友一起赢 100 局", "Win 100 games with the same friend"),
    ("fr_aff_60", "fr_aff", SIL, False, "心有灵犀", "In Sync", "fr_aff", 60, "和某个好友的默契达到 60", "Reach 60 rapport with a friend"),
    ("fr_aff_90", "fr_aff", GLD, False, "天作之合", "Perfect Match", "fr_aff", 90, "和某个好友的默契达到 90", "Reach 90 rapport with a friend"),
    ("fr_aff_100", "fr_aff", PRM, False, "灵魂搭档", "Soulmates", "fr_aff", 100, "和某个好友的默契达到 100", "Reach 100 rapport with a friend"),
    ("fr_squad_1", "fr_squad", SIL, False, "全员到位", "Full House", "fr_squad", 1, "3 人以上组排且每个人都装了 Seamstress", "A 3+ stack where everyone runs Seamstress"),
    ("fr_squad_20", "fr_squad", GLD, False, "常驻阵容", "Standing Lineup", "fr_squad", 20, "20 局 3 人以上组排且每个人都装了 Seamstress", "20 games in a 3+ stack where everyone runs Seamstress"),
    ("fr_five_1", "fr_five", GLD, False, "五人同步", "Five in Sync", "fr_five", 1, "5 人组排且每个人都装了 Seamstress", "A five-stack where everyone runs Seamstress"),
    ("fr_ptitles_10", "fr_ptitles", GLD, False, "默契十足", "Perfect Chemistry", "fr_ptitles", 10, "和同一个好友一起达成 10 种组排称号", "Earn 10 different party titles with the same friend"),
    ("fr_crowns", "fr_crowns", GLD, False, "一攻一守", "Sword and Shield", "fr_crowns", 1, "你伤害全场第一、某个好友承伤全场第一（或者反过来）", "You top damage and a friend tops damage taken in the game, or the other way round"),
    ("fr_witness", "fr_witness", SIL, False, "见证者", "Witness", "fr_witness", 1, "同队的好友拿到五杀", "A friend on your team gets a pentakill"),
    ("fr_gift", "fr_gift", GLD, False, "献给你的五杀", "Penta for You", "fr_gift", 1, "有好友同队时拿到五杀", "Get a pentakill with a friend on your team"),
    ("fr_streak_5", "fr_streak", SIL, False, "连胜搭档", "Hot Duo", "fr_streak", 5, "和同一个好友连胜 5 局", "Win 5 in a row with the same friend"),
    ("fr_streak_10", "fr_streak", GLD, False, "无敌组合", "Unstoppable Duo", "fr_streak", 10, "和同一个好友连胜 10 局", "Win 10 in a row with the same friend"),
    ("fr_lstreak_5", "fr_lstreak", SIL, True, "同甘共苦", "Brothers in Misery", "fr_lstreak", 5, "和同一个好友连败 5 局", "Lose 5 in a row with the same friend"),
    ("fr_botlane", "fr_botlane", GLD, False, "下路组合", "Bot Lane Duo", "fr_botlane", 20, "和同一个好友打下路 + 辅助 20 局", "Play bot lane and support with the same friend 20 times"),
    ("fr_topjg", "fr_topjg", GLD, False, "上野联动", "Top-Jungle Link", "fr_topjg", 20, "和同一个好友打上单 + 打野 20 局", "Play top and jungle with the same friend 20 times"),
    ("fr_midjg", "fr_midjg", GLD, False, "中野联动", "Mid-Jungle Link", "fr_midjg", 20, "和同一个好友打中单 + 打野 20 局", "Play mid and jungle with the same friend 20 times"),
    ("fr_visit", "fr_visit", SIL, False, "拜访", "Dropping By", "fr_visit", 1, "看一次好友资料", "Open a friend's profile"),
    ("fr_days_7", "fr_days", SIL, False, "一周之约", "Weekly Date", "fr_days", 7, "和同一个好友在 7 个不同的天一起玩", "Play with the same friend on 7 different days"),
    ("fr_days_30", "fr_days", GLD, False, "三十日同行", "Thirty Days Together", "fr_days", 30, "和同一个好友在 30 个不同的天一起玩", "Play with the same friend on 30 different days"),
]
for _id, _f, _r, _h, _zh, _en, _c, _n, _dz, _de in B8:
    _v("a_friend", _r, _id, _f, _zh, _en, _c, _n, _dz, _de, hidden=_h, src="B.8")

# ---------- B.9 SS币与陪伴（a_coin 20 + a_app 11 + 名人堂 7 = 38） ----------
B9 = [
    ("coin_bets_1", "coin_bets", "a_coin", SIL, False, "第一注", "First Bet", "coin_bets", 1, "押注 1 次（每个盘口每局算 1 次）", "Place 1 bet (each market each game counts once)"),
    ("coin_bets_10", "coin_bets", "a_coin", SIL, False, "押注常客", "Regular Bettor", "coin_bets", 10, "押注 10 次", "Place 10 bets"),
    ("coin_bets_50", "coin_bets", "a_coin", GLD, False, "押注老手", "Seasoned Bettor", "coin_bets", 50, "押注 50 次", "Place 50 bets"),
    ("coin_bets_200", "coin_bets", "a_coin", PRM, False, "押注大师", "Betting Master", "coin_bets", 200, "押注 200 次", "Place 200 bets"),
    ("coin_won_1", "coin_won", "a_coin", SIL, False, "首次押中", "Called It", "coin_won", 1, "押中 1 次", "Win 1 bet"),
    ("coin_won_10", "coin_won", "a_coin", GLD, False, "料事如神", "Foresight", "coin_won", 10, "押中 10 次", "Win 10 bets"),
    ("coin_won_50", "coin_won", "a_coin", PRM, False, "预言家", "Prophet", "coin_won", 50, "押中 50 次", "Win 50 bets"),
    ("coin_gain_500", "coin_gain", "a_coin", SIL, False, "初有收获", "First Profit", "coin_gain", 500, "押注累计净赢 500", "Net 500 from bets in total"),
    ("coin_gain_5k", "coin_gain", "a_coin", GLD, False, "连战连捷", "On a Roll", "coin_gain", 5000, "押注累计净赢 5,000", "Net 5,000 from bets in total"),
    ("coin_gain_50k", "coin_gain", "a_coin", PRM, False, "满载而归", "Full Vault", "coin_gain", 50000, "押注累计净赢 50,000", "Net 50,000 from bets in total"),
    ("coin_peak_1000", "coin_peak", "a_coin", SIL, False, "第一笔积蓄", "Nest Egg", "coin_peak", 1000, "不计初始赠礼，自己将余额提高 1,000", "Grow your balance 1,000 above your welcome gift"),
    ("coin_peak_10k", "coin_peak", "a_coin", GLD, False, "万币身家", "Ten Grand", "coin_peak", 10000, "不计初始赠礼，自己将余额提高 10,000", "Grow your balance 10,000 above your welcome gift"),
    ("coin_peak_100k", "coin_peak", "a_coin", PRM, False, "十万身家", "Hundred Grand", "coin_peak", 100000, "不计初始赠礼，自己将余额提高 100,000", "Grow your balance 100,000 above your welcome gift"),
    ("coin_both_1", "coin_both", "a_coin", GLD, False, "双冠押中", "Double Called", "coin_both", 1, "“双冠”盘押中 1 次", "Win a Double Crown bet"),
    ("coin_both_10", "coin_both", "a_coin", PRM, False, "双冠专家", "Crown Expert", "coin_both", 10, "“双冠”盘押中 10 次", "Win 10 Double Crown bets"),
    ("coin_perfect", "coin_perfect", "a_coin", PRM, False, "全押全中", "Perfect Read", "coin_perfect", 1, "一局三个盘口都押，而且都押中", "Bet on all three markets in one game and win all three"),
    ("coin_bust", "coin_bust", "a_coin", SIL, True, "满盘皆输", "Busted", "coin_bust", 1, "一局押注输掉 500 以上", "Lose 500 or more on bets in one game"),
    ("coin_allin", "coin_allin", "a_coin", SIL, True, "孤注一掷", "All In", "coin_allin", 1, "押注后余额正好为 0（押注前至少 100）", "Bet down to exactly 0 (from 100 or more)"),
    ("coin_underdog", "coin_underdog", "a_coin", GLD, False, "以小博大", "Underdog", "coin_underdog", 1, "押中，而且对手里有人本金是你的 2 倍以上", "Win a bet against someone who staked at least twice as much"),
    ("coin_refund_10", "coin_refund", "a_coin", SIL, True, "徒劳一场", "All for Nothing", "coin_refund", 10, "10 次“无人押中、全部退还”", "Ten markets where nobody called it and everything was refunded"),
    ("app_music_10", "app_music", "a_app", SIL, False, "十小时配乐", "Ten-Hour Mix", "app_music_h", 10, "实际播放配乐 10 小时", "Play 10 hours of music"),
    ("app_music_100", "app_music", "a_app", GLD, False, "百小时配乐", "Hundred-Hour Mix", "app_music_h", 100, "实际播放配乐 100 小时", "Play 100 hours of music"),
    ("app_music_500", "app_music", "a_app", PRM, False, "五百小时配乐", "500-Hour Mix", "app_music_h", 500, "实际播放配乐 500 小时", "Play 500 hours of music"),
    ("app_tarot_7", "app_tarot", "a_app", SIL, False, "塔罗学徒", "Tarot Apprentice", "app_tarot_days", 7, "在 7 个不同的天抽塔罗", "Draw tarot on 7 different days"),
    ("app_tarot_30", "app_tarot", "a_app", GLD, False, "塔罗师", "Tarot Reader", "app_tarot_days", 30, "在 30 个不同的天抽塔罗", "Draw tarot on 30 different days"),
    ("app_tarot_100", "app_tarot", "a_app", PRM, False, "命运织者", "Weaver of Fate", "app_tarot_days", 100, "在 100 个不同的天抽塔罗", "Draw tarot on 100 different days"),
    ("app_tarot_s7", "app_tarot_s", "a_app", SIL, False, "一周占卜", "A Week of Fate", "app_tarot_run", 7, "连续 7 天抽塔罗", "Draw tarot 7 days in a row"),
    ("app_tarot_s30", "app_tarot_s", "a_app", GLD, False, "月相", "Lunar Cycle", "app_tarot_run", 30, "连续 30 天抽塔罗", "Draw tarot 30 days in a row"),
    ("app_launch_7", "app_launch", "a_app", SIL, False, "连续七天", "Seven-Day Streak", "app_launch_run", 7, "连续 7 天打开 Seamstress", "Open Seamstress 7 days in a row"),
    ("app_launch_30", "app_launch", "a_app", GLD, False, "全勤", "Perfect Attendance", "app_launch_run", 30, "连续 30 天打开 Seamstress", "Open Seamstress 30 days in a row"),
    ("app_launch_100", "app_launch", "a_app", PRM, False, "百日不辍", "Hundred-Day Streak", "app_launch_run", 100, "连续 100 天打开 Seamstress", "Open Seamstress 100 days in a row"),
    ("fame_buy_1", "fame_buy", "a_coin", SIL, False, "首个称号", "First Title", "fame_owned", 1, "拥有 1 个名人堂称号", "Own 1 Hall of Fame title"),
    ("fame_buy_10", "fame_buy", "a_coin", GLD, False, "十冠加身", "Ten Titles", "fame_owned", 10, "拥有 10 个名人堂称号", "Own 10 Hall of Fame titles"),
    ("fame_buy_30", "fame_buy", "a_coin", PRM, False, "三十称号", "Thirty Titles", "fame_owned", 30, "拥有 30 个名人堂称号", "Own 30 Hall of Fame titles"),
    ("fame_buy_all", "fame_buy", "a_coin", PRM, False, "名人堂全集", "Full Collection", "fame_all", 1, "拥有全部名人堂称号", "Own every Hall of Fame title"),
    ("fame_duel_1", "fame_duel", "a_coin", SIL, False, "掷下手套", "Gauntlet Thrown", "fame_duels", 1, "赢 1 次称号单挑", "Win 1 title duel"),
    ("fame_duel_10", "fame_duel", "a_coin", GLD, False, "擂主", "Defending Champion", "fame_duels", 10, "赢 10 次称号单挑", "Win 10 title duels"),
    ("fame_hold_7", "fame_hold", "a_coin", GLD, False, "一周擂主", "A Week on the Throne", "fame_hold_days", 7, "靠单挑占有称号累计 7 天", "Hold a title through duels on 7 different days"),
]
for _id, _f, _cat, _r, _h, _zh, _en, _c, _n, _dz, _de in B9:
    _v(_cat, _r, _id, _f, _zh, _en, _c, _n, _dz, _de, hidden=_h, src="B.9")

# ---------- B.10 收集（a_collect，4） ----------
_vt("a_collect", "ach_found", "ach_found", [(100, "收藏起步", "Collector", SIL), (300, "三百成就", "Three Hundred Achievements", GLD),
                                             (1000, "千项成就", "A Thousand Achievements", GLD), (3000, "裁缝大师", "Master Tailor", PRM)],
    "解锁 {n} 个针织成就", "Unlock {n} Stitchwork achievements", "B.10")


# ---------- 2.0.2 计数：每局累加（只对"我"跑） ----------
def end_t(g) -> float:
    """对局结束时间：g.t（Report.t）有值用它，否则当前时间（now，可注入）。"""
    t = float(getattr(g, "t", 0) or 0) if g is not None else 0.0
    return t or float(now())


def _local(g):
    return _time.localtime(end_t(g))


def day_of(t: float) -> str:
    """07:00 为界的日期键（与 SS币同一条线）。"""
    from .coins import day_key
    return day_key(t)


def _party(g) -> list:
    """我方组排成员（含我）。"""
    return [q for q in (g.all if g is not None else []) if q.mine and q.party]


def party_size(p, g) -> int:
    """组排局的人数（含我）；不是组排局 → 0。"""
    if g is None or not p.me or not p.party:
        return 0
    n = len(_party(g))
    return n if n >= 2 else 0


def _pid_of(q) -> str:
    from .friends import pid
    return pid(getattr(q, "puuid", "") or "")


def installed(q, g) -> bool:
    """q 装了 Seamstress（pid 在本局房间 peers 里；我自己算装了）。peers 不知道时 → 只有我。"""
    if q.me:
        return True
    peers = getattr(g, "peers", None) if g is not None else None
    return bool(peers) and _pid_of(q) in peers


def _friends_in_party(p, g) -> list:
    return [q for q in _party(g) if not q.me and installed(q, g)]


def flash_casts(p) -> int:
    """B.12.2：闪现（spell id 4）那一格的 SUMMON_SPELL{1,2}_CAST；不知道在哪一格 → 0（本局不计）。"""
    sp = list(getattr(p, "spells", None) or [])
    for i in (1, 2):
        if len(sp) >= i and isinstance(sp[i - 1], (int, float)) and int(sp[i - 1]) == 4:
            return int(s0(p, f"SUMMON_SPELL{i}_CAST"))
    return 0


def bet_counts(bets, me: str) -> dict:
    """B.9 押注成就本局的增量（E.7 Amendment 7 / gate P3 第 9 条）。bets = E.7 结算输出（rep.bets），me = 本机 pid。
    只看有我一行（本金 > 0）的盘口；bets 为 None → 全 0。coin_allin 不在这里（P6 在 take_stake 之后判定）。"""
    out = {"coin_bets": 0, "coin_won": 0, "coin_both": 0, "coin_perfect": 0, "coin_gain": 0, "coin_bust": 0,
           "coin_underdog": 0, "coin_refund": 0}
    if not bets or not me:
        return out
    mine, won, net = 0, 0, 0
    for m in bets.get("markets") or []:
        lines = {str(ln.get("pid")): ln for ln in (m.get("lines") or [])}
        ln = lines.get(me)
        if not ln or int(ln.get("stake", 0) or 0) <= 0:
            continue
        mine += 1
        out["coin_bets"] += 1
        net += int(ln.get("delta", 0) or 0)
        winners = [str(w) for w in (m.get("winners") or [])]
        ok = me in winners and not m.get("refund")
        if ok:
            won += 1
            out["coin_won"] += 1
            if m.get("id") == "both":
                out["coin_both"] += 1
            stake = int(ln.get("stake", 0) or 0)
            if any(k not in winners and int(x.get("stake", 0) or 0) >= 2 * stake for k, x in lines.items()):
                out["coin_underdog"] += 1
        if m.get("refund") and not m.get("void") and not winners:
            out["coin_refund"] += 1
    if mine == 3 and won == 3:
        out["coin_perfect"] = 1
    if net > 0:
        out["coin_gain"] = net
    if net <= -500:
        out["coin_bust"] = 1
    return out


def _bet(name):
    def fn(p, g):
        if not p.me or g is None:
            return 0
        return bet_counts(getattr(g, "bets", None), _pid_of(p))[name]
    return fn


def _ranks(p) -> dict:
    r = getattr(p, "ranks", None) or {}
    return r if len(r) >= 6 else {}


def _me_only(fn):
    return lambda p, g: fn(p, g) if p.me else 0


COUNTERS_V2 = {
    # B.2
    "magic_dmg": lambda p, g: round(s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS")),
    "phys_dmg": lambda p, g: round(s0(p, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS")),
    "truedmg": lambda p, g: round(s0(p, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS")),
    "shield_team": lambda p, g: round(p.shield_team),
    "crit1k": lambda p, g: int(s0(p, "LARGEST_CRITICAL_STRIKE") >= 1000),
    "objdmg": lambda p, g: round(s0(p, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES")),
    "dead_sec": lambda p, g: round(s0(p, "TOTAL_TIME_SPENT_DEAD")),
    "alive20": lambda p, g: int(s0(p, "LONGEST_TIME_SPENT_LIVING") >= 1200),
    "spells": lambda p, g: round(spells(p)),
    "ults": lambda p, g: round(s0(p, "SPELL4_CAST")),
    "summs": lambda p, g: round(s0(p, "SUMMON_SPELL1_CAST") + s0(p, "SUMMON_SPELL2_CAST")),
    "invade": lambda p, g: round(s0(p, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE")),
    "lvl18": lambda p, g: int(s0(p, "LEVEL", "CHAMP_LEVEL") >= 18),
    "rich20k": lambda p, g: int(p.gold >= 20000),
    "csmin8": lambda p, g: int(bool(g and g.rift and g.length >= 900 and p.cs / (g.length / 60) >= 8)),
    "kp70": lambda p, g: int(g is not None and g.team_kills(p.team) >= 10 and kp(p, g) >= 0.70),
    "share35": lambda p, g: int(g is not None and full_team(p, g) and share(p, g, "damage") >= 0.35),
    "visgame": lambda p, g: int(p.vision >= 60),
    "ccgame": lambda p, g: int(p.cc >= 60),
    "medic": lambda p, g: int(p.heal_team >= 15000),
    "bulwark": lambda p, g: int(p.taken + p.mitigated >= 80000),
    "top3six": lambda p, g: int(sum(1 for v in _ranks(p).values() if v == 1) >= 3),
    "towers3": lambda p, g: int(s0(p, "TURRETS_KILLED") >= 3),
    "ftower": lambda p, g: int(bool(p.tl.get("first_tower"))),
    "heralds": lambda p, g: int(p.tl.get("heralds", 0)),
    "drakes": lambda p, g: int(p.tl.get("drakes", 0)),
    # B.3 / B.12.1：每个普通称号拿到的次数（t_carry 等 5 个已在 COUNTERS）
    **{f"t_{t[0]}": (lambda tid: (lambda p, g: int(p.title == tid)))(t[0])
       for t in TITLES if f"t_{t[0]}" not in COUNTERS},
    # B.4：峡谷 / 快速匹配且位置已知
    **{f"role_{pos}": (lambda pos: (lambda p, g: int(bool(g and g.rift and getattr(p, "pos", "") == pos))))(pos)
       for pos in POSITIONS},
    # B.5
    "kiwi": lambda p, g: int(bool(g and g.mode == "KIWI")),
    "ofa": lambda p, g: int(bool(g and g.mode == "ONEFORALL")),
    "nexus": lambda p, g: int(bool(g and g.mode == "NEXUSBLITZ")),
    "swarm": lambda p, g: int(bool(g and g.mode == "STRAWBERRY")),
    "swift": lambda p, g: int(bool(g and g.mode == "SWIFTPLAY")),
    # B.8（每局；"装了 Seamstress" 看本局房间 peers）
    "fr_squad": _me_only(lambda p, g: int(party_size(p, g) >= 3 and all(installed(q, g) for q in _party(g)))),
    "fr_five": _me_only(lambda p, g: int(party_size(p, g) == 5 and all(installed(q, g) for q in _party(g)))),
    "fr_witness": _me_only(lambda p, g: int(any(q.pentas >= 1 for q in _friends_in_party(p, g)))),
    "fr_gift": _me_only(lambda p, g: int(p.pentas >= 1 and bool(_friends_in_party(p, g)))),
    # B.9：从 rep.bets 算（gate P3）
    **{k: _bet(k) for k in ("coin_bets", "coin_won", "coin_both", "coin_perfect", "coin_gain", "coin_bust",
                            "coin_underdog", "coin_refund")},
    # B.12.2
    "flash_casts": lambda p, g: flash_casts(p),
    "qcast": lambda p, g: round(s0(p, "SPELL1_CAST")),
    "wcast": lambda p, g: round(s0(p, "SPELL2_CAST")),
    "ecast": lambda p, g: round(s0(p, "SPELL3_CAST")),
}

# 由别的模块在事件发生时直接 +1 的计数项（不在本文件判定）
EXTERNAL = {"coin_allin"}      # P6：take_stake 之后余额 == 0 且押注前 ≥ 100
# 名人堂（HallOfFame._player）自己维护的计数项
BUILTIN = {"hidden_titles", "champs", "party_titles", "best_win_streak", "best_lose_streak",
           "cur_win_streak", "cur_lose_streak"}


# ---------- 2.0.2 计数：每局判断、能看历史（SPECIAL） ----------
def _hist(st) -> list:
    h = (st or {}).get("hist") or []
    return [x for x in h if isinstance(x, dict)]


def _ctr(st, k) -> int:
    return int(((st or {}).get("counters") or {}).get(k, 0) or 0)


def _days(st) -> dict:
    return (st or {}).get("days") or {}


def _today(g) -> str:
    return day_of(end_t(g))


def _six_all(p, pred) -> bool:
    r = _ranks(p)
    return bool(r) and all(pred(v) for v in r.values())


def _weekend_games(st, g) -> int:
    import datetime as _dt
    d = _dt.date.fromisoformat(_today(g))
    if d.weekday() == 5:
        sat = d
    elif d.weekday() == 6:
        sat = d - _dt.timedelta(days=1)
    else:
        return 0
    days = _days(st)
    return int(days.get(sat.isoformat(), 0) or 0) + int(days.get((sat + _dt.timedelta(days=1)).isoformat(), 0) or 0)


def _fr_crowns(p, g, st) -> bool:
    """我全场伤害第一且某个同队好友全场承伤第一，或者反过来。"""
    if not p.me or g is None:
        return False
    fr = _friends_in_party(p, g)
    r = _ranks(p)
    if not r or not fr:
        return False
    return any((r.get("dmg") == 1 and _ranks(q).get("tank") == 1) or (r.get("tank") == 1 and _ranks(q).get("dmg") == 1)
               for q in fr)


SPECIAL = {
    "sp_both_crowns": lambda p, g, st: _ranks(p).get("dmg") == 1 and _ranks(p).get("tank") == 1,
    "sp_hexagon": lambda p, g, st: _six_all(p, lambda v: v == 1),
    "sp_all_top3": lambda p, g, st: _six_all(p, lambda v: v <= 3),
    "sp_all_last": lambda p, g, st: g is not None and _six_all(p, lambda v: v == len(g.all)),
    "sp_penta_loss": lambda p, g, st: p.pentas >= 1 and not p.win,
    "sp_penta_steal": lambda p, g, st: p.pentas >= 1 and g is not None and share(p, g, "damage") < 0.20,
    "sp_penta_b2b": lambda p, g, st: p.pentas >= 1 and bool(_hist(st)) and int(_hist(st)[-1].get("pentas", 0) or 0) >= 1,
    "sp_redemption": lambda p, g, st: p.win and p.deaths == 0 and bool(_hist(st)) and int(_hist(st)[-1].get("d", 0) or 0) >= 10,
    "sp_one_trick5": lambda p, g, st: len(_hist(st)) >= 4 and all(h.get("champ") == p.champion for h in _hist(st)[-4:]),
    "sp_meta_answer": lambda p, g, st: p.win and len(_hist(st)) >= 4 and all(h.get("champ") == p.champion and h.get("win")
                                                                              for h in _hist(st)[-4:]),
    "sp_random10": lambda p, g, st: len(_hist(st)) >= 9 and len({h.get("champ") for h in _hist(st)[-9:]} | {p.champion}) == 10,
    "sp_grinder": lambda p, g, st: int(_days(st).get(_today(g), 0) or 0) + 1 >= 10,
    "sp_weekend15": lambda p, g, st: _weekend_games(st, g) + 1 >= 15,
    "sp_opener": lambda p, g, st: p.win and p.mvp and int(_days(st).get(_today(g), 0) or 0) == 0,
    "sp_midnight_penta": lambda p, g, st: p.pentas >= 1 and _local(g).tm_hour < 5,
    "sp_anniversary": lambda p, g, st: bool((st or {}).get("since")) and end_t(g) - float(st["since"]) >= 365 * 86400,
    "sp_no_kill_mvp": lambda p, g, st: p.kills == 0 and p.mvp and p.win,
    "sp_palindrome": lambda p, g, st: round(p.damage) >= 10000 and str(round(p.damage)) == str(round(p.damage))[::-1],
    "sp_round_dmg": lambda p, g, st: round(p.damage) >= 10000 and round(p.damage) % 1000 == 0,
    "sp_carried": lambda p, g, st: p.deaths >= 10 and p.win,
    "sp_dmg_no_kill": lambda p, g, st: g is not None and p.kills == 0 and is_top(p, team(p, g), "damage"),
    "sp_one_army": lambda p, g, st: g is not None and is_top(p, team(p, g), "taken") and is_top(p, team(p, g), "heal_team"),
    "sp_lighthouse": lambda p, g, st: g is not None and g.rift and g.length > 0 and p.vision >= 2.5 * g.length / 60,
    "sp_cs_machine": lambda p, g, st: g is not None and g.rift and g.length >= 1200 and p.cs / (g.length / 60) >= 10,
    "sp_hour_win": lambda p, g, st: g is not None and g.length >= 3600 and p.win,
    "sp_flawless35": lambda p, g, st: g is not None and g.length >= 2100 and p.deaths == 0,
    "sp_double_dragon": lambda p, g, st: p.tl["barons"] >= 1 and p.tl["elders"] >= 1,
    "sp_double_steal": lambda p, g, st: p.tl["baron_steals"] >= 1 and p.tl["dragon_steals"] >= 1,
    "sp_triple_ace": lambda p, g, st: p.tl["aces"] >= 3,
    "sp_alpha_omega": lambda p, g, st: bool(p.tl["fb"]) and p.pentas >= 1,
    "sp_shutout": lambda p, g, st: (p.win and g is not None and g.length >= 900
                                    and sum(q.kills for q in g.all if q.team != p.team) <= 3),
    "sp_stop_loss": lambda p, g, st: p.win and _ctr(st, "cur_lose_streak") >= 5,
    "sp_fall": lambda p, g, st: not p.win and _ctr(st, "cur_win_streak") >= 8,
    "sp_hof_legend": lambda p, g, st: any(rarity(h) == PRM for h in (p.new_hidden or [])),
    "sp_three_titles": lambda p, g, st: len(p.hidden or []) >= 3,
    "sp_five_titles": lambda p, g, st: len(p.hidden or []) >= 5,
    "sp_mvp_x3": lambda p, g, st: p.mvp and len(_hist(st)) >= 2 and all(h.get("mvp") for h in _hist(st)[-2:]),
    "sp_snowman": lambda p, g, st: g is not None and g.aram and p.deaths == 0 and p.kills + p.assists >= 15,
    # B.8
    "fr_crowns": _fr_crowns,
}


# ---------- 2.0.2 计数：绝对值（META） ----------
def _friends(ctx) -> list:
    fs = (ctx or {}).get("friends") or {}
    return [f for f in (fs.values() if isinstance(fs, dict) else fs) if isinstance(f, dict)]


def _duo_max(ctx, fn) -> int:
    return max((int(fn(f.get("duo") or {}) or 0) for f in _friends(ctx)), default=0)


def _pairs(d, *keys) -> int:
    pr = d.get("pairs") or {}
    return sum(int(pr.get(k, 0) or 0) for k in keys)


def _aff(ctx):
    from .friends import affinity
    wr = float((ctx or {}).get("wr_me", 0.5) or 0.5)
    return lambda d: affinity(int(d.get("games", 0) or 0), int(d.get("wins", 0) or 0), wr)[0]


def _coin(ctx, k) -> int:
    c = (ctx or {}).get("coins") or {}
    return int(c.get(k, 0) or 0)


def _loan(ctx, k) -> int:
    return int((((ctx or {}).get("coins") or {}).get("loan") or {}).get(k, 0) or 0)


def _fame_total() -> int:
    from .coins import FAME_TOTAL
    return FAME_TOTAL


MODES_EXCLUDED = ("PRACTICETOOL", "TUTORIAL")

META = {
    # B.4 / B.5 / B.7 / B.10
    "role_all": lambda st, ctx: min(_ctr(st, f"role_{pos}") for pos in POSITIONS),
    "modes": lambda st, ctx: len({m for m in ((st or {}).get("modes_seen") or []) if m and m not in MODES_EXCLUDED}),
    "sp_champs_won50": lambda st, ctx: int(len((st or {}).get("champ_wins_set") or []) >= 50),
    "sp_all_roles_win": lambda st, ctx: int(all(int(((st or {}).get("role_wins") or {}).get(pos, 0) or 0) >= 1 for pos in POSITIONS)),
    "ach_found": lambda st, ctx: len((st or {}).get("ach") or {}),
    # B.8（所有好友里取最大值）
    "fr_count": lambda st, ctx: len(_friends(ctx)),
    "fr_games": lambda st, ctx: _duo_max(ctx, lambda d: d.get("games")),
    "fr_wins": lambda st, ctx: _duo_max(ctx, lambda d: d.get("wins")),
    "fr_aff": lambda st, ctx: _duo_max(ctx, _aff(ctx)),
    "fr_ptitles": lambda st, ctx: _duo_max(ctx, lambda d: len(d.get("ptitles") or [])),
    "fr_streak": lambda st, ctx: _duo_max(ctx, lambda d: d.get("best_streak")),
    "fr_lstreak": lambda st, ctx: _duo_max(ctx, lambda d: d.get("worst_streak")),
    "fr_botlane": lambda st, ctx: _duo_max(ctx, lambda d: _pairs(d, "BOTTOM+UTILITY", "UTILITY+BOTTOM")),
    "fr_topjg": lambda st, ctx: _duo_max(ctx, lambda d: _pairs(d, "TOP+JUNGLE", "JUNGLE+TOP")),
    "fr_midjg": lambda st, ctx: _duo_max(ctx, lambda d: _pairs(d, "MIDDLE+JUNGLE", "JUNGLE+MIDDLE")),
    "fr_visit": lambda st, ctx: int((ctx or {}).get("friend_views", 0) or 0),
    "fr_days": lambda st, ctx: _duo_max(ctx, lambda d: len(d.get("days") or [])),
    # B.9（ctx["coins"] = Coins.meta_view()）
    "coin_peak": lambda st, ctx: _coin(ctx, "peak_earned"),     # Amendment 7 / gate P4d："赚到"口径
    "app_music_h": lambda st, ctx: _coin(ctx, "music_sec") // 3600,
    "app_tarot_days": lambda st, ctx: _coin(ctx, "tarot_days"),
    "app_tarot_run": lambda st, ctx: _coin(ctx, "tarot_run"),
    "app_launch_run": lambda st, ctx: _coin(ctx, "launch_run"),
    "fame_owned": lambda st, ctx: _coin(ctx, "fame_bought"),
    # 拥有全部：发的免费称号也算（fame_owned）；旧快照没有 fame_owned 时退回 fame_bought
    "fame_all": lambda st, ctx: int(max(_coin(ctx, "fame_owned"), _coin(ctx, "fame_bought")) >= _fame_total()),     # 名人堂目录总数只认 coins.FAME_TOTAL
    "fame_duels": lambda st, ctx: _coin(ctx, "fame_won"),
    "fame_hold_days": lambda st, ctx: _coin(ctx, "fame_hold_days"),
    # B.12.3（loan.stats）
    "loan_count": lambda st, ctx: _loan(ctx, "loans"),
    "loan_clean": lambda st, ctx: _loan(ctx, "clean"),
    "loan_max": lambda st, ctx: _loan(ctx, "max_hits"),
    "loan_capped": lambda st, ctx: _loan(ctx, "capped"),
    "loan_comeback": lambda st, ctx: _loan(ctx, "comeback"),
}
