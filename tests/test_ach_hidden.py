"""P4b 手写隐藏判定（ach_hidden）：65 个 hx_* + 19 个 tx_* 每个一正一反；gate P4a 条件 1–3
（待做集合为空、B.13.3 英文分类名 Title Case、日期类判定的 07:00 / 20:00 / 02:00 / 05:00 边界）；
状态推进 advance()、hist_fields()、timeline 新字段、SS币 META 数据源、英雄彩蛋 secret_rule。"""
import datetime as dt
import time

import pytest

from seamstress import ach_hidden as H
from seamstress import achgen as A
from seamstress import champs as C
from seamstress import coins, friends
from seamstress import titles as T
from seamstress.postgame import GameCtx, PlayerLine, Report, apply_timeline

POS = T.POSITIONS


def ts(y, m, d, hh=15, mm=0):
    return time.mktime(dt.datetime(y, m, d, hh, mm).timetuple())


NOW = ts(2026, 3, 10, 15)              # 周二 15:00 结束；默认时长 30 分钟 → 14:30 开局
TODAY = "2026-03-10"


def pid(key):
    return friends.pid(f"pu-{key}")


def pl(key, *, team=100, me=False, party=False, win=True, s=None, tl=None, **kw):
    p = PlayerLine(key=key, name=key, champion=kw.pop("champion", "Gwen"), champion_id=kw.pop("champion_id", 887),
                   team=team, mine=team == 100, me=me, win=win if team == 100 else not win, party=party,
                   s=dict(s or {}), puuid=f"pu-{key}", **kw)
    p.tl.update(tl or {})
    return p


def G(me=None, allies=(), enemies=(), *, mode="CLASSIC", length=1800, win=True, party=1, t=NOW, st=None, bets_out=None,
      ev=None, multi=None, music_sec=0.0):
    """→ (p, g, st)。我 + 4 个队友（前 party-1 个是开黑成员）+ 5 个对手；ev / multi 是 (t, 击杀者 key, 受害者 key) /
    (t, key, n)，在 Report 上按 key 换成 PlayerLine。"""
    me_p = pl("me", me=True, party=party >= 2, win=win, **dict(me or {}))
    al = [pl(f"a{i}", party=i < party - 1, win=win, **(dict(allies[i]) if i < len(allies) else {})) for i in range(4)]
    en = [pl(f"e{i}", team=200, win=win, **(dict(enemies[i]) if i < len(enemies) else {})) for i in range(5)]
    rep = Report(game_id=1, mode=mode, length=length, win=win, players=[me_p] + al + en, bets=bets_out, t=t,
                 music_sec=music_sec)
    by = {q.key: q for q in rep.players}
    rep.kills_ev = [(tt, by.get(k), by.get(v)) for tt, k, v in (ev or [])]
    rep.multi_ev = [(tt, by[k], n) for tt, k, n in (multi or [])]
    return me_p, GameCtx(rep), dict(st or {})


def S(**s):
    return {"s": s}


def hx(**kw):
    return {"hx": dict({"day": TODAY}, **kw)}


def market(mid, stake, delta, *, won=True, refund=False):
    return {"id": mid, "winners": [pid("me")] if won else [pid("a0")], "refund": refund, "void": False,
            "lines": [{"pid": pid("me"), "stake": stake, "delta": delta, "fee": 0}]}


DAYS_BEFORE = [(dt.date(2026, 3, 10) - dt.timedelta(days=i)).isoformat() for i in range(1, 12)]
KEY2 = "|".join(sorted([pid("me"), pid("a0")]))
STRANGER = "0" * 16

