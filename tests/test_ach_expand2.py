"""主线 3 第 ④b 期新成就（seamstress/ach_expand2.py）：排位系列、战报数据（八维专精 + 曲线与名次）、惨剧 / 行为。

- 目录：69 条都在、src S.5、字段（档位 = 原档位、mode / sub / stateless / beyond / roast / 隐藏）和规格一致，计数项都有来源；
- 只有「他又来了 ×5」是长期目标（PM 批，隐藏）；名人堂里所有扩充期的 beyond 只能出现在 any(...) 里；新名字不撞；
- 每个判定至少一条正例一条反例（最小假数据）；连续类状态只在自己的范围里更新，重开 / 早投不动，坏存档不出错；
- score8.ach_facts 从时间线算出对线期 / 团战 / 经济差事实；没有时间线 → 空；
- 公开 Discord 成就段：单人短评开关关掉 → 不显示惨剧成就（本机照记）；
- 接线：HallOfFame 记排位局后解锁、st["ax2"] 更新。
"""
import datetime as dt
import json
import os
import time

import pytest

from seamstress import ach_expand as X
from seamstress import ach_expand2 as X2
from seamstress import ach_standard as S
from seamstress import achgen as A
from seamstress import broadcast as B
from seamstress import fame_catalog as F
from seamstress import postgame as P
from seamstress import score8
from seamstress import titles as T
from seamstress.postgame import GameCtx, HallOfFame, PlayerLine, Report

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "r210_game.json")


def local_ts(y, m, d, hh=12, mm=0):
    return time.mktime(dt.datetime(y, m, d, hh, mm).timetuple())


NOON = local_ts(2026, 12, 5, 15)


def pl(key, *, team=100, me=False, party=False, win=True, s=None, tl=None, **kw):
    p = PlayerLine(key=key, name=key, champion=kw.pop("champion", "Gwen"), champion_id=kw.pop("champion_id", 887),
                   team=team, mine=team == 100, me=me, win=win if team == 100 else not win, party=party,
                   s=dict(s or {}), puuid=f"pu-{key}", **kw)
    p.tl.update(tl or {})
    return p


def game(me=None, allies=(), enemies=(), *, mode="CLASSIC", queue=420, length=1800, win=True, party=1, t=NOON,
         s8=None, thread=None):
    me_p = pl("me", me=True, party=party >= 2, win=win, **dict(me or {}))
    al = [pl(f"a{i}", party=i < party - 1, win=win, **dict(allies[i] if i < len(allies) else {})) for i in range(4)]
    en = [pl(f"e{i}", team=200, win=win, **dict(enemies[i] if i < len(enemies) else {})) for i in range(5)]
    rep = Report(game_id=1, mode=mode, length=length, win=win, players=[me_p] + al + en, t=t, queue_id=queue)
    rep.score8 = dict({"na": [], "unrated": "", "remake": False, "role_based": True}, **(s8 or {}))
    rep.thread = thread
    rep.ctx = GameCtx(rep)
    return me_p, rep.ctx, rep


@pytest.fixture(scope="module")
def cat():
    return A.build(A.synthetic_champs(170))


