"""战报小窗页面（R-007 PR D2，seamstress/ui/overlay.html）的浏览器测试：外壳（主题、直角外框、页签、换图、倒计时暂停、排名滚动）。

/api/** 用桩并计数；/ui-tokens.css 走 app.ui_tokens_css()（和真程序同一份）；图用 overlay.build_report 真出（tests/r210_sim seed 3），
MINI_DIMS 两种尺寸在测试进程里临时切换（overlay.py 不改，见 overlay_env.py）。逐帧的用例用页面自带的手动时钟（__ov.freeze / adv）。

CI 子集：和 D1 押注小窗页面同一套机制、同一个环境变量 SEAMSTRESS_D1_CI_SUBSET=1（只在 .github/workflows/tests.yml 小窗页面那一步设置）。
- 排版类（不依赖时钟）进 CI：三主题 × zh / en 外框与主题、排名图恰好 420 宽（两种 MINI_DIMS）、切页签回顶、页签 / 隐藏图无障碍、
  悬停 / 键盘焦点暂停（事件和接口，不等时间；接口计数用 _until 等，不立刻断言）、滚动条槽不拖窗口、五种语言页签和秒数不截断
  （含 meta 里的数字）、off 档无动画、只有一张图 / 空状态。
  CHECK-1 新增：真实鼠标点页签 / 点排名滚动区 / 在排名图上按下拖出后移开 → 恢复计时并发 {on:false}；真实键盘 Tab 仍暂停；
  剩余 0 秒线保持空；页面 ?theme= 白名单；渐隐遮罩不盖滚动条槽；图加载失败的占位；lite 下 × 无 transform；八维 / 走势格宽 420。
  CI 上部分矩阵收窄（见 matrix()），参数 id 与本地全矩阵相同。
- 时序类（@timing，PM 裁定 12-20：CI 只跑不依赖时钟的用例）只在本地串行跑：换图逐 16ms 先退后进、下划线逐帧、倒计时暂停真实时间、
  退场后 3 秒零请求、空闲只剩倒计时一个动画；CHECK-1 新增：快速「排名 → 八维 → 排名」不在看得见时回顶（逐帧）、
  鼠标点过后移开真实时间下线接着走且轮询不带 hover、真实时间走到 0 线不再变满。
"""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import overlay_env as E  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

CI_SUBSET = os.environ.get("SEAMSTRESS_D1_CI_SUBSET") == "1"
TIMING_REASON = "时序类用例只在本地串行跑（PM 裁定 12-20）"
LANGS = ("zh", "en", "es", "ja", "ko")


def matrix(full, ci):
    """本地跑 full；CI 子集模式只跑 ci（必须是 full 的子集，参数 id 不变）。"""
    assert set(ci) <= set(full), set(ci) - set(full)
    return [p for p in full if p in ci] if CI_SUBSET else list(full)


def timing(f):
    return pytest.mark.timing(pytest.mark.skipif(CI_SUBSET, reason=TIMING_REASON)(f))


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.shutdown()


def page(env, lang="zh", theme="ink", dims=False, motion="full", settle=True, **kw):
    b, port = env
    st = E.state(lang, theme, dims, motion, **{k: kw.pop(k) for k in ("left", "total", "keys", "empty") if k in kw})
    P = E.Page(b, port, st, **kw)
    if settle:
        P.settle()
    return P


THEME_IDS = {"ink": "ink", "blue-white": "blue-white", "": "gwen"}
THEME_LANG = [(t, lang) for t in E.THEMES for lang in ("zh", "en")]


def _ids(v):
    return THEME_IDS.get(v, v) if isinstance(v, str) else None


# ---------------------------------------------------------------- 排版类（CI）
@pytest.mark.parametrize("theme,lang", matrix(THEME_LANG, THEME_LANG), ids=_ids)
def test_frame_follows_the_theme(env, theme, lang):
    """data-theme 来自地址；直角外框 + 1px 描边；底 = --surface-1-solid（蓝白 = 深蓝岛 --bg-deep）；没有 clip-path。"""
    P = page(env, lang, theme)
    try:
        r = P.p.evaluate("""() => {
          const H = document.documentElement, c = document.getElementById('card'), cs = getComputedStyle(c);
          const probe = v => { const d = document.createElement('div'); d.style.background = `var(${v})`; document.body.append(d);
            const x = getComputedStyle(d).backgroundColor; d.remove(); return x; };
          return {theme: H.dataset.theme || '', bg: cs.backgroundColor, solid: probe('--surface-1-solid'), deep: probe('--bg-deep'),
                  bw: cs.borderTopWidth, bs: cs.borderTopStyle, clip: cs.clipPath, radius: cs.borderTopRightRadius,
                  w: c.getBoundingClientRect().width, h: c.getBoundingClientRect().height,
                  tokens: !!getComputedStyle(H).getPropertyValue('--ov-img-w').trim()};
        }""")
        assert r["theme"] == theme and r["tokens"]
        assert r["bg"] == (r["deep"] if theme == "blue-white" else r["solid"]), r
        assert (r["bw"], r["bs"], r["clip"], r["radius"]) == ("1px", "solid", "none", "0px"), r
        assert (r["w"], r["h"]) == (E.W, E.H)
    finally:
        P.close()


@pytest.mark.parametrize("dims", [False, True], ids=["dims-off", "dims-on"])
def test_rank_card_is_exactly_420_wide_and_scrolls_only_when_taller(env, dims):
    """排名图恒为 420 宽，不出横向滚动；MINI_DIMS 关 = 不可滚、上下居中；开 = 可滚 ≈ 229px、底边渐隐、滚动区可被 Tab 到。"""
    P = page(env, "zh", "ink", dims)
    try:
        r = P.p.evaluate("""() => {
          const p = document.querySelector('.pane.scroll'), i = p.querySelector('img'), a = i.getBoundingClientRect(), b = p.getBoundingClientRect();
          return {w: a.width, x: a.left, top: a.top - b.top, bottom: b.bottom - a.bottom, ch: p.clientHeight, cw: p.clientWidth,
                  over: p.scrollHeight - p.clientHeight, hover: p.scrollWidth - p.clientWidth, more: p.classList.contains('more'),
                  tab: p.tabIndex, mask: getComputedStyle(p).webkitMaskImage || getComputedStyle(p).maskImage};
        }""")
        assert r["w"] == 420 and r["x"] == 8 and r["hover"] <= 0, r
        if dims:
            assert 220 <= r["over"] <= 240 and r["more"] and r["tab"] == 0 and r["top"] == 0 and "gradient" in r["mask"], r
            P.p.evaluate("() => { const p = document.querySelector('.pane.scroll'); p.scrollTop = p.scrollHeight; }")
            P.frame()
            assert not P.p.evaluate("document.querySelector('.pane.scroll').classList.contains('more')")   # 滚到底：渐隐收起
        else:
            assert r["over"] <= 1 and not r["more"] and r["tab"] == -1, r
            assert abs(r["top"] - r["bottom"]) <= 1, r                                                    # 上下居中
    finally:
        P.close()


