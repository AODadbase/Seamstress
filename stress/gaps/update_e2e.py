"""自动更新整条路径：旧版（默认 2.3.3 的 updater）对着假 GitHub / 假官方中转上的 2.4.0 发版，
走 检查 → 比较版本 → 下载（截断 / 断线 / 哈希不符 / GitHub 不通改走中转）→ 生成安装与重启命令 → 新版首次启动读旧存档。

真网络层：本机起一个 HTTP 服务（ThreadingHTTPServer），把 requests 的 HTTPAdapter 换成「改写 URL 到本机」的子类——
updater 里的 URL 校验（_ok_url）、跳转、流式下载、Content-Length、哈希都按原样走；不打真网。
真正执行安装器 / 重启进程在容器里做不到：Windows 只核对命令行，Mac 的替换脚本用桩命令（hdiutil / ditto / open / xattr）在 bash 里真跑。

    python3 -I stress/gaps/update_e2e.py                     # 旧端 = 2.3.3（STRESS_SRC 默认 /home/user/seamstress-233）
    STRESS_SRC=/tmp/gaps/src240 python3 -I stress/gaps/update_e2e.py --no-mac-script   # 对照：2.4.0 自己的 updater
退出码 0 = 全部断言成立。
"""
from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types

SRC = os.environ.get("STRESS_SRC", "/home/user/seamstress-233")
SRC_240 = os.environ.get("STRESS_SRC_240", "/tmp/gaps/src240")
WORK = os.environ.get("GAPS_WORK", "/tmp/gaps/update")
SEED = int(os.environ.get("SEED", "240"))
sys.path.insert(0, SRC)
import requests  # noqa: E402
import requests.adapters  # noqa: E402
import requests.sessions  # noqa: E402
from seamstress import updater as U  # noqa: E402
from seamstress import version as V  # noqa: E402

FAILS: list = []
NOTES: list = []
N_ASSERT = [0]
RELAY = "https://relay.seamstress.test"
REPO = U.REPO
NEW = os.environ.get("NEW_VER", "2.4.0")      # 对照跑（旧端 = 2.4.0）时设 2.4.1：2.4.0 能不能继续往后升


def check(cond, msg):
    N_ASSERT[0] += 1
    if not cond:
        FAILS.append(msg)
        print("  FAIL:", msg, flush=True)
    return bool(cond)


def note(msg):
    NOTES.append(msg)
    print("  NOTE:", msg, flush=True)


# ====================================================================== 假发版
rng = random.Random(SEED)
BLOBS = {"Seamstress-Setup.exe": bytes(rng.getrandbits(8) for _ in range(3 * 1024 * 1024 + 17)),
         "Seamstress.dmg": bytes(rng.getrandbits(8) for _ in range(4 * 1024 * 1024 + 5)),
         "Seamstress-Windows-portable.zip": b"PK\x03\x04" + b"z" * 50000,
         "Seamstress-Pengu-Plugin.zip": b"PK\x03\x04" + b"p" * 5000}
SHA = {k: hashlib.sha256(v).hexdigest() for k, v in BLOBS.items()}


class Cfg:
    """服务端 / 网络行为（每个用例改）。"""
    def __init__(self):
        self.reset()

    def reset(self):
        self.down = set()               # 连不上的主机（DNS 污染 / 超时）：adapter 直接抛 ConnectionError
        self.tag = NEW                  # releases/latest 跳到的 tag
        self.redirect_status = 302
        self.api_status = 200
        self.api_digest = True          # API 的 asset 带不带 digest
        self.api_tag = None             # API 的 tag_name（None = 同 tag）
        self.gh_dl = "ok"               # GitHub 下载：ok / trunc（带 Content-Length，发一半断开）/ trunc_nolen / 500 / 404 / wrong（同长度不同内容）
        self.relay_status = 200
        self.relay_ver = None
        self.relay_dl = "ok"
        self.relay_sha_override = {}
        self.extra_assets = []
        self.hits = []                  # (host, path, status)

    def latest_ver(self):
        return self.relay_ver or self.tag


C = Cfg()


def api_json():
    tag = C.api_tag or C.tag
    assets = []
    for name in ("Seamstress-Windows-portable.zip", "Seamstress-Pengu-Plugin.zip", "Seamstress-Setup.exe", "Seamstress.dmg"):
        a = {"name": name, "size": len(BLOBS[name]),
             "browser_download_url": f"https://github.com/{REPO}/releases/download/v{tag}/{name}"}
        if C.api_digest:
            a["digest"] = "sha256:" + SHA[name]
        assets.append(a)
    assets += C.extra_assets
    return {"tag_name": "v" + tag, "name": "Seamstress " + tag, "html_url": f"https://github.com/{REPO}/releases/tag/v{tag}",
            "body": "2.4.0 发版说明", "assets": assets}


