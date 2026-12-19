"""R-007 PR A：界面主题（浏览器）。启动时按设置套 <html data-theme>（格温 = 没有这个属性）；设置 › 常规 三选一立即生效并自动保存；
换主题时页面底色用 --d-theme（360ms）交叉淡化（一层旧底色 .theme-veil，垫在所有内容下面，只动 opacity），动效关闭 = 瞬切；
老用户一次性提示（和切屏提示同一种布片，role=status，一直在直到用户点）：一键试墨白、一键换回，只出一次。
首帧：窗口地址上的 ?theme=（app.py）优先于 localStorage。蓝白的顶栏 / 页脚 / 深色浮层（深蓝岛）里别名都换成深底那一组。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

BG = {"": "#0D1430", "ink": "#0C0D0F", "blue-white": "#EEF1F5"}


def page(env, motion="off", lang="zh", w=1440, **general):
    b, port = env
    S = {"general": {"language": lang, "player_confirmed": True, "motion_level": motion, "platform": "linux", "nav_page": "music", **general},
         "moments": {}, "groups": [], "players": [], "version": E.APP_VERSION}
    saves = []

    def save(a):
        saves.append(a)
        S["general"].update(a.get("general") or {})
        return {"ok": True, "data": S}

    def patch(a):
        saves.append({"general": {a["path"].split(".", 1)[1]: a["value"]}})
        S["general"][a["path"].split(".", 1)[1]] = a["value"]
        return {"ok": True, "data": S}
    P = TS.page(env, w=w, motion=motion, lang=lang, settings_get=lambda a: {"ok": True, "data": S}, settings_save=save, settings_patch=patch)
    P.saves, P.S = saves, S
    return P


def _until(P, pred, timeout=3000):
    """保存记录由桥接回调异步写入（settings_save / settings_patch 是异步发出的）：等到条件成立再断言，不在 DOM 变化的同一刻读。"""
    waited = 0
    while not pred():
        assert waited < timeout, "等保存记录超时"
        P.p.wait_for_timeout(20)
        waited += 20
    return True


def theme(P):
    return P.js("() => [document.documentElement.dataset.theme || '', getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()]")


@pytest.mark.parametrize("v", ["", "ink", "blue-white"])
def test_startup_applies_saved_theme(env, v):
    P = page(env, ui_theme=v, theme_hint_v=1)
    assert theme(P) == [v, BG[v]]
    assert P.js("() => document.documentElement.hasAttribute('data-theme')") == bool(v)     # 格温 = 没有属性（:root 原样）
    P.close()


def test_settings_selector_switches_and_saves(env):
    P = page(env, ui_theme="", theme_hint_v=1)
    TS.open_sec(P, "general")
    sel = "#setbody .fr select"
    opts = P.js(f"""() => {{ const s = [...document.querySelectorAll('{sel}')].find(s => [...s.options].some(o => o.value === 'blue-white'));
        s.id = 'theme-sel'; return [...s.options].map(o => [o.value, o.textContent]); }}""")
    assert opts == [["", "格温深蓝"], ["ink", "墨白"], ["blue-white", "蓝白"]]
    assert P.js("() => document.querySelector('#theme-sel').closest('.fr').querySelector('b').textContent") == "界面主题"
    for v in ("blue-white", "ink", ""):
        P.p.select_option("#theme-sel", v)
        assert theme(P) == [v, BG[v]]                       # 立即生效，不等保存
        P.js("() => FLOW.flush()")
        assert _until(P, lambda: P.S["general"]["ui_theme"] == v)   # 自动保存写 ui_theme
        TS.open_sec(P, "general")                            # 重开设置：选中项 = 保存的值
        P.js("() => { [...document.querySelectorAll('#setbody .fr select')].find(s => [...s.options].some(o => o.value === 'blue-white')).id = 'theme-sel'; }")
        assert P.js("() => document.querySelector('#theme-sel').value") == v
    P.close()


@pytest.mark.parametrize("motion,fade", [("full", True), ("lite", True), ("off", False)])
def test_switch_crossfades_background_unless_motion_off(env, motion, fade):
    """换主题：新主题瞬时生效，旧底色铺一层 .theme-veil 用 --d-theme 只过渡 opacity 淡出（lite 按全局规则压到 --d-lite），然后拿走；动效关闭 = 瞬切（没有这一层）。
    这一层在所有内容下面（z-index -1）：卡片、顶栏、页脚一起瞬时换色，只有页面底色淡化（QA M6）。"""
    P = page(env, motion=motion, ui_theme="", theme_hint_v=1)
    r = P.js("""() => { const v = THEME.apply('ink'); const cs = v && getComputedStyle(v);
        return {veil: !!v, theme: document.documentElement.dataset.theme, bg: v && v.style.backgroundColor,
                xf: document.documentElement.classList.contains('theme-xf'), vig: getComputedStyle(document.body, '::after').opacity,
                dur: cs && cs.transitionDuration, prop: cs && cs.transitionProperty, pe: cs && cs.pointerEvents, z: cs && cs.zIndex,
                top: (() => { const r = document.querySelector('.card').getBoundingClientRect();
                              return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2).classList.contains('theme-veil'); })()}; }""")
    assert r["theme"] == "ink" and r["veil"] == fade
    if fade:
        assert r["dur"] == {"full": "0.36s", "lite": "0.15s"}[motion] and r["prop"].startswith("opacity") and r["pe"] == "none"   # --d-theme；lite 压到 --d-lite（lite 的全局 property 表以 opacity 打头）
        assert r["z"] == "-1" and not r["top"]                                             # 垫在内容下面，不盖卡片
        assert r["bg"] == "rgb(13, 20, 48)"                                                # 旧（格温）底色
        assert float(r["vig"]) < 0.05                                                      # N-4：新主题的暗角从 0 起和底色层一起淡入（不压在旧底色上）
    assert not r["xf"]
    P.p.wait_for_timeout(800)
    assert P.js("() => document.querySelectorAll('.theme-veil').length") == 0
    assert theme(P) == ["ink", BG["ink"]]
    P.close()


def _hint_saves(P):
    return [s for s in P.saves if "theme_hint_v" in (s.get("general") or {})]


def test_existing_user_prompt_try_and_revert_once(env):
    """S2：老用户的提示是一块常驻布片（role=status），不走 #toast；别的 toast 顶不掉它；出现时不记看过，用户点了才记。"""
    P = page(env, ui_theme="", theme_hint_v=0)                 # 老用户：格温、没看过提示；动效关闭 = 不等启动画面
    P.p.wait_for_selector(".theme-hint .act")
    assert P.js("() => document.querySelector('.theme-hint .tx').getAttribute('role')") == "status"
    assert "墨白" in P.js("() => document.querySelector('.theme-hint').innerText")
    assert not _hint_saves(P)                                    # 出现不等于看过
    P.js("() => toast('别的提示')")                               # 共享 toast 来了：布片还在、按钮还在
    P.p.wait_for_timeout(300)
    assert P.js("() => !!document.querySelector('.theme-hint .act') && document.querySelector('#toast').innerText") == "别的提示"
    assert theme(P)[0] == ""                                     # 不点不换
    P.p.click(".theme-hint .act")                                # 一键试墨白
    P.p.wait_for_function("() => document.documentElement.dataset.theme === 'ink'")
    assert _until(P, lambda: {"general": {"theme_hint_v": 1}} in P.saves)   # 点了才记为看过
    P.p.wait_for_function("() => document.querySelector('.theme-hint .act').textContent.includes('换回')")
    assert _until(P, lambda: P.S["general"]["ui_theme"] == "ink")
    P.p.click(".theme-hint .act")                                # 一键换回
    P.p.wait_for_function("() => !document.documentElement.hasAttribute('data-theme')")
    assert _until(P, lambda: P.S["general"]["ui_theme"] == "")
    P.p.wait_for_function("() => !document.querySelector('.theme-hint')")
    n = len(_hint_saves(P))
    P.js("() => { THEME._p = false; THEME.promptMaybe(); }")     # 再来一次：theme_hint_v 已是 1，不再出
    P.p.wait_for_timeout(300)
    assert len(_hint_saves(P)) == n and not P.js("() => !!document.querySelector('.theme-hint')")
    P.close()