def test_radar_and_trends_cells_are_420_wide(env):
    """八维 / 走势格 = 左 7 + 420 + 右 7：contain 的格子宽 420（右边 7px 不算进去），和排名图左右对齐。"""
    P = page(env, "zh", "ink", motion="off")
    try:
        r = P.p.evaluate("() => [...document.querySelectorAll('.pane')].map(p => [p.dataset.k, p.getBoundingClientRect().left, p.getBoundingClientRect().width])")
        fit = {k: (x, w) for k, x, w in r if k != "card"}
        assert fit == {"radar": (8, 420), "trends": (8, 420)}, r
    finally:
        P.close()


def test_switching_back_to_ranking_starts_at_the_top(env):
    """滚到中间 → 八维 → 排名：scrollTop 回到 0；新战报整页重载后也是 0。用 off 档（不依赖动画时序）。"""
    P = page(env, "zh", "ink", True, motion="off")
    try:
        P.p.evaluate("() => { const p = document.querySelector('.pane.scroll'); p.scrollTop = (p.scrollHeight - p.clientHeight) / 2; }")
        assert P.p.evaluate("document.querySelector('.pane.scroll').scrollTop") > 50
        P.p.click(".tab[data-k=radar]")
        P.p.click(".tab[data-k=card]")
        assert P.p.evaluate("document.querySelector('.pane.scroll').scrollTop") == 0
        P.p.evaluate("() => { const p = document.querySelector('.pane.scroll'); p.scrollTop = 100; }")
        P.p.evaluate("window.ovReload()")
        P.p.wait_for_function("() => window.__ov && window.__ov.ready()")
        assert P.p.evaluate("document.querySelector('.pane.scroll').scrollTop") == 0
    finally:
        P.close()


def test_tabs_and_hidden_figures_are_accessible(env):
    """只有一个页签 tabindex 0；←/→/Home/End 切换并聚焦；隐藏的图 inert + aria-hidden；滚动区只在显示时能被 Tab 到。"""
    P = page(env, "zh", "ink", True, motion="off")
    try:
        st = "() => [...document.querySelectorAll('.tab')].map(b => [b.dataset.k, b.tabIndex, b.getAttribute('aria-selected')])"
        assert P.p.evaluate(st) == [["card", 0, "true"], ["radar", -1, "false"], ["trends", -1, "false"]]
        panes = "() => [...document.querySelectorAll('.pane')].map(p => [p.dataset.k, p.inert, p.getAttribute('aria-hidden'), p.getAttribute('role')])"
        assert P.p.evaluate(panes) == [["card", False, "false", "tabpanel"], ["radar", True, "true", "tabpanel"],
                                       ["trends", True, "true", "tabpanel"]]
        P.p.focus(".tab[data-k=card]")
        for key, want in (("ArrowRight", "radar"), ("End", "trends"), ("ArrowRight", "card"), ("ArrowLeft", "trends"), ("Home", "card")):
            P.p.keyboard.press(key)
            assert P.p.evaluate("document.activeElement.dataset.k") == want, key
            assert [x[0] for x in P.p.evaluate(st) if x[1] == 0] == [want]
        # 排名显示时：Tab 依次到 页签 → × → 滚动区
        P.p.focus(".tab[data-k=card]")
        P.p.keyboard.press("Tab")
        P.p.keyboard.press("Tab")
        assert P.p.evaluate("document.activeElement.classList.contains('scroll')")
        # 切到八维：滚动区不在 Tab 顺序里
        P.p.click(".tab[data-k=radar]")
        P.p.focus(".tab[data-k=radar]")
        P.p.keyboard.press("Tab")
        P.p.keyboard.press("Tab")
        assert not P.p.evaluate("document.activeElement.classList.contains('pane')")
    finally:
        P.close()


def _until(P, f, what="", timeout=3.0):
    """等条件成立（route 回调和页面事件之间没有先后保证：接口计数要等，不要立刻断言）。"""
    end = time.monotonic() + timeout
    while not f():
        assert time.monotonic() < end, what or "等不到条件"
        P.p.wait_for_timeout(10)


HELD = "() => document.getElementById('card').classList.contains('held')"
SPOOL = "(() => { const a = document.getElementById('spool').getAnimations()[0]; return a ? [a.playState, a.currentTime] : null; })()"


def test_hover_and_keyboard_focus_both_pause_and_leaving_one_keeps_it(env):
    """悬停 / 键盘焦点 → .held、实线、overlay_hold {on:true} 一次；两者都在时只离开一个不恢复；都离开 → {on:false}、虚线。"""
    P = page(env, "zh", "", False, motion="off")
    try:
        held = "() => document.getElementById('card').classList.contains('held')"
        dash = "() => getComputedStyle(document.querySelector('.thread line')).strokeDasharray"
        assert not P.p.evaluate(held) and P.p.evaluate(dash) != "none"
        P.p.mouse.move(200, 150)
        assert P.p.evaluate(held) and P.p.evaluate(dash) == "none"
        _until(P, lambda: P.n("overlay_hold", on=True) == 1, "悬停：overlay_hold {on:true}")
        assert P.p.evaluate("getComputedStyle(document.querySelector('.left i')).opacity") == "1"     # ‖ 出现（off 瞬时）
        P.p.focus(".tab[data-k=card]")
        P.frame()
        assert P.n("overlay_hold", on=True) == 1                                                       # 已经停着：不重发
        P.p.evaluate("() => document.getElementById('card').dispatchEvent(new MouseEvent('mouseleave'))")
        P.frame()
        assert P.p.evaluate(held) and P.n("overlay_hold", on=False) == 0                                # 焦点还在：不恢复
        P.p.evaluate("() => document.activeElement.blur()")
        assert not P.p.evaluate(held) and P.p.evaluate(dash) != "none"
        _until(P, lambda: P.n("overlay_hold", on=False) == 1, "都离开：overlay_hold {on:false}")
        # 只有键盘焦点
        P.p.focus(".tab[data-k=radar]")
        assert P.p.evaluate(held)
        _until(P, lambda: P.n("overlay_hold", on=True) == 2, "键盘焦点：overlay_hold {on:true}")
        P.p.focus(".x")                                                                                # 焦点在卡内移动：不恢复
        P.frame()
        assert P.p.evaluate(held) and P.n("overlay_hold", on=False) == 1
    finally:
        P.close()


