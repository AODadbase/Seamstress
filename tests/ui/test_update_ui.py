"""R-001 设置 › 更新：查到新版时"立即检查"原地换成"更新到 vX"，进度 / 对局中 / 出错写在同一行；对局中主界面横幅收起。

真实 seamstress/ui/index.html；/api/state 用 state.idle 夹具 + 本文件改的 update / update_hold / install 字段。
UPDATE_SHOTS=目录 时顺带存截图（交审用：三态 × zh / en × 960 / 1440 + es 960）。
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

NEW = {"current": "2.2.6", "latest": "2.2.7", "newer": True, "asset": "https://github.com/x/Seamstress.dmg", "url": ""}
SHOTS = os.environ.get("UPDATE_SHOTS", "")


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def page(env, w=1440, h=900, lang="zh", **upd):
    b, port = env
    st = T.stubs()
    base = copy.deepcopy(st["state"])
    live = {"update": None, "update_hold": False, "install": {"stage": "idle", "done": 0, "total": 0, "error": ""}}
    live.update(upd)

    def state(a):
        d = copy.deepcopy(base)
        d["data"].update(copy.deepcopy(live))
        return d
    st["state"] = state
    st["update_check"] = lambda a: {"ok": True, "data": {**NEW, "hold": live["update_hold"]}}
    st["update_install"] = lambda a: {"ok": True, "data": {"started": True}}
    P = E.Page(b, port, None, w=w, h=h, lang=lang, stub=st)
    P.live = live
    return P


def open_update(P):
    P.js("() => openSettings('update')")
    P.p.wait_for_selector("#settings.on #upd-row-btn")


def row(P):
    return P.js("""() => { const b = document.querySelector('#upd-row-btn'), m = document.querySelector('#upd-row-msg');
        return {label: b.textContent, fill: b.classList.contains('fill'), off: b.disabled, msg: m.textContent,
                banner: document.querySelector('#upd').classList.contains('on')}; }""")


def settle(P, ms=700):
    P.p.wait_for_timeout(ms)          # 等两三次 /api/state 轮询（250 ms 一次）


def shot(P, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        P.p.screenshot(path=os.path.join(SHOTS, name + ".png"))


def test_manual_check_turns_button_into_update(env):
    P = page(env)
    open_update(P)
    r = row(P)
    assert r["label"] == "立即检查" and not r["fill"]
    P.p.click("#upd-row-btn")
    P.p.wait_for_function("() => document.querySelector('#upd-row-btn').textContent.includes('2.2.7')")
    r = row(P)
    assert r["label"] == "更新到 2.2.7" and r["fill"] and not r["off"]
    P.p.click("#upd-row-btn")                                       # 同一个按钮直接开始更新，不用回主界面
    assert ("update_install", {}) in P.calls
    assert not P.errs


def test_startup_found_update_shows_on_open(env):
    P = page(env, update=NEW)
    settle(P)
    open_update(P)
    r = row(P)
    assert r["label"] == "更新到 2.2.7" and r["fill"]


def test_progress_in_same_row(env):
    P = page(env, update=NEW, install={"stage": "downloading", "done": 42, "total": 100, "error": ""})
    open_update(P)
    settle(P)
    r = row(P)
    assert r["off"] and "42%" in r["msg"] and r["label"] == "更新到 2.2.7"
    P.live["install"] = {"stage": "restarting", "done": 100, "total": 100, "error": ""}
    settle(P)
    assert "自动重新打开" in row(P)["msg"]
    P.live["install"] = {"stage": "error", "done": 0, "total": 0, "error": "timeout"}
    settle(P)
    r = row(P)
    assert r["label"] == "重试" and not r["off"] and "timeout" in r["msg"]


def test_in_game_disabled_with_reason_and_no_banner(env):
    P = page(env, update=None, update_hold=NEW)
    settle(P)
    assert not row_banner(P)                                         # 对局中不弹横幅
    open_update(P)
    r = row(P)                                                       # 启动检查查到了：按钮置灰并写明原因
    assert r["off"] and "2.2.7" in r["label"] and r["msg"] == "对局结束后可以更新"
    P.p.click("#upd-row-btn", force=True)
    r = row(P)
    assert r["off"] and r["msg"] == "对局结束后可以更新"
    assert not any(c[0] == "update_install" for c in P.calls)
    P.live.update(update=NEW, update_hold=False)                      # 回到大厅：按钮可点、横幅出来
    settle(P)
    r = row(P)
    assert not r["off"] and r["banner"]


def row_banner(P):
    return P.js("() => document.querySelector('#upd').classList.contains('on')")


def test_waiting_for_lobby_message(env):
    P = page(env, update=None, update_hold=NEW, install={"stage": "waiting", "done": 1, "total": 1, "error": ""})
    open_update(P)
    settle(P)
    assert row(P)["msg"] == "已下载，回到大厅后自动安装"
    assert not row(P)["banner"]                                      # 下载途中进了对局：横幅收起，进度只在设置页


def test_just_updated_toast_once(env):
    P = page(env, just_updated={"from": "2.2.6", "to": "2.2.7", "mac": True})
    settle(P)
    assert "屏幕与系统录音" in P.js("() => document.querySelector('#toast').innerText")
    assert sum(1 for c in P.calls if c[0] == "update_seen") == 1


SIZES = [("zh", 960, 640), ("zh", 1440, 900), ("en", 960, 640), ("en", 1440, 900), ("es", 960, 640)]


@pytest.mark.parametrize("lang,w,h", SIZES)
def test_three_states_fit(env, lang, w, h):
    """三态（有新版 / 下载中 / 对局中）：按钮和小字不溢出、不换行挤压；顺带出截图。"""
    states = {
        "available": dict(update=NEW),
        "downloading": dict(update=NEW, install={"stage": "downloading", "done": 63, "total": 100, "error": ""}),
        "in_game": dict(update=None, update_hold=NEW),
    }
    for name, kw in states.items():
        P = page(env, w=w, h=h, lang=lang, **kw)
        settle(P)
        open_update(P)
        settle(P, 400)
        m = P.js("""() => { const b = document.querySelector('#upd-row-btn'), r = b.closest('.row') || b.parentElement,
            msg = document.querySelector('#upd-row-msg'), br = b.getBoundingClientRect(), rr = r.getBoundingClientRect();
            return {bOver: b.scrollWidth > b.clientWidth + 1, inRow: br.right <= rr.right + 1 && br.left >= rr.left - 1,
                    msgOver: msg.scrollWidth > msg.clientWidth + 1, msg: msg.textContent, label: b.textContent}; }""")
        assert not m["bOver"] and m["inRow"] and not m["msgOver"], (name, m)
        assert m["msg"] and "{" not in m["msg"] and "{" not in m["label"], (name, m)
        shot(P, f"{name}_{lang}_{w}x{h}")
        assert not P.errs
        P.ctx.close()
