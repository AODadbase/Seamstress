"""R-001 更新流程：启动检查（独立线程、失败共 3 次就停）、版本号读跳转 / 退回 API、对局中不提示不安装、
下载校验、安装推迟到大厅、Windows 等旧进程退出再跑安装器、Mac 替换脚本每个失败分支都能还原旧 app。"""
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import hashlib

import pytest

from seamstress import updater


# ---------------- 版本号：先读跳转，失败退回 API ----------------
class R:
    def __init__(self, status=200, headers=None, js=None, body=b""):
        self.status_code, self.headers, self._js, self._body = status, headers or {}, js, body

    def json(self):
        return self._js

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def net(monkeypatch):
    """假 requests：calls 记下每次请求；routes 按 (方法, url) 给回应。"""
    import requests
    st = {"calls": [], "routes": {}}

    def handle(method, url, **kw):
        st["calls"].append((method, url, kw.get("allow_redirects")))
        r = st["routes"].get((method, url))
        if r is None:
            raise requests.ConnectionError("offline")
        return r() if callable(r) else r
    monkeypatch.setattr(requests, "head", lambda url, **kw: handle("HEAD", url, **kw))
    monkeypatch.setattr(requests, "get", lambda url, **kw: handle("GET", url, **kw))
    monkeypatch.delenv(updater.DEBUG_ENV, raising=False)
    return st


def plat(monkeypatch, name):
    monkeypatch.setattr(updater.sys, "platform", name)


SHA = "e" * 64


def api_release(ver, assets=None, body="notes"):
    """GitHub API 的 release JSON；assets 默认两个安装包都带 digest。"""
    if assets is None:
        assets = [{"name": n, "size": 4096, "digest": "sha256:" + SHA,
                   "browser_download_url": f"{updater.DOWNLOAD}/v{ver}/{n}"} for n in ("Seamstress-Setup.exe", "Seamstress.dmg")]
    return R(200, js={"tag_name": "v" + ver, "body": body, "html_url": f"https://github.com/AODadbase/seamstress/releases/tag/v{ver}",
                      "assets": assets})


def test_version_from_redirect_and_asset_checked(net, monkeypatch):
    plat(monkeypatch, "win32")
    net["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/AODadbase/seamstress/releases/tag/v2.2.7"})
    net["routes"][("GET", updater.API)] = api_release("2.2.7")
    exe = f"{updater.DOWNLOAD}/v2.2.7/Seamstress-Setup.exe"
    r = updater.check("2.2.6")
    assert r["newer"] and r["latest"] == "2.2.7" and r["asset"] == exe and r["size"] == 4096
    assert r["sha256"] == SHA and r["source"] == "github"                # 2.3.1：哈希来自 GitHub 的 asset digest
    assert ("HEAD", updater.PAGE, False) in net["calls"]                # 不跟随跳转：只读 Location


def test_no_update_does_not_touch_api(net, monkeypatch):
    plat(monkeypatch, "win32")
    net["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/AODadbase/seamstress/releases/tag/v2.2.6"})
    r = updater.check("2.2.6")
    assert not r["newer"] and not any(u == updater.API for _, u, _ in net["calls"])   # 没有新版就不碰 API（不占限额）


def test_same_version_does_not_probe_asset(net, monkeypatch):
    plat(monkeypatch, "darwin")
    net["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/AODadbase/seamstress/releases/tag/v2.2.6"})
    r = updater.check("2.2.6")
    assert not r["newer"] and not r.get("error")
    assert len(net["calls"]) == 1


def test_renamed_asset_falls_back_to_api(net, monkeypatch):
    plat(monkeypatch, "darwin")
    net["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/x/y/releases/tag/v3.0.0"})
    net["routes"][("HEAD", f"{updater.DOWNLOAD}/v3.0.0/Seamstress.dmg")] = R(404)
    net["routes"][("GET", updater.API)] = R(200, js={"tag_name": "v3.0.0", "body": "notes", "html_url": "https://github.com/h",
                                                    "assets": [{"name": "Seamstress-3.0.dmg", "size": 9, "digest": "sha256:" + SHA,
                                                                "browser_download_url": "https://github.com/dl/Seamstress-3.0.dmg"}]})
    r = updater.check("2.2.6")
    assert r["newer"] and r["asset"] == "https://github.com/dl/Seamstress-3.0.dmg" and r["notes"] == "notes" and r["sha256"] == SHA