# ---------------------------------------------------------------- 目录
# id → (档位, 隐藏, mode, sub, stateless, roast)
WANT = {
    "rk_games_3": ("silver", False, "ranked", "", False, False),
    "rk_games_50": ("gold", False, "ranked", "", False, False),
    "rk_games_300": ("gold", False, "ranked", "", False, False),
    "rk_games_1000": ("prism", False, "ranked", "", False, False),
    "rk_wins_10": ("silver", False, "ranked", "", False, False),
    "rk_wins_100": ("gold", False, "ranked", "", False, False),
    "rk_wins_500": ("prism", False, "ranked", "", False, False),
    "rk_mvp_3": ("silver", False, "ranked", "", False, False),
    "rk_mvp_30": ("gold", False, "ranked", "", False, False),
    "rk_mvp_150": ("prism", False, "ranked", "", False, False),
    "rk_streak_3": ("silver", False, "ranked", "", False, False),
    "rk_streak_5": ("gold", False, "ranked", "", False, False),
    "rk_streak_8": ("prism", False, "ranked", "", False, False),
    "rk_flex5": ("silver", False, "ranked", "flex", False, False),
    "rk_lane_win": ("gold", False, "ranked", "", False, False),
    "rk_comeback": ("gold", False, "ranked", "", True, False),
    "rk_clean": ("prism", False, "ranked", "", False, False),
    "hx_rk_promo": ("prism", True, "ranked", "", False, False),
    **{f"rep_dim_{d}_{n}": (r, False, "general", "", False, False)
       for d in X2.DIMS for n, r in ((1, "silver"), (10, "gold"), (50, "prism"))},
    "rep_wire": ("silver", False, "general", "rift", True, False),
    "rep_seesaw": ("gold", False, "general", "rift", True, False),
    "rep_abyss": ("prism", False, "general", "rift", True, False),
    "rep_rise": ("gold", False, "general", "", False, False),
    "rep_all_round": ("gold", False, "general", "", True, False),
    "rep_score_95": ("prism", False, "general", "", True, False),
    "rep_crush": ("gold", False, "general", "rift", True, False),
    "rs_throw_1": ("silver", False, "general", "rift", False, True),
    "rs_throw_2": ("gold", False, "general", "rift", False, True),
    "rs_throw_3": ("gold", False, "general", "rift", False, True),
    "rs_lucky_win": ("gold", True, "general", "", False, True),
    "rs_lucky_win_10": ("prism", True, "general", "", False, True),
    "rs_lane_bully": ("gold", True, "general", "rift", False, True),
    "rs_again_3": ("gold", True, "general", "rift", False, True),
    "rs_again_5": ("prism", True, "general", "rift", False, True),
    "rs_dragon_gone": ("gold", True, "general", "rift", False, True),
    "rs_first_in_10": ("silver", False, "general", "rift", False, True),
    "rs_first_in_50": ("gold", False, "general", "rift", False, True),
    "rs_first_in_3x": ("gold", True, "general", "rift", False, True),
    "rs_nemesis": ("silver", False, "general", "", False, True),
    "rs_grey": ("gold", True, "general", "", False, True),
    "rs_fb_then": ("gold", True, "general", "", False, True),
    "rs_loss_mvp_1": ("silver", False, "general", "", False, False),       # 表扬，不算惨剧（PM 2026-12-19）
    "rs_loss_mvp_30": ("gold", False, "general", "", False, False),
    "rs_cs_behind": ("silver", False, "general", "rift", False, True),
    "rs_button_mash": ("gold", False, "general", "", True, False),
    "rs_no_ult": ("gold", True, "general", "", False, True),
}


def test_catalog_has_every_row_with_spec_fields(cat):
    assert set(X2.IDS) == set(WANT) and len(X2.IDS) == 69
    assert {e["id"] for e in cat.entries if e["src"] == "S.5"} == set(WANT)
    for aid, (rar, hid, mode, sub, sl, roast) in WANT.items():
        e = cat.get(aid)
        assert (e["rarity"], e["rarity0"], e["hidden"], e["mode"], e["sub"], e["stateless"], e["roast"]) == \
            (rar, rar, hid, mode, sub, sl, roast), aid
        assert e["beyond"] == (aid == "rs_again_5"), aid
        assert e["zh"] and e["en"] and e["dzh"] and e["den"], aid
        assert e["kind"] == "personal", aid                                  # 五人成军也归排位，不算组队
    assert X2.ROAST == {i for i in WANT if WANT[i][5]} and len(X2.ROAST) == 17
    assert not [e for e in cat.entries if e["src"] != "S.5" and e["roast"]]  # 只有惨剧 / 行为带 roast
    assert "只算开着软件" in cat.get("rs_dragon_gone")["dzh"] and "app open" in cat.get("rs_dragon_gone")["den"]


def test_chains_ordered_and_skipped_rows_absent(cat):
    assert not set(X2.IDS) & set(S.RELABEL)
    fam = lambda f: [e["id"] for e in sorted((e for e in cat.entries if e["family"] == f), key=lambda e: e["tier"])]   # noqa: E731
    assert fam("rs_throw") == ["rs_throw_1", "rs_throw_2", "rs_throw_3"]
    assert fam("rk_streak") == ["rk_streak_3", "rk_streak_5", "rk_streak_8"]
    assert fam("rk_games") == ["rk_games_3", "rk_games_50", "rk_games_300", "rk_games_1000"]
    assert fam("rs_again") == ["rs_again_3", "rs_again_5"]
    for skipped in ("rk_underdog", "rep_mvp_fx"):                           # 数据不可靠 / 代码里没有 MVP 特效分档
        assert cat.get(skipped) is None