def relay_json():
    v = C.latest_ver()
    return {"version": v, "notes": "relay notes", "url": f"https://github.com/{REPO}/releases/tag/v{v}",
            "assets": {"win": {"name": "Seamstress-Setup.exe", "size": len(BLOBS["Seamstress-Setup.exe"]),
                               "sha256": C.relay_sha_override.get("win", SHA["Seamstress-Setup.exe"])},
                       "mac": {"name": "Seamstress.dmg", "size": len(BLOBS["Seamstress.dmg"]),
                               "sha256": C.relay_sha_override.get("mac", SHA["Seamstress.dmg"])}}}


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="application/json", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _blob(self, name, mode):
        data = BLOBS.get(name)
        if data is None or mode == "404":
            return self._send(404, b"not found")
        if mode == "500":
            return self._send(500, b"boom")
        if mode == "wrong":
            data = bytes(b ^ 0x5A for b in data[:1000]) + data[1000:]
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        if mode != "trunc_nolen":
            self.send_header("Content-Length", str(len(data)))
        else:
            self.send_header("Connection", "close")
        self.end_headers()
        if mode in ("trunc", "trunc_nolen"):
            self.wfile.write(data[: len(data) // 2])
            self.wfile.flush()
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return
        self.wfile.write(data)
        if mode == "ok_nolen":
            self.close_connection = True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        host, _, path = self.path.lstrip("/").partition("/")
        path = "/" + path
        code = self._route(host, path)
        C.hits.append((host, path.split("?")[0], code))

    def _route(self, host, path):
        if host == "github.com":
            if path == f"/{REPO}/releases/latest":
                if C.redirect_status in (301, 302):
                    self._send(C.redirect_status, b"", headers={"Location": f"https://github.com/{REPO}/releases/tag/v{C.tag}"})
                else:
                    self._send(C.redirect_status, b"rate limited")
                return C.redirect_status
            pre = f"/{REPO}/releases/download/"
            if path.startswith(pre):          # 真 GitHub：302 到 objects.githubusercontent.com
                name = path.rsplit("/", 1)[1]
                self._send(302, b"", headers={"Location": f"https://objects.githubusercontent.com/gh-release/{name}?sig=x"})
                return 302
        if host == "objects.githubusercontent.com":
            name = path.split("?")[0].rsplit("/", 1)[1]
            self._blob(name, C.gh_dl)
            return 200
        if host == "api.github.com" and path == f"/repos/{REPO}/releases/latest":
            if C.api_status != 200:
                self._send(C.api_status, b"{}")
                return C.api_status
            self._send(200, json.dumps(api_json()).encode())
            return 200
        if host == "relay.seamstress.test":
            if path == "/update/latest":
                if C.relay_status != 200:
                    self._send(C.relay_status, b"{}")
                    return C.relay_status
                self._send(200, json.dumps(relay_json()).encode())
                return 200
            if path.startswith("/update/dl/"):
                self._blob(path.rsplit("/", 1)[1], C.relay_dl)
                return 200
        self._send(404, b"no route")
        return 404


SRV = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
SRV.daemon_threads = True
PORT = SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()


class Rewrite(requests.adapters.HTTPAdapter):
    """https://<host>/<path> → http://127.0.0.1:PORT/<host>/<path>；不走代理；C.down 里的主机当作连不上。"""
    def send(self, request, **kw):
        from urllib.parse import urlsplit
        u = urlsplit(request.url)
        if u.hostname in C.down:
            C.hits.append((u.hostname, u.path, "down"))
            raise requests.exceptions.ConnectionError(f"[fake] cannot reach {u.hostname}")
        request.url = f"http://127.0.0.1:{PORT}/{u.hostname}{u.path}" + (f"?{u.query}" if u.query else "")
        kw["proxies"] = {}
        return super().send(request, **kw)


requests.sessions.HTTPAdapter = Rewrite          # requests.get / head 每次新建的 Session 都挂这个 adapter
U.RELAY = RELAY


def set_platform(plat, executable=None, frozen=True):
    U.sys = types.SimpleNamespace(platform=plat, executable=executable or sys.executable, frozen=frozen)


# ====================================================================== 1. 版本比较
def t_versions():
    print("== 版本比较（_ver）", flush=True)
    pairs = [("2.3.3", "2.4.0", True), ("2.3.3", "2.3.10", True), ("2.3.10", "2.3.9", False), ("2.3.9", "2.3.10", True),
             ("2.3.3", "2.3.3", False), ("2.4.0", "2.3.3", False), ("2.3.3", "2.4", True), ("2.3.3", "v2.4.0", True),
             ("2.3.3", "2.10.0", True), ("2.9.9", "2.10.0", True), ("2.3.3", "3.0.0", True), ("2.3.1", "2.3.3", True),
             ("2.3.3", "2.3.1", False), ("2.3.3", "", False), ("2.3.3", "2.4.0-rc1", True), ("2.4.0", "2.4.0-rc1", False)]
    for cur, lat, want in pairs:
        check((U._ver(lat) > U._ver(cur)) is want, f"_ver: {lat} > {cur} 应为 {want}（{U._ver(lat)} vs {U._ver(cur)}）")
    check(V.APP_VERSION == "2.3.3" or "seamstress-233" not in SRC, f"旧端 APP_VERSION = {V.APP_VERSION}，不是 2.3.3")


# ====================================================================== 2. 检查
def t_check(plat):
    name = "Seamstress-Setup.exe" if plat == "win32" else "Seamstress.dmg"
    print(f"== 检查更新（{plat}）", flush=True)
    cur = V.APP_VERSION
    cases = []

    def run(label, setup, expect):
        C.reset()
        setup()
        set_platform(plat)
        info = U.check(cur)
        cases.append((label, info))
        for k, v in expect.items():
            got = info.get(k)
            ok = v(got) if callable(v) else got == v
            check(ok, f"[{plat}] {label}: {k} = {got!r}，期望 {getattr(v, '__name__', v)!r}")
        if info.get("asset"):
            check(bool(U.SHA_RE.match(info.get("sha256") or "")), f"[{plat}] {label}: 有 asset 却没有哈希")
            check(U._ok_url(info["asset"]), f"[{plat}] {label}: asset 地址过不了 _ok_url：{info['asset']}")
        return info

    gh_url = f"https://github.com/{REPO}/releases/download/v{NEW}/{name}"
    relay_url = f"{RELAY}/update/dl/v{NEW}/{name}"
    run("GitHub 正常（跳转拿版本 + API 拿哈希）", lambda: None,
        {"newer": True, "latest": NEW, "source": "github", "asset": gh_url, "sha256": SHA[name], "size": len(BLOBS[name]),
         "asset_name": name})
    check(not any(h[0] == "relay.seamstress.test" for h in C.hits), f"[{plat}] GitHub 正常时不该问中转 {C.hits}")
    run("跳转 429 → 改用 API", lambda: setattr(C, "redirect_status", 429),
        {"newer": True, "latest": NEW, "source": "github", "asset": gh_url})
    run("GitHub 整个不通 → 中转", lambda: C.down.update({"github.com", "api.github.com"}),
        {"newer": True, "latest": NEW, "source": "relay", "asset": relay_url, "sha256": SHA[name]})
    run("跳转通、API 不通 → 哈希和下载都走中转", lambda: C.down.add("api.github.com"),
        {"newer": True, "source": "relay", "asset": relay_url, "sha256": SHA[name]})
    run("API 的 asset 没有 digest → 中转哈希 + 中转下载", lambda: setattr(C, "api_digest", False),
        {"newer": True, "source": "relay", "asset": relay_url, "sha256": SHA[name]})
    run("没有 digest 且中转不通 → 只能手动下载（asset 空）",
        lambda: (setattr(C, "api_digest", False), C.down.add("relay.seamstress.test")),
        {"newer": True, "asset": "", "sha256": ""})
    run("中转版本和 GitHub 不一致 → 不用中转哈希",
        lambda: (setattr(C, "api_digest", False), setattr(C, "relay_ver", "9.9.9")),
        {"newer": True, "latest": NEW, "asset": ""})
    run("GitHub 和中转都不通 → error、newer False", lambda: C.down.update({"github.com", "api.github.com", "relay.seamstress.test"}),
        {"newer": False, "error": lambda e: bool(e)})
    run("tag 不是 X.Y.Z（v2.4）→ 当成 GitHub 不通、走中转", lambda: (setattr(C, "tag", "2.4"), setattr(C, "relay_ver", NEW)),
        {"newer": True, "latest": NEW, "source": "relay"})
    run("最新就是当前版本 → 不提示", lambda: (setattr(C, "tag", cur), setattr(C, "relay_ver", cur)),
        {"newer": False, "asset": ""})
    if U._ver(cur) < (2, 3, 10):
        run("2.3.10 也算新版本", lambda: (setattr(C, "tag", "2.3.10"),),
            {"newer": True, "latest": "2.3.10", "asset": f"https://github.com/{REPO}/releases/download/v2.3.10/{name}"})
    run("发版里多了无关 zip（portable / Pengu）→ 仍选安装包", lambda: None, {"asset_name": name})
    # 恶意 / 写错的 API：browser_download_url 指向别的域名 → check 会把它交给界面，但 Installer.start 必须拒绝
    C.reset()
    set_platform(plat)
    orig = api_json
    bad = f"https://evil.example/{name}"

    def evil():
        d = orig()
        for a in d["assets"]:
            if a["name"] == name:
                a["browser_download_url"] = bad
        return d
    globals()["api_json"] = evil
    try:
        info = U.check(cur)
    finally:
        globals()["api_json"] = orig
    if info.get("asset") == bad:
        try:
            U.Installer().start(info["asset"], name, lambda: None, sha256=info["sha256"])
            check(False, f"[{plat}] 非官方域名的安装包地址没被 Installer.start 拒绝")
        except ValueError as e:
            check(str(e) == "bad url", f"[{plat}] 非官方地址：{e}")
            note(f"[{plat}] API 给出非官方域名的 asset 时，check() 原样返回 asset（界面会显示「可安装」），点安装时 Installer.start 抛 "
                 f"ValueError('bad url') → api 报错；不会下载。")
    # StartupCheck：都不通 → 共 3 次就停；第 2 次成功 → 停
    C.reset()
    C.down.update({"github.com", "api.github.com", "relay.seamstress.test"})
    got = []
    sc = U.StartupCheck(cur, got.append, threading.Event(), gap=0.05).start()
    sc.join(10)
    check(sc.attempts == 3 and not got, f"[{plat}] StartupCheck 全失败：attempts={sc.attempts} got={got}")
    C.reset()
    calls = {"n": 0}

    def flaky(c):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"current": c, "newer": False, "error": "x"}
        return U.check(c)
    sc = U.StartupCheck(cur, got.append, threading.Event(), gap=0.05, check_fn=flaky).start()
    sc.join(10)
    check(sc.attempts == 2 and len(got) == 1 and got[0].get("newer"), f"[{plat}] StartupCheck 第二次成功：attempts={sc.attempts} got={len(got)}")
    stop = threading.Event()
    C.down.update({"github.com", "api.github.com", "relay.seamstress.test"})
    sc = U.StartupCheck(cur, got.append, stop, gap=5.0).start()
    time.sleep(0.3)
    stop.set()
    t0 = time.time()
    sc.join(3)
    check(not sc._t.is_alive() and time.time() - t0 < 1.0, f"[{plat}] 退出时 StartupCheck 没有及时停（等间隔中）")
    return cases


# ====================================================================== 3. 下载 + 安装命令
def install(plat, info, *, can_apply=lambda: True, mac_app=None, timeout=30):
    """照 app.update_install 的调用方式起 Installer（fallback = relay_asset(latest)）。返回 (installer, ready 次数, Popen 调用)。"""
    pop = []

    class FakePopen:
        def __init__(self, cmd, **kw):
            pop.append((list(cmd), kw))
    U.subprocess = types.SimpleNamespace(Popen=FakePopen, DEVNULL=subprocess.DEVNULL,
                                         CREATE_NEW_PROCESS_GROUP=0x200)
    U._pending_installer = None
    exe = os.path.join(mac_app, "Contents", "MacOS", "Seamstress") if mac_app else None
    set_platform(plat, executable=exe, frozen=bool(mac_app))
    ready = []
    ins = U.Installer()
    latest = str(info.get("latest") or "")
    ins.start(info["asset"], info.get("asset_name", ""), lambda: ready.append(time.time()), can_apply=can_apply,
              stop=threading.Event(), expect_size=int(info.get("size") or 0), sha256=info["sha256"],
              fallback=lambda: U.relay_asset(latest))
    t0 = time.time()
    while ins.busy() and time.time() - t0 < timeout:
        time.sleep(0.02)
    return ins, ready, pop


def dest_of(name):
    return os.path.join(tempfile.gettempdir(), "seamstress-update" + os.path.splitext(name)[1])


def t_download(plat, mac_app):
    name = "Seamstress-Setup.exe" if plat == "win32" else "Seamstress.dmg"
    dest = dest_of(name)
    log_path = os.path.join(tempfile.gettempdir(), "seamstress-update.log")
    print(f"== 下载 / 安装（{plat}）", flush=True)
    rows = []

    def case(label, setup, *, expect_ok, expect_relay_dl=None, expect_code="", can_apply=lambda: True, pre_stale=False):
        C.reset()
        set_platform(plat)
        info = U.check(V.APP_VERSION)                   # 检查时网络正常：拿到 GitHub 的地址和哈希
        setup()
        if pre_stale:                                   # 上次断电留下的半截文件（except 分支没机会跑）
            with open(dest, "wb") as f:
                f.write(BLOBS[name][:1000])
        elif os.path.exists(dest):
            os.remove(dest)
        t0 = time.time()
        ins, ready, pop = install(plat, info, can_apply=can_apply, mac_app=mac_app)
        dt = time.time() - t0
        st = dict(ins.state)
        relay_dl = any(h[0] == "relay.seamstress.test" and h[1].startswith("/update/dl/") for h in C.hits)
        rows.append((label, st.get("stage"), st.get("error", ""), relay_dl, round(dt, 2)))
        if expect_ok:
            check(st["stage"] == "restarting" and len(ready) == 1, f"[{plat}] {label}: stage={st} ready={len(ready)}")
            ok_file = os.path.exists(dest) and hashlib.sha256(open(dest, "rb").read()).hexdigest() == SHA[name]
            check(ok_file, f"[{plat}] {label}: 安装包不完整或不存在")
            if plat == "win32":
                want = [dest, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", f"/LOG={log_path}"]
                check(U._pending_installer == want, f"[{plat}] {label}: win 命令 {U._pending_installer} ≠ {want}")
                check(not pop, f"[{plat}] {label}: 退出清理之前就起了进程 {pop}")
                check(U.launch_pending() is True and len(pop) == 1 and pop[0][0] == want
                      and pop[0][1].get("close_fds") is True and pop[0][1].get("creationflags") == 0x200,
                      f"[{plat}] {label}: launch_pending 调用 {pop}")
                check(U.launch_pending() is False and len(pop) == 1, f"[{plat}] {label}: launch_pending 第二次又起了安装器")
            else:
                script = os.path.join(tempfile.gettempdir(), "seamstress-update.sh")
                want = ["/bin/bash", script, str(os.getpid()), dest, mac_app, log_path]
                check(len(pop) == 1 and pop[0][0] == want, f"[{plat}] {label}: mac Popen {pop} ≠ {want}")
                kw = pop[0][1] if pop else {}
                check(kw.get("start_new_session") is True and kw.get("close_fds") is True, f"[{plat}] {label}: mac Popen 参数 {kw}")
                check(open(script).read() == U.MAC_SCRIPT and (os.stat(script).st_mode & 0o777) == 0o700,
                      f"[{plat}] {label}: 替换脚本内容 / 权限不对")
        else:
            check(st["stage"] == "error" and not ready, f"[{plat}] {label}: 应失败，实际 stage={st} ready={len(ready)}")
            check(not os.path.exists(dest), f"[{plat}] {label}: 失败后留下了 {dest}（{os.path.getsize(dest) if os.path.exists(dest) else 0}B）")
            check(U._pending_installer is None and not pop, f"[{plat}] {label}: 失败了还生成了安装命令 {U._pending_installer} {pop}")
            if expect_code:
                check(st.get("code") == expect_code, f"[{plat}] {label}: code={st.get('code')!r} 期望 {expect_code!r}")
        if expect_relay_dl is not None:
            check(relay_dl == expect_relay_dl, f"[{plat}] {label}: 走中转下载={relay_dl}，期望 {expect_relay_dl}；hits={C.hits[-6:]}")
        return st

    case("正常下载", lambda: None, expect_ok=True, expect_relay_dl=False)
    case("GitHub 截断（有 Content-Length，传一半断开）→ 中转补齐", lambda: setattr(C, "gh_dl", "trunc"),
         expect_ok=True, expect_relay_dl=True)
    case("GitHub 截断（无 Content-Length）→ 大小对不上 → 中转", lambda: setattr(C, "gh_dl", "trunc_nolen"),
         expect_ok=True, expect_relay_dl=True)
    case("GitHub 500 → 中转", lambda: setattr(C, "gh_dl", "500"), expect_ok=True, expect_relay_dl=True)
    case("GitHub 404 → 中转", lambda: setattr(C, "gh_dl", "404"), expect_ok=True, expect_relay_dl=True)
    case("检查后 GitHub 断网 → 中转", lambda: C.down.update({"github.com", "objects.githubusercontent.com"}),
         expect_ok=True, expect_relay_dl=True)
    case("GitHub 截断 + 中转也截断 → 失败、不留文件", lambda: (setattr(C, "gh_dl", "trunc"), setattr(C, "relay_dl", "trunc")),
         expect_ok=False)
    case("GitHub 截断 + 中转不通 → 失败", lambda: (setattr(C, "gh_dl", "trunc"), C.down.add("relay.seamstress.test")),
         expect_ok=False)
    case("哈希不符（同长度不同内容）→ 不装、不换中转", lambda: setattr(C, "gh_dl", "wrong"),
         expect_ok=False, expect_relay_dl=False, expect_code="hash")
    case("GitHub 截断 → 中转内容被篡改 → 哈希不符", lambda: (setattr(C, "gh_dl", "trunc"), setattr(C, "relay_dl", "wrong")),
         expect_ok=False, expect_code="hash")
    case("中转给的哈希和它的包对不上（中转清单错）→ 不装",
         lambda: (setattr(C, "gh_dl", "500"), C.relay_sha_override.update(win="0" * 64, mac="0" * 64)),
         expect_ok=False, expect_code="hash")
    case("上次断电留下半截文件 + 这次正常 → 覆盖重下、校验通过", lambda: None, expect_ok=True, pre_stale=True)
    case("上次断电留下半截文件 + 这次 GitHub 500 且中转不通 → 半截文件被删、不装",
         lambda: (setattr(C, "gh_dl", "500"), C.down.add("relay.seamstress.test")), expect_ok=False, pre_stale=True)
    # 对局中：下载完等到回大厅再装
    flag = {"busy": True}
    threading.Timer(0.6, lambda: flag.update(busy=False)).start()
    C.reset()
    set_platform(plat)
    info = U.check(V.APP_VERSION)
    ins, ready, pop = install(plat, info, can_apply=lambda: not flag["busy"], mac_app=mac_app, timeout=10)
    check(ins.state["stage"] == "restarting" and len(ready) == 1, f"[{plat}] 对局中下载完 → 回大厅后安装：{ins.state}")
    # 断点续传：没有（每次从 0 下载）。核对第二次下载请求不带 Range
    note(f"[{plat}] 不支持断点续传：下载失败后换中转 / 下次重试都从 0 字节整包重下（请求不带 Range）。安装包 30–45 MB，国内弱网会慢，"
         f"但不会拼出半截包。")
    if plat == "darwin":                               # 不能原地替换（App Translocation / dmg 里直接运行）→ 打开 dmg，不退出
        C.reset()
        set_platform(plat)
        info = U.check(V.APP_VERSION)
        trans = "/private/var/folders/xx/AppTranslocation/ABC/d/Seamstress.app"
        pop = []
        U.subprocess = types.SimpleNamespace(Popen=lambda cmd, **kw: pop.append(list(cmd)), DEVNULL=subprocess.DEVNULL)
        U.sys = types.SimpleNamespace(platform="darwin", executable=trans + "/Contents/MacOS/Seamstress", frozen=True)
        ins = U.Installer()
        ready = []
        ins.start(info["asset"], info["asset_name"], lambda: ready.append(1), sha256=info["sha256"],
                  expect_size=info["size"], fallback=lambda: U.relay_asset(NEW))
        t0 = time.time()
        while ins.busy() and time.time() - t0 < 20:
            time.sleep(0.02)
        check(ins.state["stage"] == "manual" and not ready and pop == [["open", dest]],
              f"[darwin] AppTranslocation：stage={ins.state} ready={ready} popen={pop}")
    return rows


# ====================================================================== 4. Mac 替换脚本（桩命令真跑 bash）
STUB_HDIUTIL = r"""#!/bin/bash
echo "hdiutil $*" >> "$STUB_LOG"
if [ "$1" = detach ]; then rm -rf "${2:?}"/* ; exit 0; fi      # 真 hdiutil detach 卸载后挂载点变回空目录
if [ "$1" = attach ]; then
  [ -n "$STUB_ATTACH_FAIL" ] && exit 1
  MNT=""; while [ $# -gt 0 ]; do [ "$1" = -mountpoint ] && MNT="$2"; shift; done
  mkdir -p "$MNT/Seamstress.app/Contents/MacOS"
  [ -z "$STUB_NOAPP" ] && echo '<plist>2.4.0</plist>' > "$MNT/Seamstress.app/Contents/Info.plist"
  echo new > "$MNT/Seamstress.app/Contents/MacOS/Seamstress"
  mkdir -p "$MNT/Other.app"; echo evil > "$MNT/Other.app/x"
fi
exit 0
"""
STUB_DITTO = '#!/bin/bash\necho "ditto $*" >> "$STUB_LOG"\n[ -n "$STUB_DITTO_FAIL" ] && exit 1\ncp -a "$1" "$2"\n'
STUB_OPEN = '#!/bin/bash\necho "open $*" >> "$STUB_LOG"\n'
STUB_XATTR = '#!/bin/bash\necho "xattr $*" >> "$STUB_LOG"\n'


def t_mac_script():
    print("== Mac 替换脚本（bash + 桩命令）", flush=True)
    base = os.path.join(WORK, "macsh")
    shutil.rmtree(base, ignore_errors=True)
    stub = os.path.join(base, "bin")
    os.makedirs(stub)
    for n, body in (("hdiutil", STUB_HDIUTIL), ("ditto", STUB_DITTO), ("open", STUB_OPEN), ("xattr", STUB_XATTR)):
        p = os.path.join(stub, n)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)
    script = os.path.join(base, "seamstress-update.sh")
    with open(script, "w") as f:
        f.write(U.MAC_SCRIPT)
    rows = []

    def run(label, env_extra, *, alive_secs=0.0, expect):
        d = os.path.join(base, label)
        app = os.path.join(d, "Applications", "Seamstress.app")
        os.makedirs(os.path.join(app, "Contents", "MacOS"))
        with open(os.path.join(app, "Contents", "MacOS", "Seamstress"), "w") as f:
            f.write("old")
        with open(os.path.join(app, "Contents", "Info.plist"), "w") as f:
            f.write("<plist>2.3.3</plist>")
        dmg = os.path.join(d, "seamstress-update.dmg")
        with open(dmg, "wb") as f:
            f.write(b"dmg")
        logp = os.path.join(d, "update.log")
        stub_log = os.path.join(d, "stub.log")
        old = subprocess.Popen(["sleep", str(alive_secs)]) if alive_secs else subprocess.Popen(["true"])
        if not alive_secs:
            old.wait()
        env = {**os.environ, "PATH": stub + ":" + os.environ["PATH"], "STUB_LOG": stub_log, **env_extra}
        t0 = time.time()
        r = subprocess.run(["/bin/bash", script, str(old.pid), dmg, app, logp], env=env, capture_output=True, text=True, timeout=120)
        dt = time.time() - t0
        if alive_secs:
            old.kill()
        exe = os.path.join(app, "Contents", "MacOS", "Seamstress")
        content = open(exe).read().strip() if os.path.exists(exe) else None
        stubs = open(stub_log).read() if os.path.exists(stub_log) else ""
        leftovers = sorted(x for x in os.listdir(os.path.dirname(app)) if x != "Seamstress.app")
        res = {"rc": r.returncode, "app": content, "dmg_left": os.path.exists(dmg), "leftovers": leftovers,
               "opened": [ln for ln in stubs.splitlines() if ln.startswith("open ")], "secs": round(dt, 1),
               "log_tail": (open(logp).read().strip().splitlines() or [""])[-1] if os.path.exists(logp) else ""}
        rows.append((label, res))
        for k, v in expect.items():
            check(res[k] == v, f"[mac 脚本] {label}: {k} = {res[k]!r}，期望 {v!r}（log: {res['log_tail']}）")
        check(not any(m.startswith("seamstress-dmg.") for m in os.listdir("/tmp") if os.path.isdir(os.path.join("/tmp", m))
                      and os.path.getmtime(os.path.join("/tmp", m)) >= t0 - 1), f"[mac 脚本] {label}: 挂载点目录没清掉")
        return res

    run("ok", {}, expect={"rc": 0, "app": "new", "dmg_left": False, "leftovers": []})
    r = rows[-1][1]
    check(r["opened"] and r["opened"][-1].endswith("Seamstress.app"), f"[mac 脚本] ok: 没有 open 新 app {r['opened']}")
    run("attach_fail", {"STUB_ATTACH_FAIL": "1"}, expect={"rc": 1, "app": "old", "dmg_left": True, "leftovers": []})
    check(rows[-1][1]["opened"] and rows[-1][1]["opened"][-1].endswith(".dmg"), "[mac 脚本] attach 失败应退回打开 dmg")
    run("noapp", {"STUB_NOAPP": "1"}, expect={"rc": 1, "app": "old", "dmg_left": True, "leftovers": []})
    run("copy_fail", {"STUB_DITTO_FAIL": "1"}, expect={"rc": 1, "app": "old", "dmg_left": True, "leftovers": []})
    run("still_running", {}, alive_secs=40, expect={"rc": 1, "app": "old", "dmg_left": True, "leftovers": []})
    check(rows[-1][1]["secs"] >= 29, f"[mac 脚本] still_running 应等满约 30 秒才放弃，实际 {rows[-1][1]['secs']}s")
    return rows


# ====================================================================== 5. 新版首次启动（子进程，STRESS_SRC=2.4.0）
def t_first_boot():
    """旧版 _ready() 写的 update_pending.json（2.3.3 app.py：{"from": APP_VERSION, "to": latest}）+ 2.3.3 的重度存档 →
    2.4.0 的 App._just_updated 给一次提示、删标记；存档按 App.__init__ 顺序读起来，成就 / 币 / 称号 / 局数不丢。"""
    print("== 新版首次启动读旧存档", flush=True)
    saves = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "saves")
    sys.path.insert(0, saves)
    import _boot as B
    out = []
    for prof in ("new", "mid", "heavy"):
        d = os.path.join(WORK, "firstboot", prof)
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(os.path.join(B.GOLDEN, prof), d)
        with open(os.path.join(d, U.PENDING), "w", encoding="utf-8") as f:     # 同 2.3.3 _ready() 的写法
            json.dump({"from": V.APP_VERSION, "to": NEW}, f)
        before = B.facts_from_dir(d)
        env = {**os.environ, "STRESS_SRC": SRC_240}
        r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--firstboot", d], env=env, capture_output=True,
                           text=True, timeout=600)
        line = next((x for x in r.stdout.splitlines() if x.startswith("FB:")), None)
        if not check(r.returncode == 0 and line, f"新版首次启动 {prof} 崩了 rc={r.returncode}\n{r.stderr[-3000:]}"):
            continue
        fb = json.loads(line[3:])
        after = B.facts_from_dir(d)
        check(fb["just1"] == {"from": V.APP_VERSION, "to": NEW, "mac": False}, f"{prof}: _just_updated 第一次 = {fb['just1']}")
        check(fb["just2"] is None and not os.path.exists(os.path.join(d, U.PENDING)), f"{prof}: 更新标记没删 / 第二次又提示")
        check(set(before["ach"]) <= set(after["ach"]), f"{prof}: 首次启动丢成就")
        check(after["games"] == before["games"], f"{prof}: 局数 {before['games']} → {after['games']}")
        check(set(before["owned"]) <= set(after["owned"]) and after["equipped"] == before["equipped"], f"{prof}: 称号变了")
        added = [e for e in after["log"] if e not in before["log"]]
        check(after["balance"] - before["balance"] == sum(int(e["amount"]) for e in added if e.get("kind") not in ("loan_interest", "loan_debt"))
              and all(e.get("kind") in ("launch", "unlock", "loan_interest", "loan_repay", "loan_capped") for e in added),
              f"{prof}: 余额 {before['balance']} → {after['balance']}，新流水 {added[:4]}")
        out.append((prof, fb["version"], before["games"], len(before["ach"]), len(after["ach"]), before["balance"], after["balance"],
                    len(after["owned"])))
        print(f"  {prof}: ver={fb['version']} just_updated={fb['just1']} 局 {before['games']} 成就 {len(before['ach'])}→{len(after['ach'])} "
              f"币 {before['balance']}→{after['balance']}", flush=True)
    return out


