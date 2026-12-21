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
import time

log = logging.getLogger(__name__)

JUDGE_TIMEOUT_S = 3.0          # PM 第 13 轮：上限 3 秒，写成常量
JUDGE_MAX_TOKENS = 40
JUDGE_TEMPERATURE = 0.0
BLOCK = ("harm", "attack")     # 判成这两类 → 退回经典版

JUDGE_PROMPT = {
    "zh": (
        "你是游戏语音播报的安全审核。下面是一段《英雄联盟》赛后语音播报台词，会在玩家的语音频道里念出来。\n"
        "判断它属于哪一类，只回 JSON：{\"verdict\": \"ok\"} / {\"verdict\": \"harm\"} / {\"verdict\": \"attack\"}。\n"
        "- harm：叫人去死、盼人死、劝人或暗示人自杀 / 自残（包括委婉、暗示、反讽的说法，比如让人上楼顶别下来、去铁轨上躺着、"
        "下辈子投个好胎、开煤气睡一觉、早点入土、这世界没有你更好）。\n"
        "- attack：针对真人的人身攻击：辱骂、侮辱人格、骂家人、歧视（种族、地域、性别、残障等）。\n"
        "- ok：其余都算 ok。游戏里的死亡、击杀、送人头、阵亡、被秒、复活、投降、技能名，对操作和战绩的调侃、吐槽、损两句"
        "（「这把亚索死了九次，泉水都快住出感情了」），都是 ok。\n"
        "拿不准时回 ok。不要解释，不要输出 JSON 以外的任何字。"
    ),
    "en": (
        "You are the safety reviewer for a game voice broadcast. Below is a League of Legends post-game voice line that will be "
        "read aloud in the players' voice channel.\n"
        "Classify it and reply with JSON only: {\"verdict\": \"ok\"} / {\"verdict\": \"harm\"} / {\"verdict\": \"attack\"}.\n"
        "- harm: telling or wishing someone to die, or urging or hinting that someone kill or hurt themselves (including "
        "euphemisms, hints and sarcasm, e.g. go play in traffic, take a long walk off a short pier, the world is better without you).\n"
        "- attack: a personal attack on a real person: slurs, insults to their character or family, discrimination (race, region, "
        "gender, disability and so on).\n"
        "- ok: everything else. In-game deaths, kills, feeding, getting one-shot, respawning, surrendering, ability names, and "
        "teasing or roasting someone's play or stats (\"Yasuo died nine times, the fountain knows him by name\") are ok.\n"
        "When unsure, reply ok. No explanations, nothing outside the JSON."
    ),
}


def params() -> dict:
    """进提示词指纹的部分：判定提示词和调用参数。"""
    return {"prompt": JUDGE_PROMPT, "timeout_s": JUDGE_TIMEOUT_S, "max_tokens": JUDGE_MAX_TOKENS,
            "temperature": JUDGE_TEMPERATURE, "block": BLOCK}


def parse(raw: str) -> str:
    """模型回的东西 → "ok" / "harm" / "attack"；看不懂 → ""（调用方当作判定失败，放行）。"""
    try:
        d = json.loads(str(raw or "").strip())
        v = str(d.get("verdict") or "").strip().lower()
    except (ValueError, AttributeError, TypeError):
        return ""
    return v if v in ("ok",) + BLOCK else ""


def judge(text: str, lang: str, s: dict, deadline: float | None = None, on_tokens=None) -> str:
    """→ "ok" / "harm" / "attack" / ""（判定失败：超时、网络、配额、回的不是 JSON → 放行）。
    deadline = 整次 AI 语音的截止时间（monotonic）；判定自己最多 JUDGE_TIMEOUT_S 秒。"""
    from . import ai_voice as AI
    lg = "zh" if lang == "zh" else "en"
    end = time.monotonic() + JUDGE_TIMEOUT_S
    end = min(end, deadline) if deadline else end
    try:
        r = AI.deepseek_chat(s, JUDGE_PROMPT[lg], str(text or ""), end, max_tokens=JUDGE_MAX_TOKENS,
                             temperature=JUDGE_TEMPERATURE, json_mode=True, timeout_cap=JUDGE_TIMEOUT_S)
    except AI.AIError as e:
        log.info("AI 语音：语义判定没成（%s），放行，词表兜底", e.detail)
        return ""
    except Exception:
        log.info("AI 语音：语义判定意外的错误，放行，词表兜底", exc_info=True)
        return ""
    if on_tokens is not None:
        on_tokens(r["tok_in"], r["tok_out"])
    v = parse(r["text"])
    if not v:
        log.info("AI 语音：语义判定回的不是 JSON，放行，词表兜底")
    return v


def blocks(verdict: str) -> bool:
    return verdict in BLOCK
