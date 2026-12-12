"""WS3 测试用的合成对局（固定种子）：召唤师峡谷 / 大乱斗 / 斗魂竞技场 / 无限火力，五个位置的典型数据 + 随机波动，
一半带 Live Client 事件（p.tl）。给 test_broadcast.py / test_sixdim.py 的性质测试用。"""
from __future__ import annotations

import random

from seamstress import postgame as P

POS = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
# 每分钟：伤害、承伤、减伤、补刀、金币、控制秒、视野、队友治疗、护盾
ARCH = {"TOP": (620, 1050, 900, 7.0, 400, 0.9, 0.8, 0, 0), "JUNGLE": (520, 1000, 800, 5.8, 380, 0.8, 1.1, 0, 0),
        "MIDDLE": (820, 700, 250, 7.6, 410, 0.9, 0.8, 0, 0), "BOTTOM": (880, 650, 180, 8.4, 430, 0.3, 0.9, 0, 0),
        "UTILITY": (330, 600, 300, 1.2, 270, 1.8, 2.6, 180, 140)}


def _player(rng, i, team, mine, pos, mins, win, mode):
    d, t, m, cs, g, cc, v, ht, sh = ARCH[pos]
    j = lambda: rng.lognormvariate(0, 0.28)       # noqa: E731
    g_ = lambda mu, sd: max(0, int(round(rng.gauss(mu, sd))))        # noqa: E731
    sc = mins / 30
    k = g_((6.5 if win else 4.2) * sc * (0.4 if pos == "UTILITY" else 1), 3 * sc + 0.5)
    de = g_((4.2 if win else 6.6) * sc, 2.4 * sc + 0.6)
    a = g_((11 if win else 7) * sc * (1.5 if pos in ("UTILITY", "JUNGLE") else 1), 4 * sc + 0.5)
    if mode == "ARAM":
        k, de, a = k * 2, de * 2, a * 3
    lvl = min(18, max(1, int(mins / 1.9) + rng.randint(-2, 2)))
    s = {"LEVEL": lvl, "WARD_PLACED": int(v * mins * 0.45 * j()), "WARD_KILLED": int(v * mins * 0.12 * j()),
         "VISION_WARDS_BOUGHT_IN_GAME": int(rng.random() * (8 if pos == "UTILITY" else 3)),
         "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS": 0, "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS": 0, "TRUE_DAMAGE_DEALT_TO_CHAMPIONS": 0,
         "LARGEST_CRITICAL_STRIKE": int(rng.random() * (1800 if pos == "BOTTOM" else 500)),
         "NEUTRAL_MINIONS_KILLED": int((5.5 if pos == "JUNGLE" else 0.2) * mins * j()),
         "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE": int(rng.random() * (30 if pos == "JUNGLE" else 4)),
         "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES": int((300 if pos in ("TOP", "JUNGLE", "BOTTOM") else 150) * mins * j()),
         "TURRETS_KILLED": int(rng.random() * 4), "BARRACKS_KILLED": int(rng.random() * 2.3),
         "TIME_CCING_OTHERS": 0, "TOTAL_TIME_CROWD_CONTROL_DEALT": int(cc * mins * 6 * j()),
         "SPELL1_CAST": int(mins * 6 * j()), "SPELL2_CAST": int(mins * 4 * j()), "SPELL3_CAST": int(mins * 4 * j()),
         "SPELL4_CAST": int(mins * 0.6 * j()), "LONGEST_TIME_SPENT_LIVING": 0, "TOTAL_TIME_SPENT_DEAD": 0}
    dmg = d * mins * j() * (1.6 if mode == "ARAM" else 1)
    mag = rng.random()
    s["MAGIC_DAMAGE_DEALT_TO_CHAMPIONS"] = int(dmg * mag)
    s["TRUE_DAMAGE_DEALT_TO_CHAMPIONS"] = int(dmg * (1 - mag) * rng.random() * 0.3)
    s["PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS"] = int(dmg - s["MAGIC_DAMAGE_DEALT_TO_CHAMPIONS"] - s["TRUE_DAMAGE_DEALT_TO_CHAMPIONS"])
    dead = min(mins * 60 * 0.6, de * rng.uniform(12, 40))
    s["TOTAL_TIME_SPENT_DEAD"] = int(dead)
    s["LONGEST_TIME_SPENT_LIVING"] = 0 if de == 0 else int(rng.uniform(0.2, 0.9) * mins * 60)
    ccs = cc * mins * j()
    s["TIME_CCING_OTHERS"] = int(ccs)
    heal_t = ht * mins * j() * (1 if rng.random() < 0.8 else 0)
    shield = sh * mins * j() * (1 if rng.random() < 0.6 else 0)
    s["TOTAL_HEAL_ON_TEAMMATES"] = int(heal_t)
    s["TOTAL_HEAL"] = int(heal_t + rng.uniform(0, 300) * mins)
    p = P.PlayerLine(key=f"p{i}", name=f"P{i}", champion=f"C{i}", champion_id=i + 1, team=team, mine=mine, me=(i == 0),
                     win=win, kills=k, deaths=de, assists=a, damage=dmg, taken=t * mins * j(), mitigated=m * mins * j(),
                     heal=s["TOTAL_HEAL"], heal_team=heal_t + shield, shield_team=shield, gold=g * mins * j() + 300 * k,
                     cs=cs * mins * j() if mode != "ARAM" else cs * mins * 0.6 * j(), cc=ccs,
                     turrets=s["TOTAL_DAMAGE_DEALT_TO_OBJECTIVES"] * 0.5, vision=v * mins * j() if mode == "CLASSIC" else 0,
                     pentas=1 if rng.random() < 0.004 else 0, quadras=1 if rng.random() < 0.015 else 0,
                     triples=int(rng.random() < 0.06) + int(rng.random() < 0.01),
                     spree=min(k, int(rng.expovariate(1 / 3))), s=s, pos=pos if mode in ("CLASSIC", "SWIFTPLAY") else "")
    return p


