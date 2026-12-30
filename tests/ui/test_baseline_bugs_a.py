"""UI 基线（main 0a33dfc，ui-critic/reviews/2026-12-27-baseline-0a33dfc-BUGS.md）硬 bug 第一批的回归测试。

每条都在修复前的 main 上会红：
  #2 新装（没选过语言）时语言按系统 locale，不再固定 English；首开 → 向导 → 主界面同一种语言
  #4 针织成就全空横幅跟着当前语言（原来缓存了名人堂数据时只重画页头，横幅留着上一种语言）
  #5 针织成就整页打开时顶栏「配乐」下划线收起，当前页 = 「针织成就」
  #7 装备时中央名牌的档位名和列表 / 当前称号卡一致（四档 tier，不再读旧的三档稀有度）
  #8 战报开关在没设频道时的提示：不提 webhook，用提示图标（不是成功的 ✓）
#6（从没进组排房间时押注原因 = solo，不显示「重连中 · 断开」）在 tests/test_party.py::test_baseline6_not_in_party_is_not_offline。
"""
import json
import os
import re
import tempfile

import pytest

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

import sw_env as E  # noqa: E402

CJK = re.compile(r"[\u3400-\u9fff]")


@pytest.fixture(scope="module")
def server():
    proc, port = E.serve()
    yield port
    proc.terminate()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        b = E.launch(pw)
        yield b
        b.close()


def empty_hof():
    from seamstress.postgame import HallOfFame
    h = HallOfFame(os.path.join(tempfile.mkdtemp(), "hall_of_fame.json"))
    h._save = lambda: None
    return h


@pytest.fixture
def page(browser, server):
    made = []

    def mk(**kw):
        hof = kw.pop("hof", None) or empty_hof()
        p = E.Page(browser, server, hof, **kw)
        made.append(p)
        return p
    yield mk
    for p in made:
        p.close()


# ---------------------------------------------------------------- #2 新装默认语言
def fresh(browser, port, locale, langs=None, sys_lang=""):
    """全新配置：没选过语言、没确认播放器（向导会弹）；浏览器 locale = 系统语言。返回 (ctx, page, saved)。"""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale=locale)
    p = ctx.new_page()
    errs, saved = [], []
    p.on("pageerror", lambda e: errs.append(str(e)))
    if langs:
        p.add_init_script("Object.defineProperty(navigator, 'languages', {get: () => %s})" % json.dumps(langs))
    S = {"general": {"language": "", "player_confirmed": False, "motion_level": "off", "platform": "linux"},
         "moments": {}, "groups": [], "players": [], "version": "2.4.1", "sys_lang": sys_lang}

    def route(r):
        name = r.request.url.split("/api/")[1].split("?")[0]
        a = json.loads(r.request.post_data or "{}")
        if name == "settings_get":
            body = {"ok": True, "data": S}
        elif name == "settings_save":
            S["general"].update(a.get("general") or {})
            saved.append(a)
            body = {"ok": True, "data": S}
        elif name == "moments":
            body = {"ok": True, "data": E.MOMENTS}
        else:
            body = {"ok": False, "error": "stub"}
        r.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    p.route("**/api/**", route)
    p.goto(f"http://127.0.0.1:{port}/index.html")
    p.wait_for_function("() => window.NAV && document.querySelectorAll('.card').length > 0")
    return ctx, p, saved, errs


