"""海克斯图鉴徽章：badge.js 的等级小牌（o.level）+ kiwi_aug 通用占位字形。设计记录：seamstress-design/codex-badge/DESIGN.md。

1. level ∈ {1, 2, 3} 在 ≥ 25px 画一块小牌（.bdg-lv），竖笔数 = 等级；≤ 24px 不画；封口不画；未解锁是粉笔版。
2. 没有 level（或不是 1 / 2 / 3）时输出和加 level 之前逐字相同：tests/fixtures/badge_nolevel_golden.json 是改之前的
   badge.js（PR 80 head f4c39e3）对同一组参数的 sha256；PR B2 有意改了 25–40px 已解锁棱彩的彩膜和描边，那 72 组按新输出重写（其余逐字未变）。
3. 小牌在 viewBox 里整屏幕像素对齐（40px 下坐标是 2.4 的整数倍），不出 96 方框，避开左上（隐藏燕尾布标）和右上（新线结）。
4. label() 带上等级（i18n 键 badge_level，五种语言）；图鉴 id kiwi_aug_{赛季}_{海克斯}_{等级} 落到族 kiwi_aug 的字形。"""
import hashlib
import itertools
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from badge_node import NODE, ROOT, run  # noqa: E402

pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")
GOLDEN = os.path.join(ROOT, "tests", "fixtures", "badge_nolevel_golden.json")


def combos():
    """无等级的参数组合（和金样一一对应；顺序固定）。"""
    out = []
    for tier, state, size, hid, new, fam, extra in itertools.product(
            ("silver", "gold", "prism"), ("unlocked", "locked", "sealed"), (20, 24, 32, 40, 64, 96, 128),
            (False, True), (False, True), ("kiwi_aug_collect", "carry", "nope_family"),
            ({}, {"owner": "other"}, {"cid": 17, "cat": "a_champ"})):
        out.append({"rarity": tier, "state": state, "size": size, "hidden": hid, "isNew": new, "family": fam, **extra})
    return out


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def test_absent_level_is_byte_identical():
    cs = combos()
    gold = json.load(open(GOLDEN, encoding="utf-8"))
    assert len(gold) == len(cs)
    # 没有 level、level 为空 / 0 / 4 / "x"，都和改之前逐字相同
    for variant in ({}, {"level": None}, {"level": 0}, {"level": 4}, {"level": "x"}):
        got = run([("svg", {**o, **variant}, None) for o in cs])
        bad = [i for i, s in enumerate(got) if _h(s) != gold[i]]
        assert not bad, f"{variant}: {len(bad)} 个输出变了，例如 {cs[bad[0]]}"


def _tab(svg):
    m = re.search(r'<g class="bdg-lv">(.*?)</g>', svg)
    return m and m.group(1)


@pytest.mark.parametrize("size", (32, 40, 64, 96, 128))
def test_plate_renders_levels(size):
    calls = [("svg", {"rarity": r, "state": "unlocked", "size": size, "family": "kiwi_aug", "level": lv}, None)
             for r in ("silver", "gold", "prism") for lv in (1, 2, 3)]
    for (_, o, _l), s in zip(calls, run(calls)):
        tab = _tab(s)
        assert tab, o
        rects = re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', tab)
        # 包边 + 布面 + 上下衬线 + 竖笔 × 等级
        assert len(rects) == 4 + o["level"], (o, len(rects))
        k = 96 / size
        for x, y, w, h in rects:
            x, y, w, h = map(float, (x, y, w, h))
            assert x >= 48 and y >= 48, "小牌在右下象限（避开左上隐藏布标、右上新线结）"
            assert x + w <= 96.01 and y + h <= 96.01
            for v in (x, y, w, h):                     # 整屏幕像素
                assert abs(v / k - round(v / k)) < .02, (o, v)
        assert 'fill="var(--lace)"' in tab and 'fill="var(--bg-deep)"' in tab
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b|rgba?\(", tab), "颜色只用 token"


def test_plate_width_grows_with_level_and_ii_iii_distinct_at_40():
    calls = [("svg", {"rarity": "gold", "size": 40, "family": "kiwi_aug", "level": lv}, None) for lv in (1, 2, 3)]
    widths = [float(re.search(r'width="([\d.]+)"', _tab(s)).group(1)) / 2.4 for s in run(calls)]
    assert widths == sorted(widths) and len(set(widths)) == 3
    assert widths[0] >= 7, "40px 下最窄的小牌也 ≥ 7px"


def test_no_plate_at_24_or_below_and_when_sealed():
    calls = [("svg", {"rarity": r, "state": st, "size": z, "family": "kiwi_aug", "level": 3}, None)
             for r in ("silver", "gold", "prism") for st in ("unlocked", "locked", "sealed") for z in (16, 20, 24)]
    calls += [("svg", {"rarity": r, "state": "sealed", "size": z, "family": "kiwi_aug", "level": 2}, None)
              for r in ("silver", "gold", "prism") for z in (40, 96)]
    assert not any("bdg-lv" in s for s in run(calls))


def test_locked_plate_is_chalk():
    s = run([("svg", {"rarity": "prism", "state": "locked", "size": 40, "family": "kiwi_aug", "level": 2}, None)])[0]
    tab = _tab(s)
    assert 'fill="var(--chalk)"' in tab and 'fill="var(--surface-3)"' in tab and "--lace" not in tab


def test_plate_drawn_over_lace_and_under_new_knot():
    s = run([("svg", {"rarity": "prism", "size": 40, "family": "kiwi_aug", "level": 1, "hidden": True, "isNew": True}, None)])[0]
    assert s.index("bdg-lace") < s.index("bdg-lv") < s.index("bdg-new")
    s = run([("svg", {"rarity": "gold", "size": 96, "family": "kiwi_aug", "level": 1, "cid": 17}, None)])[0]
    assert "bdg-champ" not in s, "图鉴不挂英雄补丁（同在右下）"


def test_label_has_level_in_every_language():
    o = {"name": "X", "rarity": "gold", "state": "unlocked", "level": 3}
    langs = ("zh", "en", "es", "ja", "ko")
    got = run([("label", o, l) for l in langs] + [("label", {**o, "level": None}, "en")])
    assert got[0] == "X · 黄金 · 等级 III · 已解锁"
    assert got[1] == "X · Gold · Level III · Unlocked"
    for s in got[:5]:
        assert "III" in s and "badge_level" not in s
    assert "Level" not in got[5]


def test_codex_ids_resolve_to_family_glyph():
    calls = [("svg", {"rarity": "silver", "size": 40, "family": f}, None)
             for f in ("kiwi_aug", "kiwi_aug_s1_1234_1", "kiwi_aug_s1_some_aug_3", "kiwi_aug_collect")]
    out = run(calls)
    assert "bdg-g-seam-spark-crystal-s" in out[0]
    assert out[1] == out[0] == out[2]
    assert "seam-marble-jar" in out[3], "已有的 kiwi_aug_* 族不受影响"
