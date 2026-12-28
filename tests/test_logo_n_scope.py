"""logo N 的许可条件（PM 2026-12-28 裁定 PR 159：按 modified = true + derived_from = r35 批准，附两个条件）。

(a) logo N 只在应用内用：顶栏（赛后小窗头条的小尺寸版在 PR 159 并排盲比第二轮撤掉：0.9x 下 5/5 认不出）。不做应用图标、安装包图标、README 头图、机器人头像、网站 logo。
    这里把这些地方逐个找出来断言它们不引用 logo N（文字引用 + 图标文件的字节 / 清单出处），
    并且整个仓库里引用 logo N 文件的地方只有白名单里这几个。
(b) 留一个开关换回 r3.3 原创剪刀版：和 r35 的后备同一做法（shears.js 的 NAV_SHEARS 一行常量 → 这里是 logo.js 的 LOGO_N）。
    后备文件在、和 logo N 同框同 class、许可是原创；按注释改那一行后只剩后备一个生效值。
    浏览器里真换一次的用例在 tests/ui/test_logo_n.py（test_fallback_switch_*）。
"""
import json
import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
UI = ROOT / "seamstress" / "ui"
LOGO = "seamstress/ui/assets/logo-n.svg"
FALLBACK = "seamstress/ui/assets/logo-n-r33.svg"
R33 = "seamstress/ui/assets/shears/hallowed-shears-r33.svg"
R35 = "seamstress/ui/assets/shears/gwen-scissors-r35.svg"
# logo N 文件名 / 内部标记：文件名两种写法，SVG 根上的 data-ver（防止把内容整段抄进别处）
NEEDLES = (b"logo-n.svg", b"logo-n-r33.svg", b"logo-n", b'data-ver="N"', b'data-ver="N-r33"', b"lgn-body", b"lgn-glow")

# 允许引用 logo N 的文件（应用内的两处 + 唯一入口 + 许可登记 + 测试）
ALLOWED_REFS = {
    "seamstress/ui/logo.js",                    # 唯一入口（LOGO_N）
    "seamstress/ui/index.html",                 # 顶栏（只在注释里提到文件名，图由 logo.js 内联）
    "assets/manifest.json", "seamstress/ui/credits.json",   # 许可登记
    "README.md", "README.zh-CN.md",             # 只许在第三方素材致谢一节（见 test_readme_header_is_not_logo_n）
    LOGO, FALLBACK,
}


def _tracked():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def _manifest():
    return {e["file"]: e for e in json.loads((ROOT / "assets/manifest.json").read_text("utf-8"))["assets"]}


# ---------------- (a) 只在应用内 ----------------
def test_only_in_app_places_reference_logo_n():
    bad = []
    for rel in _tracked():
        if rel.startswith("tests/") or rel in ALLOWED_REFS:
            continue
        p = ROOT / rel
        if not p.is_file():
            continue
        data = p.read_bytes()
        hit = [n.decode() for n in NEEDLES if n in data]
        if hit:
            bad.append((rel, hit))
    assert not bad, f"logo N 只许在应用内用（顶栏 / 赛后小窗），这些文件引用了它：{bad}"


def test_only_the_header_loads_logo_js():
    """只有主窗口（顶栏）载入 logo.js；赛后小窗头条不放 logo（PR 159 并排盲比第二轮：0.9x 下 5/5 读成领结 / 色块）。"""
    pages = sorted(p.name for p in UI.glob("*.html") if re.search(r'<script src="logo\.js"', p.read_text("utf-8")))
    assert pages == ["index.html"], pages
    html = (UI / "index.html").read_text("utf-8")
    assert len(re.findall(r"<[a-z]+ [^>]*\bdata-logo-n\b", html)) == 1           # 一个格子：顶栏
    assert not re.search(r'<(?:img|link|meta)[^>]+logo-n', html)            # 不直接当 <img> / favicon / og:image 用
    for p in UI.glob("*.html"):
        if p.name != "index.html":
            assert "data-logo-n" not in p.read_text("utf-8"), p.name


