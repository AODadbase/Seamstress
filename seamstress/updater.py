"""自动更新：启动时查 GitHub Releases 上的最新版本，用户确认后下载安装包，装完自动重启。

- 版本号先读 github.com/…/releases/latest 的跳转（不占 API 限额），失败再用 API。
- 2.3.1 国内网络：GitHub 时通时不通（DNS 污染）。连不上 GitHub → 问官方中转 /update/latest（中转代查 GitHub），
  安装包从中转 /update/dl/ 下载（只放行官方仓库的两个安装包）。GitHub 下载失败也退到中转。
- 2.3.1 完整性：安装包一律校验 sha256（GitHub 服务端算的 asset digest：直连时从 GitHub API 取，走中转时从同一次
  /update/latest 响应取）。对不上 → 删掉、报错、不安装；拿不到哈希 → 不自动安装，只给"手动下载"。
- 启动检查（StartupCheck）单独一个线程，最多 3 次，之后不再查；不做定期轮询。
- 安装：App 先正常退出（要恢复游戏音量、关网易云、落盘），之后——
  Windows：退出清理的最后一步直接起静默安装器（不经过脚本解释器），随后进程结束；
           .iss 里 `Check: WizardSilent` 那行装完拉起 Seamstress。
  Mac：一个等旧进程退出的 bash 脚本挂载 dmg → 替换正在运行的 .app → 打开新版，任何一步失败都退回"打开 dmg"。
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading

log = logging.getLogger(__name__)

REPO = "AODadbase/seamstress"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
ASSET_WIN = "Seamstress-Setup.exe"
ASSET_MAC = "Seamstress.dmg"
UA = {"User-Agent": "Seamstress-updater"}
SITE = "https://aodadbase.github.io/Seamstress/"   # 下载网站（手动下载入口）
RELAY: str | None = None               # 官方中转地址；None = 用 config.OFFICIAL_RELAY（测试里可以改）
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DEBUG_ENV = "SEAMSTRESS_UPDATE_DMG"    # 调试：指向本地安装包（Mac .dmg / Windows Setup.exe），不进设置页
PENDING = "update_pending.json"        # 退出去更新前写下"从哪个版本更新"，新版启动时读出来给一次提示

STARTUP_TRIES = 3          # 启动检查最多 3 次（共 3 次，不是重试 3 次）
STARTUP_GAP = 30.0         # 两次之间隔 30 秒
BUSY_PHASES = {"ChampSelect", "GameStart", "InProgress", "Reconnect"}   # 这些阶段在放歌：不提示、不安装


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def busy(status: dict) -> bool:
    """对局中（含选英雄）：更新会断歌，不弹横幅、不允许安装。"""
    return bool(status.get("game")) or status.get("phase") in BUSY_PHASES


def _asset_name() -> str:
    if sys.platform == "win32":
        return ASSET_WIN
    if sys.platform == "darwin":
        return ASSET_MAC
    return ""


def _asset_for_platform(assets: list) -> dict | None:
    names = [(a.get("name") or "", a) for a in assets]
    if sys.platform == "win32":
        for n, a in names:
            if n.lower().endswith(".exe") and "setup" in n.lower():
                return a
    elif sys.platform == "darwin":
        for n, a in names:
            if n.lower().endswith(".dmg"):
                return a
    return None


def _latest_from_redirect() -> str:
    """github.com/…/releases/latest → 302 到 /releases/tag/vX.Y.Z；读 Location，不下载页面。"""
    import requests
    r = requests.head(PAGE, allow_redirects=False, timeout=8, headers=UA)
    loc = r.headers.get("Location") or ""
    m = re.search(r"/releases/tag/v?(\d+(?:\.\d+){0,2})/?$", loc)
    if r.status_code not in (301, 302, 303, 307, 308) or not m:
        raise RuntimeError(f"unexpected redirect {r.status_code} {loc[:120]}")
    return m.group(1)


def _relay() -> str:
    if RELAY is not None:
        return RELAY.rstrip("/")
    from . import config
    return config.official_relay()


def _plat_key() -> str:
    return {"win32": "win", "darwin": "mac"}.get(sys.platform, "")


def relay_dl_url(latest: str, name: str = "") -> str:
    """中转上的安装包地址；没有官方中转 / 平台不支持 → ""。"""
    base, name = _relay(), name or _asset_name()
    if not base or not name or not re.fullmatch(r"\d+\.\d+\.\d+", latest or ""):
        return ""
    return f"{base}/update/dl/v{latest}/{name}"


def _digest(a: dict | None) -> str:
    m = re.fullmatch(r"sha256:([0-9a-f]{64})", str((a or {}).get("digest") or ""))
    return m.group(1) if m else ""


def _api_json() -> dict:
    import requests
    r = requests.get(API, timeout=8, headers={"Accept": "application/vnd.github+json", **UA})
    r.raise_for_status()
    return r.json()


def relay_latest() -> dict:
    """问官方中转：{latest, url, notes, asset, asset_name, size, sha256, source: "relay"}。asset / sha256 只在本平台有带哈希的安装包时有值。"""
    import requests
    base = _relay()
    if not base:
        raise RuntimeError("no official relay")
    r = requests.get(f"{base}/update/latest", timeout=8, headers=UA)
    r.raise_for_status()
    d = r.json()
    latest = str(d.get("version") or "")
    if not re.fullmatch(r"\d+\.\d+\.\d+", latest):
        raise RuntimeError("bad relay answer")
    a = (d.get("assets") or {}).get(_plat_key()) or {}
    sha = str(a.get("sha256") or "")
    ok = a.get("name") == _asset_name() and SHA_RE.match(sha)
    return {"latest": latest, "url": f"https://github.com/{REPO}/releases/tag/v{latest}", "notes": str(d.get("notes") or "")[:4000],
            "asset": relay_dl_url(latest) if ok else "", "asset_name": _asset_name() if ok else "",
            "size": int(a.get("size") or 0) if ok else 0, "sha256": sha if ok else "", "source": "relay"}


def relay_asset(latest: str) -> dict | None:
    """GitHub 下载失败时的备用：中转上同一个版本的安装包 {asset, sha256, size}（哈希来自同一次 /update/latest）。"""
    try:
        d = relay_latest()
    except Exception as e:
        log.info("中转查版本失败：%s", e)
        return None
    if d["latest"] != latest or not d["asset"]:
        return None
    return {"asset": d["asset"], "sha256": d["sha256"], "size": d["size"]}


def _from_github(current: str) -> dict:
    d = None
    try:
        latest = _latest_from_redirect()
    except Exception as e:
        log.info("读 releases/latest 跳转失败（%s），改用 API", e)
        d = _api_json()
        latest = (d.get("tag_name") or d.get("name") or "").lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+", latest or ""):
        raise RuntimeError(f"bad version from GitHub: {latest[:40]!r}")      # 当成连不上：check 退到中转
    info = {"latest": latest, "url": f"https://github.com/{REPO}/releases/tag/v{latest}", "notes": "",
            "asset": "", "asset_name": "", "size": 0, "sha256": "", "source": "github"}
    if not (_asset_name() and _ver(latest) > _ver(current)):
        return info
    try:                                                   # 有新版：要安装包地址和哈希（API 的 asset digest）
        d = d if d is not None else _api_json()
    except Exception as e:
        log.info("GitHub API 失败（%s），哈希改问中转", e)
        d = None
    if d is not None and (d.get("tag_name") or "").lstrip("vV") == latest:
        a = _asset_for_platform(d.get("assets") or []) or {}
        info.update(notes=(d.get("body") or "")[:4000], url=d.get("html_url") or info["url"])
        if a.get("browser_download_url") and _digest(a):
            info.update(asset=a["browser_download_url"], asset_name=a.get("name") or "", size=int(a.get("size") or 0),
                        sha256=_digest(a))
    if not info["sha256"]:                                 # GitHub 没给哈希：中转同一个版本的哈希 + 中转下载
        alt = relay_asset(latest)
        if alt:
            info.update(asset=alt["asset"], asset_name=_asset_name(), size=alt["size"], sha256=alt["sha256"], source="relay")
    return info


def check(current: str) -> dict:
    """返回 {latest, current, newer, notes, url, asset, asset_name, size, sha256, source}。网络失败时 error 有值。

    asset 非空时 sha256 一定有值（没有哈希就不给 asset，界面退回"手动下载"）。"""
    local = os.environ.get(DEBUG_ENV, "")
    if local:                                    # 只给真机验收用：拿本地 dmg / exe 走同一套替换 + 重启
        sha = ""
        if os.path.exists(local):
            with open(local, "rb") as f:
                sha = hashlib.sha256(f.read()).hexdigest()
        return {"current": current, "latest": f"{current}-local", "newer": True, "notes": "", "url": PAGE,
                "asset": "file://" + os.path.abspath(local), "asset_name": os.path.basename(local),
                "size": os.path.getsize(local) if os.path.exists(local) else 0, "sha256": sha, "source": "local"}
    try:
        info = _from_github(current)
    except Exception as e:
        log.info("GitHub 连不上（%s），改问官方中转", e)
        try:
            info = relay_latest()
        except Exception as e2:
            log.info("检查更新失败：GitHub（%s）；中转（%s）", e, e2)
            return {"current": current, "newer": False, "error": str(e)}
    newer = _ver(info["latest"]) > _ver(current)
    if newer:
        log.info("发现新版本 %s（当前 %s，来源 %s%s）", info["latest"], current, info["source"],
                 "" if info["sha256"] else "，没有哈希：只能手动下载")
    if not info["sha256"]:
        info.update(asset="", asset_name="", size=0)
    return {"current": current, **info, "newer": newer}


def manual_url(info: dict | None, lang: str = "") -> str:
    """更新失败 / 不能自动装时给用户点的"手动下载"：已知新版本号且有官方中转 → 中转上的安装包直链（不论来源：这个按钮出现时多半
    GitHub 不通；下载网站的按钮也链到 GitHub）；不知道版本号才去下载网站。"""
    info = info or {}
    if info.get("newer"):
        u = relay_dl_url(str(info.get("latest") or ""))
        if u:
            return u
    return SITE + ("?lang=zh" if str(lang).startswith("zh") else "?lang=en")


class StartupCheck:
    """启动时查一次更新：单独线程，不等歌单同步；失败共 STARTUP_TRIES 次就停，成功一次就停。"""

    def __init__(self, current: str, on_result, stop: threading.Event,
                 tries: int = STARTUP_TRIES, gap: float = STARTUP_GAP, check_fn=None):
        self.current, self.on_result, self.stop = current, on_result, stop
        self.tries, self.gap = tries, gap
        self.check_fn = check_fn or check
        self.attempts = 0
        self._t: threading.Thread | None = None

    def start(self):
        self._t = threading.Thread(target=self._run, daemon=True, name="update-check")
        self._t.start()
        return self

    def join(self, timeout=None):
        if self._t:
            self._t.join(timeout)

    def _run(self):
        for i in range(self.tries):
            if self.stop.is_set():
                return
            self.attempts += 1
            try:
                info = self.check_fn(self.current)
            except Exception as e:                       # check 自己会兜住；这里防万一
                info = {"current": self.current, "newer": False, "error": str(e)}
            if not info.get("error"):
                self.on_result(info)
                return
            log.info("启动检查更新第 %d 次失败：%s", i + 1, info.get("error"))
            if i + 1 < self.tries and self.stop.wait(self.gap):
                return
        log.info("启动检查更新失败 %d 次，本次运行不再检查", self.tries)


# ---------- 安装 + 重启 ----------

def mac_app_path(executable: str | None = None, frozen: bool | None = None) -> str:
    """正在运行的 Seamstress.app 路径；不是打包版 → ""。"""
    if not (getattr(sys, "frozen", False) if frozen is None else frozen):
        return ""
    m = re.match(r"^(.+?\.app)/Contents/MacOS/[^/]+$", executable or sys.executable or "")
    return m.group(1) if m else ""


def mac_can_replace(app: str) -> bool:
    """能原地替换：路径是 .app、不在 App Translocation / 挂载的 dmg 里、所在目录可写。"""
    if not app or not app.endswith(".app"):
        return False
    if "/AppTranslocation/" in app or app.startswith("/Volumes/"):
        return False
    parent = os.path.dirname(app)
    return os.path.isdir(app) and os.access(parent, os.W_OK) and os.access(app, os.W_OK)


MAC_SCRIPT = r"""#!/bin/bash
# Seamstress 更新：等旧进程退出 → 挂载 dmg → 替换 .app → 打开新版；失败退回打开 dmg
PID="$1"; DMG="$2"; APP="$3"; LOG="$4"
exec >>"$LOG" 2>&1
echo "[$(date)] update start pid=$PID app=$APP"
for _ in $(seq 1 60); do kill -0 "$PID" 2>/dev/null || break; sleep 0.5; done
NEW="$APP.new"; OLD="$APP.old"
MNT="$(mktemp -d /tmp/seamstress-dmg.XXXXXX)"
fallback() {
  echo "fallback: $1"
  [ -d "$OLD" ] && [ ! -d "$APP" ] && mv "$OLD" "$APP"
  rm -rf "$NEW"
  hdiutil detach "$MNT" -quiet >/dev/null 2>&1
  rmdir "$MNT" 2>/dev/null
  open "$DMG"
  exit 1
}
kill -0 "$PID" 2>/dev/null && fallback still_running      # 旧版 30 秒还没退：不在它脚下换文件
hdiutil attach "$DMG" -nobrowse -readonly -noautoopen -mountpoint "$MNT" -quiet || fallback attach
SRC="$MNT/Seamstress.app"                            # 只认 Seamstress.app，不拷 dmg 里别的 app
[ -f "$SRC/Contents/Info.plist" ] || fallback noapp
rm -rf "$NEW" "$OLD"
ditto "$SRC" "$NEW" || fallback copy
mv "$APP" "$OLD" || fallback move_old
mv "$NEW" "$APP" || fallback move_new
rm -rf "$OLD"
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
hdiutil detach "$MNT" -quiet >/dev/null 2>&1
rmdir "$MNT" 2>/dev/null
rm -f "$DMG"
echo "replaced, relaunching"
open "$APP"
"""


WIN_ARGS = ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
_pending_installer: list | None = None


def win_command(installer: str, log_path: str) -> list:
    """装完由 .iss 的 `Check: WizardSilent` 那行拉起 Seamstress。

    用 /SILENT（不是 /VERYSILENT）：退出到重新拉起之间有安装进度窗，用户不会以为闪退。
    不经过 PowerShell / cmd 之类的脚本解释器（未签名程序起隐藏的脚本再跑安装包，是杀毒软件最常拦的模式）。
    """
    return [installer, *WIN_ARGS, f"/LOG={log_path}"]


def launch_pending():
    """Windows：退出清理全部做完后、进程结束前的最后一步，才启动安装器（之后立刻 os._exit）。

    旧版是"先起安装器、1.5 秒后退出"，安装器和正在收尾的 Seamstress 抢文件，可能装失败、也就不会拉起。
    """
    global _pending_installer
    cmd, _pending_installer = _pending_installer, None
    if not cmd:
        return False
    try:
        subprocess.Popen(cmd, close_fds=True,
                         creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        log.info("已启动安装器：%s", cmd[0])
        return True
    except Exception as e:
        log.warning("启动安装器失败：%s", e)
        return False


def _ok_url(url: str) -> bool:
    if url.startswith("file://"):
        return bool(os.environ.get(DEBUG_ENV))
    if url.startswith("https://github.com/") or url.startswith("https://objects.githubusercontent.com/"):
        return True
    base = _relay()                                 # 官方中转：只认 /update/dl/v<X.Y.Z>/<本平台安装包>
    m = re.fullmatch(re.escape(base) + r"/update/dl/v\d+\.\d+\.\d+/([A-Za-z0-9.-]+)", url) if base else None
    return bool(m and m.group(1) == _asset_name())


class HashMismatch(RuntimeError):
    """下载下来的安装包 sha256 和发布时的不一样：不安装，也不换来源重试。"""


class Installer:
    """后台下载安装包，进度给界面显示；下载完等到不在对局中（can_apply）再交给脚本安装并退出。

    stage：idle → downloading → waiting（下载好了，对局中，回大厅再装）→ restarting（退出，由脚本接手）
           / manual（Mac 不能原地替换：已打开 dmg，用户自己拖）/ error
    """

    def __init__(self):
        self.state = {"stage": "idle", "done": 0, "total": 0, "error": ""}
        self._t: threading.Thread | None = None

    def busy(self) -> bool:
        return bool(self._t and self._t.is_alive())

    def start(self, url: str, name: str, on_ready, can_apply=lambda: True, stop: threading.Event | None = None,
              expect_size: int = 0, sha256: str = "", fallback=None):
        """sha256 必填（64 位小写十六进制）：下载完对不上就不装。fallback() → {asset, sha256, size} | None：
        主地址下载失败（网络错误，不含哈希不符）时换的备用来源（官方中转），哈希用它自己那一次响应里的。"""
        if self.busy():
            return
        if not _ok_url(url):
            raise ValueError("bad url")
        if not SHA_RE.match(sha256 or ""):
            raise ValueError("no sha256")
        self.state = {"stage": "downloading", "done": 0, "total": 0, "error": ""}
        self._t = threading.Thread(target=self._run, args=(url, name, on_ready, can_apply, stop or threading.Event(),
                                                           expect_size, sha256, fallback), daemon=True, name="update-install")
        self._t.start()

    def _download(self, url: str, dest: str, expect_size: int, sha256: str):
        self.state.update(done=0, total=0)
        h = hashlib.sha256()
        if url.startswith("file://"):
            import shutil
            shutil.copyfile(url[7:], dest)
            with open(dest, "rb") as f:
                h.update(f.read())
            self.state["done"] = self.state["total"] = total = os.path.getsize(dest)
        else:
            import requests
            try:
                with requests.get(url, stream=True, timeout=30, headers=UA) as r:
                    r.raise_for_status()
                    self.state["total"] = total = int(r.headers.get("Content-Length") or 0) or expect_size
                    with open(dest, "wb") as f:
                        for chunk in r.iter_content(256 * 1024):
                            f.write(chunk)
                            h.update(chunk)
                            self.state["done"] += len(chunk)
            except Exception:
                if os.path.exists(dest):                 # 断在半路：不留半截文件
                    os.remove(dest)
                raise
        got = os.path.getsize(dest)
        if not got or (total and got != total):
            os.remove(dest)
            raise RuntimeError(f"incomplete download ({got}/{total})")
        if h.hexdigest() != sha256:
            os.remove(dest)
            log.warning("安装包哈希不符：%s（应为 %s，来源 %s），不安装", h.hexdigest(), sha256, url)
            raise HashMismatch("installer checksum mismatch")

    def _run(self, url: str, name: str, on_ready, can_apply, stop: threading.Event, expect_size: int,
             sha256: str = "", fallback=None):
        try:
            tmp = tempfile.gettempdir()
            dest = os.path.join(tmp, "seamstress-update" + os.path.splitext(name or "")[1])   # 固定名字：不会和源文件同名
            try:
                self._download(url, dest, expect_size, sha256)
            except HashMismatch:
                raise
            except Exception as e:
                alt = fallback() if fallback else None
                if not alt or alt.get("asset") == url or not _ok_url(alt.get("asset") or "") or not SHA_RE.match(alt.get("sha256") or ""):
                    raise
                log.info("下载失败（%s），改从官方中转下载", e)
                self._download(alt["asset"], dest, int(alt.get("size") or 0), alt["sha256"])
            log.info("新版本已下载并通过 sha256 校验：%s", dest)
            while not can_apply():                       # 下载途中进了对局：装好等回大厅，不在对局里退出
                if self.state["stage"] != "waiting":
                    log.info("对局中，回到大厅再安装")
                    self.state["stage"] = "waiting"
                if stop.wait(2.0):
                    return
            self.state["stage"] = "installing"
            if not self._launch(dest, os.path.join(tmp, "seamstress-update.log")):
                return
            self.state["stage"] = "restarting"
            on_ready()
        except Exception as e:
            log.warning("更新失败：%s", e)
            self.state.update(stage="error", error=str(e), code="hash" if isinstance(e, HashMismatch) else "")

    def _launch(self, dest: str, log_path: str) -> bool:
        """交给外部脚本；True = 接下来 App 要退出。"""
        if sys.platform == "win32":
            global _pending_installer
            _pending_installer = win_command(dest, log_path)   # App 退出清理完再起（launch_pending）
            return True
        if sys.platform == "darwin":
            app = mac_app_path()
            if mac_can_replace(app):
                script = os.path.join(tempfile.gettempdir(), "seamstress-update.sh")
                with open(script, "w") as f:
                    f.write(MAC_SCRIPT)
                os.chmod(script, 0o700)
                subprocess.Popen(["/bin/bash", script, str(os.getpid()), dest, app, log_path],
                                 close_fds=True, start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                log.info("将替换 %s 后重启（日志 %s）", app, log_path)
                return True
            log.info("无法原地替换（%s），改为打开安装包", app or "非打包版")
            subprocess.Popen(["open", dest])
            self.state["stage"] = "manual"
            return False
        self.state.update(stage="error", error="unsupported platform")                   # 不退出：用户拖完自己重开
        return False
