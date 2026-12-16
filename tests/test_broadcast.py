"""WS3 赛后播报称号：≥ 200 个、条件明确、每人一个、同局不重复、必有兜底、分布不被少数几个垄断、极端局也成立。"""
import collections
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ws3_games as G  # noqa: E402

from seamstress import broadcast as B  # noqa: E402
from seamstress import postgame as P  # noqa: E402


def titled(rep):
    """普通播报称号的分配结果（round 4 起后段玩家可能被换成毒舌称号——那一层在 test_roast.py；这里测的是普通分配本身）。"""
    P.assign_titles(rep)
    full = [p.btitle for p in rep.players]
    assert all(B.lookup(t) is not None for t in full) and len(set(full)) == len(full)       # 换过之后仍然人人有、不重复
    B.assign(rep)
    return [p.btitle for p in rep.players]


# ---------------------------------------------------------------- 目录
def test_catalog_size_and_text():
    assert len(B.TITLES) >= 200
    assert len({t.id for t in B.TITLES}) == len(B.TITLES)
    assert len({t.zh for t in B.TITLES}) == len(B.TITLES) and len({t.en.lower() for t in B.TITLES}) == len(B.TITLES)
    for t in B.TITLES:
        assert 0 <= t.prio <= 9 and t.cat in B.ICON, t.id
        assert t.zh.strip() and t.en.strip() and t.dzh.strip() and t.den.strip(), t.id
        assert len(t.zh) <= 8 and len(t.en) <= 28, t.id                    # 播报里放得下
        assert "!" not in t.en and "！" not in t.zh and "~" not in t.zh, t.id   # 专业口吻，不卖萌
    assert len(B.FALLBACK) >= 16                                           # ≥ 斗魂 16 人
    assert collections.Counter(t.prio for t in B.TITLES)[9] >= 5


def test_conditions_never_raise_on_real_shapes():
    """条件函数直接跑（不经过 candidates 的 try），合成局 + 缺字段局都不抛异常。"""
    reps = [G.game(s) for s in range(60)]
    bare = G.game(7)
    for p in bare.players:
        p.s = {}
    reps.append(bare)
    for rep in reps:
        P.rank_six(rep)
        x = B.X(rep)
        for p in rep.players:
            for t in B.TITLES:
                if t.cond(p, x):
                    assert 0 <= B.cl(t.score(p, x)) <= 1


# ---------------------------------------------------------------- 分配
@pytest.mark.parametrize("seed", range(0, 400, 7))
def test_every_player_one_unique_title(seed):
    rep = G.game(seed)
    ids = titled(rep)
    assert all(ids) and len(set(ids)) == len(ids) == len(rep.players)
    x = B.X(rep)
    for p in rep.players:
        t = B.BY_ID[p.btitle]
        assert t.cond(p, x), (p.btitle, p.name)                           # 拿到的称号条件真的成立


def test_best_fit_is_stable_matching():
    """没有"互相更想要"的一对：若 A 拿了 a、B 拿了 b，A 也满足 b 且 b 对 A 的值更高，那 b 对 B 的值必须不低于对 A 的值。"""
    for seed in range(40):
        rep = G.game(seed)
        titled(rep)
        x = B.X(rep)
        val = {(tid, i): v for v, tid, i in B.candidates(rep, x)}
        got = {i: p.btitle for i, p in enumerate(rep.players)}
        owner = {t: i for i, t in got.items()}
        for i, mine in got.items():
            for (tid, j), v in val.items():
                if j != i or tid == mine or v <= val[(mine, i)]:
                    continue
                k = owner.get(tid)
                assert k is not None and val[(tid, k)] >= v, (seed, i, mine, tid)


def test_rare_feats_win():
    rep = G.game(3, "CLASSIC")
    star = rep.players[2]
    star.pentas, star.kills, star.deaths = 1, 18, 0
    rival = rep.players[7]
    rival.tl["baron_steals"] = 1
    rep.thread = []
    titled(rep)
    assert star.btitle in ("penta_closer", "penta_defiant", "flawless_slaughter")
    assert rival.btitle == "baron_heist"


def test_distribution_not_dominated():
    c, n = collections.Counter(), 0
    for seed in range(1000, 1800):
        ids = titled(G.game(seed))
        c.update(ids)
        n += len(ids)
    top = c.most_common(10)
    assert top[0][1] / n <= 0.07, top[:3]                    # 没有哪个称号超过 7%
    assert sum(k for _t, k in top) / n <= 0.45, top          # 前 10 个合计不到 45%
    assert len(c) >= 130, len(c)                             # 800 局里至少用到 130 种
    prios = collections.Counter(B.BY_ID[t].prio for t in c.elements())
    assert prios[0] / n < 0.01                               # 通用兜底极少用到


# ---------------------------------------------------------------- 极端局
def _flat(rep, **kw):
    for p in rep.players:
        for k, v in kw.items():
            setattr(p, k, v)
        p.s = {}
        p.tl = P._new_tl()
    return rep


@pytest.mark.parametrize("mode", ["CLASSIC", "ARAM", "CHERRY", "URF"])
def test_all_zero_game(mode):
    rep = _flat(G.game(11, mode), kills=0, deaths=0, assists=0, damage=0, taken=0, mitigated=0, heal=0, heal_team=0,
                shield_team=0, gold=0, cs=0, cc=0, turrets=0, vision=0, pentas=0, quadras=0, triples=0, spree=0)
    rep.length = 0
    ids = titled(rep)
    assert len(set(ids)) == len(ids) == len(rep.players) and all(ids)


def test_identical_players():
    rep = G.game(12, "CLASSIC")
    clone = rep.players[0]
    for i, p in enumerate(rep.players):
        for f in ("kills", "deaths", "assists", "damage", "taken", "mitigated", "gold", "cs", "cc", "vision", "heal_team"):
            setattr(p, f, getattr(clone, f))
        p.s = dict(clone.s)
    ids = titled(rep)
    assert len(set(ids)) == 10


def test_arena_sixteen_and_afk():
    rep = G.game(5, "CHERRY")
    assert len(rep.players) == 16
    afk = rep.players[3]
    afk.kills = afk.deaths = afk.assists = 0
    afk.damage = afk.taken = afk.gold = afk.cs = afk.cc = 0
    ids = titled(rep)
    assert len(set(ids)) == 16 and afk.btitle


def test_tiny_and_missing_stats():
    rep = G.game(21, "CLASSIC")
    rep.players = rep.players[:1]
    assert titled(rep)[0]
    rep = G.game(22, "CLASSIC")
    for p in rep.players:
        p.s, p.pos = {}, ""
    ids = titled(rep)
    assert len(set(ids)) == 10


def test_deterministic():
    a, b = G.game(77), G.game(77)
    assert titled(a) == titled(copy.deepcopy(b))


def test_text_helpers():
    assert B.text("penta_closer", "zh") == "五杀定局" and B.text("penta_closer", "en") == "Pentakill Closer"
    assert B.how("nope", "zh") == "" and B.icon("nope") == B.ICON["base"]
