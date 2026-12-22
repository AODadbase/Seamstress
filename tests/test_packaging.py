"""M4：两个 PyInstaller spec 把 U1–U8 新增的模块与素材都带进安装包，应用在测试环境里无窗口也能安全导入。

不需要装 PyInstaller：用桩执行 spec，取出 Analysis 的 datas / hiddenimports，按 datas 把文件"装"进临时的 _MEIPASS，
再让 config.resource_dir() 指向它（frozen），核对运行时实际会读的文件都在：
界面脚本 / 素材（index.html 引用的每个本地文件、manifest 登记的 seamstress/ui 素材、字体子集与字符表、OFL 全文、
credits.json）、中转源码（relay_deploy）。"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPECS = {"win": os.path.join(ROOT, "packaging", "Seamstress_win.spec"),
         "mac": os.path.join(ROOT, "packaging", "Seamstress_mac.spec")}


def run_spec(path):
    got = {}

    class Analysis:
        def __init__(self, scripts, **kw):
            got.update(kw, scripts=scripts)
            self.pure, self.scripts, self.binaries, self.datas = [], [], [], []

    hooks = types.ModuleType("PyInstaller.utils.hooks")

    def collect_all(pkg):
        raise ImportError(pkg)
    hooks.collect_all = collect_all
    saved = {k: sys.modules.get(k) for k in ("PyInstaller", "PyInstaller.utils", "PyInstaller.utils.hooks")}
    sys.modules.update({"PyInstaller": types.ModuleType("PyInstaller"), "PyInstaller.utils": types.ModuleType("PyInstaller.utils"),
                        "PyInstaller.utils.hooks": hooks})
    try:
        noop = lambda *a, **k: None  # noqa: E731
        g = {"SPECPATH": os.path.dirname(path), "Analysis": Analysis, "PYZ": noop, "EXE": noop, "COLLECT": noop, "BUNDLE": noop,
             "__file__": path}
        exec(compile(open(path, encoding="utf-8").read(), path, "exec"), g)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return got


@pytest.fixture(scope="module", params=sorted(SPECS))
def bundle(request, tmp_path_factory):
    spec = run_spec(SPECS[request.param])
    dest = tmp_path_factory.mktemp("meipass_" + request.param)
    for src, to in spec["datas"]:
        target = os.path.join(dest, to)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(target), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            os.makedirs(target, exist_ok=True)
            shutil.copy(src, target)
    return request.param, spec, str(dest)


def third_party_imports() -> set:
    """seamstress/*.py 与 main.py 里（含函数内）导入的顶层包，去掉标准库与本包。"""
    out = set()
    files = [os.path.join(ROOT, "main.py")] + [os.path.join(ROOT, "seamstress", f) for f in os.listdir(os.path.join(ROOT, "seamstress"))
                                               if f.endswith(".py")]
    for f in files:
        for node in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
            if isinstance(node, ast.Import):
                out |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                out.add(node.module.split(".")[0])
    return {m for m in out if m not in sys.stdlib_module_names and m not in ("seamstress", "__future__")}


# requirements.txt 的发行包名 → 导入名；build_*.command / .bat 另装 pywebview（Windows 带 pythonnet，macOS 带 pyobjc）
DIST_TO_MOD = {"requests": "requests", "psutil": "psutil", "websocket-client": "websocket", "pygame-ce": "pygame", "Pillow": "PIL",
               "pycaw": "pycaw", "comtypes": "comtypes", "tomli": "tomli",
               "discord.py": "discord", "PyNaCl": "nacl", "davey": "davey",          # R212 语音播报
               "winrt-runtime": "winrt", "winrt-Windows.Media.Control": "winrt",    # 2.4.1 系统媒体控制（media_win）
               "winrt-Windows.Foundation": "winrt", "winrt-Windows.Foundation.Collections": "winrt"}
BUILD_EXTRA = {"webview", "clr", "System", "objc", "PyObjCTools", "AppKit", "Foundation", "Quartz", "CoreAudio"}


def test_spec_hiddenimports_and_every_import_is_installed_by_the_build(bundle):
    """spec 的 hiddenimports 含懒加载的关键包（PIL 只在 radar 里用、webview 只在 run() 里用）；
    代码里导入的每个第三方包都由 requirements.txt 或构建脚本装上（PyInstaller 才能把它收进包里）。"""
    name, spec, _ = bundle
    hidden = {h.split(".")[0] for h in spec["hiddenimports"]}
    assert {"PIL", "pygame", "webview", "websocket"} <= hidden, name
    req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
    dists = {re.split(r"[<>=;\s]", ln.strip())[0] for ln in req.splitlines() if ln.strip() and not ln.startswith("#")}
    assert dists <= set(DIST_TO_MOD), dists - set(DIST_TO_MOD)
    # urllib3 随 requests 装上；audioop：3.12 是标准库，3.13 起由 discord.py 依赖的 audioop-lts 提供（tts.py 没有它也能用）
    provided = {DIST_TO_MOD[d] for d in dists} | BUILD_EXTRA | {"urllib3", "audioop"}
    assert not sorted(third_party_imports() - provided), sorted(third_party_imports() - provided)
    assert "pywebview" in open(os.path.join(ROOT, "packaging", "build_windows.bat"), encoding="utf-8").read()
    assert "pywebview" in open(os.path.join(ROOT, "packaging", "build_mac.command"), encoding="utf-8").read()


def test_bundled_ui_has_every_runtime_file(bundle, monkeypatch):
    name, spec, dest = bundle
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", dest, raising=False)
    from seamstress import config, radar
    assert config.resource_dir() == dest
    ui = os.path.join(dest, "seamstress", "ui")
    index = open(os.path.join(ui, "index.html"), encoding="utf-8").read()
    refs = set(re.findall(r'<(?:script|img|link)[^>]+(?:src|href)="([^":#?]+)"', index))
    assert {"i18n.js", "nav.js", "shell.js", "motion.js", "stitchwork.js", "party.js", "fame.js", "debrief.js", "recap.js",
            "tfx.js", "tfx_map.js", "badge.js", "coin.js", "hof_icons.js", "hof_icons_seam.js"} <= refs
    assert not [r for r in refs if not os.path.exists(os.path.join(ui, r))], name
    man = json.load(open(os.path.join(ROOT, "assets", "manifest.json"), encoding="utf-8"))
    ui_assets = [e["file"] for e in man["assets"] if e["file"].startswith("seamstress/ui/")]
    assert ui_assets and not [f for f in ui_assets if not os.path.exists(os.path.join(dest, f))], name
    for f in ("credits.json", "overlay.html", "assets/licenses/OFL-1.1.txt"):
        assert os.path.exists(os.path.join(ui, f)), f
    font, chars = radar.bundled_font()                         # 雷达图字体子集（U1）在包里能找到
    assert font and font.startswith(dest) and chars
    assert os.path.exists(os.path.join(dest, "relay", "src", "index.js"))     # relay_deploy 读它
    assert os.path.exists(os.path.join(dest, "config.toml"))


def test_specs_agree_on_datas():
    w, m = (run_spec(SPECS[k]) for k in ("win", "mac"))
    rel = lambda s: sorted((os.path.relpath(a, ROOT), b) for a, b in s["datas"])  # noqa: E731
    assert rel(w) == rel(m)


def test_app_imports_headless_and_main_refuses_other_platforms():
    """测试环境（Linux、无显示）：导入 app 不拉起窗口组件 / pygame 显示，main() 在非 Windows / macOS 上直接返回。"""
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import seamstress.app as a, main; "
            "assert 'webview' not in sys.modules; "
            "d = sys.modules.get('pygame.display'); assert d is None or not d.get_init(); "
            "a.main() if sys.platform not in ('win32', 'darwin') else None; print('ok')")
    r = subprocess.run([sys.executable, "-I", "-c", code, ROOT], capture_output=True, text=True, timeout=60, env=env, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-2000:]
    assert r.stdout.strip().endswith("ok")


def test_requirements_parse_and_winrt_capped():
    """第七轮审查 9：requirements.txt 每一行都是合法的 PEP 508；winrt 那几个包都有上限（runtime <5，投影包带 epoch 的 <5!0），
    4.x 能装、下一个大版本 / epoch 不会自动装上。"""
    req_mod = pytest.importorskip("packaging.requirements")
    from packaging.version import Version
    lines = [ln.strip() for ln in open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8")
             if ln.strip() and not ln.lstrip().startswith("#")]
    reqs = {r.name: r for r in map(req_mod.Requirement, lines)}
    winrt = {n: r for n, r in reqs.items() if n.startswith("winrt-")}
    assert len(winrt) == 4
    assert reqs["winrt-runtime"].specifier.contains("4.0.1") and not reqs["winrt-runtime"].specifier.contains("5.0")
    for n, r in winrt.items():
        if n == "winrt-runtime":
            continue
        spec = r.specifier
        assert spec.contains(Version("4!10.0.3")) and spec.contains(Version("4!10.0.26100.1")), n
        assert not spec.contains(Version("5!1.0")) and not spec.contains(Version("3.2.1")), n
        assert any(s.operator == "<" for s in spec), n
