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
    # 纹章和档位徽记（.fm-tb）上的行内称号色都要等于「在新主题下重新算」的值
    stale = P.js("""() => [...document.querySelectorAll('[data-tone]')].filter(el => { const tn = FAME.tone(el.dataset.tone);
      return el.style.getPropertyValue('--tc') !== tn.main || (el.dataset.toneHi === '1' && el.style.getPropertyValue('--th') !== tn.hi); })
      .map(el => el.getAttribute('class') + ' ' + el.dataset.tone)""")
    kinds = P.js("() => [...new Set([...document.querySelectorAll('[data-tone]')].map(el => el.getAttribute('class').split(' ')[0]))]")
    assert {"fm-emb", "fm-tb"} <= set(kinds), kinds
    assert not stale, f"换主题后没重算的称号色：{stale[:8]}"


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


INK = r"""(hide) => { document.documentElement.classList.toggle('t-hide-gl', hide); }"""
SCROLLER = r"""const scroller = (sel) => { let e = document.querySelector(sel); while (e && e !== document.body) { const o = getComputedStyle(e).overflowY;
  if (/(auto|scroll)/.test(o) && e.scrollHeight > e.clientHeight + 2) return e; e = e.parentElement; } return null; };"""
# 「整枚可见」也要扣掉滚动区里吸顶的东西：侧栏档位标题 .fm-sgh 是 position:sticky，列表从它下面滚过去时会盖住纹章上半截
# （本来就该这样）。原先只按滚动区边界判断，矮窗下某些滚动位置会把被吸顶标题盖住一半的纹章也拿去量，IoU 掉到 0.33（12-28 查明）。
BOXES = SCROLLER + r"""(sel) => { const out = [], sc = scroller(sel), v = sc ? sc.getBoundingClientRect() : {top: 0, bottom: innerHeight};
  const stuck = sc ? [...sc.querySelectorAll('*')].filter(e => getComputedStyle(e).position === 'sticky') : [];
  document.querySelectorAll(sel).forEach(s => { const r = s.getBoundingClientRect();
    if (r.top < Math.max(0, v.top) || r.bottom > Math.min(innerHeight, v.bottom) || r.left < 0 || r.right > innerWidth || !r.width) return;
    if (stuck.some(e => { const k = e.getBoundingClientRect(); return !e.contains(s) && k.bottom > r.top && k.top < r.bottom && k.right > r.left && k.left < r.right; })) return;
    const host = s.closest('[data-id]'), cur = s.closest('.fm-curm');
    out.push([cur ? FAME._F.view.equipped : host ? host.dataset.id : '?', cur ? 'cur' : +s.getAttribute('width'), Math.round(r.left), Math.round(r.top), Math.round(r.width)]); });
  return out; }"""
SCROLL = SCROLLER + r"""([sel, y]) => { const sc = scroller(sel); if (!sc) return false; const before = sc.scrollTop; sc.scrollTop = y; return sc.scrollTop !== before; }"""
GLYPH_D = r"""() => Object.fromEntries(Object.keys(HOF_ICON_NAMES).filter(k => k.startsWith('hf_')).map(k => [k, HOF_GLYPHS[HOF_ICON_NAMES[k]][0]]))"""


def _lum(c):
    f = lambda v: (v / 255 / 12.92) if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4
    return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2])


_REF = {}


def _ref_mask(d, size):
    """参考字形：按 emblem() 的同一个变换（viewBox 48，translate(7 7) scale(34/512)）在实际显示尺寸下光栅化。"""
    import io
    import cairosvg
    import numpy as np
    from PIL import Image
    k = (d, size)
    if k not in _REF:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="{size}" height="{size}">'
               f'<path d="{d}" fill-rule="evenodd" transform="translate(7 7) scale({34 / 512})"/></svg>')
        _REF[k] = np.asarray(Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("RGBA"))[..., 3] > 127
    return _REF[k]


