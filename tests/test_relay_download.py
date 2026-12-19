"""/dl（Discord /下载 按钮指向的地方）和 /下载 /download 斜杠命令：设备识别、地区分流、退路、限流、不接受外部地址。
在 node 里跑 tests/relay_download_test.mjs；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_download_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"device_detection", "windows_in_china_streams_exe_through_relay", "mac_in_china_streams_dmg",
            "outside_china_redirects_to_github_without_counting", "unknown_region_goes_through_relay",
            "phone_gets_small_page_without_auto_download", "unknown_desktop_gets_page_in_english", "os_param_forces_platform",
            "os_param_cannot_inject", "no_version_falls_back_to_releases", "upstream_failure_falls_back_to_releases",
            "rate_limited_page_for_china", "shares_counter_with_auto_update", "no_store_without_counter_redirects",
            "post_is_not_routed", "download_command_reply_shape", "head_does_not_count_or_fetch"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_download():
    r = subprocess.run([NODE, SCRIPT, JS], capture_output=True, text=True, encoding="utf-8", timeout=120)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED


def test_download_commands_registered_once_and_handled_by_relay():
    import sys
    sys.path.insert(0, os.path.join(ROOT, "cloudbot"))
    import register_commands as rc
    names = [c["name"] for c in rc.commands()]
    assert len(names) == len(set(names)), names                      # 命令表不重复（和 /最近对战 线并行改同一张表）
    by = {c["name"]: c for c in rc.commands()}
    assert {"download", "下载"} <= set(by)
    assert "options" not in by["download"] and "options" not in by["下载"]
    assert by["download"]["description_localizations"]["zh-CN"] == by["下载"]["description"]
    assert all(len(c["description"]) <= 100 for c in rc.commands())   # Discord 上限
    js = open(JS, encoding="utf-8").read()
    assert 'name === "download" || name === "下载"' in js


def test_deploy_gate_runs_download_tests():
    y = open(os.path.join(ROOT, ".github", "workflows", "relay-deploy.yml"), encoding="utf-8").read()
    assert "tests/relay_download_test.mjs" in y and "tests/relay_update_test.mjs" in y
