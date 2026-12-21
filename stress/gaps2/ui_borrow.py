"""gaps2 / 界面层：押注小窗「借入并押」一次确认发几次 bets_mini_borrow（reviewer 3.2 / 6.4；对抗测试 B1 的触发条件）。

和 stress/ui、adversary 的区别：后端不是 page.route 桩（sync playwright 的 route 回调里 sleep 会把整个客户端卡住，
第二下输入要等第一次请求回了才发得出去，延迟实验会失真），而是**同源的真 HTTP 线程服务器**：/api/* 在服务器线程里
按设定延迟回，浏览器输入和后端延迟互不阻塞。输入时刻在页面里用 performance.now() 记（keydown / pointerdown），间隔是浏览器里量到的。

每次试验（固定种子随机抽）：
  - 模式：dblclick（playwright 原生双击）、click2（两次真鼠标点击，间隔 gap）、enter2（焦点在「借入并押」上连按两下回车，间隔 gap）
  - 后端 bets_mini_borrow 延迟 delay ∈ [50, 500] ms 均匀；gap：click2 ∈ [60, 250] ms（人手双击），enter2 ∈ [0, 200] ms
  - 流程：页面加载（余额 30）→ 点 tank 的「50」筹码 → 后端回借币确认 → 等焦点落到「借入并押」→ 两下输入 → 等 delay+700ms
  - 记：bets_mini_borrow 请求数（服务器侧计数）、之后误发的 bets_mini_stage 数（第二下落到确认框收起后的筹码上）
不变量（reviewer 要求）：一次用户确认 = 一次 bets_mini_borrow。

用法（仓库根目录）：python3 stress/gaps2/ui_borrow.py --seed 7 --n 600 --json out.json
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import random
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "ui"))
sys.path.insert(0, ROOT)
import mini_env as E  # noqa: E402

INIT = r"""(() => {
  window.__inp = [];
  const rec = e => window.__inp.push([e.type, e.key || e.button, performance.now()]);
  addEventListener('keydown', rec, true); addEventListener('pointerdown', rec, true);
})();"""


class Backend:
    def __init__(self):
        self.lock = threading.Lock()
        self.delay = 0.0
        self.reset()

    def reset(self):
        with self.lock:
            self.calls = []                  # (name, args, t_recv, t_sent)
            self.borrowed = False

    def handle(self, name, args):
        t0 = time.monotonic()
        if name == "bets_mini_borrow":
            time.sleep(self.delay)
            with self.lock:
                self.borrowed = True
            v = E.view("placed")
            v["balance"] = 0
            v["markets"][1].update(mine=50, pool=90, k=2)
            data = {"view": v}
        elif name == "bets_mini_stage":
            with self.lock:
                done = self.borrowed
            v = E.view("borrow")
            data = {"view": v} if done else {"borrow": dict(E.BORROW), "view": v}
        elif name == "bets_mini_state":
            data = E.view("borrow")
        elif name == "bet_preview":
            data = dict(E.PREVIEW)
        elif name == "bets_mini_undo":
            data = {"undone": True, "view": E.view("borrow")}
        else:
            data = True
        with self.lock:
            self.calls.append((name, args, t0, time.monotonic()))
        return {"ok": True, "data": data}


def serve(be: Backend):
    class H(E._H):
        def do_POST(self):
            name = self.path.split("/api/", 1)[-1].split("?")[0]
            n = int(self.headers.get("Content-Length") or 0)
            try:
                args = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                args = {}
            body = json.dumps(be.handle(name, args)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=E.UI))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def trial(p, port, be, mode, delay, gap_ms):
    be.reset()
    be.delay = delay
    p.goto(f"http://127.0.0.1:{port}/bets_mini.html?theme=ink")
    p.wait_for_function("() => window.__mini && window.__mini.state()")
    p.wait_for_function("() => document.getAnimations().every(a => a.playState !== 'running')", timeout=5000)
    p.locator('.m[data-id="tank"] .c').nth(1).click()
    p.wait_for_selector(".m.big .go", state="visible")
    p.wait_for_function("() => document.activeElement && document.activeElement.classList.contains('go')", timeout=3000)
    p.evaluate("() => { window.__inp = []; }")
    bb = p.locator(".m.big .go").bounding_box()
    x, y = bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2
    t_in = time.monotonic()
    if mode == "dblclick":
        p.mouse.dblclick(x, y)
    elif mode == "click2":
        p.mouse.click(x, y)
        time.sleep(gap_ms / 1000)
        p.mouse.click(x, y)
    else:
        p.keyboard.press("Enter")
        time.sleep(gap_ms / 1000)
        p.keyboard.press("Enter")
    p.wait_for_timeout(int(delay * 1000) + 700)
    inp = p.evaluate("() => window.__inp")
    with be.lock:
        calls = list(be.calls)
    nb = sum(1 for c in calls if c[0] == "bets_mini_borrow")
    first_b = next((c for c in calls if c[0] == "bets_mini_borrow"), None)
    stage_after = sum(1 for c in calls if c[0] == "bets_mini_stage" and first_b and c[2] >= first_b[2])
    downs = [t for (ty, k, t) in inp if (ty == "pointerdown" and mode != "enter2") or (ty == "keydown" and k == "Enter")]
    gap_real = round(downs[1] - downs[0], 1) if len(downs) >= 2 else None
    resp_ms = round((first_b[3] - first_b[2]) * 1000, 1) if first_b else None
    return {"mode": mode, "delay_ms": round(delay * 1000), "gap_set_ms": gap_ms, "gap_ms": gap_real, "n_inputs": len(downs),
            "borrow_reqs": nb, "stage_after": stage_after, "srv_ms": resp_ms, "t_in": round(t_in, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--n", type=int, default=600)
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    from playwright.sync_api import sync_playwright
    rng = random.Random(args.seed)
    be = Backend()
    srv, port = serve(be)
    rows = []
    t0 = time.time()
    with sync_playwright() as pw:
        b = E.launch(pw)
        ctx = b.new_context(viewport={"width": E.W, "height": E.H})
        ctx.add_init_script(INIT)
        p = ctx.new_page()
        errs = []
        p.on("pageerror", lambda e: errs.append(str(e)))
        for i in range(args.n):
            mode = rng.choice(["dblclick", "click2", "click2", "enter2", "enter2"])
            delay = rng.uniform(0.05, 0.5)
            gap = 0 if mode == "dblclick" else (rng.randint(60, 250) if mode == "click2" else rng.randint(0, 200))
            try:
                r = trial(p, port, be, mode, delay, gap)
            except Exception as e:                      # noqa: BLE001
                r = {"mode": mode, "delay_ms": round(delay * 1000), "gap_set_ms": gap, "error": f"{type(e).__name__}: {e}"[:300]}
            r["i"] = i
            rows.append(r)
            if i % 50 == 0:
                print(f"  {i}/{args.n} {time.time() - t0:.0f}s {r}", flush=True)
        ctx.close()
        b.close()
    srv.shutdown()
    el = time.time() - t0
    ok = [r for r in rows if "error" in r]
    print(f"用时 {el:.0f}s；试验 {len(rows)}；出错 {len(ok)}；pageerror {len(errs)} {errs[:2]}")
    summarize(rows)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"seed": args.seed, "n": args.n, "secs": round(el), "pageerrors": errs[:20], "rows": rows}, f,
                      ensure_ascii=False, indent=0)
    bad = sum(1 for r in rows if r.get("borrow_reqs", 0) > 1)
    print(f"不变量「一次确认 = 一次 bets_mini_borrow」：违反 {bad}/{len(rows)}")
    return 1 if bad else 0


def summarize(rows):
    rows = [r for r in rows if "error" not in r]
    print("\n按模式 × 后端延迟：触发（≥2 次 borrow 请求）/ 试验数")
    dbk = [(50, 100), (100, 150), (150, 200), (200, 300), (300, 400), (400, 501)]
    print("模式       " + "".join(f"{a}-{b}ms".rjust(12) for a, b in dbk) + "      合计")
    for mode in ("dblclick", "click2", "enter2"):
        line, tot, totn = [], 0, 0
        for a, b in dbk:
            sel = [r for r in rows if r["mode"] == mode and a <= r["delay_ms"] < b]
            k = sum(1 for r in sel if r["borrow_reqs"] >= 2)
            tot, totn = tot + k, totn + len(sel)
            line.append(f"{k}/{len(sel)}".rjust(12))
        print(f"{mode:<10} " + "".join(line) + f"   {tot}/{totn} ({100 * tot / max(1, totn):.0f}%)")
    print("\n按「实测输入间隔 < 后端延迟」分组（click2 + enter2）：")
    for mode in ("click2", "enter2"):
        sel = [r for r in rows if r["mode"] == mode and r["gap_ms"] is not None]
        lt = [r for r in sel if r["gap_ms"] < r["delay_ms"]]
        ge = [r for r in sel if r["gap_ms"] >= r["delay_ms"]]
        f = lambda s: f"{sum(1 for r in s if r['borrow_reqs'] >= 2)}/{len(s)}"   # noqa: E731
        print(f"  {mode}: 间隔 < 延迟 → 触发 {f(lt)}；间隔 ≥ 延迟 → 触发 {f(ge)}")
        near = [r for r in sel if abs(r["gap_ms"] - r["delay_ms"]) < 25]
        print(f"         |间隔 − 延迟| < 25ms 的边界样本 {len(near)} 个，触发 {sum(1 for r in near if r['borrow_reqs'] >= 2)}")
    print("\n人手双击节奏（click2，间隔 100–150ms）按延迟：")
    for a, b in dbk:
        sel = [r for r in rows if r["mode"] == "click2" and r["gap_ms"] is not None and 100 <= r["gap_ms"] <= 150 and a <= r["delay_ms"] < b]
        print(f"  {a}-{b}ms: {sum(1 for r in sel if r['borrow_reqs'] >= 2)}/{len(sel)}")
    sa = sum(r["stage_after"] for r in rows)
    print(f"\n第二下落到筹码上、误发 bets_mini_stage：{sa} 次（{sum(1 for r in rows if r['stage_after'])} 次试验）")
    print("borrow 请求数分布：", {k: sum(1 for r in rows if r["borrow_reqs"] == k) for k in sorted({r["borrow_reqs"] for r in rows})})


if __name__ == "__main__":
    sys.exit(main())
