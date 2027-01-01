"""服务器自定义代称（2027-01-01）：校验、句子池代称那一组、每局最多一次、加重档 / 巴德、填好后的长度、云端按服务器、
本机设置、AI 提示词与检查、日志里没有这个词。

硬规矩：仓库里（含测试）不出现任何真实外号。测试里的代称只从 FAKE 这张假名表里取；校验用例里的坏词都是构造出来的形状。"""
from __future__ import annotations

import glob
import json
import logging
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import ai_comments as AC, comment_alias as CA, commentary as C, config as config_mod, postgame as P, presets  # noqa: E402
from tests.test_r212_voice import other, rift  # noqa: E402
from tests import test_ai_comments as TA  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE = ("Xx甲", "Yy乙", "Zz丙")          # 唯一允许出现在测试里的「代称」
LONG = FAKE[0] + FAKE[1] + "Zz"            # 8 个字：最长的合格代称（也只由假名表拼成）
ALIAS_IDS = {o["id"] for o in C.alias_pool()}


@pytest.fixture(autouse=True)
def _always(monkeypatch):
    """默认每局都用（ALIAS_RATE = 1）：测的是「够格的人 / 最多一次 / 哪一档」，不是概率。"""
    monkeypatch.setattr(C, "ALIAS_RATE", 1.0)
    C.set_history(None)
    yield
    C.set_history(None)


def with_alias(rep, term=FAKE[0], heavy=()):
    rep.comment_alias = {"term": term, "heavy": list(heavy)}
    P.assign_titles(rep)
    return rep


def alias_keys(rep, term):
    st = rep.comments
    return [k for k in st["zh"] if CA.mentions(st["zh"][k], term) or CA.mentions(st["en"][k], term)]


def games():
    makers = [("sr", rift), ("aram", lambda s: other(s, "ARAM")), ("arena", lambda s: other(s, "CHERRY")), ("arena3", TA.arena3)]
    return [(prof, s, mk) for prof, mk in makers for s in range(1, 9)]


# ================================================================ 校验
@pytest.mark.parametrize("raw,why", [
    ("", "length"), ("   ", "length"), ("一二三四五六七八九", "length"), (LONG + "x", "length"),
    ("@" + FAKE[0], "chars"), ("<@1234>", "chars"), ("@here", "chars"), ("x.co/a", "chars"), ("www.x", "chars"),
    ("a:b", "chars"), ("**甲**", "chars"), ("`甲`", "chars"), ("甲\n乙", "chars"), ("甲 乙", "chars"), ("甲|乙", "chars"), ("[甲](x)", "chars"),
    ("12345", "digits"), ("__--", "digits"), ("0", "digits"),
    ("傻逼", "blocked"), ("白痴", "blocked"), ("废物", "blocked"), (3, "type"), (None, "type"),
])
def test_term_validation_rejects(raw, why):
    assert CA.term_problem(raw) == why
    assert CA.clean({"term": raw, "heavy": []}) is None


def test_term_validation_accepts_and_cleans_heavy():
    for t in FAKE + (LONG, FAKE[0] + "_-1"):
        assert CA.term_problem(t) == "" and CA.clean({"term": t})["term"] == t
    a = CA.clean({"term": FAKE[1], "heavy": ["Bard", "bard", "Miss Fortune", "<@1>", "x" * 25, "Aurelion Sol", "Ahri"], "by": "h", "at": 1})
    assert a == {"term": FAKE[1], "heavy": ["Bard", "Miss Fortune", "Aurelion Sol"]}      # 去重、丢坏的、最多 3 个；别的字段不带
    assert CA.clean({"on": False, "term": FAKE[0]}) is None and CA.clean(None) is None and CA.clean("x") is None


def test_relay_and_python_validators_agree():
    """中转只查形状（没有敏感词表），两边同一套规则：中转的正则和上限照抄这里的。"""
    js = open(os.path.join(ROOT, "relay", "src", "index.js"), encoding="utf-8").read()
    assert "const ALIAS_TERM_MAX = 8, ALIAS_HEAVY_MAX = 3, ALIAS_HEAVY_LEN = 24" in js
    assert CA._TERM_RE.pattern.replace("\\-", "-") in js.replace("\\-", "-")
    assert (CA.TERM_MAX, CA.HEAVY_MAX, CA.HEAVY_LEN) == (8, 3, 24)