def test_every_counter_has_a_source(cat):
    src = A.counter_sources()
    for e in cat.entries:
        if e["src"] == "S.5":
            assert e["counter"] in src, e["id"]
    own = set(X2.COUNTERS) | set(X2.SPECIAL) | set(X2.META)
    assert own <= set(src)
    old = set(T.COUNTERS) | set(T.COUNTERS_V2) | set(T.SPECIAL) | set(T.META) | set(A.H.SPECIAL) | set(A.H.META) \
        | set(X.COUNTERS) | set(X.SPECIAL) | set(X.META) | set(A.SPECIAL) | set(A.META)
    assert not own & old                                                     # 不和已有计数项重名


def _all_names(cat):
    rows = [(("fame", t[0]), t[1], t[2]) for t in F.TITLES]
    rows += [(("broadcast", t.id), t.zh, t.en) for t in B.TITLES]
    rows += [(("title", t[0]), t[2], t[3]) for t in T.TITLES + T.HIDDEN + T.PARTY]
    rows += [(("ach", e["family"]), e["zh"], e["en"]) for e in cat.entries if e["src"] != "S.5"]
    with open(os.path.join(os.path.dirname(P.__file__), "roast_titles.json"), encoding="utf-8") as f:
        rows += [(("roast", x["id"]), x["zh"], x["en"]) for x in json.load(f)]
    return rows


def test_new_names_do_not_collide(cat):
    tiers = {"白银", "黄金", "棱彩", "黑铁", "铂金", "钻石", "宗师", "百相", "silver", "gold", "prism", "prismatic", "iron",
             "platinum", "diamond", "grandmaster"}
    taken = {}
    for owner, zh, en in _all_names(cat):
        for n in (zh, en):
            taken.setdefault(n.strip().lower(), set()).add(owner)
    for e in (x for x in cat.entries if x["src"] == "S.5"):
        for n in (e["zh"], e["en"]):
            k = n.strip().lower()
            others = {o for o in taken.get(k, set()) if o != ("ach", e["family"])}
            assert not others, (e["id"], n, others)
            assert k not in tiers


# ---------------------------------------------------------------- 长期目标：名人堂只能放进 any(...)
EXPANSION_BEYOND = X.BEYOND | X2.BEYOND


def beyond_misuse(titles) -> list:
    """扩充期 BEYOND 里的 id 在名人堂条件里单独出现（不在 any(...) 组里）→ [(称号, 条件)]。"""
    bad = []
    for tid, _zh, _en, _tier, conds in titles:
        for c in conds:
            q = F.parse(c)
            if q["kind"] != "any" and q["kind"] == "ach" and q["id"] in EXPANSION_BEYOND:
                bad.append((tid, c))
    return bad


def test_expansion_beyond_only_inside_any_groups(monkeypatch):
    assert EXPANSION_BEYOND == {"loan_comeback_3", "rs_again_5"} and EXPANSION_BEYOND <= S.BEYOND
    assert beyond_misuse(F.TITLES) == []
    for tid, _zh, _en, _tier, conds in F.TITLES:                            # 出现的话一定在 any 里，且组里还有不是 beyond 的
        for c in conds:
            q = F.parse(c)
            if q["kind"] == "any" and any(s["kind"] == "ach" and s["id"] in EXPANSION_BEYOND for s in q["items"]):
                assert not all(s["kind"] == "ach" and s["id"] in S.BEYOND for s in q["items"]), (tid, c)
    # 检测本身：单独引用会被抓出来，放进 any 组不算
    fake = (("hf_t1", "x", "x", F.T0, ("a:loan_comeback_3",)), ("hf_t2", "y", "y", F.T0, ("a:rs_again_5", "a:pentas_5")),
            ("hf_t3", "z", "z", F.T0, ("any(a:loan_comeback_3|a:loan_clean_10)",)))
    assert beyond_misuse(fake) == [("hf_t1", "a:loan_comeback_3"), ("hf_t2", "a:rs_again_5")]
    monkeypatch.setattr(F, "TITLES", fake[1:2])
    assert any("long-term" in b for b in F.check())                          # fame_catalog.check 也拦


# ---------------------------------------------------------------- 判定：最小假数据
SIX_HI = {d: 92 for d in X2.DIMS}


def run_special(aid, kw, st=None, setup=None):
    p, g, rep = game(**kw)
    if setup:
        setup(p, rep)
    return bool(X2.SPECIAL[aid](p, g, st or {}))


