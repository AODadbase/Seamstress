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
    from seamstress import postgame, radar                # noqa: PLC0415
    out = []
    for d in (radar.TITLE, radar.NOTE, radar.NOTE_LOBBY, radar.ME_MARK):
        out += list(d.values())
    for lang in postgame.SIX_NAMES.values():
        out += list(lang.values())
    # R210 round 2：排名图 / 曲线 / 整卡改用随包的战报字体（REPORT，见下），它们的文字不再进粉笔子集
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


# =====================================================================================================
# 战报图字体（R210 round 2）：owner 觉得系统字体（雅黑 / 苹方）生硬，而且 Win / Mac 不一样 → 三套 OFL 字体的子集随包走，
# 两个平台画出来完全相同。角色与文件登记在 `seamstress/charts.py` 的 REPORT_FONTS（改字体只改那张表 + 重新跑本工具）。
#   展示字（只画结果字标）  Smiley Sans Oblique 得意黑        → report-display.ttf
#   正文 400                Noto Sans SC Regular              → report-sans-400.ttf
#   名字（正文 500）        Smiley Sans Oblique 得意黑        → report-name.ttf（2.2.x 战报字体 P1：名字和字标一个气质）
#   数字                    Chakra Petch Bold Italic          → report-num.ttf（2.2.x P1：机甲斜体数字；500 / 600 同一个文件）
#   名人堂族字体（宋）       Noto Serif SC SemiBold            → report-serif.otf（织唛 /「我」那一行的胶囊：守护、财运、羁绊）
#   名人堂族字体（楷）       LXGW WenKai Medium 霞鹜文楷       → report-kai.ttf（奥术、针线、殿堂、织网；粉笔字体 wenkai-subset 另是一份）
#   宗师「五杀之王」英文字标 Grenze Gotisch（可变字体取 wght 900） → report-penta.ttf（只收 PENTA KING 这几个字母）
# 用法：python3 tools/subset_font.py --report-src <放着原版 ttf 的目录>      # 生成子集（目录里没有原版的那一项跳过，保留已提交的文件）
#       python3 tools/subset_font.py --check                                   # 连同粉笔字体一起校验
# OFL：都是 SIL OFL 1.1。得意黑的 OFL.txt 声明保留名 "Smiley" / "得意黑"，思源 / Noto 的版权行带保留名 "Source"，
# Chakra Petch 没有保留名。子集是修改版 → 一律改名为 "Seamstress Report …"（name 表只留版权 0 与许可 13 / 14 原文），
# 文件名也不含保留名。各自的版权行 + OFL 全文在 `seamstress/ui/assets/licenses/`（OFL-1.1.txt 与 FONTS-NOTICE.txt）。
# =====================================================================================================
REPORT = {
    # 输出文件: (原版文件名, 家族名, 样式, 预算字节, 字符集函数名)
    "report-display.ttf": ("SmileySans-Oblique.ttf", "Seamstress Report Display", "Regular", 40 * 1024, "display_chars"),
    "report-sans-400.ttf": ("NotoSansSC-400.ttf", "Seamstress Report Sans", "Regular", 2400 * 1024, "sans400_chars"),
    "report-name.ttf": ("SmileySans-Oblique.ttf", "Seamstress Report Name", "Regular", 2000 * 1024, "sans500_chars"),
    "report-num.ttf": ("ChakraPetch-BoldItalic.ttf", "Seamstress Report Num", "Regular", 40 * 1024, "num_chars"),
    # 名人堂战报皮肤的族字体（得意黑一族直接用 report-name，它已经收了全部 GB2312 和本局称号）
    "report-serif.otf": ("NotoSerifSC-SemiBold.otf", "Seamstress Report Serif", "Regular", 400 * 1024, "skin_chars"),
    "report-kai.ttf": ("LXGWWenKai-Medium.ttf", "Seamstress Report Kai", "Regular", 400 * 1024, "skin_chars"),
    # 宗师「五杀之王」画布的英文称号名（report_diamond/hf_fleece.py）。原版是 Google Fonts 的可变字体 GrenzeGotisch[wght].ttf，
    # 先按 INSTANCE 定到 wght 900 再取子集；只收字标用到的字母，别处不许拿它画字
    "report-penta.ttf": ("GrenzeGotisch[wght].ttf", "Seamstress Report Penta", "Black", 8 * 1024, "penta_chars"),
}
INSTANCE = {"report-penta.ttf": {"wght": 900}}       # 可变字体原版：子集之前先定轴
REPORT_RESERVED = ("Smiley", "得意黑", "Source", "Noto", "Chakra", "Grenze") + RESERVED      # 改名后的 name 表里不该再出现的名字（版权 / 许可行除外）
LATIN = "".join(chr(c) for c in range(0x20, 0x7F)) + "".join(chr(c) for c in range(0xA0, 0x180))
CJK_PUNCT = ("".join(chr(c) for c in range(0x3000, 0x3100)) + "".join(chr(c) for c in range(0xFF01, 0xFFEF))
             + "—…·“”‘’−–×•‥※→←↑↓°‰€")
