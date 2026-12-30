"""R-007 D1 ④：设置 › 组排同步「选人时弹出押注小窗」一行（flowset.js betsMiniRow）。

紧跟「组排时开启押注」；押注关着整行置灰、控件不可点、tooltip 说原因；开关走自动保存（settings_patch general.bets_mini）；
「预览位置」调 bets_mini_preview，「恢复默认位置」调 bets_mini_reset_pos；五种语言都有文案。"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "flow_tester"))
import fx_env as F  # noqa: E402
import test_shell as TS  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

ROW = "#setbody .fr.fx-sub[data-id='bets_mini']"


def calls(P, name):
    return [a for n, a in P.calls if n == name]


def test_row_sits_under_bets_enabled_and_saves(env):
    P = F.page(env, general={"bets_enabled": True, "bets_mini": False},
               bets_mini_preview=F.ok(True), bets_mini_reset_pos=F.ok(True))
    TS.open_sec(P, "party")
    prev = P.js(f"() => document.querySelector(\"{ROW}\").previousElementSibling.querySelector('b').textContent")
    assert prev == "组排时开启押注"
    assert P.js(f"() => document.querySelector(\"{ROW} b\").textContent") == "选人时弹出押注小窗"
    assert not P.js(f"() => document.querySelector(\"{ROW}\").classList.contains('dim')")
    P.p.click(f"{ROW} label.sw")
    for _ in range(50):
        if any(a["path"] == "general.bets_mini" for a in calls(P, "settings_patch")):
            break
        P.p.wait_for_timeout(100)
    assert {"path": "general.bets_mini", "value": True} in calls(P, "settings_patch")
    btns = P.js(f"() => [...document.querySelectorAll(\"{ROW} button\")].map(b => b.textContent)")
    assert btns == ["预览位置", "恢复默认位置"]
    P.p.click(f"{ROW} button >> nth=0")
    P.p.click(f"{ROW} button >> nth=1")
    quiet(P.p, 200, "每个按钮点一次只该发一次")
    wait_until(P.p, lambda: calls(P, "bets_mini_preview") and calls(P, "bets_mini_reset_pos"))
    assert len(calls(P, "bets_mini_preview")) == 1 and len(calls(P, "bets_mini_reset_pos")) == 1
    assert not P.errs
    P.close()


def test_row_greys_out_when_bets_off(env):
    P = F.page(env, general={"bets_enabled": False, "bets_mini": True})
    TS.open_sec(P, "party")
    st = P.js(f"""() => {{ const r = document.querySelector("{ROW}");
      return [r.classList.contains('dim'), r.title, [...r.querySelectorAll('input,button')].every(i => i.disabled)]; }}""")
    assert st == [True, "先打开上面的「组排时开启押注」", True]
    # 打开押注 → 这一行立刻可用
    P.js(f"() => document.querySelector(\"{ROW}\").previousElementSibling.querySelector('label.sw').click()")
    st = P.js(f"""() => {{ const r = document.querySelector("{ROW}");
      return [r.classList.contains('dim'), r.title, [...r.querySelectorAll('input,button')].some(i => i.disabled)]; }}""")
    assert st == [False, "", False]
    P.close()


@pytest.mark.parametrize("lang", ["en", "es", "ja", "ko"])
def test_row_copy_in_every_language(env, lang):
    P = F.page(env, lang=lang, general={"bets_enabled": True, "language": lang})
    TS.open_sec(P, "party")
    txt = P.js(f"() => document.querySelector(\"{ROW}\").innerText")
    keys = ("set_bets_mini", "set_bets_mini_d", "set_bets_mini_preview", "set_bets_mini_reset")
    want = P.js("ks => ks.map(k => t(k))", list(keys))
    for k, w in zip(keys, want):
        assert w and w != k and w in txt, (k, w)
    # 行内不横向溢出（1440 宽）
    assert P.js(f"() => {{ const r = document.querySelector(\"{ROW}\"); return r.scrollWidth <= r.clientWidth + 1; }}")
    P.close()


TOAST_JS = """() => { const seen = []; const o = window.toast; window.toast = m => seen.push(m);
  try { localStorage.removeItem('mini_note_seen'); } catch (e) {}
  miniNote({id: 42, why: 'lock', lost: [{market: 'dmg', add: 50}, {market: 'both', add: 10}]});
  miniNote({id: 42, why: 'lock', lost: [{market: 'dmg', add: 50}]});
  miniNote({id: 43, why: 'quit', lost: [{market: 'tank', add: 100}]});
  miniNote({id: 44, why: 'user', lost: [{market: 'tank', add: 10}]});
  window.toast = o; return seen; }"""


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_main_window_void_toast_says_why_and_counts(env, lang):
    """QA 低-4：主窗口作废提示按原因分（开局 / 上次退出 / 收起……），同一个 id 只提示一次；en / es 多笔用复数句。"""
    P = F.page(env, lang=lang, general={"language": lang})
    seen = P.js(TOAST_JS)
    assert len(seen) == 3 and len(set(seen)) == 3, seen
    want = P.js("""l => ['mini_void_toast_lock', 'mini_void_toast_quit', 'mini_void_toast_user'].map(k => I18N[l][k])""", lang)
    assert all(want), want
    if lang == "en":
        assert " were sent" in seen[0] and "started" in seen[0] and "quit" in seen[1] and " was sent" in seen[2], seen
    if lang == "es":
        assert "anuladas" in seen[0] and "anulada," in seen[2], seen
    if lang == "zh":
        assert seen[0].startswith("开局时") and seen[1].startswith("上次退出") and seen[2].startswith("收起押注小窗时"), seen
    P.close()
