"""押注小窗页面（seamstress/ui/bets_mini.html）的浏览器测试环境（不是测试文件）：进程内起一个只读静态服务器（ui/ 目录 +
/ui-tokens.css 走 app.ui_tokens_css()），/api/** 用 page.route 桩（计数，用来断言「不轮询」「隐藏后零请求」）。
VIEWS：分镜里的 9 个状态各一份后端状态（bets_mini.BetsMini.view() 的形状）。"""
from __future__ import annotations

import copy
import functools
import http.server
import json
import os
import sys
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
UI = os.path.join(ROOT, "seamstress", "ui")
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
sys.path.insert(0, ROOT)

W, H = 304, 368
THEMES = ("ink", "blue-white", "")          # 墨白 / 蓝白 / 格温
STATES = ("open", "choose", "pending", "placed", "borrow", "offline", "lost", "locked", "void")


class _H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/ui-tokens.css":
            from seamstress.app import ui_tokens_css
            b = ui_tokens_css().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.end_headers()
            self.wfile.write(b)
            return
        return super().do_GET()


def serve():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_H, directory=UI))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def launch(pw):
    kw = {"executable_path": CHROME} if os.path.exists(CHROME) else {}
    return pw.chromium.launch(**kw)


def _mk(i, pool, k, mine=0, win=0, pending=None, err=None):
    return {"id": i, "pool": pool, "k": k, "mine": mine, "win": win, "fee": 0, "pending": pending, "err": err}


def base(lang="zh", theme="ink", motion="full"):
    return {"lang": lang, "motion": motion, "theme": theme, "undo_ms": 1500, "loan_confirm": True, "closing": "", "lost": [],
            "void": None, "min": 10, "max": 300, "phase": "cs", "state": "open", "reason": "", "locked": False, "round": "cs-1",
            "balance": 1240, "loan_room": 180, "can_bet": True, "left": {},
            "markets": [_mk("dmg", 120, 2), _mk("tank", 40, 1), _mk("both", 0, 0)],
            "team": [{"name": "Sona", "in": True}, {"name": "金克丝", "in": True}, {"name": "阿木木", "in": False}], "staked": 2}


def view(state, lang="zh", theme="ink", motion="full"):
    v = base(lang, theme, motion)
    m = {x["id"]: x for x in v["markets"]}
    if state in ("placed", "borrow", "offline", "lost", "locked"):
        v["balance"] = 1190
        m["dmg"].update(pool=170, k=3, mine=50, win=57)
    if state == "pending":
        m["dmg"]["pending"] = {"add": 50, "id": 1, "borrow": False}
        v["left"] = {"dmg": 900}
    if state == "borrow":
        v["balance"] = 30
    if state == "offline":
        v.update(phase="offline", state="closed", reason="offline", can_bet=False)
    if state in ("lost", "locked"):
        v.update(phase="game", can_bet=False, closing="lost" if state == "lost" else "lock")
        if state == "lost":
            v["lost"] = [{"market": "dmg", "add": 50}]
    if state == "void":
        v.update(phase="void", state="cancelled", can_bet=False, closing="cancel", void={"dmg": 50}, balance=1240)
        for x in v["markets"]:
            x.update(pool=0, k=0, mine=0)
    return v


BORROW = {"market": "tank", "add": 50, "need": 20, "room": 180, "err": "", "win": 47, "fee": 2}
PREVIEW = {"win_if_right": 47, "fee_if_right": 2, "borrow": 0, "loan_room": 180}


class Page:
    """一个押注小窗页面。api = {名字: 返回的 data 或 callable(args)}；calls 记下每次请求（名字, 参数）。"""

    def __init__(self, browser, port, v, dpr=1, api=None, reduce=False, init=None):
        self.v = v
        self.calls: list = []
        self.api = {"bets_mini_state": lambda a: self.v, "bets_mini_stage": lambda a: {"view": self.v},
                    "bets_mini_undo": lambda a: {"undone": True, "view": self.v}, "bet_preview": PREVIEW,
                    "bets_mini_close": True, "bets_mini_full": True, "bets_mini_borrow": lambda a: {"view": self.v}}
        self.api.update(api or {})
        self.ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=dpr,
                                       reduced_motion="reduce" if reduce else "no-preference")
        self.p = self.ctx.new_page()
        self.p.route("**/api/**", self._route)
        if init:                                            # 页面脚本之前注入（例：把某个接口的回包扣住，模拟后端慢）
            self.p.add_init_script(init)
        th = v.get("theme") or ""
        self.p.goto(f"http://127.0.0.1:{port}/bets_mini.html?theme={th}")
        self.p.wait_for_function("() => window.__mini && window.__mini.state()")

    def _route(self, route):
        name = route.request.url.rsplit("/api/", 1)[1].split("?")[0]
        try:
            args = json.loads(route.request.post_data or "{}")
        except Exception:
            args = {}
        self.calls.append((name, args))
        h = self.api.get(name)
        data = h(args) if callable(h) else copy.deepcopy(h)
        if isinstance(data, dict) and "__error" in data:
            body = {"ok": False, "error": data["__error"], "extra": data.get("extra", {})}
        else:
            body = {"ok": True, "data": data}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    def settle(self):
        self.p.wait_for_function("() => document.getAnimations().every(a => a.playState !== 'running')", timeout=5000)

    def push(self, v):
        self.v = v
        self.p.evaluate("v => window.miniPush(v)", v)

    def freeze(self):
        """手动时钟：把当前全部动画暂停在 0，之后 adv(ms) 统一推进。"""
        self.p.evaluate("() => { window.__T = 0; window.__A = document.getAnimations(); window.__A.forEach(a => { a.pause(); a.currentTime = 0; }); }")

    def adv(self, ms):
        self.p.evaluate("ms => { window.__T += ms; window.__A.forEach(a => { a.currentTime = window.__T; }); }", ms)

    def finish(self):
        """把冻结的动画走完（暂停中的动画越过终点不会触发 onfinish）。"""
        self.p.evaluate("() => window.__A.forEach(a => a.finish())")

    def close(self):
        self.ctx.close()
