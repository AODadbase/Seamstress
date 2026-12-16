"""R211 fix: B1 (backups purged / cleared, at most one), S1 (atomic saves, two writers), S2 (bad value in a table),
S3 (per-request wall-clock deadline), S4 (OP.GG lookups start at end of game), S5 (politeness: client_app, UA, 2 parallel,
spacing), S6 (clear is total). All offline: fake transports and a local HTTP server on 127.0.0.1."""
from __future__ import annotations

import http.server
import json
import os
import socketserver
import threading
import time

import pytest

from seamstress import accum, adjust as A, atomic, matchdata, opgg, postgame as P
from seamstress.version import APP_VERSION
from tests.test_r211_adjust import RANK, Clock, FakeNet, game, wait_idle, FIX

DAY = 86400.0


@pytest.fixture(scope="module")
def fx():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


class Cfg:
    def __init__(self, **g):
        self.general = dict({"opgg_ref": True, "score_learn": True, "discord_report": False}, **g)


# ---------------------------------------------------------------- B1
def test_startup_purges_old_backups_and_stale_temps_and_keeps_one(tmp_path):
    now = 1_800_000_000.0
    p = tmp_path / "score_accum.json"
    old = tmp_path / f"score_accum.json.bad-{int(now - 400 * DAY)}"
    new1 = tmp_path / f"score_accum.json.bad-{int(now - 10 * DAY)}"
    new2 = tmp_path / f"score_accum.json.bad-{int(now - 5 * DAY)}"
    vbak = tmp_path / "score_accum.json.v9.bak"
    tmp_old = tmp_path / "score_accum.json.tmp"
    other = tmp_path / "hall_of_fame.json"
    for f in (old, new1, new2, vbak, tmp_old, other):
        f.write_text("{}", encoding="utf-8")
    os.utime(vbak, (now - 500 * DAY, now - 500 * DAY))                      # .vN.bak: age from mtime
    os.utime(tmp_old, (now - 2 * 3600, now - 2 * 3600))
    accum.Store(str(p), clock=lambda: now)
    left = sorted(os.listdir(tmp_path))
    assert left == ["hall_of_fame.json", new2.name], left                   # old ones gone, newest backup kept, others untouched


def test_a_new_backup_replaces_the_previous_one(tmp_path):
    p = tmp_path / "score_accum.json"
    t = [1_800_000_000.0]
    for i in range(3):
        p.write_text("{broken", encoding="utf-8")
        accum.Store(str(p), clock=lambda: t[0])
        t[0] += 100
    backs = [n for n in os.listdir(tmp_path) if n != "score_accum.json"]
    assert backs == ["score_accum.json.bad-1800000200"]


def test_clear_deletes_every_backup_and_temp(tmp_path):
    p = tmp_path / "score_accum.json"
    st = accum.Store(str(p))
    for n in ("score_accum.json.bad-1", "score_accum.json.v3.bak", "score_accum.json.abc123.tmp", "score_accum.json.tmp"):
        (tmp_path / n).write_text("{}", encoding="utf-8")
    assert st.clear() is True
    assert os.listdir(tmp_path) == ["score_accum.json"]


