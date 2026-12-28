"""R-004 P1：名人堂换称号的过场（equip_fx.js；PLAN §4.2 / §4.6 / §4.7 / §4.9）。

时长只用 Web Animations 的 getComputedTiming() 断言（不量真实时间）；收尾走共享时钟（__moManual / __moAdv）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_fame_ui as TF  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = TF.env

OWNED = ("hf_shears", "hf_couture", "hf_crowned", "hf_thimble", "hf_basting")
# 当前称号位里正在跑的过场：动画数、快照数、EQUIP 忙不忙
STATE = """() => ({run: document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.target && a.effect.target.closest
    && a.effect.target.closest('.fm-dw')).length, ghosts: document.querySelectorAll('.eq-ghost').length, busy: EQUIP.busy()})"""
TIMING = """(sel) => { const out = []; for (const a of document.getAnimations()) { const t = a.effect && a.effect.target; if (!t || !t.closest || !t.closest(sel) || a instanceof CSSTransition || a instanceof CSSAnimation) continue;
    const ct = a.effect.getComputedTiming(), props = new Set(); a.effect.getKeyframes().forEach(k => Object.keys(k).forEach(p => props.add(p)));
    ['offset', 'easing', 'composite', 'computedOffset'].forEach(p => props.delete(p));
    out.push({cls: t.className && t.className.baseVal == null ? t.className : '', end: ct.endTime, delay: ct.delay, dur: ct.duration, props: [...props]}); } return out; }"""


def page(env, motion="full", w=1280, h=800, equipped="hf_shears", fail=False, mode="side"):
    box = {}

    def equip(a):
        if fail:
            return {"ok": False, "error": "net"}
        box["P"].stub["fame_view"] = TF.fame_view(owned=OWNED, equipped=a["id"], unlock_all=True)
        return {"ok": True, "data": {"view": TF.fame_view(owned=OWNED, equipped=a["id"], unlock_all=True)["data"]}}
    b, port = env
    P = box["P"] = E.Page(b, port, None, w=w, h=h, motion=motion, stub=TF.stubs(fv=TF.fame_view(owned=OWNED, equipped=equipped, unlock_all=True), fame_equip=equip),
                          page="party", manual=True)
    P.p.wait_for_function("() => window.FAME && FAME._F.view && document.querySelector('#pt .fm-entry') && window.EQUIP")
    P.js("() => { localStorage.setItem('fm_pull_hint_side', '1'); localStorage.setItem('fm_pull_hint_page', '1'); }")
    P.js("() => FAME.openDrawer('owned')")
    P.adv(800)
    if mode == "page":                                                        # 整页的"已拥有"分段：卡片上有"穿上"
        P.js("() => { FAME._F.seg = 'owned'; FAME.setMode('page', {instant: true}); }")
    P.p.wait_for_function("() => !document.querySelector('.fm-dw').hidden")
    return P


def click_put(P, tid, where="side"):
    sel = f".fm-side .fm-mli[data-id={tid}] .fm-eqb" if where == "side" else f".fm-panel [data-id={tid}] .fm-buy .btn"
    P.js(f"() => document.querySelector('.fm-dw {sel}').click()")
    P.p.wait_for_function(f"() => FAME._F.view.equipped === '{tid}'")


def test_iron_put_on_is_one_eq_put_and_only_compositor_props(env):
    P = page(env)
    click_put(P, "hf_thimble")
    tm = P.js(TIMING, ".fm-side")
    assert tm, "没有过场"
    put = P.js("() => MO.D.eqPut")
    assert put == 200
    assert max(t["end"] for t in tm) <= put                                   # 全程 ≤ --d-eq-put
    rb = [t for t in tm if "clipPath" in t["props"]]
    assert rb and rb[0]["delay"] == P.js("() => MO.D.stagger") and rb[0]["end"] == put   # 新缎带 40ms 起，从左缝上
    assert all(set(t["props"]) <= {"transform", "opacity", "clipPath"} for t in tm), tm
    P.adv(put + 20)
    P.p.wait_for_timeout(260)
    assert P.js(STATE) == {"run": 0, "ghosts": 0, "busy": False}
    assert P.js("() => document.querySelector('.fm-side .fm-curb').dataset.id") == "hf_thimble"
    P.close()


def test_three_quick_switches_end_on_last_with_nothing_left(env):
    P = page(env)
    base = P.js("() => document.querySelector('.fm-side .fm-cur').querySelectorAll('*').length")
    for tid in ("hf_thimble", "hf_basting", "hf_crowned"):
        click_put(P, tid)
        P.adv(60)                                                             # 300ms 内连点 3 件
    P.adv(400)
    P.p.wait_for_timeout(260)
    assert P.js(STATE) == {"run": 0, "ghosts": 0, "busy": False}
    assert P.js("() => document.querySelector('.fm-side .fm-curb').dataset.id") == "hf_crowned"
    n = P.js("() => document.querySelector('.fm-side .fm-cur').querySelectorAll('*').length")
    assert abs(n - base) <= 2, (base, n)                                      # 槽内节点数回到基线（名字长短不同，缎带字可能多一个节点）
    P.close()


def test_take_off_fades_ribbon_and_slot_returns_to_chalk(env):
    P = page(env)
    P.js("() => document.querySelector('.fm-side .fm-cur [data-act=off]').click()")
    P.p.wait_for_function("() => FAME._F.view.equipped === ''")
    tm = P.js(TIMING, ".fm-side")
    fold = P.js("() => MO.D.fold")
    assert tm and all(t["end"] <= fold for t in tm) and all("clipPath" not in t["props"] for t in tm)
    assert P.js("() => document.querySelector('.fm-side .fm-cur').classList.contains('none')")
    P.adv(fold + 20)
    P.p.wait_for_timeout(200)
    assert P.js(STATE)["ghosts"] == 0
    P.close()


def test_lite_is_opacity_only_and_off_is_instant_with_live_text(env):
    P = page(env, motion="lite")
    click_put(P, "hf_thimble")
    tm = P.js(TIMING, ".fm-side")
    lite = P.js("() => MO.D.lite")
    assert tm and all(t["props"] == ["opacity"] and t["dur"] <= lite for t in tm), tm
    P.close()
    P = page(env, motion="off")
    click_put(P, "hf_thimble")
    assert P.js(TIMING, ".fm-side") == [] and P.js(STATE) == {"run": 0, "ghosts": 0, "busy": False}
    assert "峡谷新兵" in P.js("() => (document.querySelector('.eq-live') || {}).textContent || ''")
    P.close()


def test_failure_keeps_previous_title_without_leftovers(env):
    P = page(env, fail=True)
    P.js("() => document.querySelector('.fm-dw .fm-side .fm-mli[data-id=hf_thimble] .fm-eqb').click()")
    # 失败要等接口回包：按钮撤掉 aria-busy、抖一下（shake）。原来固定等 300ms 就查，CI runner 慢时回包晚到、抖动还在播（12-28 run:1）。
    # 先等失败真的处理完（按钮不再 busy），再等抖动收完（3 秒内必须收完，卡住 / 无限循环照样红），再查没有残留
    P.p.wait_for_function("() => !document.querySelector('.fm-dw .fm-side .fm-mli[data-id=hf_thimble] .fm-eqb').hasAttribute('aria-busy')", timeout=5000)
    P.p.wait_for_function("() => (" + STATE + ")().run === 0", timeout=3000)
    assert P.js("() => document.querySelector('.fm-side .fm-curb').dataset.id") == "hf_shears"
    assert P.js(STATE) == {"run": 0, "ghosts": 0, "busy": False}
    P.close()


def test_switching_layer_mid_job_jumps_to_final(env):
    P = page(env)
    click_put(P, "hf_thimble")
    assert P.js("() => EQUIP.busy()")
    P.js("() => FAME.setMode('page')")
    assert P.js(STATE)["busy"] is False and P.js(STATE)["ghosts"] == 0
    assert P.js("() => document.querySelector('.fm-panel .fm-pgrb').dataset.id") == "hf_thimble"   # 切过去的那一层是终态
    P.close()


def test_page_header_ribbon_is_clickable_and_hosts_put_on(env):
    P = page(env, mode="page")
    assert P.js("() => FAME._F.mode") == "page"
    b = P.js("""() => { const b = document.querySelector('.fm-panel .fm-pgcur'); const r = b.getBoundingClientRect();
        return {tag: b.tagName, label: b.getAttribute('aria-label'), title: b.title, h: r.height, id: b.querySelector('.fm-pgrb').dataset.id}; }""")
    assert b["tag"] == "BUTTON" and "当前称号" in b["label"] and b["title"] == b["label"] and b["h"] >= 24 and b["id"] == "hf_shears"
    click_put(P, "hf_thimble", where="page")
    tm = P.js(TIMING, ".fm-panel .fm-pgcur")
    assert any("clipPath" in t["props"] for t in tm)                         # 整页里穿上：过场演在页头小缎带上，不切回侧边栏
    assert P.js("() => FAME._F.mode") == "page"
    P.adv(300)
    P.js("() => document.querySelector('.fm-panel .fm-pgcur').click()")
    P.adv(600)
    P.p.wait_for_timeout(200)
    assert P.js("() => FAME._F.mode") == "side"
    P.close()


def test_pull_hint_waits_for_running_job(env):
    P = page(env, mode="page")
    P.js("() => localStorage.removeItem('fm_pull_hint_side')")
    click_put(P, "hf_thimble", where="page")
    P.js("() => FAME.setMode('side', {instant: true})")                      # 切层会先把过场跳到终态，提示随后才出
    assert P.js("() => EQUIP.busy()") is False
    assert P.js("() => localStorage.getItem('fm_pull_hint_side')") == "1"
    P.close()


def test_low_contrast_title_colors_are_lifted_to_3_to_1(env):
    P = page(env)
    got = P.js("""() => { const out = {}; for (const id of ['hf_spindle', 'hf_couture', 'hf_brocade']) {
        out[id] = FAME.tone(id).main; } return out; }""")
    bg = P.js("() => getComputedStyle(document.documentElement).getPropertyValue('--surface-1-solid').trim()")

    def lum(x):
        r, g, b = (int(x[i:i + 2], 16) / 255 for i in (1, 3, 5))
        f = lambda v: v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4  # noqa: E731
        return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)
    for tid, c in got.items():
        a, b = sorted([lum(c), lum(bg)])
        assert (b + .05) / (a + .05) >= 3, (tid, c)
    P.close()
