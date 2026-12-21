"""对抗测试：小窗页面（ui/bets_mini.html、ui/overlay.html）在真 Chromium 里。环境照 tests/ui/mini_env.py 的 launch(pw)。

跑：cd /home/user/seamstress && python -m pytest -q -p no:cacheprovider stress/adversary/test_adv_pages.py -rA
"""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "ui"))
sys.path.insert(0, ROOT)
import mini_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

EVIL = [
    "<img src=x onerror=window.__pwn=1>",
    "</script><script>window.__pwn=2</script>",
    "\" onmouseover=\"window.__pwn=3",
    "'><svg onload=window.__pwn=4>",
    "\u202eRTL\u202dabc\u202c",
    "👨‍👩‍👧‍👦🏳️‍🌈",
    "W" * 400,
    "&lt;b&gt;x&amp;",
    "${window.__pwn=5}",
]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.shutdown()


def page(env, v, **kw):
    b, port = env
    P = E.Page(b, port, v, **kw)
    P.settle()
    return P


# ---------------------------------------------------------------- S1（页面侧）：「借入并押」双击 / 连按回车
def test_S1_page_borrow_go_double_click(env):
    seen = []

    def slow_borrow(a):
        seen.append(time.monotonic())
        return {"view": E.view("borrow")}
    P = page(env, E.view("borrow"), api={"bets_mini_stage": lambda a: {"borrow": E.BORROW, "view": E.view("borrow")},
                                         "bets_mini_borrow": slow_borrow})
    # 让 /api/bets_mini_borrow 慢 300 ms 回（真后端要扣币、发中转消息）
    P.p.unroute("**/api/**")

    def route(r):
        name = r.request.url.rsplit("/api/", 1)[1].split("?")[0]
        if name == "bets_mini_borrow":
            time.sleep(0.3)
        P._route(r)
    P.p.route("**/api/**", route)
    P.p.locator('.m[data-id="tank"] .c').nth(1).click()
    P.p.wait_for_selector(".m.big .go")
    P.p.locator(".m.big .go").dblclick()
    P.p.wait_for_timeout(1200)
    n_dbl = sum(1 for c in P.calls if c[0] == "bets_mini_borrow")
    P.close()
    # 键盘：焦点就在「借入并押」上（stage 返回后页面主动 focus 它），按两次回车
    P = page(env, E.view("borrow"), api={"bets_mini_stage": lambda a: {"borrow": E.BORROW, "view": E.view("borrow")}})
    P.p.unroute("**/api/**")
    P.p.route("**/api/**", route)
    P.p.locator('.m[data-id="tank"] .c').nth(1).click()
    P.p.wait_for_selector(".m.big .go")
    P.p.wait_for_timeout(100)
    focused = P.p.evaluate("() => document.activeElement && document.activeElement.className")
    P.p.keyboard.press("Enter")
    P.p.keyboard.press("Enter")
    P.p.wait_for_timeout(1200)
    n_key = sum(1 for c in P.calls if c[0] == "bets_mini_borrow")
    P.close()
    print("dblclick -> bets_mini_borrow x", n_dbl, "; focus =", focused, "; Enter Enter -> x", n_key)
    assert n_dbl == 1 and n_key == 1, f"BROKEN: 一次借币确认发了 {n_dbl}（双击）/ {n_key}（两下回车）次 bets_mini_borrow"


