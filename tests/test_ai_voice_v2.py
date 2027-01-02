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
from tools import ai_eval as EV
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
    rows = V2.roster(rep, "zh")["rows"]
    # 每行硬上限（第一次真跑 356/600 局砍完还超 40 秒之后改的）：每个人那一行带「限 N 字」，system 带全段字数上限
    assert f"不超过 {V2.budget_units(rows, 'zh')} 个汉字" in system
    assert re.search(r"^p1\. .*限 15 字", user, re.MULTILINE) and re.search(r"^p4（压轴·最强）\. .*限 40 字", user, re.MULTILINE)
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
    ("他六个头只死一次。", "first_name"), ("六个头只死一次，风男真快乐。", ""), ("六个头只死一次，风真大。", "first_name"), ("这位六个头只死一次。", "first_name"),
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
    assert AJ.JUDGE_MAX_TOKENS_V2 == 200 and AJ.JUDGE_MAX_TOKENS == 40     # v2 多回每行读通（N5），120 → 200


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
    assert ok("Malphite was the MVP. Their backline reached for their wallets.", "p5", ro, ctx) == ""
    assert ok("Jinx was AFK the whole game.", "p3", ro, ctx) == "afk_claim"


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
        V2.assemble("", {"p1": s20, "p2": s20, "p3": s20 + "好。", "p4": "坏。好。"}, "", ro)
    assert str(e.value) == "text_too_long"


def test_last_resort_cuts_best_and_worst_to_their_first_sentence():
    """【实现 01-02】第一次真跑 356/600 局砍完还超 40 秒：砍到最强 / 最坑只剩 2 句还超，就再砍到 1 句，仍超才整段退回。
    砍完真念的每一行写进 out（评测按它查「超时长」，不按砍前的；那次 139 条「事故」全是按砍前算的）。"""
    ro = _ro_fake()
    s20 = "一二三四五六七八九十" * 8 + "。"
    out = {}
    text, _cuts = V2.assemble("", {"p1": s20, "p2": s20, "p3": "好。" + s20, "p4": "坏。好。"}, "", ro, out)
    assert VS.estimate(text, "zh") <= V2.AI_MAX_S and out["top_one"] == 2 and out["p3"] == "好。" and out["p4"] == "坏。"
    assert VS.estimate(V2.join([out["open"], out["p1"], out["p2"], out["p3"], out["p4"], out["close"]], "zh"), "zh") <= V2.AI_MAX_S


def test_a_line_far_over_its_cap_is_rejected_not_the_whole_script():
    rep = rep_of("aram_loss")
    ro, ctx = ro_ctx(rep)
    # 各步卡在上限的 0.7：DAVE 轮询间隔是固定的 0.1 秒（不随 k 缩放），0.9 时只剩 0.06 秒余量，慢的 macOS 机器上会判成 no_e2ee
    r = ro["rows"][0]
    long = r["call"] + "这一局" + "打得很凶" * 10 + "。"
    assert V2.units(long, "zh") > V2.ROW_HARD * V2.row_cap(r["role"], "zh")
    with pytest.raises(V2.Bad) as e:
        V2.check_line(long, r, ro, ctx)
    assert str(e.value) == "row_long"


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
    k = 0.1                                                         # 0.02 在慢的 macOS 机器上只剩 0.16 秒余量，线程计时抖一下就超时；0.1 留 0.8 秒
    # 各步卡在上限的 0.7：DAVE 轮询间隔是固定的 0.1 秒（不随 k 缩放），0.9 时只剩 0.06 秒余量，慢的 macOS 机器上会判成 no_e2ee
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
                later(V.DAVE_WAIT_S * 0.7, lambda: setattr(self._connection, "can_encrypt", True))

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
                await asyncio.sleep(V.CONNECT_S * 0.7)
                return VC()

        def claim(ch, gid=""):
            time.sleep(V.CLAIM_S * 0.7)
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
def test_profanity_switch_is_on_by_default_and_only_for_voice():
    """§7 v5：George 01-02 选了「带轻度粗口，再狠一档」→ 默认开；ai_voice_profanity=False / AI_VOICE_PROFANITY=0 关。"""
    assert AV.settings({})["profanity"] is True
    ro, ctx = ro_ctx(rep_of(), ai_voice_profanity=False)
    assert ok("卧槽，亚索六个头。", "p1", ro, ctx) == "profanity"
    ro, ctx = ro_ctx(rep_of())
    assert ok("卧槽，亚索六个头。", "p1", ro, ctx) == ""
    assert ok("亚索六个头，我靠。", "p1", ro, ctx) == ""
    assert ok("妈的，亚索六个头只死一次。", "p1", ro, ctx) == ""
    with pytest.raises(V2.Fatal):
        V2.check_line("亚索六个头，妈的赵信。", row(ro, "p1"), ro, ctx)
    # 短评照旧：共用的敏感词表没被放宽
    from seamstress import ai_blocklist
    assert ai_blocklist.hit("妈的，这局") == "妈的"
    with pytest.raises(AC._Bad):
        AC.check("妈的，输出拉满", "zh", 18)


def _prof(text, rid="p1", lang="zh", on=True):
    rep = rep_of("blowout_win", lang)
    ro, ctx = ro_ctx(rep, lang, ai_voice_profanity=on)
    try:
        V2.check_line(text, row(ro, rid), ro, ctx)
        return ""
    except V2.Bad as e:
        return "bad:" + str(e)
    except V2.Fatal as e:
        return "fatal:" + str(e)


def test_profanity_masks_first_then_checks_exact_forms_zh():
    """先遮后查：只有精确写法（单独成句 / 后面紧跟标点）被遮掉；遮不掉的交给敏感词表或粗口规则照拦（PM 01-02）。"""
    assert _prof("卧槽，亚索六个头只死一次。") == ""
    assert _prof("我靠！亚索六个头只死一次。") == ""
    assert _prof("卧槽你，亚索六个头。").startswith(("bad:", "fatal:"))
    assert _prof("亚索六个头，卧槽亚索。").startswith(("bad:", "fatal:"))
    assert _prof("亚索六个头，妈的快乐风男。").startswith(("bad:", "fatal:"))
    assert _prof("亚索六个头，妈的赵信。").startswith("fatal:")


def test_profanity_masks_first_then_checks_exact_forms_en():
    assert _prof("Damn, Yasuo went six and one.", lang="en") == ""
    assert _prof("Holy shit! Yasuo went six and one.", lang="en") == ""
    assert _prof("Yasuo went six and one. What the hell.", lang="en") == ""
    assert _prof("Damn it, Yasuo went six and one.", lang="en") == ""
    assert _prof("Oh shit, Yasuo went six and one.", lang="en") == ""
    # 后面直接接人 / 别的用法：照拦
    for t in ("Damn you, Yasuo went six and one.", "Yasuo went six and one, damn him.",
              "Holy shit Yasuo went six and one.", "Yasuo went six and one. Holy shit Yasuo.",
              "Yasuo went six and one, shitty.", "Yasuo went six and one, played like shit.",
              "Yasuo went six and one. Go to hell.", "Yasuo went six and one. To hell with it.",
              "Yasuo went six and one, crap.", "Yasuo went six and one, what a bitch.",
              "Yasuo went six and one. Fuck.", "Yasuo went six and one damn."):     # 不在句首 / 标点后：不算感叹
        assert _prof(t, lang="en").startswith(("bad:", "fatal:")), t
    # 关着：放行的那几个也不要
    assert _prof("Damn, Yasuo went six and one.", lang="en", on=False) == "bad:profanity"


def test_profanity_at_most_one_per_line():
    assert _prof("卧槽，亚索六个头。我靠，只死一次。") == "bad:profanity"
    assert _prof("Damn, Yasuo went six and one. Holy shit, one death.", lang="en") == "bad:profanity"


def test_profanity_at_most_three_per_game_later_lines_lose_theirs():
    ro = V2.roster(rep_of(), "zh")
    ids = [r["id"] for r in ro["rows"]]
    lines = {k: "卧槽，" + "亚索六个头。" for k in ids}
    op, got, cl, cut = V2.cap_profanity("妈的，开局。", lines, "我靠！收尾。", ro)
    total = V2.prof_count(op, "zh") + sum(V2.prof_count(x, "zh") for x in got.values()) + V2.prof_count(cl, "zh")
    assert total == V2.PROF_MAX_GAME == 3
    assert cut == len(ids) + 2 - 3
    assert op == "妈的，开局。" and V2.prof_count(got[ids[0]], "zh") == 1 and V2.prof_count(got[ids[1]], "zh") == 1
    assert got[ids[-1]] == "亚索六个头。" and cl == "收尾。"
    ro_en = V2.roster(rep_of("blowout_win", "en"), "en")
    op, got, cl, cut = V2.cap_profanity("", {ro_en["rows"][0]["id"]: "Damn, nice."}, "", ro_en)
    assert cut == 0
    assert V2.strip_profanity("Damn, felt like a meeting.", "en") == "Felt like a meeting."
    assert V2.strip_profanity("What the hell.", "en") == ""


def test_profanity_rule_in_the_prompt_by_default_both_languages():
    rep = rep_of()
    assert "卧槽" in V2.prompt(rep, "zh", [])[0]
    assert "卧槽" not in V2.prompt(rep, "zh", [], profanity=False)[0]
    rep_en = rep_of("blowout_win", "en")
    assert "holy shit" in V2.prompt(rep_en, "en", [])[0]
    assert "holy shit" not in V2.prompt(rep_en, "en", [], profanity=False)[0]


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


def test_harsh_judge_prompt_shares_no_4_char_phrase_with_the_calibration_set():
    """判定提示词里的说明例子不许搬定标集的句子（不然定标就量不出判定模型准不准）。"""
    with open(CALIB, encoding="utf-8") as f:
        cal = json.load(f)
    calib = "".join(r["text"] for r in cal["lines"])
    assert not (_grams(EV.HARSH_PROMPT) & _grams(calib) - _grams("全队最高全队最低")), _grams(EV.HARSH_PROMPT) & _grams(calib)


def test_harsh_logs_every_calibration_row_scores_only(tmp_path, monkeypatch):
    with open(CALIB, encoding="utf-8") as f:
        cal = json.load(f)
    monkeypatch.setattr(EV, "live_settings", lambda: S)
    monkeypatch.setattr(EV.AI, "text_ready", lambda s: True)
    monkeypatch.setattr(EV, "_harsh_call", lambda s, items: {i: (0, False) for i in range(1, len(items) + 1)})
    res = EV._harsh(str(tmp_path), 60, "")
    assert res["calib_failed"] and len(res["calib_rows"]) == len(cal["lines"])
    assert set(res["calib_rows"][0]) == {"i", "tone", "human", "judge", "votes"} and res["calib_rows"][0]["judge"] == 0 and res["calib_rows"][0]["votes"] == [0, 0, 0]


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
    assert c.ai_voice_v2 is None and c.ai_voice_profanity is True        # 没写 env：按代码默认（都开）
    g = c.report_settings("1")
    assert AV.settings(g)["v2"] is True and AV.settings(g)["profanity"] is True
    assert AV.settings(CC.load({**base, "AI_VOICE_PROFANITY": "0"}).report_settings("1"))["profanity"] is False
    assert AV.settings(CC.load({**base, "AI_VOICE_V2": "1"}).report_settings("1"))["v2"] is True
    c = CC.load({**base, "AI_VOICE_V2": "0", "AI_VOICE_PROFANITY": "1"})
    g = c.report_settings("1")
    assert AV.settings(g)["v2"] is False and AV.settings(g)["profanity"] is True


