"""Seamstress 自绘的纹章字形（gate U1 Improver §1 A / B 替换表；LicenseRef-Seamstress-Original）。

每个字形是 viewBox 0 0 512 512 的 SVG 片段，黑色 = 布片，白色 = 挖空（交叉处的"压线"、孔）。
线一律 52 宽（= 徽章 viewBox 96 下的 3.05，见 SKILL §5 纹章处理规则），圆头圆角；最小孔 / 间隙 ≥ 41（2.4）。
母题只用 Improver 允许表：针、线、线轴、剪刀、顶针、大头针、针插、纽扣、缎带、蕾丝、补丁、雾、花、茶杯……
这些片段只是 tools/gen_hof_icons.py 的输入：生成器把它们和保留的 game-icons 字形走同一条管线（栅格化 → 开 / 闭运算 → 描摹）。
"""
from __future__ import annotations

W = 52                      # 线宽（512 坐标）
INK, PAPER = "#000", "#fff"


def ln(d, w=W, c=INK, extra=""):
    return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"{extra}/>'


def fill(d, c=INK):
    return f'<path d="{d}" fill="{c}"/>'


def circ(x, y, r, c=INK):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>'


def ring(x, y, r, w=W, c=INK):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="{c}" stroke-width="{w}"/>'


def g(body, t=""):
    return f'<g transform="{t}">{body}</g>' if t else body


def gap(d, w=W + 44):
    """压线：先画一道纸色宽线，再画墨线，读成"从下面穿过"。"""
    return ln(d, w, PAPER)


# ---------- 部件 ----------
def needle(x0, y0, x1, y1, head=46, eye=True):
    """针：从针尖 (x0,y0) 到针鼻 (x1,y1)，针鼻宽 head，针眼挖空。"""
    import math
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    h = head / 2
    p = lambda a, b: f"{x0 + ux * a + nx * b:.0f} {y0 + uy * a + ny * b:.0f}"
    d = (f"M{p(0, 0)}L{p(L * .55, h * .78)}L{p(L - h, h)}A{h:.0f} {h:.0f} 0 0 0 {p(L - h, -h)}L{p(L * .55, -h * .78)}Z")
    s = fill(d)
    if eye:
        ex, ey = x0 + ux * (L - h * 2.3), y0 + uy * (L - h * 2.3)
        ang = math.degrees(math.atan2(uy, ux))
        s += f'<ellipse cx="{ex:.0f}" cy="{ey:.0f}" rx="{h * 1.25:.0f}" ry="{max(h * .45, 10):.0f}" transform="rotate({ang:.0f} {ex:.0f} {ey:.0f})" fill="{PAPER}"/>'
    return s


def pin(x0, y0, x1, y1, r=40, w=30):
    """珠头大头针：针身 (x0,y0)→(x1,y1)，珠头在 (x1,y1)。"""
    return ln(f"M{x0} {y0}L{x1} {y1}", w) + circ(x1, y1, r)


def spool(cx, cy, s=1.0, wraps=True):
    """线轴：上下两片轴盘 + 绕满线的芯（线 = 纸色细缝隔开的几道）。"""
    w, h = 150 * s, 220 * s
    f = lambda x, y, ww, hh, rr: f'<rect x="{cx + x:.0f}" y="{cy + y:.0f}" width="{ww:.0f}" height="{hh:.0f}" rx="{rr:.0f}" fill="{INK}"/>'
    out = f(-w / 2 - 18 * s, -h / 2, w + 36 * s, 46 * s, 20 * s) + f(-w / 2 - 18 * s, h / 2 - 46 * s, w + 36 * s, 46 * s, 20 * s)
    out += f(-w / 2 + 12 * s, -h / 2 + 46 * s, w - 24 * s, h - 92 * s, 6)
    if wraps:
        for k in (-1, 1):
            y = cy + k * 30 * s
            out += ln(f"M{cx - w / 2 + 30 * s:.0f} {y - 10 * s:.0f}L{cx + w / 2 - 30 * s:.0f} {y + 10 * s:.0f}", 12 * s, PAPER)
    return out


def shears(open_deg=24, cx=256, cy=256, s=1.0, rot=0, hs=0):
    """剪刀（圣洁剪的简化剪影）：两片长刃 + 铆钉 + 一圆一长两个把手环。open_deg = 张角；
    hs = 把手环向两侧分开的距离（合拢的剪刀刃贴在一起，把手仍分开，否则两个环叠成一团读不出剪刀）。"""
    a = open_deg / 2

    def half(sign):
        blade = "M0 -22L250 -6Q262 0 250 6L0 22Z"
        hy = sign * hs
        handle = ring(-120, hy, 54, 40) if sign > 0 else f'<ellipse cx="-128" cy="{hy}" rx="70" ry="46" fill="none" stroke="{INK}" stroke-width="40"/>'
        neck = ln(f"M{-70 if not hs else -84} {hy * .8:.0f}L0 0", 44)
        return f'<g transform="rotate({sign * a})">{fill(blade)}{neck}{handle}</g>'
    body = half(1) + half(-1) + circ(0, 0, 22, PAPER) + circ(0, 0, 12)
    return f'<g transform="translate({cx} {cy}) rotate({rot}) scale({s})">{body}</g>'


def heart(cx, cy, s=1.0):
    return f'<path transform="translate({cx} {cy}) scale({s})" d="M0 150C-40 110 -190 30 -190 -60C-190 -140 -100 -180 0 -100C100 -180 190 -140 190 -60C190 30 40 110 0 150Z" fill="{INK}"/>'


def sparkle(x, y, r):
    return fill(f"M{x} {y - r}Q{x + r * .18} {y - r * .18} {x + r} {y}Q{x + r * .18} {y + r * .18} {x} {y + r}"
                f"Q{x - r * .18} {y + r * .18} {x - r} {y}Q{x - r * .18} {y - r * .18} {x} {y - r}Z")


# ---------- 36 个替换字形（键 → 名字见 SEAM_KEYS） ----------
def _pin_crown(rows=1):
    """珠头针排成的冠：一条缝了平针的冠带 + 呈扇形插着的珠头针（双层 = 前排 5 枚 + 后排 4 枚更高的）。"""
    import math
    s = '<path d="M70 392Q256 330 442 392L428 452Q256 400 84 452Z" fill="#000"/>' + ln("M108 410Q256 364 404 410", 26, PAPER, ' stroke-dasharray="34 40"')
    def fan(angles, length, r, w, y0=380):
        out = ""
        for a in angles:
            x1 = 256 + length * math.sin(math.radians(a)); y1 = y0 - length * math.cos(math.radians(a))
            out += pin(256 + (y0 - 330) * math.tan(math.radians(a)) * 2.2, y0, round(x1), round(y1), r, w)
        return out
    if rows == 1:
        s += fan((-44, -22, 0, 22, 44), 300, 48, 44)
    else:
        s += fan((-33, -11, 11, 33), 330, 40, 38) + fan((-48, -24, 0, 24, 48), 220, 44, 40)
    return s

SEAM = {
    "seam-pin-crown": _pin_crown(1),
    "seam-pin-crown-double": _pin_crown(2),
    "seam-thread-broken": ln("M36 330C80 250 140 400 196 300", 56) + ln("M196 300L210 236M196 300L248 272M196 300L238 340", 28)
    + ln("M476 190C432 270 372 120 316 220", 56) + ln("M316 220L302 284M316 220L264 248M316 220L274 180", 28),
    "seam-covered-basket": ln("M156 168C156 70 356 70 356 168", 40)
    + fill("M92 236H420L392 440Q388 456 372 456H140Q124 456 120 440Z")
    + ln("M136 300H376M140 360H372M146 418H366", 16, PAPER)
    + fill("M70 176H442Q456 176 452 190L440 236Q416 270 384 236Q352 270 320 236Q288 270 256 236Q224 270 192 236Q160 270 128 236Q96 270 72 236L60 190Q56 176 70 176Z")
    + ln("M100 208H412", 10, PAPER, ' stroke-dasharray="18 16"'),
    "seam-thread-rewind": spool(352, 260, 1.0) + ln("M262 210C150 160 66 230 86 330C108 438 260 428 258 336C256 270 176 262 160 316", 40)
    + fill("M226 168L300 204L232 258Z"),
    "seam-mist-veil": ln("M70 170C150 120 210 220 290 170S410 130 442 170", 46) + ln("M110 262C190 212 250 312 330 262S430 228 452 256", 46)
    + ln("M150 354C220 310 280 394 350 352", 46) + sparkle(110, 420, 46) + sparkle(420, 380, 36),
    "seam-pincushion-full": f'<ellipse cx="256" cy="340" rx="196" ry="124" fill="#000"/>'
    + ln("M256 230C226 300 226 390 256 456M150 246C120 300 128 400 168 446M362 246C392 300 384 400 344 446", 16, PAPER)
    + fill("M256 226C230 196 206 196 196 216C222 214 236 222 256 238C276 222 290 214 316 216C306 196 282 196 256 226Z")
    + pin(160, 260, 98, 120, 38, 26) + pin(256, 228, 256, 78, 38, 26) + pin(352, 260, 414, 120, 38, 26) + pin(206, 236, 176, 150, 30, 22)
    + pin(306, 236, 336, 150, 30, 22),
    "seam-knotted-threads": ln("M40 380C140 380 170 320 186 262", 40) + ring(256, 214, 84, 40)
    + gap("M186 262C214 318 298 318 326 262", 84) + ln("M186 262C214 318 298 318 326 262", 40) + ln("M326 262C342 320 372 380 472 380", 40)
    + gap("M40 452C150 452 200 360 256 330C312 360 362 452 472 452", 84) + ln("M40 452C150 452 200 360 256 330C312 360 362 452 472 452", 40),
    "seam-thread-sucked": needle(436, 76, 156, 356, 66) + ln("M60 460C120 470 120 380 170 380C210 380 196 342 182 348", 44)
    + ln("M290 430H370M330 480H410", 36),
    "seam-holed-pocket": fill("M112 70H400V286C400 372 334 410 256 410C178 410 112 372 112 286Z")
    + ln("M150 110H362V282C362 340 316 372 256 372C196 372 150 340 150 282Z", 12, PAPER, ' stroke-dasharray="22 18"')
    + fill("M112 70H400V150Q256 196 112 150Z", PAPER) + ln("M112 70H400V150Q256 196 112 150Z", 30)
    + fill("M216 330Q256 300 300 334Q286 378 256 372Q226 380 216 330Z", PAPER)
    + circ(262, 456, 38) + circ(250, 456, 9, PAPER) + circ(276, 456, 9, PAPER),
    "seam-first-stitch": '<rect x="36" y="340" width="440" height="84" rx="20" fill="#000"/>'
    + ln("M156 382H250", 32, PAPER) + circ(104, 382, 40, PAPER) + circ(104, 382, 16)
    + ln("M250 382C262 250 330 210 380 170", 44) + needle(318, 392, 460, 60, 80),
    "seam-yarn-tangle": ''.join(gap(d, 96) + ln(d, 46) for d in (
        "M120 250C120 120 330 90 390 200S300 430 190 380S170 180 300 170",
        "M300 170C400 170 430 330 330 380S110 360 110 270",
        "M110 270C110 200 200 140 260 220S330 360 250 400",
        "M250 400C220 430 160 460 80 446")),
    "seam-scissors-thread": shears(30, 190, 210, .95, 18) + ln("M330 330H468", 34) + ln("M44 330H120", 34) + ln("M380 300L404 270M410 300L446 280", 18),
    "seam-scissors-open": shears(46, 230, 256, 1.05, -14),
    "seam-pin-center": circ(256, 300, 172) + ''.join(ln(f"M256 300L{256 + 172 * c:.0f} {300 + 172 * s:.0f}", 16, PAPER) for c, s in (
        (1, 0), (.5, .866), (-.5, .866), (-1, 0), (-.5, -.866), (.5, -.866))) + circ(256, 300, 62, PAPER)
    + pin(256, 300, 256, 78, 48, 34),
    "seam-needle-through": needle(60, 456, 452, 60, 64)
    + '<path d="M80 190Q170 160 256 190T432 190V330Q342 360 256 330T80 330Z" fill="#000" stroke="#fff" stroke-width="40" stroke-linejoin="round"/>'
    + ln("M104 222Q176 198 256 222T408 222", 12, PAPER, ' stroke-dasharray="20 16"'),
    "seam-burst-seam": circ(256, 286, 176)                               # 一块圆布片从中间崩开：锯齿裂口 + 两根卷曲的线头 + 布边平针
    + ln("M262 96L226 170L286 226L222 290L284 350L232 420L262 476", 56, PAPER)
    + ln("M96 300C150 380 200 420 236 432", 14, PAPER, ' stroke-dasharray="18 14"')
    + ln("M244 112C226 70 270 60 250 22", 24) + ln("M282 120C318 92 300 60 340 44", 24),
    "seam-button-eye": fill("M40 256Q256 60 472 256Q256 452 40 256Z") + fill("M98 256Q256 112 414 256Q256 400 98 256Z", PAPER)
    + circ(256, 256, 104) + circ(228, 256, 22, PAPER) + circ(284, 256, 22, PAPER)
    + ln("M150 118L120 64M256 92V36M362 118L392 64", 44),
    "seam-hooked-spool": spool(176, 300, .9) + ln("M246 240C330 210 360 150 344 112", 34) + ln("M420 470L372 140", 40)
    + ln("M372 140C364 84 300 82 310 132", 40),
    "seam-cut-ribbon": fill("M40 300L66 260L40 220H220L236 300Z") + fill("M40 300H236L220 340H40L66 300Z")
    + f'<g transform="rotate(-24 330 260)">{fill("M276 220H470L444 260L470 300H276Z")}</g>'
    + ln("M244 204L260 330", 14, extra=' stroke-dasharray="18 18"'),
    "seam-lace-mask": fill("M40 196Q140 130 256 196Q372 130 472 196Q470 300 372 316Q300 320 256 268Q212 320 140 316Q42 300 40 196Z")
    + f'<ellipse cx="160" cy="230" rx="54" ry="34" fill="{PAPER}"/><ellipse cx="352" cy="230" rx="54" ry="34" fill="{PAPER}"/>'
    + ''.join(circ(x, 330 - abs(256 - x) * .12, 22) for x in range(96, 440, 40))
    + ln("M40 196C18 220 10 260 28 300M472 196C494 220 502 260 484 300", 24),
    "seam-teacup": fill("M100 200H384V270C384 350 330 392 242 392C154 392 100 350 100 270Z") + ring(398, 268, 46, 32)
    + f'<ellipse cx="242" cy="420" rx="196" ry="34" fill="#000"/>' + ln("M120 232H364", 12, PAPER, ' stroke-dasharray="20 16"')
    + ln("M190 150C160 120 220 96 190 60M282 150C252 120 312 96 282 60", 26),
    "seam-button-jar": ln("M126 120H386V420Q386 460 346 460H166Q126 460 126 420Z", 38)
    + '<rect x="110" y="54" width="292" height="62" rx="18" fill="#000"/>'
    + ''.join(circ(x, y, r) + circ(x - r * .3, y, r * .2, PAPER) + circ(x + r * .3, y, r * .2, PAPER)
              for x, y, r in ((200, 390, 46), (300, 384, 48), (250, 300, 46), (190, 228, 34), (310, 236, 40))),
    "seam-pinned-pennant": fill("M118 120L446 200L118 310Z") + ln("M170 172L330 204L170 250", 28, PAPER)
    + ln("M118 100V470", 48) + pin(150, 150, 70, 56, 48, 40),
    "seam-poking-pin": pin(326, 330, 86, 90, 62, 40) + circ(372, 380, 86) + circ(346, 372, 14, PAPER) + circ(398, 388, 14, PAPER)
    + ln("M276 434L242 466M440 268L470 236M468 368H500", 24),
    "seam-mist-halo": f'<ellipse cx="256" cy="230" rx="196" ry="86" fill="none" stroke="#000" stroke-width="52"/>'
    + sparkle(256, 410, 70) + sparkle(110, 380, 40) + sparkle(404, 380, 40) + sparkle(256, 76, 34),
    "seam-long-needle": needle(60, 452, 452, 60, 80) + ln("M420 92C476 150 456 250 400 300", 44),
    "seam-scissors-closed": shears(3, 250, 262, 1.0, -40, hs=62),
    "seam-yarn-loose": circ(220, 236, 168) + ln("M100 180C170 150 230 200 300 120M90 260C190 220 300 290 380 200M120 340C200 300 290 360 360 300",
                                                   16, PAPER) + ln("M330 360C360 420 420 380 460 456", 34),
    "seam-thread-star": circ(256, 256, 58) + ''.join(
        ln(f"M{256 + 108 * c:.0f} {256 + 108 * s:.0f}L{256 + (210 if i % 2 == 0 else 160) * c:.0f} {256 + (210 if i % 2 == 0 else 160) * s:.0f}", 40)
        for i, (c, s) in enumerate([(__import__('math').cos(k * 3.14159 / 4), __import__('math').sin(k * 3.14159 / 4)) for k in range(8)])),
    "seam-ribbon-rosette": fill("M176 300L120 476L176 440L206 490L246 330Z") + fill("M336 300L392 476L336 440L306 490L266 330Z")
    + f'<g>{"".join(circ(256 + 150 * __import__("math").cos(k * 3.14159 / 6), 210 + 150 * __import__("math").sin(k * 3.14159 / 6), 44) for k in range(12))}</g>'
    + circ(256, 210, 156) + ring(256, 210, 96, 14, PAPER) + circ(256, 210, 54, PAPER),
    "seam-patched-heart": heart(256, 270, 1.1) + '<rect x="196" y="150" width="150" height="150" rx="18" fill="#fff" transform="rotate(12 271 225)"/>'
    + '<rect x="220" y="174" width="102" height="102" rx="8" fill="#000" transform="rotate(12 271 225)"/>',
    "seam-leaping-doll": circ(300, 104, 66) + fill("M240 190Q300 170 352 196L330 330Q296 350 262 330Z")
    + ln("M250 214L120 150M340 214L450 130", 50) + ln("M270 324L170 450M320 330L420 420", 52)
    + ln("M262 250L344 262", 12, PAPER, ' stroke-dasharray="16 14"'),
}
# 被收走的线：三个变体按线轴大小区分（Improver A："三者再用大小或颜色区分"）
for nm, s in (("seam-taken-thread-l", 1.0), ("seam-taken-thread-m", .84), ("seam-taken-thread-s", .68)):
    SEAM[nm] = (spool(370, 256, s) + ln(f"M{370 - 75 * s:.0f} 256C250 256 220 330 160 330", 40) + ln("M40 330H96", 40)
                + ln("M114 280L134 372M150 280L130 372", 26))      # U4：线 32 → 40、剪口 14 → 26（-s ≥ 1.5）