# ================================================================ 句子池：代称那一组
def test_alias_group_lines_use_placeholders_only():
    """代称那一组每句中英都有且只有一个 {代称}、不带任何具体的词；{英雄} 只在加重档；别的句子一句都不许用这两个占位符。"""
    raw = json.load(open(C.pool_path(), encoding="utf-8"))
    group = [o for o in raw if C.is_alias(o)]
    assert len(group) == 22 and {o["id"] for o in group} == ALIAS_IDS
    for o in group:
        assert C.valid_line(o) == "" and o["band"] == "bottom" and "alias" in o["requires"], o["id"]
        for lg in ("zh", "en"):
            assert o[lg].count("{代称}") == 1, o["id"]
            bare = o[lg].replace("{代称}", "").replace("{英雄}", "")
            assert "{" not in bare and not any(f in o[lg] for f in FAKE), o["id"]
            assert not re.search(r"[0-9_@#<>`*|~]", bare), (o["id"], bare)          # 没有 ID 样的东西
            if lg == "zh":
                assert not re.search(r"[A-Za-z]", bare), (o["id"], bare)              # 中文句里没有拉丁字母 = 没写死某个 ID
        assert ("{英雄}" not in o["zh"] + o["en"]) or ("alias:heavy" in o["requires"]), o["id"]
    for o in raw:
        if not C.is_alias(o):
            assert "{代称}" not in o["zh"] + o["en"] and "{英雄}" not in o["zh"] + o["en"], o["id"]
    # 校验器：别的组用了代称占位符 / 代称组缺了 {代称} / 放在前段 / 不是加重档却写了英雄 → 都不合格
    base = dict(group[0])
    assert C.valid_line(dict(base, trigger="feed", requires=[])) == "unknown placeholder"
    assert C.valid_line(dict(base, zh="打得很菜。")) != ""
    assert C.valid_line(dict(base, band="top")) != ""
    assert C.valid_line(dict(base, zh="{英雄}打得很{代称}。")) != ""
    assert C.valid_line(dict(base, requires=["alias", "alias:bard"])) != ""
    assert "死得比兵还密" in next(o["zh"] for o in group if "alias:feed" in o["requires"])
    assert [o["id"] for o in group if "alias:feed" in o["requires"]] == ["any-bottom-alias-l03"]
    assert [o["id"] for o in group if "alias:bard" in o["requires"]] == ["any-bottom-alias-hb01"]


def test_test_fixtures_only_use_the_fake_name_table():
    """测试 / 中转测试里写死的代称（term 字段）只能来自假名表，或者是本来就不合格的形状（校验用例）。"""
    pat = re.compile(r"""(?:["']term["']\s*:\s*|\bterm:\s*)["']([^"'\n]*)["']""")
    for path in glob.glob(os.path.join(ROOT, "tests", "*.py")) + glob.glob(os.path.join(ROOT, "tests", "*.mjs")):
        for m in pat.finditer(open(path, encoding="utf-8").read()):
            t = m.group(1)
            assert t in FAKE or CA.term_problem(t), (os.path.basename(path), t)


def test_no_alias_means_no_alias_lines_ever():
    for prof, s, mk in games():
        rep = mk(s)
        st = rep.comments
        assert not set((st.get("ids") or {}).values()) & ALIAS_IDS and "alias" not in st, (prof, s)
        assert not any("{" in x for x in list(st["zh"].values()) + list(st["en"].values()))
    # 平时的选句看不到这一组
    assert not ALIAS_IDS & {o["id"] for o in C.load_pool()}


