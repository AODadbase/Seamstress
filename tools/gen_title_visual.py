"""名人堂称号视觉数据生成器（R-004 / 名人堂战报换皮 ①a 期）。

读 seamstress/title_visual.py（唯一来源），写：
  - seamstress/ui/title_visual.js   每个称号的档位、族、三色 token（color = enamel / accent / ink，预先算好）、胶囊形状、字体、
                                     特效、钻石材质、故事
  - seamstress/ui/title_emblems.js  每个称号的纹章 SVG：完整版（viewBox 96）+ ≤24px 简化版
和 seamstress/emblem.py 的 Pillow 出口是同一套图元，软件和战报同一张脸。

用法：python3 tools/gen_title_visual.py [--check] [--sheet out.png]
  --check  只比对仓库里的 JS 和生成结果，并量三色对比度（accent 对面板、ink 对 enamel，胜负都量，≥ 4.5），
           不一致或不达标就退出码 1（测试用）
  --sheet  另存一张 24px / 48px 纹章检查图（人眼过一遍简化版，不进仓库）
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from seamstress import emblem as E, title_visual as V  # noqa: E402

UI = os.path.join(ROOT, "seamstress", "ui")
HEAD = "// 生成物，不要手改：python3 tools/gen_title_visual.py（来源 = seamstress/title_visual.py）。\n"


def build() -> dict:
    vis = {t: V.visual(t) for t in V.TITLES}
    data = HEAD + "// 名人堂称号视觉数据（档位 / 族 / 配色 / 胶囊 / 字体 / 特效 / 材质）；名人堂界面和换称号动画读它。\n"
    data += "window.TITLE_VISUAL = {tiers:" + json.dumps(V.TIER_ZH, ensure_ascii=False) + ",\nT:{\n"
    data += ",\n".join(f' "{t}":' + json.dumps({k: v for k, v in d.items() if k != "emblem"}, ensure_ascii=False, separators=(",", ":"))
                       for t, d in vis.items())
    data += "\n}};\n"
    emb = HEAD + "// 名人堂称号纹章 SVG：[完整版 viewBox 96, ≤24px 简化版]，currentColor 着色。\n"
    emb += "window.TITLE_EMBLEMS = {\n" + ",\n".join(
        f' "{t}":' + json.dumps([E.svg(d["emblem"]["kind"], d["emblem"]["params"]), E.svg(d["emblem"]["kind"], d["emblem"]["params"], small=True)])
        for t, d in vis.items()) + "\n};\n"
    return {"title_visual.js": data, "title_emblems.js": emb}


def sheet(path: str) -> None:
    from PIL import Image, ImageDraw
    ids = list(V.TITLES)
    cols = 13
    cell = 80
    im = Image.new("RGB", (cols * cell, ((len(ids) + cols - 1) // cols) * cell), (20, 29, 69))
    for i, t in enumerate(ids):
        k, p = V.TITLES[t].emblem
        x, y = (i % cols) * cell, (i // cols) * cell
        for size, ox in ((48, 4), (24, 54)):
            m = E.render(k, p, size)
            im.paste(Image.new("RGB", m.size, (238, 243, 255)), (x + ox, y + 8), m)
        ImageDraw.Draw(im).text((x + 4, y + 62), t[3:14], fill=(154, 166, 204))
    im.save(path)


def main(argv) -> int:
    out = build()
    if "--check" in argv:
        bad = [n for n, s in out.items() if not os.path.exists(os.path.join(UI, n)) or open(os.path.join(UI, n), encoding="utf-8").read() != s]
        if bad:
            print("out of date:", ", ".join(bad), "- run python3 tools/gen_title_visual.py")
        low = V.check_colors()
        for x in low:
            print("contrast < %.1f:" % V.NEED, x)
        return 1 if bad or low else 0
    for n, s in out.items():
        with open(os.path.join(UI, n), "w", encoding="utf-8", newline="\n") as f:
            f.write(s)
    if "--sheet" in argv:
        i = argv.index("--sheet") + 1
        sheet(argv[i] if i < len(argv) else "title_emblems_sheet.png")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
