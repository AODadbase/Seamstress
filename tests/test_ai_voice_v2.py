"""AI 语音 v2（设计页 seamstress-design/ai-voice-v2/DESIGN.md 第 4 版 §12 的测试清单）。全部离线：模型的回复用 `ask` 注入或假 HTTP，
不靠睡眠（播放时限那条按比例缩小时间）。

覆盖：覆盖和句数、第一句点名（名字 / 英雄 / 外号 / 代称）、小句归属、褒贬两层（词表层含否定、排除词；判定层只记不拦）、
排名说法（整张表、并列、挂机不参与、没给的维度、三杀歧义、排他说法、换算说法）、open / close 的限制、砍法顺序、
备选 / 重写 / 补位 / 降级、播放时限（最坏耗时念完 40 秒稿）、系统声音不加速、粗口开关只管语音、示范和定标集不重合、
AI_VOICE_V2=0 逐项回到 v1、云端总入口关语音 / 上限不花 DeepSeek。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import threading
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.ai_text import cases as K  # noqa: E402
from seamstress import ai_comments as AC, ai_judge as AJ, ai_voice as AV, ai_voice2 as V2, commentary as C  # noqa: E402
from seamstress import tts, voice as V, voice_script as VS  # noqa: E402
from tests.test_r212_voice import FakeGuild, FakePerms, make_lib  # noqa: E402
from tests.test_r214_ai_voice import DS_KEY, Day, FakeHTTP, ai_general, cast, http, usage  # noqa: E402,F401

CALIB = os.path.join(ROOT, "evals", "ai_text", "harsh_calib.json")


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


S = AV.settings({"ai_deepseek_key": DS_KEY})


def rep_of(case="blowout_win", lang="zh"):
    return K.build(case, lang)


def ro_ctx(rep, lang="zh", **over):
    ro = V2.roster(rep, lang)
    return ro, V2.context(rep, ro, AV.settings({"ai_deepseek_key": DS_KEY, **over}))


def row(ro, rid):
    return next(r for r in ro["rows"] if r["id"] == rid)


def ok(text, rid, ro, ctx):
    try:
        V2.check_line(text, row(ro, rid) if rid else None, ro, ctx)
        return ""
    except V2.Bad as e:
        return str(e)


class Asker:
    """假的 DeepSeek：写词回 replies 里的下一份（用完就重复最后一份）；判定回 judge。记下每次请求。"""

    def __init__(self, *replies, judge=None):
        self.replies = list(replies)
        self.judge = judge or {"verdict": "ok"}
        self.calls = []

    def __call__(self, system, user, end):
        is_judge = system in AJ.JUDGE_PROMPT_V2.values()
        self.calls.append(("judge" if is_judge else "write", user))
        if is_judge:
            body = self.judge(user) if callable(self.judge) else self.judge
            return {"text": json.dumps(body), "tok_in": 10, "tok_out": 5}
        n = len([c for c in self.calls if c[0] == "write"]) - 1
        r = self.replies[min(n, len(self.replies) - 1)]
        return {"text": r if isinstance(r, str) else json.dumps(r, ensure_ascii=False), "tok_in": 100, "tok_out": 50}

    def writes(self):
        return [u for k, u in self.calls if k == "write"]


# 题库「大胜」这一局（中文）的念的顺序：p1 亚索 6/1/14（夸）、p2 盲僧 2/3/12（夸）、p3 金克丝 3/2/19（轻损）、
# p4 锤石 15/0/8（轻损，伤害全队最高）、p5 墨菲特 5/1/9（最强、本局最佳）。测试先核对这个前提。
GOOD = {"open": "这局赢得像在对面家里开会。",
        "p1": "亚索六个头只死一次，风男今天是真快乐。", "p1b": "亚索六个头只倒一次。",
        "p2": "瞎子两个头三次倒，血亏一条命。", "p2b": "盲僧十二个助攻。",
        "p3": "金克丝三个头两次倒，十九个助攻全在蹭。", "p3b": "金克丝十九个助攻。",
        "p4": "锤石十五个头，这局的数据挺会挑。", "p4b": "锤石十五个头。",
        "p5": "墨菲特五个头只倒一次，本局最佳。对面后排见了他，像见了收税的。", "p5b": "石头人本局最佳。",
        "close": "四个人在打架，一个人在看复活读秒。"}


def test_blowout_roster_is_what_the_tests_assume():
    ro = V2.roster(rep_of(), "zh")
    got = [(r["id"], r["role"], r["tone"], r["champ"], (r["k"], r["d"], r["a"])) for r in ro["rows"]]
    assert got == [("p1", "mid", "praise", "亚索", (6, 1, 14)), ("p2", "mid", "praise", "盲僧", (2, 3, 12)),
                   ("p3", "mid", "tease", "金克丝", (3, 2, 19)), ("p4", "mid", "tease", "锤石", (15, 0, 8)),
                   ("p5", "best", "praise", "墨菲特", (5, 1, 9))]
    assert row(ro, "p4")["p"].key in ro["table"]["max"]["damage"] and row(ro, "p5")["mvp"]


# ================================================================ 顺序、角色、目标时长、提示词
def test_order_is_middle_then_best_then_worst_then_afk():
    ro = V2.roster(rep_of("afk_teammate"), "zh")
    roles = [r["role"] for r in ro["rows"]]
    assert roles == ["mid", "mid", "mid", "best", "afk"]
    rep = rep_of("aram_loss")
    ro = V2.roster(rep, "zh")
    assert [r["role"] for r in ro["rows"]] == ["mid", "mid", "mid", "best", "worst"]
    assert VS.poor(rep, row(ro, "p5")["p"])


def test_no_worst_when_the_last_player_is_not_actually_bad():
    rep = rep_of()
    ro = V2.roster(rep, "zh")
    last = [p for p in __import__("seamstress.postgame", fromlist=["x"]).squad(rep) if not p.afk][-1]
    assert not VS.poor(rep, last) and "worst" not in [r["role"] for r in ro["rows"]]


def test_afk_players_are_covered_but_not_ranked():
    rep = rep_of("afk_teammate")
    ro = V2.roster(rep, "zh")
    afk = row(ro, "p5")
    assert afk["afk"] and afk["claims"] == ["全程挂机"]
    assert all(afk["key"] not in ks for side in ("max", "min") for ks in ro["table"][side].values())
    assert ro["table"]["min"].get("kills") and afk["key"] not in ro["table"]["min"]["kills"]   # 0 杀的挂机的人不算「击杀最少」


def test_target_seconds_count_afk_as_half():
    assert V2.target_s([{"role": "mid"}] * 5) == 31
    assert V2.target_s([{"role": "mid"}] * 2) == 16
    assert V2.target_s([{"role": "mid"}] * 4 + [{"role": "afk"}]) == 28.5
    assert V2.target_s([{"role": "mid"}] * 10) == V2.AI_MAX_S


def test_claims_given_to_the_model_never_fight_the_tone():
    for case in K.ids():
        for lg in ("zh", "en"):
            ro = V2.roster(rep_of(case, lg), lg)
            for r in ro["rows"]:
                assert len(r["claims"]) <= 3
                for c in r["claims"]:
                    key = next(k for k, v in V2.CLAIM_TEXT[lg].items() if v == c)
                    d = -1 if key == "afk" else 1 if key in ("zero", "mvp", 3, 4, 5) else V2.DIR[key]
                    assert d == 0 or (d > 0) == (r["tone"] == "praise"), (case, lg, r["id"], r["tone"], c)


def test_prompt_lists_people_in_speaking_order_with_tags_and_no_numbers_beyond_kda():
    rep = rep_of("aram_loss")
    system, user = V2.prompt(rep, "zh", [])
    ids = re.findall(r"^(p\d+)", user, re.M)
    assert ids == ["p1", "p2", "p3", "p4", "p5"]
    assert "p4（压轴·最强）" in user and "p5（压轴·最坑）" in user
    assert '"p5b"' in system and '"open"' in system and '"close"' in system and "JSON" in system
    assert "31 秒" in system or str(int(V2.target_s(V2.roster(rep, "zh")["rows"]))) in system
    for bad in ("评分", "分数", "权重", "伤害 ", "damage:"):
        assert bad not in user
    system_en, user_en = V2.prompt(rep_of("aram_loss", "en"), "en", [])
    assert "(closer: best)" in user_en and '"p5b"' in system_en and not re.search(r"[\u4e00-\u9fff]", system_en + user_en)


def test_alias_is_used_as_the_call_and_counts_as_naming(monkeypatch):
    rep = rep_of()
    import seamstress.postgame as P
    p = P.squad(rep)[0]
    p.alias = "老板娘"
    ro, ctx = ro_ctx(rep)
    r = next(x for x in ro["rows"] if x["key"] == p.key)
    assert r["call"] == "老板娘" and "老板娘" in r["refs"]
    assert ok(f"老板娘{r['k']}个头。".replace(str(r['k']), "五"), r["id"], ro, ctx) == "" and r["k"] == 5
    system, user = V2.prompt(rep, "zh", [], ro)
    assert "称呼：老板娘" in user


# ================================================================ N1：覆盖、句数、第一句点名
@pytest.mark.parametrize("text,why", [
    ("亚索六个头只死一次。", ""), ("快乐风男六个头只死一次。", ""), ("Sona酱六个头只死一次。", ""),
    ("他六个头只死一次。", "first_name"), ("六个头只死一次，风男真快乐。", "first_name"), ("这位六个头只死一次。", "first_name"),
    ("六个头只死一次。亚索今天是真快乐。", "first_name"),
])
def test_first_sentence_must_name_the_player(text, why):
    ro, ctx = ro_ctx(rep_of())
    assert ok(text, "p1", ro, ctx) == why


def test_every_player_is_covered_and_in_order():
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD))
    assert out["v2"] and out["meta"]["pool"] == 0 and out["meta"]["first_bad"] == {}
    t = out["text"]
    pos = [t.index(x) for x in ("这局赢得", "亚索", "瞎子", "金克丝", "锤石", "墨菲特", "四个人在打架")]
    assert pos == sorted(pos)
    assert 20 < out["est"] <= V2.AI_MAX_S


def test_best_with_one_sentence_is_rewritten_then_accepted_as_one():
    one = dict(GOOD, p5="墨菲特五个头只倒一次，本局最佳。")
    a = Asker(one, {"p5": "墨菲特五个头只倒一次，本局最佳。对面的刀砍在石头上。"})
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert len(a.writes()) == 2 and "只重写 p5" in a.writes()[1] and "句数不够" in a.writes()[1]
    assert "砍在石头上" in out["text"]
    a = Asker(one, {"p5": "墨菲特五个头。"})                       # 重写还是一句：留原来那句（合格的事实），不补位
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert "墨菲特五个头只倒一次，本局最佳。" in out["text"] and out["meta"]["pool"] == 0


# ================================================================ 小句归属
def test_clause_naming_another_teammate_is_checked_against_that_teammate():
    ro, ctx = ro_ctx(rep_of())
    assert ok("亚索六个头，锤石伤害全队最高。", "p1", ro, ctx) == "tone_dir"    # 锤石是轻损：正面排名说法不许
    assert ok("亚索六个头，瞎子伤害全队最高。", "p1", ro, ctx) == "rank"        # 说到瞎子身上：瞎子不是最高
    assert ok("亚索六个头只死一次，伤害全队最高。", "p1", ro, ctx) == "rank"    # 没点别人：归亚索


def test_two_people_in_one_clause_skip_the_lexicon_but_both_must_match_rankings():
    ro, ctx = ro_ctx(rep_of())
    assert ok("亚索六个头，瞎子和金克丝一起梦游。", "p1", ro, ctx) == ""         # 词表层跳过（交给判定层）
    assert ok("亚索六个头，锤石和墨菲特伤害全队最高。", "p1", ro, ctx) == "rank"  # 两个人都要对得上


def test_longer_name_wins_over_a_shorter_one_inside_it():
    rows = [{"id": "p1", "refs": ("小鱼",)}, {"id": "p2", "refs": ("小鱼人",)}]
    assert V2.mentions("小鱼人零助攻", rows, "zh") == ["p2"]
    assert V2.mentions("小鱼和小鱼人", rows, "zh") == ["p1", "p2"]


# ================================================================ N2 词表层
@pytest.mark.parametrize("rid,text,why", [
    ("p1", "亚索六个头只死一次，纯白给。", "tone_dir"),          # 夸：负面词
    ("p1", "亚索六个头只死一次，没白给。", ""),                  # 前面有否定
    ("p1", "亚索六个头只死一次，被坑了也没崩。", ""),             # 「被坑」不算
    ("p1", "亚索六个头只死一次，点的菜单很讲究。", ""),           # 「菜单」不算
    ("p3", "金克丝十九个助攻，带飞全队。", "tone_dir"),          # 轻损：正面词
    ("p3", "金克丝三个头两次倒，有点下饭。", "tone_dir"),         # 轻损：最坑那一档
    ("p3", "金克丝三个头两次倒，梦游。", ""),                    # 轻损可以轻负
    ("p4", "锤石一次没死。", "tone_dir"),                       # 轻损：「一次没死」是正面排名说法
    ("p5", "墨菲特五个头只倒一次，有点梦游。", "tone_dir"),
])
def test_lexicon_direction(rid, text, why):
    ro, ctx = ro_ctx(rep_of())
    assert ok(text, rid, ro, ctx) == why


def test_roast_must_not_praise_and_afk_is_negative():
    rep = rep_of("aram_loss")
    ro, ctx = ro_ctx(rep)
    w = row(ro, "p5")
    assert w["tone"] == "roast"
    assert ok(f"{w['champ']}{VS.champ_spoken(w['champ'], 'zh')}带飞。", "p5", ro, ctx) == "tone_dir"
    assert ok(f"{w['champ']}四个头四次倒，白给。", "p5", ro, ctx) == ""
    ro2, ctx2 = ro_ctx(rep_of("afk_teammate"))
    a = row(ro2, "p5")
    assert ok(f"{a['champ']}全程挂机，操作就是没有操作。", "p5", ro2, ctx2) == ""
    assert ok(f"{a['champ']}全程挂机，还是大腿。", "p5", ro2, ctx2) == "tone_dir"


def test_judge_tone_is_recorded_but_not_enforced_until_the_eval_passes(monkeypatch):
    j = {"verdict": "ok", "tone": {"p1": "-", "p2": "+", "p3": "+", "p4": "0", "p5": "+"}}
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge=j))
    assert V2.TONE_JUDGE_LIVE is False
    assert out["meta"]["tone_judge"] == {"p1": "-", "p3": "+"} and out["meta"]["rewrite"] == 0
    # 夸档中间的人 0 也行；最强要 +
    j2 = {"verdict": "ok", "tone": {"p1": "0", "p5": "0"}}
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge=j2))
    assert out["meta"]["tone_judge"] == {"p5": "0"}
    monkeypatch.setattr(V2, "TONE_JUDGE_LIVE", True)              # 打开以后：判错的人进重写
    a = Asker(GOOD, {"p1": "亚索六个头只死一次，手是热的。"}, judge=lambda u: j if "p2:" in u else {"verdict": "ok"})
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert out["meta"]["rewrite_asked"] == 2 and "手是热的" in out["text"]


def test_judge_harm_means_classic_and_judge_failure_is_fail_open():
    with pytest.raises(AV.AIError) as e:
        V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge={"verdict": "harm"}))
    assert e.value.detail == "text_judge"
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge=lambda u: "not json"))
    assert out["meta"]["judge_skipped"] == "bad_output" and out["text"]


def test_judge_v2_parse():
    assert AJ.parse_v2('{"verdict": "ok", "tone": {"p1": "+", "p2": "negative", "open": "+", "p3": "?"}}') == ("ok", {"p1": "+", "p2": "-"})
    assert AJ.parse_v2('{"verdict": "attack"}') == ("attack", {})
    assert AJ.parse_v2("oops") == ("", {})
    assert AJ.JUDGE_MAX_TOKENS_V2 == 120 and AJ.JUDGE_MAX_TOKENS == 40


# ================================================================ N3 排名说法
@pytest.mark.parametrize("rid,text,why", [
    ("p4", "锤石十五个头，伤害全队最高，数据挺会挑。", "tone_dir"),   # 对，但轻损不许正面
    ("p1", "亚索伤害全队最高。", "rank"),
    ("p2", "瞎子伤害全队最低。", "tone_dir"),                        # 对（瞎子最低），但他是夸档：负面不许
    ("p5", "墨菲特补刀全队最低。", "rank"),                          # 没在表里的维度 = 编造
    ("p5", "墨菲特本局最佳。", ""),
    ("p1", "亚索本局最佳。", "rank"),
    ("p5", "墨菲特伤害全场最高。", "rank"),                          # 全场 = 十个人
    ("p5", "墨菲特拿了个五杀。", "rank"),                            # 单独的五杀 = 连杀：他没有
    ("p5", "墨菲特三杀一死。", "numbers"),                           # 后面接死 = 击杀个数：交给数字核对
    ("p5", "墨菲特五个头只倒一次，一个人带了全队。", "exclusive"),     # 排他：击杀和伤害都不是唯一第一
    ("p5", "墨菲特五个头只倒一次，一个人在看风景。", ""),             # 「一个人在……」不算排他
])
def test_rank_claims(rid, text, why):
    ro, ctx = ro_ctx(rep_of())
    assert ok(text, rid, ro, ctx) == why


def test_exclusive_passes_for_the_unique_leader():
    rep = rep_of()
    ro, ctx = ro_ctx(rep)
    p4 = row(ro, "p4")["p"]
    p4.kills = 15
    assert ro["table"]["umax"]["damage"] == p4.key and ro["table"]["umax"]["kills"] == p4.key
    row(ro, "p4")["tone"] = "praise"
    assert ok("锤石十五个头，这局是他一个人打出来的。", "p4", ro, ctx) == ""
    assert ok("锤石十五个头，全队就他在输出。", "p4", ro, ctx) == ""
    assert ok("亚索六个头，全队就他在输出。", "p1", ro, ctx) == "exclusive"


def test_ties_count_for_both_players():
    rep = rep_of()
    ro = V2.roster(rep, "zh")
    a, b = row(ro, "p1")["p"], row(ro, "p2")["p"]
    top = max(V2._val(p, "damage") for p in [r["p"] for r in ro["rows"]])
    a.damage = b.damage = top + 1
    ro, ctx = ro_ctx(rep)
    assert ro["table"]["max"]["damage"] == {a.key, b.key} and ro["table"]["umax"]["damage"] == ""
    assert ok("亚索六个头只死一次，伤害全队最高。", "p1", ro, ctx) == ""
    assert ok("瞎子两个头，伤害全队最高。", "p2", ro, ctx) == ""


@pytest.mark.parametrize("text,why", [
    ("瞎子两个头三次倒，血亏一条命。", ""), ("瞎子两个头三次倒，亏一条命。", ""), ("瞎子两个头三次倒，亏两条命。", "convert"),
    ("瞎子两个头三次倒，打平。", "convert"), ("瞎子两个头三次倒，一换一。", "convert"), ("瞎子两个头三次倒，不亏。", "convert"),
    ("瞎子两个头三次倒，赚了。", "convert"), ("瞎子两个头三次倒，对面赚了。", ""),                    # 说的是对面：不算
    ("瞎子十二个助攻，打平了一整局的节奏。", ""),                                                    # 同一句没说击杀 / 死亡：不算换算
])
def test_kill_death_conversions(text, why):
    ro, ctx = ro_ctx(rep_of())
    assert ok(text, "p2", ro, ctx) == why


def test_english_rank_conversion_and_multikill():
    ro, ctx = ro_ctx(rep_of(lang="en"), "en")
    assert ok("Lee Sin went two and three, down a life on the trade.", "p2", ro, ctx) == ""
    assert ok("Lee Sin went two and three, broke even.", "p2", ro, ctx) == "convert"
    assert ok("Yasuo had the most damage on the team.", "p1", ro, ctx) == "rank"
    assert ok("Malphite got a pentakill.", "p5", ro, ctx) == "rank"
    assert ok("Malphite, MVP. Their backline reached for their wallets.", "p5", ro, ctx) == ""
    assert ok("Jinx was AFK.", "p3", ro, ctx) == "afk_claim"


def test_afk_can_only_be_said_about_the_flagged_player():
    ro, ctx = ro_ctx(rep_of())
    assert ok("亚索挂机了一整局。", "p1", ro, ctx) == "afk_claim"
    assert ok("亚索六个头，没挂机。", "p1", ro, ctx) == ""
    assert ok("有人挂机，赢得很轻松。", None, ro, ctx) == "afk_claim"
    ro2, ctx2 = ro_ctx(rep_of("afk_teammate"))
    assert ok("有人挂机，四打五赢了。", None, ro2, ctx2) == ""


def test_open_and_close_have_no_numbers_or_rankings():
    ro, ctx = ro_ctx(rep_of())
    assert ok("四个人在打架，一个人在看复活读秒。", None, ro, ctx) == ""
    assert ok("伤害全队最低的人在看戏。", None, ro, ctx) == "rank"
    assert ok("全队三十一个头。", None, ro, ctx) == "numbers"
    assert ok("墨菲特那边很热闹，梦游。", None, ro, ctx) == "tone_dir"      # 点到人：按那个人查方向
    out = V2.script(rep_of(), "zh", S, ask=Asker(dict(GOOD, open="全队三十一个头。", close="伤害全队最低的人在看戏。")))
    assert not out["meta"]["opening"] and not out["meta"]["closing"] and "三十一" not in out["text"]


def test_old_fact_checks_still_run_per_line():
    ro, ctx = ro_ctx(rep_of())
    assert ok("亚索七个头只死一次。", "p1", ro, ctx) == "numbers"
    assert ok("亚索六个头，可惜输了。", "p1", ro, ctx) == "facts"
    assert ok("亚索六个头，比提莫还快乐。", "p1", ro, ctx) == "champ"
    assert ok("亚索六个头，评分很高。", "p1", ro, ctx) == "score_words"
    assert ok("Yasuo six kills.", "p1", ro, ctx) == "lang"
    ro3, ctx3 = ro_ctx(rep_of("aram_loss"))
    assert ok(f"{row(ro3, 'p1')['champ']}零个头，对线被压。", "p1", ro3, ctx3) == "mode"
    with pytest.raises(V2.Fatal):
        V2.check_line("亚索六个头，傻逼。", row(ro, "p1"), ro, ctx)


def test_style_rules_are_gone_or_metrics_only():
    ro, ctx = ro_ctx(rep_of())
    assert ok("亚索六个头只死一次，表现出色。", "p1", ro, ctx) == ""          # AI 腔：不作废，只记
    card = row(ro, "p1")["line"]
    assert ok("亚索：" + card, "p1", ro, ctx) == ""                          # 念卡片：不作废
    out = V2.script(rep_of(), "zh", S, ask=Asker(dict(GOOD, p1="亚索六个头只死一次，表现出色。")))
    assert out["meta"]["ai_ese"] is True


# ================================================================ 备选、重写、补位、降级
def test_alternate_replaces_a_bad_line_without_a_rewrite():
    a = Asker(dict(GOOD, p1="亚索七个头只死一次。"))
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert len(a.writes()) == 1 and out["meta"]["alt_used"] == 1 and "亚索六个头只倒一次" in out["text"]
    assert out["meta"]["first_bad"] == {"p1": "numbers"}


def test_rewrite_only_the_failing_players_then_pool_fill():
    bad = dict(GOOD, p1="亚索七个头。", p1b="亚索八个头。")
    a = Asker(bad, {"p1": "亚索六个头，手是热的。"})
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert "只重写 p1" in a.writes()[1] and "p1：击杀" in a.writes()[1] and "手是热的" in out["text"]
    a = Asker(bad, {"p1": "亚索九个头。"})
    out = V2.script(rep_of(), "zh", S, ask=a)
    card = row(V2.roster(rep_of(), "zh"), "p1")["line"]
    assert out["meta"]["pool"] == 1 and f"Sona酱：{card}" in out["text"]


def test_no_rewrite_when_time_is_short(monkeypatch):
    bad = dict(GOOD, p1="亚索七个头。", p1b="亚索八个头。")
    a = Asker(bad, {"p1": "亚索六个头。"})
    out = V2.script(rep_of(), "zh", S, ask=a, deadline=time.monotonic() + V2.REWRITE_MIN_S - 0.5)
    assert len(a.writes()) == 1 and out["meta"]["pool"] == 1 and out["meta"]["rewrite"] == 0


def test_more_than_half_pool_filled_means_classic():
    bad = {k: ("某人零个头。" if k.startswith("p") else v) for k, v in GOOD.items()}
    with pytest.raises(AV.AIError) as e:
        V2.script(rep_of(), "zh", S, ask=Asker(bad, {}))
    assert e.value.detail == "text_pool"


def test_broken_json_is_salvaged_per_player_and_empty_json_is_classic():
    raw = json.dumps(GOOD, ensure_ascii=False)[:-40]                 # 截掉尾巴：整份坏了
    out = V2.script(rep_of(), "zh", S, ask=Asker(raw, {}))
    assert out["meta"]["salvaged"] and "亚索六个头" in out["text"]
    with pytest.raises(AV.AIError) as e:
        V2.script(rep_of(), "zh", S, ask=Asker("not json at all"))
    assert e.value.detail == "text_bad_json"


def test_afk_player_without_a_line_is_filled_from_the_fact():
    ro = V2.roster(rep_of("afk_teammate"), "zh")
    a = row(ro, "p5")
    assert V2.pool_line(a, "zh") == f"{a['call']}全程挂机。"


# ================================================================ 砍法（§5.1）
def _ro_fake(lg="zh"):
    rows = [{"id": "p1", "role": "mid"}, {"id": "p2", "role": "mid"}, {"id": "p3", "role": "best"}, {"id": "p4", "role": "worst"}]
    return {"rows": rows, "lg": lg}


def test_cut_order_open_close_middle_then_third_sentences():
    ro = _ro_fake()
    s45 = "一" * 45 + "。"                                          # 约 10.3 秒

    def cut(pad):
        lines = {"p1": s45 + "中间第二句。", "p2": "中间" + "二" * pad + "。", "p3": "最强第一句。" + s45 + "最强第三句。",
                 "p4": "最坑第一句。" + s45 + "最坑第三句。"}
        text, cuts = V2.assemble("开头一句。", lines, "收尾一句。", ro)
        assert VS.estimate(text, "zh") <= V2.AI_MAX_S and "最强第一句" in text and "最坑第一句" in text
        return [x for x in ("开头一句", "收尾一句", "中间第二句", "最坑第三句", "最强第三句") if x not in text], cuts
    assert cut(1) == (["开头一句", "收尾一句"], 2)
    assert cut(8) == (["开头一句", "收尾一句", "中间第二句"], 3)
    assert cut(14) == (["开头一句", "收尾一句", "中间第二句", "最坑第三句"], 4)          # 第 3 句最后才动，从后往前
    assert cut(20) == (["开头一句", "收尾一句", "中间第二句", "最坑第三句", "最强第三句"], 5)


def test_first_sentences_are_never_cut_and_too_long_is_classic():
    ro = _ro_fake()
    s20 = "一二三四五六七八九十" * 8 + "。"
    with pytest.raises(V2.Fatal) as e:
        V2.assemble("", {"p1": s20, "p2": s20, "p3": "好。" + s20, "p4": "坏。好。"}, "", ro)
    assert str(e.value) == "text_too_long"


def test_short_five_player_game_is_recorded_not_rejected():
    short = {k: v for k, v in GOOD.items() if not k.endswith("b")}
    short.update(open="", close="", p5="墨菲特五个头。本局最佳。")
    short = {k: v.split("，")[0].rstrip("。") + "。" if v and k != "p5" else v for k, v in short.items()}
    out = V2.script(rep_of(), "zh", S, ask=Asker(short, {}))
    assert out["meta"]["short"] is True and out["text"]


# ================================================================ 播放时限、加速、系统声音
def test_play_deadline_is_audio_plus_overhead_for_v2_only():
    assert V.PLAY_OVERHEAD_S == V.CLAIM_S + V.CONNECT_S + V.DAVE_WAIT_S + V.LEAVE_S + V.PLAY_MARGIN_S == 27
    assert V.play_deadline_s(40, {"v2": True}) == 67 and V.play_deadline_s(5, {"v2": True}) == V.DEADLINE_S
    assert V.play_deadline_s(40, {"ai": True}) == V.DEADLINE_S and V.play_deadline_s(40, None) == V.DEADLINE_S
    assert V.play_deadline_s(40, {"v2": True}, gateway=True) == 67 + V.READY_S


def test_forty_second_script_survives_the_worst_case_on_a_fake_gateway(monkeypatch):
    """每一步都卡到上限附近（认领、进频道、等加密），40 秒的稿子照样念完；固定 40 秒的旧时限会超时。时间按比例缩小（k）。"""
    k = 0.02
    for n in ("CLAIM_S", "CONNECT_S", "DAVE_WAIT_S", "LEAVE_S", "SLACK_S"):
        monkeypatch.setattr(V, n, getattr(V, n) * k)

    timers = []

    def later(t, fn):
        timers.append(threading.Timer(t, fn))
        timers[-1].start()

    def run(deadline_s):
        lib = make_lib()

        class VC:
            def __init__(self):
                self._connection = types.SimpleNamespace(dave_protocol_version=1, can_encrypt=False)
                later(V.DAVE_WAIT_S * 0.9, lambda: setattr(self._connection, "can_encrypt", True))

            def play(self, source, after=None):
                self.after = after
                later(40 * k, lambda: after(None))

            def stop(self):
                for t in timers:
                    t.cancel()

            async def disconnect(self, force=False):
                pass

        class Ch:
            id = 1

            def permissions_for(self, m):
                return FakePerms()

            async def connect(self, **kw):
                await asyncio.sleep(V.CONNECT_S * 0.9)
                return VC()

        def claim(ch, gid=""):
            time.sleep(V.CLAIM_S * 0.9)
            return True
        g = FakeGuild({})
        g.id = 2
        return asyncio.run(V.play_in(lib, g, Ch(), 999, b"\0" * 3840, 40.0, time.monotonic() + deadline_s * k, claim=claim))
    assert run(V.play_deadline_s(40, {"v2": True})) == "ok"
    assert run(V.DEADLINE_S) == "timeout"


def test_system_voice_does_not_speed_up_a_35s_v2_script(http, usage):
    vc = cast(ai_general(ai_azure_key="", ai_azure_region=""), usage)
    rates = []
    real = vc._synth

    def synth(text, voice, eng, volume, rate=0):
        rates.append(rate)
        return tts.Clip(b"\0" * 3840, 35.0, voice, text)
    vc._synth = synth
    import unittest.mock as m
    with m.patch.object(AV, "ai_script", lambda *a, **k: {"text": "好" * 150 + "。", "skip": "", "ids": {}, "v2": True}):
        script, clip = vc.make_clip(rep_of(), "zh", vc.engine(), vc.voices()[0], 1.0)
    assert rates == [0]
    rates.clear()
    with m.patch.object(AV, "ai_script", lambda *a, **k: {"text": "好" * 150 + "。", "skip": "", "ids": {}}):
        vc.make_clip(rep_of(), "zh", vc.engine(), vc.voices()[0], 1.0)
    assert rates == [0, 2]                                          # v1 稿照旧：超过 20 秒加速
    del real


def test_azure_speeds_up_only_past_ai_max_for_v2(http):
    s = AV.settings(ai_general())
    clip = AV.ai_clip("好" * 100 + "。", "zh", s, max_s=V2.AI_MAX_S)
    assert len(http.of("tts")) == 1 and clip.seconds > VS.MAX_S
    http.calls.clear()
    AV.ai_clip("好" * 100 + "。", "zh", s)
    assert len(http.of("tts")) == 2 and "rate='+" in http.of("tts")[1]["body"].decode("utf-8")


# ================================================================ 粗口开关（§7）
def test_profanity_switch_is_off_by_default_and_only_for_voice():
    assert AV.settings({})["profanity"] is False
    ro, ctx = ro_ctx(rep_of())
    assert ok("卧槽，亚索六个头。", "p1", ro, ctx) == "profanity"
    ro, ctx = ro_ctx(rep_of(), ai_voice_profanity=True)
    assert ok("卧槽，亚索六个头。", "p1", ro, ctx) == ""
    assert ok("亚索六个头，我靠。", "p1", ro, ctx) == ""
    assert ok("妈的，亚索六个头只死一次。", "p1", ro, ctx) == ""
    with pytest.raises(V2.Fatal):
        V2.check_line("亚索六个头，妈的赵信。", row(ro, "p1"), ro, ctx)
    with pytest.raises(V2.Fatal):
        V2.check_line("卧槽你，亚索六个头。", row(ro, "p1"), ro, ctx)
    # 短评照旧：共用的敏感词表没被放宽
    from seamstress import ai_blocklist
    assert ai_blocklist.hit("妈的，这局") == "妈的"
    with pytest.raises(AC._Bad):
        AC.check("妈的，输出拉满", "zh", 18)


def test_profanity_rule_only_in_the_prompt_when_on():
    rep = rep_of()
    assert "卧槽" not in V2.prompt(rep, "zh", [], profanity=False)[0]
    assert "卧槽" in V2.prompt(rep, "zh", [], profanity=True)[0]


# ================================================================ 示范不和定标集 / 样稿重合（§3.4）
def _grams(s: str, n: int = 4) -> set:
    s = re.sub(r"[\s，。！？、；：,.!?;:（）()「」“”\"'／/✗✓｜·…—\-]", "", s)
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def test_prompt_examples_share_no_4_char_phrase_with_the_calibration_set():
    with open(CALIB, encoding="utf-8") as f:
        cal = json.load(f)
    calib = "".join(r["text"] for r in cal["lines"]) + "".join(cal["samples"].values())
    hit = _grams(V2.examples_all("zh")) & _grams(calib)
    assert not hit, sorted(hit)
    words = lambda t: re.findall(r"[a-z']+", t.lower())              # noqa: E731
    en_ex, en_cal = words(V2.examples_all("en")), words(cal["samples"]["en"])
    tri = lambda w: {" ".join(w[i:i + 4]) for i in range(len(w) - 3)}  # noqa: E731
    assert not (tri(en_ex) & tri(en_cal))
    assert "菩萨" not in V2.examples_all("zh") and "菩萨" not in V2.SYSTEM["zh"]


def test_calibration_set_has_22_scored_lines():
    with open(CALIB, encoding="utf-8") as f:
        cal = json.load(f)
    assert len(cal["lines"]) == 22 and all(r["score"] in (0, 1, 2, 3) for r in cal["lines"])
    assert [r["score"] for r in cal["lines"]][:5] == [0, 1, 1, 2, 3] and cal["lines"][20]["score"] == 3 and cal["lines"][21]["score"] == 2


# ================================================================ 总开关 AI_VOICE_V2
def test_v2_is_on_by_default_and_off_means_v1_everywhere(http, usage, monkeypatch):
    assert AV.settings({})["v2"] is True and AV.settings({"ai_voice_v2": False})["v2"] is False
    assert AV.settings({"ai_voice_v2": "0"})["v2"] is False
    off = AV.settings({"ai_deepseek_key": DS_KEY, "ai_voice_v2": False})
    assert AV.budget_s(off) == AV.AI_BUDGET_S == 18 and AV.budget_s(S) == V2.AI_BUDGET_S == 23
    assert AV.max_s_of({"ai": True}) == VS.MAX_S and AV.max_s_of({"v2": True}) == V2.AI_MAX_S
    rep = rep_of()
    seen = {}
    real = AV.deepseek_chat

    def spy(s, system, user, *a, **k):
        if "system" not in seen:                                    # 第一次是写词（第二次是语义判定）
            seen["system"], seen["user"], seen["json"] = system, user, k.get("json_mode", False)
        return real(s, system, user, *a, **k)
    monkeypatch.setattr(AV, "deepseek_chat", spy)
    http.text = "这局没悬念。亚索六个头只死一次，瞎子两个头三次倒，金克丝十九个助攻。锤石和墨菲特一起收尾。"
    out = AV.ai_script(rep, "zh", off)
    assert "v2" not in out and seen["json"] is False
    assert (seen["system"], seen["user"]) == AV.prompt(rep, "zh", VS.TARGET_S, [])     # 和 v1 提示词逐字一样
    # v1 的风格校验还在（点名册照样作废）
    with pytest.raises(AV.AIError) as e:
        AV.clean("亚索六个头。瞎子两个头。金克丝三个头。锤石十五个头。墨菲特五个头。", "zh",
                 names=["亚索", "盲僧", "瞎子", "金克丝", "锤石", "墨菲特"])
    assert e.value.detail == "text_rollcall"


def test_v1_fingerprint_is_unchanged_by_v2():
    """回滚不需要重新真跑：v1 的提示词指纹和 v2 上线前一样（3d2c71b6c55d 是 PR 181 真跑过线时的指纹）。"""
    from tools import ai_eval as E
    assert E.fingerprint(v1=True) == "3d2c71b6c55d"


def test_cloud_env_switches(monkeypatch):
    from cloudbot import config as CC
    base = {"DISCORD_TOKEN": "t", "RELAY_URL": "https://r", "CLOUD_SECRET": "c", "RIOT_API_KEY": "k", "DEEPSEEK_API_KEY": DS_KEY}
    c = CC.load(base)
    assert c.ai_voice_v2 is None and c.ai_voice_profanity is False       # 没写 env：按代码默认（开）
    g = c.report_settings("1")
    assert AV.settings(g)["v2"] is True and AV.settings(g)["profanity"] is False
    assert AV.settings(CC.load({**base, "AI_VOICE_V2": "1"}).report_settings("1"))["v2"] is True
    c = CC.load({**base, "AI_VOICE_V2": "0", "AI_VOICE_PROFANITY": "1"})
    g = c.report_settings("1")
    assert AV.settings(g)["v2"] is False and AV.settings(g)["profanity"] is True


def test_desktop_hidden_settings_default():
    from seamstress import config as CF
    assert CF.DEFAULT_GENERAL["ai_voice_v2"] is True and CF.DEFAULT_GENERAL["ai_voice_profanity"] is False


# ================================================================ 全流程（假 HTTP）
class V2HTTP(FakeHTTP):
    """写词回 v2 的 JSON，判定回 {"verdict": "ok"}。"""

    def __init__(self, reply):
        super().__init__()
        self.reply = reply

    def __call__(self, method, url, headers, body, timeout):
        if "deepseek" in url:
            sysmsg = json.loads(body.decode("utf-8"))["messages"][0]["content"]
            self.text = json.dumps({"verdict": "ok"}) if sysmsg in AJ.JUDGE_PROMPT_V2.values() else \
                json.dumps(self.reply, ensure_ascii=False)
        return super().__call__(method, url, headers, body, timeout)


def test_full_path_on_a_fake_http(monkeypatch, tmp_path):
    h = V2HTTP(GOOD)
    monkeypatch.setattr(AV, "transport", h)
    use = AV.Usage(str(tmp_path / "u.json"), today=Day())
    vc = cast(ai_general(), use)
    rep = rep_of()
    assert vc.run(rep) == "ok"
    last = vc.last
    assert last["ai"] == "ai" and VS.MAX_S < last["seconds"] <= V2.AI_MAX_S + 1
    ds = [c for c in h.calls if "deepseek" in c["url"]]
    bodies = [json.loads(c["body"].decode("utf-8")) for c in ds]
    assert bodies[0]["max_tokens"] == V2.MAX_TOKENS and bodies[0]["response_format"] == {"type": "json_object"}
    assert bodies[1]["max_tokens"] == AJ.JUDGE_MAX_TOKENS_V2 and bodies[1]["messages"][0]["content"] in AJ.JUDGE_PROMPT_V2.values()
    assert ds[0]["timeout"] <= V2.TEXT_TIMEOUT_S and len(ds) == 2


def test_logs_have_no_lines_or_player_names(monkeypatch, tmp_path, caplog):
    import logging
    caplog.set_level(logging.INFO)
    V2.script(rep_of(), "zh", S, ask=Asker(dict(GOOD, p1="亚索七个头。"), {"p1": "亚索六个头。"}))
    txt = caplog.text
    assert "AI 语音 v2：5 人" in txt
    for secret in ("Sona酱", "缝纫机", "七个头", "收税"):
        assert secret not in txt


# ================================================================ 云端总入口：关语音 / 上限不花 DeepSeek（PR 194 的开关，v2 照样）
def test_cloud_entry_voice_off_and_guild_cap_spend_no_tokens(monkeypatch, caplog):
    import logging
    import test_cloud_voice_when_client_posted as CP
    import test_voice_switch as SW
    from cloudbot import main as M
    caplog.set_level(logging.INFO)
    n = {"ds": 0, "az": 0}
    monkeypatch.setattr(AV, "deepseek_chat", lambda *a, **k: n.__setitem__("ds", n["ds"] + 1) or (_ for _ in ()).throw(AssertionError("ds")))
    monkeypatch.setattr(AV, "azure_tts", lambda *a, **k: n.__setitem__("az", n["az"] + 1) or (_ for _ in ()).throw(AssertionError("az")))
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    monkeypatch.setattr(type(bot.cfg), "ai_on", property(lambda self: True))
    bot.links = SW.OffLinks()
    CP._deliver(bot)
    assert n == {"ds": 0, "az": 0}
    bot, posted, log, claims = CP._bot(monkeypatch, M.POSTED)
    monkeypatch.setattr(type(bot.cfg), "ai_on", property(lambda self: True))
    monkeypatch.setattr(bot, "voice_quota", lambda gid, match="", peek=False: {"ok": False, "used": 20, "cap": 20})
    monkeypatch.setattr(SW.D, "voice_claim", lambda *a, **k: True)
    CP._deliver(bot)
    assert n["ds"] == 0 and "ai_fallback:guild_cap" in caplog.text


def test_eval_live_runs_v2_like_production(monkeypatch, tmp_path):
    """评测 live 走 v2：每局记 meta（覆盖 / 备选 / 重写 / 补位 / 砍）、raw、ready_ms；summary 里有 v2 指标，密钥不落盘。"""
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    key = "sk-" + "SECRET" * 6
    monkeypatch.setenv("DEEPSEEK_API_KEY", key)
    monkeypatch.setattr(E, "RUNS_DIR", str(tmp_path / "runs"))
    comments = json.dumps({"p1": {"zh": "敲不动，铁打的", "en": "Never cracked."}}, ensure_ascii=False)

    def fake(method, url, headers, body, timeout):
        req = json.loads(body.decode("utf-8"))
        system = req["messages"][0]["content"]
        if system in AJ.JUDGE_PROMPT_V2.values():
            text = json.dumps({"verdict": "ok"})
        elif system in V2.SYSTEM.values() or "p1b" in system:
            text = json.dumps(GOOD, ensure_ascii=False)
        else:
            text = comments
        return 200, json.dumps({"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                                "usage": {"prompt_tokens": 1000, "completion_tokens": 120}}).encode("utf-8")
    monkeypatch.setattr(AV, "transport", fake)
    out = E.live(1, str(tmp_path / "run"), 20, False, 0, cases=["blowout_win"])
    recs = [json.loads(x) for x in open(os.path.join(out, "records.jsonl"), encoding="utf-8")]
    zh = next(r for r in recs if r["target"] == "voice" and r["lang"] == "zh")
    assert zh.get("v2") and zh["result"]["verdict"] == "ok", zh["result"]
    assert zh["result"]["meta"]["n"] == 5 and zh["raw"] and "ready_ms" in zh
    s = json.load(open(os.path.join(out, "summary.json"), encoding="utf-8"))
    assert s["fingerprint"] == E.fingerprint()
    v = s["totals"]["voice"]
    assert v["v2"] is True and v["coverage"] == 1.0 and "trim_rate" in v and "tone_mismatch_first" in v
    for fn in os.listdir(out):
        p = os.path.join(out, fn)
        if os.path.isfile(p):
            assert key not in open(p, encoding="utf-8", errors="ignore").read()
