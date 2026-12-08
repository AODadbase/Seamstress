"""U5 组排页主体（party.js；plan E.9 / E.7 / E.7b / E.6b）的浏览器测试。

真实的 seamstress/ui/index.html + party.js，/api/** 用 tests/fixtures/ui 的夹具（F.2 的做法）。state 的 party_rev 一变，
页面就重新拉 party_view（同真实的 250ms 轮询）。时钟用 motion.js 的 __moManual + __moAdv 冻结推进。
"""
import copy
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

FX = os.path.join(E.ROOT, "tests", "fixtures", "ui")
STATES = ["no_relay", "old_relay", "solo", "lobby", "open", "locked", "settling", "settled", "cancelled", "reconnecting", "error"]   # E.9 状态全集
RAW = re.compile(r"\b(pt|bets|bet|err|board|party|loan|coin|rc|nav)_[a-z0-9_]+\b|undefined|NaN|\bnull\b|\{[a-z]+\}")


def fx(name):
    with open(os.path.join(FX, name + ".json"), encoding="utf-8") as f:
        return copy.deepcopy(json.load(f))


def stubs(view="party_view.open", board="coin_board.three", coins="coins.normal", state="state.idle", **extra):
    st = fx(state)
    st["data"] = dict(st["data"], party_rev=1)
    d = {"state": st, "party_view": fx(view) if isinstance(view, str) else view, "coin_board": fx(board), "coins": fx(coins),
         "friends": fx("friends.list"), "bet_preview": fx("bet_preview.ok"), "bet_place": fx("bet_place.ok"),
         "friend_profile": fx("friend_profile.online"), "ach_get": fx("ach_get.got"), "friend_view_log": {"ok": True, "data": {}}}
    d.update(extra)
    return d


def bump(P, **kw):
    P.stub.update(kw)
    P.stub["state"]["data"]["party_rev"] += 1


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def open_page(env, st, w=1440, lang="zh", page="party", motion="full", manual=False):
    b, port = env
    P = E.Page(b, port, None, w=w, h=900, lang=lang, stub=st, page=page, motion=motion, manual=manual)
    P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.PARTYUI && PARTYUI._S.rev === 1 && !PARTYUI._S.loading")
    P.p.wait_for_timeout(300)
    return P


def pt_text(P):
    return P.js("() => document.querySelector('#pt').innerText + '\\n' + document.querySelector('#pt-cap').innerText")


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("w", [1440, 960])
def test_every_state_renders_clean(env, w, lang):
    """E.9 的 11 个状态：没有 undefined / NaN / 内部键名，960 不横向溢出；每个状态的胶囊文字不同于"接口错误"以外的兜底。"""
    seen = set()
    for name in STATES:
        P = open_page(env, stubs("party_view." + name), w=w, lang=lang)
        txt = pt_text(P)
        assert not RAW.search(txt), (name, RAW.search(txt).group(0))
        assert not P.js("() => document.querySelector('#pt').scrollWidth > document.querySelector('#pt').clientWidth + 1"), name
        pill = P.js("() => document.querySelector('.pt-pill').textContent")
        assert pill, name
        seen.add((pill, P.js("() => document.querySelector('.pt-bets').dataset.state")))
        P.close()
    assert len({s for _, s in seen}) == 7          # closed / open / locked / settling / settled / cancelled / error


def test_rows_show_win_if_right_and_fee_copy(env):
    P = open_page(env, stubs())
    v = fx("party_view.open")["data"]
    for m in v["bets"]["markets"]:
        rows = P.js(f"() => [...document.querySelectorAll('.pt-mkt[data-m={m['id']}] .pt-st .ifr')].map(e => e.textContent)")
        assert rows == [f"压对 +{s['win_if_right']}" for s in m["stakes"]], m["id"]
    mine = P.js("() => document.querySelector('.pt-mkt[data-m=dmg] .pt-mine').textContent")
    assert "+76" in mine and "手续费 −4" in mine and "从 Sona酱 赢 30" in mine
    assert "5% 手续费（最少 1）" in P.js("() => document.querySelector('.pt-rules').textContent")
    assert "2 倍" in P.js("() => document.querySelector('.pt-mkt[data-m=both] .pt-mdesc').textContent")
    P.close()


def test_unsynced_row_is_marked_sending(env):
    P = open_page(env, stubs("party_view.open_unsynced"))
    assert P.js("() => [...document.querySelectorAll('.pt-st.unsynced .ifr')].map(e => e.textContent)") == ["发送中"]
    P.close()


