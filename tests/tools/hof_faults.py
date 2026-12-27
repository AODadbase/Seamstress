"""L5 故障注入的清单和量法（tests/test_hof_hardening.py 用它；也能单独跑出一张结果表）：
    python tests/tools/hof_faults.py > /tmp/p3hard-logs/l5-faults.txt
每一项 = 让 report_diamond 的一个绘制入口抛异常，出同几张卡（钻石主人第一名 + 别的行带行装饰 + 铂金基座胶囊；铂金基座主人），
记下：出没出图、动图出没出、出来的图和「开关关着」（= main 的样子）是否逐字节相同、和「开关打开、没注入」是否相同、
日志里多了哪几条 warning。"""
from __future__ import annotations

import contextlib
import dataclasses
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..")):
    if os.path.abspath(p) not in sys.path:
        sys.path.insert(0, os.path.abspath(p))

import hof_identity as H  # noqa: E402
from seamstress import charts, report_diamond as RD, report_skin as RS  # noqa: E402
from seamstress.report_diamond import art, core, hf_couture, hf_dragon_robe, hf_twin_souls, platinum  # noqa: E402

DIAMOND = tuple(RD.CANVAS)
PLAT = tuple(RD.PLATINUM)
# 卡：(名字, 称号组合, 局)。称号组合按本队行序。
CARDS = {
    "dia_first": (["hf_couture", "hf_dragon_robe", "hf_red_thread", "hf_twin_souls", None], "win"),
    "twin_first": (["hf_twin_souls", "hf_twin_souls", "hf_lighthouse", None, "hf_couture"], "lose"),
    "dragon_first": (["hf_dragon_robe", None, "hf_couture", None, None], "win"),
    "plat_first": (["hf_red_thread", "hf_couture", "hf_lighthouse", None, None], "win"),
    "lamp_first": (["hf_lighthouse", None, "hf_dragon_robe", None, None], "lose"),
    "fleece_first": (["hf_fleece", "hf_couture", None, None, None], "win"),     # 宗师整卡（paint_ground / paint_canvas）
}


class Boom(RuntimeError):
    pass


def boom(*a, **k):
    raise Boom("注入的故障")


def late(fn):
    """先画完再抛（回滚要把已经画上去的退掉）。"""
    def f(*a, **k):
        fn(*a, **k)
        raise Boom("画完以后注入的故障")
    return f


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.lines: list = []

    def emit(self, rec):
        self.lines.append(rec.getMessage())


@contextlib.contextmanager
def grabbed():
    g = _Grab()
    lg = logging.getLogger("seamstress")
    lg.addHandler(g)
    try:
        yield g.lines
    finally:
        lg.removeHandler(g)


@contextlib.contextmanager
def switch(on: bool):
    old = RD.ENABLED
    RD.ENABLED = on
    try:
        yield
    finally:
        RD.ENABLED = old


REPS: dict = {}


def rep(name):
    if name not in REPS:
        REPS[name] = H.rift(3, True) if name == "win" else H.rift(5, False)
    return REPS[name]


def card(name: str, on: bool, motion: str = "gif"):
    fames, r = CARDS[name]
    with switch(on):
        png, info, _rows = H.render(rep(r), list(fames), "zh", motion)
    return png, info


# ---------------------------------------------------------------- 注入点
def _spec(table: dict, tid: str, field: str, fn):
    return lambda mp: mp.setitem(table, tid, dataclasses.replace(table[tid], **{field: fn(getattr(table[tid], field))}))


def _own(tid: str, field: str, fn):
    def go(mp):
        spec = RD.CANVAS[tid]
        mp.setitem(RD.CANVAS, tid, dataclasses.replace(spec, own=dataclasses.replace(spec.own, **{field: fn(getattr(spec.own, field))})))
    return go


def _attr(obj, name: str, fn):
    return lambda mp: mp.setattr(obj, name, fn(getattr(obj, name)))


def _patches_fail(build):
    """build 照常，但它返回的瞬间画法每一帧都抛（动图里「瞬间的某一帧画不出来」）。"""
    def b(*a, **k):
        p = build(*a, **k)
        return (lambda *x, **y: boom()) if p else p
    return b


