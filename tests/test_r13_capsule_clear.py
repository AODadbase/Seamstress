"""r13 负局：全队一句话让开名人堂胶囊（织唛），离「全队」那一行够远，字号有下限。只用 PIL（Windows / macOS CI 没装 numpy）。

铂金及以上的负局卡，织唛缝在信息条那条中线上（字标基线那一档、右对齐到卡右边距），正好落在一句话那一块的右下。
PR 183 上线的排法按整条宽排一句话，长句的行尾压在胶囊下面（UI 评审 report-gif-impl-fidelity）。PR 193：一句话的墨迹离胶囊（含下沿 1u 的影）≥ 8 导出 px。
跟进（UI 评审 report-capsule-fix-blind）：顶齐的一句话离「全队」只有 16 px（5/5「贴着」），最宽的英文句缩到七成（5/5「明显变弱」）。现在：

- 一句话第一行墨迹顶离「全队」那一行墨迹底 ≥ 32 导出 px（有没有胶囊都算；r13 原排法两行大字居中时也只有 16 px）。量法同评审：导出图上墨迹边缘
  （覆盖 ≥ 50%）那一行。
- 字号 ≥ 这张卡原排法字号的 85%；每一档字号先多折行再降一档。到了下限还让不开胶囊 → 胶囊挪到「全队」那一行的右端（同高、同中线），
  一句话按原字号排满整块。
- 量像素：句子池每一句（中 / 英）× 最宽的胶囊（所有铂金及以上称号里按卡上真实字体量出来最宽的三个）+ 线上样张的「誓约 / Sworn Bond」，
  一句话单独画一层、按出图同样的 LANCZOS 缩到导出尺寸，胶囊框（挪了就按挪过去的框）外扩 8 px 里一个有墨的像素都没有。
- 整卡实测：出图三遍（照常 / 不画一句话 / 不画「全队」那一行），差出来的像素 = 一句话 / 那一行的墨迹：不进胶囊框外扩 8 px，离那一行 ≥ 32 px。
- 不截断：拼回去和原句一样、没有 …；每一行在可用宽度里、上下在横幅里；至多 3 行；字号在阶梯里。
- 横幅高、卡高不变；原排法本来就够远的卡逐位照原排法。
- 胜局：胶囊在局面信息那一行（小字给它让了宽），不受影响，也量一遍。"""
from __future__ import annotations

import io
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
pytest.importorskip("PIL")

from PIL import Image, ImageChops, ImageDraw  # noqa: E402

import hof_identity as H  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts as C, fame_catalog as FC, report_flag as RF, report_skin as RS, roast, title_visual as V  # noqa: E402

CLEAR_PX = 8                                      # 规格：离胶囊 ≥ 8 导出 px（测试自己的常量，不读 RF.CAP_CLEAR_PX）
TEAM_GAP = 32                                     # 规格：一句话离「全队」那一行 ≥ 32 导出 px（墨迹边缘量）
FLOOR = .85                                       # 规格：字号 ≥ 原排法字号 × 85%
FOOT_PX = 26                                      # 换了排法的一句话：最后一行墨迹底离横幅下沿 ≥ 26 px（动效 PR 189 的块印要往下挤出 12 px）
NAMES = ["Gjqpy Wyyypgjq#EUW", "ＳｅａｍｓｔｒｅｓｓＱｕｅｅｎ", "Pygmy Jiggly Qq Long", "Pygmy Jiggly Qq", "Luxanna Crownguard"]
ROAST = {"zh": "这把不是对面赢的，是你们送的。", "en": "They didn't win it. You gave it away, all five of you."}
YM = 14.0                                         # 「全队」那一行的中线（_slot 的 ym）


