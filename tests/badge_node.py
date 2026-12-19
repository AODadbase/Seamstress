"""badge.js 的 node 沙箱（不是测试文件）：加载 i18n.js + 两个 hof_icons*.js + badge.js，按给定参数调 BADGE.svg / label。

只给不需要浏览器的断言用（输出字符串、几何）；DOM 只有 badge.js 用到的那几个方法的桩。"""
import json
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "seamstress", "ui")
NODE = shutil.which("node")
SCRIPTS = ("i18n.js", "hof_icons_seam.js", "hof_icons.js", "badge.js")

_RUN = r"""
const fs = require('fs'), vm = require('vm');
const el = () => ({style: {setProperty() {}}, setAttribute() {}, append() {}, prepend() {}, addEventListener() {},
  insertAdjacentHTML() {}, querySelector() { return el(); }, isConnected: true});
const document = {documentElement: {}, querySelectorAll: () => [], getElementById: () => null,
  createElement: el, createElementNS: el, head: el(), body: el()};
const ctx = {document, window: {}}; vm.createContext(ctx);
const [files, calls] = JSON.parse(fs.readFileSync(0, 'utf8'));
vm.runInContext(files.map(f => fs.readFileSync(f, 'utf8')).join('\n;\n') + '\n;globalThis.__B = window.BADGE; globalThis.__setLang = l => { LANG = l; };', ctx);
const out = calls.map(([fn, o, lang]) => { if (lang) ctx.__setLang(lang); return fn === 'label' ? ctx.__B.label(o) : ctx.__B.svg(o); });
process.stdout.write(JSON.stringify(out));
"""


def run(calls, badge_js: str | None = None) -> list:
    """calls = [("svg" | "label", o, lang | None), …] → 输出字符串列表。badge_js：换一份 badge.js（对比旧版用）。"""
    files = [os.path.join(UI, f) for f in SCRIPTS]
    if badge_js:
        files[-1] = badge_js
    out = subprocess.run([NODE, "-e", _RUN], input=json.dumps([files, [list(c) for c in calls]]), capture_output=True, text=True,
                         timeout=60, check=True).stdout
    return json.loads(out)
