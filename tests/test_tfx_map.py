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
    assert rep["count"] == len(FC.IDS) == 104


def test_committed_map_is_up_to_date():
    rows, _rep = _rows()
    with open(G.OUT_JS, encoding="utf-8") as f:
        assert f.read() == G.render_js(rows), "tfx_map.js 过期：python3 tools/gen_tfx_map.py"


def test_map_ids_and_tiers_match_catalog():
    with open(G.OUT_JS, encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("T:{") + 2: src.rindex("}}")]
    T = json.loads(body + "}")
    assert list(T) == list(FC.IDS)
    F = json.loads(re.search(r"F:(\[[^\]]*\])", src).group(1))
    ti = F.index("tier")
    for tid, row in T.items():
        assert row[ti] == FC.rarity(tid), tid
