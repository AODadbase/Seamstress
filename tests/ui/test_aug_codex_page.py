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
from ui_wait import quiet  # noqa: E402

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
    # PR B2（WKWebView 兜底）：锁定的图标不再画原图 + SVG 滤镜，而是 --bg-deep / --chalk 两块纯色、用图标当遮罩（与滤镜无关）
    r = P.js("""() => { const g = document.querySelector('.cx-card.lock .bdg-img.lock');
        return [g.getAttribute('opacity'), g.querySelectorAll('image').length, [...g.querySelectorAll('rect')].map(x => x.getAttribute('fill') + '|' + /^url\(#bdg-mk-\d+[al]\)$/.test(x.getAttribute('mask'))),
                !!document.querySelector('.cx-card.lock .bdg-metal'), document.querySelectorAll('filter#bdg-f-chalk').length]; }""")
    assert r[0] == ".45" and r[1] == 0 and r[2] == ["var(--bg-deep)|true", "var(--chalk)|true"] and r[4] == 0, r
    assert not r[3], "锁定 = 粉笔裁片，没有金属"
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
    assert cols == (w - 48) // 168            # PR B2（QA Q9）：按面板宽排（含滚动条），左右对称；滚动条占宽从右外边距里扣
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


# ================= CHECK-1：审查 / QA 回归 =================
SWVIS = """() => [document.querySelector('#sw').classList.contains('cx-on'),
  [...document.querySelector('#sw').children].filter(c => !c.classList.contains('cxp') && c.classList.contains('sw-head')).map(c => getComputedStyle(c).visibility + '/' + getComputedStyle(c).opacity)[0],
  document.activeElement.className, document.querySelector('.cxp').classList.contains('on')]"""


def sw_ready(P):
    P.js("() => SW.open()")
    P.p.wait_for_function("() => SW.isOpen() && document.querySelector('.sw-cxl').getClientRects().length")
    P.p.wait_for_function("() => document.getAnimations().filter(a => a.playState === 'running' && a.effect.target.closest('#sw')).length === 0", timeout=5000)


