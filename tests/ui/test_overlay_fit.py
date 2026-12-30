"""战报小窗页面跟着窗口大小走 + 四边四角拖动缩放（2026-12-27 George：「Windows 上小窗不够大、底部被盖住，以后不能再犯；能拖边角缩放」）。

- 尺寸 × DPR × 五种语言：卡片正好铺满可见区；页头 / 页签 / 秒数 / × / 图格每个元素都在窗口里（一个像素都不裁）；
  比 0.9 倍还小（不该出现，后端会补窗）→ 不再缩字、整页能滚到所有内容；等比缩放 k 和公式一致；
  最小的字（页头字号 × k）≥ 9 px，图里的字相对 1 倍不小于 0.9 倍（PM 1227 第 3 条）。
- 热区：四边 6px、四角 12px 换箭头；× / 页签 / 能滚时的滚动条槽优先（压在热区上照样点得到，PM 第 5 条）；
  热区里按下 → overlay_resize begin / move / end，且不冒泡到 pywebview 的「按住拖窗口」；松手、失焦、退场都收尾，不留半截拖动状态。

CI 子集（SEAMSTRESS_D1_CI_SUBSET=1，和 test_overlay_page.py 同一个开关）：尺寸矩阵只跑 DPR 1.25 × zh（外加 en 的两档小尺寸），图不缩小只跑 min / wide；热区类全跑。本地跑全矩阵。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import overlay_env as E  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

CI_SUBSET = os.environ.get("SEAMSTRESS_D1_CI_SUBSET") == "1"
LANGS = ("zh", "en", "es", "ja", "ko")
BW, BH, MIN_K, MAX_K = 436, 308, 0.9, 2.0
SIZES = {
    "base": (436, 308),
    "min": (393, 278),          # 0.9 倍（拖到最小）
    "winbug": (420, 269),       # 2026-12-27 CI 真 Windows 实测的可见区（修复前）：k 夹在 0.9 → 不裁，整页可滚
    "wide": (700, 308),         # 最扁：多出来的宽给图格（八维 / 走势居中，排名按宽铺满）
    "tall": (436, 560),         # 最高：多出来的高给图格（排名少滚）
    "x2": (872, 616),
    "huge": (1400, 900),        # k 夹在 2
    "tiny": (300, 200),         # 远小于下限：不再缩字，整页可滚
}
DPRS = (1, 1.25, 1.5)


def matrix(full, ci):
    assert set(ci) <= set(full), set(ci) - set(full)
    return [p for p in full if p in ci] if CI_SUBSET else list(full)


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.shutdown()


def page(env, size=(BW, BH), lang="zh", dpr=1, keys=("card", "radar", "trends"), dims=False, tab=None, settle=True, **kw):
    b, port = env
    st = E.state(lang, "ink", dims, "off", keys=keys)
    P = E.Page(b, port, st, dpr=dpr, size=size, tab=tab, **kw)
    if settle:
        P.settle()
    return P


FIT = """() => {
  const H = document.documentElement, k = +getComputedStyle(H).getPropertyValue('--ov-k');
  const vw = innerWidth, vh = innerHeight, R = e => e.getBoundingClientRect();
  const vis = e => { const s = getComputedStyle(e); if (s.display === 'none' || s.visibility === 'hidden') return false;
    const r = R(e); return r.width > 0 && r.height > 0 && !e.closest('[hidden]') && !e.closest('[aria-hidden="true"]'); };
  const els = [...document.querySelectorAll('#res, #meta .seg, .tab, #left, #x, .fig, .pane, .pane.fit img')].filter(vis);
  const box = e => { const r = R(e); return {id: e.id || e.className || e.tagName, l: r.left, t: r.top, r: r.right, b: r.bottom}; };
  const out = els.map(box).filter(b => b.l < -0.5 || b.t < -0.5 || b.r > vw + 0.5 || b.b > vh + 0.5);
  const fonts = [...document.querySelectorAll('#res, #meta, .tab, #secs')].filter(vis).map(e => parseFloat(getComputedStyle(e).fontSize) * k);
  const card = R(document.getElementById('card'));
  const se = document.scrollingElement;
  const pane = [...document.querySelectorAll('.pane')].find(p => p.getAttribute('aria-hidden') !== 'true');
  const img = pane && pane.querySelector('img');
  let shown = null;                                    // 图实际画出来的宽（contain / 按宽铺满）
  if (img && img.naturalWidth) { const pr = R(pane);
    shown = pane.classList.contains('scroll') ? R(img).width : Math.min(pr.width / img.naturalWidth, pr.height / img.naturalHeight) * img.naturalWidth; }
  return {k, vw, vh, fit: H.dataset.fit, out, minFont: Math.min(...fonts), card: [card.left, card.top, card.right, card.bottom],
          scroll: [se.scrollWidth, se.scrollHeight], shown, key: pane && pane.dataset.k};
}"""


def _k(vw, vh):
    return min(MAX_K, max(MIN_K, min(vw / BW, vh / BH)))


_BASE_SHOWN: dict = {}


def _base_shown(env, key):
    """1 倍（436×308）时这张图画出来多宽：其余尺寸的图不能比它的 0.9 倍还小（图里的字 1 倍约 10 px）。"""
    if key not in _BASE_SHOWN:
        P = page(env, tab=key)
        try:
            _BASE_SHOWN[key] = P.p.evaluate(FIT)["shown"]
        finally:
            P.close()
    return _BASE_SHOWN[key]


FULL = [(s, d, lang) for s in SIZES for d in DPRS for lang in LANGS]
CI = [(s, 1.25, "zh") for s in SIZES] + [("winbug", 1.25, "en"), ("min", 1.25, "en")]


@pytest.mark.parametrize("name,dpr,lang", matrix(FULL, CI))
def test_page_fills_the_window_and_nothing_is_cut(env, name, dpr, lang):
    vw, vh = SIZES[name]
    P = page(env, (vw, vh), lang, dpr)
    try:
        r = P.p.evaluate(FIT)
        k = _k(vw, vh)
        assert abs(r["k"] - k) < 1e-3, r
        assert r["minFont"] >= 9 - 1e-6, r                                  # 页头最小的字 ≥ 9 px
        if vw >= BW * MIN_K - 0.5 and vh >= BH * MIN_K - 0.5:
            # 正常范围：卡片正好铺满窗口（不留空带、不出界），每个元素都在窗口里，页面不滚
            assert r["fit"] == "ok", r
            assert all(abs(a - b) <= 0.6 for a, b in zip(r["card"], (0, 0, vw, vh))), r
            assert not r["out"], r
            assert r["scroll"][0] <= vw + 1 and r["scroll"][1] <= vh + 1, r
        else:
            # 比下限还小：不再缩，整页能滚到卡片的右下角（内容一个像素都不裁，只是要滚）
            assert r["fit"] == "over", r
            assert r["scroll"][0] >= BW * MIN_K - 1 and r["scroll"][1] >= BH * MIN_K - 1, r
    finally:
        P.close()


@pytest.mark.parametrize("key", ["card", "radar", "trends"])
@pytest.mark.parametrize("name", matrix(list(SIZES), ["min", "wide"]))
def test_figures_never_shrink_below_09(env, name, key):
    """图里的字：任何尺寸下，每张图画出来都不小于 1 倍时的 0.9（≈ 9 px）；窗口变大图跟着变大。"""
    base = _base_shown(env, key)
    P = page(env, SIZES[name], tab=key)
    try:
        r = P.p.evaluate(FIT)
        assert r["key"] == key and r["shown"] >= base * MIN_K - 0.5, (r, base)
        if name in ("x2", "huge"):
            assert r["shown"] > base * 1.5, (r, base)
    finally:
        P.close()


def test_resizing_the_window_relayouts_without_reload(env):
    """拖动中窗口连续变大小：同一个页面跟着重排（不重新加载、不重新进场），停下来时仍正好铺满。"""
    P = page(env)
    try:
        P.p.evaluate("() => { window.__boots = 0; }")
        for w, h in ((500, 340), (620, 420), (393, 278), (700, 308)):
            P.p.set_viewport_size({"width": w, "height": h})
            P.frame()
            r = P.p.evaluate(FIT)
            assert r["fit"] == "ok" and not r["out"] and abs(r["k"] - _k(w, h)) < 1e-3, (w, h, r)
        assert P.n("overlay_report", full=True) == 1                       # 没有因为变大小重新加载
    finally:
        P.close()


# ---------------------------------------------------------------- 热区
def _rz(P):
    return P.p.evaluate("() => document.documentElement.dataset.rz || ''")


@pytest.mark.parametrize("pt,edge", [
    ((-2, -2), "se"), ((1, 1), "nw"), ((-2, 1), "ne"), ((1, -2), "sw"),
    ((200, 2), "n"), ((200, -2), "s"), ((2, 150), "w"), ((-2, 20), "e"),
    ((200, 150), ""), ((10, 150), ""),
])
def test_edges_and_corners_show_resize_cursors(env, pt, edge):
    P = page(env, keys=("radar", "trends"))
    try:
        x = pt[0] if pt[0] >= 0 else BW + pt[0]
        y = pt[1] if pt[1] >= 0 else BH + pt[1]
        P.p.mouse.move(x, y)
        P.frame()
        assert _rz(P) == edge
        if edge:
            cur = P.p.evaluate(f"() => getComputedStyle(document.elementFromPoint({x}, {y})).cursor")
            assert cur.endswith("resize"), cur
    finally:
        P.close()


@pytest.mark.parametrize("name", ["min", "base", "x2"])
def test_close_button_beats_the_hot_zones(env, name):
    """× 靠着右上角：按钮上的每一点都不算热区（0.9 倍时它的上沿压进上边 6px 热区里），点它照样关闭、不开始缩放。"""
    vw, vh = SIZES[name]
    P = page(env, (vw, vh))
    try:
        hits = P.p.evaluate("""() => { const b = document.getElementById('x'), r = b.getBoundingClientRect(), out = [];
          for (let x = Math.ceil(r.left); x < r.right; x += 2) for (let y = Math.ceil(r.top); y < r.bottom; y += 2) {
            const e = document.elementFromPoint(x + 0.5, y + 0.5); if (e && b.contains(e)) out.push([x + 0.5, y + 0.5]); }
          return out; }""")
        assert hits
        for x, y in hits[::3] + [hits[0], hits[-1]]:
            P.p.mouse.move(x, y)
            assert _rz(P) == "", (x, y)
        P.p.mouse.click(*hits[len(hits) // 2])
        P.p.wait_for_timeout(150)
        assert P.n("overlay_close") == 1 and P.n("overlay_resize") == 0
    finally:
        P.close()


@pytest.mark.parametrize("name,dpr", [("min", 1.25), ("base", 1), ("x2", 1.5)])
def test_tabs_near_the_top_edge_still_click(env, name, dpr):
    P = page(env, SIZES[name], dpr=dpr)
    try:
        pts = P.p.evaluate("() => [...document.querySelectorAll('.tab')].map(t => { const r = t.getBoundingClientRect(); return [(r.left + r.right) / 2, r.top + 0.5, t.dataset.k]; })")
        for x, y, k in pts:
            P.p.mouse.move(x, y)
            assert _rz(P) == "", (x, y)                                    # 页签上不换缩放箭头
            P.p.mouse.click(x, y)
            P.frame()
            assert P.p.evaluate(f"() => document.querySelector('.tab[data-k=\"{k}\"]').getAttribute('aria-selected')") == "true"
        assert P.n("overlay_resize") == 0
    finally:
        P.close()


def test_scrollbar_gutter_wins_over_the_right_edge(env):
    """排名页签能滚时，右边 6px 和滚动条槽重叠：留给滚动（不换箭头、按下不缩放）；不能滚的页签（八维）右边照常是热区。"""
    P = page(env, dims=True, tab="card")
    try:
        can = P.p.evaluate("() => { const p = document.querySelector('.pane.scroll'); return p.scrollHeight - p.clientHeight > 1; }")
        assert can
        P.p.mouse.move(BW - 3, 150)
        P.frame()
        assert _rz(P) == ""
        P.p.mouse.down()
        P.p.mouse.up()
        assert P.n("overlay_resize") == 0
        P.p.click('.tab[data-k="radar"]')
        P.settle()
        P.p.mouse.move(BW - 3, 150)
        P.frame()
        assert _rz(P) == "e"
    finally:
        P.close()


EASY_DRAG = """() => { window.__drags = 0; window.addEventListener('mousedown', () => { window.__drags++; }); }"""


def test_drag_corner_sends_begin_move_end_and_never_drags_the_window(env):
    P = page(env)
    try:
        P.p.evaluate(EASY_DRAG)                       # 和 pywebview customize.js 一样：window 上冒泡阶段的 mousedown = 拖窗口
        P.p.mouse.move(BW - 2, BH - 2)
        P.p.mouse.down()
        for i in range(1, 6):
            P.p.mouse.move(BW - 2 + 6 * i, BH - 2 + 4 * i)
            P.frame()
        P.p.mouse.up()
        quiet(P.p, 150, "松手之后只该有一个 end，不该再补 move")
        wait_until(P.p, lambda: [c for c in P.calls if c[0] == "overlay_resize" and c[1].get("phase") == "end"])
        E_ = [c for c in P.calls if c[0] == "overlay_resize"]
        assert E_[0][1] == {"phase": "begin", "edge": "se", "vw": BW, "vh": BH}, E_
        moves = [c[1] for c in E_ if c[1].get("phase") == "move"]
        assert moves and moves[-1] == {"phase": "move", "dx": 30, "dy": 20, "seq": 1}, E_          # 最后一帧先到，再 end
        assert E_[-1][1] == {"phase": "end", "seq": 1} and sum(c[1].get("phase") == "end" for c in E_) == 1, E_
        assert P.p.evaluate("() => window.__drags") == 0                    # 没有冒泡到「拖窗口」
        assert P.n("overlay_hold", on=True) >= 1                            # 拖动中算停着（倒计时暂停）
        # 中间按下：照常拖窗口，不缩放
        P.p.mouse.move(200, 150)
        P.p.mouse.down()
        P.p.mouse.up()
        assert P.p.evaluate("() => window.__drags") == 1
        quiet(P.p, 150, "中间按下是拖窗口：不该发 overlay_resize")
        assert len([c for c in P.calls if c[0] == "overlay_resize"]) == len(E_)
    finally:
        P.close()


@pytest.mark.parametrize("how", ["blur", "close", "nobutton"])
def test_interrupted_drag_ends_cleanly(env, how):
    """拖到一半游戏抢走焦点 / 小窗被叫关 / 松手事件丢了（下一次移动时没按着键）：都当松手，不留半截拖动状态。"""
    P = page(env)
    try:
        P.p.mouse.move(2, 150)
        P.p.mouse.down()
        P.p.mouse.move(-20, 150)
        P.frame()
        if how == "blur":
            P.p.evaluate("() => dispatchEvent(new Event('blur'))")
        elif how == "close":
            P.p.evaluate("() => window.ovClose('phase')")
        else:
            P.p.evaluate("() => dispatchEvent(new PointerEvent('pointermove', {clientX: 5, clientY: 150, buttons: 0, pointerType: 'mouse'}))")
        quiet(P.p, 150, "当松手收尾：只该有一个 end")
        wait_until(P.p, lambda: [c for c in P.calls if c[0] == "overlay_resize" and c[1].get("phase") == "end"])
        ends = [c for c in P.calls if c[0] == "overlay_resize" and c[1].get("phase") == "end"]
        assert len(ends) == 1, P.calls
        assert _rz(P) == ""
        if how != "close":
            P.p.mouse.up()
            P.p.mouse.move(200, 150)
            P.p.mouse.move(210, 150)
            P.frame()
            n = len([c for c in P.calls if c[0] == "overlay_resize"])
            P.p.mouse.move(220, 160)
            quiet(P.p, 150, "收尾之后的移动不该再当拖动发 overlay_resize")
            assert len([c for c in P.calls if c[0] == "overlay_resize"]) == n      # 之后的移动不再当拖动
    finally:
        P.close()


def test_backend_refusal_aborts_the_drag(env):
    """后端说不能缩放（窗口正在关 / 取不到窗口矩形）：页面不发 move，立刻收尾。"""
    P = page(env, api={"overlay_resize": False})   # begin 返回 False = 不能拖
    try:
        P.p.mouse.move(BW - 2, BH - 2)
        P.p.mouse.down()
        P.p.mouse.move(BW + 30, BH + 30)
        P.p.wait_for_timeout(100)
        P.p.mouse.move(BW + 40, BH + 40)
        P.p.mouse.up()
        quiet(P.p, 100, "begin 被拒：之后不该再发 move / end")
        wait_until(P.p, lambda: [c for c in P.calls if c[0] == "overlay_resize"])
        phases = [c[1].get("phase") for c in P.calls if c[0] == "overlay_resize"]
        assert phases == ["begin"], phases
    finally:
        P.close()


def test_edge_hover_tells_the_backend_only_on_change(env):
    """进 / 出热区才发 overlay_edge（Mac 用它暂时关掉原生拖窗口），在热区里移动不重复发。"""
    P = page(env)
    try:
        for x in (2, 3, 4, 3):
            P.p.mouse.move(x, 150)
        P.p.mouse.move(200, 150)
        P.p.mouse.move(201, 150)
        P.frame()
        quiet(P.p, 50, "热区里移动不该重复发 overlay_edge")
        wait_until(P.p, lambda: len([c for c in P.calls if c[0] == "overlay_edge"]) >= 2)
        assert [c[1] for c in P.calls if c[0] == "overlay_edge"] == [{"on": True}, {"on": False}]
    finally:
        P.close()


SLOW_MOVES = """() => { const f = window.fetch; window.fetch = (u, o) => {
  const slow = String(u).endsWith('/api/overlay_resize') && o && o.body && JSON.parse(o.body).phase === 'move';
  return slow ? new Promise(r => setTimeout(r, 250)).then(() => f(u, o)) : f(u, o); }; }"""


def test_release_while_a_move_is_in_flight_then_drag_again(env):
    """reviewer 1227 P1：松手时还有一条 move 在路上 → 等它回来、补最后一帧、再 end（同一个序号）；
    紧接着第二次拖动用新序号，第一次晚到的请求不会串到第二次上。"""
    P = page(env)
    seq = {"n": 0}

    def resize(a):
        if a.get("phase") == "begin":
            seq["n"] += 1
            return seq["n"]
        return True
    P.api["overlay_resize"] = resize
    try:
        P.p.evaluate(SLOW_MOVES)
        P.p.mouse.move(BW - 2, BH - 2)
        P.p.mouse.down()
        P.p.mouse.move(BW + 8, BH + 3)
        P.p.wait_for_timeout(40)
        P.p.mouse.move(BW + 18, BH + 8)
        P.p.mouse.up()                                     # 第一条 move 还在路上
        P.p.mouse.move(2, 150)
        P.p.mouse.down()                                   # 立刻第二次拖动（左边）
        P.p.mouse.move(-10, 150)
        P.p.mouse.up()
        quiet(P.p, 900, "第一次晚到的 move 回来、补帧、end 都走完，再数 end 的条数")
        wait_until(P.p, lambda: sum(c[1].get("phase") == "end" for c in [c for c in P.calls if c[0] == "overlay_resize"]) >= 2)
        calls = [c[1] for c in P.calls if c[0] == "overlay_resize"]
        one = [c for c in calls if c.get("seq") == 1]
        two = [c for c in calls if c.get("seq") == 2]
        assert one[-1] == {"phase": "end", "seq": 1} and one[-2] == {"phase": "move", "dx": 20, "dy": 10, "seq": 1}, calls
        assert two[-1] == {"phase": "end", "seq": 2} and two[-2] == {"phase": "move", "dx": -12, "dy": 0, "seq": 2}, calls
        assert sum(c.get("phase") == "end" for c in calls) == 2, calls
    finally:
        P.close()


@pytest.mark.parametrize("name", ["wide", "base", "tall"])
def test_ranking_card_never_shows_less_when_the_window_grows(env, name):
    """tester 1227：拉宽后排名整卡按宽铺满会让看得见的行变少。现在宽度停在设计稿比例允许的宽度、左右居中：
    任何尺寸下看得见的那一截（图格高 / 图宽）不少于 1 倍时。"""
    def seen(P):
        return P.p.evaluate("""() => { const p = document.querySelector('.pane.scroll'), i = p.querySelector('img');
          const r = p.getBoundingClientRect(), ir = i.getBoundingClientRect();
          return {frac: r.height / ir.width, cx: (ir.left + ir.right) / 2 - (r.left + r.right - 7) / 2}; }""")
    P0 = page(env, dims=True, tab="card")
    try:
        base = seen(P0)["frac"]
    finally:
        P0.close()
    P = page(env, SIZES[name], dims=True, tab="card")
    try:
        r = seen(P)
        assert r["frac"] >= base - 1e-3, (r, base)
        assert abs(r["cx"]) <= 1.5, r                                   # 左右居中
    finally:
        P.close()
