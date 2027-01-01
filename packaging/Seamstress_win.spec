# PyInstaller 配置：生成 Seamstress.exe（文件夹版，供安装程序打包）
import os
from PyInstaller.utils.hooks import collect_all
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# R212：语音播报的 libopus 直接用 pygame-ce 安装包里自带的那一份（Windows：pygame/libopus-0.dll；macOS：universal2 的
# pygame/.dylibs/libopus.0.dylib），放到包里的 voice/ 下（seamstress/voice.py 先找那里）。找不到就不带：语音播报在设置页显示缺组件。
import glob
import importlib.util
_pg_spec = importlib.util.find_spec("pygame")
_pg = os.path.dirname(_pg_spec.origin) if _pg_spec and _pg_spec.origin else ""
VOICE_BINS = [(f, "voice") for f in sorted(glob.glob(os.path.join(_pg, "libopus*.dll")))[:1]] if _pg else []
VOICE_HIDDEN = ["discord", "discord.voice_client", "discord.opus", "discord.player", "nacl.secret", "nacl.utils", "davey"]

extra_datas, extra_bins, extra_hidden = [], [], []
for pkg in ("webview", "clr_loader", "pythonnet"):
    try:
        d, b, h = collect_all(pkg)
        extra_datas += d; extra_bins += b; extra_hidden += h
    except Exception:
        pass
# 2.4.1 系统媒体控制（seamstress/media_win.py）：pywinrt 每个投影命名空间旁边的 _table.pywinrt 是数据文件，
# 导入时由运行库读取，PyInstaller 按导入图收不到它 → 打出来的包一导入就失败（只会退回音量表判断）。全部收进来；
# CI 在打包后检查这些文件在不在（.github/workflows/build.yml）
try:
    from PyInstaller.utils.hooks import collect_data_files
    extra_datas += collect_data_files("winrt")
except Exception:
    pass

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "config.toml"), "."),
           (os.path.join(ROOT, "music"), "music"),
           (os.path.join(ROOT, "seamstress", "ui"), "seamstress/ui"),
           (os.path.join(ROOT, "seamstress", "commentary_pool.json"), "seamstress"),
           (os.path.join(ROOT, "seamstress", "roast_titles.json"), "seamstress"),
           (os.path.join(ROOT, "seamstress", "team_roast.json"), "seamstress"),
           (os.path.join(ROOT, "seamstress", "champ_classes.json"), "seamstress"),
           (os.path.join(ROOT, "seamstress", "champ_names.json"), "seamstress"),   # 代称：加重英雄按 id 认
           (os.path.join(ROOT, "seamstress", "voice_lines.json"), "seamstress"),
           (os.path.join(ROOT, "packaging", "licenses", "VOICE-THIRD-PARTY.txt"), "licenses"),
           (os.path.join(ROOT, "relay", "src"), "relay/src")] + extra_datas,
    binaries=extra_bins + VOICE_BINS,
    hiddenimports=["pygame", "PIL", "webview", "websocket", "pycaw", "comtypes", "winrt.windows.media.control", "winrt.windows.foundation", "winrt.windows.foundation.collections", "winrt.runtime", "clr", "webview.platforms.edgechromium",
                   "webview.platforms.winforms"] + extra_hidden + VOICE_HIDDEN,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Seamstress", console=False,
          icon=os.path.join(ROOT, "assets", "Seamstress.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="Seamstress")
