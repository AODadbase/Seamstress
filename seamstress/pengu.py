"""Pengu Loader 插件的本机修整（Windows）。

插件是从网上下载的 zip 解压出来的，里面的 `Launch Seamstress.url` 带着"来自 Internet"的标记（Zone.Identifier）。
客户端里的插件拉不起 seamstress://（Pengu 的 CEF 不放行外部协议），只能让系统打开这个 .url，
Windows 对带标记、又指向非 http 协议的快捷方式每次都弹"文件下载 - 安全警告"，而且没有"不再询问"。

这里在程序启动时把这个文件在本机重写一遍：本机生成的文件没有标记，以后就不弹了。
只读注册表（HKLM 的 IFEO，不需要管理员），只写 plugins\\seamstress\\Launch Seamstress.url 这一个文件，
目录不存在就什么都不做；任何出错都吞掉（不能因为它影响启动）。
"""
from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)

IFEO_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe"
PLUGIN_DIR = "seamstress"
SHORTCUT = "Launch Seamstress.url"
SHORTCUT_BYTES = b"[InternetShortcut]\r\nURL=seamstress://launch\r\n"   # 和 pengu-plugin/seamstress/ 里的一字不差


def debugger_path(value: str) -> str:
    """IFEO 的 Debugger 值 → core.dll 路径。Pengu 写的是 `rundll32 "C:\\...\\core.dll", #6000`。"""
    value = (value or "").strip()
    if not value.lower().startswith("rundll32"):
        return ""
    rest = value[len("rundll32"):].strip()
    if rest.startswith('"'):
        end = rest.find('"', 1)
        return rest[1:end] if end > 0 else ""
    return rest.split(",", 1)[0].strip()                 # 万一没带引号


def plugins_dir_for(core_dll: str) -> str:
    """和 Pengu 自己一样：loader 目录下 config 里的 plugins_dir= 优先，否则 loader 目录\\plugins。"""
    loader = os.path.dirname(core_dll)
    try:
        with open(os.path.join(loader, "config"), encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line[0] in ";#" or "=" not in line:
                    continue
                k, v = (s.strip() for s in line.split("=", 1))
                if k == "plugins_dir" and v:
                    return v
    except OSError:
        pass
    return os.path.join(loader, "plugins")


def _read_debugger() -> str:
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, IFEO_KEY, 0, winreg.KEY_READ) as k:
        return str(winreg.QueryValueEx(k, "Debugger")[0])


def _league_dirs() -> list:
    """英雄联盟客户端目录的候选（和找 LCU 凭据用的是同一套：Riot 的安装记录、各盘默认位置；再加上正在运行的客户端）。"""
    dirs = []
    try:
        import psutil
        for p in psutil.process_iter(["name", "exe"]):
            if (p.info.get("name") or "").lower() == "leagueclientux.exe" and p.info.get("exe"):
                dirs.append(os.path.dirname(p.info["exe"]))
    except Exception:
        pass
    try:
        from . import riot
        dirs += [d for d in riot._candidate_dirs("") if d]
    except Exception:
        pass
    return dirs


def symlink_core(league_dirs) -> str:
    """Pengu 的 symlink 激活方式（1.1.0 起）不写 IFEO，而是在客户端目录放一个 version.dll，链接到 core.dll。"""
    for d in league_dirs:
        link = os.path.join(d, "version.dll")
        try:
            if os.path.islink(link):
                return os.path.realpath(link)
        except OSError:
            continue
    return ""


def find_plugin_dir(read_debugger=_read_debugger, league_dirs=_league_dirs) -> str:
    """装了 Pengu、而且装了我们插件 → plugins\\seamstress 的路径；否则 ""。
    先看 IFEO（全局激活），没有再看客户端目录里的 version.dll 链接（symlink 激活）。"""
    def plugin_dir(core: str) -> str:
        d = os.path.join(plugins_dir_for(core), PLUGIN_DIR) if core else ""
        return d if d and os.path.isdir(d) else ""

    try:
        d = plugin_dir(debugger_path(read_debugger()))
        if d:
            return d                    # IFEO 找到了：不再扫进程找客户端目录
    except Exception:
        pass
    try:
        return plugin_dir(symlink_core(league_dirs() if callable(league_dirs) else league_dirs))
    except Exception:
        return ""


def _has_zone_mark(path: str) -> bool:
    try:
        with open(path + ":Zone.Identifier", "rb"):
            return True
    except OSError:
        return False


def refresh_shortcut(plugin_dir: str, marked=_has_zone_mark) -> bool:
    """内容不对或带"来自 Internet"标记 → 写临时文件再原子替换（新文件不带标记）。返回是否重写了。"""
    path = os.path.join(plugin_dir, SHORTCUT)
    try:
        with open(path, "rb") as f:
            same = f.read() == SHORTCUT_BYTES
    except OSError:
        same = False
    if same and not marked(path):
        return False
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(SHORTCUT_BYTES)
    os.replace(tmp, path)
    return True


def fix_launch_shortcut() -> bool:
    """启动时调用：只在 Windows 打包版上做。"""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    try:
        d = find_plugin_dir()
        if d and refresh_shortcut(d):
            log.info("已在本机重写 Pengu 插件的启动文件（以后从 Pengu 启动不再弹安全警告）：%s", d)
            return True
    except Exception as e:
        log.debug("修整 Pengu 插件启动文件失败：%s", e)
    return False
