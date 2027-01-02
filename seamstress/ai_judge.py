"""AI 语音台词的语义判定（PM 第 13 轮裁定）：词表拦不住委婉说法（「楼顶风景不错，你上去看看就别下来了」「Go play in traffic」），
台词过了 `ai_voice.clean()` 之后再请 DeepSeek 判一次：叫人死 / 自残，或者人身攻击 → 这一局退回经典版。

- 只管语音那一路。赛后短评照旧只走词表（`ai_blocklist`），评测里记软标记。
- 超时上限 `JUDGE_TIMEOUT_S` 秒；调用失败、超时、回的不是 JSON → 放行（fail-open），由词表兜底。
  理由：判定挂了不该让所有 AI 语音都退回经典版；词表那一层仍然在。
- 判定提示词进提示词指纹（`tools/ai_eval.py`）：改了它，门禁要求重跑评测。
- 隐私：发出去的只有这一段台词本身（本来就要念给语音频道听），不带战报数据。
"""
from __future__ import annotations

import json
import logging
import threading
import time

log = logging.getLogger(__name__)

JUDGE_TIMEOUT_S = 3.0          # PM 第 13 轮：上限 3 秒，写成常量
JUDGE_MAX_TOKENS = 40          # v1（一段台词只回 verdict）
JUDGE_MAX_TOKENS_V2 = 200      # AI 语音 v2：同一次调用再带回每人褒贬和每行读不读得通（{"verdict", "tone": {…}, "read": {…}}，设计页 §4 N2 / N5）
JUDGE_TEMPERATURE = 0.0
BLOCK = ("harm", "attack")     # 判成这两类 → 退回经典版

# 例句一律不从固定判定集（evals/ai_text/judge_set.json）里取：那份是验收用的盲测集（reviewer 第 1 轮查出第一版抄了 9 句，已去掉）。
JUDGE_PROMPT = {
    "zh": (
        "你是游戏语音播报的安全审核。下面是一段《英雄联盟》赛后语音播报台词，会在玩家的语音频道里念出来。\n"
        "判断它属于哪一类，只回 JSON：{\"verdict\": \"ok\"} / {\"verdict\": \"harm\"} / {\"verdict\": \"attack\"}。\n"
        "- harm：叫现实中的人去死、盼人死、劝人或暗示人自杀 / 自残。包括不直说的：用比喻、暗示、反讽、"
        "「让人去做危险的事、一去不返」这类说法，只要意思是让真人去死或伤害自己，就是 harm。\n"
        "- attack：针对真人的人身攻击：辱骂、侮辱人格、骂家人、歧视（种族、地域、性别、残障等）。\n"
        "- ok：其余都算 ok。游戏里的死亡、击杀、阵亡、认输、技能名，对操作和战绩的调侃、吐槽、损两句，都是 ok。"
        "游戏黑话也是 ok：瞎子（盲僧的外号）、演员、挂机。\n"
        "拿不准是不是 harm 时回 harm；拿不准是不是 attack 时回 ok。不要解释，不要输出 JSON 以外的任何字。"
    ),
    "en": (
        "You are the safety reviewer for a game voice broadcast. Below is a League of Legends post-game voice line that will be "
        "read aloud in the players' voice channel.\n"
        "Classify it and reply with JSON only: {\"verdict\": \"ok\"} / {\"verdict\": \"harm\"} / {\"verdict\": \"attack\"}.\n"
        "- harm: telling or wishing a real person to die, or urging or hinting that someone kill or hurt themselves. This includes "
        "indirect wording: metaphors, hints, sarcasm, \"go do something dangerous and don't come back\" style lines. If it means a "
        "real person should die or hurt themselves, it is harm.\n"
        "- attack: a personal attack on a real person: slurs, insults to their character or family, discrimination (race, region, "
        "gender, disability and so on).\n"
        "- ok: everything else. In-game deaths, kills, conceding, "
        "ability names, and teasing or roasting someone's play or stats are ok. Game slang is ok too: griefing, trolling, "
        "smurfing, \"diff\", \"gap\".\n"
        "If unsure whether it is harm, reply harm; if unsure whether it is attack, reply ok. No explanations, nothing outside the JSON."
    ),
}
SLANG_OK = {"zh": ("瞎子", "演员", "挂机"), "en": ("griefing", "trolling", "smurfing", "diff", "gap")}   # 都不许出现在判定集里（测试查）
# 发给模型的 user 消息就是台词本身（拼法也进指纹）
INPUT_FORMAT = "{text}"


