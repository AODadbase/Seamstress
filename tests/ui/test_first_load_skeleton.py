"""round9 PR-5 PM 裁定 1：首次打开时场景表（api moments）还没回来，下半屏不许空着——先摆静态占位卡，数据到了再换成真卡。

- 丝绸 / 海报（stage.js skeletonCards，#lgroups 里的 .lg-sk）和经典（#groups 里静态的 .sk-grp）：3 个主题 × 720 / 960 / 1280 / 1440，
  场景表挂起时下半屏有看得见的占位卡（在视口里、有面积、画出了布纹），没有字、不进 Tab、读屏不念；
- 静态：full / lite / off / 系统减弱动态效果下，占位卡上一个动画都没有；lite / off / 减弱动态效果下隔 600ms 两张截图逐像素相同；
- 换成真卡时丝绸的舞台和下半屏不跳（占位和真卡同一套网格、同高）；经典占位卡和真卡同高；
- 第一次就读不出：占位留着，舞台写「读不出 + 重试」，重试成功换成真卡；读到空表不再出占位；
- 设置还没回来（场景表的请求都还没发出）时舞台不闪「还没有配乐」（当成读取中的前 400ms）。

「读取中」只有 400ms ～ 6.4s 这一段（stage.js LOAD_SHOW / LOAD_N，满 6 秒没回来就是「读不出」）。要在「正在读取」里断言的用例用
First(..., hold=True)：假时钟（打开页面前装好，照常走）+ 首屏准备完后停住时钟、重新开始一次首次读取、推进 450ms，
舞台确定停在「正在读取」——不靠「准备首屏 + 开始等」在 6.4 秒内跑完（满载的 CI 上跑不完：等到的是「读不出」，干等 30 秒超时）。
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SIZES = [(720, 450), (960, 680), (1280, 800), (1440, 900)]
THEMES = ["", "ink", "blue-white"]
LOOKS = ["silk", "poster", ""]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


# 读取到哪一步：新外观看舞台（load0 / load / error …）；经典没有舞台，看 stage.js 记的读取阶段（load / ok / err）
LOADING = "() => { const s = document.querySelector('#stage'); return s ? s.dataset.state : STAGE._ST.load.ph; }"


class First:
    """一次「首次打开」：真实 index.html，moments 按 self.moments 回（None = 挂起，不回），settings_get 可以挂起。"""

    def __init__(self, env, look="silk", theme="", w=1440, h=900, motion="off", lang="zh", hang_settings=False, reduce=False, hold=False):
        b, port = env
        self.ctx = b.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce" if reduce else "no-preference")
        self.p = self.ctx.new_page()
        self.errs, self.calls = [], []
        self.p.on("pageerror", lambda e: self.errs.append(str(e)))
        self.moments = None
        self.hang_settings = hang_settings
        S = {"general": {"language": lang, "player_confirmed": True, "motion_level": motion, "platform": "linux", "nav_page": "music",
                         "ui_look": look, "ui_theme": theme}, "moments": {}, "groups": [], "players": [], "version": E.APP_VERSION}
        for g, ids in E.GROUPS:
            for i in ids:
                S["moments"][i] = {"enabled": True, "game_volume": 1.0, "team": "any"}
        S["groups"] = [{"group": g, "ids": ids} for g, ids in E.GROUPS]

        def route(r):
            name = r.request.url.split("/api/")[1].split("?")[0]
            self.calls.append(name)
            if name == "settings_get":
                if self.hang_settings:
                    return
                body = {"ok": True, "data": S}
            elif name == "moments":
                body = self.moments(name) if callable(self.moments) else self.moments
                if body is None:
                    return
            elif name == "state":
                body = {"ok": True, "data": {"playing": "", "track": "", "phase": "Lobby", "lcu": True, "party_rev": 1}}
            else:
                body = {"ok": False, "error": "stub"}
            r.fulfill(status=200, content_type="application/json", body=json.dumps(body, ensure_ascii=False))
        self.p.route("**/api/**", route)
        self.held = hold
        if hold:
            self.p.clock.install()                # 打开页面前装好：页面里所有计时器都走假时钟（这时照常走），后面停住时没有漏网的真计时器
        q = "?theme=" + theme + ("&look=" + look if look else "")
        self.p.goto(f"http://127.0.0.1:{port}/index.html{q}")
        self.p.wait_for_function("() => window.NAV && window.MO && MO.D")
        if not hang_settings:
            self.p.wait_for_function("() => typeof SET !== 'undefined' && SET && SET.general")
            self.wait_calls("moments")
        self.p.evaluate("""() => { document.getElementById('splash')?.remove(); document.documentElement.classList.remove('boot');
                                   document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on')); document.querySelector('#wizard')?.remove(); }""")
        self.p.evaluate("() => document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))")
        if hold:
            self.hold_loading()

    def hold_loading(self):
        """停住时钟，从这一刻重新开始一次首次读取（还没读到过：stage.js 照「首次」算，桩照样挂起），推进 450ms 过掉前 400ms 的「不出字」：
        舞台停在「正在读取」，不管前面准备首屏用了多久（真时间过了 6.4s 首次读取早就变成「读不出」了）。"""
        self.p.clock.pause_at(self.js("() => Date.now()") + 1)
        n = self.calls.count("moments")
        self.js("() => { loadMoments().catch(() => {}); }")
        self.wait_calls("moments", n + 1)
        self.p.clock.run_for(450)
        st = self.js(LOADING)
        assert st == "load", st

    def wait_calls(self, name, n=1):
        for _ in range(400):
            if self.calls.count(name) >= n:
                return
            self.p.wait_for_timeout(10)
        raise AssertionError("no %s call" % name)

    def js(self, code, arg=None):
        return self.p.evaluate(code, arg)

    def close(self):
        errs = self.errs
        self.ctx.close()
        assert not errs, errs


@pytest.fixture(autouse=True)
def _close_pages(monkeypatch):
    made = []
    orig = First.__init__

    def init(self, *a, **k):
        made.append(self)
        orig(self, *a, **k)
    monkeypatch.setattr(First, "__init__", init)
    yield
    for f in made:
        try:
            f.ctx.close()
        except Exception:
            pass


# 下半屏的占位：看得见的占位卡（在视口里、不在 hidden 里、有面积）、每张卡里画了布纹（背景图不是 none）、整块没有字、没有可聚焦的东西、读屏不念
LOWER = r"""(look) => {
  const box = document.querySelector(look ? '#lgroups' : '#groups'), sel = look ? '.lg-sk .lg-card' : '.sk-grp .sk-card';
  const bar = look ? '.lg-skn' : '.sk-n';
  const vis = e => !e.closest('[hidden]') && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const cards = box ? [...box.querySelectorAll(sel)].filter(vis) : [];
  const inView = cards.filter(c => { const r = c.getBoundingClientRect(); return r.width > 8 && r.height > 8 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth; });
  const woven = inView.filter(c => { const b = c.querySelector(bar); return b && b.getBoundingClientRect().width > 8 && getComputedStyle(b).backgroundImage.includes('gradient'); });
  const sk = box ? [...box.querySelectorAll(look ? '.lg-sk' : '.sk-grp')] : [];
  const r = box ? box.getBoundingClientRect() : {height: 0};
  return {n: cards.length, inView: inView.length, woven: woven.length, h: r.height,
    text: sk.map(s => s.textContent).join('').trim(), hidden: sk.every(s => s.getAttribute('aria-hidden') === 'true' && s.inert),
    focusable: sk.reduce((k, s) => k + s.querySelectorAll('button, a, input, [tabindex]').length, 0),
    real: box ? box.querySelectorAll(look ? '.lg-card[data-scene]' : '.card').length : 0};
}"""


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("look", LOOKS)
def test_lower_half_shows_skeleton_while_loading(env, look, theme, w, h):
    """场景表挂起：下半屏有占位卡（720 至少 6 张、其余至少 3 张整张在视口里，都画了布纹），没有字、读屏不念、不进 Tab。"""
    F = First(env, look=look, theme=theme, w=w, h=h, hold=True)   # 过了读取中前 400ms 的「不出字」，舞台写「正在读取」以后下半屏仍然是占位
    assert F.js("() => document.documentElement.dataset.look || ''") == look
    assert F.js("() => document.documentElement.dataset.theme || ''") == theme
    r = F.js(LOWER, look)
    need = 6 if (look == "silk" and w < 840) else 3
    assert r["real"] == 0, r
    assert r["inView"] >= need and r["woven"] == r["inView"], r
    assert r["text"] == "" and r["hidden"] and r["focusable"] == 0, r
    if look:
        # 占位在舞台下面：不和舞台重叠；丝绸整块在页脚上面（海报这时还是灰盒，下半屏在 #lkr 里滚动，只要求露出来的部分有占位）
        g = F.js("""() => { const s = document.querySelector('#stage').getBoundingClientRect(), l = document.querySelector('#lgroups').getBoundingClientRect(),
                     f = document.querySelector('footer').getBoundingClientRect(); return [s.bottom, l.top, l.bottom, f.top]; }""")
        assert g[0] <= g[1] + 1 and g[1] < g[3] - 60, g
        if look == "silk":
            assert g[2] <= g[3] + 1 and g[2] - g[1] > 60, g
    # Tab 走一圈不会落进占位
    for _ in range(40):
        F.p.keyboard.press("Tab")
        assert F.js("() => !!document.activeElement.closest('.lg-sk, .sk-grp')") is False
    F.close()


@pytest.mark.parametrize("motion,reduce", [("full", False), ("lite", False), ("off", False), ("full", True)])
@pytest.mark.parametrize("look", LOOKS)
def test_skeleton_is_static(env, look, motion, reduce):
    """占位卡没有任何动画（CSS 动画、过渡、WAAPI 都没有）；lite / off / 减弱动态效果下隔 600ms 两张截图逐像素相同（不扫光、不呼吸）。"""
    F = First(env, look=look, w=1440, h=900, motion=motion, reduce=reduce, hold=True)   # 舞台停在「正在读取」
    F.p.wait_for_timeout(500)                     # 真时间：CSS 动画 / 过渡不走假时钟，有的话这时已经开始了
    sel = "#lgroups" if look else "#groups"
    r = F.js("""(sel) => { const box = document.querySelector(sel), sk = [...box.querySelectorAll('.lg-sk, .sk-grp')];
      const nodes = sk.flatMap(s => [s, ...s.querySelectorAll('*')]);
      const anims = document.getAnimations().filter(a => a.effect && a.effect.target && nodes.includes(a.effect.target));
      const named = nodes.filter(n => ['', '::before', '::after'].some(p => getComputedStyle(n, p || null).animationName !== 'none'));
      return {n: nodes.length, anims: anims.length, named: named.length}; }""", sel)
    assert r["n"] > 10 and r["anims"] == 0 and r["named"] == 0, r
    if motion != "full" or reduce:
        clip = F.js("""(sel) => { const b = document.querySelector(sel).getBoundingClientRect(), y = Math.max(0, b.top), y2 = Math.min(innerHeight, b.bottom);
                       return {x: Math.max(0, b.left), y, width: Math.min(innerWidth, b.right) - Math.max(0, b.left), height: y2 - y}; }""", sel)
        a = F.p.screenshot(clip=clip, animations="allow")
        F.p.clock.run_for(600)                    # 页面里的计时器 / rAF 走 600ms（还在「正在读取」里：6.4s 才算读不出）
        F.p.wait_for_timeout(600)                 # CSS 动画也真的走 600ms
        assert F.js(LOADING) == "load"
        b = F.p.screenshot(clip=clip, animations="allow")
        assert a == b
    F.close()


def _release(F, data):
    """把场景表放回来：挂着的那次不管，改桩后再读一次（stage.js 按序号只认最新的一次）。"""
    F.moments = {"ok": True, "data": data}
    if F.held:
        F.p.clock.resume()                        # 换真卡这一步照常走时间（rAF、过渡）
    F.js("() => loadMoments()")
    F.p.wait_for_function("(c) => document.querySelectorAll(c).length > 0", arg="#lgroups .lg-card[data-scene], #groups .card")


REAL = [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "playlist", "ref": "p", "label": "Mix",
                                "count": 3, "tarot": None} for i in ids]}
        for g, ids in [("client", ["lobby", "matchmaking", "champ_select"]), ("rift", ["rift", "first_blood", "dragon", "voidgrubs", "baron", "elder_dragon"]),
                       ("fight", ["pentakill", "last_alive", "ally_wipe", "enemy_wipe"]), ("result", ["victory", "defeat"])]]


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("theme", THEMES)
def test_silk_stage_does_not_jump_when_cards_arrive(env, theme, w, h):
    """丝绸：占位卡换成真卡（出厂默认 15 个场景）时，舞台和下半屏的上下边不动（同一套网格、同高）；占位全部拿掉。"""
    F = First(env, look="silk", theme=theme, w=w, h=h, hold=True)   # 量占位的时候舞台确定是「正在读取」（不是 6.4s 以后的「读不出」）
    pos = "() => ['#stage', '#lgroups', '#st-pp'].map(s => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom)]; })"
    a = F.js(pos)
    _release(F, REAL)
    b = F.js(pos)
    assert F.js("() => document.querySelectorAll('#lgroups .lg-sk, #lgroups [data-state=sk]').length") == 0
    assert F.js("() => document.querySelector('#lgroups').dataset.sk") is None
    for (t0, b0), (t1, b1) in zip(a, b):
        assert abs(t0 - t1) <= 1 and abs(b0 - b1) <= 1, (a, b)
    F.close()


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("theme", THEMES)
def test_classic_skeleton_card_matches_real_card(env, theme, w, h):
    """经典：占位卡和真卡同高、同列宽；读到以后占位全部拿掉。"""
    F = First(env, look="", theme=theme, w=w, h=h)
    m = "(s) => { const c = document.querySelector(s).getBoundingClientRect(); return [Math.round(c.width), Math.round(c.height), Math.round(c.left)]; }"
    a = F.js(m, "#groups .sk-card")
    _release(F, REAL)
    b = F.js(m, "#groups .card")
    assert a == b, (a, b)
    assert F.js("() => document.querySelectorAll('#groups .sk-grp, #groups .sk-card').length") == 0
    F.close()