def test_redirect_fails_api_used(net, monkeypatch):
    plat(monkeypatch, "win32")
    net["routes"][("HEAD", updater.PAGE)] = R(200)                     # 没跳转（例如被代理改写）
    net["routes"][("GET", updater.API)] = R(200, js={"tag_name": "v2.2.5", "assets": []})
    r = updater.check("2.2.6")
    assert not r["newer"] and not r.get("error")


def test_both_fail_reports_error(net, monkeypatch):
    plat(monkeypatch, "win32")
    r = updater.check("2.2.6")
    assert r["error"] and not r["newer"]


# ---------------- 启动检查：失败共 3 次就停，成功一次就停 ----------------
def test_startup_check_stops_after_three_failures():
    calls, got = [], []
    stop = threading.Event()
    c = updater.StartupCheck("2.2.6", got.append, stop, gap=0.01,
                             check_fn=lambda v: calls.append(v) or {"newer": False, "error": "offline"}).start()
    c.join(2)
    assert len(calls) == 3 and c.attempts == 3 and got == []
    time.sleep(0.1)
    assert len(calls) == 3                                             # 之后不再查（不做定期轮询）


def test_startup_check_stops_on_first_success():
    seq = iter([{"error": "x"}, {"newer": True, "latest": "9.9.9"}, {"error": "never"}])
    got = []
    c = updater.StartupCheck("2.2.6", got.append, threading.Event(), gap=0.01, check_fn=lambda v: next(seq)).start()
    c.join(2)
    assert c.attempts == 2 and got == [{"newer": True, "latest": "9.9.9"}]


def test_startup_check_gap_is_interruptible_by_quit():
    stop = threading.Event()
    c = updater.StartupCheck("2.2.6", lambda i: None, stop, gap=30,
                             check_fn=lambda v: {"error": "offline"}).start()
    time.sleep(0.05)
    stop.set()
    c.join(1)
    assert c.attempts == 1 and not c._t.is_alive()


def test_defaults_are_three_tries_thirty_seconds():
    assert updater.STARTUP_TRIES == 3 and updater.STARTUP_GAP == 30.0


# ---------------- 对局中 ----------------
@pytest.mark.parametrize("phase,game,busy", [
    ("Lobby", False, False), ("None", False, False), ("Matchmaking", False, False), ("EndOfGame", False, False),
    ("ChampSelect", False, True), ("GameStart", False, True), ("InProgress", False, True), ("Reconnect", False, True),
    ("None", True, True),
])
def test_busy(phase, game, busy):
    assert updater.busy({"phase": phase, "game": game}) is busy


# ---------------- 下载：大小校验；对局中下载完等回大厅再装 ----------------
def test_download_size_mismatch_is_error(net, monkeypatch, tmp_path):
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(tmp_path))
    url = "https://github.com/dl/Seamstress-Setup.exe"
    net["routes"][("GET", url)] = lambda: R(200, {"Content-Length": "100"}, body=b"x" * 60)
    inst, ready = updater.Installer(), []
    inst.start(url, "Seamstress-Setup.exe", lambda: ready.append(1), sha256=SHA)
    inst._t.join(2)
    assert inst.state["stage"] == "error" and "incomplete" in inst.state["error"] and not ready
    assert not os.path.exists(tmp_path / "seamstress-update.exe")


def test_install_waits_for_lobby(net, monkeypatch, tmp_path):
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(tmp_path))
    url = "https://github.com/dl/Seamstress-Setup.exe"
    net["routes"][("GET", url)] = lambda: R(200, {"Content-Length": "4"}, body=b"abcd")
    launched, ready = [], []
    monkeypatch.setattr(updater.Installer, "_launch", lambda self, dest, log: launched.append(dest) or True)
    in_game = {"v": True}
    real_wait = threading.Event.wait
    inst = updater.Installer()
    stop = threading.Event()
    monkeypatch.setattr(stop, "wait", lambda t=None: real_wait(stop, 0.01))
    inst.start(url, "Seamstress-Setup.exe", lambda: ready.append(1), can_apply=lambda: not in_game["v"], stop=stop,
               sha256=hashlib.sha256(b"abcd").hexdigest())
    deadline = time.time() + 2
    while inst.state["stage"] != "waiting" and time.time() < deadline:
        time.sleep(0.01)
    assert inst.state["stage"] == "waiting" and not launched and not ready   # 下载完成，但对局中不装、不退出
    in_game["v"] = False
    inst._t.join(2)
    assert inst.state["stage"] == "restarting" and launched and ready == [1]


