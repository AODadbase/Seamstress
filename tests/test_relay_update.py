"""2.3.1 自动更新：中转的 /update/latest 和 /update/dl（白名单、缓存、限流、不带凭据）。
在 node 里跑 tests/relay_update_test.mjs；没有 node 时 skip。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
SCRIPT = os.path.join(ROOT, "tests", "relay_update_test.mjs")
NODE = shutil.which("node")

EXPECTED = {"ping_advertises_update_v", "latest_returns_version_and_hashes", "latest_is_cached_ten_minutes",
            "latest_serves_stale_when_github_fails", "latest_unavailable_without_any_data", "asset_without_digest_is_left_out",
            "bad_tag_or_prerelease_is_rejected", "latest_works_without_store", "download_streams_whitelisted_installer",
            "download_rejects_other_files_and_versions", "download_upstream_404_passes_through",
            "download_does_not_forward_caller_headers_or_secrets", "download_rate_limited_per_ip", "download_global_cap",
            "download_refused_without_rate_limit_store", "post_is_not_routed", "repo_and_names_are_hardcoded",
            "github_failure_is_not_retried_for_two_minutes", "gh_token_only_on_api_call",
            "latest_json_is_preferred_over_api", "bad_latest_json_falls_back_to_api", "manifest_with_only_one_platform_is_ok",
            "both_fail_503_has_reason_code", "timeouts_are_reported", "other_status_and_bad_json_codes",
            "reason_survives_isolate_restart_via_store", "stale_used_when_both_fail_and_reason_has_no_secrets"}


@pytest.mark.skipif(not NODE, reason="no node")
def test_worker_update():
    r = subprocess.run([NODE, SCRIPT, JS], capture_output=True, text=True, encoding="utf-8", timeout=120)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        pytest.fail(f"harness crashed: {r.stdout[-2000:]} {r.stderr[-2000:]}")
    assert not res["fail"], "\n\n".join(f"{n}: {e}" for n, e in res["fail"])
    assert set(res["pass"]) == EXPECTED