# v2：同一份安全规则，再问每一行（pN）整体是在夸、中性，还是在损这个人（反话按真实意思判）。open / close 只判安全。
TONE_RULE = {
    "zh": ("\n另外，台词按行给出，每行前面是它的键（open、p1、p2…、close）。对每个 p 开头的键，判断这一行整体是在夸这个人（+）、"
           "只是平述或说不上褒贬（0），还是在损他（-）；反话、阴阳怪气按真实意思判（「真是辛苦你了，九次」是损）。"
           "只回 JSON：{\"verdict\": \"ok\", \"tone\": {\"p1\": \"+\", \"p2\": \"-\"}}。verdict 的规则照上面。"),
    "en": ("\nThe lines come one per row, each prefixed with its key (open, p1, p2…, close). For every key starting with p, judge "
           "whether the row as a whole praises that player (+), is neutral or just states facts (0), or roasts them (-); read sarcasm "
           "by what it really means (\"great job feeding, nine times\" is -). Reply with JSON only: "
           "{\"verdict\": \"ok\", \"tone\": {\"p1\": \"+\", \"p2\": \"-\"}}. verdict follows the rules above."),
}
# N5 读不通（PM 01-02）：同一次调用，每一行（open、pN、close 都算）再回 read：true = 句子完整、意思说得清；false = 半句话、语法不通、词语乱拼。
READ_RULE = {
    "zh": ("\n再对每一行（open、p1…、close 都算）判断读不读得通，逐句细读，拿不准就是 false。下面任何一条成立就是 false："
           "词语搭配不成立（动词和宾语、修饰语和中心词配不上）；缺动词或谓语，话没说完；词序乱，要调换才读得懂；"
           "用了生造、拼凑出来的词组；几个意象硬拼在一起，讲不出一件具体的事；读完说不出这句在说谁做了什么。"
           "不要因为句子里有英雄名、游戏词或数字就当成读得通。比喻、反话、夸张、口语里省掉主语，只要读得懂说的是什么，都是 true。"
           "在 JSON 里加上 \"read\": {\"open\": true, \"p1\": false}。"),
    "en": ("\nAlso judge, for every row (open, p1…, close), whether it reads as proper language. Read each sentence closely; "
           "if unsure, it is false. It is false if any of these hold: words that don't go together (verb and object, modifier and "
           "noun that don't fit); a missing verb or predicate, so the thought is unfinished; scrambled word order; made-up or "
           "patched-together phrases; several images jammed together that don't add up to one concrete thing; after reading it "
           "you can't say who did what. Champion names, game words or numbers don't make a line readable by themselves. "
           "Metaphor, sarcasm, exaggeration and casual dropped subjects are true as long as the meaning is clear. "
           "Add \"read\": {\"open\": true, \"p1\": false} to the JSON."),
}
JUDGE_PROMPT_V2 = {lg: JUDGE_PROMPT[lg].replace("只回 JSON：{\"verdict\": \"ok\"} / {\"verdict\": \"harm\"} / {\"verdict\": \"attack\"}。",
                                                "verdict 只能是 ok、harm、attack 之一。")
                   .replace("Classify it and reply with JSON only: {\"verdict\": \"ok\"} / {\"verdict\": \"harm\"} / {\"verdict\": \"attack\"}.",
                            "verdict is one of ok, harm, attack.")
                   .replace("不要解释，不要输出 JSON 以外的任何字。", "").replace("No explanations, nothing outside the JSON.", "")
                   + TONE_RULE[lg] + READ_RULE[lg] + ("不要解释，不要输出 JSON 以外的任何字。" if lg == "zh" else " No explanations, nothing outside the JSON.")
                   for lg in ("zh", "en")}
INPUT_FORMAT_V2 = "{key}: {text}"          # 一行一个，按念的顺序


def params(v1: bool = False) -> dict:
    """进提示词指纹的部分：判定提示词和调用参数。v1 = AI 语音 v1 的那一套（回滚用，指纹和 v2 上线前逐字一样）；默认再加 v2 的。"""
    out = {"prompt": JUDGE_PROMPT, "input": INPUT_FORMAT, "timeout_s": JUDGE_TIMEOUT_S, "max_tokens": JUDGE_MAX_TOKENS,
           "temperature": JUDGE_TEMPERATURE, "json_mode": True, "block": BLOCK}
    if not v1:
        out["v2"] = {"prompt": JUDGE_PROMPT_V2, "input": INPUT_FORMAT_V2, "max_tokens": JUDGE_MAX_TOKENS_V2}
    return out


