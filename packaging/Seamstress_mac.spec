# PyInstaller 配置：生成 Seamstress.app
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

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
           (os.path.join(ROOT, "relay", "src"), "relay/src")],
    binaries=[(os.path.join(ROOT, "mac", "lolduck"), "mac")],
    hiddenimports=["pygame", "PIL", "webview", "websocket"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Seamstress", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Seamstress")
app = BUNDLE(
    coll,
    name="Seamstress.app",
    icon=os.path.join(ROOT, "assets", "Seamstress.icns"),
    bundle_identifier="app.seamstress.desktop",
    info_plist={
        "CFBundleDisplayName": "Seamstress",
        "CFBundleName": "Seamstress",
        "CFBundleShortVersionString": "2.1.0",
        "LSMinimumSystemVersion": "14.2",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.music",
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        # 系统音频 Tap 需要这条说明，否则 macOS 不会弹出权限请求
        "NSAudioCaptureUsageDescription": "Seamstress 需要接管英雄联盟和网易云的声音，才能做音量渐变和节拍分析。不会录制或保存任何声音。",
        "NSAppleEventsUsageDescription": "Seamstress 需要控制 Spotify / Apple Music 播放和暂停。",
        "CFBundleURLTypes": [{"CFBundleURLName": "Seamstress", "CFBundleURLSchemes": ["seamstress"]}],
    },
)
