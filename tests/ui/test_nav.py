"""E.13 / F.1 test_nav（U3；N1 / 2.0.3 改写）：nav.js 主屏切换的 Python Playwright 版（plan Amendment 7：可代替 test_nav.spec.ts，但必须实际执行）。

N1：顶栏切换器删除；鼠标切屏只有"从左往右"一种方向（拖动 / 触控板往右扫 / 左缘把手），永远切到另一页，新屏从左边剪开进来；
针织成就整页打开时任何入口都先瞬时关页面再切（原 bug 的回归测试见 test_sw_open_any_switch_closes_page_first）。

真实的 seamstress/ui/index.html 由 http.server 提供，/api/** 用桩（F.2 的做法）。时钟用 motion.js 的 __moManual + __moAdv 冻结、逐帧推进，
所以时长断言是确定的（不靠 sleep）。gate U2 → U3 第 6、7 条逐条对应下面的测试。
"""
import json
import os
import socket
import subprocess
import sys
import time

import pytest
sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

UI = os.path.join(os.path.dirname(__file__), "..", "..", "seamstress", "ui")
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
GROUPS = [("client", ["lobby", "matchmaking", "champ_select"]),
          ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
          ("fight", ["solo_kill", "double_kill", "triple_kill", "quadra_kill", "pentakill", "last_alive", "ally_wipe", "enemy_wipe"]),
          ("result", ["victory", "defeat"])]
MOMENTS = [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "playlist" if k % 2 else "",
                                   "ref": "", "label": "Song" if k % 2 else "", "count": 3 if k % 2 else 0, "tarot": None}
                                  for k, i in enumerate(ids)]} for g, ids in GROUPS]
# 排除表（E.13）：与 nav.js 的 NOSWIPE 一致，另有测试核对
NOSWIPE_PARTS = ["button:not(.seam-handle)", "a", "input", "select", "textarea", "label", "[draggable=true]", "[role=slider]",
                 ".tcard", ".tslot", ".imp", ".drawer", "header", "[data-noswipe]"]


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def server():
    port = _free_port()
    p = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", os.path.abspath(UI)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), .2).close()
            break
        except OSError:
            time.sleep(.05)
    yield port
    p.terminate()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        kw = {"executable_path": CHROME} if os.path.exists(CHROME) else {}
        b = pw.chromium.launch(**kw)
        yield b
        b.close()


class App:
    def __init__(self, browser, port, w=960, h=640, motion="full", page="music", lang="zh", manual=True, general=None):
        self.ctx = browser.new_context(viewport={"width": w, "height": h})
        self.p = self.ctx.new_page()
        self.errs, self.saved = [], []
        self.p.on("pageerror", lambda e: self.errs.append(str(e)))
        S = {"general": {"language": lang, "player_confirmed": True, "motion_level": motion, "platform": "linux", "nav_page": page},
             "moments": {}, "groups": [], "players": [], "version": "2.0.3"}
        S["general"].update(general or {})
        self.S = S

        def route(r):
            name = r.request.url.split("/api/")[1].split("?")[0]
            if name == "settings_get":
                body = {"ok": True, "data": S}
            elif name == "settings_save":
                a = json.loads(r.request.post_data or "{}")
                S["general"].update(a.get("general") or {})
                self.saved.append(a)
                body = {"ok": True, "data": S}
            elif name == "moments":
                body = {"ok": True, "data": MOMENTS}
            else:
                body = {"ok": False, "error": "stub"}
            r.fulfill(status=200, content_type="application/json", body=json.dumps(body))
        self.p.route("**/api/**", route)
        self.p.goto(f"http://127.0.0.1:{port}/index.html")
        self.p.wait_for_function("() => window.NAV && document.querySelectorAll('.card').length > 0 && document.querySelector('[id$=-lod1]')")
        self.p.evaluate("""() => { document.getElementById('splash')?.remove(); document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on'));
                                   document.querySelector('#wizard')?.remove(); }""")
        if manual:
            self.p.evaluate("() => { window.__moManual = true; }")

    def js(self, code, arg=None):
        return self.p.evaluate(code, arg)

    def adv(self, ms, step=16):
        self.js("([a, b]) => __moAdv(a, b)", [ms, step])

    def state(self):
        return self.js("""() => ({page: NAV.page, busy: NAV.busy(), tier: NAV.lastTier || null,
            cut: document.querySelectorAll('.mo-layer .nav-cut').length,
            rots: document.querySelectorAll('.mo-layer .nav-cut .rot').length,
            track: document.querySelector('#track').style.transform})""")

    def free_point(self, scope=None, x0=.12, x1=.45):
        """当前屏（或 scope）左半边上一个不在排除表里的点（N1：只在软件左半边起手）。"""
        return self.js("""([scope, x0, x1]) => { const r = document.querySelector('#screens').getBoundingClientRect(), sc = scope || '#scr-' + NAV.page;
            for (let y = r.top + 40; y < r.bottom - 40; y += 7) for (let x = r.left + r.width * x0; x < r.left + r.width * x1; x += 9) {
              const e = document.elementFromPoint(x, y); if (e && e.closest(sc) && !e.closest(NAV.NOSWIPE)) return [x, y]; }
            return null; }""", [scope, x0, x1])

    def drag(self, dx, dy=0, steps=12, ms_per_step=0, at=None):
        x, y = at or self.free_point()
        m = self.p.mouse
        m.move(x, y)
        m.down()
        for i in range(1, steps + 1):
            m.move(x + dx * i / steps, y + dy * i / steps)
            if ms_per_step:
                self.adv(ms_per_step, ms_per_step)
        m.up()

    def close(self):
        assert not self.errs, self.errs
        self.ctx.close()


@pytest.fixture
def app(browser, server):
    made = []

    def make(**kw):
        a = App(browser, server, **kw)
        made.append(a)
        return a
    yield make
    for a in made:
        a.close()


# ---------------- 起始状态 / 无障碍（条件 6；N1 第 2 条） ----------------
TX = "() => new DOMMatrix(getComputedStyle(document.querySelector('#track')).transform).m41"