def test_bad_url_rejected(monkeypatch):
    monkeypatch.delenv(updater.DEBUG_ENV, raising=False)
    with pytest.raises(ValueError):
        updater.Installer().start("https://evil.example/x.exe", "x.exe", lambda: None)
    with pytest.raises(ValueError):
        updater.Installer().start("file:///tmp/x.dmg", "x.dmg", lambda: None)   # 本地文件只在调试变量开着时允许


def test_debug_env_uses_local_package(monkeypatch, tmp_path):
    dmg = tmp_path / "Seamstress.dmg"
    dmg.write_bytes(b"dmg!")
    monkeypatch.setenv(updater.DEBUG_ENV, str(dmg))
    r = updater.check("2.2.6")
    assert r["newer"] and r["asset"] == "file://" + str(dmg)
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(out))
    monkeypatch.setattr(updater.Installer, "_launch", lambda self, dest, log: True)
    inst, ready = updater.Installer(), []
    assert r["sha256"] == hashlib.sha256(b"dmg!").hexdigest()
    inst.start(r["asset"], r["asset_name"], lambda: ready.append(1), sha256=r["sha256"])
    inst._t.join(2)
    assert ready == [1] and (out / "seamstress-update.dmg").read_bytes() == b"dmg!"


# ---------------- Windows：等旧进程退出，再跑 /SILENT 安装器 ----------------
def test_windows_installer_runs_directly_without_script_host():
    cmd = updater.win_command(r"C:\Users\A B\AppData\Local\Temp\seamstress-update.exe", r"C:\T\u.log")
    assert cmd[0].endswith("seamstress-update.exe")                   # 直接起安装器，不经过 powershell / cmd
    assert not any(x.lower() in ("powershell", "cmd", "cmd.exe") for x in cmd)
    assert "/SILENT" in cmd and "/VERYSILENT" not in cmd and "/CLOSEAPPLICATIONS" in cmd   # 有进度窗，不像闪退
    assert cmd[-1] == r"/LOG=C:\T\u.log"


def test_windows_installer_starts_only_after_cleanup(monkeypatch, tmp_path):
    """_launch 只登记；shutdown 清理全部做完后 launch_pending 才真正起安装器，且只起一次。"""
    plat(monkeypatch, "win32")
    started = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda cmd, **k: started.append(cmd))
    assert updater.Installer()._launch(str(tmp_path / "seamstress-update.exe"), str(tmp_path / "u.log")) is True
    assert started == []
    assert updater.launch_pending() is True and started[0][0].endswith("seamstress-update.exe")
    assert updater.launch_pending() is False and len(started) == 1


def test_shutdown_launches_installer_last():
    import inspect
    from seamstress import app as app_mod
    src = inspect.getsource(app_mod.App.shutdown)
    body = src[src.index("_hard_exit)"):]                              # 正常路径（不算超时兜底里那一处）
    assert body.rstrip().endswith("updater.launch_pending()                     # R-001：Windows 更新——清理全做完，最后一步起安装器，随后进程结束")
    assert body.index("restore_game_music") < body.index("launch_pending") and body.index("coinhub.flush") < body.index("launch_pending")


def test_iss_relaunches_after_silent_install():
    iss = open(os.path.join(os.path.dirname(__file__), "..", "packaging", "seamstress.iss"), encoding="utf-8-sig").read()
    assert 'Filename: "{app}\\Seamstress.exe"; Flags: nowait; Check: WizardSilent' in iss


# ---------------- Mac：能否原地替换 ----------------
def test_mac_app_path():
    assert updater.mac_app_path("/Applications/Seamstress.app/Contents/MacOS/Seamstress", frozen=True) == "/Applications/Seamstress.app"
    assert updater.mac_app_path("/usr/bin/python3", frozen=True) == ""
    assert updater.mac_app_path("/Applications/Seamstress.app/Contents/MacOS/Seamstress", frozen=False) == ""


