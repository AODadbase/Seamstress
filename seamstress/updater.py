"""自动更新：查 GitHub Releases 上的最新版本，用户确认后下载安装包并运行。"""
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


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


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


def check(current: str) -> dict:
    """返回 {latest, current, newer, notes, url, asset, size}。网络失败时 error 有值。"""
    import requests
    try:
        r = requests.get(API, timeout=8, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "Seamstress-updater"})
        r.raise_for_status()
        d = r.json()
    except Exception as e:
        log.info("检查更新失败：%s", e)
        return {"current": current, "newer": False, "error": str(e)}
    latest = (d.get("tag_name") or d.get("name") or "").lstrip("vV")
    asset = _asset_for_platform(d.get("assets") or [])
    newer = _ver(latest) > _ver(current)
    if newer:
        log.info("发现新版本 %s（当前 %s）", latest, current)
    return {"current": current, "latest": latest, "newer": newer,
            "notes": (d.get("body") or "")[:4000], "url": d.get("html_url") or PAGE,
            "asset": (asset or {}).get("browser_download_url", ""),
            "asset_name": (asset or {}).get("name", ""), "size": (asset or {}).get("size", 0)}


class Installer:
    """后台下载安装包；进度给界面显示。"""

    def __init__(self):
        self.state = {"stage": "idle", "done": 0, "total": 0, "error": ""}
        self._t: threading.Thread | None = None

    def start(self, url: str, name: str, on_ready):
        if self._t and self._t.is_alive():
            return
        if not url.startswith("https://github.com/") and not url.startswith("https://objects.githubusercontent.com/"):
            raise ValueError("bad url")
        self.state = {"stage": "downloading", "done": 0, "total": 0, "error": ""}
        self._t = threading.Thread(target=self._run, args=(url, name, on_ready), daemon=True)
        self._t.start()

    def _run(self, url: str, name: str, on_ready):
        import requests
        try:
            dest = os.path.join(tempfile.gettempdir(), os.path.basename(name) or "Seamstress-update")
            with requests.get(url, stream=True, timeout=30, headers={"User-Agent": "Seamstress-updater"}) as r:
                r.raise_for_status()
                self.state["total"] = int(r.headers.get("Content-Length") or 0)
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(256 * 1024):
                        f.write(chunk)
                        self.state["done"] += len(chunk)
            self.state["stage"] = "installing"
            log.info("新版本已下载：%s", dest)
            if sys.platform == "win32":
                # Inno Setup：静默安装，装完自动重新打开
                subprocess.Popen([dest, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                                 close_fds=True)
            else:
                subprocess.Popen(["open", dest])
            on_ready()
        except Exception as e:
            log.warning("下载更新失败：%s", e)
            self.state.update(stage="error", error=str(e))
