"""Shared test setup. The whole suite runs offline: the OP.GG reference client (R211) must never reach the network,
so its default transport is replaced with one that fails at once (tests that exercise the client inject their own)."""
import pytest

from seamstress import opgg


@pytest.fixture(autouse=True)
def _opgg_offline(monkeypatch):
    def offline(body):
        raise RuntimeError("tests run offline")
    monkeypatch.setattr(opgg, "http_post", offline)