def test_with_alias_at_most_one_and_only_bottom_with_a_real_weakness():
    used = 0
    for prof, s, mk in games():
        rep = with_alias(mk(s))
        st = rep.comments
        who = alias_keys(rep, FAKE[0])
        assert len(who) <= 1, (prof, s, who)
        if who:
            used += 1
            k = who[0]
            assert st["alias"] == k and st["ids"][k] in ALIAS_IDS
            c = C.player_context(next(p for p in rep.players if p.key == k), rep)
            assert c["band"] == "bottom" and C.alias_weak(c)
            assert set(c["triggers"]) & (C.ALIAS_WEAK["arena"]["win" if c["win"] else "loss"] if c["profile"] == "arena"
                                         else C.ALIAS_WEAK[c["profile"]])
            for lg in ("zh", "en"):
                assert len(st[lg][k]) <= C.MAX_LEN[lg]
    assert used >= 8


def test_alias_weak_table():
    ctx = lambda **kw: dict(dict(band="bottom", profile="sr", win=False, triggers=[], rated=True), **kw)   # noqa: E731
    assert not C.alias_weak(ctx(triggers=["decent_but_last"]))
    assert not C.alias_weak(ctx(band="top", triggers=["feed"]))
    assert not C.alias_weak(ctx(triggers=["feed"], afk=True))
    for t in ("feed", "no_damage", "lane_lost", "invisible", "afk_like", "useless_tank"):
        assert C.alias_weak(ctx(triggers=[t]))
    assert not C.alias_weak(ctx(triggers=["carried", "no_farm", "absent", "no_vision_obj", "dragged_down"]))
    assert not C.alias_weak(ctx(profile="aram", triggers=["lane_lost"])) and C.alias_weak(ctx(profile="aram", triggers=["invisible"]))
    assert C.alias_weak(ctx(profile="arena", triggers=["arena_early_out"]))
    assert not C.alias_weak(ctx(profile="arena", win=True, triggers=["arena_early_out"]))
    assert C.alias_weak(ctx(profile="arena", win=True, triggers=["arena_passenger"]))
    assert not C.alias_weak(ctx(profile="arena", triggers=["arena_passenger"]))


def test_feed_line_needs_feed():
    for prof, s, mk in games():
        rep = with_alias(mk(s))
        k = rep.comments.get("alias")
        if k and rep.comments["ids"][k] == "any-bottom-alias-l03":
            c = C.player_context(next(p for p in rep.players if p.key == k), rep)
            assert "feed" in c["triggers"]
    p, c = _bottom_player()
    c = dict(c, triggers=[t for t in c["triggers"] if t != "feed"] or ["invisible"], win=False)
    for gid in range(60):
        ln, _got = C.alias_line(p, c, {"term": FAKE[0], "heavy": []}, gid)
        assert ln["id"] != "any-bottom-alias-l03"


def _bottom_player(seed=2):
    rep = rift(seed)
    ps = C.eligible(rep)
    for p in reversed(ps):
        c = C.player_context(p, rep)
        if C.alias_weak(c):
            return p, c
    raise AssertionError("no weak bottom player")


def test_heavy_tier_only_on_a_matching_champion():
    p, c = _bottom_player()
    names = CA.champ_names(p)
    normal = {"term": FAKE[0], "heavy": ["Nobody Champ"]}
    heavy = {"term": FAKE[0], "heavy": [names["en"] or p.champion]}
    for gid in range(40):
        ln, _g = C.alias_line(p, c, normal, gid)
        assert "alias:heavy" not in ln["requires"]
        ln, got = C.alias_line(p, c, heavy, gid)
        assert "alias:heavy" in ln["requires"] and "alias:bard" not in ln["requires"]
        assert names["zh"] in got["zh"] and (names["en"] in got["en"])
    # 大小写 / 空格 / 下划线不算
    assert CA.is_heavy(p, {"heavy": [(names["en"] or p.champion).upper().replace(" ", "_")]})
    assert not CA.is_heavy(p, {"heavy": []}) and not CA.is_heavy(p, None)


