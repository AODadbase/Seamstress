"""战报字体：同一串字不混两种字形（George 2026-12-18：称号「无瑕」的「瑕」回退到了另一种字体）。

① 我们自己写的每一串（称号、短评题库、模板、全队一句话、模式名…）用名字 / 称号字体（500）和正文字体（400）画，
   每一串里的汉字都落在同一个字体文件上；
② AI 写的、子集里没有的字：整串回退到正文字体，不在一串中间换字体；
③ 名字字体收齐 GB2312（一级 + 二级）。
"""
from __future__ import annotations

import os
import sys

import pytest

from seamstress import charts as C

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import subset_font as T  # noqa: E402


@pytest.fixture(scope="module")
def ty():
    return C._Type(C.SCALE * C.SS)


def _cjk_paths(ty, s, weight):
    return {path for f, t, role in ty.runs(s, 10, "sans", weight) for path in [f.path] if any(ord(ch) > 0x2E7F for ch in t)}


def test_every_string_we_write_uses_one_cjk_font(ty):
    bad = []
    for s in {x for x in T.report_strings() if x and any(ord(ch) > 0x2E7F for ch in x)}:
        for w in (400, 500):
            if len(_cjk_paths(ty, s, w)) > 1:
                bad.append((w, s))
    assert not bad, bad[:10]


def test_title_with_gb2312_level2_char_stays_in_name_font(ty):
    name = C.font_path("sans", 500)
    assert _cjk_paths(ty, "无瑕 KDA", 500) == {name}


def test_unknown_char_falls_back_for_the_whole_string(ty):
    s = "无瑕䶮"                                            # 䶮：GB2312 外、名字字体里没有
    paths = _cjk_paths(ty, s, 500)
    assert len(paths) == 1 and paths != {C.font_path("sans", 500)}


def test_name_font_has_all_gb2312():
    from fontTools.ttLib import TTFont
    cmap = TTFont(C.font_path("sans", 500)).getBestCmap()
    assert all(ord(c) in cmap for c in T._gb2312(True))
