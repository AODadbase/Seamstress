"""名人堂分层战报 ② 期：称号三色 token、黑铁 / 铂金整卡皮肤（页眉布 + 织唛 + 铂金细边）、四档胶囊、按次传皮肤。

只用 Pillow（CI 不装 numpy）。对局夹具和 pilot-t3 / pilot-t2 一样：r210_sim seed 3 胜、seed 5 负；斗魂用 ws3_games。"""
from __future__ import annotations

import io
import math
import os
import statistics
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import ws3_games as G  # noqa: E402
from seamstress import bets, charts, fame_catalog as F, postgame as P, report_skin as RS, title_visual as V  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

TIER_OF = {t: V.TITLES[t].tier for t in V.TITLES}
ONE_OF_EACH = [next(t for t in F.IDS if TIER_OF[t] == x) for x in V.TIERS]      # 每档一个，给其他行配胶囊


def rift(seed: int, win: bool):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def arena():
    rep = G.game(3, "CHERRY")
    P.assign_titles(rep)
    for i, p in enumerate(rep.players):                      # 夹具没有 puuid：给每人一个，pid 才分得开
        p.puuid = f"pu-{i}"
    return rep


@pytest.fixture(scope="module")
def reps():
    return {"win": rift(3, True), "lose": rift(5, False), "arena": arena()}


def equip(rep, fames: list) -> dict:
    """按整卡行顺序（squad）给每行装备称号 → rep.fame 的形状 {pid: id}。"""
    return {bets.default_pid_of(p): t for p, t in zip(P.squad(rep), fames) if t}


def card(rep, fame: dict | None, lang: str = "zh", layout: str = "wide", info: dict | None = None, dims: bool = False):
    """dims = True：Discord 整卡（方案乙，维度条 + 雷达，me_mark 关）；False：本机小窗的老调用。"""
    scope = "all" if rep.mode == "CHERRY" else "mine"
    rows = charts.rank_rows_from_report(rep, scope, lang, fame=fame)
    png = charts.render_card(rows, charts.head_from_report(rep, lang), lang, None if rep.mode == "CHERRY" else P.curve_of(rep),
                             layout, info if info is not None else {}, skin=RS.skin_for(rows), dims=dims, me_mark=not dims)
    return png, rows


DIMS = {"dims": True, "me_mark": False}         # 方案乙的 Discord 整卡（每人维度条 + 右栏雷达，图里不出现「我」）


def lum(px) -> float:
    return V.luminance(px[:3])


# ================================================================ 颜色
def test_family_anchors_match_spec():
    """icon-pilot SPEC §3 的八个家族色（单个称号偏移为 0 时的 enamel / ink）。"""
    spec = {"blade": ("#853532", "#FFE6E3"), "epic": ("#7F3E00", "#FFE9D9"), "fortune": ("#684F00", "#F7EED5"),
            "stitch": ("#2D6121", "#E3F5DF"), "ward": ("#006460", "#D5F7F4"), "rally": ("#16558C", "#DDF1FF"),
            "arcane": ("#5C4285", "#F2EAFF"), "bond": ("#7D355B", "#FFE5F2")}
    for fam, (enamel, ink) in spec.items():
        h = V.HUE[fam]
        assert (V.oklch(.44, .11, h), V.oklch(.95, .035, h)) == (enamel, ink), fam


def test_hue_offsets_are_deterministic_and_bounded():
    for fam in V.FAMILIES:
        ids = [t for t in F.IDS if V.TITLES[t].family == fam]
        offs = [V.HUES[t] - V.HUE[fam] for t in ids]
        assert all(-10 <= o <= 10 for o in offs), fam
        assert offs == sorted(offs)                               # 目录顺序从 −10° 铺到 +10°
        if len(ids) > 1:
            assert offs[0] == -10 and offs[-1] == 10, fam
    assert V.colors("hf_shears") == V.colors("hf_shears") and V.visual("hf_shears")["color"] == V.colors("hf_shears")


def test_token_contrast():
    """accent 对界面最亮的两个面板和战报底 ≥ 4.5，ink 对 enamel ≥ 4.5（胜负都量；生成器 --check 也拦）。"""
    assert V.check_colors() == []
    lose = V.colors("hf_spark", lose=True)
    win = V.colors("hf_spark")
    assert lose != win and V.luminance(lose["accent"]) == pytest.approx(V.luminance(win["accent"]), abs=.03)   # 去饱和，明度不变


