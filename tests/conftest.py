"""Shared test setup. The whole suite runs offline: the OP.GG reference client (R211) must never reach the network,
so its default transport is replaced with one that fails at once (tests that exercise the client inject their own),
and the spacing between requests (meant for the real server) is off unless a test turns it on."""
import pytest

from seamstress import opgg


@pytest.fixture(autouse=True)
def _opgg_offline(monkeypatch):
    def offline(body):
        raise RuntimeError("tests run offline")
    monkeypatch.setattr(opgg, "http_post", offline)
    monkeypatch.setattr(opgg, "SPACING", 0.0)          # politeness spacing between real requests; tests use fake transports