def run_counter(k, kw, setup=None):
    p, g, rep = game(**kw)
    if setup:
        setup(p, rep)
    return X2.COUNTERS[k](p, g)


def fx(**kw):
    return lambda p, rep: setattr(p, "afx", dict(kw))


def lead_of(*vals):
    def go(p, rep):
        rep.score8["curve"] = {"t": [5]}                     # 有曲线（内容由 _ax2_curve 直接给，不经过 curve_of）
        rep._ax2_curve = (id(rep.score8), list(vals))
    return go


def opp_six(mine, theirs):
    def go(p, rep):
        p.role, p.six = "MIDDLE", dict(mine)
        o = rep.players[5]
        o.role, o.six = "MIDDLE", dict(theirs)
    return go


GOLD_5K_3MIN = [(60_000 * i, d) for i, d in enumerate([0, 1000, 3000, 5200, 5100, 6000, 5000, 2000, -1000])]

# (正例, 反例)：每个都是 (game 参数, setup)
SPECIAL = {
    "rk_comeback": (({"win": True}, lead_of(1.0, -2.7, 0.5)), ({"win": True}, lead_of(1.0, -2.5, 0.5))),
    "hx_rk_promo": (({}, None), ({"queue": 430}, None)),        # st 在测试里给
    "rep_wire": (({}, lead_of(0.2, 1.0, 3.0)), ({}, lead_of(0.2, -0.1, 3.0))),
    "rep_seesaw": (({}, lead_of(1, -1, 1, -1, 1)), ({}, lead_of(1, -1, 1, -1))),
    "rep_abyss": (({}, lead_of(-3.3, 1.0)), ({"win": False}, lead_of(-3.3, 1.0))),
    "rep_all_round": (({"me": {"six": {d: 60 for d in X2.DIMS}}}, None),
                      ({"me": {"six": dict({d: 60 for d in X2.DIMS}, map=59)}}, None)),
    "rep_score_95": (({"me": {"total": 95.0}}, None), ({"me": {"total": 94.9}}, None)),
    "rep_crush": (({}, opp_six({"kda": 80, "dmg": 80, "tank": 80, "farm": 80, "support": 80},
                               {"kda": 64, "dmg": 64, "tank": 64, "farm": 64, "support": 64})),
                  ({}, opp_six({"kda": 80, "dmg": 80, "tank": 80, "farm": 80, "support": 80},
                               {"kda": 64, "dmg": 64, "tank": 64, "farm": 64, "support": 66}))),
    "rs_throw_1": (({"win": False}, fx(gold_lead=GOLD_5K_3MIN)), ({"win": True}, fx(gold_lead=GOLD_5K_3MIN))),
    "rs_throw_2": (({"win": False}, fx(gold_lead=GOLD_5K_3MIN)),
                   ({"win": False}, fx(gold_lead=[(t, d if d < 5100 else 4900) for t, d in GOLD_5K_3MIN]))),
    "rs_throw_3": (({"win": False}, fx(gold_lead=[(60_000 * i, 10_000) for i in range(4)])),
                   ({"win": False}, fx(gold_lead=[(60_000 * i, 10_000) for i in range(3)]))),
    "rs_lane_bully": (({}, fx(lane_solo_by_opp=2)), ({}, fx(lane_solo_by_opp=1))),
    "rs_dragon_gone": (({"me": {"pos": "JUNGLE"}, "enemies": [{"tl": {"dragon_steals": 1}}], "thread": []}, None),
                       ({"me": {"pos": "MIDDLE"}, "enemies": [{"tl": {"baron_steals": 1}}], "thread": []}, None)),
    "rs_first_in_3x": (({}, fx(fight_first=3)), ({}, fx(fight_first=2))),
    "rs_nemesis": (({"me": {"tl": {"killed_by": {"pu-e0": 5}}}}, None), ({}, fx(killed_by_max=4))),
    "rs_grey": (({"length": 1000, "me": {"deaths": 8, "s": {"TOTAL_TIME_SPENT_DEAD": 250}}}, None),
                ({"length": 1000, "me": {"deaths": 8, "s": {"TOTAL_TIME_SPENT_DEAD": 249}}}, None)),
    "rs_fb_then": (({"win": False, "me": {"deaths": 8, "tl": {"fb": True}}}, None),
                   ({"win": False, "me": {"deaths": 7, "tl": {"fb": True}}}, None)),
    "rs_cs_behind": (({}, fx(lane_cs_diff=-50)), ({}, fx(lane_cs_diff=-49))),
    "rs_button_mash": (({"me": {"s": {"SPELL1_CAST": 300, "SPELL2_CAST": 150, "SPELL3_CAST": 100, "SPELL4_CAST": 50}}}, None),
                       ({"me": {"s": {"SPELL1_CAST": 300, "SPELL2_CAST": 150, "SPELL3_CAST": 149, "SPELL4_CAST": 0}}}, None)),
    "rs_no_ult": (({"length": 1200, "me": {"s": {f"SPELL{i}_CAST": 50 for i in (1, 2, 3)} | {"SPELL4_CAST": 0}}}, None),
                  ({"length": 1199, "me": {"s": {f"SPELL{i}_CAST": 50 for i in (1, 2, 3)} | {"SPELL4_CAST": 0}}}, None)),
}