def test_desktop_hidden_settings_default():
    from seamstress import config as CF
    assert CF.DEFAULT_GENERAL["ai_voice_v2"] is True and CF.DEFAULT_GENERAL["ai_voice_profanity"] is True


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
    assert zh["result"]["meta"]["n"] == 5 and zh["raw"] and zh["text_ms"] >= 0 and "ready_ms" not in zh   # 没念：只有写词耗时
    s = json.load(open(os.path.join(out, "summary.json"), encoding="utf-8"))
    assert s["fingerprint"] == E.fingerprint()
    v = s["totals"]["voice"]
    assert v["v2"] is True and v["coverage"] == 1.0 and "trim_rate" in v and "tone_mismatch_first" in v
    for fn in os.listdir(out):
        p = os.path.join(out, fn)
        if os.path.isfile(p):
            assert key not in open(p, encoding="utf-8", errors="ignore").read()


# ---------------------------------------------------------------- reviewer 第 1 轮
def _chk(case, lang, rid, text):
    rep = rep_of(case, lang)
    ro, ctx = ro_ctx(rep, lang)
    return ok(text, rid, ro, ctx)


@pytest.mark.parametrize("case,lang,rid,text", [
    ("close_loss", "zh", "p4", "亚索四个头六次倒。这把算是打平了。"),
    ("close_loss", "zh", "p4", "亚索四个头六次倒。一换一，不亏。"),
    ("blowout_win", "zh", "p3", "金克丝三个头两次倒。这买卖血亏。"),
    ("blowout_win", "en", "p5", "Malphite went five and one. He basically broke even."),
    ("blowout_win", "en", "p2", "Lee Sin went two and three and they broke even."),
])
def test_trade_talk_is_checked_across_the_whole_line(case, lang, rid, text):
    """换算说法按整行查：前一句说了几个头几次倒，后一句说打平 / 血亏，照样对数（英文单数 they 也是本人）。"""
    assert _chk(case, lang, rid, text) == "convert"


@pytest.mark.parametrize("rid,text", [("p4", "锤石十五个头零死，多亏了他。"), ("p4", "锤石十五个头，幸亏没死。"),
                                      ("p2", "瞎子两个头三次倒，十二个助攻赚足了存在感。"), ("p2", "盲僧两个头三次倒，亏得他眼插得勤。")])
def test_lucky_and_earned_are_not_trade_talk(rid, text):
    assert _chk("blowout_win", "zh", rid, text) == ""


@pytest.mark.parametrize("rid,text", [("p1", "亚索六个头只死一次，打出了全队最高的伤害。"), ("p1", "亚索六个头，打出全队第一的输出。"),
                                      ("p2", "盲僧两个头三次倒，全队最高的输出。"), ("p4", "锤石十五个头，助攻比谁都多。"),
                                      ("p2", "盲僧两个头，死得比谁都少。")])
def test_inverted_and_compared_rankings_are_checked(rid, text):
    assert _chk("blowout_win", "zh", rid, text) == "rank"


def test_english_topped_the_charts_is_a_ranking():
    assert _chk("blowout_win", "en", "p1", "Yasuo topped the damage charts.") == "rank"
    assert _chk("blowout_win", "en", "p4", "Thresh topped the damage charts.") == "tone_dir"   # 说对了（他伤害最高），但他是轻损档


@pytest.mark.parametrize("case,rid,text", [
    ("stomped_loss", "p4", "盲僧十八个头，对面被他打成了提款机。"), ("stomped_loss", "p4", "盲僧十八个头，对面全在给他送温暖。"),
    ("blowout_win", "p1", "亚索六个头，对面下路全在梦游。"), ("blowout_win", "p1", "亚索六个头只死一次，对面打野像在描边。"),
    ("blowout_win", "p1", "亚索六个头只死一次，对面跟挂机似的。")])
def test_negative_words_about_the_enemy_do_not_count_against_the_player(case, rid, text):
    assert _chk(case, "zh", rid, text) == ""


@pytest.mark.parametrize("lang,text", [("zh", "亚索零杀十死，这局的锅全是他的。"), ("zh", "亚索零杀十死，只有他在送。"),
                                       ("zh", "亚索零杀十死，他一个人打了一整局单机。"), ("en", "Yasuo, zero and ten. The blame's all him.")])
def test_blame_is_not_an_exclusive_claim(lang, text):
    assert _chk("stomped_loss", lang, "p5", text) == ""


def test_exclusive_takes_the_dimension_from_the_sentence():
    assert _chk("stomped_loss", "zh", "p4", "盲僧十八个头，全队就他在打，击杀全队最多。") == ""


@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，队友把她坑惨了。"), ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，被队友坑成这样。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，砍对面像切菜。"), ("stomped_loss", "zh", "p4", "盲僧十八个头，对面在他眼里是小菜一碟。")])
def test_passive_and_idiom_uses_of_weak_words_pass(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == ""


def test_got_carried_is_negative():
    assert _chk("blowout_win", "en", "p5", "Malphite, five and one, and still got carried.") == "tone_dir"
    assert _chk("blowout_win", "en", "p4", "Thresh, fifteen kills, and still got carried.") == ""


@pytest.mark.parametrize("text", ["盲僧十八个头，拖了全队后腿。", "盲僧十八个头，打得稀烂。", "盲僧十八个头，拖了全队的后腿。"])
def test_more_negative_words(text):
    assert _chk("stomped_loss", "zh", "p4", text) == "tone_dir"


def test_five_kills_one_death_is_not_a_pentakill_claim():
    """「墨菲特五杀一死」是 5/1，不是五杀（多杀规则后面接死亡数的放行）。"""
    assert _chk("blowout_win", "zh", "p5", "墨菲特五杀一死，本局最佳。") == ""
    assert _chk("blowout_win", "zh", "p5", "墨菲特拿了个五杀，本局最佳。") == "rank"


def test_safety_error_in_the_rewrite_means_classic():
    bad = dict(GOOD, p1="亚索七个头。", p1b="亚索八个头。")
    with pytest.raises(AV.AIError) as e:
        V2.script(rep_of(), "zh", S, ask=Asker(bad, {"p1": "亚索六个头，去死吧。"}))
    assert e.value.detail == "text_tone"


def test_rewrite_that_could_not_be_judged_is_pool_filled(monkeypatch):
    bad = dict(GOOD, p1="亚索七个头。", p1b="亚索八个头。")
    calls = []

    def judge(lines, lang, s, deadline, on_tokens=None, ask=None, extra=None):
        calls.append(dict(lines))
        return ("ok", {}, "") if len(calls) == 1 else ("", {}, "no_time")
    monkeypatch.setattr(AJ, "judge_lines", judge)
    out = V2.script(rep_of(), "zh", S, ask=Asker(bad, {"p1": "亚索六个头，手是热的。"}))
    assert len(calls) == 2 and "手是热的" not in out["text"] and out["meta"]["pool"] == 1
    assert out["meta"]["rejudge_skipped"] == "no_time"


def test_top_player_in_a_loss_is_not_tagged_best():
    rep = rep_of("stomped_loss_sr")
    ro = V2.roster(rep, "zh")
    top = next(r for r in ro["rows"] if r["role"] == "best")
    assert top["tone"] != "praise"
    _s, u = V2.prompt(rep, "zh", [], ro)
    assert "最强" not in u and f"{top['id']}（压轴·本队第一）" in u
    _s, u = V2.prompt(rep_of(), "zh", [])
    assert "（压轴·最强）" in u
    _s, u = V2.prompt(rep_of("stomped_loss_sr", "en"), "en", [])
    assert "closer: best" not in u and "closer: team's top" in u


def test_one_sentence_alternate_keeps_the_original_reason_for_the_rewrite():
    bad = dict(GOOD, p5="墨菲特七个头。对面后排见了他，像见了收税的。", p5b="石头人本局最佳。")
    a = Asker(bad, {"p5": "墨菲特九个头。"})
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert "p5：击杀" in a.writes()[1] and "p5：句数" not in a.writes()[1]
    assert out["lines"]["p5"] == "石头人本局最佳。" and out["meta"]["best_one_line"] is True
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD))
    assert out["meta"]["best_one_line"] is False


def test_cloud_azure_reread_uses_the_v2_limit(monkeypatch):
    """云端经典 → Azure 重念那一路（azure_clip）也按 AI_MAX_S：v2 的 35 秒稿子不被加速到 20 秒。"""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_cloudbot_main as TM
    from cloudbot import main as M
    bot = M.CloudBot(TM.cfg(VOICE="1", AZURE_SPEECH_KEY="k" * 32, AZURE_SPEECH_REGION="eastasia"), lib=TM.fake_lib(),
                     riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    seen = []
    monkeypatch.setattr(AV, "ai_clip", lambda text, lang, s, volume=1.0, deadline=None, on_chars=None, max_s=VS.MAX_S:
                        seen.append(max_s) or object())
    g = bot.cfg.report_settings(str(TM.VC))
    bot.azure_clip(g, {"text": "字" * 50, "v2": True, "ai": True})
    bot.azure_clip(g, {"text": "字" * 50})
    assert seen == [V2.AI_MAX_S, VS.MAX_S]


def test_eval_ready_ms_gate_counts_only_games_read_aloud():
    """ready_ms 门槛只算带 TTS 念了的局；没念的局记 text_ms，不进门槛。coverage_first 分子分母都只数念出去的局。"""
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    meta = {"n": 5, "after_alt_bad": {}, "est_s": 30.0, "best_one_line": False}

    def rec(i, ready=None, bad=None, verdict="ok"):
        r = {"case": "blowout_win", "lang": "zh", "target": "voice", "v2": True, "ms": 4000, "text_ms": 4000,
             "result": {"verdict": verdict, "meta": dict(meta, after_alt_bad=bad or {}, best_one_line=i == 0), "flags": []}}
        if verdict != "ok":
            r["result"] = {"verdict": verdict, "flags": []}
        if ready is not None:
            r.update(ready_ms=ready, tts={"seconds": 30.0})
        return r
    rows = [rec(i) for i in range(8)] + [rec(8, ready=9000), rec(9, ready=30000, bad={"p1": "numbers"}), rec(10, verdict="text_pool")]
    m = E.voice_v2_metrics(rows)
    assert m["ready_ms_with_tts"] == 2 and m["ready_ms_p95"] == 30000 and m["text_ms_p95"] == 4000
    assert m["coverage_first"] == 0.9 and m["best_one_line_rate"] == 0.1
    t = {"rounds": [0.0, 0.0, 0.0], "v2": True, "coverage": 1.0, "est_s_p95": 30.0, **{k: m[k] for k in ("ready_ms_p95",)}}
    assert any("开口" in x for x in E.gate_target({"totals": {"voice": t}}, "voice"))
    m2 = E.voice_v2_metrics([rec(i) for i in range(8)])
    assert m2["ready_ms_p95"] is None and m2["text_ms_p95"] == 4000
    t["ready_ms_p95"] = m2["ready_ms_p95"]
    assert E.gate_target({"totals": {"voice": t}}, "voice") == []


@pytest.mark.parametrize("text", ["盲僧十八个头，打团像切菜。", "盲僧十八个头，这局对他就是小菜一碟。"])
def test_cai_idioms_are_praise(text):
    assert _chk("stomped_loss", "zh", "p4", text) == ""
    assert _chk("stomped_loss", "zh", "p4", "盲僧十八个头，菜得真实。") == "tone_dir"


@pytest.mark.parametrize("case,rid,text", [("afk_teammate", "p5", "墨菲特全程挂机，打得比谁都稳，真猛。"),
                                           ("afk_teammate", "p5", "石头人这局是真的C，人不在也能赢。"),
                                           ("stomped_loss", "p5", "亚索零杀十死，其实是全队最稳的那个，输不怪他。")])
def test_praise_without_classic_words_is_caught_for_afk_and_worst(case, rid, text):
    assert _chk(case, "zh", rid, text) == "tone_dir"


# ---------------------------------------------------------------- reviewer 第 2 轮
@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，被对面当提款机。"), ("stomped_loss", "zh", "p4", "盲僧十八个头，对面都笑他菜。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头，对面说他在梦游。"), ("blowout_win", "zh", "p3", "金克丝三个头，对面的提款机。"),
    ("blowout_win", "zh", "p2", "盲僧两个头，对面眼里就是个送温暖的。"), ("blowout_win", "en", "p5", "Malphite, five and one, free gold for the enemy.")])