# ---------------------------------------------------------------- 每个判定：(正例, 反例)，都是 () -> (p, g, st)
CASES = {
    # 数值 / 一局
    "hx_date_kd": (lambda: G({"kills": 3, "deaths": 10}), lambda: G({"kills": 3, "deaths": 11})),
    "hx_pi": (lambda: G({"kills": 3, "deaths": 1, "assists": 4}), lambda: G({"kills": 3, "deaths": 1, "assists": 5})),
    "hx_123": (lambda: G({"kills": 1, "deaths": 2, "assists": 3}), lambda: G({"kills": 1, "deaths": 2, "assists": 4})),
    "hx_stairs": (lambda: G({"kills": 9, "deaths": 8, "assists": 7}), lambda: G({"kills": 2, "deaths": 3, "assists": 4})),
    "hx_zero_dmg_win": (lambda: G({"damage": 999}, length=900), lambda: G({"damage": 999}, length=899)),
    "hx_mirror_self": (lambda: G({"kills": 5, "deaths": 2, "assists": 7}, st={"hist": [{"kda": [5, 2, 7]}]}),
                       lambda: G({}, st={"hist": [{"kda": [0, 0, 0]}]})),
    "hx_exact_gold": (lambda: G({"gold": 5000}), lambda: G({"gold": 4000})),
    "hx_cs_66": (lambda: G({"cs": 166}), lambda: G({"cs": 167})),
    "hx_straight": (lambda: G({"damage": 123456.2}), lambda: G({"damage": 12346})),
    "hx_do_no_harm": (lambda: G({"heal_team": 10000, "damage": 9999}), lambda: G({"heal_team": 9999, "damage": 5000})),
    "hx_punching_bag": (lambda: G({"damage": 1000, "taken": 10000}), lambda: G({"damage": 999, "taken": 50000})),
    "hx_kills_40": (lambda: G({"kills": 40}), lambda: G({"kills": 39})),
    "hx_assists_50": (lambda: G({"assists": 50}), lambda: G({"assists": 49})),
    "hx_deaths20_win": (lambda: G({"deaths": 20}), lambda: G({"deaths": 20}, win=False)),
    "hx_dmg_150k": (lambda: G({"damage": 150000}), lambda: G({"damage": 149999})),
    "hx_cs_500": (lambda: G({"cs": 500}), lambda: G({"cs": 499})),
    "hx_vision_200": (lambda: G({"vision": 200}), lambda: G({"vision": 199})),
    "hx_taken_150k": (lambda: G({"taken": 150000}), lambda: G({"taken": 149999})),
    "hx_gold_40k": (lambda: G({"gold": 40000}), lambda: G({"gold": 39999})),
    "hx_crit_3000": (lambda: G(S(LARGEST_CRITICAL_STRIKE=3000)), lambda: G(S(LARGEST_CRITICAL_STRIKE=2999))),
    "hx_shield_50k": (lambda: G({"shield_team": 50000}), lambda: G({"shield_team": 49999})),
    "hx_heal_80k": (lambda: G({"heal_team": 80000}), lambda: G({"heal_team": 79999})),
    "hx_flawless_penta": (lambda: G({"pentas": 1}), lambda: G({"pentas": 1, "deaths": 1})),
    "hx_support_penta": (lambda: G({"pentas": 1, "pos": "UTILITY"}), lambda: G({"pentas": 1, "pos": "BOTTOM"})),
    "hx_debut_penta": (lambda: G({"pentas": 1}, st={"champ_c": {"1": {"games": 9}}}),
                       lambda: G({"pentas": 1}, st={"champ_c": {"887": {"games": 3}}})),
    # timeline
    "hx_stole_lost": (lambda: G({"tl": {"baron_steals": 1}}, win=False), lambda: G({"tl": {"baron_steals": 1}})),
    "hx_elder_heist": (lambda: G({"tl": {"elder_steals": 1}}), lambda: G({"tl": {"dragon_steals": 1, "elders": 1}})),
    "hx_dragonslayer": (lambda: G({"tl": {"drakes": 3, "elders": 1}}), lambda: G({"tl": {"drakes": 3}})),
    "hx_solo_baron": (lambda: G({"tl": {"solo_barons": 1, "barons": 1}}), lambda: G({"tl": {"barons": 1}})),
    "hx_early_brick": (lambda: G({"tl": {"first_tower": True, "first_tower_t": 300.0}}),
                       lambda: G({"tl": {"first_tower": True, "first_tower_t": 300.5}})),
    "hx_auto_only": (lambda: G(S(SPELL1_CAST=4, SPELL2_CAST=3, SPELL3_CAST=3), length=900),
                     lambda: G({}, length=900)),                                        # 读不到释放次数 → 不触发
    "hx_summ_none": (lambda: G(S(SUMMON_SPELL1_CAST=0, SUMMON_SPELL2_CAST=0), length=1200),
                     lambda: G({}, length=1200)),
    "hx_penta_no_ult": (lambda: G({"pentas": 1, "s": {"SPELL4_CAST": 0}}), lambda: G({"pentas": 1, "s": {"SPELL4_CAST": 1}})),
    "hx_blink_blink": (lambda: G({"spells": [4, 14], "s": {"SUMMON_SPELL1_CAST": 12}}),
                       lambda: G({"spells": [4, 14], "s": {"SUMMON_SPELL1_CAST": 11}})),
    "hx_give_take": (lambda: G({"tl": {"fb": True, "second_victim": True}}), lambda: G({"tl": {"fb": True}})),
    "hx_back_from_dead": (lambda: G({"kills": 6, "deaths": 4, "assists": 6, "tl": {"early_deaths": 4}}),
                          lambda: G({"kills": 6, "deaths": 4, "assists": 6, "tl": {"early_deaths": 4}}, win=False)),
    "hx_blitzed": (lambda: G({}, length=899, win=False),
                   lambda: G(S(GAME_ENDED_IN_EARLY_SURRENDER=1), length=210, win=False)),   # 提前投降重开不算
    "hx_ninety": (lambda: G({}, length=4500), lambda: G({}, length=4499)),
    # 历史
    "hx_one_trick10": (lambda: G({}, st={"hist": [{"champ": "Gwen"}] * 9}),
                       lambda: G({}, st={"hist": [{"champ": "Ahri"}] + [{"champ": "Gwen"}] * 8})),
    "hx_mvp5_row": (lambda: G({"mvp": True}, st={"hist": [{"mvp": True}] * 4}),
                    lambda: G({"mvp": True}, st={"hist": [{"mvp": False}] + [{"mvp": True}] * 3})),
    "hx_streak_20": (lambda: G({}, st={"counters": {"cur_win_streak": 19}}), lambda: G({}, st={"counters": {"cur_win_streak": 18}})),
    "hx_lstreak_10": (lambda: G({}, win=False, st={"counters": {"cur_lose_streak": 9}}),
                      lambda: G({}, win=False, st={"counters": {"cur_lose_streak": 8}})),
    "hx_tide_turns": (lambda: G({}, st={"counters": {"cur_lose_streak": 10}}), lambda: G({}, st={"counters": {"cur_lose_streak": 9}})),
    "hx_five_roles_day": (lambda: G({"pos": "UTILITY"}, st=hx(roles=list(POS[:4]))),
                          lambda: G({"pos": "UTILITY"}, st={"hx": {"day": DAYS_BEFORE[0], "roles": list(POS[:4])}})),
    "hx_beginners_luck": (lambda: G({}, st={"champ_c": {"887": {"games": 2, "wins": 2}}}),
                          lambda: G({}, st={"champ_c": {"887": {"games": 2, "wins": 1}}})),
    "hx_revenge": (lambda: G({}, st={"hist": [{"win": False, "enemy_pids": [pid("e2")]}]}),
                   lambda: G({}, st={"hist": [{"win": True, "enemy_pids": [pid("e2")]}]})),
    "hx_you_again": (lambda: G({}, st={"hist": [{"ally_pids": [pid("a1")]}]}),
                     lambda: G({}, party=3, st={"hist": [{"ally_pids": [pid("a1")]}]})),     # a1 这局是开黑成员，不是路人
    "hx_fifteen_day": (lambda: G({}, st=hx(n=14)), lambda: G({}, st=hx(n=13))),
    "hx_seven_for_seven": (lambda: G({}, st={"hx": {"day": TODAY, "win_days": DAYS_BEFORE[:6]}}),
                           lambda: G({}, st={"hx": {"day": TODAY, "win_days": DAYS_BEFORE[:5] + DAYS_BEFORE[6:7]}})),
    # 日历
    "hx_new_year": (lambda: G({}, t=ts(2027, 1, 1)), lambda: G({}, t=ts(2027, 1, 2))),
    "hx_halloween": (lambda: G({}, t=ts(2026, 10, 31, 18, 0)), lambda: G({}, t=ts(2026, 10, 31, 17, 59))),
    "hx_christmas": (lambda: G({}, t=ts(2026, 12, 25), st={"hx": {"day": "2026-12-25", "n": 2}}),
                     lambda: G({}, t=ts(2026, 12, 25), st={"hx": {"day": "2026-12-25", "n": 1}})),
    "hx_spring_eve": (lambda: G({}, t=ts(2027, 2, 5, 20, 30)), lambda: G({}, t=ts(2027, 2, 5, 20, 29))),
    "hx_friday13": (lambda: G({}, t=ts(2026, 11, 13)), lambda: G({"deaths": 1}, t=ts(2026, 11, 13))),
    "hx_sunrise": (lambda: G({}, t=ts(2026, 3, 10, 5, 0)), lambda: G({}, t=ts(2026, 3, 10, 6, 31))),
    "hx_lunch": (lambda: G({}, t=ts(2026, 3, 10, 12, 30)), lambda: G({}, t=ts(2026, 3, 10, 12, 29))),
    "hx_leap_day": (lambda: G({}, t=ts(2028, 2, 29)), lambda: G({}, t=ts(2028, 3, 1))),
    # 物品
    "hx_six_same": (lambda: G({"items": [3031] * 6 + [3340]}), lambda: G({"items": [3031] * 5 + [3036, 3340]})),
    "hx_barefoot": (lambda: G({"items": [3031, 3036, 3072, 3094, 3046, 6672, 3340]}, length=1500),
                    lambda: G({"items": [3031, 3036, 3072, 3094, 3046, 3006, 3340]}, length=1500)),
    # SS币（每局，从 rep.bets）
    "hx_long_shot": (lambda: G({}, bets_out={"markets": [market("both", 10, 30)]}),
                     lambda: G({}, bets_out={"markets": [market("both", 20, 30)]})),
    "hx_net_zero": (lambda: G({}, bets_out={"markets": [market("dmg", 10, 10), market("tank", 10, -10, won=False),
                                                       market("both", 10, 0)]}),
                    lambda: G({}, bets_out={"markets": [market("dmg", 10, 10), market("tank", 10, -10, won=False),
                                                       market("both", 10, 0, refund=True)]})),
    # B.13.7
    "tx_ten_day_pact": (lambda: G({}, party=2, st={"hx": {"day": TODAY, "pact": {pid("a0"): DAYS_BEFORE[:9]}}}),
                        lambda: G({}, party=2, st={"hx": {"day": TODAY, "pact": {pid("a0"): DAYS_BEFORE[:8]}}})),
    "tx_every_lane": (lambda: G({"pos": "TOP"}, [{"pos": q} for q in POS[1:]], party=5),
                      lambda: G({"pos": "TOP"}, [{"pos": q} for q in POS[1:4]] + [{"pos": ""}], party=5)),
    "tx_two_pentas_night": (lambda: G({"pentas": 1}, party=2, st=hx(pentas=[pid("a3")])),
                            lambda: G({"pentas": 1}, party=2, st={"hx": {"day": DAYS_BEFORE[0], "pentas": [pid("a3")]}})),
    "tx_rotating_captain": (lambda: G({"mvp": True}, party=2, st=hx(mvps=[pid("a0"), pid("a3")])),
                            lambda: G({"mvp": True}, party=2, st=hx(mvps=[pid("a3")]))),
    "tx_first_collab": (lambda: G({}, party=2, st=hx(met=[pid("a3")])), lambda: G({}, party=2, st=hx(met=[pid("a0")]))),
    "tx_all_friends_day": (lambda: G({}, party=2, st=hx(friends=["x1", "x2", "x3"])),
                           lambda: G({}, party=2, st=hx(friends=["x1", "x2"]))),
    "tx_convoy8": (lambda: G({}, party=2, st=hx(convoy={"key": KEY2, "w": 7, "l": 0})),
                   lambda: G({}, party=2, st=hx(convoy={"key": KEY2, "w": 6, "l": 0}))),
    "tx_map_control": (lambda: G({"tl": {"barons": 1, "drakes": 2}}, [{"tl": {"elders": 1, "heralds": 1, "drakes": 2}}], party=2),
                       lambda: G({"tl": {"barons": 1, "drakes": 2}}, [{"tl": {"elders": 1, "heralds": 1, "drakes": 1}}], party=2)),
    "tx_valentine": (lambda: G({}, party=2, t=ts(2027, 2, 14)), lambda: G({}, party=3, t=ts(2027, 2, 14))),
    "tx_copy_paste": (lambda: G({"kills": 2, "deaths": 1, "assists": 3}, [{"kills": 2, "deaths": 1, "assists": 3}] * 4, party=5),
                      lambda: G({"kills": 2, "deaths": 1, "assists": 3}, [{"kills": 2, "deaths": 1, "assists": 3}] * 3
                                + [{"kills": 2, "deaths": 1, "assists": 4}], party=5)),
    "tx_golden_five": (lambda: G({}, party=5), lambda: G({}, party=5, win=False)),
    "tx_penta_interrupted": (lambda: G({}, party=2, multi=[(100.0, "a0", 4)], ev=[(100.0, "a0", "e0"), (110.0, "me", "e1")]),
                             lambda: G({}, party=2, multi=[(100.0, "a0", 4)], ev=[(100.0, "a0", "e0"), (110.5, "me", "e1")])),
    "tx_five_supports": (lambda: G({"champion_id": 1}, [{"champion_id": 1}] * 4, party=5),
                         lambda: G({"champion_id": 1}, [{"champion_id": 1}] * 3 + [{"champion_id": 2}], party=5)),
    "tx_five_marksmen": (lambda: G({"champion_id": 2}, [{"champion_id": 2}] * 4, party=5),
                         lambda: G({"champion_id": 2}, [{"champion_id": 2}] * 4, party=4)),
    "tx_misery_convoy": (lambda: G({}, party=2, win=False, st=hx(convoy={"key": KEY2, "w": 0, "l": 9})),
                         lambda: G({}, party=2, win=False, st=hx(convoy={"key": KEY2 + "x", "w": 0, "l": 9}))),
    "tx_all_nighter": (lambda: G({}, party=5, t=ts(2026, 3, 10, 2, 30)), lambda: G({}, party=5, t=ts(2026, 3, 10, 2, 29))),
    "tx_marathon_session": (lambda: G({}, party=2, st=hx(party_n=14)), lambda: G({}, st=hx(party_n=14))),
    "tx_avengers": (lambda: G({}, party=2, ev=[e for i in range(5) for e in ((100.0 * i, f"e{i}", "a0"), (100.0 * i + 10, "me", f"e{i}"))]),
                    lambda: G({}, party=2, ev=[e for i in range(4) for e in ((100.0 * i, f"e{i}", "a0"), (100.0 * i + 10, "me", f"e{i}"))]
                              + [(400.0, "e4", "a0"), (411.0, "me", "e4")])),             # 第 5 次晚了 1 秒
}

