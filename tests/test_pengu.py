"""Pengu 插件启动文件：本机重写去掉"来自 Internet"标记，从 Pengu 启动不再弹"文件下载 - 安全警告"。"""
import os
import sys

from seamstress import pengu

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_shortcut_bytes_match_shipped_plugin():
    with open(os.path.join(ROOT, "pengu-plugin", "seamstress", pengu.SHORTCUT), "rb") as f:
        assert f.read() == pengu.SHORTCUT_BYTES


def test_debugger_path_variants():
    assert pengu.debugger_path('rundll32 "C:\\Pengu\\core.dll", #6000') == "C:\\Pengu\\core.dll"
    assert pengu.debugger_path('rundll32 "C:\\Pengu\\core.dll", #6000 ') == "C:\\Pengu\\core.dll"   # 1.1.6 末尾带空格
    assert pengu.debugger_path('RunDll32 "D:\\a b\\core.dll",#6000') == "D:\\a b\\core.dll"
    assert pengu.debugger_path("rundll32 C:\\Pengu\\core.dll, #6000") == "C:\\Pengu\\core.dll"
    assert pengu.debugger_path("C:\\other\\debugger.exe") == ""                 # 不是 Pengu
    assert pengu.debugger_path("") == ""
    assert pengu.debugger_path('rundll32 "C:\\broken') == ""


def _layout(tmp_path, config=None):
    loader = tmp_path / "pengu-loader-v1.1.6"
    (loader / "plugins" / "seamstress").mkdir(parents=True)
    if config is not None:
        (loader / "config").write_text(config, encoding="utf-8")
    return loader, f'rundll32 "{loader / "core.dll"}", #6000 '


def test_find_plugin_dir_default(tmp_path):
    loader, dbg = _layout(tmp_path)
    assert pengu.find_plugin_dir(lambda: dbg) == str(loader / "plugins" / "seamstress")


def test_find_plugin_dir_config_override(tmp_path):
    other = tmp_path / "my-plugins"
    (other / "seamstress").mkdir(parents=True)
    _, dbg = _layout(tmp_path, f"; comment\nuse_hotkeys=true\nplugins_dir = {other}\n")
    assert pengu.find_plugin_dir(lambda: dbg) == str(other / "seamstress")


def test_find_plugin_dir_absent(tmp_path):
    loader = tmp_path / "pengu"
    (loader / "plugins").mkdir(parents=True)                                  # 装了 Pengu，没装我们的插件
    assert pengu.find_plugin_dir(lambda: f'rundll32 "{loader / "core.dll"}", #6000') == ""
    assert pengu.find_plugin_dir(lambda: f'rundll32 "{tmp_path / "gone" / "core.dll"}", #6000') == ""

    def no_key():
        raise FileNotFoundError("no IFEO key")                                # 没装 Pengu
    assert pengu.find_plugin_dir(no_key) == ""


def test_refresh_rewrites_marked_file_only_when_needed(tmp_path):
    d = tmp_path / "seamstress"
    d.mkdir()
    p = d / pengu.SHORTCUT
    p.write_bytes(pengu.SHORTCUT_BYTES)
    marks = {str(p): True}
    marked = lambda path: marks.get(path, False)
    assert pengu.refresh_shortcut(str(d), marked) is True                     # 带标记 → 重写
    assert p.read_bytes() == pengu.SHORTCUT_BYTES
    assert not (d / (pengu.SHORTCUT + ".tmp")).exists()
    marks.clear()
    assert pengu.refresh_shortcut(str(d), marked) is False                    # 干净 → 不动
    p.write_bytes(b"[InternetShortcut]\r\nURL=https://evil.example/\r\n")
    assert pengu.refresh_shortcut(str(d), marked) is True                     # 内容不对 → 改回来
    assert p.read_bytes() == pengu.SHORTCUT_BYTES
    p.unlink()
    assert pengu.refresh_shortcut(str(d), marked) is True                     # 缺了 → 补上
    assert sorted(os.listdir(d)) == [pengu.SHORTCUT]                          # 只碰这一个文件


def test_noop_outside_windows_frozen(monkeypatch):
    called = []
    monkeypatch.setattr(pengu, "find_plugin_dir", lambda *a: called.append(1) or "")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert pengu.fix_launch_shortcut() is False
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert pengu.fix_launch_shortcut() is False                               # 源码运行
    assert not called


def test_errors_never_escape(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(pengu, "find_plugin_dir", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    assert pengu.fix_launch_shortcut() is False


def _symlink(src, dst):
    try:
        os.symlink(src, dst)
    except (OSError, NotImplementedError) as e:          # Windows 没开开发者模式时建不了链接
        import pytest
        pytest.skip(f"不能建符号链接：{e}")


def _no_ifeo():
    raise FileNotFoundError("no IFEO key")


def test_symlink_mode_only(tmp_path):
    """Pengu 的 symlink 激活：不写 IFEO，客户端目录里 version.dll → core.dll。"""
    loader, _ = _layout(tmp_path)
    (loader / "core.dll").write_bytes(b"")
    league = tmp_path / "Riot Games" / "League of Legends"
    league.mkdir(parents=True)
    _symlink(loader / "core.dll", league / "version.dll")
    assert pengu.find_plugin_dir(_no_ifeo, lambda: [str(tmp_path / "nope"), str(league)]) == \
        os.path.join(os.path.realpath(loader), "plugins", "seamstress")


def test_ifeo_wins_when_both_present(tmp_path):
    loader, dbg = _layout(tmp_path)
    other = tmp_path / "other-pengu"
    (other / "plugins" / "seamstress").mkdir(parents=True)
    (other / "core.dll").write_bytes(b"")
    league = tmp_path / "league"
    league.mkdir()
    _symlink(other / "core.dll", league / "version.dll")
    assert pengu.find_plugin_dir(lambda: dbg, lambda: [str(league)]) == str(loader / "plugins" / "seamstress")


def test_symlink_to_missing_target(tmp_path):
    league = tmp_path / "league"
    league.mkdir()
    _symlink(tmp_path / "gone" / "core.dll", league / "version.dll")
    (league / "plugins").mkdir()                        # 别被客户端目录自己的东西骗到
    assert pengu.find_plugin_dir(_no_ifeo, lambda: [str(league)]) == ""


def test_real_version_dll_is_not_a_link(tmp_path):
    league = tmp_path / "league"
    league.mkdir()
    (league / "version.dll").write_bytes(b"MZ")          # 普通文件，不是 Pengu 的链接
    assert pengu.find_plugin_dir(_no_ifeo, lambda: [str(league)]) == ""


def test_symlink_lookup_skipped_when_ifeo_finds_plugin(tmp_path):
    """IFEO 已经找到插件目录：不去扫进程 / 客户端目录（每次启动都多扫一次没必要）。"""
    loader, dbg = _layout(tmp_path)
    def boom():
        raise AssertionError("不该再找客户端目录")
    assert pengu.find_plugin_dir(lambda: dbg, boom) == str(loader / "plugins" / "seamstress")
