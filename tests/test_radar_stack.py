"""雷达叠放（George 12-30）：静态卡和 Discord GIF 画同一张叠图——五个人都画，面积大的在下、小的在上；GIF 里雷达不再轮换。
只用 PIL，不用 numpy。"""
from __future__ import annotations

import io
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import hof_identity as H  # noqa: E402
from seamstress import charts as C  # noqa: E402
from seamstress.palette import _lin, de2000, lab  # noqa: E402

AXES = ["kda", "dmg", "tank", "farm", "support", "control", "map", "survive"]


def row(rank, six, scored=True, color="p1", ranks=None):
    return {"rank": rank, "scored": scored, "six": dict(zip(AXES, six)) if isinstance(six, (list, tuple)) else six,
            "ranks": ranks or {}, "color": color, "name": f"P{rank}", "champion": "C", "role": "MID"}


def lab8(c):
    return lab(tuple(_lin(v / 255) for v in c[:3]))


# ---------------------------------------------------------------- 次序：面积，不是总分
def test_order_is_by_polygon_area_not_rank():
    """名次 1 的人面积反而小（一维极高、其余低）：他画在上面。"""
    spike = row(1, [100, 0, 0, 0, 0, 0, 0, 0], color="p1")
    round_ = row(2, [50] * 8, color="p2")
    small = row(3, [20] * 8, color="p3")
    rows = [spike, round_, small]
    assert C.radar_area(spike, AXES) == 0.0                   # 一维尖刺：两边邻居都是 0 → 面积 0
    assert C.radar_order(rows, AXES) == [1, 2, 0]


def test_area_is_the_shoelace_area():
    full = row(1, [100] * 8)
    import math
    assert C.radar_area(full, AXES) == pytest.approx(0.5 * 8 * math.sin(2 * math.pi / 8))      # 单位正八边形
    half = row(1, [100, 0] * 4)
    assert C.radar_area(half, AXES) == 0.0


def test_equal_area_breaks_by_rank_then_row():
    a, b, c = row(2, [60] * 8, color="p1"), row(1, [60] * 8, color="p2"), row(1, [60] * 8, color="p3")
    rows = [a, b, c]                                           # 面积全相同：名次差的先画；并列第 1 → 行序号大的先画
    assert C.radar_order(rows, AXES) == [0, 2, 1]
    # 旋转同一个形状（面积相同、形状不同）也按名次
    d = row(3, [80, 40] * 4)
    e = row(4, [40, 80] * 4)
    assert C.radar_area(d, AXES) == pytest.approx(C.radar_area(e, AXES))
    assert C.radar_order([d, e], AXES) == [1, 0]


def test_unscored_na_and_all_zero():
    full = row(1, [70] * 8)
    na = row(2, [70] * 8, ranks={"kda": 0, "dmg": 0})          # 两维读不到（n/a）→ 那两维半径 0
    zero = row(3, [0] * 8)                                     # 计分了，但全零 → 面积 0，最后画（圆心一个点）
    off = row(4, [90] * 8, scored=False)                       # 没计分：不画
    rows = [full, na, zero, off]
    assert C._radar_q(na, AXES)[:2] == [0.0, 0.0]
    assert C.radar_area(na, AXES) < C.radar_area(full, AXES)
    assert C.radar_order(rows, AXES) == [0, 1, 2]


# ---------------------------------------------------------------- 画法：按次序叠，每个人都画
def _spy_stack(monkeypatch, rows):
    cv = C._Cv(220, 230, "surface3")
    calls = []
    real = C._Cv.glaze
    monkeypatch.setattr(C._Cv, "glaze", lambda self, p, col, a: (calls.append((col, a)), real(self, p, col, a))[1])
    geo = {"cx": 110, "cy": 90, "R": 62, "lx": 4, "ly": 180, "lw": 210, "roles": C.ROLE_ABBR["zh"]}
    C.radar_stack(cv, rows, AXES, geo, None, "zh")
    return cv, calls


def test_stack_draws_every_scored_player_in_area_order(monkeypatch):
    cols = ["p1", "p2", "p3", "p4", "p5"]
    rows = [row(i + 1, [20 + 15 * ((i * 3 + k) % 5) for k in range(8)], color=cols[i]) for i in range(5)]
    cv, calls = _spy_stack(monkeypatch, rows)
    want = [C._rgb(C.S[rows[i]["color"]]) for i in C.radar_order(rows, AXES)]
    assert [c for c, _a in calls] == want                      # 每层一次面，次序 = radar_order
    assert {a for _c, a in calls} == {C.RADAR_STACK["fill"]}   # 每层一样的面


def test_legend_chips_follow_card_ranking_and_are_all_lit(monkeypatch):
    cols = ["p3", "p1", "p5", "p2", "p4"]                      # 身份色和名次无关：色签按行（= 卡上的名次）排
    rows = [row(i + 1, [30 + 10 * i] * 8, color=cols[i]) for i in range(4)] + [row(5, [50] * 8, scored=False, color=cols[4])]
    cv, _ = _spy_stack(monkeypatch, rows)
    img = cv.img.convert("RGB")
    k = cv.k
    for i, r in enumerate(rows):
        x = 4 + i * 210 / 5 + 10
        got = img.getpixel((round(x * k), round(180 * k)))
        want = C._rgb(C.S[r["color"]]) if r["scored"] else C._mix(C._rgb(C.S[r["color"]]), 0.7, cv.face)
        assert de2000(lab8(got), lab8(want)) < 1.0, (i, got, want)