def wait_saved(p, saved, n0=0, timeout=3000):
    """等 settings_save 的记录多于 n0 条。记录在路由桩里写，桩只在 Playwright 调用期间执行：
    点完马上读，请求可能还没被桩处理（12-29 PR 171 CI：zh-TW 读到空列表）。短等待推动路由，3 秒上限，永远不存照样红。"""
    for _ in range(timeout // 20):
        if len(saved) > n0:
            return True
        p.wait_for_timeout(20)
    return len(saved) > n0


@pytest.mark.parametrize("locale,langs,want", [
    ("zh-CN", None, "zh"), ("zh-TW", None, "zh"), ("zh-HK", ["zh-HK", "en"], "zh"),
    ("ja-JP", None, "ja"), ("ko-KR", None, "ko"), ("es-ES", None, "es"), ("fr-FR", ["fr-FR", "fr"], "en"),
    ("de-DE", ["de-DE", "ja"], "ja"),            # 列表里第一个认得的
])
def test_b2_fresh_install_language_follows_system_locale(browser, server, locale, langs, want):
    ctx, p, saved, errs = fresh(browser, server, locale, langs)
    try:
        boot = p.evaluate("() => LANG")                            # 向导弹出前的主界面就已是这种语言（不先闪英文）
        p.wait_for_selector("#wizard.on", timeout=8000)
        s = p.evaluate("() => ({lang: LANG, wz: wzG.language, on: document.querySelector('#wzbody .langs button.on')?.textContent, html: document.documentElement.lang})")
        assert boot == want and s["lang"] == want and s["wz"] == want, s
        assert s["on"] == p.evaluate("k => LANGS[k]", want)
        # 首开 → 向导 → 主界面：一路下一步 / 跳过，存下来的语言和主界面一致（品鉴师新标准）
        n0 = len(saved)
        p.click("#wzft .btn.fill")
        assert wait_saved(p, saved, n0) and saved[-1]["general"]["language"] == want
        p.click("#wzft .wz-skip")
        p.wait_for_function("() => !document.querySelector('#wizard.on')")
        assert p.evaluate("() => LANG") == want
        assert all(x["general"].get("language", want) == want for x in saved)
        assert not errs, errs
    finally:
        ctx.close()


@pytest.mark.parametrize("locale,sys_lang,want", [("en-US", "zh", "zh"), ("en-US", "ja", "ja"), ("zh-CN", "", "zh"), ("en-US", "", "en")])
def test_b2_backend_system_language_wins_over_webview_locale(browser, server, locale, sys_lang, want):
    """WKWebView 的 navigator.languages 跟着 app 本地化走（没有 zh.lproj 时一直是 en-US）：后端读到的系统语言优先。"""
    ctx, p, saved, errs = fresh(browser, server, locale, sys_lang=sys_lang)
    try:
        assert p.evaluate("() => LANG") == want
        p.wait_for_selector("#wizard.on", timeout=8000)
        assert p.evaluate("() => wzG.language") == want
    finally:
        ctx.close()


def test_b2_saved_language_wins_over_locale(browser, server):
    """已存的语言优先：老用户重看向导（设置 › 再看一遍）不被系统语言改掉。"""
    ctx, p, saved, errs = fresh(browser, server, "zh-CN")
    try:
        p.evaluate("() => { SET.general.language = 'ko'; openWizard(true); }")
        assert p.evaluate("() => wzG.language") == "ko"
    finally:
        ctx.close()


# ---------------------------------------------------------------- #4 针织成就空状态跟语言
def sw_open(P):
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.querySelector('#sw.on')")
    P.p.wait_for_function("() => { const b = document.querySelector('#sw .sw-banner, #sw [class*=banner]'); return b && !b.hidden && b.textContent.trim().length > 0; }")


def banner(P):
    return P.js("() => { const b = document.querySelector('#sw .sw-banner, #sw [class*=banner]'); return b && !b.hidden ? b.innerText : ''; }")


def sw_close(P):
    P.js("() => SW.close({instant: true})")
    P.p.wait_for_function("() => !SW.isOpen()")


def test_b4_empty_banner_follows_language_reopen(page):
    P = page(lang="zh", motion="off")
    sw_open(P)
    assert CJK.search(banner(P))
    sw_close(P)
    P.js("() => setLang('en')")
    sw_open(P)                                       # 名人堂数据已缓存：原来只重画页头，横幅还是中文
    b = banner(P)
    assert b and not CJK.search(b), b
    assert "No achievements unlocked yet" in b


def test_b4_empty_banner_follows_language_while_open(page):
    P = page(lang="en", motion="off")
    sw_open(P)
    assert not CJK.search(banner(P))
    P.js("() => setLang('zh')")
    assert "暂无已解锁的成就" in banner(P)
    P.js("() => setLang('en')")
    b = banner(P)
    assert not CJK.search(b), b
    # 整个针织成就页（英文）不出现汉字（不含用户数据：这里是全空的名人堂）
    txt = P.js("() => document.querySelector('#sw').innerText")
    assert not CJK.search(txt), CJK.findall(txt)[:20]


# ---------------------------------------------------------------- #5 顶栏当前页
def hdr(P):
    return P.js("""() => ({cur: [...document.querySelectorAll('#hdr-tabs .hdr-tab')].filter(b => b.getAttribute('aria-current') === 'page').map(b => b.dataset.to),
        ink: +getComputedStyle(document.querySelector('#hdr-tabs .hdr-ink')).opacity,
        sw: document.querySelector('#hdr-sw').getAttribute('aria-current')})""")


@pytest.mark.parametrize("start", ["music", "party"])
def test_b5_header_underline_follows_stitchwork(page, start):
    P = page(lang="zh", motion="off", page=start)
    assert hdr(P) == {"cur": [start], "ink": 1, "sw": None}
    P.js("() => SW.open()")
    assert hdr(P) == {"cur": [], "ink": 0, "sw": "page"}       # 同一帧就换（不等数据）
    P.p.wait_for_function("() => SW.isOpen()")
    sw_close(P)
    assert hdr(P) == {"cur": [start], "ink": 1, "sw": None}


def test_b5_switch_page_from_stitchwork_restores_tabs(page):
    P = page(lang="zh", motion="off")
    sw_open(P)
    P.js("() => NAV.go('party', 'click')")
    P.p.wait_for_function("() => !SW.isOpen() && NAV.page === 'party'")
    assert hdr(P) == {"cur": ["party"], "ink": 1, "sw": None}


def tabs_box(P):
    """顶栏每个页签：盒子、文字宽度、文字占几行；整组宽度。"""
    return P.js("""() => {
        const T = document.querySelector('#hdr-tabs');
        const tabs = [...T.querySelectorAll('.hdr-tab')].map(b => {
            const r = document.createRange(); r.selectNodeContents(b);
            const tops = new Set([...r.getClientRects()].map(x => Math.round(x.top)));
            const bb = b.getBoundingClientRect();
            return {to: b.dataset.to, top: Math.round(bb.top), w: bb.width, tw: r.getBoundingClientRect().width, lines: tops.size,
                    ws: getComputedStyle(b).whiteSpace};
        });
        const hd = document.querySelector('header, #hdr, .hdr') || T.parentElement;
        return {tabs, w: T.getBoundingClientRect().width, bottom: T.getBoundingClientRect().bottom,
                hdrBottom: hd.getBoundingClientRect().bottom};
    }""")


# 品鉴师复验：.hdr-tabs.sw 撞上全局开关的 .sw（width:42px），打开针织成就后页签被压成 42px、竖叠两行
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("w", [900, 960, 1440])
def test_b5_tabs_keep_layout_while_stitchwork_open(page, lang, w):
    P = page(lang=lang, motion="off", w=w)
    shut = tabs_box(P)
    sw_open(P)
    opn = tabs_box(P)
    assert abs(opn["w"] - shut["w"]) < 1, (shut["w"], opn["w"])                       # 整组宽度不变
    assert len({t["top"] for t in opn["tabs"]}) == 1, opn["tabs"]                     # 同一行
    for t in opn["tabs"]:
        assert t["lines"] == 1, t                                                     # 文字不折行
        assert t["w"] + 0.5 >= t["tw"], t                                             # 盒子装得下文字
    assert opn["bottom"] <= opn["hdrBottom"] + 0.5, opn                               # 不掉出顶栏
    assert [t["top"] for t in opn["tabs"]] == [t["top"] for t in shut["tabs"]]


# ---------------------------------------------------------------- #7 名牌档位名
@pytest.mark.parametrize("tier,rarity", [("T3", "silver"), ("T2", "gold"), ("T1", "prism"), ("T0", "prism"), ("T3", "gold")])
def test_b7_plate_tier_matches_list(page, tier, rarity):
    P = page(lang="zh", motion="off")
    c = {"id": "starter_x", "tier": tier, "rarity": rarity, "free": True, "owned": True, "req": []}
    got = P.js("c => FAME._x.plateInfo(c)[0]", c)
    want = P.js("k => FAME._x.tierName(k)", tier)
    assert got == want, (got, want)
    assert got == P.js("c => FAME._x.tierName(FAME._x.tier4(c))", c)
    for k in ("rar_silver", "rar_gold", "rar_prism"):
        assert got != P.js("k => t(k)", k)


# ---------------------------------------------------------------- #8 战报开关提示
@pytest.mark.parametrize("motion", ["full", "off"])
def test_b8_report_toggle_hint_icon_and_copy(page, motion):
    P = page(lang="en", motion=motion)
    P.js("() => { SET.general.discord_hooks = []; SET.general.discord_channel = null; dcSingle(); }")
    P.p.wait_for_function("() => document.querySelector('#toast').textContent.length > 0")
    s = P.js("""() => { const t = document.querySelector('#toast'), ic = t.querySelector('svg.ic path');
        return {cls: t.className, txt: t.textContent, d: ic ? ic.getAttribute('d') : null}; }""")
    assert "toast-hint" in s["cls"] and "err" not in s["cls"], s
    # 不被全局 .hint 样式污染：字色、行高和成功提示一样
    st = P.js("""() => { const t = document.querySelector('#toast'), x = t.querySelector('span:not(.sh)') || t; return {c: getComputedStyle(x).color, h: t.offsetHeight}; }""")
    P.js("() => toast('Discord reports on')")
    P.p.wait_for_timeout(500)
    ok = P.js("""() => { const t = document.querySelector('#toast'), x = t.querySelector('span:not(.sh)') || t; return {c: getComputedStyle(x).color, h: t.offsetHeight}; }""")
    assert st == ok, (st, ok)
    assert "webhook" not in s["txt"].lower(), s
    if s["d"] is not None:
        assert not s["d"].startswith("M3 8.5"), "提示用了成功的 ✓"


# 品鉴师复验：960 宽时这条提示停在设置弹窗底部，盖住它叫你去点的「添加频道」；二次复验：先盖 200ms 再跳、官方机器人方案压着说明文字。
# PM：一次就落在最终位置，不压按钮和说明文字。逐帧记录：提示看得见的每一帧都不压弹窗里看得见的控件和文字，出来以后不挪、内容不滚
FRAMES = """() => new Promise(res => { const out = [], t0 = performance.now(), tst = document.querySelector('#toast');
  const SEL = 'button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])';
  const clip = (e, H) => { let a = 0, b = H; for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) { const o = getComputedStyle(p).overflowY;
      if (o === 'auto' || o === 'scroll' || o === 'hidden') { const c = p.getBoundingClientRect(); a = Math.max(a, c.top); b = Math.min(b, c.bottom); } } return [a, b]; };
  const step = () => { const m = document.querySelector('#settings.on'), op = +getComputedStyle(tst).opacity;
    if (m && op > .05 && tst.textContent) { const T = tst.getBoundingClientRect(), H = innerHeight, hit = [];
      const chk = (r, e, what) => { if (!(r.width > 0 && r.height > 0)) return; const [a, b] = clip(e, H); const top = Math.max(r.top, a), bot = Math.min(r.bottom, b);
        if (bot > top && r.left < T.right && r.right > T.left && top < T.bottom && bot > T.top) hit.push(what); };
      m.querySelectorAll(SEL).forEach(e => chk(e.getBoundingClientRect(), e, 'ctl:' + e.textContent.trim().slice(0, 16)));
      const tw = document.createTreeWalker(m, NodeFilter.SHOW_TEXT), rg = document.createRange(); let n;
      while ((n = tw.nextNode())) { if (!n.data.trim() || !n.parentElement.getClientRects().length) continue; rg.selectNodeContents(n); for (const r of rg.getClientRects()) chk(r, n.parentElement, 'txt:' + n.data.trim().slice(0, 16)); }
      const sc = [...m.querySelectorAll('*')].filter(e => e.scrollTop > 0).map(e => e.scrollTop).join(',');
      out.push({ms: Math.round(performance.now() - t0), hit, bottom: tst.style.bottom, sc}); }
    if (performance.now() - t0 < 4500) requestAnimationFrame(step); else res(out); };
  requestAnimationFrame(step); })"""


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("w,h", [(960, 680), (1440, 900)])
@pytest.mark.parametrize("mode", ["webhook", "official"])
@pytest.mark.parametrize("motion", ["full", "off"])
def test_b8_hint_lands_once_clear_of_controls_and_text(page, lang, w, h, mode, motion):
    P = page(lang=lang, motion=motion, w=w, h=h)
    P.S["general"].update(discord_hooks=[], discord_mode=mode)
    P.S["official_relay"] = "wss://relay.example" if mode == "official" else ""
    P.js("() => { SET.general.discord_hooks = []; SET.general.discord_channel = null; window.__fr = null; }")
    P.js("() => { dcSingle(); }")
    fr = P.js(FRAMES)
    assert fr, "提示没出来"
    bad = [f for f in fr if f["hit"]]
    assert not bad, bad[:3]
    assert len({f["bottom"] for f in fr}) == 1, sorted({f["bottom"] for f in fr})     # 出来以后不挪
    assert len({f["sc"] for f in fr}) == 1, sorted({f["sc"] for f in fr})             # 提示在的时候内容不滚
    if mode == "webhook":                                       # 它叫你去点的「添加频道」整个露在弹窗的滚动区里
        full = P.js("""() => { const a = document.querySelector('#settings [data-dc-add]'); if (!a) return false; let p = a.parentElement;
            while (p && !['auto', 'scroll'].includes(getComputedStyle(p).overflowY)) p = p.parentElement;
            const r = a.getBoundingClientRect(), c = p ? p.getBoundingClientRect() : {top: 0, bottom: innerHeight}; return r.top >= c.top - 1 && r.bottom <= c.bottom + 1; }""")
        assert full


# reviewer 复审：弹窗里有无限循环的动画（「等待中」转圈）时，不能一直等它结束
@pytest.mark.parametrize("lang", ["es", "ja"])
def test_b8_hint_dodges_even_with_endless_animation_in_modal(page, lang):
    P = page(lang=lang, motion="full", w=960, h=680)
    P.js("""() => { const o = openSettings; window.openSettings = async (...a) => { await o(...a);
        const s = document.createElement('i'); s.className = 'zz-spin'; document.querySelector('#settings > *').append(s);
        s.animate([{opacity: 1}, {opacity: .5}], {duration: 600, iterations: Infinity}); };
        SET.general.discord_hooks = []; SET.general.discord_channel = null; }""")
    P.js("() => { dcSingle(); }")
    fr = P.js(FRAMES)
    assert fr and not [f for f in fr if f["hit"]], [f for f in fr if f["hit"]][:3]


# reviewer：提示出来以后改窗口尺寸，位置不再可靠，直接收起（看不见），不留在原处压内容
@pytest.mark.parametrize("motion", ["full", "off"])
def test_b8_hint_hides_on_resize(page, motion):
    P = page(lang="es", motion=motion, w=1440, h=900)
    P.js("() => { SET.general.discord_hooks = []; SET.general.discord_channel = null; dcSingle(); }")
    P.p.wait_for_function("() => document.querySelector('#toast').classList.contains('toast-hint')")
    P.p.wait_for_timeout(500)
    P.p.set_viewport_size({"width": 960, "height": 680})
    P.p.wait_for_timeout(200)
    assert P.js("() => +getComputedStyle(document.querySelector('#toast')).opacity") == 0
    assert P.js("""() => new Promise(r => { toast('ok'); let mx = 0; const t0 = performance.now();      // 下一条提示不受影响
        const f = () => { mx = Math.max(mx, +getComputedStyle(document.querySelector('#toast')).opacity); performance.now() - t0 < 1500 ? requestAnimationFrame(f) : r(mx); }; f(); })""") > 0.9


def test_b8_need_hook_copy_has_no_webhook_in_any_language(page):
    P = page(lang="zh", motion="off")
    for lang in ("zh", "en", "es", "ja", "ko"):
        s = P.js("l => { LANG = l; return t('dc_need_hook'); }", lang)
        assert not re.search(r"webhook|ウェブフック|웹후크", s, re.I), (lang, s)


# 三处 DOM 一起比：装备一个称号时，中央名牌（TFRAME）、「我的称号」分组标题、当前称号卡的档位名相同
def test_b7_equip_plate_list_and_current_card_agree(browser, server):
    import test_fame_ui as FU
    box = {}

    def equip(a):                                      # 后端换装：fame_view 跟着变
        box["P"].stub["party_view"] = FU.party([{"id": a["id"], "state": "active"}] + FU.MF[1:])
        return {"ok": True, "data": {"view": FU.fame_view(equipped=a["id"])["data"]}}
    P = box["P"] = FU.open_page((browser, server), FU.stubs(fame_equip=equip), lang="zh", motion="off", manual=False)
    P.js("() => { window.__plates = []; const s = TFRAME.show; TFRAME.show = (id, o) => { __plates.push([id, o.info[0]]); return s(id, o); }; FAME.openDrawer('owned'); }")
    P.p.wait_for_selector(".fm-dw .fm-mli .fm-eqb.fill")
    ids = P.js("() => [...document.querySelectorAll('.fm-dw .fm-mli')].filter(li => li.querySelector('.fm-eqb.fill')).map(li => li.dataset.id)")
    assert ids
    for tid in ids[:1]:                              # 连着换装会合并成一次演出（burst），只验第一次
        P.js("id => document.querySelector(`.fm-dw .fm-mli[data-id='${id}'] .fm-eqb`).click()", tid)
        P.p.wait_for_function("id => __plates.some(x => x[0] === id) && document.querySelector('.fm-dw .fm-mli.eq')?.dataset.id === id", arg=tid, timeout=8000)
        got = P.js("""id => ({plate: __plates.filter(x => x[0] === id).pop()[1],
            list: document.querySelector(`.fm-dw .fm-mli[data-id='${id}']`).closest('.fm-sg').querySelector('.fm-sgh span').textContent,
            card: document.querySelector('.fm-dw .fm-cur .fm-ctier span').textContent})""", tid)
        assert got["plate"] == got["list"] == got["card"], (tid, got)
    P.close()
