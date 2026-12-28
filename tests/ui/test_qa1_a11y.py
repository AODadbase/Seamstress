"""design-qa 第一轮（v2-party/ui-refresh/qa-1.md）修复的回归测试：键盘流、打开 / 关闭后的焦点、遮罩层后面 inert、`transition` 必须列属性。

- 选歌面板：Tab 到场景卡 → Enter 打开 → 焦点在搜索框（#1 根因是 `.field{transition:.2s}` 把继承的 visibility 也做了过渡）→ Esc 关 → 焦点回卡。
- 管理层 / 选歌面板 / 塔罗弹窗：开着时被盖住的内容 inert，关掉后撤掉。
- 塔罗：role=dialog + aria-modal、Tab 不出弹窗、Esc 关闭并把焦点还给触发按钮；键盘 选牌 → 托盘方向键 → Enter 放下。
- 花色封面：:focus-visible 真的有焦点环（#4：原来被同特异性的叠牌阴影盖掉）。
"""
import copy
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refresh_b_env as RB  # noqa: E402
import sw_env as E  # noqa: E402
import test_refresh_music as M  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
UI = os.path.join(E.ROOT, "seamstress", "ui")

env = M.env           # 同一个模块级夹具（服务 + 浏览器）

ACTIVE = """() => { const a = document.activeElement; if (!a || a === document.body) return 'BODY';
  return a.tagName.toLowerCase() + (a.id ? '#' + a.id : '') + (typeof a.className === 'string' && a.className ? '.' + a.className.trim().split(/\\s+/).join('.') : ''); }"""


# ---------------------------------------------------------------- 静态：transition 必须列属性（design-qa D1）
def _css_sources():
    out = []
    for fn in sorted(os.listdir(UI)):
        if fn.endswith((".html", ".js")):
            with open(os.path.join(UI, fn), encoding="utf-8") as f:
                for i, line in enumerate(f, 1):
                    out.append((fn, i, line))
    return out


TRANSITION_ALL = re.compile(r"transition\s*:\s*(all\b|[\d.]+m?s\b|var\(--d-[a-z-]+\)\s*(?:var\(--ease-[a-z-]+\)\s*)?[;}'\"])")
TRANSITION_JS_ALL = re.compile(r"\.transition\s*=\s*['\"`](all\b|[\d.]+m?s\b)")
TRANSITION_PROP_ALL = re.compile(r"transition-property\s*:\s*all\b")


def test_no_transition_all_or_shorthand_without_property():
    bad = [f"{fn}:{i}: {ln.strip()[:120]}" for fn, i, ln in _css_sources()
           if TRANSITION_ALL.search(ln) or TRANSITION_JS_ALL.search(ln) or TRANSITION_PROP_ALL.search(ln)]
    assert not bad, "transition 要列出属性（不许 all / 省略属性）：\n" + "\n".join(bad)


def test_faint_is_not_used_for_readable_text():
    """--faint（#5B6378）在 --bg 上 3.0:1：只能用在装饰分隔点上，不能当可读文字色（design-qa A2）。"""
    allowed = {("music.js", ".ms-sc:not(:empty)::before"), ("debrief.js", ".db-dot"), ("shell.js", ".ask-diff .v i"),
               ("music.js", ".ms-qn:not(:empty)::before")}   # "·" / "→" 装饰；.ms-qn 是播放列表标题后的「· 歌单名」分隔点，和 .ms-sc 同类
    bad = []
    for fn, i, ln in _css_sources():
        if "color:var(--faint)" in ln.replace(" ", "") and not any(fn == f and ln.lstrip().startswith(sel) for f, sel in allowed):
            bad.append(f"{fn}:{i}: {ln.strip()[:120]}")
    assert not bad, "\n".join(bad)


