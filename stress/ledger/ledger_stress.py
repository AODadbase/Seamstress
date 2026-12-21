#!/usr/bin/env python3
"""SS 币账目层压力测试（2.4.0 发版前）。只读产品代码，不改任何产品文件。

一条命令（在仓库根目录）：
    python3 stress/ledger/ledger_stress.py --seed 1 --steps 10000
    python3 stress/ledger/run_all.sh   # 3 个种子 × 10k + 1 × 100k + 并发 + 探针

做法：
- 固定种子生成一串**与状态无关**的动作（参数在生成时就定死），所以任意子序列都能确定地重放 → 可以 shrink。
- 真实对象 = `seamstress.coins.Coins`（coins.json 放 /dev/shm，fsync 便宜）+ `bets.settle_market` 生成结算 delta
  + `bets_mini.BetsMini`（假 pywebview、假 PartySync，撤回期 / 借币 / 作废）。
- 影子模型 `Model` 按 coins.py 文档字符串里的规则独立记账；每一步之后比对余额 / escrow / 借款 / 欠款 / 拥有称号 / 错误码。
- 守恒（精确公式，见 W_actual / W_tally）：
      W = 余额 + Σ押注 escrow + 单挑 escrow − 本局借款 pending − 欠款本金 − 欠款利息
      W 只能因为以下事件变化：+收入（启动 / 塔罗 / 听歌 / 开黑 / 解锁 / 开张礼）、+押注结算净额 Σdelta（已扣手续费）、
      +单挑结算净额、−借款当局赢回的 1 枚手续费、−计息、−买称号。借款、还款、自动还款、退还、作废、撤回都不改变 W。
  W_actual 每步必须 == W_tally，差 1 枚都算失败（凭空多出 / 凭空少）。
- 失败：记录 → 把模型从真实状态重新同步 → 继续跑（一个系统性问题不会挡住后面的覆盖）；每类不变量第一次失败做 ddmin shrink。
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import random
import shutil
import sys
import tempfile
import threading
import time
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("SS_ROOT") or os.path.dirname(os.path.dirname(HERE))   # 变异检查时指向 /tmp 下的拷贝
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))   # mini_fakes（只借假 pywebview）

from seamstress import coins as C            # noqa: E402
from seamstress import bets as B             # noqa: E402
from seamstress import fame_catalog as FC    # noqa: E402
from seamstress import fame as FM            # noqa: E402

MARKETS = ("dmg", "tank", "both")
SHM = "/dev/shm" if os.path.isdir("/dev/shm") else None

# 独立抄写的规则表（不从 coins 取，免得产品改坏了模型也跟着坏）
R_UNLOCK = {"personal": {"silver": 2, "gold": 6, "prism": 30}, "team": {"silver": 1, "gold": 4, "prism": 20},
            "champion": {"silver": 0, "gold": 2, "prism": 12}, "hidden": {"silver": 5, "gold": 15, "prism": 60}}
R_DAILY = {"launch": (10, 10), "tarot": (5, 5), "music": (2, 10), "party_game": (8, 40)}
R_START, R_LEG_BASE, R_LEG_CAP = 1200, 1200, 2000
R_MIN, R_MAX = 10, 300
R_LOAN_FEE, R_RATE_PCT, R_GRACE = 1, 10, 3600
BUYABLE = [t for t in FC.IDS if not FC.get(t)["free"]]
FREE = [t for t in FC.IDS if FC.get(t)["free"]]
PRICE = {t: FC.get(t)["price"] for t in FC.IDS}


class Clock:
    def __init__(self, t):
        self.t = float(t)

    def __call__(self):
        return self.t


def at(y, m, d, hh=12, mm=0, ss=0):
    return time.mktime((y, m, d, hh, mm, ss, 0, 0, -1))


class Fail(BaseException):          # BaseException：穿过 bets_mini._fire_due 的 except Exception
    def __init__(self, inv, msg):
        super().__init__(f"[{inv}] {msg}")
        self.inv, self.msg = inv, msg


# ====================================================================== 影子模型
class Model:
    def __init__(self, now, achs):
        self.now = now
        self.achs = achs
        self.bal = 0
        self.esc = {"round": "", "dmg": 0, "tank": 0, "both": 0}
        self.duel = None                       # {"round","title","amount"}
        self.pending = None                    # {"round","amount"}
        self.acc = None                        # {"round","back","net","void"}
        self.ln = {"principal": 0, "interest": 0, "itot": 0, "orig": 0, "since": 0, "lcd": ""}
        self.owned, self.gifts = [], []
        self.day = C.day_key(now)
        self.today = {"launch": 0, "tarot": 0, "music_sec": 0, "music": 0, "party_game": 0}
        self.legacy_done = False
        self.launched = False
        self.tally = {"income": 0, "bet_net": 0, "duel_net": 0, "loan_fee": 0, "interest": 0, "bought": 0}
        self.cov = {}

    def hit(self, k, n=1):
        self.cov[k] = self.cov.get(k, 0) + n

    # ---- 同步（失败后 / 磁盘与内存不一致时）
    def load(self, d, launched):
        self.bal = d["balance"]
        e = d["escrow"]
        self.esc = {"round": e.get("round", ""), **{m: int(e.get(m, 0) or 0) for m in MARKETS}}
        fe = d["fame"].get("escrow")
        self.duel = {"round": fe["round"], "title": fe["title"], "amount": int(fe["amount"])} if isinstance(fe, dict) else None
        p = d["loan"].get("pending")
        self.pending = {"round": p["round"], "amount": int(p["amount"])} if p else None
        a = d.get("round_acc")
        self.acc = dict(a) if isinstance(a, dict) else None
        L = d["loan"]
        self.ln = {"principal": L["principal"], "interest": L["interest"], "itot": L.get("interest_total", 0),
                   "orig": L["orig"], "since": L["since"], "lcd": L.get("last_charge_day", "")}
        self.owned = list(d["fame"]["owned"])
        self.gifts = list(d["fame"].get("gifts") or [])
        self.day = d["day"]
        t = d["today"]
        self.today = {k: int(t.get(k, 0)) for k in self.today}
        self.legacy_done = bool(d.get("legacy_done"))
        self.launched = launched

    def W(self):
        return self.bal + sum(self.esc[m] for m in MARKETS) + (self.duel["amount"] if self.duel else 0) \
            - (self.pending["amount"] if self.pending else 0) - self.ln["principal"] - self.ln["interest"]

    def W_tally(self):
        t = self.tally
        return t["income"] + t["bet_net"] + t["duel_net"] - t["loan_fee"] - t["interest"] - t["bought"]

    def debt(self):
        return self.ln["principal"] + self.ln["interest"]

    def limit(self):
        bought = [t for t in self.owned if t not in self.gifts]
        return C.loan_limit(FM.owned_tiers(bought), self.achs)[0]

    # ---- 余额 / 欠款原语
    def move(self, amt):
        nb = self.bal + amt
        if nb < 0:
            raise C.CoinError("insufficient", need=-nb)
        self.bal = nb

    def repay_raw(self, r):
        r = max(0, min(int(r), self.debt(), self.bal))
        if r <= 0:
            return 0
        ri = min(r, self.ln["interest"])
        self.ln["interest"] -= ri
        self.ln["principal"] -= r - ri
        self.move(-r)
        if self.debt() <= 0:
            self.ln.update(principal=0, interest=0, itot=0, orig=0, since=0, lcd="")
        return r

    def income(self, amt):
        if amt <= 0:
            return 0
        self.move(amt)
        self.tally["income"] += amt
        if self.debt() > 0:
            self.repay_raw(min(self.debt(), int(math.ceil(amt * 0.5))))
        return amt

    def earn(self, rule, times=1):
        amount, cap = R_DAILY[rule]
        add = min(amount * times, cap - self.today[rule])
        if add <= 0:
            return 0
        self.today[rule] += add
        return self.income(add)

    # ---- 换日 / 计息
    def roll(self):
        today = C.day_key(self.now)
        L = self.ln
        if L["principal"] > 0 and L["lcd"] and today > L["lcd"]:
            import datetime as dt
            day = dt.date.fromisoformat(L["lcd"])
            end = dt.date.fromisoformat(today)
            cap = L["orig"] // 2
            while day < end:
                day += dt.timedelta(days=1)
                if C.boundary_t(day.isoformat()) - L["since"] < R_GRACE:
                    self.hit("interest_grace_skip")
                    continue
                if L["principal"] <= 0:
                    continue
                add = -(-L["principal"] * R_RATE_PCT // 100)
                add = max(0, min(add, cap - L["itot"]))
                if add <= 0:
                    self.hit("interest_capped_day")
                if add > 0:
                    self.hit("interest_charge")
                    L["interest"] += add
                    L["itot"] += add
                    self.tally["interest"] += add
            L["lcd"] = today
        if self.day != today:
            self.day = today
            self.today = {k: 0 for k in self.today}
            self.hit("day_roll")
            if self.launched:
                self.earn("launch")

    # ---- 押注
    def pending_for(self, rnd):
        return self.pending["amount"] if self.pending and self.pending["round"] == rnd else 0

    def room(self, rnd):
        if self.debt() > 0:
            return 0
        return max(0, self.limit() - self.pending_for(rnd))

    def debit(self, rnd, amount, borrow):
        if self.bal < amount:
            short = amount - self.bal
            room = self.room(rnd)
            if not borrow:
                raise C.CoinError("insufficient", need=short, loan_room=room)
            if self.debt() > 0:
                raise C.CoinError("in_debt", need=short, loan_room=0)
            if short > room:
                raise C.CoinError("loan_limit", need=short, loan_room=room)
            if not self.pending or self.pending["round"] != rnd:
                self.pending = {"round": rnd, "amount": 0}
            self.pending["amount"] += short
            self.hit("borrow")
            self.move(short)
        self.move(-amount)

    def void_round(self, old):
        if self.esc["round"] == old:
            self.settle_bets(old, None, None, True)
        if self.duel and self.duel["round"] == old:
            self.settle_duel_raw(old, 0, 0, True)
        self.finish(old)

    def take_stake(self, rnd, market, add, borrow):
        if not rnd:
            raise C.CoinError("closed")
        self.roll()
        for old in {x for x in (self.esc["round"], (self.duel or {}).get("round")) if x and x != rnd}:
            self.void_round(old)
        if self.pending and self.pending["round"] != rnd:
            self.hit("orphan_pending_wiped")
            self.pending = None                         # coins.py 的「孤儿借款注销」——照抄；守恒由 tally 独立核对
        total = self.esc[market] + add
        if total < R_MIN:
            raise C.CoinError("bad_amount")
        if total > R_MAX:
            raise C.CoinError("max_stake")
        self.debit(rnd, add, borrow)
        self.esc["round"], self.esc[market] = rnd, total

    def acc_add(self, rnd, back, net, void):
        if self.pending_for(rnd):
            a = self.acc
            if not a or a["round"] != rnd:
                a = {"round": rnd, "back": 0, "net": 0, "void": True}
            a["back"] += back
            a["net"] += net
            a["void"] = bool(a["void"] and void)
            self.acc = a
        elif net > 0 and self.debt() > 0:
            self.repay_raw(min(self.debt(), int(math.ceil(net * 0.5))))

    def settle_bets(self, rnd, deltas, fees, void):
        if not rnd or self.esc["round"] != rnd:
            return None
        void = void or deltas is None
        deltas, fees = deltas or {}, fees or {}
        back = net = 0
        refunded = n = 0
        for m in MARKETS:
            s = self.esc[m]
            if s <= 0:
                continue
            n += 1
            dl = 0 if void else max(-s, int(deltas.get(m, 0) or 0))
            fe = 0 if void else max(0, int(fees.get(m, 0) or 0))
            back += s + dl
            net += dl
            if dl == 0 and fe == 0:
                refunded += 1
        void = void or (back > 0 and refunded == n)
        self.move(back)
        self.tally["bet_net"] += net
        self.acc_add(rnd, back, net, void)
        self.esc = {"round": "", "dmg": 0, "tank": 0, "both": 0}
        return {"back": back, "net": net, "void": void}

    def finish(self, rnd):
        a, L = self.acc, self.pending_for(rnd)
        if not L or not a or a["round"] != rnd:
            return None
        self.acc = None
        back, net, void = a["back"], a["net"], a["void"]
        if void:
            r = min(back, L); fee = 0; rest = 0
            self.hit("loan_void")
        elif net > 0:
            pay = min(back, L + R_LOAN_FEE); r = min(pay, L); fee = pay - r; rest = L - r
            self.hit("loan_clean")
        else:
            r = min(back, L); fee = 0; rest = L - r
            self.hit("loan_debt" if rest else "loan_repay")
        self.move(-(r + fee))
        self.tally["loan_fee"] += fee
        if rest:
            if self.debt() <= 0:
                self.ln["itot"] = 0
            self.ln["principal"] += rest
            self.ln["orig"] = self.ln["principal"]
            self.ln["since"] = int(self.now)
            self.ln["lcd"] = C.day_key(self.now)
        self.pending = None
        return {"repay": r, "fee": fee, "debt": rest}

    def settle_round(self, rnd, deltas, fees, void, finish):
        self.roll()
        out = self.settle_bets(rnd, deltas, fees, void)
        if finish:
            self.finish(rnd)
        return out

    def duel_stake(self, rnd, title, amount, borrow):
        if amount > R_MAX:
            raise C.CoinError("max_stake")
        if not rnd:
            raise C.CoinError("closed")
        self.roll()
        for old in {x for x in (self.esc["round"], (self.duel or {}).get("round")) if x and x != rnd}:
            self.void_round(old)
        have = self.duel["amount"] if self.duel and self.duel["round"] == rnd else 0
        if self.duel and self.duel["round"] == rnd and self.duel["title"] != title:
            raise C.CoinError("locked")
        add = amount - have
        if add > 0:
            self.debit(rnd, add, borrow)
        self.duel = {"round": rnd, "title": title, "amount": max(have, amount)}

    def settle_duel_raw(self, rnd, delta, fee, void):
        if not rnd or not self.duel or self.duel["round"] != rnd:
            return None
        s = self.duel["amount"]
        dl = 0 if void else max(-s, int(delta or 0))
        fe = 0 if void else max(0, int(fee or 0))
        back = s + dl
        if s > 0 or dl > 0:
            if void or (dl == 0 and fe == 0):
                void = True
            self.move(back)
            self.tally["duel_net"] += dl
            self.acc_add(rnd, back, dl, void)
        self.duel = None
        return {"back": back, "net": dl}

    def settle_duel(self, rnd, delta, fee, void, finish):
        self.roll()
        out = self.settle_duel_raw(rnd, delta, fee, void)
        if finish:
            self.finish(rnd)
        return out

    def cancel_round(self, rnd):
        self.roll()
        if not rnd:
            return
        if self.esc["round"] == rnd:
            self.settle_bets(rnd, None, None, True)
        if self.duel and self.duel["round"] == rnd:
            self.settle_duel_raw(rnd, 0, 0, True)
        self.finish(rnd)
        if self.pending and self.pending["round"] == rnd:
            self.pending = None

    def unstake(self, rnd, market, amount):
        self.roll()
        if not rnd or self.esc["round"] != rnd:
            return 0
        amount = max(0, min(amount, self.esc[market]))
        if amount <= 0:
            return 0
        self.esc[market] -= amount
        self.move(amount)
        p = self.pending
        if p and p["round"] == rnd and p["amount"] > 0:
            r = min(p["amount"], amount, self.bal)
            if r > 0:
                p["amount"] -= r
                self.move(-r)
            if p["amount"] <= 0:
                self.pending = None
        if not any(self.esc[m] > 0 for m in MARKETS):
            if not (self.duel and self.duel["round"] == rnd):
                self.finish(rnd)
            self.esc = {"round": "", "dmg": 0, "tank": 0, "both": 0}
        return amount

    def rebind(self, old, new):
        self.roll()
        if self.esc["round"] == old:
            self.esc["round"] = new
        if self.duel and self.duel["round"] == old:
            self.duel["round"] = new
        if self.pending and self.pending["round"] == old:
            self.pending["round"] = new
        if self.acc and self.acc["round"] == old:
            self.acc["round"] = new

    def repay(self, amount):
        self.roll()
        debt = self.debt()
        if debt <= 0:
            raise C.CoinError("nothing_owed")
        if amount is None:
            amount = debt
        amount = min(amount, debt)
        if self.bal < amount:
            raise C.CoinError("insufficient", need=amount - self.bal)
        self.repay_raw(amount)

    def buy(self, tid, price):
        self.roll()
        if tid in self.owned:
            raise C.CoinError("owned")
        if self.debt() > 0:
            raise C.CoinError("in_debt")
        if self.bal < price:
            raise C.CoinError("insufficient", need=price - self.bal)
        self.move(-price)
        self.tally["bought"] += price
        self.owned.append(tid)

    def gift(self, tid):
        self.roll()
        if tid not in self.owned:
            self.owned.append(tid)
            self.gifts.append(tid)

    def welcome(self, items):
        self.roll()
        if self.legacy_done:
            return 0
        if items is None:
            amt = R_START
        else:
            back = sum(R_UNLOCK[k][r] for k, r in items)
            amt = min(R_LEG_CAP, R_LEG_BASE + back // 2)
        self.legacy_done = True
        self.income(amt)
        return amt

    def unlocks(self, items):
        total = sum(R_UNLOCK[k][r] for k, r in items)
        self.roll()
        if total > 0:
            self.income(total)
        return total

    def music(self, sec):
        self.roll()
        t = self.today
        t["music_sec"] += sec
        due = min(10, (t["music_sec"] // 600) * 2) - t["music"]
        return self.earn("music", due // 2) if due > 0 else 0


# ====================================================================== 动作生成（参数与状态无关）
def gen_actions(seed, n, crash=True, poor=False):
    rng = random.Random(seed)
    acts = []
    W = [("launch", 3), ("tarot", 2), ("music", 4), ("party", 3), ("unlock", 3), ("welcome", 1),
         ("newround", 6), ("stake", 22), ("duel", 5), ("settle", 9), ("settle_again", 3), ("duel_settle", 4),
         ("finish", 3), ("cancel", 3), ("void", 3), ("unstake", 3), ("rebind", 1), ("repay", 4), ("buy", 4),
         ("gift", 1), ("clock", 9), ("reload", 3), ("crash_after_settle", 1),
         ("mini_stage", 8), ("mini_undo", 3), ("mini_tick", 6), ("mini_borrow", 2), ("mini_leave", 2), ("drain", 2)]
    if not crash:
        W = [w for w in W if w[0] != "crash_after_settle"]
    if poor:      # 穷档：没有开张礼、少有解锁奖励 → 余额常年见底，借币 / 欠款 / 计息 / 封顶走得多
        W = [(k, {"welcome": 0, "unlock": 0, "launch": 1, "tarot": 1, "music": 1, "party": 1, "buy": 6,
                  "repay": 2}.get(k, w)) for k, w in W]
    names = [w[0] for w in W]
    weights = [w[1] for w in W]
    for _ in range(n):
        k = rng.choices(names, weights)[0]
        a = {"k": k}
        if k == "music":
            a["sec"] = rng.choice([1, 30, 59, 60, 300, 599, 600, 1200, 3000])
        elif k == "party":
            a["size"], a["early"] = rng.choice([1, 2, 3, 5]), rng.random() < 0.15
        elif k in ("unlock", "welcome"):
            items = [(rng.choice(list(R_UNLOCK)), rng.choice(["silver", "gold", "prism"])) for _ in range(rng.randint(0, 6))]
            a["items"] = None if (k == "welcome" and rng.random() < 0.5) else items
        elif k == "stake":
            a["m"] = rng.choice(MARKETS)
            a["add"] = rng.choice([1, 5, 9, 10, 20, 50, 100, 150, 200, 290, 300, 301, rng.randint(1, 320)])
            a["borrow"] = rng.random() < 0.6
        elif k == "duel":
            a["title"] = rng.choice(["hf_x", "hf_y"])
            a["amount"] = rng.choice([0, 10, 50, 100, 200, 300, 301, rng.randint(0, 300)])
            a["borrow"] = rng.random() < 0.6
        elif k in ("settle", "settle_again", "crash_after_settle"):
            a["which"] = rng.choice(["cur", "cur", "cur", "prev", "old"]) if k == "settle" else "cur"
            a["old"] = rng.randint(1, 50)
            a["others"] = {m: [rng.choice([10, 20, 50, 100, 200, 300, rng.randint(1, 300)]) for _ in range(rng.randint(0, 4))]
                           for m in MARKETS}
            a["win"] = {m: rng.choice([[0], [0], [1], [1], [2], [0, 1], [1, 2], [], [0, 1, 2, 3, 4]]) for m in MARKETS}
            a["mvoid"] = {m: rng.random() < 0.08 for m in MARKETS}
            a["void"] = rng.random() < 0.08
        elif k == "duel_settle":
            a["out"] = rng.choice(["win", "win", "lose", "lose", "void", "tie"])
            a["opp"] = rng.choice([0, 10, 50, 100, 300, rng.randint(0, 300)])
        elif k in ("finish", "cancel", "void"):
            a["which"] = rng.choice(["cur", "cur", "prev"])
        elif k == "unstake":
            a["m"], a["amount"] = rng.choice(MARKETS), rng.choice([1, 10, 50, 300, rng.randint(1, 300)])
        elif k == "repay":
            a["amount"] = rng.choice([None, 1, 10, 50, 100, 500, 5000, rng.randint(1, 2000)])
        elif k == "buy":
            a["tid"] = rng.choice(BUYABLE[:12] + BUYABLE)   # 前 12 个更常被买（会撞 owned）
        elif k == "gift":
            a["tid"] = rng.choice(FREE)
        elif k == "clock":
            a["mode"] = rng.choice(["tick", "tick", "hours", "boundary", "boundary", "days"])
            a["sec"] = rng.randint(1, 900)
            a["h"] = rng.randint(1, 20)
            a["d"] = rng.choice([1, 1, 2, 3, 5, 7, 10])
            a["off"] = rng.choice([-3601, -3600, -3599, -1800, -60, -1, 0, 1, 1800, 3599, 3600])
        elif k == "mini_stage":
            a["m"] = rng.choice(MARKETS)
            a["add"] = rng.choice([10, 20, 50, 100, 300, rng.randint(1, 310)])
        elif k in ("mini_undo",):
            a["m"] = rng.choice(MARKETS)
        elif k == "mini_tick":
            a["dt"] = rng.choice([0.1, 0.5, 1.0, 1.49, 1.5, 1.51, 3.0])
        elif k == "mini_borrow":
            a["m"] = rng.choice(MARKETS)
            a["add"] = rng.choice([10, 50, 100, 200, 300])
        elif k == "mini_leave":
            a["how"] = rng.choice(["game", "user", "cancel", "quit"])
        acts.append(a)
    return acts


# ====================================================================== 假 PartySync（只给 BetsMini 用）
class FakeParty:
    def __init__(self, h):
        self.h = h
        self.ws = object()
        self.phase = "ChampSelect"
        self.lobby, self.peers = [], []
        self.party_rev = 0
        self.prev_round = ""
        self.settled_round = ""
        self.locked_snaps = {}
        self.calls = 0

    @property
    def round(self):
        return self.h.cur

    @property
    def coins(self):
        return self.h.c

    def bet_state(self):
        return ("settled", "") if self.h.cur in self.h.closed else ("open", "")

    def bet_place(self, market, add, borrow=False):
        self.calls += 1
        self.h.mini_placed += 1
        if self.h.cur in self.h.closed:
            raise C.CoinError("locked")
        have = self.h.c.data["escrow"].get(market, 0) if self.h.c.data["escrow"].get("round") == self.h.cur else 0
        if have + add < R_MIN:                        # party._check_add
            raise C.CoinError("bad_amount")
        if have + add > R_MAX:
            raise C.CoinError("max_stake")
        self.h.do_stake(market, add, borrow, via="mini")
        return {}

    def bet_preview(self, market, add):
        have = self.h.c.data["escrow"].get(market, 0) if self.h.c.data["escrow"].get("round") == self.h.cur else 0
        if have + add > R_MAX:
            raise C.CoinError("max_stake")
        if have + add < R_MIN:
            raise C.CoinError("bad_amount")
        return {"loan_room": self.h.c.loan_room(self.h.cur), "win_if_right": 0, "fee_if_right": 0}

    def party_view(self):
        st = self.bet_state()[0]
        return {"bets": {"state": st, "reason": "", "round": self.h.cur, "markets": [], "loan_room": 0},
                "balance": self.h.c.data["balance"], "members": []}


def install_fake_webview():
    import mini_fakes as F
    made = []

    def create_window(title, url=None, **kw):
        w = F.FakeWin(title, url, **kw)
        made.append(w)
        return w
    sys.modules["webview"] = types.SimpleNamespace(create_window=create_window, screens=[])
    return made


# ====================================================================== 执行器
MONEY_KEYS = ("balance",)


def real_state(c):
    d = c.data
    fe = d["fame"].get("escrow")
    p = d["loan"].get("pending")
    L = d["loan"]
    return {"bal": d["balance"], "esc": {"round": d["escrow"].get("round", ""), **{m: int(d["escrow"].get(m, 0) or 0) for m in MARKETS}},
            "duel": ({"round": fe["round"], "title": fe["title"], "amount": int(fe["amount"])} if isinstance(fe, dict) else None),
            "pending": ({"round": p["round"], "amount": int(p["amount"])} if p else None),
            "principal": L["principal"], "interest": L["interest"], "itot": L.get("interest_total", 0), "orig": L["orig"],
            "owned": sorted(d["fame"]["owned"])}


def model_state(m):
    return {"bal": m.bal, "esc": dict(m.esc), "duel": (dict(m.duel) if m.duel else None),
            "pending": (dict(m.pending) if m.pending else None), "principal": m.ln["principal"],
            "interest": m.ln["interest"], "itot": m.ln["itot"], "orig": m.ln["orig"], "owned": sorted(m.owned)}


def W_actual(c):
    d = c.data
    fe = d["fame"].get("escrow")
    p = d["loan"].get("pending")
    return d["balance"] + sum(int(d["escrow"].get(m, 0) or 0) for m in MARKETS) + (int(fe["amount"]) if isinstance(fe, dict) else 0) \
        - (int(p["amount"]) if p else 0) - d["loan"]["principal"] - d["loan"]["interest"]


def log_chain_ok(log):
    prev = None
    for i, e in enumerate(log):
        if prev is not None:
            want = prev if e["kind"] in C.DEBT_ONLY_KINDS else prev + e["amount"]
            if e["bal"] != want:
                return f"第 {i} 条 {e['kind']} bal={e['bal']} 期望 {want}"
        prev = e["bal"]
    return ""


IGNORE_RELOAD = {("today", "music_sec"), ("music_total_sec",), ("peak_earned",)}


def dict_diff(a, b, path=()):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            out += dict_diff(a.get(k, "<缺>"), b.get(k, "<缺>"), path + (k,))
    elif a != b:
        out.append((path, a, b))
    return out


class Harness:
    def __init__(self, seed, *, stop_on_fail=False, reload_every=50, mini=True, target=None, chaos=False):
        self.seed = seed
        self.chaos = chaos
        self.target = target
        self.i = -1
        rng = random.Random(seed * 7919 + 1)
        self.achs = rng.choice([(0, 0, 0), (300, 150, 30), (50, 20, 5), (5000, 3000, 800)])
        self.dir = tempfile.mkdtemp(prefix=f"ledger-{seed}-", dir=SHM)
        self.path = os.path.join(self.dir, "coins.json")
        self.clock = Clock(at(2026, 12, 4, 12))
        self.stop_on_fail = stop_on_fail
        self.reload_every = reload_every
        self.failures = []
        self.notes = {}
        self.n_round = 1
        self.cur = "g1"
        self.prev = ""
        self.dueled = set()          # 单挑先结了、押注还在 escrow 的 round
        self.closed = set()          # 已结算 / 已取消的 round（party 不会再往里下注）
        self.last_settled = ""
        self.mini_placed = 0
        self.stats = {}
        self.cov = {}
        self.err_ops = 0
        self.tags = []
        self.dirty_err = ""         # 业务错误之后内存被改了、但没落盘（见 step 末尾）
        self.c = self._new_coins()
        self.m = Model(self.clock(), self.achs)
        self.m.load(self.c.data, False)
        self.m.tally["income"] = W_actual(self.c)
        self.mini = None
        self.party = None
        if mini:
            self._mk_mini()

    # ---- 基础设施
    def _new_coins(self):
        holder = self

        def limit_source():
            f = holder.c.data["fame"]
            gifts = set(f.get("gifts") or ())
            return FM.owned_tiers([t for t in f.get("owned") or () if t not in gifts]), holder.achs
        return C.Coins(self.path, clock=self.clock, limit_source=limit_source)

    def _mk_mini(self):
        from seamstress import bets_mini as BM
        from seamstress.miniwin import Rect
        install_fake_webview()
        BM.config_mod.save_settings = lambda *a, **k: None
        g = {"language": "zh", "bets_mini": True, "bets_enabled": True, "loan_confirm": True}
        app = types.SimpleNamespace(cfg=types.SimpleNamespace(general=g), url="http://127.0.0.1:1/", window_ok=True,
                                    browser_mode=False, party=None)
        self.party = FakeParty(self)
        self.mclk = Clock(1000.0)
        mini = BM.BetsMini(app, self.party, clock=self.mclk, note_dir=self.dir)
        mini.threads = False
        mini.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
        mini.client_fn = lambda: Rect(320, 180, 1280, 720)
        self.mini = mini
        self.lost = 0
        orig = mini._void_pending

        def vp(why, _o=orig):
            lost = _o(why)
            self.lost += len(lost)
            return lost
        mini._void_pending = vp
        mini.on_phase("ChampSelect")

    def fail(self, inv, msg):
        raise Fail(inv, msg)

    def note(self, key, msg):
        self.notes.setdefault(key, [0, msg])
        self.notes[key][0] += 1

    def rnd_of(self, which, old=1):
        if which == "cur":
            return self.cur
        if which == "prev":
            return self.prev or self.cur
        return f"g{max(1, self.n_round - old)}"

    # ---- 同一入口跑真实 + 模型，比错误码
    def both(self, real_fn, model_fn, label):
        rerr = merr = None
        rout = mout = None
        try:
            rout = real_fn()
        except C.CoinError as e:
            rerr = e.code
        try:
            mout = model_fn()
        except C.CoinError as e:
            merr = e.code
        if rerr:
            self.err_ops += 1
            if rerr == "insufficient" and label.split("(")[0] in ("settle_duel", "void duel", "void bets", "settle_round",
                                                                    "cancel_round", "finish_round") \
                    or label.split("(")[0] in ("take_stake", "duel_stake") and self.c.data.get("round_acc") is None \
                    and self.m.acc is None and rerr == "insufficient" and self.c.data["loan"].get("pending") \
                    and self.c.data["escrow"].get("round") in ("", None) and self.c.data["loan"]["pending"].get("round") != self.cur:
                self.tags.append(f"第 {self.i} 步 {label} 收尾时抛 insufficient（round_acc 已弹出、pending 留成孤儿 → F-2）")
        if rerr != merr:
            self.fail("error_code", f"{label}: 真实 {rerr!r} vs 模型 {merr!r}")
        return rout, mout, rerr

    def do_stake(self, market, add, borrow, via="direct"):
        rnd = self.cur
        r, _, err = self.both(lambda: self.c.take_stake(rnd, market, add, borrow=borrow),
                              lambda: self.m.take_stake(rnd, market, add, borrow), f"take_stake({rnd},{market},{add},{borrow})")
        if err:
            raise C.CoinError(err)
        return r

    def deltas_for(self, a, rnd):
        """用 bets.settle_market 生成本机 delta / fee；同时核对零和：Σdelta + Σfee == 0（两两最小索取 + 5% 手续费）。"""
        e = self.c.data["escrow"]
        deltas, fees = {}, {}
        if e.get("round") != rnd:
            return deltas, fees
        for m in MARKETS:
            s = int(e.get(m, 0) or 0)
            if s <= 0 or a["mvoid"][m]:
                continue
            st = {"me": s}
            for i, x in enumerate(a["others"][m]):
                st[f"p{i}"] = x
            order = sorted(st)
            win = {order[i] for i in a["win"][m] if i < len(order)}
            d, f, pairs = B.settle_market(st, win, B.CLAIM[m])
            if sum(d.values()) + sum(f.values()) != 0:
                self.fail("zero_sum", f"settle_market 不零和：stakes={st} win={win} delta={d} fee={f}")
            if sum(a_ for _, _, a_ in pairs) != sum(-v for v in d.values() if v < 0):
                self.fail("zero_sum", f"pairs 与输家 delta 不符：{pairs} {d}")
            for p in st:
                if d[p] < -st[p]:
                    self.fail("zero_sum", f"{p} 输得比本金多：{d[p]} < -{st[p]}")
            deltas[m] = d["me"]
            if f["me"]:
                fees[m] = f["me"]
        return deltas, fees

    # ---- 单步
    def step(self, a):
        k = a["k"]
        self.stats[k] = self.stats.get(k, 0) + 1
        c, m = self.c, self.m
        err0 = self.err_ops
        if k == "launch":
            self.both(c.launch, lambda: (setattr(m, "launched", True), m.roll(), m.earn("launch"))[-1], "launch")
        elif k == "tarot":
            self.both(c.tarot, lambda: (m.roll(), m.earn("tarot"))[-1], "tarot")
        elif k == "music":
            self.both(lambda: c.music_tick(a["sec"]), lambda: m.music(a["sec"]), "music")
        elif k == "party":
            self.both(lambda: c.party_game(a["size"], a["early"]),
                      lambda: (m.roll(), 0 if a["size"] < 2 or a["early"] else m.earn("party_game"))[-1], "party")
        elif k == "unlock":
            items = [{"id": "", "kind": "personal" if kk == "hidden" else kk, "rarity": r, "handwritten": kk == "hidden"}
                     for kk, r in a["items"]]
            self.both(lambda: c.unlocks(items), lambda: m.unlocks(a["items"]), "unlock")
        elif k == "welcome":
            items = None if a["items"] is None else [{"kind": "personal" if kk == "hidden" else kk, "rarity": r,
                                                      "handwritten": kk == "hidden"} for kk, r in a["items"]]
            self.both(lambda: c.welcome(items), lambda: m.welcome(a["items"]), "welcome")
        elif k == "newround":
            if self.mini is not None:
                self._mini_leave("game")
            self.n_round += 1
            self.prev, self.cur = self.cur, f"g{self.n_round}"
            if self.mini is not None:
                self.mini.on_phase("Lobby")
                self.mini.on_phase("ChampSelect")
        elif k == "stake":
            if self.cur in self.closed:
                return
            try:
                self.do_stake(a["m"], a["add"], a["borrow"])
            except C.CoinError:
                pass
        elif k == "duel":
            rnd = self.cur
            if rnd in self.closed:
                return
            self.both(lambda: c.duel_stake(rnd, a["title"], a["amount"], borrow=a["borrow"]),
                      lambda: m.duel_stake(rnd, a["title"], a["amount"], a["borrow"]), "duel_stake")
        elif k in ("settle", "settle_again", "crash_after_settle"):
            if k == "settle_again":
                rnd = self.last_settled
                if not rnd:
                    return
            else:
                rnd = self.rnd_of(a["which"], a["old"])
            c.balance; m.roll()                  # 先把换日（启动币 / 计息）做掉，下面的前后对比只看结算本身
            deltas, fees = self.deltas_for(a, rnd)
            has_esc = c.data["escrow"].get("round") == rnd
            have_duel = isinstance(c.data["fame"].get("escrow"), dict) and c.data["fame"]["escrow"].get("round") == rnd
            finish = (not have_duel) and k != "crash_after_settle"
            W0, b0 = W_actual(c), c.data["balance"]
            pend0 = m.pending_for(rnd)
            was_closed0 = rnd in self.closed
            self.both(lambda: c.settle_round(rnd, deltas, fees, void=a["void"], finish=finish),
                      lambda: m.settle_round(rnd, deltas, fees, a["void"], finish), f"settle_round({rnd})")
            was_closed = was_closed0                 # 这一局已经结过 / 取消过（party 不会再往里下注）
            noop = (not has_esc or was_closed) and not (finish and pend0)
            if noop:
                self.cov["settle_noop_checked"] = self.cov.get("settle_noop_checked", 0) + 1
            if noop:
                # 已结算 / 不存在的 round：必须是空操作
                if (c.data["balance"], W_actual(c)) != (b0, W0) and k != "crash_after_settle":
                    self.fail("double_settle", f"{k} {rnd}：escrow 里没有这一局，余额 {b0}→{c.data['balance']}，W {W0}→{W_actual(c)}")
            if has_esc:
                self.closed.add(rnd)
                self.last_settled = rnd
            if k == "crash_after_settle":
                self.tags.append(f"第 {self.i} 步 crash_after_settle：settle_round(finish=False) 之后进程崩溃重启（F-1）")
                self.reload(crash=True)
        elif k == "duel_settle":
            rnd = self.cur
            if not self.chaos and c.data["escrow"].get("round") == rnd:
                return               # party.settle_game：押注先结、单挑后结；--chaos 时允许单挑先结
            fe = c.data["fame"].get("escrow")
            s = int(fe["amount"]) if isinstance(fe, dict) and fe.get("round") == rnd else 0
            o = a["opp"]
            void = a["out"] == "void"
            if a["out"] == "win":
                gross = min(o, s); fee = C.bet_fee(gross); delta = gross - fee
                od = -gross
            elif a["out"] == "lose":
                gross = min(o, s); fee = 0; delta = -gross
                od = gross - C.bet_fee(gross)
                if od + C.bet_fee(gross) + delta != 0:
                    self.fail("zero_sum", "duel")
            else:
                fee = delta = 0
            # party.settle_game 的顺序：押注先 settle_round(finish=False)，单挑后 finish=True。押注还在 escrow 时
            # 单挑只结不收尾（finish=False），否则借款会被提前按单挑那部分注销（见探针 duel_finish_before_bets）
            bets_open = c.data["escrow"].get("round") == rnd
            fin = self.chaos or not bets_open
            if self.chaos and c.data["escrow"].get("round") == rnd and m.pending_for(rnd) and s:
                self.tags.append(f"第 {self.i} 步 settle_duel({rnd}, finish=True) 时押注还没结（F-3）")
            self.both(lambda: c.settle_duel(rnd, delta, fee, void=void, finish=fin),
                      lambda: m.settle_duel(rnd, delta, fee, void, fin), f"settle_duel({rnd})")
            if s and not bets_open:
                self.closed.add(rnd)
        elif k == "finish":
            rnd = self.rnd_of(a["which"])
            fe = c.data["fame"].get("escrow")
            if c.data["escrow"].get("round") == rnd or (isinstance(fe, dict) and fe.get("round") == rnd):
                if not self.chaos:
                    return           # party 只在押注、单挑都结完以后才 finish_round；--chaos 时不守这个顺序
                if m.pending_for(rnd) and m.acc and m.acc["round"] == rnd:
                    self.tags.append(f"第 {self.i} 步 finish_round({rnd}) 时本局还有注没结（F-3）")

            W0 = W_actual(c)
            r, mo, _ = self.both(lambda: c.finish_round(rnd), lambda: (m.roll(), m.finish(rnd))[-1], f"finish_round({rnd})")
            if (r or mo) and (not r or not mo or {kk: r[kk] for kk in ("repay", "fee", "debt")} != mo):
                self.fail("finish_result", f"finish_round({rnd}) 真实 {r} vs 模型 {mo}")
        elif k in ("cancel", "void"):
            rnd = self.rnd_of(a["which"])
            c.balance; m.roll()
            d = c.data
            stake = sum(int(d["escrow"].get(mm, 0) or 0) for mm in MARKETS) if d["escrow"].get("round") == rnd else 0
            fe = d["fame"].get("escrow")
            dstake = int(fe["amount"]) if isinstance(fe, dict) and fe.get("round") == rnd else 0
            p = d["loan"].get("pending")
            L = int(p["amount"]) if p and p.get("round") == rnd else 0
            acc = d.get("round_acc") if isinstance(d.get("round_acc"), dict) and d["round_acc"].get("round") == rnd else None
            b0, W0, debt0 = d["balance"], W_actual(c), c.data["loan"]["principal"] + c.data["loan"]["interest"]
            if k == "cancel":
                self.both(lambda: c.cancel_round(rnd), lambda: m.cancel_round(rnd), f"cancel_round({rnd})")
            else:
                if dstake:          # 押注整局作废 + 单挑作废（party：settle_round(void) + settle_duel(void)）
                    self.both(lambda: c.settle_round(rnd, None, None, void=True, finish=False),
                              lambda: m.settle_round(rnd, None, None, True, False), "void bets")
                    self.both(lambda: c.settle_duel(rnd, void=True, finish=True),
                              lambda: m.settle_duel(rnd, 0, 0, True, True), "void duel")
                else:
                    self.both(lambda: c.settle_round(rnd, None, None, void=True, finish=True),
                              lambda: m.settle_round(rnd, None, None, True, True), "void bets")
            self.m.roll()
            if (stake or dstake) and acc is None and debt0 == c.data["loan"]["principal"] + c.data["loan"]["interest"]:
                # 作废后本金全数退回：余额 = 原余额 + 本局全部本金 − 本局借款（借的那部分还给借款方，一枚不多一枚不少）
                self.cov["void_refund_checked"] = self.cov.get("void_refund_checked", 0) + 1
                want = b0 + stake + dstake - L
                if c.data["balance"] != want or c.data["escrow"].get("round") == rnd or \
                        (p and c.data["loan"].get("pending") and c.data["loan"]["pending"].get("round") == rnd):
                    self.fail("void_refund", f"{k} {rnd}：本金 {stake}+单挑 {dstake}、本局借款 {L}；余额 {b0}→{c.data['balance']}，期望 {want}")
            if stake or dstake:
                self.closed.add(rnd)
        elif k == "unstake":
            rnd = self.cur
            self.both(lambda: c.unstake(rnd, a["m"], a["amount"]), lambda: m.unstake(rnd, a["m"], a["amount"]), "unstake")
        elif k == "rebind":
            if self.cur in self.closed:
                return
            old, new = self.cur, self.cur + "x"
            self.both(lambda: c.rebind(old, new), lambda: m.rebind(old, new), "rebind")
            self.cur = new
        elif k == "repay":
            self.both(lambda: c.repay(a["amount"]), lambda: m.repay(a["amount"]), f"repay({a['amount']})")
        elif k == "buy":
            tid = a["tid"]
            self.both(lambda: c.buy_title(tid, PRICE[tid], tid, tid), lambda: m.buy(tid, PRICE[tid]), f"buy({tid})")
        elif k == "gift":
            self.both(lambda: c.grant_titles([a["tid"]]), lambda: m.gift(a["tid"]), "gift")
        elif k == "clock":
            t = self.clock.t
            if a["mode"] == "tick":
                t += a["sec"]
            elif a["mode"] == "hours":
                t += a["h"] * 3600
            elif a["mode"] == "days":
                t += a["d"] * 86400 + a["sec"]
            else:
                t = C.next_boundary_t(t) + a["off"]
                if t <= self.clock.t:
                    t = self.clock.t + 1
            self.clock.t = t
            m.now = t
        elif k == "reload":
            self.reload()
        elif k.startswith("mini_") or k == "drain":
            self.mini_step(a)
        # ---- 业务错误之后：内存里的账有没有被改了却没落盘（coins 的错误分支不回滚、不保存）
        if self.err_ops != err0 and not self.dirty_err:
            try:
                with open(self.path, encoding="utf-8") as fp:
                    disk = json.load(fp)
            except FileNotFoundError:
                disk = None
            if disk is not None:
                dd = [x for x in dict_diff(disk, c.data) if x[0][:1] in (("balance",), ("escrow",), ("loan",))
                      or x[0][:2] == ("fame", "escrow")]
                if dd:
                    self.dirty_err = f"第 {self.i} 步 {json.dumps(a, ensure_ascii=False)} 报错后内存≠磁盘：" + \
                        str([("/".join(map(str, p)), x, y) for p, x, y in dd[:4]])
        # ---- 每步不变量
        self.check(k)

    def check(self, k):
        c, m = self.c, self.m
        d = c.data
        if d["balance"] < 0:
            self.fail("nonneg", f"余额为负 {d['balance']}")
        L = d["loan"]
        if L["principal"] < 0 or L["interest"] < 0:
            self.fail("nonneg", f"欠款为负 {L}")
        if L["principal"] + L["interest"] > 0 and L.get("interest_total", 0) > L["orig"] // 2:
            self.fail("interest_cap", f"累计利息 {L.get('interest_total')} > 本金 {L['orig']} × 50%")
        p = L.get("pending")
        if p and int(p.get("amount", 0)) < 0:
            self.fail("nonneg", f"pending 为负 {p}")
        rs, ms = real_state(c), model_state(m)
        if rs != ms:
            diff = {kk: (rs[kk], ms[kk]) for kk in rs if rs[kk] != ms[kk]}
            self.fail("model", f"真实 vs 模型 不一致（真实, 模型）：{diff}")
        wa, wt = W_actual(c), m.W_tally()
        if wa != wt:
            why = ("；根因候选：" + self.tags[-1]) if self.tags else ""
            fx = why[why.rfind("F-"):why.rfind("F-") + 3] if why else ""
            self.fail(f"conservation[{fx}]" if fx else "conservation", f"W_actual={wa} W_tally={wt}（差 {wa - wt}）；tally={m.tally}{why}")
        err = log_chain_ok(d["log"])
        if err:
            self.fail("log_chain", err)

    def reload(self, crash=False):
        self.cov["reloads"] = self.cov.get("reloads", 0) + 1
        """从磁盘重新构造 Coins（模拟重启）：磁盘上的账目必须与内存一致；之后用新对象继续。"""
        c = self.c
        c.balance                        # 先让旧对象把换日 / 计息做完（新对象的 __init__ 也会做），比对的是同一时刻
        self.m.roll()
        old = copy.deepcopy(c.data)
        c2 = self._new_coins()
        new = c2.data
        diffs = [x for x in dict_diff(old, new) if x[0] not in IGNORE_RELOAD and x[0][:1] != ("log",)]
        money = [x for x in diffs if x[0][:1] in (("balance",), ("escrow",), ("loan",), ("round_acc",))
                 or x[0][:2] in (("fame", "escrow"), ("fame", "owned"))]
        self.c = c2
        if self.party is not None:
            pass
        self.m.launched = False
        self.m.today["music_sec"] = int(c2.data["today"].get("music_sec", 0))   # 设计如此：没落盘的听歌秒数（< 60 秒）重启丢掉
        wd = W_actual(c2) - W_actual(c)
        if diffs:
            self.m.load(c2.data, False)
            self.m.tally["income"] += wd          # 以磁盘为准继续（W 差额在消息里报）
        if money or old.get("log") != new.get("log"):
            # 软失败：记下、以磁盘为准继续跑（不触发 resync），这样后面的问题不会被它挡住
            msg = f"重读后账目与内存不一致（W 磁盘−内存 = {wd}）：{[('/'.join(map(str, p)), a, b) for p, a, b in money[:6]]}" \
                + ("" if old.get("log") == new.get("log") else "；流水也不一致")
            inv = "reload"
            if self.dirty_err:
                inv, msg = "unsaved_after_error", msg + "；根因：" + self.dirty_err
            self.failures.append({"step": self.i, "inv": inv, "msg": msg, "action": {"k": "reload"}, "soft": True})
        self.dirty_err = ""

    # ---- 押注小窗
    def _mini_leave(self, how):
        mini = self.mini
        if how == "game":
            mini.on_phase("GameStart")
        elif how == "user":
            mini.user_close()
        elif how == "cancel":
            mini.on_phase("Lobby")
        elif how == "quit":
            mini.hide_now("off")
        mini.hide()                   # 立即销毁（不等退场动画）
        mini.closing = ""

    def mini_step(self, a):
        mini, c, m = self.mini, self.c, self.m
        if mini is None:
            return
        c.balance                     # 页面请求会读余额（触发真实换日）；模型同步换日
        m.roll()
        k = a["k"]
        b0, W0, placed0, lost0 = c.data["balance"], W_actual(c), self.mini_placed, self.lost
        pend0 = dict(mini._pending)
        if k == "mini_stage":
            if mini.win is None:
                mini.on_phase("ChampSelect")
                mini.check()
            try:
                mini.stage(a["m"], a["add"])
            except C.CoinError:
                pass
            if (c.data["balance"], W_actual(c)) != (b0, W0) and self.mini_placed == placed0:
                self.fail("mini_undo", f"stage 期间（撤回期内）余额就变了：{b0}→{c.data['balance']}")
        elif k == "mini_undo":
            r = mini.undo(a["m"])
            if r["undone"]:
                self.mclk.t += 3.0               # 撤回后过了原定的到点时间：不能再发出（别的盘口到点照发）
                due = [mm for mm, p in mini._pending.items() if p["deadline"] <= self.mclk.t]
                mini.step()
                if self.mini_placed - placed0 != len(due):
                    self.fail("mini_undo", f"撤回了 {a['m']}；别的盘口到点 {len(due)} 笔，bet_place 却调了 {self.mini_placed - placed0} 次")
        elif k == "mini_tick":
            self.mclk.t += a["dt"]
            due = [mm for mm, p in mini._pending.items() if p["deadline"] <= self.mclk.t]
            mini.step()
            if self.mini_placed - placed0 != len(due):
                self.fail("mini_fire", f"到点 {len(due)} 笔，实际调用 bet_place {self.mini_placed - placed0} 次")
        elif k == "mini_borrow":
            if mini.win is None:
                return
            try:
                mini.borrow(a["m"], a["add"])
            except C.CoinError:
                pass
        elif k == "mini_leave":
            self._mini_leave(a["how"])
            if self.mini_placed != placed0:
                self.fail("mini_void", "收起时仍发出了撤回期里的注")
            if mini._pending:
                self.fail("mini_void", f"收起后撤回期里还留着 {list(mini._pending)}（之后会被发出）")
            if self.lost - lost0 != len(pend0):
                self.fail("mini_void", f"收起时撤回期里有 {len(pend0)} 笔，作废记了 {self.lost - lost0} 笔")
            if (c.data["balance"], W_actual(c)) != (b0, W0):
                self.fail("mini_void", f"作废撤回期的注却动了币：{b0}→{c.data['balance']}")
        elif k == "drain":                   # 让撤回期全部到点
            self.mclk.t += 2.0
            n = len(mini._pending)
            mini.step()
            if self.mini_placed - placed0 != n:
                self.fail("mini_fire", f"drain：{n} 笔到点，调用 {self.mini_placed - placed0} 次")

    # ---- 整串
    def run(self, actions, progress=0):
        t0 = time.time()
        for i, a in enumerate(actions):
            self.i = i
            nf = len(self.failures)
            try:
                self.step(a)
                if self.reload_every and i % self.reload_every == self.reload_every - 1:
                    self.reload()
                    self.check("reload_periodic")
            except Fail as f:
                self.failures.append({"step": i, "inv": f.inv, "msg": f.msg, "action": a})
                if self.stop_on_fail and self.target in (None, f.inv):   # shrink 时别的类别的失败照常 resync 往下跑
                    return self.failures
                self.resync()
            except Exception as e:                       # 产品代码抛了非业务异常
                self.failures.append({"step": i, "inv": "crash", "msg": f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=6)}",
                                      "action": a})
                if self.stop_on_fail and self.target in (None, "crash"):
                    return self.failures
                self.resync()
            if self.stop_on_fail and len(self.failures) > nf and self.failures[-1].get("soft") \
                    and self.target in (None, self.failures[-1]["inv"]):
                return self.failures
            if progress and i and i % progress == 0:
                print(f"  … {i} 步 {time.time() - t0:.1f}s 失败 {len(self.failures)}", flush=True)
        return self.failures

    def resync(self):
        self.tags = []
        self.m.load(self.c.data, self.c._launched)
        self.m.now = self.clock()
        self.m.tally = {"income": W_actual(self.c), "bet_net": 0, "duel_net": 0, "loan_fee": 0, "interest": 0, "bought": 0}
        if self.mini is not None:
            self.mini._pending = {}

    def close(self):
        if self.mini is not None:
            try:
                self.mini.hide()
            except Exception:
                pass
        shutil.rmtree(self.dir, ignore_errors=True)


# ====================================================================== shrink（ddmin，只删动作）
RELOAD_EVERY = [50]
CHAOS = [False]


def first_fail(actions, seed, mini, inv=None):
    h = Harness(seed, stop_on_fail=True, mini=mini, target=inv, reload_every=RELOAD_EVERY[0], chaos=CHAOS[0])
    try:
        fs = h.run(actions)
    finally:
        h.close()
    fs = [f for f in fs if inv is None or f["inv"] == inv]
    return fs[0] if fs else None


def shrink(actions, seed, mini, inv, budget_s=240):
    t0 = time.time()
    if RELOAD_EVERY[0]:          # 把周期性重读展开成显式动作，删动作时不会挪动重读的位置
        ex = []
        for i, a in enumerate(actions):
            ex.append(a)
            if i % RELOAD_EVERY[0] == RELOAD_EVERY[0] - 1:
                ex.append({"k": "reload"})
        actions = ex
        RELOAD_EVERY[0] = 0
    f = first_fail(actions, seed, mini, inv)
    if f is None:
        return actions, None
    cur = actions[: f["step"] + 1]
    n = 2
    while len(cur) >= 2 and time.time() - t0 < budget_s:
        chunk = max(1, len(cur) // n)
        reduced = False
        i = 0
        while i < len(cur):
            cand = cur[:i] + cur[i + chunk:]
            ff = first_fail(cand, seed, mini, inv) if cand else None
            if ff is not None:
                cur = cand[: ff["step"] + 1]
                reduced = True
                f = ff
            else:
                i += chunk
            if time.time() - t0 > budget_s:
                break
        if not reduced:
            if chunk == 1:
                break
            n = min(len(cur), n * 2)
    f = first_fail(cur, seed, mini, inv)
    return cur, f


# ====================================================================== 并发
def concurrent(seed, threads=4, ops=3000, serialize=False, trace=False):
    """4 个线程同时下注 / 撤注 / 结算 / 取消 / 还款 / 收入 / 买称号（同一个 Coins，时钟固定、不跨天 → 无利息）。
    守恒：W_final − W_0 == Σ收入 + Σ押注净额 + Σ单挑净额 − Σ借款手续费 − Σ买称号（全部取自各调用的返回值）。"""
    d = tempfile.mkdtemp(prefix="ledger-conc-", dir=SHM)
    path = os.path.join(d, "coins.json")
    clk = Clock(at(2026, 12, 4, 12))
    c = C.Coins(path, clock=clk)
    c.welcome(None)
    W0 = W_actual(c)
    lock = threading.Lock()
    tally = {"income": 0, "net": 0, "fee": 0, "bought": 0}
    rounds = {"n": 1}
    closed = set()
    errors = []
    hist = []
    settle_errs = {}

    def add(k, v):
        with lock:
            tally[k] += v

    def loanfee(res):
        pass                                      # 手续费改由下面包住 _finish 统一记（take_stake / cancel 内部的收尾也算到）

    _fin = c._finish

    def finish_tap(rnd, _f=_fin):                 # 只在这个对象上包一层（不改产品文件）：所有 round 收尾的 1 枚手续费
        res = _f(rnd)
        if isinstance(res, dict):
            tally["fee"] += int(res.get("fee", 0))   # 在 Coins 锁内调用，不需要再加锁
        return res
    c._finish = finish_tap

    def worker(i):
        rng = random.Random(seed * 100 + i)
        for _ in range(ops):
            rnd = f"r{rounds['n']}"
            k = rng.choice(["stake", "stake", "stake", "settle", "cancel", "unstake", "music", "unlock", "repay",
                            "buy", "duel", "duel_settle", "newround", "finish", "launch"])
            if k in ("stake", "duel", "cancel", "unstake") and rnd in closed:
                continue                          # party：结算过的 round 不再下注 / 取消（settled_round）
            if serialize:                         # 调试：每个操作整体串行（交错顺序仍由 4 个线程决定）
                with c.lock:
                    w0, f0 = W_actual(c), dict(tally)
                    snap = copy.deepcopy(c.data) if trace else None
                    last = c.data["log"][-1] if c.data["log"] else None
                    op(k, rnd, rng)
                    lg = c.data["log"]
                    j = next((i for i in range(len(lg) - 1, -1, -1) if lg[i] is last), -1)
                    hist.append((k, rnd, [(e["kind"], e["amount"], e.get("round")) for e in lg[j + 1:]],
                                 "pend", (c.data["loan"]["pending"] or {}).get("amount"), "acc", c.data.get("round_acc"),
                                 "esc", c.data["escrow"]["round"], "duel", (c.data["fame"].get("escrow") or {}).get("round")))
                    dw = W_actual(c) - w0
                    exp = (tally["income"] - f0["income"]) + (tally["net"] - f0["net"]) - (tally["bought"] - f0["bought"]) \
                        - (tally["fee"] - f0["fee"])
                    if dw != exp and trace and not errors:
                        errors.append("hist=\n" + "\n".join(map(str, hist[-14:])) + f" log={[(e['kind'], e['amount'], e.get('round')) for e in c.data['log'][-14:]]}")
                        errors.append(f"{k} {rnd} dW={dw} exp={exp} before esc={snap['escrow']} duel={snap['fame'].get('escrow')} "
                                      f"pending={snap['loan']['pending']} acc={snap.get('round_acc')} | after esc={c.data['escrow']} "
                                      f"duel={c.data['fame'].get('escrow')} pending={c.data['loan']['pending']} acc={c.data.get('round_acc')} "
                                      f"log={[(e['kind'], e['amount'], e.get('round')) for e in c.data['log'][-5:]]}")
                continue
            op(k, rnd, rng)

    def op(k, rnd, rng):
        if True:
            try:
                if k in ("stake", "duel", "cancel", "unstake"):
                    with c.lock:                  # closed 的判断和下注在同一把锁里（party 的 settled_round 也是先判断再下注）
                        if rnd in closed:
                            return
                        if k == "stake":
                            c.take_stake(rnd, rng.choice(MARKETS), rng.choice([10, 20, 50, 100]), borrow=rng.random() < 0.5)
                        elif k == "duel":
                            c.duel_stake(rnd, "hf_t", rng.choice([0, 20, 50]), borrow=rng.random() < 0.5)
                        elif k == "cancel":
                            c.cancel_round(rnd)
                        else:
                            c.unstake(rnd, rng.choice(MARKETS), rng.randint(1, 60))
                elif k == "settle":
                    e = c.escrow_view()
                    if e.get("round") != rnd:
                        return
                    dl = {m: rng.choice([-1, 1]) * rng.randint(0, int(e.get(m, 0) or 0)) for m in MARKETS}
                    with c.lock:                  # 同一把锁里读 escrow + 结算，delta 不会超过本金
                        e = c.data["escrow"]
                        if e.get("round") != rnd:
                            return
                        dl = {m: max(-int(e.get(m, 0) or 0), dl[m]) for m in MARKETS if int(e.get(m, 0) or 0) > 0}
                        fees = {m: C.bet_fee(v) for m, v in dl.items() if v > 0}
                        dl = {m: (v - fees.get(m, 0)) for m, v in dl.items()}
                        fe = c.data["fame"].get("escrow")
                        out = c.settle_round(rnd, dl, fees, finish=not (isinstance(fe, dict) and fe.get("round") == rnd))
                        closed.add(rnd)
                    add("net", out["net"])
                    loanfee(out.get("loan"))
                elif k == "cancel":
                    c.cancel_round(rnd)
                elif k == "unstake":
                    c.unstake(rnd, rng.choice(MARKETS), rng.randint(1, 60))
                elif k == "music":
                    add("income", c.music_tick(rng.choice([60, 600, 900])))
                elif k == "launch":
                    add("income", c.launch())
                elif k == "unlock":
                    add("income", c.unlocks([{"kind": "personal", "rarity": "gold"}]))
                elif k == "repay":
                    c.repay(rng.choice([None, 10, 100]))
                elif k == "buy":
                    tid = rng.choice(BUYABLE)
                    c.buy_title(tid, PRICE[tid])
                    add("bought", PRICE[tid])
                elif k == "duel":
                    c.duel_stake(rnd, "hf_t", rng.choice([0, 20, 50]), borrow=rng.random() < 0.5)
                elif k == "duel_settle":
                    with c.lock:
                        fe = c.data["fame"].get("escrow")
                        if not isinstance(fe, dict) or fe.get("round") != rnd:
                            return
                        s = int(fe["amount"])
                        g = rng.randint(0, s)
                        fin = c.data["escrow"].get("round") != rnd       # party 顺序：押注先结
                        closed.add(rnd)
                        if rng.random() < 0.5:
                            fee = C.bet_fee(g)
                            out = c.settle_duel(rnd, g - fee, fee, finish=fin)
                        else:
                            out = c.settle_duel(rnd, -g, 0, finish=fin)
                    add("net", out["net"])
                    loanfee(out.get("loan"))
                elif k == "newround":
                    with lock:
                        rounds["n"] += 1
                elif k == "finish":
                    with c.lock:
                        fe = c.data["fame"].get("escrow")
                        if c.data["escrow"].get("round") == rnd or (isinstance(fe, dict) and fe.get("round") == rnd):
                            return
                        loanfee(c.finish_round(rnd))
            except C.CoinError as e:
                if k in ("settle", "duel_settle", "finish", "cancel"):     # 结算 / 收尾不该抛业务错误
                    with lock:
                        settle_errs[f"{k}:{e.code}"] = settle_errs.get(f"{k}:{e.code}", 0) + 1
            except Exception as e:                 # noqa: BLE001
                errors.append(f"{k}: {type(e).__name__}: {e}")
    t0 = time.time()
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    # 收尾：把最后一局作废，借款注销
    with c.lock:
        rnd = c.data["escrow"].get("round") or ((c.data["fame"].get("escrow") or {}).get("round"))
    if rnd:
        c.cancel_round(rnd)
    el = time.time() - t0
    res = {"threads": threads, "ops": threads * ops, "secs": round(el, 1), "errors": errors[:5], "n_errors": len(errors),
           "settle_coin_errors": settle_errs}
    W1 = W_actual(c)
    want = W0 + tally["income"] + tally["net"] - tally["fee"] - tally["bought"]
    res["W0"], res["W1"], res["want"] = W0, W1, want
    res["conservation"] = W1 == want
    res["nonneg"] = c.data["balance"] >= 0
    res["log_chain"] = log_chain_ok(c.data["log"]) or "ok"
    c2 = C.Coins(path, clock=clk)
    res["reload_equal"] = [("/".join(map(str, p)), a, b) for p, a, b in dict_diff(c.data, c2.data)
                           if p not in IGNORE_RELOAD][:5]
    shutil.rmtree(d, ignore_errors=True)
    return res


def concurrent_mini(seed, threads=4, secs=8.0):
    """押注小窗真线程：watch 循环（threads=True）在后台到点发出，4 个线程同时 stage / undo / borrow，最后开局收起。
    账：每一笔成功放进撤回期的注，结局只能是「发出（bet_place 调一次）」「撤回」「作废」三者之一；余额 / W 守恒。"""
    from seamstress import bets_mini as BM
    from seamstress.miniwin import Rect
    install_fake_webview()
    BM.config_mod.save_settings = lambda *a, **k: None
    BM.UNDO_SECS = 0.03                           # 只改本进程里的常量（脚本内），不改产品文件
    d = tempfile.mkdtemp(prefix="ledger-mini-", dir=SHM)
    clk = Clock(at(2026, 12, 4, 12))
    holder = types.SimpleNamespace(cur="cs-1", closed=set(), mini_placed=0)
    c = C.Coins(os.path.join(d, "coins.json"), clock=clk)
    c.welcome(None)
    holder.c = c
    W0 = W_actual(c)
    plock = threading.Lock()
    placed = {"ok": 0, "err": 0}

    def do_stake(market, add, borrow, via=""):
        try:
            c.take_stake(holder.cur, market, add, borrow=borrow)
            with plock:
                placed["ok"] += 1
        except C.CoinError:
            with plock:
                placed["err"] += 1
            raise
    holder.do_stake = do_stake
    party = FakeParty(holder)
    tl = threading.local()
    calls = {"fire": 0, "direct": 0}
    _bp = party.bet_place

    def bet_place(market, add, borrow=False):
        with plock:
            calls["direct" if getattr(tl, "direct", False) else "fire"] += 1
        return _bp(market, add, borrow)
    party.bet_place = bet_place
    g = {"language": "zh", "bets_mini": True, "bets_enabled": True, "loan_confirm": False}
    app = types.SimpleNamespace(cfg=types.SimpleNamespace(general=g), url="http://127.0.0.1:1/", window_ok=True,
                                browser_mode=False, party=party)
    mini = BM.BetsMini(app, party, clock=time.monotonic, note_dir=d)
    mini.threads = True
    mini.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
    mini.client_fn = lambda: Rect(320, 180, 1280, 720)
    cnt = {"staged": 0, "undone": 0, "lost": 0, "stage_err": 0}
    orig = mini._void_pending

    def vp(why, _o=orig):
        lost = _o(why)
        with plock:
            cnt["lost"] += len(lost)
        return lost
    mini._void_pending = vp
    rounds = 0
    t_end = time.time() + secs
    errors = []

    stop = threading.Event()

    def worker(i):
        rng = random.Random(seed * 31 + i)
        while not stop.is_set():
            mk = rng.choice(MARKETS)
            try:
                if rng.random() < 0.7:
                    r = mini.stage(mk, rng.choice([10, 20, 50]))
                    if "borrow" not in r:
                        with plock:
                            cnt["staged"] += 1
                    if rng.random() < 0.4:
                        time.sleep(rng.random() * 0.04)
                        if mini.undo(mk)["undone"]:
                            with plock:
                                cnt["undone"] += 1
                elif rng.random() < 0.15:
                    tl.direct = True
                    try:
                        mini.borrow(mk, 10)
                    finally:
                        tl.direct = False
            except C.CoinError:
                with plock:
                    cnt["stage_err"] += 1
            except Exception as e:                 # noqa: BLE001
                errors.append(f"{type(e).__name__}: {e}")
            time.sleep(0.005 + rng.random() * 0.02)

    t0 = time.time()
    while time.time() < t_end:
        rounds += 1
        mini.on_phase("ChampSelect")
        mini.check()
        mini._on_loaded() if hasattr(mini, "_on_loaded") else None
        stop.clear()
        ts = [threading.Thread(target=worker, args=(i,)) for i in range(threads)]
        for t in ts:
            t.start()
        time.sleep(random.Random(seed + rounds).uniform(0.2, 0.8))
        mini._leave_for_game()                    # 开局：撤回期里的注作废（worker 还在并发 stage / undo）
        time.sleep(0.05)
        stop.set()
        for t in ts:
            t.join()
        time.sleep(0.1)
        mini.hide()
        mini.closing = ""
        mini.phase = "Lobby"
        # 本局按作废结掉（不考察结算，只看撤回期的账）
        c.cancel_round(holder.cur)
        holder.cur = f"cs-{rounds + 1}"
    time.sleep(0.2)
    res = {"secs": round(time.time() - t0, 1), "rounds": rounds, **cnt, "bet_place_ok": placed["ok"],
           "bet_place_err": placed["err"], "errors": errors[:5]}
    # borrow() 直接发出的注也走 bet_place（不经撤回期），所以「发出」= 撤回期到点 + borrow 直接发
    res["W_ok"] = W_actual(c) == W0
    res["W0"], res["W1"] = W0, W_actual(c)
    res["nonneg"] = c.data["balance"] >= 0
    res["log_chain"] = log_chain_ok(c.data["log"]) or "ok"
    res.update(fire_calls=calls["fire"], direct_calls=calls["direct"])
    # 每一笔放进撤回期的注只能有一个结局：到点发出 / 撤回 / 作废
    res["undo_accounting"] = cnt["staged"] == calls["fire"] + cnt["undone"] + cnt["lost"]
    shutil.rmtree(d, ignore_errors=True)
    return res


# ====================================================================== 探针（不进随机序列的单点问题）
def probes():
    out = {}
    d = tempfile.mkdtemp(prefix="ledger-probe-", dir=SHM)
    p = os.path.join(d, "c.json")
    clk = Clock(at(2026, 12, 4, 12))
    # 1) 结算后的 round 在 Coins 层能不能再下注 + 再结算（party 层用 settled_round 挡）
    c = C.Coins(p, clock=clk)
    c.data["balance"] = 500
    c.take_stake("g1", "dmg", 100)
    c.settle_round("g1", {"dmg": 50}, {"dmg": 3})
    b = c.balance
    try:
        c.take_stake("g1", "dmg", 100)
        r = c.settle_round("g1", {"dmg": 50}, {"dmg": 3})
        out["restake_settled_round"] = f"Coins 层接受：同一 round g1 第二次下注并结算，余额 {b}→{c.balance}（back={r['back']}）"
    except C.CoinError as e:
        out["restake_settled_round"] = f"Coins 层拒绝：{e.code}"
    # 2) 结算（finish=False）后崩溃 → 重启 → 下一局下注：本局借款是否被白白注销
    os.remove(p)
    c = C.Coins(p, clock=clk)
    c.take_stake("g1", "dmg", 200, borrow=True)          # 余额 0，借 200
    c.settle_round("g1", {"dmg": -200}, finish=False)    # 输光；有单挑时 party 先 finish=False
    c2 = C.Coins(p, clock=clk)                            # 崩溃重启（单挑结算 / finish_round 没跑到）
    pend = c2.data["loan"]["pending"]
    c2.data["balance"] = 50
    c2._save()
    try:
        c2.take_stake("g2", "dmg", 10)
    except C.CoinError:
        pass
    out["crash_between_settle_and_finish"] = {"pending_after_restart": pend, "debt_after_next_bet": c2.debt(),
                                              "pending_after_next_bet": c2.data["loan"]["pending"],
                                              "round_acc_left": c2.data.get("round_acc")}
    # 3) 失败的 take_stake（max_stake）之前已在内存里把旧局作废，但没落盘
    os.remove(p)
    c = C.Coins(p, clock=clk)
    c.data["balance"] = 500
    c.take_stake("g1", "dmg", 100)
    try:
        c.take_stake("g2", "dmg", 301)
    except C.CoinError as e:
        code = e.code
    c3 = C.Coins(p, clock=clk)
    out["failed_stake_unsaved_void"] = {"code": code, "mem_escrow_round": c.data["escrow"]["round"], "mem_bal": c.data["balance"],
                                        "disk_escrow_round": c3.data["escrow"]["round"], "disk_bal": c3.data["balance"]}
    # 4) 同 3，但用 party 真会走到的错误（insufficient：用户在借币确认里没点借）
    os.remove(p)
    c = C.Coins(p, clock=clk)
    c.take_stake("g1", "dmg", 200, borrow=True)
    try:
        c.take_stake("g2", "dmg", 50)
    except C.CoinError as e:
        code = e.code
    c3 = C.Coins(p, clock=clk)
    out["failed_stake_unsaved_void_insufficient"] = {
        "code": code, "mem": {"escrow": c.data["escrow"]["round"], "pending": c.data["loan"]["pending"], "bal": c.data["balance"]},
        "disk": {"escrow": c3.data["escrow"]["round"], "pending": c3.data["loan"]["pending"], "bal": c3.data["balance"]}}
    # 5) 单挑先 finish=True、押注还在 escrow（Coins API 允许的乱序）：借款按单挑那部分提前注销
    os.remove(p)
    c = C.Coins(p, clock=clk)
    c.take_stake("g1", "dmg", 10, borrow=True)
    c.duel_stake("g1", "hf_x", 10, borrow=True)
    w0 = W_actual(c)
    c.settle_duel("g1", void=True, finish=True)
    w1 = W_actual(c)
    c.settle_round("g1", {"dmg": -10}, finish=True)
    out["duel_finish_before_bets"] = {"W_before": w0, "W_after_duel_void": w1, "after_bets_lost": {
        "bal": c.data["balance"], "debt": c.debt(), "pending": c.data["loan"]["pending"], "W": W_actual(c)}}
    # 6) party.settle_game 的两段之间（settle_round(finish=False) → settle_duel(finish=True)）余额被别的 API 花掉
    os.remove(p)
    c = C.Coins(p, clock=clk)
    c.data["balance"] = 350
    c.duel_stake("g1", "hf_x", 100)                      # 余额 250
    c.take_stake("g1", "dmg", 300, borrow=True)          # 借 50
    w0 = W_actual(c)
    c.settle_round("g1", {"dmg": 40}, {"dmg": 2}, finish=False)    # 押注赢 40（已扣费），余额 340
    c.buy_title("hf_test", 300)                           # 同一时刻主窗口买了称号，余额 40
    try:
        c.settle_duel("g1", -100, 0, finish=True)         # 单挑输光 → 收尾：还本金 50 > 余额 40
        r6 = "未抛错"
    except C.CoinError as e:
        r6 = f"settle_duel 抛 CoinError({e.code!r}, {e.extra})"
    mem = {"pending": c.data["loan"]["pending"], "round_acc": c.data.get("round_acc"), "debt": c.data["loan"]["principal"],
           "bal": c.data["balance"]}
    c4 = C.Coins(p, clock=clk)
    disk = {"pending": c4.data["loan"]["pending"], "round_acc": c4.data.get("round_acc"), "bal": c4.data["balance"]}
    c.take_stake("g2", "dmg", 10)                         # 下一局：孤儿借款被注销
    out["spend_between_settle_and_duel"] = {"result": r6, "mem_after": mem, "disk_after": disk,
                                            "after_next_bet": {"pending": c.data["loan"]["pending"], "debt": c.debt(),
                                                               "W": W_actual(c)},
                                            "W_expected": w0 + 40 - 100 - 300 - 0}
    shutil.rmtree(d, ignore_errors=True)
    return out


# ====================================================================== main
def fmt_seq(seq):
    return "\n".join(f"  {i:>3}. " + json.dumps(a, ensure_ascii=False, sort_keys=True) for i, a in enumerate(seq))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--steps", type=int, default=10000)
    ap.add_argument("--reload-every", type=int, default=50)
    ap.add_argument("--no-mini", action="store_true")
    ap.add_argument("--no-shrink", action="store_true")
    ap.add_argument("--shrink-budget", type=int, default=240)
    ap.add_argument("--concurrent", action="store_true", help="只跑并发场景")
    ap.add_argument("--probes", action="store_true", help="只跑单点探针")
    ap.add_argument("--json", default="")
    ap.add_argument("--chaos", action="store_true", help="不守 party 的调用顺序（单挑 / finish_round 可以先于押注结算）")
    ap.add_argument("--known", default="", help="逗号分隔：这些不变量类别的失败照常报告，但不算进退出码（已登记的问题）")
    ap.add_argument("--only-inv", default="", help="只 shrink 这一类不变量")
    ap.add_argument("--poor", action="store_true", help="穷档经济：多借币 / 欠款 / 计息")
    ap.add_argument("--no-crash", action="store_true", help="不生成 crash_after_settle（结算到收尾之间崩溃）动作")
    args = ap.parse_args()
    RELOAD_EVERY[0] = args.reload_every
    CHAOS[0] = args.chaos
    if args.probes:
        print(json.dumps(probes(), ensure_ascii=False, indent=1))
        return 0
    if args.concurrent:
        r1 = concurrent(args.seed)
        print("Coins 4 线程：", json.dumps(r1, ensure_ascii=False))
        r2 = concurrent_mini(args.seed)
        print("押注小窗 4 线程：", json.dumps(r2, ensure_ascii=False))
        ok = r1["conservation"] and not r1["settle_coin_errors"] and r1["nonneg"] and r1["log_chain"] == "ok" and not r1["reload_equal"] and not r1["n_errors"] \
            and r2["W_ok"] and r2["nonneg"] and r2["undo_accounting"] and r2["log_chain"] == "ok" and not r2["errors"]
        print("并发结果：", "通过" if ok else "失败")
        return 0 if ok else 1
    print(f"ROOT={ROOT} seed={args.seed} steps={args.steps} TZ={os.environ.get('TZ', '(系统)')} reload_every={args.reload_every} "
          f"poor={args.poor} crash={not args.no_crash} chaos={args.chaos}")
    acts = gen_actions(args.seed, args.steps, crash=not args.no_crash, poor=args.poor)
    t0 = time.time()
    h = Harness(args.seed, reload_every=args.reload_every, mini=not args.no_mini, chaos=args.chaos)
    try:
        fails = h.run(acts, progress=max(1000, args.steps // 10))
    finally:
        span = (h.clock() - at(2026, 12, 4, 12)) / 86400
        stats, achs, placed = h.stats, h.achs, h.mini_placed
        cov = dict(sorted(h.m.cov.items()))
        notes = h.cov
        h.close()
    el = time.time() - t0
    print(f"用时 {el:.1f}s；模拟时间跨度 {span:.0f} 天；额度来源成就数 {achs}；小窗发出 {placed} 笔")
    print("动作分布：", json.dumps(dict(sorted(stats.items())), ensure_ascii=False))
    print("覆盖（模型侧，全程）：", json.dumps(cov, ensure_ascii=False))
    print("覆盖（检查侧）：", json.dumps(dict(sorted(notes.items())), ensure_ascii=False))
    by = {}
    for f in fails:
        by.setdefault(f["inv"], []).append(f)
    print(f"失败 {len(fails)} 次，按不变量：{ {k: len(v) for k, v in by.items()} }")
    report = {"seed": args.seed, "steps": args.steps, "secs": round(el, 1), "days": round(span), "fails": len(fails),
              "by_inv": {k: len(v) for k, v in by.items()}, "first": {}, "shrunk": {}}
    for inv, fs in by.items():
        f = fs[0]
        print(f"\n=== [{inv}] 第一次在第 {f['step']} 步：{f['msg']}\n    动作：{json.dumps(f['action'], ensure_ascii=False)}")
        report["first"][inv] = {k: f[k] for k in ("step", "msg", "action")}
        if not args.no_shrink and args.only_inv in ("", inv):
            ts = time.time()
            RELOAD_EVERY[0] = args.reload_every
            seq, ff = shrink(acts, args.seed, not args.no_mini, inv, args.shrink_budget)
            if ff:
                print(f"    最短复现（{len(seq)} 步，shrink {time.time() - ts:.0f}s）：{ff['msg']}\n{fmt_seq(seq)}")
                report["shrunk"][inv] = {"len": len(seq), "msg": ff["msg"], "seq": seq}
            else:
                print("    单独重放（stop_on_fail，不经过前面失败的 resync）不复现：这一类是前面失败后重新同步带出来的连锁")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fp:
            json.dump(report, fp, ensure_ascii=False, indent=1)
    known = {x for x in args.known.split(",") if x}
    new = {k for k in by if k not in known}
    if not fails:
        print("结果： 通过")
    elif not new:
        print(f"结果： 只有已登记的问题 {sorted(by)}（不算失败）")
    else:
        print(f"结果： 失败（未登记的类别：{sorted(new)}）")
    report["unknown"] = sorted(new)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fp:
            json.dump(report, fp, ensure_ascii=False, indent=1)
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
