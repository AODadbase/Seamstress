"""粉笔字体子集（gate U1 Tester 重要 1）：5 种语言的 chalk_* 文案都在子集里，--check 不再只看 zh / en。"""
from __future__ import annotations

import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import subset_font  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node to read i18n.js")


def test_check_passes_for_all_languages():
    assert subset_font.check() == []


def test_chalk_strings_cover_five_languages_and_scripts():
    chalk = subset_font.i18n_chalk()
    assert sorted(chalk) == sorted(subset_font.LANGS)
    used = set("".join(v for vals in chalk.values() for v in vals))
    # 每种文字系统至少有一个字真的被检查到：拉丁扩展、假名、谚文、汉字
    assert any("À" <= c <= "ɏ" for c in used)
    assert any("぀" <= c <= "ヿ" for c in used)
    assert any("가" <= c <= "힯" for c in used)
    assert any("一" <= c <= "鿿" for c in used)
