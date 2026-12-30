"""R-007 PR B1：外壳（V4.1 顶栏页签 · 右栏 · 播放条音量 · 窄窗底栏 · 四孔纽扣币）的浏览器测试。

真实 seamstress/ui/index.html；/api/** 用桩（sw_env.Page）。正在播放的状态直接喂给 MUSIC.onState（和 index.html 的轮询走同一个入口）。
音量滑块的"填充终点 = 圆点中心"只靠截图实量（tests/ui/test_range_fill.py 的做法：不读 --v、不套产品公式）。
"""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

THEMES = ["", "ink", "blue-white"]
LIB = {"library": {"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}}}
PLAY = """(o) => { MUSIC.onState({playing: 'lobby', track: o.track || 'Welcome to Planet Urf', bpm: 118, pos: 40, dur: 192, game: true, external: !!o.ext});
  if (o.game) { MUSIC.onState({playing: 'rift', track: 'Rise', bpm: 128, pos: 30, dur: 197, game: true}); MUSIC.onState({playing: 'dragon', track: 'Legends', bpm: 128, pos: 12, dur: 234, game: true}); } }"""


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def page(env, w=1440, h=900, theme="", lang="zh", motion="off", dpr=1, vol=.8, play=True, game=False, ext=False, **stub):
    b, port = env
    st = dict(LIB, music_volume_live=lambda a: {"ok": True, "data": a.get("value")}, **stub)
    P = E.Page(b, port, None, w=w, h=h, lang=lang, motion=motion, stub=st, dpr=dpr)
    P.S["general"]["music_volume"] = vol
    P.js("(v) => { SET.general.music_volume = v; }", vol)
    if theme:
        P.js("(v) => THEME.apply(v, {instant: true})", theme)
    if play:
        P.js(PLAY, {"game": game, "ext": ext})
        P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    return P


def calls(P, name):
    return [a for n, a in P.calls if n == name]


def last_patch(P, n0=0, timeout=3000):
    """等到 settings_patch 的记录多于 n0 条，返回最后一条。
    记录在路由桩里写，路由桩只在 Playwright 调用期间才执行：点完 / 松手后马上读，请求可能还没被桩处理
    （12-28 CI：外接音量弹层用例读到空列表）。所以用短等待推动路由，3 秒上限，永远不发照样红。"""
    wait_until(P.p, lambda: len(calls(P, "settings_patch")) > n0, timeout)
    got = calls(P, "settings_patch")
    assert len(got) > n0, ("settings_patch 没发出来", got)
    return got[-1]


def rect(P, sel):
    return P.js("(s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom}; }", sel)


def now(P):
    return P.js("() => +document.querySelector('.ms-vtr').getAttribute('aria-valuenow')")


# ---------------- 右栏宽度 / 底栏断点（V4.1 §4 / §6） ----------------
@pytest.mark.parametrize("w,want", [(1100, 396), (1280, 396), (1599, 396), (1600, 440), (1920, 440)])
def test_rail_width_by_viewport(env, w, want):
    P = page(env, w=w, h=900)
    r, vw = rect(P, "#rail"), w
    assert abs(r["w"] - want) < .5 and abs(r["r"] - vw) < .5, r
    g = rect(P, "#groups")
    assert abs(g["r"] - r["x"]) < .5                               # 卡片区紧挨右栏，不重叠
    assert P.js("() => getComputedStyle(document.querySelector('.ms-bar')).display") != "none"
    assert P.js("() => document.documentElement.scrollWidth") == w
    P.close()


@pytest.mark.parametrize("w,want", [(1100, 396), (1280, 396), (1600, 440), (1920, 440)])
def test_party_right_column_matches_rail(env, w, want):
    P = page(env, w=w, h=900, play=False)
    P.js("() => NAV.go('party', 'key')")
    P.p.wait_for_timeout(300)
    side = P.js("() => { const e = document.querySelector('.pt-side'); return e ? e.getBoundingClientRect().width : null; }")
    assert side is not None and abs(side - want) < .5, side
    P.close()


@pytest.mark.parametrize("w,two", [(1099, False), (1100, True)])
def test_music_and_party_share_breakpoint(env, w, two):
    """QA L2 / review nit 3：配乐右栏和组排右列在同一个宽度切换（< 1100 单列，正好 1100 已经是两列）。"""
    P = page(env, w=w, h=900)
    rail = P.js("() => getComputedStyle(document.querySelector('.ms-bar')).display !== 'none'")      # ≥ 1100：音浪在右栏里
    P.js("() => NAV.go('party', 'key')")
    P.p.wait_for_timeout(300)
    cols = P.js("() => getComputedStyle(document.querySelector('.pt-grid')).gridTemplateColumns.split(' ').length")
    assert rail is two and (cols == 2) is two, (rail, cols)
    P.close()


@pytest.mark.parametrize("w", [960, 1099])
def test_bottom_bar_below_1100(env, w):
    """< 1100：右栏收成底栏（一行：标签 / 歌名 / 元信息 · 按钮 · 音量图标），音浪、数值、本局时间轴不在条上；条在页脚之上、卡片区之下。"""
    P = page(env, w=w, h=680, game=True)
    r, g, f = rect(P, "#rail"), rect(P, "#groups"), rect(P, "footer")
    assert abs(r["x"]) < .5 and abs(r["w"] - w) < .5, r
    assert r["y"] >= g["b"] - .5 and r["b"] <= f["y"] + .5, (r, g, f)
    assert r["h"] <= 100, r                                         # 一行条，不是竖栏
    vis = P.js("""() => ['.ms-bar', '.ms-vpct', '.ms-game', '.ms-vpop', '.ms-gbtn'].map(s => { const e = document.querySelector(s), cs = getComputedStyle(e);
        return cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0; })""")
    assert vis == [False, False, False, False, True], vis
    t, b, v = rect(P, "#mstrip .ms-title"), rect(P, "#mstrip .ms-btns"), rect(P, ".ms-mute")
    assert t["r"] <= b["x"] and b["r"] <= v["x"] and v["r"] <= w, (t, b, v)
    assert P.js("() => document.documentElement.scrollWidth") == w
    P.close()


def test_bottom_bar_absent_when_idle(env):
    """George 2026-12-17：没在放歌就收起，不留空状态。窄窗下整条底栏不出现；≥ 1100 时右栏只有一句空闲说明。"""
    P = page(env, w=960, h=680, play=False)
    assert P.js("() => getComputedStyle(document.querySelector('#rail')).display") == "none"
    P.p.set_viewport_size({"width": 1280, "height": 800})
    P.p.wait_for_timeout(100)
    r = P.js("() => ({rail: getComputedStyle(document.querySelector('#rail')).display, idle: document.querySelector('#rail-idle').innerText, strip: document.querySelector('#mstrip').hidden})")
    assert r["rail"] != "none" and r["strip"] and "没在播放" in r["idle"], r
    P.close()


def test_game_timeline_button_at_960(env):
    """PM 小项：960 宽（底栏）时「本局」按钮能看到当前对局时间线；Esc / 点外面关，焦点回到按钮。≥ 1100 时间线直接在右栏里。"""
    P = page(env, w=960, h=680, game=True)
    P.p.click(".ms-gbtn")
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-game')).opacity > .99")
    g, bar = rect(P, ".ms-game"), rect(P, "#rail")
    assert g["b"] <= bar["y"] + .5 and g["x"] >= 0 and g["r"] <= 960 and g["y"] >= 0, (g, bar)
    txt = P.js("() => document.querySelector('.ms-game').innerText")
    assert "本局" in txt and "大厅" in txt and "小龙" in txt, txt
    assert P.js("() => document.querySelector('.ms-gbtn').getAttribute('aria-expanded')") == "true"
    P.p.keyboard.press("Escape")
    assert P.js("() => [document.querySelector('.ms-gbtn').getAttribute('aria-expanded'), document.activeElement.classList.contains('ms-gbtn')]") == ["false", True]
    P.p.click(".ms-gbtn")
    P.p.mouse.click(200, 200)
    assert P.js("() => document.querySelector('#mstrip').classList.contains('gopen')") is False
    P.p.set_viewport_size({"width": 1280, "height": 800})
    P.p.wait_for_timeout(100)
    assert P.js("() => [getComputedStyle(document.querySelector('.ms-gbtn')).display, getComputedStyle(document.querySelector('.ms-game')).position]") == ["none", "static"]
    P.close()


def test_timeline_folds_to_latest_rows(env):
    """竖排的本局时间轴：最多最近 6 段（窗口高 ≥ 960 时 9 段），更早的折成"… 前 N 段"。"""
    P = page(env, w=1280, h=800)
    P.js("""() => { const ids = ['rift', 'dragon', 'baron', 'rift', 'dragon', 'baron', 'rift', 'dragon']; let i = 0;
        for (const id of ids) MUSIC.onState({playing: id, track: 'T' + (i++), pos: 1, dur: 100, game: true}); }""")
    r = P.js("() => ({shown: [...document.querySelectorAll('.ms-seg')].filter(e => !e.hidden).length, fold: (document.querySelector('.ms-fold') || {}).textContent})")
    assert r["shown"] == 6 and r["fold"] == "… 前 3 段", r
    P.close()


# ---------------- 顶栏页签（组排入口） ----------------
def test_header_tabs_switch_pages(env):
    P = page(env, w=1440, h=900, play=False)
    st = "() => ({page: NAV.page, cur: [...document.querySelectorAll('.hdr-tab')].map(b => b.getAttribute('aria-current')), ink: document.querySelector('.hdr-ink').style.transform})"
    a = P.js(st)
    assert a["page"] == "music" and a["cur"] == ["page", None]
    P.p.click(".hdr-tab[data-to=party]")
    P.p.wait_for_function("() => NAV.page === 'party' && !NAV.busy()")
    b = P.js(st)
    assert b["cur"] == [None, "page"] and b["ink"] != a["ink"]
    tab = rect(P, ".hdr-tab[data-to=party]")
    ink = P.js("() => { const r = document.querySelector('.hdr-ink').getBoundingClientRect(); return [r.left, r.width]; }")
    # 2.4.1（George 12-21："配乐组排那条线太长"）：下划线只跟字走（不含按钮内边距、末字后面的字距）
    txt = P.js("""() => { const b = document.querySelector('.hdr-tab[data-to=party]'), r = document.createRange(); r.selectNodeContents(b);
        const g = r.getBoundingClientRect(); return [g.left, g.width - (parseFloat(getComputedStyle(b).letterSpacing) || 0)]; }""")
    assert abs(ink[0] - txt[0]) < 1 and abs(ink[1] - txt[1]) < 1, (ink, txt)
    assert ink[0] > tab["x"] + 6 and ink[0] + ink[1] < tab["x"] + tab["w"] - 6, (ink, tab)
    P.js("() => document.querySelector('.hdr-tab[data-to=music]').focus()")
    P.p.keyboard.press("Enter")
    P.p.wait_for_function("() => NAV.page === 'music' && !NAV.busy()")
    assert P.js("() => NAV.lastTier") in ("fade", "off")              # 键盘从不出剪刀
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_header_with_tabs_fits_960(env, lang):
    P = page(env, w=960, h=680, lang=lang, play=False)
    P.p.wait_for_timeout(150)
    r = P.js("""() => { const hd = document.querySelector('header'); const kids = [...hd.children].filter(c => c.getBoundingClientRect().width > 0).map(c => c.getBoundingClientRect());
        return {hsw: hd.scrollWidth, hcw: hd.clientWidth, overlap: kids.some((k, i) => i && k.left < kids[i - 1].right - .5),
                tabs: [...document.querySelectorAll('.hdr-tab')].map(b => b.textContent), cap: !!document.querySelector('header #pt-cap')}; }""")
    assert r["hsw"] <= r["hcw"] and not r["overlap"] and all(r["tabs"]) and r["cap"], r
    P.close()


# ---------------- 配乐音量：像素实量（填充终点 = 圆点中心） ----------------
HIDE_THUMB = ".ms-vth,.ms-vtip{opacity:0 !important;transition:none !important}"


def _png(b):
    from PIL import Image
    return Image.open(io.BytesIO(b)).convert("RGB")


def _d(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** .5


@pytest.mark.parametrize("dpr", [1, 2])
@pytest.mark.parametrize("theme", THEMES)
def test_volume_fill_ends_at_thumb_center_pixels(env, theme, dpr):
    """只看像素：圆点藏起来时沿轨道中线找"填充色 → 轨道色"的分界（覆盖率求和，含亚像素）；圆点显示 / 隐藏两张图之差的加权质心 = 圆点中心。两者 ±1px。"""
    P = page(env, w=1440, h=900, theme=theme, dpr=dpr)
    P.p.mouse.move(5, 5)
    P.js("(css) => { const s = document.createElement('style'); s.id = '__t_hide'; s.textContent = css; document.head.append(s); s.disabled = true; }", HIDE_THUMB)
    trk = P.p.locator(".ms-vtr")

    def shot_line():
        img = _png(trk.screenshot(animations="disabled"))
        return img, int(10 * dpr)                                   # 轨道线在 y = 9..11 CSS px

    def set_v(v):
        P.js("(v) => MUSIC.volSync(v)", v)
        P.p.wait_for_timeout(30)

    set_v(.5)
    P.js("() => document.getElementById('__t_hide').disabled = false")
    img, y = shot_line()
    ref = (img.getpixel((3 * dpr, y)), img.getpixel((img.width - 1 - 3 * dpr, y)))
    assert _d(*ref) > 20, ref
    bad = []
    for v in (0, .25, .62, 1):
        set_v(v)
        P.js("() => document.getElementById('__t_hide').disabled = false")
        img, y = shot_line()
        L, R = ref
        cov = 0.0
        for x in range(img.width):
            c = img.getpixel((x, y))
            dl, dr = _d(c, L), _d(c, R)
            cov += dr / (dl + dr) if dl + dr else 1.0
        end = cov / dpr
        box = rect(P, ".ms-vtr")
        pad = 12
        clip = {"x": box["x"] - pad, "y": box["y"], "width": box["w"] + 2 * pad, "height": box["h"]}
        P.js("() => document.getElementById('__t_hide').disabled = true")
        on = _png(P.p.screenshot(clip=clip, animations="disabled"))
        P.js("() => document.getElementById('__t_hide').disabled = false")
        off = _png(P.p.screenshot(clip=clip, animations="disabled"))
        sw = sx = 0.0
        for yy in range(on.height):
            for x in range(on.width):
                d = _d(on.getpixel((x, yy)), off.getpixel((x, yy)))
                if d > 40:
                    sw += d
                    sx += d * x
        assert sw > 0, "截图里没找到圆点"
        ctr = (sx / sw) / dpr - pad
        if abs(end - ctr) > 1:
            bad.append({"v": v, "fill_end": round(end, 2), "thumb": round(ctr, 2), "w": box["w"]})
    assert not bad, bad
    P.close()


# ---------------- 配乐音量：拖动 / 点击 / 键盘 / 滚轮 / 静音 ----------------
def test_volume_drag_and_click(env):
    P = page(env, w=1440, h=900, motion="full")
    t = rect(P, ".ms-vtr")
    y = t["y"] + t["h"] / 2
    P.p.mouse.click(t["x"] + t["w"] * .25, y)
    assert abs(now(P) - 25) <= 1
    P.calls.clear()
    P.p.mouse.move(t["x"] + t["w"] * .3, y)
    P.p.mouse.down()
    assert P.js("() => document.querySelector('.ms-vol').classList.contains('drag')")
    # 20 次移动挤在一起：实时接口节流到每 60ms 至多一次。
    # 12-29：原来逐次 mouse.move（每次一个 Playwright 往返），满载 runner 上相邻两次可能隔 >60ms，20 次全发出去（assert 20 < 20）。
    # 改成一次调用里连发 20 步，并按页面里量到的移动时长算上限：节流的约定本来就是「每 60ms 至多一次」，不是「总数 < 20」。
    P.js("""() => { window.__mv = []; window.__lv = []; addEventListener('pointermove', () => __mv.push(performance.now()), true);
        const a = api; api = (n, x) => { if (n === 'music_volume_live') __lv.push(performance.now()); return a(n, x); }; }""")
    P.p.mouse.move(t["x"] + t["w"] * .7, y, steps=20)
    P.p.mouse.up()
    wait_until(P.p, lambda: calls(P, "settings_patch"))              # 松手 = 落盘
    quiet(P.p, 200, "松手落盘后不该再补发节流里排着的 live、也不该再落第二次盘")
    assert abs(now(P) - 70) <= 1 and not P.js("() => document.querySelector('.ms-vol').classList.contains('drag')")
    live = calls(P, "music_volume_live")
    mv, lv = P.js("() => [__mv, __lv]")
    gaps = [b - a for a, b in zip(lv, lv[1:])]
    assert len(mv) >= 20 and 1 <= len(lv) <= len(live) and all(g >= 58 for g in gaps), (gaps, len(mv))   # 相邻两次实时调用至少隔 LIVE_MS（60ms；setTimeout 对 performance.now 可能早到 ~1ms，留 2ms 计时粒度）
    if mv[-1] - mv[0] < 60 * (len(mv) - 1) / 2:                     # 移动确实比节流间隔密（满载 runner 上未必）：发出去的一定比移动少
        assert len(live) < len(mv), (len(live), len(mv))
    saves = calls(P, "settings_patch")
    assert len(saves) == 1 and saves[0]["path"] == "general.music_volume" and abs(saves[0]["value"] - .7) <= .011, saves
    # 松手 = 落盘（settings_patch 同时改内存）；之后不再补发 live（不会在落盘之后又来一个节流里排着的旧值）
    order = [n for n, _ in P.calls if n in ("music_volume_live", "settings_patch")]
    assert order[-1] == "settings_patch", order
    assert P.js("() => SET.general.music_volume") == saves[0]["value"]
    P.close()


def test_volume_keyboard_and_wheel(env):
    P = page(env, w=1440, h=900, vol=.5)
    P.js("() => document.querySelector('.ms-vtr').focus()")
    seq = [("End", 100), ("ArrowLeft", 95), ("PageDown", 85), ("ArrowDown", 80), ("ArrowUp", 85), ("PageUp", 95), ("ArrowRight", 100), ("ArrowRight", 100), ("Home", 0)]
    for k, want in seq:
        P.p.keyboard.press(k)
        assert now(P) == want, (k, now(P))
    P.p.keyboard.press("PageUp")
    assert now(P) == 10
    quiet(P.p, 600, "停手 --d-doherty 防抖：连按只落盘一次，等过防抖再数条数")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    saves = calls(P, "settings_patch")
    assert saves and saves[-1]["value"] == .1 and len(saves) == 1, saves
    t = rect(P, ".ms-vtr")
    P.p.mouse.move(t["x"] + t["w"] / 2, t["y"] + t["h"] / 2)
    P.p.mouse.wheel(0, -100)
    P.p.wait_for_timeout(50)
    assert now(P) == 15
    P.p.mouse.wheel(0, 100)
    P.p.mouse.wheel(0, 100)
    P.p.wait_for_timeout(50)
    assert now(P) == 5
    assert P.js("() => [document.querySelector('.ms-vtr').getAttribute('role'), document.querySelector('.ms-vtr').getAttribute('aria-label')]") == ["slider", "本地音乐音量"]
    P.close()


def test_volume_mute_remembers_previous(env):
    P = page(env, w=1440, h=900, vol=.62)
    assert now(P) == 62
    n0 = len(calls(P, "settings_patch"))
    P.p.click(".ms-mute")
    st = "() => [+document.querySelector('.ms-vtr').getAttribute('aria-valuenow'), document.querySelector('.ms-vol').classList.contains('muted'), document.querySelector('.ms-mute').getAttribute('aria-pressed'), document.querySelector('.ms-mute').getAttribute('aria-label')]"
    assert P.js(st) == [0, True, "true", "静音"]                     # review nit 4：名字固定「静音」，状态只看 aria-pressed
    assert last_patch(P, n0)["value"] == 0
    assert P.js("() => localStorage.getItem('music_vol_premute')") == "0.62"
    n0 = len(calls(P, "settings_patch"))
    P.p.click(".ms-mute")
    assert P.js(st) == [62, False, "false", "静音"]
    assert last_patch(P, n0)["value"] == .62
    # 静音后重开窗口：设置里是 0 = 静音；点喇叭恢复到静音前的 62（localStorage 记住的）
    P.p.click(".ms-mute")
    P.p.reload()
    P.p.wait_for_function("() => window.MUSIC && document.querySelectorAll('.card').length > 0")
    P.js("() => { document.getElementById('splash')?.remove(); document.documentElement.classList.remove('boot'); document.querySelector('#wizard')?.remove(); document.querySelectorAll('.modal.on').forEach(m => m.classList.remove('on')); }")
    P.js(PLAY, {})
    assert P.js(st)[:2] == [0, True]
    P.p.click(".ms-mute")
    assert now(P) == 62
    # 音量本来就是 0（拖到底）时点喇叭：恢复到 50
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("Home")
    P.p.click(".ms-mute")
    assert now(P) == 50
    P.close()


def test_volume_syncs_with_settings_both_ways(env):
    P = page(env, w=1440, h=900, vol=.8)
    P.js("() => openSettings('sound')")
    P.p.wait_for_selector("#set-music-vol input")
    P.calls.clear()
    P.js("() => { const r = document.querySelector('#set-music-vol input'); r.value = 30; r.dispatchEvent(new Event('input', {bubbles: true})); }")
    assert now(P) == 30
    wait_until(P.p, lambda: calls(P, "music_volume_live"))
    assert calls(P, "music_volume_live")[-1]["value"] == .3          # 设置页改了：马上生效（设置页自己 600ms 后落盘）
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("End")
    P.p.wait_for_timeout(600)
    assert P.js("() => +document.querySelector('#set-music-vol input').value") == 100
    assert P.js("() => document.querySelector('#set-music-vol .pill').textContent") == "100%"
    P.close()


@pytest.mark.parametrize("theme", THEMES)
def test_volume_popover_below_1100(env, theme):
    """< 1100：音量收成喇叭图标；悬停 / 键盘聚焦时在上方弹出横向轨道（在视口里、不压底栏外），拖动照常。"""
    P = page(env, w=1000, h=700, theme=theme)
    vis = "() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity"
    assert P.js(vis) == 0
    P.p.hover(".ms-mute")
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity > .99")
    pop, bar = rect(P, ".ms-vpop"), rect(P, "#rail")
    assert pop["b"] <= bar["y"] + 6 and pop["r"] <= 1000 and pop["x"] >= 0, (pop, bar)
    t = rect(P, ".ms-vtr")
    P.p.mouse.move(t["x"] + t["w"] * .5, t["y"] + 10)
    P.p.mouse.down()
    P.p.mouse.move(t["x"] + t["w"] * .9, t["y"] + 10, steps=3)
    P.p.mouse.up()
    assert abs(now(P) - 90) <= 1
    P.p.mouse.move(5, 300)
    P.js("() => document.activeElement.blur()")
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity < .01")
    P.js("() => document.querySelector('.ms-mute').focus()")                 # 键盘聚焦喇叭也弹出
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity > .99")
    P.close()


# ---------------- SS 币：四孔纽扣币 ----------------
def test_coin_is_four_hole_button(env):
    P = page(env, w=1440, h=900, play=False)
    r = P.js("""() => { const s = n => { const e = COIN.el(n), svg = e.querySelector('svg');
        return {cls: [...svg.children].map(c => c.getAttribute('class')), evenodd: [...svg.querySelectorAll('[fill-rule=evenodd]')].length,
                holes: (svg.querySelector('.cr').getAttribute('d').match(/a/g) || []).length / 2 - 1, grad: /url\\(/.test(svg.innerHTML), w: +svg.getAttribute('width')}; };
        return {s16: s(16), s28: s(28), cap: document.querySelector('#pt-cap .coin-svg').getAttribute('width')}; }""")
    assert r["s16"] == {"cls": ["cr", "cf", "cl"], "evenodd": 2, "holes": 4, "grad": False, "w": 16}, r["s16"]
    assert r["s28"]["cls"] == ["cr", "cd", "cf", "cl", "cx"] and r["s28"]["holes"] == 4, r["s28"]   # ≥ 28：铣齿边 + 交叉缝线
    assert r["cap"] == "16"                                          # V4.1：顶栏 16px
    P.close()


@pytest.mark.parametrize("theme,face_page,face_hdr", [("", "--gold", "--gold"), ("ink", "--gold", "--gold"), ("blue-white", "--gold-hi", "--bar-gold")])
def test_coin_colours_come_from_tokens(env, theme, face_page, face_hdr):
    """币面 / 币边只用现有 token：页面 = --gold（蓝白浅底 = --gold-hi），顶栏 = --gold（蓝白深蓝岛 = --bar-gold）；币边 = --gold-lo。"""
    P = page(env, w=1440, h=900, theme=theme, play=False)
    r = P.js("""([fp, fh]) => { const tok = n => { const d = document.createElement('i'); d.style.color = `var(${n})`; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; };
        const pg = COIN.el(28); document.querySelector('#groups').append(pg);
        const fill = (root, c) => getComputedStyle(root.querySelector('.' + c)).fill;
        const hd = document.querySelector('#pt-cap');
        return {page: fill(pg, 'cf'), pageRim: fill(pg, 'cr'), hdr: fill(hd, 'cf'), want: [tok(fp), tok('--gold-lo')], wantHdr: tok(fh)}; }""", [face_page, face_hdr])
    assert r["page"] == r["want"][0] and r["pageRim"] == r["want"][1] and r["hdr"] == r["wantHdr"], r
    P.close()


# ---------------- review B-1：配乐音量只有一个保存入口（设置页滑条 ↔ 播放条） ----------------
SET_RNG = "(v) => { const r = document.querySelector('#set-music-vol input'); r.value = v; r.dispatchEvent(new Event('input', {bubbles: true})); }"
SET_VAL = "() => +document.querySelector('#set-music-vol input').value"


def _sound(P):
    P.js("() => openSettings('sound')")
    P.p.wait_for_selector("#set-music-vol input")
    P.p.wait_for_timeout(50)
    P.calls.clear()


def test_volume_settings_then_player_last_write_wins(env):
    """reviewer 复现 1：设置页拉到 30，600ms 内在播放条按 End。原来发出 [1, 0.3]（旧值最后落盘）。现在只发一次，值 = 最后的操作 1。"""
    P = page(env, w=1440, h=900, vol=.8)
    _sound(P)
    P.js(SET_RNG, 30)
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("End")
    quiet(P.p, 1500, "比 FLOW 的 600ms 防抖和 --d-doherty 都长：两边都过了防抖，只该落盘一次")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    saves = [a["value"] for a in calls(P, "settings_patch") if a["path"] == "general.music_volume"]
    assert saves == [1], saves
    assert now(P) == 100 and P.js(SET_VAL) == 100
    assert P.S["general"]["music_volume"] == 1                       # 桩里的"磁盘"
    assert P.js("() => draft.general.music_volume") == 1
    P.close()


def test_volume_player_then_settings_last_write_wins(env):
    """反过来：播放条按 End，400ms 内设置页拉到 30 → 最后落盘的是 30，两边都显示 30。"""
    P = page(env, w=1440, h=900, vol=.8)
    _sound(P)
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("End")
    P.js(SET_RNG, 30)
    quiet(P.p, 1500, "等两边的防抖都过去，看最后落盘的是哪个（不能等到第一条就算）")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    saves = [a["value"] for a in calls(P, "settings_patch") if a["path"] == "general.music_volume"]
    assert saves and saves[-1] == .3, saves
    assert now(P) == 30 and P.js(SET_VAL) == 30 and P.S["general"]["music_volume"] == .3
    P.close()


def test_volume_player_commit_survives_section_switch(env):
    """reviewer 复现 2：设置页开着时在播放条按 Home，切到别的分区再切回「声音」：滑条仍是 0（原来读没更新的 draft，变回 80）。"""
    P = page(env, w=1440, h=900, vol=.8)
    _sound(P)
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("Home")
    P.p.wait_for_timeout(700)
    a = P.js(SET_VAL)
    P.js("() => { curSec = 'general'; renderSettings(); curSec = 'sound'; renderSettings(); }")
    assert a == 0 and P.js(SET_VAL) == 0
    quiet(P.p, 800, "设置页自己的自动保存（600ms 防抖）也不会再用旧值覆盖")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    saves = [a["value"] for a in calls(P, "settings_patch") if a["path"] == "general.music_volume"]
    assert saves == [0], saves
    P.close()


# ---------------- review S-4：还没落盘的实时音量在关窗口时交出去 ----------------
def test_volume_pending_is_taken_on_close(env):
    """按键后 --d-doherty 内 / 拖动中关窗口：FLOW.takePending()（pywebview closing → app._pull_ui_pending，以及 pagehide 的 beacon）带上当前音量。"""
    P = page(env, w=1440, h=900, vol=.5)
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("ArrowRight")
    assert P.js("() => FLOW.takePending()") == [["general.music_volume", .55]]
    assert P.js("() => FLOW.takePending()") == []                    # 交出去就算存了：不重复
    quiet(P.p, 600, "过了 --d-doherty：原来排着的那次落盘不该再发")
    assert not calls(P, "settings_patch")                            # 原来排着的那次落盘也撤掉了
    t = rect(P, ".ms-vtr")
    P.p.mouse.move(t["x"] + t["w"] * .2, t["y"] + 10)
    P.p.mouse.down()
    P.p.mouse.move(t["x"] + t["w"] * .3, t["y"] + 10)
    taken = P.js("() => FLOW.takePending()")                         # 拖到一半
    assert len(taken) == 1 and taken[0][0] == "general.music_volume" and abs(taken[0][1] - .3) <= .011, taken
    P.p.mouse.up()
    P.close()


# ---------------- 2.4.1 PR B：外接播放器时，播放条滑块调「播放器音量」（general.music_volume_ext） ----------------
EXT_ON = "() => MUSIC.onState({playing: 'lobby', track: 'X', bpm: 118, pos: 40, dur: 192, game: true, external: true})"
EXT_OFF = "() => MUSIC.onState({playing: 'lobby', track: 'X', bpm: 118, pos: 40, dur: 192, game: true, external: false})"


def test_external_player_volume_is_live(env):
    """外接播放器 = 滑块照常可用，调的是 general.music_volume_ext（老设置里没有这个键 → 100% = 不动播放器）。
    名字换成「外部播放器音量」，看得见的小字「外部播放器」；拖动 / 按键发 music_volume_live 带 key；落盘写 general.music_volume_ext；内置音量和设置页滑条都不动。没有说明行。"""
    P = page(env, w=1440, h=900, ext=True, vol=.5)
    r = P.js("""() => { const v = document.querySelector('.ms-vol'), t = document.querySelector('.ms-vtr');
        return [v.classList.contains('dis'), t.tabIndex, t.getAttribute('aria-disabled'), t.getAttribute('aria-label'), !!document.querySelector('.ms-vnote, .ms-vlink'),
                getComputedStyle(t).pointerEvents]; }""")
    assert r == [False, 0, None, "外部播放器音量", False, "auto"], r
    assert now(P) == 100 and P.js("() => document.querySelector('.ms-vcap').innerText.trim()") == "外部播放器"
    P.calls.clear()
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("PageDown")
    P.p.keyboard.press("ArrowDown")
    assert now(P) == 85
    quiet(P.p, 600, "--d-doherty 防抖：连按只落盘一次，等过防抖再数条数")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    live = calls(P, "music_volume_live")
    assert live and all(a["key"] == "music_volume_ext" for a in live) and live[-1]["value"] == .85, live
    saves = calls(P, "settings_patch")
    assert [(a["path"], a["value"]) for a in saves] == [("general.music_volume_ext", .85)], saves
    assert P.js("() => [SET.general.music_volume, SET.general.music_volume_ext, MUSIC.volValue()]") == [.5, .85, .5]
    t = rect(P, ".ms-vtr")
    n0 = len(calls(P, "settings_patch"))
    P.p.mouse.click(t["x"] + t["w"] * .4, t["y"] + t["h"] / 2)
    assert abs(now(P) - 40) <= 1
    assert last_patch(P, n0) == {"path": "general.music_volume_ext", "value": .4}
    # 换回内置：滑块回到内置的 50，名字也换回
    P.js(EXT_OFF)
    assert now(P) == 50 and P.js("() => [document.querySelector('.ms-vtr').getAttribute('aria-label'), document.querySelector('.ms-vcap').innerText.trim()]") == ["本地音乐音量", "本地音乐"]
    P.js(EXT_ON)
    assert abs(now(P) - 40) <= 1
    P.close()


def test_external_player_volume_reads_saved_value(env):
    """设置里已经存了 music_volume_ext：外接播放器时滑块从它开始。"""
    P = page(env, w=1440, h=900, play=False, vol=.5)
    P.js("() => { SET.general.music_volume_ext = .35; }")
    P.js(EXT_ON)
    P.p.wait_for_function("() => document.querySelector('#mstrip').classList.contains('on')")
    assert now(P) == 35
    P.close()


def test_switching_player_commits_old_channel_first(env):
    """按完键 --d-doherty 内换成内置播放器：外接那个值照常存进自己的键（不串到 music_volume）；拖动中换 = 当松手。"""
    P = page(env, w=1440, h=900, ext=True, vol=.5)
    P.calls.clear()
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("Home")
    P.js(EXT_OFF)
    quiet(P.p, 700, "过了 --d-doherty：外接的值只存一次、不串到 music_volume")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    saves = [(a["path"], a["value"]) for a in calls(P, "settings_patch")]
    assert saves == [("general.music_volume_ext", 0)], saves
    assert now(P) == 50
    P.calls.clear()
    t = rect(P, ".ms-vtr")
    P.p.mouse.move(t["x"] + t["w"] * .2, t["y"] + 10)
    P.p.mouse.down()
    P.p.mouse.move(t["x"] + t["w"] * .3, t["y"] + 10)
    P.js(EXT_ON)
    assert not P.js("() => document.querySelector('.ms-vol').classList.contains('drag')")
    P.p.mouse.move(t["x"] + t["w"] * .9, t["y"] + 10)                 # 已经不在拖了：不改外接的值
    P.p.mouse.up()
    wait_until(P.p, lambda: calls(P, "settings_patch"))              # 换通道那一刻当松手落盘
    saves = [(a["path"], round(a["value"], 2)) for a in calls(P, "settings_patch")]
    assert saves == [("general.music_volume", .3)], saves
    assert now(P) == 0
    P.close()


def test_external_player_settings_slider_stays_internal(env):
    """外接播放器时在 设置 › 声音 拉「本地音乐音量」：改的是 music_volume（本地音效也跟它），播放条上的播放器音量不跟着跳。"""
    P = page(env, w=1440, h=900, ext=True, vol=.8)
    _sound(P)
    P.js(SET_RNG, 30)
    assert now(P) == 100
    quiet(P.p, 1500, "等设置页 600ms 防抖和 --d-doherty 都过去：只落盘一次")
    wait_until(P.p, lambda: calls(P, "settings_patch"))
    live = calls(P, "music_volume_live")
    assert live and live[-1] == {"value": .3, "key": "music_volume"}, live
    saves = [(a["path"], a["value"]) for a in calls(P, "settings_patch")]
    assert saves == [("general.music_volume", .3)], saves
    P.close()


def test_external_player_mute_and_take_pending(env):
    """静音记忆分开存（music_vol_ext_premute）；关窗口时两个键还没落盘的值都交出去。"""
    P = page(env, w=1440, h=900, ext=True, vol=.5)
    n0 = len(calls(P, "settings_patch"))
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("ArrowLeft")
    P.p.click(".ms-mute")
    assert now(P) == 0 and P.js("() => [localStorage.getItem('music_vol_ext_premute'), localStorage.getItem('music_vol_premute')]") == ["0.95", None]
    # 基数取在按键之前：按键那次（--d-doherty 内）若被静音一起交出去，会多一条 .95；要的是最后落盘的是 0
    want = {"path": "general.music_volume_ext", "value": 0}
    wait_until(P.p, lambda: calls(P, "settings_patch")[n0:] and calls(P, "settings_patch")[-1] == want)
    assert last_patch(P, n0) == want
    P.p.click(".ms-mute")
    assert now(P) == 95
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("ArrowLeft")
    P.js(EXT_OFF)                                                   # 换通道会先存外接的 → 交出来的只剩内置的
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("ArrowRight")
    assert P.js("() => FLOW.takePending()") == [["general.music_volume", .55]]
    P.js(EXT_ON)
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("ArrowLeft")
    assert P.js("() => FLOW.takePending()") == [["general.music_volume_ext", .85]]
    P.close()


@pytest.mark.parametrize("w,h", [(1000, 700)])
def test_external_player_volume_popover_below_1100(env, w, h):
    """< 1100：外接播放器时喇叭弹层里就是轨道（不再只放说明），拖动照常，写外接的键。"""
    P = page(env, w=w, h=h, ext=True)
    P.p.hover(".ms-mute")
    P.p.wait_for_function(VPOP + " > .99")
    t = rect(P, ".ms-vtr")
    assert t["w"] > 40
    n0 = len(calls(P, "settings_patch"))                            # 基数在悬停移动之前取（移动本身不落盘）
    P.p.mouse.move(t["x"] + t["w"] * .5, t["y"] + 10)
    P.p.mouse.down()
    P.p.mouse.move(t["x"] + t["w"] * .6, t["y"] + 10, steps=3)
    P.p.mouse.up()
    assert abs(now(P) - 60) <= 1
    assert last_patch(P, n0)["path"] == "general.music_volume_ext"
    P.close()


# ---------------- < 1100 音量弹层：桥不挡按钮、Esc、拖完移开 ----------------
def test_volume_bridge_does_not_block_buttons(env):
    """QA M1：弹层开着时，「本局」和管理场景按钮的上半截点得到（桥只在喇叭正上方那一列）；从喇叭往上移到弹层，弹层不关。"""
    P = page(env, w=960, h=680, game=True)
    m = rect(P, ".ms-mute")
    P.p.mouse.move(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity > .99")
    hit = P.js("""() => ['.ms-gbtn', '.ms-mg'].map(s => { const r = document.querySelector(s).getBoundingClientRect();
        return [3, 8, 14].map(dy => { const e = document.elementFromPoint(r.left + r.width / 2, r.top + dy); return !!e && !!e.closest(s); }); })""")
    assert hit == [[True] * 3, [True] * 3], hit
    t = rect(P, ".ms-vtr")
    x0, y0 = m["x"] + m["w"] / 2, m["y"] + m["h"] / 2
    for tx in (t["x"] + t["w"] * .9, t["x"] + t["w"] * .5):          # 喇叭 → 弹层（几乎竖直、斜着到中间）：一路悬停不断
        P.p.mouse.move(x0, y0)
        for i in range(1, 13):
            P.p.mouse.move(x0 + (tx - x0) * i / 12, y0 + (t["y"] + 10 - y0) * i / 12)
            assert P.js("() => document.querySelector('.ms-vol').matches(':hover')"), (tx, i)
    P.close()
    # 斜着去最左端（full 档）：路上会擦过桥外一点点，但弹层收起前有 --d-fast 的余量（visibility 延后），正常速度移过去仍然点得到
    P = page(env, w=960, h=680, game=True, motion="full")
    P.p.mouse.move(x0, y0)
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity > .99")
    P.p.mouse.move(t["x"] + 6, t["y"] + 10, steps=6)
    P.p.mouse.click(t["x"] + 6, t["y"] + 10)
    assert now(P) <= 5
    P.p.mouse.move(x0, y0)
    g = rect(P, ".ms-gbtn")
    P.p.mouse.move(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)
    P.p.mouse.click(g["x"] + g["w"] / 2, g["y"] + 4)                 # 从喇叭直接去点「本局」的上沿
    assert P.js("() => document.querySelector('#mstrip').classList.contains('gopen')")
    P.close()


VPOP = "() => +getComputedStyle(document.querySelector('.ms-vpop')).opacity"
VSHOWN = "() => getComputedStyle(document.querySelector('.ms-vpop')).visibility === 'visible'"


def _speaker_open(P):
    m = rect(P, ".ms-mute")
    x0, y0 = m["x"] + m["w"] / 2, m["y"] + m["h"] / 2
    P.p.mouse.move(x0, y0)
    P.p.wait_for_function(VPOP + " > .99")
    return x0, y0


@pytest.mark.parametrize("motion", ["off", "lite", "full"])
def test_volume_popover_shallow_diagonal_keeps_open(env, motion):
    """B1 已知限制（PR B2 修）：从喇叭沿很浅的斜线去弹层最左端，路上会走出喇叭那一列的桥；
    原来只有 full 靠 visibility 晚收撑过去，off / lite 立刻收起、点不到轨道。现在靠指针三角区（离开点 + 弹层的凸包）保持打开，三档一样。
    每一步都断言弹层可见；最后点最左端，音量到 ≤ 5。"""
    P = page(env, w=960, h=680, game=True, motion=motion)
    x0, y0 = _speaker_open(P)
    t = rect(P, ".ms-vtr")
    tx, ty = t["x"] + 4, t["y"] + 10
    left = False
    for i in range(1, 17):
        P.p.mouse.move(x0 + (tx - x0) * i / 16, y0 + (ty - y0) * i / 16)
        left = left or not P.js("() => document.querySelector('.ms-vol').matches(':hover')")
        assert P.js(VSHOWN), (motion, i)
    assert left, "路径没有走出桥：这条测试没测到三角区"
    P.p.mouse.click(tx, ty)
    assert now(P) <= 5, now(P)
    P.close()


@pytest.mark.parametrize("motion", ["off", "lite", "full"])
def test_volume_popover_hold_ends_off_course_or_stalled(env, motion):
    """三角区只认"正朝弹层走"：① 从喇叭水平往左去「本局」= 走出凸包 → 弹层收起，「本局」上沿照常点得到（没有新的热区挡按钮）；
    ② 在三角区里停住超过 --d-slow → 收起；③ 三角区里按到别处（管理场景）→ 收起，点击照常落到按钮上。"""
    P = page(env, w=960, h=680, game=True, motion=motion)
    x0, y0 = _speaker_open(P)
    g = rect(P, ".ms-gbtn")
    P.p.mouse.move(g["x"] + g["w"] / 2, y0, steps=6)
    P.p.wait_for_function("() => !document.querySelector('.ms-vol').classList.contains('vhold')", timeout=500)
    P.p.wait_for_function("() => getComputedStyle(document.querySelector('.ms-vpop')).visibility === 'hidden'")
    P.p.mouse.click(g["x"] + g["w"] / 2, g["y"] + 3)
    assert P.js("() => document.querySelector('#mstrip').classList.contains('gopen')")
    P.p.keyboard.press("Escape")
    # ② 停住
    x0, y0 = _speaker_open(P)
    t = rect(P, ".ms-vtr")
    tx, ty = t["x"] + 4, t["y"] + 10
    P.p.mouse.move(x0 + (tx - x0) * .35, y0 + (ty - y0) * .35, steps=5)
    assert P.js("() => document.querySelector('.ms-vol').classList.contains('vhold')")
    slow = P.js("() => MO.D.slow")
    P.p.wait_for_timeout(slow + 120)
    assert P.js("() => !document.querySelector('.ms-vol').classList.contains('vhold')")
    P.p.wait_for_function("() => getComputedStyle(document.querySelector('.ms-vpop')).visibility === 'hidden'")
    # ③ 三角区里按下别的按钮
    P.p.mouse.move(5, 300)
    x0, y0 = _speaker_open(P)
    P.p.mouse.move(x0 + (tx - x0) * .35, y0 + (ty - y0) * .35, steps=5)
    assert P.js("() => document.querySelector('.ms-vol').classList.contains('vhold')")
    got = P.js("""() => { window.__mg = 0; const b = document.querySelector('.ms-mg'); b.addEventListener('click', () => window.__mg++, {once: true, capture: true}); return 1; }""")
    mg = rect(P, ".ms-mg")
    P.p.mouse.click(mg["x"] + mg["w"] / 2, mg["y"] + 3)
    assert got and P.js("() => window.__mg") == 1
    assert P.js("() => !document.querySelector('.ms-vol').classList.contains('vhold')")
    P.close()


def test_volume_popover_hold_esc_and_focus_case(env):
    """三角区里按 Esc：弹层收起、hold 结束；点过轨道（焦点在轨道上）再朝外斜着走开：一走出凸包就收起，焦点交给喇叭。"""
    P = page(env, w=960, h=680, game=True)
    x0, y0 = _speaker_open(P)
    t = rect(P, ".ms-vtr")
    tx, ty = t["x"] + 4, t["y"] + 10
    P.p.mouse.move(x0 + (tx - x0) * .35, y0 + (ty - y0) * .35, steps=5)
    assert P.js("() => document.querySelector('.ms-vol').classList.contains('vhold')")
    P.p.keyboard.press("Escape")
    assert P.js("() => !document.querySelector('.ms-vol').classList.contains('vhold')")
    assert not P.js(VSHOWN)
    P.p.mouse.move(5, 300)
    x0, y0 = _speaker_open(P)
    P.p.mouse.click(t["x"] + t["w"] * .5, t["y"] + 10)                # 轨道拿到焦点
    assert P.js("() => document.activeElement.classList.contains('ms-vtr')")
    P.p.mouse.move(t["x"] - 60, t["y"] + 10, steps=4)                 # 从弹层左边出去、继续往左 = 离开凸包
    P.p.wait_for_function("() => getComputedStyle(document.querySelector('.ms-vpop')).visibility === 'hidden'")
    assert P.js("() => document.activeElement.className") == "ms-mute"
    P.close()


@pytest.mark.parametrize("motion", ["off", "full"])
def test_volume_popover_hold_needs_progress_toward_popover(env, motion):
    """CHECK-1（review 建议 2）：三角区还要看方向。① 在三角区里朝弹层走一段再往回（离弹层变远）→ 立刻收起；
    ② 在三角区里来回晃（离弹层不再变近）→ 计时器不续，最多 --d-slow 后收起，不会一直开着；
    ③ 悬停区不挡按钮：hold 期间「本局」和管理场景的命中测试仍是按钮本身。"""
    P = page(env, w=960, h=680, game=True, motion=motion)
    slow = P.js("() => MO.D.slow")
    x0, y0 = _speaker_open(P)
    t = rect(P, ".ms-vtr")
    tx, ty = t["x"] + 4, t["y"] + 10
    pt = lambda k: (x0 + (tx - x0) * k, y0 + (ty - y0) * k)
    P.p.mouse.move(*pt(.45), steps=6)
    assert P.js("() => document.querySelector('.ms-vol').classList.contains('vhold')")
    for name in (".ms-gbtn", ".ms-mg"):                                  # ③
        g = rect(P, name)
        assert P.js(f"() => document.elementFromPoint({g['x'] + g['w'] / 2}, {g['y'] + 3}).closest('{name}') !== null"), name
    P.p.mouse.move(*pt(.25), steps=3)                                     # ① 往回走
    P.p.wait_for_function("() => !document.querySelector('.ms-vol').classList.contains('vhold')", timeout=300)
    P.p.wait_for_function("() => getComputedStyle(document.querySelector('.ms-vpop')).visibility === 'hidden'")
    # ② 来回晃：每 40ms 一下，在 0.30 ↔ 0.34 之间往返（凸包内），持续 3 × --d-slow
    P.p.mouse.move(5, 300)
    x0, y0 = _speaker_open(P)
    P.p.mouse.move(*pt(.34), steps=4)
    assert P.js("() => document.querySelector('.ms-vol').classList.contains('vhold')")
    t0 = P.js("() => performance.now()")
    closed_at = None
    for i in range(int(3 * slow / 40)):
        a, b = pt(.32 + (.02 if i % 2 else -.02))
        P.p.mouse.move(a + (3 if i % 2 else -3), b)                      # 横着、前后小幅晃
        P.p.wait_for_timeout(40)
        if not P.js("() => document.querySelector('.ms-vol').classList.contains('vhold')"):
            closed_at = P.js("() => performance.now()") - t0
            break
    assert closed_at is not None and closed_at <= slow + 250, closed_at
    P.close()


def test_volume_popover_hold_through_left_edge_still_works_after_direction_rule(env):
    """方向判断不误伤正常路线：从喇叭直接、慢速（每步 60ms）走到弹层左端，全程保持打开。"""
    P = page(env, w=960, h=680, game=True, motion="off")
    x0, y0 = _speaker_open(P)
    t = rect(P, ".ms-vtr")
    tx, ty = t["x"] + 4, t["y"] + 10
    for i in range(1, 21):
        P.p.mouse.move(x0 + (tx - x0) * i / 20, y0 + (ty - y0) * i / 20)
        P.p.wait_for_timeout(60)
        assert P.js(VSHOWN), i
    P.close()


def test_volume_popover_esc_and_leave(env):
    """QA M4 / review nit 6（WCAG 1.4.13）：Esc 关掉音量弹层（焦点留在喇叭）；离开再 Tab 回来重新弹出；鼠标拖完在外面松开，弹层收起、焦点交给喇叭。"""
    P = page(env, w=960, h=680)
    P.js("() => document.querySelector('.ms-mute').focus()")
    P.p.wait_for_function(VPOP + " > .99")
    P.p.keyboard.press("Escape")
    P.p.wait_for_function(VPOP + " < .01")
    assert P.js("() => document.activeElement.classList.contains('ms-mute')")
    P.p.keyboard.press("Tab")                                        # 焦点还在音量里：不自己重新弹出来……
    P.p.keyboard.press("Shift+Tab")
    P.p.keyboard.press("Shift+Tab")                                  # ……离开再回来（Tab 进来）才重新弹出
    P.p.keyboard.press("Tab")
    P.p.wait_for_function(VPOP + " > .99")
    # 鼠标：悬停喇叭 → 弹层 → 拖动 → 在弹层外松开 → 收起，焦点仍在轨道上
    P.js("() => document.activeElement.blur()")
    m = rect(P, ".ms-mute")
    P.p.mouse.move(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)
    P.p.wait_for_function(VPOP + " > .99")
    t = rect(P, ".ms-vtr")
    P.p.mouse.move(t["x"] + t["w"] * .5, t["y"] + 10, steps=4)
    P.p.mouse.down()
    P.p.mouse.move(t["x"] + t["w"] * .8, t["y"] + 10, steps=2)
    P.p.mouse.move(t["x"] + t["w"] * .8, 200, steps=3)              # 竖直移出弹层（音量不变）
    P.p.mouse.up()
    P.p.wait_for_function(VPOP + " < .01")
    assert P.js("() => document.activeElement.className") == "ms-mute"     # 焦点交给喇叭（轨道藏起来了），不掉回 <body>
    assert abs(now(P) - 80) <= 1
    P.close()


def test_volume_popover_click_then_leave_closes(env):
    """QA M4：点一下轨道（不拖）再把鼠标移走：轨道有焦点，但弹层不该一直挂着。"""
    P = page(env, w=960, h=680)
    m = rect(P, ".ms-mute")
    P.p.mouse.move(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)
    P.p.wait_for_function(VPOP + " > .99")
    t = rect(P, ".ms-vtr")
    P.p.mouse.move(t["x"] + t["w"] * .4, t["y"] + 10, steps=4)
    P.p.mouse.down()
    P.p.mouse.up()
    P.p.mouse.move(200, 200, steps=3)
    P.p.wait_for_function(VPOP + " < .01")
    P.close()


def test_esc_not_swallowed_under_modal(env):
    """review nit 6：模态框盖在上面时，Esc 归模态框——「本局」弹层 / 音量弹层的捕获监听不拦。"""
    P = page(env, w=960, h=680, game=True)
    P.p.click(".ms-gbtn")
    P.js("() => { window.__esc = 0; document.addEventListener('keydown', e => { if (e.key === 'Escape') window.__esc++; }); document.querySelector('#diag').classList.add('on'); }")
    P.p.keyboard.press("Escape")
    assert P.js("() => window.__esc") == 1
    P.js("() => document.querySelector('#diag').classList.remove('on')")
    P.p.keyboard.press("Escape")                                     # 模态框关了：Esc 关「本局」弹层，不再往下传
    assert P.js("() => [window.__esc, document.querySelector('#mstrip').classList.contains('gopen')]") == [1, False]
    P.close()


def test_focus_moves_when_control_hidden_on_widen(env):
    """QA M5：960 时焦点在「本局」，窗口拉到 1280（按钮隐藏）→ 焦点交给右栏里的本局时间轴，不掉回 <body>。音量同理。"""
    P = page(env, w=960, h=680, game=True)
    P.js("() => document.querySelector('.ms-gbtn').focus()")
    P.p.set_viewport_size({"width": 1280, "height": 800})
    P.p.wait_for_timeout(150)
    a = P.js("() => [document.activeElement.id, document.activeElement.getClientRects().length > 0]")
    assert a == ["ms-game", True], a
    P.close()


def test_manage_icon_has_visible_label_below_1100(env):
    """QA L3：< 1100 管理场景收成图标：名字是 aria-label，悬停 / 键盘聚焦时上方显示同一句名字（不只靠 title）。"""
    P = page(env, w=960, h=680)
    assert P.js("() => document.querySelector('.ms-mg').getAttribute('aria-label')") == "管理场景"
    lab = "() => { const s = document.querySelector('.ms-mg span'), r = s.getBoundingClientRect(); return [+getComputedStyle(s).opacity, s.textContent, r.left >= 0 && r.right <= innerWidth && r.top >= 0]; }"
    assert P.js(lab)[0] == 0
    P.p.hover(".ms-mg")
    P.p.wait_for_function("() => +getComputedStyle(document.querySelector('.ms-mg span')).opacity > .99")
    assert P.js(lab) == [1, "管理场景", True]
    P.close()


# ---------------- review S-2：蓝白深蓝顶栏里币边对比度 ≥ 3:1（不加 token） ----------------
def _lum(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    r, g, b = c
    return .2126 * ch(r) + .7152 * ch(g) + .0722 * ch(b)


def _cr(a, b):
    la, lb = sorted([_lum(a), _lum(b)])
    return (lb + .05) / (la + .05)


def test_header_coin_rim_contrast_blue_white(env):
    P = page(env, w=1440, h=900, theme="blue-white", play=False)
    r = P.js("""() => { const rgb = s => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = s; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); };
        const cap = document.querySelector('#pt-cap');
        return {rim: rgb(getComputedStyle(cap.querySelector('.cr')).fill), lip: rgb(getComputedStyle(cap.querySelector('.cl')).stroke),
                hdr: rgb(getComputedStyle(document.querySelector('header')).getPropertyValue('--bar-surface-1').trim()),
                capbg: rgb(getComputedStyle(document.querySelector('header')).getPropertyValue('--bar-surface-3').trim())}; }""")
    assert r["rim"] == r["lip"]
    assert _cr(r["rim"], r["hdr"]) >= 3 and _cr(r["rim"], r["capbg"]) >= 3, (r, _cr(r["rim"], r["hdr"]), _cr(r["rim"], r["capbg"]))
    P.close()


# ---------------- QA M3：页签下划线真的在滑 ----------------
def test_header_ink_slides_mid_transition(env):
    """full：切页后下划线是一段 transform 过渡；切页同一两帧里的 ResizeObserver / i18n 回调不能把它 transition:none 掉（原来 30ms 起就已在终点）。
    暂停过渡、等几帧让那些回调都跑完，过渡仍在；推到一半时位置在两个页签之间。"""
    P = page(env, w=1440, h=900, play=False, motion="full")
    x0 = P.js("() => document.querySelector('.hdr-tab[data-to=music]').offsetLeft")
    x1 = P.js("() => document.querySelector('.hdr-tab[data-to=party]').offsetLeft")
    P.js("() => { document.querySelector('.hdr-tab[data-to=party]').click(); window.__ink = document.querySelector('.hdr-ink').getAnimations(); window.__ink.forEach(a => a.pause()); }")
    P.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 60)))))")
    r = P.js("""() => { const ink = document.querySelector('.hdr-ink'), a = ink.getAnimations();
        if (!a.length) return {n: 0};
        const d = a[0].effect.getComputedTiming().duration; a[0].currentTime = d / 2;
        return {n: a.length, same: a[0] === window.__ink[0], x: new DOMMatrix(getComputedStyle(ink).transform).e}; }""")
    assert r["n"] == 1 and r["same"], r
    assert min(x0, x1) + 5 < r["x"] < max(x0, x1) - 5, (r, x0, x1)
    P.close()


