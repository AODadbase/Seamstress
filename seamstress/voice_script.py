"""赛后语音播报的台词（2.1.2 R212）。

一局结束后，机器人在你所在的 Discord 语音频道里念 10–20 秒：
- 赢了：夸 MVP（他那句短评）→ 点名我们这一队最后一名（毒舌称号 + 他那句短评）；
- 输了：点名最后一名 → 心疼被拖下水的最强者（他那句短评）；
- 输了而且全队都打得差（`rep.team_comment` 有那一句）：全队那一句 → 再点名最后一名。

**句子不在代码里，也不另写一套**：每个人说的那句就是整卡 / App / Discord 文字里他那一行的短评（`rep.comments`），称号就是
本局播报称号（`postgame.title_plain`），全队一句话就是结果旁边那一句（`rep.team_comment`）。这里只加一小组串场词
（`voice_lines.json`：开场、"全场最佳，某某。"、"反观某某。"、"本局称号：……"、"最可惜的是某某。"、收尾）。
串场词按模式过滤（斗魂不写人数；大乱斗 / 斗魂没有峡谷词），同一局永远是同一份台词（种子 = 对局 id），
最近几局用过的串场词先避开（和短评共用 `commentary.History`）。不念评分、名次数字，也不解释评分口径。

时长：按字数估（中文约 4.5 字 / 秒，英文约 2.7 词 / 秒，标点有停顿），目标 10–20 秒；超了先去收尾、再去称号，
不够再补收尾、MVP 的称号、倒数第二名。实际合成后的时长由 `tts.py` 量出来，超过 20 秒会带着更紧的预算重排一次。

名字：取战报里的显示名，去掉 #tag、emoji 和念不出来的符号；剩下的读不成（太短 / 太长 / 全是数字）→ 念英雄名。
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import unicodedata

from . import commentary as C

log = logging.getLogger(__name__)

LINES_FILE = "voice_lines.json"
SLOTS = ("open", "mvp", "roast", "weak", "title", "dragged", "team", "close", "also")
# 垫底但打得不差：只用不骂人的串场词（weak），不念毒舌称号（R212 fix S3）
MILD_TRIGGERS = frozenset({"", "decent_but_last", "solid", "mediocre"})
MIN_S, MAX_S = 10.0, 20.0              # 目标时长（秒）
TARGET_S = 17.0                        # 选可选段落时按这个估计值收（给实际合成留余量）
ZH_CPS = 4.5                           # 中文：字 / 秒
EN_WPS = 2.7                           # 英文：词 / 秒
ZH_LATIN_WORD_S = 0.42                 # 中文台词里夹的英文名 / 数字：每个词约这么久
PAUSE_S = {"。": 0.32, "！": 0.32, "？": 0.32, ".": 0.3, "!": 0.3, "?": 0.3,
           "，": 0.16, "、": 0.12, "：": 0.18, ",": 0.14, ":": 0.16, ";": 0.16, "；": 0.16}
HIST = "voice|"                        # 短评历史文件里的键前缀：voice|open、voice|mvp …
NAME_MAX = {"zh": 10, "en": 18}        # 念名字的上限（字符）；更长的念英雄名
# 台词里不许出现的词（评分口径不对外）：测试也用这张表扫
# 第一次真跑（12-29）：「标准主炮数据」「every scoreboard」这类不是评分口径也被拦了。标准只拦评分意思的（标准分 / 标准线 / 基准），
# 英文 scoreboard（公开的战绩栏）放行。
NO_SCORE_ZH = ("评分", "分数", "打分", "得分", "权重", "维度", "八维", "口径", "标准分", "标准线", "基准", "百分")
_NO_SCORE_EN_RE = re.compile(r"\b((?!score(?:board|card|line)s?\b)scor\w*|rating\w*|rated|weight\w*|percentile\w*|points?|dimension\w*)\b", re.I)
# 「dead weight」「pulled his weight」「carrying more weight」「at some point」「past the point」是成语，不是权重 / 分数（reviewer 12-29）；scoreline 是公开的战绩
_SCORE_IDIOM_EN = re.compile(r"\bdead\s+weight\b|\bpull(?:s|ed|ing)?\s+(?:his|her|their|your|its|my|our)\s+weight\b"
                             r"|\bcarr(?:y|ies|ied|ying)\s+(?:\w+\s+){0,2}weight\b"
                             r"|\b(?:at|to|past|beyond|on|from)\s+(?:the|some|that|this|which)\s+point\b|\bthe\s+point\s+(?:is|was|being)\b", re.I)


class _NoScoreEn:
    pattern = _NO_SCORE_EN_RE.pattern

    def search(self, text):
        return _NO_SCORE_EN_RE.search(_SCORE_IDIOM_EN.sub(" ", text or ""))

    def findall(self, text):
        return _NO_SCORE_EN_RE.findall(_SCORE_IDIOM_EN.sub(" ", text or ""))


NO_SCORE_EN = _NoScoreEn()
SR_WORDS_ZH_EXTRA = ("峡谷",)
SR_WORDS_EN_EXTRA = re.compile(r"\bRift\b")
# 斗魂不写人数（小队几个人按数据）。数字后面跟的是击杀 / 死亡 / 次数（"died five times"、"五个人头"）不算人数
ARENA_COUNT_ZH = re.compile(r"[两二三四五]个人(?!头)|五人|四人|三人|双人|你们俩|我们俩")
ARENA_COUNT_EN = re.compile(r"\b(two|three|four|five|duo|both of)\b"
                            r"(?!\s+(kills?|deaths?|assists?|times|grey|respawns?|rounds?|augments?)\b)", re.I)


def _lang(lang) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


# ---------------------------------------------------------------- 串场词
def valid_line(o) -> str:
    if not isinstance(o, dict):
        return "not an object"
    for k in ("id", "slot", "result", "mode", "zh", "en"):
        if not isinstance(o.get(k), str) or not o[k].strip():
            return f"missing {k}"
    if o["slot"] not in SLOTS or o["result"] not in ("win", "loss", "any") \
            or o["mode"] not in ("any", "sr", "aram", "arena", "not_arena"):
        return "bad slot / result / mode"
    for lg in ("zh", "en"):
        phs = set(re.findall(r"\{(\w*)\}", o[lg]))
        if not phs <= {"who", "title", "line", "place"}:
            return "unknown placeholder"
    return ""


def lines_path() -> str:
    from . import config
    return os.path.join(config.resource_dir(), "seamstress", LINES_FILE)


_cache: dict = {}


def load_lines(path: str | None = None) -> list:
    path = path or lines_path()
    if path in _cache:
        return _cache[path]
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        seen = set()
        for o in raw if isinstance(raw, list) else []:
            if valid_line(o) or o["id"] in seen:
                log.warning("语音串场词 %s 不合规格，跳过", (o or {}).get("id") if isinstance(o, dict) else o)
                continue
            seen.add(o["id"])
            out.append(o)
    except (OSError, ValueError):
        log.warning("语音串场词文件读不了：%s", path, exc_info=True)
    _cache[path] = out
    return out


def mode_ok(line: dict, profile: str) -> bool:
    """这句串场词能不能在这个模式里念（sr / aram / arena）。any 的句子带了峡谷词 → 只在峡谷念；斗魂不念写死人数的句子。"""
    m = line["mode"]
    if m == "not_arena":
        ok = profile != "arena"
    else:
        ok = m in ("any", profile)
    if not ok:
        return False
    if profile != "sr" and (C.sr_worded(line["zh"], line["en"]) or any(w in line["zh"] for w in SR_WORDS_ZH_EXTRA)
                            or SR_WORDS_EN_EXTRA.search(line["en"])):
        return False
    if profile == "arena" and (ARENA_COUNT_ZH.search(line["zh"]) or ARENA_COUNT_EN.search(line["en"])):
        return False
    return True


# ---------------------------------------------------------------- 名字
_TAG_RE = re.compile(r"#.*$")


def _readable(ch: str, lg: str) -> bool:
    """这个字母 / 数字，这门语言的系统声音念得出来吗：英文声音只念拉丁字母和 0–9；中文声音再加汉字。
    韩文、假名、阿拉伯文、西里尔文、希腊文……都念不出来（R212 fix S2）。"""
    if "0" <= ch <= "9":
        return True
    nm = unicodedata.name(ch, "")
    if nm.startswith("LATIN"):
        return True
    return lg == "zh" and nm.startswith("CJK")


_CJK_ANY = re.compile(r"[\u4e00-\u9fff]")


def champ_spoken(champion: str, lg: str, cid: int = 0) -> str:
    """英雄名，按这门语言念得出来的形式：中文客户端的英雄名在英文台词里念不出来 → 用英雄目录里的英文代号
    （MonkeyKing → Monkey King）；没有目录 → ""。"""
    c = unicodedata.normalize("NFKC", str(champion or "")).strip()
    if lg == "zh" and not _CJK_ANY.search(c):          # 中文台词给中文英雄名（George 12-30：云端给的是 match-v5 的英文代号，
        try:                                           # 模型自己翻成中文，念出了那局没有的提莫）；中文客户端的名字原样用
            from . import ai_champs
            zh = ai_champs.zh_name(c) if c else ai_champs.zh_name("", cid)   # 有名字按名字换（造的测试数据不拿 id 猜）
            if zh:
                return zh
        except Exception:
            pass
    letters = [ch for ch in c if unicodedata.category(ch)[0] in "LN"]
    if letters and all(_readable(ch, lg) for ch in letters):
        return c
    try:
        from . import ach_hidden
        cat = ach_hidden._CFG.get("champs")
        row = None
        if cat is not None:
            row = cat.by_id.get(int(cid or 0)) or cat.by_id.get(cat.cid_of(c))
        alias = str((row or {}).get("alias") or "")
    except Exception:
        alias = ""
    if not alias:                                      # 没有客户端目录（云端）：用打包的名表
        try:
            from . import ai_champs
            a2 = ai_champs.resolve(c, cid)
            alias = (ai_champs.table().get(a2) or {}).get("en", "") if a2 else ""
        except Exception:
            alias = ""
    if alias and all(_readable(ch, lg) for ch in alias if unicodedata.category(ch)[0] in "LN"):
        return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", alias)
    return ""


def speakable(name: str, champion: str = "", lang: str = "zh") -> str:
    """显示名 → 念得出来的名字：先 NFKC（全角 / 花体数学字母 → 普通字母），去掉 #tag、emoji、符号；下划线 / 点 / 连字符当空格；
    读不成（太短 / 太长 / 全是数字 / 带着这门语言的声音念不出来的文字）就念英雄名。"""
    lg = _lang(lang)
    s = unicodedata.normalize("NFKC", str(name or ""))
    s = _TAG_RE.sub("", s).strip()
    s = C.scrub(s)
    out = []
    for ch in s:
        cat = unicodedata.category(ch)
        if cat[0] in "LN":
            out.append(ch)
        elif ch in " _-.·・" or cat[0] == "Z":
            out.append(" ")
    s = " ".join("".join(out).split())
    letters = [ch for ch in s if unicodedata.category(ch)[0] == "L"]
    if len(letters) < 2 or len(s) > NAME_MAX[lg] or s.isdigit() \
            or not all(_readable(ch, lg) for ch in s if unicodedata.category(ch)[0] in "LN"):
        return champ_spoken(champion, lg)
    return s


def who(p, lang: str) -> str:
    """"AOD 的阿狸" / "AOD on Ahri"；名字念不出来 → 只念英雄名；英雄名也念不出来 → "这位队友" / "a teammate"。"""
    lg = _lang(lang)
    champ = champ_spoken(getattr(p, "champion", ""), lg, getattr(p, "champion_id", 0) or 0)
    nm = speakable(getattr(p, "name", ""), champ, lg)
    if not champ or nm == champ:
        return nm or champ or ("这位队友" if lg == "zh" else "a teammate")
    return f"{nm}的{champ}" if lg == "zh" else f"{nm} on {champ}"


# ---------------------------------------------------------------- 时长
_CJK_RE = re.compile(r"[㐀-鿿豈-﫿]")
_WORD_RE = re.compile(r"[A-Za-z0-9']+")


def estimate(text: str, lang: str = "zh", speed: float = 1.0) -> float:
    """按字数估念这段要多少秒（speed = 实测校正系数，>1 = 这个声音念得比估计快）。"""
    text = str(text or "")
    pauses = sum(PAUSE_S.get(ch, 0.0) for ch in text)
    if _lang(lang) == "zh":
        body = len(_CJK_RE.findall(text)) / ZH_CPS + len(_WORD_RE.findall(text)) * ZH_LATIN_WORD_S
    else:
        body = len(_WORD_RE.findall(text)) / EN_WPS
    return (body + pauses) / max(0.3, float(speed or 1.0))


# ---------------------------------------------------------------- 谁被点到
def cast(rep) -> dict:
    """{"mvp": 第一名, "worst": 最后一名, "worst2": 倒数第二}（我们这一队 / 斗魂小队，挂机的不算）。
    1 人：只有 MVP；2 人（斗魂双人 / 只剩两个没挂机）：MVP + 最后一名；≥ 3 人：再加倒数第二（R212 fix S4："后 2 名可以毒舌一点"）。"""
    from . import postgame as P
    team = [p for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]
    out = {"team_n": len(team), "mvp": None, "worst": None, "worst2": None}
    if not team:
        return out
    if not (getattr(rep, "score8", None) or {}).get("no_mvp"):   # 云端素材里 MVP 对不上名单：不点 MVP（不拿第一个人顶替）
        out["mvp"] = next((p for p in team if p.mvp), team[0])
    if len(team) >= 2:
        out["worst"] = team[-1]
        if len(team) >= 3:
            out["worst2"] = team[-2]
    return out


def _comment(rep, p, lang: str) -> str:
    return str(((rep.comments or {}).get(lang) or {}).get(p.key) or "").strip()


def _band(rep, p) -> str:
    return str((((rep.comments or {}).get("meta") or {}).get(p.key) or {}).get("band") or "")


def _arena_placed_well(rep) -> bool:
    """斗魂：我们小队名次在前一半（第 1–4 名 / 8 队）→ 整队不算"打得差"。"""
    me = next((p for p in rep.players if getattr(p, "me", False)), None)
    n = int(getattr(me, "place", 0) or 0) if me else 0
    teams = len({(getattr(q, "sub", None) or q.team) for q in rep.players})
    return 0 < n <= max(1, teams // 2)


def poor(rep, p) -> bool:
    """这个人这局是不是真的打得差（才配毒舌的串场词 / 毒舌称号）：档位是 bottom、触发词不是"打得不差只是排最后"这一类，
    斗魂小队名次在前一半的不算。"""
    if p is None or _band(rep, p) != "bottom":
        return False
    trig = str((((rep.comments or {}).get("meta") or {}).get(p.key) or {}).get("trigger") or "")
    if trig in MILD_TRIGGERS:
        return False
    from . import commentary as _C
    if _C._profile(rep) == "arena" and _arena_placed_well(rep):
        return False
    return True


def _roast_title(p) -> bool:
    try:
        from . import broadcast
        return broadcast.is_roast(getattr(p, "btitle", "") or "")
    except Exception:
        return False


def _title(rep, p, lang: str) -> str:
    from . import postgame as P
    try:
        t = P.title_plain(p, lang)
    except Exception:
        return ""
    return C.scrub(t).strip("「」\"' ")


def _place_text(rep, lang: str) -> str:
    me = next((p for p in rep.players if getattr(p, "me", False)), None)
    n = int(getattr(me, "place", 0) or 0) if me else 0
    if n <= 0:
        return ""
    if lang == "zh":
        return str(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _ensure_end(s: str, lang: str) -> str:
    s = s.strip()
    if not s:
        return s
    if s[-1] in "。！？.!?…":
        return s
    return s + ("。" if lang == "zh" else ".")


# ---------------------------------------------------------------- 组台词
class _Picker:
    """按槽位挑串场词：种子 = (对局 id, 槽位, 第几次用这个槽)；一份台词里同一句不出现两次；最近几局用过的先避开。"""

    def __init__(self, rep, lang: str, profile: str, result: str, lines: list):
        self.rep, self.lang, self.profile, self.result = rep, lang, profile, result
        self.lines = lines
        self.used: set = set()
        self.n: dict = {}

    def pick(self, slot: str, **fill) -> tuple[str, str]:
        cands = [ln for ln in self.lines if ln["slot"] == slot and ln["result"] in ("any", self.result)
                 and mode_ok(ln, self.profile) and ln["id"] not in self.used]
        if not fill.get("place"):
            cands = [ln for ln in cands if "{place}" not in ln[self.lang]]
        if not cands:
            return "", ""
        cands = C.fresh(cands, C.recent_ids(self.rep.game_id, HIST + slot, self.rep))
        k = self.n.get(slot, 0)
        self.n[slot] = k + 1
        rng = random.Random(f"{self.rep.game_id}|voice|{slot}|{k}")
        ln = cands[rng.randrange(len(cands))]
        try:
            text = ln[self.lang].format(**fill)
        except (KeyError, IndexError, ValueError):
            return "", ""
        self.used.add(ln["id"])
        return text, ln["id"]


def eligible(rep) -> str:
    """这一局能不能播："" = 能；否则是原因（unrated / remake / mode / nobody）。"""
    from . import postgame as P
    if rep is None or not rep.players:
        return "nobody"
    if (rep.mode or "") in ("PRACTICETOOL", "TUTORIAL"):
        return "mode"
    if (rep.score8 or {}).get("remake"):
        return "remake"
    if not P.rated(rep):
        return "unrated"
    cs = cast(rep)
    if (rep.score8 or {}).get("no_mvp"):
        if cs["worst"] is None:                    # 不点 MVP、也没有可点名的人：只剩开场 + 收尾，不念
            return "nobody"
    elif cs["mvp"] is None:
        return "nobody"
    return ""


def build(rep, lang: str = "zh", budget_s: float = TARGET_S, speed: float = 1.0, lines: list | None = None) -> dict:
    """一局的台词。返回 {"lang", "text", "parts": [(段名, 文字)], "est": 估计秒数, "ids": {历史键: 串场词 id}, "skip": 原因}。
    skip 非空 = 这一局不播（text 为空）。同一局、同一语言、同一预算永远是同一份。

    段落按念的顺序排好，每段有个档：0 = 必念；1、2 = 估计时长放得下就念（先 1 后 2）；3 = 只在不够 10 秒时补。
    同一组（"某某。" + 他那句短评）一起加、一起去。"""
    lang = _lang(lang)
    out = {"lang": lang, "text": "", "parts": [], "est": 0.0, "ids": {}, "skip": eligible(rep)}
    if out["skip"]:
        return out
    profile = C._profile(rep)
    result = "win" if rep.win else "loss"
    pk = _Picker(rep, lang, profile, result, lines if lines is not None else load_lines())
    cs = cast(rep)
    mvp, worst, worst2 = cs["mvp"], cs["worst"], cs["worst2"]
    team_line = str((rep.team_comment or {}).get(lang) or "").strip() if result == "loss" else ""
    segs: list = []                               # [段名, 文字, 档, 组, 串场词槽位, 串场词 id]

    def add(kind: str, rank: int, group: str, slot: str = "", text: str = "", **fill) -> None:
        lid = ""
        if slot:
            text, lid = pk.pick(slot, **fill)
        if text:
            segs.append([kind, text, rank, group, slot, lid])

    def person(kind: str, slot: str, p, rank: int, group: str, title_rank: int | None = None, line_rank: int | None = None) -> None:
        if slot == "roast" and title_rank is not None and not _roast_title(p):
            title_rank = None                     # 毒舌串场词后面不接夸人的称号（"最该反省的……送一个称号：拔塔专家"）
        if slot == "weak" and title_rank is not None and _roast_title(p):
            title_rank = None                     # 不骂人的串场词后面也不接毒舌称号
        add(kind, rank, group, slot, who=who(p, lang))
        if title_rank is not None:
            t = _title(rep, p, lang)
            if t and not has_score_words(t):
                add(kind + "_title", title_rank, group + "_t", "title", title=t)
        c = _comment(rep, p, lang)
        if c and has_score_words(c):              # 卡上那句碰到了评分类的词（scoreboard / points…）：语音里不念
            c = ""
        if c:
            if line_rank is None:
                add(kind + "_line", rank, group, text=_ensure_end(c, lang))
            else:                                 # 这句短评单独成组：放不下就只念串场词
                add(kind + "_line", line_rank, group + "_l", text=_ensure_end(c, lang))

    place = _place_text(rep, lang) if profile == "arena" else ""
    add("open", 0, "open", "open", place=place)
    # R212 fix S3：毒舌串场词只给真的打得差的人；垫底但打得不差（decent_but_last、斗魂名次靠前…）→ 不骂人的串场词。
    # R212 fix S4：后 2 名都打得差 → 两个都点名：最后一名必念；倒数第二（不是 MVP）用一句短串场词（also），放得下再加他那句短评
    # （点名那句档 0 必念——两个都打得差就两个都点名；他那句短评档 1，放得下才念，且只跟在点名后面念）。
    worst_slot = "roast" if poor(rep, worst) else "weak"
    second = worst2 is not None and worst2 is not mvp and worst2 is not worst and poor(rep, worst2)
    if result == "win":
        if mvp is not None:
            person("mvp", "mvp", mvp, 0, "mvp", title_rank=3)
        if worst is not None:
            person("roast", worst_slot, worst, 0, "worst", title_rank=2)
        if second:
            person("roast2", "also" if worst_slot == "roast" else "roast", worst2, 0, "worst2", line_rank=1)
    else:
        if team_line:
            add("team", 0, "team", "team", line=_ensure_end(team_line, lang))
        if worst is not None:
            person("roast", worst_slot, worst, 0, "worst", title_rank=2)
        if second:
            person("roast2", "also" if worst_slot == "roast" else "roast", worst2, 0, "worst2", line_rank=1)
        if mvp is not None and mvp is not worst:
            if team_line:
                person("dragged", "dragged", mvp, 2, "dragged")
            elif second:                          # 两个人挨骂时：心疼 MVP 那句串场词必念，他的短评放得下才念（在倒数第二之后）
                person("dragged", "dragged", mvp, 0, "dragged", line_rank=2)
            else:
                person("dragged", "dragged", mvp, 0, "dragged")
    add("close", 2, "close", "close")

    def est(groups: set) -> float:
        return estimate(" ".join(s[1] for s in segs if s[3] in groups), lang, speed)

    keep = {s[3] for s in segs if s[2] == 0}
    def parent_ok(g: str) -> bool:                 # 称号 / 短评组（"…_t" / "…_l"）只跟着点名那组念：不会只念短评不念名字
        return not (g.endswith(("_t", "_l")) and any(s[3] == g[:-2] for s in segs)) or g[:-2] in keep

    for rank in (1, 2):
        for g in dict.fromkeys(s[3] for s in segs if s[2] == rank):
            if parent_ok(g) and est(keep | {g}) <= budget_s:
                keep.add(g)
    for g in dict.fromkeys(s[3] for s in segs if s[2] == 3):
        if est(keep) < MIN_S and est(keep | {g}) <= budget_s:
            keep.add(g)
    parts = [(s[0], s[1]) for s in segs if s[3] in keep]
    ids: dict = {}
    for s in segs:
        if s[3] in keep and s[4]:
            ids.setdefault(HIST + s[4], s[5])          # 同一槽位用了两次（两个人都挨骂）：记第一句
    sep = "" if lang == "zh" else " "
    out.update(parts=parts, text=sep.join(t for _k, t in parts), est=round(est(keep), 2), ids=ids)
    return out


def remember(rep, script: dict) -> None:
    """真正播出去之后：记下用过的串场词（下几局先避开）。"""
    if script and script.get("ids"):
        C.remember(rep, dict(script["ids"]))


def has_score_words(text: str) -> bool:
    return any(w in (text or "") for w in NO_SCORE_ZH) or bool(NO_SCORE_EN.search(text or ""))
