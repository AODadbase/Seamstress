"""R211 tester: property checks on real games (local only; same data sources as real_eval).

    python -m tests.r211_tester.real_props [opgg_cache.json] [n_games]
Monotonicity (raise one player's good stat / lower deaths -> that player's total must not drop), adjusted vs plain;
cap |adj - plain| <= 8; determinism; JSON round-trip of the stored table re-rates bit-identically.
"""
from __future__ import annotations

import copy
import json
import sys
import time

from seamstress import accum, adjust as A, opgg, postgame as P, score8 as S
from tests.r210_tester import harness as H
from tests.r211_tester import real_eval as R

BUMPS = (("totalDamageDealtToChampions", 1.3), ("kills", None), ("assists", None), ("deaths", -1), ("totalMinionsKilled", 1.2),
         ("visionScore", 1.3), ("timeCCingOthers", 1.5), ("totalHealsOnTeammates", 1.5), ("goldEarned", 1.1))


def rate(m, t, rank, adj):
    rep = P.parse(H.v5_to_eog(m, 0, True))
    P.attach_match(rep, {"match": m, "timeline": t, "rank": rank})
    rep.adj = adj
    P.rank_six(rep) if hasattr(P, "rank_six") else P.assign_titles(rep)
    return rep


def bumped(m, i, key, k):
    m = copy.deepcopy(m)
    p = m["info"]["participants"][i]
    if key not in p:
        return None
    v = p[key]
    if k is None:
        p[key] = v + 2
    elif k == -1:
        if v < 1:
            return None
        p[key] = v - 1
    else:
        p[key] = v * k if v else 0
        if not v:
            return None
    return m


def main(argv):
    cache = argv[0] if argv else None
    ng = int(argv[1]) if len(argv) > 1 else 12
    client = None
    if cache:
        client = opgg.Client(cache, post=lambda b: (_ for _ in ()).throw(RuntimeError("offline")))
        client.data = json.load(open(cache, encoding="utf-8"))
        client.clock = lambda: max(e["t"] for e in client.data["e"].values()) + 60
    G = [g for g in R.games() if g[3]["info"].get("queueId") in (420, 440, 400, 480, 490, 450, 2400, 1700, 1710)]
    sr = [g for g in G if g[3]["info"]["gameMode"] == "CLASSIC"][:ng]
    lob = [g for g in G if g[3]["info"]["gameMode"] != "CLASSIC"][:max(2, ng // 4)]
    rank = {"tier": "EMERALD", "division": "IV", "n": 10}
    viol_adj = viol_plain = checks = cap_bad = det_bad = 0
    worst = []
    t0 = time.time()
    for _, mid, d, m, t in sr + lob:
        rep0 = P.parse(H.v5_to_eog(m, 0, True))
        P.attach_match(rep0, {"match": m, "timeline": t, "rank": rank})
        adj = A.build(S.GV(rep0, rep0.match, None), rep0.avg_rank, client, None, accum.patch_of(m["info"]["gameVersion"]))
        if not adj:
            continue
        a0 = rate(m, t, rank, adj)
        p0 = rate(m, t, rank, None)
        a0b = rate(m, t, rank, json.loads(json.dumps(adj)))
        det_bad += [p.total for p in a0.players] != [p.total for p in a0b.players]
        cap_bad += sum(abs(x.total - y.total) > S.ADJ_TOTAL_CAP + 1e-6 for x, y in zip(a0.players, p0.players))
        n = len(m["info"]["participants"])
        for i in range(n):
            key_of = lambda rep: next(j for j, p in enumerate(rep.players) if p.champion_id == m["info"]["participants"][i]["championId"])
            j = key_of(a0)
            for key, k in BUMPS:
                mb = bumped(m, i, key, k)
                if mb is None:
                    continue
                checks += 1
                a1 = rate(mb, t, rank, adj)
                p1 = rate(mb, t, rank, None)
                da = a1.players[j].total - a0.players[j].total
                dp = p1.players[j].total - p0.players[j].total
                if da < -0.05:
                    viol_adj += 1
                    worst.append((da, dp, mid[-5:], a0.players[j].champion, a0.players[j].role, key))
                if dp < -0.05:
                    viol_plain += 1
    worst.sort()
    print(f"games sr={len(sr)} lobby={len(lob)} checks={checks} time={time.time() - t0:.0f}s")
    print(f"monotonicity violations: adjusted={viol_adj} plain(2.1.0)={viol_plain}")
    from collections import Counter
    print("  by stat:", Counter(w[5] for w in worst))
    worst = [w for w in worst if w[5] != "goldEarned"]
    for w in worst[:15]:
        print("  adj drop %.2f (plain %.2f) %s %s %s %s" % w)
    print(f"cap violations={cap_bad} determinism/roundtrip mismatches={det_bad}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
