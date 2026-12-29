"""F.1 `test_i18n_keys`（P9，gate P8 条件 9）：解析 `ui/i18n.js`（共用 `tests/i18n_util.py`，与 test_ui_raw_keys 不重复）。

1. `ui/**` 用到的每个字面量键（`data-i18n*`、`t('…')`）在 zh、en 里都有；zh 与 en 的键集合相同。
2. 组排 / 导航外壳约 60 个键在 es / ja / ko 里也有（`SHELL_KEYS`）。U8 已补齐翻译并去掉 xfail；
   键名是 P9 按 A.4 / E.7 / E.9 / E.9b / E.13 的状态值拟的清单，以后改名连同本清单一起改。
3. 其余 es / ja / ko 缺的键回退到英文（不是中文），不报错；哪种语言都没有的键原样返回键名、不抛错。
4. M4（gate U8 PM 裁定 1）：es / ja / ko 不留英文原文——与 en 完全相同的值只允许 SAME_OK 里的专有名词、缩写和纯格式串；
   每个翻译的 `{占位符}` 集合与 en 相同。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i18n_util import NODE, call_t, literal_keys, load_keys, load_values  # noqa: E402

pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")

OTHER = ("es", "ja", "ko")

# 组排 / 导航外壳（m14）：主屏切换、压注窗口的 state / reason、盘口、错误码、币榜中转状态、战报队友状态、
# 组排页各块标题、币 / 贷款 / 下注 / 名人堂按钮、设置页 2.0.2 新开关
SHELL_KEYS = (
    "nav_music", "nav_party",
    # U3（E.13）新增的外壳键（Amendment 7 / gate P9 裁定 3：用 SHELL_KEYS 的名字，或在同一提交里改这个常量）
    "nav_handle_to_party", "nav_handle_to_music", "nav_switched", "nav_party_wip",
    # N1（2.0.3）：切换器删除（nav_switcher / nav_tab_tip 一并删除）；一次性提示布片
    "nav_hint", "nav_hint_ok",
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
    "party_tab_title", "party_members_title", "party_bets_title",
    "party_debrief_title", "party_relay_setup",
    "coin_balance", "loan_debt_label", "loan_repay_btn", "loan_borrow_q",
    "bet_place_btn", "bet_win_if_right", "bet_fee_note", "bet_lose_max",
    "fame_shop_title",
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


def test_shell_keys_in_every_language(keys):
    for lang in ("zh", "en") + OTHER:
        missing = sorted(set(SHELL_KEYS) - keys[lang])
        assert not missing, (lang, missing)


def test_other_languages_fall_back_to_english(keys):
    # U8 之后 es / ja / ko 已无缺键：临时往 zh / en 注入一个键，验证回退的是英文而不是中文
    prelude = "I18N.zh.__fb_u8 = '中文'; I18N.en.__fb_u8 = 'English';"
    assert call_t([(l, "__fb_u8") for l in OTHER], prelude) == ["English"] * len(OTHER)
    # 哪种语言都没有的键：原样返回键名，不抛错
    assert call_t([(l, "no_such_key_p9") for l in ("zh", "en") + OTHER]) == ["no_such_key_p9"] * 5


def test_other_languages_have_no_gaps(keys):
    for lang in OTHER:
        assert not sorted(keys["en"] - keys[lang]), lang


# M4：es / ja / ko 里允许与 en 一字不差的值（专有名词、游戏通用缩写、纯格式串；es 另有同形词）
SAME_OK = {
    "*": {"db_ev_killed_by", "db_ev_multi", "rc_ev_tip", "pt_ph", "rc_more", "sw_champ_count", "sw_times",
          "db_kda", "rc_c_kda", "six_kda", "rc_kda_ratio", "rc_c_cs", "rc_mvp", "six_cc", "nobg_vip",
          "pt_lv", "pt_mode_aram", "pt_mode_urf", "ms_unit",                # 游戏 / 通用缩写（KDA、CS、MVP、CC、VIP、Lv、ARAM、URF、ms）
          "party_relay_ph", "as_bgm", "dcx_cmd_text",                                            # 示例 URL
          "cx_season_n", "hd_ms"},                                                               # 纯格式串（海克斯图鉴赛季下拉「{s}」；称号详情小扣子「{a}：{h} / {n}」）
    "es": {"local", "pt_mode_arena", "rc_cs_min", "rc_m3", "sec_general", "sec_unit", "sw_dur_h", "sw_dur_m", "tarot_badge",
           "ov_close_30", "ov_close_120",                                          # 赛后小窗秒数："30 s" / "2 min"
           "st_list_sep"},                                                          # 配乐屏「跳过」名单的分隔符，西语也是 ", "
    "ja": {"rc_pos_s_top", "rc_pos_s_jg", "rc_pos_s_mid", "rc_pos_s_bot", "rc_pos_s_sup"},   # 日服通用 TOP / JG / MID / BOT / SUP
    "ko": set(),
}


@pytest.fixture(scope="module")
def values():
    return load_values()


def test_other_languages_have_no_english_copies(values):
    en = values["en"]
    for lang in OTHER:
        same = sorted(k for k, v in en.items() if isinstance(v, str) and values[lang].get(k) == v)
        extra = sorted(set(same) - SAME_OK["*"] - SAME_OK[lang])
        assert not extra, (lang, len(extra), extra[:20])


def test_same_ok_is_not_stale(values):
    """白名单里的键都存在；已经译成别的文字的键要从白名单里删掉，白名单只增不烂。"""
    en = values["en"]
    for lang in OTHER:
        for k in SAME_OK["*"] | SAME_OK[lang]:
            assert k in en, k
        stale = sorted(k for k in SAME_OK[lang] if values[lang].get(k) != en[k])
        assert not stale, (lang, stale)
    assert any(all(values[lang].get(k) == en[k] for lang in OTHER) for k in SAME_OK["*"])


def test_placeholders_match_english(values):
    import re
    ph = re.compile(r"\{\w+\}")
    en = values["en"]
    for lang in ("zh",) + OTHER:
        bad = [k for k, v in en.items() if isinstance(v, str) and isinstance(values[lang].get(k), str)
               and set(ph.findall(v)) != set(ph.findall(values[lang][k]))]
        assert not bad, (lang, bad[:20])


# 文案修正（PM 12-29）：中文界面不留英文「Still here」；en / es 数到 1 说单数（t() 在 vars.n === 1 时取 key + '_1'）
def _t_vars(cases):
    import json
    import subprocess
    from i18n_util import I18N_JS
    js = (r"const fs = require('fs'), vm = require('vm'); const ctx = {document: {documentElement: {}, querySelectorAll: () => []}}; vm.createContext(ctx);"
          r"vm.runInContext(fs.readFileSync(process.argv[1], 'utf8') + '\n;globalThis.__out = ' + process.argv[2] +"
          r"'.map(([l, k, v]) => { LANG = l; return k === \"@scene\" ? sceneName(v) : t(k, v); });', ctx); process.stdout.write(JSON.stringify(ctx.__out));")
    out = subprocess.run([NODE, "-e", js, I18N_JS, json.dumps(cases)], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


def test_last_alive_is_translated_outside_english():
    got = _t_vars([[l, "@scene", "last_alive"] for l in ("zh", "en", "es", "ja", "ko")])
    assert got[1] == "Still here"
    assert all(g and g != "Still here" and "Still" not in g for g in got[:1] + got[2:]), got
    from seamstress import config as C
    assert C.MOMENTS["last_alive"]["name"] == got[0]                  # 后端的中文名（中文界面的歌单建议名「<场景名>歌单」）和界面同一个


PLURAL_KEYS = ("songs_n", "synced_ok", "confirm_remove_n", "sync_n", "preset_applied_skip", "plx_saved", "plx_saved_only", "plx_cleared", "q_count")


def test_one_song_is_singular_in_en_es_and_unchanged_elsewhere():
    v = {"x": "Mix", "s": "Lobby", "a": 0}
    cases = [[l, k, dict(v, n=n, b=n)] for l in ("zh", "en", "es", "ja", "ko") for k in PLURAL_KEYS for n in (1, 2)]
    got = dict(zip([(l, k, a["n"]) for l, k, a in cases], _t_vars(cases)))
    for k in PLURAL_KEYS:
        one, two = got[("en", k, 1)], got[("en", k, 2)]
        assert "songs" not in one and ("song" in one), (k, one)
        assert "songs" in two, (k, two)
        assert "canciones" not in got[("es", k, 1)] and "canción" in got[("es", k, 1)], (k, got[("es", k, 1)])
        for l in ("zh", "ja", "ko"):                                   # 没有单复数：1 和 2 只差那个数字
            assert got[(l, k, 1)].replace("1", "#") == got[(l, k, 2)].replace("2", "#"), (l, k)
    assert got[("en", "songs_n", 1)] == "1 song" and got[("en", "songs_n", 2)] == "2 songs"
    assert got[("es", "songs_n", 1)] == "1 canción" and got[("zh", "songs_n", 1)] == "1 首"