def test_start_state_no_switcher_regions_inert_and_overscroll(app):
    a = app()
    s = a.js("""() => { const m = document.querySelector('#scr-music'), p = document.querySelector('#scr-party');
        return {sw: !!document.querySelector('#navsw, header [role=tab], header [role=tablist], #tab-music, #tab-party'),
          role: [m.getAttribute('role'), p.getAttribute('role')], label: [m.getAttribute('aria-label'), p.getAttribute('aria-label')],
          inert: [m.inert, p.inert], aria: [m.getAttribute('aria-hidden'), p.getAttribute('aria-hidden')],
          osx: [getComputedStyle(document.documentElement).overscrollBehaviorX, getComputedStyle(document.body).overscrollBehaviorX],
          handles: [...document.querySelectorAll('.seam-handle')].map(h => { const r = h.getBoundingClientRect(), sr = h.closest('.screen').getBoundingClientRect();
            return [h.dataset.to, r.width, r.height, h.closest('.screen').id, r.left - sr.left, h.getAttribute('aria-label'), h.title]; }),
          hdr: [document.querySelector('header').scrollWidth, document.querySelector('header').clientWidth]}; }""")
    assert not s["sw"], "顶栏切换器应已删除"
    assert s["role"] == ["region", "region"] and s["label"] == ["配乐", "组排"]
    assert s["inert"] == [False, True] and s["aria"] == [None, "true"]
    assert s["osx"] == ["none", "none"]
    # 接缝把手：每屏一个、都在左缘（滑动固定从左往右）；热区 ≥ E.13 的 12 × 64（分镜 8.0：--seam-hit 24 × 120）；读屏名说清楚用法和快捷键
    assert sorted(h[0] for h in s["handles"]) == ["music", "party"]
    for to, w, h, scr, left, label, title in s["handles"]:
        assert w >= 12 and h >= 64 and scr == ("scr-music" if to == "party" else "scr-party") and left == 0
        assert label == title and "从左往右滑" in label and ("Ctrl+2" if to == "party" else "Ctrl+1") in label
    assert s["hdr"][0] <= s["hdr"][1], "顶栏在 960 宽溢出"


def test_restore_nav_page_without_animation(app):
    a = app(page="party")
    s = a.state()
    assert s["page"] == "party" and not s["busy"] and s["cut"] == 0 and "-50%" in s["track"]
    assert a.js("() => [document.querySelector('#scr-music').inert, document.querySelector('#scr-party').inert]") == [True, False]
    assert a.saved == []


# ---------------- N1 第 1 条（原 bug 的回归测试）：针织成就整页打开时，任何入口先关页面、立刻切 ----------------
def _sw(a):
    a.js("() => SW.open()")
    a.p.wait_for_function("() => SW.isOpen() && document.querySelector('#sw.on')")


def test_sw_open_any_switch_closes_page_first(app):
    """George 2026-12-08：点进针织成就，再点切换，只出现一根线左右晃，没有切换。
    修复后：同一个调用里页面已经关掉（不是播关闭动画），转场在看得见的下层上播，并且确实切到了组排。"""
    a = app()
    _sw(a)
    a.js("() => NAV.go('party', 'click')")             # 鼠标入口（原来的切换器 / 战报跳转都走这里）
    s = a.js("() => ({open: SW.isOpen(), on: document.querySelector('#sw').classList.contains('on'), page: NAV.page, busy: NAV.busy(), tier: NAV.lastTier})")
    assert s == {"open": False, "on": False, "page": "party", "busy": True, "tier": "full"}, s
    assert a.state()["cut"] == 1                     # 剪刀转场在下层播（页面已关，看得见）
    a.adv(640)
    s = a.state()
    assert s["page"] == "party" and not s["busy"] and s["cut"] == 0 and "-50%" in s["track"]


def test_sw_open_switch_to_lower_page_only_closes(app):
    """目标就是下层当前页：只关页面，不播转场、不写回。"""
    a = app()
    _sw(a)
    a.js("() => NAV.go('music', 'click')")
    s = a.state()
    assert not a.js("() => SW.isOpen()") and s["page"] == "music" and not s["busy"] and s["cut"] == 0
    assert a.saved == []


def test_sw_open_keyboard_closes_then_fade(app):
    """键盘入口照旧：先关页面，键盘档淡入淡出，从不出剪刀。"""
    a = app(page="party")
    _sw(a)
    a.p.keyboard.press("Control+1")
    s = a.state()
    assert not a.js("() => SW.isOpen()") and s["page"] == "music" and s["tier"] == "fade" and s["cut"] == 0 and s["rots"] == 0
    a.adv(160)
    assert not a.state()["busy"]


# ---------------- 三档（条件 7）：.mo-layer 节点与时长 ----------------
def test_first_switch_is_full_scissors_600ms_then_layer_empty(app):
    a = app()
    a.js("() => document.querySelector('#scr-music .seam-handle').dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 1}))")
    s = a.state()
    assert s["tier"] == "full" and s["cut"] == 1 and s["page"] == "party"
    a.adv(160)
    s = a.state()
    assert s["rots"] == 2, "完整档：r3.5 剪刀两半（lod1 / lod0）"
    assert a.js("() => NAV.lastFrame.op") > .9
    a.adv(416)                                    # 576ms：还在走
    assert a.state()["busy"]
    a.adv(48)                                     # 624ms > --d-seam
    s = a.state()
    assert not s["busy"] and s["cut"] == 0 and "-50%" in s["track"]
    assert a.js("() => document.querySelector('#track').classList.contains('rev')") is False     # 结束时排回静止顺序
    assert a.saved == [{"general": {"nav_page": "party"}}]
    assert a.js("() => [document.querySelector('#scr-music').inert, document.querySelector('#scr-party').inert, document.querySelector('#scr-music').getAttribute('aria-hidden')]") == [True, False, "true"]
    assert a.js("() => document.querySelector('#nav-live').textContent")


