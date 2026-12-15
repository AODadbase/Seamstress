"""字体子集（C.0；v6 MJ4 归 UI/UX）：霞鹜文楷 LXGW WenKai（OFL-1.1）→ `seamstress/ui/assets/fonts/wenkai-subset.ttf`。

开发期工具，只用 fontTools（不进运行时依赖）。用法：
    python3 tools/subset_font.py --src LXGWWenKai-Regular.ttf          # 生成子集 + 字符表
    python3 tools/subset_font.py --check                               # 只校验已提交的子集（退出码 0 / 1）

字体只承担一个角色："粉笔批注"（U0 §1-5 第 5 条）：Discord 雷达图的标题 / 轴名 / 数值、封口提示、空状态说明。
玩家名字一律用系统 `--sans`（Amendment 7 / gate U0 第 11 条），所以这里不收任意用字。

OFL 与保留字体名（m15，2026-12-06 核对 LXGW WenKai v1.530 的 OFL.txt）：
- 原文："with Reserved Font Name '霞鹜', '霞鶩', '落霞孤鹜', '落霞孤鶩' and 'LXGW'"；附加许可只允许"仅用于网页字体分发"的子集
  沿用保留名，并且不得作为可安装的桌面字体提供。本应用把子集打进桌面安装包，不属于那种情况，所以按 OFL 第 3 条**改名**：
  name 表里的家族名 / 全名 / PostScript 名改成 "Seamstress Chalk"，删掉所有含保留名的名字记录（含中文名"霞鹜文楷"）。
- 版权声明（nameID 0）与许可（nameID 13 / 14）原样保留；OFL 全文随包放在 `seamstress/ui/assets/licenses/OFL-1.1.txt`。
- 文件名 `wenkai-subset.ttf` 不含保留名（"WenKai" 不在保留名单里），与 `radar.py` 的约定路径一致。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "seamstress", "ui", "assets", "fonts")
OUT = os.path.join(OUT_DIR, "wenkai-subset.ttf")
CHARS = os.path.join(OUT_DIR, "wenkai-subset.chars.txt")
FAMILY = "Seamstress Chalk"
RESERVED = ("霞鹜", "霞鶩", "落霞孤鹜", "落霞孤鶩", "LXGW")
BUDGET = 120 * 1024                 # C.0：字体子集 ≤ 120 KB

# 固定用字：ASCII 可见字符 + 常用全角标点 + 批注短语（雷达图之外的文字由 i18n 的 chalk_* 键提供，见 ui_phrases()）
ASCII = "".join(chr(c) for c in range(0x20, 0x7F))
PUNCT = "，。、：；！？（）《》「」『』…—·～×≈％＋－／ "
PHRASES = (
    "六维图", "八维图", "按本局全场最高值归一", "（16 人）", "（我）",
    "封口再解锁个", "还没有成就缝一首歌进来未拥有离线空位争夺中挑战中",
    "第级新隐已发现", "今天明天局分钟秒",
)


def radar_phrases() -> list[str]:
    """雷达图 / 排名图 / 曲线图实际会画的固定文字（标题带、说明、"（我）"、八维轴名、分路简称，两种语言）。"""
    sys.path.insert(0, ROOT)
    import re
    from seamstress import charts, postgame, radar                # noqa: PLC0415
    out = []
    for d in (radar.TITLE, radar.NOTE, radar.NOTE_LOBBY, radar.ME_MARK):
        out += list(d.values())
    for lang in postgame.SIX_NAMES.values():
        out += list(lang.values())
    # R210：排名图 / 评分曲线的固定文字与分路简称（玩家名字仍走系统字体）
    for d in (charts.TEXT, charts.ROLE_SHORT):
        for lang in d.values():
            for v in lang.values():
                for t in (v.values() if isinstance(v, dict) else (v,)):
                    out.append(re.sub(r"\{\w+\}", "", t))
    return out


LANGS = ("zh", "en", "es", "ja", "ko")   # i18n.js 的 5 种语言；--check 要求 i18n.js 里正好是这些（Tester U1 重要 1）


def i18n_chalk() -> dict[str, list[str]]:
    """i18n.js 里每种语言的 chalk_* 键（"粉笔批注"角色）文案（去掉 {占位}）。需要 node（--check 没有 node 时直接报错，不再静默通过）。"""
    import json
    import re
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        raise RuntimeError("需要 node 读取 i18n.js")
    js = os.path.join(ROOT, "seamstress", "ui", "i18n.js")
    prog = ("const fs=require('fs'),vm=require('vm');const c={};vm.createContext(c);"
            "vm.runInContext(fs.readFileSync(process.argv[1],'utf8')+';globalThis.o=Object.fromEntries(Object.keys(I18N).map(l=>[l,"
            "Object.entries(I18N[l]).filter(([k])=>k.startsWith(\"chalk_\")).map(([k,v])=>v)]))',c);"
            "process.stdout.write(JSON.stringify(c.o))")
    out = json.loads(subprocess.run([node, "-e", prog, js], capture_output=True, text=True, check=True).stdout)
    return {lang: [re.sub(r"\{[a-z]+\}", "", v) for v in vals] for lang, vals in out.items()}


def ui_phrases() -> list[str]:
    """全部语言的 chalk_* 文案（r1 只收 zh / en，es / ja / ko 的字会回退到 --sans，一行两种字体）。"""
    try:
        return [v for vals in i18n_chalk().values() for v in vals]
    except RuntimeError:
        return []


def charset() -> str:
    s = set(ASCII) | set(PUNCT) | set("".join(PHRASES)) | set("".join(radar_phrases())) | set("".join(ui_phrases()))
    s -= {"\n", "\r", "\t"}
    return "".join(sorted(s))


def build(src: str) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    chars = charset()
    opts = subset.Options()
    opts.layout_features = ["kern", "liga", "locl"]
    opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    opts.name_languages = [0x409]                                  # 只留英文名字记录（中文名含保留名）
    opts.notdef_outline = True
    opts.hinting = False
    opts.desubroutinize = True
    font = TTFont(src)
    sub = subset.Subsetter(opts)
    sub.populate(text=chars)
    sub.subset(font)
    rename(font)
    os.makedirs(OUT_DIR, exist_ok=True)
    font.save(OUT)
    with open(CHARS, "w", encoding="utf-8", newline="\n") as f:
        f.write(chars + "\n")


def rename(font) -> None:
    """OFL 第 3 条：修改版不得使用保留字体名 → 家族名改为 FAMILY，删掉其余含保留名的记录。"""
    name = font["name"]
    ver = name.getDebugName(5) or ""
    keep = []
    for r in name.names:
        if r.nameID in (0, 13, 14):
            keep.append(r)
    name.names = keep
    for nid, val in ((1, FAMILY), (2, "Regular"), (3, f"{FAMILY}:{ver}"), (4, FAMILY), (5, ver),
                     (6, FAMILY.replace(" ", "") + "-Regular"),
                     (10, "Subset of the WenKai typeface (SIL OFL 1.1), renamed for Seamstress per OFL section 3.")):
        name.setName(val, nid, 3, 1, 0x409)
        name.setName(val, nid, 1, 0, 0)
    if "CFF " in font:                                              # 文楷是 glyf，保险起见
        font["CFF "].cff.fontNames = [FAMILY.replace(" ", "")]


def check() -> list[str]:
    """校验已提交的子集：存在、≤ 预算、改过名、字符表覆盖雷达图与 chalk_* 文案、字形确实在 cmap 里。"""
    from fontTools.ttLib import TTFont
    errs = []
    if not os.path.exists(OUT):
        return [f"缺少 {OUT}"]
    size = os.path.getsize(OUT)
    if size > BUDGET:
        errs.append(f"子集 {size} 字节 > {BUDGET}")
    font = TTFont(OUT)
    for r in font["name"].names:
        txt = r.toUnicode()
        if r.nameID not in (0, 13, 14) and any(w in txt for w in RESERVED):
            errs.append(f"name {r.nameID} 仍含保留名：{txt}")
    if font["name"].getDebugName(1) != FAMILY:
        errs.append("家族名不是 " + FAMILY)
    with open(CHARS, encoding="utf-8") as f:
        listed = set(f.read()) - {"\n", "\r"}
    cmap = font.getBestCmap()
    try:
        chalk = i18n_chalk()
    except RuntimeError as e:
        return errs + [str(e)]
    if tuple(sorted(chalk)) != tuple(sorted(LANGS)):
        errs.append(f"i18n.js 的语言 {sorted(chalk)} ≠ {sorted(LANGS)}")
    # 逐语言（= 逐文字系统：汉字、拉丁扩展、假名、谚文）核对：每个用到的字都要在字符表里，并且字体里真有这个字形
    for lang, vals in sorted(chalk.items()):
        used = set("".join(vals)) - {"\n", "\r", "\t", " "}
        miss = sorted(c for c in used if c not in listed or ord(c) not in cmap)
        if miss:
            errs.append(f"{lang} 的 chalk_* 缺字：" + "".join(miss))
    need = set(charset())
    if need - listed:
        errs.append("字符表缺：" + "".join(sorted(need - listed)))
    absent = sorted(c for c in listed if ord(c) not in cmap and not c.isspace())
    if absent:
        errs.append("字体里没有这些字：" + "".join(absent))
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", help="LXGWWenKai-Regular.ttf（原版，开发期下载，不进仓库）")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.src:
        build(a.src)
        with open(OUT, "rb") as f:
            print(f"{OUT}: {os.path.getsize(OUT)} B sha256 {hashlib.sha256(f.read()).hexdigest()}")
    errs = check()
    for e in errs:
        print("FAIL:", e)
    if not errs:
        print("ok")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
