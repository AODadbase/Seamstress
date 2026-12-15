"""R210 战报图：评分排名图（我方 5 人 / 全场 10 人）与全队评分曲线。PNG，样式与 radar.py 同一张 RADAR_STYLE 表
（格温蓝缝线边框、粉笔网格、针眼、金色只给第 1 名与王冠），字体走 radar._Fonts（打包字体 → 系统 CJK → Pillow）。

输入是**纯数据**（不是 Report），这样 Discord（刚结束的 Report）和回顾页组队战报（debriefs.json 里存的 game 记录）
画出来是同一张图：
- `rank_rows_from_report(rep, scope)` / `rank_rows_from_game(game, scope)` → [{name, champion, role, total, trank, me, mvp,
  slot, team, best: (维, 分)}]，scope = "mine"（我方）/ "all"（全场）
- `render_rank(rows, lang, n_all)`、`render_curve(curve, lang, lane_end)` → PNG bytes；画不出来（没 Pillow / 没数据）→ None
"""
from __future__ import annotations

import io
import logging

from . import radar
from .radar import RADAR_STYLE as S, _blend, _crown, _dash_path, _rgb, _rrect_path

log = logging.getLogger(__name__)

OUT_SCALE = 2
DRAW_SCALE = 3
RANK_W, ROW_H, HEAD_H, PAD = 600, 54, 44, 14
CURVE_W, CURVE_H = 600, 280
TEXT = {
    "zh": {"rank": "本局评分排名", "rank_all": "全场评分排名", "rank_note": "总分 0-100 · 分路加权 · 全场名次",
           "curve": "全队评分曲线", "curve_note": "每分钟快照评分 · 全队平均", "mine": "我方", "enemy": "敌方",
           "lane": "一塔", "min": "分钟", "best": "最强", "of": "全场 #{r}/{n}", "me": "（我）"},
    "en": {"rank": "Team rating ranking", "rank_all": "Lobby rating ranking", "rank_note": "0-100 · role-weighted · lobby rank",
           "curve": "Team rating over time", "curve_note": "per-minute snapshot · team average", "mine": "Us", "enemy": "Them",
           "lane": "1st tower", "min": "min", "best": "Best", "of": "#{r} of {n}", "me": " (me)"},
}
ROLE_SHORT = {"zh": {"TOP": "上单", "JUNGLE": "打野", "MIDDLE": "中单", "BOTTOM": "ADC", "UTILITY": "辅助"},
              "en": {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}}


def _lang(lang: str) -> str:
    return "zh" if lang == "zh" else "en"


def _best(six: dict, na=()) -> tuple:
    items = [(k, v) for k, v in (six or {}).items() if k not in na]
    return max(items, key=lambda kv: kv[1]) if items else ("", 0)


# ---------------------------------------------------------------- 行数据
def rank_rows_from_report(rep, scope: str = "mine") -> list:
    na = set((getattr(rep, "score8", None) or {}).get("na") or ())
    mine = sorted(rep.mine, key=lambda p: (not p.me, not p.party, -p.damage))
    slot = {id(p): i for i, p in enumerate(mine)}
    ps = rep.mine if scope == "mine" else rep.players
    rows = [{"name": p.name, "champion": p.champion, "role": getattr(p, "role", "") or p.pos, "total": float(getattr(p, "total", 0) or 0),
             "trank": int(getattr(p, "trank", 0) or 0), "me": p.me, "mvp": p.mvp, "mine": p.mine,
             "slot": slot.get(id(p), -1), "best": _best(p.six, na)} for p in ps]
    return sorted(rows, key=lambda r: (-r["total"], r["name"]))


def rank_rows_from_game(game: dict, scope: str = "mine", slots: dict | None = None) -> list:
    """game = postgame.game_detail（sv 3）；slots = {玩家下标: 线色序号}（组队战报的成员顺序），没有就按队内顺序。"""
    na = set(((game or {}).get("s8") or {}).get("na") or ())
    rows = []
    i = 0
    for ti, t in enumerate((game or {}).get("teams") or []):
        for j, p in enumerate(t.get("players") or []):
            if scope == "all" or ti == 0:
                sl = (slots or {}).get(i, j if ti == 0 else -1)
                rows.append({"name": p.get("name", ""), "champion": p.get("champion", ""), "role": p.get("role") or p.get("pos") or "",
                             "total": float(p.get("tot") or 0), "trank": int(p.get("trk") or 0), "me": bool(p.get("me")),
                             "mvp": bool(p.get("mvp")), "mine": ti == 0, "slot": sl, "best": _best(p.get("six") or {}, na)})
            i += 1
    return sorted(rows, key=lambda r: (-r["total"], r["name"]))


# ---------------------------------------------------------------- 画图公用
def _canvas(w, h, k):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (int(w * k), int(h * k)), _rgb(S["bg"]))
    return img, ImageDraw.Draw(img), radar._Fonts(ImageFont, k)


