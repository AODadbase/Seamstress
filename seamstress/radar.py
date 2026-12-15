"""赛后八维雷达图（E.8b；R210 起八边形）：我方每人一个八边形雷达，拼成一张 PNG，随 Discord 战报作为附件上传。

- 接口：`render(rep, members, lang) -> bytes | None`，纯函数（除了读字体文件）；不联网、不读英雄头像（C.0）。
- 轴 = `postgame.SIX`（R210：score8.DIMS 八维，从正上方顺时针）；轴数由它决定，不写死。
- 半径 = 分数 / 100（R210 rework：绝对刻度，外圈 = 100，不再按本局最高归一）；最小画到 0.06；
  本模式不适用的维度不画那根轴（`axes_for`）；旧记录的原始数值仍按全场最高归一（`postgame.six_norm(scale=0)`）。
- 面板顺序与纽扣里的数字 = 队内总分名次（`postgame.squad`），和排名图、Discord 按钮同一个顺序。
- 布局：顶部一条逻辑高 40 的标题带（"六维图" + 归一化说明，斗魂另注 16 人），下面每个面板逻辑尺寸 300 × 320，
  列数 1（1 人）/ 2（2–4 人）/ 3（5 人，3 + 2，第二行居中）；整图 宽 = 列数 × 300，高 = 40 + 行数 × 320。
  输出按 `OUT_SCALE` = 2 倍像素（与 George 认可的 5c161fd 同一清晰度）；先按 `DRAW_SCALE`
  超采样绘制，再用 LANCZOS 缩小。> 400 KB 转 256 色调色板；仍 > 1 MB 返回 None（战报退回纯文字）。
- 面板头：纽扣 + 名字（最大的字）+ 我的面板 "（我）" + MVP 王冠（王冠只表示 MVP）；边框是格温蓝缝线（我 --gwen，
  其他人 --gwen-lo），金色只给第 1 名与王冠（gate P7 PM 条件）。数据多边形实线，网格比数据线弱。
- 顶点旁：轴名 + 本局数值 + 全场名次（第 1 名金色）。
- 所有颜色 / 线宽 / 虚线 / 尺寸只从 `RADAR_STYLE` 一张表取（U1 合入后在同一处换成 U1 的表）。
- 字体：① 打包的霞鹜文楷子集（`ui/assets/fonts/wenkai-subset.ttf`，U1 交付；字符表 `wenkai-subset.chars.txt`）；
  ② 系统 CJK 字体（只读取渲染，不打包）；③ Pillow 自带字体。名字里所选字体没有的字替换成 "·"。
- Pillow 缺失 → None。
"""
from __future__ import annotations

import io
import logging
import math
import os
import sys