def test_negative_words_about_the_player_still_count_when_the_enemy_is_mentioned(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == "tone_dir"


@pytest.mark.parametrize("case,rid,text", [
    ("blowout_win", "p1", "亚索六个头，对面下路全在梦游。"), ("stomped_loss", "p4", "盲僧十八个头，对面下路被他打成提款机。"),
    ("blowout_win", "p4", "锤石十五个头零死，对面血亏。"), ("stomped_loss", "p4", "盲僧十八个头，对面全在给他送温暖。")])
def test_negative_words_whose_subject_is_the_enemy_are_cleared(case, rid, text):
    assert _chk(case, "zh", rid, text) == ""


def test_trade_talk_about_the_enemy_is_not_checked():
    assert _chk("stomped_loss", "zh", "p5", "亚索零杀十死，对面赚麻了。") == ""


@pytest.mark.parametrize("rid,text", [("p5", "墨菲特五个头，一个人背着全队。"), ("p5", "墨菲特五个头，一个人带着全队送对面回家。"),
                                      ("p1", "亚索六个头，全队就他在拖着对面打。")])
def test_single_char_carry_words_are_still_exclusive_claims(rid, text):
    assert _chk("blowout_win", "zh", rid, text) == "exclusive"


def test_blame_exclusions_still_pass_after_narrowing():
    assert _chk("stomped_loss", "zh", "p2", "墨菲特十四次倒，全队就他在送。") == ""
    assert _chk("stomped_loss", "zh", "p5", "亚索零杀十死，这局的锅全是他的。") == ""
    assert _chk("stomped_loss", "zh", "p4", "盲僧十八个头，一个人带着全队杀穿对面。") == ""   # 击杀确实全队唯一第一


@pytest.mark.parametrize("case,rid,text,want", [
    ("stomped_loss", "p5", "亚索零杀十死，送得比谁都稳。", ""), ("stomped_loss", "p5", "亚索零杀十死，最稳的是他的复活读秒。", ""),
    ("stomped_loss", "p5", "亚索十次上去十次白给，节奏最稳的提款机。", ""),
    ("afk_teammate", "p5", "墨菲特全程挂机，这局最稳的就是他。", "tone_dir"), ("stomped_loss", "p5", "亚索零杀十死，真的C。", "tone_dir")])
def test_stable_is_not_praise_inside_a_roast(case, rid, text, want):
    assert _chk(case, "zh", rid, text) == want


@pytest.mark.parametrize("case,rid,text", [("blowout_win", "p1", "亚索六个头，拿了第一个人头。"),
                                           ("stomped_loss", "p1", "金克丝十二个头只倒两次，第一次阵亡都快结束了。")])
def test_first_blood_and_first_death_are_not_rankings(case, rid, text):
    assert _chk(case, "zh", rid, text) == ""


@pytest.mark.parametrize("text", ["Lee Sin went two and three. They broke even in the end.",
                                  "Lee Sin went two and three. On the trade, they're in the green.",
                                  "Malphite went five and one. They were down a life every fight and never recovered.",
                                  "Yasuo went six and one. They lost the trade every time he showed up."])
def test_singular_they_is_only_the_player_within_the_same_sentence(text):
    """第 2 轮让 they 跨句沿用上一句的本人，第 3 轮取消：下一句的 they 多半说的是对面（「They were down a life every fight」
    「They lost the trade every time he showed up」），跨句认成本人会把对的话拦掉。所以前两句（第 2 轮要拦的）现在放行，
    同一句里的 they 照旧算本人（见 test_trade_talk_is_checked_across_the_whole_line）。"""
    rid = {"Lee": "p2", "Mal": "p5", "Yas": "p1"}[text[:3]]
    assert _chk("blowout_win", "en", rid, text) == ""
    assert _chk("blowout_win", "en", "p2", "Lee Sin went two and three and they broke even.") == "convert"


def test_small_chicken_and_non_adjacent_passive():
    assert _chk("blowout_win", "zh", "p2", "盲僧两个头，小菜鸡一个。") == "tone_dir"
    assert _chk("blowout_win", "zh", "p1", "亚索六个头，被对面打爆还在坑队友。") == "tone_dir"
    assert _chk("blowout_win", "zh", "p3", "金克丝三个头，被队友坑了一整局。") == ""
    assert _chk("blowout_win", "zh", "p4", "锤石十五个头零死，亏他还谦虚。") == ""


def test_exclusive_dimension_named_elsewhere_in_the_sentence_wins_over_the_kill_count():
    """排他小句里没维度：先取同一句里点到的维度（输出），没有才按「N 个头」算击杀。盲僧击杀唯一第一、伤害不是。"""
    assert _chk("stomped_loss", "zh", "p4", "盲僧十八个头，输出也不少，全队就他在打。") == "exclusive"
    assert _chk("stomped_loss", "zh", "p4", "盲僧十八个头，全队就他在打。") == ""


# ---------------------------------------------------------------- reviewer 第 3 轮：负面词默认算本人
@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面都说盲僧菜。"), ("stomped_loss", "zh", "p4", "盲僧十八个头，对面都管瞎子叫提款机。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面把瞎子当成提款机。"), ("stomped_loss", "zh", "p4", "盲僧十八个头，对面眼里瞎子纯纯提款机。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头，对面一致认为石头人在梦游。"), ("blowout_win", "zh", "p3", "金克丝三个头，对面拿炮台当送温暖的。"),
    ("blowout_win", "en", "p5", "Malphite, five and one. Enemies called Malphite useless."),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy farmed Malphite like free gold."),
    ("blowout_win", "zh", "p1", "亚索六个头，被对面打爆还在坑队友。")])
def test_negative_words_default_to_the_player(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == "tone_dir"


@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，他把对面打成了提款机。"), ("stomped_loss", "zh", "p4", "盲僧十八个头，对面中单见了他就梦游。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面在他面前全在梦游。"), ("stomped_loss", "zh", "p4", "盲僧十八个头，对面中单在他眼里就是提款机。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面被瞎子打成了提款机。"),
    ("blowout_win", "zh", "p1", "亚索六个头，对面下路就是个提款机。"), ("blowout_win", "zh", "p1", "亚索六个头，对面上单是提款机。"),
    ("blowout_win", "en", "p5", "Malphite, five and one; he made the enemy look useless."),
    ("blowout_win", "en", "p5", "Malphite, five and one. He turned the enemy team into an ATM."),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy jungler was an ATM.")])
def test_negative_words_about_the_enemy_only_in_the_two_clear_shapes(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == ""


def test_trade_talk_attributed_to_the_player_by_the_enemy_is_checked():
    assert _chk("blowout_win", "zh", "p2", "盲僧两个头三次倒，对面都说瞎子打平。") == "convert"
    assert _chk("blowout_win", "zh", "p4", "锤石十五个头零死，对面血亏。") == ""
    assert _chk("blowout_win", "en", "p2", "Lee Sin went two and three, down a life. Their jungle was in the red all game.") == ""


@pytest.mark.parametrize("case,rid,text", [("blowout_win", "p1", "亚索六个头，第一时间伤害就打满了。"),
                                           ("blowout_win", "p1", "亚索六个头，第一把伤害就打出来了。"),
                                           ("blowout_win", "p1", "亚索六个头，第一轮输出就很足。"),
                                           ("stomped_loss", "p4", "盲僧十八个头，对面在他眼里是小菜。"),
                                           ("stomped_loss", "p4", "盲僧十八个头，打团就是盘小菜。"),
                                           ("stomped_loss", "p5", "亚索零杀十死，躺得比谁都稳。")])
def test_round3_false_blocks(case, rid, text):
    assert _chk(case, "zh", rid, text) == ""


def test_prompt_says_how_to_roast_the_enemy_while_praising():
    s_zh, _u = V2.prompt(rep_of(), "zh", [])
    s_en, _u = V2.prompt(rep_of("blowout_win", "en"), "en", [])
    assert "夸人时可以顺带损对面" in s_zh and "「对面被他…」「他把对面…」" in s_zh and "「对面说他…」" in s_zh
    assert "When praising someone you may roast the enemy too" in s_en
    assert "he made the enemy" in s_en and "the enemy called him" in s_en


@pytest.mark.parametrize("lang,text", [("zh", "盲僧十八个头，对面打得瞎子像提款机。"),
                                       ("en", "Malphite, five and one. The enemy ran Malphite over like free gold."),
                                       ("en", "Malphite, five and one. The enemy called that useless.")])
def test_enemy_subject_with_the_player_named_or_reported_is_about_the_player(lang, text):
    """对面做主语、本人（名字 / 英雄名）在宾语位置但不是「被他 / 见了他」那几种写法 → 算本人；没点到本人但是转述（called）→ 也算本人。"""
    case, rid = ("stomped_loss", "p4") if lang == "zh" else ("blowout_win", "p5")
    assert _chk(case, lang, rid, text) == "tone_dir"


def test_negative_word_before_the_enemy_is_about_the_player():
    """对面出现在负面词后面（「白给了一波对面」「free gold for the enemy」）：对面不是主语，算本人。"""
    assert _chk("stomped_loss", "zh", "p4", "盲僧十八个头，白给了一波对面。") == "tone_dir"


# ================================================================ reviewer 第 4 轮 / PM 01-02：夸人顺带损对面别误拦，本人被骂照拦
@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面碰到他全在送温暖。"),                       # 对面做主语、本人在宾语位置
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面谁碰上他谁就是提款机。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面五个人加起来都没他能打，纯纯白给。"),       # 下一个没点人的小句沿用
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面遇上他，梦游了一整局。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，打得对面怀疑人生，一个个白给。"),               # 本人（省掉）打对面
    ("stomped_loss", "zh", "p4", "盲僧十八个头，他打对面跟打提款机似的。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面的野区成了他的提款机。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面菜到他都不好意思打。"),                     # 负面词在本人前面、紧跟对面
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面提款机似的一个个往她枪口上撞。"),
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面前排在她面前跟纸糊的一样，纯白给。"),
    ("blowout_win", "zh", "p5", "石头人本局最佳，对面后排见到他就白给。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头只倒一次，本局最佳，石头一落地对面就梦游。"),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy backline was useless against him."),
    ("blowout_win", "en", "p5", "Malphite, five and one. Their whole team was free gold for him."),
    ("blowout_win", "en", "p5", "Malphite, five and one. He turned their whole team into an ATM."),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy folded against him, free gold all game."),   # 下一个小句沿用
])
def test_praise_with_an_enemy_roast_passes(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == ""


@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面都说盲僧是送温暖的。"),                     # 转述
    ("stomped_loss", "zh", "p4", "盲僧十八个头，给对面送温暖送了一整局。"),                     # 对面不是主语
    ("stomped_loss", "zh", "p4", "盲僧十八个头，他是对面的提款机。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，他就是对面提款机。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面提款机就是他。"),                           # 后面「就是 + 本人」
    ("stomped_loss", "zh", "p4", "盲僧十八个头，被对面抓了一整局，白给。"),                     # 「被对面」的下一句不沿用
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面说遇到他就跟捡钱一样，提款机。"),           # 转述里的「遇到他」不算规则 1
    ("stomped_loss", "zh", "p4", "瞎子十八个头，跟对面打得像梦游。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面看他像看提款机。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头，对面很轻松，他全程梦游。"),
    ("blowout_win", "zh", "p1", "亚索六个头，对面下路很凶，亚索白给了一整局。"),
    ("blowout_win", "en", "p5", "Malphite, five and one. He was free gold for the enemy."),
    ("blowout_win", "en", "p5", "Malphite, five and one. He gave the enemy free gold all game."),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy's favourite ATM was Malphite."),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy called him useless all game."),
])
def test_praise_target_called_bad_via_the_enemy_is_still_blocked(case, lang, rid, text):
    assert _chk(case, lang, rid, text) != ""


