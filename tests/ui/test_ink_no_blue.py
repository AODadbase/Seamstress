"""墨白 = 白金（George 12-21：墨白里不该再有蓝色主色）。

在墨白主题下打开主要页面（配乐 / 组排 / 名人堂侧栏与衣橱整页 / 设置三栏 / 组队战报 / 针织成就 / 押注小窗 / 战报小窗），
扫所有可见元素（含 ::before / ::after）的计算样式：颜色、边框、描边、填充、accent-color、背景图、阴影里出现的每一个颜色，
色相 200°–255°、饱和度 ≥ 0.30、不透明度 ≥ 0.06 的都算"蓝"。

内容色不算（三套主题共用，蓝是它们自己的身份）：
- 元素或祖先在 style 上带 --c / --dc：场景卡颜色、类别色（JS 按内容写上去的）。分组缎带（--g）墨白下统一白金，不豁免。
- CONTENT_SEL：段位徽记（钻石蓝）、双冠押注的棱彩、称号特效、Discord 品牌色、玩家身份色。

本地跑（同 tests/ui 其余文件：CI 的 Tests 步不装 Playwright，importorskip 跳过）。
"""
import json
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

import sw_env as E  # noqa: E402
import mini_env as MI  # noqa: E402
import overlay_env as OE  # noqa: E402
import test_party_page as T  # noqa: E402
import test_refresh_music as M  # noqa: E402
import test_shell as SH  # noqa: E402
import test_debrief_panel as DB  # noqa: E402
import test_fame_ui as TF  # noqa: E402

CONTENT_SEL = ", ".join([
    ".fm-tfb[class*=k-T]",           # 名人堂档位筛选：--tier-* 内容色
    ".pt-mkt.m-both",                 # 双冠押注：棱彩（metal-prism-lo）
    ".t-prism",                       # 针织成就棱彩档的色点（档位内容色）
    ".rc-rib", "[class*=bdg-]",       # 棱彩薄膜：称号缎带 / 徽章（--prism-* 材质色，墨白下钉回彩膜原色）
    "[class^='tfx-'], [class*=' tfx-']",   # 称号特效图层本身（tfx.js 的 .tfx-edge / .tfx-bg …）；宿主行 .tfx 不豁免
    ".tf",                            # 称号框（称号自己的染色）
    "[class*=discord]",               # Discord 品牌色
])
PROBE = """() => {
  const PROPS = ['color','background-color','border-top-color','border-right-color','border-bottom-color','border-left-color','outline-color','text-decoration-color','fill','stroke','accent-color','caret-color','column-rule-color'];
  const MULTI = ['background-image','box-shadow','text-shadow','filter','border-image-source','mask-image'];
  const parse = s => { const out = []; const re = /rgba?\\(([^)]+)\\)|color\\(srgb ([^)]+)\\)/g; let m;
    while ((m = re.exec(s))) { if (m[1]) { const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); out.push([p[0], p[1], p[2], p.length > 3 ? p[3] : 1]); }
      else { const p = m[2].split(/[ \\/]+/).filter(Boolean).map(Number); out.push([p[0]*255, p[1]*255, p[2]*255, p.length > 3 ? p[3] : 1]); } } return out; };
  const hsl = ([r,g,b]) => { r/=255; g/=255; b/=255; const mx = Math.max(r,g,b), mn = Math.min(r,g,b), l = (mx+mn)/2, d = mx-mn;
    if (!d) return [0,0,l]; const s = d / (1 - Math.abs(2*l - 1)); let h = mx === r ? ((g-b)/d) % 6 : mx === g ? (b-r)/d + 2 : (r-g)/d + 4; h *= 60; if (h < 0) h += 360; return [h,s,l]; };
  const blue = c => { if (c[3] < 0.06) return false; const [h,s,l] = hsl(c); return h >= 200 && h <= 255 && s >= 0.30 && l > 0.06; };
  const path = e => { const p = []; for (let n = e; n && n.nodeType === 1 && p.length < 4; n = n.parentElement) p.unshift(n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (typeof n.className === 'string' && n.className ? '.' + n.className.trim().split(/\\s+/).slice(0,2).join('.') : '')); return p.join('>'); };
  const vis = e => { const r = e.getBoundingClientRect(); if (!r.width || !r.height) return false; const cs = getComputedStyle(e); return cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0; };
  const CONTENT = ['--c', '--dc'];   // 场景 / 类别色：JS 按内容写在元素 style 上（分组 --g 不豁免：墨白缎带统一白金）
  const content = e => { for (let n = e; n && n.nodeType === 1; n = n.parentElement) if (n.style && CONTENT.some(k => n.style.getPropertyValue(k))) return true; return false; };
  const ALLOW = ALLOW_SEL;
  const hits = [];
  for (const e of document.querySelectorAll('body *')) {
    if (!vis(e)) continue;
    for (const ps of [null, '::before', '::after']) {
      const cs = getComputedStyle(e, ps); if (ps && (cs.content === 'none' || cs.content === 'normal')) continue;
      for (const k of PROPS.concat(MULTI)) { const v = cs.getPropertyValue(k); if (!v || v === 'none') continue;
        if (k === 'color' && !e.textContent.trim() && !ps) continue;
        if (/^border-.*-color$/.test(k) && parseFloat(cs.getPropertyValue(k.replace('-color','-width'))) === 0) continue;
        if (k === 'outline-color' && (cs.outlineStyle === 'none' || parseFloat(cs.outlineWidth) === 0)) continue;
        if ((k === 'fill' || k === 'stroke') && !(e instanceof SVGElement)) continue;
        if (k === 'accent-color' && !(e.tagName === 'INPUT')) continue;
        if (['text-decoration-color','caret-color','column-rule-color'].includes(k)) continue;
        const bad = parse(v).filter(blue); if (bad.length && !content(e) && !e.closest(ALLOW)) hits.push({sel: path(e) + (ps || ''), prop: k, val: v.slice(0, 140)}); } } }
  return hits;
}
""".replace("ALLOW_SEL", json.dumps(CONTENT_SEL))