def _png(img, w, h) -> bytes | None:
    from PIL import Image
    out = img.resize((w * OUT_SCALE, h * OUT_SCALE), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", compress_level=6)
    data = buf.getvalue()
    if len(data) > radar.PALETTE_OVER:
        buf = io.BytesIO()
        out.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
        data = buf.getvalue()
    return data if len(data) <= radar.MAX_BYTES else None


def _head(d, fonts, k, title, note):
    s = lambda v: v * k                     # noqa: E731
    cy = HEAD_H / 2 + 2
    ft, title = fonts.text(title, S["font_title"])
    d.text((s(16), s(cy)), title, font=ft, fill=_rgb(S["text"]), anchor="lm")
    fn, note = fonts.text(note, S["font_note"])
    d.text((s(16) + d.textlength(title, font=ft) + s(10), s(cy + 1)), note, font=fn, fill=_rgb(S["muted"]), anchor="lm")


def _frame(d, k, x1, y1, x2, y2, color):
    s = lambda v: v * k                     # noqa: E731
    d.rounded_rectangle([s(x1 + 4), s(y1 + 4), s(x2 - 4), s(y2 - 4)], radius=s(S["border_r"] + 2), fill=_rgb(S["panel"]))
    ins = S["border_inset"]
    _dash_path(d, _rrect_path(s(x1 + ins), s(y1 + ins), s(x2 - ins), s(y2 - ins), s(S["border_r"])),
               _rgb(color), s(S["border_w"]), s(S["border_dash"][0]), s(S["border_dash"][1]))


# ---------------------------------------------------------------- 排名图
def render_rank(rows: list, lang: str = "zh", n_all: int = 10, scope: str = "mine") -> bytes | None:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])
    if not rows:
        return None
    lang = _lang(lang)
    tx = TEXT[lang]
    k = DRAW_SCALE
    s = lambda v: v * k                     # noqa: E731
    h = HEAD_H + PAD + len(rows) * ROW_H + PAD
    img, d, fonts = _canvas(RANK_W, h, k)
    _head(d, fonts, k, tx["rank"] if scope == "mine" else tx["rank_all"], tx["rank_note"])
    _frame(d, k, 0, HEAD_H - 6, RANK_W, h, S["gwen"])
    text, muted, gold, deep = _rgb(S["text"]), _rgb(S["muted"]), _rgb(S["gold"]), _rgb(S["bg_deep"])
    panel = _rgb(S["panel"])
    bar_x0, bar_x1 = 262, 482
    for i, r in enumerate(rows):
        y = HEAD_H + PAD + i * ROW_H
        cy = y + ROW_H / 2
        if r.get("mine", True) and r.get("slot", -1) >= 0:
            col = _rgb(S["threads"][r["slot"] % len(S["threads"])])
        else:
            col = _rgb(S["gwen_lo"]) if r.get("mine", True) else _rgb(S["dim"])
        # 名次纽扣：第 1 名金色描边
        b = 24
        bx = 26
        d.ellipse([s(bx), s(cy - b / 2), s(bx + b), s(cy + b / 2)], fill=deep, outline=gold if i == 0 else col, width=max(1, round(s(1.5))))
        fb, num = fonts.text(str(i + 1), 11)
        d.text((s(bx + b / 2), s(cy)), num, font=fb, fill=gold if i == 0 else text, anchor="mm")
        # 名字（最醒目）+（我）+ 王冠；下一行英雄 · 分路
        nx = bx + b + 10
        fn, name = fonts.text((r.get("name") or "?")[:14], 14)
        d.text((s(nx), s(cy - 8)), name, font=fn, fill=text if r.get("mine", True) else muted, anchor="lm")
        xe = s(nx) + d.textlength(name, font=fn)
        if r.get("me"):
            fm, mk = fonts.text(tx["me"], 10)
            d.text((xe + s(2), s(cy - 8)), mk, font=fm, fill=muted, anchor="lm")
            xe += s(2) + d.textlength(mk, font=fm)
        if r.get("mvp"):
            _crown(d, xe + s(5), s(cy - 13), s(10), _rgb(S["gold_hi"]), s(1.3))
        role = ROLE_SHORT[lang].get(r.get("role") or "", "")
        sub = " · ".join(x for x in (r.get("champion") or "", role) if x)
        fc, sub = fonts.text(sub, 10.5)
        d.text((s(nx), s(cy + 10)), sub, font=fc, fill=col, anchor="lm")
        # 分数条：粉笔底槽 + 线色实条（针脚收尾）
        tot = max(0.0, min(100.0, float(r.get("total") or 0)))
        groove = _blend(_rgb(S["muted"]), S["grid_alpha"], panel)
        _dash_path(d, [(s(bar_x0), s(cy)), (s(bar_x1), s(cy))], groove, s(1), s(2), s(4), closed=False)
        xe = bar_x0 + (bar_x1 - bar_x0) * tot / 100
        d.rounded_rectangle([s(bar_x0), s(cy - 5), s(max(bar_x0 + 6, xe)), s(cy + 5)], radius=s(5), fill=_blend(col, 0.85, panel))
        er = S["eye_r"]
        d.ellipse([s(xe) - s(er), s(cy) - s(er), s(xe) + s(er), s(cy) + s(er)], fill=deep, outline=col, width=max(1, round(s(S["eye_w"]))))
        # 右侧：总分 + 全场名次 + 最强一维
        fs, sc = fonts.text(f"{tot:.0f}", 16)
        d.text((s(RANK_W - 26), s(cy - 7)), sc, font=fs, fill=gold if i == 0 else text, anchor="rm")
        dim, dv = r.get("best") or ("", 0)
        info = tx["of"].format(r=r.get("trank") or "–", n=n_all)
        if dim:
            from . import score8
            info += f" · {score8.dim_name(dim, lang)} {int(dv)}"
        fi, info = fonts.text(info, 9.5)
        d.text((s(RANK_W - 26), s(cy + 11)), info, font=fi, fill=muted, anchor="rm")
    return _png(img, RANK_W, h)