def test_bard_line_only_on_bard_with_bard_in_the_heavy_list():
    p, c = _bottom_player()
    bard = {"term": FAKE[0], "heavy": ["Bard"]}
    orig = (p.champion, p.champion_id)
    seen = set()
    try:
        for champ, cid in (("Bard", 432), ("巴德", 432), (orig[0], orig[1])):
            p.champion, p.champion_id = champ, cid
            for gid in range(120):
                ln, _g = C.alias_line(p, c, bard, gid)
                seen.add((cid, ln["id"]))
                if ln["id"] == "any-bottom-alias-hb01":
                    assert cid == 432
        assert (432, "any-bottom-alias-hb01") in seen                  # 巴德 + 加重里有巴德：会出
        p.champion, p.champion_id = "Bard", 432
        other_heavy = {"term": FAKE[0], "heavy": ["Ahri"]}                 # 玩巴德、但加重英雄里没有巴德：不出
        assert all(C.alias_line(p, c, other_heavy, gid)[0]["id"] != "any-bottom-alias-hb01" for gid in range(120))
    finally:
        p.champion, p.champion_id = orig


def test_length_is_checked_on_the_filled_line():
    p, c = _bottom_player()
    orig = (p.champion, p.champion_id)
    try:
        p.champion, p.champion_id = "一二三四五六", 0           # 6 个字的英雄名 + 8 个字的代称：加重档大多放不下
        a = {"term": LONG, "heavy": ["一二三四五六"]}
        got_ids = set()
        for gid in range(200):
            ln, got = C.alias_line(p, c, a, gid)
            if ln is None:
                continue
            got_ids.add(ln["id"])
            assert len(got["zh"]) <= C.MAX_LEN["zh"] and len(got["en"]) <= C.MAX_LEN["en"]
        assert "any-bottom-alias-hl01" not in got_ids                  # 「{代称}玩{英雄}，菜中菜。」= 8 + 1 + 6 + 5 = 20 字：跳过
    finally:
        p.champion, p.champion_id = orig
    # 所有句子在「8 个字的代称 + 3 个字的英雄名」下都放得下（英文按 Bard）
    for ln in C.alias_pool():
        for lg, hero in (("zh", "一二三"), ("en", "Bard")):
            assert len(C.render_alias(ln, c, lg, LONG, {lg: hero})) <= C.MAX_LEN[lg], ln["id"]


def test_rate_is_per_game_and_stable(monkeypatch):
    monkeypatch.setattr(C, "ALIAS_RATE", 0.5)
    hits = []
    for s in range(1, 9):
        a = with_alias(rift(s))
        b = with_alias(rift(s))
        assert a.comments.get("alias") == b.comments.get("alias") and a.comments["zh"] == b.comments["zh"]   # 同一局重算同一句
        hits.append(bool(a.comments.get("alias")))
    monkeypatch.setattr(C, "ALIAS_RATE", 0.0)
    assert not any(with_alias(rift(s)).comments.get("alias") for s in range(1, 9))


# ================================================================ 本机设置
def test_local_setting_is_off_by_default_and_local_only():
    assert config_mod.DEFAULT_GENERAL["comment_alias"] == {"on": False, "term": "", "heavy": []}
    assert "comment_alias" in config_mod.SETTINGS_GENERAL_KEYS
    assert "comment_alias" in presets.EXCLUDE and "comment_alias" not in presets.GENERAL
    cl = config_mod._clean_general
    assert cl("comment_alias", {"on": True, "term": FAKE[0], "heavy": ["Bard", "Ahri", "Lux", "Jinx"]}) == \
        {"on": True, "term": FAKE[0], "heavy": ["Bard", "Ahri", "Lux"]}
    assert cl("comment_alias", {"on": True, "term": "傻逼", "heavy": []}) == {"on": False, "term": "", "heavy": []}
    assert cl("comment_alias", {"on": True, "term": "一二三四五六七八九"})["on"] is False
    assert cl("comment_alias", "junk") == {"on": False, "term": "", "heavy": []}
    assert CA.clean(cl("comment_alias", {"on": False, "term": FAKE[0]})) is None


def test_postgame_handle_reads_the_local_setting(monkeypatch):
    """PostGame.handle 把设置放到 rep.comment_alias 上（关着 = None）。"""
    import inspect
    src = inspect.getsource(P.PostGame.handle)
    assert "rep.comment_alias = comment_alias.clean(self.cfg.general.get(comment_alias.SETTING))" in src
    assert src.index("rep.comment_alias") < src.index("assign_titles(rep)")


