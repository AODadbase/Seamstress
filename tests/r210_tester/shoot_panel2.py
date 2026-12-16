"""Round 2: debrief panel at 640x460 / 1100x720 / 1440x900 (folds open), plus DOM text dump for the string scan.

    python -m tests.r210_tester.shoot_panel2 [outdir]
"""
from __future__ import annotations

import json
import os
import sys

from tests.r210_tester import shoot_panel as SP
from tests.r210_tester.shoot_panel import DP, E, T
from playwright.sync_api import sync_playwright

SIZES = [(640, 460), (1100, 720), (1440, 900)]
CASES = [("full5", "zh"), ("full5", "en"), ("aram", "zh"), ("arena", "zh"), ("long_names", "zh"), ("old", "zh"), ("no_timeline", "en")]


def main(out="/tmp/r2/panel"):
    os.makedirs(out, exist_ok=True)
    srv, port = E.serve()
    texts = {}
    try:
        with sync_playwright() as pw:
            b = E.launch(pw)
            cases = [(n, lg, T.fx("debrief." + n)) for n, lg in CASES] + [(n, "zh", fx) for n, fx in SP.extra_cases()]
            for name, lang, fix in cases:
                for w, h in SIZES:
                    st = DP.stubs(debrief_chart=SP.chart_stub(fix))
                    st["debrief"] = fix
                    P = E.Page(b, port, None, w=w, h=h, lang=lang, stub=st, page="party", motion="off", manual=True)
                    P.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
                    DP.show(P)
                    P.adv(1500, 40)
                    P.p.screenshot(path=os.path.join(out, f"{name}-{w}-{lang}-top.png"))
                    for _ in range(3):
                        P.js("() => [...document.querySelectorAll('#db .db-body .rc-fold')].forEach(x => x._f && !x._f.isOpen() && x._f.set(true, false))")
                        P.adv(800, 40)
                        P.p.wait_for_timeout(300)
                    info = P.js("""() => { const db = document.querySelector('#db');
                        const hs = document.documentElement.scrollWidth > document.documentElement.clientWidth;
                        const badges = [...db.querySelectorAll('[class*=badge], [class*=num], .db-no')].slice(0, 40).map(e => e.className + '=' + e.textContent.trim());
                        return {h: db.scrollHeight, hscroll: hs, text: db.innerText, badges}; }""")
                    texts[f"{name}-{w}-{lang}"] = info["text"]
                    P.p.set_viewport_size({"width": w, "height": min(9000, int(info["h"]) + 200)})
                    P.p.wait_for_timeout(300)
                    try:
                        P.p.locator("#db").screenshot(path=os.path.join(out, f"{name}-{w}-{lang}.png"))
                    except Exception:
                        P.p.screenshot(path=os.path.join(out, f"{name}-{w}-{lang}.png"), full_page=True)
                    print(name, w, lang, "h", info["h"], "hscroll", info["hscroll"], "errs", P.errs[:2])
                    P.ctx.close()
            b.close()
    finally:
        srv.terminate()
    json.dump(texts, open(os.path.join(out, "texts.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:2])
