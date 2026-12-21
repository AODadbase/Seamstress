"""名人堂纹章在三套主题下都看得见（12-21 穷举渲染发现：蓝白主题下字形一律往白混，浅底白字只有 1.2 : 1）。

量的是真实 index.html 里 FAME.tone() 给出的字形色（--th，color-mix 由浏览器解析）对纹章底牌（.fm-emb .pl 的填色）的对比度，
105 个称号逐个量；图形对比度门槛 3 : 1（WCAG 1.4.11）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_fame_ui as TF  # noqa: E402

from seamstress import fame_catalog as FC  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
env = TF.env

MEASURE = r"""([ids, theme]) => {
  if (theme) document.documentElement.dataset.theme = theme; else delete document.documentElement.dataset.theme;
  const NS = 'http://www.w3.org/2000/svg', box = document.createElement('div'); document.body.append(box);
  const rgb = c => { const m = c.match(/[\d.]+/g).map(Number); return /^color\(srgb/.test(c) ? m.slice(0, 3).map(v => v * 255) : m.slice(0, 3); };
  const lum = c => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; const [r, g, b] = rgb(c); return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const cr = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => p - q); return (y + .05) / (x + .05); };
  const out = {};
  ids.forEach(id => {
    const s = document.createElementNS(NS, 'svg'); s.setAttribute('class', 'fm-emb'); const tn = FAME.tone(id);
    s.style.setProperty('--tc', tn.main); s.style.setProperty('--th', tn.hi);
    const pl = document.createElementNS(NS, 'path'); pl.setAttribute('class', 'pl'); const gl = document.createElementNS(NS, 'path'); gl.setAttribute('class', 'gl');
    s.append(pl, gl); box.append(s);
    // 底牌 = --tc 18% 混在 --surface-3 上（不透明），直接读解析后的填色
    out[id] = cr(getComputedStyle(gl).fill, getComputedStyle(pl).fill);
  });
  box.remove();
  return out;
}"""


@pytest.mark.parametrize("theme", ["", "ink", "blue-white"])
def test_emblem_glyph_contrast_every_title_every_theme(env, theme):
    b, port = env
    P = E.Page(b, port, None, w=1280, h=800, stub=TF.stubs(), page="party")
    P.p.wait_for_function("() => window.FAME && FAME._F.view")
    got = P.p.evaluate(MEASURE, [[t[0] for t in FC.TITLES], theme])
    assert len(got) == len(FC.TITLES)
    low = {k: round(v, 2) for k, v in got.items() if v < 3}
    assert not low, f"{theme or 'gwen'} 主题下纹章字形对底牌 < 3 : 1：{low}"


CONTRAST_DOM = r"""() => {
  const rgb = c => { const m = c.match(/[\d.]+/g).map(Number); return /^color\(srgb/.test(c) ? m.slice(0, 3).map(v => v * 255) : m.slice(0, 3); };
  const lum = c => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; const [r, g, b] = rgb(c); return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const cr = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => p - q); return (y + .05) / (x + .05); };
  const out = {};
  document.querySelectorAll('.fm-emb:not(.chalk)').forEach((s, i) => {
    const gl = s.querySelector('.gl'), pl = s.querySelector('.pl'), id = (s.closest('[data-id]') || {dataset: {}}).dataset.id || ('#' + i);
    if (gl) out[id + '/' + i] = cr(getComputedStyle(gl).fill, getComputedStyle(pl).fill);
  });
  return out;
}"""


def _all_buyable(env):
    b, port = env
    P = E.Page(b, port, None, w=1440, h=900, stub=TF.stubs(fv=TF.fame_view(owned=(), equipped="", unlock_all=True)), page="party")
    P.p.wait_for_function("() => window.FAME && FAME._F.view")
    P.js("() => FAME.openDrawer('buy')")
    P.p.wait_for_function("() => document.querySelectorAll('.fm-card .fm-emb').length >= 105")
    return P


@pytest.mark.parametrize("to", ["blue-white", "ink", ""])
def test_theme_switch_while_hall_open_repaints_emblems(env, to):
    """reviewer 12-21 B1：称号色是按当时面板写在行内的；名人堂开着时经设置切到蓝白，纹章曾掉到 1.03 : 1。
    从另一套主题出发打开名人堂，再切主题，量页面上每一枚已上色的纹章。"""
    P = _all_buyable(env)
    start = "blue-white" if to != "blue-white" else ""
    P.js(f"() => {{ const h = document.documentElement; if ({start!r}) h.dataset.theme = {start!r}; else delete h.dataset.theme; }}")
    P.js("() => { FAME.setMode('side'); FAME.setMode('page'); }")
    P.js(f"() => {{ const h = document.documentElement; if ({to!r}) h.dataset.theme = {to!r}; else delete h.dataset.theme; }}")
    P.p.wait_for_timeout(50)
    got = P.js(CONTRAST_DOM)
    assert len(got) >= 105
    low = {k: round(v, 2) for k, v in got.items() if v < 3}
    assert not low, f"{start or 'gwen'} → {to or 'gwen'} 切换后纹章 < 3 : 1：{low}"


def test_wardrobe_cards_draw_each_titles_own_glyph(env):
    """reviewer 12-21 B2：真实衣橱卡片里每个称号画的必须是自己那枚完整字形（≥32px 用 d），105 枚两两不同。
    挡住「titleGlyph 一律返回同一枚」「纹章不画字形」「尺寸门槛退回简化版」这类改坏。"""
    P = _all_buyable(env)
    got = P.js("""() => [...document.querySelectorAll('.fm-card[data-id]')].map(c => {
      const s = c.querySelector('.fm-emb'), g = s && s.querySelector('.gl'), n = HOF_ICON_NAMES[c.dataset.id];
      return [c.dataset.id, g ? g.getAttribute('d') : null, n && HOF_GLYPHS[n] ? HOF_GLYPHS[n][0] : 'NO-MAP', s ? +s.getAttribute('width') : 0];
    })""")
    ids = {r[0] for r in got}
    assert ids == {t[0] for t in FC.TITLES}, "衣橱里应出现全部 105 个称号"
    wrong = [r[0] for r in got if r[1] != r[2]]
    assert not wrong, f"这些称号的纹章没画自己的完整字形：{wrong}"
    assert all(r[3] >= 32 for r in got)
    ds = [r[1] for r in got]
    assert len(set(ds)) == len(ds), "衣橱里有两个称号画了同一枚字形"


def test_unmapped_or_missing_glyph_falls_back_to_family_glyph_and_warns_once(env):
    """L5 退路：新称号还没进 TITLE_GLYPHS、或映射指向不存在的字形时，退回族字形、控制台只报一次、不抛错；
    字形库整个没加载（HOF_GLYPHS 缺失）时纹章只画底牌，不崩。"""
    P = _all_buyable(env)
    warns, errs = [], []
    P.p.on("console", lambda m: (warns if m.type == "warning" else errs if m.type == "error" else []).append(m.text))
    P.p.on("pageerror", lambda e: errs.append(str(e)))
    a, b = FC.TITLES[0][0], FC.TITLES[1][0]
    got = P.js(f"""() => {{
      delete HOF_ICON_NAMES[{a!r}]; HOF_ICON_NAMES[{b!r}] = 'no-such-glyph';
      FAME.setMode('side'); FAME.setMode('page'); FAME.setMode('side'); FAME.setMode('page');
      const fam = id => {{ const m = TFX_MAP.T[id]; return m && m[0]; }};
      const d = id => document.querySelector(`.fm-card[data-id="${{id}}"] .fm-emb .gl`).getAttribute('d');
      return [fam({a!r}), d({a!r}), fam({b!r}), d({b!r})];
    }}""")
    fam_glyph = {"blade": "crossed-swords", "ward": "checked-shield", "arcane": "crystal-wand", "rally": "laurel-crown", "epic": "dragon-head",
                 "bond": "linked-rings", "fortune": "coins", "stitch": "knot", "hallowed": "imperial-crown", "weave": "cut-diamond"}
    for fam, d in ((got[0], got[1]), (got[2], got[3])):
        assert d == P.js(f"() => HOF_GLYPHS[{fam_glyph.get(fam, 'knot')!r}][0]")
    assert sum("no title glyph for " + a in w for w in warns) == 1
    assert sum("no title glyph for " + b in w for w in warns) == 1
    n = P.js("() => { HOF_GLYPHS = undefined; FAME.setMode('side'); FAME.setMode('page'); return [document.querySelectorAll('.fm-card .fm-emb .pl').length, document.querySelectorAll('.fm-card .fm-emb .gl').length]; }")
    assert n[0] >= 105 and n[1] == 0
    assert not errs, errs
