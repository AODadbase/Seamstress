"""AI 战报短评（`seamstress/ai_comments.py`）：DeepSeek 一次写全队每人一句，失败按人 / 整局退回句子池。

全部离线：HTTP 换成假的（`ai_voice.transport`），用量文件放在 pytest 的临时目录；不碰真实数据目录。
覆盖：默认关、缺 key、正常替换（含全队一句）、退回矩阵（HTTP 错误 / 超时 / 连不上 / 坏 JSON / 慢到超过硬上限）、
逐句检查（缺人、超长、Markdown、评分词、屏蔽词、语言、模式词、重复）、每日上限（和 AI 语音共用一个）、
提示词不带评分口径、大乱斗 / 斗魂的规矩（斗魂人数按数据）、语音读到的是 AI 那一句、设置键。"""
from __future__ import annotations

import json
import logging
import os
import socket
import sys
import time
import urllib.error

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from seamstress import ai_comments as AC, ai_voice as AV, commentary as C, config as config_mod, presets  # noqa: E402
from seamstress import postgame as P, score8, voice_script as VS  # noqa: E402
from tests.test_r212_voice import other, rift  # noqa: E402

DS_KEY = "sk-deepseek-SECRET-0123456789abcdef"

ZH = ["这波输出拉满，全场最亮", "团战进场时机太准了", "前排扛得稳稳当当", "人在场上，魂在泉水", "这局纯纯观光旅游"]
EN = ["Damage maxed, brightest star.", "Perfect engage timing.", "Held the front like a wall.", "Body here, soul at base.",
      "Pure sightseeing this game."]


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


class Day:
    def __call__(self):
        return "2026-12-18"


@pytest.fixture
def usage(tmp_path):
    return AV.Usage(str(tmp_path / "ai_usage.json"), today=Day())


