"""WS2（2.0.3）：自适应排版 + 性能守卫的浏览器测试。

- 排版扫描：每个主屏（配乐、组排、针织成就、名人堂抽屉、组队战报、设置、塔罗）在最小窗口（app.py min_size 960×680）、矮窗口、
  < 960 的视口（页面缩放 / 高 DPI / 浏览器兜底窗口——George 截图里的"整体左移被裁"）和 2560 宽下：不横向卷动、文字不被硬裁、
  可交互元素不出窗口、顶栏 / 底栏不溢出不重叠。
- 顶栏状态芯片整组同档：要么全部带字，要么全部截短，要么全部只留灯（全文在 title / aria-label / data-tip）。
- 视口卷不动（overflow:clip + 缩放守卫）；副标题删除。
- 性能守卫（稳定的结构性断言，不比毫秒）：空闲轮询不写 DOM、静止塔罗牌没有 3D 合成层、卡片 / 遮罩不 backdrop-filter、
  --beat 不写在 :root、模态框打开时背景线停画。
"""
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_debrief_panel as D  # noqa: E402
import test_fame_ui as FU  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

TAROT = {"ok": True, "data": {"playlist": "pl1", "playlist_name": "Mix", "playlist_count": 90, "day": "2026-12-07",
                              "cards": [{"card": i, "song": ({"name": f"Song {i}", "artist": "A"} if i % 3 else None)} for i in range(78)],
                              "suits": [0, 1, 2, 3], "assign": {}}}
LIB = {"ok": True, "data": {"songs": {}, "playlists": {"pl1": {"id": "pl1", "name": "Mix", "songs": ["s1"], "kind": "custom"}}, "scenes": {}}}
OPEN = {"music": None, "party": None, "sw": "() => SW.open({})", "fame": "() => FAME.openDrawer('buy')",
        "debrief": "() => DEBRIEF.open({how: 'instant'})", "settings": "() => openSettings('general')", "tarot": "() => openTarot()"}
SCREENS = list(OPEN)

