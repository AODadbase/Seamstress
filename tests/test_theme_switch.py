"""R-007 PR A：主题开关（设置键 ui_theme、新装默认、老用户一次性提示）、--chart-ours 与 charts.py 同值、三套主题的对比度、
motion.js 的 MO.E / MO.D 与 :root 一一对应。浏览器里的部分（data-theme 生效、设置页三选一、提示布片）在 tests/ui/test_theme_ui.py。"""
import os
import re

import pytest

from seamstress import charts
from seamstress import config as config_mod
from seamstress import presets

import test_ui_token_ratchet as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_TOML = os.path.join(ROOT, "config.toml")


# ---------------- 设置键：写入、读出、新装 / 老用户 ----------------
@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(config_mod, "settings_path", lambda: str(path))
    return path


def test_ui_theme_roundtrip_and_aliases(settings):
    settings.write_text("{}", encoding="utf-8")            # 老用户（settings.json 已经在）
    cfg = config_mod.load(CONFIG_TOML)
    for v, want in (("ink", "ink"), ("blue-white", "blue-white"), ("", ""), ("A", "ink"), ("B", "blue-white"), ("bogus", "")):
        config_mod.save_settings(cfg, general={"ui_theme": v})
        assert config_mod.load_settings()["general"]["ui_theme"] == want
        assert config_mod.load(CONFIG_TOML).general["ui_theme"] == want


def test_new_install_defaults_to_ink_without_prompt(settings):
    assert not settings.exists()
    cfg = config_mod.load(CONFIG_TOML)
    assert cfg.general["ui_theme"] == config_mod.UI_THEME_NEW_INSTALL == "ink"
    assert cfg.general["theme_hint_v"] == 1                   # 新装不出"新主题"提示
    saved = config_mod.load_settings()["general"]
    assert saved["ui_theme"] == "ink" and saved["theme_hint_v"] == 1
    # 第二次启动（settings.json 已在）不再动它：用户改回格温后保持格温
    config_mod.save_settings(cfg, general={"ui_theme": ""})
    assert config_mod.load(CONFIG_TOML).general["ui_theme"] == ""


def test_existing_install_keeps_gwen_and_gets_one_prompt(settings):
    settings.write_text('{"general": {"rules_v": 2, "language": "en"}}', encoding="utf-8")
    cfg = config_mod.load(CONFIG_TOML)
    assert cfg.general["ui_theme"] == "" and cfg.general["theme_hint_v"] == 0
    assert "ui_theme" not in config_mod.load_settings()["general"]          # 老用户什么都不写
    config_mod.save_settings(cfg, general={"theme_hint_v": 1})              # 界面出过一次提示
    assert config_mod.load(CONFIG_TOML).general["theme_hint_v"] == 1


def test_theme_keys_registered_like_other_settings():
    assert config_mod.DEFAULT_GENERAL["ui_theme"] == "" and config_mod.DEFAULT_GENERAL["theme_hint_v"] == 0
    assert {"ui_theme", "theme_hint_v"} <= set(config_mod.NEW_GENERAL_KEYS_UI_THEME) <= set(config_mod.SETTINGS_GENERAL_KEYS)
    assert {"ui_theme", "theme_hint_v"} <= set(presets.EXCLUDE)            # 这台电脑的显示偏好 / 界面状态，不进预设
    assert config_mod._clean_general("theme_hint_v", "1") == 1 and config_mod._clean_general("theme_hint_v", -3) == 0


def test_new_install_default_lives_in_one_place():
    """默认主题只写在 config.py 的 UI_THEME_NEW_INSTALL 一处（George 不同意时一处改回）。界面 / 别的模块不写死默认值。"""
    src = open(os.path.join(ROOT, "seamstress", "config.py"), encoding="utf-8").read()
    assert len(re.findall(r"^UI_THEME_NEW_INSTALL\s*=", src, re.M)) == 1
    assert src.count("UI_THEME_NEW_INSTALL") >= 2                          # 定义 + _first_run_theme 里用
    html = open(os.path.join(R.UI, "index.html"), encoding="utf-8").read()
    assert "ui_theme || 'ink'" not in html and "ui_theme || \"ink\"" not in html


