"""gate U1 Tester 重要 2：U1 的新动效（coin.js / badge.js / motion.js 的 mistRing）只读 MO.D / MO.EC，不写字面毫秒和缓动。
Amendment 7 / gate U2 第 10 条（U3 第一个提交）：扫描扩大到整个 motion.js（旧动效 #1–#8）和 nav.js。"""
from __future__ import annotations

import os
import re

UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seamstress", "ui")
LIT_MS = re.compile(r"\b(?:duration|delay)\s*:\s*\d|setTimeout\([^)]*,\s*\d{2,}\s*\)|\|\|\s*\d{3,}\b")


def _code(src: str) -> str:
    return "\n".join(l.split("//")[0] for l in src.splitlines())


# 整文件扫描（motion.js / nav.js）：字面毫秒的各种写法、cubic-bezier、CSS 缓动关键字、非 token 的 JS 缓动
STRICT = {
    "tween/wait(N)": re.compile(r"\b(?:tween|wait)\(\s*\d"),
    "unpick(h, N)": re.compile(r"\bunpick\([^,()]+,\s*\d"),
    "duration/delay/dur: N": re.compile(r"\b(?:duration|delay|dur)\s*:\s*\d"),
    "setTimeout(.., N)": re.compile(r"setTimeout\([^;]*?,\s*(?!0\s*\))\d+\s*\)|\}\s*,\s*\d{2,}\s*\)"),
    "CSS time literal": re.compile(r"(?<![\w.#-])(?:\d+\.\d+|\.\d+|\d+)m?s\b"),
    "cubic-bezier": re.compile(r"cubic-bezier"),
    "CSS ease keyword": re.compile(r"(?<![\w.-])ease(?:-in-out|-in|-out)?(?![\w-])(?!\s*[:=(])"),
    "non-token JS easing": re.compile(r"\bE\.(?:oc|ic|ioc|ios)\b"),
}


def strict_hits(src: str) -> dict:
    code = _code(src)
    return {k: p.findall(code) for k, p in STRICT.items() if p.findall(code)}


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


def test_whole_motion_js_and_nav_js_use_tokens():
    """gate U2 → U3 条件 1：mistRing 以外的旧动效（needle / sew / hoverIn / stitchCard / setupProgress / buttonSwitch /
    scissors / knot / fallBits / setupSongCut）和 nav.js 都不写字面毫秒、cubic-bezier、CSS 缓动关键字。
    例外只能是由 token 推出、写了注释的编排偏移（这些写成 D.x 的表达式，本扫描不会命中）。"""
    for name in ("motion.js", "nav.js"):
        path = os.path.join(UI, name)
        if name == "nav.js" and not os.path.isfile(path):
            continue                    # nav.js 在 U3 的第 3 个提交里加入，那时去掉这一行
        assert os.path.isfile(path), name
        hits = strict_hits(open(path, encoding="utf-8").read())
        assert not hits, (name, hits)


def test_strict_scanner_catches_old_literals():
    bad = ("tween(160, k => 0, E.oc); wait(50); unpick(h, 240); x.animate(k, {duration: 520, easing: 'cubic-bezier(.3,.7,.4,1)'});"
           "setTimeout(() => { a(); }, 760); s = 'animation:moSnip .13s ease-in-out infinite alternate';")
    hits = strict_hits(bad)
    assert set(hits) == set(STRICT), hits
    ok = "await new Promise(r => setTimeout(r, 0)); tween(D.fast, k => 0, E.out); const ease = E.sew; o.ease; 'var(--d-cut) var(--ease-out)'"
    assert not strict_hits(ok)
