"""/最近对战（/recent）：中转 Worker 收命令、推任务给云端机器人（WebSocket）、离线 / 超时 / 断线收尾、只认一条连接、
"cloudjobs" 实例不碰 storage。在 node 里跑 tests/relay_recent_test.mjs；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_recent_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"jobs_socket_needs_the_shared_secret", "new_connection_replaces_the_old_one", "offline_bot_answers_right_away",
            "self_lookup_defers_and_pushes_the_job", "default_is_only_you", "member_and_riot_id_targets",
            "bad_options_are_rejected_without_a_job", "done_clears_the_job_and_timeout_rewrites_the_reply",
            "socket_close_fails_pending_jobs", "ping_gets_pong", "too_many_jobs_in_flight", "jobs_instance_never_touches_storage",
            "solo_flex_and_count_reach_the_bot", "ack_extends_the_fallback_up_to_14_minutes",
            "reconnected_bot_can_still_finish_the_job",
            "with_me_sends_the_callers_puuid"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_recent():
    r = subprocess.run([NODE, SCRIPT, JS], capture_output=True, text=True, timeout=120)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED
