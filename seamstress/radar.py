"""赛后六维雷达图：我方每人一张六边形雷达，拼成一张 PNG，随 Discord 战报作为附件上传。

数值按本局全场 10 人里的最高值归一（最高 = 满格）。用 Pillow 画；Pillow 或中文字体缺失时返回 None，
战报自动退回纯文字。
"""
from __future__ import annotations

import io
import logging
import math
import os
import sys

from . import postgame as P

log = logging.getLogger(__name__)

SS = 2                      # 先按 2 倍画，再缩小，边缘更平滑
CELL_W, CELL_H = 600, 640   # 每张雷达（1 倍尺寸）
HEAD_H = 92                 # 整张图顶部标题栏
COLS = 3
BG = (30, 31, 34)
PANEL = (43, 45, 49)
GRID = (78, 82, 90)
TEXT = (219, 222, 225)
MUTED = (148, 155, 164)
GOLD = (232, 199, 122)
THREADS = [(232, 199, 122), (122, 167, 255), (255, 122, 156), (122, 223, 181), (180, 140, 255)]
# 轴顺序：从正上方顺时针
AXES = ("kda", "dmg", "tank", "farm", "cc", "vision")

_FONT_CANDIDATES = {
    "win32": [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"],
    "darwin": ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
               "/System/Library/Fonts/Hiragino Sans GB.ttc", "/Library/Fonts/Arial Unicode.ttf"],
    "linux": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"],
}


def _font_path() -> str | None:
    plat = "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"
    for f in _FONT_CANDIDATES[plat]:
        if os.path.exists(f):
            return f
    return None


def _value_text(k: str, v, mode: str) -> str:
    if k == "vision" and P.no_vision(mode):
        return f"{int(v) // 60}:{int(v) % 60:02d}"
    return P._six_value(k, v)


def _dashed(d, a, b, fill, width, dash, gap):
    (x1, y1), (x2, y2) = a, b
    L = math.hypot(x2 - x1, y2 - y1)
    if L <= 0:
        return
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    t = 0.0
    while t < L:
        e = min(L, t + dash)
        d.line([(x1 + ux * t, y1 + uy * t), (x1 + ux * e, y1 + uy * e)], fill=fill, width=max(1, round(width)))
        t = e + gap


def _blend(c, a, base=PANEL):
    return tuple(round(base[i] * (1 - a) + c[i] * a) for i in range(3))


def players_for(rep) -> list:
    """我方阵容：我在最前，然后开黑队友，再其他人。"""
    return sorted(rep.mine, key=lambda p: (not p.me, not p.party, -p.damage))


