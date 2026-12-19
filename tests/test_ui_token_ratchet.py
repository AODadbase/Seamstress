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
# R-007 PR A：主题 token 表 = 选择器以 html[data-theme 开头、规则体里只有自定义属性（和 color-scheme）的规则。它们和 :root 一样是"表"，
# 里面的色值不算裸色；规则体里只要有一条普通样式声明，就不算表、照常计数（防止借主题选择器写裸值）。
THEME_TABLE = re.compile(r"(?m)^html\[data-theme[^{]*\{((?:\s*(?:(?:--[\w-]+\s*:[^;{}]*|color-scheme\s*:\s*[\w ]+);|/\*(?:[^*]|\*(?!/))*\*/))*\s*)\}")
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
    # R-007 PR A：transition / animation 声明里的字面时长（120ms、.25s、1.5s …；0s / 0ms 不算）。时长只能用具名 token（--d-*）
    "motion_ms": re.compile(r"(?<![\w-])(?:transition|animation)(?:-(?:duration|delay))?\s*:\s*(" + CSS_VAL + r")"),
}
RADIUS_OK = re.compile(r"^(?:\s*(?:0|var\(--r-[\w-]+\)|calc\(var\(--r-[\w-]+\)\s*-\s*\d+px\)|inherit)\s*)+$")
LIT_TIME = re.compile(r"(?<![\w.#-])(\d*\.?\d+)(m?s)\b")
SHADOW_OK = re.compile(r"^\s*(?:none|var\(--(?:sh|ring|focus)[\w-]*\)(?:\s*,\s*var\(--(?:sh|ring|focus)[\w-]*\))*)\s*$")


def sources():
    for f in sorted(os.listdir(UI)):
        if not f.endswith((".js", ".html")) or f in ALLOW["files"]:
            continue
        s = open(os.path.join(UI, f), encoding="utf-8").read()
        if f.endswith(".html"):
            s = ROOT_BLOCK.sub("", s, count=1)
            s = strip_theme_tables(s)
        yield f, s


def strip_theme_tables(s):
    return THEME_TABLE.sub("", s)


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
                if k == "motion_ms":
                    n[k] += len([t for t in LIT_TIME.findall(v) if float(t[0]) != 0])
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


# ---------------- R-007 PR A：主题键集合、token 规范 ----------------
HTML = os.path.join(UI, "index.html")


def root_tokens(src=None):
    src = src or open(HTML, encoding="utf-8").read()
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", ROOT_BLOCK.search(src).group(0)))


def theme_block(name, src=None):
    src = src or open(HTML, encoding="utf-8").read()
    m = re.search(r'(?m)^html\[data-theme="%s"\]\{(.*?)\n\}' % re.escape(name), src, re.S)
    assert m, f"index.html 里没有 html[data-theme=\"{name}\"] 色板"
    body = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)
    return dict((k, v.strip()) for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))


THEMES = ("ink", "blue-white")


def test_theme_key_sets_match():
    """三套主题的 token 键集合一致：墨白 / 蓝白两块覆盖的是同一组键，而且每个键 :root（格温）里都有。"""
    root = root_tokens()
    ink, bw = (theme_block(t) for t in THEMES)
    assert set(ink) == set(bw), f"墨白多 {sorted(set(ink) - set(bw))}，蓝白多 {sorted(set(bw) - set(ink))}"
    assert not set(ink) - set(root), f"主题块里有 :root 没有的键（不能借主题新增 token）：{sorted(set(ink) - set(root))}"
    assert len(ink) >= 30


def test_theme_tables_are_only_tables():
    """被棘轮当成"表"跳过的主题规则里只能有自定义属性：一条普通样式声明都没有（规则体换成别的写法会被照常计数）。"""
    src = open(HTML, encoding="utf-8").read()
    tables = THEME_TABLE.findall(src)
    assert len(tables) >= 3                         # 墨白、蓝白、蓝白顶栏 / 页脚（深底那一组）
    assert strip_theme_tables("html[data-theme=\"x\"] .a{color:#123456}") != ""
    assert strip_theme_tables("html[data-theme=\"x\"]{--a:#123456;}").strip() == ""


def test_token_spec_covers_theme_keys_and_new_tokens():
    """每个主题键、每个 R-007 PR A 新增的 token 都在 ui_token_allow.json 的 token_spec 里写明取值范围和用途；
    写了 value 的（动效时长 / 缓动）与 :root 的值逐字一致。"""
    spec = ALLOW["token_spec"]
    root = root_tokens()
    keys = set(theme_block("ink")) | set(spec["_added_in_r007_pr_a"])
    missing = sorted(k for k in keys if k not in spec)
    assert not missing, f"token_spec 里缺：{missing}"
    for k, v in spec.items():
        if k.startswith("_"):
            continue
        assert k in root, f"token_spec 写了 :root 里没有的 {k}"
        assert v.get("use"), k
        if "value" in v:
            assert root[k].strip() == v["value"], (k, root[k], v["value"])
    for k in spec["_added_in_r007_pr_a"]:
        assert k in root, k


def test_v41_motion_tokens_frozen():
    """DESIGN-V4.1 §7（PM 12-19 拆成具名单值）。改值要 George 同意（SKILL 冻结规则）。"""
    want = {"--d-exit-page": "110ms", "--d-exit-bar": "120ms", "--d-exit-title": "130ms", "--d-enter-page": "320ms",
            "--d-enter-page-delay": "90ms", "--d-enter-title": "400ms", "--d-enter-title-delay": "120ms",
            "--d-fast": "140ms", "--d-base": "220ms", "--d-sew": "520ms", "--d-link": "1100ms", "--d-link-reveal": "340ms",
            "--d-breath": "2400ms", "--ease-sew": "cubic-bezier(.6,.1,.3,1)", "--ease-link": "cubic-bezier(.65,0,.35,1)"}
    root = root_tokens()
    assert {k: root.get(k, "").strip() for k in want} == want
    # 退出比进入短；进入的延迟 ≥ 退出的一半（V4.1 §7 规则：任何文字都不能有两份同时清晰）
    ms = lambda k: float(root[k].strip()[:-2])
    for ex, en, dl in (("--d-exit-page", "--d-enter-page", "--d-enter-page-delay"), ("--d-exit-title", "--d-enter-title", "--d-enter-title-delay")):
        assert ms(ex) < ms(en) and ms(dl) >= ms(ex) / 2


def test_ratchet_counts_literal_motion_ms():
    rx = RULES["motion_ms"]
    vals = [m.group(1) for m in rx.finditer(".a{transition:opacity .25s,transform 120ms var(--ease-out);animation:x 1.5s 0s}.b{transition:opacity var(--d-fast)}")]
    assert sum(len([t for t in LIT_TIME.findall(v) if float(t[0]) != 0]) for v in vals) == 3
