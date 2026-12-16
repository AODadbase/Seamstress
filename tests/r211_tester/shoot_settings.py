"""R211 tester: screenshot Settings > Report > the R211 card (two toggles + clear button) in every shipped locale at
640x460 and 1100x720, plus the confirm dialog. Local only:  python -m tests.r211_tester.shoot_settings [outdir]"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ui"))
sys.path.insert(0, os.path.join(HERE, ".."))
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402


def main(out):
    os.makedirs(out, exist_ok=True)
    srv, port = E.serve()
    res = []
    try:
        with sync_playwright() as pw:
            b = E.launch(pw)
            env = (b, port)
            for lang in ("zh", "en", "es", "ja", "ko"):
                for w, h in ((640, 460), (1100, 720)):
                    P = TS.page(env, w=w, h=h, lang=lang, score_data_clear={"ok": True, "data": {"ok": True}})
                    TS.open_sec(P, "report")
                    P.p.wait_for_selector("#score-data-clear")
                    info = P.js("""() => { const b = document.querySelector('#score-data-clear'); const card = b.closest('.card') || b.parentElement.parentElement;
                        card.scrollIntoView({block: 'center'}); const r = card.getBoundingClientRect(), br = b.getBoundingClientRect();
                        const over = [...card.querySelectorAll('*')].filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible').length;
                        return {text: card.innerText, w: r.width, right: r.right, vw: innerWidth, btn: [br.left, br.right, br.width], over}; }""")
                    P.p.wait_for_timeout(250)
                    f = os.path.join(out, f"settings_{lang}_{w}x{h}.png")
                    P.p.screenshot(path=f)
                    res.append((lang, w, h, info))
                    if w == 640:
                        P.p.click("#score-data-clear")
                        a = TS.ask(P)
                        P.p.screenshot(path=os.path.join(out, f"confirm_{lang}.png"))
                        P.p.click(".modal.ask .ft .btn:last-child")
                        P.p.wait_for_function("() => document.querySelector('#toast').innerText.length > 0")
                        res.append((lang, "confirm", a["title"], a["go"], a["goCls"], TS.toast_text(P), [c[0] for c in P.calls if c[0] == "score_data_clear"]))
                    P.close()
            b.close()
    finally:
        srv.terminate()
    for r in res:
        print(r)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/r211_qa/img")
