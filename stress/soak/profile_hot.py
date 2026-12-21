"""对 perf 里 p95 超过 20% 的几项做 profile（两个版本各一次，独立进程）：/api/state 首次响应、ARAM 赛后小窗出图（冷）、斗魂 handle（冷）。

    SEAMSTRESS_ROOT=/home/user/seamstress python -I stress/soak/profile_hot.py
"""
import cProfile, copy, io, json, os, pstats, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ["SEAMSTRESS_ROOT"]
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), HERE]
import sandbox as S
import perf_worker as PW
out = {}
sb = S.Sandbox(relay=False, bob=False, prefix="ss-prof-")
sb._patch()
from seamstress import app as A
a = A.App()
t = []
for i in range(30):
    t0 = time.perf_counter(); body = json.dumps(A.envelope(lambda: a.api("state", {})), ensure_ascii=False); t.append((time.perf_counter() - t0) * 1000)
out["state_ms_first"] = round(t[0], 2)
out["state_ms_p50_rest"] = round(sorted(t[1:])[len(t) // 2], 2)
out["state_bytes"] = len(body.encode())
pr = cProfile.Profile(); pr.enable(); a.api("state", {}); pr.disable()
def top(pr, n=12):
    s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(n)
    return [l for l in s.getvalue().splitlines() if l.strip() and ("/" in l or "function calls" in l)][:n + 1]
out["state_profile"] = top(pr)
S.Net.install()
from seamstress import config, overlay, postgame as P
cfg = config.load(os.path.join(ROOT, "config.toml"))
cfg.general.update(language="zh", opgg_ref=False, discord_report=False)
ins = {m: (e, l) for m, e, l in PW._inputs()}
d = tempfile.mkdtemp()
for mode in ("CHERRY", "ARAM"):
    e, l = ins[mode]
    pg = P.PostGame(cfg, os.path.join(d, mode + ".json"))
    pr = cProfile.Profile(); pr.enable(); t0 = time.perf_counter()
    rep = pg.handle(copy.deepcopy(e), {}, copy.deepcopy(l)); t1 = time.perf_counter()
    rp = overlay.build_report(rep, "zh", True, None); t2 = time.perf_counter(); pr.disable()
    out[mode] = {"handle_ms": round((t1 - t0) * 1000, 1), "overlay_ms": round((t2 - t1) * 1000, 1), "profile": top(pr, 14),
                 "overlay_keys": sorted((rp or {}).keys()), "overlay_bytes": len(json.dumps(rp or {}))}
from seamstress.version import APP_VERSION
out["version"] = APP_VERSION
print("RESULT " + json.dumps(out, ensure_ascii=False), flush=True)
os._exit(0)
