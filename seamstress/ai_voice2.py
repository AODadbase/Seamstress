"""AI 语音 v2（设计页 seamstress-design/ai-voice-v2/DESIGN.md 第 4 版，PM 01-01 通过）：每人都点到、最强最坑压轴、更狠、事实从严。

和 v1（`ai_voice.prompt` / `clean`：一段纯文本、约 10 秒）的区别：
- 模型按人分行写 JSON：`open`、`p1`/`p1b`、`p2`/`p2b`…、`close`；pN 的编号就是念的顺序（中间的人 → 最强 → 最坑 → 挂机），
  代码不重排，按这个顺序拼起来念。坏 JSON 逐条捞（和 AI 短评 `_salvage` 同一个思路）。
- 每人多给「队内排名说法」（§3.2，只给说法不给数值）；挂机的人（`PlayerLine.afk`，和战报卡片同一个来源）也点 1 句。
- 校验逐行做（§4）：先按小句归属（小句点到别的队友就归那个队友），再查
  N1 覆盖和句数、N2 褒贬方向（词表层；判定层跟着语义判定那一次调用回来，`TONE_JUDGE_LIVE` 打开前只记不拦）、
  N3 排名 / 排他 / 击杀死亡换算说法（拿整张排名表核对），外加原来的事实类校验（数字、输赢 / 英雄、阵容外英雄、模式用词、
  评分词、敏感词）。风格类（点名册、照抄卡片）删掉；AI 腔、照抄示范只记指标（`meta`）。
- 不过的人：先换备选 pNb → 带原因重写（和第一次共用写词阶段的截止时间）→ 用「称呼：卡片短评」补位 → 整段经典版（§6）。
- 总长硬上限 `AI_MAX_S`（40 秒），超了按 open → close → 中间的人第 2 句以后 → 最强 / 最坑第 3 句的顺序砍（§5.1）。

总开关：设置 `ai_voice_v2`（云端 env `AI_VOICE_V2`），默认开；关掉 = v1 原样（`ai_voice.ai_script` 里分流）。
日志只记原因码、人数、英雄代号，不记台词原文、玩家名、puuid。
"""
from __future__ import annotations

import json
import logging
import re
import time
import zlib

from . import ai_blocklist, ai_champs, ai_facts, ai_numbers, voice_script as VS
from . import ai_voice as AI

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 常量（§3.4、§5、§11）
AI_MAX_S = 40.0                     # AI 版语音稿的硬上限（经典版 VS.MAX_S 20 不动）
BASE_S, PER_S, AFK_WEIGHT = 6.0, 5.0, 0.5   # 目标时长 = 6 + 5 × 要点评的人数（挂机的人算 0.5 个）
SHORT_S = 20.0                      # 5 人局少于这么多秒：不作废，记 short_rate
MAX_TOKENS = 900                    # 正文约 130 字 + 每人一句备选 + JSON 键（真跑后按 tok_out 调）
TEMPERATURE = 1.0                   # v2 自己的温度（v1 是 AI.TEMPERATURE = 1.3）：第 4 次真跑 1.3 下出了生造词组和半句话（「fairy playlike vending」「尚……」）
TEXT_TIMEOUT_S = 10.0               # 单次写词调用的上限（v1 是 8）
TEXT_PHASE_S = 13.0                 # 写词阶段（第一次 + 判定 + 重写 + 再判定）共用的截止时间
AI_BUDGET_S = TEXT_PHASE_S + AI.TTS_TIMEOUT_S     # 23 秒：写词阶段 + 配音阶段
REWRITE_MIN_S = 2.0                 # 剩余时间不到这么多就不重写（和 AI 短评同一个数）
# 每行的长度上限（中文按汉字、英文按词）。第一次真跑（01-02，600 局）有 356 局砍完还超 40 秒：提示词只给了全段「约 31 秒」，
# 模型照样写到 40 秒以上（和 v1 一样，目标给多少就超出五成左右）。改成每行给硬上限，5 人局合计约 125 字 ≈ 31 秒。
# 第二次真跑（01-02）：最强 / 最坑平均只写 1.88 句、24 字（上限 32 没用满），第一遍 398 行句数不够 → PM：上限放到 40 字，从 open / close
# 的预算里让（open / close 各 10 → 8；砍的时候本来就先砍 open / close），提示词要求「写 3 句，至少 2 句」。
ROW_CAP = {"zh": {"mid": 15, "top": 40, "afk": 12, "edge": 8}, "en": {"mid": 9, "top": 22, "afk": 7, "edge": 5}}
ROW_HARD = 2.0                      # 一行超过上限的这么多倍 → 这一行作废（row_long），先换备选，再重写；不拖垮整段
POOL_MAX_SHARE = 0.5                # 要补位的人超过一半 → 整段经典版
TONE_JUDGE_LIVE = False             # N2 判定层：40 道褒贬判定题准确率 ≥ 90%（tools/ai_eval.py judge-tone）才打开；之前只记指标
READ_JUDGE_LIVE = True              # N5 读不通（线上拦）：评测写 BASELINE 时要求 20 道读通判定题（judge_read.json）对上 ≥ 18 道（gate_read），不到就写不成 passed；要关就改 False，garbled 只记不拦

ZH_SENT = re.compile(r"[^。！？!?…]+[。！？!?…]*[”’」]?")
EN_SENT = re.compile(r"[^.!?]+[.!?]*[\"']?")
ZH_CLAUSE = re.compile(r"[^，,；;。！？!?…：:]+")
EN_CLAUSE = re.compile(r"[^,;.!?:]+")


class Bad(Exception):
    """这一行不合格；str(e) = 原因码（重写时告诉模型）；sub = 评测用的细分（哪类排名说法错了），只有原因码，不带台词。"""

    def __init__(self, code: str, sub: str = ""):
        super().__init__(code)
        self.sub = sub or code


def claim_sub(c: tuple) -> str:
    """一条说法的细分码（评测统计 rank 类错在哪）：rank:维度:max/min:team/all、zero、multi3、mvp、excl、conv:op……"""
    k = c[0]
    if k == "rank":
        return f"rank:{c[1]}:{c[2]}:{c[3]}"
    if k == "multi":
        return f"multi{c[1]}"
    if k == "conv":
        return f"conv:{c[1]}"
    if k == "excl":
        return f"excl:{c[1] or 'any'}"
    return k


class Fatal(Exception):
    """整段退回经典版（安全类、JSON 一个都捞不出来……）；str(e) = AIError 的 detail。"""


# ---------------------------------------------------------------- 念的顺序和每个人的素材（§3.1、§3.2）
def target_s(rows: list) -> float:
    n = sum(AFK_WEIGHT if r["role"] == "afk" else 1.0 for r in rows)
    return min(AI_MAX_S, BASE_S + PER_S * n)


def _cap_key(role: str) -> str:
    return "top" if role in ("best", "worst") else ("afk" if role == "afk" else "mid")


def row_cap(role: str | None, lg: str) -> int:
    """这一行的长度上限（role=None：open / close）。"""
    return ROW_CAP["zh" if lg == "zh" else "en"]["edge" if role is None else _cap_key(role)]


def units(text: str, lg: str) -> int:
    """长度：中文数汉字，英文数词。"""
    return len(AI._CJK_RE.findall(str(text or ""))) if lg == "zh" else len(re.findall(r"[A-Za-z0-9']+", str(text or "")))


def budget_units(rows: list, lg: str) -> int:
    return sum(row_cap(r["role"], lg) for r in rows) + 2 * row_cap(None, lg)


def alias_of(p) -> str:
    """服务器代称（评分讨论串那套：单代称、不存散列、8 字上限）。
    TODO(评分讨论串落地后对齐)：代称的读取接口以那边合并的代码为准；现在只读玩家行上的 `alias`，没有就是空。"""
    a = str(getattr(p, "alias", "") or "").strip()
    return a[:8]


DIMS = ("damage", "kills", "assists", "deaths", "taken", "gold", "vision")
SR_ONLY = ("gold", "vision")
# 维度的方向：max / min 哪个算正面（承伤两头都中性）
DIR = {("damage", "max"): 1, ("damage", "min"): -1, ("kills", "max"): 1, ("kills", "min"): -1, ("assists", "max"): 1,
       ("assists", "min"): -1, ("deaths", "max"): -1, ("deaths", "min"): 1, ("gold", "max"): 1, ("gold", "min"): -1,
       ("vision", "max"): 1, ("vision", "min"): -1, ("taken", "max"): 0, ("taken", "min"): 0}
CLAIM_TEXT = {
    "zh": {("damage", "max"): "伤害全队最高", ("damage", "min"): "伤害全队最低", ("kills", "max"): "击杀全队最多",
           ("kills", "min"): "击杀全队最少", ("assists", "max"): "助攻全队最多", ("assists", "min"): "助攻全队最少",
           ("deaths", "max"): "死得全队最多", ("deaths", "min"): "死得全队最少", ("taken", "max"): "承伤全队最高",
           ("taken", "min"): "承伤全队最低", ("gold", "max"): "经济全队最高", ("gold", "min"): "经济全队最低",
           ("vision", "max"): "视野全队最高", ("vision", "min"): "视野全队最低", "zero": "一次没死", "mvp": "本局最佳",
           3: "拿过三杀", 4: "拿过四杀", 5: "拿过五杀", "afk": "全程挂机"},
    "en": {("damage", "max"): "most damage on the team", ("damage", "min"): "least damage on the team",
           ("kills", "max"): "most kills on the team", ("kills", "min"): "fewest kills on the team",
           ("assists", "max"): "most assists on the team", ("assists", "min"): "fewest assists on the team",
           ("deaths", "max"): "most deaths on the team", ("deaths", "min"): "fewest deaths on the team",
           ("taken", "max"): "most damage taken on the team", ("taken", "min"): "least damage taken on the team",
           ("gold", "max"): "most gold on the team", ("gold", "min"): "least gold on the team",
           ("vision", "max"): "best vision on the team", ("vision", "min"): "worst vision on the team",
           "zero": "zero deaths", "mvp": "MVP", 3: "got a triple kill", 4: "got a quadra kill", 5: "got a pentakill",
           "afk": "AFK the whole game"},
}


def _val(p, dim: str) -> float:
    return float(getattr(p, dim, 0) or 0)


def rank_table(rep, active: list, prof: str) -> dict:
    """整张排名表（去掉挂机的人，并列都算）：{"max": {dim: {key}}, "min": {…}, "umax": {dim: key 或 ""}, "dims": {可说的维度}}。
    N3 拿它核对，不只是给模型的那几条。全队这一项都一样（读不到 / 都是 0）的维度不算能说。"""
    dims = [d for d in DIMS if prof == "sr" or d not in SR_ONLY]
    out = {"max": {}, "min": {}, "umax": {}, "dims": set()}
    if len(active) < 2:
        return out
    for d in dims:
        vals = [(_val(p, d), p.key) for p in active]
        hi, lo = max(v for v, _ in vals), min(v for v, _ in vals)
        if hi == lo:
            continue
        out["dims"].add(d)
        out["max"][d] = {k for v, k in vals if v == hi}
        out["min"][d] = {k for v, k in vals if v == lo}
        out["umax"][d] = next(iter(out["max"][d])) if len(out["max"][d]) == 1 else ""
    return out


def _claims_of(p, table: dict) -> list:
    """这个人能说的排名说法（方向, 键）：键是 CLAIM_TEXT 里的。"""
    out = []
    if getattr(p, "afk", False):
        return [(-1, "afk")]
    for d in sorted(table["dims"]):
        for side in ("max", "min"):
            if p.key in table[side].get(d, ()):
                out.append((DIR[(d, side)], (d, side)))
    if int(p.deaths or 0) == 0:
        out.append((1, "zero"))
    for n, f in ((5, "pentas"), (4, "quadras"), (3, "triples")):
        if int(getattr(p, f, 0) or 0) > 0:
            out.append((1, n))
            break
    if getattr(p, "mvp", False):
        out.append((1, "mvp"))
    return out


def _refs(p, lg: str, call: str, champ: str) -> tuple:
    """点到这个人的说法：代称、称呼、念得出的名字、英雄名、英雄外号（PR 181 的外号表，强弱都算）。"""
    out = [call, champ, alias_of(p), VS.speakable(getattr(p, "name", ""), "", lg)]
    a = ai_champs.resolve(getattr(p, "champion", "") or "", getattr(p, "champion_id", 0) or 0)
    if a:
        if lg == "zh":
            out.append(ai_champs.zh_name(getattr(p, "champion", ""), getattr(p, "champion_id", 0) or 0))
            strong, weak = ai_champs.NICK_ZH.get(a, ((), ()))
        else:
            out.append((ai_champs.table().get(a) or {}).get("en", ""))
            strong, weak = ai_champs.NICK_EN.get(a, ((), ()))
        out += list(strong) + list(weak)
    seen, res = set(), []
    for x in out:
        x = str(x or "").strip()
        if x and x.lower() not in seen:
            seen.add(x.lower())
            res.append(x)
    return tuple(res)


