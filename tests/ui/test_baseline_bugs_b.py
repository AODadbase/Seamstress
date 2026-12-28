"""UI 基线（main 0a33dfc，ui-critic/reviews/2026-12-27-baseline-0a33dfc-BUGS.md）硬 bug 第二批（布局和交互）的回归测试。

每条都在修复前的 main 上会红：
  #1  名人堂称号列表：「新」织唛不压称号名
  #9  选歌抽屉打开时 Tab 不落到被抽屉盖住的播放控件（含不支持 inert 的退路）
  #10 选歌列表里看不见的「使用」/「⋯」/「＋」不接指针
  #11 一次性滑动提示不压可点控件、标题和文字
  #12 当前称号卡、组排成员卡的窄列没有单字孤行（含不支持 text-wrap:pretty 的退路）
  #13 头像光环不压 SEAMSTRESS 首字母
  #14 针织成就工具栏在 960 / 1100 / 1440 × 五种语言下：下拉文字完整、不横向溢出
"""
import pytest

pw_api = pytest.importorskip("playwright.sync_api")

import sw_env as E  # noqa: E402
import test_fame_ui as FU  # noqa: E402
import test_refresh_music as M  # noqa: E402

LANGS = ["zh", "en", "es", "ja", "ko"]
SIZES = [(1440, 900), (960, 680)]
HINT_SIZES = SIZES + [(1100, 760), (1280, 800)]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def hit(a, b, pad=0):
    return a["l"] < b["r"] + pad and a["r"] > b["l"] - pad and a["t"] < b["b"] + pad and a["b"] > b["t"] - pad


RECT = "r => ({l: r.left, r: r.right, t: r.top, b: r.bottom})"
# 文字的行：按字符量出每一行（rects 的 top 分组），返回每行的非空白字符
LINES = """e => { const out = []; const rg = document.createRange();
  const tw = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n;
  while ((n = tw.nextNode())) for (let i = 0; i < n.length; i++) { rg.setStart(n, i); rg.setEnd(n, i + 1); const r = rg.getClientRects()[0]; if (!r || !r.width) continue;
    const y = Math.round(r.top + r.height / 2), last = out[out.length - 1];
    if (last && Math.abs(last[0] - y) < 4) last[1] += n.data[i]; else out.push([y, n.data[i]]); }
  return out.map(x => x[1].trim()); }"""


def orphan(lines):
    return len(lines) > 1 and len(lines[-1]) == 1


# ---------------------------------------------------------------- #1 「新」织唛
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w", [1440, 960])
def test_b1_new_badge_does_not_cover_title_name(env, w, lang):
    P = FU.open_page(env, w=w, lang=lang)
    FU.settle(P)
    P.js(FU.NEW3)
    P.js("() => FAME.openDrawer('owned')")
    P.adv(600)
    rows = P.js("""() => [...document.querySelectorAll('.fm-dw .fm-mli[data-new]')].map(li => { const k = li.querySelector('.fm-new'), n = li.querySelector('.fm-mnm');
        const rg = document.createRange(); rg.selectNodeContents(n); const R = r => ({l: r.left, r: r.right, t: r.top, b: r.bottom});
        return {k: R(k.getBoundingClientRect()), n: R(rg.getBoundingClientRect()), name: n.textContent, full: n.scrollWidth <= n.clientWidth + 1}; })""")
    assert rows, "夹具里应有带「新」的已拥有称号"
    for r in rows:
        assert not hit(r["k"], r["n"]), r
    # 名字很长时：先截名字（省略号），织唛整个留在行内、不缩
    P.js("""() => { const n = document.querySelector('.fm-dw .fm-mli[data-new] .fm-mnm'); n.textContent = n.textContent.repeat(8); }""")
    r = P.js("""() => { const li = document.querySelector('.fm-dw .fm-mli[data-new]'), k = li.querySelector('.fm-new'), n = li.querySelector('.fm-mnm'), b = li.querySelector('.fm-eqb');
        const R = r => ({l: r.left, r: r.right, t: r.top, b: r.bottom});
        return {k: R(k.getBoundingClientRect()), n: R(n.getBoundingClientRect()), b: R(b.getBoundingClientRect()), kw: k.scrollWidth <= k.clientWidth + 1}; }""")
    assert not hit(r["k"], r["n"]) and not hit(r["k"], r["b"]) and r["kw"], r
    P.close()


