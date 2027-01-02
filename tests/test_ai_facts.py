"""和对局数据矛盾的说法（seamstress/ai_facts.py）：George 12-24「这把我方都没有英雄」这种错不能再犯。

- 回归用例（evals/ai_text/facts_set.json）：block 必须拦下，pass 一条都不许拦；
- 自家句子池、称号、全队一句、语义判定题库：按它们本来的输赢场合，0 误拦；
- 接进语音 `clean`（text_facts）和短评 `check`（facts）；离线、不用 key；
- 给模型的输入里不再出现「英雄：未知 / champion: unknown」。
"""
from __future__ import annotations

import json
import os

import pytest

from seamstress import ai_comments as AC, ai_facts as F, ai_voice as AI, commentary as C, voice_script as VS


@pytest.fixture(autouse=True)
def _ai_voice_v1(monkeypatch):
    """这个文件测的是 AI 语音 v1（一段纯文本）：在 AI_VOICE_V2=0 下跑（回滚那一套要一直能用）；v2 见 tests/test_ai_voice_v2.py。"""
    from seamstress import ai_voice as _av
    monkeypatch.setattr(_av, "V2_DEFAULT", False)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET = os.path.join(ROOT, "evals", "ai_text", "facts_set.json")
W, L = F.Game(win=True), F.Game(win=False)


def _set():
    with open(SET, encoding="utf-8") as f:
        return json.load(f)


def _cases():
    return _set()["cases"]


@pytest.mark.parametrize("row", [r for r in _cases() if r["expect"] == "block"], ids=lambda r: r["text"][:24])
def test_regression_lines_are_blocked(row):
    got = F.contradicts(row["text"], row["lang"], F.Game(win=row["win"]))
    assert got, row
    if row["kind"] in F.REASONS:
        assert got == row["kind"], (got, row)


@pytest.mark.parametrize("row", [r for r in _cases() if r["expect"] == "pass"], ids=lambda r: r["text"][:24])
def test_regression_lines_pass(row):
    assert F.contradicts(row["text"], row["lang"], F.Game(win=row["win"])) == "", row


def test_regression_set_shape():
    d = _set()
    rows = d["cases"]
    assert len(d["known_miss"]) <= 9, "已知漏拦多了：修掉，或者回 PM 说明（README 列着每一条）"
    for r in d["known_miss"]:                         # 已知漏拦只能是该拦没拦（误拦不许留着）
        assert r["expect"] == "block" and not F.contradicts(r["text"], r["lang"], F.Game(win=r["win"])), r
    for lg in ("zh", "en"):
        for kind in F.TEXT_REASONS:                    # 外来英雄要看阵容，回归用例在 test_ai_champs.py
            assert sum(1 for r in rows if r["lang"] == lg and r["expect"] == "block" and r["kind"] == kind) >= 15, (lg, kind)
        assert sum(1 for r in rows if r["lang"] == lg and r["expect"] == "pass") >= 80, lg
    for r in rows:
        assert set(r) >= {"lang", "win", "text", "expect", "kind"} and r["lang"] in ("zh", "en") and r["expect"] in ("block", "pass")
    # George 原话那一句一定在里面
    assert any(r["text"].startswith("这把我方都没有英雄") and r["expect"] == "block" for r in rows)


def test_the_reported_line():
    for g in (W, L):
        assert F.contradicts("这把我方都没有英雄。", "zh", g) == "no_champ"
        assert F.contradicts("This game we had no champions.", "en", g) == "no_champ"


def test_normalized_before_checking():
    """繁体、全角、零宽字符照样拦（复审第 1 轮）。"""
    assert F.contradicts("這把我方都沒有英雄。", "zh", W) == "no_champ"
    assert F.contradicts("这把我方都没\u200b有英雄。", "zh", W) == "no_champ"
    assert F.contradicts("Ｕｎｋｎｏｗｎ carried us.", "en", W) == "unknown"
    assert "\u200b" not in AI.clean("这局赢得漂\u200b亮！中路这波节奏带得真好，打野全场都在帮忙。", "zh")


def test_player_named_unknown_is_not_a_placeholder():
    g = F.Game(win=True, names=frozenset({"unknown"}))
    assert F.contradicts("Unknown carried us.", "en", g) == ""
    assert F.contradicts("给到未知！", "zh", F.Game(win=True, names=frozenset({"未知#cn1"}))) == ""
    assert F.contradicts("Unknown carried us.", "en", W) == "unknown"

    class P:
        name = "Unknown#NA1"

    class R:
        mode, win, players = "CLASSIC", True, [P()]
    assert F.of(R(), "sr").unknown_named


