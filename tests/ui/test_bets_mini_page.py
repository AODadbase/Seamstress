"""押注小窗页面（R-007 PR D1，seamstress/ui/bets_mini.html）的浏览器测试。CI（Windows / Mac）只跑这一个页面测试文件（PM RULING-prD1 第 8 条）。

/api/** 用桩并计数；/ui-tokens.css 走 app.ui_tokens_css()（和真程序同一份）。逐帧的用例用手动时钟（把动画暂停后统一设 currentTime）。
覆盖：9 个状态 × 三主题 × zh / en / es 不横向溢出、文字不截断、命中区 ≥ 32；两段文字不同时清晰（先退后进）；出比进短；off 档没有任何
> 0ms 的动画 / 过渡；空闲零循环；可见空闲 0 请求、收起后 0 请求；悬停停够 --d-fast 才问预览；按钮调对接口；「已锁定」只在 locked 时出现。

CI 子集（PM 对 PR 114 的中期意见：Mac 上这个文件跑了 145 秒，预算不够缓存未命中那一次）：环境变量 SEAMSTRESS_D1_CI_SUBSET=1
（只在 .github/workflows/tests.yml 押注小窗那一步设置）时，最贵的 test_nine_states_fit（每组约 8 秒）每种语言只跑一个主题，
主题在语言间轮换、三主题都覆盖（见 NINE_CI）；其余用例照跑全矩阵——test_five_stack_big_pool_fits 五语言 × 三主题每组只要约 0.3 秒，
en / es 那几组（Mac 字体更宽时离线头条曾被截断）在 CI 上全部保留。本地不设这个变量，默认跑全矩阵。

时序类用例（PM 裁定 12-20：CI 只跑不依赖时钟的用例，不加重试、不放宽断言）：依赖指针停留时长、动画回调先后或逐帧时序的用例
用 @timing 标记（pytest marker `timing`，在 tests/conftest.py 注册），CI 子集模式下 skip，只在本地串行跑；本地不设变量时全部照跑。
CI 保留：9 态排版、五人组排不截断（五语言 × 三主题）、三种收起态实时可见、空闲零循环零请求（指针不停在筹码上）、接口 / 按钮调用、
off 档无动画等不依赖时钟的用例。只在本地跑：先退后进逐帧、锁定换字逐帧、「已锁定」（等 onfinish 删旧字）、悬停停够才问预览、
独押悬停预览不写 +0、lite 档出 / 进时长（读进行中的动画）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mini_env as E  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

CI_SUBSET = os.environ.get("SEAMSTRESS_D1_CI_SUBSET") == "1"


def matrix(full, ci):
    """本地跑 full；CI 子集模式只跑 ci（必须是 full 的子集，参数 id 不变，失败时能直接对上本地那一组）。"""
    assert set(ci) <= set(full), set(ci) - set(full)
    return [p for p in full if p in ci] if CI_SUBSET else list(full)


TIMING_REASON = "时序类用例只在本地串行跑（PM 裁定 12-20）"


def timing(f):
    """时序类用例：打 timing marker；CI 子集模式下 skip（本地不设变量照跑）。"""
    return pytest.mark.timing(pytest.mark.skipif(CI_SUBSET, reason=TIMING_REASON)(f))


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


NINE_FULL = [("zh", "ink"), ("en", "ink"), ("es", "ink"), ("ko", "ink"), ("ja", "ink"),
             ("zh", "blue-white"), ("en", "blue-white"), ("zh", ""), ("en", "")]
# CI：每种语言一个主题，主题在语言间轮换（zh 格温、en 蓝白、es / ko / ja 墨白——全矩阵里 es / ko / ja 只有墨白），三主题都覆盖
NINE_CI = [("zh", ""), ("en", "blue-white"), ("es", "ink"), ("ko", "ink"), ("ja", "ink")]


@pytest.mark.parametrize("lang,theme", matrix(NINE_FULL, NINE_CI))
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


@timing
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


@timing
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
    P.p.wait_for_function("() => document.querySelectorAll('.ph span').length === 1")   # finish() 后 onfinish 异步删旧字（慢机器上读早了会两段都在）
    assert P.p.inner_text(".ph") == "已开局"                      # 中转没锁：不写「已锁定」（RULING-prD1 追加 C）
    enter = tok(P, "--d-enter-page-delay") + 3 * tok(P, "--stagger-card") + tok(P, "--d-enter-page")
    assert tok(P, "--d-base") < enter and tok(P, "--d-exit-bar") < tok(P, "--d-base")   # 出比进短（收起 220 < 出现 ≈ 506；换字 120 < 220）
    P.close()


@timing
def test_locked_text_only_when_really_locked(env):
    P = page(env, "placed")
    v = E.view("locked")
    v["locked"] = True
    P.p.evaluate("v => window.miniClose('lock', v)", v)
    P.freeze()
    P.adv(600)
    P.finish()
    P.p.wait_for_function("() => document.querySelectorAll('.ph span').length === 1")   # finish() 后 onfinish 异步删旧字（慢机器上读早了会两段都在）
    assert P.p.inner_text(".ph") == "已开局 · 已锁定"
    P.close()


# 三种收起态在中段时刻（实时时钟，不冻结）：卡片完全不透明、关键文案在。
# 时间点按 PM 实测（lost 0.3–2.6s 完整可见、3.2s 开始淡出；locked 0.6s 可见；void 1.5s 可见），各留余量：
# locked 在 --d-edge（700ms）后淡出 → 450ms 采样；lost 在 --d-edge + --d-toast（3100ms）后 → 1500ms；void 在 --d-toast（2400ms）后 → 1200ms。
# 采样用页面内 setTimeout，记下实际经过的毫秒；三个页面同时开始收起，总等待 ≈ 1.5 秒（CI 子集也跑这一条）。
LIVE = {  # 状态: (采样 ms, 开始淡出 ms, {语言: 必须出现的文案})
    "locked": (450, 700, {"zh": ["已开局"], "en": ["Game on"]}),
    "lost": (1500, 3100, {"zh": ["已开局", "开局前没发出，已作废"], "en": ["Game on", "wasn't sent before the game started"]}),
    "void": (1200, 2400, {"zh": ["本局已取消", "本局押注作废，已全部退回"], "en": ["Round cancelled", "Bets are void and fully refunded"]}),
}
LIVE_JS = """a => { const t0 = performance.now(); window.miniClose(a.v.closing, a.v);
  window.__probe = new Promise(res => setTimeout(() => { const c = document.querySelector('#mini');
    res({ms: performance.now() - t0, op: parseFloat(getComputedStyle(c).opacity), text: c.innerText}); }, a.at)); }"""


@pytest.mark.parametrize("lang", matrix(["zh", "en"], ["zh"]))
def test_closing_states_fully_visible_mid_way_live_clock(env, lang):
    pages = {}
    for st in LIVE:
        P = page(env, {"void": "open"}.get(st, "placed"), lang, "ink")  # 先完整出现，再收起（「还没出现就被叫关」是另一条分支）
        pages[st] = P
    for st, P in pages.items():
        P.p.evaluate(LIVE_JS, {"v": E.view(st, lang, "ink"), "at": LIVE[st][0]})
    bad = {}
    for st, P in pages.items():
        r = P.p.evaluate("() => window.__probe")
        at, fade, words = LIVE[st]
        missing = [w for w in words[lang] if w not in r["text"]]
        if r["op"] != 1 or missing or r["ms"] >= fade:
            bad[st] = {"ms": round(r["ms"]), "opacity": r["op"], "missing": missing}
        P.close()
    assert not bad, bad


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
    P.p.mouse.move(300, 360)                                            # 指针放到没有筹码的角落：悬停停留会合法地发 bet_preview，这条测的是「不碰它时」零请求
    P.p.evaluate("() => { window.__raf = 0; const r = window.requestAnimationFrame; window.requestAnimationFrame = f => { window.__raf++; return r(f); }; }")
    P.settle()
    r0 = P.p.evaluate("() => window.__raf")
    quiet(P.p, 3000, "可见空闲 3 秒：不该有动画、rAF、请求")
    assert P.p.evaluate("() => document.getAnimations().filter(a => a.playState === 'running').length") == 0
    assert P.p.evaluate("() => window.__raf") == r0
    assert [c[0] for c in P.calls] == ["bets_mini_state"]               # 可见空闲：只有加载时那一次
    P.p.evaluate("() => window.miniClose('user')")
    quiet(P.p, 1500, "收起后不该再有请求")
    assert [c[0] for c in P.calls] == ["bets_mini_state"]               # 收起后：0 请求
    P.close()


@timing
def test_hover_asks_for_a_preview_only_after_dwelling(env):
    P = page(env, "open")
    c1, c2 = P.p.locator('.m[data-id="dmg"] .c').nth(0), P.p.locator('.m[data-id="tank"] .c').nth(2)
    b1, b2 = c1.bounding_box(), c2.bounding_box()                       # 先量好坐标：locator.hover() 自带可操作性等待，慢 CI 上两次 hover 之间会超过 --d-fast
    m = P.p.mouse
    m.move(b1["x"] + b1["width"] / 2, b1["y"] + b1["height"] / 2)
    m.move(b2["x"] + b2["width"] / 2, b2["y"] + b2["height"] / 2)
    m.move(300, 360)                                                    # 扫过去（三次 move 紧挨着发）：不问
    quiet(P.p, 400, "扫过去没停留：过了 --d-fast 也不该发 bet_preview")
    assert [c[0] for c in P.calls] == ["bets_mini_state"]
    n0 = len(P.calls)
    c2.hover()
    wait_until(P.p, lambda: len(P.calls) > n0)                          # 停留够 --d-fast 才问
    assert P.calls[-1] == ("bet_preview", {"market": "tank", "add": 100})
    assert "+47" in P.p.inner_text('.m[data-id="tank"] .st')
    P.close()


def acts(P):
    """只看会改状态的调用：bet_preview 是只读的悬停预览，指针在按钮上停够 --d-fast 时合法出现，不算在「按钮调了哪个接口」里。"""
    return [c for c in P.calls if c[0] != "bet_preview"]


def test_buttons_call_the_right_apis(env):
    P = page(env, "open")
    P.v = E.view("pending")
    P.p.locator('.m[data-id="dmg"] .c').nth(1).click()
    P.p.wait_for_function("() => document.querySelector('.m[data-id=\"dmg\"] .c.on')")
    assert acts(P)[-1] == ("bets_mini_stage", {"market": "dmg", "add": 50})
    assert "发送中 +50" in P.p.inner_text(".sr")
    P.v = E.view("open")
    P.p.locator('.m[data-id="dmg"] .c.on').click()
    P.p.wait_for_function("() => !document.querySelector('.c.on')")
    assert acts(P)[-1] == ("bets_mini_undo", {"market": "dmg"})
    P.p.locator(".lk").click()
    P.p.locator(".x").click()
    P.p.wait_for_timeout(100)
    assert [c[0] for c in acts(P)[-2:]] == ["bets_mini_full", "bets_mini_close"]
    P.close()


def test_borrow_confirm_goes_straight_to_borrow(env):
    P = page(env, "borrow", api={"bets_mini_stage": lambda a: {"borrow": E.BORROW, "view": E.view("borrow")}})
    P.p.locator('.m[data-id="tank"] .c').nth(1).click()
    P.p.wait_for_selector(".m.big .go")
    assert P.p.eval_on_selector_all(".m.cmp", "e => e.length") == 2
    P.p.locator(".m.big .go").click()
    P.p.wait_for_function("() => !document.querySelector('.m.big')")
    assert acts(P)[-1] == ("bets_mini_borrow", {"market": "tank", "add": 50})
    P.close()


# 把 bets_mini_borrow 的回包扣住，直到测试调 window.__release()：确定性地模拟「后端比第二下慢」（2.4.0 压测 B1）
HOLD_BORROW = """(() => {
  const real = window.fetch; let open, gate = new Promise(r => { open = r; });
  window.__borrowSent = 0; window.__release = () => open();
  window.fetch = async (u, o) => {
    if (String(u).includes('/api/bets_mini_borrow')) { window.__borrowSent++; const r = await real(u, o); await gate; return r; }
    return real(u, o);
  };
})()"""


@pytest.mark.parametrize("how", ["dblclick", "click_click", "enter_enter", "click_enter"])
def test_borrow_confirm_sends_once_while_the_backend_is_slow(env, how):
    """「借入并押」第一下的请求还在路上时，第二下（双击 / 再点 / 连按回车）不再发请求：一次确认 = 一次 bets_mini_borrow。"""
    P = page(env, "borrow", init=HOLD_BORROW,
             api={"bets_mini_stage": lambda a: {"borrow": dict(E.BORROW, tok="t1"), "view": E.view("borrow")}})
    try:
        P.p.locator('.m[data-id="tank"] .c').nth(1).click()
        P.p.wait_for_function("() => document.activeElement && document.activeElement.matches('.m.big .go')")
        go = P.p.locator(".m.big .go")
        if how == "dblclick":
            go.dblclick()
        elif how == "click_click":
            go.click(); go.click()
        elif how == "enter_enter":
            P.p.keyboard.press("Enter"); P.p.keyboard.press("Enter")
        else:
            go.click(); P.p.keyboard.press("Enter")
        P.p.wait_for_timeout(150)
        assert P.p.evaluate("window.__borrowSent") == 1
        P.p.evaluate("window.__release()")
        P.p.wait_for_function("() => !document.querySelector('.m.big')")
        sent = [c for c in acts(P) if c[0] == "bets_mini_borrow"]
        assert sent == [("bets_mini_borrow", {"market": "tank", "add": 50, "tok": "t1"})], acts(P)
        assert [c for c in acts(P) if c[0] == "bets_mini_stage"] == [("bets_mini_stage", {"market": "tank", "add": 50})]
    finally:
        P.close()


def test_borrow_used_closes_the_confirm_quietly(env):
    """后端回 borrow_used（这次确认已经用过）：收起确认框，不显示错误（第一下已经生效）。"""
    P = page(env, "borrow", api={"bets_mini_stage": lambda a: {"borrow": dict(E.BORROW, tok="t1"), "view": E.view("borrow")},
                                 "bets_mini_borrow": {"__error": "borrow_used", "extra": {}}})
    try:
        P.p.locator('.m[data-id="tank"] .c').nth(1).click()
        P.p.wait_for_selector(".m.big .go")
        P.p.locator(".m.big .go").click()
        P.p.wait_for_function("() => !document.querySelector('.m.big')")
        assert P.p.locator(".m .st .warn, .m .q.err").count() == 0
    finally:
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


# ================================================================ CHECK-1（QA 中-1 / 中-2 / 中-4 / 中-5、低-3 / 低-5）
def test_double_click_is_one_bet_and_never_says_closed(env):
    """QA 中-1：请求还在路上时这个盘口锁住（aria-disabled），第二下直接忽略：只发一次 stage，不出现「当前无法押注」。"""
    P = page(env, "open")
    held = []
    P.p.unroute("**/api/**")

    def hold(route):
        name = route.request.url.rsplit("/api/", 1)[1].split("?")[0]
        P.calls.append((name, {}))
        if name == "bets_mini_stage":
            held.append(route)
        else:
            P._route(route)
    P.p.route("**/api/**", hold)
    P.p.locator('.m[data-id="dmg"] .c').nth(1).dblclick()
    P.p.locator('.m[data-id="dmg"] .c').nth(1).click(force=True)      # 三连击（aria-disabled：Playwright 不肯点，force）
    P.p.wait_for_timeout(150)
    assert len(held) == 1, P.calls
    assert P.p.evaluate("() => [...document.querySelectorAll('.m[data-id=\"dmg\"] .c')].every(c => c.getAttribute('aria-disabled') === 'true')")
    import json as _j
    held[0].fulfill(status=200, content_type="application/json", body=_j.dumps({"ok": True, "data": {"view": E.view("pending")}}))
    P.p.wait_for_function("() => document.querySelector('.m[data-id=\"dmg\"] .c.on')")
    st = P.p.inner_text('.m[data-id="dmg"] .st')
    assert "发送中 +50" in st and "无法押注" not in st and "无法押注" not in P.p.inner_text(".sr"), st
    assert P.p.evaluate("() => document.querySelectorAll('.c[aria-disabled]').length") == 0
    P.close()


def test_pending_from_backend_is_not_shown_as_closed(env):
    P = page(env, "open", api={"bets_mini_stage": {"__error": "pending", "extra": {}}})
    P.p.locator('.m[data-id="tank"] .c').nth(0).click()
    P.p.wait_for_timeout(200)
    assert "无法押注" not in P.p.inner_text('.m[data-id="tank"] .st') and P.p.locator('.m[data-id="tank"] .st .warn').count() == 0
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_err_pending_has_its_own_copy(env, lang):
    P = page(env, "open", lang=lang)
    s = P.p.evaluate("l => { LANG = l; return [t('err_pending'), t('err_closed'), I18N[l].err_pending]; }", lang)
    assert s[2] and s[0] != "err_pending" and s[0] != s[1], s
    P.close()


def test_borrow_tag_counts_bets_still_in_the_undo_period(env):
    """QA 中-2：余额 400、伤害 300 在撤回期里 → 承伤的「满 300」「100」要借（按 avail = 100 算），不是按余额 400。"""
    v = E.view("open")
    v.update(balance=400, avail=100)
    v["markets"][0]["pending"] = {"add": 300, "id": 1, "borrow": False}
    v["left"] = {"dmg": 1200}
    b, port = env
    P = E.Page(b, port, v)
    P.settle()
    tags = P.p.eval_on_selector_all('.m[data-id="tank"] .c', "cs => cs.map(c => !!c.querySelector('i'))")
    assert tags == [False, False, False, True] or tags == [False, False, True, True], tags
    assert tags[3]                                                       # 满 300 > 100：借
    P.close()


def test_leaving_champ_select_is_not_drawn_as_champ_select(env):
    """QA 中-4：离开选人、等确认退回的那一两秒：头条「选人中断」，已押的照写，筹码收起，底栏不是「进入选人后开盘」。"""
    v = E.view("placed")
    v.update(phase="leaving", state="closed", reason="phase", can_bet=False)
    b, port = env
    P = E.Page(b, port, v)
    P.settle()
    assert P.p.inner_text(".ph") == "选人中断"
    assert "已押 50" in P.p.inner_text('.m[data-id="dmg"] .st')
    assert P.p.evaluate("() => getComputedStyle(document.querySelector('.m[data-id=\"dmg\"] .chips')).visibility") == "hidden"
    assert P.p.locator(".ft.warn").count() == 0 and "正在确认" in P.p.inner_text(".ft")
    P.close()


@pytest.mark.parametrize("theme", ["ink", "blue-white", ""])
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_five_stack_big_pool_fits(env, lang, theme):
    """QA 中-5：五人组排（4 个队友）、奖池 1,500、余额 5 位数：双冠旁注、底栏队友数、离线头条都不截断。"""
    problems = {}
    b, port = env
    P = None
    for st in ("open", "placed", "pending", "offline", "borrow", "void"):
        v = E.view(st, lang, theme, "off")                              # 版面和动效档无关；off 免等动画（CI 时间）
        v["balance"] = 12345
        for m in v["markets"]:
            m.update(pool=1500, k=5)
            if m["mine"]:
                m["win"] = 12345
        v["team"] = [{"name": n, "in": i < 3} for i, n in enumerate(["Sona", "金克丝", "阿木木", "Zed"])]
        v["staked"] = 3
        if P is None:
            P = E.Page(b, port, v)
        else:
            P.push(v)                                                    # 同一页面换状态（省时间：CI 每平台 ≤ 3 分钟）
        P.settle()
        bad = P.p.evaluate(FIT_JS) + [f"hit<32:{s}" for s in P.p.evaluate(HIT_JS)]
        if bad:
            problems[st] = bad
    P.close()
    assert not problems, problems


def test_solo_market_never_says_plus_zero(env):
    """QA 低-3：只有自己押（押中赢 0）时不写「+0（手续费 −0）」。"""
    P = page(env, "placed", api={"bet_preview": {"win_if_right": 0, "fee_if_right": 0, "borrow": 0, "loan_room": 180}})
    v = E.view("placed")
    v["markets"][0]["win"] = 0
    P.push(v)
    P.settle()
    st = P.p.inner_text('.m[data-id="dmg"] .st')
    assert "+0" not in st and "还没人跟注" in st, st
    P.close()


@timing
def test_solo_market_preview_never_says_plus_zero(env):
    """QA 低-3（悬停那一半）：悬停停够 --d-fast 后的预览也不写「+0」「−0」。"""
    P = page(env, "placed", api={"bet_preview": {"win_if_right": 0, "fee_if_right": 0, "borrow": 0, "loan_room": 180}})
    v = E.view("placed")
    v["markets"][0]["win"] = 0
    P.push(v)
    P.settle()
    P.p.locator('.m[data-id="tank"] .c').nth(1).hover()
    P.p.wait_for_function("() => document.querySelector('.m[data-id=\"tank\"] .st').textContent.includes('还没人跟注')")
    assert "+0" not in P.p.inner_text('.m[data-id="tank"] .st') and "−0" not in P.p.inner_text('.m[data-id="tank"] .st')
    P.close()


@timing
def test_lite_exit_is_shorter_than_enter(env):
    """QA 低-5：lite 档出现 --d-lite、收起 --d-fast（出比进短在 lite 下也成立）。"""
    b, port = env
    P = E.Page(b, port, E.view("open", motion="lite"))
    enter = P.p.evaluate("() => Math.max(...document.getAnimations().map(a => a.effect.getTiming().duration))")
    P.settle()
    P.p.evaluate("() => window.miniClose('user')")
    leave = P.p.evaluate("() => Math.max(...document.getAnimations().filter(a => a.playState === 'running').map(a => a.effect.getTiming().duration))")
    assert enter == tok(P, "--d-lite") and leave == tok(P, "--d-fast") and leave < enter, (enter, leave)
    P.close()