@pytest.mark.parametrize("aid", sorted(SPECIAL))
def test_special_true_and_false(aid):
    (pk, ps), (nk, ns) = SPECIAL[aid]
    st = {"ax2": {"rk_day": T.day_of(NOON), "rk_dw": 4, "rk_dl": 0}} if aid == "hx_rk_promo" else None
    assert run_special(aid, pk, st, ps), aid
    assert not run_special(aid, nk, st, ns), aid


def test_special_edges():
    # 排位：只有 420 / 440 的峡谷局算
    assert not run_special("rk_comeback", {"queue": 400}, None, lead_of(-3.0, 1.0))
    assert run_special("rk_comeback", {"queue": 0, "s8": {}}, None,
                       lambda p, rep: (setattr(rep, "match", {"info": {"queueId": 440}}), lead_of(-3.0, 1.0)(p, rep)))
    # 定级之夜：今天有负场 / 换了一天 → 不算
    st = lambda **kw: {"ax2": dict({"rk_day": T.day_of(NOON), "rk_dw": 4, "rk_dl": 0}, **kw)}          # noqa: E731
    assert not run_special("hx_rk_promo", {}, st(rk_dl=1))
    assert not run_special("hx_rk_promo", {}, st(rk_day="2026-12-04"))
    assert not run_special("hx_rk_promo", {"win": False}, st())
    # 没有曲线 / 没有时间线事实 → 不判（不近似）
    assert not run_special("rep_wire", {})
    assert not run_special("rs_lane_bully", {})
    assert not run_special("rs_cs_behind", {})
    # 大乱斗没有分路 / 曲线：峡谷类都不算
    assert not run_special("rs_lane_bully", {"mode": "ARAM", "queue": 450}, None, fx(lane_solo_by_opp=3))
    assert not run_special("rs_throw_1", {"mode": "ARAM", "queue": 450, "win": False}, None, fx(gold_lead=GOLD_5K_3MIN))
    # 龙没了：没有 Live Client 事件（thread None）→ 不算；打野看评分分路也行
    assert not run_special("rs_dragon_gone", {"me": {"pos": "JUNGLE"}, "enemies": [{"tl": {"dragon_steals": 1}}]})
    assert run_special("rs_dragon_gone", {"me": {"role": "JUNGLE"}, "enemies": [{"tl": {"baron_steals": 1}}], "thread": []})
    assert not run_special("rs_dragon_gone", {"me": {"pos": "JUNGLE"}, "allies": [{"tl": {"dragon_steals": 1}}], "thread": []})
    # 宿敌：时间线事实也算；灰屏：死亡时长是估算的 → 不算
    assert run_special("rs_nemesis", {}, None, fx(killed_by_max=5))
    assert not run_special("rs_grey", {"length": 1000, "me": {"deaths": 12}})
    # 一血：时间线的第一个击杀也算
    assert run_special("rs_fb_then", {"win": False, "me": {"deaths": 9}}, None, fx(fb=True))
    # 手比脑快 / 惜技如金：缺任何一项技能次数 → 不判
    assert not run_special("rs_button_mash", {"me": {"s": {"SPELL1_CAST": 900}}})
    assert not run_special("rs_no_ult", {"length": 1500, "me": {"s": {"SPELL1_CAST": 9}}})
    # 未评分（重开）→ 评分类都不算
    assert not run_counter("rs_lucky_win", {"me": {"total": 10.0}, "s8": {"unrated": "remake", "remake": True}})
    assert not run_counter("rs_lucky_win", {"me": {"total": 10.0}, "win": False})
    assert not run_special("rep_score_95", {"me": {"total": 99.0, "afk": True}})
    # 早投：胜负类不算
    assert not run_special("rk_comeback", {"me": {"s": {"GAME_ENDED_IN_EARLY_SURRENDER": 1}}}, None, lead_of(-3.0, 1.0))


