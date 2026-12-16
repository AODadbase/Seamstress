"""UI 刷新 2.2（开发 B）：组排大厅（五人等宽竖列、一本账、常一起排的人、阶段线、押注带按需出现、没连中转的行动带）
和顶栏状态芯片合并。夹具：tests/fixtures/ui/party_view.*（make_ui_fixtures.py）。"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_party_page as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
fx, stubs = T.fx, T.stubs


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def open_party(env, st, w=1280, h=800, lang="zh", motion="full", manual=False):
    b, port = env
    P = E.Page(b, port, None, w=w, h=h, lang=lang, stub=st, page="party", motion=motion, manual=manual)
    P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.PARTYUI && PARTYUI._S.rev === 1 && !PARTYUI._S.loading")
    P.p.wait_for_timeout(250)
    return P


VIS = "s => { const e = document.querySelector(s); return !!e && !e.closest('[hidden]') && e.getClientRects().length > 0; }"


@pytest.mark.parametrize("w,h", [(960, 680), (1280, 800), (1920, 1080)])
def test_five_equal_columns_me_first(env, w, h):
    P = open_party(env, stubs(), w=w, h=h)
    r = P.js("""() => { const ms = [...document.querySelectorAll('#pt .pt-mems > .pt-mem')], rs = ms.map(m => m.getBoundingClientRect());
        return {n: ms.length, ws: rs.map(x => Math.round(x.width)), tops: rs.map(x => Math.round(x.top)), me: ms[0].classList.contains('me'),
                over: document.querySelector('#pt').scrollWidth - document.querySelector('#pt').clientWidth}; }""")
    assert r["n"] == 5 and r["me"], r
    assert max(r["ws"]) - min(r["ws"]) <= 1 and len(set(r["tops"])) == 1, r          # 等宽、同一行
    assert r["over"] <= 1, r
    assert not P.errs
    P.close()


def test_phase_line_and_needle(env):
    P = open_party(env, stubs())                     # open 夹具：ChampSelect → 第 2 站
    r = P.js("""() => { const ph = document.querySelector('.pt-head .pt-phase'), st = [...ph.querySelectorAll('.st')];
        return {txt: st.map(s => s.textContent), on: st.findIndex(s => s.classList.contains('on')), done: st.filter(s => s.classList.contains('done')).length,
                aria: ph.getAttribute('aria-label'), ndl: !document.querySelector('.pt-ndl').hidden, follow: !!document.querySelector('.pt-head #c-party')}; }""")
    assert r["txt"] == ["大厅", "英雄选择", "对局", "结算"] and r["on"] == 1 and r["done"] == 1 and r["ndl"], r
    assert "英雄选择" in r["aria"] and r["follow"], r          # "组排·跟随？" 芯片搬到组排页标题行
    # 阶段推进：针只用 transform 移动
    P.js("() => { window.__moManual = true; }")
    T.bump(P, party_view=fx("party_view.locked"))
    P.p.wait_for_function("() => document.querySelectorAll('.pt-phase .st')[2].classList.contains('on')")
    props = P.js("""() => document.querySelector('.pt-ndl').getAnimations().flatMap(a => a.effect.getKeyframes().flatMap(k =>
        Object.keys(k).filter(x => !['offset', 'computedOffset', 'easing', 'composite'].includes(x))))""")
    assert set(props) <= {"transform"} and props, props
    P.close()


def test_no_relay_setup_strip_calls_open_relay_setup(env):
    P = open_party(env, stubs("party_view.no_relay"))
    assert P.js(VIS, ".pt-setup") and not P.js(VIS, ".pt-bets")          # 没连中转：押注带不出现，换成一条行动带
    assert P.js("() => document.querySelector('.pt-setup [data-act=relay]').textContent") == P.js("() => t('party_relay_setup')")
    P.p.click(".pt-setup [data-act=relay-what]")
    assert P.js(VIS, ".pt-setup .more")
    assert P.js("() => document.querySelector('.pt-setup [data-act=relay-what]').getAttribute('aria-expanded')") == "true"
    P.js("() => { window.__rs = 0; window.openRelaySetup = () => { window.__rs++; }; }")
    P.p.click(".pt-setup [data-act=relay]")
    assert P.js("() => window.__rs") == 1
    # 没有 openRelaySetup（简化流程那边还没合进来）→ 退回 设置 › 组排
    P.js("() => { delete window.openRelaySetup; window.__os = []; const o = window.openSettings; window.openSettings = s => { window.__os.push(s); }; }")
    P.p.click(".pt-setup [data-act=relay]")
    assert P.js("() => window.__os") == ["party"]
    P.close()


def test_no_lobby_chalk_block(env):
    P = open_party(env, stubs("party_view.no_relay_nolobby"))
    r = P.js("""() => ({chalk: [...document.querySelectorAll('#pt .pt-mems .pt-chalk')].map(e => e.className),
        me: document.querySelectorAll('#pt .pt-mems .pt-mem.me').length, txt: document.querySelector('#pt .pt-mems').innerText})""")
    assert len(r["chalk"]) == 1 and "k-nolobby" in r["chalk"][0], r
    assert P.js("() => t('pb_nolobby_t')") in r["txt"]
    assert P.js(VIS, ".pt-setup") and not P.js(VIS, ".pt-bets")
    assert not T.RAW.search(T.pt_text(P))
    P.close()


def test_old_relay_strip_says_update(env):
    P = open_party(env, stubs("party_view.old_relay"))
    assert P.js(VIS, ".pt-setup") and P.js("() => document.querySelector('.pt-setup').classList.contains('old')")
    assert not P.js(VIS, ".pt-setup [data-act=relay-what]")
    assert P.js("() => document.querySelector('.pt-setup b').textContent") == P.js("() => t('pb_old_t')")
    P.close()


def test_betting_closed_is_one_line_open_is_full(env):
    P = open_party(env, stubs("party_view.lobby"))           # 大厅、没开盘
    r = P.js("""() => { const b = document.querySelector('.pt-bets'); return {one: b.classList.contains('one'), h: b.getBoundingClientRect().height,
        mk: !document.querySelector('.pt-mkts').hidden, setup: !document.querySelector('.pt-setup').hidden}; }""")
    assert r["one"] and not r["mk"] and not r["setup"] and r["h"] < 90, r
    T.bump(P, party_view=fx("party_view.open"))
    P.p.wait_for_function("() => !document.querySelector('.pt-bets').classList.contains('one')")
    assert P.js("() => !document.querySelector('.pt-mkts').hidden && document.querySelectorAll('.pt-mkt').length === 3")
    assert P.js(VIS, ".pt-tl")                                 # 倒计时线
    P.close()


def test_ledger_merges_board_and_today_net(env):
    co = fx("coins.normal")
    P = open_party(env, stubs())
    r = P.js("""() => { const l = document.querySelector('.pt-ledger');
        return {earn: !!l.querySelector('.pt-earn'), board: !!l.querySelector('.pt-board') && !l.querySelector('.pt-board').hidden,
                cards: document.querySelectorAll('.pt-side > .pt-card').length, txt: l.innerText}; }""")
    assert r["earn"] and r["board"] and r["cards"] == 2, r          # 账本 + 常一起排的人
    net = co["data"]["today_net"]
    assert ("+" if net > 0 else "−" if net < 0 else "") + format(abs(net), ",") in r["txt"], (net, r["txt"])
    P.close()


def test_mates_chips_and_show_all(env):
    fr = fx("friends.list")
    many = copy.deepcopy(fr)
    base = many["data"]["friends"] if isinstance(many["data"], dict) else many["data"]
    while len(base) < 9:
        x = copy.deepcopy(base[len(base) % max(1, len(base))]); x["pid"] = "x%d" % len(base); x["name"] = "Mate%d" % len(base); base.append(x)
    P = open_party(env, stubs(friends=many))
    n0 = P.js("() => document.querySelectorAll('.pt-friends .pt-fr').length")
    assert n0 == 6, n0
    P.p.click(".pt-friends [data-act=mates]")
    assert P.js("() => document.querySelectorAll('.pt-friends .pt-fr').length") >= 9
    assert P.js("() => document.activeElement.dataset.act") == "mates"
    P.p.click(".pt-friends .pt-fr")
    P.p.wait_for_selector(".pt-dw.on")
    P.close()


@pytest.mark.parametrize("name", ["error", "reconnecting", "solo", "settled"])
def test_states_no_raw_keys_960(env, name):
    P = open_party(env, stubs("party_view." + name), w=960, h=680)
    txt = T.pt_text(P)
    assert not T.RAW.search(txt), T.RAW.search(txt).group(0)
    assert P.js("() => document.querySelector('#pt').scrollWidth <= document.querySelector('#pt').clientWidth + 1")
    if name == "reconnecting":
        assert P.js(VIS, ".pt-recon")
    if name == "error":
        assert P.js(VIS, ".pt-chalk.k-error [data-act=retry]") and not P.js(VIS, ".pt-bets")
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_title_row_wraps_without_covering_columns_960(env, lang):
    """960 宽、长文案语言：名人堂入口换到标题行第二行时，标题行跟着长高，不压在五列成员上（.pt 是纵向 flex，标题行不许被压扁）。"""
    P = open_party(env, stubs("party_view.long_names"), w=960, h=680, lang=lang)
    r = P.js("""() => { const b = s => document.querySelector(s).getBoundingClientRect();
        return {head: b('#pt .pt-head').bottom, entry: b('.fm-entry').bottom, mems: b('#pt .pt-mems').top}; }""")
    assert r["entry"] <= r["head"] + .5 and r["head"] <= r["mems"], r
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_party_idle_no_loops(env, motion):
    P = open_party(env, stubs(), motion=motion)
    P.p.wait_for_timeout(900)
    r = P.js("""() => document.querySelector('#pt').getAnimations({subtree: true}).filter(a => a.playState === 'running' &&
        (a.effect.getComputedTiming().iterations === Infinity)).length""")
    assert r == 0
    P.close()


# ---------------- 顶栏：客户端 / 阶段 / 对局 合成一个芯片 ----------------
@pytest.mark.parametrize("lang", ["zh", "en", "ja"])
def test_header_status_chip_merged(env, lang):
    b, port = env
    st = fx("state.idle")
    P = E.Page(b, port, None, w=1440, h=900, lang=lang, stub={"state": st}, page="music")
    P.p.wait_for_timeout(600)
    chips = P.js("() => [...document.querySelectorAll('header .chips .chip')].map(c => c.id)")
    assert "c-lcu" not in chips and "c-game" not in chips and "c-party" not in chips and "c-phase" in chips, chips
    for s, want in ((dict(lcu=False, phase="None", game=False), "chip_no_client"), (dict(lcu=True, phase="ChampSelect", game=False), "ChampSelect"),
                    (dict(lcu=True, phase="Lobby", game=True), "InProgress")):
        P.stub["state"] = copy.deepcopy(st); P.stub["state"]["data"].update(s)
        P.p.wait_for_timeout(700)
        txt = P.js("() => document.querySelector('#phase').textContent")
        exp = P.js("k => k.startsWith('chip_') ? t(k) : phaseName(k)", want)
        assert txt == exp, (s, txt, exp)
        assert P.js("() => document.querySelector('#c-phase').classList.contains('on')") == s["lcu"]
        aria = P.js("() => document.querySelector('#c-phase').getAttribute('aria-label') || ''")
        if s["lcu"]:
            assert aria.startswith(P.js("() => t('chip_client')")), aria
    P.close()
