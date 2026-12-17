"""2.2 UI 刷新 A（George 2026-12-16）：配乐屏主角条、选歌面板单击 / 双击、管理场景（画圈手势、开关即存、游戏声三档）。

画圈识别是纯几何（MANAGE.judge），直接喂点列测；真手势用 page.mouse 画。"""
import copy
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

SONGS = {f"s{i}": {"id": f"s{i}", "name": f"Song {i}", "artist": "A", "dur": 200} for i in range(6)}
LIB = {"ok": True, "data": {"songs": SONGS, "playlists": {"p1": {"id": "p1", "name": "Mix", "kind": "custom", "songs": ["s0", "s1"]}},
                            "scenes": {"lobby": {"type": "song", "ref": "s0"}}}}
TAROT = {"ok": True, "data": {"playlist": "", "playlist_name": "", "playlist_count": 0, "day": "2026-12-16", "cards": [], "suits": [], "assign": {}}}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def playing_state(scene="lobby", paused=False):
    st = T.fx("state.idle")
    st["data"] = dict(st["data"], party_rev=1, playing=scene, paused=paused, track="Song 0", bpm=120, pos=40, dur=200)
    return st


def open_page(env, w=1440, h=900, motion="full", state=None, lang="zh", **kw):
    b, port = env
    st = T.stubs(**{"tarot": TAROT, "library": copy.deepcopy(LIB), "preview": {"ok": True, "data": {}}, "pause": {"ok": True, "data": {}},
                    "scene_set": {"ok": True, "data": {}}, **kw})
    if state is not None:
        st["state"] = state
    P = E.Page(b, port, None, w=w, h=h, motion=motion, lang=lang, stub=st, page="music")
    S = P.S
    S["groups"] = [{"group": g["group"], "ids": [i["id"] for i in g["items"]]} for g in E.MOMENTS]
    S["hideable"] = ["solo_kill", "double_kill"]
    for g in E.MOMENTS:
        for it in g["items"]:
            S["moments"][it["id"]] = {"enabled": True, "game_volume": 1.0, "team": "any"}

    def save(a):                                   # 场景管理：settings_save {moments:{id:patch}} / {general:{...}} 合进 S
        for k, v in (a.get("moments") or {}).items():
            S["moments"].setdefault(k, {}).update(v)
        S["general"].update(a.get("general") or {})
        return {"ok": True, "data": S}
    P.stub["settings_save"] = save
    P.js("([g, h, m]) => { SET.groups = g; SET.hideable = h; SET.moments = m; }", [S["groups"], S["hideable"], S["moments"]])
    P.p.wait_for_timeout(300)
    return P


def ring(cx, cy, r, deg=360, n=40, dur=700, ccw=False, rx=None, grow=0.0):
    rx = rx or r
    pts = []
    for i in range(n + 1):
        a = math.radians(deg * i / n) * (-1 if ccw else 1)
        k = 1 + grow * i / n
        pts.append([cx + rx * k * math.cos(a), cy + r * k * math.sin(a), dur * i / n])
    return pts


# ---------------- 画圈识别（纯几何） ----------------
@pytest.mark.parametrize("ccw", [False, True])
def test_circle_accepts_cw_and_ccw(env, ccw):
    P = open_page(env)
    v = P.js("p => MANAGE.judge(p)", ring(700, 400, 70, ccw=ccw))
    assert v["ok"], v
    assert P.js("p => MANAGE.judge(p)", ring(700, 400, 60, rx=90, deg=330))["ok"]     # 椭圆、差一点闭合也算
    P.close()


@pytest.mark.parametrize("case, why", [
    ("arc240", "turn"), ("small", "size"), ("spiral", "open"), ("slow", "slow"), ("flat", "aspect"), ("line", "turn")])
