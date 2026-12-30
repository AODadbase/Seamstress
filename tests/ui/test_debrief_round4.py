"""R210 round 4（ui-spec v6.3）：战报面板的三样新东西，在真浏览器里验。

1. 每人评分条下钻：行下面一条评分条 → 各维度横条 → 小项横条（键盘可达、aria-expanded、全部展开 / 收起、640 也不溢出）。
2. 每人走势：面板自己画的 SVG（不是 PNG）+ 开关列；切换只改 opacity ≤ 140 ms，纵轴不动；状态存到设置、下次沿用。
3. 玩家色：面板里的色 = 后端分的色（--p-1..5），JS 的现算规则和 Python 的一致；全队一句话进面板头。
"""
import copy
import json
import os
import re
import sys

import pytest

pw_api = pytest.importorskip("playwright.sync_api")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_debrief_panel as DP  # noqa: E402
import test_party_page as T  # noqa: E402

from seamstress import charts, palette  # noqa: E402

SRC = os.path.join(E.ROOT, "seamstress", "ui", "debrief.js")
SIZES = [(640, 460), (1100, 720), (1440, 900)]


@pytest.fixture(scope="module")
def env():
    srv, port = E.serve()
    with pw_api.sync_playwright() as pw:
        b = E.launch(pw)
        yield b, port
        b.close()
    srv.terminate()


def page(env, w=1100, h=720, lang="zh", motion="full", fix="debrief.full5", general=None, edit=None):
    b, port = env
    fx = T.fx(fix)
    if edit:
        edit(fx["data"])
    st = DP.stubs()
    st["debrief"] = fx
    P = E.Page(b, port, None, w=w, h=h, lang=lang, stub=st, page="party", motion=motion, manual=True)
    if general:
        P.S["general"].update(general)
        P.js("(g) => { Object.assign(SET.general, g); }", general)
    P.p.wait_for_function("() => window.DEBRIEF && DEBRIEF._S.list && DEBRIEF._S.rev != null")
    P.js("() => localStorage.removeItem('debrief_open')")
    DP.show(P)
    return P


def no_overflow(P):
    """面板本身不出横向滚动条；这一轮新加的三块（面板头、概要 + 下钻、走势）里没有东西伸到面板外。（记分板自己横向滚动，不在这里量。）"""
    return P.js("""() => { const d = document.querySelector('#db'), r = d.getBoundingClientRect();
        const out = [...d.querySelectorAll('.db-hd *, .db-sum *, .db-tr *')].filter(e => e.getClientRects().length && !e.closest('svg') && e.getBoundingClientRect().right > r.right + 1);
        return [d.scrollWidth <= d.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1, out.slice(0, 3).map(e => e.className)]; }""")


def open_trends(P):
    P.js("() => { const f = document.querySelector('#db .rc-fold-trends'); if (!f._f.isOpen()) f.querySelector('.fh').click(); }")
    P.adv(400, 40)


