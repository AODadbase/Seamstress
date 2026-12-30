"""2.2 选歌面板 · 歌单托盘的 UI 线部分（SKILL §5.14，2026-12-17），跑在流程线真的 plbasket.js 上（不造假托盘）。

托盘的 DOM / 行为 / 接口归流程线（ui/plbasket.js：PLBasket.mount(#plb-slot, {scene})、add / remove / has / count / open、window.importLink）。
这里测 UI 线加上去的：#plb-slot.plb-ext 的外观（钉住的布条、缝线上缘、粉笔标题；数字只出现一次）、行尾 ＋ 开关（aria-pressed / ✓ / 托盘里改了跟着变）、
粘贴链接一行（种类 + 场景、导入中、按 code 的人话 + 重试）、行内按钮上的空格、键盘 +、动效档位、空闲零循环、矮窗口。
window.importLink 只在 empty / 没有 message 这两种真接口走不到的错误码上换成假的。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_idle_f3 as I  # noqa: E402
import test_refresh_music as M  # noqa: E402
from ui_wait import quiet, wait_until  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = M.env

PL_URL = "https://music.163.com/#/playlist?id=123456"
SONG_URL = "https://music.163.com/song?id=777"
NE = {"ok": True, "data": [{"id": "n1", "name": "Cloud Song", "artist": "Neb", "sub": "Neb · Album", "duration": 187, "vip": False}]}
OK = {"ok": True, "data": {}}


def search(a):
    return NE if a.get("kind") == "song" else {"ok": True, "data": []}


def page(env, motion="off", w=1440, h=900, lang="zh", pre=(), **kw):
    stubs = {"search": search, "lib_add_song": OK, "pl_suggest_name": {"ok": True, "data": {"name": "大厅歌单"}},
             "add_link": {"ok": True, "data": {"type": "song", "item": {"id": "s9", "name": "Linked Song"}}},
             "pl_sync": {"ok": True, "data": {"job": {"seq": 7}}}, **kw}
    P = M.open_page(env, w=w, h=h, motion=motion, lang=lang, **stubs)
    P.js("(pre) => { sessionStorage.clear(); PLBasket.clear(true); for (const s of pre) PLBasket.add(s); }", [M.SONGS[i] for i in pre])
    return P


def drawer(P, scene="lobby"):
    P.js(f"() => openDrawer('{scene}')")
    P.p.wait_for_selector("#drawer.open")
    P.p.wait_for_timeout(150)


def plus(P, sid, view="pk-main"):
    # 基线 bug #10 起，行内的 ＋ 只在行悬停 / 高亮 / 聚焦时接指针：像真人一样先把指针移到这一行
    row = P.p.locator(f"#{view} .pk-row[data-sid={sid}]")
    row.wait_for()
    row.locator(".info").hover()
    return row.locator(".pk-plb-add")


def toast(P):
    return P.js("() => ({t: document.querySelector('#toast').firstChild ? document.querySelector('#toast').firstChild.textContent : '', "
                "err: document.querySelector('#toast').classList.contains('err')})")


def T(P, key, **kw):
    return P.js("([k, v]) => t(k, v)", [key, kw])


def names(P):
    return [n for n, _ in P.calls]


# ---------------- 外框（#plb-slot.plb-ext） ----------------
# builtin=False：模拟流程线把 plbasket.js 自带的托盘样式收进 #plb-slot:not(.plb-ext) 之后（整张表停用，最坏情况）
@pytest.mark.parametrize("builtin", [True, False])
def test_slot_is_ext_and_ui_styles_win_over_builtin(env, builtin):
    P = page(env, pre=("s1",))
    if not builtin:
        P.js("() => { document.getElementById('plbasket-skin').sheet.disabled = true; }")
    drawer(P)
    g = P.js("""() => { const s = document.querySelector('#plb-slot'), cs = getComputedStyle(s), b = document.querySelector('#plb-slot .plb');
      return {ext: s.classList.contains('plb-ext'), host: s.classList.contains('plb-host'), state: s.dataset.state, pos: cs.position, tf: cs.transform,
              pin: getComputedStyle(s, '::before').content, pin2: getComputedStyle(s, '::after').content,
              seam: getComputedStyle(b, '::before').borderTopStyle, font: getComputedStyle(document.querySelector('#plb-slot .plb-t b')).fontFamily,
              bodyDisp: getComputedStyle(document.querySelector('#plb-slot .plb-body')).display,
              inDrawer: !!s.closest('#drawer'), oldHost: !!document.querySelector('#plb-host, #pk-tray')}; }""")
    assert g["ext"] and g["host"] and g["state"] == "peek" and g["inDrawer"] and not g["oldHost"], g
    assert g["pos"] == "relative" and g["tf"] == "none", g                     # 走文档流，不是 plbasket.js 默认的底部滑层
    assert g["pin"] != "none" and g["pin2"] != "none" and g["seam"] == "dashed", g   # 两枚大头针 + 上缘平针
    assert "Chalk" in g["font"], g                                              # 粉笔标题
    assert g["bodyDisp"] == "none", g                                           # 收起 = 只剩一条
    # 数字只出现一次：托盘自己的"新歌单 · 1 首"，没有另外的徽章
    assert P.js("() => document.querySelector('#plb-slot .plb-t b').textContent") == T(P, "plx_tray_n", n=1)
    assert P.js("() => [...document.querySelectorAll('#pick *')].filter(e => e.children.length === 0 && e.textContent.trim() === '1' && e.offsetParent).length") == 1
    P.p.click("#plb-slot .plb-head")
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "open"
    assert P.js("() => document.querySelector('#plb-slot .plb-head').getAttribute('aria-expanded')") == "true"
    assert P.js("() => getComputedStyle(document.querySelector('#plb-slot .plb-body')).display") == "flex"
    assert not P.errs
    P.close()


def test_mount_on_each_open_with_scene(env):
    P = page(env, pre=("s1",))
    drawer(P, "lobby")
    go = lambda: P.js("() => document.querySelector('#plb-slot .plb-go').textContent")  # noqa: E731
    assert P.js("() => sceneName('lobby')") in go()
    P.js("() => closeDrawer()")
    drawer(P, "dragon")
    assert P.js("() => sceneName('dragon')") in go()
    assert P.js("() => document.querySelectorAll('#plb-slot .plb').length") == 1      # 同一个宿主不重建
    P.close()


def test_new_playlist_opens_tray(env):
    P = page(env)
    drawer(P)
    P.p.click(".pk-new")
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "open"
    assert "pl_create" not in names(P)
    P.close()


# ---------------- 行尾 ＋ 开关 ----------------
def test_plus_toggles_with_aria_pressed_and_check(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 3")
    b = plus(P, "s3")
    b.wait_for()
    assert b.get_attribute("aria-pressed") == "false" and b.inner_text() == "＋" and b.is_visible()
    assert "Song 3" in b.get_attribute("aria-label")
    b.click()
    assert P.js("() => PLBasket._state.items") == [{"id": "s3", "name": "Song 3", "artist": "A", "dur": 200}]
    assert b.get_attribute("aria-pressed") == "true" and b.inner_text() == "✓"
    assert b.get_attribute("aria-label") == T(P, "pk_plb_rm", x="Song 3")
    assert P.js("() => document.querySelector('#plb-slot').dataset.state") == "peek"
    b.click()
    assert P.js("() => PLBasket.count()") == 0
    assert b.get_attribute("aria-pressed") == "false" and b.inner_text() == "＋"
    assert not [n for n in names(P) if n in ("scene_set", "lib_add_song")]
    P.close()


def test_netease_row_plus_adds_song_first_then_basket(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Cloud")
    P.p.locator("#pk-main .pk-row[data-kind=ne-song] .info").first.hover()      # 行悬停后 ＋ 才接指针（基线 bug #10）
    b = P.p.locator("#pk-main .pk-row[data-kind=ne-song] .pk-plb-add")
    b.wait_for()
    b.click()
    P.p.wait_for_function("() => PLBasket.count() === 1")
    assert P.js("() => PLBasket._state.items[0]") == {"id": "n1", "name": "Cloud Song", "artist": "Neb", "dur": 187}
    assert [a for n, a in P.calls if n == "lib_add_song"][0]["id"] == "n1"
    P.p.wait_for_function("() => document.querySelector('#pk-main .pk-row[data-kind=ne-song] .pk-plb-add').getAttribute('aria-pressed') === 'true'")
    P.close()


def test_tray_edits_sync_back_to_plus(env):
    P = page(env, pre=("s2",))
    drawer(P)
    P.p.fill("#q", "Song")
    plus(P, "s2").wait_for()
    assert plus(P, "s2").get_attribute("aria-pressed") == "true"
    assert plus(P, "s1").get_attribute("aria-pressed") == "false"
    P.js("() => PLBasket.add({id: 's1', name: 'Song 1', artist: 'A', dur: 200})")   # 别处放进去（plbasket.js 自己的 API）
    P.p.wait_for_timeout(50)
    assert plus(P, "s1").get_attribute("aria-pressed") == "true"
    P.p.click("#plb-slot .plb-head")
    P.p.click("#plb-slot .plb-row[data-id=s2] .plb-rm")                            # 托盘里移出 → ＋ 跟着变回去
    P.p.wait_for_timeout(50)
    assert plus(P, "s2").get_attribute("aria-pressed") == "false"
    P.p.click("#plb-slot .plb-ft .btn")                                             # 清空
    P.p.wait_for_timeout(50)
    assert plus(P, "s1").get_attribute("aria-pressed") == "false"
    P.p.click("#toast .toast-act")                                                  # 撤销
    P.p.wait_for_timeout(50)
    assert plus(P, "s1").get_attribute("aria-pressed") == "true"
    P.close()


def test_plus_size_and_visible_when_in_basket(env):
    P = page(env, pre=("s1",))
    drawer(P)
    P.p.fill("#q", "Song 1")
    plus(P, "s1").wait_for()
    P.p.mouse.move(2, 2)
    r = P.js("() => document.querySelector('#pk-main .pk-row[data-sid=s1] .pk-plb-add').getBoundingClientRect().toJSON()")
    assert r["width"] >= 24 and r["height"] >= 24
    assert float(P.js("() => getComputedStyle(document.querySelector('#pk-main .pk-row[data-sid=s1] .pk-plb-add')).opacity")) == 1.0
    P.close()


# ---------------- 粘贴链接 ----------------
@pytest.mark.parametrize("url,key", [(PL_URL, "pk_lk_pl"), (SONG_URL, "pk_lk_song"), ("https://163cn.tv/abc", "pk_lk_any"),
                                     ("https://music.163.com/#/album?id=9", "pk_lk_any"),
                                     ("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M", "pk_lk_pl")])
def test_link_row_names_kind_and_scene(env, url, key):
    P = page(env)
    drawer(P)
    P.p.fill("#q", url)
    row = P.p.wait_for_selector("#pk-main .pk-row[data-kind=link]")
    assert row.query_selector(".n").inner_text() == T(P, key, s=P.js("() => sceneName('lobby')"))
    assert url in row.query_selector(".s").inner_text()
    assert [b.inner_text() for b in row.query_selector_all(".pk-acts .btn")] == [T(P, "pk_lk_go")]
    P.close()


def test_link_in_progress_state_and_no_double_import(env):
    P = page(env, pl_sync=lambda a: None)                    # 挂起：一直在导入
    drawer(P)
    P.p.fill("#q", PL_URL)
    P.p.wait_for_selector("#pk-main .pk-row[data-kind=link]")
    P.p.keyboard.press("Enter")
    P.p.wait_for_timeout(80)
    assert P.js("() => document.querySelector('#pk-main .pk-row[data-kind=link]').getAttribute('aria-busy')") == "true"
    assert P.js("() => document.querySelector('.pk-lk-go').disabled")
    assert P.js("() => document.querySelector('#pk-main .pk-row[data-kind=link] .s').textContent") == T(P, "pk_lk_busy")
    assert toast(P)["t"] != T(P, "pk_lk_ing")                # < --d-doherty：还不出进度
    P.p.wait_for_timeout(600)
    assert toast(P)["t"] == T(P, "pk_lk_ing")
    P.p.keyboard.press("Enter")
    P.p.wait_for_timeout(200)
    assert names(P).count("pl_sync") == 1
    P.close()


def test_link_playlist_success_clears_search(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", PL_URL)
    P.p.click(".pk-lk-go")
    P.p.wait_for_function("() => document.querySelector('#q').value === ''")
    assert [a for n, a in P.calls if n == "pl_sync"] == [{"url": PL_URL, "scene": "lobby"}]
    assert toast(P) == {"t": T(P, "pk_lk_ok_pl", s=P.js("() => sceneName('lobby')")), "err": False}
    assert not P.p.query_selector(".pk-lk-err")
    P.close()


def test_link_song_success_sets_scene(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", SONG_URL)
    P.p.click(".pk-lk-go")
    P.p.wait_for_function("() => document.querySelector('#q').value === ''")
    assert {"scene": "lobby", "type": "song", "ref": "s9"} in [a for n, a in P.calls if n == "scene_set"]
    assert toast(P) == {"t": T(P, "pk_lk_ok_song", x="Linked Song", s=P.js("() => sceneName('lobby')")), "err": False}
    P.close()


# 真 importLink 能走到的码：bad_link / wrong_player / album / sync_busy / 后端错误（未知码 → 它自己的 message）
@pytest.mark.parametrize("case", ["bad_link", "wrong_player", "album", "sync_busy", "backend"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_link_error_codes_real_import(env, case, lang):
    url = {"bad_link": "https://example.com/x", "wrong_player": "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M",
           "album": "https://music.163.com/#/album?id=9", "sync_busy": PL_URL, "backend": PL_URL}[case]
    err = {"backend": "network", "sync_busy": "sync_busy"}.get(case)         # sync_busy：后端说另一个歌单还在同步
    P = page(env, lang=lang, **({"pl_sync": {"ok": False, "error": err}} if err else {}))
    drawer(P)
    P.p.fill("#q", url)
    P.p.click(".pk-lk-go")
    P.p.wait_for_selector(".pk-lk-err")
    if case == "backend":
        want, retry = T(P, "plx_link_fail", x="network"), True
    else:
        want, retry = T(P, "pk_lk_e_" + case, p=P.js("() => playerName(curPlayer())")), case == "sync_busy"
    assert want and "{" not in want
    tt = toast(P)
    assert tt["err"] and tt["t"].strip() == want
    line = P.p.locator(".pk-lk-err")
    assert line.get_attribute("role") == "alert" and want in line.inner_text()
    assert (line.locator("button").count() == 1) is retry
    assert (P.p.locator("#toast .toast-act").count() == 1) is retry
    assert P.p.input_value("#q") == url                          # 出错不清空，可以改了再试
    if retry:
        P.stub["pl_sync"] = {"ok": True, "data": {"job": {"seq": 8}}}
        line.locator("button").click()
        P.p.wait_for_function("() => document.querySelector('#q').value === ''")
        assert not toast(P)["err"]
    P.close()


# 真 importLink 走不到的两种（空链接、没有 message 的错误）：只在这里换成假的
@pytest.mark.parametrize("code,msg,key,retry", [("empty", "raw", "pk_lk_e_empty", False), ("", "", "pk_lk_e_other", True)])
def test_link_error_codes_fake_import(env, code, msg, key, retry):
    P = page(env)
    P.js("([c, m]) => { window.importLink = () => Promise.reject(Object.assign(new Error(m), {code: c})); }", [code, msg])
    drawer(P)
    P.p.fill("#q", PL_URL)
    P.p.click(".pk-lk-go")
    P.p.wait_for_selector(".pk-lk-err")
    want = T(P, key)
    assert toast(P)["t"].strip() == want and toast(P)["err"]
    assert (P.p.locator(".pk-lk-err button").count() == 1) is retry
    P.close()


# ---------------- 单击试听 / 双击使用照旧 ----------------
def test_click_preview_double_click_use_unchanged(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 3")
    row = P.p.wait_for_selector("#pk-main .pk-row[data-sid=s3]")
    row.click()
    P.p.wait_for_timeout(300)
    assert names(P).count("preview") == 1
    P.calls.clear()
    P.p.wait_for_timeout(600)
    P.p.locator("#pk-main .pk-row[data-sid=s3] .info").dblclick()
    quiet(P.p, 400, "双击只使用一次：不该再发第二次 scene_set")
    wait_until(P.p, lambda: [a for n, a in P.calls if n == "scene_set"])
    assert [a for n, a in P.calls if n == "scene_set"] == [{"scene": "lobby", "type": "song", "ref": "s3"}]
    assert P.js("() => PLBasket.count()") == 0
    P.close()


# ---------------- 键盘 ----------------
def test_keyboard_plus_key_enter_and_space_on_button(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 2")
    plus(P, "s2").wait_for()
    P.p.keyboard.press("ArrowDown")
    assert P.js("() => document.activeElement.dataset.sid") == "s2"
    P.p.keyboard.press("+")
    assert P.js("() => PLBasket.has('s2')") and plus(P, "s2").get_attribute("aria-pressed") == "true"
    assert P.p.input_value("#q") == "Song 2"                      # + 没有跑进搜索框
    # 用 Tab 走到 ＋（键盘来的焦点才算 :focus-visible；脚本 .focus() 的焦点环取决于上一个焦点，负载高时不稳定）
    P.js("() => document.querySelector('#pk-main .pk-row[data-sid=s2]').focus()")
    for _ in range(6):
        if P.js("() => document.activeElement.classList.contains('pk-plb-add')"):
            break
        P.p.keyboard.press("Tab")
    assert P.js("() => document.activeElement.classList.contains('pk-plb-add') && document.activeElement.closest('.pk-row').dataset.sid") == "s2"
    P.p.keyboard.press("Enter")
    assert not P.js("() => PLBasket.has('s2')")
    P.calls.clear()
    P.p.keyboard.press("Space")                                   # bug fix：行内按钮上的空格 = 按这个按钮，不试听、不跳回搜索框
    assert P.js("() => PLBasket.has('s2')")
    assert P.js("() => document.activeElement.classList.contains('pk-plb-add')")
    P.p.wait_for_timeout(200)
    assert "preview" not in names(P)
    # 焦点环：并行负载下样式重算可能晚一帧，最多等 1s（若真的没有焦点环，这里照样失败）
    P.p.wait_for_function("() => getComputedStyle(document.activeElement).outlineStyle !== 'none'", timeout=1000)
    # 行本身上的空格照旧 = 试听
    P.p.keyboard.press("Shift+Tab")
    P.js("() => document.querySelector('#pk-main .pk-row[data-sid=s2]').focus()")
    P.p.keyboard.press("Space")
    P.p.wait_for_timeout(200)
    assert "preview" in names(P)
    P.close()


# ---------------- 动效 ----------------
@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_plus_motion_by_level(env, motion):
    P = page(env, motion=motion)
    drawer(P)
    P.p.wait_for_timeout(500)
    P.p.fill("#q", "Song 4")
    plus(P, "s4").wait_for()
    P.js("() => { window.__an = []; const o = Element.prototype.animate; Element.prototype.animate = function (k, t) { window.__an.push({k: JSON.stringify(k), d: typeof t === 'object' ? t.duration : t}); return o.call(this, k, t); }; }")
    plus(P, "s4").click()
    P.p.wait_for_timeout(50)
    an = P.js("() => window.__an")
    if motion == "off":
        assert an == []
    else:
        assert an
        D = P.js("() => MO.D")
        for a in an:
            assert "transform" in a["k"] or "opacity" in a["k"]
            assert not any(p in a["k"] for p in ("height", "width", "top", "left", "margin"))
            assert a["d"] in D.values()
            if motion == "lite":
                assert "transform" not in a["k"] and a["d"] <= D["lite"]
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_idle_zero_loops_after_basket_use(env, motion):
    P = page(env, motion=motion)
    drawer(P)
    P.p.fill("#q", "Song")
    plus(P, "s1").wait_for()
    plus(P, "s1").click()
    plus(P, "s2").click()
    P.p.click("#plb-slot .plb-head")
    P.p.click("#plb-slot .plb-head")
    P.p.fill("#q", PL_URL)
    P.p.wait_for_selector(".pk-lk-go")
    assert I.idle(P) == I.QUIET
    P.close()


def test_reduced_motion_no_transitions_on_tray(env):
    P = page(env, motion="lite", pre=("s1",))
    drawer(P)
    tr = P.js("""() => ['#plb-slot', '#plb-slot .plb-chev'].map(s => getComputedStyle(document.querySelector(s)).transitionDuration)""")
    assert all(all(float(x.rstrip("s")) == 0 for x in d.split(", ")) for d in tr), tr      # 不滑、箭头不转
    hp = P.js("() => getComputedStyle(document.querySelector('#plb-slot .plb-head')).transitionProperty")
    assert "transform" not in hp and "all" not in hp, hp                                    # 其余只剩颜色 / 透明度（全局 lite）
    P.close()
    P = page(env, motion="off", pre=("s1",))
    drawer(P)
    assert P.js("() => [...document.querySelectorAll('#plb-slot, #plb-slot *, .pk-plb-add')].every(e => getComputedStyle(e).transitionDuration.split(', ').every(x => parseFloat(x) === 0))")
    P.close()


def test_no_transition_all_on_new_parts(env):
    P = page(env, motion="full", pre=("s1",))
    drawer(P)
    P.p.fill("#q", "Song 1")
    plus(P, "s1").wait_for()
    props = P.js("""() => ['.pk-plb-add', '#plb-slot', '#plb-slot .plb', '#plb-slot .plb-head', '#plb-slot .plb-chev', '#plb-slot .plb-n']
                      .map(s => { const c = getComputedStyle(document.querySelector(s)); return [s, c.transitionProperty, c.transitionDuration]; })""")
    for sel, p, d in props:
        ps, ds = p.split(", "), d.split(", ")
        assert not any(x == "all" and ds[i % len(ds)] != "0s" for i, x in enumerate(ps)), (sel, p, d)
    P.close()


@pytest.mark.parametrize("builtin", [True, False])
@pytest.mark.parametrize("w,h", [(960, 680), (1280, 800), (960, 640)])
def test_open_tray_fits_and_keeps_three_rows(env, w, h, builtin):
    P = page(env, w=w, h=h, pre=("s0", "s1", "s2", "s3", "s4", "s5"))
    if not builtin:
        P.js("() => { document.getElementById('plbasket-skin').sheet.disabled = true; }")
    drawer(P)
    P.js("() => PICK.showView('lib')")
    P.p.wait_for_selector("#pk-lib .pk-row")
    P.p.click("#plb-slot .plb-head")
    P.p.wait_for_timeout(300)
    r = P.js("""() => { const q = s => document.querySelector(s).getBoundingClientRect(), pad = parseFloat(getComputedStyle(document.querySelector('#pick')).paddingBottom);
                        return {inner: q('#drawer').bottom - pad, tb: q('#plb-slot').bottom, bh: q('#pick .pk-body').height, row: q('#pk-lib .pk-row').height,
                                lh: q('#plb-slot .plb-list').height, hs: document.querySelector('#pick').scrollWidth > document.querySelector('#pick').clientWidth}; }""")
    assert r["tb"] <= r["inner"] + 1 and r["bh"] >= 3 * r["row"] - 1 and r["lh"] > 0 and not r["hs"], r
    P.close()


# ---------------- i18n ----------------
NEW_KEYS = ("pk_plb_add", "pk_plb_rm", "pk_lk_pl", "pk_lk_song", "pk_lk_any", "pk_lk_go", "pk_lk_busy", "pk_lk_ing", "pk_lk_ok_pl", "pk_lk_ok_song",
            "pk_lk_e_empty", "pk_lk_e_bad_link", "pk_lk_e_wrong_player", "pk_lk_e_album", "pk_lk_e_sync_busy", "pk_lk_e_other")
GONE = ("pk_plb", "pk_import", "pk_tray", "pk_tray_n")


def test_new_keys_in_five_languages_and_unused_removed():
    from i18n_util import NODE, load_values
    if not NODE:
        pytest.skip("node")
    v = load_values()
    for lang in ("zh", "en", "es", "ja", "ko"):
        miss = [k for k in NEW_KEYS if not v[lang].get(k)]
        assert not miss, (lang, miss)
        assert "..." not in "".join(v[lang][k] for k in NEW_KEYS)
        assert not [k for k in GONE if k in v[lang]], lang
    root = os.path.join(os.path.dirname(__file__), "..", "..", "seamstress", "ui")
    src = "".join(open(os.path.join(root, f), encoding="utf-8").read() for f in ("picker.js", "index.html", "plbasket.js"))
    unused = [k for k in NEW_KEYS if f"'{k}'" not in src and k not in ("pk_lk_e_empty", "pk_lk_e_bad_link", "pk_lk_e_wrong_player", "pk_lk_e_album", "pk_lk_e_sync_busy")]
    assert not unused, unused


def test_rerender_keeps_keyboard_focus_on_row_control(env):
    """异步重画（网易云结果、曲库刷新）把行换成新节点时，焦点落回同一行的同一控件，不掉到 body。"""
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 2")
    plus(P, "s2").wait_for()
    P.p.keyboard.press("ArrowDown")
    for _ in range(6):
        if P.js("() => document.activeElement.classList.contains('pk-plb-add')"):
            break
        P.p.keyboard.press("Tab")
    old = P.js("() => { window.__old = document.activeElement; return document.activeElement.closest('.pk-row').dataset.sid; }")
    assert old == "s2"
    P.js("() => PICK.render()")
    assert P.js("() => document.activeElement !== window.__old && document.activeElement.classList.contains('pk-plb-add')"
                " && document.activeElement.closest('.pk-row').dataset.sid === 's2'")
    P.js("() => document.querySelector('#pk-main .pk-row[data-sid=s2]').focus()")
    P.js("() => PICK.render()")
    assert P.js("() => document.activeElement.classList.contains('pk-row') && document.activeElement.dataset.sid === 's2'")
    P.close()