def _measure(A, Z, size, d):
    """A / Z = 同一枚纹章「有字形」「藏字形」的截图（numpy RGB，size×size）。
    返回 (墨迹占比, 底牌外墨迹像素, 字形核心对底牌的像素对比度, 墨迹和参考字形的 IoU)。"""
    import itertools
    import numpy as np
    from scipy import ndimage as nd
    A = A.astype(int); Z = Z.astype(int)
    diff = np.abs(A - Z).max(axis=2); ink = diff > 40
    m = round(size * 3 / 48)
    inner = np.zeros_like(ink); inner[m:size - m, m:size - m] = True
    core = nd.binary_erosion(ink, iterations=1) if size >= 40 else ink & (diff > 90)
    plate = inner & ~nd.binary_dilation(ink, iterations=2)
    ref = _ref_mask(d, size)
    iou = max(((ink & np.roll(np.roll(ref, dy, 0), dx, 1)).sum() / max(1, (ink | np.roll(np.roll(ref, dy, 0), dx, 1)).sum()))
              for dy, dx in itertools.product((-1, 0, 1), repeat=2))
    if core.sum() < 4 or plate.sum() < 4:
        return ink.mean(), int((ink & ~inner).sum()), 0.0, iou
    g = np.median(A[core], axis=0); p = np.median(Z[plate], axis=0)
    lo, hi = sorted((_lum(g), _lum(p)))
    return ink.mean(), int((ink & ~inner).sum()), (hi + .05) / (lo + .05), iou


def _shot(P, x, y, w):
    import io
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(P.p.screenshot(clip={"x": x, "y": y, "width": w, "height": w}))).convert("RGB"))


def _scan(P, sel, seen, D):
    """当前屏里 sel 命中的、整枚可见的纹章，逐枚截「有 / 藏字形」两张量。"""
    for tid, slot, x, y, w in P.js(BOXES, sel):
        if (tid, slot) in seen:
            continue
        P.js(INK, False); a = _shot(P, x, y, w)
        P.js(INK, True); z = _shot(P, x, y, w); P.js(INK, False)
        seen[(tid, slot)] = (w,) + _measure(a, z, w, D[tid])


def _pixel_sweep(P, theme, ALL):
    P.p.wait_for_function("() => window.FAME && FAME._F.view")
    P.js(f"() => {{ const H = document.documentElement; if ({theme!r}) H.dataset.theme = {theme!r}; else delete H.dataset.theme;"
         " const st = document.createElement('style'); st.textContent = '.t-hide-gl .fm-emb .gl{visibility:hidden}'; document.head.append(st); }")
    D = P.js(GLYPH_D); seen = {}
    for mode, sel in (("side", ".fm-mli .fm-emb, .fm-curm .fm-emb"), ("page", ".fm-card .fm-emb")):
        P.js("() => FAME.openDrawer('owned')"); P.js(f"() => FAME.setMode({mode!r})"); P.p.wait_for_timeout(150)
        if mode == "page":
            P.js("() => document.querySelector('.fm-seg [data-seg=owned]').click()"); P.p.wait_for_timeout(150)
        else:
            P.js("() => { for (let i = 0; i < 4; i++) { const b = document.querySelector('.fm-sgh[aria-expanded=false]'); if (!b) break; b.click(); } }"); P.p.wait_for_timeout(100)   # 已拥有很多时侧栏按档位折叠，全部展开
        # 步长跟滚动区可见高度走（扣掉吸顶标题能盖住的那一截），矮窗下 300 一步会让某几枚每次都落在吸顶标题下面
        step = max(80, P.js(SCROLLER + "(sel) => { const sc = scroller(sel); if (!sc) return 300; const st = [...sc.querySelectorAll('*')].filter(e => getComputedStyle(e).position === 'sticky').reduce((m, e) => Math.max(m, e.offsetHeight), 0); return Math.floor((sc.clientHeight - st) / 2); }", sel.split(',')[0]))
        y = 0
        for _ in range(200):
            P.js(SCROLL, [sel.split(',')[0], y]); P.p.wait_for_timeout(60)
            _scan(P, sel, seen, D)
            y += step
            if not P.js(SCROLL, [sel.split(',')[0], y]):
                break
    # 当前称号（侧栏顶部的大纹章）：105 个逐个换上，各量一次
    P.js("() => FAME.setMode('side')"); P.p.wait_for_timeout(100)
    for tid in ALL:
        # 折叠钮点两下 = 侧栏按新的当前称号重画一遍（openDrawer 会重新拉数据，把当前称号改回存档里的）
        P.js(f"() => {{ FAME._F.view.equipped = {tid!r}; for (let i = 0; i < 2; i++) document.querySelector('.fm-sgh[data-fold]').click(); const s = document.querySelector('.fm-sbd'); if (s) s.scrollTop = 0; }}")
        cur = P.js("() => [...document.querySelectorAll('.fm-curm .fm-emb .gl')].map(g => g.getAttribute('d'))")
        assert cur == [D[tid]], f"当前称号 {tid} 画的不是自己的完整字形"   # 身份按 d 逐个比；像素 IoU 只防整体变换
        _scan(P, ".fm-curm .fm-emb", seen, D)
    return seen