def test_streak_specials_read_state():
    assert run_special("rk_streak_3", {}, {"ax2": {"rk_w": 2}})
    assert not run_special("rk_streak_3", {}, {"ax2": {"rk_w": 1}})
    assert not run_special("rk_streak_3", {"win": False}, {"ax2": {"rk_w": 9}})
    assert run_special("rk_streak_8", {"queue": 440}, {"ax2": {"rk_w": 7}})
    assert not run_special("rk_streak_5", {"queue": 450, "mode": "ARAM"}, {"ax2": {"rk_w": 9}})
    assert run_special("rk_clean", {"me": {"deaths": 4}}, {"ax2": {"rk_clean": 9}})
    assert not run_special("rk_clean", {"me": {"deaths": 5}}, {"ax2": {"rk_clean": 9}})
    assert run_special("rs_again_3", {}, {"ax2": {"lane_run": 2}}, fx(lane_solo_by_opp=1))
    assert not run_special("rs_again_3", {}, {"ax2": {"lane_run": 2}}, fx(lane_solo_by_opp=0))
    assert not run_special("rs_again_5", {}, {"ax2": {"lane_run": 3}}, fx(lane_solo_by_opp=1))
    assert run_special("rs_again_5", {}, {"ax2": {"lane_run": 4}}, fx(lane_solo_by_opp=1))
    first = lambda p, rep: setattr(p, "grank", 1) or [setattr(q, "grank", i + 1) for i, q in enumerate(rep.players[:5])]   # noqa: E731
    assert run_special("rep_rise", {}, {"ax2": {"bottom": True}}, first)
    assert not run_special("rep_rise", {}, {"ax2": {"bottom": False}}, first)
    assert not run_special("rep_rise", {"mode": "CHERRY"}, {"ax2": {"bottom": True}}, first)


COUNTERS = {
    "rk_games": (({}, None), ({"queue": 400}, None)),
    "rk_wins": (({}, None), ({"win": False}, None)),
    "rk_mvp": (({"me": {"mvp": True}}, None), ({"me": {"mvp": True}, "queue": 490}, None)),
    "rk_flex5": (({"queue": 440, "party": 5}, None), ({"queue": 420, "party": 5}, None)),
    "rk_lane_win": (({}, fx(lane_total_diff=15.4)), ({}, fx(lane_total_diff=15.0))),
    **{f"rep_dim_{d}": (({"me": {"six": {d: 90}}}, None), ({"me": {"six": {d: 89}}}, None)) for d in X2.DIMS},
    "rs_lucky_win": (({"me": {"total": 14.9}}, None), ({"me": {"total": 15.0}}, None)),        # 显示 4.9 / 5.0
    "rs_first_in": (({}, fx(fight_first=2)), ({"mode": "ARAM", "queue": 450}, fx(fight_first=2))),
    "rs_loss_mvp": (({"win": False, "me": {"mvp": True}}, None), ({"win": True, "me": {"mvp": True}}, None)),
}


@pytest.mark.parametrize("k", sorted(COUNTERS))
def test_counter_true_and_false(k):
    (pk, ps), (nk, ns) = COUNTERS[k]
    assert run_counter(k, pk, ps) >= 1, k
    assert run_counter(k, nk, ns) == 0, k


def test_counter_edges():
    assert run_counter("rs_first_in", {}, fx(fight_first=3)) == 3                      # 一局里几场就记几次
    assert run_counter("rep_dim_map", {"me": {"six": {"map": 95}}, "s8": {"na": ["map"]}}) == 0   # 不适用的维度不算
    assert run_counter("rep_dim_kda", {"me": {"six": {"kda": 95}, "afk": True}}) == 0
    assert run_counter("rk_flex5", {"queue": 440, "party": 4}) == 0
    assert run_counter("rk_games", {"me": {"s": {"GAME_ENDED_IN_EARLY_SURRENDER": 1}}}) == 0