def test_prompt_dismiss_marks_seen_and_restores_focus(env):
    P = page(env, ui_theme="", theme_hint_v=0)
    P.p.wait_for_selector(".theme-hint .dis")
    assert P.js("() => document.querySelector('.theme-hint .dis').textContent") == "知道了"
    P.p.focus(".theme-hint .dis")
    P.p.keyboard.press("Enter")
    P.p.wait_for_function("() => !document.querySelector('.theme-hint')")
    assert _until(P, lambda: {"general": {"theme_hint_v": 1}} in P.saves) and theme(P)[0] == ""
    assert P.js("() => document.activeElement === document.body || !document.activeElement.closest('.theme-hint')")
    P.close()


@pytest.mark.parametrize("blocker", ["modal", "nav-hint"])
def test_prompt_waits_for_modal_or_nav_hint(env, blocker):
    """弹窗 / 切屏提示（.nav-hint）开着时不出；关掉之后才出（挂观察者等，不轮询）。"""
    P = page(env, ui_theme="", theme_hint_v=1)
    P.js("""(b) => { if (b === 'modal') document.querySelector('#settings').classList.add('on');
                     else { const d = document.createElement('div'); d.className = 'nav-hint'; d.id = 'fake-nh'; document.querySelector('#screens').append(d); }
                     SET.general.theme_hint_v = 0; THEME._p = false; THEME.promptMaybe(); }""", blocker)
    P.p.wait_for_timeout(500)
    assert not P.js("() => !!document.querySelector('.theme-hint')")
    P.js("(b) => { if (b === 'modal') document.querySelector('#settings').classList.remove('on'); else document.querySelector('#fake-nh').remove(); }", blocker)
    P.p.wait_for_selector(".theme-hint .act", timeout=2000)
    assert not _hint_saves(P)
    P.close()


