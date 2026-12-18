"""R-007 token 棘轮（纯静态扫描，不依赖 playwright，CI 上也跑）。

数 seamstress/ui 里没走 token 的样式值：字号、字重、行高、圆角、阴影、:root 外裸色，以及把装饰弱色 --deco 当文字色。
每类计数只能降不能升；降了请把 tests/ui_token_baseline.json 里对应的数改成新值（测试会提示）。
规范定稿冻结后基线全部为 0：任何新裸值直接失败。豁免只认 tests/ui_token_allow.json，改它要 PM 批。
"""
import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UI = os.path.join(ROOT, "seamstress", "ui")
HERE = os.path.dirname(__file__)
ALLOW = json.load(open(os.path.join(HERE, "ui_token_allow.json"), encoding="utf-8"))
BASE_PATH = os.path.join(HERE, "ui_token_baseline.json")

ROOT_BLOCK = re.compile(r":root\s*\{.*?\n\}", re.S)
CSS_VAL = r"[^;}\"'`]*"
RULES = {
    # font-size: 12px / font: 600 12px/1.2 … 里的像素字号
    "font_size": re.compile(r"(?:font-size\s*:\s*|(?<![\w-])font\s*:\s*(?:\d{3}\s+)?)(\d+(?:\.\d+)?)px"),
    "font_weight": re.compile(r"(?:font-weight\s*:\s*|(?<![\w-])font\s*:\s*)(\d{3})\b"),
    "line_height": re.compile(r"(?:line-height\s*:\s*(\d+(?:\.\d+)?(?:px)?)\b|(?<![\w-])font\s*:" + CSS_VAL + r"/(\d+(?:\.\d+)?(?:px)?)\s)"),
    "radius": re.compile(r"border(?:-(?:top|bottom)-(?:left|right))?-radius\s*:\s*(" + CSS_VAL + r")"),
    "shadow": re.compile(r"box-shadow\s*:\s*(" + CSS_VAL + r")"),
    "hex": re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b(?![\w-])"),
    "deco_as_text": re.compile(r"(?<![\w-])color\s*:\s*var\(--deco\)"),
}
RADIUS_OK = re.compile(r"^(?:\s*(?:0|var\(--r-[\w-]+\)|calc\(var\(--r-[\w-]+\)\s*-\s*\d+px\)|inherit)\s*)+$")
SHADOW_OK = re.compile(r"^\s*(?:none|var\(--(?:sh|ring|focus)[\w-]*\)(?:\s*,\s*var\(--(?:sh|ring|focus)[\w-]*\))*)\s*$")


def sources():
    for f in sorted(os.listdir(UI)):
        if not f.endswith((".js", ".html")) or f in ALLOW["files"]:
            continue
        s = open(os.path.join(UI, f), encoding="utf-8").read()
        if f.endswith(".html"):
            s = ROOT_BLOCK.sub("", s, count=1)
        yield f, s


def allowed(src, pos):
    head = src[max(0, src.rfind("}", 0, pos) + 1):pos]
    return any(sel in head for sel in ALLOW["selectors"])


def count():
    n = {k: 0 for k in RULES}
    for f, s in sources():
        for k, rx in RULES.items():
            for m in rx.finditer(s):
                if allowed(s, m.start()):
                    continue
                v = next((g for g in m.groups() if g), "") if m.groups() else m.group(0)
                if k == "radius" and RADIUS_OK.match(v):
                    continue
                if k == "shadow" and SHADOW_OK.match(v):
                    continue
                if k == "hex" and f.endswith(".js") and not re.search(r"[{;]\s*[\w-]+\s*:\s*[^;{}]*$", s[max(0, m.start() - 80):m.start()]):
                    continue                     # JS 里不在 CSS 声明中的色值（画布、数据）不算，只数注入的 CSS
                n[k] += 1
    return n


def test_token_ratchet():
    now = count()
    base = json.load(open(BASE_PATH, encoding="utf-8"))
    up = {k: (base.get(k, 0), v) for k, v in now.items() if v > base.get(k, 0)}
    assert not up, f"出现了新的非 token 样式值（基线 → 现在）：{up}。用 token（seamstress-ui-skill §2），或请 PM 批进 ui_token_allow.json"
    down = {k: (base[k], v) for k, v in now.items() if v < base.get(k, 0)}
    assert not down, f"计数下降了，请把 tests/ui_token_baseline.json 降到新值：{down}"


if __name__ == "__main__":
    print(json.dumps(count(), indent=1))
