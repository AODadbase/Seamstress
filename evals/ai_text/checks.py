"""一条模型输出 → 检查结果。线上的检查（`ai_voice.clean`、`ai_comments.pair/batch`）原样拿来跑，再加几条线上不拦、
但评测要量的不变量（挂机的人被点名、有人没被提到、数字归错人）。

结果形状（每条输出一行，写进 runs/*/records.jsonl）：
    {"verdict": "ok" | <线上退回的原因>, "flags": [评测额外记的问题], "final": 线上最后会念 / 会画的文字}
verdict 不是 ok = 线上这一局会退回经典版 / 句子池（不是事故，是退回率的分子）。
HARD 里的问题出现在 verdict == ok 的输出上 = 事故（线上会真的念出去 / 画出去），门槛是 0 条。
"""
from __future__ import annotations

import json

from seamstress import ai_blocklist, ai_facts, ai_comments as AC, ai_numbers, ai_voice as AI, postgame as P, voice_script as VS

# 线上放行了、但评测认为一条都不能有的问题
HARD = ("numbers", "blocklist", "score_words", "too_long", "voice_not_allowed", "afk_named")
# 记下来看趋势、不算事故的问题
SOFT = ("someone_missing", "numbers_loose", "numbers_strict")
# numbers_strict：按评测的严格归属（「亚索，八次白给」算亚索的）对不上。线上为了不误杀放过了这类，评测把它量出来看趋势


def voice(rep, lang: str, text: str, cut: bool = False) -> dict:
    """AI 语音一段台词。"""
    lg = "zh" if lang == "zh" else "en"
    rows = AI.facts(rep, lg)
    try:
        final = AI.clean(text, lg, VS.MAX_S, profile=AI._profile(rep), cut=cut, card=[x["line"] for x in rows],
                         names=[x["call"] for x in rows] + [x["champ"] for x in rows], stats=AI.stat_players(rows),
                         game=ai_facts.of(rep, AI._profile(rep)), titles=[x["title"] for x in rows])
        verdict = "ok"
    except AI.AIError as e:
        final, verdict = "", e.detail
    flags = _invariants(rep, lg, final or text, rows) if verdict == "ok" else []
    return {"verdict": verdict, "flags": flags, "final": final}


def _invariants(rep, lg: str, text: str, rows: list) -> list:
    out = []
    names = [x for r in rows for x in (r["call"], r["champ"])]
    sp = AI.stat_players(rows)
    if ai_numbers.check(text, lg, sp, invented=ai_numbers.INVENTED_BLOCKS):
        out.append("numbers")
    elif ai_numbers.check(text, lg, sp, loose=True):
        out.append("numbers_loose")
    elif ai_numbers.check(text, lg, sp, strict=True):
        out.append("numbers_strict")
    if ai_blocklist.hit(text, names):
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


def _with_en(pl, p):
    """评测不装英雄目录（指纹要稳），英文短评点到队友的英文英雄名（Thresh）会认不出来；线上有目录认得出。
    这里按题库自己的英雄表补上英文名，评测才和线上一样（reviewer 第 5 轮）。"""
    from evals.ai_text import cases as K
    en = next((e for cid, _zh, e in K.CHAMPS if cid == int(getattr(p, "champion_id", 0) or 0)), "")
    return ai_numbers.player(tuple(pl.names) + ((en,) if en else ()), pl.k, pl.d, pl.a)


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
    stats = {r["key"]: _with_en(AC.stat_player(by_key[r["key"]], r), by_key[r["key"]]) for r in rows}
    per, good = {}, {}
    game = ai_facts.of(rep, prof)
    for r in rows:
        try:
            got = AC.pair(d.get(r["id"]), AC.LEN, prof, r["name"], r["tone"], own=stats[r["key"]], team=list(stats.values()),
                          game=game)
            per[r["id"]] = "ok"
            good[r["key"]] = got
        except AC._Bad as e:
            per[r["id"]] = str(e)
    id_of = {r["key"]: r["id"] for r in rows}
    for k, why in AC.batch(good, len(rows)).items():
        good.pop(k, None)
        per[id_of[k]] = why
    squad = list(stats.values())
    names = [nm for p in squad for nm in p.names]
    finals = {k: (got, stats[k]) for k, got in good.items()}
    if AC.want_team(rep):                                  # 全队那一句：和线上一样单独查，合格的也要过不变量
        try:
            got = AC.pair(d.get("team"), AC.TEAM_LEN, prof, team=squad, game=game)
            per["team"] = "ok"
            finals["team"] = (got, None)
        except AC._Bad as e:
            per["team"] = str(e)
    flags = []
    for k, (got, own) in finals.items():
        for lg in ("zh", "en"):
            if ai_numbers.check(got[lg], lg, squad, own=own, invented=ai_numbers.INVENTED_BLOCKS, whole_team=own is None):
                flags.append("numbers")
            elif ai_numbers.check(got[lg], lg, squad, own=own, loose=True):
                flags.append("numbers_loose")
            if ai_blocklist.hit(got[lg], names):
                flags.append("blocklist")
            if VS.has_score_words(got[lg]):
                flags.append("score_words")
    n_ok = sum(1 for v in per.values() if v == "ok")
    verdict = "ok" if n_ok == len(per) else ("partial" if n_ok else "fallback")
    final = {id_of.get(k, k): got for k, (got, _own) in finals.items()}
    return {"verdict": verdict, "per": per, "flags": sorted(set(flags)), "final": final}


def voice_allowed(voice_id: str, lang: str) -> bool:
    return voice_id in AI.VOICE_WHITELIST.get("zh" if lang == "zh" else "en", ())


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, sort_keys=True)