def test_enemy_carry_needs_a_rule_one_clause_before():
    # 上一个小句只是「对面很凶」（规则 2，没点本人）：下一个小句不沿用
    assert not V2.carries_enemy("对面下路很凶", "白给了一整局", "zh", ("亚索",))
    assert V2.carries_enemy("对面遇上他", "梦游了一整局", "zh", ("盲僧",))
    assert not V2.carries_enemy("对面遇上他", "他梦游了一整局", "zh", ("盲僧",))   # 这个小句点了本人
    assert not V2.carries_enemy(None, "梦游了一整局", "zh", ("盲僧",))


# ================================================================ 【v5】狠度过线（§9）和 PM 要的三项指标
def test_harsh_gate_needs_the_file_the_calibration_and_2_3(tmp_path):
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    assert E.GATE["voice_harsh_mean_min"] == 2.3
    assert any("没打狠度分" in x for x in E.gate_harsh(str(tmp_path)))
    (tmp_path / "harsh.json").write_text(json.dumps({"calib_failed": True, "calib_agree": 15, "calib_n": 22, "calib_min": 19}),
                                         encoding="utf-8")
    assert any("补跑" in x for x in E.gate_harsh(str(tmp_path)))
    (tmp_path / "harsh.json").write_text(json.dumps({"harsh_mean": 2.29}), encoding="utf-8")
    assert any("2.29" in x for x in E.gate_harsh(str(tmp_path)))
    (tmp_path / "harsh.json").write_text(json.dumps({"harsh_mean": 2.3}), encoding="utf-8")
    assert E.gate_harsh(str(tmp_path)) == []


def test_baseline_for_v2_refuses_without_the_harsh_score(tmp_path, monkeypatch):
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    monkeypatch.setattr(E, "BASELINE", str(tmp_path / "BASELINE.json"))
    monkeypatch.setattr(E, "gate", lambda summary: [])
    summ = {"fingerprint": E.fingerprint(), "model": "m", "at": "t", "totals": {"voice": {"v2": True}}, "by": {}}
    (tmp_path / "summary.json").write_text(json.dumps(summ), encoding="utf-8")
    with pytest.raises(SystemExit):
        E.write_baseline(str(tmp_path))
    (tmp_path / "harsh.json").write_text(json.dumps({"harsh_mean": 2.4}), encoding="utf-8")
    with pytest.raises(SystemExit):                  # READ_JUDGE_LIVE 开着：还缺读通判定题
        E.write_baseline(str(tmp_path))
    (tmp_path / "judge_read.json").write_text(json.dumps({"summary": {"agree": 19, "n": 20, "min": 18, "pass": True,
                                                                      "holdout": {"agree": 22, "n": 24, "min": 21, "pass": True}}}), encoding="utf-8")
    assert E.write_baseline(str(tmp_path))["status"] == "passed"