def test_full_cut_scissors_reach_bottom_while_track_moves(app):
    """F.3 验收句：剪刀到底（300ms 末剪）时轨道还在移动；剪刀每帧步长 ≤ 剪刀高 40%（N1，含"合拢时向前咬"的调制）；
    PM 终审 N2：任何一帧可见的切口（切缝、蕾丝 / 毛边的裁剪高度）都不超过刃交点到过的最低处。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    fr = []
    for _ in range(38):
        a.adv(16)
        fr.append(a.js("() => ({...NAV.lastFrame, sh: NAV.lastGeo.sh, B: NAV.lastGeo.B, T: NAV.lastGeo.T})"))
    at300 = [f for f in fr if 296 <= f["t"] <= 304][0]
    assert 5 < at300["track"] < 95
    assert fr[-1]["track"] > 99
    sh = fr[0]["sh"]
    for f0, f1 in zip(fr, fr[1:]):
        if f1["t"] <= 300:
            assert abs(f1["py"] - f0["py"]) <= .4 * sh + .01, (f0, f1)
    for f in fr:
        assert f["cut"] <= f["mx"] + .01 and f["slit"] <= f["mx"] + .01 and f["clip"] <= f["mx"] + .01, f
    tip = [f for f in fr if f["cut"] >= f["B"] - 2.6]
    assert tip and tip[0]["t"] <= 320
    assert all(f["cut"] <= f["B"] - 1.9 for f in fr)          # 切口停在刃尖（离布底 2px），不"补到底"


@pytest.mark.parametrize("frm", ["music", "party"])
def test_full_cut_opens_from_the_left_first_frame(app, frm):
    """N1：两个方向都是"接缝从左缘往右走、新屏从左边剪开进来"；第 0 帧画面不变（反转顺序的同一帧轨道停在旧屏上）。
    R2：剪刀 0ms 出现，第一帧轨道位移 ≤ 8px；接缝单调往右。"""
    a = app(page=frm)
    a.js("() => { window.__f0 = null; }")
    to = "party" if frm == "music" else "music"
    a.js(f"() => NAV.go('{to}', 'wheel')")
    r = a.js("() => ({rev: document.querySelector('#track').classList.contains('rev'), m41: new DOMMatrix(document.querySelector('#track').style.transform).m41, W: document.querySelector('#screens').getBoundingClientRect().width})")
    assert r["rev"] == (frm == "music") and abs(r["m41"] + r["W"]) < .5, r     # 旧屏排在右半、轨道停在它上面
    a.adv(16)
    f = a.js("() => ({...NAV.lastFrame, W: NAV.lastGeo.W})")
    assert f["op"] > .3 and f["track"] / 100 * f["W"] <= 8 and f["bx"] <= 8, f
    bxs = []
    for _ in range(36):
        a.adv(16)
        bxs.append(a.js("() => NAV.lastFrame.bx"))
    assert all(b1 >= b0 - .01 for b0, b1 in zip(bxs, bxs[1:])) and bxs[-1] > .99 * f["W"], bxs
    a.adv(64)
    assert a.state()["page"] == to and not a.state()["busy"]


def test_full_cut_rhythm_three_snips_then_final(app):
    """淘汰 ①：3 短剪每次合到 0°；末剪先张到 42°（比短剪大），再一次合拢；末剪合拢后铆钉上叠一次雾环，--d-seam 之内收尾。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    ths, rings = [], 0
    for _ in range(150):
        a.adv(4, 4)
        f = a.js("() => [NAV.lastFrame.t, NAV.lastFrame.th, document.querySelectorAll('.nav-mist').length]")
        ths.append(f[:2])
        rings = max(rings, f[2])
        if f[0] >= 600:
            break
    snips = [x for t, x in ths if 40 <= t < 220]
    assert min(snips) < 1 and max(snips) <= 30.01
    assert max(x for t, x in ths if 220 <= t <= 300) > 41
    assert [x for t, x in ths if t >= 300][0] < .5
    assert rings == 1
    a.adv(16)
    assert a.js("() => document.querySelectorAll('.nav-mist, .mo-mist').length") == 0 and not a.state()["busy"]


def test_click_tier_after_first_has_no_scissors(app):
    """R7 / Improver 淘汰 ② / PM 终审：启动后第一次之后的点击没有剪刀节点；接缝从左往右滑过；--d-slow 结束。"""
    a = app()
    a.js("() => NAV.go('party', 'click')")
    a.adv(640)
    a.js("() => NAV.go('music', 'click')")
    s = a.state()
    assert s["tier"] == "click" and s["rots"] == 0
    bxs = []
    for _ in range(19):
        a.adv(16)
        r = a.js("""() => [document.querySelectorAll('.mo-layer .nav-cut .rot, .mo-layer .nav-cut use, .mo-layer [id*=lod], .mo-layer .nav-snap').length, NAV.lastFrame.bx]""")
        assert r[0] == 0, r
        bxs.append(r[1])
    assert all(b1 >= b0 - .01 for b0, b1 in zip(bxs, bxs[1:])) and bxs[0] < 100
    assert a.state()["busy"]                        # 304ms 仍在走
    a.adv(32)
    s = a.state()
    assert not s["busy"] and s["cut"] == 0 and s["page"] == "music"


def test_keyboard_shortcut_is_fade_no_scissors(app):
    a = app()
    a.p.keyboard.press("Control+2")
    s = a.state()
    assert s["page"] == "party" and s["tier"] == "fade" and s["cut"] == 0
    a.adv(128)
    assert a.state()["busy"] and a.state()["cut"] == 0
    a.adv(32)
    assert not a.state()["busy"]
    a.p.keyboard.press("Control+ArrowLeft")
    assert a.state()["page"] == "music" and a.state()["tier"] == "fade"
    a.adv(160)
    a.p.keyboard.press("Control+1")                 # 已在配乐：什么都不做
    assert a.state()["page"] == "music" and not a.state()["busy"]


