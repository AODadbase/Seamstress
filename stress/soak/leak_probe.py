"""RSS / tracemalloc 探针：同一进程里反复「PostGame.handle → overlay.build_report（→ card_bundle）」，看内存是否随局数线性增长。
两个版本各跑一次（独立进程）：

    SEAMSTRESS_ROOT=/home/user/seamstress python -I stress/soak/leak_probe.py --n 60 [--card]
"""
import argparse, copy, gc, json, os, sys, tempfile, time, tracemalloc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ["SEAMSTRESS_ROOT"]
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), HERE]
import psutil
import perf_worker as PW
import sandbox as S
ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=60)
ap.add_argument("--card", action="store_true")
ap.add_argument("--same-hof", action="store_true", help="一直用同一个名人堂文件（像真 App）")
x = ap.parse_args()
S.Net.install()
from seamstress import config, overlay, postgame as P
cfg = config.load(os.path.join(ROOT, "config.toml"))
cfg.general.update(language="zh", opgg_ref=False, discord_report=False)
ins = PW._inputs()
d = tempfile.mkdtemp(prefix="ss-leak-")
proc = psutil.Process()
rss = []
tracemalloc.start(25)
snap0 = None
pg = P.PostGame(cfg, os.path.join(d, "hof.json"))
for i in range(x.n):
    mode, eog, live = ins[i % 3]
    e = copy.deepcopy(eog)
    e["gameId"] = eog["gameId"] + 1000 * (i + 1)          # 每局不同 gameId（同一个名人堂里不去重）
    lv = copy.deepcopy(live)
    if lv.get("match"):
        lv["match"]["info"]["gameId"] = e["gameId"]
    if not x.same_hof:
        pg = P.PostGame(cfg, os.path.join(d, f"hof{i}.json"))
    rep = pg.handle(e, {}, lv)
    overlay.build_report(rep, "zh", True, None)
    if x.card:
        P.card_bundle(rep, "zh", cfg.general)
    del rep
    gc.collect()
    rss.append(round(proc.memory_info().rss / 1e6, 1))
    if i == 9:
        snap0 = tracemalloc.take_snapshot()
snap1 = tracemalloc.take_snapshot()
top = snap1.compare_to(snap0, "traceback")[:8]
tops = []
for st in top:
    tops.append({"size_diff_kb": round(st.size_diff / 1024, 1), "count_diff": st.count_diff,
                 "tb": [f"{f.filename.replace(ROOT, '')}:{f.lineno}" for f in st.traceback[-6:]]})
from seamstress.version import APP_VERSION
print("RESULT " + json.dumps({"version": APP_VERSION, "n": x.n, "rss": rss, "traced_now_mb": round(tracemalloc.get_traced_memory()[0] / 1e6, 1),
                              "top_growth_after_10": tops}, ensure_ascii=False), flush=True)
os._exit(0)
