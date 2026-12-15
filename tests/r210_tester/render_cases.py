"""Render the R210 images (rank / curve / radar) for the tester's visual cases.

    python -m tests.r210_tester.render_cases [outdir]        (default /tmp/r210img)

Uses the simulator; adds real-match cases when raw Riot data is present in $R210_REAL_DIR (see harness.py).
"""
from __future__ import annotations

import copy
import os
import sys

from seamstress import charts, postgame as P, radar
from tests import r210_sim as SIM
from tests.r210_tester import harness as H

LONG = ["WWWWWWWWWWWWWWWW", "龍龘靐齉爩鱻麤龗灪吁龖厵滟爨癵驫", "🔥😈👑🧵✨🪡🎀🔥", "Ａｂｃ　ｆｕｌｌｗｉｄｔｈ　ｎａｍｅ", "أحمد العربي الطويل"]


def sim_rep(seed=3, minutes=31.5, timeline=True, names=None, party=5, me_idx=0):
    g = SIM.simulate(seed=seed, minutes=minutes, v5=True)
    if names:
        for i, p in enumerate(q for t in g["eog"]["teams"] for q in t["players"]):
            p["riotIdGameName"] = names[i % len(names)]
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"] if timeline else None,
                         "rank": {"tier": "EMERALD", "division": "IV", "n": 9}})
    P.mark_party(rep, {"puuids": [p.key for p in rep.mine[:party]]})
    P.assign_titles(rep)
    return rep


def force_scores(rep, totals, six=None):
    """Overwrite totals / axes (extreme-score cases) and recompute the ranks the renderers read."""
    from seamstress import score8 as S
    for p, t in zip(rep.players, totals):
        p.total = float(t)
        p.six = {k: int(six(p, k, t)) if six else int(t) for k in S.DIMS}
    for i, r in enumerate(S._rank([p.total for p in rep.players])):
        rep.players[i].trank = r
    for k in S.DIMS:
        for i, r in enumerate(S._rank([p.six[k] for p in rep.players])):
            rep.players[i].ranks[k] = r
    for p in rep.players:
        p.mvp = False
    max(rep.mine, key=lambda q: q.total).mvp = True
    max(rep.others, key=lambda q: q.total).mvp = True
    return rep


def save(out, name, data):
    if not data:
        print(f"{name}: (no image)")
        return
    with open(os.path.join(out, name), "wb") as f:
        f.write(data)
    print(f"{name}: {len(data)} B")


def images(out, tag, rep, lang="zh"):
    save(out, f"{tag}-rank.png", charts.render_rank(charts.rank_rows_from_report(rep), lang, len(rep.players)))
    save(out, f"{tag}-rank-all.png", charts.render_rank(charts.rank_rows_from_report(rep, "all"), lang, len(rep.players), "all"))
    save(out, f"{tag}-curve.png", charts.render_curve(P.curve_of(rep), lang, (rep.score8 or {}).get("lane_end")))
    save(out, f"{tag}-radar.png", radar.render(rep, radar.members_for(rep), lang))


def main(out="/tmp/r210img"):
    os.makedirs(out, exist_ok=True)
    images(out, "normal", sim_rep())
    images(out, "normal-en", sim_rep(), "en")
    images(out, "longnames", sim_rep(names=LONG))
    solo = sim_rep(party=1)
    images(out, "solo", solo)
    save(out, "solo-radar-single.png", radar.render(solo, [next(p for p in solo.mine if p.me)], "zh", out_scale=3))
    images(out, "notimeline", sim_rep(timeline=False))
    images(out, "min52", sim_rep(seed=5, minutes=52.0))
    images(out, "min15", sim_rep(seed=5, minutes=15.0))
    images(out, "min6", sim_rep(seed=5, minutes=6.2))
    images(out, "all50", force_scores(sim_rep(), [50, 50.4, 49.6, 50, 51, 50, 49, 50, 50, 50]))
    images(out, "x5v95", force_scores(sim_rep(), [95, 5, 95, 5, 50, 100, 0, 95, 5, 50]))
    images(out, "ties", force_scores(sim_rep(), [70, 70, 70, 40, 40, 70, 40, 40, 55, 55]))
    # hand-made curves: flat, crossing, extreme
    for name, c in (("flat", {"t": list(range(5, 31)), "mine": [50 + (i % 3) * 0.3 for i in range(26)], "enemy": [50 - (i % 2) * 0.4 for i in range(26)]}),
                    ("extreme", {"t": list(range(5, 31)), "mine": [5 + i * 3.6 for i in range(26)], "enemy": [95 - i * 3.6 for i in range(26)]}),
                    ("same-end", {"t": list(range(5, 31)), "mine": [40 + i * 0.5 for i in range(26)], "enemy": [60 - i * 0.3 for i in range(26)]}),
                    ("two-pts", {"t": [5, 6], "mine": [30, 32], "enemy": [31, 29]}),
                    ("top-edge", {"t": list(range(5, 31)), "mine": [99.5] * 26, "enemy": [98] * 26})):
        save(out, f"curve-{name}.png", charts.render_curve(c, "zh", 800))
    for mid in H.real_ids():
        m, t = H.load(mid)
        if m["info"]["gameMode"] != "CLASSIC" or not t:
            continue
        rep = H.rated(m, t, me=0, rank={"tier": "MASTER", "division": "", "n": 10}, party=(0, 1, 2))
        images(out, f"real-{mid[-4:]}", rep)


if __name__ == "__main__":
    main(*sys.argv[1:2])