# 应用图标、安装包图标：打包配置指向的图标文件 + 仓库里所有图标类文件
ICON_FILES = ["assets/Seamstress.ico", "assets/Seamstress.icns", "assets/icon-1024.png", "assets/icon-256.png", "assets/icon-128.png",
              "assets/icon.svg", "assets/icon-scissors.svg", "assets/icon-doll.svg", "assets/icon-scissors-1024.png", "assets/icon-doll-1024.png",
              "seamstress/ui/logo.png", "docs/icon.png", "site/public/favicon.png"]


def test_packaging_icons_are_not_logo_n():
    specs = {"packaging/Seamstress_win.spec": r'icon=os\.path\.join\(ROOT, "assets", "Seamstress\.ico"\)',
             "packaging/Seamstress_mac.spec": r'icon=os\.path\.join\(ROOT, "assets", "Seamstress\.icns"\)',
             "packaging/seamstress.iss": r"SetupIconFile=\.\.\\assets\\Seamstress\.ico"}
    for rel, want in specs.items():
        txt = (ROOT / rel).read_text("utf-8")
        assert re.search(want, txt), (rel, "应用 / 安装包图标应仍是 assets/Seamstress.ico / .icns")
        assert "logo-n" not in txt and "lgn" not in txt, rel
        for m in re.finditer(r"""(?:icon=|IconFile=)[^\n]*""", txt):
            assert "logo" not in m.group(0).lower(), (rel, m.group(0))


@pytest.mark.parametrize("rel", ICON_FILES)
def test_icon_files_are_not_logo_n(rel):
    p = ROOT / rel
    if not p.exists():
        pytest.skip(f"{rel} 不在仓库里")
    data = p.read_bytes()
    assert not any(n in data for n in NEEDLES), rel
    logo_bytes = {(ROOT / LOGO).read_bytes(), (ROOT / FALLBACK).read_bytes()}
    assert data not in logo_bytes, rel
    e = _manifest().get(rel)
    if e:
        # 清单里登记了的图标：出处不能是 logo N；许可不能是 Riot 粉丝作品（logo N 的许可）
        assert e.get("derived_from") not in (LOGO, FALLBACK), e
        assert e["license"] != "LicenseRef-Riot-Fan-Content-Policy", e


def test_nothing_is_derived_from_logo_n():
    """不许有任何素材（图标、头像、网站图）从 logo N 导出。"""
    bad = [f for f, e in _manifest().items() if e.get("derived_from") in (LOGO, FALLBACK)]
    assert not bad, bad


@pytest.mark.parametrize("name", ["README.md", "README.zh-CN.md"])
def test_readme_header_is_not_logo_n(name):
    txt = (ROOT / name).read_text("utf-8")
    head = txt.split("\n## ", 1)[0]                                   # 第一个二级标题之前 = 头图和简介
    assert "logo-n" not in head, name
    imgs = re.findall(r'<img[^>]+src="([^"]+)"', head) + re.findall(r"!\[[^\]]*\]\(([^)]+)\)", head)
    assert imgs and all("logo-n" not in s for s in imgs), imgs
    # 正文里只在第三方素材致谢那一行出现（许可登记），而且是那一节里
    for line in txt.splitlines():
        if "logo-n" in line:
            assert line.startswith("- Seamstress (logo N") and "seamstress/ui/assets/logo-n.svg" in line, line


@pytest.mark.parametrize("folder", ["site", "cloudbot", "relay", "pengu-plugin", "mac", "docs"])
def test_website_bot_and_plugins_do_not_use_logo_n(folder):
    """网站（site/public：favicon、页面）、Discord 机器人（cloudbot：头像 / 嵌入图）、中继、插件、文档图都不用 logo N。"""
    hits = []
    for rel in _tracked():
        if rel.startswith(folder + "/"):
            data = (ROOT / rel).read_bytes() if (ROOT / rel).is_file() else b""
            if any(n in data for n in NEEDLES):
                hits.append(rel)
    assert not hits, hits
    if folder == "site":
        html = (ROOT / "site/public/index.html").read_text("utf-8")
        icons = re.findall(r'<link[^>]+rel="[^"]*icon[^"]*"[^>]+href="([^"]+)"', html)
        assert icons == ["favicon.png"], icons


def test_backend_never_points_a_window_or_bot_icon_at_logo_n():
    """pywebview 窗口图标、托盘、机器人：Python 侧完全不引用 logo N（图只在页面里由 logo.js 内联）。"""
    hits = [rel for rel in _tracked() if rel.endswith(".py") and not rel.startswith("tests/")
            and any(n in (ROOT / rel).read_bytes() for n in NEEDLES)]
    assert not hits, hits