# ---------------------------------------------------------------- 1. 评分条下钻
@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_score_bar_opens_dimensions_then_sub_dimensions(env, w, h, lang):
    P = page(env, w, h, lang)
    rows = P.js("""() => [...document.querySelectorAll('#db .db-pl')].map(pl => { const b = pl.querySelector('.db-sbar'), r = pl.querySelector('.db-row');
        return b && [b.tagName, b.getAttribute('aria-expanded'), !!document.getElementById(b.getAttribute('aria-controls')), b.getBoundingClientRect().top >= r.getBoundingClientRect().bottom - 1,
                     b.getBoundingClientRect().height, b.querySelector('.pv').textContent, document.getElementById(b.getAttribute('aria-controls')).hidden]; })""")
    assert len(rows) == 5 and all(r == ["BUTTON", "false", True, True, r[4], r[5], True] and r[4] >= 24 and re.fullmatch(r"\d+\.\d", r[5]) for r in rows), rows
    # 键盘：Tab 到评分条 → 回车展开各维度（本模式适用的那几维，每维一条横条：名字 · 条 · 分）
    P.js("() => document.querySelector('#db .db-sbar').focus()")
    P.p.keyboard.press("Enter"); P.adv(300, 40)
    dims = P.js("""() => { const b = document.querySelector('#db .db-sbar'), dd = document.getElementById(b.getAttribute('aria-controls'));
        return {open: b.getAttribute('aria-expanded'), hidden: dd.hidden, n: DEBRIEF._S.data.six.dims.zh[DEBRIEF._S.data.mates.find(m => m.idx === +b.closest('.db-pl').querySelector('.db-row').dataset.idx).idx].length,
                rows: [...dd.querySelectorAll('.axh')].map(a => [a.tagName, a.getAttribute('aria-expanded'), a.querySelector('.nm').textContent.trim(), a.querySelector('.pv').textContent,
                       a.querySelector('.tk').getBoundingClientRect().width > 40, document.getElementById(a.getAttribute('aria-controls')).hidden])}; }""")
    assert dims["open"] == "true" and not dims["hidden"] and len(dims["rows"]) == dims["n"] == 8
    assert all(r[0] == "BUTTON" and r[1] == "false" and r[2] and re.fullmatch(r"\d+\.\d", r[3]) and r[4] and r[5] for r in dims["rows"]), dims
    # 空格展开某一维 → 小项（名称 · 原始数值 · 短条 · 小项分）
    P.js("() => document.querySelector('#db .db-dd .axh').focus()")
    P.p.keyboard.press(" "); P.adv(300, 40)
    subs = P.js("""() => { const a = document.querySelector('#db .db-dd .axh'), ul = document.getElementById(a.getAttribute('aria-controls'));
        return [a.getAttribute('aria-expanded'), ul.hidden, [...ul.querySelectorAll('li')].map(li => [li.querySelector('.sn').textContent, li.querySelector('.sv').textContent, li.querySelector('.ss').textContent,
                 !!li.querySelector('.mb')])]; }""")
    assert subs[0] == "true" and not subs[1] and len(subs[2]) >= 3
    assert all(n and raw and (sc == "–" or re.fullmatch(r"\d+\.\d", sc)) and bar for n, raw, sc, bar in subs[2]), subs
    ok, out = no_overflow(P)
    assert ok and not out, out
    # 全部展开 = 每个人都开到维度这一层；全部收起 = 两层都收回去
    P.js("() => document.querySelector('#db .db-all').click()"); P.adv(600, 40)
    st = P.js("() => [[...document.querySelectorAll('#db .db-sbar')].map(b => b.getAttribute('aria-expanded')), document.querySelectorAll('#db .db-dd:not([hidden]) .axh').length]")
    assert st == [["true"] * 5, 40], st
    ok, out = no_overflow(P)
    assert not out and (ok or w < 700), out                    # 640 下全部展开时记分板本身比面板宽（round 4 之前就是这样），这里只管新加的几块
    P.js("() => document.querySelector('#db .db-all').click()"); P.adv(600, 40)
    st = P.js("() => [[...document.querySelectorAll('#db .db-sbar')].map(b => b.getAttribute('aria-expanded')), [...document.querySelectorAll('#db .db-dd')].every(d => d.hidden)]")
    assert st == [["false"] * 5, True], st
    P.js("() => document.querySelector('#db .db-sbar').click()"); P.adv(300, 40)
    assert P.js("() => document.querySelectorAll('#db .db-dd .ax.open').length") == 0             # 收起过 → 小项不再自己开着
    P.close()


def test_breakdown_lives_only_under_the_player_row(env):
    """round 3 的"评分拆解"折页并到评分条里：队友折页里不再有第二份；大乱斗只列它适用的维度。"""
    src = open(SRC, encoding="utf-8").read()
    assert "sixFold" not in src and "db-sxf" not in src
    P = page(env, fix="debrief.aram")
    P.js("() => document.querySelector('#db .db-all').click()"); P.adv(800, 40)
    got = P.js("""() => { const s = DEBRIEF._S.data.six; return [document.querySelectorAll('#db .db-mates .db-sx').length,
        [...document.querySelector('#db .db-dd').querySelectorAll('.axh .nm')].map(x => x.textContent.trim()).length, s.dims.zh[0].length, s.axes.length - s.na.length, !!s.trend]; }""")
    assert got[0] == 0 and got[1] == got[2] == got[3] and got[4] is False, got
    assert not P.js("() => !!document.querySelector('#db .rc-fold-trends')")                      # 大乱斗没有走势
    P.close()


def test_drilldown_motion_is_opacity_only(env):
    P = page(env, motion="full")
    P.js("() => document.querySelector('#db .db-sbar').click()")
    anims = P.js("""() => document.querySelector('#db .db-dd').getAnimations().map(a => [Object.keys(a.effect.getKeyframes()[0]).filter(k => !['offset', 'easing', 'composite', 'computedOffset'].includes(k)),
        a.effect.getTiming().duration])""")
    assert anims and all(k == ["opacity"] and d <= 150 for k, d in anims), anims
    P.close()
    P = page(env, motion="off")
    P.js("() => document.querySelector('#db .db-sbar').click()")
    assert P.js("() => document.querySelector('#db .db-dd').getAnimations().length") == 0
    P.close()


