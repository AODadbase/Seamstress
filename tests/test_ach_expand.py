"""主线 3 第 ④a 期新成就（seamstress/ach_expand.py）：大乱斗系列 + 名人堂在等的成就。

- 目录：35 条都在、src S.4、字段（档位 = 原档位、mode / sub / stateless / beyond / 隐藏）和规格表一致，计数项都有来源；
- 只有「以借翻盘 ×3」是长期目标；名人堂 check() 仍然全过；新名字和全部现有名字不撞；
- 每个判定（COUNTERS / SPECIAL / META）至少一条正例一条反例；连胜只数本模式；双远古从 Live Client 事件解析；
- SS币：一局押注 + 单挑净赢 ≥ 1,000 记一次（同一 round 只记一次）；
- 接线：HallOfFame 记一局大乱斗后解锁、st["ax"] 更新；老存档升级时 aram_games_3 走补记通道。
"""
import datetime as dt
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coin_clock import Clock, at  # noqa: E402

from seamstress import ach_expand as X
from seamstress import ach_standard as S
from seamstress import achgen as A
from seamstress import broadcast as B
from seamstress import coins
from seamstress import fame_catalog as F
from seamstress import titles as T
from seamstress.postgame import GameCtx, HallOfFame, PlayerLine, Report, apply_timeline


def local_ts(y, m, d, hh=12, mm=0):
    return time.mktime(dt.datetime(y, m, d, hh, mm).timetuple())


NOON = local_ts(2026, 12, 5, 15)
MIDNIGHT = local_ts(2026, 12, 6, 2)


def pl(key, *, team=100, me=False, party=False, win=True, s=None, tl=None, **kw):
    p = PlayerLine(key=key, name=key, champion=kw.pop("champion", "Gwen"), champion_id=kw.pop("champion_id", 887),
                   team=team, mine=team == 100, me=me, win=win if team == 100 else not win, party=party,
                   s=dict(s or {}), puuid=f"pu-{key}", **kw)
    p.tl.update(tl or {})
    return p


def game(me=None, allies=(), enemies=(), *, mode="ARAM", length=1200, win=True, party=1, peers=None, t=NOON):
    me_p = pl("me", me=True, party=party >= 2, win=win, **dict(me or {}))
    al = [pl(f"a{i}", party=i < party - 1, win=win, **dict(allies[i] if i < len(allies) else {})) for i in range(4)]
    en = [pl(f"e{i}", team=200, win=win, **dict(enemies[i] if i < len(enemies) else {})) for i in range(5)]
    rep = Report(game_id=1, mode=mode, length=length, win=win, players=[me_p] + al + en, t=t)
    if peers is not None:
        rep.peers = set(peers)
    rep.ctx = GameCtx(rep)
    return me_p, rep.ctx, rep


@pytest.fixture(scope="module")
def cat():
    return A.build(A.synthetic_champs(170))


# ---------------------------------------------------------------- 目录
# id → (档位, 隐藏, mode, sub, stateless)；档位按 SPEC §2 标准（范围内预计局数）
WANT = {
    "sp_double_elder": ("gold", False, "general", "rift", True),
    "sp_quadra_deathless": ("prism", False, "general", "", True),
    "hx_double_quadra": ("prism", True, "general", "", True),
    "hx_midnight_quadra": ("prism", True, "general", "", True),
    "hx_double_baron": ("prism", True, "general", "rift", True),
    "coin_round_1k": ("gold", False, "general", "", False),
    "loan_comeback_3": ("prism", True, "general", "", False),
    "fr_sync_20": ("gold", False, "party", "", False),
    "aram_first_win": ("silver", False, "aram", "", False),
    "aram_games_3": ("silver", False, "aram", "", False),
    "aram_kills_20": ("silver", False, "aram", "", False),
    "aram_kills_20_10": ("gold", False, "aram", "", False),
    "aram_ka_40": ("gold", False, "aram", "", True),
    "aram_deathless_w": ("gold", False, "aram", "", True),
    "aram_heal_20k": ("gold", False, "aram", "", False),
    "aram_tank_top": ("gold", False, "aram", "", False),
    "aram_mvp_1": ("silver", False, "aram", "", False),
    "aram_mvp_10": ("gold", False, "aram", "", False),
    "aram_mvp_100": ("prism", False, "aram", "", False),
    "aram_champs_20": ("silver", False, "aram", "", False),
    "aram_champs_60": ("gold", False, "aram", "", False),
    "aram_champs_120": ("prism", False, "aram", "", False),
    "aram_roles": ("gold", False, "aram", "", False),
    "aram_eight_90": ("gold", False, "aram", "", True),
    "aram_quick": ("gold", False, "aram", "", True),
    "aram_penta": ("prism", False, "aram", "", True),
    "aram_streak_5": ("gold", False, "aram", "", False),
    "kiwi_first_win": ("silver", False, "aram", "mayhem", False),
    "kiwi_mvp_10": ("gold", False, "aram", "mayhem", False),
    "kiwi_streak_3": ("silver", False, "aram", "mayhem", False),
    "kiwi_dmg_80k": ("gold", False, "aram", "mayhem", False),
    "kiwi_penta": ("prism", False, "aram", "mayhem", False),
    "hx_aram_pacifist": ("gold", True, "aram", "", True),
    "hx_aram_cold": ("prism", True, "aram", "", True),
    "hx_aram_snowstorm": ("gold", True, "aram", "", True),
}


