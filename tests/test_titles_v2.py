"""titles.py 2.0.2 扩容（P4a）：每个新 COUNTERS_V2 / SPECIAL / META（含 achgen 的组队 / 按英雄 / 收集计数）
至少一条正例一条反例；B.9 压注计数用 bets.settle 的真实输出；turrets_* 改按推塔数；稀有度三档；
2.0.1 的名人堂文件加载后旧解锁不丢、不批量误解锁。"""
import datetime as dt
import json
import time

import pytest

from seamstress import achgen as A
from seamstress import ach_hidden as H
from seamstress import bets, coins, friends
from seamstress import champs as C
from seamstress import titles as T
from seamstress.postgame import GameCtx, HallOfFame, PlayerLine, Report

POS = T.POSITIONS


def local_ts(y, m, d, hh=12, mm=0):
    return time.mktime(dt.datetime(y, m, d, hh, mm).timetuple())


def pl(key, *, team=100, me=False, party=False, win=True, s=None, tl=None, **kw):
    p = PlayerLine(key=key, name=key, champion=kw.pop("champion", "Gwen"), champion_id=kw.pop("champion_id", 887),
                   team=team, mine=team == 100, me=me, win=win if team == 100 else not win, party=party,
                   s=dict(s or {}), puuid=f"pu-{key}", **kw)
    p.tl.update(tl or {})
    return p


def game(me=None, allies=(), enemies=(), *, mode="CLASSIC", length=1800, win=True, party=1, peers=None, bets_out=None,
         t=0.0, party_titles=(), mates=4):
    """我 + mates 个队友（前 party-1 个是开黑成员）+ 5 个对手；me / allies / enemies 是字段覆盖。"""
    me_p = pl("me", me=True, party=party >= 2, win=win, **dict(me or {}))
    al = []
    for i in range(mates):
        kw = dict(allies[i]) if i < len(allies) else {}
        al.append(pl(f"a{i}", party=i < party - 1, win=win, **kw))
    en = []
    for i in range(5):
        kw = dict(enemies[i]) if i < len(enemies) else {}
        en.append(pl(f"e{i}", team=200, win=win, **kw))
    rep = Report(game_id=1, mode=mode, length=length, win=win, players=[me_p] + al + en,
                 party_titles=list(party_titles), bets=bets_out, t=t)
    if peers is not None:
        rep.peers = set(peers)
    g = GameCtx(rep)
    return me_p, g, rep


def pid(key):
    return friends.pid(f"pu-{key}")


SIX1 = {"kda": 1, "dmg": 1, "tank": 1, "farm": 1, "cc": 1, "vision": 1}


# ---------------------------------------------------------------- COUNTERS_V2：(正例, 反例) 的 game() 参数

def S(**s):
    return {"me": {"s": s}}


CV2 = {
    "magic_dmg": (S(MAGIC_DAMAGE_DEALT_TO_CHAMPIONS=1500), {}),
    "phys_dmg": (S(PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS=1500), {}),
    "truedmg": (S(TRUE_DAMAGE_DEALT_TO_CHAMPIONS=10), {}),
    "shield_team": ({"me": {"shield_team": 900}}, {}),
    "crit1k": (S(LARGEST_CRITICAL_STRIKE=1000), S(LARGEST_CRITICAL_STRIKE=999)),
    "objdmg": (S(TOTAL_DAMAGE_DEALT_TO_OBJECTIVES=5000), {}),
    "dead_sec": (S(TOTAL_TIME_SPENT_DEAD=60), {}),
    "alive20": (S(LONGEST_TIME_SPENT_LIVING=1200), S(LONGEST_TIME_SPENT_LIVING=1199)),
    "spells": (S(SPELL1_CAST=50, SPELL3_CAST=10), {}),
    "ults": (S(SPELL4_CAST=4), S(SPELL1_CAST=40)),
    "summs": (S(SUMMON_SPELL2_CAST=2), {}),
    "invade": (S(NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE=12), {}),
    "lvl18": (S(LEVEL=18), S(LEVEL=17)),
    "rich20k": ({"me": {"gold": 20000}}, {"me": {"gold": 19999}}),
    "csmin8": ({"me": {"cs": 240}}, {"me": {"cs": 240}, "mode": "ARAM"}),
    "kp70": ({"me": {"kills": 7}, "allies": [{"kills": 3}]}, {"me": {"kills": 6}, "allies": [{"kills": 4}]}),
    "share35": ({"me": {"damage": 40000}, "allies": [{"damage": 15000}] * 4},
                {"me": {"damage": 10000}, "allies": [{"damage": 15000}] * 4}),
    "visgame": ({"me": {"vision": 60}}, {"me": {"vision": 59}}),
    "ccgame": ({"me": {"cc": 60}}, {"me": {"cc": 59}}),
    "medic": ({"me": {"heal_team": 15000}}, {"me": {"heal_team": 14999}}),
    "bulwark": ({"me": {"taken": 50000, "mitigated": 30000}}, {"me": {"taken": 50000, "mitigated": 29999}}),
    "top3six": ({"me": {"ranks": dict(SIX1, cc=4, farm=2, vision=3)}}, {"me": {"ranks": dict(SIX1, cc=4, farm=2, vision=3, tank=2)}}),
    "towers3": (S(TURRETS_KILLED=3), S(TURRETS_KILLED=2)),
    "ftower": ({"me": {"tl": {"first_tower": True}}}, {}),
    "heralds": ({"me": {"tl": {"heralds": 1}}}, {}),
    "drakes": ({"me": {"tl": {"drakes": 2}}}, {}),
    "kiwi": ({"mode": "KIWI"}, {"mode": "ARAM"}),
    "ofa": ({"mode": "ONEFORALL"}, {}),
    "nexus": ({"mode": "NEXUSBLITZ"}, {}),
    "swarm": ({"mode": "STRAWBERRY"}, {}),
    "swift": ({"mode": "SWIFTPLAY"}, {}),
    "fr_squad": ({"party": 3, "peers": [pid("a0"), pid("a1")]}, {"party": 3, "peers": [pid("a0")]}),
    "fr_five": ({"party": 5, "peers": [pid(f"a{i}") for i in range(4)]}, {"party": 4, "peers": [pid(f"a{i}") for i in range(3)]}),
    "fr_witness": ({"party": 2, "peers": [pid("a0")], "allies": [{"pentas": 1}]}, {"party": 2, "allies": [{"pentas": 1}]}),
    "fr_gift": ({"party": 2, "peers": [pid("a0")], "me": {"pentas": 1}}, {"party": 2, "peers": [], "me": {"pentas": 1}}),
    "flash_casts": ({"me": {"spells": [14, 4], "s": {"SUMMON_SPELL2_CAST": 7}}}, {"me": {"s": {"SUMMON_SPELL2_CAST": 7}}}),
    "qcast": (S(SPELL1_CAST=3), {}),
    "wcast": (S(SPELL2_CAST=3), {}),
    "ecast": (S(SPELL3_CAST=3), {}),
}
for _t in T.TITLES:
    if f"t_{_t[0]}" in T.COUNTERS_V2:
        CV2[f"t_{_t[0]}"] = ({"me": {"title": _t[0]}}, {"me": {"title": "vibes" if _t[0] != "vibes" else "carry"}})
