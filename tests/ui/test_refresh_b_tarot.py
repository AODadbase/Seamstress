"""UI 刷新 2.2 §2（dev B）：塔罗小阿卡纳默认收起成一排四张封面、点封面同一行展开 14 张、底部常驻场景托盘。

George 2026-12-16："把那四个小阿卡那默认收起然后合并成一排就这四张封面，然后点击封面才会拉开展示14张初始盖住的塔罗牌"。
真实 index.html，/api/** 用桩；时钟冻结（__moManual + __moAdv）逐帧推进。
"""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refresh_b_env as RB  # noqa: E402
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

RUNNING = "() => document.getAnimations().filter(a => a.playState === 'running').length"
# 断言失败时列出还在播的动画（12-28：CI 上展开扇形、推进 460ms 后仍有 6 个在播，本地复现不了，靠这份清单在 CI 上定位）
RUNNING_WHO = r"""() => document.getAnimations().filter(a => a.playState === 'running').map(a => { const t = a.effect && a.effect.target;
  const c = t ? (t.className && t.className.baseVal !== undefined ? t.className.baseVal : t.className) : '';
  const tm = a.effect ? a.effect.getComputedTiming() : {};
  return [a.constructor.name, a.animationName || a.transitionProperty || (a.effect && a.effect.getKeyframes().flatMap(k => Object.keys(k)).filter(x => !['offset', 'easing', 'composite', 'computedOffset'].includes(x)).join('+')),
          t ? t.tagName.toLowerCase() + '.' + String(c).trim().split(/\s+/).join('.') : '?', Math.round(a.currentTime), Math.round(tm.endTime || 0), a.startTime == null ? 'nostart' : Math.round(a.startTime), MO.now()].join(' | '); })"""


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def page(env, **kw):
    b, port = env
    return RB.open_tarot(b, port, **kw)


def geom(P):
    return P.js("""() => { const r = e => { const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.right), Math.round(b.bottom)]; };
        const row = document.querySelector('.tsuits');
        return {row: r(row), covers: [...row.querySelectorAll('.tsuit')].map(r), fan: [...row.querySelectorAll('.tfan:not(.going) .tfs')].map(r),
                tray: r(document.querySelector('#ttray')), body: r(document.querySelector('#tbody')),
                open: [...row.querySelectorAll('.tsuit')].map(w => w.getAttribute('aria-expanded'))}; }""")


def test_four_covers_collapsed_by_default_with_real_progress(env):
    P = page(env)
    g = geom(P)
    assert len(g["covers"]) == 4 and g["fan"] == [] and g["open"] == ["false"] * 4
    assert len({c[1] for c in g["covers"]}) == 1                                   # 一排
    assert P.js("() => document.querySelectorAll('#tbody .tcard').length") == 22 + 4    # 56 张小阿卡纳不在 DOM 里
    labs = P.js("() => [...document.querySelectorAll('.tsuit')].map(w => [w.querySelector('.tslab b').textContent, w.querySelector('.tslab .pg').textContent, w.querySelector('.tcard .nm').textContent])")
    assert labs[0] == ["权杖", "未翻 · 0/14", "×14"]
    assert labs[1] == ["圣杯", "已翻 1/14 · 1 张在「第一滴血」", "×14"]           # 放到场景上的牌算已翻
    assert P.js("() => document.querySelector('.tsuit img').getAttribute('src')") == "tarot/22.jpg"   # 封面 = 该花色的 Ace
    # 少于 14 张的花色写真实数；没抽到的花色不出封面
    P.close()
    P = page(env, tarot=RB.tarot(n=22 + 14 * 2))
    assert P.js("() => document.querySelectorAll('.tsuit').length") == 2
    P.close()


