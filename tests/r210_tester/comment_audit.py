"""Round-2 comment audit over the cached real matches: which pool each line came from, and situational mismatches.

    python -m tests.r210_tester.comment_audit
"""
from __future__ import annotations

import collections

from seamstress import commentary as C, score8 as S
from tests.r210_tester import round2 as R2


def main():
    pools = collections.Counter()
    flags = collections.defaultdict(list)
    n = 0
    for mid, d in R2.ids().items():
        rep, _m, _t = R2.rep_of(mid, d)
        for lang in ("zh", "en"):
            g = C.game_context(rep, lang)
            seen = set()
            for p in C.eligible(rep):
                c = C.player_context(p, rep)
                i = C.TemplateProvider().pick(g, c)
                pool = C.T[i][0]
                s = C.render(i, c, lang)
                assert s == (rep.comments[lang].get(p.key) or ""), (mid, s, rep.comments[lang].get(p.key))
                tag = f"{mid[-6:]} {rep.mode[:4]} {p.champion} {getattr(p, 'role', '')[:3]} {p.kills}/{p.deaths}/{p.assists} {S.disp_text(p.total)} " \
                      f"{'MVP ' if p.mvp else ''}{'BOTTOM ' if c['bottom'] else ''}{'W' if p.win else 'L'} [{pool}] {s}"
                if len(s) > C.MAX_LEN[lang]:
                    flags["too_long"].append(tag)
                if s in seen:
                    flags["dup"].append(tag)
                seen.add(s)
                if lang != "zh":
                    continue
                n += 1
                pools[(g["profile"], pool)] += 1
                if pool.startswith("mvp_") and c["total"] < 50:
                    flags["mvp praise, below-average score"].append(tag)
                if (pool.startswith("bottom_") or pool.startswith("worst_")) and c["bottom"] and c["total"] >= 55:
                    flags["bottom roast, above-average score"].append(tag)
                if pool == "any" and (c["total"] >= 58 or c["total"] <= 45 or c["mvp"] or c["bottom"]):
                    flags["generic 'any' line on a notable player"].append(tag)
                if pool == "worst_cc" and c["cc"] < 5:
                    flags["worst_cc on a champion with ~no CC"].append(tag)
                if pool == "worst_tank" and (c["role"] in ("BOTTOM", "MIDDLE") or g["profile"] != "sr"):
                    flags["worst_tank on a backline / non-SR player"].append(tag)
                if g["profile"] != "sr" and any(w in s for w in ("打野", "野区", "龙", "先锋", "三条路", "对线", "上路", "补刀", "分均", "眼")):
                    flags["SR-only wording outside SR"].append(tag)
                if g["profile"] == "arena" and (pool.startswith("mvp_") or pool.startswith("bottom_") or any(w in s for w in ("俩", "四个", "一拖四", "水晶"))):
                    flags["arena: 5v5 / duo wording"].append(tag)
                if pool == "aram_deaths" and c["total"] >= 50:
                    flags["aram_deaths on an above-average player"].append(tag)
    print("zh lines:", n)
    for (prof, pool), k in sorted(pools.items(), key=lambda x: (x[0][0], -x[1])):
        print(f"  {prof:6} {pool:18} {k}")
    for k, v in flags.items():
        print(f"\n## {k}: {len(v)}")
        for t in v[:14]:
            print("  ", t)


if __name__ == "__main__":
    main()