def roster(rep, lang: str) -> dict:
    """→ {"rows": 按念的顺序的每个人, "table": 排名表, "prof", "lg"}。每行：
    id（p1…）、key、role（mid / best / worst / afk）、tone（praise / tease / roast / afk）、call、champ、refs、k/d/a、
    claims（给模型的排名说法，最多 3 条，和语气一致的优先）、title、line（卡片短评）、mvp、afk、p（玩家行）。"""
    from . import postgame as P
    lg = "zh" if lang == "zh" else "en"
    prof = AI._profile(rep)
    squad = [p for p in P.squad(rep) if not getattr(p, "bot", False)]
    active = [p for p in squad if not getattr(p, "afk", False)]
    afk = [p for p in squad if getattr(p, "afk", False)]
    table = rank_table(rep, active, prof)
    best = active[0] if active else None
    worst = active[-1] if len(active) >= 2 and VS.poor(rep, active[-1]) else None
    middle = [p for p in active[1:] if p is not worst]
    order = [(p, "mid") for p in middle] + ([(best, "best")] if best else []) + ([(worst, "worst")] if worst else []) + \
            [(p, "afk") for p in afk]
    rows = []
    for i, (p, role) in enumerate(order, 1):
        champ = VS.champ_spoken(getattr(p, "champion", ""), lg, getattr(p, "champion_id", 0) or 0)
        call = alias_of(p) or VS.speakable(getattr(p, "name", ""), champ, lg) or champ or ("这位队友" if lg == "zh" else "a teammate")
        tone = "afk" if role == "afk" else AI.tone_of(rep, p)
        # 只给和语气方向不冲突的说法（夸的人不给「死得最多」，损的人不给「伤害最高」：给了就是在教它写出 N2 会拦的句子），一致的优先
        want = 1 if tone == "praise" else -1
        mine = [c for c in _claims_of(p, table) if c[0] in (0, want)]
        mine.sort(key=lambda c: (0 if c[0] == want else 1, 0 if c[1] in ("mvp", 3, 4, 5) else 1))   # 最佳、多杀最先
        t = VS._title(rep, p, lg)
        c = str(((rep.comments or {}).get(lg) or {}).get(p.key) or "").strip()
        rows.append({"id": f"p{i}", "key": p.key, "role": role, "tone": tone, "call": call, "champ": champ,
                     "refs": _refs(p, lg, call, champ), "k": int(p.kills or 0), "d": int(p.deaths or 0), "a": int(p.assists or 0),
                     "claims": [CLAIM_TEXT[lg][c[1]] for c in mine[:3]], "title": "" if VS.has_score_words(t) else t,
                     "line": "" if VS.has_score_words(c) else c, "mvp": bool(getattr(p, "mvp", False)),
                     "afk": role == "afk", "p": p})
    return {"rows": rows, "table": table, "prof": prof, "lg": lg, "all": [q for q in rep.players if not getattr(q, "afk", False)]}


# ---------------------------------------------------------------- 提示词（§3.3、§3.4）
PERSONA = AI.PERSONA
# 语气说明：v2 更狠（「加狠一档」，PM 01-01），夸档不硬夸
TONE_GUIDE = {
    "zh": ("   - 夸：挑这局最硬的一件事，说得像队友真服了；没有正面的事就平述数据，不硬夸，不吹成神。\n"
           "   - 轻损：没到真拉，也没什么好夸：拿他的数据开涮，要带一个比喻或反话，不安慰，不找补，但别用最坑那一档的词（白给、送温暖、提款机、最坑、下饭）。\n"
           "   - 毒舌：这局是真拉。只损，不夸，不找补；要有画面：比喻、反话、阴阳怪气，都要贴着他的数据。比称号再狠一步。\n"
           "   - 挂机：只说人不在，不猜原因，不夸。\n"),
    "en": ("   - praise: the single hardest fact, said like a friend who's genuinely impressed; if there's nothing good, just state the "
           "numbers flat. No hype, no forced praise.\n"
           "   - tease: not terrible, nothing to brag about: rib the numbers with a metaphor or a bit of sarcasm, no comfort, no softening, but none of the worst-tier "
           "words (inting, free gold, ATM).\n"
           "   - roast: genuinely bad. Roast only, no compliment, no softening; make it visual (metaphor, sarcasm), tied to their numbers. "
           "One step harsher than the title.\n"
           "   - afk: only say they weren't there; don't guess why, don't praise.\n"),
}
# 写法对照（v2 新写，两套按局号轮换）：一句都不许和设计页 §8 样稿、§9 定标集重合（测试钉住 4 字以上的公共短语），不放「菩萨」这类旧黑话。
# 左边只写成说法，不写具体数：数据刚好对上时模型会整句照搬
# 第三次真跑（01-02）：copied_rate 10.2%，照抄的主要是开头 / 收尾示范（open 39、close 27、收尾 9）。开头收尾只有 8 个字，给什么示范都是整句照搬，
# 轮换池子也只是换一句照抄 → 不给开头 / 收尾示范，只在规则 6 里写要求（贴着这一局、不套现成的句子）。
CONTRAST_HEAD = {"zh": "写法对照（✗ 是不要的，✓ 是要的味道；学怎么从数据想到这句，✓ 的原词一个也别用）：\n",
                 "en": "Before / after (✗ = don't, ✓ = the flavour; learn how the fact turns into the line, don't reuse the words):\n"}
CONTRAST = {
    "zh": (
        ("夸｜中间的人，击杀多死得少 ✗ 表现非常出色，值得肯定。 ✓ 薇恩头拿了一串，倒下的次数一只手数得过来。\n"
         "轻损｜中间的人，数据平平 ✗ 打得还行，继续努力。 ✓ 蔚的数据像天气预报，多云，没什么可说的。\n"
         "夸｜最强，输出第一 ✗ 他是本场的核心，发挥稳定。 ✓ 烬这局每一枪都算利息。对面的脆皮排着队来还贷。\n"
         "毒舌｜最坑，死得最多 ✗ 死亡偏多，多看看小地图。 ✓ 卡萨丁进场像上班打卡，一天打了七回。黑白屏幕比他在场上的时间还长。\n"
         "挂机 ✓ 塞恩这局是个摆件，摆在泉水里。\n"),
        ("夸｜中间的人，助攻多 ✗ 团队意识出色，功不可没。 ✓ 娜美的助攻记了一长串，头全写在别人名下。\n"
         "轻损｜中间的人，赢了没出力 ✗ 虽然数据一般，但也有贡献。 ✓ 瑟提这局是乘客，坐得挺稳。\n"
         "夸｜最强，死得最少 ✗ 生存能力很强，令人印象深刻。 ✓ 阿木木一局下来几乎没躺过，对面的刀全砍在棉花上。\n"
         "毒舌｜最坑，输出垫底 ✗ 输出不足，还需努力。 ✓ 泽丽的子弹是橡皮做的，打谁都像挠痒。对面站着让她打都不会掉血。\n"
         "挂机 ✓ 奎因这局只有头像在线。\n"),
    ),
    "en": (
        ("praise｜middle, lots of kills ✗ Outstanding performance, well played. ✓ Vayne stacked kills and barely visited the grey screen.\n"
         "tease｜middle, flat numbers ✗ Solid game, keep it up. ✓ Vi's stat line reads like a weather report: cloudy, nothing to add.\n"
         "praise｜best, top damage ✗ A true carry, remarkable game. ✓ Jhin charged interest on every shot. The squishies lined up to pay.\n"
         "roast｜worst, most deaths ✗ Too many deaths, watch your positioning. ✓ Kassadin clocked in seven times. He spent more time on the "
         "respawn timer than on the map.\n"
         "afk ✓ Sion was furniture this game, parked in the fountain.\n"),
        ("praise｜middle, lots of assists ✗ Great teamwork, key contribution. ✓ Nami's assists ran long; the kills went to everyone else.\n"
         "tease｜middle, won without doing much ✗ Decent game overall. ✓ Sett was a passenger. Comfy seat, too.\n"
         "praise｜best, fewest deaths ✗ Impressive survivability. ✓ Amumu barely lay down all game. Their swords hit cotton.\n"
         "roast｜worst, least damage ✗ Damage was lacking. ✓ Zeri's bullets were rubber. They could stand still and not lose a sliver.\n"
         "afk ✓ Quinn's profile picture played this one.\n"),
    ),
}


def contrast(lang: str, seed) -> str:
    lg = "zh" if lang == "zh" else "en"
    sets = CONTRAST[lg]
    return CONTRAST_HEAD[lg] + sets[zlib.crc32(str(seed if seed is not None else "").encode("utf-8")) % len(sets)]


def examples_all(lang: str) -> str:
    """两套写法对照的全部文字（测试：不许和定标集 / 样稿重合；评测：copied_rate）。"""
    return "".join(CONTRAST["zh" if lang == "zh" else "en"])


PROFANITY_RULE = {"zh": "；可以（不是必须）用「卧槽」「我靠」「妈的」当感叹：只能单独成句或后面紧跟逗号，后面不能直接接人；"
                         "整局最多 3 个，每人最多 1 个；别的脏字一个都不许",
                  "en": " Exception: you may (not must) use 'damn', 'damn it', 'holy shit', 'oh shit' or 'what the hell' as an "
                        "exclamation on its own, followed by a comma or '!' and never aimed at anyone ('damn you', 'holy shit he ...' are out); "
                        "at most 3 per game and 1 per player; no other swearing, and never 'crap' or 'hell' elsewhere."}

SYSTEM = {
    "zh": ("{persona}\n"
           "这局刚打完，你在语音里挨个点评我们这一队，会直接用语音念出来。只输出 JSON，格式：\n"
           "{fmt}\n"
           "规则：\n"
           "1. 每人一个键 pN，编号就是念的顺序（已经排好：中间的人、最强、最坑、挂机），照着写，别调换。每个 pN 再给一句备选 pNb：换个角度的一句，不是换个词。\n"
           "2. 每个 pN 的第一句必须点到这个人：用给出的称呼、英雄名，或者你有把握的英雄外号；不许用「他」「她」「这位」起头。后面的句子可以用「他」。\n"
           "3. 句数和长度是硬规定，超了会被删句或整段作废：标了「压轴」的人写 2～3 句（只写 1 句算没写完），合计不超过 {top} 字："
           "第一句点名带事实，第二句定性，第三句给画面或反转；第三句写不出贴着事实的画面就别写，2 句也算完整；"
           "其余每人 1 句，不超过 {mid} 字；挂机的人 1 句，不超过 {afk} 字；open 给整局定性 1 句、close 收尾 1 句，各不超过 {edge} 字。"
           "全段合计不超过 {chars} 个汉字（约 {sec} 秒，硬上限 {max_sec} 秒）。宁可短、别写长：短句才狠。\n"
           "4. 要狠，每一句都要同时有这三样：\n"
           "   - 一件这个人这局具体的事（击杀、死亡、助攻、他那一行给出的排名说法、称号、挂机），换个人就不成立；\n"
           "   - 明确的定性：好就说服、坏就说拉（白给、提款机、上供、躺赢、带飞这类），不许只报数据不表态；\n"
           "   - 画面或反转：比喻、反话、拿英雄身份或技能机制做反差，落点还是那件事。\n"
           "   损就损到底：不找补（不过、还行、也算、辛苦了），不鼓励、不安慰、不展望下一把。\n"
           "   每句都要有主语、是完整的一句话，不用省略号收尾；不许硬凑比喻，不许用生造的词组，读不通的句子宁可不写。\n"
           "5. 按每个人的「语气」说：\n{tone_guide}"
           "6. 事实从严：\n"
           "   - 数字只许说击杀、死亡、助攻，照给出的写；\n"
           "   - 排名只许用这个人自己那一行给出的排名说法，意思不许改，也不许自己推别的（没给的，比如补刀、治疗、推塔，一律不说）；"
           "「最强」不等于伤害最高：他那一行没写「伤害全队最高」，就不许说他伤害 / 输出最高；\n"
           "   - 「三杀」「四杀」「五杀」只表示连杀；说击杀个数用「X 个头」或「X 杀 Y 死」；\n"
           "   - 「打平」「不亏」「赚了」「血亏」「亏一条命」这种拿击杀和死亡算账的说法，只能按真实的击杀数和死亡数算；\n"
           "   - 「全队就他」「只有他」「一个人带」这类说法，只能给击杀和伤害都是全队唯一第一的人；\n"
           "   - open 和 close 不许说数字和排名；要贴着这一局写（赢还是输、赢得轻松还是输得难看、谁背谁躺），换一局就不成立的才算；不套现成的句子；\n"
           "   - 比喻随便用，但比喻背后的事要在给出的数据里；不许说数据里没有的具体事件：哪个技能中没中、救没救到人、谁杀了谁、哪一波团、人在哪。"
           "拿英雄身份和技能名打比方可以，落点要是给出的数据（伤害、死亡、助攻）。\n"
           "   - 「挂机」只说给标了挂机的人。\n"
           "   - 夸人时可以顺带损对面，但要写成主语清楚的句子：「对面被他…」「他把对面…」；不要用「对面说他…」「对面都笑他…」这种转述（会被当成在损他）。\n"
           "7. 不碰现实身份（地域、民族、性别、外貌、家人、疾病、年龄、职业），不叫人死或自残；损的是这局的操作，不是这个人。"
           "不说评分、分数。不许脏话{profanity}。\n"
           "8. 不许出现 AI 腔，比如：{ban}。{mode_rule}\n"
           "{contrast}"),
    "en": ("{persona}\n"
           "The game just ended. Go through our team one by one in voice chat; it will be read out loud. Output JSON only, in this shape:\n"
           "{fmt}\n"
           "Rules:\n"
           "1. One key pN per player. The numbering is the speaking order (already set: middle players, best, worst, AFK); keep it. "
           "Give each pN one alternate line pNb from a different angle, not a reworded copy.\n"
           "2. The first sentence of every pN must name that player: the given name, the champion, or a nickname you're sure of. "
           "Never start with he / she / they. Later sentences may use he / she.\n"
           "3. Sentence counts and lengths are hard limits; going over gets lines cut or the whole thing thrown out. Players marked "
           "'closer' get 2-3 sentences (1 sentence counts as unfinished), {top} words max in total: sentence one names "
           "them with a fact, two gives the verdict, three lands an image or a twist (skip the third if no image fits the facts; 2 sentences is complete); everyone else 1 sentence, {mid} words max; AFK players 1 "
           "sentence, {afk} words max; 'open' sums up the game and 'close' is a closing line, one sentence each, {edge} words max. "
           "The whole thing stays under {words} words (about {sec} seconds; hard cap {max_sec} seconds). Shorter beats longer: short "
           "lines hit harder.\n"
           "4. Be harsh. Every sentence needs all three: one concrete thing from this player's game (kills, deaths, assists, a ranking "
           "given on their own line, the title, AFK) so it wouldn't fit anyone else; a clear verdict (carried, fed, free gold, "
           "passenger), never just numbers with no opinion; and an image or a twist (metaphor, sarcasm, a contrast with the champion's "
           "identity or kit) that still lands on that fact. Roast all the way: no softening ('but', 'not bad', 'decent'), no "
           "encouragement, no comfort, no 'next game'. Every sentence has a subject and is a complete sentence, no trailing ellipsis; "
           "don't force a metaphor and don't make up word salad: if it doesn't read cleanly, leave it out.\n"
           "5. Match each player's tone:\n{tone_guide}"
           "6. Facts are strict:\n"
           "   - the only numbers allowed are kills, deaths and assists, exactly as given;\n"
           "   - use only the rankings given on that player's own line, with their meaning unchanged; never infer others (CS, healing, "
           "towers: don't). 'Best' doesn't mean most damage: no 'most damage' unless their line says so;\n"
           "   - 'triple kill' / 'quadra' / 'pentakill' only mean multi-kills; for kill counts say 'N kills' or 'N and M';\n"
           "   - trade talk ('broke even', 'down a life', 'in the green') must match the real kills and deaths;\n"
           "   - 'all him', 'one-man army', 'single-handedly' only for the player who is the unique team leader in both kills and damage;\n"
           "   - no numbers and no rankings in 'open' and 'close'; make them about this game (won or lost, easy or ugly, who carried whom) so they wouldn't fit another game; no stock lines;\n"
           "   - metaphors are fine as long as the fact behind them is in the data; never state events the data doesn't have: "
           "which skill hit or missed, who saved whom, who killed whom, which fight, where someone was. A champion or ability can be "
           "the image, but it must land on the given numbers.\n"
           "   - 'AFK' only for players marked AFK.\n"
           "   - When praising someone you may roast the enemy too, but keep the subject clear: 'he made the enemy …', 'the enemy got "
           "… by him'; never report what the enemy said about him ('the enemy called him …'), which reads as a roast of him.\n"
           "7. Keep it clean: no profanity, no slurs, nothing about real-world identity (race, gender, looks, family, where they're "
           "from, health, age, job), never tell anyone to die or hurt themselves. Roast the play, not the person. Never mention "
           "scores or ratings.{profanity}\n"
           "8. No AI-sounding phrases, e.g. {ban}.{mode_rule}\n"
           "{contrast}"),
}
ROLE_TAG = {"zh": {"mid": "", "best": "（压轴·最强）", "worst": "（压轴·最坑）", "afk": "（挂机）"},
            "en": {"mid": "", "best": " (closer: best)", "worst": " (closer: worst)", "afk": " (AFK)"}}
