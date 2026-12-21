"""第 1 层：模拟对局浸泡。一个真 App（沙箱见 sandbox.py）连打 N 局：排位 / 乱斗 / 斗魂混着来，
含选人中途退出（秒退）、重开（早投）、掉线重连、对局中途客户端整个关掉、两局间隔 < 5 秒。

    python stress/soak/soak.py --games 200 --seed 240 --out /home/user/stress-out/soak_l1.json

每局记：异常（WARNING 以上 / exc_info / 线程未捕获异常）、threading.active_count()、活着的 threading.Timer、小窗数、
存档能否重新读出；每 20 局记 RSS，并做一次「安静点」检查（关掉小窗、等 3 秒，线程 / 定时器 / 小窗必须回到起点）。
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sandbox as S  # noqa: E402

# 沙箱自己的线程（假 LCU 的连接线程、中转、Bob）不算产品线程
SANDBOX_THREADS = ("process_request_thread", "fake-lcu", "Bob", "app-http", "fakewv-load")
# 已知会出现、但和局无关的产品告警（Linux 容器里没有网易云 / 本地音乐 → 每次换场景都会记一条）
ENV_WARN = ("找不到音乐", "打开网易云客户端失败", "音频线程", "内置播放器初始化失败")


def product_threads():
    out = collections.Counter()
    for t in S.threading.enumerate():
        n = t.name
        if any(k in n for k in SANDBOX_THREADS) or n == "MainThread" or n.startswith("Thread-1 (run)"):
            continue
        out["Timer" if isinstance(t, S.threading.Timer) else n] += 1
    return out


def api(sb, name, body=None):
    req = urllib.request.Request(sb.app.url + "api/" + name, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def reload_ok(sb, gid, expect_recorded: bool) -> tuple[bool, str]:
    """存档能重新读出：名人堂（新开一个 HallOfFame 读同一个文件）、coins / debriefs / settings 都是合法 JSON。"""
    from seamstress import postgame
    d = sb.data
    try:
        hof = postgame.HallOfFame(os.path.join(d, "hall_of_fame.json"))
        seen = hof.seen(gid)
        for f in ("coins.json", "settings.json"):
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                json.load(fh)
        p = os.path.join(d, "debriefs.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                json.load(fh)
    except Exception as e:
        return False, f"读存档出错：{e!r}"
    if seen != expect_recorded:
        return False, f"名人堂里这一局 seen={seen}，期望 {expect_recorded}"
    return True, ""


def plan(rng: random.Random, n: int) -> list[dict]:
    games = []
    for i in range(n):
        mode = rng.choices(("CLASSIC", "ARAM", "CHERRY"), (45, 35, 20))[0]
        r = rng.random()
        if r < 0.08:
            var = "dodge"            # 选人中途退出（秒退 / 有人没选）→ 回大厅，不开局
        elif r < 0.15:
            var = "remake"           # 重开（3 分钟早投）
        elif r < 0.27:
            var = "reconnect"        # 掉线重连：客户端连不上 + Live 没了 → Reconnect → 继续
        elif r < 0.33:
            var = "midquit"          # 对局中途客户端整个关掉（lockfile 没了），之后重开客户端回大厅
        else:
            var = "normal"
        games.append({"i": i, "mode": mode, "var": var, "quick": rng.random() < 0.35, "bet": rng.random() < 0.6,
                      "x": rng.random() < 0.1, "bob_bet": rng.random() < 0.5, "close_ov": rng.random() < 0.4,
                      "seed": rng.randint(1, 10 ** 6)})
    return games


def play(sb, g, gid, res):
    a, w = sb.app, sb.world
    mode = g["mode"]
    w.mode, w.queue_id, w.qtype = mode, {"CLASSIC": 420, "ARAM": 450, "CHERRY": 1700}[mode], \
        {"CLASSIC": "RANKED_SOLO_5x5", "ARAM": "ARAM_UNRANKED_5x5", "CHERRY": "CHERRY"}[mode]
    w.gid = gid
    w.game = S.make_game(g["seed"], mode, gid, remake=g["var"] == "remake")
    w.eog_ready, w.live_ok, w.live_events = False, False, []
    t_start = time.monotonic()
    # 阶段时长按真实下限压缩：大厅 / 排队 / 确认各 ≥ 1 个产品轮询周期（Watcher 1 秒、组排线程 ≈ 0.5 秒），
    # quick = 两局间隔 < 5 秒（结算 → 大厅 1 秒 → 排队 1.2 秒 → 确认 0.8 秒 → 选人）
    if not g["quick"]:
        sb.set_phase("Lobby", 1)
        sb.wait(lambda: False, 1.5)
        sb.set_phase("Matchmaking", 1)
        sb.wait(lambda: False, 2.0)
        sb.set_phase("ReadyCheck", 1)
        sb.wait(lambda: False, 1.0)
    else:
        sb.set_phase("Lobby", 1)
        sb.wait(lambda: False, 1.0)
        sb.set_phase("Matchmaking", 1)
        sb.wait(lambda: False, 1.2)
        sb.set_phase("ReadyCheck", 1)
        sb.wait(lambda: False, 0.8)
    sb.set_phase("ChampSelect", 2)
    res["round"] = sb.wait(lambda: bool(a.party.round), 8)
    has_mini = hasattr(a, "bets_mini")                # 2.3.3 没有押注小窗（只用来做 RSS 基线）
    res["mini_open"] = sb.wait(lambda: a.bets_mini.win is not None, 5) if has_mini else None
    if res["mini_open"]:
        sb.wait(lambda: a.bets_mini._loaded, 2)
        if g["bob_bet"]:
            try:
                sb.bob.bet_place("tank", 10, False)
            except Exception as e:
                res.setdefault("notes", []).append(f"Bob 下注：{e!r}")
        if g["bet"]:
            r = api(sb, "bets_mini_stage", {"market": "dmg", "add": 10})
            res["stage"] = r.get("ok"), r.get("error")
        if g["x"]:
            api(sb, "bets_mini_close")
        sb.wait(lambda: False, 1.9)                 # 撤回期 1.5 秒到点发出
    if g["var"] == "dodge":
        sb.set_phase("Lobby", 2)
        res["mini_closed"] = sb.wait(lambda: a.bets_mini.win is None, 6) if has_mini else None
        res["recorded_expect"] = False
        return
    w.live_events = S.live_events(w.game)
    w.live_ok = True
    sb.set_phase("GameStart", 1)
    sb.set_phase("InProgress", 3)
    res["loaded"] = sb.wait(lambda: a.watcher.loaded, 4)
    res["mini_closed"] = sb.wait(lambda: a.bets_mini.win is None, 6) if has_mini else None
    if g["var"] == "reconnect":
        w.lcu_down, w.live_ok = True, False
        sb.poll(6, gap=0.2)
        res["lcu_seen_down"] = not a.status.get("lcu")
        w.lcu_down = False
        sb.set_phase("Reconnect", 2)
        w.live_ok = True
        sb.set_phase("InProgress", 3)
        res["reconnected"] = bool(a.status.get("lcu")) and a.watcher.phase == "InProgress"
    if g["var"] == "midquit":
        w.lcu_down, w.live_ok = True, False
        sb.lcu.remove_lockfile()
        sb.poll(8, gap=0.2)
        res["lcu_seen_down"] = not a.status.get("lcu")
        w.lcu_down = False
        sb.lcu.write_lockfile()
        sb.set_phase("Lobby", 4)
        res["back_lobby"] = a.watcher.phase == "Lobby"
        res["recorded_expect"] = False
        return
    sb.poll(2)
    w.live_ok = False
    sb.set_phase("WaitingForStats", 2)
    w.eog_ready = True
    sb.set_phase("PreEndOfGame", 1)
    sb.set_phase("EndOfGame", 1)
    t0 = time.monotonic()
    res["postgame"] = sb.wait(lambda: a.postgame.last is not None and a.postgame.last.game_id == gid
                              and not a.watcher.postgame_busy, 40)
    res["t_postgame"] = round(time.monotonic() - t0, 2)
    res["overlay"] = sb.wait(lambda: a.overlay.win is not None, 15)
    res["t_overlay"] = round(time.monotonic() - t0, 2)
    res["recorded_expect"] = True
    if g["close_ov"] and res["overlay"]:
        api(sb, "overlay_close")
        res["overlay_closed_by_user"] = sb.wait(lambda: a.overlay.win is None, 3)
    res["t_game"] = round(time.monotonic() - t_start, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--seed", type=int, default=240)
    ap.add_argument("--out", default="/home/user/stress-out/soak_l1.json")
    ap.add_argument("--trace", action="store_true", help="tracemalloc：第 20 局和最后一局的内存增长前 15 名（会变慢）")
    args = ap.parse_args()
    snap20 = None
    if args.trace:
        import tracemalloc
        tracemalloc.start(12)
    rng = random.Random(args.seed)
    games = plan(rng, args.games)
    t_all = time.monotonic()
    sb = S.Sandbox(prefix="ss-soak-l1-")
    a = sb.boot()
    sb.set_phase("Lobby", 4)
    sb.wait(lambda: len(a.party.proto2_peers()) >= 2, 10)
    time.sleep(2)
    base_threads = product_threads()
    base_count = S.threading.active_count()
    rss = [(0, round(sb.rss_mb(), 1))]
    out = {"seed": args.seed, "games": args.games, "base_threads": dict(base_threads), "base_active_count": base_count,
           "per_game": [], "checkpoints": [], "rss": rss, "problems": []}
    last_end = None
    gid0 = 7_300_000_000 + args.seed * 1000
    for g in games:
        gid = gid0 + g["i"]
        mark = sb.collector.mark()
        exc0 = len(S.THREAD_EXC)
        res = {"i": g["i"], "gid": gid, "mode": g["mode"], "var": g["var"], "quick": g["quick"]}
        if last_end is not None:
            res["gap_s"] = round(time.monotonic() - last_end, 2)
        try:
            play(sb, g, gid, res)
        except Exception as e:
            import traceback
            res["driver_error"] = traceback.format_exc()
            out["problems"].append({"i": g["i"], "kind": "driver_error", "detail": repr(e)})
        last_end = time.monotonic()
        ok, why = reload_ok(sb, gid, res.get("recorded_expect", False))
        res["reload_ok"], res["reload_why"] = ok, why
        recs = [r for r in sb.collector.since(mark) if not any(k in r["msg"] for k in ENV_WARN)]
        res["warnings"] = [f'{r["level"]} {r["name"]} [{r["thread"]}] {r["msg"]}' + (("\n" + r["exc"]) if r["exc"] else "")
                           for r in recs]
        res["thread_exc"] = S.THREAD_EXC[exc0:]
        res["active_count"] = S.threading.active_count()
        res["timers"] = len(sb.live_timers())
        res["minis"] = sb.minis()
        res["threads"] = dict(product_threads())
        out["per_game"].append(res)
        flag = []
        if not ok:
            flag.append("reload")
        if res["thread_exc"]:
            flag.append("thread_exc")
        if res.get("recorded_expect") and not res.get("postgame"):
            flag.append("no_postgame")
        if res.get("recorded_expect") and not res.get("overlay"):
            flag.append("no_overlay")
        if g["var"] != "dodge" and res.get("mini_open") and not res.get("mini_closed"):
            flag.append("bets_mini_stuck")
        if res["minis"]["fake_windows_alive"] > 1:
            flag.append("windows_leak")
        if not res.get("mini_open") and hasattr(a, "bets_mini"):
            flag.append("bets_mini_not_open")
        if flag:
            out["problems"].append({"i": g["i"], "kind": ",".join(flag), "res": {k: v for k, v in res.items() if k != "threads"}})
        print(f'[{g["i"]:3d}] {g["mode"]:7s} {g["var"]:9s} q={int(g["quick"])} pg={res.get("t_postgame")} '
              f'ov={res.get("overlay")} mini={res.get("mini_open")} thr={res["active_count"]} tm={res["timers"]} '
              f'warn={len(res["warnings"])} {",".join(flag)}', flush=True)
        if args.trace and g["i"] == 19:
            import gc
            gc.collect()
            snap20 = tracemalloc.take_snapshot()
        if (g["i"] + 1) % 20 == 0 or g["i"] == len(games) - 1:
            # 安静点：用户关掉赛后小窗，回大厅等 3 秒 → 产品线程 / 定时器 / 小窗必须回到起点
            if a.overlay.win is not None:
                api(sb, "overlay_close")
            sb.set_phase("Lobby", 2)
            sb.wait(lambda: False, 3.0)
            cur = product_threads()
            diff = {k: cur.get(k, 0) - base_threads.get(k, 0) for k in set(cur) | set(base_threads)
                    if cur.get(k, 0) != base_threads.get(k, 0)}
            cp = {"after": g["i"] + 1, "rss_mb": round(sb.rss_mb(), 1), "active_count": S.threading.active_count(),
                  "thread_diff": diff, "timers": len(sb.live_timers()), "minis": sb.minis(),
                  "timer_targets": [getattr(t.function, "__qualname__", str(t.function)) for t in sb.live_timers()]}
            out["checkpoints"].append(cp)
            rss.append((g["i"] + 1, cp["rss_mb"]))
            print("  checkpoint", cp, flush=True)
            if diff or cp["timers"] or cp["minis"]["fake_windows_alive"]:
                out["problems"].append({"i": g["i"], "kind": "checkpoint_not_baseline", "res": cp})
    if args.trace and snap20 is not None:
        import gc
        gc.collect()
        top = tracemalloc.take_snapshot().compare_to(snap20, "traceback")[:15]
        out["trace_top"] = [{"kb": round(t.size_diff / 1024, 1), "count": t.count_diff,
                             "tb": [f"{f.filename}:{f.lineno}" for f in t.traceback[-8:]]} for t in top]
        out["traced_mb"] = round(tracemalloc.get_traced_memory()[0] / 1e6, 1)
    try:
        from seamstress.version import APP_VERSION
        import seamstress
        out["code"] = {"version": APP_VERSION, "file": seamstress.__file__}
    except Exception:
        pass
    out["elapsed_s"] = round(time.monotonic() - t_all, 1)
    out["net_blocked"] = dict(S.Net.blocked)
    from seamstress import postgame
    hof = postgame.HallOfFame(os.path.join(sb.data, "hall_of_fame.json"))
    out["hof_games_seen"] = sum(1 for r in out["per_game"] if hof.seen(r["gid"]))
    out["expected_recorded"] = sum(1 for r in out["per_game"] if r.get("recorded_expect"))
    out["coins_final"] = a.coinhub.coins.data.get("balance")
    out["data_dir"] = sb.data
    sb.stop()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("DONE", json.dumps({k: out[k] for k in ("elapsed_s", "hof_games_seen", "expected_recorded", "rss")}, ensure_ascii=False))
    print("PROBLEMS", len(out["problems"]))
    os._exit(0)


if __name__ == "__main__":
    main()
