"""名人堂称号纹章：线稿画笔 + 程序化纹章，以及剪影冲章（kind "path"）和通用容器 frame()。

黑铁 45 个已换成剪影冲章（icon-pilot SPEC v0.3，2026-12-18），路径在 ui/assets/charges/；
其余档位还用下面的程序化纹章，按批次替换，被替换的画法同批删掉。

同一套绘制函数有两个出口，保证软件（SVG）和战报（Pillow）是同一张脸：
- 位图：`P(ImageDraw.Draw(mask), cx, cy, r, k)` 画到 L 通道遮罩上（值 = 不透明度）；
- 矢量：`svg(kind, params)` 用 `SvgDraw` 记录同样的图元，输出 viewBox 96 的 SVG。

每个纹章函数在单位坐标 [-1, 1]（y 向下）里画，`P` 负责缩放、旋转和线宽。
称号 → 纹章的对应关系在 `title_visual.py`。纯标准库 + Pillow，不依赖 numpy。
"""
import json
import math
import os
import re

TAU = math.tau

class P:
    def __init__(s, d, cx, cy, r, k, rot=0.0):
        s.d, s.cx, s.cy, s.r, s.k, s.rot = d, cx, cy, r, k, rot
    def m(s, x, y):
        c, n = math.cos(s.rot), math.sin(s.rot)
        x, y = x * c - y * n, x * n + y * c
        return ((s.cx + x * s.r) * s.k, (s.cy + y * s.r) * s.k)
    def w(s, wu):  # 线宽：u。位图按整像素取整；矢量（SVG）保留小数
        return wu * s.k if getattr(s.d, "vector", False) else max(1, round(wu * s.k))
    def line(s, pts, wu=1.6, a=255, close=False):
        q = [s.m(*p) for p in pts]
        if close: q = q + [q[0]]
        a = int(a); s.d.line(q, fill=a, width=s.w(wu), joint="curve")
        if getattr(s.d, "vector", False):                    # 矢量：圆头交给 stroke-linecap
            return
        for x, y in (q[0], q[-1]):
            rr = s.w(wu) / 2
            s.d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=a)
    def poly(s, pts, a=70, wu=None, la=255):
        q = [s.m(*p) for p in pts]
        if a: s.d.polygon(q, fill=int(a))
        if wu: s.line(pts, wu, la, True)
    def circ(s, x, y, rr, wu=1.6, a=255, fill=0):
        if getattr(s.d, "vector", False):                    # 矢量：原生圆，不拆成 48 边形（JS 体积）
            cx, cy = s.m(x, y)
            s.d.ring(cx, cy, rr * s.r * s.k, fill, s.w(wu) if wu else 0, a)
            return
        pts = [(x + rr * math.cos(t / 48 * TAU), y + rr * math.sin(t / 48 * TAU)) for t in range(48)]
        if fill: s.poly(pts, fill)
        if wu: s.line(pts, wu, a, True)
    def arc(s, x, y, rr, a0, a1, wu=1.6, a=255, n=40):
        pts = [(x + rr * math.cos(a0 + (a1 - a0) * i / n), y + rr * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]
        s.line(pts, wu, a)
    def star(s, x, y, r1, r2, n=5, rot=-math.pi / 2, wu=1.4, fill=90):
        pts = []
        for i in range(n * 2):
            rr = r1 if i % 2 == 0 else r2
            t = rot + i * math.pi / n
            pts.append((x + rr * math.cos(t), y + rr * math.sin(t)))
        s.poly(pts, fill, wu)

def _rpts(pts, ang):
    c, n = math.cos(ang), math.sin(ang)
    return [(x * c - y * n, x * n + y * c) for x, y in pts]

# ---------------------------------------------------------------- 基本纹章

def crossed(p, **k):
    for t in (-.62, .62):
        pts = [(0, -1), (.08, -.8), (.08, .45), (-.08, .45), (-.08, -.8)]
        p.poly(_rpts(pts, t), 55, 1.4)
        p.line(_rpts([(-.28, .45), (.28, .45)], t), 1.8)
        p.line(_rpts([(0, .45), (0, .8)], t), 2.0)

def shield(p, kind="heater", inner=True, boss=False, **k):
    if kind == "heater":
        pts = [(-.78, -.82), (.78, -.82), (.78, -.05)] + [(.7, .25), (.45, .62), (0, .95), (-.45, .62), (-.7, .25), (-.78, -.05)]
    elif kind == "tower":
        pts = [(-.62, -.95), (.62, -.95), (.62, .7), (0, .98), (-.62, .7)]
    elif kind == "heart":
        pts = [(0, -.45)] + [(.42 + .42 * math.cos(t), -.45 + .42 * math.sin(t)) for t in [math.pi + i * math.pi / 10 for i in range(11)]] + \
              [(.6, .2), (0, .9), (-.6, .2)] + [(-.42 + .42 * math.cos(t), -.45 + .42 * math.sin(t)) for t in [i * math.pi / 10 for i in range(11)]]
    else:  # round
        p.circ(0, 0, .9, 2.0, fill=55); p.circ(0, 0, .62, 1.0, 180)
        if boss: p.circ(0, 0, .2, 1.6, fill=140)
        return
    p.poly(pts, 55, 2.0)
    if inner:
        q = [(x * .74, y * .74 + .02) for x, y in pts]
        p.line(q, 1.0, 170, True)
    if boss: p.circ(0, .02, .18, 1.6, fill=140)

def eye(p, rays=0, **k):
    p.line([(-1, 0)] + [(math.cos(t) * 1, -.55 * math.sin(t)) for t in [math.pi - i * math.pi / 16 for i in range(17)]], 1.8)
    p.line([(-1, 0)] + [(math.cos(t) * 1, .55 * math.sin(t)) for t in [math.pi - i * math.pi / 16 for i in range(17)]], 1.8)
    p.circ(0, 0, .34, 1.6, fill=60); p.circ(0, 0, .13, 0, fill=200)
    for i in range(rays):
        t = -math.pi / 2 + (i - (rays - 1) / 2) * .38
        p.line([(math.cos(t) * .72, math.sin(t) * .72), (math.cos(t) * .98, math.sin(t) * .98)], 1.4)

def beacon(p, **k):
    p.poly([(-.35, .95), (.35, .95), (.2, -.1), (-.2, -.1)], 55, 1.6)
    p.line([(-.42, -.1), (.42, -.1)], 1.8)
    for i in range(7):
        t = -math.pi / 2 + (i - 3) * .32
        p.line([(math.cos(t) * .35, -.35 + math.sin(t) * .35), (math.cos(t) * .95, -.35 + math.sin(t) * .95)], 1.2 if i % 2 else 1.6, 200)
    p.circ(0, -.35, .16, 1.4, fill=200)

def scales(p, rows=3, **k):
    for r in range(rows):
        y = -.7 + r * .5
        off = .25 if r % 2 else 0
        for i in range(-3, 4):
            x = i * .5 + off
            if abs(x) > 1.05: continue
            p.arc(x, y, .26, 0, math.pi, 1.4)
    p.line([(-1, .75), (1, .75)], .8, 120)


def void(p, n=5, **k):
    p.circ(0, -.1, .32, 1.8, fill=80); p.circ(0, -.1, .12, 0, fill=220)
    for i in range(n):
        t = math.pi * (i + .5) / n
        x0, y0 = math.cos(t) * .38, -.1 + math.sin(t) * .38
        pts = [(x0 + math.cos(t) * j * .12 + math.sin(j * .9 + i) * .08, y0 + math.sin(t) * j * .12) for j in range(7)]
        p.line(pts, 1.6 - .1 * abs(i - n // 2))
    for i in range(3):
        t = -math.pi / 2 + (i - 1) * .6
        p.line([(math.cos(t) * .5, -.1 + math.sin(t) * .5), (math.cos(t) * .8, -.1 + math.sin(t) * .8)], 1.4)

def crown(p, pts=5, jewels=True, **k):
    xs = [-.85 + 1.7 * i / (pts - 1) for i in range(pts)]
    top = []
    for i, x in enumerate(xs):
        top.append((x, -.65 if i % 2 == 0 else -.15))
        if i < pts - 1: top.append(((x + xs[i + 1]) / 2, .05))
    poly = [(-.85, .55)] + top + [(.85, .55)]
    p.poly(poly, 55, 1.8)
    p.line([(-.85, .3), (.85, .3)], 1.0, 170)
    if jewels:
        for i, x in enumerate(xs):
            if i % 2 == 0: p.circ(x, -.75, .08, 1.2, fill=200)
        p.poly([(0, .3), (.1, .42), (0, .54), (-.1, .42)], 200)

def laurel(p, leaves=7, **k):
    for sgn in (-1, 1):
        stem = [(sgn * .85 * math.cos(t), .85 * math.sin(t) - .05) for t in [math.pi / 2 + sgn * (.25 + i * .3) for i in range(9)]]
        p.line(stem, 1.4)
        for i in range(1, leaves + 1):
            t = math.pi / 2 + sgn * (.25 + i * .32)
            x, y = sgn * .85 * math.cos(t) * -1 * -1, .85 * math.sin(t) - .05
            x = .85 * math.cos(t); y = .85 * math.sin(t) - .05
            n = (math.cos(t + sgn * .9), math.sin(t + sgn * .9))
            a = (x + n[0] * .3, y + n[1] * .3)
            mid = ((x + a[0]) / 2, (y + a[1]) / 2)
            perp = (-(a[1] - y) * .35, (a[0] - x) * .35)
            p.poly([(x, y), (mid[0] + perp[0], mid[1] + perp[1]), a, (mid[0] - perp[0], mid[1] - perp[1])], 90, 1.0)

def medal(p, **k):
    p.poly([(-.45, -1), (-.1, -1), (.15, -.2), (-.2, -.2)], 50, 1.4)
    p.poly([(.45, -1), (.1, -1), (-.15, -.2), (.2, -.2)], 50, 1.4)
    p.circ(0, .35, .55, 2.0, fill=60); p.star(0, .35, .32, .14, 5, wu=1.2, fill=150)

def runes(p, rings=2, ticks=12, tri=True, **k):
    p.circ(0, 0, .95, 1.6); p.circ(0, 0, .78, 1.0, 180)
    for i in range(ticks):
        t = i / ticks * TAU
        p.line([(math.cos(t) * .78, math.sin(t) * .78), (math.cos(t) * (.86 if i % 3 else .95), math.sin(t) * (.86 if i % 3 else .95))], 1.0, 200)
    if rings > 2: p.circ(0, 0, .3, 1.2, 200)
    if tri:
        pts = [(math.cos(-math.pi / 2 + i * TAU / 3) * .62, math.sin(-math.pi / 2 + i * TAU / 3) * .62) for i in range(3)]
        p.poly(pts, 45, 1.4)
        pts = [(math.cos(math.pi / 2 + i * TAU / 3) * .62, math.sin(math.pi / 2 + i * TAU / 3) * .62) for i in range(3)]
        p.line(pts, 1.4, 255, True)
    p.circ(0, 0, .1, 0, fill=220)

def spiral(p, turns=2.5, **k):
    pts = [(math.cos(t) * t / (turns * TAU) * .95, math.sin(t) * t / (turns * TAU) * .95) for t in [i / 120 * turns * TAU for i in range(121)]]
    p.line(pts, 1.6)
    p.circ(0, 0, .95, .8, 120)
    for i in range(3):
        t = i * TAU / 3
        p.star(math.cos(t) * .95, math.sin(t) * .95, .12, .04, 4, wu=.8, fill=200)

def suits(p, **k):
    # 黑桃 + 方块 + 红心 + 梅花 四个小符号
    def spade(x, y, s):
        p.poly([(x, y - s), (x + s * .8, y + s * .1), (x + s * .4, y + s * .5), (x, y + s * .2), (x - s * .4, y + s * .5), (x - s * .8, y + s * .1)], 90, 1.2)
        p.line([(x, y + s * .2), (x - s * .25, y + s * .8), (x + s * .25, y + s * .8)], 1.2, close=True)
    def diamond(x, y, s): p.poly([(x, y - s), (x + s * .7, y), (x, y + s), (x - s * .7, y)], 90, 1.2)
    def heart(x, y, s):
        pts = [(x + s * 16 * math.sin(t) ** 3 / 17, y - s * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17) for t in [i / 40 * TAU for i in range(40)]]
        p.poly(pts, 90, 1.2)
    def club(x, y, s):
        for dx, dy in ((0, -.45), (-.42, .1), (.42, .1)): p.circ(x + dx * s, y + dy * s, s * .36, 1.1, fill=90)
        p.line([(x, y), (x - s * .25, y + s * .85), (x + s * .25, y + s * .85)], 1.1, close=True)
    spade(-.55, -.45, .38); heart(.55, -.45, .4); diamond(-.55, .5, .42); club(.55, .45, .4)

def fin(p, **k):
    p.poly([(-.8, .45), (-.2, -.9), (.05, -.55), (.35, .45)], 70, 1.8)
    for i in range(3):
        y = .55 + i * .16
        p.line([(-1 + j * .1, y + math.sin(j * 1.1 + i) * .05) for j in range(21)], 1.2 - i * .2, 220 - i * 50)

def tower(p, fallen=False, **k):
    pts = [(-.45, .95), (-.32, -.45), (-.48, -.45), (-.48, -.8), (-.3, -.8), (-.3, -.65), (-.1, -.65), (-.1, -.8), (.1, -.8), (.1, -.65), (.3, -.65), (.3, -.8), (.48, -.8), (.48, -.45), (.32, -.45), (.45, .95)]
    if fallen: pts = _rpts(pts, .22)
    p.poly(pts, 55, 1.8)
    p.poly(_rpts([(0, -.25), (.1, -.05), (0, .15), (-.1, -.05)], .22 if fallen else 0), 200)
    if fallen:
        for i in range(5):
            x = -.9 + i * .38
            p.poly([(x, .95), (x + .12, .78), (x + .24, .95)], 90, 1.0)
        p.line([(-.2, -.2), (.05, .2), (-.1, .45), (.15, .8)], 1.2, 220)

def surge(p, **k):
    for i in range(4):
        x0 = -.9 + i * .45
        p.line([(x0, .7), (x0 + .3, -.1), (x0 + .55, .7)], 1.6 - i * .15, 255 - i * 30)
    p.line([(-1, .85), (1, .85)], 1.0, 160)
    p.line([(-.8, -.4), (.9, -.75)], 1.8); p.poly([(.9, -.75), (.62, -.82), (.72, -.6)], 220)

def chevrons(p, n=3, **k):
    for i in range(n):
        y = -.55 + i * .42
        p.poly([(-.85, y + .3), (0, y - .2), (.85, y + .3), (.85, y + .48), (0, y), (-.85, y + .48)], 80 - i * 15, 1.4)

def pennants(p, n=3, **k):
    for i in range(n):
        x = (i - (n - 1) / 2) * .62
        p.line([(x - .22, -.95), (x - .22, .95)], 1.4)
        p.poly([(x - .22, -.9), (x + .3, -.65), (x - .22, -.4)], 80, 1.2)

def links(p, n=2, **k):
    for i in range(n):
        x = (i - (n - 1) / 2) * (1.2 / max(1, n - 1) if n > 2 else .55)
        r = .55 if n <= 2 else .34
        p.circ(x, 0, r, 1.8 if n <= 2 else 1.4, fill=30)

def chain(p, n=4, **k):
    for i in range(n):
        x = -.9 + i * (1.8 / (n - 1))
        horiz = i % 2 == 0
        rx, ry = (.3, .16) if horiz else (.3, .1)
        pts = [(x + math.cos(t) * rx, (math.sin(t) * ry) if horiz else math.sin(t) * .02) for t in [j / 32 * TAU for j in range(32)]]
        if horiz:
            p.line(pts, 1.6, 255, True)
        else:
            p.line([(x - .28, 0), (x + .28, 0)], 2.2)

def knot(p, **k):
    # 两股交缠的线（誓约 / 羁绊）
    for ph, a in ((0, 255), (math.pi, 200)):
        p.line([(-1 + j * .05, math.sin(j * .3 + ph) * .45) for j in range(41)], 1.8, a)
    p.circ(0, 0, .14, 1.4, fill=160)

def flame(p, n=1, **k):
    for i in range(n):
        x = (i - (n - 1) / 2) * .55
        s = 1 if n == 1 else .6
        pts = [(x + s * .5 * math.sin(t) * (1 - t / math.pi * .2), s * (.9 - 1.85 * (t / math.pi))) for t in [j / 30 * math.pi for j in range(31)]]
        right = [(x + s * .55 * math.sin(t / 2 * 1) * (1 - t / (2 * math.pi)), s * (.9 - 1.8 * t / (2 * math.pi))) for t in [j / 30 * TAU for j in range(31)]]
        outline = [(x, s * -.95), (x + s * .18, s * -.45), (x + s * .5, s * -.1), (x + s * .48, s * .45), (x + s * .2, s * .9), (x - s * .2, s * .9), (x - s * .48, s * .45), (x - s * .38, s * .05), (x - s * .2, s * .25), (x - s * .15, s * -.3)]
        p.poly(outline, 60, 1.6)
        p.poly([(x, s * .1), (x + s * .18, s * .45), (x + s * .1, s * .8), (x - s * .1, s * .8), (x - s * .18, s * .45)], 150, 1.0)

def leaves(p, n=3, **k):
    for i in range(n):
        t = (i - (n - 1) / 2) * .55
        pts = [(0, .9), (.28, .2), (0, -.9), (-.28, .2)]
        p.poly(_rpts(pts, t), 70, 1.4)
        p.line(_rpts([(0, .9), (0, -.6)], t), .9, 180)

def reticle(p, **k):
    p.circ(0, 0, .82, 1.6); p.circ(0, 0, .42, 1.2, 200); p.circ(0, 0, .07, 0, fill=230)
    for t in range(4):
        a = t * math.pi / 2
        p.line([(math.cos(a) * .55, math.sin(a) * .55), (math.cos(a) * 1.0, math.sin(a) * 1.0)], 1.6)

def arrow(p, n=1, **k):
    for i in range(n):
        dy = (i - (n - 1) / 2) * .4
        p.line([(-1, .55 + dy), (.75, -.55 + dy)], 1.6)
        p.poly([(.95, -.68 + dy), (.62, -.62 + dy), (.82, -.38 + dy)], 200)
        for f in (0, .14):
            p.line([(-1 + f, .55 + dy - f * .63), (-1.0 + f - .05, .3 + dy - f * .63)], 1.0)
    reticle(P(p.d, p.cx + p.r * .35, p.cy - p.r * .1, p.r * .0001, p.k))  # 占位（无可见）

def cross(p, pulse=True, **k):
    p.poly([(-.25, -.8), (.25, -.8), (.25, -.25), (.8, -.25), (.8, .25), (.25, .25), (.25, .8), (-.25, .8), (-.25, .25), (-.8, .25), (-.8, -.25), (-.25, -.25)], 55, 1.8)
    if pulse:
        p.line([(-1.1, .0), (-.4, .0), (-.25, -.45), (-.05, .5), (.12, -.2), (.25, .0), (1.1, .0)], 1.4, 230)

def staff(p, notes=3, **k):
    for i in range(5):
        y = -.4 + i * .2
        p.line([(-1, y), (1, y)], .8, 150)
    xs = [-.55 + i * (1.1 / max(1, notes - 1)) for i in range(notes)]
    for i, x in enumerate(xs):
        y = .25 - (i % 3) * .2
        p.circ(x, y, .12, 1.2, fill=220)
        p.line([(x + .11, y), (x + .11, y - .7)], 1.4)
    if notes >= 2: p.line([(xs[0] + .11, .25 - .7), (xs[-1] + .11, .25 - ((notes - 1) % 3) * .2 - .7)], 2.2)

def masks(p, **k):
    for sgn, t in ((-1, -.2), (1, .2)):
        cx = sgn * .38
        pts = _rpts([(-.42, -.5), (.42, -.5), (.4, .1), (0, .65), (-.4, .1)], t)
        p.poly([(x + cx, y) for x, y in pts], 55, 1.6)
        for ex in (-.18, .18):
            ept = _rpts([(ex, -.15)], t)[0]
            p.circ(ept[0] + cx, ept[1], .07, 0, fill=230)
        mpt = _rpts([(-.14, .22), (0, .3 if sgn < 0 else .16), (.14, .22)], t)
        p.line([(x + cx, y) for x, y in mpt], 1.1)

def snow(p, n=3, **k):
    pos = [(0, 0, .8)] if n == 1 else [(-.5, -.2, .5), (.45, .15, .42), (0, .7, .25)][:n]
    for x, y, r in pos:
        for i in range(6):
            t = i * math.pi / 3
            p.line([(x, y), (x + math.cos(t) * r, y + math.sin(t) * r)], 1.3)
            for f in (.5, .75):
                bx, by = x + math.cos(t) * r * f, y + math.sin(t) * r * f
                for s in (-1, 1):
                    p.line([(bx, by), (bx + math.cos(t + s * .7) * r * .22, by + math.sin(t + s * .7) * r * .22)], .9, 200)

def hexes(p, n=1, **k):
    def hx(x, y, r, a=255, f=50, w=1.6):
        p.poly([(x + r * math.cos(i * math.pi / 3 + math.pi / 6), y + r * math.sin(i * math.pi / 3 + math.pi / 6)) for i in range(6)], f, w, a)
    if n == 1:
        hx(0, 0, .95); hx(0, 0, .6, 200, 0, 1.0)
        for i in range(6):
            t = i * math.pi / 3 + math.pi / 6
            p.line([(0, 0), (math.cos(t) * .95, math.sin(t) * .95)], .7, 140)
        rad = [.8, .5, .9, .65, .75, .55]
        p.poly([(math.cos(i * math.pi / 3 + math.pi / 6) * rad[i], math.sin(i * math.pi / 3 + math.pi / 6) * rad[i]) for i in range(6)], 120, 1.4)
    else:
        for (x, y) in [(0, 0), (.6, .35), (-.6, .35), (0, -.7), (.6, -.35), (-.6, -.35), (0, .7)][:n]:
            hx(x, y, .34, 220, 40, 1.2)

def shears(p, **k):
    for sgn in (-1, 1):
        p.poly([(0, .1), (sgn * .12, -.2), (sgn * .55, -1.0), (sgn * .2, -.15)], 70, 1.5)
        p.circ(sgn * .42, .55, .3, 1.8, fill=30)
        p.line([(0, .1), (sgn * .25, .35)], 1.8)
    p.circ(0, .1, .06, 0, fill=230)

def prism(p, **k):
    p.poly([(0, -.85), (.75, .65), (-.75, .65)], 55, 1.8)
    p.line([(-1.1, -.05), (-.35, .0)], 1.6)
    for i in range(5):
        p.line([(.35, .0), (1.1, -.35 + i * .18)], 1.2, 255 - i * 25)

def mist(p, **k):
    for i in range(4):
        r = .25 + i * .22
        p.arc(0, 0, r, i * .9, i * .9 + 4.2, 1.6 - i * .25, 255 - i * 40)
    p.star(0, 0, .16, .05, 4, wu=1.0, fill=230)

def infinity(p, **k):
    pts = [(math.cos(t) / (1 + math.sin(t) ** 2) * .95, math.sin(t) * math.cos(t) / (1 + math.sin(t) ** 2) * 1.3) for t in [i / 80 * TAU for i in range(80)]]
    p.line(pts, 2.0, 255, True)

def penta(p, stars=False, **k):
    pts = [(math.cos(-math.pi / 2 + i * TAU / 5) * .9, math.sin(-math.pi / 2 + i * TAU / 5) * .9) for i in range(5)]
    p.poly(pts, 40, 1.6)
    p.line([pts[i * 2 % 5] for i in range(5)], 1.2, 220, True)
    if stars:
        for x, y in pts: p.star(x, y, .14, .05, 4, wu=.8, fill=220)
    p.circ(0, 0, .95, .8, 120)

def segments5(p, **k):
    for i in range(5):
        a0 = -math.pi / 2 + i * TAU / 5 + .06
        a1 = a0 + TAU / 5 - .12
        p.arc(0, 0, .85, a0, a1, 3.0 - (i % 2) * .8, 255 - (i % 2) * 50)
    p.circ(0, 0, .35, 1.4, fill=60)

def round_table(p, **k):
    p.circ(0, 0, .55, 1.8, fill=50)
    for i in range(5):
        t = -math.pi / 2 + i * TAU / 5
        x, y = math.cos(t) * .85, math.sin(t) * .85
        crown(P(p.d, p.cx + x * p.r, p.cy + y * p.r, p.r * .2, p.k), pts=3, jewels=False)

def ranks(p, rows=3, **k):
    for r in range(rows):
        n = 5 + r * 2
        for i in range(n):
            x = (i - (n - 1) / 2) * (1.8 / 8)
            y = -.55 + r * .55
            p.line([(x, y + .3), (x, y - .25)], 1.2, 255 - r * 50)
            p.poly([(x, y - .38), (x + .06, y - .25), (x - .06, y - .25)], 220 - r * 50)

def sickle(p, **k):
    p.arc(.1, -.1, .75, math.pi * .95, math.pi * 2.15, 2.2)
    p.arc(.15, -.02, .55, math.pi * 1.05, math.pi * 1.95, 1.0, 170)
    p.line([(-.62, .1), (-.9, .95)], 2.4)
    for i in range(4):
        y = .1 + i * .2
        p.poly([(.55, y), (.68, y - .15), (.8, y), (.68, y + .1)], 100, .9)
    p.line([(.68, .05), (.68, .95)], 1.0)

def book(p, **k):
    p.poly([(0, -.55), (-.9, -.75), (-.9, .65), (0, .85)], 45, 1.6)
    p.poly([(0, -.55), (.9, -.75), (.9, .65), (0, .85)], 45, 1.6)
    for i in range(4):
        y = -.4 + i * .28
        p.line([(-.75, y - .12), (-.15, y + .02)], .8, 150); p.line([(.15, y + .02), (.75, y - .12)], .8, 150)
    p.star(0, -.85, .14, .05, 4, wu=.8, fill=220)

def columns(p, n=3, **k):
    p.poly([(-1, -.65), (0, -1), (1, -.65)], 60, 1.6)
    for i in range(n):
        x = (i - (n - 1) / 2) * (1.5 / max(1, n - 1))
        p.line([(x - .12, -.55), (x - .12, .75)], 1.4); p.line([(x + .12, -.55), (x + .12, .75)], 1.4)
    p.line([(-1, -.55), (1, -.55)], 1.6); p.line([(-1, .82), (1, .82)], 2.0)

def gauntlet(p, **k):
    crossed(p)
    p.circ(0, 0, .95, 1.0, 140)


def fist(p, **k):  # 战意：三道斜擦痕 + 拳印圆
    for i in range(3):
        p.line([(-.8 + i * .3, .8), (-.1 + i * .3, -.8)], 3.0 - i * .6)
    p.circ(.45, .2, .35, 1.4, fill=40)

def moon(p, **k):
    pts = [(math.cos(t) * .8, math.sin(t) * .8) for t in [math.pi * .35 + i / 30 * math.pi * 1.3 for i in range(31)]]
    inner = [(.3 + math.cos(t) * .62, -.1 + math.sin(t) * .62) for t in [math.pi * 1.62 - i / 30 * math.pi * 1.12 for i in range(31)]]
    p.poly(pts + inner, 70, 1.6)
    for x, y, r in ((.6, -.65, .12), (.85, .1, .07), (.3, .7, .08)):
        p.star(x, y, r, r * .3, 4, wu=.8, fill=220)

def stars(p, n=5, **k):
    import random
    rnd = random.Random(n * 7 + 3)
    for i in range(n):
        x, y = rnd.uniform(-.9, .9), rnd.uniform(-.8, .8)
        r = rnd.uniform(.1, .28) if i else .4
        if i == 0: x, y = 0, 0
        p.star(x, y, r, r * .32, 4, wu=1.0, fill=200 if i else 120)

def bigstar(p, rays=True, **k):
    p.star(0, 0, .85, .34, 5, wu=1.8, fill=70)
    p.star(0, 0, .45, .18, 5, wu=0, fill=160)
    if rays:
        for i in range(10):
            t = -math.pi / 2 + i * math.pi / 5 + math.pi / 5
            p.line([(math.cos(t) * .62, math.sin(t) * .62), (math.cos(t) * (1.0 if i % 2 else .85), math.sin(t) * (1.0 if i % 2 else .85))], .9, 170)

def smoke(p, **k):
    blade(P(p.d, p.cx, p.cy, p.r * .9, p.k, rot=.5))
    for i in range(3):
        y = .3 + i * .22
        p.line([(-1 + j * .05, y + math.sin(j * .5 + i * 2) * .1) for j in range(41)], 1.0, 140 - i * 30)

def warpaint(p, **k):
    for i in range(3):
        x = -.5 + i * .5
        p.poly([(x - .12, -.9), (x + .12, -.9), (x + .05, .9), (x - .05, .9)], 120 - i * 20, 1.0)
    p.line([(-1, -.1), (1, .1)], 1.2, 160)

def ingots(p, **k):
    for (x, y) in ((-.45, .45), (.45, .45), (0, -.1)):
        p.poly([(x - .42, y + .25), (x + .42, y + .25), (x + .3, y - .2), (x - .3, y - .2)], 70, 1.5)
        p.line([(x - .22, y - .08), (x + .22, y - .08)], .8, 180)

def ledger(p, **k):
    p.poly([(-.7, -.95), (.7, -.95), (.7, .95), (-.7, .95)], 35, 1.6)
    for i in range(6):
        y = -.7 + i * .28
        p.line([(-.55, y), (.1, y)], .9, 170); p.line([(.25, y), (.55, y)], 1.4, 230)
    p.line([(.15, -.85), (.15, .85)], .8, 140)

def incline(p, **k):
    pts = [(-1, .7), (-.6, .45), (-.3, .55), (0, .1), (.3, .2), (.7, -.4), (1, -.7)]
    p.line(pts, 2.0); p.poly([(1, -.7), (.75, -.65), (.92, -.45)], 220)
    for i in range(5):
        x = -.8 + i * .4
        p.line([(x, .95), (x, .95 - (i + 1) * .2)], 3.0, 70)

def lattice(p, **k):
    for i in range(-2, 3):
        p.line([(-1, i * .4 - .5), (1, i * .4 + .5)], 1.0, 170)
        p.line([(-1, i * .4 + .5), (1, i * .4 - .5)], 1.0, 170)
    p.poly([(0, -.45), (.45, 0), (0, .45), (-.45, 0)], 110, 1.6)

def specimen(p, **k):
    p.poly([(-.85, -.75), (.85, -.75), (.85, .85), (-.85, .85)], 30, 1.4)
    for (x, y) in ((-.4, -.25), (.4, -.25), (0, .35)):
        medal(P(p.d, p.cx + x * p.r, p.cy + y * p.r, p.r * .3, p.k))

def veil(p, **k):
    eye(P(p.d, p.cx, p.cy + p.r * .1, p.r * .6, p.k))
    for i in range(5):
        x = -.9 + i * .45
        p.line([(x, -1), (x + .1, -.3), (x - .05, .4), (x + .05, 1.0)], .9, 120)

def mantle(p, **k):
    p.poly([(-.9, -.8), (.9, -.8), (.7, .9), (.25, .55), (0, .95), (-.25, .55), (-.7, .9)], 50, 1.8)
    p.line([(-.9, -.8), (-.45, -.95), (0, -.75), (.45, -.95), (.9, -.8)], 1.4)
    void(P(p.d, p.cx, p.cy + p.r * .05, p.r * .4, p.k), n=3)

def crenel(p, **k):
    tower(p, fallen=True)

def sprigs(p, **k):
    cross(P(p.d, p.cx, p.cy, p.r * .55, p.k), pulse=False)
    leaves(P(p.d, p.cx - p.r * .7, p.cy + p.r * .3, p.r * .4, p.k, rot=-.5), n=2)
    leaves(P(p.d, p.cx + p.r * .7, p.cy + p.r * .3, p.r * .4, p.k, rot=.5), n=2)

def denticle(p, **k):
    fin(p)
    for i in range(5):
        x = -.85 + i * .4
        p.poly([(x, -.98), (x + .14, -.75), (x + .28, -.98)], 140, .8)

def bastion(p, **k):
    p.poly([(-.9, .9), (-.9, -.5), (-.6, -.5), (-.6, -.75), (-.3, -.75), (-.3, -.5), (.3, -.5), (.3, -.75), (.6, -.75), (.6, -.5), (.9, -.5), (.9, .9)], 50, 1.8)
    p.arc(0, .9, .32, math.pi, TAU, 1.6)
    for y in (-.15, .3):
        p.line([(-.9, y), (.9, y)], .8, 140)

def ace(p, **k):  # 全歼：五个划掉的标记
    for i in range(5):
        x = -.84 + i * .42
        p.line([(x - .14, -.2), (x + .14, .2)], 1.8); p.line([(x - .14, .2), (x + .14, -.2)], 1.8)
    p.line([(-1, -.55), (1, -.55)], 1.0, 160); p.line([(-1, .55), (1, .55)], 1.0, 160)

def signature(p, **k):  # 看家本领：一笔签名 + 下划线星
    pts = [(-1 + j * .05, math.sin(j * .55) * .35 * (1 - j / 50) - .1 + (j / 40) * -.1) for j in range(41)]
    p.line(pts, 1.8)
    p.line([(-.8, .5), (.9, .4)], 1.2, 200)
    p.star(.9, -.55, .2, .07, 4, wu=1.0, fill=220)

def midnight(p, **k):  # 午夜之刃：十二点表盘 + 竖刃
    p.circ(0, 0, .9, 1.4)
    for i in range(12):
        t = i / 12 * TAU
        p.line([(math.cos(t) * .78, math.sin(t) * .78), (math.cos(t) * .9, math.sin(t) * .9)], 1.0 if i else 2.2, 200)
    blade(P(p.d, p.cx, p.cy, p.r * .85, p.k))

def twinflame(p, **k):  # 灵魂羁绊：两团魂火相依
    flame(P(p.d, p.cx - p.r * .3, p.cy, p.r * .7, p.k, rot=-.18))
    flame(P(p.d, p.cx + p.r * .3, p.cy, p.r * .7, p.k, rot=.18))

def undying(p, **k):  # 不灭：裂开但未碎的圆盾 + 中间一线光
    p.circ(0, 0, .88, 2.0, fill=45)
    p.line([(0, -.88), (.1, -.4), (-.08, 0), (.12, .45), (0, .88)], 1.4, 230)
    p.circ(0, 0, .55, .9, 150)

def blade(p, n=1, spread=.5, **k):
    if n == 1:
        pts = [(0, -1), (.09, -.78), (.09, .42), (-.09, .42), (-.09, -.78)]
        p.poly(pts, 60, 1.4); p.line([(-.32, .42), (.32, .42)], 1.8); p.line([(0, .42), (0, .78)], 2.0)
        p.circ(0, .86, .07, 1.4, fill=120); p.line([(0, -.74), (0, .32)], .7, 160)
    else:
        _fan(p, n, spread, True)


def dragon(p, **k):
    p.poly([(-.95, 0), (0, -.62), (.95, 0), (0, .62)], 45, 1.8)
    p.poly([(0, -.5), (.13, 0), (0, .5), (-.13, 0)], 210)
    for sgn in (-1, 1):
        p.line([(sgn * .35, -.4), (sgn * .55, -.95), (sgn * .6, -.6)], 1.6)
        p.line([(sgn * .7, .25), (sgn * 1.0, .55)], 1.2, 180)

def shield_heart(p, **k):
    pts = [(math.sin(t) ** 3 * .9, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17 * .9 - .05) for t in [i / 60 * TAU for i in range(60)]]
    p.poly(pts, 55, 2.0)
    p.line([(x * .7, y * .7 - .03) for x, y in pts], 1.0, 170, True)

def laurel_star(p, **k):
    laurel(p); p.star(0, -.1, .38, .15, 5, wu=1.3, fill=140)


def _fan(p, n, spread, guard):
    pv = (0, .78)
    for i in range(n):
        t = 0 if n == 1 else (i / (n - 1) - .5) * spread * 2
        pts = [(0, -1.0), (.065, -.84), (.05, .55), (-.05, .55), (-.065, -.84)]
        q = [(x - pv[0], y - pv[1]) for x, y in pts]
        q = [(x + pv[0], y + pv[1]) for x, y in _rpts(q, t)]
        p.poly(q, 70, 1.2)
    if guard: p.arc(pv[0], pv[1] + .05, .3, math.pi * 1.05, math.pi * 1.95, 1.8)
    p.circ(pv[0], pv[1] + .12, .09, 1.2, fill=200)

def encircle(p, n=8, **k):  # 合围：一圈向内的箭头围住中心
    p.circ(0, 0, .16, 1.4, fill=200)
    for i in range(n):
        t = i / n * TAU
        x0, y0, x1, y1 = math.cos(t) * .95, math.sin(t) * .95, math.cos(t) * .45, math.sin(t) * .45
        p.line([(x0, y0), (x1, y1)], 1.4)
        a = t + math.pi
        p.poly([(x1 + math.cos(a) * .12, y1 + math.sin(a) * .12), (x1 + math.cos(a + 2.4) * .14, y1 + math.sin(a + 2.4) * .14), (x1 + math.cos(a - 2.4) * .14, y1 + math.sin(a - 2.4) * .14)], 220)
    p.circ(0, 0, .95, .8, 120)

def soul_scales(p, **k):  # 龙魂之主：龙鳞底 + 竖瞳
    scales(P(p.d, p.cx, p.cy + p.r * .25, p.r * .95, p.k), rows=3)
    p.poly([(-.7, -.55), (0, -.95), (.7, -.55), (0, -.15)], 60, 1.6)
    p.poly([(0, -.88), (.09, -.55), (0, -.22), (-.09, -.55)], 220)

def void_crown(p, **k):  # 虚空之冠
    void(P(p.d, p.cx, p.cy + p.r * .3, p.r * .7, p.k), n=7)
    crown(P(p.d, p.cx, p.cy - p.r * .62, p.r * .38, p.k), pts=5, jewels=False)

def mend(p, **k):  # 圣愈：十字 + 环绕的生命线
    cross(P(p.d, p.cx, p.cy, p.r * .6, p.k), pulse=False)
    for i in range(2):
        p.arc(0, 0, .85 + i * .12, -math.pi * .9 + i, math.pi * .1 + i, 1.4 - i * .4, 230 - i * 60)
    leaves(P(p.d, p.cx, p.cy + p.r * .78, p.r * .3, p.k, rot=math.pi / 2), n=3)

DRAW = {k: v for k, v in globals().items() if callable(v) and not k.startswith("_") and k != "P"}


# ---------------------------------------------------------------- 矢量出口
class SvgDraw:
    """只实现纹章用到的 ImageDraw 子集（line / ellipse / polygon），把图元记下来，再序列化成 SVG。"""
    vector = True

    def __init__(self):
        self.ops = []

    def line(self, xy, fill=255, width=1, joint=None):
        self.ops.append(("line", [tuple(p) for p in xy], fill, width))

    def ellipse(self, box, fill=255):
        (x0, y0, x1, y1) = box
        self.ops.append(("dot", ((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2), fill, 0))

    def polygon(self, xy, fill=255):
        self.ops.append(("poly", [tuple(p) for p in xy], fill, 0))

    def ring(self, cx, cy, r, fill, width, a):
        if fill:
            self.ops.append(("dot", (cx, cy, r), fill, 0))
        if width:
            self.ops.append(("ring", (cx, cy, r), a, width))


def _f(v: float) -> str:
    s = f"{round(v, 6):.1f}".rstrip("0").rstrip(".")      # 先收掉末位误差：各平台 libm 差 1 ulp 也不改 JS
    return "0" if s in ("-0", "") else s


def _path(pts, close=False) -> str:
    d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in pts)
    return d + ("Z" if close else "")


def svg(kind: str, params: dict | None = None, small: bool = False) -> str:
    """纹章的 SVG（viewBox 0 0 96 96，currentColor 着色）。small=True：≤24px 用的简化版，
    去掉细线（线宽 < 1u 且不透明度 < 200 的装饰线），其余线加粗 1.4 倍，小图上不糊。"""
    if kind == "path":                                    # 剪影冲章：大小两款同一条路径（本身就按 24px 的粗细画）
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
                f'<path d="{charge_d(params)}" fill="currentColor" fill-rule="evenodd"/></svg>')
    d = SvgDraw()
    DRAW[kind](P(d, 48, 48, 44, 1), **(params or {}))
    out = []
    for op, geo, a, w in d.ops:
        if small and op in ("line", "ring") and w < 1.0 and a < 200:
            continue
        op_a = _f(a / 255)
        oa = "" if a >= 255 else f' opacity="{op_a}"'
        if op == "line":
            sw = _f(w * (1.4 if small else 1))
            out.append(f'<path d="{_path(geo)}" fill="none" stroke-width="{sw}"{oa}/>')
        elif op == "ring":
            x, y, r = geo
            sw = _f(w * (1.4 if small else 1))
            out.append(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="{_f(r)}" fill="none" stroke-width="{sw}"{oa}/>')
        elif op == "dot":
            x, y, r = geo
            if small and a < 200 and r < .5:
                continue
            out.append(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="{_f(r * (1.4 if small else 1))}" stroke="none"{oa}/>')
        else:
            out.append(f'<path d="{_path(geo, True)}" stroke="none"{oa}/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96"><g fill="currentColor" stroke="currentColor" '
            'stroke-linecap="round" stroke-linejoin="round">' + "".join(out) + "</g></svg>")


def render(kind: str, params: dict | None, size: int, ss: int = 4):
    """位图出口：size×size 的 L 遮罩（纹章居中，半径 = size × 44/96），ss 倍超采样。"""
    from PIL import Image, ImageDraw
    if kind == "path":
        return _path_mask(charge_d(params), size, size / 96, ss=ss).resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size * ss, size * ss), 0)
    DRAW[kind](P(ImageDraw.Draw(m), size / 2, size / 2, size * 44 / 96, ss), **(params or {}))
    return m.resize((size, size), Image.LANCZOS)


# ---------------------------------------------------------------- 剪影冲章（kind "path"）+ 通用容器 frame()（icon-pilot SPEC v0.3 §1 / §2 / §6）
# 冲章是 96 网格里的实心多边形（evenodd，镂空 ≤ 2），由 icon-pilot 管线统一到同一粗细（24px 下最小笔画 ≥ 6u、最小镂空 ≥ 4u）。
# params = {"src": "seam:<名字>" | "gi:<game-icons 名字>"}；路径数据按许可分两份存（自绘 / game-icons CC BY 3.0 派生）：
#   seamstress/ui/assets/charges/seam.json、seamstress/ui/assets/charges/gi.json，{src: {"d": ..., ...}}。
_CHARGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "assets", "charges")
_CHARGES: dict | None = None


def charges() -> dict:
    """src → {"d", "author", "license", ...}（两份文件合并，按需读一次）。"""
    global _CHARGES
    if _CHARGES is None:
        out = {}
        for fn in ("seam.json", "gi.json"):
            p = os.path.join(_CHARGE_DIR, fn)
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    out.update(json.load(f)["charges"])
        _CHARGES = out
    return _CHARGES


def charge_d(params: dict) -> str:
    return charges()[params["src"]]["d"]


def _subpaths(d: str) -> list[list[tuple[float, float]]]:
    """只认我们自己写出的 "Mx yLx y…Z" 多边形路径。"""
    out = []
    for sub in re.findall(r"M([^Z]*)Z", d):
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", sub)]
        out.append(list(zip(nums[0::2], nums[1::2])))
    return out


KINDS = set(DRAW) | {"path"}

# 黑铁 T3 容器：方形，右上切一个角，哑光钢边，平涂（SPEC §1）。铂金 / 钻石 / 宗师的容器等各自那一批再加。
T3_OUTER = ((8, 8), (72, 8), (88, 24), (88, 88), (8, 88))
T3_INNER = ((13, 13), (70, 13), (83, 26), (83, 83), (13, 83))
IRON = "#5A606B"
# 珐琅底色 / 冲章色：家族色相锚点（OKLCH）+ 每个称号在本家族里 ±10° 均匀铺开（按 fame_catalog 目录顺序）。
# enamel L .44 C .11 / ink L .95 C .035（SPEC §3.2）。三色 token 正式落在 title_visual.colors() 之后改读那里。
HUE = {"blade": 25, "epic": 55, "fortune": 92, "stitch": 140, "ward": 190, "rally": 250, "arcane": 300, "bond": 350,
       "hallowed": 230, "weave": 70}
ENAMEL, INK = (.44, .11), (.95, .035)


def oklch(L: float, C: float, h: float) -> str:
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_, m_, s_ = L + .3963377774 * a + .2158037573 * b, L - .1055613458 * a - .0638541728 * b, L - .0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    lin = (4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s,
           -.0041960863 * l - .7034186147 * m + 1.7076147010 * s)

    def enc(v):
        v = min(1.0, max(0.0, v))
        return round(255 * (12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055))
    return "#%02X%02X%02X" % tuple(enc(v) for v in lin)


def title_hue(title_id: str) -> float:
    from . import fame_catalog as F, title_visual as V
    fam = V.TITLES[title_id].family
    ids = [t for t in F.IDS if V.TITLES[t].family == fam]
    n, i = len(ids), ids.index(title_id)
    return HUE[fam] + (0 if n == 1 else -10 + 20 * i / (n - 1))


def frame_colors(title_id: str) -> dict:
    h = title_hue(title_id)
    return {"rim": IRON, "enamel": oklch(*ENAMEL, h), "ink": oklch(*INK, h)}


def _charge_tf(px: int) -> tuple[float, float]:
    """冲章缩放和中心 y：≤ 28px 放大到压边（~95%），40 / 48 ~80%，≥ 64 留出边。"""
    if px <= 28:
        return 1.08, 48.0
    if px < 64:
        return .98, 48.0
    return .90, 46.0


def _poly(pts) -> str:
    return "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in pts) + "Z"


def frame(tier: str, family: str, title_id: str, px: int, src: dict | None = None) -> str:
    """整枚徽章的 SVG（容器 + 珐琅底 + 冲章），颜色已算好。目前只有黑铁 T3。
    src 缺省 = title_visual 里这个称号的冲章（必须是 kind "path"）。"""
    if tier != "T3":
        raise NotImplementedError(f"{tier} 容器还没定稿（SPEC §1，按批次铺开）")
    if src is None:
        from . import title_visual as V
        kind, src = V.TITLES[title_id].emblem
        assert kind == "path", title_id
    c = frame_colors(title_id)
    field = (f'<path d="{_poly(T3_OUTER)}" fill="{c["enamel"]}" transform="translate(48 48) scale(.9) translate(-48 -48)"/>'
             if px <= 28 else f'<path d="{_poly(T3_INNER)}" fill="{c["enamel"]}"/>')
    sc, cy = _charge_tf(px)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" viewBox="-4 -4 104 104">'
            f'<path d="{_poly(T3_OUTER)}" fill="{c["rim"]}"/>{field}'
            f'<path d="{charge_d(src)}" fill="{c["ink"]}" fill-rule="evenodd" '
            f'transform="translate(48 {_f(cy)}) scale({_f(sc)}) translate(-48 -48)"/></svg>')