def test_catalog_has_every_row_with_spec_fields(cat):
    assert set(X.IDS) == set(WANT) and len(X.IDS) == 35
    assert {e["id"] for e in cat.entries if e["src"] == "S.4"} == set(WANT)
    for aid, (rar, hid, mode, sub, sl) in WANT.items():
        e = cat.get(aid)
        assert (e["rarity"], e["rarity0"], e["hidden"], e["mode"], e["sub"], e["stateless"]) == (rar, rar, hid, mode, sub, sl), aid
        assert e["beyond"] == (aid == "loan_comeback_3"), aid
        assert e["zh"] and e["en"] and e["dzh"] and e["den"], aid
    assert cat.get("fr_sync_20")["kind"] == "team" and cat.get("fr_sync_20")["cat"] == "a_friend"
    assert all(cat.get(i)["kind"] == "personal" for i in WANT if i != "fr_sync_20")


def test_new_ids_only_add_and_existing_families_grow_downward(cat):
    assert not set(X.IDS) & set(S.RELABEL)                               # 新的：标签就是原档位，apply 不改
    assert cat.get("aram_games_3")["tier"] == 1 and min(e["need"] for e in cat.entries if e["family"] == "aram") == 3
    lc = sorted((e for e in cat.entries if e["family"] == "loan_comeback"), key=lambda e: e["need"])
    assert [e["id"] for e in lc] == ["loan_comeback", "loan_comeback_3"] and lc[1]["counter"] == "loan_comeback"
    assert cat.get("quadras_20")["need"] == 20 and cat.get("quadras_20")["src"] == "2.0.1"   # 「四杀 20 次」本来就有，不新造


def test_beyond_only_on_leveraged_comeback_x3_and_fame_still_passes(cat):
    assert [e["id"] for e in cat.entries if e["src"] == "S.4" and e["beyond"]] == ["loan_comeback_3"]
    assert X.BEYOND <= S.BEYOND
    assert F.check() == []
    refs = " ".join(c for t in F.TITLES for c in t[4])
    assert "loan_comeback_3" in refs                                      # 2026-12-19 起赌桌之鲨用到它
    bare = [c for t in F.TITLES for c in t[4] if not c.startswith("any(")]
    assert "a:loan_comeback_3" not in bare                               # 只能在任一组里


def test_every_counter_has_a_source(cat):
    src = A.counter_sources()
    for e in cat.entries:
        if e["src"] == "S.4":
            assert e["counter"] in src, e["id"]
    assert set(X.COUNTERS) | set(X.SPECIAL) | set(X.META) <= set(src)
    assert not (set(X.COUNTERS) & (set(T.COUNTERS) | set(T.COUNTERS_V2)))      # 不和已有计数项重名
    assert not (set(X.SPECIAL) | set(X.META)) & (set(T.SPECIAL) | set(T.META) | set(A.H.SPECIAL) | set(A.H.META))


