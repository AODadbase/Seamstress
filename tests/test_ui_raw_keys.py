"""界面不出现原始键名（Amendment 7 / gate P4d，PM 硬性条件 1；P5 交，只读 `ui/`）。

(a) 后端会输出的每个档位值（`titles` 的 SIL / GLD / PRM）在 I18N.zh 与 I18N.en 里都有 `rar_<值>`；
(b) 字面量键在 zh、en 里都存在——P9 起移到 `test_i18n_keys.py`（解析函数共用 `tests/i18n_util.py`）；
(c) 所有动态前缀 `t('<前缀>' + …)` 都在 DYNAMIC 里登记了取值集合，每个取值在 zh、en 都有键；新出现、没登记的前缀直接失败。

i18n.js 是普通脚本（多段 Object.assign 合并），用 node 在沙箱里执行后取 `I18N.zh / I18N.en` 的键。"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i18n_util import NODE, ROOT, UI, dynamic_prefixes, load_keys, ui_sources  # noqa: E402

from seamstress import achgen as A  # noqa: E402
from seamstress import app as app_mod  # noqa: E402
from seamstress import players  # noqa: E402
from seamstress import postgame  # noqa: E402
from seamstress import titles as T  # noqa: E402

INDEX = os.path.join(UI, "index.html")
RAW = re.compile(r"\b(rar|hof|fame|coin|hx|tx|hf)_[a-z0-9_]+\b")   # F.3 文字验收的同一个正则


@pytest.fixture(scope="module")
def keys():
    if not NODE:
        pytest.skip("node not installed")
    return load_keys()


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
    "motion_": lambda: {"full", "lite", "off"},                          # U8 预设差异行：motion_level 的取值（shell.js val()）
    "relay_step_": _relay_steps,
    "dc_guide_": lambda: {"1", "2", "3", "4"},
    "six_": lambda: set(postgame.SIX) | {"survive"},
    "sw_size_": lambda: {str(n) for n in A.SIZES.values()},             # 组队称号卡第二行的人数（2 / 3 / 5）
    # U5 组排页（party.js）：A.4 #2 bets.state / reason、盘口 id、币榜 relay、位置
    "bets_state_": lambda: {"closed", "open", "locked", "settling", "settled", "cancelled"},
    "bets_reason_": lambda: {"disabled", "no_relay", "offline", "old_relay", "solo", "not_party", "phase", "mode"},
    "pt_line_": lambda: {"open", "locked", "settling", "settled", "cancelled"},
    "bet_mkt_": lambda: {"dmg", "tank", "both"},
    "pt_mkt_": lambda: {"dmg_d", "tank_d", "both_d"},
    "board_relay_": lambda: {"ok", "old", "offline", "none"},
    "rc_pos_": lambda: {"top", "jg", "mid", "bot", "sup"},
    # UI 刷新 2.2（开发 B）：组排页阶段线四站；塔罗四个花色的关键词
    "pb_ph_": lambda: {"lobby", "champ", "game", "post"},
    "tarot_kw_": lambda: {"0", "1", "2", "3"},
    # R-004 名人堂四档（fame.js tierName）：宗师 / 钻石 / 铂金 / 黑铁
    "fm_tier_": lambda: {"T0", "T1", "T2", "T3"},
    # U7 组队战报（debrief.js）：队友状态（A.4 #25 mates[].state）、thread 的 by / 多杀数 / 资源种类（D.3）、名人堂称号状态（E.10）
    "debrief_state_": lambda: {"ok", "waiting", "missing", "no_app", "old", "offline"},
    "db_by_": lambda: {"turret", "minion", "monster", "other"},
    "db_by_s_": lambda: {"turret", "minion", "monster"},
    "db_multi_": lambda: {"2", "3", "4", "5"},
    "db_obj_": lambda: {"drake", "elder", "baron", "herald", "horde", "tower", "inhib"},
    "db_fs_": lambda: {"active", "contested", "challenging", "lost"},
    # WS3：Discord 机器人设置页的错误码 = discord_bot.ERRORS（2.2 flow 起含 ERRORS_2_2）。
    # 2.2 flow 删掉了旧的 6 步机器人指南（dc_bot_s1..6）、旧中转向导（relay_s2_1..4）和部署错误键（relay_err_*，
    # 部署错误改由 relay_deploy.explain() 在后端给人话），这些前缀不再登记。
    "dc_err_": lambda: set(__import__("seamstress.discord_bot", fromlist=["ERRORS"]).ERRORS),
    # R212：语音播报（结果代码 = voice.RESULTS；没有中文语音时的系统设置路径；台词语言；设置步骤 1–5）
    "vc_r_": lambda: set(__import__("seamstress.voice", fromlist=["RESULTS"]).RESULTS),
    "vc_how_": lambda: {"win", "mac"},
    "vc_lang_": lambda: {"zh", "en", "auto"},
    "vc_guide_s": lambda: {"1", "2", "3", "4", "5"},
    # 设置 › 常规「音浪风格」方块（index.html t('wave_style_' + k)，k = music.js WAVE_STYLES = config.WAVE_STYLES）
    "wave_style_": lambda: set(__import__("seamstress.config", fromlist=["WAVE_STYLES"]).WAVE_STYLES),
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


def test_c_dynamic_prefixes_registered_and_covered(keys):
    found = dynamic_prefixes()
    for _f, s in ui_sources().items():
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
    """档位筛选是三档（gate P4a 分给 U1 的"旧模态框三档"，P5 提前交）。U4 起旧模态框删除，同一条检查落在针织成就整页
    （ui/stitchwork.js）：档位按钮只有 silver / gold / prism，名字走 rar_<档>；旧的 legendary / epic / rare 不再出现在 ui/。"""
    sw = open(os.path.join(UI, "stitchwork.js"), encoding="utf-8").read()
    assert "const TIERS = ['silver', 'gold', 'prism']" in sw and "t('rar_' +" in sw
    for f in ("index.html", "stitchwork.js"):
        src = open(os.path.join(UI, f), encoding="utf-8").read()
        for old in ("legendary", "'epic'", "r-epic", "r-rare", "rarityName('rare')"):
            assert old not in src, (f, old)


def test_raw_key_regex_matches_examples():
    assert RAW.search("George · rar_silver") and RAW.search("hf_shears") and not RAW.search("白银 · 黄金")