# ---------------------------------------------------------------- S1
def test_concurrent_saves_from_two_stores_never_corrupt_the_file(tmp_path):
    p = str(tmp_path / "score_accum.json")
    a, b = accum.Store(p), accum.Store(p)
    rows = [{"role": "MIDDLE", "champ": c, "me": False, "vals": {"dmg_pm": 500.0 + c}} for c in range(1, 300)]
    a.add("16.24", "sr", "mid", rows)
    b.add("16.23", "sr", "low", rows[:5])
    bad = []

    def hammer(st):
        for _ in range(40):
            st.save()

    def reader():
        for _ in range(200):
            try:
                json.loads(atomic.read_text(p))                                 # the app's own reader (Windows share retry)
            except FileNotFoundError:
                pass
            except ValueError as e:
                bad.append(str(e))
    ths = [threading.Thread(target=hammer, args=(s,)) for s in (a, b, a, b)] + [threading.Thread(target=reader)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    assert not bad
    assert accum.Store(p).stats()["cells"] in (len(a.data["cells"]), len(b.data["cells"]))
    assert sorted(os.listdir(tmp_path)) == ["score_accum.json"]                 # no temp files left behind


def test_atomic_write_uses_unique_temp_files_and_a_lock_outside_the_data_folder(tmp_path, monkeypatch):
    seen = []
    real = atomic.tempfile.mkstemp

    def spy(*a, **k):
        fd, name = real(*a, **k)
        seen.append(name)
        return fd, name
    monkeypatch.setattr(atomic.tempfile, "mkstemp", spy)
    p = str(tmp_path / "x.json")
    assert atomic.write_text(p, "1") and atomic.write_text(p, "2")
    assert len(set(seen)) == 2 and all(os.path.dirname(s) == str(tmp_path) and s.endswith(".tmp") for s in seen)
    assert not atomic.lock_path(p).startswith(str(tmp_path)) and os.listdir(tmp_path) == ["x.json"]
    with atomic.file_lock(p) as got:
        assert got                                                              # this platform's file lock works
    assert open(p, encoding="utf-8").read() == "2"


def test_save_reports_failure(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    st = accum.Store(str(blocker / "score_accum.json"))                       # parent is a file: cannot write
    assert st.save() is False and st.clear() is False


# ---------------------------------------------------------------- S2
@pytest.mark.parametrize("bad", ["x", None, float("nan"), True, [1], {"a": 1}])
def test_bad_values_in_a_table_are_ignored_one_by_one(bad):
    g = game()
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": RANK})
    gv = A.score8.GV(rep, rep.match, None)
    good = A.build(gv, rep.avg_rank, None, None, "16.24")
    k = next(iter(good["k"]))
    table = {"v": A.V, "k": {k: {"f": {"dmg_pm": bad, "kills": 0.1}, "e": bad}}}
    meta = A.score8.rate(rep, rep.match, rep.timeline, rep.avg_rank, baselines=A.baselines(table))
    assert not meta.get("unrated") and meta["src"]["match"]


# ---------------------------------------------------------------- S3
class _Drip(http.server.BaseHTTPRequestHandler):
    mode = "drip"

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        try:
            for _ in range(30):
                self.wfile.write(b" ")
                self.wfile.flush()
                time.sleep(0.2)
        except OSError:
            pass


def test_http_post_gives_up_at_the_wall_clock_deadline_on_a_dripping_server(monkeypatch):
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Drip)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.undo()                                                     # the real transport (local server only)
        monkeypatch.setattr(opgg, "URL", f"http://127.0.0.1:{srv.server_address[1]}/mcp")
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setenv("no_proxy", "127.0.0.1")
        t0 = time.monotonic()
        with pytest.raises(TimeoutError):
            opgg.http_post({"x": 1}, deadline=1.0)
        assert time.monotonic() - t0 < 2.5                                     # one 0.2 s drip past the deadline at most
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_hung_transport_frees_its_keys_and_slot_after_the_deadline(monkeypatch, tmp_path):
    monkeypatch.setattr(opgg, "DEADLINE", 0.3)
    monkeypatch.setattr(opgg, "HARD_GRACE", 0.1)
    gate = threading.Event()

    def hang(body):
        gate.wait(30)
        raise OSError("late")
    c = opgg.Client(str(tmp_path / "c.json"), post=hang)
    try:
        jobs = [opgg.job_analysis(x, "mid", "gold") for x in ("AHRI", "LUX", "ZED")]
        t0 = time.monotonic()
        c.gather(jobs, "16.24", 0.0)
        wait_idle(c, timeout=3.0)                                              # 3 jobs at 2 parallel, each cut at 0.4 s
        assert time.monotonic() - t0 < 2.0
        assert all(c.data["e"][j["keys"][0]]["d"] is None for j in jobs)       # recorded as "no data" for now
    finally:
        gate.set()


# ---------------------------------------------------------------- S5
def test_requests_name_the_app_and_nothing_else_two_at_a_time_with_spacing(fx, monkeypatch, tmp_path):
    monkeypatch.setattr(opgg, "SPACING", 0.2)
    active, peak, starts = [0], [0], []
    lock = threading.Lock()
    net = FakeNet(fx)

    def post(body):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            starts.append(time.monotonic())
        try:
            time.sleep(0.05)
            return net(body)
        finally:
            with lock:
                active[0] -= 1
    c = opgg.Client(str(tmp_path / "c.json"), post=post)
    slots = []                                                                 # the start times the client reserved
    real_space = c._space

    def space():
        at = real_space()
        slots.append(at)
        return at
    c._space = space
    jobs = [opgg.job_meta()] + [opgg.job_analysis(x, "mid", "gold") for x in ("VIKTOR", "YONE", "AHRI", "LUX", "ZED")]
    c.gather(jobs, "16.24", 0.0)
    wait_idle(c)
    assert opgg.WORKERS == 2 and peak[0] <= 2 and len(starts) == 6
    # Measured gaps between real starts depend on how late each thread wakes (slow CI runners wake 100 ms+ late),
    # so check the schedule itself: reserved slots are SPACING apart and no request starts before its slot.
    sl = sorted(slots)
    assert len(sl) == 6 and min(b - a for a, b in zip(sl, sl[1:])) >= opgg.SPACING - 1e-6
    assert all(st >= slot - 1e-3 for st, slot in zip(sorted(starts), sl))
    for b in net.bodies:
        assert b["params"]["arguments"]["client_app"] == f"Seamstress/{APP_VERSION}"
    assert opgg.UA == f"Seamstress/{APP_VERSION}"


# ---------------------------------------------------------------- S6
def test_clear_keeps_the_daily_request_count(tmp_path, fx):
    c = opgg.Client(str(tmp_path / "c.json"), post=FakeNet(fx))
    c.gather([opgg.job_meta()], "16.24", 0.0)
    wait_idle(c)
    n = c.data["n"]
    assert n == 1 and c.clear() is True and c.data["n"] == n and c.data["e"] == {}


def test_adjuster_clear_reports_write_failures(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    ad = A.Adjuster(Cfg(), str(blocker))
    assert ad.clear() is False
    ok = A.Adjuster(Cfg(), str(tmp_path))
    assert ok.clear() is True


def test_app_api_does_not_claim_success_when_clear_failed():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "seamstress", "app.py"), encoding="utf-8") as f:
        src = f.read()
    blk = src.split('if name == "score_data_clear":', 1)[1][:600]
    assert "if not adj.clear():" in blk and '{"ok": False}' in blk


