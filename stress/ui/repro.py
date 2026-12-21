#!/usr/bin/env python3
"""压力测试找到的问题：每条一个最短复现（确定性，不靠随机）。python stress/ui/repro.py [--ui-dir DIR]
每条打印 期望 / 实际 / 是否复现，截图存 /tmp/stress-ui/repro-*.png。不改产品代码。"""
from __future__ import annotations

import argparse
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stress_ui as S  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = "/tmp/stress-ui"
PH = "() => { const e = document.querySelector('.ph>span:last-child'); return [e.textContent, e.scrollWidth, e.clientWidth]; }"
CHIPS = "() => [...document.querySelectorAll('.m[data-id=dmg] .c')].map(c => [c.textContent, c.scrollWidth, c.clientWidth])"
ACT = "() => { const a = document.activeElement; return a === document.body ? 'body' : a.className + (a.disabled ? ' (disabled)' : ''); }"


class H:
    kind = "bets"


def bets(b, port, v, vp=(304, 368)):
    h = H()
    h.browser, h.port, h.viewport, h.kind = b, port, vp, "bets"
    return S.Session(h, {"a": "open", "view": v})


def tab_to(s, sel, limit=30):
    for _ in range(limit):
        s.p.keyboard.press("Tab")
        if s.p.evaluate("sel => document.activeElement.matches(sel)", sel):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ui-dir", default=os.path.join(S.ROOT, "seamstress", "ui"))
    a = ap.parse_args()
    srv, port = S.serve(a.ui_dir)
    res = []
    with sync_playwright() as pw:
        b = S.mini_env.launch(pw)

        # R1 余额不足 300（含 0）、还没押：第 4 个筹码「借 + 上限 300」被截（en / es / ja / ko）
        for lang in S.LANGS:
            v = S.bets_base(lang, "ink", "off")
            v["balance"] = v["avail"] = 0
            s = bets(b, port, v)
            s.p.wait_for_timeout(300)
            c = s.p.evaluate(CHIPS)[3]
            bad = c[1] > c[2] + 1
            if bad and lang == "en":
                s.p.screenshot(path=f"{OUT}/repro-R1-bal0-{lang}.png")
            res.append(("R1 余额 0 第 4 筹码截断", lang, "不截断", f"{c[0]!r} scrollWidth {c[1]} > clientWidth {c[2]}" if bad else "OK", bad))
            s.close()

        # R2 头条阶段文字被省略号截：开局收口（closing=lock 且 bet_state=locked）和「预览位置」，默认余额 1,240
        for lang in S.LANGS:
            v = S.bets_base(lang, "ink", "full")
            s = bets(b, port, v)
            s.p.wait_for_timeout(700)
            lv = copy.deepcopy(v)
            lv.update(phase="game", locked=True, state="locked", can_bet=False, closing="lock")
            s.p.evaluate("v => window.miniClose('lock', v)", lv)
            s.p.wait_for_timeout(400)                           # 收口动画中途（整段 --d-edge 700 + 淡出 220，文字一直可见）
            t = s.p.evaluate(PH)
            bad = t[1] > t[2] + 1
            if bad:
                s.p.screenshot(path=f"{OUT}/repro-R2-lock-{lang}.png")
            res.append(("R2a 开局收口头条截断", lang, "不截断", f"{t[0]!r} {t[1]}>{t[2]}" if bad else "OK", bad))
            s.close()
            pv = S.bets_base(lang, "ink", "off")
            pv.update(phase="preview", can_bet=False)
            s = bets(b, port, pv)
            s.p.wait_for_timeout(300)
            t = s.p.evaluate(PH)
            bad = t[1] > t[2] + 1
            if bad and lang == "en":
                s.p.screenshot(path=f"{OUT}/repro-R2-preview-{lang}.png")
            res.append(("R2b 预览位置头条截断", lang, "不截断", f"{t[0]!r} {t[1]}>{t[2]}" if bad else "OK", bad))
            s.close()

        # R3 后端推来负数撤回剩余时间（契约外：bets_mini.view 里 max(0, …) 夹过）→ animate() 抛 TypeError，渲染半途中断
        v = S.bets_base("zh", "ink", "full")
        s = bets(b, port, v)
        s.p.wait_for_timeout(700)
        v2 = copy.deepcopy(v)
        v2["markets"][0]["pending"] = {"add": 50, "id": 1, "borrow": False}
        v2["left"] = {"dmg": -500}
        v2["markets"][1]["pool"] = 4321
        err = ""
        try:
            s.p.evaluate("v => window.miniPush(v)", v2)
        except Exception as e:
            err = str(e).splitlines()[0]
        pool = s.p.evaluate("() => document.querySelector('.m[data-id=tank] .pool').textContent")
        res.append(("R3 负数 left → TypeError", "zh", "不抛错、线按 0 处理", f"{err[:110]} | render 半途中断：同一次推送里 tank 奖池应为 4,321，页面仍是 {pool!r}" if err else "OK", bool(err)))
        s.close()

        # R4 键盘焦点在筹码上，后端推「锁盘 / 已开局」→ 筹码全部 disabled → 焦点掉到 body
        v = S.bets_base("zh", "ink", "off")
        s = bets(b, port, v)
        s.p.wait_for_timeout(300)
        tab_to(s, ".m[data-id=dmg] .c")
        before = s.p.evaluate(ACT)
        lv = copy.deepcopy(v)
        lv.update(phase="cs", locked=True, state="locked", can_bet=False)
        s.p.evaluate("v => window.miniPush(v)", lv)
        after = s.p.evaluate(ACT)
        res.append(("R4 锁盘推送后焦点丢失", "zh", "焦点留在面板里（例如移到「完整页面」或收起按钮）", f"{before} → {after}", after == "body" or "disabled" in after))
        s.close()

        # R5 键盘焦点在底栏「完整页面」上，后端推状态（作废 / 离线 / 换局）→ 底栏 innerHTML 重建 → 焦点掉到 body
        v = S.bets_base("zh", "ink", "off")
        s = bets(b, port, v)
        s.p.wait_for_timeout(300)
        tab_to(s, ".lk")
        before = s.p.evaluate(ACT)
        ov = copy.deepcopy(v)
        ov.update(phase="offline", state="closed", reason="offline", can_bet=False)
        s.p.evaluate("v => window.miniPush(v)", ov)
        after = s.p.evaluate(ACT)
        res.append(("R5 底栏重建后焦点丢失", "zh", "焦点不丢", f"{before} → {after}", after == "body"))
        s.close()

        # R6 键盘借币：余额 30，Tab 到 50 筹码 Enter → 借币确认（焦点自动到「借」）→ Enter → 焦点掉到 body
        v = S.bets_base("zh", "ink", "off")
        v["balance"] = v["avail"] = 30
        s = bets(b, port, v)
        s.p.wait_for_timeout(300)
        tab_to(s, ".m[data-id=dmg] .c[data-i='1']")
        s.p.keyboard.press("Enter")
        s.p.wait_for_timeout(100)
        mid = s.p.evaluate(ACT)
        s.p.keyboard.press("Enter")
        s.p.wait_for_timeout(100)
        after = s.p.evaluate(ACT)
        res.append(("R6 键盘确认借币后焦点丢失", "zh", "焦点回到该盘口（如「撤回」筹码）", f"{mid} → {after}", after == "body"))
        s.close()

        # R7 最后一个盘口比 .mkts 高 2px（外框 1px 描边 ×2 没算进 304×368 = 40 + 3×96 + 40）
        v = S.bets_base("zh", "ink", "off")
        s = bets(b, port, v)
        s.p.wait_for_timeout(300)
        r = s.p.evaluate("() => [document.querySelector('.mkts').getBoundingClientRect().bottom, document.querySelector('.m[data-id=both]').getBoundingClientRect().bottom]")
        res.append(("R7 第三个盘口压进底栏 2px", "zh", ".m 底 ≤ .mkts 底", f".mkts 底 {r[0]} / .m 底 {r[1]}", r[1] > r[0] + .5))
        s.close()
        b.close()
    srv.shutdown()
    for name, lang, exp, act, bad in res:
        print(f"{'复现' if bad else '未复现'}\t{name}\t{lang}\t期望：{exp}\t实际：{act}")


if __name__ == "__main__":
    main()
