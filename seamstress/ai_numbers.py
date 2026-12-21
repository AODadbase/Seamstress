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
_SKIP_BEFORE_ZH = re.compile(r"(多|少|差|还差|比他|比她|快|近|将近|接近|小|约|大约|大概|差不多|没|没拿|没有|不到|超过|不止|第|前|后|又|再|每|番|参与了?|协助了?|参团|(?:又|再)(?:拿了|收了|杀了|抢了|捡了|送了|死了|倒了|喂了))\s*$")
# 数后面紧跟这些 → 约数（「二十多个头」「十来次」「八次左右」）
_SKIP_AFTER_ZH = re.compile(r"^(多|来|余|出头|左右|上下|开外)")
# 「死一次」不带「了」：假设 / 每次（「亚索死一次，对面笑一次」「再死一次就…」），不是战绩
_HYPO_ZH = re.compile(r"^(?:死|倒|白给|阵亡|送)\s*一\s*(?:次|回)")
# 整段后面紧跟这些 → 上限 / 下限（「二十杀都不到」「十个头以上」）
_SKIP_TAIL_ZH = re.compile(r"^(都不到|还不到|不到|没到|以上|以下|开外|朝上|往上|不止|还多|还少|还差|多一|少一|又|[一二三四五六七八九十]活|一生)")
# 小句里有这些词 → 说的是合计 / 差值，不核对这个小句的数
_SUM_ZH = re.compile(r"一共|加起来|加一起|合计|总共|全队|全员|全体|队友|(?:两|三|四|五|俩)(?:个)?人(?!头)|我们|咱们|比.{1,8}多|比.{1,8}少|差距")
_D_WORD = r"(?:死亡|阵亡|白给|送温暖|倒地|黑屏|灰屏|死)"
_KDA_RE = re.compile(r"(?<![\d.:])(\d{1,2})\s*[/／]\s*(\d{1,2})\s*[/／]\s*(\d{1,2})(?![\d/／])")
_ZH_RULES = (
    # 先长后短；每条 (正则, 统计类)。数字在第 1 组。「送了三个头」是死亡，排在「三个头」前面
    (re.compile(r"(?:送了|送掉了?|送出去了?|送出|送给对面|送对面|喂了|喂掉了?|喂给对面|给对面贡献了?|贡献了|送)\s*" + _NZ + r"\s*(?:个)\s*(?:人头|头)"), "d"),
    (re.compile(_NZ + r"\s*(?:个|次)?\s*助攻"), "a"),
    (re.compile(r"助攻\s*(?:拿了|有|才|就|只有)?\s*" + _NZ + r"\s*(?:个|次)"), "a"),
    (re.compile(_NZ + r"\s*(?:个)\s*(?:人头|头)(?!发|像|脑|疼|顶|号|条|一回)"), "k"),
    (re.compile(_NZ + r"\s*人头"), "k"),
    # 不带「个」的「N头」：成语太多（一头扎进、三头六臂、两头跑），只认 4 以上、后面不接成语字
    (re.compile(r"(\d{1,3}|[四五六七八九十百][零〇一二两三四五六七八九十百]{0,4})\s*头(?![扎雾六撞栽钻热脑发像疼顶号条一])"), "k"),
    (re.compile(r"(?:拿了|收了|杀了|砍了|抢了|捡了)\s*" + _NZ + r"\s*(?:个)\s*(?:人头|头|(?=[，,。！？!?；;…]|$))"), "k"),
    (re.compile(_NZ + r"\s*(?:次)?\s*击杀"), "k"),
    (re.compile(_NZ + r"\s*杀(?![人手意气死掉])"), "k"),
    (re.compile(_NZ + r"\s*(?:次|回)\s*" + _D_WORD), "d"),
    (re.compile(_NZ + r"\s*" + r"(?:死亡|阵亡|死)(?![了亡去活心磕守一])"), "d"),
    (re.compile(r"(?:死了|倒了|阵亡了|白给了|跪了|躺了|倒下|倒|死|白给|阵亡)\s*" + _NZ + r"\s*(?:次|回)"), "d"),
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
_FED_TAIL = re.compile(r"^[^，,。！？；;]{0,5}?(?:送的|送给|送掉|喂的|喂给|白送)")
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
    (re.compile(r"\b(?:died|dying|dies|fell|went\s+down|got\s+(?:killed|deleted|caught))\s+(?:only\s+|just\s+)?" + _NE + r"\s+times\b", re.I), "d"),
    (re.compile(r"\b(?:died|dying|dies|fell|went\s+down)\s+(?:only\s+|just\s+)?(once|twice|thrice)\b", re.I), "d"),
)
# "went 0 and 13" / "went 3-6"：击杀和死亡（玩家都这么说 K-D）
_EN_KD = re.compile(r"\bwent\s+" + _NE + r"\s*(?:and|-|–)\s*" + _NE + r"\b(?!\s*(?:/|-|and)\s*\d)", re.I)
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
_SKIP_AFTER_EN = re.compile(r"^\s*(?:more|fewer|less|extra|short|ahead|behind|away|up|down|shy|than|plus|again|every|each|per|"
                            r"as|in\s+a\s+row|a\s+(?:game|fight|minute)|\+)(?![A-Za-z])", re.I)
