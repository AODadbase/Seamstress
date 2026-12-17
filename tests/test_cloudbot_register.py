"""register_commands：注册命令后把官方应用的交互端点指到中转（假 session，不连 Discord）。"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cloudbot import register_commands as RC  # noqa: E402


class _R:
    def __init__(self, code=200, body=None):
        self.status_code, self._body, self.text = code, body or {}, str(body or "")

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class _S:
    def __init__(self, current="", patch_code=200):
        self.current, self.patch_code, self.calls = current, patch_code, []

    def get(self, url, **kw):
        self.calls.append(("GET", url, None))
        return _R(200, {"id": "123456789012345678", "interactions_endpoint_url": self.current})

    def put(self, url, json=None, **kw):
        self.calls.append(("PUT", url, json))
        return _R(200, json)

    def patch(self, url, json=None, **kw):
        self.calls.append(("PATCH", url, json))
        if self.patch_code < 400:
            self.current = json["interactions_endpoint_url"]
        return _R(self.patch_code, {"message": "verify failed"})


RELAY = "https://seamstress-relay.x.workers.dev/"


def test_sets_endpoint_to_relay():
    s = _S()
    assert RC.set_endpoint("t", RELAY, session=s) == (True, "set")
    assert s.calls[-1] == ("PATCH", RC.API + "/applications/@me",
                           {"interactions_endpoint_url": "https://seamstress-relay.x.workers.dev/discord/interactions"})


def test_endpoint_already_set_no_patch():
    s = _S(current="https://seamstress-relay.x.workers.dev/discord/interactions")
    assert RC.set_endpoint("t", RELAY, session=s) == (True, "already")
    assert not any(c[0] == "PATCH" for c in s.calls)


def test_endpoint_failure_reported():
    ok, why = RC.set_endpoint("t", RELAY, session=_S(patch_code=400))
    assert not ok and "400" in why


def test_endpoint_rejects_non_https():
    s = _S()
    assert RC.set_endpoint("t", "http://evil", session=s)[0] is False
    assert s.calls == []


def test_main_registers_then_sets_endpoint(tmp_path, monkeypatch):
    env = tmp_path / "env"
    env.write_text("DISCORD_TOKEN=tok\nRELAY_URL=https://r.workers.dev\n", encoding="utf-8")
    s = _S()
    monkeypatch.setattr(RC, "requests", s)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("RELAY_URL", raising=False)
    assert RC.main(["--env-file", str(env)]) == 0
    kinds = [c[0] for c in s.calls]
    assert "PUT" in kinds and kinds[-1] == "PATCH"
    assert s.current == "https://r.workers.dev/discord/interactions"


def test_main_no_endpoint_flag(tmp_path, monkeypatch):
    env = tmp_path / "env"
    env.write_text("DISCORD_TOKEN=tok\nRELAY_URL=https://r.workers.dev\n", encoding="utf-8")
    s = _S()
    monkeypatch.setattr(RC, "requests", s)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("RELAY_URL", raising=False)
    assert RC.main(["--env-file", str(env), "--no-endpoint"]) == 0
    assert not any(c[0] == "PATCH" for c in s.calls)


def test_main_endpoint_failure_exit_code(tmp_path, monkeypatch):
    env = tmp_path / "env"
    env.write_text("DISCORD_TOKEN=tok\nRELAY_URL=https://r.workers.dev\n", encoding="utf-8")
    monkeypatch.setattr(RC, "requests", _S(patch_code=400))
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("RELAY_URL", raising=False)
    assert RC.main(["--env-file", str(env)]) == 3


def test_main_without_relay_url_skips_endpoint(tmp_path, monkeypatch):
    env = tmp_path / "env"
    env.write_text("DISCORD_TOKEN=tok\n", encoding="utf-8")
    s = _S()
    monkeypatch.setattr(RC, "requests", s)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("RELAY_URL", raising=False)
    assert RC.main(["--env-file", str(env)]) == 0
    assert not any(c[0] == "PATCH" for c in s.calls)
