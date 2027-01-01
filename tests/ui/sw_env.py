"""U4 针织成就页的浏览器测试环境（不是测试文件）：真实 seamstress/ui/index.html + 真实 HallOfFame 接口。

/api/ach_* / hall_of_fame / hof_game 走 seamstress.app.ach_api / HallOfFame（"接真接口"，gate U3 → U4 条件 8），
其余接口用桩（F.2 的做法）。hof 由调用方建好传进来；`stub` 可以按接口名覆盖返回（错误、延迟、夹具）。
"""
import json
import os
import socket
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
UI = os.path.join(ROOT, "seamstress", "ui")
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from seamstress.app import ach_api, envelope  # noqa: E402
from seamstress.version import APP_VERSION  # noqa: E402

GROUPS = [("client", ["lobby", "champ_select"]), ("rift", ["rift", "dragon"]), ("result", ["victory", "defeat"])]
MOMENTS = [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "", "ref": "", "label": "",
                                   "count": 0, "tarot": None} for i in ids]} for g, ids in GROUPS]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def serve():
    port = free_port()
    p = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", UI],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), .2).close()
            break
        except OSError:
            time.sleep(.05)
    return p, port


def launch(pw, gc=False, args=()):
    """gc=True：带 --expose-gc 启动，页面里的 gc() 真正做一次完整回收（量堆的测试要用，否则测到的是还没回收的垃圾）。args：另加的 Chromium 启动参数。"""
    kw = {"executable_path": CHROME} if os.path.exists(CHROME) else {}
    a = (["--js-flags=--expose-gc"] if gc else []) + list(args)
    if a:
        kw["args"] = a
    return pw.chromium.launch(**kw)


def big_hof(path=None, games=300, n_champs=170, seed=5, cycle=False):
    """N=170，打 games 局（我 + 4 个队友、随机英雄；cycle=True 时依次轮换全部英雄 → 英雄成就全部可见、专属开封）；一个英雄开封 + 彩蛋、一个已触发的手写隐藏（同 test_api_ach 的夹具）。"""
    import random
    import tempfile
    import hof_fixtures as F
    from seamstress import achgen as A
    from seamstress import champs as C
    from seamstress.postgame import HallOfFame
    cat = A.synthetic_champs(n_champs)
    h = HallOfFame(path or os.path.join(tempfile.mkdtemp(), "hall_of_fame.json"), champs=cat)
    h._save = lambda: None
    rnd = random.Random(seed)
    pool = [F.report(10 + i, seed=i, win=i % 3 != 0, party=("sona", "jinx"), kills=40, me_penta=int(i == 3)) for i in range(12)]
    for i in range(games):
        rep = pool[i % len(pool)]
        rep.game_id, rep.t, rep.new_party = 1000 + i, F.ts(2026, 1, 1, 12) + i * 3000, []
        for p in rep.players:
            p.unlocked, p.new_hidden = [], []
            if p.mine:
                p.champion_id = 1 + i % n_champs if cycle else rnd.choice((1, 2, 3, 7, 8, 9, 13, 14, 15, 20))
        h.record(rep)
    me = next(st for st in h.data["players"].values() if st.get("me"))
    for b in C.GENERIC_IDS[:6]:
        me["ach"].setdefault(f"{b}@1", {"t": 1700000000, "game": 0})
    me["ach"]["cs_secret@1"] = {"t": 1700000500, "game": 1290}
    me["ach"]["hx_pi"] = {"t": 1700000600, "game": 1295}
    return h


class Page:
    """一个浏览器页面。motion = full | lite | off；lang = zh | en。calls 记录每次接口调用（名字、参数）。"""

    def __init__(self, browser, port, hof, w=1440, h=900, motion="full", lang="zh", stub=None, dpr=1, manual=False, page="music", init=None, init_js=None):
        self.ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr)
        if init_js:                               # 页面第一行脚本之前就生效的测试钩子（比如 __flowHold：载入期间那一个 rAF 不按真实时间推音浪）
            self.ctx.add_init_script(init_js)
        self.p = self.ctx.new_page()
        self.hof, self.stub, self.errs, self.calls = hof, dict(stub or {}), [], []
        self.p.on("pageerror", lambda e: self.errs.append(str(e)))
        S = {"general": {"language": lang, "player_confirmed": True, "motion_level": motion, "platform": "linux", "nav_page": page},
             "moments": {}, "groups": [], "players": [], "version": APP_VERSION}   # 2.2 fix：设置底栏显示真实版本
        self.S = S
        if init:                                  # 改设置要在页面打开之前：页面第一次读 settings 就得是最终值（见 fx_env.page）
            init(S)

        def route(r):
            name = r.request.url.split("/api/")[1].split("?")[0]
            a = json.loads(r.request.post_data or "{}")
            self.calls.append((name, a))
            if name in self.stub:
                v = self.stub[name]
                body = v(a) if callable(v) else v
            elif name == "settings_get":
                body = {"ok": True, "data": S}
            elif name == "settings_save":
                S["general"].update(a.get("general") or {})
                body = {"ok": True, "data": S}
            elif name == "settings_patch":            # 2.2 fix：设置页自动保存按键落盘
                ks = str(a.get("path") or "").split(".")
                o = S
                for k in ks[:-1]:
                    o = o.setdefault(k, {})
                o[ks[-1]] = a.get("value")
                body = {"ok": True, "data": S}
            elif name == "moments":
                body = {"ok": True, "data": MOMENTS}
            elif name.startswith("ach_"):
                body = envelope(ach_api, self.hof, name, a)
            elif name == "hall_of_fame":
                body = envelope(self.hof.to_json)
            elif name == "hof_game":
                body = envelope(self.hof.game, a.get("id"))
            elif name == "fame_view":
                body = {"ok": True, "data": {"catalog": [], "counts": {"owned": 0, "unlocked": 0, "total": 104}}}
            else:
                body = {"ok": False, "error": "stub"}
            if body is None:                      # 调用方要求挂起（加载中状态）
                return
            r.fulfill(status=200, content_type="application/json", body=json.dumps(body, ensure_ascii=False))
        self.p.route("**/api/**", route)
        self.p.goto(f"http://127.0.0.1:{port}/index.html")
        self.p.wait_for_function("() => window.NAV && window.MO && MO.D && document.querySelectorAll('.card').length > 0")
        self.p.evaluate("""() => { document.getElementById('splash')?.remove(); document.documentElement.classList.remove('boot'); document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on'));
                                   document.querySelector('#wizard')?.remove(); }""")
        if manual:
            self.p.evaluate("() => { window.__moManual = true; }")
        # WS1：.boot 撤掉后（共享时钟已冻结）界面才开始画；等字体（Seamstress Chalk 等）就绪、再过两帧，量顶栏 / 布局的测试不赶在换字体那一刻
        self.p.evaluate("() => document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))")

    def js(self, code, arg=None):
        return self.p.evaluate(code, arg)

    def adv(self, ms, step=16):
        self.js("([a, b]) => __moAdv(a, b)", [ms, step])

    def text(self):
        return self.js("() => document.body.innerText")

    def close(self):
        errs = self.errs
        self.ctx.close()
        assert not errs, errs
