"""R-007 PR A：界面主题（浏览器）。启动时按设置套 <html data-theme>（格温 = 没有这个属性）；设置 › 常规 三选一立即生效并自动保存；
换主题用 --d-slow 交叉淡化（View Transitions），动效关闭 = 瞬切；老用户一次性提示：一键试墨白、一键换回，只出一次。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_shell as TS  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

BG = {"": "#0D1430", "ink": "#0C0D0F", "blue-white": "#EEF1F5"}


def page(env, motion="off", lang="zh", **general):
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
    P = TS.page(env, motion=motion, lang=lang, settings_get=lambda a: {"ok": True, "data": S}, settings_save=save, settings_patch=patch)
    P.saves, P.S = saves, S
    return P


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
        assert P.S["general"]["ui_theme"] == v              # 自动保存写 ui_theme
        TS.open_sec(P, "general")                            # 重开设置：选中项 = 保存的值
        P.js("() => { [...document.querySelectorAll('#setbody .fr select')].find(s => [...s.options].some(o => o.value === 'blue-white')).id = 'theme-sel'; }")
        assert P.js("() => document.querySelector('#theme-sel').value") == v
    P.close()


@pytest.mark.parametrize("motion,fade", [("full", True), ("lite", True), ("off", False)])
def test_switch_crossfades_background_unless_motion_off(env, motion, fade):
    """换主题：新主题瞬时生效，旧底色铺一层 .theme-veil 用 --d-slow 只过渡 opacity 淡出（lite 按全局规则压到 --d-lite），然后拿走；动效关闭 = 瞬切（没有这一层）。"""
    P = page(env, motion=motion, ui_theme="", theme_hint_v=1)
    r = P.js("""() => { const v = THEME.apply('ink'); const cs = v && getComputedStyle(v);
        return {veil: !!v, theme: document.documentElement.dataset.theme, bg: v && v.style.backgroundColor,
                dur: cs && cs.transitionDuration, prop: cs && cs.transitionProperty, pe: cs && cs.pointerEvents}; }""")
    assert r["theme"] == "ink" and r["veil"] == fade
    if fade:
        assert r["dur"] == {"full": "0.32s", "lite": "0.15s"}[motion] and r["prop"].startswith("opacity") and r["pe"] == "none"   # --d-slow；lite 压到 --d-lite（lite 的全局 property 表以 opacity 打头）
        assert r["bg"] == "rgb(13, 20, 48)"                                                # 旧（格温）底色
    P.p.wait_for_timeout(800)
    assert P.js("() => document.querySelectorAll('.theme-veil').length") == 0
    assert theme(P) == ["ink", BG["ink"]]
    P.close()


def test_existing_user_prompt_try_and_revert_once(env):
    P = page(env, ui_theme="", theme_hint_v=0)                 # 老用户：格温、没看过提示；动效关闭 = 不等启动画面
    P.p.wait_for_selector("#toast.show .toast-act")
    assert "墨白" in P.js("() => document.querySelector('#toast').innerText")
    assert {"general": {"theme_hint_v": 1}} in P.saves          # 出现即记为看过
    assert theme(P)[0] == ""                                     # 不点不换
    P.p.click("#toast .toast-act")                               # 一键试墨白
    P.p.wait_for_function("() => document.documentElement.dataset.theme === 'ink'")
    P.p.wait_for_function("() => document.querySelector('#toast .toast-act') && document.querySelector('#toast').innerText.includes('换回')")
    assert P.S["general"]["ui_theme"] == "ink"
    P.p.click("#toast .toast-act")                               # 一键换回
    P.p.wait_for_function("() => !document.documentElement.hasAttribute('data-theme')")
    assert P.S["general"]["ui_theme"] == ""
    n = len([s for s in P.saves if "theme_hint_v" in (s.get("general") or {})])
    P.js("() => { THEME._p = false; THEME.promptMaybe(); }")     # 再来一次：theme_hint_v 已是 1，不再出
    P.p.wait_for_timeout(300)
    assert len([s for s in P.saves if "theme_hint_v" in (s.get("general") or {})]) == n
    P.close()


@pytest.mark.parametrize("general", [{"ui_theme": "", "theme_hint_v": 1}, {"ui_theme": "ink", "theme_hint_v": 0}, {"ui_theme": ""}])
def test_no_prompt_for_new_install_or_already_seen(env, general):
    """新装（config.py 首次启动已写 ink + theme_hint_v = 1）、看过的、已经在用新主题的、后端没给这个键的：都不出提示。"""
    P = page(env, **general)
    P.p.wait_for_timeout(600)
    assert not P.js("() => document.querySelector('#toast').classList.contains('show')")
    assert not [s for s in P.saves if "theme_hint_v" in (s.get("general") or {})]
    P.close()


@pytest.mark.parametrize("lang", ["en", "es", "ja", "ko"])
def test_theme_strings_in_every_language(env, lang):
    P = page(env, lang=lang, ui_theme="", theme_hint_v=1)
    got = P.js("() => ['ui_theme', 'ui_theme_d', 'theme_gwen', 'theme_ink', 'theme_bw', 'theme_hint', 'theme_hint_try', 'theme_hint_tried', 'theme_hint_back', 'theme_hint_backed'].map(k => [k, t(k)])")
    zh = P.js("() => { const l = LANG; LANG = 'zh'; const r = t('theme_hint'); LANG = l; return r; }")
    for k, v in got:
        assert v and v != k, (lang, k)
    assert dict(got)["theme_hint"] != zh                     # 真翻译了，不是回退到中文
    P.close()
