# PyInstaller 配置：生成 Seamstress.exe（文件夹版，供安装程序打包）
import os
from PyInstaller.utils.hooks import collect_all
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

extra_datas, extra_bins, extra_hidden = [], [], []
for pkg in ("webview", "clr_loader", "pythonnet"):
    try:
        d, b, h = collect_all(pkg)
        extra_datas += d; extra_bins += b; extra_hidden += h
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
           (os.path.join(ROOT, "relay", "src"), "relay/src")] + extra_datas,
    binaries=extra_bins,
    hiddenimports=["pygame", "PIL", "webview", "websocket", "pycaw", "comtypes", "clr", "webview.platforms.edgechromium",
                   "webview.platforms.winforms"] + extra_hidden,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Seamstress", console=False,
          icon=os.path.join(ROOT, "assets", "Seamstress.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="Seamstress")
