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
    def __init__(self, subdomain=None, migrated=False):
        self.headers, self.calls, self.sub, self.migrated = {}, [], subdomain, migrated

    def request(self, method, url, **kw):
        path = url.replace(relay_deploy.API, "")
        self.calls.append((method, path))
        if path == "/accounts":
            return R(200, {"success": True, "result": [{"id": "acc123456"}]})
        if method == "PUT" and path.endswith("/workers/scripts/seamstress-relay"):
            meta = json.loads(kw["files"]["metadata"][1])
            assert meta["bindings"][0]["class_name"] == "Room"
            assert kw["files"]["index.js"][2] == "application/javascript+module"
            if "migrations" in meta and self.migrated:
                return R(400, {"success": False, "errors": [{"code": 10074, "message": "migration tag v1 already applied"}]})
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
    cf = FakeCF(subdomain="george", migrated=True)
    assert relay_deploy.deploy("y" * 40, session=cf) == "https://seamstress-relay.george.workers.dev"
    assert [c for c in cf.calls if c[0] == "PUT"].__len__() == 2


def test_bad_token():
    class Bad(FakeCF):
        def request(self, method, url, **kw):
            return R(403, {"success": False, "errors": [{"code": 9109, "message": "Invalid access token"}]})
    with pytest.raises(relay_deploy.DeployError) as e:
        relay_deploy.deploy("z" * 40, session=Bad())
    assert e.value.code == "bad_token"
    with pytest.raises(relay_deploy.DeployError):
        relay_deploy.deploy("short")
