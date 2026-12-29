"""文案修正（PM 12-29）：英文 / 西语数到 1 首说单数（「1 song」「1 canción」，不说「1 songs」），zh / ja / ko 不变。
（last_alive 的场景名改名另议，等 George 定，本测试不涉及。）

真实 index.html，配乐页（经典外观 + round9 新骨架两处都显示「歌单 · N 首」）。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

GROUPS = [("client", ["lobby", "champ_select"]), ("fight", ["pentakill", "last_alive"]), ("result", ["victory", "defeat"])]
COUNT = {"lobby": 1, "champ_select": 2, "pentakill": 1, "last_alive": 1, "victory": 3, "defeat": 0}


def moments():
    return [{"group": g, "items": [{"id": i, "enabled": True, "local": False, "phase": "", "type": "playlist" if COUNT[i] else "",
                                    "ref": "pl-" + i if COUNT[i] else "", "label": ("Mix " + i) if COUNT[i] else "", "count": COUNT[i], "tarot": None}
                                   for i in ids]} for g, ids in GROUPS]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def open_page(env, lang, look=""):
    b, port = env
    st = T.stubs(moments={"ok": True, "data": moments()},
                 library={"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}},
                 tarot={"ok": True, "data": {"playlist": "", "playlist_name": "", "playlist_count": 0, "day": "2026-12-29", "cards": [], "suits": [], "assign": {}}})
    P = E.Page(b, port, None, motion="off", lang=lang, stub=st, page="music")
    S = P.S
    S["groups"] = [{"group": g, "ids": ids} for g, ids in GROUPS]
    for g, ids in GROUPS:
        for i in ids:
            S["moments"][i] = {"enabled": True, "game_volume": 1.0, "team": "any"}
    P.js("([g, m]) => { SET.groups = g; SET.moments = m; }", [S["groups"], S["moments"]])
    if look:
        P.js("(v) => LOOK.apply(v, {instant: true})", look)
    P.p.wait_for_function("() => [...document.querySelectorAll('.card .track .cnt')].length >= 4 || document.querySelector('#lgroups .lg-card')")
    P.p.wait_for_timeout(300)
    return P


@pytest.mark.parametrize("lang,one,two", [("zh", "1 首", "2 首"), ("en", "1 song", "2 songs"), ("es", "1 canción", "2 canciones"),
                                          ("ja", "1 曲", "2 曲"), ("ko", "1곡", "2곡")])
def test_classic_cards(env, lang, one, two):
    P = open_page(env, lang)
    txt = P.js("() => document.body.innerText")
    cnt = [x.strip() for x in P.js("() => [...document.querySelectorAll('.card .track .cnt')].map(e => e.textContent)")]
    assert cnt.count(one) == 3 and two in cnt, cnt                     # lobby / pentakill / last_alive 各 1 首，champ_select 2 首
    assert "1 songs" not in txt and "1 canciones" not in txt
    assert P.errs == []
    P.close()


@pytest.mark.parametrize("lang,one", [("zh", "1 首"), ("en", "1 song")])
def test_new_look_cards(env, lang, one):
    """round9 新骨架（stage.js 的卡片副标题「歌单 · N 首」）同一套。"""
    P = open_page(env, lang, look="silk")
    assert P.js("() => !!document.querySelector('#lkr .lg-card')")
    txt = P.js("() => document.querySelector('#lkr').innerText")
    assert one in txt, txt[:600]
    assert "1 songs" not in txt
    assert P.errs == []
    P.close()