_SUM_EN = re.compile(r"\b(combined|between\s+them|together|in\s+total|total|altogether|whole\s+team|team(?:'s)?|squad|"
                     r"all\s+five|all\s+four|all\s+three|both|from\s+(?:two|three|four|five)\s+(?:people|players)|"
                     r"the\s+(?:two|three|four|five)\s+of\s+them|enemy|they|their|we|our|us|lead|gap|deficit|more\s+than|than|"
                     r"involved\s+in|assisted\s+on|assisted|set\s+up|hand\s+in|part\s+in|in\s+on|helped|helping|teammates|team\s*mates)\b", re.I)
_STAT_EN = {"kill": "k", "kills": "k", "death": "d", "deaths": "d", "assist": "a", "assists": "a"}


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
        add("kda", (int(m.group(1)), int(m.group(2)), int(m.group(3))), m)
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
                        or _SKIP_BEFORE_ZH.search(s[max(0, m.start() - 4):m.start()])
                        or (stat == "d" and _HYPO_ZH.match(m.group(0)))
                        or (raw == "一" and s[m.end():m.end() + 1] in ("都", "也", "没", "不")))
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
        for m in _EN_KD.finditer(s):
            k, d = en_int(re.sub(r"\s+", " ", m.group(1).lower())), en_int(re.sub(r"\s+", " ", m.group(2).lower()))
            if k is not None and d is not None:
                add("kd", (k, d), m)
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
_CLAUSE_RE = {"zh": re.compile(r"[^，,、：:—]+[，,、：:—]*"),
              "en": re.compile(r"(?:[^,:—]|,(?=\d))+[,:—]*")}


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
            m = re.search(r"(?<![A-Za-z0-9])" + re.escape(nm) + r"(?![A-Za-z0-9])", seg)
        else:
            m = re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", low)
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