# ---------- U4-icons：补齐 608 个族的自绘字形（gate U4 PM 裁定 1；线 ≥ 40、孔 / 间隙 ≥ 30，-s 最小特征 ≥ 1.5） ----------
def _figure(x, y, s, halo=True):
    """一个人：头 + 肩（组排人数系）。halo = 先垫一圈纸色，压在后排的人上面。"""
    head = f'<circle cx="{x:.0f}" cy="{y - 64 * s:.0f}" r="{44 * s:.0f}"/>'
    body = f'<path d="M{x - 84 * s:.0f} {y + 92 * s:.0f}Q{x - 84 * s:.0f} {y:.0f} {x:.0f} {y:.0f}Q{x + 84 * s:.0f} {y:.0f} {x + 84 * s:.0f} {y + 92 * s:.0f}Z"/>'
    out = f'<g fill="{PAPER}" stroke="{PAPER}" stroke-width="{60 * s:.0f}" stroke-linejoin="round">{head}{body}</g>' if halo else ""
    return out + f'<g fill="{INK}">{head}{body}</g>'


def _heads(n):
    """n 个人（2–5）：后排抬高，前排压在上面；从后往前画。"""
    rows = {2: ([], [(164, 1.15), (348, 1.15)]),
            3: ([(256, 1.0)], [(132, 1.0), (380, 1.0)]),
            4: ([(172, .92), (340, .92)], [(88, .92), (424, .92)]),
            5: ([(150, .82), (362, .82)], [(70, .82), (256, .82), (442, .82)])}[n]
    back, front = rows
    out = "".join(_figure(x, 236, s) for x, s in back)
    return out + "".join(_figure(x, 330 if back else 300, s) for x, s in front)


for _n in (2, 3, 4, 5):
    SEAM[f"seam-heads-{_n}"] = _heads(_n)

# 位置布样（role_* / rp_* / fr_*lane）：一块缝了粗边的方布 = 地图（四边 = 上 / 下路，对角线 = 中路），
# 实心针头标出位置；辅助 = 心形针头，赢 = 星形针头。针头四周垫纸色晕边，压在边框 / 中路上读成"钉在那儿"。
_LANE_POS = {"top": (112, 112), "jungle": (168, 300), "middle": (256, 256), "bottom": (400, 300), "utility": (300, 400)}


def _marker(x, y, win=False, heart_=False):
    if win:
        r, k = 82, .36
        d = (f"M{x} {y - r}Q{x + r * k:.0f} {y - r * k:.0f} {x + r} {y}Q{x + r * k:.0f} {y + r * k:.0f} {x} {y + r}"
             f"Q{x - r * k:.0f} {y + r * k:.0f} {x - r} {y}Q{x - r * k:.0f} {y - r * k:.0f} {x} {y - r}Z")
        return f'<path d="{d}" fill="{PAPER}" stroke="{PAPER}" stroke-width="64" stroke-linejoin="round"/><path d="{d}" fill="{INK}"/>'
    if heart_:
        return heart(x, y + 6, .42).replace(f'fill="{INK}"', f'fill="{PAPER}" stroke="{PAPER}" stroke-width="150" stroke-linejoin="round"') + heart(x, y + 6, .42)
    return circ(x, y, 92, PAPER) + circ(x, y, 60)


def _lane(roles, win=False):
    out = '<rect x="64" y="64" width="384" height="384" rx="44" fill="none" stroke="#000" stroke-width="44"/>' + ln("M148 364L364 148", 34)
    for r in roles:
        x, y = _LANE_POS[r]
        out += _marker(x, y, win, r == "utility" and not win)
    return out


ROLES = ("top", "jungle", "middle", "bottom", "utility")
for _r in ROLES:
    SEAM[f"seam-lane-{_r}"] = _lane([_r])
for _i, _a in enumerate(ROLES):
    for _b in ROLES[_i + 1:]:
        SEAM[f"seam-lane-{_a}-{_b}"] = _lane([_a, _b])
        SEAM[f"seam-lane-{_a}-{_b}-w"] = _lane([_a, _b], True)
SEAM["seam-lane-all"] = _lane(ROLES)
SEAM["seam-lane-all-w"] = _lane(ROLES, True)

SEAM.update({
    # 线轴（单个 / 三个 / 五个）：应用连开、"全队都是裁缝"
    "seam-spool": spool(256, 256, 1.45),
    "seam-spools-3": spool(256, 150, .74, False) + ''.join(f'<rect x="{x - 84}" y="252" width="168" height="196" rx="24" fill="{PAPER}"/>' for x in (172, 340))
    + spool(172, 350, .74, False) + spool(340, 350, .74, False),
    "seam-spools-5": spool(172, 150, .74, False) + spool(340, 150, .74, False)
    + ''.join(f'<rect x="{x - 84}" y="252" width="168" height="196" rx="24" fill="{PAPER}"/>' for x in (88, 256, 424))
    + spool(88, 350, .74, False) + spool(256, 350, .74, False) + spool(424, 350, .74, False),
    # 欠条：别针别着的小布标（plan §借款"别针 + 欠条小布标"）
    "seam-iou": '<g transform="rotate(-12 256 290)">'
    + fill("M110 180H352L430 290L352 400H110Q84 400 84 374V206Q84 180 110 180Z") + circ(366, 290, 30, PAPER)
    + ln("M140 250H290M140 330H250", 34, PAPER) + '</g>' + pin(206, 236, 120, 70, 46, 32),
    # 按键帽 Q / W / E（施放技能）
    **{f"seam-keycap-{c}": '<rect x="56" y="56" width="400" height="400" rx="72" fill="#000"/>'
       + '<rect x="100" y="92" width="312" height="300" rx="44" fill="none" stroke="#fff" stroke-width="28"/>' + ln(d, 46, PAPER)
       for c, d in (("q", "M256 166C318 166 342 210 342 244C342 286 312 318 256 318C200 318 170 286 170 244C170 210 194 166 256 166ZM292 282L340 336"),
                    ("w", "M162 170L208 318L256 214L304 318L350 170"),
                    ("e", "M320 170H196V318H320M196 244H300"))},
    # 音符（听歌）
    "seam-music": f'<ellipse cx="150" cy="384" rx="74" ry="56" transform="rotate(-20 150 384)" fill="#000"/>'
    + f'<ellipse cx="368" cy="344" rx="74" ry="56" transform="rotate(-20 368 344)" fill="#000"/>'
    + ln("M206 370V120M424 330V80", 40) + fill("M186 96L444 52V128L186 172Z"),
    # 塔罗：一张牌（粗边框 + 星）
    "seam-tarot": '<rect x="116" y="40" width="280" height="432" rx="34" fill="#000"/>'
    + '<rect x="156" y="80" width="200" height="352" rx="12" fill="#fff"/>' + sparkle(256, 236, 92) + circ(256, 388, 22) + circ(256, 120, 18),
    # 秒表 / 钟（时长类）
    "seam-stopwatch": ring(256, 296, 152, 50) + '<rect x="222" y="64" width="68" height="56" rx="14" fill="#000"/>'
    + ln("M372 166L410 128", 40) + ln("M256 296V222", 44) + circ(256, 296, 30),
    "seam-clock": ring(256, 256, 180, 48) + ''.join(circ(256 + 118 * c, 256 + 118 * s_, 18) for c, s_ in ((1, 0), (-1, 0), (0, 1)))
    + ln("M256 256V112", 40) + ln("M256 256L330 256", 40) + circ(256, 256, 34),
    # 不倒翁玩偶（承伤不倒）
    "seam-roly-poly": circ(256, 330, 152) + circ(256, 146, 118, PAPER) + circ(256, 146, 86) + circ(224, 140, 17, PAPER)
    + circ(288, 140, 17, PAPER) + circ(256, 340, 26, PAPER) + ln("M150 250Q256 300 362 250", 30, PAPER),
    # 泡泡（护盾泡泡纸）
    "seam-bubbles": ring(186, 312, 124, 46) + ring(360, 176, 86, 42) + ring(378, 384, 58, 38) + ln("M118 290Q130 236 176 222", 26),
})


def _ribbons(angles, w):
    out = ""
    for a in angles:
        out += (f'<g transform="rotate({a} 256 96)"><path d="M{256 - w / 2:.0f} 120H{256 + w / 2:.0f}V452L256 404L{256 - w / 2:.0f} 452Z" '
                f'fill="#000" stroke="#fff" stroke-width="30" stroke-linejoin="round"/></g>')
    return out + circ(256, 104, 76, PAPER) + circ(256, 104, 58) + circ(240, 104, 11, PAPER) + circ(272, 104, 11, PAPER)


SEAM["seam-ribbons-3"] = _ribbons((-24, 0, 24), 96)
SEAM["seam-ribbons-5"] = _ribbons((-40, -20, 0, 20, 40), 72)


# 键 → 新字形（53 个键，35 个原字形；gate U1 Improver §1 A + B）
SEAM_KEYS = {
    "penta": "seam-pin-crown", "pentas_10": "seam-pin-crown", "pentas": "seam-pin-crown",
    "double_penta": "seam-pin-crown-double", "deaths": "seam-thread-broken",
    "grey_screen": "seam-covered-basket", "grey_party": "seam-covered-basket",
    "respawn": "seam-thread-rewind", "spectator": "seam-mist-veil",
    "minion_food": "seam-pincushion-full", "mdeath": "seam-pincushion-full",
    "shared_nemesis": "seam-knotted-threads", "nemesis": "seam-knotted-threads",
    "vampire": "seam-thread-sucked", "gold_sink": "seam-holed-pocket",
    "fb": "seam-first-stitch", "fb_20": "seam-first-stitch", "first_blood": "seam-first-stitch", "fb_party": "seam-first-stitch",
    "bloodbath": "seam-yarn-tangle", "champ_kills": "seam-scissors-thread", "kills_25": "seam-scissors-open",
    "one_shot": "seam-pin-center", "dmg_each_30k": "seam-needle-through",
    "dmg_100k": "seam-burst-seam", "dmg_200k": "seam-burst-seam", "ace_6": "seam-burst-seam",
    "eyes": "seam-button-eye",
    "jungle_thief": "seam-hooked-spool", "dragon_thief": "seam-cut-ribbon", "grand_heist": "seam-lace-mask",
    "baron_thief": "seam-taken-thread-l", "bsteal": "seam-taken-thread-m", "dsteal": "seam-taken-thread-s",
    "party": "seam-teacup", "party_50": "seam-teacup", "same_kills": "seam-button-jar",
    "no_surrender": "seam-pinned-pennant", "bully": "seam-poking-pin", "immortal": "seam-mist-halo",
    # B 语气不符
    "slayer": "seam-long-needle", "pure_physical": "seam-scissors-closed",
    "feed_squad": "seam-yarn-loose", "greedy_squad": "seam-yarn-loose", "feeds": "seam-yarn-loose",
    "top_dmg_party": "seam-thread-star", "champ_dmg": "seam-thread-star", "ace_squad": "seam-ribbon-rosette",
    "five_stack_loss": "seam-patched-heart", "carried_by_random": "seam-leaping-doll",
}
# 被替换掉的 game-icons 字形（35 个）：生成器断言它们不再被任何键引用
BANNED = (
    "crowned-skull", "skull-crossed-bones", "coffin", "tombstone", "ghost", "imp", "devil-mask", "duality-mask", "vampire-dracula",
    "swallower", "blood", "bleeding-wound", "bloody-sword", "meat-cleaver", "headshot", "knife-thrust", "nuclear", "mushroom-cloud",
    "all-seeing-eye", "robber", "robber-hand", "robber-mask", "ninja-mask", "beer-stein", "slot-machine", "black-flag",
    "bully-minion", "spiked-halo",
    "broad-dagger", "battle-axe", "meat", "explosion-rays", "crowned-explosion", "chained-heart", "ninja-heroic-stance",
)


# ---------- U4 r2：盲测误读的 26 个字形重画剪影（PM 终审 U4 r1 §2）----------
# 小尺寸徽章的纹章框放大到 54 / 96（40px 下 22.5px）后，字形按 22px 剪影来画：一个主体、粗线 ≥ 44、间隙 ≥ 40，
# 不靠内部细节分辨。REDRAW = 旧部件 → 新字形（同一个旧部件在所有系列里一起换，系列标记不变，同族保持成组）；
# R2_KEYS = 只换某个键（旧部件还被别的、意思不同的族用着）。
def _star4(x, y, r, k=.42):
    return fill(f"M{x} {y - r}Q{x + r * k:.0f} {y - r * k:.0f} {x + r} {y}Q{x + r * k:.0f} {y + r * k:.0f} {x} {y + r}"
                f"Q{x - r * k:.0f} {y + r * k:.0f} {x - r} {y}Q{x - r * k:.0f} {y - r * k:.0f} {x} {y - r}Z")


def _halo_star(x, y, r):
    return _star4(x, y, r + 36).replace(f'fill="{INK}"', f'fill="{PAPER}"') + _star4(x, y, r)


SEAM.update({
    # 六个一样：两行三格的装备栏，每格挖同一个圆
    "seam-six-slots": ''.join(f'<rect x="{x}" y="{y}" width="128" height="128" rx="24" fill="#000"/>' + circ(x + 64, y + 64, 34, PAPER)
                              for x in (24, 192, 360) for y in (88, 296)),
    # 快递：系着十字绳、顶上打蝴蝶结的包裹
    "seam-parcel": '<rect x="76" y="196" width="360" height="270" rx="30" fill="#000"/>' + ln("M256 196V466M76 318H436", 44, PAPER)
    + ring(176, 112, 64, 42) + ring(336, 112, 64, 42) + circ(256, 160, 44),
    # 压注：抛起来的四孔纽扣（币）+ 一道抛物线
    "seam-coin-toss": circ(320, 170, 128) + ''.join(circ(320 + dx * 44, 170 + dy * 44, 22, PAPER) for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)))
    + ln("M70 470Q70 330 196 286", 52) + ln("M150 470H250", 52),
    # 用很多英雄赢：一圈八颗纽扣围着一颗星
    "seam-roster-star": ''.join(circ(256 + 186 * __import__('math').cos(a * .7854), 256 + 186 * __import__('math').sin(a * .7854), 48) for a in range(8))
    + _star4(256, 256, 112),
    # 拆封：信封里抽出半张信
    "seam-envelope-open": '<rect x="140" y="52" width="232" height="250" rx="18" fill="#000"/>' + ln("M196 124H316M196 196H290", 40, PAPER)
    + '<rect x="40" y="214" width="432" height="250" rx="30" fill="#fff"/>' + '<rect x="60" y="234" width="392" height="210" rx="22" fill="#000"/>'
    + ln("M72 250L256 372L440 250", 40, PAPER),
    # 助攻：托起一颗星的手
    "seam-helping-hand": fill("M44 372Q44 316 104 316H352Q470 316 470 360Q470 404 384 404H336Q300 462 214 462H104Q44 462 44 412Z")
    + fill("M104 320Q92 236 156 228Q204 224 214 320Z") + _star4(300, 150, 118),
    # 极限闪击：水晶（Nexus）里一道闪电
    "seam-nexus-bolt": fill("M256 36L410 150V362L256 476L102 362V150Z") + ln("M292 116L206 262L306 250L220 404", 44, PAPER),
    # 对面投了：空心的白旗
    "seam-white-flag": ln("M126 476V52", 48) + f'<path d="M150 84Q240 40 318 92Q392 140 446 100V300Q392 342 318 292Q240 240 150 286Z" fill="#fff" stroke="#000" stroke-width="48" stroke-linejoin="round"/>',
    # 摸黑：闭着的眼（下弧 + 四根睫毛）
    "seam-eye-closed": ln("M52 216Q256 412 460 216", 56) + ln("M128 300L84 380M210 340L190 436M302 340L322 436M384 300L428 380", 46),
    # 补刀：一穗麦子
    "seam-wheat": ln("M256 476V196", 40) + ''.join(
        f'<ellipse cx="{256 + sx * 92}" cy="{y}" rx="44" ry="70" transform="rotate({sx * 40} {256 + sx * 92} {y})" fill="#000"/>'
        for sx in (-1, 1) for y in (366, 222)) + '<ellipse cx="256" cy="92" rx="48" ry="76" fill="#000"/>',
    # 野区：一棵三层松树
    "seam-pine": fill("M256 30L384 176H128Z") + fill("M256 120L424 296H88Z") + fill("M256 224L460 414H52Z") + '<rect x="222" y="396" width="68" height="86" rx="10" fill="#000"/>',
    # 竞技场：斗兽场（圆顶 + 两层拱门）
    "seam-colosseum": fill("M44 448V236Q44 108 256 108Q468 108 468 236V448Z") + ln("M44 262H468", 36, PAPER)
    + ''.join(fill(f"M{x - 40} 448V364Q{x - 40} 318 {x} 318Q{x + 40} 318 {x + 40} 364V448Z", PAPER) for x in (128, 256, 384))
    + ''.join(f'<rect x="{x - 26}" y="168" width="52" height="62" rx="24" fill="#fff"/>' for x in (148, 256, 364)),
    # 单方面压制：一头重、一头翘起的跷跷板
    "seam-seesaw": fill("M256 318L346 472H166Z") + ln("M44 196L468 372", 48) + circ(392, 268, 82) + circ(96, 138, 40),
    # 零封：折角的纸 + 一个大勾
    "seam-sheet-check": fill("M100 36H326L424 134V476H100Z") + fill("M326 36V134H424Z", PAPER) + ln("M326 60V134H400", 30)
    + ln("M168 296L238 366L362 214", 56, PAPER),
    # 开黑日：一页日历（两个吊环 + 格子）
    "seam-calendar": '<rect x="44" y="96" width="424" height="370" rx="40" fill="#000"/>' + '<rect x="88" y="196" width="336" height="228" rx="12" fill="#fff"/>'
    + ''.join(f'<rect x="{x}" y="{y}" width="64" height="64" rx="10" fill="#000"/>' for x in (120, 224, 328) for y in (226, 328))
    + ln("M150 52V140M362 52V140", 48),
    # 周末：手柄（加粗，只留十字键和两颗键）
    "seam-gamepad": fill("M130 140H382Q460 140 478 240L498 360Q508 436 444 436Q404 436 378 388L352 342H160L134 388Q108 436 68 436Q4 436 14 360L34 240Q52 140 130 140Z")
    + ln("M150 200V296M102 248H198", 40, PAPER) + circ(352, 216, 28, PAPER) + circ(410, 276, 28, PAPER),
    # 克隆大作战：三个一样的布娃娃
    "seam-doll-clones": ''.join(circ(x, 150, 54) + fill(f"M{x - 34} 214H{x + 34}L{x + 74} 420Q{x} 444 {x - 74} 420Z") for x in (96, 256, 416)),
    # 平 A 大师：被划掉的 Q 键（不放技能）
    "seam-keys-crossed": '<rect x="56" y="56" width="400" height="400" rx="72" fill="#000"/>'
    + ln("M256 120C346 120 380 184 380 240C380 306 336 352 256 352C176 352 132 306 132 240C132 184 166 120 256 120ZM310 296L384 380", 54, PAPER)
    + ln("M96 416L416 96", 96, PAPER) + ln("M96 416L416 96", 44),
    # 随队医生：急救箱（提手 + 白十字）
    "seam-medkit": '<rect x="176" y="56" width="160" height="110" rx="30" fill="none" stroke="#000" stroke-width="44"/>'
    + '<rect x="36" y="140" width="440" height="316" rx="50" fill="#000"/>' + ln("M256 214V382M172 298H340", 68, PAPER),
    # 四杀：插四枚珠头针的冠（五杀是五枚，同一套画法）
    "seam-pin-crown-4": None,
    # 气氛组：派对帽（锥 + 绒球 + 两道条纹）+ 两点彩纸
    "seam-party-hat": fill("M256 70L432 430Q256 486 80 430Z") + circ(256, 70, 62)
    + circ(214, 340, 34, PAPER) + circ(318, 300, 30, PAPER) + _star4(70, 150, 60) + _star4(446, 170, 60),
    # 闪电战受害者：秒表里一道闪电
    "seam-stopwatch-bolt": ring(256, 300, 160, 52) + '<rect x="214" y="50" width="84" height="60" rx="16" fill="#000"/>'
    + fill("M330 150L150 340H246L190 462L372 254H282L350 150Z"),
    # 团灭：扫帚（把对面一扫而空）
    "seam-broom": ln("M440 48L250 270", 52) + fill("M232 214L318 296L250 470Q170 470 104 420Q54 360 54 300Z") + ln("M130 330L232 420M176 290L272 376", 30, PAPER),
    # 抢人头：钩子钩住一颗星
    "seam-hook-star": ln("M330 40V318Q330 456 206 456Q92 456 92 352", 52) + fill("M92 300L40 386L138 376Z") + _halo_star(190, 190, 116),
})


