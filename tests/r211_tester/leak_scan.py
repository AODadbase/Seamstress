"""R211 tester: everything that goes to other players (Discord bot bundle, webhook v2 / legacy / full payloads, party
debrief message, hall-of-fame copy) for real games scored WITH a correction table: no table, coefficients, plain total,
data sources, class names. Local only:  python -m tests.r211_tester.leak_scan [opgg_cache.json]"""
from __future__ import annotations

import json
import sys

from seamstress import accum, adjust as A, config as config_mod, discord_bot, opgg, postgame as P, score8 as S
from tests.r211_tester import real_eval as R

BAD = ("op.gg", "opgg", '"adj"', '"plain"', "champ_classes", "score_accum", "calibrat", "校准", "基线", "baseline", "expect",
       "kda_ratio", "\"src\": [", "matchup", "期望", "修正")


def main(argv):
    client = None
    if argv:
        client = opgg.Client(None, post=lambda b: (_ for _ in ()).throw(RuntimeError()))
        client.data = json.load(open(argv[0], encoding="utf-8"))
        client.clock = lambda: max(e["t"] for e in client.data["e"].values()) + 60
    g = dict(config_mod.DEFAULT_GENERAL, discord_radar=False)
    hits, n = [], 0
    for _, mid, d, m, t in R.games()[-12:]:
        rep = R.rep_of(m, t, {"tier": "EMERALD", "division": "IV", "n": 10})
        rep.adj = A.build(S.GV(rep, rep.match, None), rep.avg_rank, client, None, accum.patch_of(m["info"]["gameVersion"]))
        P.assign_titles(rep)
        if not rep.score8.get("adj"):
            continue
        n += 1
        blobs = {}
        for lang in ("zh", "en"):
            gl = dict(g, language=lang)
            blobs[f"bot_{lang}"] = discord_bot.bundle(rep, gl, None, with_images=False)
            blobs[f"v2_{lang}"] = P.webhook_v2(rep, lang, gl)[0]
            blobs[f"legacy_{lang}"] = P.discord_payload(rep, lang)
            blobs[f"full_{lang}"] = P.discord_full(rep, lang)
        blobs["hof"] = P.game_detail(rep)
        for k, v in blobs.items():
            txt = json.dumps(v, ensure_ascii=False, default=str)
            for b in BAD:
                hay = txt if b[:1].isupper() else txt.lower()
                if (b if b[:1].isupper() else b.lower()) in hay:
                    i = hay.index(b if b[:1].isupper() else b.lower())
                    hits.append((mid[-5:], k, b, txt[max(0, i - 60):i + 60]))
    print("games with a table:", n, "hits:", len(hits))
    for h in hits[:20]:
        print("  ", h)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
