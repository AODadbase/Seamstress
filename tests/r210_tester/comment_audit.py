"""Comment audit over the cached real matches (round 3: band + trigger + pool line), with situational mismatch flags.

    python -m tests.r210_tester.comment_audit [-v]

Every line is checked against the player's own numbers: praise only on good games, roasts only on poor ones,
no Rift wording outside the Rift, no fixed team size in Arena, no repeated line inside one game.
"""
from __future__ import annotations

import collections
import sys

from seamstress import commentary as C, score8 as S
from tests.r210_tester import round2 as R2

PRAISE = ("mvp", "carry_damage", "kda_clean", "frontline", "farm_lead", "roam_gank", "engage_cc", "vision_obj", "survivor", "lane_win",
          "support_enable", "lost_but_best")
ROAST = ("feed", "no_damage", "no_farm", "absent", "lane_lost", "no_vision_obj", "useless_tank", "invisible", "carried", "dragged_down",
         "afk_like", "arena_early_out", "arena_passenger")


def stat_line(p, rep) -> str:
    return (f"{rep.mode[:5]:5} {p.champion:12} {(getattr(p, 'role', '') or '-')[:3]:3} {p.kills}/{p.deaths}/{p.assists} "
            f"{S.disp_text(p.total)} #{getattr(p, 'grank', 0)} {'W' if p.win else 'L'}")


def rows():
    """(mid, rep, player, ctx, line dict, zh, en) for every commented player of every cached match."""
    for mid, d in R2.ids().items():
        rep, _m, _t = R2.rep_of(mid, d)
        by_id = {ln["id"]: ln for ln in C.load_pool()}
        ids = (rep.comments or {}).get("ids") or {}
        for p in C.eligible(rep):
            c = C.player_context(p, rep)
            yield mid, rep, p, c, by_id.get(ids.get(p.key)) or {}, rep.comments["zh"].get(p.key, ""), rep.comments["en"].get(p.key, "")


def audit() -> tuple[int, dict, collections.Counter, list]:
    flags = collections.defaultdict(list)
    trig = collections.Counter()
    out = []
    seen: dict = {}
    n = 0
    for mid, rep, p, c, ln, zh, en in rows():
        n += 1
        t = ln.get("trigger", "?")
        prof = c["profile"]
        tag = f"{mid[-6:]} {stat_line(p, rep)} [{c['band']}/{t}] {zh} | {en}"
        out.append(tag)
        trig[(prof, c["band"], t)] += 1
        if not zh or not en:
            flags["no line"].append(tag)
        if len(zh) > C.MAX_LEN["zh"] or len(en) > C.MAX_LEN["en"]:
            flags["too long"].append(tag)
        if zh in seen.setdefault(mid, set()):
            flags["duplicate line in one game"].append(tag)
        seen[mid].add(zh)
        if ln and ln["band"] != c["band"]:
            flags["line from the other band"].append(tag)
        if t in PRAISE and c["total"] < c["lobby_avg"] - C.NEAR:
            flags["praise on a below-average game"].append(tag)
        if t == "mvp" and (c["total"] < C.HI or c["kda"] < 2):
            flags["mvp praise without an mvp game"].append(tag)
        if t in ROAST and (c["total"] >= C.DECENT or c["total"] >= c["lobby_avg"] - C.NEAR):
            flags["roast on an above-average game"].append(tag)
        if t == "engage_cc" and c["cc"] < 25:
            flags["cc praise with ~no cc"].append(tag)
        if t == "feed" and (c["d"] < 7 or c["kda"] >= 1.6):
            flags["feed without feeding"].append(tag)
        if t in ("lane_win", "lane_lost") and c["role"] == "JUNGLE":
            flags["lane line on a jungler"].append(tag)
        if prof != "sr" and (t in C.SR_ONLY or C.sr_worded(zh, en)):
            flags["Rift trigger / wording outside the Rift"].append(tag)
        if prof != "arena" and t in C.ARENA_ONLY:
            flags["arena trigger outside arena"].append(tag)
        if prof == "arena" and any(w in zh or w in en.lower() for w in C.ARENA_BAN + ("四个", "一拖四", "five", "four")):
            flags["arena: fixed team size"].append(tag)
    return n, flags, trig, out


def main():
    n, flags, trig, out = audit()
    if "-v" in sys.argv:
        print("\n".join(out))
    print("lines:", n)
    for (prof, band, t), k in sorted(trig.items(), key=lambda x: (x[0][0], x[0][1], -x[1])):
        print(f"  {prof:6} {band:6} {t:18} {k}")
    for k, v in flags.items():
        print(f"\n## {k}: {len(v)}")
        for t in v[:20]:
            print("  ", t)
    print("\nflags:", sum(len(v) for v in flags.values()))


if __name__ == "__main__":
    main()
