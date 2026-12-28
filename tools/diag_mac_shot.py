"""diag（临时，不合并）：round9 PR-4 的 Mac 检查（PM 裁定 6）——macOS + Playwright WebKit 渲染丝绸配乐屏 1440×900，navy / ink 各一张。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests", "ui"))
os.chdir(ROOT)
import sw_env as E  # noqa: E402
E.launch = lambda pw, gc=False: pw.webkit.launch()
import test_stage_skeleton as TS  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

TS.GROUPS[:] = [("client", ["lobby", "matchmaking", "champ_select"]), ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
                ("fight", ["pentakill", "last_alive", "ally_wipe", "enemy_wipe"]), ("result", ["victory", "defeat"])]
S = {"lobby": ["夜航灯", "Glass Harbor", "Paper Lanterns"], "matchmaking": ["Queue Pop", "Ready Check"], "champ_select": ["Draft Ink", "Loading Seam", "Warp"],
     "rift": [], "first_blood": ["First Thread"], "dragon": ["Ember Run", "Kiln"], "voidgrubs": ["Grub Hop"], "baron": ["Purple Hand", "Nashor"],
     "elder_dragon": ["Elder Flame"], "pentakill": ["Five Needles"], "last_alive": ["Lone Spool"], "ally_wipe": [], "enemy_wipe": ["Clean Sweep", "Ace"],
     "victory": ["Warp & Weft"], "defeat": []}
TS.SONGS.clear(); TS.SONGS.update(S)
TS.OFF.clear(); TS.OFF.add("ally_wipe")
for k in S:
    TS.PHASE.setdefault(k, "InProgress")
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
srv, port = E.serve()
with sync_playwright() as pw:
    b = E.launch(pw)
    print("webkit", b.version)
    for th in ("navy", "ink"):
        P = TS.Stage((b, port), look="silk", w=1440, h=900, motion="full", lang="zh", playing="lobby")
        if th != "navy":
            P.js("(t) => { document.documentElement.dataset.theme = t; STAGE.commit(); }", th)
        P.js("() => { document.activeElement && document.activeElement.blur(); const s = MUSIC._S; s.pos = 74; s.dur = 200; s.at = performance.now(); STAGE.commit(); }")
        P.P.p.wait_for_timeout(1200)
        info = P.js("""() => { const R = e => e && e.getBoundingClientRect().toJSON(), lkr = document.querySelector('#lkr');
            return {ua: navigator.userAgent, lkr: [lkr.scrollWidth, lkr.clientWidth, lkr.scrollHeight, lkr.clientHeight], name: R(document.querySelector('#st-name')),
                    footer: R(document.querySelector('footer')), low: Math.max(...[...document.querySelectorAll('.lg-card')].map(c => c.getBoundingClientRect().bottom)),
                    font: getComputedStyle(document.querySelector('#st-name')).fontFamily, clip: CSS.supports('overflow-x', 'clip'), mask: CSS.supports('-webkit-mask', 'none')}; }""")
        print(th, info, "errs", P.P.errs)
        P.P.p.screenshot(path=os.path.join(out, f"mac-webkit-1440-{th}.png"))
        P.P.close()
    b.close()
srv.terminate()