def _all_names(cat):
    rows = [(("fame", t[0]), t[1], t[2]) for t in F.TITLES]
    rows += [(("broadcast", t.id), t.zh, t.en) for t in B.TITLES]
    rows += [(("title", t[0]), t[2], t[3]) for t in T.TITLES + T.HIDDEN + T.PARTY]
    rows += [(("ach", e["family"]), e["zh"], e["en"]) for e in cat.entries if e["src"] != "S.4"]
    return rows


def test_new_names_do_not_collide(cat):
    tiers = {"白银", "黄金", "棱彩", "黑铁", "铂金", "钻石", "宗师", "silver", "gold", "prism", "prismatic", "iron",
             "platinum", "diamond", "grandmaster"}
    taken = {}
    for owner, zh, en in _all_names(cat):
        for n in (zh, en):
            taken.setdefault(n.strip().lower(), set()).add(owner)
    for e in (x for x in cat.entries if x["src"] == "S.4"):
        for n in (e["zh"], e["en"]):
            k = n.strip().lower()
            others = {o for o in taken.get(k, set()) if o != ("ach", e["family"])}
            assert not others, (e["id"], n, others)
            assert k not in tiers


# ---------------------------------------------------------------- 判定：(正例, 反例) 的 game() 参数
SIX_HI = {"kda": 95, "dmg": 92, "tank": 90, "farm": 91, "support": 10, "cc": 0, "map": 0, "survive": 50}
SIX_LO = dict(SIX_HI, farm=89)

SPECIAL = {
    "sp_double_elder": ({"mode": "CLASSIC", "me": {"tl": {"elder_takes": 2}}},
                        {"mode": "CLASSIC", "me": {"tl": {"elder_takes": 1}}}),
    "sp_quadra_deathless": ({"mode": "CLASSIC", "me": {"quadras": 1, "deaths": 0}},
                            {"mode": "CLASSIC", "me": {"quadras": 1, "deaths": 1}}),
    "hx_double_quadra": ({"mode": "CLASSIC", "me": {"quadras": 2}}, {"mode": "CLASSIC", "me": {"quadras": 1, "pentas": 1}}),
    "hx_midnight_quadra": ({"mode": "CLASSIC", "me": {"pentas": 1}, "t": MIDNIGHT},
                           {"mode": "CLASSIC", "me": {"quadras": 1}, "t": NOON}),
    "hx_double_baron": ({"mode": "CLASSIC", "me": {"tl": {"barons": 2}}}, {"mode": "CLASSIC", "me": {"tl": {"barons": 1}}}),
    "aram_ka_40": ({"me": {"kills": 15, "assists": 25}}, {"me": {"kills": 15, "assists": 24}}),
    "aram_deathless_w": ({"me": {"deaths": 0}}, {"me": {"deaths": 0}, "win": False}),
    "aram_eight_90": ({"me": {"six": SIX_HI}}, {"me": {"six": SIX_LO}}),
    "aram_quick": ({"length": 719}, {"length": 720}),
    "aram_penta": ({"me": {"pentas": 1}}, {"me": {"pentas": 1}, "mode": "KIWI"}),
    "kiwi_dmg_80k": ({"mode": "KIWI", "me": {"damage": 80_000}}, {"mode": "KIWI", "me": {"damage": 79_999}}),
    "kiwi_penta": ({"mode": "KIWI", "me": {"pentas": 1}}, {"me": {"pentas": 1}}),
    "hx_aram_pacifist": ({"me": {"kills": 0, "assists": 30}}, {"me": {"kills": 1, "assists": 30}}),
    "hx_aram_cold": ({"length": 900, "me": {"kills": 29}}, {"length": 899, "me": {"kills": 29}}),
    "hx_aram_snowstorm": ({"me": {"spells": [4, 32], "s": {"SUMMON_SPELL2_CAST": 25}}},
                          {"me": {"spells": [32, 4], "s": {"SUMMON_SPELL2_CAST": 25}}}),
}


def run_special(aid, kw, st=None):
    p, g, _rep = game(**kw)
    return bool(X.SPECIAL[aid](p, g, st or {}))


@pytest.mark.parametrize("aid", sorted(SPECIAL))
def test_special_true_and_false(aid):
    pos, neg = SPECIAL[aid]
    assert run_special(aid, pos), aid
    assert not run_special(aid, neg), aid


