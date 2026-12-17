"""在软件里一键部署组队中转（不用装 Node.js / wrangler）。

用户在 Cloudflare 后台用“编辑 Cloudflare Workers”模板建一个 API 令牌，粘贴进软件；
这里用 Cloudflare 的 HTTP API 把 relay/src/index.js 上传成一个 Worker（带 Durable Object），
打开 workers.dev 访问地址，返回 https://seamstress-relay.<子域>.workers.dev。
令牌只在这一次请求里用，不保存。

2.2 flow：TOKEN_PAGE 换成预填好的令牌模板（Workers 脚本：编辑 + 账号设置：读取，名字 Seamstress），用户只需点"继续 → 创建"；
explain() 把错误码 + Cloudflare 的原始错误翻成一句人话（中 / 英），部署状态里一起给界面（relay_state 的 message）。
"""
from __future__ import annotations

import json
import logging
import os
import secrets
from urllib.parse import quote

import requests

from .config import resource_dir

log = logging.getLogger(__name__)

API = "https://api.cloudflare.com/client/v4"
SCRIPT = "seamstress-relay"
# 2.2 flow：预填好的"创建令牌"页（权限：Workers Scripts 编辑 + Account Settings 读取；全部账号；名字 Seamstress）
TOKEN_PERMS = [{"key": "workers_scripts", "type": "edit"}, {"key": "account_settings", "type": "read"}]
TOKEN_PAGE = ("https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys="
              + quote(json.dumps(TOKEN_PERMS, separators=(",", ":")), safe="") + "&accountId=*&zoneId=all&name=Seamstress")
SIGNUP_PAGE = "https://dash.cloudflare.com/sign-up/workers"


