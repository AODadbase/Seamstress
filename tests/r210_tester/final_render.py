"""R210 final tester: images to look at, from real cached matches (owner shown as AOD, everyone else Player N).

    python -m tests.r210_tester.final_render [outdir]

Per case: card zh / en, trends default / a selection with enemies / all twelve, radar, matrix, sub-dimension pages.
Stress cases: longest team line with a long info strip, 16-character names, close-finish trend labels.
"""
from __future__ import annotations

import base64
import os
import sys
import time

from seamstress import charts, discord_bot as B, postgame as P
from tests.r210_tester import round2 as R2, round3 as R3
from tests.r210_tester.final_audit import views

# (suffix of match id, which side: 0 = first team / "L" = first losing view / "W" = first winning view / int = participant index, tag)
CASES = [("722683", "W", "sr-win"), ("722683", "L", "sr-stomp-loss"), ("529093", "L", "sr-15min-loss"), ("953191", "L", "sr-close-loss"),
         ("605009", "L", "sr-feed-loss"), ("100961", "W", "sr-close-win"), ("551684", "L", "aram-loss"), ("328879", "W", "aram-win"),
         ("631871", "LAST", "arena-last"), ("631871", "W", "arena-win")]


def rep_for(suffix, side):
    mid = next(k for k in R2.ids() if k.endswith(suffix))
    d = R2.ids()[mid]
    m, _t = R2.load(mid, d)
    parts = m["info"]["participants"]
    me = None
    for i in views(m):
        p = parts[i]
        if side == "W" and p.get("win"):
            me = i
        elif side == "L" and not p.get("win"):
            me = i
        elif side == "LAST" and p.get("placement") == max(q.get("placement", 0) for q in parts):
            me = i
        if me is not None:
            break
    rep, _m, _ = R2.rep_of(mid, d, me=me or 0)
    k = 0
    for p in rep.players:
        if p.me:
            p.name = R3.OWNER_NAME
        else:
            k += 1
            p.name = f"Player{k}"
    return rep


def main(out="/tmp/final/render"):
    os.makedirs(out, exist_ok=True)
    put = lambda n, b: b and open(os.path.join(out, n), "wb").write(b)                       # noqa: E731
    for suffix, side, tag in CASES:
        rep = rep_for(suffix, side)
        for lang in ("zh", "en"):
            t0 = time.perf_counter()
            pack = P.card_bundle(rep, lang, {"language": lang})
            dt = time.perf_counter() - t0
            put(f"{tag}-card-{lang}.png", pack["card"])
            print(tag, lang, pack["info"], f"{dt:.2f}s", "team:", P.team_text(rep, lang) if hasattr(P, "team_text") else (rep.team_comment or {}).get(lang))
            if lang == "zh":
                put(f"{tag}-matrix.png", pack["matrix"])
            if pack.get("trend"):
                L = pack["trend"]["layers"]
                opts = [o["value"] for o in pack["trend"]["options"]]
                put(f"{tag}-trends-{lang}.png", pack["trends"])
                if lang == "zh":
                    them = [o for o in opts if o.startswith("them:")]
                    us = [o for o in opts if o.startswith("us:")]
                    put(f"{tag}-trends-pick.png", charts.render_trends(None, None, lang, show=["avg:us", us[0], us[-1]] + them[:3], layers=L))
                    put(f"{tag}-trends-enemy-only.png", charts.render_trends(None, None, lang, show=them + ["avg:them"], layers=L))
                put(f"{tag}-trends-all-{lang}.png", charts.render_trends(None, None, lang, show=opts, layers=L))
        b = B.bundle(rep, {"language": "zh", "discord_channel_id": "123456789012345678"}, with_images=True)
        rows = charts.rank_rows_from_report(rep, "squad" if rep.mode == "CHERRY" else "mine", "zh")
        sq = P.squad(rep)
        last = sq[-1]
        i = next((k for k, pl in enumerate(b["players"]) if pl["name"] == last.name), 0)
        if b["players"] and b["players"][i]["png"]:
            put(f"{tag}-radar-last.png", base64.b64decode(b["players"][i]["png"]))
            put(f"{tag}-subdims-last.png", R3.stack([base64.b64decode(x) for x in b["players"][i]["pages"]]))
        del rows
    # stress: longest team line + ranked info strip + long names, zh and en
    rep = rep_for("722683", "L")
    names = ["WWWWWWWWWWWWWWWW", "一二三四五六七八九十一二三四五六", "Player Name 12", "мамин симпатяга", "الشبح الأزرق", "이름이아주긴플레이어", "ｆｕｌｌｗｉｄｔｈ", "x", "MMMMMMMMMMMMMMMM", "Hide on bush"]
    for p, nm in zip(rep.players, names):
        p.name = nm
    for zh, en, tag in (("龙和先锋，对面全收，不用排队。", "Objectives? They just strolled in.", "long"),
                        ("这把没有人是无辜的。", "Nobody here is innocent.", "short")):
        rep.team_comment = {"zh": zh, "en": en, "id": "x", "trigger": "all_bad", "by": "template"}
        for lang in ("zh", "en"):
            for layout in ("wide", "tall"):
                pack = P.card_bundle(rep, lang, {"language": lang, "discord_card_layout": layout})
                put(f"stress-{tag}-{layout}-{lang}.png", pack["card"])
                print("stress", tag, layout, lang, pack["info"])
    pack = P.card_bundle(rep, "zh", {"language": "zh"})
    L = pack["trend"]["layers"]
    put("stress-names-trends-all.png", charts.render_trends(None, None, "zh", show=[o["value"] for o in pack["trend"]["options"]], layers=L))
    put("stress-names-matrix.png", pack["matrix"])


if __name__ == "__main__":
    main(*sys.argv[1:2])