# ---------------------------------------------------------------- 2. 每人走势
def test_trends_chart_is_svg_with_the_png_geometry(env):
    P = page(env)
    open_trends(P)
    got = P.js("""() => { const f = document.querySelector('#db .rc-fold-trends'), svg = f.querySelector('svg.db-trsvg');
        return {img: f.querySelectorAll('img').length, vb: svg.getAttribute('viewBox'), lines: [...svg.querySelectorAll('.ln')].map(g => [g.dataset.slot, g.classList.contains('off'), !!g.querySelector('path')]),
                rows: [...f.querySelectorAll('.db-tg')].map(r => [r.dataset.slot, r.getAttribute('aria-pressed'), r.tagName, r.offsetHeight]),
                ticks: [...svg.querySelectorAll('.axis .tick')].map(x => x.textContent), legend: svg.querySelectorAll('.lg .nm').length,
                counts: [...f.querySelectorAll('.db-trg .gh .num')].map(x => x.textContent), quick: [...f.querySelectorAll('.db-trq button')].map(b => b.getAttribute('aria-pressed')),
                path0: svg.querySelector('.ln path').getAttribute('d'), calls: 0}; }""")
    six = T.fx("debrief.full5")["data"]["six"]
    tr = six["trend"]
    G = charts.REPORT_STYLE["trends"]
    assert got["img"] == 0 and got["vb"].split()[2:3] == [str(G["w"])]
    assert len(got["lines"]) == len(got["rows"]) == 12 and all(r[2] == "BUTTON" and r[3] == 26 for r in got["rows"])
    assert {s for s, off, _ in got["lines"] if not off} == set(tr["default"]) == {r[0] for r in got["rows"] if r[1] == "true"}
    assert got["legend"] == len(tr["default"]) == 7 and got["counts"] == ["5 / 5", "0 / 5", "2 / 2"] and got["quick"] == ["false", "false", "false"]
    # 几何 = PNG 的那一套：第一条线的起点落在绘图区左缘，刻度 = 后端给的步长
    x0, x1, y0, y1 = G["plot"]
    pts = [tuple(map(float, p.split())) for p in re.findall(r"[ML]([\d.]+ [\d.]+)", got["path0"])]
    assert len(pts) == len(tr["minutes"]) and abs(pts[0][0] - x0) < 0.11 and abs(pts[-1][0] - x1) < 0.11 and all(y0 - 0.1 <= y <= y1 + 0.1 for _x, y in pts)
    lo, hi = tr["y_range"]
    want = []
    v = -(-lo // tr["step"]) * tr["step"]
    while v <= hi + 1e-9:
        want.append(f"{v:.1f}")
        v += tr["step"]
    assert [t for t in got["ticks"] if "." in t] == want
    js = open(SRC, encoding="utf-8").read()
    geo = re.search(r"const TR = \{w: (\d+), h: (\d+), x0: (\d+), x1: (\d+), y0: (\d+), y1: (\d+), lanes: \[(\d+), (\d+)\], axisY: (\d+), leadX: (\d+), markX: (\d+), nameX: (\d+), lh: ([\d.]+), top: (\d+), bottom: (\d+)", js)
    L = G["legend"]
    assert [float(x) for x in geo.groups()] == [G["w"], G["h"], x0, x1, y0, y1, *G["lanes"], G["axis_y"], L["lead_x"], L["mark_x"], L["name_x"], L["lh"], L["top"], L["bottom"]]
    P.close()


def test_toggles_change_opacity_only_and_keep_the_axis(env):
    P = page(env)
    open_trends(P)
    snap = lambda: P.js("""() => { const svg = document.querySelector('#db svg.db-trsvg');
        return {ticks: [...svg.querySelectorAll('.axis .tick')].map(x => x.textContent + '@' + x.getAttribute('y')), d: [...svg.querySelectorAll('.ln path')].map(p => p.getAttribute('d')).join('|'),
                on: [...svg.querySelectorAll('.ln:not(.off)')].map(g => g.dataset.slot).sort(), legend: [...svg.querySelectorAll('.lg:not(.off) .nm')].map(x => x.textContent)}; }""")     # noqa: E731
    a = snap()
    slot = P.js("() => { const r = [...document.querySelectorAll('#db .db-tg')].find(x => x.dataset.slot.startsWith('them:')); r.focus(); return r.dataset.slot; }")
    P.p.keyboard.press(" ")
    tr = P.js("""(slot) => { const g = document.querySelector(`#db .ln[data-slot="${slot}"]`), cs = getComputedStyle(g), lg = getComputedStyle(document.querySelector('#db .lg'));
        return [cs.transitionProperty, parseFloat(cs.transitionDuration), lg.transitionProperty, parseFloat(lg.transitionDuration), g.classList.contains('off'),
                document.activeElement.getAttribute('aria-pressed'), document.activeElement.getAttribute('aria-label')]; }""", slot)
    assert tr[0] == tr[2] == "opacity" and 0 < tr[1] <= 0.14 and 0 < tr[3] <= 0.14 and tr[4] is False and tr[5] == "true" and tr[6], tr
    P.p.wait_for_timeout(250)
    b = snap()
    assert b["ticks"] == a["ticks"] and b["d"] == a["d"] and b["on"] == sorted(a["on"] + [slot]) and len(b["legend"]) == len(a["legend"]) + 1      # 纵轴、其余线不动
    P.p.keyboard.press("Enter"); P.p.wait_for_timeout(250)
    assert snap()["on"] == a["on"]
    # 三个快捷：全部 / 只看我方（我方每人 + 我方平均）/ 清空（只剩网格和事件）
    quick = lambda i: (P.js("(i) => document.querySelectorAll('#db .db-trq button')[i].click()", i), P.p.wait_for_timeout(250), snap())[2]      # noqa: E731
    assert len(quick(0)["on"]) == 12
    ours = quick(1)
    assert len(ours["on"]) == 6 and all(s.startswith("us:") or s == "avg:us" for s in ours["on"])
    assert P.js("() => [...document.querySelectorAll('#db .db-trq button')].map(b => b.getAttribute('aria-pressed'))") == ["false", "true", "false"]
    none = quick(2)
    assert none["on"] == [] and none["legend"] == [] and none["ticks"] == a["ticks"]
    assert P.js("() => document.querySelectorAll('#db svg.db-trsvg .evl').length") > 0
    # 记住：存到设置 report_trends_visible（按 slot）
    P.js("() => document.querySelectorAll('#db .db-trq button')[1].click()")
    P.js("() => [...document.querySelectorAll('#db .db-tg')].find(x => x.dataset.slot === 'them:bot').click()")
    want = sorted(ours["on"] + ["them:bot"])
    # 防抖后才存。原来固定等 700ms，慢 runner 上不一定够；改成等到存了这一版为止（3 秒上限，不存照样红）
    for _ in range(150):
        saved = [a_["general"]["report_trends_visible"] for n, a_ in P.calls if n == "settings_save" and "report_trends_visible" in (a_.get("general") or {})]
        if saved and sorted(saved[-1]) == want:
            break
        P.p.wait_for_timeout(20)
    assert saved and sorted(saved[-1]) == sorted(ours["on"] + ["them:bot"]), saved
    P.close()
    # 换一局 / 重开软件：沿用存下来的那一组；减弱动效 = 不过渡
    P = page(env, motion="lite", general={"report_trends_visible": ["us:mid", "them:bot", "avg:them", "them:nowhere"]})
    open_trends(P)
    got = P.js("""() => [[...document.querySelectorAll('#db .ln:not(.off)')].map(g => g.dataset.slot).sort(), getComputedStyle(document.querySelector('#db .ln')).transitionDuration,
        [...document.querySelectorAll('#db .db-trg .gh .num')].map(x => x.textContent)]""")
    assert got[0] == ["avg:them", "them:bot", "us:mid"] and got[1] in ("0s", "0s, 0s") and got[2] == ["1 / 5", "1 / 5", "1 / 2"], got
    P.close()


@pytest.mark.parametrize("w,h", SIZES)
def test_toggle_column_sits_beside_or_below(env, w, h):
    P = page(env, w, h, lang="en")
    open_trends(P)
    P.js("() => document.querySelectorAll('#db .db-trq button')[0].click()"); P.p.wait_for_timeout(200)
    g = P.js("""() => { const q = s => document.querySelector(s).getBoundingClientRect(), fig = q('#db .db-trfig'), side = q('#db .db-trside'), db = document.querySelector('#db');
        const cols = new Set([...document.querySelectorAll('#db .db-trg')].map(x => Math.round(x.getBoundingClientRect().left)));
        const lab = [...document.querySelectorAll('#db svg.db-trsvg .lg .nm')].map(x => x.getBoundingClientRect()).sort((a, b) => a.top - b.top);
        return {cw: db.clientWidth, below: side.top >= fig.bottom - 1, beside: side.left >= fig.right - 1, sideW: side.width, cols: cols.size, figW: fig.width,
                gap: Math.min(...lab.slice(1).map((r, i) => r.top - lab[i].top)), rowH: lab[0].height, n: lab.length}; }""")
    if g["cw"] < 820:
        assert g["below"] and g["cols"] == 2, g
    else:
        assert g["beside"] and abs(g["sideW"] - 260) <= 1 and g["cols"] == 1, g
    assert g["n"] == 12 and g["gap"] > 0, g                                                       # 12 条全开：标注顺序不乱
    ok, out = no_overflow(P)
    assert ok and not out, out
    P.close()


# ---------------------------------------------------------------- 3. 玩家色 / 全队一句话
def test_panel_uses_the_player_palette(env):
    src = open(SRC, encoding="utf-8").read()
    assert "--thread-" not in src
    html = open(os.path.join(E.ROOT, "seamstress", "ui", "index.html"), encoding="utf-8").read()
    for k, tok in palette.TOKENS.items():
        want = palette.AVG if k == "pavg" else palette.PLAYER[k]
        assert re.search(re.escape(tok) + r":\s*" + want, html, re.I), tok
    for fix in ("debrief.full5", "debrief.aram", "debrief.arena", "debrief.old"):
        P = page(env, fix=fix)
        got = P.js("""() => { const d = DEBRIEF._S.data, pc = RECAP.pcolors(d.game);
            return {js: pc, py: d.six.color, rows: [...document.querySelectorAll('#db .db-pl')].map(pl => [+pl.querySelector('.db-row').dataset.idx, pl.style.getPropertyValue('--th')])}; }""")
        assert got["js"] == got["py"] and len(set(got["py"][:len(got["rows"])])) == len(got["rows"]), (fix, got)     # JS 现算 = 后端；同队不撞色
        for idx, th in got["rows"]:
            assert th == f"var(--p-{got['py'][idx][1:]})", (fix, idx, th)
        if fix == "debrief.full5":                                                          # 雷达的线 = 同一个色；"我" = 更粗的线，不是另一种蓝
            P.js("() => document.querySelector('#db .rc-fold-radar .fh').click()"); P.adv(1200, 40)
            sr = P.js("""() => [...document.querySelectorAll('#db .db-rsvg .sr')].map(g => [+g.dataset.key, g.querySelector('.line').getAttribute('stroke'), +g.querySelector('.line').getAttribute('stroke-width')])""")
            me = P.js("() => DEBRIEF._S.data.mates.find(m => m.me).idx")
            assert all(st == f"var(--p-{got['py'][k][1:]})" for k, st, _w in sr), sr
            assert max(sr, key=lambda r: r[2])[0] == me and len({w for _k, _s, w in sr}) == 2, sr
        P.close()


@pytest.mark.parametrize("w,h", SIZES)
def test_team_line_sits_in_the_header(env, w, h):
    line = {"zh": "这不叫对局，叫单方面处理。全队一起坐牢，一个都没跑掉，下一把请早。", "en": "Not a match. A one-sided cleanup.", "id": "tr-x", "trigger": "stomped"}
    P = page(env, w, h, edit=lambda d: d["six"].update(team_comment=line))
    g = P.js("""() => { const t = document.querySelector('#db .db-team'), hd = document.querySelector('#db .db-hd').getBoundingClientRect(), r = t.getBoundingClientRect();
        return [t.hidden, t.textContent, t.title, r.left >= hd.left - 1 && r.right <= hd.right + 1, r.height, getComputedStyle(t).whiteSpace]; }""")
    assert g == [False, line["zh"], line["zh"], True, g[4], "nowrap"] and 0 < g[4] < 24, g
    ok, out = no_overflow(P)
    assert ok and not out, out
    P.close()
    P = page(env, w, h)                                                                           # 没有这句 → 不占位
    assert P.js("() => document.querySelector('#db .db-team').hidden && !document.querySelector('#db .db-hd').classList.contains('has-team')")
    P.close()
