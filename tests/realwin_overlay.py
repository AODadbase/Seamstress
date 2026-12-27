"""真窗口探针（不是测试文件；tests/test_realwin_overlay.py 在 CI 的 Windows / Mac 上用子进程跑它）：
用真 pywebview（Windows = WebView2，Mac = WKWebView）建一个真正的赛后小窗（overlay.Overlay，和产品同一套建窗参数），量页面可见区。

2026-12-27 病因就是这么抓到的：Windows 上请求 436×308，可见区只有 420×269。这里依次量：
1. 弹出后（尺寸自检跑完）可见区 = 请求的大小；
2. 记住的大小（600×420）弹出也一样对；
3. 拖右下角 +100 / +60、拖左上角 −40 / −30（Overlay.resize_begin / move / end，和页面热区调的是同一组方法），可见区跟着变、记住大小；
4. 往小拖到底停在下限 MIN_SIZE。
SEAMSTRESS_REALWIN_NOFIX=1：关掉修复（不补设大小、不自检）——用来证明「修复前这个测试是红的」。
输出：最后一行 `REALWIN {...json...}`；退出码 0 = 全对。"""
from __future__ import annotations

import http.server
import json
import os
import sys
import threading
import time
import types

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import webview  # noqa: E402

from seamstress import miniwin as M  # noqa: E402
from seamstress import overlay as OV  # noqa: E402

TOL = 1.5
NOFIX = os.environ.get("SEAMSTRESS_REALWIN_NOFIX") == "1"


def serve():
    ui = os.path.join(ROOT, "seamstress", "ui")

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=ui, **k)

        def log_message(self, *a):
            pass

        def do_POST(self):                         # /api/**：页面拿不到数据就空等（只量窗口，不看内容）
            self.send_response(503)
            self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def main():
    srv, port = serve()
    g = {"language": "zh", "overlay": True}
    app = types.SimpleNamespace(cfg=types.SimpleNamespace(general=g), url=f"http://127.0.0.1:{port}/", window_ok=True,
                                browser_mode=False, postgame=None)
    OV.config_mod.save_settings = lambda cfg, d, m=None: cfg.general.update(d)
    M.config_mod.save_settings = lambda cfg, d, m=None: cfg.general.update(d)
    if NOFIX:
        M.MiniWindow._win_restore = lambda self, win, w, h: None
        OV.Overlay.FIT = False
    out: dict = {"platform": sys.platform, "nofix": NOFIX, "steps": []}
    ok = [True]

    def check(name, got, want):
        good = got is not None and abs(got[0] - want[0]) <= TOL and abs(got[1] - want[1]) <= TOL
        out["steps"].append({"step": name, "want": list(want), "got": got, "ok": good})
        print(f"REALWIN step {name}: want {want} got {got} -> {'ok' if good else 'BAD'}", flush=True)
        ok[0] &= good

    def measure(win, settle=1.0):
        time.sleep(settle)
        for _ in range(40):
            r = M.MiniWindow._measure(win)
            if r:
                return r
            time.sleep(0.25)
        return None

    def run(host):
        try:
            ov = OV.Overlay(app)
            ov.fit_wait = 0.8
            # 1. 默认大小
            assert ov.show(None, 120, preview=True), "建窗口失败"
            win = ov.win
            if not NOFIX:
                for _ in range(80):
                    if ov.fit is not None and (ov.fit.get("fixed") is not None or not M.short_of(ov.fit["got"], ov.fit["want"])):
                        break
                    time.sleep(0.25)
                out["fit"] = ov.fit
            check("default", measure(win), OV.BASE)
            nr = ov._native_rect()
            out["native"] = [list(nr[0].__dict__.values()), list(nr[1].__dict__.values()) if nr[1] else None, nr[2]] if nr else None
            # 3. 拖右下角 / 左上角（和页面热区调的同一组方法；dx / dy 是 CSS px）
            got = measure(win, 0.2) or list(OV.BASE)
            if ov.resize_begin("se", got[0], got[1]):
                for i in range(1, 11):
                    ov.resize_move(10 * i, 6 * i)
                    time.sleep(0.03)
                ov.resize_end()
                check("drag-se", measure(win), (OV.BASE[0] + 100, OV.BASE[1] + 60))
                got = measure(win, 0.2) or got
                ov.resize_begin("nw", got[0], got[1])
                ov.resize_move(-40, -30)
                ov.resize_end()
                check("drag-nw", measure(win), (OV.BASE[0] + 140, OV.BASE[1] + 90))
                got = measure(win, 0.2) or got
                ov.resize_begin("se", got[0], got[1])
                ov.resize_move(-2000, -2000)
                ov.resize_end()
                check("drag-min", measure(win), OV.MIN_SIZE)
                out["saved"] = [g.get("overlay_w"), g.get("overlay_h")]
            else:
                check("drag-begin", None, (0, 0))
            ov.hide()
            time.sleep(0.5)
            # 2. 记住的大小重新弹出
            g.update(overlay_w=600, overlay_h=420)
            assert ov.show(None, 120, preview=True)
            win = ov.win
            if not NOFIX:
                for _ in range(80):
                    if ov.fit is not None and (ov.fit.get("fixed") is not None or not M.short_of(ov.fit["got"], ov.fit["want"])):
                        break
                    time.sleep(0.25)
            check("remembered", measure(win), (600, 420))
            ov.hide()
        except Exception as e:                       # noqa: BLE001
            out["error"] = repr(e)
            ok[0] = False
        finally:
            out["ok"] = ok[0]
            print("REALWIN " + json.dumps(out, default=str), flush=True)
            try:
                host.destroy()
            except Exception:
                pass

    host = webview.create_window("Seamstress realwin host", html="<p>host</p>", width=200, height=120, x=0, y=0, hidden=True)
    t = threading.Timer(150, lambda: os._exit(3))
    t.daemon = True
    t.start()
    webview.start(run, (host,))
    srv.shutdown()
    os._exit(0 if out.get("ok") else 1)


if __name__ == "__main__":
    main()
