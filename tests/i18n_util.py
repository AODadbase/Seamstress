"""ui/i18n.js 的共用解析（不是测试文件）：test_ui_raw_keys 与 test_i18n_keys 都用这里的函数，规则只写一份。

i18n.js 是普通脚本（多段 Object.assign 合并），用 node 在沙箱里执行后取各语言的键；没有 node 时调用方 skip。"""
import glob
import json
import os
import re
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "seamstress", "ui")
I18N_JS = os.path.join(UI, "i18n.js")
NODE = shutil.which("node")

_DUMP = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') +
  '\n;globalThis.__out = Object.fromEntries(Object.keys(I18N).map(l => [l, Object.keys(I18N[l])]));', ctx);
process.stdout.write(JSON.stringify(ctx.__out));
"""

_CALL_T = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {document: {documentElement: {}, querySelectorAll: () => []}}; vm.createContext(ctx);
const args = JSON.parse(process.argv[2]);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + '\n;' + (process.argv[3] || '') +
  '\n;globalThis.__out = ' + JSON.stringify(args) + '.map(([l, k]) => { LANG = l; return t(k); });', ctx);
process.stdout.write(JSON.stringify(ctx.__out));
"""


_DUMP_VALUES = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + '\n;globalThis.__out = I18N;', ctx);
process.stdout.write(JSON.stringify(ctx.__out));
"""


def load_values() -> dict:
    """{lang: {键: 文字}}，含 zh / en / es / ja / ko。"""
    out = subprocess.run([NODE, "-e", _DUMP_VALUES, I18N_JS], capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def load_keys() -> dict:
    """{lang: set(键)}，含 zh / en / es / ja / ko。"""
    out = subprocess.run([NODE, "-e", _DUMP, I18N_JS], capture_output=True, text=True, timeout=30, check=True).stdout
    return {k: set(v) for k, v in json.loads(out).items()}


def call_t(pairs, prelude: str = "") -> list:
    """在 node 里按 [(lang, key), …] 逐个调用 i18n.js 的 t()，返回结果列表（抛错则 CalledProcessError）。
    prelude：加载 i18n.js 之后、调用之前先执行的一段 JS（测试里临时注入键用）。"""
    out = subprocess.run([NODE, "-e", _CALL_T, I18N_JS, json.dumps([list(p) for p in pairs]), prelude], capture_output=True,
                         text=True, timeout=30, check=True).stdout
    return json.loads(out)


def ui_sources() -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(UI, "**", "*.html"), recursive=True)
                    + glob.glob(os.path.join(UI, "**", "*.js"), recursive=True)):
        if os.path.basename(p) in ("hof_icons.js",):          # 生成的图标数据，没有界面文字
            continue
        out[os.path.relpath(p, UI)] = open(p, encoding="utf-8").read()
    return out


def literal_keys(sources: dict | None = None) -> set:
    """`ui/**` 里所有字面量 `t('键')` / `t("键")` / `data-i18n*="键"`。"""
    lit = set()
    for _f, s in (sources or ui_sources()).items():
        lit |= set(re.findall(r"\bt\(\s*'([A-Za-z0-9_]+)'\s*[,)]", s))
        lit |= set(re.findall(r'\bt\(\s*"([A-Za-z0-9_]+)"\s*[,)]', s))
        lit |= set(re.findall(r'data-i18n(?:-[a-z]+)?="([^"]+)"', s))
    return lit


def dynamic_prefixes(sources: dict | None = None) -> set:
    """`t('<前缀>' + …)` 的前缀。"""
    found = set()
    for _f, s in (sources or ui_sources()).items():
        found |= set(re.findall(r"\bt\(\s*'([A-Za-z0-9_]+)'\s*\+", s))
        found |= set(re.findall(r'\bt\(\s*"([A-Za-z0-9_]+)"\s*\+', s))
    return found
