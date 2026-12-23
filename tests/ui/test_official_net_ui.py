"""2026-12-19 连不上官方中转（PR 107）的界面：真实 index.html + tests/flow_tester/fx_env.py 的接口桩。

slowHint：官方入口超过 1.2 秒没回 → 底栏"正在连接 Seamstress 服务器…"（一直挂着，不自动收）；回了就收起，
但不盖掉之后弹出的结果提示。adminBtn：官方入口什么也没拿到 → "连不上 Seamstress 服务器"；
自带机器人的入口 botLinks 已经自己提示过，不能被中转文案盖掉。官方模式下的语音说明（本机 vs 云端）。"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

CONNECTING = {"zh": "正在连接 Seamstress 服务器…"}
RELAY_NET = "连不上 Seamstress 服务器"


def note(P):
    return P.js("() => { const n = document.querySelector('#fx-note'); return {on: !!n && n.classList.contains('on'), t: n ? n.textContent : ''}; }")


def hold(P, name):
    held = []
    P.p.route(f"**/api/{name}", lambda route: held.append(route))
    return held


def release(P, held, data):
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(data))


def off_page(env, **stub):
    P = F.page(env, general={"discord_mode": "official"}, **stub)
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-offbox .btn.fill")
    return P


# ---------------- slowHint ----------------
def test_slow_start_shows_connecting_after_1_2s_and_keeps_it(env):
    P = off_page(env)
    held = hold(P, "discord_official_start")
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_timeout(700)
    assert len(held) == 1
    assert CONNECTING["zh"] not in note(P)["t"] or not note(P)["on"]       # 1.2 秒内不说话
    P.p.wait_for_timeout(900)
    n = note(P)
    assert n["on"] and CONNECTING["zh"] in n["t"], n
    P.p.wait_for_timeout(2600)                                              # 普通提示 2.4 秒就收；这条一直挂着
    n = note(P)
    assert n["on"] and CONNECTING["zh"] in n["t"], n
    release(P, held, {"ok": True, "data": {"ok": False, "error": "relay_unreachable"}})
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=err]", timeout=4000)
    assert RELAY_NET in P.js("() => document.querySelector('#setbody .fx-offbox').innerText")
    P.p.wait_for_timeout(300)
    n = note(P)
    assert not (n["on"] and CONNECTING["zh"] in n["t"]), n                 # 结束后收起
    P.close()


def test_fast_start_never_shows_connecting(env):
    P = off_page(env, discord_official_start={"ok": True, "data": {"ok": False, "error": "relay_unreachable"}})
    P.p.click("#setbody .fx-offbox .btn.fill")
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=err]", timeout=4000)
    P.p.wait_for_timeout(1600)
    assert CONNECTING["zh"] not in note(P)["t"]
    P.close()


def test_slow_admin_link_result_note_is_not_covered(env):
    """发给管理员：慢 → "正在连接"；回来了 → "已复制…"要留在底栏，不能被收"正在连接"的动作一起收掉。"""
    P = off_page(env)
    held = hold(P, "discord_official_link")
    P.p.click("#setbody .fx-offbox .fx-acts .btn.ghost")                   # 发给管理员
    P.p.wait_for_timeout(1600)
    assert CONNECTING["zh"] in note(P)["t"]
    release(P, held, {"ok": True, "data": {"ok": True, "verifier": "b" * 64,
                                           "url": F.OFFICIAL + "/discord/official/start?state=" + "c" * 32}})
    P.p.wait_for_function("() => document.querySelector('#fx-note').textContent.includes('已复制')", timeout=4000)
    P.p.wait_for_timeout(300)
    n = note(P)
    assert n["on"] and "已复制" in n["t"], n
    P.close()


def test_slow_admin_link_failure_shows_relay_words(env):
    P = off_page(env)
    held = hold(P, "discord_official_link")
    P.p.click("#setbody .fx-offbox .fx-acts .btn.ghost")
    P.p.wait_for_timeout(1600)
    release(P, held, {"ok": True, "data": {"ok": False, "error": "relay_unreachable"}})
    P.p.wait_for_function(f"() => document.querySelector('#fx-note').textContent.includes({RELAY_NET!r})", timeout=4000)
    n = note(P)
    assert n["on"] and CONNECTING["zh"] not in n["t"], n
    P.close()


# ---------------- adminBtn 两条入口 ----------------
def test_official_admin_button_is_never_silent(env):
    """官方入口：中转回了个不认识的空答复 → 也要有错误提示（不能点了没反应）。"""
    P = off_page(env)
    held = hold(P, "discord_official_link")
    P.p.click("#setbody .fx-offbox .fx-acts .btn.ghost")
    P.p.wait_for_timeout(200)
    release(P, held, {"ok": True, "data": {"ok": False}})                  # 没 error 字段
    P.p.wait_for_function("() => document.querySelector('#fx-note').classList.contains('on')", timeout=4000)
    assert P.js("() => document.querySelector('#fx-note').dataset.k") == "err"
    P.close()


def test_admin_button_fallback_only_on_official_entry():
    """兜底码由调用方传：官方入口 = relay_unreachable + 正在连接；Webhook / 自带机器人的入口不传（botLinks 自己会提示）。"""
    src = open(os.path.join(os.path.dirname(os.path.dirname(HERE)), "seamstress", "ui", "flowset.js"), encoding="utf-8").read()
    calls = [ln.strip() for ln in src.splitlines() if "adminBtn(" in ln and "function adminBtn" not in ln]
    assert len(calls) == 4, calls
    off = [c for c in calls if "adminOfficialMsg" in c]
    assert len(off) == 1 and "{fallback: 'relay_unreachable', hint: true}" in off[0]
    assert not any("fallback" in c or "hint" in c for c in calls if c not in off)
    assert "if (err || opts.fallback) note(dcErr(err || opts.fallback), 'err')" in src


def test_self_bot_admin_button_keeps_its_own_note(env):
    """自带机器人入口：botLinks 拿不到邀请链接时已经说了"机器人设置不完整"，不能再被"连不上 Seamstress 服务器"盖掉，也不显示"正在连接"。"""
    P = F.page(env, general={"discord_mode": "bot", "discord_bot_token": "M" * 72}, discord_bot_links={"ok": True, "data": {}})
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-botbox select")
    btns = P.p.locator("#setbody .fx-botbox .btn", has_text="发给管理员")
    assert btns.count() == 1
    btns.first.click()
    P.p.wait_for_function("() => document.querySelector('#fx-note').classList.contains('on')", timeout=4000)
    P.p.wait_for_timeout(1500)
    n = note(P)
    assert "机器人设置不完整" in n["t"] and RELAY_NET not in n["t"] and CONNECTING["zh"] not in n["t"], n
    assert not P.p.evaluate("() => [...document.querySelectorAll('#setbody .fx-botbox *')].some(e => e.textContent.includes('连不上 Seamstress'))")
    P.close()


# ---------------- 官方模式的语音说明 ----------------
@pytest.mark.parametrize("lang,words,old", [("zh", ["本机语音播报"], "可语音播报"), ("en", ["Voice from this PC"], None)])
def test_self_bot_tag_says_local_voice(env, lang, words, old):
    P = F.page(env, lang=lang, general={"discord_mode": "official"})
    TS.open_sec(P, "report")
    t = P.js("() => document.querySelector('#setbody .fx-opt[data-m=bot]').innerText")
    assert all(w in t for w in words), t
    assert not old or old not in t.replace("本机语音播报", "")
    P.close()


def test_official_linked_voice_note_mentions_cloud_bot(env):
    vs = {"on": True, "ready": False, "missing": [], "deps": {}, "voices": [], "voice": None, "lang": "zh", "invite_perms": 3197952,
          "last": {}, "running": False, "official_no_voice": True}
    P = F.page(env, general={"discord_mode": "official", "discord_link_key": "ab" * 16, "discord_official_guild_name": "Friday Squad",
                             "discord_official_channel_id": "c1", "discord_official_channel_name": "post-game", "voice_enabled": True},
               voice_status={"ok": True, "data": vs})
    TS.open_sec(P, "report")
    P.p.wait_for_selector("#setbody .fx-vnote .fx-st, #setbody .fx-vnote small", timeout=4000)
    t = P.js("() => document.querySelector('#setbody .fx-vnote').innerText")
    assert "自己的机器人" in t and "/绑定" in t and "语音频道" in t, t
    P.close()


# ---------------- /连接软件 等待中连不上中转（2026-12-22） ----------------
def test_connect_code_wait_warns_after_60s_of_network_errors(env):
    """复制连接码后轮询一直是网络错误：前 60 秒只转圈、不报失败；满 60 秒提示检查网络，仍接着等；网络好了提示收起。"""
    P = off_page(env, discord_official_poll={"ok": True, "data": {"ok": False, "error": "network", "detail": "ConnectTimeout"}})
    P.p.click("#setbody .fx-offbox .btn:has-text('复制连接码')")
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=wait]", timeout=4000)
    P.p.wait_for_timeout(3500)                                               # 已经轮询过两次，都是网络错误
    box = lambda: P.js("() => document.querySelector('#setbody .fx-offbox').innerText")
    assert RELAY_NET not in box() and P.js("() => !document.querySelector('#setbody .fx-offbox .fx-st[data-k=err]')")
    P.js("() => { const d = Date.now.bind(Date); Date.now = () => d() + 61000; }")   # 跳过 60 秒
    P.p.wait_for_selector("#setbody .fx-offbox .fx-st[data-k=err]", timeout=5000)
    assert RELAY_NET in box()
    assert P.js("() => !!document.querySelector('#setbody .fx-offbox .fx-st[data-k=wait]')")   # 还在等
    P.p.route("**/api/discord_official_poll", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"ok": True, "data": {"pending": True}})))
    P.p.wait_for_function("() => !document.querySelector('#setbody .fx-offbox .fx-st[data-k=err]')", timeout=5000)
    P.close()
