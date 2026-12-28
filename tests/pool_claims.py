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