def _check(seen, ALL, tag):
    import os
    if os.environ.get("EMB_DEBUG"):
        rs = sorted(seen.items(), key=lambda kv: kv[1][4]); print(tag, "minIoU", [(k, round(v[4], 3), v[0]) for k, v in rs[:5]], "minCR", min(v[3] for v in seen.values()), "minInk", min(v[1] for v in seen.values()))
    for slot in (32, 40, "cur"):
        got = {t for t, s in seen if s == slot}
        assert got >= set(ALL), f"{tag}：{slot} 没量到：{sorted(set(ALL) - got)[:8]}"
    bad = [(t, s, w, round(r[0], 3), r[1], round(r[2], 2), round(r[3], 2)) for (t, s), (w, *r) in seen.items()
           if r[0] < .06 or r[1] > 0 or r[2] < 3 or r[3] < IOU_MIN]
    assert not bad, f"{tag}：字形看不清或形状不对（id, 位置, 实际 px, 墨迹占比, 底牌外像素, 像素对比度, 形状 IoU）：{bad[:10]}"


IOU_MIN = .5   # 实测最低 0.646（32px hf_fleece，抗锯齿边）。只防「整体」改坏（整体旋转 / 镜像 / 粗描边 / 平移，变异 X8、S6–S8）；
#                单枚对称字形转 180°、相似字形互换仍可能 ≥ 0.5，单枚身份靠 d 比对


@pytest.mark.parametrize("theme", ["", "ink", "blue-white"])
def test_every_emblem_glyph_is_visible_in_pixels(env, theme):
    """reviewer 12-21 三审 / 四审：computed fill 挡不住「藏 / 透明 / 模糊 / 移出 / 缩小 / 旋转 / 镜像 / 糊成块」。按真截图量：
    同一枚纹章截「有字形」「藏字形」两张，差出来的像素是字形墨迹。侧栏 32px、衣橱卡 40px、当前称号（64px，逐个换上）各全部 105 枚，
    当前称号是「逐个设为当前并重画」，不走 equip 流程（真实「穿上」见 test_real_equip_updates_current_emblem）；尺寸按实际显示的 px（不按 width 属性），每枚：墨迹 ≥ 6% 面积；底牌外 0 墨迹；字形核心像素中位色对底牌像素中位色 ≥ 3 : 1；
    墨迹和「同变换光栅化的参考字形」IoU ≥ IOU_MIN。"""
    b, port = env
    ALL = [t[0] for t in FC.TITLES]
    P = E.Page(b, port, None, w=1440, h=900, stub=TF.stubs(fv=TF.fame_view(owned=ALL, equipped=ALL[40], unlock_all=True)), page="party", motion="off")
    _check(_pixel_sweep(P, theme, ALL), ALL, theme or "gwen")


