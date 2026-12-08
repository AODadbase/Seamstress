"""M4 集成（gate P4d / U3 → U4 条件 6）：内部键名正则扫一遍所有主屏，五种语言。

真实 index.html；/api/** 用 tests/fixtures/ui 的夹具，针织成就走真实 HallOfFame（sw_env 的做法）。
逐屏取 document.body.innerText：配乐页、组排页（含名人堂抽屉、流水 / 好友抽屉）、组队战报面板、针织成就（四个页签 + 详情）、
回顾页、设置的每一节。任何一屏出现 `rar_ / hof_ / fame_ / coin_ / hx_ / tx_ / hf_` 开头的键名、`undefined`、`NaN` 都失败。
"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

FX = os.path.join(E.ROOT, "tests", "fixtures", "ui")
RAW = re.compile(r"\b(rar|hof|fame|coin|hx|tx|hf)_[a-z0-9_]+\b")       # F.3 文字验收的同一个正则
LANGS = ("zh", "en", "es", "ja", "ko")
RIOT = ('Seamstress was created under Riot Games\' "Legal Jibber Jabber" policy using assets owned by Riot Games. '
        'Riot Games does not endorse or sponsor this project.')
SECS = ("general", "player", "rules", "sound", "scenes", "party", "report", "update", "adv")


def fx(name):
    with open(os.path.join(FX, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def stubs():
    st = fx("state.debrief_new")
    st["data"] = dict(st["data"], party_rev=1)
    return {"state": st, "party_view": fx("party_view.settled"), "coin_board": fx("coin_board.three"), "coins": fx("coins.normal"),
            "friends": fx("friends.list"), "friend_profile": fx("friend_profile.online"), "friend_view_log": {"ok": True, "data": {}},
            "bet_preview": fx("bet_preview.ok"), "fame_view": fx("fame_view.partial"),
            "debrief": fx("debrief.full5"), "debrief_list": fx("debrief_list.five"),
            "preset_list": fx("preset_list.one"), "preset_diff": fx("preset_diff.ok"),
            "library": {"ok": True, "data": {"songs": {}, "playlists": {}, "scenes": {}}}}


@pytest.fixture(scope="module")
def env():
    hof = E.big_hof(games=120)
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port, hof
        b.close()
    srv.terminate()


def clean(where, txt):
    m = RAW.search(txt)
    assert not m, (where, m.group(0), txt[max(0, m.start() - 60):m.end() + 60])
    assert "undefined" not in txt and "NaN" not in txt, where


@pytest.mark.parametrize("lang", LANGS)
def test_every_main_screen_has_no_raw_keys(env, lang):
    b, port, hof = env
    P = E.Page(b, port, hof, lang=lang, motion="off", stub=stubs(), page="party")
    try:
        body = "() => document.body.innerText"
        P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.PARTYUI && !PARTYUI._S.loading")
        P.p.wait_for_timeout(300)
        clean("party", P.js(body))
        for kind in ("ledger", "friend"):
            P.js("k => PARTYUI.openDrawer(k, k === 'friend' ? (document.querySelector('[data-pid]') || {dataset: {}}).dataset.pid : null)", kind)
            P.p.wait_for_timeout(400)
            clean(f"party drawer {kind}", P.js(body))
            P.js("() => PARTYUI.closeDrawer && PARTYUI.closeDrawer()")
        for kind in ("buy", "owned"):
            P.js("k => FAME.openDrawer(k)", kind)
            P.p.wait_for_timeout(400)
            clean(f"fame drawer {kind}", P.js(body))
            P.js("() => FAME.closeDrawer && FAME.closeDrawer()")
        P.js("() => DEBRIEF.open({how: 'instant'})")
        P.p.wait_for_function("() => DEBRIEF.isOpen() && !DEBRIEF._S.loading && document.querySelector('#db .db-body').children.length")
        P.p.wait_for_timeout(300)
        db = P.js("() => document.querySelector('#db').innerText")
        assert len(db) > 200, db
        clean("debrief", db)
        P.js("() => DEBRIEF.collapse()")
        P.js("() => NAV.go('music')")
        P.p.wait_for_timeout(400)
        clean("music", P.js(body))
        P.js("() => SW.open({})")
        P.p.wait_for_function("() => SW.tti > 0")
        clean("stitchwork", P.js(body))
        for k in ("team", "champion", "titles"):
            P.js("k => document.querySelector(`.sw-tabs [data-kind=${k}]`).click()", k)
            P.p.wait_for_timeout(400)
            clean(f"stitchwork {k}", P.js(body))
        P.js("() => document.querySelector('.sw-tabs [data-kind=personal]').click()")
        P.p.wait_for_timeout(400)
        P.js("() => document.querySelector('.sw-card[data-i=\"0\"]').click()")
        P.p.wait_for_selector(".sw-detail.on")
        P.p.wait_for_timeout(300)
        clean("stitchwork detail", P.js(body))
        P.js("() => SW.close()")
        P.js("g => { const d = document.body.appendChild(document.createElement('div')); d.id = 'm4-recap'; renderRecap(d, g); }",
             fx("hof_game.v2")["data"])
        P.p.wait_for_timeout(300)
        clean("recap", P.js("() => document.querySelector('#m4-recap').innerText"))
        P.js("() => document.querySelector('#m4-recap').remove()")
        for sec in SECS:
            P.js(f"() => openSettings('{sec}')")
            P.p.wait_for_selector("#settings.on")
            P.p.wait_for_timeout(250)
            txt = P.js("() => document.querySelector('#settings').innerText")
            clean(f"settings {sec}", txt)
            if sec == "update":                       # "关于"页：Riot 粉丝作品声明（英文原文逐字，任何语言都在）
                assert RIOT in txt, lang
    finally:
        P.close()