def test_prompt_marked_seen_after_visible_time_with_focus(env):
    """没人点：窗口有焦点、页面可见时累计显示满 3 × --d-toast-act 才记为看过（布片仍在，直到关掉）。"""
    P = page(env, ui_theme="", theme_hint_v=0)
    P.p.wait_for_selector(".theme-hint .act")
    P.js("() => { document.hasFocus = () => true; document.documentElement.style.setProperty('--d-toast-act', '100ms'); document.documentElement.style.setProperty('--d-hold', '50ms'); }")
    P.js("() => { clearInterval(THEME._tick); THEME._hint.remove(); THEME._hint = null; THEME.showHint(); }")
    P.p.wait_for_function("() => SET.general.theme_hint_v === 1", timeout=3000)
    assert _until(P, lambda: {"general": {"theme_hint_v": 1}} in P.saves)
    assert P.js("() => !!document.querySelector('.theme-hint')")
    P.close()


@pytest.mark.parametrize("general", [{"ui_theme": "", "theme_hint_v": 1}, {"ui_theme": "ink", "theme_hint_v": 0}, {"ui_theme": ""}])
def test_no_prompt_for_new_install_or_already_seen(env, general):
    """新装（config.py 首次启动已写 ink + theme_hint_v = 1）、看过的、已经在用新主题的、后端没给这个键的：都不出提示。"""
    P = page(env, **general)
    P.p.wait_for_timeout(600)
    assert not P.js("() => !!document.querySelector('.theme-hint')")
    assert not [s for s in P.saves if "theme_hint_v" in (s.get("general") or {})]
    P.close()