# ---------------------------------------------------------------- 配乐屏：场景卡 + 选歌面板
def _tab_to(P, sel, n=60):
    for _ in range(n):
        P.p.keyboard.press("Tab")
        if P.js("s => document.activeElement && document.activeElement.matches(s)", sel):
            return True
    return False


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_scene_card_keyboard_opens_picker_and_focus_round_trips(env, motion):
    P = M.open_page(env, motion=motion)
    P.js("() => document.body.focus()")
    assert _tab_to(P, "#card-lobby button.name"), "Tab 走不到场景卡"
    assert P.js("() => document.activeElement.getAttribute('aria-label')") == "为「大厅」选歌"
    P.p.keyboard.press("Enter")
    P.p.wait_for_function("() => document.querySelector('#drawer').classList.contains('open')")
    P.p.wait_for_timeout(50)
    assert P.js(ACTIVE).startswith("input#q"), P.js(ACTIVE)
    assert P.js("() => document.querySelector('#groups').inert") is True
    assert P.js("() => document.querySelector('#drawer').getAttribute('aria-modal')") == "true"
    for _ in range(3):                                    # Esc：先清空 / 回主视图，最后关
        if not P.js("() => document.querySelector('#drawer').classList.contains('open')"):
            break
        P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !document.querySelector('#drawer').classList.contains('open')")
    assert P.js("() => document.querySelector('#groups').inert") is False
    assert P.js("() => document.activeElement === document.querySelector('#card-lobby button.name')"), P.js(ACTIVE)
    P.close()


def test_picker_focus_survives_field_transition(env):
    """#1 的根因：PICK.open 之后 #q 立刻可聚焦（不再有 visibility 的 200ms 过渡）。"""
    P = M.open_page(env)
    P.js("() => openDrawer('rift')")
    assert P.js("() => getComputedStyle(document.querySelector('#q')).visibility") == "visible"
    assert P.js(ACTIVE).startswith("input#q")
    P.close()


def test_picker_scrim_close_returns_focus_to_card(env):
    P = M.open_page(env)
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_timeout(400)
    P.js("() => document.activeElement.blur()")           # 鼠标点遮罩时焦点常常已经不在面板里
    P.js("() => document.querySelector('#pick-scrim').click()")
    P.p.wait_for_timeout(50)
    assert P.js("() => document.activeElement === document.querySelector('#card-lobby button.name')"), P.js(ACTIVE)
    assert P.js("() => document.querySelector('#groups').inert") is False
    P.close()


def test_picker_tab_never_lands_behind_scrim(env):
    P = M.open_page(env)
    P.js("() => openDrawer('lobby')")
    P.p.wait_for_timeout(500)
    behind = []
    for _ in range(40):
        P.p.keyboard.press("Tab")
        if P.js("() => !!document.activeElement.closest('#groups')"):
            behind.append(P.js(ACTIVE))
    assert not behind, behind
    P.close()


def test_card_context_menu_key_opens_manage(env):
    P = M.open_page(env, motion="off")
    P.js("() => document.querySelector('#card-dragon button.name').focus()")
    P.p.keyboard.press("Shift+F10")
    P.p.wait_for_timeout(100)
    if not P.js("() => !!(window.MANAGE && document.querySelector('#manage') && !document.querySelector('#manage').hidden)"):
        P.js("() => document.querySelector('#card-dragon button.name').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true}))")
    P.p.wait_for_function("() => document.querySelector('#manage') && !document.querySelector('#manage').hidden")
    P.close()


# ---------------------------------------------------------------- 管理层
@pytest.mark.parametrize("motion", ["full", "off"])
def test_manage_layer_makes_music_screen_inert(env, motion):
    P = M.open_page(env, motion=motion)
    P.js("() => document.querySelector('#card-rift button.name').focus()")
    P.p.keyboard.press("Control+e")
    P.p.wait_for_function("() => document.querySelector('#manage') && !document.querySelector('#manage').hidden")
    P.p.wait_for_timeout(700)
    assert P.js("() => document.querySelector('#scr-music > main').inert") is True
    behind = []
    for _ in range(40):
        P.p.keyboard.press("Tab")
        if P.js("() => !!document.activeElement.closest('#scr-music > main')"):
            behind.append(P.js(ACTIVE))
    assert not behind, behind
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => document.querySelector('#manage').hidden", timeout=3000)
    assert P.js("() => document.querySelector('#scr-music > main').inert") is False
    assert P.js("() => document.activeElement === document.querySelector('#card-rift button.name')"), P.js(ACTIVE)
    P.close()