# ---------------- --chart-ours 与 charts.py ----------------
def test_chart_ours_ink_equals_charts_team_ink():
    """LANDING-PLAN §3：CSS 墨白 --chart-ours 必须和 seamstress/charts.py 的 CHART_TEAM_INK 同值（#4F86D9，PM 12-19 定）。
    charts.py 归战报线改；改之前这条会失败（main 上还是旧的 --brand-lo #2460B7）。"""
    css = R.theme_block("ink")["--chart-ours"].upper()
    assert css == "#4F86D9"
    assert charts.CHART_TEAM_INK.upper() == css, f"charts.py CHART_TEAM_INK = {charts.CHART_TEAM_INK}，CSS 墨白 --chart-ours = {css}"


def test_chart_ours_gwen_and_blue_white():
    assert R.root_tokens()["--chart-ours"].strip() == "var(--team-us)"     # 格温沿用现在的本队线（charts.py 格温 team_us 读同一个 token）
    bw = R.theme_block("blue-white")
    assert bw["--chart-ours"].upper() == bw["--gwen"].upper() == "#2159C7"  # 蓝白 = acc


# ---------------- 对比度（WCAG 2.x，从 index.html 实读实算）----------------
def _rgb(c):
    c = c.strip()
    m = re.fullmatch(r"#([0-9A-Fa-f]{6})", c)
    if m:
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) + (1.0,)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", c)
    if m:
        p = [float(x) for x in m.group(1).split(",")]
        return (p[0], p[1], p[2], p[3] if len(p) > 3 else 1.0)
    raise ValueError(c)


def _resolver(table):
    def res(v):
        v = v.strip()
        m = re.fullmatch(r"var\((--[\w-]+)\)", v)
        if m:
            return res(table[m.group(1)])
        m = re.fullmatch(r"color-mix\(in srgb,\s*(.+?)\s+(\d+)%\s*,\s*(.+)\)", v)
        if m:
            a, b, k = res(m.group(1)), res(m.group(3)), int(m.group(2)) / 100
            return tuple(a[i] * k + b[i] * (1 - k) for i in range(3)) + (1.0,)
        return _rgb(v)
    return res


def _lum(c):
    f = lambda v: (v / 255) / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4
    return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2])


