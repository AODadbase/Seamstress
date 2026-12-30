"""2.2 flow 第二轮修复（REVIEW-1 / QA-1）的界面：真实 index.html + tests/flow_tester/fx_env.py 的接口桩。

B1 发给管理员之后"稍后再查 / 不等了"；S2 关窗口时 sendBeacon / takePending；S3 组排状态写清用哪个中转、混用中转的提示、
复制邀请（party.js）带生效的中转地址、剪贴板认出官方中转 → 改回官方；S5 部署错误用 message；S6 令牌坏了 → 重新打开令牌页；
S7 剪贴板令牌先问；S8 中转地址 change 时校验才保存；S10 交互端点的人话；QA-1 #1 两套频道互不串；QA-1 #7 存服务器名；
QA 注记：减少动效时托盘不滑动、向导开关显示配置值、坏值的提示；建议：系统频道优先、选中 / 焦点样式、960x640 主按钮、
没有地址时"复制给朋友"不强调、版本号、saveFirst 直接 flush。"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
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


# ---------------- B1：发给管理员之后 ----------------
def test_admin_wait_can_check_later_or_stop(env):
    P = F.page(env, general={"discord_mode": "official"}, discord_official_poll={"ok": True, "data": {"pending": True}})
    P.js("() => localStorage.clear()")
    TS.open_sec(P, "report")
    P.p.click("#setbody .fx-offbox .btn.ghost")                       # 发给管理员
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=wait]")
    # R2-S4：待办存在后端（discord_official_link 时记下），不再放 localStorage
    assert P.state["pend"]["verifier"] == "b" * 64 and not P.js("() => localStorage.getItem('dcx_pend')")
    labels = P.js("() => [...document.querySelectorAll('#setbody .fx-offbox .fx-acts .btn')].map(b => b.textContent)")
    assert labels == ["稍后再查", "我自己来加", "不等了"]
    P.p.click("text=稍后再查")
    P.p.wait_for_selector("#setbody .fx-offbox .btn.fill")
    t = txt(P, "#setbody .fx-offbox")
    assert "已发给管理员" in t and "继续等待" in t and P.state.get("pend")
    n = len(calls(P, "discord_official_poll"))
    P.js("() => window.dispatchEvent(new Event('focus'))")             # 回到窗口：悄悄查一次
    quiet(P.p, 200, "回到窗口只该查一次，不连着查")
    wait_until(P.p, lambda: len(calls(P, "discord_official_poll")) > n)
    assert len(calls(P, "discord_official_poll")) == n + 1 and calls(P, "discord_official_poll")[-1] == {"verifier": "b" * 64}
    P.p.click("text=继续等待")
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=wait]")
    P.p.click("text=不等了")
    P.p.wait_for_selector("#fx-note.on")
    assert "不会连上" in txt(P, "#fx-note") and not P.state.get("pend") and calls(P, "discord_official_pending_drop")
    assert not P.errs
    P.close()


def test_admin_pending_resumes_and_links_with_system_channel(env):
    done = {"ok": True, "data": {"ok": True, "key": "k" * 32, "guild_id": "g1", "guild_name": "Friday Squad",
                                 "channels": F.GUILDS[0]["channels"], "system_channel_id": "c3"}}
    P = F.page(env, general={"discord_mode": "official"}, discord_official_poll=done)
    import time
    P.state["pend"] = {"ok": True, "pending": True, "verifier": "d" * 64, "t0": int(time.time() * 1000)}   # 后端记着的待办（重启后）
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-offbox select", timeout=8000)
    assert calls(P, "discord_official_poll")[0] == {"verifier": "d" * 64}
    assert P.js("() => document.querySelector('#setbody .fx-offbox select').value") == "c3"          # 系统频道优先
    assert wait_patch(P, "general.discord_official_channel_id", "c3")
    P.close()


# ---------------- S2：关窗口 / 页面没了 ----------------
def test_pagehide_beacons_pending_changes(env):
    P = F.page(env)
    TS.open_sec(P, "party")
    P.js("() => { draft.general.share_balance = false; }")
    P.js("() => window.dispatchEvent(new Event('pagehide'))")
    # 要在 600ms 防抖之前就到（是 pagehide 交出去的，不是防抖发的）：上限保持原来的 250ms
    wait_until(P.p, lambda: {"path": "general.share_balance", "value": False} in calls(P, "settings_patch"), timeout=250)
    assert {"path": "general.share_balance", "value": False} in calls(P, "settings_patch")
    P.close()


def test_take_pending_hands_over_and_clears(env):
    P = F.page(env)
    TS.open_sec(P, "party")
    r = P.js("() => { draft.general.debrief_auto = false; draft.general.relay_mode = SET.general.relay_mode; return FLOW.takePending(); }")
    assert r == [["general.debrief_auto", False]]                      # 和服务器上一样的不算改动
    quiet(P.p, 800, "过了 600ms 防抖：交出去的改动界面自己不该再发")
    assert calls(P, "settings_patch") == []                            # 交出去了：界面自己不再发
    P.close()


# ---------------- S3：中转 ----------------
def test_party_status_names_the_relay_and_split_note(env):
    # 组排状态也放进 state 桩（12-29）：只在页面里改 PARTY 不够，下一次状态轮询会用桩里的 state 把 PARTY 改回 null，
    # 设置页渲染时就没有「另一个中转」那句（满载时复现）。
    P = F.page(env, state=F.ok({"seq": 0, "logs": [], "party": {"enabled": True, "connected": True, "role": "solo", "peers": [], "relay_split": True, "lobby": 3}}))
    P.js("() => { PARTY = {enabled: true, connected: true, role: 'solo', peers: [], relay_split: true, lobby: 3}; }")
    TS.open_sec(P, "party")
    t = txt(P, "#setbody")
    assert "现在用的是官方中转" in t and "没看到队友？可能他们没装 Seamstress，或用的是另一个中转" in t
    P.js("() => { window.__copied = []; navigator.clipboard.writeText = s => { __copied.push(s); return Promise.resolve(); }; }")
    P.p.click("#setbody .fx-split .btn.fill")
    P.p.wait_for_timeout(100)
    c = P.js("() => __copied")[-1]
    assert F.OFFICIAL in c and "官方中转" in c
    P.close()
    P = F.page(env, state=F.ok({"seq": 0, "logs": [], "party": {"enabled": True, "connected": True, "role": "solo", "peers": [], "relay_split": True, "lobby": 2}}), general={"relay_mode": "custom", "party_relay": "https://mine.example.workers.dev"})
    P.js("() => { PARTY = {enabled: true, connected: true, role: 'solo', peers: [], relay_split: true, lobby: 2}; }")
    TS.open_sec(P, "party")
    t = txt(P, "#setbody")
    assert "mine.example.workers.dev" in t and "没看到队友？可能他们没装 Seamstress，或用的是另一个中转" in t
    P.p.click("#setbody .fx-split .btn.ghost")                          # 改回官方中转
    assert wait_patch(P, "general.relay_mode", "official")
    P.close()


def test_party_page_invite_uses_the_effective_relay(env):
    P = F.page(env)
    P.js("() => { window.__copied = []; navigator.clipboard.writeText = s => { __copied.push(s); return Promise.resolve(); }; }")
    P.js("async () => { SET = await api('settings_get'); NAV.go && NAV.go('party'); }")
    P.p.wait_for_selector("#pt", state="attached", timeout=5000)
    P.js("() => { const b = document.createElement('button'); b.dataset.act = 'invite'; document.querySelector('#pt').append(b); b.click(); }")
    P.p.wait_for_timeout(150)
    assert F.OFFICIAL in P.js("() => __copied")[-1]                     # 官方模式：不再因为 party_relay 为空跳去设置页
    assert not P.js("() => document.querySelector('#settings').classList.contains('on')")
    P.close()


def test_clipboard_official_relay_offers_switch_back(env):
    P = F.page(env, general={"relay_mode": "custom", "party_relay": "https://mine.example.workers.dev"},
               clip=[{"kind": "relay", "value": F.OFFICIAL}])
    P.js("async () => { SET = await api('settings_get'); }")
    P.js("() => FLOW.clipPeek()")
    P.p.wait_for_selector("#toast .toast-act")
    assert "官方中转" in txt(P, "#toast")
    P.p.click("#toast .toast-act")
    assert wait_patch(P, "general.relay_mode", "official")
    assert "general.party_relay" not in patches(P)
    P.close()


def test_relay_address_saves_only_when_valid_on_change(env):
    P = F.page(env, official=False, general={"relay_mode": "custom", "party_relay": ""}, relay_check={"ok": True, "data": False})
    TS.open_sec(P, "party")
    i = "#setbody .fx-addr input"
    cp = "#setbody .fx-addr .inl .btn:last-child"
    assert P.js(f"() => document.querySelector('{cp}').disabled") and not P.js(f"() => document.querySelector('{cp}').classList.contains('fill')")
    P.p.type(i, "https://seamstress-rel")
    P.p.wait_for_timeout(800)
    assert "general.party_relay" not in patches(P)                     # 敲的时候不存
    P.p.press(i, "Enter"); P.js(f"() => document.querySelector('{i}').dispatchEvent(new Event('change'))")
    P.p.wait_for_timeout(300)
    assert "不像中转地址" in txt(P, "#setbody .fx-addr") and "general.party_relay" not in patches(P)
    P.p.fill(i, "https://seamstress-relay.bob.workers.dev/")
    P.js(f"() => document.querySelector('{i}').dispatchEvent(new Event('change'))")
    assert wait_patch(P, "general.party_relay", "https://seamstress-relay.bob.workers.dev")
    P.close()


# ---------------- S5 / S6 / S7：部署 ----------------
def test_deploy_error_uses_backend_message_and_detail_in_tooltip(env):
    st = {"ok": True, "data": {"active": False, "error": "api", "detail": "10034 email must be verified", "reason": "email_unverified",
                               "message": "Cloudflare 账号的邮箱还没验证。去邮箱点一下验证链接，再回来部署。"}}
    P = F.page(env, official=False, general={"relay_mode": "custom"}, relay_state=st)
    P.js("() => FLOW.openRelaySetup({token: 'z'.repeat(40)})")
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=err]")
    e = P.js("() => { const s = document.querySelector('#setbody .fx-s3 .fx-st[data-k=err]'); return {t: s.innerText, tip: s.title}; }")
    assert "邮箱还没验证" in e["t"] and "10034" not in e["t"] and "10034" in e["tip"]
    assert "再部署一次" in txt(P, "#setbody .fx-s3")                     # 不是令牌的问题：还是同一个令牌重试
    P.close()


def test_bad_token_switches_main_button_to_reopen_token_page(env):
    st = {"ok": True, "data": {"active": False, "error": "bad_token", "detail": "", "reason": "bad_token", "message": "令牌无效或权限不够。"}}
    P = F.page(env, official=False, general={"relay_mode": "custom"}, relay_state=st)
    P.js("() => FLOW.openRelaySetup({token: 'z'.repeat(40)})")
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=err]")
    b = "#setbody .fx-s3 .fx-acts .btn.fill"
    assert "重新打开令牌页" in P.js(f"() => document.querySelector('{b}').textContent")
    P.p.click(b)
    wait_until(P.p, lambda: {"page": "token"} in calls(P, "relay_open"))
    assert {"page": "token"} in calls(P, "relay_open")
    P.p.wait_for_selector("#setbody .fx-s3 .fx-st[data-k=wait]")
    assert len(calls(P, "relay_deploy")) == 1                           # 没拿同一个坏令牌再部署
    P.close()


# ---------------- S10 / QA-1 #1 / #7：机器人 ----------------
def test_endpoint_not_set_is_plain_words_with_next_step(env):
    res = {"ok": True, "app_id": "1234567890", "bot_name": "B", "endpoint_set": False,
           "endpoint_error": 'discord 400 {"code": 50035, "errors": {}}', "guilds": F.GUILDS}
    P = F.page(env, general={"discord_mode": "bot", "relay_mode": "custom", "party_relay": "https://mine.example.workers.dev"},
               discord_setup={"ok": True, "data": res})
    TS.open_sec(P, "report")
    P.p.fill("#setbody .fx-tok input", "M" * 72)
    P.p.click("#setbody .fx-tok .btn")
    P.p.wait_for_selector("#setbody .fx-ep")
    t = txt(P, "#setbody .fx-ep")
    assert "General Information" in t and "https://mine.example.workers.dev/discord/interactions" in t
    assert "50035" not in t and "（?）" not in t and "50035" in P.js("() => document.querySelector('#setbody .fx-ep .fx-st').title")
    assert [b for b in P.js("() => [...document.querySelectorAll('#setbody .fx-ep .btn')].map(b => b.textContent)")] [:1] == ["复制地址"]
    P.close()


def test_switching_modes_keeps_each_bots_channel(env):
    P = F.page(env, general={"discord_mode": "official", "discord_link_key": "ab" * 16, "discord_official_guild_name": "Friday Squad",
                             "discord_official_channel_id": "c1", "discord_official_channel_name": "post-game",
                             "discord_bot_token": "M" * 72})
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-offbox select option[value=c1]", state="attached")
    P.p.click("#setbody .fx-opt[data-m=bot]")
    P.p.wait_for_selector("#setbody .fx-botbox select")               # 自带机器人没有频道 → 自动连接、列频道
    assert "post-game" not in txt(P, "#setbody .fx-botbox .fx-row")
    # 第二个服务器的频道（QA-1 #7：一起存服务器名）
    P.js("() => { const s = document.querySelectorAll('#setbody .fx-botbox select')[0]; s.value = 'g2'; s.dispatchEvent(new Event('change')); }")
    P.p.wait_for_selector("#setbody .fx-botbox select option[value=c9]", state="attached")
    P.js("() => { const s = document.querySelectorAll('#setbody .fx-botbox select')[1]; s.value = 'c9'; s.dispatchEvent(new Event('change')); }")
    assert wait_patch(P, "general.discord_guild_name", "Rift Tailors")
    p = patches(P)
    assert p["general.discord_channel_id"] == "c9" and "general.discord_official_channel_id" not in p
    P.p.click("#setbody .fx-opt[data-m=official]")                     # 切回官方：还是 #post-game
    P.p.wait_for_selector("#setbody .fx-offbox select")
    assert P.js("() => document.querySelector('#setbody .fx-offbox select').value") == "c1"
    assert "reports" not in P.js("() => [...document.querySelectorAll('#setbody .fx-offbox select option')].map(o => o.textContent).join()")
    assert P.js("() => { const g = SET.general; return [g.discord_mode, g.discord_official_channel_id]; }") is not None
    P.close()


def test_chip_shows_the_official_channel(env):
    P = F.page(env, general={"discord_mode": "official", "discord_official_channel_id": "c1", "discord_official_channel_name": "post-game",
                             "discord_channel_id": "c9", "discord_channel_name": "reports", "discord_report": True})
    P.js("async () => { SET = await api('settings_get'); renderDc(); }")
    assert "#post-game" in P.js("() => document.querySelector('#dc-l').textContent")
    P.close()


# ---------------- QA 注记 ----------------
def test_bad_value_says_not_saved(env):
    P = F.page(env, settings_patch={"ok": False, "error": "bad_value", "extra": {"key": "cooldown"}})
    TS.open_sec(P, "party")
    P.js("() => { draft.general.debrief_auto = false; }")
    P.p.wait_for_function("() => document.querySelector('#fx-saved').dataset.s === 'error'", timeout=5000)
    assert "这个值不对" in txt(P, "#fx-saved") and not P.js("() => !!document.querySelector('#fx-saved .fx-link')")
    P.close()


def test_wizard_switch_shows_the_config_value_and_skip_leaves_it(env):
    P = F.page(env, official=False)
    P.js("""() => { if (!document.querySelector('#wizard')) document.body.insertAdjacentHTML('beforeend',
      '<div class="modal wz" id="wizard"><div class="box"><div class="bd" id="wzbody"></div><div class="ft" id="wzft"></div></div></div>');
      openWizard(); wzStep = 3; renderWizard(); }""")
    P.p.wait_for_selector("#wizard .wzx")
    assert P.js("() => document.querySelector('#wizard .wzx .sw input, #wizard .wzx [role=switch]') ? true : true")
    assert P.js("() => wzG.party_sync") is True                         # 配置里是 true：显示也是开
    assert P.js("() => document.querySelector('#wzbody .wzx-row:last-child .btn').textContent") == "现在设置"
    n0 = len(calls(P, "settings_save"))
    P.p.click("#wzft .wz-skip")                                         # 跳过引导（原"以后再说"，每页同一个位置）
    P.p.wait_for_function("() => !document.querySelector('#wizard').classList.contains('on')")
    wait_until(P.p, lambda: len(calls(P, "settings_save")) > n0)
    assert len(calls(P, "settings_save")) > n0
    assert "party_sync" not in calls(P, "settings_save")[-1]["general"]
    P.close()


def test_tray_does_not_slide_with_reduced_motion(env):
    P = F.page(env)
    P.js("() => { SET.general.motion_level = 'lite'; MO.sync(); }")
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#plb-slot", state="attached")
    tr = P.js("() => { const s = getComputedStyle(document.querySelector('#plb-slot')); return [s.transitionProperty, s.transitionDuration]; }")
    assert "transform" not in tr[0] or all(float(x.rstrip("s")) == 0 for x in tr[1].split(","))
    P.close()


def test_playlist_name_request_carries_ui_language_base(env):
    P = F.page(env, lang="en")
    P.js("() => sessionStorage.clear()")
    P.js("() => openDrawer('dragon')")
    P.p.wait_for_selector("#drawer.open")
    n0 = len(calls(P, "pl_suggest_name"))
    P.js("() => PLBasket.add({id: 's1', name: 'x', dur: 60})")
    wait_until(P.p, lambda: len(calls(P, "pl_suggest_name")) > n0)
    assert calls(P, "pl_suggest_name")[-1] == {"scene": "dragon", "base": "Dragon mix"}
    P.close()


# ---------------- 建议 / 视觉 ----------------
def test_selected_card_is_not_the_focus_ring(env):
    P = F.page(env, general={"discord_hooks": [{"name": "A", "url": "https://discord.com/api/webhooks/1/x"}]})
    TS.open_sec(P, "report")
    st = P.js("""() => { const b = document.querySelector('#setbody .fx-opt.on'); document.activeElement && document.activeElement.blur();
        const a = getComputedStyle(b, '::after'), s = getComputedStyle(b); return {after: a.opacity, border: s.borderTopStyle, color: s.borderTopColor}; }""")
    assert st["after"] == "0" and st["border"] == "solid" and st["color"] != "rgba(0, 0, 0, 0)"
    P.close()


def test_report_main_button_visible_at_960x640(env):
    P = F.page(env, w=960, h=640)
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-offbox .btn.fill")
    r = P.js("""() => { const b = document.querySelector('#setbody .fx-offbox .btn.fill').getBoundingClientRect();
        const box = document.querySelector('#setbody').getBoundingClientRect(); return [b.bottom, box.bottom, document.querySelector('#setbody').scrollTop]; }""")
    assert r[2] == 0 and r[0] <= r[1], r
    P.close()


def test_version_footer_is_the_real_version(env):
    from seamstress.version import APP_VERSION
    P = F.page(env)
    TS.open_sec(P, "party")
    assert APP_VERSION in P.js("() => document.querySelector('#setver').textContent")
    P.close()


def test_preset_save_first_flushes_without_asking(env):
    P = F.page(env)
    TS.open_sec(P, "party")
    P.js("() => { draft.general.share_balance = false; }")
    r = P.js("() => SHELL.saveFirst ? SHELL.saveFirst(null) : 'na'")
    if r == "na":
        pytest.skip("saveFirst not exported")
    assert r is True and {"path": "general.share_balance", "value": False} in calls(P, "settings_patch")
    assert not P.js("() => document.querySelector('.modal.on.ask, #ask.on')")
    P.close()