class FakeDS:
    """假的 DeepSeek：reply = 回复内容（dict → JSON；str → 原样）；status / exc / delay 模拟各种失败。"""

    def __init__(self):
        self.calls = []
        self.reply = None
        self.status = 200
        self.exc = None
        self.delay = 0.0
        self.raw = None

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": dict(headers), "body": json.loads(body.decode("utf-8")), "timeout": timeout})
        d = self.delays.pop(0) if getattr(self, "delays", None) else self.delay   # delays：按顺序每次各睡多久
        if d:
            time.sleep(d)
        if self.exc is not None:
            raise self.exc
        if self.status != 200:
            return self.status, b'{"error":{"message":"nope"}}'
        if self.raw is not None:
            return 200, self.raw
        reply = self.queue.pop(0) if getattr(self, "queue", None) else self.reply      # queue：按顺序回（重写那次用）
        content = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        return 200, json.dumps({"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                                "usage": {"prompt_tokens": 800, "completion_tokens": 300}}).encode("utf-8")

    def user(self):
        return self.calls[-1]["body"]["messages"][1]["content"]

    def system(self):
        return self.calls[-1]["body"]["messages"][0]["content"]


@pytest.fixture
def ds(monkeypatch):
    h = FakeDS()
    monkeypatch.setattr(AV, "transport", h)
    return h


def gen(**over):
    g = {"report_ai_comments": True, "ai_deepseek_key": DS_KEY, "ai_daily_cap": 30}
    g.update(over)
    return g


def good_reply(rep, team=False, zh=ZH, en=EN):
    n = len(C.eligible(rep))
    out = {f"p{i + 1}": {"zh": zh[i % len(zh)] + ("" if i < len(zh) else str(i)), "en": en[i % len(en)]} for i in range(n)}
    if team:
        out["team"] = {"zh": "全队集体梦游了", "en": "Whole team sleepwalked."}
    return out


def pool_of(rep):
    st = rep.comments
    return {lg: dict(st[lg]) for lg in ("zh", "en")}


def loss_with_team(seed=3):
    rep = rift(seed, win=False)
    rep.win = False
    rep.team_comment = {"zh": "全队一起摆烂", "en": "Team-wide nap.", "id": "team_x", "trigger": "all_bad", "by": "template"}
    return rep


def arena3(seed=1):
    """斗魂 3 人小队（现在的版本）：从 2 人小队的模拟数据改成每队 3 人，再重新评一遍。"""
    from tests import ws3_games as G
    rep = G.game(seed, "CHERRY")
    for i, p in enumerate(rep.players):
        p.sub = i // 3 + 1
        p.team = 100 if p.sub <= 3 else 200
        p.mine = p.sub == 1
    me = rep.players[0]
    for p in rep.players:
        p.win = p.sub == me.sub
    rep.win = True
    P.assign_titles(rep)
    return rep


# ================================================================ 设置
def test_setting_defaults_off_and_is_a_local_setting():
    assert config_mod.DEFAULT_GENERAL["report_ai_comments"] is False
    assert "report_ai_comments" in config_mod.SETTINGS_GENERAL_KEYS
    assert "report_ai_comments" in presets.EXCLUDE and "report_ai_comments" not in presets.GENERAL
    assert config_mod._clean_general("report_ai_comments", 1) is True
    assert config_mod._clean_general("report_ai_comments", "") is False
    assert not AC.enabled({}) and not AC.enabled({"report_ai_comments": True})          # 没有密钥 = 不生效
    assert AC.enabled(gen()) and not AC.enabled(gen(report_ai_comments=False))


def test_off_and_no_key_never_call(ds, usage):
    rep = rift(3)
    before = pool_of(rep)
    assert AC.apply(rep, {"ai_deepseek_key": DS_KEY}, usage) == "off"
    assert AC.apply(rep, gen(ai_deepseek_key=""), usage) == "no_key"
    assert AC.apply(rep, gen(ai_deepseek_key="short"), usage) == "no_key"
    assert ds.calls == [] and pool_of(rep) == before and usage.day()["reports"] == 0


def test_sample_report_is_skipped(ds, usage):
    rep = rift(3)
    rep.sample = True
    assert AC.apply(rep, gen(), usage) == "skip" and ds.calls == []


# ================================================================ 正常路径
def test_one_call_replaces_every_line(ds, usage):
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    assert 2 <= len(ps) <= 5
    ds.reply = good_reply(rep)
    assert AC.apply(rep, gen(), usage) == "ok"
    assert len(ds.calls) == 1                                                      # 一局一次请求
    body = ds.calls[0]["body"]
    assert body["model"] == AV.DEEPSEEK_MODEL and body["thinking"] == {"type": "disabled"} and body["stream"] is False
    assert ds.calls[0]["headers"]["Authorization"] == "Bearer " + DS_KEY
    assert ds.calls[0]["timeout"] <= AC.TIMEOUT_S
    for i, p in enumerate(ps):
        assert rep.comments["zh"][p.key] == ZH[i] and rep.comments["en"][p.key] == EN[i]
        assert p.comment == ZH[i]
    assert rep.comments["by"] == "ai" and rep.comments["status"] == "ok" and rep.comments["ai"]["code"] == "ok"
    assert C.wait(rep, 0.0)                                                        # 不是 pending：发战报不用再等
    day = usage.day()
    assert day["reports"] == 1 and day["games"] == 0 and day["tok_in"] == 800 and day["tok_out"] == 300


def test_lines_fit_the_pool_budget(ds, usage):
    rep = rift(4)
    n = len(C.eligible(rep))
    exact = {f"p{i + 1}": {"zh": chr(0x4e00 + i) + ("好" * (C.MAX_LEN["zh"] - 1)), "en": chr(97 + i) + ("x" * (C.MAX_LEN["en"] - 1))}
             for i in range(n)}
    ds.reply = exact
    assert AC.apply(rep, gen(), usage) == "ok"
    assert all(len(s) <= C.MAX_LEN["zh"] for s in rep.comments["zh"].values())
    assert all(len(s) <= C.MAX_LEN["en"] for s in rep.comments["en"].values())


def test_team_line_written_too(ds, usage):
    rep = loss_with_team()
    ds.reply = good_reply(rep, team=True)
    assert AC.apply(rep, gen(), usage) == "ok"
    assert "team" in ds.system() and "全队" in ds.user()
    assert rep.team_comment["zh"] == "全队集体梦游了" and rep.team_comment["by"] == "ai" and rep.team_comment["id"] == ""


def test_no_team_line_when_pool_has_none(ds, usage):
    rep = rift(3, win=True)
    rep.team_comment = {}
    ds.reply = good_reply(rep, team=True)                                          # 模型多给了也不用
    assert AC.apply(rep, gen(), usage) == "ok"
    assert '"team"' not in ds.system() and rep.team_comment == {}


def test_bad_team_line_keeps_pool_team_line(ds, usage):
    rep = loss_with_team()
    r = good_reply(rep)
    r["team"] = {"zh": "**全队**梦游", "en": "Team asleep."}
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "ok" or rep.comments["ai"]["code"] == "partial"
    assert rep.team_comment["zh"] == "全队一起摆烂" and rep.team_comment["id"] == "team_x"


def test_fenced_json_is_accepted(ds, usage):
    rep = rift(3)
    ds.reply = "```json\n" + json.dumps(good_reply(rep), ensure_ascii=False) + "\n```"
    assert AC.apply(rep, gen(), usage) == "ok"


# ================================================================ 退回句子池（整局）
@pytest.mark.parametrize("setup, code, released", [
    (lambda h: setattr(h, "status", 401), "fallback:text_http_401", True),
    (lambda h: setattr(h, "status", 402), "fallback:text_http_402", True),
    (lambda h: setattr(h, "status", 429), "fallback:text_http_429", True),
    (lambda h: setattr(h, "status", 500), "fallback:text_http_500", True),
    (lambda h: setattr(h, "status", 400), "fallback:text_http_400", True),
    (lambda h: setattr(h, "exc", socket.timeout("slow")), "fallback:text_timeout", False),
    (lambda h: setattr(h, "exc", urllib.error.URLError(OSError("down"))), "fallback:text_net", True),
    (lambda h: setattr(h, "exc", ConnectionResetError()), "fallback:text_net", True),
    (lambda h: setattr(h, "raw", b"not json"), "fallback:text_bad_json", False),
    (lambda h: setattr(h, "reply", "我不想写 JSON。"), "fallback:comments_bad_json", False),
    (lambda h: setattr(h, "reply", "[1, 2, 3]"), "fallback:comments_bad_json", False),
    (lambda h: setattr(h, "reply", {"p9": {"zh": "没有这个人", "en": "Nobody."}}), "fallback:bad_output", False),
])
def test_fallback_matrix_keeps_pool(ds, usage, setup, code, released):
    rep = rift(5)
    before = pool_of(rep)
    by = rep.comments["by"]
    setup(ds)
    got = AC.apply(rep, gen(), usage)
    assert got == code
    assert pool_of(rep) == before and rep.comments["by"] == by and rep.comments["status"] in ("ok", "partial")
    assert rep.comments["ai"]["code"] == code
    assert usage.day()["reports"] == (0 if released else 1)                        # 没拿到回复的不算一次


def test_hard_timeout_does_not_hold_the_report(ds, usage):
    rep = rift(6)
    before = pool_of(rep)
    ds.reply = good_reply(rep)
    ds.delay = 2.0                                                                 # 服务器一直不回
    t0 = time.monotonic()
    assert AC.apply(rep, gen(), usage, timeout=0.4) == "fallback:comments_timeout"
    assert time.monotonic() - t0 < 1.5
    assert pool_of(rep) == before
    time.sleep(2.0)                                                                # 迟到的回复不会再改动战报
    assert pool_of(rep) == before


def test_default_timeout_is_short():
    assert AC.TIMEOUT_S <= 8.0 and C.WAIT_S >= AC.TIMEOUT_S


def test_unexpected_error_never_raises(ds, usage, monkeypatch):
    rep = rift(3)
    before = pool_of(rep)
    monkeypatch.setattr(AC, "facts", lambda *a: 1 / 0)
    assert AC.apply(rep, gen(), usage) == "fallback:error" and pool_of(rep) == before


# ================================================================ 逐句检查：不合格的人用句子池
@pytest.mark.parametrize("bad, why", [
    ({"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}, "length"),
    ({"zh": "好", "en": "This English line is way longer than thirty-six characters."}, "length"),
    ({"zh": "**输出**拉满", "en": "Damage maxed."}, "markdown"),
    ({"zh": "- 输出拉满", "en": "Damage maxed."}, "markdown"),
    ({"zh": "[点我](http://x.y)", "en": "Click."}, "markdown"),
    ({"zh": "评分垫底还好意思", "en": "Bottom of the board."}, "score"),
    ({"zh": "输出拉满", "en": "Top score, well done."}, "score"),
    ({"zh": "权重最高的那位", "en": "Heavy hitter."}, "score"),
    ({"zh": "你这傻逼操作", "en": "Bad plays."}, "slur"),
    ({"zh": "打得像个废物", "en": "You absolute fucking clown."}, "profanity"),
    ({"zh": "Great game", "en": "Great game."}, "lang"),
    ({"zh": "打得真好", "en": "打得真好"}, "lang"),
    ({"zh": "", "en": "Empty zh."}, "empty"),
    ({"zh": "打得真好"}, "missing en"),
    ("打得真好", "not an object"),
    ({"zh": 5, "en": "x"}, "type"),
])
def test_bad_line_falls_back_for_that_player_only(ds, usage, bad, why):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    r = good_reply(rep)
    r["p2"] = bad
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial", why
    for i, p in enumerate(ps):
        if i == 1:
            assert rep.comments["zh"][p.key] == before["zh"][p.key] and rep.comments["en"][p.key] == before["en"][p.key]
            assert p.comment == before["zh"][p.key]
        else:
            assert rep.comments["zh"][p.key] == ZH[i]


# ---------------------------------------------------------------- AI 腔：命中 → 这个人退回句子池
@pytest.mark.parametrize("bad", [
    {"zh": "这把展现了强大的输出", "en": "Big damage all game."},
    {"zh": "表现令人印象深刻", "en": "Big damage all game."},
    {"zh": "继续加油，下把更好", "en": "Big damage all game."},
    {"zh": "虽然死得多但是伤害高", "en": "Big damage all game."},
    {"zh": "尽管输了还是很猛", "en": "Big damage all game."},
    {"zh": "手是真的热", "en": "Showcased great mechanics."},
    {"zh": "手是真的热", "en": "Truly MVP worthy."},
    {"zh": "手是真的热", "en": "Solid  game, keep it up!"},
    {"zh": "手是真的热", "en": "Rough game, but hey."},
])
def test_ai_ese_line_falls_back_for_that_player(ds, usage, bad):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    r = good_reply(rep)
    r["p2"] = bad
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key] and rep.comments["en"][ps[1].key] == before["en"][ps[1].key]
    assert rep.comments["zh"][ps[0].key] == ZH[0]


def test_ai_ese_list_is_shared_and_every_entry_rejected():
    assert AC.AI is AV and not hasattr(AC, "AI_ESE_ZH")                            # 只有一份：ai_voice 里
    for w in AV.AI_ESE_ZH:
        with pytest.raises(AC._Bad, match="ai_ese"):
            AC.check("这把" + w + "了啊", "zh", 40)
        assert AV.ai_ese("这局" + w)
    for w in AV.AI_ESE_EN:
        with pytest.raises(AC._Bad, match="ai_ese"):
            AC.check(("Wow " + w + " here")[:60], "en", 60)
    # 普通玩家说法不误伤
    for ok in ("手是真的热", "对面看见你就像看见钱。", "Player not found.", "Overcommitted? No.", "Trulyx"):
        assert AV.ai_ese(ok) == "", ok
    assert len(AV.AI_ESE_ZH) >= 40 and len(AV.AI_ESE_EN) >= 30


def _pool_file(name):
    with open(os.path.join(ROOT, "seamstress", name), encoding="utf-8") as f:
        return json.load(f)


# 池子里反着用的两句（自嘲 / 反讽），模型写这两个词基本是正经套话，所以 AI 输出照样拦
# 辛苦了 / 加油 / 建议 / 拿到手软（评审要求加进黑名单）：池子里这几句是反着用的
POOL_IRONIC = {"any-top-lost-but-best-08", "sr-bot-feed-02", "arena-bot-arena-passenger-06", "arena-bot-arena-passenger-08",
               "rt-arena-passenger-07", "tr-all-bad-08", "tr-stomped-10", "tr-all-feed-04"}


def test_ai_ese_pool_lines_are_clean():
    """句子池本身（George 认可的语气）不该被当成 AI 腔：黑名单不能误伤池子里的句子（反讽的两句除外）。"""
    hits = set()
    for f in ("commentary_pool.json", "team_roast.json", "roast_titles.json"):
        for ln in _pool_file(f):
            if AV.ai_ese(ln["zh"]) or AV.ai_ese(ln["en"]):
                hits.add(ln["id"])
    assert hits <= POOL_IRONIC, hits - POOL_IRONIC


def test_missing_player_and_duplicates_fall_back(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    r = good_reply(rep)
    del r["p1"]
    r["p3"] = dict(r["p2"])                                                        # 和 p2 一模一样
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[0].key] == before["zh"][ps[0].key]
    assert rep.comments["zh"][ps[1].key] == ZH[1]
    assert rep.comments["zh"][ps[2].key] == before["zh"][ps[2].key]


def test_all_lines_bad_is_wholesale_fallback(ds, usage):
    rep = rift(3)
    before = pool_of(rep)
    ds.reply = {k: {"zh": "评分", "en": "score"} for k in good_reply(rep)}
    assert AC.apply(rep, gen(), usage) == "fallback:bad_output"
    assert pool_of(rep) == before and rep.comments["by"] != "ai"


def test_leading_name_is_scrubbed(ds, usage):
    rep = rift(3)
    p = C.eligible(rep)[0]
    nm = str(p.name).split("#")[0]
    r = good_reply(rep)
    r["p1"] = {"zh": f"{nm}：输出拉满", "en": f"{nm}: damage maxed."}
    ds.reply = r
    AC.apply(rep, gen(), usage)
    assert rep.comments["zh"][p.key] == "输出拉满"


# ================================================================ 每日上限（和 AI 语音共用一个）
def test_cap_reached_uses_pool_without_calling(ds, usage):
    rep = rift(3)
    before = pool_of(rep)
    assert usage.try_reserve("game", 2) and usage.try_reserve("report", 2)          # 语音一局 + 短评一局 = 2
    ds.reply = good_reply(rep)
    assert AC.apply(rep, gen(ai_daily_cap=2), usage) == "cap"
    assert ds.calls == [] and pool_of(rep) == before and rep.comments["ai"]["code"] == "cap"


def test_reports_count_against_the_voice_cap(ds, usage):
    rep = rift(3)
    ds.reply = good_reply(rep)
    assert AC.apply(rep, gen(ai_daily_cap=1), usage) == "ok"
    assert not usage.allowed("game", 1) and not usage.allowed("report", 1)
    assert usage.allowed("game", 0)                                                # 0 = 不限
    assert AV.Usage.used(usage.day()) == 1


def test_cap_zero_is_unlimited(ds, usage):
    for seed in (3, 4, 5):
        rep = rift(seed)
        ds.reply = good_reply(rep)
        assert AC.apply(rep, gen(ai_daily_cap=0), usage) == "ok"
    assert usage.day()["reports"] == 3


def test_old_usage_file_without_reports_field(tmp_path):
    path = tmp_path / "ai_usage.json"
    path.write_text(json.dumps({"days": {"2026-12-18": {"games": 3, "preview": 1}}}), encoding="utf-8")
    u = AV.Usage(str(path), today=Day())
    assert u.day()["reports"] == 0 and u.allowed("report", 4) and not u.allowed("report", 3)
    key = u.try_reserve("report", 4)
    assert key and u.day()["reports"] == 1
    u.release("report", key)
    assert u.day() == {"games": 3, "preview": 1, "tok_in": 0, "tok_out": 0, "chars": 0, "reports": 0}


# ================================================================ 提示词：不带评分口径
def test_prompt_has_no_scale(ds, usage):
    rep = loss_with_team()
    ds.reply = good_reply(rep, team=True)
    AC.apply(rep, gen(), usage)
    user, system = ds.user(), ds.system()
    assert not VS.has_score_words(user)
    for p in rep.players:
        for x in (str(score8.disp(p.total)), f"{float(p.total or 0):.1f}", f"{float(p.total or 0):.2f}"):
            assert x not in user
        for v in (p.six or {}).values():
            assert f"：{v}" not in user and f": {v}" not in user
    for w in ("权重", "基线", "baseline", "weight", "lobby", "平均"):
        assert w not in user
    assert not VS.has_score_words(system)                                         # 连"不提评分"这种禁令也不写
    assert DS_KEY not in user + system
    ps = C.eligible(rep)
    for i, p in enumerate(ps, 1):                                                  # 名字、英雄、队内先后、KDA、语气都在
        assert f"p{i} · 队内第 {i}" in user and f"{p.kills}/{p.deaths}/{p.assists}" in user
    assert "结果：输了" in user and "模式：召唤师峡谷" in user


# ---------------------------------------------------------------- 提示词：人设、语气参考、AI 腔黑名单
def _pool_lines():
    out = set()
    for f in ("commentary_pool.json", "team_roast.json"):
        for ln in _pool_file(f):
            out.add((ln["zh"], ln["en"]))
    return out


def test_style_examples_come_from_the_pool_and_fit_every_mode():
    pool = _pool_lines()
    tones = {t for t, *_ in AV.STYLE}
    assert {"praise", "tease", "roast", "team"} <= tones and 12 <= len(AV.STYLE) <= 24
    for tone, mode, zh, en in AV.STYLE:
        assert (zh, en) in pool, zh                                                # 原样取自句子池
        assert not AV.ai_ese(zh + " " + en) and not VS.has_score_words(zh + en)
        for prof in (("sr", "aram", "arena") if mode == "any" else (mode,)):
            assert VS.mode_ok({"zh": zh, "en": en, "mode": "any"}, prof), (zh, prof)


@pytest.mark.parametrize("make,prof", [(lambda: rift(3), "sr"), (lambda: other(2, "ARAM"), "aram"), (lambda: arena3(), "arena")])
def test_prompt_persona_examples_and_ban_list(make, prof):
    rep = make()
    rows = AC.facts(rep, C.eligible(rep))
    system, user = AC.prompt(rep, rows, False)
    for w in ("损友", "虎扑", "B 站", "抗压背锅吧", "LPL"):                          # 人设具体
        assert w in system
    for w in ("夸", "轻损", "毒舌", "先夸后损", "不鼓励", "虽然……但是", "「这把」起句", "连着两句都用问号",
              "句尾单独补一个评价词", "至少三种", "最多一句用问号", "不硬夸"):        # 分档 + 不三明治、不说教 + 句式禁令
        assert w in system, w
    for w in ("白给", "下饭", "送温暖", "带飞", "躺赢", "梦游", "挂机", "稳如老狗", "抗压"):   # 黑话
        assert w in system, w
    shown_c = AV.contrast(rep.game_id)                                             # 坏句 / 好句对照：这一局那一组
    assert shown_c in system and shown_c.count("✗") >= 5 and shown_c.count("✓") >= 4
    assert "{" not in AV.CONTRAST_ALL and "}" not in AV.CONTRAST_ALL
    for w in ("辛苦了", "加油", "建议"):
        assert w in AV.AI_ESE_ZH[:AV.BAN_SHOWN["zh"]]
    assert AV.BAN_SHOWN == {"zh": 12, "en": 10}
    for w in AV.AI_ESE_ZH[:AV.BAN_SHOWN["zh"]] + AV.AI_ESE_EN[:AV.BAN_SHOWN["en"]]:
        assert w in system, w
    shown = AV.style_examples(prof, "zh", per=AV.STYLE_SHOWN)
    assert 7 <= len(shown) <= 9 and len(AV.style_examples(prof, "zh")) >= 12
    if prof != "sr":                                                               # 这个模式专用的那句优先给
        assert any(m == prof and zh in system for _t, m, zh, _en in AV.STYLE)
    for _t, zh, en in shown:
        assert f"{zh} / {en}" in system
    for tone, mode, zh, _en in AV.STYLE:                                           # 别的模式的例句不给
        if mode not in ("any", prof):
            assert zh not in system
    assert "全队：" not in system                                                 # 没有全队一句时不给全队例句
    assert not VS.has_score_words(system + user)
    for _t, zh, en in shown:
        assert VS.mode_ok({"zh": zh, "en": en, "mode": "any"}, prof)
    assert len(system) < 3400                                                      # 提示词别无限长


def test_prompt_team_examples_only_with_team_line(ds, usage):
    rep = loss_with_team()
    system, _ = AC.prompt(rep, AC.facts(rep, C.eligible(rep)), True)
    assert "全队：比烂大赛，全员进决赛。" in system and "\"team\"" in system


def test_mode_rules_in_prompt():
    for make, prof in ((lambda: other(2, "ARAM"), "aram"), (lambda: arena3(), "arena")):
        rep = make()
        system, _ = AC.prompt(rep, AC.facts(rep, C.eligible(rep)), False)
        for w in ("对线", "打野", "补刀", "峡谷", "jungle", "Rift"):                    # 点名不许的峡谷词
            assert w in system
        assert ("几个人" in system and "duo" in system) == (prof == "arena")         # 斗魂人数不写死
        assert "大乱斗" in system if prof == "aram" else "斗魂竞技场" in system
    rep = rift(3)
    system, _ = AC.prompt(rep, AC.facts(rep, C.eligible(rep)), False)
    assert "大乱斗" not in system and "斗魂" not in system and "几个人" not in system


def test_arena_squad_placed_well_gets_no_roast():
    """斗魂小队名次在前一半：排最后的也只轻损（和毒舌称号同一个 VS.poor）；垫底的小队才有毒舌。"""
    from seamstress import roast

    def placed(n):
        rep = arena3()
        me = C.eligible(rep)[0]
        for p in rep.players:
            p.me = p is me
            if p.sub == me.sub:
                p.place = n
        C.assign(rep)
        roast.assign_titles(rep)
        return rep, me
    rep, _me = placed(1)
    tones = [r["tone"] for r in AC.facts(rep, C.eligible(rep))]
    assert "roast" not in tones and tones[0] == "praise"
    rep, _me = placed(6)
    for p in C.eligible(rep):
        assert (AC._tone(rep, p) == "roast") == VS.poor(rep, p)


def test_tone_follows_bands(ds, usage):
    rep = rift(3)
    rows = AC.facts(rep, C.eligible(rep))
    meta = rep.comments["meta"]
    for r in rows:
        if meta[r["key"]]["band"] == "top":
            assert r["tone"] == "praise"
        else:
            assert r["tone"] in ("tease", "roast")
    if len(rows) == 5:
        assert [r["tone"] for r in rows[:3]] == ["praise"] * 3


# ================================================================ 模式规矩
def test_aram_rules_and_rift_words_rejected(ds, usage):
    rep = other(2, "ARAM")
    ps = C.eligible(rep)
    before = pool_of(rep)
    r = good_reply(rep)
    r["p1"] = {"zh": "对线把人打穿了", "en": "Won lane hard."}
    r["p2"] = {"zh": "输出拉满", "en": "Great vision control."}
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    assert "大乱斗" in ds.system() and "对线" in ds.system() and "模式：大乱斗" in ds.user()
    assert rep.comments["zh"][ps[0].key] == before["zh"][ps[0].key]
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]
    assert rep.comments["zh"][ps[2].key] == ZH[2]


def test_rift_words_fine_on_rift(ds, usage):
    rep = rift(3)
    r = good_reply(rep)
    r["p1"] = {"zh": "对线把人打穿了", "en": "Won lane hard."}
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "ok"
    assert "大乱斗" not in ds.system() and "竞技场" not in ds.system()


def test_arena_three_person_squad_from_data(ds, usage):
    rep = arena3()
    ps = C.eligible(rep)
    assert len(ps) == 3 and C._profile(rep) == "arena"
    before = pool_of(rep)
    r = good_reply(rep)
    r["p2"] = {"zh": "我们三人里最稳的", "en": "Steadiest of the three."}            # 写死人数：不要
    r["p3"] = {"zh": "补刀全靠运气", "en": "CS by pure luck."}                        # 峡谷词：不要
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    user = ds.user()
    assert "我们这一队 3 人" in user and "模式：斗魂竞技场" in user and "p4" not in user
    assert "斗魂竞技场" in ds.system() and "几个人" in ds.system()
    assert rep.comments["zh"][ps[0].key] == ZH[0]
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]
    assert rep.comments["zh"][ps[2].key] == before["zh"][ps[2].key]


def test_arena_two_person_squad_also_works(ds, usage):
    rep = other(1, "CHERRY")
    ps = C.eligible(rep)
    ds.reply = good_reply(rep)
    assert AC.apply(rep, gen(), usage) == "ok"
    assert f"我们这一队 {len(ps)} 人" in ds.user()


# ================================================================ 语音读同一句
def test_voice_script_reads_ai_comment(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    ds.reply = good_reply(rep)
    AC.apply(rep, gen(), usage)
    for i, p in enumerate(ps):
        assert VS._comment(rep, p, "zh") == ZH[i] and VS._comment(rep, p, "en") == EN[i]
    sc = VS.build(rep, "zh")
    lines = [t for k, t in sc["parts"] if k.endswith("_line")]
    assert lines and all(any(t.startswith(z) for z in ZH) for t in lines)
    facts = AV.facts(rep, "zh")                                                    # AI 语音的提示词也读同一句
    assert {f["line"] for f in facts if f["line"]} <= set(ZH)


def test_history_forgets_replaced_pool_lines(ds, usage, tmp_path):
    path = str(tmp_path / "commentary_history.json")
    rep = rift(7)
    rep.game_id = 777
    C.set_history(path)
    C.assign(rep)
    ps = C.eligible(rep)
    assert all(C.recent_ids(778, p.key) for p in ps)                                # 池里的句子记上了
    r = good_reply(rep)
    r["p1"] = {"zh": "评分第一", "en": "Top score."}                                  # 这个人还用池里那句：照记
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    assert C.recent_ids(778, ps[0].key)
    assert all(not C.recent_ids(778, p.key) for p in ps[1:])
    with open(path, encoding="utf-8") as f:
        assert ps[0].key in json.load(f)


def test_key_never_logged(ds, usage, caplog):
    rep = rift(3)
    ds.status = 401
    with caplog.at_level(logging.DEBUG):
        AC.apply(rep, gen(), usage)
    assert DS_KEY not in caplog.text and AV.mask(DS_KEY) in caplog.text


# ================================================================ PostGame 接线
def test_postgame_handle_runs_ai_before_recording(monkeypatch):
    src = open(os.path.join(ROOT, "seamstress", "postgame.py"), encoding="utf-8").read()
    i_titles = src.index("        assign_titles(rep)\n        try:                                   # 2.2.x：AI")
    i_ai = src.index("ai_comments.apply(rep, self.cfg.general)")
    i_rec = src.index("self.hof.record(rep)", i_ai)
    i_send = src.index("self._auto_send(rep)", i_ai)
    i_voice = src.index("self.voice.after_game(rep)", i_ai)
    assert i_titles < i_ai < i_rec < i_send < i_voice


def test_cloudbot_untouched():
    src = open(os.path.join(ROOT, "cloudbot", "adapter.py"), encoding="utf-8").read()
    assert "ai_comments" not in src and 'commentary.set_provider("template")' in src


# ================================================================ 评审修复轮：句式、整批、参数
def test_request_uses_json_mode_and_temperature(ds, usage):
    rep = rift(3)
    ds.reply = good_reply(rep)
    assert AC.apply(rep, gen(), usage) == "ok"
    body = ds.calls[-1]["body"]
    assert body["response_format"] == {"type": "json_object"} and body["temperature"] == AC.TEMPERATURE == 1.3
    assert "JSON" in body["messages"][0]["content"]                                 # JSON 模式要求提示词里有这个词


@pytest.mark.parametrize("raw", ['好的，下面是短评：\n{body}\n希望喜欢', '```json\n{body}\n```', '{body}'])
def test_parse_is_tolerant(ds, usage, raw):
    rep = rift(3)
    ds.reply = raw.replace("{body}", json.dumps(good_reply(rep), ensure_ascii=False))
    assert AC.apply(rep, gen(), usage) == "ok"


@pytest.mark.parametrize("raw", ["", "   ", "not json at all", "{broken"])
def test_empty_or_broken_json_mode_reply_keeps_pool(ds, usage, raw):
    rep = rift(3)
    before = pool_of(rep)
    ds.reply = raw
    assert AC.apply(rep, gen(), usage) == "fallback:comments_bad_json" and pool_of(rep) == before


@pytest.mark.parametrize("zh,en,tone,why", [
    ("狐狸打得挺好，就是队友更凶", "Team was just meaner.", "praise", "sandwich"),
    ("伤害打了，可惜没人跟", "Big damage, nobody followed.", "praise", "sandwich"),
    ("八次白给，不过人还在", "Eight deaths. Still here.", "roast", "sandwich"),
    ("十个助攻就死一次", "3/1/10 Leona. Spotless.", "praise", "tag_word"),
    ("小法师偷了几个头", "Tiny wizard, tiny damage. Cute.", "tease", "tag_word"),
    ("零杀零死", "Lux split-pushing. Bold call.", "roast", "tag_word"),
    ("一直在送", "Died a lot, but the damage was real.", "roast", "sandwich"),
])
def test_shape_rules(zh, en, tone, why):
    with pytest.raises(AC._Bad, match=why):
        AC.pair({"zh": zh, "en": en}, AC.LEN, "sr", tone=tone)


def test_tease_may_turn_softly():
    assert AC.pair({"zh": "车坐得稳，就是没碰方向盘", "en": "Comfy seat, never drove though."}, AC.LEN, "sr", tone="tease")
    for zh, en in (("狐狸打得挺好，就是队友更凶", "Team was just meaner."), ("打野", "Fine game, but the team was meaner.")):
        with pytest.raises(AC._Bad, match="sandwich"):                                  # 先夸后损：轻损也不行
            AC.pair({"zh": zh, "en": en}, AC.LEN, "sr", tone="tease")


def test_sandwich_falls_back_for_that_player(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    rows = AC.facts(rep, ps)
    i = next(n for n, r in enumerate(rows) if r["tone"] == "praise")
    r = good_reply(rep)
    r[f"p{i + 1}"] = {"zh": "打得挺好，就是队友更凶", "en": "Fine game. Team was meaner."}
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[i].key] == before["zh"][ps[i].key]


# 都不搬写法对照里的好句（ai_voice.copied 连半句都查）
# 没有数字：数字要和这局的数据对得上（ai_numbers），固定的句子写不了数
VARIED = [("对面砍了一整局，没砍动", "They kept swinging. Nothing broke."), ("辅助的头比C还多，谁在打C", "Support out-killed the carry."),
          ("睡得挺香，全程没醒", "Slept through the whole thing."), ("倒地倒到对面心疼，在给对面加血吧", "Kept dying. Healing them?"),
          ("单机模式开得挺久", "Single-player mode, apparently.")]


def _reply(rep, lines):
    return {f"p{i + 1}": {"zh": zh, "en": en} for i, (zh, en) in enumerate(lines[:len(C.eligible(rep))])}


def test_batch_varied_lines_all_pass(ds, usage):
    rep = rift(3)
    ds.reply = _reply(rep, VARIED)
    assert AC.apply(rep, gen(), usage) == "ok"


def test_batch_second_question_falls_back(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    lines = list(VARIED)
    lines[1] = ("辅助的头比C还多，谁才是C？", "More kills than the carry. Who's C?")
    ds.reply = _reply(rep, lines)                                                  # p2 和 p4 都是问句（「吧」结尾也算）
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[1].key] == lines[1][0]
    assert rep.comments["zh"][ps[3].key] == before["zh"][ps[3].key]


def test_batch_zhe_ba_opener_only_once(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    lines = [("这把唯一在打游戏的是他", "Only one playing the game."), ("对面砍了一整局，没砍动", "They kept swinging. Nothing broke."),
             ("这局睡得挺香，全程没醒", "Slept through the whole thing."), ("单机模式开得挺久", "Single-player mode."),
             ("零个头，八次灰屏", "Grey screen all game.")]
    ds.reply = _reply(rep, lines)
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[0].key] == lines[0][0]
    assert rep.comments["zh"][ps[2].key] == before["zh"][ps[2].key]


def test_batch_same_start_more_than_half_falls_back(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    lines = [("石头人敲不动，铁打的", "Rock never cracked."), ("石头人哪都有助攻", "Assists everywhere on the rock."),
             ("石头人哪都有", "Rock was everywhere."), ("单机模式开得挺久", "Single-player mode."), ("零个头，八次灰屏", "Grey screen all game.")]
    ds.reply = _reply(rep, lines)
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[0].key] == lines[0][0]
    for i in (1, 2):
        assert rep.comments["zh"][ps[i].key] == before["zh"][ps[i].key]
    assert rep.comments["zh"][ps[3].key] == lines[3][0]
    # 两句一样开头（没过半）不算
    assert AC.batch({"a": {"zh": "石头人零死", "en": "A"}, "b": {"zh": "石头人能扛", "en": "B"},
                     "c": {"zh": "单机版", "en": "C"}, "d": {"zh": "灰屏", "en": "D"}, "e": {"zh": "躺平", "en": "E"}}, 5) == {}


def test_batch_english_same_first_word():
    got = {k: {"zh": zh, "en": "Zero " + en} for k, zh, en in
           (("a", "甲", "kills."), ("b", "乙", "assists."), ("c", "丙", "deaths."))}
    assert AC.batch(got, 3) == {"b": "batch_same_start", "c": "batch_same_start"}


def test_no_forced_praise_for_ugly_stats_in_a_loss():
    rep = rift(3, win=False)
    rep.win = False
    for p in C.eligible(rep):
        meta = rep.comments["meta"][p.key]
        if meta.get("band") != "bottom":
            p.kills, p.deaths, p.assists = 0, 8, 9
            assert AV.ugly(p) and AV.tone_of(rep, p) == "tease"
            p.kills, p.deaths, p.assists = 7, 9, 7                                   # 拿命换头：不算难看，照夸
            assert not AV.ugly(p) and AV.tone_of(rep, p) == "praise"
            p.kills, p.deaths, p.assists = 0, 3, 2
            assert AV.tone_of(rep, p) == "tease"
            p.kills, p.deaths, p.assists = 2, 7, 8                                   # 死了一堆、头没几个
            assert AV.tone_of(rep, p) == "tease"
            p.kills, p.deaths, p.assists = 3, 6, 5
            assert AV.tone_of(rep, p) == "praise"
            rep.win = True                                                           # 赢了：排在前面照夸
            assert AV.tone_of(rep, p) == "praise"
            return
    pytest.skip("no top-band player")


def test_new_ban_words_rejected():
    for w in ("辛苦了", "加油", "建议", "表现不错", "表现亮眼", "拿到手软", "不容小觑", "全力以赴", "不得不说"):
        with pytest.raises(AC._Bad, match="ai_ese"):
            AC.check("今天" + w, "zh", 40)
    for w in ("amazing", "incredible", "fantastic", "phenomenal", "masterclass", "props to", "shoutout"):
        with pytest.raises(AC._Bad, match="ai_ese"):
            AC.check("What " + w + " here", "en", 60)
    assert AV.ai_ese("队友尽力了，你尽兴了。") == ""                                   # 池子里的句子不误伤


@pytest.mark.parametrize("zh,en", [("瞎子零杀零死，躺得挺平", "Lee Sin took a nap."), ("零杀零死", "Zero kills. Mostly grey screen."),
                                   ("锅太多，一人领一口", "Blame buffet. Everyone ate."),
                                   ("锤哥十个头，C位在旁边看戏", "Ten kills on Thresh."),              # 只换了主语（评审 sr_win p2）
                                   ("破败王就死一次，对面敲了一整局", "Died once."),                 # 半句搬
                                   ("人头全让了，十二个助攻", "Twelve assists."),                   # 换了数也算
                                   ("劫零助攻", "Zero assists. They swung all game.")])            # 英文半句搬
def test_copying_the_contrast_examples_is_rejected(zh, en):
    with pytest.raises(AC._Bad, match="copied"):
        AC.pair({"zh": zh, "en": en}, AC.TEAM_LEN if "锅" in zh else AC.LEN, "sr", tone="tease")


def test_copied_checks_both_sets_whatever_this_game_got():
    """不管这局发的是哪组，两组的好句都查（下一局换组了，上一组的词照样不许搬）。"""
    sets = {AV.contrast(f"g{i}") for i in range(20)}
    assert len(sets) == 2                                                          # 真的在轮换
    for m in AV._GOOD_RE.finditer(AV.CONTRAST_ALL):
        assert AV.copied(m.group(1), "") or AV.copied("", m.group(2)), m.group(0)


@pytest.mark.parametrize("zh,en", [("女警五次白给，体验卡到期了", "Five deaths. Free trial's over."),
                                   ("娜美奶了八次对面，送温暖专业户", "Eight deaths. Heals for the enemy."),
                                   ("八次白给", "Eight deaths."), ("零杀零死，石头人躺赢", "Zero kills, zero deaths, free win."),
                                   ("劫零助攻，桥上单机", "Single-player mode."), ("躺平的一局", "Comfy seat."),
                                   ("锅太多了", "Grey screen all game.")])
def test_copied_spares_normal_slang(zh, en):
    """黑话、数据本身谁都会说：用一次不算照搬（白给、送温暖、单机、零杀零死、"single-player mode"、"comfy seat"）。"""
    assert not AV.copied(zh, en)


def test_copied_never_hits_the_pool():
    hits = [ln["id"] for f in ("commentary_pool.json", "team_roast.json", "roast_titles.json") for ln in _pool_file(f)
            if AV.copied(ln["zh"], ln["en"])]
    assert hits == []


def test_contrast_examples_carry_no_kda_numbers():
    """对照左边的数据只写说法，不写 10/2/4 这种具体数据（数据刚好对上时模型会整句照搬）。"""
    import re as _re
    assert not _re.search(r"\d+/\d+/\d+", AV.CONTRAST_ALL)
    for seed in ("a", "b", "c", 1, 2, None):
        assert AV.contrast(seed) == AV.contrast(seed)                              # 同一局固定


def test_same_slang_in_more_than_two_lines_falls_back():
    good = {"a": {"zh": "女警五次白给。", "en": "Five deaths."}, "b": {"zh": "球女九次白给。", "en": "Nine deaths."},
            "c": {"zh": "日女上去就白给。", "en": "Went in, fell over."}, "d": {"zh": "瞎子送温暖。", "en": "Free gold."},
            "e": {"zh": "锤哥带飞。", "en": "Thresh carried."}}
    assert AC.batch(good, 5) == {"c": "batch_slang"}
    en3 = {"a": {"zh": "一号。", "en": "Mostly grey screen."}, "b": {"zh": "二号。", "en": "Grey screens all game."},
           "c": {"zh": "三号。", "en": "Gray screen gang."}}
    assert AC.batch(en3, 3) == {"c": "batch_slang"}
    two = {"a": {"zh": "女警白给。", "en": "x"}, "b": {"zh": "球女白给。", "en": "y"}, "c": {"zh": "瞎子送温暖。", "en": "z"}}
    assert AC.batch(two, 3) == {}                                                  # 两句以内照用


# ================================================================ 数字核对（ai_numbers）
def test_wrong_numbers_fall_back_and_right_numbers_pass(ds, usage):
    rep = rift(3)
    ps = C.eligible(rep)
    before = pool_of(rep)
    lines = list(VARIED)
    p0 = ps[0]
    lines[0] = (f"{p0.deaths + 3}次倒地，对面都记住你了", f"{p0.deaths + 3} deaths. They know you now.")   # 死亡数写错
    lines[2] = (f"拿了{ps[2].kills}个头，睡醒了", f"{ps[2].kills} kills. Woke up.")                      # 写对了
    ds.reply = _reply(rep, lines)
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][p0.key] == before["zh"][p0.key]
    assert rep.comments["zh"][ps[2].key] == lines[2][0]


def test_numbers_in_player_names_are_not_counted():
    from seamstress import ai_numbers as N
    me = N.player(["Uzi777", "卡莎"], 4, 2, 6)
    assert N.check("Uzi777 四个头，稳", "zh", [], own=me) == []
    assert N.check("Uzi777 五个头，稳", "zh", [], own=me)


def test_team_line_with_a_wrong_number_falls_back(ds, usage):
    """全队那一句也核对数字（变异 M7：去掉全队那一句的核对，这里要红）。"""
    rep = loss_with_team()
    reply = good_reply(rep, team=True)
    reply["team"] = {"zh": "死了九十九次，散了吧", "en": "Ninety-nine deaths. Go home."}
    ds.reply = reply
    AC.apply(rep, gen(), usage)
    assert rep.team_comment["zh"] == "全队一起摆烂"
    reply["team"] = {"zh": "全队集体梦游了", "en": "Whole team sleepwalked."}
    ds.reply = reply
    rep = loss_with_team()
    AC.apply(rep, gen(), usage)
    assert rep.team_comment["zh"] == "全队集体梦游了"


def test_comment_may_quote_a_teammates_number(ds, usage):
    """一句短评点到别的队友，数字按那个队友核对（「墨菲特五个头都是你喂的」）。"""
    from seamstress import ai_numbers as N
    me, mal = N.player(["锤石"], 1, 5, 14), N.player(["墨菲特"], 5, 2, 3)
    assert N.check("墨菲特五个头都是你喂的", "zh", [me, mal], own=me) == []
    assert N.check("墨菲特六个头都是你喂的", "zh", [me, mal], own=me)
    assert N.check("五个头都是你送的", "zh", [me, mal], own=me) == []      # 「送的」是死亡：本人死了 5 次
    assert N.check("六个头都是你送的", "zh", [me, mal], own=me)


def test_comment_tone_check_masks_player_names():
    """玩家叫 Sb2：短评点他的名字不算脏话；真脏话照拦（变异：ai_comments.check 里不遮名字，这里要红）。"""
    from seamstress import ai_numbers as N
    own = N.player(["Sb2", "Jinx"], 12, 2, 8)
    assert AC.check("Sb2 carried the whole game.", "en", 80, "Sb2", own=own, team=[own])
    with pytest.raises(AC._Bad):
        AC.check("Sb2 played like a dick.", "en", 80, "Sb2", own=own, team=[own])


# ---- 设置页：上一局结果 + 试写一次（AI 短评失败原因看得见）----

def test_why_maps_every_failure_to_a_settings_reason():
    for code, want in [("ok", ""), ("partial", ""), ("off", ""), ("skip", ""), ("no_key", "no_key"), ("cap", "cap"),
                       ("fallback:text_http_401", "bad_key"), ("fallback:text_http_403", "bad_key"),
                       ("fallback:text_http_429", "quota"), ("fallback:text_http_503", "net"), ("fallback:text_net", "net"),
                       ("fallback:comments_error", "net"), ("fallback:comments_timeout", "timeout"),
                       ("fallback:comments_bad_json", "bad_output"), ("fallback:bad_output", "bad_output"),
                       ("fallback:text_http_400", "error"), ("fallback:error", "error")]:
        assert AC.why(code) == want, code


def test_last_reports_the_latest_result(ds, usage):
    assert AC.last(None) == {}
    rep = rift(3)
    assert AC.last(rep) == {}
    ds.status = 401
    AC.apply(rep, gen(), usage)
    a = AC.last(rep)
    assert a["why"] == "bad_key" and a["n"] == 0 and a["of"] == len(C.eligible(rep))
    rep = rift(3)
    ds.status = 200
    ds.reply = good_reply(rep)
    AC.apply(rep, gen(), usage)
    a = AC.last(rep)
    assert a["code"] == "ok" and a["why"] == "" and a["n"] == a["of"] == len(C.eligible(rep))


def test_try_once_writes_a_copy_and_leaves_the_game_alone(ds, usage):
    rep = rift(3)
    before = pool_of(rep)
    ds.reply = good_reply(rep)
    r = AC.test(rep, gen(report_ai_comments=False), usage)                         # 开关没开也能试
    assert r["ok"] and r["code"] == "ok" and r["n"] == r["of"] == len(C.eligible(rep))
    assert r["zh"] in ZH and r["en"] in EN
    assert pool_of(rep) == before and AC.last(rep) == {}                           # 原来那一局一点没动
    assert len(ds.calls) == 1


def test_try_once_failures_are_short_codes(ds, usage):
    assert AC.test(None, gen(), usage)["error"] == "no_game"
    smp = P.sample_report()
    assert AC.test(smp, gen(), usage)["error"] == "no_game"
    rep = rift(3)
    assert AC.test(rep, gen(ai_deepseek_key=""), usage)["error"] == "no_key"
    ds.status = 401
    r = AC.test(rep, gen(), usage)
    assert not r["ok"] and r["error"] == "bad_key" and r["zh"] == ""
    ds.status = 200
    ds.reply = "not json"
    assert AC.test(rep, gen(), usage)["error"] == "bad_output"


def test_settings_api_names_are_wired():
    from seamstress import app as A
    assert set(A.AI_COMMENTS_APIS) == {"ai_comments_last", "ai_comments_test"}

    class PG:
        last = None
    assert A.ai_comments_api(PG(), None, "ai_comments_last", {}) == {"ok": True}
    assert A.ai_comments_api(PG(), None, "ai_comments_test", {"general": gen()})["error"] == "no_game"


def test_try_once_leaves_the_history_file_alone(ds, usage, tmp_path):
    hp = str(tmp_path / "hist.json")
    C.set_history(hp)
    rep = rift(3)
    C.remember(rep, {p.key: "x1" for p in C.eligible(rep)})
    before = open(hp, encoding="utf-8").read() if os.path.exists(hp) else ""
    ds.reply = good_reply(rep)
    assert AC.test(rep, gen(), usage)["ok"]
    after = open(hp, encoding="utf-8").read() if os.path.exists(hp) else ""
    assert after == before
    AC.apply(rep, gen(), usage)                                                     # 真的那一局写了 → 历史会变（上面不是碰巧没变）
    assert (open(hp, encoding="utf-8").read() if os.path.exists(hp) else "") != before


def test_try_once_example_is_never_a_pool_line(ds, usage):
    rep = loss_with_team()
    pool = pool_of(rep)
    bad = {f"p{i + 1}": {"zh": "", "en": ""} for i in range(len(C.eligible(rep)))}
    bad["team"] = {"zh": "全队集体梦游了", "en": "Whole team sleepwalked."}
    ds.reply = bad
    r = AC.test(rep, gen(), usage)
    assert r["ok"] and r["code"] == "partial" and r["n"] == 0
    assert r["zh"] == "全队集体梦游了" and r["zh"] not in pool["zh"].values()


def test_try_once_leaves_the_team_line_history_alone(ds, usage, tmp_path):
    # PM 变异：把 `if old and history` 改回 `if old` 要红——试写时全队那一句的「最近用过」不变
    from seamstress import roast
    hp = str(tmp_path / "hist.json")
    C.set_history(hp)
    rep = loss_with_team()
    assert rep.team_comment.get("id")
    C.remember(rep, {roast.HIST_TEAM: rep.team_comment["id"]})
    before = open(hp, encoding="utf-8").read()
    ds.reply = good_reply(rep, team=True)
    r = AC.test(rep, gen(), usage)
    assert r["ok"] and r["code"] == "ok"
    assert open(hp, encoding="utf-8").read() == before
    AC.apply(rep, gen(), usage)                                                     # 对照：真的那一局写了全队句 → 历史会变
    assert open(hp, encoding="utf-8").read() != before


def test_try_once_reports_this_run_not_the_games_old_result(ds, usage):
    rep = rift(3)
    ds.status = 401
    AC.apply(rep, gen(), usage)                                                     # 真的那一局：密钥无效
    ds.status = 200
    ds.reply = good_reply(rep)
    r = AC.test(rep, gen(), usage)
    assert r["ok"] and r["code"] == "ok" and r["n"] == r["of"]
    assert AC.last(rep)["why"] == "bad_key"                                         # 原来那一局的结果不被试写改掉


# ---------------------------------------------------------------- 和这局数据矛盾（ai_facts）：这个人 / 全队那一句退回句子池
def test_contradicting_line_falls_back_for_that_player(ds, usage):
    rep = rift(3, win=True)
    rep.win = True
    ps = C.eligible(rep)
    before = pool_of(rep)
    r = good_reply(rep)
    r["p2"] = {"zh": "这局输了不怪你", "en": "Not your fault we lost."}
    ds.reply = r
    assert AC.apply(rep, gen(), usage) == "partial"
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]
    assert rep.comments["zh"][ps[0].key] == ZH[0]