# ================================================================ 逐字节不变
@pytest.mark.parametrize("which", ["win", "lose", "arena"])
def test_no_title_is_byte_identical(reps, which, monkeypatch):
    """没人装备称号（rep.fame 空）/ 只有路人的 pid / 不认识的称号：整卡和旧调用（不传 fame、不传 skin）逐字节相同；动图也一样。"""
    rep = reps[which]
    scope = "all" if rep.mode == "CHERRY" else "mine"
    head = charts.head_from_report(rep, "zh")
    curve = None if rep.mode == "CHERRY" else P.curve_of(rep)
    # 2026-12-19（方案乙）：Discord 整卡 = dims + me_mark=False，基线跟着换成同一个调用；旧调用（本机小窗）在下面另比
    kw = {"dims": True, "me_mark": False}
    ia: dict = {}
    base = charts.render_card(charts.rank_rows_from_report(rep, scope, "zh"), head, "zh", curve, "wide", ia, motion="gif", **kw)
    assert base
    foe = next(p for p in rep.players if p not in P.squad(rep))
    for fame in ({}, {bets.default_pid_of(foe): "hf_spark"}, equip(rep, ["hf_not_a_title"])):
        ib: dict = {}
        rows = charts.rank_rows_from_report(rep, scope, "zh", fame=fame)
        assert charts.render_card(rows, head, "zh", curve, "wide", ib, motion="gif", skin=RS.skin_for(rows), **kw) == base
        assert ib["motion"] == ia["motion"]
        old = charts.render_card(rows, head, "zh", curve, "wide", {}, skin=RS.skin_for(rows))        # 本机小窗的调用
        assert old == charts.render_card(charts.rank_rows_from_report(rep, scope, "zh"), head, "zh", curve, "wide", {})
    rep.fame = {}
    monkeypatch.setenv(RS.FLAG_ENV, "0")                 # 战报 UI 翻新的总开关关着 = 原来的默认卡（开着是 r13 拼旗：test_report_prod_flag）
    old_card = charts.render_card(charts.rank_rows_from_report(rep, scope, "zh"), head, "zh", curve, "wide", {}, motion="gif", **kw)
    assert P.card_bundle(rep, "zh", {})["card"] == old_card   # 总开关也把雷达回到轮换（= main），所以基线在同一个开关下重画


def test_tall_layout_has_no_skin(reps):
    """竖版不换皮、也不画胶囊（换皮只做横版）。"""
    rep = reps["win"]
    plain, _ = card(rep, None, layout="tall")
    skinned, rows = card(rep, equip(rep, ["hf_spark", "hf_thimble", "hf_couture", None, "hf_fleece"]), layout="tall")
    assert RS.skin_for(rows) is not None and skinned == plain


# ================================================================ 皮肤只在页眉 / 外框，不压任何选手行
@pytest.mark.parametrize("kw", [{}, DIMS], ids=["local", "dims"])
def test_decoration_stays_in_header_and_frame(reps, monkeypatch, kw):
    """同一份行数据（不带胶囊）：有皮 vs 无皮的全彩导出图（调色板之前），差别只在页眉区（页眉布 + 布纹 + 织唛 + 信息条左移 +
    接缝 + 滚边，y < 48u）和外框 1.5u 细边里。"""
    rep = reps["win"]
    rows = charts.rank_rows_from_report(rep, "mine", "zh")
    head, curve = charts.head_from_report(rep, "zh"), P.curve_of(rep)
    cvs = []
    mark0 = charts._result_mark

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(charts, "_result_mark", mark)
    for tid in ("hf_quilt_wall", "hf_scissor_dance", "hf_couture"):
        charts.render_card(rows, head, "zh", curve, skin=None, **kw)
        # ③a 期：试点钻石（hf_couture）在 Discord 横版上另有钻石画布（底布 / 外框，tests/test_report_diamond.py）；
        # 这里量的是铂金画法（plain），本机小窗本来就是它
        charts.render_card(rows, head, "zh", curve, skin=RS.Skin(tid, plain=True), **kw)
        a, b = cvs[-2].out, cvs[-1].out
        k = charts.SCALE
        edge = round(3 * k)                                                   # 细边 1.5u + 缩放（Lanczos）的拖尾
        box = (edge, round((RS.HEAD["h"] + RS.HEAD["seam"] + RS.HEAD["piping"] + 1) * k), a.width - edge, a.height - edge)
        assert a.crop(box).tobytes() == b.crop(box).tobytes(), tid


# ================================================================ 105 个称号 × 胜负
def _mark_edge(png: bytes, cv) -> float:
    """pilot-t3 REVIEW 第 5 条：字标最右 30px（输出像素）里亮的字形像素（不算暗描边）的中位亮度 vs 页眉色带。"""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    f = charts.SCALE / cv.k
    l, t, r, b = cv.mark["ink"]
    px, py = cv.mark["pos"]
    x1, y0, y1 = int((px + r) * f), int((py + t) * f), int(min(py + b, RS.HEAD["h"] * cv.k) * f)
    vals = [v for v in (lum(im.getpixel((x, y))) for x in range(x1 - 30, x1) for y in range(y0, y1)) if v > .2]
    lb = V.luminance(cv.skin["band"])
    m = statistics.median(vals)
    return (max(m, lb) + .05) / (min(m, lb) + .05)


