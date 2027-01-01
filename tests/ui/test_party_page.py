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
from ui_wait import quiet  # noqa: E402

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
        assert rows == [f"押中 +{s['win_if_right']}" for s in m["stakes"]], m["id"]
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
    assert "+90" in pv and "手续费 −4" in pv and "实得 +86" in pv and "多 10" in pv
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
    assert "借入 40 并押注" in P.js("() => document.querySelector('.pt-dlg').innerText")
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
    assert "有欠款时无法借款" in P.js("() => document.querySelector('[data-m=dmg] .pt-merr').textContent")
    P.close()


def test_coin_board_marks_and_hidden(env):
    P = open_page(env, stubs(board="coin_board.hidden"))
    rows = P.js("() => [...document.querySelectorAll('.pt-brow')].map(r => [r.className, r.querySelector('.bal').textContent])")
    assert any("hid" in c and "未公开" in b for c, b in rows)
    assert "未公开" in rows[-1][1]
    P.close()
    P = open_page(env, stubs())
    assert P.js("() => [!!document.querySelector('.pt-brow.most .pt-spool'), !!document.querySelector('.pt-brow.least .pt-loose')]") == [True, True]
    # UI 刷新 2.2：今日手续费 / 与队友输赢 从币榜卡移进"明细"抽屉
    P.p.click(".pt-earn [data-act=ledger]")
    P.p.wait_for_function("() => document.querySelector('.pt-dwbd .pt-fees')")
    assert "今日手续费 −7" in P.js("() => document.querySelector('.pt-dwbd').innerText")
    P.close()


@pytest.mark.parametrize("lang", ["es", "en", "zh"])
def test_vs_names_keep_priority_at_960(env, lang):
    """发布备注 5：es 960"我对每个队友"一栏名字只剩 1 个字。名字和今日净额不截，先截"今日赢 / 输"说明（title 里有全文）。"""
    P = open_page(env, stubs(), w=960, lang=lang)
    P.p.click(".pt-earn [data-act=ledger]")          # UI 刷新 2.2：这一栏在明细抽屉里
    P.p.wait_for_function("() => document.querySelector('.pt-dwbd .pt-vsr')")
    rows = P.js("""() => [...document.querySelectorAll('.pt-vsr .l1')].map(l => { const n = l.querySelector('.nm'), b = l.querySelector('.td b'), x = l.querySelector('.td .tx');
        return {nm: n.textContent, cut: n.scrollWidth - n.clientWidth, net: b.scrollWidth - b.clientWidth, over: l.scrollWidth - l.clientWidth, tip: x.title === x.textContent}; })""")
    assert rows and all(r["cut"] <= 0 and r["net"] <= 0 and r["over"] <= 0 and r["tip"] for r in rows), rows
    P.close()


def test_knot_marks_party_tab_until_visited(env):
    """N1 第 2 条：切换器删除后，"组排未读"粉色线结挂在配乐屏左缘的接缝把手上（同样的触发条件），把手的 aria-label / title 一并说明。"""
    P = open_page(env, stubs(), page="music")
    assert P.js("() => !document.querySelector('.pt-knot').hidden")          # 压注开放，不在组排页
    k = P.js("""() => { const k = document.querySelector('.pt-knot'), h = document.querySelector('#scr-music .seam-handle'), kr = k.getBoundingClientRect(),
        eye = h.querySelector('.eye').getBoundingClientRect(), st = h.querySelector('.st').getBoundingClientRect();
        return {inHandle: k.parentElement === h, label: h.getAttribute('aria-label'), title: h.title, tab: !!document.querySelector('#tab-party, #navsw'),
                cx: kr.left + kr.width / 2, cy: kr.top + kr.height / 2, stx: st.left + st.width / 2, eyeTop: eye.top, left: kr.left}; }""")
    assert k["inHandle"] and not k["tab"], k
    assert k["label"].endswith("组排有新动态") and k["title"] == k["label"] and "Ctrl+2" in k["label"], k
    assert abs(k["cx"] - k["stx"]) <= 1.5 and k["cy"] < k["eyeTop"] and k["left"] >= 0, k   # 打在平针上、针眼上方、不出界
    P.js("() => NAV.go('party', 'key')")
    P.p.wait_for_timeout(500)
    assert P.js("() => document.querySelector('.pt-knot').hidden")
    assert not P.js("() => document.querySelector('#scr-music .seam-handle').getAttribute('aria-label')").endswith("组排有新动态")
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
    t0 = P.js("() => MO.now()")                # 按共享时钟等够 3.2s（见 test_idle_f3.idle）
    P.p.wait_for_timeout(3200)
    P.p.wait_for_function("t => MO.now() >= t", arg=t0 + 3200, timeout=30000)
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


