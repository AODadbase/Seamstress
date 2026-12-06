"""gate U1 Tester 重要 2：U1 的新动效（coin.js / badge.js / motion.js 的 mistRing）只读 MO.D / MO.EC，不写字面毫秒和缓动。
旧动效 #1–#8（motion.js 后半）登记到 U2，不在这里断言。"""
from __future__ import annotations

import os
import re

UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seamstress", "ui")
LIT_MS = re.compile(r"\b(?:duration|delay)\s*:\s*\d|setTimeout\([^)]*,\s*\d{2,}\s*\)|\|\|\s*\d{3,}\b")


def _code(src: str) -> str:
    return "\n".join(l.split("//")[0] for l in src.splitlines())


def _mist(src: str) -> str:
    i = src.index("MO.mistRing =")
    return src[i:src.index("\n});", i)]


def test_no_literal_easing_or_ms_in_u1_motion():
    for name in ("coin.js", "badge.js"):
        code = _code(open(os.path.join(UI, name), encoding="utf-8").read())
        assert "cubic-bezier" not in code, name
        assert not LIT_MS.findall(code), (name, LIT_MS.findall(code))
    mist = _code(_mist(open(os.path.join(UI, "motion.js"), encoding="utf-8").read()))
    assert "cubic-bezier" not in mist and not LIT_MS.findall(mist)


def test_mist_ring_has_no_solid_disc():
    mist = _mist(open(os.path.join(UI, "motion.js"), encoding="utf-8").read())
    grad = re.search(r"radial-gradient\(([^']+)\)", mist).group(1)
    assert grad.startswith("circle closest-side,transparent 0 ") and "var(--bg" not in grad   # 环内完全透明（Improver §4）


def test_earn_keeps_threads_visible_on_frame_zero():
    code = _code(open(os.path.join(UI, "coin.js"), encoding="utf-8").read())
    body = code[code.index("function earn("):code.index("function spend(")]
    assert "backwards" not in body and "p.a.animate" not in body and "p.b.animate" not in body   # Tester 重要 4


def test_spend_strand_never_crosses_zero_while_empty():
    """gate U1 复审条件 1：花币抽线时底股 dasharray "1 1"（周期 2），−1 与 +1 都是"抽空"，0 是"缝满"。
    抽空段到缝回之间，相邻关键帧从负跳到正时，偏移间隔必须 ≤ 一帧（JUMP），否则插值经过 0，线会整条闪回。"""
    import json
    import shutil
    import subprocess
    import pytest
    node = shutil.which("node")
    if not node:
        pytest.skip("node 不可用")
    src = open(os.path.join(UI, "coin.js"), encoding="utf-8").read()
    jump = float(re.search(r"const JUMP = ([\d.]+);", src).group(1))
    body = src[src.index("function spend("):]
    kf = body[body.index("ln.animate([") + len("ln.animate("):body.index("], {duration: tot", body.index("ln.animate(")) + 1]
    root = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
    tok = {k: float(re.search(r"--(?:d-)?%s:\s*([\d.]+)ms" % k, root).group(1)) for k in ("fold", "fast", "stagger", "base", "anticip")}
    js = """
const d = %s, JUMP = %s, ec = {exit: 'e', sew: 's'}, out = d.fold, back = d.fold + d.fast + d.stagger, tot = back + d.base;
const res = [0, d.anticip].map(dl => %s);
process.stdout.write(JSON.stringify(res));""" % (json.dumps(tok), jump, kf)
    res = json.loads(subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30, check=True).stdout)
    assert jump <= 1 / 60 / ((tok["fold"] + tok["fast"] + tok["stagger"] + tok["base"]) / 1000)   # 不超过一帧
    for frames in res:
        n = len(frames)
        offs = [f.get("offset", 0 if i == 0 else 1 if i == n - 1 else None) for i, f in enumerate(frames)]
        assert None not in offs
        for a, b, oa, ob in zip(frames, frames[1:], offs, offs[1:]):
            if a["strokeDashoffset"] * b["strokeDashoffset"] < 0:
                assert ob - oa <= jump + 1e-9, (frames, oa, ob)
                # Amendment 7 / gate U2 第 9 条：跨 0 的这一段是精确跳变，不留插值窗口
                assert a.get("easing") == "steps(1, end)", a
