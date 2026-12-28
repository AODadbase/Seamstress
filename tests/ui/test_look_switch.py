"""round9 PR-2：配乐屏外观开关的骨架（LANDING-PLAN §2 / §3.3 / §7 PR-2；MOTION-DESIGN §10）。
<html data-look>：'' = 经典（没有这个属性，旧配乐屏原样）/ silk / poster。这一版还没有任何外观样式、没有设置入口，用户看不到。
- 首帧：<head> 第二个脚本按 ?look=（app.py 带上）或 localStorage 套上，接口还没回来时第 0 帧就是目标外观，之后不再改动；
- 换外观不重载页面；焦点留在原控件上，原控件在新外观里看不见就落到 #stage 第一个按钮；
- 过场 = lite 版遮罩（--bg-deep，--d-instant 淡入 → 同一帧换 → --d-lite 淡出，只动 opacity，共享时钟上），动效关闭 / 配乐屏不在前台 = 瞬切；
  再次切换 = 进行中的过场跳到终态；
- data-look 为空时经典不受影响：往返一次逐像素不变，CSS 里不允许出现能匹配空值的 data-look 选择器。"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_shell as TS  # noqa: E402
import test_theme_ui as TU  # noqa: E402

pytest.importorskip("playwright.sync_api")
env = TS.env

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INDEX = os.path.join(ROOT, "seamstress", "ui", "index.html")


def look(P):
    return P.js("() => document.documentElement.dataset.look || ''")


def state(P):
    return P.js("""() => { const m = document.querySelector('.look-mask');
        return {look: document.documentElement.dataset.look || '', attr: document.documentElement.hasAttribute('data-look'),
                mask: document.querySelectorAll('.look-mask').length, op: m ? parseFloat(m.style.opacity || '0') : null}; }""")


# ---------------- 首帧：?look= 优先，其次 localStorage；接口没回来就已经是目标外观，之后不再变 ----------------
FIRST_FRAME_PROBE = """
window.__lookLog = []; window.__lookFirst = undefined;
try { localStorage.setItem('ui_look', %r); } catch (e) {}
new MutationObserver(ms => ms.forEach(m => window.__lookLog.push(document.documentElement.getAttribute('data-look'))))
  .observe(document, {subtree: true, attributes: true, attributeFilter: ['data-look']});