def game(seed: int, mode: str | None = None):
    rng = random.Random(seed)
    mode = mode or rng.choices(("CLASSIC", "ARAM", "CHERRY", "URF"), (0.6, 0.25, 0.1, 0.05))[0]
    mins = rng.uniform(15, 48) if mode == "CLASSIC" else rng.uniform(12, 28)
    ps = []
    if mode == "CHERRY":
        win_sub = rng.randint(1, 8)
        for i in range(16):
            sub = i // 2 + 1
            p = _player(rng, i, 100 if sub <= 4 else 200, sub == 1, rng.choice(POS), mins, sub == win_sub, mode)
            p.sub = sub
            ps.append(p)
    else:
        win100 = rng.random() < 0.5
        for i in range(10):
            team = 100 if i < 5 else 200
            ps.append(_player(rng, i, team, team == 100, POS[i % 5], mins, win100 == (team == 100), mode))
    rep = P.Report(game_id=seed, mode=mode, length=mins * 60, win=ps[0].win, players=ps)
    if rng.random() < 0.5:
        rep.thread = []
        for p in ps:
            p.tl.update(solo_kills=min(p.kills, int(rng.expovariate(1 / 0.8))), drakes=int(rng.random() < 0.15),
                        barons=int(rng.random() < 0.06), heralds=int(rng.random() < 0.08), aces=int(rng.random() < 0.15),
                        baron_steals=int(rng.random() < 0.004), dragon_steals=int(rng.random() < 0.006),
                        fb=False, fb_victim=False, first_tower=False, by_turret=int(rng.random() < 0.1) * 2,
                        early_multi=rng.random() < 0.02)
        rng.choice(ps).tl["fb"] = True
        rng.choice(ps).tl["fb_victim"] = True
        if mode == "CLASSIC":
            rng.choice(ps).tl["first_tower"] = True
    return rep
