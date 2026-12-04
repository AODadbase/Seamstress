"""重新生成 seamstress/ui/hof_icons.js。

用法：npm pack @iconify-json/game-icons，解压后：
    python3 tools/gen_hof_icons.py path/to/package/icons.json
图标映射在 tools/hof_icon_map.py（id -> game-icons 名字）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hof_icon_map import M  # noqa: E402

d = json.load(open(sys.argv[1], encoding="utf-8"))
ic, al = d["icons"], d.get("aliases", {})
body = {k: (ic[v] if v in ic else ic[al[v]["parent"]])["body"] for k, v in M.items()}
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seamstress", "ui", "hof_icons.js")
with open(out, "w", encoding="utf-8") as f:
    f.write("// 称号 / 成就图标：Game-icons.net（https://game-icons.net），作者 Lorc、Delapouite 等，CC BY 3.0。\n"
            "// 由 @iconify-json/game-icons 生成，viewBox 0 0 512 512。\n")
    f.write("const HOF_ICONS = " + json.dumps(body, ensure_ascii=False, separators=(",", ":")) + ";\n")
    f.write("const HOF_ICON_NAMES = " + json.dumps(M, ensure_ascii=False, separators=(",", ":")) + ";\n")
print(len(body), "icons ->", out)