# ---------------- QA M2：空闲说明和主角条的字不同时看得清 ----------------
OPS = """() => { const vis = e => { const cs = getComputedStyle(e); return cs.visibility === 'hidden' || cs.display === 'none' ? 0 : +cs.opacity; };
  const s = document.querySelector('#mstrip'); return [vis(document.querySelector('#rail-idle')), s.hidden ? 0 : vis(s.querySelector('.ms-in'))]; }"""


def _frames(P, n=30):
    out = []
    for _ in range(n):
        out.append(P.js(OPS))
        P.adv(16, 16)
    return out


def test_rail_texts_never_doubled_full(env):
    """full：开始播放 / 停止 / 再播放，逐 16ms 帧取空闲说明与主角条的透明度：
    两者从不同时 > .5（不出现两段都看得清的字）；进场的规则是"先退后进"，所以两者之和 ≤ 1.05。首帧（加载后第一次状态）两者都直接跳到终态。"""
    P = page(env, w=1440, h=900, play=False, motion="full")
    P.js("() => { window.__moManual = true; }")
    P.js("() => { MUSIC.onState({playing: 'lobby', track: 'Welcome', bpm: 118, pos: 40, dur: 192, game: true}); document.getAnimations().forEach(a => a.pause()); }")
    first = P.js(OPS)
    assert first == [0, 1], first                                    # 首帧：空闲说明不在已出现的主角条下面再淡出
    seqs = {}
    P.js("() => { MUSIC.onState({playing: ''}); document.getAnimations().forEach(a => a.pause()); }")
    seqs["stop"] = _frames(P, 48)                                   # 空闲说明现在晚 --d-enter-page-delay 才进，多取几帧
    assert [round(x, 3) for x in seqs["stop"][-1]] == [1, 0], seqs["stop"][-1]
    P.js("() => { MUSIC.onState({playing: 'lobby', track: 'Welcome', bpm: 118, pos: 40, dur: 192, game: true}); document.getAnimations().forEach(a => a.pause()); }")
    seqs["start"] = _frames(P, 40)
    assert seqs["start"][-1] == [0, 1], seqs["start"][-1]
    for k, fr in seqs.items():
        assert not any(a > .5 and b > .5 for a, b in fr), (k, fr)
        assert all(a + b <= 1.05 for a, b in fr), (k, fr)
    # 进比出慢、先退后进：主角条第一次 > .05 时，空闲说明已经 < .1
    st = seqs["start"]
    i = next(i for i, (a, b) in enumerate(st) if b > .05)
    assert st[i][0] < .1, st
    # 反方向（停止，复核 RECHECK-1）：空闲说明第一次 > .05 时，主角条已经 < .5（进入等退出走完一半以上再开始）
    sp = seqs["stop"]
    i = next(i for i, (a, b) in enumerate(sp) if a > .05)
    assert sp[i][1] < .5, sp
    P.close()