@pytest.mark.parametrize("lang", ["en", "es", "ja", "ko"])
def test_theme_strings_in_every_language(env, lang):
    P = page(env, lang=lang, ui_theme="", theme_hint_v=1)
    keys = ['ui_theme', 'ui_theme_d', 'theme_gwen', 'theme_ink', 'theme_bw', 'theme_hint', 'theme_hint_try', 'theme_hint_tried', 'theme_hint_back',
            'theme_hint_backed', 'theme_hint_ok']
    got = dict(P.js("(ks) => ks.map(k => [k, t(k)])", keys))
    zh = dict(P.js("(ks) => { const l = LANG; LANG = 'zh'; const r = ks.map(k => [k, t(k)]); LANG = l; return r; }", keys))
    for k in keys:
        assert got[k] and got[k] != k, (lang, k)
        if not (lang == "ja" and k in ("theme_ink", "theme_hint_ok")):     # 日文「墨白」与中文同形；「OK」
            assert got[k] != zh[k], (lang, k)                     # N9(d)：每一条都真翻译了，不是回退到中文
    P.close()


def test_theme_select_has_accessible_name(env):
    P = page(env, ui_theme="", theme_hint_v=1)
    TS.open_sec(P, "general")
    assert P.p.get_by_role("combobox", name="界面主题").count() == 1          # N6 / QA L6
    P.close()


@pytest.mark.parametrize("q,ls,want", [("blue-white", "ink", "blue-white"), ("", "ink", ""), (None, "ink", "ink"), (None, "A", "")])
def test_first_frame_theme_from_window_url_then_localstorage(env, q, ls, want):
    """S3：首帧（接口还没回来）就按 ?theme= 套上；没带参数（浏览器模式）才退回 localStorage；空参数 = 格温，压过旧的 localStorage。"""
    b, port = env
    ctx = b.new_context()
    ctx.add_init_script("try { localStorage.setItem('ui_theme', %r) } catch (e) {}" % ls)
    p = ctx.new_page()
    p.route("**/api/**", lambda r: None)                     # 接口一直挂着：只看 <head> 脚本
    url = f"http://127.0.0.1:{port}/index.html" + ("" if q is None else "?theme=" + q)
    p.goto(url, wait_until="domcontentloaded")
    assert p.evaluate("() => document.documentElement.dataset.theme || ''") == want
    ctx.close()


def test_theme_change_updates_window_url_param(env):
    P = page(env, ui_theme="", theme_hint_v=1)
    P.js("() => history.replaceState(null, '', location.pathname + '?theme=')")
    P.js("() => THEME.apply('blue-white', {instant: true})")
    assert P.js("() => new URLSearchParams(location.search).get('theme')") == "blue-white"
    P.close()


def test_blue_white_dark_islands_use_bar_palette(env):
    """S1 / QA M1 / H2：蓝白的顶栏、页脚、深色浮层里，派生别名（--mist / --silver-lo / --panel …）和继承的 color 都是深底那一组。"""
    P = page(env, ui_theme="blue-white", theme_hint_v=1)
    r = P.js("""() => {
        const cs = e => getComputedStyle(e), v = (e, k) => cs(e).getPropertyValue(k).trim().toUpperCase();
        const h = document.querySelector('header'), f = document.querySelector('footer');
        const tip = document.createElement('div'); tip.className = 'db-tip'; document.body.append(tip);
        const out = {hdr: {}, tip: v(tip, '--text'), tipBg: cs(tip).backgroundColor, color: [cs(h).color, cs(f).color]};
        for (const k of ['--text', '--mist', '--silver', '--silver-lo', '--chalk', '--lavender', '--panel', '--surface-1-solid']) out.hdr[k] = v(h, k);
        tip.remove(); return out; }""")
    assert r["hdr"]["--text"] == r["hdr"]["--mist"] == "#F3F5F8"
    assert r["hdr"]["--silver-lo"] == r["hdr"]["--chalk"] == "#9FB0CC"
    assert r["hdr"]["--silver"] == "#D3DAE6" and r["hdr"]["--lavender"] == "#B4CCFF" and r["hdr"]["--panel"] == "#1B2A4A"
    assert r["color"] == ["rgb(243, 245, 248)"] * 2
    assert r["tip"] == "#F3F5F8"
    P.close()


def _overlap(P):
    return P.js("""() => { const a = document.querySelector('.theme-hint .in').getBoundingClientRect(), b = document.querySelector('#toast').getBoundingClientRect();
        return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom; }""")