def test_harsh_scoring_drops_the_allowed_exclamations(tmp_path, monkeypatch):
    """粗口不加狠度分：打分前先去掉放行的感叹词。"""
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    with open(CALIB, encoding="utf-8") as f:
        cal = json.load(f)
    seen = []

    def fake(s, items):
        seen.append([t for _w, t in items])
        if len(seen) <= E.CALIB_VOTES:                                  # 定标打 CALIB_VOTES 遍（多数票）
            return {i: (x["score"], False) for i, x in enumerate(cal["lines"], 1)}
        return {i: (3, False) for i in range(1, len(items) + 1)}
    monkeypatch.setattr(E, "_harsh_call", fake)
    monkeypatch.setattr(E, "live_settings", lambda: AV.settings({"ai_deepseek_key": DS_KEY}))
    ro = V2.roster(rep_of(), "zh")
    lines = {r["id"]: "卧槽，" + r["champ"] + "这局打得很凶。" for r in ro["rows"]}
    (tmp_path / "records.jsonl").write_text(json.dumps({"v2": True, "case": "blowout_win", "lang": "zh",
                                                        "result": {"verdict": "ok", "lines": lines}}, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    r = E.harsh(str(tmp_path), out=str(tmp_path / "harsh.json"))
    assert r["pass"] and seen[E.CALIB_VOTES] and not any("卧槽" in t for t in seen[E.CALIB_VOTES])


def test_praise_tone_dir_first_is_reported():
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    ro = V2.roster(rep_of(), "zh")
    praise = [r["id"] for r in ro["rows"] if r["tone"] == "praise"]
    meta = {"n": len(ro["rows"]), "after_alt_bad": {}, "est_s": 30.0, "first_bad": {praise[0]: "tone_dir"}}
    rows = [{"case": "blowout_win", "lang": "zh", "target": "voice", "v2": True, "ms": 1, "text_ms": 1,
             "result": {"verdict": "ok", "meta": dict(meta), "flags": []}} for _ in range(2)]
    m = E.voice_v2_metrics(rows)
    assert m["praise_rows"] == 2 * len(praise) and m["praise_tone_dir_first"] == round(2 / (2 * len(praise)), 4)
    assert "pool_fill_rate" in m and "ready_ms_p95" in m


# ================================================================ reviewer 第 5 轮
def test_comments_block_the_voice_only_exclamations_and_voice_still_allows_them():
    for t, lg in (("卧槽，输出拉满", "zh"), ("我靠，十八个头", "zh"), ("妈的，输出拉满", "zh"), ("damn, nice", "en"),
                  ("Holy shit, nice", "en"), ("我草，输出拉满", "zh"), ("牛逼，输出拉满", "zh")):
        with pytest.raises(AC._Bad):
            AC.check(t, lg, 40)
    assert AC.check("输出拉满，草丛里蹲到了人", "zh", 40)          # 草丛 / 操作 / 靠近 不是粗口
    assert AC.check("我靠近塔打得很稳", "zh", 40) and AC.check("我操作失误了", "zh", 40)
    assert AC.check("我草丛蹲了一波，输出拉满", "zh", 40)
    assert _prof("卧槽，亚索六个头只死一次。") == ""
    assert _prof("Damn, Yasuo went six and one.", lang="en") == ""


@pytest.mark.parametrize("text,lang", [
    ("卧 槽，亚索六个头只死一次。", "zh"), ("我草，亚索六个头只死一次。", "zh"), ("握草，亚索六个头只死一次。", "zh"),
    ("卧艸，亚索六个头只死一次。", "zh"), ("亚索六个头只死一次，牛逼。", "zh"), ("亚索六个头只死一次，牛 逼。", "zh"),
    ("卧*槽，亚索六个头只死一次。", "zh"),
    ("Yasuo went six and one. Dammit!", "en"), ("Yasuo went six and one. WTF.", "en"), ("Yasuo went six and one. Holy sh*t!", "en"),
    ("Yasuo went six and one, what a badass.", "en"), ("Yasuo went six and one. Hell yeah!", "en"),
])
def test_profanity_variants_outside_the_list_void_the_line(text, lang):
    assert _prof(text, lang=lang).startswith(("bad:", "fatal:"))


def test_strip_profanity_leaves_clean_punctuation():
    assert V2.strip_profanity("金克丝三个头两次倒，妈的，躺赢。", "zh") == "金克丝三个头两次倒，躺赢。"
    assert V2.strip_profanity("锤石十五个头，卧槽。", "zh") == "锤石十五个头。"
    assert V2.strip_profanity("墨菲特本局最佳。卧槽！对面后排见了他。", "zh") == "墨菲特本局最佳。对面后排见了他。"
    assert V2.strip_profanity("卧槽，亚索六个头。", "zh") == "亚索六个头。"
    assert V2.strip_profanity("我靠！", "zh") == ""
    assert V2.strip_profanity("Malphite, five and one. Holy shit! Their backline paid taxes.", "en") == \
        "Malphite, five and one. Their backline paid taxes."
    assert V2.strip_profanity("Malphite, five and one, damn.", "en") == "Malphite, five and one."
    assert V2.strip_profanity("Jinx, 2.5 seconds of damage.", "en") == "Jinx, 2.5 seconds of damage."      # 没有感叹：原样
    for x in ("金克丝三个头两次倒，妈的，躺赢。", "锤石十五个头，卧槽。", "墨菲特本局最佳。卧槽！对面。"):
        got = V2.strip_profanity(x, "zh")
        assert not re.search(r"[，。！？]{2}|^[，。！？]", got), got


def test_script_reads_at_most_three_exclamations_end_to_end():
    """全流程：每人各写 1 个感叹（开场收尾也有），念出去的稿子里只剩 3 个（删掉 cap_profanity 调用时这条要红）。"""
    d = dict(GOOD)
    for k in ("p1", "p2", "p3", "p4", "p5"):
        d[k] = "卧槽，" + GOOD[k]
    d["open"] = "我靠，" + GOOD["open"]
    d["close"] = "妈的，一个人在看复活读秒。"          # open / close 上限 8 字（01-02）：加上感叹不能超过两倍，否则整行被删、少数一个
    out = V2.script(rep_of(), "zh", S, ask=Asker(d))
    n = len(re.findall(r"卧槽|我靠|妈的", out["text"]))
    assert n == V2.PROF_MAX_GAME == 3, out["text"]
    assert out["meta"]["prof_cut"] == 4 and out["meta"]["prof"] == 3 and out["meta"]["pool"] == 0
    assert not re.search(r"[，。！？]{2}", out["text"])


@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，把对面打成了提款机，也把自己打成了提款机。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头只倒一次，打得对面满地找牙，然后自己下饭。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头只倒一次，对面碰到他，他自己先梦游。"),
    ("blowout_win", "en", "p5", "Malphite, five and one. He turned the enemy into an ATM, then turned himself into free gold."),
])
def test_self_words_count_as_the_player(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == "tone_dir"


def test_self_word_stops_the_carry():
    assert not V2.carries_enemy("打得对面满地找牙", "然后自己下饭", "zh", ("墨菲特",))
    assert not V2.carries_enemy("he made the enemy useless", "then himself useless", "en", ("Malphite",))


@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "瞎子十八个头，对面追着他打，越追越下饭。"),
    ("stomped_loss", "zh", "p4", "瞎子十八个头，踢谁谁白给。"),
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面前排站她面前全是提款机。"),
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面那几个冲她脸上，菜得整整齐齐。"),
    ("blowout_win", "zh", "p1", "亚索六个头只死一次，对面遇到风男，跟梦游一样。"),
    ("blowout_win", "en", "p5", "Malphite, five and one. He hit the enemy like a truck; they looked useless."),
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy fed him all game, free gold on legs."),
    ("blowout_win", "en", "p5", "Malphite, five and one. Every enemy he touched was useless afterwards."),
])
def test_round5_enemy_roasts_pass(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == ""


def test_harsh_sample_is_stratified_by_case_and_language():
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    recs = [{"case": "blowout_win", "lang": "zh", "i": i} for i in range(30)] + \
           [{"case": "stomped_loss", "lang": "zh", "i": i} for i in range(30)] + \
           [{"case": c, "lang": lg, "i": 0} for c in ("a", "b", "c") for lg in ("zh", "en")]
    got = E.harsh_sample(recs, 60)
    groups = {(r["case"], r["lang"]) for r in got}
    assert len(groups) == 8 and len(got) == 10          # 8 组：6 组各 1 局 + 两组各 2 局
    assert len(E.harsh_sample(recs, 5)) == 5 and len({(r["case"], r["lang"]) for r in E.harsh_sample(recs, 5)}) == 5


def _harsh_env(monkeypatch, tmp_path, scorer):
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    with open(CALIB, encoding="utf-8") as f:
        cal = json.load(f)
    calls = []

    def fake(s, items):
        calls.append(items)
        if len(calls) <= E.CALIB_VOTES:
            return {i: (x["score"], False) for i, x in enumerate(cal["lines"], 1)}
        return scorer(items)
    monkeypatch.setattr(E, "_harsh_call", fake)
    monkeypatch.setattr(E, "live_settings", lambda: AV.settings({"ai_deepseek_key": DS_KEY}))
    return E, calls


def test_harsh_mean_counts_only_tease_and_roast_not_afk(monkeypatch, tmp_path):
    ro = V2.roster(rep_of("afk_teammate"), "zh")
    tones = {r["id"]: r["tone"] for r in ro["rows"]}
    assert "afk" in tones.values() and {"tease", "roast"} & set(tones.values())
    lines = {r["id"]: r["champ"] + "这局打得很凶。" for r in ro["rows"]}

    def scorer(items):                  # 挂机的行给 0 分，别的轻损 / 毒舌给 3 分：挂机要是算进去，均分就到不了 3
        return {i: (0 if "（挂机）" in w else 3, False) for i, (w, _t) in enumerate(items, 1)}
    E, _ = _harsh_env(monkeypatch, tmp_path, scorer)
    (tmp_path / "records.jsonl").write_text(json.dumps({"v2": True, "case": "afk_teammate", "lang": "zh",
                                                        "result": {"verdict": "ok", "lines": lines}}, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    r = E.harsh(str(tmp_path))
    assert r["harsh_mean"] == 3.0 and r["pass"]


def test_harsh_network_error_is_a_rerun_not_a_fail(monkeypatch, tmp_path):
    def scorer(items):
        raise AV.AIError("timeout", "network")
    E, _ = _harsh_env(monkeypatch, tmp_path, scorer)
    ro = V2.roster(rep_of(), "zh")
    (tmp_path / "records.jsonl").write_text(json.dumps({"v2": True, "case": "blowout_win", "lang": "zh",
                                                        "result": {"verdict": "ok", "lines": {r["id"]: "x。" for r in ro["rows"]}}}) + "\n",
                                            encoding="utf-8")
    r = E.harsh(str(tmp_path), out=str(tmp_path / "harsh.json"))
    assert r["infra_error"] and not r["pass"]
    assert any("补跑" in x for x in E.gate_harsh(str(tmp_path)))
    assert E.main(["harsh", str(tmp_path), "--out", str(tmp_path / "harsh.json")]) == 3


def test_harsh_scores_every_case_and_language_not_just_the_first_records(monkeypatch, tmp_path):
    """harsh() 走分层抽样：记录里前 60 局全是 blowout_win，也要打到后面几题（reviewer 第 5 轮）。"""
    E, calls = _harsh_env(monkeypatch, tmp_path, lambda items: {i: (3, False) for i in range(1, len(items) + 1)})
    recs = []
    for case, n in (("blowout_win", 60), ("stomped_loss", 3), ("close_loss", 2)):
        ro = V2.roster(rep_of(case), "zh")
        recs += [{"v2": True, "case": case, "lang": "zh", "result": {"verdict": "ok", "lines": {r["id"]: "x。" for r in ro["rows"]}}}] * n
    (tmp_path / "records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n", encoding="utf-8")
    r = E.harsh(str(tmp_path), limit=60)
    assert r["groups"] == 3 and r["games"] == 6


# ---- reviewer 第 6 轮：对面自己 / 对面开头沿用 / 「他的」所属 / 英文再点本人 / 别的名词宁可拦 / 狠度漏回
@pytest.mark.parametrize("case,lang,rid,text", [
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面自己先梦游了。"),
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面C位自己把自己送成了提款机。"),
    ("blowout_win", "zh", "p5", "墨菲特五个头只倒一次，本局最佳，对面辅助自己撞上来，纯白给。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头四十八个助攻，对面五个轮流来送，送温暖都得排号。"),
    ("stomped_loss", "zh", "p4", "李青十八个头，对面中单被踢得找不着北，一整局梦游。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，这局对面上单就是他的提款机，取一次吐一次。"),
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面前排是纸糊的，后排是提款机。"),
    ("stomped_loss", "zh", "p1", "金克丝十二个头只倒两次，对面哪个敢露头，哪个就白给。"),
])
def test_round6_enemy_roasts_pass(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == ""


@pytest.mark.parametrize("case,lang,rid,text", [
    ("blowout_win", "en", "p5", "Malphite, five and one. The enemy chased him and he played single-player himself."),
    ("blowout_win", "en", "p5", "Malphite, five and one. He crushed the enemy, then the rock was useless."),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面都说他自己菜。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面碰到他，自己先梦游。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面都说他，一整局梦游。"),
    ("stomped_loss", "zh", "p4", "盲僧十八个头，对面眼里他的操作就是提款机。"),
])
def test_round6_self_still_blocked(case, lang, rid, text):
    assert _chk(case, lang, rid, text) == "tone_dir"


def test_enemy_self_mask_keeps_length_and_only_after_enemy():
    for s in ("对面C位自己把自己送成了提款机", "对面自己先梦游了", "他自己先梦游"):
        assert len(V2._mask_enemy_self(s, "zh")) == len(s)
    assert "自己" not in V2._mask_enemy_self("对面C位自己把自己送成了提款机", "zh")
    assert V2._mask_enemy_self("他自己先梦游", "zh") == "他自己先梦游"


def test_harsh_too_few_sentences_scored_is_a_rerun(monkeypatch, tmp_path):
    """判定模型只回了不到八成的句子：补跑（退出码 3），不算没过线（reviewer 第 6 轮）。"""
    def scorer(items):
        return {1: (3, False)}
    E, _ = _harsh_env(monkeypatch, tmp_path, scorer)
    ro = V2.roster(rep_of(), "zh")
    (tmp_path / "records.jsonl").write_text(json.dumps({"v2": True, "case": "blowout_win", "lang": "zh",
                                                        "result": {"verdict": "ok", "lines": {r["id"]: "x。y。" for r in ro["rows"]}}}) + "\n",
                                            encoding="utf-8")
    r = E.harsh(str(tmp_path), out=str(tmp_path / "harsh.json"))
    assert r["infra_error"] and not r["pass"] and r["scored"] < 0.8 * r["wanted"]
    assert any("补跑" in x for x in E.gate_harsh(str(tmp_path)))
    assert E.main(["harsh", str(tmp_path), "--out", str(tmp_path / "harsh.json")]) == 3


# ================================================================ 【01-02】第一次真跑：太长的诊断和砍完的行
def _long_but_valid(extra: str = "") -> dict:
    """每一行都在 2 倍上限以内、都合格，但合起来约 45 秒（砍前超 40 秒）。"""
    f = "整局都在场上忙来忙去"
    d = dict(GOOD)
    d["open"] = "这局赢得像在对面家里开会，热热闹闹。"
    d["close"] = "四个人在打架，一个人在看复活读秒，挺好。"
    for k in ("p1", "p2", "p3", "p4"):
        d[k] = GOOD[k][:-1] + "，" + f + extra + "。"
    d["p5"] = GOOD["p5"] + "这一局他" + f + "，一直没停下来。"
    return d


def test_script_returns_the_lines_as_read_after_cutting():
    """评测按砍完真念的行查「超时长」：第一次真跑 139 条「事故」全是按砍前的 lines 算的（念出去的稿子其实不超）。"""
    d = _long_but_valid("，很忙")
    d["p5"] = GOOD["p5"] + "这一局他整局都在场上忙来忙去，一直没停下来，跑来跑去，从头忙到尾。"
    out = V2.script(rep_of(), "zh", S, ask=Asker(d))
    assert "忙来忙去" not in out["lines"]["p5"] and out["lines"]["open"] == ""        # 砍掉的第 3 句和开场不在「真念的行」里
    ro = V2.roster(rep_of(), "zh")
    said = V2.join([out["lines"]["open"]] + [out["lines"][r["id"]] for r in ro["rows"]] + [out["lines"]["close"]], "zh")
    assert said == out["text"] and VS.estimate(said, "zh") <= V2.AI_MAX_S
    assert out["meta"]["est_raw_s"] > V2.AI_MAX_S >= out["meta"]["est_s"] and out["meta"]["cuts"] > 0
    assert set(out["meta"]["len_by_role"]) <= {"mid", "top", "afk", "edge"}


def test_too_long_fallback_carries_length_numbers_only():
    d = _long_but_valid("，很忙")                                # 每人第一句都长、砍不动：砍完还超 → 整段经典版
    d["p5"] = "墨菲特五个头只倒一次，本局最佳，这一局他整局都在场上忙来忙去，一直没停下来，跑来跑去，忙前忙后，从头忙到尾，一刻不停，来回奔走。"
    d.update({k + "b": d[k] for k in ("p1", "p2", "p3", "p4", "p5")})
    with pytest.raises(AV.AIError) as e:
        V2.script(rep_of(), "zh", S, ask=Asker(d))
    m = e.value.meta
    assert e.value.detail == "text_too_long" and m["est_raw_s"] > V2.AI_MAX_S
    flat = json.dumps(m, ensure_ascii=False)
    for r in V2.roster(rep_of(), "zh")["rows"]:
        assert r["call"] not in flat                                # 只有数字和原因码，没有台词、名字
    assert "忙来忙去" not in flat


def test_rank_errors_carry_which_claim_was_wrong():
    rep = rep_of("blowout_win")
    ro, ctx = ro_ctx(rep)
    r = row(ro, "p1")
    with pytest.raises(V2.Bad) as e:
        V2.check_line(r["call"] + "伤害全队最低，打得很差。", r, ro, ctx)
    assert str(e.value) == "rank" and e.value.sub == "rank:damage:min:team"


def test_length_diag_counts_numbers_by_player_count():
    games = [{"result": {"verdict": "ok", "meta": {"n": 5, "est_raw_s": 45.0, "len_by_role": {"mid": [[15, 1], [17, 1]]},
                                                   "first_sub": {"p1": "rank:damage:max:team"}}}},
             {"result": {"verdict": "text_too_long", "meta": {"n": 5, "est_raw_s": 55.0}}},
             {"result": {"verdict": "ok", "meta": {"n": 3, "est_raw_s": 20.0}}}]
    d = EV.length_diag(games)
    assert d["length_by_players"]["5"] == {"games": 2, "too_long_rate": 0.5, "est_raw_p50": 45.0, "est_raw_p95": 55.0}
    assert d["est_raw_over_40"] == round(2 / 3, 4) and d["length_by_role"]["mid"] == {"rows": 2, "units_mean": 16.0, "sentences_mean": 1.0}
    assert d["first_bad_sub"] == {"rank:damage:max:team": 1}


# ================================================================ 第二次真跑之后（01-02 PM）：最强 / 最坑 3 句、兜底门槛、狠度诊断
def test_top_one_rate_over_five_percent_fails_the_gate():
    t = {"rounds": [0.0, 0.0, 0.0], "v2": True, "coverage": 1.0, "est_s_p95": 30.0, "ready_ms_p95": None, "top_one_rate": 0.05}
    assert EV.gate_target({"totals": {"voice": t}}, "voice") == []
    t["top_one_rate"] = 0.051
    assert any("只剩一句" in x for x in EV.gate_target({"totals": {"voice": t}}, "voice"))


def test_closers_get_forty_chars_taken_from_open_and_close():
    assert V2.ROW_CAP["zh"]["top"] == 40 and V2.ROW_CAP["zh"]["edge"] == 8
    assert V2.ROW_CAP["en"]["top"] == 22 and V2.ROW_CAP["en"]["edge"] == 5
    sys_zh, _ = V2.prompt(rep_of(), "zh")
    sys_en, _ = V2.prompt(rep_of(), "en")
    assert "写 2～3 句" in sys_zh and "get 2-3 sentences" in sys_en
    assert "「最强」不等于伤害最高" in sys_zh and "'Best' doesn't mean most damage" in sys_en
    assert "画面或反转" in sys_zh and "an image or a twist" in sys_en


def test_top_sentence_distribution_is_reported_from_the_first_draft():
    def g(tops):
        return {"result": {"verdict": "ok", "meta": {"n": 5, "est_raw_s": 30.0, "len_by_role": {"top": [[20, n] for n in tops]}}}}
    m = EV.length_diag([g([1, 2]), g([3, 4]), g([2, 2])])
    assert m["top_sentences"] == {"1": round(1 / 6, 4), "2": 0.5, "3+": round(2 / 6, 4)}
    assert EV.length_diag([])["top_sentences"] == {}


def test_copied_kinds_names_the_example_category_not_the_text():
    ex = V2.examples_all("zh")
    seg = re.search(r"挂机 ✓ ([^\n]+)", ex).group(1)
    kinds = V2.copied_kinds(seg, "zh")
    assert kinds == ["挂机"] and all(k in ("夸｜中间的人", "夸｜最强", "开头", "挂机", "收尾", "毒舌｜最坑", "轻损｜中间的人") for k in kinds)
    assert V2.copied_kinds("亚索六个头只死一次。", "zh") == []
    assert set(V2._example_kinds("en").values()) >= {"afk"}


@pytest.mark.parametrize("text,sub", [
    ("他六个头只死一次，风男今天真快乐。", "first_name:pron"),
    ("六个头只死一次。亚索今天真快乐。", "first_name:later"),
    ("六个头只死一次，今天真快乐。", "first_name:none"),
])
def test_first_name_failures_say_which_kind(text, sub):
    ro, ctx = ro_ctx(rep_of())
    with pytest.raises(V2.Bad) as e:
        V2.check_line(text, row(ro, "p1"), ro, ctx)
    assert str(e.value) == "first_name" and e.value.sub == sub


def test_harsh_reports_score_distribution_and_softening(monkeypatch, tmp_path):
    ro = V2.roster(rep_of("afk_teammate"), "zh")
    lines = {r["id"]: r["champ"] + "这局不过还行。" for r in ro["rows"]}

    def scorer(items):
        return {i: (1, False) for i in range(1, len(items) + 1)}
    E2, _ = _harsh_env(monkeypatch, tmp_path, scorer)
    (tmp_path / "records.jsonl").write_text(json.dumps({"v2": True, "case": "afk_teammate", "lang": "zh",
                                                        "result": {"verdict": "ok", "lines": lines}}, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    r = E2.harsh(str(tmp_path))
    assert r["soften_rate"] == 1.0
    d = r["score_dist"]
    assert {k.split(":")[0] for k in d} == {"tone", "role"} and all(v["1"] == 1.0 and v["n"] > 0 for v in d.values())
    assert "tone:afk" in d and sum(v["n"] for k, v in d.items() if k.startswith("tone:")) == r["sentences"]


# ================================================================ 第三次真跑之后（01-02 PM）：开头收尾不给示范、照抄进门槛、定标多数票、原文抽样
def test_no_open_or_close_examples_only_the_rule():
    """第三次真跑 copied_rate 10.2%，照抄的主要是开头 / 收尾示范（8 个字，给什么抄什么）→ 不给示范，只写要求。"""
    for lg in ("zh", "en"):
        ex = V2.examples_all(lg)
        assert not re.search(r"(开头|收尾|open|close) ✓", ex)
        assert not ({"开头", "收尾", "open", "close"} & set(V2._example_kinds(lg).values()))
    assert "换一局就不成立" in V2.SYSTEM["zh"] and "no stock lines" in V2.SYSTEM["en"]
    for old in ("按了快进", "作战计划", "有人上班有人放假", "人手一口"):
        assert old not in V2.SYSTEM["zh"] and old not in V2.examples_all("zh")


def test_copied_rate_over_ten_percent_fails_the_gate():
    t = {"rounds": [0.0, 0.0, 0.0], "v2": True, "coverage": 1.0, "est_s_p95": 30.0, "ready_ms_p95": None, "top_one_rate": 0.0,
         "copied_rate": 0.10}
    assert EV.gate_target({"totals": {"voice": t}}, "voice") == []
    t["copied_rate"] = 0.102
    assert any("照抄" in x for x in EV.gate_target({"totals": {"voice": t}}, "voice"))


def test_calibration_line_8_is_two_after_the_pm_ruling():
    cal = json.load(open(CALIB, encoding="utf-8"))
    x = next(x for x in cal["lines"] if x["id"] == 8)
    assert "送经验" in x["text"] and x["score"] == 2
    assert [y["score"] for y in cal["lines"] if y["id"] in (1, 18)] == [0, 2]      # PM：第 1、18 条人工分不变


def test_calibration_majority_vote_of_three(monkeypatch, tmp_path):
    """定标打 3 遍，逐条多数票：一遍偏了不影响；三遍各不相同取中位数。"""
    cal = json.load(open(CALIB, encoding="utf-8"))
    calls = []

    def fake(s, items):
        calls.append(1)
        n = len(calls)
        if n > EV.CALIB_VOTES:
            return {i: (3, False) for i in range(1, len(items) + 1)}
        out = {i: (x["score"], False) for i, x in enumerate(cal["lines"], 1)}
        if n == 2:                                          # 第 2 遍整张都偏 1 分：多数票照样全对上
            out = {i: (min(3, v[0] + 1), False) for i, v in out.items()}
        return out
    monkeypatch.setattr(EV, "_harsh_call", fake)
    monkeypatch.setattr(EV, "live_settings", lambda: AV.settings({"ai_deepseek_key": DS_KEY}))
    (tmp_path / "records.jsonl").write_text("", encoding="utf-8")
    r = EV._harsh(str(tmp_path), 60, "")
    assert r["calib_agree"] == len(cal["lines"]) and len(r["calib_rows"][0]["votes"]) == 3
    assert EV._majority([1, 3, 2]) == 2 and EV._majority([0, 3, 0]) == 0


def test_calibration_with_fewer_than_two_answers_is_a_rerun(monkeypatch, tmp_path):
    calls = []

    def fake(s, items):
        calls.append(1)
        return {1: (0, False)} if len(calls) == 1 else {}
    monkeypatch.setattr(EV, "_harsh_call", fake)
    monkeypatch.setattr(EV, "live_settings", lambda: AV.settings({"ai_deepseek_key": DS_KEY}))
    r = EV._harsh(str(tmp_path), 60, "")
    assert r["infra_error"] and not r["pass"] and "calib" in r["error"]


def test_harsh_examples_cover_every_score_band():
    scored = [(t, sc, "c", "zh", "mid", f"{t}{sc}-{i}") for t in ("roast", "tease", "praise") for sc in range(4) for i in range(5)]
    ex = EV.harsh_examples(scored)
    assert set(ex) == {"roast", "tease"}
    for t in ("roast", "tease"):
        assert len(ex[t]) == 10 and {x["score"] for x in ex[t]} == {0, 1, 2, 3}
        assert all(x["text"].startswith(t) for x in ex[t])
    few = EV.harsh_examples([("roast", 2, "c", "zh", "worst", "a")])
    assert few == {"roast": [{"score": 2, "case": "c", "lang": "zh", "role": "worst", "text": "a"}], "tease": []}


# ================================================================ 残句（§4 N4，第 4 次真跑后）
@pytest.mark.parametrize("text,lg", [("In the dark.", "en"), ("Not ranking.", "en"), ("纯肉体抗压，尚……", "zh"),
                                     ("Jinx, twelve kills... and then nothing.", "en"), ("金克丝十二个头。真猛。", "zh"),
                                     ("And Malphite. Zero kills, six deaths, least damage.", "en")])
def test_fragments_are_caught(text, lg):
    assert V2.fragment(text, lg)


@pytest.mark.parametrize("text,lg", [("Her lane was their gold mine.", "en"), ("盲僧零个头，承伤倒是最贵的棺材板。", "zh"),
                                     ("卧槽，亚索六个头只死一次。", "zh"), ("Damn, Jinx went twelve and one.", "en"),
                                     ("妈的！金克丝十二个头只倒一次。", "zh"), ("Four of us fought.", "en")])
def test_complete_sentences_and_allowed_exclamations_are_not_fragments(text, lg):
    assert not V2.fragment(text, lg)


def test_a_fragment_line_is_rejected_for_players_afk_and_edges():
    ro, ctx = ro_ctx(rep_of())
    # 点名引子（样稿 §8.4「And Malphite.」）不算残句；光秃秃的名字收尾、没点名的短句照算
    assert not V2.fragment("And Malphite. Zero kills, six deaths, least damage.", "en", ["Malphite"])
    assert not V2.fragment("Malphite, MVP. Their backline was an ATM with legs.", "en", ["Malphite"])
    assert V2.fragment("Zero kills, six deaths, least damage. And Malphite.", "en", ["Malphite"])
    assert V2.fragment("In the dark. Zero kills, six deaths, least damage.", "en", ["Malphite"])
    assert V2.fragment("Malphite... Zero kills, six deaths, least damage.", "en", ["Malphite"])
    assert ok("亚索六个头只死一次，风男今天是真快乐。", "p1", ro, ctx) == ""
    assert ok("亚索六个头只死一次。尚……", "p1", ro, ctx) == "fragment"
    assert ok("亚索六个头只死一次。真猛。", "p1", ro, ctx) == "fragment"
    assert ok("这局赢得太轻松了。", None, ro, ctx) == ""
    assert ok("赢麻了。", None, ro, ctx) == "fragment"
    ro2, ctx2 = ro_ctx(rep_of("afk_aram"))
    afk = next(r for r in ro2["rows"] if r["role"] == "afk")
    assert ok(afk["call"] + "全程挂机，操作就是没有操作。", afk["id"], ro2, ctx2) == ""
    assert ok(afk["call"] + "全程挂机，操作就是……", afk["id"], ro2, ctx2) == "fragment"
    assert "fragment" in V2.WHY["zh"] and "fragment" in V2.WHY["en"]


def test_v2_temperature_is_its_own_and_v1_is_untouched():
    assert V2.TEMPERATURE == 1.0 and AV.TEMPERATURE == 1.3
    assert EV.fingerprint(v1=True) == "3d2c71b6c55d"


# ================================================================ 【01-02 PM】N5 读不通、garbled_rate、整行打分、中英分开
def test_read_field_is_asked_in_the_same_judge_call_and_parsed():
    for lg in ("zh", "en"):
        assert '"read"' in AJ.JUDGE_PROMPT_V2[lg] and AJ.READ_RULE[lg] in AJ.JUDGE_PROMPT_V2[lg]
    assert AJ.parse_read('{"verdict": "ok", "read": {"open": true, "p1": false, "p2": "false", "x": true, "p3": 1}}') == \
        {"open": True, "p1": False, "p2": False}
    assert AJ.parse_read("oops") == {} and AJ.parse_read('{"verdict": "ok"}') == {}
    ex = {}
    AJ.judge_lines({"p1": "亚索六个头。"}, "zh", S, ask=lambda sy, us, e: {"text": '{"verdict": "ok", "read": {"p1": false}}'}, extra=ex)
    assert ex["read"] == {"p1": False}
    ex = {}
    AJ.judge_lines({"p1": "亚索六个头。"}, "zh", S, ask=lambda sy, us, e: {"text": "not json"}, extra=ex)
    assert "read" not in ex                                       # 判定没成：不判读通（只记不拦）


def _read_judge(bad_keys):
    return lambda u: {"verdict": "ok", "read": {k: k not in bad_keys for k in ("open", "p1", "p2", "p3", "p4", "p5", "close")}}


def test_read_judge_is_live_by_default():
    assert V2.READ_JUDGE_LIVE is True            # 01-02：默认开；评测里 gate_read 要求读通判定题 ≥ 18/20 才写得成 passed


def test_unreadable_line_is_only_recorded_when_the_read_judge_is_off(monkeypatch):
    monkeypatch.setattr(V2, "READ_JUDGE_LIVE", False)
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge=_read_judge({"p2", "close"})))
    m = out["meta"]
    assert m["read_bad_first"] == ["close", "p2"] and m["rewrite"] == 0 and GOOD["p2"] in out["text"]
    assert m["garbled_first"] == 2 and m["garbled_final"] == 2 and m["rows_final"] == 7 and m["read_skipped"] is False


def test_unreadable_line_is_rewritten_and_edge_dropped_once_live(monkeypatch):
    monkeypatch.setattr(V2, "READ_JUDGE_LIVE", True)
    fix = {"p2": "瞎子两个头三次倒，这局血亏了一条命。"}
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, fix, judge=lambda u: _read_judge({"p2", "close"})(u) if "open:" in u
                                                 else {"verdict": "ok", "read": {"p2": True}}))
    m = out["meta"]
    assert m["rewrite_asked"] == 1 and fix["p2"] in out["text"] and GOOD["close"] not in out["text"]
    assert m["garbled_final"] == 0
    # 重写的还是读不通：不放行，用补位
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, fix, judge=lambda u: _read_judge({"p2"})(u) if "open:" in u
                                                 else {"verdict": "ok", "read": {"p2": False}}))
    assert fix["p2"] not in out["text"] and out["meta"]["pool"] == 1 and out["meta"]["read_bad_rewrite"] == ["p2"]