# ---------------------------------------------------------------- S4
def test_warm_starts_the_lookups_before_handle_and_handle_uses_them(fx, tmp_path):
    cfg = Cfg()
    pg = P.PostGame(cfg, str(tmp_path / "hall_of_fame.json"))
    net = FakeNet(fx, delay=0.05)
    pg.adjuster._client = opgg.Client(str(tmp_path / "opgg_cache.json"), post=net)
    g = game()

    class Pre:
        def rank_wait(self, timeout):
            return True, RANK
    pg.warm(g["eog"], None, {"pre": Pre()})
    end = time.time() + 5
    while not net.bodies and time.time() < end:
        time.sleep(0.01)
    wait_idle(pg.adjuster._client)
    warmed = len(net.bodies)
    assert warmed >= 6                                                         # meta + analyses + guides went out early
    assert any(b["params"]["arguments"].get("tier") == "emerald" for b in net.bodies)
    rep = pg.handle(g["eog"], None, {"match": g["match"], "timeline": g["timeline"], "rank": RANK})
    assert rep.adj and len(net.bodies) - warmed <= 2                           # (roles from Match-V5 may add one or two)


def test_warm_without_ranks_skips_tier_dependent_lookups_and_respects_the_toggle(fx, tmp_path):
    pg = P.PostGame(Cfg(), str(tmp_path / "hall_of_fame.json"))
    net = FakeNet(fx)
    pg.adjuster._client = opgg.Client(str(tmp_path / "opgg_cache.json"), post=net)

    class Slow:
        def rank_wait(self, timeout):
            return False, None
    pg.warm(game()["eog"], None, {"pre": Slow()})
    time.sleep(0.3)
    wait_idle(pg.adjuster._client)
    assert net.bodies and all(b["params"]["name"] != "lol_get_champion_analysis" for b in net.bodies)
    off = P.PostGame(Cfg(opgg_ref=False), str(tmp_path / "h2.json"))
    net2 = FakeNet(fx)
    off.adjuster._client = opgg.Client(str(tmp_path / "o2.json"), post=net2)
    off.warm(game()["eog"], None, {"pre": Slow()})
    time.sleep(0.2)
    assert not net2.bodies


