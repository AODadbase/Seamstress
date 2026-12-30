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
from ui_wait import quiet  # noqa: E402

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


def called(P, call, timeout=5.0):
    """点击之后接口调用是异步发出的（fetch → 路由回到 Python 才记进 P.calls）。原来点完马上查，CI runner 慢时还没记上（12-28）；
    这里轮询到出现为止，超时仍不出现就是真没调。"""
    import time
    end = time.time() + timeout
    while call not in P.calls and time.time() < end:
        P.p.wait_for_timeout(20)
    return call in P.calls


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
    assert called(P, ("update_install", {}))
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
    quiet(P.p, 300, "对局中按钮置灰：强点也不该发 update_install")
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


# ---------------- 2.3.1 国内网络：检查 / 更新失败时的"手动下载" ----------------
def man(P):
    return P.js("""() => { const m = document.querySelector('#upd-row-man'), b = document.querySelector('#upd-row-btn');
        const mr = m.getBoundingClientRect(), br = b.getBoundingClientRect();
        return {shown: !m.hidden && mr.width > 0, label: m.textContent, sameLine: Math.abs(mr.top - br.top) < 2,
                left: mr.right <= br.left + 1, over: m.scrollWidth > m.clientWidth + 1,
                rel: document.querySelector('#upd-rel').textContent}; }""")


def test_manual_hidden_normally(env):
    P = page(env)
    open_update(P)
    assert not man(P)["shown"]
    P = page(env, update=NEW)
    settle(P)
    open_update(P)
    assert not man(P)["shown"] and man(P)["rel"] == "查看发布页"


def test_check_failed_shows_manual_download(env):
    P = page(env)
    P.stub["update_check"] = lambda a: {"ok": True, "data": {"current": "2.2.6", "newer": False, "error": "HTTPSConnectionPool(...) getaddrinfo failed"}}
    open_update(P)
    P.p.click("#upd-row-btn")
    P.p.wait_for_function("() => !document.querySelector('#upd-row-man').hidden")
    r, m = row(P), man(P)
    assert r["msg"] == "连不上更新服务器，可以手动下载" and "getaddrinfo" not in r["msg"]   # 不把英文报错甩给用户
    assert m["shown"] and m["label"] == "手动下载" and m["sameLine"] and m["left"] and not m["over"]
    P.p.click("#upd-row-man")
    assert called(P, ("update_manual", {}))
    shot(P, "check_failed_zh_1440x900")
    assert not P.errs


def test_install_error_banner_and_row_offer_manual(env):
    P = page(env, update=NEW, install={"stage": "error", "done": 0, "total": 0, "error": "installer checksum mismatch"})
    settle(P)
    rel = lambda: P.js("() => document.querySelector('#upd-rel').textContent")
    assert row_banner(P) and rel() == "手动下载"                         # 横幅次按钮换成"手动下载"
    assert P.js("() => document.querySelector('#upd-go').textContent") == "重试"   # 和设置页一致
    P.p.click("#upd-rel")
    assert called(P, ("update_manual", {})) and ("open_release", {}) not in P.calls
    open_update(P)
    settle(P)
    m = man(P)
    assert m["shown"] and row(P)["label"] == "重试"
    assert row(P)["msg"] == "更新失败：installer checksum mismatch"          # 没有 code 的旧错误照旧
    P.live["install"] = {"stage": "error", "done": 0, "total": 0, "error": "installer checksum mismatch", "code": "hash"}
    settle(P)
    assert row(P)["msg"] == "安装包校验没通过，已删除。可以重试或手动下载"
    P.live["install"] = {"stage": "idle", "done": 0, "total": 0, "error": ""}
    settle(P)
    assert rel() == "查看发布页" and P.js("() => document.querySelector('#upd-go').textContent") == "下载并安装"


@pytest.mark.parametrize("lang,w,h", SIZES)
def test_manual_fits(env, lang, w, h):
    P = page(env, w=w, h=h, lang=lang, update=NEW, install={"stage": "error", "done": 0, "total": 0, "error": "installer checksum mismatch",
                                                            "code": "hash"})
    settle(P)
    shot(P, f"error_banner_{lang}_{w}x{h}")
    open_update(P)
    settle(P, 400)
    m = man(P)
    assert m["shown"] and m["sameLine"] and m["left"] and not m["over"] and "{" not in m["label"], m
    shot(P, f"error_row_{lang}_{w}x{h}")
    assert not P.errs
    P.ctx.close()