def test_expand_fans_14_face_down_in_same_row_then_collapse(env):
    P = page(env)
    g0 = geom(P)
    # 用键盘展开（聚焦封面按 Enter，和点封面同一个 toggleSuit），不移动真实指针：P.p.click 会把指针留在封面上，展开时卡片从指针下滑过 / 滑进，
    # 浏览器按悬停起 .tcard 的 transform、.sheen 的 opacity 过渡（离开一张 + 进入一张 = 6 个）。悬停在真实帧里才更新，
    # CI runner 慢时落在手动时钟推进完之后，被当成「展开动画没收尾」（12-28 CI 上 assert 6 == 0，本地把指针挪到落点能复现同样 6 个）。
    # 这里只量扇形自己的动画（悬停过渡是浏览器对指针的正常反馈，几百毫秒后自然结束）
    P.p.focus(".tsuit[data-su='1']"); P.p.keyboard.press("Enter")
    P.adv(16)
    assert P.js("() => document.querySelectorAll('.tfan .tfs').length") == 14
    assert P.js("() => document.querySelectorAll('.tfan .tcard.down').length") == 13         # 1 张已在场景上 = 正面
    # 只动 transform / opacity；14 张同时开始、同一时长（--d-fan，不 stagger）
    props = P.js("""() => { const out = new Set(), t = new Set(); for (const a of document.getAnimations()) { const k = a.effect.getKeyframes();
        k.forEach(f => Object.keys(f).filter(x => !['offset', 'easing', 'composite', 'computedOffset'].includes(x)).forEach(x => out.add(x)));
        if (a.effect.target.closest('.tfs')) t.add(a.effect.getTiming().delay + ':' + a.effect.getTiming().duration); } return [[...out].sort(), [...t]]; }""")
    assert set(props[0]) <= {"transform", "opacity"}, props
    d = P.js("() => [MO.D.fan, MO.D.fold]")
    assert d == [320, 120] and f"{d[1]}:{d[0]}" in props[1] and len(props[1]) == 2       # transform 320 / opacity 128，同一 delay
    P.adv(460)
    assert P.js(RUNNING) == 0, P.js(RUNNING_WHO)
    g1 = geom(P)
    assert g1["open"] == ["false", "true", "false", "false"]
    assert g1["row"] == g0["row"] and g1["tray"] == g0["tray"]                        # 整行高度不变，托盘不跳
    sel = g1["covers"][1]
    others = [g1["covers"][i] for i in (0, 2, 3)]
    assert all(o[0] < sel[0] for o in others) and others[1][0] - others[0][0] == 14  # 其余三张叠在左边，每张露 14px
    assert g1["fan"][0][0] > sel[2] and all(f[3] <= g1["row"][3] for f in g1["fan"])  # 扇形在选中封面右边、不出这一行
    assert g1["fan"][-1][2] <= g1["row"][2] + 1
    # 再点一次收起：--d-fan-out 后扇形移除、封面回到四等分
    P.p.focus(".tsuit[data-su='1']"); P.p.keyboard.press("Enter")
    P.adv(16)
    assert P.js("() => document.querySelectorAll('.tfan').length") == 1
    P.adv(240)
    assert P.js("() => document.querySelectorAll('.tfan').length") == 0 and P.js(RUNNING) == 0, P.js(RUNNING_WHO)
    assert geom(P)["covers"] == g0["covers"]
    P.close()


def test_switch_suits_and_esc_and_keyboard(env):
    P = page(env)
    P.p.click(".tsuit[data-su='0'] .tcard")
    P.adv(500)
    P.p.click(".tsuit[data-su='2'] .tcard", position={"x": 5, "y": 30})               # 摞里的另一张 = 切组
    P.adv(600)
    assert geom(P)["open"] == ["false", "false", "true", "false"]
    assert P.js("() => document.querySelectorAll('.tfan').length") == 1
    assert "宝剑" in P.js("() => document.querySelector('.tminorh').textContent")
    P.p.keyboard.press("Escape")
    P.adv(300)
    assert P.js("() => document.querySelectorAll('.tfan').length") == 0
    assert P.js("() => document.querySelector('#tarot').classList.contains('on')")   # Esc 先收起花色，不关弹窗
    P.p.focus(".tsuit[data-su='3']")
    P.p.keyboard.press("Enter")
    P.adv(500)
    assert geom(P)["open"][3] == "true"
    P.close()


@pytest.mark.parametrize("motion", ["lite", "off"])
def test_motion_levels(env, motion):
    P = page(env, motion=motion)
    P.p.click(".tsuit[data-su='1'] .tcard")
    P.adv(16)
    tf = P.js("""() => document.getAnimations().filter(a => a.effect.target.closest && a.effect.target.closest('.tsuits') && a.effect.getKeyframes().some(k => k.transform)).length""")
    assert tf == 0
    if motion == "off":
        assert P.js("() => document.getAnimations().filter(a => a.effect.target && a.effect.target.closest && a.effect.target.closest('.tsuits')).length") == 0
    else:
        assert P.js("() => Math.max(0, ...document.getAnimations().filter(a => a.effect.target.closest && a.effect.target.closest('.tfan')).map(a => a.effect.getTiming().duration))") <= 150
    P.adv(200)
    assert P.js("() => document.querySelectorAll('.tfan .tfs').length") == 14
    P.close()