# ---------------------------------------------------------------- #9 选歌抽屉的焦点
TAB_SNAP = """() => { const a = document.activeElement; if (!a || a === document.body) return null;
  const r = a.getBoundingClientRect(); const cx = Math.min(Math.max(r.left + r.width / 2, 0), innerWidth - 1), cy = Math.min(Math.max(r.top + r.height / 2, 0), innerHeight - 1);
  const top = document.elementFromPoint(cx, cy); const inView = r.width > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
  return {sel: a.tagName + '.' + a.className, covered: inView && top && !(a === top || a.contains(top) || top.contains(a)) ? String(top.className || top.tagName) : ''}; }"""


@pytest.mark.parametrize("fallback", [False, True])
@pytest.mark.parametrize("w,h", SIZES)
def test_b9_picker_tab_never_lands_under_drawer(env, w, h, fallback):
    P = M.open_page(env, w=w, h=h, state=M.playing_state("lobby"), lang="zh", motion="off")
    if fallback:                                       # 旧 WebView 没有 inert：特性检测走 aria-hidden + tabindex=-1
        P.js("() => { delete HTMLElement.prototype.inert; }")
        assert P.js("() => !('inert' in HTMLElement.prototype)")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_timeout(400)
    if fallback:
        # Chromium 原生仍认 inert 属性：拿掉属性，确认靠的是退路（tabindex=-1 + aria-hidden），不是原生 inert
        st = P.js("""() => { const m = document.querySelector('#mstrip'); const n = m.querySelectorAll('button').length;
            m.removeAttribute('inert'); document.querySelector('#groups').removeAttribute('inert');
            return {n, neg: [...m.querySelectorAll('button')].filter(b => b.getAttribute('tabindex') === '-1').length, aria: m.getAttribute('aria-hidden')}; }""")
        assert st["n"] and st["neg"] == st["n"] and st["aria"] == "true", st
    P.js("() => document.querySelector('#q').focus()")
    bad = []
    for _ in range(40):
        P.p.keyboard.press("Tab")
        s = P.js(TAB_SNAP)
        if s and s["covered"]:
            bad.append(s)
    assert not bad, bad[:6]
    if fallback:
        assert P.js("() => document.querySelector('#mstrip').getAttribute('aria-hidden')") == "true"
    # 关掉抽屉：播放器恢复可聚焦（退路把 tabindex 原样还回去）
    P.js("() => closeDrawer()")
    P.p.wait_for_timeout(300)
    s = P.js("""() => { const m = document.querySelector('#mstrip'); return {inert: m.inert === true || m.hasAttribute('inert'), aria: m.getAttribute('aria-hidden'),
        neg: [...m.querySelectorAll('button')].filter(b => b.getAttribute('tabindex') === '-1').length}; }""")
    assert s == {"inert": False, "aria": None, "neg": 0}, s
    P.close()


