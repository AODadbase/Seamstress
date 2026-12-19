"""报告反馈 1218 · 方案乙 第 2 个 PR：Discord 竖版整卡的维度条 + 雷达；本机小窗排名整卡（维度条、保留「我」、去结果字标、
主题底色 gwen / 墨白）；出卡提速（雷达状态帧缓存、PNG 编码和 GIF 并行、走势图并行）——发出去的内容不变。

只用 Pillow。对局夹具同 test_report_dims。耗时只打印，不做硬断言。"""
from __future__ import annotations

import base64
import io
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from seamstress import charts as C, overlay as O, postgame as P  # noqa: E402
from tests.test_report_dims import mode, rift, rows_of, curve_of  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402


@pytest.fixture(scope="module")
def reps():
    return {"win": rift(3, True), "lose": rift(5, False), "aram": mode(7, "ARAM"), "arena": mode(3, "CHERRY")}


def tall(rep, lang="zh", motion="", **kw):
    info: dict = {}
    png = C.render_card(rows_of(rep, lang), C.head_from_report(rep, lang), lang, curve_of(rep), "tall", info, motion=motion,
                        **dict({"dims": True, "me_mark": False}, **kw))
    return png, info


def tall_cv(rep, lang="zh", team=True):
    return C._card_tall([dict(r, me=False) for r in rows_of(rep, lang)] if team else rows_of(rep, lang),
                        C.head_from_report(rep, lang), lang, curve_of(rep), team=team, dims=True)


def spy_texts(monkeypatch):
    got = []
    t0 = C._Cv.text

    def text(self, x, y, s, u, fill, *a, **k):
        got.append(str(s))
        return t0(self, x, y, s, u, fill, *a, **k)
    monkeypatch.setattr(C._Cv, "text", text)
    return got


