"""2.2 flow 第三轮修复（REVIEW-2 / QA-2）的界面：真实 index.html + tests/flow_tester/fx_env.py 的接口桩。

R2-S1 赛后战报没发出去 → toast + 顶栏战报芯片；限流文案和中转的限额一致。R2-S2 / QA-2 G4 矮窗口里托盘展开不挤掉列表、不越出面板，
展开 / 收起的过渡（lite 无位移）。QA-2 F4 "新建歌单" = 打开托盘、＋ 看得见。QA-2 F2 起名等歌曲库。R2-S3 组排页"没看到队友？"、
官方中转上线的一次性提示。R2-S4 待办从后端读（见 test_flow_fix2_ui 的两条）。QA-2 N1 终止性错误立刻停。QA-2 N4 地址草稿关窗口时存。
QA-2 G5 英文底栏提示不截断。REVIEW-2：不是这个服务器？/ 空 Token / "还没组排"。"""
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env


def calls(P, name):
    return [a for n, a in P.calls if n == name]


def patches(P):
    return {a["path"]: a["value"] for a in calls(P, "settings_patch")}


def wait_patch(P, path, value=None, tries=50):
    def got():
        g = [a for a in calls(P, "settings_patch") if a["path"] == path]
        return g if g and (value is None or g[-1]["value"] == value) else []
    return wait_until(P.p, got, timeout=tries * 100, step=100)


def txt(P, sel):
    return P.js(f"() => document.querySelector({sel!r}).innerText")


