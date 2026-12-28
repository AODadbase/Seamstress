"""F.3 空闲零循环（SKILL §3.5，PM 绑定 gate U1 / Amendment 7 / gate U0 第 8 条，U8 加进 pytest）。

空闲 = 没有输入、--idle-after（3000ms）内没有业务事件。任何屏幕：`document.getAnimations()` 里 running 的为 0，
`MO.activeCount() === 0`，共享时钟不排 rAF。唯一例外：配乐屏正在放歌，但即便那时 `iterations === Infinity` 的动画也是 0
（光晕 / 均衡条只由 --beat 驱动，不是固定时钟）。
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

IDLE = """() => ({running: document.getAnimations().filter(a => a.playState === 'running')
                     .map(a => (a.animationName || a.transitionProperty || 'waapi') + '@' + (a.effect.target && (a.effect.target.id || String(a.effect.target.className.baseVal ?? a.effect.target.className)))),
                   inf: document.getAnimations().filter(a => a.effect.getTiming().iterations === Infinity).length,
                   smil: [...document.querySelectorAll('animate, animateMotion, animateTransform')].filter(n => n.getAttribute('repeatCount') === 'indefinite').length,
                   mo: MO.activeCount(), raf: MO.rafLive()})"""
QUIET = {"running": [], "inf": 0, "smil": 0, "mo": 0, "raf": False}
TAROT = {"ok": True, "data": {"playlist": "pl1", "playlist_name": "Mix", "playlist_count": 9, "day": "2026-12-07",
                              "cards": [{"card": i, "song": {"name": f"Song {i}", "artist": "A"}} for i in (3, 9, 17)], "suits": [], "assign": {}}}
LIB = {"ok": True, "data": {"songs": {}, "playlists": {"pl1": {"id": "pl1", "name": "Mix", "songs": ["s1"], "kind": "custom"}}, "scenes": {}}}


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def page(env, page="music", **kw):
    b, port = env
    state = kw.pop("state", None)
    st = T.stubs(**{"tarot": TAROT, "library": LIB, **kw})
    if state is not None:
        st["state"] = state
    P = E.Page(b, port, None, w=1440, h=900, stub=st, page=page)
    P.p.wait_for_timeout(300)
    return P


def idle(P, ms=3200):
    P.p.mouse.move(2, 600)                    # 指针停在空白处（不悬停任何东西）
    # 等「共享时钟」走够 ms，而不是墙上时间：MO 每帧最多走 50ms，CI runner 慢、一帧超过 50ms 时动效按虚拟时间走得比墙上时间慢，
    # 固定等 3.2s 真实时间，动效还没走完就被判「没静下来」（12-28 CI 上 mo:1 / raf:true）。虚拟时间 ≤ 真实时间，所以真实时间也至少等了 ms。
    t0 = P.js("() => MO.now()")
    P.p.wait_for_timeout(ms)
    P.p.wait_for_function("t => MO.now() >= t", arg=t0 + ms, timeout=30000)
    return P.js(IDLE)


def test_music_screen_idle(env):
    P = page(env)
    assert P.js("() => document.querySelectorAll('#scr-music .card').length") > 3
    assert idle(P) == QUIET
    P.close()


def test_party_screen_idle(env):
    P = page(env, page="party")
    P.p.wait_for_function("() => window.PARTYUI && !PARTYUI._S.loading")
    assert idle(P) == QUIET
    P.close()


@pytest.mark.parametrize("sec", ["general", "adv", "party"])
def test_settings_idle(env, sec):
    P = page(env, preset_list=T.fx("preset_list.one"), preset_diff=T.fx("preset_diff.ok"))
    P.js(f"() => openSettings('{sec}')")
    P.p.wait_for_selector("#settings.on")
    assert idle(P) == QUIET
    P.close()


def test_tarot_idle_with_card_selected(env):
    """塔罗：选中一张牌后等 3 秒——原来的 bob / march / invite / animateMotion 都是无限循环（gate U1 第 8 条，归 U8）。"""
    P = page(env)
    P.js("() => openTarot()")
    P.p.wait_for_selector("#tarot.on .tcard")
    P.p.wait_for_timeout(1500)
    # 背面的牌：单击 = 翻开，正面的牌：单击 = 选中。发牌结束后"之前翻过的牌"会自己翻过来，
    # 所以 1.5 秒时第一张可能还是背面，也可能正在自动翻 —— 原来直接点一下再断言选中，会偶发失败。
    # 这里先等翻面结束；还是背面就点一下翻开，再点一下选中。
    card = "#tarot .tspread .tcard"
    settled = f"() => {{ const c = document.querySelector('{card}'); return c && !c.classList.contains('flipping'); }}"
    for _ in range(3):
        P.p.wait_for_function(settled)
        if P.js("() => !!document.querySelector('#tarot .tcard.sel .torbit')"):
            break
        P.p.click(card)
        P.p.wait_for_timeout(100)
    P.p.wait_for_selector("#tarot .tcard.sel .torbit")
    assert idle(P, 3600) == QUIET
    P.close()


def test_tarot_button_new_dot_is_static(env):
    P = page(env)
    assert P.js("() => document.querySelector('#tarot-btn').classList.contains('new')")
    assert P.js("() => getComputedStyle(document.querySelector('#tarot-btn'), '::after').animationName") == "none"
    P.close()


def test_music_playing_has_no_infinite_loops_and_follows_beat(env):
    """放歌例外：光晕 / 均衡条只由 --beat 驱动；Infinity 迭代的动画 = 0。暂停 / 切屏 → 停在最后一帧，回到完全静止。"""
    st = copy.deepcopy(T.fx("state.idle"))
    st["data"].update(playing="lobby", paused=False, bpm=120, party_rev=1)
    P = page(env, state=st)
    P.p.wait_for_function("() => document.querySelector('.card.active')")
    P.p.wait_for_timeout(600)
    r = P.js(IDLE)
    assert r["inf"] == 0 and r["smil"] == 0, r
    beats = P.js("""async () => { const out = new Set(); for (let i = 0; i < 40; i++) { out.add(getComputedStyle(document.querySelector('.card.active')).getPropertyValue('--beat').trim());
                                   await new Promise(r => requestAnimationFrame(r)); } return out.size; }""")
    assert beats > 3                                       # --beat 在走（由 #flow 的那一个 rAF 写）
    # WS2：只写在正在播放的卡上，:root 上不每帧变（否则整棵树每帧重算样式）
    assert P.js("() => document.documentElement.style.getPropertyValue('--beat')") == ""
    assert P.js("() => getComputedStyle(document.querySelector('.card.active::before') || document.querySelector('.card.active'), '::before').animationName") == "none"
    st["data"].update(paused=True)
    P.p.wait_for_timeout(700)
    assert idle(P, 3200) == QUIET
    P.close()