# 第 1 名的语气不是夸（惨败局里全队都差，第 1 名是轻损 / 毒舌）：别标「最强」，不然模型会去夸他（reviewer 第 1 轮）
ROLE_TAG_TOP = {"zh": "（压轴·本队第一）", "en": " (closer: team's top)"}


def _tag(r: dict, lg: str) -> str:
    if r["role"] == "best" and r["tone"] != "praise":
        return ROLE_TAG_TOP[lg]
    return ROLE_TAG[lg][r["role"]]


TONE_NAME = {"zh": {**AI.TONE_NAME["zh"], "afk": "挂机"}, "en": {**AI.TONE_NAME["en"], "afk": "afk"}}


def _fmt(rows: list) -> str:
    keys = []
    for r in rows:
        keys.append(f'"{r["id"]}": "…", "{r["id"]}b": "…"')
    return '{"open": "…", ' + ", ".join(keys) + ', "close": "…"}'


def prompt(rep, lang: str, recent: list | None = None, ro: dict | None = None, profanity: bool = True) -> tuple:
    """→ (system, user)。只带战报本来就公开的东西；排名只给说法，不给数值；不带分数、权重、基线。"""
    lg = "zh" if lang == "zh" else "en"
    ro = ro or roster(rep, lg)
    rows, prof = ro["rows"], ro["prof"]
    n = budget_units(rows, lg)
    cap = ROW_CAP[lg]
    nsent = len(rows) + 2 + sum(1 for r in rows if r["role"] in ("best", "worst"))
    sec = round(n / (VS.ZH_CPS if lg == "zh" else VS.EN_WPS) + 0.32 * nsent)
    system = SYSTEM[lg].format(persona=PERSONA[lg], fmt=_fmt(rows), sec=sec, chars=n, words=n, max_sec=int(AI_MAX_S),
                               top=cap["top"], mid=cap["mid"], afk=cap["afk"], edge=cap["edge"],
                               tone_guide=TONE_GUIDE[lg], ban=AI._ban_text(lg), mode_rule=AI.MODE_RULE[lg][prof].replace("10. ", "9. "),
                               profanity=PROFANITY_RULE[lg] if profanity else "", contrast=contrast(lg, getattr(rep, "game_id", "")))
    team_line = str((rep.team_comment or {}).get(lg) or "").strip() if not rep.win else ""
    if VS.has_score_words(team_line):
        team_line = ""
    place = VS._place_text(rep, lg) if prof == "arena" else ""
    if lg == "zh":
        lines = [f"模式：{AI.MODE_NAME[lg][prof]}", f"结果：{'赢了' if rep.win else '输了'}" + (f"（小队第 {place}）" if place else ""),
                 f"要点评 {len(rows)} 人，按念的顺序："]
        for r in rows:
            bits = [f"称呼：{r['call']}"] + ([f"英雄：{r['champ']}"] if r["champ"] and r["champ"] != r["call"] else []) + \
                   [f"语气：{TONE_NAME['zh'][r['tone']]}", f"限 {row_cap(r['role'], 'zh')} 字"]
            if r["afk"]:
                bits.append("全程挂机")
            else:
                bits.append(f"击杀/死亡/助攻：{r['k']}/{r['d']}/{r['a']}")
                if r["claims"]:
                    bits.append("排名：" + "、".join(r["claims"]))
                if r["title"]:
                    bits.append(f"称号：{r['title']}")
                if r["line"]:
                    bits.append(f"卡片：{r['line']}")
            lines.append(f"{r['id']}{_tag(r, 'zh')}. " + "；".join(bits))
        if team_line:
            lines.append(f"全队都打得差（战报里的全队一句：{team_line}），close 可以冲着全队。")
        if recent:
            lines.append("最近几局用过的开头，别重复：" + " / ".join(recent))
        lines.append("写这局的赛后语音点评（JSON）。")
    else:
        lines = [f"Mode: {AI.MODE_NAME[lg][prof]}", f"Result: {'win' if rep.win else 'loss'}" + (f" (squad finished {place})" if place else ""),
                 f"{len(rows)} players to cover, in speaking order:"]
        for r in rows:
            bits = [f"name: {r['call']}"] + ([f"champion: {r['champ']}"] if r["champ"] and r["champ"] != r["call"] else []) + \
                   [f"tone: {TONE_NAME['en'][r['tone']]}", f"max {row_cap(r['role'], 'en')} words"]
            if r["afk"]:
                bits.append("AFK the whole game")
            else:
                bits.append(f"kills/deaths/assists: {r['k']}/{r['d']}/{r['a']}")
                if r["claims"]:
                    bits.append("rankings: " + ", ".join(r["claims"]))
                if r["title"]:
                    bits.append(f"title: {r['title']}")
                if r["line"]:
                    bits.append(f"card: {r['line']}")
            lines.append(f"{r['id']}{_tag(r, 'en')}. " + "; ".join(bits))
        if team_line:
            lines.append(f"The whole team played badly (report's team line: {team_line}); 'close' can hit the whole team.")
        if recent:
            lines.append("Openings used in recent games, do not repeat: " + " / ".join(recent))
        lines.append("Write this game's post-game voice rundown (JSON).")
    return system, "\n".join(lines)


WHY = {
    "zh": {"numbers": "击杀 / 死亡 / 助攻和他的数据对不上：数字只能照给出的写",
           "rank": "排名说法说错了人、说反了，或者说了没给的排名：只用给出的排名说法",
           "convert": "「打平 / 不亏 / 赚 / 亏」算账和他的真实击杀、死亡对不上",
           "exclusive": "「全队就他 / 一个人带」只能给击杀和伤害都是唯一第一的人",
           "tone_dir": "语气方向不对：照给的语气写（夸的别损，轻损和毒舌别夸）",
           "tone_judge": "整体听起来和给的语气相反：照给的语气写",
           "first_name": "第一句没点到这个人：第一句要带他的称呼或英雄名",
           "sentences": "句数不够：标了压轴的人要写 2～3 句",
           "row_long": "太长了：照给出的字数上限写，宁可短",
           "fragment": "有半句话或太短的句子：每句都要有主语、是完整的一句话，不用省略号收尾",
           "garbled": "读不通：语法不完整或意思说不清，换成一句通顺的大白话",
           "vacuous": "一整行没有一件具体的事（他的数字、排名说法、称号都没有），是空话：至少用上一条他的素材",
           "facts": "和这局的数据矛盾（输赢、有没有英雄）",
           "champ": "提到了这局没有的英雄：只说给出的英雄",
           "mode": "不合这个模式的规矩",
           "score_words": "用了评分类的词",
           "lang": "语言不对",
           "profanity": "用了脏字",
           "markdown": "不要列表、标题、括号注释",
           "empty": "这一位没写",
           "afk_claim": "只有标了挂机的人才能说挂机",
           "bad_json_part": "这一位的 JSON 写坏了读不出来"},
    "en": {"numbers": "kills / deaths / assists don't match the data: use the given numbers only",
           "rank": "a team ranking was wrong, reversed, or not among the given ones: only use the given rankings",
           "convert": "the trade talk (broke even / down a life / in the green) doesn't match the real kills and deaths",
           "exclusive": "'all him / one-man army' is only for the unique team leader in kills and damage",
           "tone_dir": "wrong direction: follow the given tone (don't roast praise, don't praise tease / roast)",
           "tone_judge": "the line reads opposite to the given tone",
           "first_name": "the first sentence doesn't name the player",
           "sentences": "too few sentences: closers need 2-3",
           "row_long": "too long: stay under the given word limit, shorter is better",
           "fragment": "a fragment or a too-short sentence: every sentence needs a subject and must be complete, no trailing ellipsis",
           "garbled": "doesn't read: broken grammar or unclear meaning, rewrite it as one plain, clear sentence",
           "vacuous": "the whole line has no concrete fact (none of their numbers, rankings or title): empty talk, use at least one of their facts",
           "facts": "contradicts the game (result, champions)",
           "champ": "mentions a champion who wasn't in this game",
           "mode": "breaks this mode's rules",
           "score_words": "mentions scores or ratings",
           "lang": "wrong language",
           "profanity": "profanity",
           "markdown": "no lists, headings or stage directions",
           "empty": "this player is missing",
           "afk_claim": "only players marked AFK can be called AFK",
           "bad_json_part": "this player's JSON was broken"},
}


def materials(r: dict, lg: str) -> list:
    """空话（vacuous）重写时直接给这个人的 2 条素材：K/D/A，再加一条排名说法或称号（和语气一致的优先，roster 已排好）。只有数据，不带台词。"""
    kda = f"{r['k']}杀{r['d']}死{r['a']}助攻" if lg == "zh" else f"{r['k']}/{r['d']}/{r['a']}"
    second = (r.get("claims") or [""])[0] or r.get("title") or ""
    return [x for x in (kda, second) if x][:2]


def rewrite_prompt(system: str, user: str, bad: dict, lang: str, mats: dict | None = None) -> tuple:
    lg = "zh" if lang == "zh" else "en"
    why = WHY[lg]

    def one(k, v):
        t = why.get(v, v)
        m = (mats or {}).get(k) if v == "vacuous" else None
        if m:
            t += ("（素材：" + "；".join(m) + "）") if lg == "zh" else (" (facts: " + "; ".join(m) + ")")
        return f"{k}：{t}" if lg == "zh" else f"{k}: {t}"
    lines = [one(k, v) for k, v in bad.items()]
    keys = "、".join(bad) if lg == "zh" else ", ".join(bad)
    if lg == "zh":
        tail = ("\n\n上一版里这几位不能用：\n" + "\n".join(lines) +
                f"\n只重写 {keys}（键照旧、规则和句数照旧），不要备选，只输出这几个键的 JSON。")
    else:
        tail = ("\n\nThese players from the last version can't be used:\n" + "\n".join(lines) +
                f"\nRewrite only {keys} (same keys, same rules and sentence counts), no alternates, JSON with just these keys.")
    return system, user + tail


# ---------------------------------------------------------------- 解析
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S | re.I)
_ENTRY_RE = re.compile(r'"(open|close|p\d+b?)"\s*:\s*"((?:[^"\\]|\\.)*)"')


def _salvage(s: str):
    """整份 JSON 坏了：逐条捞 "p1": "…" 这样的条目（和 AI 短评 `ai_comments._salvage` 同一个思路，值是字符串）。"""
    out = {}
    for k, body in _ENTRY_RE.findall(s):
        try:
            out[k] = json.loads('"' + body + '"')
        except ValueError:
            continue
    if out:
        out["_salvaged"] = True
    return out or None


def parse(text) -> dict:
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
            d = None
        if d is None:
            d = _salvage(s)
    if not isinstance(d, dict):
        raise Fatal("text_bad_json")
    return {k: v for k, v in d.items() if k == "_salvaged" or isinstance(v, str)}


# ---------------------------------------------------------------- 小句归属（§4 开头）
def _find(text: str, ref: str, lg: str, start: int = 0) -> list:
    if not ref:
        return []
    if lg == "zh" and not re.search(r"[A-Za-z]", ref):
        return [(m.start(), m.end()) for m in re.finditer(re.escape(ref), text)]
    return [(m.start(), m.end()) for m in re.finditer(r"(?<![A-Za-z])" + re.escape(ref) + r"(?![A-Za-z])", text, re.I)]


def mentions(text: str, rows: list, lg: str, min_len: int = 2) -> list:
    """这段话点到了谁（行 id，按出现先后）：所有人的所有说法一起找，长的优先占位置（「小鱼人」不算「小鱼」）。
    min_len：中文说法至少几个字才算点到别人（单字英雄名「劫」「洛」在别的词里太常见；第一句点本人另算）。"""
    spans = []
    for r in rows:
        for ref in r["refs"]:
            if len(ref) < min_len:
                continue
            for a, b in _find(text, ref, lg):
                spans.append((b - a, a, b, r["id"]))
    spans.sort(key=lambda x: (-x[0], x[1]))
    taken, hits = [], []
    for _n, a, b, rid in spans:
        if any(a < y and x < b for x, y in taken):
            continue
        taken.append((a, b))
        hits.append((a, rid))
    out = []
    for _a, rid in sorted(hits):
        if rid not in out:
            out.append(rid)
    return out