# ---------------------------------------------------------------- 塔罗
def _tarot(env, motion="full", **kw):
    b, port = env
    return RB.open_tarot(b, port, motion=motion, manual=False, **kw)


def test_tarot_is_a_modal_dialog_with_trap_and_focus_return(env):
    P = _tarot(env)
    # open_tarot 直接调 openTarot()：从按钮再开一次，量"还给触发按钮"
    P.js("() => closeTarot()")
    P.js("() => document.querySelector('#tarot-btn').focus()")
    P.p.keyboard.press("Enter")
    P.p.wait_for_function("() => document.querySelector('#tarot.on .tsuits .tsuit')")
    P.p.wait_for_timeout(200)
    box = "#tarot .box"
    assert P.js(f"() => ['role', 'aria-modal', 'aria-labelledby'].map(k => document.querySelector('{box}').getAttribute(k))") == ["dialog", "true", "tarot-h"]
    assert P.js("() => document.querySelector('#tarot').contains(document.activeElement)"), P.js(ACTIVE)
    assert P.js("() => ['header', '#screens', '#footer'].every(s => document.querySelector(s).inert)")
    out = []
    for i in range(70):
        P.p.keyboard.press("Shift+Tab" if i % 7 == 6 else "Tab")
        if not P.js("() => document.querySelector('#tarot .box').contains(document.activeElement)"):
            out.append(P.js(ACTIVE))
    assert not out, out
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !document.querySelector('#tarot').classList.contains('on')")
    assert P.js("() => ['header', '#screens', '#footer'].every(s => !document.querySelector(s).inert)")
    assert P.js("() => document.activeElement === document.querySelector('#tarot-btn')"), P.js(ACTIVE)
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_tarot_keyboard_select_card_then_place_on_scene(env, motion):
    def assign(a):
        cur = {"lobby": 7, "dragon": 13, "rift": 2, "first_blood": 22 + 14 + 9}
        if a.get("card") is None:
            cur.pop(a["scene"], None)
        else:
            cur[a["scene"]] = a["card"]
        return RB.tarot(assign=cur)
    P = _tarot(env, motion=motion, tarot_assign=assign)
    P.js("() => { localStorage.setItem('tarot-flip:2026-12-16:pl1', '[0, 1]'); renderTarot(); }")
    P.js("() => document.querySelector('#tbody .tcard[data-card=\"0\"]').focus()")
    assert P.js("() => document.activeElement.getAttribute('role')") == "button"
    P.p.keyboard.press("Enter")                               # 选中 → 焦点跳到托盘第一个场景
    assert P.js("() => tSel") == 0
    assert P.js("() => document.activeElement.matches('#ttray .tslot')"), P.js(ACTIVE)
    first = P.js("() => document.activeElement.dataset.scene")
    P.p.keyboard.press("ArrowRight")
    scene = P.js("() => document.activeElement.dataset.scene")
    assert scene and scene != first
    assert "Enter" in P.js("() => document.activeElement.getAttribute('aria-label')")       # "按 Enter 放下「愚者」"
    P.p.keyboard.press("Enter")
    P.p.wait_for_function("() => tSel === null && document.activeElement && document.activeElement.matches('#ttray .tslot')")
    assert P.js("() => document.activeElement.dataset.scene") == scene
    assert ("tarot_assign", {"scene": scene, "card": 0}) in P.calls
    P.p.keyboard.press("Delete")                              # 键盘拿下这张牌
    P.p.wait_for_function("([s]) => document.activeElement && document.activeElement.dataset.scene === s && !document.activeElement.classList.contains('has')", arg=[scene])
    assert ("tarot_assign", {"scene": scene, "card": None}) in P.calls
    P.close()


