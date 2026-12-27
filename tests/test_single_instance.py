"""连点桌面快捷方式只能留下一个 Seamstress：系统级单实例锁 + 让已在运行的那个把窗口叫出来。"""
import json
import os
import socket
import subprocess
import sys
import textwrap
import types
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from seamstress import app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows 用命名互斥量，这里测文件锁那一支")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    """锁文件和端口都换成这个测试自己的，不碰开发机上真在跑的 Seamstress。"""
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(app, "PORT", _free_port())
    monkeypatch.setattr(app, "_instance_handle", None)
    # 等满后的"卡死"提示：Mac 上 osascript 的 alert 会一直等人点（CI 上就是永远卡住），日志会写进 ~/Music
    monkeypatch.setattr(app, "_message_box", lambda *a: None)
    monkeypatch.setattr(app, "_crash_report", lambda *a, **k: "")
    yield tmp_path
    h = app._instance_handle
    if h not in (None, False) and hasattr(h, "close"):
        h.close()


class _FakeSeamstress:
    """假的"已在运行的 Seamstress"：只实现 /api/ping 和 /api/show。"""

    def __init__(self, port: int, show_result=True):
        self.shows = 0
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._json({"app": app.APP_NAME})

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                me.shows += 1
                self._json({"ok": True, "data": show_result})

        self.srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@posix_only
def test_first_claims_second_waits_then_gives_up(isolated):
    assert app.claim_instance(wait=0) is True               # 第一个：抢到锁、端口上没人 → 启动
    first = app._instance_handle
    app._instance_handle = None
    t = time.monotonic()
    assert app.claim_instance(wait=0.6, poll=0.05) is False  # 第二个：锁被占、也叫不出窗口 → 等一会儿后放弃，不开第二个
    assert time.monotonic() - t >= 0.5
    first.close()


@posix_only
def test_second_brings_existing_window_forward(isolated):
    held = app._try_instance_lock()
    assert held not in (None, False)
    fake = _FakeSeamstress(app.PORT)
    try:
        t = time.monotonic()
        assert app.claim_instance(wait=5) is False
        assert fake.shows == 1                                 # 叫过一次窗口
        assert time.monotonic() - t < 2                        # 叫出来就立刻退，不干等
    finally:
        fake.close()
        held.close()


@posix_only
def test_takes_over_when_old_instance_exits(isolated):
    """老的正在退出（比如更新重启）：/api/show 返回 False → 新的继续等，锁一放开就接手启动。"""
    held = app._try_instance_lock()
    fake = _FakeSeamstress(app.PORT, show_result=False)
    threading.Timer(0.4, lambda: (fake.close(), held.close())).start()
    assert app.claim_instance(wait=5, poll=0.05) is True
    assert app._instance_handle not in (None, False)


@posix_only
def test_lock_released_when_process_dies(isolated):
    """锁跟着进程走：上一个进程崩了 / 被杀了，不会留下死锁。"""
    code = textwrap.dedent("""
        import sys, time
        from seamstress import app
        h = app._try_instance_lock()
        print("held" if h not in (None, False) else "no", flush=True)
        time.sleep(30)
    """)
    env = dict(os.environ, TMPDIR=str(isolated), PYTHONPATH=ROOT)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env, cwd=ROOT)
    try:
        assert p.stdout.readline().strip() == "held"
        assert app._try_instance_lock() is None
        p.kill()
        p.wait(5)
        h = app._try_instance_lock()
        assert h not in (None, False)
        h.close()
    finally:
        if p.poll() is None:
            p.kill()


@posix_only
def test_rapid_launches_only_one_wins(isolated):
    """模拟连点 6 下快捷方式：6 个进程几乎同时启动，只有一个能往下走。"""
    code = textwrap.dedent("""
        import time
        from seamstress import app
        app._message_box = lambda *a: None          # 别弹真的提示框（Mac CI 上会一直卡住）
        app._crash_report = lambda *a, **k: ""
        ok = app.claim_instance(wait=1.5, poll=0.05)
        print("RUN" if ok else "EXIT", flush=True)
        if ok:
            time.sleep(3)          # 模拟"还在加载、端口没开"的那段时间：一直攥着锁
    """)
    env = dict(os.environ, TMPDIR=str(isolated), PYTHONPATH=ROOT)
    procs = [subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env, cwd=ROOT)
             for _ in range(6)]
    outs = [p.communicate(timeout=30)[0].strip() for p in procs]
    assert outs.count("RUN") == 1, outs
    assert outs.count("EXIT") == 5, outs


class _Win:
    def __init__(self):
        self.calls = []
        self._top = False

    def restore(self):
        self.calls.append("restore")

    def show(self):
        self.calls.append("show")

    @property
    def on_top(self):
        return self._top

    @on_top.setter
    def on_top(self, v):
        self.calls.append(f"on_top={v}")
        self._top = v


def _bare_app(**kw):
    a = app.App.__new__(app.App)
    a.quit_event = threading.Event()
    a.window_ok = False
    a.cfg = types.SimpleNamespace(moments={}, general={})
    pid = app.players.current(a.cfg.general)
    a.libs = {pid: object()}
    opened = []
    a.open_app_window = lambda: opened.append(1)
    for k, v in kw.items():
        setattr(a, k, v)
    return a, opened


def test_show_raises_existing_window():
    w = _Win()
    a, opened = _bare_app(window=w, window_ok=True)
    assert a.api("show", {}) is True
    assert w.calls == ["restore", "show", "on_top=True", "on_top=False"]
    assert not opened


def test_show_while_window_starting_opens_nothing_extra():
    """以前：窗口还没出来时再点一下，会另开一个 Edge/Chrome 应用窗口 —— 也是"多个 Seamstress"的来源。"""
    a, opened = _bare_app()                      # run() 还没建好窗口
    assert a.api("show", {}) is True
    a.window = _Win()                            # 窗口建了、还没显示
    assert a.api("show", {}) is True
    assert not opened


def test_show_in_browser_mode_reopens_closed_app_window():
    a, opened = _bare_app(browser_mode=True, app_proc=None)
    assert a.api("show", {}) is True
    assert opened == [1]


def test_show_refused_while_quitting():
    w = _Win()
    a, opened = _bare_app(window=w, window_ok=True)
    a.quit_event.set()
    assert a.api("show", {}) is False
    assert not w.calls and not opened


@posix_only
def test_stuck_old_instance_shows_dialog_and_logs(isolated, monkeypatch):
    """老进程卡死（攥着锁、叫不应）：等满后不能静默退出 —— 写一条日志 + 弹系统提示框，告诉用户去结束它。"""
    held = app._try_instance_lock()
    boxes, logs = [], []
    monkeypatch.setattr(app, "_message_box", lambda title, msg: boxes.append((title, msg)))
    monkeypatch.setattr(app, "_crash_report", lambda text, name="crash.log": logs.append((name, text)) or "")
    monkeypatch.setattr(app, "_ui_lang", lambda: "zh")
    try:
        assert app.claim_instance(wait=0.3, poll=0.05) is False
    finally:
        held.close()
    assert len(boxes) == 1 and len(logs) == 1
    assert logs[0][0] == "launch.log"
    title, msg = boxes[0]
    assert "没有响应" in msg and app.STUCK_TOOL.get(sys.platform, app.STUCK_TOOL["win32"])["zh"] in msg and "{tool}" not in msg


def test_no_dialog_when_existing_window_comes_up(isolated, monkeypatch):
    boxes = []
    monkeypatch.setattr(app, "_message_box", lambda *a: boxes.append(a))
    monkeypatch.setattr(app, "_try_instance_lock", lambda: None)
    monkeypatch.setattr(app, "_ping_show", lambda timeout=1.0: True)
    assert app.claim_instance(wait=5) is False
    assert not boxes


def test_stuck_message_all_languages():
    for plat, tools in app.STUCK_TOOL.items():
        for lang in ("zh", "en", "es", "ja", "ko"):
            title, body = app.STUCK_MSG[lang]
            text = body.format(tool=tools[lang])
            assert title and "Seamstress" in text and tools[lang] in text


def test_ui_lang_reads_settings_without_writing(tmp_path, monkeypatch):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"language": "ja"}), encoding="utf-8")
    monkeypatch.setattr(app.config_mod, "settings_path", lambda: str(p))
    before = p.read_bytes()
    assert app._ui_lang() == "ja"
    assert p.read_bytes() == before


@pytest.mark.skipif(sys.platform != "win32", reason="命名互斥量只在 Windows 上有")
def test_windows_mutex(monkeypatch):
    """Windows 分支：同名互斥量第二次拿 → None（已有一个在跑）；第一个关掉后能重新拿到。"""
    import ctypes
    monkeypatch.setattr(app, "LOCK_NAME", f"Local\\Seamstress-Test-{os.getpid()}")
    h1 = app._try_instance_lock()
    assert h1 not in (None, False)
    assert app._try_instance_lock() is None
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h1))
    h2 = app._try_instance_lock()
    assert h2 not in (None, False)
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h2))


class _Proc:
    def __init__(self, alive=True):
        self.alive, self.terminated = alive, False

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.terminated, self.alive = True, False


def test_window_shows_after_fallback_closes_browser_window(monkeypatch):
    """2.3.0：连点时进程抢 CPU，窗口超过 15 秒 → 兜底开了 Edge 小窗，随后独立窗口也出来 = 两个 Seamstress。
    现在独立窗口一出来就关掉兜底小窗。"""
    killed = []
    monkeypatch.setattr(app, "kill_fallback_browser", lambda proc: killed.append(proc) or 3)
    a, _ = _bare_app(window_ok=True, browser_mode=True, app_proc=_Proc(), just_updated=None)
    a._drop_fallback_window()
    assert killed == [a.app_proc] and a.browser_mode is False


def test_drop_fallback_without_browser_window_is_noop(monkeypatch):
    monkeypatch.setattr(app, "kill_fallback_browser", lambda proc: (_ for _ in ()).throw(AssertionError("不该关")))
    a, _ = _bare_app(window_ok=True)
    a._drop_fallback_window()                    # 没开过兜底：什么都不做、不报错


def test_update_toast_seen_in_fallback_is_shown_again(monkeypatch):
    """兜底小窗把"已更新到 vX"看掉了、随后被关：独立窗口还要再提示一次，不能丢。"""
    monkeypatch.setattr(app, "kill_fallback_browser", lambda proc: 1)
    a, _ = _bare_app(browser_mode=True, window_ok=False, just_updated={"ver": "2.3.1"})
    assert a.api("update_seen", {}) is True and a.just_updated is None
    a.app_proc = _Proc()
    a.window_ok = True
    a._drop_fallback_window()
    assert a.just_updated == {"ver": "2.3.1"}


@posix_only
def test_kill_fallback_browser_gets_children_and_handed_off_windows(tmp_path):
    """真进程：我们起的"浏览器"带一个子进程，另有一个不是我们起的、但用同一个专用 --user-data-dir 的进程
    （浏览器把窗口交给了同目录的旧实例）→ 全部关掉；用别的目录的（用户自己的浏览器）不碰。"""
    prof = str(tmp_path / "window")
    other = str(tmp_path / "user-browser")
    sleeper = "import time; time.sleep(60)"
    spawn_child = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{sleeper!r}]); time.sleep(60)"
    ours = subprocess.Popen([sys.executable, "-c", spawn_child, f"--user-data-dir={prof}"])
    handed = subprocess.Popen([sys.executable, "-c", sleeper, f"--user-data-dir={prof}"])
    users = subprocess.Popen([sys.executable, "-c", sleeper, f"--user-data-dir={other}"])
    import psutil
    try:
        deadline = time.time() + 5
        while not psutil.Process(ours.pid).children() and time.time() < deadline:
            time.sleep(0.05)
        kid = psutil.Process(ours.pid).children()[0]
        assert app.kill_fallback_browser(ours, prof) == 3
        for p in (ours, handed):
            assert p.wait(5) is not None
        assert not kid.is_running() or kid.status() == psutil.STATUS_ZOMBIE
        assert users.poll() is None                    # 用户自己的浏览器不碰
    finally:
        for p in (ours, handed, users):
            if p.poll() is None:
                p.kill()


def test_stuck_dialog_mentions_admin_when_access_denied(isolated, monkeypatch):
    boxes = []
    monkeypatch.setattr(app, "_message_box", lambda t, m: boxes.append(m))
    monkeypatch.setattr(app, "_ui_lang", lambda: "zh")
    monkeypatch.setattr(app, "_lock_denied", True)
    app._stuck_instance(20)
    assert "管理员" in boxes[0]
    monkeypatch.setattr(app, "_lock_denied", False)
    app._stuck_instance(20)
    assert "管理员" not in boxes[1]
    for lang in ("zh", "en", "es", "ja", "ko"):
        assert app.STUCK_ADMIN[lang]


def test_no_fallback_once_window_is_up():
    a = app.App.__new__(app.App)
    a.window_ok = True
    a.url = "http://127.0.0.1:1/"
    a._app_browser = lambda: (_ for _ in ()).throw(AssertionError("不该再开浏览器窗口"))
    a.open_app_window()


def test_bind_server_waits_for_port_then_takes_it():
    """更新重启：旧进程还没放端口的那一小段，新进程等它放开再绑固定端口，而不是直接退到随机端口。"""
    port = _free_port()
    old = app.bind_server(BaseHTTPRequestHandler, port, wait=0)
    assert old.server_address[1] == port
    threading.Timer(0.4, old.server_close).start()
    new = app.bind_server(BaseHTTPRequestHandler, port, wait=3, poll=0.05)
    try:
        assert new.server_address[1] == port
    finally:
        new.server_close()


def test_bind_server_falls_back_to_random_port():
    port = _free_port()
    old = app.bind_server(BaseHTTPRequestHandler, port, wait=0)
    try:
        new = app.bind_server(BaseHTTPRequestHandler, port, wait=0.3, poll=0.05)
        assert new.server_address[1] not in (port, 0)       # 第二个进程绑不上同一个端口（Windows 上靠 SO_EXCLUSIVEADDRUSE）
        new.server_close()
    finally:
        old.server_close()


class _Fn:
    """像 ctypes 函数一样能设 restype / argtypes。"""
    def __init__(self, ret):
        self.ret = ret

    def __call__(self, *a):
        return self.ret


class _FakeK32:
    def __init__(self, err):
        self.err = err
        self.CreateMutexW = _Fn(None)                          # NULL：互斥量建不出来
        self.CloseHandle = _Fn(1)


@pytest.mark.parametrize("err,expect", [(5, None), (2, "filelock")])
def test_mutex_failure_paths(monkeypatch, err, expect):
    """ACCESS_DENIED（有一个以管理员身份在跑）→ 算已在运行；其他失败 → 退到第二道锁（文件锁），不再只靠端口。"""
    import ctypes
    k32 = _FakeK32(err)
    monkeypatch.setattr(app.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: k32, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: err, raising=False)
    monkeypatch.setattr(app, "_win_file_lock", lambda: "filelock")
    monkeypatch.setattr(app, "_lock_denied", False)
    monkeypatch.setattr(app, "_lock_errors", [])
    if not hasattr(ctypes, "wintypes") and sys.platform != "win32":
        pytest.importorskip("ctypes.wintypes")
    assert app._try_instance_lock() == expect
    assert app._lock_denied is (err == 5)


@pytest.mark.skipif(sys.platform != "win32", reason="msvcrt 文件锁只在 Windows 上有")
def test_windows_file_lock(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    f1 = app._win_file_lock()
    assert f1 not in (None, False)
    assert app._win_file_lock() is None
    f1.close()
    f2 = app._win_file_lock()
    assert f2 not in (None, False)
    f2.close()


def test_window_appears_while_fallback_is_launching(monkeypatch):
    """竞态：看门狗过了 window_ok 检查，Popen 期间独立窗口出来了 → Popen 之后再查一次，把刚开的小窗关掉。"""
    import subprocess as sp
    a = app.App.__new__(app.App)
    a.window_ok = False
    a.url = "http://127.0.0.1:1/"
    a.just_updated = None
    a.quit_event = threading.Event()
    a._app_browser = lambda: "edge.exe"
    proc = _Proc()
    proc.pid = 0

    def fake_popen(args):
        a.window_ok = True                       # 窗口恰好在这一刻出现
        return proc
    monkeypatch.setattr(sp, "Popen", fake_popen)
    monkeypatch.setattr(app.os, "makedirs", lambda *x, **k: None)
    killed = []
    monkeypatch.setattr(app, "kill_fallback_browser", lambda p: killed.append(p) or 1)
    a.open_app_window()
    assert killed == [proc] and a.browser_mode is False


def test_baseline2_mac_ui_language_reads_apple_languages_and_caches(monkeypatch):
    """基线 bug #2：macOS 界面语言读 AppleLanguages 第一项（不是区域格式 AppleLocale）；进程内只读一次。"""
    calls = []

    class R:
        stdout = '(\n    "zh-Hans-CN",\n    "en-CN"\n)\n'

    def run(cmd, **kw):
        calls.append(cmd)
        return R()
    monkeypatch.setattr(app.sys, "platform", "darwin")
    monkeypatch.setattr(app.subprocess, "run", run)
    monkeypatch.setattr(app, "_SYS_LANG", None)
    assert app._sys_lang() == "zh" and app._sys_lang() == "zh"
    assert len(calls) == 1 and calls[0][-1] == "AppleLanguages"
    R.stdout = '(\n    "fr-FR"\n)\n'
    monkeypatch.setattr(app, "_SYS_LANG", None)
    assert app._sys_lang() == ""
