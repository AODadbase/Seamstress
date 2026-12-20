"""Shared test setup. The whole suite runs offline: the OP.GG reference client (R211) must never reach the network,
so its default transport is replaced with one that fails at once (tests that exercise the client inject their own),
and the spacing between requests (meant for the real server) is off unless a test turns it on."""
import pytest

from seamstress import opgg


def pytest_configure(config):
    config.addinivalue_line("markers", "timing: 依赖指针停留时长 / 动画回调先后 / 帧时序的用例；SEAMSTRESS_D1_CI_SUBSET=1 时 skip，只在本地串行跑（PM 裁定 12-20）")


@pytest.fixture(autouse=True)
def _opgg_offline(monkeypatch):
    def offline(body):
        raise RuntimeError("tests run offline")
    monkeypatch.setattr(opgg, "http_post", offline)
    monkeypatch.setattr(opgg, "SPACING", 0.0)          # politeness spacing between real requests; tests use fake transports


@pytest.fixture(autouse=True)
def _no_official_relay(monkeypatch):
    """The shipped build points OFFICIAL_RELAY at George's relay; tests start without one (a real request must never
    leave the suite). Tests about the official relay set their own fake address with monkeypatch."""
    from seamstress import config
    monkeypatch.setattr(config, "OFFICIAL_RELAY", "")


@pytest.fixture(autouse=True)
def _settings_in_tmp(monkeypatch, tmp_path):
    """Run from source, the app keeps settings.json in the repo root. Tests that call config.load() would rewrite it
    (migrations save it back) and would read whatever a developer has there, so a path in the repo root is sent to the
    test's tmp_path instead. Tests that point app_dir somewhere else keep their own path."""
    import os
    from seamstress import config
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    orig = config.settings_path

    def settings_path():
        p = orig()
        return str(tmp_path / "settings.json") if os.path.dirname(os.path.abspath(p)) == root else p
    monkeypatch.setattr(config, "settings_path", settings_path)


@pytest.fixture
def module_threading(monkeypatch):
    """Swap threading names for ONE module under test, never for the standard library.

    `monkeypatch.setattr(mod.threading, "Thread", Fake)` replaces `threading.Thread` for the whole process, because
    `mod.threading` is the stdlib module itself: `threading.Timer.__init__` and thread pools then call the fake and
    raise. That made `test_bundle_same_content_as_serial` fail whenever the radar cache's clean-up timer came due
    inside the patched window (macOS CI, 12-19). Use `module_threading(mod, Thread=Fake)` instead: `mod` sees a stand-in
    whose other names still come from the real module. `name` is the attribute the module imported threading as."""
    import threading
    import types

    def swap(module, name="threading", **fakes):
        real = getattr(module, name)
        assert real is threading, f"{module.__name__}.{name} is not the threading module"
        shim = types.SimpleNamespace(**{k: v for k, v in vars(threading).items() if not k.startswith("__")})
        for k, v in fakes.items():
            assert hasattr(threading, k), k
            setattr(shim, k, v)
        monkeypatch.setattr(module, name, shim)
        return shim
    return swap