# 通用排版审计：返回问题列表（空 = 干净）。装饰（pointer-events:none 且无文字）、读屏专用（clip inset 50%）、不在屏上的那一屏（inert）不算
AUDIT = r"""() => {
  const W = document.documentElement.clientWidth, H = document.documentElement.clientHeight, bad = [];
  const name = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  if (document.documentElement.scrollWidth > W + 1) bad.push(['doc-scroll-x', document.documentElement.scrollWidth - W]);
  if (scrollX || scrollY) bad.push(['doc-scrolled', scrollX, scrollY]);
  const sc = document.querySelector('#screens'); if (sc && sc.scrollLeft) bad.push(['screens-scrolled', sc.scrollLeft]);
  const clipAnc = e => { for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) { const s = getComputedStyle(a); if (s.overflowX !== 'visible' || s.overflowY !== 'visible') return a; } return null; };
  const hidden = e => { for (let a = e; a && a !== document.body; a = a.parentElement) { const s = getComputedStyle(a); if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0' || a.inert || a.getAttribute('aria-hidden') === 'true') return true; } return false; };
  for (const e of document.body.querySelectorAll('*')) {
    if (e.closest('svg,.mo-layer,canvas,script,style,option')) continue;
    const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
    const s = getComputedStyle(e);
    if (s.position === 'absolute' && s.clipPath && s.clipPath.includes('inset(50%')) continue;
    const hasText = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    const interactive = e.matches('button,a,input,select,textarea,[tabindex],[role=button]');
    if (!hasText && !interactive) continue;
    if (hidden(e)) continue;
    if (r.left < -1 || r.right > W + 1 || r.top < -1 || r.bottom > H + 1) {
      const a = clipAnc(e), as = a && getComputedStyle(a);
      // UI 刷新 2.2：牌面（.face overflow:hidden）里的字在可滚动的塔罗正文里：最近的裁切祖先不是滚动容器，但外面有一层滚动容器也算"滚到才看得见"
      const scroller = a && (/(auto|scroll)/.test(as.overflowY) || /(auto|scroll)/.test(as.overflowX) || !!a.closest('#tbody'));
      const ar = a && a.getBoundingClientRect();
      if (!scroller && !(ar && (ar.width < 2 || ar.height < 2)) &&
          (!a || ar.left < -1 || ar.right > W + 1 || r.left < ar.left - 1 || r.right > ar.right + 1 || r.top < ar.top - 1 || r.bottom > ar.bottom + 1))
        bad.push(['offscreen', name(e), Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom), (e.innerText || '').slice(0, 24)]);
    }
    if (hasText && /(hidden|clip)/.test(s.overflowX) && s.textOverflow !== 'ellipsis' && e.scrollWidth > e.clientWidth + 1)
      bad.push(['text-clip', name(e), e.scrollWidth, e.clientWidth, (e.innerText || '').slice(0, 24)]);
  }
  // R203 M4：子元素不许越出自己的卡片（屏幕级检查看不到：组排页成员空位在 640 宽越出卡片 32px、压进右栏间距，但没出窗口）
  for (const e of document.querySelectorAll(':is(.pt-card,.card) :is([role=listitem],button,a,input,select,textarea)')) {
    if (e.closest('svg,.mo-layer') || hidden(e)) continue;
    const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
    const c = e.parentElement.closest('.pt-card,.card'), cr = c.getBoundingClientRect();
    if (getComputedStyle(e).position === 'absolute' && getComputedStyle(e).clipPath.includes('inset(50%')) continue;
    if (r.left < cr.left - 1 || r.right > cr.right + 1) bad.push(['out-of-card', name(e), name(c), Math.round(r.left - cr.left), Math.round(r.right - cr.right), (e.innerText || '').slice(0, 24)]);
  }
  for (const sel of ['header', 'footer .bar', '.set .ft, #settings .ft']) {
    const row = document.querySelector(sel); if (!row || !row.getBoundingClientRect().width) continue;
    if (row.scrollWidth > row.clientWidth + 1) bad.push(['row-overflow', sel, row.scrollWidth - row.clientWidth]);
    const kids = [...row.children].filter(c => { const k = c.getBoundingClientRect(); return k.width > 0 && getComputedStyle(c).position !== 'absolute'; }).map(c => [name(c), c.getBoundingClientRect()]);
    kids.forEach(([n, k], i) => { if (i && k.left < kids[i - 1][1].right - .5) bad.push(['overlap', sel, kids[i - 1][0], n]); });
  }
  return bad;
}"""
# 顶栏芯片的档：每个看得见的芯片要么带字（字宽 > 1）要么只留灯
CHIPS = """() => [...document.querySelectorAll('header .chip, header #hdr-sw')].filter(c => c.getBoundingClientRect().width > 0).map(c => {
  const s = c.querySelector('span:not(.dot)'), w = s ? s.getBoundingClientRect().width : 0;
  return {id: c.id, dot: w <= 1, aria: c.getAttribute('aria-label'), tip: c.dataset.tip, title: c.title}; })"""


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    hof = E.big_hof(games=60)
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port, hof
        b.close()
    srv.terminate()


def stubs(**kw):
    st = D.stubs(tarot=TAROT, library=LIB, preset_list=T.fx("preset_list.one"), **kw)
    st["state"]["data"]["party_rev"] = 1
    st["fame_view"] = FU.fame_view()
    return st


def open_screen(env, sc, w, h, lang="zh", motion="off", st=None):
    b, port, hof = env
    page = "music" if sc in ("music", "settings", "tarot", "sw") else "party"
    P = E.Page(b, port, hof, w=w, h=h, stub=st or stubs(), lang=lang, page=page, motion=motion)
    P.p.wait_for_timeout(700)
    if OPEN[sc]:
        P.js(OPEN[sc])
        P.p.wait_for_timeout(1200)
    return P


SIZES = [(960, 680), (960, 540), (720, 500), (640, 460), (2560, 1440)]   # 640×460 = 960×690 物理像素 @150% DPI


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("sc", SCREENS)
def test_layout_sweep_no_clip_or_overflow(env, sc, w, h):
    P = open_screen(env, sc, w, h)
    bad = P.js(AUDIT)
    assert bad == [], json.dumps(bad[:10], ensure_ascii=False)
    P.close()


