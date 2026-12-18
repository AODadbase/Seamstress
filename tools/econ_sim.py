#!/usr/bin/env python3
"""Seamstress 2.0.2 SS-coin economy simulator (Planner, plan.md sections E.6b / E.6c / E.7 / E.11).

v4 (Amendment 4, review-1): adds the 5% bet fee (min 1 coin, sink), the zero-sum "both" market
(claim up to 2x own stake, no minted bonus), void rules (top value 0 -> refund), 1v1 Hall-of-Fame title
duels (forced duel on collision, daily holds, doubling rematches), per-pair transfers (largest-remainder
pro-rata), interest cap on the ORIGINAL principal, and a self-test for the settlement invariants.

Amendment 7 / gate P2 (copied into the repo by P3): the interest cap counts the interest CHARGED on the
current debt so far (`debt_interest_total`, not reduced by repayments), so auto-repay can no longer keep
"unpaid interest" below the cap forever. Flag `interest_cap_total`, on in "final" and every set derived from it.

Simulates groups of 5 friends for N days with:
  - daily earn rules (launch / tarot / music / party_game), sparing amounts
  - achievement unlock rewards by kind (personal / team / champion) and tier (silver / gold / prismatic)
  - party bets using the exact E.7 settlement rule (pairwise min-claims, proportional split, "both" bonus)
  - Hall-of-Fame title purchases gated by achievement unlocks
  - loans: limit scales with owned titles + unlocked achievements; 1-coin fee if repaid by the same bet,
    otherwise simple 10%/day interest (07:00 boundary) with a cap, auto-repay share of every income

Usage:
  python3 econ_sim.py                 # run all named parameter sets, print markdown tables
  python3 econ_sim.py final           # one set
  python3 econ_sim.py final --groups 400 --days 200 --seed 7
  python3 econ_sim.py selftest        # settlement invariants on random markets (fee, pairs, void, lone bettor)
Pure stdlib; deterministic for a given seed.
"""
from __future__ import annotations

import math
import random
import statistics
import sys
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------------
# Parameter sets. "r1".."r3" are the planner's three tuning rounds; "final" is what plan.md adopts;
# "stress_*" keep "final" and change player behaviour to check robustness.
# --------------------------------------------------------------------------------------------
BASE = dict(
    start=1000,                      # first-install balance
    launch=20, tarot=10, music_per10=3, music_cap=30, party_game=15, party_cap=75,
    unlock={"personal": (20, 50, 150), "team": (20, 50, 150), "champion": (20, 50, 150), "hidden": (20, 50, 150)},
    min_stake=10, max_stake=1000, both_bonus=1.0,
    price=(600, 1500, 4000),        # silver / gold / prismatic title
    loan_base=300, loan_per_title=(100, 100, 100), loan_per_ach=(0, 0, 0), loan_cap=5000,
    interest=0.10, interest_cap=1.0, auto_repay=0.5, fee=1,
    bet_frac=(0.04, 0.15), gambler_frac=(0.10, 0.30), gambler_share=0.2, bet_prob=0.75,
    loan_prob=0.5, gambler_loan_prob=0.8,
    # v4 additions (defaults keep r1..r3/final_v3 exactly as published in plan v3)
    fee_rate=0.0, fee_min=0,          # bet / duel fee on each winner's gross win per market (E.7 step 5)
    both_claim=1,                     # "both" market: winner may claim up to both_claim x own stake per loser
    both_bonus_needs_loser=False,     # v3 bug B4: bonus was paid even with no loser
    duels=False,                      # model Hall-of-Fame title collisions / forced duels (E.11)
    duel_base=(30, 80, 150), rematch_cap=300,
    interest_cap_on_orig=False,       # v3 sim capped on remaining principal; plan says original principal
    interest_cap_total=False,         # Amendment 7 / gate P2: cap on interest charged so far (not on unpaid interest)
    lr_round=False,                   # v4: largest-remainder pro-rata rounding (v3: +1 in pid order)
    farm_both=False,                  # stress: everyone stakes max on "both" every party game
)


def P(**kw):
    d = dict(BASE)
    for k, v in kw.items():
        d[k] = v
    return d


