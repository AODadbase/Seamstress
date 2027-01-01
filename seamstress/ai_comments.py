"""AI 写的赛后每人一句短评（设置 › 战报 `report_ai_comments`，默认关；填了 DeepSeek 密钥才生效）。

做法：句子池先照常给每个人挑好一句（`commentary.assign`，同时定好档位 / 触发词、毒舌称号、全队那一句），然后
`apply()` 用**一次** DeepSeek 请求给这一局所有有短评的人（`commentary.eligible`：峡谷 / 大乱斗 = 我们这一队，
斗魂 = 我的小队，人数按数据）各写中英一句，有全队那一句时连它一起写；逐句检查，合格的替换池里的句子，不合格的那个人
（或者整局）保留池里的句子。所以战报**永远照发**，最多晚 `TIMEOUT_S` 秒。

在 `PostGame.handle` 里、记名人堂 / 组队战报 / 发 Discord / 语音播报之前调：整卡、App 面板、组队战报存档和语音播报
（`voice_script._comment`、`ai_voice.facts`）读到的都是同一句。云端机器人（`cloudbot/`）不走这里，仍用句子池。

DeepSeek 客户端、密钥、每日用量都和 AI 语音（`ai_voice`）共用：同一个 `ai_deepseek_key`、同一个 `ai_usage.json`、
同一个每日上限（一局 AI 短评记一次 `reports`，和语音的 `games` 加起来不超过 `ai_daily_cap`）。

发给 DeepSeek 的只有战报本来就显示的东西：显示名、英雄、队内先后、称号、强项 / 短板（维度名，不带数值）、
击杀 / 死亡 / 助攻、模式、胜负。评分口径（量纲、权重、基线、分数）一律不发，输出里也不许出现。

提示词（人设、按语气分档、语气参考句、AI 腔黑名单）和 AI 语音共用 `ai_voice` 里那一份，短评另加写法对照
（`ai_voice.contrast(局号)`：两组轮换，相邻局错开）。
AI 腔、先夸后损、英文句尾单词评语、照搬对照里的好句（两组都查，半句也算）在 `pair` 里拦下；整批一个模子（第二个问句、
第二个「这把」起句、过半的句子同一个开头、同一个黑话用了两句以上）在 `batch` 里拦下：都是那个人退回句子池。
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

from . import ai_blocklist, ai_facts, ai_numbers, ai_voice as AI, comment_alias as CA, commentary as C, voice_script as VS

log = logging.getLogger(__name__)

SETTING = "report_ai_comments"
TIMEOUT_S = 8.0                    # 整个请求的硬上限：到点不等了，这一局用句子池（战报最多晚这么久）
REWRITE_MIN_S = 2.0                # 带原因重写和第一次共用 TIMEOUT_S（PM 12-30）：第一次用剩不到这么多就不重写，作废的几位直接用池
MAX_TOKENS = 900                   # 两句备选（PM 12-30）：5 人 × 两句都顶到硬上限再加全队一句，偏多地估约 580，留两成多余量；实际约 270
# DeepSeek 官方建议（https://api-docs.deepseek.com/quick_start/parameter_settings）：对话 1.3、创作 1.5。
# 短评要的是 JSON（格式要稳），用 1.3；再开 JSON 输出（`response_format`），解析照样宽松
TEMPERATURE = 1.3
LEN = C.MAX_LEN                    # 每句的可见字符上限：和句子池同一个（中文 18 / 英文 36，ui-spec §2.6）
# 提示词里写的上限：比句子池（16 / 32）收得更紧。第一次真跑（12-29）模型普遍写超：212 句因为太长作废，
# 英文多写到 45～55 个字符；英文按单词数说模型才数得准。
# 提示词的目标长度一律从硬上限推出来（约三分之二）：上限以后改了（比如毒舌句当标题放宽），只改上限一处。
TARGET_RATIO = 2 / 3


def _target(limit: dict) -> dict:
    return {lg: max(4, round(n * TARGET_RATIO)) for lg, n in limit.items()}


def _words(chars: int) -> int:
    return max(3, round(chars / 5))          # 英文平均一个词 + 空格约 5 个字符


PROMPT_LEN = _target(LEN)
PROMPT_WORDS_EN = _words(PROMPT_LEN["en"])
TEAM_LEN = {"zh": 16, "en": 34}    # 全队那一句（roast.TEAM_MAX）
TEAM_PROMPT_LEN = _target(TEAM_LEN)
# 敏感词：和 AI 语音共用 `ai_blocklist`（原来这里的补充表已经并进去了）
_CJK_RE = re.compile(r"[㐀-鿿豈-﫿]")
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S | re.I)

MODE_NAME = AI.MODE_NAME["zh"]
_RIFT = AI.RIFT_WORDS["zh"] + "；" + AI.RIFT_WORDS["en"]
MODE_RULE = {
    "sr": "",
    "aram": "这是大乱斗：就一条桥、从头打到尾。中英文都不许用峡谷才有的词（" + _RIFT + "）；可以用桥、桥头、复活读秒这类说法。",
    "arena": "这是斗魂竞技场：一轮一轮小队对打。中英文都不许用峡谷才有的词（" + _RIFT + "）；可以用轮次、海克斯、出局这类说法；"
             "也不许写几个人（两个人、三人、双人、duo、two、three 之类）。",
}
TONE = AI.TONE_NAME["zh"]

SYSTEM = (
    AI.PERSONA["zh"] + "\n"
    "这局刚打完，给下面每位队友各写一句赛后短评：中文一句、英文一句，意思一样，画在战报里他自己那一行的下面。"
    "英文要像英文玩家自己会说的话，别逐字翻译。\n"
    "规则：\n"
    "1. 长度是硬线，超了整句作废：中文每句不超过 {zh} 个字（标点也算），英文每句最多 {en_words} 个单词、不超过 {en} 个字符。"
    "就一句话，越短越狠越好；写完数一遍，长了就删掉半句。\n"
    "2. 按每个人的「语气」写：\n" + AI.TONE_GUIDE["zh"] +
    "3. " + AI.VOICE_RULES["zh"] +
    "   英文同样不许 AI 腔，比如：{ban_en}。\n"
    "4. 不写玩家名字，不用 emoji、@、网址、Markdown、引号、括号注释。\n"
    "5. 不许脏话、不许骂人，不碰现实身份（地域、民族、性别、外貌、家人等）；损的是这局的操作，不是这个人。\n"
    "6. 除了击杀/死亡/助攻，不写任何数字；不提名次、第几，不解释先后是怎么排的。\n"
    "7. 只说给出的信息里有的事，不编这局没发生的细节（比如哪一波团、哪个技能空了）。"
    "整批读下来要像随口说的，不是一个模子：一局里至少三种句子长相（数据起句、画面起句、直接下结论、反问……，人少的局每句都不一样），"
    "起句的头两个字别重复，英雄名或外号起句的不超过一半，整批最多一句用问号。\n"
    "{mode_rule}{contrast}"
    "语气参考（学这个味道，别照抄）：\n{examples}\n"
    "{team_rule}"
    "每人写两句备选（各自中英一对）：键 p1 是更想用的那句，p1b 是第二句；第二句换个角度（换起句、换包袱），别是第一句换个词，两句都守上面所有规则。\n"
    "只输出一个 JSON 对象，不要代码块、不要任何解释，键就是给出的编号（后面加 b 是第二句），值里只用双引号："
    "{{\"p1\": {{\"zh\": \"…\", \"en\": \"…\"}}, \"p1b\": {{\"zh\": \"…\", \"en\": \"…\"}}, \"p2\": …}}{team_key}"
)
# 服务器自定义代称（2027-01-01）：配了才加在 system 最后（没配 → 提示词一个字都不变，评测指纹不变）
ALIAS_RULE = ("「{term}」在这个服务器里是「打得菜」的代称。只能用来比喻某人这局打得菜（「打得像 {term}」），"
              "只用在数据确实差的人身上，整局最多用一次。{heavy}不要解释这个词。只能用在这几位身上：{who}。")
ALIAS_HEAVY = "用{champs}的人打差了可以说得更重。"
TEAM_RULE = ("另外这局输了而且全队都打得差：再写一句冲着全队的吐槽（键 \"team\"，同样中英各一句；"
             "中文不超过 {zh} 个字，英文最多 {en_words} 个单词、不超过 {en} 个字符；规则同上，毒舌那一档）。\n")


class _Bad(Exception):
    pass


def enabled(g: dict) -> bool:
    """开关开着、而且填了能用的 DeepSeek 密钥。"""
    g = g or {}
    return bool(g.get(SETTING)) and AI.text_ready(AI.settings(g))


def _tone(rep, p) -> str:
    return AI.tone_of(rep, p)


def _name(p) -> str:
    return C.scrub(str(getattr(p, "name", "") or "").split("#")[0]).strip()[:24]


def facts(rep, ps: list) -> list:
    """[{id, key, name, champ, rank, n, tone, title, good, weak, kda, mvp}]：每个人能公开说的东西（不带任何数值评分）。"""
    from . import score8
    prof = AI._profile(rep)
    dims = getattr(score8.PROFILES.get(prof), "dims", score8.DIMS)
    out = []
    for i, p in enumerate(ps, 1):
        zh = VS.champ_spoken(getattr(p, "champion", ""), "zh", getattr(p, "champion_id", 0) or 0)
        en = VS.champ_spoken(getattr(p, "champion", ""), "en", getattr(p, "champion_id", 0) or 0)
        champ = zh if not en or en == zh else f"{zh or en}（{en}）"
        good, weak = AI._strengths(p, dims, "zh")
        t = VS._title(rep, p, "zh")
        out.append({"id": f"p{i}", "key": p.key, "name": _name(p), "champ": champ,      # 念不出来（???、韩文……）→ 空：提示词这一行不写英雄
                    "rank": i, "n": len(ps), "tone": _tone(rep, p), "title": "" if VS.has_score_words(t) else t,
                    "good": good, "weak": weak, "kda": f"{p.kills}/{p.deaths}/{p.assists}", "mvp": bool(getattr(p, "mvp", False))})
    return out


def stat_player(p, row: dict):
    """数字核对用：这个人的名字、英雄（中英）和击杀 / 死亡 / 助攻。短评不写名字，但名字里的数（Uzi777）要先剔掉。"""
    names = (row.get("name"), str(getattr(p, "champion", "") or ""),
             VS.champ_spoken(getattr(p, "champion", ""), "en", getattr(p, "champion_id", 0) or 0))
    return ai_numbers.player(names, getattr(p, "kills", 0), getattr(p, "deaths", 0), getattr(p, "assists", 0))


def want_team(rep) -> bool:
    """全队那一句只在句子池也给了的时候写（输了而且全队都打得差，`roast.assign_team`）。"""
    tc = getattr(rep, "team_comment", None) or {}
    return bool(not rep.win and (tc.get("zh") or tc.get("en")))


def prompt(rep, rows: list, team: bool) -> tuple:
    """→ (system, user)。只带战报本来就公开的东西；不带分数、权重、基线。"""
    prof = AI._profile(rep)
    rule = MODE_RULE.get(prof, "")
    tones = ("praise", "tease", "roast", "team") if team else ("praise", "tease", "roast")
    system = SYSTEM.format(zh=PROMPT_LEN["zh"], en=PROMPT_LEN["en"], en_words=PROMPT_WORDS_EN, ban=AI._ban_text("zh"), ban_en=AI._ban_text("en"),
                           mode_rule=f"8. {rule}\n" if rule else "", contrast=AI.contrast(getattr(rep, "game_id", "")),
                           examples=AI._style_text(prof, "zh", tones, both=True),
                           team_rule=TEAM_RULE.format(zh=TEAM_PROMPT_LEN["zh"], en=TEAM_PROMPT_LEN["en"], en_words=_words(TEAM_PROMPT_LEN["en"])) if team else "",
                           team_key="，再加 \"team\": {\"zh\": \"…\", \"en\": \"…\"}" if team else "")
    alias = ai_alias(rep)
    if alias:
        ok = [r["id"] for r in rows if r["key"] in alias["ok"]]
        if ok:
            system += "\n" + alias_rule(alias, ok)
    place = VS._place_text(rep, "zh") if prof == "arena" else ""
    lines = [f"模式：{MODE_NAME.get(prof, MODE_NAME['sr'])}",
             f"结果：{'赢了' if rep.win else '输了'}" + (f"（小队第 {place} 名）" if place else ""),
             f"我们这一队 {len(rows)} 人，按这局表现从好到差："]
    for r in rows:
        bits = [r["id"], f"队内第 {r['rank']}", f"语气：{TONE[r['tone']]}", f"名字：{r['name'] or '无'}"] + (
            [f"英雄：{r['champ']}"] if r["champ"] else []) + [f"击杀/死亡/助攻：{r['kda']}"]
        if r["mvp"]:
            bits.append("本局最佳")
        if r["title"]:
            bits.append(f"称号：{r['title']}")
        if r["good"]:
            bits.append("强项：" + "、".join(r["good"]))
        if r["weak"]:
            bits.append("短板：" + r["weak"])
        lines.append(" · ".join(bits))
    lines.append("写这局每个人的赛后短评。" + ("再写全队那一句。" if team else ""))
    return system, "\n".join(lines)


def ai_alias(rep) -> dict | None:
    """AI 这一局能不能用代称 → {"term", "heavy", "ok": 够格的人的 key}；和句子池同一个开关（`commentary.alias_gate`），
    而且得有人够格（meta 里的 alias_ok = `commentary.alias_weak`）。不能 → None（提示词不加那一段，指纹不变）。"""
    alias = CA.of_rep(rep)
    if not alias or not C.alias_gate(rep):
        return None
    meta = (getattr(rep, "comments", None) or {}).get("meta") or {}
    ok = {k for k, m in meta.items() if (m or {}).get("alias_ok") and (m or {}).get("band") == "bottom"}
    return dict(alias, ok=ok) if ok else None


def alias_rule(alias: dict, who: list) -> str:
    heavy = "、".join(n for n in (CA.display(c, "zh") for c in alias.get("heavy") or ()) if n)
    return ALIAS_RULE.format(term=alias["term"], heavy=ALIAS_HEAVY.format(champs=heavy) if heavy else "", who="、".join(who))


def _mask(s: str, term: str) -> str:
    """检查用：把代称换成占位（数字核对、事实、AI 腔、语言、模式词都不把这个词当成句子内容；英文句里的中文代称不算写了中文）。"""
    if not term or not s:
        return s
    return CA.pattern(term).sub("＿" * len(term), s)


# 带原因重写（PM 12-29：先在评测里量，每局多几个请求 / 多少耗时和花费，量完再定线上要不要）
_WHY = {"length": "太长：中文不超过 {zh} 个字，英文最多 {w} 个单词、不超过 {en} 个字符",
        "numbers": "写的击杀 / 死亡 / 助攻和他的数据对不上：数字只能照给出的写，拿不准就别写数字",
        "score_words": "用了评分类的词（评分、分数、标准分、score、rating……）",
        "sandwich": "语气是夸 / 毒舌却用了转折，一句里先夸后损或先损后夸",
        "tag_word": "英文句尾补了一个单词的评语（Respect. / Cute. 这种）",
        "batch_question": "整批问号太多，最多一句用问号",
        "facts": "和这局的数据矛盾（输赢、有没有英雄）",
        "lang": "中文那句要是中文、英文那句要是英文",
        "copied": "照抄了提示词里的例句",
        "duplicate": "和别人那句一模一样",
        "batch_opener": "和别人的起句太像",
        "batch_same_start": "和别人的起句太像",
        "batch_slang": "同一个梗用太多次了",
        "ai_ese": "AI 腔，换成玩家会说的话",
        "mode": "不合这个模式的规矩",
        "tone": "语气不对：照给的语气写",
        "bad_json_part": "这一句的 JSON 写坏了读不出来，键和引号照格式写",
        "alias_twice": "代称这局已经有人用过了（整局最多一次），这句别再用",
        "alias_top": "这个人这局打得不差，不能用代称",
        "alias_weak": "这个人这局没有真毛病（只是排在后面），不能用代称",
        "alias_team": "全队那一句不能用代称"}


def rewrite_prompt(system: str, user: str, bad: dict, first: dict | None = None) -> tuple:
    """第一版里作废的那几句（编号 → 原因码）→ 再问一次的 (system, user)：只重写这几位，原因写给模型。"""
    lines = []
    for k, why in bad.items():
        t = _WHY.get(why, "不合规矩（" + why + "）")
        t = t.format(zh=PROMPT_LEN["zh"], en=PROMPT_LEN["en"], w=PROMPT_WORDS_EN)
        old = (first or {}).get(k)
        old = old[0] if isinstance(old, list) and old else old     # 两句备选：报第一句的长度
        if why == "length" and isinstance(old, dict):     # 告诉它上一版到底多长（第 9 次真跑：重写后还有 24 句超长）
            n_zh, n_en = len(str(old.get("zh") or "")), len(str(old.get("en") or ""))
            t += f"（上一版中文 {n_zh} 个字、英文 {n_en} 个字符，砍到一半左右）"
        lines.append(f"{k}：" + t)
    keys = "、".join(bad)
    return system, (user + "\n\n上一版里这几句不能用：\n" + "\n".join(lines) +
                    f"\n只重写 {keys}（键照旧、规则照旧），每位只要一句、不用第二句备选，只输出这几个键的 JSON，别的都不要。")


# ---------------------------------------------------------------- 输出检查
_ENTRY_RE = re.compile(r'"(p\d+b?|team)"\s*:\s*(\{[^{}]*\})')


def _salvage(s: str):
    """整份 JSON 坏了：逐个捞 "p1": {...} 这样的条目，能读的留下（一个人写坏不连累整局）。一条都捞不到 → None。"""
    out = {}
    for k, body in _ENTRY_RE.findall(s):
        try:
            v = json.loads(body)
        except ValueError:
            continue
        if isinstance(v, dict):
            out[k] = v                                 # 重复的键后一个算数（和 json.loads 一样）
    if out:
        out["_salvaged"] = True                        # 评测记数用；不是任何人的编号，挑句时不会被读到
    return out or None


def parse(text) -> dict:
    """模型的回复 → dict。宽松：代码块、前后多了几句话都行（取第一个 { 到最后一个 }）；整份坏了逐条捞（`_salvage`）；
    JSON 模式偶尔回空 → 坏 JSON。"""
    s = str(text or "").strip()
    m = _FENCE_RE.match(s)
    if m:
        s = m.group(1)
    try:
        d = json.loads(s)
    except ValueError:
        a, b = s.find("{"), s.rfind("}")
        try:
            d = json.loads(s[a:b + 1]) if 0 <= a < b else None
        except ValueError:
            d = _salvage(s)
        if d is None:
            raise AI.AIError("bad_output", "comments_bad_json") from None
    if not isinstance(d, dict):
        raise AI.AIError("bad_output", "comments_bad_json")
    return d


def check(s, lang: str, limit: int, name: str = "", own=None, team=None, game=None, alias_term: str = "") -> str:
    """一句 → 清洗后的成品；不合格抛 _Bad(原因)。
    own = 这句说的那个人（`ai_numbers.Player`）：写到的击杀 / 死亡 / 助攻要和他自己的对上（点到别的队友时对那个队友）；
    team = 全队每个人的 Player：全队那一句（不给 own）按全队任一人 / 全队合计对。都不给 → 不核对数字。
    game = 这局的 `ai_facts.Game`：说我们没有英雄、把「未知」当英雄、整局输赢说反 → facts；None = 不查。"""
    if not isinstance(s, str):
        raise _Bad("type")
    raw = AI._CTRL_RE.sub("", s).strip()
    if AI._MD_RE.search(raw) or AI._EMPH_RE.search(raw):
        raise _Bad("markdown")
    out = C.scrub(raw, name).strip().strip("\"'“”‘’「」『』").strip()
    if not out:
        raise _Bad("empty")
    if len(out) > limit:                  # 不截：截掉的多半是笑点（reviewer 12-29 读 40 句，45% 截坏了），超长交给重写
        raise _Bad("length")
    chk = _mask(out, alias_term)          # 代称当白名单：和玩家名一样，不当成句子里的数 / 英雄 / 中文
    if VS.has_score_words(chk):
        raise _Bad("score_words")
    if ai_blocklist.hit(out, [p for nm in (own, *(team or ())) if nm is not None for p in nm.names] + [name]):
        raise _Bad("tone")
    if (own is not None or team is not None) and ai_numbers.check(chk, lang, team or [], own=own, invented=ai_numbers.INVENTED_BLOCKS,
                                                                  whole_team=own is None):
        raise _Bad("numbers")
    if ai_facts.contradicts(chk, lang, game):
        raise _Bad("facts")
    if AI.ai_ese(chk):
        raise _Bad("ai_ese")
    cjk = len(_CJK_RE.findall(chk))
    if (lang == "en" and cjk) or (lang == "zh" and cjk < 2):
        raise _Bad("lang")
    return out


def pair(obj, limit: dict, profile: str, name: str = "", tone: str = "", own=None, team=None, game=None, alias_term: str = "") -> dict:
    """{"zh", "en"} 两句都合格才要（两种语言说的是同一句）；模式规矩按两句一起查（和句子池同一套 `mode_ok`）。
    tone = 这个人的语气：夸 / 毒舌不许转折（三明治）；英文不许句尾补一个单词评语（`ai_voice.bad_shape`）；
    不许搬提示词里写法对照的好句（两组都查，搬半句也算：`ai_voice.copied`）。"""
    if not isinstance(obj, dict):
        raise _Bad("shape")
    got = {lg: check(obj.get(lg), lg, limit[lg], name, own=own, team=team, game=game, alias_term=alias_term) for lg in ("zh", "en")}
    chk = {lg: _mask(got[lg], alias_term) for lg in ("zh", "en")}
    for lg in ("zh", "en"):
        why = AI.bad_shape(chk[lg], lg, tone)
        if why:
            raise _Bad(why)
    if AI.copied(got["zh"], got["en"]):
        raise _Bad("copied")
    if not VS.mode_ok({"zh": chk["zh"], "en": chk["en"], "mode": "any"}, profile):
        raise _Bad("mode")
    return got


_QUESTION_ZH_RE = re.compile(r"(？|\?|吧[。！!]?)\s*$")
OPENERS = ("这把", "这局")
# 黑话 / 口头禅：一局里同一个词最多用在 SLANG_MAX 句（中英算同一句）；再多的那几个人退回句子池。
# 只管短评（一局一批，便宜）；语音是一整段，不在这里查。提示词黑话表 + 评审数出来的高频词（灰屏、单机）
SLANG_MAX = 2
SLANG_ZH = ("白给", "送温暖", "提款机", "梦游", "下饭", "挂机", "带飞", "躺赢", "抗压", "稳如老狗", "灰屏", "单机", "蹭车", "气氛组")
_SLANG_EN = {w: re.compile(r"\b" + p + r"\b", re.I) for w, p in (
    ("int", r"int(?:ing|ed|er)?"), ("gapped", r"gapped"), ("diff", r"diff"), ("carried", r"carr(?:ied|y|ying)"),
    ("along for the ride", r"along\s+for\s+the\s+ride"), ("free gold", r"free\s+gold"), ("unkillable", r"unkillable"),
    ("grey screen", r"gr[ae]y\s+screens?"), ("single-player", r"single[\s-]player"), ("atm", r"atm"),
    ("free delivery", r"free\s+delivery"), ("passenger", r"passengers?"))}


def slang(zh: str, en: str) -> set:
    """这一句（中英两句一起）用了哪些黑话。"""
    out = {w for w in SLANG_ZH if w in (zh or "")}
    out |= {"en:" + w for w, rx in _SLANG_EN.items() if rx.search(en or "")}
    return out


def _first_word(s: str) -> str:
    m = re.match(r"\W*(\w+)", s or "")
    return m.group(1).lower() if m else ""


def batch(good: dict, n: int) -> dict:
    """每句单独都合格以后，整批再查一遍（按先后，前面的留下，后面的退回句子池）→ {key: 原因}：
    问号（含「吧」结尾）最多一句；「这把 / 这局」起句最多一句；同一个黑话最多 SLANG_MAX 句；
    超过一半的句子起句的头两个字一样（英文：第一个词一样）→ 只留第一句。"""
    out: dict = {}
    q = op = 0
    used: dict = {}
    for k, got in good.items():
        zh, en = got["zh"], got["en"]
        if _QUESTION_ZH_RE.search(zh) or en.rstrip().endswith("?"):
            q += 1
            if q > 1:
                out[k] = "batch_question"
                continue
        if zh.startswith(OPENERS):
            op += 1
            if op > 1:
                out[k] = "batch_opener"
                continue
        words = slang(zh, en)
        if any(used.get(w, 0) >= SLANG_MAX for w in words):
            out[k] = "batch_slang"
            continue
        for w in words:
            used[w] = used.get(w, 0) + 1
    for lg, head in (("zh", lambda s: s[:2]), ("en", _first_word)):
        groups: dict = {}
        for k, got in good.items():
            if k not in out:
                groups.setdefault(head(got[lg]), []).append(k)
        for h, ks in groups.items():
            if h and len(ks) > n / 2:
                for k in ks[1:]:
                    out[k] = "batch_same_start"
    return out


# ---------------------------------------------------------------- 请求（硬上限）
CANDIDATES = 2                     # 每人两句备选（PM 12-30）：第一句不合格就用第二句，少一个来回
SIMILAR_MAX = 0.6                  # 两句备选的中文字对（相邻两字）重合到这么多 = 同一句换个词，第二句不算备选


def _bigrams(t: str) -> set:
    t = re.sub(r"[\s，。！？、,.!?…:：;；\-—]", "", str(t or ""))
    return {t[i:i + 2] for i in range(len(t) - 1)} or {t}


def similar(a, b) -> bool:
    """两句备选是不是同一句换个词：中文相邻两字的重合（Jaccard）≥ SIMILAR_MAX。"""
    if not (isinstance(a, dict) and isinstance(b, dict)):
        return False
    x, y = _bigrams(a.get("zh")), _bigrams(b.get("zh"))
    return bool(x and y) and len(x & y) / len(x | y) >= SIMILAR_MAX


def _of(d: dict, rid: str) -> list:
    """回复里这个人的备选：平铺的 p1 / p1b（12-30 第二版：嵌套数组在温度 1.3 下 12/70 局写坏 JSON），也认 [第一句, 第二句]。"""
    v = d.get(rid)
    if isinstance(v, list):
        return v[:CANDIDATES] or [None]
    alt = d.get(rid + "b")
    return [v, alt] if alt is not None else [v]


def merge_fix(d: dict, fix: dict, bad: dict) -> dict:
    """重写的结果并进第一版：只换作废的那几位；这几位旧的第二句（pNb）一起清掉（重写只要一句，旧的第二句已经查过不行或没用上）。"""
    out = {k: v for k, v in d.items() if not (k.endswith("b") and k[:-1] in bad) and k != "_salvaged"}
    for k in bad:
        if k in fix:
            out[k] = fix[k]
    if d.get("_salvaged") and any(why == "bad_json_part" and k not in fix for k, why in bad.items()):
        out["_salvaged"] = True                        # 写坏的那位重写也没给：照旧记 bad_json_part（算 infra，不算 other）
    return out


def choose(d: dict, rows: list, check_row) -> tuple:
    """每人按顺序挑第一句合格的备选，再整批查（`batch`）。线上（grade）和评测（checks）共用这一份。
    - 第二句和第一句是换个词（`similar`）：不算备选——除非第一句是超长作废，那第二句多半是删短的版本，照样用。
    - 整批退回的人有没用过的合格备选：逐个试着换上，换完整批合格的人数变多才留下（不能把别人挤掉）。
    - 全都不合格时报第一句的原因（重写时告诉模型它最想用的那句错在哪）；整份 JSON 坏了、这个人的条目没捞回来 → bad_json_part。
    check_row(row, 备选) → {zh, en} 或抛 _Bad。→ (合格的 {key: {zh, en}}, 作废的 {编号: 原因}, 记数 {alt_used, alt_same})。
    alt_same 记的是模型交了几对换词的备选（不管第一句合不合格），看它守不守「换个角度」。"""
    ok_of: dict = {}                                    # key → [(备选序号, 合格的句子)…]
    bad: dict = {}
    meta = {"alt_used": 0, "alt_same": 0}
    for row in rows:
        cands = _of(d, row["id"])
        if cands == [None] and d.get("_salvaged"):
            bad[row["id"]] = "bad_json_part"
            continue
        passed, why0 = [], None
        for i, c in enumerate(cands):
            if i and similar(c, cands[0]):
                meta["alt_same"] += 1
                if why0 != "length":
                    continue
            try:
                passed.append((i, check_row(row, c)))
            except _Bad as e:
                if i == 0:
                    why0 = str(e)
        if passed:
            ok_of[row["key"]] = passed
        else:
            bad[row["id"]] = why0 or "shape"
    id_of = {row["key"]: row["id"] for row in rows}
    pick = {k: 0 for k in ok_of}

    def settle() -> tuple:
        good, out, seen = {}, {}, set()
        for row in rows:
            k = row["key"]
            if k not in pick:
                continue
            got = ok_of[k][pick[k]][1]
            if (got["zh"], got["en"]) in seen:          # 同一局两个人一模一样：后一个作废
                out[k] = "duplicate"
                continue
            seen.add((got["zh"], got["en"]))
            good[k] = got
        out.update(batch(good, len(rows)))
        for k in out:
            good.pop(k, None)
        return good, out

    good, out = settle()
    for row in rows:                                    # 整批退回的人逐个换第二句：合格的人数变多才留下
        k = row["key"]
        if k in out and pick[k] + 1 < len(ok_of[k]):
            pick[k] += 1
            g2, o2 = settle()
            if len(g2) > len(good):
                good, out = g2, o2
            else:
                pick[k] -= 1
    for k, why in out.items():
        bad[id_of[k]] = why
    meta["alt_used"] = sum(1 for k in good if ok_of[k][pick[k]][0] > 0)
    return good, bad, meta


def grade(d: dict, rows: list, stats: dict, prof: str, game, team: bool, alias: dict | None = None, bands: dict | None = None,
          holder: str = "") -> tuple:
    """一份回复 → (合格的 {key: {zh, en}}, 作废的 {编号: 原因}, 全队那句或 None)。全队那句作废记在 bad["team"]。
    alias = 这一局 AI 能用的代称（`ai_alias`：{"term", "heavy", "ok": 够格的人}；None = 这局不许用）；bands = {key: top / bottom}；
    holder = 句子池已经给了代称句的人（没有 = ""）。用在前段的人 → alias_top，后段但没有真毛病 → alias_weak（这两条按备选逐句查，
    第一句不行还能用第二句）；整局第二次 → alias_twice。"""
    term = (alias or {}).get("term", "")
    ok_keys = set((alias or {}).get("ok") or ())

    def check_row(row, c):
        got = pair(c, LEN, prof, row["name"], row["tone"], own=stats[row["key"]], team=list(stats.values()), game=game,
                   alias_term=term)
        if term and (CA.mentions(got["zh"], term) or CA.mentions(got["en"], term)):
            if (bands or {}).get(row["key"]) != "bottom":
                raise _Bad("alias_top")
            if row["key"] not in ok_keys:
                raise _Bad("alias_weak")
        return got
    good, bad, meta = choose(d, rows, check_row)
    if term:
        id_of = {row["key"]: row["id"] for row in rows}
        for k, why in alias_uses(good, rows, term, bands or {}, holder).items():
            good.pop(k, None)
            bad[id_of[k]] = why
    if meta["alt_used"] or meta["alt_same"]:
        log.info("AI 短评：%d 位用了第二句备选，%d 句备选是换词被丢掉", meta["alt_used"], meta["alt_same"])
    team_got = None
    if team:
        try:
            team_got = pair(d.get("team"), TEAM_LEN, prof, team=list(stats.values()), game=game, alias_term=term)
            if term and (CA.mentions(team_got["zh"], term) or CA.mentions(team_got["en"], term)):
                raise _Bad("alias_team")                 # 全队那一句不许用代称（只给一个人）
        except _Bad as e:
            bad["team"] = str(e)
            log.info("AI 短评：全队那一句不合格（%s）", e)
    return good, bad, team_got


def alias_uses(good: dict, rows: list, term: str, bands: dict, holder: str = "") -> dict:
    """代称整局最多一次（句子池 + AI 一起算）→ {key: 原因}：用在前段的人 → alias_top；第二次起 → alias_twice。
    句子池已经给了 holder 代称句、而 AI 没换掉他那句（holder 不在 good 里）→ AI 一次都不许用。
    holder 自己的 AI 句用了代称优先留下（作废了也会退回他池里那句代称句，留别人的反而变成两次）。"""
    def uses(k):
        return CA.mentions(good[k]["zh"], term) or CA.mentions(good[k]["en"], term)
    out = {}
    users = [row["key"] for row in rows if row["key"] in good and uses(row["key"])]
    for k in users:
        if bands.get(k) != "bottom":
            out[k] = "alias_top"
    left = 0 if (holder and holder not in good) else 1
    for k in sorted((k for k in users if k not in out), key=lambda k: k != holder):
        if left:
            left -= 1
        else:
            out[k] = "alias_twice"
    return out


def _ask(s: dict, system: str, user: str, timeout: float) -> dict:
    """在小线程里发请求，最多等 timeout 秒（urllib 的超时只管单次读写；这里管整个请求）。"""
    box: dict = {}
    deadline = time.monotonic() + timeout

    def run():
        try:
            box["r"] = AI.deepseek_chat(s, system, user, deadline, max_tokens=MAX_TOKENS, temperature=TEMPERATURE, json_mode=True)
        except BaseException as e:            # noqa: BLE001 —— 交给调用方
            box["e"] = e
    th = threading.Thread(target=run, name="ai-comments", daemon=True)
    th.start()
    th.join(timeout + 0.3)
    if th.is_alive():
        raise AI.AIError("timeout", "comments_timeout")
    if "e" in box:
        e = box["e"]
        raise e if isinstance(e, AI.AIError) else AI.AIError("net", "comments_error")
    return box["r"]


def apply(rep, g: dict, usage=None, timeout: float = TIMEOUT_S, history: bool = True) -> str:
    """把句子池的短评换成 AI 写的（能换几个换几个）。→ 结果短码（也记在 `rep.comments["ai"]`）：
    off / no_key / skip / cap / ok / partial / fallback:<原因>。出任何错都不抛，池里的句子原样留着。"""
    try:
        return _apply(rep, g or {}, usage, timeout, history)
    except Exception:
        log.warning("AI 短评出错，这一局用句子池", exc_info=True)
        _note(rep, "fallback:error", 0)
        return "fallback:error"


def _note(rep, code: str, n: int) -> None:
    st = getattr(rep, "comments", None)
    if isinstance(st, dict):
        st["ai"] = {"code": code, "n": n, "of": len(C.eligible(rep) or [])}


_WHY_CODES = ("no_key", "bad_key", "quota", "timeout", "net", "cap", "bad_output")   # 设置页的原因短码（和 173 的重写原因 _WHY 分开）


def why(code: str) -> str:
    """结果短码 → 设置页的原因（和 AI 语音同一套 `vc_ai_e_*`）：no_key / bad_key / quota / timeout / net / cap / bad_output / error。
    成功（ok / partial）或不用写（off / skip）→ ""。"""
    c = str(code or "")
    if c in ("", "ok", "partial", "off", "skip"):
        return ""
    d = c.split(":", 1)[-1]
    if d in _WHY_CODES:
        return d
    if re.search(r"http_40[13]$", d):
        return "bad_key"
    if d.endswith("http_429"):
        return "quota"
    if re.search(r"http_5\d\d$", d) or d.endswith(("_net", "comments_error")):
        return "net"
    if d.endswith("timeout"):
        return "timeout"
    if d.endswith(("bad_json", "bad_output")):
        return "bad_output"
    return "error"


def last(rep) -> dict:
    """设置页那一行：最近一局 AI 短评的结果 {"code", "n", "of"}；没有（还没打过 / 没开 / 这局不用写）→ {}。"""
    st = getattr(rep, "comments", None) if rep is not None else None
    a = st.get("ai") if isinstance(st, dict) else None
    return {**a, "why": why(a["code"])} if isinstance(a, dict) and a.get("code") else {}


def test(rep, g: dict, usage=None, timeout: float = TIMEOUT_S) -> dict:
    """设置页「试写一次」：拿最近一局的副本让 AI 写一遍（不改那一局、不发 Discord），计入每日 AI 次数。
    → {"ok", "code", "n", "of", "zh", "en", "error"}；zh / en = 写好的一句（优先自己那一行）。失败只给短代码。"""
    import copy
    fail = {"ok": False, "code": "", "n": 0, "of": 0, "zh": "", "en": ""}
    if rep is None or getattr(rep, "sample", False):
        return {**fail, "error": "no_game"}
    try:                                            # 发送线程可能还在改这一局：复制出错就报 error，不抛到接口
        r = copy.deepcopy(rep)
    except Exception:
        log.info("试写 AI 短评：复制最近一局失败", exc_info=True)
        return {**fail, "error": "error"}
    st = getattr(r, "comments", None)
    if not isinstance(st, dict) or not C.eligible(r) or not (st.get("zh") and st.get("en")):
        return {**fail, "error": "no_game"}
    before = {k: (st["zh"].get(k), st["en"].get(k)) for k in st["zh"]}
    code = apply(r, {**(g or {}), SETTING: True}, usage, timeout, history=False)   # 副本：不动「最近用过的句子」
    a = last(r)
    if code not in ("ok", "partial"):
        return {**fail, "code": code, "of": a.get("of", 0), "error": why(code) or "no_game"}
    ps = sorted(C.eligible(r), key=lambda p: not getattr(p, "me", False))
    done = [p for p in ps if (st["zh"].get(p.key), st["en"].get(p.key)) != before.get(p.key)] if a.get("n") else []
    if done:
        zh, en = st["zh"].get(done[0].key, ""), st["en"].get(done[0].key, "")
    else:                                           # 只有全队那一句是 AI 写的
        tc = getattr(r, "team_comment", None) or {}
        zh, en = (tc.get("zh", ""), tc.get("en", "")) if tc.get("by") == "ai" else ("", "")
    return {"ok": True, "code": code, "n": a.get("n", 0), "of": a.get("of", 0),
            "zh": zh, "en": en, "error": ""}


def _apply(rep, g: dict, usage, timeout: float, history: bool = True) -> str:
    if not g.get(SETTING):
        return "off"
    s = AI.settings(g)
    if not AI.text_ready(s):
        _note(rep, "no_key", 0)
        return "no_key"
    st = getattr(rep, "comments", None)
    ps = C.eligible(rep)
    if getattr(rep, "sample", False) or not isinstance(st, dict) or not ps or not (st.get("zh") and st.get("en")):
        return "skip"
    u = usage if usage is not None else AI.shared_usage(AI.usage_path())
    hold = u.try_reserve("report", s["cap"])
    if hold is None:
        log.info("AI 短评：今天的 AI 次数用完了（%d），这一局用句子池", s["cap"])
        _note(rep, "cap", 0)
        return "cap"
    prof = AI._profile(rep)
    rows = facts(rep, ps)
    team = want_team(rep)
    system, user = prompt(rep, rows, team)
    deadline = time.monotonic() + timeout               # 第一次和重写共用这一个期限：战报最多晚 timeout 秒（不是两倍）
    try:
        r = _ask(s, system, user, timeout)
    except AI.AIError as e:
        # 没拿到 200 的错误（没花钱）→ 撤回这一次；超时可能已经花了钱，照算
        if e.code in ("no_key", "bad_key", "quota", "net") or e.detail == "text_http_400":
            u.release("report", hold)
        log.info("AI 短评：%s（key %s），这一局用句子池", e.detail, AI.mask(s["ds_key"]))
        _note(rep, "fallback:" + e.detail, 0)
        return "fallback:" + e.detail
    try:
        u.add(tok_in=r["tok_in"], tok_out=r["tok_out"])
    except Exception:
        log.debug("AI 用量记不了", exc_info=True)
    try:
        d = parse(r["text"])
    except AI.AIError as e:
        log.info("AI 短评：输出不是 JSON，这一局用句子池")
        _note(rep, "fallback:" + e.detail, 0)
        return "fallback:" + e.detail
    by_key = {p.key: p for p in ps}
    stats = {row["key"]: stat_player(by_key[row["key"]], row) for row in rows}
    game = ai_facts.of(rep, prof)
    alias = ai_alias(rep)
    bands = {k: (m or {}).get("band", "") for k, m in (st.get("meta") or {}).items()}
    holder = str(st.get("alias") or "")
    gk = dict(alias=alias, bands=bands, holder=holder)
    good, bad, team_got = grade(d, rows, stats, prof, game, team, **gk)
    left = deadline - time.monotonic()
    if bad and left < REWRITE_MIN_S:
        log.info("AI 短评：只剩 %.1f 秒，不重写，作废的几位用句子池", max(left, 0.0))
    elif bad:                                           # 带原因重写一次（PM 12-29）：只问作废的那几位；不另占当天的局数；失败照旧用池
        try:
            r2 = _ask(s, *rewrite_prompt(system, user, bad, d), left)   # 只拿第一次剩下的时间
            try:
                u.add(tok_in=r2["tok_in"], tok_out=r2["tok_out"])
            except Exception:
                log.debug("AI 用量记不了", exc_info=True)
            fix = parse(r2["text"])
            d = merge_fix(d, fix, bad)
            good, bad, team_got = grade(d, rows, stats, prof, game, team, **gk)
            log.info("AI 短评：重写了 %d 位", sum(1 for k in fix if k in bad))
        except AI.AIError as e:
            log.info("AI 短评：重写没拿到（%s），作废的几位用句子池", e.detail)
    if bad:
        log.info("AI 短评：%d 句不合格，这几个人用句子池（%s）", len(bad), ", ".join(sorted(set(bad.values()))))
    before = {k: (st["zh"].get(k), st["en"].get(k), (st.get("ids") or {}).get(k, "")) for k in good}
    for k, got in good.items():
        st["zh"][k] = got["zh"]
        st["en"][k] = got["en"]
        by_key[k].comment = got["zh"]
    if alias or holder:                                 # 现在是谁带着代称（句子池那句被换掉了 → 看 AI 有没有用）；语音念的原句跟着换
        term = (alias or CA.of_rep(rep) or {}).get("term", "")
        who = [k for k, got in good.items() if term and (CA.mentions(got["zh"], term) or CA.mentions(got["en"], term))]
        if holder and holder not in good:
            who = [holder]                              # 池里那句代称句留着：原句照旧
        elif who:
            zh0, en0, id0 = before[who[0]]
            if who[0] == holder:                        # AI 给同一个人又写了代称句：原句还是池里代称句之前那一句
                pass
            else:
                st["pre_alias"] = {"key": who[0], "zh": zh0, "en": en0, "id": id0}
        if who:
            st["alias"] = who[0]
        else:
            st.pop("alias", None)
            st.pop("pre_alias", None)
    done = list(good)
    team_ok = False
    if team and team_got:
        tc = rep.team_comment
        old = tc.get("id")
        tc.update(zh=team_got["zh"], en=team_got["en"], id="", by="ai")
        if old and history:
            from . import roast
            C.forget(rep, [roast.HIST_TEAM])
        team_ok = True
    if done:
        st["by"] = "ai"
        ids = st.get("ids") or {}
        for k in done:
            ids.pop(k, None)
        if history:
            C.forget(rep, done)                             # 池里那一句最后没用上：别算进"最近用过"
    code = "ok" if len(done) == len(ps) and (team_ok or not team) else ("partial" if done or team_ok else "fallback:bad_output")
    _note(rep, code, len(done))
    log.info("AI 短评：%d/%d 人%s", len(done), len(ps), "，含全队一句" if team_ok else "")
    return code

