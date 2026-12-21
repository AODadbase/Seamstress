"""L3：开关打开时的随机暴力出图（名人堂 ③ 期加固）。每组随机数据（tests/tools/hof_fuzz.py）断言这些不变量：

  ok        不抛异常；开关关着出得来的卡，打开也出得来（PNG 和动图都是）
  size      PNG / 动图 ≤ postgame.IMG_MAX
  dims      宽度和开关关着时相同；高度 ≤ 这个版式的 max_h
  same      这张卡上没有任何称号层（没有钻石画布、铂金基座、行装饰）→ 和开关关着逐字节相同
  text_in   左右上下都不出画布：每一次往整卡画布上写字的墨迹框（按字体的 getbbox 算）都在裁好的画布里
  contrast  每一次写字，字色对它底下的底色（写之前那一块的主色）≥ 4.5；关着时同一串字本来就低于 4.5 的，不低于关着时
  clear     称号层画上去的像素（正常出图 ≠ probe="bare" 那一遍）离别人的字 ≥ 1u（量法同 tests/test_report_diamond._clearance）
  gif       动图能被 tests/test_gif_lean.parse 逐块走完；精简写法的帧没有局部色表 / 隔行；尺寸 = PNG 或 PNG 的 2/3（×2 导出）
  tier      动图的档不比开关关着时差（关着的档从 L5 的结果里读：同一个种子在分支关着时 = main）
  warn      打开后多出来的 warning（「……出错，按……」= 走了退路）—— 随机的合法数据上不该走退路
跑法：
    python tests/tools/hof_brute.py --n 2000 --seed0 0 --jobs 3 --log /tmp/p3hard-logs/l3 [--l5 /tmp/p3hard-logs/l5]
失败的种子存图到 <log>/fail/<种子>/（on.png、on.gif、off.png、ornament.png、text.png）。
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import io
import json
import logging
import math
import os
import subprocess
import sys
import time
import weakref

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
CONTRAST_MIN = 4.5
CLEAR_U = 1.0


def _setup():
    for p in (HERE, os.path.join(REPO, "tests"), REPO):
        if p not in sys.path:
            sys.path.insert(0, p)


_setup()


def lum(c) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in c[:3])
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


class Spy:
    """记录一张卡上每一次往整卡画布写字（_Type.draw）：墨迹框（画布像素）、字色、写之前底下那一块的主色；同时把字照画一遍到
    遮罩上（称号自己的字不算，同 _clearance）。只记最后导出的那张画布（_framed 收到的那一张）。"""

    def __init__(self, mirror: bool = True):
        from seamstress import charts
        self.charts = charts
        self.mirror = mirror
        self.recs: dict = {}          # id(cv) → [rec]
        self.masks: dict = {}
        self.final = None

    @contextlib.contextmanager
    def on(self):
        from PIL import Image, ImageDraw
        charts = self.charts
        try:
            from seamstress.report_diamond import core
            own = core.OWN
        except ImportError:
            own = None
        draw0, init0, framed0 = charts._Type.draw, charts._Cv.__init__, charts._framed
        spy = self

        def init(cv, *a, **k):
            init0(cv, *a, **k)
            cv.ty._spy_cv = weakref.ref(cv)

        def draw(ty, d, x, y, s, u, fill, *a, **k):
            ref = getattr(ty, "_spy_cv", None)
            cv = ref() if ref else None
            if cv is None or getattr(d, "im", None) is None or d.im is not cv.img.im or not str(s or "").strip():
                return draw0(ty, d, x, y, s, u, fill, *a, **k)
            box = spy.ink_box(ty, x, y, s, u, *a, **k)
            bg = None
            if box:
                cb = (max(0, box[0]), max(0, box[1]), min(cv.img.width, box[2]), min(cv.img.height, box[3]))
                if cb[2] > cb[0] and cb[3] > cb[1]:
                    cols = cv.img.crop(cb).convert("RGB").getcolors(1 << 20)
                    bg = max(cols)[1] if cols else None
            w = draw0(ty, d, x, y, s, u, fill, *a, **k)
            is_own = bool(own and own.get())
            spy.recs.setdefault(id(cv), []).append({"s": str(s), "u": u, "x": x, "y": y, "box": box, "bg": bg, "fill": fill,
                                                    "own": is_own, "font": k.get("font", a[0] if a else "sans")})
            if spy.mirror and not is_own:
                m = spy.masks.get(id(cv))
                if m is None:
                    m = spy.masks[id(cv)] = Image.new("L", cv.img.size, 0)
                draw0(ty, ImageDraw.Draw(m), x, y, s, u, 255, *a, **k)
            return w

        def framed(cv, *a, **k):
            spy.final = cv
            return framed0(cv, *a, **k)
        charts._Type.draw, charts._Cv.__init__, charts._framed = draw, init, framed
        try:
            yield self
        finally:
            charts._Type.draw, charts._Cv.__init__, charts._framed = draw0, init0, framed0

    @staticmethod
    def ink_box(ty, x, y, s, u, font="sans", weight=400, anchor="l", ls=0):
        from seamstress import charts
        s = str(s or "")
        w = ty.width(s, u, font, weight, ls)
        px = (x - (w if anchor == "r" else w / 2 if anchor == "m" else 0)) * ty.k
        base = (y + u * charts.REPORT_FONTS["ink"]["display" if font == "display" else "num" if font == "num" else "sans"]) * ty.k
        box = None
        for f, t, _r in ty.runs(s, u, font, weight):
            parts = list(t) if ls else [t]
            for p in parts:
                try:
                    b = f.getbbox(p, anchor="ls")
                except Exception:
                    b = None
                if b and b[2] > b[0]:
                    bb = (px + b[0], base + b[1], px + b[2], base + b[3])
                    box = bb if box is None else (min(box[0], bb[0]), min(box[1], bb[1]), max(box[2], bb[2]), max(box[3], bb[3]))
                px += f.getlength(p) + (ls * ty.k if ls else 0)
        return tuple(math.floor(v) if i < 2 else math.ceil(v) for i, v in enumerate(box)) if box else None

    def records(self, cv=None):
        cv = cv or self.final
        return self.recs.get(id(cv), []) if cv is not None else []


def _eff(fill, bg):
    if isinstance(fill, int):
        return None
    if isinstance(fill, str):
        from PIL import ImageColor
        fill = ImageColor.getrgb(fill)
    if len(fill) == 4 and bg is not None:
        a = fill[3] / 255
        return tuple(round(fill[i] * a + bg[i] * (1 - a)) for i in range(3))
    return tuple(fill[:3])


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.lines: list = []

    def emit(self, rec):
        self.lines.append(rec.getMessage()[:200])


@contextlib.contextmanager
def grab():
    g = _Grab()
    lg = logging.getLogger("seamstress")
    lg.addHandler(g)
    try:
        yield g.lines
    finally:
        lg.removeHandler(g)


def max_h(case) -> float:
    from seamstress import charts
    kw = case["kw"]
    wide = kw.get("layout", "wide") != "tall"
    S = charts.S
    return (S["wide"] if wide else S["card"])["dims"]["max_h"] if kw.get("dims") else (S["wide"]["max_h"] if wide else S["card"]["max_h"])


def check(seed: int, l5: dict | None = None, save_dir: str | None = None, clearance: bool = True) -> dict:
    """一组随机数据（种子）的全部不变量。→ {"seed", "fails": [..], "desc", "layers", "sec", ...}。"""
    import hof_fuzz as F
    # 四组里一组用变体 B（George 12-21 定为钻石的默认；这个分支上默认还是 A）
    return check_case(F.build(seed), seed, l5, save_dir, clearance, own_row="B" if seed % 4 == 3 else None)


def check_case(case: dict, seed, l5: dict | None = None, save_dir: str | None = None, clearance: bool = True,
               tier_live: bool = False, own_row: str | None = None) -> dict:
    """同上，数据直接给（对抗清单用：hof_fuzz.build 的同一种结构）。"""
    import hof_fuzz as F
    from PIL import Image, ImageChops, ImageFilter
    from seamstress import charts, postgame as P, report_diamond as RD
    from seamstress.report_diamond import core
    import test_gif_lean as GL
    t0 = time.perf_counter()
    fails: list = []
    out = {"seed": seed, "desc": case["desc"], "fails": fails}
    old, old_row = RD.ENABLED, RD.OWN_ROW
    keep = core.KEEP.set(False)
    if own_row:
        RD.OWN_ROW = own_row
        out["own_row"] = own_row
    try:
        # D：开关关着（PNG + spies）
        RD.ENABLED = False
        with grab() as w_off, Spy().on() as sd:
            off_png, off_info = F.render(case, motion="")
        off_recs = sd.records()
        # A：开关打开（PNG + spies）
        RD.ENABLED = True
        with grab() as w_on, Spy().on() as sa:
            on_png, on_info = F.render(case, motion="")
        cv = sa.final
        kw = case["kw"]
        in_scope = bool(kw.get("dims")) and kw.get("me_mark", True) is False and kw.get("layout", "wide") != "tall" \
            and kw.get("mark", True) and (case["head"] or {}).get("profile") != "arena"
        titled = any(r.get("fame") in RD.CANVAS or r.get("fame") in RD.PLATINUM for r in case["rows"])
        layered = bool(cv is not None and (getattr(cv, "diamond_layers", False) or getattr(cv, "plat", None)
                                           or any("deco" in s or "own" in s for s in getattr(cv, "row_slots", []) or [])))
        layered = layered or (in_scope and titled)        # 铂金基座的胶囊冲孔画在任何一行的胶囊上，画布上不留记号
        out["scope"] = {"in": in_scope, "titled": titled}
        out["layers"] = {"diamond": bool(getattr(cv, "diamond_layers", False)), "plat": bool(getattr(cv, "plat", None)),
                         "deco": sum(1 for s in getattr(cv, "row_slots", []) or [] if "deco" in s),
                         "state": on_info.get("diamond_state")}
        # ok
        if off_png and not on_png:
            fails.append("ok:png_none")
        if on_png and len(on_png) > P.IMG_MAX:
            fails.append(f"size:png {len(on_png)}")
        if on_png:
            im_on = Image.open(io.BytesIO(on_png))
            if off_png:
                im_off = Image.open(io.BytesIO(off_png))
                if im_on.size[0] != im_off.size[0]:
                    fails.append(f"dims:width {im_on.size[0]} != {im_off.size[0]}")
            if im_on.size[1] > max_h(case) * charts.SCALE + 1:
                fails.append(f"dims:height {im_on.size[1]} > {max_h(case)}u")
            if not in_scope and on_png != off_png:
                fails.append("scope:out_of_scope_layout_differs")      # 竖版 / 本机小窗 / 斗魂 / 老横版：开着也必须 = 关着
            elif not layered and off_png and on_png != off_png:
                fails.append("same:no_layer_but_bytes_differ")
            # text_in
            if cv is not None:
                W, Hh = cv.img.size
                outside = [r["s"][:20] for r in sa.records() if r["box"] and (r["box"][0] < -1 or r["box"][1] < -1 or r["box"][2] > W + 1
                                                                           or r["box"][3] > Hh + 1)]
                if outside:
                    off_out = {r["s"][:20] for r in off_recs if r["box"] and sd.final is not None and (
                        r["box"][0] < -1 or r["box"][1] < -1 or r["box"][2] > sd.final.img.width + 1 or r["box"][3] > sd.final.img.height + 1)}
                    new = [s for s in outside if s not in off_out]
                    if new:
                        fails.append(f"text_in:{new[:4]}")
                    else:
                        out["text_out_also_off"] = outside[:4]
                # contrast
                ref: dict = {}
                for r in off_recs:
                    e = _eff(r["fill"], r["bg"])
                    if e is not None and r["bg"] is not None:
                        k = (r["s"], round(r["u"], 2))
                        ref[k] = min(ref.get(k, 99), contrast(e, r["bg"]))
                low = []
                for r in sa.records():
                    e = _eff(r["fill"], r["bg"])
                    if e is None or r["bg"] is None or r["own"]:
                        continue
                    c = contrast(e, r["bg"])
                    if c < CONTRAST_MIN and c < ref.get((r["s"], round(r["u"], 2)), 99) - .05:
                        low.append((r["s"][:16], round(c, 2), round(ref.get((r["s"], round(r["u"], 2)), 0), 2), r["bg"], e))
                if low:
                    fails.append(f"contrast:{low[:3]}")
                out["min_contrast"] = round(min((contrast(_eff(r["fill"], r["bg"]), r["bg"]) for r in sa.records()
                                                 if _eff(r["fill"], r["bg"]) is not None and r["bg"] is not None and not r["own"]),
                                                default=99), 2)
            # clear
            if clearance and layered and cv is not None and sa.masks.get(id(cv)) is not None:
                tok = core.PROBE.set("bare")
                try:
                    with Spy(mirror=False).on() as sb:
                        F.render(case, motion="")
                finally:
                    core.PROBE.reset(tok)
                if sb.final is None or sb.final.img.size != cv.img.size:
                    out["clear_skipped"] = "bare canvas size differs"
                else:
                    A, B = cv.img.convert("RGB"), sb.final.img.convert("RGB")
                    orn = ImageChops.difference(A, B).convert("L").point(lambda v: 255 if v > 2 else 0)
                    T = sa.masks[id(cv)].crop((0, 0) + A.size).point(lambda v: 255 if v > 40 else 0)
                    k = round(cv.k)
                    grown = T.filter(ImageFilter.BoxBlur(round(CLEAR_U * k))).point(lambda v: 255 if v else 0)
                    hit = ImageChops.multiply(orn, grown)
                    n = hit.histogram()[255]
                    out["clear_px"] = n
                    if n:
                        fails.append(f"clear:{n}px within {CLEAR_U}u bbox={hit.getbbox()}")
                        if save_dir:
                            os.makedirs(save_dir, exist_ok=True)
                            Image.merge("RGB", (hit, T, orn)).save(os.path.join(save_dir, "ornament.png"))
        # C：开关打开，线上的动图
        with grab() as w_mo:
            mpng, minfo = F.render(case)
        mov = minfo.get("motion")
        kind = case["kw"].get("motion")
        out["motion"] = {"kind": kind, "len": len(mov or b""), "gif": minfo.get("gif"), "dropped": minfo.get("diamond")}
        if mpng and len(mpng) > P.IMG_MAX:
            fails.append(f"size:png(motion) {len(mpng)}")
        if mov and len(mov) > P.IMG_MAX:
            fails.append(f"size:motion {len(mov)}")
        if off_png and not mpng:
            fails.append("ok:png_none_with_motion")
        if mov and kind == "gif":
            try:
                g = GL.parse(mov)
                pw, ph = Image.open(io.BytesIO(mpng)).size
                if (g["w"], g["h"]) not in ((pw, ph), (round(pw * 2 / 3), round(ph * 2 / 3))):
                    fails.append(f"gif:size {(g['w'], g['h'])} vs png {(pw, ph)}")
                if minfo.get("diamond") != "dropped" and getattr(cv, "diamond_layers", False) and charts.GIF_LEAN:
                    if any(f["lct"] or f["interlace"] for f in g["frames"][1:]):
                        fails.append("gif:lean writer frame has local table / interlace")
                out["motion"]["frames"] = len(g["frames"])
            except AssertionError as e:
                fails.append(f"gif:parse {e}")
        elif mov:
            try:
                Image.open(io.BytesIO(mov)).seek(0)
            except Exception as e:
                fails.append(f"webp:{e}")
        if tier_live and kind == "gif":                      # 没有 L5 的结果：这里现出一张开关关着的动图来比档
            RD.ENABLED = False
            p0, i0 = F.render(case)
            RD.ENABLED = True
            l5 = {seed: {"mov": i0.get("motion"), "info": {"gif": i0.get("gif")}}}
        if l5 is not None and seed in l5 and kind == "gif":
            ref = l5[seed]
            rg = (ref.get("info") or {}).get("gif")
            if ref.get("mov") and not mov:
                fails.append("tier:off has motion, on has none")
            elif rg and minfo.get("gif") and minfo["gif"].get("plan", 0) > rg.get("plan", 0):
                fails.append(f"tier:on plan {minfo['gif']['plan']} > off plan {rg['plan']}")
            out["off_plan"] = (rg or {}).get("plan")
        # warn
        new = [x for x in set(w_on) | set(w_mo) if x not in set(w_off) and "出错" in x]
        if new:
            fails.append(f"warn:{sorted(new)[:3]}")
        if fails and save_dir:
            os.makedirs(save_dir, exist_ok=True)
            for name, data in (("on.png", on_png), ("off.png", off_png), ("on_motion." + (kind or "x"), mov), ("on_motion.png", mpng)):
                if data:
                    open(os.path.join(save_dir, name), "wb").write(data)
            json.dump({"seed": seed, "fails": fails, "desc": case["desc"], "warn_on": w_on + w_mo, "warn_off": w_off},
                      open(os.path.join(save_dir, "fail.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    finally:
        RD.ENABLED, RD.OWN_ROW = old, old_row
        core.KEEP.reset(keep)
    out["sec"] = round(time.perf_counter() - t0, 2)
    return out


def load_l5(path: str | None) -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(path, "a-*.jsonl"))) if path else []:
        with open(p, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i:
                    r = json.loads(line)
                    out[r["seed"]] = r
    return out


def worker(a) -> None:
    import gc
    l5 = load_l5(a.l5)
    with open(a.out, "w", encoding="utf-8") as f:
        for s in a.seeds:
            try:
                r = check(s, l5, os.path.join(a.log, "fail", str(s)))
            except Exception as e:
                import traceback
                r = {"seed": s, "fails": [f"exception:{type(e).__name__}: {e}"], "tb": traceback.format_exc()[-2000:]}
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            f.flush()
            gc.collect()


def run(a) -> None:
    os.makedirs(a.log, exist_ok=True)
    seeds = list(range(a.seed0, a.seed0 + a.n))
    if a.seed_list:
        seeds = [int(x) for x in open(a.seed_list).read().split()]
    t0 = time.time()
    procs, outs = [], []
    for j in range(a.jobs):
        out = os.path.join(a.log, f"w{j}.jsonl")
        outs.append(out)
        cmd = [sys.executable, os.path.abspath(__file__), "--worker", "--out", out, "--log", a.log, "--seeds"] + [str(s) for s in seeds[j::a.jobs]]
        if a.l5:
            cmd += ["--l5", a.l5]
        procs.append(subprocess.Popen(cmd, cwd="/tmp", env=dict(os.environ, PYTHONHASHSEED="0")))
    codes = [p.wait() for p in procs]
    rows = []
    for o in outs:
        with open(o, encoding="utf-8") as f:
            rows += [json.loads(x) for x in f]
    rows.sort(key=lambda r: r["seed"])
    failed = [r for r in rows if r["fails"]]
    kinds: dict = {}
    for r in failed:
        for x in r["fails"]:
            kinds[x.split(":")[0]] = kinds.get(x.split(":")[0], 0) + 1
    lay = {"diamond": sum(1 for r in rows if (r.get("layers") or {}).get("diamond")),
           "plat": sum(1 for r in rows if (r.get("layers") or {}).get("plat")),
           "deco_rows": sum((r.get("layers") or {}).get("deco", 0) for r in rows),
           "dropped": sum(1 for r in rows if (r.get("motion") or {}).get("dropped") == "dropped"),
           "states": {}}
    for r in rows:
        st = (r.get("layers") or {}).get("state")
        if st:
            lay["states"][st] = lay["states"].get(st, 0) + 1
    gif_lens = sorted((r.get("motion") or {}).get("len", 0) for r in rows)
    summ = {"n": len(seeds), "seeds": a.seed_list or f"range({a.seed0}, {a.seed0 + a.n})", "checked": len(rows), "passed": len(rows) - len(failed),
            "failed": len(failed), "by_kind": kinds, "layers": lay, "worker_exit": codes, "wall_s": round(time.time() - t0, 1),
            "motion_max": gif_lens[-1] if gif_lens else None,
            "min_contrast_seen": min((r.get("min_contrast", 99) for r in rows), default=None),
            "clear_measured": sum(1 for r in rows if "clear_px" in r), "clear_skipped": sum(1 for r in rows if "clear_skipped" in r),
            "text_out_also_off": sum(1 for r in rows if r.get("text_out_also_off")),
            "fail_list": [{"seed": r["seed"], "fails": r["fails"], "desc": r.get("desc")} for r in failed[:200]]}
    with open(os.path.join(a.log, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summ, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps({k: v for k, v in summ.items() if k != "fail_list"}, ensure_ascii=False, default=str))
    sys.exit(1 if failed or any(codes) else 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worker", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--seeds", nargs="+", type=int)
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--seed0", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--log", default="/tmp/p3hard-logs/l3")
    ap.add_argument("--l5")
    ap.add_argument("--seed-list", help="只跑这些种子（一行一个；补跑用）")
    a = ap.parse_args()
    (worker if a.worker else run)(a)


if __name__ == "__main__":
    main()