@pytest.mark.parametrize("w,lang", [(960, "zh"), (960, "ja"), (960, "en"), (1100, "zh"), (1280, "ja")])
def test_prompt_and_toast_never_overlap(env, w, lang):
    """N-1：共享 #toast（底部居中）和右下角的提示布片：窄窗下横向相交时布片抬到 toast 上方，toast 收起后落回原位。"""
    P = page(env, lang=lang, w=w, ui_theme="", theme_hint_v=0)
    P.p.wait_for_selector(".theme-hint .act")
    b0 = P.js("() => document.querySelector('.theme-hint').getBoundingClientRect().bottom")
    P.js("() => toast(t('theme_hint_tried') + ' ' + t('theme_hint_tried'), false, {label: t('theme_hint_ok'), run() {}})")   # 长一点、带按钮的 toast
    P.p.wait_for_timeout(400)
    assert P.js("() => document.querySelector('#toast').classList.contains('show')")
    assert not _overlap(P)
    P.js("() => toast('短')")                                     # 换成短的：仍然不重叠
    P.p.wait_for_timeout(300)
    assert not _overlap(P)
    P.js("() => { const t = document.querySelector('#toast'); clearTimeout(t._h); t.className = 'toast'; }")   # toast 收起：落回
    P.p.wait_for_timeout(300)
    assert P.js("() => document.querySelector('.theme-hint').style.bottom") == ""
    assert abs(P.js("() => document.querySelector('.theme-hint').getBoundingClientRect().bottom") - b0) < 1
    P.close()


def test_settings_theme_change_dismisses_prompt(env):
    """N-2：布片在场时用户去设置里换了主题：布片收起并记为看过（不再留着一句过时的「试试墨白」）。"""
    P = page(env, ui_theme="", theme_hint_v=0)
    P.p.wait_for_selector(".theme-hint .act")
    TS.open_sec(P, "general")
    P.js("() => { [...document.querySelectorAll('#setbody .fr select')].find(s => [...s.options].some(o => o.value === 'blue-white')).id = 'theme-sel'; }")
    P.p.select_option("#theme-sel", "blue-white")
    P.p.wait_for_function("() => !document.querySelector('.theme-hint')")
    assert _until(P, lambda: {"general": {"theme_hint_v": 1}} in P.saves) and theme(P)[0] == "blue-white"
    P.close()


def test_prompt_revert_goes_to_theme_before_try(env):
    """N-2：「换回」回到点「试试墨白」之前的那个主题（不写死格温）；布片自己换主题不会把自己收起。"""
    P = page(env, ui_theme="", theme_hint_v=0)
    P.p.wait_for_selector(".theme-hint .act")
    P.js("() => { THEME._own = true; THEME.apply('blue-white'); THEME._own = false; }")   # 模拟"点之前不是格温"
    P.p.click(".theme-hint .act")
    P.p.wait_for_function("() => document.documentElement.dataset.theme === 'ink'")
    assert P.js("() => !!document.querySelector('.theme-hint .act')")
    P.p.click(".theme-hint .act")
    P.p.wait_for_function("() => document.documentElement.dataset.theme === 'blue-white'")
    assert _until(P, lambda: P.S["general"]["ui_theme"] == "blue-white")
    P.close()


@pytest.mark.parametrize("v", ["", "ink", "blue-white"])
def test_tarot_new_dot_ring_matches_footer(env, v):
    """N-5：塔罗按钮"新"红点的外圈 = 它所在的页脚底色（新主题 --bg-deep；格温保持 --bg，像素不变）。"""
    P = page(env, ui_theme=v, theme_hint_v=1)
    r = P.js("""() => { const b = document.querySelector('#tarot-btn'); b.classList.add('new');
        const d = document.createElement('i'); d.style.color = getComputedStyle(document.documentElement).getPropertyValue(%s); document.body.append(d);
        const want = getComputedStyle(d).color; d.remove();
        return [getComputedStyle(b, '::after').boxShadow, want]; }""" % ("'--bg'" if not v else "'--bg-deep'"))
    assert r[0].startswith(r[1]), r
    P.close()
