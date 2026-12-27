"""真机 / CI 探针：用和小窗一样的参数建 pywebview 窗口，量页面实际可见区（innerWidth / innerHeight）和原生窗口大小。
python tools/probe_miniwin.py  → 打印一行 JSON 一组参数。不碰设置、不连客户端。"""
import json
import sys
import threading

import webview

HTML = "<html><body style='margin:0;background:#123'>probe</body></html>"
W, H = 436, 308
CASES = [
    dict(resizable=False, frameless=True, easy_drag=True, on_top=True, focus=False, transparent=True, background_color="#000000", shadow=False),
    dict(resizable=True, frameless=True, easy_drag=True, on_top=True, focus=False, transparent=True, background_color="#000000", shadow=False),
    dict(resizable=False, frameless=False),
]
out = []


def native_info(win):
    n = win.native
    d = {}
    try:
        if sys.platform == "win32":
            d.update(size=[n.Size.Width, n.Size.Height], client=[n.ClientSize.Width, n.ClientSize.Height],
                     border=str(n.FormBorderStyle))
            from ctypes import windll
            d["dpi_window"] = windll.user32.GetDpiForWindow(n.Handle.ToInt32())
            d["dpi_system"] = windll.user32.GetDpiForSystem()
        elif sys.platform == "darwin":
            f = n.frame(); c = n.contentView().frame()
            d.update(frame=[f.size.width, f.size.height], content=[c.size.width, c.size.height], scale=n.backingScaleFactor())
    except Exception as e:
        d["err"] = repr(e)
    return d


def run(wins):
    import time
    for i, w in enumerate(wins):
        for _ in range(100):
            try:
                r = w.evaluate_js("[innerWidth, innerHeight, devicePixelRatio, document.documentElement.clientWidth, document.documentElement.clientHeight]")
                if r:
                    break
            except Exception:
                pass
            time.sleep(0.2)
        time.sleep(0.5)
        r = w.evaluate_js("[innerWidth, innerHeight, devicePixelRatio, document.documentElement.clientWidth, document.documentElement.clientHeight]")
        rec = {"case": i, "kw": {k: v for k, v in CASES[i].items() if k in ("resizable", "frameless", "transparent")},
               "want": [W, H], "inner": r, "native": native_info(w)}
        out.append(rec)
        print("PROBE " + json.dumps(rec), flush=True)
    # 试一下 resize 后的可见区
    try:
        wins[0].resize(W + 100, H + 80)
        time.sleep(1.0)
        r = wins[0].evaluate_js("[innerWidth, innerHeight]")
        print("PROBE " + json.dumps({"after_resize_to": [W + 100, H + 80], "inner": r, "native": native_info(wins[0])}), flush=True)
    except Exception as e:
        print("PROBE resize err " + repr(e), flush=True)
    for w in wins:
        w.destroy()


if __name__ == "__main__":
    wins = [webview.create_window(f"probe{i}", html=HTML, width=W, height=H, x=40 + i * 500, y=40, **kw) for i, kw in enumerate(CASES)]
    t = threading.Timer(60, lambda: [w.destroy() for w in wins])
    t.daemon = True
    t.start()
    webview.start(run, (wins,))
    print("PROBE_DONE " + json.dumps(out), flush=True)
