"""程序入口：后台识别 + 音频线程 + 本地网页界面。

界面是 seamstress/ui/index.html，由本机 127.0.0.1 上的小服务器提供。
装了 pywebview 时显示在独立窗口里（像普通 App），否则自动用默认浏览器打开。
"""
from __future__ import annotations

import collections
import json
import logging
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config as config_mod
from . import netease
from .audio import AudioEngine
from .director import Director
from .riot import Watcher

log = logging.getLogger("seamstress")

APP_NAME = "Seamstress"
APP_VERSION = "1.0.7"
PORT = 47231          # 固定端口：用来防止重复打开，也让 Pengu 插件能检测到程序是否在运行

GROUPS = [
    ("客户端", ["lobby", "matchmaking", "champ_select"]),
    ("峡谷", ["rift"]),
    ("资源争夺", ["first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
    ("团战时刻", ["last_alive", "ally_wipe", "enemy_wipe", "pentakill"]),
    ("对局结算", ["victory", "defeat"]),
]


def ui_dir() -> str:
    return os.path.join(config_mod.resource_dir(), "seamstress", "ui")


def open_path(p: str):
    if sys.platform == "darwin":
        subprocess.run(["open", p])
    else:
        os.startfile(p)  # type: ignore[attr-defined]


class LogBuffer(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines: collections.deque = collections.deque(maxlen=300)
        self.seq = 0
        self.buf_lock = threading.Lock()   # 注意：不能叫 self.lock，那是 logging 自己的锁，覆盖了会死锁

    def emit(self, record):
        with self.buf_lock:
            self.seq += 1
            self.lines.append((self.seq, self.format(record)))

    def since(self, n: int):
        with self.buf_lock:
            return self.seq, [t for s, t in self.lines if s > n]


class App:
    def __init__(self):
        self.cfg = config_mod.load()
        self.status = {"lcu": False, "phase": "None", "game": False}
        self.logs = LogBuffer()
        self.quit_event = threading.Event()
        self.window_ok = False
        self._setup_logging()
        self.engine = AudioEngine(self.cfg, on_finished=lambda mid: self.director.on_finished(mid))
        self.director = Director(self.cfg, self.engine)
        self.watcher = Watcher(self.cfg, self.director.on_phase, self.director.on_moment,
                               lambda d: self.status.update(d), self.director.on_loaded)

    def _setup_logging(self):
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        self.logs.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        root.addHandler(self.logs)
        path = os.path.join(config_mod.app_dir(), "seamstress.log")
        try:
            fh = logging.FileHandler(path, encoding="utf-8")
        except OSError:
            alt = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")
            os.makedirs(alt, exist_ok=True)
            path = os.path.join(alt, "seamstress.log")
            fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
        fh.setLevel(logging.INFO)
        root.addHandler(fh)
        self.log_path = path
        log.info("===== Seamstress %s 启动（%s，%s）=====", APP_VERSION, sys.platform, sys.executable)
        log.info("日志文件：%s", path)

    # ---------- 界面调用的接口 ----------
    def _moment_json(self, m) -> dict:
        path = self.cfg.resolve_path(m.music)
        local = bool(path and os.path.isdir(path) and any(
            os.path.splitext(f)[1].lower() in (".mp3", ".ogg", ".wav", ".flac") for f in os.listdir(path)))
        return {"id": m.id, "name": m.name, "enabled": m.enabled, "local": local,
                "type": m.netease_type, "nid": m.netease_id, "track": m.netease_name}

    def api(self, name: str, a: dict):
        mom = self.cfg.moments
        if name == "state":
            cur = self.engine.current_id
            seq, lines = self.logs.since(int(a.get("since", 0)))
            info = self.engine.tracker._cache or {}
            w = self.engine.waiting
            return {**self.status, "playing": cur, "playing_name": mom[cur].name if cur in mom else "",
                    "track": mom[cur].netease_name if cur in mom else "",
                    "level": round(self.engine.level, 3) if cur else 0,
                    "bpm": round(60 / info["period"]) if info.get("period") and info.get("confidence", 0) >= 1.6 else 0,
                    "waiting": mom[w[0].id].name if w else "",
                    "seq": seq, "logs": lines}
        if name == "moments":
            return [{"group": g, "items": [self._moment_json(mom[i]) for i in ids]} for g, ids in GROUPS]
        if name == "test":
            self.director.test(a["id"])
            return True
        if name == "stop":
            self.director.stop()
            return True
        if name == "search":
            return netease.search(a.get("q", ""), a.get("kind", "song"))
        if name == "set":
            m = mom[a["id"]]
            m.netease_type, m.netease_id, m.netease_name = a["type"], str(a["nid"]), a.get("track", "")
            m.netease_dur = int(a.get("dur") or 0)
            config_mod.save_link(m)
            log.info("【%s】换成 %s", m.name, m.netease_name or m.netease_id)
            return self._moment_json(m)
        if name == "set_url":
            parsed = netease.parse_link(a.get("url", ""))
            if not parsed:
                raise ValueError("看不懂这个链接，请在网易云里用“分享 > 复制链接”")
            m = mom[a["id"]]
            m.netease_type, m.netease_id = parsed
            m.netease_name = netease.lookup_name(*parsed)
            m.netease_dur = netease.song_duration(parsed[1]) if parsed[0] == "song" else 0
            config_mod.save_link(m)
            log.info("【%s】换成 %s", m.name, m.netease_name or m.netease_id)
            return self._moment_json(m)
        if name == "clear":
            m = mom[a["id"]]
            m.netease_type = m.netease_id = m.netease_name = ""
            config_mod.save_link(m)
            return self._moment_json(m)
        if name == "reset":
            try:
                os.remove(config_mod.links_path())
            except FileNotFoundError:
                pass
            config_mod.apply_links(mom)
            threading.Thread(target=self._prefetch_durations, daemon=True).start()
            log.info("已恢复全部赛事预设曲目")
            return True
        if name == "open_music":
            d = os.path.join(config_mod.app_dir(), "music")
            os.makedirs(d, exist_ok=True)
            open_path(d)
            return True
        if name == "show":
            w = getattr(self, "window", None)
            if w and getattr(self, "window_ok", False):
                try:
                    w.restore()
                    w.show()
                    return True
                except Exception:
                    pass
            # 没有可用的窗口：重新打开独立窗口
            proc = getattr(self, "app_proc", None)
            if proc is None or proc.poll() is not None:
                self.open_app_window()
            return True
        if name == "diag":
            from . import riot
            lines = [f"Seamstress {APP_VERSION}  ({sys.platform}, Python {sys.version.split()[0]})",
                     f"程序位置：{sys.executable}",
                     f"日志文件：{os.path.join(config_mod.app_dir(), 'seamstress.log')}",
                     f"窗口：{'独立窗口' if self.window_ok else '浏览器/应用模式'}"]
            lines += riot.diagnose(self.cfg.general.get("league_path", ""))
            if sys.platform == "win32":
                try:
                    import winreg
                    winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "orpheus").Close()
                    lines.append("网易云 orpheus:// 链接：已注册")
                except Exception:
                    lines.append("网易云 orpheus:// 链接：没有注册（网易云音乐客户端可能没装）")
            for l in lines:
                log.info("[诊断] %s", l)
            return lines
        if name == "quit":
            self.quit_event.set()
            proc = getattr(self, "app_proc", None)
            if proc is not None and proc.poll() is None:
                threading.Timer(0.5, proc.terminate).start()
            w = getattr(self, "window", None)
            if w and self.window_ok:
                try:
                    w.destroy()
                except Exception:
                    pass
            return True
        if name == "open_config":
            open_path(self.cfg.path)
            return True
        raise KeyError(name)

    # ---------- 本地网页服务器 ----------
    def make_server(self) -> ThreadingHTTPServer:
        app = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code: int, body: bytes, ctype: str):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/api/ping"):
                    # 给 Pengu 插件检测用：只返回程序名，允许跨域读取
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(json.dumps({"app": APP_NAME}).encode())
                    return
                rel = self.path.split("?")[0].lstrip("/") or "index.html"
                root = ui_dir()
                full = os.path.normpath(os.path.join(root, rel))
                if not full.startswith(root) or not os.path.isfile(full):
                    return self._send(404, b"not found", "text/plain")
                ctype = {"html": "text/html; charset=utf-8", "css": "text/css", "js": "application/javascript",
                         "svg": "image/svg+xml", "png": "image/png"}.get(full.rsplit(".", 1)[-1],
                                                                          "application/octet-stream")
                with open(full, "rb") as f:
                    self._send(200, f.read(), ctype)

            def do_POST(self):
                if not self.path.startswith("/api/"):
                    return self._send(404, b"", "text/plain")
                # 只接受本程序自己页面发来的请求
                origin = self.headers.get("Origin")
                if origin and origin != f"http://127.0.0.1:{self.server.server_address[1]}":
                    return self._send(403, b"", "text/plain")
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    args = json.loads(self.rfile.read(n) or b"{}")
                    res = {"ok": True, "data": app.api(self.path[5:], args)}
                except Exception as e:
                    res = {"ok": False, "error": str(e)}
                self._send(200, json.dumps(res, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        try:
            return ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        except OSError:
            return ThreadingHTTPServer(("127.0.0.1", 0), Handler)

    def _prefetch_durations(self):
        """事件歌要“放完整首”，所以先查好每首网易云歌曲的时长。"""
        for m in self.cfg.moments.values():
            if m.netease_type == "song" and m.netease_id and not m.netease_dur:
                m.netease_dur = netease.song_duration(m.netease_id)

    def shutdown(self):
        self.director.shutdown()
        self.watcher.restore_game_music()
        self.watcher.stop()
        self.engine.shutdown()
        self.engine.join(timeout=3)

    def _app_browser(self):
        """找一个支持 --app 独立窗口模式的浏览器（Edge 在 Windows 10/11 上自带）。"""
        cands = []
        if sys.platform == "win32":
            for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
                if base:
                    cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                              os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
        elif sys.platform == "darwin":
            cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                      "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        return next((c for c in cands if os.path.exists(c)), None)

    def open_app_window(self):
        import subprocess, webbrowser
        exe = self._app_browser()
        if not exe:
            webbrowser.open(self.url)
            return
        prof = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress", "window")
        os.makedirs(prof, exist_ok=True)
        args = [exe, f"--app={self.url}", f"--user-data-dir={prof}", "--window-size=1180,860",
                "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
        try:
            self.app_proc = subprocess.Popen(args)
            log.info("界面已在独立窗口中打开（%s）", os.path.basename(exe))
        except Exception as e:
            log.warning("打开独立窗口失败（%s），改用默认浏览器", e)
            webbrowser.open(self.url)
            return
        def _wait():
            # 用户关掉这个窗口 = 退出 Seamstress
            self.app_proc.wait()
            if not self.window_ok and not self.quit_event.is_set():
                self.quit_event.set()
                try:
                    self.shutdown()
                finally:
                    os._exit(0)
        threading.Thread(target=_wait, daemon=True).start()

    def run(self):
        self.engine.start()
        self.director.start()
        self.watcher.start()
        threading.Thread(target=self._prefetch_durations, daemon=True).start()
        server = self.make_server()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        self.url = url
        self.window_ok = False
        log.info("已启动。打开英雄联盟客户端即可，程序会自动识别关键节点。")
        try:
            import webview
        except Exception as e:
            log.warning("窗口组件不可用（%s），改用浏览器显示界面", e)
            webview = None
        if webview:
            try:
                self.window = webview.create_window("Seamstress", url, width=1180, height=860,
                                                    min_size=(960, 680), background_color="#0D1430")
                def _shown():
                    self.window_ok = True
                try:
                    self.window.events.shown += _shown
                    self.window.events.loaded += _shown
                except Exception:
                    self.window_ok = True
                def _watchdog():
                    # 15 秒内窗口还没出来（WebView2 卡住等情况），先用浏览器顶上
                    if not self.quit_event.wait(15) and not self.window_ok:
                        log.warning("窗口 15 秒内没有出现，改用独立浏览器窗口显示界面")
                        self.browser_mode = True
                        self.open_app_window()
                threading.Thread(target=_watchdog, daemon=True).start()
                webview.start()
                try:
                    log.info("窗口组件：%s", getattr(webview, "renderer", "?") or "?")
                except Exception:
                    pass
                if self.window_ok:
                    # 用户关掉了窗口 = 退出
                    try:
                        self.shutdown()
                    except Exception:
                        log.exception("退出时出错")
                    return
                log.warning("窗口没能显示出来，改用浏览器显示界面")
            except Exception:
                log.exception("窗口启动失败，改用浏览器显示界面")
        # 没有可用窗口：用 Edge / Chrome 的“应用模式”开一个独立窗口；再不行才用默认浏览器
        self.browser_mode = True
        if not getattr(self, "app_proc", None):
            self.open_app_window()
        try:
            self.quit_event.wait()
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown()


def already_running() -> bool:
    """如果已经有一个 Seamstress 在运行，就把它的窗口叫到前面，自己退出。"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=1) as r:
            if json.loads(r.read()).get("app") != APP_NAME:
                return False
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/show", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=1).read()
        return True
    except Exception:
        return False


def register_url_scheme():
    """Windows：注册 seamstress:// 链接，Pengu 插件靠它唤起本程序（只写当前用户的注册表）。"""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        import winreg
        cmd = f'"{sys.executable}" "%1"'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\seamstress") as k:
            winreg.SetValueEx(k, None, 0, winreg.REG_SZ, "URL:Seamstress")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\seamstress\shell\open\command") as k:
            winreg.SetValueEx(k, None, 0, winreg.REG_SZ, cmd)
    except Exception as e:
        log.debug("注册 seamstress:// 失败：%s", e)


def _crash_report(exc_text: str) -> str:
    """把错误写进日志文件，返回文件路径。"""
    path = ""
    for d in (os.path.join(os.path.expanduser("~"), "Music", "Seamstress"),
              os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")):
        try:
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "crash.log")
            with open(path, "a", encoding="utf-8") as f:
                import time
                f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{exc_text}\n")
            break
        except Exception:
            continue
    return path


def _error_dialog(msg: str):
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, "Seamstress 启动失败", 0x10)
        elif sys.platform == "darwin":
            import subprocess
            subprocess.run(["osascript", "-e", f'display alert "Seamstress 启动失败" message {json.dumps(msg)}'])
    except Exception:
        pass


def main():
    if sys.platform not in ("win32", "darwin"):
        print("本程序只支持 Windows 和 macOS。")
        return
    # 无控制台的 exe 里 stdout/stderr 是 None，有些库往里写东西会直接崩
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    try:
        import faulthandler
        d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Seamstress")
        os.makedirs(d, exist_ok=True)
        faulthandler.enable(open(os.path.join(d, "fault.log"), "a"))
    except Exception:
        pass
    try:
        if already_running():
            return
        register_url_scheme()
        App().run()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        text = traceback.format_exc()
        path = _crash_report(text)
        last = text.strip().splitlines()[-1] if text.strip() else "未知错误"
        _error_dialog(f"{last}\n\n详细信息已保存到：\n{path}\n\n请把这个文件发给 Claude。")