def test_contradicting_team_line_keeps_pool_team_line(ds, usage):
    rep = loss_with_team()
    r = good_reply(rep)
    r["team"] = {"zh": "这把我方都没有英雄", "en": "We had no champions this game."}
    ds.reply = r
    AC.apply(rep, gen(), usage)
    assert rep.team_comment["zh"] == "全队一起摆烂" and rep.team_comment["id"] == "team_x"
    r["team"] = {"zh": "全队集体梦游了", "en": "Whole team sleepwalked."}         # 对照：不矛盾的那句照用
    rep = loss_with_team()
    ds.reply = r
    AC.apply(rep, gen(), usage)
    assert rep.team_comment["zh"] == "全队集体梦游了"


def test_prompt_length_targets_follow_hard_limits():
    """提示词里写的长度从硬上限推出来（约三分之二），上限改了提示词跟着变；英文另给单词数（PM 12-29）。"""
    from seamstress import ai_comments as A
    for lg in ("zh", "en"):
        assert A.PROMPT_LEN[lg] == round(A.LEN[lg] * 2 / 3) < A.LEN[lg]
        assert A.TEAM_PROMPT_LEN[lg] == round(A.TEAM_LEN[lg] * 2 / 3) < A.TEAM_LEN[lg]
    assert A.PROMPT_WORDS_EN * 5 <= A.PROMPT_LEN["en"] + 2