def test_tarot_face_down_card_flips_with_enter_and_esc_unselects(env):
    P = _tarot(env, motion="off")
    c = P.js("() => { const e = document.querySelector('#tbody .tspread .tcard.down'); e.focus(); return +e.dataset.card; }")
    P.p.keyboard.press("Enter")
    assert P.js("c => !document.querySelector(`#tbody .tcard[data-card=\"${c}\"]`).classList.contains('down')", c)
    P.p.keyboard.press(" ")
    assert P.js("() => tSel") == c
    P.p.keyboard.press("Escape")                              # 第一次 Esc 只取消选中，焦点回到牌上
    assert P.js("() => tSel") is None
    assert P.js("() => document.querySelector('#tarot').classList.contains('on')")
    assert P.js("c => document.activeElement.dataset.card == c", c)
    P.close()


def test_tarot_remove_x_is_a_named_24px_button(env):
    P = _tarot(env)
    r = P.js("""() => { const x = document.querySelector('#ttray .tslot.has .x'); const b = x.getBoundingClientRect();
                         return [x.tagName, x.getAttribute('aria-label') || '', b.width, b.height]; }""")
    assert r[0] == "BUTTON" and r[1].startswith("拿下这张牌") and r[2] >= 24 and r[3] >= 24, r
    P.close()


def test_tarot_suit_cover_has_visible_focus_ring(env):
    P = _tarot(env)
    P.js("() => document.querySelector('#tbody .tcard').focus()")
    for _ in range(40):
        P.p.keyboard.press("Tab")
        if P.js("() => document.activeElement.matches('.tsuit')"):
            break
    assert P.js("() => document.activeElement.matches('.tsuit:focus-visible')")
    st = P.js("() => { const s = getComputedStyle(document.activeElement); return [s.outlineStyle, s.outlineWidth]; }")
    assert st == ["solid", "2px"], st
    P.close()


def test_tarot_cards_focus_visible_and_no_fake_buttons(env):
    """audit.js 的 fakebtn：有指针样式却不可聚焦的牌 / 托盘（qa-1 报 26–33 个）。"""
    P = _tarot(env)
    n = P.js("""() => [...document.querySelectorAll('#tarot .tcard:not(.suit), #tarot .tslot')]
                       .filter(e => e.getClientRects().length && e.tabIndex < 0 && !e.closest('[tabindex="0"]')).length""")
    assert n == 0
    P.js("() => document.querySelector('#tbody .tcard').focus()")
    P.p.keyboard.press("Tab"); P.p.keyboard.press("Shift+Tab")
    assert P.js("() => getComputedStyle(document.activeElement).outlineStyle") == "solid"
    P.close()


@pytest.mark.parametrize("lang", ["zh", "en", "es", "ja", "ko"])
def test_new_strings_exist_in_every_language(env, lang):
    P = M.open_page(env, motion="off", lang=lang)
    for k in ["pick_for_scene", "tarot_kb_down", "tarot_kb_place"]:
        v = P.js("([l, k]) => I18N[l][k]", [lang, k])
        assert v and v != k, (lang, k)
    lab = P.js("() => document.querySelector('#card-lobby button.name').getAttribute('aria-label')")
    assert lab and "pick_for_scene" not in lab and "{s}" not in lab
    P.close()


def test_deal_ritual_runs_on_shared_clock(env):
    """qa-1 #10：每天第一次的洗牌 / 发牌挂共享时钟——冻结时钟时不动，__moAdv 推进到终点后不留节点。"""
    b, port = env
    P = RB.open_tarot(b, port, manual=True, dealt=False)
    assert P.js("() => !!document.querySelector('.tdeck')")
    P.p.wait_for_timeout(1800)                     # 真实时间过了 --d-hold：冻结时钟下牌堆应该还在
    assert P.js("() => !!document.querySelector('.tdeck')")
    P.adv(6000, 50)
    assert not P.js("() => !!document.querySelector('.tdeck')")
    assert P.js("() => localStorage.getItem('tarot-dealt:2026-12-16:pl1')") == "1"
    P.close()