META_CASES = {   # (正例 ctx, 反例 ctx)
    "hx_music_5h": ({"coins": {"music_today_sec": 18000}}, {"coins": {"music_today_sec": 17999, "music_sec": 90000}}),
    "hx_fated": ({"coins": {"tarot_fated": 1}}, {"coins": {"tarot_fated": 0, "tarot_run": 3}}),
    "hx_midnight_tarot": ({"coins": {"tarot_midnight": 1}}, {"coins": {"tarot_days": 5}}),
    "hx_rags_riches": ({"coins": {"rags": 1}}, {"coins": {"rags": 0, "peak": 5000}}),
    "tx_hundred_days": ({"friends": {"f": {"duo": {"days": [str(i) for i in range(100)]}}}},
                        {"friends": {"f": {"duo": {"days": [str(i) for i in range(99)]}}}}),
}

ROLES_CAT = C.Catalog([{"id": 1, "alias": "Sona", "name": "Sona", "roles": ["support"]},
                       {"id": 2, "alias": "Jinx", "name": "Jinx", "roles": ["marksman"]}])


@pytest.fixture(autouse=True)
def _champ_catalog(monkeypatch):
    monkeypatch.setitem(H._CFG, "champs", ROLES_CAT)


# ---------------------------------------------------------------- 覆盖：84 个，一正一反
def test_every_hidden_id_has_a_check_and_a_case():
    assert len(H.HX) == 65 and len(H.TX) == 19 and len(H.IDS) == 84
    assert set(H.SPECIAL).isdisjoint(H.META) and set(H.SPECIAL) | set(H.META) == set(H.IDS) == set(H.CHECKS)
    assert set(CASES) == set(H.SPECIAL) and set(META_CASES) == set(H.META)
    assert not set(H.IDS) & T.RESERVED                                    # 推迟的 11 个只在 RESERVED
    assert {t for t in T.RESERVED_TX} & set(H.IDS) == set() and len(T.RESERVED_TX) == 11


