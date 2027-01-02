"""AI 文案里的数字核对（AI 语音 `ai_voice.clean`、AI 短评 `ai_comments.check` 共用）。

提示词只许念击杀 / 死亡 / 助攻这三个数，但模型会写错（「八次白给」而这人只死了 3 次）。这里从台词里抽出
「数 + 统计类」的提法，逐个和这局的数据对：

- 归属：数字所在的小句（逗号分开）里只点到一个人（名字 / 英雄名 / 英文英雄名的第一个词）、而且没有外号或位置词（锤哥、
  瞎子、辅助、打野……认不出是谁的称呼）→ 对这个人；其他情况（小句里没人、好几个人、有认不出的称呼）→ 只要全队任何一个人
  这一项是这个数就算对。不跨小句、不跨句去猜归属：盲测里跨句猜是误杀的主要来源（外号认不出，数被算到旁边的真名上）。
- 只抽带统计词的数：「八次白给」「死了十次」「十五个助攻」「零杀」「3/7/2」「ten deaths」「died 8 times」「zero assists」。
  「一整局」「一口锅」「两个人」这类不带统计词的数不管（提示词另有规矩，这里只防念错）。
- 不核对（占位跳过）：模糊（「十几个头」「二十多个」「两三次」「a few deaths」「over twenty kills」）、比较和差值（「多一个头」
  「差两个头」「one more kill」「two kills short」）、合计（「一共」「加起来」「全队」「combined」「between them」）、
  否定（「没拿一个头」「一个头都没拿」「not a single kill」= 0 照核）、成语（「一头扎进去」「三头六臂」）、
  连杀名（双杀 / 三杀 / 五杀、double / penta kill）、等级（「6级」「a level 6 kill」）。
宁可漏拦不误杀：认不准的写法一律不管。`check()` 返回对不上的那几处，空列表 = 都对得上。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# ---------------------------------------------------------------- 中文数字
_ZH_D = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


_ZH_NUM_RE = re.compile(r"^(?:([一二两三四五六七八九])百)?(零)?(?:([一二两三四五六七八九])?(十))?([零〇一二两三四五六七八九])?$")


def zh_int(s: str) -> int | None:
    """「十五」「二十三」「一百零二」「8」「12」→ 整数；认不出（「一二」「十十」）→ None。只管 0–999。"""
    s = str(s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    m = _ZH_NUM_RE.match(s)
    if not m or not any(m.groups()):
        return None
    h, zero, t, ten, u = m.groups()
    if zero and not h:
        return 0 if not (t or ten or u) else None
    if zero and (t or ten):
        return None
    n = _ZH_D[h] * 100 if h else 0
    if ten:
        n += (_ZH_D[t] if t else 1) * 10
    if u:
        n += _ZH_D[u]
    return n


_EN_N = {"zero": 0, "no": 0, "none": 0, "one": 1, "a single": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5,
         "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_EN_N.update(_EN_TENS)
_EN_TIMES = {"once": 1, "twice": 2, "thrice": 3}


def en_int(s: str) -> int | None:
    s = re.sub(r"\s+", " ", str(s or "").strip().lower())
    if s.isdigit():
        return int(s)
    if s in _EN_N:
        return _EN_N[s]
    m = re.fullmatch(r"(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[- ](one|two|three|four|five|six|seven|eight|nine)", s)
    if m:
        return _EN_TENS[m.group(1)] + _EN_N[m.group(2)]
    return None


# ---------------------------------------------------------------- 抽提法
@dataclass
class Mention:
    stat: str            # k / d / a / kda
    value: object        # int，或 kda 时 (k, d, a)
    text: str            # 原文那一小段
    start: int
    flip: bool = False   # 「被……拿了三个头」：拿头的是被字后面那个人；如果那是对面（不是我们的人），就是这个人死了三次


_NZ = r"(\d{1,3}|[零〇一二两三四五六七八九十百]{1,5})"
_FUZZY_ZH = re.compile(r"(十几|几十|好几|两三|三四|四五|五六|六七|七八|八九|一两|几)$")
# 数前面紧挨着这些 → 是比较 / 约数 / 否定，不是这个人的数（「多一个头」「将近二十个助攻」「没拿一个头」）
_SKIP_BEFORE_ZH = re.compile(r"(多|少|差|还差|比他|比她|快|近|将近|接近|小|约|大约|大概|差不多|没|没拿|没有|不到|超过|不止|第|前|后|参与了?|协助了?|参团)\s*$")
# 数后面紧跟这些 → 约数（「二十多个头」「十来次」「八次左右」）
_SKIP_AFTER_ZH = re.compile(r"^(多|来|余|出头|左右|上下|开外)")
# 「死一次」不带「了」：假设 / 每次（「亚索死一次，对面笑一次」「再死一次就…」），不是战绩
_HYPO_ZH = re.compile(r"^(?:死|倒|白给|阵亡|送)\s*一\s*(?:次|回)")
# 整段后面紧跟这些 → 上限 / 下限（「二十杀都不到」「十个头以上」）
_SKIP_TAIL_ZH = re.compile(r"^(都不到|还不到|不到|没到|以上|以下|开外|朝上|往上|不止|还多|还少|还差|多一|少一|又一|[一二三四五六七八九十]活|一生)")
# 小句里有这些词 → 说的是合计 / 差值，不核对这个小句的数
_SUM_ZH = re.compile(r"一共|加起来|加一起|合计|总共|全队|全员|全体|(?:两|三|四|五|俩)(?:个)?人(?!头)|你(?:和|跟|与)|(?:和|跟|与)你|我们(?!的)|咱们(?!的)|比.{1,8}多|比.{1,8}少|差距")
_D_WORD = r"(?:死亡|阵亡|白给|送温暖|倒地|黑屏|灰屏|死)"
_KDA_RE = re.compile(r"(?<![\d.:/／\-–])(\d{1,2})\s*([/／\-–])\s*(\d{1,2})\s*\2\s*(\d{1,2})(?![\d/／\-–])")   # 3/2/23、22-2-11
_ZH_RULES = (
    # 先长后短；每条 (正则, 统计类)。数字在第 1 组。「送了三个头」是死亡，排在「三个头」前面
    (re.compile(r"(?:送了对面|喂了对面|送给了?对面|喂给了?对面|送了|送掉了?|送出去了?|送出|送对面|喂了|喂掉了?|喂给对面|给对面贡献了?|贡献了|送)\s*" + _NZ + r"\s*(?:个)\s*(?:人头|头)"), "d"),
    (re.compile(_NZ + r"\s*(?:个|次)?\s*助攻"), "a"),
    (re.compile(r"助攻\s*(?:拿了|有|才|就|只有)?\s*" + _NZ + r"\s*(?:个|次)"), "a"),
    (re.compile(_NZ + r"\s*(?:个)\s*(?:人头|头)(?!发|像|脑|疼|顶|号|条|一回)"), "k"),
    (re.compile(_NZ + r"\s*人头"), "k"),
    # 不带「个」的「N头」：成语太多（一头扎进、三头六臂、两头跑），只认 4 以上、后面不接成语字
    (re.compile(r"(\d{1,3}|[四五六七八九十百][零〇一二两三四五六七八九十百]{0,4})\s*头(?![扎雾六撞栽钻热脑发像疼顶号条一])"), "k"),
    (re.compile(r"(?:拿了|收了|杀了|砍了|抢了|捡了)\s*" + _NZ + r"\s*(?:个)\s*(?:人头|头|(?=[，,。！？!?；;…]|$))"), "k"),
    (re.compile(_NZ + r"\s*(?:次)?\s*击杀"), "k"),
    (re.compile(r"(?<!被)击杀\s*" + _NZ + r"\s*次"), "k"),
    (re.compile(r"(?:死亡|阵亡)\s*" + _NZ + r"\s*次"), "d"),
    (re.compile(_NZ + r"\s*杀(?![人手意气死掉])"), "k"),
    (re.compile(_NZ + r"\s*(?:次|回)\s*" + _D_WORD), "d"),
    # 「十四次倒」「四个头六次倒」：单字「倒」是死亡；排除「倒是 / 倒也 / 倒霉 / 倒数 / 倒车…」（01-02：v2 样稿一直这么写，原来漏核）
    (re.compile(_NZ + r"\s*(?:次|回)\s*倒(?![是也好挺还霉数车退贴立转戈影计卖腾过来去给])"), "d"),
    # 「送了十次」：死亡；「送了三次助攻 / 节奏 / 快递」不算
    (re.compile(r"(?:送了|白送了)\s*" + _NZ + r"\s*(?:次|回)(?!\s*(?:助攻|节奏|快递|外卖|龙|大龙|小龙|塔|视野|眼|控制|治疗|盾))"), "d"),
    (re.compile(_NZ + r"\s*" + r"(?:死亡|阵亡|死)(?![了亡去活心磕守一])"), "d"),
    (re.compile(r"(?:死了|倒了|阵亡了|白给了|跪了|躺了|倒下|倒|死|白给|阵亡)\s*(?:整整|足足)?\s*" + _NZ + r"\s*(?:次|回)"), "d"),
    (re.compile(r"被(?:杀|击杀|单杀|秒)了?\s*" + _NZ + r"\s*(?:次|回)"), "d"),
    (re.compile(_NZ + r"\s*个\s*击杀"), "k"),
)
_ZH_ZERO = (
    (re.compile(r"(?:一次|一回)(?:都|也)?(?:没|没有)(?:死|送|倒|阵亡|白给)"), "d"),
    (re.compile(r"(?:没死过|没倒过|不死之身|零死亡)"), "d"),
    (re.compile(r"一个(?:人)?头(?:都|也)(?:没|没有)(?:拿|有|捞|摸|收|抢)|没(?:拿|捞|摸|收)(?:过|到)?一个(?:人)?头"), "k"),
    (re.compile(r"一个助攻(?:都|也)(?:没|没有)(?:拿|有|捞|摸)?|没(?:拿|有)(?:过|到)?一个助攻"), "a"),
)
_TAKE_RE = re.compile(r"(?:拿了|收了|杀了|砍了|抢了|捡了)")
_TOOK_LEAD = re.compile(r"(?:被|对面|敌方|对方)[^，,。！？保护带养着]{0,6}?(?:拿|收|杀|砍|抢|捡)了?(?:＿+|你|他|她|我们|我)?\s*$")
_FED_TAIL = re.compile(r"^[^，,。！？；;]{0,5}?(?:送的|送得|送给|送掉|喂的|喂给|白送)")
_MULTI_ZH = {"一", "二", "两", "三", "四", "五"}     # 一杀 / 三杀 / 五杀：连杀名或口头说法（「一杀一个准」）
# 「一杀两死」「五杀零死」：紧跟着 N 死 / N 助攻 → 是战绩写法，按击杀数核对（不是连杀名）
_KDA_NEXT_ZH = re.compile(r"^\s*[、，,]?\s*(?:\d{1,3}|[零〇一二两三四五六七八九十百]{1,4})\s*(?:死|次死|助攻|助)")

_NE = (r"(\d{1,3}|zero|no|none|a\s+single|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
       r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
       r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)")
_EN_RULES = (
    (re.compile(r"\b(?:fed|feeding|feeds|gave\s+(?:up|away)|giving\s+(?:up|away)|donated|handed(?:\s+(?:out|over))?|served\s+up)\s+"
                r"(?:the\s+enemy\s+|the\s+enemies\s+|them\s+|the\s+other\s+team\s+|away\s+)?" + _NE + r"\s+kills?\b", re.I), "d"),
    (re.compile(r"\b(?:coughed\s+up|gifted|gave)\s+(?:the\s+enemy\s+|them\s+|away\s+)?" + _NE + r"\s+kills?\b", re.I), "d"),
    # 「fed his lane opponent seven kills」「gave Jinx seven kills」：中间夹了宾语 → 给谁的说不准，不核对
    (re.compile(r"\b(?:fed|gave|coughed\s+up|donated|handed|served\s+up|gifted)\s+(?:[A-Za-z'’]+\s+){1,3}?" + _NE + r"\s+kills?\b", re.I), "skip"),
    (re.compile(r"\b" + _NE + r"[\s-]+(kills|deaths|assists|takedowns|kill|death|assist|takedown)\b", re.I), None),
    (re.compile(r"\b(?:died|dying|dies|fell|went\s+down|(?:got|was|were)\s+(?:killed|deleted|caught))\s+(?:only\s+|just\s+|a\s+total\s+of\s+)?" + _NE + r"\s+times\b", re.I), "d"),
    (re.compile(r"\b(?:died|dying|dies|fell|went\s+down)\s+(?:only\s+|just\s+)?(once|twice|thrice)\b", re.I), "d"),
)
# "went 0 and 13" / "went 3-6"：击杀和死亡（玩家都这么说 K-D）
_EN_KD = re.compile(r"\bwent\s+" + _NE + r"\s*(?:and|-|–)\s*" + _NE + r"\b(?!\s*(?:/|-|and)\s*\d)", re.I)
# 「Yasuo, nine and two」「Lee Sin, zero and seven.」：句首的名字（大写开头，1～3 个词）+ 逗号 + A and B，后面不接 assists / 第三个数
#  → 击杀和死亡（01-02：v2 英文样稿这么写，原来漏核）。不在句首的「, two and two」不认（可能是别的并列）
_EN_NAME_KD = re.compile(r"(?:^|(?<=[.!?;:]\s)|(?<=[.!?;:]))\s*(?:And\s+|Then\s+|Also\s+)?(?!(?:Still|Well|So|Yes|No|Nope|Okay|OK|Honestly|Sure|Look|Oh|Hey|But|Plus|Then|Also|And|Again|Anyway|Sadly|Somehow|Basically|Overall|Meanwhile|Finally|Later|First|Second|Now|Today|Tonight|Here|There|Fine|Right|Wow|Damn|Sorry|Seriously|Literally|Together|Combined|Between)\b)(?:＿+|[A-Z][A-Za-z'’.]*(?:\s+[A-Z][A-Za-z'’.]*){0,2}),\s+"
                         + _NE + r"\s+and\s+" + _NE + r"\b(?!\s*(?:assists?|takedowns?|kills?|deaths?|,\s*" + _NE + r"\b|and\b|/|-))")
_EN_ZERO = (
    (re.compile(r"\b(?:never\s+died|didn'?t\s+die(?:\s+once)?|deathless|zero[\s-]death|not\s+a\s+single\s+death|"
                r"without\s+(?:a\s+single\s+)?dying|unkilled)\b", re.I), "d"),
    (re.compile(r"\b(?:not\s+(?:a\s+single|one)\s+kill|without\s+(?:a\s+(?:single\s+)?|one\s+|any\s+)kill|kill-?less|"
                r"(?:didn'?t|did\s+not|never)\s+(?:get|touch|grab|take|land|score|have)\s+(?:a\s+(?:single\s+)?|one\s+|any\s+)kill)\b", re.I), "k"),
    (re.compile(r"\b(?:not\s+(?:a\s+single|one)\s+assist|without\s+(?:a\s+(?:single\s+)?|one\s+|any\s+)assist|"
                r"(?:didn'?t|did\s+not|never)\s+(?:get|touch|grab|have)\s+(?:a\s+(?:single\s+)?|one\s+|any\s+)assist)\b", re.I), "a"),
    (re.compile(r"\b(?:not\s+one\s+death|without\s+(?:one|any)\s+death)\b", re.I), "d"),
)
# 数前面是这些 → 约数 / 比较 / 等级 / 连杀名，不核对
_SKIP_BEFORE_EN = re.compile(r"\b(a\s+few|few|several|some|a\s+couple(?:\s+of)?|dozens?\s+of|a\s+lot\s+of|lots\s+of|many|tons?\s+of|"
                             r"over|under|about|around|almost|nearly|roughly|like|at\s+least|more\s+than|less\s+than|"
                             r"fewer\s+than|close\s+to|upwards\s+of|level|lvl|double|triple|quadra|penta|first)\s*$", re.I)
# 数后面是这些 → 比较 / 差值（"one more kill"、"two kills short"、"three kills ahead"）
_SKIP_AFTER_EN = re.compile(r"^\s*(?:more|fewer|less|extra|short|ahead|behind|away|up|down|shy|than|plus|\+)(?![A-Za-z])", re.I)
_SUM_EN = re.compile(r"\b(combined|between\s+them|together|in\s+total|total|altogether|whole\s+team|team(?:'s)?|squad|"
                     r"all\s+five|all\s+four|all\s+three|both|from\s+(?:two|three|four|five)\s+(?:people|players)|"
                     r"the\s+(?:two|three|four|five)\s+of\s+them|between\s+(?:you|us|the\s+two)|lead|gap|deficit|more\s+than|(?<!\bother\s)(?<!\brather\s)than|"
                     r"involved\s+in|participated\s+in|assisted\s+on|assisted|set\s+up|hand\s+in|part\s+in|in\s+on|teammates|team\s*mates)\b", re.I)
_STAT_EN = {"kill": "k", "kills": "k", "death": "d", "deaths": "d", "assist": "a", "assists": "a"}


@dataclass
class _Span:
    a: int
    b: int

    def start(self, *_g) -> int:
        return self.a

    def end(self, *_g) -> int:
        return self.b


def extract(text: str, lang: str) -> list:
    """台词 → [Mention]（按出现顺序，不重叠：先认出来的那段占位）。"""
    s = str(text or "")
    taken: list = []
    out: list = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    def add(stat, value, m, flip=False):
        a, b = m.start(), m.end()
        if not free(a, b):
            return
        taken.append((a, b))
        out.append(Mention(stat, value, s[a:b], a, flip))

    for m in _KDA_RE.finditer(s):
        add("kda", (int(m.group(1)), int(m.group(3)), int(m.group(4))), m)
    if lang == "zh":
        for rx, stat in _ZH_ZERO:
            for m in rx.finditer(s):
                add(stat, 0, m)
        for rx, stat in _ZH_RULES:
            for m in rx.finditer(s):
                raw = m.group(1)
                before = s[max(0, m.start(1) - 4):m.start(1)]
                after = s[m.end(1):m.end(1) + 2]
                skip = (_FUZZY_ZH.search(before[-2:] + raw) or raw.endswith("几") or raw.startswith("几")
                        or _SKIP_BEFORE_ZH.search(before) or _SKIP_AFTER_ZH.search(after) or _SKIP_TAIL_ZH.search(s[m.end():m.end() + 3])
                        or (stat == "k" and m.group(0).rstrip().endswith("杀") and "击杀" not in m.group(0) and raw in _MULTI_ZH
                            and not _KDA_NEXT_ZH.match(s[m.end():m.end() + 6]))
                        or (stat == "d" and _HYPO_ZH.match(m.group(0)))
                        or (raw == "一" and s[m.end():m.end() + 1] in ("都", "也", "没", "不"))
                        or (stat == "d" and raw == "一" and m.group(0).endswith("死") and s[m.end():m.end() + 1] in ("，", ",", "就", "也", "团", "全", "整", "。")
                            and not re.search(r"(?:\d|[零〇一二两三四五六七八九十]|杀)\s*$", s[max(0, m.start() - 2):m.start()])))
                if skip:
                    taken.append((m.start(), m.end()))         # 认出来了但不核对：占位，别让更短的规则再认一遍
                    continue
                v = zh_int(raw)
                if v is None:
                    continue
                lead = re.split(r"[。！？!?；;，,…]", s[max(0, m.start() - 10):m.start()])[-1]     # 同一个小句里、前面 10 个字以内
                # 翻转只认「被 X 拿了 / 对面拿了（亚索 / 你）N 个头」：拿头的动作和数之间最多夹一个名字或「你」
                # （「被金克丝保着的盲僧六个头」不翻）；「N 个头都是你送的 / 全送给对面了」也是死亡
                took = bool(_TAKE_RE.match(m.group(0)) and re.search(r"被|对面|敌方|对方", lead)) or bool(_TOOK_LEAD.search(lead))
                fed = _FED_TAIL.match(s[m.end():m.end() + 8]) if stat == "k" else None
                if fed and not re.search(r"你|他|她", fed.group(0)):
                    add("d", v, m)                     # 「锤石十三个头都是送的」：锤石送的 → 锤石的死亡
                    continue
                add(stat, v, m, flip=(stat == "k" and (took or bool(fed))))   # 「墨菲特五个头都是你喂的」：墨菲特拿的 / 你送的
    else:
        for rx, stat in _EN_ZERO:
            for m in rx.finditer(s):
                add(stat, 0, m)
        for rx in (_EN_KD, _EN_NAME_KD):
            for m in rx.finditer(s):
                k, d = en_int(re.sub(r"\s+", " ", m.group(1).lower())), en_int(re.sub(r"\s+", " ", m.group(2).lower()))
                if k is not None and d is not None:
                    # 「Yasuo, nine and two」：提法从数开始（名字那一段是标签小句，按 _LABEL 归到这个人）
                    add("kd", (k, d), m if rx is _EN_KD else _Span(m.start(1), m.end(2)))
        for rx, stat in _EN_RULES:
            for m in rx.finditer(s):
                raw = m.group(1)
                if (_SKIP_BEFORE_EN.search(s[max(0, m.start() - 24):m.start()]) or _SKIP_AFTER_EN.search(s[m.end(1):m.end(1) + 8])
                        or _SKIP_AFTER_EN.search(s[m.end():m.end() + 10])):
                    taken.append((m.start(), m.end()))
                    continue
                if stat == "skip":
                    taken.append((m.start(), m.end()))
                    continue
                low = re.sub(r"\s+", " ", raw.lower())
                st = stat or _STAT_EN.get(m.group(2).lower())
                if st is None:
                    continue
                singular = stat is None and not m.group(2).lower().endswith("s")
                if low in ("no", "none") and singular:
                    taken.append((m.start(), m.end()))     # "No kill was safe"：不是 0 杀
                    continue
                v = _EN_TIMES.get(low) if low in _EN_TIMES else en_int(low)
                if v is None:
                    continue
                if singular and v not in (0, 1):
                    taken.append((m.start(), m.end()))     # "a 5-kill lead"、"two-kill swing"：形容词用法
                    continue
                add(st, v, m)
    out.sort(key=lambda x: x.start)
    return out


# ---------------------------------------------------------------- 核对
_SENT_RE = {"zh": re.compile(r"[^。！？!?；;…]+[。！？!?；;…]*"),
            "en": re.compile(r"(?:[^.!?;…]|\.(?=\d)|(?<=\b(?:Dr|Mr|Ms|St))\.|(?<=\bMrs)\.)+[.!?;…]*")}
_CLAUSE_RE = {"zh": re.compile(r"[^，,、—]+[，,、—]*"),          # 冒号不断开：「锤石：十五杀」「Thresh: fifteen assists」是标签
              "en": re.compile(r"(?:[^,—]|,(?=\d))+[,—]*")}


@dataclass
class Player:
    names: tuple         # 名字 / 英雄 / 外号（念出来的样子）
    k: int
    d: int
    a: int

    def get(self, stat: str):
        if stat == "kda":
            return (self.k, self.d, self.a)
        if stat == "kd":
            return (self.k, self.d)
        return getattr(self, stat)


def player(names, k, d, a) -> Player:
    """names：名字、英雄名……；多词的英文英雄名再加第一个词（Lee Sin → Lee，Miss Fortune → Miss 不加：太短太常见）。"""
    ns = {str(x).strip() for x in names if str(x or "").strip()}
    for x in list(ns):
        parts = x.split()
        if len(parts) > 1 and x.isascii():
            first, last = parts[0].strip("."), parts[-1].strip(".")
            if len(first) >= 3 and first.lower() not in _COMMON_EN and en_int(first.lower()) is None:
                ns.add(first)
            if len(last) >= 4 and last.lower() not in _COMMON_EN and en_int(last.lower()) is None:
                ns.add(last)                       # Dr. Mundo → Mundo；Twisted Fate → Fate
    return Player(tuple(sorted(ns, key=len, reverse=True)), int(k or 0), int(d or 0), int(a or 0))


_COMMON_EN = {"the", "miss", "master", "twisted", "aurelion", "dr", "jarvan", "tahm", "xin", "fate", "fortune", "king", "sol"}
# 认不出是谁的称呼：外号、位置。小句里有它 → 不按小句里的真名归属（「金克丝助攻十九，锤哥十五杀」在一个小句里时）
UNKNOWN_REF_ZH = re.compile(r"锤哥|瞎子|瞎哥|李青|石头人|快乐风男|风男|托儿索|孤儿索|德玛|钩子哥|金克斯|狗头|小炮|女警|日女|男枪|女枪|EZ|ez|大嘴|琴女|光辉|"
                            r"的|和|跟|与|同|帮|给|替|旁边|身边|后面|前面|"
                            r"辅助|打野|上单|中单|中路|下路|上路|射手|AD|ADC|adc|C位|法师|坦克|刺客|队友|对面|那位|这位|他|她|俩")
UNKNOWN_REF_EN = re.compile(r"\b(support|jungler|jungle|mid(?:dle)?|top(?:laner)?|bot(?:\s+lane)?|adc|carry|laner|teammates?|buddy|"
                            r"yas|monk|blind\s+monk|rock|"
                            r"he|she|him|her|his|they|them|their|the\s+other|enemy|enemies)\b", re.I)


def name_re(nm: str) -> str:
    """名字的正则：英文名字前后不能紧挨字母（玩家叫 Al / Ab / Shi，不能把 almost、about、shit 遮掉）；
    紧挨数字可以（「Uzi7779个头」：Uzi777 后面的 9 是数）。中文名按子串。"""
    e = re.escape(nm)
    return r"(?<![A-Za-z])" + e + r"(?![A-Za-z])" if nm.isascii() else e


def mask_names(text: str, names) -> str:
    """把名字 / 英雄名换成等长的占位符再抽数字（名字里的数：Uzi777、2B、T1 Faker）。长度不变，位置照旧对得上。"""
    s = str(text or "")
    for nm in sorted({str(n) for n in names if str(n or "").strip()}, key=len, reverse=True):
        # 名字本身是个数词（玩家叫 Zero / Ten）：只按原样大小写遮，别把句子里的 zero deaths 一起遮掉
        fl = 0 if (nm.isascii() and en_int(nm.lower()) is not None) else re.I
        s = re.sub(name_re(nm), lambda m: "＿" * len(m.group(0)), s, flags=fl)
    return s


def _find(seg: str, nm: str, lang: str) -> int:
    """名字在这段里的位置（英文按整词）；没有 → -1。"""
    low, n = seg.lower(), nm.lower()
    if lang != "zh" and len(n) < 2:
        return -1
    if n.isascii():
        if en_int(n) is not None:                  # 玩家叫 Zero / Ten：只认原样大小写（句子里的 zero deaths 不是他）
            m = re.search(r"(?<![A-Za-z])" + re.escape(nm) + r"(?![A-Za-z])", seg)
        else:
            m = re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low)
        return m.start() if m else -1
    return low.find(n)


def _who(seg: str, players: list, lang: str) -> list:
    """这段里点到了谁 → [(players 的下标, 位置)]。"""
    hit = []
    for i, p in enumerate(players):
        pos = [x for x in (_find(seg, nm, lang) for nm in p.names) if x >= 0]
        if pos:
            hit.append((i, min(pos)))
    return hit


def _ok(m: Mention, stat: str, cands: list, team: Player | None) -> bool:
    if any(p.get(stat) == m.value for p in cands):
        return True
    return team is not None and stat not in ("kda", "kd") and team.get(stat) == m.value


# 「凭空编的数」那一层（PM 第 7 轮）：用第 6 轮盲测语料量过按段误杀再决定开不开，见 evals/ai_text/README.md
INVENTED_BLOCKS = False

# 线上只拦「明确点名」的写法：数（或 KDA）前面紧挨着这个人的名字 / 「你」，中间只夹这些词；数后面、整个小句里没有时间 / 部分的说法。
# 别的写法（「前二十分钟就拿了 5 个头」「被打野抓死了 2 次」「参团」「又死了一次」）只在评测里记 numbers_loose（PM 第 7 轮裁定）。
_GAP_OK = {
    # ＿ = 同一个人的另一个名字（「二狗的亚索」：玩家名 + 英雄名）；数前面只点到这一个人时才会走到这里
    "zh": re.compile(r"[\s，,、：:和及与＿「」『』“”\"]|被(?:对面|敌方|对方)?(?:拿了|收了|杀了|砍了|抢了)|就|这把|这局|本局|全场|整局|一共|总共|拿了|拿下了?|收了|砍了|杀了|死了|倒了|送了|阵亡了?|白给了?|"
                     r"是|有|打出了?|交出了?|战绩|数据|的|只|才|仅|虽然|虽|但是|但|可是|却|也|KDA|kda|击杀|助攻|整整|足足|居然|竟然|（|）|\(|\)|—|"
                     r"收下了?|斩获了?|砍下了?|拿到了?|贡献了?|送出了?|挂了|"),
    "en": re.compile(r"[\s,:;\-–—＿\"“”]|'s|’s|'ve|’ve|\b(?:on|our|KDA|line|of|managed|had|has|got|picked\s+up|racked\s+up|(?:finished|ended)(?:\s+up)?(?:\s+the\s+game)?(?:\s+(?:with|at|on))?|collected|led\s+(?:the\s+(?:game|team|way)\s+)?with|with|"
                     r"went|was|is|scored|posted|recorded|and|a|an|only|just|total(?:\s+of)?|died|fed|gave\s+up|you|your|you've|you'd|you're|’ve|'ve|actually|literally|"
                     r"whopping|somehow|took|secured|notched|dished\s+out|chipped\s+in(?:\s+with)?|killed|were|got)\b|[()]", re.I),
}
_LABEL = {"zh": re.compile(r"\s*(?:至于|说到|还有|再看|然后是|最后是|轮到|(?:全场|本场)?MVP\s*[：:]?)?\s*＿+\s*(?:呢|嘛|啊)?\s*[，,—]*\s*"),
          "en": re.compile(r"\s*(?:as\s+for|and|then|finally|meanwhile|MVP\s*:?)?\s*＿+\s*[,—]*\s*", re.I)}
# 数前面紧挨着「帮 / 给 / 替 + 名字」：名字是受益的人，不是说的那个人（「你帮小五拿了 1 个人头」）
# 数后面紧跟这些 → 说的是一部分 / 频率（「died twice to Lee Sin」「died once again / every 4 minutes」「twice as often」）
_TAIL_PARTIAL = {"zh": re.compile(r"^\s*(?:是在|里|中|内|才)"),
                 # 英文反过来写（reviewer 第 11 轮）：数后面紧接着句子 / 小句结束、and / but、in total / this game、
                 # 下一个名字、「with N deaths」这类，才算点名；后面接别的（位置、时段、在做什么、介词短语）一律算部分说法，只记录
                 "en": re.compile(r"^(?!\s*(?:$|[.!?,;:)\]\"”'’—–＿]|-\s|(?:and|but|plus|apiece|overall|total|combined|altogether|together|whereas|so|because|line|scoreline|which|then|yet|though|although|is|was|are|were|isn'?t|wasn'?t|aren'?t|weren'?t|says|said|kept|carried|won|made|beat|speaks?|tells?|shows?|means?|did|does|helped|put|gave|say|tell|show|mean|speak|matter|matters|mattered)\b|"
                                  r"in\s+(?:total|all|the\s+game|that\s+game|this\s+game|the\s+match)\b|(?:this|that|the\s+whole|all|the)\s+(?:game|match)\b|"
                                  r"for\s+the\s+(?:game|match)\b|while\s+(?:＿|you|he|she|they|his|her|the\s+rest)|as\s+a\s+team\b|on\s+(?:support|＿)|as\s+(?:a\s+)?support\b|between\s+us\b|on\s+the\s+(?:board|scoreboard)\b|to\s+go\s+with\b|"
                                  r"with\s+(?:only\s+|just\s+)?\S+\s+(?:kills?|deaths?|assists?)\b))", re.I)}
# 句首的介词短语（「Around mid, X died twice」「During the siege, …」「在下路，…」）：后面说的是那一段
_LEAD_PREP = {"zh": re.compile(r"^\s*(?:在|于|当|等到)"),
              "en": re.compile(r"^\s*(?!in\s+(?:total|all)\s*(?:,|\b(?:we|our|the\s+team|us)\b))(?:in|at|during|around|on|under|after|before|by|near|inside|across|over|early|late|once|when|while)\b", re.I)}
_BASE_STATS = {"kda": {"k", "d", "a"}, "kd": {"k", "d"}}
_SOLO_SUM = {"zh": re.compile(r"一共|总共|合计|全场|整局"), "en": re.compile(r"\bin\s+total\b|\ba\s+total\s+of\b|\btotal\b", re.I)}
# 名字前面是「帮 / 给 / for / with」之类：数不是这个人的。「一群人 + 除了 / except + 名字」也一样：后面的数是那群人的合计
_GROUP_EXCL = {"zh": r"(?:大家|其他人|其余人|其他几个人?|别人|队友们?|剩下的人|剩下几个人?|我们几个|我们四个人?|咱们几个|所有人)\s*(?:除了|除开|除去|除|不算|不计|去掉|刨去|刨掉|扣掉|扣除|撇开|抛开)",
               "en": r"(?:everyone(?:\s+else)?|everybody(?:\s+else)?|all(?:\s+of\s+us)?|anyone|the\s+rest\s+of\s+(?:us|the\s+team)|the\s+(?:two|three|four|\d)\s+of\s+us|the\s+others|our\s+(?:team|side))\s+"
                     r"(?:except(?:\s+for)?|besides|minus|excluding|apart\s+from|aside\s+from|other\s+than|not\s+counting|discounting|not\s+including)"}
# but 也可能是「但是」（「Thresh shielded the others but Jinx died 9 times」），也可能是「除了」（「Looks like everyone but Jinx had 12 kills in total」）。
# 光看词分不清，按数据判断：后面的数正好是「全队减去这个人」（或再减去本人）就是「除了」，不算点名；对不上就当「但是」，后面照样点名。
_GROUP_BUT_EN = re.compile(r"(?:everyone(?:\s+else)?|everybody(?:\s+else)?|all(?:\s+of\s+us)?|anyone|the\s+rest\s+of\s+(?:us|the\s+team)|"
                           r"the\s+(?:two|three|four|\d)\s+of\s+us|the\s+others|our\s+(?:team|side))\s+but\s*$", re.I)


def _helped(pre: str, lg: str, fits_rest=None) -> bool:
    """名字前面的说法让数不归这个名字：帮 / 给 / for / with，一群人 + 除了 / except；一群人 + but 且数正好是其余人的合计。"""
    if _HELPED[lg].search(pre):
        return True
    if lg != "en":
        return False
    g = _GROUP_BUT_EN.search(pre)
    return bool(g and fits_rest and fits_rest(g.group(0)))


def _vals(x) -> tuple:
    return x if isinstance(x, tuple) else (x,)


def _rest_fits(m, stat: str, who, team, seen):
    """一群人 + but + who 时，数是不是「全队减去 who」；everyone else / the others / the rest 还可以再减一名
    本人或前面说到的人（seen）。KDA / KD 逐项比。"""
    def fits(group: str) -> bool:
        if team is None or who is None:
            return False
        got = _vals(m.value)
        base = tuple(r - x for r, x in zip(_vals(team.get(stat)), _vals(who.get(stat))))
        if len(got) != len(base):
            return False
        if got == base:
            return True
        if re.search(r"\b(?:else|others|rest)\b", group, re.I):
            return any(got == tuple(r - x for r, x in zip(base, _vals(p.get(stat)))) for p in seen if p is not who)
        return False
    return fits


_HELPED = {"zh": re.compile(r"(?:(?:帮|给|替|为|跟|和|与|同|送了?|送给|喂了?|喂给|让给|让)|" + _GROUP_EXCL["zh"] + r")\s*$"),
           "en": re.compile(r"\b(?:(?<!\bexcept\s)(?<!\bthanks\s)(?<!\bsave\s)for|with|(?<!\bthanks\s)(?<!\bdue\s)(?<!\bshoutout\s)to|helped|gave|(?<!\bother\s)(?<!\brather\s)than|fed|" + _GROUP_EXCL["en"] + r")\s*$", re.I)}
# 「的战绩 / 的 KDA」「二狗的亚索」：「的」不是外号 / 位置词
_DE_OK = re.compile(r"的\s*(?:战绩|KDA|kda|数据)\s*(?:是)?|的(?=＿)")
# 全队那一句里明说全队的词
# 只认说明是全场合计的词；光说「我们 / We」可能是某一段（「We got 2 kills, then Baron」），只记录
_TEAM_WORD = {"zh": re.compile(r"全队|全员|一共|总共|合计|加起来|整局|全场"),
              "en": re.compile(r"\b(?:as\s+a\s+team|in\s+total|in\s+all|a\s+total\s+of|total|combined|altogether|whole\s+team|the\s+whole\s+game|all\s+game)\b", re.I)}
# 位置 / 某一个人（全队那一句里说到这些，数就不是全队合计）
_ROLE = {"zh": re.compile(r"打野|上单|中单|中路|下路|上路|辅助|射手|ADC|adc|AD|上野|中野|野辅|C位|核心|队友|有人|谁|最惨|最多|最少|最高|最低|"
                         r"一个人|俩|仨|[两二三四几][个位人]|二位|哥俩|哥仨|双人|双排|组合"),   # 查之前先去掉数本身
         "en": re.compile(r"\b(?:jungler|jungle|top\s*laner|top|mid\s*laner|mid|adc|ad\s*carry|carry|carries|support|bot\s*laner|"
                          r"one\s+(?:player|person|guy)|someone|player|teammate|who|most|least|best|worst|highest|lowest|"
                          r"two|three|four|pair|trio|duo|both|me\s+and)\b", re.I)}
# 全队那一句里的「我们 / 咱们 / our team / the team」：和全队词一起出现时不算「两个人的合计」
_WE = {"zh": re.compile(r"我们|咱们|我方|全队|五个人?"), "en": re.compile(r"\b(?:we|our\s+team|the\s+team|our|team(?:'s)?|(?:the\s+)?squad|everyone|all\s+five\s+of\s+us|the\s+five\s+of\s+us|all\s+of\s+us)\b", re.I)}
_ENEMY = {"zh": re.compile(r"对面|敌方|对方|双方|两边|对手"), "en": re.compile(r"\b(?:enemy|enemies|they|their|them|both\s+teams|opponents?)\b", re.I)}
# 列举：小句里除了数只剩逗号 / and（「, 7 deaths and 7 assists」）
_LISTY = re.compile(r"[\s,，、;；.。!！:：]*(?:(?:and|plus|with|和|及|与|以及)[\s,，、;；.。!！]*)?", re.I)


# 全队那一句：数前面的主语只能是这些（反过来认，reviewer 第 18 轮：「双C / 前排 / backline / our mages」列不完）
# 「除了 + 人 / 位置」（「除了金克丝，全队才十五个头」「Minus Jinx, we had 15 kills」）：说的是去掉一个人的合计；
# 「除此之外 / Besides that / Without a doubt」不算（reviewer 第 20 轮）。查之前名字已遮成 ＿
_PERSON = r"(?:＿+|你|我|他|她|打野|上单|中单|中路|下路|辅助|射手|ADC|adc|C位)"
_EXCEPT = {"zh": re.compile(r"(?:除了|除开|除去|除|不算|不计|不看|去掉|刨去|刨掉|扣掉|扣除|撇开|抛开)\s*" + _PERSON + r"|" + _PERSON + r"\s*(?:之外|以外|不算|不计|除外)"),
           "en": re.compile(r"\b(?:apart\s+from|aside\s+from|except(?:\s+for)?|excepting|excluding|besides|minus|not\s+counting|(?:if\s+you\s+)?don'?t\s+count|other\s+than|outside\s+of|"
                            r"without|save\s+for|bar|everyone\s+but|discounting|not\s+including|leaving\s+out)\s+"
                            r"(?:＿+|me|him|her|you|our\s+(?:jungler|support|adc|carry|top\s*laner|mid\s*laner))|＿+\s+(?:aside|excluded|out)(?=\s*[,，.;])|leaving\s+(?:＿+|me|him|her|you)\s+(?:aside|out)\b", re.I)}
_NOT_SUM = {"zh": re.compile(r"除此之外|除此以外"), "en": re.compile(r"\b(?:other|more|rather|less)\s+than\s+(?:that|this)\b|\bbesides\s+(?:that|this)\b", re.I)}
_TEAM_SUBJ = {"zh": re.compile(r"全队上下|全队|全员|我们队|整个队伍|团队|我们|咱们|我方|大家|所有人|五个人?|一共|总共|合计|加起来|整局|全场|这局|这把|本局|整场|拢共|共"),
              "en": re.compile(r"\b(?:as\s+a\s+team|(?:all|the)\s+(?:five\s+)?of\s+us|we|everyone|the\s+squad|our\s+side|our\s+(?:whole\s+)?team|the\s+(?:whole\s+)?team|team|us|"
                               r"in\s+total|in\s+all|a\s+total\s+of|total|combined\s+for|combined|altogether|together|this\s+game|that\s+game|the\s+game)\b", re.I)}


def _team_subject(pre: str, lg: str) -> bool:
    """数前面除了全队的说法和 _GAP_OK 里的动词 / 虚词，没有别的主语。"""
    t = _GAP_OK[lg].sub("", _TEAM_SUBJ[lg].sub("", pre))
    return not re.sub(r"[\s,，、:：;；.。]", "", t)


def _strip_spans(masked: str, spans: list) -> str:
    out, last = [], 0
    for a, b in sorted(spans):
        out.append(masked[last:a])
        last = b
    out.append(masked[last:])
    return "".join(out)


_BEI_TOOK = re.compile(r"被(?:对面|敌方|对方)?(?:拿了|收了|杀了|砍了|抢了)")
_YOU = {"zh": re.compile(r"你"), "en": re.compile(r"\b(?:you|your)\b", re.I)}
_CLAUSE_PARTIAL = {
    "zh": re.compile(r"(?:\d+|[一二两三四五六七八九十]+)\s*分钟|前期|开局|中期|后期|对线|团战|大龙|小龙|龙团|先锋|远古龙|下路|上路|中路|野区|河道|高地|塔下|"
                     r"是在|来自|都是抢|是抢的|那一波|这一波|其中|里面|当中|上一把|上把|上局|这波|那波|一波|至少|起码|最少|最多|将近|"
                     r"龙魂|魂团|塔团|开团|上半场|下半场|这一套|那一套|[一二三两]塔|团里|的时候|时候|残局|收尾|"
                     r"之前|之后|以前|以后|阶段|为止|一个人(?:就|也)|被.{0,6}(?:抓|单杀|秒)|又|再|每|还|已经|到现在|打到"),
    "en": re.compile(r"\b(?:minutes?|mins?|early|(?:late|mid|early)\s*game|down\s+(?:bot|top|mid)|(?:top|bot)\s*side|by\s+the|before|after|first|last\s+game|lane|laning|teamfights?|that\s+fight|one\s+fight|alone|"
                     r"at\s+least|ganks?|in\s+a\s+row|already|so\s+far|until|still|"
                     r"baron|nashor|dragons?|drakes?|herald|elder|soul|river|jungle|towers?|turrets?|inhibs?|inhibitors?|nexus|fights?|skirmish\w*|"
                     r"dives?|(?:that|the|this)\s+(?:last\s+|final\s+)?(?:play|push|pick)|bot\s+lane|top\s+lane|mid\s+lane|of\s+(?:them|those|his|her|their)|stolen|denied|from\s+legend)\b", re.I),
}


def _tight(masked: str, ref_end: int, rel: int, spans: list, lg: str) -> bool:
    """名字（或「你」）到数之间只夹 _GAP_OK 里的词（同一小句里前面的提法先剔掉：「亚索六杀七死」的「七死」）。"""
    gap = list(masked[ref_end:rel])
    for a, b in spans:
        for i in range(max(a, ref_end), min(b, rel)):
            gap[i - ref_end] = " "
    return _GAP_OK[lg].sub("", "".join(gap)).strip() == ""


def _refs(seg: str, masked: str, players: list) -> list:
    """小句里每一处点到的我们的人 → [(players 下标, 开始, 结束)]（遮名字后的每一段 ＿ 对回是谁）。"""
    out = []
    for mm in re.finditer(r"＿+", masked):
        txt = seg[mm.start():mm.end()].lower()
        hits = {}
        for i, p in enumerate(players):
            ln = max((len(str(nm)) for nm in p.names if str(nm) and txt.startswith(str(nm).lower())), default=0)
            if ln:
                hits[i] = ln
        top = max(hits.values(), default=0)
        who = [i for i, ln in hits.items() if ln == top]
        if len(who) == 1:                          # 两个人同名（都叫 Shi）：说不准是谁，不算点名
            out.append((who[0], mm.start(), mm.end()))
    return out


def _nearest(refs: list, yous: list, masked: str, rel: int, own, players: list, lg: str):
    """数前面最近的那个称呼：我们的某个人，或者（短评）「你」= own → (下标, 开始, 结束)；没有 → None。"""
    best = None
    for i, a, b in refs:
        if b <= rel and (best is None or a > best[1]):
            best = (i, a, b)
    if own is not None:
        for y in yous:
            mm = _YOU[lg].match(masked, y)
            if mm and mm.end() <= rel and (best is None or y > best[1]):
                best = (players.index(own), y, mm.end())
    return best


def _value_set(players: list, team) -> set:
    """这局我们这边真有的数：每个人的 K / D / A、参团数（K + A），全队合计。"""
    out = set()
    for p in players:
        out |= {p.k, p.d, p.a, p.k + p.a}
    if team is not None:
        out |= {team.k, team.d, team.a}
    return out


def check(text: str, lang: str, players: list, own: Player | None = None, strict: bool = False, loose: bool = False,
          invented: bool = False, whole_team: bool = False) -> list:
    """→ 对不上的 [(提法原文, 统计类, 念的数, 应该是什么)]；空 = 都对得上（或者没提数字、没有明确点名）。
    players = 这局我们这一队；own = 这句只讲这一个人（AI 短评每人一句，「你」= own）。
    默认（线上）：只报「明确点名」的错——数前面紧挨着唯一点到的那个人（或「你」），中间只夹 _GAP_OK，小句里没有时间 / 部分的说法。
    loose = 评测用：没明确点名的也报（归不准就对全队任一人 / 全队合计，和第 1–6 轮的行为一样），记成 numbers_loose。
    strict = 评测用：在 loose 之上，小句里没点到人就沿用同一句里上一个小句唯一点到的人，记成 numbers_strict。
    whole_team = 短评里冲着全队的那一句：没点到人、小句开头紧挨着的数（「死了九十九次」）按全队合计核对。
    invented = 线上另一层（PM 第 7 轮）：没明确点名、但这个数这局谁都没有（K / D / A / 参团 / 全队合计都不是）→ 也报（凭空编的数）。"""
    lg = "zh" if str(lang).startswith("zh") else "en"
    loose = loose or strict
    s = str(text or "")
    players = [p for p in players if isinstance(p, Player)]
    if own is not None and not any(p is own for p in players):
        players = players + [own]
    ms = extract(mask_names(s, [nm for p in players for nm in p.names]), lg)
    if not ms:
        return []
    team = Player((), sum(p.k for p in players), sum(p.d for p in players), sum(p.a for p in players)) if players else None
    vals = _value_set(players, team)
    unknown = UNKNOWN_REF_ZH if lg == "zh" else UNKNOWN_REF_EN
    sums = _SUM_ZH if lg == "zh" else _SUM_EN
    bad = []
    # 整条文字里前面已经点过别人 / 说过同一项 → 后面没写主语的小句不再默认是本人 / 全队
    # （「金克丝十五个头，死了两次，你死了九次」「你死了九次，三次死得很冤」；reviewer 第 8 轮）
    seen_other, seen_stats = False, set()
    seen_who = [own] if own is not None else []          # 说到过的人（everyone else but X 的 else 可能指他们）
    for sm in _SENT_RE[lg].finditer(s):
        prev = None                                            # strict：同一句里上一个小句唯一点到的人
        label = None                                           # 上一个小句只有一个名字（「至于锤石，十二个头」）：下一个小句就是在说他
        sent_partial = False                                   # 句首的时间 / 地点（「In the Baron fight, X picked up one kill」）管到句末
        summed = False                                         # 上一个小句在说合计（「锤哥和风男加起来零个人头，十八次阵亡」）
        role_seen = False
        team_label = False
        # 「除了金克丝，全队才十五个头」「Minus Jinx, we had 15 kills」：说的是去掉一个人的合计（reviewer 第 19 轮）
        except_sent = bool(_EXCEPT[lg].search(mask_names(sm.group(0), [nm for p in players for nm in p.names])))
        list_owner = None                                      # 上一个小句明确点名了谁（「Yasuo had 12 kills, 7 deaths, 7 assists」：后面只剩数的小句接着说他）
        for cm in _CLAUSE_RE[lg].finditer(sm.group(0)):
            seg = cm.group(0)
            list_prev, list_owner = list_owner, None
            a = sm.start() + cm.start()
            here0 = [m for m in ms if a <= m.start < a + len(seg)]
            seg_nonum = _strip_spans(seg, [(x.start - a, x.start - a + len(x.text)) for x in here0])   # 先去掉数本身（「三十四个头」里的「三个」不是人数）
            role_seen = role_seen or bool(_ROLE[lg].search(seg_nonum)) or except_sent   # 「我们的打野死了九次」「全队最惨的是打野，死了九次」：说的是一个人，不是全队
            a = sm.start() + cm.start()
            who = _who(seg, players, lg)
            carried = prev
            prev = who[0][0] if len(who) == 1 else (None if who else prev)
            labelled, label = label, None
            if len(who) == 1 and _LABEL[lg].fullmatch(mask_names(seg, [nm for p in players for nm in p.names])):
                label = who[0][0]
            here = [m for m in ms if a <= m.start < a + len(seg)]
            prior_other, prior_stats = seen_other, set(seen_stats)
            seen_other = seen_other or any(players[i] is not own for i, _p in who)
            seen_who += [players[i] for i, _p in who if not any(players[i] is q for q in seen_who)]
            for x in here:
                seen_stats |= _BASE_STATS.get(x.stat, {x.stat})
            masked = mask_names(seg, [nm for p in players for nm in p.names])
            sent_partial = sent_partial or bool(_CLAUSE_PARTIAL[lg].search(masked)) or bool(_LEAD_PREP[lg].match(masked))
            # 「亚索一共死了九次」「Yasuo had a total of 12 kills」：只点到一个人时，「一共 / total」说的是他自己的总数
            # 短评里的「你」也算一个人（「你一共十二个人头」）
            you_here = own is not None and bool(_YOU[lg].search(masked)) and not any(players[i] is own for i, _p in who)
            solo = len(who) + you_here == 1 and not re.search(r"和|跟|与|及|同|、|\band\b|&|\bwith\b", masked, re.I)
            # 全队那一句里明说「全队 / 一共 / 我们 / We」（「全队拿下四十个人头」「We died 99 times」）：按全队合计核对（盲测第 11 轮）
            team_label_prev, team_label = team_label, False
            if whole_team and not here0 and not who and _TEAM_WORD[lg].search(seg) and _team_subject(mask_names(seg, []), lg):
                team_label = True                                # 「As a team, we got 20 kills」：全队词单独成一个小句
            team_sum = (whole_team and team is not None and not who and not except_sent
                        and (bool(_TEAM_WORD[lg].search(seg)) or team_label_prev)
                        and not _ENEMY[lg].search(seg) and not role_seen and bool(here0)
                        and _team_subject(seg[:min(x.start for x in here0) - a], lg)
                        and not sums.search(_WE[lg].sub("", _TEAM_WORD[lg].sub("", seg))))
            if team_sum:                                        # 后面接着说「都在下路 / 全是被抓的 / all in lane」：说的是某一段
                rest = mask_names(s[a + len(seg):sm.end()], [nm for p in players for nm in p.names])
                if _CLAUSE_PARTIAL[lg].search(rest) or re.match(r"[\s，,]*(?:都|全|all\b)", rest, re.I):
                    team_sum = False
            seg_s = _NOT_SUM[lg].sub("", seg)                  # 「Other than that, …」不是差值
            if not team_sum and not team_label and sums.search(_SOLO_SUM[lg].sub("", seg_s) if solo else seg_s):
                summed = True
                continue                                       # 合计、差值、说的是对面：不核对
            if summed and not who:
                continue                                       # 接着上一个小句的合计说，没换人
            summed = False
            if not here:
                continue
            partial = sent_partial
            refs = _refs(seg, masked, players)
            spans = [(x.start - a, x.start - a + len(x.text)) for x in here]
            yous = [y.start() for y in _YOU[lg].finditer(masked)]
            for m in here:
                rel = m.start - a
                last = max([pos for _i, pos in who if pos < rel], default=0)
                gap_txt = _BEI_TOOK.sub("", masked[last:rel])           # 「亚索被对面拿了八个头」的「对面」不算外号 / 位置词
                vague = bool(unknown.search(gap_txt)) or (not who and bool(unknown.search(masked[:rel])))
                stat = m.stat
                sure = False                                   # 明确点名：线上拦
                if m.flip:
                    # 「被 X 拿了三个头」：X 是我们的人 → X 的击杀；X 是对面（没点到我们的人）→ 这个人死了三次
                    b0 = seg.rfind("被", 0, rel)
                    enemy = b0 < 0 and re.search(r"对面|敌方|对方", seg[:rel])
                    killer = [] if enemy else [i for i, pos in sorted(who, key=lambda x: x[1]) if b0 < pos < rel]
                    if killer:
                        kpos = [pos for i, pos in who if i == killer[0]][0]
                        kend = kpos
                        while kend < len(masked) and masked[kend] == "＿":
                            kend += 1
                        # 「亚索被金克丝拿了两个头」是局部的数（队友抢了几个）→ 只记录；「墨菲特五个头都是你喂的」照常
                        named = b0 < 0 and not partial and _tight(masked, kend, rel, spans, lg)
                        if not _ok(m, stat, [players[killer[0]]], None) and (loose or named):
                            bad.append((m.text, stat, m.value, players[killer[0]].get(stat)))
                        continue
                    stat = "d"
                # 只认数前面点到的人（「十三个助攻全送给了亚索」：亚索在后面，是收礼的人，归不准 → 对全队）
                before = [i for i, pos in who if pos < rel]
                after = len(who) > len(before)
                others = [i for i in before if own is None or players[i] is not own]
                ref = None                                     # (下标, 名字 / 「你」结束的位置)
                listed = False
                if own is not None:
                    own_refs = [b0 for i, b0, _e in refs if b0 < rel and players[i] is own]
                    you_last = max([y for y in yous if y < rel] + own_refs, default=-1)     # 「你」或本人的名字
                    name_last = max([b0 for i, b0, _e in refs if b0 < rel and players[i] is not own], default=-1)
                    if len(others) == 1 and not vague and name_last > you_last:
                        cands = [players[others[0]]]
                        ref = (others[0], name_last)
                    elif not others and not vague and not (after and any(players[i] is not own for i, _p in who)):
                        cands = [own]
                        own_at = max([pos for i, pos in who if pos < rel and players[i] is own] + [you_last])
                        ref = (players.index(own), own_at if own_at >= 0 else None)
                    elif others and you_last > name_last and not vague:
                        cands = [own]                          # 「T1小明 went 2/0/6 and you went 8/9/3」：后面那个是「你」
                        ref = (players.index(own), you_last)
                    else:
                        cands = players
                elif len(before) == 1 and not vague and not after:
                    cands = [players[before[0]]]
                    ref = (before[0], [pos for i, pos in who if i == before[0]][0])
                elif team_sum:
                    cands = [team]
                    ref = (-1, None)
                elif not who and list_prev is not None and _LISTY.fullmatch(_strip_spans(masked, spans)):
                    cands = [players[list_prev]]
                    ref = (list_prev, None)
                    listed = True
                elif not who and labelled is not None and not unknown.search(masked[:rel]):
                    cands = [players[labelled]]
                    ref = (labelled, None)
                elif whole_team and not who and not vague and team is not None and not prior_other and not role_seen:
                    cands = [team]
                    ref = (-1, None)
                elif strict and not who and carried is not None and not unknown.search(masked[:rel]):
                    cands = [players[carried]]
                else:
                    cands = players
                if ref is not None and not partial:
                    i, pos = ref
                    if pos is None:                            # 短评没写主语（「死了九次，太惨」）：整句说的就是本人
                        fresh = not (_BASE_STATS.get(stat, {stat}) & prior_stats) and not prior_other
                        if team_sum or listed:
                            sure = True                        # 「全队 / We + 数」；列举里接着说同一个人
                        else:
                            sure = (fresh or labelled is not None and cands == [players[labelled]]) and _tight(masked, 0, rel, spans, lg)
                    else:
                        end = pos
                        if masked[pos:pos + 1] == "＿":
                            while end < len(masked) and masked[end] == "＿":
                                end += 1
                        else:
                            end = pos + len(_YOU[lg].match(masked, pos).group(0)) if _YOU[lg].match(masked, pos) else pos + 1
                        sure = _tight(masked, end, rel, spans, lg) and not _helped(masked[:pos], lg, _rest_fits(m, stat, players[i] if i >= 0 else None, team, seen_who))
                if not sure and not partial and not m.flip:
                    near = _nearest(refs, yous, masked, rel, own, players, lg)
                    if near is not None:
                        i, st0, en0 = near
                        gap = _DE_OK.sub("", masked[en0:rel])
                        after_de = masked[rel + len(m.text):rel + len(m.text) + 1] == "的"
                        # 「Thresh's fifteen assists with six deaths」：所有格只管紧跟着的那个数，后面的数不是他的
                        poss = re.match(r"\s*(?:'s|’s|的)\s*", masked[en0:])
                        owned = poss and any(x0 == en0 + poss.end() and x0 != rel for x0, _x1 in spans)
                        if (not _helped(masked[:st0], lg, _rest_fits(m, stat, players[i], team, seen_who)) and not unknown.search(gap) and not after_de and not owned
                                and _tight(masked, en0, rel, spans, lg)):
                            cands, sure = [players[i]], True
                if sure and (re.match(r"的(?!数据|战绩)", masked[rel + len(m.text):rel + len(m.text) + 3])
                             or _TAIL_PARTIAL[lg].match(masked[rel + len(m.text):])):
                    sure = False                               # 「12 杀的劫」：数在形容后面那个人
                if sure and len(cands) == 1 and cands[0] is not team:
                    list_owner = players.index(cands[0])
                tm = team if len(cands) > 1 else None
                if _ok(m, stat, cands, tm):
                    continue
                want = cands[0].get(stat) if len(cands) == 1 else None
                if sure or loose:
                    bad.append((m.text, stat, m.value, want))
                elif invented:
                    got = m.value if isinstance(m.value, tuple) else (m.value,)
                    if any(v not in vals for v in got):
                        bad.append((m.text, stat, m.value, None))
    return bad