def test_circle_rejects(env, case, why):
    P = open_page(env)
    pts = {"arc240": ring(700, 400, 70, deg=240),
           "small": ring(700, 400, 30),
           "spiral": ring(700, 400, 40, grow=3),
           "slow": ring(700, 400, 70, dur=2600),
           "flat": ring(700, 400, 50, rx=125, n=80),
           "line": [[300 + 8 * i, 400, 10 * i] for i in range(40)]}[case]
    v = P.js("p => MANAGE.judge(p)", pts)
    assert not v["ok"] and v["why"] == why, v
    P.close()


def draw(P, pts, button="left"):
    m = P.p.mouse
    m.move(pts[0][0], pts[0][1])
    m.down(button=button)
    for x, y, _ in pts[1:]:
        m.move(x, y, steps=1)
    m.up(button=button)


def test_mouse_circle_enters_and_second_circle_exits(env):
    P = open_page(env, motion="off")
    draw(P, ring(1200, 520, 80, n=32))
    P.p.wait_for_timeout(200)
    assert P.js("() => MANAGE.isOpen()"), P.js("() => MANAGE.lastVerdict")
    assert P.js("() => NAV.page") == "music"
    assert P.js("() => !document.querySelector('#manage').hidden")
    draw(P, ring(1200, 520, 80, n=32, ccw=True))
    P.p.wait_for_timeout(200)
    assert not P.js("() => MANAGE.isOpen()")
    P.close()


def test_horizontal_drag_is_not_a_circle(env):
    P = open_page(env, motion="off")
    draw(P, [[1000 - 12 * i, 520, 0] for i in range(30)])
    P.p.wait_for_timeout(200)
    assert not P.js("() => MANAGE.isOpen()")
    P.close()


def test_entry_points_button_key_settings(env):
    P = open_page(env, motion="off", state=playing_state())
    P.p.click("#mstrip .ms-mg")
    assert P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Escape")
    assert not P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Control+e")
    assert P.js("() => MANAGE.isOpen()")
    P.p.keyboard.press("Control+e")
    assert not P.js("() => MANAGE.isOpen()")
    P.p.click("#card-lobby", button="right")
    assert P.js("() => MANAGE.isOpen()")
    P.close()


# ---------------- 开关即存 / 游戏声 ----------------
def saves(P):
    return [a for n, a in P.calls if n == "settings_save"]


def test_toggle_and_game_sound_save_immediately(env):
    P = open_page(env, motion="off")
    P.js("() => MANAGE.open({how: 'button'})")
    P.p.wait_for_selector("#manage .mcard")
    P.p.click("#mc-lobby .sw")
    P.p.click("#mc-lobby [data-k=gs-mute]")
    P.p.wait_for_timeout(900)                       # 每个场景 --d-slow 合并一次
    sv = saves(P)
    assert len(sv) == 1 and sv[0] == {"moments": {"lobby": {"enabled": False, "game_volume": 0}}}, sv   # 同一场景两次改动合成一次保存
    assert P.S["moments"]["lobby"]["enabled"] is False and P.S["moments"]["lobby"]["game_volume"] == 0
    assert not any(n == "settings_save" and "general" in a and "moments" in a for n, a in P.calls)
    # 关掉之后状态文字
    assert P.js("() => document.querySelector('#mc-lobby').classList.contains('off')")
    P.close()


def test_game_sound_mapping_and_custom_label(env):
    P = open_page(env, motion="off")
    assert P.js("() => [1, .4, 0, .7, 1.0001].map(MUSIC.gsKey)") == ["keep", "lower", "mute", "custom", "keep"]
    assert P.js("() => MUSIC.gsLabel(.65)") == "自定义 65%"
    assert P.js("() => MUSIC.GS.map(x => x[1])") == [1, 0.4, 0]
    P.js("() => { SET.moments.lobby.game_volume = .65; MANAGE.open({how: 'button'}); }")
    P.p.wait_for_selector("#mc-lobby")
    P.p.wait_for_timeout(300)
    assert "自定义 65%" in P.js("() => document.querySelector('#mc-lobby').innerText")
    P.p.click("#mc-lobby [data-k=gs-lower]")
    P.p.wait_for_timeout(900)
    assert P.S["moments"]["lobby"]["game_volume"] == 0.4
    P.close()