POINTER = {
    "tab": (False, "click .tab[data-k=radar]"),            # 鼠标点页签：按钮拿到焦点（Chromium / WebView2）
    "scroll": (True, "click .pane.scroll"),                # MINI_DIMS 开：点排名滚动区（tabindex=0）
    "drag": (True, "drag .pane.scroll"),                   # MINI_DIMS 开：在排名图上按下（Windows 上 = 拖窗口），拖出窗外再松开
}


@pytest.mark.parametrize("how", list(POINTER))
def test_pointer_focus_does_not_hold_after_the_pointer_leaves(env, how):
    """真实鼠标（page.mouse）：点页签 / 点排名滚动区 / 在排名图上按下拖出 → 移出小窗：恢复计时（.held 去掉、线接着播）、
    发出 overlay_hold {on:false}。鼠标点出来的焦点不是键盘焦点（只认 :focus-visible）。"""
    dims, _ = POINTER[how]
    P = page(env, "zh", "ink", dims, motion="full", left=40, total=60)
    try:
        if how == "tab":
            P.p.locator(".tab[data-k=radar]").click()
        else:
            r = P.p.evaluate("(() => { const r = document.querySelector('.pane.scroll').getBoundingClientRect(); return [r.left + 200, r.top + 100]; })()")
            P.p.mouse.move(*r)
            P.p.mouse.down()
            if how == "drag":
                P.p.mouse.move(600, 600, steps=4)
            P.p.mouse.up()
        assert P.p.evaluate("document.getElementById('card').contains(document.activeElement)"), how    # 焦点确实进了小窗
        if how != "drag":
            assert P.p.evaluate(HELD)                                                                     # 鼠标还在上面：停着
        _until(P, lambda: P.n("overlay_hold", on=True) == 1, "悬停：overlay_hold {on:true}")
        P.p.mouse.move(600, 600)
        _until(P, lambda: not P.p.evaluate(HELD), "移出后应恢复计时（.held 去掉）")
        _until(P, lambda: P.n("overlay_hold", on=False) == 1, "移出后应发 overlay_hold {on:false}")
        assert P.p.evaluate(SPOOL)[0] == "running"
        assert P.p.evaluate("getComputedStyle(document.querySelector('.thread line')).strokeDasharray") != "none"
    finally:
        P.close()


def test_keyboard_tab_focus_still_holds_after_the_pointer_leaves(env):
    """真实键盘：Tab 进小窗 = 暂停，鼠标进来再出去也不恢复；鼠标点过页签后再按 ← / →，焦点变成键盘焦点 → 也暂停。"""
    P = page(env, "zh", "ink", False, motion="full", left=40, total=60)
    try:
        P.p.keyboard.press("Tab")
        assert P.p.evaluate("document.activeElement.matches('.tab:focus-visible')")
        assert P.p.evaluate(HELD)
        _until(P, lambda: P.n("overlay_hold", on=True) == 1, "Tab 进来：overlay_hold {on:true}")
        P.p.mouse.move(200, 150)
        P.p.mouse.move(600, 600)
        P.frame()
        assert P.p.evaluate(HELD) and P.n("overlay_hold", on=False) == 0 and P.p.evaluate(SPOOL)[0] == "paused"
        P.p.keyboard.press("Tab")                                                                       # 焦点在卡内移动：照样停着
        P.frame()
        assert P.p.evaluate(HELD) and P.n("overlay_hold", on=False) == 0
        P.p.evaluate("() => document.activeElement.blur()")
        _until(P, lambda: P.n("overlay_hold", on=False) == 1)
        # 鼠标点页签 → 移出（恢复）→ 按 →：焦点由键盘移到下一个页签 → 暂停
        P.p.locator(".tab[data-k=card]").click()
        P.p.mouse.move(600, 600)
        _until(P, lambda: not P.p.evaluate(HELD) and P.n("overlay_hold", on=False) == 2)
        P.p.keyboard.press("ArrowRight")
        assert P.p.evaluate("document.activeElement.dataset.k") == "radar"
        _until(P, lambda: P.p.evaluate(HELD) and P.n("overlay_hold", on=True) == 3, "键盘切页签后应暂停")
    finally:
        P.close()


def test_countdown_at_zero_stays_empty(env):
    """剩余 0 秒（后端还没发 closing）：线停在走完的位置（空），不从头重播；悬停再移开也不重播。"""
    P = page(env, "zh", "ink", False, motion="full", left=0, total=60)
    try:
        st, t = P.p.evaluate(SPOOL)
        assert st == "finished" and t == 60000, (st, t)
        P.p.mouse.move(200, 150)
        P.p.mouse.move(600, 600)
        _until(P, lambda: P.n("overlay_hold", on=False) == 1)
        P.frame()
        st, t = P.p.evaluate(SPOOL)
        assert t == 60000 and st != "running", (st, t)
    finally:
        P.close()


@pytest.mark.parametrize("th", ["evil", '"><b>x</b>', "ink%20", "INK", "gwen"], ids=["evil", "markup", "space", "upper", "gwen"])
def test_page_only_accepts_known_themes(env, th):
    """页面对 ?theme= 也做白名单：只认 ink / blue-white，其余一律当格温（不写 data-theme）。"""
    b, port = env
    P = E.Page(b, port, E.state("zh", "", False, "off"), theme=th)
    try:
        assert P.p.evaluate("document.documentElement.dataset.theme") is None
    finally:
        P.close()