# GB2312 之外、英雄中文名 / 常见 ID 里会出现的字（塔莉垭 的 垭 不在 GB2312）
EXTRA_HAN = "垭琊祎玥璟昇堃喆淼犇燚鑫犟翀"


def _gb2312(level2: bool) -> str:
    out = []
    for hi in range(0xB0, 0xF8 if level2 else 0xD8):
        for lo in range(0xA1, 0xFF):
            try:
                out.append(bytes([hi, lo]).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    return "".join(out)


def report_strings() -> list[str]:
    """战报图 / 一句话评价 / 播报称号里**我们自己写的**全部文字（两种语言）：这些字必须在正文子集里。"""
    sys.path.insert(0, ROOT)
    import re
    from seamstress import broadcast, charts, commentary, postgame, score8      # noqa: PLC0415
    out = []

    def walk(o):
        if isinstance(o, str):
            out.append(re.sub(r"\{\w*\}", "", o))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)
    walk([charts.TEXT, charts.ROLE_SHORT, charts.AXIS_SHORT, postgame.MODE_NAMES, postgame.QUEUE_NAMES, score8.NAMES])
    walk([[ln["zh"], ln["en"]] for ln in commentary.load_pool()] + [[ln["zh"], ln["en"]] for ln in commentary.FALLBACK])
    for t in list(broadcast.TITLES) + list(broadcast.roast_titles().values()):
        for lang in ("zh", "en"):
            out.append(broadcast.text(t.id, lang))
    from seamstress import roast      # noqa: PLC0415
    walk([[ln["zh"], ln["en"]] for ln in roast.load_team()])
    return out


def display_chars() -> str:
    """展示字只画结果字标：胜利 / 失利 / 结束 / 重开 / 第 n 名 + 英文全大写。"""
    sys.path.insert(0, ROOT)
    from seamstress import charts      # noqa: PLC0415
    words = "".join(str(v) for lang in charts.TEXT.values() for k, v in lang.items() if k in charts.DISPLAY_KEYS)
    return "".join(sorted(set(LATIN[:95]) | set(words) - {"{", "}"}))


def sans400_chars() -> str:
    return "".join(sorted(set(LATIN) | set(CJK_PUNCT) | set(_gb2312(True)) | set(EXTRA_HAN) | set("".join(report_strings()))))


def sans500_chars() -> str:
    """名字 / 称号（report-name，得意黑）：全部 GB2312（一级 + 二级）+ 我们自己写的每个字 + 拉丁。
    George 2026-12-18：「无瑕」的「瑕」是二级字，以前只收一级 → 这一个字回退到正文字体，字形不一致。
    得意黑没有假名 / 谚文：那种名字整串改用正文字体（charts._Type.runs 的整串回退），不会一串里混两种字体。"""
    return "".join(sorted(set(LATIN) | set(CJK_PUNCT) | set(_gb2312(True)) | set(EXTRA_HAN) | set("".join(report_strings()))))


def num_chars() -> str:
    return LATIN[:95] + "−–·…×"


def skin_chars() -> str:
    """名人堂战报皮肤的族字体（织唛 / "我"那一行的胶囊）：105 个称号名 + 全部本局称号（播报称号，中英）+ 档位名 + ASCII。"""
    sys.path.insert(0, ROOT)
    from seamstress import broadcast, fame_catalog, title_visual      # noqa: PLC0415
    words = [fame_catalog.BY_ID[t][lang] for t in fame_catalog.IDS for lang in ("zh", "en")]
    words += [broadcast.text(t.id, lang) for t in list(broadcast.TITLES) + list(broadcast.roast_titles().values()) for lang in ("zh", "en")]
    words += list(title_visual.TIER_ZH.values())
    return "".join(sorted(set(LATIN[:95]) | set("·…—「」“”") | set("".join(words)) - {"\n", "\r", "\t"}))


PENTA_WORD = "PENTA KING"


def penta_chars() -> str:
    """五杀之王英文字标：只有 PENTA KING 的字母和空格（George 12-21 / PM 12-22 问题 4：子集只收实际用到的字形）。"""
    return "".join(sorted(set(PENTA_WORD)))


def _rename(font, family: str, style: str, note: str) -> None:
    name = font["name"]
    ver = name.getDebugName(5) or ""
    name.names = [r for r in name.names if r.nameID in (0, 13, 14)]
    ps = family.replace(" ", "") + "-" + style
    for nid, val in ((1, family), (2, style), (3, f"{family}:{ver}"), (4, family), (5, ver), (6, ps), (10, note)):
        name.setName(val, nid, 3, 1, 0x409)
        name.setName(val, nid, 1, 0, 0)
    if "CFF " in font:                                              # 思源宋是 CFF：CFF 里的字体名也要改
        font["CFF "].cff.fontNames = [ps]


