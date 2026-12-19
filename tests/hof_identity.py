"""The fixed set of cards whose bytes must not change while the diamond switch is off (tests/test_report_diamond.py).
Kept apart from the test so the same code can be run against a checkout of main to produce the reference digests:
    python tests/hof_identity.py            (prints the digest table; run it in a main checkout on the pinned environment)
It must not import seamstress.report_diamond (main does not have it)."""
from __future__ import annotations

import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import ws3_games as G  # noqa: E402
from seamstress import bets, charts, fame_catalog as F, postgame as P, report_skin as RS, title_visual as V  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

DIMS = {"dims": True, "me_mark": False}                    # the Discord landscape full card
FIVE = ("hf_red_thread", "hf_lighthouse", "hf_couture", "hf_twin_souls", "hf_dragon_robe")
TIER_OF = {t: V.TITLES[t].tier for t in V.TITLES}
OTHER = {x: next(t for t in F.IDS if TIER_OF[t] == x and t not in FIVE) for x in V.TIERS}


def rift(seed: int, win: bool):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def mode(seed: int, m: str):
    rep = G.game(seed, m)
    P.assign_titles(rep)
    for i, p in enumerate(rep.players):
        p.puuid = p.puuid or f"pu-{i}"
    return rep


def rows_of(rep, fames, lang: str = "zh", names=None):
    scope = "all" if rep.mode == "CHERRY" else "mine"
    fame = {bets.default_pid_of(p): t for p, t in zip(P.squad(rep), fames) if t} if fames else None
    rows = charts.rank_rows_from_report(rep, scope, lang, fame=fame)
    if names:
        rows = [dict(r, name=n) if n else r for r, n in zip(rows, names)]
    return rows


def render(rep, fames, lang: str = "zh", motion: str = "", comments: bool = True, layout: str = "wide", names=None, kw=None,
           skin=None):
    rows = rows_of(rep, fames, lang, names)
    info: dict = {}
    curve = None if rep.mode in ("ARAM", "CHERRY") else P.curve_of(rep)
    png = charts.render_card(rows, charts.head_from_report(rep, lang), lang, curve, layout, info, comments=comments, motion=motion,
                             skin=(RS.skin_for(rows) or False) if skin is None else skin, **(DIMS if kw is None else kw))
    return png, info, rows


def cases() -> list:
    """(key, callable → (png, gif | None))."""
    out = []
    firsts = [None, OTHER["T3"], OTHER["T2"], OTHER["T1"], OTHER["T0"]] + list(FIVE)
    for i, tid in enumerate(firsts):
        mates = [tid, FIVE[(i + 2) % 5] if i % 2 else None, OTHER["T3"], FIVE[(i + 3) % 5] if i % 3 == 0 else None, FIVE[i % 5]]
        for win in (True, False):
            for cm in (True, False):
                if not win and not cm and i % 2:
                    continue
                gif = "gif" if (tid in FIVE and win and cm) or (tid is None and win and cm) else ""
                lang = "en" if (i + win) % 3 == 0 else "zh"
                out.append((f"rift|{tid}|{'win' if win else 'lose'}|{'cm' if cm else 'base'}|{lang}|{gif}",
                            (lambda m=mates, w=win, c=cm, g=gif, lg=lang: render(rift(3 if w else 5, w), m, lg, g, c))))
    for tid in ("hf_couture", "hf_red_thread"):
        f = [tid, "hf_twin_souls", None, "hf_lighthouse", None]
        out.append((f"tall|{tid}", lambda f=f: render(rift(3, True), f, layout="tall")))
        out.append((f"local|{tid}", lambda f=f: render(rift(3, True), f, kw={"dims": False, "me_mark": True, "mark": False})))
        out.append((f"arena|{tid}", lambda f=f: render(mode(3, "CHERRY"), f[:2], motion="gif")))
        out.append((f"aram|{tid}", lambda f=f: render(mode(7, "ARAM"), f)))
    return out


def digests() -> dict:
    out = {}
    for key, fn in cases():
        png, info, _rows = fn()
        mov = info.get("motion")
        out[key] = hashlib.sha256(png or b"").hexdigest()[:20] + ("+" + hashlib.sha256(mov).hexdigest()[:20] if mov else "")
    return out


def environment() -> tuple:
    import PIL
    from PIL import features
    return (sys.platform, PIL.__version__, features.version("freetype2"), features.version("zlib"))


if __name__ == "__main__":
    print("MAIN_ENV =", environment())
    print("MAIN_SHA = {")
    for k, v in digests().items():
        print(f'    "{k}": "{v}",')
    print("}")
