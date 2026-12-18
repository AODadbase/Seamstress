"""flow simplify：设置 › 组排同步 / 战报（各种模式）、向导最后一页、歌单托盘、自动保存提示的截图。
中英两种语言 × 960x640 / 1440x900。本机跑：python -m tests.flow_tester.shoot_flow [outdir]"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fx_env as F  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SIZES = ((960, 640), (1440, 900))
# sw_env 打开页面后会删掉 #wizard（别的测试不想看到它）；这里放回原来的结构再打开最后一页
WIZ = """() => { if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
  '<div class="modal wz" id="wizard"><div class="box" style="width:min(720px,92vw)"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>');
  openWizard(); wzStep = WZ_STEPS - 1; renderWizard(); }"""


def scroll_to(P, sel, block="start"):
    P.js(f"""() => {{ const e = document.querySelector({sel!r}); if (e) e.scrollIntoView({{block: {block!r}}}); }}""")
    P.p.wait_for_timeout(120)


def shots(env, out, lang, w, h, res):
    tag = f"{lang}_{w}x{h}"

    def snap(name, P):
        P.p.wait_for_timeout(450)
        f = os.path.join(out, f"{name}_{tag}.png")
        P.p.screenshot(path=f)
        res.append(f)
        assert not P.errs, (name, P.errs)

    # ---------- 组排同步 ----------
    P = F.page(env, w=w, h=h, lang=lang)
    F.TS.open_sec(P, "party")
    scroll_to(P, "#setbody .fx-relay", "center")
    snap("01_party_official", P)
    P.p.click("#setbody .fx-relay .fx-disc")
    P.p.click("#setbody .fx-step:nth-child(1) .btn")
    P.p.click("#setbody .fx-step:nth-child(2) .btn")
    scroll_to(P, "#setbody .fx-own")
    snap("02_party_own_waiting", P)
    P.close()
    P = F.page(env, w=w, h=h, lang=lang, official=False, general={"relay_mode": "custom", "party_relay": ""},
               relay_deploy={"ok": True, "data": {"started": True}},
               relay_state={"ok": True, "data": {"active": False, "error": "bad_token", "detail": ""}})
    F.TS.open_sec(P, "party")
    scroll_to(P, "#setbody .fx-relay")
    snap("03_party_no_official", P)
    P.p.click("#setbody .fx-s3 .fx-disc")
    P.p.fill("#setbody .fx-man input", "x" * 40)
    P.p.click("#setbody .fx-man .btn")
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=err]")
    scroll_to(P, "#setbody .fx-step:nth-child(3)", "center")
    snap("04_party_deploy_error", P)
    P.close()
    P = F.page(env, w=w, h=h, lang=lang)
    F.TS.open_sec(P, "party")
    P.p.click("#setbody .fx-relay .fx-disc")
    P.js("() => FLOW.openRelaySetup({token: 'y'.repeat(40)})")
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=ok]")
    scroll_to(P, "#setbody .fx-relay")
    snap("05_party_deployed", P)
    P.close()
    # ---------- 战报 › 发送方式 ----------
    P = F.page(env, w=w, h=h, lang=lang)
    F.TS.open_sec(P, "report")
    scroll_to(P, "#setbody .fx-opts")
    snap("06_report_webhook", P)
    P.p.click("#setbody .fx-opt[data-m=official]")
    snap("07_report_official_unlinked", P)
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=wait]")
    snap("08_report_official_waiting", P)
    P.p.wait_for_selector("#setbody .fx-offbox select", timeout=8000)
    P.p.wait_for_timeout(300)
    scroll_to(P, "#setbody .fx-opts")
    snap("09_report_official_linked", P)
    P.p.select_option("#setbody .fx-offbox select", "c1")
    P.p.wait_for_function("() => document.querySelector('#fx-saved').dataset.s === 'saved'", timeout=4000)
    P.p.wait_for_timeout(150)
    snap("10_autosaved", P)
    P.close()
    P = F.page(env, w=w, h=h, lang=lang, official=False)
    F.TS.open_sec(P, "report")
    scroll_to(P, "#setbody .fx-opts")
    snap("11_report_official_soon", P)
    P.close()
    P = F.page(env, w=w, h=h, lang=lang, general={"discord_mode": "bot"})
    F.TS.open_sec(P, "report")
    P.p.fill("#setbody .fx-tok input", "M" * 72)
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-botbox select")
    scroll_to(P, "#setbody .fx-botbox", "start")
    snap("12_report_bot_connected", P)
    P.close()
    P = F.page(env, w=w, h=h, lang=lang, general={"discord_mode": "bot"},
               discord_setup={"ok": True, "data": {"ok": False, "error": "bad_token"}})
    F.TS.open_sec(P, "report")
    P.p.fill("#setbody .fx-tok input", "M" * 72)
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-botbox .fx-st[data-k=err]")
    scroll_to(P, "#setbody .fx-botbox", "start")
    snap("13_report_bot_error", P)
    P.close()
    # 剪贴板：设置开着时提示在底栏
    P = F.page(env, w=w, h=h, lang=lang, clip=[{"kind": "relay", "value": "https://friends-relay.example.workers.dev"}])
    F.TS.open_sec(P, "party")
    P.js("() => FLOW.clipPeek()")
    P.p.wait_for_selector("#fx-note.on")
    snap("14_clip_note", P)
    P.close()
    # ---------- 首次向导最后一页 ----------
    P = F.page(env, w=w, h=h, lang=lang)
    P.js(WIZ)
    P.p.wait_for_selector("#wizard.on .wzx")
    snap("15_wizard_friends", P)
    P.close()
    # ---------- 歌单托盘 ----------
    P = F.page(env, w=w, h=h, lang=lang)
    P.js("() => { sessionStorage.clear(); }")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    P.js("() => PLBasket.open()")             # 托盘空状态（2.2 UI：托盘在选歌面板底部的 #plb-slot）
    snap("16_tray_empty", P)
    P.p.click("#plb-slot .plb-ea .btn:first-child")      # 去歌曲库：托盘收成一条，面板进"全部歌曲"
    P.p.wait_for_selector("#pk-lib .pk-row[data-sid=s1]")
    for sid in ("s1", "s2", "s4"):
        P.js(f"() => document.querySelector('#pk-lib .pk-row[data-sid={sid}] .pk-plb-add').click()")
    P.p.wait_for_function("() => PLBasket.count() === 3")
    snap("17_tray_peek_library", P)
    P.js("() => PICK.showView('main')")
    P.p.fill("#q", "Awaken")
    P.p.wait_for_selector("#pk-main .pk-row[data-kind=ne-song] .pk-plb-add", state="attached")
    P.js("() => { const r = document.querySelector('#pk-main .pk-row[data-kind=ne-song]'); r.classList.add('hl'); r.querySelector('.pk-plb-add').click(); }")
    P.p.wait_for_function("() => PLBasket.count() === 4")
    P.p.click("#plb-slot .plb-head")             # 展开
    snap("18_tray_open_search", P)
    P.p.click("#plb-slot .plb-go")
    P.p.wait_for_function("() => document.querySelector('#plb-slot').dataset.state === 'hidden'")
    snap("19_tray_saved", P)
    P.close()


def main(out):
    os.makedirs(out, exist_ok=True)
    srv, port = F.E.serve()
    res = []
    try:
        with sync_playwright() as pw:
            b = F.E.launch(pw)
            for lang in ("zh", "en"):
                for w, h in SIZES:
                    shots((b, port), out, lang, w, h, res)
            b.close()
    finally:
        srv.terminate()
    print(len(res), "shots")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/flow_shots")