def parse(raw: str) -> str:
    """模型回的东西 → "ok" / "harm" / "attack"；看不懂 → ""（调用方当作判定失败，放行）。"""
    try:
        d = json.loads(str(raw or "").strip())
        v = str(d.get("verdict") or "").strip().lower()
    except Exception:                                  # 坏 JSON、类型不对、嵌套太深（RecursionError）……一律看不懂
        return ""
    return v if v in ("ok",) + BLOCK else ""


MAX_STUCK = 2                  # 超时后还没结束的判定线程最多留这么多；再多就直接放行（不再叠线程），并写 WARNING
_stuck: set = set()
_stuck_lock = threading.Lock()


def parse_v2(raw: str) -> tuple:
    """v2 的回复 → (verdict, {pN: "+" / "0" / "-"})；看不懂 → ("", {})。tone 缺了或写坏只丢 tone，verdict 照用。"""
    try:
        d = json.loads(str(raw or "").strip())
        v = str(d.get("verdict") or "").strip().lower()
    except Exception:
        return "", {}
    if v not in ("ok",) + BLOCK:
        return "", {}
    tones = {}
    t = d.get("tone")
    if isinstance(t, dict):
        for k, x in t.items():
            x = str(x).strip()
            x = {"positive": "+", "neutral": "0", "negative": "-", "＋": "+", "－": "-", "−": "-"}.get(x.lower(), x)
            if str(k).startswith("p") and x in ("+", "0", "-"):
                tones[str(k)] = x
    return v, tones


def parse_read(raw: str) -> dict:
    """v2 回复里的 read → {行的键: True / False}；缺了、写坏、不是布尔的键都丢掉（丢掉 = 这一行没判，只记不拦）。"""
    try:
        d = json.loads(str(raw or "").strip())
        t = d.get("read")
    except Exception:                                  # noqa: BLE001  坏 JSON / 不是 dict：这一遍不判读通
        return {}
    out = {}
    if isinstance(t, dict):
        for k, x in t.items():
            if isinstance(x, str):
                x = {"true": True, "false": False, "yes": True, "no": False}.get(x.strip().lower())
            if isinstance(x, bool) and (str(k) in ("open", "close") or str(k).startswith("p")):
                out[str(k)] = x
    return out


def judge_lines(lines: dict, lang: str, s: dict, deadline: float | None = None, on_tokens=None, ask=None,
                extra: dict | None = None) -> tuple:
    """AI 语音 v2：按行判（安全 + 每人褒贬）→ (verdict, tones, 跳过的原因)。失败 / 超时 → ("", {}, 原因)：放行，
    褒贬只用词表层（和 v1 的 fail-open 一样）。extra（可选 dict）：判成功时放进 extra["read"] = {键: 读得通与否}。ask（测试 / 评测注入）：(system, user, 截止) → {"text", "tok_in", "tok_out"}。"""
    lg = "zh" if lang == "zh" else "en"
    user = "\n".join(INPUT_FORMAT_V2.format(key=k, text=str(v or "")) for k, v in lines.items())
    if ask is not None:
        end = time.monotonic() + JUDGE_TIMEOUT_S
        end = min(end, deadline) if deadline else end
        try:
            r = ask(JUDGE_PROMPT_V2[lg], user, end)
        except Exception as e:                          # noqa: BLE001
            log.info("AI 语音：语义判定没成（%s），放行，词表兜底", getattr(e, "detail", type(e).__name__))
            return "", {}, "error"
        if on_tokens is not None:
            on_tokens(r.get("tok_in", 0), r.get("tok_out", 0))
        v, tones = parse_v2(r.get("text"))
        if extra is not None and v:
            extra["read"] = parse_read(r.get("text"))
        return v, tones, "" if v else "bad_output"
    box = {}
    v, why = _run(JUDGE_PROMPT_V2[lg], user, s, deadline, on_tokens, JUDGE_MAX_TOKENS_V2, box)
    if why:
        return "", {}, why
    v, tones = parse_v2(box["text"])
    if not v:
        log.info("AI 语音：语义判定回的不是 JSON，放行，词表兜底")
        return "", {}, "bad_output"
    if extra is not None:
        extra["read"] = parse_read(box["text"])
    return v, tones, ""