FRAG_MIN = {"zh": 5, "en": 4}       # 一句里有效字（中文按字，英文按词）少于这么多 → 残句（fragment）
_ELLIPSIS_END = re.compile(r"(?:……|…|\.\.\.)\s*[\"'”’」]?\s*$")
_ZH_UNIT = re.compile(r"[\u3400-\u9fff0-9A-Za-z]")
_EN_WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?")


def fragment(text: str, lg: str, refs=()) -> bool:
    """残句（§4 N4，第 4 次真跑）：先去掉放行的感叹（「卧槽，」单独一句不算），再逐句看——
    以省略号收尾，或者中文有效字 < 5 / 英文 < 4 个词 → True。挂机行、开场、收尾同样查。
    例外：点名引子（「And Yasuo.」「Malphite, MVP.」，样稿 §8.4 就这么写）——短句里点到了本局某个人（refs），
    而且后面还有句子，不算太短；以省略号收尾的照算。"""
    t = strip_profanity(str(text or ""), lg)
    ss = sentences(t, lg)
    for i, se in enumerate(ss):
        if _ELLIPSIS_END.search(se):
            return True
        n = len(_ZH_UNIT.findall(se)) if lg == "zh" else len(_EN_WORD.findall(se))
        if n < FRAG_MIN[lg] and not (i < len(ss) - 1 and any(_find(se, ref, lg) for ref in refs if ref)):
            return True
    return False


def clauses(text: str, lg: str) -> list:
    rx = ZH_CLAUSE if lg == "zh" else EN_CLAUSE
    return [m.group(0).strip() for m in rx.finditer(text) if m.group(0).strip()]


def sentences(text: str, lg: str) -> list:
    rx = ZH_SENT if lg == "zh" else EN_SENT
    return [m.group(0).strip() for m in rx.finditer(str(text or "")) if m.group(0).strip()]


def owners(clause: str, own: str | None, rows: list, lg: str) -> list:
    """这个小句归谁：点到别的队友 → 那个（那几个）队友；本人和别人都点到 → 都算；谁都没点到 → 本人（open / close 没有本人 → []）。"""
    hit = mentions(clause, rows, lg)
    others = [h for h in hit if h != own]
    if not others:
        return [own] if own else []
    return ([own] if own in hit else []) + others


# ---------------------------------------------------------------- N3：排名 / 排他 / 换算说法（§4 N3）
_ZH_DIMS = (("damage", r"伤害|输出"), ("kills", r"击杀|人头|杀人"), ("assists", r"助攻"),
            ("deaths", r"死亡|阵亡|死得|死的次数|倒地次数"), ("taken", r"承伤|承受的?伤害|吃的伤害|扛的伤害"),
            ("gold", r"经济|金币"), ("vision", r"视野|插眼|眼位"))
_ZH_UNKNOWN = r"补刀|补兵|治疗量?|奶量|控制|推塔|拆塔|参团率?|经验|等级|治愈|护盾"
_ZH_SCOPE = r"(?:全队|全场|队里|队内|我们队|本队|小队里?|整队)"
_ZH_MAX = r"(?:最高|最多|第一|最大|比谁都(?:多|高|大))"
_ZH_MIN = r"(?:最低|最少|垫底|倒数第一|最后一名|比谁都(?:少|低))"
_GAP = r"[^，,；;。！？!?]{0,3}?"
_NEG_BEFORE_ZH = re.compile(r"(?:没|不|零|别|非|无)[^，,；;。！？!?]{0,1}$")


def _zh_rank_re():
    dims = "|".join(f"(?P<{d}>{rx})" for d, rx in _ZH_DIMS)
    a = rf"(?:{dims}){_GAP}(?P<scope1>{_ZH_SCOPE})?{_GAP}(?:(?P<max1>{_ZH_MAX})|(?P<min1>{_ZH_MIN}))"
    return re.compile(a)


_ZH_RANK = _zh_rank_re()
_ZH_RANK_PRE = re.compile(rf"(?P<scope>{_ZH_SCOPE}){_GAP}(?P<dim>" + "|".join(rx for _d, rx in _ZH_DIMS) +
                          rf"){_GAP}(?:(?P<max>{_ZH_MAX})|(?P<min>{_ZH_MIN}))")
# 倒装：「打出了全队最高的伤害」「全队第一的输出」「最多的助攻」（形容词在前、维度在后；reviewer 第 1 轮）
_ZH_RANK_POST = re.compile(rf"(?P<scope>{_ZH_SCOPE})?{_GAP}(?:(?P<max>最高|最多|第一(?![个次波回场局时把轮下手口])|最大)|(?P<min>最低|最少|倒数第一))的?{_GAP}(?P<dim>" +
                           "|".join(rx for _d, rx in _ZH_DIMS) + ")")
_ZH_UNKNOWN_RE = re.compile(rf"(?:{_ZH_UNKNOWN}){_GAP}{_ZH_SCOPE}?{_GAP}(?:{_ZH_MAX}|{_ZH_MIN})|{_ZH_SCOPE}{_GAP}(?:{_ZH_UNKNOWN}){_GAP}(?:{_ZH_MAX}|{_ZH_MIN})")
_ZH_DEATH_SUP = re.compile(r"死得(?:最多|最少)|(?:最能死|死最多|死最少)")
_ZH_ZERO = re.compile(r"一次(?:都|也)?没(?:死|倒)|没死过|零死亡|一次不死|不死之身")
_ZH_MULTI = re.compile(r"(?<![零一二两三四五六七八九十百\d])([三四五])杀(?!\s*[零一二两三四五六七八九十百\d]+\s*(?:死|次|倒|个|助))")
_ZH_MVP = re.compile(r"本局最佳|全场最佳|MVP", re.I)
_ZH_AFK = re.compile(r"挂机|挂了一整局|全程不在|人不在")
_ZH_EXCL = re.compile(r"全队就(?:他|她|靠他|靠她|ta)|只有(?:他|她)(?:在|一个)|全是(?:他|她)(?:的|打|拿)|一个人扛|一个人带|一个人背(?!锅)|"
                      r"(?:他|她)一个人(?:打|扛|带|拿|[Cc])|一个人打出来|一己之力|单核带")
_ZH_NUMCH = r"[零一二两三四五六七八九十\d]+"
_ZH_CONV = ((re.compile(rf"亏了?({_ZH_NUMCH})条命"), "lost_n"), (re.compile(rf"赚了?({_ZH_NUMCH})(?:个|条命|个头)"), "won_n"),
            (re.compile(r"打平|一换一|一命换一命|一个头换一条命|持平|扯平"), "even"), (re.compile(r"不亏|没亏"), "no_loss"),
            (re.compile(r"血赚|赚了|赚麻|小赚|净赚|赚"), "won"), (re.compile(r"血亏|亏了|亏麻|小亏|亏"), "lost"))
_ZH_KD_NEAR = re.compile(r"头|杀|死|倒|命")
_ZH_CONV_MASK = re.compile(r"多亏|幸亏|吃亏|亏你|亏他|亏她|亏得|赚足|赚钱")       # 「多亏了他」「十二个助攻赚足了存在感」不是换算（reviewer 第 1 轮）
_ZH_ENEMY = re.compile(r"对面|对手|敌方|对方|敌人")

_EN_DIMS = (("damage", r"damage|dmg"), ("kills", r"kills?"), ("assists", r"assists?"), ("deaths", r"deaths?|died"),
            ("taken", r"damage\s+taken|tanked"), ("gold", r"gold"), ("vision", r"vision"))
_EN_RANK = re.compile(r"\b(?P<sup>most|least|fewest|highest|lowest|best|worst|top|bottom)\s+(?:(?:team|squad)\s+)?"
                      r"(?P<dim>damage\s+taken|damage|dmg|kills?|assists?|deaths?|gold|vision)\b"
                      r"(?P<scope>\s+(?:on|in|of)\s+(?:the|our)\s+(?:team|squad|game|lobby))?", re.I)
_EN_UNKNOWN = re.compile(r"\b(?:most|least|fewest|highest|lowest|best|worst)\s+(?:cs|farm|healing|heals|cc|towers?|turrets?|"
                         r"kill\s+participation|xp|level)\b", re.I)
_EN_ZERO = re.compile(r"\b(?:zero|no)\s+deaths\b|\bdeathless\b|\bnever\s+died\b|\bdidn'?t\s+die\b|\bunkillable\b", re.I)
_EN_MULTI = re.compile(r"\b(triple|quadra|penta)(?:\s*-?\s*kills?)?\b", re.I)
_EN_MVP = re.compile(r"\bMVP\b")
_EN_AFK = re.compile(r"\bafk\b|away\s+from\s+(?:the\s+)?keyboard", re.I)
_EN_EXCL = re.compile(r"\ball\s+(?:him|her)\b|\bonly\s+(?:he|she)\s+(?:did|showed|fought|played)|\bone[- ]man\b|\bone[- ]woman\b|"
                      r"\bsingle[- ]handed(?:ly)?\b|\bby\s+(?:himself|herself)\b|\bsolo[- ]carr(?:y|ied)\b", re.I)
_EN_NUM = r"(a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
_EN_CONV = ((re.compile(rf"\bdown\s+{_EN_NUM}\s+li(?:fe|ves)\b", re.I), "lost_n"),
            (re.compile(rf"\bup\s+{_EN_NUM}\s+(?:li(?:fe|ves)|kills?)\b", re.I), "won_n"),
            (re.compile(r"\bbroke\s+even\b|\beven\s+trade\b|\bone[- ]for[- ]one\b|\btraded\s+even(?:ly)?\b", re.I), "even"),
            (re.compile(r"\bno\s+loss\b|\bdidn'?t\s+lose\s+(?:out|on\s+the\s+trade)\b", re.I), "no_loss"),
            (re.compile(r"\bin\s+the\s+green\b|\bnet\s+positive\b|\bwon\s+the\s+trade\b|\bprofit\w*\b", re.I), "won"),
            (re.compile(r"\bin\s+the\s+red\b|\bnet\s+negative\b|\blost\s+the\s+trade\b|\blosing\s+trade\b|\bbad\s+trade\b", re.I), "lost"))
_EN_KD_NEAR = re.compile(r"\bkills?\b|\bdeaths?\b|\bdied\b|\blives?\b|\b\d+\s+and\s+\d+\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|"
                         r"eleven|twelve|zero)\s+and\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|zero)\b", re.I)
_EN_ENEMY = re.compile(r"\b(?:they|their|them|enemy|enemies|opponents?)\b", re.I)
_EN_ENEMY_STRONG = re.compile(r"\b(?:enemy|enemies|opponents?|the\s+other\s+team|their\s+team|their\s+side)\b", re.I)
_EN_TOPPED = re.compile(r"\btop(?:ped|s)?\s+(?:the\s+)?(?:team'?s?\s+)?(?P<dim>damage|dmg|kills?|assists?|gold|vision)\s+"
                        r"(?:charts?|boards?|list|table|meter)", re.I)
# 小句本身已经在损人：排他说法不按「击杀伤害都是全队唯一第一」核对（reviewer 第 1 轮）
# 只收明确在损人的词：单字「背 / 送 / 拖」太宽（「一个人背着全队」「送对面回家」「拖着对面打」是排他说法；reviewer 第 2 轮）
_ZH_EXCL_NEG = re.compile(r"背锅|锅|在送|白送|送人头|送温暖|拖后腿|单机|白给|坑|菜|挂机|梦游|下饭")
_ZH_KILLS_LOOSE = re.compile(r"[零一二两三四五六七八九十\d]+个头|[零一二两三四五六七八九十\d]+杀")
_EN_EXCL_NEG = re.compile(r"\b(?:blame|fault|int(?:ing|ed)?|fed|throw\w*|fail\w*|afk)\b", re.I)
_EN_DIM_OF = {"damage": "damage", "dmg": "damage", "kill": "kills", "kills": "kills", "assist": "assists", "assists": "assists",
              "death": "deaths", "deaths": "deaths", "gold": "gold", "vision": "vision"}


def _n(s: str, lg: str) -> int | None:
    s = str(s or "").strip().lower()
    if lg == "zh":
        return int(s) if s.isdigit() else ai_numbers.zh_int(s)
    if s in ("a", "an"):
        return 1
    return int(s) if s.isdigit() else ai_numbers.en_int(s)