from . import postgame as P

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 样式表（U1 定稿；gate P6 条件 6 / P8 四条规则）
# 每个颜色都是 `ui/index.html` 唯一 `:root` 里某个 token 的值，对应关系写在 "tok" 里（测试逐个比对）。
# 我的线 = `--gwen`（U0 G.6："你的"那条线；不再用 --gold-hi），队友依次 `--thread-2..5`（与 :root 同值）。
# P8：线不带虚线；面板缝线边框 我 --gwen / 他人 --gwen-lo；标题带高 40；网格线宽 ≤ 0.4 × stroke。
RADAR_STYLE = {
    "panel_w": 300, "panel_h": 320,                 # 逻辑像素
    "head_h": 40,                                   # 顶部标题带（逻辑高 40，横跨全宽）
    "bg": "#0D1430",                                # --bg：底布（没有纹理时纯色）
    "panel": "#141D45",                             # --surface-3：面板布
    "bg_deep": "#070B1C",                           # --bg-deep：针眼的芯
    "text": "#F5F7FF",                              # --text
    "muted": "#9AA6CC",                             # --muted
    "dim": "#5A6488",                               # --muted 60%：全场为 0 的轴标签
    "gold": "#E8C77A",                              # --gold：第 1 名
    "gold_hi": "#FFE6A8",                           # --gold-hi：王冠
    "gwen": "#7BA4F0",                              # --gwen：我的面板缝线边框（"你的"那条缝线，U0 G.1）
    "gwen_lo": "#3E5FAE",                           # --gwen-lo：其他人的面板缝线边框（只作描边）
    "threads": ("#7BA4F0", "#C7CFDF", "#7FD1C7", "#F2B48A", "#A6D98C"),   # 我 --thread-me(=--gwen)，--thread-2..5
    "fill_alpha": 0.20,                             # 数据面填充 = 线色 20%
    "stroke": 2.5,                                  # 数据多边形：实线 2.5，圆角连接（gate P7 条件 1①）
    "eye_r": 3,                                     # 顶点针眼 r 3（--bg-deep 填、线色描边）
    "eye_w": 1.2,                                   # 针眼描边线宽（Amendment 7 / gate U2 第 6 条：与 recap.js 同表比对）
    "rings": (0.25, 0.5, 0.75, 1.0),                # 粉笔网格的 4 圈（同上；不再写死在 _panel 里）
    "grid_alpha": 0.30, "grid_dash": (2, 4),        # 粉笔网格：--muted 30%，虚线 2/4，线宽 1（≤ 0.4 × stroke）
    "grid_w": 1,
    "spoke_w": 0.75,
    "border_inset": 8, "border_dash": (6, 4), "border_w": 1.25, "border_r": 12,
    "min_r": 0.06,                                  # 最小半径（全场为 0 的轴画 0）
    "radius": 76,                                   # 雷达半径（逻辑像素）
    "center_y": 176,
    "button": 18,                                   # 面板头纽扣直径
    "font_name": 15, "font_me": 11, "font_champ": 11, "font_axis": 10, "font_val": 10.5, "font_btn": 10,
    "font_title": 15, "font_note": 10.5,
    "tok": {"bg": "--bg", "panel": "--surface-3", "bg_deep": "--bg-deep", "text": "--text", "muted": "--muted",
            "gold": "--gold", "gold_hi": "--gold-hi", "gwen": "--gwen", "gwen_lo": "--gwen-lo",
            "threads": ("--thread-me", "--thread-2", "--thread-3", "--thread-4", "--thread-5")},
}
OUT_SCALE = 2                   # 输出像素 = 逻辑像素 × 2
DRAW_SCALE = 3                  # 绘制像素 = 逻辑像素 × 3（E.8b 的 3× 超采样；相对 2× 输出是 1.5×）
PALETTE_OVER = 400 * 1024       # 超过就转 256 色
MAX_BYTES = 1024 * 1024         # 超过就不附图
MEMBERS = "team"                # 画谁："team" = 我方全队（5c161fd 的样子，George 认可）；"party" = 只画开黑成员（E.8b 原文）
AXES = P.SIX                    # 从正上方顺时针

TITLE = {"zh": "八维图", "en": "Eight stats"}
NOTE = {"zh": "评分 0-100 · 外圈 = 100 · 对比分路基线", "en": "ratings 0-100 (outer ring = 100) vs. role baselines"}
NOTE_LOBBY = {"zh": "评分 0-100 · 外圈 = 100 · 全场互相比较", "en": "ratings 0-100 (outer ring = 100), lobby-relative"}
ME_MARK = {"zh": "（我）", "en": " (me)"}