def points() -> dict:
    """{注入点名字: (给 monkeypatch 的函数, 出哪几张卡)}。"""
    out = {}
    B = lambda f: boom          # noqa: E731
    L = late
    every = tuple(CARDS)
    # 包的入口（charts / report_skin 调的那一层）
    for name in ("ground", "canvas", "plaque", "row_hero", "under_box", "row_under", "row_deco", "capsule_motif", "capsule_punch",
                 "plat_frame", "finish", "row_plan", "punch_pad", "legend_dim", "release"):
        out[f"RD.{name}"] = (_attr(RD, name, B), every)
    # 每个钻石称号文件（hf_*.py）登记的每一个画法：先抛 / 画完再抛
    for tid in DIAMOND:
        cards = tuple(c for c in every if tid in CARDS[c][0])
        for field in ("hero", "under", "over", "header", "build", "row_under", "row_deco", "motif", "foot", "radar_mark", "lane",
                      "paint_ground", "paint_canvas"):
            if getattr(RD.CANVAS[tid], field) is None:
                continue
            out[f"{tid}.{field}"] = (_spec(RD.CANVAS, tid, field, B), cards)
            if field in ("under", "over", "header", "build", "row_under", "row_deco", "paint_ground", "paint_canvas"):
                out[f"{tid}.{field}+late"] = (_spec(RD.CANVAS, tid, field, L), cards)
        if RD.CANVAS[tid].own is not None:
            for field in ("geo", "under", "deco"):
                out[f"{tid}.own.{field}"] = (_own(tid, field, B), cards)
        out[f"{tid}.moment_frames"] = (_spec(RD.CANVAS, tid, "build", _patches_fail), cards)
    # 铂金基座（platinum.py）
    for tid in PLAT:
        cards = tuple(c for c in every if tid in CARDS[c][0])
        for field in ("punch", "frame", "lane"):
            if getattr(RD.PLATINUM[tid], field, None) is None:
                continue
            out[f"platinum.{tid}.{field}"] = (_spec(RD.PLATINUM, tid, field, B), cards)
            if field != "lane":
                out[f"platinum.{tid}.{field}+late"] = (_spec(RD.PLATINUM, tid, field, L), cards)
    # core.py / art.py 的主要入口（模块属性：调用方按 core.x / art.x 现查）
    for name in ("frame", "reframe", "moment", "state", "hero_geo", "name_big", "text_on", "band_box", "gif_keep", "note_under",
                 "row_stage", "redraw", "ground_base", "tokens" if hasattr(core, "tokens") else "metal"):
        out[f"core.{name}"] = (_attr(core, name, B), every)
    out["core.Layer.commit"] = (_attr(core.Layer, "commit", B), every)
    for name in ("plaque_shape", "star", "knot", "scales", "rope", "rope_long", "outline", "curl", "rock", "place"):
        out[f"art.{name}"] = (_attr(art, name, B), every)
    # report_skin 里给称号层的两个判断（出错时整张卡怎么走）
    out["RS._pilot"] = (_attr(RS, "_pilot", B), every)
    out["RS._base"] = (_attr(RS, "_base", B), every)
    return out


def run_point(name: str, apply, cards, ref: dict, motion: str = "gif") -> list:
    """→ [{card, png, motion, cat（off / on / other / none）, warn}]。ref[card] = {"off": (png, mov), "on": (png, mov)}。"""
    import pytest
    res = []
    for c in cards:
        mp = pytest.MonkeyPatch()
        try:
            apply(mp)
            with grabbed() as w:
                png, info = card(c, True, motion)
        finally:
            mp.undo()
        mov = info.get("motion")
        off, on = ref[c]["off"], ref[c]["on"]
        cat = "none" if not png else "off" if png == off[0] else "on" if png == on[0] else "other"
        mcat = "none" if not mov else "off" if mov == off[1] else "on" if mov == on[1] else "other"
        res.append({"card": c, "png": bool(png), "cat": cat, "mcat": mcat, "warn": [x[:80] for x in w],
                    "dropped": info.get("diamond"), "sig_error": (info.get("gif") or {}).get("sig_error")})
    return res


def refs(motion: str = "gif") -> dict:
    return {c: {k: (lambda p: (p[0], p[1].get("motion")))(card(c, k == "on", motion)) for k in ("off", "on")} for c in CARDS}


def audit(name: str, apply, c: str) -> dict:
    """注入故障以后出来的「部分退路」卡（不等于关着、也不等于没注入）：过 hof_brute.check_case 的不变量（字出画布、对比度、
    称号层离字 ≥ 1u、体积、动图结构）。退路的 warning 本来就该有，不算失败。"""
    import pytest
    import hof_adversarial as A
    import hof_brute as Bt
    fames, r = CARDS[c]
    mp = pytest.MonkeyPatch()
    try:
        apply(mp)
        case = A.case(fames, r)
        got = Bt.check_case(case, f"{name}@{c}", save_dir=os.path.join("/tmp/p3hard-logs/l5-audit", f"{name}@{c}"), tier_live=True)
    finally:
        mp.undo()
        RD.ENABLED = False
    return {"point": name, "card": c, "fails": [f for f in got["fails"] if not f.startswith("warn:")], "clear_px": got.get("clear_px"),
            "min_contrast": got.get("min_contrast")}


def audit_main(table: str) -> None:
    import json
    import re
    pts = points()
    todo = []
    for line in open(table, encoding="utf-8"):
        m = re.match(r"(\S+)\s+(\S+)\s+png=(\S+)\s+gif=(\S+)", line)
        if m and (m.group(3) == "other" or m.group(4) == "other"):
            todo.append((m.group(1), m.group(2)))
    bad = 0
    for name, c in todo:
        r = audit(name, pts[name][0], c)
        bad += bool(r["fails"])
        print(json.dumps(r, ensure_ascii=False, default=str), flush=True)
    print(json.dumps({"audited": len(todo), "with_fails": bad}))


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--audit":
    core.KEEP.set(False)
    audit_main(sys.argv[2])
elif __name__ == "__main__":
    core.KEEP.set(False)
    R = refs()
    for name, (apply, cards) in points().items():
        for r in run_point(name, apply, cards, R):
            print(f"{name:40s} {r['card']:13s} png={r['cat']:5s} gif={r['mcat']:5s} drop={r['dropped']} sigerr={r['sig_error']} "
                  f"warn={len(r['warn'])} {r['warn'][:2]}", flush=True)