# ---------------- (b) 一键换回 r3.3 ----------------
LOGO_JS = UI / "logo.js"
ACTIVE = re.compile(r"^const LOGO_N = '([^']+)';$", re.M)
COMMENTED = re.compile(r"^//\s+const LOGO_N = '([^']+)';$", re.M)


def switch_to_fallback(js: str) -> str:
    """按 logo.js 注释写的做法拨开关：注释里那一行换成生效的，原来生效的那行删掉（测试 / 运维共用同一个函数）。"""
    fb = COMMENTED.search(js).group(1)
    return ACTIVE.sub(lambda m: f"const LOGO_N = '{fb}';", js, count=1)


def test_one_switch_constant_like_shears():
    js = LOGO_JS.read_text("utf-8")
    assert ACTIVE.findall(js) == ["assets/logo-n.svg"], ACTIVE.findall(js)          # 现在生效的是 logo N
    assert COMMENTED.findall(js) == ["assets/logo-n-r33.svg"], COMMENTED.findall(js)  # 后备写在紧挨着的注释里
    assert js.count("assets/logo-n") == 2                                             # 文件名只出现在这两行（一个开关）
    # 和 r35 的后备同一做法：shears.js 同样是一行生效常量 + 一行注释掉的 r33
    sh = (UI / "shears.js").read_text("utf-8")
    assert re.search(r"^const NAV_SHEARS = 'assets/shears/gwen-scissors-r35\.svg';$", sh, re.M)
    assert re.search(r"^//\s+const NAV_SHEARS = 'assets/shears/hallowed-shears-r33\.svg';$", sh, re.M)
    flipped = switch_to_fallback(js)
    assert ACTIVE.findall(flipped) == ["assets/logo-n-r33.svg"], flipped
    # 页面里没有别处写死文件名：拨了开关，顶栏跟着换
    for name in ("index.html", "overlay.html"):
        html = (UI / name).read_text("utf-8")
        assert not re.search(r'(?:src|href)="assets/logo-n', html), name


def _svg_shape(path):
    s = (ROOT / path).read_text("utf-8")
    return {"viewBox": re.search(r'viewBox="([^"]+)"', s).group(1),
            "classes": set(c for grp in re.findall(r'class="([^"]+)"', s) for c in grp.split()),
            "ids": set(re.findall(r'\bid="([^"]+)"', s)), "text": s}


def test_fallback_file_matches_logo_frame_and_is_original():
    a, b = _svg_shape(LOGO), _svg_shape(FALLBACK)
    assert a["viewBox"] == b["viewBox"], (a["viewBox"], b["viewBox"])     # 同一个框：顶栏的排版不用动
    assert b["classes"] <= a["classes"], b["classes"] - a["classes"]       # 同一组主题 class：墨白换色规则对后备同样生效（后备没有浅色描边线，少一个 lfs）
    assert {"lf", "lk", "lp", "lb", "lr"} <= b["classes"], b["classes"]
    for s in (a, b):                                                      # 没有光晕（PR 159 并排盲比第二轮：辉光让 1x 读成发光的「X」）
        assert "lg" not in s["classes"] and "lgn-glow" not in s["ids"] and "feGaussianBlur" not in s["text"], s["ids"]
    assert a["ids"] == b["ids"], (a["ids"], b["ids"])
    for s in (a["text"], b["text"]):                                       # 静态：不带脚本、事件、动画
        assert not re.search(r"<script|\son\w+=|<animate|<set\b|javascript:", s)
        assert "<use" not in s                                             # 几何直接画在滤镜组里（内联后 CSS 能选到每个形状）
    assert "r35" not in b["text"] and "sh35" not in b["text"]              # 后备里没有 r35 的东西
    m = _manifest()
    assert m[FALLBACK]["license"] == "LicenseRef-Seamstress-Original" and m[FALLBACK]["derived_from"] == R33, m[FALLBACK]
    assert m[LOGO]["license"] == "LicenseRef-Riot-Fan-Content-Policy" and m[LOGO]["modified"] and m[LOGO]["derived_from"] == R35, m[LOGO]