requestAnimationFrame(() => { window.__lookFirst = document.documentElement.getAttribute('data-look') || ''; });
"""


@pytest.mark.parametrize("q,ls,want", [("silk", "poster", "silk"), ("poster", "", "poster"), ("", "poster", ""), (None, "poster", "poster"),
                                       (None, "silk", "silk"), ("bogus", "silk", ""), (None, "bogus", "")])
def test_first_frame_look_from_window_url_then_localstorage(env, q, ls, want):
    """第 0 帧（第一个 rAF，接口一直挂着，init() 还没跑）data-look 就是目标值；整个过程中 data-look 最多被写一次（不先经典再换）。
    第 0 帧截图：测试注入一条只认 data-look 的探针样式，截图像素就是目标外观的探针色（经典 = 原底色）。"""
    b, port = env
    ctx = b.new_context(viewport={"width": 960, "height": 680})
    ctx.add_init_script(FIRST_FRAME_PROBE % ls)
    ctx.add_init_script("""new MutationObserver((ms, o) => { if (!document.head) return; o.disconnect();
          const s = document.createElement('style');
          s.textContent = '#look-probe{position:fixed;left:0;top:0;width:8px;height:8px;z-index:2147483647;background:#000}'
            + 'html[data-look="silk"] #look-probe{background:#00ff00} html[data-look="poster"] #look-probe{background:#ff00ff}';
          document.head.append(s); const d = document.createElement('div'); d.id = 'look-probe'; document.documentElement.append(d);
        }).observe(document, {childList: true, subtree: true});""")
    p = ctx.new_page()
    p.route("**/api/**", lambda r: None)                     # 接口一直挂着：只看 <head> 脚本
    url = f"http://127.0.0.1:{port}/index.html" + ("" if q is None else "?look=" + q)
    p.goto(url, wait_until="domcontentloaded")
    p.wait_for_function("() => window.__lookFirst !== undefined")
    assert p.evaluate("() => window.__lookFirst") == want
    log = p.evaluate("() => window.__lookLog")
    assert log == ([want] if want else []), log               # 只在首帧前写过一次；经典从来没有这个属性
    png = p.screenshot(clip={"x": 2, "y": 2, "width": 1, "height": 1})        # 探针（经典 = 黑）
    from io import BytesIO

    from PIL import Image
    px = Image.open(BytesIO(png)).convert("RGB").getpixel((0, 0))
    probe = {"silk": (0, 255, 0), "poster": (255, 0, 255)}
    assert px == probe.get(want, (0, 0, 0)), px
    ctx.close()


@pytest.mark.parametrize("v,want", [("", ""), ("silk", "silk"), ("poster", "poster"), ("bogus", "")])
def test_startup_aligns_to_saved_setting(env, v, want):
    """init() 按设置对齐（瞬时，没有遮罩）：未知值 = 经典。"""
    P = TU.page(env, ui_theme="", theme_hint_v=1, ui_look=v)
    s = state(P)
    assert s["look"] == want and s["attr"] == bool(want) and s["mask"] == 0
    assert P.js("() => localStorage.getItem('ui_look')") in (want, None)
    P.close()


# ---------------- 换外观：不重载、焦点保留、过场只是 lite 遮罩 ----------------
def _focus_card(P):
    return P.js("""() => { const b = document.querySelector('#scr-music .card button'); b.focus(); window.__noReload = 1;
        return document.activeElement === b; }""")


@pytest.mark.parametrize("motion", ["full", "lite"])
def test_switch_without_reload_keeps_focus_with_mask(env, motion):
    P = TU.page(env, motion=motion, ui_theme="", theme_hint_v=1)
    assert _focus_card(P)
    P.js("() => { window.__moManual = true; window.__f0 = document.activeElement; LOOK.apply('silk'); }")
    s = state(P)
    assert s["mask"] == 1 and s["look"] == ""                 # 遮罩先淡入，还没换
    m = P.js("""() => { const cs = getComputedStyle(document.querySelector('.look-mask'));
        return {pe: cs.pointerEvents, bg: cs.backgroundColor, aria: document.querySelector('.look-mask').getAttribute('aria-hidden'),
                deep: getComputedStyle(document.documentElement).getPropertyValue('--bg-deep').trim(), tr: cs.transitionDuration}; }""")
    assert m["pe"] == "none" and m["aria"] == "true"
    assert m["bg"] == "rgb(7, 11, 28)" and m["deep"].upper() == "#070B1C"   # --bg-deep
    d = P.js("() => [MO.D.instant, MO.D.lite]")
    assert d == [80, 150]
    P.adv(48)
    s = state(P)
    assert s["look"] == "" and 0 < s["op"] < 1
    P.adv(48)                                                 # 过了 --d-instant：同一帧换好，遮罩开始淡出
    s = state(P)
    assert s["look"] == "silk" and s["mask"] == 1
    P.adv(160)                                                # --d-lite 之后遮罩拿走
    s = state(P)
    assert s == {"look": "silk", "attr": True, "mask": 0, "op": None}
    assert P.js("() => window.__noReload === 1 && document.activeElement === window.__f0")
    assert P.js("() => MO.activeCount()") == 0
    assert P.js("() => localStorage.getItem('ui_look')") == "silk"
    P.close()


def test_motion_off_is_instant(env):
    P = TU.page(env, motion="off", ui_theme="", theme_hint_v=1)
    assert _focus_card(P)
    r = P.js("""() => { const f = document.activeElement; const ret = LOOK.apply('poster');
        return {ret, look: document.documentElement.dataset.look, mask: document.querySelectorAll('.look-mask').length,
                focus: document.activeElement === f, tasks: MO.activeCount()}; }""")
    assert r == {"ret": None, "look": "poster", "mask": 0, "focus": True, "tasks": 0}
    P.close()


def test_switch_when_music_screen_hidden_or_covered_is_instant(env):
    """配乐屏不在前台（组排页）或者被弹窗盖着：看不见，不出遮罩，直接换。"""
    P = TU.page(env, motion="full", ui_theme="", theme_hint_v=1)
    P.js("() => openSettings('general')")
    P.p.wait_for_selector("#settings.on")
    r = P.js("() => { LOOK.apply('silk'); return [document.documentElement.dataset.look, document.querySelectorAll('.look-mask').length]; }")
    assert r == ["silk", 0]
    P.js("() => closeSettings()")
    P.js("() => NAV.go('party', 'click')")
    P.p.wait_for_function("() => document.querySelector('#scr-music').inert")
    r = P.js("() => { LOOK.apply('poster'); return [document.documentElement.dataset.look, document.querySelectorAll('.look-mask').length]; }")
    assert r == ["poster", 0]
    P.close()


def test_focus_falls_back_to_stage_first_button(env):
    """原来的控件在新外观里看不见了：焦点落到 #stage 第一个看得见的按钮（#stage 在 PR-3 才有，这里用测试夹具搭一个）。"""
    P = TU.page(env, motion="off", ui_theme="", theme_hint_v=1)
    r = P.js("""() => {
        const st = document.createElement('div'); st.id = 'stage';
        st.innerHTML = '<button type="button" id="st-h" hidden>h</button><button type="button" id="st-1">1</button><button type="button" id="st-2">2</button>';
        document.querySelector('#scr-music main').prepend(st);
        const s = document.createElement('style'); s.textContent = 'html[data-look="poster"] #scr-music .card button{display:none}'; document.head.append(s);
        document.querySelector('#scr-music .card button').focus();
        LOOK.apply('poster'); const a = document.activeElement.id;
        document.querySelector('#st-2').focus(); LOOK.apply('silk');        // 原控件还看得见：不动
        return [a, document.activeElement.id]; }""")
    assert r == ["st-1", "st-2"]
    P.close()