def test_score_words_only_mean_scoring():
    """评分口径的词照拦；「标准主炮」「scoreboard」不是评分意思，放行（第一次真跑误拦）。"""
    from seamstress import voice_script as VS
    for t in ("评分很高", "标准分", "基准线以上", "百分之八十", "great score", "rated 9", "his rating", "kill weight is high",
              "weights for KDA", "scored 82", "thirty points of help", "points for that", "nobody scored", "he got 9 points"):
        assert VS.has_score_words(t), t
    for t in ("五杀五死，标准主炮数据", "AWOL on every scoreboard", "the scoreboards are public", "your scorecard says passenger",
              "Jinx, solidly dead weight.", "assists carrying way more weight than his record", "he never pulled his weight",
              "at some point the plane flies itself", "Hung on way past the point it mattered", "a worse scoreline"):
        assert not VS.has_score_words(t), t


def test_overlong_line_is_rejected_not_cut():
    """超长不截（reviewer 12-29：截掉的多半是笑点），整句作废、交给重写。"""
    from seamstress import ai_comments as A
    for t in ("Six kills, fourteen assists. Untouchable and dusty.", "Malphite top board. Can't win without him"):
        with pytest.raises(A._Bad, match="length"):
            A.check(t, "en", 36)


def test_rewrite_asks_once_only_for_bad_players_and_uses_the_fix(ds, usage):
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    first = good_reply(rep)
    first["p2"] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    ds.queue = [first, {"p2": {"zh": "锤石这把真能扛", "en": "Thresh held it."}, "p1": {"zh": "不该改的", "en": "nope"}}]
    assert AC.apply(rep, gen(), usage) == "ok"
    assert len(ds.calls) == 2                                                      # 最多重写一次
    u1, u2 = ds.calls[0]["body"]["messages"][1]["content"], ds.user()
    assert u2.startswith(u1)                                                       # 只在原来的输入后面加原因
    extra = u2[len(u1):]
    assert "p2" in extra and "太长" in extra and "p1" not in extra and "p3" not in extra
    assert "上一版中文 23 个字、英文 9 个字符" in extra
    assert not any(p.name and p.name.split("#")[0] in extra for p in ps)          # 不带新的玩家信息
    assert rep.comments["zh"][ps[1].key] == "锤石这把真能扛"
    assert rep.comments["zh"][ps[0].key] == first["p1"]["zh"]                    # 合格的那几位不被重写结果覆盖
    assert usage.day()["reports"] == 1                                             # 重写不另占当天的局数


