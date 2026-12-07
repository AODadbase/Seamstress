"""gen_hof_icons.py --check 的 pytest 包装（P9 遗留；gate U4 PM 裁定 1、2）。

608 个族（achgen.families(include_hidden=True)）都有字形；每个 -s 简化字形最小特征 ≥ 1.5 徽章单位；
生成物的键表与 tools/ 里的映射同步；许可分文件正确（全自绘 → hof_icons_seam.js，含 game-icons 部件 → hof_icons.js）。
不需要 game-icons 源包（节点比要 --icons 才算，这里不查）。
"""
import json
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
G = pytest.importorskip("gen_hof_icons")


def _file_glyphs(name):
    src = open(os.path.join(G.UI, name), encoding="utf-8").read()
    return set(json.loads(re.search(r"Object\.assign\(\(typeof HOF_GLYPHS[^)]*\) \|\| \{\}, (\{.*?\})\);\n", src, re.S).group(1)))


def test_check_exits_zero(tmp_path, capsys):
    out = tmp_path / "check.json"
    rc = G.check(out=str(out))
    d = json.load(open(out, encoding="utf-8"))
    assert not d["missing"], f"缺字形的族：{d['missing'][:20]}"
    assert not d["thin"], f"-s 最小特征 < {G.MIN_FEATURE}：{d['thin']}"
    assert rc == 0 and d["families"] >= 608
    assert G.MIN_FEATURE == 1.5


def test_names_in_sync_with_tools():
    _, names = G._ui_glyphs()
    assert names == G.keymap(), "hof_icons.js 的 HOF_ICON_NAMES 和 tools/ 映射不同步：重新运行 tools/gen_hof_icons.py"


def test_licence_split_and_banned():
    seam, gi = _file_glyphs("hof_icons_seam.js"), _file_glyphs("hof_icons.js")
    assert not seam & gi
    assert all(G.is_seam(n) for n in seam), "自绘文件里混进了 game-icons 派生字形"
    assert not any(G.is_seam(n) for n in gi), "CC-BY 文件里有全自绘字形"
    assert not {c for n in seam | gi for c in G.components(n)} & set(G.BANNED)
    # 合成字形的标记只能是已定义的系列标记 / pips / 角标
    from hof_compose import MARKS
    for n in seam | gi:
        for m in G.parts(n)[1]:
            m = m.removesuffix("@tl")
            assert m in MARKS or re.fullmatch(r"pips[2-5]", m) or m.startswith(("gi:", "seam:")), (n, m)