@pytest.mark.parametrize("w,h", [(1280, 720), (1920, 1080), (800, 600)])
@pytest.mark.parametrize("sc", ["music", "party", "settings"])
def test_layout_sweep_more_sizes(env, sc, w, h):
    P = open_screen(env, sc, w, h)
    assert P.js(AUDIT) == []
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w,h", [(640, 460), (720, 500)])
def test_party_members_stay_inside_their_card(env, lang, w, h):
    """R203 M4：640×460（960×690 @150%）组排页：成员空位（"尚未进入房间…"）不越出卡片。"""
    P = open_screen(env, "party", w, h, lang=lang)
    r = P.js("""() => { const c = document.querySelector('.pt-squad').getBoundingClientRect();
        return [...document.querySelectorAll('.pt-mems > *')].map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.left - c.left), Math.round(c.right - r.right)]; }); }""")
    assert r and all(a >= 0 and b >= 0 for a, b in r), r
    bad = P.js(AUDIT)
    assert bad == [], json.dumps(bad[:10], ensure_ascii=False)
    P.close()


@pytest.mark.parametrize("sc", SCREENS)
def test_layout_sweep_english_min_window(env, sc):
    P = open_screen(env, sc, 960, 680, lang="en")
    bad = P.js(AUDIT)
    assert bad == [], json.dumps(bad[:10], ensure_ascii=False)
    P.close()


# ---------------- 左移被裁的根因：视口 / 轨道卷不动 ----------------
def test_viewport_and_track_cannot_be_scrolled(env):
    P = open_screen(env, "music", 720, 500)
    r = P.js("""() => { document.documentElement.scrollLeft = 300; window.scrollTo(300, 0); document.body.scrollLeft = 300;
        const s = document.querySelector('#screens'); s.scrollLeft = 500;
        const far = document.querySelector('#scr-party button'); if (far) far.scrollIntoView({inline: 'start'});   // 不在屏上的那一屏
        document.querySelector('#hdr-sw').focus();
        return new Promise(res => requestAnimationFrame(() => res({x: scrollX, doc: document.documentElement.scrollLeft, body: document.body.scrollLeft,
            screens: s.scrollLeft, hd: Math.round(document.querySelector('header').getBoundingClientRect().left),
            groups: Math.round(document.querySelector('#groups').getBoundingClientRect().left)}))); }""")
    assert r == {"x": 0, "doc": 0, "body": 0, "screens": 0, "hd": 0, "groups": 0}, r
    P.close()


def test_zoom_gestures_are_swallowed(env):
    P = open_screen(env, "music", 960, 680)
    r = P.js("""() => { const ev = (t, o) => { const e = new (t === 'wheel' ? WheelEvent : KeyboardEvent)(t, Object.assign({bubbles: true, cancelable: true}, o));
        document.querySelector('#groups').dispatchEvent(e); return e.defaultPrevented; };
        return {pinch: ev('wheel', {ctrlKey: true, deltaY: -10}), plain: ev('wheel', {deltaY: 40}),
                plus: ev('keydown', {key: '=', ctrlKey: true}), zero: ev('keydown', {key: '0', ctrlKey: true}), a: ev('keydown', {key: 'a', ctrlKey: true})}; }""")
    assert r == {"pinch": True, "plain": False, "plus": True, "zero": True, "a": False}, r
    P.close()