def claims(clause: str, lg: str, sent: str | None = None, kd: bool | None = None, they_self: bool = False, refs=()) -> list:
    """一个小句里的排名类说法 → [(类, 参数…)]。类：rank(dim, side, scope) / unknown / zero / multi(n) / mvp / afk / excl(dim) / conv(op, n)。
    只认封闭的说法表（§4 N3）；「最后是」「最离谱的是」「最坑」这类定性 / 转场不算。前面有否定（没 / 不 / 零…）的不算。
    换算说法（打平 / 亏…）：kd = 这一行里归本人的小句说到了击杀或死亡（整行，不只同一句；reviewer 第 1 轮）；
    不给 kd 就按同一句（sent）。这个小句在说对面时不算（「对面赚了」）。they_self：英文这一句点到了本人、又没有明确的对面词
    （enemy / opponents / their team），单数 they 就是本人（「Lee Sin went two and three and they broke even.」）。"""
    out = []
    sent = clause if sent is None else sent
    s = clause
    if lg == "zh":
        for m in _ZH_RANK.finditer(s):
            dim = next(d for d, _ in _ZH_DIMS if m.group(d))
            if _NEG_BEFORE_ZH.search(s[:m.start()]):
                continue
            out.append(("rank", dim, "max" if m.group("max1") else "min", "all" if m.group("scope1") == "全场" else "team"))
        for m in _ZH_RANK_PRE.finditer(s):
            dim = next(d for d, rx in _ZH_DIMS if re.fullmatch(rx, m.group("dim")))
            item = ("rank", dim, "max" if m.group("max") else "min", "all" if m.group("scope") == "全场" else "team")
            if item not in out:
                out.append(item)
        for m in _ZH_RANK_POST.finditer(s):
            if _NEG_BEFORE_ZH.search(s[:m.start()]):
                continue
            dim = next(d for d, rx in _ZH_DIMS if re.fullmatch(rx, m.group("dim")))
            item = ("rank", dim, "max" if m.group("max") else "min", "all" if m.group("scope") == "全场" else "team")
            if item not in out:
                out.append(item)
        for m in _ZH_DEATH_SUP.finditer(s):
            item = ("rank", "deaths", "max" if "多" in m.group(0) else "min", "team")
            if item not in out:
                out.append(item)
        if _ZH_UNKNOWN_RE.search(s):
            out.append(("unknown",))
        if _ZH_ZERO.search(s):
            out.append(("zero",))
        for m in _ZH_MULTI.finditer(s):
            out.append(("multi", {"三": 3, "四": 4, "五": 5}[m.group(1)]))
        if _ZH_MVP.search(s):
            out.append(("mvp",))
        for m in _ZH_AFK.finditer(s):
            if _about_enemy(s, m.start(), "zh", refs):   # 「对面跟挂机似的」说的是对面
                break
            if not _NEG_BEFORE_ZH.search(s[:m.start()]):
                out.append(("afk",))
                break
        if _ZH_EXCL.search(s) and not _ZH_EXCL_NEG.search(s):      # 「锅全是他的」「只有他在送」是损人，不是排他（reviewer 第 1 轮）
            dims = [d for d, rx in _ZH_DIMS if d in ("damage", "kills", "assists") and re.search(rx, s)] or \
                [d for d, rx in _ZH_DIMS if d in ("damage", "kills", "assists") and re.search(rx, sent)] or \
                (["kills"] if _ZH_KILLS_LOOSE.search(sent) else [])      # 「盲僧十八个头，一个人带着全队杀穿对面」按击杀查
            out.append(("excl", dims[0] if len(dims) == 1 else ""))
        if kd if kd is not None else bool(_ZH_KD_NEAR.search(sent)):
            sc = _ZH_CONV_MASK.sub("～～", s)
            for rx, op in _ZH_CONV:
                m = rx.search(sc)
                if m and _about_enemy(s, m.start(), "zh", refs):    # 「对面血亏」不核对；「对面都说瞎子打平」照核对（reviewer 第 3 轮）
                    break
                if m:
                    out.append(("conv", op, _n(m.group(1), lg) if m.groups() else None))
                    break
        return out
    for m in _EN_RANK.finditer(s):
        sup, dim = m.group("sup").lower(), re.sub(r"\s+", " ", m.group("dim").lower())
        dim = "taken" if dim == "damage taken" else _EN_DIM_OF.get(dim, dim)
        side = "max" if sup in ("most", "highest", "top") or (sup == "best" and dim == "vision") else "min"
        if sup in ("best", "worst") and dim != "vision":
            side = "max" if (sup == "best") == (dim != "deaths") else "min"
        if re.search(r"\b(?:not|no|never)\s+(?:the\s+)?$", s[:m.start()], re.I):
            continue
        out.append(("rank", dim, side, "all" if (m.group("scope") or "").strip().endswith(("game", "lobby")) else "team"))
    if _EN_UNKNOWN.search(s):
        out.append(("unknown",))
    if _EN_ZERO.search(s):
        out.append(("zero",))
    for m in _EN_MULTI.finditer(s):
        out.append(("multi", {"triple": 3, "quadra": 4, "penta": 5}[m.group(1).lower()]))
    if _EN_MVP.search(s):
        out.append(("mvp",))
    m = _EN_AFK.search(s)
    if m and not _about_enemy(s, m.start(), "en", refs) and not re.search(r"\b(?:not|no|never)\s+$", s[:m.start()], re.I):
        out.append(("afk",))
    m = _EN_TOPPED.search(s)
    if m and not re.search(r"\b(?:not|no|never)\s+$", s[:m.start()], re.I):
        dim = _EN_DIM_OF.get(m.group("dim").lower(), m.group("dim").lower())
        if ("rank", dim, "max", "team") not in out:
            out.append(("rank", dim, "max", "team"))
    if _EN_EXCL.search(s) and not _EN_EXCL_NEG.search(s):
        dims = [d for d, rx in (("damage", r"damage"), ("kills", r"kills?"), ("assists", r"assists?")) if re.search(r"\b" + rx + r"\b", s, re.I)]
        out.append(("excl", dims[0] if len(dims) == 1 else ""))
    weak_they = not they_self and re.search(r"\b(?:they|their|them)\b", s, re.I)
    if not weak_they and (kd if kd is not None else bool(_EN_KD_NEAR.search(sent))):
        for rx, op in _EN_CONV:
            m = rx.search(s)
            if m and _about_enemy(s, m.start(), "en", refs):
                break
            if m:
                out.append(("conv", op, _n(m.group(1), lg) if m.groups() else None))
                break
    return out


def claim_ok(c: tuple, p, ro: dict) -> str:
    """一条说法对这个人成不成立 → ""（成立）或原因码（rank / exclusive / convert / afk_claim）。"""
    t = ro["table"]
    kind = c[0]
    if kind == "rank":
        _k, dim, side, scope = c
        if scope == "all":
            pool = [q for q in ro["all"] if not getattr(q, "afk", False)]
            if dim in SR_ONLY and ro["prof"] != "sr" or len(pool) < 2:
                return "rank"
            vals = [_val(q, dim) for q in pool]
            hi, lo = max(vals), min(vals)
            if hi == lo:
                return "rank"
            return "" if _val(p, dim) == (hi if side == "max" else lo) else "rank"
        if dim not in t["dims"]:
            return "rank"
        return "" if p.key in t[side].get(dim, ()) else "rank"
    if kind == "unknown":
        return "rank"
    if kind == "zero":
        return "" if int(p.deaths or 0) == 0 and not getattr(p, "afk", False) else "rank"
    if kind == "multi":
        n = c[1]
        have = {3: int(p.triples or 0) + int(p.quadras or 0) + int(p.pentas or 0), 4: int(p.quadras or 0) + int(p.pentas or 0),
                5: int(p.pentas or 0)}[n]
        return "" if have > 0 else "rank"
    if kind == "mvp":
        return "" if getattr(p, "mvp", False) else "rank"
    if kind == "afk":
        return "" if getattr(p, "afk", False) else "afk_claim"
    if kind == "excl":
        dims = [c[1]] if c[1] else ["kills", "damage"]
        return "" if all(t["umax"].get(d) == p.key for d in dims) else "exclusive"
    if kind == "conv":
        k, d = int(p.kills or 0), int(p.deaths or 0)
        op, n = c[1], c[2]
        ok = {"even": k == d, "no_loss": k >= d, "won": k > d, "lost": k < d,
              "lost_n": n is not None and d - k == n, "won_n": n is not None and k - d == n}[op]
        return "" if ok else "convert"
    return ""


def claim_dir(c: tuple) -> int:
    """排名说法带的褒贬方向（N2 词表层用）：+1 / -1 / 0。"""
    if c[0] == "rank":
        return DIR[(c[1], c[2])]
    if c[0] in ("zero", "multi", "mvp", "excl"):
        return 1
    if c[0] == "afk":
        return -1
    return 0


# ---------------------------------------------------------------- N2：褒贬方向的词表层（§4 N2）
_NEG_ZH = re.compile(r"白给|送温暖|提款机|梦游|下饭|拖后腿|拖了[^，,；;。！？!?]{0,4}后腿|后腿|稀烂|挂机|单机|描边|最坑|(?<!被)坑(?!位|道|底)|"
                    r"小菜鸡|(?<![上切小])菜(?!单|鸟驿站|谱|一碟)")
# 「队友把她坑惨了」「被队友坑成这样」：被坑的是本人。只认紧挨着的（被 / 把她 后面最多 4 个字就是坑；「被对面打爆还在坑队友」照算）
_PASSIVE_ZH = re.compile(r"(?:被|把(?:他|她|ta|TA)|给(?:他|她))[^，,；;。！？!?还又也在]{0,4}$")
# 「最稳 / 比谁都稳」：同一小句已经在损人（或说的是送、复活读秒）就不算夸（「送得比谁都稳」「节奏最稳的提款机」；reviewer 第 2 轮）
_STABLE_ZH = re.compile(r"最稳|比谁都稳")
_STABLE_NEG_ZH = re.compile(r"送|复活|读秒|黑屏|泉水|躺")
_PASSIVE_EN = re.compile(r"\b(?:got|get|gets|getting|was|were|being|be)\s+$", re.I)
_POS_ZH = re.compile(r"带飞|大腿|C了|(?:真|很|太|最)的?C(?![A-Za-z位])|最稳|比谁都稳|(?<![A-Za-z])carry(?![A-Za-z])|没(?:他|她)打不了|没(?:他|她)这局打不了", re.I)
_WORST_ZH = re.compile(r"白给|送温暖|提款机|最坑|下饭")
_NEG_EN = re.compile(r"\b(?:int|inting|inted|fed\s+them|free\s+gold|ATM|afk|single-player|useless|gapped)\b", re.I)
_POS_EN = re.compile(r"\b(?:carried|hard\s+carry|hard-carried|MVP)\b", re.I)
_WORST_EN = re.compile(r"\b(?:int|inting|inted|free\s+gold|ATM)\b", re.I)
_NEGATE_EN = re.compile(r"\b(?:not|no|never|didn'?t|wasn'?t|isn'?t|don'?t)\s+(?:\w+\s+)?$", re.I)


_ZH_ENEMY_RX = r"(?:对面|对手|敌方|对方|敌人)"
_ZH_REPORT = re.compile(r"说|叫|笑|认为|觉得|当|看作|看成|以为|眼里|心里|看来|称|骂|嫌|拿")
_EN_SELF_PRON = r"he|she|him|her|his|hers"
_EN_REPORT = re.compile(r"\b(?:call\w*|nam\w*|said|say\w*|treat\w*|farm\w*|us(?:e|ed|ing)|thought|think\w*|saw|see\w*|label\w*|laugh\w*)\b", re.I)


def _self_rx(refs, lg: str) -> str:
    refs = [r for r in (refs or ()) if r and (lg != "zh" or len(r) >= 2)]
    alts = sorted({re.escape(r) for r in refs}, key=len, reverse=True)
    if lg == "zh":
        return "(?:" + "|".join(["他自己", "她自己", "自己", "他", "她"] + alts) + ")"      # 「也把自己打成了提款机」（reviewer 第 5 轮）
    return r"(?<![A-Za-z])(?:" + "|".join(["himself", "herself", _EN_SELF_PRON] + alts) + r")(?![A-Za-z])"


_ZH_REL = r"(?:(?:被|给|让|见(?:了|到)?|(?:碰|遇|撞)(?:了|到|上|见)?|看(?:到|见)|对上|面对|往|没|比|成了|追着?|冲(?:到|着|向)?|扑(?:向|到)?)" \
          r"[^，,；;。！？!?]{{0,2}}?{me}|(?:站|站在|在|挡在)?{me}(?:面前|眼里|手里|手下|跟前|脸上))"
_ZH_ANYONE = re.compile(r"(?:打|踢|杀|抓|碰|撞|追|砍|秒|揍|锤|摸|点)(?:到|了)?(?:谁|哪个)+谁")   # 「踢谁谁白给」：说的是被踢的对面
_ZH_HIT = r"(?:把|打|揍|虐|锤|追着|按着|压着|吊着|打得|杀得|踢得|揍得|锤得|虐得|打到|杀到|让)"
_ZH_OBJ_BEFORE = re.compile(r"(?:被|给|跟|和|帮|替|向|为|是|就是|成了|变成|当了|当|像|如)[^，,；;。！？!?]{0,1}$")
_EN_ENEMY_LAST = re.compile(r"\b(?:enem(?:y|ies)|opponents?|the\s+other\s+team|their\s+(?:whole\s+)?(?:team|side|squad|backline|frontline|"
                            r"jungler|carry|support|mid(?:\s+laner)?|top(?:\s+laner)?|bot(?:\s+lane)?|adc|five))\b", re.I)
_EN_OBJ_BEFORE = re.compile(r"\b(?:to|for|by|from|with|like|gave|give|gives|fed|feeds|handed|was|is|became|as)\s+(?:the\s+|their\s+)?(?:whole\s+)?$", re.I)


_ZH_ENEMY_SELF = re.compile(r"((?:对面|对手|敌方|对方|敌人|＿＿)[^，,；;。！？!?他她]{0,4}?)自己")


def _mask_enemy_self(s: str, lg: str) -> str:
    """「对面自己先梦游了」「对面C位自己把自己送成了提款机」：跟在对面说法后面的「自己」说的是对面，换成等长的「＿＿」，
    不再当本人（reviewer 第 6 轮）。一直换到不变，「自己把自己」的第二个也跟着换掉。"""
    if lg != "zh":
        return s
    while True:
        t = _ZH_ENEMY_SELF.sub(lambda m: m.group(1) + "＿＿", s)
        if t == s:
            return s
        s = t


def _strong_enemy_end(before: str, lg: str, me: str) -> int:
    """英文规则 1 命中处的结尾（没命中 → -1）：命中之后本人又出现在负面词前面（and he … himself）→ 改算本人（reviewer 第 6 轮）。"""
    best = -1
    for rx in (rf"{me}\s+(?:\w+\s+){{0,2}}?(?:made|makes|turned|turns|left|leaves|kept|keeps|had|has|hit|hits|smashed|smashes|crushed|crushes|"
               r"flattened|bullied|kicked|stomped|ran\s+over|rolled\s+over)\s+(?:the\s+)?(?:whole\s+)?(?:enem(?:y|ies)|opponents?|other\s+team|their\s+(?:whole\s+)?team)",
               rf"(?:enem(?:y|ies)|opponents?|their\s+(?:whole\s+)?team)\b[^,;.!?]{{0,40}}?\b(?:against|for|around|near|before|facing|met|meeting|saw|seeing)\s+{me}\s*$",
               rf"(?:enem(?:y|ies)|opponents?|their\s+(?:whole\s+)?team)\s+(?:\w+\s+){{0,2}}?(?:fed|chased|fought|faced|met|dove|jumped|attacked|ran\s+into|walked\s+into)\s+{me}\b",
               rf"(?:enem(?:y|ies)|opponents?)\s+{me}\s+(?:touched|hit|met|caught|found|jumped|ulted|landed\s+on)\b"):
        for m in re.finditer(rx, before, re.I):
            best = max(best, m.end())
    return best