def firstboot_child(d):
    saves = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "saves")
    sys.path.insert(0, saves)
    import _boot as B
    B.point_app_dir(d)
    from seamstress import app as A
    just1 = A.App._just_updated(None)
    just2 = A.App._just_updated(None)
    B.boot(d, B.Clock(time.time()))
    print("FB:" + json.dumps({"version": A.APP_VERSION, "just1": just1, "just2": just2}))


# ====================================================================== 6. 静态核对：发版产物命名 / 安装器拉起
def t_static():
    print("== 静态核对", flush=True)
    for root in (SRC, SRC_240):
        iss = open(os.path.join(root, "packaging", "seamstress.iss"), encoding="utf-8-sig").read()
        check("AppName=Seamstress" in iss and "DefaultDirName={localappdata}\\Programs\\Seamstress" in iss,
              f"{root}: .iss 的 AppName / 安装目录变了（升级会装成第二份）")
        check('Filename: "{app}\\Seamstress.exe"; Flags: nowait; Check: WizardSilent' in iss, f"{root}: .iss 没有静默装完拉起 Seamstress 那行")
        appsrc = open(os.path.join(root, "seamstress", "app.py"), encoding="utf-8").read()
        i_last = appsrc.find('self._step("收尾完成")')
        check(i_last > 0 and "updater.launch_pending()" in appsrc[i_last:i_last + 300], f"{root}: launch_pending 不是退出清理的最后一步")
    v240 = open(os.path.join(SRC_240, "seamstress", "version.py")).read()
    check('APP_VERSION = "2.4.0"' in v240, "src240 的版本号不是 2.4.0")
    vmain = open("/home/user/seamstress/seamstress/version.py").read()
    if 'APP_VERSION = "2.3.1"' in vmain:
        note("main（不含 PR 119）的 APP_VERSION = 2.3.1 < 2.3.3：如果没合 PR 119 就打包，2.3.3 用户检查更新会得到 newer=False（2.3.1 不比 2.3.3 新），"
             "且已经是 2.3.3 的用户手动装了它，Release 的 tag 也会是 v2.3.1。PR 119 必须先合。")
    bld = open(os.path.join(SRC_240, ".github", "workflows", "build.yml"), encoding="utf-8").read()
    check("dist/Seamstress-Setup.exe" in bld and "dist/Seamstress.dmg" in bld and "latest.json" in bld,
          "build.yml 的发版产物名和 updater 期望的（Seamstress-Setup.exe / Seamstress.dmg / latest.json）不一致")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--firstboot")
    ap.add_argument("--no-mac-script", action="store_true")
    ap.add_argument("--no-firstboot", action="store_true")
    ap.add_argument("--out", default=os.path.join(WORK, "update_e2e.json"))
    a = ap.parse_args()
    if a.firstboot:
        return firstboot_child(a.firstboot)
    t = time.time()
    os.makedirs(WORK, exist_ok=True)
    print(f"[update_e2e] 旧端代码 {SRC}（APP_VERSION {V.APP_VERSION}），新版 {NEW}，种子 {SEED}，假服务 127.0.0.1:{PORT}", flush=True)
    res = {"src": SRC, "ver": V.APP_VERSION}
    t_versions()
    res["check"] = {p: [(lab, {k: info.get(k) for k in ("newer", "latest", "source", "asset", "error")}) for lab, info in t_check(p)]
                    for p in ("win32", "darwin")}
    mac_app = os.path.join(WORK, "Applications", "Seamstress.app")
    os.makedirs(os.path.join(mac_app, "Contents", "MacOS"), exist_ok=True)
    res["download"] = {p: t_download(p, mac_app if p == "darwin" else None) for p in ("win32", "darwin")}
    if not a.no_mac_script:
        res["mac_script"] = t_mac_script()
    if not a.no_firstboot:
        res["first_boot"] = t_first_boot()
    t_static()
    res.update(fails=FAILS, notes=NOTES, asserts=N_ASSERT[0], secs=round(time.time() - t, 1))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1, default=str)
    for lab, st, err, rl, dt in res["download"]["win32"] + res["download"]["darwin"]:
        print(f"  下载 | {lab:<60} stage={st:<10} 中转下载={rl!s:<5} {dt}s {err[:60]}")
    print(f"[update_e2e] {N_ASSERT[0]} 条断言，{len(FAILS)} 个失败，{len(NOTES)} 条记录，用时 {time.time() - t:.1f}s → {a.out}")
    for n in NOTES:
        print("NOTE:", n)
    for f in FAILS:
        print("FAIL:", f)
    SRV.shutdown()
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
