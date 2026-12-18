"""自动更新：启动时查 GitHub Releases 上的最新版本，用户确认后下载安装包，装完自动重启。

- 版本号先读 github.com/…/releases/latest 的跳转（不占 API 限额），失败再用 API。
- 启动检查（StartupCheck）单独一个线程，最多 3 次，之后不再查；不做定期轮询。
- 安装：App 先正常退出（要恢复游戏音量、关网易云），由一个等旧进程退出的小脚本接手：
  Windows 跑静默安装器（.iss 里 `Check: WizardSilent` 那行装完拉起 Seamstress）；
  Mac 挂载 dmg → 替换正在运行的 .app → 打开新版，任何一步失败都退回"打开 dmg"。
"""
from __future__ import annotations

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


def _asset_size(latest: str, name: str) -> int:
    """确认按固定名字拼出的安装包真的存在（以后改名 → 抛错，check 退回 API）；返回字节数（不知道 → 0）。"""
    import requests
    r = requests.head(f"{DOWNLOAD}/v{latest}/{name}", allow_redirects=True, timeout=8, headers=UA)
    if r.status_code != 200:
        raise RuntimeError(f"asset {name} → {r.status_code}")
    return int(r.headers.get("Content-Length") or 0)


def check(current: str) -> dict:
    """返回 {latest, current, newer, notes, url, asset, asset_name, size}。网络失败时 error 有值。"""
    local = os.environ.get(DEBUG_ENV, "")
    if local:                                    # 只给真机验收用：拿本地 dmg / exe 走同一套替换 + 重启
        return {"current": current, "latest": f"{current}-local", "newer": True, "notes": "", "url": PAGE,
                "asset": "file://" + os.path.abspath(local), "asset_name": os.path.basename(local),
                "size": os.path.getsize(local) if os.path.exists(local) else 0}
    try:
        latest = _latest_from_redirect()
        name = _asset_name()
        asset = None
        if name and _ver(latest) > _ver(current):
            asset = {"browser_download_url": f"{DOWNLOAD}/v{latest}/{name}", "name": name, "size": _asset_size(latest, name)}
        url, notes = f"https://github.com/{REPO}/releases/tag/v{latest}", ""
    except Exception as e:
        log.info("读 releases/latest 跳转失败（%s），改用 API", e)
        import requests
        try:
            r = requests.get(API, timeout=8, headers={"Accept": "application/vnd.github+json", **UA})
            r.raise_for_status()
            d = r.json()
        except Exception as e2:
            log.info("检查更新失败：%s", e2)
            return {"current": current, "newer": False, "error": str(e2)}
        latest = (d.get("tag_name") or d.get("name") or "").lstrip("vV")
        asset = _asset_for_platform(d.get("assets") or [])
        url, notes = d.get("html_url") or PAGE, (d.get("body") or "")[:4000]
    newer = _ver(latest) > _ver(current)
    if newer:
        log.info("发现新版本 %s（当前 %s）", latest, current)
    return {"current": current, "latest": latest, "newer": newer, "notes": notes, "url": url,
            "asset": (asset or {}).get("browser_download_url", ""),
            "asset_name": (asset or {}).get("name", ""), "size": (asset or {}).get("size", 0)}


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
SRC="$(ls -d "$MNT"/*.app 2>/dev/null | head -n 1)"
[ -n "$SRC" ] || fallback noapp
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


def win_command(installer: str, pid: int, log_path: str, relaunch: str = "") -> list:
    """等旧进程退出（最多 30 秒）再跑安装器；装完由 .iss 的 `Check: WizardSilent` 那行拉起 Seamstress。

    用 /SILENT（不是 /VERYSILENT）：退出到重新拉起之间有安装进度窗，用户不会以为闪退。
    旧版是"先起安装器、1.5 秒后退出"，安装器和正在收尾的 Seamstress 抢文件，可能装失败、也就不会拉起。
    """
    q = lambda s: "'" + s.replace("'", "''") + "'"          # PowerShell 单引号字符串
    args = f'/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG="{log_path}"'
    ps = (f"try {{ Wait-Process -Id {int(pid)} -Timeout 30 -ErrorAction Stop }} catch {{}}; "
          f"$p = Start-Process -FilePath {q(installer)} -ArgumentList {q(args)} -PassThru -Wait")
    if relaunch:                                 # 安装失败 / 被取消：把旧版重新打开，别让软件"消失"
        ps += f"; if ($p.ExitCode -ne 0) {{ Start-Process -FilePath {q(relaunch)} }}"
    return ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps]


def _ok_url(url: str) -> bool:
    if url.startswith("file://"):
        return bool(os.environ.get(DEBUG_ENV))
    return url.startswith("https://github.com/") or url.startswith("https://objects.githubusercontent.com/")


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
              expect_size: int = 0):
        if self.busy():
            return
        if not _ok_url(url):
            raise ValueError("bad url")
        self.state = {"stage": "downloading", "done": 0, "total": 0, "error": ""}
        self._t = threading.Thread(target=self._run, args=(url, name, on_ready, can_apply, stop or threading.Event(),
                                                           expect_size), daemon=True, name="update-install")
        self._t.start()

    def _download(self, url: str, dest: str, expect_size: int):
        if url.startswith("file://"):
            import shutil
            shutil.copyfile(url[7:], dest)
            self.state["done"] = self.state["total"] = os.path.getsize(dest)
            return
        import requests
        with requests.get(url, stream=True, timeout=30, headers=UA) as r:
            r.raise_for_status()
            self.state["total"] = total = int(r.headers.get("Content-Length") or 0) or expect_size
            with open(dest, "wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    f.write(chunk)
                    self.state["done"] += len(chunk)
        got = os.path.getsize(dest)
        if not got or (total and got != total):
            os.remove(dest)
            raise RuntimeError(f"incomplete download ({got}/{total})")

    def _run(self, url: str, name: str, on_ready, can_apply, stop: threading.Event, expect_size: int):
        try:
            tmp = tempfile.gettempdir()
            dest = os.path.join(tmp, "seamstress-update" + os.path.splitext(name or "")[1])   # 固定名字：不会和源文件同名
            self._download(url, dest, expect_size)
            log.info("新版本已下载：%s", dest)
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
            self.state.update(stage="error", error=str(e))

    def _launch(self, dest: str, log_path: str) -> bool:
        """交给外部脚本；True = 接下来 App 要退出。"""
        if sys.platform == "win32":
            # 不开控制台窗口；独立进程组，Seamstress 退出后它接着跑
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            relaunch = sys.executable if getattr(sys, "frozen", False) else ""
            subprocess.Popen(win_command(dest, os.getpid(), log_path, relaunch), close_fds=True, creationflags=flags)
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