# ---------- U5 r2（gate U5 合并复审 B1–B4、N1–N10、PM 终审） ----------

def test_settled_rows_drop_if_right(env):
    """B1：结算后注码行不再挂"压对 +X"（无论是刚结算还是直接打开已结算的页面）。"""
    P = open_page(env, stubs("party_view.locked"))
    assert P.js("() => document.querySelectorAll('.pt-st .ifr').length") > 0
    bump(P, party_view=fx("party_view.settled"))
    P.p.wait_for_function("() => document.querySelector('.pt-bets').dataset.state === 'settled'")
    assert P.js("() => document.querySelectorAll('.pt-st .ifr').length") == 0
    assert "压对" not in P.js("() => document.querySelector('.pt-mkts').innerText")
    assert "压对" not in P.js("() => [...document.querySelectorAll('.pt-st')].map(e => e.getAttribute('aria-label')).join()")
    P.close()
    P = open_page(env, stubs("party_view.settled"))
    assert P.js("() => document.querySelectorAll('.pt-st').length") > 0
    assert P.js("() => document.querySelectorAll('.pt-st .ifr').length") == 0
    P.close()


@pytest.mark.parametrize("view", ["lobby", "locked", "settled"])
def test_knot_not_lit_on_startup(env, view):
    """B2：在配乐页启动，已在线的队友不算"新上线"；之后真有队友上线才亮。"""
    P = open_page(env, stubs("party_view." + view), page="music")
    assert P.js("() => document.querySelector('.pt-knot').hidden"), view
    v = fx("party_view." + view)
    v["data"]["members"].append({"pid": "p-new", "name": "新来的", "seamstress": True, "old": False, "me": False})
    bump(P, party_view=v)
    P.p.wait_for_function("() => !document.querySelector('.pt-knot').hidden")
    P.close()


def _bet_first_stake():
    r = fx("bet_place.ok")
    m = r["data"]["view"]["bets"]["markets"][2]
    m["stakes"].insert(0, {"pid": "me", "name": "George", "me": True, "amount": 30, "synced": True, "win_if_right": 28, "fee_if_right": 2, "lose_max": 60})
    m.update(pool=60, mine=30, win_if_right=28, fee_if_right=2, **{"from": [{"name": "金克斯大王", "amount": 30}]})
    r["data"]["balance"] = 1210
    return r


NEEDLE = """() => { const c = [...document.querySelectorAll('.mo-layer clipPath')].find(e => /^mo-c/.test(e.id)); if (!c) return null;
  const g = c.parentNode, m = /translate\\(([-\\d.]+) ([-\\d.]+)\\)/.exec(g.getAttribute('transform') || ''), b = document.querySelector('.pt-mkt[data-m=both] .pt-form button').getBoundingClientRect();
  const cross = g.querySelector('g[stroke]'), cb = cross && cross.getBoundingClientRect();
  return {dy: m ? +m[2] : 0, by: b.top, cross: cb && cb.width ? [cb.left + cb.width / 2, cb.top + cb.height / 2] : null, b: [b.left, b.top, b.right, b.bottom]}; }"""


def test_press_needle_follows_the_button(env):
    """B3：第一注插入新行、按钮下移时，扎针整组每帧跟着按钮平移；收尾的十字针落在按钮上。"""
    P = open_page(env, stubs(bet_place=_bet_first_stake()))
    P.p.fill("#pt-in-both", "30")
    P.p.wait_for_function("() => !document.querySelector('[data-m=both] .pt-prev').hidden")
    P.js("() => { window.__moManual = true; }")
    y0 = P.js("() => document.querySelector('.pt-mkt[data-m=both] .pt-form button').getBoundingClientRect().top")
    P.p.click(".pt-mkt[data-m=both] .pt-form button")
    P.p.wait_for_function("() => document.querySelectorAll('[data-m=both] .pt-st').length === 2")
    moved, crossed = False, []
    for _ in range(40):
        P.adv(16)
        n = P.js(NEEDLE)
        if n is None:
            break
        assert abs(n["dy"] - (n["by"] - y0)) < 1, n          # 整组平移 = 按钮的位移
        moved = moved or n["by"] - y0 > 20
        if n["cross"]:
            crossed.append(n)
    assert moved and crossed
    x, y = crossed[-1]["cross"]
    l, t_, r, b = crossed[-1]["b"]
    assert l - 6 <= x <= r + 6 and t_ - 6 <= y <= b + 6, crossed[-1]      # 十字针落在按钮上（不再在上方 24px 的空白处）
    P.close()