def test_settings_page_has_the_control():
    js = open(os.path.join(ROOT, "seamstress", "ui", "flowset.js"), encoding="utf-8").read()
    assert "aliasRow(g, row)" in js and "g.comment_alias = " in js and "term.maxLength = 8" in js
    i18n = open(os.path.join(ROOT, "seamstress", "ui", "i18n.js"), encoding="utf-8").read()
    for k in ("set_alias", "set_alias_d", "set_alias_term", "set_alias_term_d", "set_alias_bad", "set_alias_empty"):
        assert i18n.count(f" {k}: '") == 5, k


# ================================================================ 云端：按服务器
class AliasLinks:
    def __init__(self, settings):
        self.settings = settings

    def peek(self, guild):
        return {}

    def get(self, guild):
        return {}

    def guild_settings(self, guild):
        return dict(self.settings.get(str(guild)) or {})


def test_cloud_alias_only_in_that_guilds_report(monkeypatch):
    from cloudbot import main as M
    from seamstress import discord_bot as D
    import test_cloudbot_main as TM
    G1, G2 = "111122223333444455", "111122223333444466"
    seen = []
    monkeypatch.setattr(D, "post_info", lambda g, data, timeout=20, session=None, players=None: (True, "", {"late": False}))
    real_bundle = D.bundle
    monkeypatch.setattr(D, "bundle", lambda rep, g, *a, **k: seen.append((g.get("comment_alias"), dict(rep.comments["zh"]))) or real_bundle(rep, g, *a, **k))
    links = AliasLinks({G1: {"alias": {"term": FAKE[2], "heavy": [], "by": "x", "at": 1}, "voice": {"on": True}}})
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=links)
    rep = None
    for s in range(1, 9):                                               # 找一局有人够格的
        rep = rift(s)
        rep.comment_scope, rep.channel_only = ("g" + G1, "g" + G2), True
        if C.with_alias(rep, {"term": FAKE[2]}) is not rep:
            break
    assert rep is not None
    before = dict(rep.comments["zh"])
    assert bot._post(rep, "800000000000000002", G1) == M.POSTED
    assert bot._post(rep, "800000000000000003", G2) == M.POSTED
    (a1, zh1), (a2, zh2) = seen[-2:]
    assert a1 == {"term": FAKE[2], "heavy": []} and a2 is None
    assert sum(FAKE[2] in x for x in zh1.values()) == 1                 # 配了代称的服务器：一句
    assert not any(FAKE[2] in x for x in zh2.values()) and zh2 == before  # 别的服务器：原样
    assert rep.comments["zh"] == before and "alias" not in rep.comments  # 原来那一局不动（语音 / 别的服务器读它）


def test_cloud_bad_or_missing_alias_is_ignored(monkeypatch):
    from cloudbot import main as M
    import test_cloudbot_main as TM
    bot = M.CloudBot(TM.cfg(), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=AliasLinks({"1" * 18: {"alias": {"term": "傻逼"}},
                                                                                           "2" * 18: {"alias": {"term": "<@1>"}}}))
    assert bot.guild_alias("1" * 18) is None and bot.guild_alias("2" * 18) is None and bot.guild_alias("3" * 18) is None
    assert bot.cfg.report_settings("9" * 18)["comment_alias"] is None

    class Boom(AliasLinks):
        def guild_settings(self, guild):
            raise OSError("relay down")
    bot.links = Boom({})
    assert bot.guild_alias("1" * 18) is None
    bot.links = TM.FakeLinks({})                                        # 旧接口（没有 guild_settings）
    assert bot.guild_alias("1" * 18) is None


