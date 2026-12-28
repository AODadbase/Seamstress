"""tools/ui_skip_guard.py：CI 的 ui-tests job 用它防止 tests/ui 静默跳过（2026-12-28）。"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ui_skip_guard as G  # noqa: E402

MODS = sorted(os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ROOT, "tests", "ui", "test_*.py")))


def _xml(tmp_path, cases):
    p = tmp_path / "j.xml"
    p.write_text("<testsuites><testsuite>" + "".join(cases) + "</testsuite></testsuites>", encoding="utf-8")
    return str(p)


def _ok(m, n=1):
    return "".join(f'<testcase classname="tests.ui.{m}" name="t{i}"/>' for i in range(n))


def test_all_files_ran_passes(tmp_path):
    assert G.main([_xml(tmp_path, [_ok(m) for m in MODS])]) == 0


def test_module_skipped_because_playwright_missing_fails(tmp_path):
    skip = ('<testcase classname="" name="tests.ui.%s"><skipped message="collection skipped">'
            "Skipped: could not import 'playwright.sync_api': No module named 'playwright'</skipped></testcase>" % MODS[0])
    assert G.main([_xml(tmp_path, [skip] + [_ok(m) for m in MODS[1:]])]) == 1


def test_file_not_collected_fails(tmp_path):
    assert G.main([_xml(tmp_path, [_ok(m) for m in MODS[1:]])]) == 1


def test_whole_file_skipped_for_other_reason_fails(tmp_path):
    skip = f'<testcase classname="tests.ui.{MODS[0]}" name="t"><skipped message="slow: run with --runslow"/></testcase>'
    assert G.main([_xml(tmp_path, [skip] + [_ok(m) for m in MODS[1:]])]) == 1


def test_too_many_skipped_cases_fails(tmp_path):
    many = "".join(f'<testcase classname="tests.ui.{MODS[0]}" name="s{i}"><skipped message="x"/></testcase>' for i in range(G.MAX_SKIPPED + 1))
    assert G.main([_xml(tmp_path, [many] + [_ok(m) for m in MODS])]) == 1


def test_missing_xml_fails(tmp_path):
    assert G.main([str(tmp_path / "nope.xml")]) == 1
