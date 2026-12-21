"""离线称号 · 软件端（offline-titles/PLAN.md v2，PR 2）：title_cloud.TitleCloud 的写入 / 退避 / 被占用 / 预取 / 兜底缓存，
以及 PartySync.settle_game 把没开软件的队友称号合进 rep.fame（结算路径 0 次联网）。"""
import json
import logging
import os
import stat
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import title_cloud as TC  # noqa: E402

BASE = "https://relay.test"
ME = "a" * 16
BOB = "b" * 16
CAT = "c" * 16


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Http:
    """假中转：按路径给回应；记下每次调用（url, body）。"""

    def __init__(self, put=None, get=None):
        self.calls = []
        self.put = put or (lambda body: (200, {"ok": True}))
        self.get = get or (lambda body: (200, {"titles": {}}))

    def __call__(self, url, body, timeout):
        self.calls.append((url, json.loads(json.dumps(body))))
        assert timeout <= 10
        if url.endswith("/titles/put"):
            r = self.put(body)
        elif url.endswith("/titles/get"):
            r = self.get(body)
        else:
            raise AssertionError(url)
        if isinstance(r, Exception):
            raise r
        return r

    def puts(self):
        return [b for u, b in self.calls if u.endswith("/titles/put")]

    def gets(self):
        return [b for u, b in self.calls if u.endswith("/titles/get")]


class Coins:
    def __init__(self, equipped=""):
        self.equipped = equipped

    def fame_state(self):
        return {"equipped": self.equipped}


def mk(tmp_path, equipped="hf_pin", http=None, clock=None, base=BASE, **gen):
    cfg = types.SimpleNamespace(general=dict(gen))
    http = http or Http()
    clock = clock or Clock()
    tc = TC.TitleCloud(cfg, Coins(equipped), str(tmp_path), http=http, clock=clock, base=base, wall=clock)
    return tc, http, clock


# ================================================================ 开关
@pytest.mark.parametrize("g, want", [
    ({}, True), (None, True), ({"relay_mode": "official"}, True), ({"relay_mode": "custom"}, False),
    ({"relay_mode": "custom", "fame_cloud": True}, True), ({"fame_cloud": False}, False),
    ({"relay_mode": "official", "fame_cloud": None}, True),
])
def test_enabled_defaults(g, want):
    assert TC.enabled(g) is want