def test_save_failure_rolls_back(env):
    P = open_page(env, motion="off")
    P.js("() => MANAGE.open({how: 'button'})")
    P.p.wait_for_selector("#mc-lobby")
    P.stub["settings_save"] = {"ok": False, "error": "disk"}
    P.p.click("#mc-lobby .sw")
    P.p.wait_for_timeout(1000)
    assert P.js("() => document.querySelector('#mc-lobby [role=switch]').checked") is True
    P.close()


# ---------------- 选歌面板：单击试听 / 双击使用 ----------------
def test_click_previews_double_click_uses(env):
    P = open_page(env, motion="off")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_selector("#drawer.open")
    P.p.fill("#q", "Song 3")
    row = P.p.wait_for_selector("#pk-main .pk-row[data-sid=s3]")
    row.click()
    P.p.wait_for_timeout(300)
    names = [n for n, _ in P.calls]
    assert names.count("preview") == 1 and "scene_set" not in names
    assert [a for n, a in P.calls if n == "preview"][0]["ref"] == "s3"
    P.calls.clear()
    P.p.fill("#q", "Song 4")
    P.p.wait_for_timeout(800)                       # 网易云那一段（--d-doherty 之后）回来、列表重画完
    P.p.locator("#pk-main .pk-row[data-sid=s4]").dblclick()
    P.p.wait_for_timeout(400)
    names = [n for n, _ in P.calls]
    assert names.count("scene_set") == 1 and "pause" not in names and names.count("preview") <= 1
    assert [a for n, a in P.calls if n == "scene_set"][0] == {"scene": "lobby", "type": "song", "ref": "s4"}
    P.close()


def test_plb_slot_hosts_basket(env):
    # 简化流程合进来后：plbasket.js 已加载，＋ 可见；#plb-slot 就是托盘宿主（只有这一个）
    P = open_page(env, motion="off")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_selector("#drawer.open")
    P.p.fill("#q", "Song")
    P.p.wait_for_selector("#pk-main .pk-row[data-sid]")
    assert P.js("() => [...document.querySelectorAll('.pk-plb-add')].every(b => !b.hidden)")
    assert P.js("() => !!document.querySelector('#plb-slot .plb')")
    assert P.js("() => document.querySelectorAll('.plb-host').length") == 1
    P.close()


# ---------------- 主角条 ----------------
def test_strip_shows_playing_and_idle(env):
    P = open_page(env, motion="off", state=playing_state())
    P.p.wait_for_function("() => document.querySelector('#mstrip')?.dataset.state === 'play'")
    t = P.js("() => document.querySelector('#mstrip').innerText")
    assert "Song 0" in t and "120 BPM" in t and "游戏声" in t and "0:40" in t
    P.close()
    P = open_page(env, motion="off")
    assert P.js("() => document.querySelector('#mstrip').dataset.state") == "idle"
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_music_screen_quiet_when_paused(env, motion):
    import test_idle_f3 as I
    P = open_page(env, motion=motion, state=playing_state(paused=True))
    P.p.mouse.move(2, 600)
    P.p.wait_for_timeout(3200)
    assert P.js(I.IDLE) == I.QUIET
    P.close()


@pytest.mark.parametrize("kind", ["back", "jitter", "zigzag"])
def test_swipe_like_strokes_never_claimed_as_circle(env, kind):
    """横划往回拉 / 手抖来回 / 之字：是尖角（折返），不是画圈的弯 —— 画圈识别永远不从划屏手里抢。"""
    P = open_page(env)
    x, y = 300, 400
    pts = {"back": [[x + 10 * i, y, 0] for i in range(40)] + [[x + 400 - 10 * i, y, 0] for i in range(1, 34)],
           "jitter": [[x, y, 0]] + [[x + 60 + (110 if i % 2 else 0) + i * 12, y + (i % 3) * 4, 0] for i in range(26)],
           "zigzag": [[x + 20 * i, y + (60 if i % 2 else 0), 0] for i in range(30)]}[kind]
    assert not P.js("p => MANAGE.claimable(MANAGE.analyze(p))", pts)
    assert not P.js("p => MANAGE.judge(p).ok", pts)
    P.close()