class DeployError(Exception):
    """code 给界面翻译用。"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# 2.2 flow：错误 → 人话。key = 细分原因（见 reason()），值 = (中文, English)
MESSAGES = {
    "bad_token": ("令牌无效或权限不够。请用“创建令牌”页里预填好的模板重新建一个，完整复制后粘贴。",
                  "The token is invalid or lacks permissions. Create one again from the pre-filled template and paste the whole token."),
    "token_expired": ("这个令牌已过期或被停用。请重新建一个。", "This token has expired or was disabled. Create a new one."),
    "no_account": ("这个令牌看不到任何 Cloudflare 账号。建令牌时“账号资源”请选“所有账号”。",
                   "This token can't see any Cloudflare account. When creating it, choose \"All accounts\" under Account Resources."),
    "email_unverified": ("Cloudflare 账号的邮箱还没验证。去邮箱点一下验证链接，再回来部署。",
                         "Your Cloudflare email isn't verified yet. Click the link in the verification email, then deploy again."),
    "subdomain": ("没能开通 workers.dev 子域。在 Cloudflare 后台打开一次 Workers 页面（会让你选一个子域），再回来部署。",
                  "Couldn't set up a workers.dev subdomain. Open the Workers page in the Cloudflare dashboard once (it asks you to pick one), then deploy again."),
    "limit": ("Cloudflare 免费额度里的 Worker 数量已满。删掉一个不用的 Worker 再试。",
              "Your Cloudflare plan has no room for another Worker. Delete one you don't use and try again."),
    "network": ("连不上 Cloudflare。检查网络（或加速器 / VPN）后再试。", "Can't reach Cloudflare. Check your network (or VPN) and try again."),
    "api": ("Cloudflare 返回了错误，稍后再试；一直失败就把下面的详情发给我们。",
            "Cloudflare returned an error. Try again later; if it keeps failing, send us the details below."),
}


def reason(code: str, detail: str = "") -> str:
    """错误码 + Cloudflare 的原始错误（_errors() 拼出来的"代码 消息"）→ MESSAGES 的键。"""
    d = str(detail or "").lower()
    if code == "network":
        return "network"
    if code == "no_account":
        return "no_account"
    if "expired" in d or ("token" in d and "disabled" in d):
        return "token_expired"
    if "verif" in d and "email" in d:
        return "email_unverified"
    if "subdomain" in d:
        return "subdomain"
    if "limit" in d and ("script" in d or "worker" in d):
        return "limit"
    if code == "bad_token" or "10000" in d or "authentication error" in d:
        return "bad_token"
    return "api" if code not in MESSAGES else code


def explain(code: str, detail: str = "", lang: str = "zh") -> str:
    """给界面的一句人话（中文界面用中文，其他语言用英文）。"""
    zh, en = MESSAGES[reason(code, detail)]
    return zh if str(lang or "zh").startswith("zh") else en


def worker_source() -> str:
    with open(os.path.join(resource_dir(), "relay", "src", "index.js"), encoding="utf-8") as f:
        return f.read()


def _errors(j: dict) -> str:
    return "; ".join(f"{e.get('code')} {e.get('message')}" for e in (j.get("errors") or []))[:300]


def deploy(token: str, progress=None, session=None) -> str:
    token = (token or "").strip()
    if len(token) < 20:
        raise DeployError("bad_token")
    s = session or requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}"})
    step = progress or (lambda k: None)

    def call(method, path, ok404=False, **kw):
        try:
            r = s.request(method, API + path, timeout=30, **kw)
        except requests.RequestException as e:
            raise DeployError("network", str(e)[:200])
        try:
            j = r.json()
        except ValueError:
            j = {}
        if ok404 and r.status_code == 404:
            return None
        if r.status_code in (401, 403):
            raise DeployError("bad_token", _errors(j))
        if not j.get("success", r.ok):
            raise DeployError("api", f"{r.status_code} {_errors(j)}")
        return j.get("result")

    step("account")
    accounts = call("GET", "/accounts") or []
    if not accounts:
        raise DeployError("no_account")
    acc = accounts[0]["id"]
    log.info("部署中转：Cloudflare 账号 %s…", acc[:6])

    step("upload")
    src = worker_source()
    meta = {"main_module": "index.js", "compatibility_date": "2024-11-01",
            "bindings": [{"type": "durable_object_namespace", "name": "ROOMS", "class_name": "Room"},
                         # 2.0.3 WS3：Discord 机器人（每局战报的六维图 / 详情，TTL 自动清空）
                         {"type": "durable_object_namespace", "name": "DISCORD", "class_name": "DiscordStore"}]}

    def upload(migration: dict | None):
        m = dict(meta)
        if migration:
            m["migrations"] = migration
        files = {"metadata": (None, json.dumps(m), "application/json"),
                 "index.js": ("index.js", src, "application/javascript+module")}
        return call("PUT", f"/accounts/{acc}/workers/scripts/{SCRIPT}", files=files)
    # 迁移按 wrangler.toml 的 v1（Room）→ v2（DiscordStore）：全新账号一次做两步；2.0.2 部署过的从 v1 升到 v2；
    # 已经是 v2 的不带迁移。前一种被拒（标签不对）才试下一种。
    attempts = ({"new_tag": "v2", "steps": [{"new_sqlite_classes": ["Room"]}, {"new_sqlite_classes": ["DiscordStore"]}]},
                {"old_tag": "v1", "new_tag": "v2", "new_sqlite_classes": ["DiscordStore"]},
                None)
    for i, mig in enumerate(attempts):
        try:
            upload(mig)
            break
        except DeployError as e:
            if e.code != "api" or i == len(attempts) - 1:
                raise
            log.info("部署中转：迁移方式 %d 被拒（%s），换下一种", i + 1, e.detail)

    step("subdomain")
    sub = (call("GET", f"/accounts/{acc}/workers/subdomain", ok404=True) or {}).get("subdomain")
    if not sub:
        name = "seamstress-" + secrets.token_hex(3)
        sub = (call("PUT", f"/accounts/{acc}/workers/subdomain", json={"subdomain": name}) or {}).get("subdomain") or name
        log.info("部署中转：新建 workers.dev 子域 %s", sub)
    call("POST", f"/accounts/{acc}/workers/scripts/{SCRIPT}/subdomain", json={"enabled": True})
    url = f"https://{SCRIPT}.{sub}.workers.dev"
    log.info("部署中转完成：%s", url)
    step("done")
    return url


def check(url: str, session=None) -> bool:
    """中转能不能连上（/ping）。新部署的 workers.dev 地址可能要等几十秒才生效。"""
    try:
        r = (session or requests).get(url.rstrip("/") + "/ping", timeout=8)
        return r.ok and r.json().get("app") == "seamstress-relay"
    except Exception:
        return False


def proto(url: str, session=None) -> int:
    """中转的协议版本（GET /ping 的 proto）：0 = 连不上 / 不是 Seamstress 中转，1 = 2.0.1 旧中转（没有 proto 字段），
    2 = 2.0.2。设置页据此提示"中转需要更新（重新部署一次）"（E.7 中转表 /ping 行）。"""
    try:
        r = (session or requests).get(url.rstrip("/") + "/ping", timeout=8)
        d = r.json() if r.ok else {}
    except Exception:
        return 0
    if not isinstance(d, dict) or d.get("app") != "seamstress-relay":
        return 0
    v = d.get("proto")
    return int(v) if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 1
