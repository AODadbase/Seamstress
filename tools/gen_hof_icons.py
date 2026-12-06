"""重新生成 seamstress/ui/hof_icons.js 与 hof_icons_seam.js（gate U1 Improver §1 纹章处理规则）。

用法（开发期工具；依赖 cairosvg、opencv-python-headless、scipy、potracer，都不进运行时）：
    npm pack @iconify-json/game-icons，解压后：
    python3 tools/gen_hof_icons.py path/to/package/icons.json

键 → 字形：tools/hof_icon_map.py（id → game-icons 名字），再被 tools/hof_glyphs_seam.py 的 SEAM_KEYS 覆盖
（35 个禁用 / 语气不符的字形、53 个键，换成 Seamstress 自绘字形）。

管线（每个字形都走同一条，保留的 game-icons 字形和自绘字形一样）：
  1. 栅格化到 512²（四周留 48 的边，好放缝线描边），白底黑墨，阈值 50%。
  2. 完整版 d：开运算（圆盘半径 OPEN = 8）去掉细刻线、阴影线、碎齿，再闭运算（CLOSE = 8）补回、磨圆内角；
     描摹用 potrace alphamax 1.3（尖角全部磨成曲线 = "尖刺磨圆"）。
  3. 简化版 s（≤ 40px 用）：开 / 闭半径 24 → 10 里取保住 ≥ 80% 墨量的最大值，降到 64 网格再描摹（40px 下字形只有 12.5px，64 网格仍是显示分辨率的 5 倍）（节点数见 --stats）。
  4. 缝线描边 o（≥ 64px 用）：填满孔洞后外扩 OFFSET = 27（= 徽章 viewBox 96 里的 1.6），只描外轮廓。
输出：坐标为 512 网格整数的相对路径。HOF_GLYPHS[name] = [d, s, o]；HOF_ICON_NAMES[key] = name；
HOF_ICONS[key]（旧窗口的 mask 图标用）由 hof_icons.js 在加载时从 HOF_GLYPHS 拼出来。
许可：game-icons 派生字形写进 hof_icons.js（CC-BY-3.0，署名不变）；自绘字形写进 hof_icons_seam.js（LicenseRef-Seamstress-Original）。
"""
from __future__ import annotations

import io
import json
import os
import re
import sys

import cairosvg
import cv2
import numpy as np
import potrace
from PIL import Image
from scipy import ndimage as ndi

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hof_glyphs_seam import BANNED, SEAM, SEAM_KEYS  # noqa: E402
from hof_icon_map import M  # noqa: E402

UI = os.path.join(os.path.dirname(HERE), "seamstress", "ui")
PAD, N = 48, 512
OPEN, CLOSE, OFFSET = 8, 8, 27
OPEN_S, CLOSE_S = (24, 20, 16, 12, 10), 10          # 简化版的候选开 / 闭半径（大 → 小）


def raster(body: str) -> np.ndarray:
    s = N + 2 * PAD
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-PAD} {-PAD} {s} {s}" width="{s}" height="{s}" color="#000">'
           f'<rect x="{-PAD}" y="{-PAD}" width="{s}" height="{s}" fill="#fff"/>{body}</svg>')
    a = np.asarray(Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("L"))
    return a < 128


def _disk(r):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def morph(m, op, r):
    return cv2.morphologyEx(m.astype(np.uint8), op, _disk(r)) > 0


def treat(m, o, c):
    return morph(morph(m, cv2.MORPH_OPEN, o), cv2.MORPH_CLOSE, c)


def trace(m, opt=.5, turd=64, outer_only=False, f=1) -> tuple[str, int]:
    if f > 1:                                  # 简化版：先降到 1/f 网格再描摹（节点更少，坐标再乘回 f）
        h = m.shape[0] // f
        m = cv2.resize(m.astype(np.float32), (h, h), interpolation=cv2.INTER_AREA) > .5
    # potracer 把 False 当墨（和 C 版 potrace 相反），所以传反相图
    plist = potrace.Bitmap(~m).trace(turdsize=turd, alphamax=1.3, opticurve=True, opttolerance=opt)
    out, nodes = [], 0
    for curve in plist:
        if outer_only and _area(curve) < 0:
            continue

        seg = []
        for s in curve.segments:
            if s.is_corner:
                seg.append(("L", [s.c])); seg.append(("L", [s.end_point]))
            else:
                seg.append(("C", [s.c1, s.c2, s.end_point]))
        cur = (round(curve.start_point.x * f - PAD), round(curve.start_point.y * f - PAD))
        d = f"M{cur[0]} {cur[1]}"
        for cmd, ps in seg:
            nodes += 1
            q = [(round(p.x * f - PAD), round(p.y * f - PAD)) for p in ps]
            rel = [(x - cur[0], y - cur[1]) for x, y in q]
            d += cmd.lower() + " ".join(f"{x} {y}" for x, y in rel)
            cur = q[-1]
        out.append(d + "z")
    d = "".join(out)
    d = re.sub(r" -", "-", d)
    return d, nodes