def _pin_crown_n(n):
    import math
    s = '<path d="M70 392Q256 330 442 392L428 452Q256 400 84 452Z" fill="#000"/>' + ln("M108 410Q256 364 404 410", 26, PAPER, ' stroke-dasharray="34 40"')
    # U4 r3：四杀的针左右各两枚、正中空出（五杀正中有一枚），22px 下靠"中间缺一枚"和五杀分开（盲测 22 ↔ 02 互换）
    for a in ((-48, -24, 24, 48) if n == 4 else [-40 + 80 * i / (n - 1) for i in range(n)]):
        x1, y1 = 256 + 300 * math.sin(math.radians(a)), 380 - 300 * math.cos(math.radians(a))
        s += pin(256 + 50 * math.tan(math.radians(a)) * 2.2, 380, round(x1), round(y1), 54, 46)
    return s


SEAM["seam-pin-crown-4"] = _pin_crown_n(4)


# 位置布样重画：地图边框 + 中路对角线不变，针头加大（r 60 → 72，赢 = 星 r 104），位置拉开，22px 下两枚针头各自成块
def _lane_r2(roles, win=False, all_dots=False):
    pos = {"top": (118, 118), "jungle": (136, 344), "middle": (262, 250), "bottom": (394, 394), "utility": (394, 168)}
    out = '<rect x="58" y="58" width="396" height="396" rx="48" fill="none" stroke="#000" stroke-width="48"/>' + ln("M150 362L362 150", 36)
    for r in roles:
        x, y = pos[r]
        if win and not all_dots:
            out += _halo_star(x, y, 100)
        elif r == "utility":
            out += heart(x, y + 8, .5).replace(f'fill="{INK}"', f'fill="{PAPER}" stroke="{PAPER}" stroke-width="140" stroke-linejoin="round"') + heart(x, y + 8, .5)
        else:
            out += circ(x, y, 106, PAPER) + circ(x, y, 72)
    return out


for _r in ROLES:
    SEAM[f"seam-lane-{_r}"] = _lane_r2([_r])
for _i, _a in enumerate(ROLES):
    for _b in ROLES[_i + 1:]:
        SEAM[f"seam-lane-{_a}-{_b}"] = _lane_r2([_a, _b])
        SEAM[f"seam-lane-{_a}-{_b}-w"] = _lane_r2([_a, _b], True)
SEAM["seam-lane-all"] = _lane_r2(ROLES)
SEAM["seam-lane-all-w"] = _lane_r2(ROLES, True)
# 五路齐全（组队一局五个位置各不相同）：U4 r3 改成"三条线路的地图"——两角基地 + 上 / 中 / 下三条路，不再用针头
# （r2 的五颗针头在 22px 下读成珠头针冠，和四杀互换误读）
SEAM["seam-five-lanes"] = (circ(104, 408, 78) + circ(408, 104, 78)
                           + ln("M74 290V74H290") + ln("M222 438H438V222") + ln("M190 322L322 190"))
# 连杀接力（ptx_spree_relay）：接力棒 + 闪电（连杀 = spree 的闪电母题）；不再借 streak（连胜）的火焰（U4 r2 阻塞 2）
_BOLT = "M318 26L178 250H262L206 410L384 172H296L360 26Z"
SEAM["seam-relay-baton"] = (ln("M92 420L236 276", 118) + ln("M128 384L148 364M200 312L220 292", 26, PAPER)
                            + f'<path d="{_BOLT}" fill="{PAPER}" stroke="{PAPER}" stroke-width="60" stroke-linejoin="round"/>' + fill(_BOLT))

# 旧部件 → 新字形：所有用到旧部件的键一起换（系列标记保留）
REDRAW = {
    "cubes": "seam-six-slots", "cardboard-box": "seam-parcel", "coinflip": "seam-coin-toss", "padlock-open": "seam-envelope-open",
    "hand": "seam-helping-hand", "lightning-trio": "seam-nexus-bolt", "flying-flag": "seam-white-flag", "blindfold": "seam-eye-closed",
    "grain": "seam-wheat", "battle-gear": "seam-colosseum", "coliseum": "seam-colosseum", "soap": "seam-sheet-check", "broom": "seam-broom", "sun": "seam-calendar",
    "shadow-follower": "seam-doll-clones", "punch": "seam-keys-crossed", "sticking-plaster": "seam-medkit", "level-four": "seam-pin-crown-4",
    "party-hat": "seam-party-hat", "console-controller": "seam-gamepad", "gamepad": "seam-gamepad", "lightning-storm": "seam-stopwatch-bolt",
}
# 只换某些键：旧部件还被意思不同的族用着（boar = 野怪零食、stone-wall = 承伤、heart-wings = 形影不离）；
# 以及阻塞 2 的拆分：无关族不共用字形
R2_KEYS = {
    "tjungle": "seam-pine+rise", "hx_five_roles_day": "seam-lane-all+gi:sun",   # 角标太小放不下日历，保留太阳
    "ptx_one_sided": "seam-seesaw", "ptc_plife": "seam-roly-poly+stack",
    "sp_champs_won50": "seam-roster-star", "tx_every_lane": "seam-five-lanes",
    "ptx_spree_relay": "seam-relay-baton",
    "ptx_greedy_squad": "seam-hook-star", "ptx_ace_6": "seam-broom", "ptx_double_penta_party": "seam-pin-crown-double",
}


# ---------- PR 65（成就扩充 ④a：大乱斗 / 海克斯大乱斗 / 名人堂在等的 7 个）28 个新族的自绘字形（第 2 轮重画） ----------
# 第 1 轮（基底 + 雪花 / 闪电 / ×2 / 光环角标）盲测 7/28：角标在 40px 读不出来，按模式成对的族分不开。第 2 轮按 SPEC §5.1
# （甲 辨识 + 乙 贴切）重画：每族一件能握在手里的物件、一个主剪影，立意按解锁条件选，不用任何角标；大乱斗 / 海克斯成对的
# 初胜 / 之星 / 五杀是三对不同的物件（大乱斗 = 冰雪 / 深海，海克斯 = 派对 / 通电）。设计记录：设计目录 icons-ach-pr65/（blind-r2/）。
# 第 3 轮（r2 盲测 甲 20/28、乙 22/28）：重画 甲 认错的 8 个（橄榄枝 / 链环 / 闹钟 / 气球 / 鼓 / 角盔 / 海星，警长星章读成齿轮 → 电吉他），
# 乙 互换的三对各收紧一个（午夜四杀 = 夜色表盘 + 月牙的闹钟，海克斯五杀 = 派对气球、深渊五杀 = 五条腕的海星，全职深渊 = 六个颜料格）。
# 线宽和纸色缝都 ≥ 约 48（-s 的开 / 闭半径下限 15 在 512 网格上约 37，细了会断或糊）。设计记录：icons-ach-pr65/（blind-r3/）。
def _ell65(cx, cy, rx, ry, c=INK, rot=0):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{c}" transform="rotate({rot} {cx} {cy})"/>'


