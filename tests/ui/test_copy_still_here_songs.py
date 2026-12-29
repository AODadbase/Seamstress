"""文案修正（PM 12-29）：中文界面里不出现英文「Still here」（场景 last_alive 在 zh / es / ja / ko 用各自的说法，英文照旧）；
英文 / 西语数到 1 首说单数（「1 song」「1 canción」，不说「1 songs」），zh / ja / ko 不变。

真实 index.html，配乐页（经典外观 + round9 新骨架两处都显示「歌单 · N 首」），场景表里放 last_alive。"""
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


@pytest.mark.parametrize("lang,one,two,last", [("zh", "1 首", "2 首", "孤身奋战"), ("en", "1 song", "2 songs", "Still here"),
                                               ("es", "1 canción", "2 canciones", "Último en pie"), ("ja", "1 曲", "2 曲", "最後の一人"),
                                               ("ko", "1곡", "2곡", "최후의 생존자")])
def test_classic_cards(env, lang, one, two, last):
    P = open_page(env, lang)
    txt = P.js("() => document.body.innerText")
    cnt = [x.strip() for x in P.js("() => [...document.querySelectorAll('.card .track .cnt')].map(e => e.textContent)")]
    assert cnt.count(one) == 3 and two in cnt, cnt                     # lobby / pentakill / last_alive 各 1 首，champ_select 2 首
    assert P.js("() => sceneName('last_alive')") == last and last in txt
    if lang != "en":
        assert "Still here" not in txt, txt[:400]
    assert "1 songs" not in txt and "1 canciones" not in txt
    assert P.errs == []
    P.close()


@pytest.mark.parametrize("lang,one,last", [("zh", "1 首", "孤身奋战"), ("en", "1 song", "Still here")])
def test_new_look_cards(env, lang, one, last):
    """round9 新骨架（stage.js 的卡片副标题「歌单 · N 首」）同一套。"""
    P = open_page(env, lang, look="silk")
    assert P.js("() => !!document.querySelector('#lkr .lg-card')")
    txt = P.js("() => document.querySelector('#lkr').innerText")
    assert one in txt and last in txt, txt[:600]
    if lang == "zh":
        assert "Still here" not in P.js("() => document.body.innerText")
    assert "1 songs" not in txt
    assert P.errs == []
    P.close()
