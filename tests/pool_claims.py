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
    ("队内垫底", r"垫底|最后一名|末位|倒数|最沉|最凡", r"\blast\b(?! ones? standing)|dragged most|most mortal",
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
    ("队里有人比你高", r"(?<!身后的)队友更|搭档更|别人做得更多|只是队友|队里有狠人|挤到了后面", r"others did\b(?!n)|went harder|just went off|shone brighter|were better|had a monster|hot team|teammate just shone",
     lambda ln: True, lambda c: c["pos"] >= 1),
    ("队里有人比你低", r"身后的队友", r"ones below you", lambda ln: True, lambda c: c["pos"] < c["n"] - 1),
    # 通用句（mode any）里的"名次 / 排名"指队内名次；斗魂读者会当成斗魂名次读，所以斗魂里一句都不能出
    ("通用句说名次（斗魂里会被读成斗魂名次）", r"名次|排名|位置|半区|上半|前半", r"placement|\brank|finish|\bhalf\b",
     lambda ln: ln.get("mode") == "any", lambda c: c["profile"] != "arena"),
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
    "通用句说名次（斗魂里会被读成斗魂名次）": dict(arena_ban=True),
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
    if g.get("arena_ban"):
        return "斗魂里不用（commentary.usable 的 ARENA_PLACE_RE）"
    return ""


# 兜底探测：句子里出现最高级 / 名次 / 人数 / 全体之类的词，却不落在上面任何一类 → 必须是人工核过、确认不说名次 / 人数
# 事实的句子（下面的名单，写明为什么没问题）。新句子换个说法（"全队伤害最高就是你"）就会被这里拦下，逼着归类或挂事实。
SUPER_ZH = re.compile(r"最高|最多|最少|最低|最好|最强|最富|最穷|最能|最亮|最沉|最冤|最快|最凡|第一|第二|第[几三四五]|垫底|倒数|末位"
                      r"|中间|中游|一个人|所有人|谁都|比谁|全队|全场|就你|只有你|四打五|一带四|三条路|五个|四个|少一个|上半|下半"
                      r"|前半|后半|冠军|登顶|榜")
SUPER_EN = re.compile(r"highest|lowest|\bmost\b|\bleast\b|\bbest\b|\bworst\b|\btop\b|\bfirst\b|\bsecond\b|\blast\b|\bmiddle\b"
                      r"|mid-table|whole team|everyone|nobody|\balone\b|only one|\bfour\b|\bfive\b|three lanes|\bhalf\b|\bchart\b"
                      r"|a player short|\w+est\b", re.I)
REVIEWED_NO_PLACE = {
    # 说的是本人这几维里哪一维最好 / 最差（hi: / lo: 事实保证），不是队内名次
    **{i: "本人维度里的最好 / 最差（hi: / lo:）" for i in (
        "v2-any-top-mediocre-hi-dmg-01", "v2-any-top-mediocre-hi-dmg-03", "v2-any-top-mediocre-hi-dmg-06",
        "v2-any-top-mediocre-hi-cc-01", "v2-any-top-mediocre-hi-cc-02", "v2-any-top-mediocre-hi-cc-06",
        "v2-any-top-mediocre-hi-support-01", "v2-any-top-mediocre-hi-support-02", "v2-any-top-mediocre-hi-support-04",
        "v2-any-top-mediocre-hi-support-06", "v2-any-top-mediocre-hi-tank-01", "v2-any-top-mediocre-hi-tank-04",
        "v2-any-top-mediocre-hi-farm-05", "v2-sr-top-mediocre-hi-map-02", "v2-sr-top-mediocre-hi-map-03",
        "v2-sr-top-mediocre-hi-map-06", "v2-any-top-mediocre-lo-kda-03", "v2-any-top-mediocre-lo-kda-04",
        "v2-any-top-mediocre-lo-kda-06", "v2-any-top-solid-hi-dmg-04", "v2-any-top-solid-hi-tank-04")},
    # 队内第 1（mvp / lost_but_best 都要求 pos == 0）的人说"别人陪跑""剩下看队友""主角"
    **{i: "触发词要求队内第 1" for i in ("any-top-mvp-04", "any-top-mvp-07", "v2-any-top-mvp-gen-04", "any-top-lost-but-best-06")},
    # "first" 是时间先后（先进场、先到、第一个技能），不是名次
    **{i: "时间先后，不是名次" for i in ("sr-top-frontline-01", "sr-top-roam-gank-09", "sr-top-engage-cc-01")},
    # 份额 / 经济的说法，触发条件保证（carry_damage 占比门槛、farm_lead 经济第一、vision_obj 资源和视野都高）
    **{i: "触发条件保证的份额" for i in ("v2-any-top-carry-damage-gen-01", "v2-any-top-farm-lead-gen-04", "v2-sr-top-vision-obj-gen-02")},
    # 前段的人（有人在你后面）说"不是最差""矮子里拔出来的一个"；斗魂前段说"队里还行"
    **{i: "前段档位：后面有人" for i in ("any-top-mediocre-01", "any-top-mediocre-03", "v2-arena-top-mediocre-gen-01",
                                          "v2-arena-top-mediocre-gen-02", "v2-arena-top-mediocre-gen-05")},
    # 斗魂上半区 / 决赛：触发词 arena_top_half / arena_first 保证
    **{i: "斗魂名次由触发词保证" for i in ("arena-top-arena-top-half-01", "arena-top-arena-first-07")},
    # 夸张修辞，说的是对面 / 本人的行为，不是名次人数
    **{i: "修辞，不涉及名次人数" for i in (
        "aram-top-carry-damage-01", "any-bot-useless-tank-02", "any-bot-useless-tank-07", "aram-bot-absent-01",
        "sr-bot-no-vision-obj-07", "any-bot-decent-but-last-06", "aram-bot-afk-like-03", "aram-bot-invisible-01",
        "v2-any-bottom-no-damage-gen-01", "any-top-lost-but-best-02", "v2-arena-bottom-decent-but-last-gen-02")},
    # 后段、输、分低（dragged_down）：队里比你强的人一定存在；"一个人的努力"是修辞
    **{i: "后段档位：前面有人" for i in ("any-bot-dragged-down-02", "any-bot-dragged-down-09", "any-bot-dragged-down-12")},
    # no_damage：伤害占比 ≤ 0.6 / n，在队里伤害表上靠后
    "any-bot-no-damage-06": "触发条件：伤害占比低",
    # afk_like：几乎没参与 = 等于少一个人
    "any-bot-afk-like-09": "触发条件：几乎没参与",
}


def unrecognized_claims(lines) -> list:
    """带最高级 / 名次 / 人数词、又不属于任何一类、也不在人工核过名单里的句子。"""
    return [ln["id"] for ln in lines if (SUPER_ZH.search(ln.get("zh", "")) or SUPER_EN.search(ln.get("en", "")))
            and not place_claims(ln) and ln["id"] not in REVIEWED_NO_PLACE]