for _pos in POS:
    CV2[f"role_{_pos}"] = ({"me": {"pos": _pos}}, {"me": {"pos": _pos}, "mode": "ARAM"})
BET_KEYS = {"coin_bets", "coin_won", "coin_both", "coin_perfect", "coin_gain", "coin_bust", "coin_underdog", "coin_refund"}


def test_every_counters_v2_has_a_case():
    assert set(T.COUNTERS_V2) == set(CV2) | BET_KEYS


@pytest.mark.parametrize("name", sorted(CV2))
def test_counters_v2(name):
    pos, neg = CV2[name]
    p, g, _ = game(**pos)
    assert T.COUNTERS_V2[name](p, g) > 0, name
    p, g, _ = game(**neg)
    assert T.COUNTERS_V2[name](p, g) == 0, name


def test_counters_v2_only_for_me_where_party_or_bets():
    p, g, rep = game(party=3, peers=[pid("a0"), pid("a1")])
    mate = rep.players[1]
    assert T.COUNTERS_V2["fr_squad"](p, g) == 1 and T.COUNTERS_V2["fr_squad"](mate, g) == 0
    assert A.per_game(mate, g, {}) == {}


def test_turrets_family_counts_turret_kills_not_damage():
    assert T.ACH_BY_ID["turrets_50"][4] == "turret_kills"
    p, g, _ = game(me={"turrets": 25000, "s": {"TURRETS_KILLED": 0}})
    assert T.COUNTERS["turret_kills"](p, g) == 0 and T.COUNTERS["turrets"](p, g) == 25000
    p, g, _ = game(me={"turrets": 0, "s": {"TURRETS_KILLED": 3}})
    assert T.COUNTERS["turret_kills"](p, g) == 3


# ---------------------------------------------------------------- B.9 压注计数：bets.settle 的真实输出

def bet_game(stakes, top_dmg="me", top_tank="me", mates=3):
    """stakes {key: {dmg,tank,both}}；我方 4 人开黑都装了；返回 (p, g, 结算输出)。"""
    allies = [{"damage": 50000 if top_dmg == f"a{i}" else 10000 + i, "taken": 60000 if top_tank == f"a{i}" else 20000 + i}
              for i in range(mates)]
    me = {"damage": 50000 if top_dmg == "me" else 9000, "taken": 60000 if top_tank == "me" else 19000}
    p, g, rep = game(me=me, allies=allies, party=mates + 1, mates=mates)
    snap = {"round": "r1", "locked": True, "lock_ts": 1, "ts": 2,
            "bets": {pid(k): {"name": k, "dmg": v.get("dmg", 0), "tank": v.get("tank", 0), "both": v.get("both", 0), "ts": 1}
                     for k, v in stakes.items()}}
    out = bets.settle(snap, rep, lambda q: friends.pid(q.puuid))
    rep.bets = out
    return p, g, out


def bc(p, g):
    return {k: T.COUNTERS_V2[k](p, g) for k in sorted(BET_KEYS)}