# 只在 POSIX 上跑：mac_can_replace 只在 sys.platform == "darwin" 时被调用（updater._launch），测试里还用到 os.geteuid / chmod 权限位，Windows 没有
@pytest.mark.skipif(os.name != "posix", reason="Mac 原地替换的权限检查：需要 POSIX 的 os.geteuid 和权限位")
def test_mac_can_replace(tmp_path):
    app = tmp_path / "Seamstress.app"
    app.mkdir()
    assert updater.mac_can_replace(str(app))
    assert not updater.mac_can_replace("")
    assert not updater.mac_can_replace("/private/var/folders/x/AppTranslocation/ABC/d/Seamstress.app")
    assert not updater.mac_can_replace("/Volumes/Seamstress/Seamstress.app")
    if os.geteuid() != 0:                                              # root 无视权限位
        os.chmod(tmp_path, 0o555)
        try:
            assert not updater.mac_can_replace(str(app))
        finally:
            os.chmod(tmp_path, 0o755)


# ---------------- Mac 替换脚本：每个失败分支都能还原旧 app 并退回打开 dmg ----------------
STUB = """#!/bin/bash
echo "$(basename "$0") $*" >> "$STUB_LOG"
if [ -n "$FAIL" ] && [ "$(basename "$0")" = "${FAIL%%:*}" ]; then
  case "$FAIL" in *:*) [[ "$*" == ${FAIL#*:} ]] && exit 1 ;; *) exit 1 ;; esac
fi
case "$(basename "$0")" in
  hdiutil) if [ "$1" = attach ]; then mnt="${@: -2:1}"; n="${DMG_APP:-Seamstress.app}"
           [ "$NOAPP" = 1 ] || { mkdir -p "$mnt/$n/Contents"; echo new > "$mnt/$n/Contents/v"; [ "$NOPLIST" = 1 ] || touch "$mnt/$n/Contents/Info.plist"; }; fi ;;
  ditto) mkdir -p "$2"; cp -R "$1/." "$2/" ;;
  mv) exec /bin/mv "$@" ;;
esac
exit 0
"""


@pytest.fixture
def mac_env(tmp_path):
    if sys.platform == "win32" or not shutil.which("bash"):
        pytest.skip("needs bash")
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for n in ("hdiutil", "ditto", "mv", "open", "xattr"):
        p = stubs / n
        p.write_text(STUB)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    apps = tmp_path / "Applications"
    app = apps / "Seamstress.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "v").write_text("old")
    script = tmp_path / "update.sh"
    script.write_text(updater.MAC_SCRIPT)
    dmg = tmp_path / "Seamstress.dmg"
    dmg.write_bytes(b"dmg")

    def run(alive=False, **env):
        e = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "STUB_LOG": str(tmp_path / "calls.log"), **env}
        if alive:                                  # 旧进程一直不退（脚本最多等 30 秒；测试里把 sleep 换成桩）
            old = subprocess.Popen(["sleep", "60"])
        else:
            old = subprocess.Popen(["true"])
            old.wait()
        try:
            r = subprocess.run(["bash", str(script), str(old.pid), str(dmg), str(app), str(tmp_path / "u.log")],
                               env=e, timeout=60)
        finally:
            old.kill()
        calls = (tmp_path / "calls.log").read_text().splitlines() if (tmp_path / "calls.log").exists() else []
        return r.returncode, calls
    return {"run": run, "app": app, "dmg": dmg, "log": tmp_path / "u.log"}


def _version(app):
    return (app / "Contents" / "v").read_text().strip()


def test_mac_script_old_process_still_running_does_not_swap(mac_env, tmp_path):
    fast = tmp_path / "fast"
    fast.mkdir()
    (fast / "sleep").write_text("#!/bin/bash\nexit 0\n")      # 等待循环不真等 30 秒
    (fast / "sleep").chmod(0o755)
    code, calls = mac_env["run"](alive=True, PATH=f"{fast}:{tmp_path / 'stubs'}:{os.environ['PATH']}")
    assert code == 1 and _version(mac_env["app"]) == "old"
    assert not any(c.startswith("hdiutil attach") for c in calls)
    assert "fallback: still_running" in mac_env["log"].read_text()


def test_mac_script_success_replaces_and_relaunches(mac_env):
    code, calls = mac_env["run"]()
    app = mac_env["app"]
    assert code == 0 and _version(app) == "new"
    assert not os.path.exists(str(app) + ".old") and not os.path.exists(str(app) + ".new")
    assert f"open {app}" in calls and f"open {mac_env['dmg']}" not in calls
    assert any(c.startswith("hdiutil detach") for c in calls)