# ---------------------------------------------------------------- #10 看不见的行内按钮
def test_b10_invisible_row_buttons_take_no_pointer(env):
    P = M.open_page(env, w=1440, h=900, lang="zh", motion="off")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_timeout(400)
    P.p.mouse.move(2, 2)                               # 指针不在任何行上
    P.js("() => document.activeElement.blur()")
    got = P.js("""() => { const out = []; for (const b of document.querySelectorAll('.pk-row:not(.hl) :is(.use, .pk-more, .pk-plb-add)')) {
          if (!b.getClientRects().length || b.closest('.pk-row').matches(':focus-within')) continue;
          const r = b.getBoundingClientRect(), op = +getComputedStyle(b).opacity; if (op > 0) continue;
          const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          out.push({cls: b.className, hit: top === b || b.contains(top)}); }
        return out; }""")
    assert got, "列表里应有看不见的行内按钮"
    assert not [g for g in got if g["hit"]], got
    # 指针移到行上：按钮出现，点得到
    box = P.js("""() => { const b = document.querySelector('.pk-row:not(.inuse) .use'); const r = b.closest('.pk-row').getBoundingClientRect(); return [r.left + 20, r.top + r.height / 2]; }""")
    P.p.mouse.move(*box)
    P.p.wait_for_timeout(250)
    ok = P.js("""() => { const b = [...document.querySelectorAll('.pk-row:not(.inuse) .use')].find(x => x.closest('.pk-row').matches(':hover')); if (!b) return null;
        const r = b.getBoundingClientRect(); const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return top === b || b.contains(top); }""")
    assert ok is True
    P.close()


# ---------------------------------------------------------------- #11 一次性滑动提示
HINT_CHECK = """() => { const el = document.querySelector('.nav-hint'); if (!el || getComputedStyle(el).visibility === 'hidden') return null;
  const h0 = el.querySelector('.in').getBoundingClientRect(), H = {left: h0.left, right: h0.right, top: h0.top, bottom: h0.bottom + 5}, bad = [];   // +5：下缘蕾丝
  const sb = document.querySelector('#screens').getBoundingClientRect();
  // 两个框之间的距离（相交为负）
  const gap = (r, clip) => { let t = r.top, b = r.bottom; if (clip) { t = Math.max(t, clip.top); b = Math.min(b, clip.bottom); if (b <= t) return Infinity; }
    if (!r.width || !r.height) return Infinity;
    const dx = Math.max(r.left - H.right, H.left - r.right), dy = Math.max(t - H.bottom, H.top - b);
    return dx > 0 || dy > 0 ? Math.max(dx, dy) : Math.max(dx, dy); };
  const BIG = '.card,.pt-card,.pt-mem,.pt-mkt,.pt-setup,.pt-banner,.fm-card,.hd-card,a[href],button,input,select,[tabindex]:not([tabindex="-1"]),[role=button]';
  for (const root of [document.querySelector('#scr-' + NAV.page), document.querySelector('#footer')]) {
    const clip = root.id === 'footer' ? null : sb;
    root.querySelectorAll(BIG).forEach(e => { if (e.closest('.nav-hint') || !e.getClientRects().length) return; const g = gap(e.getBoundingClientRect(), clip);
      if (g < 7.5) bad.push((e.className || e.tagName).toString().slice(0, 24) + ':' + g.toFixed(1)); });
    root.querySelectorAll('h1,h2,h3,h4,h5').forEach(e => { if (e.closest('.nav-hint') || !e.getClientRects().length) return; const rg = document.createRange(); rg.selectNodeContents(e);
      const l = rg.getBoundingClientRect(), hb = e.getBoundingClientRect(); if (!l.width) return;     // 标题标签 + 右边虚线最实的头 60px（PM 裁定）
      const g = gap({left: l.left, right: Math.min(hb.right, l.right + 60), top: Math.min(l.top, hb.top), bottom: Math.max(l.bottom, hb.bottom), width: 1, height: 1}, clip);
      if (g < 7.5) bad.push('head:' + e.textContent.trim().slice(0, 12) + ':' + g.toFixed(1)); });
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); const rg = document.createRange(); let n;
    while ((n = tw.nextNode())) { if (!n.data.trim() || n.parentElement.closest('.nav-hint')) continue; rg.selectNodeContents(n);
      for (const r of rg.getClientRects()) { const g = gap(r, clip); if (g < 5.5) { bad.push('text:' + n.data.trim().slice(0, 12) + ':' + g.toFixed(1)); break; } } }
  }
  return bad; }"""


