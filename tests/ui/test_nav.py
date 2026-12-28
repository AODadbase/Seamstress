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
    def __init__(self, browser, port, w=960, h=640, motion="full", page="music", lang="zh", manual=True, general=None, shears=True):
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
        if manual:
            # 手动时钟要从页面第一行脚本起就生效：原来等页面加载完才设 __moManual，加载期间共享时钟按真实时间走，
            # 启动时就挂上的计时（如配乐屏一次性提示的 --d-splash + --d-hold）在机器忙、加载慢时会被真实时间提前走掉一大截（12-28 查明）
            self.p.add_init_script("window.__moManual = true;")
        if not shears:                                  # 剪刀素材 404（BACKLOG-2.2 0-a）：SHEARS 被拒，nav.js 的 SH = null
            self.p.route("**/assets/shears/**", lambda r: r.fulfill(status=404, body=""))
        self.p.goto(f"http://127.0.0.1:{port}/index.html")
        self.p.wait_for_function("() => window.NAV && document.querySelectorAll('.card').length > 0 && " +
                                 ("document.querySelector('[id$=-lod1]')" if shears else "window.SHEARS.then(() => false, () => true)"))
        self.p.evaluate("""() => { document.getElementById('splash')?.remove(); document.documentElement.classList.remove('boot'); document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on'));
                                   document.querySelector('#wizard')?.remove(); }""")
        if manual:
            self.p.evaluate("() => { window.__moManual = true; }")
        # WS1：.boot 撤掉后（共享时钟已冻结）界面才开始画；等字体（Seamstress Chalk 等）就绪、再过两帧，量顶栏 / 布局的测试不赶在换字体那一刻
        self.p.evaluate("() => document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))")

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
    assert not s["sw"], "N1 删掉的旧切换器（#navsw / role=tab）不回来"
    # R-007 B1：V4.1 顶栏页签（配乐 / 组排 = 组排入口）是普通导航按钮（aria-current），点击走 NAV.go，和接缝把手同一条路
    assert a.js("() => [...document.querySelectorAll('#hdr-tabs .hdr-tab')].map(b => [b.dataset.to, b.getAttribute('aria-current')])") == [["music", "page"], ["party", None]]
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
    a.adv(CUT_END + 16)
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
    a.adv(SWAP_END + 16)
    assert not a.state()["busy"]


# ---------------- 三档（条件 7）：.mo-layer 节点与时长 ----------------
def test_click_tier_after_first_has_no_scissors(app):
    """R7 / Improver 淘汰 ② / PM 终审：启动后第一次之后的点击没有剪刀节点。R-007 PR C：点击档 = 先退后进——
    旧屏 --d-exit-page 退，新屏晚 --d-enter-page-delay 再 --d-enter-page 进，两屏从不同时 > .5；SWAP_END 结束。"""
    a = app()
    a.js("() => NAV.go('party', 'click')")
    a.adv(CUT_END + 16)
    a.js("() => NAV.go('music', 'click')")
    s = a.state()
    assert s["tier"] == "click" and s["rots"] == 0
    fr = []
    for _ in range(25):                                # 16 … 400ms（SWAP_END = 410）
        a.adv(16)
        r = a.js("""() => [document.querySelectorAll('.mo-layer .nav-cut, .mo-layer .nav-snap').length,
            +getComputedStyle(document.querySelector('#scr-party')).opacity, +getComputedStyle(document.querySelector('#scr-music')).opacity, NAV.busy()]""")
        assert r[0] == 0, r
        fr.append(r)
    assert not any(o > .5 and i > .5 for _, o, i, _b in fr), fr
    first_in = next(k for k, f in enumerate(fr) if f[2] > .05)
    assert fr[first_in][1] < .5, fr                    # 进来的第一次 > .05 时，退出的已经 < .5
    assert all(f[3] for f in fr), fr                   # 400ms 仍在走，SWAP_END 结束
    a.adv(16)
    s = a.state()
    assert not s["busy"] and s["cut"] == 0 and s["page"] == "music"
    assert a.js("() => [document.querySelector('#scr-music').style.cssText, document.querySelector('#scr-party').style.cssText]") == ["", ""]


def test_keyboard_shortcut_is_fade_no_scissors(app):
    a = app()
    a.p.keyboard.press("Control+2")
    s = a.state()
    assert s["page"] == "party" and s["tier"] == "fade" and s["cut"] == 0
    a.adv(SWAP_END - 32)
    assert a.state()["busy"] and a.state()["cut"] == 0
    a.adv(48)
    assert not a.state()["busy"]
    a.p.keyboard.press("Control+ArrowLeft")
    assert a.state()["page"] == "music" and a.state()["tier"] == "fade"
    a.adv(SWAP_END + 16)
    a.p.keyboard.press("Control+1")                 # 已在配乐：什么都不做
    assert a.state()["page"] == "music" and not a.state()["busy"]


def test_shortcuts_ignored_in_inputs(app):
    a = app()
    a.js("() => { const i = document.createElement('input'); i.id = 'tmp-in'; document.querySelector('#scr-music').append(i); i.focus(); }")
    a.p.keyboard.press("Control+2")
    assert a.state()["page"] == "music"


