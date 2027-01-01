"""r13 负局：全队一句话让开名人堂胶囊（织唛）。

铂金及以上的负局卡，织唛缝在信息条那条中线上（字标基线那一档、右对齐到卡右边距），正好落在一句话那一块的右下。
PR 183 上线的排法按整条宽排一句话，长句的行尾压在胶囊下面（UI 评审 report-gif-impl-fidelity：「Sworn Bond」盖住
"ga(ve)" 和 "you."，was-weak 两张英文卡句点离胶囊 0–5 px）。现在一句话的墨迹离胶囊（含下沿 1u 的影）≥ 8 导出 px：

- 量像素：句子池每一句（中 / 英）× 最宽的胶囊（所有铂金及以上称号里按卡上真实字体量出来最宽的三个）+ 线上样张的「誓约 / Sworn Bond」，
  一句话单独画一层、按出图同样的 LANCZOS 缩到导出尺寸，胶囊框外扩 8 px 里一个有墨的像素都没有。
- 整卡实测：最坏样张（英文）、两张 was-weak、中文带胶囊卡，出图前后两遍（第二遍不画一句话）的导出图逐像素比，差出来的像素（= 一句话的墨迹）
  不进胶囊框外扩 8 px；画布上量到的每一行都在一句话那一块里。
- 不截断：拼回去和原句一样、没有 …；每一行在可用宽度里、上下在横幅里；至多 3 行；字号在阶梯里。
- 换了位置（顶齐）的一句话：第一行墨迹顶离「全队」织唛那一行 ≥ 13 导出 px（动效 PR 189 的块印量静态余量：外扩 2.5 px 后离别的墨迹 ≥ 9 px，
  r13 原排法池里最近 4.26u ≈ 12.8 px）。
- 横幅高、卡高不变；胶囊位置不变；原排法本来就离得够远的卡（以及没有胶囊的卡）逐位照原排法。
- 胜局：胶囊在局面信息那一行（小字给它让了宽），不受影响，也量一遍。"""
from __future__ import annotations

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
pytest.importorskip("PIL")
np = pytest.importorskip("numpy")

from PIL import Image, ImageDraw  # noqa: E402

import hof_identity as H  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts as C, fame_catalog as FC, report_flag as RF, report_skin as RS, roast, title_visual as V  # noqa: E402

CLEAR_PX = 8                                      # 规格：离胶囊 ≥ 8 导出 px（测试自己的常量，不读 RF.CAP_CLEAR_PX）
TOP_PX = 13                                       # 换了位置的一句话离「全队」那一行 ≥ 13 px（动效量静态余量：外扩 2.5 px 后 ≥ 9 px）
NAMES = ["Gjqpy Wyyypgjq#EUW", "ＳｅａｍｓｔｒｅｓｓＱｕｅｅｎ", "Pygmy Jiggly Qq Long", "Pygmy Jiggly Qq", "Luxanna Crownguard"]
ROAST = {"zh": "这把不是对面赢的，是你们送的。", "en": "They didn't win it. You gave it away, all five of you."}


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
    """真实线上入口（report_skin.card_skin → r13 拼旗）出一张负局卡 → (cv, png)。"""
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
    """一句话那一块的几何（从真卡上读：字标宽、信息条中线、织唛框都是卡上的真值）。"""
    if (lang, tid) not in _GEO:
        cv, _png = card(lang, ROAST[lang], tid)
        F = cv.flag
        assert F["fam"] == tid and cv.skin_tag
        _GEO[(lang, tid)] = {"ty": cv.ty, "k": cv.k, "size": cv.img.size, "x0": F["slot"]["x0"], "x1": C.S["wide"]["margin"][1],
                             "top": 14.0 + 10.0, "bottom": F["H"] - 9.0, "keep": F["cap_keep"], "tag": cv.skin_tag["box"],
                             "H": F["H"]}
    return _GEO[(lang, tid)]


def _grown(tag, px=CLEAR_PX):
    """胶囊框（含下沿 1u 的影）外扩 px 导出 px → 导出 px 坐标 (x0, y0, x1, y1)。"""
    s = C.SCALE
    x0, y0, x1, y1 = tag
    return (x0 * s - px, y0 * s - px, x1 * s + px, (y1 + RS.TAG["shadow"][0]) * s + px)


