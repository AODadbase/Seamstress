"""重新生成 seamstress/ui/hof_icons.js 与 hof_icons_seam.js（gate U1 Improver §1 纹章处理规则）。

用法（开发期工具；依赖 cairosvg、opencv-python-headless、scipy、potracer，都不进运行时）：
    npm pack @iconify-json/game-icons，解压后：
    python3 tools/gen_hof_icons.py path/to/package/icons.json

键 → 字形：tools/hof_icon_map.py（id → game-icons 名字），再被 tools/hof_glyphs_seam.py 的 SEAM_KEYS 覆盖
（35 个禁用 / 语气不符的字形、53 个键，换成 Seamstress 自绘字形）。U4-icons：名字可以是 "基底+标记"（tools/hof_compose.py，
系列标记 / 角标）；有任何 game-icons 部件的合成字形算 CC-BY 派生，写进 hof_icons.js，全自绘的写进 hof_icons_seam.js。

管线（每个字形都走同一条，保留的 game-icons 字形和自绘字形一样）：
  1. 栅格化到 512²（四周留 48 的边，好放缝线描边），白底黑墨，阈值 50%。
  2. 完整版 d：开运算（圆盘半径 OPEN = 8）去掉细刻线、阴影线、碎齿，再闭运算（CLOSE = 8）补回、磨圆内角；
     描摹用 potrace alphamax 1.3（尖角全部磨成曲线 = "尖刺磨圆"）。
  3. 简化版 s（≤ 40px 用）：开 / 闭半径从下限 15 往上试（15 / 16 / 18 / 20），取第一个描摹后最小特征 ≥ 门槛的，降到 128 网格描摹
     （节点数见 --stats）。U4 r2：小尺寸纹章框从 30 放大到 54 / 96（PM 终审 U4 r1 §1），字形在 40px 下有 22px，
     不再需要先取大半径去细节；从下限取，细节留得最多。
     半径下限 15（直径 31；--check 的最小特征门槛 1.5 = 25.6，多留的是 128 网格描摹的误差）（gate U4 PM 裁定 2）。一个半径都保不住 80% 墨量的字形
     说明它的细节比门槛还细：生成器报错，必须换字形或重画，不许再往下压（U4 之前的 10 → 0 回退已删除）。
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
from PIL import Image

try:                                  # 生成才需要；--check 只用 cairosvg / opencv / numpy
    import potrace
    from scipy import ndimage as ndi
except ImportError:                   # pragma: no cover
    potrace = ndi = None

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hof_compose import compose, parts  # noqa: E402
from hof_glyphs_seam import BANNED, R2_KEYS, REDRAW, SEAM, SEAM_KEYS  # noqa: E402
from hof_icon_map import M  # noqa: E402

UI = os.path.join(os.path.dirname(HERE), "seamstress", "ui")
PAD, N = 48, 512
OPEN, CLOSE, OFFSET = 8, 8, 27
OPEN_S, CLOSE_S, F_S = (15, 16, 18, 20), 15, 4     # 简化版的开 / 闭半径（小 → 大，U4 r2）、描摹网格 = 512 / F_S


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
    small, r_s, s, ns = None, 0, "", 0
    for r in OPEN_S:                              # 从下限 15 往上试：保住 ≥ 80% 墨量、描摹后最小特征 ≥ 门槛的第一个半径
        cand = treat(m, r, min(r, CLOSE_S))       # 闭运算半径封顶：大半径闭运算会把孔和间隙糊平（砖墙 → 方块、纽扣罐 → 方块）
        if cand.sum() < .8 * full.sum():
            break
        small, r_s = cand, r
        s, ns = trace(small, opt=1.2, turd=12, f=F_S)
        if min_feature(s) >= MIN_FEATURE:
            break
    if small is None:
        raise ValueError("细节比 -s 门槛还细（任何半径 ≥ 15 都保不住 80% 墨量）：换字形或重画")
    ring = morph(ndi.binary_fill_holes(full), cv2.MORPH_DILATE, OFFSET)
    d, nd = trace(full)
    o, _ = trace(ring, opt=1.2, turd=900, outer_only=True)
    src_nodes = seg_count(body)
    return {"d": d, "s": s, "o": o, "nodes": nd, "nodes_s": ns, "r_s": r_s, "src_nodes": src_nodes, "ink": int(full.sum()), "ink_src": int(m.sum())}


def _glyph_or_err(a):
    n, body = a
    try:
        return n, glyph(body)
    except ValueError as e:
        return n, str(e)


def family_aliases(km: dict) -> dict:
    """U4：生成族（ptx_* / pts_* / 档位族……）的键按 achgen 的 glyph 字段指到已有字形（同一族共享字形，C.3）。
    badge.js 只拿到 family，所以 family 本身要在 HOF_ICON_NAMES 里。"""
    sys.path.insert(0, os.path.dirname(HERE))
    from seamstress import achgen
    out = {}
    for f in achgen.families(include_hidden=True):
        if ui_glyph_name(km, f["family"]) is None and ui_glyph_name(km, f["glyph"]):
            out[f["family"]] = ui_glyph_name(km, f["glyph"])
    return out


def components(name: str) -> list[str]:
    """合成字形的部件名（基底 + gi: / seam: 角标）；普通字形就是它自己。"""
    b, ms = parts(name)
    return [b] + [x.split(":", 1)[1] for x in ms if ":" in x]


def is_seam(name: str) -> bool:
    return all(c in SEAM for c in components(name))


def source(name: str, ic: dict, al: dict) -> str:
    """字形的 SVG 源（512 网格）：自绘 / game-icons / 合成。"""
    def one(n):
        if n in SEAM:
            return SEAM[n]
        return (ic[n] if n in ic else ic[al[n]["parent"]])["body"]
    b, ms = parts(name)
    return compose(one(b), "+".join(ms), one) if ms else one(b)


def redraw(name: str) -> str:
    """U4 r2：把名字里的旧部件（基底和 gi: 角标）换成重画的自绘字形（hof_glyphs_seam.REDRAW）。"""
    b, ms = parts(name)
    ms = [("seam:" + REDRAW[m[3:]]) if m.startswith("gi:") and m[3:] in REDRAW else m for m in ms]
    return "+".join([REDRAW.get(b, b)] + ms)


def keymap() -> dict:
    km = dict(M)
    km.update(SEAM_KEYS)
    km = {k: redraw(v) for k, v in km.items()}
    km.update(R2_KEYS)
    km.update({"pts_" + k[4:]: v for k, v in R2_KEYS.items() if k.startswith("ptx_")})   # ptx_X / pts_X 是同一张卡（U4 8/n 折叠）
    km.update(family_aliases(km))
    bad = sorted({c for v in km.values() for c in components(v) if c in BANNED})
    if bad:
        raise SystemExit(f"禁用字形仍被引用：{bad}")
    return km


def main(path: str, stats: bool = False) -> None:
    d = json.load(open(path, encoding="utf-8"))
    ic, al = d["icons"], d.get("aliases", {})
    km = keymap()
    names = sorted(set(km.values()))
    out_gi, out_seam, st = {}, {}, {}
    from multiprocessing import Pool
    with Pool() as p:
        res = p.map(_glyph_or_err, [(n, source(n, ic, al)) for n in names])
    errs = [f"  {n}: {r}" for n, r in res if isinstance(r, str)]
    if errs:
        raise SystemExit("这些字形过不了 -s 门槛：\n" + "\n".join(errs))
    for n, r in res:
        (out_seam if is_seam(n) else out_gi)[n] = [r["d"], r["s"], r["o"]]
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


# ---------------------------------------------------------------------------------------------------------------
# --check（gate U3 → U4 条件 5、7.4；M4 把它包成 pytest）
#   1. 图标齐全：achgen.families(include_hidden=True) 的每个族，按 badge.js glyphName() 的同一规则
#      （去掉 @cid，再试去掉 _数字[mk] 后缀）在 HOF_ICON_NAMES 里有键，并且对应的字形在 HOF_GLYPHS 里。缺一个 → 退出码 1。
#   2. 简化版 -s 的最小特征（口径）：把 s 按 512 网格栅格化，取最大的 w（徽章单位，步长 0.1；1 单位 = 512/30 网格），
#      使以 w 为直径的圆盘做开运算削掉的墨、做闭运算填上的空白各 ≤ 墨量的 2%（线、孔、间隙同一个尺）。
#      门槛 MIN_FEATURE = 1.5（gate U4 PM 裁定 2：≤ 40px 分级门槛，4.0 只是盲测的代理，以盲测为准）；没达到的逐个列出，退出码 1。
#   4. 合成字形的部件不得是 BANNED（keymap() 里断言）。
#   5. 无关族不同字形（U4 r2，PM 终审 U4 r1 §3）：同一个字形只能给 SHARED_OK（或唯一的档位例外 SHARED_OK_TIER_ONLY）里
#      同一组的族用；族名先去掉 @季 后缀，ptx_X / pts_X 是同一张卡（U4 8/n 折叠），先合并再比。不在白名单里的共用 → 列进 shared，退出码 1。
#   3. 节点比（口径）：s 的路径段数 ÷ 源字形的路径段数（seg_count，game-icons 省略的命令字母按参数个数补齐）。
#      自绘字形的源 = tools/hof_glyphs_seam.py 里的 SVG。需要 game-icons 的 icons.json（--icons 路径）才算得出保留字形的比；
#      > 60% 的列出来（要逐个出 40px DPR1 灰度格）。40% 只是参考值。
MIN_FEATURE, NODE_FLAG = 1.5, .60
# 同义族白名单：个人成就 ↔ 同一件事的组队称号（"做到 X" ↔ "开黑时一起做到 X"），以及两处显式的同义：
# 组排合计"双排 / 三排胜"↔ 组队称号"双排 / 三排胜利"，个人"周末战士"↔ 组队"周末战士"。新加共用必须先进这张表。
SHARED_OK = (
    ("deathless", "ptx_immortal_duo"), ("night", "ptx_night_owls"), ("wards", "ptx_ward_party"), ("comebacks", "ptx_comeback"),
    ("kills", "ptx_party_kills_50"), ("mvp", "ptx_triple_crown"), ("inhib", "ptx_inhib_party"), ("elders", "ptx_elder_party"),
    ("zero", "ptx_zero_hero"), ("surrl", "ptx_early_ff"), ("thrown", "ptx_thrown"), ("urf", "ptx_urf_party"),
    ("wkill", "ptx_sweepers"), ("stomp", "ptx_stomp"), ("lvl18", "ptx_max_level"), ("kda", "ptx_kda_party"), ("cc", "ptx_cc_chain"),
    ("spree", "ptx_godlike_escort"), ("hteam", "ptx_nurses"), ("invade", "ptx_invaders"), ("losses", "ptx_all_in_lost"),
    ("quick", "ptx_party_speedrun"), ("aces", "ptx_ace_6"), ("arena", "ptx_arena_duo"), ("grey", "ptx_grey_party"), ("ofa", "ptx_clones"),
    ("fb", "ptx_fb_party"), ("assists", "ptx_assist_kings"), ("cs", "ptx_farmers"), ("surrw", "ptx_enemy_ff"), ("feeds", "ptx_feed_squad"),
    ("aram", "ptx_snowball_fight"), ("barons", "ptx_baron_party"), ("vision", "ptx_vision_party"), ("ults", "ptx_ult_barrage"),
    ("long", "ptx_party_marathon"), ("rift", "ptx_rift_squad"),
    ("pg_duo_w", "ptx_duo_win"), ("pg_trio_w", "ptx_trio_win"), ("sp_weekend15", "ptx_weekend_warriors"),
)
# 唯一的"只差档位"例外（PM 12-19 批准，仅此一组；不要往里加别的族）：海克斯常客三族 kiwi_tier_{silver,gold,prism}
# 只差海克斯稀有度，每族的三级都落在同一个徽章档（silver = 圆、gold = 六边形、prism = 扇贝边），档位已经由徽章外形 + 颜色
# 表达，所以字形只说"常客"这件事，三族共用银餐盖 seam-cloche。和 SHARED_OK 的"同义两族"分开放，不受每组 2 个的规则约束。
SHARED_OK_TIER_ONLY = (
    ("kiwi_tier_silver", "kiwi_tier_gold", "kiwi_tier_prism"),
)


def shared_unrelated(names: dict, fams: list) -> list:
    """共用同一字形、又不在同一个 SHARED_OK / SHARED_OK_TIER_ONLY 组里的族（先去掉 @季 后缀，ptx_X / pts_X 再合并）。
    返回 [(字形, [族…])]。"""
    by = {}
    for f in fams:
        by.setdefault(ui_glyph_name(names, f), set()).add(re.sub(r"^pts_", "ptx_", str(f or "").split("@")[0]))
    ok = [set(g) for g in SHARED_OK + SHARED_OK_TIER_ONLY]
    return sorted((g, sorted(v)) for g, v in by.items() if g and len(v) > 1 and not any(v <= o for o in ok))


def _ui_glyphs() -> tuple[dict, dict]:
    glyphs = {}
    for f in ("hof_icons_seam.js", "hof_icons.js"):
        src = open(os.path.join(UI, f), encoding="utf-8").read()
        m = re.search(r"Object\.assign\(\(typeof HOF_GLYPHS[^)]*\) \|\| \{\}, (\{.*?\})\);\n", src, re.S)
        glyphs.update(json.loads(m.group(1)))
    src = open(os.path.join(UI, "hof_icons.js"), encoding="utf-8").read()
    names = json.loads(re.search(r"const HOF_ICON_NAMES = (\{.*?\});\n", src, re.S).group(1))
    return glyphs, names


def ui_glyph_name(names: dict, family: str):
    k = str(family or "").split("@")[0]
    return names.get(k) or names.get(re.sub(r"_[0-9]+[mk]?$", "", k))


def _ras_path(d: str) -> np.ndarray:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {N} {N}" width="{N}" height="{N}">'
           f'<rect width="{N}" height="{N}" fill="#fff"/><path fill-rule="evenodd" d="{d}"/></svg>')
    return np.asarray(Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("L")) < 128


def min_feature(d: str, tol: float = .02) -> float:
    m = _ras_path(d)
    ink, u, best = max(1, int(m.sum())), m.astype(np.uint8), 0.0
    for w10 in range(2, 81):
        r = max(1, int(round(w10 / 10 * N / 30 / 2)))
        op = cv2.morphologyEx(u, cv2.MORPH_OPEN, _disk(r)) > 0
        cl = cv2.morphologyEx(u, cv2.MORPH_CLOSE, _disk(r)) > 0
        if (m & ~op).sum() / ink > tol or (cl & ~m).sum() / ink > tol:
            break
        best = w10 / 10
    return best


def check(icons: str | None = None, out: str | None = None) -> int:
    sys.path.insert(0, os.path.dirname(HERE))
    from seamstress import achgen
    glyphs, names = _ui_glyphs()
    fams = achgen.families(include_hidden=True)
    missing = [f["family"] for f in fams if (ui_glyph_name(names, f["family"]) or "") not in glyphs]
    shared = shared_unrelated(names, [f["family"] for f in fams])
    src = {}
    if icons:
        d = json.load(open(icons, encoding="utf-8"))
        ic, al = d["icons"], d.get("aliases", {})
        src = {n: source(n, ic, al) for n in glyphs}
    else:
        src = {n: source(n, {}, {}) for n in glyphs if is_seam(n)}
    rows = {}
    from multiprocessing import Pool
    with Pool() as p:
        mfs = dict(zip(sorted(glyphs), p.map(min_feature, [glyphs[n][1] for n in sorted(glyphs)], chunksize=8)))
    for n in sorted(glyphs):
        s = glyphs[n][1]
        ns = len(re.findall(r"[lc]", s))
        rows[n] = {"min_feature": mfs[n], "nodes_s": ns, "src_nodes": seg_count(src[n]) if n in src else None}
        rows[n]["node_ratio"] = round(ns / rows[n]["src_nodes"], 3) if rows[n]["src_nodes"] else None
    thin = sorted(n for n, r in rows.items() if r["min_feature"] < MIN_FEATURE)
    heavy = sorted(n for n, r in rows.items() if r["node_ratio"] is not None and r["node_ratio"] > NODE_FLAG)
    mf = sorted(r["min_feature"] for r in rows.values())
    print(f"families: {len(fams)} (include_hidden=True); keys {len(names)}; glyphs {len(glyphs)}; missing icons: {len(missing)}")
    for f in missing:
        print("  MISSING", f)
    print(f"-s min feature (badge units, 2% open/close): min {mf[0]} median {mf[len(mf) // 2]} max {mf[-1]}; "
          f">= {MIN_FEATURE}: {len(mf) - len(thin)}/{len(mf)}")
    print(f"unrelated families sharing a glyph: {len(shared)} (whitelist: {len(SHARED_OK)} synonym groups + {len(SHARED_OK_TIER_ONLY)} tier-only)")
    for g, v in shared:
        print("  SHARED", g, " ".join(v))
    print(f"node ratio > {NODE_FLAG:.0%}: {len(heavy)}" + ("" if icons else " (no --icons: game-icons ratios not computed)"))
    if out:
        json.dump({"families": len(fams), "missing": missing, "thin": thin, "shared": shared, "heavy": heavy, "glyphs": rows},
                  open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    return 1 if missing or thin or shared else 0


def write_names() -> None:
    """只重写 hof_icons.js 的 HOF_ICON_NAMES 一行（字形不变，不需要 game-icons 源包）。"""
    p = os.path.join(UI, "hof_icons.js")
    src = open(p, encoding="utf-8").read()
    km = keymap()
    line = "const HOF_ICON_NAMES = " + json.dumps(km, ensure_ascii=False, separators=(",", ":")) + ";\n"
    src = re.sub(r"const HOF_ICON_NAMES = \{.*?\};\n", lambda _: line, src, count=1, flags=re.S)
    open(p, "w", encoding="utf-8").write(src)
    print(f"{len(km)} keys")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--names":
        write_names()
        sys.exit(0)
    if a and a[0] == "--check":
        opt = dict(zip(a[1::2], a[2::2]))
        sys.exit(check(opt.get("--icons"), opt.get("--json")))
    main(a[0], a[2] if len(a) > 2 and a[1] == "--stats" else False)