@pytest.mark.parametrize("fail,env", [
    ("attach", {"FAIL": "hdiutil:attach*"}),
    ("noapp", {"NOAPP": "1"}),
    ("noapp", {"DMG_APP": "Other.app"}),                  # dmg 里只有别的 app：不拷
    ("noapp", {"NOPLIST": "1"}),                          # Seamstress.app 缺 Info.plist：不是完整的 app
    ("copy", {"FAIL": "ditto"}),
    ("move_old", {"FAIL": "mv:*Seamstress.app *Seamstress.app.old"}),   # 旧 app 改名失败
    ("move_new", {"FAIL": "mv:*Seamstress.app.new *Seamstress.app"}),   # 新 app 就位失败：旧的已经改名，必须还原
])
def test_mac_script_failure_restores_old_app_and_opens_dmg(mac_env, fail, env):
    code, calls = mac_env["run"](**env)
    app = mac_env["app"]
    assert code == 1
    assert _version(app) == "old", fail                                 # 旧 app 一定还在原位
    assert not os.path.exists(str(app) + ".new") and not os.path.exists(str(app) + ".old")
    assert calls[-1] == f"open {mac_env['dmg']}"                       # 退回"打开 dmg"
    assert f"open {app}" not in calls
    assert f"fallback: {fail}" in mac_env["log"].read_text()


# ---------------- App：启动检查不等歌单同步；对局中 state 不下发、update_install 拒绝 ----------------
def _app(monkeypatch, check, tmp_path):
    from types import SimpleNamespace
    from seamstress import app as app_mod
    monkeypatch.setattr(updater, "check", check)
    a = app_mod.App.__new__(app_mod.App)
    a.cfg = SimpleNamespace(general={"auto_update": True}, moments={})
    a.quit_event = threading.Event()
    a.update_info, a.update_checker = {}, None
    a.status = {"phase": "Lobby", "game": False}
    a.installer = updater.Installer()
    monkeypatch.setattr(app_mod.App, "lib", property(lambda self: None))
    from seamstress import config as config_mod
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))      # update_pending.json 不写进仓库
    return a


def test_startup_check_does_not_wait_for_playlist_sync(monkeypatch, tmp_path):
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: {"current": v, "latest": "9.0.0", "newer": True})
    sync_gate = threading.Event()

    class Lib:
        def stale(self):
            sync_gate.wait(5)                     # 歌单同步卡住
            return False

        def refresh_stale(self, **k):
            pass
    monkeypatch.setattr(type(a), "lib", property(lambda self: Lib()))
    t = threading.Thread(target=a._background_sync, daemon=True)
    t.start()
    a._start_update_check().join(2)
    assert a.update_info.get("latest") == "9.0.0" and t.is_alive()     # 同步还没完，更新已经查到
    sync_gate.set()
    t.join(2)


def test_background_sync_no_longer_checks_updates():
    import inspect
    from seamstress import app as app_mod
    assert "updater" not in inspect.getsource(app_mod.App._background_sync)
    run = inspect.getsource(app_mod.App.run)
    assert "_start_update_check()" in run


def test_auto_update_off_skips_startup_check(monkeypatch, tmp_path):
    calls = []
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: calls.append(v) or {"newer": False})
    a.cfg.general["auto_update"] = False
    assert a._start_update_check() is None and calls == []


def test_in_game_update_hidden_and_install_refused(monkeypatch, tmp_path):
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: {"current": v, "latest": "9.0.0", "newer": True, "asset": "https://github.com/x.exe",
                                                       "sha256": SHA})
    a.update_info = {"current": "2.2.6", "latest": "9.0.0", "newer": True, "asset": "https://github.com/x.exe", "sha256": SHA}
    started = []
    monkeypatch.setattr(a.installer, "start", lambda *x, **k: started.append(x))
    a.status = {"phase": "InProgress", "game": True}
    assert a.api("update_install", {}) == {"started": False, "reason": "in_game"} and not started
    assert a.api("update_check", {})["hold"] is True
    a.status = {"phase": "Lobby", "game": False}
    assert a.api("update_install", {}) == {"started": True} and started


