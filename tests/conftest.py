"""Shared test setup. The whole suite runs offline: the OP.GG reference client (R211) must never reach the network,
so its default transport is replaced with one that fails at once (tests that exercise the client inject their own),
and the spacing between requests (meant for the real server) is off unless a test turns it on."""
import os
import sys
import traceback

import pytest

from seamstress import opgg

# ---- CI 假绿防护（12-20：PR 110 的退出测试留下 App.shutdown 的 15 秒强制退出定时器，os._exit(0) 在半途以 0 码杀掉整个 pytest，
# 没有汇总行，CI 却显示绿）。两层：① 测试期间任何地方调 os._exit → 打印调用栈、以非零码结束；② 会话正常结束才写完成标记，
# tests.yml 在 pytest 之后检查标记存在（和代码无关的保险：不管进程是怎么没的，没走到 sessionfinish 就算失败）。
OS_EXIT_CODE = 86                                       # 被拦下的 os._exit 统一用这个码结束，CI 日志里一眼能认出
DONE_MARK_ENV = "SEAMSTRESS_PYTEST_DONE"               # tests.yml 设成标记文件路径；本地不设就不写
_real_os_exit = os._exit
_config = None
_owner_pid = None  # 只拦截 pytest 主进程；fork 出来的子进程照常退出


def _guarded_os_exit(code=0):
    if os.getpid() != _owner_pid:
        _real_os_exit(code)
    cap = _config and _config.pluginmanager.getplugin("capturemanager")
    if cap:                                             # 先停掉 pytest 的输出捕获，否则调用栈写进临时文件就跟着进程一起没了
        try:
            cap.suspend_global_capture(in_=True)
        except Exception:
            pass
    sys.stderr.write(f"\n[conftest] 测试期间有代码调用了 os._exit({code!r})，这会让 pytest 不出汇总就结束。调用栈：\n")
    traceback.print_stack(file=sys.stderr)
    sys.stderr.flush()
    _real_os_exit(OS_EXIT_CODE)


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get(DONE_MARK_ENV)
    if not path or hasattr(session.config, "workerinput"):   # xdist 的 worker 不写，只有总控进程写
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"exitstatus={int(exitstatus)}\n")


def pytest_unconfigure(config):
    os._exit = _real_os_exit


def pytest_configure(config):
    global _config, _owner_pid
    _config = config
    _owner_pid = os.getpid()
    os._exit = _guarded_os_exit
    config.addinivalue_line("markers", "timing: 依赖指针停留时长 / 动画回调先后 / 帧时序的用例；SEAMSTRESS_D1_CI_SUBSET=1 时 skip，只在本地串行跑（PM 裁定 12-20）")


@pytest.fixture(autouse=True)
def _opgg_offline(monkeypatch):
    def offline(body):
        raise RuntimeError("tests run offline")
    monkeypatch.setattr(opgg, "http_post", offline)
    monkeypatch.setattr(opgg, "SPACING", 0.0)          # politeness spacing between real requests; tests use fake transports


@pytest.fixture(autouse=True)
def _titles_offline(monkeypatch):
    """离线称号：云端机器人查 /cloud/titles 的默认实现在测试里一律立刻失败（不出网）；要测它的用例自己注入 titles_get。"""
    try:
        from cloudbot import main as cloud_main
    except Exception:                                   # 没装 discord.py 等云端依赖时 cloudbot 导入不了，那些用例本来也 skip
        return

    def offline(self, pids):
        raise RuntimeError("tests run offline")
    monkeypatch.setattr(cloud_main.CloudBot, "_titles_get", offline)
    # /语音 上限：写 AI 稿之前问中转的默认实现在测试里当「旧中转」（None，照常写）；要测它的用例自己换 bot.voice_quota
    monkeypatch.setattr(cloud_main.CloudBot, "voice_quota_real", cloud_main.CloudBot.voice_quota, raising=False)
    monkeypatch.setattr(cloud_main.CloudBot, "voice_quota", lambda self, guild_id, match="", peek=False: None)


@pytest.fixture(autouse=True)
def _title_cloud_offline(monkeypatch):
    """离线称号（软件端）：默认的 HTTP 在测试里一律立刻失败；要测它的用例自己注入 http。"""
    from seamstress import title_cloud

    def offline(url, body, timeout):
        raise RuntimeError("tests run offline")
    monkeypatch.setattr(title_cloud, "_http_post", offline)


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


def pytest_addoption(parser):
    parser.addoption("--runslow", action="store_true", default=False,
                     help="also run tests marked slow (full GIF sweeps, byte identity with main)")


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: long-running checks; skipped unless --runslow or SEAMSTRESS_SLOW=1")


def pytest_collection_modifyitems(config, items):
    import os
    if config.getoption("--runslow") or os.environ.get("SEAMSTRESS_SLOW") == "1":
        return
    skip = pytest.mark.skip(reason="slow: run with --runslow (the pinned CI job does)")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _no_ops_switch_env(monkeypatch):
    """运维开关（SEAMSTRESS_REPORT_FLAG / SEAMSTRESS_RADAR_SPIN / SEAMSTRESS_REPORT_MOTION，出卡时现读）不从跑测试的环境里漏进来；要测开关的测试自己 setenv。"""
    monkeypatch.delenv("SEAMSTRESS_REPORT_FLAG", raising=False)
    monkeypatch.delenv("SEAMSTRESS_RADAR_SPIN", raising=False)
    monkeypatch.delenv("SEAMSTRESS_REPORT_MOTION", raising=False)
    # 战报动效的墙钟上限（report_motion.WALL_S，线上默认开着）：测试里关掉，慢 runner / 机器忙时不会随机退回 PR 1；
    # 测墙钟的测试（test_report_motion 里 wall_*）自己 delenv / 换假钟
    monkeypatch.setenv("SEAMSTRESS_REPORT_MOTION_WALL", "off")


@pytest.fixture
def spin_on(monkeypatch):
    """雷达轮换开关打开（charts.RADAR_SPIN = True：置顶第一名 + GIF 逐人轮换，叠放之前的画法）。只给轮换才有的那几条测试用
    （雷达状态缓存 / 清理定时器 / 每个状态的调色板采样 / 轮换的帧数和时长）；叠放之后线上不走这条路，下一个 PR 连代码一起删。"""
    from seamstress import charts
    monkeypatch.setattr(charts, "RADAR_SPIN", True)


@pytest.fixture(scope="module", autouse=True)
def _drop_card_caches():
    """出卡测试模块级的缓存（test_flag_r13._CACHE、test_r13_radar_stack._CACHE）里存着整张画布
    （6 px/u，一张约 60 MB）：一个模块跑完就清掉，整套测试一个进程跑下来内存不往上堆。"""
    yield
    for name in ("test_flag_r13", "test_r13_radar_stack"):
        mod = sys.modules.get(name)
        cache = getattr(mod, "_CACHE", None)
        if isinstance(cache, dict):
            cache.clear()