def test_shortcuts_ignored_in_inputs(app):
    a = app()
    a.js("() => { const i = document.createElement('input'); i.id = 'tmp-in'; document.querySelector('#scr-music').append(i); i.focus(); }")
    a.p.keyboard.press("Control+2")
    assert a.state()["page"] == "music"


def test_third_switch_within_10s_downgrades(app):
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    a.adv(640)
    a.js("() => NAV.go('music', 'wheel')")
    assert a.state()["tier"] == "full"
    a.adv(640)
    a.js("() => NAV.go('party', 'wheel')")         # 10 秒内第 3 次
    assert a.state()["tier"] == "click"
    a.adv(10000)
    a.js("() => NAV.go('music', 'wheel')")
    assert a.state()["tier"] == "full"


def test_interrupt_jumps_to_end_state(app):
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    a.adv(160)
    a.js("() => NAV.go('music', 'key')")
    s = a.state()
    assert s["page"] == "music" and s["tier"] == "fade" and s["cut"] == 0
    a.adv(160)
    s = a.state()
    assert not s["busy"] and s["track"] in ("", "none")
    assert a.js("() => document.querySelector('#track').classList.contains('rev')") is False


def test_lite_is_fade_out_then_in_150ms(app):
    a = app(motion="lite")
    a.js("() => NAV.go('party', 'wheel')")
    assert a.state()["tier"] == "lite" and a.state()["cut"] == 0
    seen = []
    for _ in range(9):
        a.adv(16)
        o = a.js("""() => { const m = document.querySelector('#scr-music'), p = document.querySelector('#scr-party');
            return [+getComputedStyle(m).opacity, +getComputedStyle(p).opacity, new DOMMatrix(getComputedStyle(document.querySelector('#track')).transform).m41]; }""")
        # 没有位移（含 lite 全局 transition-duration 带出的 CSS 滑动）：轨道只在 0 和 −一屏宽 之间瞬间换
        assert o[2] in (0, -960), o
        # 任何一帧都不叠印：轨道没换时只看得见旧屏（新屏在视口外），换过之后只看得见新屏
        seen.append(o)
    assert any(o[2] == 0 and o[0] < .9 for o in seen) and any(o[2] == -960 and 0 < o[1] < 1 for o in seen)    # 先出后进
    a.adv(16)
    assert not a.state()["busy"]


def test_off_is_instant(app):
    a = app(motion="off")
    a.js("() => NAV.go('party', 'wheel')")
    s = a.state()
    assert s["tier"] == "off" and not s["busy"] and s["cut"] == 0 and "-50%" in s["track"]


# ---------------- 拖动（条件 6；N1 第 3 条：只"从左往右"，永远切到另一页） ----------------
@pytest.mark.parametrize("frm", ["music", "party"])
def test_left_to_right_drag_toggles_to_the_other_page(app, frm):
    a = app(page=frm)
    a.drag(.30 * 960)
    a.adv(640)
    s = a.state()
    assert s["page"] == ("party" if frm == "music" else "music") and not s["busy"] and s["cut"] == 0 and s["tier"] == "drag-commit"
    assert a.js("() => document.querySelector('#track').classList.contains('rev')") is False


def test_left_to_right_drag_twice_round_trips(app):
    a = app()
    a.drag(.30 * 960)
    a.adv(640)
    assert a.state()["page"] == "party"
    a.drag(.30 * 960)
    a.adv(640)
    s = a.state()
    assert s["page"] == "music" and s["track"] in ("", "none")
    assert [x["general"]["nav_page"] for x in a.saved] == ["party", "music"]


@pytest.mark.parametrize("frm", ["music", "party"])
def test_right_to_left_drag_never_switches(app, frm):
    """右往左拖不切屏（不再按方向决定目标）：只有橡皮筋，松手回原位，不写回。"""
    a = app(page=frm)
    a.drag(-.45 * 960, at=a.free_point(x0=.47, x1=.49))
    a.adv(640)
    s = a.state()
    assert s["page"] == frm and not s["busy"] and s["cut"] == 0 and a.saved == []
    a.drag(-120, steps=4, ms_per_step=16)            # 快甩也不切
    a.adv(640)
    assert a.state()["page"] == frm and a.saved == []


def test_drag_must_start_in_left_half(app):
    a = app()
    x, y = a.free_point(x0=.55, x1=.75)
    a.drag(300, at=(x, y))
    a.adv(640)
    s = a.state()
    assert s["page"] == "music" and s["cut"] == 0 and a.saved == []


def test_drag_10_percent_springs_back(app):
    a = app()
    a.drag(.10 * 960)
    assert a.state()["tier"] == "drag-back"
    a.adv(240)
    s = a.state()
    assert s["page"] == "music" and not s["busy"] and s["cut"] == 0 and s["track"] in ("", "none")
    assert a.js("() => document.querySelector('#track').classList.contains('rev')") is False
    assert a.saved == []


def test_drag_follows_finger_left_to_right(app):
    """跟手：配乐出发时组排排到左半，接缝跟着手指从左缘往右（不加缓动）；剪刀钉在接缝上。"""
    a = app()
    x, y = a.free_point()
    a.p.mouse.move(x, y)
    a.p.mouse.down()
    a.p.mouse.move(x + 50, y)
    a.p.mouse.move(x + 120, y)
    assert a.js(TX) == -(960 - 120)
    f = a.js("() => ({rev: document.querySelector('#track').classList.contains('rev'), bx: NAV.lastFrame.bx, sx: NAV.lastFrame.sx})")
    assert f == {"rev": True, "bx": 120, "sx": 120}, f
    assert a.state()["cut"] == 1
    a.p.mouse.up()
    a.adv(240)


def test_flick_commits_below_distance_threshold(app):
    a = app()
    a.drag(64, steps=4, ms_per_step=16)             # 64px / 64ms = 1px/ms ≥ .55，且 ≥ 40px
    assert a.state()["tier"] == "drag-commit"
    a.adv(640)
    assert a.state()["page"] == "party"