def test_press_needle_goes_away_under_loan_modal(env):
    """N6：借款确认框弹出时，扎针不画在遮罩上面。"""
    P = open_page(env, stubs(bet_place=fx("bet_place.insufficient")))
    P.p.fill("#pt-in-both", "60")
    P.js("() => { window.__moManual = true; }")
    P.p.click(".pt-mkt[data-m=both] .pt-form button")
    P.p.wait_for_selector(".pt-dlg.on")
    P.adv(32)
    assert P.js(NEEDLE) is None
    assert P.js("() => document.querySelectorAll('.mo-layer clipPath[id^=mo-c]').length") == 0
    P.close()


def test_lite_lock_is_opacity_only(env):
    """B4：lite 锁定时封口线不滑动（位置第 0 帧就是终点），盘口区只有 opacity 动画 / 过渡。"""
    P = open_page(env, stubs(), motion="lite", manual=True)
    bump(P, party_view=fx("party_view.locked"))
    P.p.wait_for_function("() => document.querySelector('.pt-lockseam')")
    tops = []
    for _ in range(12):
        tops.append(P.js("() => document.querySelector('.pt-lockseam').getBoundingClientRect().top"))
        props = P.js("""() => document.querySelector('.pt-mkts').getAnimations({subtree: true}).flatMap(a =>
          a.transitionProperty ? [a.transitionProperty] : a.effect.getKeyframes().flatMap(k => Object.keys(k).filter(x => !['offset', 'computedOffset', 'easing', 'composite'].includes(x))))""")
        assert set(props) <= {"opacity", "color", "background-color", "border-top-color", "border-right-color", "border-bottom-color", "border-left-color",
                              "outline-color", "caret-color", "column-rule-color", "text-decoration-color", "text-emphasis-color", "fill", "stroke"}, props
        P.adv(16)
    assert max(tops) - min(tops) < 1, tops
    P.close()


def test_friends_above_the_fold_1440(env):
    """N7 / PM：1440×900 下好友卡整张在底栏以上（含有欠款、清单更长时）。"""
    for view, coins in [("party_view.open", "coins.normal"), ("party_view.in_debt", "coins.debt")]:
        P = open_page(env, stubs(view, coins=coins))
        P.p.wait_for_function("() => document.querySelector('.pt-fr')")
        assert P.js("() => document.querySelector('.pt-friends').getBoundingClientRect().bottom <= document.querySelector('footer').getBoundingClientRect().top"), view
        P.close()


def test_ledger_available_loan_subtracts_debt(env):
    """N1 / PM：明细抽屉写"借款额度 620"+"现在可借"（有欠款 = 0 + 还清前无法借款；本局已借 40 → 580）。"""
    def ledger(coins):
        P = open_page(env, stubs(coins=coins))
        P.p.click(".pt-earn [data-act=ledger]")
        P.p.wait_for_function("() => document.querySelector('.pt-dwbd .pt-ltop')")
        kv = P.js("() => Object.fromEntries([...document.querySelectorAll('.pt-dwbd .pt-kv')].map(e => [e.querySelector('.k').textContent, e.lastChild.textContent]))")
        txt = P.js("() => document.querySelector('.pt-dwbd').innerText")
        P.close()
        return kv, txt
    kv, txt = ledger("coins.debt")
    assert kv["借款额度"] == "620" and kv["现在可借"] == "0" and "还清前无法借款" in txt, kv
    assert "可借额度" not in txt
    kv, _ = ledger("coins.loan_pending")
    assert kv["现在可借"] == "580", kv
    kv, txt = ledger("coins.normal")
    assert kv["现在可借"] == kv["借款额度"] and "还清前" not in txt


