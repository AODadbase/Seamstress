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