@pytest.mark.parametrize("aid", sorted(CASES))
def test_special_positive_and_negative(aid):
    pos, neg = CASES[aid]
    assert H.SPECIAL[aid](*pos()), f"{aid} 正例没有触发"
    assert not H.SPECIAL[aid](*neg()), f"{aid} 反例误触发"


@pytest.mark.parametrize("aid", sorted(META_CASES))
def test_meta_positive_and_negative(aid):
    pos, neg = META_CASES[aid]
    assert H.META[aid]({}, pos) == 1 and H.META[aid]({}, neg) == 0
    assert A.meta({}, pos)[aid] == 1


@pytest.mark.parametrize("aid", sorted(CASES))
def test_special_runs_through_per_game(aid):
    p, g, st = CASES[aid][0]()
    assert A.per_game(p, g, st).get(aid) == 1
    teammate = next(q for q in g.all if not q.me)
    assert aid not in A.per_game(teammate, g, st)                                     # 只对"我"


def test_missing_stats_never_trigger():
    """默认空局（读不到任何统计）只会触发少数"什么都不做也成立"的条件，且都不是要原始统计项的那些。"""
    p, g, st = G({}, length=0, win=False)
    fired = {k for k, fn in H.SPECIAL.items() if fn(p, g, st)}
    assert not fired & {"hx_auto_only", "hx_summ_none", "hx_penta_no_ult", "hx_crit_3000", "hx_blitzed", "hx_barefoot"}


# ---------------------------------------------------------------- gate P4a 条件 1：counter_sources 里不再有 P4b
def test_no_pending_p4b_counters():
    src = A.counter_sources()
    assert "P4b" not in set(src.values())
    assert all(src[i] == H.CHECKS[i][0] for i in H.IDS)
    cat = A.build(A.synthetic_champs(3))
    assert all(cat.get(i)["counter"] == i and cat.get(i)["need"] == 1 for i in H.IDS)


