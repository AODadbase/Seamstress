"""回滚层：2.3.3 存档 → 2.4.0（main + PR119 版本号）打若干局 → 回滚到 2.3.3（只打开 / 打一局 / 改一次设置）→ 再升回 2.4.0。
每一次「启动」都是独立子进程（新的 python，不带上一次的内存）。产品代码不改。

    python3 -I stress/gaps/rollback.py                       # 三份存档 × 三种回滚后行为
    python3 -I stress/gaps/rollback.py --profiles heavy --variants kiwi
环境变量：STRESS_SRC_240（默认 /tmp/gaps/src240）、STRESS_SRC_233、STRESS_TMP（golden 所在，默认 /tmp/stress-saves）、
         GAPS_WORK（默认 /tmp/gaps/rollback）、GAPS_ROUNDS（2.4.0 上打几轮，默认 6）。
退出码：0 = 「不能丢」的不变量全部成立（海克斯计数丢失按已知问题 P8 记录、不算失败）；1 = 有失败。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SAVES = os.path.join(REPO, "stress", "saves")
sys.path.insert(0, SAVES)
SRC_240 = os.environ.get("STRESS_SRC_240", "/tmp/gaps/src240")
SRC_233 = os.environ.get("STRESS_SRC_233", "/home/user/seamstress-233")
WORK = os.environ.get("GAPS_WORK", "/tmp/gaps/rollback")
ROUNDS = int(os.environ.get("GAPS_ROUNDS", "6"))
FAILS: list = []
NOTES: list = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print("  FAIL:", msg, flush=True)
    return bool(cond)


def note(msg):
    NOTES.append(msg)
    print("  NOTE:", msg, flush=True)


# ====================================================================== 子进程
def child(d, clock, act, seed):
    import _boot as B
    clk = B.Clock(clock)
    real = time.time
    time.time = clk
    try:
        is240 = os.path.exists(os.path.join(os.environ["STRESS_SRC"], "seamstress", "bets_mini.py"))
        parts = B.boot(d, clk, with_table=B.aug_rows(B.AUG_IDS) if is240 else None)   # 2.4.0：连上客户端读到海克斯表（2.3.3 没有这条线）
        hof, hub, coins = parts["hof"], parts["hub"], parts["coins"]
        from seamstress import version
        out = {"version": version.APP_VERSION, "act": act, "events": []}
        rng = random.Random(seed)
        if act == "play240":
            out["events"] = play_240(parts, clk, rng, d)
        elif act in ("kiwi", "normal"):
            out["events"] = [one_game(parts, clk, rng, kiwi=(act == "kiwi"), gid=7_700_000 + seed)]
            out["events"].append(bet_direct(parts, rng, f"r233-{seed}"))
        elif act == "settings":                                    # 回滚后在 2.3.3 改一次设置（整份 general 重写）
            from seamstress import config
            config.save_settings(parts["cfg"], {"music_volume": 0.37})
            out["events"] = ["save_settings(music_volume=0.37)"]
        out["kx_view"] = kx_view(hof)
        out["ui"] = ui_reads(parts)
        out["general"] = {k: parts["cfg"].general.get(k, "<absent>") for k in
                          ("ui_theme", "theme_hint_v", "bets_mini", "bets_mini_x", "bets_mini_y", "music_volume")}
        print("CHILD:" + json.dumps(out, ensure_ascii=False))
    finally:
        time.time = real


def ui_reads(parts):
    """界面读路径（/api 里只读的那些）在这份存档上不抛异常：名人堂整份、成就列表 / 英雄 / 单个成就、海克斯图鉴（2.4.0）、
    SS币页、名人堂称号页、状态里的币。2.3.3 不认识的成就 id → ApiError("unknown") 算正常（记数）。"""
    from seamstress import app as A
    hof, hub = parts["hof"], parts["hub"]
    errs, unknown = [], 0
    calls = [("hall_of_fame", lambda: json.dumps(hof.to_json())), ("state_view", lambda: hub.state_view()),
             ("coins", lambda: hub.api("coins", {})), ("fame_view", lambda: hub.fame_view())]
    for n in A.ACH_APIS:
        if n in ("ach_list", "ach_champs", "aug_codex"):
            calls.append((n, lambda n=n: A.ach_api(hof, n, {})))
    for name, fn in calls:
        try:
            fn()
        except Exception as e:                                 # noqa: BLE001
            errs.append(f"{name}: {type(e).__name__}: {str(e)[:120]}")
    me = hof._me() or {}
    ids = sorted((me.get("ach") or {}))
    for aid in ids:
        try:
            A.ach_api(hof, "ach_get", {"id": aid})
        except A.ApiError:
            unknown += 1
        except Exception as e:                                 # noqa: BLE001
            errs.append(f"ach_get({aid}): {type(e).__name__}: {str(e)[:120]}")
    try:
        listed = A.ach_api(hof, "ach_list", {})
        n_list = len(listed.get("items") or listed.get("list") or []) if isinstance(listed, dict) else len(listed or [])
    except Exception:                                          # noqa: BLE001
        n_list = None
    return {"errs": errs[:10], "n_errs": len(errs), "ach_ids": len(ids), "ach_unknown_here": unknown, "ach_list_n": n_list}


def kx_view(hof):
    """当前版本代码读出来的海克斯计数：合计、不同海克斯数、每季合计、按档合计（2.4.0）。"""
    from seamstress import ach_expand3 as X3
    me = hof._me() or {}
    seas = X3.seasons(me) if hasattr(X3, "seasons") else X3._kx(me)["s"]
    tot, ids = 0, set()
    per = {}
    for sk, m in seas.items():
        per[sk] = sum(r["n"] for r in m.values())
        tot += per[sk]
        ids |= set(m)
    tiers = {}
    if hasattr(X3, "tier_total"):
        for sk in seas:
            for r in X3.TIER_NAMES:
                tiers[f"{sk}/{r}"] = X3.tier_total(me, sk, r)
    codex1 = None
    if hasattr(hof, "aug_codex"):
        try:
            cx = hof.aug_codex({})
            codex1 = cx if isinstance(cx, (int, float)) else None
        except Exception as e:
            codex1 = repr(e)
    return {"total_n": tot, "ids": len(ids), "per_season": per, "tiers": tiers}


def one_game(parts, clk, rng, *, kiwi, gid):
    sys.path.insert(0, os.path.join(os.environ["STRESS_SRC"], "tests"))
    import hof_fixtures as F
    from seamstress.postgame import GameCtx
    hof, hub = parts["hof"], parts["hub"]
    clk.t += 1800
    win = rng.random() < 0.55
    rep = F.report(gid, seed=gid % 997, party=("sona",), kills=40, t=clk.t, win=win)
    picked = []
    if kiwi:
        rep.mode, rep.queue_id = "KIWI", 2400
        for p in rep.players:
            p.augments = rng.sample(range(1001, 1181), 4)
        rep.match = {"info": {"gameId": rep.game_id, "gameVersion": "16.24.846.9498", "participants": []}}
        picked = next(p.augments for p in rep.players if p.me)
    rep.ctx = GameCtx(rep)
    hof.record(rep)
    hub.after_game(rep)
    return {"game": gid, "kiwi": kiwi, "win": win, "picked": picked}


def bet_direct(parts, rng, rnd):
    """2.3.3 没有押注小窗：走同一个 coins.take_stake / settle_round（party 押注的账目原语）。"""
    from seamstress import bets as BT
    from seamstress import coins as C
    c = parts["coins"]
    add = rng.choice([10, 20, 50])
    try:
        c.take_stake(rnd, "dmg", add, borrow=False)
    except C.CoinError as e:
        return {"bet": rnd, "err": e.code}
    win = rng.random() < 0.5
    dl, fe, _ = BT.settle_market({"me": add, "opp": add}, {"me"} if win else {"opp"})
    r = c.settle_round(rnd, {"dmg": dl["me"]}, {"dmg": fe["me"]})
    return {"bet": rnd, "add": add, "win": win, "delta": dl["me"], "balance": r.get("balance")}


def play_240(parts, clk, rng, d):
    """2.4.0：每轮 = 选人阶段押注小窗下注（撤回期到点发出 / 偶尔借币确认）→ 结算 → 一局（大乱斗海克斯与普通局交替）；
    中间买一个名人堂称号并装备。"""
    import types
    sys.path.insert(0, os.path.join(REPO, "stress", "ledger"))
    sys.path.insert(0, os.path.join(os.environ["STRESS_SRC"], "tests"))
    import ledger_stress as LS
    from seamstress import bets as BT
    from seamstress import bets_mini as BM
    from seamstress import coins as C
    from seamstress.miniwin import Rect
    LS.install_fake_webview()
    real_save = BM.config_mod.save_settings
    BM.config_mod.save_settings = lambda *a, **k: None          # 小窗记位置不落盘（假窗口）；游玩结束后用真的写一次设置
    c = parts["coins"]
    holder = types.SimpleNamespace(cur="", closed=set(), mini_placed=0, c=c, achs=None)
    holder.do_stake = lambda m, add, borrow, via="": c.take_stake(holder.cur, m, add, borrow=borrow)
    party = LS.FakeParty(holder)
    g = dict(parts["cfg"].general, bets_mini=True, bets_enabled=True, loan_confirm=True)
    app = types.SimpleNamespace(cfg=types.SimpleNamespace(general=g), url="http://127.0.0.1:1/", window_ok=True,
                                browser_mode=False, party=party)
    mclk = LS.Clock(1000.0)
    mini = BM.BetsMini(app, party, clock=mclk, note_dir=d)
    mini.threads = False
    mini.screens_fn = lambda: [Rect(0, 0, 1920, 1040)]
    mini.client_fn = lambda: Rect(320, 180, 1280, 720)
    ev = []
    bought = None
    for i in range(ROUNDS):
        holder.cur = f"cs-{clk.t:.0f}-{i}"
        mini.on_phase("ChampSelect")
        mini.check()
        e = {"round": holder.cur, "staged": [], "borrow": None}
        for m in ("dmg", "tank"):
            add = rng.choice([10, 20, 50, 100])
            try:
                r = mini.stage(m, add)
            except C.CoinError as ex:
                e["staged"].append([m, add, ex.code])
                continue
            if "borrow" in r:                                  # 余额不够 → 借币确认里点「借入并押」
                b = r["borrow"]
                if not b["err"]:
                    try:
                        mini.borrow(m, add)
                        e["borrow"] = [m, add, b["need"]]
                    except C.CoinError as ex:
                        e["borrow"] = [m, add, ex.code]
                else:
                    e["borrow"] = [m, add, b["err"]]
                continue
            e["staged"].append([m, add, "ok"])
        mclk.t += 5.0
        mini.step()                                            # 撤回期到点 → bet_place → take_stake
        esc = {m: int(c.data["escrow"].get(m, 0) or 0) for m in ("dmg", "tank", "both")} \
            if c.data["escrow"].get("round") == holder.cur else {}
        e["escrow"] = esc
        mini._leave_for_game()
        mini.hide()
        mini.closing = ""
        mini.phase = "Lobby"
        deltas, fees = {}, {}
        for m, s in esc.items():
            if s > 0:
                dl, fe, _ = BT.settle_market({"me": s, "opp": rng.choice([10, 50, 100])}, {"me"} if rng.random() < 0.5 else {"opp"})
                deltas[m], fees[m] = dl["me"], fe["me"]
        holder.closed.add(holder.cur)
        e["settle"] = c.settle_round(holder.cur, deltas, fees) if esc else None
        e["game"] = one_game(parts, clk, rng, kiwi=(i % 3 != 2), gid=8_800_000 + i + int(clk.t) % 100000)
        if i == 1:                                             # 买一个买得起、已解锁、还没有的称号并装备
            v = parts["hub"].fame_view()
            items = v.get("catalog") or []
            cand = [x for x in items if isinstance(x, dict) and not x.get("owned") and x.get("unlocked")
                    and int(x.get("price") or 0) <= c.balance and not x.get("free")]
            for x in sorted(cand, key=lambda x: int(x.get("price") or 0)):
                try:
                    parts["hub"].fame_api("fame_buy", {"id": x["id"]})
                    parts["hub"].fame_api("fame_equip", {"id": x["id"]})
                    bought = x["id"]
                    break
                except Exception as ex:                        # noqa: BLE001
                    e.setdefault("buy_err", []).append([x["id"], repr(ex)[:80]])
            e["bought"] = bought
        ev.append(e)
    BM.config_mod.save_settings = real_save
    real_save(parts["cfg"], {"bets_mini": True, "bets_mini_x": 333, "bets_mini_y": 222, "ui_theme": "ink",
                                        "theme_hint_v": 1})
    return ev


# ====================================================================== 父进程
def run_child(d, clock, act, src, seed=0):
    cmd = [sys.executable, "-I", os.path.abspath(__file__), "--child", d, "--clock", str(clock), "--act", act, "--seed", str(seed)]
    env = {**os.environ, "STRESS_SRC": src, "PYTHONHASHSEED": "0"}
    t = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=900)
    line = next((x for x in r.stdout.splitlines() if x.startswith("CHILD:")), None)
    if r.returncode != 0 or line is None:
        check(False, f"{d} {act}@{os.path.basename(src)} 启动崩了 rc={r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-3000:]}")
        return None
    out = json.loads(line[6:])
    out["secs"] = round(time.time() - t, 1)
    return out


def raw_kx(d):
    import _boot as B
    with open(os.path.join(d, "hall_of_fame.json"), encoding="utf-8") as f:
        me = B.me_of(json.load(f))
    kx = me.get("kx") or {}
    return {"keys": sorted(kx), "tot": sum(v[0] for v in B.kx_totals(kx).values())}


def unlock_ids(log_entries):
    return [e for e in log_entries if e.get("kind") == "unlock"]


def scenario(profile, variant, golden):
    import _boot as B
    tag = f"{profile}/{variant}"
    print(f"== {tag}", flush=True)
    with open(os.path.join(golden, f"{profile}.manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    d = os.path.join(WORK, f"{profile}-{variant}")
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(golden, profile), d)
    clock = man["clock"] + 3600 * 5
    f0 = B.facts_from_dir(d)
    rec = {"profile": profile, "variant": variant, "steps": []}

    def step(name, act, src, dt, seed=0):
        nonlocal clock
        clock += dt
        r = run_child(d, clock, act, src, seed)
        facts = B.facts_from_dir(d)
        rk = raw_kx(d)
        rec["steps"].append({"step": name, "ver": r and r["version"], "secs": r and r["secs"], "kx_view": r and r["kx_view"],
                             "raw_kx": rk, "games": facts.get("games"), "ach": len(facts.get("ach", [])),
                             "balance": facts.get("balance"), "owned": len(facts.get("owned", [])),
                             "equipped": facts.get("equipped"), "general": r and r["general"]})
        if r is not None:
            check(not r["ui"]["n_errs"], f"{tag} {name}: 界面读路径抛异常 {r['ui']['errs']}")
            rec["steps"][-1]["ui"] = r["ui"]
        print(f"  {name:<26} ver={r and r['version']} 局 {facts.get('games')} 成就 {len(facts.get('ach', []))} "
              f"币 {facts.get('balance')} 称号 {len(facts.get('owned', []))}/{facts.get('equipped')} "
              f"kx 原始键 {rk['keys']} 原始合计 {rk['tot']} 读出合计 {r and r['kx_view']['total_n']} "
              f"({r and r['secs']}s)", flush=True)
        return r, facts

    # A：2.3.3 存档第一次用 2.4.0 打开并玩 ROUNDS 轮
    ra, fa = step("A 2.4.0 首启+游玩", "play240", SRC_240, 0, seed=sum(map(ord, tag)) % 1000)
    if ra is None:
        return rec
    rec["events_240"] = ra["events"]
    check(set(f0["ach"]) <= set(fa["ach"]), f"{tag}: 2.4.0 游玩后成就变少")
    check(fa["games"] == f0["games"] + ROUNDS, f"{tag}: 2.4.0 局数 {f0['games']} → {fa['games']}，应 +{ROUNDS}")
    bets = sum(1 for e in ra["events"] if e.get("settle"))
    check(bets >= 1 or profile == "mid", f"{tag}: 2.4.0 上一注都没押上 {[(e['staged'], e['borrow']) for e in ra['events']]}")
    rec["bets_240"] = bets
    rec["bought"] = next((e.get("bought") for e in ra["events"] if "bought" in e), None)
    kxa = ra["kx_view"]["total_n"]
    # B：回滚到 2.3.3，只打开
    rb, fb = step("B 2.3.3 只打开", "none", SRC_233, 3600 * 2)
    if rb is None:
        return rec
    check(set(fa["ach"]) <= set(fb["ach"]), f"{tag}: 2.3.3 打开后成就少了 {sorted(set(fa['ach']) - set(fb['ach']))[:8]}")
    check(fb["games"] == fa["games"], f"{tag}: 2.3.3 打开后局数 {fa['games']} → {fb['games']}")
    check(set(fa["owned"]) <= set(fb["owned"]) and fb["equipped"] == fa["equipped"],
          f"{tag}: 2.3.3 打开后称号 {fa['owned']}/{fa['equipped']} → {fb['owned']}/{fb['equipped']}")
    added_b = [e for e in fb["log"] if e not in fa["log"]]
    check(all(e.get("kind") in ("launch", "unlock", "loan_interest", "loan_repay", "loan_capped") for e in added_b),
          f"{tag}: 2.3.3 打开时出现意外流水 {added_b[:3]}")
    check(fb["balance"] - fa["balance"] == sum(int(e["amount"]) for e in added_b if e.get("kind") not in ("loan_interest", "loan_debt")),
          f"{tag}: 2.3.3 打开余额 {fa['balance']} → {fb['balance']} 与新流水不符 {added_b[:4]}")
    rec["kx_after_open233"] = rb["kx_view"]["total_n"]
    # C：回滚后在 2.3.3 上的行为
    if variant in ("kiwi", "normal"):
        rc, fc = step(f"C 2.3.3 打一局{variant}", variant, SRC_233, 1800, seed=11)
    elif variant == "settings":
        rc, fc = step("C 2.3.3 改一次设置", "settings", SRC_233, 600)
    else:
        rc, fc = rb, fb
    if rc is None:
        return rec
    if variant in ("kiwi", "normal"):
        check(fc["games"] == fb["games"] + 1, f"{tag}: 2.3.3 打一局后局数 {fb['games']} → {fc['games']}")
    # D：再升回 2.4.0
    rd, fd = step("D 再升回 2.4.0", "none", SRC_240, 3600 * 2)
    if rd is None:
        return rec
    check(set(fc["ach"]) <= set(fd["ach"]), f"{tag}: 升回 2.4.0 后成就少了 {sorted(set(fc['ach']) - set(fd['ach']))[:8]}")
    check(fd["games"] == fc["games"], f"{tag}: 升回后局数 {fc['games']} → {fd['games']}")
    check(set(fa["owned"]) <= set(fd["owned"]) and fd["equipped"] == fa["equipped"],
          f"{tag}: 升回后称号 {fa['owned']}/{fa['equipped']} → {fd['owned']}/{fd['equipped']}")
    added_d = [e for e in fd["log"] if e not in fc["log"]]
    check(all(e.get("kind") in ("launch", "unlock", "loan_interest", "loan_repay", "loan_capped") for e in added_d),
          f"{tag}: 升回时出现意外流水 {added_d[:3]}")
    # 解锁币不能重复发：升回时发的解锁币对应的成就，A 时就已经有了 → 重复
    dup = sorted(set(fd["ach"]) - set(fc["ach"]) & set(fa["ach"]))
    check(not dup, f"{tag}: 升回后重新解锁了 A 时就有的成就（会重复发币）{dup[:8]}")
    if added_d:
        note(f"{tag}: 升回时新流水 {[(e['kind'], e['amount'], (e.get('zh') or '')[:16]) for e in added_d][:6]}")
    # 设置：2.4.0 写的 bets_mini / 位置 / 主题，经过 2.3.3 后还在不在
    ga, gd = ra["general"], rd["general"]
    lost_set = {k: (ga[k], gd[k]) for k in ("ui_theme", "theme_hint_v", "bets_mini", "bets_mini_x", "bets_mini_y") if ga[k] != gd[k]}
    rec["settings_lost"] = lost_set
    if lost_set:
        note(f"{tag}: 2.4.0 设置经过 2.3.3 后变了 {lost_set}")
    # 海克斯计数：期望 = A 的合计 + C 那局（kiwi）
    picked_c = len((rc["events"][0] or {}).get("picked") or []) if variant == "kiwi" else 0
    want = kxa + (len(set((rc["events"][0] or {}).get("picked") or [])) if variant == "kiwi" else 0)
    got = rd["kx_view"]["total_n"]
    rec["kx"] = {"after_240": kxa, "open_233": rb["kx_view"]["total_n"], "after_C_233": rc["kx_view"]["total_n"],
                 "back_240": got, "want": want, "lost": want - got, "ids_240": ra["kx_view"]["ids"], "ids_back": rd["kx_view"]["ids"],
                 "tiers_240": ra["kx_view"]["tiers"], "tiers_back": rd["kx_view"]["tiers"], "picked_c": picked_c}
    if got != want:
        note(f"{tag}: P8 海克斯计数 2.4.0 时 {kxa}（{ra['kx_view']['ids']} 个海克斯）→ 升回后 {got}（{rd['kx_view']['ids']} 个），"
             f"应为 {want}，丢 {want - got}；按档合计 {ra['kx_view']['tiers']} → {rd['kx_view']['tiers']}")
    # E：升回后再打一局大乱斗，再起一次：字节稳定
    re_, fe = step("E 2.4.0 再打一局", "kiwi", SRC_240, 1800, seed=12)
    if re_ is not None:
        check(fe["games"] == fd["games"] + 1 and set(fd["ach"]) <= set(fe["ach"]), f"{tag}: 升回后再打一局 局数/成就不对")
        check(re_["kx_view"]["total_n"] == got + len(set(re_["events"][0]["picked"])),
              f"{tag}: 升回后再打一局海克斯计数 {got} → {re_['kx_view']['total_n']}")
        s1 = B.snapshot(d)
        step("F 2.4.0 再起", "none", SRC_240, 60)
        s2 = B.snapshot(d)
        ign = {"commentary_history.json", "augments_table.json"}
        changed = sorted(k for k in set(s1) | set(s2) if k not in ign and s1.get(k) != s2.get(k))
        check(not changed, f"{tag}: 升回后再起改了文件 {changed}")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--child")
    ap.add_argument("--clock", type=float)
    ap.add_argument("--act", default="none")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--profiles", default="new,mid,heavy")
    ap.add_argument("--variants", default="none,kiwi,normal,settings")
    ap.add_argument("--out", default=os.path.join(WORK, "rollback.json"))
    a = ap.parse_args()
    if a.child:
        return child(a.child, a.clock, a.act, a.seed)
    import _boot as B
    t = time.time()
    os.makedirs(WORK, exist_ok=True)
    gold_before = {p: B.snapshot(os.path.join(B.GOLDEN, p)) for p in a.profiles.split(",")}
    recs = []
    for p in a.profiles.split(","):
        for v in a.variants.split(","):
            recs.append(scenario(p, v, B.GOLDEN))
    for p, s in gold_before.items():
        check(B.snapshot(os.path.join(B.GOLDEN, p)) == s, f"{p}: golden 被改了")
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"recs": recs, "fails": FAILS, "notes": NOTES}, f, ensure_ascii=False, indent=1)
    print(f"[rollback] {len(FAILS)} 个失败，{len(NOTES)} 条记录，用时 {time.time() - t:.1f}s → {a.out}")
    for n in NOTES:
        print("NOTE:", n)
    for f in FAILS:
        print("FAIL:", f)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