def test_a_broken_predicate_only_skips_itself(monkeypatch):
    p, g, _rep = game()
    p.afx = {"gold_lead": [("x", None)]}                                               # 坏数据：这一条抛错 → 当没达成
    assert X2.SPECIAL["rs_throw_1"](p, g, {}) is False
    out = A.per_game(p, g, {})
    assert out["rk_games"] == 1 and out["rk_wins"] == 1


# ---------------------------------------------------------------- 状态
def test_advance_streaks_and_day():
    st = {}
    seq = [(420, True, 2), (450, False, 9), (440, True, 3), (430, False, 8), (420, True, 4)]
    for q, win, d in seq:
        p, g, _ = game(queue=q, mode="ARAM" if q == 450 else "CLASSIC", win=win, me={"deaths": d})
        st["ax2"] = X2.advance(st, p, g)
    a = st["ax2"]
    assert a["rk_w"] == 3 and a["rk_clean"] == 3                                       # 别的模式的局不打断
    assert (a["rk_day"], a["rk_dw"], a["rk_dl"]) == (T.day_of(NOON), 3, 0)
    p, g, _ = game(win=False, me={"deaths": 5})
    b = X2.advance(st, p, g)
    assert (b["rk_w"], b["rk_clean"], b["rk_dl"]) == (0, 0, 1) and st["ax2"]["rk_w"] == 3     # 纯函数
    p, g, _ = game(t=NOON + 86400)
    assert X2.advance(st, p, g)["rk_dw"] == 1                                         # 新的一天重新数


def test_advance_lane_run_and_bottom():
    st = {}
    for n in (1, 2, None, 1):                                                         # None = 这局判不了（没时间线）：不动
        p, g, rep = game(mode="CLASSIC", queue=400)
        if n is not None:
            p.afx = {"lane_solo_by_opp": n}
        st["ax2"] = X2.advance(st, p, g)
    assert st["ax2"]["lane_run"] == 3
    p, g, _ = game(queue=400)
    p.afx = {"lane_solo_by_opp": 0}
    assert X2.advance(st, p, g)["lane_run"] == 0
    p, g, rep = game(queue=400)
    for i, q in enumerate(rep.players[:5]):
        q.grank = i + 1
    p.grank = 5
    assert X2.advance(st, p, g)["bottom"] is True
    p.grank = 3
    assert X2.advance(st, p, g)["bottom"] is False


def test_advance_ignores_remakes_and_bad_saves():
    st = {"ax2": {"rk_w": "x", "rk_clean": -3, "rk_day": 5, "rk_dw": None, "lane_run": 2.7, "bottom": "yes", "junk": 1}}
    assert X2._ax2(st) == {"rk_w": 0, "rk_clean": 0, "rk_day": "", "rk_dw": 0, "rk_dl": 0, "lane_run": 2, "bottom": False}
    assert X2._ax2({"ax2": [1, 2]})["rk_w"] == 0
    st = {"ax2": {"rk_w": 4, "lane_run": 2}}
    p, g, _ = game(win=False, me={"s": {"GAME_ENDED_IN_EARLY_SURRENDER": 1}})
    p.afx = {"lane_solo_by_opp": 0}
    a = X2.advance(st, p, g)
    assert a["rk_w"] == 4 and a["lane_run"] == 2                                      # 早投：不延续也不清零
    assert X2._ax2({"ax2": {"rk_w": 10 ** 9}})["rk_w"] == X2.CAP


# ---------------------------------------------------------------- score8.ach_facts
@pytest.fixture(scope="module")
def fixture_game():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


def rated(g, timeline=True):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"] if timeline else None})
    P.assign_titles(rep)
    return rep


def test_ach_facts_from_timeline(fixture_game):
    rep = rated(fixture_game)
    keys = {"fights", "fight_first", "fb", "killed_by_max", "lane_solo_by_opp", "lane_cs_diff", "lane_total_diff", "gold_lead"}
    for p in rep.players:
        assert keys <= set(p.afx), p.name
    me = next(p for p in rep.players if p.me)
    foe = next(p for p in rep.players if p.team != me.team and p.role == me.role)
    assert me.afx["lane_cs_diff"] == -foe.afx["lane_cs_diff"]
    assert me.afx["lane_total_diff"] == pytest.approx(-foe.afx["lane_total_diff"])
    assert [d for _t, d in me.afx["gold_lead"]] == [-d for _t, d in foe.afx["gold_lead"]]
    n = me.afx["fights"]
    for team in (100, 200):                                                           # 每场团战每队最多一个"第一个倒下"
        assert sum(p.afx["fight_first"] for p in rep.players if p.team == team) <= n
    assert sum(p.afx["fb"] for p in rep.players) <= 1
    assert X2._lead(rep.ctx) and X2._lead(rep.ctx) == P.curve_of(rep)["lead"]