def test_third_switch_within_10s_downgrades(app):
    """BACKLOG-2.2 0-a：10 秒内第 3 次起降档只作用于点击入口；横扫（手势）永远完整剪刀。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    a.adv(CUT_END + 16)
    a.js("() => NAV.go('music', 'wheel')")
    assert a.state()["tier"] == "full"
    a.adv(CUT_END + 16)
    a.js("() => NAV.go('party', 'wheel')")         # 10 秒内第 3 次横扫：仍是完整剪刀
    assert a.state()["tier"] == "full" and a.state()["rots"] >= 2
    a.adv(CUT_END + 16)
    a.js("() => NAV.go('music', 'click')")         # 10 秒内第 3 次起的点击：点击档
    assert a.state()["tier"] == "click"


def test_third_click_within_10s_is_click_tier(app):
    """0-a：点击入口的降档照旧——启动后第一次点把手 = 完整剪刀，10 秒内第 3 次点击 = 点击档（没有剪刀）。"""
    a = app()
    tiers = []
    for to in ("party", "music", "party"):
        a.js("(to) => NAV.go(to, 'click')", to)
        tiers.append(a.state()["tier"])
        a.adv(CUT_END + 16)
    assert tiers == ["full", "click", "click"], tiers
    assert a.state()["rots"] == 0
    _empty(a)


def test_interrupt_jumps_to_end_state(app):
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    a.adv(160)
    a.js("() => NAV.go('music', 'key')")
    s = a.state()
    assert s["page"] == "music" and s["tier"] == "fade" and s["cut"] == 0
    a.adv(SWAP_END + 16)
    s = a.state()
    assert not s["busy"] and s["track"] in ("", "none")
    assert a.js("() => document.querySelector('#track').classList.contains('rev')") is False


def test_lite_is_fade_out_then_in_150ms(app):
    """lite：先退后进，只有透明度（R-007 PR C）：旧屏 --d-exit-page 退，新屏晚 --d-enter-page-delay 再 --d-lite 进。
    轨道一开始就在终态、不滑；两屏都没有位移；任何一帧两屏都不同时 > .5。"""
    a = app(motion="lite")
    a.js("() => NAV.go('party', 'wheel')")
    assert a.state()["tier"] == "lite" and a.state()["cut"] == 0
    seen = []
    for _ in range(14):                                # 16 … 224ms（LITE_END = 240；结束后旧屏回到 opacity 1 但在视口外）
        a.adv(16)
        o = a.js("""() => { const m = document.querySelector('#scr-music'), p = document.querySelector('#scr-party');
            const dx = e => new DOMMatrix(getComputedStyle(e).transform).m41;
            return [+getComputedStyle(m).opacity, +getComputedStyle(p).opacity, new DOMMatrix(getComputedStyle(document.querySelector('#track')).transform).m41, dx(m), dx(p)]; }""")
        assert o[2] == -960, o                         # 轨道不滑
        assert o[4] == 0 and o[3] in (0, 960), o       # 新屏没有位移；旧屏只有"留在原处"的整屏补偿
        seen.append(o)
    assert not any(o[0] > .5 and o[1] > .5 for o in seen), seen
    assert any(o[0] < .9 and o[1] == 0 for o in seen) and any(0 < o[1] < 1 for o in seen)    # 先出后进
    assert a.state()["busy"]
    a.adv(32)
    assert not a.state()["busy"]


def test_off_is_instant(app):
    a = app(motion="off")
    a.js("() => NAV.go('party', 'wheel')")
    s = a.state()
    assert s["tier"] == "off" and not s["busy"] and s["cut"] == 0 and "-50%" in s["track"]


# ---------------- WS1：划线剪开（George 2026-12-08）——起手左半边、从左往右；48px 后剪刀在起手点待命 + 粉笔线；松手才判定 ----------------
CUT_END = 960                                         # BACKLOG-2.2 0-b：剪 480 + --d-reveal-hold 80 + --d-reveal 400
SWAP_END = 90 + 320                                   # R-007 PR C 先退后进：--d-enter-page-delay + --d-enter-page（点击档 / 键盘）
LITE_END = 90 + 150                                   # lite：--d-enter-page-delay + --d-lite
LAYER_N = "() => document.querySelector('.mo-layer').childElementCount"
CLIPS = "() => [...document.querySelectorAll('#scr-music, #scr-party, #sw')].map(e => e.style.clipPath + '|' + e.style.zIndex + '|' + e.style.transform).join(';')"


def _stroke(a, pts, adv=0):
    """按 pts 依次移动（第一个点按下），最后一个点松手；adv > 0 时每步推进共享时钟。"""
    m = a.p.mouse
    m.move(*pts[0])
    m.down()
    for p in pts[1:]:
        m.move(*p)
        if adv:
            a.adv(adv, adv)
    m.up()


def _line(x, y, dx, dy=0, n=20):
    return [(x + dx * i / n, y + dy * i / n) for i in range(n + 1)]


def _mid(a, scope=None):
    """当前屏（或 scope）左半边、靠布中线的一个可起手的点。"""
    return a.js("""(scope) => { const r = document.querySelector('#screens').getBoundingClientRect(), sc = scope || '#scr-' + NAV.page;
        for (let d = 0; d < r.height / 2 - 30; d += 7) for (const y of [r.top + r.height * .55 + d, r.top + r.height * .55 - d])
          for (let x = r.left + r.width * .12; x < r.left + r.width * .3; x += 9) {
            const e = document.elementFromPoint(x, y); if (e && e.closest(sc) && !e.closest(NAV.NOSWIPE)) return [x, y]; }
        return null; }""", scope)


def _empty(a):
    assert a.js(LAYER_N) == 0 and a.js("() => document.querySelectorAll('.nav-mist, .mo-mist').length") == 0
    assert a.js(CLIPS) == "||;||" + (";||" if a.js("() => !!document.querySelector('#sw')") else "")
    # PR B2：用户在卡片区点 / 移动指针后，卡片光斑漂移会在共享时钟上挂 ≤ --idle-after 的一个任务（music.js AMB），那是新的活动，不是转场的残留
    assert a.js("() => MO.activeCount() - (MUSIC._AMB.sub ? 1 : 0)") == 0


def test_first_switch_is_full_cut_hero_then_layer_empty(app):
    """启动后第一次点把手 = 完整的一刀（沿一条水平粉笔线）；r3.5 剪刀两半；--d-hero 收尾，什么都不留。"""
    a = app()
    a.js("() => document.querySelector('#scr-music .seam-handle').dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 1, clientY: 300}))")
    s = a.state()
    assert s["tier"] == "full" and s["cut"] == 1 and s["page"] == "party"
    a.adv(160)
    assert a.state()["rots"] >= 2 and a.js("() => NAV.lastFrame.op") > .9   # r3.5 两半（lod1 每半两层）
    c = a.js("() => NAV.lastCut")
    assert abs(c["start"][1] - 300) < 1 and abs(c["end"][1] - 300) < 1 and c["len"] >= 240, c   # 指针高度的一条水平线
    a.adv(CUT_END - 160 - 32)
    assert a.state()["busy"]
    a.adv(48)
    s = a.state()
    assert not s["busy"] and s["cut"] == 0 and "-50%" in s["track"]
    _empty(a)
    assert a.saved == [{"general": {"nav_page": "party"}}]
    assert a.js("() => [document.querySelector('#scr-music').inert, document.querySelector('#scr-party').inert, document.querySelector('#scr-music').getAttribute('aria-hidden')]") == [True, False, "true"]
    assert a.js("() => document.querySelector('#nav-live').textContent")


def test_cut_rhythm_n2_and_cloth_parts(app):
    """格温 Q 的节奏（BACKLOG-2.2 0-b 起 3 短剪）：3 短剪每次合到 0°，第 3 剪张开蓄力到 42°，末剪合拢；可见切口永远不超过刃交点到过的最远处（N2）；
    剪刀沿粉笔线走（水平线：y 不变），只往前；末剪后两片布分开（clip-path），到 --d-hero 完全分开；雾环一次；线头 / 布屑在飞。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel', {y: 320})")
    fr, rings = [], 0
    while True:
        a.adv(4, 4)
        f = a.js("() => ({...NAV.lastFrame, rings: document.querySelectorAll('.nav-mist').length})")
        fr.append(f)
        rings = max(rings, f["rings"])
        if f["t"] >= CUT_END - 4:
            break
    fin = 60 + 3 * 120 + 60
    closes = [60 + i * 120 + 48 for i in range(3)]
    for c in closes:
        assert min(f["th"] for f in fr if c - 8 <= f["t"] <= c + 2) < 1, c
    assert max(f["th"] for f in fr if closes[2] < f["t"] < fin - 60) > 41      # 末剪蓄力
    assert max(f["th"] for f in fr if f["t"] < closes[2] - 72) <= 36.01        # 短剪最多张到 36°（预备）
    assert [f["th"] for f in fr if f["t"] >= fin][0] < .5
    hi = 0
    for f0, f1 in zip(fr, fr[1:]):
        hi = max(hi, f0["cross"])
        assert f1["cut"] <= max(hi, f1["cross"]) + .01, (f0, f1)                 # N2
        assert f1["cut"] >= f0["cut"] - .01                                       # 切口只长不缩
        if f1["t"] > 60 and f1["t"] < fin:
            assert f1["s"] >= f0["s"] - .01                                       # 剪刀只往前
    assert all(abs(f["y"] - 320) < .5 for f in fr)
    assert not any(f["clip"] for f in fr if f["t"] < fin - 1) and all(f["clip"] for f in fr if f["t"] >= fin)
    assert fr[-1]["k"] > .99 and rings == 1
    assert max(f["bits"] for f in fr) >= 9
    assert max(f["cut"] for f in fr) >= a.js("() => NAV.lastCut.len") - 1     # 一路剪到终点
    a.adv(16)
    assert not a.state()["busy"]
    _empty(a)


