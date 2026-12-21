"""冷启动补样本（review §6 第 7 项）：main 与 2.3.3 交替，每次一个全新的 python 进程。
每一轮、每个版本各起两个进程：
  - startup：import seamstress.app → App() → 第一次 /api/state（stress/soak/perf_worker.py startup，与 soak 层同一口径）
  - postgame --n 1：进程里第一次 PostGame.handle / 赛后小窗出图 / Discord 整卡出图（= 冷样本），三种模式各 1 个
轮次奇偶交换先后（ABBA），每个样本记 load average。
    python3 stress/gaps/coldstart.py --rounds 40 --out /home/user/stress-out/raw/gaps/coldstart.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SOAK = os.path.join(os.path.dirname(HERE), "soak")
sys.path.insert(0, SOAK)
import perf as P  # noqa: E402

P.VERS = {"2.3.3": os.environ.get("BASE233", "/home/user/seamstress-233"),
          "main": os.environ.get("MAIN_SRC", os.path.dirname(os.path.dirname(HERE)))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=40)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-secs", type=float, default=0, help="到时间就存档退出（下次接着跑）；0 = 不限")
    a = ap.parse_args()
    order = list(P.VERS)
    part = a.out + ".partial"
    raw = {v: {"startup": [], "postgame": []} for v in order}
    if os.path.exists(part):                       # 每轮落盘：进程被杀后接着跑（已完成的轮次保留）
        with open(part, encoding="utf-8") as f:
            raw = json.load(f)
    done = len(raw[order[0]]["startup"])
    t0 = time.monotonic()
    for i in range(done, a.rounds):
        if a.max_secs and time.monotonic() - t0 > a.max_secs:
            print(f"到时间：已完成 {i} 轮，下次接着跑", flush=True)
            return

        for v in (order if i % 2 == 0 else order[::-1]):
            l0 = os.getloadavg()[0]
            s = P.run(v, "startup")
            s["_load"] = l0
            raw[v]["startup"].append(s)
            l0 = os.getloadavg()[0]
            g = P.run(v, "postgame", "--n", "1")
            g["_load"] = l0
            raw[v]["postgame"].append(g)
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(part, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        print(f"round {i + 1}/{a.rounds} {time.monotonic() - t0:.0f}s load={os.getloadavg()[0]:.1f}", flush=True)
    summ = {}
    for v in order:
        s = {}
        st = raw[v]["startup"]
        for k in ("import_ms", "init_ms", "first_api_ms", "total_ms", "proc_to_ready_ms"):
            s["startup." + k] = P.stats([x[k] for x in st])
        for mode in ("CLASSIC", "ARAM", "CHERRY"):
            for m in ("handle", "overlay", "card"):
                s[f"cold.{mode}.{m}"] = P.stats([x[mode][m][0] for x in raw[v]["postgame"]])
        s["_ok"] = all(x["ok"] for x in st)
        s["_code"] = st[0].get("_code")
        s["_load"] = P.stats([x["_load"] for x in st + raw[v]["postgame"]])
        summ[v] = s
    cmp = {}
    for k, b in summ["2.3.3"].items():
        m = summ["main"].get(k)
        if k.startswith("_") or not (isinstance(b, dict) and b.get("p50") and m):
            continue
        cmp[k] = {"n": (b["n"], m["n"]), "2.3.3": [b["p50"], b["p95"], b["max"]], "main": [m["p50"], m["p95"], m["max"]],
                  "ratio_p50": round(m["p50"] / b["p50"], 3), "ratio_p95": round(m["p95"] / b["p95"], 3)}
    res = {"summary": summ, "compare": cmp, "elapsed_s": round(time.monotonic() - t0, 1), "nproc": os.cpu_count(),
           "vers": P.VERS, "raw": raw}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(f"{'指标':38s} {'n':>7s} {'2.3.3 p50/p95/max':>24s} {'main p50/p95/max':>24s}  p50比 p95比")
    for k, c in cmp.items():
        flag = "  <-- >20%" if max(c["ratio_p50"], c["ratio_p95"]) > 1.2 else ""
        print(f"{k:38s} {str(c['n']):>7s} {'/'.join(map(str, c['2.3.3'])):>24s} {'/'.join(map(str, c['main'])):>24s}  "
              f"{c['ratio_p50']:.2f} {c['ratio_p95']:.2f}{flag}")
    print(f"load average（采样时）2.3.3 {summ['2.3.3']['_load']}  main {summ['main']['_load']}；用时 {res['elapsed_s']}s")


if __name__ == "__main__":
    main()