def test_every_title_win_and_lose(reps, monkeypatch, capsys):
    """105 个称号 × 胜 / 负：都能出卡、PNG ≤ 1MB；5 行全带胶囊（第一名和「我」= 这个称号，其他行每档一个）；
    胶囊字实测 ≥ 4.5。铂金及以上：整卡换皮，字标右缘 ≥ 4.5、信息条对页眉布 ≥ 4.5、织唛字 ≥ 4.5；黑铁：不换皮。
    记录平均每张比无皮多花的时间（只算换皮的卡）。"""
    seen, cvs = [], []
    cap0, mark0 = RS.capsule, charts._result_mark

    def cap(cv, lay, x, cys, lose, clip=None):
        c = cap0(cv, lay, x, cys, lose, clip)
        seen.append((lay["tid"], bool(lay["face"]), c))
        return c

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(RS, "capsule", cap)
    monkeypatch.setattr(charts, "_result_mark", mark)
    spent, base = [], []
    muted = charts._rgb(charts.S["muted"])
    for which in ("win", "lose"):
        rep = reps[which]
        me = next(i for i, p in enumerate(P.squad(rep)) if p.me)
        t0 = time.perf_counter()
        for _ in range(3):
            assert card(rep, None)[0]
        base.append((time.perf_counter() - t0) / 3)
        for i, tid in enumerate(V.TITLES):
            fames = [ONE_OF_EACH[(i + j) % 4] for j in range(5)]
            fames[0] = fames[me] = tid
            seen.clear()
            t0 = time.perf_counter()
            png, rows = card(rep, equip(rep, fames))
            dt = time.perf_counter() - t0
            assert png and len(png) <= charts.MAX_BYTES, (tid, which)
            assert len(seen) == 5 and all(c >= RS.NEED for _t, _m, c in seen), (tid, which, seen)
            assert any(m for _t, m, _c in seen) or RS.family_font(tid) is None, tid        # 「我」那一行用族字体
            cv = cvs[-1]
            if TIER_OF[tid] not in RS.SKIN_TIERS:
                assert RS.skin_for(rows) is None and not hasattr(cv, "skin"), tid
                continue
            spent.append((which, dt))
            assert _mark_edge(png, cv) >= RS.NEED, (tid, which)
            assert V.contrast(muted, cv.skin["band"]) >= RS.NEED, (tid, which)
            assert V.contrast(cv.skin_tag["ink"], cv.skin_tag["face"]) >= RS.NEED, tid
    avg = {w: statistics.mean(s for x, s in spent if x == w) for w in ("win", "lose")}
    over = statistics.mean((avg[w] - b) / b for w, b in zip(("win", "lose"), base))
    with capsys.disabled():
        print(f"\n[report_skin] 每张 无皮 {statistics.mean(base) * 1000:.0f} ms，有皮（铂金及以上，5 枚胶囊）"
              f"{statistics.mean(avg.values()) * 1000:.0f} ms，多 {over:+.1%}")