# ---------------- 顶栏芯片整组同档 ----------------
STRESS = """() => {
  // UI 刷新 2.2：客户端 / 阶段 / 对局 合成一个状态芯片（#c-phase：灯 = 客户端，字 = 阶段）；组排芯片搬到组排页标题行
  document.querySelector('#c-phase').classList.add('on', 'game');
  document.querySelector('#phase').textContent = phaseName('ChampSelect');
  document.querySelector('#c-party').classList.add('show'); document.querySelector('#party-l').textContent = t('party_chip') + ' · Leader · 4';
  document.querySelector('#c-dc').classList.add('on'); document.querySelector('#dc-l').textContent = t('dc_chip_on', {x: 'Friday squad'});
}"""


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_status_chips_collapse_together(env, lang):
    P = open_screen(env, "music", 2560, 900, lang=lang)
    P.js(STRESS)
    tiers = set()
    for w in (2560, 1600, 1280, 1100, 1040, 960, 880, 800, 720, 640):
        P.p.set_viewport_size({"width": w, "height": 680})
        P.p.wait_for_timeout(150)
        chips = P.js(CHIPS)
        tier = P.js("() => document.querySelector('header').dataset.chips")
        tiers.add(tier)
        assert len(chips) >= 3 and any(c["id"] == "hdr-sw" for c in chips), chips          # R203 M3：针织成就入口和状态芯片同一组
        assert len({c["dot"] for c in chips}) == 1, (w, tier, chips)                       # 不许一大一小混排
        assert all(c["dot"] for c in chips) == (tier == "dot"), (w, tier, chips)
        for c in chips:                                                                     # 全文始终在 aria-label / data-tip / title
            assert c["aria"] and c["tip"] == c["aria"] and (c["id"] == "hdr-sw" or c["title"].startswith(c["aria"])), c
        assert P.js("() => document.querySelector('header').scrollWidth <= document.querySelector('header').clientWidth + 1"), w
    assert {"full", "dot"} <= tiers, tiers
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w,h", [(960, 680), (960, 640), (1040, 680), (1100, 680)])
def test_header_group_same_tier_idle(env, lang, w, h):
    """R203 M3：空闲状态（没有 STRESS 的长文字）、app 最小窗口 960 宽：针织成就入口不能单独收成图标、旁边三个芯片却是全文。"""
    b, port, hof = env
    P = E.Page(b, port, hof, w=w, h=h, lang=lang)                              # 审查时的复现：sw_env 的默认桩（币胶囊等都在）
    P.p.wait_for_timeout(400)
    chips = P.js(CHIPS)
    assert any(c["id"] == "hdr-sw" for c in chips) and len({c["dot"] for c in chips}) == 1, (w, chips)
    assert P.js("() => document.querySelector('header').scrollWidth <= document.querySelector('header').clientWidth + 1")
    P.close()


def test_brand_subtitle_removed_everywhere(env):
    P = open_screen(env, "music", 1440, 900)
    r = P.js("""() => ({small: document.querySelectorAll('header .brand small').length,
        keys: Object.keys(I18N).filter(l => 'app_sub' in I18N[l]), text: document.querySelector('header .brand').innerText.trim()})""")
    assert r == {"small": 0, "keys": [], "text": "SEAMSTRESS"}, r
    P.close()
    src = open(os.path.join(E.UI, "i18n.js"), encoding="utf-8").read() + open(os.path.join(E.UI, "index.html"), encoding="utf-8").read()
    for gone in ("app_sub", "英雄联盟 · 关键时刻配乐", "Key-moment soundtrack", "Música para los momentos clave", "名場面BGM", "결정적 순간의 BGM"):
        assert gone not in src, gone


# ---------------- 性能守卫 ----------------
def test_idle_polls_do_not_touch_the_dom(env):
    """250ms 的状态轮询：内容没变就不写 DOM（原来每次都写 → 顶栏观察者 → fitHeader 逐档强制布局，空闲 CPU 常驻）。"""
    P = open_screen(env, "music", 1180, 860)
    P.p.wait_for_timeout(1500)
    n = P.js("""() => new Promise(res => { let n = 0; const mo = new MutationObserver(ms => { n += ms.filter(m => m.target.closest && m.target.closest('header') || (m.target.parentElement && m.target.parentElement.closest('header'))).length; });
        mo.observe(document.body, {subtree: true, attributes: true, childList: true, characterData: true});
        setTimeout(() => { mo.disconnect(); res(n); }, 2000); })""")
    assert n == 0
    assert sum(1 for c in P.calls if c[0] == "state") > 8                     # 轮询确实在跑
    P.close()


