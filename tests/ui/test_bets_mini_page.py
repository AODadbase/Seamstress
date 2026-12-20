"""押注小窗页面（R-007 PR D1，seamstress/ui/bets_mini.html）的浏览器测试。CI（Windows / Mac）只跑这一个页面测试文件（PM RULING-prD1 第 8 条）。

/api/** 用桩并计数；/ui-tokens.css 走 app.ui_tokens_css()（和真程序同一份）。逐帧的用例用手动时钟（把动画暂停后统一设 currentTime）。
覆盖：9 个状态 × 三主题 × zh / en / es 不横向溢出、文字不截断、命中区 ≥ 32；两段文字不同时清晰（先退后进）；出比进短；off 档没有任何
> 0ms 的动画 / 过渡；空闲零循环；可见空闲 0 请求、收起后 0 请求；悬停停够 --d-fast 才问预览；按钮调对接口；「已锁定」只在 locked 时出现。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mini_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.shutdown()


def page(env, state="open", lang="zh", theme="ink", motion="full", **kw):
    b, port = env
    P = E.Page(b, port, E.view(state, lang, theme, motion), **kw)
    P.settle()
    return P


def tok(P, name):
    return P.p.evaluate("n => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(n))", name)


# ---------------------------------------------------------------- 版面：9 个状态不溢出、不截断、命中区够大
FIT_JS = """() => {
  const card = document.querySelector('#mini').getBoundingClientRect();
  const bad = [];
  if (document.documentElement.scrollWidth > 304 || document.documentElement.scrollHeight > 368) bad.push('page-scroll');
  for (const e of document.querySelectorAll('#mini *')) {
    const cs = getComputedStyle(e);
    if (cs.visibility === 'hidden' || cs.display === 'none' || !e.getClientRects().length) continue;
    if (e.closest('.sr') || e.closest('svg')) continue;
    if (parseFloat(cs.opacity) === 0) continue;
    const hasText = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!hasText) continue;
    const r = e.getBoundingClientRect();
    if (r.right > card.right - 1 + .5 || r.left < card.left) bad.push('out:' + e.className + ':' + e.textContent.slice(0, 30));
    if ((cs.overflow === 'hidden' || cs.textOverflow === 'ellipsis') && e.scrollWidth > e.clientWidth + 1) bad.push('cut:' + e.className + ':' + e.textContent.slice(0, 30));
    const box = e.closest('.m, .hd, .ft');
    if (box) { const b = box.getBoundingClientRect(); if (r.bottom > b.bottom + .5 && !e.closest('.ft')) bad.push('below:' + e.className + ':' + e.textContent.slice(0, 30)); }
  }
  return bad;
}"""
HIT_JS = """() => [...document.querySelectorAll('#mini button')].filter(b => b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden'
  && !b.hidden && !b.closest('.cmp')).map(b => { const r = b.getBoundingClientRect(); return [b.className, Math.round(r.width), Math.round(r.height)]; })
  .filter(([c, w, h]) => w < 32 || h < 32)"""


def show_state(env, st, lang, theme):
    pre = {"choose": "open", "borrow": "placed", "lost": "placed", "locked": "placed", "void": "open"}.get(st, st)
    api = {}
    if st == "borrow":
        api["bets_mini_stage"] = lambda a: {"borrow": E.BORROW, "view": E.view("borrow", lang, theme)}
    P = page(env, pre, lang, theme, api=api)
    if st == "choose":
        P.p.locator('.m[data-id="dmg"] .c').nth(3).hover()
        P.p.wait_for_function("() => document.querySelector('.m[data-id=\"dmg\"] .st span:last-child').textContent.includes('300')")
        P.settle()
    elif st == "borrow":
        P.push(E.view("borrow", lang, theme))
        P.p.locator('.m[data-id="tank"] .c').nth(1).click()
        P.p.wait_for_selector(".m.big")
        P.settle()
    elif st in ("lost", "locked", "void"):
        P.p.evaluate("v => window.miniClose(v.closing, v)", E.view(st, lang, theme))
        P.freeze()
        P.adv({"lost": 1500, "locked": 690, "void": 800}[st])
    return P


@pytest.mark.parametrize("lang,theme", [("zh", "ink"), ("en", "ink"), ("es", "ink"), ("ko", "ink"), ("ja", "ink"),
                                        ("zh", "blue-white"), ("en", "blue-white"), ("zh", ""), ("en", "")])
def test_nine_states_fit(env, lang, theme):
    problems = {}
    for st in E.STATES:
        P = show_state(env, st, lang, theme)
        bad = P.p.evaluate(FIT_JS)
        small = P.p.evaluate(HIT_JS)
        if bad or small:
            problems[st] = bad + [f"hit<32:{s}" for s in small]
        P.close()
    assert not problems, problems


def test_borrow_tag_and_chip_labels(env):
    P = page(env, "placed")
    labels = P.p.eval_on_selector_all('.m[data-id="dmg"] .c', "cs => cs.map(c => c.textContent)")
    assert labels == ["+10", "+50", "+100", "加满"]
    P.push(E.view("borrow"))
    tags = P.p.eval_on_selector_all('.m[data-id="tank"] .c i', "is => is.length")
    assert tags == 3                                       # 余额 30：50 / 100 / 满 300 要借，10 不用
    P.close()


# ---------------------------------------------------------------- 动效规则
def opac(P, sel):
    return P.p.evaluate("s => [...document.querySelectorAll(s)].map(e => +getComputedStyle(e).opacity)", sel)


def never_doubled(series):
    """series = [(old, new), ...]：从不同时 > .5；新的第一次 > .05 时旧的 < .5。"""
    first_in = next((o for o, n in series if n > .05), None)
    return all(not (o > .5 and n > .5) for o, n in series) and first_in is not None and first_in < .5


@pytest.mark.parametrize("motion", ["full", "lite"])
def test_status_swap_exit_before_enter(env, motion):
    P = page(env, "open", motion=motion)
    v = E.view("pending", motion=motion)
    P.push(v)
    P.freeze()
    sel = '.m[data-id="dmg"] .st span'
    seq = []
    for _ in range(40):
        o = opac(P, sel)
        if len(o) == 2:
            seq.append((o[0], o[1]))
        P.adv(16)
    assert seq and never_doubled(seq), seq
    P.close()


def test_header_swap_on_lock_and_exit_shorter_than_enter(env):
    P = page(env, "placed")
    P.p.evaluate("v => window.miniClose('lock', v)", E.view("locked"))
    P.freeze()
    seq = []
    for _ in range(30):
        o = opac(P, ".ph span")
        if len(o) == 2:
            seq.append((o[0], o[1]))
        P.adv(16)
    assert never_doubled(seq), seq
    P.finish()
    assert P.p.inner_text(".ph") == "已开局"                      # 中转没锁：不写「已锁定」（RULING-prD1 追加 C）
    enter = tok(P, "--d-enter-page-delay") + 3 * tok(P, "--stagger-card") + tok(P, "--d-enter-page")
    assert tok(P, "--d-base") < enter and tok(P, "--d-exit-bar") < tok(P, "--d-base")   # 出比进短（收起 220 < 出现 ≈ 506；换字 120 < 220）
    P.close()


def test_locked_text_only_when_really_locked(env):
    P = page(env, "placed")
    v = E.view("locked")
    v["locked"] = True
    P.p.evaluate("v => window.miniClose('lock', v)", v)
    P.freeze()
    P.adv(600)
    P.finish()
    assert P.p.inner_text(".ph") == "已开局 · 已锁定"
    P.close()


def test_off_has_no_animation_or_transition(env):
    P = page(env, "open", motion="off")
    P.push(E.view("pending", motion="off"))
    P.push(E.view("placed", motion="off"))
    P.p.evaluate("v => window.miniClose('lost', v)", E.view("lost", motion="off"))
    n = P.p.evaluate("""() => {
      const a = document.getAnimations().length;
      const t = [...document.querySelectorAll('*')].flatMap(e => [e, ':before', ':after'].map(x => x === e ? getComputedStyle(e) : getComputedStyle(e, x)))
        .filter(cs => cs.transitionDuration.split(',').some(d => parseFloat(d) > 0) || cs.animationDuration.split(',').some(d => parseFloat(d) > 0)).length;
      return [a, t];
    }""")
    assert n == [0, 0]
    assert P.p.evaluate("() => +getComputedStyle(document.querySelector('#mini')).opacity") == 1   # 有作废提示：off 也停 --d-toast 再收
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('#mini')).opacity === 0", timeout=4000)
    P.close()


def test_system_reduced_motion_makes_full_lite(env):
    b, port = env
    P = E.Page(b, port, E.view("open"), reduce=True)
    assert P.p.evaluate("() => window.__mini.level()") == "lite"
    P.close()


def test_idle_has_no_loops_and_no_requests(env):
    b, port = env
    P = E.Page(b, port, E.view("placed"))
    P.p.evaluate("() => { window.__raf = 0; const r = window.requestAnimationFrame; window.requestAnimationFrame = f => { window.__raf++; return r(f); }; }")
    P.settle()
    r0 = P.p.evaluate("() => window.__raf")
    P.p.wait_for_timeout(3000)
    assert P.p.evaluate("() => document.getAnimations().filter(a => a.playState === 'running').length") == 0
    assert P.p.evaluate("() => window.__raf") == r0
    assert [c[0] for c in P.calls] == ["bets_mini_state"]               # 可见空闲：只有加载时那一次
    P.p.evaluate("() => window.miniClose('user')")
    P.p.wait_for_timeout(1500)
    assert [c[0] for c in P.calls] == ["bets_mini_state"]               # 收起后：0 请求
    P.close()


def test_hover_asks_for_a_preview_only_after_dwelling(env):
    P = page(env, "open")
    c1, c2 = P.p.locator('.m[data-id="dmg"] .c').nth(0), P.p.locator('.m[data-id="tank"] .c').nth(2)
    c1.hover()
    c2.hover()                                                          # 扫过去：不问
    P.p.mouse.move(300, 360)
    P.p.wait_for_timeout(400)
    assert [c[0] for c in P.calls] == ["bets_mini_state"]
    c2.hover()
    P.p.wait_for_timeout(400)
    assert P.calls[-1] == ("bet_preview", {"market": "tank", "add": 100})
    assert "+47" in P.p.inner_text('.m[data-id="tank"] .st')
    P.close()


def test_buttons_call_the_right_apis(env):
    P = page(env, "open")
    P.v = E.view("pending")
    P.p.locator('.m[data-id="dmg"] .c').nth(1).click()
    P.p.wait_for_function("() => document.querySelector('.m[data-id=\"dmg\"] .c.on')")
    assert P.calls[-1] == ("bets_mini_stage", {"market": "dmg", "add": 50})
    assert "发送中 +50" in P.p.inner_text(".sr")
    P.v = E.view("open")
    P.p.locator('.m[data-id="dmg"] .c.on').click()
    P.p.wait_for_function("() => !document.querySelector('.c.on')")
    assert P.calls[-1] == ("bets_mini_undo", {"market": "dmg"})
    P.p.locator(".lk").click()
    P.p.locator(".x").click()
    P.p.wait_for_timeout(100)
    assert [c[0] for c in P.calls[-2:]] == ["bets_mini_full", "bets_mini_close"]
    P.close()


def test_borrow_confirm_goes_straight_to_borrow(env):
    P = page(env, "borrow", api={"bets_mini_stage": lambda a: {"borrow": E.BORROW, "view": E.view("borrow")}})
    P.p.locator('.m[data-id="tank"] .c').nth(1).click()
    P.p.wait_for_selector(".m.big .go")
    assert P.p.eval_on_selector_all(".m.cmp", "e => e.length") == 2
    P.p.locator(".m.big .go").click()
    P.p.wait_for_function("() => !document.querySelector('.m.big')")
    assert P.calls[-1] == ("bets_mini_borrow", {"market": "tank", "add": 50})
    P.close()


def test_rejected_click_shows_the_reason(env):
    P = page(env, "open", api={"bets_mini_stage": {"__error": "max_stake", "extra": {}}})
    P.p.locator('.m[data-id="both"] .c').nth(0).click()
    P.p.wait_for_function("() => document.querySelector('.m[data-id=\"both\"] .st').textContent.includes('300')")
    assert P.p.locator('.m[data-id="both"] .st .warn').count() == 1
    P.close()


def test_preview_has_no_link_and_no_live_chips(env):
    v = E.view("open")
    v.update(phase="preview", can_bet=False, team=[])
    b, port = env
    P = E.Page(b, port, v)
    P.settle()
    assert P.p.locator(".lk").count() == 0 and P.p.locator(".c:not([disabled])").count() == 0
    assert "预览位置" in P.p.inner_text(".ph")
    P.close()