def test_slow_short_drag_does_not_commit(app):
    a = app()
    a.drag(64, steps=8, ms_per_step=48)             # 慢：≈ .17px/ms
    assert a.state()["tier"] == "drag-back"
    a.adv(240)
    assert a.state()["page"] == "music"


def test_rubber_band_right_to_left(app):
    a = app()
    x, y = a.free_point(x0=.4, x1=.49)
    a.p.mouse.move(x, y)
    a.p.mouse.down()
    a.p.mouse.move(x - 100, y)
    assert a.js(TX) == -960 - 25                    # ×0.25（往左拖，旧屏往左让出 25px）
    a.p.mouse.move(x - 400, y)
    assert a.js(TX) == -960 - 48                    # 最多 48px
    assert a.state()["rots"] == 0 or a.js("() => NAV.lastFrame == null || NAV.lastFrame.op === 0 || NAV.lastFrame.drag !== 1")
    a.p.mouse.up()
    a.adv(240)
    assert a.state()["page"] == "music" and a.state()["track"] in ("", "none")


def test_claim_needs_12px_and_horizontal_dominance(app):
    a = app()
    x, y = a.free_point()
    a.p.mouse.move(x, y)
    a.p.mouse.down()
    a.p.mouse.move(x + 10, y)                       # < 12px：未认领
    assert a.js("() => document.querySelector('#track').style.transform") in ("", "none")
    a.p.mouse.move(x + 13, y - 9)                   # |dx| < 1.5|dy|：未认领
    assert a.js("() => document.querySelector('#screens').classList.contains('nav-drag')") is False
    a.p.mouse.up()


def test_vertical_drag_never_switches(app):
    a = app()
    x, y = a.free_point()
    a.p.mouse.move(x, y)
    a.p.mouse.down()
    a.p.mouse.move(x + 2, y + 11)                   # 先出现 ≥ 10px 纵向：交给滚动
    a.p.mouse.move(x + 400, y + 11)                 # 之后再横拖也不认领
    a.p.mouse.up()
    a.adv(640)
    assert a.state()["page"] == "music" and a.state()["cut"] == 0


def test_noswipe_and_exclusions_block_drag(app):
    a = app()
    assert a.js("() => NAV.NOSWIPE").split(", ") == NOSWIPE_PARTS[:6] + ["[contenteditable]:not([contenteditable=false])"] + NOSWIPE_PARTS[6:]
    a.js("""() => { const d = document.createElement('div'); d.id = 'ns'; d.dataset.noswipe = ''; d.textContent = 'long text';
                    d.style.cssText = 'position:absolute;left:100px;top:200px;width:300px;height:120px;z-index:9;background:#123';
                    document.querySelector('#scr-music').append(d); }""")
    a.drag(400, at=(150, a.js("() => document.querySelector('#ns').getBoundingClientRect().top + 60")))
    a.adv(640)
    assert a.state()["page"] == "music"
    # 卡片上的按钮（排除表）
    bx = a.js("""() => { const b = [...document.querySelectorAll('.card .btn')].find(b => b.getBoundingClientRect().left < 400).getBoundingClientRect();
        return [b.left + 5, b.top + b.height / 2]; }""")
    a.drag(400, at=tuple(bx))
    a.adv(640)
    assert a.state()["page"] == "music"


def test_tarot_drag_block_and_text_selection_block(app):
    a = app()
    a.js("() => { NAV.block = true; }")             # 塔罗拖牌期间（index.html tDragStart 置位）
    a.drag(400)
    a.adv(640)
    assert a.state()["page"] == "music"
    # 全应用 body{user-select:none}；可选文字只出现在 user-select:text 的块里（如诊断、以后的组排文字）。按下时已有选中文字：不认领
    a.js("""() => { NAV.block = false; const d = document.createElement('p'); d.id = 'sel'; d.textContent = 'selectable text';
                    d.style.userSelect = 'text'; document.querySelector('#scr-music').append(d);
                    const r = document.createRange(); r.selectNodeContents(d); getSelection().removeAllRanges(); getSelection().addRange(r); }""")
    assert a.js("() => getSelection().toString()") == "selectable text"
    x, y = a.free_point()
    a.js("([x, y]) => { const e = document.elementFromPoint(x, y); e.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, clientX: x, clientY: y, pointerId: 9, isPrimary: true, button: 0})); }", [x, y])
    a.js("([x, y]) => document.querySelector('#screens').dispatchEvent(new PointerEvent('pointermove', {clientX: x + 300, clientY: y, pointerId: 9, isPrimary: true}))", [x, y])
    a.js("([x, y]) => document.querySelector('#screens').dispatchEvent(new PointerEvent('pointerup', {clientX: x + 300, clientY: y, pointerId: 9, isPrimary: true}))", [x, y])
    a.adv(640)
    assert a.state()["page"] == "music"


def test_modal_open_blocks_drag_and_wheel(app):
    a = app()
    a.js("() => document.querySelector('.modal').classList.add('on')")
    a.js("() => document.querySelector('#screens').dispatchEvent(new WheelEvent('wheel', {deltaX: -300, bubbles: true}))")
    assert a.state()["page"] == "music"
    a.js("() => document.querySelector('.modal').classList.remove('on')")


# ---------------- N1 第 4 条：针织成就页上也能滑 ----------------
def _sw_point(a):
    """针织成就页左半边一个不在排除表里的点。"""
    return a.free_point(scope="#sw", x0=.05, x1=.45)


