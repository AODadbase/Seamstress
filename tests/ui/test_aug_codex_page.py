"""海克斯图鉴页（seamstress/ui/codex.js）+ 成就页「常客 / 图鉴进度」等级牌的浏览器测试。

真实 seamstress/ui/index.html；/api/** 用桩（sw_env.Page 的写法，同 test_shell_b1）：aug_codex = codex_env.Codex（照后端
ach_expand3.codex 的输出形状），成就页 = codex_env.ach_stub()，本机图标 /aug/{id}.png = PIL 现画的假图标（可指定 404）。
覆盖：分批懒加载（每批 60，滚到底取下一批）与虚拟化（DOM 卡片数有上限）、只显示已收集数、赛季 / 稀有度筛选、图标 404 占位、
锁定样式、等级牌映射（图鉴 level 0–3、常客三族 tier、kiwi_codex 两档）、三个主题、motion off / lite / full（先退后进、文字不重叠）、
5 种语言 960 宽不溢出、≥ 1100 / < 1100 排版、空 / 加载中 / 出错状态、入口与返回。
"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codex_env as C  # noqa: E402
import sw_env as E  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")

THEMES = ["", "ink", "blue-white"]
LANGS = ["zh", "en", "es", "ja", "ko"]
ROW = 144


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def big(n=500, lang="zh", **kw):
    return C.Codex([("16.24", "16.24", C.make_items(n, lang=lang, no_icon_every=9)), ("16.20", "16.20", C.make_items(40, seed=3, lang=lang))], **kw)


def opened(env, codex=None, **kw):
    P = C.page(env, codex or big(lang=kw.get("lang", "zh")), **kw)
    C.open_codex(P)
    return P


def cards(P):
    """可见（已渲染、非骨架）的卡：[{i, id, level, cls, badge, lv_rects, img, use}]。"""
    return P.js("""() => [...document.querySelectorAll('.cx-card[data-i]')].map(c => { const i = +c.dataset.i, o = CODEX.state.items[i], b = c.querySelector('.bdg');
      const lv = b.querySelector('.bdg-lv'), im = b.querySelector('image'), u = b.querySelector('.bdg-glyph use');
      return {i, id: o.id, level: o.level, n: o.n, rarity: o.rarity, cls: c.className, badge: b.className, lv_rects: lv ? lv.querySelectorAll('rect').length : 0,
              img: im ? im.getAttribute('href') : null, lockimg: !!b.querySelector('.bdg-img.lock'), use: u ? u.getAttribute('href') : null}; })""")


def scroll_to_end(P, rounds=40):
    for _ in range(rounds):
        P.js("() => { const s = document.querySelector('.cx-scroll'); s.scrollTop = s.scrollHeight; }")
        P.p.wait_for_timeout(60)
        if P.js("() => CODEX.state.done && !CODEX.state.pend"):
            break
    P.js("() => { const s = document.querySelector('.cx-scroll'); s.scrollTop = s.scrollHeight; }")
    P.p.wait_for_timeout(100)


def calls(cx):
    return [c for c in cx.calls]


def text(P, sel=".cxp"):
    return P.js("(s) => document.querySelector(s).innerText", sel)


def dom_cap(P):
    """虚拟化上限：（可视区最多跨 ceil(vh / 行距) + 1 行）+ 上下各 2 行缓冲 + 1 行（焦点卡所在行）× 列数。"""
    return P.js("() => { const s = document.querySelector('.cx-scroll'); return (Math.ceil(s.clientHeight / %d) + 6) * CODEX.state.cols; }" % ROW)


# ---------------- 分批懒加载 + 虚拟化 ----------------
def test_batches_of_60_and_scroll_to_end_loads_next(env):
    cx = big()
    P = opened(env, cx, w=1280, h=800)
    assert [(c["offset"], c["limit"]) for c in cx.calls] == [(0, 60)], cx.calls     # 首屏不满半屏就不多取
    assert P.js("() => CODEX.state.items.length") == 60
    P.js("() => { const s = document.querySelector('.cx-scroll'); s.scrollTop = s.scrollHeight; }")
    P.p.wait_for_function("() => CODEX.state.items.length === 120 && !CODEX.state.pend")
    assert [c["offset"] for c in cx.calls] == [0, 60]
    scroll_to_end(P)
    offs = [c["offset"] for c in cx.calls]
    assert offs == list(range(0, 500, 60)), offs                      # 每批 60，不重复、不跳
    assert all(c["limit"] == 60 for c in cx.calls)
    assert P.js("() => [CODEX.state.items.length, CODEX.state.done]") == [500, True]
    # 末尾：最后一条确实画出来了，DOM 卡片数始终在上限以内
    assert 499 in [c["i"] for c in cards(P)]
    assert P.js("() => CODEX.domCards()") <= dom_cap(P)
    assert P.js("() => document.querySelectorAll('.cx-row').length") <= dom_cap(P) // P.js("() => CODEX.state.cols") + 1
    P.close()


@pytest.mark.parametrize("w,h", [(960, 680), (1920, 1080)])
def test_dom_nodes_capped_while_scrolling(env, w, h):
    cx = big()
    P = opened(env, cx, w=w, h=h)
    scroll_to_end(P)
    cap, most = dom_cap(P), 0
    total_h = P.js("() => document.querySelector('.cx-scroll').scrollHeight")
    for y in range(0, total_h, 400):
        P.js("(y) => { document.querySelector('.cx-scroll').scrollTop = y; }", y)
        P.p.wait_for_timeout(16)
        most = max(most, P.js("() => CODEX.domCards()"))
    assert most <= cap, (most, cap)
    assert most < 500 / 3                                              # 500 条里任何时候只有一小部分在 DOM
    P.close()


def test_skeleton_only_after_doherty(env):
    """第一批迟迟不回：< 400ms 不出骨架，> 400ms 出静态布纹骨架（不扫光）。"""
    P = C.page(env, lambda a: None, w=1280, h=800, motion="full")       # None = 挂起不回
    P.js("() => { CODEX.open(); }")
    P.p.wait_for_function("() => CODEX.isOpen()")
    assert not P.js("() => document.querySelector('.cx-body').classList.contains('cx-busy')")
    P.p.wait_for_function("() => document.querySelector('.cx-body').classList.contains('cx-busy')", timeout=3000)
    vis = P.js("() => [...document.querySelectorAll('.cx-card.sk')].filter(c => getComputedStyle(c).visibility === 'visible').length")
    assert vis >= 2 * P.js("() => CODEX.state.cols")
    assert P.js("() => document.querySelector('.cx-card.sk').getAnimations().length") == 0
    P.close()


# ---------------- 只显示已收集数 ----------------
@pytest.mark.parametrize("lang", LANGS)
def test_only_collected_count_no_total(env, lang):
    cx = big(lang="zh" if lang == "zh" else "en")
    P = opened(env, cx, w=1280, h=800, lang=lang)
    d = cx(dict(offset=0, limit=1))["data"]
    got = P.js("() => document.querySelector('.cx-got').innerText")
    assert re.sub(r"\s", "", got) == re.sub(r"\s", "", P.js("(n) => t('cx_got', {n})", str(d["collected"])))
    scroll_to_end(P)
    txt = text(P)
    assert not re.search(r"\d\s*/\s*\d", txt), "不出现 N / 总数"
    assert str(d["total"]) not in re.findall(r"\d+", txt.replace(",", "")), "列表条数（500）不出现在页面上"
    # 稀有度按钮上的数字 = 该稀有度的已收集数（counts[r][0]），不是条数
    for r in ("silver", "gold", "prism"):
        em = P.js("(r) => document.querySelector('.cx-rar .t-' + r + ' em').innerText", r)
        assert em == str(d["counts"][r][0])
    P.close()


# ---------------- 筛选 ----------------
def test_rarity_and_season_filters(env):
    cx = big()
    P = opened(env, cx, w=1440, h=900)
    head = P.js("() => document.querySelector('.cx-got').innerText")
    P.p.click(".cx-rar .t-gold")
    P.p.wait_for_function("() => CODEX.state.rarity === 'gold' && !CODEX.state.pend && CODEX.state.items.length")
    assert cx.calls[-1]["rarity"] == "gold" and cx.calls[-1]["offset"] == 0
    cs = cards(P)
    assert cs and all(c["rarity"] == "gold" and "t-gold" in c["badge"] for c in cs)
    assert P.js("() => [...document.querySelectorAll('.cx-rar button')].map(b => b.getAttribute('aria-checked'))") == ["false", "false", "true", "false"]
    assert P.js("() => document.querySelector('.cx-got').innerText") == head      # 页头是整季的已收集数
    assert P.js("() => document.querySelector('.cx-scroll').scrollTop") == 0
    # 键盘：单选组方向键
    P.p.focus(".cx-rar .t-gold")
    P.p.keyboard.press("ArrowRight")
    P.p.wait_for_function("() => CODEX.state.rarity === 'prism' && !CODEX.state.pend")
    P.p.keyboard.press("ArrowLeft"); P.p.keyboard.press("ArrowLeft"); P.p.keyboard.press("ArrowLeft")
    P.p.wait_for_function("() => CODEX.state.rarity === '' && !CODEX.state.pend")
    # 赛季：两季 → 下拉（最新在前）；换季后请求带 season，列表换成那一季
    assert P.js("() => [...document.querySelectorAll('.cx-season option')].map(o => o.value)") == ["16.24", "16.20"]
    P.p.select_option(".cx-season select", "16.20")
    P.p.wait_for_function("() => CODEX.state.season === '16.20' && !CODEX.state.pend && CODEX.state.items.length")
    assert cx.calls[-1]["season"] == "16.20"
    assert P.js("() => CODEX.state.items.length") == 40 and P.js("() => CODEX.state.done")
    P.close()


def test_single_season_is_text_not_select(env):
    cx = C.Codex([("16.24", "16.24", C.make_items(30))])
    P = opened(env, cx)
    r = P.js("() => [getComputedStyle(document.querySelector('.cx-season select')).display, document.querySelector('.cx-season output').innerText]")
    assert r[0] == "none" and "16.24" in r[1], r
    P.close()


# ---------------- 图标、占位、锁定 ----------------
def test_icon_404_falls_back_to_placeholder_glyph(env):
    hits = []
    cx = big()
    P = opened(env, cx, w=1440, h=900, missing=lambda aid: aid % 5 == 0, hits=hits)
    P.p.wait_for_function("() => [...document.querySelectorAll('.cx-card[data-i]')].every(c => { const o = CODEX.state.items[+c.dataset.i]; "
                          "return !(o.id % 5 === 0 && o.icon) || !c.querySelector('image'); })", timeout=5000)
    cs = cards(P)
    by = {x["id"]: x for x in C.make_items(500, no_icon_every=9)}
    seen = {"ok": 0, "404": 0, "none": 0}
    for c in cs:
        o = by[c["id"]]
        if not o["icon"]:                                               # 表里没图标：不请求，直接占位
            assert c["img"] is None and c["id"] not in hits
            seen["none"] += 1
        elif c["id"] % 5 == 0:                                          # 本机 404：占位字形
            assert c["img"] is None, c
            seen["404"] += 1
        else:
            assert c["img"] == f"/aug/{c['id']}.png", c
            seen["ok"] += 1
        if c["img"] is None and c["level"]:
            assert c["use"].startswith("#bdg-g-seam-spark-crystal"), c   # 已有的 seam-spark-crystal 占位字形
    assert all(seen.values()), seen
    assert len(hits) == len(set(hits)), "每个图标只试一次"
    P.close()


def test_locked_style(env):
    cx = big()
    P = opened(env, cx, w=1440, h=900)
    P.p.click(".cx-rar .t-silver")
    P.p.wait_for_function("() => CODEX.state.rarity === 'silver' && !CODEX.state.pend")
    scroll_to_end(P)
    cs = [c for c in cards(P) if c["level"] == 0]
    assert cs
    for c in cs:
        assert "lock" in c["cls"].split() and "st-locked" in c["badge"] and c["lv_rects"] == 0
        if c["img"]:
            assert c["lockimg"]
    r = P.js("""() => { const g = document.querySelector('.cx-card.lock .bdg-img.lock'), im = g.querySelector('image');
        const f = document.getElementById('bdg-f-chalk');
        return [g.getAttribute('opacity'), im.getAttribute('filter'), !!f && !!f.querySelector('feColorMatrix[type=saturate][values="0"]'),
                getComputedStyle(f.querySelector('feFlood')).floodColor, getComputedStyle(document.documentElement).getPropertyValue('--chalk').trim(),
                !!document.querySelector('.cx-card.lock .bdg-metal')]; }""")
    assert r[0] == ".45" and r[1] == "url(#bdg-f-chalk)" and r[2], r
    assert not r[5], "锁定 = 粉笔裁片，没有金属"
    P.js("() => { document.querySelector('.cx-scroll').scrollTop = 0; }")
    P.p.wait_for_timeout(50)
    un = P.js("() => [...document.querySelectorAll('.cx-card:not(.lock)[data-i] image')].map(i => i.getAttribute('filter'))")
    assert un and all(f is None for f in un), un                       # 已收集的图标不去色
    P.close()


# ---------------- 等级牌映射 ----------------
def test_codex_level_plates_map_levels(env):
    cx = big()
    P = opened(env, cx, w=1920, h=1080)
    scroll_to_end(P)
    seen = set()
    for c in cards(P):
        assert c["level"] == C.level_of(c["n"])                         # 对照 levels [5, 25, 100]
        assert c["lv_rects"] == (4 + c["level"] if c["level"] else 0), c   # 包边 + 布面 + 上下衬线 + 竖笔 × 等级
        seen.add(c["level"])
    P.js("() => { document.querySelector('.cx-scroll').scrollTop = 0; }")
    P.p.wait_for_timeout(50)
    for c in cards(P):
        assert c["lv_rects"] == (4 + c["level"] if c["level"] else 0), c
        seen.add(c["level"])
    assert seen == {0, 1, 2, 3}
    lab = P.js("() => document.querySelector('.cx-card[data-i=\"0\"]').getAttribute('aria-label')")
    assert "等级 III" in lab and "选了" in lab
    P.close()


def test_achievement_page_regular_and_codex_tiers_get_plates(env):
    """成就页：「常客」三族按 tier 画 I / II / III，kiwi_codex（tiers 2）画 I / II；锁定的是粉笔小牌；别的族不画。详情和阶梯同样。"""
    P = C.page(env, big(), w=1440, h=900)
    P.js("() => SW.open()")
    P.p.wait_for_function("() => document.querySelectorAll('.sw-card[data-i] .bdg-svg').length >= 5")
    r = P.js("""() => [...document.querySelectorAll('.sw-card[data-i]')].map(c => { const o = SW.state.items[+c.dataset.i], lv = c.querySelector('.bdg-lv');
        return [o.id, lv ? lv.querySelectorAll('rect').length - 4 : 0, lv ? lv.querySelector('rect:nth-child(2)').getAttribute('fill') : null]; })""")
    got = {x[0]: (x[1], x[2]) for x in r}
    assert got["kiwi_tier_s1_silver_1"] == (1, "var(--lace)")
    assert got["kiwi_tier_s1_gold_2"] == (2, "var(--lace)")
    assert got["kiwi_tier_s1_prism_3"] == (3, "var(--surface-3)")       # 未解锁 = 粉笔小牌
    assert got["kiwi_codex_s1_2"] == (2, "var(--surface-3)")
    assert got["games_10"] == (0, None)
    P.p.click(".sw-card[data-i='1']")
    P.p.wait_for_function("() => document.querySelector('.sw-lad')")
    d = P.js("""() => [document.querySelectorAll('.sw-dtop .bdg-lv rect').length - 4,
                      [...document.querySelectorAll('.sw-lad .bdg')].map(b => { const l = b.querySelector('.bdg-lv'); return l ? l.querySelectorAll('rect').length - 4 : 0; })]""")
    assert d == [2, [1, 2, 3]], d
    # 详情里去图鉴的按钮
    P.p.click(".sw-dbd .sw-btn.ghost")
    P.p.wait_for_function("() => CODEX.isOpen() && CODEX.state.data")
    P.close()


# ---------------- 入口、返回、焦点 ----------------
def test_entry_from_tabs_row_and_back(env):
    P = C.page(env, big(), w=1280, h=800)
    P.js("() => SW.open()")
    P.p.wait_for_function("() => document.querySelector('.sw-cxl') && document.querySelector('.sw-cxl').getClientRects().length")
    link, tabs = P.js("""() => { const a = document.querySelector('.sw-cxl').getBoundingClientRect(), t = document.querySelector('.sw-tabs').getBoundingClientRect();
        return [{l: a.left, r: a.right, t: a.top, b: a.bottom}, {t: t.top, b: t.bottom, r: t.right}]; }""")
    assert link["t"] >= tabs["t"] - .5 and link["b"] <= tabs["b"] + .5 and link["r"] <= 1280 - 24 + .5, (link, tabs)   # 页签行右端
    assert P.js("() => document.querySelector('.sw-cxl').closest('[role=tablist]')") is None     # 不是页签
    P.p.click(".sw-cxl")
    P.p.wait_for_function("() => CODEX.isOpen() && CODEX.state.data && !CODEX.state.pend")
    assert P.js("() => document.activeElement.classList.contains('cx-back')")
    # Tab 只在图鉴里循环
    for _ in range(12):
        P.p.keyboard.press("Tab")
        assert P.js("() => !!document.activeElement.closest('.cxp')")
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !CODEX.isOpen() && SW.isOpen() && !document.querySelector('.cxp.on')")
    assert P.js("() => document.activeElement.classList.contains('sw-cxl')")
    assert P.js("() => document.querySelector('#sw').classList.contains('cx-on')") is False
    # 再进去，点返回
    P.p.click(".sw-cxl")
    P.p.wait_for_function("() => CODEX.isOpen() && CODEX.state.data")
    P.p.click(".cx-back")
    P.p.wait_for_function("() => !CODEX.isOpen() && !document.querySelector('.cxp.on')")
    # 整页关闭（切屏 / ✕）连图鉴一起关
    P.p.click(".sw-cxl")
    P.p.wait_for_function("() => CODEX.isOpen()")
    P.js("() => SW.close()")
    assert P.js("() => [CODEX.isOpen(), SW.isOpen()]") == [False, False]
    P.close()


def test_grid_keyboard(env):
    P = opened(env, w=1280, h=800)
    P.js("() => document.querySelector('.cx-card[data-i=\"0\"]').focus()")
    cols = P.js("() => CODEX.state.cols")
    P.p.keyboard.press("ArrowRight"); P.p.keyboard.press("ArrowDown")
    assert P.js("() => +document.activeElement.dataset.i") == 1 + cols
    n0 = P.js("() => CODEX.state.items.length")
    P.p.keyboard.press("End")                                           # 到已读到的最后一张（随后滚到底会取下一批）
    assert P.js("() => +document.activeElement.dataset.i") == n0 - 1
    P.close()


# ---------------- 空 / 出错 ----------------
def test_empty_states(env):
    P = opened(env, C.Codex([]), w=1280, h=800)
    msg = text(P, ".cx-msg")
    assert P.js("() => t('cx_empty')") in msg and P.js("() => document.querySelector('.cx-msg svg') !== null")
    assert P.js("() => getComputedStyle(document.querySelector('.cx-rar')).display") == "none"
    P.p.click(".cx-msg .cx-btn")                                        # 下一步：回成就页
    P.p.wait_for_function("() => !CODEX.isOpen()")
    P.close()
    cx = C.Codex([("16.24", "16.24", [x for x in C.make_items(60) if x["rarity"] != "prism"])])
    P = opened(env, cx, w=1280, h=800)
    P.p.click(".cx-rar .t-prism")
    P.p.wait_for_function("() => CODEX.state.rarity === 'prism' && !CODEX.state.pend && document.querySelector('.cx-msg.on')")
    assert "棱彩" in text(P, ".cx-msg")
    P.p.click(".cx-msg .cx-btn")
    P.p.wait_for_function("() => CODEX.state.rarity === '' && CODEX.state.items.length && !document.querySelector('.cx-msg.on')")
    P.close()


def test_error_and_retry(env):
    cx = big()
    cx.fail = {0: 1}
    P = C.page(env, cx, w=1280, h=800)
    P.js("() => CODEX.open()")
    P.p.wait_for_function("() => document.querySelector('.cx-msg.on .cx-btn')")
    assert P.js("() => t('cx_err')") in text(P, ".cx-msg")
    P.p.click(".cx-msg .cx-btn")
    P.p.wait_for_function("() => CODEX.state.items.length === 60 && !document.querySelector('.cx-msg.on')")
    # 后面一批失败：列表末尾一行说明 + 重试，不清掉已经读到的
    cx.fail = {60: 1}
    scroll_to_end(P, rounds=5)
    P.p.wait_for_function("() => !document.querySelector('.cx-foot').hidden && document.querySelector('.cx-foot .cx-btn')")
    assert P.js("() => CODEX.state.items.length") == 60
    P.p.click(".cx-foot .cx-btn")
    P.p.wait_for_function("() => CODEX.state.items.length >= 120")
    P.close()


# ---------------- 三个主题 ----------------
CONTRAST = """(sel) => { const lum = c => { const m = c.match(/[\\d.]+/g).map(Number); const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; };
    return .2126 * f(m[0]) + .7152 * f(m[1]) + .0722 * f(m[2]); };
  const bgOf = e => { for (; e; e = e.parentElement) { const b = getComputedStyle(e).backgroundColor; const m = b.match(/[\\d.]+/g); if (m && (m.length < 4 || +m[3] > .9)) return b; } return 'rgb(0,0,0)'; };
  const e = document.querySelector(sel), a = lum(getComputedStyle(e).color), b = lum(bgOf(e));
  return (Math.max(a, b) + .05) / (Math.min(a, b) + .05); }"""


@pytest.mark.parametrize("theme", THEMES)
def test_three_themes(env, theme):
    P = opened(env, big(), w=1440, h=900, theme=theme)
    assert P.js("() => document.documentElement.dataset.theme || ''") == theme
    for sel, need in ((".cx-tt h2", 4.5), (".cx-tt small", 4.5), (".cx-got b", 4.5), (".cx-card b", 4.5), (".cx-m", 4.5), (".cx-back", 4.5)):
        assert P.js(CONTRAST, sel) >= need, (theme, sel, P.js(CONTRAST, sel))
    # 页面底 = 本主题的 --bg；卡片面 = --surface-1（颜色只来自 token）
    r = P.js("""() => { const v = n => { const d = document.createElement('i'); d.style.color = `var(${n})`; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; };
        return [getComputedStyle(document.querySelector('.cxp')).backgroundColor === v('--bg'),
                getComputedStyle(document.querySelector('.cx-card')).backgroundColor === v('--surface-1')]; }""")
    assert r == [True, True], r
    P.close()


# ---------------- 动效 ----------------
VIS = """() => { const o = e => { if (!e) return 0; let k = 1; for (; e && e !== document.documentElement; e = e.parentElement) { const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') return 0; k *= +cs.opacity; } return k; };
  return [o(document.querySelector('.sw-tt h2')), o(document.querySelector('#cx-h')), o(document.querySelector('.cx-card[data-i="0"] b'))]; }"""


@pytest.mark.parametrize("motion", ["full", "lite"])
def test_open_close_exit_before_enter_no_double_text(env, motion):
    """先退后进：退出比进入短，进入晚于退出的一半；逐 16ms 帧检查，整页标题和图鉴标题从不同时 > .5 可见。"""
    P = C.page(env, big(), w=1280, h=800, motion=motion)
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.getAnimations().filter(a => a.playState === 'running').length === 0", timeout=5000)
    # SW 已打开时 CODEX.open 同步起动画：同一次 evaluate 里取时序再全部暂停，避免高负载下动画先跑完；CSS 过渡（焦点等）不算页面切换
    tm = P.js("""() => { window.__moManual = true; CODEX.open();
        const as = document.getAnimations().filter(a => !(a instanceof CSSTransition) && a.effect.target.closest('#sw'));
        document.getAnimations().forEach(a => a.pause());
        return as.map(a => { const t = a.effect.getComputedTiming(), k = a.effect.getKeyframes();
        return {el: a.effect.target.className, d: t.duration, delay: t.delay, props: [...new Set(k.flatMap(f => Object.keys(f).filter(x => !['offset', 'easing', 'composite', 'computedOffset'].includes(x))))]}; }); }""")
    exits = [a for a in tm if not str(a["el"]).startswith("cxp")]
    enter = [a for a in tm if str(a["el"]).startswith("cxp")]
    assert exits and len(enter) == 1, tm
    D = P.js("() => MO.D")
    assert all(a["d"] == D["exitPage"] and a["delay"] == 0 for a in exits)
    en = enter[0]
    assert en["d"] == (D["enterPage"] if motion == "full" else D["lite"]) and en["delay"] == D["enterPageDelay"]
    assert max(a["d"] for a in exits) < en["d"] and en["delay"] >= D["exitPage"] / 2
    if motion == "lite":
        assert all(a["props"] == ["opacity"] for a in tm), tm               # lite 只动透明度
        assert en["d"] <= D["lite"]
    else:
        assert all(set(a["props"]) <= {"opacity", "transform"} for a in tm), tm
    frames = []
    for _ in range(40):
        frames.append(P.js(VIS))
        P.adv(16, 16)
    assert not [f for f in frames if f[0] > .5 and f[1] > .5], frames
    assert frames[-1][0] == 0 and frames[-1][1] > .99
    P.js("() => CODEX.close()")
    for _ in range(40):
        frames.append(P.js(VIS))
        P.adv(16, 16)
    assert not [f for f in frames if f[0] > .5 and f[1] > .5], frames
    assert frames[-1][0] > .99 and frames[-1][1] == 0
    P.js("() => { window.__moManual = false; }")
    P.close()


def test_filter_swap_exit_then_enter(env):
    P = opened(env, big(), w=1280, h=800, motion="full")
    P.js("() => { window.__moManual = true; document.querySelector('.cx-rar .t-gold').click(); }")
    ops = []
    for _ in range(40):
        P.p.wait_for_timeout(4)
        ops.append(P.js("() => [+getComputedStyle(document.querySelector('.cx-body')).opacity, CODEX.state.rarity, (CODEX.state.items[0] || {}).rarity]"))
        P.adv(16, 16)
    # 先降到接近 0（旧列表退场），再回到 1（新列表进场）；进场时列表已经是黄金
    low = next(i for i, o in enumerate(ops) if o[0] < .05)
    assert ops[-1][0] > .99 and ops[-1][2] == "gold"
    assert all(o[0] <= ops[low][0] + 1e-6 or o[2] == "gold" for o in ops[low:]), ops
    P.js("() => { window.__moManual = false; }")
    P.close()


def test_motion_off_is_instant(env):
    P = C.page(env, big(), w=1280, h=800, motion="off")
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen()")
    P.js("() => { CODEX.open(); }")
    P.p.wait_for_function("() => CODEX.isOpen() && CODEX.state.data && !CODEX.state.pend")
    SWA = "() => document.getAnimations().filter(a => a.effect.target.closest('#sw')).length"
    r = P.js("() => [document.getAnimations().filter(a => a.effect.target.closest('#sw')).length, document.querySelector('#sw').classList.contains('cx-on')]")
    assert r == [0, True], r
    P.p.click(".cx-rar .t-gold")
    P.p.wait_for_function("() => CODEX.state.rarity === 'gold' && !CODEX.state.pend")
    assert P.js(SWA) == 0
    P.js("() => CODEX.close()")
    assert P.js("() => document.querySelector('.cxp').classList.contains('on')") is False and P.js(SWA) == 0
    P.close()


def test_idle_after_open_no_running_animations(env):
    P = opened(env, big(), w=1280, h=800, motion="full")
    P.p.wait_for_timeout(1200)
    assert P.js("() => [document.getAnimations().filter(a => a.playState === 'running').length, MO.activeCount ? MO.activeCount() : 0]") == [0, 0]
    assert P.js("() => document.getAnimations().filter(a => a.effect && a.effect.getComputedTiming().iterations === Infinity && a.playState === 'running').length") == 0
    P.close()


def test_first_cards_stagger_max_10(env):
    P = C.page(env, big(), w=1440, h=900, motion="full")
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.getAnimations().filter(a => a.playState === 'running').length === 0", timeout=5000)
    # 记录 animate() 调用本身，不依赖动画在检查时还没跑完
    P.js("""() => { window.__cardAn = []; const o = Element.prototype.animate;
        Element.prototype.animate = function (k, t) { if (this.classList.contains('cx-card')) __cardAn.push(t.delay || 0); return o.call(this, k, t); };
        CODEX.open(); }""")
    P.p.wait_for_function("() => CODEX.state.data && document.querySelectorAll('.cx-card[data-i]').length && __cardAn.length")
    P.p.wait_for_timeout(50)
    ds = sorted(P.js("() => __cardAn"))
    st = P.js("() => MO.D.staggerCard")
    assert len(ds) == 10, ds
    assert all(abs((ds[k] - ds[0]) - k * st) < .5 for k in range(10)), ds
    P.close()


# ---------------- 宽度：960 五种语言、断点、各宽不溢出 ----------------
OVER = """() => { const W = innerWidth, bad = [];
  if (document.documentElement.scrollWidth > W) bad.push('page ' + document.documentElement.scrollWidth);
  document.querySelectorAll('.cx-head *, .cx-bar *, .cx-card[data-i] .cx-m, .cx-foot *').forEach(e => {
    if (!e.getClientRects().length) return; const r = e.getBoundingClientRect();
    if (r.right > W + .5 || r.left < -.5) bad.push((e.className || e.tagName) + ' x ' + Math.round(r.left) + '–' + Math.round(r.right));
    if (['B', 'SPAN', 'BUTTON', 'SMALL', 'OUTPUT', 'H2', 'LABEL'].includes(e.tagName) && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible')
      bad.push((e.className || e.tagName) + ' clipped ' + e.scrollWidth + '>' + e.clientWidth); });
  const h2 = document.querySelector('#cx-h'); if (h2.scrollWidth > h2.clientWidth + 1) bad.push('title ellipsized');
  const hd = document.querySelector('.cx-head').getBoundingClientRect(), bk = document.querySelector('.cx-back').getBoundingClientRect(),
        got = document.querySelector('.cx-got').getBoundingClientRect(), tt = document.querySelector('.cx-tt').getBoundingClientRect();
  if (bk.right > tt.left + .5 || tt.right > got.left + .5) bad.push('head overlap');
  const cards = [...document.querySelectorAll('.cx-card[data-i]')].map(c => c.getBoundingClientRect());
  if (cards.some(r => r.right > document.querySelector('.cx-scroll').getBoundingClientRect().right + .5)) bad.push('card past scroll');
  return bad; }"""


@pytest.mark.parametrize("lang", LANGS)
def test_960_five_languages_no_overflow(env, lang):
    P = opened(env, big(lang="zh" if lang == "zh" else "en", unknown=3), w=960, h=680, lang=lang)
    assert P.js(OVER) == []
    scroll_to_end(P)
    assert P.js(OVER) == []
    assert P.js("() => document.querySelector('.cx-foot').innerText") == P.js("() => t('cx_unknown', {n: '3'})")
    P.close()


@pytest.mark.parametrize("w", [960, 1099, 1100, 1280, 1440, 1920])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_widths_no_overflow(env, w, lang):
    P = opened(env, big(lang=lang), w=w, h=900 if w > 1000 else 680, lang=lang)
    assert P.js(OVER) == []
    cols = P.js("() => CODEX.state.cols")
    assert cols == (w - 48 - 15) // 168 or cols == (w - 48) // 168            # 常规滚动条（scrollbar-gutter: stable）占宽
    # < 1100（B1 断点 1099.98）：页头数字收一号；≥ 1100 原样
    fs = P.js("() => getComputedStyle(document.querySelector('.cx-got b')).fontSize")
    want = P.js("(v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim()", "--fs-3xl" if w < 1100 else "--fs-4xl")
    assert fs == want, (w, fs, want)
    P.close()


def test_i18n_all_five_languages(env):
    P = C.page(env, big(), w=1280, h=800)
    keys = P.js("() => Object.keys(I18N.zh).filter(k => k.startsWith('cx_'))")
    assert len(keys) >= 20
    for lang in ("en", "es", "ja", "ko"):
        miss = P.js("([l, ks]) => ks.filter(k => !I18N[l][k])", [lang, keys])
        assert not miss, (lang, miss)
    for k in keys:
        assert "缝" not in P.js("(k) => I18N.zh[k]", k)
    P.close()
