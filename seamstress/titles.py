"""称号、隐藏称号、组队称号、累计成就的定义。

- 普通称号（18 个）：按队内排名分配，每人一个、同队不重复，图鉴里一开始就能看到。
- 隐藏称号（82 个）：满足特殊条件才出现；第一次被触发时记进名人堂（谁、哪个英雄、那局数据）。
- 组队称号（16 个）：和开黑队友一起达成；第一次达成时记进名人堂（队友、那局数据）。
- 累计成就（18 个）：按次数累计，达到门槛解锁，之后继续计数（例：格温五杀 10 次解锁，第 13 次时显示 13）。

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
PARTY = [
    ("comeback", "🔄", "大翻盘", "The Comeback", "落后 8 个人头以上后翻盘获胜", "Won after being 8+ kills behind",
     lambda pt, g: g.my_win and g.deficit.get(g.my_team, 0) >= 8),
    ("thrown", "🫠", "被大翻盘", "Thrown", "领先 8 个人头以上被翻盘", "Lost after being 8+ kills ahead",
     lambda pt, g: not g.my_win and g.lead.get(g.my_team, 0) >= 8),
    ("stomp", "🦶", "碾压局", "Stomp", "以 20 个人头以上的优势获胜", "Won by 20+ kills",
     lambda pt, g: g.my_win and g.kill_diff >= 20),
    ("stomped", "🥴", "被碾压", "Stomped", "以 20 个人头以上的劣势输掉", "Lost by 20+ kills",
     lambda pt, g: not g.my_win and g.kill_diff <= -20),
    ("party_speedrun", "🏎️", "组队速通", "Speedrun Squad", "15 分钟内获胜（大乱斗 13 分钟）", "Won in under 15 minutes (13 in ARAM)",
     lambda pt, g: g.my_win and 0 < g.length < (780 if g.aram else 900)),
    ("party_marathon", "🕰️", "组队持久战", "Endurance Squad", "一起打了 40 分钟以上", "Played a 40+ minute game together",
     lambda pt, g: g.length >= 2400),
    ("ace_squad", "💣", "团灭小队", "Ace Squad", "我方打出 3 次以上团灭", "Your team aced the enemy 3+ times",
     lambda pt, g: g.aces.get(g.my_team, 0) >= 3),
    ("penta_escort", "🎖️", "五杀护航", "Penta Escort", "开黑队友里有人拿下五杀", "A party member got a pentakill",
     lambda pt, g: any(p.pentas for p in pt)),
    ("iron_squad", "🛡️", "铁桶阵", "Iron Squad", "赢了，并且开黑的每个人都没超过 2 次死亡", "Won with every party member at 2 deaths or fewer",
     lambda pt, g: g.my_win and all(p.deaths <= 2 for p in pt)),
    ("feed_squad", "🍗", "组团送", "Feeding Frenzy", "开黑成员加起来死了 30 次以上", "Party members died 30+ times combined",
     lambda pt, g: sum(p.deaths for p in pt) >= 30),
    ("inseparable", "🧲", "形影不离", "Inseparable", "开黑的每个人参团率都在 60% 以上", "Every party member had 60%+ kill participation",
     lambda pt, g: all(g.kp(p) >= 0.6 for p in pt) and g.team_kills(g.my_team) >= 10),
    ("heist", "💼", "偷龙小队", "Heist Crew", "我方抢下大龙或小龙", "Your team stole Baron or a dragon",
     lambda pt, g: any(p.tl["baron_steals"] or p.tl["dragon_steals"] for p in g.teams.get(g.my_team, []))),
    ("five_stack", "🖐️", "五黑胜利", "Five-Stack Win", "五个人开黑赢了", "Won as a full five-stack",
     lambda pt, g: g.my_win and len(pt) >= 5),
    ("dmg_sweep", "🏆", "伤害包揽", "Damage Sweep", "全场伤害前几名都是开黑队友", "Party members hold the top damage spots in the game",
     lambda pt, g: len(pt) >= 2 and {id(p) for p in sorted(g.all, key=lambda q: -q.damage)[:len(pt)]} == {id(p) for p in pt}),
    ("twin_stars", "♊", "双子星", "Twin Stars", "两个开黑队友各拿 10 杀以上", "Two party members with 10+ kills each",
     lambda pt, g: sum(1 for p in pt if p.kills >= 10) >= 2),
    ("all_in_lost", "🌧️", "一起挨打", "Shared Misery", "输了，并且开黑的每个人死亡都比击杀多", "Lost with every party member dying more than killing",
     lambda pt, g: not g.my_win and all(p.deaths > p.kills for p in pt)),
]

# ---------- 累计成就 ----------
# (id, icon, 中文, English, 计数项, 门槛, 是否按英雄分开, 中文说明, English description)
# 计数项是 Hall of Fame 里每个玩家的累计数据；按英雄分开的会给每个英雄单独解锁（例：格温五杀 ×10）。
ACHIEVEMENTS = [
    ("games_100", "🎟️", "百场老兵", "Veteran", "games", 100, False, "打满 100 局", "Play 100 games"),
    ("wins_50", "🏅", "常胜将军", "Winner", "wins", 50, False, "赢下 50 局", "Win 50 games"),
    ("aram_100", "❄️", "大乱斗老炮", "ARAM Addict", "aram", 100, False, "打 100 局大乱斗", "Play 100 ARAM games"),
    ("pentas_10", "🌟", "五杀收藏家", "Penta Collector", "pentas", 10, False, "累计 10 次五杀", "10 pentakills in total"),
    ("champ_pentas", "👑", "{champ}五杀大师", "{champ} Penta Master", "pentas", 10, True, "用同一个英雄五杀 10 次", "10 pentakills on the same champion"),
    ("quadras_20", "4️⃣", "四杀常客", "Quadra Regular", "quadras", 20, False, "累计 20 次四杀", "20 quadra kills in total"),
    ("triples_50", "3️⃣", "三杀达人", "Triple Expert", "triples", 50, False, "累计 50 次三杀", "50 triple kills in total"),
    ("fb_20", "🩸", "一血猎人", "First Blood Hunter", "first_bloods", 20, False, "拿 20 次一血", "Get first blood 20 times"),
    ("deathless_10", "😇", "不死传说", "Deathless Legend", "deathless", 10, False, "10 局零死亡", "10 games with no deaths"),
    ("mvp_30", "👑", "MVP 专业户", "MVP Regular", "mvps", 30, False, "当 30 次队内 MVP", "Team MVP 30 times"),
    ("dmg_1m", "💥", "百万伤害", "Million Damage", "damage", 1_000_000, False, "累计对英雄伤害 100 万", "1,000,000 champion damage in total"),
    ("taken_1m", "🧱", "百万承伤", "Million Taken", "taken", 1_000_000, False, "累计承伤 100 万", "1,000,000 damage taken in total"),
    ("heal_500k", "💚", "五十万治疗", "Half-Million Healing", "heal", 500_000, False, "累计治疗 50 万", "500,000 healing in total"),
    ("champ_games", "🎓", "{champ}专精", "{champ} Specialist", "games", 50, True, "用同一个英雄打 50 局", "50 games on the same champion"),
    ("champ_wins", "🏆", "{champ}胜利专家", "{champ} Winner", "wins", 30, True, "用同一个英雄赢 30 局", "30 wins on the same champion"),
    ("party_50", "🍻", "开黑老友", "Squad Goals", "party_games", 50, False, "和朋友开黑 50 局", "50 games with a party"),
    ("comebacks_5", "🔄", "翻盘专家", "Comeback Specialist", "comebacks", 5, False, "翻盘 5 次（落后 8 个人头以上获胜）", "5 comebacks from 8+ kills behind"),
    ("hidden_30", "🗝️", "称号收藏家", "Title Collector", "hidden_titles", 30, False, "触发 30 种不同的隐藏称号", "Earn 30 different hidden titles"),
]

# 隐藏称号分类（未解锁时只显示分类和稀有度）
CATEGORY = {'penta': 'kill', 'double_penta': 'kill', 'so_close': 'kill', 'godlike': 'kill', 'legendary': 'kill', 'kills_25': 'kill', 'lone_wolf': 'kill', 'kill_stealer': 'kill', 'bully': 'kill', 'nemesis': 'kill', 'first_blood': 'kill', 'fb_victim': 'kill', 'early_multi': 'kill', 'ace_finisher': 'kill', 'deathless': 'life', 'immortal': 'life', 'saint': 'life', 'pacifist': 'life', 'respawn': 'life', 'kda_monster': 'life', 'grey_screen': 'life', 'long_life': 'life', 'steady': 'life', 'iron_head': 'life', 'minion_food': 'life', 'monster_snack': 'life', 'never_give_up': 'life', 'one_man': 'dmg', 'tragic': 'dmg', 'lone_hero': 'dmg', 'dmg_50k': 'dmg', 'dmg_100k': 'dmg', 'true_dmg': 'dmg', 'pure_magic': 'dmg', 'pure_physical': 'dmg', 'one_shot': 'dmg', 'carried': 'dmg', 'tourist': 'dmg', 'value': 'dmg', 'gold_sink': 'dmg', 'glass_cannon': 'dmg', 'objective': 'dmg', 'wall': 'tank', 'sponge': 'tank', 'tumbler': 'tank', 'paper': 'tank', 'fountain': 'tank', 'vampire': 'tank', 'bubble': 'tank', 'time_stop': 'cc', 'tycoon': 'farm', 'broke': 'farm', 'cs_300': 'farm', 'cs_10': 'farm', 'jungle_thief': 'farm', 'vegan': 'farm', 'speed_18': 'farm', 'level_gap': 'farm', 'ward_40': 'vision', 'ward_hunter': 'vision', 'vision_100': 'vision', 'blind': 'vision', 'tower_10k': 'obj', 'tower_4': 'obj', 'inhib_2': 'obj', 'baron_slayer': 'obj', 'baron_thief': 'obj', 'dragon_thief': 'obj', 'elder': 'obj', 'keyboard': 'skill', 'ult_40': 'skill', 'no_ult': 'skill', 'flash_25': 'skill', 'lucky_7': 'fun', 'ocd': 'fun', 'zero': 'fun', 'everywhere': 'fun', 'invisible': 'fun', 'blitz': 'flow', 'marathon': 'flow', 'comeback_mvp': 'flow', 'no_surrender': 'flow'}
CATEGORY_NAMES = {
    "kill": ("击杀", "Kills"), "life": ("生存", "Survival"), "dmg": ("伤害", "Damage"), "tank": ("坦度 / 治疗", "Tank / Heal"),
    "cc": ("控制", "Control"), "farm": ("发育", "Economy"), "vision": ("视野", "Vision"), "obj": ("推塔 / 目标", "Objectives"),
    "skill": ("技能", "Abilities"), "fun": ("趣味", "Just for fun"), "flow": ("对局走势", "Game flow"),
}

# 稀有度：rare 稀有 / epic 史诗 / legendary 传说（没列出的都是 rare）
LEGENDARY = {"penta", "double_penta", "legendary", "immortal", "saint", "kills_25", "dmg_100k", "baron_thief", "comeback_mvp",
             "wall", "one_shot", "lucky_7", "time_stop", "speed_18", "vision_100", "inhib_2",
             "comeback", "five_stack", "dmg_sweep", "penta_escort"}
EPIC = {"godlike", "lone_wolf", "kill_stealer", "bully", "early_multi", "ace_finisher", "deathless", "kda_monster", "long_life",
        "steady", "monster_snack", "one_man", "lone_hero", "true_dmg", "objective", "tumbler",
        "tycoon", "broke", "cs_10", "jungle_thief", "ward_hunter",
        "tower_4", "dragon_thief", "elder", "zero", "no_surrender",
        "pure_physical",
        "thrown", "stomp", "ace_squad", "iron_squad", "heist", "twin_stars", "party_speedrun"}


# 同一类的高阶称号会盖掉低阶的（例如拿了“神仙下凡”就不再同时显示“不死之身”）
SUPERSEDES = {"double_penta": "penta", "immortal": "deathless", "legendary": "godlike", "dmg_100k": "dmg_50k",
              "wall": "sponge", "saint": "pacifist", "lucky_7": "ocd", "tragic": "lone_hero"}


def rarity(tid: str) -> str:
    return "legendary" if tid in LEGENDARY else "epic" if tid in EPIC else "rare"


TITLE_BY_ID = {t[0]: t for t in TITLES}
HIDDEN_BY_ID = {t[0]: t for t in HIDDEN}
PARTY_BY_ID = {t[0]: t for t in PARTY}
ACH_BY_ID = {a[0]: a for a in ACHIEVEMENTS}

assert len(TITLES) + len(HIDDEN) == 100, (len(TITLES), len(HIDDEN))
assert len({t[0] for t in TITLES + HIDDEN}) == 100