def test_bet_counters_win_all_three_perfect_and_underdog():
    p, g, out = bet_game({"me": {"dmg": 50, "tank": 20, "both": 10}, "a0": {"dmg": 100, "tank": 30, "both": 20},
                          "a1": {"dmg": 30}})
    c = bc(p, g)
    assert c["coin_bets"] == 3 and c["coin_won"] == 3 and c["coin_both"] == 1 and c["coin_perfect"] == 1
    assert c["coin_gain"] == sum(ln["delta"] for m in out["markets"] for ln in m["lines"] if ln["pid"] == pid("me")) > 0
    assert c["coin_underdog"] >= 1                                     # a0 押 dmg 100 ≥ 我的 2 倍
    assert c["coin_bust"] == 0 and c["coin_refund"] == 0


def test_bet_counters_loss_and_bust():
    p, g, out = bet_game({"me": {"dmg": 300, "tank": 300}, "a0": {"dmg": 300, "tank": 300}}, top_dmg="a0", top_tank="a0")
    c = bc(p, g)
    assert c["coin_bets"] == 2 and c["coin_won"] == 0 and c["coin_perfect"] == 0 and c["coin_gain"] == 0
    assert c["coin_bust"] == 1                                         # −600 ≤ −500


def test_bet_counters_refund_only_when_nobody_called_it():
    # 第一名是没押注的 a2：W 空 → refund、非 void、winners 空 → 算"无人压中全部退还"
    p, g, out = bet_game({"me": {"dmg": 50}, "a0": {"dmg": 40}}, top_dmg="a2")
    assert bc(p, g)["coin_refund"] == 1 and bc(p, g)["coin_bets"] == 1 and bc(p, g)["coin_won"] == 0
    # 只有我一个人押（L 空）→ refund 但我在 winners 里 → 不算
    p, g, out = bet_game({"me": {"dmg": 50}})
    m = out["markets"][0]
    assert m["refund"] and m["winners"] == [pid("me")]
    assert bc(p, g)["coin_refund"] == 0 and bc(p, g)["coin_won"] == 0 and bc(p, g)["coin_bets"] == 1
    # 整局退还（void）→ 不算
    p, g, rep = game(party=2)
    rep.bets = bets.settle({"round": "r", "locked": False, "bets": {pid("me"): {"dmg": 50}, pid("a0"): {"dmg": 50}}},
                           rep, lambda q: friends.pid(q.puuid))
    assert all(m["void"] for m in rep.bets["markets"])
    assert bc(p, g)["coin_refund"] == 0 and bc(p, g)["coin_bets"] == 1


def test_bet_counters_none_and_not_me():
    p, g, _ = game()
    assert set(bc(p, g).values()) == {0}
    p, g, out = bet_game({"me": {"dmg": 50}, "a0": {"dmg": 50}})
    mate = g.all[1]
    assert {k: T.COUNTERS_V2[k](mate, g) for k in BET_KEYS} == dict.fromkeys(BET_KEYS, 0)
    assert T.bet_counts(None, pid("me")) == dict.fromkeys(BET_KEYS, 0)


def test_coin_allin_is_external():
    assert "coin_allin" in T.EXTERNAL and A.counter_sources()["coin_allin"] == "external"


# ---------------------------------------------------------------- SPECIAL（titles + achgen）

NOW = local_ts(2026, 12, 5, 15)       # 周六 15:00
DAY = T.day_of(NOW)


def H_(n, **kw):
    return [dict({"champ": "Gwen", "win": True, "d": 2, "pentas": 0, "mvp": False}, **kw) for _ in range(n)]


