"""跑 tests/pengu_plugin_test.mjs（Pengu 插件的等待逻辑）。没有 node 就跳过。"""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.skipif(not shutil.which("node"), reason="没有 node")
def test_pengu_plugin_js():
    r = subprocess.run(["node", os.path.join("tests", "pengu_plugin_test.mjs")], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
