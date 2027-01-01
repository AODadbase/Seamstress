# PyInstaller 配置：生成 Seamstress.app
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# R212：语音播报的 libopus 直接用 pygame-ce 安装包里自带的那一份（Windows：pygame/libopus-0.dll；macOS：universal2 的
# pygame/.dylibs/libopus.0.dylib），放到包里的 voice/ 下（seamstress/voice.py 先找那里）。找不到就不带：语音播报在设置页显示缺组件。
import glob
import importlib.util
_pg_spec = importlib.util.find_spec("pygame")
_pg = os.path.dirname(_pg_spec.origin) if _pg_spec and _pg_spec.origin else ""
VOICE_BINS = [(f, "voice") for f in sorted(glob.glob(os.path.join(_pg, ".dylibs", "libopus*.dylib")))[:1]] if _pg else []
VOICE_HIDDEN = ["discord", "discord.voice_client", "discord.opus", "discord.player", "nacl.secret", "nacl.utils", "davey"]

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
           (os.path.join(ROOT, "relay", "src"), "relay/src")],
    binaries=[(os.path.join(ROOT, "mac", "lolduck"), "mac")] + VOICE_BINS,
    hiddenimports=["pygame", "PIL", "webview", "websocket"] + VOICE_HIDDEN,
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
        "CFBundleShortVersionString": "2.5.0",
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
