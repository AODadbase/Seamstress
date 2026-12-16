"""R211 tester: added post-game latency (local only).  python -m tests.r211_tester.latency"""
from __future__ import annotations

import json
import os
import random
import tempfile
import threading
import time

from seamstress import accum, adjust as A, opgg, postgame as P, score8 as S
from tests.r210_tester import harness as H
from tests.r211_tester import real_eval as R


def full_store(path, cells=3000, patch="16.24"):
    st = accum.Store(path)
    rnd = random.Random(1)
    mids = [m for m in A.ADJ_METRICS] + ["vis_pm", "wards_pm", "kp", "dmg_share"]
    roles = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
    pmin = int(patch.split(".")[1])
    while len(st.data["cells"]) < cells:
        p = f"16.{rnd.randint(max(1, pmin - 20), pmin)}"
        k = f"{p}|sr|{rnd.choice(roles)}|{rnd.choice([0] + list(A.classes()))}|{rnd.choice(accum.TIER_BUCKETS)}"
        st.data["cells"][k] = {"t": st.today(), "n": 5, "s": {m: [5.0, 5.0 * rnd.uniform(0.5, 2)] for m in mids}}
    st.save()
    return st


def main():
    G = [g for g in R.games() if g[3]["info"]["gameMode"] == "CLASSIC" and g[4] is not None][:8]
    rank = {"tier": "EMERALD", "division": "IV", "n": 10}
    tmp = tempfile.mkdtemp()
    st = full_store(os.path.join(tmp, "score_accum.json"))
    print("store cells", len(st.data["cells"]), "bytes", os.path.getsize(os.path.join(tmp, "score_accum.json")))
    t_st = time.perf_counter(); accum.Store(os.path.join(tmp, "score_accum.json")); print("store load+purge %.0f ms" % ((time.perf_counter() - t_st) * 1e3))
    cache = json.load(open("/tmp/r211_qa/opgg_cache.json", encoding="utf-8")) if os.path.exists("/tmp/r211_qa/opgg_cache.json") else None
    tp, ta, tb, tl, tsv = [], [], [], [], []
    for _, mid, d, m, t in G:
        rep = R.rep_of(m, t, rank)
        x = time.perf_counter(); S.rate(rep, rep.match, rep.timeline, rep.avg_rank); tp.append(time.perf_counter() - x)
        client = None
        if cache:
            client = opgg.Client(None, post=lambda b: (_ for _ in ()).throw(RuntimeError("offline")))
            client.data = json.loads(json.dumps(cache)); client.clock = lambda: max(e["t"] for e in client.data["e"].values()) + 60
        rep = R.rep_of(m, t, rank)
        x = time.perf_counter(); adj = A.build(S.GV(rep, rep.match, None), rep.avg_rank, client, st, accum.patch_of(m["info"]["gameVersion"])); tb.append(time.perf_counter() - x)
        x = time.perf_counter(); S.rate(rep, rep.match, rep.timeline, rep.avg_rank, baselines=A.baselines(adj)); ta.append(time.perf_counter() - x)
        rep.adj = adj
        P.assign_titles(rep)
        ad = A.Adjuster(type("C", (), {"general": {}})(), tmp, store=st)
        x = time.perf_counter(); ad.learn(rep); tl.append(time.perf_counter() - x)
    ms = lambda xs: "%.0f ms (max %.0f)" % (1e3 * sum(xs) / len(xs), 1e3 * max(xs))
    print("rate plain   ", ms(tp)); print("rate adjusted", ms(ta)); print("build (3000-cell store, warm OP.GG cache)", ms(tb)); print("learn+save   ", ms(tl))
    # cold cache: OP.GG hangs -> prepare must return within the budget
    for label, post in (("hang", lambda b: time.sleep(30)), ("500", lambda b: (_ for _ in ()).throw(OSError("500"))),
                        ("garbage", lambda b: {"result": {"content": [{"type": "text", "text": "\x00" * 1000}]}})):
        _, mid, d, m, t = G[0]
        rep = R.rep_of(m, t, rank)
        cl = opgg.Client(os.path.join(tmp, f"c_{label}.json"), post=post)
        ad = A.Adjuster(type("C", (), {"general": {}})(), tmp, client=cl, store=accum.Store(None))
        x = time.perf_counter(); adj = ad.prepare(rep); dt = time.perf_counter() - x
        print(f"prepare cold/{label}: {dt * 1e3:.0f} ms, started {cl.calls} requests, threads alive {threading.active_count()}, adj src {(adj or {}).get('src')}")
    print("tmp", tmp)


if __name__ == "__main__":
    main()
