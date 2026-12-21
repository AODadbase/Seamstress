"""第 4 层：性能对比 v2.3.3 vs main。每个指标两个版本**交替**跑（一轮 2.3.3、一轮 main …），抵消机器负载漂移；
每个样本都在独立进程里（SEAMSTRESS_ROOT + python -I，代码互不串）。记录每轮前后的 load average。

    python stress/soak/perf.py --rounds 6 --out /home/user/stress-out/perf.json
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
VERS = {"2.3.3": "/home/user/seamstress-233", "main": os.path.dirname(os.path.dirname(HERE))}


def run(ver, *args, timeout=900):
    env = dict(os.environ, SEAMSTRESS_ROOT=VERS[ver], PYTHONUNBUFFERED="1")
    env.pop("PYTHONPATH", None)
    t0 = time.monotonic()
    cp = subprocess.run([sys.executable, "-I", os.path.join(HERE, "perf_worker.py"), *args], capture_output=True, text=True,
                        timeout=timeout, env=env)
    line = next((x for x in cp.stdout.splitlines() if x.startswith("RESULT ")), None)
    if line is None:
        raise RuntimeError(f"{ver} {args} 没有结果：rc={cp.returncode}\n" + "\n".join(
            x for x in cp.stderr.splitlines() if "ALSA" not in x)[-3000:])
    d = json.loads(line[7:])
    d["_wall_s"] = round(time.monotonic() - t0, 2)
    return d


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def stats(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "p50": round(pct(xs, 0.5), 1) if xs else None, "p95": round(pct(xs, 0.95), 1) if xs else None,
            "max": round(max(xs), 1) if xs else None, "mean": round(statistics.mean(xs), 1) if xs else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--startup", type=int, default=30)
    ap.add_argument("--rounds", type=int, default=6, help="战报 / 首帧：每版本几轮（每轮一个进程 --n 个样本）")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--only", default="startup,postgame,firstframe")
    ap.add_argument("--out", default="/home/user/stress-out/perf.json")
    a = ap.parse_args()
    only = a.only.split(",")
    raw = {v: {"startup": [], "postgame": [], "overlay_ff": [], "bets_ff": []} for v in VERS}
    load = []
    t_all = time.monotonic()
    order = list(VERS)
    if "startup" in only:
        for i in range(a.startup):
            for v in (order if i % 2 == 0 else order[::-1]):
                raw[v]["startup"].append(run(v, "startup"))
            load.append(("startup", i, os.getloadavg()[0]))
        print("startup done", time.monotonic() - t_all, flush=True)
    if "postgame" in only:
        for i in range(a.rounds):
            for v in (order if i % 2 == 0 else order[::-1]):
                l0 = os.getloadavg()[0]
                d = run(v, "postgame", "--n", str(a.n))
                d["_load"] = (l0, os.getloadavg()[0])
                raw[v]["postgame"].append(d)
                print("postgame", i, v, d["_wall_s"], d["_load"], flush=True)
    if "firstframe" in only:
        for i in range(a.rounds):
            for v in (order if i % 2 == 0 else order[::-1]):
                raw[v]["overlay_ff"].append(run(v, "firstframe", "--n", str(a.n)))
            raw["main"]["bets_ff"].append(run("main", "firstframe", "--n", str(a.n), "--page", "bets_mini.html"))
            load.append(("firstframe", i, os.getloadavg()[0]))
            print("firstframe", i, flush=True)
    summ = {}
    for v in VERS:
        s = {}
        st = raw[v]["startup"]
        for k in ("import_ms", "init_ms", "first_api_ms", "total_ms", "proc_to_ready_ms"):
            s["startup." + k] = stats([x[k] for x in st])
        pg = raw[v]["postgame"]
        for mode in ("CLASSIC", "ARAM", "CHERRY"):
            for m in ("handle", "overlay", "card"):
                allx = [y for x in pg for y in x.get(mode, {}).get(m, [])]
                cold = [x.get(mode, {}).get(m, [None])[0] for x in pg]
                warm = [y for x in pg for y in x.get(mode, {}).get(m, [])[1:]]
                s[f"postgame.{mode}.{m}"] = stats(allx)
                s[f"postgame.{mode}.{m}.cold"] = stats(cold)
                s[f"postgame.{mode}.{m}.warm"] = stats(warm)
        s["overlay_ff.ready_ms"] = stats([y for x in raw[v]["overlay_ff"] for y in x["ready_ms"]])
        s["overlay_ff.fcp_ms"] = stats([y for x in raw[v]["overlay_ff"] for y in x["fcp_ms"]])
        if raw[v]["bets_ff"]:
            s["bets_ff.ready_ms"] = stats([y for x in raw[v]["bets_ff"] for y in x["ready_ms"]])
        s["_code"] = next((x.get("_code") for k in ("startup", "postgame", "overlay_ff") for x in raw[v][k]), None)
        summ[v] = s
    cmp = {}
    for k, b in summ["2.3.3"].items():
        m = summ["main"].get(k)
        if isinstance(b, dict) and b.get("p50") and m and m.get("p50"):
            cmp[k] = {"2.3.3_p50": b["p50"], "main_p50": m["p50"], "ratio_p50": round(m["p50"] / b["p50"], 3),
                      "2.3.3_p95": b["p95"], "main_p95": m["p95"], "ratio_p95": round(m["p95"] / b["p95"], 3) if b["p95"] else None}
    res = {"summary": summ, "compare": cmp, "load": load, "elapsed_s": round(time.monotonic() - t_all, 1),
           "nproc": os.cpu_count(), "raw": raw}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for k, c in cmp.items():
        flag = "  <-- >20% 慢" if c["ratio_p50"] > 1.2 else ""
        print(f"{k:40s} 2.3.3 p50={c['2.3.3_p50']:>9} main p50={c['main_p50']:>9} x{c['ratio_p50']}{flag}")


if __name__ == "__main__":
    main()
