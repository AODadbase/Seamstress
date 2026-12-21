"""离线称号：中转 Worker 的 /titles/put、/titles/get、/cloud/titles、/cloud/titles/clear（TitleStore）。
在 node 里跑 tests/relay_titles_test.mjs（固定种子 20261221，畸形 / 伪造请求 12,000 条）；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_titles_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"put_then_get_roundtrip", "first_writer_locks_the_pid", "clear_keeps_the_lock_and_hides_the_title",
            "records_expire_after_90_days_without_renewal", "expired_lock_can_be_taken_before_alarm_runs",
            "storage_holds_no_raw_key_or_puuid", "bad_inputs_are_rejected", "put_rate_limits_per_pid_and_per_ip",
            "get_rate_limit_per_ip", "cloud_titles_requires_the_shared_secret", "not_enabled_without_store",
            "admin_clear_frees_a_claimed_pid", "store_is_not_reachable_from_outside", "sweep_keeps_live_records_and_reschedules",
            "clock_two_years_ahead", "concurrent_first_writes_only_one_wins", "l4_two_keys_1000_concurrent_puts_one_winner",
            "fuzz_malformed_and_forged_requests", "s1_wrong_keys_cannot_burn_the_owners_write_budget",
            "g1_each_request_costs_two_do_calls_and_a_blocked_ip_one", "g1_ip_counter_is_never_refunded",
            "ns1_new_record_cap_counts_only_new_records", "ipv6_is_counted_per_64", "put_and_get_ip_budgets_are_separate",
            "g3_admin_clear_with_owner_key_hash_locks_it_to_the_owner"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_titles():
    r = subprocess.run([NODE, SCRIPT, JS, "20261221", "12000"], capture_output=True, text=True, timeout=300)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED
    c = res["stats"]["l4_concurrency"]
    assert c["ok"] + c["claimed"] + c["limited"] == 1000 and c["ok"] == 20
    assert res["stats"]["fuzz"]["n"] == 12000