def roast_export_mask(g, fit) -> "np.ndarray":
    """一句话单独一层（画布 px，画法同 cv.text）→ LANCZOS 缩到导出尺寸（同出图），uint8。"""
    m = Image.new("L", g["size"], 0)
    d = ImageDraw.Draw(m)
    for ln, cy in zip(fit["lines"], fit["cys"]):
        g["ty"].draw(d, g["x0"], cy, ln, fit["u"], 255, weight=500)
    return np.asarray(m.resize((g["size"][0] // C.SS, g["size"][1] // C.SS), Image.LANCZOS))


def ink_in(a, box) -> int:
    x0, y0, x1, y1 = (int(np.floor(box[0])), int(np.floor(box[1])), int(np.ceil(box[2])), int(np.ceil(box[3])))
    return int((a[max(0, y0):y1, max(0, x0):x1] > 0).sum())


def clearance_px(a, tag) -> float:
    """有墨像素到胶囊框（含影）的最近距离（导出 px，矩形外扩意义下：max(dx, dy)）。"""
    ys, xs = np.nonzero(a > 0)
    s = C.SCALE
    x0, y0, x1, y1 = tag[0] * s, tag[1] * s, tag[2] * s, (tag[3] + RS.TAG["shadow"][0]) * s
    dx = np.maximum(np.maximum(x0 - (xs + 1), xs - x1), 0)
    dy = np.maximum(np.maximum(y0 - (ys + 1), ys - y1), 0)
    return float(np.maximum(dx, dy).min())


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


CAPS = [(lang, tid) for lang in ("zh", "en") for tid in widest(lang)] + [("zh", "hf_red_thread"), ("en", "hf_red_thread")]


@pytest.mark.parametrize("lang,tid", CAPS)
def test_pool_roast_clear_of_capsule(lang, tid):
    """句子池每一句 × 最宽的胶囊 / 线上样张的胶囊：一句话导出后的墨迹不进胶囊框外扩 8 px，不截断。"""
    g = geo(lang, tid)
    box = _grown(g["tag"])
    worst = []
    for ln in _pool():
        s = ln[lang]
        fit = RF.roast_layout(g["ty"], s, lang, g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], g["keep"])
        check_fit(g, s, fit, lang)
        a = roast_export_mask(g, fit)
        assert ink_in(a, box) == 0, (lang, tid, s, fit["lines"], fit["u"], clearance_px(a, g["tag"]))
        worst.append(clearance_px(a, g["tag"]))
        if fit.get("anchor"):                                  # 换了排法的：第一行墨迹顶离「全队」那一行 ≥ 13 px（缩图墨边外扩 ≤ 3 px）
            assert np.nonzero(a.any(axis=1))[0].min() >= g["top"] * C.SCALE + TOP_PX - 3, (lang, tid, s, fit["lines"])
    assert min(worst) >= CLEAR_PX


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


REAL = {
    "worst-lose-en": ("en", ROAST["en"], True),
    "was-weak-en-objective-worst": ("en", "Not one objective. Not a taste.", True),
    "was-weak-en-everyobjective-worst": ("en", "Every objective. No line, no wait.", True),
    "worst-lose-zh": ("zh", ROAST["zh"], True),
    "widest-en": ("en", ROAST["en"], None),
    "widest-zh": ("zh", "找不出一个背锅的，全是锅。", None),
}


@pytest.mark.parametrize("name", sorted(REAL))
def test_real_card_pixels(name, monkeypatch):
    """整卡实测：同一张卡出两遍（第二遍不画一句话），导出图（cv.out，量化前）差出来的像素 = 一句话的墨迹，不进胶囊框外扩 8 px。
    另：一句话在可用框里、不截断；横幅高不变。"""
    lang, s, worst = REAL[name]
    if worst:
        cv, _png = card(lang, s, None, names=NAMES, fames=tuple(H.FIVE))
    else:
        cv, _png = card(lang, s, widest(lang)[0])
    F = cv.flag
    assert cv.skin_tag and F["cap_keep"]
    assert F["H"] == RF.R8["H"]
    sl = F["slot"]
    g = {"ty": cv.ty, "x0": sl["x0"], "x1": C.S["wide"]["margin"][1], "top": 24.0, "bottom": F["H"] - 9.0}
    check_fit(g, s, sl, lang)
    a_on = np.asarray(cv.out.convert("RGB"), dtype=np.int16)
    tag = cv.skin_tag["box"]
    with monkeypatch.context() as m:
        _no_roast(m, list(sl["lines"]), sl["u"])
        cv2, _ = card(lang, s, None, names=NAMES, fames=tuple(H.FIVE)) if worst else card(lang, s, widest(lang)[0])
    assert cv2.skin_tag["box"] == tag                           # 胶囊位置不变（不看一句话）
    a_off = np.asarray(cv2.out.convert("RGB"), dtype=np.int16)
    diff = (np.abs(a_on - a_off).max(axis=2) > 0).astype(np.uint8)
    hy = round(F["hero"][1] * C.SCALE)                          # 只看横幅（通栏以下两遍逐位相同）
    assert diff[hy:].sum() == 0
    assert diff.sum() > 500, "一句话的墨迹没量到"
    assert ink_in(diff, _grown(tag)) == 0, (name, sl["lines"], clearance_px(diff, tag))
    assert clearance_px(diff, tag) >= CLEAR_PX


def test_header_and_card_height_unchanged():
    """横幅高 = R8["H"]，卡高和没有胶囊的同一张卡一样（一句话的排法不动卡高）；胶囊的位置只看信息条中线和称号。"""
    for lang in ("zh", "en"):
        cv_a, png_a = card(lang, ROAST[lang], widest(lang)[0])
        cv_b, png_b = card(lang, ROAST[lang], None)
        assert cv_a.flag["H"] == cv_b.flag["H"] == RF.R8["H"]
        assert Image.open(io.BytesIO(png_a)).size == Image.open(io.BytesIO(png_b)).size


def test_clear_cards_keep_original_layout():
    """原排法本来就离胶囊够远 → 逐位照原排法（keep=None 的结果）；没有胶囊 → cap_keep 是 None。"""
    g = geo("zh", "hf_red_thread")
    same = 0
    for ln in _pool():
        s = ln["zh"]
        a = RF.roast_layout(g["ty"], s, "zh", g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], g["keep"])
        b = RF.roast_layout(g["ty"], s, "zh", g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], None)
        if not any(RF._ink_hits(g["ty"], g["x0"], cy, t, b["u"], g["keep"]) for t, cy in zip(b["lines"], b["cys"])):
            assert (a["lines"], a["u"], a["cys"]) == (b["lines"], b["u"], b["cys"]), s
            same += 1
    assert same >= 60                                            # 中文「誓约」胶囊窄：池里绝大多数句子本来就够远
    cv, _png = card("en", ROAST["en"], None)
    assert cv.flag.get("cap_keep") is None and not getattr(cv, "skin_tag", None)