def test_preview_debounced_then_place(env):
    P = open_page(env, stubs())
    P.p.fill("#pt-in-dmg", "10")
    P.p.wait_for_function("() => !document.querySelector('.pt-mkt[data-m=dmg] .pt-prev').hidden")
    assert [a for n, a in P.calls if n == "bet_preview"][-1] == {"market": "dmg", "add": 10}
    pv = P.js("() => document.querySelector('.pt-mkt[data-m=dmg] .pt-prev').textContent")
    assert "+90" in pv and "手续费 −4" in pv and "到手 +86" in pv and "多 10" in pv
    P.p.click(".pt-mkt[data-m=dmg] .pt-form button")
    P.p.wait_for_function("() => document.querySelector('#pt-in-dmg').value === ''")
    assert [a for n, a in P.calls if n == "bet_place"] == [{"market": "dmg", "add": 10, "borrow": False}]
    assert P.js("() => document.querySelector('.pt-mkt[data-m=dmg] .pt-prev').hidden")
    P.close()


def test_insufficient_opens_loan_confirm(env):
    P = open_page(env, stubs(bet_place=fx("bet_place.insufficient")))
    P.p.fill("#pt-in-both", "60")
    P.p.click(".pt-mkt[data-m=both] .pt-form button")
    P.p.wait_for_selector(".pt-dlg.on")
    assert "借 40 押上" in P.js("() => document.querySelector('.pt-dlg').innerText")
    assert P.js("() => document.activeElement.textContent") == "取消"          # 默认焦点在"取消"
    P.p.keyboard.press("Escape")
    assert not P.js("() => !!document.querySelector('.pt-dlg')")
    assert P.js("() => document.activeElement === document.querySelector('.pt-mkt[data-m=both] .pt-form button')")
    P.stub["bet_place"] = fx("bet_place.ok")
    P.p.click(".pt-mkt[data-m=both] .pt-form button")
    P.p.wait_for_function("() => document.querySelectorAll('[data-m=both] .pt-merr')[0].textContent === ''")
    P.close()


def test_in_debt_error_copy(env):
    P = open_page(env, stubs("party_view.in_debt", coins="coins.debt", state="state.debt", bet_place=fx("bet_place.in_debt")))
    assert not P.js("() => document.querySelector('.pt-debt').hidden")
    assert P.js("() => document.querySelector('.pt-debt b').textContent") == "132"
    assert "欠款 132" in P.js("() => document.querySelector('.pt-earn').innerText")
    P.p.fill("#pt-in-dmg", "100")
    P.p.click(".pt-mkt[data-m=dmg] .pt-form button")
    P.p.wait_for_function("() => document.querySelector('[data-m=dmg] .pt-merr').textContent")
    assert "有欠款时不能再借" in P.js("() => document.querySelector('[data-m=dmg] .pt-merr').textContent")
    P.close()


def test_coin_board_marks_and_hidden(env):
    P = open_page(env, stubs(board="coin_board.hidden"))
    rows = P.js("() => [...document.querySelectorAll('.pt-brow')].map(r => [r.className, r.querySelector('.bal').textContent])")
    assert any("hid" in c and "未公开" in b for c, b in rows)
    assert "未公开" in rows[-1][1]
    P.close()
    P = open_page(env, stubs())
    assert P.js("() => [!!document.querySelector('.pt-brow.most .pt-spool'), !!document.querySelector('.pt-brow.least .pt-loose')]") == [True, True]
    assert "今日手续费 −7" in P.js("() => document.querySelector('.pt-board').innerText")
    P.close()


def test_knot_marks_party_tab_until_visited(env):
    P = open_page(env, stubs(), page="music")
    assert P.js("() => !document.querySelector('.pt-knot').hidden")          # 压注开放，不在组排页
    P.js("() => NAV.go('party', 'key')")
    P.p.wait_for_timeout(500)
    assert P.js("() => document.querySelector('.pt-knot').hidden")
    P.js("() => NAV.go('music', 'key')")
    P.p.wait_for_timeout(500)
    assert P.js("() => document.querySelector('.pt-knot').hidden")           # 看过了就不是"新"
    P.close()


def test_drawer_trap_yields_to_settings(env):
    P = open_page(env, stubs())
    P.p.click(".pt-fr")
    P.p.wait_for_function("() => document.querySelector('.pt-dwbd .pt-ptop')")
    assert P.js("() => document.querySelector('.pt-panel').contains(document.activeElement)")
    for _ in range(12):
        P.p.keyboard.press("Tab")
        assert P.js("() => document.querySelector('.pt-panel').contains(document.activeElement)")
    P.js("() => openSettings('party')")
    P.p.wait_for_selector("#settings.on")
    P.js("() => document.querySelector('#settings.on button').focus()")
    P.p.keyboard.press("Tab")
    assert P.js("() => document.querySelector('#settings').contains(document.activeElement)")   # 陷阱让位给更高的弹窗
    P.p.keyboard.press("Escape")
    assert not P.js("() => document.querySelector('#settings').classList.contains('on')")
    assert not P.js("() => document.querySelector('.pt-dw').hidden")                            # Esc 只关最上层
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => document.querySelector('.pt-dw').hidden")
    assert P.js("() => document.activeElement && document.activeElement.classList.contains('pt-fr')")
    P.close()