SETS = {
    # Round 1: v2 plan numbers as written (generous earn, 20/50/150 unlocks, no loans tuned)
    "r1": P(),
    # Round 2: r1 read-out: ~180 coins/player/day of income (unlock rewards alone ~110/day because there are
    #          now thousands of achievements), median 3,500 by day 30 -> bets lose meaning. Sparse earn, small
    #          unlock rewards per kind, cheaper titles, loan formula, both bonus halved, max stake 500
    "r2": P(start=1000, launch=10, tarot=5, music_per10=2, music_cap=10, party_game=10, party_cap=40,
            unlock={"personal": (2, 8, 30), "team": (2, 8, 30), "champion": (0, 2, 10), "hidden": (5, 15, 60)},
            max_stake=500, both_bonus=0.5, price=(300, 1000, 3000),
            loan_base=200, loan_per_title=(30, 80, 200), loan_per_ach=(0.5, 1.5, 5), loan_cap=2000),
    # Round 3: r2 read-out: new players dropped to ~830 in week 1 and p10 ~220 -> start 1200; stakes p90 172
    #          but a few 500-coin swings wiped people -> max stake 300; interest cap 50% of principal
    "r3": P(start=1200, launch=10, tarot=5, music_per10=2, music_cap=10, party_game=10, party_cap=40,
            unlock={"personal": (2, 8, 30), "team": (2, 8, 30), "champion": (0, 2, 10), "hidden": (5, 15, 60)},
            max_stake=300, both_bonus=0.5, price=(300, 1200, 3600),
            loan_base=200, loan_per_title=(30, 80, 200), loan_per_ach=(0.5, 1.5, 5), loan_cap=2000,
            interest_cap=0.5),
    # Round 4 = FINAL. r3 read-out: prismatic never bought (3600 too far for ~40/day net income, silver
    # purchases soak everything), loan limit grew with thousands of champion unlocks, team unlock income
    # too high once 1000+ team achievements exist -> trim team/champion rewards, gold 900, prismatic 2500,
    # loan weights per achievement 0.2/0.5/2, cap 1500.
    "final": P(start=1200, launch=10, tarot=5, music_per10=2, music_cap=10, party_game=8, party_cap=40,
               unlock={"personal": (2, 6, 30), "team": (1, 4, 20), "champion": (0, 2, 12), "hidden": (5, 15, 60)},
               max_stake=300, both_bonus=0.5, price=(300, 800, 2400),
               loan_base=200, loan_per_title=(20, 60, 150), loan_per_ach=(0.2, 0.5, 2), loan_cap=1500,
               interest_cap=0.5, one_loan=True),
}
# v3 "final" kept verbatim under its old name for comparison; "final" is now the v4 (Amendment 4) set.
SETS["final_v3"] = SETS["final"]
# v4 step A: v3 numbers + review-1 rule fixes only (fee 5%/min 1, B4 fix with capped minted bonus, duels,
#            interest cap on original principal) -> shows what the fixes alone do.
SETS["v4a"] = dict(SETS["final_v3"], fee_rate=0.05, fee_min=1, both_bonus_needs_loser=True, duels=True,
                   interest_cap_on_orig=True, lr_round=True)
# v4 FINAL: zero-sum "both" market (claim 2x, no minted bonus, Amendment 4 / B4) + fee + duels + interest cap
#           on the original principal. Tried party_game 10/50 (review-1 B1 suggestion) and 9/45: both pushed
#           p90 d200 above the v3 1,713 bar while the median barely moved without them -> party_game stays 8/40.
SETS["final"] = dict(SETS["final_v3"], fee_rate=0.05, fee_min=1, both_bonus=0.0, both_claim=2, duels=True,
                     interest_cap_on_orig=True, lr_round=True, interest_cap_total=True)
# the v4 "final" exactly as published before Amendment 7 (cap on unpaid interest), for before/after comparison
SETS["final_v4_unpaid_cap"] = dict(SETS["final"], interest_cap_total=False)
SETS["final_pg10"] = dict(SETS["final"], party_game=10, party_cap=50)
SETS["stress_gamblers"] = dict(SETS["final"], gambler_share=0.6)
SETS["stress_casual"] = dict(SETS["final"], bet_prob=0.4, gambler_share=0.0)
SETS["stress_allin"] = dict(SETS["final"], bet_frac=(0.15, 0.35), gambler_frac=(0.3, 0.6), loan_prob=0.9, gambler_loan_prob=1.0)
# collusion probe: every party member stakes the maximum on "both" every game (the B4 farming pattern)
SETS["stress_both_farm"] = dict(SETS["final"], farm_both=True)
SETS["stress_both_farm_v4a"] = dict(SETS["v4a"], farm_both=True)
# 名人堂分层（REGROUP.md，George 2026-12-18）：四档 黑铁 / 铂金 / 钻石 / 宗师 45 / 33 / 18 / 9，3 个免费黑铁（装上就有 /
# 走完教程 / 第 1 局，不花钱、不算额度），价格 300 / 900 / 2,400 / 4,800，单挑基础注 30 / 90 / 150 / 240。贷款额度的
# 称号部分按 E.10 旧三档（黑铁 20 / 铂金 60 / 钻石和宗师 150）。其余同 final。
SETS["hof4"] = dict(SETS["final"], tiers4=True, price=(300, 900, 2400, 4800), duel_base=(30, 90, 150, 240),
                    loan_per_title=(20, 60, 150, 150), title_count=(45, 33, 18, 9), free_titles=3, tutorial_share=0.7)
# 成就重标（主线 3：棱彩约 254 → 843 条）：ach_rarity="new" 时解锁档位按新占比抽（achgen.tier_shares 的新 / 旧比值）
SETS["final_new"] = dict(SETS["final"], ach_rarity="new")
SETS["hof4_new"] = dict(SETS["hof4"], ach_rarity="new")
# achgen.tier_shares("new") / tier_shares("old")，按条数（tests/test_econ_p5.py 核对和仓库一致）：(黄金, 棱彩)
RARITY_RATIO = {"personal": (1.0102, 2.4731), "team": (1.0022, 6.0857)}

MARKETS = ("dmg", "tank", "both")
SRC: dict = {}
CHECK_DAYS = (1, 7, 14, 30, 60, 100, 150, 200, 300, 365)


