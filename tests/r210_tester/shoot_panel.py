"""Screenshot the in-app party debrief panel (real seamstress/ui/index.html + UI fixtures) with every fold open.

    python -m tests.r210_tester.shoot_panel [outdir]          (default /tmp/r210img)

`debrief_chart` is answered with the real renderer (charts.py) from the fixture's stored game record, like Debriefs.chart.
"""
from __future__ import annotations

import base64
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ui"))
sys.path.insert(0, os.path.join(HERE, ".."))
import sw_env as E  # noqa: E402
import test_debrief_panel as DP  # noqa: E402
import test_party_page as T  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from seamstress import charts  # noqa: E402

CASES = [("full5", 1440, "zh"), ("full5", 960, "zh"), ("full5", 1440, "en"), ("long_names", 1440, "zh"), ("long_names", 960, "en"),
         ("no_timeline", 1440, "zh"), ("old", 1440, "zh"), ("aram", 1440, "zh"), ("full2", 1440, "zh")]


def chart_stub(fix):
    d = fix["data"]
    game = d["game"]
    slots = {m["idx"]: m["slot"] for m in d.get("mates") or []}

    def answer(a):
        kind, lang = a.get("kind"), "zh" if a.get("lang") == "zh" else "en"
        png = None
        if int(game.get("sv") or 0) >= 3:
            head = charts.head_from_game(game, lang)
            if kind == "curve":
                png = charts.render_curve(game.get("curve"), lang, (game.get("s8") or {}).get("lane_end"))
            elif kind == "trends":
                png = charts.render_trends(charts.rank_rows_from_game(game, "mine", slots, lang), game.get("curve"), lang)
            elif kind == "matrix":
                png = charts.render_matrix(charts.rank_rows_from_game(game, "mine", slots, lang), head["axes"], lang)
            else:
                scope = "all" if kind == "rank_all" else "mine"
                n = sum(len(t.get("players") or []) for t in game.get("teams") or [])
                png = charts.render_rank(charts.rank_rows_from_game(game, scope, slots, lang), lang, n, scope, head)
        return {"ok": True, "data": {"png": ("data:image/png;base64," + base64.b64encode(png).decode()) if png else None}}
    return answer


def custom_fixture(game, names=None):
    """debrief.full5 with its game / six blocks swapped for another game record (real match or an old-format record)."""
    from seamstress import debrief as D
    fix = T.fx("debrief.full5")
    d = fix["data"]
    d["game"] = game
    d["six"] = D.six_block(game)
    mine = game["teams"][0]["players"]
    for i, m in enumerate(d["mates"]):
        m["idx"], m["slot"] = i, i
        m["name"] = mine[i]["name"]
        if mine[i].get("pid"):
            m["pid"] = mine[i]["pid"]
    return fix


def extra_cases():
    """(name, fixture) built at run time: a real match (when raw data is present) and a pre-2.1 (sv 2, six axes) record."""
    import json
    from seamstress import postgame as PG
    from tests.r210_tester import harness as H
    out = []
    with open(os.path.join(HERE, "..", "fixtures", "ui", "hof_game.sv2.json"), encoding="utf-8") as f:
        old = json.load(f)["data"]
    out.append(("legacy_sv2", custom_fixture(old)))
    ids = H.real_ids()
    if "NA1_5698948250" in ids:
        m, t = H.load("NA1_5698948250")
        rep = H.rated(m, t, party=(0, 1, 2, 3, 4), rank={"tier": "MASTER", "division": "", "n": 10})
        out.append(("real", custom_fixture(PG.game_detail(rep, with_thread=True))))
    return out


def main(out="/tmp/r210img"):
    os.makedirs(out, exist_ok=True)
    srv, port = E.serve()
    try:
        with sync_playwright() as pw:
            b = E.launch(pw)
            cases = [(n, w, lg, T.fx("debrief." + n)) for n, w, lg in CASES]
            for n, fix in extra_cases():
                cases += [(n, 1440, "zh", fix), (n, 960, "zh", fix)]
            for name, w, lang, fix in cases:
                st = DP.stubs(debrief_chart=chart_stub(fix))
                st["debrief"] = fix
                P = E.Page(b, port, None, w=w, h=900, lang=lang, stub=st, page="party", motion="off", manual=True)
                P.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
                DP.show(P)
                P.js("() => { document.querySelector('#db .db-all, #db [data-act=all]')?.click(); }")
                P.adv(1500, 40)
                # open every fold (three passes: inner folds are built on first open)
                for _ in range(3):
                    P.js("() => [...document.querySelectorAll('#db .db-body .rc-fold')].forEach(x => x._f && !x._f.isOpen() && x._f.set(true, false))")
                    P.adv(800, 40)
                    P.p.wait_for_timeout(400)
                P.p.wait_for_timeout(800)
                info = P.js("""() => { const db = document.querySelector('#db'); const imgs = [...db.querySelectorAll('.db-chart img')];
                    const over = [...db.querySelectorAll('*')].filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === 'visible' && e.clientWidth > 0 && e.children.length === 0).length;
                    return {h: db.scrollHeight, w: db.clientWidth, charts: imgs.map(i => [i.naturalWidth, i.naturalHeight, i.clientWidth, i.clientHeight]),
                            folds: db.querySelectorAll('.db-body .rc-fold').length, overflowing_leaf_nodes: over, sv: DEBRIEF._S.data && DEBRIEF._S.data.six && DEBRIEF._S.data.six.sv}; }""")
                # grow the viewport so the whole panel fits in one screenshot
                P.p.set_viewport_size({"width": w, "height": min(12000, int(info["h"]) + 200)})
                P.p.wait_for_timeout(300)
                path = os.path.join(out, f"panel-{name}-{w}-{lang}.png")
                try:
                    P.p.locator("#db").screenshot(path=path)
                except Exception:
                    P.p.screenshot(path=path, full_page=True)
                print(name, w, lang, info, "errs:", P.errs[:3])
                P.ctx.close()
            b.close()
    finally:
        srv.terminate()


if __name__ == "__main__":
    main(*sys.argv[1:2])