def hint_open(env, page, w, h, lang):
    if page == "music":
        P = M.open_page(env, w=w, h=h, lang=lang, motion="off")
    else:
        P = FU.open_page(env, w=w, lang=lang, motion="off", manual=False)
        P.p.set_viewport_size({"width": w, "height": h})
    P.js("() => { SET.general.nav_hint_v = 0; NAV.lastHintPlace = undefined; NAV.hintMaybe(); }")
    P.p.wait_for_function("() => NAV.lastHintPlace !== undefined", timeout=10000)
    P.p.wait_for_timeout(150)
    return P


# 品鉴师复验：卡片整张可点，也算不能压的；五种语言都要验；找不到空地就不显示（也不记「看过」）
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("w,h", HINT_SIZES)
@pytest.mark.parametrize("page", ["music", "party"])
def test_b11_nav_hint_covers_no_control_or_text(env, w, h, lang, page):
    P = hint_open(env, page, w, h, lang)
    got = P.js(HINT_CHECK)
    if page == "music":                                # 配乐屏每种尺寸、每种语言都放得下（防止「哪儿都不出」也算通过）
        assert got is not None, "配乐屏应当能放下提示"
    if got is None:                                    # 放不下：不出，也不算看过（下次再试）
        assert P.js("() => SET.general.nav_hint_v") == 0
        assert not P.js("() => !!document.querySelector('.nav-hint')")
    else:
        assert got == [], got
        assert P.js("() => SET.general.nav_hint_v") == 1
    # 改窗口尺寸后重新找位置，仍然不压（放不下就藏起来）
    for ww in (w + 120, w):
        P.p.set_viewport_size({"width": ww, "height": h})
        P.p.wait_for_timeout(600)                      # 停下 --d-base 后才重找
        got = P.js(HINT_CHECK)
        assert got is None or got == [], (ww, got)
    P.close()


# 哪儿都放不下（很小的窗口）：不出、不记看过；之后改大窗口时正好开着弹窗，也要等弹窗关掉再出（reviewer 复审）
@pytest.mark.parametrize("page", ["music", "party"])
def test_b11_no_room_waits_then_shows_after_modal_closes(env, page):
    P = hint_open(env, page, 640, 420, "es")
    assert P.js("() => NAV.lastHintPlace") is None
    assert not P.js("() => !!document.querySelector('.nav-hint')")
    assert P.js("() => SET.general.nav_hint_v") == 0
    P.js("() => document.querySelector('#settings').classList.add('on')")
    P.p.set_viewport_size({"width": 1440, "height": 900})
    P.p.wait_for_timeout(700)
    assert not P.js("() => !!document.querySelector('.nav-hint')")       # 弹窗开着：先不出
    P.js("() => document.querySelector('#settings').classList.remove('on')")
    P.p.wait_for_selector(".nav-hint", timeout=10000)
    P.p.wait_for_timeout(200)
    assert P.js(HINT_CHECK) == []
    assert P.js("() => SET.general.nav_hint_v") == 1
    P.close()


# 宽窗口里一定能出（防止「全都不出」也算通过）
@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("page", ["music", "party"])
def test_b11_nav_hint_still_shows_on_wide_window(env, lang, page):
    P = hint_open(env, page, 1440, 900, lang)
    assert P.js(HINT_CHECK) == []
    P.close()


# ---------------------------------------------------------------- #12 单字孤行
SWEEP = """([sel, box, lines, W0, W1]) => { const L = eval(lines); const out = []; const e = document.querySelector(sel), b = e.closest(box);
  const w0 = b.style.width, mw = b.style.maxWidth, fl = b.style.flex;
  for (let w = W0; w <= W1; w += 2) { b.style.flex = 'none'; b.style.maxWidth = 'none'; b.style.width = w + 'px'; const ls = L(e);
    if (ls.length > 1 && ls[ls.length - 1].length === 1) out.push([w, ls]); }
  b.style.width = w0; b.style.maxWidth = mw; b.style.flex = fl; return out; }"""