def _path_mask(d: str, size: int, k: float, ox: float = 0, oy: float = 0, sc: float = 1, cy: float = 48, ss: int = 4):
    """把剪影路径栅格化成 L 遮罩（evenodd：逐个子路径异或）。坐标：96 网格 → 像素 = ((x-48)*sc+48+ox)*k。"""
    from PIL import Image, ImageChops, ImageDraw
    big = size * ss
    m = Image.new("L", (big, big), 0)
    for pts in _subpaths(d):
        one = Image.new("L", (big, big), 0)
        ImageDraw.Draw(one).polygon([(((x - 48) * sc + 48 + ox) * k * ss, ((y - 48) * sc + cy + oy) * k * ss) for x, y in pts], fill=255)
        m = ImageChops.logical_xor(m.convert("1"), one.convert("1")).convert("L")
    return m


def badge(title_id: str, px: int, ss: int = 4):
    """frame() 的 Pillow 出口：px×px RGBA，和 SVG 同一套几何、同一组颜色（战报用）。"""
    from PIL import Image, ImageDraw
    from . import title_visual as V
    r = V.TITLES[title_id]
    if r.tier != "T3" or r.emblem[0] != "path":
        raise NotImplementedError(title_id)
    c = frame_colors(title_id)
    k = px / 104                                      # viewBox -4 -4 104 104
    big = px * ss
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tr = lambda pts, s=1.0: [(((x - 48) * s + 48 + 4) * k * ss, ((y - 48) * s + 48 + 4) * k * ss) for x, y in pts]
    d.polygon(tr(T3_OUTER), fill=c["rim"])
    d.polygon(tr(T3_OUTER, .9) if px <= 28 else tr(T3_INNER), fill=c["enamel"])
    sc, cy = _charge_tf(px)
    mask = _path_mask(charge_d(r.emblem[1]), px, k, ox=4, oy=4, sc=sc, cy=cy, ss=ss)
    ink = Image.new("RGBA", (big, big), c["ink"])
    im.paste(ink, (0, 0), mask)
    return im.resize((px, px), Image.LANCZOS)