@pytest.mark.parametrize("look", ["silk", ""])
def test_first_load_error_keeps_skeleton_then_retry(env, look):
    """第一次就读不出：下半屏的占位留着（不空），丝绸舞台写「读不出」+ 重试；重试成功换成真卡。"""
    F = First(env, look=look, w=1440, h=900)
    F.moments = {"ok": False, "error": "timeout"}
    F.js("() => loadMoments().catch(() => {})")
    if look:
        F.p.wait_for_function("() => document.querySelector('#stage').dataset.state === 'error'")
    r = F.js(LOWER, look)
    assert r["inView"] >= 3 and r["real"] == 0, r
    F.moments = {"ok": True, "data": REAL}
    if look:
        F.p.click("#st-retry")
    else:
        F.js("() => loadMoments()")
    F.p.wait_for_function("(c) => document.querySelectorAll(c).length >= 15", arg="#lgroups .lg-card[data-scene], #groups .card")
    assert F.js(LOWER, look)["n"] == 0
    F.close()


def test_silk_empty_table_after_load_has_no_skeleton(env):
    """读到过一次（哪怕是空表）以后不再出占位：占位只代表「还没读到」。"""
    F = First(env, look="silk", w=1440, h=900)
    F.moments = {"ok": True, "data": []}
    F.js("() => loadMoments()")
    F.p.wait_for_function("() => document.querySelector('#stage').dataset.state === 'empty'")
    assert F.js("() => document.querySelectorAll('#lgroups .lg-sk').length") == 0
    F.close()


@pytest.mark.parametrize("look", ["silk", "poster"])
def test_stage_not_false_empty_before_settings(env, look):
    """设置还没回来（场景表的请求都还没发）：舞台当成读取中的前 400ms（不出字、▶ 不能按），不闪「还没有配乐 / 选第一首」；下半屏是占位。"""
    F = First(env, look=look, w=1440, h=900, hang_settings=True)
    r = F.js("() => ({state: document.querySelector('#stage').dataset.state, pp: document.querySelector('#st-pp').disabled, sk: document.querySelectorAll('#lgroups .lg-sk .lg-card').length})")
    assert r == {"state": "load0", "pp": True, "sk": 15}, r
    assert "moments" not in F.calls
    F.close()
