"""R211 tester: before/after scoring on real Match-V5 data (not collected by pytest; needs local raw data).

    python -m tests.r211_tester.real_eval [opgg_cache.json]
Raw games: $R211_REAL_DIRS (os.pathsep-separated; default /tmp/riot_george:/tmp/riot). Names / puuids are anonymised on load.
OP.GG data comes only from the given cache file (offline: the transport always fails).
"""
from __future__ import annotations

import glob
import json
import os
import statistics as st
import sys
from collections import defaultdict

from seamstress import accum, adjust as A, opgg, postgame as P, score8 as S
from tests.r210_tester import harness as H

DIRS = os.environ.get("R211_REAL_DIRS", os.pathsep.join(("/tmp/riot_george", "/tmp/riot"))).split(os.pathsep)
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")


def games():
    seen, out = set(), []
    for d in DIRS:
        for f in sorted(glob.glob(os.path.join(d, "m_*.json"))):
            mid = os.path.basename(f)[2:-5]
            if mid in seen:
                continue
            seen.add(mid)
            H.REAL_DIR = d
            m, t = H.load(mid)
            out.append((m["info"].get("gameCreation", 0), mid, d, m, t))
    out.sort(key=lambda x: x[0])
    return out


def rep_of(m, t, rank):
    rep = P.parse(H.v5_to_eog(m, 0, True))
    P.attach_match(rep, {"match": m, "timeline": t, "rank": rank})
    return rep


def run(G, client=None, store_on=False, rank_fn=lambda d: None, classes=True):
    store = accum.Store(None) if store_on else None
    ad = A.Adjuster(type("C", (), {"general": {"opgg_ref": True, "score_learn": True}})(), None, client=client, store=store)
    out = []
    for _, mid, d, m, t in G:
        rep = rep_of(m, t, rank_fn(d))
        if classes:
            gv = S.GV(rep, rep.match, None)
            rep.adj = A.build(gv, rep.avg_rank, client, store, accum.patch_of(m["info"]["gameVersion"]))
        P.assign_titles(rep)
        if store_on:
            ad.learn(rep)
        out.append((mid, rep))
    return out


def rows(res):
    r = []
    for mid, rep in res:
        pid = rep.score8.get("profile")
        adj = (rep.score8 or {}).get("adj") or {}
        for p in rep.players:
            e = None
            if adj:
                for k, v in adj.get("k", {}).items():
                    if k.split("|")[0] == (p.role or "") and k.split("|")[1] == str(p.champion_id):
                        e = v.get("e")
            r.append({"mid": mid, "pid": pid, "role": p.role or "", "champ": p.champion_id, "name": p.champion, "team": p.team,
                      "tot": p.total, "trank": p.trank, "six": dict(p.six), "k": p.kills, "d": p.deaths, "a": p.assists,
                      "afk": p.afk, "e": e, "me": p.me})
    return r


def main(argv):
    G = games()
    cache = argv[0] if argv else None
    client = None
    if cache:
        client = opgg.Client(cache, post=lambda b: (_ for _ in ()).throw(RuntimeError("offline")), clock=lambda: 1.0e12)
        client.data = json.load(open(cache, encoding="utf-8"))
        client.clock = lambda: max(e["t"] for e in client.data["e"].values()) + 60
    cls = A.classes()
    plain = rows(run(G, classes=False))
    emerald = lambda d: {"tier": "MASTER", "division": "I", "n": 10} if d.endswith("riot") else {"tier": "EMERALD", "division": "IV", "n": 10}
    scen = {"class": dict(), "full(class+local+opgg+tier)": dict(client=client, store_on=True, rank_fn=emerald)}
    report = {}
    for name, kw in scen.items():
        after = rows(run(G, **kw))
        pairs = [(a, b) for a, b in zip(plain, after) if not a["afk"]]
        sr = [(a, b) for a, b in pairs if a["pid"] == "sr"]
        lob = [(a, b) for a, b in pairs if a["pid"] in ("aram", "arena")]
        ds = [b["tot"] - a["tot"] for a, b in sr]
        print(f"\n=== {name}: games {len(G)} SR players {len(sr)} lobby {len(lob)}")
        print(" SR |d| mean %.2f p95 %.2f max %.2f  >=7.95: %d" % (st.mean(map(abs, ds)), sorted(map(abs, ds))[int(.95 * len(ds))], max(map(abs, ds)), sum(abs(x) >= 7.95 for x in ds)))
        if lob:
            dl = [b["tot"] - a["tot"] for a, b in lob]
            print(" lobby |d| mean %.2f max %.2f" % (st.mean(map(abs, dl)), max(map(abs, dl))))
        for r in ROLES:
            a = [x["tot"] for x, _ in sr if x["role"] == r]
            b = [y["tot"] for _, y in sr if y["role"] == r]
            print(f"  {r:8s} n={len(a):3d} {st.mean(a):5.1f}±{st.pstdev(a):4.1f} -> {st.mean(b):5.1f}±{st.pstdev(b):4.1f}")
        g = defaultdict(list)
        for a, b in sr:
            g[(a["role"], cls.get(a["champ"], ("", "?"))[1])].append((a["tot"], b["tot"]))
        for k in sorted(g):
            if len(g[k]) >= 5:
                print(f"  {k[0]:8s} {k[1]:9s} n={len(g[k]):3d} {st.mean(x for x, _ in g[k]):5.1f} -> {st.mean(y for _, y in g[k]):5.1f}")
        teams = defaultdict(list)
        for a, b in pairs:
            teams[(a["mid"], a["team"], a["pid"])].append((a, b))
        flips = []
        for (mid, team, pid), ps in teams.items():
            if len(ps) < 2:
                continue
            o1 = sorted(range(len(ps)), key=lambda i: -ps[i][0]["tot"])
            o2 = sorted(range(len(ps)), key=lambda i: -ps[i][1]["tot"])
            for kind, i1, i2 in (("MVP", o1[0], o2[0]), ("bottom", o1[-1], o2[-1])):
                if i1 != i2:
                    flips.append((kind, pid, ps[i1], ps[i2]))
        print(f" flips: {len(flips)}")
        for kind, pid, (a1, b1), (a2, b2) in flips:
            f = lambda x, y: f"{x['role'][:3] or pid} {x['name']}({cls.get(x['champ'], ('', '?'))[1]}) {x['k']}/{x['d']}/{x['a']} {x['tot']:.1f}->{y['tot']:.1f}"
            print(f"   {kind:6s} {a1['mid'][-5:]} OLD {f(a1, b1)} | NEW {f(a2, b2)}")
        top = sorted(pairs, key=lambda ab: -abs(ab[1]["tot"] - ab[0]["tot"]))[:20]
        print(" top 20 |d|:")
        for a, b in top:
            dd = {k: round(b["six"][k] - a["six"][k]) for k in a["six"] if a["six"][k] is not None and b["six"].get(k) is not None and abs(b["six"][k] - a["six"][k]) >= 3}
            print(f"   {a['mid'][-5:]} {a['pid']:5s} {a['role'][:3]:3s} {a['name']:12s} ({cls.get(a['champ'], ('', '?'))[1]:8s}) {a['k']}/{a['d']}/{a['a']} "
                  f"{a['tot']:.1f}->{b['tot']:.1f} e={b['e']} dims {dd}")
        report[name] = ds
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
