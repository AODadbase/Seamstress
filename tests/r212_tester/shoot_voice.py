"""R212 tester: screenshot Settings > Report > Post-game voice in every shipped locale at 640x460 and 1100x720, in three
states (ready + last ok, missing user, no Chinese voice + last not_first). Local only:
    python -m tests.r212_tester.shoot_voice [outdir]"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ui"))
sys.path.insert(0, os.path.join(HERE, ".."))
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

VOICES = [{"id": "HKLM\\...\\TTS_MS_ZH-CN_HUIHUI_11.0", "name": "Microsoft Huihui Desktop - Chinese (Simplified)", "lang": "zh-CN", "engine": "sapi"},
          {"id": "HKLM\\...\\TTS_MS_EN-US_ZIRA_11.0", "name": "Microsoft Zira Desktop - English (United States)", "lang": "en-US", "engine": "sapi"}]


def status(state, lang):
    zh = lang == "zh"
    base = {"ok": True, "on": True, "deps": {"discord": True, "nacl": True, "davey": True, "opus": True}, "engine": "sapi",
            "voices": VOICES, "invite_perms": 3197952, "running": False, "user": "234567890123456789", "lang_note": "", "no_zh": False}
    if state == "ready":
        base.update(ready=True, missing=[], voice=VOICES[0] if zh else VOICES[1], lang="zh" if zh else "en",
                    last={"code": "ok", "t": 1, "text": "x", "seconds": 15.2})
    elif state == "nouser":
        base.update(ready=False, missing=["user"], voice=VOICES[0] if zh else VOICES[1], lang="zh" if zh else "en", user="", last={})
    else:
        base.update(ready=True, missing=[], voices=[VOICES[1]], voice=VOICES[1], lang="en", lang_note="no_zh", no_zh=True,
                    last={"code": "not_first", "t": 1})
    return {"ok": True, "data": base}


def main(out):
    os.makedirs(out, exist_ok=True)
    srv, port = E.serve()
    res = []
    try:
        with sync_playwright() as pw:
            b = E.launch(pw)
            env = (b, port)
            for lang in ("zh", "en", "es", "ja", "ko"):
                for state in ("ready", "nouser", "nozh"):
                    for w, h in ((640, 460), (1100, 720)):
                        if state != "ready" and w == 1100:
                            continue
                        P = TS.page(env, w=w, h=h, lang=lang, voice_status=status(state, lang),
                                    discord_bot_links={"ok": True, "data": {"invite": "", "invite_voice": "https://discord.com/oauth2/authorize?client_id=1&scope=bot&permissions=3197952"}})
                        P.S["general"].update(voice_enabled=True, discord_bot_token="x" * 30)
                        TS.open_sec(P, "report")
                        try:
                            P.p.wait_for_selector(".vc-last, .scard .status", timeout=5000)
                        except Exception:
                            pass
                        P.p.wait_for_timeout(400)
                        info = P.js("""() => { const s = [...document.querySelectorAll('#setbody .status')].find(x => x.closest('.row') && x.parentElement.querySelector('.vc-last') !== null) || document.querySelector('.vc-last');
                            const row = s ? (s.closest('.row') || s.parentElement) : null; if (row) row.scrollIntoView({block: 'start'});
                            const card = row ? row.closest('.scard, .card, section') : null;
                            const over = card ? [...card.querySelectorAll('*')].filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible').length : -1;
                            const r = card ? card.getBoundingClientRect() : {right: 0};
                            return {status: row ? row.innerText : null, over, right: r.right, vw: innerWidth}; }""")
                        P.p.wait_for_timeout(200)
                        P.p.screenshot(path=os.path.join(out, f"voice_{lang}_{state}_{w}.png"))
                        if state == "ready" and w == 640:
                            P.js("() => { const g = document.querySelector('.guide ol.gl'); if (g) g.closest('.guide').scrollIntoView({block: 'start'}); }")
                            P.p.wait_for_timeout(200)
                            P.p.screenshot(path=os.path.join(out, f"voice_{lang}_guide_{w}.png"))
                        res.append((lang, state, w, info, P.errs))
                        P.close()
            b.close()
    finally:
        srv.terminate()
    for r in res:
        print(r)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/r212_qa/img")