def test_extra_line_keeps_manual_break():
    """多折一行时句子池的手工断点（team_roast.json 的 "br"）照样是其中一处断点。"""
    g = geo("en", widest("en")[0])
    seen = 0
    for ln in _pool():
        s = ln["en"]
        fit = RF.roast_layout(g["ty"], s, "en", g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], g["keep"])
        mark = roast.team_break(s)
        if len(fit["lines"]) >= 2 and fit["how"].startswith("mark"):
            seen += 1
            assert any(" ".join(fit["lines"][:i]) == s[:mark].rstrip() for i in range(1, len(fit["lines"]))), (s, fit["lines"])
    assert seen >= 1


def test_win_capsule_on_meta_line_is_clear():
    """胜局：胶囊在局面信息那一行，小字让了宽；大字（时长 · 比分）在它下面。两行的墨迹都离胶囊 ≥ 8 px。"""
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
        assert F["slot"]["kind"] == "match" and F.get("cap_keep") is None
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
        a = np.asarray(m.resize((m.width // C.SS, m.height // C.SS), Image.LANCZOS))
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


# 钉住的排法（量过的结果，改排法的顺序会动到这些）：英文最坏样张换到顶齐、小一档；中文最宽胶囊照手工断点两行、顶齐；
# 句子池里没有要三行的句子（最宽的胶囊也没有），三行钉一句比池里长的
PINS = [
    ("en", "hf_red_thread", ROAST["en"], (["They didn't win it. You gave it", "away, all five of you."], 23, "top")),
    ("en", "hf_thousand_threads", "Race to the bottom. Everyone won.", (["Race to the bottom. Everyone won."], 21, "top")),
    ("zh", "hf_spindle", "找不出一个背锅的，全是锅。", (["找不出一个背锅的，", "全是锅。"], 32, "top")),
    ("zh", "hf_spindle", "这把不是对面赢的，是你们送的，五个人一起送的。", (["这把不是对面赢的，是你", "们送的，五个人一起送的。"], 28, "mid")),
    ("en", "hf_red_thread", "They didn't win it. You gave it away, all five of you, every one.",
     (["They didn't win it. You gave it away,", "all five of you,", "every one."], 21, "mid")),
]


@pytest.mark.parametrize("lang,tid,s,want", PINS)
def test_pinned_layouts(lang, tid, s, want):
    """逐项钉死只在量它的环境（test_report_diamond.MAIN_ENV：Linux + 钉住的 Pillow / FreeType）上比：Windows / macOS 的字形栅格差一两 px，
    挨着胶囊的那一句可能落到下一档字号（macOS 上英文最坏样张是 21u，同样两行、同样顶齐）。别的环境照样跑上面那些量像素的测试。"""
    if H.environment() != TD.MAIN_ENV:
        pytest.skip(f"排法是在 {TD.MAIN_ENV} 上量的，现在是 {H.environment()}")
    g = geo(lang, tid)
    fit = RF.roast_layout(g["ty"], s, lang, g["x0"], g["x1"], g["top"], g["bottom"], RF.R8["roast_u"], g["keep"])
    assert (fit["lines"], fit["u"], fit["anchor"]) == want