def _area(curve) -> float:
    p = [curve.start_point] + [s.end_point for s in curve.segments]
    return sum(p[i].x * p[i + 1].y - p[i + 1].x * p[i].y for i in range(len(p) - 1))


_ARGS = {"m": 2, "l": 2, "t": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "a": 7, "z": 0}


def seg_count(body: str) -> int:
    """源字形的节点数 = 路径段数（game-icons 的路径大量省略重复的命令字母，按参数个数数）。"""
    n = 0
    for d in re.findall(r'\bd="([^"]+)"', body):
        for cmd, args in re.findall(r"([MmLlTtHhVvCcSsQqAaZz])([^MmLlTtHhVvCcSsQqAaZz]*)", d):
            k = _ARGS[cmd.lower()]
            n += max(1, len(re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", args)) // k) if k else 0
    return n


def glyph(body: str) -> dict:
    m = raster(body)
    full = treat(m, OPEN, CLOSE)
    # 简化版：开 / 闭半径从 OPEN_S 往下试，取能保住完整版 ≥ 80% 墨量的最大半径（最小特征 ≥ 4.0 = 512 网格 68；
    # 半径越大节点越少）；一个都保不住时退回完整版的形态，只靠低分辨率描摹合并节点。
    small, r_s = full, 0
    for r in OPEN_S:
        cand = treat(m, r, min(r, CLOSE_S))       # 闭运算半径封顶：大半径闭运算会把孔和间隙糊平（砖墙 → 方块、纽扣罐 → 方块）
        if cand.sum() >= .8 * full.sum():
            small, r_s = cand, r
            break
    ring = morph(ndi.binary_fill_holes(full), cv2.MORPH_DILATE, OFFSET)
    d, nd = trace(full)
    s, ns = trace(small, opt=1.2, turd=12, f=8)
    o, _ = trace(ring, opt=1.2, turd=900, outer_only=True)
    src_nodes = seg_count(body)
    return {"d": d, "s": s, "o": o, "nodes": nd, "nodes_s": ns, "r_s": r_s, "src_nodes": src_nodes, "ink": int(full.sum()), "ink_src": int(m.sum())}


def keymap() -> dict:
    km = dict(M)
    km.update(SEAM_KEYS)
    bad = sorted({v for v in km.values() if v in BANNED})
    if bad:
        raise SystemExit(f"禁用字形仍被引用：{bad}")
    return km


def main(path: str, stats: bool = False) -> None:
    d = json.load(open(path, encoding="utf-8"))
    ic, al = d["icons"], d.get("aliases", {})
    km = keymap()
    names = sorted(set(km.values()))
    out_gi, out_seam, st = {}, {}, {}
    for n in names:
        if n in SEAM:
            body = SEAM[n]
        else:
            body = (ic[n] if n in ic else ic[al[n]["parent"]])["body"]
        r = glyph(body)
        (out_seam if n in SEAM else out_gi)[n] = [r["d"], r["s"], r["o"]]
        st[n] = {k: r[k] for k in ("nodes", "nodes_s", "r_s", "src_nodes", "ink", "ink_src")}
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(UI, "hof_icons_seam.js"), "w", encoding="utf-8") as f:
        f.write("// 称号 / 成就纹章：Seamstress 自绘字形（gate U1 Improver §1 替换表，LicenseRef-Seamstress-Original）。\n"
                "// 由 tools/gen_hof_icons.py 从 tools/hof_glyphs_seam.py 生成；[完整 d, 简化 s（≤40px）, 缝线描边 o（≥64px）]，512 网格。\n")
        f.write("var HOF_GLYPHS = Object.assign((typeof HOF_GLYPHS === 'object' && HOF_GLYPHS) || {}, " + dump(out_seam) + ");\n")
    with open(os.path.join(UI, "hof_icons.js"), "w", encoding="utf-8") as f:
        f.write("// 称号 / 成就纹章：Game-icons.net（https://game-icons.net），作者 Lorc、Delapouite 等，CC BY 3.0。\n"
                "// 派生：tools/gen_hof_icons.py 刺绣化处理（开 / 闭运算、磨圆、简化版、缝线描边；gate U1 Improver §1）。512 网格。\n"
                "// 自绘替换字形在 hof_icons_seam.js（要先于本文件加载）。\n")
        f.write("var HOF_GLYPHS = Object.assign((typeof HOF_GLYPHS === 'object' && HOF_GLYPHS) || {}, " + dump(out_gi) + ");\n")
        f.write("const HOF_ICON_NAMES = " + dump(km) + ";\n")
        f.write("const HOF_ICONS = {};\n"
                "for (const k in HOF_ICON_NAMES) { const g = HOF_GLYPHS[HOF_ICON_NAMES[k]]; "
                "if (g) HOF_ICONS[k] = '<path fill=\"currentColor\" fill-rule=\"evenodd\" d=\"' + g[0] + '\"/>'; }\n")
    print(f"{len(km)} keys, {len(names)} glyphs ({len(out_gi)} game-icons, {len(out_seam)} seam)")
    if stats:
        json.dump(st, open(stats, "w"), indent=0)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[2] if len(a) > 2 and a[1] == "--stats" else False)