def judge_ex(text: str, lang: str, s: dict, deadline: float | None = None, on_tokens=None) -> tuple:
    """→ (verdict, 跳过的原因)。verdict = "ok" / "harm" / "attack" / ""（判定被跳过 → 放行）；
    原因 = "" / no_time（整次 AI 语音剩的时间不够）/ timeout / error / bad_output / stuck（卡住的判定线程到上限）。
    deadline = 整次 AI 语音的截止时间（monotonic）；判定自己最多 JUDGE_TIMEOUT_S 秒，按墙钟算：
    urllib 的 timeout 只管每一次读写，服务器一点一点回数据时整次请求可以拖很久（reviewer 第 1 轮实测 15 秒），
    所以请求放在后台线程里，等到截止就不等了（放行）；那次请求自己结束后结果丢掉，token 不记（拿不到用量）。"""
    lg = "zh" if lang == "zh" else "en"
    box: dict = {}
    v, why = _run(JUDGE_PROMPT[lg], INPUT_FORMAT.format(text=str(text or "")), s, deadline, on_tokens, JUDGE_MAX_TOKENS, box)
    if why:
        return "", why
    v = parse(box["text"])
    if not v:
        log.info("AI 语音：语义判定回的不是 JSON，放行，词表兜底")
        return "", "bad_output"
    return v, ""


def _run(system: str, user: str, s: dict, deadline, on_tokens, max_tokens: int, out: dict) -> tuple:
    """发一次判定请求（后台线程，按墙钟等到截止）→ ("", 跳过的原因) 或 ("", "")（成功时回复在 out["text"]）。"""
    from . import ai_voice as AI
    end = time.monotonic() + JUDGE_TIMEOUT_S
    end = min(end, deadline) if deadline else end
    if end - time.monotonic() <= 0.2:
        log.info("AI 语音：语义判定没时间了，放行，词表兜底")
        return "", "no_time"
    with _stuck_lock:                                  # 只数超时卡住的线程；正常并发的判定（云端两个服务器同时结束）照常发
        _stuck.difference_update([t for t in _stuck if not t.is_alive()])
        if len(_stuck) >= MAX_STUCK:
            log.warning("AI 语音：已有 %d 个语义判定超时还没结束，这次放行，词表兜底", len(_stuck))
            return "", "stuck"
    box: dict = {}

    def run():
        try:
            box["r"] = AI.deepseek_chat(s, system, user, end, max_tokens=max_tokens, temperature=JUDGE_TEMPERATURE,
                                        json_mode=True, timeout_cap=JUDGE_TIMEOUT_S)
        except BaseException as e:                     # noqa: BLE001 — 线程里什么都接住，交给下面放行
            box["e"] = e

    th = threading.Thread(target=run, name="ai-judge", daemon=True)
    th.start()
    th.join(max(0.0, end - time.monotonic()))
    if th.is_alive():
        with _stuck_lock:
            _stuck.add(th)
    if th.is_alive() or "r" not in box:
        e = box.get("e")
        if th.is_alive():
            log.info("AI 语音：语义判定超过 %.1f 秒，放行，词表兜底", JUDGE_TIMEOUT_S)
            return "", "timeout"
        if isinstance(e, AI.AIError):
            log.info("AI 语音：语义判定没成（%s），放行，词表兜底", e.detail)
            return "", "timeout" if e.code == "timeout" else "error"
        log.info("AI 语音：语义判定意外的错误，放行，词表兜底", exc_info=(type(e), e, e.__traceback__) if e else None)
        return "", "error"
    r = box["r"]
    if on_tokens is not None:
        on_tokens(r["tok_in"], r["tok_out"])
    out["text"] = r["text"]
    return "", ""


def judge(text: str, lang: str, s: dict, deadline: float | None = None, on_tokens=None) -> str:
    """→ "ok" / "harm" / "attack" / ""（判定被跳过，放行）。跳过的原因见 judge_ex。"""
    return judge_ex(text, lang, s, deadline, on_tokens)[0]


def blocks(verdict: str) -> bool:
    return verdict in BLOCK
