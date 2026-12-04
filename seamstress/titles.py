"""称号、隐藏称号、组队称号、累计成就的定义。

- 普通称号（18 个）：按队内排名分配，每人一个、同队不重复，图鉴里一开始就能看到。
- 隐藏称号（82 个）：满足特殊条件才出现；第一次被触发时记进名人堂（谁、哪个英雄、那局数据）。
- 组队称号（100 多个，都是隐藏的）：和开黑队友一起达成；第一次达成时记进名人堂（队友、那局数据）。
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
    ("carry", "🔥", "输出机器", "Damage Machine", "队内对英雄伤害最高", "Most champion damage on the team"),
    ("tank", "🛡️", "人肉沙包", "Punching Bag", "队内承伤（含减免）最高", "Took the most damage on the team"),
    ("healer", "💚", "奶妈本妈", "Team Mom", "给队友的治疗和护盾最多", "Most healing and shielding on teammates"),
    ("slayer", "🗡️", "人头收割者", "Head Collector", "队内击杀最多（至少 5 杀）", "Most kills on the team (5+)"),
    ("helper", "🤝", "助攻之王", "Assist King", "队内助攻最多（至少 8 次）", "Most assists on the team (8+)"),
    ("rich", "💰", "峡谷富哥", "Big Spender", "队内经济最高", "Most gold on the team"),
    ("cc", "🧊", "控制狂魔", "Control Freak", "队内控制时长最长（至少 20 秒）", "Most crowd control on the team (20s+)"),
    ("wrecker", "🏗️", "拆迁办主任", "Demolition Crew", "召唤师峡谷里对防御塔伤害最高", "Most turret damage (Summoner's Rift)"),
    ("eyes", "👁️", "真眼大师", "All-Seeing Eye", "召唤师峡谷里视野得分最高", "Best vision score (Summoner's Rift)"),
    ("farmer", "🌾", "补刀机器", "Farming Simulator", "队内补刀最多", "Most CS on the team"),
    ("jungle", "🐗", "野区之王", "King of the Jungle", "队内打野怪最多", "Most jungle monsters on the team"),
    ("shield", "🫧", "护盾专家", "Bubble Wrap", "给队友的护盾最多", "Most shielding on teammates"),
    ("crit", "💥", "暴击之王", "Critical Hit", "队内单次暴击最高", "Biggest critical strike on the team"),
    ("spammer", "⌨️", "技能狂按", "Button Masher", "队内技能释放次数最多", "Cast the most abilities on the team"),
    ("survivor", "🐢", "苟命专家", "Survivor", "死亡不超过 2 次且 KDA 不错", "2 deaths or fewer with a good KDA"),
    ("courier", "📦", "峡谷快递员", "Delivery Service", "队内死亡最多（至少 7 次）", "Most deaths on the team (7+)"),
    ("spectator", "👻", "灰屏观众", "Spectator Mode", "队内死亡等待时间最长", "Spent the longest time dead on the team"),
    ("vibes", "🎉", "气氛组", "Vibe Check", "其他称号都被抢走了", "Every other title was taken"),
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
    ("double_penta", "🌠", "梅开二度", "Encore", "一局两次五杀", "Two pentakills in one game", lambda p, g: p.pentas >= 2),
    ("so_close", "😩", "就差一个", "So Close", "拿了四杀但没有五杀", "Quadra kill but no penta", lambda p, g: p.quadras >= 1 and p.pentas == 0),
    ("godlike", "⚡", "超神", "Godlike", "最大连杀达到 8", "Killing spree of 8+", lambda p, g: p.spree >= 8),
    ("legendary", "👑", "无人能挡", "Legendary", "最大连杀达到 15", "Killing spree of 15+", lambda p, g: p.spree >= 15),
    ("kills_25", "☠️", "屠夫", "The Butcher", "一局 25 杀以上", "25+ kills", lambda p, g: p.kills >= 25),
    ("lone_wolf", "🐺", "独行侠", "Lone Wolf", "10 杀以上但 0 助攻", "10+ kills with no assists", lambda p, g: p.kills >= 10 and p.assists == 0),
    ("kill_stealer", "🦅", "捡人头专家", "Kill Stealer", "15 杀以上但伤害占比不到 15%", "15+ kills with under 15% of team damage",
     lambda p, g: p.kills >= 15 and full_team(p, g) and share(p, g, "damage") < 0.15),
    ("bully", "😈", "专业抓人", "Bully", "同一个敌人被你杀了 6 次以上", "Killed the same enemy 6+ times",
     lambda p, g: max(p.tl["kills_on"].values(), default=0) >= 6),
    ("nemesis", "🥊", "宿敌", "Nemesis", "被同一个敌人杀了 5 次以上", "Killed by the same enemy 5+ times",
     lambda p, g: max(p.tl["killed_by"].values(), default=0) >= 5),
    ("first_blood", "🩸", "第一滴血", "First Blood", "拿下一血", "Draw first blood", lambda p, g: p.tl["fb"]),
    ("fb_victim", "🎁", "一血大礼包", "Gift Wrapped", "全场第一个阵亡", "First to die in the game", lambda p, g: p.tl["fb_victim"]),
    ("early_multi", "🚀", "开局即巅峰", "Peaked Early", "开局 5 分钟内拿下多杀", "Multi-kill in the first 5 minutes", lambda p, g: p.tl["early_multi"]),
    ("ace_finisher", "🧹", "团灭终结者", "Ace Finisher", "两次以上打出团灭的最后一击", "Finished 2+ aces", lambda p, g: p.tl["aces"] >= 2),
    # 存活 / 死亡
    ("deathless", "😇", "不死之身", "Untouchable", "0 死且击杀 + 助攻 ≥ 10", "No deaths with 10+ takedowns",
     lambda p, g: p.deaths == 0 and p.kills + p.assists >= 10),
    ("immortal", "🛐", "神仙下凡", "Immortal", "0 死且击杀 + 助攻 ≥ 25", "No deaths with 25+ takedowns",
     lambda p, g: p.deaths == 0 and p.kills + p.assists >= 25),
    ("saint", "🕊️", "圣人", "Saint", "0 杀 0 死，助攻 10 次以上", "0 kills, 0 deaths, 10+ assists",
     lambda p, g: p.kills == 0 and p.deaths == 0 and p.assists >= 10),
    ("pacifist", "☮️", "和平主义者", "Pacifist", "0 杀但助攻 15 次以上", "No kills but 15+ assists", lambda p, g: p.kills == 0 and p.assists >= 15),
    ("respawn", "💀", "复活币用光了", "Out of Extra Lives", "一局死亡 15 次以上", "Died 15+ times", lambda p, g: p.deaths >= 15),
    ("kda_monster", "📈", "KDA 怪兽", "KDA Monster", "有死亡但 KDA ≥ 15", "KDA of 15+ (with at least one death)",
     lambda p, g: p.deaths >= 1 and kda(p) >= 15),
    ("grey_screen", "🖤", "灰屏专业户", "Grey Screen Pro", "死亡等待超过整局的 35%", "Dead for over 35% of the game",
     lambda p, g: g.length > 0 and s0(p, "TOTAL_TIME_SPENT_DEAD") >= g.length * 0.35),
    ("long_life", "🧘", "长生不老", "Long Life", "连续存活超过 20 分钟", "Stayed alive 20+ minutes in a row",
     lambda p, g: s0(p, "LONGEST_TIME_SPENT_LIVING") >= 1200),
    ("steady", "🐕", "稳如老狗", "Steady", "第一次阵亡在 25 分钟之后", "First death after 25 minutes",
     lambda p, g: p.tl["first_death"] is not None and p.tl["first_death"] >= 1500),
    ("iron_head", "🗼", "铁头娃", "Tower Diver", "被防御塔击杀 2 次以上", "Killed by turrets 2+ times", lambda p, g: p.tl["by_turret"] >= 2),
    ("minion_food", "🐛", "被小兵教育了", "Minion Food", "被小兵击杀", "Killed by minions", lambda p, g: p.tl["by_minion"] >= 1),
    ("monster_snack", "🐉", "野怪的晚餐", "Monster Snack", "被野怪或史诗野怪击杀", "Killed by a monster", lambda p, g: p.tl["by_monster"] >= 1),
    ("never_give_up", "💪", "越挫越勇", "Never Give Up", "死亡 10 次以上但赢了", "Died 10+ times and still won", lambda p, g: p.deaths >= 10 and p.win),
    # 伤害
    ("one_man", "⚔️", "一个人的战争", "One-Man Army", "伤害占全队 40% 以上", "40%+ of team damage",
     lambda p, g: full_team(p, g) and share(p, g, "damage") >= 0.40),
    ("tragic", "🥀", "虽败犹荣", "Tragic Hero", "输了但全场伤害第一", "Lost but had the most damage of everyone",
     lambda p, g: not p.win and is_top(p, g.all, "damage")),
    ("lone_hero", "🦸", "孤勇者", "Lone Hero", "输了但伤害、承伤都是队内第一",
     "Lost but led the team in damage and damage taken",
     lambda p, g: not p.win and full_team(p, g) and is_top(p, team(p, g), "damage") and is_top(p, team(p, g), "taken")),
    ("dmg_50k", "📢", "伤害爆表", "Off the Charts", "对英雄伤害 5 万以上", "50k+ champion damage", lambda p, g: p.damage >= 50000),
    ("dmg_100k", "☢️", "十万伏特", "Hundred Thousand Volts", "对英雄伤害 10 万以上", "100k+ champion damage", lambda p, g: p.damage >= 100000),
    ("true_dmg", "🎯", "真实之力", "True Power", "真实伤害占自己伤害一半以上", "Over half your damage was true damage",
     lambda p, g: p.damage >= 10000 and s0(p, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS") >= p.damage * 0.5),
    ("pure_magic", "🔮", "纯种法师", "Pure Mage", "95% 以上伤害是魔法伤害", "95%+ magic damage",
     lambda p, g: p.damage >= 10000 and s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS") >= p.damage * 0.95),
    ("pure_physical", "🪓", "物理学圣剑", "Physics Enjoyer", "95% 以上伤害是物理伤害", "95%+ physical damage",
     lambda p, g: p.damage >= 10000 and s0(p, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS") >= p.damage * 0.95),
    ("one_shot", "🔪", "一刀九九九", "One Shot", "单次暴击 1500 以上", "A 1500+ critical strike",
     lambda p, g: s0(p, "LARGEST_CRITICAL_STRIKE") >= 1500),
    ("carried", "🛋️", "躺赢", "Carried", "赢了但伤害占比不到 10%", "Won with under 10% of team damage",
     lambda p, g: p.win and full_team(p, g) and g.length >= 600 and share(p, g, "damage") < 0.10),
    ("tourist", "📸", "峡谷观光客", "Sightseer", "伤害占比不到 8%", "Under 8% of team damage",
     lambda p, g: full_team(p, g) and g.length >= 600 and share(p, g, "damage") < 0.08),
    ("value", "🏷️", "性价比之王", "Best Value", "每 1 金币打出 3.5 以上伤害", "3.5+ damage per gold",
     lambda p, g: p.gold >= 5000 and p.damage / p.gold >= 3.5),
    ("gold_sink", "🕳️", "吞金兽", "Gold Sink", "队内经济最高但伤害最低", "Most gold on the team but the least damage",
     lambda p, g: full_team(p, g) and is_top(p, team(p, g), "gold") and is_bottom(p, team(p, g), "damage")),
    ("glass_cannon", "🥂", "玻璃大炮", "Glass Cannon", "队内伤害最高，死亡也最多", "Most damage and most deaths on the team",
     lambda p, g: full_team(p, g) and p.deaths >= 6 and is_top(p, team(p, g), "damage") and is_top(p, team(p, g), "deaths")),
    ("objective", "🏛️", "资源控", "Objective Hunter", "对史诗目标伤害 3 万以上", "30k+ damage to objectives",
     lambda p, g: s0(p, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES") >= 30000),
    # 承伤 / 治疗
    ("wall", "🧱", "叹息之墙", "The Wall", "承伤 + 减免 10 万以上", "100k+ damage taken and mitigated",
     lambda p, g: p.taken + p.mitigated >= 100000),
    ("sponge", "🧽", "海绵宝宝", "Sponge", "承伤 8 万以上", "80k+ damage taken", lambda p, g: p.taken >= 80000),
    ("tumbler", "🪆", "不倒翁", "Weeble", "承伤 6 万以上但死亡不超过 2 次", "60k+ damage taken with 2 deaths or fewer",
     lambda p, g: p.taken >= 60000 and p.deaths <= 2),
    ("paper", "📄", "纸糊的", "Paper Thin", "承伤不到 1 万却死了 8 次以上", "Under 10k damage taken but 8+ deaths",
     lambda p, g: p.taken > 0 and p.taken < 10000 and p.deaths >= 8),
    ("fountain", "⛲", "生命之泉", "Fountain of Life", "给队友治疗 + 护盾 2 万以上", "20k+ healing and shielding on teammates",
     lambda p, g: p.heal_team >= 20000),
    ("vampire", "🧛", "吸血鬼", "Vampire", "自我治疗 3 万以上", "30k+ self-healing",
     lambda p, g: p.heal - s0(p, "TOTAL_HEAL_ON_TEAMMATES") >= 30000),
    ("bubble", "🫧", "泡泡大师", "Bubble Master", "给队友护盾 1.5 万以上", "15k+ shielding on teammates",
     lambda p, g: p.shield_team >= 15000),
    # 控制
    ("time_stop", "⏸️", "时间停止", "Time Stop", "控制别人 2 分钟以上", "2+ minutes of crowd control",
     lambda p, g: p.cc >= 120),
    # 经济 / 发育
    ("tycoon", "🏦", "富可敌国", "Tycoon", "经济 2.5 万以上", "25k+ gold", lambda p, g: p.gold >= 25000),
    ("broke", "🪙", "穷光蛋赢家", "Broke Winner", "全场经济最低但赢了", "Least gold of everyone and still won",
     lambda p, g: p.win and len(g.all) >= 8 and is_bottom(p, g.all, "gold")),
    ("cs_300", "🍞", "补刀狂魔", "Farm Lord", "补刀 300 以上", "300+ CS", lambda p, g: p.cs >= 300),
    ("cs_10", "⏱️", "每分钟十刀", "Ten Per Minute", "15 分钟以上的对局每分钟补刀 10 个", "10 CS per minute in a 15+ min game",
     lambda p, g: g.length >= 900 and p.cs / (g.length / 60) >= 10),
    ("jungle_thief", "🦝", "野区小偷", "Jungle Thief", "在对面野区打了 30 个以上野怪", "30+ monsters in the enemy jungle",
     lambda p, g: s0(p, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE") >= 30),
    ("vegan", "🥗", "素食主义者", "Vegetarian", "召唤师峡谷 20 分钟以上补刀不到 10", "Under 10 CS in a 20+ min Rift game",
     lambda p, g: g.rift and g.length >= 1200 and S(p, "MINIONS_KILLED") is not None and p.cs < 10),
    ("speed_18", "🆙", "火速满级", "Max Level Rush", "25 分钟内到 18 级", "Level 18 within 25 minutes",
     lambda p, g: 0 < g.length < 1500 and s0(p, "LEVEL", "CHAMP_LEVEL") >= 18),
    ("level_gap", "📉", "等级压制受害者", "Level Gap", "比队内最高等级低 4 级以上", "4+ levels below your team's highest",
     lambda p, g: max(s0(q, "LEVEL", "CHAMP_LEVEL") for q in team(p, g)) - s0(p, "LEVEL", "CHAMP_LEVEL") >= 4
     and S(p, "LEVEL", "CHAMP_LEVEL") is not None),
    # 视野
    ("ward_40", "🕯️", "插眼狂魔", "Ward Spammer", "插眼 40 个以上", "Placed 40+ wards", lambda p, g: s0(p, "WARD_PLACED") >= 40),
    ("ward_hunter", "🔦", "排眼专家", "Ward Hunter", "排眼 15 个以上", "Cleared 15+ wards", lambda p, g: s0(p, "WARD_KILLED") >= 15),
    ("vision_100", "🔭", "视野之神", "Vision God", "视野得分 100 以上", "Vision score of 100+", lambda p, g: p.vision >= 100),
    ("blind", "🕶️", "闭眼玩家", "Eyes Closed", "召唤师峡谷 20 分钟以上一个眼都没插", "No wards in a 20+ min Rift game",
     lambda p, g: g.rift and g.length >= 1200 and S(p, "WARD_PLACED") == 0),
    # 推塔 / 目标
    ("tower_10k", "🔨", "拆塔狂", "Tower Smasher", "对防御塔伤害 1 万以上", "10k+ turret damage", lambda p, g: p.turrets >= 10000),
    ("tower_4", "🏚️", "推塔专家", "Siege Master", "一局摧毁 4 座以上防御塔", "Destroyed 4+ turrets", lambda p, g: s0(p, "TURRETS_KILLED") >= 4),
    ("inhib_2", "💎", "水晶杀手", "Inhibitor Hunter", "一局摧毁 2 个以上水晶", "Destroyed 2+ inhibitors", lambda p, g: s0(p, "BARRACKS_KILLED") >= 2),
    ("baron_slayer", "🐲", "男爵杀手", "Baron Slayer", "亲手击杀纳什男爵", "Last-hit Baron Nashor", lambda p, g: p.tl["barons"] >= 1),
    ("baron_thief", "🥷", "偷龙大盗", "Baron Thief", "抢下纳什男爵", "Stole Baron Nashor", lambda p, g: p.tl["baron_steals"] >= 1),
    ("dragon_thief", "🦎", "抢龙贼", "Dragon Thief", "抢下小龙", "Stole a dragon", lambda p, g: p.tl["dragon_steals"] >= 1),
    ("elder", "🔥", "远古龙使者", "Elder's Chosen", "亲手击杀远古巨龙", "Last-hit the Elder Dragon", lambda p, g: p.tl["elders"] >= 1),
    # 技能
    ("keyboard", "⌨️", "键盘侠", "Keyboard Warrior", "技能释放 800 次以上", "Cast abilities 800+ times", lambda p, g: spells(p) >= 800),
    ("ult_40", "💫", "大招狂人", "Ultimate Fan", "大招释放 40 次以上", "Cast your ultimate 40+ times", lambda p, g: s0(p, "SPELL4_CAST") >= 40),
    ("no_ult", "🙃", "忘了有大招", "Forgot the Ultimate", "10 分钟以上的对局一次大招都没放", "No ultimate cast in a 10+ min game",
     lambda p, g: g.length >= 600 and S(p, "SPELL4_CAST") == 0),
    ("flash_25", "✨", "闪现狂魔", "Flash Addict", "召唤师技能用了 25 次以上", "Used summoner spells 25+ times",
     lambda p, g: s0(p, "SUMMON_SPELL1_CAST") + s0(p, "SUMMON_SPELL2_CAST") >= 25),
    # 趣味数字
    ("lucky_7", "🍀", "幸运七", "Lucky Seven", "战绩正好 7/7/7", "Exactly 7/7/7", lambda p, g: p.kills == p.deaths == p.assists == 7),
    ("ocd", "📐", "强迫症", "Perfectly Balanced", "击杀、死亡、助攻一样多", "Same number of kills, deaths and assists",
     lambda p, g: p.kills == p.deaths == p.assists > 0 and p.kills != 7),
    ("zero", "🫥", "空气", "Thin Air", "10 分钟以上的对局 0/0/0", "0/0/0 in a 10+ min game",
     lambda p, g: g.length >= 600 and p.kills == p.deaths == p.assists == 0),
    ("everywhere", "🌐", "无处不在", "Everywhere", "参团率 90% 以上（全队至少 20 杀）", "90%+ kill participation (20+ team kills)",
     lambda p, g: sum(q.kills for q in team(p, g)) >= 20 and kp(p, g) >= 0.9),
    ("invisible", "🫣", "隐身了", "Gone Missing", "参团率不到 20%（全队至少 20 杀）", "Under 20% kill participation (20+ team kills)",
     lambda p, g: sum(q.kills for q in team(p, g)) >= 20 and kp(p, g) < 0.2),
    # 对局走势
    ("blitz", "⚡", "闪电战", "Blitzkrieg", "15 分钟内获胜", "Won in under 15 minutes", lambda p, g: p.win and 0 < g.length < 900),
    ("marathon", "🏃", "持久战之王", "Marathon Winner", "45 分钟以上的对局获胜", "Won a 45+ minute game", lambda p, g: p.win and g.length >= 2700),
    ("comeback_mvp", "🔄", "逆风翻盘王", "Comeback Kid", "落后 8 个人头以上翻盘，并且是队内 MVP",
     "Team MVP in a win after being 8+ kills behind",
     lambda p, g: p.win and p.mvp and g.deficit.get(p.team, 0) >= 8),
    ("no_surrender", "🏳️", "我没投", "Didn't Vote Yes", "投降输了但自己 KDA ≥ 5", "Lost to a surrender with a KDA of 5+",
     lambda p, g: not p.win and bool(s0(p, "GAME_ENDED_IN_SURRENDER", "GAME_ENDED_IN_EARLY_SURRENDER")) and kda(p) >= 5),
]

# ---------- 组队称号（和开黑队友一起达成；cond(party, g) -> bool，party 是我方开黑成员） ----------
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


R, E, L = "rare", "epic", "legendary"
PARTY = [
    # —— 对局走势 ——
    _P("pflow", L, "comeback", "🔄", "大翻盘", "The Comeback", "落后 8 个人头以上后翻盘获胜", "Won after being 8+ kills behind",
       lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) >= 8),
    _P("pflow", E, "thrown", "🫠", "被大翻盘", "Thrown", "领先 8 个人头以上被翻盘", "Lost after being 8+ kills ahead",
       lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) >= 8),
    _P("pflow", L, "comeback_15", "🌋", "绝地翻盘", "Miracle Comeback", "落后 15 个人头以上翻盘获胜", "Won after being 15+ kills behind",
       lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) >= 15),
    _P("pflow", L, "throw_15", "🎢", "惊天大翻车", "Epic Throw", "领先 15 个人头以上还输了", "Lost after being 15+ kills ahead",
       lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) >= 15),
    _P("pflow", E, "rollercoaster", "🎠", "过山车", "Rollercoaster", "同一局里既领先过 5 个人头，也落后过 5 个人头", "Both 5+ kills ahead and 5+ behind at some point",
       lambda pt, g: g.lead.get(g.my_team, 0) >= 5 and g.deficit.get(g.my_team, 0) >= 5),
    _P("pflow", E, "stomp", "🦶", "碾压局", "Stomp", "以 20 个人头以上的优势获胜", "Won by 20+ kills",
       lambda pt, g: g.my_win and g.kill_diff >= 20),
    _P("pflow", R, "stomped", "🥴", "被碾压", "Stomped", "以 20 个人头以上的劣势输掉", "Lost by 20+ kills",
       lambda pt, g: not g.my_win and g.kill_diff <= -20),
    _P("pflow", R, "wire_to_wire", "📏", "一路领先", "Wire to Wire", "赢了，并且全程没落后过人头", "Won without ever being behind on kills",
       lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) == 0 and g.team_kills(g.my_team) >= 5),
    _P("pflow", R, "never_ahead", "🌫️", "从未领先", "Never Ahead", "输了，并且全程没领先过人头", "Lost without ever leading on kills",
       lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) == 0),
    _P("pflow", R, "photo_finish", "📸", "险胜", "Photo Finish", "赢了，人头差在 2 个以内", "Won with kills within 2 of the enemy",
       lambda pt, g: g.my_win and abs(g.kill_diff) <= 2),
    _P("pflow", R, "heartbreak", "💔", "惜败", "Heartbreaker", "输了，人头差在 2 个以内", "Lost with kills within 2 of the enemy",
       lambda pt, g: not g.my_win and abs(g.kill_diff) <= 2),
    _P("pflow", E, "kills_dont_matter", "🎯", "人头不重要", "Kills Don't Matter", "人头比对面少 5 个以上，但赢了", "Won while 5+ kills behind at the end",
       lambda pt, g: g.my_win and g.kill_diff <= -5),
    _P("pflow", E, "kills_lost", "🪙", "人头赢了，局输了", "Won the Kills, Lost the Game", "人头比对面多 5 个以上，但输了", "Lost while 5+ kills ahead at the end",
       lambda pt, g: not g.my_win and g.kill_diff >= 5),
    _P("pflow", R, "enemy_ff", "🏳️", "对面投了", "They Gave Up", "对面投降，我们赢了", "Won by enemy surrender",
       lambda pt, g: g.my_win and _surr(pt)),
    _P("pflow", R, "early_ff", "🚪", "早早投降", "Early Exit", "20 分钟内投降输掉", "Surrendered before 20 minutes",
       lambda pt, g: not g.my_win and _surr(pt) and g.length < 1200),
    _P("pflow", R, "no_ff", "🧗", "坚持到最后", "To the Bitter End", "输了也没投，打满 30 分钟以上", "Lost a 30+ minute game without surrendering",
       lambda pt, g: not g.my_win and not _surr(pt) and g.length >= 1800),
    _P("pflow", E, "party_speedrun", "🏎️", "组队速通", "Speedrun Squad", "15 分钟内获胜（大乱斗 13 分钟）", "Won in under 15 minutes (13 in ARAM)",
       lambda pt, g: g.my_win and 0 < g.length < (780 if g.aram else 900)),
    _P("pflow", R, "party_marathon", "🕰️", "组队持久战", "Endurance Squad", "一起打了 40 分钟以上", "Played a 40+ minute game together",
       lambda pt, g: g.length >= 2400),
    _P("pflow", E, "marathon_win", "🏃", "马拉松冠军", "Marathon Champions", "50 分钟以上的对局获胜", "Won a 50+ minute game",
       lambda pt, g: g.my_win and g.length >= 3000),
    _P("pflow", L, "ultra_marathon", "⏳", "一小时之战", "The Hour War", "一起打了 60 分钟以上", "Played a 60+ minute game together",
       lambda pt, g: g.length >= 3600),
    _P("pflow", R, "bloodbath", "🩸", "血战", "Bloodbath", "全场加起来 100 个人头以上", "100+ total kills in the game",
       lambda pt, g: sum(p.kills for p in g.all) >= 100),
    _P("pflow", E, "cold_war", "🧊", "冷战", "Cold War", "20 分钟以上的对局，全场人头不到 15 个", "Under 15 total kills in a 20+ minute game",
       lambda pt, g: g.length >= 1200 and sum(p.kills for p in g.all) < 15),
    _P("pflow", E, "one_sided", "🧱", "单方面压制", "One-Sided", "赢了，对面全队不到 6 个人头", "Won with the enemy under 6 kills",
       lambda pt, g: g.my_win and _ek(g) <= 5 and g.length >= 600),
    _P("pflow", L, "clean_sheet", "🧼", "零封", "Clean Sheet", "赢了，对面一个人头都没拿到", "Won without the enemy getting a single kill",
       lambda pt, g: g.my_win and _ek(g) == 0 and g.length >= 600),
    # —— 击杀 ——
    _P("pkill", L, "penta_escort", "🎖️", "五杀护航", "Penta Escort", "开黑队友里有人拿下五杀", "A party member got a pentakill",
       lambda pt, g: any(p.pentas for p in pt)),
    _P("pkill", L, "double_penta_party", "🌠", "双五杀", "Double Penta", "两个开黑队友各拿一次五杀", "Two party members each got a pentakill",
       lambda pt, g: sum(1 for p in pt if p.pentas) >= 2),
    _P("pkill", E, "quadra_party", "4️⃣", "四杀聚会", "Quadra Party", "两个以上开黑队友拿到四杀", "Two or more party members got a quadra kill",
       lambda pt, g: sum(1 for p in pt if p.quadras or p.pentas) >= 2),
    _P("pkill", E, "triple_party", "3️⃣", "三杀接力", "Triple Relay", "三个以上开黑队友拿到三杀", "Three or more party members got a triple kill",
       lambda pt, g: sum(1 for p in pt if p.triples or p.quadras or p.pentas) >= 3),
    _P("pkill", E, "ace_squad", "💣", "团灭小队", "Ace Squad", "我方打出 3 次以上团灭", "Your team aced the enemy 3+ times",
       lambda pt, g: g.aces.get(g.my_team, 0) >= 3),
    _P("pkill", L, "ace_6", "☄️", "团灭机器", "Ace Machine", "我方打出 6 次以上团灭", "Your team aced the enemy 6+ times",
       lambda pt, g: g.aces.get(g.my_team, 0) >= 6),
    _P("pkill", E, "twin_stars", "♊", "双子星", "Twin Stars", "两个开黑队友各拿 10 杀以上", "Two party members with 10+ kills each",
       lambda pt, g: sum(1 for p in pt if p.kills >= 10) >= 2),
    _P("pkill", L, "triple_threat", "🔱", "三叉戟", "Triple Threat", "三个开黑队友各拿 10 杀以上", "Three party members with 10+ kills each",
       lambda pt, g: sum(1 for p in pt if p.kills >= 10) >= 3),
    _P("pkill", R, "everyone_scores", "🍰", "人人有份", "Everyone Scores", "开黑的每个人都拿了 5 杀以上", "Every party member got 5+ kills",
       lambda pt, g: all(p.kills >= 5 for p in pt)),
    _P("pkill", E, "party_kills_50", "⚔️", "五十斩", "Fifty Slain", "开黑队友加起来 50 杀以上", "Party members got 50+ kills combined",
       lambda pt, g: _sum(pt, "kills") >= 50),
    _P("pkill", L, "party_kills_80", "🗡️", "八十斩", "Eighty Slain", "开黑队友加起来 80 杀以上", "Party members got 80+ kills combined",
       lambda pt, g: _sum(pt, "kills") >= 80),
    _P("pkill", E, "kill_monopoly", "🎩", "人头垄断", "Kill Monopoly", "开黑队友拿了全队 80% 以上的人头（全队 20 杀以上）", "Party got 80%+ of team kills (20+ team kills)",
       lambda pt, g: g.team_kills(g.my_team) >= 20 and len(g.teams.get(g.my_team, [])) > len(pt) and _sum(pt, "kills") >= 0.8 * g.team_kills(g.my_team)),
    _P("pkill", E, "one_carry", "🎒", "一人背全队", "One-Man Backpack", "一个人的击杀是其他开黑队友加起来的 3 倍以上", "One member had 3x the kills of the other party members combined",
       lambda pt, g: (lambda ks: ks[0] >= 10 and ks[0] >= 3 * max(1, sum(ks[1:])))(sorted((p.kills for p in pt), reverse=True))),
    _P("pkill", R, "fb_party", "🩸", "一血小队", "First Blood Squad", "开黑队友拿下一血", "A party member drew first blood",
       lambda pt, g: any(p.tl["fb"] for p in pt)),
    _P("pkill", R, "fb_gift_party", "🎁", "一血快递", "First Blood Delivery", "开黑队友是全场第一个阵亡的", "A party member was the first to die",
       lambda pt, g: any(p.tl["fb_victim"] for p in pt)),
    _P("pkill", E, "spree_relay", "🔥", "连杀接力", "Spree Relay", "两个开黑队友各打出 5 连杀以上", "Two party members each had a 5+ killing spree",
       lambda pt, g: sum(1 for p in pt if p.spree >= 5) >= 2),
    _P("pkill", E, "godlike_escort", "⚡", "超神护航", "Godlike Escort", "开黑队友打出 8 连杀以上", "A party member had an 8+ killing spree",
       lambda pt, g: any(p.spree >= 8 for p in pt)),
    _P("pkill", R, "assist_kings", "🤝", "助攻天团", "Assist Kings", "开黑的每个人都有 15 个以上助攻", "Every party member had 15+ assists",
       lambda pt, g: all(p.assists >= 15 for p in pt)),
    _P("pkill", E, "peace_win", "🕊️", "和平主义胜利", "Peaceful Victory", "赢了，但开黑队友加起来不到 4 个人头", "Won with under 4 party kills combined",
       lambda pt, g: g.my_win and _sum(pt, "kills") <= 3 and g.length >= 900),
    _P("pkill", R, "mirror_kda", "🪞", "镜像", "Mirror Match", "两个开黑队友的 KDA 一模一样", "Two party members ended with identical K/D/A",
       lambda pt, g: len({_kda_t(p) for p in pt}) < len(pt) and any(sum(_kda_t(p)) > 0 for p in pt)),
    _P("pkill", E, "even_split", "⚖️", "平分秋色", "Even Split", "开黑队友击杀数都在 5 杀以上，而且相差不超过 1", "Every party member got 5+ kills, all within 1 of each other",
       lambda pt, g: min(p.kills for p in pt) >= 5 and max(p.kills for p in pt) - min(p.kills for p in pt) <= 1),
    _P("pkill", E, "shared_victim", "🎯", "共同的出气筒", "Shared Punching Bag", "同一个敌人被每个开黑队友都杀了 2 次以上", "Every party member killed the same enemy 2+ times",
       lambda pt, g: _common_key(pt, "kills_on", 2)),
    _P("pkill", R, "greedy_squad", "🍖", "抢人头小队", "Greedy Squad", "开黑的每个人击杀都比助攻多", "Every party member had more kills than assists",
       lambda pt, g: all(p.kills > p.assists for p in pt) and _sum(pt, "kills") >= 10),
    _P("pkill", R, "support_squad", "💐", "辅助天团", "Support Squad", "开黑的每个人助攻都是击杀的两倍以上（10 助攻以上）", "Every party member had 2x assists vs kills (10+ assists)",
       lambda pt, g: all(p.assists >= 10 and p.assists >= 2 * p.kills for p in pt)),
    # —— 生存 ——
    _P("plife", E, "iron_squad", "🛡️", "铁桶阵", "Iron Squad", "赢了，并且开黑的每个人都没超过 2 次死亡", "Won with every party member at 2 deaths or fewer",
       lambda pt, g: g.my_win and all(p.deaths <= 2 for p in pt)),
    _P("plife", L, "deathless_party", "😇", "全员不死", "No One Dies", "开黑的每个人都是 0 死", "Every party member finished with 0 deaths",
       lambda pt, g: all(p.deaths == 0 for p in pt) and g.length >= 600),
    _P("plife", E, "immortal_duo", "👼", "不死二人组", "Immortal Duo", "两个开黑队友都 0 死且击杀 + 助攻 ≥ 10", "Two party members with 0 deaths and 10+ takedowns",
       lambda pt, g: sum(1 for p in pt if p.deaths == 0 and p.kills + p.assists >= 10) >= 2),
    _P("plife", R, "feed_squad", "🍗", "组团送", "Feeding Frenzy", "开黑成员加起来死了 30 次以上", "Party members died 30+ times combined",
       lambda pt, g: _sum(pt, "deaths") >= 30),
    _P("plife", E, "grey_party", "⚰️", "灰屏派对", "Grey Screen Party", "开黑成员加起来死了 45 次以上", "Party members died 45+ times combined",
       lambda pt, g: _sum(pt, "deaths") >= 45),
    _P("plife", R, "all_in_lost", "🌧️", "一起挨打", "Shared Misery", "输了，并且开黑的每个人死亡都比击杀多", "Lost with every party member dying more than killing",
       lambda pt, g: not g.my_win and all(p.deaths > p.kills for p in pt)),
    _P("plife", R, "same_deaths", "🔗", "同生共死", "Live Together, Die Together", "开黑的每个人死亡次数一样（3 次以上）", "Every party member died the same number of times (3+)",
       lambda pt, g: len({p.deaths for p in pt}) == 1 and pt[0].deaths >= 3),
    _P("plife", R, "tower_divers", "🗼", "越塔小分队", "Tower Divers", "开黑队友加起来被防御塔打死 3 次以上", "Party members died to turrets 3+ times combined",
       lambda pt, g: sum(p.tl["by_turret"] for p in pt) >= 3),
    _P("plife", E, "minion_snack", "🐜", "小兵的晚餐", "Minion Dinner", "有开黑队友被小兵打死", "A party member died to minions",
       lambda pt, g: any(p.tl["by_minion"] for p in pt)),
    _P("plife", E, "monster_snack_party", "🐗", "野怪的晚餐", "Monster Dinner", "有开黑队友被野怪打死", "A party member died to a jungle monster",
       lambda pt, g: any(p.tl["by_monster"] for p in pt)),
    _P("plife", E, "shared_nemesis", "👿", "共同的宿敌", "Shared Nemesis", "同一个敌人把每个开黑队友都杀了 2 次以上", "The same enemy killed every party member 2+ times",
       lambda pt, g: _common_key(pt, "killed_by", 2)),
    _P("plife", R, "dead_time", "⌛", "看了很久的灰屏", "Long Grey Screen", "开黑队友加起来死亡时间超过 10 分钟", "Party members spent 10+ minutes dead combined",
       lambda pt, g: _ssum(pt, "TOTAL_TIME_SPENT_DEAD") >= 600),
    _P("plife", E, "long_lived", "🐢", "长寿小队", "Long-Lived", "开黑的每个人都有一次活了 10 分钟以上", "Every party member survived 10+ minutes in one life",
       lambda pt, g: all(s0(p, "LONGEST_TIME_SPENT_LIVING") >= 600 for p in pt)),
    # —— 输出 / 坦度 / 治疗 ——
    _P("pdmg", L, "dmg_sweep", "🏆", "伤害包揽", "Damage Sweep", "全场伤害前几名都是开黑队友", "Party members hold the top damage spots in the game",
       lambda pt, g: len(pt) >= 2 and {id(p) for p in sorted(g.all, key=lambda q: -q.damage)[:len(pt)]} == {id(p) for p in pt}),
    _P("pdmg", R, "top_dmg_party", "💥", "全场最痛", "Hardest Hitter", "全场伤害最高的是开黑队友", "A party member dealt the most damage in the game",
       lambda pt, g: _top_game(pt, g, "damage")),
    _P("pdmg", R, "top_taken_party", "🧱", "全场最肉", "Biggest Wall", "全场承伤最高的是开黑队友", "A party member took the most damage in the game",
       lambda pt, g: _top_game(pt, g, "taken")),
    _P("pdmg", R, "top_heal_party", "💚", "全场最奶", "Biggest Healer", "全场治疗最高的是开黑队友", "A party member healed the most in the game",
       lambda pt, g: _top_game(pt, g, "heal")),
    _P("pdmg", E, "triple_crown", "👑", "三冠王", "Triple Crown", "全场伤害、承伤、治疗第一都是开黑队友", "Party members top the game in damage, damage taken and healing",
       lambda pt, g: _top_game(pt, g, "damage") and _top_game(pt, g, "taken") and _top_game(pt, g, "heal")),
    _P("pdmg", E, "sword_shield", "🗡️", "矛与盾", "Sword and Shield", "一个开黑队友队内伤害最高，另一个队内承伤最高", "One member led the team in damage, another in damage taken",
       lambda pt, g: (lambda t: any(is_top(p, t, "damage") for p in pt) and any(is_top(p, t, "taken") and not is_top(p, t, "damage") for p in pt))(team(pt[0], g))),
    _P("pdmg", R, "dmg_each_30k", "🔪", "人均三万", "30K Each", "开黑的每个人伤害都在 3 万以上", "Every party member dealt 30,000+ damage",
       lambda pt, g: all(p.damage >= 30000 for p in pt)),
    _P("pdmg", E, "dmg_200k", "☢️", "二十万伤害", "200K Damage", "开黑队友加起来伤害 20 万以上", "Party members dealt 200,000+ damage combined",
       lambda pt, g: _sum(pt, "damage") >= 200000),
    _P("pdmg", R, "sandbags", "🥊", "沙包小队", "Sandbags", "开黑队友加起来承伤 20 万以上", "Party members took 200,000+ damage combined",
       lambda pt, g: _sum(pt, "taken") >= 200000),
    _P("pdmg", E, "fortress", "🏰", "铜墙铁壁", "Fortress", "开黑队友加起来减免伤害 15 万以上", "Party members mitigated 150,000+ damage combined",
       lambda pt, g: _sum(pt, "mitigated") >= 150000),
    _P("pdmg", R, "nurses", "🩹", "护士站", "Nurses' Station", "开黑队友给队友的治疗和护盾加起来 2 万以上", "Party members healed and shielded allies for 20,000+ combined",
       lambda pt, g: _sum(pt, "heal_team") >= 20000),
    _P("pdmg", E, "bubble_wrap", "🫧", "泡泡纸", "Bubble Wrap", "开黑队友给队友的护盾加起来 1.5 万以上", "Party members shielded allies for 15,000+ combined",
       lambda pt, g: _sum(pt, "shield_team") >= 15000),
    _P("pdmg", R, "cc_chain", "⛓️", "控制链", "CC Chain", "开黑队友加起来控制时间 2 分钟以上", "Party members applied 2+ minutes of crowd control combined",
       lambda pt, g: _sum(pt, "cc") >= 120),
    _P("pdmg", E, "magic_and_steel", "🔮", "魔武双修", "Magic and Steel", "一个开黑队友 80% 以上是魔法伤害，另一个 80% 以上是物理伤害", "One member dealt 80%+ magic damage, another 80%+ physical",
       lambda pt, g: any(p.damage >= 5000 and s0(p, "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS") >= 0.8 * p.damage for p in pt)
       and any(p.damage >= 5000 and s0(p, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS") >= 0.8 * p.damage for p in pt)),
    _P("pdmg", E, "true_squad", "🎯", "真实伤害小队", "True Damage Squad", "开黑队友加起来真实伤害 3 万以上", "Party members dealt 30,000+ true damage combined",
       lambda pt, g: _ssum(pt, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS") >= 30000),
    _P("pdmg", E, "crit_party", "🎲", "暴击时刻", "Critical Moment", "开黑队友打出 2000 以上的暴击", "A party member landed a 2,000+ critical strike",
       lambda pt, g: any(s0(p, "LARGEST_CRITICAL_STRIKE") >= 2000 for p in pt)),
    _P("pdmg", R, "passengers", "🛋️", "躺赢小队", "Passengers", "赢了，但开黑队友伤害加起来不到全队 30%", "Won with the party under 30% of team damage",
       lambda pt, g: g.my_win and len(pt) >= 2 and len(g.teams.get(g.my_team, [])) >= 4
       and _sum(pt, "damage") < 0.3 * sum(q.damage for q in team(pt[0], g))),
    _P("pdmg", E, "carry_randoms", "🚚", "带飞路人", "Carried the Randoms", "赢了，开黑队友（不超过 3 人）打了全队 75% 以上的伤害", "Won with a party of 3 or fewer dealing 75%+ of team damage",
       lambda pt, g: g.my_win and len(pt) <= 3 and len(g.teams.get(g.my_team, [])) >= 4
       and _sum(pt, "damage") >= 0.75 * sum(q.damage for q in team(pt[0], g))),
    # —— 推塔 / 目标 ——
    _P("pobj", E, "heist", "💼", "偷龙小队", "Heist Crew", "我方抢下大龙或小龙", "Your team stole Baron or a dragon",
       lambda pt, g: any(p.tl["baron_steals"] or p.tl["dragon_steals"] for p in g.teams.get(g.my_team, []))),
    _P("pobj", L, "grand_heist", "🦹", "惊天大盗", "Grand Heist", "开黑队友一局抢下 2 条以上的龙（大龙 / 小龙）", "Party members stole 2+ Barons or dragons in one game",
       lambda pt, g: sum(p.tl["baron_steals"] + p.tl["dragon_steals"] for p in pt) >= 2),
    _P("pobj", R, "baron_party", "🐲", "大龙小队", "Baron Squad", "开黑队友拿下大龙", "A party member killed Baron",
       lambda pt, g: any(p.tl["barons"] for p in pt)),
    _P("pobj", E, "elder_party", "🐉", "远古巨龙", "Elder Squad", "开黑队友拿下远古巨龙", "A party member killed the Elder Dragon",
       lambda pt, g: any(p.tl["elders"] for p in pt)),
    _P("pobj", R, "demolition", "🏚️", "拆迁队", "Demolition Crew", "开黑队友加起来推掉 6 座以上的塔", "Party members destroyed 6+ turrets combined",
       lambda pt, g: _sum(pt, "turrets") >= 6),
    _P("pobj", E, "inhib_party", "💎", "水晶粉碎机", "Crystal Crushers", "开黑队友加起来推掉 3 个以上水晶", "Party members destroyed 3+ inhibitors combined",
       lambda pt, g: _ssum(pt, "BARRACKS_KILLED") >= 3),
    _P("pobj", R, "objective_party", "🚩", "目标导向", "Objective Minded", "开黑队友对目标的伤害加起来 6 万以上", "Party members dealt 60,000+ damage to objectives combined",
       lambda pt, g: _ssum(pt, "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES") >= 60000),
    _P("pobj", R, "siege_party", "🏗️", "攻城车", "Siege Engines", "开黑队友对建筑的伤害加起来 3 万以上", "Party members dealt 30,000+ damage to buildings combined",
       lambda pt, g: _ssum(pt, "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "TOTAL_DAMAGE_DEALT_TO_TURRETS") >= 30000),
    _P("pobj", E, "no_tower_win", "🙈", "不拆塔也能赢", "Who Needs Towers", "赢了，但开黑队友一座塔都没推", "Won without party members taking a single turret",
       lambda pt, g: g.my_win and len(pt) >= 3 and _sum(pt, "turrets") == 0 and _ssum(pt, "TOTAL_DAMAGE_DEALT_TO_BUILDINGS", "TOTAL_DAMAGE_DEALT_TO_TURRETS") > 0),
    # —— 发育 / 视野 ——
    _P("pfarm", R, "rich_party", "💰", "富豪团", "Rich Squad", "开黑的每个人都有 1.5 万以上金币", "Every party member earned 15,000+ gold",
       lambda pt, g: all(p.gold >= 15000 for p in pt)),
    _P("pfarm", R, "broke_party", "🪫", "贫困小队", "Broke Squad", "20 分钟以上的对局输了，开黑的每个人金币都不到 8000", "Lost a 20+ minute game with every party member under 8,000 gold",
       lambda pt, g: not g.my_win and g.length >= 1200 and all(0 < p.gold < 8000 for p in pt)),
    _P("pfarm", R, "farmers", "🌾", "补刀狂", "Farmers' Union", "开黑队友加起来补刀 600 以上", "Party members got 600+ CS combined",
       lambda pt, g: _sum(pt, "cs") >= 600),
    _P("pfarm", E, "jungle_lords", "🌳", "野区霸主", "Jungle Lords", "开黑队友加起来打了 200 个以上野怪", "Party members killed 200+ jungle monsters combined",
       lambda pt, g: _ssum(pt, "NEUTRAL_MINIONS_KILLED") >= 200),
    _P("pfarm", E, "invaders", "🦝", "反野小队", "Invaders", "开黑队友加起来在对面野区打了 30 个以上野怪", "Party members killed 30+ enemy jungle monsters combined",
       lambda pt, g: _ssum(pt, "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE") >= 30),
    _P("pfarm", R, "ward_party", "🕯️", "插眼团", "Ward Squad", "开黑队友加起来插了 60 个以上的眼", "Party members placed 60+ wards combined",
       lambda pt, g: _ssum(pt, "WARD_PLACED") >= 60),
    _P("pfarm", E, "sweepers", "🔦", "排眼团", "Sweepers", "开黑队友加起来排了 25 个以上的眼", "Party members cleared 25+ wards combined",
       lambda pt, g: _ssum(pt, "WARD_KILLED") >= 25),
    _P("pfarm", E, "vision_party", "🔭", "视野大师", "Vision Masters", "开黑队友视野得分加起来 150 以上", "Party members had 150+ vision score combined",
       lambda pt, g: _ssum(pt, "VISION_SCORE") >= 150),
    _P("pfarm", R, "blind_party", "🕶️", "摸黑小队", "Lights Out", "峡谷 20 分钟以上，开黑的每个人视野得分都不到 10", "Every party member under 10 vision score in a 20+ minute Rift game",
       lambda pt, g: g.rift and g.length >= 1200 and all(s0(p, "VISION_SCORE") < 10 for p in pt)),
    _P("pfarm", E, "max_level", "🎓", "满级小队", "Max Level Squad", "开黑的每个人都到了 18 级", "Every party member reached level 18",
       lambda pt, g: all(_lvl(p) >= 18 for p in pt)),
    _P("pfarm", R, "level_sync", "🔢", "同步升级", "Level Sync", "三个以上开黑队友等级一样", "Three or more party members finished at the same level",
       lambda pt, g: len(pt) >= 3 and len({_lvl(p) for p in pt}) == 1 and _lvl(pt[0]) > 0),
    # —— 阵容 / 模式 ——
    _P("pmode", L, "five_stack", "🖐️", "五黑胜利", "Five-Stack Win", "五个人开黑赢了", "Won as a full five-stack",
       lambda pt, g: g.my_win and len(pt) >= 5),
    _P("pmode", R, "duo_win", "👯", "双排胜利", "Duo Win", "两个人双排赢了", "Won as a duo",
       lambda pt, g: g.my_win and len(pt) == 2),
    _P("pmode", R, "trio_win", "🍀", "三排胜利", "Trio Win", "三个人开黑赢了", "Won as a trio",
       lambda pt, g: g.my_win and len(pt) == 3),
    _P("pmode", E, "quad_win", "🀄", "四排胜利", "Quad Win", "四个人开黑赢了", "Won as a four-stack",
       lambda pt, g: g.my_win and len(pt) == 4),
    _P("pmode", R, "five_stack_loss", "🫂", "五黑也输", "Five-Stack Loss", "五个人开黑输了", "Lost as a full five-stack",
       lambda pt, g: not g.my_win and len(pt) >= 5),
    _P("pmode", R, "rift_squad", "🗺️", "峡谷开黑胜", "Rift Squad", "在召唤师峡谷开黑赢了", "Won on Summoner's Rift with your party",
       lambda pt, g: g.my_win and g.rift),
    _P("pmode", R, "snowball_fight", "❄️", "雪球大战", "Snowball Fight", "大乱斗里全场人头 80 个以上", "80+ total kills in an ARAM game",
       lambda pt, g: g.aram and sum(p.kills for p in g.all) >= 80),
    _P("pmode", R, "urf_party", "🐟", "无限火力", "URF Party", "无限火力 / 无限乱斗开黑赢了", "Won URF with your party",
       lambda pt, g: g.my_win and g.mode in ("URF", "ARURF")),
    _P("pmode", R, "clones", "🧬", "克隆军团", "Clone Army", "克隆大作战开黑赢了", "Won One for All with your party",
       lambda pt, g: g.my_win and g.mode == "ONEFORALL"),
    _P("pmode", R, "arena_duo", "🏟️", "竞技场搭档", "Arena Partners", "在斗魂竞技场一起打了一局", "Played an Arena game together",
       lambda pt, g: g.mode == "CHERRY"),
    _P("pmode", R, "night_owls", "🦉", "夜猫子", "Night Owls", "凌晨 0 点到 5 点之间一起打完一局", "Finished a game together between midnight and 5 AM",
       lambda pt, g: _night()),
    _P("pmode", R, "weekend_warriors", "🎮", "周末战士", "Weekend Warriors", "周末三个人以上开黑赢了", "Won with a party of 3+ on a weekend",
       lambda pt, g: g.my_win and len(pt) >= 3 and _weekend()),
    # —— 趣味 ——
    _P("pfun", R, "mvp_party", "🌟", "MVP 在这儿", "MVP's Right Here", "队内 MVP 是开黑队友", "The team MVP was in the party",
       lambda pt, g: any(p.mvp for p in pt)),
    _P("pfun", R, "carried_by_random", "🦸", "被路人带飞", "Carried by a Stranger", "赢了，但 MVP 是路人", "Won, but the MVP wasn't in the party",
       lambda pt, g: g.my_win and not any(p.mvp for p in pt) and len(g.teams.get(g.my_team, [])) > len(pt)),
    _P("pfun", E, "inseparable", "🧲", "形影不离", "Inseparable", "开黑的每个人参团率都在 60% 以上", "Every party member had 60%+ kill participation",
       lambda pt, g: all(g.kp(p) >= 0.6 for p in pt) and g.team_kills(g.my_team) >= 10),
    _P("pfun", L, "always_together", "💞", "寸步不离", "Joined at the Hip", "开黑的每个人参团率都在 80% 以上", "Every party member had 80%+ kill participation",
       lambda pt, g: all(g.kp(p) >= 0.8 for p in pt) and g.team_kills(g.my_team) >= 15),
    _P("pfun", R, "sightseers", "📷", "观光团", "Sightseers", "开黑的每个人参团率都不到 30%", "Every party member under 30% kill participation",
       lambda pt, g: g.team_kills(g.my_team) >= 10 and all(g.kp(p) < 0.3 for p in pt)),
    _P("pfun", E, "kda_party", "📈", "KDA 小队", "KDA Squad", "赢了，开黑的每个人 KDA 都在 5 以上", "Won with every party member at a KDA of 5+",
       lambda pt, g: g.my_win and all(kda(p) >= 5 for p in pt)),
    _P("pfun", R, "same_kills", "🎰", "整齐划一", "In Sync", "开黑的每个人击杀数一样（至少 3 杀）", "Every party member got the same number of kills (3+)",
       lambda pt, g: len({p.kills for p in pt}) == 1 and pt[0].kills >= 3),
    _P("pfun", E, "zero_hero", "🥚", "零蛋", "Goose Egg", "有开黑队友 0 杀 0 死 0 助攻", "A party member went 0/0/0",
       lambda pt, g: g.length >= 600 and any(p.kills == p.deaths == p.assists == 0 for p in pt)),
    _P("pfun", L, "lucky_sevens", "🎲", "777", "Lucky Sevens", "有开黑队友正好 7 杀 7 死 7 助攻", "A party member went exactly 7/7/7",
       lambda pt, g: any(p.kills == p.deaths == p.assists == 7 for p in pt)),
    _P("pfun", R, "button_mashers", "⌨️", "技能狂按", "Button Mashers", "开黑队友加起来放了 2000 次以上技能", "Party members cast 2,000+ abilities combined",
       lambda pt, g: sum(spells(p) for p in pt) >= 2000),
    _P("pfun", R, "ult_barrage", "🌀", "大招轰炸", "Ultimate Barrage", "开黑队友加起来放了 60 次以上大招", "Party members cast their ultimates 60+ times combined",
       lambda pt, g: _ssum(pt, "SPELL4_CAST") >= 60),
    _P("pfun", E, "no_ults", "🚫", "大招呢？", "Where Are the Ults?", "15 分钟以上的对局，开黑的每个人大招都放了不到 3 次", "Every party member cast their ultimate fewer than 3 times in a 15+ minute game",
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
}
# 不是按局累加、由名人堂单独算的计数项：
#   hidden_titles 触发过的不同隐藏称号数 / champs 用过的不同英雄数 / party_titles 一起达成过的不同组队称号数
#   best_win_streak / best_lose_streak 最长连胜 / 连败

ACH_CAT = {}
ACH_RARITY = {}
ACH_HIDDEN = set()
ACH_CAT_NAMES = {
    "a_games": ("场次", "Games"), "a_kill": ("击杀", "Kills"), "a_fight": ("输出 / 坦度", "Damage / Tank"),
    "a_obj": ("资源 / 视野", "Objectives / Vision"), "a_flow": ("对局走势", "Game flow"), "a_collect": ("收集", "Collection"),
    "a_champ": ("英雄专精", "Champion mastery"), "a_fun": ("趣味", "Just for fun"),
}


def _A(cat, rar, aid, icon, zh, en, counter, need, dzh, den, per_champ=False, hidden=False):
    ACH_CAT[aid] = cat
    ACH_RARITY[aid] = rar
    if hidden:
        ACH_HIDDEN.add(aid)
    return (aid, icon, zh, en, counter, need, per_champ, dzh, den)


def _tiers(cat, base, icon, counter, tiers, zh_desc, en_desc, hidden=False):
    """同一个计数项的几档成就。tiers: [(门槛, 中文名, English, 稀有度), ...]；说明里的 {n} 换成门槛。"""
    out = []
    for need, zh, en, rar in tiers:
        short = f"{need // 1_000_000}m" if need % 1_000_000 == 0 else f"{need // 1000}k" if need >= 10000 and need % 1000 == 0 else need
        out.append(_A(cat, rar, f"{base}_{short}", icon, zh, en, counter, need,
                      zh_desc.format(n=f"{need:,}"), en_desc.format(n=f"{need:,}"), hidden=hidden))
    return out


ACHIEVEMENTS = [
    # —— 场次 ——
    *_tiers("a_games", "games", "🎟️", "games", [(10, "初来乍到", "Rookie", R), (50, "常客", "Regular", R), (100, "百场老兵", "Veteran", R),
            (300, "身经百战", "Battle-Hardened", E), (500, "五百场", "Five Hundred", E), (1000, "千场传奇", "Thousand-Game Legend", L)],
            "打满 {n} 局", "Play {n} games"),
    *_tiers("a_games", "wins", "🏅", "wins", [(10, "首战告捷", "First Wins", R), (50, "常胜将军", "Winner", R), (100, "百胜", "Hundred Wins", E),
            (300, "胜利收割机", "Victory Harvester", E), (500, "五百胜", "Five Hundred Wins", L)],
            "赢下 {n} 局", "Win {n} games"),
    *_tiers("a_games", "losses", "🌧️", "losses", [(50, "屡败屡战", "Never Quit", R), (200, "越挫越勇", "Unbreakable Spirit", E)],
            "输掉 {n} 局（输了也要继续）", "Lose {n} games (and keep going)", hidden=True),
    *_tiers("a_games", "aram", "❄️", "aram", [(50, "雪地常客", "Snow Regular", R), (100, "大乱斗老炮", "ARAM Addict", R),
            (300, "嚎哭深渊住户", "Abyss Resident", E), (1000, "桥上的王", "King of the Bridge", L)],
            "打 {n} 局大乱斗", "Play {n} ARAM games"),
    *_tiers("a_games", "rift", "🗺️", "rift", [(50, "峡谷新人", "Rift Rookie", R), (100, "峡谷常客", "Rift Regular", R), (300, "峡谷之巅", "Rift Summit", E)],
            "打 {n} 局召唤师峡谷", "Play {n} Summoner's Rift games"),
    *_tiers("a_games", "arena", "🏟️", "arena", [(20, "竞技场新秀", "Arena Debut", R), (100, "角斗士", "Gladiator", E)],
            "打 {n} 局斗魂竞技场", "Play {n} Arena games"),
    *_tiers("a_games", "urf", "🐟", "urf", [(20, "火力全开", "Full Throttle", R)], "打 {n} 局无限火力", "Play {n} URF games"),
    *_tiers("a_games", "party", "🍻", "party_games", [(10, "开黑入门", "Squad Up", R), (50, "开黑老友", "Squad Goals", R),
            (200, "铁哥们", "Ride or Die", E), (500, "开黑一辈子", "Squad for Life", L)],
            "和朋友开黑 {n} 局", "Play {n} games with a party"),
    *_tiers("a_games", "pwins", "🥂", "party_wins", [(25, "一起赢", "Win Together", R), (100, "黄金搭档", "Golden Partners", E)],
            "和朋友开黑赢 {n} 局", "Win {n} games with a party"),
    *_tiers("a_games", "streak", "🔥", "best_win_streak", [(5, "五连胜", "Five in a Row", E), (10, "十连胜", "Ten in a Row", L)],
            "连胜 {n} 局", "Win {n} games in a row"),
    *_tiers("a_games", "lstreak", "🥀", "best_lose_streak", [(5, "五连败", "Five-Game Slide", E)],
            "连输 {n} 局（该休息一下了）", "Lose {n} games in a row (maybe take a break)", hidden=True),
    # —— 击杀 ——
    *_tiers("a_kill", "kills", "⚔️", "kills", [(100, "百人斩", "Hundred Slain", R), (500, "五百斩", "Five Hundred Slain", R),
            (1000, "千人斩", "Thousand Slain", E), (5000, "万夫莫敌", "Unstoppable", E), (10000, "万人斩", "Ten Thousand Slain", L)],
            "累计 {n} 次击杀", "{n} kills in total"),
    *_tiers("a_kill", "assists", "🤝", "assists", [(500, "好帮手", "Helping Hand", R), (2000, "助攻大师", "Assist Master", E),
            (10000, "万次助攻", "Ten Thousand Assists", L)],
            "累计 {n} 次助攻", "{n} assists in total"),
    *_tiers("a_kill", "pentas", "🌟", "pentas", [(1, "第一次五杀", "First Penta", E), (5, "五杀常客", "Penta Regular", E),
            (10, "五杀收藏家", "Penta Collector", L), (25, "五杀狂魔", "Penta Maniac", L), (50, "五杀之神", "God of Pentas", L)],
            "累计 {n} 次五杀", "{n} pentakills in total"),
    *_tiers("a_kill", "quadras", "4️⃣", "quadras", [(5, "四杀新手", "Quadra Rookie", R), (20, "四杀常客", "Quadra Regular", E),
            (50, "四杀大师", "Quadra Master", L)],
            "累计 {n} 次四杀", "{n} quadra kills in total"),
    *_tiers("a_kill", "triples", "3️⃣", "triples", [(10, "三杀新手", "Triple Rookie", R), (50, "三杀达人", "Triple Expert", E),
            (200, "三杀大师", "Triple Master", L)],
            "累计 {n} 次三杀", "{n} triple kills in total"),
    *_tiers("a_kill", "double", "✌️", "doubles", [(100, "双杀常客", "Double Regular", R), (500, "双杀大师", "Double Master", E)],
            "累计 {n} 次双杀", "{n} double kills in total"),
    *_tiers("a_kill", "fb", "🩸", "first_bloods", [(5, "见血", "Blood Drawn", R), (20, "一血猎人", "First Blood Hunter", E),
            (100, "一血之王", "First Blood King", L)],
            "拿 {n} 次一血", "Get first blood {n} times"),
    *_tiers("a_kill", "spree", "⚡", "spree8", [(10, "超神常客", "Godlike Regular", E), (50, "超神专业户", "Godlike Professional", L)],
            "{n} 局打出 8 连杀以上", "8+ killing spree in {n} games"),
    *_tiers("a_kill", "aces", "🧹", "aces", [(10, "团灭终结者", "Ace Closer", R), (50, "清场专家", "Cleanup Crew", E)],
            "累计 {n} 次打出团灭的最后一击", "Finish {n} aces in total"),
    # —— 输出 / 坦度 / 治疗 ——
    *_tiers("a_fight", "dmg", "💥", "damage", [(1_000_000, "百万伤害", "Million Damage", R), (5_000_000, "五百万伤害", "Five Million Damage", E),
            (10_000_000, "千万伤害", "Ten Million Damage", E), (50_000_000, "伤害之神", "God of Damage", L)],
            "累计对英雄伤害 {n}", "{n} champion damage in total"),
    *_tiers("a_fight", "bigdmg", "☄️", "big_dmg", [(10, "五万俱乐部", "50K Club", E), (50, "五万常客", "50K Regular", L)],
            "{n} 局对英雄伤害超过 5 万", "50,000+ champion damage in {n} games"),
    *_tiers("a_fight", "taken", "🧱", "taken", [(1_000_000, "百万承伤", "Million Taken", R), (5_000_000, "五百万承伤", "Five Million Taken", E),
            (10_000_000, "人形城墙", "Living Wall", L)],
            "累计承伤 {n}", "{n} damage taken in total"),
    *_tiers("a_fight", "mitig", "🛡️", "mitigated", [(1_000_000, "百万减伤", "Million Mitigated", R), (5_000_000, "坚不可摧", "Indestructible", E)],
            "累计减免伤害 {n}", "{n} damage mitigated in total"),
    *_tiers("a_fight", "heal", "💚", "heal", [(500_000, "五十万治疗", "Half-Million Healing", R), (2_000_000, "两百万治疗", "Two Million Healing", E),
            (5_000_000, "生命之泉", "Fountain of Life", L)],
            "累计治疗 {n}", "{n} healing in total"),
    *_tiers("a_fight", "hteam", "🩹", "heal_team", [(200_000, "队友的依靠", "Team Medic", R), (1_000_000, "白衣天使", "Angel in White", E)],
            "累计给队友的治疗和护盾 {n}", "{n} healing and shielding on allies in total"),
    *_tiers("a_fight", "cc", "⛓️", "cc", [(3600, "控制一小时", "An Hour of CC", R), (36000, "时间管理大师", "Time Lord", E)],
            "累计控制敌人 {n} 秒", "{n} seconds of crowd control in total"),
    # —— 资源 / 视野 ——
    *_tiers("a_obj", "gold", "💰", "gold", [(1_000_000, "百万富翁", "Millionaire", R), (5_000_000, "大富豪", "Tycoon", E)],
            "累计赚到 {n} 金币", "Earn {n} gold in total"),
    *_tiers("a_obj", "cs", "🌾", "cs", [(1000, "千刀", "Thousand CS", R), (10000, "万刀", "Ten Thousand CS", E), (50000, "补刀之神", "God of Farming", L)],
            "累计补刀 {n}", "{n} CS in total"),
    *_tiers("a_obj", "turrets", "🗼", "turrets", [(50, "拆迁工", "Demolisher", R), (200, "拆迁队长", "Demolition Chief", E), (500, "推平一切", "Flatten Everything", L)],
            "累计推掉 {n} 座塔", "Destroy {n} turrets in total"),
    *_tiers("a_obj", "inhib", "💎", "inhibs", [(50, "水晶猎人", "Crystal Hunter", E)], "累计推掉 {n} 个水晶", "Destroy {n} inhibitors in total"),
    *_tiers("a_obj", "barons", "🐲", "barons", [(10, "屠龙者", "Baron Slayer", R), (50, "大龙专业户", "Baron Professional", E)],
            "累计拿下 {n} 条大龙", "Kill Baron {n} times"),
    *_tiers("a_obj", "elders", "🐉", "elders", [(10, "远古之力", "Elder Power", E)], "累计拿下 {n} 条远古巨龙", "Kill the Elder Dragon {n} times"),
    *_tiers("a_obj", "bsteal", "🥷", "baron_steals", [(1, "惊天一偷", "The Steal", E), (5, "神偷", "Master Thief", L)],
            "抢下 {n} 次大龙", "Steal Baron {n} times", hidden=True),
    *_tiers("a_obj", "dsteal", "🦹", "dragon_steals", [(1, "顺手牵龙", "Dragon Snatcher", R), (10, "盗龙大师", "Dragon Burglar", E)],
            "抢下 {n} 次小龙", "Steal {n} dragons", hidden=True),
    *_tiers("a_obj", "vision", "🔭", "vision", [(1000, "明察秋毫", "Keen Eye", R), (5000, "全知之眼", "All-Seeing Eye", E)],
            "累计视野得分 {n}", "{n} vision score in total"),
    *_tiers("a_obj", "wards", "🕯️", "wards", [(500, "插眼工", "Ward Planter", R), (2000, "点灯人", "Lamplighter", E)],
            "累计插眼 {n} 个", "Place {n} wards in total"),
    *_tiers("a_obj", "wkill", "🔦", "ward_kills", [(200, "排眼专家", "Ward Sweeper", R)], "累计排眼 {n} 个", "Clear {n} wards in total"),
    # —— 对局走势 ——
    *_tiers("a_flow", "mvp", "👑", "mvps", [(10, "MVP 新星", "Rising MVP", R), (30, "MVP 专业户", "MVP Regular", E),
            (100, "百次 MVP", "Hundred MVPs", L), (300, "MVP 之王", "King of MVPs", L)],
            "当 {n} 次队内 MVP", "Team MVP {n} times"),
    *_tiers("a_flow", "deathless", "😇", "deathless", [(3, "不死新人", "Deathless Rookie", R), (10, "不死传说", "Deathless Legend", E),
            (50, "永生者", "The Immortal", L)],
            "{n} 局零死亡", "{n} games with no deaths"),
    *_tiers("a_flow", "kda", "📈", "kda10", [(10, "KDA 大师", "KDA Master", E)], "{n} 局 KDA 达到 10 以上", "KDA of 10+ in {n} games"),
    *_tiers("a_flow", "comebacks", "🔄", "comebacks", [(5, "翻盘专家", "Comeback Specialist", E), (20, "逆转之王", "King of Comebacks", L)],
            "翻盘 {n} 次（落后 8 个人头以上获胜）", "{n} comebacks from 8+ kills behind"),
    *_tiers("a_flow", "thrown", "🫠", "thrown", [(5, "翻车专业户", "Professional Thrower", E)],
            "被翻盘 {n} 次（领先 8 个人头以上输掉）", "Lose {n} games after being 8+ kills ahead", hidden=True),
    *_tiers("a_flow", "stomp", "🦶", "stomps", [(10, "碾压者", "Stomper", R), (50, "推土机", "Bulldozer", E)],
            "{n} 局以 20 个人头以上的优势获胜", "Win {n} games by 20+ kills"),
    *_tiers("a_flow", "surrw", "🏳️", "surr_wins", [(20, "逼降专家", "Surrender Inducer", R)], "对面投降 {n} 次", "Enemy surrendered {n} times"),
    *_tiers("a_flow", "surrl", "🚪", "surr_losses", [(20, "提前下班", "Early Clock-Out", R)], "投降输掉 {n} 局", "Surrender {n} games", hidden=True),
    *_tiers("a_flow", "long", "🕰️", "long_games", [(10, "持久战专家", "Endurance Expert", R)], "打 {n} 局 40 分钟以上的对局", "Play {n} games of 40+ minutes"),
    *_tiers("a_flow", "quick", "🏎️", "quick_wins", [(10, "速通玩家", "Speedrunner", E)], "{n} 次 15 分钟内获胜（大乱斗 13 分钟）", "Win {n} games in under 15 minutes (13 in ARAM)"),
    # —— 收集 ——
    *_tiers("a_collect", "hidden", "🗝️", "hidden_titles", [(10, "初窥门径", "Curious", R), (30, "称号收藏家", "Title Collector", E),
            (50, "称号猎人", "Title Hunter", E), (82, "全图鉴", "Completionist", L)],
            "触发 {n} 种不同的隐藏称号", "Earn {n} different hidden titles"),
    *_tiers("a_collect", "ptitles", "🎏", "party_titles", [(10, "组队收藏家", "Squad Collector", R), (30, "组队图鉴", "Squad Encyclopedia", E),
            (60, "组队大全", "Squad Completionist", L)],
            "和开黑队友达成 {n} 种不同的组队称号", "Earn {n} different party titles"),
    *_tiers("a_collect", "champs", "🧩", "champs", [(20, "英雄池", "Champion Pool", R), (50, "多面手", "Jack of All Trades", R),
            (100, "百变", "Shapeshifter", E), (150, "全英雄", "Champion Ocean", L)],
            "用 {n} 个不同的英雄打过对局", "Play {n} different champions"),
    *_tiers("a_collect", "tcarry", "🗡️", "t_carry", [(50, "C 位常客", "Carry Regular", E)], "拿 {n} 次“C 位”称号", "Earn the Carry title {n} times"),
    *_tiers("a_collect", "ttank", "🪨", "t_tank", [(50, "前排常客", "Frontline Regular", E)], "拿 {n} 次“前排”称号", "Earn the Tank title {n} times"),
    *_tiers("a_collect", "theal", "⛑️", "t_healer", [(50, "奶妈常客", "Healer Regular", E)], "拿 {n} 次“奶妈”称号", "Earn the Healer title {n} times"),
    *_tiers("a_collect", "teyes", "👁️", "t_eyes", [(30, "眼位常客", "Vision Regular", E)], "拿 {n} 次“眼位大师”称号", "Earn the vision title {n} times"),
    # —— 英雄专精（每个英雄单独解锁） ——
    _A("a_champ", E, "champ_games", "🎓", "{champ}专精", "{champ} Specialist", "games", 50, "用同一个英雄打 50 局", "50 games on the same champion", True),
    _A("a_champ", L, "champ_games_200", "📜", "{champ}本命", "{champ} One-Trick", "games", 200, "用同一个英雄打 200 局", "200 games on the same champion", True),
    _A("a_champ", E, "champ_wins", "🏆", "{champ}胜利专家", "{champ} Winner", "wins", 30, "用同一个英雄赢 30 局", "30 wins on the same champion", True),
    _A("a_champ", L, "champ_wins_100", "🏵️", "{champ}百胜", "{champ} Hundred Wins", "wins", 100, "用同一个英雄赢 100 局", "100 wins on the same champion", True),
    _A("a_champ", E, "champ_kills", "🔪", "{champ}千人斩", "{champ} Thousand Slain", "kills", 1000, "用同一个英雄累计 1000 杀", "1,000 kills on the same champion", True),
    _A("a_champ", E, "champ_mvps", "🌟", "{champ}MVP", "{champ} MVP", "mvps", 20, "用同一个英雄当 20 次 MVP", "Team MVP 20 times on the same champion", True),
    _A("a_champ", L, "champ_pentas", "👑", "{champ}五杀大师", "{champ} Penta Master", "pentas", 10, "用同一个英雄五杀 10 次", "10 pentakills on the same champion", True),
    _A("a_champ", E, "champ_dmg", "💢", "{champ}百万伤害", "{champ} Million Damage", "damage", 1_000_000, "用同一个英雄累计 100 万伤害", "1,000,000 damage on the same champion", True),
    # —— 趣味（隐藏） ——
    *_tiers("a_fun", "deaths", "💀", "deaths", [(500, "复活币大户", "Frequent Respawner", R), (2000, "死亡专业户", "Professional Corpse", E)],
            "累计阵亡 {n} 次", "Die {n} times in total", hidden=True),
    *_tiers("a_fun", "fbv", "🎁", "fb_victims", [(10, "一血快递员", "First Blood Courier", R)], "{n} 次成为全场第一个阵亡的人", "Be the first to die {n} times", hidden=True),
    *_tiers("a_fun", "feeds", "🍗", "feeds", [(10, "送分童子", "Gift Giver", R)], "{n} 局死亡 10 次以上", "Die 10+ times in {n} games", hidden=True),
    *_tiers("a_fun", "tdeath", "🏯", "turret_deaths", [(20, "防御塔的老朋友", "Tower's Old Friend", R)], "被防御塔打死 {n} 次", "Die to turrets {n} times", hidden=True),
    *_tiers("a_fun", "mdeath", "🐜", "minion_deaths", [(5, "被小兵欺负", "Bullied by Minions", E)], "被小兵或野怪打死 {n} 次", "Die to minions or monsters {n} times", hidden=True),
    *_tiers("a_fun", "zero", "🥚", "zero_games", [(3, "零蛋专家", "Goose Egg Expert", E)], "{n} 局 0 杀 0 死 0 助攻", "Go 0/0/0 in {n} games", hidden=True),
    *_tiers("a_fun", "night", "🦉", "night", [(10, "夜猫子", "Night Owl", R), (50, "不睡觉", "Sleepless", E)],
            "凌晨 0 点到 5 点之间打完 {n} 局", "Finish {n} games between midnight and 5 AM", hidden=True),
    *_tiers("a_fun", "tspec", "📷", "t_spectator", [(20, "职业观众", "Professional Spectator", R)], "拿 {n} 次“观众”称号", "Earn the Spectator title {n} times", hidden=True),
]

# 隐藏称号分类（未解锁时只显示分类和稀有度）
CATEGORY = {'penta': 'kill', 'double_penta': 'kill', 'so_close': 'kill', 'godlike': 'kill', 'legendary': 'kill', 'kills_25': 'kill', 'lone_wolf': 'kill', 'kill_stealer': 'kill', 'bully': 'kill', 'nemesis': 'kill', 'first_blood': 'kill', 'fb_victim': 'kill', 'early_multi': 'kill', 'ace_finisher': 'kill', 'deathless': 'life', 'immortal': 'life', 'saint': 'life', 'pacifist': 'life', 'respawn': 'life', 'kda_monster': 'life', 'grey_screen': 'life', 'long_life': 'life', 'steady': 'life', 'iron_head': 'life', 'minion_food': 'life', 'monster_snack': 'life', 'never_give_up': 'life', 'one_man': 'dmg', 'tragic': 'dmg', 'lone_hero': 'dmg', 'dmg_50k': 'dmg', 'dmg_100k': 'dmg', 'true_dmg': 'dmg', 'pure_magic': 'dmg', 'pure_physical': 'dmg', 'one_shot': 'dmg', 'carried': 'dmg', 'tourist': 'dmg', 'value': 'dmg', 'gold_sink': 'dmg', 'glass_cannon': 'dmg', 'objective': 'dmg', 'wall': 'tank', 'sponge': 'tank', 'tumbler': 'tank', 'paper': 'tank', 'fountain': 'tank', 'vampire': 'tank', 'bubble': 'tank', 'time_stop': 'cc', 'tycoon': 'farm', 'broke': 'farm', 'cs_300': 'farm', 'cs_10': 'farm', 'jungle_thief': 'farm', 'vegan': 'farm', 'speed_18': 'farm', 'level_gap': 'farm', 'ward_40': 'vision', 'ward_hunter': 'vision', 'vision_100': 'vision', 'blind': 'vision', 'tower_10k': 'obj', 'tower_4': 'obj', 'inhib_2': 'obj', 'baron_slayer': 'obj', 'baron_thief': 'obj', 'dragon_thief': 'obj', 'elder': 'obj', 'keyboard': 'skill', 'ult_40': 'skill', 'no_ult': 'skill', 'flash_25': 'skill', 'lucky_7': 'fun', 'ocd': 'fun', 'zero': 'fun', 'everywhere': 'fun', 'invisible': 'fun', 'blitz': 'flow', 'marathon': 'flow', 'comeback_mvp': 'flow', 'no_surrender': 'flow'}
CATEGORY_NAMES = {
    "kill": ("击杀", "Kills"), "life": ("生存", "Survival"), "dmg": ("伤害", "Damage"), "tank": ("坦度 / 治疗", "Tank / Heal"),
    "cc": ("控制", "Control"), "farm": ("发育", "Economy"), "vision": ("视野", "Vision"), "obj": ("推塔 / 目标", "Objectives"),
    "skill": ("技能", "Abilities"), "fun": ("趣味", "Just for fun"), "flow": ("对局走势", "Game flow"),
    # 组队称号
    "pflow": ("对局走势", "Game flow"), "pkill": ("击杀", "Kills"), "plife": ("生存", "Survival"),
    "pdmg": ("输出 / 坦度 / 治疗", "Damage / Tank / Heal"), "pobj": ("推塔 / 目标", "Objectives"),
    "pfarm": ("发育 / 视野", "Economy / Vision"), "pmode": ("阵容 / 模式", "Lineup / Mode"), "pfun": ("趣味", "Just for fun"),
}
CATEGORY.update(PARTY_CAT)
CATEGORY_NAMES.update(ACH_CAT_NAMES)

# 稀有度：rare 稀有 / epic 史诗 / legendary 传说（没列出的都是 rare）
LEGENDARY = {"penta", "double_penta", "legendary", "immortal", "saint", "kills_25", "dmg_100k", "baron_thief", "comeback_mvp",
             "wall", "one_shot", "lucky_7", "time_stop", "speed_18", "vision_100", "inhib_2"}
EPIC = {"godlike", "lone_wolf", "kill_stealer", "bully", "early_multi", "ace_finisher", "deathless", "kda_monster", "long_life",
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
    return "legendary" if tid in LEGENDARY else "epic" if tid in EPIC else "rare"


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
