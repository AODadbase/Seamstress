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
    new = config_mod.UI_THEME_NEW_INSTALL                     # N9(a)：跟着常量走（George 改回 "" 时这条照样成立）
    assert new in config_mod.UI_THEMES
    assert cfg.general["ui_theme"] == new
    assert cfg.general["theme_hint_v"] == 1                   # 新装不出"新主题"提示
    saved = config_mod.load_settings()["general"]
    assert saved["ui_theme"] == new and saved["theme_hint_v"] == 1
    # 第二次启动（settings.json 已在）不再动它：用户改回格温后保持格温
    config_mod.save_settings(cfg, general={"ui_theme": ""})
    assert config_mod.load(CONFIG_TOML).general["ui_theme"] == ""


@pytest.mark.parametrize("marker", ["links.json", "library.json", "library-spotify.json"])
def test_user_data_without_settings_json_counts_as_existing(settings, marker):
    """N8：settings.json 不在、但已经有链接 / 歌曲库（老用户删了设置文件、或者文件写不进去过）→ 照老用户处理：格温、出一次提示。"""
    (settings.parent / marker).write_text("{}", encoding="utf-8")
    cfg = config_mod.load(CONFIG_TOML)
    assert cfg.general["ui_theme"] == "" and cfg.general["theme_hint_v"] == 0
    saved = config_mod.load_settings()["general"] if settings.exists() else {}
    assert "ui_theme" not in saved and "theme_hint_v" not in saved          # 主题这两项什么都不写


def test_first_run_theme_survives_unwritable_settings(settings, monkeypatch):
    """N9(c)：新装但 settings.json 写不进去（只读目录等）→ 这一次照样用新装默认（只在内存里），不报错。"""
    def boom(*a, **k):
        raise OSError("read-only")
    monkeypatch.setattr(config_mod, "save_settings", boom)
    cfg = config_mod.load(CONFIG_TOML)
    assert cfg.general["ui_theme"] == config_mod.UI_THEME_NEW_INSTALL and cfg.general["theme_hint_v"] == 1
    assert not settings.exists()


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
    code = re.sub(r"\s#\s.*$", "", src, flags=re.M)                         # 去掉注释
    assert code.count('"ink"') == sum(code.count(x) for x in ('UI_THEME_NEW_INSTALL = "ink"', '"a": "ink"', '"inkwhite": "ink"',
                                                              'UI_THEMES = ("", "ink"', '"ink": "#')), "config.py 里别处又写了 \"ink\""
    # N9(b)：别的 Python 模块 / 界面脚本不写"默认墨白"（读设置时的兜底值都必须是 "" 或者读 UI_THEME_NEW_INSTALL）
    dflt = re.compile(r"""ui_theme["']?\s*(?:\|\||\?\?|or)\s*["']ink["']|get\(\s*["']ui_theme["']\s*,\s*["']ink["']\s*\)|["']ui_theme["']\s*:\s*["']ink["']""")
    bad = []
    for d, ext in ((os.path.join(ROOT, "seamstress"), ".py"), (R.UI, ".js"), (R.UI, ".html")):
        for f in sorted(os.listdir(d)):
            if f.endswith(ext) and f != "config.py":
                if dflt.search(open(os.path.join(d, f), encoding="utf-8").read()):
                    bad.append(f)
    assert not bad, bad


# ---------------- --chart-ours 与 charts.py ----------------
def test_chart_ours_ink_equals_charts_team_ink():
    """LANDING-PLAN §3：CSS 墨白 --chart-ours 必须和 seamstress/charts.py 的 CHART_TEAM_INK 同值（#D6CAB2：12-19 PM 定 #4F86D9，12-21 George 要求墨白改白金后跟着改）。
    charts.py 归战报线改；改之前这条会失败（main 上还是旧的 --brand-lo #2460B7）。"""
    css = R.theme_block("ink")["--chart-ours"].upper()
    assert css == "#D6CAB2"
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
GRAPHIC = ("--silver", "--silver-lo", "--stitch-pink", "--lavender", "--chart-ours", "--team-us", "--team-them",
           "--p-1", "--p-2", "--p-3", "--p-4", "--p-5", "--p-avg")      # 玩家色（内容色）：QA L4
