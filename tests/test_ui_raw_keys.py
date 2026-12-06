"""界面不出现原始键名（Amendment 7 / gate P4d，PM 硬性条件 1；P5 交，只读 `ui/`）。

(a) 后端会输出的每个档位值（`titles` 的 SIL / GLD / PRM）在 I18N.zh 与 I18N.en 里都有 `rar_<值>`；
(b) `ui/**/*.html|js` 里所有字面量 `t('键')` / `data-i18n*="键"` 在 zh、en 两种语言里都存在（P9 test_i18n_keys 的这部分提前）；
(c) 所有动态前缀 `t('<前缀>' + …)` 都在 DYNAMIC 里登记了取值集合，每个取值在 zh、en 都有键；新出现、没登记的前缀直接失败。

i18n.js 是普通脚本（多段 Object.assign 合并），用 node 在沙箱里执行后取 `I18N.zh / I18N.en` 的键。"""
import glob
import json
import os
import re
import shutil
import subprocess

import pytest

from seamstress import achgen as A
from seamstress import app as app_mod
from seamstress import players
from seamstress import postgame
from seamstress import titles as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "seamstress", "ui")
INDEX = os.path.join(UI, "index.html")
NODE = shutil.which("node")
RAW = re.compile(r"\b(rar|hof|fame|coin|hx|tx|hf)_[a-z0-9_]+\b")   # F.3 文字验收的同一个正则

DUMP = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') +
  '\n;globalThis.__out = {zh: Object.keys(I18N.zh), en: Object.keys(I18N.en)};', ctx);
process.stdout.write(JSON.stringify(ctx.__out));
"""


@pytest.fixture(scope="module")
def keys():
    if not NODE:
        pytest.skip("node not installed")
    out = subprocess.run([NODE, "-e", DUMP, os.path.join(UI, "i18n.js")], capture_output=True, text=True, timeout=30,
                         check=True).stdout
    d = json.loads(out)
    return {"zh": set(d["zh"]), "en": set(d["en"])}


def ui_sources() -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(UI, "**", "*.html"), recursive=True)
                    + glob.glob(os.path.join(UI, "**", "*.js"), recursive=True)):
        if os.path.basename(p) in ("hof_icons.js",):          # 生成的图标数据，没有界面文字
            continue
        out[os.path.relpath(p, UI)] = open(p, encoding="utf-8").read()
    return out


def _index_array(name: str) -> list:
    m = re.search(r"const %s = \[([^\]]*)\]" % name, open(INDEX, encoding="utf-8").read())
    assert m, name
    return re.findall(r"'([a-z_]+)'", m.group(1))


def _team_opts() -> set:
    src = open(INDEX, encoding="utf-8").read()
    m = re.search(r"const TEAM_OPTS = \{(.*?)\};", src, re.S)
    assert m
    return set(re.findall(r"'([a-z_]+)'", m.group(1)))


def _relay_steps() -> set:
    src = open(os.path.join(ROOT, "seamstress", "relay_deploy.py"), encoding="utf-8").read()
    return set(re.findall(r'step\("([a-z_]+)"\)', src))


def _relay_errors() -> set:
    src = open(os.path.join(ROOT, "seamstress", "relay_deploy.py"), encoding="utf-8").read()
    return set(re.findall(r'DeployError\("([a-z_]+)"', src)) | {"api"}          # app._relay_deploy 兜底写 api


# 动态前缀 → 后端 / 界面可能给出的全部取值（新增前缀必须登记在这里）
DYNAMIC = {
    "rar_": lambda: {A.SIL, A.GLD, A.PRM} | {T.rarity(t[0]) for t in T.TITLES + T.HIDDEN + T.PARTY} - {""},
    "grp_": lambda: {g for g, _ids in app_mod.GROUPS},
    "kind_": lambda: {"song", "playlist", "preset", "synced", "custom"},    # library 的 scene type / playlist kind
    "pnote_": lambda: set(players.PLAYERS) - {"netease"},                   # 网易云不显示说明
    "nobg_": lambda: {"vip", "other"},
    "sec_": lambda: set(_index_array("SECS")),
    "secsub_": lambda: set(_index_array("SECS")),
    "team_": _team_opts,
    "relay_step_": _relay_steps,
    "relay_err_": _relay_errors,
    "dc_guide_": lambda: {"1", "2", "3", "4"},
    "relay_s2_": lambda: {"1", "2", "3", "4"},
    "six_": lambda: set(postgame.SIX) | {"survive"},
}


def test_a_rarity_values_have_labels(keys):
    vals = {A.SIL, A.GLD, A.PRM}
    assert vals == {"silver", "gold", "prism"}
    for lang in ("zh", "en"):
        missing = sorted(f"rar_{v}" for v in vals if f"rar_{v}" not in keys[lang])
        assert not missing, (lang, missing)
    # 所有后端会输出的 rarity（成就目录 / 称号）都在三档之内
    assert {e["rarity"] for e in A.build(A.synthetic_champs(3)).entries} <= vals
    assert {T.rarity(t[0]) for t in T.TITLES + T.HIDDEN + T.PARTY} <= vals | {""}


def test_b_literal_keys_exist(keys):
    lit = set()
    for _f, s in ui_sources().items():
        lit |= set(re.findall(r"\bt\(\s*'([A-Za-z0-9_]+)'\s*[,)]", s))
        lit |= set(re.findall(r'\bt\(\s*"([A-Za-z0-9_]+)"\s*[,)]', s))
        lit |= set(re.findall(r'data-i18n(?:-[a-z]+)?="([^"]+)"', s))
    assert len(lit) > 300                                          # 正则确实取到了
    for lang in ("zh", "en"):
        missing = sorted(lit - keys[lang])
        assert not missing, (lang, missing)


def test_c_dynamic_prefixes_registered_and_covered(keys):
    found = set()
    for _f, s in ui_sources().items():
        found |= set(re.findall(r"\bt\(\s*'([A-Za-z0-9_]+)'\s*\+", s))
        found |= set(re.findall(r'\bt\(\s*"([A-Za-z0-9_]+)"\s*\+', s))
        assert not re.search(r"\bt\(\s*`[^`]*\$\{", s), "t(`…${}`) 模板键：请改成 t('前缀' + 值) 并在 DYNAMIC 登记"
    unregistered = sorted(found - set(DYNAMIC))
    assert not unregistered, f"新的动态 i18n 前缀没有登记取值集合: {unregistered}"
    assert "rar_" in found
    for pre in sorted(found):
        vals = DYNAMIC[pre]()
        assert vals, pre
        for lang in ("zh", "en"):
            missing = sorted(pre + v for v in vals if pre + v not in keys[lang])
            assert not missing, (lang, missing)


def test_old_window_filters_use_three_tiers():
    """旧针织成就窗口的档位筛选按钮与 r-* 样式是三档（gate P4a 分给 U1 的"旧模态框三档"，P5 提前交）。"""
    src = open(INDEX, encoding="utf-8").read()
    assert "rarityName('prism')" in src and "rarityName('gold')" in src and "rarityName('silver')" in src
    for old in ("legendary", "'epic'", "r-epic", "r-rare", "rarityName('rare')"):
        assert old not in src, old
    for cls in ("r-prism", "r-gold", "r-silver"):
        assert "." + cls + "{" in src, cls


def test_raw_key_regex_matches_examples():
    assert RAW.search("George · rar_silver") and RAW.search("hf_shears") and not RAW.search("白银 · 黄金")
