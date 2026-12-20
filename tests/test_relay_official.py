"""2.2 flow：中转 Worker 的官方机器人 / 一步连接部分（/ping 的 official / setup_v、/discord/setup、/discord/official/*、
Authorization: Link 的 post / edit / players / voice）。在 node 里跑 tests/relay_official_test.mjs；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_official_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"ping_official_and_setup_v", "setup_lists_guilds_channels_and_sets_endpoint", "setup_endpoint_failure_is_not_fatal_and_errors",
            "official_not_enabled_on_self_hosted", "official_start_redirects_to_discord",
            "official_callback_trusts_only_the_exchanged_guild", "official_callback_failures", "official_channels_by_key",
            "link_post_only_into_its_guild", "link_edit_and_players_check_the_caller", "link_voice_is_501",
            # 2.2 fix（REVIEW-1 B2 / S4 / 建议 2、4）
            "link_message_whitelist", "link_gif_card_post_and_edit", "link_achievements_text_survives_sanitizing", "link_rate_limits", "link_channel_cache_and_block", "bot_post_repoints_interactions_endpoint",
            "official_unlink", "channels_filtered_by_bot_permissions",
            # 2026-12-19：「我所在的语音频道」
            "link_post_to_my_voice_channel", "link_voice_target_not_for_channel_locked_keys", "ping_gives_the_official_app_id",
            # 2026-12-19 方案甲：海克斯大乱斗的语音素材
            "link_post_stores_voice_report_first_write_wins", "cloud_voice_report_requires_the_shared_secret", "voice_report_rejects_malformed",
            "voice_report_v2_numbers_are_checked", "post_stores_both_versions_and_notifies_the_cloud", "cloud_offline_does_not_block_the_post"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_official():
    r = subprocess.run([NODE, SCRIPT, JS], capture_output=True, text=True, timeout=120)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED


def test_wrangler_official_vars_without_secrets():
    toml = open(os.path.join(ROOT, "relay", "wrangler.toml"), encoding="utf-8").read()
    assert "[vars]" in toml and 'OFFICIAL_APP_ID = ""' in toml
    # 机密只用 wrangler secret put，不进仓库
    assert "OFFICIAL_BOT_TOKEN =" not in toml and "OFFICIAL_CLIENT_SECRET =" not in toml


def test_mock_relay_ping_matches_worker_fields():
    """tests/mock_relay.py 的 HTTP 假中转（给 Python 侧测试用）和 Worker 的 /ping 字段一致。"""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from mock_relay import ping_body
    src = open(JS, encoding="utf-8").read()
    for k in ping_body(official=True):
        assert k + ":" in src, k
    assert ping_body(official=True)["official"] is True and ping_body()["official"] is False and ping_body()["setup_v"] == 1
