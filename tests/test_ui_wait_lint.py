"""tools/ui_wait_lint.py：UI 测试里「做完动作 / 固定等待后马上读接口记录」的写法不许再进来（2026-12-29）。"""
import os
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ui_wait_lint as L  # noqa: E402


def _scan(src):
    return L.scan_source(textwrap.dedent(src))


def test_ui_and_flow_tester_are_clean():
    found = L.findings()
    assert found == [], "\n".join(found)


def test_click_then_read_calls_is_flagged():
    hits = _scan("""
        def test_x(P):
            P.p.click("#go")
            assert ("save", {}) in P.calls
        def test_y(P):
            P.p.keyboard.press("End")
            P.p.wait_for_timeout(600)
            saves = calls(P, "settings_patch")
            assert saves == [1]
    """)
    assert [(line, kind) for line, kind, _ in hits] == [(4, "act"), (8, "sleep")], hits


def test_wait_until_is_not_flagged():
    assert _scan("""
        def test_x(P):
            n0 = len(P.calls)
            P.p.click("#go")
            wait_until(P.p, lambda: len(P.calls) > n0)
            assert P.calls[-1] == ("save", {})
        def test_y(P):
            P.p.click("#go")
            got = wait_until(P.p, lambda: calls(P, "save"))
            assert got == [{}]
    """) == []


def test_quiet_is_not_flagged():
    assert _scan("""
        def test_x(P):
            P.p.click("#disabled")
            quiet(P.p, 300, "按钮置灰：不该发请求")
            assert not calls(P, "save")
    """) == []