def test_specials_are_mode_scoped():
    assert not run_special("aram_ka_40", {"mode": "KIWI", "me": {"kills": 20, "assists": 30}})       # 海克斯另算
    assert not run_special("sp_double_elder", {"mode": "ARAM", "me": {"tl": {"elder_takes": 2}}})
    assert not run_special("hx_aram_cold", {"mode": "KIWI", "length": 1200})
    assert run_special("hx_aram_cold", {"length": 1200}) and not run_special("hx_aram_cold", {"length": 1200, "me": {"kills": 30}})
    assert run_special("hx_aram_snowstorm", {"me": {"spells": [32, 4], "s": {"SUMMON_SPELL1_CAST": 25}}})
    assert not run_special("hx_aram_snowstorm", {"me": {"spells": [], "s": {"SUMMON_SPELL1_CAST": 99}}})   # 不知道哪一格 → 不算
    assert run_special("sp_quadra_deathless", {"me": {"pentas": 1, "deaths": 0}})
    assert not run_special("hx_midnight_quadra", {"me": {"quadras": 0}, "t": MIDNIGHT})


def test_streaks_only_count_own_mode():
    assert run_special("aram_streak_5", {}, {"ax": {"aram_w": 4}})
    assert not run_special("aram_streak_5", {}, {"ax": {"aram_w": 3}})
    assert not run_special("aram_streak_5", {"win": False}, {"ax": {"aram_w": 9}})
    assert not run_special("aram_streak_5", {"mode": "KIWI"}, {"ax": {"aram_w": 9}})
    assert run_special("kiwi_streak_3", {"mode": "KIWI"}, {"ax": {"kiwi_w": 2}})
    assert not run_special("kiwi_streak_3", {"mode": "KIWI"}, {"ax": {"kiwi_w": 1, "aram_w": 9}})


def test_advance_keeps_streaks_per_mode():
    st = {}
    for mode, win in (("ARAM", True), ("ARAM", True), ("CLASSIC", False), ("KIWI", True), ("ARAM", True)):
        p, g, _ = game(mode=mode, win=win)
        st["ax"] = X.advance(st, p, g)
    assert st["ax"]["aram_w"] == 3 and st["ax"]["kiwi_w"] == 1                 # 峡谷输一局不打断大乱斗连胜
    p, g, _ = game(win=False, me={"champion_id": 1})
    ax = X.advance(st, p, g)
    assert ax["aram_w"] == 0 and ax["kiwi_w"] == 1
    assert ax["aram_cids"] == [887, 1] and ax["aram_win_cids"] == [887]
    assert st["ax"]["aram_w"] == 3                                              # 纯函数：不改 st


# ---------------------------------------------------------------- COUNTERS
COUNTERS = {
    "aram_wins": ({}, {"win": False}),
    "aram_kills20": ({"me": {"kills": 20}}, {"me": {"kills": 19}}),
    "aram_heal20k": ({"me": {"heal_team": 20_000}}, {"me": {"heal_team": 19_999}}),
    "aram_tank_top": ({"me": {"taken": 50_000}, "enemies": [{"taken": 49_000}]},
                      {"me": {"taken": 50_000}, "enemies": [{"taken": 51_000}]}),
    "aram_mvp": ({"me": {"mvp": True}}, {"me": {"mvp": True}, "mode": "KIWI"}),
    "kiwi_wins": ({"mode": "KIWI"}, {}),
    "kiwi_mvp": ({"mode": "KIWI", "me": {"mvp": True}}, {"mode": "KIWI"}),
    "fr_sync": ({"party": 3, "peers": {"x"}}, {"party": 3, "peers": set()}),
}