def page(env, dpr=1, motion="full", **kw):
    """F.page，但可以给 DPR / 动效档位（QA-2 的 1280x720@1.25）。"""
    orig = TS.page

    def tp(env, w=1440, h=900, lang="zh", **stub):
        b, port = env
        st = {"library": {"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}}}
        st.update(stub)
        P = E.Page(b, port, None, w=w, h=h, lang=lang, motion=motion, stub=st, dpr=dpr)
        P.dialogs = []
        P.p.on("dialog", lambda d: (P.dialogs.append(d.message), d.dismiss()))
        return P
    TS.page = tp
    try:
        return F.page(env, **kw)
    finally:
        TS.page = orig


# ---------------- R2-S1：赛后战报没发出去 ----------------
def test_rate_limited_report_is_shown_on_chip_and_toast(env):
    fail = {"seq": 1, "error": "rate_limited", "scope": "channel", "t": time.time()}
    P = F.page(env, general={"discord_hooks": [{"name": "A", "url": "https://discord.com/api/webhooks/1/x"}]},
               state={"ok": True, "data": {"seq": 0, "logs": [], "report_fail": fail}})
    P.p.wait_for_selector("#c-dc.fail", timeout=4000)
    assert "这局战报没发出去：发得太快" in txt(P, "#toast")
    assert "上局没发出去" in txt(P, "#c-dc") and "40" in P.js("() => document.querySelector('#c-dc').dataset.fail")
    n = P.js("() => document.querySelector('#toast').className")
    P.p.wait_for_timeout(600)                                            # 同一个 seq 只弹一次
    assert P.js("() => document.querySelectorAll('#c-dc .fx-fail').length") == 1
    del n
    P.close()


def test_rate_limit_copy_matches_the_relay_limits(env):
    P = F.page(env)
    for lang in ("zh", "en", "es", "ja", "ko"):
        s = P.js(f"() => I18N['{lang}'].dc_err_rate_limited")
        assert "40" in s and "10" in s and "6" not in s.replace("16", ""), (lang, s)
    src = open(os.path.join(HERE, "..", "..", "relay", "src", "index.js"), encoding="utf-8").read()
    assert "const RL_KEY = {limit: 10, ms: 60 * 1000};" in src and "const RL_CHANNEL = {limit: 40, ms: 60 * 60 * 1000};" in src
    P.close()


# ---------------- R2-S2 / QA-2 G4：矮窗口里的托盘 ----------------
@pytest.mark.parametrize("w,h,dpr,lang", [(960, 640, 1, "zh"), (960, 640, 1, "en"), (1280, 720, 1.25, "zh"), (1440, 900, 1, "zh")])
def test_open_tray_keeps_three_rows_and_stays_in_the_panel(env, w, h, dpr, lang):
    P = page(env, w=w, h=h, dpr=dpr, lang=lang)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    P.js("() => PICK.showView('lib')")
    P.p.wait_for_selector("#pk-lib .pk-row")
    P.js(f"() => {{ for (const s of Object.values({F.SONGS!r})) PLBasket.add(s); }}".replace("'", '"'))
    P.p.click("#plb-slot .plb-head")
    P.p.wait_for_timeout(450)
    g = P.js("""() => {
      const r = s => document.querySelector(s).getBoundingClientRect();
      const row = r('#pk-lib .pk-row'), body = r('#pick .pk-body'), slot = r('#plb-slot'), dr = r('#drawer');
      const pad = parseFloat(getComputedStyle(document.querySelector('#pick')).paddingBottom);
      return {row: row.height, body: body.height, slotBottom: slot.bottom, inner: dr.bottom - pad, state: document.querySelector('#plb-slot').dataset.state,
              listH: document.querySelector('#plb-slot .plb-list').getBoundingClientRect().height};
    }""")
    assert g["state"] == "open"
    assert g["body"] >= 3 * g["row"] - 1, g                               # 列表至少留 3 行
    assert g["slotBottom"] <= g["inner"] + 1, g                          # 托盘不越出面板（不压到底部导航）
    assert g["listH"] > 0, g                                              # 托盘里的歌也还看得到
    P.close()


def test_tray_expand_animates_like_settings_and_lite_has_no_shift(env):
    for motion, shift in (("full", True), ("lite", False)):
        P = page(env, motion=motion)
        P.js("() => sessionStorage.clear()")
        P.js("() => openDrawer('dragon')")
        P.p.wait_for_selector("#drawer.open")
        P.js("() => PLBasket.add({id: 's1', name: 'x', dur: 60})")
        P.p.click("#plb-slot .plb-head")
        kf = P.js("""() => document.querySelector('#plb-slot .plb-body').getAnimations().map(a => a.effect.getKeyframes().map(k => k.transform || 'none'))""")
        assert kf, motion
        has_shift = any(t != "none" for k in kf for t in k)
        assert has_shift == shift, (motion, kf)
        P.close()


# ---------------- QA-2 F4：新建歌单 = 打开托盘；＋ 看得见 ----------------
def test_new_playlist_opens_the_tray_not_an_empty_playlist(env):
    P = F.page(env)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    P.p.click("#pk-main .pk-new")
    P.p.wait_for_selector("#plb-slot[data-state=open]")
    assert calls(P, "pl_create") == []                                   # 不先落一个空歌单
    assert P.js("() => PICK._P.view") == "main"                          # 不进编辑器
    assert P.js("() => !document.querySelector('#plb-slot .plb-empty').hidden")
    assert P.js("() => document.querySelector('#plb-slot .plb-name, #plb-slot .plb-nm .field').value") == "小龙歌单"
    # 空状态的"去歌曲库"可用；托盘露着时每行的 ＋ 常显
    P.p.click("#plb-slot .plb-ea .btn")
    P.p.wait_for_selector("#pk-lib .pk-row .pk-plb-add")
    P.p.mouse.move(2, 2)
    op = P.js("() => getComputedStyle(document.querySelector('#pk-lib .pk-row .pk-plb-add')).opacity")
    assert float(op) == 1.0
    P.close()


def test_plus_is_faintly_visible_without_the_tray(env):
    P = F.page(env)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    P.js("() => PICK.showView('lib')")
    P.p.wait_for_selector("#pk-lib .pk-row .pk-plb-add")
    P.p.mouse.move(2, 2)
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "hidden"
    assert float(P.js("() => getComputedStyle(document.querySelector('#pk-lib .pk-row .pk-plb-add')).opacity")) > 0.3
    P.close()


def test_selection_bar_still_creates_a_playlist(env):
    P = F.page(env)
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    P.js("() => PICK.showView('lib')")
    P.p.wait_for_selector("#pk-lib .pk-row input[type=checkbox]")
    P.p.click("#pk-lib .pk-row input[type=checkbox]")
    P.p.click("#selbar .btn.fill")
    wait_until(P.p, lambda: calls(P, "pl_create"))
    assert calls(P, "pl_create") and calls(P, "pl_create")[-1]["songs"]   # 勾选框那一套保留（和 UI 线程商量前不删）
    P.close()


# ---------------- QA-2 F2：起名等歌曲库读完 ----------------
def test_local_name_waits_for_the_library(env):
    lib = {"songs": dict(F.SONGS), "playlists": {"p1": {"id": "p1", "name": "小龙歌单", "kind": "custom", "songs": []},
                                                 "p2": {"id": "p2", "name": "小龙歌单 2", "kind": "custom", "songs": []}}, "scenes": {}}
    P = F.page(env, pl_suggest_name={"ok": False, "error": "boom"}, library={"ok": True, "data": lib})
    P.js("() => { sessionStorage.clear(); LIB = {songs: {}, playlists: {}, scenes: {}}; }")   # 刚启动：歌曲库还没回来
    P.js("() => PLBasket.setScene('dragon')")
    P.p.wait_for_function("() => PLBasket._state.name === '小龙歌单 3'", timeout=4000)
    P.close()


# ---------------- R2-S3：组排页的"没看到队友？"、官方中转上线提示 ----------------
def test_party_page_shows_the_split_hint(env):
    party = {"enabled": True, "connected": True, "role": "solo", "peers": [], "relay_split": True}
    st = {"seq": 0, "logs": [], "party": party}
    P = F.page(env, general={"relay_mode": "custom", "party_relay": "https://mine.example.workers.dev", "relay_off_asked": F.OFFICIAL},
               state=lambda a: {"ok": True, "data": st})
    P.js("() => { window.__copied = []; navigator.clipboard.writeText = s => { __copied.push(s); return Promise.resolve(); }; }")
    P.js("async () => { SET = await api('settings_get'); NAV.go && NAV.go('party'); }")
    P.p.wait_for_selector("#pt .fx-psplit", timeout=5000)
    t = txt(P, "#pt .fx-psplit")
    assert "没看到队友？可能他们没装 Seamstress，或用的是另一个中转" in t
    P.p.click("#pt .fx-psplit .btn.fill")
    P.p.wait_for_timeout(150)
    assert "mine.example.workers.dev" in P.js("() => __copied")[-1]
    P.p.click("#pt .fx-psplit .btn.ghost")                               # 改回官方
    assert wait_patch(P, "general.relay_mode", "official")
    party["relay_split"] = False
    P.p.wait_for_selector("#pt .fx-psplit", state="detached")
    P.close()


def test_official_live_prompt_once_for_custom_users(env):
    P = F.page(env, general={"relay_mode": "custom", "party_relay": "https://mine.example.workers.dev"})
    P.js("async () => { SET = await api('settings_get'); }")          # 启动时读到的设置（桩在页面打开后才改）
    P.p.wait_for_selector("#toast .toast-act", timeout=4000)
    assert "官方中转上线了" in txt(P, "#toast") and "mine.example.workers.dev" in txt(P, "#toast")
    labels = P.js("() => [...document.querySelectorAll('#toast .toast-act')].map(b => b.textContent)")
    assert labels == ["改回官方中转", "保留我的中转"] or (len(labels) == 2 and labels[1] == "保留我的中转"), labels
    assert wait_patch(P, "general.relay_off_asked", F.OFFICIAL)          # 只问一次
    P.p.click("#toast .toast-act")
    assert wait_patch(P, "general.relay_mode", "official")
    P.close()
    # 已经问过 / 本来就是官方 → 不再提示
    for gen in ({"relay_mode": "custom", "party_relay": "https://mine.example.workers.dev", "relay_off_asked": F.OFFICIAL}, {}):
        P = F.page(env, general=gen)
        P.js("async () => { SET = await api('settings_get'); }")
        P.p.wait_for_timeout(900)
        assert "官方中转上线了" not in txt(P, "#toast") and "general.relay_off_asked" not in patches(P)
        P.close()


# ---------------- QA-2 N1：终止性错误立刻停 ----------------
@pytest.mark.parametrize("code,words", [("bad_verifier", "授权已失效"), ("official_not_enabled", ""), ("no_relay", "")])
def test_poll_fatal_error_stops_at_once(env, code, words):
    P = F.page(env, general={"discord_mode": "official"}, discord_official_poll={"ok": True, "data": {"ok": False, "error": code, "fatal": True}})
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-offbox .btn.fill")                           # 把 Seamstress 加到服务器
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=err]", timeout=4000)
    n = len(calls(P, "discord_official_poll"))
    quiet(P.p, 1800, "终止性错误之后不该再轮询（原来每 1.5s 一次）")
    assert len(calls(P, "discord_official_poll")) == n == 1               # 不再转圈轮询
    t = txt(P, "#setbody .fx-offbox")
    assert code not in t and (not words or words in t)
    assert P.js("() => !!document.querySelector('#setbody .fx-offbox .btn.fill')")   # 可以重新来
    P.close()


# ---------------- QA-2 N4：地址框的草稿在关窗口时存 ----------------
def test_relay_address_draft_is_flushed_on_pagehide(env):
    P = F.page(env, official=False, general={"relay_mode": "custom", "party_relay": ""})
    TS.open_sec(P, "party")
    P.p.fill("#setbody .fx-addr input", "https://seamstress-relay.bob.workers.dev/")
    P.js("() => window.dispatchEvent(new Event('pagehide'))")
    # 是 pagehide 交出去的（不是之后的自动保存）：上限保持原来的 250ms
    wait_until(P.p, lambda: any(a["path"] == "general.party_relay" for a in calls(P, "settings_patch")), timeout=250)
    got = {a["path"]: a["value"] for a in calls(P, "settings_patch")}
    assert got.get("general.party_relay") == "https://seamstress-relay.bob.workers.dev"
    P.close()
    P = F.page(env, official=False, general={"relay_mode": "custom", "party_relay": ""})
    TS.open_sec(P, "party")
    P.p.fill("#setbody .fx-addr input", "https://seamstress-rel")       # 半截地址：不存
    assert P.js("() => FLOW.takePending()") == []
    P.close()


# ---------------- QA-2 G5：英文底栏提示不截断 ----------------
@pytest.mark.parametrize("w,h", [(960, 640), (1440, 900)])
def test_english_footer_note_is_not_cut(env, w, h):
    P = F.page(env, w=w, h=h, lang="en", general={"discord_mode": "official"})
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-offbox .btn.ghost")                          # Send to an admin
    P.p.wait_for_selector("#fx-note.on")
    m = P.js("""() => { const s = document.querySelector('#fx-note > span'); return {sh: s.scrollHeight, ch: s.clientHeight, sw: s.scrollWidth, cw: s.clientWidth,
                       txt: s.textContent}; }""")
    assert m["sh"] <= m["ch"] + 1 and m["sw"] <= m["cw"] + 1, m
    assert "No need to keep this open" in m["txt"]
    P.close()


# ---------------- REVIEW-2：不是这个服务器？/ 空 Token / "还没组排" ----------------
def test_not_this_server_unlinks_and_starts_over(env):
    done = {"ok": True, "data": {"ok": True, "key": "k" * 32, "guild_id": "g1", "guild_name": "Friday Squad",
                                 "channels": F.GUILDS[0]["channels"], "system_channel_id": "c3"}}
    P = F.page(env, general={"discord_mode": "official"}, discord_official_poll=done)
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_selector("#setbody .fx-notthis", timeout=5000)
    assert "连到了「Friday Squad」" in txt(P, "#setbody .fx-offbox")
    P.p.click("#setbody .fx-notthis .btn")
    P.p.wait_for_selector("#setbody .fx-offbox .btn.fill")
    assert calls(P, "discord_official_unlink")
    assert "已断开" in txt(P, "#setbody .fx-offbox") and wait_patch(P, "general.discord_link_key", "")
    P.close()


def test_empty_and_short_bot_token_messages(env):
    P = F.page(env, general={"discord_mode": "bot"})
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-botbox .fx-st[data-k=err]")
    assert "先粘贴" in txt(P, "#setbody .fx-botbox") and "Token 不对" not in txt(P, "#setbody .fx-botbox")
    P.p.fill("#setbody .fx-tok input", "MTA123")
    P.p.click("#setbody .fx-tok .btn")
    quiet(P.p, 150, "本地就拦下：不该发 discord_setup")
    t = txt(P, "#setbody .fx-botbox")
    assert "不像完整的 Token" in t and "Token 不对" not in t and calls(P, "discord_setup") == []
    P.close()


def test_party_status_not_off_next_to_an_on_switch(env):
    P = F.page(env)
    P.js("() => { PARTY = null; }")
    TS.open_sec(P, "party")
    t = txt(P, "#setbody")
    assert "还没组排" in t and "未开启" not in t
    P.close()