# ================================================================ 并发：按次传皮肤，互不串皮
def test_concurrent_renders_do_not_mix_skins(reps):
    rep_a, rep_b = rift(3, True), rift(3, True)
    fa = equip(rep_a, ["hf_quilt_wall", None, None, None, None])
    fb = equip(rep_b, ["hf_scissor_dance", None, None, None, None])
    want = {"a": card(rep_a, fa)[0], "b": card(rep_b, fb)[0]}
    assert want["a"] != want["b"]
    got: dict = {}
    errs: list = []

    def run(key, rep, fame):
        try:
            for i in range(3):
                got[(key, i)] = card(rep, fame)[0]
        except Exception as e:                                # pragma: no cover - 失败时把异常带回主线程
            errs.append(e)
    ts = [threading.Thread(target=run, args=("a", rep_a, fa)), threading.Thread(target=run, args=("b", rep_b, fb))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errs
    assert all(v == want[k] for (k, _i), v in got.items()) and len(got) == 6
    assert charts.SKIN is None                                # 全局钩子没被动过


# ================================================================ 细节
def test_metal_edge_only_from_platinum(reps):
    """铂金细边沿剪口轮廓画在里面：左缘中段是冷银；第一名是黑铁时整卡不换皮，没有这条边。"""
    rep = reps["win"]
    for tid, metal in (("hf_thimble", False), ("hf_scissor_dance", True), ("hf_couture", True)):
        png, _ = card(rep, equip(rep, [tid, None, None, None, None]))
        im = Image.open(io.BytesIO(png)).convert("RGB")
        y = im.height // 2
        px = im.getpixel((1, y))
        t = y / im.height
        silver = tuple(round(RS.METAL["hi"][i] * (1 - t) + RS.METAL["lo"][i] * t) for i in range(3))
        assert (max(abs(px[i] - silver[i]) for i in range(3)) <= 12) == metal, (tid, px, silver)


def test_capsule_only_for_equipped_players(reps):
    """只有带 fame 的行出胶囊；路人（不在自家队）就算 rep.fame 里有也不出；「我」那一行用族字体。"""
    rep = reps["win"]
    seen = []
    cap0 = RS.capsule

    def cap(cv, lay, x, cys, lose, clip=None):
        seen.append((lay["tid"], bool(lay["face"])))
        return cap0(cv, lay, x, cys, lose, clip)
    me = next(i for i, p in enumerate(P.squad(rep)) if p.me)
    fames = [None] * 5
    fames[me] = "hf_quilt_wall"                                     # 守护族 → 思源宋
    fames[(me + 2) % 5] = "hf_brocade"
    fame = equip(rep, fames)
    foe = next(p for p in rep.players if p not in P.squad(rep))
    fame[bets.default_pid_of(foe)] = "hf_spark"
    RS.capsule = cap
    try:
        card(rep, fame)
    finally:
        RS.capsule = cap0
    assert sorted(seen) == [("hf_brocade", False), ("hf_quilt_wall", True)]


def test_missing_family_font_falls_back(reps, monkeypatch):
    """族字体文件不在：织唛和「我」那一行退回正文字体，照常出卡。"""
    rep = reps["lose"]
    monkeypatch.setattr(RS, "FAMILY_FONT", {k: "no-such-font.otf" for k in RS.FAMILY_FONT})
    png, _ = card(rep, equip(rep, ["hf_lace"] * 5))
    assert png


def test_family_fonts_cover_every_title():
    """三款族字体（得意黑 = report-name）收齐了 105 个称号名、全部本局称号、档位名。"""
    from fontTools.ttLib import TTFont
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
    import subset_font
    need = set(subset_font.skin_chars()) - {" "}
    for fam, name in RS.FAMILY_FONT.items():
        cmap = TTFont(os.path.join(charts.font_dir(), name)).getBestCmap()
        assert not sorted(c for c in need if ord(c) not in cmap), fam


def _plain(reps, which, **kw):
    rep = reps[which]
    rows = charts.rank_rows_from_report(rep, "mine", "zh")
    head, curve = charts.head_from_report(rep, "zh"), P.curve_of(rep)
    return rows, head, curve, charts.render_card(rows, head, "zh", curve, skin=False, **kw)


def boom(*a, **k):
    raise RuntimeError("x")


@pytest.mark.parametrize("kw", [{}, DIMS], ids=["local", "dims"])
@pytest.mark.parametrize("which", ["win", "lose"])
def test_ground_error_drops_whole_skin(reps, monkeypatch, which, kw):
    """只有 ground 出错：整张卡不带皮（frame 也不调——不然会在默认卡上画出接缝、织唛、细边，半套皮肤），逐字节等于默认卡。"""
    rows, head, curve, base = _plain(reps, which, **kw)
    framed = []
    monkeypatch.setattr(RS.Skin, "ground", boom)
    monkeypatch.setattr(RS.Skin, "frame", lambda self, *a: framed.append(a))
    assert charts.render_card(rows, head, "zh", curve, skin=RS.Skin("hf_scissor_dance"), **kw) == base
    assert framed == []


@pytest.mark.parametrize("kw", [{}, DIMS], ids=["local", "dims"])
@pytest.mark.parametrize("which", ["win", "lose"])
def test_frame_error_redraws_without_skin(reps, monkeypatch, which, kw):
    """只有 frame 出错（ground 已经铺了页眉布）：不带皮重画（方案乙：维度条、雷达照画），逐字节等于默认卡。"""
    rows, head, curve, base = _plain(reps, which, **kw)
    monkeypatch.setattr(RS, "_tag", boom)
    assert charts.render_card(rows, head, "zh", curve, skin=RS.Skin("hf_scissor_dance"), **kw) == base
    monkeypatch.setattr(RS.Skin, "frame", boom)
    assert charts.render_card(rows, head, "zh", curve, skin=RS.Skin("hf_brocade"), **kw) == base


def test_frame_reads_result_from_head():
    """frame 的输赢按 lost(cv.head) 现算，不靠 ground 留下的 cv.skin（ground 没跑过也不会把负场画成胜场的颜色）。"""
    cases = (({"result": "lose"}, True), ({"result": "win"}, False), ({"result": "place", "place": 6, "win_cut": 4}, True))
    for head, lose in cases:
        cv = charts._Cv(charts.WIDE_W, 120, "surface3")
        cv.lang, cv.head = "zh", head
        RS.Skin("hf_scissor_dance").frame(cv, charts.WIDE_W, 120, 6)
        assert cv.skin_tag["ink"] == RS.tokens("hf_scissor_dance", lose)["ink"], head
        assert not hasattr(cv, "skin")


def test_capsule_error_falls_back_to_text(reps, monkeypatch):
    """胶囊出错：那一行退回纯文字（连外辉那一块一起回滚），整卡和没装备称号时一样。"""
    rows, head, curve, _ = _plain(reps, "win")
    base = charts.render_card(rows, head, "zh", curve)
    monkeypatch.setattr(RS, "_paint", boom)
    fame_rows = charts.rank_rows_from_report(reps["win"], "mine", "zh", fame=equip(reps["win"], ["hf_spark"] * 5))
    assert charts.render_card(fame_rows, head, "zh", curve) == base


# ================================================================ 看图修正（REVIEW 第 2 轮）
def _meta_ink(cv) -> tuple:
    """信息条（含全队一句话）在全彩导出图里的墨迹：织唛左边、页眉里和页眉布不一样的像素的 (右缘, 上缘, 下缘)，u。"""
    im = cv.out.convert("RGB")
    k = charts.SCALE
    band = cv.skin["band"]
    x0 = cv.skin_tag["box"][0]
    right, top, bot = 0, 99, 0
    for x in range(round((cv.mark_span[1] + 4) * k), math.floor(x0 * k)):
        for y in range(round(4 * k), round((RS.HEAD["h"] - 1) * k)):
            px = im.getpixel((x, y))
            # 文字是 muted / text2（比页眉布亮得多）；布纹高光离页眉布很近，不算
            if V.luminance(px) > V.luminance(band) * 2.2 + .02:
                right, top, bot = max(right, x + 1), min(top, y), max(bot, y + 1)
    return right / k, top / k, bot / k


@pytest.mark.parametrize("dims", [False, True], ids=["local", "dims"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_tag_gap_to_info_line(reps, monkeypatch, lang, dims):
    """织唛缝在信息条右边、同一中线：签左缘到信息条墨迹右缘 ≥ 6u（PM 第 3 轮）；签上下离卡顶 / 接缝都 ≥ 6u，右缘对齐页眉边距。
    胜 / 负、最长的中英称号名都量。"""
    cvs = []
    mark0 = charts._result_mark

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(charts, "_result_mark", mark)
    longest = max((t for t in V.TITLES if TIER_OF[t] in RS.SKIN_TIERS), key=lambda t: len(F.BY_ID[t][lang]))
    for which in ("win", "lose"):
        rep = reps[which]
        for tid in ("hf_brocade", "hf_scissor_dance", longest):
            card(rep, equip(rep, [tid, None, None, None, None]), lang, dims=dims)
            cv = cvs[-1]
            x0, y0, x1, y1 = cv.skin_tag["box"]
            right, _top, _bot = _meta_ink(cv)
            assert right > 0, (tid, which)
            assert x0 - right >= 6, (tid, which, lang, x0, right)
            assert y0 >= 6 and RS.HEAD["h"] - y1 >= 5, (tid, y0, y1)
            assert x1 == charts.S["wide"]["margin"][1]
            assert abs((y0 + y1) / 2 - cv.meta_cy) < .01                     # 和信息条同一中线
            assert (y1 - y0, cv.skin_tag["u"]) == (RS.TAG["h"], RS.TAG["u"])


LONG_CHAMPS = ["Nunu & Willump", "Aurelion Sol", "Miss Fortune", "Renata Glasc", "Twisted Fate"]


def test_capsule_never_cuts_champion_name(reps, monkeypatch):
    """英文卡、最长的英雄名 + 很长的本局称号：有没有胶囊，英雄那一层画出来的字完全一样（英雄名优先）；
    胶囊左缘离英雄 / 名字的墨迹 ≥ CAP_GAP，右缘不越过称号栏；称号放不下时折两行、末尾 …。"""
    rep = reps["win"]
    text0, cap0 = charts._Cv.text, RS.capsule
    drawn: dict = {}
    caps: list = []
    st = {"key": ""}

    def text(self, x, y, s, u, *a, **k):
        w = text0(self, x, y, s, u, *a, **k)
        drawn.setdefault(st["key"], []).append((round(x, 2), s, w))
        return w

    def cap(cv, lay, x, cys, lose, clip=None):
        caps.append((lay, x, cys))
        return cap0(cv, lay, x, cys, lose, clip)
    for tiers in (["T0"] * 5, ["T1"] * 5, ["T3"] * 5):
        fames = [next(t for t in F.IDS if TIER_OF[t] == tiers[0])] * 5
        rows0 = charts.rank_rows_from_report(rep, "mine", "en", fame=equip(rep, fames))
        drawn.clear()
        caps.clear()
        monkeypatch.setattr(charts._Cv, "text", text)
        monkeypatch.setattr(RS, "capsule", cap)
        for key, fame in (("plain", False), ("cap", True)):
            st["key"] = key
            rows = [dict(r, champion=LONG_CHAMPS[i], title="Damage Leader in a Very Long Victory",
                         fame=r["fame"] if fame else None) for i, r in enumerate(rows0)]
            charts.render_card(rows, charts.head_from_report(rep, "en"), "en", P.curve_of(rep), skin=False)
        monkeypatch.undo()

        def champ(s):
            return any(s.startswith(c[:4]) for c in LONG_CHAMPS)
        champs = {k: [s for _x, s, _w in v if champ(s)] for k, v in drawn.items()}
        assert champs["cap"] == champs["plain"] and len(champs["cap"]) == 5, (tiers, champs)
        ends = [x + w for x, s, w in drawn["cap"] if champ(s)]
        assert len(caps) == 5
        for (lay, x, cys), end in zip(caps, ends):
            assert x - lay["left"] >= end + charts.CAP_GAP - .01, (tiers, lay["lines"])
            assert len(lay["lines"]) == 2 and lay["lines"][-1].endswith("…")


def test_capsules_share_one_column(reps, monkeypatch):
    """同一张卡上所有胶囊的文字起点相同：某一行英雄名长到要让位时，整卡带胶囊的行一起右移（混档、混长短名）。"""
    rep = reps["win"]
    cap0 = RS.capsule
    xs: list = []

    def cap(cv, lay, x, cys, lose, clip=None):
        xs.append(x)
        return cap0(cv, lay, x, cys, lose, clip)
    monkeypatch.setattr(RS, "capsule", cap)
    pick = {t: next(f for f in F.IDS if TIER_OF[f] == t) for t in ("T0", "T1", "T2", "T3")}
    for lang, champs in (("en", ["Nunu & Willump", "Ahri", "Aurelion Sol", "Zed", "Lux"]),
                         ("zh", ["努努和威朗普", "阿狸", "奥瑞利安·索尔", "劫", "拉克丝"])):
        fames = [pick[t] for t in ("T0", "T3", "T1", "T2", "T3")]
        rows0 = charts.rank_rows_from_report(rep, "mine", lang, fame=equip(rep, fames))
        rows = [dict(r, champion=champs[i]) for i, r in enumerate(rows0)]
        xs.clear()
        charts.render_card(rows, charts.head_from_report(rep, lang), lang, P.curve_of(rep), skin=False)
        assert len(xs) == 5 and max(xs) - min(xs) < .01, (lang, xs)


def test_glow_stays_inside_clip():
    """宗师外辉裁在 clip 里（本行、短评之上），clip 外一个像素都不动；钻石 / 宗师不叠内细线，只有宗师有外辉。"""
    t0 = next(t for t in F.IDS if TIER_OF[t] == "T0")
    cv = charts._Cv(200, 90, "surface3")
    lay = RS.layout(cv, t0, "三项登顶", 13, 120, False)
    before = cv.img.copy()
    RS.capsule(cv, lay, 60, [40], False, clip=(28, 52))
    k = cv.k
    for box in ((0, 0, cv.img.width, round(28 * k)), (0, round(52 * k), cv.img.width, cv.img.height)):
        assert cv.img.crop(box).tobytes() == before.crop(box).tobytes()
    assert RS.GLOW_TIERS == ("T0",) and "T1" not in RS.HAIR_TIERS and "T0" not in RS.HAIR_TIERS
    assert "tab" not in RS.SHAPE["T0"]


TWO_LINE_AIR = .10                                  # 两行胶囊字墨到内边的最小气口（× 原字号）


def test_two_line_capsule_clears_comment(reps):
    """两行胶囊（三层行）：下沿压到 half2，离短评那一行的字顶留得出空；英文降部不压到胶囊边。"""
    rep = reps["win"]
    caps = []
    cap0 = RS.capsule

    def cap(cv, lay, x, cys, lose, clip=None):
        caps.append((cv, lay, cys, clip))
        return cap0(cv, lay, x, cys, lose, clip)
    RS.capsule = cap
    try:
        card(rep, equip(rep, ["hf_pin", "hf_embroider", None, "hf_runway", None]), "en")
    finally:
        RS.capsule = cap0
    two = [(cv, lay, cys, clip) for cv, lay, cys, clip in caps if len(lay["lines"]) == 2]
    assert two
    for cv, lay, cys, clip in two:
        bot = cys[-1] + lay["down"]
        assert bot <= clip[1] - 1, (lay["lines"], bot, clip)
        u0 = lay["u0"]
        need = RS._ink(cv, lay["face"], lay["lines"][-1], lay["u"])[1] + RS.CAP["bw_min"]
        assert lay["down"] >= min(need, u0 * RS.CAP["half2_max"])
        assert u0 * RS.CAP["half2"] <= lay["down"] <= u0 * RS.CAP["half2_max"]
        # 两行字小一号（PM 12-27：英文两行贴边）：首行字顶 / 末行字底离胶囊内边、字左右离胶囊边都要有气口
        bw = max(RS.CAP["bw_min"], u0 * RS.CAP["bw"])
        top = lay["up"] - bw + RS._ink(cv, lay["face"], lay["lines"][0], lay["u"])[0]
        bot_ = lay["down"] - bw - RS._ink(cv, lay["face"], lay["lines"][-1], lay["u"])[1]
        assert lay["u"] == u0 * RS.CAP["u2"]
        assert min(top, bot_) >= TWO_LINE_AIR * u0, (lay["lines"], top / u0, bot_ / u0)


# ================================================================ 第 3 轮（PM 打回）：档位门槛、家族布纹
def test_canvas_goes_to_team_first_platinum_and_up():
    """画布归属：本队第一名（行顺序里第一个计分的自家行），称号 ≥ 铂金才换皮；第一名是黑铁 / 没装备 → None，不往下传。"""
    def rows(*fames, me=1):
        return [{"mine": True, "scored": True, "me": i == me, **({"fame": f} if f else {})} for i, f in enumerate(fames)]
    t3, t2, t1 = (next(t for t in F.IDS if TIER_OF[t] == x) for x in ("T3", "T2", "T1"))
    assert RS.skin_for(rows(t2, t3)).tid == t2                      # 第一名铂金（不是我）→ 他的皮
    assert RS.skin_for(rows(t1, None)).tid == t1
    assert RS.skin_for(rows(t3, t2)) is None                        # 第一名黑铁：不传给第二名（我）
    assert RS.skin_for(rows(None, t2)) is None                      # 第一名没装备：同上
    unscored = rows(t2, t3)
    unscored[0]["scored"] = False
    assert RS.skin_for(unscored) is None                            # 第一个计分的人才算第一名
    foe = rows(t2, t2)
    foe[0]["mine"] = False                                          # 斗魂全场行：别队的人不算
    assert RS.skin_for(foe).tid == t2
    with pytest.raises(ValueError):
        RS.Skin(t3)


@pytest.mark.parametrize("dims", [False, True], ids=["local", "dims"])
@pytest.mark.parametrize("which", ["win", "lose"])
def test_iron_first_is_default_card_plus_capsules(reps, monkeypatch, which, dims):
    """第一名装备黑铁（第二名 / 我装备铂金）：不换皮。全彩导出图和没人装备称号的卡逐像素比，只有胶囊框里不一样。"""
    rep = reps[which]
    me = next(i for i, p in enumerate(P.squad(rep)) if p.me)
    fames = ["hf_thimble", "hf_scissor_dance", None, None, None]
    if me > 1:
        fames[me] = "hf_quilt_wall"
    cvs, boxes = [], []
    mark0, cap0 = charts._result_mark, RS.capsule

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)

    def cap(cv, lay, x, cys, lose, clip=None):
        boxes.append(RS.bounds(lay, x, cys))
        return cap0(cv, lay, x, cys, lose, clip)
    monkeypatch.setattr(charts, "_result_mark", mark)
    monkeypatch.setattr(RS, "capsule", cap)
    _png, rows = card(rep, equip(rep, fames), dims=dims)
    assert RS.skin_for(rows) is None and not hasattr(cvs[-1], "skin") and len(boxes) >= 2
    a = cvs[-1].out.convert("RGB")
    card(rep, None, dims=dims)
    b = cvs[-1].out.convert("RGB")
    assert a.size == b.size
    k = charts.SCALE
    from PIL import ImageChops, ImageDraw
    diff = ImageChops.difference(a, b).convert("L")
    d = ImageDraw.Draw(diff)
    for x0, y0, x1, y1 in boxes:                                    # 胶囊框（含外辉留边）+ Lanczos 拖尾 1u
        d.rectangle([(x0 - 1) * k, (y0 - 1) * k, (x1 + 1) * k, (y1 + 1) * k], fill=0)
    assert diff.getbbox() is None, diff.getbbox()


def test_cloth_every_family():
    """十个家族各有一种布纹：遮罩不空、两两不同、按家族缓存（第二次拿到同一个对象）；高光色对 --muted 仍远离（信息条
    下面是挖空的平涂底，但布纹高光本身也不能亮到和字抢）。"""
    seen = {}
    for fam in V.FAMILIES:
        assert fam in RS.CLOTH and fam in RS.WEAVES
        hi, lo = RS.cloth_masks(fam, 120, RS.HEAD["h"], 6)
        assert RS.cloth_masks(fam, 120, RS.HEAD["h"], 6)[0] is hi
        assert hi.getbbox() and lo.getbbox(), fam
        seen[fam] = hi.tobytes() + lo.tobytes()
    assert len(set(seen.values())) == len(V.FAMILIES)
    muted = charts._rgb(charts.S["muted"])
    for tid in V.TITLES:
        if TIER_OF[tid] in RS.SKIN_TIERS:
            for lose in (False, True):
                c = RS.cloth_colors(tid, lose)
                assert V.contrast(muted, c["hi"]) >= 3.5, (tid, lose)


@pytest.mark.parametrize("dims", [False, True], ids=["local", "dims"])
def test_cloth_knocked_out_around_text(reps, monkeypatch, dims):
    """布纹按字形挖空：信息条的字周围（外扩 CLOTH_HALO 以内）都是平涂页眉布，没有纱线。"""
    rep = reps["win"]
    cvs = []
    mark0 = charts._result_mark

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(charts, "_result_mark", mark)
    weave0 = RS._weave
    before = {}

    def weave(cv, tid, lose):
        before["img"] = cv.img.copy()
        weave0(cv, tid, lose)
        before["after"] = cv.img.copy()
    monkeypatch.setattr(RS, "_weave", weave)
    card(rep, equip(rep, ["hf_scissor_dance", None, None, None, None]), dims=dims)
    cv = cvs[-1]
    a, b = before["img"].convert("RGB"), before["after"].convert("RGB")
    band = cv.skin["band"]
    k = cv.k
    from PIL import Image, ImageChops
    used = ImageChops.difference(a, Image.new("RGB", a.size, band)).convert("L").point(lambda v: 255 if v else 0)
    changed = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v else 0)
    head = (0, 0, a.width, round(RS.HEAD["h"] * k))
    assert ImageChops.multiply(used, changed).crop(head).getbbox() is None       # 字的像素一个都没被织
    assert changed.crop(head).getbbox() is not None                              # 别处织了


# ================================================================ 2026-12-19 方案乙：皮肤跟着新行高（维度条把每行加高）
@pytest.mark.parametrize("which", ["win", "lose", "arena"])
def test_dims_capsule_rollback_and_glow_stay_above_bars(reps, monkeypatch, which):
    """每行多了两列维度条以后：胶囊的回滚框（report_skin.bounds，含宗师外辉留边）和外辉 clip 都还在本行的信息区里（名字 /
    称号 / 短评那几层），不压到维度条块；维度条块在评分缝线下面、本行框里。5 枚胶囊（四档混装）最坏情况。"""
    rep = reps[which]
    cvs, caps = [], []
    mark0, cap0 = charts._result_mark, RS.capsule

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)

    def cap(cv, lay, x, cys, lose, clip=None):
        caps.append((RS.bounds(lay, x, cys), clip))
        return cap0(cv, lay, x, cys, lose, clip)
    monkeypatch.setattr(charts, "_result_mark", mark)
    monkeypatch.setattr(RS, "capsule", cap)
    t = {x: next(f for f in F.IDS if TIER_OF[f] == x) for x in ("T0", "T1", "T2", "T3")}
    card(rep, equip(rep, [t["T0"], t["T1"], t["T2"], t["T3"], t["T0"]]), dims=True)
    slots = [s for s in cvs[-1].row_slots if s["dims"]]
    assert caps and len(slots) == len([r for r in slots if r["row"]["mine"]])
    for (x0, y0, x1, y1), clip in caps:
        row = next(s for s in slots if s["info"][0] - .01 <= (y0 + y1) / 2 <= s["info"][1])
        dx0, dy0, dx1, dy1 = row["dims"]
        assert y1 <= dy0 and clip[1] <= dy0, (y1, clip, dy0)                     # 回滚框 / 外辉都在维度条上面
        assert clip[0] >= row["box"][1] and row["info"][1] <= dy0                 # 外辉也没有越到上一行
        assert row["box"][1] <= dy0 < dy1 <= row["box"][3]