def _pool() -> list:
    import json
    with open(os.path.join(os.path.dirname(RF.__file__), "team_roast.json"), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    monkeypatch.delenv("SEAMSTRESS_REPORT_FLAG", raising=False)
    monkeypatch.delenv(C.RADAR_SPIN_ENV, raising=False)


def _skin_tids() -> list:
    """会挂织唛的称号：铂金及以上（FlagSkin.fam）。"""
    return [t for t in FC.IDS if t in V.TITLES and V.TITLES[t].tier in ("T2", "T1", "T0")]


def widest(lang: str, n: int = 3) -> list:
    cv = C._Cv(C.WIDE_W, 100, "surface3")
    cv.lang = lang
    return [t for _w, t in sorted(((RS._tag_size(cv, t, None)[0], t) for t in _skin_tids()), reverse=True)[:n]]


def card(lang: str, roast_s: str, tid, names=None, fames=None):
    """真实线上入口（report_skin.card_skin → r13 拼旗）出一张负局卡 → (cv, png)。tid = None 且 fames = None → 没有胶囊。"""
    rp = TD.rep_of("lose")
    rows = H.rows_of(rp, list(fames or (tid, None, None, None, None)), lang, names)
    head = dict(C.head_from_report(rp, lang), roast=roast_s)
    got = {}
    framed = C._framed

    def keep(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    C._framed = keep
    try:
        png = C.render_card(rows, head, lang, H.P.curve_of(rp), "wide", {}, comments=True,
                            skin=RS.card_skin(rows) or False, **H.DIMS)
    finally:
        C._framed = framed
    return got["cv"], png


_GEO: dict = {}


def geo(lang: str, tid: str) -> dict:
    """一句话那一块的几何（从真卡上读：字标宽、信息条中线、织唛框都是卡上的真值）。move = 胶囊挪到「全队」那一行时的 (keep, 下沿)。"""
    if (lang, tid) not in _GEO:
        cv, _png = card(lang, ROAST[lang], tid)
        F = cv.flag
        assert F["fam"] == tid and cv.skin_tag
        top = YM + 10.0
        keep = F["cap_keep"]
        _GEO[(lang, tid)] = {"ty": cv.ty, "k": cv.k, "size": cv.img.size, "x0": F["slot"]["x0"], "x1": C.S["wide"]["margin"][1],
                             "top": top, "bottom": F["H"] - 9.0, "keep": keep, "H": F["H"], "by": F["by"],
                             "tag": cv.skin_tag["box"] if not F.get("cap_moved") else _unmove(cv.skin_tag["box"], F),
                             "move": RF.team_move(keep, YM - F["by"], top)}
    return _GEO[(lang, tid)]


def _unmove(box, F):
    dy = F["by"] - YM
    return (box[0], box[1] + dy, box[2], box[3] + dy)


def tag_at(g, fit):
    """这一句排完以后胶囊画在哪（挪了 → 「全队」那一行右端，同宽同高、中线 YM）。"""
    if not fit.get("moved"):
        return g["tag"]
    dy = YM - g["by"]
    return (g["tag"][0], g["tag"][1] + dy, g["tag"][2], g["tag"][3] + dy)


def layout(g, s, lang, keep="cap"):
    """和 _slot 一样调 roast_layout（keep="cap" = 这张卡的胶囊；None = 没有胶囊）。"""
    if keep == "cap":
        return RF.roast_layout(g["ty"], s, lang, g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], g["keep"], g["move"])
    return RF.roast_layout(g["ty"], s, lang, g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], None)


def r13_fit(g, s, lang) -> tuple:
    """r13 原排法（不管胶囊、不管离「全队」多远）的 (字号, 行, 每行中线)：字号下限就按它算。测试自己照 r13 的规矩算一遍。"""
    sizes = RF.R8["roast_u"]
    for cut in range(len(sizes)):
        fit = RF.text_fit_lines(g["ty"], s, g["x1"] - g["x0"], lang, sizes[cut:])
        u, n = fit["u"], len(fit["lines"])
        lh = round(u * 1.14, 1)
        cys = [(g["top"] + g["bottom"]) / 2 + (i - (n - 1) / 2) * lh for i in range(n)]
        if cys[0] - u * .55 >= g["top"] and cys[-1] + u * .55 <= g["bottom"]:
            break
    return u, fit["lines"], cys


def _grown(tag, px=CLEAR_PX):
    """胶囊框（含下沿 1u 的影）外扩 px 导出 px → 导出 px 坐标 (x0, y0, x1, y1)。"""
    s = C.SCALE
    x0, y0, x1, y1 = tag
    return (x0 * s - px, y0 * s - px, x1 * s + px, (y1 + RS.TAG["shadow"][0]) * s + px)


