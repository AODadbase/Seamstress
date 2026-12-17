"""剪贴板识别（2.2 flow）：窗口拿到焦点时界面调 clip_peek，看看用户刚复制的是不是设置里要填的东西，弹一条"一键填入"。

能认出四种（classify()，纯函数，方便测试）：
- webhook：Discord Webhook 地址（discord.com / discordapp.com / ptb. / canary.，可以夹在一段话里）；
- relay：Seamstress 中转地址 https://….workers.dev（可以夹在朋友发来的邀请话术里）——Peeker 再问一次 /ping，
  确认是 seamstress-relay 才报（"加入朋友的中转？"）；
- bot_token：Discord 机器人 token（三段，点分）；整段剪贴板就是它才算；
- cf_token：Cloudflare API 令牌（40 位 [A-Za-z0-9_-]）；整段剪贴板就是它才算；40 位纯十六进制（git 提交号）不算；
  2.2 fix S7：常见别家密钥的前缀（ghp_ / github_pat_ / glpat- / sk- / xox… / AKIA …）不算。界面认出来也只是提示，用户点了才部署。

读剪贴板：Windows 用 ctypes（user32 / kernel32，CF_UNICODETEXT），不行再试 tkinter；mac 用 pbpaste；别的平台 / 读不到 → None。
同一个值只报一次（进程内记哈希，不记原文）。剪贴板内容不进日志。
"""
from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import sys
import threading

log = logging.getLogger(__name__)

MAX_TEXT = 4096                 # 只看前这么多字符（复制了一大段文章不去逐字扫）
KINDS = ("cf_token", "relay", "webhook", "bot_token")

WEBHOOK_RE = re.compile(r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d{1,2}/)?webhooks/\d{15,21}/[A-Za-z0-9_-]{20,100}")
# 2.2 fix（QA-1 #6）：结尾用 ASCII 边界——后面紧跟汉字（"…workers.dev谢谢"）或句末句号（"…workers.dev."）也认得出；
# 后面接着还是域名（"…workers.dev.evil.com"、"…workers.dev-x"）不算。
RELAY_RE = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.workers\.dev"
                      r"(?![A-Za-z0-9_-])(?!\.[A-Za-z0-9])", re.IGNORECASE | re.ASCII)
BOT_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{23,30}\.[A-Za-z0-9_-]{5,8}\.[A-Za-z0-9_-]{25,45}$")
CF_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{40}$")
# 别家常见密钥的前缀：长得像也不当 Cloudflare 令牌（GitHub / GitLab / OpenAI 等 / Slack / AWS / Stripe / Google）
OTHER_SECRET_PREFIXES = ("ghp_", "gho_", "ghs_", "ghu_", "ghr_", "github_pat_", "glpat-", "sk-", "sk_", "pk_", "rk_", "xox",
                         "akia", "asia", "aiza", "ya29.", "npm_", "pypi-", "hf_", "dop_v1_")
HEX_RE = re.compile(r"^[0-9a-fA-F]+$")


def classify(text) -> dict:
    """剪贴板文字 → {"kind": "cf_token" | "relay" | "webhook" | "bot_token" | None, "value": 识别出来的值（None 时为 ""）}。
    relay 这里只看形状（workers.dev 地址），是不是 Seamstress 中转由调用方问 /ping。"""
    if not isinstance(text, str) or not text.strip():
        return {"kind": None, "value": ""}
    t = text[:MAX_TEXT]
    m = WEBHOOK_RE.search(t)
    if m:
        return {"kind": "webhook", "value": m.group(0)}
    m = RELAY_RE.search(t)
    if m:
        return {"kind": "relay", "value": m.group(0).lower().rstrip("/")}
    s = t.strip()
    if s.lower().startswith("bot "):
        s = s[4:].strip()
    if BOT_TOKEN_RE.match(s):
        return {"kind": "bot_token", "value": s}
    if (CF_TOKEN_RE.match(s) and not HEX_RE.match(s) and not s.isalpha() and not s.isdigit()
            and not s.lower().startswith(OTHER_SECRET_PREFIXES)):
        return {"kind": "cf_token", "value": s}
    return {"kind": None, "value": ""}


# ---------------------------------------------------------------- 读系统剪贴板
def _read_windows() -> str | None:
    import ctypes
    from ctypes import wintypes
    CF_UNICODETEXT = 13
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    if not user32.OpenClipboard(None):
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def _read_tk() -> str | None:
    import tkinter
    root = tkinter.Tk()
    try:
        root.withdraw()
        return root.clipboard_get()
    except tkinter.TclError:
        return None
    finally:
        root.destroy()


def _read_mac() -> str | None:
    r = subprocess.run(["pbpaste"], capture_output=True, timeout=2)
    return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else None


def read_text() -> str | None:
    """系统剪贴板里的文字；拿不到（没有文字、别的平台、出错）→ None。"""
    try:
        if sys.platform == "win32":
            try:
                return _read_windows()
            except Exception:
                log.debug("ctypes 读剪贴板失败，改用 tkinter", exc_info=True)
                return _read_tk()
        if sys.platform == "darwin":
            return _read_mac()
    except Exception:
        log.debug("读不到剪贴板", exc_info=True)
    return None


def _is_relay(url: str) -> bool:
    from . import relay_deploy
    return relay_deploy.check(url)


class Peeker:
    """clip_peek 的状态：同一个值只报一次。reader / relay_check 可注入（测试）。"""

    def __init__(self, reader=None, relay_check=None):
        self.reader = reader or read_text
        self.relay_check = relay_check or _is_relay
        self.seen: set[str] = set()
        self.lock = threading.Lock()

    def peek(self, ignore=()) -> dict:
        """ignore = 已经填在设置里的值（比如当前的中转地址）：是它就不报。"""
        none = {"kind": None, "value": ""}
        text = self.reader()
        c = classify(text)
        if not c["kind"]:
            return none
        h = hashlib.sha256((c["kind"] + "\0" + c["value"]).encode("utf-8")).hexdigest()
        with self.lock:
            if h in self.seen:
                return none
            self.seen.add(h)                      # 先记下：问 /ping 失败也不再问第二次
        if c["value"] in {str(x or "").strip().rstrip("/") for x in ignore if x}:
            return none
        if c["kind"] == "relay" and not self.relay_check(c["value"]):
            return none
        return c