def test_prefetch_reports_ranks_as_soon_as_they_are_known():
    gate = threading.Event()

    class Lcu:
        def get(self, path):
            if "ranked-stats" in path:
                return {"queueMap": {"RANKED_SOLO_5x5": {"tier": "GOLD", "division": "II"}}}
            gate.wait(5)                                                         # match details still pending
            raise OSError("not yet")
    pre = matchdata.Prefetch(Lcu(), 123, ["a", "b"], "CLASSIC", 420, wait=lambda s: None)
    done, rank = pre.rank_wait(3.0)
    assert done and pre._th.is_alive()                                         # ranks known while match details still wait
    gate.set()
    pre.result(5)


def test_watcher_calls_the_early_hook_before_waiting_for_match_data():
    from seamstress import riot
    order = []
    w = riot.Watcher.__new__(riot.Watcher)
    w._halt = threading.Event()
    w.champ_names = {1: "x"}
    w.live_events, w.live_players, w.game_party, w.cs_positions, w.cs_spells, w.live_positions = [], [], {}, {}, {}, {}
    w.cfg = type("C", (), {"general": {}})()
    eog = {"gameId": 5, "teams": [{"players": [{"puuid": "p"}]}]}
    w.lcu = type("L", (), {"get": lambda self, path: eog if "eog" in path else {}})()
    w._prefetch = lambda: None
    w._prefetch_for = lambda data, pre: "PRE"
    w._match_data = lambda data, pre: order.append(("match", pre)) or {}
    w.on_postgame_early = lambda d, names, live: order.append(("early", live["pre"]))
    w.on_postgame = lambda *a: order.append(("handle",))
    w._fetch_postgame()
    assert order == [("early", "PRE"), ("match", "PRE"), ("handle",)]


def test_windows_share_conflicts_are_retried_not_treated_as_corruption(tmp_path, monkeypatch):
    p = str(tmp_path / "score_accum.json")
    real_replace, real_open = os.replace, open
    left = {"replace": 2, "open": 2}

    def flaky_replace(a, b):
        if left["replace"]:
            left["replace"] -= 1
            raise PermissionError(13, "sharing violation")
        return real_replace(a, b)

    def flaky_open(f, *a, **k):
        if f == p and left["open"]:
            left["open"] -= 1
            raise PermissionError(13, "sharing violation")
        return real_open(f, *a, **k)
    monkeypatch.setattr(atomic.os, "replace", flaky_replace)
    assert atomic.write_text(p, '{"v": 1, "cells": {}}')
    monkeypatch.setattr("builtins.open", flaky_open)
    assert json.loads(atomic.read_text(p)) == {"v": 1, "cells": {}}
    assert left == {"replace": 0, "open": 0}
