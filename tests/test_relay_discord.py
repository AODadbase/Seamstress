"""中转 Worker 的 Discord 部分（2.0.3 WS3）：Ed25519 签名校验、PING / PONG、/discord/post（假 Discord API）、
每局存储 + TTL、按钮交互、图片。在 node 里跑 tests/relay_discord_test.mjs；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_discord_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"verify_valid_and_invalid", "not_enabled_without_binding", "ping_unknown_app_rejected_then_registered",
            "env_public_key_override", "post_flow_stores_and_sends", "post_validation", "post_send_failure_drops_store",
            "buttons_radar_detail_expand_collapse", "expired_and_garbage_ids", "r210_game_images_board_and_ach",
            "r210_rework_select_matrix_extra", "r210_round2_dedup_mtext_players", "r210_round2_edit_late_comments",
            "r210_round3_edit_checks_the_caller", "r210_round3_subdims_reply_and_trends",
            "r210_final_late_player_images", "r210_final_inflate_is_capped", "r212_voice_one_speaker_per_channel_and_match", "r212_voice_claim_only_from_a_bot_that_can_see_the_channel",
            "ach_button_per_viewer", "ping_reports_every_capability"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_discord():
    r = subprocess.run([NODE, SCRIPT, JS], capture_output=True, text=True, timeout=120)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED


def test_wrangler_binds_discord_store():
    toml = open(os.path.join(ROOT, "relay", "wrangler.toml"), encoding="utf-8").read()
    src = open(JS, encoding="utf-8").read()
    assert 'name = "DISCORD"' in toml and 'class_name = "DiscordStore"' in toml and 'new_sqlite_classes = ["DiscordStore"]' in toml
    assert "export class DiscordStore" in src and "/discord/interactions" in src