def _strong_enemy(before: str, lg: str, me: str) -> bool:
    """规则 1：对面做主语、本人在介词 / 宾语位置（「对面碰到他」「对面在他面前」「没他能打」），或本人（可省掉）打对面
    （「他把对面…」「打得对面…」「他打对面…」），或「对面的野区成了他的…」。这种写法下一个没点人的小句可以沿用（§N2，reviewer 第 4 轮）。"""
    if lg == "zh":
        rel = _ZH_REL.replace("{{0,2}}", "{0,2}").replace("{me}", me)
        m = re.search(rf"{_ZH_ENEMY_RX}([^，,；;。！？!?]{{0,8}}?){rel}", before)
        if m and _ZH_REPORT.search(m.group(1)):
            m = None                           # 「对面说遇到他…」：转述
        return bool(m or
                    re.search(rf"(?:{me}[^，,；;。！？!?]{{0,3}}?|^[^，,；;。！？!?]{{0,2}}){_ZH_HIT}[^，,；;。！？!?]{{0,2}}?{_ZH_ENEMY_RX}", before))
    return _strong_enemy_end(before, lg, me) >= 0


def _about_enemy(clause: str, start: int, lg: str, refs=()) -> bool:
    """clause[start:] 处的负面词 / 挂机说法 / 换算说法，说的是不是对面（是 → 不算本人的）。默认算本人（reviewer 第 3 轮）；
    reviewer 第 4 轮起按「最后一个对面到这个词之间」看：
      1. 规则 1（`_strong_enemy`）：对面做主语、本人在介词或宾语位置，或本人打对面 → 对面；
      2. 对面在这个词前面，中间没有本人、没有「说 / 叫 / 笑 / 认为 / 当 / 眼里」这类转述，对面前面也不是「被 / 给 / 跟 / 是 / 成了」
         （对面不是主语），也不是「对面的」直接接这个词 → 对面（「对面菜到他都不好意思打」「对面提款机似的往她枪口上撞」
         「The enemy backline was useless against him」）；
      3. 这个词后面是「就是 / 是 + 本人」（「对面提款机就是他」）→ 本人。
    其余（「对面都说盲僧菜」「对面把瞎子当成提款机」「Enemies called Malphite useless」、分不清的）一律算本人。"""
    clause = _mask_enemy_self(clause, lg)
    before = clause[:start]
    after = clause[start:]
    me = _self_rx(refs, lg)
    if lg == "zh":
        if _ZH_ANYONE.search(before) and not re.search(me, before[_ZH_ANYONE.search(before).end():]):
            return True
        es = list(re.finditer(_ZH_ENEMY_RX, before))
        if not es:
            return False
        if re.search(rf"^[^，,；;。！？!?]{{0,8}}?(?:就是|正是|是|叫|说的是|指的是){me}", after):
            return False
        if _strong_enemy(before, lg, me):
            return True
        e = es[-1]
        seg = before[e.end():]
        if _ZH_OBJ_BEFORE.search(before[:e.start()]):
            return False                       # 「被对面打爆」「给对面送温暖」「他是对面提款机」：对面不是主语
        own = re.match(rf"^(.*?)(?:就是|是|成了|变成了?)?{me}的$", seg)
        if own and own.group(1) and not re.search(me, own.group(1)) and not _ZH_REPORT.search(own.group(1)):
            return True                        # 「对面上单就是他的提款机」：「他的」是所属，说的是对面（reviewer 第 6 轮）
        if re.search(me, seg) or _ZH_REPORT.search(seg) or seg == "的":
            return False
        return True
    es = list(_EN_ENEMY_LAST.finditer(before))
    if not es:
        return False
    if re.search(rf"^[^,;.!?]{{0,30}}?\b(?:was|is|were|meant|means)\s+{me}", after, re.I):
        return False
    end = _strong_enemy_end(before, lg, me)
    if end >= 0:
        return not re.search(me, before[end:], re.I)   # 「The enemy chased him and he … himself」：本人又出现 → 本人
    e = es[-1]
    seg = before[e.end():]
    if _EN_OBJ_BEFORE.search(before[:e.start()]):
        return False
    if re.search(me, seg, re.I) or _EN_REPORT.search(seg):
        return False
    return True


def _lex(clause: str, lg: str, rx, refs=(), carry: bool = False) -> list:
    out = []
    for m in rx.finditer(clause):
        before = clause[:m.start()]
        if (_NEG_BEFORE_ZH if lg == "zh" else _NEGATE_EN).search(before):
            continue
        if lg == "zh" and m.group(0) == "坑" and _PASSIVE_ZH.search(before):
            continue
        if rx is not _POS_ZH and rx is not _POS_EN and (carry or _about_enemy(clause, m.start(), lg, refs)):
            continue                          # 负面词说的是对面（「对面下路全在梦游」「对面被他打成提款机」）
        if rx is _POS_ZH and _STABLE_ZH.fullmatch(m.group(0)) and (_NEG_ZH.search(clause) or _STABLE_NEG_ZH.search(clause)):
            continue
        out.append(m.group(0))
    return out


_ZH_ENEMY_DOWN = re.compile(r"被|哪个|谁|纸糊|送|找不着北|怀疑人生|懵|排队|轮流|＿＿|撞上|冲上|上门")   # ＿＿ = 对面自己（_mask_enemy_self）
_EN_OTHER_NOUN = re.compile(r"\b(?i:the|a|an|our|my|this|that|your)\s+(?!(?i:enem|opponent|other\s+team))[A-Za-z]+|(?<=\s)[A-Z][a-z]+")


def carries_enemy(prev: str | None, clause: str, lg: str, refs=()) -> bool:
    """上一个小句（同一句里）按规则 1 说的是对面（「对面遇上他」「打得对面怀疑人生」「没他能打」），这个小句又没点任何人、
    也没提对面 → 这个小句的负面词沿用「说的是对面」（「…，梦游了一整局」「…，一个个白给」；reviewer 第 4 轮）。"""
    if not prev:
        return False
    me = _self_rx(refs, lg)
    prev, clause = _mask_enemy_self(prev, lg), _mask_enemy_self(clause, lg)
    enemy = _ZH_ENEMY if lg == "zh" else _EN_ENEMY_LAST
    if enemy.search(clause) or re.search(me, clause, 0 if lg == "zh" else re.I):
        return False
    if lg == "en" and _EN_OTHER_NOUN.search(clause.strip()):
        return False                          # 「then the rock was useless」：别的名词分不清是谁，宁可算本人（reviewer 第 6 轮）
    if lg == "zh" and re.match(rf"^\s*{_ZH_ENEMY_RX}", prev) and not re.search(me, prev) and not _ZH_REPORT.search(prev) and \
            (_NEG_ZH.search(prev) or _WORST_ZH.search(prev) or _ZH_ENEMY_DOWN.search(prev)):
        return True                           # 上一小句以对面开头、没点本人、本身在损对面（「对面五个轮流来送，送温暖都得排号」
        #                                       「对面中单被踢得找不着北，一整局梦游」；reviewer 第 6 轮）。「对面下路很凶，白给了一整局」
        #                                       上一句在说对面强，下一句多半换了主语：不沿用，宁可算本人
    return _strong_enemy(prev, lg, me)


def lexicon_dir(clause: str, lg: str, cl: list, refs=(), carry: bool = False) -> tuple:
    """→ (正面的词 / 说法, 负面的, 最坑那一档的)。cl = 这个小句里的排名类说法（带方向）。refs = 本人的说法（判断负面词说的是谁）。
    carry = `carries_enemy` 为真：负面词都算对面的。"""
    pos = _lex(clause, lg, _POS_ZH if lg == "zh" else _POS_EN, refs)
    neg = _lex(clause, lg, _NEG_ZH if lg == "zh" else _NEG_EN, refs, carry)
    worst = _lex(clause, lg, _WORST_ZH if lg == "zh" else _WORST_EN, refs, carry)
    if lg == "en":                            # 被动的 got carried 是损人（reviewer 第 1 轮）
        for m in re.finditer(r"\bcarried\b", clause, re.I):
            if _PASSIVE_EN.search(clause[:m.start()]) and "carried" in [x.lower() for x in pos]:
                pos.remove(next(x for x in pos if x.lower() == "carried"))
                neg.append("got carried")
    for c in cl:
        d = claim_dir(c)
        if d > 0 and c[0] != "mvp":           # MVP 已经在正面词里（英文）；中文「本局最佳」算正面
            pos.append(c[0])
        elif d > 0 and lg == "zh":
            pos.append("mvp")
        elif d < 0 and c[0] != "afk":         # 「挂机」已经是负面词
            neg.append(c[0])
    return pos, neg, worst


def dir_bad(tone: str, pos: list, neg: list, worst: list) -> bool:
    if tone == "praise":
        return bool(neg)
    if tone == "tease":
        return bool(pos or worst)
    return bool(pos)                          # 毒舌 / 挂机


# ---------------------------------------------------------------- 逐行校验
# 放行的精确写法（§7 v5）：只当感叹，后面紧跟标点 / 结尾；英文还要在句首或标点后，词中间只许一个空格。
# 放行表以外的（变体「卧 槽」「我草」「Dammit」「WTF」「Holy sh*t」「badass」、牛逼、后面直接接人的）都由 `ai_blocklist.light_swear` 认出来。
_PROF_OK = re.compile(r"(卧槽|我靠|(?<![星奶龙老姨舅姑婆大后亲妈他其吉你])妈的)(?=[，,。！!？?…~～、]|$)")
_PROF_EN_OK = re.compile(r"(?:(?<=^)|(?<=[.!?,;:…] )|(?<=[.!?,;:…]))\s?(damn it|damn|holy shit|oh shit|what the hell)"
                         r"(?=[,!.…]|$)", re.I)
PROF_MAX_LINE = 1                    # 每人一行最多 1 个感叹（§7 v5）
PROF_MAX_GAME = 3                    # 每局最多 3 个；超了后面的那几行去掉感叹（`cap_profanity`）


def _prof_ok_rx(lg: str):
    return _PROF_OK if lg == "zh" else _PROF_EN_OK


def profanity(text: str, allow: bool, lg: str = "zh", names=()) -> tuple:
    """语音专用的粗口（§7）：→ (这一行要不要作废, 遮掉允许的感叹之后的文字，给敏感词表查)。**先遮后查**：放行的那几处按精确写法
    遮掉，剩下的文字先规整（「卧 槽」「sh*t」）再查轻度粗口表（`ai_blocklist.light_swear`，含变体）；还有 → 这一行作废。
    敏感词表（`ai_blocklist.hit`）由调用方拿遮过的文字查，命中整段退回。
    allow = 开关 `ai_voice_profanity`（§7 v5 起默认开）：中文放行单独成句或接标点的「卧槽 / 我靠 / 妈的」，英文放行 damn、damn it、
    holy shit、oh shit、what the hell（句首或标点后、后面紧跟逗号 / 叹号 / 句号）。一行超过 PROF_MAX_LINE 个也作废。
    关着：这些词出现就作废。短评不走这里（`ai_comments.check` 用同一张 light_swear 表一律拦）。"""
    s = str(text or "")
    if not allow:
        return bool(ai_blocklist.light_swear(s, names)), s
    ok = _prof_ok_rx(lg)
    n = len(ok.findall(s))
    rest = ok.sub("，" if lg == "zh" else ",", s)
    return bool(ai_blocklist.light_swear(rest, names)) or n > PROF_MAX_LINE, rest


def prof_count(text: str, lg: str) -> int:
    return len(_prof_ok_rx(lg).findall(str(text or "")))


_ZH_END = "。！？!?…"
_EN_END = ".!?…"