def _cr(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


# PR2-PLAN 的规则：正文 4.5、图形 3；--faint（原型 deco）只作装饰、--gwen-lo（brand-lo）只作底面，不参与
TEXT = ("--text", "--text-2", "--muted", "--gwen", "--gwen-hi", "--gold", "--ok", "--warn", "--danger")
GRAPHIC = ("--silver", "--silver-lo", "--stitch-pink", "--lavender", "--chart-ours", "--team-us", "--team-them")
EXCLUDED = ("--faint", "--gwen-lo")
BACKS = ("--bg", "--surface-1", "--surface-2", "--surface-3", "--surface-1-solid")


def _bar_block():
    src = open(os.path.join(R.UI, "index.html"), encoding="utf-8").read()
    m = re.search(r'html\[data-theme="blue-white"\] :is\(header,footer\)\{(.*?)\}', src, re.S)
    return dict((k, v.strip()) for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", m.group(1)))


def _check(table, backs, fg_text, fg_graphic):
    res, bad = _resolver(table), []
    for fgs, need in ((fg_text, 4.5), (fg_graphic, 3.0)):
        for f in fgs:
            for b in backs:
                r = _cr(res(table[f]), res(table[b]))
                if r < need:
                    bad.append(f"{f} on {b} = {r:.2f} < {need}")
    return bad


@pytest.mark.parametrize("theme", ["ink", "blue-white"])
def test_theme_contrast(theme):
    table = dict(R.root_tokens())
    table.update(R.theme_block(theme))
    backs = BACKS + (("--bg-deep",) if theme == "ink" else ())     # 蓝白的 --bg-deep 是深蓝骨架（顶栏 / 页脚），那里换了一组字色，下面单独验
    assert not set(EXCLUDED) & set(TEXT + GRAPHIC)
    assert not _check(table, backs, TEXT, GRAPHIC)


def test_blue_white_bar_contrast():
    """蓝白的顶栏 / 页脚是深蓝底（--bg-deep），里面用深底那组字色（原型 --bar-text / --bar-muted）。"""
    table = dict(R.root_tokens())
    table.update(R.theme_block("blue-white"))
    bar = _bar_block()
    deep = table["--bg-deep"]
    table.update(bar)
    table["--bar-bg"] = deep
    assert not _check(table, ("--bar-bg", "--surface-1", "--surface-2", "--surface-3"),
                      ("--text", "--text-2", "--muted", "--gwen", "--gwen-hi", "--ok", "--gold", "--danger", "--warn"), ())


def test_contrast_checker_catches_low_contrast():
    t = {"--text": "#777777", "--bg": "#888888", "--x": "var(--text)"}
    assert _check(t, ("--bg",), ("--x",), ())
    assert _cr(_rgb("#FFFFFF"), _rgb("#000000")) == pytest.approx(21)


# ---------------- motion.js 与 :root 一一对应（唯一事实来源 = :root） ----------------
def test_motion_js_tables_mirror_root_tokens():
    js = open(os.path.join(R.UI, "motion.js"), encoding="utf-8").read()
    root = R.root_tokens()
    # MO.E 的 bez 参数 = :root --ease-* 的 cubic-bezier（MO.EC 直接读 :root，见 readD）
    e_block = js[js.index("const E = {"):js.index("};", js.index("const E = {"))]
    name = {"out": "out", "inOut": "in-out", "drawer": "drawer", "emph": "emph", "exit": "exit", "sew": "sew", "pop": "pop", "link": "link"}
    seen = 0
    for k, args in re.findall(r"(\w+): bez\(([^)]*)\)", e_block):
        css = root["--ease-" + name[k]].strip()
        want = "cubic-bezier(" + ",".join(a.strip() for a in args.split(",")) + ")"
        assert css == want, (k, css, want)
        seen += 1
    assert seen == len(name)
    # MO.D 的每个名字在 :root 都有 --d-*；本 PR 新增的都已登记
    names = []
    for grp in re.findall(r"D_NAMES(?: = \[|\.push\()([^\]\)]*)", js):
        names += re.findall(r"'([a-z-]+)'", grp)
    missing = [n for n in names if "--d-" + n not in root]
    assert not missing, missing
    for n in ("exit-page", "exit-bar", "exit-title", "enter-page", "enter-page-delay", "enter-title", "enter-title-delay", "sew", "link", "link-reveal", "breath"):
        assert n in names, n
    assert "'link'" in js[js.index("for (const n of ['out'"):js.index("for (const n of ['out'") + 120]


# ---------------- badge.js 浅色修正（不新增 token，只改指向）----------------
def test_badge_light_theme_fixes():
    bw = R.theme_block("blue-white")
    assert bw["--metal-silver-hi"] != "var(--text)" and bw["--metal-silver-hi"].upper() == R.root_tokens()["--silver"].strip().upper()
    js = open(os.path.join(R.UI, "badge.js"), encoding="utf-8").read()
    assert 'html[data-theme="blue-white"] .bdg .bdg-tag text{fill:var(--muted)}' in js
    assert 'html[data-theme="blue-white"] .bdg .bdg-tag path{stroke:var(--muted)}' in js
    assert "--metal-silver-hi" in R.theme_block("ink")                    # 键集合一致（墨白仍指 --text，深底上是亮的）