def check(text: str, lang: str, players: list, own: Player | None = None, strict: bool = False) -> list:
    """→ 对不上的 [(提法原文, 统计类, 念的数, 应该是什么)]；空 = 都对得上（或者没提数字）。
    players = 这局我们这一队（AI 语音按小句归属，归不准就对全队任一人 / 全队合计）。
    own = 这句只讲这一个人（AI 短评每人一句）：小句里点到别的队友（只点到一个、没有外号位置词）→ 对那个队友，否则对 own。
    strict = 评测用的严格归属（线上不用）：小句里没点到人，就沿用同一句里上一个小句唯一点到的那个人（「亚索，八次白给」）。
    线上宁可漏拦不误杀；评测用 strict 再量一遍，把「名字，数」这类线上放过的错记成 flag（numbers_strict）。"""
    lg = "zh" if str(lang).startswith("zh") else "en"
    s = str(text or "")
    players = [p for p in players if isinstance(p, Player)]
    if own is not None and not any(p is own for p in players):
        players = players + [own]
    ms = extract(mask_names(s, [nm for p in players for nm in p.names]), lg)
    if not ms:
        return []
    team = Player((), sum(p.k for p in players), sum(p.d for p in players), sum(p.a for p in players)) if players else None
    unknown = UNKNOWN_REF_ZH if lg == "zh" else UNKNOWN_REF_EN
    sums = _SUM_ZH if lg == "zh" else _SUM_EN
    bad = []
    for sm in _SENT_RE[lg].finditer(s):
        prev = None                                            # strict：同一句里上一个小句唯一点到的人
        summed = False                                         # 上一个小句在说合计（「锤哥和风男加起来零个人头，十八次阵亡」）
        for cm in _CLAUSE_RE[lg].finditer(sm.group(0)):
            seg = cm.group(0)
            a = sm.start() + cm.start()
            who = _who(seg, players, lg)
            carried = prev
            prev = who[0][0] if len(who) == 1 else (None if who else prev)
            here = [m for m in ms if a <= m.start < a + len(seg)]
            if sums.search(seg):
                summed = True
                continue                                       # 合计、差值、说的是对面：不核对
            if summed and not who:
                continue                                       # 接着上一个小句的合计说，没换人
            summed = False
            if not here:
                continue
            masked = mask_names(seg, [nm for p in players for nm in p.names])
            for m in here:
                # 点到的人和数之间夹着外号 / 位置词（「金克丝旁边的锤哥十五杀」）→ 归不准；在数后面的（「on support」）不算
                rel0 = m.start - a
                last = max([pos for _i, pos in who if pos < rel0], default=0)
                vague = bool(unknown.search(masked[last:rel0])) or (not who and bool(unknown.search(masked[:rel0])))
                stat = m.stat
                if m.flip:
                    # 「被 X 拿了三个头」：X 是我们的人 → X 的击杀；X 是对面（没点到我们的人）→ 这个人死了三次
                    rel = m.start - a
                    b0 = seg.rfind("被", 0, rel)
                    # 「对面拿了亚索七个头」：没有「被」、前面是对面 → 点到的是挨打的人，不是拿头的人
                    enemy = b0 < 0 and re.search(r"对面|敌方|对方", seg[:rel])
                    killer = [] if enemy else [i for i, pos in sorted(who, key=lambda x: x[1]) if b0 < pos < rel]
                    if killer:
                        cands, tm = [players[killer[0]]], None
                        if not _ok(m, stat, cands, tm):
                            bad.append((m.text, stat, m.value, cands[0].get(stat)))
                        continue
                    stat = "d"
                # 只认数前面点到的人（「十三个助攻全送给了亚索」：亚索在后面，是收礼的人，归不准 → 对全队）
                rel = m.start - a
                before = [i for i, pos in who if pos < rel]
                after = len(who) > len(before)
                others = [i for i in before if own is None or players[i] is not own]
                if own is not None:
                    if len(others) == 1 and not vague:
                        cands = [players[others[0]]]
                    elif not others and not vague and not (after and any(players[i] is not own for i, _p in who)):
                        cands = [own]
                    else:
                        cands = players
                elif len(before) == 1 and not vague and not after:
                    cands = [players[before[0]]]
                elif strict and not who and carried is not None and not unknown.search(masked[:rel]):
                    cands = [players[carried]]
                else:
                    cands = players
                tm = team if len(cands) > 1 else None
                if not _ok(m, stat, cands, tm):
                    bad.append((m.text, stat, m.value, cands[0].get(stat) if len(cands) == 1 else None))
    return bad