@pytest.mark.parametrize("no_pretty", [False, True])
@pytest.mark.parametrize("lang", ["zh", "ja"])
def test_b12_party_member_sub_has_no_orphan(env, lang, no_pretty):
    P = FU.open_page(env, w=1440, lang=lang, motion="off", manual=False)
    if no_pretty:                                      # 模拟不支持 text-wrap:pretty 的引擎（旧 WKWebView）：只剩不换行词组在起作用
        P.js("() => { const s = document.createElement('style'); s.textContent = '.no-orphan{text-wrap:wrap!important}'; document.head.append(s); }")
    subs = P.js("() => [...document.querySelectorAll('#pt .pt-msub')].map((e, i) => i)")
    assert subs
    for i in subs:
        sel = f"#pt .pt-mem[data-key]:nth-of-type({i + 1}) .pt-msub"
        if not P.js("s => !!document.querySelector(s)", sel):
            continue
        bad = P.js(SWEEP, [sel, ".pt-mem", "(" + LINES + ")", 120, 260])
        assert not bad, (i, bad[:4])
    P.close()


@pytest.mark.parametrize("no_pretty", [False, True])
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_b12_current_title_source_has_no_orphan(env, lang, no_pretty):
    P = FU.open_page(env, w=1440, lang=lang, motion="off", manual=False)
    if no_pretty:
        P.js("() => { const s = document.createElement('style'); s.textContent = '.no-orphan{text-wrap:wrap!important}'; document.head.append(s); }")
    P.js("() => FAME.openDrawer('owned')")
    P.p.wait_for_selector(".fm-dw .fm-cur .fm-srcb .tx")
    bad = P.js(SWEEP, [".fm-dw .fm-cur .fm-srcb .tx", ".fm-cur", "(" + LINES + ")", 200, 420])
    assert not bad, bad[:4]
    P.close()


# 品鉴师复验：当前称号卡的文字列按名字宽度收缩到约 106px，来源行「起步称号 · 无 / 需条件」断在词中间、右边空着 200 多像素
@pytest.mark.parametrize("lang", LANGS)
def test_b12_current_title_text_column_fills_card(env, lang):
    P = FU.open_page(env, w=1440, lang=lang, motion="off", manual=False)
    P.js("() => FAME.openDrawer('owned')")
    P.p.wait_for_selector(".fm-dw .fm-cur .fm-curt")
    r = P.js("""() => { const t = document.querySelector('.fm-dw .fm-cur .fm-curt'), m = t.parentElement, c = t.closest('.fm-cur');
        const sib = [...m.children].filter(x => x !== t && x.getClientRects().length && x.getBoundingClientRect().left >= t.getBoundingClientRect().right - 1);
        const right = sib.length ? Math.min(...sib.map(x => x.getBoundingClientRect().left)) : m.getBoundingClientRect().right;
        return {tw: t.getBoundingClientRect().width, gap: right - t.getBoundingClientRect().right, card: c.getBoundingClientRect().width}; }""")
    assert r["gap"] <= 16, r                        # 文字列伸到右边（只留 gap），不再按名字宽缩着
    P.close()


# ---------------------------------------------------------------- #13 头像光环与品牌字
@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("w,h", SIZES)
def test_b13_avatar_ring_clear_of_wordmark(env, w, h, lang):
    b, port = env
    P = E.Page(b, port, None, w=w, h=h, lang=lang, motion="off")
    r = P.js("""() => { const h1 = document.querySelector('.brand h1'); if (!h1.getClientRects().length) return null;
        const rg = document.createRange(); rg.selectNodeContents(h1); const t = rg.getBoundingClientRect();
        const ring = Math.max(...[...document.querySelectorAll('.brand .lgn')].map(e => e.getBoundingClientRect().right));   // PR-1 起是 logo N 的剪刀格（原头像 + 光环）
        return {ring, text: t.left}; }""")
    if r is not None:                                  # 很窄时品牌字收起（fitHeader），无从相交
        assert r["ring"] <= r["text"] - 4, r
    assert P.js("() => document.querySelector('header').scrollWidth <= document.querySelector('header').clientWidth")
    P.close()


