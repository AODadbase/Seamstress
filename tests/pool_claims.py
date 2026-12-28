"""句子池的「说了什么」词表（PM 2026-12-28：句子说到的事必须被触发条件保证成立）。
每一维一组词（中 / 英正则）；一条句子提到了哪一维，就必须在它的 requires 里有这一维的 hi: / lo:，或者它的触发词本身
就保证了这件事（TRIGGER_CLAIMS）。泛泛的句子（mediocre / decent_but_last / solid 等，没有 requires）一维都不许提。"""
import re

DIM_WORDS = {
    "dmg": (r"输出|伤害|刮痧|打不疼|打得疼|火力", r"\b(damage|dps|dealt)\b"),
    "tank": (r"扛|坦克|肉盾|前排|承伤|挨打", r"\b(tank\w*|soak\w*|frontline|absorb\w*)\b"),
    "farm": (r"补刀|发育|经济|打钱|刷钱|兵线", r"\b(cs|farm\w*|gold)\b"),
    "support": (r"助攻|奶|治疗|护盾|保人", r"\b(assist\w*|heal\w*|shield\w*|peel\w*)\b"),
    "cc": (r"控制|控住|开团|定身|眩晕", r"\b(cc|stun\w*|engag\w*|lockdown)\b"),
    "map": (r"视野|插眼|排眼|做眼|小龙|大龙|资源|地图", r"\b(vision|ward\w*|objective\w*|dragons?|baron|map)\b"),
    "survive": (r"死|阵亡|送了|送头|活着|活到|复活", r"\b(die[sd]?|dying|death\w*|dead|alive|surviv\w*|respawn\w*)\b"),
    "kda": (r"人头|击杀|KDA|kda", r"\b(kda|kills?)\b"),
}
DIM_RE = {d: (re.compile(z), re.compile(e, re.I)) for d, (z, e) in DIM_WORDS.items()}
# 触发词本身就保证的维（这些句子提到它们不算越界）
TRIGGER_CLAIMS = {
    "carry_damage": {"dmg"}, "no_damage": {"dmg"}, "frontline": {"tank"}, "useless_tank": {"tank"},
    "farm_lead": {"farm"}, "no_farm": {"farm"}, "support_enable": {"support"}, "engage_cc": {"cc"},
    "vision_obj": {"map"}, "no_vision_obj": {"map"}, "survivor": {"survive"}, "feed": {"survive", "kda"},
    "kda_clean": {"kda", "survive"}, "afk_like": {"dmg"}, "mvp": {"kda"},
}


def dims_said(line: dict) -> set:
    zh, en = line.get("zh", ""), line.get("en", "")
    return {d for d, (z, e) in DIM_RE.items() if z.search(zh) or e.search(en)}


def allowed(line: dict) -> set:
    req = {r.split(":", 1)[1] for r in line.get("requires") or () if r[:3] in ("hi:", "lo:")}
    return req | TRIGGER_CLAIMS.get(line.get("trigger"), set())


def overreach(line: dict) -> set:
    """这条句子提到了、但触发条件不保证的维。空集 = 严谨。"""
    return dims_said(line) - allowed(line)


# 触发条件不保证的说法（2026-12-28 内部评审）：说到这些的句子，只有列出的触发词能用（空集 = 谁都不能说）。
# 地图维里视野占大头、资源团只占约两成，hi:map / lo:map 只能说"地图"；carry_damage 的门槛是 5 人局 30%，不是"大半"；
# 出装、开团、整局走势、名次因为哪一维，都没有哪条触发词看过。
CLAIMS = [
    (r"资源|大龙|小龙|身影", r"\b(objectives?|dragons?|baron)\b", {"vision_obj"}),
    (r"(?<!显)眼|视野", r"\b(wards?|warding|vision)\b", {"vision_obj", "no_vision_obj"}),
    (r"大半|大多|基本是你|一个人|拉开", r"\b(most of|mostly|alone|by yourself|gap)\b", {"arena_passenger", "vision_obj"}),
    (r"装备|出完|出装|肉装", r"\b(items?|build|gear)\b", {"no_farm"}),
    (r"开团|进场|走位", r"\b(engag\w*|positioning)\b", set()),
    (r"一路|每一轮|运气|凑巧|全身而退|吃饭", r"\b(every round|luck\w*|fluke|straight to)\b", set()),
    (r"装得|又多又密|没怎么倒|没闲着|比谁都", r"\b(built|often|rarely went down|never idle)\b", set()),
    (r"名次是|名次靠|撑起了名次|撑着|买的|换的|因为你", r"\b(bought the rank|propped|held up the ranking|mostly you)\b", set()),
]
CLAIM_RE = [(re.compile(z), re.compile(e, re.I), ok) for z, e, ok in CLAIMS]


def unguaranteed(line: dict) -> list:
    """这条句子里触发条件不保证的说法（正则原文）。空 = 严谨。"""
    t = line.get("trigger")
    return [z.pattern for z, e, ok in CLAIM_RE if t not in ok and (z.search(line.get("zh", "")) or e.search(line.get("en", "")))]


# ---------------------------------------------------------------- 名次 / 人数 / 队伍的说法（PM 2026-12-28 第二轮）
# 每一类：(名字, 中文正则, 英文正则, 适用于哪些句子, 成立条件)。条件只读本局数据（队内名次 pos / 人数 n / 斗魂名次 place
# / 队伍数 teams / 伤害名次 dmg_rank / 经济名次 gold_rank / gold_last / 模式），和选句实现无关。
def _arena(ln):
    return ln.get("mode") == "arena"