_FONT_DIRS = ("assets", "fonts")
_SYSTEM_FONTS = {
    "win32": [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"],
    "darwin": ["/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/PingFang.ttc",
               "/System/Library/Fonts/STHeiti Medium.ttc"],
    "linux": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"],
}


def _rgb(h: str) -> tuple:
    return tuple(bytes.fromhex(h.lstrip("#")))


def ui_dir() -> str:
    """与 app.ui_dir() 相同（打包后走 _MEIPASS）；这里不 import app，避免把整个应用拉进来。"""
    from . import config
    return os.path.join(config.resource_dir(), "seamstress", "ui")


def bundled_font() -> tuple[str | None, frozenset]:
    """① 打包字体与它的字符表（没有就 (None, 空)）。"""
    d = os.path.join(ui_dir(), *_FONT_DIRS)
    f = os.path.join(d, "wenkai-subset.ttf")
    if not os.path.exists(f):
        return None, frozenset()
    try:
        with open(os.path.join(d, "wenkai-subset.chars.txt"), encoding="utf-8") as fh:
            chars = frozenset(fh.read()) - {"\n", "\r"}
    except OSError:
        chars = frozenset()
    return f, chars


def system_font() -> str | None:
    """② 系统 CJK 字体（只读取渲染，不打包、不再分发）。"""
    plat = "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"
    return next((f for f in _SYSTEM_FONTS[plat] if os.path.exists(f)), None)


def members_for(rep) -> list:
    """要画的人 = `postgame.squad`（全软件唯一的显示顺序：总分名次；斗魂 = 我的小队），和排名图 / 按钮同序（D4）。
    MEMBERS="party" 时只留开黑成员（单排只有我）。"""
    ps = P.squad(rep)
    if MEMBERS == "party":
        ps = [p for p in ps if p.me or p.party]
    return ps[:5]


def axes_for(rep) -> list:
    """本局画哪些轴：本模式不适用的维度（score8 的 na）不画（大乱斗 7 轴、斗魂 6 轴），不是画成 0。"""
    na = set((getattr(rep, "score8", None) or {}).get("na") or ())
    axes = [k for k in AXES if k not in na]
    return axes if len(axes) >= 3 else list(AXES)


def layout(n: int) -> tuple[int, int, list]:
    """(列数, 行数, 每个面板左上角的逻辑坐标)：1 人 1 列，2–4 人 2 列，5 人 3 列（3 + 2，第二行居中）；
    面板从标题带下面开始（y 偏移 head_h）。"""
    S = RADAR_STYLE
    w, h = S["panel_w"], S["panel_h"]
    cols = 1 if n <= 1 else 2 if n <= 4 else 3
    rows = max(1, math.ceil(n / cols))
    pos = []
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        x0 = (cols - in_row) * w / 2
        pos.append((x0 + c * w, S["head_h"] + r * h))
    return cols, rows, pos


class _Fonts:
    """按 ① ② ③ 取字体；名字按字符覆盖选 ① 或 ②，缺的字换成 "·"。"""

    def __init__(self, ImageFont, scale: float):
        self.IF, self.k = ImageFont, scale
        self.f1, self.chars1 = bundled_font()
        self.f2 = system_font()
        self._cache: dict = {}
        self._miss: dict = {}

    def get(self, path, px: float):
        key = (path, px)
        if key not in self._cache:
            size = max(1, round(px * self.k))
            if path:
                self._cache[key] = self.IF.truetype(path, size)
            else:
                try:
                    self._cache[key] = self.IF.load_default(size)
                except TypeError:                       # Pillow < 10.1
                    self._cache[key] = self.IF.load_default()
        return self._cache[key]

    def label_font(self, px):
        return self.get(self.f1 or self.f2, px)

    @staticmethod
    def _glyph(font, ch: str) -> bytes:
        from PIL import Image, ImageDraw
        im = Image.new("L", (48, 48))
        ImageDraw.Draw(im).text((4, 4), ch, font=font, fill=255)
        return im.tobytes()

    def _missing(self, path, ch: str) -> bool:
        """这个字体画不出 ch（画出来和"没有的字"的方框一样，或者什么都没画）。"""
        if ch.isspace():
            return False
        key = (path, ch)
        if key not in self._miss:
            try:
                small = self.get(path, 24 / self.k)
                g = self._glyph(small, ch)
                self._miss[key] = g == self._glyph(small, "\U0010FFFD") or not any(g)
            except Exception:
                self._miss[key] = True
        return self._miss[key]

    def text(self, s: str, px: float):
        """(字体, 能画出来的文字)。"""
        s = str(s or "")
        if self.f1 and all(c in self.chars1 for c in s):
            return self.get(self.f1, px), s
        path = self.f2 or self.f1
        return self.get(path, px), "".join("·" if self._missing(path, c) else c for c in s)


def _dash_path(d, pts, color, width, dash, gap, closed=True):
    """沿折线画虚线（相位跨顶点连续），每段两端画圆头。"""
    if closed:
        pts = list(pts) + [pts[0]]
    period = dash + gap
    t0 = 0.0
    r = width / 2
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        L = math.hypot(x2 - x1, y2 - y1)
        if L <= 0:
            continue
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        s = 0.0
        while s < L:
            ph = (t0 + s) % period
            if ph < dash:
                e = min(L, s + dash - ph)
                a, b = (x1 + ux * s, y1 + uy * s), (x1 + ux * e, y1 + uy * e)
                d.line([a, b], fill=color, width=max(1, round(width)))
                for (cx, cy) in (a, b):
                    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
                s = e
            else:
                s += period - ph
        t0 += L


def _rrect_path(x1, y1, x2, y2, rad, steps=6):
    """圆角矩形的折线（给虚线边框用）。"""
    pts = []
    for cx, cy, a0 in ((x2 - rad, y1 + rad, -90), (x2 - rad, y2 - rad, 0), (x1 + rad, y2 - rad, 90), (x1 + rad, y1 + rad, 180)):
        for i in range(steps + 1):
            a = math.radians(a0 + 90 * i / steps)
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    return pts


def _blend(c, a, base):
    return tuple(round(base[i] * (1 - a) + c[i] * a) for i in range(3))


def _value_text(k: str, v, mode: str, est: bool = False) -> str:
    """顶点数值 = 评分 0–100；存活维度在客户端没给阵亡时长、按估算算时前面加 "≈"（gate P7 条件 4）。"""
    txt = str(int(round(float(v or 0))))
    return ("≈" + txt) if (k == "survive" and est) else txt


def _ang(n: int) -> list:
    """n 个轴的角度：第 0 轴在正上方，顺时针。"""
    return [-math.pi / 2 + j * 2 * math.pi / n for j in range(n)]


def _anchor(j: int, n: int) -> tuple[str, int, int]:
    """轴标签对齐：(Pillow 水平锚点, x 偏移方向, y 偏移方向)。正上 / 正下居中，右半边左对齐，左半边右对齐。"""
    if j == 0:
        return "m", 0, -1
    if 2 * j == n:
        return "m", 0, 1
    return ("l", -1, 0) if j < n / 2 else ("r", 1, 0)


def _crown(d, x, y, h, color, w):
    """名字后的小王冠（金线折线自绘）。"""
    pts = [(x, y + h), (x, y + h * 0.25), (x + h * 0.33, y + h * 0.6), (x + h * 0.6, y),
           (x + h * 0.87, y + h * 0.6), (x + h * 1.2, y + h * 0.25), (x + h * 1.2, y + h), (x, y + h)]
    d.line(pts, fill=color, width=max(1, round(w)), joint="curve")


def _panel(img, d, fonts, rep, p, i, ox, oy, k, lang, top):
    from PIL import Image, ImageDraw
    S = RADAR_STYLE
    s = lambda v: v * k                 # noqa: E731  逻辑 → 绘制像素
    bg, panel, deep = _rgb(S["bg"]), _rgb(S["panel"]), _rgb(S["bg_deep"])
    text, muted, dim, gold = _rgb(S["text"]), _rgb(S["muted"]), _rgb(S["dim"]), _rgb(S["gold"])
    col = _rgb(S["threads"][i % len(S["threads"])])
    W, H, inset = S["panel_w"], S["panel_h"], S["border_inset"]
    # 布面板 + 一圈格温蓝缝线边框（我 --gwen，其他人 --gwen-lo；金色只给第 1 名与王冠）
    d.rounded_rectangle([s(ox + 4), s(oy + 4), s(ox + W - 4), s(oy + H - 4)], radius=s(S["border_r"] + 2), fill=panel)
    _dash_path(d, _rrect_path(s(ox + inset), s(oy + inset), s(ox + W - inset), s(oy + H - inset), s(S["border_r"])),
               _rgb(S["gwen"] if p.me else S["gwen_lo"]), s(S["border_w"]), s(S["border_dash"][0]), s(S["border_dash"][1]))
    # 面板头：纽扣（四个扣眼 + 序号）+ 玩家名（最醒目）+ 我的"（我）" + 王冠（只表示 MVP）；下一行英雄名
    b = S["button"]
    bx, by = ox + 22, oy + 22
    d.ellipse([s(bx), s(by), s(bx + b), s(by + b)], fill=deep, outline=col, width=max(1, round(s(1.4))))
    for hx, hy in ((0.24, 0.24), (0.76, 0.24), (0.24, 0.76), (0.76, 0.76)):
        cx, cy, hr = bx + b * hx, by + b * hy, 0.8
        d.ellipse([s(cx - hr), s(cy - hr), s(cx + hr), s(cy + hr)], fill=_blend(col, 0.55, deep))
    fb, num = fonts.text(str(getattr(p, "grank", 0) or i + 1), S["font_btn"])      # 纽扣里的数字 = 队内名次（和排名图一致）
    d.text((s(bx + b / 2), s(by + b / 2)), num, font=fb, fill=text, anchor="mm")
    name = (p.name or "?")[:14]                         # 截断只按名字本身算，不含"（我）"
    fn, name = fonts.text(name, S["font_name"])
    nx = bx + b + 8
    d.text((s(nx), s(by + b / 2)), name, font=fn, fill=text, anchor="lm")
    x_end = s(nx) + d.textlength(name, font=fn)
    if p.me:
        fm, mark = fonts.text(ME_MARK[lang], S["font_me"])
        d.text((x_end + s(2), s(by + b / 2)), mark, font=fm, fill=muted, anchor="lm")
        x_end += s(2) + d.textlength(mark, font=fm)
    if p.mvp:
        _crown(d, x_end + s(5), s(by + 3), s(11), _rgb(S["gold_hi"]), s(1.4))
    fc, champ = fonts.text(p.champion or "", S["font_champ"])
    d.text((s(nx), s(by + b + 6)), champ, font=fc, fill=col, anchor="lm")
    # 雷达：4 圈粉笔网格 + 每轴一条辐条（R210：八边形）
    axes = axes_for(rep)
    n = len(axes)
    R, cx, cy = S["radius"], ox + W / 2, oy + S["center_y"]
    ang = _ang(n)
    pt = lambda r, j: (s(cx + r * math.cos(ang[j])), s(cy + r * math.sin(ang[j])))  # noqa: E731
    grid = _blend(muted, S["grid_alpha"], panel)
    for ring in S["rings"]:
        _dash_path(d, [pt(R * ring, j) for j in range(n)], grid, s(S["grid_w"]), s(S["grid_dash"][0]), s(S["grid_dash"][1]))
    for j in range(n):
        d.line([pt(0, j), pt(R, j)], fill=grid, width=max(1, round(s(S["spoke_w"]))))
    full = dict(zip(P.SIX, P.six_norm(p, top, S["min_r"])))            # 半径 = 分数 / 100（绝对刻度，D3）
    norm = [full[key] for key in axes]
    shape = [pt(R * v, j) for j, v in enumerate(norm)]
    x0, y0 = int(s(ox)), int(s(oy))                     # 填充只在本面板大小的图层上画，再贴回去
    layer = Image.new("RGBA", (int(s(W)), int(s(H))), (0, 0, 0, 0))
    ImageDraw.Draw(layer).polygon([(x - x0, y - y0) for x, y in shape], fill=col + (round(255 * S["fill_alpha"]),))
    img.paste(layer, (x0, y0), layer)
    d.line(shape + shape[:2], fill=col, width=max(1, round(s(S["stroke"]))), joint="curve")    # 实线，圆角连接
    er = S["eye_r"]
    for (x, y) in shape:
        d.ellipse([x - s(er), y - s(er), x + s(er), y + s(er)], fill=deep, outline=col, width=max(1, round(s(S["eye_w"]))))
    # 轴标签：轴名 / 数值 · 名次（第 1 名金色）
    fv = fonts.label_font(S["font_val"])
    for j, key in enumerate(axes):
        lx, ly = pt(R + 20, j)
        zero = top.get(key, 0) <= 0
        rank = p.ranks.get(key, 0)
        lab = P.six_label(key, rep.mode, lang)
        val = _value_text(key, p.six.get(key, 0), rep.mode, P.dead_estimated(p))
        rk = f"#{rank}" if rank else ""
        anchor, sx, sy = _anchor(j, n)
        dx, dy = s(4) * sx, s(8) * sy
        ft_l, lab = fonts.text(lab, S["font_axis"])
        y1, y2 = ly + dy - s(7), ly + dy + s(6)
        d.text((lx + dx, y1), lab, font=ft_l, fill=dim if zero else muted, anchor=anchor + "m")
        val_col = dim if zero else gold if rank == 1 else text
        d.text((lx + dx, y2), f"{val} {rk}".strip(), font=fv, fill=val_col, anchor=anchor + "m")


def _title_band(d, fonts, rep, k, lang):
    """顶部标题带（逻辑高 40，横跨全宽）："六维图" + 说明；斗魂另注"（16 人）"。"""
    S = RADAR_STYLE
    s = lambda v: v * k                 # noqa: E731
    cy = S["head_h"] / 2 + 2
    n_ax = len(axes_for(rep))
    name = TITLE[lang] if n_ax == 8 else ({"zh": f"{'六七'[n_ax - 6] if 6 <= n_ax <= 7 else n_ax}维图", "en": f"{n_ax} stats"}[lang])
    ft, title = fonts.text(name, S["font_title"])
    d.text((s(16), s(cy)), title, font=ft, fill=_rgb(S["text"]), anchor="lm")
    prof = (getattr(rep, "score8", None) or {}).get("profile") or "sr"
    note = (NOTE if prof == "sr" else NOTE_LOBBY)[lang]
    fnote, note = fonts.text(note, S["font_note"])
    d.text((s(16) + d.textlength(title, font=ft) + s(10), s(cy + 1)), note, font=fnote, fill=_rgb(S["muted"]), anchor="lm")


def render(rep, members=None, lang: str = "zh", out_scale: int = OUT_SCALE) -> bytes | None:
    """`members` = 要画的我方成员（我在前）；None = `members_for(rep)`。画不出来 / 太大 → None。
    out_scale：输出倍率（战报合图 2；WS3 Discord"六维图"按钮的单人高清图 3）。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        log.info("没有 Pillow，战报不带六维图")
        return None
    ps = list(members if members is not None else members_for(rep))[:5]
    if not ps or not all(p.six for p in ps):
        return None
    lang = P._lang(lang)
    S = RADAR_STYLE
    cols, rows, pos = layout(len(ps))
    k = DRAW_SCALE if out_scale <= OUT_SCALE else out_scale + 1      # 输出 3 倍时按 4 倍画再缩小（保持超采样）
    W, H = cols * S["panel_w"], S["head_h"] + rows * S["panel_h"]
    img = Image.new("RGB", (W * k, H * k), _rgb(S["bg"]))
    d = ImageDraw.Draw(img)
    fonts = _Fonts(ImageFont, k)
    top = P.six_top(rep)
    _title_band(d, fonts, rep, k, lang)
    for i, (p, (ox, oy)) in enumerate(zip(ps, pos)):
        _panel(img, d, fonts, rep, p, i, ox, oy, k, lang, top)
    out = img.resize((W * out_scale, H * out_scale), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", compress_level=6)              # optimize=True 只小 1%，却慢 2.5 倍（P7 实测）
    data = buf.getvalue()
    if len(data) > PALETTE_OVER:
        buf = io.BytesIO()
        out.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
        data = buf.getvalue()
    if len(data) > MAX_BYTES:
        log.info("六维图 %d 字节，超过 1 MB，不附图", len(data))
        return None
    return data


def diag() -> str:
    """诊断行（F.1 v6）：用示例对局画一次，`radar: ok` 或 `radar: <错误>`。"""
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        return "radar: no Pillow"
    try:
        rep = P.sample_report()
        data = render(rep, lang="en")
        if not data:
            return "radar: render returned nothing"
        return "radar: ok"
    except Exception as e:                # 诊断只报告，不抛
        return f"radar: {type(e).__name__}: {e}"[:200]
