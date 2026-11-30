#!/bin/bash
# 双击运行：在这台 Mac 上生成 Seamstress.app 和 Seamstress.dmg
set -e
cd "$(dirname "$0")/source"
echo "=== Seamstress Mac 打包 ==="

# 1. Xcode 命令行工具（编译 lolduck 需要）
if ! command -v swiftc >/dev/null; then
  echo "需要先安装 Xcode 命令行工具，正在弹出安装窗口；装好后请重新双击本文件。"
  xcode-select --install || true
  read -p "按回车键关闭…"; exit 1
fi
echo "编译 lolduck（第一次可能要 1~2 分钟）…"
swiftc mac/lolduck.swift -o mac/lolduck

# 2. Python 3.11+
PY=""
for c in /Library/Frameworks/Python.framework/Versions/3.1{4,3,2,1}/bin/python3 /Library/Frameworks/Python.framework/Versions/3.15/bin/python3 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)"; do
  if [ -n "$c" ] && [ -x "$c" ] && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "没有找到 Python 3.11 以上版本。请从 https://www.python.org/downloads/macos/ 安装后重新双击本文件。"
  open "https://www.python.org/downloads/macos/"
  read -p "按回车键关闭…"; exit 1
fi
echo "使用 Python：$PY"

# 3. 依赖
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  "$PY" -m venv --clear .venv
fi
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt pyinstaller
.venv/bin/pip install -q pywebview || echo "（窗口组件 pywebview 安装失败：App 会改用浏览器显示界面）"

# 4. 打包 .app
.venv/bin/pyinstaller --noconfirm --clean --distpath ../dist --workpath ../build packaging/Seamstress_mac.spec

# 5. 制作 .dmg（拖进“应用程序”即可安装）
cd ..
rm -rf build/dmg && mkdir -p build/dmg
cp -R dist/Seamstress.app build/dmg/
ln -s /Applications build/dmg/Applications
hdiutil create -volname "Seamstress" -srcfolder build/dmg -ov -format UDZO dist/Seamstress.dmg >/dev/null
echo ""
echo "完成！dist 文件夹里有 Seamstress.dmg 和 Seamstress.app。"
echo "打开 dmg，把 Seamstress 拖进“应用程序”就装好了。"
open dist
