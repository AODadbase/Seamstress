"""gen_hof_icons.py --check 的 pytest 包装（P9 遗留；gate U4 PM 裁定 1、2）。

608 个族（achgen.families(include_hidden=True)）都有字形；每个 -s 简化字形最小特征 ≥ 1.5 徽章单位；
无关族不共用字形（同义族白名单 SHARED_OK，U4 r2）；生成物的键表与 tools/ 里的映射同步；许可分文件正确（全自绘 → hof_icons_seam.js，含 game-icons 部件 → hof_icons.js）。
不需要 game-icons 源包（节点比要 --icons 才算，这里不查）。
"""
import json
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
try:                                   # cairosvg 缺 libcairo 时抛 OSError 而不是 ImportError（Windows 常见）
    import gen_hof_icons as G
except (ImportError, OSError) as e:    # CI 的 macOS 任务设了 SEAMSTRESS_REQUIRE_ICON_CHECK=1：那里必须真跑，不许跳过
    if os.environ.get("SEAMSTRESS_REQUIRE_ICON_CHECK") == "1":
        raise
    pytest.skip(f"gen_hof_icons 依赖不全：{e}", allow_module_level=True)


def _file_glyphs(name):
    src = open(os.path.join(G.UI, name), encoding="utf-8").read()
    return set(json.loads(re.search(r"Object\.assign\(\(typeof HOF_GLYPHS[^)]*\) \|\| \{\}, (\{.*?\})\);\n", src, re.S).group(1)))


def test_check_exits_zero(tmp_path, capsys):
    out = tmp_path / "check.json"
    rc = G.check(out=str(out))
    d = json.load(open(out, encoding="utf-8"))
    assert not d["missing"], f"缺字形的族：{d['missing'][:20]}"
    assert not d["thin"], f"-s 最小特征 < {G.MIN_FEATURE}：{d['thin']}"
    assert not d["shared"], f"无关族共用字形（不在 SHARED_OK 白名单）：{d['shared']}"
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


def test_unrelated_families_must_not_share_a_glyph():
    """U4 r2（PM 终审 U4 r1 §3）：--check 的"无关族不同字形"规则本身——白名单外的共用被抓到，ptx_X / pts_X 合并，白名单内放行。"""
    names = {"feeds": "yarn", "ptx_feed_squad": "yarn", "pts_feed_squad": "yarn", "ptx_greedy_squad": "yarn", "cs": "wheat", "ptx_farmers": "wheat"}
    bad = G.shared_unrelated(names, list(names))
    assert bad == [("yarn", ["feeds", "ptx_feed_squad", "ptx_greedy_squad"])]
    del names["ptx_greedy_squad"]
    assert G.shared_unrelated(names, list(names)) == []
    # 白名单只放同义族：每组都是真实存在的族，且每组至多一个个人成就（不是"顺手放行"的大杂烩）
    from seamstress import achgen
    fams = {re.sub(r"^pts_", "ptx_", f["family"]) for f in achgen.families(include_hidden=True)}
    for grp in G.SHARED_OK:
        assert set(grp) <= fams and len(grp) == 2, grp


def test_tier_only_exception_is_exactly_the_kiwi_tier_trio():
    """PM 12-19：唯一的"只差档位"例外——海克斯常客三族共用银餐盖，档位交给徽章外形 + 颜色。只此一组、只此三族。"""
    assert G.SHARED_OK_TIER_ONLY == (("kiwi_tier_silver", "kiwi_tier_gold", "kiwi_tier_prism"),)
    trio = G.SHARED_OK_TIER_ONLY[0]
    assert not set(trio) & {f for grp in G.SHARED_OK for f in grp}
    km = G.keymap()
    assert all(f in km for f in trio), "例外里的族必须是映射键"
    assert {km[f] for f in trio} == {"seam-cloche"}, "三族必须共用同一枚字形（银餐盖）"
    assert "seam-goldfish" not in km.values() and "seam-disco-ball" not in km.values()
    # 族表里一旦有 kiwi_tier_*（成就 PR 96 合入后），三族都得在（去掉 @季 后缀再比）
    from seamstress import achgen
    fams = {f["family"].split("@")[0] for f in achgen.families(include_hidden=True)}
    if any(f.startswith("kiwi_tier_") for f in fams):
        assert set(trio) <= fams, set(trio) - fams


def test_tier_only_exception_does_not_leak():
    """例外只放这三族：带 @季 后缀的同族合并后放行；第四个 kiwi 族也用银餐盖 → 照样被抓。"""
    names = {"kiwi_tier_silver": "seam-cloche", "kiwi_tier_gold": "seam-cloche", "kiwi_tier_prism": "seam-cloche"}
    fams = ["kiwi_tier_silver@k16_24", "kiwi_tier_gold@k16_24", "kiwi_tier_prism@k16_24", "kiwi_tier_gold@k17_1"]
    assert G.shared_unrelated(names, fams) == []
    names["kiwi_codex"] = "seam-cloche"
    assert G.shared_unrelated(names, fams + ["kiwi_codex@k16_24"]) == [
        ("seam-cloche", ["kiwi_codex", "kiwi_tier_gold", "kiwi_tier_prism", "kiwi_tier_silver"])]


def test_r2_redraws_are_seamstress_drawn():
    """U4 r2：盲测误读的部件全部换成自绘字形，旧部件不再出现在任何键里（只换某键的除外，见 R2_KEYS）。"""
    from hof_glyphs_seam import REDRAW, R2_KEYS
    km = G.keymap()
    used = {c for v in km.values() for c in G.components(v)}
    kept = {c for v in R2_KEYS.values() for c in G.components(v)}           # R2_KEYS 显式保留的旧部件（hx_five_roles_day 的太阳角标）
    assert not (set(REDRAW) & used) - kept, (set(REDRAW) & used) - kept
    assert all(G.is_seam(v) or "gi:" in v for v in R2_KEYS.values())


def test_r3_spree_relay_own_glyph_and_quadra_vs_lanes():
    """U4 r3：连杀接力不借连胜的火焰（白名单里不再有这对）；盲测互换的 02 五路齐全 / 22 四杀 用不同母题（地图 vs 针冠）。"""
    _, names = G._ui_glyphs()
    assert not any("ptx_spree_relay" in grp for grp in G.SHARED_OK)
    assert names["ptx_spree_relay"] == "seam-relay-baton" != G.ui_glyph_name(names, "streak")
    assert names["tx_every_lane"] == "seam-five-lanes" and G.ui_glyph_name(names, "quadras") == "seam-pin-crown-4"