@pytest.mark.parametrize("k", sorted(COUNTERS))
def test_counter_true_and_false(k):
    pos, neg = COUNTERS[k]
    if k == "fr_sync":
        from seamstress import friends
        both = {friends.pid("pu-a0"), friends.pid("pu-a1")}
        p, g, _ = game(party=3, peers=both)
        assert X.COUNTERS[k](p, g) == 1
        p, g, _ = game(party=3, peers={friends.pid("pu-a0")})
        assert X.COUNTERS[k](p, g) == 0                                       # 只有 2 人装了
        p, g, _ = game(party=5, peers=both)
        assert X.COUNTERS[k](p, g) == 1                                       # 五排里 3 人装了就算（全员装了的是 fr_squad）
        p, g, _ = game(party=1, peers=both)
        assert X.COUNTERS[k](p, g) == 0
        return
    p, g, _ = game(**pos)
    assert X.COUNTERS[k](p, g) == 1, k
    p, g, _ = game(**neg)
    assert X.COUNTERS[k](p, g) == 0, k
    p, g, _ = game(**dict(pos, mode="CLASSIC"))
    assert X.COUNTERS[k](p, g) == 0, k


def test_tank_top_needs_a_win():
    p, g, _ = game(win=False, me={"taken": 50_000})
    assert X.COUNTERS["aram_tank_top"](p, g) == 0


# ---------------------------------------------------------------- META
def test_meta_aram_champs_and_roles():
    assert X.META["aram_champs"]({"ax": {"aram_cids": [1, 2, "Gwen", 2]}}, {}) == 2                         # 只数 cid；按名字记的不算（避免同一英雄算两次）
    cl = X._classes()
    pick = {}
    for cid, (_name, tag) in sorted(cl.items()):
        pick.setdefault(tag, cid)
    assert set(X.CLASS_TAGS) <= set(pick)
    six = [pick[t] for t in X.CLASS_TAGS]
    assert X.META["aram_roles"]({"ax": {"aram_win_cids": six}}, {}) == 1
    assert X.META["aram_roles"]({"ax": {"aram_win_cids": six[:-1] + ["Gwen"]}}, {}) == 0
    assert X.META["aram_roles"]({}, {}) == 0


def test_meta_round_1k_reads_coins_view():
    assert X.META["coin_round_1k"]({}, {"coins": {"round_1k": 2}}) == 2
    assert X.META["coin_round_1k"]({}, {}) == 0


