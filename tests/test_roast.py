"""R210 round 4：毒舌称号（roast_titles.json）与全队一句话（team_roast.json）——文案文件的规格 + 发放规则。

文案：结构、长度（称号中文 2–6 字 / 英文 ≤ 22；全队一句中文 ≤ 16 / 英文 ≤ 34）、不重复（含与现有称号、短评池）、
模式用词、覆盖；写了绝对事实的句子必须带 `requires`。发放：只给后段而且确实打得差的人；只在输了而且全队都差时有全队一句；
同一局永远同一句；不进普通称号表。"""
from __future__ import annotations

import collections
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ws3_games as G  # noqa: E402
from seamstress import broadcast as B, charts, commentary as C, debrief, discord_bot as D, postgame as P, roast as R, titles as T  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

TITLES = os.path.join(ROOT, "seamstress", R.TITLES_FILE)
TEAM = os.path.join(ROOT, "seamstress", R.TEAM_FILE)
BANNED = ("傻", "蠢", "废物", "垃圾", "脑残", "智障", "妈", "爹", "滚", "死全家", "胖", "丑", "学历", "年龄",
          "idiot", "stupid", "trash", "retard", "dumb", "kys", "fat", "ugly")
SR_WORDS = ("打野", "对线", "龙", "塔", "补刀", "兵线", "视野", "线上", "峡谷", "泉水")


