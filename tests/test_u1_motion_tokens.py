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


def test_earn_coin_in_place_on_frame_zero():
    """赚币第 0 帧币就在原位、看得见（原 Tester 重要 4 的意思；旧版断言的两道线 p.a / p.b 随四孔纽扣币删掉了，review nit 8）：
    full 档只有一段币的 transform 动画，首帧 transform 为 none，不动透明度、不用 fill:'backwards'（那会让第 0 帧取到别的值）。"""
    code = _code(open(os.path.join(UI, "coin.js"), encoding="utf-8").read())
    body = code[code.index("function earn("):code.index("function spend(")]
    anims = re.findall(r"p\.(\w+)\.animate\(\[\{([^}]*)\}", body)
    coin = [kf for who, kf in anims if who == "coin"]
    assert len(coin) == 1 and re.search(r"transform:\s*'none'", coin[0]), anims
    i = body.index("p.coin.animate(")
    call_src = body[i:body.index("));", i)]
    assert "opacity" not in call_src and "backwards" not in body


def test_spend_has_no_thread_strand():
    """R-007 PR B1：SS 币改成四孔纽扣币，不再有缠线，花币的"抽线"动画随之删除（原 gate U1 复审条件 1 的跨 0 检查不再适用）。
    花币只剩币下沉 + 数字滚动；不能再出现 dashoffset 动画或缠线零件。"""
    code = _code(open(os.path.join(UI, "coin.js"), encoding="utf-8").read())
    body = code[code.index("function spend("):]
    assert "strokeDashoffset" not in body and "JUMP" not in code


def test_whole_motion_js_and_nav_js_use_tokens():
    """gate U2 → U3 条件 1：mistRing 以外的旧动效（needle / sew / hoverIn / stitchCard / setupProgress / buttonSwitch /
    scissors / knot / fallBits；setupSongCut 随顶栏播放胶囊在 2.2.x 删除）和 nav.js 都不写字面毫秒、cubic-bezier、CSS 缓动关键字。
    例外只能是由 token 推出、写了注释的编排偏移（这些写成 D.x 的表达式，本扫描不会命中）。"""
    for name in ("motion.js", "nav.js", "shears.js"):                # WS1：启动画面的剪刀（shears.js）同样只读 token
        path = os.path.join(UI, name)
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