def test_static_tarot_cards_are_flat_and_unblurred(env):
    P = open_screen(env, "tarot", 1180, 860, motion="full")
    P.p.wait_for_timeout(4800)                                                # UI 刷新 2.2：小阿卡纳收成 4 张封面（22 + 4 张牌）。每天第一次打开的洗牌 + 发牌放完（≈ 1.5 s + 22 × 55 ms + 650 ms + 翻面）
    P.p.mouse.move(2, 2)
    P.p.wait_for_timeout(300)
    r = P.js("""() => { const cs = [...document.querySelectorAll('#tarot .tcard')];
        return {n: cs.length, transformed: cs.filter(c => getComputedStyle(c).transform !== 'none' && !c.matches(':hover,.sel')).length,
                preserve: cs.filter(c => getComputedStyle(c.querySelector('.tin')).transformStyle === 'preserve-3d' || getComputedStyle(c.querySelector('.tin')).transform !== 'none').length,
                backface: cs.filter(c => getComputedStyle(c.querySelector('.face')).backfaceVisibility === 'hidden').length,
                bothFaces: cs.filter(c => [...c.querySelectorAll('.face')].filter(f => getComputedStyle(f).visibility === 'visible').length !== 1).length,
                modalBlur: getComputedStyle(document.querySelector('#tarot')).backdropFilter,
                cardBlur: getComputedStyle(document.querySelector('.card')).backdropFilter}; }""")
    assert r["n"] >= 22 + 4 and r["transformed"] == 0 and r["preserve"] == 0 and r["backface"] == 0 and r["bothFaces"] == 0, r
    assert r["modalBlur"] == "none" and r["cardBlur"] == "none", r
    # 翻一张：翻面期间进 3D，结束回平面、只露正面
    P.js("() => { const c = document.querySelector('#tarot .tspread .tcard.down'); window.__fc = c; flipCard(c, true); }")
    assert P.js("() => __fc.classList.contains('flipping') && getComputedStyle(__fc.querySelector('.tin')).transformStyle === 'preserve-3d'")
    P.p.wait_for_timeout(1000)
    assert P.js("""() => !__fc.classList.contains('flipping') && getComputedStyle(__fc.querySelector('.front')).visibility === 'visible'
                         && getComputedStyle(__fc.querySelector('.back')).visibility === 'hidden'""")
    P.close()


def test_beat_is_scoped_and_flow_halves_under_a_modal(env):
    st = stubs()
    st["state"] = copy.deepcopy(st["state"])
    st["state"]["data"].update(playing="lobby", paused=False, bpm=120)
    P = open_screen(env, "music", 1180, 860, motion="full", st=st)
    P.p.wait_for_function("() => document.querySelector('.card.active')")
    sample = """() => new Promise(async res => { const out = new Set(), c = document.querySelector('.card.active');
        for (let i = 0; i < 40; i++) { out.add(c.style.getPropertyValue('--beat')); await new Promise(r => requestAnimationFrame(r)); } res(out.size); })"""
    assert P.js(sample) > 3
    assert P.js("() => document.documentElement.style.getPropertyValue('--beat')") == ""
    # 描边亮度跟 --beat 每帧变：不能每帧重起一个 CSS 过渡
    assert P.js("() => document.getAnimations().filter(a => a instanceof CSSTransition && a.playState === 'running').length") == 0
    P.js("() => openSettings('general')")
    P.p.wait_for_timeout(300)
    # 2.4.1（George 12-21："进入设置后所有别的动画全都暂停了"）：模态框盖住背景时背景照常动，只隔帧画（40 帧里最多约 21 个不同值）
    n = P.js(sample)
    assert 3 < n <= 22, n
    P.js("() => closeSettings()")
    P.p.wait_for_function("() => !document.querySelector('.modal.on')")
    P.p.wait_for_timeout(800)                                                 # 下一次轮询接着画（慢机上背景线隔帧画，所以采 40 帧）
    assert P.js(sample) > 3
    P.close()


def test_flow_stops_under_a_modal_when_lite(env):
    """2.4.1（PM 评估）：简化档（含系统「减弱动态效果」）模态框开着时背景照旧整个停（只有完整档隔帧继续画）。"""
    st = stubs()
    st["state"] = copy.deepcopy(st["state"])
    st["state"]["data"].update(playing="lobby", paused=False, bpm=120)
    P = open_screen(env, "music", 1180, 860, motion="lite", st=st)
    P.p.wait_for_function("() => document.querySelector('.card.active')")
    P.js("() => openSettings('general')")
    P.p.wait_for_timeout(400)
    d0 = P.js("() => MUSIC._WV.draws")
    P.p.wait_for_timeout(600)
    assert P.js("() => MUSIC._WV.draws") == d0
    P.close()