def test_fade_mask_spares_the_scrollbar_gutter(env):
    """底边渐隐只作用在内容区：遮罩两层，第二层是右边 7px 槽的实心层（滚动条滑块不跟着变淡）。"""
    P = page(env, "zh", "ink", True, motion="off")
    try:
        r = P.p.evaluate("""() => { const p = document.querySelector('.pane.scroll'), cs = getComputedStyle(p);
          return {more: p.classList.contains('more'), img: cs.webkitMaskImage || cs.maskImage, size: cs.webkitMaskSize || cs.maskSize,
                  gutter: p.offsetWidth - p.clientWidth}; }""")
        assert r["more"] and r["img"].count("gradient") == 2, r
        assert r["size"].replace(" ", "").endswith(f"{r['gutter']}px100%"), r
    finally:
        P.close()


@pytest.mark.parametrize("bad", [("card",), ("card", "radar", "trends")], ids=["one", "all"])
def test_broken_image_shows_a_placeholder(env, bad):
    """图加载失败：不出浏览器的破图图标和 alt 字，pane 画成点线框 + 图名；小窗照常进场。"""
    b, port = env
    st = E.state("zh", "ink", False, "off")
    for k in bad:
        st[k] = f"/no-such-{k}.png"
    P = E.Page(b, port, st)
    try:
        r = P.p.evaluate("""() => [...document.querySelectorAll('.pane')].map(p => [p.dataset.k, p.classList.contains('bad'),
            getComputedStyle(p.querySelector('img')).display, getComputedStyle(p, '::after').content])""")
        for k, is_bad, disp, content in r:
            if k in bad:
                assert is_bad and disp == "none" and content.strip('"') == P.p.evaluate(f"document.querySelector('.pane[data-k={k}]').getAttribute('aria-label')"), r
            else:
                assert not is_bad and disp != "none", r
        P.p.click(".tab[data-k=radar]")
        assert P.p.evaluate("+getComputedStyle(document.querySelector('.pane[data-k=radar]')).opacity") == 1
    finally:
        P.close()


