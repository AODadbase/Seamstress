"""一键部署中转：按顺序调 Cloudflare API（这里用假的 session）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json

import pytest

from seamstress import relay_deploy


class R:
    def __init__(self, code, body):
        self.status_code, self.body, self.ok = code, body, code < 400

    def json(self):
        return self.body


class FakeCF:
    """tag = 这个 Worker 已应用的迁移标签（None 新账号 / "v1" 2.0.2 部署过 / "v2" 2.0.3 部署过）。"""

    def __init__(self, subdomain=None, migrated=False, tag=None):
        self.headers, self.calls, self.sub = {}, [], subdomain
        self.tag = tag if tag is not None else ("v1" if migrated else None)
        self.metas = []

    def request(self, method, url, **kw):
        path = url.replace(relay_deploy.API, "")
        self.calls.append((method, path))
        if path == "/accounts":
            return R(200, {"success": True, "result": [{"id": "acc123456"}]})
        if method == "PUT" and path.endswith("/workers/scripts/seamstress-relay"):
            meta = json.loads(kw["files"]["metadata"][1])
            self.metas.append(meta)
            assert [b["class_name"] for b in meta["bindings"]] == ["Room", "DiscordStore"]
            assert kw["files"]["index.js"][2] == "application/javascript+module"
            mig = meta.get("migrations")
            if mig is not None and mig.get("old_tag") != self.tag:       # Cloudflare：old_tag 必须等于当前标签
                return R(400, {"success": False, "errors": [{"code": 10079, "message": "migration tag precondition failed"}]})
            if mig is None and self.tag != "v2":
                return R(400, {"success": False, "errors": [{"code": 10061, "message": "class DiscordStore not migrated"}]})
            if mig is not None:
                self.tag = mig["new_tag"]
            return R(200, {"success": True, "result": {}})
        if path.endswith("/workers/subdomain") and method == "GET":
            return R(200, {"success": True, "result": {"subdomain": self.sub}}) if self.sub else R(404, {"success": False})
        if path.endswith("/workers/subdomain") and method == "PUT":
            self.sub = kw["json"]["subdomain"]
            return R(200, {"success": True, "result": {"subdomain": self.sub}})
        if path.endswith("/seamstress-relay/subdomain"):
            assert kw["json"] == {"enabled": True}
            return R(200, {"success": True, "result": {}})
        raise AssertionError(path)


def test_deploy_fresh_account():
    cf = FakeCF()
    steps = []
    url = relay_deploy.deploy("x" * 40, steps.append, session=cf)
    assert url.startswith("https://seamstress-relay.seamstress-") and url.endswith(".workers.dev")
    assert cf.headers["Authorization"] == "Bearer " + "x" * 40
    assert steps == ["account", "upload", "subdomain", "done"]


def test_redeploy_skips_migration():
    cf = FakeCF(subdomain="george", migrated=True)          # 2.0.2 部署过（v1）→ 升到 v2
    assert relay_deploy.deploy("y" * 40, session=cf) == "https://seamstress-relay.george.workers.dev"
    assert [c for c in cf.calls if c[0] == "PUT"].__len__() == 2
    assert cf.tag == "v2" and cf.metas[-1]["migrations"] == {"old_tag": "v1", "new_tag": "v2", "new_sqlite_classes": ["DiscordStore"]}


def test_fresh_and_v2_migrations():
    cf = FakeCF()
    relay_deploy.deploy("y" * 40, session=cf)
    assert cf.tag == "v2" and len(cf.metas) == 1 and len(cf.metas[0]["migrations"]["steps"]) == 2
    cf = FakeCF(subdomain="g", tag="v2")                     # 2.0.3 已部署：不带迁移
    relay_deploy.deploy("y" * 40, session=cf)
    assert "migrations" not in cf.metas[-1] and len(cf.metas) == 3


def test_bad_token():
    class Bad(FakeCF):
        def request(self, method, url, **kw):
            return R(403, {"success": False, "errors": [{"code": 9109, "message": "Invalid access token"}]})
    with pytest.raises(relay_deploy.DeployError) as e:
        relay_deploy.deploy("z" * 40, session=Bad())
    assert e.value.code == "bad_token"
    with pytest.raises(relay_deploy.DeployError):
        relay_deploy.deploy("short")


def test_ping_proto_versions():
    """P6：/ping 的 proto → 0 连不上 / 1 旧中转 / 2 新中转（设置页"中转需要更新"）。"""
    import types as _t
    from seamstress import relay_deploy as rd

    def sess(payload, ok=True, boom=False):
        def get(url, timeout=0):
            if boom:
                raise OSError("down")
            return _t.SimpleNamespace(ok=ok, json=lambda: payload)
        return _t.SimpleNamespace(get=get)
    assert rd.proto("https://r", sess({"app": "seamstress-relay", "ok": True, "proto": 2})) == 2
    assert rd.proto("https://r", sess({"app": "seamstress-relay", "ok": True})) == 1
    assert rd.proto("https://r", sess({"app": "other"})) == 0
    assert rd.proto("https://r", sess({}, boom=True)) == 0
    assert rd.check("https://r", sess({"app": "seamstress-relay", "ok": True, "proto": 2}))