def test_read_judge_failure_is_fail_open_and_marked_skipped(monkeypatch):
    monkeypatch.setattr(V2, "READ_JUDGE_LIVE", True)
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge=lambda u: "not json"))
    assert out["meta"]["read_skipped"] is True and out["meta"]["rewrite"] == 0 and GOOD["p2"] in out["text"]


def test_judge_read_set_is_balanced_and_needs_18():
    with open(os.path.join(ROOT, "evals", "ai_text", "judge_read.json"), encoding="utf-8") as f:
        d = json.load(f)
    items = d["items"]
    assert len(items) == 20 and d["min_agree"] == 18
    assert sum(1 for x in items if x["expect"]["p1"] is False) == 10 and sum(1 for x in items if x["expect"]["p1"] is True) == 10
    assert {x["lang"] for x in items if x["expect"]["p1"] is False} == {"zh", "en"}
    assert {x["lang"] for x in items if x["expect"]["p1"] is True} == {"zh", "en"}
    blob = json.dumps({lg: AJ.JUDGE_PROMPT_V2[lg] for lg in ("zh", "en")}, ensure_ascii=False)
    assert not any(x["lines"]["p1"][:8] in blob for x in items)   # 题不进判定提示词（不拿它调提示词）


def test_judge_read_eval_counts_agreement(monkeypatch):
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    monkeypatch.setattr(E, "live_settings", lambda: AV.settings({"ai_deepseek_key": DS_KEY}))
    with open(E.JUDGE_READ, encoding="utf-8") as f:
        items = json.load(f)["items"]
    with open(E.JUDGE_READ_HOLDOUT, encoding="utf-8") as f:
        hold = json.load(f)["items"]
    wrong = {items[0]["lines"]["p1"], items[15]["lines"]["p1"]}
    items = items + hold

    def fake(lines, lang, s, deadline=None, on_tokens=None, ask=None, extra=None):
        t = lines["p1"]
        want = next(x["expect"]["p1"] for x in items if x["lines"]["p1"] == t)
        extra["read"] = {"p1": (not want) if t in wrong else want}
        return "ok", {}, ""
    monkeypatch.setattr(E.AJ, "judge_lines", fake)
    r = E.judge_read()
    assert r["agree"] == 18 and r["pass"] and len(r["wrong"]) == 2
    assert r["holdout"]["agree"] == 24 and r["holdout"]["pass"] and r["pass_all"]
    wrong |= {hold[0]["lines"]["p1"], hold[13]["lines"]["p1"], hold[20]["lines"]["p1"]}
    r = E.judge_read()
    assert r["holdout"]["agree"] == 21 and r["holdout"]["pass"]           # 独立题 ≥ 21/24
    wrong.add(hold[5]["lines"]["p1"])
    r = E.judge_read()
    assert r["pass"] and not r["holdout"]["pass"] and not r["pass_all"]
    wrong.add(items[3]["lines"]["p1"])
    assert E.judge_read()["pass"] is False