@pytest.mark.parametrize("motion,at", [("full", 40), ("full", 100), ("full", 300), ("full", 380), ("lite", 60), ("lite", 100)])
def test_quick_back_keeps_page_and_focus(env, motion, at):
    """QA Q1：进图鉴后 at ms 内返回（进场还没走完）→ 整页可见、焦点回入口；过渡逐帧不出现两段标题同时清晰。"""
    P = C.page(env, big(), w=1280, h=800, motion=motion)
    sw_ready(P)
    P.js("() => { window.__moManual = true; }")
    P.p.focus(".sw-cxl")
    P.js("() => { CODEX.open({from: document.querySelector('.sw-cxl')}); }")
    P.p.wait_for_function("() => CODEX.isOpen()")
    frames = []
    for _ in range(at // 20):
        P.adv(20, 20); frames.append(P.js(VIS))
    P.js("() => CODEX.close()")
    for _ in range(40):
        P.adv(20, 20); frames.append(P.js(VIS))
    assert not [f for f in frames if f[0] > .5 and f[1] > .5], frames
    r = P.js(SWVIS)
    assert r[0] is False and r[1] == "visible/1" and r[3] is False, r
    assert "sw-cxl" in r[2], r
    P.js("() => { window.__moManual = false; }")
    P.close()


@pytest.mark.parametrize("motion", ["full", "lite", "off"])
def test_rapid_open_close_settles(env, motion):
    """QA Q1：连点进 / 出（30–120ms 间隔）→ 停下来后整页可见、没有残留的 cx-on 和动画。"""
    P = C.page(env, big(), w=1280, h=800, motion=motion)
    sw_ready(P)
    for gap in (30, 60, 120):
        for k in range(6):
            if k % 2 == 0:
                P.js("() => document.querySelector('.sw-cxl').click()")
            else:
                P.p.keyboard.press("Escape")
            P.p.wait_for_timeout(gap)
        P.p.wait_for_function("() => !document.querySelector('.cxp.on')", timeout=3000)
        r = P.js(SWVIS)
        assert r[0] is False and r[1] == "visible/1", (gap, r)
        assert P.js("() => document.activeElement.classList.contains('sw-cxl')"), gap
    # 反方向：出场中途再进 → 进场走完，cx-on 加上、图鉴完全可见
    P.js("() => document.querySelector('.sw-cxl').click()")
    P.p.wait_for_timeout(500)
    P.p.keyboard.press("Escape")
    P.p.wait_for_timeout(40)
    P.js("() => document.querySelector('.sw-cxl').click()")
    P.p.wait_for_function("() => document.querySelector('#sw').classList.contains('cx-on')", timeout=3000)
    assert P.js("() => [+getComputedStyle(document.querySelector('.cxp')).opacity, document.querySelector('.cxp').inert]") == [1, False]
    P.close()


def test_slow_filter_swap_shows_skeleton(env):
    """审查阻断 1 / QA Q2：切筛选请求 > 400ms → 列表区回到可见、骨架露出（full / off 都是）。"""
    for motion in ("full", "off"):
        cx = big()
        P = C.page(env, cx, w=1280, h=800, motion=motion)
        C.open_codex(P)
        P.stub["aug_codex"] = lambda a: None if a.get("rarity") == "gold" else cx(a)
        P.p.click(".cx-rar .t-gold")
        P.p.wait_for_timeout(700)
        r = P.js("""() => { const b = document.querySelector('.cx-body');
            return [+getComputedStyle(b).opacity, b.classList.contains('cx-busy'),
                    [...document.querySelectorAll('.cx-card.sk')].filter(c => getComputedStyle(c).visibility === 'visible' && c.getClientRects().length).length,
                    document.querySelectorAll('.cx-card[data-i]').length, CODEX.state.hold]; }""")
        assert r[0] == 1 and r[1] and r[2] >= P.js("() => CODEX.state.cols") and r[3] == 0 and r[4] is False, (motion, r)
        P.stub["aug_codex"] = cx                                       # 新请求正常回：骨架换成黄金列表
        P.p.click(".cx-rar .t-silver")
        P.p.wait_for_function("() => CODEX.state.rarity === 'silver' && !CODEX.state.pend && CODEX.state.items.length && !document.querySelector('.cx-busy')")
        P.close()


def test_leaving_layer_takes_no_clicks(env):
    """审查阻断 2：关闭过渡中，透明的图鉴层不接点击（inert + pointer-events:none），点到的是底下的整页。"""
    cx = big()
    P = C.page(env, cx, w=1280, h=800, motion="full")
    sw_ready(P)
    P.p.click(".sw-cxl")
    P.p.wait_for_function("() => CODEX.isOpen() && CODEX.state.data && document.querySelector('#sw').classList.contains('cx-on')", timeout=5000)
    box = P.p.locator(".cx-rar .t-gold").bounding_box()
    n0 = len(cx.calls)
    P.js("() => { window.__moManual = true; }")
    P.p.keyboard.press("Escape")
    P.adv(60, 20)
    r = P.js("([x, y]) => { const c = document.querySelector('.cxp'); return [c.inert, getComputedStyle(c).pointerEvents, !!document.elementFromPoint(x, y).closest('.cxp'), c.classList.contains('on')]; }",
             [box["x"] + 5, box["y"] + 5])
    assert r == [True, "none", False, True], r
    P.p.mouse.click(box["x"] + 5, box["y"] + 5)
    quiet(P.p, 100, "退场中的面板已 inert：点它不该发任何请求")
    assert cx.calls[n0:] == [] and P.js("() => [CODEX.state.rarity, CODEX.state.hold]") == ["", False]
    P.js("() => { window.__moManual = false; }")
    P.close()


def test_roving_tabindex_follows_scroll(env):
    """审查阻断 3：滚轮滚开（焦点不在网格）→ 仍有且只有一张 tabindex=0 的卡，在可视区内；从稀有度组按 Tab 进得来。"""
    P = opened(env, big(), w=1280, h=800)
    for y in (3000, 1200, 0):
        P.js("(y) => { document.querySelector('.cx-scroll').scrollTop = y; }", y)
        P.p.wait_for_timeout(150)
        r = P.js("""() => { const s = document.querySelector('.cx-scroll').getBoundingClientRect(), z = [...document.querySelectorAll('.cx-card[tabindex="0"]')];
            return [z.length, z.length ? (r => r.bottom > s.top && r.top < s.bottom)(z[0].getBoundingClientRect()) : false]; }""")
        assert r == [1, True], (y, r)
    P.js("() => { document.querySelector('.cx-scroll').scrollTop = 2000; }")
    P.p.wait_for_timeout(150)
    P.p.focus(".cx-rar button[aria-checked=true]")
    P.p.keyboard.press("Tab")
    assert P.js("() => document.activeElement.classList.contains('cx-card') && +document.activeElement.dataset.i > 0")
    P.close()


def test_request_timeout_shows_error_and_retry(env):
    """QA Q3：接口一直不回 → 超时后出错 + 重试；重试成功后列表出来；迟到的旧响应不覆盖。"""
    cx = big()
    P = C.page(env, lambda a: None, w=1280, h=800, motion="off")
    P.js("() => { CODEX.state.timeout = 600; }")
    P.js("() => { CODEX.open(); }")
    P.p.wait_for_function("() => document.querySelector('.cx-msg.on .cx-btn')", timeout=4000)
    assert P.js("() => t('cx_err')") in text(P, ".cx-msg")
    assert P.js("() => [CODEX.state.pend, document.querySelector('.cx-body').classList.contains('cx-busy')]") == [0, False]
    P.stub["aug_codex"] = cx
    P.p.click(".cx-msg .cx-btn")
    P.p.wait_for_function("() => CODEX.state.items.length === 60 && !document.querySelector('.cx-msg.on')")
    P.close()


def test_resize_keeps_anchor_and_focus(env):
    """QA Q4：改窗口宽度（列数变）→ 键盘焦点留在原来那张卡；没焦点时可视区顶部还是原来那批条目。"""
    P = opened(env, big(), w=1920, h=900)
    P.js("() => { document.querySelector('.cx-scroll').scrollTop = 8 + 3 * 144; }")
    P.p.wait_for_timeout(150)
    P.js("() => document.querySelector('.cx-card[data-i=\"40\"]').focus()")
    c0 = P.js("() => CODEX.state.cols")
    P.p.set_viewport_size({"width": 1500, "height": 900})
    P.p.wait_for_function("(c) => CODEX.state.cols !== c", arg=c0)
    P.p.wait_for_timeout(100)
    assert P.js("() => document.activeElement.dataset.i") == "40"
    assert P.js("""() => { const s = document.querySelector('.cx-scroll').getBoundingClientRect(), r = document.activeElement.getBoundingClientRect();
        return r.top >= s.top - 1 && r.bottom <= s.bottom + 1; }""")
    P.p.keyboard.press("ArrowRight")
    assert P.js("() => document.activeElement.dataset.i") == "41"
    # 无焦点：可视区第一行的第一条留在可视区顶部
    P.js("() => document.querySelector('.cx-rar button').focus()")
    P.js("() => { document.querySelector('.cx-scroll').scrollTop = 8 + 6 * 144; }")
    P.p.wait_for_timeout(150)
    a = P.js("() => 6 * CODEX.state.cols")
    TOP = """(a) => { const s = document.querySelector('.cx-scroll').getBoundingClientRect(), c = document.querySelector('.cx-card[data-i="' + a + '"]');
        return c ? Math.round(c.getBoundingClientRect().top - s.top) : null; }"""
    t0 = P.js(TOP, a)
    P.p.set_viewport_size({"width": 960, "height": 900})
    P.p.wait_for_timeout(200)
    top = P.js(TOP, a)
    assert t0 is not None and top is not None and abs(top - t0) <= 1, (t0, top)
    assert P.js("() => document.querySelector('.cx-scroll').scrollTop") > 8 + 6 * 144     # 列数变少：滚动位置跟着条目往下换算
    P.close()


@pytest.mark.parametrize("body", [None, [], "x", {"items": None, "seasons": None}])
def test_bad_payload_tolerated(env, body):
    """QA Q5：data 为 null / 数组 / 字符串 → 出错 + 重试；字段是 null → 空状态。不抛页面错误（P.close 检查）。"""
    P = C.page(env, lambda a: {"ok": True, "data": body}, w=1280, h=800, motion="off")
    P.js("() => { CODEX.open(); }")
    P.p.wait_for_function("() => document.querySelector('.cx-msg.on')", timeout=3000)
    want = "cx_empty" if isinstance(body, dict) else "cx_err"
    assert P.js("(k) => t(k)", want) in text(P, ".cx-msg")
    P.close()


def test_icon_miss_cache_expires(env):
    """审查建议 1：404 不永久——同一次打开里不重复请求；重新进图鉴、或客户端连接状态变了，再试一次，取到了就换成图标。"""
    hits, gone = [], {"on": True}
    P = C.page(env, big(), w=1280, h=800, missing=lambda aid: gone["on"], hits=hits)
    P.js("() => { lastLcu = false; }")
    C.open_codex(P)
    P.p.wait_for_function("() => !document.querySelector('.cx-card[data-i] image')", timeout=5000)
    n1 = len(hits)
    P.js("() => { const s = document.querySelector('.cx-scroll'); s.scrollTop = 400; s.scrollTop = 0; }")
    P.p.wait_for_timeout(200)
    assert len(hits) == n1 and len(set(hits)) == n1, "同一次打开不重复请求"
    gone["on"] = False                                                 # 客户端连上了：图标能取到
    P.js("() => { lastLcu = true; document.querySelector('.cx-scroll').dispatchEvent(new Event('scroll')); }")
    P.p.wait_for_function("() => document.querySelector('.cx-card[data-i] image')", timeout=5000)
    assert len(hits) > n1
    # 重新进图鉴：之前 404 的再试
    P.js("() => CODEX.close({instant: true})")
    gone["on"] = True
    P.js("() => { lastLcu = false; }")
    P.close()
    hits2, gone2 = [], {"on": True}
    P = C.page(env, big(), w=1280, h=800, missing=lambda aid: gone2["on"], hits=hits2)
    C.open_codex(P)
    P.p.wait_for_function("() => !document.querySelector('.cx-card[data-i] image')", timeout=5000)
    P.js("() => CODEX.close()")
    P.p.wait_for_function("() => !document.querySelector('.cxp.on')")
    gone2["on"] = False
    n2 = len(hits2)
    C.open_codex(P)
    P.p.wait_for_function("() => document.querySelector('.cx-card[data-i] image')", timeout=5000)
    assert len(hits2) > n2
    P.close()


def test_head_hides_stale_numbers_on_error(env):
    """审查建议 2：换季失败 → 页头不留旧季的「已收集」，稀有度按钮不带旧数。"""
    cx = big()
    P = opened(env, cx, w=1280, h=800)
    assert P.js("() => document.querySelector('.cx-got b') !== null")
    cx.fail = {0: 1}
    P.p.select_option(".cx-season select", "16.20")
    P.p.wait_for_function("() => document.querySelector('.cx-msg.on .cx-btn')")
    assert P.js("() => [document.querySelector('.cx-got').innerText.trim(), document.querySelectorAll('.cx-rar em').length]") == ["", 0]
    P.p.click(".cx-msg .cx-btn")
    P.p.wait_for_function("() => CODEX.state.items.length && document.querySelector('.cx-got b')")
    assert P.js("() => CODEX.state.data.season") == "16.20"
    P.close()


def test_a11y_and_copy_details(env):
    """审查建议 3–5 / QA Q6–Q9：英文标题字距 ≤ .08em；aria-posinset / setsize；.cx-got 不挂 aria-label；骨架是正圆；
    卡上按空格不滚；en 赛季不重复；脚注只在「全部」下；删掉的卡不留在 cells 里；详情按钮不用内联样式。"""
    P = opened(env, big(lang="en", unknown=3), w=1280, h=800, lang="en")
    ls = P.js("() => { const h = document.querySelector('#cx-h'), cs = getComputedStyle(h); return parseFloat(cs.letterSpacing) / parseFloat(cs.fontSize); }")
    assert ls <= .08 + 1e-6, ls
    r = P.js("() => { const c = document.querySelector('.cx-card[data-i=\"3\"]'); return [c.getAttribute('aria-posinset'), c.getAttribute('aria-setsize')]; }")
    assert r == ["4", "-1"], r
    assert P.js("() => document.querySelector('.cx-got').hasAttribute('aria-label')") is False
    opts = P.js("() => [...document.querySelectorAll('.cx-season option')].map(o => o.textContent)")
    assert opts == ["16.24", "16.20"], opts
    assert "Season" not in P.js("() => document.querySelector('.cx-season').innerText.replace(/^Season/, '')")
    # 空格
    P.js("() => document.querySelector('.cx-card[data-i=\"0\"]').focus()")
    P.p.keyboard.press(" ")
    assert P.js("() => document.querySelector('.cx-scroll').scrollTop") == 0
    # 脚注：全部下有，稀有度下没有
    scroll_to_end(P)
    assert P.js("() => document.querySelector('.cx-foot').hidden") is False
    P.p.click(".cx-rar .t-gold")
    P.p.wait_for_function("() => CODEX.state.rarity === 'gold' && !CODEX.state.pend")
    scroll_to_end(P)
    assert P.js("() => document.querySelector('.cx-foot').hidden") is True
    # cells 不累积：反复切筛选、滚动后 cells 数 = DOM 里（含池里）的卡
    for r_ in ("prism", "", "silver", ""):
        P.p.click(".cx-rar ." + ("t-" + r_ if r_ else "all"))
        P.p.wait_for_function("(r) => CODEX.state.rarity === r && !CODEX.state.pend", arg=r_)
        scroll_to_end(P, rounds=3)
    assert P.js("() => CODEX.cellCount()") <= dom_cap(P) + P.js("() => CODEX.state.cols") * 4
    P.close()
    # 骨架形状
    P = C.page(env, lambda a: None, w=1280, h=800, motion="off")
    P.js("() => { CODEX.open(); }")
    P.p.wait_for_function("() => document.querySelector('.cx-body.cx-busy')", timeout=3000)
    sk = P.js("""() => { const c = document.querySelector('.cx-card.sk'), a = getComputedStyle(c, '::before'), b = getComputedStyle(c, '::after');
        return [a.width, a.height, b.height]; }""")
    assert sk == ["64px", "64px", "10px"], sk
    P.close()


def test_ko_count_not_split(env):
    """QA Q9：ko「{n}개 수집」——数字和「개」之间没有 flex 间隙。"""
    P = opened(env, big(lang="en"), w=1280, h=800, lang="ko")
    gap = P.js("""() => { const b = document.querySelector('.cx-got b'), r = document.createRange(); r.selectNodeContents(b.nextSibling); r.setEnd(b.nextSibling, 1);
        return r.getBoundingClientRect().left - b.getBoundingClientRect().right; }""")
    assert abs(gap) <= 1, gap
    P.close()


def test_close_focus_falls_back_to_entry(env):
    """审查建议 5：打开它的那张卡已经不在了（被回收）→ 关闭后焦点回页签行的「海克斯图鉴 ›」，不落到 body。"""
    P = C.page(env, big(), w=1280, h=800)
    sw_ready(P)
    P.js("() => { const b = document.createElement('button'); document.querySelector('.sw-body').append(b); CODEX.open({from: b}); }")
    P.p.wait_for_function("() => CODEX.isOpen() && CODEX.state.data")
    P.js("() => document.querySelector('.sw-body > button:last-child').remove()")
    P.p.keyboard.press("Escape")
    P.p.wait_for_function("() => !CODEX.isOpen()")
    assert P.js("() => document.activeElement.classList.contains('sw-cxl')")
    P.close()


def test_level_label_boundaries(env):
    """QA Q7：level 4 → 按 III 读；level 0 / null 且 next 为空 → 不说「已到最高级」，按 levels 补下一级；level "1" 同 1。"""
    items = []
    for i, (n, lv, nx) in enumerate([(2000, 4, None), (3, 0, None), (3, None, None), (7, "1", None), (100, 3, None)]):
        items.append({"id": 6001 + i, "name": f"测试{i}", "rarity": "gold", "n": n, "w": 0, "level": lv, "next": nx, "icon": False})
    cx = C.Codex([("16.24", "16.24", [])])

    def stub(a):
        d = cx(a)
        d["data"]["items"] = items
        d["data"]["total"] = len(items)
        return d
    P = opened(env, stub, w=1280, h=800)
    labs = P.js("() => [...document.querySelectorAll('.cx-card[data-i]')].sort((a, b) => a.dataset.i - b.dataset.i).map(c => c.getAttribute('aria-label'))")
    mx = P.js("() => t('cx_max')")
    assert "等级 III" in labs[0] and mx in labs[0] and ", " not in labs[0]
    for lab in labs[1:3]:
        assert "还没收集" in lab and mx not in lab and "再选 2 次升到 I 级" in lab, lab
    assert "等级 I " in labs[3] + " " and "再选 18 次升到 II 级" in labs[3] and mx not in labs[3]
    assert mx in labs[4]
    P.close()


def test_detail_codex_button_no_inline_style(env):
    P = C.page(env, big(), w=1440, h=900)
    P.js("() => SW.open()")
    P.p.wait_for_function("() => document.querySelectorAll('.sw-card[data-i] .bdg-svg').length >= 5")
    P.p.click(".sw-card[data-i='1']")
    P.p.wait_for_function("() => document.querySelector('.sw-dbd .sw-cxgo')")
    assert P.js("() => [document.querySelector('.sw-cxgo').getAttribute('style'), getComputedStyle(document.querySelector('.sw-cxgo')).marginTop]") == [None, "12px"]
    P.close()
