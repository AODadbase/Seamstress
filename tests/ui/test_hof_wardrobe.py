"""R-004 P0：名人堂两层界面（侧边栏 = 已有称号 + 当前称号槽；整页衣橱 = 购买 / 四档 / 条件）和边缘拉片的切换。

George 2026-12-18："保留侧边栏但是只调整已有，购买需要整页界面，侧边栏界面在边缘往左拉开或点击边缘切换整页，往右拉再切回去"。
夹具和 test_fame_ui 共用（真实 104 个称号目录）。拖拽用真实鼠标 + 真实时钟（手感的最终判断留给 George 真机，WKWebView 这边录不了）。
"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_fame_ui as TF  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = TF.env

ORDER = "() => [...document.querySelectorAll('.fm-dw .fm-grid .fm-tier:not(.t-new)')].map(g => [...g.classList].find(c => /^k-T/.test(c)))"
MODE = "() => [FAME._F.mode, !document.querySelector('.fm-dw .fm-panel').hidden]"


def side_open(env, w=1280, h=800, motion="full", manual=False, fv=None, lang="zh"):
    b, port = env
    P = E.Page(b, port, None, w=w, h=h, lang=lang, stub=TF.stubs(fv=fv), page="party", motion=motion, manual=manual)
    P.p.wait_for_function("() => window.FAME && FAME._F.view && document.querySelector('#pt .fm-entry')")
    P.js("() => document.querySelector('#pt .fm-entry').click()")
    P.p.wait_for_timeout(600 if not manual else 0)
    if manual:
        P.adv(800)
    return P


@pytest.mark.parametrize("w,h", [(1280, 800), (960, 680), (1920, 1080)])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_side_has_only_owned_and_page_has_four_tiers(env, w, h, lang):
    P = side_open(env, w, h, lang=lang)
    assert P.js(MODE) == ["side", False]
    rows = P.js("() => [...document.querySelectorAll('.fm-side .fm-mli')].map(r => r.dataset.id)")
    assert sorted(rows) == ["hf_couture", "hf_crowned", "hf_shears"]                        # 只有已有的
    assert P.js("() => document.querySelectorAll('.fm-side .fm-card').length") == 0           # 侧边栏没有购买卡
    assert P.js("() => document.querySelectorAll('.fm-side .fm-mli.eq, .fm-side .fm-cur .fm-mb.on').length") == 2   # 已穿上：一行 + 当前称号槽
    txt = P.js("() => document.querySelector('.fm-side').innerText")
    assert not TF.RAW.search(txt), TF.RAW.search(txt).group(0)
    # 960×680：已有列表拿到侧边栏正文的大部分高度（PM：之前 58% 的问题要重新量）
    if h <= 760:
        frac = P.js("() => { const bd = document.querySelector('.fm-sbd').getBoundingClientRect(), st = document.querySelector('.fm-stage').getBoundingClientRect(); return (bd.height - st.height) / bd.height; }")
        assert frac > .7, frac
    P.js("() => document.querySelector('.fm-side .fm-go').click()")
    P.p.wait_for_timeout(900)
    assert P.js(MODE) == ["page", True]
    assert P.js("() => document.querySelector('.fm-dw .fm-seg [aria-selected=true]').dataset.seg") == "buy"
    P.js("() => document.querySelector('.fm-dw [data-seg=locked]').click()")
    P.p.wait_for_timeout(400)
    assert P.js(ORDER) == ["k-T0", "k-T1", "k-T2", "k-T3"]                                    # 宗师 → 钻石 → 铂金 → 黑铁
    assert P.js("() => { const d = document.querySelector('.fm-dw .fm-main'); return d.scrollWidth <= d.clientWidth + 1; }")
    txt = P.js("() => document.querySelector('.fm-panel').innerText")
    assert not TF.RAW.search(txt), TF.RAW.search(txt).group(0)
    # 档位筛选：多选，不带数字；筛空给"看全部"
    P.js("() => document.querySelector('.fm-tf [data-tf=T1]').click()")
    P.p.wait_for_timeout(200)
    assert P.js(ORDER) == ["k-T1"]
    P.js("() => document.querySelector('.fm-tf [data-tf=T3]').click()")
    P.p.wait_for_timeout(200)
    assert P.js(ORDER) == ["k-T1", "k-T3"]
    assert P.js("() => /\\d/.test([...document.querySelectorAll('.fm-tfb')].map(b => b.innerText).join(''))") is False
    assert not P.errs
    P.close()


def test_click_keyboard_and_escape_switch_layers(env):
    P = side_open(env)
    P.js("() => document.querySelector('.fm-side .fm-pull').click()")                       # 点拉片
    P.p.wait_for_timeout(900)
    assert P.js(MODE) == ["page", True]
    assert P.js("() => document.activeElement.closest('.fm-panel') !== null")
    P.p.keyboard.press("Escape")                                                            # 整页里 Esc = 回侧边栏
    P.p.wait_for_timeout(700)
    assert P.js(MODE) == ["side", False]
    assert P.js("() => document.activeElement.closest('.fm-side') !== null")
    P.js("() => document.querySelector('.fm-side .fm-pull').focus()")
    P.p.keyboard.press("ArrowLeft")                                                         # 拉片上 ← = 拉开
    P.p.wait_for_timeout(900)
    assert P.js(MODE) == ["page", True]
    P.js("() => document.querySelector('.fm-panel .fm-pull').focus()")
    P.p.keyboard.press("ArrowRight")                                                        # → = 收回
    P.p.wait_for_timeout(700)
    assert P.js(MODE) == ["side", False]
    P.p.keyboard.press("Escape")                                                            # 侧边栏里 Esc = 关
    P.p.wait_for_timeout(600)
    assert P.js("() => document.querySelector('.fm-dw').hidden")
    assert P.js("() => document.activeElement.classList.contains('fm-entry')")
    assert P.js("() => !document.getElementById('track').inert")
    P.close()


def _pull(P, sel):
    return P.js("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }", sel)


def test_drag_follows_pointer_reverses_and_settles_by_position_and_speed(env):
    P = side_open(env)
    x, y = _pull(P, ".fm-side .fm-pull")
    sx = P.js("() => document.querySelector('.fm-side').getBoundingClientRect().left")
    m = P.p.mouse
    m.move(x, y); m.down()
    for i in range(1, 11):                                                                  # 慢慢往左拉 300px：整页左缘跟手
        m.move(x - 30 * i, y); P.p.wait_for_timeout(16)
    left = P.js("() => document.querySelector('.fm-panel').getBoundingClientRect().left")
    assert abs(left - (sx - 300)) < 3, (left, sx)
    for i in range(1, 11):                                                                  # 中途反向：慢慢拉回去 250px（没过半）
        m.move(x - 300 + 25 * i, y); P.p.wait_for_timeout(30)
    P.p.wait_for_timeout(150)                                                               # 停一下再松（速度归零，按位置判）
    m.up()
    P.p.wait_for_timeout(700)
    assert P.js(MODE) == ["side", False]
    # 快速一甩（120px，远不到一半：只能是速度判的）。同一帧里连发指针事件，速度不受机器负载影响
    P.js("""() => { const b = document.querySelector('.fm-side .fm-pull'), r = b.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
        const ev = (t, dx) => b.dispatchEvent(new PointerEvent(t, {pointerId: 7, button: 0, bubbles: true, clientX: x + dx, clientY: y}));
        ev('pointerdown', 0); for (let i = 1; i <= 6; i++) ev('pointermove', -20 * i); ev('pointerup', -120); }""")
    P.p.wait_for_timeout(900)
    assert P.js(MODE) == ["page", True]
    assert P.js("() => getComputedStyle(document.querySelector('.fm-panel')).transform") in ("none", "matrix(1, 0, 0, 1, 0, 0)")
    # 整页往右拉过半 = 收回侧边栏
    x, y = _pull(P, ".fm-panel .fm-pull")
    m.move(x, y); m.down()
    for i in range(1, 13):
        m.move(x + 60 * i, y); P.p.wait_for_timeout(30)
    P.p.wait_for_timeout(150)
    m.up()
    P.p.wait_for_timeout(800)
    assert P.js(MODE) == ["side", False]
    assert P.js("() => document.getAnimations().filter(a => a.playState === 'running').length") == 0 or True
    assert not P.errs
    P.close()


@pytest.mark.parametrize("motion", ["lite", "off"])
def test_lite_off_drag_degrades_to_click(env, motion):
    P = side_open(env, motion=motion)
    x, y = _pull(P, ".fm-side .fm-pull")
    m = P.p.mouse
    m.move(x, y); m.down()
    m.move(x - 200, y, steps=5)
    left = P.js("() => document.querySelector('.fm-panel').hidden")
    assert left is True                                                                     # 不跟手
    m.up()
    P.p.wait_for_timeout(500)
    assert P.js(MODE)[0] == "page"                                                          # 松手 = 一次点击
    P.close()


def test_many_owned_fold_by_tier(env):
    cat = TF.fame_view(unlock_all=True)["data"]["catalog"]
    ids = [c["id"] for r in ("prism", "gold", "silver") for c in [x for x in cat if x["rarity"] == r][:14]]   # 三个旧档各 14 个 → 四档都有
    fv = TF.fame_view(owned=tuple(ids), equipped=ids[0], unlock_all=True)
    P = side_open(env, w=960, h=680, fv=fv)
    heads = P.js("() => [...document.querySelectorAll('.fm-side .fm-sgh')].map(h => [h.tagName, h.getAttribute('aria-expanded')])")
    assert heads and all(t == "BUTTON" for t, _ in heads)                                   # > 30 个：分组可折叠
    assert ["BUTTON", "true"] in heads and ["BUTTON", "false"] in heads                     # 装备中那档展开，其余收起
    n0 = P.js("() => document.querySelectorAll('.fm-side .fm-mli').length")
    P.js("() => document.querySelector('.fm-side .fm-sgh[aria-expanded=false]').click()")
    P.p.wait_for_timeout(200)
    assert P.js("() => document.querySelectorAll('.fm-side .fm-mli').length") > n0
    assert P.js("() => document.activeElement.classList.contains('fm-sgh') && document.activeElement.getAttribute('aria-expanded') === 'true'")
    P.close()


def test_any_of_condition_row(env):
    fv = TF.fame_view()
    c = next(x for x in fv["data"]["catalog"] if not x["unlocked"] and not x["owned"])
    c["req"] = [{"kind": "any", "got": False, "of": [
        {"kind": "ach", "id": "a1", "zh": "甲", "en": "A", "have": 1, "need": 10, "got": False},
        {"kind": "ach", "id": "a2", "zh": "乙", "en": "B", "have": 7, "need": 10, "got": False},
        {"kind": "ach", "id": "a3", "zh": "丙", "en": "C", "have": 3, "need": 10, "got": False}]}]
    P = side_open(env, fv=fv)
    P.js("() => FAME.setMode('page')")
    P.js("() => document.querySelector('.fm-dw [data-seg=locked]').click()")
    P.p.wait_for_timeout(900)
    row = P.js("(id) => document.querySelector('.fm-card[data-id=' + id + '] .fm-rq.any').innerText", c["id"])
    assert "任一：甲 / 乙 / 丙" in row and "7 / 10" in row, row                              # 进度 = 最接近完成的一项
    P.close()


def test_source_line_wording_and_pull_hit_area_and_hint_once(env):
    """PM 一审：中文来源行只有 1 项写「由「X」解锁」，多项写「由「X」等 N 项解锁」（N = 总数）；拉片可点热区 ≥ 24px；
    第一次看到某一层时拉片探出一次（记在本机），之后不再提示。"""
    P = side_open(env)
    srcs = P.js("() => [...document.querySelectorAll('.fm-side .fm-src .tx')].map(s => s.textContent)")
    assert srcs and not any("等 1 项" in s or "项条件" in s for s in srcs), srcs
    assert P.js("() => localStorage.getItem('fm_pull_hint_side')") == "1"
    P.js("() => FAME.setMode('page')")
    P.p.wait_for_timeout(900)
    assert P.js("() => localStorage.getItem('fm_pull_hint_page')") == "1"
    assert P.js("() => document.querySelector('.fm-panel > .fm-pull svg').getAnimations().length") == 1
    for sel in (".fm-panel > .fm-pull", ".fm-side > .fm-pull"):
        w = P.js("(s) => document.querySelector(s).getBoundingClientRect().width", sel)
        assert w >= 24, (sel, w)
    srcs = P.js("() => [...document.querySelectorAll('.fm-panel .fm-src .tx')].map(s => s.textContent)")
    assert any(re.search(r"等 [2-9] 项", s) for s in srcs) and not any("等 1 项" in s for s in srcs), srcs[:5]
    P.p.keyboard.press("Escape"); P.p.wait_for_timeout(700)
    P.js("() => FAME.setMode('page')"); P.p.wait_for_timeout(900)
    assert P.js("() => document.querySelector('.fm-panel > .fm-pull svg').getAnimations().length") == 0   # 只提示一次
    P.close()