def build_report(src_dir: str) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    os.makedirs(OUT_DIR, exist_ok=True)
    for out, (src, family, style, _budget, fn) in REPORT.items():
        if not os.path.exists(os.path.join(src_dir, src)):
            print(f"{out}: 跳过（{src_dir} 里没有 {src}，保留已提交的文件）")
            continue
        chars = globals()[fn]()
        opts = subset.Options()
        opts.layout_features = ["kern", "locl"]
        opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
        opts.name_languages = [0x409]
        opts.notdef_outline = True
        opts.hinting = False
        font = TTFont(os.path.join(src_dir, src))
        if out in INSTANCE:
            from fontTools.varLib import instancer
            font = instancer.instantiateVariableFont(font, INSTANCE[out])
        sub = subset.Subsetter(opts)
        sub.populate(text=chars)
        sub.subset(font)
        _rename(font, family, style, "Subset of an SIL OFL 1.1 typeface (see FONTS-NOTICE.txt), renamed for Seamstress per OFL section 3.")
        font["head"].modified = font["head"].created          # 可重复生成：同样的输入 → 同样的字节
        font.recalcTimestamp = False                          # 不关的话 save() 会把 modified 改成当前时间，上一行白写
        font.save(os.path.join(OUT_DIR, out))
        print(f"{out}: {os.path.getsize(os.path.join(OUT_DIR, out))} B，{len(font.getBestCmap())} 个字")


def check_report() -> list[str]:
    """战报图字体：4 个子集都在、不超预算、改过名、我们自己写的每个字都有字形。"""
    from fontTools.ttLib import TTFont
    errs = []
    cmaps = {}
    for out, (_src, family, _style, budget, _fn) in REPORT.items():
        path = os.path.join(OUT_DIR, out)
        if not os.path.exists(path):
            errs.append(f"缺少 {path}")
            continue
        if os.path.getsize(path) > budget:
            errs.append(f"{out} {os.path.getsize(path)} 字节 > {budget}")
        font = TTFont(path)
        if font["name"].getDebugName(1) != family:
            errs.append(f"{out} 家族名不是 {family}")
        for r in font["name"].names:
            if r.nameID not in (0, 13, 14) and any(w in r.toUnicode() for w in REPORT_RESERVED):
                errs.append(f"{out} name {r.nameID} 仍含保留名：{r.toUnicode()}")
        cmaps[out] = font.getBestCmap()
    if errs:
        return errs
    need = set("".join(report_strings())) - {"\n", "\r", "\t", " ", "\u3000"}
    miss = sorted(c for c in need if ord(c) not in cmaps["report-sans-400.ttf"])
    if miss:
        errs.append("report-sans-400 缺字：" + "".join(miss))
    miss = sorted(c for c in need if ord(c) not in cmaps["report-name.ttf"] and c not in CJK_PUNCT and ord(c) > 0x2E7F
                  and not ("\u3040" <= c <= "\u30ff"))                # 名字 / 称号字体：我们写的汉字都要有（假名除外，整串回退）
    if miss:
        errs.append("report-name 缺字：" + "".join(miss))
    miss = sorted(c for c in _gb2312(True) if ord(c) not in cmaps["report-name.ttf"])
    if miss:
        errs.append("report-name 缺 GB2312 字：" + "".join(miss[:40]))
    miss = sorted(c for c in display_chars() if not c.isspace() and ord(c) not in cmaps["report-display.ttf"])
    if miss:
        errs.append("report-display 缺字：" + "".join(miss))
    miss = sorted(c for c in "0123456789#/:+−-–.%·…" if ord(c) not in cmaps["report-num.ttf"])
    if miss:
        errs.append("report-num 缺字：" + "".join(miss))
    cmap = set(cmaps["report-penta.ttf"])
    want = {ord(c) for c in penta_chars()}
    if cmap - want or want - cmap:
        errs.append("report-penta.ttf 的字符应正好是 PENTA KING 的字母：多 %s，少 %s" % (
            "".join(map(chr, sorted(cmap - want))), "".join(map(chr, sorted(want - cmap)))))
    need = set(skin_chars()) - {" "}
    for out in ("report-serif.otf", "report-kai.ttf", "report-name.ttf"):           # 名人堂族字体（得意黑一族 = report-name）
        miss = sorted(c for c in need if ord(c) not in cmaps[out])
        if miss:
            errs.append(f"{out} 缺称号用字：" + "".join(miss))
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", help="LXGWWenKai-Regular.ttf（原版，开发期下载，不进仓库）")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--report-src", help="放着 SmileySans / NotoSansSC / ChakraPetch 原版 ttf 的目录（开发期下载，不进仓库）")
    a = ap.parse_args()
    if a.report_src:
        build_report(a.report_src)
    if a.src:
        build(a.src)
        with open(OUT, "rb") as f:
            print(f"{OUT}: {os.path.getsize(OUT)} B sha256 {hashlib.sha256(f.read()).hexdigest()}")
    errs = check() + check_report()
    for e in errs:
        print("FAIL:", e)
    if not errs:
        print("ok")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