def test_rewrite_failure_falls_back_to_pool_for_bad_players(ds, usage):
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    before = pool_of(rep)
    first = good_reply(rep)
    first["p2"] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    ds.queue = [first, "not json at all"]
    assert AC.apply(rep, gen(), usage) == "partial"
    assert len(ds.calls) == 2
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]
    assert rep.comments["zh"][ps[0].key] == first["p1"]["zh"]


def test_rewrite_still_bad_stays_pool_and_no_third_call(ds, usage):
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    before = pool_of(rep)
    first = good_reply(rep)
    first["p2"] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    ds.queue = [first, {"p2": first["p2"]}, {"p2": {"zh": "不该有第三次", "en": "no"}}]
    assert AC.apply(rep, gen(), usage) == "partial"
    assert len(ds.calls) == 2
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]


def test_no_rewrite_when_everything_passes(ds, usage):
    rep = rift(3, win=True)
    ds.reply = good_reply(rep)
    assert AC.apply(rep, gen(), usage) == "ok" and len(ds.calls) == 1


def _first_with_one_bad(rep):
    first = good_reply(rep)
    first["p2"] = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}
    return first


def test_no_rewrite_when_first_call_used_up_the_budget(ds, usage):
    """第一次就快到点了 → 不发第二次，作废的那位用池，合格的照用（PM 12-30：两次共用一个期限）。"""
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    before = pool_of(rep)
    first = _first_with_one_bad(rep)
    ds.queue = [first, {"p2": {"zh": "不该有第二次", "en": "no"}}]
    ds.delays = [0.5]
    assert AC.apply(rep, gen(), usage, timeout=AC.REWRITE_MIN_S + 0.3) == "partial"
    assert len(ds.calls) == 1
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]
    assert rep.comments["zh"][ps[0].key] == first["p1"]["zh"]


