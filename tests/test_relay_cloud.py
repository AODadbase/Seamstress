"""云端机器人：中转 Worker 的 Riot ID 绑定（/link/start、/link/callback）、斜杠命令（/绑定 /link /解绑 /unlink，手动绑定展示当前头像、本人确认）、
/cloud/links（CLOUD_SECRET）。在 node 里跑 tests/relay_cloud_test.mjs；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_cloud_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"oauth_start_redirects_with_connections_scope", "oauth_callback_links_the_riot_connection",
            "oauth_callback_without_riot_connection_points_to_slash_command", "cloud_links_requires_the_shared_secret",
            "slash_link_with_riot_id_shows_current_icon_and_confirms", "slash_link_pending_expires_after_ten_minutes",
            "slash_link_errors_and_riot_id_hint", "slash_unlink", "official_app_key_fetched_for_slash_commands",
            "report_buttons_still_work",
            # REVIEW-1：S7 token / 原子 state / 只认 verified / 每服务器上限；S2 限流 / 429；建议 4；S4 云端让路
            "s7_link_token_is_bound_to_the_user", "s7_state_take_is_atomic", "s7_only_verified_riot_connections",
            "s7_guild_link_cap", "s2_link_commands_are_rate_limited", "s2_guild_wide_link_limit", "s2_riot_429_is_respected",
            "verify_key_lookup_is_not_amplified", "s4_cloud_yields_when_the_client_posted_in_the_guild",
            "s4_client_guild_claim_is_checked", "s4_official_link_client_marks_its_guild",
            # REVIEW-2：R1 老客户端也让路；R2 每人最多占服务器额度的 10 次；R3 限流原子
            "r1_old_client_without_guild_id_still_marks_its_guild", "r2_one_user_cannot_use_up_the_guild_link_budget",
            "r3_link_limits_are_atomic_under_concurrency", "connect_command_issues_link_key_for_state",
            "connect_command_needs_send_rights_in_a_text_channel", "connect_command_code_is_claimed_once",
            # 2026-12-22：/连接软件 先回 type 5，waitUntil 里做完 PATCH（Discord 3 秒时限）
            "connect_command_replies_before_slow_discord", "connect_command_rate_limit_is_patched",
            "connect_command_store_error_is_patched",
            # 2027-01-01：/语音 开关 + 每日上限，服务器设置（和 /代称 共用）
            "voice_switch_off_on_and_status", "voice_switch_needs_manage_guild", "voice_cap_range_quota_and_status",
            "voice_quota_is_atomic_under_concurrency", "guild_settings_fields_do_not_overwrite_each_other",
            "voice_switch_is_rate_limited_per_guild", "old_cloud_ignores_settings_field",
            # 2027-01-01：/代称（服务器自定义代称，alias 字段）
            "alias_set_view_try_off", "alias_needs_manage_guild", "alias_term_validation", "alias_five_changes_a_day",
            "alias_does_not_touch_voice_settings", "alias_champion_names_resolve_to_ids", "alias_no_op_does_not_count"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_cloud_links():
    r = subprocess.run([NODE, SCRIPT, JS], capture_output=True, text=True, timeout=120)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED


def test_secrets_stay_out_of_wrangler_toml():
    toml = open(os.path.join(ROOT, "relay", "wrangler.toml"), encoding="utf-8").read()
    assert "RIOT_API_KEY =" not in toml and "CLOUD_SECRET =" not in toml


def test_commands_handled_by_the_relay_match_the_registered_ones():
    from cloudbot import register_commands as RC
    src = open(JS, encoding="utf-8").read()
    for c in RC.commands():
        assert f'"{c["name"]}"' in src, c["name"]
    assert 'optOf(d, "riot_id")' in src and 'optOf(d, "region")' in src
