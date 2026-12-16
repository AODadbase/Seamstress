"""R211 tester: run real games through PostGame.handle into a temp folder (fake OP.GG transport that records requests),
then scan every file written for identifying data. Local only:  python -m tests.r211_tester.store_audit"""
from __future__ import annotations

import glob
import json
import os
import tempfile

from seamstress import config as config_mod, opgg, postgame as P
from tests.r210_tester import harness as H
from tests.r211_tester import real_eval as R


class Cfg:
    def __init__(self, **kw):
        self.general = dict(config_mod.DEFAULT_GENERAL)
        self.general.update(kw)


def main():
    bodies = []
    fx = None
    cache = "/tmp/r211_qa/opgg_cache.json"

    def post(body):
        bodies.append(json.dumps(body, ensure_ascii=False))
        raise OSError("offline")

    opgg.http_post = post
    tmp = tempfile.mkdtemp()
    pg = P.PostGame(Cfg(discord_report=False), os.path.join(tmp, "hall_of_fame.json"))
    pg.adjuster.client().post = post
    secrets = set()
    n = 0
    for d in R.DIRS:
        for f in sorted(glob.glob(os.path.join(d, "m_*.json")))[:25]:
            mid = os.path.basename(f)[2:-5]
            H.REAL_DIR = d
            m, t = H.load(mid, anon=False)                    # real names / puuids on purpose: they must not reach the store
            for p in m["info"]["participants"]:
                for k in ("puuid", "riotIdGameName", "summonerName", "summonerId"):
                    if p.get(k) and len(str(p[k])) >= 4:
                        secrets.add(str(p[k]))
            secrets.add(mid); secrets.add(str(m["info"]["gameId"]))
            eog = H.v5_to_eog(m, 0, True)
            pg.handle(eog, None, {"match": m, "timeline": t, "rank": {"tier": "GOLD", "division": "II", "n": 10}})
            n += 1
    pg.adjuster.client().save()
    print("games", n, "requests attempted", len(bodies))
    for name in ("score_accum.json", "opgg_cache.json"):
        p = os.path.join(tmp, name)
        if not os.path.exists(p):
            print(name, "missing"); continue
        txt = open(p, encoding="utf-8").read()
        hits = [s for s in secrets if s in txt]
        print(f"{name}: {len(txt)} bytes, identifying hits: {len(hits)} {hits[:3]}")
        if name == "score_accum.json":
            d = json.loads(txt)
            print("  keys sample", list(d["cells"])[:3], "top-level", list(d))
    allreq = "\n".join(bodies)
    print("request identifying hits:", [s for s in secrets if s in allreq][:3])
    keys = set()
    for b in bodies:
        keys |= set(json.loads(b)["params"]["arguments"])
    print("request argument keys:", sorted(keys))
    print("files:", sorted(os.listdir(tmp)))


if __name__ == "__main__":
    main()