# ---------------------------------------------------------------- gate P4a 条件 2：B.13.3 英文分类名 Title Case
def test_b13_3_category_names_title_case():
    want = {"pflow": "Game Flow", "pkill": "Kills", "pdmg": "Damage / Tank / Heal", "plife": "Survival",
            "pmode": "Lineup / Mode", "pfun": "Just for Fun", "pfarm": "Economy / Vision", "pobj": "Objectives"}
    cat = A.build()
    for c, en in want.items():
        assert T.CATEGORY_NAMES[c][1] == en
        assert [cat.get(f"ptc_{c}_{n}")["en"] for n in (25, 50, 75, 100)] == [f"{en} Collection {r}" for r in ("I", "II", "III", "IV")]
    import re
    small = {"for", "of", "the", "a", "an", "and", "or", "in", "on", "to"}
    for e in cat.entries:
        if e["src"] == "B.13.3":
            words = [w for w in re.findall(r"[A-Za-z]+", e["en"]) if w.lower() not in small]
            assert all(w[0].isupper() for w in words), e["en"]


# ---------------------------------------------------------------- gate P4a 条件 3：日期类边界（07:00 / 20:00 / 02:00 / 05:00）
def at_start(y, m, d, hh, mm, **kw):
    """开局时间 = 结束 − 时长：给定开局时刻，按 30 分钟时长倒推结束时间。"""
    return G(t=ts(y, m, d, hh, mm) + 1800, length=1800, **kw)


@pytest.mark.parametrize("start, ok", [
    ((2027, 2, 14, 6, 59), False),        # 2 月 14 日 06:59 开局 → 仍是 2 月 13 日（07:00 界）
    ((2027, 2, 14, 7, 0), True),
    ((2027, 2, 15, 6, 59), True),         # 2 月 15 日 06:59 开局 → 仍是 2 月 14 日
    ((2027, 2, 15, 7, 0), False),
])
def test_valentine_boundary(start, ok):
    assert bool(H.SPECIAL["tx_valentine"](*at_start(*start, me={}, party=2))) is ok


@pytest.mark.parametrize("start, ok", [
    ((2027, 2, 5, 19, 59), False),        # 除夕 19:59
    ((2027, 2, 5, 20, 0), True),          # 除夕 20:00
    ((2027, 2, 6, 6, 59), True),          # 次日 06:59 仍是除夕
    ((2027, 2, 6, 7, 0), False),          # 次日 07:00 换日
    ((2027, 2, 5, 6, 59), False),         # 除夕当天 07:00 之前 = 前一天
    ((2026, 2, 16, 21, 0), False),        # 表外年份（2026）不触发
])
def test_spring_eve_boundary(start, ok):
    assert bool(H.SPECIAL["hx_spring_eve"](*at_start(*start))) is ok


def test_lunar_eve_table():
    assert sorted(H.LUNAR_EVE) == list(range(2027, 2037))
    for y, d in H.LUNAR_EVE.items():
        day = dt.date.fromisoformat(d)
        assert day.year == y and dt.date(y, 1, 20) <= day <= dt.date(y, 2, 19)
    assert H.LUNAR_EVE[2027] == "2027-02-05" and H.LUNAR_EVE[2036] == "2036-01-27"


@pytest.mark.parametrize("start, ok", [
    ((2026, 3, 10, 1, 59), False), ((2026, 3, 10, 2, 0), True),
    ((2026, 3, 10, 4, 59), True), ((2026, 3, 10, 5, 0), False),
])
def test_all_nighter_boundary(start, ok):
    assert bool(H.SPECIAL["tx_all_nighter"](*at_start(*start, party=5))) is ok


def test_all_nighter_uses_start_not_end():
    p, g, st = G(party=5, t=ts(2026, 3, 10, 5, 20), length=3600)        # 04:20 开局、05:20 结束 → 算
    assert H.SPECIAL["tx_all_nighter"](p, g, st)
    p, g, st = G(party=5, t=ts(2026, 3, 10, 2, 20), length=1800)        # 01:50 开局、02:20 结束 → 不算
    assert not H.SPECIAL["tx_all_nighter"](p, g, st)


def _play(st, n, start, party=2, step=600):
    """从 start（开局时刻）起每 step 秒开一局（30 分钟），连打 n 局，把 hx 状态推进；返回最后一局的 (p, g, st)。"""
    t0 = ts(*start)
    for i in range(n):
        p, g, _ = G(party=party, t=t0 + i * step + 1800, length=1800)
        st = dict(st, hx=H.advance(st, p, g))
    return st


@pytest.mark.parametrize("last_start, ok", [
    ((2026, 3, 11, 6, 59), True),        # 第 15 局次日 06:59 开局：仍是同一个 07:00 日
    ((2026, 3, 11, 7, 0), False),        # 07:00 开局：换日，从 1 开始数
])
def test_marathon_session_boundary(last_start, ok):
    st = _play({}, 14, (2026, 3, 11, 4, 0), step=60)          # 04:00 起 14 局（同属 3 月 10 日）
    assert st["hx"]["day"] == "2026-03-10" and st["hx"]["party_n"] == 14
    p, g, _ = at_start(*last_start, party=2)
    assert bool(H.SPECIAL["tx_marathon_session"](p, g, st)) is ok


def test_marathon_counts_only_party_games():
    st = _play({}, 14, (2026, 3, 10, 8, 0), party=1)
    p, g, _ = G(party=2, t=ts(2026, 3, 10, 20, 0))
    assert st["hx"]["n"] == 14 and st["hx"]["party_n"] == 0 and not H.SPECIAL["tx_marathon_session"](p, g, st)
    assert H.SPECIAL["hx_fifteen_day"](p, g, st)                                       # 一日十五局不分是否组队