# ================================================================ 写
def test_first_put_and_key_file(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.step()
    assert http.calls == []                       # 还不知道我是谁：不发
    tc.set_me(ME)
    tc.step()
    (b,) = http.puts()
    assert b["pid"] == ME and b["title"] == "hf_pin" and TC.KEY_RE.match(b["key"])
    p = tmp_path / TC.KEY_FILE
    assert p.read_text().strip() == b["key"]
    if os.name == "posix":
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert tc.view() == {"enabled": True, "status": "ok", "code": ""}


def test_no_repeat_then_daily_renew_and_change(tmp_path):
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    for _ in range(20):
        clk.t += 600
        tc.step()
    assert len(http.puts()) == 1                  # 一天内不重复写
    clk.t += TC.RENEW_SECS
    tc.step()
    assert len(http.puts()) == 2                  # 一天续期一次
    clk.t += 1
    tc.coins.equipped = "hf_hem"
    tc.step()
    assert len(http.puts()) == 2                  # 离上次写不到 1 分钟：先攒着
    clk.t += TC.POKE_MIN_SECS
    tc.step()
    assert http.puts()[-1]["title"] == "hf_hem"   # 到点写最新的
    clk.t += TC.POKE_MIN_SECS
    tc.coins.equipped = ""
    tc.step()
    assert http.puts()[-1]["title"] == ""         # 卸下也写
    assert len({b["key"] for b in http.puts()}) == 1


def test_bad_equipped_value_is_sent_as_empty(tmp_path):
    tc, http, _ = mk(tmp_path, equipped="<script>")
    tc.set_me(ME)
    tc.step()
    assert http.puts()[0]["title"] == ""


def test_backoff_on_network_error_and_change_bypasses(tmp_path):
    state = {"fail": True}
    http = Http(put=lambda b: ConnectionError("x") if state["fail"] else (200, {"ok": True}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    gaps, last = [], clk.t
    tc.step()
    n = 1
    for _ in range(4000):                          # 每 5 秒一轮，看实际重试间隔
        clk.t += 5
        tc.step()
        if len(http.puts()) > n:
            n = len(http.puts())
            gaps.append(round(clk.t - last))
            last = clk.t
        if clk.t - 1_800_000_000 > 6 * 3600:
            break
    assert gaps[:4] == [5, 10, 20, 40]
    assert max(gaps) <= TC.BACKOFF_MAX + 5 and gaps[-1] >= TC.BACKOFF_MAX
    assert tc.view()["status"] == "pending"
    before = len(http.puts())
    tc.coins.equipped = "hf_hem"                  # 想写的值变了 → 不等退避
    tc.step()
    assert len(http.puts()) == before + 1
    state["fail"] = False
    clk.t += TC.POKE_MIN_SECS
    tc.poke()
    tc.step()
    assert tc.view()["status"] == "ok"


def test_claimed_shows_code_retries_after_6h_and_poke(tmp_path):
    http = Http(put=lambda b: (403, {"error": "pid_claimed"}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    v = tc.view()
    key = (tmp_path / TC.KEY_FILE).read_text().strip()
    assert v["status"] == "claimed" and v["code"] == f"{ME}.{TC.kh_of(key)}"
    assert key not in v["code"]
    for _ in range(70):
        clk.t += 300
        tc.step()
    assert len(http.puts()) == 1                  # 6 小时内不再试
    tc.coins.equipped = "hf_hem"                  # 被占用时换装：照样等（不白白烧限流）
    tc.step()
    assert len(http.puts()) == 1
    clk.t += TC.CLAIMED_RETRY_SECS
    tc.step()
    assert len(http.puts()) == 2
    clk.t += 300
    tc.poke()
    tc.step()
    assert len(http.puts()) == 2                  # 被占用时 poke 最快 10 分钟一次
    clk.t += TC.POKE_CLAIMED_SECS
    tc.step()
    assert len(http.puts()) == 3                  # 那次 poke 到点了：再试
    clk.t += 2 * TC.POKE_CLAIMED_SECS
    tc.step()
    assert len(http.puts()) == 3                  # 没 poke 就照常等 6 小时
    tc.poke()
    tc.step()
    assert len(http.puts()) == 4                  # 打开设置页 / 换装 = 再试


@pytest.mark.parametrize("ra, wait", [(30, 30), (True, 5), (-1, 5), (10 ** 9, 5), ("30", 5), (None, 5)])
def test_429_retry_after(tmp_path, ra, wait):
    http = Http(put=lambda b: (429, {"error": "rate_limited", "retry_after": ra}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    clk.t += wait - 1
    tc.step()
    assert len(http.puts()) == 1
    clk.t += 1
    tc.step()
    assert len(http.puts()) == 2
    assert tc.view()["status"] == "pending"


@pytest.mark.parametrize("resp", [(200, None), (200, []), (200, {"ok": False}), (200, "ok"), (500, None),
                                  (502, {"error": "x"}), (403, {"error": "forbidden"}), (403, None)])
def test_garbage_replies_retry_with_backoff(tmp_path, resp):
    http = Http(put=lambda b: resp)
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    assert tc.view()["status"] == "pending"
    clk.t += TC.BACKOFF_MIN
    tc.step()
    assert len(http.puts()) == 2


@pytest.mark.parametrize("code, wait", [(400, TC.RENEW_SECS), (404, TC.BACKOFF_MAX), (501, TC.BACKOFF_MAX)])
def test_400_404_501_wait_long(tmp_path, code, wait):
    http = Http(put=lambda b: (code, {"error": "x"}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    clk.t += wait - 1
    tc.step()
    assert len(http.puts()) == 1
    clk.t += 1
    tc.step()
    assert len(http.puts()) == 2


def test_clock_jumps_two_years_renews_once(tmp_path):
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    clk.t += 2 * 365 * 86400
    for _ in range(50):
        tc.step()
    assert len(http.puts()) == 2
    clk.t -= 3 * 365 * 86400                       # 往回拨：不会卡住，也不会连发
    for _ in range(50):
        tc.step()
    assert len(http.puts()) <= 3


# ================================================================ 钥匙文件
def test_key_reused_across_runs_and_regenerated_when_deleted_or_corrupt(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    k1 = http.puts()[0]["key"]
    tc2, http2, _ = mk(tmp_path)
    tc2.set_me(ME)
    tc2.step()
    assert http2.puts()[0]["key"] == k1           # 下次开软件：同一把钥匙
    (tmp_path / TC.KEY_FILE).unlink()
    tc3, http3, _ = mk(tmp_path)
    tc3.set_me(ME)
    tc3.step()
    k3 = http3.puts()[0]["key"]
    assert k3 != k1 and TC.KEY_RE.match(k3)
    (tmp_path / TC.KEY_FILE).write_text("not-a-key\n")
    tc4, http4, _ = mk(tmp_path)
    tc4.set_me(ME)
    tc4.step()
    k4 = http4.puts()[0]["key"]
    assert k4 not in (k1, k3) and (tmp_path / TC.KEY_FILE).read_text().strip() == k4
    assert (tmp_path / (TC.KEY_FILE + ".corrupt")).read_text().strip() == "not-a-key"   # 坏文件留个备份


def test_key_unreadable_means_no_upload(tmp_path):
    (tmp_path / TC.KEY_FILE).mkdir()              # 读的时候 IsADirectoryError（OSError）
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    assert http.calls == [] and tc.view()["status"] == "error"
    clk.t += 10 * 86400
    tc.step()
    assert http.puts() == []


def test_key_unwritable_means_no_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(TC, "_write_private", lambda p, t: False)
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    assert http.puts() == [] and tc.view()["status"] == "error"


def test_key_never_logged(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    seq = iter([ConnectionError("boom"), (403, {"error": "pid_claimed"}), (500, None), (429, {}), (200, {"ok": True})])
    http = Http(put=lambda b: next(seq))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    for _ in range(5):
        tc.poke()
        tc.step()
        clk.t += TC.CLAIMED_RETRY_SECS
    key = (tmp_path / TC.KEY_FILE).read_text().strip()
    assert len(http.puts()) == 5
    assert key not in caplog.text and key[:16] not in caplog.text


def test_429_not_bypassed_by_equip_change(tmp_path):
    http = Http(put=lambda b: (429, {"error": "rate_limited", "retry_after": 3000}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    for t in ("hf_hem", "hf_tape", "hf_button", "hf_pin", "hf_hem"):
        clk.t += 300
        tc.coins.equipped = t
        tc.step()
    assert len(http.puts()) == 1
    clk.t += 3000
    tc.step()
    assert [b["title"] for b in http.puts()] == ["hf_pin", "hf_hem"]      # 等完只写最新的


def test_account_switch_puts_new_pid_and_code_follows(tmp_path):
    seq = {"n": 0}

    def put(b):
        return (403, {"error": "pid_claimed"}) if b["pid"] == BOB else (200, {"ok": True})
    http = Http(put=put)
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    tc.set_me(BOB)                                 # 同一次运行里换了 Riot 账号
    tc.step()
    assert [b["pid"] for b in http.puts()] == [ME, BOB]
    v = tc.view()
    assert v["status"] == "claimed" and v["code"].startswith(BOB + ".")
    tc.set_me(ME)
    clk.t += 1
    tc.step()
    assert tc.view()["code"] == ""


def test_off_then_account_switch_sends_nothing(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    tc.cfg.general["fame_cloud"] = False
    tc.step()                                      # 清 ME 一次
    tc.set_me(BOB)
    for _ in range(3):
        tc.step()
    assert [(b["pid"], b["title"]) for b in http.puts()] == [(ME, "hf_pin"), (ME, "")]


def test_off_clear_is_once_across_restarts(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    for i in range(4):                             # 关着连开 4 次软件：只有第一次清
        t2, h2, _ = mk(tmp_path, fame_cloud=False)
        t2.set_me(ME)
        t2.step()
        assert len(h2.puts()) == (1 if i == 0 else 0)
    assert json.loads((tmp_path / TC.UP_FILE).read_text()) == []


def test_toggle_off_on_off_request_count(tmp_path):
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    for on in (True, False, True, False, False, True, True):
        tc.cfg.general["fame_cloud"] = on
        clk.t += TC.POKE_MIN_SECS
        tc.step()
        tc.step()
    assert [b["title"] for b in http.puts()] == ["hf_pin", "", "hf_pin", "", "hf_pin"]


@pytest.mark.parametrize("gen", [{"fame_cloud": False}, {"relay_mode": "custom"}, {"party_relay": "https://mine.example"}])
def test_off_or_custom_relay_makes_no_get(tmp_path, gen):
    tc, http, clk = mk(tmp_path, **gen)
    tc.set_me(ME)
    tc.want([BOB, CAT])
    for _ in range(5):
        clk.t += 3600
        tc.step()
    assert http.gets() == [] and http.puts() == []


def test_seen_future_timestamp_not_used(tmp_path):
    tc, _, clk = mk(tmp_path)
    clk.t += 86400
    tc.seen([{"pid": BOB, "hof": "hf_pin"}])
    clk.t -= 2 * 86400                             # 时钟往回拨两天
    assert tc.lookup([BOB]) == {}
    tc.seen([{"pid": BOB, "hof": "hf_pin"}])       # 再见到 → 按现在重记
    assert tc.lookup([BOB]) == {BOB: "hf_pin"}


def test_key_file_created_private(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("posix only")
    seen = []
    real = os.open

    def spy(path, flags, mode=0o777, *a, **k):
        if str(path).endswith(TC.KEY_FILE + ".tmp"):
            seen.append(mode)
        return real(path, flags, mode, *a, **k)
    monkeypatch.setattr(TC.os, "open", spy)
    old = os.umask(0)
    try:
        tc, http, _ = mk(tmp_path)
        tc.set_me(ME)
        tc.step()
    finally:
        os.umask(old)
    assert seen == [0o600] and stat.S_IMODE((tmp_path / TC.KEY_FILE).stat().st_mode) == 0o600


def test_ok_must_be_true(tmp_path):
    http = Http(put=lambda b: (200, {"ok": "false"}))
    tc, _, _ = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    assert tc.view()["status"] == "pending"


def test_stop_without_start_and_stop_during_blocked_call(tmp_path):
    import threading
    import time
    tc, _, _ = mk(tmp_path)
    tc.stop()                                      # 从没 start：不抛
    gate = threading.Event()
    http = Http(put=lambda b: (gate.wait(5), (200, {"ok": True}))[1])
    tc2, _, _ = mk(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, http=http)
    tc2.set_me(ME)
    tc2.start()
    end = time.time() + 3
    while not http.calls and time.time() < end:
        time.sleep(0.02)
    tc2.stop()
    gate.set()
    tc2.join(3)
    assert not tc2.is_alive()


def test_poke_cannot_bypass_429(tmp_path):
    http = Http(put=lambda b: (429, {"error": "rate_limited", "retry_after": 3600}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.step()
    for _ in range(30):                            # 一直点开设置页 / 换装
        clk.t += 100
        tc.coins.equipped = "hf_hem" if tc.coins.equipped == "hf_pin" else "hf_pin"
        tc.poke()
        tc.step()
    assert len(http.puts()) == 1
    clk.t += 600
    tc.step()
    assert len(http.puts()) == 2


def test_late_reply_for_old_account_is_dropped(tmp_path):
    box = {}

    def put(b):
        if b["pid"] == ME:
            box["tc"].set_me(BOB)                  # 等回应期间换了账号
            return (403, {"error": "pid_claimed"})
        return (200, {"ok": True})
    tc, http, _ = mk(tmp_path, http=Http(put=put))
    box["tc"] = tc
    tc.set_me(ME)
    tc.step()
    assert tc.view()["status"] != "claimed" and tc.next_put == 0.0
    tc.step()
    assert [b["pid"] for b in tc.http.puts()] == [ME, BOB] and tc.view()["status"] == "ok"


def test_off_clears_every_uploaded_account(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    tc.set_me(BOB)
    tc.step()
    tc.cfg.general["fame_cloud"] = False
    for _ in range(4):
        tc.step()
    assert sorted((b["pid"], b["title"]) for b in http.puts()[2:]) == [(ME, ""), (BOB, "")]
    assert tc.up == set() and json.loads((tmp_path / TC.UP_FILE).read_text()) == []


def test_timeout_after_send_still_cleared_when_off(tmp_path):
    tc, _, _ = mk(tmp_path, http=Http(put=lambda b: TimeoutError()))
    tc.set_me(ME)
    tc.step()                                      # 发出去了、没收到回应（中转可能已经记下）
    tc2, http2, _ = mk(tmp_path, fame_cloud=False)
    tc2.set_me(ME)
    tc2.step()
    assert [(b["pid"], b["title"]) for b in http2.puts()] == [(ME, "")]


def test_up_file_write_failure_retried(tmp_path, monkeypatch):
    real = TC.atomic.write_text
    fail = {"on": True}
    monkeypatch.setattr(TC.atomic, "write_text", lambda p, t: False if fail["on"] and p.endswith(TC.UP_FILE) else real(p, t))
    tc, _, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    assert not (tmp_path / TC.UP_FILE).exists() and tc._up_dirty
    fail["on"] = False
    tc.step()
    assert json.loads((tmp_path / TC.UP_FILE).read_text()) == [ME]


# ================================================================ 开关关掉
def test_off_never_uploaded_sends_nothing(tmp_path):
    tc, http, clk = mk(tmp_path, fame_cloud=False)
    tc.set_me(ME)
    for _ in range(5):
        tc.step()
        clk.t += 86400
    assert http.calls == [] and not (tmp_path / TC.KEY_FILE).exists()
    assert tc.view() == {"enabled": False, "status": "off", "code": ""}


def test_custom_relay_default_off(tmp_path):
    tc, http, _ = mk(tmp_path, relay_mode="custom")
    tc.set_me(ME)
    tc.step()
    assert http.calls == [] and tc.view()["enabled"] is False


def test_turning_off_clears_once(tmp_path):
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    tc.cfg.general["fame_cloud"] = False
    tc.poke()
    tc.step()
    assert http.puts()[-1]["title"] == "" and tc.view()["status"] == "off"
    n = len(http.puts())
    for _ in range(5):
        clk.t += 86400
        tc.step()
    assert len(http.puts()) == n                  # 清完不再发、也不续期
    tc.cfg.general["fame_cloud"] = True
    tc.poke()
    tc.step()
    assert http.puts()[-1]["title"] == "hf_pin" and tc.view()["status"] == "ok"


def test_off_with_old_key_clears_on_next_run(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()                                     # 上次运行上传过
    tc2, http2, clk = mk(tmp_path, fame_cloud=False)
    tc2.set_me(ME)
    tc2.step()
    assert [b["title"] for b in http2.puts()] == [""]
    for _ in range(3):
        clk.t += 86400
        tc2.step()
    assert len(http2.puts()) == 1


def test_off_clear_retries_when_relay_unreachable(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    state = {"fail": True}
    http2 = Http(put=lambda b: ConnectionError() if state["fail"] else (200, {"ok": True}))
    tc2, _, clk = mk(tmp_path, http=http2, fame_cloud=False)
    tc2.set_me(ME)
    tc2.step()
    state["fail"] = False
    clk.t += TC.BACKOFF_MIN
    tc2.step()
    assert [b["title"] for b in http2.puts()] == ["", ""]
    clk.t += 86400
    tc2.step()
    assert len(http2.puts()) == 2


def test_no_official_relay_does_nothing(tmp_path):
    tc, http, _ = mk(tmp_path, base="")
    tc.set_me(ME)
    tc.want([BOB])
    tc.step()
    assert http.calls == [] and tc.view()["status"] == "no_relay"


# ================================================================ 读（预取）+ 兜底
def test_want_filters_and_get_batches(tmp_path):
    many = [f"{i:016x}" for i in range(20)]
    http = Http(get=lambda b: (200, {"titles": {p: "hf_pin" for p in b["pids"]}}))
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.want([ME, BOB, BOB, "", None, "XYZ", "puuid-raw-value"] + many)
    tc.step()
    (g,) = http.gets()
    assert g["pids"][0] == BOB and ME not in g["pids"] and len(g["pids"]) == TC.GET_MAX
    assert all(TC.PID_RE.match(p) for p in g["pids"])
    assert tc.lookup([BOB]) == {BOB: "hf_pin"}
    for _ in range(60):                            # 一直在大厅 / 对局中：缓存快过期前不重复查
        clk.t += 300
        tc.step()
    assert len(http.gets()) == 1
    clk.t += TC.CLOUD_KEEP_SECS - TC.FETCH_FRESH_SECS - 60 * 300
    tc.step()
    assert len(http.gets()) == 2


def test_rejoining_lobby_rechecks_after_10_minutes(tmp_path):
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    tc.want([BOB])
    tc.step()
    tc.want([])                                    # 散队
    clk.t += 60
    tc.want([BOB])                                 # 1 分钟后又组上：不查
    tc.step()
    assert len(http.gets()) == 1
    tc.want([])
    clk.t += TC.FETCH_FRESH_SECS
    tc.want([BOB, CAT])                            # 10 分钟后：Bob 重查一次、Cat 新查
    tc.step()
    assert len(http.gets()) == 2 and http.gets()[-1]["pids"] == [BOB, CAT]
    tc.want([])
    for _ in range(50):
        clk.t += 600
        tc.step()
    assert len(http.gets()) == 2                   # 散队后不再查


def test_get_reply_validation(tmp_path):
    http = Http(get=lambda b: (200, {"titles": {BOB: "hf_pin", CAT: "<b>x</b>", "d" * 16: 7, "e" * 16: "hf_zz"}}))
    tc, _, _ = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.want([BOB, CAT, "d" * 16])
    tc.step()
    assert tc.lookup([BOB, CAT, "d" * 16, "e" * 16]) == {BOB: "hf_pin"}   # 没问的 e 不收


@pytest.mark.parametrize("resp, wait", [(ConnectionError(), 30), ((429, {}), 60), ((200, None), 60),
                                        ((200, {"titles": []}), 60), ((500, None), 30)])
def test_get_failures_back_off(tmp_path, resp, wait):
    http = Http(get=lambda b: resp)
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.want([BOB])
    tc.step()
    clk.t += wait - 1
    tc.step()
    assert len(http.gets()) == 1
    clk.t += 1
    tc.step()
    assert len(http.gets()) == 2
    assert tc.lookup([BOB]) == {}


def test_seen_fallback_cloud_empty_is_authoritative_and_expiry(tmp_path):
    http = Http(get=lambda b: (200, {"titles": {}}))   # 中转说 Bob 没装备
    tc, _, clk = mk(tmp_path, http=http)
    tc.set_me(ME)
    tc.seen([{"pid": BOB, "hof": "hf_pin"}, {"pid": CAT, "hof": "hf_hem"}, {"pid": ME, "hof": "hf_tape"}])
    assert tc.lookup([BOB, CAT, ME]) == {BOB: "hf_pin", CAT: "hf_hem"}   # 自己不进兜底
    tc.want([BOB])
    tc.step()
    assert tc.lookup([BOB, CAT]) == {CAT: "hf_hem"}       # 中转查过（6 小时内）= 以中转为准
    clk.t += TC.CLOUD_KEEP_SECS
    assert tc.lookup([BOB]) == {BOB: "hf_pin"}            # 过期 → 回到兜底
    clk.t += TC.SEEN_KEEP_SECS
    assert tc.lookup([BOB, CAT]) == {}                    # 7 天前见过的不用


def test_seen_persists_and_bad_file(tmp_path):
    tc, _, _ = mk(tmp_path)
    tc.seen([{"pid": BOB, "hof": "hf_pin"}, {"pid": "bad", "hof": "hf_pin"}, {"pid": CAT, "hof": "<x>"}, None, {}])
    tc.step()
    d = json.loads((tmp_path / TC.SEEN_FILE).read_text())
    assert set(d) == {BOB}
    tc2, _, _ = mk(tmp_path)
    assert tc2.lookup([BOB]) == {BOB: "hf_pin"}
    (tmp_path / TC.SEEN_FILE).write_text("{not json")
    assert mk(tmp_path)[0].lookup([BOB]) == {}
    (tmp_path / TC.SEEN_FILE).write_text(json.dumps({BOB: ["hf_pin", True], CAT: ["hf_pin"], "x": ["hf_pin", 1],
                                                     "d" * 16: ["<x>", 1], "e" * 16: ["hf_pin", 1e18],
                                                     "f" * 16: ["hf_pin", 1_800_000_000 - 5]}))
    assert mk(tmp_path)[0].seen_d == {"f" * 16: ["hf_pin", 1_800_000_000 - 5]}    # 未来时间戳（时钟跑偏）丢掉
    (tmp_path / TC.SEEN_FILE).write_text("[1,2]")
    assert mk(tmp_path)[0].seen_d == {}


def test_seen_capped(tmp_path):
    tc, _, clk = mk(tmp_path)
    for i in range(TC.SEEN_MAX + 50):
        clk.t += 1
        tc.seen([{"pid": f"{i:016x}", "hof": "hf_pin"}])
    assert len(tc.seen_d) == TC.SEEN_MAX
    assert f"{0:016x}" not in tc.seen_d and f"{TC.SEEN_MAX + 49:016x}" in tc.seen_d


def test_seen_file_holds_no_key_or_puuid(tmp_path):
    tc, _, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.seen([{"pid": BOB, "hof": "hf_pin"}])
    tc.step()
    key = (tmp_path / TC.KEY_FILE).read_text().strip()
    raw = (tmp_path / TC.SEEN_FILE).read_text()
    assert key not in raw and "puuid" not in raw


def test_lookup_never_touches_network(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.want([BOB])
    for _ in range(100):
        tc.lookup([BOB, CAT])
    assert http.calls == []


def test_thread_starts_and_stops(tmp_path):
    tc, http, _ = mk(tmp_path)
    tc.set_me(ME)
    tc.start()
    tc.wake.set()
    import time
    end = time.time() + 3
    while not http.puts() and time.time() < end:
        time.sleep(0.02)
    tc.stop()
    tc.join(3)
    assert not tc.is_alive() and len(http.puts()) == 1


def test_step_exception_does_not_kill_thread(tmp_path):
    class Boom(Coins):
        def fame_state(self):
            raise RuntimeError("x")
    tc, http, _ = mk(tmp_path)
    tc.coins = Boom()
    tc.set_me(ME)
    tc.step()                                     # 拿不到装备 = 写空称号，不抛
    assert http.puts()[0]["title"] == ""


# ================================================================ 合进战报（PartySync.settle_game）
pytest.importorskip("websockets")
pytest.importorskip("websocket")

from test_party import Cli, PID, PU, make_rep  # noqa: E402


def party_cli(tmp_path, titles: dict, members=("Ann", "Bob", "Cat")):
    w = {"members": list(members)}
    a = Cli("http://x", "Ann", tmp_path, w, start=False, fame_cloud=True)
    http = Http(get=lambda b: (200, {"titles": {p: titles[p] for p in b["pids"] if p in titles}}))
    a.p.titles = TC.TitleCloud(a.cfg, a.coins, str(a.dir), http=http, base=BASE)
    a.p._set_puuid(PU["Ann"])
    a.p._set_lobby([{"puuid": PU[n], "gameName": n} for n in members])
    return a, http


def test_settle_shows_offline_mates_title_without_network(tmp_path):
    a, http = party_cli(tmp_path, {PID["Bob"]: "hf_pin"})
    assert a.p.titles.wanted == [PID["Bob"], PID["Cat"]]   # 大厅阶段交给预取
    a.p.titles.step()
    assert len(http.gets()) == 1
    bal, holds = a.coins.balance, json.dumps(a.coins.fame_state().get("holds"))
    n = len(http.calls)
    rep = make_rep("Ann", 5151)
    a.p.settle_game(rep)
    assert len(http.calls) == n                             # 结算路径 0 次联网
    assert rep.fame.get(PID["Bob"]) == "hf_pin" and PID["Cat"] not in rep.fame
    assert a.coins.balance == bal and json.dumps(a.coins.fame_state().get("holds")) == holds
    assert not rep.duels


def test_settle_two_offline_same_title_only_holder(tmp_path):
    a, _ = party_cli(tmp_path, {PID["Bob"]: "hf_pin", PID["Cat"]: "hf_pin"})
    a.p.titles.step()
    rep = make_rep("Ann", 5152)
    a.p.settle_game(rep)
    assert PID["Bob"] not in rep.fame and PID["Cat"] not in rep.fame     # 撞了、今天没人占有 → 都不显示
    (tmp_path / "b").mkdir()
    a2, _ = party_cli(tmp_path / "b", {PID["Bob"]: "hf_pin", PID["Cat"]: "hf_pin"})
    a2.coins.data["fame"].setdefault("holds", {})[a2.coins.day()] = {"hf_pin": {"pid": PID["Cat"], "round": 1, "stake": 0}}
    a2.p.titles.step()
    rep2 = make_rep("Ann", 5153)
    a2.p.settle_game(rep2)
    assert rep2.fame.get(PID["Cat"]) == "hf_pin" and PID["Bob"] not in rep2.fame


def test_settle_online_wins_over_offline(tmp_path):
    """锁定快照里在线的人：我装 hf_hem（生效）；Cat 在房间里没装 → 中转上 Cat 的旧称号不用；Bob 离线撞 hf_hem → 让给在线的我。"""
    a, _ = party_cli(tmp_path, {PID["Bob"]: "hf_hem", PID["Cat"]: "hf_pin"}, members=("Ann", "Bob", "Cat", "Dan"))
    a.p.titles.want([PID["Bob"], PID["Cat"]])
    a.p.titles.step()
    a.coins.data["fame"]["owned"] = ["hf_hem", "hf_thimble"]
    a.coins.data["fame"]["equipped"] = "hf_hem"
    a.coins._save()
    gid = 5154
    snap = {"type": "bet_snapshot", "round": str(gid), "locked": True, "lock_ts": 1, "ts": 1, "duels": {},
            "bets": {PID["Cat"]: {}}, "equip": {PID["Ann"]: "hf_hem"}}
    a.p.round = str(gid)
    a.p._on_snapshot(snap)
    rep = make_rep("Ann", gid, ("Ann", "Bob", "Cat"))
    a.p.settle_game(rep)
    assert rep.fame == {PID["Ann"]: "hf_hem"}


def test_offline_title_suppressed_when_online_contesting(tmp_path):
    """Ann、Dan 在线都装 hf_thimble（单挑，谁都不是 active）；离线的 Bob 也装 hf_thimble → 不显示。"""
    a, _ = party_cli(tmp_path, {PID["Bob"]: "hf_thimble"}, members=("Ann", "Bob", "Dan"))
    a.p.titles.step()
    gid = 5160
    snap = {"type": "bet_snapshot", "round": str(gid), "locked": True, "lock_ts": 1, "ts": 1, "duels": {}, "bets": {},
            "equip": {PID["Ann"]: "hf_thimble", PID["Dan"]: "hf_thimble"}}
    a.p.round = str(gid)
    a.p._on_snapshot(snap)
    rep = make_rep("Ann", gid, ("Ann", "Bob", "Dan"))
    a.p.settle_game(rep)
    assert PID["Bob"] not in (rep.fame or {})


def test_party_dissolve_clears_wanted(tmp_path):
    a, http = party_cli(tmp_path, {PID["Bob"]: "hf_pin"})
    assert a.p.titles.wanted
    a.p.party_id = "party-p6"
    a.director.phase = "None"

    class Gone:
        def get(self, path):
            raise KeyError(path)
    a.p._poll_party(Gone())
    assert a.p.lobby == [] and a.p.titles.wanted == []


def test_settle_filters_unknown_titles_and_survives_errors(tmp_path):
    a, _ = party_cli(tmp_path, {})
    a.p.titles.lookup = lambda pids: {PID["Bob"]: "hf_zzzz"}       # 不在目录里
    rep = make_rep("Ann", 5155)
    a.p.settle_game(rep)
    assert PID["Bob"] not in (rep.fame or {})

    def boom(pids):
        raise RuntimeError("x")
    a.p.titles.lookup = boom
    rep2 = make_rep("Ann", 5156)
    a.p.settle_game(rep2)                                  # 不抛
    assert PID["Bob"] not in (rep2.fame or {})


def test_settle_without_titles_unchanged(tmp_path):
    a, _ = party_cli(tmp_path, {PID["Bob"]: "hf_pin"})
    a.p.titles.step()
    a.p.titles = None
    rep = make_rep("Ann", 5157)
    a.p.settle_game(rep)
    assert PID["Bob"] not in (rep.fame or {})


def test_me_never_wanted_or_looked_up(tmp_path):
    a, http = party_cli(tmp_path, {PID["Ann"]: "hf_pin"})
    assert PID["Ann"] not in a.p.titles.wanted
    a.p.titles.step()
    assert all(PID["Ann"] not in b["pids"] for b in http.gets())
    assert all(PU[n] not in json.dumps(http.calls) for n in PU)        # 原始 puuid 不出本机


def test_app_api_fame_cloud_view(tmp_path):
    from seamstress import app as app_mod
    stub = types.SimpleNamespace(cfg=types.SimpleNamespace(moments=None), lib=None)
    assert app_mod.App.api(stub, "fame_cloud_view", {}) == {"enabled": False, "status": "off", "code": ""}
    tc, _, _ = mk(tmp_path)
    stub.titles = tc
    assert app_mod.App.api(stub, "fame_cloud_view", {}) == {"enabled": True, "status": "idle", "code": ""}
    pokes = []
    stub.titles = types.SimpleNamespace(poke=lambda: pokes.append(1), view=lambda: {"enabled": True, "status": "claimed", "code": "x"})
    app_mod.App.api(stub, "fame_cloud_view", {})
    assert pokes == [1]                            # 打开设置页 = 尽快再试一次（被占用后作者锁回，不用等 6 小时）


def test_prefetch_skips_mates_already_in_room(tmp_path):
    from seamstress import party as P
    a, _ = party_cli(tmp_path, {})
    a.p.peers = [{"pid": PID["Bob"], "proto": P.PROTO, "name": "Bob"}]
    a.p._set_lobby([{"puuid": PU[n], "gameName": n} for n in ("Ann", "Bob", "Cat")])
    assert a.p.titles.wanted == [PID["Cat"]]          # Bob 在房间里，自己会报称号


def test_rapid_equip_changes_one_put_per_minute(tmp_path):
    tc, http, clk = mk(tmp_path)
    tc.set_me(ME)
    tc.step()
    titles = ["hf_hem", "hf_tape", "hf_button", "hf_pin"] * 30
    for i, t in enumerate(titles):                 # 在名人堂面板里连着换 120 次，每秒一次
        clk.t += 1
        tc.coins.equipped = t
        tc.poke()
        tc.step()
    assert len(http.puts()) <= 1 + len(titles) // 60 + 1
    clk.t += TC.POKE_MIN_SECS
    tc.step()
    assert http.puts()[-1]["title"] == titles[-1]