def test_rail_texts_lite_exit_before_enter(env):
    """lite 档（复核 RECHECK-1 建议）：两个方向也先退后进——进来的那段第一次 > .05 时，退出的那段已经 < .5。"""
    P = page(env, w=1440, h=900, play=False, motion="lite")
    P.js("() => { window.__moManual = true; }")
    PLAY = "() => { MUSIC.onState({playing: 'lobby', track: 'Welcome', bpm: 118, pos: 40, dur: 192, game: true}); document.getAnimations().forEach(a => a.pause()); }"
    P.js(PLAY)
    P.js("() => { MUSIC.onState({playing: ''}); document.getAnimations().forEach(a => a.pause()); }")
    sp = _frames(P, 30)
    assert [round(x, 3) for x in sp[-1]] == [1, 0], sp[-1]
    i = next(i for i, (a, b) in enumerate(sp) if a > .05)
    assert sp[i][1] < .5, sp
    P.js(PLAY)
    st = _frames(P, 30)
    assert [round(x, 3) for x in st[-1]] == [0, 1], st[-1]
    i = next(i for i, (a, b) in enumerate(st) if b > .05)
    assert st[i][0] < .5, st
    assert not any(a > .5 and b > .5 for a, b in sp + st)
    P.close()

def test_settings_slider_shows_saved_volume_before_anything_played(env):
    """设置页的配乐音量显示 MUSIC 的值：从没放过歌时（播放条还没同步过）也要是盘上的值，不是默认 80。"""
    P = page(env, w=1440, h=900, vol=.3, play=False)
    P.js("() => openSettings('sound')")
    P.p.wait_for_selector("#set-music-vol input")
    assert P.js(SET_VAL) == 30
    P.close()