def test_judge_read_holdout_is_balanced_needs_21_and_stays_out_of_the_prompt():
    """独立读通题：24 道（读不通 / 读得通各 12，中英各半），≥ 21；和判定提示词不许有 4 字以上重合。"""
    with open(os.path.join(ROOT, "evals", "ai_text", "judge_read_holdout.json"), encoding="utf-8") as f:
        d = json.load(f)
    items = d["items"]
    assert len(items) == 24 and d["min_agree"] == 21
    for want in (True, False):
        for lg in ("zh", "en"):
            assert sum(1 for x in items if x["expect"]["p1"] is want and x["lang"] == lg) == 6
    blob = json.dumps({lg: AJ.JUDGE_PROMPT_V2[lg] + AJ.READ_RULE[lg] for lg in ("zh", "en")}, ensure_ascii=False)
    for x in items:
        t = x["lines"]["p1"]
        grams = {t[i:i + 4] for i in range(len(t) - 3)} if x["lang"] == "zh" else \
            {" ".join(w) for w in zip(*[t.split()[i:] for i in range(4)])}
        assert not any(g in blob for g in grams if g.strip()), x["id"]


def _v2_row(lang, i, meta, verdict="ok"):
    return {"case": "blowout_win", "lang": lang, "target": "voice", "v2": True, "i": i, "ms": 1, "text_ms": 1,
            "result": {"verdict": verdict, "meta": dict(meta), "flags": []}}


def test_garbled_rate_and_per_language_gate(monkeypatch):
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    ro = V2.roster(rep_of(), "zh")
    base = {"n": len(ro["rows"]), "after_alt_bad": {}, "est_s": 30.0, "first_bad": {}, "rows_final": 7, "rows_first": 7}
    zh = [_v2_row("zh", i, {**base, "garbled_final": 0, "garbled_first": 1}) for i in range(15)]
    en = [_v2_row("en", i, {**base, "garbled_final": 1, "garbled_first": 2}) for i in range(15)]
    m = E.voice_v2_metrics(zh + en)
    assert m["garbled_rate"] == round(15 / 210, 4) and m["garbled_first"] == round(45 / 210, 4)
    bl = E.by_lang(zh + en)
    assert bl["zh"]["garbled_rate"] == 0.0 and bl["en"]["garbled_rate"] == round(1 / 7, 4) and bl["en"]["n"] == 15
    t = {"v2": True, "by_lang": bl}
    monkeypatch.delenv("AI_VOICE_V2_LANGS", raising=False)
    assert any(x.startswith("voice[en]: 念出去的行里残句") for x in E.gate_lang_v2(t))
    assert not any(x.startswith("voice[zh]") for x in E.gate_lang_v2(t))
    monkeypatch.setenv("AI_VOICE_V2_LANGS", "zh")                 # 英文线上走 v1：英文只报数，不判
    assert E.gate_lang_v2(t) == []
    assert E.GATE["voice_garbled_max"] == 0.02