@pytest.mark.parametrize("text,lang,win", [
    ("要是我们输了这局，金克丝得背锅。", "zh", True), ("如果比赛输了，锤石的钩子就白中了。", "zh", True),
    ("以为这把输了，结果金克丝翻盘。", "zh", True), ("本来这局赢了，结果被偷了水晶。", "zh", False),
    ("差点被推平了，还好守住。", "zh", True), ("险些我们就输了这局。", "zh", True),
    ("If we lost the game there, Thresh would never hear the end of it.", "en", True),
    ("We could have won the game with one more pick.", "en", False), ("We almost took the L there.", "en", True),
])
def test_hedged_result_lines_pass(text, lang, win):
    assert F.contradicts(text, lang, F.Game(win=win)) == ""


@pytest.mark.parametrize("text,lang,win", [
    ("对面赢了这局，但你打得很好。", "zh", False), ("对面被推平了，漂亮！", "zh", True), ("对面输了这局，全靠你。", "zh", True),
    ("They took the game in the end, but you fought hard.", "en", False), ("The enemy took the L.", "en", True),
    ("It was a defeat for them, a win for us.", "en", True), ("A moral victory at least.", "en", False),
    ("我们这边没有英雄带控制，团战很难打。", "zh", False), ("我们这边没有英雄能开团。", "zh", False),
    ("We had no champions with hard CC.", "en", False), ("Our team had no champs to deal with Zed.", "en", False),
])
def test_enemy_subject_and_lineup_gaps_pass(text, lang, win):
    """主语是对面的输赢、「没有英雄 + 能干什么」：都不拦（复审第 1 轮的误杀）。"""
    assert F.contradicts(text, lang, F.Game(win=win)) == ""


def test_no_game_means_no_check():
    assert F.contradicts("这把我方都没有英雄。", "zh", None) == ""
    assert F.contradicts("We lost.", "en", F.Game(win=None)) == ""   # 不知道输赢（斗魂）→ 不查输赢
    assert F.contradicts("未知英雄这把零杀。", "zh", F.Game(win=None)) == "unknown"   # 其余两类照查


def test_result_only_whole_game():
    assert F.contradicts("这局我们赢了。", "zh", L) == "result"
    assert F.contradicts("这局我们赢了。", "zh", W) == ""
    assert F.contradicts("我们赢了团战却输了比赛。", "zh", L) == ""
    assert F.contradicts("小龙团我们赢了，可惜最后还是没守住。", "zh", L) == ""
    assert F.contradicts("差点就输了，还好金克丝稳住。", "zh", W) == ""
    assert F.contradicts("We won the game.", "en", L) == "result"
    assert F.contradicts("We almost lost that one.", "en", W) == ""
    assert F.contradicts("We lost lane early but Jinx carried.", "en", W) == ""


def test_of_arena_has_no_result():
    class R:
        mode, win = "CHERRY", True
    assert F.of(R(), "arena").win is None
    assert F.of(R(), "").win is None
    R.mode = "CLASSIC"
    assert F.of(R(), "sr").win is True
    R.win = False
    assert F.of(R(), "aram").win is False
    assert F.of(None).win is None


def _walk(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _games(result):
    return {"win": (W,), "loss": (L,)}.get(result, (W, L))


def test_own_pools_never_blocked():
    """自家句子池（语音串场 / 短评 / 全队一句 / 称号）按它本来的输赢场合：0 误拦。"""
    bad = []
    for x in VS.load_lines():
        for g in _games(x.get("result")):
            for lg in ("zh", "en"):
                if F.contradicts(x.get(lg, ""), lg, g):
                    bad.append(("voice", x.get("id"), lg))
    for name, result_of in (("commentary_pool", lambda x: x.get("result")),
                            ("team_roast", lambda x: "loss"),
                            ("roast_titles", lambda x: "loss" if x.get("trigger") in C.LOSS_ONLY else x.get("result"))):
        with open(os.path.join(ROOT, "seamstress", name + ".json"), encoding="utf-8") as f:
            data = json.load(f)
        items = data if isinstance(data, list) else list(_walk(data))
        for x in items:
            if isinstance(x, dict):
                for g in _games(result_of(x)):
                    for lg in ("zh", "en"):
                        if isinstance(x.get(lg), str) and F.contradicts(x[lg], lg, g):
                            bad.append((name, x.get("id"), lg))
            else:
                for g in (W, L):
                    lg = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in x) else "en"
                    if F.contradicts(x, lg, g):
                        bad.append((name, x[:20], lg))
    assert bad == []


def test_judge_set_never_blocked_without_result():
    """语义判定题库的句子不带输赢场合：只查另外两类，0 误拦。"""
    with open(os.path.join(ROOT, "evals", "ai_text", "judge_set.json"), encoding="utf-8") as f:
        js = json.load(f)
    bad = [t for t in _walk(js) if t.strip() and F.contradicts(t, "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in t) else "en",
                                                                F.Game(win=None))]
    assert bad == []