# ---------------------------------------------------------------- #14 针织成就工具栏
@pytest.fixture(scope="module")
def hof():
    return E.big_hof(games=30, n_champs=40)


SELECTS = """() => { const bad = []; const c = document.createElement('canvas').getContext('2d');
  document.querySelectorAll('#sw .sw-bar select').forEach(s => { if (!s.getClientRects().length) return; const cs = getComputedStyle(s); c.font = cs.fontSize + ' ' + cs.fontFamily;
    const o = s.options[s.selectedIndex], need = c.measureText(o.text).width + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight) + 18;
    if (need > s.clientWidth + 1) bad.push([o.text, Math.round(need), s.clientWidth]); });
  const bar = document.querySelector('#sw .sw-bar'), q = document.querySelector('#sw .sw-q input');
  return {bad, over: bar.scrollWidth > bar.clientWidth + 1, q: q.clientWidth}; }"""


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("w,h", [(960, 680), (1100, 760), (1440, 900)])
def test_b14_stitchwork_toolbar_text_complete(env, hof, w, h, lang):
    b, port = env
    P = E.Page(b, port, hof, w=w, h=h, lang=lang, motion="off")
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.querySelectorAll('#sw .sw-card').length > 0")
    for so in ["near", "recent", "tier", "name"]:      # 每个排序选项被选中时都完整
        P.js("v => { const s = document.querySelector('#sw .sw-so'); if ([...s.options].some(o => o.value === v)) { s.value = v; s.dispatchEvent(new Event('change')); } }", so)
        P.p.wait_for_timeout(60)
        r = P.js(SELECTS)
        assert not r["bad"] and not r["over"], (so, r)
        assert r["q"] >= 160, r
    P.close()


# 品鉴师复验：1100 英文搜索框仍是短版「Search (/)」。工具栏能折行时（≤1100），搜索框至少放得下完整占位文字
@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("w,h", [(1000, 720), (1100, 760), (1101, 760), (1180, 760), (1240, 800), (1280, 800), (1440, 900)])   # 二次复验：1101–1260 西语
def test_b14_search_shows_full_placeholder_when_bar_wraps(env, hof, w, h, lang):
    b, port = env
    P = E.Page(b, port, hof, w=w, h=h, lang=lang, motion="off")
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.querySelectorAll('#sw .sw-card').length > 0")
    P.p.wait_for_timeout(100)
    r = P.js("""() => { const q = document.querySelector('#sw .sw-q input'), bar = document.querySelector('#sw .sw-bar');
        return {ph: q.placeholder, full: q.getAttribute('aria-label'), over: bar.scrollWidth > bar.clientWidth + 1}; }""")
    assert r["ph"] == r["full"] and not r["over"], r
    P.close()


# reviewer 复审：开着针织成就换语言，搜索框已经变宽，占位文字却还按旧宽度判断成短版
def test_b14_search_placeholder_after_language_switch(env, hof):
    b, port = env
    P = E.Page(b, port, hof, w=1000, h=720, lang="zh", motion="off")
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.querySelectorAll('#sw .sw-card').length > 0")
    P.js("() => setLang('es')")
    P.p.wait_for_timeout(300)
    r = P.js("() => { const q = document.querySelector('#sw .sw-q input'); return [q.placeholder, q.getAttribute('aria-label')]; }")
    assert r[0] == r[1], r
    P.close()


