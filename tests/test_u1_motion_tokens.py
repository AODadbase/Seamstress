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
