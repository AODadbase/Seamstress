"""AI 文案里的数字核对（AI 语音 `ai_voice.clean`、AI 短评 `ai_comments.check` 共用）。

提示词只许念击杀 / 死亡 / 助攻这三个数，但模型会写错（「八次白给」而这人只死了 3 次）。这里从台词里抽出
「数 + 统计类」的提法，逐个和这局的数据对：

- 归属：一个小句（逗号分开的）里只提到一个人（名字 / 英雄）→ 对这个人；小句里没人、整句里只提到一个人 → 对整句那个人；
  否则（没人或者好几个人）→ 只要全队任何一个人（或者全队合计）这一项是这个数就算对。
- 只抽带统计词的数：「八次白给」「死了十次」「十五个助攻」「零杀」「3/7/2」「ten deaths」「died 8 times」「zero assists」。
  「一整局」「一口锅」「两个人」这类不带统计词的数不管（提示词另有规矩，这里只防念错）。
- 模糊的说法（「十几个头」「两三次」「好几次」「a few deaths」）不核对，记成 fuzzy。
- 「双杀 / 三杀 / 四杀 / 五杀」是连杀的名字不是击杀数，不核对（数据里没有连杀）。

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
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30}
_EN_TENS = {"twenty": 20, "thirty": 30}
_EN_TIMES = {"once": 1, "twice": 2, "thrice": 3}


def en_int(s: str) -> int | None:
    s = re.sub(r"\s+", " ", str(s or "").strip().lower())
    if s.isdigit():
        return int(s)
    if s in _EN_N:
        return _EN_N[s]
    m = re.fullmatch(r"(twenty|thirty)[- ](one|two|three|four|five|six|seven|eight|nine)", s)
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


_NZ = r"(\d{1,3}|[零〇一二两三四五六七八九十百]{1,5})"
_FUZZY_ZH = re.compile(r"(十几|几十|好几|两三|三四|四五|五六|六七|七八|八九|一两|几)$")
_D_WORD = r"(?:死亡|阵亡|白给|送温暖|倒地|黑屏|灰屏|死)"
_KDA_RE = re.compile(r"(?<![\d.:])(\d{1,2})\s*[/／]\s*(\d{1,2})\s*[/／]\s*(\d{1,2})(?![\d/／])")
_ZH_RULES = (
    # 先长后短；每条 (正则, 统计类)。数字在第 1 组。「送了三个头」是死亡，排在「三个头」前面
    (re.compile(r"(?:送了|送出|送)\s*" + _NZ + r"\s*(?:个)\s*(?:人头|头)"), "d"),
    (re.compile(_NZ + r"\s*(?:个|次)?\s*助攻"), "a"),
    (re.compile(r"助攻\s*(?:拿了|有|才|就|只有)?\s*" + _NZ + r"\s*(?:个|次)"), "a"),
    (re.compile(_NZ + r"\s*(?:个)?\s*(?:人头|头)(?!发|像|脑|疼|顶|号|条|一回)"), "k"),
    (re.compile(r"(?:拿了|收了|杀了|砍了|抢了|捡了)\s*" + _NZ + r"\s*(?:个)\s*(?:人头|头)?"), "k"),
    (re.compile(_NZ + r"\s*(?:次)?\s*击杀"), "k"),
    (re.compile(_NZ + r"\s*杀(?![人手意气死掉])"), "k"),
    (re.compile(_NZ + r"\s*(?:次|回)\s*" + _D_WORD), "d"),
    (re.compile(_NZ + r"\s*" + r"(?:死亡|阵亡|死)(?![了亡去活心磕守])"), "d"),
    (re.compile(r"(?:死了|倒了|阵亡了|白给了|跪了|躺了|倒|死|白给|阵亡)\s*" + _NZ + r"\s*(?:次|回)"), "d"),
)
_ZH_ZERO = (
    (re.compile(r"(?:一次|一回)(?:都|也)?(?:没|没有)(?:死|送|倒|阵亡|白给)"), "d"),
    (re.compile(r"(?:没死过|没倒过|不死之身)"), "d"),
    (re.compile(r"一个(?:人)?头(?:都|也)(?:没|没有)(?:拿|有|捞|摸|收|抢)"), "k"),
    (re.compile(r"一个助攻(?:都|也)(?:没|没有)(?:拿|有|捞|摸)?"), "a"),
)
_MULTI_ZH = {"二", "两", "三", "四", "五"}          # 三杀 / 四杀 / 五杀：连杀名（「两杀」也当口语连杀）

_NE = (r"(\d{1,3}|zero|no|none|a single|single|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
       r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|(?:twenty|thirty)(?:[- ](?:one|two|three|four|five|six|seven|"
       r"eight|nine))?)")
_EN_RULES = (
    (re.compile(r"\b" + _NE + r"[\s-]+(?:more\s+)?(kills?|deaths?|assists?|takedowns?)\b", re.I), None),
    (re.compile(r"\b(?:died|dying|dies|fed|fell|went\s+down|got\s+(?:killed|deleted|caught))\s+" + _NE + r"\s+times\b", re.I), "d"),
    (re.compile(r"\b(?:died|dying|dies|fell|went\s+down)\s+(once|twice|thrice)\b", re.I), "d"),
    (re.compile(r"\b(?:killed|kills?|deleted)\s+" + _NE + r"\s+(?:people|players|enemies|champions|times)\b", re.I), "k"),
)
_EN_ZERO = (
    (re.compile(r"\b(?:never\s+died|didn'?t\s+die(?:\s+once)?|deathless|zero[\s-]death|not\s+a\s+single\s+death|unkilled)\b", re.I), "d"),
)
_FUZZY_EN = re.compile(r"\b(a\s+few|few|several|some|a\s+couple(?:\s+of)?|dozens?\s+of|a\s+lot\s+of|lots\s+of|many|tons?\s+of|"
                       r"double|triple|quadra|penta)\s*$", re.I)
_STAT_EN = {"kill": "k", "kills": "k", "takedown": "k", "takedowns": "k", "death": "d", "deaths": "d", "assist": "a", "assists": "a"}


def extract(text: str, lang: str) -> list:
    """台词 → [Mention]（按出现顺序，不重叠：先认出来的那段占位）。"""
    s = str(text or "")
    taken: list = []
    out: list = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    def add(stat, value, m, a=None, b=None):
        a = m.start() if a is None else a
        b = m.end() if b is None else b
        if not free(a, b):
            return
        taken.append((a, b))
        out.append(Mention(stat, value, s[a:b], a))

    for m in _KDA_RE.finditer(s):
        add("kda", (int(m.group(1)), int(m.group(2)), int(m.group(3))), m)
    if lang == "zh":
        for rx, stat in _ZH_ZERO:
            for m in rx.finditer(s):
                add(stat, 0, m)
        for rx, stat in _ZH_RULES:
            for m in rx.finditer(s):
                raw = m.group(1)
                before = s[max(0, m.start(1) - 2):m.start(1)]
                if _FUZZY_ZH.search(before + raw) or raw.endswith("几") or raw.startswith("几"):
                    taken.append((m.start(), m.end()))         # 模糊的数：占位，不核对
                    continue
                if stat == "k" and rx.pattern.startswith(_NZ + r"\s*杀") and raw in _MULTI_ZH:
                    taken.append((m.start(), m.end()))         # 三杀 / 五杀：连杀名
                    continue
                if raw in ("一",) and stat == "k" and "杀" in m.group(0) and "击杀" not in m.group(0):
                    taken.append((m.start(), m.end()))         # 「一杀」多半是「一杀一个」之类的说法
                    continue
                if raw == "一" and s[m.end():m.end() + 1] in ("都", "也", "没", "不"):
                    taken.append((m.start(), m.end()))         # 「助攻一个没落下」「一个头都不给」：否定的说法，不是数
                    continue
                v = zh_int(raw)
                if v is None:
                    continue
                if stat == "k" and "被" in s[max(0, m.start() - 6):m.start()]:
                    stat_here = "d"                            # 「被对面拿了三个头」：是他死了三次
                else:
                    stat_here = stat
                add(stat_here, v, m)
    else:
        for rx, stat in _EN_ZERO:
            for m in rx.finditer(s):
                add(stat, 0, m)
        for rx, stat in _EN_RULES:
            for m in rx.finditer(s):
                if _FUZZY_EN.search(s[max(0, m.start() - 14):m.start()]):
                    taken.append((m.start(), m.end()))
                    continue
                raw = m.group(1)
                v = _EN_TIMES.get(raw.lower()) if raw.lower() in _EN_TIMES else en_int(raw)
                if v is None:
                    continue
                st = stat or _STAT_EN.get(m.group(2).lower())
                if st is None:
                    continue
                add(st, v, m)
    out.sort(key=lambda x: x.start)
    return out


# ---------------------------------------------------------------- 核对
_SENT_RE = {"zh": re.compile(r"[^。！？!?；;…]+[。！？!?；;…]*"),
            "en": re.compile(r"(?:[^.!?;…]|\.(?=\d))+[.!?;…]*")}
_CLAUSE_RE = re.compile(r"[^，,、：:—]+[，,、：:—]*")


@dataclass
class Player:
    names: tuple         # 名字 / 英雄 / 外号（念出来的样子）
    k: int
    d: int
    a: int

    def get(self, stat: str):
        return (self.k, self.d, self.a) if stat == "kda" else getattr(self, stat)


def player(names, k, d, a) -> Player:
    ns = tuple(sorted({str(x).strip() for x in names if str(x or "").strip() and len(str(x).strip()) >= 1}, key=len, reverse=True))
    return Player(ns, int(k or 0), int(d or 0), int(a or 0))


def mask_names(text: str, names) -> str:
    """把名字 / 英雄名换成等长的占位符再抽数字（名字里的数：Uzi777、2B、T1 Faker）。长度不变，位置照旧对得上。"""
    s = str(text or "")
    for nm in sorted({str(n) for n in names if str(n or "").strip()}, key=len, reverse=True):
        s = re.sub(re.escape(nm), lambda m: "＿" * len(m.group(0)), s, flags=re.I)
    return s


def _who(seg: str, players: list, lang: str) -> list:
    low = seg.lower()
    hit = []
    for i, p in enumerate(players):
        for nm in p.names:
            n = nm.lower()
            if lang != "zh" and len(n) < 2:
                continue
            if (re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low) if lang != "zh" and n.isascii() else n in low):
                hit.append(i)
                break
    return hit


def _ok(m: Mention, cands: list, team: Player | None) -> bool:
    if any(p.get(m.stat) == m.value for p in cands):
        return True
    return team is not None and m.stat != "kda" and team.get(m.stat) == m.value


def check(text: str, lang: str, players: list, own: Player | None = None) -> list:
    """→ 对不上的 [(提法原文, 统计类, 念的数, 应该是什么)]；空 = 都对得上（或者没提数字）。
    own：这段话只讲这一个人（AI 短评每人一句）→ 每个数都只对他；全队那一句不传 own，按全队任一人 / 全队合计对。"""
    lg = "zh" if str(lang).startswith("zh") else "en"
    s = str(text or "")
    players = [p for p in players if isinstance(p, Player)]
    ms = extract(mask_names(s, [nm for p in players + ([own] if own else []) for nm in p.names]), lg)
    if not ms:
        return []
    team = Player((), sum(p.k for p in players), sum(p.d for p in players), sum(p.a for p in players)) if players else None
    bad = []
    if own is not None:
        for m in ms:
            if own.get(m.stat) != m.value:
                bad.append((m.text, m.stat, m.value, own.get(m.stat)))
        return bad
    for sm in _SENT_RE[lg].finditer(s):
        sent_who = _who(sm.group(0), players, lg)
        for cm in _CLAUSE_RE.finditer(sm.group(0)):
            a = sm.start() + cm.start()
            b = a + len(cm.group(0))
            here = [m for m in ms if a <= m.start < b]
            if not here:
                continue
            who = _who(cm.group(0), players, lg)
            if len(who) == 1:
                cands, tm = [players[who[0]]], None
            elif not who and len(sent_who) == 1:
                cands, tm = [players[sent_who[0]]], None
            else:
                cands, tm = players, team
            for m in here:
                if not _ok(m, cands, tm):
                    want = cands[0].get(m.stat) if len(cands) == 1 else None
                    bad.append((m.text, m.stat, m.value, want))
    return bad
