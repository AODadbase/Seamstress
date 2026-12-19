"""/最近对战 的合成图：左边每局评分走势，右边八维均分雷达（第二期：组排时两个人叠在一起）。

沿用战报的画布（`charts._Cv`：同一套色值 token、字体、3 倍导出、≤ 1 MB），宽高和横版整卡一样（550 × 350u，Discord 桌面单图框）。
分数一律是战报的显示刻度（`score8.disp`，3.0–16.0）；雷达半径按内部 0–100（和战报雷达一样）。
- 走势：横轴 = 对局先后（左旧右新），点 = 那一局的总评分，实心 = 胜、空心 = 负；≥ 15 局叠 5 局滑动平均（虚线）。
- 雷达：只画这一段里有数据的维度（大乱斗等模式不适用的维度整段都是 n/a → 不画这根轴）。
"""
from __future__ import annotations

import logging
import math

from seamstress import charts as C, score8

log = logging.getLogger(__name__)

W, H = C.WIDE_W, 300
MA_MIN, MA_K = 15, 5
TICKS = (4, 7, 10, 13, 16)
PLOT = (40, 338, 46, 230)          # x0, x1, y0, y1（u）
SEAM_X = 356
RADAR = (453, 140, 54)             # cx, cy, R
TX = {"zh": {"trend": "每局评分", "new": "最新", "win": "胜", "lose": "负",
             "ma": "{k} 局平均", "overall": "综合", "partial": "已算 {a}/{b} 场"},
      "en": {"trend": "Rating per game", "radar": "Average by dimension", "new": "latest", "win": "W",
             "lose": "L", "ma": "{k}-game avg", "overall": "Overall", "partial": "{a}/{b} games so far"}}


def moving_avg(vals: list, k: int = MA_K) -> list:
    """前 k − 1 个点用已有的点平均（曲线从第一局就开始，不从第 k 局才冒出来）。"""
    out, run = [], 0.0
    for i, v in enumerate(vals):
        run += v
        if i >= k:
            run -= vals[i - k]
        out.append(run / min(i + 1, k))
    return out


def _y(v_disp: float) -> float:
    lo, hi = score8.DISP_MIN, score8.disp(100)
    t = (max(lo, min(hi, v_disp)) - lo) / (hi - lo)
    return PLOT[3] - t * (PLOT[3] - PLOT[2])


def render(series: list, lang: str = "zh", partial: tuple | None = None) -> bytes | None:
    """series = [{"name", "color"(token), "games": [{"total": 内部分, "win": bool}]（旧 → 新）, "dims": {维: 内部分}}]，
    第一组是主角。partial = (已算, 总数)：分段结果在图上标一句。→ PNG 字节（> 1 MB 或出错 → None）。"""
    try:
        return _render(series, "zh" if lang == "zh" else "en", partial)
    except Exception:
        log.warning("/最近对战：出图失败", exc_info=True)
        return None


def _vals(cv, x: float, y: float, vt: list, u: float, anc: str, step: float = 14) -> None:
    """一个轴上的分数：单人一个数；组排两个数上下排（step > 0 往下、< 0 往上），各用自己那条线的颜色。"""
    for i, (v, col) in enumerate(vt):
        cv.text(x, y + i * step, v, u, col, "num", 600, anchor=anc)