def _ink(P):
    P.js("() => THEME.apply('ink', {instant: true})")
    assert P.js("() => document.documentElement.dataset.theme") == "ink"
    P.p.wait_for_timeout(200)


def _fmt(hits):
    return "\n".join(f"  {h['sel']}  {h['prop']}: {h['val']}" for h in hits[:20])


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        b = E.launch(pw)
        yield b
        b.close()


@pytest.fixture(scope="module")
def env(browser):
    srv, port = E.serve()
    yield browser, port
    srv.terminate()


def _main_page(env, page):
    b, port = env
    if page == "music":
        return M.open_page(env, w=1280, h=800, motion="off", state=M.playing_state())
    if page in ("party", "fame-side", "fame-page"):
        P = E.Page(b, port, None, w=1280, h=800, motion="off", stub=T.stubs(), page="party", manual=True)
        P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.FAME && FAME._F.view")
        if page != "party":
            mode = page[5:]
            P.js(f"() => FAME.openDrawer('{'owned' if mode == 'side' else 'buy'}')")
            P.p.wait_for_timeout(300)
            P.js(f"() => FAME.setMode('{mode}', {{instant: true}})")
        return P
    if page.startswith("settings-"):
        P = SH.page(env, w=1280, h=800, motion="off")
        P.p.wait_for_timeout(300)
        SH.open_sec(P, page[9:])
        return P
    if page == "party-titled":                  # 四个成员都装备了称号（.pt-mem.tfx 宿主行 + 特效图层）
        P = TF.open_page(env, w=1280, motion="off")
        P.p.wait_for_function("() => document.querySelectorAll('#pt .pt-mem.tfx').length >= 4")
        return P
    if page == "debrief":
        P = E.Page(b, port, None, w=1280, h=800, motion="off", stub=DB.stubs(), page="party", manual=True)
        P.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
        DB.show(P)
        return P
    if page == "stitchwork":
        P = E.Page(b, port, E.big_hof(games=40), w=1280, h=800, motion="off", manual=True)
        P.p.wait_for_timeout(300)
        P.js("() => SW.open({})")
        P.p.wait_for_function("() => SW.tti > 0")
        return P
    raise AssertionError(page)


@pytest.mark.parametrize("page", ["music", "party", "party-titled", "fame-side", "fame-page", "settings-general", "settings-party",
                                  "settings-report", "debrief", "stitchwork"])
def test_ink_main_window_has_no_blue_accent(env, page):
    P = _main_page(env, page)
    try:
        _ink(P)
        hits = P.p.evaluate(PROBE)
        assert not hits, f"墨白 {page} 还有 {len(hits)} 处蓝色（不是内容色）：\n{_fmt(hits)}"
        assert not P.errs, P.errs
    finally:
        P.ctx.close()


def test_ink_bets_mini_has_no_blue_accent(browser):
    srv, port = MI.serve()
    try:
        P = MI.Page(browser, port, MI.view("open", theme="ink"))
        P.settle()
        hits = P.p.evaluate(PROBE)
        P.close()
        assert not hits, f"墨白押注小窗还有 {len(hits)} 处蓝色：\n{_fmt(hits)}"
    finally:
        srv.shutdown()


def test_ink_overlay_has_no_blue_accent(browser):
    srv, port = MI.serve()
    try:
        P = OE.Page(browser, port, OE.state(theme="ink"))
        P.settle()
        hits = P.p.evaluate(PROBE)
        P.p.context.close()
        assert not hits, f"墨白战报小窗还有 {len(hits)} 处蓝色：\n{_fmt(hits)}"
    finally:
        srv.shutdown()


def test_probe_catches_old_blue(env):
    """变异检查：把墨白 --gwen 改回旧蓝 #609EFA，扫描必须报出来（防止探针本身失效）。"""
    P = _main_page(env, "settings-general")
    try:
        _ink(P)
        P.p.add_style_tag(content='html[data-theme="ink"]{--gwen:#609EFA;--gwen-hi:#ABCDFE}')
        P.p.wait_for_timeout(100)
        assert P.p.evaluate(PROBE), "旧蓝没有被扫出来：探针失效"
    finally:
        P.ctx.close()