# ---------------------------------------------------------------- 评分曲线
def render_curve(curve: dict | None, lang: str = "zh", lane_end: float | None = None) -> bytes | None:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    if not curve or len(curve.get("t") or []) < 2:
        return None
    lang = _lang(lang)
    tx = TEXT[lang]
    k = DRAW_SCALE
    s = lambda v: v * k                     # noqa: E731
    img, d, fonts = _canvas(CURVE_W, CURVE_H, k)
    _head(d, fonts, k, tx["curve"], tx["curve_note"])
    _frame(d, k, 0, HEAD_H - 6, CURVE_W, CURVE_H, S["gwen"])
    text, muted, panel, deep = _rgb(S["text"]), _rgb(S["muted"]), _rgb(S["panel"]), _rgb(S["bg_deep"])
    grid = _blend(muted, S["grid_alpha"], panel)
    x0, x1, y0, y1 = 52, CURVE_W - 70, HEAD_H + 22, CURVE_H - 38
    ts = [float(t) for t in curve["t"]]
    tmin, tmax = ts[0], ts[-1]
    vals = [v for key in ("mine", "enemy") for v in curve.get(key) or []]
    lo = max(0, int(min(vals) // 10) * 10 - 10)
    hi = min(100, int(max(vals) // 10) * 10 + 20)
    if hi - lo < 30:
        hi = min(100, lo + 30)
        lo = hi - 30
    X = lambda t: x0 + (x1 - x0) * (t - tmin) / max(1e-6, tmax - tmin)      # noqa: E731
    Y = lambda v: y1 - (y1 - y0) * (v - lo) / (hi - lo)                    # noqa: E731
    fa = fonts.label_font(9.5)
    for v in range(lo, hi + 1, 10):
        _dash_path(d, [(s(x0), s(Y(v))), (s(x1), s(Y(v)))], grid, s(S["grid_w"]), s(S["grid_dash"][0]), s(S["grid_dash"][1]), closed=False)
        d.text((s(x0 - 8), s(Y(v))), str(v), font=fa, fill=muted, anchor="rm")
    step = 5 if tmax - tmin > 12 else 2
    t = int(tmin)
    while t <= tmax:
        if t % step == 0 or t == int(tmin):
            d.text((s(X(t)), s(y1 + 12)), f"{t}", font=fa, fill=muted, anchor="mm")
        t += 1
    fu, unit = fonts.text(tx["min"], 9.5)
    d.text((s(x1 + 8), s(y1 + 12)), unit, font=fu, fill=muted, anchor="lm")
    if lane_end and tmin <= lane_end / 60 <= tmax:
        lx = X(lane_end / 60)
        _dash_path(d, [(s(lx), s(y0)), (s(lx), s(y1))], _rgb(S["gold"]), s(1), s(3), s(3), closed=False)
        fl, lab = fonts.text(tx["lane"], 9.5)
        d.text((s(lx + 4), s(y0 + 6)), lab, font=fl, fill=_rgb(S["gold"]), anchor="lm")
    series = (("enemy", _rgb(S["threads"][1])), ("mine", _rgb(S["gwen"])))       # 我方的线最后画（在最上层）
    # 两条线的末端标签至少隔 14 px（按末值高低上下错开，不叠字）
    ends = {k: Y(float((curve.get(k) or [0])[-1])) for k, _c in series}
    gap = 14 - abs(ends["mine"] - ends["enemy"])
    if gap > 0:
        up = "mine" if ends["mine"] <= ends["enemy"] else "enemy"
        ends[up] -= gap / 2
        ends["enemy" if up == "mine" else "mine"] += gap / 2
    for key, col in series:
        ys = curve.get(key) or []
        pts = [(s(X(t)), s(Y(v))) for t, v in zip(ts, ys)]
        if len(pts) < 2:
            continue
        d.line(pts, fill=col, width=max(1, round(s(S["stroke"]))), joint="curve")
        er = S["eye_r"]
        lx, ly = pts[-1]
        d.ellipse([lx - s(er), ly - s(er), lx + s(er), ly + s(er)], fill=deep, outline=col, width=max(1, round(s(S["eye_w"]))))
        fv, lab = fonts.text(f"{tx[key]} {ys[-1]:.0f}", 10.5)
        d.text((lx + s(8), s(ends[key])), lab, font=fv, fill=col, anchor="lm")
    return _png(img, CURVE_W, CURVE_H)