def test_ledger_repay_disabled_reads_disabled_and_focus_lands(env):
    """N2：余额 0 时"全部还清"不再是实心按钮；N9：还款后焦点落在抽屉里（余额），不丢。"""
    P = open_page(env, stubs("party_view.in_debt", coins="coins.debt", state="state.debt"))
    P.p.click(".pt-earn [data-act=ledger]")
    P.p.wait_for_function("() => document.querySelector('.pt-repay')")
    st = P.js("() => { const b = document.querySelector('.pt-repay .btn.fill'); const c = getComputedStyle(b); return [b.disabled, c.backgroundImage, c.borderStyle]; }")
    assert st == [True, "none", "dashed"], st
    P.close()
    co = fx("coins.debt")
    co["data"]["balance"] = 1000
    st = stubs("party_view.in_debt", coins="coins.debt", state="state.debt", loan_repay=fx("loan_repay.full"))
    st["coins"] = co
    P = open_page(env, st)
    P.p.click(".pt-earn [data-act=ledger]")
    P.p.wait_for_function("() => document.querySelector('.pt-repay')")
    P.stub["coins"] = fx("coins.normal")
    P.p.click(".pt-repay .btn.fill")
    P.p.wait_for_function("() => !document.querySelector('.pt-repay')")
    P.p.wait_for_timeout(100)
    assert P.js("() => document.activeElement && document.activeElement.classList.contains('pt-ltop') && document.querySelector('.pt-panel').contains(document.activeElement)")
    P.close()


def test_stake_input_takes_whole_numbers_only(env):
    """N3："1.5" 不再变成 15、"−5e3.7" 不再变成 537：原样留着并提示；0 提交有提示；全角数字照常。"""
    P = open_page(env, stubs())
    for bad in ["1.5", "-5e3.7", "12a"]:
        P.p.fill("#pt-in-dmg", bad)
        assert P.js("() => document.querySelector('#pt-in-dmg').value") == bad
        assert "只能填整数" in P.js("() => document.querySelector('[data-m=dmg] .pt-merr').textContent")
        assert P.js("() => document.querySelector('#pt-in-dmg').getAttribute('aria-invalid')") == "true"
        P.p.click(".pt-mkt[data-m=dmg] .pt-form button")
    quiet(P.p, 300, "不是整数：本地就拦下，不该发 bet_preview / bet_place")
    assert not [a for n, a in P.calls if n in ("bet_preview", "bet_place")]
    P.p.fill("#pt-in-dmg", "0")
    P.p.click(".pt-mkt[data-m=dmg] .pt-form button")
    assert "最少押" in P.js("() => document.querySelector('[data-m=dmg] .pt-merr').textContent")
    quiet(P.p, 300, "押 0：本地就拦下，不该发 bet_place")
    assert not [a for n, a in P.calls if n == "bet_place"]
    P.p.fill("#pt-in-dmg", "５０")
    P.p.wait_for_function("() => !document.querySelector('.pt-mkt[data-m=dmg] .pt-prev').hidden")
    assert [a for n, a in P.calls if n == "bet_preview"][-1] == {"market": "dmg", "add": 50}
    assert P.js("() => document.querySelector('[data-m=dmg] .pt-merr').textContent") == ""
    P.close()


def test_insufficient_beyond_loan_room_says_how_much(env):
    """N4：差额超过能借的数时补一句"最多可借 420"。"""
    r = fx("bet_place.insufficient")
    r["extra"].update(need=500, loan_room=420)
    P = open_page(env, stubs(bet_place=r))
    P.p.fill("#pt-in-both", "900")
    P.p.click(".pt-mkt[data-m=both] .pt-form button")
    P.p.wait_for_function("() => document.querySelector('[data-m=both] .pt-merr').textContent")
    msg = P.js("() => document.querySelector('[data-m=both] .pt-merr').textContent")
    assert "还差 500" in msg and "最多可借 420" in msg, msg
    assert not P.js("() => !!document.querySelector('.pt-dlg')")
    P.close()


