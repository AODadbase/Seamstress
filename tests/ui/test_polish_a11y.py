"""R-007 收尾小 PR（PM RULING-prD1 第 9 条）：三件和原生窗口无关的收尾。

1. 系统「减弱动态效果」开着时 #flow 流线一律静止（PM RULING-prC 追加第 2 条：系统的无障碍设置优先于软件里的档位；PR C QA 低-2）。
2. 蓝白主题下未解锁的官方图标不再像一块灰圆盘（B2 QA L5）；格温 / 墨白逐像素不变。
3. 「跳到播放控制」跳转链接（B2 QA L4）：页面加载后第一次 Tab 就到它，回车后焦点落在播放控制上（右栏 / 底栏两种布局）。

真实 seamstress/ui/index.html；/api/** 用桩（sw_env.Page）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_c_motion as M  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = M.env


# ---------------- 1. 系统减弱动态效果 → #flow 静止，不管设置选的是完整还是简化 ----------------
@pytest.mark.parametrize("setting,system,flow_moves", [
    ("full", True, False),      # 完整被系统降成 lite（PR C 已有，这里一起钉住）
    ("lite", True, False),      # QA 低-2：系统开着、用户又自己选了简化 → 以前流线会动
    ("lite", False, True),      # 只是自己选了简化（省性能）：流线和音浪都 12fps
], ids=["full+system", "lite+system", "lite-only"])
def test_flow_still_whenever_system_reduces_motion(env, setting, system, flow_moves):
    P, _ = M.open_page(env, motion=setting, state=M.playing())
    if system:
        P.p.emulate_media(reduced_motion="reduce")
        P.js("() => MO.sync()")                      # headless 的 emulate_media 不派发 change；真机由 mqReduce 的 change 调同一个 MO.sync
    P.p.wait_for_function("() => document.documentElement.dataset.motion === 'lite'")
    assert P.js("() => MO.flowStill()") is (not flow_moves)
    P.js(M.COUNT)
    P.p.wait_for_function("() => MUSIC._WV.draws >= (window.__w0 ??= MUSIC._WV.draws) + 3", timeout=3000)
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(1000)
    b = P.js(M.COUNT)
    flow, wave = b[0] - a[0], b[1] - a[1]
    assert 4 <= wave <= 14, (setting, system, wave)  # 音浪：三种情况都是 lite 12fps
    if flow_moves:
        assert 4 <= flow <= 14, flow
    else:
        assert flow == 0, flow                       # 流线一帧都不重画
    P.close()


def test_flow_stops_when_system_setting_turns_on_mid_play(env):
    """放歌中（用户自己选了简化，流线在走）系统打开减弱动态效果：流线立刻停；关掉又接着走。"""
    P, _ = M.open_page(env, motion="lite", state=M.playing())
    P.js(M.COUNT)
    P.p.wait_for_timeout(500)
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(500)
    assert P.js(M.COUNT)[0] - a[0] >= 2
    P.p.emulate_media(reduced_motion="reduce")
    P.js("() => MO.sync()")
    P.p.wait_for_timeout(200)                        # 已经排了的那一帧画完
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(1000)
    assert P.js(M.COUNT)[0] - a[0] == 0
    P.p.emulate_media(reduced_motion="no-preference")
    P.js("() => MO.sync()")
    a = P.js(M.COUNT)
    P.p.wait_for_timeout(1000)
    assert P.js(M.COUNT)[0] - a[0] >= 4
    P.close()


# ---------------- 2. 蓝白主题下未解锁的官方图标（B2 QA L5） ----------------
import io  # noqa: E402

import codex_env as C  # noqa: E402

Image = pytest.importorskip("PIL.Image")
ICONS = (101, 102, 103, 104, 105)
# 把 badge.js 里这一条蓝白规则临时摘掉 = 改动前的样子（同一页面、同一张图，只差这一条）
DROP = """() => { for (const sh of document.styleSheets) { let r; try { r = sh.cssRules; } catch (e) { continue; }
  for (let i = r.length - 1; i >= 0; i--) if (r[i].cssText.includes('.bdg-img.lock .bdg-tint')) {
    window.__dropped = [sh, i, r[i].cssText]; sh.deleteRule(i); return true; } } return false; }"""
UNDROP = "() => { const [sh, i, t] = window.__dropped; sh.insertRule(t, i); }"
GAL = """([z, aids]) => { document.getElementById('gx')?.remove(); const d = document.createElement('div'); d.id = 'gx';
  d.style.cssText = 'position:fixed;left:0;top:0;z-index:99999;display:flex;gap:16px;padding:16px;background:var(--bg)';
  for (const a of aids) { const e = BADGE.el({rarity: 'silver', state: 'locked', size: z, family: 'kiwi_aug', cat: 'games', img: '/aug/' + a + '.png'}); e.id = 'g' + a; d.append(e); }
  document.body.append(d); }"""


def _lin(c):
    c /= 255
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def lum(p):
    return .2126 * _lin(p[0]) + .7152 * _lin(p[1]) + .0722 * _lin(p[2])


def figure_contrast(img):
    """布芯（r27 / 96，取 85%）里的像素按亮度分成两簇（迭代阈值），返回两簇平均色的 WCAG 对比度 = 图形和圆盘读不读得开。"""
    w, h = img.size
    R = 27 / 96 * w * .85
    px = [img.getpixel((x, y)) for y in range(h) for x in range(w) if (x - w / 2) ** 2 + (y - h / 2) ** 2 <= R * R]
    ls = sorted(lum(p) for p in px)
    t = (ls[len(ls) // 10] + ls[-len(ls) // 10]) / 2
    for _ in range(20):
        a = [p for p in px if lum(p) < t] or px
        b = [p for p in px if lum(p) >= t] or px
        ma = [sum(c[i] for c in a) / len(a) for i in range(3)]
        mb = [sum(c[i] for c in b) / len(b) for i in range(3)]
        t = (lum(ma) + lum(mb)) / 2
    lo, hi = sorted((lum(ma), lum(mb)))
    return (hi + .05) / (lo + .05)


def gallery(P, z):
    P.js(GAL, [z, list(ICONS)])
    prev = None
    for _ in range(20):                                             # 遮罩里的 <image> 要解码：截到连续两次一样为止
        P.p.wait_for_timeout(150)
        cur = P.p.locator('#gx').screenshot()
        if cur == prev:
            break
        prev = cur
    return {a: Image.open(io.BytesIO(P.p.locator('#g%d' % a).screenshot())).convert("RGB") for a in ICONS}


@pytest.fixture(scope="module")
def cenv(env):
    """codex_env.page 要 (browser, port)：和上面共用同一个浏览器（同一 worker 里不能开第二个 sync_playwright）。"""
    return env[0], env[1]


@pytest.mark.parametrize("dpr", [1, 2])
@pytest.mark.parametrize("theme", ["", "ink", "blue-white"], ids=["gwen", "ink", "blue-white"])
def test_locked_official_icon_blue_white_only(cenv, theme, dpr):
    """改动后 / 摘掉这条规则（= 改动前）各截一次，40 和 64px：格温 / 墨白逐像素相同；蓝白图形和圆盘的对比度明显变高。"""
    P = C.page(cenv, C.Codex([]), w=600, h=160, theme=theme, dpr=dpr)
    for k in range(3):
        after = {z: gallery(P, z) for z in (40, 64)}
        assert P.js(DROP) is True
        before = {z: gallery(P, z) for z in (40, 64)}
        same = all(after[z][a].tobytes() == before[z][a].tobytes() for z in (40, 64) for a in ICONS)
        if theme == "blue-white" or same:
            break
        P.js(UNDROP)                 # -n 4 满载时偶有单个像素差 1（栅格化不确定）：规则装回去重截一对；真改了的话三次都不一样
    for z in (40, 64):
        for a in ICONS:
            x, y = after[z][a], before[z][a]
            if theme != "blue-white":
                assert x.tobytes() == y.tobytes(), (theme, z, a)    # 逐像素不变
            else:
                cx, cy = figure_contrast(x), figure_contrast(y)
                assert cy < 1.25, (z, a, cy)                         # 改动前：灰圆盘（量出来 1.10–1.19）
                assert cx >= cy + .1 and cx >= 1.2, (z, a, cy, cx)        # 图标本身亮暗差小的（103 号）也要高出一截
    if theme == "blue-white":
        assert figure_contrast(after[64][101]) >= 1.5                # 三角形图标：和格温（1.6）同一档
    P.close()


# ---------------- 3. 「跳到播放控制」跳转链接（B2 QA L4） ----------------
SKIP_ST = """() => { const a = document.querySelector('#skip-play'), cs = getComputedStyle(a), r = a.getBoundingClientRect();
  return {hidden: a.hidden, op: +cs.opacity, txt: a.textContent, active: document.activeElement === a, x: r.x, y: r.y, w: r.width, h: r.height,
          anims: document.getAnimations().filter(x => x.effect && x.effect.target === a).length}; }"""
FOCUS = """() => { const e = document.activeElement, r = e.getBoundingClientRect(), m = document.querySelector('#mstrip').getBoundingClientRect();
  return {cls: e.className, inStrip: !!e.closest('#mstrip'), x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight,
          stripY: m.y, fv: e.matches(':focus-visible')}; }"""


@pytest.mark.parametrize("w", [1440, 1100, 1099, 960], ids=["rail-1440", "rail-1100", "bar-1099", "bar-960"])
def test_skip_link_first_tab_then_enter_focuses_player(env, w):
    P, _ = M.open_page(env, w=w, h=800, motion="full", state=M.playing())
    s = P.js(SKIP_ST)
    assert s["hidden"] is False and s["op"] == 0 and not s["active"], s   # 平时不可见
    P.p.keyboard.press("Tab")                                     # 页面加载后第一次 Tab
    P.p.wait_for_function("() => getComputedStyle(document.querySelector('#skip-play')).opacity === '1'", timeout=2000)
    s = P.js(SKIP_ST)
    assert s["active"] and s["txt"] == "跳到播放控制", s
    assert s["x"] >= 0 and s["y"] >= 0 and s["x"] + s["w"] <= w and s["y"] + s["h"] <= 800, s   # 整个在视口里
    P.p.keyboard.press("Enter")
    f = P.js(FOCUS)
    assert f["inStrip"] and "ms-pp" in f["cls"], f                 # 播放器第一个可操作控件：暂停 / 继续
    assert f["fv"], f                                              # 键盘来的，焦点环看得见
    assert 0 <= f["x"] and f["x"] + f["w"] <= f["vw"] and 0 <= f["y"] and f["y"] + f["h"] <= f["vh"], f
    if w >= 1100:
        assert f["x"] > w - 440, f                                # 右栏
    else:
        assert f["stripY"] > 800 / 2, f                           # 底栏
    assert P.js("() => location.hash") == ""                      # 不改地址、不滚走
    P.js("() => document.activeElement.blur()")
    P.p.wait_for_function("() => getComputedStyle(document.querySelector('#skip-play')).opacity === '0'", timeout=2000)
    P.close()


def test_skip_link_follows_layout_change(env):
    """聚焦时跨过 1100：底栏 ⇄ 右栏是同一个播放器，回车照样落在暂停 / 继续上。"""
    P, _ = M.open_page(env, w=1280, h=800, motion="full", state=M.playing())
    P.p.set_viewport_size({"width": 1000, "height": 800})
    P.p.wait_for_function("() => matchMedia('(max-width:1099.98px)').matches")
    P.p.keyboard.press("Tab")
    assert P.js(SKIP_ST)["active"]
    P.p.keyboard.press("Enter")
    assert "ms-pp" in P.js(FOCUS)["cls"]
    P.close()


@pytest.mark.parametrize("motion", ["off", "lite"])
def test_skip_link_motion_levels(env, motion):
    """off：出现 / 消失瞬时（没有任何过渡）；lite：只有透明度、不超过 --d-lite。"""
    P, _ = M.open_page(env, motion=motion, state=M.playing())
    P.p.keyboard.press("Tab")
    s = P.js(SKIP_ST)
    assert s["active"]
    if motion == "off":
        assert s["op"] == 1 and s["anims"] == 0, s
    else:
        d = P.js("() => { const cs = getComputedStyle(document.querySelector('#skip-play')); return [cs.transitionProperty, cs.transitionDuration]; }")
        assert "transform" not in d[0] and all(float(x.rstrip("s")) <= .15 for x in d[1].split(",")), d
    P.js("() => document.activeElement.blur()")
    if motion == "off":
        assert P.js(SKIP_ST)["op"] == 0
    P.close()


def test_skip_link_absent_without_player(env):
    """没在放歌（< 1100 时也没有底栏）、在组排页、场景管理层挡住播放器时：链接 hidden，不进 Tab 顺序。"""
    P, _ = M.open_page(env, motion="off")
    assert P.js(SKIP_ST)["hidden"] is True
    P.p.keyboard.press("Tab")
    assert not P.js(SKIP_ST)["active"]
    P.close()
    P, _ = M.open_page(env, motion="off", state=M.playing())
    assert P.js(SKIP_ST)["hidden"] is False
    P.js("() => NAV.go('party', 'key')")
    P.p.wait_for_function("() => document.querySelector('#skip-play').hidden")
    P.js("() => NAV.go('music', 'key')")
    P.p.wait_for_function("() => !document.querySelector('#skip-play').hidden")
    P.js("() => MANAGE.open({how: 'button'})")
    P.p.wait_for_function("() => document.querySelector('#skip-play').hidden")
    P.close()


@pytest.mark.parametrize("lang,want", [("zh", "跳到播放控制"), ("en", "Skip to playback controls"), ("es", "Ir a los controles de reproducción"),
                                       ("ja", "再生コントロールへ移動"), ("ko", "재생 컨트롤로 건너뛰기")])
def test_skip_link_text_five_languages(env, lang, want):
    P, _ = M.open_page(env, motion="off", lang=lang, state=M.playing())
    P.p.keyboard.press("Tab")
    s = P.js(SKIP_ST)
    assert s["active"] and s["txt"] == want and "缝" not in s["txt"], s
    assert s["x"] + s["w"] <= 1440 and s["h"] < 60, s             # 一行，不折行
    P.close()


def test_skip_link_observer_ignores_unrelated_nodes(env):
    """PM 留给 D1/D2：「跳到播放控制」的 MutationObserver 不再挂在整个 body 上。放歌时在别处增删节点、改无关元素的 hidden
    都不触发 SKIP.sync；播放器被层盖住 / 切页仍然会同步（见上面几条）。"""
    P, _ = M.open_page(env, motion="off", state=M.playing())
    assert P.js(SKIP_ST)["hidden"] is False
    P.js("""() => { window.__skipN = 0; const s = SKIP.sync; SKIP.sync = function () { window.__skipN++; return s.apply(this, arguments); }; }""")
    P.js("""async () => {
      const raf = () => new Promise(r => requestAnimationFrame(() => r()));
      for (let i = 0; i < 20; i++) {
        const d = document.createElement('div'); d.textContent = 'x' + i; document.body.append(d);
        const l = document.createElement('div'); (document.querySelector('#log') || document.body).append(l);
        await raf(); d.remove(); l.remove(); d.hidden = true;
      }
      const f = document.querySelector('#footer'); if (f) { f.hidden = !f.hidden; await raf(); f.hidden = !f.hidden; }
      await raf(); await raf();
    }""")
    assert P.js("() => window.__skipN") == 0
    P.js("() => MANAGE.open({how: 'button'})")                    # 盖住播放器的层：照样同步
    P.p.wait_for_function("() => document.querySelector('#skip-play').hidden")
    assert P.js("() => window.__skipN") > 0
    P.close()