def test_rewrite_only_gets_what_is_left_and_total_stays_under_the_limit(ds, usage):
    """重写只拿第一次剩下的时间：重写卡住时，两次加起来也不超过 timeout（加线程收尾的一点余量）。"""
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    before = pool_of(rep)
    first = _first_with_one_bad(rep)
    ds.queue = [first, {"p2": {"zh": "锤石这把真能扛", "en": "Thresh held it."}}]
    ds.delays = [1.0, 10.0]                                                        # 重写那次卡住
    limit = 3.5
    t0 = time.monotonic()
    assert AC.apply(rep, gen(), usage, timeout=limit) == "partial"
    took = time.monotonic() - t0
    assert len(ds.calls) == 2
    assert took < limit + 0.8, took                                                # 原来是 1 + 3.5 + 0.3 ≈ 4.8 秒以上
    assert rep.comments["zh"][ps[0].key] == first["p1"]["zh"]                    # 重写超时：第一版合格的照用
    assert rep.comments["zh"][ps[1].key] == before["zh"][ps[1].key]              # 作废的那位用池
    assert usage.day()["reports"] == 1


def test_default_budget_is_shared_not_doubled():
    """文件头承诺的「战报最多晚 TIMEOUT_S 秒」：重写的门槛比总期限小得多，留得出重写的余地。"""
    assert 0 < AC.REWRITE_MIN_S < AC.TIMEOUT_S / 2


