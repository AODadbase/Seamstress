"""名人堂称号：每个称号一枚自己的刺绣字形（George 12-21："就算都是王冠，也得把王冠差异化"）。

映射在 tools/hof_icon_map.TITLE_GLYPHS（键 = 称号 id），生成进 ui/hof_icons.js 的 HOF_ICON_NAMES；fame.js 的 emblem() 按称号 id 取。
"""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from hof_icon_map import TITLE_GLYPHS  # noqa: E402
from seamstress import title_visual as V  # noqa: E402

UI = os.path.join(ROOT, "seamstress", "ui")


def _js_names_and_glyphs():
    src = open(os.path.join(UI, "hof_icons.js"), encoding="utf-8").read()
    names = json.loads(re.search(r"const HOF_ICON_NAMES = (\{.*?\});\n", src, re.S).group(1))
    glyphs = set()
    for f in ("hof_icons_seam.js", "hof_icons.js"):
        s = open(os.path.join(UI, f), encoding="utf-8").read()
        glyphs |= set(json.loads(re.search(r"Object\.assign\(\(typeof HOF_GLYPHS[^)]*\) \|\| \{\}, (\{.*?\})\);\n", s, re.S).group(1)))
    return names, glyphs


def test_every_title_has_its_own_glyph():
    assert set(TITLE_GLYPHS) == set(V.TITLES), "称号目录和字形映射不一致：新称号要先在 TITLE_GLYPHS 里登记字形"
    names, glyphs = _js_names_and_glyphs()
    got = {t: names.get(t) for t in V.TITLES}
    assert all(got.values()), [t for t, g in got.items() if not g]
    assert all(g in glyphs for g in got.values()), [t for t, g in got.items() if g not in glyphs]
    dup = {}
    for t, g in got.items():
        dup.setdefault(g, []).append(t)
    assert not [v for v in dup.values() if len(v) > 1], "两个称号共用同一枚字形"


def test_fame_reads_title_glyph_not_family():
    src = open(os.path.join(UI, "fame.js"), encoding="utf-8").read()
    body = src[src.index("function emblem("):src.index("function tierCounts(")]
    assert "titleGlyph(id)" in body and "FAM_GLYPH[" not in body
