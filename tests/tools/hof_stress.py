"""L4：压力和并发（名人堂 ③ 期加固）。

连续出图（一个进程里一张接一张，按线上的调法：Discord 横版 / 竖版带 GIF，本机小窗带 webp）：
    python tests/tools/hof_stress.py soak --repo /tmp/p3hard --on 1 --n 500 --seed0 100000 --out /tmp/p3hard-logs/l4/branch_on.json
    python tests/tools/hof_stress.py soak --repo /tmp/p3main --n 500 --seed0 100000 --out /tmp/p3hard-logs/l4/main.json
  每张的耗时（p50 / p95 / 最大），每 50 张记一次进程 RSS、线程数、打开的文件数；跑在一个新建的空 TMPDIR 里，跑完查它是空的。
并发：
    python tests/tools/hof_stress.py threads --pairs 20 --seed0 200000 --out /tmp/p3hard-logs/l4/threads.json
    python tests/tools/hof_stress.py procs --pairs 6 --seed0 200000 --out /tmp/p3hard-logs/l4/procs.json
  两个线程（两个进程）同时出两张不同的卡，结果和各自单独出逐字节相同。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def _sha(b):
    return hashlib.sha256(b).hexdigest()[:20] if b else None


def proc_stat() -> dict:
    out = {}
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith(("VmRSS", "VmHWM", "Threads")):
                k, v = line.split(":", 1)
                out[k] = int(v.split()[0])
    out["fds"] = len(os.listdir("/proc/self/fd"))
    return out


def pct(xs: list, p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))] if xs else 0.0


def soak(a) -> None:
    sys.path.insert(0, HERE)
    import hof_fuzz as F
    F.setup_path(a.repo)
    tmp = tempfile.mkdtemp(prefix="hof-soak-")
    os.environ["TMPDIR"] = tmp
    tempfile.tempdir = tmp
    sw = "absent"
    try:
        from seamstress import report_diamond as RD
        RD.ENABLED = bool(a.on)
        sw = "on" if a.on else "off"
    except ImportError:
        pass
    from seamstress import charts  # noqa: F401
    cases = [F.build(s) for s in range(a.seed0, a.seed0 + a.n)]
    times, marks, sizes = [], [], []
    marks.append({"i": 0, **proc_stat()})
    layered = 0
    t_all = time.perf_counter()
    for i, c in enumerate(cases, 1):
        t = time.perf_counter()
        png, info = F.render(c)
        times.append(time.perf_counter() - t)
        sizes.append((len(png or b""), len(info.get("motion") or b"")))
        layered += bool(info.get("diamond_state") or info.get("diamond"))
        if i % 50 == 0:
            marks.append({"i": i, **proc_stat()})
    wall = time.perf_counter() - t_all
    time.sleep(1.0)
    left = os.listdir(tmp)
    end = proc_stat()
    try:
        os.rmdir(tmp)
    except OSError:
        pass
    by = {}
    for c, t in zip(cases, times):
        k = c["desc"]["layout"]
        by.setdefault(k, []).append(t)
    rep = {"repo": a.repo, "switch": sw, "n": a.n, "seeds": f"range({a.seed0}, {a.seed0 + a.n})", "wall_s": round(wall, 1),
           "p50": round(pct(times, .5), 3), "p95": round(pct(times, .95), 3), "max": round(max(times), 3), "mean": round(sum(times) / len(times), 3),
           "by_layout": {k: {"n": len(v), "p50": round(pct(v, .5), 3), "p95": round(pct(v, .95), 3), "max": round(max(v), 3)} for k, v in by.items()},
           "rss_kb": marks, "end": end, "tmp_left": left, "max_png": max(s[0] for s in sizes), "max_motion": max(s[1] for s in sizes),
           "times": [round(t, 3) for t in times], "cpu": os.cpu_count(), "affinity": sorted(os.sched_getaffinity(0))}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(rep, open(a.out, "w"), indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k not in ("times", "rss_kb")}))
    print("RSS MB:", [round(m["VmRSS"] / 1024) for m in marks])


def _cases(seed0: int, pairs: int):
    import hof_fuzz as F
    seeds, s = [], seed0
    while len(seeds) < 2 * pairs:                      # 只挑开关打开时真有称号层的横版卡（并发要压到的是称号层）
        c = F.build(s)
        if c["desc"]["layout"] in ("wide",) and any(t in F.CANVAS or t in ("hf_red_thread", "hf_lighthouse") for t in c["desc"]["fames"][:1] + c["desc"]["fames"][1:]):
            seeds.append(s)
        s += 1
    return seeds


def threads(a) -> None:
    sys.path.insert(0, HERE)
    import hof_fuzz as F
    F.setup_path(REPO)
    from seamstress import report_diamond as RD
    RD.ENABLED = True
    seeds = _cases(a.seed0, a.pairs)
    solo = {}
    for s in seeds:
        png, info = F.render(F.build(s))
        solo[s] = (_sha(png), _sha(info.get("motion")), info.get("diamond_state"), info.get("diamond"))
    bad, res = [], []
    for i in range(a.pairs):
        x, y = seeds[2 * i], seeds[2 * i + 1]
        bar = threading.Barrier(2)
        got = {}

        def go(s):
            c = F.build(s)
            bar.wait()
            png, info = F.render(c)
            got[s] = (_sha(png), _sha(info.get("motion")), info.get("diamond_state"), info.get("diamond"))
        ts = [threading.Thread(target=go, args=(s,)) for s in (x, y)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        ok = got[x] == solo[x] and got[y] == solo[y]
        res.append({"pair": [x, y], "same": ok, "state": [solo[x][2], solo[y][2]], "dropped": [solo[x][3], solo[y][3]]})
        if not ok:
            bad.append({"pair": [x, y], "solo": [solo[x], solo[y]], "threaded": [got[x], got[y]]})
    # 再来一轮：同一张卡两个线程同时出（共享的进程级缓存：雷达状态、缺字表、字体对象）
    same_card = []
    for s in seeds[:4]:
        bar = threading.Barrier(2)
        outs = []

        def go2():
            c = F.build(s)
            bar.wait()
            png, info = F.render(c)
            outs.append((_sha(png), _sha(info.get("motion"))))
        ts = [threading.Thread(target=go2) for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        same_card.append({"seed": s, "same": all(o == solo[s][:2] for o in outs)})
    rep = {"pairs": a.pairs, "seeds": seeds, "pairs_same": sum(r["same"] for r in res), "bad": bad, "res": res, "same_card": same_card}
    json.dump(rep, open(a.out, "w"), indent=1)
    print(json.dumps({"pairs": a.pairs, "pairs_same": rep["pairs_same"], "same_card": same_card, "bad": len(bad)}))
    sys.exit(1 if bad or not all(r["same"] for r in same_card) else 0)


def one_proc(a) -> None:
    sys.path.insert(0, HERE)
    import hof_fuzz as F
    F.setup_path(REPO)
    from seamstress import report_diamond as RD
    RD.ENABLED = True
    out = {}
    for s in a.seeds:
        png, info = F.render(F.build(s))
        out[s] = [_sha(png), _sha(info.get("motion"))]
    print(json.dumps(out))


def procs(a) -> None:
    sys.path.insert(0, HERE)
    import hof_fuzz as F
    F.setup_path(REPO)
    seeds = _cases(a.seed0, a.pairs)
    me = [sys.executable, os.path.abspath(__file__), "one"]

    def run(ss, par=False):
        return subprocess.Popen(me + ["--seeds"] + [str(s) for s in ss], stdout=subprocess.PIPE, text=True, cwd="/tmp")
    solo = {}
    for s in seeds:
        p = run([s])
        solo.update(json.loads(p.communicate()[0]))
    bad, n = [], 0
    for i in range(a.pairs):
        x, y = seeds[2 * i], seeds[2 * i + 1]
        p1, p2 = run([x]), run([y])
        g = {}
        g.update(json.loads(p1.communicate()[0]))
        g.update(json.loads(p2.communicate()[0]))
        n += 1
        if g[str(x)] != solo[str(x)] or g[str(y)] != solo[str(y)]:
            bad.append({"pair": [x, y], "solo": [solo[str(x)], solo[str(y)]], "par": [g[str(x)], g[str(y)]]})
    rep = {"pairs": n, "seeds": seeds, "same": n - len(bad), "bad": bad}
    json.dump(rep, open(a.out, "w"), indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k != "seeds"}))
    sys.exit(1 if bad else 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("soak")
    s.add_argument("--repo", default=REPO)
    s.add_argument("--on", type=int, default=0)
    s.add_argument("--n", type=int, default=500)
    s.add_argument("--seed0", type=int, default=100000)
    s.add_argument("--out", required=True)
    for name in ("threads", "procs"):
        t = sub.add_parser(name)
        t.add_argument("--pairs", type=int, default=20)
        t.add_argument("--seed0", type=int, default=200000)
        t.add_argument("--out", required=True)
    o = sub.add_parser("one")
    o.add_argument("--seeds", nargs="+", type=int)
    a = ap.parse_args()
    {"soak": soak, "threads": threads, "procs": procs, "one": one_proc}[a.cmd](a)


if __name__ == "__main__":
    main()