EXCLUDED = ("--faint", "--gwen-lo")
BACKS = ("--bg", "--surface-1", "--surface-2", "--surface-3", "--surface-1-solid")


def _bar_block():
    return R.dark_island_decls()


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
    """蓝白的顶栏 / 页脚 / 深色浮层是深蓝底（--bg-deep），里面用深底那组字色（原型 --bar-text / --bar-muted）。
    S1：派生别名（--mist / --silver / --chalk / --lavender …）在岛里重新声明过，这里按岛里的值实算——顶栏 / 页脚里真正用到的都验。"""
    table = dict(R.root_tokens())
    table.update(R.theme_block("blue-white"))
    bar = _bar_block()
    deep = table["--bg-deep"]
    table.update(bar)
    table["--bar-bg"] = deep
    # 岛里重新声明的别名：少一个，币 / .hdr-sw 之类就会拿到浅色主题那一份（深压深）
    for k in ("--mist", "--lace", "--silver", "--silver-lo", "--chalk", "--lavender", "--panel", "--panel2", "--surface-1-solid", "--gwen-lo", "--bow"):
        assert k in bar, k
    assert not _check(table, ("--bar-bg", "--surface-1", "--surface-2", "--surface-3"),
                      ("--text", "--text-2", "--muted", "--chalk", "--gwen", "--gwen-hi", "--ok", "--gold", "--danger", "--warn", "--mist", "--lace"),
                      ("--silver", "--silver-lo", "--lavender", "--team-us", "--team-them", "--chart-ours", "--metal-silver"))


def test_header_footer_aliases_actually_used_are_redeclared():
    """顶栏 / 页脚里实际用到的 var(--x)：只要 :root 里 --x 是派生的（值里有 var()），岛里就必须重新声明（不然按 <html> 上算好的浅色值继承）。"""
    src = open(os.path.join(R.UI, "index.html"), encoding="utf-8").read()
    root, bar = R.root_tokens(src), _bar_block()
    used = set()
    for f in ("index.html", "shell.js", "coin.js"):
        txt = open(os.path.join(R.UI, f), encoding="utf-8").read()
        for m in re.finditer(r"(?:header|footer|\.hdr-|\.brand|\.chips|\.pt-cap|coin)[^{}\n]*\{([^{}]*)\}", txt):
            used |= set(re.findall(r"var\((--[\w-]+)", m.group(1)))
        if f == "coin.js":
            used |= set(re.findall(r"var\((--[\w-]+)", txt))
    bw = R.theme_block("blue-white")
    eff = dict(root, **bw)                                                 # 蓝白里实际的定义（--silver-lo 等在蓝白表里才是 var() 派生）
    derived = {k for k in used if k in eff and "var(" in eff[k] and not k.startswith(("--d-", "--ease", "--fs", "--fw", "--font-", "--sh", "--r-", "--ring", "--bar-"))}   # --font-stage 是字体栈（引用 --sans），和主题无关
    assert {"--silver-lo", "--mist"} <= derived                            # 扫描本身有效（.hdr-sw 描边、币面）
    runtime = {"--accent", "--ease-spring", "--chalk-font", "--d-roll", "--d-flight", "--metal-gold", "--metal-gold-hi", "--metal-gold-lo",
               "--paper-grid", "--lining", "--weave-veil"}
    missing = sorted(derived - set(bar) - runtime)
    assert not missing, f"顶栏 / 页脚用到、但深蓝岛没重新声明的派生 token：{missing}"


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
    for n in ("exit-page", "exit-bar", "exit-title", "enter-page", "enter-page-delay", "enter-title", "enter-title-delay", "link", "link-reveal", "breath"):
        assert n in names, n
    ec = re.search(r"for \(const n of \[([^\]]*)\]\)\s*\n?\s*EC\[", js)                 # N9(f)：按 EC 那一行的名单读，不靠固定切片
    assert ec and "'link'" in ec.group(1), "MO.EC 没登记 link"
    assert "D.staggerCard = ms(cs.getPropertyValue('--stagger-card'))" in js and "'theme'" in js