# ---------------------------------------------------------------- 竖版
@pytest.mark.parametrize("key", ["win", "aram", "arena"])
def test_tall_dims_two_columns_and_radar_placement(reps, key):
    rep = reps[key]
    cv, w, h, _cut = tall_cv(rep)
    slots = [s for s in cv.row_slots if s["dims"]]
    scored = [r for r in rows_of(rep) if r["mine"] and r["scored"]]
    assert len(slots) == len(scored) >= 2
    n = len(C.head_from_report(rep, "zh")["axes"])
    D = S = C.S["card"]["dims"]
    for s in slots:
        x0, y0, x1, y1 = s["dims"]
        assert x1 - x0 == D["w"] and abs((y1 - y0) - D["pitch"] * ((n + 1) // 2)) < 1e-6
        assert (s["spare"] is not None) == bool(n % 2)
    if key == "arena":
        assert getattr(cv, "radar", None) is None                      # 斗魂不画雷达（同横版）
    else:
        bx0, by0, bx1, by1 = cv.radar["box"]
        assert by0 > max(s["box"][3] for s in cv.row_slots)            # 雷达在排名（峡谷：和曲线）下面
        assert cv.radar["geo"]["legend"] == "col"
    assert h <= S["max_h"]


def test_tall_discord_rules(reps, monkeypatch):
    got = spy_texts(monkeypatch)
    for rep in reps.values():
        tall(rep)
    assert "我" not in got and "我方" not in "".join(got)
    # 斗魂两人队不上金、我方块竖条中性银
    cv, *_ = tall_cv(reps["arena"])
    gold = C._rgb(C.S["gold"])
    img = cv.img.convert("RGB")
    k = cv.k
    for s in cv.row_slots:
        x0, y0, x1, y1 = s["dims"]
        crop = img.crop((round(x0 * k), round(y0 * k), round(x1 * k), round(y1 * k)))
        assert gold not in [c for _n, c in crop.getcolors(1 << 22)]
    bar = img.getpixel((round(4.5 * k), round((cv.row_slots[0]["box"][1] + 10) * k)))
    assert bar == C._rgb(C.S["silver"])


def test_tall_unscored_row_has_no_dims(reps):
    rep = reps["win"]
    rows = [dict(r, me=False) for r in rows_of(rep)]
    rows[-1] = dict(rows[-1], scored=False)
    cv, *_ = C._card_tall(rows, C.head_from_report(rep, "zh"), "zh", curve_of(rep), team=True, dims=True)
    assert cv.row_slots[-1]["dims"] is None and all(s["dims"] for s in cv.row_slots[:-1])


@pytest.mark.parametrize("key,lang", [("win", "zh"), ("win", "en"), ("lose", "zh"), ("aram", "en"), ("arena", "zh")])
def test_tall_gif_fits_default_tier(reps, key, lang):
    """竖版 GIF ≤ 1 MB，默认档（不减帧）：带雷达的竖版默认 ×2 导出（SPIN["fallback_tall"]），斗魂（无雷达）×3。"""
    png, info = tall(reps[key], lang, motion="gif")
    g = info["gif"]
    assert info["motion"] and len(info["motion"]) <= P.IMG_MAX and g["plan"] == 0 and g["encodes"] == 1
    assert g["scale"] == (3 if key == "arena" else 2)
    print(f"tall {key} {lang}: png {len(png)} gif {len(info['motion'])} ({len(info['motion']) / P.IMG_MAX:.0%}) frames {g['frames']}")


def test_bundle_tall_has_dims(reps):
    pk = P.card_bundle(reps["win"], "zh", {"discord_card_layout": "tall"}, comments=False)
    assert pk["layout"] == "tall" and pk["card"] and pk["motion"]
    assert pk["info"]["h"] > C.S["card"]["max_h"]                     # 带维度条（旧竖版上限 720u）


# ---------------------------------------------------------------- 本机小窗
def _png(uri):
    return Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("RGB")


@pytest.mark.parametrize("theme,face", [("gwen", "#141D45"), ("ink", "#151618")])
def test_local_mini_theme_faces(reps, theme, face):
    rp = O.build_report(reps["win"], "zh", True, theme)
    assert rp["theme"] == theme
    want = C._rgb(face)
    for k in ("card", "radar", "trends"):
        im = _png(rp[k])
        px = max(im.getcolors(1 << 22))[1]                             # 最多的颜色 = 底色
        assert max(abs(a - b) for a, b in zip(px, want)) <= 2, (k, px)


def test_theme_setting_and_state(reps):
    assert O.theme_setting({}) == "gwen" and O.theme_setting({"ui_theme": "A"}) == "ink"
    assert O.theme_setting({"ui_theme": "ink"}) == "ink" and O.theme_setting({"ui_theme": "B"}) == "gwen"


def test_local_mini_keeps_me_has_dims_and_no_result_word(reps, monkeypatch):
    got = spy_texts(monkeypatch)
    calls = []
    m0 = C._result_mark
    monkeypatch.setattr(C, "_result_mark", lambda *a, **k: calls.append(1) or m0(*a, **k))
    rp = O.build_report(reps["win"], "zh", True, "ink")
    assert rp["card"] and not calls                                 # 小窗排名整卡不画「胜利」字标
    assert "我" in got and "KDA" in got                              # 保留「我」，带维度条
    assert rp["card_motion"] is None                                # 没有字标 → 没有扫光 webp
    # Discord 整卡照旧画字标
    P.card_bundle(reps["win"], "zh", {}, comments=False)
    assert calls


def test_nomark_header_is_compact(reps):
    rep = reps["win"]
    a = C._card_wide(rows_of(rep), C.head_from_report(rep, "zh"), "zh", curve_of(rep), skin=False, dims=True)
    b = C._card_wide(rows_of(rep), C.head_from_report(rep, "zh"), "zh", curve_of(rep), skin=False, dims=True, mark=False)
    assert getattr(a[0], "mark", None) and not getattr(b[0], "mark", None)
    assert b[2] == a[2] - (C.S["wide"]["body_y"] - C.S["wide"]["nomark"]["body_y"])


def test_theme_does_not_leak_across_threads():
    seen = {}
    inside = threading.Event()
    done = threading.Event()

    def other():
        inside.wait(5)
        seen["other"] = C.S["surface3"]
        done.set()
    th = threading.Thread(target=other)
    th.start()
    with C.use_theme("ink"):
        seen["in"] = C.S["surface3"]
        inside.set()
        done.wait(5)
    th.join()
    assert seen == {"in": "#151618", "other": "#141D45"} and C.S["surface3"] == "#141D45"


# ---------------------------------------------------------------- 提速：内容不变 + 缓存
def test_deferred_png_and_gif_same_bytes(reps):
    """PNG 编码和 GIF 并行之后，静态 PNG 与不出动图时逐字节相同；缓存命中出的 GIF 与冷算逐字节相同。"""
    rep = reps["win"]
    rows, head, curve = rows_of(rep), C.head_from_report(rep, "zh"), curve_of(rep)
    plain = C.render_card(rows, head, "zh", curve, "wide", {}, dims=True, me_mark=False)
    C.radar_cache_clear()
    i1: dict = {}
    p1 = C.render_card(rows, head, "zh", curve, "wide", i1, motion="gif", dims=True, me_mark=False)
    i2: dict = {}
    p2 = C.render_card(rows, head, "zh", curve, "wide", i2, motion="gif", dims=True, me_mark=False)
    assert plain == p1 == p2 and i1["motion"] == i2["motion"]


def test_radar_cache_hits_on_edit_and_invalidates(reps, monkeypatch):
    rep = reps["win"]
    C.radar_cache_clear()
    s0 = dict(C.RADAR_STATS)
    t = time.perf_counter()
    a = P.card_bundle(rep, "zh", {}, comments=False)                 # 首发：无短评
    t1 = time.perf_counter() - t
    s1 = dict(C.RADAR_STATS)
    t = time.perf_counter()
    b = P.card_bundle(rep, "zh", {})                                  # 短评到了：编辑
    t2 = time.perf_counter() - t
    s2 = dict(C.RADAR_STATS)
    print(f"card_bundle 首发 {t1:.2f} s，编辑 {t2:.2f} s")
    assert a["info"]["rev"] == "base" and b["info"]["rev"] == "cm" and a["motion"] != b["motion"]
    assert s1["miss"] - s0["miss"] > 0 and s1["hit"] == s0["hit"]
    assert s2["miss"] == s1["miss"] and s2["hit"] - s1["hit"] == s1["miss"] - s0["miss"]
    # 键：换一个维度值 / 换主题 → 不同的键（不会拿到旧图）
    rows = rows_of(rep)
    ax = C.head_from_report(rep, "zh")["axes"][0]

    def key(rs):
        cv = type("cv", (), {})()
        cv.radar = {"box": (0, 0, 10, 10), "geo": {"cx": 1, "cy": 1, "lx": 1, "ly": 1}, "rows": rs, "axes": [ax], "lang": "zh"}
        return C.radar_cache_key(cv, 3)
    rows2 = [dict(r) for r in rows]
    rows2[0] = dict(rows2[0], six=dict(rows2[0]["six"], **{ax: float(rows2[0]["six"][ax]) + 0.5}))
    assert key(rows) == key([dict(r) for r in rows]) and key(rows2) != key(rows)
    with C.use_theme("ink"):
        k_ink = key(rows)
    assert k_ink != key(rows)
    # 过期：TTL 0 → 编辑也全部重画
    monkeypatch.setattr(C, "RADAR_CACHE_TTL", -1.0)
    s3 = dict(C.RADAR_STATS)
    P.card_bundle(rep, "zh", {})
    assert C.RADAR_STATS["hit"] == s3["hit"]


def test_bundle_same_content_as_serial(reps, monkeypatch):
    """走势图并行画：结果和串行一样（同一个字节）。"""
    rep = reps["win"]
    a = P.card_bundle(rep, "zh", {}, comments=False)

    class Serial:
        def __init__(self, target, **kw):
            self.t = target

        def start(self):
            self.t()

        def join(self, *a):
            pass
    monkeypatch.setattr(P.threading, "Thread", Serial)
    b = P.card_bundle(rep, "zh", {}, comments=False)
    assert a["trends"] == b["trends"] and a["card"] == b["card"] and a["motion"] == b["motion"]


def test_gif_palette_sheet_dedups_radar_states(reps, monkeypatch):
    """reviewer 1219 · GIF 调色板采样去重：采样图 = 整卡 + 每个不同的雷达状态各一次 + 扫光 4 × 3，首尾相接、不补黑
    （原来每个计划帧都把它的状态贴一遍、窄块右边补黑，1650 × 43,000）。第 0 帧误差测试见 test_report_dims。"""
    rep = reps["win"]
    got = {}
    p0 = C._palette_sheet

    def spy(rgb, plan, rd, mk, state, emph_of, skey, swept):
        sh = p0(rgb, plan, rd, mk, state, emph_of, skey, swept)
        uniq = {skey(emph_of(e)) for e, _t, _d in plan if e is not None}
        got.update(sheet=sh.size, w=rgb.width, px=rgb.width * rgb.height, n=len(uniq), plan=len([e for e, *_x in plan if e]),
                   state=state(emph_of(next(e for e, *_x in plan if e is not None))).size)
        return sh
    monkeypatch.setattr(C, "_palette_sheet", spy)
    C.radar_cache_clear()
    render = C.render_card(rows_of(rep), C.head_from_report(rep, "zh"), "zh", curve_of(rep), "wide", {}, motion="gif",
                           dims=True, me_mark=False)
    assert render and got["plan"] > got["n"] >= 5
    sw, sh = got["state"]
    expect = got["px"] + got["n"] * sw * sh                          # 扫光块另算：上限按 12 块整卡宽估
    assert got["sheet"][0] == got["w"] and got["sheet"][0] * got["sheet"][1] < expect + 12 * got["w"] * 200 + got["w"]