def test_pending_marker_goes_to_app_dir_not_repo(monkeypatch, tmp_path):
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: {"newer": False})
    a.update_info = {"current": "2.2.6", "latest": "9.0.0", "newer": True, "asset": "https://github.com/x.exe", "sha256": SHA}
    got = {}
    monkeypatch.setattr(a.installer, "start", lambda url, name, on_ready, **k: got.update(ready=on_ready))
    a.api("update_install", {})
    monkeypatch.setattr(updater.threading, "Timer", lambda *x, **k: type("T", (), {"start": lambda self: None})())
    got["ready"]()
    assert (tmp_path / updater.PENDING).exists()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert not os.path.exists(os.path.join(root, updater.PENDING))
    gi = open(os.path.join(root, ".gitignore"), encoding="utf-8").read().split()
    assert "/" + updater.PENDING in gi


def test_version_compare_is_numeric_per_segment():
    # 2.3.0 发版（PM 2026-12-19）：按数字段比较，不是字符串；次版本号进位、两位数段都要对
    v = updater._ver
    assert v("v2.3.0") > v("2.2.6") and v("2.3.0") > v("2.2.10") and v("2.10.0") > v("2.9.9")
    assert v("v2.3.0") == v("2.3.0") and not v("2.3.0") > v("2.3.0")


def test_minor_bump_is_offered_as_update(net, monkeypatch):
    plat(monkeypatch, "win32")
    net["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/AODadbase/seamstress/releases/tag/v2.3.0"})
    exe = f"{updater.DOWNLOAD}/v2.3.0/Seamstress-Setup.exe"
    net["routes"][("GET", updater.API)] = api_release("2.3.0")
    r = updater.check("2.2.6")
    assert r["newer"] and r["latest"] == "2.3.0" and r["asset"] == exe


# ---------------- 2.3.1 国内网络：GitHub 连不上 → 官方中转；所有来源校验 sha256 ----------------
RELAY = "https://relay.test"
GOOD = b"installer-bytes"
GOOD_SHA = hashlib.sha256(GOOD).hexdigest()


def relay_latest(ver="2.3.1", win=True, mac=True, sha=GOOD_SHA):
    assets = {}
    if win:
        assets["win"] = {"name": "Seamstress-Setup.exe", "size": len(GOOD), "sha256": sha}
    if mac:
        assets["mac"] = {"name": "Seamstress.dmg", "size": len(GOOD), "sha256": sha}
    return R(200, js={"version": ver, "notes": "n", "assets": assets, "repo": "AODadbase/seamstress", "age": 0})


@pytest.fixture
def relay(net, monkeypatch):
    monkeypatch.setattr(updater, "RELAY", RELAY)
    return net


def test_github_down_uses_relay(relay, monkeypatch):
    plat(monkeypatch, "win32")
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest()
    r = updater.check("2.2.6")
    assert r["newer"] and r["latest"] == "2.3.1" and r["source"] == "relay" and not r.get("error")
    assert r["asset"] == RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe" and r["sha256"] == GOOD_SHA
    assert any(u == updater.PAGE for _, u, _ in relay["calls"])            # 先试过 GitHub


def test_relay_without_hash_gives_no_asset(relay, monkeypatch):
    plat(monkeypatch, "darwin")
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest(mac=False)
    r = updater.check("2.2.6")
    assert r["newer"] and r["asset"] == "" and r["sha256"] == ""             # 没哈希：不自动装，只能手动下载


def test_relay_bad_hash_format_gives_no_asset(relay, monkeypatch):
    plat(monkeypatch, "win32")
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest(sha="XYZ")
    assert updater.check("2.2.6")["asset"] == ""


def test_github_and_relay_down_is_error(relay, monkeypatch):
    plat(monkeypatch, "win32")
    r = updater.check("2.2.6")
    assert r["error"] and not r["newer"]