def test_every_emblem_glyph_is_visible_in_pixels_short_window(env):
    """960×680 矮窗：当前称号纹章被媒体查询缩到约 40px（width 属性仍是 64），按实际显示尺寸量。"""
    b, port = env
    ALL = [t[0] for t in FC.TITLES]
    P = E.Page(b, port, None, w=960, h=680, stub=TF.stubs(fv=TF.fame_view(owned=ALL, equipped=ALL[40], unlock_all=True)), page="party", motion="off")
    seen = _pixel_sweep(P, "", ALL)
    _check(seen, ALL, "960×680")


def test_side_list_and_current_title_draw_own_full_glyph(env):
    """reviewer 三审：侧栏 32px 和当前称号 64px 也要画自己那枚完整字形，变换就是 emblem() 的那一个，不许被 CSS 旋转、滤镜、半透明。"""
    b, port = env
    ALL = [t[0] for t in FC.TITLES]
    for eq in (ALL[0], ALL[57], ALL[-1]):
        P = E.Page(b, port, None, w=1440, h=900, stub=TF.stubs(fv=TF.fame_view(owned=ALL, equipped=eq, unlock_all=True)), page="party", motion="off")
        P.p.wait_for_function("() => window.FAME && FAME._F.view")
        P.js("() => FAME.openDrawer('owned')"); P.js("() => FAME.setMode('side')"); P.p.wait_for_timeout(150)
        P.js("() => { for (let i = 0; i < 4; i++) { const b = document.querySelector('.fm-sgh[aria-expanded=false]'); if (!b) break; b.click(); } }"); P.p.wait_for_timeout(100)
        rows = P.js("""(eq) => [...document.querySelectorAll('.fm-mli[data-id] .fm-emb, .fm-curm .fm-emb')].map(s => {
          const li = s.closest('.fm-mli'), id = li ? li.dataset.id : eq, g = s.querySelector('.gl'), cs = g && getComputedStyle(g), n = HOF_ICON_NAMES[id];
          return [id, +s.getAttribute('width'), g && g.getAttribute('d') === HOF_GLYPHS[n][0], g && g.getAttribute('transform'),
                  cs && [cs.opacity, cs.filter, cs.transform, cs.visibility, cs.display].join('|')]; })""", eq)
        assert {r[0] for r in rows if r[1] == 32} == set(ALL)
        assert [r for r in rows if r[1] == 64] and all(r[0] == eq for r in rows if r[1] == 64)
        wrong = [r for r in rows if not r[2]]
        assert not wrong, f"画的不是自己的完整字形：{wrong[:5]}"
        tf = {r[3] for r in rows}
        assert tf == {"translate(7 7) scale(" + repr(34 / 512) + ")"}, tf
        st = {r[4].split("|", 3)[0] + "|" + r[4].split("|")[1] + "|" + "|".join(r[4].split("|")[3:]) for r in rows}
        assert st == {"1|none|visible|inline"}, st   # 形状（旋转、镜像、描边）由像素 IoU 那条管
        P.p.close()


def test_real_equip_updates_current_emblem(env):
    """reviewer 五审：点真实「穿上」按钮（动效关 / 开），当前称号纹章要换成新称号自己的完整字形。"""
    import test_hof_equip as HE
    for motion in ("off", "full"):
        P = HE.page(env, motion=motion)
        for tid in ("hf_thimble", "hf_crowned", "hf_basting"):
            HE.click_put(P, tid)
            P.adv(3000)
            got = P.js("() => [...document.querySelectorAll('.fm-side .fm-curm .fm-emb .gl')].map(g => g.getAttribute('d'))")
            want = P.js(f"() => HOF_GLYPHS[HOF_ICON_NAMES['{tid}']][0]")
            assert got == [want], (motion, tid, len(got))
        P.p.close()