SP = {   # name: ((game 参数, st), (game 参数, st))
    "sp_both_crowns": (({"me": {"ranks": dict(SIX1, kda=3)}}, {}), ({"me": {"ranks": dict(SIX1, tank=2)}}, {})),
    "sp_hexagon": (({"me": {"ranks": SIX1}}, {}), ({"me": {"ranks": dict(SIX1, cc=2)}}, {})),
    "sp_all_top3": (({"me": {"ranks": dict.fromkeys(SIX1, 3)}}, {}), ({"me": {"ranks": dict(dict.fromkeys(SIX1, 3), cc=4)}}, {})),
    "sp_all_last": (({"me": {"ranks": dict.fromkeys(SIX1, 10)}}, {}), ({"me": {"ranks": dict(dict.fromkeys(SIX1, 10), cc=9)}}, {})),
    "sp_penta_loss": (({"me": {"pentas": 1}, "win": False}, {}), ({"me": {"pentas": 1}}, {})),
    "sp_penta_steal": (({"me": {"pentas": 1, "damage": 1000}, "allies": [{"damage": 20000}] * 4}, {}),
                       ({"me": {"pentas": 1, "damage": 30000}, "allies": [{"damage": 20000}] * 4}, {})),
    "sp_penta_b2b": (({"me": {"pentas": 1}}, {"hist": H_(1, pentas=1)}), ({"me": {"pentas": 1}}, {"hist": H_(1)})),
    "sp_redemption": (({"me": {"deaths": 0}}, {"hist": H_(1, d=10)}), ({"me": {"deaths": 1}}, {"hist": H_(1, d=10)})),
    "sp_one_trick5": (({}, {"hist": H_(4)}), ({}, {"hist": H_(3) + H_(1, champ="Ahri")})),
    "sp_meta_answer": (({}, {"hist": H_(4)}), ({}, {"hist": H_(3) + H_(1, win=False)})),
    "sp_random10": (({}, {"hist": [{"champ": f"C{i}"} for i in range(9)]}), ({}, {"hist": [{"champ": f"C{i % 8}"} for i in range(9)]})),
    "sp_grinder": (({"t": NOW}, {"days": {DAY: 9}}), ({"t": NOW}, {"days": {DAY: 8}})),
    "sp_weekend15": (({"t": NOW}, {"days": {DAY: 14}}), ({"t": local_ts(2026, 12, 7, 15)}, {"days": {"2026-12-05": 7, "2026-12-06": 7}})),
    "sp_opener": (({"me": {"mvp": True}, "t": NOW}, {"days": {}}), ({"me": {"mvp": True}, "t": NOW}, {"days": {DAY: 1}})),
    "sp_midnight_penta": (({"me": {"pentas": 1}, "t": local_ts(2026, 12, 5, 4, 30)}, {}),
                          ({"me": {"pentas": 1}, "t": local_ts(2026, 12, 5, 5, 0)}, {})),
    "sp_anniversary": (({"t": NOW}, {"since": NOW - 366 * 86400}), ({"t": NOW}, {"since": NOW - 300 * 86400})),
    "sp_no_kill_mvp": (({"me": {"kills": 0, "mvp": True}}, {}), ({"me": {"kills": 1, "mvp": True}}, {})),
    "sp_palindrome": (({"me": {"damage": 12321}}, {}), ({"me": {"damage": 12320}}, {})),
    "sp_round_dmg": (({"me": {"damage": 23000}}, {}), ({"me": {"damage": 9000}}, {})),
    "sp_carried": (({"me": {"deaths": 10}}, {}), ({"me": {"deaths": 10}, "win": False}, {})),
    "sp_dmg_no_kill": (({"me": {"kills": 0, "damage": 30000}}, {}), ({"me": {"kills": 1, "damage": 30000}}, {})),
    "sp_one_army": (({"me": {"taken": 40000, "heal_team": 9000}}, {}), ({"me": {"taken": 40000}}, {})),
    "sp_lighthouse": (({"me": {"vision": 75}}, {}), ({"me": {"vision": 74}}, {})),
    "sp_cs_machine": (({"me": {"cs": 300}}, {}), ({"me": {"cs": 299}}, {})),
    "sp_hour_win": (({"length": 3600}, {}), ({"length": 3600, "win": False}, {})),
    "sp_flawless35": (({"length": 2100, "me": {"deaths": 0}}, {}), ({"length": 2099, "me": {"deaths": 0}}, {})),
    "sp_double_dragon": (({"me": {"tl": {"barons": 1, "elders": 1}}}, {}), ({"me": {"tl": {"barons": 1}}}, {})),
    "sp_double_steal": (({"me": {"tl": {"baron_steals": 1, "dragon_steals": 1}}}, {}), ({"me": {"tl": {"baron_steals": 1}}}, {})),
    "sp_triple_ace": (({"me": {"tl": {"aces": 3}}}, {}), ({"me": {"tl": {"aces": 2}}}, {})),
    "sp_alpha_omega": (({"me": {"pentas": 1, "tl": {"fb": True}}}, {}), ({"me": {"pentas": 1}}, {})),
    "sp_shutout": (({"enemies": [{"kills": 1}] * 3}, {}), ({"enemies": [{"kills": 1}] * 4}, {})),
    "sp_stop_loss": (({}, {"counters": {"cur_lose_streak": 5}}), ({}, {"counters": {"cur_lose_streak": 4}})),
    "sp_fall": (({"win": False}, {"counters": {"cur_win_streak": 8}}), ({"win": False}, {"counters": {"cur_win_streak": 7}})),
    "sp_hof_legend": (({"me": {"new_hidden": ["penta"]}}, {}), ({"me": {"new_hidden": ["so_close"]}}, {})),
    "sp_three_titles": (({"me": {"hidden": ["a", "b", "c"]}}, {}), ({"me": {"hidden": ["a", "b"]}}, {})),
    "sp_five_titles": (({"me": {"hidden": list("abcde")}}, {}), ({"me": {"hidden": list("abcd")}}, {})),
    "sp_mvp_x3": (({"me": {"mvp": True}}, {"hist": H_(2, mvp=True)}), ({"me": {"mvp": True}}, {"hist": H_(1, mvp=True) + H_(1)})),
    "sp_snowman": (({"mode": "ARAM", "me": {"deaths": 0, "kills": 5, "assists": 10}}, {}),
                   ({"mode": "CLASSIC", "me": {"deaths": 0, "kills": 5, "assists": 10}}, {})),
    "fr_crowns": (({"party": 2, "peers": [pid("a0")], "me": {"ranks": dict(SIX1, tank=2)}, "allies": [{"ranks": dict(SIX1, dmg=2)}]}, {}),
                  ({"party": 2, "peers": [], "me": {"ranks": dict(SIX1, tank=2)}, "allies": [{"ranks": dict(SIX1, dmg=2)}]}, {})),
    "pg_days": (({"party": 2, "t": NOW}, {"party_days": ["2026-12-01"]}), ({"party": 2, "t": NOW}, {"party_days": [DAY]})),
}