@pytest.mark.parametrize("when", ["between_clicks", "during_second_press"])
def test_double_click_survives_netease_results_arriving(env, when):
    """网易云结果在 --d-doherty 之后异步回来、整表重画：落在两下点击之间、或第二下按住还没松开时，双击都不能丢；结果随后照常画出来。"""
    P = open_page(env, motion="full", search=lambda a: {"ok": True, "data": [{"id": "ne1", "name": "Song NE", "sub": "X", "duration": 100}]})
    P.js("""() => { const o = window.api; window.__hold = [];
                    window.api = (n, a) => n === 'search' ? new Promise(r => window.__hold.push(() => r(o(n, a)))) : o(n, a); }""")
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_selector("#drawer.open")
    P.p.fill("#q", "Song 3")
    P.p.wait_for_function("() => window.__hold.length >= 1")
    P.p.wait_for_timeout(500)                       # "正在搜"已经出来（--d-doherty）
    r = P.p.locator("#pk-main .pk-row[data-sid=s3]").bounding_box()
    x, y = r["x"] + 60, r["y"] + r["height"] / 2
    P.calls.clear()
    m = P.p.mouse
    m.click(x, y)
    if when == "between_clicks":
        P.js("() => window.__hold.forEach(f => f())")
        P.p.wait_for_timeout(50)
        m.down(click_count=2)
    else:
        m.down(click_count=2)
        P.js("() => window.__hold.forEach(f => f())")
        P.p.wait_for_timeout(50)
    m.up(click_count=2)
    P.p.wait_for_timeout(200)
    names = [n for n, _ in P.calls if n in ("preview", "scene_set", "pause")]
    assert names == ["preview", "scene_set"], names
    P.p.wait_for_selector("#pk-main .pk-row[data-key='ne:ne1']", timeout=2000)   # 推迟的重画随后照常画出网易云结果
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
@pytest.mark.parametrize("w,h", [(960, 680), (1920, 1080)])
def test_game_sound_labels_fit_every_language(env, lang, w, h):
    """游戏声三档、"自定义 NN%"、标签在 5 种语言、最窄的卡（1920 下 7 列）里都不截断。"""
    P = open_page(env, w=w, h=h, motion="off", lang=lang)
    P.js("() => { SET.moments.lobby.game_volume = .6; MANAGE.open({how: 'button'}); }")
    P.p.wait_for_selector("#mc-lobby .gs-cu")
    cut = P.js("""() => [...document.querySelectorAll('#manage .gs-b, #manage .gs-cu, #manage .mc-k')]
        .filter(b => b.scrollWidth > b.clientWidth + 1).map(b => b.textContent)""")
    assert not cut, cut
    P.close()


@pytest.mark.parametrize("what", ["manage", "picker"])
def test_switching_screens_closes_manage_and_picker(env, what):
    """切屏即关：管理模式里接缝把手仍在最上面、点了照常切屏；选歌面板开着时切屏会把它关掉
    （不然 nav.js 把 .drawer.open 当成浮层，组排页上的横划全部失效）。"""
    P = open_page(env, motion="off")
    P.js("() => MANAGE.open({how: 'button'})" if what == "manage" else "() => openDrawer('lobby')")
    P.p.wait_for_timeout(300)
    hit = P.js("""() => { const h = document.querySelector('#scr-music .seam-handle'), r = h.getBoundingClientRect();
        return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2).closest('.seam-handle'); }""")
    if what == "manage":
        assert hit
    P.js("() => NAV.go('party', 'click')")
    P.p.wait_for_timeout(500)
    assert P.js("() => [NAV.page, MANAGE.isOpen(), document.querySelector('#drawer').classList.contains('open')]") == ["party", False, False]
    P.close()
