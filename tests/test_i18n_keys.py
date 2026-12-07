"""F.1 `test_i18n_keys`（P9，gate P8 条件 9）：解析 `ui/i18n.js`（共用 `tests/i18n_util.py`，与 test_ui_raw_keys 不重复）。

1. `ui/**` 用到的每个字面量键（`data-i18n*`、`t('…')`）在 zh、en 里都有；zh 与 en 的键集合相同。
2. 组排 / 导航外壳约 60 个键在 es / ja / ko 里也有（`SHELL_KEYS`）。U8 交翻译之前标 `xfail(strict=True)`：
   U8 补齐后会 XPASS 变红，逼着去掉标记。键名是 P9 按 A.4 / E.7 / E.9 / E.9b / E.13 的状态值拟的清单，
   U 轨道落地时如果起了别的名字，在 U8 里连同本清单一起改。
3. 其余 es / ja / ko 缺的键回退到英文（不是中文），不报错；哪种语言都没有的键原样返回键名、不抛错。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i18n_util import NODE, call_t, literal_keys, load_keys  # noqa: E402

pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")

OTHER = ("es", "ja", "ko")

# 组排 / 导航外壳（m14）：主屏切换、压注窗口的 state / reason、盘口、错误码、币榜中转状态、战报队友状态、
# 组排页各块标题、币 / 贷款 / 下注 / 名人堂按钮、设置页 2.0.2 新开关
SHELL_KEYS = (
    "nav_music", "nav_party",
    # U3（E.13）新增的外壳键（Amendment 7 / gate P9 裁定 3：用 SHELL_KEYS 的名字，或在同一提交里改这个常量）
    "nav_switcher", "nav_handle_to_party", "nav_handle_to_music", "nav_switched", "nav_tab_tip", "nav_party_wip",
    "bets_state_closed", "bets_state_open", "bets_state_locked", "bets_state_settling", "bets_state_settled",
    "bets_state_cancelled",
    "bets_reason_no_relay", "bets_reason_old_relay", "bets_reason_solo", "bets_reason_not_party", "bets_reason_phase",
    "bets_reason_mode", "bets_reason_disabled", "bets_reason_offline",
    "bet_mkt_dmg", "bet_mkt_tank", "bet_mkt_both",
    "err_insufficient", "err_closed", "err_locked", "err_bad_amount", "err_max_stake", "err_old_relay", "err_offline",
    "err_in_debt", "err_loan_limit", "err_no_duel", "err_owned", "err_not_owned", "err_nothing_owed",
    "board_relay_ok", "board_relay_old", "board_relay_offline", "board_relay_none",
    "debrief_state_ok", "debrief_state_waiting", "debrief_state_missing", "debrief_state_no_app", "debrief_state_old",
    "debrief_state_offline",
    "party_tab_title", "party_members_title", "party_bets_title", "party_board_title", "party_friends_title",
    "party_debrief_title", "party_relay_setup",
    "coin_balance", "loan_debt_label", "loan_repay_btn", "loan_borrow_q",
    "bet_place_btn", "bet_win_if_right", "bet_fee_note", "bet_lose_max",
    "fame_shop_title", "fame_equip_btn",
    "set_share_balance", "set_bets_enabled", "set_discord_coins", "set_loan_confirm", "set_debrief_auto",
)


@pytest.fixture(scope="module")
def keys():
    return load_keys()


def test_languages_present(keys):
    assert set(keys) == {"zh", "en", "es", "ja", "ko"}


def test_literal_keys_in_zh_and_en(keys):
    lit = literal_keys()
    assert len(lit) > 300                                          # 正则确实取到了
    assert {"preset_save", "preset_apply", "reset_presets"} <= lit | keys["zh"]
    for lang in ("zh", "en"):
        missing = sorted(lit - keys[lang])
        assert not missing, (lang, missing)


def test_zh_and_en_have_the_same_keys(keys):
    assert sorted(keys["zh"] - keys["en"]) == [] and sorted(keys["en"] - keys["zh"]) == []


def test_shell_list_is_about_60_and_unique():
    assert len(SHELL_KEYS) == len(set(SHELL_KEYS)) and 55 <= len(SHELL_KEYS) <= 70


@pytest.mark.xfail(strict=True, reason="U8：组排 / 导航外壳的 es / ja / ko 翻译")
def test_shell_keys_in_every_language(keys):
    for lang in ("zh", "en") + OTHER:
        missing = sorted(set(SHELL_KEYS) - keys[lang])
        assert not missing, (lang, missing)


def test_other_languages_fall_back_to_english(keys):
    gaps = sorted(k for k in keys["en"] if any(k not in keys[l] for l in OTHER))
    assert gaps, "es / ja / ko 已经没有缺键：本条可以只留下面两个兜底断言"
    pairs = [(l, k) for k in gaps[:10] for l in OTHER if k not in keys[l]]
    got = call_t(pairs)
    want = call_t([("en", k) for _l, k in pairs])
    zh = call_t([("zh", k) for _l, k in pairs])
    assert got == want
    assert any(a != b for a, b in zip(want, zh))                # 确实回退到英文，不是中文
    # 哪种语言都没有的键：原样返回键名，不抛错
    assert call_t([(l, "no_such_key_p9") for l in ("zh", "en") + OTHER]) == ["no_such_key_p9"] * 5