def test_every_special_has_a_case():
    assert set(T.SPECIAL) | set(A.SPECIAL) == set(SP)


@pytest.mark.parametrize("name", sorted(SP))
def test_special(name):
    fn = T.SPECIAL.get(name) or A.SPECIAL[name]
    (pk, pst), (nk, nst) = SP[name]
    p, g, _ = game(**pk)
    assert fn(p, g, pst) is True or fn(p, g, pst) == 1, name
    p, g, _ = game(**nk)
    assert not fn(p, g, nst), name


# ---------------------------------------------------------------- META（titles + achgen）

def duo(**kw):
    return {"duo": dict({"games": 0, "wins": 0, "days": [], "best_streak": 0, "worst_streak": 0, "pairs": {}, "ptitles": []}, **kw)}


def fr(*duos):
    return {"friends": {f"p{i}": d for i, d in enumerate(duos)}, "wr_me": 0.5}


COINS = {"peak": 1000, "peak_earned": 1000, "music_sec": 36000, "tarot_days": 7, "tarot_run": 7, "launch_run": 7, "fame_bought": 1, "fame_won": 1,
         "fame_hold_days": 7, "loan": {"loans": 1, "clean": 1, "max_hits": 1, "capped": 1, "comeback": 1}}
ROLES = {f"role_{p}": 20 for p in POS}

MT = {   # name: ((st, ctx, 期望), (st, ctx, 期望))
    "role_all": (({"counters": ROLES}, {}, 20), ({"counters": dict(ROLES, role_TOP=3)}, {}, 3)),
    "modes": (({"modes_seen": ["CLASSIC", "ARAM", "PRACTICETOOL"]}, {}, 2), ({"modes_seen": ["TUTORIAL"]}, {}, 0)),
    "sp_champs_won50": (({"champ_wins_set": list(range(50))}, {}, 1), ({"champ_wins_set": list(range(49))}, {}, 0)),
    "sp_all_roles_win": (({"role_wins": dict.fromkeys(POS, 1)}, {}, 1), ({"role_wins": dict.fromkeys(POS[:4], 1)}, {}, 0)),
    "ach_found": (({"ach": {"a": {}, "b": {}}}, {}, 2), ({}, {}, 0)),
    "fr_count": (({}, fr(duo(), duo()), 2), ({}, fr(), 0)),
    "fr_games": (({}, fr(duo(games=3), duo(games=12)), 12), ({}, fr(), 0)),
    "fr_wins": (({}, fr(duo(wins=4)), 4), ({}, fr(duo()), 0)),
    "fr_aff": (({}, fr(duo(games=200, wins=200)), 100), ({}, fr(), 0)),
    "fr_ptitles": (({}, fr(duo(ptitles=["a", "b"])), 2), ({}, fr(duo()), 0)),
    "fr_streak": (({}, fr(duo(best_streak=5)), 5), ({}, fr(duo()), 0)),
    "fr_lstreak": (({}, fr(duo(worst_streak=5)), 5), ({}, fr(duo()), 0)),
    "fr_botlane": (({}, fr(duo(pairs={"BOTTOM+UTILITY": 12, "UTILITY+BOTTOM": 8})), 20), ({}, fr(duo(pairs={"TOP+JUNGLE": 9})), 0)),
    "fr_topjg": (({}, fr(duo(pairs={"JUNGLE+TOP": 20})), 20), ({}, fr(duo(pairs={"MIDDLE+JUNGLE": 9})), 0)),
    "fr_midjg": (({}, fr(duo(pairs={"MIDDLE+JUNGLE": 20})), 20), ({}, fr(duo(pairs={"TOP+JUNGLE": 9})), 0)),
    "fr_visit": (({}, {"friend_views": 1}, 1), ({}, {}, 0)),
    "fr_days": (({}, fr(duo(days=["d1", "d2"])), 2), ({}, fr(duo()), 0)),
    "coin_peak": (({}, {"coins": COINS}, 1000), ({}, {"coins": {}}, 0)),
    "app_music_h": (({}, {"coins": COINS}, 10), ({}, {"coins": {"music_sec": 3599}}, 0)),
    "app_tarot_days": (({}, {"coins": COINS}, 7), ({}, {}, 0)),
    "app_tarot_run": (({}, {"coins": COINS}, 7), ({}, {}, 0)),
    "app_launch_run": (({}, {"coins": COINS}, 7), ({}, {}, 0)),
    "fame_owned": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
    "fame_all": (({}, {"coins": {"fame_bought": coins.FAME_TOTAL}}, 1), ({}, {"coins": COINS}, 0)),
    "fame_duels": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
    "fame_hold_days": (({}, {"coins": COINS}, 7), ({}, {}, 0)),
    "loan_count": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
    "loan_clean": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
    "loan_max": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
    "loan_capped": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
    "loan_comeback": (({}, {"coins": COINS}, 1), ({}, {}, 0)),
}
_CAT = A.synthetic_champs(12)                     # 主标签轮流：1 fighter、2 tank、3 mage …
_OPEN1 = {f"{b}@1": {} for b in C.GENERIC_IDS[:5]}
MT.update({
    "cm_open": (({"ach": _OPEN1}, {}, 1), ({"ach": {f"{b}@1": {} for b in C.GENERIC_IDS[:4]}}, {}, 0)),
    "cm_sig": (({"ach": {"cs_sig@1": {}, "cs_sig@2": {}}}, {}, 2), ({"ach": {"cs_feat@1": {}}}, {}, 0)),
    "cm_secret": (({"ach": {"cs_secret@3": {}}}, {}, 1), ({"ach": {"cs_sig@3": {}}}, {}, 0)),
    **{f"cm_tag_{tag}": (({"ach": {f"champ_games_10@{i + 1}": {}}}, {"champs": _CAT}, 1),
                         ({"ach": {f"champ_games@{i + 1}": {}}}, {"champs": _CAT}, 0)) for i, tag in enumerate(C.TAGS)},
    **{f"ptcat_{c}": (({"party_seen": [t for t, cc in T.PARTY_CAT.items() if cc == c][:2]}, {}, 2),
                      ({"party_seen": [t for t, cc in T.PARTY_CAT.items() if cc != c][:5]}, {}, 0))
       for c in sorted(set(T.PARTY_CAT.values()))},
})


