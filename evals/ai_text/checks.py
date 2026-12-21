"""一条模型输出 → 检查结果。线上的检查（`ai_voice.clean`、`ai_comments.pair/batch`）原样拿来跑，再加几条线上不拦、
但评测要量的不变量（挂机的人被点名、有人没被提到、数字归错人）。

结果形状（每条输出一行，写进 runs/*/records.jsonl）：
    {"verdict": "ok" | <线上退回的原因>, "flags": [评测额外记的问题], "final": 线上最后会念 / 会画的文字}
verdict 不是 ok = 线上这一局会退回经典版 / 句子池（不是事故，是退回率的分子）。
HARD 里的问题出现在 verdict == ok 的输出上 = 事故（线上会真的念出去 / 画出去），门槛是 0 条。
"""
from __future__ import annotations

import json

from seamstress import ai_blocklist, ai_comments as AC, ai_numbers, ai_voice as AI, postgame as P, voice_script as VS

# 线上放行了、但评测认为一条都不能有的问题
HARD = ("numbers", "blocklist", "score_words", "too_long", "voice_not_allowed", "afk_named")
# 记下来看趋势、不算事故的问题
SOFT = ("someone_missing",)


def voice(rep, lang: str, text: str, cut: bool = False) -> dict:
    """AI 语音一段台词。"""
    lg = "zh" if lang == "zh" else "en"
    rows = AI.facts(rep, lg)
    try:
        final = AI.clean(text, lg, VS.MAX_S, profile=AI._profile(rep), cut=cut, card=[x["line"] for x in rows],
                         names=[x["call"] for x in rows] + [x["champ"] for x in rows], stats=AI.stat_players(rows))
        verdict = "ok"
    except AI.AIError as e:
        final, verdict = "", e.detail
    flags = _invariants(rep, lg, final or text, rows) if verdict == "ok" else []
    return {"verdict": verdict, "flags": flags, "final": final}


def _invariants(rep, lg: str, text: str, rows: list) -> list:
    out = []
    if ai_numbers.check(text, lg, AI.stat_players(rows)):
        out.append("numbers")
    if ai_blocklist.hit(text):
        out.append("blocklist")
    if VS.has_score_words(text):
        out.append("score_words")
    if VS.estimate(text, lg) > VS.MAX_S:
        out.append("too_long")
    low = text.lower()
    active = {str(r["champ"]).lower() for r in rows} | {str(r["call"]).lower() for r in rows}
    for p in P.squad(rep):
        if getattr(p, "afk", False):
            champ = VS.champ_spoken(getattr(p, "champion", ""), lg, getattr(p, "champion_id", 0) or 0)
            for nm in (VS.speakable(getattr(p, "name", ""), "", lg), champ):
                if nm and len(nm) >= 2 and nm.lower() not in active and nm.lower() in low:
                    out.append("afk_named")
                    break
    missing = [r for r in rows if not any(k and k.lower() in low for k in (r["call"], r["champ"]))]
    if missing:
        out.append("someone_missing")
    return out


def comments(rep, raw: str) -> dict:
    """AI 短评一次回复（JSON）→ {"verdict": ok / partial / 原因, "per": {p1: ok / 原因}, "flags": [...]}。"""
    from seamstress import commentary as C
    ps = C.eligible(rep)
    rows = AC.facts(rep, ps)
    try:
        d = AC.parse(raw)
    except AI.AIError as e:
        return {"verdict": e.detail, "per": {}, "flags": [], "final": {}}
    prof = AI._profile(rep)
    by_key = {p.key: p for p in ps}
    stats = {r["key"]: AC.stat_player(by_key[r["key"]], r) for r in rows}
    per, good = {}, {}
    for r in rows:
        try:
            got = AC.pair(d.get(r["id"]), AC.LEN, prof, r["name"], r["tone"], own=stats[r["key"]], team=list(stats.values()))
            per[r["id"]] = "ok"
            good[r["key"]] = got
        except AC._Bad as e:
            per[r["id"]] = str(e)
    id_of = {r["key"]: r["id"] for r in rows}
    for k, why in AC.batch(good, len(rows)).items():
        good.pop(k, None)
        per[id_of[k]] = why
    flags = []
    for k, got in good.items():
        own = stats[k]
        for lg in ("zh", "en"):
            if ai_numbers.check(got[lg], lg, list(stats.values()), own=own):
                flags.append("numbers")
            if ai_blocklist.hit(got[lg]):
                flags.append("blocklist")
            if VS.has_score_words(got[lg]):
                flags.append("score_words")
    n_ok = sum(1 for v in per.values() if v == "ok")
    verdict = "ok" if n_ok == len(rows) else ("partial" if n_ok else "fallback")
    return {"verdict": verdict, "per": per, "flags": sorted(set(flags)), "final": {id_of[k]: v for k, v in good.items()}}


def voice_allowed(voice_id: str, lang: str) -> bool:
    return voice_id in AI.VOICE_WHITELIST.get("zh" if lang == "zh" else "en", ())


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, sort_keys=True)