def render(rep, lang: str = "zh") -> bytes | None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        log.info("没有 Pillow，战报不带六维图")
        return None
    fp = _font_path()
    if not fp:
        log.info("找不到中文字体，战报不带六维图")
        return None
    ps = players_for(rep)
    if not ps or not ps[0].six:
        return None
    lang = P._lang(lang)

    def font(px):
        return ImageFont.truetype(fp, int(px * SS))

    f_title, f_sub, f_name, f_champ, f_axis, f_val = font(30), font(17), font(30), font(17), font(19), font(18)
    top = {k: max((q.six.get(k, 0) for q in rep.players), default=0) or 1 for k in AXES}
    rows = math.ceil(len(ps) / COLS)
    W, H = CELL_W * COLS, HEAD_H + CELL_H * rows
    img = Image.new("RGB", (W * SS, H * SS), BG)
    d = ImageDraw.Draw(img)
    s = lambda v: v * SS  # noqa: E731

    title = "六维图" if lang == "zh" else "Six-stat radar"
    note = "满格 = 本局全场最高 · 名次为全场 10 人" if lang == "zh" else "Full = best of all 10 players · ranks out of 10"
    d.text((s(28), s(20)), "SEAMSTRESS", font=font(15), fill=GOLD)
    d.text((s(28), s(40)), title, font=f_title, fill=TEXT)
    tw = d.textlength(title, font=f_title)
    d.text((s(28) + tw + s(16), s(52)), note, font=f_sub, fill=MUTED)

    for i, p in enumerate(ps):
        cx0, cy0 = (i % COLS) * CELL_W, HEAD_H + (i // COLS) * CELL_H
        col = THREADS[i % len(THREADS)]
        # 布面板 + 一圈缝线
        box = [s(cx0 + 14), s(cy0 + 6), s(cx0 + CELL_W - 14), s(cy0 + CELL_H - 14)]
        d.rounded_rectangle(box, radius=s(14), fill=PANEL)
        x1, y1, x2, y2 = [v + s(9) * sg for v, sg in zip(box, (1, 1, -1, -1))]
        for a, b in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))):
            _dashed(d, a, b, _blend(col, 0.45), s(1.5), s(9), s(6))
        # 名字（主标题）+ 英雄 · 称号
        name = p.name + (("（我）" if lang == "zh" else " (me)") if p.me else "")
        d.text((s(cx0 + 40), s(cy0 + 30)), name, font=f_name, fill=TEXT)
        t = P.T.TITLE_BY_ID.get(p.title)
        sub = p.champion + (f"  ·  {t[2] if lang == 'zh' else t[3]}" if t else "") + (" · MVP" if p.mvp else "")
        d.text((s(cx0 + 40), s(cy0 + 70)), sub, font=f_champ, fill=col)
        # 雷达
        cx, cy, R = cx0 + CELL_W / 2, cy0 + 120 + (CELL_H - 160) / 2, 158
        ang = [-math.pi / 2 + j * math.pi / 3 for j in range(6)]
        pt = lambda r, j: (s(cx + r * math.cos(ang[j])), s(cy + r * math.sin(ang[j])))  # noqa: E731
        for ring in range(1, 6):
            poly = [pt(R * ring / 5, j) for j in range(6)]
            if ring == 5:
                for j in range(6):
                    _dashed(d, poly[j], poly[(j + 1) % 6], _blend(col, 0.7), s(2), s(8), s(5))
            else:
                d.line(poly + [poly[0]], fill=GRID, width=s(1))
        for j in range(6):
            d.line([pt(0, j), pt(R, j)], fill=GRID, width=s(1))
        vals = [max(0.06, min(1.0, p.six.get(k, 0) / top[k])) for k in AXES]
        shape = [pt(R * v, j) for j, v in enumerate(vals)]
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).polygon(shape, fill=col + (82,))
        img.paste(layer, (0, 0), layer)
        d = ImageDraw.Draw(img)
        d.line(shape + [shape[0]], fill=col, width=s(3), joint="curve")
        for (x, y) in shape:
            d.ellipse([x - s(5), y - s(5), x + s(5), y + s(5)], fill=col, outline=PANEL, width=s(2))
        # 轴标签：名称 + 数值 · 名次
        for j, k in enumerate(AXES):
            lx, ly = pt(R + 46, j)
            rank = p.ranks.get(k, 0)
            lab = P.six_label(k, rep.mode, lang)
            val = _value_text(k, p.six.get(k, 0), rep.mode)
            rk = (f"第{rank}" if lang == "zh" else f"#{rank}") if rank else ""
            line2 = f"{val}  {rk}"
            wl, wv = d.textlength(lab, font=f_axis), d.textlength(line2, font=f_val)
            anchor_x = 0.5 if j in (0, 3) else (0.0 if j in (1, 2) else 1.0)
            off_x = s(-12) if j in (1, 2) else s(12) if j in (4, 5) else 0
            for txt, f, w, dy, fill in ((lab, f_axis, wl, -s(24), MUTED),
                                        (line2, f_val, wv, s(2), GOLD if rank == 1 else TEXT)):
                d.text((lx - w * anchor_x + off_x, ly + dy), txt, font=f, fill=fill)
    out = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
