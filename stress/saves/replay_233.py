"""fuzz_240 每个违反签名留下的最小复现（/tmp/stress-saves/fuzz/repro/*.bin + .json），分别用 main 和 v2.3.3 重放，
区分「2.4.0 回归」和「2.3.3 就有」。每次重放一个独立子进程。
    python -I stress/saves/replay_233.py [repro 目录]
"""
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_MAIN = os.environ.get("STRESS_SRC", "/home/user/seamstress")
SRC_233 = os.environ.get("STRESS_SRC_233", "/home/user/seamstress-233")


def run(meta, src):
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "fuzz_240.py"), "--replay", meta],
                       capture_output=True, text=True, env={**os.environ, "STRESS_SRC": src}, timeout=300)
    line = next((x for x in r.stdout.splitlines() if x.startswith("REPLAY:")), None)
    if line is None:
        return [("HARNESS", f"rc={r.returncode}", r.stderr[-400:])]
    return json.loads(line[7:])["res"]


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else "/tmp/stress-saves/fuzz/repro"
    rows = []
    for meta in sorted(glob.glob(os.path.join(d, "*.json"))):
        name = os.path.basename(meta)[:-5]
        cat_sig = name
        m = run(meta, SRC_MAIN)
        o = run(meta, SRC_233)
        sm = sorted({f"{c}:{s}" for c, s, _ in m})
        so = sorted({f"{c}:{s}" for c, s, _ in o})
        info = json.load(open(meta, encoding="utf-8"))
        rows.append({"repro": name, "kind": info["kind"], "profile": info["profile"], "path": info["path"],
                     "size": os.path.getsize(meta[:-5] + ".bin"), "main": sm, "v233": so,
                     "main_msg": [x[2] for x in m][:2], "v233_msg": [x[2] for x in o][:2]})
        same = "2.3.3 同样" if any(x.split(":")[0] == name.split("-")[0] for x in so) else "2.3.3 不出现"
        print(f"{cat_sig}\n    main : {sm}\n    2.3.3: {so}\n    → {same}", flush=True)
    with open(os.path.join(os.path.dirname(d.rstrip('/')), "replay.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