def test_drag_first_major_to_last_scene_at_960x680_without_scrolling(env):
    assigned = []

    def assign(a):
        assigned.append(a)
        d = copy.deepcopy(RB.tarot()["data"])
        d["assign"][a["scene"]] = a["card"]
        return {"ok": True, "data": d}
    P = page(env, w=960, h=680, tarot_assign=assign, manual=False)
    P.js("() => toggleSuit(1)")
    P.p.wait_for_function("() => document.querySelector('.tfan') && !document.getAnimations().some(a => a.effect.target.closest && a.effect.target.closest('.tsuits') && a.playState === 'running')")
    g = geom(P)
    # 960×680：展开后托盘不压住扇形（DESIGN §2.5 那 20px 的重叠），整页不需要滚动
    assert g["tray"][1] >= g["row"][3] and all(f[3] <= g["tray"][1] for f in g["fan"])
    assert P.js("() => { const b = document.querySelector('#tbody'); return b.scrollHeight <= b.clientHeight + 1; }")
    assert P.js("() => [...document.querySelectorAll('.tslot')].every(s => { const r = s.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })")
    # < 760 高：托盘单行横向滚动
    assert P.js("() => getComputedStyle(document.querySelector('.tslotrow')).flexWrap") == "nowrap"
    assert P.js("() => document.querySelector('.tslotrow').getBoundingClientRect().height") < 48
    assert "setInterval" not in P.js("() => tDragStart.toString()")                 # 自动滚动的 setInterval 删除
    src = P.js("() => { const r = document.querySelector('#tbody .tspread .tcard').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    P.js("() => document.querySelector('.tslotrow').scrollLeft = 1e4")              # 最后一个场景在单行托盘的最右边
    dst = P.js("() => { const s = [...document.querySelectorAll('.tslot')].pop(); s.scrollIntoView({inline: 'nearest'}); const r = s.getBoundingClientRect(); return [s.dataset.scene, r.left + r.width / 2, r.top + r.height / 2]; }")
    P.p.mouse.move(*src)
    P.p.mouse.down()
    for k in range(1, 13):
        P.p.mouse.move(src[0] + (dst[1] - src[0]) * k / 12, src[1] + (dst[2] - src[1]) * k / 12)
    assert P.js("() => document.querySelector('.tslot.hot') && document.querySelector('.tslot.hot').dataset.scene") == dst[0]
    P.p.mouse.up()
    P.p.wait_for_function("() => !document.querySelector('.tcard.ghost')")
    P.p.wait_for_timeout(300)
    assert assigned and assigned[-1] == {"scene": dst[0], "card": 0}
    assert P.js("() => document.querySelector('#tbody').scrollTop") == 0
    P.close()


def test_drag_card_from_open_fan_to_tray(env):
    assigned = []
    P = page(env, w=1280, h=800, manual=False, tarot_assign=lambda a: (assigned.append(a), RB.tarot())[1])
    P.js("() => toggleSuit(3)")
    P.p.wait_for_function("() => document.querySelector('.tfan') && !document.getAnimations().some(a => a.effect.target.closest && a.effect.target.closest('.tsuits') && a.playState === 'running')")
    src = P.js("() => { const r = document.querySelectorAll('.tfan .tcard')[13].getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    dst = P.js("() => { const r = document.querySelector('.tslot[data-scene=lobby]').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    P.p.mouse.move(*src); P.p.mouse.down()
    for k in range(1, 11):
        P.p.mouse.move(src[0] + (dst[0] - src[0]) * k / 10, src[1] + (dst[1] - src[1]) * k / 10)
    P.p.mouse.up()
    P.p.wait_for_timeout(600)
    assert assigned and assigned[-1] == {"scene": "lobby", "card": 22 + 3 * 14 + 13}
    P.close()


def test_tray_two_rows_when_tall_and_collapsed_on_reopen(env):
    P = page(env, w=1920, h=1080)
    assert P.js("() => getComputedStyle(document.querySelector('.tslotrow')).flexWrap") == "wrap"
    P.js("() => toggleSuit(0)")
    P.adv(500)
    P.js("() => { closeTarot(); }")
    P.js("() => openTarot()")
    P.p.wait_for_function("() => document.querySelector('#tarot.on .tsuits .tsuit')")
    assert geom(P)["open"] == ["false"] * 4                                          # 每次打开弹窗都收起（只存内存）
    P.close()


def test_flip_all_counts_folded_suits_and_error_state(env):
    P = page(env)
    P.js("() => flipAll()")
    P.p.wait_for_timeout(300)
    assert P.js("() => [...document.querySelectorAll('.tslab .pg')].map(e => e.textContent.split(' · ')[0])") == ["已翻 14/14"] * 4
    P.close()
    b, port = env
    P = E.Page(b, port, None, w=1280, h=800, stub=RB.tarot_stubs(tarot={"ok": False, "error": "boom"}))
    P.js("() => openTarot()")
    P.p.wait_for_selector("#tbody .tload")
    assert "牌没发下来" in P.js("() => document.querySelector('#tbody').innerText")
    assert P.js("() => document.querySelectorAll('#tbody .tcard').length") == 0
    P.close()


def test_tarot_idle_after_expand(env):
    P = page(env, manual=False)
    P.js("() => toggleSuit(2)")
    P.p.mouse.move(2, 600)
    P.p.wait_for_timeout(3300)
    assert P.js("() => ({r: document.getAnimations().filter(a => a.playState === 'running').length, inf: document.getAnimations().filter(a => a.effect.getTiming().iterations === Infinity).length, mo: MO.activeCount()})") == {"r": 0, "inf": 0, "mo": 0}
    P.close()


@pytest.mark.parametrize("lang", ["en", "es", "ja", "ko"])
def test_other_languages_no_raw_keys(env, lang):
    P = page(env, lang=lang)
    P.js("() => toggleSuit(0)")
    P.adv(500)
    txt = P.js("() => document.querySelector('#tarot').innerText")
    assert "tarot_" not in txt and "undefined" not in txt and "{" not in txt
    P.close()


# ---------------------------------------------------------------- 悬停反馈（12-28 PM：塔罗卡悬停此前没有单独用例）
HOVER_CARD = """() => { const c = document.querySelectorAll('.tfan .tfs .tcard.down')[3], r = c.getBoundingClientRect();
    return {cx: (r.left + r.right) / 2, cy: (r.top + r.bottom) / 2, w: r.width, h: r.height,
            sheen: +getComputedStyle(c.querySelector('.sheen')).opacity, shadow: getComputedStyle(c.querySelector('.back')).boxShadow}; }"""


@pytest.mark.parametrize("motion", ["full", "off"])
def test_card_hover_lifts_glows_and_settles_back(env, motion):
    """指针移到扇形里一张背面朝上的牌上：抬起 8px、放大到 1.04、光泽亮起、背面金色描边阴影；移开后回到原位、光泽熄灭。
    过渡都是有限时长、会停（动效开：几百毫秒；动效关：没有过渡，立刻到位）。指针停在牌的正中，倾斜量为 0。"""
    P = page(env, motion=motion)
    P.p.mouse.move(2, 2)
    P.p.focus(".tsuit[data-su='1']"); P.p.keyboard.press("Enter")                 # 键盘展开，指针不在任何牌上
    P.adv(460)
    quiet = "() => document.getAnimations().filter(a => a.playState === 'running').length === 0"
    r0 = P.js(HOVER_CARD)
    assert r0["sheen"] == 0, r0
    P.p.mouse.move(r0["cx"], r0["cy"])
    if motion == "off":
        assert P.js(RUNNING) == 0, P.js(RUNNING_WHO)                             # 动效关：没有过渡
    P.p.wait_for_function(quiet, timeout=3000)                                   # 过渡会停（不循环）
    r1 = P.js(HOVER_CARD)
    assert abs(r1["cy"] - (r0["cy"] - 8)) <= 1, (r0, r1)                         # 抬起 8px
    assert abs(r1["w"] / r0["w"] - 1.04) <= .01 and abs(r1["h"] / r0["h"] - 1.04) <= .01, (r0, r1)
    assert r1["sheen"] == 1 and r1["shadow"] != r0["shadow"] and "rgba(232, 199, 122" in r1["shadow"], (r0, r1)
    P.p.mouse.move(2, 2)
    P.p.wait_for_function(quiet, timeout=3000)
    r2 = P.js(HOVER_CARD)
    assert abs(r2["cy"] - r0["cy"]) <= .5 and abs(r2["w"] - r0["w"]) <= .5 and r2["sheen"] == 0 and r2["shadow"] == r0["shadow"], (r0, r2)
    P.close()
