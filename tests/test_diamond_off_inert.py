"""开关关着时，钻石层的代码对出图「不起作用」（PM 12-22）：charts / report_skin 里碰钻石层的那些函数，以及 report_diamond
包里的每一个函数，在开关关着时要么不被调用，要么只是问一句「开没开」、拿回一个空答案，要么调用前后画布逐字节相同。

和 test_hof_hardening 的「开关关着 = 包不在」（同一分支两个子进程逐字节比）互补：那一条比结果，这一条盯过程——
开关关着时谁被调了、调完画布动没动。量法本身有变异证明（故意让一个函数多画一个像素 / 多调一个函数，必须报出来）。"""
from __future__ import annotations

import collections
import hashlib
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "tools"), HERE, os.path.join(HERE, "..")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PIL = pytest.importorskip("PIL")

import hof_fuzz as F  # noqa: E402
from seamstress import charts, report_skin as RS, report_diamond as RD  # noqa: E402
from seamstress.report_diamond import core  # noqa: E402

SEEDS = range(900000, 900024)           # 24 组：五种版式、四种模式、带 / 不带各档称号都有（生成器的覆盖见 test_hof_hardening）

# charts / report_skin 里碰钻石层的函数（按名字；改名或新增时这张表要跟着改，test_watch_list_is_complete 守着）
CHARTS_HOOKS = ("_layers_off", "_skin_fallback", "_hero_row", "_hero_broken", "_row_hero", "_diamond_pkg", "_row_plan", "_row_under",
                "_rows_redo", "_row_mark", "_row_rewind", "_row_deco", "_diamond_release", "_diamond_finish", "_without_diamond",
                "_diamond_lock_guard")
# 函数体里提到 report_diamond、但本身是通用画法的大函数：它们里面碰钻石层的分支只经过上面这些钩子（或 cv 上由钩子挂的
# 属性）才会走到，包装钩子就盯住了；整个包装它们没有意义（每张卡都调，开关关着时也一定改画布）
GENERAL = {"_card_wide": "ground 出错的退路里 suspended()（skin_fallback 之后）", "_rows_rift": "行底构造 / 行装饰走 _row_under / _row_deco",
           "radar_stack": "雷达记号走 cv.radar_mark（只有钻石 ground 挂）", "_gif_encode": "钻石瞬间走 cv.sig（只有 finish 挂）"}
SKIN_HOOKS = ("_pilot", "_base")


def _no(v):
    return not v


# 开关关着时允许被调用的，以及每次调用必须满足什么：
#   "ask"    只是问一句，返回值必须是假（False / 空表）
#   "any"    不碰画布、返回值不影响画法（包本身 / 逐行迭代器）
#   "canvas" 第一个参数是画布：调用前后画布逐字节相同
ALLOWED = {
    "charts._diamond_pkg": "any",
    "charts._rows_redo": "any",
    "charts._row_plan": "ask",
    "charts._diamond_release": "canvas",
    "charts._diamond_lock_guard": "any",                 # render_card 的收尾：只看一眼这条线程拿没拿着宗师画布锁（关着时永远没拿）
    "report_skin._pilot": "ask",
    "report_skin._base": "ask",
    "report_diamond.enabled": "ask",
    "report_diamond.row_plan": "ask",
}


def _digest(cv) -> str:
    img = getattr(cv, "img", None)
    return hashlib.sha256(img.tobytes()).hexdigest() if img is not None else "-"


def _targets():
    """[(模块, 函数名, 记账用的名字)]：charts / report_skin 的钩子 + report_diamond 包（__init__ 和 core）里定义的每一个函数。"""
    out = [(charts, n, "charts." + n) for n in CHARTS_HOOKS] + [(RS, n, "report_skin." + n) for n in SKIN_HOOKS]
    for mod, tag in ((RD, "report_diamond"), (core, "report_diamond.core")):
        for n, v in sorted(vars(mod).items()):
            if isinstance(v, types.FunctionType) and v.__module__ == mod.__name__:
                out.append((mod, n, f"{tag}.{n}"))
    return out