def test_reveal_holds_on_lining_then_parts_slowly(app):
    """BACKLOG-2.2 0-b：剪 ≤ 480ms → 停 --d-reveal-hold（80ms，两片布只分开 6–10px，缝里是静止的衬里）→ 揭示 ≥ 400ms；
    衬里 / 遮罩挂在新屏里、结束即删；按压规则见 test_press_*（只作用在看得见的东西上）。"""
    a = app()
    d = a.js("() => ({hold: MO.D.revealHold, rev: MO.D.reveal, lining: getComputedStyle(document.documentElement).getPropertyValue('--lining').trim()})")
    assert d["hold"] == 80 and d["rev"] >= 400 and d["lining"], d
    a.js("() => NAV.go('party', 'wheel', {y: 320})")
    c = a.js("() => NAV.lastCut")
    assert c["fin"] <= 480 and c["open"] - c["fin"] == 80 and c["end_"] - c["open"] >= 400 and c["end_"] == CUT_END, c
    seen = []
    t = 0
    while t < CUT_END - 16:
        a.adv(16, 16)
        t += 16
        f = a.js(r"""() => { const l = document.querySelector('#scr-party .nav-lining'), v = document.querySelector('#scr-party .nav-veil'), e = NAV.lastFrame;
            const m = /scale\(([\d.]+)\)/.exec(document.querySelector('#scr-party').style.transform), n = l && /scale\(([\d.]+)\)/.exec(l.style.transform);
            return {t: e.t, k: e.k, lin: l ? +l.style.opacity : null, veil: v ? +v.style.opacity : null, sc: m ? +m[1] : null, lsc: n ? +n[1] : null}; }""")
        seen.append(f)
    hold = [f for f in seen if c["fin"] + 60 <= f["t"] <= c["open"]]
    assert hold and all(f["lin"] == 1 and f["k"] < .01 for f in hold), hold          # 停顿：衬里不透明、布还没退开
    assert all(f["lin"] is None for f in seen if f["t"] < c["fin"])                  # 末剪前没有衬里
    assert max(f["k"] for f in seen if f["t"] <= c["open"] + 16) < .35               # 揭示从停顿里起步，不是一下到位
    assert all(f["k"] < .97 for f in seen if f["t"] <= c["open"] + 100)              # 软着陆：退开的后段至少拖过 100ms
    assert all(f["lin"] == 0 for f in seen if f["t"] >= c["open"] + 120)             # 衬里 --d-fold 内退掉，不挡新屏
    assert seen[-1]["k"] > .97 and seen[-1]["lin"] == 0 and seen[-1]["veil"] < .05
    # review r1 #2：遮罩 --reveal-veil（.2）→ 0、新屏 scale(--reveal-scale 1.02 → 1)，衬里反向缩放（看上去不动）
    tok = a.js("() => { const cs = getComputedStyle(document.documentElement); return [+cs.getPropertyValue('--reveal-veil'), +cs.getPropertyValue('--reveal-scale')]; }")
    assert tok == [.2, 1.02], tok
    on = [f for f in seen if f["veil"] is not None]
    assert max(f["veil"] for f in on) <= .2 + 1e-9 and all(f["veil"] < .1 for f in on if f["t"] >= c["open"] + 140)   # 700ms 帧标题不再发灰
    assert all(abs(f["sc"] - 1.02) < 1e-3 for f in hold) and seen[-1]["sc"] < 1.002
    assert all(f["sc"] >= g["sc"] - 1e-9 for f, g in zip(on, on[1:]))                   # 只缩不放
    assert all(abs(f["sc"] * f["lsc"] - 1) < 2e-3 for f in on)
    a.adv(32)
    assert a.js("() => document.querySelectorAll('.nav-lining, .nav-veil').length") == 0
    assert a.js("() => document.querySelector('#scr-party').style.transform") == ""
    _empty(a)


def test_hold_gap_is_6_to_10px(app):
    a = app()
    assert a.js("() => getComputedStyle(document.documentElement).getPropertyValue('--reveal-gap').trim()") == "10px"   # token，nav.js 不写字面值
    a.js("() => NAV.go('party', 'wheel', {y: 320})")
    fin = a.js("() => NAV.lastCut.fin")
    a.adv(fin + 70, 10)
    ys = a.js(r"""() => { const m = [...document.querySelector('#scr-music').style.clipPath.matchAll(/([-\d.]+)px ([-\d.]+)px/g)].map(x => [+x[1], +x[2]]);
        const r = document.querySelector('#scr-music').getBoundingClientRect(), mid = 320 - r.top;
        const near = m.filter(([x, y]) => x > 200 && x < 600 && Math.abs(y - mid) < 20).map(p => p[1]);
        return [Math.min(...near), Math.max(...near)]; }""")
    assert 6 <= ys[1] - ys[0] <= 10.5, ys