def test_ach_facts_empty_without_timeline(fixture_game):
    rep = rated(fixture_game, timeline=False)
    assert all(p.afx == {} for p in rep.players)
    me = next(p for p in rep.players if p.me)
    assert not X2.SPECIAL["rs_lane_bully"](me, rep.ctx, {}) and X2._lead(rep.ctx) is None


def test_fights_record_first_death_per_team(fixture_game):
    rep = P.parse(fixture_game["eog"])
    P.attach_match(rep, {"match": fixture_game["match"], "timeline": fixture_game["timeline"]})
    gv = score8.GV(rep, rep.match, rep.timeline)
    assert gv.fights
    for fi in gv.fights:
        assert set(fi["first_dead"]) <= fi["groups"] and fi["first_dead"]


# ---------------------------------------------------------------- 公开战报：惨剧成就受 discord_comments 控制
def roast_rep():
    p, g, rep = game()
    p.unlocked = ["rs_nemesis", "rk_games_3"]
    return p, rep


def ids_in(rep):
    return {it["id"] for it in P._ach_items(rep, "zh")["unl"]}


def test_roast_hidden_when_comments_off():
    p, rep = roast_rep()
    assert ids_in(rep) == {"rs_nemesis", "rk_games_3"}
    P.roast_privacy(rep, {"discord_comments": "off"})
    assert ids_in(rep) == {"rk_games_3"} and P.ach_count(rep) == 1
    assert "老冤家" not in P.ach_text(rep, "zh") and "Old Rival" not in P.ach_text(rep, "en")
    assert "老冤家" not in "".join(P.ach_views(rep, "zh").values())
    P.roast_privacy(rep, None)                                                        # 没给设置：保持上次结果
    assert ids_in(rep) == {"rk_games_3"}
    P.roast_privacy(rep, {"discord_comments": "on"})
    assert ids_in(rep) == {"rs_nemesis", "rk_games_3"}
    P.roast_privacy(rep, {"discord_ai_line": "off"})                                  # 旧键同样生效
    assert ids_in(rep) == {"rk_games_3"}


def test_roast_filter_in_webhook_payloads():
    p, rep = roast_rep()
    g = {"discord_comments": "off", "discord_radar": False}
    s = json.dumps(P.discord_payload(rep, "zh", g=g), ensure_ascii=False)
    assert "老冤家" not in s and "排位征途" in s
    payload, _files = P.webhook_v2(rep, "zh", dict(g, discord_comments="on"))
    assert "老冤家" in json.dumps(payload, ensure_ascii=False)


def test_local_catalog_still_records_roast(tmp_path):
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    p, g, rep = game(me={"tl": {"killed_by": {"pu-e0": 6}}})
    for q in rep.players:
        q.key = q.puuid
    rep.roast_hide = {p.key}
    hof.record(rep)
    assert "rs_nemesis" in hof._me()["ach"] and "rs_nemesis" in p.unlocked


# ---------------------------------------------------------------- 接线
def test_hall_of_fame_records_ranked_games(tmp_path):
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    for gid in (1, 2, 3):
        p, g, rep = game(me={"mvp": True}, t=NOON + gid)
        for q in rep.players:
            q.key = q.puuid
        rep.game_id = gid
        hof.record(rep)
    st = hof._me()
    assert {"rk_games_3", "rk_mvp_3", "rk_streak_3"} <= set(st["ach"])
    assert "rk_wins_10" not in st["ach"] and "rk_streak_5" not in st["ach"]
    assert st["ax2"]["rk_w"] == 3 and st["ax2"]["rk_dw"] == 3
    assert st["counters"]["rk_games"] == 3


def test_no_std_bump_needed():
    # ④b 的计数项全是新的（老存档里都是 0），升级不补记任何一条：难度标准版本不动
    assert S.V == 2
    st = {"counters": {"games": 500, "wins": 250, "mvps": 80}}
    cat = A.build()
    got = [e["id"] for e in cat.entries if e["src"] == "S.5" and st["counters"].get(e["counter"], 0) >= e["need"]]
    assert got == []