def _rr65(x, y, w, h, r, c=INK, t=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{c}"' + (f' transform="{t}"' if t else "") + "/>"


def _halo65(shape, w):
    """先画一圈纸色粗描边当晕边，再画墨：叠在一起的几件东西（蛋、气球）之间留出缝。"""
    return shape.replace('fill="#000"', f'fill="{PAPER}" stroke="{PAPER}" stroke-width="{w}"') + shape


def _star_n(x, y, ro, ri, n, c=INK, join=0):
    import math
    pts = "L".join(f"{x + (ro if i % 2 == 0 else ri) * math.cos(math.radians(-90 + i * 180 / n)):.0f} "
                   f"{y + (ro if i % 2 == 0 else ri) * math.sin(math.radians(-90 + i * 180 / n)):.0f}" for i in range(2 * n))
    ex = f' stroke="{c}" stroke-width="{join}" stroke-linejoin="round"' if join else ""
    return f'<path d="M{pts}Z" fill="{c}"{ex}/>'


def _chain_links():
    """连锁反应（kiwi_streak_3）：两枚粗圆链环 + 中间一节侧看的链节，纸色缝 50（r2 的细长斜环在 40px 读成回形针：r3 环更圆更粗、缝更宽）。"""
    ring_ = lambda x, y: _ell65(x, y, 118, 92) + _ell65(x, y, 62, 36, PAPER)
    bar = "M196 256H316"
    return g(ring_(130, 256) + ring_(382, 256) + ln(bar, 60 + 100, PAPER) + ln(bar, 60), "rotate(-30 256 256)")


def _hedgehog():
    """四杀零死：刺猬（谁也碰不到它，碰它的倒了）。"""
    import math
    out = ""
    for i in range(9):
        a = math.radians(190 + i * 20)
        bx, by, tx, ty = 240 + 170 * math.cos(a), 300 + 150 * math.sin(a), 240 + 250 * math.cos(a), 300 + 230 * math.sin(a)
        nx, ny = -math.sin(a) * 40, math.cos(a) * 40
        out += fill(f"M{bx + nx:.0f} {by + ny:.0f}L{tx:.0f} {ty:.0f}L{bx - nx:.0f} {by - ny:.0f}Z")
    return (out + fill("M60 380Q60 170 250 170Q400 170 440 300L500 360Q490 400 440 400H90Q60 400 60 380Z")
            + _rr65(130, 390, 60, 60, 20) + _rr65(330, 390, 60, 60, 20) + circ(400, 310, 16, PAPER))


def _starfish():
    """深渊五杀：五条腕的海星（数得出的五 = 五杀；深海 = 深渊）。r3：腕是两侧外鼓的弧线、腕尖略偏，腕上两排小凸点、
    中间一点（r2 规整星形 + 一圈点在 40px 读成原子）。"""
    import math
    cx, cy, d = 256, 266, ""
    tip = lambda a: (cx + 232 * math.cos(a + .10), cy + 232 * math.sin(a + .10))
    val = lambda a: (cx + 84 * math.cos(a + math.radians(36)), cy + 84 * math.sin(a + math.radians(36)))
    for i in range(5):
        a = math.radians(-90 + i * 72)
        if i == 0:
            pv = val(a - math.radians(72))
            d += f"M{pv[0]:.0f} {pv[1]:.0f}"
        c1 = (cx + 150 * math.cos(a - .30), cy + 150 * math.sin(a - .30))
        c2 = (cx + 150 * math.cos(a + .36), cy + 150 * math.sin(a + .36))
        t, v = tip(a), val(a)
        d += f"Q{c1[0]:.0f} {c1[1]:.0f} {t[0]:.0f} {t[1]:.0f}Q{c2[0]:.0f} {c2[1]:.0f} {v[0]:.0f} {v[1]:.0f}"
    out = f'<path d="{d}Z" fill="{INK}" stroke="{INK}" stroke-width="40" stroke-linejoin="round"/>'
    for i in range(5):
        a = math.radians(-90 + i * 72 + 5)
        for r, rd in ((92, 17), (150, 14)):
            out += circ(round(cx + r * math.cos(a)), round(cy + r * math.sin(a)), rd, PAPER)
    return g(out + circ(cx, cy, 22, PAPER), "rotate(-8 256 266)")


def _guitar():
    """海克斯之星（海克斯大乱斗 MVP）：电吉他（"摇滚明星" = 派对里最亮的那个）。r2 的六角警长星章在 40px 读成齿轮，弃。"""
    body = fill("M80 300Q60 220 140 210Q200 204 220 250Q250 230 290 260Q320 290 300 330Q340 380 300 440Q250 500 160 480"
                "Q40 460 50 380Q55 340 80 300Z")
    head = g(_rr65(-40, -78, 80, 150, 26) + circ(-60, -40, 16) + circ(-60, 20, 16) + circ(60, -40, 16) + circ(60, 20, 16),
             "translate(440 104) rotate(45)")
    return body + ln("M240 320L430 130", 52) + head + ln("M130 330L200 400", 24, PAPER) + circ(230, 410, 18, PAPER)


def _balloons():
    """海克斯五杀：一把派对气球（三个，前面一个压在后两个上，纸色晕边 90；每个都有气球结和高光，线收成一根）。
    r2 五个小气球挤在一起读成一串葡萄；r3 少而大，让"派对"一眼可读，五杀的"五"交给深渊五杀的海星。"""
    out = ""
    for x, y, rot in ((104, 134, -20), (408, 134, 20)):
        out += _ell65(x, y, 88, 108, INK, rot) + g(fill("M-30 140H30L0 102Z"), f"translate({x} {y}) rotate({rot})")
        out += _ell65(x - 30, y - 46, 18, 30, PAPER, 30)
    out += ln("M150 270Q200 380 256 450M362 270Q312 380 256 450", 36)
    front = _ell65(256, 244, 96, 118) + fill("M226 390H286L256 356Z")
    out += _halo65(front, 90) + _ell65(222, 198, 22, 36, PAPER, 30) + ln("M256 390Q232 444 262 504", 36)
    return g(out, "rotate(-8 256 300)")


def _olive_branch():
    """桥上和平：橄榄枝。r3：弯枝 + 六片大的尖叶（叶宽 128、叶间缝 ≥ 50，都朝枝梢斜出）+ 枝下垂一颗橄榄
    （r2 叶子成对贴着直枝，在 40px 读成麦穗）。"""
    leaf = lambda x, y, L, w, r: g(fill(f"M0 0Q{L * .45:.0f} {-w} {L} 0Q{L * .45:.0f} {w} 0 0Z"), f"translate({x} {y}) rotate({r})")
    out = ln("M50 460Q200 380 290 260Q350 170 440 60", 40)
    for x, y, r, L in ((120, 420, -110, 180), (205, 352, -10, 180), (268, 290, -115, 180), (330, 200, -15, 170),
                       (380, 140, -110, 150), (440, 60, -60, 120)):
        out += leaf(x, y, L, 64, r)
    return out + ln("M250 300Q300 340 320 380", 26) + circ(330, 408, 44)


def _octopus():
    """八面玲珑：章鱼（八条腕样样都能抓；40px 下画四条卷腕）。"""
    tent = lambda x0, dx, curl: ln(f"M{x0} 270Q{x0 + dx * .6:.0f} 380 {x0 + dx} 420Q{x0 + dx + curl:.0f} 460 {x0 + dx + curl * 1.6:.0f} 420", 40)
    return (_ell65(256, 170, 150, 140) + _rr65(130, 220, 252, 80, 30)
            + tent(150, -80, -40) + tent(210, -40, 40) + tent(302, 40, -40) + tent(362, 80, 40))


def _igloo():
    """桥上无伤：冰屋。r4：r3 的扁圆顶 + 横缝在 40px 读成礼帽 / 头盔；改成高圆顶，三层冰砖（砖缝不碰外轮廓，圆顶边保持光滑）、
    错缝的竖缝，正前方凸出一段拱形入口隧道（纸色晕边隔开），底下一道地面线。"""
    out = fill("M30 430A226 290 0 0 1 482 430Z")
    out += ln("M80 352H432M118 270H394M178 200H334", 34, PAPER)
    out += ln("M150 430V352M362 430V352M210 352V270M302 352V270M256 270V200M160 270V214M352 270V214", 32, PAPER)
    out += _halo65(fill("M156 450V352Q156 262 256 262Q356 262 356 352V450Z"), 52)
    out += fill("M204 450V362Q204 312 256 312Q308 312 308 362V450Z", PAPER)
    return out + ln("M24 474H488", 40)


def _viking_helm():
    """混战之王：维京角盔。r4：r3 的盔沿铆钉 + 大角在 40px 读成恐龙 / 动物的脸；改成正面对称、圆顶整块不开缝不打点，
    宽盔沿，两只角从盔沿两端长出、先外后上、角尖内收（没有任何像眼睛 / 鼻子 / 嘴的孔）。"""
    horn = lambda sx: g(fill("M0 0Q-70 -20 -86 -110Q-96 -180 -50 -260Q-48 -170 -16 -120Q10 -90 20 -60Z"),
                        f"translate({256 + sx * 150} 336) scale({-sx} 1)")
    return (horn(-1) + horn(1) + fill("M120 330Q120 110 256 100Q392 110 392 330Z")
            + ln("M92 312H420", 30, PAPER) + _rr65(92, 312, 328, 74, 30))


def _plug():
    """符文过载：冒火花的电源插头。r4：r3 的圆角方体 + 两侧短线在 40px 读成拳头；改成竖长方体（两道防滑纸缝）、
    两根平行长插脚、底下护套 + 一根拐向左下的电线；火花是两颗四角星，放在右上、和插脚分开。"""
    out = _rr65(180, 30, 54, 150, 16) + _rr65(278, 30, 54, 150, 16) + _rr65(146, 160, 220, 220, 26)
    out += ln("M196 228H316M196 311H316", 30, PAPER) + fill("M200 370H312L292 424H220Z")
    out += ln("M256 410Q256 484 180 484H30", 46)
    return out + _star_n(424, 86, 80, 34, 4, INK, 40) + _star_n(458, 252, 56, 26, 4, INK, 36)


def _snow_peak():
    """深渊初胜：雪山插旗。r4：r3 的正三角 + 锯齿在 40px 读成沙堡；改成一高一低两座山峰（不对称、斜坡、没有平墙和城垛），
    高峰下一道起伏的雪线，旗杆加粗、旗面飘起。"""
    out = fill("M10 470L150 270Q160 256 170 270L214 330L316 150Q326 134 336 150L502 470Z")
    out += ln("M258 260L282 292L312 260L336 300L364 264L392 290", 32, PAPER)
    return out + ln("M326 146V30", 38) + fill("M342 22Q384 6 434 34Q474 58 434 76Q392 92 342 84Z")


def _drum():
    """四杀双响：小军鼓 + 两根交叉的鼓槌。r4：r3 的鼓 + 平行鼓槌在 40px 读成碗加筷子；改成直壁圆柱（上下两道鼓圈缝），
    鼓身一道大锯齿 = 绷绳，鼓面是浅色（纸）椭圆；鼓槌在鼓面上方交叉成 X，圆头朝下落在鼓面上方（在鼓上，不会读成交叉骨）。"""
    top, bot = 230, 420
    out = fill(f"M50 {top}V{bot}Q256 {bot + 80} 462 {bot}V{top}Z") + _ell65(256, top, 206, 70) + _ell65(256, top, 156, 32, PAPER)
    out += ln(f"M54 {top + 58}Q256 {top + 140} 458 {top + 58}", 30, PAPER) + ln(f"M54 {bot - 30}Q256 {bot + 50} 458 {bot - 30}", 30, PAPER)
    out += ln("M100 345L176 410L256 360L336 410L412 345", 30, PAPER)
    for (ax, ay), (bx, by) in (((70, 24), (330, 176)), ((442, 24), (182, 176))):
        d = f"M{ax} {ay}L{bx} {by}"
        out += ln(d, 84, PAPER) + ln(d, 38) + circ(bx, by, 32)
    return out


def _snow_shovel():
    """雪满桥头：铲雪锹。r4：r3 的梯形铲头 + 直柄在 40px 读成扫帚；改成宽平铲斗（三面纸缝 = 铲沿）、D 形握把，
    铲斗上一小堆雪（纸色晕边隔开）。"""
    body = (ln("M0 -40V-300", 46) + ln("M-70 -300H70", 44) + ln("M-70 -300Q-70 -400 0 -400Q70 -400 70 -300", 40)
            + fill("M-180 -40H180L200 200Q0 230 -200 200Z") + ln("M-150 -10V170Q0 194 150 170V-10", 30, PAPER)
            + _halo65(fill("M-130 160Q-140 90 -80 80Q-60 20 0 34Q60 10 90 70Q150 80 130 160Z"), 36))
    return g(body, "translate(240 280) rotate(-28)")


def _fire_bowl():
    """双远古：火盆。r4：r3 的三条对称火舌在 40px 读成莲花；改成一团不对称的火（一条高火舌往右上斜出、左边一条矮的），
    火心挖一团纸色内焰；火盆下面是柱脚 + 底座。"""
    flame = fill("M256 300Q120 300 116 200Q114 140 160 96Q166 146 196 156Q186 76 260 36Q320 6 350 -6Q316 70 356 124"
                 "Q400 180 396 220Q390 300 256 300Z")
    flame += fill("M256 300Q200 300 200 250Q200 212 238 186Q238 222 262 228Q272 196 304 174Q324 220 316 252Q306 300 256 300Z", PAPER)
    return (g(flame, "translate(0 20)") + _halo65(fill("M40 280H472Q456 384 256 388Q56 384 40 280Z"), 34)
            + fill("M222 376H290L300 436H212Z") + _rr65(146, 436, 220, 50, 20))


SEAM.update({
    # —— 名人堂在等的 ——
    # 双远古（一局拿两条远古龙）：火盆里一团火（远古龙 = 火龙；窝里两颗蛋在 40px 读成一张脸，弃）
    "seam-fire-bowl": _fire_bowl(),
    # 双冠虚空（一局亲手打两次大龙）：盘起的巨蛇（纳什男爵是一条虚空巨蟒）
    "seam-serpent": ln("M120 470Q40 470 60 400Q80 340 200 350Q330 360 380 300Q430 230 330 190Q250 160 260 100", 70)
    + fill("M200 120Q210 30 300 30Q370 40 400 90L470 110L400 140Q360 170 300 160Q230 160 200 120Z")
    + fill("M410 120L500 150L420 160Z") + circ(320, 80, 16, PAPER),
    "seam-hedgehog": _hedgehog(),
    # 四杀双响（一局两次四杀）：侧看的小军鼓 + 两根鼓槌（"双响"）。r3 的平行鼓槌读成碗加筷子，r4 见 _drum()。
    "seam-drum": _drum(),
    # 午夜四杀（0–5 点结束的对局）：夜里的闹钟 = 两只铃 + 铃锤 + 两条腿 + 一圈表框，表盘是夜色（墨）里一弯月牙和一颗星。
    # r3：r2 的单针闹钟在 40px 读成秒表、乙 里和刺猬互换；月牙把"午夜"放进主剪影。
    "seam-night-clock": g(fill("M-86 40Q-86 -70 0 -70Q86 -70 86 40Z"), "translate(110 120) rotate(-34)")
    + g(fill("M-86 40Q-86 -70 0 -70Q86 -70 86 40Z"), "translate(402 120) rotate(34)")
    + _rr65(206, 24, 100, 46, 20) + _rr65(236, 50, 40, 60, 8) + ln("M150 420L104 490M362 420L408 490", 50)
    + circ(256, 292, 214, PAPER) + circ(256, 292, 182) + circ(256, 292, 136, PAPER) + circ(256, 292, 108)
    + circ(232, 296, 84, PAPER) + circ(278, 266, 72) + _star_n(334, 362, 40, 16, 4, PAPER),
    # 千币一局（一局净赢 1,000 币）：扎口钱袋，袋上一个 $
    "seam-money-bag": fill("M190 170Q40 260 52 380Q66 480 256 480Q446 480 460 380Q472 260 322 170Z") + _rr65(170, 136, 172, 50, 24)
    + fill("M186 140L140 40Q256 84 372 40L326 140Z")
    + ln("M300 286Q300 252 256 252Q210 252 210 290Q210 326 256 330Q302 334 302 372Q302 410 254 410Q210 410 210 376", 34, PAPER)
    + ln("M256 226V436", 30, PAPER),
    # 同步组排（3 人以上都装了 Seamstress）：节拍器（大家对着同一个拍子）
    "seam-metronome": fill("M196 44H316L420 470H92Z") + fill("M226 120H286L330 400H182Z", PAPER)
    + ln("M256 400L378 70", 40) + _rr65(300, 200, 84, 60, 14, INK, "rotate(20 342 230)") + _rr65(92, 410, 328, 60, 10),
    # —— 大乱斗（冰雪 / 深海物件）——
    # 深渊初胜：雪山顶上插一面旗
    "seam-snow-peak": _snow_peak(),
    # 深渊之星（大乱斗 MVP）：雪景球，球里一颗星
    "seam-snow-globe": circ(256, 220, 186) + fill("M120 380H392L436 486H76Z") + _star_n(256, 226, 108, 46, 5, PAPER, 20)
    + circ(150, 160, 18, PAPER) + circ(362, 150, 18, PAPER),
    "seam-starfish": _starfish(),
    # 桥头屠夫（一局 20 杀）：大镰刀（"收割"）
    "seam-scythe": ln("M380 490Q330 260 250 40", 44) + fill("M256 44Q60 30 20 230Q120 110 270 120Z") + ln("M300 300L380 260", 44),
    # 混战之王（击杀 + 助攻 40）：带角的维京头盔（打群架的蛮王）。r2 读成打开的书、r3 读成恐龙，r4 见 _viking_helm()。
    "seam-viking-helm": _viking_helm(),
    # 桥上无伤（0 死获胜）：冰屋（雪地里最安全的地方）
    "seam-igloo": _igloo(),
    # 深渊回春（治疗 + 护盾队友）：浇水壶（回春）
    "seam-watering-can": _rr65(176, 200, 236, 260, 40) + ln("M196 400L70 190", 48) + fill("M34 214L66 120L140 160Z")
    + ln("M300 200Q300 90 380 90Q470 90 452 250Q440 300 412 330", 44),
    # 断桥之盾（承伤第一并获胜）：铁砧（挨最多的锤）
    "seam-anvil": fill("M110 140H452V230H350Q300 230 300 280V340H212V280Q212 230 170 230Q60 230 20 150Q70 170 110 160Z")
    + fill("M180 330H332L392 400V460H120V400Z"),
    # 随机应变（大乱斗用过 20 个英雄）：衣架（随机到谁就换上谁）
    "seam-hanger": ln("M50 400L256 230L462 400H50", 46) + ln("M256 230V170", 40) + ln("M256 176Q256 70 320 70Q384 70 384 130", 40),
    # 全职深渊（六类英雄各赢一局）：调色盘，正好六个颜料格 = 六类英雄（r3：r2 只有四格，乙 里和随机应变的衣架互换）
    "seam-palette": fill("M256 40Q470 40 476 230Q480 340 390 340Q330 340 330 390Q330 470 250 470Q40 470 40 260Q40 40 256 40Z")
    + _ell65(250, 384, 44, 34, PAPER) + "".join(circ(x, y, 32, PAPER) for x, y in ((140, 270), (128, 170), (200, 104), (300, 96), (388, 150), (408, 250))),
    "seam-octopus": _octopus(),
    # 一桥到底（12 分钟内赢）：冰刀鞋（一路滑到底）
    "seam-ice-skate": fill("M110 50H250V250Q250 280 300 290L430 316Q470 326 470 370V390H110Z") + ln("M60 450H420Q480 450 480 400", 36)
    + _rr65(150, 380, 40, 80, 10) + _rr65(380, 380, 40, 70, 10) + ln("M140 140H220M140 210H220", 26, PAPER),
    # 桥上连胜（大乱斗连胜 5 局）：带铲雪板的火车头（一节接一节，停不下来）
    "seam-train": _rr65(260, 100, 180, 230, 20) + _rr65(290, 140, 120, 80, 12, PAPER) + _rr65(60, 200, 220, 130, 50) + _rr65(100, 110, 60, 100, 12)
    + _rr65(80, 80, 100, 44, 16) + fill("M60 300L10 420H90Z") + _rr65(40, 320, 420, 40, 12)
    + circ(150, 400, 56) + circ(310, 400, 56) + circ(410, 410, 42),
    # 桥上和平（0 杀 30 助攻获胜）：橄榄枝
    "seam-olive-branch": _olive_branch(),
    # 冷桥（15 分钟以上、全场不到 30 杀）：温度计，水银停在底下
    "seam-thermometer": _rr65(190, 30, 132, 400, 66) + _rr65(232, 72, 48, 300, 24, PAPER) + circ(256, 410, 96) + _rr65(238, 300, 36, 90, 18)
    + ln("M360 110H430M360 190H410M360 270H430", 32),
    # 雪满桥头（一局扔 25 次以上「标记」雪球）：铲雪锹
    "seam-snow-shovel": _snow_shovel(),
    # —— 海克斯大乱斗（派对 / 通电物件）——
    # 海克斯初胜：派对拉炮
    "seam-party-popper": fill("M40 480L150 210L310 370Z") + ln("M240 200Q230 120 290 90Q350 60 330 20", 40)
    + ln("M320 270Q390 230 420 270Q450 310 490 280", 40) + circ(410, 150, 32) + circ(180, 90, 30) + circ(450, 400, 30),
    "seam-electric-guitar": _guitar(),
    "seam-balloons": _balloons(),
    # 连锁反应（海克斯连胜 3 局）：链环（名字即物件）
    "seam-chain": _chain_links(),
    # 符文过载（一局 8 万伤害）：冒火花的电源插头
    "seam-plug": _plug(),
})


# ---------- PR 71（成就扩充 ④b：排位 / 战报八维与曲线 / 惨剧与行为）38 个新族的自绘字形 ----------
# 立意按解锁条件选（PR 70 第 1 轮盲测 7/28 的教训）：每族一个能握在手里的物件、一个主剪影，不靠小角标区分；
# 八维的 8 个族各是一件和那一维直接相关的不同物件；排位系列不用共用标记，各画各的物件。设计记录：设计目录 icons-ach-4b/。
# 第 2 轮（r2 盲测 甲 22/38、乙 27/38）：甲 认错的 16 个重画或换成更好认的物件（一个粗剪影 + 一个特征；细的多件物件和靠小细节的物件在 40px 都失败），
# 乙 互换的几个按条件收紧（曲线三件：纸飞机平飞不坠 / 深坑里伸出的梯子 / 平底锅翻饼；灰屏 = 空屏电视；发育 = 购物车）。设计记录：icons-ach-4b/（blind-r3/）。
# 第 6 轮（r5 盲测 甲 约 30/38）：徽章里字形只有约 22px，细长 / 多件的物件反复认错——甲 3 人里 2 人以上认错的 7 个换成一整块剪影、一眼能叫出名字的物件（方向盘 / 龙头 / 篮球 / 电池 / 手锯 / 鱼骨 / 炸弹）。设计记录：icons-ach-4b/（src-r6/、blind-r6/）。
# ④c（r6 盲测 甲 3 人全错的 5 个）：保龄球、龙头重画成整块剪影；长翅膀的钱换成飞走的鸭子、躺椅换成床；火炬重画后（④c r1）仍读成冰淇淋，r2 换成辣椒（读成鞋 / 羽毛笔），r3 换成往上走的柱状图。设计记录：icons-ach-4c/（src/、blind-r1/；第 2 轮 src-r2/、blind-r2/；第 3 轮 src-r3/、blind-r3/）。
def _rr(x, y, w, h, r, c=INK, t=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{c}"' + (f' transform="{t}"' if t else "") + "/>"


def _ell(cx, cy, rx, ry, c=INK, rot=0):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{c}" transform="rotate({rot} {cx} {cy})"/>'


def _star4c(x, y, r, k=.38, c=INK):
    return _star4(x, y, r, k).replace(f'fill="{INK}"', f'fill="{c}"')


def _chart_up():
    """排位连胜：一张往上走的柱状图（📈，一路上分）；三根渐高的柱子 = 连赢 3 局。和连胜族的光火焰分开。
    ④c r3 换物件：火炬两轮读成火柴 / 冰淇淋甜筒，r2 的辣椒读成鞋 / 羽毛笔。图表是一整块好认的形：粗柱 + 粗折线 + 实心箭头，
    折线下面垫一道纸色宽线，压在柱子上也分得开。"""
    s = _rr(40, 360, 110, 130, 10) + _rr(200, 270, 110, 220, 10) + _rr(360, 170, 110, 320, 10)
    s += ln("M40 300L170 190L270 230L420 70", 96, PAPER) + ln("M40 300L170 190L270 230L400 90", 48)
    return s + fill("M470 20L470 170L330 40Z")


def _chequered_flag():
    """排位胜场：终点的方格旗（赢下来了）。2 × 3 的大方格，40px 下每格约 3px。"""
    s = ln("M80 490V40", 44) + fill("M100 50Q200 20 300 60Q400 100 480 70V310Q400 340 300 300Q200 260 100 290Z")
    for i in range(3):
        for j in range(2):
            if (i + j) % 2:
                s += _rr(100 + i * 127, 60 + j * 118, 127, 118, 0, PAPER)
    return s


def _open_hand():
    """五人成军：张开的五指手掌（击掌 / 五个人）。r2 的五支箭捆在 40px 读成菠萝。"""
    s = _rr(130, 220, 250, 250, 100)
    for x, y, h, r in ((138, 92, 220, -10), (204, 44, 240, -3), (270, 54, 230, 4), (336, 104, 190, 11)):
        s += _rr(x, y, 58, h, 29, INK, f"rotate({r} {x + 29} {y + h})")
    return s + _rr(150, 250, 60, 190, 30, INK, "rotate(-48 180 420)")


def _tennis_racket():
    """对线赢家：网球拍 + 球（单打，一对一）。r4：r3 的圆框 + 直柄读成放大镜——拍框加长成椭圆、两横两竖粗拍线、
    拍喉做成带纸色三角孔的 V 形、柄末端加握把头；球挪到右上角，和拍子完全分开。"""
    head = _ell(0, -110, 136, 166) + _ell(0, -110, 100, 130, PAPER)
    strings = ln("M-36 -236V16M36 -236V16M-130 -150H130M-130 -70H130", 30)
    throat = fill("M-84 20L-28 140H28L84 20Z") + fill("M-38 40H38L0 106Z", PAPER)
    handle = _rr(-30, 130, 60, 150, 18) + _rr(-38, 250, 76, 40, 14)
    return g(head + strings + throat + handle, "translate(240 250) rotate(-35)") + circ(420, 96, 58)


def _steering_wheel():
    """排位翻盘：方向盘（把局面扭过来）。r6：r5 的侧视翻饼锅在 22px 读成船 / 鞋 / 水壶（锅 + 饼 + 弧线三件散开）——
    换成一整块的方向盘：粗圆圈 + 一道横辐 + 一根竖辐 + 大轮毂，正放；和救生圈（粗圈四道缺口）、指南针（圈里一颗菱形）分得开。"""
    s = ring(256, 256, 176, 58) + circ(256, 270, 74)
    s += fill("M90 236H422V300Q330 300 310 330H202Q182 300 90 300Z")
    return s + _rr(222, 300, 68, 136, 10)


def _tank():
    """承伤（Tank Ace，游戏里"坦克"就是承伤位）：履带 + 车身 + 炮塔。r2 的胸甲读成夹克。"""
    s = _rr(30, 330, 452, 140, 70) + "".join(circ(x, 400, 34, PAPER) for x in (110, 200, 290, 380))
    s += fill("M70 330L110 270H402L442 330Z") + fill("M150 270Q150 170 256 170Q362 170 362 270Z") + ln("M330 210L490 160", 44)
    return s


def _shop_cart():
    """发育（经济）：购物车——发育就是攒钱买装备。r2 的宝箱在 乙 里输给大锤。"""
    s = ln("M20 80H100L150 360H420", 44) + fill("M120 140H470L430 300H150Z")
    s += ln("M190 180L200 260M270 180V260M350 180L340 260", 26, PAPER)
    return s + circ(180, 440, 44) + circ(390, 440, 44)


def _birdcage():
    """控制：鸟笼（把人关住）。整根竖栏 + 一道腰箍 + 底座 + 顶环；r2 的提线木偶控制杆读成天平。"""
    s = ln("M100 420V220Q100 80 256 80Q412 80 412 220V420", 40)
    s += "".join(ln(f"M{x} 100V420", 34) for x in (178, 256, 334))
    return s + ln("M100 230H412", 36) + _rr(64, 410, 384, 70, 24) + ring(256, 46, 30, 32)


def _pit_ladder():
    """绝境回响（一度大比分落后仍赢）：从深坑里伸上来的梯子（从很深的地方爬回来）。梯脚没进坑里。"""
    s = _ell(256, 430, 230, 70) + ln("M170 450V100M342 450V100", 44)
    s += ln("M170 100Q170 40 110 40M342 100Q342 40 402 40", 44)
    s += "".join(ln(f"M170 {y}H342", 40) for y in (170, 250, 330))
    return s


def _flat_iron():
    """全面压制：熨斗（把对面熨平；也是裁缝的工具）。r2 的擀面杖读成刷子。"""
    s = fill("M40 400Q60 250 220 240H440Q470 240 470 280V400Z") + _rr(30, 390, 450, 60, 16)
    return s + ln("M250 240Q250 130 330 130H400Q440 130 440 200V240", 50) + circ(380, 320, 26, PAPER)


def _flying_duck():
    """到手的又飞了（经济领先却输）：飞走的鸭子（到手的鸭子飞了）。④c 换物件：长翅膀的钱 r3 读成鱼、r4–r6 读成钱袋——
    换成一只侧身起飞的鸭子：圆胖身子、扁嘴朝右、一只翅膀高高扬起、尾巴上翘，纸色眼睛；和蝙蝠（对称张开的双翼）分得开。"""
    body = _ell(220, 370, 180, 106)
    head = circ(384, 232, 74) + fill("M430 214L512 226Q512 270 470 276L430 270Z")
    neck = fill("M330 260Q360 300 380 300L350 360L290 320Z")
    wing = fill("M150 330Q110 170 220 20Q256 160 330 310Z")
    return body + neck + head + wing + fill("M60 350L6 290L76 306Z") + circ(392, 214, 15, PAPER)


def _bed():
    """躺着也赢：床上躺着一个人（躺平也赢）。④c 换物件：侧看躺椅（细线框）读成弹弓 / 圆规 / 许愿骨——
    换成整块的床：左边高床头、右边矮床尾、厚床垫、枕头上一颗头、被子鼓起盖到脚。"""
    s = _rr(20, 150, 70, 340, 24) + _rr(430, 260, 62, 230, 20) + _rr(20, 330, 472, 80, 16)
    s += circ(170, 250, 62) + _rr(110, 290, 120, 40, 18)
    return s + fill("M250 330V240Q250 210 290 210H430Q456 210 456 240V330Z")


def _bat():
    """对线噩梦：蝙蝠（夜里的噩梦）。r2 的捕梦网读成奖章，细网线在 -s 下会掉，剩下的环 + 点像靶 / 眼睛。"""
    wing = "M0 0Q50 -100 130 -170Q200 -210 250 -190Q226 -130 236 -50Q196 -76 166 -30Q140 -70 104 -10Q84 -40 50 10Q30 -10 0 40Z"
    s = f'<path d="{wing}" fill="{INK}" transform="translate(280 290)"/><path d="{wing}" fill="{INK}" transform="translate(232 290) scale(-1 1)"/>'
    return s + _ell(256, 300, 60, 90) + fill("M214 240L200 160L248 222Z") + fill("M298 240L312 160L264 222Z")


def _dragon_head():
    """龙没了（打野被偷龙）：一颗龙头（侧脸朝右）。④c：r6 的两只后扫长角在 22px 读成兔耳（整颗头读成奔跑的兔子）——
    只留一只粗短后弯角，嘴张大、上下颌各两颗大尖牙，颈后三道大背刺，纸色眼睛和鼻孔。"""
    skull = fill("M60 512Q50 330 150 220Q220 150 320 160Q400 170 500 196Q512 214 500 240L330 262Q300 270 330 290L490 330Q500 350 480 366"
                 "Q380 404 300 404Q250 420 230 512Z")
    teeth = "".join(fill(f"M{x} 258l24 48l24 -52Z") for x in (360, 430)) + "".join(fill(f"M{x} 306l24 -46l24 40Z") for x in (390, 450))
    horn = fill("M190 220Q130 110 30 70Q170 50 260 176Z")
    spikes = "".join(fill(f"M{x} {y}l-96 -12l44 86Z") for x, y in ((150, 250), (110, 330), (80, 420)))
    return skull + teeth + horn + spikes + _ell(320, 212, 32, 20, PAPER, 10) + circ(478, 214, 12, PAPER)


def _bowling():
    """先走一步（一局 3 次团战第一个倒下）：保龄球 + 球瓶（🎳）。④c：r4 的斜倒球瓶 + 分开的小球在 22px 读成煎锅 / 吉他——
    改成正立的胖球瓶（粗颈、不加细条纹）+ 左下一颗大球贴着瓶脚，三个指孔拉开成三角；整块一个剪影。"""
    pin = ("M0 -250Q-68 -250 -68 -180Q-68 -136 -48 -104Q-40 -86 -58 -56Q-120 16 -120 116Q-120 206 -60 250H60Q120 206 120 116Q120 16 58 -56"
           "Q40 -86 48 -104Q68 -136 68 -180Q68 -250 0 -250Z")
    ball = circ(130, 386, 126) + circ(92, 344, 24, PAPER) + circ(178, 340, 24, PAPER) + circ(120, 430, 24, PAPER)
    return g(fill(pin), "translate(374 252) scale(.95)") + ball


def _bugle():
    """冲锋号（团战第一个倒下）：挂旗的军号。r4：r3 的横放号 + 方旗读成铁砧——整支号斜 22°，喇叭口外翻成喇叭花形，
    管子绕一个大的空心圈回到吹嘴，旗改成下端收尖的燕尾小旗挂在直管下面。"""
    bell = fill("M320 226Q410 216 462 110Q494 118 496 250Q494 382 462 390Q410 284 320 274Z")
    tube = ln("M340 250H90", 40) + ln("M296 250Q296 110 196 110Q100 110 100 180Q100 250 170 250", 40)
    s = bell + tube + fill("M16 218L84 234V266L16 282Z") + fill("M180 266H300V400L240 470L180 400Z")
    return g(s, "rotate(-22 256 256)")


def _bomb():
    """惜技如金（整局不放大招）：一颗还没炸的炸弹（大招一直攒着）。r6：r5 的横放入鞘剑 + 蝴蝶结在 22px 读成注射器——
    换成整块的卡通炸弹：大黑球 + 斜着的引信帽 + 一小段引信和火花，球上一道纸色高光弧。"""
    s = circ(232, 300, 170) + _rr(316, 150, 96, 96, 18, INK, "rotate(45 364 198)")
    s += ln("M376 186Q404 120 456 100", 36) + ln("M150 260Q160 200 214 176", 32, PAPER)
    return s + _star_n(462, 70, 66, 26, 8)


def _shark_fin():
    """老冤家（同一个敌人杀你 5 次）：水面上绕着你转的鲨鱼鳍。r2 的训练假人读成小人（且和 game-icons 的假人撞）。"""
    s = fill("M130 380Q250 330 280 60Q330 160 420 210Q370 260 390 380Z")
    s += ln("M20 380Q70 340 120 380Q170 420 220 380Q270 340 320 380Q370 420 420 380Q460 350 492 370", 44)
    return s + ln("M60 470Q110 430 160 470Q210 510 260 470Q310 430 360 470Q410 510 460 470", 40)


def _tv_set():
    """灰屏常驻：一台空屏的老电视（兔耳天线 + 两个旋钮）——灰屏。r2 的摇椅 乙 里输给冰淇淋。"""
    s = _rr(40, 150, 432, 300, 50) + _rr(84, 192, 290, 216, 30, PAPER)
    s += circ(420, 250, 22, PAPER) + circ(420, 330, 22, PAPER) + ln("M256 150L160 40M256 150L350 40", 36)
    return s + _rr(100, 440, 60, 50, 10) + _rr(352, 440, 60, 50, 10)


def _low_battery():
    """一血之后（拿一血后崩盘）：只剩一格电的电池（开局满电，后劲没了）。r6：r5 的盆里蔫花（盆 + 弯茎 + 倒挂花头）在 22px
    读成水龙头 / 马桶——换成横放的电池：粗外壳 + 右端正极小凸头 + 左端只剩一格电；和电视（有天线和腿）分得开。"""
    return _rr(30, 140, 420, 232, 44) + _rr(76, 186, 328, 140, 18, PAPER) + _rr(444, 206, 52, 100, 16) + _rr(112, 220, 72, 72, 10)


def _basketball():
    """触底反弹（上局垫底这局第一）：篮球（砸到地上再弹起来）。r6：r5 的弹簧顶球在 22px 读成小路——换成一整颗篮球：
    大圆 + 一横一竖两道纸色缝线 + 左右两道弧形缝线。"""
    cx, cy, r, lw = 256, 256, 200, 32
    s = circ(cx, cy, r) + ln(f"M{cx} {cy - r}V{cy + r}M{cx - r} {cy}H{cx + r}", lw, PAPER)
    s += ln(f"M{cx - r * .62} {cy - r * .8}Q{cx - r * .2} {cy} {cx - r * .62} {cy + r * .8}", lw, PAPER)
    return s + ln(f"M{cx + r * .62} {cy - r * .8}Q{cx + r * .2} {cy} {cx + r * .62} {cy + r * .8}", lw, PAPER)


def _hand_saw():
    """拉锯战（领先曲线正负翻转 4 次以上）：一把手锯（拉锯，来回拉）。r6：r5 的双人大锯两头各一个把手、左右对称，在 22px
    读成骨头 / 哑铃——换成 🪚 式单把手锯：一端是带纸色握孔的大把手，锯片往另一端收窄，下缘四颗大锯齿（大到 -s 下还在），整把斜放。"""
    blade = fill("M380 150L-20 236Q-40 240 -40 262V300L380 330Z")
    teeth = "".join(fill(f"M{x} {300 + (x + 40) / 14 - 6:.0f}L{x + 45} {300 + (x + 40) / 14 + 70:.0f}L{x + 90} {300 + (x + 40) / 14 - 6:.0f}Z")
                    for x in (-30, 60, 150, 240))
    handle = fill("M360 120H500Q560 120 560 180V320Q560 390 490 390H360Z") + _rr(410, 186, 84, 140, 38, PAPER)
    return g(blade + teeth + handle, "rotate(-25 260 260) translate(-10 0) scale(.9)")


def _fishbone():
    """补刀被压（对线期补刀落后对位 50 以上）：一副鱼骨头（肉都被对面吃了，只剩骨头）。r6：r5 的空碗 + 筷子在 22px
    读成翅膀 / 汉堡——换成横放的鱼骨：右边整块鱼头（纸色眼）、一根粗脊骨、上下三对弯肋、左边燕尾鱼尾。"""
    s = ln("M110 256H380", 42) + fill("M352 144Q462 170 498 256Q462 342 352 368Q320 256 352 144Z") + circ(420, 228, 22, PAPER)
    for x in (170, 240, 310):
        s += ln(f"M{x} 256Q{x + 8} 186 {x - 34} 130", 36) + ln(f"M{x} 256Q{x + 8} 326 {x - 34} 382", 36)
    return s + fill("M128 256L20 140Q60 256 20 372Z")


def _abacus():
    """KDA：算盘（算击杀 / 死亡 / 助攻的账）。r5：r4 的满框密珠读成收音机——改成立着的算盘架：左右两根立柱带脚、顶上一根横梁，
    三根粗档，每档只有一到两颗大圆珠、珠子之间和珠子与立柱之间都留开（看得见档穿过珠子）。"""
    s = _rr(20, 20, 52, 470, 24) + _rr(440, 20, 52, 470, 24) + _rr(20, 20, 472, 44, 20) + _rr(0, 466, 110, 40, 18) + _rr(402, 466, 110, 40, 18)
    for y, xs in ((146, (160,)), (272, (204, 350)), (398, (300,))):
        s += ln(f"M60 {y}H452", 38) + "".join(circ(x, y, 50) for x in xs)
    return s


def _sinking_ship():
    """败方 MVP：船在沉，桅杆上的星旗还举着（与船共沉的船长）。r2 的船长帽读成 T 恤，也和 game-icons 的船长帽撞。"""
    s = fill("M30 220H430L370 380H100Z") + ln("M200 220V30", 36) + fill("M214 30H380L340 90L380 150H214Z") + _star_n(286, 90, 44, 18, 5, PAPER)
    s = g(s, "rotate(-22 230 260)")
    s += ln("M0 400Q70 360 130 400Q190 440 250 400Q310 360 370 400Q430 440 512 400", 56, PAPER)
    return s + fill("M0 420Q70 370 130 410Q190 450 250 410Q310 370 370 410Q430 450 512 410V512H0Z")


SEAM.update({
    # —— 排位（rk_* / hx_rk_promo）——
    # 排位征途（打排位）：带提环的指南针，"踏上征途"
    "seam-compass": ring(256, 282, 180, 56) + ring(256, 62, 34, 34) + fill("M256 150L318 282L256 414L194 282Z") + circ(256, 282, 22, PAPER),
    # 排位胜场（赢排位）：终点方格旗（r3；r2 的冠军腰带读成磁带）
    "seam-chequered-flag": _chequered_flag(),
    # 排位 MVP：竖起食指的"第一名"泡沫手套
    "seam-foam-finger": _rr(136, 214, 250, 210, 86) + _rr(150, 26, 100, 250, 50) + ln("M150 320H300", 116, PAPER) + ln("M150 320H300", 72)
    + _rr(172, 446, 190, 50, 20),
    # 排位连胜：往上走的柱状图（一路上分）；和连胜族的光火焰分开（④c r3 换物件：火炬读成火柴 / 冰淇淋，辣椒读成鞋 / 羽毛笔）
    "seam-chart-up": _chart_up(),
    # 五人成军：张开的五指手掌（r3）
    "seam-open-hand": _open_hand(),
    # 对线赢家（对线期评分压过对位）：网球拍 + 球，单打一对一（r3）
    "seam-tennis-racket": _tennis_racket(),
    # 排位翻盘：方向盘（把局面扭过来）（r6 换物件）
    "seam-steering-wheel": _steering_wheel(),
    # 十局不倒（连续 10 局少死）：锚，稳稳的
    "seam-anchor": ring(256, 70, 38, 40) + ln("M256 108V452", 52) + ln("M150 176H362", 48)
    + ln("M76 318Q96 452 256 452Q416 452 436 318", 52) + fill("M40 340L76 262L130 330Z") + fill("M472 340L436 262L382 330Z"),
    # 全胜之夜（一天排位 5 胜 0 负）：新月托着一颗星
    "seam-moon-star": circ(226, 276, 210) + circ(334, 186, 172, PAPER) + _star4c(352, 214, 104, .36),
    # —— 战报八维（rep_dim_*）：每一维一件不同的物件 ——
    # KDA：算盘（算击杀 / 死亡 / 助攻的账）（r5 重画剪影）
    "seam-abacus": _abacus(),
    # 输出：大锤
    "seam-sledgehammer": g(_rr(222, 170, 68, 320, 30) + _rr(92, 40, 328, 150, 30), "rotate(-38 256 256)"),
    # 承伤：坦克（r3）
    "seam-tank": _tank(),
    # 发育（经济）：购物车（r3）
    "seam-shop-cart": _shop_cart(),
    # 支援：雨伞（替队友撑着）
    "seam-umbrella": fill("M36 262Q36 54 256 54Q476 54 476 262Q422 222 366 262Q312 222 256 262Q200 222 146 262Q90 222 36 262Z")
    + ln("M256 30V54M256 250V410Q256 470 204 470Q156 470 156 424", 48),
    # 控制：鸟笼（r3）
    "seam-birdcage": _birdcage(),
    # 地图控制：地图定位针
    "seam-map-pin": fill("M256 484C184 372 86 300 86 196A170 170 0 0 1 426 196C426 300 328 372 256 484Z") + circ(256, 196, 68, PAPER),
    # 存活：救生圈
    "seam-lifebuoy": ring(256, 256, 166, 116) + ln("M108 108L176 176M336 176L404 108M108 404L176 336M336 336L404 404", 48, PAPER),
    # —— 战报曲线 / 总评 ——
    # 曲线不坠：一直平飞的纸飞机
    "seam-paper-plane": fill("M28 262L484 54L304 472L236 316Z") + ln("M462 76L246 304", 40, PAPER) + fill("M236 316L196 448L300 360Z"),
    # 拉锯战：手锯（来回拉）（r6 换物件）
    "seam-hand-saw": _hand_saw(),
    # 绝境回响（大比分落后仍赢）：从深坑里伸上来的梯子（r3；r2 的绳梯和纸飞机 / 翻饼锅在 乙 里互换）
    "seam-pit-ladder": _pit_ladder(),
    # 触底反弹（上局垫底这局第一）：篮球（触底再弹起来）（r6 换物件）
    "seam-basketball": _basketball(),
    # 无短板：木桶（木桶没有短板）
    "seam-barrel": fill("M126 40H386Q476 256 386 472H126Q36 256 126 40Z") + ln("M86 140Q256 166 426 140M86 372Q256 346 426 372", 40, PAPER),
    # 近乎完美：一颗切好的宝石（明亮式，不是菱形容器）
    "seam-gem": fill("M136 72H376L480 196L256 470L32 196Z") + ln("M60 196H452", 36, PAPER) + ln("M200 80L164 196M312 80L348 196", 32, PAPER),
    # 全面压制：熨斗（r3）
    "seam-flat-iron": _flat_iron(),
    # 到手的又飞了（经济领先却输）：飞走的鸭子（到手的鸭子飞了）（④c 换物件）
    "seam-flying-duck": _flying_duck(),
    # 躺着也赢：床上躺着一个人（④c 换物件）
    "seam-bed": _bed(),
    # 对线噩梦（对线期被单杀）：蝙蝠（r3）
    "seam-bat": _bat(),
    # 他又来了（连续 3 局被同一对位单杀）：回旋镖——又回来了
    "seam-boomerang": ln("M66 140Q250 120 304 196Q348 262 382 446", 104),
    # 龙没了（打野被偷龙）：龙头（r6 换物件，④c 重画剪影）
    "seam-dragon-head": _dragon_head(),
    # 冲锋号（团战第一个倒下）：挂旗的军号（r4 重画剪影）
    "seam-bugle": _bugle(),
    # 先走一步（一局 3 次团战第一个倒下）：保龄球 + 球瓶（④c 重画剪影）
    "seam-bowling": _bowling(),
    # 老冤家（同一个敌人杀你 5 次）：鲨鱼鳍（r3）
    "seam-shark-fin": _shark_fin(),
    # 灰屏常驻（四分之一时间在等复活）：空屏的老电视（r3）
    "seam-tv-set": _tv_set(),
    # 一血之后（拿一血后崩盘）：只剩一格电的电池（r6 换物件）
    "seam-low-battery": _low_battery(),
    # 败方 MVP：举着星旗下沉的船（r3）
    "seam-sinking-ship": _sinking_ship(),
    # 补刀被压：鱼骨头（只剩骨头）（r6 换物件）
    "seam-fishbone": _fishbone(),
    # 手比脑快（一局放 600 次技能）：街机摇杆
    "seam-joystick": fill("M64 368H448L420 476H92Z") + ln("M220 368V190", 48) + circ(220, 130, 82) + _ell(380, 340, 56, 30),
    # 惜技如金（整局不放大招）：没炸的炸弹（大招一直攒着）（r6 换物件）
    "seam-bomb": _bomb(),
})


# ---------- ④c-1（海克斯大乱斗的海克斯成就，seamstress/ach_expand3.py）5 个新族的自绘字形 ----------
# 和 ④b r6 同一条教训：徽章里字形只有约 22px，只用一整块剪影、一眼能叫出名字的物件；比喻交给名字和条件说明。
# 和海克斯大乱斗已有的 5 件（拉炮 / 电吉他 / 气球 / 链环 / 插头）以及别的族的物件都不重复。设计记录：icons-ach-4c/。


def _marble_jar():
    """海克斯收藏（本期选过 10 / 100 种不同的海克斯）：一罐弹珠（一颗颗攒起来的收藏）。④c r2 换物件：邮票的齿孔在 22px 糊掉，读成相框 / 照片。
    宽盖 + 瓶口 + 粗壁圆角罐身，罐底堆着三颗弹珠（连成一团、上缘鼓包），和罐壁之间留 ≥ 40 的纸色缝。"""
    s = _rr(132, 20, 248, 74, 20) + _rr(168, 88, 176, 34, 0)
    s += f'<rect x="96" y="134" width="320" height="352" rx="74" fill="none" stroke="{INK}" stroke-width="44"/>'
    return s + "".join(circ(x, y, 50) for x, y in ((206, 394), (306, 394), (256, 312)))


def _cherries():
    """撞款（你和队友选了同一个海克斯并获胜）：一对樱桃（🍒，一模一样、梗连在一起的一对）。
    ④c r3 换物件：两件 T 恤叠着读成拼图块（r1），并排读成胸罩 / 望远镜（r2）。两颗一样大的圆果 + 倒 V 的梗 + 顶上一片叶子。"""
    return circ(150, 382, 104) + circ(362, 382, 104) + ln("M150 290Q170 150 262 56M362 290Q330 150 262 56", 40) \
        + fill("M262 60Q330 -6 440 30Q380 110 262 60Z")


def _diamond_ring():
    """本命海克斯（同一个海克斯赢 10 局）：钻戒（认定这一个）。粗戒圈 + 顶上一颗大切面钻，钻和戒圈之间一圈纸色缝。"""
    gem = "M256 262L96 136L166 40H346L416 136Z"
    s = ring(256, 362, 118, 58) + f'<path d="{gem}" fill="{PAPER}" stroke="{PAPER}" stroke-width="68" stroke-linejoin="round"/>'
    return s + fill(gem) + ln("M110 136H402", 30, PAPER)


def _pinwheel():
    """四人同款（全场 4 个以上的玩家选了同一个海克斯）：纸风车（四片一模一样的叶片转成一圈）。
    ④c r3 换物件：r1 田字四件小 T 恤读成望远镜，r2 印着大 4 的球衣读成房子。四叶草最直接，但幸运系的族已经用了三叶 / 四叶草，不再用。
    四片同样的叶片 + 纸色轴心 + 粗棍，一整块剪影；和撞款（一对樱桃）、海克斯收藏（一罐弹珠）分得开。"""
    vane = "M0 0L0 -200Q110 -170 120 -60Z"
    s = ln("M256 256V500", 48) + "".join(f'<path d="{vane}" fill="{INK}" transform="translate(256 220) rotate({a})"/>' for a in (0, 90, 180, 270))
    return s + circ(256, 220, 30, PAPER) + circ(256, 220, 14)


def _traffic_light():
    """三个就够（只选了 3 个海克斯就赢了）：红绿灯——三盏灯就够了。圆角灯箱 + 三个纸色灯孔 + 底下灯杆。"""
    return _rr(150, 20, 212, 430, 70) + _rr(226, 440, 60, 70, 10) + "".join(circ(256, y, 50, PAPER) for y in (110, 235, 360))


SEAM.update({
    # 海克斯收藏：一罐弹珠（攒起来的收藏）（④c r2 换物件：邮票读成相框）
    "seam-marble-jar": _marble_jar(),
    # 撞款：一对樱桃（一模一样的一对）（④c r3 换物件：两件 T 恤读成拼图块 / 胸罩 / 望远镜）
    "seam-cherries": _cherries(),
    # 本命海克斯：钻戒（认定这一个）
    "seam-diamond-ring": _diamond_ring(),
    # 四人同款（隐藏）：纸风车（四片一样的叶片）（④c r3 换物件：四件小 T 恤读成望远镜，4 号球衣读成房子）
    "seam-pinwheel": _pinwheel(),
    # 三个就够：红绿灯（三盏灯）
    "seam-traffic-light": _traffic_light(),
})


# ---------- 海克斯图鉴（codex，id = kiwi_aug_{赛季}_{海克斯 id}_{等级}，族 kiwi_aug）的通用占位字形 ----------
# 每个海克斯的专属字形等海克斯表；在那之前整族共用这一枚。I / II / III 不靠字形区分，靠 badge.js 的等级小牌（o.level）。
# 一整块剪影：斜立的长菱形晶片（左上一片纸色切面）+ 右上一颗分开的四芒星；和 seam-gem（宽的明亮式切割）、
# seam-diamond-ring（戒圈 + 钻）、crystal-cluster（晶簇）、cut-diamond 的外轮廓都不同。没有竖条纹（不和等级小牌的罗马数字打架）。


def _spark_crystal():
    """海克斯图鉴（通用占位）：带一颗火花的晶片——一块海克斯能量结晶。设计记录：seamstress-design/codex-badge/。
    两端尖的长菱形晶片斜立（-14°），左上一片纸色三角切面；右上一颗分开的四芒星（22px 下磨成小菱形火花）。
    试过的：六棱晶柱 + 切面条（40px 读成眼睛）、三面棱线（裂成三根竖条，和等级小牌的罗马数字打架）、尖帽 V 线（读成笑脸）。"""
    cx, hw = 212, 150
    s = fill(f"M{cx} 8L{cx + hw} 250L{cx} 504L{cx - hw} 250Z") + fill(f"M{cx - 4} 92L{cx - 70} 236H{cx - 4}Z", PAPER)
    return f'<g transform="rotate(-14 {cx} 256)">{s}</g>' + _star4c(432, 88, 96, .40)


SEAM.update({
    # 海克斯图鉴（kiwi_aug_*）：通用占位，带火花的菱形晶片
    "seam-spark-crystal": _spark_crystal(),
})



# ---------- ④c-2（海克斯大乱斗每季 11 条，seamstress/ach_expand3.py season_rows）4 个新族的自绘字形 ----------
# 族 kiwi_tier_{silver,gold,prism}@季 / kiwi_codex@季，映射按去掉 @季 的键。三个常客族只差海克斯稀有度，每族的三级都落在同一个
# 徽章档（银 = 圆、金 = 六边形、棱彩 = 扇贝边），档位由徽章外形 + 颜色表达，所以三族共用一枚银餐盖（PM 12-19 定；
# gen_hof_icons.SHARED_OK_TIER_ONLY）。r1 / r2 试过的金元宝 / 彩虹 / 金鱼 / 迪斯科球都已删去。
# 都是一整块剪影，和 ④c-1 的弹珠罐 / 樱桃 / 钻戒 / 风车 / 红绿灯、图鉴占位晶片以及别的族的物件都不重复。设计记录：icons-ach-4c2/。


def _cloche():
    """银光 / 金光 / 棱彩常客（本季累计选 N 次白银 / 黄金 / 棱彩海克斯）：银餐盖（餐厅常客的银器）。半球形盖子 + 顶上小钮 + 底下托盘；答「服务铃」也算对。"""
    return fill("M60 380A196 196 0 0 1 452 380Z") + circ(256, 150, 40) + _rr(20, 396, 472, 56, 28)


def _open_book():
    """海克斯小有所成 / 了然于胸（本季 10 / 30 个海克斯的图鉴到 I 级）：摊开的书（图鉴 = 一本图册，翻熟了）。
    两页上缘向中缝下凹，中缝一道纸色线。和学士帽（升满级）、知识之礼（双手 + 书）分开。"""
    return fill("M256 140Q160 70 30 90V400Q160 380 256 450Q352 380 482 400V90Q352 70 256 140Z") + ln("M256 150V440", 30, PAPER)


SEAM.update({
    # 银光 / 金光 / 棱彩常客：银餐盖（④c-2，三族共用）
    "seam-cloche": _cloche(),
    # 海克斯小有所成 / 了然于胸：摊开的书（④c-2）
    "seam-open-book": _open_book(),
})


# ---------- 名人堂称号：每个称号一枚自己的冲章（George 12-21：同题材也要差异化；立意表 hof-report-skins/icon-pilot/CONCEPTS.md） ----------
# 映射在 hof_icon_map.TITLE_GLYPHS（键 = 称号 id）。这里只放图标库里没有合适剪影、需要自绘的 26 枚。
def _tp(cx, cy, r, a):
    import math
    return cx + r * math.sin(math.radians(a)), cy - r * math.cos(math.radians(a))


def _trr(x, y, w, h, r, c=INK):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{c}"/>'


def _ward_head(cx, cy):
    """守卫杆顶：竖向菱形灯头（不画眼睛，CONCEPTS 禁用全视之眼）。"""
    return fill(f"M{cx} {cy - 110}L{cx + 70} {cy}L{cx} {cy + 110}L{cx - 70} {cy}Z")


def _snowflake(cx, cy, r, w=34):
    out = ""
    for a in (0, 60, 120):
        x0, y0 = _tp(cx, cy, r, a)
        x1, y1 = _tp(cx, cy, r, a + 180)
        out += ln(f"M{x0:.0f} {y0:.0f}L{x1:.0f} {y1:.0f}", w)
    return out


def _bridge(y_top, y_bot, arch_r):
    """拱桥：拱起的桥身 + 半圆拱洞（深渊行者 / 乱斗之王成对用）。"""
    return (fill(f"M24 {y_bot}V{y_top + 20}Q256 {y_top - 70} 488 {y_top + 20}V{y_bot}Z")
            + fill(f"M{256 - arch_r} {y_bot + 2}V{y_bot - 30}A{arch_r} {arch_r} 0 0 1 {256 + arch_r} {y_bot - 30}V{y_bot + 2}Z", PAPER))


def _crown3(cx, cy, w, h):
    """三尖冠 + 三颗珠 + 冠带。"""
    x0, x1 = cx - w / 2, cx + w / 2
    d = (f"M{x0} {cy}L{x0 - 10} {cy - h}L{cx - w / 4} {cy - h * .45}L{cx} {cy - h * 1.1}L{cx + w / 4} {cy - h * .45}"
         f"L{x1 + 10} {cy - h}L{x1} {cy}Z")
    return (fill(d) + circ(x0 - 10, cy - h - 18, 30) + circ(cx, cy - h * 1.1 - 18, 34) + circ(x1 + 10, cy - h - 18, 30)
            + _trr(x0 - 6, cy - 4, w + 12, 54, 14))

SEAM.update({
    # 河道哨兵：守卫杆立在河道波纹上
    "seam-ward-river": (_ward_head(256, 140) + _trr(228, 160, 56, 210, 12)
                        + ln("M40 400Q98 360 156 400T272 400T388 400T504 400", 44) + ln("M40 474Q98 434 156 474T272 474T388 474T504 474", 44)),
    # 守线人：一面盾立在一条横线上
    "seam-shield-line": fill("M256 40L420 92V230Q420 352 256 420Q92 352 92 230V92Z") + ln("M256 110V340", 30, PAPER) + _trr(20, 440, 472, 48, 24),
    # 深渊行者：一座拱桥 + 落雪（极地大乱斗）；乱斗之王 = 同一座桥 + 冠
    "seam-snow-bridge": _bridge(310, 480, 104) + _snowflake(130, 130, 70) + _snowflake(330, 90, 54) + _snowflake(410, 210, 46),
    # 战团：三面并排小旗（中间最高）
    "seam-three-pennants": ''.join(ln(f"M{x} 480V{y}", 34) + fill(f"M{x} {y}L{x + 118} {y + 50}L{x} {y + 100}Z") for x, y in ((70, 150), (210, 50), (350, 150))),
    # 五人同心：五根线汇成一股
    "seam-five-to-one": (''.join(ln(f"M{x} 40Q{x} 160 256 236", 34) for x in (50, 150, 256, 362, 462))
                         + circ(256, 246, 58) + ln("M256 290L226 330L286 370L226 410L286 450L256 490", 50)),
    # 圣愈：双手捧一滴光
    "seam-cupped-drop": (fill("M256 40Q330 140 330 196A74 74 0 0 1 182 196Q182 140 256 40Z")
                         + fill("M30 300Q60 300 90 340L256 420L422 340Q452 300 482 300Q470 420 380 470H132Q42 420 30 300Z") + ln("M256 330V480", 26, PAPER)),
    # 午夜之刃：新月 + 竖刃（刃压月，中间一道底色分隔，SPEC §2）
    "seam-moon-blade": (circ(230, 256, 220) + circ(300, 220, 186, PAPER) + ln("M300 350V120L340 40L380 120V350Z", 56, PAPER)
                        + fill("M340 40L380 120V340H300V120Z") + _trr(256, 336, 168, 46, 20) + _trr(320, 382, 40, 76, 12) + circ(340, 470, 30)),
    # 合围：收紧的套索
    "seam-lasso": (f'<ellipse cx="256" cy="190" rx="210" ry="130" fill="none" stroke="{INK}" stroke-width="54"/>'
                   + ln("M330 300Q300 380 360 420T340 500", 48) + circ(318, 316, 52)),
    # 棱光：三棱镜分出光束
    "seam-prism": (fill("M200 80L360 400H40Z") + fill("M200 190L280 350H120Z", PAPER) + ln("M20 250L170 250", 40)
                   + ln("M300 240L496 150", 40) + ln("M310 280L496 260", 40) + ln("M320 320L496 370", 40)),
    # 海克斯狂徒：三层嵌套的六角
    "seam-hex-nest": (fill("M256 24L456 140V372L256 488L56 372V140Z") + fill("M256 104L386 180V332L256 408L126 332V180Z", PAPER)
                      + fill("M256 160L338 208V304L256 352L174 304V208Z") + fill("M256 220L286 238V274L256 292L226 274V238Z", PAPER)),
    # 束缚者：两节锁链 + 一把挂锁
    "seam-chain-lock": (f'<ellipse cx="150" cy="170" rx="110" ry="70" transform="rotate(-35 150 170)" fill="none" stroke="{INK}" stroke-width="54"/>'
                        + f'<ellipse cx="330" cy="130" rx="110" ry="70" transform="rotate(25 330 130)" fill="none" stroke="{INK}" stroke-width="54"/>'
                        + ln("M250 230A70 70 0 0 1 390 230V290", 50) + ln("M250 230V290", 50) + _trr(190, 270, 260, 220, 40)
                        + circ(320, 360, 30, PAPER) + _trr(306, 370, 28, 70, 10, PAPER)),
    # 势不可挡：顺坡滚下的巨石 + 速度线（不用冲车，和破城者分开）
    "seam-rolling-boulder": (fill("M20 490L492 330V490Z") + circ(300, 220, 150) + ln("M220 140Q300 190 290 300", 28, PAPER)
                             + ln("M40 140H120M20 220H110M40 300H120", 40)),
})


# r2（盲测 52/105 + reviewer 审图后重画）：读不出的、和同组撞的、和立意不符的重画（George 12-21）
def _chev(cx, y, w, t):
    """军衔 V（新兵一道、老兵三道）。"""
    return ln(f"M{cx - w} {y - w * .55:.0f}L{cx} {y}L{cx + w} {y - w * .55:.0f}", t)


def _dagger(rot):
    return (f'<g transform="rotate({rot} 256 256)">' + fill("M256 20L300 120V300H212V120Z") + _trr(160, 296, 192, 44, 18)
            + _trr(230, 340, 52, 110, 14) + circ(256, 474, 32) + '</g>')


def _radiant_crown():
    """五杀之王：五根放射长尖、尖上各一颗珠的光冠。"""
    s = _trr(90, 390, 332, 80, 24)
    for a in (-56, -28, 0, 28, 56):
        tx, ty = _tp(256, 470, 400 if a == 0 else 360, a)
        l, r = _tp(256, 470, 90, a - 14), _tp(256, 470, 90, a + 14)
        s += fill(f"M{l[0]:.0f} {l[1]:.0f}L{tx:.0f} {ty:.0f}L{r[0]:.0f} {r[1]:.0f}Z") + circ(tx, ty, 30)
    return s


def _laurel_star():
    """峡谷之星：两枝桂叶环着一颗大五角星。"""
    import math
    s = ""
    for side in (-1, 1):
        for a in (200, 235, 270, 305):
            ang = math.radians(a if side < 0 else 540 - a)
            x, y = 256 + 200 * math.cos(ang), 290 + 200 * math.sin(ang)
            s += f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="52" ry="30" transform="rotate({(a + 90) if side < 0 else (450 - a):.0f} {x:.0f} {y:.0f})" fill="{INK}"/>'
    s += ln("M80 380Q256 560 432 380", 38)
    pts = [_tp(256, 250, 150 if k % 2 == 0 else 62, k * 36) for k in range(10)]
    return s + fill("M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in pts) + "Z")

SEAM.update({
    "seam-v-sprout": (ln("M256 330V180", 44) + fill("M256 200Q160 210 110 120Q90 70 110 50Q200 60 240 130Q256 160 256 200Z")
                      + fill("M256 220Q350 230 400 150Q420 100 400 80Q310 90 272 150Q256 180 256 220Z") + _chev(256, 470, 190, 52)),
    "seam-helm-chevrons": (fill("M60 250Q60 40 256 40Q452 40 452 250Z") + _trr(30, 230, 452, 50, 24) + fill("M300 40L330 110L370 60Z", PAPER)
                           + _chev(256, 360, 150, 38) + _chev(256, 425, 150, 38) + _chev(256, 490, 150, 38)),
    "seam-horn-spear": (fill("M80 470Q40 300 140 170Q240 60 420 40Q300 110 240 210Q180 320 200 470Z")
                        + ln("M110 70L440 450", 96, PAPER) + ln("M130 90L430 440", 42) + fill("M70 20L200 60L110 150Z")),
    "seam-heart-pin": (heart(256, 230, 1.12) + ln("M300 170L400 50", 26) + circ(410, 44, 42)
                       + ln("M150 230Q256 300 362 230", 22, PAPER, ' stroke-dasharray="30 34"')
                       + ln("M30 440Q140 400 256 440T482 440", 40) + ln("M100 500Q180 470 256 500T412 500", 30)),
    "seam-cuirass": (fill("M120 50L200 80Q256 130 312 80L392 50L470 110L420 210Q410 330 440 470H72Q102 330 92 210L42 110Z")
                     + ln("M256 170V460", 26, PAPER) + ln("M120 300Q256 340 392 300", 24, PAPER)),
    "seam-tarot-moon": (_trr(96, 30, 320, 452, 36) + _trr(140, 74, 232, 364, 14, PAPER) + circ(256, 250, 100) + circ(300, 220, 86, PAPER)
                        + circ(256, 120, 20) + circ(256, 390, 20)),
    "seam-crossed-daggers": _dagger(-40) + f'<g transform="rotate(40 256 256)">{ln("M256 30V300", 120, PAPER)}</g>' + _dagger(40),
    "seam-shadow-dagger": (fill("M256 20L316 110V330H196V110Z") + fill("M256 70L286 120V310H256Z", PAPER) + _trr(140, 320, 232, 46, 20)
                           + _trr(226, 366, 60, 96, 14) + circ(256, 474, 30)),
    "seam-pine-rock": (fill("M256 30L360 160H152Z") + fill("M256 110L400 270H112Z") + _trr(234, 250, 44, 120, 10)
                       + fill("M20 490L90 350L200 330L256 380L320 320L430 340L492 490Z") + ln("M256 380L240 490", 30, PAPER)),
    "seam-bow-hunt": (ln("M150 40Q340 256 150 472", 46) + ln("M150 40L150 472", 14) + ln("M70 256H470", 30) + fill("M500 256L420 210L440 256L420 302Z")
                      + fill("M80 256L40 220V292Z") + fill("M330 90Q420 40 480 70Q450 150 360 150Q330 130 330 90Z")),
    "seam-butterfly-cocoon": (fill("M256 210Q180 60 70 70Q40 160 120 230Q60 290 120 330Q200 330 256 240Z")
                              + fill("M256 210Q332 60 442 70Q472 160 392 230Q452 290 392 330Q312 330 256 240Z") + ln("M256 150V300", 34)
                              + fill("M170 400Q256 370 342 400L310 500H202Z") + ln("M170 400L210 380L240 410L280 380L310 410L342 400", 26, PAPER)),
    "seam-iron-wall": (_trr(30, 70, 452, 400, 20) + ln("M30 200H482M30 335H482", 22, PAPER) + ln("M180 70V200M330 200V335M180 335V470", 22, PAPER)
                       + ''.join(circ(x, y, 14, PAPER) for x in (70, 440) for y in (110, 160, 245, 295, 375, 430))),
    "seam-lance-pennant": (fill("M256 20L320 330H192Z") + f'<ellipse cx="256" cy="340" rx="140" ry="40" fill="{INK}"/>' + _trr(226, 360, 60, 140, 20)
                           + fill("M282 90L470 140L282 200Z")),
    # 乱斗之王：拱桥（大拱洞）上一顶冠 + 两片雪花（r5：原来桥太扁，读成王座 / 冠垫）
    "seam-bridge-crown": (_crown3(256, 250, 200, 130) + _bridge(330, 500, 96) + _snowflake(70, 110, 56, 30) + _snowflake(442, 110, 56, 30)),
    "seam-radiant-crown": _radiant_crown(),
    "seam-harp4": (ln("M100 470V100Q100 40 160 60Q300 120 420 300Q440 360 430 470", 52) + _trr(80, 440, 380, 52, 20)
                   + ''.join(ln(f"M{x} {y}V440", 34) for x, y in ((166, 110), (244, 140), (322, 200), (400, 290)))),
    "seam-laurel-star": _laurel_star(),
    "seam-sun-moon": (fill("M256 96A160 160 0 0 0 256 416Z")
                      + ''.join(ln("M{:.0f} {:.0f}L{:.0f} {:.0f}".format(*_tp(256, 256, 200, a), *_tp(256, 256, 250, a)), 40) for a in (-150, -120, -90, -60, -30))
                      + fill("M280 96A160 160 0 0 1 280 416A90 140 0 0 0 280 96Z")),
    "seam-ge-moon": (circ(130, 140, 100) + circ(172, 112, 88, PAPER) + ln("M40 490L420 110", 44)
                     + fill("M290 240L400 130L500 250L470 300L420 280Z") + fill("M400 110L496 16L470 136Z")),
    # 终裁之剪：张开的大剪刀，刃加宽、把手环分开（旧 seam-scissors-open 在 22px 下两个环糊成一团）
    "seam-final-shears": ('<g transform="rotate(-45 256 256) translate(0 20)">' + fill("M232 250L262 10L300 250Z") + fill("M266 252L400 30L330 270Z")
                          + ln("M250 260L200 330", 44) + ln("M300 260L330 330", 44) + ring(180, 384, 62, 42) + ring(350, 384, 62, 42)
                          + circ(278, 252, 24, PAPER) + '</g>'),
})


# r3（盲测 73/105 后重画：读成雪人/头盔/斧头/火把/哑铃的几枚）。同名旧条目已删掉。
def _lantern(cx, cy):
    """立着的灯（斥候被剪断的那盏）。"""
    return (ring(cx, cy - 190, 30, 26) + fill(f"M{cx - 70} {cy - 150}H{cx + 70}L{cx + 100} {cy - 100}H{cx - 100}Z")
            + _trr(cx - 90, cy - 100, 180, 200, 24) + _trr(cx - 46, cy - 60, 92, 120, 30, PAPER) + fill(f"M{cx} {cy - 40}Q{cx + 30} {cy} {cx} {cy + 40}Q{cx - 30} {cy} {cx} {cy - 40}Z")
            + _trr(cx - 110, cy + 100, 220, 44, 16))


SEAM.update({
    # 斥候：被一剪两断、歪倒的灯（排掉对方的眼；掌灯人是立着的灯）
    "seam-lantern-out": (f'<g transform="rotate(-24 256 300)">{_lantern(256, 300)}</g>' + ln("M60 330L470 180", 56, PAPER)),
    # 再起：一整块蛋形不倒翁（带笑脸、腰带），斜着晃 + 地面弧和一道摆动弧（两圆叠起来会读成雪人）
    "seam-tumbler": (f'<g transform="rotate(14 256 470)">' + fill("M256 40C340 40 372 110 352 190C440 240 450 470 256 470C62 470 72 240 160 190C140 110 172 40 256 40Z")
        + circ(256, 140, 66, PAPER) + circ(232, 132, 14) + circ(280, 132, 14) + ln("M234 168Q256 182 278 168", 12)
        + ln("M150 300Q256 340 362 300", 22, PAPER) + '</g>' + ln("M30 490Q256 440 482 490", 26) + ln("M60 200Q30 280 60 360", 30)),
    # 神盾：一圈护罩泡泡 + 罩里的盾 + 一道高光（半球罩会读成头盔/餐盖）
    "seam-dome": (ring(256, 266, 200, 40) + fill("M256 170L340 202V270Q340 336 256 376Q172 336 172 270V202Z")
        + ln("M130 210A140 140 0 0 1 210 132", 26)),
    # 全歼：计数「正」字的五划（四竖 + 一道斜划）
    "seam-tally5": ''.join(_trr(x, 70, 52, 372, 26) for x in (96, 186, 276, 366)) + ln("M50 400L470 120", 56, PAPER) + ln("M60 390L460 130", 48),
    # 中路主宰：沿中路对角线斜放的十字球权杖（顶上的冠会读成火把）
    "seam-scepter-mid": (ln("M60 460L290 230", 50) + ring(340, 180, 70, 40) + ln("M296 136L384 224", 26)
        + ln("M390 130L460 60", 30) + ln("M400 40L480 120", 30) + f'<g transform="rotate(45 262 258)">{_trr(196, 238, 132, 40, 16)}</g>' + circ(56, 464, 40)),
    # 力挽狂澜：锚抵住卷起的巨浪
    "seam-anchor-wave": (fill("M20 490V360Q60 250 170 240Q260 240 270 320Q240 290 210 300Q180 320 210 360Q300 380 380 320Q440 280 492 300V490Z")
        + ring(330, 70, 36, 30) + ln("M330 110V380", 44) + ln("M260 170H400", 36) + ln("M220 330Q250 410 330 410Q410 410 440 330", 44)),
})


# PM 审稿（12-21）：宗师 / 钻石的字形不和不相干的成就共用。赌桌之鲨原来的鲨鱼鳍是成就「老冤家」的徽章，另画一枚。
def _poker_chip(cx, cy, r):
    """筹码：实心圆 + 内圈 + 六个边缘刻口。"""
    import math
    s = circ(cx, cy, r) + ring(cx, cy, r * .62, r * .16, PAPER)
    for i in range(6):
        a = math.radians(i * 60 + 30); x, y = cx + r * .86 * math.cos(a), cy + r * .86 * math.sin(a)
        s += f'<g transform="rotate({i * 60 + 120} {x:.0f} {y:.0f})">' + _trr(x - r * .12, y - r * .1, r * .24, r * .2, 4, PAPER) + '</g>'
    return s


SEAM.update({
    # 赌桌之鲨：破水的鲨鱼鳍（后缘内凹、尖朝后，不读成帆）+ 一枚筹码
    "seam-shark-chip": (fill("M60 350C130 230 230 90 380 40C300 130 290 250 340 350Z")
                        + ln("M30 360Q90 330 150 360Q210 390 270 360Q330 330 390 360", 36) + ln("M30 450Q90 420 150 450Q210 480 270 450", 36)
                        + circ(392, 400, 112, PAPER) + _poker_chip(392, 400, 96)),
})


# r4（PM 12-21 按 SPEC §5.12 重测：判读 82 / 105、同题材分辨冠 / 盾 / 塔三组 < 80%）。读成尺子、鼓、网格大脑、木桶的几枚按立意表（CONCEPTS.md）重画；
# 同名旧条目已删。兽牙、抛硬币、翻角牌、龙翼自画两轮都读不出，改用图标库（fangs / coinflip / card-random / bat-wing）。
def _poly(ps):
    return "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in ps) + "Z"


def _notched_sword():
    """五杀之刃：斜放的长剑，刃口五道缺刻。"""
    s = fill("M220 -20L292 -20L306 330H206Z") + _trr(110, 330, 292, 54, 22) + _trr(226, 380, 60, 100, 16) + circ(256, 500, 36)
    s += ''.join(fill(f"M310 {y}L262 {y + 22}L310 {y + 44}Z", PAPER) for y in (20, 80, 140, 200, 260))
    return f'<g transform="rotate(40 256 256)">{s}</g>'


SEAM.update({
    # 五杀之刃：剑刃上五道刻痕（原 rune-sword 读成笛子 / 尺子）
    "seam-sword-notch5": _notched_sword(),
    # 庄家：错开摞起的一叠筹码 + 正面一枚大筹码（原三层椭圆读成鼓）
    "seam-chip-stack": (''.join(_trr(60 + dx, y, 250, 52, 22) + ln(f"M{110 + dx} {y + 4}V{y + 48}M{185 + dx} {y + 4}V{y + 48}M{260 + dx} {y + 4}V{y + 48}", 18, PAPER)
                                for dx, y in ((0, 420), (24, 356), (-10, 292), (14, 228))) + circ(372, 226, 130, PAPER) + _poker_chip(372, 226, 112)),
    # 百相：大侧脸剪影 + 三道马赛克切线（原满格方格读成网格大脑）
    "seam-face-grid": (fill("M150 490V400Q90 360 100 260Q110 80 270 50Q420 40 450 190L490 290L450 300Q460 330 440 340Q460 360 420 380Q380 390 340 380V490Z")
                       + ln("M100 330L330 100M180 480L460 200", 18, PAPER) + ln("M120 140L460 480", 18, PAPER)),
    # 加冕者：王冠放在带流苏的冠垫上（冠垫要大，不然和桥上冠、光冠混）
    "seam-crown-cushion": (_crown3(256, 250, 260, 170) + fill("M60 340Q256 300 452 340L470 430Q256 470 42 430Z")
                           + ln("M60 430L40 490M452 430L472 490", 22) + circ(40, 490, 22) + circ(472, 490, 22) + ln("M90 380Q256 350 422 380", 14, PAPER)),
    # 不败：镜面纹章盾 + 两道斜高光 + 七颗铆钉（和神盾的护罩圈分开）
    "seam-mirror-shield": (fill("M256 30L450 90V250Q450 400 256 490Q62 400 62 250V90Z") + ln("M150 150L330 110", 30, PAPER) + ln("M140 220L220 200", 22, PAPER)
                           + ''.join(circ(x, y, 15, PAPER) for x, y in ((256, 62), (110, 110), (402, 110), (96, 250), (416, 250), (160, 390), (352, 390)))),
    # 执盾者：正面圆盾 + 中心盾凸 + 一圈铆钉（原木板条圆盾读成木桶）
    "seam-round-boss": (circ(256, 256, 236) + ring(256, 256, 186, 20, PAPER) + circ(256, 256, 70, PAPER) + circ(256, 256, 48)
                        + ''.join(circ(*_tp(256, 256, 211, a), 12, PAPER) for a in range(0, 360, 45))),
})


# r5（第二次重测：千刃读成莲花、交叉旗读成画架 / 斧、纺锤读成箭束、八边形读成船舵、攻城槌读成缝纫机、虚空之冠和五杀之王互换）。
def _knife(a):
    """千刃的一把：尖刃 + 护手 + 握柄，绕扇轴转 a 度（五把带护手的刀比七片细刃好认）。"""
    return (f'<g transform="rotate({a} 256 470)">' + fill("M256 40Q300 120 290 250H222Q212 120 256 40Z") + _trr(206, 250, 100, 30, 12)
            + _trr(236, 280, 40, 90, 12) + '</g>')


def _flag_on_pole():
    """百战之交的一面：杆头圆球 + 向内飘的旗面 + 旗面上一道折痕。"""
    return (ln("M130 500L330 40", 34) + circ(336, 28, 28) + fill("M330 70Q400 50 470 80Q430 120 492 170Q410 150 300 170Z")
            + ln("M320 120Q400 110 456 128", 16, PAPER))


def _octa_star():
    """八维至臻：八边形外框 + 框里一颗八角星（八项都顶到头）。不画辐条和顶点圆点（会读成船舵、齿轮）。"""
    o = [_tp(256, 256, 230, a + 22.5) for a in range(0, 360, 45)]
    st = [_tp(256, 256, 200 if k % 2 == 0 else 120, k * 22.5) for k in range(16)]
    return ln(_poly(o), 30) + fill(_poly(st))


SEAM.update({
    # 千刃：五把带护手的刀扇形展开，扇轴一颗铆钉
    "seam-blade-fan": ''.join(_knife(a) for a in (-60, -30, 0, 30, 60)) + circ(256, 470, 40),
    # 百战之交：两面交叉的旗（杆头圆球、旗面有折痕）
    "seam-crossed-flags": _flag_on_pole() + f'<g transform="translate(512 0) scale(-1 1)">{_flag_on_pole()}</g>',
    # 命运编织者：纺锤（缠线的梭形 + 锭盘）+ 从顶上抽出的一根命运线
    "seam-spinning-wheel": (ln("M256 30V500", 34) + fill("M256 70Q400 200 256 330Q112 200 256 70Z") + ln("M170 170L340 140M160 240L350 210", 28, PAPER)
                            + _trr(120, 380, 272, 60, 30) + ln("M256 40Q380 0 470 80Q500 140 440 170", 32)),
    "seam-octa-radar": _octa_star(),
    # 破城者：攻城槌（圆木 + 两道铁箍 + 铁头，不画支架）撞向开裂的城门，撞击处两道冲击线
    "seam-ram-gate": (fill("M280 490V170Q385 60 490 170V490Z") + ln("M385 110V490", 26, PAPER) + ln("M320 220L362 280L326 330L370 400", 26, PAPER)
                      + _trr(0, 240, 220, 90, 44) + fill("M220 228L276 250V320L220 342Z") + ln("M80 240V330M150 240V330", 30, PAPER)
                      + ln("M270 190L236 150M270 380L236 420", 30)),
    # 虚空之冠：王冠 + 冠带上一只虚空之眼 + 两侧弯角（和五杀之王的光冠分开）
    "seam-horn-crown": (_trr(110, 360, 292, 100, 26) + fill("M120 370L140 170L200 270L256 120L312 270L372 170L392 370Z")
                        + fill("M196 410Q256 360 316 410Q256 460 196 410Z", PAPER) + circ(256, 410, 20)
                        + fill("M110 380Q10 320 20 170Q50 250 120 300Z") + fill("M402 380Q502 320 492 170Q462 250 392 300Z")),
})


def _toppling_tower():
    """塔陨（钻石）：塔从中间断成两截——下半截残桩立着、断口参差；上半截带垛口和箭窗，正向右下倒去；中间几块碎石。
    PM 12-21：原来用 tower-fall（同一座塔加裂纹）和堡垒（铂金，完好的塔）IoU 0.70，钻石要有自己的轮廓。"""
    stump = _poly([(66, 500), (318, 500), (304, 452), (292, 324), (268, 290), (242, 332), (214, 280), (184, 328), (156, 292), (130, 326), (118, 452), (80, 468)])
    top = (_poly([(0, 0), (40, 0), (40, 36), (70, 36), (70, 0), (110, 0), (110, 36), (140, 36), (140, 0), (180, 0), (180, 230),
                  (158, 206), (136, 236), (112, 204), (88, 238), (62, 206), (40, 234), (18, 206), (0, 230)]))
    slit = _trr(78, 80, 24, 70, 12, PAPER)
    falling = f'<g transform="translate(214 236) rotate(40) translate(0 -230)">{fill(top)}{slit}</g>'
    rocks = fill(_poly([(372, 392), (408, 380), (420, 416), (386, 428)])) + fill(_poly([(420, 462), (460, 448), (472, 488), (430, 498)])) + fill(_poly([(338, 268), (362, 258), (370, 284), (346, 292)]))
    return fill(stump) + fill("M168 396H216V500H168Z", PAPER) + falling + rocks


SEAM.update({
    # 塔陨：断成两截、上半截倒下的塔（和堡垒的完好塔楼拉开轮廓）
    "seam-tower-topple": _toppling_tower(),
})


# ---------- 名人堂称号 r2 重画（George 12-21：「很多图标低质量加意义不明」；审计 + PM 盲测后 35 枚）----------
# 每枚的形都直接对应称号名或达成条件（理由表见 seamstress-design/hof-title-glyphs/r2/AUDIT.md），32px 为主要验收尺寸。
import math  # noqa: E402

def _sword_v(L=290, bw=34, tip='blunt', notch=False):
    """竖直剑（局部坐标，护手中心在 0,0，剑尖朝上）。"""
    if tip == 'blunt':
        blade = f"M{-bw} 60V{-L+bw}A{bw} {bw} 0 0 1 {bw} {-L+bw}V60Z"
    else:
        blade = f"M{-bw} 60V{-L+60}L0 {-L}L{bw} {-L+60}V60Z"
    s = fill(blade)
    if notch:
        s += fill(f"M{bw+2} {-L+120}L{bw-22} {-L+138}L{bw+2} {-L+156}Z", PAPER) + fill(f"M{-bw-2} {-L+200}L{-bw+20} {-L+214}L{-bw-2} {-L+228}Z", PAPER)
    s += _trr(-112, 60, 224, 50, 24) + _trr(-25, 110, 50, 100, 12) + circ(0, 238, 38)
    return s

def _tag(cx, cy, w, h, rot):
    """吊牌：方牌一头切角，穿绳孔。"""
    x0, y0 = cx - w / 2, cy - h / 2
    body = _poly([(x0 + w * .32, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h), (x0, y0 + h * .32)])
    return f'<g transform="rotate({rot} {cx} {cy})">{fill(body)}{circ(x0 + w * .3, y0 + h * .3, 22, PAPER)}</g>'
# 峡谷新兵：刚领到的新剑，护手上挂着新货吊牌
SEAM["seam-recruit-tag"] = (f'<g transform="translate(200 236) rotate(45)">{_sword_v(L=280, bw=42)}</g>'
                         + ln("M262 340Q300 330 328 352", 20) + _tag(392, 410, 176, 176, 45))
# 峡谷老兵：剑口崩了的老剑 + 服役刻痕（和新兵成对）
def _chevs(x, y, w, n, gap=64, t=40):
    return "".join(ln(f"M{x-w/2} {y+i*gap}L{x} {y+i*gap-w*.35}L{x+w/2} {y+i*gap}", t) for i in range(n))
SEAM["seam-veteran-notch"] = (f'<g transform="translate(312 236) rotate(-45)">{_sword_v(L=280, bw=42, tip="point", notch=True)}</g>'
                           + _chevs(116, 360, 170, 3, 58, 40))
# 再起：跌到谷底再冲上去的走势线，终点插旗
SEAM["seam-comeback-flag"] = (ln("M34 230L118 150L206 390L340 190", 56) + ln("M340 214V40", 40) + fill("M354 40L490 80L354 124Z")
                      + ln("M40 474H472", 40, extra=' stroke-dasharray="40 56"'))
SEAM["seam-scout-lens"] = (ring(206, 206, 140, 56) + ln("M312 312L456 456", 84)
                        + fill("M110 206Q206 120 302 206Q206 292 110 206Z") + circ(206, 206, 40, PAPER) + circ(206, 206, 20))
SEAM["seam-river-eye"] = (fill("M40 190Q256 10 472 190Q256 370 40 190Z") + circ(256, 190, 92, PAPER) + circ(256, 190, 56)
                       + ln("M30 384Q88 340 146 384T262 384T378 384T494 384", 58) + ln("M30 474Q88 430 146 474T262 474T378 474T494 474", 58))
# 枕戈待旦：地平线上升起的太阳 + 横放的长戈（等天亮）
SEAM["seam-ge-dawn"] = (fill("M126 300A130 130 0 0 1 386 300Z") + ln("M256 70V120M110 130L140 166M402 130L372 166M40 230L92 246M472 230L420 246", 36)
                     + ln("M20 330H492", 40, PAPER) + ln("M30 410H400", 40) + fill("M396 384L500 410L396 436Z") + fill("M318 410H392V430Q360 470 380 506Q300 480 318 430Z") + circ(40, 410, 30))

# 坚毅（超神常客）：竹——一节一节往上长、风压不断
def _bamboo(x, y0, y1, w, seg):
    s = _trr(x - w / 2, y0, w, y1 - y0, w / 2)
    for yy in seg:
        s += ln(f"M{x - w / 2 - 6} {yy}H{x + w / 2 + 6}", 22, PAPER)
    return s
SEAM["seam-bamboo"] = (_bamboo(196, 30, 500, 76, (150, 280, 400)) + _bamboo(332, 120, 500, 64, (230, 350))
                    + fill("M234 140Q330 60 470 70Q400 150 234 140Z") + fill("M370 250Q430 190 500 210Q450 270 370 250Z")
                    + fill("M158 220Q80 160 20 190Q80 250 158 220Z"))
# 团战支点（无处不在）：地图定位针，四周一圈圈扩散
SEAM["seam-pin-ripple"] = (f'<ellipse cx="256" cy="420" rx="230" ry="80" fill="none" stroke="{INK}" stroke-width="34"/>'
                        + f'<ellipse cx="256" cy="420" rx="120" ry="40" fill="none" stroke="{INK}" stroke-width="34"/>'
                        + fill("M256 420Q150 260 150 170A106 106 0 0 1 362 170Q362 260 256 420Z") + circ(256, 166, 44, PAPER))
# 千刃（万刀）：一排飞刀斜着落下
SEAM["seam-dagger-rain"] = "".join(f'<g transform="translate({x} {y}) rotate(180)">' + fill("M-28 0V-190L0 -250L28 -190V0Z")
                               + _trr(-62, 0, 124, 32, 14) + _trr(-17, 32, 34, 70, 8) + "</g>" for x, y in ((100, 150), (256, 110), (412, 190)))
# 执盾者（守护天使）：一对翅膀托着光环
def _wing(m):
    p = "M246 330Q200 200 60 90Q20 150 40 230Q20 270 60 310Q40 350 90 380Q90 420 150 420Q210 420 246 330Z"
    return f'<g transform="{m}">{fill(p)}{ln("M70 240Q150 260 210 300M80 320Q150 330 210 350", 20, PAPER)}</g>'
SEAM["seam-angel-halo"] = (f'<ellipse cx="256" cy="80" rx="110" ry="40" fill="none" stroke="{INK}" stroke-width="40"/>'
                   + _wing("") + _wing("translate(512 0) scale(-1 1)") + circ(256, 260, 44))
# 海克斯狂徒（海克斯老手）：铜框卡着一块多面晶石
def _hexp(cx, cy, r):
        return _poly([(cx + r * math.cos(math.radians(60 * i + 30)), cy + r * math.sin(math.radians(60 * i + 30))) for i in range(6)])
SEAM["seam-hex-key"] = (f'<g transform="rotate(-45 256 256)">' + fill(_hexp(256, 120, 120)) + fill("M256 50L310 120L256 190L202 120Z", PAPER)
                         + _trr(226, 220, 60, 270, 20) + _trr(286, 380, 70, 40, 12) + _trr(286, 440, 50, 40, 12) + "</g>")
# 斗魂宿将（角斗士）：带羽冠的角斗士头盔
SEAM["seam-gladiator"] = (fill("M60 150Q120 0 270 20Q370 40 380 140Q330 100 250 100Q140 100 60 150Z")
                       + ln("M120 110L140 60M180 90L200 40M250 84L260 36M310 90L330 50", 16, PAPER)
                       + fill("M100 330Q80 140 256 120Q430 120 430 300L470 360Q420 380 400 350L380 470H260L250 360Q200 420 130 400Q90 380 100 330Z")
                       + _trr(130, 230, 180, 40, 18, PAPER) + ln("M200 230V330", 30, PAPER))
# 猎龙者：两三根大骨 + 翼膜，粗箭射穿
SEAM["seam-wing-arrow"] = (fill("M60 300L230 60L480 40Q440 120 470 200Q390 170 360 250Q300 220 280 320Q180 270 60 300Z")
                        + ln("M230 60L460 190M230 60L350 250", 90, PAPER) + ln("M60 300L230 60L480 40", 48) + ln("M230 60L460 190M230 60L350 250", 36)
                        + ln("M20 380L460 470", 110, PAPER) + ln("M40 384L440 466", 54) + fill("M410 420L506 476L400 506Z") + fill("M30 330L100 378L40 420Z"))
# 虚空猎手：一根弯度大的触手 + 笔直的长矛
SEAM["seam-tentacle-spear"] = (ln("M40 480L430 90", 44) + fill("M400 60L490 22L452 112L420 130Z")
                            + fill("M500 500Q480 260 330 200Q200 160 170 250Q160 300 210 300Q200 250 250 240Q360 230 400 500Z")
                            + ln("M150 320Q140 250 190 230", 50, PAPER) + circ(380, 300, 16, PAPER) + circ(410, 390, 16, PAPER) + circ(300, 240, 14, PAPER))
# 战地医者（战地天使）：挎包上一个十字
SEAM["seam-medkit"] = (ln("M170 150Q170 50 256 50Q342 50 342 150", 40) + _trr(50, 130, 412, 330, 50)
                    + fill("M214 200H298V254H352V338H298V392H214V338H160V254H214Z", PAPER))

# 神盾（金钟罩）：一口大钟
SEAM["seam-bell"] = (_trr(226, 20, 60, 70, 24) + fill("M256 70Q120 70 120 240Q120 360 50 410V450H462V410Q392 360 392 240Q392 70 256 70Z")
                  + ln("M80 380H432", 24, PAPER) + circ(256, 476, 40))
# 百战之交（百场之交）：两只碰在一起的酒杯
def _mug(m):
    return (f'<g transform="{m}">' + ring(96, 300, 60, 36) + _trr(110, 180, 170, 270, 28)
            + ln("M160 250V390M230 250V390", 22, PAPER) + _trr(96, 150, 198, 60, 30) + "</g>")
SEAM["seam-tankards"] = (_mug("rotate(14 195 300) translate(-40 0)") + _mug("translate(512 0) scale(-1 1) rotate(14 195 300) translate(-40 0)")
                     + ln("M256 30V80M200 50L220 90M312 50L292 90", 22))
# 豪赌客（押注老手）：两颗骰子
def _die(x, y, s, rot, pips):
    h = s / 2
    d = "".join(circ(x + px * s * .28, y + py * s * .28, s * .1, PAPER) for px, py in pips)
    return f'<g transform="rotate({rot} {x} {y})">' + _trr(x - h, y - h, s, s, s * .18) + d + "</g>"
SEAM["seam-dice"] = (_die(180, 200, 250, -14, ((-1, -1), (0, 0), (1, 1))).replace(INK, INK)
                  + f'<g transform="rotate(16 360 360)">' + _trr(236, 236, 248, 248, 50, PAPER) + "</g>"
                  + _die(360, 360, 220, 16, ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 0))))
# 合围：四支箭从四面指向中间一点
def _arrow_in(a):
    return (f'<g transform="rotate({a} 256 256)">' + ln("M256 20V120", 44) + fill("M200 110H312L256 190Z") + "</g>")
SEAM["seam-encircle"] = "".join(_arrow_in(a) for a in (0, 90, 180, 270)) + circ(256, 256, 44) + ring(256, 250, 226, 36).replace('/>', ' stroke-dasharray="50 80"/>')
# 五人同心：五股线编成一条辫子
def _braid():
    s = "".join(ln(f"M{x} 20Q{x} 100 256 170", 40) for x in (110, 183, 256, 329, 402))
    for i in range(5):
        y = 170 + i * 52
        cx, rot = (220, 36) if i % 2 == 0 else (292, -36)
        s += f'<ellipse cx="{cx}" cy="{y + 30}" rx="92" ry="44" fill="{INK}" stroke="{PAPER}" stroke-width="32" transform="rotate({rot} {cx} {y + 30})"/>'
    return s + _trr(196, 440, 120, 34, 12) + fill("M216 474H296L330 512H182Z")
SEAM["seam-five-braid"] = _braid()
# 远古之怒（双远古）：三道龙爪撕痕
SEAM["seam-claw-rend"] = "".join(fill(f"M{x0} 30Q{x0 + 170} 210 {x0 + 70} 490Q{x0 + 40} 230 {x0 - 40} 50Z") for x0 in (70, 200, 330))
# 先锋（破塔先锋）：箭阵——一个大箭头领着两个小的
def _pawn(x, y, s):
    return f'<g transform="translate({x} {y}) scale({s})">' + circ(0, -150, 56) + fill("M-40 -100H40L60 0H-60Z") + fill("M-70 0Q-80 60 -110 90V130H110V90Q80 60 70 0Z") + "</g>"
SEAM["seam-pawn-ahead"] = (_pawn(130, 330, .75) + _pawn(382, 330, .75) + _pawn(256, 380, 1.12).replace(INK, PAPER).replace('fill="#fff"', 'fill="#fff" stroke="#fff" stroke-width="60"')
                   + _pawn(256, 380, 1.12))
# 五路全能（五边形 / 多面手）：五块拼满的五边形
def _pent(r, cx=256, cy=276):
    return [(cx + r * math.sin(math.radians(72 * i)), cy - r * math.cos(math.radians(72 * i))) for i in range(5)]
_P = _pent(240)
SEAM["seam-pentagon-full"] = fill(_poly(_P)) + "".join(ln(f"M256 276L{x:.0f} {y:.0f}", 22, PAPER) for x, y in _P) + circ(256, 276, 40, PAPER)
# 庄家（料事如神 / 连战连捷）：轮盘
SEAM["seam-roulette"] = (circ(256, 256, 236) + circ(256, 256, 170, PAPER)
                      + "".join(f'<path d="M256 256L{256 + 170 * math.cos(math.radians(a)):.0f} {256 + 170 * math.sin(math.radians(a)):.0f}A170 170 0 0 1 {256 + 170 * math.cos(math.radians(a + 30)):.0f} {256 + 170 * math.sin(math.radians(a + 30)):.0f}Z" fill="{INK}"/>' for a in range(0, 360, 60))
                      + circ(256, 256, 64) + circ(256, 256, 30, PAPER) + circ(256, 52, 26, PAPER))
# 借势（借力打力）：杠杆压在支点上撬起一块大石
SEAM["seam-lever"] = (fill("M110 470L170 340L230 470Z") + ln("M30 300L490 420", 44)
                   + fill("M40 270Q20 160 110 130Q200 100 240 180Q270 260 210 300Z") + ln("M440 120V300", 40) + fill("M392 280H488L440 350Z"))
# 命运编织者：针穿着线，线从针尾绕出一颗星（r4：纺锤轮廓玩家多不认识）
def _star(cx, cy, R, r, n=5, rot=-90):
    return _poly([(cx + (R if i % 2 == 0 else r) * math.cos(math.radians(rot + 180 * i / n)), cy + (R if i % 2 == 0 else r) * math.sin(math.radians(rot + 180 * i / n))) for i in range(2 * n)])
def _pentagram(cx, cy, R):
    p = [(cx + R * math.cos(math.radians(-90 + 144 * i)), cy + R * math.sin(math.radians(-90 + 144 * i))) for i in range(6)]
    return "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in p)
SEAM["seam-needle-star"] = (needle(30, 490, 256, 264, head=80)
                         + ln("M236 286Q270 260 262 250", 40) + ln(_pentagram(318, 196, 180), 40))
# 八维至臻（全场最佳 / 百次 MVP）：奖杯
SEAM["seam-trophy"] = (fill("M120 50H392V180Q392 320 256 330Q120 320 120 180Z") + ring(120, 150, 70, 36) + ring(392, 150, 70, 36)
                    + fill("M120 50H392V180Q392 320 256 330Q120 320 120 180Z") + _trr(226, 320, 60, 90, 10) + _trr(140, 400, 232, 80, 18)
                    + fill(_star(256, 170, 70, 30), PAPER))
# 灵魂羁绊（天作之合 / 生死之交）：两团火靠在一起，底下打了个结
def _flame(m):
    return f'<g transform="{m}">' + fill("M230 430Q100 420 100 300Q100 230 150 180Q150 240 180 250Q160 150 240 40Q250 140 300 190Q320 250 300 330Q290 420 230 430Z") + fill("M220 400Q170 390 180 330Q190 290 220 270Q230 320 250 340Q250 390 220 400Z", PAPER) + "</g>"
SEAM["seam-twin-flames"] = (_flame("translate(-60 0) rotate(-8 230 420)") + _flame("translate(572 0) scale(-1 1) rotate(-8 230 420)")
                         + ln("M256 100V400", 34, PAPER) + ln("M150 470H362", 40))
# 五王议会：俯视的圆桌，五把王座
def _crown(x, y, s):
    return f'<g transform="translate({x} {y}) scale({s})">' + fill("M-60 40L-66 -40L-30 -4L0 -50L30 -4L66 -40L60 40Z") + "</g>"
SEAM["seam-five-crowns"] = "".join(_crown(x, y, 1.25) for x, y in ((256, 90), (100, 240), (412, 240), (156, 410), (356, 410)))
# 百相（拆封 20 / 百变）：变色龙
SEAM["seam-chameleon"] = (ln("M20 420H492", 34)
                       + fill("M130 300Q140 180 260 170Q350 160 390 190L440 150Q470 220 470 260Q450 320 380 320Q300 350 220 340Q150 340 130 300Z")
                       + circ(410, 250, 32, PAPER) + circ(410, 250, 14)
                       + ln("M140 300Q60 300 60 360Q60 410 110 410Q150 410 150 370Q150 340 120 345", 36)
                       + ln("M220 330L200 410M340 330L360 410", 34))
# 虚空之冠：獠牙做齿的冠，中间一张虚空眼
SEAM["seam-fang-crown"] = (fill("M40 460V260Q90 100 90 60Q130 200 170 220Q200 130 256 30Q312 130 342 220Q382 200 422 60Q422 100 472 260V460Z")
                        + f'<ellipse cx="256" cy="360" rx="120" ry="58" fill="{PAPER}"/>' + f'<ellipse cx="256" cy="360" rx="24" ry="52" fill="{INK}"/>')
# 永恒：衔尾蛇——蛇头放大，咬住自己的尾巴，不留断口
SEAM["seam-ouroboros"] = (ring(256, 290, 160, 80)
                       + "".join(f'<g transform="rotate({a} 256 290)">' + ln("M236 130L256 150L276 130", 16, PAPER) + "</g>" for a in range(40, 330, 40))
                       + fill("M200 60Q260 0 380 30Q480 60 470 130Q460 190 380 190Q320 190 290 150L240 170Q200 120 200 60Z")
                       + circ(390, 92, 22, PAPER) + fill("M290 150L330 200L270 190Z", PAPER))
# 四杀安魂曲（四杀常客 / 三杀专家）：四个连起来的音符
SEAM["seam-four-notes"] = ("".join(f'<ellipse cx="{x}" cy="{y}" rx="54" ry="40" fill="{INK}" transform="rotate(-20 {x} {y})"/>' + ln(f"M{x + 46} {y - 14}V{y - 280 + (x - 80) * .14:.0f}", 26)
                               for x, y in ((80, 440), (190, 420), (300, 400), (410, 380)))
                        + fill("M114 158L478 96V166L114 228Z") + fill("M114 248L478 186V226L114 288Z"))
# 不败：冠军腰带——横向拉长，两侧带子长、打孔
SEAM["seam-belt"] = (_trr(0, 196, 512, 120, 40) + _trr(150, 140, 212, 232, 60) + fill(_star(256, 256, 72, 32), PAPER)
                  + circ(50, 256, 16, PAPER) + circ(100, 256, 16, PAPER) + circ(412, 256, 16, PAPER) + circ(462, 256, 16, PAPER)
                  + ln("M150 140V372M362 140V372", 22, PAPER))
# 乱斗之王（深渊之星 / 混战之王）：雪花上戴一顶冠
SEAM["seam-snow-crown"] = (fill("M120 170L110 40L190 110L256 20L322 110L402 40L392 170Z")
                        + "".join(f'<g transform="rotate({60 * i} 256 350)">' + ln("M256 350V200M256 250L210 214M256 250L302 214", 34) + "</g>" for i in range(6)))