def roast_export_mask(g, fit) -> Image.Image:
    """一句话单独一层（画布 px，画法同 cv.text）→ LANCZOS 缩到导出尺寸（同出图），L 图。只画横幅那一截（下面多留 20u，
    缩放的支撑碰不到边，和整张画布缩出来逐位相同）。"""
    rows = C.SS * math.ceil((RF.R8["H"] + 20) * C.SCALE)
    m = Image.new("L", (g["size"][0], min(g["size"][1], rows)), 0)
    d = ImageDraw.Draw(m)
    for ln, cy in zip(fit["lines"], fit["cys"]):
        g["ty"].draw(d, g["x0"], cy, ln, fit["u"], 255, weight=500)
    return m.resize((m.width // C.SS, m.height // C.SS), Image.LANCZOS)


def _on(a: Image.Image, lo: int = 1) -> Image.Image:
    """≥ lo 的像素 → 255，其余 0。"""
    return a.point(lambda v: 255 if v >= lo else 0)


def count(a: Image.Image) -> int:
    """有墨（> 0）的像素数。"""
    return sum(_on(a).histogram()[255:])


def ink_in(a: Image.Image, box) -> int:
    x0, y0 = max(0, math.floor(box[0])), max(0, math.floor(box[1]))
    x1, y1 = min(a.width, math.ceil(box[2])), min(a.height, math.ceil(box[3]))
    if x1 <= x0 or y1 <= y0:
        return 0
    return count(a.crop((x0, y0, x1, y1)))


def clearance_px(a: Image.Image, tag, cap: int = 80) -> int:
    """有墨像素到胶囊框（含影）的最近距离（导出 px，矩形外扩意义下：max(dx, dy)，像素 (x, y) 占 [x, x+1) × [y, y+1)），取整数下界：
    最大的 d，使得没有一个有墨像素 dx < d 且 dy < d。d 从 0 往上试，每一试 = 裁一块看 getbbox。"""
    s = C.SCALE
    x0, y0, x1, y1 = tag[0] * s, tag[1] * s, tag[2] * s, (tag[3] + RS.TAG["shadow"][0]) * s
    on = _on(a)
    for d in range(1, cap + 1):
        bx = (max(0, math.floor(x0 - d - 1) + 1), max(0, math.floor(y0 - d - 1) + 1),
              min(a.width, math.ceil(x1 + d)), min(a.height, math.ceil(y1 + d)))
        if bx[2] > bx[0] and bx[3] > bx[1] and on.crop(bx).getbbox():
            return d - 1
    return cap


def top_edge(a: Image.Image) -> int:
    """墨迹边缘（覆盖 ≥ 50%）最上面那一行（导出 px）。"""
    lo = (a.getextrema()[1] + 1) // 2
    return _on(a, lo).getbbox()[1]


def bottom_edge(a: Image.Image) -> int:
    """墨迹边缘（覆盖 ≥ 50%）最下面那一行。"""
    lo = (a.getextrema()[1] + 1) // 2
    return _on(a, lo).getbbox()[3] - 1


def _norm(s: str) -> str:
    return " ".join(s.split())


def check_fit(g, s: str, fit, lang: str):
    """不截断、在框里：拼回去和原句一样，每一行在可用宽度里，上下在横幅里，至多 3 行，字号在阶梯里。"""
    lines, u = fit["lines"], fit["u"]
    assert 1 <= len(lines) <= RF.ROAST_LINES_MAX, (s, lines)
    assert u in RF.R8["roast_u"], (s, u)
    norm = _norm(s)
    joined = " ".join(lines) if not RF._cjk(norm) else "".join(lines)
    assert joined == norm, (s, lines)
    assert "…" not in joined
    for ln, cy in zip(lines, fit["cys"]):
        assert g["ty"].width(ln, u, weight=500) <= g["x1"] - g["x0"] + 1e-6, (s, ln)
        assert cy - u * .55 >= g["top"] - 1e-6 and cy + u * .55 <= g["bottom"] + 1e-6, (s, ln, cy)


_TEAM: dict = {}


def _diff(cv_a, cv_b) -> Image.Image:
    """两张导出图（cv.out，量化前）逐像素的差（三个通道里最大的那个），L 图。"""
    d = ImageChops.difference(cv_a.out.convert("RGB"), cv_b.out.convert("RGB"))
    r, g_, b = d.split()
    return ImageChops.lighter(ImageChops.lighter(r, g_), b)


def _no_team(monkeypatch):
    """出图不画「全队」那一行：织唛「全队」、信息条（这一行的小字）、挪到这一行的胶囊。别的照画。"""
    text = C._Cv.text

    def spy(self, x, y, s, uu, *a, **k):
        if y == YM and a[1:2] == ("num",):
            return self.ty.width(s, uu, "num")
        return text(self, x, y, s, uu, *a, **k)
    monkeypatch.setattr(C._Cv, "text", spy)

    def chip(cv, x0, cy, c):
        cw = cv.ty.width(c, 13, weight=500) + 14
        return x0, cy - 10, x0 + cw, cy + 10
    monkeypatch.setattr(RF, "_chip", chip)
    tag = RS._tag

    def tag2(cv, tid, tok, x1, slot):
        if not cv.flag.get("cap_moved"):
            return tag(cv, tid, tok, x1, slot)
        cv.skin_tag = {"box": RS.tag_box(cv, tid, x1, slot)}
    monkeypatch.setattr(RS, "_tag", tag2)


CAPS = [(lang, tid) for lang in ("zh", "en") for tid in widest(lang)] + [("zh", "hf_red_thread"), ("en", "hf_red_thread")]
# 胶囊挪到「全队」那一行的样句（量那一行的墨迹底用）：英文最宽胶囊的最坏样张；中文最宽胶囊要一句比池里长的
MOVED = {"en": (ROAST["en"], "hf_thousand_threads"), "zh": ("这把不是对面赢的，是你们送的，五个人一起送的，一个都没落下，", "hf_spindle")}


def outcome(fit, u0, n0) -> str:
    if fit.get("moved"):
        return "moved"
    if fit["u"] < u0:
        return "smaller"
    if len(fit["lines"]) > n0:
        return "lines"
    return "default"


def team_bottom(lang: str, moved: bool) -> int:
    """「全队」那一行（织唛 + 信息条 + 挪过来的胶囊）墨迹边缘最下面那一行：真卡上出两遍（第二遍不画这一行）量出来。
    那一行的几何每张卡都一样（中线 YM、高 20u），按语言 / 挪没挪胶囊各量一次。"""
    if (lang, moved) not in _TEAM:
        s, tid = MOVED[lang] if moved else (ROAST[lang], None)
        cv, _ = card(lang, s, tid)
        assert bool(cv.flag.get("cap_moved")) == moved, (lang, moved)
        with pytest.MonkeyPatch.context() as m:
            _no_team(m)
            cv2, _ = card(lang, s, tid)
        _TEAM[(lang, moved)] = bottom_edge(_diff(cv, cv2).crop((0, 0, cv.out.width, round(cv.flag["H"] * C.SCALE))))
    return _TEAM[(lang, moved)]


def check_pool_fit(g, s, lang, fit, tid=None):
    """一句排完：不截断、在框里；离胶囊（挪了按挪过去的）≥ 8 px；离「全队」那一行 ≥ 32 px；字号 ≥ 原排法 × 85%。返回 outcome。"""
    check_fit(g, s, fit, lang)
    u0, lines0, _cys0 = r13_fit(g, s, lang)
    assert fit["u"] >= FLOOR * u0 - 1e-6, (lang, tid, s, fit["lines"], fit["u"], u0)
    a = roast_export_mask(g, fit)
    if tid:
        tag = tag_at(g, fit)
        assert ink_in(a, _grown(tag)) == 0, (lang, tid, s, fit["lines"], fit["u"], clearance_px(a, tag))
        assert clearance_px(a, tag) >= CLEAR_PX
    gap = top_edge(a) - team_bottom(lang, bool(fit.get("moved")))
    assert gap >= TEAM_GAP, (lang, tid, s, fit["lines"], fit["u"], gap)
    if "u0" in fit:                                             # 换了排法（原排法逐位不变的不管：和 main 一样）
        assert bottom_edge(a) <= round(g["H"] * C.SCALE) - FOOT_PX, (lang, tid, s, fit["lines"], fit["u"], bottom_edge(a))
    if fit.get("moved"):                                        # 挪胶囊是最后一步：胶囊不挪、字号到下限、1–3 行都让不开
        floor = [v for v in RF.R8["roast_u"] if u0 >= v >= FLOOR * u0 - 1e-6]
        foot = g["H"] - FOOT_PX / C.SCALE                       # 同样的规矩（离横幅下沿 ≥ 26 px）下排不出来
        assert RF.roast_fit_clear(g["ty"], s, g["x0"], g["x1"], g["top"], g["bottom"], lang, floor, g["keep"], foot=foot) is None, (s, tid)
    return outcome(fit, u0, len(lines0))


@pytest.mark.parametrize("lang,tid", CAPS)
def test_pool_roast_clear_of_capsule(lang, tid):
    """句子池每一句 × 最宽的胶囊 / 线上样张的胶囊：一句话导出后的墨迹不进胶囊框外扩 8 px，离「全队」那一行 ≥ 32 px，字号 ≥ 85%，不截断。"""
    g = geo(lang, tid)
    for ln in _pool():
        check_pool_fit(g, ln[lang], lang, layout(g, ln[lang], lang), tid)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_pool_no_capsule_team_gap(lang):
    """没有胶囊的负局卡也一样：离「全队」那一行 ≥ 32 px、字号 ≥ 85%、不截断；r13 原排法本来就够远的逐位照原排法，
    只差离「全队」那一条的，同样几行、同样字号整块往下挪。"""
    g = geo(lang, "hf_red_thread")
    kept = shifted = 0
    for ln in _pool():
        s = ln[lang]
        fit = layout(g, s, lang, keep=None)
        check_pool_fit(g, s, lang, fit)
        u0, lines0, cys0 = r13_fit(g, s, lang)
        if top_edge(roast_export_mask(g, dict(lines=lines0, u=u0, cys=cys0))) - team_bottom(lang, False) >= TEAM_GAP + 2:
            assert (fit["lines"], fit["u"], fit["cys"]) == (lines0, u0, cys0), s
            kept += 1
        elif (fit["lines"], fit["u"]) == (lines0, u0):
            assert fit["cys"][0] > cys0[0] and fit["anchor"] == "top", s
            shifted += 1
    assert kept + shifted >= (5 if lang == "en" else 70), (kept, shifted)     # Windows / macOS 上英文 9 句（Linux 11 句）


def test_widest_capsules_are_the_long_titles():
    """最宽的胶囊就是名字最长的称号（防止量宽退化成全 0 时上面那条测试空跑）；英文最宽的比一句话那一块的一半还宽。"""
    for lang in ("zh", "en"):
        ws = widest(lang)
        g = geo(lang, ws[0])
        w = g["tag"][2] - g["tag"][0]
        assert w > 90, (lang, ws, w)
        names = {t: FC.BY_ID[t]["zh" if lang == "zh" else "en"] for t in _skin_tids()}
        longest = max(len(v) for v in names.values())
        assert any(len(names[t]) >= longest - 2 for t in ws), (lang, ws)
    assert geo("en", widest("en")[0])["tag"][2] - geo("en", widest("en")[0])["tag"][0] > (RF.C.S["wide"]["margin"][1] - 248) / 2


def _no_roast(monkeypatch, lines, u):
    """第二遍出图：一句话的几行不画（量它的墨迹用），别的照画。"""
    text = C._Cv.text

    def spy(self, x, y, s, uu, *a, **k):
        if uu == u and s in lines:
            return self.ty.width(s, uu, weight=k.get("weight", 500))
        return text(self, x, y, s, uu, *a, **k)
    monkeypatch.setattr(C._Cv, "text", spy)


REAL = {                                                       # name: (lang, 一句, 胶囊：True = 线上五个称号 / tid / None = 没有)
    "worst-lose-en": ("en", ROAST["en"], True),
    "was-weak-en-objective-worst": ("en", "Not one objective. Not a taste.", True),
    "was-weak-en-everyobjective-worst": ("en", "Every objective. No line, no wait.", True),
    "worst-lose-zh": ("zh", ROAST["zh"], True),
    "widest-en": ("en", ROAST["en"], "widest"),
    "widest-zh": ("zh", "找不出一个背锅的，全是锅。", "widest"),
    "widest-zh-moved": ("zh", MOVED["zh"][0], "widest"),
    "nocapsule-en": ("en", ROAST["en"], None),
    "nocapsule-zh": ("zh", ROAST["zh"], None),
}


def _real(name):
    lang, s, cap = REAL[name]
    if cap is True:
        return card(lang, s, None, names=NAMES, fames=tuple(H.FIVE))
    return card(lang, s, widest(lang)[0] if cap else None)


@pytest.mark.parametrize("name", sorted(REAL))
def test_real_card_pixels(name, monkeypatch):
    """整卡实测：同一张卡出三遍（照常 / 不画一句话 / 不画「全队」那一行），导出图（cv.out，量化前）差出来的像素：
    一句话的墨迹不进胶囊框外扩 8 px；一句话墨迹边缘的顶离那一行墨迹边缘的底 ≥ 32 px；字号 ≥ 原排法 × 85%（也量墨迹高）；
    胶囊挪了：在「全队」那一行右端（中线 YM、右缘 = 卡右边距、宽不变），那一行的小字离它 ≥ 8 px。横幅高不变，通栏以下逐位相同。"""
    lang, s, cap = REAL[name]
    cv, _png = _real(name)
    F = cv.flag
    assert bool(getattr(cv, "skin_tag", None)) == bool(cap) and bool(F["cap_keep"]) == bool(cap)
    assert F["H"] == RF.R8["H"]
    sl = F["slot"]
    g = {"ty": cv.ty, "x0": sl["x0"], "x1": C.S["wide"]["margin"][1], "top": 24.0, "bottom": F["H"] - 9.0, "size": cv.img.size}
    check_fit(g, s, sl, lang)
    u0, lines0, _ = r13_fit(g, s, lang)
    assert sl["u"] >= FLOOR * u0 - 1e-6 and sl["fit"].get("u0", u0) == u0, (name, sl["u"], u0)
    hy = round(F["hero"][1] * C.SCALE)                          # 只看横幅（通栏以下几遍逐位相同）
    with monkeypatch.context() as m:
        _no_roast(m, list(sl["lines"]), sl["u"])
        cv2, _ = _real(name)
    if cap:
        assert cv2.skin_tag["box"] == cv.skin_tag["box"]         # 胶囊位置只看排法的结果，不看画没画
    roast_d = _diff(cv, cv2)
    assert roast_d.crop((0, hy, roast_d.width, roast_d.height)).getbbox() is None
    assert count(roast_d) > 500, "一句话的墨迹没量到"
    with monkeypatch.context() as m:
        _no_team(m)
        cv3, _ = _real(name)
    team_d = _diff(cv, cv3).crop((0, 0, cv.out.width, hy))
    gap = top_edge(roast_d) - bottom_edge(team_d)
    assert gap >= TEAM_GAP, (name, sl["lines"], sl["u"], gap)
    # 字号下限按墨迹量：第一行在 sl["u"] 和原排法字号下的墨迹高
    def ink_h(u):
        m_ = Image.new("L", cv.img.size, 0)
        cv.ty.draw(ImageDraw.Draw(m_), sl["x0"], 60, sl["lines"][0], u, 255, weight=500)
        bb = m_.getbbox()
        return bb[3] - bb[1]
    assert ink_h(sl["u"]) >= FLOOR * ink_h(u0) - 2, (name, sl["u"], u0)
    if not cap:
        assert not F.get("cap_moved")
        return
    tag = cv.skin_tag["box"]
    assert ink_in(roast_d, _grown(tag)) == 0, (name, sl["lines"], clearance_px(roast_d, tag))
    assert clearance_px(roast_d, tag) >= CLEAR_PX
    w = RS._tag_size(cv, F["fam"], None)[0]
    if F.get("cap_moved"):
        assert (tag[1] + tag[3]) / 2 == pytest.approx(YM) and tag[2] == C.S["wide"]["margin"][1]
        assert tag[2] - tag[0] == pytest.approx(w)
        rest = team_d.copy()                                    # 那一行除了胶囊本身（含影、缩图墨边 3 px）以外的墨迹：离胶囊 ≥ 8 px
        g3 = _grown(tag, 3)
        rest.paste(0, (math.floor(g3[0]), math.floor(g3[1]), math.ceil(g3[2]), math.ceil(g3[3])))
        assert clearance_px(rest, tag) >= CLEAR_PX, name
        free = RF.roast_layout(cv.ty, s, lang, sl["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], None)
        assert sl["u"] == free["u"]                             # 挪开胶囊：字号和同一句没有胶囊时一样
    else:
        assert (tag[1] + tag[3]) / 2 == pytest.approx(F["by"])


def test_header_and_card_height_unchanged():
    """横幅高 = R8["H"]，卡高和没有胶囊的同一张卡一样（一句话的排法、胶囊挪不挪都不动卡高）。"""
    for lang in ("zh", "en"):
        for s in (ROAST[lang], MOVED[lang][0]):
            cv_a, png_a = card(lang, s, widest(lang)[0])
            cv_b, png_b = card(lang, s, None)
            assert cv_a.flag["H"] == cv_b.flag["H"] == RF.R8["H"]
            assert Image.open(io.BytesIO(png_a)).size == Image.open(io.BytesIO(png_b)).size
    assert card("en", ROAST["en"], widest("en")[0])[0].flag.get("cap_moved")


def test_clear_cards_keep_original_layout():
    """原排法本来就离胶囊够远 → 逐位照没有胶囊时的排法（keep=None 的结果）；没有胶囊 → cap_keep 是 None。"""
    g = geo("zh", "hf_red_thread")
    same = 0
    for ln in _pool():
        s = ln["zh"]
        a = layout(g, s, "zh")
        b = layout(g, s, "zh", keep=None)
        if not any(RF._ink_hits(g["ty"], g["x0"], cy, t, b["u"], g["keep"]) for t, cy in zip(b["lines"], b["cys"])):
            assert (a["lines"], a["u"], a["cys"]) == (b["lines"], b["u"], b["cys"]), s
            same += 1
    assert same >= 60                                            # 中文「誓约」胶囊窄：池里绝大多数句子本来就够远
    cv, _png = card("en", ROAST["en"], None)
    assert cv.flag.get("cap_keep") is None and not getattr(cv, "skin_tag", None)


def test_wrap_before_shrink():
    """同一档字号先多折一行，再降一档：池里「大一档两行」和「小一档一行」都放得下的句子，一定是大一档两行（量墨迹高）。"""
    g = geo("en", widest("en")[0])
    full = g["x1"] - g["x0"]
    seen = 0
    for ln in _pool():
        s = ln["en"]
        if not (g["ty"].width(s, 26, weight=500) > full >= g["ty"].width(s, 23, weight=500)):
            continue
        fit = RF.roast_fit_clear(g["ty"], s, g["x0"], g["x1"], g["top"], g["bottom"], "en", (26, 23), None)
        assert fit and fit["u"] == 26 and len(fit["lines"]) == 2, (s, fit)
        one = dict(lines=fit["lines"][:1], u=23, cys=fit["cys"][:1])               # 同一行字按小一档画：墨迹矮一截
        top = dict(fit, lines=fit["lines"][:1], cys=fit["cys"][:1])
        h = lambda f: bottom_edge(roast_export_mask(g, f)) - top_edge(roast_export_mask(g, f))   # noqa: E731
        assert h(top) > h(one), s
        seen += 1
    assert seen >= 3


LONG_ZH = "这把不是对面赢的，是你们送的，五个人一起送的，一个都没落下，排着队送，送得整整齐齐，还挺开心的。"


def test_three_lines_before_shrink():
    """三行也一样：比池里长得多的句子（AI 现生成的），原排法最小一档两行压在胶囊下面 → 同一档三行（不缩、不挪胶囊）。"""
    g = geo("zh", "hf_red_thread")
    u0, lines0, _ = r13_fit(g, LONG_ZH, "zh")
    assert u0 == RF.R8["roast_u"][-1] and len(lines0) == 2                           # 原排法：最小一档两行
    fit = layout(g, LONG_ZH, "zh")
    assert (fit["u"], len(fit["lines"])) == (u0, 3) and not fit.get("moved")
    assert check_pool_fit(g, LONG_ZH, "zh", fit, "hf_red_thread") == "lines"


def test_capsule_moves_only_below_the_floor():
    """最宽的英文胶囊 + 最坏样张：胶囊不挪时字号到下限（28u → 26u）都让不开 → 胶囊挪到「全队」那一行右端，一句话照原字号 28u、原来的两行。
    胶囊挪过去以后在那一行里离小字 ≥ 8 px（信息条本来就给它留了宽）。"""
    g = geo("en", widest("en")[0])
    s = ROAST["en"]
    u0, lines0, _ = r13_fit(g, s, "en")
    fit = layout(g, s, "en")
    assert fit.get("moved") and fit["u"] == u0 == 28 and fit["lines"] == lines0
    assert check_pool_fit(g, s, "en", fit, widest("en")[0]) == "moved"
    # 不挪、不设下限（PR 193 的排法）排得出来，但要缩到 21u：这就是要挪的原因
    old = RF.roast_fit_clear(g["ty"], s, g["x0"], g["x1"], g["top"], g["bottom"], "en", RF.R8["roast_u"], g["keep"])
    assert old and old["u"] < FLOOR * u0


def test_extra_line_keeps_manual_break():
    """多折一行时句子池的手工断点（team_roast.json 的 "br"）照样是其中一处断点。"""
    seen = 0
    for lang, tid in (("en", "hf_red_thread"), ("zh", widest("zh")[0])):
        g = geo(lang, tid)
        for ln in _pool():
            s = ln[lang]
            fit = layout(g, s, lang)
            mark = roast.team_break(s)
            if len(fit["lines"]) >= 2 and fit["how"].startswith("mark"):
                seen += 1
                sep = " " if lang == "en" else ""
                assert any(sep.join(fit["lines"][:i]) == s[:mark].rstrip() for i in range(1, len(fit["lines"]))), (s, fit["lines"])
    assert seen >= 1


def test_win_capsule_on_meta_line_is_clear():
    """胜局：胶囊在局面信息那一行，小字让了宽；大字（时长 · 比分）在它下面。两行的墨迹都离胶囊 ≥ 8 px；胜局不挪胶囊。"""
    for lang in ("zh", "en"):
        rp = TD.rep_of("win")
        rows = H.rows_of(rp, list(H.FIVE), lang, NAMES)
        head = C.head_from_report(rp, lang)
        got = {}
        framed = C._framed

        def keep(cv, *a, **k):
            got["cv"] = cv
            return framed(cv, *a, **k)
        C._framed = keep
        try:
            C.render_card(rows, head, lang, H.P.curve_of(rp), "wide", {}, comments=True, skin=RS.card_skin(rows) or False, **H.DIMS)
        finally:
            C._framed = framed
        cv = got["cv"]
        F = cv.flag
        assert F["slot"]["kind"] == "match" and F.get("cap_keep") is None and not F.get("cap_moved")
        tag = cv.skin_tag["box"]
        m = Image.new("L", cv.img.size, 0)
        d = ImageDraw.Draw(m)
        kick, big = F["slot"]["lines"]
        cy1, cy2 = F["slot"]["cys"]
        x0 = F["slot"]["x0"]
        xm = C.S["wide"]["margin"][1] - RS._tag_size(cv, F["fam"], None)[0] - RS.TAG["gap"]
        if kick:
            cv.ty.draw(d, x0, cy1, cv.ty.fit(kick, 15, xm - x0 - 8, keep=4), 15, 255)
        if big:
            cv.ty.draw(d, x0, cy2, big, F["slot"]["u"], 255, "num", 600)
        a = m.resize((m.width // C.SS, m.height // C.SS), Image.LANCZOS)
        assert count(a) > 100
        assert ink_in(a, _grown(tag)) == 0, lang


def test_cap_keep_is_tag_plus_shadow_plus_clearance():
    """keep = 织唛框（report_skin.tag_box，含下沿 1u 的影）四边外扩 (8 + 3) 导出 px；胶囊本身不动（换一句、排法不同，框不变）。"""
    for lang, tid in (("en", "hf_red_thread"), ("zh", widest("zh")[0])):
        g = geo(lang, tid)
        x0, y0, x1, y1 = g["tag"]
        c = (CLEAR_PX + RF.CAP_CLEAR_PAD) / C.SCALE
        assert RF.CAP_CLEAR_PAD >= 3                                 # LANCZOS 缩一半墨边外扩最多 3 导出 px
        assert RF.CAP_SHADOW == RS.TAG["shadow"][0]
        assert g["keep"] == pytest.approx((x0 - c, y0 - c, x1 + c, y1 + RS.TAG["shadow"][0] + c))
        cv, _png = card(lang, "Nobody here is innocent." if lang == "en" else "这把没有人是无辜的。", tid)
        assert cv.skin_tag["box"] == pytest.approx(g["tag"])


def test_splits_keep_the_manual_break():
    """多折一行的断法：手工断点一定是其中一处；每一处都合 _ok_split 的规矩。"""
    for ln in _pool():
        for lang in ("zh", "en"):
            s = _norm(ln[lang])
            mark = roast.team_break(s)
            assert mark
            got = list(RF._splits(s, 3, mark))
            assert got, s
            for lines in got:
                assert any((" " if lang == "en" else "").join(lines[:i]) == s[:mark].rstrip() for i in (1, 2)), (s, lines)
            assert all(len(x) == 2 for x in RF._splits(s, 2, mark)) and list(RF._splits(s, 2, mark)) == [[s[:mark].rstrip(),
                                                                                                    s[mark:].lstrip()]]


# 钉住的排法（量过的结果，改排法的顺序会动到这些）：(行, 字号, 摆法, 胶囊挪没挪)。英文最坏样张：「誓约」胶囊不挪要缩到 23u（下限 28 × .85），
# 所以胶囊挪到「全队」那一行、照原来的 28u 两行；中文最宽胶囊：32u 一行碰胶囊、两行离「全队」不够 32 px → 30u 两行（94%）；
# 句子池里没有要三行的句子，三行钉一句比池里长得多的（原排法 19u 两行碰胶囊 → 同一档三行）；英文长句三行离横幅下沿不够 26 px → 挪胶囊
PINS = [
    ("en", "hf_red_thread", ROAST["en"], (["They didn't win it. You gave", "it away, all five of you."], 28, "top", True)),
    ("en", "hf_thousand_threads", "Race to the bottom. Everyone won.", (["Race to the bottom.", "Everyone won."], 30, "top", True)),
    ("en", "hf_thousand_threads", "Whole game. Not a scratch on them.", (["Whole game.", "Not a scratch on them."], 30, "top", True)),
    ("zh", "hf_spindle", "找不出一个背锅的，全是锅。", (["找不出一个背锅的，", "全是锅。"], 30, "top", False)),
    ("zh", "hf_spindle", "龙和先锋，对面全收，不用排队。", (["龙和先锋，", "对面全收，不用排队。"], 30, "top", False)),
    ("zh", "hf_spindle", "这把不是对面赢的，是你们送的，五个人一起送的。", (["这把不是对面赢的，是你", "们送的，五个人一起送的。"], 28, "top", False)),
    ("zh", "hf_spindle", MOVED["zh"][0], (["这把不是对面赢的，是你们送的，", "五个人一起送的，一个都没落下，"], 30, "top", True)),
    ("en", "hf_red_thread", "They didn't win it. You gave it away, all five of you, every one of you, one by one,",
     (["They didn't win it. You gave it away, all", "five of you, every one of you, one by one,"], 19, "mid", True)),
    ("zh", "hf_red_thread", LONG_ZH, (["这把不是对面赢的，是你们送的，", "五个人一起送的，一个都没落下，", "排着队送，送得整整齐齐，还挺开心的。"], 19, "top", False)),
]


# 句子池 76 句的结局（default = 原排法的字号和行数，只可能整块往下挪；smaller = 小一档（都在 85% 以内）；lines = 同一档多折行；moved = 胶囊挪走）
OUTCOMES = {
    ("zh", "hf_spindle"): {"default": 14, "smaller": 62}, ("zh", "hf_quartet"): {"default": 14, "smaller": 62},
    ("zh", "hf_pantheon"): {"default": 14, "smaller": 62}, ("zh", "hf_red_thread"): {"default": 65, "smaller": 11},
    ("zh", None): {"default": 73, "smaller": 3},
    ("en", "hf_thousand_threads"): {"moved": 76}, ("en", "hf_secret_keeper"): {"moved": 70, "smaller": 6},
    ("en", "hf_aram_king"): {"moved": 70, "smaller": 6}, ("en", "hf_red_thread"): {"default": 2, "moved": 26, "smaller": 48},
    ("en", None): {"default": 11, "smaller": 65},
}


@pytest.mark.parametrize("lang,tid", sorted(OUTCOMES, key=str))
def test_pool_outcome_counts(lang, tid):
    """逐项钉死（同 test_pinned_layouts，只在 MAIN_ENV 上比）：每种胶囊下池里的句子各落到哪一种结局。别的环境（字形栅格差一两 px）
    只比总数和结局的种类，不跳过。"""
    if tid:
        assert tid in widest(lang) + ["hf_red_thread"]
    g = geo(lang, tid or "hf_red_thread")
    got: dict = {}
    for ln in _pool():
        fit = layout(g, ln[lang], lang, keep="cap" if tid else None)
        u0, lines0, _ = r13_fit(g, ln[lang], lang)
        o = outcome(fit, u0, len(lines0))
        got[o] = got.get(o, 0) + 1
    if H.environment() == TD.MAIN_ENV:
        assert got == OUTCOMES[(lang, tid)]
    else:
        assert sum(got.values()) == len(_pool()) and set(got) <= {"default", "smaller", "lines", "moved"}, got


@pytest.mark.parametrize("lang,tid,s,want", PINS)
def test_pinned_layouts(lang, tid, s, want):
    """逐项钉死只在量它的环境（test_report_diamond.MAIN_ENV：Linux + 钉住的 Pillow / FreeType）上比：Windows / macOS 的字形栅格差一两 px，
    挨着胶囊、离「全队」刚好够的那一句可能落到下一档字号或换一种摆法。别的环境对这一句量全套规矩（不跳过）。"""
    g = geo(lang, tid)
    fit = layout(g, s, lang)
    if H.environment() != TD.MAIN_ENV:                           # 别的环境不跳过：这一句照样量全套规矩（胶囊、「全队」、下限、不截断）
        check_pool_fit(g, s, lang, fit, tid)
        return
    assert (fit["lines"], fit["u"], fit["anchor"], bool(fit.get("moved"))) == want