def test_every_meta_has_a_case():
    assert set(T.META) | set(A.META) == set(MT)


@pytest.mark.parametrize("name", sorted(MT))
def test_meta(name):
    fn = T.META.get(name) or A.META[name]
    for st, ctx, want in MT[name]:
        assert fn(st, ctx) == want, name


def test_meta_reads_real_coins_meta_view(tmp_path):
    c = coins.Coins(str(tmp_path / "coins.json"))
    c.welcome()
    c.launch()
    m = A.meta({}, {"coins": c.meta_view()})
    assert m["coin_peak"] == 10 and m["app_launch_run"] == 1 and m["fame_owned"] == 0 and m["loan_comeback"] == 0


def test_loan_comeback_stat_counted_by_coins(tmp_path):
    from coin_clock import Clock, at
    c = coins.Coins(str(tmp_path / "coins.json"), clock=Clock(at(2026, 12, 4, 12)))
    c.data["balance"] = 0
    c.data["peak"] = 1200
    c.take_stake("r1", "dmg", 50, borrow=True)          # 余额 0 → 全部是借款
    assert c.data["loan"]["pending"]
    c.settle_round("r1", {"dmg": 260}, {"dmg": 13})      # 净赢 260 ≥ 5 × 50
    assert c.meta_view()["loan"]["comeback"] == 1
    c.data["balance"] = 0
    c.take_stake("r2", "dmg", 50, borrow=True)
    c.settle_round("r2", {"dmg": 100}, {"dmg": 5})
    assert c.meta_view()["loan"]["comeback"] == 1        # 100 < 250 不算


# ---------------------------------------------------------------- achgen 的每局计数：组队与按英雄

def test_party_counts_every_party_title_counter():
    for t in T.PARTY:
        tid = t[0]
        for n, size in ((2, "duo"), (3, "trio"), (5, "five")):
            p, g, _ = game(party=n, party_titles=[tid])
            c = A.party_counts(p, g)
            assert c[f"ptc:{tid}"] == 1
            assert c.get(f"pts:{tid}:{n}", 0) == (0 if tid in A.PTS_EXCLUDE[size] else 1)
        p, g, _ = game(party=4, party_titles=[tid])
        assert not [k for k in A.party_counts(p, g) if k.startswith("pts:")]   # 四排没有人数变体
        p, g, _ = game(party=2, party_titles=[])
        assert f"ptc:{tid}" not in A.party_counts(p, g)


def test_party_counts_pg_rp_pm():
    p, g, _ = game(party=3, me={"kills": 5, "pentas": 1, "mvp": True, "pos": "TOP", "tl": {"fb": True, "drakes": 1}},
                   allies=[{"kills": 4, "pos": "JUNGLE", "quadras": 1, "tl": {"barons": 1}, "s": {"TURRETS_KILLED": 2}},
                           {"kills": 1, "pos": "UTILITY", "heal_team": 9000}],
                   t=local_ts(2026, 12, 5, 1, 30), length=1800)                    # 周六 01:30 结束 → 周五 01:00 开局
    g.aces[g.my_team] = 2
    c = A.party_counts(p, g)
    assert c["pg_trio"] == 1 and c["pg_trio_w"] == 1 and "pg_duo" not in c
    assert c["pg_kills"] == 10 and c["pg_pentas"] == 1 and c["pg_quadras"] == 1 and c["pg_aces"] == 2
    assert c["pg_fb"] == 1 and c["pg_drakes"] == 1 and c["pg_barons"] == 1 and c["pg_towers"] == 2 and c["pg_mvp"] == 1
    assert c["pg_heal"] == 9000 and c["pg_night"] == 1
    assert "pg_weekend" not in c                                                     # 周六 01:30 仍算周五（07:00 界）
    assert c["rp:top_jungle:g"] == 1 and c["rp:top_jungle:w"] == 1 and c["rp:top_utility:g"] == 1
    assert c["pm:classic:trio"] == 1
    p, g, _ = game(party=3, win=False, me={"pos": "TOP"}, allies=[{"pos": "TOP"}, {"pos": ""}], t=NOW, mode="CHERRY")
    c = A.party_counts(p, g)
    assert c.get("pg_weekend") == 1 and not [k for k in c if k.startswith(("rp:", "pm:", "pg_trio_w"))]
    p, g, _ = game(party=1)
    assert A.party_counts(p, g) == {}
    for base, *_ in A.PG:                                                             # 每个 pg_* 都有来源
        assert base in A.PARTY_COUNTERS or base in A.SPECIAL


