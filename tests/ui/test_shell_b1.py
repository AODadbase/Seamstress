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


@pytest.mark.parametrize("w,want", [(1280, 396), (1600, 440), (1920, 440)])
def test_party_right_column_matches_rail(env, w, want):
    P = page(env, w=w, h=900, play=False)
    P.js("() => NAV.go('party', 'key')")
    P.p.wait_for_timeout(300)
    side = P.js("() => { const e = document.querySelector('.pt-side'); return e ? e.getBoundingClientRect().width : null; }")
    assert side is not None and abs(side - want) < .5, side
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
    assert abs(ink[0] - tab["x"]) < 1 and abs(ink[1] - tab["w"]) < 1, (ink, tab)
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
    for i in range(1, 21):                                          # 20 次移动挤在一起：实时接口节流到每 60ms 至多一次
        P.p.mouse.move(t["x"] + t["w"] * (.3 + .02 * i), y)
    P.p.mouse.up()
    P.p.wait_for_timeout(200)
    assert abs(now(P) - 70) <= 1 and not P.js("() => document.querySelector('.ms-vol').classList.contains('drag')")
    live = calls(P, "music_volume_live")
    assert 1 <= len(live) < 20 and abs(live[-1]["value"] - .7) <= .011, live
    saves = calls(P, "settings_patch")
    assert len(saves) == 1 and saves[0]["path"] == "general.music_volume" and abs(saves[0]["value"] - .7) <= .011, saves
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
    P.p.wait_for_timeout(600)                                       # 停手 --d-doherty 后落盘一次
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
    assert P.js("() => [document.querySelector('.ms-vtr').getAttribute('role'), document.querySelector('.ms-vtr').getAttribute('aria-label')]") == ["slider", "配乐音量"]
    P.close()


def test_volume_mute_remembers_previous(env):
    P = page(env, w=1440, h=900, vol=.62)
    assert now(P) == 62
    P.p.click(".ms-mute")
    st = "() => [+document.querySelector('.ms-vtr').getAttribute('aria-valuenow'), document.querySelector('.ms-vol').classList.contains('muted'), document.querySelector('.ms-mute').getAttribute('aria-pressed'), document.querySelector('.ms-mute').getAttribute('aria-label')]"
    assert P.js(st) == [0, True, "true", "取消静音"]
    assert calls(P, "settings_patch")[-1]["value"] == 0
    assert P.js("() => localStorage.getItem('music_vol_premute')") == "0.62"
    P.p.click(".ms-mute")
    assert P.js(st) == [62, False, "false", "静音"]
    assert calls(P, "settings_patch")[-1]["value"] == .62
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
    P.p.wait_for_timeout(100)
    assert calls(P, "music_volume_live")[-1]["value"] == .3          # 设置页改了：马上生效（设置页自己 600ms 后落盘）
    P.js("() => document.querySelector('.ms-vtr').focus()")
    P.p.keyboard.press("End")
    P.p.wait_for_timeout(600)
    assert P.js("() => +document.querySelector('#set-music-vol input').value") == 100
    assert P.js("() => document.querySelector('#set-music-vol .pill').textContent") == "100%"
    P.close()


def test_volume_disabled_for_external_player(env):
    P = page(env, w=1440, h=900, ext=True)
    r = P.js("() => { const v = document.querySelector('.ms-vol'); return [v.classList.contains('dis'), v.title, getComputedStyle(document.querySelector('.ms-vtr')).pointerEvents, document.querySelector('.ms-vtr').getAttribute('aria-disabled')]; }")
    assert r == [True, "外部播放器的音量请在播放器里调", "none", "true"], r
    P.calls.clear()
    t = rect(P, ".ms-vtr")
    P.p.mouse.click(t["x"] + t["w"] * .2, t["y"] + 10)
    P.p.wait_for_timeout(100)
    assert not calls(P, "music_volume_live") and not calls(P, "settings_patch")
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