def test_github_without_digest_takes_relay_hash_for_same_version(relay, monkeypatch):
    plat(monkeypatch, "win32")
    relay["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/AODadbase/seamstress/releases/tag/v2.3.1"})
    relay["routes"][("GET", updater.API)] = api_release("2.3.1", assets=[
        {"name": "Seamstress-Setup.exe", "size": 9, "browser_download_url": f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe"}])
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest()
    r = updater.check("2.2.6")
    assert r["sha256"] == GOOD_SHA and r["asset"].startswith(RELAY + "/update/dl/") and r["source"] == "relay"


def test_relay_hash_for_other_version_is_not_used(relay, monkeypatch):
    plat(monkeypatch, "win32")
    relay["routes"][("HEAD", updater.PAGE)] = R(302, {"Location": "https://github.com/AODadbase/seamstress/releases/tag/v2.3.2"})
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest("2.3.1")        # 中转缓存还是旧版本
    r = updater.check("2.2.6")
    assert r["newer"] and r["latest"] == "2.3.2" and r["asset"] == "" and r["sha256"] == ""


def test_ok_url_allows_only_relay_installer_path(relay, monkeypatch):
    plat(monkeypatch, "win32")
    assert updater._ok_url(RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe")
    for bad in (RELAY + "/update/dl/v2.3.1/Seamstress.dmg", RELAY + "/update/dl/v2.3.1/evil.exe", RELAY + "/room/abc",
                RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe?x=1", "https://relay.test.evil.com/update/dl/v2.3.1/Seamstress-Setup.exe",
                RELAY + "/update/dl/v2.3/Seamstress-Setup.exe"):
        assert not updater._ok_url(bad), bad


def test_install_requires_sha256(relay, monkeypatch):
    with pytest.raises(ValueError):
        updater.Installer().start(f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe", "Seamstress-Setup.exe", lambda: None)
    with pytest.raises(ValueError):
        updater.Installer().start(f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe", "Seamstress-Setup.exe", lambda: None, sha256="abc")


def _run_install(net, monkeypatch, tmp_path, url, sha, fallback=None):
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(tmp_path))
    launched, ready = [], []
    monkeypatch.setattr(updater.Installer, "_launch", lambda self, dest, log: launched.append(open(dest, "rb").read()) or True)
    inst = updater.Installer()
    inst.start(url, "Seamstress-Setup.exe", lambda: ready.append(1), sha256=sha, fallback=fallback)
    inst._t.join(3)
    return inst, launched, ready


def test_hash_mismatch_refuses_install(relay, monkeypatch, tmp_path):
    plat(monkeypatch, "win32")
    url = RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe"
    relay["routes"][("GET", url)] = lambda: R(200, {"Content-Length": str(len(GOOD))}, body=b"tampered-bytes!")
    fb = []
    inst, launched, ready = _run_install(relay, monkeypatch, tmp_path, url, GOOD_SHA, fallback=lambda: fb.append(1))
    assert inst.state["stage"] == "error" and "checksum" in inst.state["error"] and inst.state["code"] == "hash"
    assert not launched and not ready and not fb                                   # 哈希不符：不装，也不换来源重试
    assert not os.path.exists(tmp_path / "seamstress-update.exe")


def test_github_download_also_checked(relay, monkeypatch, tmp_path):
    url = f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe"
    relay["routes"][("GET", url)] = lambda: R(200, {"Content-Length": str(len(GOOD))}, body=GOOD)
    inst, launched, ready = _run_install(relay, monkeypatch, tmp_path, url, "0" * 64)
    assert inst.state["stage"] == "error" and not launched
    inst, launched, ready = _run_install(relay, monkeypatch, tmp_path, url, GOOD_SHA)
    assert inst.state["stage"] == "restarting" and launched == [GOOD] and ready == [1]


def test_github_download_fails_falls_back_to_relay(relay, monkeypatch, tmp_path):
    plat(monkeypatch, "win32")
    gh = f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe"                       # GitHub 没有路由 = 连不上
    dl = RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe"
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest()
    relay["routes"][("GET", dl)] = lambda: R(200, {"Content-Length": str(len(GOOD))}, body=GOOD)
    inst, launched, ready = _run_install(relay, monkeypatch, tmp_path, gh, GOOD_SHA, fallback=lambda: updater.relay_asset("2.3.1"))
    assert inst.state["stage"] == "restarting" and launched == [GOOD]
    gets = [u for m, u, _ in relay["calls"] if m == "GET"]
    assert gets == [gh, RELAY + "/update/latest", dl]                            # 哈希来自紧挨着的那次 /update/latest


def test_fallback_uses_relay_hash_not_original(relay, monkeypatch, tmp_path):
    plat(monkeypatch, "win32")
    gh = f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe"
    dl = RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe"
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest(sha="1" * 64)
    relay["routes"][("GET", dl)] = lambda: R(200, {"Content-Length": str(len(GOOD))}, body=GOOD)
    inst, launched, _ = _run_install(relay, monkeypatch, tmp_path, gh, GOOD_SHA, fallback=lambda: updater.relay_asset("2.3.1"))
    assert inst.state["stage"] == "error" and not launched                       # 中转说的哈希对不上 → 不装


def test_relay_asset_rejects_other_version(relay, monkeypatch):
    plat(monkeypatch, "win32")
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest("2.3.0")
    assert updater.relay_asset("2.3.1") is None


def test_manual_url(relay, monkeypatch):
    plat(monkeypatch, "win32")
    assert updater.manual_url({"source": "relay", "newer": True, "latest": "2.3.1"}) == RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe"
    assert updater.manual_url({"source": "github", "newer": True, "latest": "2.3.1"}, "zh") == RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe"
    assert updater.manual_url({"newer": True, "latest": ""}, "zh") == updater.SITE + "?lang=zh"           # 不知道版本号 → 下载网站
    monkeypatch.setattr(updater, "RELAY", "")
    assert updater.manual_url({"source": "relay", "newer": True, "latest": "2.3.1"}, "zh") == updater.SITE + "?lang=zh"   # 没有官方中转
    assert updater.manual_url({}, "en") == updater.SITE + "?lang=en"
    assert updater.manual_url(None, "ja") == updater.SITE + "?lang=en"


def test_install_without_hash_opens_manual_download(monkeypatch, tmp_path):
    import webbrowser
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: {"newer": False})
    a.update_info = {"current": "2.2.6", "latest": "9.0.0", "newer": True, "asset": "https://github.com/x.exe", "sha256": ""}
    opened, started = [], []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened.append(u))
    monkeypatch.setattr(a.installer, "start", lambda *x, **k: started.append(x))
    assert a.api("update_install", {}) == {"started": False, "opened": True}
    assert not started and opened == [updater.SITE + "?lang=zh"]               # 测试里没有官方中转（conftest）→ 下载网站


def test_install_passes_hash_and_relay_fallback(monkeypatch, tmp_path):
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: {"newer": False})
    a.update_info = {"current": "2.2.6", "latest": "2.3.1", "newer": True, "asset": "https://github.com/x.exe", "sha256": SHA}
    got = {}
    monkeypatch.setattr(a.installer, "start", lambda url, name, on_ready, **k: got.update(k))
    calls = []
    monkeypatch.setattr(updater, "relay_asset", lambda v: calls.append(v) or None)
    assert a.api("update_install", {}) == {"started": True}
    assert got["sha256"] == SHA and got["fallback"]() is None and calls == ["2.3.1"]


def test_update_manual_api_opens_relay_link(monkeypatch, tmp_path):
    import webbrowser
    monkeypatch.setattr(updater, "RELAY", RELAY)
    plat(monkeypatch, "win32")
    a = _app(monkeypatch, tmp_path=tmp_path, check=lambda v: {"newer": False})
    a.update_info = {"current": "2.2.6", "latest": "2.3.1", "newer": True, "source": "relay"}
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened.append(u))
    assert a.api("update_manual", {}) is True and opened == [RELAY + "/update/dl/v2.3.1/Seamstress-Setup.exe"]


def test_official_relay_is_the_default_update_relay(monkeypatch):
    from seamstress import config
    monkeypatch.setattr(updater, "RELAY", None)
    monkeypatch.setattr(config, "OFFICIAL_RELAY", "https://official.test/")
    assert updater._relay() == "https://official.test"


def test_check_failed_ui_has_manual_download():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    html = open(os.path.join(root, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    assert "api('update_manual')" in html and "'update_manual' : 'open_release'" in html


def test_github_api_without_version_falls_back_to_relay(relay, monkeypatch):
    plat(monkeypatch, "win32")
    relay["routes"][("HEAD", updater.PAGE)] = R(200)
    relay["routes"][("GET", updater.API)] = R(200, js={"message": "weird"})
    relay["routes"][("GET", RELAY + "/update/latest")] = relay_latest()
    r = updater.check("2.2.6")
    assert r["newer"] and r["source"] == "relay" and r["latest"] == "2.3.1"


def test_broken_download_leaves_no_partial_file(relay, monkeypatch, tmp_path):
    url = f"{updater.DOWNLOAD}/v2.3.1/Seamstress-Setup.exe"

    class Broken(R):
        def iter_content(self, n):
            yield b"half"
            raise ConnectionError("reset")
    relay["routes"][("GET", url)] = lambda: Broken(200, {"Content-Length": "100"})
    inst, launched, _ = _run_install(relay, monkeypatch, tmp_path, url, GOOD_SHA)
    assert inst.state["stage"] == "error" and not launched
    assert not os.path.exists(tmp_path / "seamstress-update.exe")