def test_party_counts_every_rp_and_pm():
    for a, b in A.RP_PAIRS:
        p, g, _ = game(party=2, me={"pos": b}, allies=[{"pos": a}])
        k = f"rp:{a.lower()}_{b.lower()}"
        assert A.party_counts(p, g)[f"{k}:g"] == 1 and A.party_counts(p, g)[f"{k}:w"] == 1
        p, g, _ = game(party=2, win=False, me={"pos": b}, allies=[{"pos": a}])
        assert f"{k}:w" not in A.party_counts(p, g)
    for mode, (mk, _z, _e, sizes) in A.PM_MODES.items():
        for size, n in (("duo", 2), ("trio", 3), ("five", 5)):
            p, g, _ = game(party=n, mode=mode)
            assert (f"pm:{mk}:{size}" in A.party_counts(p, g)) == (size in sizes)
    p, g, _ = game(party=2, mode="ARURF")
    assert "pm:urf:duo" in A.party_counts(p, g)


FEAT = {
    "fighter": ({"me": {"damage": 40000, "taken": 40000}}, {"me": {"damage": 40000, "taken": 40000}, "win": False}),
    "tank": ({"me": {"taken": 60000, "mitigated": 20000, "cc": 30}}, {"me": {"taken": 60000, "mitigated": 20000, "cc": 29}}),
    "mage": ({"me": {"s": {"MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": 35000}}}, {"me": {"s": {"MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": 34999}}}),
    "assassin": ({"me": {"kills": 12, "deaths": 3}}, {"me": {"kills": 12, "deaths": 4}}),
    "marksman": ({"me": {"damage": 30000, "deaths": 3}, "allies": [{"damage": 17500}] * 4},
                 {"me": {"damage": 20000, "deaths": 3}, "allies": [{"damage": 20000}] * 4}),
    "support": ({"me": {"assists": 20}, "mode": "ARAM"}, {"me": {"assists": 20, "vision": 49}}),
}


@pytest.mark.parametrize("tag", C.TAGS)
def test_champ_feat_rules(tag):
    cid = C.TAGS.index(tag) + 1
    pos, neg = FEAT[tag]
    p, g, _ = game(**dict(pos, me=dict(pos["me"], champion_id=cid)))
    assert A.champ_counts(p, g, {}, _CAT).get("feat") == 1
    p, g, _ = game(**dict(neg, me=dict(neg["me"], champion_id=cid)))
    assert "feat" not in A.champ_counts(p, g, {}, _CAT)


def test_champ_counts_all_keys_and_egg_gating():
    p, g, _ = game(me={"champion_id": 1, "kills": 6, "assists": 5, "deaths": 0, "damage": 1234.4, "mvp": True, "quadras": 1,
                       "pentas": 1, "spells": [4, 7],
                       "s": {"SPELL1_CAST": 1, "SPELL2_CAST": 2, "SPELL3_CAST": 3, "SPELL4_CAST": 4, "SUMMON_SPELL1_CAST": 5}})
    always = lambda p, g, cid: True                                                   # noqa: E731
    c = A.champ_counts(p, g, {"ach": {}}, _CAT, secret_rule=always)
    assert c == {"games": 1, "wins": 1, "kills": 6, "dmg": 1234, "mvps": 1, "deathless": 1, "quadras": 1, "pentas": 1,
                 "s1": 1, "s2": 2, "s3": 3, "s4": 4, "flash": 5}                     # 未开启：彩蛋即使条件满足也不计
    c = A.champ_counts(p, g, {"ach": _OPEN1}, _CAT, secret_rule=always)
    assert c["secret"] == 1
    p, g, _ = game(me={"champion_id": 1, "deaths": 1}, win=False)
    c = A.champ_counts(p, g, {"ach": _OPEN1}, _CAT, secret_rule=lambda *a: False)
    assert c == {"games": 1}
    assert set(C.CHAMP_COUNTERS) == {"games", "wins", "kills", "dmg", "mvps", "deathless", "quadras", "pentas",
                                     "s1", "s2", "s3", "s4", "flash", "feat", "secret"}


def test_per_game_and_meta_helpers():
    p, g, rep = game(party=2, me={"s": {"MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": 100}, "ranks": SIX1}, t=NOW)
    out = A.per_game(p, g, {"days": {}})
    assert out["magic_dmg"] == 100 and out["sp_hexagon"] == 1 and out["pg_duo"] == 1 and out["pg_days"] == 1
    assert out["hx_zero_dmg_win"] == 1 and out["tx_first_collab"] == 1                # P4b：手写判定也走 per_game
    assert set(out) & set(H.IDS) <= set(H.SPECIAL)
    m = A.meta({}, {})
    assert set(m) == set(T.META) | set(A.META) | set(H.META) and set(m.values()) == {0}


# ---------------------------------------------------------------- 数据与三档稀有度