# ---------------- badge.js 浅色修正（不新增 token，只改指向）----------------
def test_badge_light_theme_fixes():
    bw = R.theme_block("blue-white")
    assert bw["--metal-silver-hi"] != "var(--text)" and bw["--metal-silver-hi"].upper() == R.root_tokens()["--silver"].strip().upper()
    js = open(os.path.join(R.UI, "badge.js"), encoding="utf-8").read()
    assert 'html[data-theme="blue-white"] .bdg .bdg-tag text{fill:var(--muted)}' in js
    assert 'html[data-theme="blue-white"] .bdg .bdg-tag path{stroke:var(--muted)}' in js
    assert "--metal-silver-hi" in R.theme_block("ink")                    # 键集合一致（墨白仍指 --text，深底上是亮的）


# ---------------- token_spec 的 range 字符串与实际值不漂移（N9(e)）----------------
def test_token_spec_ranges_match_blocks():
    spec = R.ALLOW["token_spec"]
    root, ink, bw = R.root_tokens(), R.theme_block("ink"), R.theme_block("blue-white")
    bad = []
    for k, v in spec.items():
        if k.startswith("_") or "range" not in v:
            continue
        rng = v["range"].upper()
        for name, table in (("gwen", root), ("ink", ink), ("blue-white", bw)):
            val = table.get(k, "").strip()
            if re.fullmatch(r"#[0-9A-Fa-f]{6}", val) and val.upper() not in rng:
                bad.append(f"{k} {name} = {val}，range 写的是：{v['range']}")
    assert not bad, bad


# ---------------- 原生窗口首帧（S3）----------------
def test_window_theme_from_settings():
    from seamstress import app as app_mod

    class C:
        general = {}
    for v, q in (("", ""), ("ink", "ink"), ("blue-white", "blue-white"), ("A", "ink"), ("bogus", "")):
        C.general = {"ui_theme": v}
        url, bg = app_mod.window_theme(C)
        assert url == "?theme=" + q and bg == config_mod.UI_THEME_WINDOW_BG[q]
    # 窗口底色 = 各主题的 --bg（index.html 里的值）
    assert config_mod.UI_THEME_WINDOW_BG[""] == R.root_tokens()["--bg"].strip()
    for t in ("ink", "blue-white"):
        assert config_mod.UI_THEME_WINDOW_BG[t] == R.theme_block(t)["--bg"]
    src = open(os.path.join(ROOT, "seamstress", "app.py"), encoding="utf-8").read()
    assert "background_color=bg" in src and "url + url_t" in src and 'background_color="#0D1430"' not in src


# ---------------- QA L5：蓝白滚动条滑块对页面底色和面板都 ≥ 3:1（不新增 token）----------------
def test_blue_white_scrollbar_thumb_contrast():
    html = open(os.path.join(R.UI, "index.html"), encoding="utf-8").read()
    m = re.search(r':where\(html\[data-theme="blue-white"\]\) ::-webkit-scrollbar-thumb\{background:([^;}]+)\}', html)
    assert m, "蓝白滚动条规则不见了"
    v = m.group(1).strip()
    assert re.fullmatch(r"var\(--[\w-]+\)", v), v                       # 只用已有 token，不写死颜色、不半透明
    table = dict(R.root_tokens())
    table.update(R.theme_block("blue-white"))
    res = _resolver(table)
    for b in ("--bg", "--surface-1"):
        assert _cr(res(v), res(table[b])) >= 3.0, b
