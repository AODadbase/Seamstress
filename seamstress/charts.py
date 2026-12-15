"""R210 战报图（按 r210/ui-spec.md v2）：排名图（峡谷 / 大乱斗 5 行；斗魂按队）、领先曲线、维度对比表。PNG。

- 单位 u = 逻辑像素，画布宽 400u，导出 ×3（1200 px）；字号阶梯只有 17 / 20 / 26 / 34u（`REPORT_STYLE`，改版式只改这张表）。
- 颜色只用 `ui/index.html` `:root` 的 token（`REPORT_STYLE["tok"]` 登记了对应关系）：金色只给第 1 名，格温蓝 + 薰衣草标记条只给"我"，
  队友银色；不用红色、不用 emoji、不用五色线。
- 字体：系统无衬线（微软雅黑 / 苹方 / Noto CJK…）+ 系统等宽（Consolas / Menlo / DejaVu Sans Mono，只排数字）；
  名字逐字符回退到其他系统字体，仍有 > 30% 画不出 → 显示"<英雄名>玩家"。数字字段一律右对齐，不依赖等宽。
- 输入是**纯数据**（不是 Report）：`rank_rows_from_report` / `rank_rows_from_game` + `head_from_report` / `head_from_game`，
  所以 Discord（刚结束的 Report）和回顾页（debriefs.json 里的 game 记录）画出来是同一张图。
- 所有 `render_*`：画不出来（没 Pillow / 没数据 / 超过 1 MB）→ None，调用方少一张图、文字照发。
"""
from __future__ import annotations

import io
import logging
import math
import os
import sys

log = logging.getLogger(__name__)

SCALE = 3                      # 导出像素 = u × 3
SS = 2                         # 超采样（画 ×6，缩到 ×3）
MAX_BYTES = 1024 * 1024
PALETTE_OVER = 400 * 1024
W = 400

REPORT_STYLE = {
    "w": W, "xs": 17, "sm": 20, "md": 26, "lg": 34,
    # 排名图
    "head_h": 44, "row_h": 52, "row_gap": 3, "row_x": (6, 394), "rank_cx": 23, "name_x": 42, "name_w": 152,
    "title_x": (208, 320), "score_x": 390, "seam_x": (42, 390), "seam_y": 48.5, "cut": 5,
    # 斗魂
    "arena_head_h": 42, "arena_row_h": 28, "arena_my_h": 50, "arena_gap": 2, "arena_cells": ((40, 204), (226, 390)),
    # 领先曲线
    "curve_h": 262, "plot_x": (50, 340), "plot_y": (68, 194), "lane_us_y": 44, "lane_them_y": 218, "axis_y": 246,
    "halves": (12, 16, 20, 24, 32, 40, 60),
    "arena_sub_h": 30,
    # 维度对比
    "mx_head_h": 52, "mx_row_h": 29.5, "mx_col_x": 60, "mx_col_w": 66,
    # 颜色
    "bg": "#0D1430", "surface3": "#141D45", "surface2": "#283668", "text": "#F5F7FF", "text2": "#C9D2EE", "muted": "#9AA6CC",
    "faint": "#5B6378", "gwen": "#7BA4F0", "gwen_hi": "#B4CCFF", "lavender": "#C9B8F0", "silver": "#C7CFDF",
    "silver_lo": "#7D879C", "gold": "#E8C77A", "team_us": "#5A79B6", "chalk": "#9AA6CC", "mist": "#EEF3FF",
    "line_a": 0.08, "line_strong_a": 0.16, "surface2_a": 0.72,
    "tok": {"bg": "--bg", "surface3": "--surface-3", "surface2": "--surface-2", "text": "--text", "text2": "--text-2",
            "muted": "--muted", "faint": "--faint", "gwen": "--gwen", "gwen_hi": "--gwen-hi", "lavender": "--lavender",
            "silver": "--silver", "silver_lo": "--silver-lo", "gold": "--gold", "team_us": "--team-us", "chalk": "--chalk",
            "mist": "--mist"},
}
S = REPORT_STYLE

TEXT = {
    "zh": {"win": "胜利", "lose": "失利", "end": "结束", "place": "第 {n} 名", "me": "我", "unscored": "未计分", "eog": "仅结算",
           "curve": "领先曲线", "curve_note": "我方评分 − 敌方评分 · 每分钟", "us": "我方", "them": "敌方", "min": "分",
           "ev": {"first_tower": "一塔", "dragon": "龙", "herald": "先锋", "baron": "大龙", "elder": "远古", "grubs": "巢虫",
                  "atakhan": "厄塔汗"},
           "teams": "{n} 队", "player": "{c}玩家", "note_role": "50 = 同分路平均", "note_lobby": "50 = 本局 {n} 人平均",
           "mx_team": "下划线 = 队内最高", "mx_gold": "金色 = 全场第 1"},
    "en": {"win": "VICTORY", "lose": "DEFEAT", "end": "GAME OVER", "place": "#{n}", "me": "me", "unscored": "not rated", "eog": "end screen only",
           "curve": "Lead", "curve_note": "our rating − theirs · per minute", "us": "Us", "them": "Them", "min": "min",
           "ev": {"first_tower": "Tower", "dragon": "Drake", "herald": "Herald", "baron": "Baron", "elder": "Elder", "grubs": "Grubs",
                  "atakhan": "Atakhan"},
           "teams": "{n} teams", "player": "{c} player", "note_role": "50 = role average", "note_lobby": "50 = average of the {n} players",
           "mx_team": "underline = best on team", "mx_gold": "gold = best in game"},
}
ROLE_SHORT = {"zh": {"TOP": "上单", "JUNGLE": "打野", "MIDDLE": "中单", "BOTTOM": "下路", "UTILITY": "辅助"},
              "en": {"TOP": "TOP", "JUNGLE": "JG", "MIDDLE": "MID", "BOTTOM": "BOT", "UTILITY": "SUP"}}