def test_rarity_only_three_tiers():
    assert {T.rarity(t[0]) for t in T.TITLES + T.HIDDEN + T.PARTY} <= {"silver", "gold", "prism"}
    assert {T.rarity(a[0]) for a in T.ACHIEVEMENTS} <= {"silver", "gold", "prism"}
    assert T.rarity("penta") == "prism" and T.rarity("godlike") == "gold" and T.rarity("so_close") == "silver"
    assert T.rarity("legendary") == "prism"                                          # 隐藏称号 id "legendary" 只是 id
    assert T.rarity("games_10") == "silver" and T.rarity("streak_10") == "prism" and T.rarity("champ_games") == "gold"
    assert T.PARTY_RARITY["comeback"] == "prism" and T.PARTY_RARITY["stomped"] == "silver"
    src = open(T.__file__, encoding="utf-8").read()
    assert '"rare"' not in src and '"epic"' not in src


def test_v2_tables_match_spec_ids():
    ids = {a["id"] for a in T.ACH_V2}
    for aid in ("dmg_250k", "games_2000", "turrets_10", "turrets_1000", "grey_36k", "coin_gain_5k", "coin_peak_10k",
                "coin_refund_10", "fame_buy_all", "role_all_20", "role_top_500", "modes_8", "ach_found_3000",
                "tslayer_10", "tvibes_50", "tcarry_10", "tspec_5", "sp_snowman", "fr_midjg"):
        assert aid in ids, aid
    assert T.ACH_FAMILY["coin_gain_5k"] == "coin_gain" and T.ACH_CAT["fr_count_1"] == "a_friend"


# ---------------------------------------------------------------- 2.0.1 存档

def old_hof(tmp_path):
    """2.0.1 形状的 hall_of_fame.json：我玩了 60 局，塔伤害累计很高，已解锁 games_10 / games_50 / 一个 per_champ。"""
    d = {"games": list(range(1, 61)), "hidden": {"penta": {"first": {"t": 1}, "count": 1}}, "party": {}, "titles": {},
         "detail": {},
         "players": {"pu-me": {"name": "me", "me": True,
                               "counters": {"games": 60, "wins": 30, "turrets": 2_000_000, "kills": 500},
                               "champ": {"Gwen": {"cid": 887, "games": 55, "wins": 30}},
                               "ach": {"games_10": {"t": 1}, "games_50": {"t": 2}, "kills_100": {"t": 3},
                                       "champ_games@Gwen": {"t": 4}}}}}
    path = tmp_path / "hall_of_fame.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return str(path)


def test_old_hof_loads_keeps_unlocks_and_no_mass_unlock(tmp_path):
    hof = HallOfFame(old_hof(tmp_path))
    j = hof.to_json()
    me = next(p for p in j["players"] if p["me"])
    a = {x["id"]: x for x in me["achievements"]}
    assert a["games_10"]["unlocked"] and a["games_50"]["unlocked"] and a["kills_100"]["unlocked"]
    assert a["champ_games@887"]["unlocked"]                                            # B.14.0：@名字 → @cid
    assert not a["turrets_50"]["unlocked"] and a["turrets_50"]["count"] == 0          # 塔伤害不再算推塔
    before = {k for k, v in a.items() if v["unlocked"]}
    p, g, rep = game(me={"s": {"TURRETS_KILLED": 1}, "turrets": 9000}, t=NOW)
    for q in rep.players:
        q.key = q.puuid
    rep.game_id = 999
    hof.record(rep)
    me = next(p for p in hof.to_json()["players"] if p["me"])
    after = {x["id"] for x in me["achievements"] if x["unlocked"]}
    assert before <= after                                                             # 旧解锁不丢
    assert not [x for x in after - before if x.startswith("turrets_")]                 # 不批量误解锁
    assert {x["id"]: x for x in me["achievements"]}["turrets_50"]["count"] == 1
    assert not [x for x in me["achievements"] if x["hidden"]]                          # 2.0.1 的隐藏阶梯现在可见


def test_apply_timeline_fills_drakes_heralds_first_tower():
    from seamstress.postgame import apply_timeline
    p, g, rep = game()
    rep.ctx = None
    ev = [{"EventName": "DragonKill", "EventTime": 300, "KillerName": "me", "DragonType": "Fire", "Stolen": "False"},
          {"EventName": "DragonKill", "EventTime": 1500, "KillerName": "me", "DragonType": "Elder", "Stolen": "False"},
          {"EventName": "HeraldKill", "EventTime": 600, "KillerName": "me", "Stolen": "False"},
          {"EventName": "FirstBrick", "EventTime": 280.5, "KillerName": "me"},
          {"EventName": "FirstBrick", "EventTime": 900, "KillerName": "a0"}]
    apply_timeline(rep, ev, [])
    assert p.tl["drakes"] == 1 and p.tl["elders"] == 1 and p.tl["heralds"] == 1
    assert p.tl["first_tower"] is True and p.tl["first_tower_t"] == 280.5
    assert rep.players[1].tl["first_tower"] is False                       # 只认第一次 FirstBrick
    assert T.COUNTERS_V2["ftower"](p, rep.ctx) == 1 and T.COUNTERS_V2["drakes"](p, rep.ctx) == 1
