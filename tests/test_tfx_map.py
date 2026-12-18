"""U6（Amendment 8c / 分镜 §6a）：称号 ID 横幅特效参数表 ui/tfx_map.js。

1. 生成器自检全过：104 条、与 fame_catalog.IDS 同序；签名不重复；名字区 / 默契行对比度；棱彩独占色；没有只靠颜色区分的条目。
2. 仓库里的 tfx_map.js 与生成器输出逐字一致（手改会被抓到）。
3. 档位 = 称号稀有度（白银 / 黄金 / 棱彩），黄金只给稀有档（gold 不出现在白银的线色里，由生成器 silver_gold_edge 保证）。"""
import importlib.util
import json
import os
import re

from seamstress import fame_catalog as FC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("gen_tfx_map", os.path.join(ROOT, "tools", "gen_tfx_map.py"))
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)


def _rows():
    rows = G.build(ROOT)
    return rows, G.validate(rows)


def test_generator_self_check_passes():
    rows, rep = _rows()
    assert G.check(rows, rep) == []
    assert rep["count"] == len(FC.IDS) - len(G.PENDING) == 104


def test_committed_map_is_up_to_date():
    rows, _rep = _rows()
    with open(G.OUT_JS, encoding="utf-8") as f:
        assert f.read() == G.render_js(rows), "tfx_map.js 过期：python3 tools/gen_tfx_map.py"


def test_map_ids_and_tiers_match_catalog():
    with open(G.OUT_JS, encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("T:{") + 2: src.rindex("}}")]
    T = json.loads(body + "}")
    assert list(T) == [t for t in FC.IDS if t not in G.PENDING] and G.PENDING <= set(FC.IDS)
    F = json.loads(re.search(r"F:(\[[^\]]*\])", src).group(1))
    ti = F.index("tier")
    for tid, row in T.items():
        assert row[ti] == FC.rarity(tid), tid


def test_every_particle_kind_is_drawn_and_no_texture_is_tiled():
    """WS5：映射表里用到的每种粒子在 tfx.js 里都必须有画法。
    2.2（BACKLOG-2.2 0-d）：横幅 / 布样里不再用 SVG <pattern> 平铺纹理（George："不是平铺"）；称号出场改由 tframe.js 的全屏画框承担。
    每个称号仍有一个非颜色的签名：绣章（EMB）。"""
    with open(G.OUT_JS, encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("T:{") + 2: src.rindex("}}")]
    T = json.loads(body + "}")
    F = json.loads(re.search(r"F:(\[[^\]]*\])", src).group(1))
    with open(os.path.join(ROOT, "seamstress", "ui", "tfx.js"), encoding="utf-8") as f:
        js = f.read()
    assert "<pattern" not in js and "patternUnits" not in js and "function texture(" not in js
    part_src = js[js.index("function particle("): js.index("const DRIFT")]
    part_kinds = set(re.findall(r"case '(\w+)'", part_src))
    emb = set(re.findall(r"^\s{2}(hf_\w+): K =>", js, re.M))
    for tid, row in T.items():
        part = row[F.index("part")]
        assert part == "none" or part in part_kinds, (tid, part)
        assert tid in emb, tid