@pytest.mark.parametrize("start, ok", [((2027, 1, 1, 6, 59), False), ((2027, 1, 1, 7, 0), True),
                                       ((2027, 1, 2, 6, 59), True), ((2027, 1, 2, 7, 0), False)])
def test_new_year_boundary(start, ok):
    assert bool(H.SPECIAL["hx_new_year"](*at_start(*start))) is ok


def test_date_kd_uses_game_day():
    # 12 月 5 日 03:00 开局 → 仍是 12 月 4 日：12/4 成立，12/5 不成立
    assert H.SPECIAL["hx_date_kd"](*at_start(2026, 12, 5, 3, 0, me={"kills": 12, "deaths": 4}))
    assert not H.SPECIAL["hx_date_kd"](*at_start(2026, 12, 5, 3, 0, me={"kills": 12, "deaths": 5}))


# ---------------------------------------------------------------- advance / hist_fields（P4c 接线用）
def test_advance_day_roll_and_bounds():
    st = _play({}, 3, (2026, 3, 10, 22, 0), party=2)
    h = st["hx"]
    assert h["day"] == "2026-03-10" and h["n"] == 3 and h["party_n"] == 3 and h["met"] == [pid("a0")]
    assert h["friends"] == [pid("a0")] and h["pact"] == {pid("a0"): ["2026-03-10"]} and h["win_days"] == ["2026-03-10"]
    assert h["convoy"] == {"key": KEY2, "w": 3, "l": 0}
    p, g, _ = G(party=2, win=False, t=ts(2026, 3, 11, 9, 0))
    h = H.advance(st, p, g)
    assert h["day"] == "2026-03-11" and h["n"] == 1 and h["friends"] == [pid("a0")] and h["convoy"]["w"] == 0
    assert h["convoy"]["l"] == 1 and h["win_days"] == ["2026-03-10"]
    big = {"hx": {"day": TODAY, "pact": {f"p{i}": [TODAY] for i in range(200)}, "met": [f"m{i}" for i in range(1500)],
                  "win_days": DAYS_BEFORE}}
    p, g, _ = G(party=2)
    h = H.advance(big, p, g)
    assert len(h["pact"]) <= H.HX_PACT_MAX and pid("a0") in h["pact"] and len(h["met"]) <= H.HX_MET_MAX
    assert len(h["win_days"]) == 7 and h["win_days"][-1] == TODAY
    assert big["hx"]["met"][-1] == "m1499" and len(big["hx"]["pact"]) == 200                # 纯函数：不改输入


def test_advance_sequences_trigger_streak_checks():
    st = {}
    for i in range(7):                                        # 7 局同一车队连胜 → 第 8 局触发
        p, g, _ = G(party=2, t=NOW + i * 3600)
        assert not H.SPECIAL["tx_convoy8"](p, g, st)
        st = dict(st, hx=H.advance(st, p, g))
    p, g, _ = G(party=2, t=NOW + 8 * 3600)
    assert H.SPECIAL["tx_convoy8"](p, g, st)
    p, g, _ = G(party=3, t=NOW + 8 * 3600)                    # 换了一组人 → 不算
    assert not H.SPECIAL["tx_convoy8"](p, g, st)
    st = {}
    for i in range(7):                                        # 连续 7 天每天赢一局
        p, g, _ = G(t=ts(2026, 3, 1 + i))
        if i == 6:
            assert H.SPECIAL["hx_seven_for_seven"](p, g, st)
        st = dict(st, hx=H.advance(st, p, g))
    st = {}
    for i, pos in enumerate(POS):                             # 一天五个位置
        p, g, _ = G({"pos": pos}, t=NOW + i * 60)
        assert bool(H.SPECIAL["hx_five_roles_day"](p, g, st)) is (i == 4)
        st = dict(st, hx=H.advance(st, p, g))


def test_hist_fields_store_pids_not_puuids():
    p, g, _ = G({"kills": 4, "deaths": 2, "assists": 9}, party=2)
    f = H.hist_fields(p, g)
    assert f["kda"] == [4, 2, 9] and f["enemy_pids"] == sorted(pid(f"e{i}") for i in range(5))
    assert f["ally_pids"] == sorted(pid(f"a{i}") for i in (1, 2, 3))                  # a0 是开黑成员，不是路人
    assert "pu-" not in repr(f) and "pu-" not in repr(H.advance({}, p, g))


# ---------------------------------------------------------------- timeline 新字段（postgame.apply_timeline）
def test_timeline_feeds_hidden_checks():
    p, g, st = G(party=2)
    rep = g._rep
    rep.ctx = g
    me, a0 = rep.players[0], rep.players[1]
    ev = [{"EventName": "ChampionKill", "EventTime": 100, "KillerName": "me", "VictimName": "e0", "Assisters": []},
          {"EventName": "FirstBlood", "EventTime": 100, "Recipient": "me"},
          {"EventName": "ChampionKill", "EventTime": 130, "KillerName": "e0", "VictimName": "me", "Assisters": []},
          {"EventName": "ChampionKill", "EventTime": 610, "KillerName": "e1", "VictimName": "me", "Assisters": []},
          {"EventName": "Multikill", "EventTime": 700, "KillerName": "a0", "KillStreak": 4},
          {"EventName": "BaronKill", "EventTime": 1300, "KillerName": "me", "Stolen": "True", "Assisters": []},
          {"EventName": "DragonKill", "EventTime": 1500, "KillerName": "me", "DragonType": "Elder", "Stolen": "True",
           "Assisters": ["a0"]},
          {"EventName": "BaronKill", "EventTime": 1600, "KillerName": "a0", "Stolen": "False", "Assisters": ["me"]}]
    apply_timeline(rep, ev, None)
    assert me.tl["second_victim"] and me.tl["early_deaths"] == 1 and me.tl["solo_barons"] == 1
    assert me.tl["elder_steals"] == 1 and me.tl["baron_steals"] == 1 and a0.tl["solo_barons"] == 0
    assert [(t, k.key if k else None, v.key) for t, k, v in rep.kills_ev] == [(100, "me", "e0"), (130, "e0", "me"), (610, "e1", "me")]
    assert rep.multi_ev == [(700, a0, 4)]
    me.win = False
    for aid in ("hx_give_take", "hx_elder_heist", "hx_solo_baron", "hx_stole_lost"):
        assert H.SPECIAL[aid](me, g, st), aid


