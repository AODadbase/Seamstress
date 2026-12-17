"""2.2 选歌面板 · 歌单托盘外框与粘贴链接（UI 线；SKILL §5.14，2026-12-17）。

托盘内容和 window.importLink 归流程线（ui/plbasket.js，另一条分支）。这里注入一个假的 window.PLBasket / window.importLink，
只按约定的接口测 picker.js 这边：行尾 ＋（toggle / aria-pressed / 完整歌曲对象）、mount(#plb-host, {scene}) 只挂一次 + 每次打开 setScene、
外框数字纽扣 / 收起展开、粘贴链接一行 + 各 code 的人话 toast、接口不在时整条隐藏并退回原来的 add_link、键盘、动效档位、空闲零循环。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_idle_f3 as I  # noqa: E402
import test_refresh_music as M  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = M.env

# 假托盘：记录每次调用；在 host 里画一行一首（让 picker 的 MutationObserver 看得到变化）。toggle=False 时不提供 toggle（走 add / remove）
FAKE = """([toggle, pre, failMount]) => {
  const m = new Map(), calls = []; let host = null, scene = null, fails = failMount;
  const draw = () => { if (!host) return; host.textContent = ''; for (const s of m.values()) { const d = document.createElement('div'); d.className = 'fk'; d.textContent = s.name; host.append(d); } };
  const B = {
    mount(el, o) { calls.push(['mount', el.id, o && o.scene]); if (fails-- > 0) throw new Error('boom'); host = el; scene = o && o.scene; draw(); },
    add(s) { calls.push(['add', s]); m.set(s.id, s); draw(); },
    remove(id) { calls.push(['remove', id]); m.delete(id); draw(); },
    has: id => m.has(id), clear() { calls.push(['clear']); m.clear(); draw(); }, count: () => m.size,
    open() { calls.push(['open']); }, setScene(s) { calls.push(['setScene', s]); scene = s; }, plus() {},
  };
  if (toggle) B.toggle = s => { calls.push(['toggle', s]); if (m.has(s.id)) m.delete(s.id); else m.set(s.id, s); draw(); };
  for (const s of pre) m.set(s.id, s);
  window.__plb = {calls, m, B};
  window.PLBasket = B;
  window.dispatchEvent(new Event('plb:ready'));
}"""

# 假 importLink：window.__lk = {type: 'playlist' | 'song' | 'err', code, msg, delay}
FAKE_LINK = """() => {
  window.__lkCalls = [];
  window.importLink = (url, scene) => { window.__lkCalls.push([url, scene]); const c = window.__lk || {type: 'playlist'};
    return new Promise((res, rej) => setTimeout(() => {
      if (c.type === 'err') { const e = new Error(c.msg ?? 'raw'); e.code = c.code; rej(e); }
      else if (c.type === 'song') res({type: 'song', item: {id: 's9', name: 'Linked Song'}, scene});
      else res({type: 'playlist', seq: 7});
    }, c.delay || 0)); };
}"""

PL_URL = "https://music.163.com/#/playlist?id=123456"
SONG_URL = "https://music.163.com/song?id=777"
NE = {"ok": True, "data": [{"id": "n1", "name": "Cloud Song", "artist": "Neb", "sub": "Neb · Album", "duration": 187, "vip": False}]}


def search(a):
    return NE if a.get("kind") == "song" else {"ok": True, "data": []}


def page(env, motion="off", basket=True, toggle=False, pre=(), fail_mount=0, link=True, w=1440, h=900, lang="zh"):
    P = M.open_page(env, w=w, h=h, motion=motion, lang=lang, search=search)
    if basket:
        P.js(FAKE, [toggle, [dict(M.SONGS[i], dur=200) for i in pre], fail_mount])
    if link:
        P.js(FAKE_LINK)
    return P


def drawer(P, scene="lobby"):
    P.js(f"() => openDrawer('{scene}')")
    P.p.wait_for_selector("#drawer.open")
    P.p.wait_for_timeout(150)


def calls(P, kind=None):
    c = P.js("() => window.__plb.calls")
    return [x for x in c if kind is None or x[0] == kind]


def plus(P, sid):
    return P.p.locator(f"#pk-main .pk-row[data-sid={sid}] .pk-plb-add")


def toast(P):
    return P.js("() => ({t: document.querySelector('#toast').textContent, err: document.querySelector('#toast').classList.contains('err')})")


def T(P, key, **kw):
    return P.js("([k, v]) => t(k, v)", [key, kw])


# ---------------- 行尾 ＋ ----------------
@pytest.mark.parametrize("toggle", [False, True])
def test_plus_adds_full_song_object_and_toggles(env, toggle):
    P = page(env, toggle=toggle)
    drawer(P)
    P.p.fill("#q", "Song 3")
    b = plus(P, "s3")
    b.wait_for()
    assert b.get_attribute("aria-pressed") == "false" and b.is_visible()
    b.click()
    want = {"id": "s3", "name": "Song 3", "artist": "A", "dur": 200}
    assert calls(P, "toggle" if toggle else "add")[-1][1] == want
    assert b.get_attribute("aria-pressed") == "true" and b.inner_text() == "✓"
    assert "Song 3" in b.get_attribute("aria-label")
    assert P.js("() => document.querySelector('#pk-tray-n').textContent") == "1"
    assert P.js("() => document.querySelector('#pk-tray').classList.contains('open')")         # 第一次放进歌自己展开
    b.click()
    assert (calls(P, "toggle")[-1][1] == want) if toggle else (calls(P, "remove")[-1] == ["remove", "s3"])
    assert b.get_attribute("aria-pressed") == "false" and b.inner_text() == "＋"
    assert P.js("() => document.querySelector('#pk-tray-n').textContent") == "0"
    assert not [n for n, _ in P.calls if n in ("scene_set", "lib_add_song")]
    P.close()


def test_netease_row_plus_sends_song_without_adding_to_library(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Cloud")
    b = P.p.locator("#pk-main .pk-row[data-kind=ne-song] .pk-plb-add")
    b.wait_for()
    b.click()
    assert calls(P, "add")[-1][1] == {"id": "n1", "name": "Cloud Song", "artist": "Neb", "dur": 187}
    assert "lib_add_song" not in [n for n, _ in P.calls]          # 不在库里的歌由托盘保存时补进库（约定）
    P.close()


def test_has_state_from_basket_and_tray_edits_sync_back(env):
    P = page(env, pre=("s2",))
    drawer(P)
    P.p.fill("#q", "Song")
    plus(P, "s2").wait_for()
    assert plus(P, "s2").get_attribute("aria-pressed") == "true"
    assert plus(P, "s1").get_attribute("aria-pressed") == "false"
    P.js("() => window.__plb.B.clear()")                       # 托盘自己清空（plbasket.js 的 UI）→ ＋ 跟着变回去
    P.p.wait_for_timeout(50)
    assert plus(P, "s2").get_attribute("aria-pressed") == "false"
    assert P.js("() => document.querySelector('#pk-tray').classList.contains('empty')")
    P.close()


def test_plus_absent_in_playlist_editor_and_size(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 1")
    plus(P, "s1").wait_for()
    r = P.js("() => document.querySelector('#pk-main .pk-row[data-sid=s1] .pk-plb-add').getBoundingClientRect().toJSON()")
    assert r["width"] >= 24 and r["height"] >= 24
    P.p.fill("#q", "")
    P.js("() => document.querySelector('#pl-list .pk-row[data-pid=p1] .pk-more').click()")
    P.p.locator(".pk-menu button").first.click()
    P.p.wait_for_selector("#pk-edit.on .pk-row")
    assert P.js("() => document.querySelectorAll('#pk-edit .pk-plb-add').length") == 0
    P.close()


# ---------------- mount / setScene ----------------
def test_mount_once_with_host_and_scene_then_set_scene(env):
    P = page(env)
    drawer(P, "lobby")
    assert calls(P, "mount") == [["mount", "plb-host", "lobby"]]
    P.js("() => closeDrawer()")
    drawer(P, "dragon")
    assert len(calls(P, "mount")) == 1
    assert calls(P, "setScene")[-1] == ["setScene", "dragon"]
    assert P.js("() => document.querySelector('#plb-host').closest('#drawer') && !document.querySelector('#pk-tray').hidden")
    P.close()


def test_mount_failure_shows_error_and_retry(env):
    P = page(env, fail_mount=1)
    drawer(P)
    err = P.p.locator("#pk-tray-err")
    assert err.is_visible() and T(P, "pk_tray_err") in err.inner_text()
    err.locator("button").click()
    assert len(calls(P, "mount")) == 2 and err.is_hidden()
    P.close()


def test_new_playlist_button_opens_basket(env):
    P = page(env)
    drawer(P)
    P.p.click(".pk-new")
    assert calls(P, "open")
    assert P.js("() => document.querySelector('#pk-tray-tg').getAttribute('aria-expanded')") == "true"
    assert "pl_create" not in [n for n, _ in P.calls]
    P.close()


# ---------------- 接口不在 ----------------
def test_absent_api_hides_tray_and_falls_back_to_add_link(env):
    P = page(env, basket=False, link=False)
    drawer(P)
    assert P.js("() => document.querySelector('#pk-tray').hidden")
    P.p.fill("#q", "Song")
    P.p.wait_for_selector("#pk-main .pk-row[data-sid]")
    assert P.js("() => [...document.querySelectorAll('.pk-plb-add')].every(b => b.hidden && b.offsetWidth === 0)")
    P.p.fill("#q", PL_URL)
    row = P.p.wait_for_selector("#pk-main .pk-row[data-kind=link]")
    btns = [b.inner_text() for b in row.query_selector_all(".pk-acts .btn")]
    assert btns == [T(P, "use_this"), T(P, "pk_add_lib")]
    P.stub["add_link"] = {"ok": True, "data": {"type": "song", "item": {"id": "s1", "name": "Song 1"}}}
    row.query_selector_all(".pk-acts .btn")[1].click()
    P.p.wait_for_timeout(300)
    assert [a for n, a in P.calls if n == "add_link"] == [{"url": PL_URL}]
    # 托盘晚到（plb:ready）→ 外框出现、挂载、＋ 出现
    P.p.fill("#q", "Song")
    P.p.wait_for_selector("#pk-main .pk-row[data-sid]")
    P.js(FAKE, [False, [], 0])
    assert not P.js("() => document.querySelector('#pk-tray').hidden")
    assert calls(P, "mount") == [["mount", "plb-host", "lobby"]]
    assert P.js("() => [...document.querySelectorAll('.pk-plb-add')].every(b => !b.hidden)")
    P.close()


# ---------------- 粘贴链接 ----------------
@pytest.mark.parametrize("url,key", [(PL_URL, "pk_lk_pl"), (SONG_URL, "pk_lk_song"), ("https://163cn.tv/abc", "pk_lk_any")])
def test_link_row_names_kind_and_scene(env, url, key):
    P = page(env)
    drawer(P)
    P.p.fill("#q", url)
    row = P.p.wait_for_selector("#pk-main .pk-row[data-kind=link]")
    assert row.query_selector(".n").inner_text() == T(P, key, s=P.js("() => sceneName('lobby')"))
    assert url in row.query_selector(".s").inner_text()
    assert [b.inner_text() for b in row.query_selector_all(".pk-acts .btn")] == [T(P, "pk_lk_go")]
    P.close()


def test_link_playlist_success_progress_and_clear(env):
    P = page(env)
    P.js("() => { window.__lk = {type: 'playlist', delay: 900}; }")
    drawer(P)
    P.p.fill("#q", PL_URL)
    P.p.wait_for_selector("#pk-main .pk-row[data-kind=link]")
    P.p.keyboard.press("Enter")
    P.p.wait_for_timeout(100)
    assert P.js("() => document.querySelector('#pk-main .pk-row[data-kind=link]').getAttribute('aria-busy')") == "true"
    assert P.js("() => document.querySelector('.pk-lk-go').disabled")
    assert toast(P)["t"] != T(P, "pk_lk_ing")                   # < --d-doherty：还不出进度
    P.p.wait_for_timeout(500)
    assert toast(P)["t"] == T(P, "pk_lk_ing")
    P.p.keyboard.press("Enter")                                  # 导入中再按一次不会重复
    P.p.wait_for_timeout(600)
    assert P.js("() => window.__lkCalls") == [[PL_URL, "lobby"]]
    tt = toast(P)
    assert tt == {"t": T(P, "pk_lk_ok_pl", s=P.js("() => sceneName('lobby')")), "err": False}
    assert P.p.input_value("#q") == ""
    P.close()


def test_link_song_success_toast(env):
    P = page(env)
    P.js("() => { window.__lk = {type: 'song'}; }")
    drawer(P)
    P.p.fill("#q", SONG_URL)
    P.p.click(".pk-lk-go")
    P.p.wait_for_timeout(300)
    assert toast(P) == {"t": T(P, "pk_lk_ok_song", x="Linked Song", s=P.js("() => sceneName('lobby')")), "err": False}
    P.close()


@pytest.mark.parametrize("code,key,retry", [("empty", "pk_lk_e_empty", False), ("bad_link", "pk_lk_e_bad_link", False),
                                            ("wrong_player", "pk_lk_e_wrong_player", False), ("album", "pk_lk_e_album", False),
                                            ("sync_busy", "pk_lk_e_sync_busy", True), ("network", None, True), ("", "pk_lk_e_other", True)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_link_error_codes_human_message(env, code, key, retry, lang):
    P = page(env, lang=lang)
    msg = "" if key == "pk_lk_e_other" else "Relay said no (human)"
    P.js("([c, m]) => { window.__lk = {type: 'err', code: c, msg: m}; }", [code, msg])
    drawer(P)
    P.p.fill("#q", PL_URL)
    P.p.click(".pk-lk-go")
    P.p.wait_for_timeout(300)
    want = T(P, key, p=P.js("() => playerName(curPlayer())")) if key else msg
    assert "{" not in want and want
    tt = toast(P)
    assert tt["err"] and tt["t"].startswith(want)
    line = P.p.locator(".pk-lk-err")
    assert line.get_attribute("role") == "alert" and want in line.inner_text()
    assert (line.locator("button").count() == 1) is retry
    assert P.p.input_value("#q") == PL_URL                       # 出错不清空，可以改了再试
    if retry:
        P.js("() => { window.__lk = {type: 'playlist'}; }")
        line.locator("button").click()
        P.p.wait_for_timeout(300)
        assert len(P.js("() => window.__lkCalls")) == 2 and not toast(P)["err"]
    P.close()


# ---------------- 单击试听 / 双击使用照旧 ----------------
def test_click_preview_double_click_use_unchanged_with_basket(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 3")
    row = P.p.wait_for_selector("#pk-main .pk-row[data-sid=s3]")
    row.click()
    P.p.wait_for_timeout(300)
    assert [n for n, _ in P.calls].count("preview") == 1
    P.calls.clear()
    P.p.wait_for_timeout(600)
    P.p.locator("#pk-main .pk-row[data-sid=s3] .info").dblclick()
    P.p.wait_for_timeout(400)
    assert [a for n, a in P.calls if n == "scene_set"] == [{"scene": "lobby", "type": "song", "ref": "s3"}]
    assert not calls(P, "add")
    P.close()


# ---------------- 键盘 ----------------
def test_keyboard_plus_key_tab_enter_and_tray_toggle(env):
    P = page(env)
    drawer(P)
    P.p.fill("#q", "Song 2")
    plus(P, "s2").wait_for()
    P.p.keyboard.press("ArrowDown")
    assert P.js("() => document.activeElement.dataset.sid") == "s2"
    P.p.keyboard.press("+")
    assert calls(P, "add")[-1][1]["id"] == "s2"
    assert plus(P, "s2").get_attribute("aria-pressed") == "true"
    plus(P, "s2").focus()
    P.p.keyboard.press("Enter")
    assert calls(P, "remove")[-1] == ["remove", "s2"]
    P.p.keyboard.press("Space")
    assert plus(P, "s2").get_attribute("aria-pressed") == "true"
    assert P.js("() => getComputedStyle(document.activeElement).outlineStyle") != "none"
    tg = P.p.locator("#pk-tray-tg")
    before = tg.get_attribute("aria-expanded")
    tg.focus()
    P.p.keyboard.press("Enter")
    assert tg.get_attribute("aria-expanded") != before
    assert T(P, "pk_tray_aria", n=1).split("，")[0].split(",")[0] in tg.get_attribute("aria-label")
    P.close()


# ---------------- 动效 ----------------
@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_add_motion_by_level(env, motion):
    P = page(env, motion=motion)
    drawer(P)
    P.p.wait_for_timeout(500)
    P.p.fill("#q", "Song 4")
    plus(P, "s4").wait_for()
    P.js("() => { window.__an = []; const o = Element.prototype.animate; Element.prototype.animate = function (k, t) { window.__an.push({k: JSON.stringify(k), d: typeof t === 'object' ? t.duration : t}); return o.call(this, k, t); }; }")
    plus(P, "s4").click()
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
    P.p.click("#pk-tray-tg")
    P.p.click("#pk-tray-tg")
    P.p.fill("#q", PL_URL)
    P.p.wait_for_selector(".pk-lk-go")
    assert I.idle(P) == I.QUIET
    P.close()


def test_no_transition_all_on_new_parts(env):
    P = page(env, motion="full")
    drawer(P)
    P.p.fill("#q", "Song 1")
    plus(P, "s1").wait_for()
    plus(P, "s1").click()
    props = P.js("""() => ['.pk-plb-add', '#pk-tray', '#pk-tray-tg', '.pk-tray-chev', '#pk-tray-n', '#plb-host']
                      .map(s => { const c = getComputedStyle(document.querySelector(s)); return [s, c.transitionProperty, c.transitionDuration]; })""")
    for sel, p, d in props:
        ps, ds = p.split(", "), d.split(", ")
        assert not any(x == "all" and ds[i % len(ds)] != "0s" for i, x in enumerate(ps)), (sel, p, d)
    P.close()


@pytest.mark.parametrize("w,h", [(960, 680), (1280, 800)])
def test_tray_fits_inside_drawer(env, w, h):
    P = page(env, w=w, h=h, pre=("s0", "s1", "s2"))
    drawer(P)
    r = P.js("""() => { const d = document.querySelector('#drawer').getBoundingClientRect(), t = document.querySelector('#pk-tray').getBoundingClientRect(),
                        b = document.querySelector('.pk-body').getBoundingClientRect();
                        return {db: d.bottom, tb: t.bottom, tt: t.top, bh: b.height, hs: document.querySelector('#pick').scrollWidth > document.querySelector('#pick').clientWidth}; }""")
    assert r["tb"] <= r["db"] + 0.5 and r["bh"] >= 120 and not r["hs"], r
    P.close()


# ---------------- i18n ----------------
NEW_KEYS = ("pk_tray", "pk_tray_aria", "pk_tray_empty", "pk_tray_open", "pk_tray_close", "pk_tray_err", "pk_plb_add", "pk_plb_rm",
            "pk_lk_pl", "pk_lk_song", "pk_lk_any", "pk_lk_go", "pk_lk_busy", "pk_lk_ing", "pk_lk_ok_pl", "pk_lk_ok_song",
            "pk_lk_e_empty", "pk_lk_e_bad_link", "pk_lk_e_wrong_player", "pk_lk_e_album", "pk_lk_e_sync_busy", "pk_lk_e_other")


def test_new_keys_in_five_languages():
    from i18n_util import NODE, load_values
    if not NODE:
        pytest.skip("node")
    v = load_values()
    for lang in ("zh", "en", "es", "ja", "ko"):
        miss = [k for k in NEW_KEYS if not v[lang].get(k)]
        assert not miss, (lang, miss)
        assert "..." not in "".join(v[lang][k] for k in NEW_KEYS)