def _render(series: list, lang: str, partial) -> bytes | None:
    tx = TX[lang]
    cv = C._Cv(W, H)
    muted, faint, text2 = cv.c("muted"), cv.a("faint", .8), cv.c("text2")
    grid = cv.a("white", C.S["line_a"])
    sm, xs = 15, 13

    # ---- 走势
    x0, x1, y0, y1 = PLOT
    cv.text(x0, 20, tx["trend"], sm, text2)
    if partial:
        cv.text(SEAM_X - 12, 20, tx["partial"].format(a=partial[0], b=partial[1]), xs, muted, anchor="r")
    for t in TICKS:
        y = _y(t)
        cv.line(x0, y, x1, y, grid, 1)
        cv.text(x0 - 8, y, f"{t}", xs, muted, "num", 500, anchor="r")
    n = max((len(s["games"]) for s in series), default=0)
    step = (x1 - x0) / max(1, n - 1) if n > 1 else 0
    xat = (lambda i: x0 + i * step) if n > 1 else (lambda i: x1)          # 只有一局：放在右端（"最新"那头）
    r = 3.4 if n <= 30 else 2.8
    face = cv.c("bg")
    for s in series:
        col = cv.c(s.get("color") or "gwen_hi")
        pts = [(xat(i), _y(score8.disp(g["total"])), g["win"]) for i, g in enumerate(s["games"]) if g.get("total") is not None]
        line_c = C._mix(col, .45, face)
        for a, b in zip(pts, pts[1:]):
            cv.line(a[0], a[1], b[0], b[1], line_c, 1.2)
        if len(pts) >= MA_MIN:
            ma = moving_avg([score8.disp(g["total"]) for g in s["games"] if g.get("total") is not None])
            mpts = [(p[0], _y(v)) for p, v in zip(pts, ma)]
            C._dash_path(cv, mpts, C._mix(col, .9, face), 2.4, (6, 4))      # 整条线一个虚线节奏（逐段画会每段重新起头，看着断断续续）
        for x, y, win in pts:
            if win:
                cv.dot(x, y, r, col)
            else:
                cv.dot(x, y, r, col)
                cv.dot(x, y, r - 1.4, face)
    # 横轴右端 + 图例（单独一行，不和横轴字挤在一起）
    cv.text(x1, y1 + 16, tx["new"], xs, muted, anchor="r")       # 只标右端「最近」（George 12-19：顺序对就行，不用标两头）
    ly, lx = H - 24, x0
    col0 = cv.c(series[0].get("color") or "gwen_hi") if series else cv.c("gwen_hi")
    cv.dot(lx + 3.4, ly, 3.4, col0)
    lx += 12 + cv.text(lx + 12, ly, tx["win"], xs, muted) + 16
    cv.dot(lx + 3.4, ly, 3.4, col0)
    cv.dot(lx + 3.4, ly, 2.0, face)
    lx += 12 + cv.text(lx + 12, ly, tx["lose"], xs, muted) + 16
    if any(len([g for g in s["games"] if g.get("total") is not None]) >= MA_MIN for s in series):
        cv.line(lx, ly, lx + 18, ly, C._mix(col0, .9, face), 2.4, dash=(6, 4))
        lx += 24 + cv.text(lx + 24, ly, tx["ma"].format(k=MA_K), xs, muted) + 16

    # ---- 缝线
    cv.line(SEAM_X, 14, SEAM_X, H - 14, cv.a("white", C.S["line_strong_a"]), 1, dash=C.S["card"]["seam_dash"])

    # ---- 雷达
    cx, cy, R = RADAR
    axes = [d for d in score8.DIMS if any(d in (s.get("dims") or {}) for s in series)]
    nd = C.TEXT["zh"]["n_dims"].get(len(axes), "") if lang == "zh" else ""
    cv.text(SEAM_X + 16, 20, (f"{nd}维均分" if nd else "各维均分") if lang == "zh" else tx["radar"], sm, text2)
    if len(axes) >= 3:
        ang = [-math.pi / 2 + 2 * math.pi * i / len(axes) for i in range(len(axes))]
        ring_c = C._mix(C._rgb(C.S["faint"]), .55, face)
        for ring in (0.25, 0.5, 0.75, 1.0):
            cv.poly([(cx + R * ring * math.cos(a), cy + R * ring * math.sin(a)) for a in ang],
                    outline=C._mix(C._rgb(C.S["faint"]), .8, face) if ring == 1 else ring_c, w=1)
        for a in ang:
            cv.line(cx, cy, cx + R * math.cos(a), cy + R * math.sin(a), ring_c, 0.6)
        # 轴名和战报雷达一样用短名（DIM_LABEL：输出 / 地图 / DMG …），下面一行是主角这一维的均分（显示量纲；George 12-19：
        # 每个端点都要看得到分数）。顶端那根轴分数放在名字上面，底端放在下面，都不压到雷达。
        dims0 = (series[0].get("dims") or {}) if series else {}
        for a, d in zip(ang, axes):
            ca, sa = math.cos(a), math.sin(a)
            lx_, ly_ = cx + (R + 9) * ca, cy + (R + 9) * sa
            anc = "m" if abs(ca) < .3 else ("l" if ca > 0 else "r")
            vals = [((s_.get("dims") or {}).get(d), cv.c(s_.get("color") or "gwen_hi") if len(series) > 1 else text2)
                    for s_ in series[:2]]
            vt = [(score8.disp_text(v) if v is not None else "–", c_) for v, c_ in vals]
            if abs(ca) < .3 and sa < 0:                  # 顶端：分数在上、名字在下
                cv.text(lx_, ly_ - 2, C.DIM_LABEL[lang].get(d, d), xs, muted, C._dim_font(lang, d), anchor=anc)
                _vals(cv, lx_, ly_ - 2 - 14 * len(vt), vt, xs, anc)   # 从上往下：主角、组排的人、轴名（和其他轴同一顺序）
            elif abs(ca) < .3:                           # 底端：名字在上、分数在下
                cv.text(lx_, ly_ + 2, C.DIM_LABEL[lang].get(d, d), xs, muted, C._dim_font(lang, d), anchor=anc)
                _vals(cv, lx_, ly_ + 16, vt, xs, anc)
            else:                                        # 两侧：名字和分数上下两行，整体以端点为中心
                top_ = ly_ - 7 * len(vt)                 # 名字 + 1 或 2 行分数，整体以端点为中心
                cv.text(lx_, top_, C.DIM_LABEL[lang].get(d, d), xs, muted, C._dim_font(lang, d), anchor=anc)
                _vals(cv, lx_, top_ + 14, vt, xs, anc)
        for k, s in enumerate(series):
            col = cv.c(s.get("color") or "gwen_hi")
            dims = s.get("dims") or {}
            pts = [(cx + R * max(0.04, min(1.0, (dims.get(d) or 0) / 100)) * math.cos(a),
                    cy + R * max(0.04, min(1.0, (dims.get(d) or 0) / 100)) * math.sin(a)) for a, d in zip(ang, axes)]
            cv.glaze(pts, col, .22 if k == 0 else .16)
            cv.poly(pts, outline=col, w=2.0 if k == 0 else 1.6)
    # 综合（每个人一行；组排时前面一条色签 = 图里那条线的颜色）
    oy = H - 24 - 24 * (len(series) - 1)
    for s in series:
        tot = [g["total"] for g in s["games"] if g.get("total") is not None]
        if not tot:
            continue
        col = cv.c(s.get("color") or "gwen_hi")
        x = SEAM_X + 16
        if len(series) > 1:
            cv.rect(x, oy - 1.5, x + 12, oy + 1.5, col)
            x += 18
            lab = cv.ty.fit(s.get("name") or "?", xs, 96)
        else:
            lab = tx["overall"]
        w = cv.text(x, oy, lab, xs, muted)
        cv.text(x + w + 8, oy, score8.disp_text(sum(tot) / len(tot)), 21, col, "num", 600)
        oy += 24
    return cv.png()