def test_settle_numbers_roll_with_the_cloth(env):
    """N5：结算横幅的数字和布片同时开始滚，不在"−0"上停 --d-cloth。"""
    P = open_page(env, stubs("party_view.locked"), manual=True)
    bump(P, party_view=fx("party_view.settled"))
    P.p.wait_for_function("() => !document.querySelector('.pt-banner').hidden")
    P.adv(96)
    assert P.js("() => document.querySelector('.pt-my b').textContent") not in ("−0", "0", "+0")
    P.adv(1200)
    assert P.js("() => document.querySelector('.pt-my b').textContent") == "−50"
    P.close()


def test_fee_paren_does_not_wrap_and_locked_said_once(env):
    """N8：en "(fee −4)" 用不换行空格、横幅里的手续费不折行；N10：锁定态计时位不再重复"已锁定"。"""
    P = open_page(env, stubs(), w=960, lang="en")
    assert "(fee −4)" in P.js("() => document.querySelector('.pt-mkt[data-m=dmg] .pt-mine').textContent")
    P.close()
    P = open_page(env, stubs("party_view.settled"), w=960, lang="en")
    assert P.js("() => [...document.querySelectorAll('.pt-bnl small')].every(e => getComputedStyle(e).whiteSpace === 'nowrap' && e.textContent.includes(' '))")
    P.close()
    P = open_page(env, stubs("party_view.locked"))
    assert P.js("() => document.querySelector('.pt-timer').textContent") == ""
    assert P.js("() => document.querySelector('.pt-pill').textContent") == "已锁定"
    P.close()


def _layers(P):
    """CDP LayerTree：整棵合成层树（开 LayerTree 之后截一张图逼出一帧，等第一次 layerTreeDidChange）。"""
    cdp = P.ctx.new_cdp_session(P.p)
    got = []
    cdp.on("LayerTree.layerTreeDidChange", lambda e: got.append(e.get("layers") or []))
    cdp.send("LayerTree.enable")
    for _ in range(40):
        P.p.screenshot()
        if got and got[-1]:
            break
        P.p.wait_for_timeout(25)
    assert got and got[-1], "没拿到合成层树"
    return cdp, got[-1]


@pytest.mark.parametrize("dpr", [1, 2])
@pytest.mark.parametrize("w", [1280, 1440])
@pytest.mark.parametrize("theme", ["", "ink", "blue-white"])
def test_market_glyph_is_its_own_layer(env, theme, w, dpr):
    """押注卡上 18px 的市场字形（.pt-glyph，512 视框缩到 18px）三个各自单独一层（will-change），层就是字形本身那 18×18。

    起因（PR 178 的 test_nav_enter_identity[classic-lite] 偶发红）：字形在 y = 464.078 这种小数位置、跟整张卡画在页面那一层里；
    切页第 0 帧整页重画，这块图块随机落进两种光栅结果（第一个字形上半部 13 级、31 个像素）。只把位置取整不够（本地压测照样翻）；
    字形自己一层后，它本身不变就不跟着页面重新光栅化，结果只有一种。"""
    b, port = env
    init = (lambda S0: S0["general"].update(ui_theme=theme)) if theme else None
    P = E.Page(b, port, None, w=w, h=900, stub=stubs(), page="party", dpr=dpr, init=init)
    P.p.wait_for_function("() => document.querySelector('#pt .pt-mem') && window.PARTYUI && PARTYUI._S.rev === 1 && !PARTYUI._S.loading")
    P.p.wait_for_timeout(300)
    rects = P.js("() => [...document.querySelectorAll('#pt .pt-glyph')].filter(g => g.getClientRects().length)"
                 ".map(g => { const r = g.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })")
    assert len(rects) == 3, rects
    cdp, layers = _layers(P)
    pos = lambda l: ((l.get("transform") or [0] * 16)[12] + l.get("offsetX", 0), (l.get("transform") or [0] * 16)[13] + l.get("offsetY", 0))
    for x, y, gw, gh in rects:
        own = [l for l in layers if l.get("drawsContent") and (l.get("width"), l.get("height")) == (gw, gh)
               and abs(pos(l)[0] - x) < 1 and abs(pos(l)[1] - y) < 1]
        assert len(own) == 1, ("字形没有自己的一层", (x, y), [(l.get("width"), l.get("height"), pos(l)) for l in layers if l.get("drawsContent")])
        why = cdp.send("LayerTree.compositingReasons", {"layerId": own[0]["layerId"]}).get("compositingReasons") or []
        assert any("will-change" in r for r in why), why
    P.close()