def audit(seeds, mp) -> tuple:
    """开关关着出这几组卡，→ (每个函数被调了几次, 违规清单)。mp = pytest 的 MonkeyPatch（装上的包装在用例结束时拆掉）。"""
    calls: collections.Counter = collections.Counter()
    bad: list = []
    for mod, name, tag in _targets():
        fn = getattr(mod, name)
        rule = ALLOWED.get(tag)

        def wrapped(*a, _fn=fn, _tag=tag, _rule=rule, **k):
            calls[_tag] += 1
            if _rule is None:
                bad.append(f"{_tag}：开关关着时不该被调用")
                return _fn(*a, **k)
            if _rule == "canvas":
                before = _digest(a[0])
                out = _fn(*a, **k)
                if _digest(a[0]) != before:
                    bad.append(f"{_tag}：开关关着时改了画布")
                return out
            out = _fn(*a, **k)
            if _rule == "ask" and not _no(out):
                bad.append(f"{_tag}：开关关着时回答了 {out!r}（应当是假 / 空）")
            return out
        mp.setattr(mod, name, wrapped)
    mp.setattr(RD, "ENABLED", False)
    for s in seeds:
        F.render(F.build(s))
    return calls, bad


def test_switch_off_hooks_are_inert(monkeypatch):
    calls, bad = audit(SEEDS, monkeypatch)
    assert not bad, sorted(set(bad))
    # 这组数据确实走到了钻石层的入口（不是因为一张带称号的卡都没出而「干净」）
    assert calls["report_skin._pilot"] > 0 and calls["charts._row_plan"] > 0 and calls["charts._diamond_release"] > 0, calls


def test_watch_list_is_complete():
    """charts 里名字带 diamond 的函数、以及调用了 report_diamond 的函数都在 CHARTS_HOOKS 里（新加一个钩子忘了登记 → 红）。"""
    import inspect
    missing = []
    for n, v in vars(charts).items():
        if not isinstance(v, types.FunctionType) or v.__module__ != charts.__name__:
            continue
        src = inspect.getsource(v)
        if ("diamond" in n or "report_diamond" in src.split('"""', 2)[-1]) and n not in CHARTS_HOOKS and n not in GENERAL:
            missing.append(n)
    assert not missing, missing


# ---------------------------------------------------------------- 量法的变异证明
def test_mutation_extra_pixel_is_caught(monkeypatch):
    """让 _diamond_release 在开关关着时多画一个像素：必须报「改了画布」。"""
    real = charts._diamond_release

    def leaky(cv):
        real(cv)
        cv.img.putpixel((1, 1), (255, 0, 0, 255))
    monkeypatch.setattr(charts, "_diamond_release", leaky)
    _, bad = audit(SEEDS[:4], monkeypatch)
    assert any("_diamond_release：开关关着时改了画布" in b for b in bad), bad


def test_mutation_unexpected_call_is_caught(monkeypatch):
    """让铂金基座的判断在开关关着时顺手调一次 report_diamond 的画法函数：必须报「不该被调用」。"""
    real = RS._pilot

    def chatty(tid):
        RD.legend_dim((0, 0, 0))
        return real(tid)
    monkeypatch.setattr(RS, "_pilot", chatty)
    _, bad = audit(SEEDS[:4], monkeypatch)
    assert any("report_diamond.legend_dim：开关关着时不该被调用" in b for b in bad), bad


def test_mutation_wrong_answer_is_caught(monkeypatch):
    """让 row_plan 在开关关着时回答「有一行要画装饰」：必须报出来。"""
    monkeypatch.setattr(RD, "row_plan", lambda rows: {id(rows[0]): "full"} if rows else {})
    _, bad = audit(SEEDS[:4], monkeypatch)
    assert any("charts._row_plan：开关关着时回答了" in b for b in bad), bad
