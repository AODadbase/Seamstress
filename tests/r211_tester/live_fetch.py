"""R211 tester: fill an OP.GG cache for chosen real games through the app's own client, politely (>= 1.1 s between
requests, hard cap). Network; local only:  python -m tests.r211_tester.live_fetch cache.json MAXCALLS matchId..."""
from __future__ import annotations

import sys
import threading
import time

from seamstress import accum, adjust as A, opgg, score8 as S
from tests.r211_tester import real_eval as R


def main(argv):
    cache, cap, ids = argv[0], int(argv[1]), set(argv[2:])
    lock, state = threading.Lock(), {"last": 0.0, "n": 0, "log": []}

    def polite(body):
        with lock:
            if state["n"] >= cap:
                raise RuntimeError("tester cap")
            wait = state["last"] + 1.1 - time.time()
            if wait > 0:
                time.sleep(wait)
            state["last"] = time.time()
            state["n"] += 1
        t = time.time()
        try:
            r = opgg.http_post(body)
            state["log"].append((body["params"]["name"], round(time.time() - t, 2), "ok" if "result" in r else str(r.get("error"))[:60]))
            return r
        except Exception as e:
            state["log"].append((body["params"]["name"], round(time.time() - t, 2), type(e).__name__))
            raise

    cl = opgg.Client(cache, post=polite)
    for _, mid, d, m, t in R.games():
        if mid not in ids:
            continue
        rep = R.rep_of(m, t, {"tier": "EMERALD", "division": "IV", "n": 10})
        x = time.time()
        started = cl.gather(A.jobs_for(S.GV(rep, rep.match, None), rep.avg_rank), accum.patch_of(m["info"]["gameVersion"]), 2.5)
        print(mid, "started", started, "gather returned after %.2fs" % (time.time() - x))
        end = time.time() + 90
        while cl.flying and time.time() < end:
            time.sleep(0.2)
    cl.save()
    print("requests", state["n"])
    for row in state["log"]:
        print("  ", row)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