# ---------------------------------------------------------------- S8：队友名注入 / 超长 / RTL / 表情（押注小窗底栏）
def test_S8_team_names_injection_bets_mini(env):
    v = E.view("open")
    v["team"] = [{"name": n, "in": i % 2 == 0} for i, n in enumerate(EVIL[:4])]
    P = page(env, v)
    for chunk in (EVIL[4:8], EVIL[8:] + EVIL[:3]):
        v2 = copy.deepcopy(v)
        v2["team"] = [{"name": n, "in": True} for n in chunk]
        P.push(v2)
        P.settle()
        P.p.hover(".ft")
    pwn = P.p.evaluate("() => window.__pwn || 0")
    imgs = P.p.evaluate("() => document.querySelectorAll('img,svg[onload],script:not([src])').length")
    sw = P.p.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    titles = P.p.evaluate("() => [...document.querySelectorAll('.av')].map(e => e.title.slice(0, 30))")
    print("pwn", pwn, "injected nodes", imgs, "scroll/client width", sw, "titles", titles)
    P.close()
    assert pwn == 0, f"BROKEN: 名字里的脚本执行了（__pwn={pwn}）"
    assert sw[0] <= sw[1], f"BROKEN(排版): 超长名字撑出横向滚动 {sw}"


# ---------------------------------------------------------------- S8b：坏状态（数字是字符串 / 负数 / 超大 / NaN）推给押注小窗
def test_S8b_bets_mini_weird_numbers(env):
    v = E.view("placed")
    v["balance"] = "1e309"
    v["markets"][0].update(pool=-5, mine="50", win=1e21, k="3")
    v["markets"][1].update(pool=None, mine=None, pending={"add": "<b>x</b>", "id": 9, "borrow": False})
    v["left"] = {"tank": 0}                  # 到点了但 step 还没跑（后端 left 已经 max(0, …)，不会是负数）
    errs = []
    P = page(env, E.view("open"))
    P.p.on("pageerror", lambda e: errs.append(str(e)))
    P.push(v)
    P.p.wait_for_timeout(600)
    txt = P.p.evaluate("() => document.body.innerText")
    bold = P.p.evaluate("() => [...document.querySelectorAll('.st b')].map(b => b.textContent)")
    sw = P.p.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    P.close()
    print("pageerrors", errs[:3])
    print("bold in status", bold, "width", sw)
    print("text sample", txt.replace("\n", " | ")[:400])
    assert not errs, f"BROKEN: 页面抛错 {errs[:2]}"
    assert "<b>x</b>" in txt or "x" not in bold, "BROKEN: pending.add 里的 HTML 被当成标签渲染"


# ---------------------------------------------------------------- S8c：赛后战报小窗：英雄名 / 模式名注入、超长
def test_S8c_overlay_head_injection(env):
    b, port = env
    st = {"state": "report", "preview": False, "secs_left": 30, "secs_total": 60, "held": False, "closing": "", "gen": 1,
          "lang": "zh", "motion": "full", "opacity": 0.85, "theme": "gwen",
          "head": {"win": True, "place": 0, "mode": EVIL[1], "len": 1500, "champion": EVIL[0] + EVIL[6],
                   "k": "<i>9</i>", "d": -1, "a": 1e21, "total": "NaN", "trank": "<u>1</u>", "n_all": 10},
          "radar": None, "trends": None, "card": None, "card_motion": None}
    ctx = b.new_context(viewport={"width": 436, "height": 308})
    p = ctx.new_page()
    errs = []
    p.on("pageerror", lambda e: errs.append(str(e)))

    def route(r):
        p_name = r.request.url.rsplit("/api/", 1)[1].split("?")[0]
        r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "data": st if p_name == "overlay_report" else True}))
    p.route("**/api/**", route)
    p.goto(f"http://127.0.0.1:{port}/overlay.html?theme=")
    p.wait_for_timeout(1500)
    pwn = p.evaluate("() => window.__pwn || 0")
    inj = p.evaluate("() => [...document.querySelectorAll('img[src=x], i, u')].map(e => e.outerHTML.slice(0, 60))")
    sw = p.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    txt = p.evaluate("() => document.body.innerText").replace("\n", " | ")[:300]
    ctx.close()
    print("pwn", pwn, "injected", inj, "width", sw, "errs", errs[:2])
    print("text", txt)
    assert pwn == 0 and not [x for x in inj if 'src="x"' in x or x.startswith('<i>9') or x.startswith('<u>1')], "BROKEN: 战报小窗把名字当 HTML 渲染"