# ================================================================ AI 短评
def test_prompt_has_the_block_only_with_alias():
    rep = rift(3)
    rows = AC.facts(rep, C.eligible(rep))
    s0, u0 = AC.prompt(rep, rows, False)
    assert "代称" not in s0
    rep.comment_alias = {"term": FAKE[0], "heavy": ["Bard", "Ahri"]}
    s1, u1 = AC.prompt(rep, rows, False)
    assert u1 == u0 and s1.startswith(s0) and s1 != s0
    tail = s1[len(s0):]
    assert tail == ("\n「Xx甲」在这个服务器里是「打得菜」的代称。只能用来比喻某人这局打得菜（「打得像 Xx甲」），只用在数据确实差的人身上，"
                    "整局最多用一次。用Bard、Ahri的人打差了可以说得更重。不要解释这个词。")
    rep.comment_alias = {"term": FAKE[0], "heavy": []}
    assert "更重" not in AC.prompt(rep, rows, False)[0]
    rep.comment_alias = {"term": "傻逼", "heavy": []}                   # 不合格的词：当没配
    assert AC.prompt(rep, rows, False)[0] == s0


def test_eval_fingerprint_is_unchanged_without_alias():
    import tools.ai_eval as E
    base = json.load(open(os.path.join(ROOT, "evals", "ai_text", "BASELINE.json"), encoding="utf-8"))
    assert E.fingerprint() == base["fingerprint"]


def _ai_rep(seed=3, term=FAKE[0]):
    rep = rift(seed)
    rep.comment_alias = {"term": term, "heavy": []}
    P.assign_titles(rep)
    return rep


def test_ai_double_use_keeps_only_the_first(ds, usage, monkeypatch):
    monkeypatch.setattr(C, "ALIAS_RATE", 0.0)                           # 池里没给代称句：只看 AI 自己
    rep = _ai_rep()
    ps = C.eligible(rep)
    meta = rep.comments["meta"]
    bottom = [i for i, p in enumerate(ps) if meta[p.key]["band"] == "bottom"]
    assert len(bottom) == 2
    lines = list(TA.VARIED)
    lines[bottom[0]] = ("打得像Xx甲，真菜", "Played like Xx甲 today.")
    lines[bottom[1]] = ("又一个Xx甲，服了", "Another Xx甲 round.")
    ds.queue = [TA._reply(rep, lines), {}]                              # 重写那次什么都不给：作废的那位用池里的句子
    AC.apply(rep, TA.gen(), usage)
    st = rep.comments
    assert st["zh"][ps[bottom[0]].key] == lines[bottom[0]][0]
    assert st["zh"][ps[bottom[1]].key] != lines[bottom[1]][0] and FAKE[0] not in st["zh"][ps[bottom[1]].key]
    assert len(alias_keys(rep, FAKE[0])) == 1 and st["alias"] == ps[bottom[0]].key
    assert "p%d：代称这局已经有人用过了" % (bottom[1] + 1) in ds.user()   # 走带原因重写


def test_ai_alias_on_a_top_player_is_rejected(ds, usage, monkeypatch):
    monkeypatch.setattr(C, "ALIAS_RATE", 0.0)
    rep = _ai_rep()
    ps = C.eligible(rep)
    top = next(i for i, p in enumerate(ps) if rep.comments["meta"][p.key]["band"] == "top")
    lines = list(TA.VARIED)
    lines[top] = ("打得像Xx甲，真菜", "Played like Xx甲 today.")
    ds.queue = [TA._reply(rep, lines), {}]
    AC.apply(rep, TA.gen(), usage)
    assert not alias_keys(rep, FAKE[0]) and "alias" not in rep.comments
    assert "这个人这局打得不差，不能用代称" in ds.user()