def test_teammate_light_up_on_shared_clock_then_idle(env):
    v0 = fx("party_view.open")
    v0["data"]["members"][1]["seamstress"] = False
    P = open_page(env, stubs(v0), manual=True)
    bump(P, party_view=fx("party_view.open"))
    P.p.wait_for_function("() => document.querySelector('.pt-av.lighting .r1')")
    P.adv(300)
    assert P.js("() => +document.querySelector('.pt-av.lighting .r1').getAttribute('stroke-dashoffset')") > 0     # 走到一半
    P.adv(1200)
    P.js("() => { window.__moManual = false; document.getAnimations().forEach(a => a.play()); }")   # 冻结时暂停的动画不会进入 finished；放开时钟让收尾回调跑完
    P.p.wait_for_timeout(600)
    assert P.js("() => document.querySelectorAll('.pt-av.lighting, .pt-av .r1, .mo-mist').length") == 0
    assert P.js("() => [document.querySelector('#scr-party').getAnimations({subtree: true}).filter(a => a.playState === 'running').length, MO.activeCount()]") == [0, 0]
    P.close()


def test_lock_and_settle_end_in_static_state(env):
    P = open_page(env, stubs(), manual=True)
    bump(P, party_view=fx("party_view.locked"))
    P.p.wait_for_function("() => document.querySelector('.pt-lockseam')")
    P.adv(1200)
    assert P.js("() => [...document.querySelectorAll('.pt-ltag')].map(e => e.textContent)") == ["已锁定"] * 3
    assert P.js("() => document.querySelectorAll('.pt-lockseam .rc-needle').length") == 0
    bump(P, party_view=fx("party_view.settled"))
    P.p.wait_for_function("() => !document.querySelector('.pt-banner').hidden")
    P.adv(1600)
    assert P.js("() => document.querySelector('.pt-my b').textContent") == "−50"
    assert P.js("() => [document.getAnimations().filter(a => a.playState === 'running').length, MO.activeCount()]") == [0, 0]
    P.close()


def test_idle_three_seconds_no_loops(env):
    P = open_page(env, stubs())
    P.p.wait_for_timeout(3200)
    assert P.js("() => document.getAnimations().filter(a => a.playState === 'running').length") == 0
    assert P.js("() => MO.activeCount()") == 0
    # 配乐屏（看不见、inert）上的 spin 被 .screen[inert] 规则停住（paused），不算空闲循环；组排屏自己一个无限循环都没有
    assert P.js("() => document.querySelector('#scr-party').getAnimations({subtree: true}).filter(a => a.effect.getTiming().iterations === Infinity).length") == 0
    assert P.js("() => document.querySelector('#scr-music').getAnimations({subtree: true}).filter(a => a.playState === 'running').length") == 0
    P.close()


def test_motion_off_has_no_animation(env):
    v0 = fx("party_view.open")
    v0["data"]["members"][1]["seamstress"] = False
    P = open_page(env, stubs(v0), motion="off")
    bump(P, party_view=fx("party_view.locked"))
    P.p.wait_for_function("() => document.querySelector('.pt-lockseam')")
    assert P.js("() => document.getAnimations().filter(a => a.playState === 'running').length + MO.activeCount()") == 0
    assert P.js("() => document.querySelector('#scr-party').getAnimations({subtree: true}).length") == 0
    P.close()


def test_settled_banner_first_and_board_ties(env):
    """结算后横幅排在盘口上面、不再留"压对能赢"预估和"已锁定"布标；币榜并列同名次；手续费 0 不写成 −0。"""
    P = open_page(env, stubs("party_view.settled", board="coin_board.ties"))
    assert P.js("() => document.querySelector('#pt-duels').nextElementSibling === document.querySelector('.pt-banner')")
    assert P.js("() => [...document.querySelectorAll('.pt-mine')].every(e => e.hidden)")
    assert P.js("() => [...document.querySelectorAll('.pt-ltag')].map(e => e.textContent).join('')") == ""
    ranks = P.js("() => [...document.querySelectorAll('.pt-brow .rk')].map(e => e.textContent)")
    assert ranks == ["1", "1", "3", "3"], ranks
    assert "−0" not in P.js("() => document.querySelector('.pt-board').innerText")
    P.close()


def test_board_still_loads_when_party_view_fails(env):
    P = open_page(env, stubs("party_view.error"))
    P.p.wait_for_function("() => document.querySelector('.pt-brow')")
    P.close()