# ---------------------------------------------------------------- 两句备选（PM 12-30 第 2 步）
LONG = {"zh": "这句话写得实在是太长了已经超过了十八个字的上限", "en": "Too long."}


def _rows(n=3):
    return [{"id": f"p{i + 1}", "key": f"k{i + 1}"} for i in range(n)]


def _check_len(row, c):
    if not isinstance(c, dict):
        raise AC._Bad("shape")
    if len(c.get("zh", "")) > AC.LEN["zh"]:
        raise AC._Bad("length")
    return {"zh": c["zh"], "en": c["en"]}


def test_second_candidate_is_used_when_first_fails():
    d = {"p1": [{"zh": ZH[0], "en": EN[0]}, {"zh": ZH[3], "en": EN[3]}],
         "p2": [LONG, {"zh": ZH[1], "en": EN[1]}],
         "p3": {"zh": ZH[2], "en": EN[2]}}                                         # 老格式（单句）也认
    good, bad, meta = AC.choose(d, _rows(), _check_len)
    assert bad == {}
    assert good["k1"]["zh"] == ZH[0]                                               # 第一句合格就用第一句
    assert good["k2"]["zh"] == ZH[1] and good["k3"]["zh"] == ZH[2]
    assert meta == {"alt_used": 1, "alt_same": 0}


def test_reworded_second_candidate_is_not_an_alternative():
    """第二句是第一句换个词 → 不算备选（两句一起超长时也救不了），记 alt_same；原因报第一句的。"""
    reworded = {"zh": "这句话写得实在是太长了已经超出了十八个字的上限", "en": "Way too long."}
    assert AC.similar(LONG, reworded) and not AC.similar({"zh": ZH[0]}, {"zh": ZH[4]})
    good, bad, meta = AC.choose({"p1": [LONG, reworded]}, _rows(1), _check_len)
    assert good == {} and bad == {"p1": "length"} and meta["alt_same"] == 1


def test_all_candidates_fail_reports_the_first_ones_reason():
    def check(row, c):
        raise AC._Bad("length" if c is d["p1"][0] else "sandwich")
    d = {"p1": [{"zh": "甲", "en": "a"}, {"zh": "乙乙乙乙", "en": "b"}]}
    assert AC.choose(d, _rows(1), check)[1] == {"p1": "length"}


def test_batch_reject_swaps_in_the_second_candidate_once():
    """整批查退回（「这把 / 这局」起句第二句）→ 换上这个人的第二句再查一遍；没有第二句的照旧作废。"""
    d = {"p1": [{"zh": "这把打得真漂亮", "en": "Clean game."}],
         "p2": [{"zh": "这局全程在梦游", "en": "Sleepwalked."}, {"zh": "前排扛得稳稳当当", "en": "Held the front."}],
         "p3": {"zh": "这局纯纯观光旅游", "en": "Pure sightseeing."}}
    good, bad, meta = AC.choose(d, _rows(), _check_len)
    assert good["k2"]["zh"] == "前排扛得稳稳当当" and meta["alt_used"] == 1
    assert bad == {"p3": "batch_opener"}


