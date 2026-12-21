#!/usr/bin/env python3
"""变异检查：把 seamstress/ui 拷到 /tmp，每份改坏一处，用同一种子跑 stress_ui.py，证明对应不变量变红。
    python stress/ui/mutation_check.py [--steps 300]
基线（原样拷贝）也跑一遍：变红 = 变异体出现了基线没有的、目标不变量的失败签名。"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
BASE = "/tmp/stress-ui-mut"

MUTANTS = {
    # 名字: (文件, 原文, 改成, 跑哪个小窗, 期望变红的不变量)
    "m1-countdown-negative": ("overlay.html", "left = Math.max(0, +s.secs_left || 0) * 1000;", "left = (+s.secs_left || 0) * 1000;",
                              "overlay", "countdown-negative"),
    "m2-poller-not-cleared": ("overlay.html", "if (leaving) return; leaving = true;\n  clearInterval(poller);",
                              "if (leaving) return; leaving = true;\n  /* mutant: no clearInterval */", "overlay", "timer-leak"),
    "m3-header-overlap": ("bets_mini.html", ".ttl{font-size:var(--fs-md);font-weight:var(--fw-semibold);flex:none}",
                          ".ttl{font-size:var(--fs-md);font-weight:var(--fw-semibold);flex:none;margin-right:-60px}", "bets", "layout"),
    "m4-console-error": ("bets_mini.html", "function say(msg) {", "function say(msg) { if (msg) console.error('mutant say ' + msg);",
                         "bets", "console/pageerror"),
    "m5-focus-drop": ("overlay.html", "const b = box.querySelector(`[data-k=\"${keys[j]}\"]`); b.click(); b.focus();",
                      "const b = box.querySelector(`[data-k=\"${keys[j]}\"]`); b.click(); b.focus(); b.blur();", "overlay", "focus-lost"),
}


def run(ui, kind, steps, out, seed):
    os.makedirs(out, exist_ok=True)
    js = os.path.join(out, "r.json")
    cmd = [sys.executable, os.path.join(HERE, "stress_ui.py"), "--windows", kind, "--res", "960x680", "--steps", str(steps),
           "--ui-dir", ui, "--out", out, "--json", js, "--min-budget", "0", "--seed", str(seed)]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    r = json.load(open(js))
    return {s["sig"]: s for g in r["groups"] for s in g["sigs"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=600)
    ap.add_argument("--seed", type=int, default=20261221)
    a = ap.parse_args()
    shutil.rmtree(BASE, ignore_errors=True)
    base_ui = os.path.join(BASE, "base", "ui")
    shutil.copytree(os.path.join(ROOT, "seamstress", "ui"), base_ui)
    base = {k: run(base_ui, k, a.steps, os.path.join(BASE, "base", "out-" + k), a.seed) for k in ("bets", "overlay")}
    ok = True
    for name, (f, old, new, kind, inv) in MUTANTS.items():
        ui = os.path.join(BASE, name, "ui")
        shutil.copytree(os.path.join(ROOT, "seamstress", "ui"), ui)
        p = os.path.join(ui, f)
        src = open(p, encoding="utf-8").read()
        assert src.count(old) == 1, (name, "原文不唯一 / 不存在")
        open(p, "w", encoding="utf-8").write(src.replace(old, new))
        got = run(ui, kind, a.steps, os.path.join(BASE, name, "out"), a.seed)
        fresh = {k: v for k, v in got.items() if k not in base[kind] and k.startswith(inv)}
        red = bool(fresh)
        ok &= red
        print(f"{'RED  ' if red else 'GREEN'} {name}: 期望 {inv} 变红；新增签名 {len(fresh)} 个")
        for k, v in list(fresh.items())[:3]:
            f0 = v["first"]
            print(f"      [{v['count']}] {k[:150]}  首次 step {f0['step']} 截图 {f0.get('shot')}")
    print("变异检查", "通过（每个变异体都被抓到）" if ok else "失败（有变异体没被抓到）")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
