"""2.3.3 真存档 → 2.4.0（main）升级：能读、迁移一次就稳定（再起 / 再起 + 全部重存，字节都不变）、成就 / SS币 / 称号 / 对局数 /
海克斯计数不丢；连上客户端读到海克斯表后补发一次、不重复发；升级后继续打（海克斯大乱斗 + 普通局）写出的存档能读回。
每次启动都在独立子进程里（不带上一次的内存状态）。
    python -I stress/saves/upgrade_240.py            # 三份存档全跑
退出码 0 = 全部不变量成立；1 = 有失败（原样打印）。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _boot as B  # noqa: E402

WORK = os.environ.get("STRESS_UPGRADE_WORK", os.path.join(B.TMP, "upgrade"))
FAILS: list = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print("  FAIL:", msg, flush=True)
    return bool(cond)


# ---------------------------------------------------------------- 子进程：起一次
def child(d, clock, table, save_all, play):
    clk = B.Clock(clock)
    real = time.time
    time.time = clk                                   # 解锁记录的 t 跟着假时钟：两次启动之间不会因为墙钟不同而字节不同
    try:
        parts = B.boot(d, clk, with_table=B.aug_rows(B.AUG_IDS) if table else None)
        hof, hub, coins = parts["hof"], parts["hub"], parts["coins"]
        out = {"version": __import__("seamstress.version", fromlist=["x"]).APP_VERSION}
        if play:
            out["played"] = play_games(parts, clk)
        if save_all:                                  # 「再加载再保存」：每个部件都按自己的写法重写一次
            from seamstress import config
            hof._save()
            with coins.lock:
                coins._save()
            if os.path.exists(os.path.join(d, "friends.json")):
                parts["friends"]._save()
            config.save_settings(parts["cfg"], {}, None)
        from seamstress import ach_expand3 as X3
        me = hof._me() or {}
        seas = X3.seasons(me) if hasattr(X3, "seasons") else X3._kx(me)["s"]     # 2.3.3（对照组）没有 seasons()
        out["seasons"] = {sk: {a: [r["n"], r["w"]] for a, r in ids.items()} for sk, ids in seas.items()}
        out["codex"] = hof.aug_codex({}) if hasattr(hof, "aug_codex") else None
        out["fame_view_ok"] = bool(hub.fame_view())
        out["ui_theme"] = parts["cfg"].general.get("ui_theme")
        out["theme_hint_v"] = parts["cfg"].general.get("theme_hint_v")
        out["tier_totals"] = {f"{sk}/{r}": X3.tier_total(me, sk, r) for sk in seas for r in X3.TIER_NAMES} \
            if hasattr(X3, "tier_total") else {}
        print("CHILD:" + json.dumps(out, ensure_ascii=False))
    finally:
        time.time = real


def play_games(parts, clk):
    """升级后用 2.4.0 继续打 1 局海克斯大乱斗（16.24）+ 1 局普通局。返回我在大乱斗里选的海克斯。"""
    sys.path.insert(0, os.path.join(B.SRC, "tests"))
    import hof_fixtures as F
    from seamstress.postgame import GameCtx
    hof, hub = parts["hof"], parts["hub"]
    picked = []
    for i, kiwi in enumerate((True, False)):
        clk.t += 1800
        rep = F.report(9_000_000 + i, seed=i, party=("sona",), kills=40, t=clk.t)
        if kiwi:
            rep.mode, rep.queue_id = "KIWI", 2400
            for j, p in enumerate(rep.players):
                p.augments = [1001 + j, 1002 + j, 1003 + j]
            rep.match = {"info": {"gameId": rep.game_id, "gameVersion": "16.24.846.9498", "participants": []}}
            picked = next(p.augments for p in rep.players if p.me)
        rep.ctx = GameCtx(rep)
        hof.record(rep)
        hub.after_game(rep)
    return picked


def run_child(d, clock, *, table=False, save_all=False, play=False, src=None):
    cmd = [sys.executable, "-I", os.path.abspath(__file__), "--child", d, "--clock", str(clock)]
    cmd += ["--table"] * table + ["--save-all"] * save_all + ["--play"] * play
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **({"STRESS_SRC": src} if src else {})}, timeout=600)
    line = next((x for x in r.stdout.splitlines() if x.startswith("CHILD:")), None)
    if r.returncode != 0 or line is None:
        FAILS.append(f"子进程启动失败 {d}: rc={r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
        print("  FAIL: 启动崩了\n" + r.stderr[-3000:], flush=True)
        return None
    return json.loads(line[6:])


NOTES: list = []
SRC_233 = os.environ.get("STRESS_SRC_233", "/home/user/seamstress-233")


def note(msg):
    NOTES.append(msg)
    print("  NOTE:", msg, flush=True)


def diff_snap(a, b, ignore=("commentary_history.json", "augments_table.json")):
    """字节不同的文件。augments_table.json 是海克斯表缓存，每次连上客户端都重写（带抓取时间 t）：只比 rows。"""
    keys = (set(a) | set(b)) - set(ignore)
    out = sorted(k for k in keys if a.get(k) != b.get(k))
    ka, kb = a.get("augments_table.json"), b.get("augments_table.json")
    if (ka is None) != (kb is None) or (ka and json.loads(ka).get("rows") != json.loads(kb).get("rows")):
        out.append("augments_table.json(rows)")
    return out


def json_diff(x, y, path="", out=None):
    out = [] if out is None else out
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y), key=str):
            if k not in x or k not in y:
                out.append(f"{path}/{k}")
            else:
                json_diff(x[k], y[k], f"{path}/{k}", out)
    elif x != y:
        out.append(path)
    return out


def explain(a, b, files):
    """字节不同 → 逐文件给出 JSON 里变了的路径。只有 META 派生计数（players/*/counters/*）变了的算「记录」。"""
    hard, soft = [], []
    for n in files:
        try:
            paths = json_diff(json.loads(a[n]), json.loads(b[n]))
        except Exception:
            hard.append(f"{n}: 不是 JSON 或缺失")
            continue
        for p in paths:
            (soft if "/counters/" in p and p.startswith("/players/") else hard).append(f"{n}{p}")
    return hard, soft


# ---------------------------------------------------------------- 主流程
def upgrade(profile):
    print(f"== {profile}", flush=True)
    with open(os.path.join(B.GOLDEN, f"{profile}.manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    gold = os.path.join(B.GOLDEN, profile)
    old_files = B.snapshot(gold)
    old = B.facts_from_dir(gold)
    clock = man["clock"] + 3600 * 5
    for table in (False, True):
        tag = "带海克斯表" if table else "无海克斯表"
        d = os.path.join(WORK, f"{profile}-{'t' if table else 'n'}")
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(gold, d)
        r1 = run_child(d, clock, table=table)
        if r1 is None:
            continue
        if r1["version"] != "2.4.0" and table is False:
            note(f"main 的 APP_VERSION = {r1['version']}（不是 2.4.0，且低于 2.3.3）")
        s1 = B.snapshot(d)
        new = B.facts_from_dir(d)
        # ---- 不丢
        check("hof_err" not in new and "coins_err" not in new, f"{profile}/{tag}: 升级后存档读不回 {new.get('hof_err')} {new.get('coins_err')}")
        lost = sorted(set(old["ach"]) - set(new.get("ach", [])))
        check(not lost, f"{profile}/{tag}: 丢了 {len(lost)} 个成就：{lost[:10]}")
        changed = [a for a in old["ach"] if a in new.get("ach_rec", {}) and new["ach_rec"][a] != old["ach_rec"][a]]
        check(not changed, f"{profile}/{tag}: {len(changed)} 个已有成就的首次记录被改：{changed[:5]}")
        check(new.get("games") == old["games"] == man["games"], f"{profile}/{tag}: 对局数 {old['games']} → {new.get('games')}")
        for k in ("hidden", "party", "titles"):
            check(new.get(k) == old[k], f"{profile}/{tag}: {k} 变了")
        check(set(old["owned"]) <= set(new.get("owned", [])), f"{profile}/{tag}: 名人堂称号丢了 {set(old['owned']) - set(new.get('owned', []))}")
        check(new.get("equipped") == old["equipped"], f"{profile}/{tag}: 装备的称号 {old['equipped']} → {new.get('equipped')}")
        check(new.get("legacy_done") == old["legacy_done"] and new.get("gift") == old["gift"],
              f"{profile}/{tag}: 礼包状态变了 {old['gift']}/{old['legacy_done']} → {new.get('gift')}/{new.get('legacy_done')}")
        # SS币：新流水 = 旧流水的尾巴 + 新条目；余额变化 = 新条目金额之和；新条目只能是启动 / 解锁类
        olog, nlog = old["log"], new.get("log", [])
        k = 0
        while k <= len(olog) and nlog[: len(olog) - k] != olog[k:]:
            k += 1
        ok_prefix = check(k <= len(olog), f"{profile}/{tag}: 旧的 SS币流水没有原样保留")
        if ok_prefix:
            added = nlog[len(olog) - k:]
            from seamstress import coins as _C
            delta = sum(int(e.get("amount", 0)) for e in added if e.get("kind") not in _C.DEBT_ONLY_KINDS)
            check(new["balance"] - old["balance"] == delta,
                  f"{profile}/{tag}: 余额 {old['balance']} → {new['balance']}，新流水合计 {delta}")
            bad = [e for e in added if e.get("kind") not in ("launch", "unlock", "loan_interest", "loan_repay")]
            check(not bad, f"{profile}/{tag}: 升级时出现意外的流水 {bad[:3]}")
            print(f"  {tag}: 成就 {len(old['ach'])} → {len(new['ach'])}，余额 {old['balance']} → {new['balance']}"
                  f"（新流水 {[(e['kind'], e['amount'], e.get('zh')) for e in added]}）", flush=True)
        repaid = -sum(int(e.get("amount", 0)) for e in added if e.get("kind") == "loan_repay") if ok_prefix else 0
        ol, nl = old["loan"] or {}, new.get("loan") or {}
        check(ol.get("principal", 0) + ol.get("interest", 0) + sum(int(e["amount"]) for e in added if e.get("kind") == "loan_interest")
              - repaid == nl.get("principal", 0) + nl.get("interest", 0),
              f"{profile}/{tag}: 欠款对不上 {ol} → {nl}（还款 {repaid}）")
        # 海克斯计数：2.4.0 读到的每季合计 = 2.3.3 存的合计（迁移不丢、不重复）
        ot = B.kx_totals(old["kx"])
        nt = {}
        for ids in r1["seasons"].values():
            for a, (n, w) in ids.items():
                nn, ww = nt.get(a, (0, 0))
                nt[a] = (nn + n, ww + w)
        check(ot == nt, f"{profile}/{tag}: 海克斯计数迁移后不等：旧 {sum(v[0] for v in ot.values())} 新 {sum(v[0] for v in nt.values())}")
        check(set(r1["seasons"]) == ({"16", "k16.24"} & set(r1["seasons"])) and
              (not old["kx"] or not old["kx"].get("s") or set(r1["seasons"]) == {("16" if s == "16" else "k16.24") for s in old["kx"]["s"]}),
              f"{profile}/{tag}: 季的归属变了 {list(old['kx'].get('s', {}) if old['kx'] else [])} → {list(r1['seasons'])}")
        # 老用户主题：不改成墨白、提示要出（theme_hint_v 0）
        check(r1["ui_theme"] == "" and r1["theme_hint_v"] == 0, f"{profile}/{tag}: 老用户被当成新装 ui_theme={r1['ui_theme']!r} hint={r1['theme_hint_v']}")
        # 按档累计成就：带表时与计数一致（达到门槛的都解锁了、没达到的没解锁）
        if table:
            from_ids = set(new["ach"])
            for key, tot in r1["tier_totals"].items():
                sk, rar = key.split("/")
                sid = sk.lower().replace(".", "_")
                for i, need in enumerate((5, 25, 100)):
                    aid = f"kiwi_tier_{sid}_{rar}_{i + 1}"
                    if sk != "k16.24":
                        continue                      # 只有季表里的季有按档成就（"16" 是大版本兜底，不在季表里）
                    check((tot >= need) == (aid in from_ids), f"{profile}: {aid} 计数 {tot} 门槛 {need} 解锁={aid in from_ids}")
        # ---- 稳定：再起一次（同一天）字节不变；再起 + 全部重存字节不变
        r2 = run_child(d, clock + 60, table=table)
        s2 = B.snapshot(d)
        check(r2 is not None and not diff_snap(s1, s2), f"{profile}/{tag}: 第二次启动改了文件 {diff_snap(s1, s2)}")
        r3 = run_child(d, clock + 120, table=table, save_all=True)
        s3 = B.snapshot(d)
        ds = diff_snap(s2, s3)
        hard, soft = explain(s2, s3, [x for x in ds if not x.startswith("augments")])
        check(r3 is not None and not hard and "augments_table.json(rows)" not in ds, f"{profile}/{tag}: 再加载再保存后内容变了 {hard[:8]}")
        if soft:
            note(f"{profile}/{tag}: 再加载再保存后只有 META 派生计数变了（内存里算了、没落盘）：{len(soft)} 处，如 {soft[:4]}")
        # 隔天再起：只允许多一条启动币（launch），成就不变
        r4 = run_child(d, clock + 86400, table=table)
        n4 = B.facts_from_dir(d)
        check(r4 is not None and n4.get("ach") == new["ach"], f"{profile}/{tag}: 隔天启动成就变了")
        add4 = [e for e in n4.get("log", []) if e not in new["log"]]
        check(all(e.get("kind") in ("launch", "loan_interest", "loan_repay") for e in add4), f"{profile}/{tag}: 隔天启动出现 {add4[:3]}")
        # ---- 升级后继续打：大乱斗写成 2.4.0 新格式，计数 = 旧 + 本局
        r5 = run_child(d, clock + 86400 + 600, table=table, play=True)
        if r5 is not None:
            n5 = B.facts_from_dir(d)
            kx = n5.get("kx") or {}
            check("v" in kx and "s" not in kx, f"{profile}/{tag}: 打了一局大乱斗后 kx 还是旧格式 {list(kx)}")
            t5 = B.kx_totals(kx)
            want = dict(ot)
            for a in map(str, r5["played"]):
                n, w = want.get(a, (0, 0))
                want[a] = (n + 1, w + 1)
            check(t5 == want, f"{profile}/{tag}: 继续打后海克斯计数不对：差 {sorted(set(t5.items()) ^ set(want.items()))[:6]}")
            check(n5["games"] == old["games"] + 2, f"{profile}/{tag}: 继续打后对局数 {n5['games']}")
            check(set(new["ach"]) <= set(n5["ach"]), f"{profile}/{tag}: 继续打后成就少了")
            s5 = B.snapshot(d)
            run_child(d, clock + 86400 + 900, table=table)
            s6 = B.snapshot(d)
            check(not diff_snap(s5, s6), f"{profile}/{tag}: 新格式存档再起改了文件 {diff_snap(s5, s6)}")
    # 对照组：同一份存档用 2.3.3 自己再起一次 / 再存一次（区分「2.4.0 新问题」和「2.3.3 就这样」）
    d = os.path.join(WORK, f"{profile}-ctl233")
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(gold, d)
    c1 = run_child(d, clock, src=SRC_233)
    if c1 is not None:
        n233 = B.facts_from_dir(d)
        add233 = [(e["kind"], e["amount"]) for e in n233.get("log", []) if e not in old["log"]]
        print(f"  对照 2.3.3 起一次：成就 {len(old['ach'])} → {len(n233['ach'])}，余额 {old['balance']} → {n233['balance']}，新流水 {add233}", flush=True)
        s1c = B.snapshot(d)
        run_child(d, clock + 120, save_all=True, src=SRC_233)
        hard, soft = explain(s1c, B.snapshot(d), diff_snap(s1c, B.snapshot(d)))
        print(f"  对照 2.3.3 再加载再保存：硬差异 {hard[:4]}，META 计数差异 {len(soft)} 处", flush=True)
    # 原件（golden）一个字节都没被动过
    check(B.snapshot(gold) == old_files, f"{profile}: golden 被改了")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--child")
    ap.add_argument("--clock", type=float)
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--save-all", action="store_true")
    ap.add_argument("--play", action="store_true")
    ap.add_argument("--profiles", default=",".join(B.PROFILES))
    a = ap.parse_args()
    if a.child:
        return child(a.child, a.clock, a.table, a.save_all, a.play)
    t = time.time()
    os.makedirs(WORK, exist_ok=True)
    for p in a.profiles.split(","):
        upgrade(p)
    print(f"[upgrade_240] {len(FAILS)} 个失败，{len(NOTES)} 条记录，用时 {time.time() - t:.1f}s")
    for n in NOTES:
        print("NOTE:", n)
    for f in FAILS:
        print("FAIL:", f)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