def test_dims_row_slots_for_row_decoration(reps):
    """行装饰位（钻石 / 宗师「自己那一行」，③ 期用）：每个自家行都量好了——整行框、信息区、名字墨迹右缘、维度条块、
    7 维时右列空出来的一格。行框首尾相接不重叠；画布主人（owner_row = 本队第一个计分的行）是第一格；名字后面到称号栏之间留着空。"""
    for which in ("win", "lose"):
        rep = reps[which]
        rows = charts.rank_rows_from_report(rep, "mine", "zh")
        cv, w, h, _cut = charts._card_wide(rows, charts.head_from_report(rep, "zh"), "zh", P.curve_of(rep), skin=False, dims=True)
        slots = cv.row_slots
        assert [s["row"]["name"] for s in slots] == [r["name"] for r in rows]
        assert slots[0]["row"]["name"] == RS.owner_row(rows)["name"]
        for a, b in zip(slots, slots[1:]):
            assert a["box"][3] <= b["box"][1]
        for s in slots:
            x0, y0, x1, y1 = s["box"]
            assert y1 <= h and s["info"][1] <= s["dims"][1] and s["dims"][3] <= y1
            assert s["name_end"] < charts._geo_wide(14, 304, False)["title_x"]
            assert s["spare"] is None                                          # 峡谷 8 维：没有空格
    # 大乱斗 7 维：右列最后一格空着（4 + 3），在维度条块里、不和任何一条重叠
    head = dict(charts.head_from_report(reps["win"], "zh"), axes=[a for a in charts.head_from_report(reps["win"], "zh")["axes"] if a != "map"])
    rows = charts.rank_rows_from_report(reps["win"], "mine", "zh")
    cv, *_ = charts._card_wide(rows, head, "zh", None, skin=False, dims=True)
    for s in cv.row_slots:
        sx0, sy0, sx1, sy1 = s["spare"]
        dx0, dy0, dx1, dy1 = s["dims"]
        assert dx0 < sx0 < sx1 <= dx1 and dy0 < sy0 < sy1 <= dy1 + .01