def test_switch_again_mid_mask_jumps_to_end(env):
    """过场中再换：进行中的那次跳到终态（目标外观已提交、遮罩拿掉），新的一次从这里开始；任何时候最多一层遮罩，最后没有残留。"""
    P = TU.page(env, motion="full", ui_theme="", theme_hint_v=1)
    P.js("() => { window.__moManual = true; LOOK.apply('silk'); }")
    P.adv(32)
    r = P.js("() => { LOOK.apply('poster'); return [document.documentElement.dataset.look || '', document.querySelectorAll('.look-mask').length]; }")
    assert r == ["silk", 1]                                   # silk 已跳到终态，poster 的遮罩刚开始
    P.adv(112)                                                # poster 已提交、正在淡出
    r = P.js("() => { LOOK.apply(''); return [document.documentElement.dataset.look || '', document.querySelectorAll('.look-mask').length]; }")
    assert r == ["poster", 1]
    P.adv(400)
    assert state(P) == {"look": "", "attr": False, "mask": 0, "op": None}
    # 换回当前外观：什么都不做
    assert P.js("() => [LOOK.apply(''), document.querySelectorAll('.look-mask').length]") == [None, 0]
    assert P.js("() => MO.activeCount()") == 0
    P.close()


def test_idle_after_switch_has_no_running_loops(env):
    """真实时间：换完 3 秒后没有在跑的动画、共享时钟没有订阅者（ui-skill §3.5）。"""
    P = TU.page(env, motion="full", ui_theme="", theme_hint_v=1)
    P.js("() => LOOK.apply('silk')")
    P.p.wait_for_function("() => document.documentElement.dataset.look === 'silk' && !document.querySelector('.look-mask')", timeout=3000)
    P.p.wait_for_timeout(3000)
    r = P.js("() => [document.getAnimations().filter(a => a.playState === 'running').length, MO.activeCount()]")
    assert r == [0, 0], r
    P.close()


def test_sync_follows_saved_setting_and_window_url(env):
    """自动保存回来（FLOW after → LOOK.sync）按 SET 对齐；窗口地址上带了 ?look= 就跟着改（重载时首帧也对）。"""
    P = TU.page(env, motion="off", ui_theme="", theme_hint_v=1, ui_look="")
    P.js("() => history.replaceState(null, '', location.pathname + '?theme=&look=')")
    P.js("() => { SET.general.ui_look = 'poster'; LOOK.sync(); }")
    assert look(P) == "poster"
    assert P.js("() => new URLSearchParams(location.search).get('look')") == "poster"
    P.js("() => { SET.general.ui_look = 'nope'; LOOK.sync(); }")
    assert look(P) == "" and P.js("() => new URLSearchParams(location.search).get('look')") == ""
    P.js("() => { delete SET.general.ui_look; LOOK.apply('silk'); LOOK.sync(); }")    # 老后端没有这个键：不动
    assert look(P) == "silk"
    P.close()


# ---------------- 经典不受影响 ----------------
def test_classic_pixels_unchanged_after_round_trip(env):
    """data-look 为空 = 经典：往返一次（silk → 经典）后逐像素和之前一样，<html> 上没有 data-look，没有残留节点。"""
    P = TU.page(env, motion="off", ui_theme="", theme_hint_v=1)
    P.js("() => document.activeElement && document.activeElement.blur()")
    before = P.p.screenshot()
    P.js("() => { LOOK.apply('silk'); LOOK.apply(''); }")
    P.js("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert state(P) == {"look": "", "attr": False, "mask": 0, "op": None}
    assert P.p.screenshot() == before
    P.close()


def test_look_css_never_matches_classic():
    """之后各 PR 的外观样式只能写成 html[data-look="silk" | "poster"] …：不许出现能匹配经典（没有属性 / 空值）的写法。"""
    src = open(INDEX, encoding="utf-8").read()
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", src, re.S))
    sels = re.findall(r"\[data-look[^\]]*\]", css)
    bad = [s for s in sels if not re.fullmatch(r'\[data-look="(silk|poster)"\]', s)]
    assert not bad, bad
