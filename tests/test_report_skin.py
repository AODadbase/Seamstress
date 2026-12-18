"""名人堂分层战报 ② 期：称号三色 token、黑铁 / 铂金整卡皮肤（页眉布 + 织唛 + 铂金细边）、四档胶囊、按次传皮肤。

只用 Pillow（CI 不装 numpy）。对局夹具和 pilot-t3 / pilot-t2 一样：r210_sim seed 3 胜、seed 5 负；斗魂用 ws3_games。"""
from __future__ import annotations

import io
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


def card(rep, fame: dict | None, lang: str = "zh", layout: str = "wide", info: dict | None = None):
    scope = "all" if rep.mode == "CHERRY" else "mine"
    rows = charts.rank_rows_from_report(rep, scope, lang, fame=fame)
    png = charts.render_card(rows, charts.head_from_report(rep, lang), lang, None if rep.mode == "CHERRY" else P.curve_of(rep),
                             layout, info if info is not None else {}, skin=RS.skin_for(rows))
    return png, rows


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
def test_no_title_is_byte_identical(reps, which):
    """没人装备称号（rep.fame 空）/ 只有路人的 pid / 不认识的称号：整卡和旧调用（不传 fame、不传 skin）逐字节相同；动图也一样。"""
    rep = reps[which]
    scope = "all" if rep.mode == "CHERRY" else "mine"
    head = charts.head_from_report(rep, "zh")
    curve = None if rep.mode == "CHERRY" else P.curve_of(rep)
    ia: dict = {}
    base = charts.render_card(charts.rank_rows_from_report(rep, scope, "zh"), head, "zh", curve, "wide", ia, motion="gif")
    assert base
    foe = next(p for p in rep.players if p not in P.squad(rep))
    for fame in ({}, {bets.default_pid_of(foe): "hf_spark"}, equip(rep, ["hf_not_a_title"])):
        ib: dict = {}
        rows = charts.rank_rows_from_report(rep, scope, "zh", fame=fame)
        assert charts.render_card(rows, head, "zh", curve, "wide", ib, motion="gif", skin=RS.skin_for(rows)) == base
        assert ib["motion"] == ia["motion"]
    rep.fame = {}
    assert P.card_bundle(rep, "zh", {})["card"] == base


def test_tall_layout_has_no_skin(reps):
    """竖版不换皮、也不画胶囊（换皮只做横版）。"""
    rep = reps["win"]
    plain, _ = card(rep, None, layout="tall")
    skinned, rows = card(rep, equip(rep, ["hf_spark", "hf_thimble", "hf_couture", None, "hf_fleece"]), layout="tall")
    assert RS.skin_for(rows) is not None and skinned == plain