def test_apply_uses_second_candidate_without_a_rewrite(ds, usage):
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    reply = dict(good_reply(rep))
    reply.update({k + "b": {"zh": "换个角度再损一句" + k, "en": "Another angle."} for k in list(reply)})
    reply["p2"], reply["p2b"] = LONG, {"zh": "锤石这把真能扛", "en": "Thresh held it."}
    ds.queue = [reply, {"p2": {"zh": "不该重写", "en": "no"}}]
    assert AC.apply(rep, gen(), usage) == "ok"
    assert len(ds.calls) == 1                                                      # 第二句救回来了，不重写
    assert rep.comments["zh"][ps[1].key] == "锤石这把真能扛"


def test_prompt_asks_for_two_different_candidates():
    rep = rift(3, win=True)
    system, _ = AC.prompt(rep, AC.facts(rep, C.eligible(rep)), False)
    assert "两句备选" in system and "换个词" in system and '"p1b"' in system and "[" not in system.split("只输出")[1]


def test_rewrite_prompt_reports_first_candidate_length():
    _, user = AC.rewrite_prompt("s", "u", {"p2": "length"}, {"p2": [LONG, {"zh": "短", "en": "x"}]})
    assert f"上一版中文 {len(LONG['zh'])} 个字、英文 {len(LONG['en'])} 个字符" in user


def test_max_tokens_covers_two_candidates_at_hard_limits():
    """MAX_TOKENS 够不够（PM 12-30）：5 人 × 两句、每句都顶到硬上限，再加全队一句，按偏多的算法估（汉字 1 个 token、
    英文 3 个字符 1 个 token、JSON 符号各 1 个），也要留两成余量；不够会截断成坏 JSON。"""
    zh, en = "字" * AC.LEN["zh"], "a" * AC.LEN["en"]
    one = {"zh": zh, "en": en}
    reply = {f"p{i}{b}": one for i in range(1, 6) for b in ("", "b")}
    reply["team"] = {"zh": "字" * AC.TEAM_LEN["zh"], "en": "a" * AC.TEAM_LEN["en"]}
    text = json.dumps(reply, ensure_ascii=False)
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    ascii_letters = sum(1 for ch in text if ch.isascii() and ch.isalnum())
    punct = len(text) - cjk - ascii_letters
    est = cjk + ascii_letters / 3 + punct
    assert est < AC.MAX_TOKENS * 0.8, est


def test_flat_second_candidate_key_is_read():
    """平铺格式：p2b 是 p2 的第二句（嵌套数组在温度 1.3 下 12/70 局写坏 JSON，12-30 真跑）。"""
    d = {"p1": {"zh": ZH[0], "en": EN[0]}, "p2": LONG, "p2b": {"zh": ZH[1], "en": EN[1]}}
    good, bad, meta = AC.choose(d, _rows(2), _check_len)
    assert bad == {} and good["k2"]["zh"] == ZH[1] and meta["alt_used"] == 1


def test_broken_json_salvages_readable_entries():
    """整份 JSON 写坏：能读的条目照用，写坏的那位单独作废（交给重写），不再整局退回句子池。"""
    raw = ('{"p1": {"zh": "前排扛得稳稳当当", "en": "Held the front."}, '
           '"p2": {"zh": "控了' + "','en':'Contro'" + '}, '
           '"p3": {"zh": "团战进场时机太准了", "en": "Perfect engage."}, "p4": {"zh": "没写完')
    d = AC.parse(raw)
    assert d["p1"]["zh"] == "前排扛得稳稳当当" and d["p3"]["en"] == "Perfect engage."
    assert "p2" not in d and "p4" not in d and d["_salvaged"] is True
    good, bad, _ = AC.choose(d, _rows(3), _check_len)
    assert set(good) == {"k1", "k3"} and bad == {"p2": "bad_json_part"}
    with pytest.raises(AV.AIError):
        AC.parse('{"p1": "没有一条能读的"')


def test_apply_recovers_from_half_broken_json(ds, usage):
    rep = rift(3, win=True)
    ps = C.eligible(rep)
    g = good_reply(rep)
    raw = json.dumps({k: v for k, v in g.items() if k != "p2"}, ensure_ascii=False)[:-1] + ', "p2": {"zh": "坏'
    ds.queue = [raw, {"p2": {"zh": "锤石这把真能扛", "en": "Thresh held it."}}]
    assert AC.apply(rep, gen(), usage) == "ok"
    assert len(ds.calls) == 2 and rep.comments["zh"][ps[1].key] == "锤石这把真能扛"



def test_shortened_rewording_is_used_when_first_was_too_long():
    """第一句超长，第二句是删短的同一句：照样用（超长是最主要的退回原因）；第一句合格时换词的第二句不当备选。"""
    long_ = {"zh": "前排扛得稳稳当当一整局都没有退过半步啊", "en": "Held the front."}
    short = {"zh": "前排扛得稳稳当当一整局都没有退过", "en": "Held the front."}
    assert AC.similar(long_, short)
    good, bad, meta = AC.choose({"p1": long_, "p1b": short}, _rows(1), _check_len)
    assert good["k1"]["zh"] == short["zh"] and meta == {"alt_used": 1, "alt_same": 1}
    ok_first = {"zh": "前排扛得稳稳当当", "en": "a"}
    good, bad, meta = AC.choose({"p1": ok_first, "p1b": {"zh": "前排扛得稳稳当当的", "en": "b"}}, _rows(1), _check_len)
    assert good["k1"] == ok_first and meta == {"alt_used": 0, "alt_same": 1}


def test_flat_batch_swap_uses_second_candidate():
    d = {"p1": {"zh": "这把打得真漂亮", "en": "Clean game."},
         "p2": {"zh": "这局全程在梦游", "en": "Sleepwalked."}, "p2b": {"zh": "前排扛得稳稳当当", "en": "Held the front."}}
    good, bad, meta = AC.choose(d, _rows(2), _check_len)
    assert bad == {} and good["k2"]["zh"] == "前排扛得稳稳当当" and meta["alt_used"] == 1


def test_swap_is_kept_only_if_more_people_pass():
    """reviewer 12-30 的例子：p2 换上第二句后会把本来合格的 p3 挤掉 → 先换 p2 不划算就不换；p3 不受牵连。"""
    d = {"p1": {"zh": "这把打得真漂亮？", "en": "Clean?"},
         "p2": {"zh": "你这波到底在干嘛？", "en": "What was that?"}, "p2b": {"zh": "这局稳稳的", "en": "Steady."},
         "p3": {"zh": "前排扛得稳", "en": "Held."}}
    good, bad, meta = AC.choose(d, _rows(3), _check_len)
    assert "k3" in good and good["k1"]["zh"] == "这把打得真漂亮？"
    assert len(good) == 2 and bad == {"p2": "batch_question"}
    d["p3"] = {"zh": "这把真的拉了", "en": "Rough."}
    d["p3b"] = {"zh": "前排扛得稳", "en": "Held."}
    good, bad, meta = AC.choose(d, _rows(3), _check_len)
    assert good == {"k1": {"zh": "这把打得真漂亮？", "en": "Clean?"}, "k3": {"zh": "前排扛得稳", "en": "Held."}}   # p2b 也是「这局」起句：换了不划算
    assert bad == {"p2": "batch_question"} and meta["alt_used"] == 1


def test_rewrite_merge_replaces_bad_players_and_drops_their_old_second_line():
    d = {"p1": {"zh": "a"}, "p1b": {"zh": "a2"}, "p2": LONG, "p2b": {"zh": "旧第二句"}, "_salvaged": True}
    out = AC.merge_fix(d, {"p2": {"zh": "新"}, "p2b": {"zh": "不要"}, "p1": {"zh": "不该换"}}, {"p2": "length"})
    assert out == {"p1": {"zh": "a"}, "p1b": {"zh": "a2"}, "p2": {"zh": "新"}}
    _, user = AC.rewrite_prompt("s", "u", {"p2": "length"}, d)
    assert "每位只要一句" in user


def test_missing_entry_after_salvage_is_reported_as_broken_json():
    d = AC.parse('{"p1": {"zh": "前排扛得稳稳当当", "en": "Held."}, "p2": {"zh": "坏')
    _, bad, _ = AC.choose(d, _rows(2), _check_len)
    assert bad == {"p2": "bad_json_part"}
    assert "JSON" in AC.rewrite_prompt("s", "u", bad, d)[1]


def test_rewrite_merge_keeps_broken_json_marker_for_players_still_missing():
    d = {"p1": {"zh": "前排扛得稳", "en": "Held."}, "_salvaged": True}
    out = AC.merge_fix(d, {"p2": {"zh": "团战进场太准", "en": "Engage."}}, {"p2": "bad_json_part", "p3": "bad_json_part"})
    assert out["_salvaged"] is True and out["p2"]["zh"] == "团战进场太准"
    _, bad, _ = AC.choose(out, _rows(3), _check_len)
    assert bad == {"p3": "bad_json_part"}
    assert "_salvaged" not in AC.merge_fix(d, {"p2": {"zh": "团战进场太准", "en": "Engage."}}, {"p2": "bad_json_part"})