def raw(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ================================================================ 文案文件
def test_files_ship_and_every_entry_is_valid():
    t, m = raw(TITLES), raw(TEAM)
    assert len(t) == 139 and len(m) == 76
    assert not [(o.get("id"), R.valid_entry(o, R.TITLE_TRIGGERS, R.TITLE_FACTS)) for o in t if R.valid_entry(o, R.TITLE_TRIGGERS, R.TITLE_FACTS)]
    assert not [(o.get("id"), R.valid_entry(o, R.TEAM_TRIGGERS, R.TEAM_FACTS)) for o in m if R.valid_entry(o, R.TEAM_TRIGGERS, R.TEAM_FACTS)]
    assert len(R.load_titles(TITLES)) == len(t) and len(R.load_team(TEAM)) == len(m)          # 加载时一条都没被跳过
    assert all(o["id"].startswith("rt-") for o in t) and all(o["id"].startswith("tr-") for o in m)
    for spec in ("Seamstress_win.spec", "Seamstress_mac.spec"):                               # 两个安装包都带上
        s = open(os.path.join(ROOT, "packaging", spec), encoding="utf-8").read()
        assert '"roast_titles.json"), "seamstress")' in s and '"team_roast.json"), "seamstress")' in s, spec
    assert R.valid_entry({"id": "x", "mode": "sr", "trigger": "feed", "zh": "a", "en": "b", "requires": ["nope"]},
                         R.TITLE_TRIGGERS, R.TITLE_FACTS) == "bad requires"
    assert R.valid_entry({"id": "x", "mode": "moba", "trigger": "feed", "zh": "a", "en": "b"}, R.TITLE_TRIGGERS, R.TITLE_FACTS) == "bad mode"


def test_lengths_and_hygiene():
    for o in raw(TITLES):
        assert 2 <= len(o["zh"]) <= 6, (o["id"], o["zh"])
        assert 1 <= len(o["en"]) <= 22, (o["id"], o["en"])
    for o in raw(TEAM):
        assert 4 <= len(o["zh"]) <= R.TEAM_MAX["zh"], (o["id"], o["zh"], len(o["zh"]))
        assert 4 <= len(o["en"]) <= R.TEAM_MAX["en"], (o["id"], o["en"], len(o["en"]))
    for o in raw(TITLES) + raw(TEAM):
        z, e = o["zh"], o["en"]
        assert "{" not in z + e and "\n" not in z + e and "@" not in z + e, o["id"]
        assert C.scrub(z) == z and C.scrub(e) == e, o["id"]                                   # 没有 emoji / 网址 / 提及
        assert not re.search(r"\d+\.\d ?分|分数|评分|第 ?\d+ ?名|#\d|AI|rating|score\b", z + e), (o["id"], z, e)   # 不写评分、名次、署名
        assert not any(b in z for b in BANNED), (o["id"], z)
        low = e.lower().replace("got fat", "")                                                # 游戏里的"养肥了"（经济领先），不是说身材
        assert not any(re.search(rf"\b{b}\b", low) for b in BANNED if b.isascii()), (o["id"], e)


def test_ids_and_texts_are_unique_also_against_existing_titles_and_comments():
    t, m = raw(TITLES), raw(TEAM)
    for lines in (t, m):
        for k in ("id", "zh", "en"):
            dup = [v for v, n in collections.Counter(o[k].lower() for o in lines).items() if n > 1]
            assert not dup, (k, dup[:10])
    have_zh = {x.zh for x in B.TITLES} | {x[2] for x in T.TITLES}
    have_en = {x.en.lower() for x in B.TITLES} | {str(x[3]).lower() for x in T.TITLES}
    assert not [o["id"] for o in t if o["zh"] in have_zh or o["en"].lower() in have_en]
    pool = C.load_pool()
    pz, pe = {ln["zh"] for ln in pool}, {ln["en"].lower() for ln in pool}
    assert not [o["id"] for o in m if o["zh"] in pz or o["en"].lower() in pe]
    assert not set(o["id"] for o in t) & set(B.BY_ID)                                         # id 不和普通称号撞


def test_mode_vocabulary():
    for o in raw(TITLES) + raw(TEAM):
        if o["mode"] in ("aram", "arena"):
            assert not any(w in o["zh"] for w in SR_WORDS), (o["id"], o["zh"])
            assert not C.sr_worded(o["zh"], o["en"]), (o["id"], o["en"])
        if o["mode"] == "arena":
            assert not any(w in o["zh"] or w in o["en"].lower() for w in C.ARENA_BAN), o["id"]
        if o["trigger"] in C.SR_ONLY or o["trigger"] in R.TEAM_SR_ONLY:
            assert o["mode"] == "sr", o["id"]
        if o["trigger"] in C.ARENA_ONLY or o["trigger"] in R.TEAM_ARENA_ONLY:
            assert o["mode"] == "arena", o["id"]
    by = {o["id"]: o for o in raw(TITLES)}
    assert next(o for o in by.values() if o["zh"] == "四打六功臣")["mode"] == "sr"            # 文案作者的备注：只在峡谷
    assert any(o["zh"] == "疑似人机" for o in by.values())                                     # 指"像电脑一样的操作"，可用
    # mode = any 里带峡谷词的：运行时只在峡谷用
    for o in R.load_titles() + R.load_team():
        if o["mode"] == "any" and C.sr_worded(o["zh"], o["en"]):
            assert R._mode_ok(o, "sr") and not R._mode_ok(o, "aram") and not R._mode_ok(o, "arena"), o["id"]


def test_coverage_every_reachable_trigger_has_lines_in_every_mode():
    titles, team = R.load_titles(), R.load_team()
    for prof in ("sr", "aram", "arena"):
        for trig in C.reachable(prof):
            if trig in R.TITLE_TRIGGERS:
                n = sum(1 for o in titles if o["trigger"] == trig and R._mode_ok(o, prof) and not o["requires"])
                assert n >= 5, (prof, trig, n)                                                # 两个后段玩家同一个角度也不会没得挑
    for prof, trigs in (("sr", ("all_bad", "all_feed", "no_damage_team", "stomped", "thrown", "no_objectives")),
                        ("aram", ("all_bad", "all_feed", "no_damage_team", "stomped", "thrown")), ("arena", ("arena_bottom",))):
        for trig in trigs:
            n = sum(1 for o in team if o["trigger"] == trig and R._mode_ok(o, prof) and not o["requires"])
            assert n >= 2, (prof, trig, n)
    assert set(R.HOW) == set(R.TITLE_TRIGGERS)
    assert all(B.how(o["id"], "zh") and B.how(o["id"], "en") for o in titles)


ABSOLUTE = (("一条龙都没", "zero_dragons"), ("Zero dragons", "zero_dragons"), ("一秒没领先", "never_ahead"), ("Never ahead", "never_ahead"),
            ("Never hit back", "never_ahead"), ("全收", "all_drakes_heralds"), ("Every objective", "all_drakes_heralds"),
            ("一口没", "zero_objectives"), ("Not one objective", "zero_objectives"), ("全让", "zero_objectives"),
            ("全归了", "zero_objectives"), ("All theirs", "zero_objectives"), ("五个人", "five"), (r"\bFive\b", "five"),
            ("快得", "short"), ("quickly", "short"), ("so fast", "short"), ("打了半天", "long"), ("最先下班", "arena_last"),
            ("First to", "arena_last"), ("Dragon Soul", "enemy_soul"), ("本局败因", "team_last"), ("Weakest Link", "team_last"))


def test_lines_with_absolute_claims_carry_a_requires():
    for o in raw(TITLES) + raw(TEAM):
        for pat, fact in ABSOLUTE:
            if re.search(pat, o["zh"]) or re.search(pat, o["en"]):
                assert fact in o.get("requires", []), (o["id"], o["zh"], o["en"], fact)


# ================================================================ 发放：毒舌称号
def ctx(**kw):
    base = dict(band="bottom", rated=True, afk=False, total=30.0, lobby_avg=50.0, triggers=["feed", "dragged_down", "invisible"])
    base.update(kw)
    return base


def test_title_triggers_only_for_genuinely_poor_bottom_band_players():
    assert R.title_triggers(ctx()) == ["feed", "dragged_down", "invisible"]
    assert R.title_triggers(ctx(band="top")) == []                                            # 前段：不发
    assert R.title_triggers(ctx(triggers=["decent_but_last"], total=52.0)) == []              # 打得不差只是垫底：保留普通称号
    assert R.title_triggers(ctx(total=44.0)) == []                                            # 绝对水平不差：不发
    assert R.title_triggers(ctx(total=42.0, lobby_avg=50.0)) == ["feed"]                      # 没到很差：只给具体的毛病
    assert R.title_triggers(ctx(total=42.0, triggers=["invisible"])) == []
    assert R.title_triggers(ctx(afk=True)) == [] and R.title_triggers(ctx(rated=False)) == []


def rift(seed=3):
    g = SIM.simulate(seed=seed, v5=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    return rep


def wreck(rep, who, deaths=17):
    """把我们这一队的一个人改成明显送的一局。"""
    who.kills, who.assists, who.deaths, who.damage = 0, 1, deaths, who.damage * 0.2
    return rep


def find_roasted(max_seed=40):
    for seed in range(1, max_seed):
        rep = rift(seed)
        P.assign_titles(rep)
        hit = [p for p in rep.players if B.is_roast(p.btitle)]
        if hit:
            return rep, hit
    raise AssertionError("no simulated game produced a roast title")


def test_roast_title_replaces_the_broadcast_title_for_the_run_of_the_report():
    rep, hit = find_roasted()
    sq = P.squad(rep)
    bands = C.bands(rep)
    avg = C.lobby_avg(rep)
    pool = {o["id"]: o for o in R.load_titles()}
    for p in hit:
        assert p in sq and bands[p.key] == "bottom" and p.total < avg and p.total <= C._th(R.ROAST_MAX, C._profile(rep))
        c = C.player_context(p, rep)
        assert pool[p.btitle]["trigger"] in c["triggers"] and "decent_but_last" not in c["triggers"]    # 同一份判定
        assert B.text(p.btitle, "zh") == pool[p.btitle]["zh"] and B.text(p.btitle, "en") == pool[p.btitle]["en"]
        assert P.title_plain(p, "zh") == pool[p.btitle]["zh"]
    assert all(not B.is_roast(p.btitle) for p in rep.players if p not in sq)                  # 对面没有
    assert len({p.btitle for p in rep.players}) == len(rep.players)                           # 一局内不重复
    # 整卡的行、下拉、面板、存档都认得
    rows = charts.rank_rows_from_report(rep, "mine", "zh")
    by = {r["name"]: r for r in rows}
    for p in hit:
        assert by[p.name]["title"] == pool[p.btitle]["zh"] and by[p.name]["how"] == R.HOW[pool[p.btitle]["trigger"]][0]
    g = P.game_detail(rep, with_thread=True)
    saved = charts.rank_rows_from_game(g, "mine", None, "en")
    assert {r["name"]: r["title"] for r in saved} == {r["name"]: r["title"] for r in charts.rank_rows_from_report(rep, "mine", "en")}
    six = debrief.six_block(g)
    bt = [b for b in six["bt"] if b and b.get("roast")]
    assert len(bt) == len(hit) and all(b["zh"] and b["en"] and b["dzh"] and b["den"] for b in bt)
    # 同一局再算一遍：同一个称号
    first = {p.key: p.btitle for p in rep.players}
    P.assign_titles(rep)
    assert {p.key: p.btitle for p in rep.players} == first


def test_title_angle_differs_from_the_comment_when_there_is_a_choice():
    pool = {o["id"]: o for o in R.load_titles()}
    diff = same = 0
    for seed in range(1, 60):                 # 评分 v4 后模拟局里挨骂称号少了些：多看几局
        rep = rift(seed)
        P.assign_titles(rep)
        for p in rep.players:
            if not B.is_roast(p.btitle):
                continue
            c = C.player_context(p, rep)
            said = R._comment_trigger(rep, p.key)
            mine = pool[p.btitle]["trigger"]
            if mine == said:
                same += 1
                assert len(R.title_triggers(c)) == 1 or all(t == said for t in R.title_triggers(c))     # 只有没得选才相同
            else:
                diff += 1
    assert diff >= 3 and diff > same


def test_roast_titles_stay_out_of_the_ordinary_title_tables():
    assert len(B.TITLES) == 215 and not any(t.id.startswith("rt-") for t in B.TITLES)
    assert not any(k.startswith("rt-") for k in B.BY_ID) and len(B.roast_titles()) == 139
    for prof, na in (("sr", ()), ("aram", ("map",)), ("arena", ("farm", "map"))):
        assert not any(t.startswith("rt-") for t in B.valid_ids(prof, set(na)))
    rep = rift(3)
    B.assign(rep)                                                                             # 普通分配永远不会发出毒舌称号
    assert all(not p.btitle.startswith("rt-") for p in rep.players)
    assert B.lookup("rt-feed-01").cat == "roast" and B.lookup("rt-nope") is None and B.lookup("") is None
    assert P.title_plain(type("X", (), {"btitle": "rt-feed-01", "title": "vibes"})(), "zh") == "行走的钱包"
    assert P.title_plain(type("X", (), {"btitle": "any_03", "title": "vibes"})(), "zh") == B.text("any_03", "zh")     # 兜底称号也不带 ▪
    # 名人堂 / 称号收藏用的是 titles.py 的普通称号和 fame：毒舌称号只写在 btitle 上
    src = open(os.path.join(ROOT, "seamstress", "roast.py"), encoding="utf-8").read()
    assert "p.title =" not in src and "hidden" not in src and "fame" not in src.replace("名人堂", "")


def test_requires_gate_titles():
    rep, hit = find_roasted()
    p = hit[0]
    c = C.player_context(p, rep)
    facts = R.title_facts(p, c, rep)
    assert ("team_last" in facts) == (P.squad(rep)[-1] is p)
    assert "arena_last" not in facts


# ================================================================ 发放：全队一句话
def team_ctx(**kw):
    base = dict(profile="sr", roast=True, game_id=42, triggers=["stomped", "all_bad"], facts={"five"})
    base.update(kw)
    return base


def test_team_line_is_deterministic_and_respects_mode_and_requires():
    pool = {o["id"]: o for o in R.load_team()}
    a = R.TeamPool().pick(team_ctx())
    assert a and a == R.TeamPool().pick(team_ctx()) and a["trigger"] in ("stomped", "all_bad")
    assert R.TeamPool().pick(team_ctx(roast=False)) is None
    seen = collections.Counter()
    for gid in range(400):
        ln = R.TeamPool().pick(team_ctx(game_id=gid, triggers=["no_objectives", "stomped", "all_bad"], facts=set()))
        assert not ln["requires"]                                                             # 事实不成立的句子永远挑不到
        seen[ln["trigger"]] += 1
    assert seen["no_objectives"] > seen["all_bad"] and seen["stomped"] > seen["all_bad"] and seen["all_bad"] > 0
    got = {R.TeamPool().pick(team_ctx(game_id=g, triggers=["no_objectives"], facts={"five", "zero_dragons", "zero_objectives"}))["id"]
           for g in range(300)}
    assert "tr-no-objectives-04" in got                                                       # 事实成立了才出现
    for gid in range(200):
        ln = R.TeamPool().pick(team_ctx(game_id=gid, profile="aram", triggers=["all_feed", "all_bad"], facts={"five"}))
        assert ln["mode"] in ("aram", "any") and not C.sr_worded(ln["zh"], ln["en"])
        ln = R.TeamPool().pick(team_ctx(game_id=gid, profile="arena", triggers=["arena_bottom"], facts=set()))
        assert ln["mode"] == "arena"
    assert all(len(pool[i]["zh"]) <= 16 for i in pool)


def crush(rep):
    """我们这一队输了，而且每个人都明显低于全场平均。"""
    rep.win = False
    for p in rep.players:
        p.win = not p.mine
        if p.mine:
            p.total = 30.0 + (hash(p.key) % 5)
            p.deaths += 6
        else:
            p.total = 66.0
    return rep


def test_team_line_only_on_a_loss_where_everyone_played_badly():
    rep = rift(3)
    P.assign_titles(rep)
    assert rep.win and rep.team_comment == {} and charts.head_from_report(rep, "zh")["roast"] == ""    # 赢了：没有
    lost = crush(rift(3))
    c = R.team_context(lost)
    assert c["lost"] and c["roast"] and c["triggers"][-1] == "all_bad" and "five" in c["facts"]
    tc = R.assign_team(lost)
    assert tc["zh"] and tc["en"] and len(tc["zh"]) <= 16 and len(tc["en"]) <= 34 and tc["by"] == "template"
    assert R.assign_team(lost) == tc                                                           # 同一局同一句
    close = crush(rift(3))                                                                     # 差距不大的输：没有
    for p in close.players:
        p.total = 47.0 if p.mine else 53.0
    assert not R.team_context(close)["roast"] and R.assign_team(close) == {}
    one_good = crush(rift(3))                                                                  # 有人打得好：没有
    next(p for p in one_good.players if p.mine).total = 70.0
    assert not R.team_context(one_good)["roast"]
    remake = crush(rift(3))
    remake.score8 = dict(remake.score8, remake=True)
    assert R.assign_team(remake) == {}


def test_team_line_reaches_card_alt_saved_game_and_panel():
    rep = crush(rift(3))
    C.assign(rep)
    R.assign_team(rep)
    tc = rep.team_comment
    for lang in ("zh", "en"):
        head = charts.head_from_report(rep, lang)
        assert head["roast"] == tc[lang]
        rows = charts.rank_rows_from_report(rep, "mine", lang)
        for layout in ("wide", "tall"):
            info: dict = {}
            assert charts.render_card(rows, head, lang, P.curve_of(rep), layout, info) and info["roast"] is True
            assert info["h"] <= (350 if layout == "wide" else 720)
            info2: dict = {}
            charts.render_card(rows, head, lang, P.curve_of(rep), layout, info2, comments=False)       # 不带短评的卡也不带这一句
            assert info2["roast"] is False
        alt = charts.card_alt(rows, head, lang, P.curve_of(rep))
        assert tc[lang].rstrip("。.") in alt and len(alt) <= 1000
        assert tc[lang].rstrip("。.") not in charts.card_alt(rows, head, lang, P.curve_of(rep), comments=False)
    g = P.game_detail(rep, with_thread=True)
    assert g["team_comment"]["zh"] == tc["zh"] and g["team_comment"]["en"] == tc["en"]         # 语音播报读这一份
    assert charts.head_from_game(g, "en")["roast"] == tc["en"]
    assert "team_comment" not in P.game_detail(rift(3), with_thread=True)
    assert tc["zh"] in P.text_fallback(rep, "zh") and tc["zh"] not in P.text_fallback(rep, "zh", comments=False)
    b = D.bundle(rep, {"language": "zh"}, with_images=False)
    assert "team_comment" not in json.dumps(b["message"])                                      # 主消息里没有多出来的文字


def test_long_team_line_never_collides_with_the_header_info():
    """页眉：字标 → 全队一句话 → 信息条。放不下时信息条让位（去段位、去队列名）；一句话本身不截断；
    让到只剩时长 + 人头比还放不下 → 这张卡不画这一句（不会压到信息条上）。"""
    rep = crush(rift(3))
    C.assign(rep)
    ty = charts._Type(1)
    w = charts.REPORT_STYLE["wide"]
    xl, xr = w["margin"]
    for lang in ("zh", "en"):
        rows = charts.rank_rows_from_report(rep, "mine", lang)
        base = charts.head_from_report(rep, lang)
        word = ty.width(charts._result_word(base, lang), w["lg"], "display", ls=1)
        clock_kills = base["l2"][:2]
        for o in R.load_team():
            if not R._mode_ok(o, "sr"):
                continue
            head = dict(base, roast=o[lang], l1=["Ranked Flex 5v5" if lang == "en" else "灵活排位", "Grandmaster I" if lang == "en" else "傲世宗师 I"],
                        l2=list(clock_kills))
            left = xl + word + 12 + ty.width(o[lang], w["xs"]) + 16
            assert xr - ty.width(" · ".join(clock_kills), w["xs"], "num") >= left, (o["id"], lang)   # 每一句都放得下（时长 + 人头比不丢）
        longest = max((o for o in R.load_team() if R._mode_ok(o, "sr")), key=lambda o: ty.width(o[lang], w["xs"]))
        info: dict = {}
        head = dict(base, roast=longest[lang], l2=list(clock_kills))
        assert charts.render_card(rows, head, lang, P.curve_of(rep), "wide", info) and info["roast"] is True
        info = {}
        head = dict(base, roast=longest[lang] * 3)                                             # 假想的超长句：不画，卡照出
        assert charts.render_card(rows, head, lang, P.curve_of(rep), "wide", info) and info["roast"] is False


def test_arena_only_bottom_placements(monkeypatch):
    rep = G.game(3, "CHERRY")
    P.assign_titles(rep)
    c = R.team_context(rep)
    assert c["profile"] == "arena" and c["teams"] >= 4
    me = next(p for p in rep.players if p.me)
    mates = [p for p in rep.players if (p.sub or p.team) == (me.sub or me.team)]
    for p in rep.players:
        p.total = 28.0 if p in mates else 60.0
        p.win = p not in mates and p.win
    for place in (1, c["teams"] - 1, c["teams"]):
        for p in mates:
            p.place = place
        cc = R.team_context(rep)
        assert cc["roast"] == (place == c["teams"]), place
    tc = R.assign_team(rep)
    assert tc["trigger"] == "arena_bottom" and next(o for o in R.load_team() if o["id"] == tc["id"])["mode"] == "arena"


def test_ai_stub_falls_back_to_the_pool():
    rep = crush(rift(3))
    C.set_provider("ai")
    try:
        tc = R.assign_team(rep)
        assert tc["by"] == "template" and tc["zh"]
    finally:
        C.set_provider("template")
    assert R.TeamAI().generate(team_ctx()) == "" and set(R.TEAM_PROVIDERS) == {"template", "ai"}


def test_no_emoji_and_no_scoring_talk_in_how_lines():
    for trig, (zh, en) in R.HOW.items():
        assert C.scrub(zh) == zh and C.scrub(en) == en
        assert not re.search(r"评分|分数|平均|rating|score|average|\d", zh + en), trig


def test_report_fonts_cover_the_new_copy():
    from fontTools.ttLib import TTFont
    font = os.path.join(ROOT, "seamstress", "ui", "assets", "fonts", charts.REPORT_FONTS["sans"][400])
    if not os.path.exists(font):
        hits = [os.path.join(dp, f) for dp, _d, fs in os.walk(os.path.join(ROOT, "seamstress")) for f in fs if f == charts.REPORT_FONTS["sans"][400]]
        font = hits[0]
    cmap = set(TTFont(font).getBestCmap())
    need = set("".join(o["zh"] + o["en"] for o in raw(TITLES) + raw(TEAM)))
    assert not [c for c in need if ord(c) not in cmap and not c.isspace()]


def test_team_lines_carry_a_valid_break_mark():
    """[refresh r3] 每句都有手工断点（"br"：zh / en 各一处 |），去掉断点和原句一致；断点表里 152 条全在。"""
    m = raw(TEAM)
    for o in m:
        br = o.get("br") or {}
        assert br.get("zh", "").count("|") == 1 and br["zh"].replace("|", "") == o["zh"], o["id"]
        assert br.get("en", "").count("|") == 1 and br["en"].replace("|", " ") == o["en"], o["id"]
        a, b = br["zh"].split("|")
        assert len(a) >= 2 and len(b) >= 2 and b[:1] not in "，。、；：！？）」』》”’…", o["id"]      # 不留孤字、避头
    tb = R.team_breaks(TEAM)
    assert len(tb) == 2 * len(m)
    for o in m:
        for lg in ("zh", "en"):
            i = tb[o[lg]]
            assert 0 < i < len(o[lg])
