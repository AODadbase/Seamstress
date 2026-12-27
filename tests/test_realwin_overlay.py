"""真窗口回归（2026-12-27 George：「Windows 上赛后小窗不够大、底部被盖住，以后不能再犯」）：在 CI 的 Windows / Mac 上
用真 pywebview 建赛后小窗，量页面可见区 = 请求的大小（默认、拖边角之后、记住的大小）。探针在 tests/realwin_overlay.py。

只在设了 SEAMSTRESS_REAL_WINDOW=1 时跑（.github/workflows/tests.yml 的「Real mini window size」一步；本地 / Linux 没有窗口环境，跳过）。
同一步还用 SEAMSTRESS_REALWIN_NOFIX=1 跑一遍「关掉修复」：Windows 上必须是红的（证明这个测试真能抓到 2026-12-27 那个病）。"""
import json
import os
import subprocess
import sys

import pytest

REAL = os.environ.get("SEAMSTRESS_REAL_WINDOW") == "1"
pytestmark = pytest.mark.skipif(not REAL, reason="真窗口回归只在 CI 的 Windows / Mac 上跑（SEAMSTRESS_REAL_WINDOW=1）")
PROBE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "realwin_overlay.py")


def _run(nofix=False):
    env = dict(os.environ, PYTHONUTF8="1")
    if nofix:
        env["SEAMSTRESS_REALWIN_NOFIX"] = "1"
    r = subprocess.run([sys.executable, PROBE], capture_output=True, text=True, timeout=170, env=env)
    print(r.stdout[-4000:])
    print(r.stderr[-4000:])
    line = next((ln for ln in reversed(r.stdout.splitlines()) if ln.startswith("REALWIN {")), None)
    assert line, f"探针没有输出结果（退出码 {r.returncode}）"
    return r.returncode, json.loads(line[len("REALWIN "):])


def test_real_overlay_window_shows_its_whole_page():
    code, out = _run()
    bad = [s for s in out["steps"] if not s["ok"]]
    assert code == 0 and out["ok"] and not bad and "error" not in out, out


@pytest.mark.skipif(sys.platform != "win32", reason="只有 Windows 有这个病：关掉修复后 Mac 本来就是对的")
def test_without_the_fix_windows_is_short():
    """对照组：关掉修复后，Windows 默认弹出的可见区必须比请求的小（否则上面那条测试抓不到 2026-12-27 的病）。"""
    _code, out = _run(nofix=True)
    first = next(s for s in out["steps"] if s["step"] == "default")
    assert not first["ok"] and first["got"][1] < first["want"][1], out
