"""把 soak_l1.json 摘成报告要的数（局数分布、问题、用时、RSS、两局间隔）。  python stress/soak/summarize.py /home/user/stress-out/soak_l1.json"""
import collections, json, sys
d = json.load(open(sys.argv[1]))
pg = d["per_game"]
print("games", len(pg), "elapsed_s", d["elapsed_s"], "seed", d["seed"], "code", d.get("code"))
print("mode x var", dict(collections.Counter((r["mode"], r["var"]) for r in pg)))
print("mode", dict(collections.Counter(r["mode"] for r in pg)), "var", dict(collections.Counter(r["var"] for r in pg)),
      "quick", sum(r["quick"] for r in pg))
def pct(xs, q):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(round((len(xs) - 1) * q)))] if xs else None
for k in ("t_postgame", "t_overlay", "t_game", "gap_s"):
    xs = [r[k] for r in pg if r.get(k) is not None]
    print(k, "n", len(xs), "p50", pct(xs, .5), "p95", pct(xs, .95), "max", max(xs) if xs else None)
q = [r["gap_s"] for r in pg if r.get("quick") and r.get("gap_s") is not None]
print("quick gap (上一局结束→本局开始驱动) max", max(q) if q else None)
print("expected_recorded", d["expected_recorded"], "hof_seen", d["hof_games_seen"])
print("reload fail", [r["i"] for r in pg if not r["reload_ok"]])
print("thread_exc", sum(len(r["thread_exc"]) for r in pg), "warnings", sum(len(r["warnings"]) for r in pg))
print("warn samples", collections.Counter(w.split("\n")[0][:150] for r in pg for w in r["warnings"]).most_common(10))
print("mini_open", collections.Counter(r.get("mini_open") for r in pg), "mini_closed", collections.Counter(r.get("mini_closed") for r in pg))
print("loaded", collections.Counter(r.get("loaded") for r in pg if r["var"] not in ("dodge",)))
print("reconnect", collections.Counter((r.get("lcu_seen_down"), r.get("reconnected")) for r in pg if r["var"] == "reconnect"))
print("midquit", collections.Counter((r.get("lcu_seen_down"), r.get("back_lobby")) for r in pg if r["var"] == "midquit"))
print("stage", collections.Counter(str(r.get("stage")) for r in pg))
print("active_count", collections.Counter(r["active_count"] for r in pg), "timers", collections.Counter(r["timers"] for r in pg),
      "windows", collections.Counter(r["minis"]["fake_windows_alive"] for r in pg))
print("checkpoints")
for c in d["checkpoints"]:
    print("  ", c["after"], c["rss_mb"], c["active_count"], c["thread_diff"], c["timers"], c["minis"])
print("problems", collections.Counter(p["kind"] for p in d["problems"]))
for p in d["problems"]:
    if p["kind"] != "no_overlay":
        print("  ", p["i"], p["kind"], json.dumps(p.get("res"), ensure_ascii=False)[:600])
print("no_overlay vars", collections.Counter(pg[p["i"]]["var"] for p in d["problems"] if p["kind"] == "no_overlay"))
print("net_blocked", d.get("net_blocked"))
print("base_threads", d["base_threads"], d["base_active_count"])