@pytest.mark.parametrize("lower,to", [("party", "music"), ("music", "party")])
def test_swipe_on_stitchwork_page_closes_and_full_cuts(app, lower, to):
    """页面打开时，在页面左半边往右拖：过阈值之前什么都不动（不跟手、不出半截动画）；过阈值那一刻页面瞬时关掉，
    以下层页为基准切到另一页，播完整剪刀转场。例：组排 → 打开针织成就 → 一滑切到配乐。"""
    a = app(page=lower)
    _sw(a)
    x, y = _sw_point(a)
    m = a.p.mouse
    m.move(x, y)
    m.down()
    for i in range(1, 8):                           # 140px < 阈值 240：不切、不动
        m.move(x + 20 * i, y)
    s = a.state()
    assert a.js("() => SW.isOpen()") and s["page"] == lower and s["cut"] == 0 and not s["busy"], s
    assert a.js("() => document.querySelector('#track').style.transform") in ("", "none", "translateX(-50%)")
    m.move(x + 250, y)                              # 过阈值：立刻
    s = a.state()
    assert not a.js("() => SW.isOpen()") and s["page"] == to and s["tier"] == "full" and s["busy"] and s["cut"] == 1, s
    m.move(x + 300, y)                              # 手指还按着：不再有第二次切换
    m.up()
    assert a.state()["page"] == to
    a.adv(640)
    s = a.state()
    assert s["page"] == to and not s["busy"] and s["cut"] == 0


def test_swipe_on_stitchwork_page_right_to_left_and_right_half_do_nothing(app):
    a = app(page="party")
    _sw(a)
    x, y = _sw_point(a)
    a.drag(-300, at=(x + 200, y))
    a.drag(300, at=(a.js("() => innerWidth") * .6, y))
    a.adv(640)
    assert a.js("() => SW.isOpen()") and a.state()["page"] == "party" and a.saved == []


def test_swipe_on_stitchwork_page_flick_and_lite(app):
    a = app(page="party", motion="lite")
    _sw(a)
    x, y = _sw_point(a)
    a.drag(80, steps=4, ms_per_step=16, at=(x, y))   # 轻甩 80px / 64ms
    s = a.state()
    assert not a.js("() => SW.isOpen()") and s["page"] == "music" and s["tier"] == "lite" and s["cut"] == 0


# ---------------- 触控板横扫（条件 6；N1：手指往右扫 = 切到另一页） ----------------
def _wheel(a, dx, dy=0, mode=0, ctrl=False, target="#scr-music"):
    a.js("""([dx, dy, mode, ctrl, sel]) => document.querySelector(sel).dispatchEvent(
              new WheelEvent('wheel', {deltaX: dx, deltaY: dy, deltaMode: mode, ctrlKey: ctrl, bubbles: true, cancelable: true}))""",
         [dx, dy, mode, ctrl, target])


def test_wheel_accumulates_100px_then_cooldown_700ms(app):
    a = app()
    for _ in range(3):
        _wheel(a, -30)
        a.adv(16)
    assert a.state()["page"] == "music"           # 90px
    _wheel(a, -30)
    s = a.state()
    assert s["page"] == "party" and s["tier"] == "full"
    a.adv(640)
    for _ in range(4):                              # 冷却里：惯性尾巴被吞掉
        _wheel(a, -40)
    assert a.state()["page"] == "party"
    a.adv(720)
    for _ in range(3):
        _wheel(a, -40, target="#scr-party")
    assert a.state()["page"] == "music"


def test_wheel_left_sweep_never_switches(app):
    """往左扫不切屏，也不抵消已经累计的往右。"""
    a = app()
    _wheel(a, 300)
    assert a.state()["page"] == "music"
    _wheel(a, -60)
    _wheel(a, 60)
    _wheel(a, -50)
    assert a.state()["page"] == "party"


def test_wheel_gap_resets_accumulator(app):
    a = app()
    _wheel(a, -60)
    a.adv(176)                                      # > --d-wheel-gap
    _wheel(a, -60)
    assert a.state()["page"] == "music"


def test_wheel_ignores_ctrl_vertical_and_uses_line_mode(app):
    a = app()
    _wheel(a, -300, ctrl=True)                      # 捏合缩放
    _wheel(a, -120, dy=100)                         # 不够横向
    assert a.state()["page"] == "music"
    _wheel(a, -7, mode=1)                           # 行模式 ×16 = 112px
    assert a.state()["page"] == "party"


def test_wheel_skips_horizontal_scroller(app):
    a = app()
    a.js("""() => { const d = document.createElement('div'); d.id = 'hs'; d.style.cssText = 'overflow-x:auto;width:200px';
                    const i = document.createElement('div'); i.id = 'hsi'; i.style.cssText = 'width:900px;height:20px'; d.append(i);
                    document.querySelector('#scr-music').append(d); d.scrollLeft = 200; }""")
    _wheel(a, -300, target="#hsi")
    assert a.state()["page"] == "music"


def test_wheel_on_stitchwork_page_closes_and_switches(app):
    a = app(page="party")
    _sw(a)
    _wheel(a, -120, target="#sw")
    s = a.state()
    assert not a.js("() => SW.isOpen()") and s["page"] == "music" and s["tier"] == "full"
    a.adv(640)


# ---------------- 空闲（F.3 / 分镜 0.2） ----------------
def test_idle_after_switch_is_zero(app):
    a = app(manual=False)
    a.js("() => NAV.go('party', 'click')")
    a.p.wait_for_timeout(900)
    # 计入全部运行中的动画，只除去 plan Amendment 8 第 8 条分给 U8 的循环（.card spin、.mini、塔罗 6 个）和豁免的 .pbar.ind
    r = a.js("""() => [MO.activeCount(), MO.rafLive() ? 1 : 0, document.getAnimations().filter(x => x.playState === 'running'
              && !['spin', 'bar', 'bob', 'march', 'invite', 'breathe', 'floaty', 'pulse', 'indet'].includes(x.animationName)).length]""")
    assert r == [0, 0, 0], r
    # U3 份内的循环（顶栏彩虹 / 品牌字 slide、.aura、.chip pulse、moSnip）：顶栏里一个运行中的动画都没有
    assert a.js("() => document.getAnimations().filter(x => x.playState === 'running' && x.effect.target && x.effect.target.closest && x.effect.target.closest('header')).length") == 0
    assert a.state()["cut"] == 0