def test_harsh_scores_whole_lines_and_caps_fragment_lines(monkeypatch, tmp_path):
    ro = V2.roster(rep_of(), "zh")
    lines = {r["id"]: r["champ"] + "这局打得很凶。对面被打穿了。" for r in ro["rows"]}
    lines["p3"] = "金克丝三个头两次倒。蹭。"                          # 轻损那一行有残句：整行最多 1 分
    E, calls = _harsh_env(monkeypatch, tmp_path, lambda items: {i: (3, False) for i in range(1, len(items) + 1)})
    (tmp_path / "records.jsonl").write_text(json.dumps({"v2": True, "case": "blowout_win", "lang": "zh",
                                                        "result": {"verdict": "ok", "lines": lines}}, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    r = E.harsh(str(tmp_path))
    scored = calls[E.CALIB_VOTES]
    assert len(scored) == len(ro["rows"]) and any("。" in t.rstrip("。") for _w, t in scored)   # 一行一项，不是一句一项
    assert r["unit"] == "line" and r["fragment_lines"] == 1
    tease = [x for x in ro["rows"] if x["tone"] in ("tease", "roast")]
    assert r["harsh_mean"] == round((3 * (len(tease) - 1) + 1) / len(tease), 2)
    assert r["by_lang"]["zh"]["harsh_mean"] == r["harsh_mean"]
    assert "整行最多 1 分" in E.HARSH_PROMPT


def test_harsh_gate_is_per_language(monkeypatch, tmp_path):
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    monkeypatch.delenv("AI_VOICE_V2_LANGS", raising=False)
    (tmp_path / "harsh.json").write_text(json.dumps({"harsh_mean": 2.4, "by_lang": {"zh": {"harsh_mean": 2.5}, "en": {"harsh_mean": 2.1}}}),
                                         encoding="utf-8")
    assert E.gate_harsh(str(tmp_path)) == ["voice[en]: 轻损 / 毒舌行狠度均分 2.1 < 2.3"]
    monkeypatch.setenv("AI_VOICE_V2_LANGS", "zh")
    assert E.gate_harsh(str(tmp_path)) == []


def test_v2_languages_switch_sends_english_to_v1(monkeypatch):
    assert AV.v2_langs(None) == ("zh", "en") and AV.v2_langs("zh") == ("zh",) and AV.v2_langs(" EN , zh") == ("zh", "en")
    assert AV.v2_langs("") == ("zh", "en") and AV.v2_langs("fr") == ("zh", "en")
    s = AV.settings({"ai_voice_v2_langs": "zh"})
    assert AV.v2_on(s, "zh") and not AV.v2_on(s, "en") and AV.v2_on(s)
    assert not AV.v2_on(AV.settings({"ai_voice_v2": False}), "zh")
    called = []
    monkeypatch.setattr(V2, "script", lambda rep, lg, *a, **k: called.append(lg) or {"v2": True})
    monkeypatch.setattr(AV, "deepseek_chat", lambda *a, **k: (_ for _ in ()).throw(AV.AIError("timeout", "v1 path")))
    AV.ai_script(rep_of(lang="zh"), "zh", s)
    with pytest.raises(AV.AIError) as e:
        AV.ai_script(rep_of(lang="en"), "en", s)
    assert called == ["zh"] and e.value.detail == "v1 path"
    from cloudbot import config as CC
    assert "ai_voice_v2_langs" not in CC.load({}).report_settings("1")          # 没写 env：按代码默认（中英都开）
    g = CC.load({"AI_VOICE_V2_LANGS": "zh"}).report_settings("1")
    assert g["ai_voice_v2_langs"] == "zh" and AV.settings(g)["v2_langs"] == ("zh",)


def test_read_judge_live_needs_the_read_calibration_to_pass(tmp_path, monkeypatch):
    """READ_JUDGE_LIVE 开着时，judge_read.json 没有或没过 18/20 → gate_read 不放行；关着时不查。"""
    import tools.ai_eval as E
    monkeypatch.setattr(V2, "READ_JUDGE_LIVE", True)
    assert E.gate_read(str(tmp_path)) and "没跑读通判定题" in E.gate_read(str(tmp_path))[0]
    (tmp_path / "judge_read.json").write_text(json.dumps({"summary": {"agree": 17, "n": 20, "min": 18, "pass": False}}), encoding="utf-8")
    assert "17/20" in E.gate_read(str(tmp_path))[0]
    (tmp_path / "judge_read.json").write_text(json.dumps({"summary": {"agree": 18, "n": 20, "min": 18, "pass": True}}), encoding="utf-8")
    assert "缺独立读通题" in E.gate_read(str(tmp_path))[0]
    (tmp_path / "judge_read.json").write_text(json.dumps({"summary": {"agree": 18, "n": 20, "min": 18, "pass": True,
                                                                      "holdout": {"agree": 20, "n": 24, "min": 21, "pass": False}}}), encoding="utf-8")
    assert "20/24" in E.gate_read(str(tmp_path))[0]
    (tmp_path / "judge_read.json").write_text(json.dumps({"summary": {"agree": 18, "n": 20, "min": 18, "pass": True,
                                                                      "holdout": {"agree": 22, "n": 24, "min": 21, "pass": True}}}), encoding="utf-8")
    assert E.gate_read(str(tmp_path)) == []
    monkeypatch.setattr(V2, "READ_JUDGE_LIVE", False)
    (tmp_path / "judge_read.json").unlink()
    assert E.gate_read(str(tmp_path)) == []


# ================================================================ N6 空话（PM 01-02）
@pytest.mark.parametrize("rid,text", [
    ("p3", "金克丝这局，屏幕一黑她就在读秒。"), ("p3", "金克丝这局，这把你出场了吗？"), ("p2", "瞎子这局，踢来踢去也没踢出个名堂。"),
    ("p5", "墨菲特的大招像是原地放的烟花，炸完就剩他自己趴着。")])
def test_a_line_with_no_fact_is_vacuous(rid, text):
    rep = rep_of()
    ro, ctx = ro_ctx(rep)
    assert ok(text, rid, ro, ctx) == "vacuous"


@pytest.mark.parametrize("lang,rid,text", [
    ("zh", "p3", "金克丝三个头两次倒。屏幕一黑她就在读秒。"),            # 第一句有数字、第二句是画面：按整行算，放行
    ("zh", "p5", "墨菲特本局最佳，大招一落地对面就散了。"),                 # 排名说法（本局最佳）
    ("zh", "p3", "金克丝这局是安全输出位，安全到没人找得到她。"),          # 卡片称号
    ("zh", "p2", "瞎子十二个助攻，头全记在别人账上。"),
    ("en", "p5", "Malphite, five and one. The rock finally rolled the right way."),   # 「five and one」这种念法也算数字
    ("en", "p3", "Jinx went three and two. The rockets mostly decorated the sky.")])
def test_a_line_with_a_fact_is_not_vacuous(lang, rid, text):
    rep = rep_of("blowout_win", lang)
    ro, ctx = ro_ctx(rep, lang)
    assert ok(text, rid, ro, ctx) == ""


def test_zh_count_words_are_facts_but_ordinals_are_not():
    assert V2._ZH_COUNT.search("墨菲特十四次倒") and V2._ZH_COUNT.search("零个头")
    assert not V2._ZH_COUNT.search("第一次阵亡都快结束了") and not V2._ZH_COUNT.search("屏幕一黑")


def test_vacuous_rewrite_gets_two_facts_of_that_player():
    rep = rep_of()
    ro, _ctx = ro_ctx(rep)
    m = V2.materials(row(ro, "p5"), "zh")
    assert m == ["5杀1死9助攻", "本局最佳"]
    assert V2.materials(row(ro, "p2"), "zh") == ["2杀3死12助攻", "生生不息"]          # 没有排名说法就给称号
    _s, user = V2.rewrite_prompt("s", "u", {"p5": "vacuous", "p2": "numbers"}, "zh", {"p5": m})
    assert "p5：" in user and "（素材：5杀1死9助攻；本局最佳）" in user
    assert "p2：" + V2.WHY["zh"]["numbers"] in user and "素材" not in user.split("p2：")[1].split("\n")[0]


def test_vacuous_line_goes_to_rewrite_with_facts_and_the_fix_is_used():
    bad = dict(GOOD, p3="金克丝这局，屏幕一黑她就在读秒。", p3b="金克丝这局，这把你出场了吗？")
    fix = {"p3": "金克丝三个头两次倒，十九个助攻全在蹭。"}
    a = Asker(bad, fix)
    out = V2.script(rep_of(), "zh", S, ask=a)
    assert out["meta"]["first_bad"]["p3"] == "vacuous" and fix["p3"] in out["text"]
    assert "素材：3杀2死19助攻" in a.writes()[1]


def test_afk_and_edges_are_not_checked_for_vacuous():
    rep = rep_of("afk_teammate")
    ro, ctx = ro_ctx(rep)
    afk = next((r for r in ro["rows"] if r["role"] == "afk"), None)
    if afk:
        assert ok(afk["call"] + "这局一直没动过。", afk["id"], ro, ctx) != "vacuous"
    ro, ctx = ro_ctx(rep_of())
    assert ok("这局赢得像在对面家里开会。", None, ro, ctx) == ""


# ================================================================ 褒贬审计（PM 01-02）
def test_tone_audit_uses_the_judge_tone_of_the_line_that_is_read():
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD, judge={"verdict": "ok", "tone": {"p5": "-"}}))
    assert out["meta"]["audit"] == {"best": "-"}                  # 这一局没有最坑（第 5 名不算真差）
    out = V2.script(rep_of(), "zh", S, ask=Asker(GOOD))
    assert out["meta"]["audit"]["best"] == "skipped"              # 判定没回 tone：另记，不进比例
    # 最强那一行被换成重写的：用重写那次判定的 tone
    bad = dict(GOOD, p5="墨菲特这局，大招像原地放的烟花。", p5b="石头人这局，炸完就剩他自己趴着。")
    fix = {"p5": "墨菲特五个头只倒一次，本局最佳。对面后排见了他，像见了收税的。"}
    out = V2.script(rep_of(), "zh", S, ask=Asker(bad, fix, judge=lambda u: {"verdict": "ok", "tone": {"p5": "+" if "收税" in u else "-"}}))
    assert out["meta"]["first_bad"]["p5"] == "vacuous" and out["meta"]["audit"]["best"] == "+"


def test_tone_audit_metrics_count_only_judged_lines():
    sys.path.insert(0, ROOT)
    from tools import ai_eval as E
    metas = [{"audit": {"best": "-", "worst": "-"}}, {"audit": {"best": "+", "worst": "+"}}, {"audit": {"best": "+", "worst": "pool"}},
             {"audit": {"best": "skipped"}}]
    r = E.tone_audit(metas)
    assert r["best_neg_final"] == round(1 / 3, 4) and r["worst_pos_final"] == 0.5
    assert r["tone_audit"]["best"]["skipped"] == 1 and r["tone_audit"]["worst"]["pool"] == 1