AXIS_SHORT = {"zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "support": "支援", "cc": "控制", "map": "地图",
                     "survive": "存活", "vision": "视野"},
              "en": {"kda": "KDA", "dmg": "DMG", "tank": "TANK", "farm": "ECON", "support": "SUP", "cc": "CC", "map": "MAP",
                     "survive": "SURV", "vision": "VIS"}}
MONO_CH = frozenset("0123456789#/:+−-–.%")


def _lang(lang: str) -> str:
    return "zh" if str(lang or "").startswith("zh") else "en"


def _rgb(h: str) -> tuple:
    return tuple(bytes.fromhex(h.lstrip("#")))


def _mix(c, a: float, base) -> tuple:
    return tuple(round(c[i] * a + base[i] * (1 - a)) for i in range(3))


# ---------------------------------------------------------------- 字体
REPORT_FONTS = {
    "sans": {"win32": [(r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"), (r"C:\Windows\Fonts\simhei.ttf", None)],
             "darwin": [("/System/Library/Fonts/PingFang.ttc", None), ("/System/Library/Fonts/Hiragino Sans GB.ttc", None),
                        ("/System/Library/Fonts/STHeiti Medium.ttc", None)],
             "linux": [("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
                       ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"),
                       ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", None), ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", None)]},
    "mono": {"win32": [(r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\consolab.ttf")],
             "darwin": [("/System/Library/Fonts/Menlo.ttc", None), ("/System/Library/Fonts/Monaco.ttf", None)],
             "linux": [("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")]},
    # 名字缺字时逐字符回退（越南 / 土耳其 / 韩 / 日 / 泰 / 阿拉伯…）
    "fallback": {"win32": [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\malgun.ttf", r"C:\Windows\Fonts\YuGothR.ttc",
                           r"C:\Windows\Fonts\LeelawUI.ttf", r"C:\Windows\Fonts\seguisym.ttf"],
                 "darwin": ["/System/Library/Fonts/AppleSDGothicNeo.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
                            "/System/Library/Fonts/Supplemental/Thonburi.ttc", "/System/Library/Fonts/GeezaPro.ttc",
                            "/System/Library/Fonts/Helvetica.ttc"],
                 "linux": ["/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                           "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/unifont/unifont.otf"]},
}


def _plat() -> str:
    return "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"


class _Type:
    """文字排版：sans / 等宽数字分段，逐字符回退，按实测像素宽截断。所有尺寸传 u。"""

    def __init__(self, k: float):
        from PIL import ImageFont
        self.IF, self.k = ImageFont, k
        pl = _plat()
        self.sans = next(((a, b) for a, b in REPORT_FONTS["sans"][pl] if os.path.exists(a)), None)
        if self.sans is None:
            from . import radar
            f = radar.system_font() or radar.bundled_font()[0]
            self.sans = (f, None)
        self.mono = next(((a, b) for a, b in REPORT_FONTS["mono"][pl] if os.path.exists(a)), None) or self.sans
        self.fallbacks = [f for f in REPORT_FONTS["fallback"][pl] if os.path.exists(f)]
        self._fonts: dict = {}
        self._miss: dict = {}

    def font(self, path, u: float):
        key = (path, round(u * self.k))
        if key not in self._fonts:
            try:
                self._fonts[key] = self.IF.truetype(path, key[1]) if path else self.IF.load_default(key[1])
            except Exception:
                self._fonts[key] = self.IF.load_default()
        return self._fonts[key]

    def _pick(self, pair, bold: bool):
        """(字体路径, 需要描边加粗?)"""
        a, b = pair
        if bold and b and os.path.exists(b):
            return b, False
        return a, bold

    def missing(self, path, ch: str) -> bool:
        if ch.isspace():
            return False
        key = (path, ch)
        if key not in self._miss:
            try:
                from PIL import Image, ImageDraw
                f = self.font(path, 24 / self.k)

                def g(c):
                    im = Image.new("L", (48, 48))
                    ImageDraw.Draw(im).text((4, 4), c, font=f, fill=255)
                    return im.tobytes()
                a = g(ch)
                self._miss[key] = a == g("\U0010FFFD") or not any(a)
            except Exception:
                self._miss[key] = True
        return self._miss[key]

    def runs(self, s: str, u: float, bold: bool = False, mono: bool = True) -> list:
        """[(字体, 文字, 描边宽)]：数字走等宽，其余走 sans；sans 画不出的字逐个找回退字体，都没有 → "·"。"""
        out = []
        sp, sb = self._pick(self.sans, bold)
        mp, mb = self._pick(self.mono, bold)
        for ch in str(s or ""):
            if mono and ch in MONO_CH:
                path, fake = mp, mb
            elif not self.missing(sp, ch):
                path, fake = sp, sb
            else:
                path = next((f for f in self.fallbacks if not self.missing(f, ch)), None)
                fake = bold
                if path is None:
                    path, ch, fake = sp, "·", sb
            if out and out[-1][0] == path and out[-1][2] == fake:
                out[-1][1] += ch
            else:
                out.append([path, ch, fake])
        stroke = max(1, round(u * self.k * 0.016))
        return [(self.font(p, u), t, stroke if fake else 0) for p, t, fake in out]

    def width(self, s: str, u: float, bold: bool = False, mono: bool = True) -> float:
        """宽度（u）。"""
        return sum(f.getlength(t) + 2 * st for f, t, st in self.runs(s, u, bold, mono)) / self.k

    def fit(self, s: str, u: float, maxw: float, bold: bool = False, keep: int = 4, mono: bool = True) -> str:
        s = str(s or "")
        if self.width(s, u, bold, mono) <= maxw:
            return s
        while len(s) > keep and self.width(s + "…", u, bold, mono) > maxw:
            s = s[:-1]
        return s.rstrip() + "…"

    def draw(self, d, x: float, y: float, s: str, u: float, fill, bold: bool = False, anchor: str = "l", mono: bool = True) -> float:
        """在 (x, y) 画一行字，y = 行的垂直中心（u）；anchor l / r / m。返回宽度（u）。"""
        runs = self.runs(s, u, bold, mono)
        w = sum(f.getlength(t) + 2 * st for f, t, st in runs)
        px = x * self.k - (w if anchor == "r" else w / 2 if anchor == "m" else 0)
        for f, t, st in runs:
            d.text((px + st, y * self.k), t, font=f, fill=fill, anchor="lm", stroke_width=st, stroke_fill=fill)
            px += f.getlength(t) + 2 * st
        return w / self.k

    def name(self, s: str, champion: str, lang: str) -> tuple[str, bool]:
        """(显示名, 是否代替名)：回退之后仍有 > 30% 的字画不出 → "<英雄名>玩家"。Riot ID 的 #tag 不显示。"""
        s = str(s or "").split("#")[0].strip() or "?"
        sp = self.sans[0]
        bad = sum(1 for ch in s if self.missing(sp, ch) and all(self.missing(f, ch) for f in self.fallbacks))
        if bad / max(1, len(s)) > 0.3:
            return TEXT[lang]["player"].format(c=champion or "?"), True
        return s, False


def _canvas(w: float, h: float):
    from PIL import Image, ImageDraw
    k = SCALE * SS
    img = Image.new("RGB", (round(w * k), round(h * k)), _rgb(S["bg"]))
    return img, ImageDraw.Draw(img), _Type(k), k


def _png(img, w: float, h: float) -> bytes | None:
    from PIL import Image
    out = img.resize((round(w * SCALE), round(h * SCALE)), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", compress_level=6)
    data = buf.getvalue()
    if len(data) > PALETTE_OVER:
        buf = io.BytesIO()
        out.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
        data = buf.getvalue()
    return data if len(data) <= MAX_BYTES else None


def _cloth(d, k, x1, y1, x2, y2, cut=None):
    """行 / 卡片的"布"：--surface-3 面 + 内侧 2u 处 1u 明线 + 右上角剪口。"""
    cut = S["cut"] if cut is None else cut
    bg, face = _rgb(S["bg"]), _rgb(S["surface3"])

    def poly(a, b, c, e, ct):
        return [(a * k, b * k), ((c - ct) * k, b * k), (c * k, (b + ct) * k), (c * k, e * k), (a * k, e * k)]
    d.polygon(poly(x1, y1, x2, y2, cut), fill=face)
    line = _mix((255, 255, 255), S["line_a"], face)
    d.line(poly(x1 + 2, y1 + 2, x2 - 2, y2 - 2, cut - 1) + [((x1 + 2) * k, (y1 + 2) * k)], fill=line, width=max(1, round(k)))
    return bg, face


def _dash(d, k, x1, x2, y, color, w, on=3.0, off=2.4):
    x = x1
    while x < x2:
        d.line([(x * k, y * k), (min(x2, x + on) * k, y * k)], fill=color, width=max(1, round(w * k)))
        x += on + off


# ---------------------------------------------------------------- 行数据
def _team_ranks(rows: list) -> None:
    """队内名次按**显示用的整数总分**算并列（同样 50 分不会一个 #2 一个 #3）；未计分的名次 0。"""
    ints = [round(r["total"]) for r in rows if r["scored"]]
    for r in rows:
        r["rank"] = 1 + sum(1 for x in ints if x > round(r["total"])) if r["scored"] else 0


def _row(name, champion, role, title, total, trank, n_all, me, mvp, scored, six, ranks, group=0, place=0, mine=True) -> dict:
    return {"name": name, "champion": champion, "role": role or "", "title": title or "", "total": float(total or 0),
            "trank": int(trank or 0), "n_all": n_all, "me": bool(me), "mvp": bool(mvp), "scored": bool(scored), "mine": bool(mine),
            "six": dict(six or {}), "ranks": dict(ranks or {}), "group": group, "place": int(place or 0), "rank": 0}


def rank_rows_from_report(rep, scope: str = "mine", lang: str = "zh") -> list:
    """scope = "mine"（我们这一队，`postgame.squad` 的顺序）/ "all"（全场，按总分）。"""
    from . import broadcast, postgame as P
    lang = _lang(lang)
    ok = P.rated(rep)
    arena = rep.mode == "CHERRY"
    ps = P.squad(rep) if scope in ("mine", "squad") else sorted(rep.players, key=P.team_order_key)
    mine = {id(p) for p in P.squad(rep)}
    rows = [_row(p.name, p.champion, getattr(p, "role", ""), broadcast.text(p.btitle, lang), p.total, p.trank, len(rep.players),
                 p.me, p.mvp, ok and not getattr(p, "afk", False), p.six, p.ranks,
                 group=(p.sub if arena and p.sub else p.team), place=getattr(p, "place", 0), mine=id(p) in mine) for p in ps]
    _team_ranks(rows)
    return rows


def rank_rows_from_game(game: dict, scope: str = "mine", slots: dict | None = None, lang: str = "zh") -> list:
    """game = postgame.game_detail（sv 3）。slots 是旧接口留下的参数（线色序号），现在不用。"""
    from . import broadcast, postgame as P
    lang = _lang(lang)
    s8 = (game or {}).get("s8") or {}
    ok = not s8.get("unrated")
    teams = (game or {}).get("teams") or []
    n_all = sum(len(t.get("players") or []) for t in teams)
    rows = []
    for ti, t in enumerate(teams):
        if scope != "all" and ti != 0:
            continue
        for p in t.get("players") or []:
            ns = type("N", (), {"afk": bool(p.get("afk")), "total": p.get("tot") or 0, "mvp": bool(p.get("mvp")),
                                "six": p.get("six") or {}, "name": p.get("name", "")})
            rows.append((P.team_order_key(ns), _row(p.get("name", ""), p.get("champion", ""), p.get("role") or "",
                                                     broadcast.text(p.get("bt") or "", lang), p.get("tot"), p.get("trk"), n_all,
                                                     p.get("me"), p.get("mvp"), ok and not p.get("afk"), p.get("six"), p.get("ranks"),
                                                     group=t.get("team", ti), place=p.get("place", 0), mine=ti == 0)))
    rows = [r for _k, r in sorted(rows, key=lambda x: x[0])]
    _team_ranks(rows)
    return rows


def _clock(sec: float) -> str:
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def head_from_report(rep, lang: str = "zh") -> dict:
    from . import matchdata, postgame as P
    lang = _lang(lang)
    m = rep.score8 or {}
    src = m.get("src") or {}
    me = next((p for p in rep.players if p.me), None)
    place = int(getattr(me, "place", 0) or 0) if rep.mode == "CHERRY" else 0
    parts = [P.queue_label(rep, lang)]
    if rep.mode == "CHERRY":
        parts.append(TEXT[lang]["teams"].format(n=len({(p.sub or p.team) for p in rep.players})))
    elif rep.avg_rank and int(rep.avg_rank.get("n") or 0) >= 3 and m.get("profile") == "sr":
        parts.append(matchdata.rank_text(rep.avg_rank, lang))
    parts.append(_clock(rep.length))
    if not src.get("match") and not src.get("timeline") and m.get("profile") == "sr":
        parts.append(TEXT[lang]["eog"])
    return {"result": "place" if place else ("win" if rep.win else "lose"), "place": place, "info": " · ".join(x for x in parts if x),
            "profile": m.get("profile") or "sr", "axes": [k for k in (m.get("axes") or P.SIX) if k not in set(m.get("na") or ())]}


def head_from_game(game: dict, lang: str = "zh") -> dict:
    from . import matchdata, postgame as P
    lang = _lang(lang)
    s8 = (game or {}).get("s8") or {}
    mode = (game or {}).get("mode", "")
    place = next((int(p.get("place") or 0) for t in (game or {}).get("teams") or [] for p in t.get("players") or [] if p.get("me")), 0)
    parts = [P.MODE_NAMES[lang].get(mode, mode or "?")]
    rk = s8.get("rank")
    if isinstance(rk, dict) and int(rk.get("n") or 0) >= 3 and not s8.get("profile"):
        parts.append(matchdata.rank_text(rk, lang))
    parts.append(_clock((game or {}).get("len") or 0))
    na = set(s8.get("na") or ())
    return {"result": "place" if place and mode == "CHERRY" else ("win" if (game or {}).get("win") else "lose"), "place": place,
            "info": " · ".join(parts), "profile": s8.get("profile") or "sr",
            "axes": [k for k in ((game or {}).get("axes") or P.SIX) if k not in na]}


def _result_word(head: dict, lang: str) -> str:
    tx = TEXT[lang]
    if head.get("result") == "place":
        return tx["place"].format(n=head.get("place") or "?")
    return tx.get(head.get("result") or "", tx["end"])


def _head(d, ty, k, head: dict | None, lang: str, h: float) -> None:
    head = head or {}
    word = _result_word(head, lang) if head.get("result") else ""
    lose = head.get("result") == "lose"
    if word:
        ty.draw(d, 10, h / 2 - 1, word, S["lg"], _rgb(S["text2"] if lose else S["text"]), bold=True)
    info = head.get("info") or ""
    if info:
        left = 10 + (ty.width(word, S["lg"], True) + 14 if word else 0)
        ty.draw(d, 390, h / 2, ty.fit(info, S["xs"], 390 - left, keep=6), S["xs"], _rgb(S["muted"]), anchor="r")


# ---------------------------------------------------------------- 排名图（峡谷 / 大乱斗 / 其他：一行一人）
def render_rank(rows: list, lang: str = "zh", n_all: int = 10, scope: str = "mine", head: dict | None = None) -> bytes | None:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])
    if not rows:
        return None
    lang = _lang(lang)
    tx = TEXT[lang]
    if (head or {}).get("profile") == "arena" and scope != "mine_only":
        return render_arena(rows, lang, head)
    n = len(rows)
    hh, rh, gap = S["head_h"], S["row_h"], S["row_gap"]
    h = hh + n * rh + (n - 1) * gap + 4
    img, d, ty, k = _canvas(W, h)
    _head(d, ty, k, head, lang, hh)
    text, text2, muted, faint, gold = (_rgb(S[c]) for c in ("text", "text2", "muted", "faint", "gold"))
    x1, x2 = S["row_x"]
    for i, r in enumerate(rows):
        y = hh + i * (rh + gap)
        _bg, face = _cloth(d, k, x1, y, x2, y + rh)
        first = r["scored"] and r["rank"] == 1
        if r["me"]:
            d.rectangle([x1 * k, y * k, (x1 + 3) * k, (y + rh) * k], fill=_rgb(S["lavender"]))
        rk = str(r["rank"]) if r["scored"] else "–"
        ty.draw(d, S["rank_cx"], y + 24, rk, S["md"] if len(rk) < 2 else S["sm"],
                gold if first else (text2 if r["scored"] else faint), bold=True, anchor="m")
        foe = scope == "all" and not r["mine"]                 # 全场榜：敌方的名字降一档亮度，英雄行注明"敌方"
        # 名字（+"我"布标先留位）/ 英雄 · 分路
        nx, nw = S["name_x"], S["name_w"]
        name, alt = ty.name(r["name"], r["champion"], lang)
        tag_w = ty.width(tx["me"], S["xs"]) + 8 if r["me"] else 0
        name = ty.fit(name, S["sm"], nw - (tag_w + 6 if r["me"] else 0), bold=True, mono=False)
        w = ty.draw(d, nx, y + 14, name, S["sm"], muted if alt else (_rgb(S["gwen_hi"]) if r["me"] else (text2 if foe else text)),
                    bold=not foe, mono=False)
        if r["me"]:
            bx = nx + w + 6
            d.rectangle([bx * k, (y + 3.5) * k, (bx + tag_w) * k, (y + 24.5) * k], fill=_mix(_rgb(S["surface2"]), S["surface2_a"], face))
            ty.draw(d, bx + tag_w / 2, y + 14, tx["me"], S["xs"], _rgb(S["gwen_hi"]), anchor="m")
        role = ROLE_SHORT[lang].get(r["role"], "")
        champ = r["champion"] or ""
        tail = [x for x in (role, tx["them"] if foe else "") if x]
        if tail:
            champ = ty.fit(champ, S["xs"], nw - ty.width(" · " + " · ".join(tail), S["xs"], mono=False), keep=2, mono=False)
        ty.draw(d, nx, y + 36, " · ".join(x for x in (champ, *tail) if x), S["xs"], muted, mono=False)
        # 称号（中列）：一行放得下居中，否则折两行
        tx1, tx2 = S["title_x"]
        title = r["title"] if r["scored"] else tx["unscored"]
        if title:
            col = text2 if r["scored"] else muted
            tw = tx2 - tx1
            if ty.width(title, S["xs"], mono=False) <= tw:
                ty.draw(d, tx1, y + 25, title, S["xs"], col, mono=False)
            else:
                a = title
                while len(a) > 1 and ty.width(a, S["xs"], mono=False) > tw:
                    a = a[:-1]
                if " " in a.strip() and lang != "zh":                     # 英文：在空格处折行
                    a = a[: a.rstrip().rfind(" ") + 1] or a
                ty.draw(d, tx1, y + 14, a.rstrip(), S["xs"], col, mono=False)
                ty.draw(d, tx1, y + 36, ty.fit(title[len(a):].lstrip(), S["xs"], tw, keep=2, mono=False), S["xs"], col, mono=False)
        # 总分 / 全场名次
        sx = S["score_x"]
        ty.draw(d, sx, y + 14, f"{round(r['total'])}" if r["scored"] else "–", S["md"], gold if first else (text if r["scored"] else faint),
                bold=True, anchor="r")
        if r["scored"] and r["trank"]:
            ty.draw(d, sx, y + 36, f"#{r['trank']}/{r.get('n_all') or n_all}", S["xs"], muted, anchor="r")
        # 底边缝线：轨道 + 分数线 + 50 分刻度
        a, b = S["seam_x"]
        sy = y + S["seam_y"]
        d.line([(a * k, sy * k), (b * k, sy * k)], fill=_mix((255, 255, 255), S["line_strong_a"], face), width=max(1, round(k)))
        if r["scored"]:
            xe = a + (b - a) * max(0.0, min(100.0, r["total"])) / 100
            if r["me"]:
                _dash(d, k, a, xe, sy, _rgb(S["gwen"]), 2)
            else:
                d.line([(a * k, sy * k), (xe * k, sy * k)], fill=_rgb(S["silver"]), width=round(2 * k))
            mx = a + (b - a) * 0.5
            d.line([(mx * k, (y + 44.5) * k), (mx * k, (y + 50) * k)], fill=muted, width=max(1, round(k)))
        else:
            _dash(d, k, a, b, sy, _rgb(S["chalk"]), 1, 1.2, 3)
    return _png(img, W, h)


def render_arena(rows: list, lang: str = "zh", head: dict | None = None) -> bytes | None:
    """斗魂：一行一队（按队伍名次），格内是队员（队内按总分）；我的队行高 50u，其余 28u。"""
    lang = _lang(lang)
    tx = TEXT[lang]
    teams: dict = {}
    for r in rows:
        teams.setdefault(r["group"], []).append(r)
    order = sorted(teams.values(), key=lambda rs: (min((r["place"] or 99) for r in rs), -max(r["total"] for r in rs)))
    hh, rh, mh, gap = S["arena_head_h"], S["arena_row_h"], S["arena_my_h"], S["arena_gap"]
    hs = [8 + S["arena_sub_h"] * len(rs) if any(r["mine"] for r in rs) else rh for rs in order]
    h = hh + sum(hs) + gap * (len(order) - 1) + 4
    img, d, ty, k = _canvas(W, h)
    _head(d, ty, k, head, lang, hh)
    text, text2, muted, gold = (_rgb(S[c]) for c in ("text", "text2", "muted", "gold"))
    y = hh
    half = max(1, len(order) // 2)
    for ti, (rs, th) in enumerate(zip(order, hs)):
        mine = any(r["mine"] for r in rs)
        _bg, face = _cloth(d, k, 6, y, 394, y + th, 5 if mine else 4)
        place = min((r["place"] or 0) for r in rs) or ti + 1
        if mine:
            d.rectangle([6 * k, y * k, 9 * k, (y + th) * k], fill=_rgb(S["lavender"]))
        ty.draw(d, 23, y + th / 2, str(place), S["md"] if mine else S["sm"], gold if place == 1 else (text if mine else text2),
                bold=True, anchor="m")
        rs = sorted(rs, key=lambda r: -r["total"])
        n = len(rs)
        x0, x3 = S["arena_cells"][0][0], S["arena_cells"][-1][1]
        cw = (x3 - x0 - 12 * (n - 1)) / max(n, 1) if n != 2 else None
        for ci, r in enumerate(rs):
            cx1, cx2 = S["arena_cells"][ci] if n <= 2 else (x0 + ci * (cw + 12), x0 + ci * (cw + 12) + cw)
            score = f"{round(r['total'])}" if r["scored"] else "–"
            name, alt = ty.name(r["name"], r["champion"], lang)
            if mine:                                # 我的队：一人一行（名字 [我] · 称号 · #全场名次 · 总分）
                ry = y + 4 + S["arena_sub_h"] * (ci + 0.5)
                tag_w = ty.width(tx["me"], S["xs"]) + 8 if r["me"] else 0
                nm = ty.fit(name, S["sm"], 132 - (tag_w + 6 if r["me"] else 0), bold=True, mono=False, keep=3)
                w = ty.draw(d, x0, ry, nm, S["sm"], _rgb(S["gwen_hi"]) if r["me"] else text, bold=True, mono=False)
                if r["me"]:
                    bx = x0 + w + 6
                    d.rectangle([bx * k, (ry - 10.5) * k, (bx + tag_w) * k, (ry + 10.5) * k],
                                fill=_mix(_rgb(S["surface2"]), S["surface2_a"], face))
                    ty.draw(d, bx + tag_w / 2, ry, tx["me"], S["xs"], _rgb(S["gwen_hi"]), anchor="m")
                ty.draw(d, x0 + 140, ry, ty.fit(r["title"] or r["champion"], S["xs"], 92, keep=2, mono=False), S["xs"], text2, mono=False)
                if r["trank"]:
                    ty.draw(d, x3 - 44, ry, f"#{r['trank']}/{r['n_all']}", S["xs"], muted, anchor="r")
                ty.draw(d, x3, ry, score, S["md"], gold if r["trank"] == 1 else text, bold=True, anchor="r")
            else:
                sw = ty.width(score, S["sm"], True)
                ty.draw(d, cx1, y + th / 2, ty.fit(name, S["xs"], cx2 - cx1 - sw - 10, mono=False, keep=3), S["xs"], text2, mono=False)
                ty.draw(d, cx2, y + th / 2, score, S["sm"], text2, bold=True, anchor="r")
        y += th + gap
        if ti + 1 == half and ti + 1 < len(order):                     # 前一半算胜：中间一条线
            d.line([(6 * k, (y - gap / 2) * k), (394 * k, (y - gap / 2) * k)], fill=muted, width=max(1, round(k)))
    return _png(img, W, h)


# ---------------------------------------------------------------- 领先曲线
def lead_half(lead: list) -> int:
    """纵轴半幅：max(|领先|) × 1.15 向上取到 12 / 16 / 20 / 24 / 32 / 40 / 60（最小 ±12，0 线居中）。"""
    m = max((abs(float(v)) for v in lead or [0]), default=0.0) * 1.15
    return next((h for h in S["halves"] if h >= m), S["halves"][-1])


def _signed(v: float) -> str:
    v = round(v)
    return "0" if v == 0 else (f"+{v}" if v > 0 else f"−{abs(v)}")


def _lane_labels(ty, evs: list, X, lang: str) -> list:
    """同一条事件道：[(刻度 x 列表, 标签, 标签中心 x)]。刻度挨得近 / 文字会相撞的合并成"龙 · 大龙"，仍放不下整体右移。"""
    names = TEXT[lang]["ev"]
    groups: list = []
    for e in sorted(evs, key=lambda e: e["t"]):
        x = X(e["t"] / 60.0)
        lab = names.get(e["kind"], "")
        if not lab:
            continue
        if groups and (x - groups[-1][0][-1] < 6 or (e["kind"] == "grubs" and groups[-1][1][-1] == lab and x - groups[-1][0][-1] < 30)):
            groups[-1][0].append(x)
            if groups[-1][1][-1] != lab:
                groups[-1][1].append(lab)
        else:
            groups.append([[x], [lab]])
    out = []
    for xs, labs in groups:
        out.append([xs, " · ".join(labs), (xs[0] + xs[-1]) / 2])
    changed = True
    while changed and len(out) > 1:                                    # 文字相撞 → 合并相邻两组
        changed = False
        for i in range(len(out) - 1):
            a, b = out[i], out[i + 1]
            wa, wb = ty.width(a[1], S["xs"], mono=False), ty.width(b[1], S["xs"], mono=False)
            if a[2] + wa / 2 + 5 > b[2] - wb / 2:
                labs = a[1].split(" · ") + [x for x in b[1].split(" · ") if x != a[1].split(" · ")[-1]]
                out[i:i + 2] = [[a[0] + b[0], " · ".join(labs), (a[0][0] + b[0][-1]) / 2]]
                changed = True
                break
    left = 50.0
    for g in out:                                                      # 夹在画布内，不与前一个重叠
        labs = g[1].split(" · ")
        uniq = list(dict.fromkeys(labs))                               # 合并后同一种只写一次："大龙 · 龙 · 大龙" → "大龙 ×2 · 龙"
        g[1] = " · ".join(f"{x} ×{labs.count(x)}" if labs.count(x) > 1 else x for x in uniq)
        w = ty.width(g[1], S["xs"], mono=False)
        if w > 230:
            g[1] = ty.fit(g[1], S["xs"], 230, mono=False)
            w = ty.width(g[1], S["xs"], mono=False)
        g[2] = min(392 - w / 2, max(left + w / 2, g[2]))
        left = g[2] + w / 2 + 5
    return out


def render_curve(curve: dict | None, lang: str = "zh", lane_end: float | None = None) -> bytes | None:
    """领先曲线：curve = postgame.curve_of（{"t", "lead", "events", "range"}）。旧记录只有 mine / enemy → 现算差值。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    if not curve or len(curve.get("t") or []) < 2:
        return None
    lead = curve.get("lead")
    if not lead and curve.get("mine") and curve.get("enemy"):
        lead = [a - b for a, b in zip(curve["mine"], curve["enemy"])]
    if not lead or len(lead) != len(curve["t"]):
        return None
    lang = _lang(lang)
    tx = TEXT[lang]
    h = S["curve_h"]
    img, d, ty, k = _canvas(W, h)
    bg = _rgb(S["bg"])
    text, text2, muted, faint = (_rgb(S[c]) for c in ("text", "text2", "muted", "faint"))
    us, them = _rgb(S["team_us"]), _rgb(S["silver_lo"])
    w0 = ty.draw(d, 10, 15, tx["curve"], S["sm"], text, bold=True)
    ty.draw(d, 10 + w0 + 10, 16, tx["curve_note"], S["xs"], muted)
    x0, x1 = S["plot_x"]
    y0, y1 = S["plot_y"]
    ts = [float(t) for t in curve["t"]]
    tmin, tmax = ts[0], ts[-1]
    half = int((curve.get("range") or [0])[0] or 0) or lead_half(lead)
    half = max(half, lead_half(lead))
    X = lambda t: x0 + (x1 - x0) * (min(max(t, tmin), tmax) - tmin) / max(1e-6, tmax - tmin)      # noqa: E731
    Y = lambda v: (y0 + y1) / 2 - (y1 - y0) / 2 * max(-half, min(half, v)) / half               # noqa: E731
    ty.draw(d, 44, S["lane_us_y"], tx["us"], S["xs"], text2, anchor="r", mono=False)
    ty.draw(d, 44, S["lane_them_y"], tx["them"], S["xs"], muted, anchor="r", mono=False)
    for v in (half, half / 2, 0, -half / 2, -half):
        d.line([(x0 * k, Y(v) * k), (x1 * k, Y(v) * k)], fill=muted if v == 0 else faint, width=max(1, round((1 if v == 0 else 0.6) * k)))
        ty.draw(d, 44, Y(v), _signed(v), S["xs"], muted, anchor="r")
    step = 10 if tmax - tmin > 40 else 5
    t = math.ceil(tmin / step) * step
    ticks = sorted({int(tmin)} | set(range(int(t), int(tmax) + 1, step)))
    for t in ticks:
        if t != int(tmin) and t - tmin < step * 0.6:
            continue
        ty.draw(d, X(t), S["axis_y"], str(t), S["xs"], muted, anchor="m")
    ty.draw(d, 348, S["axis_y"], tx["min"], S["xs"], muted, mono=False)
    # 事件：我方在上、敌方在下；一塔 / 大龙画全高竖线
    evs = [e for e in curve.get("events") or [] if isinstance(e, dict) and tmin * 60 <= (e.get("t") or 0) <= tmax * 60 + 30]
    for e in evs:
        if e.get("kind") in ("first_tower", "baron"):
            d.line([(X(e["t"] / 60) * k, y0 * k), (X(e["t"] / 60) * k, y1 * k)], fill=faint, width=max(1, round(k)))
    for mine, ly, col, ya, yb in ((True, S["lane_us_y"], text2, y0 - 7, y0), (False, S["lane_them_y"], muted, y1, y1 + 7)):
        for xs, lab, cx in _lane_labels(ty, [e for e in evs if bool(e.get("mine")) == mine], X, lang):
            for x in xs:
                d.line([(x * k, ya * k), (x * k, yb * k)], fill=col, width=max(1, round(1.5 * k)))
            ty.draw(d, cx, ly, lab, S["xs"], col, anchor="m", mono=False)
    # 面 + 线（过零点切开）
    pts = [(X(t), Y(v), v) for t, v in zip(ts, lead)]
    zy = Y(0)
    segs = []
    for (xa, ya, va), (xb, yb, vb) in zip(pts, pts[1:]):
        if (va > 0 > vb) or (va < 0 < vb):
            xc = xa + (xb - xa) * abs(va) / (abs(va) + abs(vb))
            segs += [((xa, ya), (xc, zy), va > 0), ((xc, zy), (xb, yb), vb > 0)]
        else:
            segs.append(((xa, ya), (xb, yb), (va + vb) > 0 or (va + vb == 0 and va >= 0)))
    for a, b, up in segs:
        d.polygon([(a[0] * k, a[1] * k), (b[0] * k, b[1] * k), (b[0] * k, zy * k), (a[0] * k, zy * k)],
                  fill=_mix(us, 0.26, bg) if up else _mix(them, 0.22, bg))
    for v in (half / 2, -half / 2):                                    # 网格压在面上面（面不透明）
        d.line([(x0 * k, Y(v) * k), (x1 * k, Y(v) * k)], fill=faint, width=max(1, round(0.6 * k)))
    d.line([(x0 * k, zy * k), (x1 * k, zy * k)], fill=muted, width=max(1, round(k)))
    for a, b, up in segs:
        wd = round((3 if up else 2.4) * k)
        d.line([(a[0] * k, a[1] * k), (b[0] * k, b[1] * k)], fill=us if up else them, width=wd)
        r = wd / 2
        for px, py in (a, b):
            d.ellipse([px * k - r, py * k - r, px * k + r, py * k + r], fill=us if up else them)
    # 终点：针头 + 数值
    ex, ey, ev = pts[-1]
    final = curve.get("final")
    ev = float(final) if isinstance(final, (int, float)) else ev
    d.line([((ex - 10) * k, ey * k), (ex * k, ey * k)], fill=_rgb(S["silver"]), width=max(1, round(1.5 * k)))
    d.ellipse([(ex - 2) * k, (ey - 2) * k, (ex + 2) * k, (ey + 2) * k], fill=_rgb(S["mist"]))
    ty.draw(d, 348, min(y1 - 9, max(y0 + 9, ey)), _signed(ev), S["sm"], text, bold=True)
    return _png(img, W, h)


# ---------------------------------------------------------------- 维度对比表
def render_matrix(rows: list, axes: list, lang: str = "zh", note: str = "") -> bytes | None:
    """列 = 我们这一队按队内名次，行 = 本局适用的维度；队内该维最高加银色下划线，全场该维第 1 用金色。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    rows = list(rows or [])[:5]
    axes = [a for a in axes or [] if a]
    if not rows or not axes:
        return None
    lang = _lang(lang)
    tx = TEXT[lang]
    hh, rh, cx0, cw = S["mx_head_h"], S["mx_row_h"], S["mx_col_x"], S["mx_col_w"]
    h = hh + len(axes) * rh + 26
    img, d, ty, k = _canvas(W, h)
    bg = _rgb(S["bg"])
    text, text2, muted, faint, gold = (_rgb(S[c]) for c in ("text", "text2", "muted", "faint", "gold"))
    line = _mix((255, 255, 255), S["line_a"], bg)
    for j, r in enumerate(rows):
        xr = cx0 + (j + 1) * cw - 6
        ty.draw(d, xr, 14, str(r["rank"]) if r["scored"] else "–", S["sm"], gold if r["scored"] and r["rank"] == 1 else text2,
                bold=True, anchor="r")
        name, _alt = ty.name(r["name"], r["champion"], lang)
        ty.draw(d, xr, 36, ty.fit(name, S["xs"], cw - 8, keep=2, mono=False), S["xs"], _rgb(S["gwen_hi"]) if r["me"] else muted,
                anchor="r", mono=False)
        if r["me"]:
            d.rectangle([(xr - cw + 8) * k, 47 * k, xr * k, 50 * k], fill=_rgb(S["lavender"]))
    for i, ax in enumerate(axes):
        y = hh + i * rh
        d.line([(10 * k, y * k), (390 * k, y * k)], fill=line, width=max(1, round(k)))
        ty.draw(d, 14, y + rh / 2, AXIS_SHORT[lang].get(ax, ax), S["xs"], muted, mono=False)
        vals = [r["six"].get(ax) for r in rows if r["scored"] and r["ranks"].get(ax, 1)]
        best = max((v for v in vals if v is not None), default=None)
        for j, r in enumerate(rows):
            xr = cx0 + (j + 1) * cw - 6
            v = r["six"].get(ax)
            if not r["scored"] or v is None or (r["ranks"] and not r["ranks"].get(ax, 1)):
                ty.draw(d, xr, y + rh / 2, "–", S["sm"], faint, anchor="r")
                continue
            top = best is not None and v == best
            first = (r["ranks"] or {}).get(ax) == 1
            w = ty.draw(d, xr, y + rh / 2, str(int(v)), S["sm"], gold if first else (text if top else text2), bold=top, anchor="r")
            if top:
                d.line([((xr - w) * k, (y + rh - 4) * k), (xr * k, (y + rh - 4) * k)], fill=_rgb(S["silver"]), width=round(2 * k))
    y = hh + len(axes) * rh
    d.line([(10 * k, y * k), (390 * k, y * k)], fill=line, width=max(1, round(k)))
    ty.draw(d, 14, y + 14, note or tx["mx_team"], S["xs"], muted, mono=False)
    ty.draw(d, 390, y + 14, tx["mx_gold"], S["xs"], _rgb(S["gold"]), anchor="r", mono=False)
    return _png(img, W, h)