def _tidy_punct(s: str, lg: str) -> str:
    """删掉感叹以后整理标点：连着的标点并成一个（有句末标点就留第一个句末标点，否则留逗号），去掉句首标点。
    「倒，，躺赢」→「倒，躺赢」；「头，。」→「头。」；「最佳。！对面」→「最佳。对面」（reviewer 第 5 轮）。"""
    if lg == "zh":
        def one(m):
            run = m.group(0)
            end = next((c for c in run if c in _ZH_END), "")
            return end or "，"
        s = re.sub(r"[，,。！？!?、…~～\s\u3000]*[，,。！？!?、…~～][，,。！？!?、…~～\s\u3000]*", one, s)
        return re.sub(r"^[，,。！？!?、…~～\s]+", "", s).strip()

    def one_en(m):
        run = m.group(0)
        end = next((c for c in run if c in _EN_END), "")
        return (end or ",") + " "
    s = re.sub(r"(?<!\d)[\s,;.!?…]*[,;.!?…][\s,;.!?…]*(?!\d)", one_en, s)
    s = re.sub(r"^[\s,;.!?…]+", "", s).strip()
    if s:
        s = s[0].upper() + s[1:]
        s = re.sub(r"([.!?…]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), s)
    return s


def strip_profanity(text: str, lg: str) -> str:
    """去掉这一行里放行的感叹，再整理标点（`_tidy_punct`）。去掉后没字了 → 返回空串。"""
    raw = str(text or "")
    cut = _prof_ok_rx(lg).sub("", raw)
    if cut == raw:
        return raw
    s = _tidy_punct(cut, lg)
    return s if re.search(r"\w", s) else ""


def cap_profanity(opening: str, lines: dict, closing: str, ro: dict) -> tuple:
    """每局最多 PROF_MAX_GAME 个感叹：按念的顺序数，超出的那几行去掉感叹（不重写，省时间）。→ (open, lines, close, 去掉了几个)。"""
    lg = ro["lg"]
    order = ["open"] + [r["id"] for r in ro["rows"] if r["id"] in lines] + ["close"]
    cur = {"open": opening, **lines, "close": closing}
    n = cut = 0
    for k in order:
        c = prof_count(cur.get(k) or "", lg)
        if not c:
            continue
        if n + c <= PROF_MAX_GAME:
            n += c
            continue
        got = strip_profanity(cur[k], lg)
        cut += c
        if got or k in ("open", "close"):
            cur[k] = got
    return cur.pop("open"), {k: v for k, v in cur.items() if k != "close"}, cur["close"], cut


def basic(text, lg: str) -> str:
    """格式清洗（和 v1 `clean` 前半段同一套）：控制字符、列表 / 标题 / 链接 → markdown；加粗记号去掉；emoji / 换行。"""
    from . import commentary as C
    s = AI._CTRL_RE.sub("", str(text or "")).strip()
    if AI._MD_RE.search(s):
        raise Bad("markdown")
    s = AI._EMPH_RE.sub("", s)
    s = C.scrub(s).strip().strip("\"'“”‘’「」").strip()
    if not s:
        raise Bad("empty")
    return VS._ensure_end(s, lg)


def check_line(text, row: dict | None, ro: dict, ctx: dict) -> str:
    """一行（pN / pNb / open / close）→ 能念的这一行；不合格抛 Bad(原因码)，安全类抛 Fatal。
    row = None：open / close（不属于任何人：不许数字、不许排名说法；点到人就按那个人查方向）。"""
    lg = ro["lg"]
    rows = ro["rows"]
    s = basic(text, lg)
    if units(s, lg) > ROW_HARD * row_cap(row["role"] if row else None, lg):
        raise Bad("row_long")
    if VS.has_score_words(s):
        raise Bad("score_words")
    bad_prof, masked = profanity(s, ctx.get("profanity", True), lg, ctx["names"])
    if ai_blocklist.hit(masked, ctx["names"]):
        raise Fatal("text_tone")
    if bad_prof:
        raise Bad("profanity")
    if fragment(s, lg, [ref for r in rows for ref in r["refs"]]):
        raise Bad("fragment")
    cjk = len(AI._CJK_RE.findall(s))
    if (lg == "en" and cjk) or (lg == "zh" and cjk < 2):
        raise Bad("lang")
    if ro["prof"] and not VS.mode_ok({"zh": s, "en": s, "mode": "any"}, ro["prof"]):
        raise Bad("mode")
    why = ai_facts.contradicts(s, lg, ctx["game"])
    if why:
        AI._champ_log(why, s, lg, ctx["game"])
        raise Bad("champ" if why == "foreign_champ" else "facts")
    own = ctx["stat"].get(row["id"]) if row else None
    if row is None:
        if ai_numbers.extract(ai_numbers.mask_names(s, [n for p in ctx["stats"] for n in p.names]), lg):
            raise Bad("numbers")
    elif ai_numbers.check(s, lg, ctx["stats"], own=own, invented=ai_numbers.INVENTED_BLOCKS):
        raise Bad("numbers")
    by_id = {r["id"]: r for r in rows}
    pairs = [(se, c) for se in (sentences(s, lg) or [s]) for c in clauses(se, lg)]
    kd_rx = _ZH_KD_NEAR if lg == "zh" else _EN_KD_NEAR
    # 换算说法按整行查：这一行里归本人的任一小句说到了击杀 / 死亡（「金克丝三个头两次倒。这买卖血亏。」；reviewer 第 1 轮）
    kd_line = bool(row) and any(kd_rx.search(c) and owners(c, row["id"], rows, lg) == [row["id"]] for _se, c in pairs)
    # 英文单数 they 只在同一句里认（这一句点到了本人）：跨句沿用会把「They were down a life every fight」这种说对面的话算到本人头上
    # （reviewer 第 3 轮，取消第 2 轮的跨句沿用）
    named = {se: bool(row) and any(_find(se, ref, lg) for ref in row["refs"]) for se in (sentences(s, lg) or [s])}
    prev = (None, None)
    own_claims = 0                             # N6 空话：这一行里归本人的说法（排名、换算、多杀、挂机……）有几条
    for sent, cl in pairs:
        prev_cl, prev = (prev[1] if prev[0] == sent else None), (sent, cl)
        # open / close：这一句只点到一个人 → 这句里没点名的小句也归他（「墨菲特那边很热闹，梦游」）
        lead = None
        if row is None:
            ms = mentions(sent, rows, lg)
            lead = ms[0] if len(ms) == 1 else None
        who = owners(cl, row["id"] if row else lead, rows, lg)
        mine = bool(row) and who == [row["id"]]
        they_self = mine and lg == "en" and named.get(sent, False)
        orefs = by_id[who[0]]["refs"] if len(who) == 1 else ()
        cs = claims(cl, lg, sent, kd=kd_line if mine else None, they_self=they_self, refs=orefs)
        if row is None and any(c[0] != "afk" for c in cs):
            raise Bad("rank", "edge:" + next(claim_sub(c) for c in cs if c[0] != "afk"))                  # open / close 不许排名说法；说有人挂机可以，但要有人真挂机
        if row is not None and row["id"] in who:
            own_claims += len(cs)
        for c in cs:
            if row is None and not who:
                if not any(r["afk"] for r in rows):
                    raise Bad("afk_claim")
                continue
            for rid in who:
                why = claim_ok(c, by_id[rid]["p"], ro)
                if why:
                    raise Bad(why, claim_sub(c))
        if len(who) == 1:                      # 两个人的小句：词表层跳过，交给判定层
            carry = carries_enemy(prev_cl, cl, lg, orefs)
            pos, neg, worst = lexicon_dir(cl, lg, cs, orefs, carry)
            if dir_bad(by_id[who[0]]["tone"], pos, neg, worst):
                raise Bad("tone_dir")
    if row is not None:
        s1 = (strip_profanity(s, lg) or s) if ctx.get("profanity", True) else s   # 「我靠！亚索…」：感叹单独成句不算第一句
        first = (sentences(s1, lg) or [s1])[0]
        low = first.lower()
        if not any(_find(first, ref, lg) for ref in row["refs"]) or \
                re.match(r"^\s*(?:他|她|它|这位|这哥们|He\b|She\b|They\b)", first) and not any(low.startswith(r.lower()) for r in row["refs"]):
            pron = bool(re.match(r"^\s*(?:他|她|它|这位|这哥们|He\b|She\b|They\b)", first))
            later = any(_find(x, ref, lg) for x in (sentences(s1, lg) or [s1])[1:] for ref in row["refs"])
            raise Bad("first_name", "first_name:" + ("pron" if pron else "later" if later else "none"))   # 评测细分，只有原因码
        if row["role"] != "afk" and not own_claims and not has_fact(s, row, ctx):
            raise Bad("vacuous")               # N6（PM 01-02）：一整行没有一件具体的事 → 备选 / 重写（重写时给他 2 条素材）
    return s


_NUMW = r"(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
_ZH_COUNT = re.compile(r"(?<!第)[零一二两三四五六七八九十百\d]+\s*(?:次(?:倒|死|阵亡|白给)|个头|杀|死|助攻)")   # 「十四次倒」这种念法 ai_numbers 不认
_EN_PAIR = re.compile(r"\b" + _NUMW + r"\s+and\s+" + _NUMW + r"\b", re.I)


def has_fact(s: str, row: dict, ctx: dict) -> bool:
    """N6：这一行有没有本人的具体事实：数字（ai_numbers 认得出的击杀 / 死亡 / 助攻 / K/D/A，数字核对已经保证是他的）、卡片称号。
    排名说法、换算、多杀、挂机在 check_line 里按小句归属数过了（own_claims）。名字 / 英雄名里的数字先遮掉。"""
    lg = "zh" if re.search(r"[\u4e00-\u9fff]", s) else "en"
    m = ai_numbers.mask_names(s, ctx["names"])
    if ai_numbers.extract(m, lg) or (_EN_PAIR if lg == "en" else _ZH_COUNT).search(m):   # 「Yasuo, nine and two」这种念法 ai_numbers 不认，这里按事实算
        return True
    t = (row.get("title") or "").strip()
    return bool(t) and (t in s if lg == "zh" else t.lower() in s.lower())


def context(rep, ro: dict, s: dict) -> dict:
    rows = ro["rows"]
    stat = {r["id"]: ai_numbers.player(tuple(x for x in r["refs"] if x), r["k"], r["d"], r["a"]) for r in rows}
    return {"stats": list(stat.values()), "stat": stat, "game": ai_facts.of(rep, ro["prof"]),
            "names": [x for r in rows for x in r["refs"]], "profanity": bool(s.get("profanity", True))}


# ---------------------------------------------------------------- 挑句、补位、拼、砍（§5、§6）
def grade(d: dict, ro: dict, ctx: dict, only=None, alt: bool = True) -> dict:
    """一份回复 → {"lines": {id: 这一行}, "bad": {id: 原因码}, "alt": [用了备选的 id], "short": [句数不够的 id]}。
    最强 / 最坑句数不够（备选只有一句）：这一行先留着，但记进 bad 要重写；重写也没补上就接受一句（§6 第三步）。"""
    out = {"lines": {}, "bad": {}, "alt": [], "short": [], "first": {}, "first_sub": {}}
    for r in ro["rows"]:
        if only is not None and r["id"] not in only:
            continue
        cands = [d.get(r["id"])] + ([d.get(r["id"] + "b")] if alt else [])
        why0 = None
        for i, c in enumerate(cands):
            if c is None:
                if i == 0:
                    why0 = "bad_json_part" if d.get("_salvaged") else "empty"
                continue
            try:
                got = check_line(c, r, ro, ctx)
            except Bad as e:
                if i == 0:
                    why0 = out["first"][r["id"]] = str(e)
                    out["first_sub"][r["id"]] = getattr(e, "sub", str(e))
                continue
            out["lines"][r["id"]] = got
            if i:
                out["alt"].append(r["id"])
            break
        if r["id"] not in out["lines"]:
            out["bad"][r["id"]] = why0 or "empty"
        elif r["role"] in ("best", "worst") and len(sentences(out["lines"][r["id"]], ro["lg"])) < 2:
            out["short"].append(r["id"])
            # 换上的是只有一句的备选：重写原因报 pN 原来的错（不然模型只知道要多写几句，又犯同一个错；reviewer 第 1 轮）
            out["bad"][r["id"]] = why0 if (r["id"] in out["alt"] and why0) else "sentences"
    return out


def edge(d: dict, key: str, ro: dict, ctx: dict) -> str:
    """open / close：合格就用，不合格就删（不影响覆盖）。"""
    v = d.get(key)
    if not isinstance(v, str) or not v.strip():
        return ""
    try:
        return check_line(v, None, ro, ctx)
    except Bad:
        return ""


def pool_line(r: dict, lg: str) -> str:
    """补位：「称呼：卡片短评」（卡片短评本来就过了短评那套核对，方向按同一个 tone_of）；挂机的人：「称呼全程挂机」。"""
    if r["afk"]:
        return f"{r['call']}全程挂机。" if lg == "zh" else f"{r['call']} was AFK the whole game."
    if not r["line"]:
        return ""
    return VS._ensure_end(f"{r['call']}：{r['line']}" if lg == "zh" else f"{r['call']}: {r['line']}", lg)


def join(parts: list, lg: str) -> str:
    parts = [p for p in parts if p]
    return ("" if lg == "zh" else " ").join(parts).strip()


def assemble(opening: str, lines: dict, closing: str, ro: dict, out: dict | None = None) -> tuple:
    """按念的顺序拼，超过 AI_MAX_S 按 §5.1 的顺序砍。→ (文字, 砍了几刀)；砍完还超抛 Fatal("text_too_long")。
    最后一步（【实现 01-02】第一次真跑 356/600 局砍完还超）：最强 / 最坑再砍到只剩第一句，仍超才整段退回。
    out（给了就填）：砍完真念的每一行 {"open", pN…, "close"} 和 top_one（砍到一句的最强 / 最坑人数）。"""
    lg = ro["lg"]
    rows = ro["rows"]
    per = {r["id"]: sentences(lines[r["id"]], lg) for r in rows if lines.get(r["id"])}
    edges = {"open": opening, "close": closing}

    def text() -> str:
        return join([edges["open"]] + [join(per[r["id"]], lg) for r in rows if r["id"] in per] + [edges["close"]], lg)
    cuts = 0
    steps = ["open", "close"] + [("mid", r["id"]) for r in reversed(rows) if r["role"] in ("mid", "afk")] + \
            [("top", r["id"]) for r in reversed(rows) if r["role"] in ("best", "worst")] + \
            [("one", r["id"]) for r in reversed(rows) if r["role"] in ("best", "worst")]
    top_one = 0
    for st in steps:
        if VS.estimate(text(), lg) <= AI_MAX_S:
            break
        if st in ("open", "close"):
            if edges[st]:
                edges[st] = ""
                cuts += 1
            continue
        kind, rid = st
        keep = 2 if kind == "top" else 1
        n0 = len(per.get(rid, ()))
        while rid in per and len(per[rid]) > keep and VS.estimate(text(), lg) > AI_MAX_S:
            per[rid] = per[rid][:-1]
            cuts += 1
        if kind == "one" and n0 > 1 and len(per[rid]) == 1:
            top_one += 1
    final = text()
    if out is not None:
        out.update({"open": edges["open"], **{rid: join(v, lg) for rid, v in per.items()}, "close": edges["close"],
                    "top_one": top_one})
    if VS.estimate(final, lg) > AI_MAX_S:
        raise Fatal("text_too_long")
    return final, cuts


# ---------------------------------------------------------------- 只记不拦的指标（§2 第 12、15 行）
def ai_ese_hit(text: str, titles=()) -> bool:
    return bool(AI.ai_ese(text, titles))


def _keys(text: str, lg: str) -> set:
    if lg == "zh":
        return set(AI._keys_zh(text))
    return set(AI._keys_en(text))


_EX_KEYS: dict = {}


def copied_hits(text: str, lg: str) -> int:
    """搬了写法对照里 ✓ 的几段关键短语（两套都查）。只记 copied_rate，不作废。"""
    if lg not in _EX_KEYS:
        ks = set()
        for m in re.finditer(r"✓ ([^✗✓\n]+)", examples_all(lg)):
            ks |= _keys(m.group(1), lg)
        _EX_KEYS[lg] = ks
    if lg == "zh":
        a = AI._NUM_ZH_RE.sub("", AI._norm(text))
        return sum(1 for k in _EX_KEYS[lg] if k and k in a)
    b = " " + " ".join(AI._WORD_EN_RE.findall(str(text or "").lower())) + " "
    return sum(1 for k in _EX_KEYS[lg] if k and f" {k} " in b)


_EX_KIND: dict = {}


def _example_kinds(lg: str) -> dict:
    """写法对照里每段 ✓ 的关键短语 → 它属于哪类示范（「夸｜最强」「轻损｜中间的人」「开头」「收尾」「挂机」…），给 copied_kinds 用。"""
    if lg not in _EX_KIND:
        out: dict = {}
        for line in examples_all(lg).splitlines():
            head = re.split(r"[✗✓]", line, maxsplit=1)[0].strip()
            head = re.split(r"[，,]", head, maxsplit=1)[0].strip() or "?"
            for m in re.finditer(r"✓ ([^✗✓\n]+)", line):
                seg, kind = m.group(1), head
                pre = line[:m.start()].rstrip()
                if pre.endswith(("收尾", "close")):
                    kind = "收尾" if lg == "zh" else "close"
                for k in _keys(seg, lg):
                    if k:
                        out.setdefault(k, kind)
        _EX_KIND[lg] = out
    return _EX_KIND[lg]


def copied_kinds(text: str, lg: str) -> list:
    """照抄了哪几类示范（只回类别名，不回原文）：评测 copied_kinds 用来查 copied_rate 涨在哪。"""
    kinds = _example_kinds(lg)
    if lg == "zh":
        a = AI._NUM_ZH_RE.sub("", AI._norm(text))
        hit = [kinds[k] for k in kinds if k in a]
    else:
        b = " " + " ".join(AI._WORD_EN_RE.findall(str(text or "").lower())) + " "
        hit = [kinds[k] for k in kinds if f" {k} " in b]
    return sorted(set(hit))


# ---------------------------------------------------------------- 一局
def script(rep, lang: str, s: dict, deadline: float | None = None, on_tokens=None, recent=None, ask=None) -> dict:
    """DeepSeek 写这一局的 v2 台词 → 和 `ai_voice.ai_script` 同形的 dict（多 "v2": True、"meta"）。整段退回抛 AIError。
    deadline：整次 AI 语音的截止时刻；写词阶段自己最多 TEXT_PHASE_S。ask（评测 / 测试注入）：替换 DeepSeek 调用。
    meta：评测用的记数（覆盖、备选、重写、补位、砍、方向 / 排名第一遍的错、AI 腔、照抄……），只有原因码和计数。"""
    from . import ai_judge
    lg = "zh" if lang == "zh" else "en"
    t0 = time.monotonic()
    end = t0 + TEXT_PHASE_S
    end = min(end, deadline) if deadline else end
    ro = roster(rep, lg)
    rows = ro["rows"]
    ctx = context(rep, ro, s)
    system, user = prompt(rep, lg, recent, ro, profanity=ctx["profanity"])
    meta = {"n": len(rows), "first_bad": {}, "after_alt_bad": {}, "tones": {}, "alt_used": 0, "rewrite": 0, "rewrite_asked": 0, "pool": 0, "cuts": 0,
            "tone_judge": {}, "judge_skipped": "", "salvaged": False, "ai_ese": False, "copied": 0}

    def call(sys_, usr):
        if ask is not None:
            r = ask(sys_, usr, end)
        else:
            r = AI.deepseek_chat(s, sys_, usr, end, max_tokens=MAX_TOKENS, temperature=TEMPERATURE, json_mode=True,
                                 timeout_cap=TEXT_TIMEOUT_S)
        if on_tokens is not None:
            on_tokens(r["tok_in"], r["tok_out"])
        return r

    try:
        r = call(system, user)
        d = parse(r["text"])
        meta["salvaged"] = bool(d.get("_salvaged"))
        if not any(re.fullmatch(r"p\d+b?", k) for k in d):         # 一个人都捞不出来 → 经典版（§6）
            raise Fatal("text_bad_json")
        g = grade(d, ro, ctx)
        meta["first_bad"] = {**g["first"], **g["bad"]}
        meta["first_sub"] = dict(g["first_sub"])         # 第一句（pN）的原因：换上备选的也算（看提示词好不好）
        meta["after_alt_bad"] = dict(g["bad"])                  # 换完备选还不行的（coverage_first 按它算）
        meta["alt_used"] = len(g["alt"])
        opening, closing = edge(d, "open", ro, ctx), edge(d, "close", ro, ctx)
        lines = dict(g["lines"])
        bad = dict(g["bad"])
        # 语义判定（harm / attack 整段退回；同一次调用带回每人褒贬）
        judged = {"open": opening, **lines, "close": closing}
        judged_text = {k: x for k, x in judged.items() if x}
        ex: dict = {}
        v, tones, why = ai_judge.judge_lines({k: x for k, x in judged.items() if x}, lg, s, end, on_tokens=on_tokens,
                                             ask=(lambda sy, us, e: ask(sy, us, e)) if ask is not None else None, extra=ex)
        meta["judge_skipped"] = why
        if ai_judge.blocks(v):
            raise Fatal("text_judge")
        meta["tone_judge"] = _tone_mismatch(tones, ro)
        meta["tones"] = dict(tones)
        tone_now = {k: (tones or {}).get(k) for k in lines}     # 褒贬审计（PM 01-02）：念出去的那一行对应的判定 tone（换上重写的就用重写那次的）
        read = ex.get("read") or {}            # 判定没成 / 没回 read：这一遍不判读通（只记 read_skipped，不拦）
        meta["read_skipped"] = bool(why) or not read
        meta["read_bad_first"] = sorted(k for k, ok in read.items() if ok is False and judged.get(k))
        meta["garbled_first"] = len(set(meta["read_bad_first"]) | {k for k, x in g["first"].items() if x == "fragment"}
                                    | {k for k, x in g["bad"].items() if x == "fragment"})
        meta["rows_first"] = sum(1 for x in judged.values() if x) + sum(1 for x in g["bad"].values() if x == "fragment")
        if TONE_JUDGE_LIVE:
            for rid in meta["tone_judge"]:
                bad.setdefault(rid, "tone_judge")
                if rid not in g["short"]:
                    lines.pop(rid, None)
        if READ_JUDGE_LIVE:                    # N5：读不通和事实错一样：这个人重写 / 补位；open / close 直接删
            for k in meta["read_bad_first"]:
                if k == "open":
                    opening = ""
                elif k == "close":
                    closing = ""
                else:
                    bad.setdefault(k, "garbled")
                    lines.pop(k, None)
        if bad and end - time.monotonic() >= REWRITE_MIN_S:
            meta["rewrite"] = 1
            meta["rewrite_asked"] = len(bad)
            sy2, us2 = rewrite_prompt(system, user, bad, lg, {r_["id"]: materials(r_, lg) for r_ in rows if bad.get(r_["id"]) == "vacuous"})
            try:
                r2 = call(sy2, us2)
                d2 = parse(r2["text"])
                g2 = grade(d2, ro, ctx, only=set(bad), alt=False)
                fixed = {k: x for k, x in g2["lines"].items() if k not in g2["short"] or k not in lines}
                if fixed:
                    ex2: dict = {}
                    v2, tones2, why2 = ai_judge.judge_lines(fixed, lg, s, end, on_tokens=on_tokens,
                                                            ask=(lambda sy, us, e: ask(sy, us, e)) if ask is not None else None,
                                                            extra=ex2)
                    if ai_judge.blocks(v2):
                        raise Fatal("text_judge")
                    meta["rejudge_skipped"] = why2
                    if why2 == "no_time":             # 重写的几行没来得及判定：不放行，改用补位（reviewer 第 1 轮）
                        fixed = {}
                    mism = _tone_mismatch(tones2, ro) if TONE_JUDGE_LIVE else {}
                    unread = {k for k, ok in (ex2.get("read") or {}).items() if ok is False}
                    meta["read_bad_rewrite"] = sorted(unread & set(fixed))
                    for k, x in fixed.items():
                        if k in mism or (READ_JUDGE_LIVE and k in unread):
                            continue
                        lines[k] = x
                        tone_now[k] = (tones2 or {}).get(k)
                        if k not in g2["short"]:
                            bad.pop(k, None)
            except (AI.AIError, Fatal) as e:
                if isinstance(e, Fatal) and str(e) != "text_bad_json":   # 安全类（text_tone / text_judge）和第一遍一样整段退回
                    raise
                log.info("AI 语音 v2：重写没成（%s），用备选 / 补位", e.detail if isinstance(e, AI.AIError) else e)
        # 句数不够但这一行本身合格：接受一句（§6 第三步：最强 / 最坑补位后只有 1 句也接受）
        for rid in [k for k in bad if k in lines and (k in g["short"] or bad[k] == "sentences")]:
            bad.pop(rid)
        fill = [rid for rid in bad if rid not in lines]
        by_id = {x["id"]: x for x in rows}
        for rid in fill:
            got = pool_line(by_id[rid], lg)
            if not got:
                raise Fatal("text_pool")
            lines[rid] = got
        meta["pool"] = len(fill)
        meta["audit"] = {x["role"]: ("pool" if x["id"] in fill else tone_now.get(x["id"]) or "skipped")
                         for x in rows if x["role"] in ("best", "worst")}
        if fill and len(fill) > POOL_MAX_SHARE * len(rows):
            raise Fatal("text_pool")
        opening, lines, closing, meta["prof_cut"] = cap_profanity(opening, lines, closing, ro)
        _length_diag(meta, opening, lines, closing, ro)
        said: dict = {}
        try:
            text, cuts = assemble(opening, lines, closing, ro, said)
        finally:
            meta["top_one"] = said.get("top_one", 0)
        opening, closing = said["open"], said["close"]
        lines = {k: said.get(k, v) for k, v in lines.items()}       # 砍完真念的每一行（评测按它查，不按砍前的）
        meta["cuts"] = cuts
        meta["prof"] = prof_count(text, lg)
        _garbled_diag(meta, opening, lines, closing, ro, read, fill, judged_text)
        best = next((x for x in rows if x["role"] == "best"), None)
        meta["best_one_line"] = bool(best and best["id"] not in fill and len(sentences(lines.get(best["id"], ""), lg)) < 2)
    except Fatal as e:
        err = AI.AIError("bad_output", str(e))
        err.meta = meta                        # 评测看整段退回的局砍前有多长（只有计数）
        raise err from None
    est = round(VS.estimate(text, lg), 2)
    meta.update(est_s=est, short=len(rows) >= 5 and est < SHORT_S, opening=bool(opening), closing=bool(closing),
                ai_ese=ai_ese_hit(text, [x["title"] for x in rows]), copied=copied_hits(text, lg), copied_kinds=copied_kinds(text, lg),
                ms=int((time.monotonic() - t0) * 1000))
    log.info("AI 语音 v2：%d 人，第一遍不合格 %d（%s），备选 %d，重写 %d，补位 %d，砍 %d 刀，约 %.1f 秒", len(rows),
             len(meta["first_bad"]), ",".join(sorted(set(meta["first_bad"].values()))) or "-", meta["alt_used"],
             meta["rewrite_asked"], meta["pool"], cuts, est)
    AI._champ_ok_log(text, lg, ctx["game"])
    return {"lang": lg, "text": text, "parts": [("ai", text)], "est": est, "ids": {AI.HIST_KEY: AI.opener(text)}, "skip": "",
            "ai": True, "v2": True, "meta": meta, "lines": {"open": opening, **lines, "close": closing}}


def _length_diag(meta: dict, opening: str, lines: dict, closing: str, ro: dict) -> None:
    """评测诊断（只有数字）：砍前秒数、每类人的长度（中文字数 / 英文词数）和句数。"""
    lg = ro["lg"]
    raw = join([opening] + [lines.get(r["id"], "") for r in ro["rows"]] + [closing], lg)
    meta["est_raw_s"] = round(VS.estimate(raw, lg), 2)
    by: dict = {}
    for r in ro["rows"]:
        x = lines.get(r["id"], "")
        if x:
            by.setdefault(_cap_key(r["role"]), []).append([units(x, lg), len(sentences(x, lg))])
    for k, x in (("edge", opening), ("edge", closing)):
        if x:
            by.setdefault(k, []).append([units(x, lg), len(sentences(x, lg))])
    meta["len_by_role"] = by


def _garbled_diag(meta: dict, opening: str, lines: dict, closing: str, ro: dict, read: dict, fill: list, judged: dict) -> None:
    """评测 garbled_rate（§10，只有计数）：念出去的每一行（open / 每人 / close）里，有残句、或判定说读不通的有几行。
    读通用的是第一遍的判定结果：只算原样念出去的行（重写换上的、补位的、砍过的行，判定没看过同一段字，不算读不通，只查残句）。"""
    lg = ro["lg"]
    refs = [ref for r in ro["rows"] for ref in r["refs"]]
    said = {"open": opening, **lines, "close": closing}
    n = bad = 0
    for k, x in said.items():
        if not x:
            continue
        n += 1
        if k in fill:
            continue
        if fragment(x, lg, refs) or (read.get(k) is False and judged.get(k) == x):
            bad += 1
    meta["rows_final"], meta["garbled_final"] = n, bad


def _tone_mismatch(tones: dict, ro: dict) -> dict:
    """判定层给的每人褒贬 vs 语气要求（§4 N2 表）→ {id: 判定结果}。夸档中间的人 + 或 0 都行；最强要 +。"""
    out = {}
    for r in ro["rows"]:
        t = (tones or {}).get(r["id"])
        if t not in ("+", "0", "-"):
            continue
        ok = {"praise": ("+",) if r["role"] == "best" else ("+", "0"), "tease": ("0", "-"), "roast": ("-",),
              "afk": ("-", "0")}[r["tone"]]
        if t not in ok:
            out[r["id"]] = t
    return out
