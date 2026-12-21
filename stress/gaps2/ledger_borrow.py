"""gaps2 / 账目层：押注小窗「借入并押」的两条不变量（reviewer 3.1 / 6.4）。

在 stress/ledger/ledger_stress.py 的随机序列（真 Coins + 影子模型 + 真 BetsMini）里，按种子替换一部分动作为 `mini_combo`：
  1. 1–2 个别的盘口先 stage 进撤回期（多盘口同时在撤回期）；
  2. 再在第三个盘口 stage 一笔 → 跨盘口余额不够 → 后端返回借币确认（记下确认里显示的差额 need）；
  3. 「借入并押」：mini.borrow(market, add)；按概率**同一次确认再提交一次**（对抗测试 B1：双击 / 连按回车 / 后端慢），
     两次之间可以隔 0–300 ms、可以插一次 watch 循环 step()；
  4. 让撤回期全部到点（step）。
新增不变量：
  (a1) borrow_once   ：一次借币确认最多产生一注（这一盘口成功下注次数 ≤ 1）
  (a2) borrow_amount ：这次确认带来的本局借款增量 = 确认时显示的差额 need（只在 (a1) 成立时比）
  (b)  borrow_others ：借币确认之后，撤回期里其余注到点时一律发出成功（不因余额不足 / 任何错误失败）
另外：第一次「借入并押」本身必须成功（borrow_first）。原有的模型 / 守恒 / 流水不变量照常每步检查。

不改产品代码、不改 stress/ledger。用法（仓库根目录）：
  python3 stress/gaps2/ledger_borrow.py --seed 11 --steps 10000 [--poor] [--json out.json] [--shrink INV]
  SS_ROOT=/tmp/拷贝 python3 stress/gaps2/ledger_borrow.py ...     # 变异检查：产品代码换成 /tmp 拷贝
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "ledger"))
import ledger_stress as L  # noqa: E402   （它按 SS_ROOT 选产品代码）

C = L.C
MARKETS = L.MARKETS
NEW_INV = ("borrow_once", "borrow_amount", "borrow_others", "borrow_first")


def gen(seed: int, n: int, poor: bool, p_combo: float = 0.07) -> list:
    base = L.gen_actions(seed, n, crash=False, poor=poor)
    rng = random.Random(seed * 1_000_003 + 17)
    out = []
    for a in base:
        if rng.random() < p_combo:
            a = {"k": "mini_combo", "c": rng.choice(MARKETS), "n_others": rng.choice([0, 1, 2, 2, 2]),
                 "fc": round(rng.random(), 3), "r": round(rng.random(), 3), "split": round(rng.random(), 3),
                 "think": rng.choice([0.0, 0.2, 0.8, 1.4]),
                 "double": rng.random() < 0.4, "gap": rng.choice([0.0, 0.05, 0.15, 0.3]),
                 "step_between": rng.random() < 0.5}
        out.append(a)
    return out


class BH(L.Harness):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.bcov: dict = {}
        self.plog: list = []            # 每次 FakeParty.bet_place：(market, add, borrow, ok, code)
        if self.party is not None:
            orig = self.party.bet_place

            def bp(market, add, borrow=False, _o=orig):
                try:
                    r = _o(market, add, borrow)
                except C.CoinError as e:
                    self.plog.append((market, add, bool(borrow), False, e.code))
                    raise
                self.plog.append((market, add, bool(borrow), True, ""))
                return r
            self.party.bet_place = bp

    def bc(self, k, n=1):
        self.bcov[k] = self.bcov.get(k, 0) + n

    def step(self, a):
        if a["k"] != "mini_combo":
            return super().step(a)
        self.stats["mini_combo"] = self.stats.get("mini_combo", 0) + 1
        self.combo(a)
        self.check("mini_combo")

    # ---------------------------------------------------------------- 组合动作
    def _loan_cur(self):
        p = self.c.data["loan"].get("pending")
        return int(p["amount"]) if p and p.get("round") == self.cur else 0

    def combo(self, a):
        mini, c = self.mini, self.c
        if mini is None:
            return
        c.balance
        self.m.roll()
        # ---- 前置：本局可下注、没有别的局的 escrow、没有欠款、小窗开着、撤回期是空的
        if self.cur in self.closed:
            super().step({"k": "newround"})
        esc_r = c.data["escrow"].get("round") or ""
        fe = c.data["fame"].get("escrow")
        fe_r = fe.get("round") if isinstance(fe, dict) else ""
        for old in {x for x in (esc_r, fe_r) if x and x != self.cur}:
            if old == self.prev:
                super().step({"k": "void", "which": "prev"})
            else:
                self.bc("skip_old_escrow")
                return
        if c.debt() > 0:
            super().step({"k": "repay", "amount": None})
            if c.debt() > 0:
                self.bc("skip_debt")
                return
        if mini.win is None:
            mini.on_phase("ChampSelect")
            mini.check()
            if mini.win is None:
                self.bc("skip_no_window")
                return
        if mini._pending:
            self.mini_step({"k": "drain"})
        c.balance
        self.m.roll()
        bal = c.data["balance"]
        esc = c.data["escrow"] if c.data["escrow"].get("round") == self.cur else {}
        have = {m: int(esc.get(m, 0) or 0) for m in MARKETS}
        cap = {m: L.R_MAX - have[m] for m in MARKETS}
        lo = {m: max(1, L.R_MIN - have[m]) for m in MARKETS}
        cm = a["c"]
        if cap[cm] < lo[cm]:
            self.bc("skip_cap")
            return
        add_c = lo[cm] + int(a["fc"] * (cap[cm] - lo[cm]))
        others = [m for m in MARKETS if m != cm and cap[m] >= lo[m]][: a["n_others"]]
        # avail = bal − held ∈ [0, min(add_c − 1, bal)]
        amax = min(add_c - 1, bal)
        if amax < 0:
            self.bc("skip_add")
            return
        avail = int(a["r"] * (amax + 1))
        held = bal - avail
        while others and held < sum(lo[m] for m in others):   # 余额太少，撑不起这么多盘口的最低注：少一个盘口
            others.pop()
            self.bc("fewer_others_poor")
        if not others:
            if held != 0:                          # 没有别的盘口：只能 avail = bal
                avail, held = bal, 0
                if bal >= add_c:
                    self.bc("skip_rich_single")
                    return
        else:
            slo, shi = sum(lo[m] for m in others), sum(cap[m] for m in others)
            if held < slo:
                self.bc("skip_poor")
                return
            if held > shi:
                self.bc("skip_rich")
                return
        # 把 held 分到 others
        adds = {}
        rest = held
        for i, m in enumerate(others):
            left = others[i + 1:]
            mn = max(lo[m], rest - sum(cap[x] for x in left))
            mx = min(cap[m], rest - sum(lo[x] for x in left))
            v = mn + int(a["split"] * (mx - mn)) if i < len(others) - 1 else rest
            adds[m] = v
            rest -= v
        need_exp = add_c - (bal - held)
        try:
            room = c.loan_room(self.cur)
        except Exception:
            room = 0
        # ---- 1. 别的盘口进撤回期
        for m, v in adds.items():
            try:
                r = mini.stage(m, v)
            except C.CoinError as e:
                self.bc(f"setup_stage_err_{e.code}")
                self.mini_step({"k": "drain"})
                return
            if "borrow" in r:
                self.bc("setup_unexpected_confirm")
                mini.undo(m)
                self.mini_step({"k": "drain"})
                return
        pend_others = {m: mini._pending[m]["add"] for m in adds}
        # ---- 2. 第三个盘口：借币确认
        try:
            r = mini.stage(cm, add_c)
        except C.CoinError as e:
            self.bc(f"confirm_stage_err_{e.code}")
            self.mini_step({"k": "drain"})
            return
        if "borrow" not in r:
            self.bc("no_confirm")
            self.mini_step({"k": "drain"})
            return
        bo = r["borrow"]
        if bo["err"]:
            self.bc(f"confirm_err_{bo['err']}")
            self.mini_step({"k": "drain"})
            return
        self.bc("confirm_ok")
        self.bc(f"confirm_others_{len(adds)}")
        shown = int(bo["need"])
        if shown != need_exp:
            self.bc("need_differs_from_harness_calc")
        # 想一想再点（< 撤回期）：watch 循环照常跑
        self.mclk.t += a["think"]
        mini.step()
        L0 = self._loan_cur()
        k0 = len(self.plog)
        # ---- 3. 借入并押（可能提交两次）
        try:
            mini.borrow(cm, add_c)
            first_err = ""
        except C.CoinError as e:
            first_err = e.code
        if a["double"]:
            self.bc("double_submit")
            self.mclk.t += a["gap"]
            if a["step_between"]:
                mini.step()
            try:
                mini.borrow(cm, add_c)
                self.bc("double_second_accepted")
            except C.CoinError as e:
                self.bc(f"double_second_rejected_{e.code}")
        # ---- 4. 撤回期全部到点
        self.mclk.t += 2.0
        mini.step()
        if mini._pending:
            self.mclk.t += 2.0
            mini.step()
        L1 = self._loan_cur()
        plog = self.plog[k0:]
        ok_c = [x for x in plog if x[0] == cm and x[3]]
        viol = []
        if first_err:
            viol.append(("borrow_first", f"第一次「借入并押」{cm} +{add_c} 就失败了：{first_err}（确认显示差额 {shown}，"
                                         f"room {room}，余额 {bal}，撤回期 {pend_others}）"))
        if len(ok_c) > 1:
            self.bc("B1_extra_bet")
            viol.append(("borrow_once", f"一次借币确认在 {cm} 上成功下了 {len(ok_c)} 注 {[x[1] for x in ok_c]}；"
                                        f"本局借款 {L0}→{L1}（确认里写的差额 {shown}）；double={a['double']} gap={a['gap']}s "
                                        f"step_between={a['step_between']}"))
        elif not first_err and L1 - L0 != shown:
            viol.append(("borrow_amount", f"借币确认显示差额 {shown}，实际本局借款增加 {L1 - L0}（{L0}→{L1}）；"
                                          f"{cm} +{add_c}，余额 {bal}，撤回期 {pend_others}"))
        bad = []
        for m in pend_others:
            got = [x for x in plog if x[0] == m]
            okm = [x for x in got if x[3]]
            e = mini._err.get(m)
            if not okm or e:
                bad.append((m, pend_others[m], [x[4] for x in got if not x[3]], e and e["code"]))
        if bad:
            viol.append(("borrow_others", f"借币确认（{cm} +{add_c}，差额 {shown}）之后，撤回期里其余注到点没发出："
                                          + "; ".join(f"{m} +{v} 错误 {codes or code}" for m, v, codes, code in bad)
                                          + f"；余额 {bal}，撤回期 {pend_others}"))
        if viol:
            for inv, msg in viol[1:]:
                if len(ok_c) > 1:
                    inv += "_after_B1"            # 多下的那一注吃掉了余额 / 额度：是 B1 的后果，不单独算
                self.failures.append({"step": self.i, "inv": inv, "msg": msg, "action": a, "secondary": True})
            self.fail(*viol[0])
        self.bc("combo_pass")

    def resync(self):
        super().resync()


def run(seed, steps, poor, p_combo, quiet=False):
    acts = gen(seed, steps, poor, p_combo)
    h = BH(seed, reload_every=50, mini=True)
    t0 = time.time()
    try:
        fails = h.run(acts, progress=0)
    finally:
        bcov, stats = dict(sorted(h.bcov.items())), dict(h.stats)
        h.close()
    return acts, fails, bcov, stats, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--steps", type=int, default=10000)
    ap.add_argument("--poor", action="store_true")
    ap.add_argument("--p-combo", type=float, default=0.07)
    ap.add_argument("--json", default="")
    ap.add_argument("--shrink", default="", help="对这一类不变量做最短复现（ddmin，复用 ledger_stress.shrink）")
    ap.add_argument("--shrink-budget", type=int, default=120)
    ap.add_argument("--known", default="", help="逗号分隔：这些类别照常报告，不算进退出码")
    args = ap.parse_args()
    print(f"ROOT={L.ROOT} seed={args.seed} steps={args.steps} poor={args.poor} p_combo={args.p_combo}", flush=True)
    acts, fails, bcov, stats, el = run(args.seed, args.steps, args.poor, args.p_combo)
    by = {}
    for f in fails:
        by.setdefault(f["inv"], []).append(f)
    print(f"用时 {el:.1f}s；mini_combo {stats.get('mini_combo', 0)} 次")
    print("借币组合覆盖：", json.dumps(bcov, ensure_ascii=False))
    print(f"失败 {len(fails)} 次，按不变量：{ {k: len(v) for k, v in by.items()} }")
    single = {}
    for f in fails:
        if f["action"].get("k") == "mini_combo" and not f["action"].get("double"):
            single[f["inv"]] = single.get(f["inv"], 0) + 1
    print(f"其中「只提交一次」的组合上的失败：{single}")
    rep = {"root": L.ROOT, "seed": args.seed, "steps": args.steps, "poor": args.poor, "secs": round(el, 1), "bcov": bcov,
           "by_inv": {k: len(v) for k, v in by.items()}, "single_submit": single, "first": {}, "shrunk": {}}
    for inv, fs in by.items():
        f = fs[0]
        print(f"\n=== [{inv}] 第一次在第 {f['step']} 步：{f['msg']}\n    动作：{json.dumps(f['action'], ensure_ascii=False)}")
        rep["first"][inv] = {k: f[k] for k in ("step", "msg", "action")}
    if args.shrink and args.shrink in by:
        L.Harness = BH                          # first_fail / shrink 按模块全局名构造 Harness
        L.RELOAD_EVERY[0] = 50
        ts = time.time()
        seq, ff = L.shrink(acts, args.seed, True, args.shrink, args.shrink_budget)
        if ff:
            print(f"\n最短复现 [{args.shrink}]（{len(seq)} 步，shrink {time.time() - ts:.0f}s）：{ff['msg']}\n{L.fmt_seq(seq)}")
            rep["shrunk"][args.shrink] = {"len": len(seq), "msg": ff["msg"], "seq": seq}
        else:
            print("\n单独重放不复现")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fp:
            json.dump(rep, fp, ensure_ascii=False, indent=1)
    known = {x for x in args.known.split(",") if x}
    bad = [k for k in by if k not in known]
    print("结果：", "通过（除已登记类别）" if not bad else f"红：{bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