def test_scaled_new_screen_slit_matches_the_cloth_edges(app):
    """新屏 scale(1.02 → 1) 时缝（新屏的 clip-path，按 1 / sc 反算）在视口里仍和旧布的剪口边重合（误差 < 1px）。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel', {y: 320})")
    c = a.js("() => NAV.lastCut")
    for t in (c["open"] - 4, c["open"] + 60, c["open"] + 200):
        a.adv(t - a.js("() => NAV.lastFrame ? NAV.lastFrame.t : 0"), 4)
        d = a.js(r"""() => { const pts = el => [...el.style.clipPath.matchAll(/([-\d.]+)px ([-\d.]+)px/g)].map(x => [+x[1], +x[2]]);
            const o = document.querySelector('#scr-music'), n = document.querySelector('#scr-party'), r = o.getBoundingClientRect();
            const sc = +/scale\(([\d.]+)\)/.exec(n.style.transform)[1], cx = r.width / 2, cy = r.height / 2;
            const near = (P, f) => P.filter(([x]) => x > 300 && x < 590).map(([x, y]) => [f ? cx + (x - cx) * sc : x, f ? cy + (y - cy) * sc : y]);
            return {sc, o: near(pts(o), false), n: near(pts(n), true)}; }""")
        assert d["n"], d
        ys_o = sorted({round(y, 1) for _, y in d["o"]})
        for x, y in d["n"]:
            assert min(abs(y - yo) for yo in ys_o) < 1, (t, x, y, d["sc"])


@pytest.mark.parametrize("w,h", [(960, 680), (2560, 1440)])
@pytest.mark.parametrize("frm,to", [("music", "party"), ("party", "music")])
def test_new_screen_title_readable_by_700ms(app, w, h, frm, to):
    """ui-skill §4.1：新屏第一个标题的文字框（Range，2px 内缩）整个露在缝里、衬里已退、遮罩 ≤ .1 的最早帧 ≤ 700ms（16ms 一帧，容差一帧）。
    实测 664–704ms（960×680 → 2560×1440）；标题贴近顶栏，靠 --ease-out 的尾段退开。"""
    a = app(w=w, h=h, page=frm)
    assert a.js("""(to) => { const e = [...document.querySelectorAll('#scr-' + to + ' h2')].find(x => x.getBoundingClientRect().height > 8 && !x.closest('.drawer'));
        if (e) e.setAttribute('data-probe', ''); return !!e; }""", to)
    a.js("([to, y]) => NAV.go(to, 'wheel', {y})", [to, h // 2])
    t, got = 0, None
    while got is None and t < CUT_END:
        a.adv(16, 16)
        t += 16
        f = a.js("""(to) => { const rg = document.createRange(); rg.selectNodeContents(document.querySelector('[data-probe]')); const r = rg.getBoundingClientRect();
            const v = document.querySelector('#scr-' + to + ' .nav-veil'), l = document.querySelector('#scr-' + to + ' .nav-lining');
            const vis = [[r.left + 2, r.top + 2], [r.right - 2, r.top + 2], [r.left + 2, r.bottom - 2], [r.right - 2, r.bottom - 2]]
              .every(([x, y]) => { const e = document.elementFromPoint(x, y); return e && e.closest('#scr-' + to); });
            return {t: NAV.lastFrame.t, ok: vis && (!v || +v.style.opacity <= .1) && (!l || +l.style.opacity === 0)}; }""", to)
        if f["ok"]:
            got = f["t"]
    assert got is not None and got <= 700 + 16, got


# review r1 #3（ui-skill §3.4 / §4.1）：输入只作用在看得见的东西上。新屏里垫两个探针按钮：一条横跨剪口（y = 320，停顿时只在 10px 的缝里、
# 被不透明的衬里盖着），一条在剪口下方远处（揭示早段仍压在旧布下面）。按压用真实鼠标（pointerdown → mouseup → click）
PROBES = """() => { const s = document.querySelector('#scr-party'), r = s.getBoundingClientRect(); window.__hits = [];
    for (const [id, y] of [['slit', 320], ['far', r.bottom - 30]]) {
      const b = document.createElement('button'); b.id = 'probe-' + id; b.textContent = id;
      b.style.cssText = `position:absolute;left:0;right:0;top:${y - r.top - 6}px;height:12px;z-index:5;margin:0;border:0;padding:0`;
      b.addEventListener('pointerdown', () => __hits.push(id + ':down')); b.addEventListener('click', () => __hits.push(id + ':click'));
      s.append(b); }
    return r.bottom - 30; }"""


def _cut_with_probes(a):
    far = a.js(PROBES)
    a.js("() => NAV.go('party', 'wheel', {y: 320})")
    return a.js("() => NAV.lastCut"), far


@pytest.mark.parametrize("when", ["snip", "hold"])
def test_press_before_open_skips_to_end_and_activates_nothing(app, when):
    """open（衬里开始淡出）之前：按在 #screens 任何地方（包括停顿时 10px 缝里、衬里底下的新屏按钮）= 跳到终态，这一下什么都不激活、不重放。"""
    a = app()
    c, _ = _cut_with_probes(a)
    a.adv(200 if when == "snip" else c["fin"] + 40, 8)
    assert a.state()["busy"]
    a.p.mouse.click(480, 320)
    s = a.state()
    assert not s["busy"] and s["page"] == "party" and a.js(LAYER_N) == 0
    assert a.js("() => __hits") == []
    assert a.js("() => document.querySelectorAll('.nav-lining, .nav-veil, .nav-mist').length") == 0
    a.p.mouse.click(480, 320)                       # 下一次按压是新的按压：落在静止的新屏上
    assert a.js("() => __hits") == ["slit:down", "slit:click"]
    a.adv(400)
    _empty(a)


def test_press_after_open_in_slit_reaches_new_screen_outside_is_dropped(app):
    """open 起：按在缝里（看得见的新屏）= 跳到终态并照常落到新屏上；按在缝外（还压在旧布下面的地方）= 跳到终态并吞掉。"""
    a = app()
    c, far = _cut_with_probes(a)
    a.adv(c["open"] + 40, 8)
    a.p.mouse.click(480, 320)
    assert not a.state()["busy"] and a.js("() => __hits") == ["slit:down", "slit:click"]
    a.adv(400)
    _empty(a)

    b = app()
    c, far = _cut_with_probes(b)
    b.adv(c["open"] + 40, 8)
    k = b.js("() => NAV.lastFrame.k")
    assert k < .9 and b.js("([x, y]) => !document.elementFromPoint(x, y).closest('#scr-party')", [480, far]), k   # 那里还是旧布
    b.p.mouse.click(480, far)
    s = b.state()
    assert not s["busy"] and s["page"] == "party" and b.js("() => __hits") == []
    b.adv(400)
    _empty(b)


