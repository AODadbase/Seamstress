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
    ("队内垫底", r"垫底|最后一名|末位|倒数|最沉|最凡|老末|吊车尾", r"\blast\b(?! ones? standing)|dragged most|most mortal|\brear\b|bottom of|the others went|others were better|the others did better|the rest did better",
     lambda ln: not re.search(r"经济|gold", ln["zh"] + ln["en"], re.I), lambda c: c["pos"] == c["n"] - 1),
    ("换队能排中间（现在在中间以下）", r"中间|中游|当中", r"mid-table|mid-pack|\bmiddle\b",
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
    ("五人队", r"四打五|一带四|四个人|五个人|三条路|第六人", r"four-on-five|carried four|all five|three lanes|four players|sixth player",
     lambda ln: True, lambda c: c["n"] == 5 and c["profile"] == "sr"),
    ("队里有人比你高", r"(?<!身后的)队友更|搭档更|别人做得更多|只是队友|队里有狠人|挤到了后面", r"others did\b(?!n)|went harder|just went off|shone brighter|were better|had a monster|hot team|teammate just shone",
     lambda ln: True, lambda c: c["pos"] >= 1),
    ("队里有人比你低", r"身后的队友", r"ones below you", lambda ln: True, lambda c: c["pos"] < c["n"] - 1),
    ("队内上半", r"排名靠前|名次在前|名次靠前|中上游|排前面|位置倒是不低|名次不低",
     r"ranked high|upper ranking|ranked ahead|ranked up there|top half|generous placement",
     lambda ln: ln.get("mode") != "arena", lambda c: c["n"] == 1 or 2 * c["pos"] < c["n"] - 1),
    # 通用句（mode any）里的"名次 / 排名"指队内名次；斗魂读者会当成斗魂名次读，所以斗魂里一句都不能出
    ("通用句说名次（斗魂里会被读成斗魂名次）", r"名次|排名|位置[倒不]|半区|上半|前半|垫底|倒数|末位|最后一名|中间|中游|出局|淘汰|早早",
     r"placement|\brank|(?<!to )\bfinish|(top|bottom|upper|lower) half|\blast\b|\bmiddle\b|mid-table|went out|out early|knocked out",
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
    "队内上半": dict(requires="place:upper"),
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
                      r"|前半|后半|冠军|登顶|榜|最差|比你差|更差|[0-9０-９一二三四五六七八两]个?人|第[六七八]|[六七八]支|全员|出局|淘汰|早早|老末|老二|吊车尾|当中|大家|封王|夺冠|亚军|季军")
SUPER_EN = re.compile(r"highest|lowest|\bmost\b|\bleast\b|\bbest\b|\bworst\b|\btop\b|\bfirst\b|\bsecond\b|\blast\b|\bmiddle\b"
                      r"|mid-table|whole team|everyone|nobody|\balone\b|only one|\bfour\b|\bfive\b|three lanes|\bhalf\b|\bchart\b"
                      r"|a player short|\w+est\b|worse|\d|\b(one|two|three|four|five)\b|went out|out early|squad|all of you|\b(third|fourth|fifth|sixth|seventh|eighth)\b|runner-up|every(body|one)|\brear\b|\bbottom\b|champ|trio|\bpair\b|\bduo\b|\bthe others\b|\bthe rest\b|all your teammates", re.I)
REVIEWED_REASONS = {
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
    **{i: "前段档位：后面有人" for i in ("any-top-mediocre-03", "v2-arena-top-mediocre-gen-01",
                                          "v2-arena-top-mediocre-gen-02", "v2-arena-top-mediocre-gen-05")},
    # 斗魂上半区 / 决赛：触发词 arena_top_half / arena_first 保证
    **{i: "斗魂名次由触发词保证" for i in ("arena-top-arena-top-half-01", "arena-top-arena-first-07")},
    # 夸张修辞，说的是对面 / 本人的行为，不是名次人数
    **{i: "修辞，不涉及名次人数" for i in (
        "aram-top-carry-damage-01", "any-bot-useless-tank-02", "any-bot-useless-tank-07", "aram-bot-absent-01",
        "sr-bot-no-vision-obj-07", "any-bot-decent-but-last-06", "aram-bot-afk-like-03", "aram-bot-invisible-01",
        "v2-any-bottom-no-damage-gen-01", "any-top-lost-but-best-02", "any-top-engage-cc-03")},
    # 斗魂出局早 / 晚：arena_early_out（下半区）/ arena_top_half（上半区）触发词保证
    **{i: "斗魂名次由触发词保证" for i in ("arena-bot-arena-early-out-01", "arena-bot-arena-early-out-07",
                                            "v2-arena-top-arena-top-half-gen-05")},
    # 后段、输、分低（dragged_down）：队里比你强的人一定存在；"一个人的努力"是修辞
    **{i: "后段档位：前面有人" for i in ("any-bot-dragged-down-02", "any-bot-dragged-down-09", "any-bot-dragged-down-12")},
    # "one / 一条命 / 一个" 是修辞或说本人，不是人数；"有人在拼"是后段档位（前面一定有人）；挨打主力之一 = frontline 承伤占比门槛
    **{i: "数词是修辞 / 档位保证" for i in (
        "any-top-mvp-10", "any-top-kda-clean-04", "sr-top-lane-win-07", "aram-top-solid-01", "any-bot-absent-06",
        "aram-bot-dragged-down-01", "any-bot-afk-like-03", "arena-bot-arena-early-out-02", "arena-bot-arena-passenger-06",
        "v2-any-top-mediocre-hi-dmg-05", "v2-any-top-frontline-gen-04")},
    # no_damage：伤害占比 ≤ 0.6 / n，在队里伤害表上靠后
    "any-bot-no-damage-06": "触发条件：伤害占比低",
    # afk_like：几乎没参与 = 等于少一个人
    "any-bot-afk-like-09": "触发条件：几乎没参与",
    "any-bot-no-farm-05": "half 说的是装备半成品（no_farm 保证经济全队最少），不是名次",
}


def _reviewed():
    """人工核过的名单：{id: (核过时的文字指纹, 理由)}。指纹见 REVIEWED_TEXT；文字改了指纹就对不上，得重新核。"""
    return {i: (REVIEWED_TEXT.get(i, ""), why) for i, why in REVIEWED_REASONS.items()}


GENERIC_ARENA = "通用句说名次（斗魂里会被读成斗魂名次）"   # 这一类只管斗魂，不算"已归类"：带序数 / 人数词的照样要核


def text_key(line: dict) -> str:
    """一句话中英文的指纹：人工核过的是这段文字，文字一改就得重新核。"""
    import hashlib
    return hashlib.sha1((line.get("zh", "") + "|" + line.get("en", "")).encode("utf-8")).hexdigest()[:8]


def unrecognized_claims(lines) -> list:
    """带最高级 / 名次 / 人数词、又不属于任何一类、也不在人工核过名单里（id 和文字指纹都对上）的句子。"""
    return [(ln["id"], text_key(ln)) for ln in lines if (SUPER_ZH.search(ln.get("zh", "")) or SUPER_EN.search(ln.get("en", "")))
            and not [n for n, _c in place_claims(ln) if n != GENERIC_ARENA] and REVIEWED_NO_PLACE.get(ln["id"], ("", ""))[0] != text_key(ln)]


# 核过时每句的文字指纹（text_key）。改了文字 → 指纹对不上 → 兜底探测重新拦下，得重新核再更新这里。
REVIEWED_TEXT = {
    "v2-any-top-mediocre-hi-dmg-01": "d0ffe95b",
    "v2-any-top-mediocre-hi-dmg-03": "18d9f297",
    "v2-any-top-mediocre-hi-dmg-06": "573ca658",
    "v2-any-top-mediocre-hi-cc-01": "7666081f",
    "v2-any-top-mediocre-hi-cc-02": "ee704d8d",
    "v2-any-top-mediocre-hi-cc-06": "f6bbcdc2",
    "v2-any-top-mediocre-hi-support-01": "a2be7b42",
    "v2-any-top-mediocre-hi-support-02": "5c59d7ca",
    "v2-any-top-mediocre-hi-support-04": "20fb6d19",
    "v2-any-top-mediocre-hi-support-06": "a4bc2eb4",
    "v2-any-top-mediocre-hi-tank-01": "83069c72",
    "v2-any-top-mediocre-hi-tank-04": "8094e0c8",
    "v2-any-top-mediocre-hi-farm-05": "0058b559",
    "v2-sr-top-mediocre-hi-map-02": "3ac23c25",
    "v2-sr-top-mediocre-hi-map-03": "5cd64ce4",
    "v2-sr-top-mediocre-hi-map-06": "5a611371",
    "v2-any-top-mediocre-lo-kda-03": "b3cbebb9",
    "v2-any-top-mediocre-lo-kda-04": "dd442018",
    "v2-any-top-mediocre-lo-kda-06": "622671b5",
    "v2-any-top-solid-hi-dmg-04": "ce707074",
    "v2-any-top-solid-hi-tank-04": "b63e754c",
    "any-top-mvp-04": "50bd2dc5",
    "any-top-mvp-07": "80a3f056",
    "v2-any-top-mvp-gen-04": "597bab9f",
    "any-top-lost-but-best-06": "f29a7d97",
    "sr-top-frontline-01": "c9fd8d07",
    "sr-top-roam-gank-09": "42bd8425",
    "sr-top-engage-cc-01": "6161b0fa",
    "v2-any-top-carry-damage-gen-01": "a8d43c38",
    "v2-any-top-farm-lead-gen-04": "17511767",
    "v2-sr-top-vision-obj-gen-02": "c5aeef5a",
    "any-top-mediocre-03": "f8c27317",
    "v2-arena-top-mediocre-gen-01": "2e26f7e7",
    "v2-arena-top-mediocre-gen-02": "a11b5abb",
    "v2-arena-top-mediocre-gen-05": "3f5df1cd",
    "arena-top-arena-top-half-01": "8fe7e293",
    "arena-top-arena-first-07": "e305f4fe",
    "aram-top-carry-damage-01": "75471125",
    "any-bot-useless-tank-02": "e40ae0c7",
    "any-bot-useless-tank-07": "783850d9",
    "aram-bot-absent-01": "e5d68c1d",
    "sr-bot-no-vision-obj-07": "d27ec7d1",
    "any-bot-decent-but-last-06": "e3f6f8a2",
    "aram-bot-afk-like-03": "6c1f462f",
    "aram-bot-invisible-01": "e111d0f4",
    "v2-any-bottom-no-damage-gen-01": "eff55689",
    "any-top-lost-but-best-02": "83925df6",
    "any-top-engage-cc-03": "33825a2b",
    "arena-bot-arena-early-out-01": "ecc458c2",
    "arena-bot-arena-early-out-07": "c2d7f18c",
    "v2-arena-top-arena-top-half-gen-05": "1d78a6fd",
    "any-bot-dragged-down-02": "8a5a655c",
    "any-bot-dragged-down-09": "441ea92f",
    "any-bot-dragged-down-12": "5beba9db",
    "any-top-mvp-10": "14ca14ae",
    "any-top-kda-clean-04": "8689fd7d",
    "sr-top-lane-win-07": "8b1f847c",
    "aram-top-solid-01": "b2e2cd1b",
    "any-bot-absent-06": "91a00382",
    "aram-bot-dragged-down-01": "ec0cdc58",
    "any-bot-afk-like-03": "c40c8c41",
    "arena-bot-arena-early-out-02": "d29563ad",
    "arena-bot-arena-passenger-06": "722a400c",
    "v2-any-top-mediocre-hi-dmg-05": "4a1d10c2",
    "v2-any-top-frontline-gen-04": "b4ae423c",
    "any-bot-no-damage-06": "c2a21062",
    "any-bot-afk-like-09": "6e2c9750",
    "any-bot-no-farm-05": "d5cfb2ce",
}
REVIEWED_NO_PLACE = _reviewed()