def test_ai_must_not_use_it_when_the_template_holder_keeps_his_line(ds, usage):
    rep = None
    for s in range(1, 9):
        r = _ai_rep(s)
        if r.comments.get("alias"):
            rep = r
            break
    assert rep is not None
    ps = C.eligible(rep)
    holder = rep.comments["alias"]
    hi = next(i for i, p in enumerate(ps) if p.key == holder)
    other = next(i for i, p in enumerate(ps) if p.key != holder and rep.comments["meta"][p.key]["band"] == "bottom")
    held = rep.comments["zh"][holder]
    lines = list(TA.VARIED)
    lines[other] = ("打得像Xx甲，真菜", "Played like Xx甲 today.")
    reply = TA._reply(rep, lines)
    reply["p%d" % (hi + 1)] = {"zh": "x" * 30, "en": "y"}               # holder 的 AI 句作废 → 他留着池里那句代称句
    ds.queue = [reply, {}]
    AC.apply(rep, TA.gen(), usage)
    assert rep.comments["zh"][holder] == held and alias_keys(rep, FAKE[0]) == [holder]
    # holder 的 AI 句合格（换掉了代称句）→ AI 可以给另一个后段的人用一次
    rep2 = _ai_rep(next(s for s in range(1, 9) if _ai_rep(s).comments.get("alias")))
    lines2 = list(TA.VARIED)
    lines2[other] = ("打得像Xx甲，真菜", "Played like Xx甲 today.")
    ds.queue = [TA._reply(rep2, lines2)]
    AC.apply(rep2, TA.gen(), usage)
    assert alias_keys(rep2, FAKE[0]) == [ps[other].key] and rep2.comments["alias"] == ps[other].key


def test_ai_checks_treat_the_term_like_a_name():
    """英文句里的中文代称不算「英文句写了中文」；代称里的数字不当成击杀数核对。"""
    got = AC.pair({"zh": "打得像Xx甲，真菜", "en": "Played like Xx甲 today."}, AC.LEN, "sr", alias_term=FAKE[0])
    assert got["en"] == "Played like Xx甲 today."
    with pytest.raises(AC._Bad):
        AC.pair({"zh": "打得像Xx甲，真菜", "en": "Played like Xx甲 today."}, AC.LEN, "sr")
    from seamstress import ai_numbers
    own = ai_numbers.player(("P",), 1, 9, 2)
    t = FAKE[0] + "_-1"
    assert AC.check(f"打得像{t}，真菜", "zh", 18, own=own, team=[own], alias_term=t)


def test_logs_never_contain_the_term(ds, usage, caplog):
    caplog.set_level(logging.DEBUG)
    for s in range(1, 5):
        rep = _ai_rep(s, FAKE[1])
        ps = C.eligible(rep)
        bottom = [i for i, p in enumerate(ps) if rep.comments["meta"][p.key]["band"] == "bottom"]
        lines = list(TA.VARIED)
        for i in bottom:
            lines[i] = (f"打得像{FAKE[1]}，真菜", f"Played like {FAKE[1]} today.")
        ds.queue = [TA._reply(rep, lines), {}]
        AC.apply(rep, TA.gen(), usage)
    with_alias(other(2, "ARAM"), FAKE[1])
    assert "短评代称" in caplog.text
    assert FAKE[1] not in caplog.text and "Yy" not in caplog.text


@pytest.fixture
def ds(monkeypatch):
    from seamstress import ai_voice as AV
    h = TA.FakeDS()
    monkeypatch.setattr(AV, "transport", h)
    return h


@pytest.fixture
def usage(tmp_path):
    from seamstress import ai_voice as AV
    return AV.Usage(str(tmp_path / "ai_usage.json"), today=TA.Day())


def test_register_nickname_commands():
    from cloudbot import register_commands as RC
    by = {c["name"]: c for c in RC.commands()}
    for name in ("nickname", "代称"):
        c = by[name]
        assert c["default_member_permissions"] == RC.MANAGE_GUILD == str(1 << 5) and c["contexts"] == [0]
        subs = [o for o in c["options"] if o["type"] == 1]
        assert len(subs) == 4
        st = subs[0]
        assert [o["name"] for o in st["options"]] == ["term", "hero1", "hero2", "hero3"] and st["options"][0]["max_length"] == 8
    assert [o["name"] for o in by["代称"]["options"]] == ["设置", "查看", "关闭", "试一句"]
    assert [o["name"] for o in by["nickname"]["options"]] == ["set", "view", "off", "try"]
    assert [o["name_localizations"]["zh-CN"] for o in by["nickname"]["options"]] == ["设置", "查看", "关闭", "试一句"]
    js = open(os.path.join(ROOT, "relay", "src", "index.js"), encoding="utf-8").read()
    for n in ("set", "设置", "view", "查看", "off", "关闭", "try", "试一句"):
        assert f'"{n}": "' in js or f'{n}: "' in js, n                  # 中转认得两种子命令名