CAPS = {"zh": ("本地音乐", "外部播放器"), "en": ("Local music", "External player"), "es": ("Música local", "Reproductor externo"),
        "ja": ("ローカル音楽", "外部プレーヤー"), "ko": ("로컬 음악", "외부 플레이어")}


@pytest.mark.parametrize("lang", list(CAPS))
@pytest.mark.parametrize("w", [1100, 1440])
def test_volume_caption_tells_which_volume(env, lang, w):
    """2.4.1：音量行有一行看得见的小字说明调的是哪个（本地音乐 / 外部播放器），5 种语言不折行、不挤掉轨道；
    读屏名字：内置 = 设置页同一个「本地音乐音量」(music_vol)，外接 = vol_label_ext；两者不同。"""
    P = page(env, w=w, h=900, lang=lang)
    q = """() => { const c = document.querySelector('.ms-vcap'), k = document.querySelector('.ms-vtr'), r = c.getBoundingClientRect(), tr_ = k.getBoundingClientRect(), v = document.querySelector('.ms-vol').getBoundingClientRect();
        return [[...c.children].find(x => getComputedStyle(x).visibility === 'visible').textContent, k.getAttribute('aria-label'), r.height < 22, tr_.width >= 120, r.right <= tr_.left, v.right <= innerWidth, t('music_vol'), t('vol_label_ext')]; }"""
    a = P.js(q)
    lx = P.js("() => document.querySelector('.ms-vtr').getBoundingClientRect().left")
    assert a[0] == CAPS[lang][0] and a[1] == a[6] and all(a[2:6]), a
    P.js(EXT_ON)
    b = P.js(q)
    assert b[0] == CAPS[lang][1] and b[1] == b[7] and b[1] != a[1] and all(b[2:6]), b
    assert P.js("() => document.querySelector('.ms-vtr').getBoundingClientRect().left") == lx, "换播放器时轨道起点不该跳"
    P.close()


def test_mute_button_describes_which_volume(env):
    """审查 PR B nit 9：喇叭名字固定「静音」，aria-describedby 说它管哪个音量（外接时 = 外部播放器音量）。"""
    P = page(env, w=1440, h=900)
    d = "() => { const m = document.querySelector('.ms-mute'); return [m.getAttribute('aria-label'), document.getElementById(m.getAttribute('aria-describedby')).textContent]; }"
    assert P.js(d) == ["静音", "本地音乐音量"]
    P.js(EXT_ON)
    assert P.js(d) == ["静音", "外部播放器音量"]
    P.close()
