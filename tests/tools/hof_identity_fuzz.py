"""L5：开关关着时，随机数据在分支和 main 上出的 PNG / 动图逐字节相同（名人堂 ③ 期加固）。

两份代码各在自己的子进程里导入（不在同一个进程里混导入），同一台机器、同一个 Python / Pillow：
    python tests/tools/hof_identity_fuzz.py run --a /tmp/p3hard --b /tmp/p3main --n 2000 --seed0 0 --jobs 2 \
        --log /tmp/p3hard-logs/l5
a = 分支（开关保持默认的关）、b = main。每组数据出线上那一种图（Discord 横版 / 竖版：PNG + GIF；本机小窗：PNG + webp），
比 PNG、动图、info 三样。不同的：两边的图和一张差异图存到 <log>/diff/<种子>/，种子写进 summary.json。
冻结参照（CI 用，见 tests/test_hof_fuzz.py）：
    python tests/tools/hof_identity_fuzz.py freeze --repo /tmp/p3main --n 200 --seed0 900000 --out tests/fixtures/hof_fuzz_main.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MUTATE = os.environ.get("HOF_FUZZ_MUTATE_REPO")              # 变异检查：这一边的子进程打开开关


def _sha(b) -> str | None:
    return hashlib.sha256(b).hexdigest()[:24] if b else None


def _clean(v):
    if isinstance(v, bytes):
        return {"bytes": _sha(v), "len": len(v)}
    if isinstance(v, float) and not math.isfinite(v):
        return repr(v)
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0]))}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines: list = []

    def emit(self, rec):
        self.lines.append(f"{rec.levelname}:{rec.getMessage()[:160]}")


def one(seed: int, save: str | None = None) -> dict:
    import hof_fuzz as F
    grab = _Grab()
    root = logging.getLogger("seamstress")
    root.addHandler(grab)
    root.setLevel(logging.INFO)
    t = time.perf_counter()
    try:
        case = F.build(seed)
        png, info = F.render(case)
        mov = info.get("motion")
        out = {"seed": seed, "png": _sha(png), "png_len": len(png or b""), "mov": _sha(mov), "mov_len": len(mov or b""),
               "info": _clean({k: v for k, v in info.items() if k != "motion"}), "desc": _clean(case["desc"])}
        if save:
            os.makedirs(save, exist_ok=True)
            if png:
                open(os.path.join(save, "card.png"), "wb").write(png)
            if mov:
                open(os.path.join(save, "card." + ("webp" if case["kw"].get("motion") == "webp" else "gif")), "wb").write(mov)
    except Exception as e:                                    # render_card 自己不往外抛；这里抓的是生成器 / 测试代码的错
        import traceback
        out = {"seed": seed, "error": f"{type(e).__name__}: {e}", "tb": traceback.format_exc()[-1500:]}
    finally:
        root.removeHandler(grab)
    out["log"] = grab.lines
    out["sec"] = round(time.perf_counter() - t, 3)
    return out


def worker(a) -> None:
    sys.path.insert(0, HERE)
    import hof_fuzz as F
    F.setup_path(a.repo)
    import seamstress
    assert os.path.dirname(os.path.abspath(seamstress.__file__)) == os.path.join(os.path.abspath(a.repo), "seamstress"), seamstress.__file__
    try:
        from seamstress import report_diamond as RD
        assert RD.ENABLED is False, "分支上的开关不是关着的"
        sw = "off"
        if os.environ.get("HOF_FUZZ_FORCE_ON") == "1":         # 只给变异检查用：故意打开开关，对照必须报出不同
            RD.ENABLED, sw = True, "on(mutation)"
    except ImportError:
        sw = "absent"
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(json.dumps({"repo": a.repo, "switch": sw, "env": env()}) + "\n")
        for s in a.seeds:
            r = one(s, os.path.join(a.save, str(s)) if a.save else None)
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()


def env() -> list:
    import PIL
    from PIL import features
    return [sys.platform, sys.version.split()[0], PIL.__version__, features.version("freetype2"), features.version("zlib")]


def _spawn(repo: str, seeds: list, out: str, save: str | None = None, extra_env=None):
    extra_env = dict(extra_env or {}, **({"HOF_FUZZ_FORCE_ON": "1"} if MUTATE and repo == MUTATE else {}))
    cmd = [sys.executable, os.path.abspath(__file__), "worker", "--repo", repo, "--out", out, "--seeds"] + [str(s) for s in seeds]
    if save:
        cmd += ["--save", save]
    e = dict(os.environ, PYTHONHASHSEED="0", **(extra_env or {}))
    return subprocess.Popen(cmd, env=e, cwd="/tmp")


def _read(path: str) -> tuple:
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(x) for x in f]
    return lines[0], {r["seed"]: r for r in lines[1:]}


def _diff_png(a: str, b: str, out: str) -> dict:
    from PIL import Image, ImageChops
    A, B = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if A.size != B.size:
        return {"size": [A.size, B.size]}
    d = ImageChops.difference(A, B)
    box = d.getbbox()
    d.point(lambda v: 255 if v else 0).save(out)
    return {"bbox": box, "px": sum(1 for v in d.convert("L").getdata() if v)}


def run(a) -> None:
    os.makedirs(a.log, exist_ok=True)
    seeds = list(range(a.seed0, a.seed0 + a.n))
    t0 = time.time()
    procs, parts = [], {"a": [], "b": []}
    for side, repo in (("a", a.a), ("b", a.b)):
        for j in range(a.jobs):
            out = os.path.join(a.log, f"{side}-{j}.jsonl")
            parts[side].append(out)
            procs.append(_spawn(repo, seeds[j::a.jobs], out))
    codes = [p.wait() for p in procs]
    res = {}
    for side in "ab":
        got = {}
        for p in parts[side]:
            hdr, rows = _read(p)
            got.update(rows)
            res[side + "_hdr"] = hdr
        res[side] = got
    bad, errors = [], []
    for s in seeds:
        x, y = res["a"].get(s), res["b"].get(s)
        if x is None or y is None:
            errors.append({"seed": s, "why": "missing"})
            continue
        if "error" in x or "error" in y:
            errors.append({"seed": s, "a": x.get("error"), "b": y.get("error")})
            continue
        diff = [k for k in ("png", "mov", "info") if x[k] != y[k]]
        if diff:
            bad.append({"seed": s, "what": diff, "desc": x["desc"], "a": {k: x[k] for k in diff}, "b": {k: y[k] for k in diff},
                        "log_a": x["log"][-4:], "log_b": y["log"][-4:]})
    # 不同的：两边各再出一遍并存图
    for b in bad[:40]:
        d = os.path.join(a.log, "diff", str(b["seed"]))
        pa, pb = _spawn(a.a, [b["seed"]], os.path.join(d, "a.jsonl"), os.path.join(d, "a")), None
        os.makedirs(d, exist_ok=True)
        pa.wait()
        pb = _spawn(a.b, [b["seed"]], os.path.join(d, "b.jsonl"), os.path.join(d, "b"))
        pb.wait()
        try:
            b["pixels"] = _diff_png(os.path.join(d, "a", str(b["seed"]), "card.png"), os.path.join(d, "b", str(b["seed"]), "card.png"),
                                    os.path.join(d, "diff.png"))
        except Exception as e:
            b["pixels"] = repr(e)
    secs = sorted(r["sec"] for r in res["a"].values() if "sec" in r)
    layouts: dict = {}
    for r in res["a"].values():
        if "desc" in r:
            layouts[r["desc"]["layout"]] = layouts.get(r["desc"]["layout"], 0) + 1
    gifs = sum(1 for r in res["a"].values() if r.get("mov"))
    summ = {"n": len(seeds), "seed0": a.seed0, "seeds": f"range({a.seed0}, {a.seed0 + a.n})", "same": len(seeds) - len(bad) - len(errors),
            "different": len(bad), "errors": len(errors), "worker_exit": codes, "env_a": res["a_hdr"], "env_b": res["b_hdr"],
            "layouts": layouts, "with_motion": gifs, "png_none": sum(1 for r in res["a"].values() if "png" in r and not r["png"]),
            "wall_s": round(time.time() - t0, 1), "sec_per_case_a": {"p50": secs[len(secs) // 2] if secs else None,
                                                                       "max": secs[-1] if secs else None},
            "bad": bad, "error_list": errors[:50]}
    with open(os.path.join(a.log, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summ, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in summ.items() if k not in ("bad", "error_list")}, ensure_ascii=False))
    if bad:
        print("不同的种子：", [b["seed"] for b in bad][:40])
    sys.exit(1 if bad or errors or any(codes) else 0)


def freeze(a) -> None:
    """在一份代码上（应当是 main）出 n 组的摘要，写成冻结参照表。"""
    tmp = a.out + ".jsonl"
    p = _spawn(a.repo, list(range(a.seed0, a.seed0 + a.n)), tmp)
    assert p.wait() == 0
    hdr, rows = _read(tmp)
    os.remove(tmp)
    bad = [s for s, r in rows.items() if "error" in r]
    assert not bad, bad
    import subprocess as sp
    rev = sp.run(["git", "-C", a.repo, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    sys.path.insert(0, HERE)
    import hof_fuzz as F
    table = {str(s): (r["png"] or "-") + ("+" + r["mov"] if r["mov"] else "") for s, r in sorted(rows.items())}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"gen": F.GEN, "seed0": a.seed0, "n": a.n, "rev": rev, "env": hdr["env"], "sha": table}, f, indent=0)
    print(f"写好 {a.out}：{len(table)} 项（{rev}，{hdr['env']}）")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worker")
    w.add_argument("--repo", required=True)
    w.add_argument("--out", required=True)
    w.add_argument("--save")
    w.add_argument("--seeds", nargs="+", type=int, required=True)
    r = sub.add_parser("run")
    r.add_argument("--a", required=True)
    r.add_argument("--b", required=True)
    r.add_argument("--n", type=int, default=2000)
    r.add_argument("--seed0", type=int, default=0)
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--log", default="/tmp/p3hard-logs/l5")
    z = sub.add_parser("freeze")
    z.add_argument("--repo", required=True)
    z.add_argument("--n", type=int, default=200)
    z.add_argument("--seed0", type=int, default=900000)
    z.add_argument("--out", required=True)
    a = ap.parse_args()
    {"worker": worker, "run": run, "freeze": freeze}[a.cmd](a)


if __name__ == "__main__":
    main()