_NOT_FIRST = re.compile(r"没拿到|没摸到|差一口气|不是冠军|not first|short of first|out of reach|not the winner", re.I)
PLACE_CLAIMS = (
    ("队内垫底", r"垫底|最后一名|末位|倒数|最沉", r"\blast\b(?! ones? standing)|dragged most",
     lambda ln: not re.search(r"经济|gold", ln["zh"] + ln["en"], re.I), lambda c: c["pos"] == c["n"] - 1),
    ("换队能排中间（现在在中间以下）", r"中间|中游", r"mid-table|\bmiddle\b",
     lambda ln: True, lambda c: 2 * c["pos"] > c["n"] - 1),
    ("队内第一", r"队内最佳|全队数你最好|全队最亮|最亮的|全队最好|最能打|输得最冤|出力最多",
     r"best on (the|this) team|best numbers on the team|shone brightest|team's best|deserved this loss less|most of this win",
     lambda ln: True, lambda c: c["pos"] == 0),
    ("队内经济第一", r"全队最富|最有钱|经济第一|全队你最在行|钱赚得最快", r"richest|top gold|farmed better|fastest gold",
     lambda ln: True, lambda c: c["gold_rank"] == 1),
    ("队内经济最少", r"全队最穷|经济是全队最少|经济垫底", r"poorest|least gold|bottom gold",
     lambda ln: True, lambda c: c["gold_last"]),
    ("队内伤害第一", r"伤害榜上你排第一|伤害榜你领跑", r"damage chart|led the team's damage",
     lambda ln: True, lambda c: c["dmg_rank"] == 1),
    ("斗魂第一", r"第一名|登顶|冠军|斗魂第一|最后站着|打穿|最后一轮",
     r"first place|took first|arena first|last ones? standing|final round|ran the whole lobby",
     lambda ln: _arena(ln) and not _NOT_FIRST.search(ln["zh"] + ln["en"]), lambda c: c["place"] == 1),
    ("斗魂第二", r"差一口气", r"a step short", _arena, lambda c: c["place"] == 2),
    ("斗魂上半区", r"上半|前排|离冠军不远|名次挺好|名次体面|名次过得去|打到后面|没拿到|没摸到",
     r"upper half|not far off|nice placement|respectable|decent finish|lasted deep|not first|out of reach",
     _arena, lambda c: 1 <= c["place"] <= max(1, c["teams"] // 2)),
    ("五人队", r"四打五|一带四|四个人|五个人|三条路", r"four-on-five|carried four|all five|three lanes|four players",
     lambda ln: True, lambda c: c["n"] == 5 and c["profile"] == "sr"),
    ("队里有人比你高", r"(?<!身后的)队友更|别人做得更多|只是队友|队里有狠人|挤到了后面", r"others did\b(?!n)|went harder|just went off|shone brighter|were better|had a monster|hot team",
     lambda ln: True, lambda c: c["pos"] >= 1),
    ("队里有人比你低", r"身后的队友", r"ones below you", lambda ln: True, lambda c: c["pos"] < c["n"] - 1),
)
PLACE_RE = [(name, re.compile(z), re.compile(e, re.I), scope, cond) for name, z, e, scope, cond in PLACE_CLAIMS]


def place_claims(line: dict) -> list:
    """[(说法名, 成立条件)]：这条句子说到的名次 / 人数 / 队伍事实。"""
    return [(name, cond) for name, z, e, scope, cond in PLACE_RE
            if scope(line) and (z.search(line.get("zh", "")) or e.search(line.get("en", "")))]


# 每一类说法由什么保证（静态核对：每条说到的句子都得落在其中一种）：
#   triggers = 触发条件本身保证（commentary._top_triggers / _bottom_triggers 里的条件）；requires = 句子挂的名次事实
#   （commentary.place_facts 按真实数据现算）；runtime = 选句时 commentary.place_ok 按句子文字现查；bottom = 后段档位本身
#   （≥ 2 人的队伍里后段前面一定有人）。
GUARANTEES = {
    "队内垫底": dict(runtime=("decent_but_last",), requires="place:last"),
    "换队能排中间（现在在中间以下）": dict(runtime=("decent_but_last",)),
    "队内第一": dict(triggers=("mvp", "lost_but_best")),            # 都要求 pos == 0
    "队内经济第一": dict(triggers=("farm_lead",)),                   # gold_rank == 1
    "队内经济最少": dict(triggers=("no_farm",)),                     # gold_last
    "队内伤害第一": dict(requires="dmg:top"),
    "斗魂第一": dict(triggers=("arena_first",)),                     # place == 1
    "斗魂第二": dict(requires="arena:2nd"),
    "斗魂上半区": dict(triggers=("arena_top_half", "arena_passenger", "arena_first")),   # 1 ≤ place ≤ teams // 2
    "五人队": dict(requires="team:5"),
    "队里有人比你高": dict(bottom=True),
    "队里有人比你低": dict(requires="place:has_below"),
}


def guaranteed_by(line: dict, name: str) -> str:
    """这条句子的这项说法由哪条规则保证；不保证 → ""。"""
    g = GUARANTEES[name]
    if line.get("trigger") in g.get("runtime", ()):
        return "选句时按文字核名次（place_ok）"
    if g.get("requires") and g["requires"] in (line.get("requires") or ()):
        return f"句子挂了 {g['requires']}"
    if line.get("trigger") in g.get("triggers", ()):
        return f"触发词 {line['trigger']} 的条件"
    if g.get("bottom") and line.get("band") == "bottom":
        return "后段档位（前面一定有人）"
    return ""