# ---------------------------------------------------------------- SS币：一局净赢 ≥ 1,000
def mk_coins(tmp_path):
    c = coins.Coins(str(tmp_path / "coins.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.data["balance"] = 1000
    return c


def test_round_net_counts_once_per_round(tmp_path):
    c = mk_coins(tmp_path)
    c.take_stake("r1", "dmg", 300)
    c.take_stake("r1", "tank", 300)
    c.settle_round("r1", {"dmg": 700, "tank": 300})                     # 净 1,000
    c.finish_round("r1")                                                 # 再收尾一次也不重复记
    assert c.meta_view()["round_1k"] == 1
    c.take_stake("r2", "dmg", 300)
    c.settle_round("r2", {"dmg": 999})
    assert c.meta_view()["round_1k"] == 1
    c.take_stake("r3", "dmg", 300)
    c.settle_round("r3", None, void=True)                                # 作废 = 净 0
    assert c.meta_view()["round_1k"] == 1


def test_round_net_adds_bets_and_duels(tmp_path):
    c = mk_coins(tmp_path)
    c.take_stake("r1", "dmg", 300)
    c.duel_stake("r1", "hf_pin", 100)
    c.settle_round("r1", {"dmg": 800}, finish=False)
    assert c.meta_view()["round_1k"] == 0                                # 单挑还没结算
    c.settle_duel("r1", 300, 15)
    assert c.meta_view()["round_1k"] == 1
    c.take_stake("r2", "dmg", 300)
    c.duel_stake("r2", "hf_pin", 100)
    c.settle_round("r2", {"dmg": 1100}, finish=False)
    c.settle_duel("r2", -100, 0)                                         # 押注赢 1,100、单挑输 100 → 净 1,000
    assert c.meta_view()["round_1k"] == 2


def test_round_net_survives_reload(tmp_path):
    c = mk_coins(tmp_path)
    c.take_stake("r1", "dmg", 300)
    c.settle_round("r1", {"dmg": 1200})
    again = coins.Coins(str(tmp_path / "coins.json"), clock=Clock(at(2026, 12, 4, 13)))
    assert again.meta_view()["round_1k"] == 1


# ---------------------------------------------------------------- 双远古：Live Client 事件
def test_elder_takes_from_live_events():
    me = pl("me", me=True)
    mate = pl("a0")
    foe = pl("e0", team=200)
    rep = Report(game_id=7, mode="CLASSIC", length=2000, win=True, players=[me, mate, foe])
    ev = [{"EventName": "DragonKill", "EventTime": 1500, "DragonType": "Elder", "KillerName": "a0", "Assisters": ["me"],
           "Stolen": "False"},
          {"EventName": "DragonKill", "EventTime": 1900, "DragonType": "Elder", "KillerName": "me", "Assisters": [],
           "Stolen": "False"},
          {"EventName": "DragonKill", "EventTime": 900, "DragonType": "Fire", "KillerName": "me", "Assisters": ["a0"],
           "Stolen": "False"}]
    apply_timeline(rep, ev, None)
    assert me.tl["elder_takes"] == 2 and mate.tl["elder_takes"] == 1 and foe.tl["elder_takes"] == 0
    assert me.tl["elders"] == 1 and mate.tl["elders"] == 1
    assert X.SPECIAL["sp_double_elder"](me, rep.ctx, {})
    rep2 = Report(game_id=8, mode="CLASSIC", length=2000, win=True, players=[pl("me", me=True), pl("a0")])
    apply_timeline(rep2, ev[:1] + [dict(ev[1], KillerName="a0", Assisters=[])], None)
    assert rep2.players[0].tl["elder_takes"] == 1 and not X.SPECIAL["sp_double_elder"](rep2.players[0], rep2.ctx, {})


# ---------------------------------------------------------------- 接线
def test_per_game_includes_new_tables():
    p, g, _ = game(me={"kills": 25, "assists": 20, "mvp": True})
    out = A.per_game(p, g, {})
    assert out["aram_wins"] == 1 and out["aram_kills20"] == 1 and out["aram_mvp"] == 1 and out["aram_ka_40"] == 1
    assert "kiwi_wins" not in out
    assert set(A.meta({}, {})) >= set(X.META)


def test_hall_of_fame_records_aram_game(tmp_path):
    hof = HallOfFame(str(tmp_path / "hall_of_fame.json"))
    for gid in (1, 2, 3, 4, 5):
        p, g, rep = game(me={"kills": 20, "assists": 21, "mvp": True}, t=NOON + gid)
        for q in rep.players:
            q.key = q.puuid
        rep.game_id = gid
        hof.record(rep)
    st = hof._me()
    got = set(st["ach"])
    assert {"aram_first_win", "aram_games_3", "aram_kills_20", "aram_ka_40", "aram_mvp_1", "aram_streak_5"} <= got
    assert "aram_mvp_10" not in got and "kiwi_first_win" not in got
    assert st["ax"]["aram_w"] == 5 and st["ax"]["aram_cids"] == [887]
    assert st["counters"]["aram_champs"] == 1


def test_upgrade_backfills_aram_first_tier(tmp_path):
    path = tmp_path / "hall_of_fame.json"
    data = {"v": 2, "std": 1, "games": [], "hidden": {}, "party": {}, "titles": {}, "detail": {},
            "players": {"me#1": {"me": True, "name": "me", "counters": {"games": 40, "aram": 7}, "ach": {}, "hx": {}}}}
    path.write_text(json.dumps(data), encoding="utf-8")
    h = HallOfFame(str(path))
    assert S.V == 2 and "aram_games_3" in h.std_pending() and h.data["std"] == 2
    h.claim_std()
    assert HallOfFame(str(path)).std_pending() == []


def test_review_fixes_remake_and_bad_state():
    from types import SimpleNamespace as NS
    from seamstress import ach_expand as X
    assert X._ax({"ax": {"aram_w": "x", "aram_cids": [1, None, "Ahri", True, 2.5]}}) == \
        {"aram_w": 0, "kiwi_w": 0, "aram_cids": [1, "Ahri"], "aram_win_cids": []}
    assert X.META["aram_champs"]({"ax": {"aram_cids": [1, "Ahri", 2]}}, {}) == 2


def test_rebind_moves_round_net(tmp_path):
    from seamstress import coins as C
    import inspect
    assert 'self.data.get("round_net")' in inspect.getsource(C.Coins.rebind)