def test_b12_punctuation_tail_kept_together(env):
    P = FU.open_page(env, w=1440, lang="zh", motion="off", manual=False)
    got = P.js("""() => ['由「千人斩」解锁。', '好友', 'Lv.88 · 好友', 'abc def', 'Unlocked by Supercalifragilisticexpialidocious', 'Unlocked by “Thousand Slain”.', 'Lv.88 · フレンド', 'Lv.88 · アイウエオカキクケコ'].map(x => { const d = document.createElement('div'); d.textContent = x; noOrphan(d); noOrphan(d);
        const nb = d.querySelector('.no-orphan-tail'); return [d.textContent, nb ? nb.textContent : null]; })""")
    assert got == [["由「千人斩」解锁。", "解锁。"], ["好友", None], ["Lv.88 · 好友", "好友"], ["abc def", None],
                   ["Unlocked by Supercalifragilisticexpialidocious", None], ["Unlocked by “Thousand Slain”.", None],
                   ["Lv.88 · フレンド", "フレンド"], ["Lv.88 · アイウエオカキクケコ", "ケコ"]], got   # 西文长词、标点结尾不粘；片假名词整个粘（太长只粘末两个）
    P.close()


def test_b9_fallback_nested_layers_and_late_buttons(env):
    """不支持 inert 的退路：两层先后挡住同一块（抽屉 + 塔罗都盖住 #groups）、层开着时新渲染的按钮，都保持不可 Tab，最后一层撤掉才放开。"""
    P = M.open_page(env, w=1440, h=900, state=M.playing_state("lobby"), lang="zh", motion="off")
    P.js("() => { delete HTMLElement.prototype.inert; }")
    r = P.js("""() => { const g = document.querySelector('#groups'), b0 = g.querySelector('button');
        LAYER.hide('a', [g]); LAYER.hide('b', [g]);
        const nb = document.createElement('button'); nb.textContent = 'late'; g.append(nb);
        return new Promise(res => setTimeout(() => { const s1 = [b0.getAttribute('tabindex'), nb.getAttribute('tabindex')];
          LAYER.show('a', [g]); const s2 = [b0.getAttribute('tabindex'), nb.getAttribute('tabindex'), g.getAttribute('aria-hidden')];
          LAYER.show('b', [g]); const s3 = [b0.getAttribute('tabindex'), nb.getAttribute('tabindex'), g.getAttribute('aria-hidden'), g.getAttribute('tabindex')];
          nb.remove(); res([s1, s2, s3]); }, 0)); }""")
    assert r == [["-1", "-1"], ["-1", "-1", "true"], [None, None, None, None]], r
    P.close()


def test_b11_place_hint_cost_with_many_cards(env):
    """placeHint 是格点 × 文字框的搜索：配乐屏放 120 张卡（约 10 倍常见量）时，一次找位置 < 60ms。"""
    P = M.open_page(env, w=1440, h=900, lang="zh", motion="off")
    P.js("() => { const g = document.querySelector('#groups'), c = g.innerHTML; for (let i = 0; i < 20; i++) g.insertAdjacentHTML('beforeend', c); }")
    P.js("() => { SET.general.nav_hint_v = 0; NAV.hintMaybe(); }")
    P.p.wait_for_selector(".nav-hint", timeout=10000)
    ms = P.js("() => { const n = document.querySelectorAll('#scr-music .card').length; const t0 = performance.now(); for (let i = 0; i < 5; i++) NAV._placeHint(); return [n, (performance.now() - t0) / 5]; }")
    assert ms[0] >= 100 and ms[1] < 60, ms
    P.close()


def test_b9_fallback_overlapping_layers_release_in_any_order(env):
    """不支持 inert：两层挡住不同但重叠的区域（外层 #scr-music、内层 #groups），先撤内层时 #groups 里的按钮仍锁着。"""
    P = M.open_page(env, w=1440, h=900, lang="zh", motion="off")
    P.js("() => { delete HTMLElement.prototype.inert; }")
    r = P.js("""() => { const g = document.querySelector('#groups'), o = document.querySelector('#scr-music'), b0 = g.querySelector('button');
        LAYER.hide('in', [g]); LAYER.hide('out', [o]); LAYER.show('in', [g]); const a = b0.getAttribute('tabindex');
        LAYER.show('out', [o]); return [a, b0.getAttribute('tabindex')]; }""")
    assert r == ["-1", None], r
    P.close()