@pytest.mark.parametrize("w,h", [(960, 640), (1440, 900)])
def test_final_snip_effects_are_strong_and_clean(app, w, h):
    """R203 M1：末剪"咔嚓"在 1× 下读得出——铆钉白光一闪（--d-anticip 内起落）、整条切口亮一下（--d-fold 内退掉）、雾环 ≈ 0.8 × 剪刀身长、
    末剪 12 根线头（≥ 12px）+ 6 片布屑；全部按共享时钟推进，--d-hero 结束时一个不剩。"""
    a = app(w=w, h=h)
    a.js("() => NAV.go('party', 'wheel', {y: %d})" % (h // 2))
    c = a.js("() => NAV.lastCut")
    fin = c["fin"]
    assert c["snip"]["threads"] >= 12 and c["snip"]["cloth"] >= 6 and c["snip"]["minLen"] >= 9, c
    fr, ring = [], None
    t = 0
    while t < CUT_END - 8:
        a.adv(8, 8)
        t += 8
        f = a.js("""() => { const m = document.querySelector('.nav-mist .mo-mist'), fl = document.querySelector('.nav-cut circle');
            return {...NAV.lastFrame, ring: m ? parseFloat(m.style.width) : 0, ringOp: m ? +getComputedStyle(m).opacity : 0,
                    flashR: fl ? +fl.getAttribute('r') : 0}; }""")
        fr.append(f)
    pk = max(fr, key=lambda f: f["flash"])
    assert pk["flash"] > .9 and fin - 16 <= pk["t"] <= fin + 8, pk                            # 刃合拢那一刻最亮
    assert all(f["flash"] < .02 for f in fr if f["t"] >= fin + 60 or f["t"] < fin - 16)        # --d-anticip 内退掉；之前不提前闪
    assert 1.4 <= 2 * pk["flashR"] / c["sh"] <= 1.6, (pk, c["sh"])                            # 直径 ≈ 1.5 × 剪刀身长
    assert max(f["flare"] for f in fr) > .9 and all(f["flare"] < .02 for f in fr if f["t"] >= fin + 180)
    rings = [f for f in fr if f["ring"]]
    assert rings and .75 <= rings[0]["ring"] / c["sh"] <= .85, (rings[:1], c["sh"])          # 雾环 ≈ 0.8 × 剪刀身长（原 0.43）
    assert max(f["ringOp"] for f in rings) > .7
    ring_end = c["open"] + a.js("() => MO.D.fold")                                          # 雾环 open + --d-fold 前收完（review r1 #1：原来拖到 880ms，压在新屏上）
    assert all(not f["ring"] for f in fr if f["t"] >= ring_end + 8), [f["t"] for f in rings][-3:]
    assert max(f["bits"] for f in fr if f["t"] > fin) >= 18
    a.adv(16)
    assert not a.state()["busy"]
    _empty(a)


def test_snip_frames_do_not_force_layout(app):
    """R203：剪的过程中 nav.js 不再每帧 / 末剪时读布局（雾环尺寸建环时就定、布的位置开剪前量好）。"""
    a = app(w=1280, h=800)
    a.js("""() => { window.__lay = 0; const P = Element.prototype, H = HTMLElement.prototype;
        const gb = P.getBoundingClientRect; P.getBoundingClientRect = function () { if (window.__count) __lay++; return gb.call(this); };
        for (const k of ['offsetWidth', 'offsetHeight']) { const d = Object.getOwnPropertyDescriptor(H, k);
          Object.defineProperty(H, k, {get() { if (window.__count) __lay++; return d.get.call(this); }, configurable: true}); } }""")
    a.js("() => NAV.go('party', 'wheel', {y: 400})")
    a.js("() => { window.__count = true; }")
    a.adv(CUT_END + 16, 8)
    assert a.js("() => __lay") == 0
    assert not a.state()["busy"]


class _Touch:
    def __init__(self, b):
        self.b = b

    def new_context(self, **kw):
        return self.b.new_context(has_touch=True, **kw)


def test_touch_stroke_switches_and_screens_allow_only_vertical_pan(browser, server):
    """R203 建议 1：#screens touch-action:pan-y——单指横划不再被浏览器 pointercancel，能走到判定、剪开。"""
    a = App(_Touch(browser), server, w=1280, h=800, manual=False)
    assert a.js("() => getComputedStyle(document.querySelector('#screens')).touchAction") == "pan-y"
    x, y = _mid(a)
    cdp = a.ctx.new_cdp_session(a.p)
    a.js("() => { window.__pc = 0; document.querySelector('#screens').addEventListener('pointercancel', () => __pc++); }")
    tp = lambda t, xx: cdp.send("Input.dispatchTouchEvent", {"type": t, "touchPoints": [] if t == "touchEnd" else [{"x": xx, "y": y}]})
    tp("touchStart", x)
    for i in range(1, 25):
        tp("touchMove", x + 640 * i / 24)
        a.p.wait_for_timeout(16)
    tp("touchEnd", x + 640)
    a.p.wait_for_timeout(100)
    assert a.js("() => __pc") == 0
    assert a.js("() => NAV.page") == "party" and a.js("() => NAV.lastVerdict.ok")
    # 剪开的转场按共享时钟走（每帧最多 50ms）：CI runner 慢时 1.2s 墙上时间不够走完（12-28）。等共享时钟也走够 1.2s 再查
    t0 = a.js("() => MO.now()")
    a.p.wait_for_timeout(1200)
    a.p.wait_for_function("t => MO.now() >= t", arg=t0 + 1200, timeout=30000)
    assert not a.state()["busy"]
    a.close()


@pytest.mark.parametrize("how", ["blur", "hidden", "lostcapture", "pointercancel"])
def test_gesture_cancels_cleanly_when_window_loses_focus(app, how):
    """R203 建议 2：按住划到一半切走窗口 / 标签页被藏 / 指针捕获被收走 / pointercancel：一律取消——粉笔淡出、剪刀收起、不切屏；
    回来以后在右半边点一下也不会拿旧手势去判定。"""
    a = app(w=1280, h=800)
    x, y = _mid(a)
    m = a.p.mouse
    m.move(x, y)
    m.down()
    for i in range(1, 13):
        m.move(x + 600 * i / 12, y)
        a.adv(16, 16)
    assert a.js("() => NAV.lastArm && NAV.lastArm.ready")
    a.js({"blur": "() => dispatchEvent(new Event('blur'))",
          "hidden": "() => { Object.defineProperty(document, 'hidden', {get: () => true, configurable: true}); document.dispatchEvent(new Event('visibilitychange')); delete document.hidden; }",
          "lostcapture": "() => document.querySelector('#screens').dispatchEvent(new PointerEvent('lostpointercapture', {pointerId: 1, bubbles: true}))",
          "pointercancel": "() => document.querySelector('#screens').dispatchEvent(new PointerEvent('pointercancel', {pointerId: 1, bubbles: true}))"}[how])
    assert a.js("() => NAV.lastTier") == "retract"
    a.adv(400)
    m.up()                                                           # 在"别的程序"里松手：这里收到的 pointerup 不再有手势可判
    m.click(*a.free_point(None, .6, .9))
    a.adv(400)
    assert a.js("() => NAV.page") == "music" and not a.state()["busy"]
    assert not a.js("() => document.querySelector('#screens').classList.contains('nav-drag')")
    _empty(a)


@pytest.mark.parametrize("frm", ["music", "party"])
def test_full_stroke_cuts_along_the_chalk_line(app, frm):
    """一整道从左到右的划线：拖动中什么都不切（轨道、页面不动）；48px 后剪刀出现在起手点、粉笔线跟着指针；
    松手 → 剪刀从起手点沿粉笔线剪到终点，露出另一页（永远是另一页）。"""
    a = app(page=frm)
    to = "party" if frm == "music" else "music"
    x, y = _mid(a)
    m = a.p.mouse
    m.move(x, y)
    m.down()
    m.move(x + 40, y + 2)
    assert a.js(LAYER_N) == 0                                   # < 48px：什么都没有
    for i in range(1, 21):
        m.move(x + 40 + 22 * i, y + 2 + i)
        a.adv(16, 16)
    s = a.state()
    assert s["page"] == frm and not s["busy"] and s["cut"] == 1 and s["rots"] >= 2
    assert a.js("() => document.querySelector('#track').style.transform") in ("", "none", "translateX(-50%)")
    arm = a.js("() => NAV.lastArm")
    assert abs(arm["x"] - x) < 1.5 and abs(arm["y"] - y) < 1.5 and arm["op"] > .99, arm      # 剪刀在起手点
    assert abs(arm["ang"]) < .2 and arm["ready"] and arm["th"] > 35                           # 刃朝右；够长了：张到 36°
    assert a.js("() => NAV.lastPaint.len") > 470                                               # 粉笔线跟到指针
    m.up()
    v = a.js("() => NAV.lastVerdict")
    assert v["ok"] and v["dx"] >= v["need"] == 336, v
    s = a.state()
    assert s["page"] == to and s["tier"] == "full" and s["busy"]
    c = a.js("() => NAV.lastCut")
    assert abs(c["start"][0] - x) < 1.5 and abs(c["end"][0] - (x + 480)) < 2, c
    a.adv(CUT_END + 16)
    s = a.state()
    assert s["page"] == to and not s["busy"] and s["cut"] == 0
    _empty(a)
    assert a.js("() => document.querySelector('#track').classList.contains('rev')") is False
    assert a.saved == [{"general": {"nav_page": to}}]


def test_scissors_ready_state_follows_verdict_and_retracts_cleanly(app):
    """划到一半（不够长）：剪刀待命 30°；过了门槛：36°；又往回拉到不够：回 30°。松手不够 → 收起，什么都不留。"""
    a = app()
    x, y = _mid(a)
    m = a.p.mouse
    m.move(x, y)
    m.down()
    for i in range(1, 11):
        m.move(x + 20 * i, y)
        a.adv(16, 16)
    a.adv(200, 16)
    f = a.js("() => NAV.lastArm")
    assert not f["ready"] and abs(f["th"] - 30) < .5, f
    m.move(x + 360, y); a.adv(200, 16)
    f = a.js("() => NAV.lastArm")
    assert f["ready"] and abs(f["th"] - 36) < .5, f
    m.move(x + 250, y); a.adv(200, 16)
    f = a.js("() => NAV.lastArm")
    assert not f["ready"] and abs(f["th"] - 30) < .5, f
    m.up()
    assert a.state()["tier"] == "retract" and a.state()["page"] == "music"
    a.adv(240)
    assert not a.state()["busy"]
    _empty(a)
    assert a.saved == []


REJECTS = {
    "short": lambda x, y: _line(x, y, 300),                                      # 300 < max(240, 35% × 960 = 336)
    "vertical": lambda x, y: _line(x, y, 60, 0, 3) + _line(x + 60, y, 380, 160)[1:],   # 终点 dy 160 > 35% × 440
    "arc": lambda x, y: _line(x, y, 80, 0, 4) + _line(x + 80, y, 150, -170, 10)[1:] + _line(x + 230, y - 170, 210, 170, 10)[1:],   # 回到原高度，但中途偏离 170 > 35% × 440
    "leftward": lambda x, y: _line(x, y, 400) + _line(x + 400, y, -330)[1:],     # 最后往回拉：净位移不够（并且往回 330）
    "jitter": lambda x, y: [(x, y)] + [(x + 60 + (110 if i % 2 else 0) + i * 12, y + (i % 3) * 4) for i in range(26)],   # 手抖来回：终点够远，但往回走太多
}


@pytest.mark.parametrize("kind", list(REJECTS))
def test_rejected_strokes_never_switch(app, kind):
    a = app()
    x, y = _mid(a)
    pts = REJECTS[kind](x, y)
    _stroke(a, pts, adv=16)
    v = a.js("() => NAV.lastVerdict")
    assert v and not v["ok"], v
    if kind == "jitter":
        assert v["dx"] >= v["need"] and v["back"] > .25 * v["dx"], v        # 不是因为不够长，而是来回抖
    s = a.state()
    assert s["page"] == "music" and s["tier"] == "retract" and a.saved == []
    a.adv(240)
    s = a.state()
    assert not s["busy"] and s["track"] in ("", "none") and a.js("() => document.querySelector('#track').classList.contains('rev')") is False
    _empty(a)


def test_lite_and_off_strokes_have_chalk_only(app):
    """lite：只有粉笔线（透明度），没有剪刀；够长 → --d-lite 先出后进；off：瞬时，什么都不留。"""
    a = app(motion="lite")
    x, y = _mid(a)
    m = a.p.mouse
    m.move(x, y); m.down()
    for i in range(1, 21):
        m.move(x + 22 * i, y); a.adv(16, 16)
    assert a.state()["cut"] == 1 and a.state()["rots"] == 0
    m.up()
    s = a.state()
    assert s["page"] == "party" and s["tier"] == "lite"
    a.adv(LITE_END + 16)
    assert not a.state()["busy"] and a.js(LAYER_N) == 0
    b = app(motion="off")
    x, y = _mid(b)
    _stroke(b, _line(x, y, 440))
    s = b.state()
    assert s["page"] == "party" and s["tier"] == "off" and not s["busy"] and b.js(LAYER_N) == 0


def _stroke_full(a):
    x, y = _mid(a)
    m = a.p.mouse
    m.move(x, y); m.down()
    for i in range(1, 21):
        m.move(x + 22 * i, y); a.adv(16, 16)
    armed = a.state()
    m.up()
    return armed


def test_third_stroke_in_10s_still_cuts_with_scissors(app):
    """BACKLOG-2.2 0-a（"剪刀偶尔失效"的回归）：10 秒内连续 3 次拖动，每次都是完整剪刀——划线时剪刀待命，
    松手后沿粉笔线剪开（布被 clip-path 分开），从不退化成点击档的平移。"""
    a = app()
    for n, to in enumerate(("party", "music", "party")):
        armed = _stroke_full(a)
        assert armed["rots"] >= 2 and armed["cut"] == 1, (n, armed)          # 剪刀在待命，不是只有粉笔线
        s = a.state()
        assert s["tier"] == "full" and s["page"] == to, (n, s)
        a.adv(600)
        assert a.js("() => NAV.lastFrame.clip") and a.js("() => NAV.lastFrame.scissors") == 1, n   # 沿剪口分开
        assert a.js("() => document.querySelector('#track').style.transform") in ("", "translateX(-50%)"), n  # 轨道没有在平移
        a.adv(CUT_END)
        assert not a.state()["busy"]
        _empty(a)


def test_stroke_cuts_along_chalk_even_without_shears_asset(browser, server):
    """0-a：剪刀素材读不到（SH = null）时，划线照样走 cutAlong 沿粉笔线剪开（没有剪刀图形、切口照常），不走 clickSwitch 平移。"""
    a = App(browser, server, shears=False)
    try:
        assert a.js("() => document.querySelectorAll('[id$=-lod1]').length") == 0
        for to in ("party", "music", "party"):
            armed = _stroke_full(a)
            assert armed["cut"] == 1 and armed["rots"] == 0, armed
            assert a.state()["tier"] == "full" and a.state()["page"] == to
            a.adv(600)
            f = a.js("() => NAV.lastFrame")
            assert f["clip"] and f["scissors"] == 0 and f["cut"] > 200, f
            a.adv(CUT_END)
            assert not a.state()["busy"]
            _empty(a)
    finally:
        a.close()


def test_interrupting_a_cut_leaves_nothing(app):
    """剪到一半按快捷键：直接跳到终态（布不再裁切、垫层撤掉），再按键盘档切；没有残留。"""
    a = app()
    a.js("() => NAV.go('party', 'wheel')")
    a.adv(700)
    assert a.js("() => NAV.lastFrame.clip")
    a.p.keyboard.press("Control+1")
    s = a.state()
    assert s["page"] == "music" and s["tier"] == "fade"
    a.adv(SWAP_END + 16)
    _empty(a)


def test_reverse_mid_slide_turns_from_current_position(app):
    """Tester 8（SKILL §3.4）/ R-007 PR C：先退后进进行到一半反向——从当时看得见的那屏、当时的透明度接着退，不先跳到终态（不闪回 1）。"""
    a = app()
    a.p.keyboard.press("Control+2"); a.adv(SWAP_END + 16)    # 用掉"启动后第一次点击 = 完整一刀"
    a.js("() => NAV.go('music', 'click')")
    a.adv(160)
    O = "() => [+getComputedStyle(document.querySelector('#scr-music')).opacity, +getComputedStyle(document.querySelector('#scr-party')).opacity]"
    m0, p0 = a.js(O)
    assert .3 < m0 < 1 and p0 == 0, (m0, p0)
    a.js("() => NAV.go('party', 'click')")
    m1, p1 = a.js(O)
    assert m1 <= m0 + .01 and p1 == 0, (m0, m1, p1)     # 同一帧：配乐屏不跳回 1
    a.adv(16)
    assert a.js(O)[0] < m0
    a.adv(SWAP_END)
    s = a.state()
    assert s["page"] == "party" and not s["busy"] and s["cut"] == 0


# ---------------- WS1：针织成就页上划线——剪开的是整页本身，露出"另一页"（以下层页为基准） ----------------
@pytest.mark.parametrize("lower,to", [("party", "music"), ("music", "party")])
def test_stroke_on_stitchwork_page_cuts_the_page_itself(app, lower, to):
    a = app(page=lower)
    _sw(a)
    x, y = _mid(a, "#sw")
    m = a.p.mouse
    m.move(x, y); m.down()
    for i in range(1, 21):
        m.move(x + 22 * i, y); a.adv(16, 16)
    s = a.state()
    assert a.js("() => SW.isOpen()") and s["page"] == lower and not s["busy"] and s["rots"] >= 2, s     # 划的时候什么都不切
    m.up()
    s = a.state()
    assert s["page"] == to and s["tier"] == "full" and s["busy"] and a.js("() => SW.isOpen()")       # 整页留着，被剪的就是它
    a.adv(640)
    r = a.js("() => ({clip: document.querySelector('#sw').style.clipPath, track: document.querySelector('#track').style.transform})")
    assert r["clip"].startswith("polygon(") and r["track"] == ("translateX(-50%)" if to == "party" else ""), r   # 下面已经是另一页
    a.adv(CUT_END - 640 + 16)
    s = a.state()
    assert not a.js("() => SW.isOpen()") and s["page"] == to and not s["busy"]
    _empty(a)


def test_stroke_on_stitchwork_page_short_and_lite(app):
    a = app(page="party")
    _sw(a)
    x, y = _mid(a, "#sw")
    _stroke(a, _line(x, y, 200), adv=16)                     # 不够长：什么都不发生
    a.adv(240)
    assert a.js("() => SW.isOpen()") and a.state()["page"] == "party" and a.saved == []
    _empty(a)
    b = app(page="party", motion="lite")
    _sw(b)
    x, y = _mid(b, "#sw")
    _stroke(b, _line(x, y, 440), adv=16)
    s = b.state()
    assert not b.js("() => SW.isOpen()") and s["page"] == "music" and s["tier"] == "lite" and s["rots"] == 0


# ---------------- WS1：启动画面换成 r3.5 剪刀；只动 transform / opacity（合成线程，开屏不卡） ----------------
def test_splash_uses_r35_shears_and_compositor_only_properties(browser, server):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    p = ctx.new_page()
    errs = []
    p.on("pageerror", lambda e: errs.append(str(e)))
    S = {"general": {"language": "zh", "player_confirmed": True, "motion_level": "full", "platform": "linux", "nav_page": "music", "nav_hint_v": 1},
         "moments": {}, "groups": [], "players": [], "version": "2.0.3"}
    p.route("**/api/**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"ok": True, "data": S} if "settings" in r.request.url else {"ok": True, "data": MOMENTS} if "/moments" in r.request.url else {"ok": False})))
    p.goto(f"http://127.0.0.1:{server}/index.html")
    p.wait_for_function("() => document.querySelectorAll('#splash .shr .arm').length === 3")
    r = p.evaluate("""() => { const sp = document.getElementById('splash'), A = sp.getAnimations({subtree: true});
        const props = new Set(); for (const a of A) for (const k of a.effect.getKeyframes()) for (const n of Object.keys(k)) props.add(n);
        return {n: A.length, props: [...props].sort(), arms: [...sp.querySelectorAll('.shr .arm')].map(d => d.querySelectorAll('.rot').length),
                pivot: sp.querySelectorAll('.shr .pivot').length, size: Math.min(...[...sp.querySelectorAll('.shr .arm svg')].map(v => v.getBoundingClientRect().height)), boot: document.documentElement.classList.contains('boot'),
                hidden: getComputedStyle(document.querySelector('header')).visibility}; }""")
    assert r["n"] >= 20 and set(r["props"]) <= {"transform", "opacity", "offset", "easing", "composite", "computedOffset"}, r
    assert r["size"] > 150, r                                         # 剪刀量得到尺寸（素材早于 data-motion 到时，#splash 还是 display:none，曾量成 0）
    assert r["arms"] == [2, 2, 0] and r["pivot"] == 1, r            # r3.5 的两半（lod1 每半两层：投影 + 刃面）+ 铆钉，各自一层
    assert r["boot"] and r["hidden"] == "hidden", r                  # 幕布盖着时下面的界面不画
    p.wait_for_timeout(1300)
    # 显形时不起任何过渡（visibility 继承下去会让 transition:all 的后代各起一个主线程过渡，幕布分开时每帧重算样式）
    r = p.evaluate("""() => ({boot: document.documentElement.classList.contains('boot'), unboot: document.documentElement.classList.contains('unboot'),
        vis: document.getAnimations().filter(a => a.transitionProperty === 'visibility').length})""")
    assert r == {"boot": False, "unboot": True, "vis": 0}, r
    p.wait_for_timeout(1300)
    assert p.evaluate("() => !document.getElementById('splash') && !document.documentElement.classList.contains('unboot')") and not errs, errs
    ctx.close()


@pytest.mark.parametrize("dpr", [1, 2])
def test_splash_wordmark_fits_inside_its_wipe_box(browser, server, dpr):
    """R203 M2：开屏字标整个落在 .wr（overflow:hidden）里——第一个 S 不再被裁成"J"。换成更宽的字体（等宽 + 粗）也一样：字宽由 textLength 定。"""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=dpr)
    p = ctx.new_page()
    S = {"general": {"language": "zh", "player_confirmed": True, "motion_level": "full", "platform": "linux", "nav_page": "music", "nav_hint_v": 1},
         "moments": {}, "groups": [], "players": [], "version": "2.0.3"}
    p.route("**/api/**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"ok": True, "data": S} if "settings" in r.request.url else {"ok": True, "data": MOMENTS} if "/moments" in r.request.url else {"ok": False})))
    p.goto(f"http://127.0.0.1:{server}/index.html")
    p.wait_for_function("() => document.querySelector('#splash .word text')")
    fit = """(font) => { const sp = document.getElementById('splash'), tx = sp.querySelector('.word text');
        if (font) tx.style.fontFamily = font;
        sp.getAnimations({subtree: true}).forEach(a => { a.pause(); a.currentTime = 1100; });   // 揭开动画已结束、字标还没淡出
        const wr = sp.querySelector('.wr').getBoundingClientRect(), r = tx.getBoundingClientRect(), b = tx.getBBox(), vb = tx.ownerSVGElement.viewBox.baseVal;
        return {in: r.left >= wr.left - .5 && r.right <= wr.right + .5, bx: b.x, br: b.x + b.width, vw: vb.width, wl: wr.left, wr: wr.right, l: r.left, r: r.right}; }"""
    for font in (None, "'DejaVu Sans Mono', monospace", "serif"):
        r = p.evaluate(fit, font)
        assert r["in"] and r["bx"] >= 0 and r["br"] <= r["vw"], (font, r)
    ctx.close()


# ---------------- 起手 / 排除（条件 6；N1 第 3 条：只"从左往右"） ----------------
@pytest.mark.parametrize("frm", ["music", "party"])
def test_right_to_left_drag_never_switches(app, frm):
    """右往左拖不切屏：往左起手根本不认领——没有粉笔、没有剪刀、轨道不动，不写回。"""
    a = app(page=frm)
    x, y = a.free_point(x0=.47, x1=.49)
    m = a.p.mouse
    m.move(x, y); m.down()
    for i in range(1, 13):
        m.move(x - 36 * i, y)
        assert a.js(LAYER_N) == 0 and a.js("() => document.querySelector('#screens').classList.contains('nav-drag')") is False
    m.up()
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


def test_swipe_on_stitchwork_page_right_to_left_and_right_half_do_nothing(app):
    a = app(page="party")
    _sw(a)
    x, y = _sw_point(a)
    a.drag(-300, at=(x + 200, y))
    a.drag(300, at=(a.js("() => innerWidth") * .6, y))
    a.adv(640)
    assert a.js("() => SW.isOpen()") and a.state()["page"] == "party" and a.saved == []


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


def test_wheel_on_stitchwork_page_cuts_the_page_then_closes(app):
    """横扫与划线同语义：完整一刀剪开的是整页本身，剪完整页关掉、下层是另一页。"""
    a = app(page="party")
    _sw(a)
    _wheel(a, -120, target="#sw")
    s = a.state()
    assert a.js("() => SW.isOpen()") and s["page"] == "music" and s["tier"] == "full"
    a.adv(CUT_END + 16)
    assert not a.js("() => SW.isOpen()") and a.state()["page"] == "music"
    _empty(a)


# ---------------- 空闲（F.3 / 分镜 0.2） ----------------
def test_idle_after_switch_is_zero(app):
    a = app(manual=False)
    a.js("() => NAV.go('party', 'click')")
    a.p.wait_for_timeout(1300)
    # 计入全部运行中的动画，只除去 plan Amendment 8 第 8 条分给 U8 的循环（.card spin、.mini、塔罗 6 个）和豁免的 .pbar.ind
    r = a.js("""() => [MO.activeCount(), MO.rafLive() ? 1 : 0, document.getAnimations().filter(x => x.playState === 'running'
              && !['spin', 'bar', 'bob', 'march', 'invite', 'breathe', 'floaty', 'pulse', 'indet'].includes(x.animationName)).length]""")
    assert r == [0, 0, 0], r
    # U3 份内的循环（顶栏彩虹 / 品牌字 slide、.aura、.chip pulse、moSnip）：顶栏里一个运行中的动画都没有
    assert a.js("() => document.getAnimations().filter(x => x.playState === 'running' && x.effect.target && x.effect.target.closest && x.effect.target.closest('header')).length") == 0
    assert a.state()["cut"] == 0


# ---------------- U3 r2 R4 / R7 ----------------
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


def test_handle_click_focuses_new_handle(app):
    """Tester 10：在把手上按 Enter 切屏后，焦点落到新屏的把手上。"""
    a = app()
    a.js("() => document.querySelector('#scr-music .seam-handle').focus()")
    a.p.keyboard.press("Enter")
    a.adv(SWAP_END + 16)
    assert a.js("() => document.activeElement === document.querySelector('#scr-party .seam-handle')")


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
    assert h and h["tx"] == "从左往右滑动，切换到组排" and h["ok"] == "知道了" and h["left"] >= 24 and h["right"] <= 960, h
    assert {"general": {"nav_hint_v": 1}} in a.saved and a.S["general"]["nav_hint_v"] == 1
    # 示意（WS1，和真正的手势一致）：剪刀在把手右侧起手点待命 → 粉笔线往右画出 → 沿线两短剪剪出切缝；--d-hint 内播完，什么都不留；
    # 切缝永远不超过刃交点到过的最远处（N2）；剪刀包围盒离视口左边 ≥ 12px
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
    hi = -1e9
    for f in fr:
        if f["n"]:
            hi = max(hi, f["cross"])
            assert f["deep"] <= hi + .01 and f["deep"] <= f["drawn"] + .01, f    # N2；只剪画好的粉笔线
    assert max(f["drawn"] for f in fr) > 60 and max(f["deep"] for f in fr) > 20
    assert fr[0]["x0"] - fr[0]["back"] >= 12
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
    assert h and h["tx"] == "从左往右滑动，切换到配乐", h
    a.adv(1600)
    a.drag(.45 * 960)                                               # 第一次切屏：布片收起
    a.adv(CUT_END + 16)
    assert _hint(a) is None and a.state()["page"] == "music"


@pytest.mark.parametrize("lang,txt", [("en", "Swipe left to right to switch to Party"), ("es", None), ("ja", None), ("ko", None)])
def test_hint_lite_is_opacity_only_and_translated(app, lang, txt):
    a = app(general={"nav_hint_v": 0}, motion="lite", lang=lang)
    a.adv(HINT_AT + 100)
    h = _hint(a)
    assert h and h["tx"] and "{" not in h["tx"] and h["ok"] and h["right"] <= 960, h
    if txt:
        assert h["tx"] == txt
    a.adv(1400)
    assert a.js("() => NAV.lastHint") == {"level": "lite", "demo": False} and a.js("() => document.querySelectorAll('.mo-layer .nav-hint-demo').length") == 0


# 基线 #11（PM：配乐屏五种语言、960 到 1440 都必须能出）。这个夹具用默认的每排 3 张卡（品鉴师三次复验：2 张一排的夹具抓不到 960 西语不出）
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("w,h", [(960, 640), (960, 680), (1040, 700), (1100, 760), (1280, 800), (1440, 900)])
def test_hint_always_shows_on_music_with_default_cards(app, lang, w, h):
    a = app(general={"nav_hint_v": 0}, motion="lite", lang=lang, w=w, h=h)
    a.adv(HINT_AT + 100)
    assert a.js("() => NAV.lastHintPlace") is not None
    assert a.S["general"]["nav_hint_v"] == 1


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