def test_lite_close_button_has_no_transform(env):
    """lite 只留透明度 / 颜色：× 没有 transform 过渡，按下也不缩放。"""
    P = page(env, "zh", "ink", motion="lite")
    try:
        assert "transform" not in P.p.evaluate("getComputedStyle(document.getElementById('x')).transitionProperty")
        box = P.p.evaluate("(() => { const r = document.getElementById('x').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        P.p.mouse.move(*box)
        P.p.mouse.down()
        assert P.p.evaluate("getComputedStyle(document.getElementById('x')).transform") == "none"
        P.p.mouse.move(200, 200)
        P.p.mouse.up()
    finally:
        P.close()


def test_mousedown_in_the_scrollbar_gutter_does_not_drag_the_window(env):
    """pywebview easy_drag 在 window 上听 mousedown（冒泡）：按在滚动条槽里不冒上去，按在图上照常冒（拖窗口）。"""
    P = page(env, "zh", "ink", True, motion="off")
    try:
        P.p.evaluate("() => { window.__md = 0; window.addEventListener('mousedown', () => window.__md++); }")
        box = P.p.evaluate("(() => { const r = document.querySelector('.pane.scroll').getBoundingClientRect(); return [r.right, r.top, r.left]; })()")
        P.p.mouse.move(box[0] - 3, box[1] + 100)
        P.p.mouse.down()
        P.p.mouse.up()
        assert P.p.evaluate("window.__md") == 0
        P.p.mouse.move(box[2] + 200, box[1] + 100)
        P.p.mouse.down()
        P.p.mouse.up()
        assert P.p.evaluate("window.__md") == 1
    finally:
        P.close()


TRUNC = """() => {
  const out = [];
  for (const el of document.querySelectorAll('.hd *')) {
    if (el.closest('.meta') || el.closest('svg') || !el.textContent.trim()) continue;
    const cs = getComputedStyle(el);
    if (el.scrollWidth > el.clientWidth + 1 && (cs.textOverflow === 'ellipsis' || cs.overflow === 'hidden')) out.push(el.className || el.id);
  }
  const hd = document.querySelector('.hd'), x = document.getElementById('x').getBoundingClientRect(), c = document.getElementById('card').getBoundingClientRect();
  const tabs = document.getElementById('tabs').getBoundingClientRect(), left = document.getElementById('left').getBoundingClientRect();
  const meta = document.getElementById('meta').getBoundingClientRect(), res = document.getElementById('res');
  // meta 自己溢出时，省略号（约一个「…」宽）会吃掉靠右边那一截：落在这一截里的数字算被截
  const M = document.getElementById('meta'), ell = (() => { const t = document.createElement('span'); t.textContent = '…'; M.append(t);
    const w = t.getBoundingClientRect().width; t.remove(); return w; })();
  const K = M.querySelector('.keep'), clipped = M.scrollWidth > M.clientWidth + 1 || (K && K.scrollWidth > K.clientWidth + 1);
  const cut = clipped ? Math.min(meta.right, K ? K.getBoundingClientRect().right : meta.right) - ell : meta.right + .5;
  const nums = [...M.querySelectorAll('.n')].filter(n => n.getBoundingClientRect().right > cut).map(n => n.textContent);
  return {trunc: out, over: hd.scrollWidth - hd.clientWidth, xin: x.right <= c.right, gap: left.left - tabs.right,
          meta: meta.width, res: res.scrollWidth <= res.clientWidth + 1, nums};
}"""
TRUNC_FULL = [(lang, t) for lang in LANGS for t in E.THEMES]
TRUNC_CI = [(lang, "ink") for lang in LANGS]


@pytest.mark.parametrize("lang,theme", matrix(TRUNC_FULL, TRUNC_CI), ids=_ids)
def test_tabs_and_seconds_never_truncate(env, lang, theme):
    """五种语言 × 三位数秒数：页签、秒数（含暂停时的 ‖）、结果词不截断、不和别的挤在一起；meta 里数字（K/D/A、时长）一个都不截，
    只有模式名允许被省略号截（§5.19；QA L1：es 曾把时长截掉）。"""
    P = page(env, lang, theme, motion="off", left=120, total=120)
    try:
        r = P.p.evaluate(TRUNC)
        assert not r["trunc"] and r["over"] <= 0 and r["xin"] and r["gap"] >= 0 and r["res"] and not r["nums"], r
        assert r["meta"] >= 48, r                                                                        # 至少露出 K/D/A
        P.p.mouse.move(200, 150)
        r = P.p.evaluate(TRUNC)
        assert not r["trunc"] and r["over"] <= 0 and r["gap"] >= 0 and not r["nums"], r
    finally:
        P.close()


META_FIT = """() => {
  const M = document.getElementById('meta'), mr = M.getBoundingClientRect().right;
  const segs = [...M.querySelectorAll('.seg')].map(g => ({p: +g.dataset.p, text: g.textContent, shown: getComputedStyle(g).display !== 'none',
    cut: g.scrollWidth > g.clientWidth + 1 || g.getBoundingClientRect().right > mr + 0.01}));
  const shown = segs.filter(g => g.shown), hid = segs.filter(g => !g.shown);
  return {segs, kda: segs.some(g => g.p === 0 && g.shown && !g.cut), cut: shown.filter(g => g.cut).map(g => g.text),
          over: M.scrollWidth - M.clientWidth, order: !hid.length || Math.min(...hid.map(g => g.p)) > Math.max(...shown.map(g => g.p)),
          ell: [...M.querySelectorAll('*')].some(e => getComputedStyle(e).textOverflow === 'ellipsis')};
}"""


def _meta_ok(r):
    """K/D/A 完整可见；显示的段一段都不截、meta 不溢出；藏掉的段优先级都比显示的低；没有省略号。"""
    assert r["kda"] and not r["cut"] and r["over"] <= 0.5 and r["order"] and not r["ell"], r


@pytest.mark.parametrize("lang", LANGS)
def test_mode_name_is_whole_or_hidden(env, lang):
    """meta 每段要么完整显示，要么连同间隔点整段藏起来，不出「S…」（PM 审 D2 ⑨-1 → ⑩ 推广到整条 meta）。窗口变宽后要重新放出来。
    在八维页签上看（模式名在那里照常显示，PR 159 PM 裁定）；排名卡图页签上模式名不显示见下一条。"""
    P = page(env, lang, "ink", motion="off", left=120, total=120, tab="radar")
    try:
        _meta_ok(P.p.evaluate(META_FIT))
        P.p.set_viewport_size({"width": 1000, "height": P.p.viewport_size["height"]})
        P.frame()
        r = P.p.evaluate(META_FIT)
        _meta_ok(r)
        assert all(g["shown"] for g in r["segs"]), r                       # 放得下就全部显示
        assert any(g["p"] == 5 for g in r["segs"]), r                      # 模式名那一段（p = 5）在
    finally:
        P.close()


MODE_VIS = """() => { const g = document.querySelector('#meta .seg[data-p="5"]');
  return {mode: g ? g.textContent.replace(/^\\u00a0· /, '') : null, shown: !!g && getComputedStyle(g).display !== 'none',
          tab: (document.querySelector('.tab[aria-selected="true"]') || {}).dataset?.k || null, text: document.getElementById('meta').innerText}; }"""


@pytest.mark.parametrize("width", [436, 1000], ids=["base", "wide"])
@pytest.mark.parametrize("lang", LANGS)
def test_mode_name_hidden_only_on_the_card_tab(env, lang, width):
    """PR 159 PM 裁定：模式名不能在八维 / 走势页签上消失；只在排名卡图页签上不显示（卡图第一行已经写了「召唤师峡谷」，避免重复）。
    逐个页签点过去（排名 → 八维 → 走势 → 排名），每一步 meta 照常整段藏、不截（五种语言；窄的 436 宽和放宽的 1000 宽两档）。
    宽的那档放得下：八维 / 走势上模式名一定显示，排名上一定不显示。"""
    mode = E.state(lang, "ink", False, "off")["head"]["mode"]
    assert mode                                                            # 夹具里有模式名
    P = page(env, lang, "ink", motion="off", left=120, total=120, tab="card")
    try:
        if width != 436:
            P.p.set_viewport_size({"width": width, "height": P.p.viewport_size["height"]})
            P.frame()
        for k in ("card", "radar", "trends", "card"):
            if k != "card" or P.p.evaluate(MODE_VIS)["tab"] != "card":
                P.p.click(f'#tabs .tab[data-k="{k}"]')
                P.p.mouse.move(0, 0)
                P.frame()
            r, m = P.p.evaluate(MODE_VIS), P.p.evaluate(META_FIT)
            assert r["tab"] == k and r["mode"] and mode in r["mode"], (k, r)   # 段一直在 DOM 里，只是藏不藏
            _meta_ok(m)
            if k == "card":
                assert not r["shown"] and mode not in r["text"], (k, r)
            elif width > 436:
                assert r["shown"] and mode in r["text"], (k, r)
                assert all(g["shown"] for g in m["segs"]), (k, m)
    finally:
        P.close()


@pytest.mark.parametrize("lang", LANGS)
def test_mode_name_shows_when_there_is_no_card_image(env, lang):
    """没有排名卡图（只有八维 / 走势）时模式名照常显示：只有卡图里已经写了才省掉。"""
    P = page(env, lang, "ink", motion="off", left=120, total=120, keys=("radar", "trends"))
    try:
        P.p.set_viewport_size({"width": 1000, "height": P.p.viewport_size["height"]})
        P.frame()
        r = P.p.evaluate(MODE_VIS)
        assert r["mode"] and r["shown"] and r["mode"] in r["text"], r
        _meta_ok(P.p.evaluate(META_FIT))
    finally:
        P.close()


WIDE_HEAD = {"k": 22, "d": 11, "a": 30, "len": 45 * 60 + 30}
WIDE_CASES = {"win": ({}, ("card", "radar", "trends")), "place": ({"place": 3}, ("card", "radar", "trends")),
              "noradar": ({}, ("card", "trends"))}


@pytest.mark.parametrize("case", list(WIDE_CASES))
@pytest.mark.parametrize("lang", LANGS)
def test_wide_numbers_hide_whole_segments_never_cut(env, lang, case):
    """宽数据（22/11/30、45:30、三位数秒数）× 胜负词 / 斗魂名次 / 没有八维图（多出英雄、总分、名次）× 五种语言，
    正常宽度和压窄 16px（模拟 Mac 更宽的字体）两档：meta 里没有被截的段、K/D/A 完整、只按优先级整段藏（PM 审 D2 第三轮）。"""
    extra, keys = WIDE_CASES[case]
    b, port = env
    st = E.state(lang, "ink", False, "off", left=120, total=120, keys=keys)
    st["head"] = dict(st["head"], **WIDE_HEAD, **extra)
    P = E.Page(b, port, st)
    try:
        P.settle()
        _meta_ok(P.p.evaluate(META_FIT))
        r = P.p.evaluate(TRUNC)
        assert not r["trunc"] and r["over"] <= 0 and r["gap"] >= 0 and r["res"], r
        P.p.add_style_tag(content=".hd{padding-right:20px !important}")
        P.p.evaluate("() => dispatchEvent(new Event('resize'))")
        P.frame()
        _meta_ok(P.p.evaluate(META_FIT))
        r = P.p.evaluate(TRUNC)
        assert not r["trunc"] and r["over"] <= 0 and r["gap"] >= 0 and r["res"], r
    finally:
        P.close()


def test_figure_margin_is_the_same_on_the_bottom_and_sides(env):
    """描边的 1px 横竖都从留白里扣：图格左、右、下到窗口边都是 8（PM 审 D2 ⑨-2：之前下边是 7）。"""
    P = page(env, "zh", "ink", motion="off")
    try:
        r = P.p.evaluate("""() => { const f = document.querySelector('.fig').getBoundingClientRect();
          return {left: f.left, right: innerWidth - f.right, bottom: innerHeight - f.bottom}; }""")
        assert r["left"] == 8 and r["bottom"] == 8, r
    finally:
        P.close()


@pytest.mark.parametrize("lang", LANGS)
def test_header_keeps_numbers_with_16px_less_room(env, lang):
    """Mac 字体比 CI 的 Linux / Windows 宽（PR 116 Mac 上 es 曾把时长 31:30 截掉）：把头条可用宽度再压窄 16px，
    五种语言 × 三位数秒数下页签、秒数、K/D/A、时长仍然一个都不截，给更宽的字体留余量。"""
    P = page(env, lang, "ink", motion="off", left=120, total=120)
    try:
        P.p.add_style_tag(content=".hd{padding-right:20px !important}")     # 原来右内边距 4 → 20，等于少 16px
        P.p.evaluate("() => dispatchEvent(new Event('resize'))")             # 页面在 resize 时重新排 meta
        P.frame()
        r = P.p.evaluate(TRUNC)
        assert not r["trunc"] and r["over"] <= 0 and r["gap"] >= 0 and r["res"] and not r["nums"], r
    finally:
        P.close()


def test_off_has_no_animation_or_transition(env):
    """off：没有任何 > 0ms 的 CSS 过渡 / 动画（全部元素和 ::before / ::after 的计算值），切页签不起 WAAPI，倒计时不跑 WAAPI。"""
    P = page(env, "zh", "ink", True, motion="off")
    try:
        P.p.click(".tab[data-k=radar]")
        P.p.mouse.move(200, 150)
        bad = P.p.evaluate("""() => {
          const out = [], dur = v => v.split(',').some(x => parseFloat(x) > 0);
          for (const el of document.querySelectorAll('*')) for (const ps of [null, '::before', '::after']) {
            const cs = getComputedStyle(el, ps);
            if (dur(cs.transitionDuration) || (cs.animationName !== 'none' && dur(cs.animationDuration))) out.push((el.className || el.tagName) + (ps || ''));
          }
          return out.concat(document.getAnimations().map(a => 'anim:' + (a.effect && a.effect.target && a.effect.target.className)));
        }""")
        assert bad == []
    finally:
        P.close()


def test_system_reduced_motion_makes_full_lite(env):
    P = page(env, "zh", "ink", motion="full", reduce=True)
    try:
        assert P.p.evaluate("document.documentElement.dataset.motion") == "lite"
    finally:
        P.close()


def test_one_figure_has_no_tabs_and_empty_state_still_renders(env):
    P = page(env, "en", "blue-white", True, keys=("card",))
    try:
        assert P.p.evaluate("document.getElementById('tabs').hidden")
        assert P.p.evaluate("document.querySelector('.pane.scroll').getAttribute('role')") is None
        assert P.p.evaluate("document.querySelector('.pane.scroll img').getBoundingClientRect().width") == 420
    finally:
        P.close()
    P = page(env, "zh", "ink", empty=True)
    try:
        assert P.p.evaluate("!!document.querySelector('.fig.ph') && document.getElementById('tabs').hidden")
    finally:
        P.close()


# ---------------------------------------------------------------- 时序类（本地）
OPS = "() => Object.fromEntries([...document.querySelectorAll('.pane')].map(p => [p.dataset.k, +getComputedStyle(p).opacity]))"


def _frames(P, n=24):
    out = []
    for _ in range(n):
        out.append(P.p.evaluate(OPS))
        P.adv(16)
    return out


def _never_doubled(frames, a, b):
    bad = [i * 16 for i, f in enumerate(frames) if f[a] > .5 and f[b] > .5]
    drop = max((max(frames[i][a], frames[i][b]) - max(frames[i + 1][a], frames[i + 1][b]) for i in range(len(frames) - 1)), default=0)
    return bad, drop


@timing
@pytest.mark.parametrize("motion", ["full", "lite"])
@pytest.mark.parametrize("frm,to", [("card", "radar"), ("radar", "card"), ("card", "trends"), ("trends", "radar")])
def test_swap_is_exit_then_enter(env, motion, frm, to):
    """逐 16ms：两张图从不同时 > .5；最清楚的那张逐帧不掉 > .3；退的 --d-exit-page 短于进的；终态只有一张可见；每张图最多一个动画。"""
    P = page(env, "zh", "ink", True, motion=motion, tab=frm)
    try:
        P.freeze()
        P.p.click(f".tab[data-k={to}]")
        P.adv(0)
        anims = P.p.evaluate("() => [...document.querySelectorAll('.pane')].map(p => p.getAnimations().length)")
        assert max(anims) <= 1, anims
        durs = P.p.evaluate(f"""() => ['{frm}', '{to}'].map(k => document.querySelector(`.pane[data-k=${{k}}]`).getAnimations()
            .map(a => [a.effect.getTiming().duration, a.effect.getTiming().delay])[0])""")
        assert durs[0][0] < durs[1][0] and durs[1][1] > 0, durs                          # 出比进短；新图等一会儿再进
        f = _frames(P)
        bad, drop = _never_doubled(f, frm, to)
        assert not bad and drop <= .3, (bad, drop, f)
        assert f[-1][to] == 1 and all(v == 0 for k, v in f[-1].items() if k != to), f[-1]
        if to == "card":
            assert P.p.evaluate("document.querySelector('.pane.scroll').scrollTop") == 0
        # 方向感：往右的页签从右边进（full 才有位移）
        if motion == "full":
            P.p.click(f".tab[data-k={frm}]")
            P.adv(100)
            t = P.p.evaluate(f"getComputedStyle(document.querySelector('.pane[data-k={frm}]')).transform")
            order = ["card", "radar", "trends"]
            dx = float(t.split(",")[4]) if t.startswith("matrix") else 0
            assert (dx > 0) == (order.index(frm) > order.index(to)), t
    finally:
        P.close()


@timing
@pytest.mark.parametrize("motion", ["full", "lite"])
def test_swap_interrupted_keeps_one_clear_figure(env, motion):
    """连点页签打断：任何时刻两张图不同时 > .5，最清楚的一张逐帧不掉 > .3，终态正确，每张图同一时刻最多一个动画。"""
    P = page(env, "zh", "ink", True, motion=motion)
    try:
        P.freeze()
        frames = []
        for to, wait in (("radar", 48), ("trends", 32), ("card", 144), ("radar", 16), ("card", 0)):
            P.p.click(f".tab[data-k={to}]")
            P.adv(0)
            assert max(P.p.evaluate("() => [...document.querySelectorAll('.pane')].map(p => p.getAnimations().length)")) <= 1
            for _ in range(wait // 16):
                frames.append(P.p.evaluate(OPS))
                P.adv(16)
        frames += _frames(P, 30)
        for f in frames:
            assert sorted(f.values())[-2] <= .5, f
        drops = [max(frames[i].values()) - max(frames[i + 1].values()) for i in range(len(frames) - 1)]
        assert max(drops) <= .3, drops
        assert frames[-1] == {"card": 1, "radar": 0, "trends": 0}
    finally:
        P.close()


@timing
@pytest.mark.parametrize("motion", ["full", "lite"])
def test_rapid_back_to_ranking_never_jumps_while_visible(env, motion):
    """排名滚到 150 → 八维 → 40ms 内回排名：排名图还看得见（没退完），不许回顶（看得见的跳）；退完（透明）后再回来才回顶。"""
    P = page(env, "zh", "ink", True, motion=motion)
    try:
        get = "(() => { const p = document.querySelector('.pane.scroll'); return [p.scrollTop, +getComputedStyle(p).opacity]; })()"
        P.p.evaluate("() => { document.querySelector('.pane.scroll').scrollTop = 150; }")
        P.freeze()
        P.p.click(".tab[data-k=radar]")
        P.adv(32)
        P.p.click(".tab[data-k=card]")
        prev = P.p.evaluate(get)
        assert prev[1] > .5, prev
        for _ in range(30):
            P.adv(16)
            cur = P.p.evaluate(get)
            assert cur[0] == prev[0] or prev[1] < .01, (prev, cur)                  # 只有透明时才允许变位置
            prev = cur
        assert prev == [150, 1], prev
        # 正常速度：退完了再回来 → 回顶
        P.p.click(".tab[data-k=radar]")
        P.adv(400)
        assert P.p.evaluate(get) == [150, 0]
        P.p.click(".tab[data-k=card]")
        assert P.p.evaluate(get)[0] == 0
    finally:
        P.close()


@timing
@pytest.mark.parametrize("how", ["tab", "drag"])
def test_after_pointer_focus_the_countdown_runs_and_polls_drop_hover(env, how):
    """真实时间：点页签（或 MINI_DIMS 开时在排名图上按下拖出）→ 移出 → 1.5 秒：线接着走、秒数在减、移出后的轮询都不带 hover:true，
    后端剩余时间在走（HOLD_TTL 能到期）。"""
    be = Backend(30.0)
    b, port = env
    st = E.state("zh", "ink", how == "drag", "full", left=30, total=60)

    def report(a):
        if a.get("hover"):
            be.hold({"on": True})
        s = {k: v for k, v in st.items() if k != "_theme"}
        s.update(secs_left=round(be.left(), 2), held=bool(be.held_at))
        if not a.get("full"):
            for k in ("head", "radar", "trends", "card", "card_motion"):
                s.pop(k, None)
        return s
    P = E.Page(b, port, st, api={"overlay_report": report, "overlay_hold": be.hold})
    try:
        P.settle()
        if how == "tab":
            P.p.locator(".tab[data-k=radar]").click()
        else:
            P.p.mouse.move(200, 150)
            P.p.mouse.down()
            P.p.mouse.move(600, 600, steps=4)
            P.p.mouse.up()
        P.p.mouse.move(600, 600)
        quiet(P.p, 300, "移开后等悬停那次 overlay_report 落地，基数之后的都不该再带 hover")
        n0, t0, left0 = len(P.calls), P.p.evaluate(SPOOL)[1], be.left()
        quiet(P.p, 2000, "移开后两秒：后续轮询都不该带 hover，倒计时照常走")
        wait_until(P.p, lambda: [c for c in P.calls[n0:] if c[0] == "overlay_report"])
        assert not P.p.evaluate(HELD)
        later = [c for c in P.calls[n0:] if c[0] == "overlay_report"]
        assert later and not any(c[1].get("hover") for c in later), later
        assert P.p.evaluate(SPOOL)[1] - t0 >= 1700
        assert left0 - be.left() >= 1.7 and not be.held_at
    finally:
        P.close()


@timing
def test_countdown_reaching_zero_never_refills(env):
    """真实时间：剩余 1.2 秒打开，走到 0 后后端还没发 closing：线一旦走空就一直空，不在满 / 空之间闪（QA M1）。"""
    be = Backend(1.2)
    b, port = env
    st = E.state("zh", "ink", False, "full", left=1.2, total=60)

    def report(a):
        s = {k: v for k, v in st.items() if k != "_theme"}
        s.update(secs_left=round(be.left(), 2))
        if not a.get("full"):
            for k in ("head", "radar", "trends", "card", "card_motion"):
                s.pop(k, None)
        return s
    P = E.Page(b, port, st, api={"overlay_report": report})
    try:
        seen, done = [], False
        end = time.monotonic() + 4.0
        while time.monotonic() < end:
            t = P.p.evaluate(SPOOL)[1]
            seen.append(t)
            if done:
                assert t >= 59999, seen[-10:]
            done = done or t >= 59999
            P.p.wait_for_timeout(50)
        assert done and P.n("overlay_report") >= 3, seen[-5:]
    finally:
        P.close()


@timing
@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_tab_ink_slides_to_the_selected_tab(env, motion):
    """下划线终点 = 选中页签的 x + 6 / 宽 − 12（±1px）；full 中途在两者之间；lite / off 第一帧就到终点。"""
    P = page(env, "en", "ink", motion=motion)
    try:
        want = P.p.evaluate("(() => { const b = document.querySelector('.tab[data-k=trends]'); return [b.offsetLeft + 6, b.offsetWidth - 12]; })()")
        P.freeze()
        P.p.click(".tab[data-k=trends]")
        P.adv(0)
        get = "(() => { const m = new DOMMatrix(getComputedStyle(document.querySelector('.ink')).transform); return [m.e, m.a]; })()"
        first = P.p.evaluate(get)
        if motion == "full":
            assert first[0] < want[0] - 1
            P.adv(112)
            mid = P.p.evaluate(get)
            assert first[0] < mid[0] < want[0]
            P.adv(200)
        end = P.p.evaluate(get)
        assert abs(end[0] - want[0]) <= 1 and abs(end[1] - want[1]) <= 1, (end, want)
        if motion != "full":
            assert first == end
    finally:
        P.close()


class Backend:
    """像 overlay.Overlay 那样算剩余秒数：悬停（overlay_hold / 轮询里的 hover）时停表，离开后接着走（不重新计时）。"""

    def __init__(self, left=30.0):
        self.deadline = time.monotonic() + left
        self.held_at = 0.0

    def hold(self, a):
        on = a.get("on")
        now = time.monotonic()
        if on and not self.held_at:
            self.held_at = now
        elif not on and self.held_at:
            self.deadline += now - self.held_at
            self.held_at = 0.0
        return True

    def left(self):
        return max(0.0, self.deadline - (self.held_at or time.monotonic()))


@timing
@pytest.mark.parametrize("how", ["mouse", "keyboard"])
def test_hold_stops_the_thread_and_resumes_without_restarting(env, how):
    """暂停 2 秒：秒数不变、线的 currentTime 不变、轮询带 hover:true；恢复后按剩余时间接着走。"""
    be = Backend(30.0)
    b, port = env
    st = E.state("zh", "ink", False, "full", left=30, total=60)

    def report(a):
        if a.get("hover"):
            be.hold({"on": True})
        s = {k: v for k, v in st.items() if k != "_theme"}
        s.update(secs_left=round(be.left(), 2), held=bool(be.held_at))
        if not a.get("full"):
            for k in ("head", "radar", "trends", "card", "card_motion"):
                s.pop(k, None)
        return s
    P = E.Page(b, port, st, api={"overlay_report": report, "overlay_hold": be.hold})
    try:
        P.settle()
        P.p.wait_for_timeout(300)
        ct = "document.getElementById('spool').getAnimations()[0].currentTime"
        if how == "mouse":
            P.p.mouse.move(200, 150)
        else:
            P.p.focus(".tab[data-k=card]")
        P.frame()                                                        # pause() 在下一帧落定
        t0, s0 = P.p.evaluate(ct), P.p.evaluate("document.getElementById('secs').textContent")
        P.p.wait_for_timeout(2200)
        assert abs(P.p.evaluate(ct) - t0) < 1 and P.p.evaluate("document.getElementById('secs').textContent") == s0
        assert P.n("overlay_report", hover=True) >= 1
        if how == "mouse":
            P.p.mouse.move(600, 600)
            P.p.evaluate("() => document.getElementById('card').dispatchEvent(new MouseEvent('mouseleave'))")
        else:
            P.p.evaluate("() => document.activeElement.blur()")
        P.p.wait_for_timeout(1500)
        t1 = P.p.evaluate(ct)
        assert 1200 <= t1 - t0 <= 1900, (t0, t1)                       # 接着走，没有重新计时、也没有跳回
        assert abs(be.left() - (60 - t1 / 1000)) < 0.6                  # 和后端的剩余时间一致
    finally:
        P.close()


@timing
def test_after_close_no_requests_and_no_hold(env):
    """ovClose 后 3 秒 /api 请求数 0（每秒轮询随退场停）；退场途中悬停不再发 overlay_hold。"""
    P = page(env, "zh", "ink")
    try:
        wait_until(P.p, lambda: P.n("overlay_report") >= 2)            # 加载那次 + 至少一次每秒轮询
        assert P.n("overlay_report") >= 2
        n_close = len(P.calls)
        P.p.evaluate("window.ovClose('timeout')")
        quiet(P.p, 100, "ovClose 之前已经发出的那次轮询（每秒一次）可能还在路上：让它落地再取基数")
        n = len(P.calls)
        # 关的那一刻到这里落地的只能是关之前发出的那一次 overlay_report，别的请求一条都不许有
        assert len(P.calls[n_close:n]) <= 1 and all(c[0] == "overlay_report" for c in P.calls[n_close:n]), P.calls[n_close:n]
        P.p.mouse.move(200, 150)
        quiet(P.p, 3000, "关了之后 3 秒内不该有任何 /api 请求，悬停也不发 overlay_hold")
        assert len(P.calls) == n, P.calls[n:]
    finally:
        P.close()


@timing
def test_idle_runs_only_the_countdown(env):
    """进场落定后，running 的动画只有倒计时那一根线（有限次、表达剩余时间）；暂停时 0 个。"""
    P = page(env, "zh", "ink", True)
    try:
        P.p.wait_for_timeout(600)
        run = """() => document.getAnimations().filter(a => a.playState === 'running').map(a => [a.effect.target.id, a.effect.getTiming().iterations])"""
        assert P.p.evaluate(run) == [["spool", 1]]
        P.p.mouse.move(200, 150)
        P.p.wait_for_timeout(300)
        assert P.p.evaluate(run) == []
    finally:
        P.close()