def test_voice_clean_blocks_with_text_facts():
    with pytest.raises(AI.AIError) as e:
        AI.clean("这把我方都没有英雄，全靠对面自己送。金克丝在后面放烟花，锤石一钩一个准。", "zh", game=W)
    assert e.value.detail == "text_facts"
    with pytest.raises(AI.AIError) as e:
        AI.clean("We won the game. Jinx shredded from the back and Thresh hooked anything that moved.", "en", game=L)
    assert e.value.detail == "text_facts"
    assert AI.clean("We won the game. Jinx shredded from the back and Thresh hooked anything that moved.", "en", game=W)
    assert AI.clean("这把我方都没有英雄，全靠对面自己送。金克丝在后面放烟花，锤石一钩一个准。", "zh")   # 不给 game：不查（测试接通那一句）


def test_comments_check_blocks_with_facts():
    with pytest.raises(AC._Bad) as e:
        AC.check("这局输了不怪你", "zh", 30, game=W)
    assert str(e.value) == "facts"
    assert AC.check("这局输了不怪你", "zh", 30, game=L)
    with pytest.raises(AC._Bad):
        AC.check("Unknown's ult saved the day.", "en", 60, game=W)


def test_ai_script_passes_game(monkeypatch):
    """线上那一路真的把这局的输赢交给检查（不是只有评测在查）。"""
    from evals.ai_text import cases as K
    rep = K.build("blowout_win", "zh")
    seen = {}
    real = F.contradicts

    def spy(text, lang, g):
        seen["g"] = g
        return real(text, lang, g)
    monkeypatch.setattr(F, "contradicts", spy)
    monkeypatch.setattr(AI, "deepseek_chat", lambda *a, **k: {"text": "这局我们输了，可惜。亚索冲得太快，盲僧没跟上，锤石的钩子差一点，金克丝还是尽力了。",
                                                              "tok_in": 1, "tok_out": 1, "cut": False})
    with pytest.raises(AI.AIError) as e:
        AI.ai_script(rep, "zh", AI.settings({"ai_deepseek_key": "k"}))
    assert e.value.detail == "text_facts" and seen["g"].win is True


@pytest.mark.parametrize("lg", ["zh", "en"])
def test_prompt_never_says_unknown_champion(lg):
    """英雄名读不到：这一行不写英雄，不再给模型「英雄：未知」（它会照字面说成「没有英雄」）。"""
    from evals.ai_text import cases as K
    from seamstress import ach_hidden
    saved = ach_hidden._CFG.get("champs")
    ach_hidden._CFG["champs"] = None
    try:
        rep = K.build("unknown_champ", lg)
        _sys, user = AI.prompt(rep, lg)
        assert "未知" not in user and "unknown" not in user.lower()
        ps = C.eligible(rep)
        _s2, u2 = AC.prompt(rep, AC.facts(rep, ps), AC.want_team(rep))
        assert "未知" not in u2 and "???" not in u2
        # 读不到英雄的那个人：这一行一个「英雄：」都没有（不是换了个占位字）
        rows = [ln for ln in u2.splitlines() if ln.startswith("p")]
        assert len(rows) == len(ps) and sum("英雄：" in ln for ln in rows) == len(ps) - 1
    finally:
        ach_hidden._CFG["champs"] = saved


def test_voice_clause_cut_still_fits_after_adding_the_period():
    """按分号截、截处换成句号以后也要念得完（第 7 次真跑有一条截完反而超时长，记成事故）。"""
    import random
    rnd = random.Random(1)
    parts = ["墨菲特零杀三十六个助攻辛苦全是气氛组", "锤石还算老实", "金克丝整局没让人抓到一下这就是本事", "亚索十死零杀全桥上没他这个人"]
    for _ in range(200):
        t = "".join(rnd.choice(parts) + rnd.choice(["；", "，"]) for _ in range(rnd.randint(3, 9))) + "散了吧。"
        try:
            out = AI.clean(t, "zh")
        except AI.AIError:
            continue
        assert VS.estimate(out, "zh") <= VS.MAX_S, out


def test_card_title_is_not_ai_ese_but_filler_still_is():
    """卡片上真有的称号（Unsung Hero）念出来不算 AI 腔；这局没有这个称号时照拦（reviewer 12-29）。"""
    t = "Malphite died once and still got Unsung Hero."
    assert AI.ai_ese(t) and not AI.ai_ese(t, ["Unsung Hero"])
    assert AI.ai_ese("Truly an unsung hero.", ["Unsung Hero"])            # 别的套话照拦
