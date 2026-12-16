"""R210 final tester: selection audit on the cached real matches, from every team's point of view.

    python -m tests.r210_tester.final_audit [-v] [matchId ...]

Per player of "our" team: stat line -> band -> comment trigger + line -> roast title (trigger) -> team line.
Prints rates and automatic flags (duplicates, roast title on a decent game, team line on a close loss,
title trigger == comment trigger, headcount words in non-5 games). Raw data never enters the repo.
"""
from __future__ import annotations

import collections
import sys

from seamstress import commentary as C, postgame as P, roast as R, score8 as S
from tests.r210_tester import round2 as R2


def views(m):
    """One 'me' index per team / arena subteam."""
    seen, out = set(), []
    for i, p in enumerate(m["info"]["participants"]):
        k = p.get("playerSubteamId") or p["teamId"]
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out


def main():
    verbose = "-v" in sys.argv
    want = [a for a in sys.argv[1:] if not a.startswith("-")]
    by_id = {ln["id"]: ln for ln in C.load_pool()}
    tl = {ln["id"]: ln for ln in R.load_titles()}
    flags = collections.defaultdict(list)
    cnt = collections.Counter()
    for mid, d in R2.ids().items():
        if want and mid not in want:
            continue
        m, _t = R2.load(mid, d)
        for me in views(m):
            try:
                rep, _m, _ = R2.rep_of(mid, d, me=me)
            except Exception as e:      # a crash is a finding
                flags["crash"].append(f"{mid} me={me} {e!r}")
                continue
            prof = C._profile(rep)
            sq = P.squad(rep)
            tc = rep.team_comment or {}
            tctx = R.team_context(rep)
            lost = tctx.get("lost")
            cnt[(prof, "views")] += 1
            cnt[(prof, "lost")] += bool(lost)
            cnt[(prof, "team_line")] += bool(tc)
            us = [S.disp(p.total) for p in sq if not getattr(p, "afk", False)]
            them = [S.disp(p.total) for p in rep.players if not p.mine and not getattr(p, "afk", False)]
            head = (f"== {mid[-6:]} {prof} {'L' if lost else 'W'} {rep.length // 60}m kills {tctx['kills']}:{tctx['kills_them']} "
                    f"avg {sum(us) / max(1, len(us)):.1f} vs {sum(them) / max(1, len(them)):.1f} "
                    f"team[{tc.get('trigger', '-')}] {tc.get('zh', '')} | {tc.get('en', '')}  facts={sorted(tctx.get('facts') or [])} trig={tctx.get('triggers')}")
            rows, zs, ts = [], set(), set()
            ids = (rep.comments or {}).get("ids") or {}
            for p in sq:
                c = C.player_context(p, rep)
                ln = by_id.get(ids.get(p.key)) or {}
                zh = (rep.comments or {}).get("zh", {}).get(p.key, "")
                en = (rep.comments or {}).get("en", {}).get(p.key, "")
                bt = getattr(p, "btitle", "") or ""
                rt = tl.get(bt)
                tt = P.btitle_text(p, "zh")
                row = (f"   {p.champion:12} {(getattr(p, 'role', '') or '-')[:3]:3} {p.kills}/{p.deaths}/{p.assists} dmg{round(c['share'] * 100)}% kp{round(c['kp'] * 100)}% "
                       f"{S.disp_text(p.total)} #{getattr(p, 'grank', 0)}  [{c['band']}/{ln.get('trigger', '?')}] {zh} | {en}  "
                       f"-> title {'ROAST[' + rt['trigger'] + '] ' if rt else ''}{tt} / {P.btitle_text(p, 'en')}")
                rows.append(row)
                cnt[(prof, "players")] += 1
                cnt[(prof, "roast_title")] += bool(rt)
                if getattr(p, "afk", False):
                    continue
                if zh and zh in zs:
                    flags["duplicate comment in a game"].append(row)
                zs.add(zh)
                if tt and tt in ts:
                    flags["duplicate title in a game"].append(row)
                ts.add(tt)
                if rt and S.disp(p.total) >= 9.0:
                    flags["roast title at >= 9.0"].append(row)
                if rt and c["total"] >= c["lobby_avg"]:
                    flags["roast title above lobby average"].append(row)
                if rt and ln and rt["trigger"] == ln.get("trigger"):
                    flags["title trigger == comment trigger"].append(row)
                    cnt["same_angle"] += 1
                if rt:
                    cnt["roast_total"] += 1
                if not zh and C.eligible(rep) and p in C.eligible(rep):
                    flags["eligible player without a comment"].append(row)
                n = len(sq)
                txt = zh + en + tt + P.btitle_text(p, "en")
                if n != 5 and any(w in txt.lower() for w in ("四个", "四打", "五个", "第六", "一带四", "一拖四", "four", "five", "sixth", "six")):
                    flags["headcount word in a non-5 team"].append(row)
                if c["band"] == "top" and ln.get("trigger") in ("mediocre",) and S.disp(p.total) >= 10.5:
                    flags["mediocre on >= 10.5"].append(row)
            if tc:
                gap = sum(them) / max(1, len(them)) - sum(us) / max(1, len(us))
                if not lost:
                    flags["team line on a win"].append(head)
                if gap < 2.0:
                    flags["team line with display gap < 2.0"].append(head)
                if max(us) >= 10.0:
                    flags["team line while someone is >= 10.0"].append(head)
            if verbose:
                print(head)
                print("\n".join(rows))
    print()
    for k, v in sorted(cnt.items(), key=str):
        print(k, v)
    for k, v in flags.items():
        print(f"\n## {k}: {len(v)}")
        for t in v[:25]:
            print(t)


if __name__ == "__main__":
    main()