# ---------------------------------------------------------------- SS币 META 数据源（coins.meta_view）
def _coins(tmp_path, t):
    from coin_clock import Clock
    clk = Clock(t)
    return coins.Coins(str(tmp_path / "coins.json"), clock=clk), clk


def test_coins_tarot_fated_and_midnight(tmp_path):
    c, clk = _coins(tmp_path, ts(2026, 3, 8, 12))
    c.tarot(cards=[3, 30, 7]); clk.add(86400)
    c.tarot(cards=[3, 9]); clk.add(86400)
    assert c.meta_view()["tarot_fated"] == 0
    c.tarot(cards=[11])
    assert c.meta_view()["tarot_fated"] == 0                    # 第三天没有 3
    c.tarot(cards=[3])                                          # 同一天再发一次，补上 3
    m = c.meta_view()
    assert m["tarot_fated"] == 1 and m["tarot_midnight"] == 0 and A.meta({}, {"coins": m})["hx_fated"] == 1
    assert sorted(c.data["streaks"]["tarot_cards"]) == ["2026-03-08", "2026-03-09", "2026-03-10"]
    clk.add(2 * 86400)                                          # 中间断了一天 → 不再成立
    c.tarot(cards=[3])
    assert c.meta_view()["tarot_fated"] == 0 and len(c.data["streaks"]["tarot_cards"]) == 3
    (tmp_path / "x").mkdir()
    c2, _ = _coins(tmp_path / "x", ts(2026, 3, 10, 3, 59))
    c2.tarot(cards=[30])                                        # 小阿卡纳不记
    m = c2.meta_view()
    assert m["tarot_midnight"] == 1 and c2.data["streaks"]["tarot_cards"] == {}
    assert A.meta({}, {"coins": m})["hx_midnight_tarot"] == 1


def test_coins_tarot_at_four_is_not_midnight(tmp_path):
    c, _ = _coins(tmp_path, ts(2026, 3, 10, 4, 0))
    c.tarot(cards=[1])
    assert c.meta_view()["tarot_midnight"] == 0


def test_coins_rags_to_riches(tmp_path):
    c, _ = _coins(tmp_path, ts(2026, 3, 10, 12))
    c.welcome()
    with c.lock:
        c._income(1000, "start", "x", "x")                     # 2200，但从来没 ≤ 10 过
    assert c.meta_view()["rags"] == 0
    c.buy_title("hf_a", 2195)                                    # 花到 5
    assert c.data["rags"]["low"] and c.meta_view()["rags"] == 0
    with c.lock:
        c._income(1994, "start", "x", "x")                     # 1999
    assert c.meta_view()["rags"] == 0
    with c.lock:
        c._income(1, "start", "x", "x")
    assert c.meta_view()["rags"] == 1 and A.meta({}, {"coins": c.meta_view()})["hx_rags_riches"] == 1


def test_coins_rags_needs_no_debt_and_new_install_is_not_low(tmp_path):
    c, _ = _coins(tmp_path, ts(2026, 3, 10, 12))
    assert c.data["balance"] == 0 and not c.data["rags"]["low"]  # 开张礼之前的 0 不算"花到 ≤ 10"
    c.welcome()
    c.buy_title("hf_a", 1195)
    c.data["loan"]["principal"] = 100                           # 有欠款时回到 2000 不算
    with c.lock:
        c._move(2000, "start", "x", "x")
    assert c.meta_view()["rags"] == 0
    c.data["loan"]["principal"] = 0
    assert c.meta_view()["rags"] == 1                           # 还清后（余额仍 ≥ 2000）成立


def test_coins_music_today(tmp_path):
    c, clk = _coins(tmp_path, ts(2026, 3, 10, 12))
    c.music_tick(5 * 3600 - 1)
    assert A.meta({}, {"coins": c.meta_view()})["hx_music_5h"] == 0
    c.music_tick(1)
    assert A.meta({}, {"coins": c.meta_view()})["hx_music_5h"] == 1
    clk.add(86400)
    assert c.meta_view()["music_today_sec"] == 0                # 换日清零（META 取最大值，已解锁的不会掉）


# ---------------------------------------------------------------- 物品目录 / 英雄目录
def test_configure_items_boots(monkeypatch):
    monkeypatch.setitem(H._CFG, "boots", H.BOOTS_DEFAULT)
    p, g, st = CASES["hx_barefoot"][0]()
    assert H.SPECIAL["hx_barefoot"](p, g, st)
    H.configure(items=[{"id": 6672, "categories": ["Boots"]}, {"id": 3031, "categories": ["CriticalStrike"]}, "junk"])
    assert not H.SPECIAL["hx_barefoot"](p, g, st)              # 6672 被缓存目录当成了鞋
    H.configure(items=[])
    assert H._CFG["boots"] == H.BOOTS_DEFAULT


def test_five_tag_without_catalog_never_triggers(monkeypatch):
    monkeypatch.setitem(H._CFG, "champs", None)
    assert not H.SPECIAL["tx_five_supports"](*CASES["tx_five_supports"][0]())


