"""在软件里一键部署组队中转（不用装 Node.js / wrangler）。

用户在 Cloudflare 后台用“编辑 Cloudflare Workers”模板建一个 API 令牌，粘贴进软件；
这里用 Cloudflare 的 HTTP API 把 relay/src/index.js 上传成一个 Worker（带 Durable Object），
打开 workers.dev 访问地址，返回 https://seamstress-relay.<子域>.workers.dev。
令牌只在这一次请求里用，不保存。
"""
from __future__ import annotations

import json
import logging
import os
import secrets

import requests

from .config import resource_dir

log = logging.getLogger(__name__)

API = "https://api.cloudflare.com/client/v4"
SCRIPT = "seamstress-relay"
TOKEN_PAGE = "https://dash.cloudflare.com/profile/api-tokens"
SIGNUP_PAGE = "https://dash.cloudflare.com/sign-up/workers"


class DeployError(Exception):
    """code 给界面翻译用。"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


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
            "bindings": [{"type": "durable_object_namespace", "name": "ROOMS", "class_name": "Room"}]}

    def upload(with_migration: bool):
        m = dict(meta)
        if with_migration:
            m["migrations"] = {"new_tag": "v1", "new_sqlite_classes": ["Room"]}
        files = {"metadata": (None, json.dumps(m), "application/json"),
                 "index.js": ("index.js", src, "application/javascript+module")}
        return call("PUT", f"/accounts/{acc}/workers/scripts/{SCRIPT}", files=files)
    try:
        upload(True)
    except DeployError as e:
        # 已经部署过一次：迁移 v1 已经做过了，不带迁移再传一次
        if e.code != "api":
            raise
        log.info("部署中转：带迁移上传失败（%s），改为不带迁移", e.detail)
        upload(False)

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
