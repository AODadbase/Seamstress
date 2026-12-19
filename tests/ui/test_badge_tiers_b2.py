"""R-007 PR B2：40px 下银 / 金 / 棱彩三档一眼分开（棱彩彩膜在小尺寸看得出来）；蓝白主题下黄金档读成金色（N-3）。

只改用法、不加 token：≤ 40px 的棱彩用一条只取 --prism-1/2/4/5 的紧凑色带（去掉中间的 --mist 白带）+ 更高的不透明度、外缘描边用 --metal-prism-lo；
蓝白下黄金档的金属渐变停点改由 CSS 给（面 = --gold-hi）。判读用真实截图的像素（不读产品公式）。
"""
import colorsys
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sw_env as E  # noqa: E402
import test_shell_b1 as T  # noqa: E402

pw_api = pytest.importorskip("playwright.sync_api")
Image = pytest.importorskip("PIL.Image")
env = T.env

THEMES = ["", "ink", "blue-white"]


def shots(env, theme, size=40):
    P = T.page(env, w=600, h=300, theme=theme, play=False)
    P.js("""(z) => { const box = document.createElement('div'); box.id = 'bx';
        box.style.cssText = 'position:fixed;left:0;top:0;z-index:99999;display:flex;gap:20px;padding:20px;background:var(--bg)';
        for (const r of ['silver', 'gold', 'prism']) { const e = BADGE.el({rarity: r, family: 'tank', size: z, state: 'unlocked'}); e.id = 'b-' + r; box.append(e); }
        document.body.append(box); }""", size)
    P.p.wait_for_timeout(150)
    out = {}
    for r in ("silver", "gold", "prism"):
        out[r] = Image.open(io.BytesIO(P.p.locator("#b-" + r).screenshot())).convert("RGB")
    bg = P.js("() => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = getComputedStyle(document.querySelector('#bx')).backgroundColor; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); }")
    P.close()
    return out, tuple(bg)


def face(img, bg, ring=False):
    """徽章面上的像素：去掉底色、去掉深色剪影 / 阴影针（V < .35），只留金属面 + 彩膜。返回 HSV 列表。"""
    px = []
    w, h = img.size
    lo, hi = (.05, .95) if ring else (.2, .8)
    for y in range(int(h * lo), int(h * hi)):
        for x in range(int(w * (.05 if ring else .15)), int(w * (.95 if ring else .85))):
            if ring and not .36 <= ((x - w / 2) ** 2 + (y - h / 2) ** 2) ** .5 / w <= .46:   # ≥ 41px：只取布芯外的金属环带
                continue
            c = img.getpixel((x, y))
            if sum(abs(a - b) for a, b in zip(c, bg)) < 24:
                continue
            hsv = colorsys.rgb_to_hsv(*(v / 255 for v in c))
            if hsv[2] < .35:
                continue
            px.append(hsv)
    return px


def chroma(px):
    return sum(s * v for _, s, v in px) / len(px)


def hue_spread(px):
    """彩膜 = 面上同时有好几种色相：按 30° 一格数色相桶，只数饱和度 ≥ .2 且占 ≥ 3% 的桶。"""
    b = {}
    for hh, s, _ in px:
        if s >= .2:
            k = int(hh * 12) % 12
            b[k] = b.get(k, 0) + 1
    return sum(1 for n in b.values() if n >= .03 * len(px))


@pytest.mark.parametrize("theme", THEMES)
def test_prism_reads_different_from_silver_at_40(env, theme):
    s, bg = shots(env, theme)
    f = {r: face(s[r], bg) for r in s}
    c = {r: round(chroma(f[r]), 3) for r in f}
    hs = {r: hue_spread(f[r]) for r in f}
    # 棱彩：明显比银"有颜色"，并且面上至少有四种色相（30° 一格）（彩膜，不是染成单色）；银几乎无彩
    assert c["prism"] >= 2 * c["silver"] and c["prism"] >= .18, (theme, c)
    assert hs["prism"] >= 4, (theme, hs)
    assert c["silver"] < .15, (theme, c)


@pytest.mark.parametrize("theme", THEMES)
def test_gold_reads_gold_not_bronze(env, theme):
    """N-3：黄金档的面在三个主题下都是"亮金"：色相中位数 30–52°、明度中位数 ≥ .75（蓝白原来 #865C12 为主，明度约 .5，读成暗铜）。"""
    for size in (40, 96):
        s, bg = shots(env, theme, size)
        px = [p for p in face(s["gold"], bg, ring=size > 40) if p[1] >= .3]
        hs = sorted(h * 360 for h, _, _ in px)
        hue = hs[len(hs) // 2]                                   # 中位数：缝线圈的蓝针脚不拉偏
        val = sorted(v for _, _, v in px)[len(px) // 2]
        assert 30 <= hue <= 52 and val >= .75, (theme, size, round(hue, 1), round(val, 3))


def test_small_prism_film_uses_only_tokens():
    """用法改动不引入字面色：≤ 40px 的紧凑色带只引用 --prism-1/2/4/5；黄金停点在 CSS 里只引用 --metal-gold* / --gold*。≤ 24px 和 ≥ 41px 的画法不变。"""
    sys.path.insert(0, os.path.join(E.ROOT, "tests"))
    import badge_node as B
    if not B.NODE:
        pytest.skip("no node")
    src = open(os.path.join(E.UI, "badge.js"), encoding="utf-8").read()
    import re
    film = re.search(r'<linearGradient id="bdg-film-s"[^>]*>(.*?)</linearGradient>', src).group(1)
    assert re.findall(r"'(--[\w-]+)'", film) == ["--prism-1", "--prism-2", "--prism-4", "--prism-5"]
    for line in re.findall(r"#bdg-m-gold \.bm-\w+\{stop-color:([^}]*)\}", src):
        assert "#" not in line and re.findall(r"var\((--[\w-]+)\)", line), line
    m, s, l = B.run([("svg", {"rarity": "prism", "size": z, "family": "tank"}, None) for z in (40, 24, 64)])
    assert 'url(#bdg-film-s)' in m and 'var(--metal-prism-lo)' in m
    assert 'url(#bdg-film)"' in s and 'opacity=".38"' in s and 'bdg-film-s' not in s
    assert 'url(#bdg-film)"' in l and 'bdg-film-s' not in l
