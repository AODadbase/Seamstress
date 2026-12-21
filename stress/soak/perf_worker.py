"""第 4 层的工作进程（被 perf.py 以独立进程调起；SEAMSTRESS_ROOT 决定测哪个版本的代码，PYTHONPATH 隔离）。

    SEAMSTRESS_ROOT=/home/user/seamstress-233 python -I stress/soak/perf_worker.py startup
    ... postgame --n 6 / firstframe --n 5

输出一行 `RESULT {json}`。同一份脚本、同一份输入数据（r210_sim 固定种子）喂给两个版本。
"""
from __future__ import annotations

import json
import os
import sys
import time

T_PROC = time.perf_counter()
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ["SEAMSTRESS_ROOT"]
# -I 模式下 sys.path 不含脚本目录：只放沙箱目录 + 被测版本根目录 + 被测版本的 tests（r210_sim / mock_relay）
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), HERE]
for k in [m for m in sys.modules if m == "seamstress" or m.startswith("seamstress.")]:
    del sys.modules[k]


def out(d):
    try:
        import seamstress
        from seamstress.version import APP_VERSION
        d["_code"] = {"file": seamstress.__file__, "version": APP_VERSION}
    except Exception as e:
        d["_code"] = {"err": repr(e)}
    sys.stdout.write("\nRESULT " + json.dumps(d, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def startup():
    """启动到可用：import seamstress.app → App() → make_server → 第一次 POST /api/state 拿到 ok。外部依赖全部 mock（沙箱）。"""
    import sandbox as S
    sb = S.Sandbox(relay=False, bob=False, prefix="ss-perf-start-")
    sb._patch_only = True
    t0 = time.perf_counter()
    from seamstress import app as A            # noqa: F401（沙箱 _patch 前已 import config；这里是 app 本体）
    t_imp = time.perf_counter()
    sb._patch()
    a = A.App()
    t_init = time.perf_counter()
    import threading
    import urllib.request
    srv = a.make_server()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/api/state"
    req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = json.loads(r.read())
    t_api = time.perf_counter()
    ok = bool(body.get("ok"))
    srv.shutdown()
    out({"ok": ok, "import_ms": (t_imp - t0) * 1000, "init_ms": (t_init - t_imp) * 1000,
         "first_api_ms": (t_api - t_init) * 1000, "total_ms": (t_api - t0) * 1000,
         "proc_to_ready_ms": (t_api - T_PROC) * 1000, "err": "" if ok else str(body)[:200]})


GAMES = (("CLASSIC", 11), ("ARAM", 12), ("CHERRY", 13))


def _inputs():
    import sandbox as S
    from seamstress import matchdata
    ins = []
    for mode, seed in GAMES:
        gid = 7_900_000_000 + seed
        g = S.make_game(seed, mode, gid)
        w = S.World()
        w.phase, w.eog_ready, w.game, w.gid, w.mode = "EndOfGame", True, g, gid, mode

        class L:
            def get(self, path):
                st, obj = w.route("GET", path)
                if st >= 400:
                    raise KeyError(path)
                return obj
        pus = [p["puuid"] for t in g["eog"]["teams"] for p in t["players"]]
        live = matchdata.fetch_lcu(L(), gid, pus, wait=lambda s: None, mode=mode,
                                   queue_id={"CLASSIC": 420, "ARAM": 450, "CHERRY": 1700}[mode])
        live.update(events=S.live_events(g), players=[], party={"puuids": [S.PU["Me"], S.PU["Bob"]]})
        ins.append((mode, g["eog"], live))
    return ins


def postgame(n: int):
    """战报生成：PostGame.handle（解析 + 评分 + 称号 + 记名人堂）、overlay.build_report（赛后小窗出图）、
    postgame.card_bundle（Discord 整卡出图）。每局一个新的名人堂文件。第 1 次 = 冷（进程内第一次画图）。"""
    import copy
    import tempfile
    import sandbox as S
    S.Net.install()
    from seamstress import config, overlay, postgame as P
    cfg = config.load(os.path.join(ROOT, "config.toml"))
    cfg.general.update(language="zh", opgg_ref=False, discord_report=False, commentary_provider="template")
    ins = _inputs()
    res = {m: {"handle": [], "overlay": [], "card": []} for m, *_ in ins}
    d = tempfile.mkdtemp(prefix="ss-perf-pg-")
    k = 0
    for it in range(n):
        for mode, eog, live in ins:
            k += 1
            pg = P.PostGame(cfg, os.path.join(d, f"hof{k}.json"))
            e = copy.deepcopy(eog)
            t0 = time.perf_counter()
            rep = pg.handle(e, {}, copy.deepcopy(live))
            t1 = time.perf_counter()
            rp = overlay.build_report(rep, "zh", True, None)
            t2 = time.perf_counter()
            P.card_bundle(rep, "zh", cfg.general)
            t3 = time.perf_counter()
            r = res[mode]
            r["handle"].append((t1 - t0) * 1000)
            r["overlay"].append((t2 - t1) * 1000)
            r["card"].append((t3 - t2) * 1000)
            if rp is None:
                r.setdefault("overlay_none", 0)
                r["overlay_none"] = r["overlay_none"] + 1
    out(res)


def firstframe(n: int, page: str):
    """赛后小窗 / 押注小窗首帧：真 App 的本机服务（真 /api），headless chromium 打开页面。
    overlay.html：从 goto 到页面把战报图解码完、开始进场（boot() 里 enter() 之后第一次 setInterval(poll, 1000)）；
    同时记 first-contentful-paint。bets_mini.html：到 window.__mini.state() 可用。"""
    import sandbox as S
    sb = S.Sandbox(relay=page == "bets_mini.html", bob=page == "bets_mini.html", prefix="ss-perf-ff-")
    a = sb.boot()
    w = sb.world
    if page == "overlay.html":
        from seamstress import overlay
        mode, eog, live = _inputs()[0]
        rep = a.postgame.handle(eog, {}, live)
        rp = overlay.build_report(rep, "zh", True, None)
        a.overlay.show(rp, 120)
    else:
        sb.set_phase("Lobby", 3)
        sb.wait(lambda: len(a.party.proto2_peers()) >= 2, 10)
        w.gid, w.mode = 7_910_000_001, "CLASSIC"
        w.game = S.make_game(5, "CLASSIC", w.gid)
        sb.set_phase("ChampSelect", 2)
        sb.wait(lambda: a.bets_mini.win is not None, 8)
    from playwright.sync_api import sync_playwright
    chrome = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
    hook = """(() => { window.__ff = null; const si = window.setInterval;
      window.setInterval = function(fn, ms, ...r) { if (ms === 1000 && window.__ff === null) window.__ff = performance.now(); return si.call(this, fn, ms, ...r); }; })();"""
    times, fcp = [], []
    with sync_playwright() as pw:
        br = pw.chromium.launch(**({"executable_path": chrome} if os.path.exists(chrome) else {}))
        for i in range(n):
            ctx = br.new_context(viewport={"width": 420, "height": 640})
            p = ctx.new_page()
            p.add_init_script(hook)
            url = a.url + page + "?theme="
            t0 = time.perf_counter()
            p.goto(url)
            if page == "overlay.html":
                p.wait_for_function("() => window.__ff !== null", timeout=20000)
                ff = p.evaluate("() => window.__ff")
            else:
                p.wait_for_function("() => window.__mini && window.__mini.state()", timeout=20000)
                ff = p.evaluate("() => performance.now()")
            wall = (time.perf_counter() - t0) * 1000
            p.wait_for_timeout(500)
            f = p.evaluate("() => (performance.getEntriesByName('first-contentful-paint')[0] || {}).startTime || null")
            times.append(ff)
            fcp.append(f)
            ctx.close()
        br.close()
    out({"page": page, "ready_ms": times, "fcp_ms": fcp})
    sb.stop()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("what")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--page", default="overlay.html")
    x = ap.parse_args()
    if x.what == "startup":
        startup()
    elif x.what == "postgame":
        postgame(x.n)
    elif x.what == "firstframe":
        firstframe(x.n, x.page)
    os._exit(0)