# ================================================================ 皮肤只在页眉 / 外框，不压任何选手行
def test_decoration_stays_in_header_and_frame(reps, monkeypatch):
    """同一份行数据（不带胶囊）：有皮 vs 无皮的全彩导出图（调色板之前），差别只在页眉区（y < 47u）、外框 1.5u 细边和右上织唛里。"""
    rep = reps["win"]
    rows = charts.rank_rows_from_report(rep, "mine", "zh")
    head, curve = charts.head_from_report(rep, "zh"), P.curve_of(rep)
    cvs = []
    mark0 = charts._result_mark

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(charts, "_result_mark", mark)
    for tid in ("hf_thimble", "hf_scissor_dance"):
        charts.render_card(rows, head, "zh", curve, skin=None)
        charts.render_card(rows, head, "zh", curve, skin=RS.Skin(tid))
        a, b = cvs[-2].out, cvs[-1].out
        k = charts.SCALE
        edge = round(3 * k) if TIER_OF[tid] in RS.METAL_TIERS else 0       # 细边 1.5u + 缩放（Lanczos）的拖尾
        box = (edge, round((RS.HEAD["h"] + RS.HEAD["seam"] + 1) * k), a.width - edge, a.height - edge)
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
    """105 个称号 × 胜 / 负：都能出卡、PNG ≤ 1MB；5 行全带胶囊（「我」= 这个称号，其他行每档一个）；
    胶囊字实测 ≥ 4.5、字标右缘 ≥ 4.5、织唛字 ≥ 4.5。记录平均每张比无皮多花的时间。"""
    seen, cvs = [], []
    cap0, mark0 = RS.capsule, charts._result_mark

    def cap(cv, lay, x, cys, lose):
        c = cap0(cv, lay, x, cys, lose)
        seen.append((lay["tid"], bool(lay["face"]), c))
        return c

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(RS, "capsule", cap)
    monkeypatch.setattr(charts, "_result_mark", mark)
    spent, base = [], []
    for which in ("win", "lose"):
        rep = reps[which]
        me = next(i for i, p in enumerate(P.squad(rep)) if p.me)
        t0 = time.perf_counter()
        for _ in range(3):
            assert card(rep, None)[0]
        base.append((time.perf_counter() - t0) / 3)
        for i, tid in enumerate(V.TITLES):
            fames = [ONE_OF_EACH[(i + j) % 4] for j in range(5)]
            fames[me] = tid
            seen.clear()
            t0 = time.perf_counter()
            png, _rows = card(rep, equip(rep, fames))
            spent.append((which, time.perf_counter() - t0))
            assert png and len(png) <= charts.MAX_BYTES, (tid, which)
            assert len(seen) == 5 and all(c >= RS.NEED for _t, _m, c in seen), (tid, which, seen)
            assert any(m for _t, m, _c in seen) or RS.family_font(tid) is None, tid        # 「我」那一行用族字体
            cv = cvs[-1]
            assert _mark_edge(png, cv) >= RS.NEED, (tid, which)
            assert V.contrast(cv.skin_tag["ink"], cv.skin_tag["face"]) >= RS.NEED, tid
    avg = {w: statistics.mean(s for x, s in spent if x == w) for w in ("win", "lose")}
    over = statistics.mean((avg[w] - b) / b for w, b in zip(("win", "lose"), base))
    with capsys.disabled():
        print(f"\n[report_skin] 每张 无皮 {statistics.mean(base) * 1000:.0f} ms，有皮（5 枚胶囊）"
              f"{statistics.mean(avg.values()) * 1000:.0f} ms，多 {over:+.1%}")


# ================================================================ 并发：按次传皮肤，互不串皮
def test_concurrent_renders_do_not_mix_skins(reps):
    rep_a, rep_b = rift(3, True), rift(3, True)
    fa = equip(rep_a, [None, "hf_thimble", None, None, None])
    fb = equip(rep_b, [None, "hf_scissor_dance", None, None, None])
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
    """铂金细边沿剪口轮廓画在里面：左缘中段是冷银；黑铁没有这条边。"""
    rep = reps["win"]
    for tid, metal in (("hf_thimble", False), ("hf_scissor_dance", True), ("hf_couture", True)):
        png, _ = card(rep, equip(rep, [None, tid, None, None, None]))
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

    def cap(cv, lay, x, cys, lose):
        seen.append((lay["tid"], bool(lay["face"])))
        return cap0(cv, lay, x, cys, lose)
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


def test_hook_error_keeps_default_card(reps, monkeypatch):
    """皮肤或胶囊出错：整卡退回默认的样子（胶囊那一行退回纯文字），不丢卡。"""
    rep = reps["win"]
    rows = charts.rank_rows_from_report(rep, "mine", "zh")
    head, curve = charts.head_from_report(rep, "zh"), P.curve_of(rep)
    base = charts.render_card(rows, head, "zh", curve)

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(RS, "_tag", boom)
    monkeypatch.setattr(RS, "_mark_span", boom)
    assert charts.render_card(rows, head, "zh", curve, skin=RS.Skin("hf_scissor_dance")) == base
    monkeypatch.setattr(RS, "_paint", boom)
    fame_rows = charts.rank_rows_from_report(rep, "mine", "zh", fame=equip(rep, ["hf_spark"] * 5))
    assert charts.render_card(fame_rows, head, "zh", curve) == base