# ---------------------------------------------------------------- 整卡：静态图 = GIF 里每一帧的雷达
def _card(win=True):
    got = {}
    framed = C._framed

    def spy(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    C._framed = spy
    try:
        png, info, rows = H.render(H.rift(3, True) if win else H.rift(5, False), [None] * 5, "zh", "gif", True, "wide", None,
                                   dict(H.DIMS))
    finally:
        C._framed = framed
    info["radar_box"] = got["cv"].radar["box"]
    info["radar_co"] = getattr(got["cv"], "radar_co", None)
    return png, info, rows


@pytest.fixture(scope="module", params=[True, False], ids=["win", "lose"])
def win_card(request):
    return _card(request.param)


def test_gif_radar_never_moves_and_equals_the_png(win_card):
    from PIL import Image
    png, info, rows = win_card
    gif = info.get("motion")
    assert gif and info["gif"]["plan"] == 0
    im = Image.open(io.BytesIO(gif))
    static = Image.open(io.BytesIO(png)).convert("RGB")
    sc = static.width / C.WIDE_W
    box = None
    for i in range(im.n_frames):
        im.seek(i)
        fr = im.convert("RGB")
        if box is None:                                        # 雷达框（GIF 和 PNG 同尺寸）
            box = tuple(round(v * sc) for v in info["radar_box"])
            ref = fr
            assert de2000(lab8(_mean(fr.crop(box))), lab8(_mean(static.crop(box)))) < 1.0       # 帧 0 = 静态图
        assert fr.crop(box).tobytes() == ref.crop(box).tobytes(), i
    M = C.MARK                                                 # 一圈 = 字标扫光一遍 + 停留，没有五段轮换
    assert info["gif"]["loop_ms"] == M["lead_ms"] + M["frames"] * M["frame_ms"] + M["hold_ms"]


def test_gif_line_colours_keep_their_identity(win_card):
    """GIF 调色板：叠图五条线、五枚色签各自留得住（ΔE2000 ≤ 3 对 PNG；五条线两两 ≥ 10，不并色）。"""
    from PIL import Image
    png, info, rows = win_card
    static = Image.open(io.BytesIO(png)).convert("RGB")
    im = Image.open(io.BytesIO(info["motion"]))
    im.seek(0)
    fr = im.convert("RGB")
    mine = [r for r in rows if r["mine"]][:5]
    seen = {}
    for r in mine:
        want = C._rgb(C.S[r.get("color") or "p1"])
        pix = [(x, y) for x, y in _pixels_near(static, want, 2.0)]
        assert pix, r["color"]
        d = [de2000(lab8(static.getpixel(p)), lab8(fr.getpixel(p))) for p in pix[:400]]
        assert max(sorted(d)[: max(1, len(d) * 9 // 10)]) <= 3.0, (r["color"], max(d))
        seen[r["color"]] = want
    cs = list(seen.values())
    assert min(de2000(lab8(a), lab8(b)) for i, a in enumerate(cs) for b in cs[i + 1:]) >= 10


def _mean(im):
    cs = im.getcolors(1 << 22)
    n = sum(k for k, _c in cs)
    return tuple(sum(k * c[i] for k, c in cs) / n for i in range(3))


def _pixels_near(img, col, tol):
    L = lab8(col)
    small = img.crop((round(img.width * 0.58), 0, img.width, img.height))
    off = round(img.width * 0.58)
    out = []
    for n, c in small.getcolors(1 << 22) or []:
        if de2000(lab8(c), L) <= tol:
            out.append(c)
    pts = []
    want = set(out)
    W = small.width
    px = small.load()
    for y in range(small.height):
        for x in range(W):
            if px[x, y] in want:
                pts.append((off + x, y))
        if len(pts) >= 2000:
            break
    return pts


# ---------------------------------------------------------------- 开关（这一 PR 保留，下一 PR 删）
def test_spin_switch_restores_rotation(monkeypatch):
    monkeypatch.setattr(C, "RADAR_SPIN", True)
    png, info, rows = _card()
    n = sum(1 for r in rows if r["mine"] and r["scored"])
    assert info["gif"]["loop_ms"] == n * C.SPIN["seg"]


def test_sig_static_places_main_moment_after_the_sweep():
    class SG:
        main, gap, tail = True, 200, 300
    plan = C.spin_plan(0, 4, 0, C.MARK["frames"], True)
    out = C.sig_plan(plan, {"m": 4, "step": 100}, SG(), [])
    assert sum(d for _e, _t, d in out) == sum(d for _e, _t, d in plan)       # 一圈时长不变
    ks = [C._sig_key(t) for _e, t, _d in out]
    first = next(i for i, k in enumerate(ks) if k)
    assert all(t is None or C._sig_key(t) for _e, t, _d in out[first - 1:])  # 扫光都在瞬间之前
    assert [k[1] for k in ks if k] == [0.2, 0.4, 0.6, 0.8]
    assert all(e is None for e, _t, _d in out)


# ---------------------------------------------------------------- 重合（12-30 PM）：上下两层形状重合时，上层描边改虚线
SHAPE = [70, 60, 80, 50, 70, 60, 80, 50]


def _tie_rows():
    """1、2 名形状完全一样（面积相同 → 名次好的 1 号压在上面），3 号小一圈。"""
    return [row(1, SHAPE, color="p1"), row(2, SHAPE, color="p2"), row(3, [30] * 8, color="p3")]


def test_coincide_detects_only_near_duplicates():
    R = 62
    rows = _tie_rows()
    assert C.radar_order(rows, AXES) == [1, 0, 2]
    assert C.radar_coincide(rows, AXES, R) == {0: 1}          # 只处理上面那一层，指向它盖住的那一层
    # 阈值：平均每个顶点半径差（u）< t。一维差 d 个显示分 → 平均差 = R · (d/13) / 8
    t = C.RADAR_COINCIDE["t"]
    q0 = C._radar_q(rows[0], AXES)

    def with_gap(gap_u):                                       # 让 2 号整体往外扩 gap_u（平均差正好 gap_u）
        r2 = row(2, SHAPE, color="p2")
        r2["_q"] = [min(1.0, v + gap_u / R) for v in q0]
        return r2
    orig = C._radar_q
    try:
        C._radar_q = lambda r, axes: r["_q"] if "_q" in r else orig(r, axes)
        assert C.radar_coincide([rows[0], with_gap(t * 0.9), rows[2]], AXES, R) == {0: 1}
        assert C.radar_coincide([rows[0], with_gap(t * 1.1), rows[2]], AXES, R) == {}
    finally:
        C._radar_q = orig
    # 样张里正常卡最近的一对（输局 1 / 3 名）平均差 3.4u：差一维 +3 分的「几乎一样」只有 0.24u
    near = row(2, dict(zip(AXES, SHAPE)), color="p2")
    near["six"]["kda"] += 3
    assert C.radar_coincide([rows[0], near, rows[2]], AXES, R) == {0: 1}
    apart = [row(1, [70] * 8), row(2, [60] * 8, color="p2")]   # 差 10 分 ≈ 平均 6u：不处理
    assert C.radar_coincide(apart, AXES, R) == {}
    zeros = [row(1, [0] * 8), row(2, [0] * 8, color="p2")]     # 全零（圆心一个点）不参加
    assert C.radar_coincide(zeros, AXES, R) == {}
    three = [row(1, SHAPE), row(2, SHAPE, color="p2"), row(3, SHAPE, color="p3")]
    assert C.radar_coincide(three, AXES, R) == {1: 2, 0: 2}   # 三个一样：上面两层都指向最下面那层（距离相同取先画的）


def _line_spy(monkeypatch, rows):
    seg = []
    real = C._Cv.line
    monkeypatch.setattr(C._Cv, "line", lambda self, x1, y1, x2, y2, f, w=1.0, dash=None:
                        (seg.append((tuple(f[:3]), math.hypot(x2 - x1, y2 - y1), w)), real(self, x1, y1, x2, y2, f, w, dash))[1])
    cv, _ = _spy_stack(monkeypatch, rows)
    return cv, seg



def test_coincide_dashes_the_upper_layer_only(monkeypatch):
    rows = _tie_rows()
    cv, seg = _line_spy(monkeypatch, rows)
    on, off = C.RADAR_COINCIDE["dash"]
    up, lo = C._rgb(C.S["p1"]), C._rgb(C.S["p2"])
    s_up = [ln for c, ln, _w in seg if c == up]
    s_lo = [ln for c, ln, _w in seg if c == lo]
    assert len(s_lo) == 8                                      # 下层：八条整边
    assert len(s_up) > 16 and max(s_up) <= on + 1e-6           # 上层：一段段 ≤ 实段长
    q = C._radar_q(rows[0], AXES)
    ang = [-math.pi / 2 + i * 2 * math.pi / 8 for i in range(8)]
    P = [(62 * v * math.cos(a), 62 * v * math.sin(a)) for v, a in zip(q, ang)]
    per = sum(math.hypot(P[(k + 1) % 8][0] - P[k][0], P[(k + 1) % 8][1] - P[k][1]) for k in range(8))
    assert sum(s_up) == pytest.approx(per * on / (on + off), rel=0.08)     # 画了的约占 on / (on + off)
    assert cv.radar_co == {0: 1}


def _shared_edge_colours(cv, rows, scale=271 / 550):
    """把画布缩到 271 宽那一档（LANCZOS），沿 1 号那圈每条边 20%–80% 取样，数离 1 / 2 号身份色更近的像素。"""
    from PIL import Image
    img = cv.img.convert("RGB")
    k = cv.k
    sm = img.resize((round(img.width * scale / k), round(img.height * scale / k)), Image.LANCZOS)
    up, lo = lab8(C._rgb(C.S["p1"])), lab8(C._rgb(C.S["p2"]))
    q = C._radar_q(rows[0], AXES)
    ang = [-math.pi / 2 + i * 2 * math.pi / 8 for i in range(8)]
    P = [(110 + 62 * v * math.cos(a), 90 + 62 * v * math.sin(a)) for v, a in zip(q, ang)]
    seen = {}
    for e in range(8):
        (x1, y1), (x2, y2) = P[e], P[(e + 1) % 8]
        for s in range(20, 81, 2):
            x, y = x1 + (x2 - x1) * s / 100, y1 + (y2 - y1) * s / 100
            p = (int(x * scale), int(y * scale))
            seen[p] = sm.getpixel(p)
    n_up = n_lo = 0
    for c in seen.values():
        a, b = de2000(lab8(c), up), de2000(lab8(c), lo)
        n_up += a < b and a < 20
        n_lo += b < a and b < 20
    return n_up, n_lo, len(seen)


def test_coincide_lower_colour_shows_at_271(monkeypatch):
    rows = _tie_rows()
    cv, _ = _spy_stack(monkeypatch, rows)
    n_up, n_lo, n = _shared_edge_colours(cv, rows)
    assert n_lo >= 0.2 * n and n_up >= 0.2 * n, (n_up, n_lo, n)        # 两种颜色在同一圈上都看得见
    monkeypatch.setitem(C.RADAR_COINCIDE, "how", None)         # 对照：不处理时下层在 271 下几乎全被盖住
    cv0, _ = _spy_stack(monkeypatch, rows)
    _u, lo0, _n = _shared_edge_colours(cv0, rows)
    assert lo0 < 0.1 * n, lo0


def test_no_coincidence_is_pixel_identical_to_untreated(monkeypatch):
    cols = ["p1", "p2", "p3", "p4", "p5"]
    rows = [row(i + 1, [20 + 15 * ((i * 3 + k) % 5) for k in range(8)], color=cols[i]) for i in range(5)]
    assert C.radar_coincide(rows, AXES, 62) == {}
    a, _ = _spy_stack(monkeypatch, rows)
    monkeypatch.setitem(C.RADAR_COINCIDE, "how", None)
    b, _ = _spy_stack(monkeypatch, rows)
    assert a.img.tobytes() == b.img.tobytes()


def test_tie_card_gif_keeps_both_colours(monkeypatch):
    """整卡（峡谷胜，1、2 名形状一样）：GIF 雷达不动、帧 0 = PNG；虚线和下层两种颜色在 GIF 里 ΔE ≤ 3、两两 ≥ 10。"""
    from PIL import Image
    rr = C.rank_rows_from_report

    def tie(*a, **k):
        rows = rr(*a, **k)
        mine = [r for r in rows if r["mine"]]
        mine[1]["six"] = dict(mine[0]["six"])
        mine[1]["ranks"] = dict(mine[0].get("ranks") or {})
        return rows
    monkeypatch.setattr(C, "rank_rows_from_report", tie)
    png, info, rows = _card(True)
    monkeypatch.undo()
    assert info["radar_co"] == {0: 1}                         # 测到了：1 号（上层）盖住 2 号
    mine = [r for r in rows if r["mine"]]
    im = Image.open(io.BytesIO(info["motion"]))
    static = Image.open(io.BytesIO(png)).convert("RGB")
    box = tuple(round(v * static.width / C.WIDE_W) for v in info["radar_box"])
    ref = None
    for i in range(im.n_frames):
        im.seek(i)
        fr = im.convert("RGB").crop(box)
        if ref is None:
            ref, f0 = fr, im.convert("RGB")
            assert de2000(lab8(_mean(fr)), lab8(_mean(static.crop(box)))) < 1.0
        assert fr.tobytes() == ref.tobytes(), i
    cs = []
    for r in mine[:2]:                                         # 上层（虚线）和下层
        want = C._rgb(C.S[r["color"]])
        pix = _pixels_near(static, want, 2.0)
        assert pix, r["color"]
        d = sorted(de2000(lab8(static.getpixel(p)), lab8(f0.getpixel(p))) for p in pix[:400])
        assert d[len(d) * 9 // 10 - 1] <= 3.0, (r["color"], d[-1])
        cs.append(want)
    assert de2000(lab8(cs[0]), lab8(cs[1])) >= 10


# ---------------------------------------------------------------- 盲评修正（12-30）：n/a 维、最低分、图例并列、金圈门槛
def _draw_spy(monkeypatch, rows, hook=None):
    """画一张叠图，记下每一次 line（颜色, 两端, 宽, dash）、dot（颜色, 圆心, 半径）、glaze（颜色, 顶点）、text（字）。"""
    rec = {"line": [], "dot": [], "glaze": [], "text": []}
    rl, rd, rg, rt = C._Cv.line, C._Cv.dot, C._Cv.glaze, C._Cv.text
    monkeypatch.setattr(C._Cv, "line", lambda self, x1, y1, x2, y2, f, w=1.0, dash=None:
                        (rec["line"].append((tuple(f[:3]), (x1, y1), (x2, y2), w, dash)), rl(self, x1, y1, x2, y2, f, w, dash))[1])
    monkeypatch.setattr(C._Cv, "dot", lambda self, x, y, r, f: (rec["dot"].append((tuple(f[:3]), (x, y), r)), rd(self, x, y, r, f))[1])
    monkeypatch.setattr(C._Cv, "glaze", lambda self, p, col, a: (rec["glaze"].append((tuple(col[:3]), list(p))), rg(self, p, col, a))[1])
    monkeypatch.setattr(C._Cv, "text", lambda self, x, y, s, *a, **k: (rec["text"].append(s), rt(self, x, y, s, *a, **k))[1])
    cv = C._Cv(220, 230, "surface3")
    if hook:
        hook(cv)
    geo = {"cx": 110, "cy": 90, "R": 62, "lx": 4, "ly": 180, "lw": 210, "roles": C.ROLE_ABBR["zh"]}
    C.radar_stack(cv, rows, AXES, geo, None, "zh")
    return cv, rec


def _na_rows():
    # 3 号读不到「输出」（第 1 轴）和「控制」（第 5 轴）：两处不相邻 → 两段跨线
    return [row(1, [80] * 8, color="p1"), row(2, [60] * 8, color="p2"),
            row(3, [70] * 8, color="p3", ranks={"dmg": 0, "control": 0}), row(4, [40] * 8, color="p4"), row(5, [30] * 8, color="p5")]


def test_na_dim_has_no_vertex_and_is_bridged(monkeypatch):
    rows = _na_rows()
    cv, rec = _draw_spy(monkeypatch, rows)
    g = C._rgb(C.S["p3"])
    st = C.RADAR_STACK
    near_c = lambda p: math.hypot(p[0] - 110, p[1] - 90) < 1.0
    ln = [l for l in rec["line"] if l[0] == g]
    assert ln and not any(near_c(a) or near_c(b) for _c, a, b, _w, _d in ln)     # 没有一条线拉到圆心（不再是十字）
    bridges = [l for l in ln if l[4] is not None]
    assert len(bridges) == 2 and all(w == st["na_w"] and d == st["na_dash"] for _c, _a, _b, w, d in bridges)
    full = [l for l in ln if l[4] is None]
    assert len(full) == 4                                      # 八条边里有四条碰到 n/a 顶点 → 剩四条整边
    fill = [p for c, p in rec["glaze"] if c == g]
    assert len(fill) == 1 and len(fill[0]) == 6                # 面只铺在场的六个顶点
    assert not any(near_c(p) for p in fill[0])
    joins = [d for d in rec["dot"] if d[0] == g]
    assert len(joins) == 6 and not any(near_c(p) for _c, p, _r in joins)


def test_na_gap_style_draws_no_bridge(monkeypatch):
    monkeypatch.setitem(C.RADAR_STACK, "na", "gap")
    _cv, rec = _draw_spy(monkeypatch, _na_rows())
    ln = [l for l in rec["line"] if l[0] == C._rgb(C.S["p3"])]
    assert len(ln) == 4 and all(d is None for *_x, d in ln)


def test_na_area_is_the_drawn_polygon_and_order_is_deterministic():
    na = _na_rows()[2]
    ang = [2 * math.pi * k / 8 for k in range(8)]
    q = C._radar_q(na, AXES)
    P = [(q[k] * math.cos(ang[k]), q[k] * math.sin(ang[k])) for k in range(8) if k not in (1, 5)]
    shoe = 0.5 * abs(sum(P[i][0] * P[(i + 1) % 6][1] - P[(i + 1) % 6][0] * P[i][1] for i in range(6)))
    assert C.radar_area(na, AXES) == pytest.approx(shoe)      # = 实际铺的面（在场顶点连成的多边形）
    old = 0.5 * math.sin(2 * math.pi / 8) * sum(q[k] * q[(k + 1) % 8] for k in range(8))
    assert C.radar_area(na, AXES) > old                        # 旧口径把 n/a 当 0：面积被圆心那一凹压小
    full = row(1, [70] * 8)                                    # 没有 n/a：一笔不变
    qf = C._radar_q(full, AXES)
    assert C.radar_area(full, AXES) == 0.5 * math.sin(2 * math.pi / 8) * sum(qf[k] * qf[(k + 1) % 8] for k in range(8))
    rows = _na_rows()
    assert C.radar_order(rows, AXES) == C.radar_order([dict(r) for r in rows], AXES) == [0, 2, 1, 3, 4]
    two = row(1, [70] * 8, ranks={a: 0 for a in AXES[2:]})     # 在场的不到 3 维 → 面积 0
    assert C.radar_area(two, AXES) == 0.0


def test_min_player_is_a_small_polygon_not_a_dot(monkeypatch):
    low = row(4, [0] * 8, color="p2")                          # 计分了，每一维都是最低分（显示 3.0）
    blind = row(3, [50] * 8, color="p3", ranks={a: 0 for a in AXES})     # 计分了，一维都读不到
    off = row(5, [90] * 8, scored=False, color="p4")           # 没计分
    rows = [row(1, [80] * 8, color="p1"), row(2, [60] * 8, color="p5"), blind, low, off]
    _cv, rec = _draw_spy(monkeypatch, rows)
    o, gr, pu = C._rgb(C.S["p2"]), C._rgb(C.S["p3"]), C._rgb(C.S["p4"])
    mr = C.RADAR_STACK["min_r"]
    edges = [l for l in rec["line"] if l[0] == o]
    assert len(edges) == 8                                     # 最低分：一圈 8 条边
    assert all(math.hypot(p[0] - 110, p[1] - 90) == pytest.approx(mr) for _c, a, b, _w, _d in edges for p in (a, b))
    assert not [d for d in rec["dot"] if d[0] == o and d[2] == C.RADAR_STACK["zero_r"]]
    assert [d for d in rec["dot"] if d[0] == gr] == [(gr, (110, 90), C.RADAR_STACK["zero_r"])]    # 全 n/a：圆心实心点
    assert not [l for l in rec["line"] if l[0] in (gr, pu)] and not [d for d in rec["dot"] if d[0] == pu]   # 没计分：不画
    assert C.radar_area(low, AXES) == 0.0 and C.radar_order(rows, AXES)[-2:] == [3, 2]   # 面积照真实分数：0 → 最上面（同为 0 按名次）


def test_normal_rows_ignore_the_new_settings(monkeypatch):
    """没有 n/a、没有最低分的人：n/a 画法、min_r 怎么改都逐字节一样（正常卡不动）。"""
    cols = ["p1", "p2", "p3", "p4", "p5"]
    rows = [row(i + 1, [20 + 15 * ((i * 3 + k) % 5) for k in range(8)], color=cols[i]) for i in range(5)]
    a, _ = _spy_stack(monkeypatch, rows)
    monkeypatch.setitem(C.RADAR_STACK, "na", "gap")
    monkeypatch.setitem(C.RADAR_STACK, "min_r", 0.0)
    b, _ = _spy_stack(monkeypatch, rows)
    assert a.img.tobytes() == b.img.tobytes()


def test_gold_needs_three_scored_like_the_bars(monkeypatch):
    gold = C._rgb(C.S["gold"])
    rows3 = [row(1, [80] * 8, color="p1"), row(2, [60] * 8, color="p2"), row(3, [40] * 8, color="p3")]
    cv, rec = _draw_spy(monkeypatch, rows3)
    assert cv.radar_gold and len([d for d in rec["dot"] if d[0] == gold]) == 8
    two = [rows3[0], rows3[1], row(3, [40] * 8, scored=False, color="p3")]
    cv, rec = _draw_spy(monkeypatch, two)
    assert not cv.radar_gold and not [d for d in rec["dot"] if d[0] == gold]          # 两人计分：卡上没金条，雷达也没金圈
    assert C.DIM_GOLD_MIN == 3


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_gold_note_only_with_gold(monkeypatch, lang):
    note = C.TEXT[lang]["gold_note"]
    seen = []
    rt = C._Cv.text
    monkeypatch.setattr(C._Cv, "text", lambda self, x, y, s, *a, **k: (seen.append(s), rt(self, x, y, s, *a, **k))[1])
    for n_sc, want in ((3, True), (2, False), (1, False)):
        rows = [row(i + 1, [80 - 10 * i] * 8, scored=i < n_sc, color=f"p{i + 1}") for i in range(5)]
        seen.clear()
        cv = C._Cv(550, 400, "surface3")
        C._team_radar(cv, rows, AXES, lang, 330, 540, 20)
        assert (note in seen) == want, (n_sc, lang)
        geo_side = {"cx": 110, "cy": 120, "R": 86, "lx": 220, "ly": 30, "lw": 140, "legend": "side", "xs": 17, "sm": 17,
                    "lab_gap": 9, "roles": C.ROLE_ABBR[lang], "chip_w": 22, "line": 21, "note_y": 220}
        seen.clear()
        C.radar_stack(C._Cv(400, 260, "surface3"), rows, AXES, geo_side, None, lang)
        assert any(note.split(" ")[0] in s for s in seen) == want, (n_sc, lang, "side")


@pytest.mark.parametrize("side", [False, True])
def test_legend_rank_uses_the_card_tie_marker(monkeypatch, side):
    rows = [row(1, [80] * 8, color="p1"), row(2, [60] * 8, color="p2"), row(2, [50] * 8, color="p3"),
            row(4, [40] * 8, color="p4"), row(5, [30] * 8, scored=False, color="p5")]
    seen = []
    rt = C._Cv.text
    monkeypatch.setattr(C._Cv, "text", lambda self, x, y, s, *a, **k: (seen.append(s), rt(self, x, y, s, *a, **k))[1])
    geo = ({"cx": 110, "cy": 120, "R": 86, "lx": 220, "ly": 30, "lw": 140, "legend": "side", "xs": 17, "sm": 17, "lab_gap": 9,
            "roles": C.ROLE_ABBR["zh"], "chip_w": 22, "line": 21, "note_y": 220} if side else
           {"cx": 110, "cy": 90, "R": 62, "lx": 4, "ly": 180, "lw": 210, "roles": C.ROLE_ABBR["zh"]})
    C.radar_stack(C._Cv(400, 260, "surface3"), rows, AXES, geo, None, "zh")
    assert [s for s in seen if s in ("1", "2", "=2", "4", "5", "–")] == ["1", "2", "2", "4", "–"]      # 默认卡：卡上写 2，图例也写 2
    seen.clear()
    cv = C._Cv(400, 260, "surface3")
    cv.rank_label = lambda r: "=2" if r["rank"] == 2 else None                 # 皮肤（r13）卡上写「=2」→ 图例同一个写法
    C.radar_stack(cv, rows, AXES, geo, None, "zh")
    assert [s for s in seen if s in ("1", "2", "=2", "4", "5", "–")] == ["1", "=2", "=2", "4", "–"]
    u, cw = (17, 22) if side else (C.S["wide"]["xs"], 210 / 5)
    assert cv.ty.width("=2", u, "num", 600) < cw - 2           # 放得下：不压到下一格的色签 / 名次


def test_min_r_only_lifts_a_fully_collapsed_shape(monkeypatch):
    """min_r 只给「每一维都在最低分」的人：别人某一维是最低分（凹到圆心）照真实形状画，不被抬到 min_r。"""
    dent = row(1, [80, 0, 80, 80, 80, 80, 80, 80], color="p1")
    _cv, rec = _draw_spy(monkeypatch, [dent, row(2, [50] * 8, color="p2"), row(3, [40] * 8, color="p3")])
    ends = [p for c, a, b, _w, _d in rec["line"] if c == C._rgb(C.S["p1"]) for p in (a, b)]
    assert any(math.hypot(x - 110, y - 90) < 1e-6 for x, y in ends)


def test_coincide_with_na_dashes_the_upper_layer_only(monkeypatch):
    """两个人形状一样、又都读不到同一维（n/a）：走 n/a 那条描边路，照样只把上面那一层画成虚线（下层整边，上层一段段 ≤ 实段长）。"""
    na = {"dmg": 0}
    rows = [row(1, SHAPE, color="p1", ranks=dict(na)), row(2, SHAPE, color="p2", ranks=dict(na)), row(3, [20] * 8, color="p3")]
    assert C.radar_coincide(rows, AXES, 62) == {0: 1}
    _cv, seg = _line_spy(monkeypatch, rows)
    on, _off = C.RADAR_COINCIDE["dash"]
    st = C.RADAR_STACK
    up, lo = C._rgb(C.S["p1"]), C._rgb(C.S["p2"])
    s_lo = [ln for c, ln, w in seg if c == lo and w != st["na_w"]]
    s_up = [ln for c, ln, w in seg if c == up and w != st["na_w"]]
    assert len(s_lo) == 6                                      # 下层：八条边里碰到 n/a 顶点的两条不画 → 六条整边
    assert len(s_up) > 12 and max(s_up) <= on + 1e-6           # 上层：虚线
    assert [w for c, _ln, w in seg if c == up and w == st["na_w"]] and [w for c, _ln, w in seg if c == lo and w == st["na_w"]]   # 两层都有跨 n/a 的点线


@pytest.mark.parametrize("tid", [None, "hf_twin_souls"])
def test_no_mark_card_gif_only_when_a_diamond_moment_plays(tid, monkeypatch):
    """叠放的卡没有结果字标（字体缺失 / 没有胜负）：雷达不动、没有扫光 → 普通卡只发静态图；钻石卡的主瞬间照样播（排在首帧停留之后）。"""
    import test_report_diamond as T
    real = C._result_mark

    def no_mark(cv, *a, **k):
        w = real(cv, *a, **k)
        cv.mark = None
        return w
    monkeypatch.setattr(C, "_result_mark", no_mark)
    s = T.shot(tid, motion="gif", cache=False)
    assert s["cv"].radar["stack"] and not s["cv"].mark
    if tid is None:
        assert s["info"]["motion"] is None
    else:
        g = s["info"]["gif"]
        assert s["info"]["motion"] and g["events"]["m"] == 1 and g["sig"] > 0, g


# ---------------------------------------------------------------- 定稿值钉死（George 12-30 批的数）：期望值写成字面量，不从常量推
# 改这里的数 = 改设计；每条都在画出来的东西上量，不只比常量。
def _geo(R=62):
    return {"cx": 110, "cy": 90, "R": R, "lx": 4, "ly": 180, "lw": 210, "roles": C.ROLE_ABBR["zh"]}


def _pin_draw(monkeypatch, rows, R=62):
    rec = {"line": [], "dot": []}
    rl, rd = C._Cv.line, C._Cv.dot
    monkeypatch.setattr(C._Cv, "line", lambda self, x1, y1, x2, y2, f, w=1.0, dash=None:
                        (rec["line"].append((tuple(f[:3]), (x1, y1), (x2, y2), w, dash)), rl(self, x1, y1, x2, y2, f, w, dash))[1])
    monkeypatch.setattr(C._Cv, "dot", lambda self, x, y, r, f: (rec["dot"].append((tuple(f[:3]), (x, y), r)), rd(self, x, y, r, f))[1])
    cv = C._Cv(220, 230, "surface3")
    C.radar_stack(cv, rows, AXES, _geo(R), None, "zh")
    return cv, rec


@pytest.mark.parametrize("dist,dashed", [(1.5, True), (1.59, True), (1.61, False), (1.7, False)])
def test_pin_coincide_threshold_is_1_6u(monkeypatch, dist, dashed):
    """两个人形状一样、只是整体差一点：平均顶点差 1.5u → 上层画成虚线，1.7u → 两层都是实线（门槛 1.6u）。"""
    big, small = row(1, [62] * 8, color="p1"), row(2, [60] * 8, color="p2")
    dq = sum(abs(a - b) for a, b in zip(C._radar_q(big, AXES), C._radar_q(small, AXES))) / 8
    R = dist / dq                                              # 选雷达半径，让平均顶点差正好是 dist u
    cv, rec = _pin_draw(monkeypatch, [big, small], R)
    up = [l for l in rec["line"] if l[0] == C._rgb(C.S["p2"])]
    lo = [l for l in rec["line"] if l[0] == C._rgb(C.S["p1"])]
    assert len(lo) == 8                                        # 下层永远是八条整边
    assert (len(up) > 8) is dashed and (cv.radar_co == {1: 0}) is dashed, (dist, len(up), cv.radar_co)


def _ink_runs(cv, P, col, other, step=0.05):
    """沿多边形 P（u）走一整圈，按离 col / other 哪个近给中心线上的像素分类，返回 [(是 col, 长度 u)]。"""
    img, k = cv.img.convert("RGB"), cv.k
    a, b = lab8(col), lab8(other)
    runs = []
    for e in range(len(P)):
        (x1, y1), (x2, y2) = P[e], P[(e + 1) % len(P)]
        ln = math.hypot(x2 - x1, y2 - y1)
        for s in range(int(ln / step)):
            t = s * step / ln
            c = lab8(img.getpixel((int((x1 + (x2 - x1) * t) * k), int((y1 + (y2 - y1) * t) * k))))
            v = de2000(c, a) < de2000(c, b)
            if runs and runs[-1][0] == v:
                runs[-1][1] += step
            else:
                runs.append([v, step])
    return runs


def test_pin_dash_is_5u_on_4u_off(monkeypatch):
    """重合的两层：在画出来的图上沿上层那一圈量，实段 5u、空当 4u（空当里露出下层的颜色），一个周期 9u。"""
    rows = [row(1, [80] * 8, color="p1"), row(1, [80] * 8, color="p2")]    # 并列、同形：行 0 压在上面
    cv, rec = _pin_draw(monkeypatch, rows)
    up, lo = C._rgb(C.S["p1"]), C._rgb(C.S["p2"])
    assert cv.radar_co == {0: 1}
    segs = [math.hypot(b[0] - a[0], b[1] - a[1]) for c, a, b, _w, _d in rec["line"] if c == up]
    assert max(segs) == pytest.approx(5.0, abs=1e-6)          # 一段实线最长 5u
    q = C._radar_q(rows[0], AXES)
    ang = [-math.pi / 2 + i * 2 * math.pi / 8 for i in range(8)]
    P = [(110 + 62 * v * math.cos(a), 90 + 62 * v * math.sin(a)) for v, a in zip(q, ang)]
    runs = _ink_runs(cv, P, up, lo)[1:-1]                      # 头尾两段被起点截断，不算
    on = sorted(n for v, n in runs if v)
    off = sorted(n for v, n in runs if not v)
    assert len(on) >= 15 and len(off) >= 15
    assert on[len(on) // 2] == pytest.approx(5.0, abs=0.35), on          # 中位数（拐角处的那几段会短一点 / 连上圆头）
    assert off[len(off) // 2] == pytest.approx(4.0, abs=0.35), off


def test_pin_all_min_player_is_a_3u_ring(monkeypatch):
    """每一维都是最低分（显示 3.0）的人：一圈半径 3u 的小多边形；画出来的墨迹最远到 3u + 半个线宽，圆心是空的。"""
    rows = [row(1, [80] * 8, color="p1"), row(2, [0] * 8, color="p2")]
    cv, rec = _pin_draw(monkeypatch, rows)
    o = C._rgb(C.S["p2"])
    pts = [p for c, a, b, _w, _d in rec["line"] if c == o for p in (a, b)]
    assert len(pts) == 16 and all(math.hypot(x - 110, y - 90) == pytest.approx(3.0, abs=1e-9) for x, y in pts)
    img, k = cv.img.convert("RGB"), cv.k
    ink = []
    for py in range(round(80 * k), round(100 * k)):
        for px in range(round(100 * k), round(120 * k)):
            if de2000(lab8(img.getpixel((px, py))), lab8(o)) < 8:
                ink.append(math.hypot((px + .5) / k - 110, (py + .5) / k - 90))
    assert ink and max(ink) == pytest.approx(3.0 + 1.6 / 2, abs=0.35) and min(ink) > 1.5, (min(ink), max(ink))


def test_pin_fill_is_6_percent(monkeypatch):
    """每一层的面 6%：在画出来的画布上，面里面（离线和网格远的地方）的像素 = 底色往身份色走 6%。"""
    one = [row(1, [90] * 8, color="p1")]
    off = [row(1, [90] * 8, color="p1", scored=False)]          # 同一张图，只是这个人不画（底色 + 网格）
    cv, _ = _pin_draw(monkeypatch, one)
    cv0, _ = _pin_draw(monkeypatch, off)
    col = C._rgb(C.S["p1"])
    img, img0, k = cv.img.convert("RGB"), cv0.img.convert("RGB"), cv.k
    got = []
    for ang in (22.5, 67.5, 112.5, 157.5, 202.5, 247.5, 292.5, 337.5):       # 两条轴中间，半径 0.45 R（不在网格线上）
        r = 0.45 * 62
        px, py = 110 + r * math.cos(math.radians(ang)), 90 + r * math.sin(math.radians(ang))
        a, b = img.getpixel((int(px * k), int(py * k))), img0.getpixel((int(px * k), int(py * k)))
        for ch in range(3):
            if abs(col[ch] - b[ch]) >= 60:
                got.append((a[ch] - b[ch]) / (col[ch] - b[ch]))
    assert len(got) >= 8
    assert min(got) > 0.045 and max(got) < 0.075, got           # 6%（8 位遮罩：15/255 ≈ 5.9%）；4.5% / 10% 都落在外面
    assert sum(got) / len(got) == pytest.approx(0.06, abs=0.006)


def test_pin_line_widths_step_0_3u_from_1_6u_on_top(monkeypatch):
    """五层：最上面 1.6u，往下每层粗 0.3u（从下到上 2.8 / 2.5 / 2.2 / 1.9 / 1.6u）；在画布上量最上面和最下面那一层的线宽。"""
    cols = ["p1", "p2", "p3", "p4", "p5"]
    rows = [row(i + 1, [90 - 15 * i] * 8, color=cols[i]) for i in range(5)]       # 面积 1 > 2 > … > 5：行 0 在最下面
    cv, rec = _pin_draw(monkeypatch, rows)
    w = {c: {round(l[3], 9) for l in rec["line"] if l[0] == C._rgb(C.S[c])} for c in cols}
    assert [w[c] for c in cols] == [{2.8}, {2.5}, {2.2}, {1.9}, {1.6}]
    img, k = cv.img.convert("RGB"), cv.k
    ang = [-math.pi / 2 + j * 2 * math.pi / 8 for j in range(8)]
    for c, want, i in (("p5", 1.6, 4), ("p3", 2.2, 2), ("p1", 2.8, 0)):     # 在第 1、2 轴之间那条边的中点，沿法线量墨迹宽
        q = C._radar_q(rows[i], AXES)
        (x1, y1), (x2, y2) = [(110 + 62 * q[j] * math.cos(ang[j]), 90 + 62 * q[j] * math.sin(ang[j])) for j in (1, 2)]
        mx, my, ln = (x1 + x2) / 2, (y1 + y2) / 2, math.hypot(x2 - x1, y2 - y1)
        nx, ny = (y2 - y1) / ln, -(x2 - x1) / ln
        n = sum(de2000(lab8(img.getpixel((int((mx + nx * t / 40) * k), int((my + ny * t / 40) * k)))), lab8(C._rgb(C.S[c]))) < 10
                for t in range(-160, 161))
        assert n / 40 == pytest.approx(want, abs=0.25), (c, n / 40)


# ---------------------------------------------------------------- 不是有限数的分数（NaN / ±inf）= 读不到
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_score_is_na(bad):
    six = [70] * 8
    six[1], six[5] = bad, bad
    odd = row(2, six, color="p2")
    na = row(2, [70] * 8, color="p2", ranks={"dmg": 0, "control": 0})
    assert C._dim(odd, "dmg") is None and C._dim(odd, "kda") == 70.0
    assert C._radar_q(odd, AXES) == C._radar_q(na, AXES)
    assert C.radar_area(odd, AXES) == C.radar_area(na, AXES) > 0
    pts = C._stack_pts(odd, AXES, [-math.pi / 2 + i * 2 * math.pi / 8 for i in range(8)], 110, 90, 62)
    assert pts[1] is None and pts[5] is None and all(p is not None for k, p in enumerate(pts) if k not in (1, 5))
    tops = C.team_tops([row(1, [60] * 8), odd], AXES)
    assert tops["dmg"] == 60.0 and tops["kda"] == 70.0         # inf 不当成「本队最高」
    assert all(math.isfinite(v) for v in tops.values())
    allbad = row(3, [bad] * 8, color="p3")
    assert C.radar_area(allbad, AXES) == 0.0 and C.team_tops([allbad], AXES) == {}


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_card_equals_the_na_card(bad, monkeypatch):
    """整卡（r13 拼旗，线上皮肤）：前两名各有两维是 NaN / inf，和这两维读不到（None）的同一局逐像素相同（雷达没有顶点、
    维度条写「–」，不出现 nan / inf 字样）。"""
    from seamstress import report_flag as RF
    rr = C.rank_rows_from_report
    seen = []

    def patched(mark):
        def f(*a, **k):
            rows = rr(*a, **k)
            for r in rows[:2]:
                r["six"] = dict(r["six"], dmg=bad if mark == "bad" else None, control=bad if mark == "bad" else None)
            return rows
        return f
    texts = []
    rt = C._Cv.text
    monkeypatch.setattr(C._Cv, "text", lambda self, x, y, s, *a, **k: (texts.append(s), rt(self, x, y, s, *a, **k))[1])
    for mark in ("bad", "na"):
        monkeypatch.setattr(C, "rank_rows_from_report", patched(mark))
        texts.clear()
        png, info, rows = H.render(H.rift(3, True), [None] * 5, skin=RF.FlagSkin(None, "r8", "A", "game", "r13"))
        assert png and not any(s in ("nan", "inf", "NaN") or "nan" in str(s) or "inf" in str(s) for s in texts), texts
        seen.append((png, texts.count("–")))
    assert seen[0] == seen[1] and seen[0][1] >= 2


def test_area_ties_survive_float_noise(monkeypatch):
    """面积只差浮点噪声（1e-12 级，也包括正好跨在 1e-9 取整格边上的）→ 当成相同，按名次决胜；差 2e-6 以上 → 按面积。"""
    a, b = row(1, [60] * 8, color="p1"), row(2, [60] * 8, color="p2")
    for base in (0.5, 0.1234565, 0.0000005, 0.3 + 5e-10):     # 0.3 + 5e-10：round(·, 9) 的格边
        for noise in (1e-12, -1e-12, 3e-13):
            area = {id(a): base, id(b): base + noise}
            monkeypatch.setattr(C, "radar_area", lambda r, axes, area=area: area[id(r)])
            assert C.radar_order([a, b], AXES) == [1, 0], (base, noise)        # 名次 1 压在上面
    area = {id(a): 0.5, id(b): 0.5 + 2e-6}
    monkeypatch.setattr(C, "radar_area", lambda r, axes: area[id(r)])
    assert C.radar_order([a, b], AXES) == [1, 0]               # b 大 → 先画（在下面）
    area = {id(a): 0.5 + 2e-6, id(b): 0.5}
    assert C.radar_order([a, b], AXES) == [0, 1]