# ---------------- U3 r2 R4 / R7 ----------------
def test_flick_then_stop_springs_back(app):
    """Planner 问题 1：快拖 64px / 64ms 后停住 ≥ --d-flick 再松手 = 回弹（速度按松手时刻往前 80ms 算，此时为 0）。"""
    a = app()
    x, y = a.free_point()
    m = a.p.mouse
    m.move(x, y)
    m.down()
    for i in range(1, 5):
        m.move(x + 16 * i, y)
        a.adv(16, 16)
    a.adv(400, 16)                                  # 停住
    m.up()
    assert a.state()["tier"] == "drag-back"
    a.adv(240)
    assert a.state()["page"] == "music"


def test_flick_window_edge(app):
    """停住短于 --d-flick 时仍算轻扫：松手时刻往前 80ms 的窗口里还有 64px 的移动（64 / 80 = .8px/ms ≥ .55）。"""
    a = app()
    x, y = a.free_point()
    m = a.p.mouse
    m.move(x, y)
    m.down()
    for i in range(1, 5):
        m.move(x + 16 * i, y)
        a.adv(16, 16)
    a.adv(16, 16)
    m.up()
    assert a.state()["tier"] == "drag-commit"
    a.adv(640)
    assert a.state()["page"] == "party"


def test_shortcut_ignored_in_role_textbox(app):
    a = app()
    a.js("() => { const d = document.createElement('div'); d.setAttribute('role', 'textbox'); d.tabIndex = 0; d.id = 'rtb'; document.querySelector('#scr-music').append(d); d.focus(); }")
    a.p.keyboard.press("Control+2")
    assert a.state()["page"] == "music"


def test_handle_enter_and_space_are_keyboard_tier(app):
    a = app()
    a.js("() => document.querySelector('#scr-music .seam-handle').focus()")
    a.p.keyboard.press("Enter")
    s = a.state()
    assert s["page"] == "party" and s["tier"] == "fade" and s["cut"] == 0 and s["rots"] == 0
    a.adv(160)
    a.js("() => document.querySelector('#scr-party .seam-handle').focus()")
    a.p.keyboard.press(" ")
    s = a.state()
    assert s["page"] == "music" and s["tier"] == "fade" and s["cut"] == 0 and s["rots"] == 0
    a.adv(160)


def _press(a, dx, steps=12):
    """按下并拖到 dx，不松手（手势仍在进行）。"""
    x, y = a.free_point()
    a.p.mouse.move(x, y)
    a.p.mouse.down()
    for i in range(1, steps + 1):
        a.p.mouse.move(x + dx * i / steps, y)
    return x, y


def test_drag_commit_final_snip_in_place_no_new_cut(app):
    """PM 终审 N2 + 淘汰 ③ / Tester 1：松手后剪刀在原地（y 不变）末剪、钉在接缝上（sx = bx，不夹在视口内），
    任何一帧可见切口都不超过刃交点；末剪之后切口不再长，剩下的布由松布带走。"""
    a = app()
    a.drag(.35 * 960)
    fr = []
    for _ in range(30):
        a.adv(16)
        f = a.js("() => NAV.lastFrame && {...NAV.lastFrame}")
        if not a.state()["busy"]:
            break
        fr.append(f)
    assert fr and all(f["scissors"] == 1 for f in fr)
    assert len({round(f["py"], 2) for f in fr}) == 1
    for f in fr:
        assert f["sx"] == f["bx"], f
        assert f["cut"] <= f["mx"] + .01 and f["slit"] <= f["mx"] + .01 and f["clip"] <= f["mx"] + .01, f
    after = [f["cut"] for f in fr if f["t"] > 80]
    assert after and max(after) - min(after) < .01
    s = a.state()
    assert s["page"] == "party" and s["cut"] == 0 and a.js("() => document.querySelectorAll('.nav-mist').length") == 0


def test_third_drag_in_10s_still_follows_without_scissors(app):
    """Tester 2：10 秒内第 3 次起只是不出剪刀；拖动照样跟手，轻扫 / 回弹照常。"""
    a = app()
    a.p.keyboard.press("Control+2"); a.adv(200)
    a.p.keyboard.press("Control+1"); a.adv(200)
    _press(a, 200)
    px = a.js("() => new DOMMatrix(document.querySelector('#track').style.transform).m41")
    assert px == -(960 - 200) and a.state()["rots"] == 0 and a.state()["page"] == "music"
    a.p.mouse.up()
    a.adv(400)
    assert a.state()["page"] == "music" and not a.state()["busy"]


def test_shortcut_and_wheel_ignored_during_drag(app):
    """Tester 3：手势认领后，快捷键和横扫一律不理；轨道只有一个写者。"""
    a = app()
    _press(a, 150)
    a.p.keyboard.press("Control+2")
    a.js("() => document.querySelector('#screens').dispatchEvent(new WheelEvent('wheel', {deltaX: -300, bubbles: true, cancelable: true}))")
    s = a.state()
    assert s["page"] == "music" and s["cut"] == 1 and not s["busy"]
    a.p.mouse.up()
    a.adv(400)
    s = a.state()
    assert s["page"] == "music" and s["cut"] == 0 and s["track"] in ("", "none")