def test_dims_skin_gif_under_limit(reps):
    """铂金皮 + 5 枚胶囊（最坏情况）的 Discord 整卡 GIF 仍在 1 MB 内、没有退回静态图；第 0 帧 = 静态 PNG（调色板误差内）。"""
    rep = reps["win"]
    t = {x: next(f for f in F.IDS if TIER_OF[f] == x) for x in ("T0", "T1", "T2", "T3")}
    info: dict = {}
    rows = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, [t["T2"], t["T0"], t["T1"], t["T3"], t["T0"]]))
    png = charts.render_card(rows, charts.head_from_report(rep, "zh"), "zh", P.curve_of(rep), "wide", info, motion="gif",
                             skin=RS.skin_for(rows), **DIMS)
    assert RS.skin_for(rows) is not None
    assert png and info["motion"] and len(info["motion"]) <= P.IMG_MAX, info.get("gif")
    a = Image.open(io.BytesIO(info["motion"])).convert("RGB")
    b = Image.open(io.BytesIO(png)).convert("RGBA")
    from PIL import ImageChops
    assert a.size == b.size
    d = ImageChops.difference(a, b.convert("RGB")).convert("L")
    d = ImageChops.multiply(d, b.getchannel("A").point(lambda v: 255 if v > 250 else 0))     # 外框剪口（透明）不比
    assert d.getextrema()[1] <= 90                                       # 255 色量化误差（和现网字标 GIF 同量级）


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_dims_capsule_clears_left_info_by_6u(reps, monkeypatch, lang):
    """维度条版（Discord 横版整卡）：胶囊左缘（含尖头）离同一行名字 / 「英雄 · 分路」墨迹 ≥ 6u（CAP_GAP_DIMS）；
    reviewer 1219：英文第 1 行「Nunu & Will… · Sup」贴住胶囊。四档混装、最长英雄名、长称号。"""
    rep = reps["win"]
    text0, cap0 = charts._Cv.text, RS.capsule
    drawn, caps = [], []

    def text(self, x, y, s, u, *a, **k):
        w = text0(self, x, y, s, u, *a, **k)
        drawn.append((x, y, s, w))
        return w

    def cap(cv, lay, x, cys, lose, clip=None):
        caps.append((lay, x, cys))
        return cap0(cv, lay, x, cys, lose, clip)
    monkeypatch.setattr(charts._Cv, "text", text)
    monkeypatch.setattr(RS, "capsule", cap)
    fams = [next(t for t in F.IDS if TIER_OF[t] == x) for x in ("T2", "T0", "T1", "T3", "T0")]
    rows0 = charts.rank_rows_from_report(rep, "mine", lang, fame=equip(rep, fams))
    rows = [dict(r, champion=LONG_CHAMPS[i]) for i, r in enumerate(rows0)]
    charts.render_card(rows, charts.head_from_report(rep, lang), lang, P.curve_of(rep), "wide", {}, skin=RS.skin_for(rows), **DIMS)
    nx = charts._geo_wide(*charts.S["wide"]["margin"], False)["name_x"]
    assert len(caps) == 5 and charts.CAP_GAP_DIMS >= 6
    for lay, x, cys in caps:
        mid = (cys[0] + cys[-1]) / 2
        ink = [tx + w for tx, ty, s, w in drawn if abs(tx - nx) < .01 and abs(ty - mid) < 14]
        assert len(ink) == 2, (lay["lines"], ink)                            # 名字 + 英雄 · 分路
        assert x - lay["left"] - max(ink) >= charts.CAP_GAP_DIMS - .01, (lang, lay["lines"], x - lay["left"] - max(ink))