# ---------------------------------------------------------------- B.14.3 / B.14.4 英雄彩蛋
EGG_DEFAULT = {
    "marksman": ({"quadras": 1}, {"quadras": 1, "deaths": 1}),
    "mage": (S(MAGIC_DAMAGE_DEALT_TO_CHAMPIONS=70000), S(MAGIC_DAMAGE_DEALT_TO_CHAMPIONS=69999)),
    "assassin": ({"kills": 15}, {"kills": 14}),
    "fighter": ({"damage": 45000, "taken": 45000}, {"damage": 45000, "taken": 44999}),
    "tank": ({"taken": 100000, "mitigated": 50000, "deaths": 3}, {"taken": 100000, "mitigated": 50000, "deaths": 4}),
    "support": ({"assists": 30}, {"assists": 30, "deaths": 1}),
}
EGG_RULES = {
    "penta": ({"pentas": 1}, {"quadras": 1}),
    "deaths_10_win": ({"deaths": 10}, {"deaths": 9}),
    "blind_20min_vision5_win": ({"vision": 5, "s": {"VISION_SCORE": 5}}, {"vision": 5}),     # 读不到视野不触发
    "multi_3": ({"triples": 1, "s": {"DOUBLE_KILLS": 2}}, {"s": {"DOUBLE_KILLS": 2}}),
    "r_40": (S(SPELL4_CAST=40), S(SPELL4_CAST=39)),
    "utility_kills_12": ({"pos": "UTILITY", "kills": 12}, {"pos": "MIDDLE", "kills": 12}),
    "e_60_win": (S(SPELL3_CAST=60), S(SPELL3_CAST=59)),
    "r_10_win": (S(SPELL4_CAST=10), S(SPELL4_CAST=9)),
    "loss_deaths_8": ({"deaths": 8, "_win": False}, {"deaths": 8}),
    "kda_444": ({"kills": 4, "deaths": 4, "assists": 4}, {"kills": 4, "deaths": 4, "assists": 5}),
    "gold_20k": ({"gold": 20000}, {"gold": 19999}),
    "music_90pct": ({"_music": 1620}, {"_music": 1619}),
}


def _egg_game(me):
    me = dict(me)
    win = me.pop("_win", True)
    music = me.pop("_music", 0.0)
    return G(me, win=win, music_sec=music)


@pytest.mark.parametrize("tag", C.TAGS)
def test_secret_default_by_tag(tag):
    cat = A.synthetic_champs(6)
    cid = C.TAGS.index(tag) + 1
    rule = H.secret_rule(cat)
    pos, neg = EGG_DEFAULT[tag]
    p, g, _ = _egg_game(dict(pos, champion_id=cid))
    assert rule(p, g, cid)
    p, g, _ = _egg_game(dict(neg, champion_id=cid))
    assert not rule(p, g, cid)


def test_every_override_rule_has_text_check_and_case():
    rules = {(o.get("secret") or {}).get("rule") for o in C.OVERRIDES.values()} - {None}
    assert rules == set(H.SECRET_RULES) == set(EGG_RULES) == set(A.SECRET_RULE_TEXT)
    assert set(H.SECRET_DEFAULT) == set(C.TAGS) == set(A.TAG_RULES)


@pytest.mark.parametrize("rule", sorted(EGG_RULES))
def test_secret_override_rules(rule):
    alias = next(a for a, o in C.OVERRIDES.items() if (o.get("secret") or {}).get("rule") == rule)
    cat = C.Catalog([{"id": 50, "alias": alias, "name": alias, "roles": ["mage"]}])
    fn = H.secret_rule(cat)
    pos, neg = EGG_RULES[rule]
    p, g, _ = _egg_game(dict(pos, champion_id=50))
    assert fn(p, g, 50), rule
    p, g, _ = _egg_game(dict(neg, champion_id=50))
    assert not fn(p, g, 50), rule


def test_secret_rule_through_champ_counts_respects_gating():
    cat = A.synthetic_champs(6)
    cid = C.TAGS.index("assassin") + 1
    p, g, _ = _egg_game({"kills": 15, "champion_id": cid})
    opened = {f"{b}@{cid}": {} for b in C.GENERIC_IDS[:5]}
    assert A.champ_counts(p, g, {"ach": opened}, cat, secret_rule=H.secret_rule(cat))["secret"] == 1
    assert "secret" not in A.champ_counts(p, g, {"ach": {}}, cat, secret_rule=H.secret_rule(cat))


# ---------------------------------------------------------------- gate P4b 条件 6（P4c 补）：阈值反例
def test_auto_only_threshold_negative():
    """Q/W/E 合计 10 次触发、11 次不触发（不只是"读不到统计项"）。"""
    ok = G(S(SPELL1_CAST=4, SPELL2_CAST=3, SPELL3_CAST=3), length=900)
    assert H.SPECIAL["hx_auto_only"](*ok)
    for s in (dict(SPELL1_CAST=5, SPELL2_CAST=3, SPELL3_CAST=3), dict(SPELL1_CAST=0, SPELL2_CAST=0, SPELL3_CAST=11)):
        assert not H.SPECIAL["hx_auto_only"](*G(S(**s), length=900))


def test_summ_none_threshold_negative():
    """召唤师技能 0 次触发；任何一格用了 1 次 → 不触发。"""
    assert H.SPECIAL["hx_summ_none"](*G(S(SUMMON_SPELL1_CAST=0, SUMMON_SPELL2_CAST=0), length=1200))
    assert not H.SPECIAL["hx_summ_none"](*G(S(SUMMON_SPELL1_CAST=1, SUMMON_SPELL2_CAST=0), length=1200))
    assert not H.SPECIAL["hx_summ_none"](*G(S(SUMMON_SPELL1_CAST=0, SUMMON_SPELL2_CAST=1), length=1200))