# --------------------------------------------------------------------------------------------
# Exact E.7 settlement (pure)
# --------------------------------------------------------------------------------------------
def settle_market(stakes: dict[int, int], winners: set[int], bonus_rate: float = 0.0, *, claim_mult: int = 1,
                  fee_rate: float = 0.0, fee_min: int = 0, bonus_needs_loser: bool = False, with_pairs: bool = False,
                  lr_round: bool = True):
    """E.7 step 4-5 (plan v4). stakes: pid -> stake (>0); winners: pids that are "top" for this market.

    Returns pid -> delta (after fee), or (delta, fee, pairs) when with_pairs=True.
    pairs: list of (from_pid, to_pid, amount) gross transfers loser -> winner (before fee).
    - W empty or L empty -> nobody moves (refund).
    - each loser l: claim_w = min(claim_mult * s_w, s_l); if sum <= s_l pay claims, else split s_l pro rata
      with largest-remainder rounding (ties: smaller pid first).
    - minted bonus (legacy v3 only): floor(s_w * bonus_rate); v4a: only if L non-empty, capped by sum(s_l).
    - fee: per winner, max(fee_min, floor(fee_rate * gross_w)) capped at gross_w, only if gross_w > 0.
    """
    W = sorted(p for p in stakes if p in winners)
    L = sorted(p for p in stakes if p not in winners)
    delta = {p: 0 for p in stakes}
    fee = {p: 0 for p in stakes}
    pairs = []
    if not W or not L and not (bonus_rate and not bonus_needs_loser):
        return (delta, fee, pairs) if with_pairs else delta        # everyone refunded / nobody to win from
    gross = {w: 0 for w in W}
    for l in L:
        sl = stakes[l]
        claims = {w: min(claim_mult * stakes[w], sl) for w in W}
        C = sum(claims.values())
        if C <= sl:
            pays = dict(claims)
        else:
            exact = {w: claims[w] * sl for w in W}            # numerators over C
            pays = {w: exact[w] // C for w in W}
            rest = sl - sum(pays.values())
            order = sorted(W, key=lambda w: (-(exact[w] % C), w)) if lr_round else W   # v3: pid order
            for w in order[:rest]:
                pays[w] += 1
        for w in W:
            if pays[w]:
                pairs.append((l, w, pays[w]))
                gross[w] += pays[w]
                delta[w] += pays[w]
        delta[l] -= sum(pays.values())
    if bonus_rate:
        tot_l = sum(stakes[l] for l in L)
        for w in W:
            b = int(stakes[w] * bonus_rate)
            if bonus_needs_loser:
                b = min(b, tot_l) if L else 0
            delta[w] += b
            SRC["both_bonus"] = SRC.get("both_bonus", 0) + b
    if fee_rate or fee_min:
        for w in W:
            if gross[w] > 0:
                f = min(gross[w], max(fee_min, int(gross[w] * fee_rate)))
                fee[w] = f
                delta[w] -= f
                SRC["-bet_fee"] = SRC.get("-bet_fee", 0) + f
    return (delta, fee, pairs) if with_pairs else delta


# --------------------------------------------------------------------------------------------
# Players
# --------------------------------------------------------------------------------------------
GEN_THRESH = [  # champion generic achievements: (games on champ needed, tier 0/1/2) - approximation of 21 defs
    (10, 0), (50, 1), (100, 1), (200, 2), (500, 2),            # games
    (20, 0), (60, 1), (100, 1), (200, 2),                      # wins ~ games/2
    (17, 0), (170, 1),                                         # kills ~6/game
    (45, 1), (230, 2),                                         # damage
    (50, 0), (200, 1), (500, 2),                               # mvps ~1/10
    (60, 1), (40, 0), (200, 1), (300, 1), (3000, 2),           # deathless5, quadra1, quadra5, penta1, penta10
]


@dataclass
class Player:
    pid: int
    gambler: bool
    games_mean: float
    online_p: float
    skill_dmg: float
    skill_tank: float
    bal: int = 0
    debt: int = 0            # outstanding principal + accrued interest
    debt_principal: int = 0
    debt_interest: int = 0
    games: int = 0
    pgames: int = 0
    champ_games: dict = field(default_factory=dict)
    champ_unlocked: dict = field(default_factory=dict)
    u_personal: float = 0.0
    u_team: float = 0.0
    u_hidden: int = 0
    n_ach: list = field(default_factory=lambda: [0, 0, 0])   # unlocked by tier (all kinds)
    titles: list = field(default_factory=lambda: [0, 0, 0])
    first_title_day: list = field(default_factory=lambda: [None, None, None])
    free: int = 0                 # hof4：发的免费黑铁（不花钱、不算额度）
    music_today: int = 0
    party_today: int = 0
    # stats
    bets: int = 0
    stake_sum: int = 0
    loans: int = 0
    loans_clean: int = 0
    interest_paid: int = 0
    fees_paid: int = 0
    dry_days: int = 0
    last_loss: int = 0
    collector: bool = False
    debt_orig: int = 0       # original principal of the current debt (interest cap base, E.6b)
    debt_interest_total: int = 0   # interest charged on the current debt so far (Amendment 7 / gate P2 cap)
    owned: dict = field(default_factory=lambda: {0: set(), 1: set(), 2: set()})   # owned title indices per tier
    equip: tuple | None = None    # (tier, idx) of equipped Hall-of-Fame title
    duels: int = 0
    duel_stake_sum: int = 0
    fee_sum: int = 0

    def ach_total(self):
        return sum(self.n_ach)

    def loan_limit(self, p):
        lim = p["loan_base"] + sum(a * b for a, b in zip(self.titles, p["loan_per_title"])) \
            + sum(a * b for a, b in zip(self.n_ach, p["loan_per_ach"]))
        return int(min(p["loan_cap"], lim))

    def loan_room(self, p):
        if p.get("one_loan") and self.debt > 0:
            return 0                     # one outstanding debt at a time: repay before borrowing again
        return max(0, self.loan_limit(p) - self.debt)

    def income(self, amount, p, src="other"):  # noqa: D401
        """Positive income: auto_repay share goes to debt first."""
        if amount <= 0:
            return
        SRC[src] = SRC.get(src, 0) + amount
        if self.debt > 0:
            r = min(self.debt, int(math.ceil(amount * p["auto_repay"])))
            self._repay(r)
            amount -= r
        self.bal += amount

    def _repay(self, r):
        self.debt -= r
        # interest first, then principal
        ri = min(r, self.debt_interest)
        self.debt_interest -= ri
        self.debt_principal -= (r - ri)
        self.interest_paid += ri
        SRC["-interest"] = SRC.get("-interest", 0) + ri
        if self.debt <= 0:
            self.debt = self.debt_principal = self.debt_interest = self.debt_orig = self.debt_interest_total = 0


def make_group(rng, p, gid):
    out = []
    for i in range(5):
        out.append(_tiers4(rng, p, Player(
            pid=gid * 10 + i,
            gambler=rng.random() < p["gambler_share"],
            games_mean=rng.choice([1.5, 2, 3, 3, 4, 5]),
            online_p=rng.uniform(0.55, 0.9),
            skill_dmg=rng.gauss(0, 0.35),
            skill_tank=rng.gauss(0, 0.35),
            bal=p["start"],
            collector=rng.random() < 0.4,
        )))
    return out


def _tiers4(rng, p, pl: Player) -> Player:
    """hof4：四档的计数，峡谷新兵装上就有，新锐按走完教程的比例发（新锐的抽签只在 hof4 里耗随机数）。"""
    if p.get("tiers4"):
        pl.titles, pl.first_title_day = [0, 0, 0, 0], [None] * 4
        pl.owned = {0: set(), 1: set(), 2: set(), 3: set()}
        pl.free = 1 + (rng.random() < p["tutorial_share"])
    return pl


def unlock(pl: Player, kind: str, tier: int, p, day):
    pl.n_ach[tier] += 1
    pl.income(p["unlock"][kind][tier], p, "unlock_" + kind)


def tier_draw(rng, frac_done, ratio=None):
    pp = 0.06 + 0.12 * frac_done
    pg = 0.28 + 0.10 * frac_done
    if ratio:                                          # ach_rarity="new"：黄金 / 棱彩按新旧占比放大，合计封顶 .95
        pg, pp = pg * ratio[0], pp * ratio[1]
        if pp + pg > .95:
            k = .95 / (pp + pg)
            pg, pp = pg * k, pp * k
    r = rng.random()
    return 2 if r < pp else 1 if r < pp + pg else 0


def _ratio(p, kind):
    return RARITY_RATIO[kind] if p.get("ach_rarity", "old") == "new" else None


def play_game(rng, pl: Player, p, day, party: bool):
    if p.get("tiers4") and pl.games == 0 and pl.free < p["free_titles"]:
        pl.free += 1                                   # 兵线行者：第 1 局
    pl.games += 1
    if party:
        pl.pgames += 1
    # champion pool: Zipf over 40
    c = min(39, int(rng.paretovariate(1.1)) - 1)
    n = pl.champ_games.get(c, 0) + 1
    pl.champ_games[c] = n
    got = pl.champ_unlocked.setdefault(c, set())
    for i, (need, t) in enumerate(GEN_THRESH):
        if i not in got and n >= need:
            got.add(i)
            unlock(pl, "champion", t, p, day)
    if len([i for i in got if i < 100]) >= 5:        # specials gate (5 generic)
        if 100 not in got and n >= 60:
            got.add(100); unlock(pl, "champion", 1, p, day)        # signature casts (gold)
        if 101 not in got and n >= 50 and rng.random() < 0.08:
            got.add(101); unlock(pl, "champion", 1, p, day)        # role feat x5 (gold)
        if 102 not in got and rng.random() < 0.004:
            got.add(102); unlock(pl, "champion", 2, p, day)        # hidden secret (prismatic)
    # personal visible: cumulative 330*(1-exp(-g/450))
    target = 330 * (1 - math.exp(-pl.games / 450)) + 4 * (1 - math.exp(-pl.games / 6))
    while pl.u_personal + 1 <= target:
        pl.u_personal += 1
        unlock(pl, "personal", tier_draw(rng, pl.u_personal / 420, _ratio(p, "personal")), p, day)
    if party:
        target = 520 * (1 - math.exp(-pl.pgames / 380)) + 3 * (1 - math.exp(-pl.pgames / 4))
        while pl.u_team + 1 <= target:
            pl.u_team += 1
            unlock(pl, "team", tier_draw(rng, pl.u_team / 1100, _ratio(p, "team")), p, day)
    # hidden (personal + team hand-written): ~0.03/game decaying
    if pl.u_hidden < 103 and rng.random() < 0.035 * (1 - pl.u_hidden / 103):
        pl.u_hidden += 1
        r = rng.random()
        unlock(pl, "hidden", 0 if r < 0.4 else 1 if r < 0.8 else 2, p, day)


def run_bets(rng, party: list[Player], p, day, stats):
    k = len(party)
    # per-game performance: higher skill -> more often top
    dmg = {pl.pid: math.exp(rng.gauss(pl.skill_dmg, 0.45)) for pl in party}
    tank = {pl.pid: math.exp(rng.gauss(pl.skill_tank, 0.45)) for pl in party}
    top_d = max(dmg.values()); top_t = max(tank.values())
    win = {"dmg": {q for q in dmg if dmg[q] == top_d}, "tank": {q for q in tank if tank[q] == top_t}}
    win["both"] = win["dmg"] & win["tank"]
    # v4 void rule: a market whose top value is 0 (e.g. Swarm, zero champion damage) is refunded.
    # Continuous performance draws are never 0 here, so this only matters for the rule's unit test.
    zero_top = {"dmg": top_d <= 0, "tank": top_t <= 0, "both": top_d <= 0 or top_t <= 0}
    fees_by = {}
    stakes = {m: {} for m in MARKETS}
    loans = {}
    surrender = rng.random() < 0.03
    for pl in party:
        if p.get("farm_both"):
            s = min(p["max_stake"], pl.bal)
            if s >= p["min_stake"]:
                pl.bal -= s
                stakes["both"][pl.pid] = s
                pl.bets += 1; pl.stake_sum += s; stats["bets"] += 1
            continue
        if rng.random() >= (p["bet_prob"] if not pl.gambler else min(1.0, p["bet_prob"] + 0.2)):
            continue
        nm = 1 if rng.random() < 0.6 else 2 if rng.random() < 0.75 else 3
        # choose markets: favour the one they are good at
        pref = ["dmg", "tank", "both"]
        if pl.skill_tank > pl.skill_dmg:
            pref = ["tank", "dmg", "both"]
        if rng.random() < 0.3:
            rng.shuffle(pref)
        ms = pref[:nm]
        lo, hi = p["gambler_frac"] if pl.gambler else p["bet_frac"]
        want_each = max(p["min_stake"], int(round(pl.bal * rng.uniform(lo, hi) / 10)) * 10)
        # social anchoring: match what the table usually bets
        if rng.random() < (0.6 if pl.gambler else 0.35):
            want_each = max(want_each, int(stats["anchor"].get(pl.pid // 10, 50) // 10 * 10))
        # chasing a loss
        if pl.last_loss and rng.random() < (0.6 if pl.gambler else 0.25):
            want_each = max(want_each, 2 * pl.last_loss)
        want_each = min(want_each, p["max_stake"])
        need = want_each * len(ms)
        borrowed = 0
        if pl.bal < need:
            short = need - pl.bal
            lp = p["gambler_loan_prob"] if pl.gambler else p["loan_prob"]
            room = pl.loan_room(p)
            if room >= p["min_stake"] and rng.random() < lp:
                borrowed = min(short, room)
            if pl.bal + borrowed < p["min_stake"]:
                continue
            # shrink stake to what is available
            avail = pl.bal + borrowed
            want_each = max(p["min_stake"], (avail // len(ms)) // 10 * 10)
            while want_each * len(ms) > avail and len(ms) > 1:
                ms = ms[:-1]
                want_each = max(p["min_stake"], (avail // len(ms)) // 10 * 10)
            if want_each * len(ms) > avail:
                continue
            need = want_each * len(ms)
            borrowed = max(0, need - pl.bal)
        if borrowed:
            pl.bal += borrowed
            pl.loans += 1
            loans[pl.pid] = borrowed
            stats["loan_bets"] += 1
        pl.bal -= need
        for m in ms:
            stakes[m][pl.pid] = want_each
            pl.bets += 1
            pl.stake_sum += want_each
            stats["bets"] += 1
    back = {pl.pid: 0 for pl in party}
    net = {pl.pid: 0 for pl in party}
    for m in MARKETS:
        if not stakes[m]:
            continue
        if surrender or zero_top[m]:
            d = {q: 0 for q in stakes[m]}                    # void: refund, no fee
        else:
            d, fee, _pairs = settle_market(stakes[m], win[m], p["both_bonus"] if m == "both" else 0.0,
                                           claim_mult=p["both_claim"] if m == "both" else 1,
                                           fee_rate=p["fee_rate"], fee_min=p["fee_min"],
                                           bonus_needs_loser=p["both_bonus_needs_loser"], with_pairs=True,
                                           lr_round=p["lr_round"])
            for q, f in fee.items():
                fees_by[q] = fees_by.get(q, 0) + f
        for q, s in stakes[m].items():
            back[q] += s + d[q]
            net[q] += d[q]
    for m in MARKETS:
        for q, st in stakes[m].items():
            a = stats["anchor"].get(q // 10, 50)
            stats["anchor"][q // 10] = 0.9 * a + 0.1 * st
    for pl in party:
        pl.fee_sum += fees_by.get(pl.pid, 0)
        pl.last_loss = -net[pl.pid] if net[pl.pid] < 0 else 0
        r = back[pl.pid]
        L = loans.get(pl.pid, 0)
        if L:
            if net[pl.pid] > 0:                    # won it back within this bet -> principal + 1 fee
                pay = min(r, L + p["fee"])
                r -= pay
                pl.fees_paid += max(0, pay - L)
                SRC["-loan_fee"] = SRC.get("-loan_fee", 0) + max(0, pay - L)
                pl.loans_clean += 1
            elif surrender or net[pl.pid] == 0 and r >= L:   # refunded -> loan voided, no fee
                r -= L
            else:                                  # lost: returned coins repay part, rest becomes debt
                pay = min(r, L)
                r -= pay
                rest = L - pay
                if rest:
                    pl.debt += rest
                    pl.debt_principal += rest
                    pl.debt_orig += rest
        pl.bal += r
        if net[pl.pid] > 0:
            # winnings count as income for auto-repay of older debt
            if pl.debt > 0:
                take = min(pl.debt, int(math.ceil(net[pl.pid] * p["auto_repay"])), pl.bal)
                pl.bal -= take
                pl._repay(take)


def daily_interest(pl: Player, p, orig_cap: dict):
    if pl.debt_principal <= 0:
        return
    base = pl.debt_orig if p.get("interest_cap_on_orig") else pl.debt_principal
    cap = int(base * p["interest_cap"])
    so_far = pl.debt_interest_total if p.get("interest_cap_total") else pl.debt_interest
    if so_far >= cap:
        return
    add = min(int(math.ceil(pl.debt_principal * p["interest"])), cap - so_far)
    pl.debt_interest += add
    pl.debt_interest_total += add
    pl.debt += add


TITLE_COUNT = (46, 36, 22)


def run_duels(rng, party: list[Player], p, day, holds: dict, stats):
    """E.11: same title equipped by >= 2 party members -> forced 1v1/1vN duel (first collision of the day),
    later games: holder active, others 'lost' unless they pay a doubling rematch (cap 300) or switch titles."""
    by_title = {}
    for pl in party:
        if pl.equip is not None:
            by_title.setdefault(pl.equip, []).append(pl)
    for title, E in by_title.items():
        if len(E) < 2:
            continue
        key = (day, title)
        h = holds.get(key)
        holder = next((pl for pl in E if pl.pid == h[0]), None) if h else None
        base = p["duel_base"][title[0]]
        if holder is None:
            fighters = E
            stake = {pl.pid: min(base, pl.bal) for pl in E}       # forced auto-stake, never borrows
        else:
            challengers = []
            for pl in E:
                if pl is holder:
                    continue
                cost = min(2 * h[1], p["rematch_cap"])
                if rng.random() < (0.5 if pl.gambler else 0.15) and pl.bal >= cost:
                    challengers.append(pl)
                elif rng.random() < 0.3:                            # switch to another owned title
                    others = [(t, i) for t in range(len(pl.titles)) for i in pl.owned[t] if (t, i) != title]
                    if others:
                        pl.equip = rng.choice(others)
            if not challengers:
                continue
            cost = min(2 * h[1], p["rematch_cap"])
            fighters = [holder] + challengers
            stake = {pl.pid: cost for pl in challengers}
            stake[holder.pid] = min(cost, holder.bal)
        for pl in fighters:
            pl.bal -= stake[pl.pid]
            if stake[pl.pid]:
                pl.duels += 1
                pl.duel_stake_sum += stake[pl.pid]
                stats["duels"] += 1
        if rng.random() < 0.03:                                     # early surrender -> void, refund
            for pl in fighters:
                pl.bal += stake[pl.pid]
            continue
        # winner: smallest six-dimension rank sum ~ best overall performance
        perf = {pl.pid: pl.skill_dmg + pl.skill_tank + rng.gauss(0, 0.6) for pl in fighters}
        win = max(fighters, key=lambda q: (perf[q.pid], -q.pid))
        sw = stake[win.pid]
        gross = 0
        for pl in fighters:
            if pl is win:
                continue
            pay = min(stake[pl.pid], sw)
            pl.bal += stake[pl.pid] - pay
            gross += pay
        fee = min(gross, max(p["fee_min"], int(gross * p["fee_rate"]))) if gross > 0 and (p["fee_rate"] or p["fee_min"]) else 0
        win.bal += sw + gross - fee
        win.fee_sum += fee
        SRC["-duel_fee"] = SRC.get("-duel_fee", 0) + fee
        SRC["duel_volume"] = SRC.get("duel_volume", 0) + gross
        holds[key] = (win.pid, max(stake.values()))
        if gross - fee > 0 and win.debt > 0:                       # duel winnings feed auto-repay
            take = min(win.debt, int(math.ceil((gross - fee) * p["auto_repay"])), win.bal)
            win.bal -= take
            win._repay(take)


def eligible(pl: Player):
    u = pl.ach_total()
    return (min(46, 12 + u // 12), min(36, max(0, (u - 120) // 15)), min(22, max(0, (u - 300) // 30)))


def eligible4(pl: Player):
    """hof4：每档已满足条件、可以买的称号数（不含 3 个免费黑铁）。黑铁每个 1 个白银成就；铂金 / 钻石沿用 final 的黄金 /
    棱彩曲线（条件难度相当：REGROUP 的铂金 2–3 个成就 ≈ 旧黄金，钻石 3 个 ≈ 旧棱彩）；宗师还要至少 1 个隐藏成就，起点更晚。"""
    u = pl.ach_total()
    t0 = min(9, max(0, (u - 450) // 60)) if pl.u_hidden >= 1 else 0
    return (min(42, 9 + u // 12), min(33, max(0, (u - 120) // 15)), min(18, max(0, (u - 300) // 30)), t0)


def shop4(rng, pl: Player, p, day):
    """hof4 的购买：先高档（要已有下一档的称号），收藏型玩家为高档攒钱；黑铁有软上限（前期不把钱全花在黑铁上）。"""
    if pl.debt > 0:
        if pl.bal >= pl.debt + 150:
            pl.bal -= pl.debt
            pl._repay(pl.debt)
        else:
            return
    el = eligible4(pl)
    pr = p["price"]
    t = None
    for k in (3, 2):                                   # 宗师 / 钻石：要已有下一档
        if el[k] > pl.titles[k] and pl.titles[k - 1] >= 1:
            if pl.bal >= pr[k] + 150 and rng.random() < 0.6:
                t = k
                break
            if pl.collector:
                return                                 # 攒钱
    if t is None:
        if el[1] > pl.titles[1] and pl.bal >= pr[1] + 150 and rng.random() < 0.5:
            t = 1
        elif el[0] > pl.titles[0] and pl.titles[0] < 3 + day // 15 and pl.bal >= pr[0] + 200 and rng.random() < 0.35:
            t = 0
        else:
            return
    pl.bal -= pr[t]
    SRC["-titles"] = SRC.get("-titles", 0) + pr[t]
    pl.titles[t] += 1
    n_cat = p["title_count"][t]
    free = [i for i in range(n_cat) if i not in pl.owned[t]]
    if free and p.get("duels"):
        idx = rng.choices(free, weights=[1.0 / (i + 1) for i in free])[0]
        pl.owned[t].add(idx)
        if pl.equip is None or t >= pl.equip[0] or rng.random() < 0.3:
            pl.equip = (t, idx)
    if pl.first_title_day[t] is None:
        pl.first_title_day[t] = day


def shop(rng, pl: Player, p, day):
    if p.get("tiers4"):
        return shop4(rng, pl, p, day)
    if pl.debt > 0:
        # manual repay when comfortably able
        if pl.bal >= pl.debt + 150:
            pl.bal -= pl.debt
            pl._repay(pl.debt)
        else:
            return
    el = eligible(pl)
    ps, pg, pp = p["price"]
    saving = pl.collector and el[2] > pl.titles[2] and pl.titles[1] >= 1
    if el[2] > pl.titles[2] and pl.titles[1] >= 1 and pl.bal >= pp + 150 and rng.random() < 0.6:
        t = 2
    elif saving:
        return
    elif el[1] > pl.titles[1] and pl.bal >= pg + 150 and rng.random() < 0.5:
        t = 1
    elif el[0] > pl.titles[0] and pl.titles[0] < 3 + day // 15 and pl.bal >= ps + 200 and rng.random() < 0.35:
        t = 0
    else:
        return
    pl.bal -= p["price"][t]
    SRC["-titles"] = SRC.get("-titles", 0) + p["price"][t]
    pl.titles[t] += 1
    # which title: popularity ~ Zipf over the catalog (friends gravitate to the same popular titles)
    n_cat = TITLE_COUNT[t]
    free = [i for i in range(n_cat) if i not in pl.owned[t]]
    if free and p.get("duels"):                       # only consume RNG when duels are modelled (v3 reproducible)
        idx = rng.choices(free, weights=[1.0 / (i + 1) for i in free])[0]
        pl.owned[t].add(idx)
        if pl.equip is None or t >= pl.equip[0] or rng.random() < 0.3:
            pl.equip = (t, idx)
    if pl.first_title_day[t] is None:
        pl.first_title_day[t] = day


def simulate(p, groups=300, days=200, seed=1):
    rng = random.Random(seed)
    players: list[Player] = []
    snap = {d: [] for d in CHECK_DAYS}
    debt_snap = {d: [] for d in CHECK_DAYS}
    stats = {"bets": 0, "loan_bets": 0, "anchor": {}, "duels": 0}
    for g in range(groups):
        grp = make_group(rng, p, g)
        players += grp
        holds = {}
        for day in range(1, days + 1):
            weekend = day % 7 in (6, 0)
            online = [pl for pl in grp if rng.random() < pl.online_p * (1.1 if weekend else 1.0)]
            for pl in grp:
                daily_interest(pl, p, {})
                pl.music_today = pl.party_today = 0
            for pl in online:
                pl.income(p["launch"], p, "launch")
                if rng.random() < 0.5:
                    pl.income(p["tarot"], p, "tarot")
            # party sessions
            sessions = 0
            if len(online) >= 2:
                sessions = rng.choice([0, 1, 2, 2, 3, 3, 4, 5])
            for _ in range(sessions):
                k = rng.choice([2, 2, 3, 3, 4, 5])
                party = rng.sample(online, min(k, len(online)))
                if len(party) < 2:
                    continue
                for pl in party:
                    play_game(rng, pl, p, day, True)
                    if pl.party_today + p["party_game"] <= p["party_cap"]:
                        pl.party_today += p["party_game"]
                        pl.income(p["party_game"], p, "party_game")
                if p.get("duels"):
                    run_duels(rng, party, p, day, holds, stats)
                run_bets(rng, party, p, day, stats)
            for pl in online:
                solo = max(0, int(rng.gauss(pl.games_mean - sessions * 0.6, 1)))
                for _ in range(solo):
                    play_game(rng, pl, p, day, False)
                mins = (solo + sessions) * 30 * 0.8
                m = min(p["music_cap"], int(mins // 10) * p["music_per10"])
                pl.income(m, p, "music")
                shop(rng, pl, p, day)
            for pl in grp:
                if pl.bal < p["min_stake"] and pl.loan_room(p) < p["min_stake"]:
                    pl.dry_days += 1
                if day == 30 and p.get("tiers4"):
                    stats.setdefault("owned30", []).append(sum(pl.titles) + pl.free)
                if day in snap:
                    snap[day].append(pl.bal)
                    debt_snap[day].append(pl.debt)
    return players, snap, debt_snap, stats


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return float("nan")
    i = (len(xs) - 1) * q
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def report(name, p, groups, days, seed):
    SRC.clear()
    players, snap, debt_snap, stats = simulate(p, groups, days, seed)
    n = len(players)
    lines = [f"### set `{name}` ({groups} groups x 5 players x {days} days, seed {seed})", "",
             "| day | p10 bal | median bal | p90 bal | % in debt | median debt (debtors) |", "|---|---|---|---|---|---|"]
    for d in CHECK_DAYS:
        if d > days:
            continue
        b = snap[d]; dd = debt_snap[d]
        debtors = [x for x in dd if x > 0]
        lines.append(f"| {d} | {pct(b, .1):.0f} | {pct(b, .5):.0f} | {pct(b, .9):.0f} | "
                     f"{100 * len(debtors) / n:.1f}% | {pct(debtors, .5) if debtors else 0:.0f} |")
    stake = [pl.stake_sum / pl.bets for pl in players if pl.bets]
    nt = len(players[0].titles)
    ft = [[pl.first_title_day[t] for pl in players if pl.first_title_day[t] is not None] for t in range(nt)]
    owned = [sum(pl.titles) + pl.free for pl in players]
    ach = [pl.ach_total() for pl in players]
    lines += ["",
              f"- coins per bet (avg stake per market entry): median {pct(stake, .5):.0f}, p10 {pct(stake, .1):.0f}, p90 {pct(stake, .9):.0f}",
              f"- bets placed: {stats['bets']}, bets using a loan: {100 * stats['loan_bets'] / max(1, stats['bets']):.1f}%",
              f"- loans repaid inside the same bet (1-coin fee): {100 * sum(pl.loans_clean for pl in players) / max(1, sum(pl.loans for pl in players)):.0f}% of loans",
              f"- interest paid per player over the run: median {pct([pl.interest_paid for pl in players], .5):.0f}, p90 {pct([pl.interest_paid for pl in players], .9):.0f}",
              f"- player-days 'dry' (balance < min stake and no loan room): {100 * sum(pl.dry_days for pl in players) / (n * days):.2f}%",
              "- first title day (median / p90 / % who ever bought): " + "; ".join(
                  f"{nm} {pct(ft[t], .5):.0f} / {pct(ft[t], .9):.0f} / {100 * len(ft[t]) / n:.0f}%" if ft[t] else f"{nm} - / - / 0%"
                  for t, nm in enumerate(("silver", "gold", "prismatic") if nt == 3 else ("iron", "platinum", "diamond", "master"))),
              "- flows per player per day: " + ", ".join(f"{k} {v / (n * days):.2f}" for k, v in sorted(SRC.items())),
              f"- titles owned at day {days}: median {pct(owned, .5):.0f}, p90 {pct(owned, .9):.0f}; achievements unlocked: median {pct(ach, .5):.0f}",
              *([f"- titles owned at day 30 (incl. free): median {pct(stats['owned30'], .5):.0f}, p10 {pct(stats['owned30'], .1):.0f}, p90 {pct(stats['owned30'], .9):.0f}"]
                if stats.get("owned30") else []),
              f"- duels: {stats['duels']} duel stakes ({stats['duels'] / (n * days):.3f} per player-day); "
              f"players who ever duelled {100 * sum(1 for pl in players if pl.duels) / n:.0f}%; "
              f"median duel stake {pct([pl.duel_stake_sum / pl.duels for pl in players if pl.duels], .5) if any(pl.duels for pl in players) else 0:.0f}",
              f"- fees (bet + duel) paid per player over the run: median {pct([pl.fee_sum for pl in players], .5):.0f}, p90 {pct([pl.fee_sum for pl in players], .9):.0f}",
              ""]
    return "\n".join(lines)


def selftest(n=3000, seed=11):
    """Settlement invariants (mirrors tests/test_bets.py property tests)."""
    rng = random.Random(seed)
    for _ in range(n):
        k = rng.randint(1, 5)
        st = {pid: rng.choice([10, 20, 30, 50, 70, 100, 150, 300]) for pid in rng.sample(range(100), k)}
        win = {q for q in st if rng.random() < 0.35}
        for mult in (1, 2):
            d, fee, pairs = settle_market(st, win, claim_mult=mult, fee_rate=0.05, fee_min=1, with_pairs=True,
                                          lr_round=True)
            assert sum(d.values()) == -sum(fee.values())                       # zero-sum minus fee
            for q in st:                                                        # pairs reproduce delta
                flow = sum(a for f, t, a in pairs if t == q) - sum(a for f, t, a in pairs if f == q)
                assert flow - fee[q] == d[q]
                assert d[q] >= -st[q]                                           # never lose more than stake
                assert fee[q] == 0 or fee[q] >= 1
            if len(st) == 1 or not win or win >= set(st):                       # lone bettor / nobody / all right
                assert all(v == 0 for v in d.values())
            shuffled = dict(sorted(st.items(), key=lambda _: rng.random()))     # order independence
            assert settle_market(shuffled, win, claim_mult=mult, fee_rate=0.05, fee_min=1, lr_round=True) == d
    # design example (E.7): George 50 / Sona 30 / Jinx 100 on dmg, George right -> +80 gross, fee 4 -> +76
    d, fee, pairs = settle_market({1: 50, 2: 30, 3: 100}, {1}, fee_rate=0.05, fee_min=1, with_pairs=True)
    assert (d[1], fee[1], sorted(pairs)) == (76, 4, [(2, 1, 30), (3, 1, 50)]), (d, fee, pairs)
    print(f"selftest ok ({n} random markets x 2 claim modes)")


def main(argv):
    if argv[:1] == ["selftest"]:
        selftest()
        return
    names = [a for a in argv if not a.startswith("--")]
    kw = {"groups": 300, "days": 200, "seed": 1}
    rarity = None
    for i, a in enumerate(argv):
        if a.startswith("--") and i + 1 < len(argv):
            if a == "--ach-rarity":                    # old | new：成就重标前 / 后的档位占比（套到所有选中的 set 上）
                rarity = argv[i + 1]
                if rarity not in ("old", "new"):
                    raise SystemExit("--ach-rarity old|new")
            else:
                kw[a[2:]] = int(argv[i + 1])
            names = [x for x in names if x != argv[i + 1]]
    for nm in names or list(SETS):
        p = SETS[nm] if rarity is None else dict(SETS[nm], ach_rarity=rarity)
        print(report(nm + (f" / ach-rarity {rarity}" if rarity else ""), p, kw["groups"], kw["days"], kw["seed"]))


if __name__ == "__main__":
    main(sys.argv[1:])