def test_reverse_mid_transition_turns_from_current_position(app):
    """Tester 8（SKILL §3.4）：转场进行到一半反向，从当前位置滑回，不先跳到终态。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    a.adv(400)
    p0 = a.js("() => new DOMMatrix(document.querySelector('#track').style.transform).m41")
    a.js("() => NAV.go('music', 'click')")
    a.adv(16)
    p1 = a.js("() => new DOMMatrix(document.querySelector('#track').style.transform).m41")
    assert -910 < p0 < -50 and abs(p1 - p0) < 60, (p0, p1)
    a.adv(400)
    s = a.state()
    assert s["page"] == "music" and not s["busy"] and s["cut"] == 0 and s["track"] in ("", "none")


def test_handle_click_focuses_new_handle(app):
    """Tester 10：在把手上按 Enter 切屏后，焦点落到新屏的把手上。"""
    a = app()
    a.js("() => document.querySelector('#scr-music .seam-handle').focus()")
    a.p.keyboard.press("Enter")
    a.adv(200)
    assert a.js("() => document.activeElement === document.querySelector('#scr-party .seam-handle')")


def test_drag_commit_loose_flap_has_no_straight_edge(app):
    """r2 逐帧审片：线断后的松布由实到虚（渐变填充），没有齐边的布边线（Planner：崩线不能画成齐边切口）。"""
    a = app()
    a.drag(.35 * 960)
    a.adv(160)
    r = a.js("""() => { const c = document.querySelector('.mo-layer .nav-cut'); if (!c) return null;
        const rect = c.querySelector('g[clip-path] > g > rect');
        return {fill: rect.style.fill, lines: c.querySelectorAll('g[clip-path] > g > line').length}; }""")
    assert r and r["fill"].startswith("url(") and "nav-flap-" in r["fill"], r
    assert r["lines"] == 1                          # 只剩平针那一条（已淡出），没有布边线
    a.adv(640)
    assert a.state()["cut"] == 0


# ---------------- N1 第 6 条：一次性提示布片 ----------------
HINT_AT = 2300 + 1600                               # --d-splash + --d-hold


def _hint(a):
    return a.js("""() => { const h = document.querySelector('.nav-hint'); if (!h) return null; const r = h.getBoundingClientRect();
        return {tx: h.querySelector('.tx').textContent, ok: h.querySelector('.ok').textContent, left: r.left, right: r.right,
                demo: document.querySelectorAll('.mo-layer .nav-hint-demo').length}; }""")


def test_hint_shows_once_with_demo_then_never_again(app):
    a = app(general={"nav_hint_v": 0})
    a.adv(HINT_AT - 100)
    assert _hint(a) is None
    a.adv(200)
    h = _hint(a)
    assert h and h["tx"] == "从左往右滑，剪开到组排" and h["ok"] == "知道了" and h["left"] >= 24 and h["right"] <= 960, h
    assert {"general": {"nav_hint_v": 1}} in a.saved and a.S["general"]["nav_hint_v"] == 1
    # 示意：把手处小剪刀两短剪、往右拉开，--d-hint 内播完，什么都不留；切缝永远不超过刃交点
    fr = []
    for _ in range(100):
        a.adv(16)
        f = a.js("() => NAV.lastHintFrame && {...NAV.lastHintFrame, n: document.querySelectorAll('.mo-layer .nav-hint-demo').length}")
        if f:
            fr.append(f)
            if not f["n"]:
                break
    assert fr[-1]["n"] == 0 and fr[-1]["t"] == 1200, fr[-1]
    assert min(f["th"] for f in fr if f["n"]) < .5 and max(f["th"] for f in fr if f["n"]) > 29
    lo = -1e9
    for f in fr:
        if f["n"]:
            lo = max(lo, f["cross"])
            assert f["deep"] <= lo + .01, f                        # N2：切缝不超过刃交点到过的最低处
    assert max(f["dx"] for f in fr) > 15                            # 往右拉开
    assert a.js("() => MO.activeCount()") == 0
    assert _hint(a)["demo"] == 0 and _hint(a)["tx"]                 # 布片停着，等用户
    a.p.click(".nav-hint .ok")
    a.adv(240)
    assert _hint(a) is None
    b = app(general={"nav_hint_v": 1})
    b.adv(HINT_AT + 2000)
    assert _hint(b) is None


def test_hint_waits_for_wizard_and_hides_on_switch(app):
    a = app(general={"nav_hint_v": 0}, page="party")
    a.js("() => document.querySelector('.modal').classList.add('on')")
    a.adv(HINT_AT + 400)
    assert _hint(a) is None and a.S["general"]["nav_hint_v"] == 0     # 向导 / 模态开着：不出，也不算看过
    a.js("() => document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on'))")
    h = _hint(a)
    assert h and h["tx"] == "从左往右滑，剪开到配乐", h
    a.adv(1600)
    a.drag(.3 * 960)                                                # 第一次切屏：布片收起
    a.adv(640)
    assert _hint(a) is None and a.state()["page"] == "music"


@pytest.mark.parametrize("lang,txt", [("en", "Swipe left to right to cut over to Party"), ("es", None), ("ja", None), ("ko", None)])
def test_hint_lite_is_opacity_only_and_translated(app, lang, txt):
    a = app(general={"nav_hint_v": 0}, motion="lite", lang=lang)
    a.adv(HINT_AT + 100)
    h = _hint(a)
    assert h and h["tx"] and "{" not in h["tx"] and h["ok"] and h["right"] <= 960, h
    if txt:
        assert h["tx"] == txt
    a.adv(1400)
    assert a.js("() => NAV.lastHint") == {"level": "lite", "demo": False} and a.js("() => document.querySelectorAll('.mo-layer .nav-hint-demo').length") == 0


# ---------------- N1 第 2 条：顶栏重排（960 / 1440 × 中 / 英，不溢出） ----------------
@pytest.mark.parametrize("w,lang", [(960, "zh"), (960, "en"), (1440, "zh"), (1440, "en")])
def test_header_without_switcher_never_overflows(app, w, lang):
    a = app(w=w, h=640 if w == 960 else 900, lang=lang)
    a.p.wait_for_timeout(150)
    r = a.js("""() => { const hd = document.querySelector('header'), vis = s => { const e = document.querySelector(s); return !!e && e.getBoundingClientRect().width > 1; };
        const kids = [...hd.children].filter(c => c.getBoundingClientRect().width > 0).map(c => c.getBoundingClientRect());
        return {sw: document.documentElement.scrollWidth, hsw: hd.scrollWidth, hcw: hd.clientWidth, h: hd.getBoundingClientRect().height,
                brand: vis('.brand h1'), fit: +hd.dataset.fit, overlap: kids.some((k, i) => i && k.left < kids[i - 1].right - .5)}; }""")
    assert r["sw"] == w and r["hsw"] <= r["hcw"] and not r["overlap"], r
    assert r["brand"], r                                            # 腾出的位置给品牌字：两个宽度都留住
    if w == 1440:
        assert r["fit"] == 0, r
