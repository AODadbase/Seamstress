"""战报动效（report_motion，PR 2）：r13 拼旗卡的定稿 GIF（motion-final-v6：胜 push / 负 c9 块印）。只用 PIL（CI 没装 numpy）。

规格 MOTION.md §2 / §3 / §6：
- 胜：55 % 扫光带从左框后面扫出右边（裁在横幅里）；「胜利」整组被推 8 / 15 / 22 / 28 / 33 / 36 px（每步 60 ms），亮带离开前停在 36，
  然后 28 / 21 / 14 / 8 / 4 / 1 / 0 回位（360 ms ease-out）。
- 负：全队一句话整句抬起（约 1.14 倍，顶点停 200 ms）→ 砸成 1.03 × 0.88、下沉 12 px；右下 18 px 硬边灰块 #60677A（标点下面没有灰）
  按 18 → 12 → 6 → 0 每步 70 ms 退掉；字面一直是静态白。
- 第 0 帧 = 尾帧 = 静态 PNG；循环 3 次、一圈 7 000 ms；刊头 271 下逐帧 ΔY ≤ 15 %；改到的像素离障碍 ≥ 9 px；雷达不动；
  一张固定调色板（帧间不重新量化）；身份色（色条 / 图例色签 / 雷达线）逐帧 ΔE2000 ≤ 3。
- 五杀之王（整卡画布）、经典卡、总开关关着：一个字节不变。
"""
from __future__ import annotations

import io
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops  # noqa: E402

import hof_identity as H  # noqa: E402
import motion_cases as MC  # noqa: E402
import test_report_diamond as TD  # noqa: E402
from seamstress import charts as C  # noqa: E402
from seamstress import palette as PAL  # noqa: E402
from seamstress import report_motion as M  # noqa: E402

@pytest.fixture(autouse=True, scope="module")
def _drop_cache():
    """这个文件跑完把缓存的卡（整张画布 + 动效对象）和解码帧清掉：全套测试一个进程跑，内存要省着用。"""
    yield
    MC._CACHE.clear()
    _DEC.clear()


# 钉住的实测值是在 Linux 上量的（和 hof-identity 同一套出图）；Windows / macOS 的字体光栅化差一两个像素，smax 差 0.002–0.012，
# 那边只查规格的范围，不查逐位相同。
PINNED = sys.platform.startswith("linux")
GREY = (0x60, 0x67, 0x7A)                                                  # 规格 §3.2 灰块色（字面量）
CASES = [("win", "zh", False), ("lose", "zh", False), ("win", "en", True), ("lose", "en", True)]
IDS = ["-".join((("worst" if w else "base"), r, l)) for r, l, w in CASES]
_DEC: dict = {}


def _got(rep, lang, worst):
    cv, info, png = MC.card(rep, lang, worst)
    data = info["motion"]
    if data not in _DEC:
        _DEC.clear()
        _DEC[data] = MC.gif_frames(data)
    frames, durs = _DEC[data]
    return cv, info, png, frames, durs


def _gif_blocks(data: bytes):
    """GIF → (全局色表 bytes, [每帧的局部色表 bytes | None], NETSCAPE 循环次数)。"""
    assert data[:6] == b"GIF89a"
    flags = data[10]
    i = 13
    gct = None
    if flags & 0x80:
        n = 3 << ((flags & 7) + 1)
        gct, i = data[i:i + n], i + n
    lcts, loop = [], None
    while i < len(data):
        b = data[i]
        if b == 0x3B:
            break
        if b == 0x21:
            label = data[i + 1]
            i += 2
            subs = []
            while data[i]:
                subs.append(data[i + 1:i + 1 + data[i]])
                i += 1 + data[i]
            i += 1
            if label == 0xFF and subs and subs[0][:8] == b"NETSCAPE" and len(subs) > 1:
                loop = struct.unpack("<H", subs[1][1:3])[0]
            continue
        assert b == 0x2C, (i, b)
        f = data[i + 9]
        i += 10
        if f & 0x80:
            n = 3 << ((f & 7) + 1)
            lcts.append(data[i:i + n])
            i += n
        else:
            lcts.append(None)
        i += 1                                                     # LZW 最小码长
        while data[i]:
            i += 1 + data[i]
        i += 1
    return gct, lcts, loop


def _nz(im, t=0):
    return im.convert("L").point([255 if v > t else 0 for v in range(256)])


def _diff(a, b, t=0):
    return _nz(ImageChops.difference(a.convert("RGB"), b.convert("RGB")), t)


def _px(m) -> int:
    return m.histogram()[255]


# ---------------------------------------------------------------- 时间表（字面量，规格 §2.1 / §3.3）
def test_push_and_return_tables_are_the_spec_literals():
    assert M.WIN["push"] == (8, 15, 22, 28, 33, 36, 36, 36, 28, 21, 14, 8, 4, 1)
    assert M.WIN["step_ms"] == 60 and M.WIN["lead_ms"] == 450
    assert M.WIN["band_a"] == 140 and round(140 / 255, 2) == 0.55                    # 扫光亮带 55 %（规格 §2）
    p = M.WIN["push"]
    back = list(p[len(p) - p[::-1].index(36):]) + [0]                     # 回位：最后一个 36 之后（0 是尾帧）
    assert back == [28, 21, 14, 8, 4, 1, 0] and (len(back) - 1) * M.WIN["step_ms"] == 360
    assert all(a >= b for a, b in zip(back, back[1:])) and all(a - b >= c - d for (a, b), (c, d) in zip(zip(back, back[1:]), zip(back[1:], back[2:])))
    assert M.LOSE["block"] == 18 and M.LOSE["grey"] == (0x60, 0x67, 0x7A) and M.LOSE["retract_ms"] == 70
    assert M.LOSE["squash"][0] == (1.03, 0.88) and M.LOSE["land"] == 12 and M.LOSE["apex_ms"] == 200
    assert M.LOOP_MS == 7000 and M.LOOPS == 3


@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_durations_loop_and_tier(rep, lang, worst):
    """第 0 档、编码 1 次、≤ 1 MiB 的 92 %；一圈 7 000 ms；循环 3 次；时长逐帧是规格的数。"""
    cv, info, png, frames, durs = _got(rep, lang, worst)
    g = info["gif"]
    assert g["motion"] == rep and g["plan"] == 0 and g["encodes"] == 1, g
    assert len(info["motion"]) == g["bytes"] <= M.DROP * C.MAX_BYTES, g
    assert g["loop_ms"] == sum(durs) == M.LOOP_MS == 7000 and g["loops"] == M.LOOPS == 3
    assert _gif_blocks(info["motion"])[2] == 3
    mo = cv.motion_obj
    if rep == "win":
        assert durs == [450] + [60] * 14 + [7000 - 450 - 840]
        assert mo.P == 36                                                  # 默认 / 最坏样张都放得下 36
    else:
        assert mo.n == 18 and [ms for _, ms in mo.schedule(0)] == [500, 70, 70, 200, 90, 90, 200, 70, 70]
        want, last = [], object()
        for fr, ms in mo.frames(0):                                        # 和前一帧一样的帧编码时并成一帧（放不大的卡：抬手 = 静态）
            fr = mo.static if fr is None else fr
            if want and ImageChops.difference(fr, last).getbbox() is None:
                want[-1] += ms
            else:
                want.append(ms)
            last = fr
        assert mo.smax > 1 and want == [500, 70, 70, 200, 90, 90, 200, 70, 70], (mo.smax, want)   # 四张样张都抬得起来：不许并帧
        assert durs == want + [7000 - sum(want)], durs


def test_retract_steps_are_18_12_6_0():
    cv, *_ = _got("lose", "zh", False)
    blocks = [p.get("block", 0) if p else 0 for p, _ in cv.motion_obj.schedule(0)] + [0]
    assert blocks[-4:] == [18, 12, 6, 0] and blocks[4:6] == [18, 18]


# ---------------------------------------------------------------- 静止态 / 一张调色板
@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_frame0_and_tail_are_the_static_png(rep, lang, worst):
    """第 0 帧 = 尾帧（逐像素）；动效的静止态就是出 PNG 的那张 cv.out；第 0 帧对它只差 GIF 调色板的误差（不透明的地方每通道
    ≤ 48、超过 24 的 < 0.1 %）。发出去的 PNG 自己也量化过（FASTOCTREE），对它同样只差两次量化的误差。"""
    cv, info, png, frames, durs = _got(rep, lang, worst)
    st = Image.open(io.BytesIO(png)).convert("RGB")
    assert frames[0].size == st.size == cv.out.size
    assert ImageChops.difference(frames[0], frames[-1]).getbbox() is None
    assert ImageChops.difference(cv.motion_obj.static, cv.out.convert("RGB")).getbbox() is None
    solid = cv.out.getchannel("A").point([255 if v == 255 else 0 for v in range(256)])
    n = frames[0].width * frames[0].height
    for ref in (cv.out.convert("RGB"), st):
        d = ImageChops.multiply(ImageChops.difference(ref, frames[0]).convert("L"), solid)
        h = d.histogram()
        assert max(i for i, v in enumerate(h) if v) <= 48 and sum(h[25:]) < n / 1000, (max(i for i, v in enumerate(h) if v), sum(h[25:]))


@pytest.mark.parametrize("rep,lang,worst", CASES[:2], ids=IDS[:2])
def test_one_global_palette_never_requantised(rep, lang, worst):
    """所有帧共用一张全局色表：没有局部色表，或局部色表和全局的逐字节相同（Pillow 每帧写一份同样的）。"""
    cv, info, *_ = _got(rep, lang, worst)
    gct, lcts, _ = _gif_blocks(info["motion"])
    assert gct and len(lcts) == len(_got(rep, lang, worst)[3])
    assert all(t is None or t == gct for t in lcts)


@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_beat_colours_are_reserved(rep, lang, worst):
    """动效颜色（胜：亮带扫过的颜色；负：灰块 + 灰 / 白和底的过渡）原样在调色板里。"""
    cv, info, *_ = _got(rep, lang, worst)
    cols = cv.motion_obj.gif_colors
    gct = _gif_blocks(info["motion"])[0]
    have = {tuple(gct[i:i + 3]) for i in range(0, len(gct), 3)}
    assert cols and all(tuple(c) in have for c in cols), [c for c in cols if tuple(c) not in have]
    if rep == "lose":
        fg, bg = tuple(cv.flag["ink"]["text"]), tuple(cv.flag["band"])
        mix = lambda a, b, k: tuple(round(y + (x - y) * k) for x, y in zip(a, b))    # noqa: E731
        want = [GREY] + [mix(c, bg, k) for c in (fg, GREY) for k in (.25, .5, .75)] + [mix(fg, GREY, k) for k in (.25, .5, .75)]
        assert [tuple(c) for c in cols] == list(dict.fromkeys(want)) and GREY in have   # 留格表本身：灰在第一格
    else:
        assert len(cols) >= 8
    assert getattr(cv, "motion_fx", None) is None and getattr(cv, "gif_colors", None) in (None, [], ())   # 出完图还原


def test_ident_keep_cap_200():
    """_gif_palette(cap=200)：留格最多 200 格、原样在前；不封顶时 300 格的留格超过 255。"""
    first = Image.new("RGB", (64, 64), (10, 20, 30))
    extra = [(i % 256, (i * 7) % 256, (i * 13) % 256) for i in range(300)]
    pal = C._gif_palette(first, first, extra=extra, cap=C.GIF_KEEP_CAP)
    got = pal.getpalette()[:C.GIF_KEEP_CAP * 3]
    want = [v for c in (C._semantic_rgb() + [c for c in extra if c not in C._semantic_rgb()])[:C.GIF_KEEP_CAP] for v in c]
    assert C.GIF_KEEP_CAP == 200 and got == want
    with pytest.raises(Exception):
        C._gif_palette(first, first, extra=extra)


def test_ident_keep_finds_the_identity_tones():
    """_ident_keep：色条 / 色签 / 雷达线的实际颜色都在留格里（每个预期色至少一格，ΔE2000 ≤ 8 以内）。"""
    cv, info, png, frames, _ = _got("win", "zh", False)
    keep = C._ident_keep(cv.out.convert("RGB"), cv, C.SCALE)
    assert 10 <= len(keep) <= 200
    lab8 = lambda c: PAL.lab(tuple(PAL._lin(v / 255) for v in c[:3]))     # noqa: E731
    for r in cv.row_slots:
        col = C._rgb(C.S[r["row"].get("color") or "p1"])
        assert min(PAL.de2000(lab8(col), lab8(k)) for k in keep) <= 8, col
    gct = _gif_blocks(info["motion"])[0]
    have = {tuple(gct[i:i + 3]) for i in range(0, len(gct), 3)}
    assert all(tuple(k) in have for k in keep)


# ---------------------------------------------------------------- 身份色（I1：原尺寸逐帧）
def _elements(cv, scale=3):
    """元素名 → (区域 导出 px, [预期色])：色条（身份色）、图例色签、雷达线（e = 0 / 1 两种）。"""
    S, rd = C.S, cv.radar
    face = tuple(cv.face)
    x0 = min(r["box"][0] for r in cv.row_slots)
    R = S["wide"]["dims"]["radar"]
    g = rd["geo"]
    out = {}
    for j, rs in enumerate(cv.row_slots):
        col = C._rgb(S[rs["row"].get("color") or "p1"])
        out[f"bar-{j + 1}"] = ((round((x0 - 2) * scale), round(rs["box"][1] * scale), round((x0 + 6) * scale), round(rs["box"][3] * scale)), [col])
    cw = g["lw"] / 5
    for i, r in enumerate(rd["rows"][:5]):
        col = C._rgb(S[r.get("color") or "p1"])
        x = g["lx"] + i * cw
        out[f"chip-{i + 1}"] = ((round(x * scale), round((g["ly"] - 1.5) * scale), round((x + cw - 6) * scale), round((g["ly"] + 3) * scale)),
                                [C._mix(col, .7 + .3 * e, face) for e in (0.0, 1.0)])
        bx0, by0, bx1, _ = rd["box"]
        out[f"line-{i + 1}"] = ((round(bx0 * scale), round(by0 * scale), round(bx1 * scale), round((g["ly"] - 14) * scale)),
                                [C._mix(col, R["rest_mix"] + (1 - R["rest_mix"]) * e, face) for e in (0.0, 1.0)])
    return out


def _lab8(c):
    return PAL.lab(tuple(PAL._lin(v / 255) for v in c[:3]))


def _mean(im, box, idx):
    d = im.crop(box).getdata()
    n = len(idx)
    return tuple(sum(d[i][k] for i in idx) / n for k in range(3))


@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_identity_colours_hold_every_frame(rep, lang, worst):
    """每个身份元素：在静态 PNG 上选离预期色 ΔE2000 ≤ 6 的像素（≥ 60 px；被别的线盖住的线跳过），每一帧这组像素的平均色
    对 PNG 的平均色 ΔE2000 ≤ 3。色条 5 条、色签 5 个全部要查到。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    st = Image.open(io.BytesIO(png)).convert("RGB")
    sel = {}
    for name, (box, exps) in _elements(cv).items():
        d = st.crop(box).getdata()
        le = [_lab8(e) for e in exps]
        memo: dict = {}

        def near(c):
            if c not in memo:
                lc = _lab8(c)
                memo[c] = min(PAL.de2000(lc, x) for x in le) <= 6.0
            return memo[c]
        idx = [i for i, c in enumerate(d) if near(c)]
        if len(idx) >= 60:
            sel[name] = (box, idx, _lab8(_mean(st, box, idx)))
    assert sum(n.startswith("bar") for n in sel) == 5 and sum(n.startswith("chip") for n in sel) == 5, sorted(sel)
    assert any(n.startswith("line") for n in sel)
    worst_de = 0.0
    for fr in frames:
        for name, (box, idx, ref) in sel.items():
            de = PAL.de2000(_lab8(_mean(fr, box, idx)), ref)
            worst_de = max(worst_de, de)
            assert de <= 3.0, (name, de)
    # _ident_keep（v6e 身份色留格）：身份区域实际画出来的颜色（每个预期色面积最大的几种 + 平均色，这张卡 ≥ 40 种）全部原样进
    # 这张 GIF 的调色板（上面量的平均色只差 ≤ 1.5，量不出它；去掉 _gif_encode 里的 _ident_keep 时这 49–53 种里 44–48 种进不去）。
    src = cv.out.convert("RGB")
    keep = [tuple(c) for c in C._ident_keep(src, cv, C.SCALE)]
    gct = _gif_blocks(info["motion"])[0]
    have = {tuple(gct[i:i + 3]) for i in range(0, len(gct), 3)}
    assert len(keep) >= 40 and not [c for c in keep if c not in have], [c for c in keep if c not in have][:6]


# ---------------------------------------------------------------- 只动横幅：雷达、卡框、横幅以下不动
@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_only_the_banner_moves(rep, lang, worst):
    """每一帧和第 0 帧不同的像素都在横幅里（x ≥ 9、y ≥ 9、x < 宽 − 8、y < 横幅底），雷达框逐帧不变。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    mo = cv.motion_obj
    W = frames[0].width
    box = tuple(round(v * C.SCALE) for v in cv.radar["box"])
    for i, fr in enumerate(frames):
        bb = _diff(fr, frames[0]).getbbox()
        if bb is None:
            continue
        assert bb[0] >= 9 and bb[1] >= 9 and bb[2] <= W - 8 and bb[3] <= mo.ban_b, (i, bb)   # 规格 §2.1 / W10
        assert ImageChops.difference(fr.crop(box), frames[0].crop(box)).getbbox() is None
    assert sum(_diff(fr, frames[0]).getbbox() is not None for fr in frames) >= len(frames) - 3


@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_header_luminance_at_271(rep, lang, worst):
    """271 宽（LANCZOS）下刊头平均线性亮度逐帧比第 0 帧多 ≤ 15 %（没有闪白 / 变黑 / 一片洗白）。在测试里自己量（宽 271、
    刊头到第 1 名卡上沿 = flag["v1"] 下沿 × 3），不读 report_motion 的默认参数。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    hb = round(cv.flag["v1"][3] * 3)
    y0 = _head_lum(frames[0], hb)
    for i, fr in enumerate(frames):
        r = _head_lum(fr, hb) / y0 - 1
        assert -0.15 <= r <= 0.15, (i, r)


_LIN = [((i / 255) / 12.92) if i / 255 <= .04045 else (((i / 255) + .055) / 1.055) ** 2.4 for i in range(256)]


def _head_lum(fr, head_px, w=271):
    """浏览器式缩放（解码后的整帧 LANCZOS 到 w 宽）后刊头的平均相对亮度 Y（线性 sRGB）。"""
    sm = fr.resize((w, round(fr.height * w / fr.width)), Image.LANCZOS).crop((0, 0, w, round(head_px * w / fr.width)))
    n = sm.width * sm.height
    return sum(k * sum(_LIN[i] * c for i, c in enumerate(ch.histogram())) for k, ch in zip((.2126, .7152, .0722), sm.split())) / n


# ---------------------------------------------------------------- 胜：push
@pytest.mark.parametrize("rep,lang,worst", [c for c in CASES if c[0] == "win"], ids=[i for i in IDS if "win" in i])
def test_win_push_never_reaches_the_meta(rep, lang, worst):
    """「胜利」整组最多推 36 px，推完右边离元信息还有 ≥ 6u（gap_r）；被推的只有字标（左边）和扫光带：元信息、刊头右栏逐帧不变。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    mo = cv.motion_obj
    assert mo.P <= mo.gap_r and mo.P == M.PUSH_MAX
    meta_x = cv.flag["meta"][0] * C.SCALE
    for fr in frames[9:-1]:                                                # 亮带离开后：只剩推开 / 回位的字标
        bb = _diff(fr, frames[0], 8).getbbox()
        assert bb is not None and bb[2] <= mo.ink[2] + mo.P + 12 and bb[2] < meta_x, (bb, mo.ink, meta_x)


def test_win_push_shrinks_when_the_meta_is_close(monkeypatch):
    """字标右边离信息条的空不够 36 px + 6u（信息条更靠左）：推的量 = 空（P = gap_r），整张表按 P / 36 缩。"""
    cv, *_ = _got("win", "zh", False)
    F = dict(cv.flag)
    gap = cv.motion_obj.gap_r
    F["meta"] = (F["meta"][0] - (gap - 20) / 3,) + tuple(F["meta"][1:])      # 空只剩 20 px
    monkeypatch.setattr(cv, "flag", F)
    monkeypatch.setattr(M.Push, "build", lambda self: None)
    monkeypatch.setattr(M.Push, "band_colors", lambda self: [])
    mo = M.Push(cv)
    assert mo.gap_r == 20 and mo.P == 20
    assert [g for _L, g, _ms in mo.schedule(0)] == [round(g * 20 / 36) for g in (8, 15, 22, 28, 33, 36, 36, 36, 28, 21, 14, 8, 4, 1)]


@pytest.mark.parametrize("rep,lang,worst", [c for c in CASES if c[0] == "win"], ids=[i for i in IDS if "win" in i])
def test_win_band_sweeps_out_past_the_right_edge(rep, lang, worst):
    """亮带从左往右：每帧改到的右边缘单调右移，扫到右卡框前（≥ 宽 − 30），然后离开（之后的帧只剩字标那一块）。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    rights = [(_diff(fr, frames[0], 8).getbbox() or (0, 0, 0, 0))[2] for fr in frames[1:9]]
    assert all(b >= a for a, b in zip(rights, rights[1:])), rights
    assert rights[-1] >= frames[0].width - 30, rights
    later = [(_diff(fr, frames[0], 8).getbbox() or (0, 0, 0, 0))[2] for fr in frames[9:-1]]
    mo = cv.motion_obj
    assert max(later) <= mo.ink[2] + mo.P + 12, later


# ---------------------------------------------------------------- 负：块印
def _frame_at(mo, durs, k):
    """schedule(0) 第 k 项在 GIF 里是第几帧（和前后一样的帧编码时并成一帧，按开始时间找）。"""
    t = sum(ms for _, ms in mo.schedule(0)[:k])
    acc = 0
    for i, d in enumerate(durs):
        if acc <= t < acc + d:
            return i
        acc += d
    raise AssertionError(t)


def _home(mo):
    """「原位 + 18 px 灰块」那一项（不缩放、不下沉）。"""
    return [i for i, (p, _) in enumerate(mo.schedule(0)) if p and p.get("block") == 18 and not p.get("dy") and "sy" not in p
            and "P" not in p][0]


def _lose(rep="lose", lang="zh", worst=False):
    cv, info, png, frames, durs = _got(rep, lang, worst)
    return cv, cv.motion_obj, frames


@pytest.mark.parametrize("lang,worst", [("zh", False), ("en", True), ("zh", True), ("en", False)])
def test_lose_clearance_at_least_9px(lang, worst):
    """每一帧改到的像素（抬起 / 砸下的字、灰块、擦掉的原位）离障碍（字标、胶囊、元信息、横幅外）≥ 9 px（欧氏距离）。"""
    cv, mo, frames = _lose("lose", lang, worst)
    assert mo.need == 9
    g = M.grow(mo.obs, 9)
    clear = 99
    for i, fr in enumerate(frames):
        ch = _diff(fr, frames[0]).crop((0, 0, g.width, g.height))
        assert not M._hits(ch, g), i
        if ch.getbbox():
            r = 9
            while r < 40 and not M._hits(ch, M.grow(mo.obs, r + 1)):
                r += 1
            clear = min(clear, r)
    assert clear >= 9


@pytest.mark.parametrize("lang,worst", [("zh", False), ("en", True)])
def test_lose_block_is_hard_grey_down_right_and_face_stays_white(lang, worst):
    """灰块那一帧：多出来的灰（≈ #60677A）在字的右下（重心比字低、偏右），硬边（灰的像素大多就是 #60677A 本身）；字面是静态白。"""
    cv, mo, frames = _lose("lose", lang, worst)
    assert min(mo.fg) >= 250
    fr = frames[_frame_at(mo, _got("lose", lang, worst)[4], _home(mo))]
    box = (0, 0, fr.width, mo.ban_b)
    a, b = fr.crop(box), frames[0].crop(box)
    near = lambda c, t: max(abs(u - v) for u, v in zip(c, GREY)) <= t     # noqa: E731
    gm = Image.new("L", a.size, 0)
    grey = [0, 0]
    pts = []
    for i, (pa, pb) in enumerate(zip(a.getdata(), b.getdata())):
        if pa != pb and near(pa, 60):
            grey[0 if near(pa, 6) else 1] += 1
            if near(pa, 6):
                pts.append((i % a.width, i // a.width))
    for xy in pts:
        gm.putpixel(xy, 255)
    assert grey[0] > 2000 and grey[0] > 3 * grey[1], grey                   # 硬边：几乎都是灰本身
    hard = mo.Anp.point([255 if v >= 128 else 0 for v in range(256)])
    ext = Image.new("L", a.size, 0)
    ext.paste(_extrude(hard, 18), mo.box[:2])
    own = Image.new("L", a.size, 0)                                        # 字自己的抗锯齿边：调色板换一格也可能落到灰附近，不算
    own.paste(_nz(mo.A), mo.box[:2])
    out = ImageChops.subtract(ImageChops.subtract(gm, M.grow(ext, 2)), own)
    assert _px(out) <= 20, (_px(out), out.getbbox())                       # 灰只在字的右下挤出去的地方
    up = Image.new("L", a.size, 0)                                         # 反方向（左上）挤：不该有灰
    up.paste(_extrude(hard.transpose(Image.Transpose.ROTATE_180), 18).transpose(Image.Transpose.ROTATE_180), mo.box[:2])
    up = ImageChops.subtract(up, M.grow(ext, 2))
    gm = ImageChops.subtract(gm, own)
    # 灰块和字之间没有缝：字下面 1–3 px（挤出 1…3、去掉字自己的像素和胶囊）几乎全是灰本身
    seam = ImageChops.subtract(_extrude_full(hard, 3, mo.box[:2], a.size), own)
    for kb in mo.keep:
        seam.paste(0, kb)
    assert _px(seam) > 300 and _px(ImageChops.multiply(seam, gm)) >= 0.9 * _px(seam), (_px(seam), _px(ImageChops.multiply(seam, gm)))
    assert _px(up) > 2000 and _px(ImageChops.multiply(gm, up)) <= 20, _px(ImageChops.multiply(gm, up))
    # 字面白：静态里是白字的像素这一帧还是白（灰块在字后面）
    A = mo.A.point([255 if v >= 250 else 0 for v in range(256)])
    face = Image.new("L", fr.size[:1] + (mo.ban_b,), 0)
    face.paste(A, mo.box[:2])
    for kb in mo.keep:                                                     # 胶囊（织唛）后画、盖在字上：那一块每帧是静态
        face.paste(0, kb)
    for xy in list(_sample(face, 400)):
        assert min(fr.getpixel(xy)) >= 245, xy


def _extrude(hard, n=18):
    """硬边字形沿 (0.5, 1) 从 1 挤到 n px 的并集（规格 §3.2；测试自己的实现，不用 report_motion 的参数）。"""
    out = Image.new("L", hard.size, 0)
    for k in range(1, n + 1):
        sh = Image.new("L", hard.size, 0)
        sh.paste(hard, (int(round(k * 0.5)), k))
        out = ImageChops.lighter(out, sh)
    return out


def _extrude_full(hard, n, xy, size):
    out = Image.new("L", size, 0)
    out.paste(_extrude(hard, n), xy)
    return out


def _sample(m, n):
    bb = m.getbbox()
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    out = []
    step = max(1, int((w * h / max(1, _px(m))) ** .5 * (_px(m) / n) ** .5))
    for y in range(bb[1], bb[3], step):
        for x in range(bb[0], bb[2], step):
            if m.getpixel((x, y)):
                out.append((x, y))
    return out


PUNCT = [("zh", False, None, [(875, 261, 905, 292), (1106, 162, 1127, 194)]),     # 原型 test6f 找到的同两块（，。）
         ("en", True, None, 3),                                                  # it. / you. 的句号、away, 的逗号
         ("zh", False, "输！！！", 3), ("zh", False, "？", 1), ("en", False, "?!", 2),
         ("zh", False, "为什么？！答：不知道；算了。", 5)]


@pytest.mark.parametrize("lang,worst,roast,want", PUNCT, ids=["base-zh", "worst-en", "zh-bang", "zh-q", "en-qbang", "zh-mixed"])
def test_no_grey_under_punctuation(lang, worst, roast, want):
    """标点不挤灰块（规格 §3.2 的连通块规则：贴着行底、高宽都 < 0.31 行高的小块）：「，。, .」整块、「！？!?：;」下面那一点。
    只有标点会挤到的地方（别的字的灰块和字外扩 3 px 都不碰）这一帧一个灰像素都没有。"""
    if roast is None:
        cv, info, png, frames, durs = _got("lose", lang, worst)
    else:
        cv, info, png = MC.card("lose", lang, roast=roast, cache=False)
        frames, durs = MC.gif_frames(info["motion"])
    mo = cv.motion_obj
    if isinstance(want, int):
        assert mo is not None and len(mo.punct) == want, mo.punct
    else:                                                                  # 框位置：别的平台差一两个像素
        got = sorted(mo.punct)
        assert len(got) == len(want) and all(abs(a - b) <= (0 if PINNED else 3) for g, w in zip(got, want) for a, b in zip(g, w)), got
    fr = frames[_frame_at(mo, durs, _home(mo))]
    hard = lambda m: m.point([255 if v >= 128 else 0 for v in range(256)])  # noqa: E731
    pm = hard(ImageChops.subtract(mo.A, mo.Anp))
    assert _px(pm) > 30
    only = ImageChops.subtract(_extrude(pm, 18), M.grow(_extrude(hard(mo.Anp), 18), 3))
    only = ImageChops.subtract(only, M.grow(hard(mo.A), 3))
    assert _px(only) > 50                                                  # 确实有一块只有标点会挤到的地方
    full = Image.new("L", fr.size, 0)
    full.paste(only, mo.box[:2])
    full = full.crop((0, 0, fr.width, mo.ban_b))
    a, b = fr.crop((0, 0, fr.width, mo.ban_b)), frames[0].crop((0, 0, fr.width, mo.ban_b))
    greyish = [i for i, (pa, pb, m) in enumerate(zip(a.getdata(), b.getdata(), full.getdata()))
               if m and pa != pb and max(abs(u - v) for u, v in zip(pa, GREY)) <= 40]
    assert not greyish, [(i % a.width, i // a.width) for i in greyish[:10]]


# 规格 §3.3 / §4 的三张负局样张：(smax, 压扁, 下沉, 灰块深度, 271 下刊头 ΔY % 顶点 / 砸下 / 下沉 / 原位 / 退场 1 / 退场 2)
SPEC_LOSE = {("zh", False): (1.137, (1.03, 0.88), 12, 18, (14.5, 9.8, 13.2, 12.0, 9.7, 6.6)),
             ("zh", True): (1.149, (1.03, 0.88), 12, 18, (14.2, 8.5, 11.5, 10.3, 8.3, 5.7)),
             ("en", True): (1.146, (1.04, 1.0), 0, 18, (12.1, 11.9, 10.4, 10.2, 7.8, 5.0))}
# 实现量出来的（钉住）：smax 比原型低一点的两张是刊头亮度封顶（14 %）先到；原型的字层是从导出图抠的、比重画的略暗
GOT_LOSE = {("zh", False): (1.129, (14.1, 10.5, 13.2, 12.6, 10.3, 7.3)),
            ("zh", True): (1.139, (14.1, 9.2, 11.5, 11.0, 9.0, 6.4)),
            ("en", True): (1.15, (13.9, 12.6, 11.1, 10.8, 8.4, 5.4))}


@pytest.mark.parametrize("lang,worst", list(SPEC_LOSE), ids=["base-zh", "worst-zh", "worst-en"])
def test_lose_reference_cards_match_the_spec(lang, worst):
    """MOTION.md 的三张负局样张：smax 在规格 ± 0.01 以内（钉住实测值）、压扁 / 下沉 / 灰块深度和规格一样；抬手两帧按 ease
    0.4 / 0.8；271 下刊头 ΔY 每一拍离钉住的值 ≤ 0.3 个点、离规格 ≤ 2 个点、都 < 15 %。英文最坏卡（胶囊压在第一行上）：
    没有下沉、没有深压扁，砸下 = 1.04 × 1.0。"""
    cv, info, png, frames, durs = _got("lose", lang, worst)
    mo = cv.motion_obj
    smax, sq, land, n, lum_spec = SPEC_LOSE[lang, worst]
    got_s, lum_got = GOT_LOSE[lang, worst]
    if not PINNED:
        assert abs(mo.smax - smax) <= 0.015 and mo.n >= 12 and mo.sq in M.LOSE["squash"] and 0 <= mo.land <= 12, (mo.smax, mo.sq, mo.land, mo.n)
        hb = round(cv.flag["v1"][3] * 3)
        y0 = _head_lum(frames[0], hb)
        assert max(_head_lum(f, hb) / y0 - 1 for f in frames) < 0.15
        return
    assert mo.smax == got_s and abs(mo.smax - smax) <= 0.0105, mo.smax
    assert (mo.sq, mo.land, mo.n) == (sq, land, n)
    s = mo.schedule(0)
    assert [round(p["sx"], 4) for p, _ in s[1:4]] == [round(1 + e * (got_s - 1), 4) for e in (0.4, 0.8, 1.0)]
    assert s[4][0]["sx"] == sq[0] and s[4][0]["sy"] == sq[1] and s[4][0]["dy"] == land and s[5][0]["dy"] == land
    hb = round(cv.flag["v1"][3] * 3)
    y0 = _head_lum(frames[0], hb)
    lum = [(_head_lum(frames[i], hb) / y0 - 1) * 100 for i in range(3, 9)]
    assert all(abs(a - b) <= 0.3 for a, b in zip(lum, lum_got)), [round(v, 2) for v in lum]
    assert all(abs(a - b) <= 2.0 for a, b in zip(lum, lum_spec)) and max(lum) < 15, [round(v, 2) for v in lum]


# ---------------------------------------------------------------- 别的卡一个字节不变
def test_fleece_card_is_static_and_unchanged(monkeypatch):
    """五杀之王（整卡画布）：不走动效（没有拼旗），GIF 和动效全关时逐字节相同。"""
    fames = ("hf_fleece", None, H.OTHER["T3"], None, None)
    cv, info, png = MC.card("win", "zh", fames=fames, dia=True, cache=False)
    assert getattr(cv, "flag", None) is None and cv.motion_obj is None
    monkeypatch.setattr(M, "ENABLED", False)
    cv2, info2, png2 = MC.card("win", "zh", fames=fames, dia=True, cache=False)
    assert png == png2 and info["motion"] == info2["motion"]


@pytest.mark.parametrize("tid", ["hf_couture", "hf_dragon_robe"])
def test_diamond_canvas_flag_cards_keep_the_pr1_gif(tid):
    """钻石画布开着（线上关着）：带钻石层的拼旗卡（F["dia"]）不做动效，照 PR 1 的扫光 + 标志性瞬间（_sig_static 排进停留）。"""
    cv, info, png = MC.card("win", "zh", fames=(tid, None, None, None, None), dia=True, cache=False)
    assert cv.flag and cv.flag.get("dia") and cv.motion_obj is None and not M.applies(cv)
    g = info["gif"]
    assert "motion" not in g and g["loop_ms"] == C.MARK["lead_ms"] + C.MARK["frames"] * C.MARK["frame_ms"] + C.MARK["hold_ms"]
    assert _gif_blocks(info["motion"])[2] == 0


def test_motion_cards_pass_the_keep_cap(monkeypatch):
    """动效卡调色板带 cap = 200（_ident_keep + 动效色 + 语义色超过 255 格时不抛错、给中位切分留格）；PR 1 的卡不带。"""
    seen = []
    real = C._gif_palette

    def spy(*a, **k):
        seen.append(k.get("cap"))
        return real(*a, **k)
    monkeypatch.setattr(C, "_gif_palette", spy)
    MC.card("lose", "zh", cache=False)
    assert seen == [C.GIF_KEEP_CAP]
    seen.clear()
    monkeypatch.setattr(M, "ENABLED", False)
    MC.card("lose", "zh", cache=False)
    assert seen == [None]


@pytest.mark.parametrize("rep", ["win", "lose"])
def test_motion_switch_off_is_the_pr1_gif(rep, monkeypatch):
    """SEAMSTRESS_REPORT_MOTION=0：只回滚动效（PNG 不变，GIF 回到 PR 1 的扫光 + 停留，一直循环）。"""
    cv, info, png = MC.card(rep, "zh")
    monkeypatch.setenv(M.MOTION_ENV, "0")
    cv2, info2, png2 = MC.card(rep, "zh", cache=False)
    assert png2 == png and cv2.motion_obj is None
    g = info2["gif"]
    assert "motion" not in g and g["loop_ms"] == C.MARK["lead_ms"] + C.MARK["frames"] * C.MARK["frame_ms"] + C.MARK["hold_ms"]
    assert _gif_blocks(info2["motion"])[2] == 0
    monkeypatch.setattr(M, "ENABLED", False)
    monkeypatch.delenv(M.MOTION_ENV)
    cv3, info3, png3 = MC.card(rep, "zh", cache=False)
    assert info3["motion"] == info2["motion"]


@pytest.mark.usefixtures("spin_on")
def test_radar_spin_rollback_keeps_the_rotating_gif():
    """雷达轮换开着（SEAMSTRESS_RADAR_SPIN 回滚到叠放之前）：不做动效，GIF 照轮换（有雷达帧、一直循环）。"""
    cv, info, png = MC.card("win", "zh", cache=False)
    assert not cv.radar.get("stack") and cv.motion_obj is None and not M.applies(cv)
    assert "motion" not in info["gif"] and _gif_blocks(info["motion"])[2] == 0


def test_lose_without_roast_keeps_the_pr1_gif():
    """负局没有全队一句话（局内对比那一栏）：不做块印，照 PR 1。"""
    cv, info, png = MC.card("lose", "zh", roast="", cache=False)
    if cv.flag["slot"]["kind"] == "roast":
        pytest.skip("这张夹具没有一句话也出了 roast 栏")
    assert cv.motion_obj is None and "motion" not in info["gif"]


def test_prepare_errors_fall_back_to_pr1(monkeypatch, caplog):
    """动效准备出错：记日志，这张卡照 PR 1 出动图（不丢图）。"""
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(M.Push, "__init__", boom)
    cv, info, png = MC.card("win", "zh", cache=False)
    assert info["motion"] and "motion" not in info["gif"] and cv.motion_obj is None
    assert any("动效" in r.getMessage() for r in caplog.records)


def test_classic_skin_has_no_motion():
    """经典卡（没有拼旗）不走 report_motion：applies 为假。"""
    import test_r13_radar_stack as T
    cv, info, png = T._card("default", "win", "zh", motion="gif")
    assert not getattr(cv, "flag", None) and not M.applies(cv)
    assert "motion" not in info["gif"]


_TITLED = [(t, ("win", "lose")[i % 2], ("zh", "en")[(i // 2) % 2]) for i, t in enumerate(list(H.FIVE) + [H.OTHER[x] for x in sorted(H.OTHER)])]


@pytest.mark.parametrize("tid,rep,lang", _TITLED, ids=[f"{t}-{r}-{l}" for t, r, l in _TITLED])
def test_every_title_fits_tier0_with_one_encode(tid, rep, lang):
    """每个称号当第一名（另带两个别的称号）、胜负 × 中英轮着：动效第 0 档、编码 1 次、≤ 92 %，第 0 帧 = 尾帧，刊头 ΔY ≤ 15 %。"""
    fames = (tid, None, H.FIVE[(H.FIVE.index(tid) + 2) % 5] if tid in H.FIVE else H.FIVE[0], None, H.OTHER[sorted(H.OTHER)[0]])
    cv, info, png = MC.card(rep, lang, fames=fames, cache=False)
    g = info["gif"]
    assert g.get("motion") == rep and g["plan"] == 0 and g["encodes"] == 1, g
    assert g["bytes"] <= M.DROP * C.MAX_BYTES and g["loop_ms"] == M.LOOP_MS
    frames, _ = MC.gif_frames(info["motion"])
    assert ImageChops.difference(frames[0], frames[-1]).getbbox() is None
    hb = round(cv.flag["v1"][3] * 3)
    y0 = _head_lum(frames[0], hb)
    assert max(abs(_head_lum(f, hb) / y0 - 1) for f in frames) <= 0.15


# ---------------------------------------------------------------- 浏览器式缩放（I2：解码后的整帧 LANCZOS 到 271 / 700）
@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_identity_colours_hold_at_browser_sizes(rep, lang, worst):
    """规格 §1.3 I2：GIF 逐帧解码成全彩 → LANCZOS 缩到 271 / 700 宽（不量化），色条 / 图例色签整块框（至少 1 px）的平均色对
    静态 PNG 同法缩小后的同一块 ΔE2000 ≤ 3（271 下 5 个色签全部在查，不再按纯色像素选）。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    st = Image.open(io.BytesIO(png)).convert("RGB")
    els = {k: v for k, v in _elements(cv).items() if not k.startswith("line")}
    assert sum(k.startswith("chip") for k in els) == 5 and sum(k.startswith("bar") for k in els) == 5
    for w in (271, 700):
        k = w / st.width
        h = round(st.height * k)
        ref = st.resize((w, h), Image.LANCZOS)
        boxes = {n: (int(b[0] * k), int(b[1] * k), max(int(b[0] * k) + 1, round(b[2] * k)), max(int(b[1] * k) + 1, round(b[3] * k)))
                 for n, (b, _) in els.items()}
        avg = lambda im, b: tuple(sum(c) / len(c) for c in zip(*im.crop(b).getdata()))   # noqa: E731
        want = {n: _lab8(avg(ref, b)) for n, b in boxes.items()}
        for i, fr in enumerate(frames):
            sm = fr.resize((w, h), Image.LANCZOS)
            for n, b in boxes.items():
                de = PAL.de2000(_lab8(avg(sm, b)), want[n])
                assert de <= 3.0, (w, i, n, round(de, 2))


# ---------------------------------------------------------------- 第 1 档 lean（字面量，规格 §2.1 / §3.3）
def _lean(rep):
    cv, info, *_ = _got(rep, "zh", False)
    mo = cv.motion_obj
    b0 = info["gif"]["bytes"]
    try:
        data, gi = M.gif(cv, mo, int(b0 / 0.92 * 0.97))                     # 第 0 档放不下、第 1 档放得下的预算
    finally:
        mo.tier = 0
    return cv, mo, data, gi


def test_win_lean_tier_push_and_return():
    """胜 lean：5 帧亮带，推 9 / 18 / 27 / 33 / 36，亮带走了以后 28 / 20 / 13 / 7 / 3 回位（300 ms），每帧 60 ms，首帧 450 ms。"""
    cv, mo, data, gi = _lean("win")
    assert gi["plan"] == 1 and gi["encodes"] == 2 and data
    assert mo.schedule(1) == [(150, 9, 60), (560, 18, 60), (980, 27, 60), (1400, 33, 60), (1820, 36, 60),
                              (None, 28, 60), (None, 20, 60), (None, 13, 60), (None, 7, 60), (None, 3, 60)]
    frames, durs = MC.gif_frames(data)
    assert durs == [450] + [60] * 10 + [5950] and sum(durs) == 7000
    assert ImageChops.difference(frames[0], frames[-1]).getbbox() is None


def test_lose_lean_tier_timings():
    """负 lean：静止 500 → 顶点 160 → 砸下 90 → 下沉 90 → 原位 160 → 退场 70 / 70（灰块 18 → 12 → 6），落定 5 860。"""
    cv, mo, data, gi = _lean("lose")
    assert gi["plan"] == 1 and gi["encodes"] == 2 and data
    sch = mo.schedule(1)
    assert [ms for _p, ms in sch] == [500, 160, 90, 90, 160, 70, 70]
    assert [(p or {}).get("block", 0) for p, _ in sch] == [0, 0, 18, 18, 18, 12, 6]
    assert sch[1][0]["sx"] == mo.smax and "block" not in sch[1][0]
    frames, durs = MC.gif_frames(data)
    assert durs == [500, 160, 90, 90, 160, 70, 70, 5860]
    assert ImageChops.difference(frames[0], frames[-1]).getbbox() is None


# ---------------------------------------------------------------- 笔画宽（规格 §3.2：每帧 ≥ 静止）
@pytest.mark.parametrize("lang,worst", [("zh", False), ("en", False)])
def test_slam_stroke_is_not_thinner_than_static(lang, worst):
    """砸下（1.03 × 0.88 压扁）和下沉两帧的笔画宽（2 × 面积 / 周长，量像素）≥ 静止：解码后的 GIF 帧上量一遍；再把这两帧按
    同样的参数不带灰块画出来量白字自己（灰块的抗锯齿会让量出来的笔画偏粗，盖住压扁变细；不加粗时实测 6.51 < 静止 6.72）。"""
    cv, info, png, frames, durs = _got("lose", lang, worst)
    mo = cv.motion_obj
    w0 = mo.stroke(frames[0])
    assert 6 < w0 < 12, w0
    for k in (4, 5):                                                        # schedule(0)：砸下、下沉
        w = mo.stroke(frames[_frame_at(mo, durs, k)])
        assert w >= w0, (k, w, w0)
    ws = mo.stroke(mo.static)
    for p in mo.geo(mo.n)[:2]:
        w = mo.stroke(mo.compose(**dict(p, block=0)))
        assert w >= ws, (p, w, ws)


# ---------------------------------------------------------------- 解几何：粗一档只放过、不错杀；s 的搜索不靠单调
_LONG_EN = "Nobody came to the fight, nobody pushed the tower, and twelve thousand gold behind is a team effort."


@pytest.mark.parametrize("lang,worst,roast", [("zh", False, None), ("en", True, None), ("en", True, _LONG_EN)],
                         ids=["base-zh", "worst-en", "worst-en-long"])
def test_coarse_prefilter_never_rejects_what_fits(lang, worst, roast):
    """粗一档（÷ 3）拒掉的 ⇒ 导出 px 也放不下：支点网格每隔几点 × 抬手 s / 压扁表 / 下沉，r = need 和 need + 3 都量。
    （PR 189 审查：胶囊在粗一档按「有墨就算」取，贴着胶囊的字永远「撞上」，英文最坏卡所有支点在 s = 1.001 就被拒、smax 1.0。）"""
    if roast is None:
        cv, *_ = _got("lose", lang, worst)
    else:
        cv, *_ = MC.card("lose", lang, worst, roast=roast, cache=False)
    mo = cv.motion_obj
    pts = [P for (fx, fy), P in mo.grid() if round(fx * 20) % 4 == 0 and round(fy * 10) % 3 == 0]
    shapes = [(s, s, 0) for s in (1.001, 1.02, 1.05, 1.1, 1.15)] + [(a, b, d) for a, b in M.LOSE["squash"] for d in (0, 12)] + \
        [(1.0, 1.0, 6), (1.0, 1.0, 12)]
    rejected = 0
    for r in (mo.need, mo.need + 3):
        for P in pts:
            for sx, sy, d in shapes:
                if not mo.fits(sx, sy, P, d, r=r, coarse=True):
                    rejected += 1
                    assert not mo.fits(sx, sy, P, d, r=r), (r, P, sx, sy, d)
    assert rejected > 0 if mo.keep else True


def test_solve_lift_keeps_pivots_that_fail_just_above_1():
    """支点 B 在 s = 1.001 放不下、1.03 … 1.12 放得下（贴着胶囊的字：一放大就离开胶囊）；支点 A 只能到 1.02。解出来要选 B。"""
    from types import SimpleNamespace
    okA = lambda s: s <= 1.02                                              # noqa: E731
    okB = lambda s: s <= 1.0 + 1e-9 or 1.03 <= s <= 1.12                   # noqa: E731
    o = SimpleNamespace(r0=9, grid=lambda: iter([((0.0, 0.0), (0.0, 0.0)), ((1.0, 0.0), (1.0, 0.0))]),
                        fits=lambda sx, sy, P, dy=0, r=None, coarse=False: (okB if P[0] else okA)(round(sx, 6)))
    o.lift = lambda P, hi, coarse, n=8: M.Slam.lift(o, P, hi, coarse, n)
    (s, _room, _c), P = M.Slam.solve_lift(o)
    assert P == (1.0, 0.0) and 1.115 <= s <= 1.12, (P, s)


def test_lift_search_is_robust_to_non_monotone_fits():
    """放不放得下对 s 不单调（贴着胶囊 / 凹进去的障碍）：s 小的时候放不下、大一点又放得下。lift 不从 1 往上二分，
    返回的 s 一定量过（顶点和抬手两帧都放得下）。"""
    import random
    from types import SimpleNamespace

    def stub(ok):
        return SimpleNamespace(fits=lambda sx, sy, P, coarse=False: ok(round(sx, 6)))
    holes = lambda s: s <= 1.0 + 1e-9 or 1.03 <= s <= 1.11                  # noqa: E731
    o = stub(holes)
    s = M.Slam.lift(o, (0, 0), 1.15, False)
    assert 1.105 <= s <= 1.11 and holes(s) and all(holes(1 + e * (s - 1)) for e in (0.4, 0.8)), s
    # 二分停在一个放得下的 s 上、取到 0.001 以后反而放不下：退回量过的那一档（1.1），不返回没量过的 1.106
    win = lambda s: s < 1.09 or abs(s - 1.1) < 1e-9 or 1.10625 - 1e-9 <= s <= 1.1065   # noqa: E731
    s = M.Slam.lift(stub(win), (0, 0), 1.15, False)
    assert win(s) and s == 1.1, s
    rng = random.Random(5)
    for _ in range(200):
        cuts = sorted(rng.uniform(1.0, 1.16) for _ in range(rng.randint(1, 6)))
        ok = lambda s, c=cuts: s <= 1.0 + 1e-9 or sum(s >= x for x in c) % 2 == 1   # noqa: E731
        s = M.Slam.lift(stub(ok), (0, 0), 1.15, False)
        assert s == 1.0 or (ok(s) and all(ok(1 + e * (s - 1)) for e in (0.4, 0.8))), (cuts, s)


# ---------------------------------------------------------------- 退化：几何照样守规矩；太弱的照 PR 1
_R = "这把不是对面赢的，是你们送的。"
_DEGRADED = [("zh", True, "别怪队友，队友也在怪你，大家都一样，下把再说吧。", dict(n=17, land=12)),
             ("en", False, "Before blaming, look at yourself.", dict(n=18, land=3)),
             ("en", True, "Not one objective. Not a taste.", dict(smax=1.0, land=0, sq=(1.04, 1.0))),
             ("zh", False, _R * 2, dict(n=10, land=12))]


@pytest.mark.parametrize("lang,worst,roast,want", _DEGRADED, ids=["n17", "land3", "smax1", "n10"])
def test_degraded_cards_keep_the_geometry(lang, worst, roast, want, monkeypatch):
    """解几何退让过的卡（灰块 < 18、下沉 < 12、抬不起来）：先关掉退化下限，量帧——每帧改到的像素离障碍 ≥ 9 px、只在横幅里、
    尾帧 = 第 0 帧，时长 = 时间表（和前一帧相同的帧并掉）。"""
    monkeypatch.setitem(M.LOSE, "floor", None)
    cv, info, png = MC.card("lose", lang, worst, roast=roast, cache=False)
    mo = cv.motion_obj
    assert mo is not None, roast
    if PINNED:
        assert {k: getattr(mo, k) for k in want} == want, (mo.smax, mo.sq, mo.land, mo.n)
    else:                                                                  # 别的平台：照样是退化的那一种
        lim = {"smax": 1.08, "n": 18, "land": 12}
        assert all(getattr(mo, k) < lim[k] for k, v in want.items() if k in lim and v < lim[k]), (mo.smax, mo.sq, mo.land, mo.n)
    frames, durs = MC.gif_frames(info["motion"])
    assert ImageChops.difference(frames[0], frames[-1]).getbbox() is None and sum(durs) == 7000
    want_d, last = [], None
    for fr, ms in mo.frames(0):
        fr = mo.static if fr is None else fr
        if want_d and ImageChops.difference(fr, last).getbbox() is None:
            want_d[-1] += ms
        else:
            want_d.append(ms)
        last = fr
    assert durs == want_d + [7000 - sum(want_d)]
    g = M.grow(mo.obs, 9)
    W = frames[0].width
    for i, fr in enumerate(frames):
        d = _diff(fr, frames[0])
        bb = d.getbbox()
        assert bb is None or (bb[0] >= 9 and bb[1] >= 9 and bb[2] <= W - 8 and bb[3] <= mo.ban_b), (i, bb)
        assert not M._hits(d.crop((0, 0, g.width, g.height)), g), i


def test_weak_slam_floor_literals():
    """退化下限（压测真句子池定的）：smax < 1.08、灰块 < 12 px、或者既不压扁也不下沉 → 不做动效。"""
    from types import SimpleNamespace
    assert M.LOSE["floor"] == {"smax": 1.08, "n": 12}
    ok = dict(smax=1.08, n=12, sq=(1.03, 0.88), land=12)

    def weak(**kw):
        return M.Slam.weak(SimpleNamespace(**dict(ok, **kw)))
    assert weak() is None
    assert weak(smax=1.079) and weak(n=11) and weak(sq=(1.0, 1.0), land=0)
    assert weak(sq=(1.0, 1.0), land=3) is None and weak(sq=(1.04, 1.0), land=0) is None


@pytest.mark.parametrize("lang,worst,roast", [("zh", False, _R * 2), ("en", True, "Not one objective. Not a taste."),
                                              ("zh", False, "龙和先锋，对面全收，不用排队。")], ids=["n10", "smax1", "pool-1.027"])
def test_weak_slams_fall_back_to_the_pr1_gif(lang, worst, roast, caplog):
    """块印太弱（灰块 10 px / 抬不起来 / 真句子池里抬到 1.027 的那句）：不做动效，照 PR 1 出动图（扫光 + 停留、一直循环），记日志。"""
    import logging
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    cv, info, png = MC.card("lose", lang, worst, roast=roast, cache=False)
    assert cv.flag["slot"]["kind"] == "roast" and cv.motion_obj is None
    g = info["gif"]
    assert info["motion"] and "motion" not in g and g["loop_ms"] == C.MARK["lead_ms"] + C.MARK["frames"] * C.MARK["frame_ms"] + C.MARK["hold_ms"]
    assert _gif_blocks(info["motion"])[2] == 0
    assert any("块印太弱" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- 出图 / 编码出错：照 PR 1 出动图
@pytest.mark.parametrize("where", ["plan", "encode"])
def test_motion_gif_errors_fall_back_to_pr1(where, monkeypatch, caplog):
    """report_motion.gif 里出错（排时间线 / 编码）：不丢动图，这张卡照 PR 1 出（扫光 + 停留、一直循环），记 warning。"""
    if where == "plan":
        monkeypatch.setattr(M.Motion, "plan", lambda self, tier: 1 / 0)
    else:
        real = C._gif_encode

        def enc(cv, *a, **k):
            if getattr(cv, "motion_fx", None) is not None:
                raise MemoryError("boom")
            return real(cv, *a, **k)
        monkeypatch.setattr(C, "_gif_encode", enc)
    cv, info, png = MC.card("lose", "zh", cache=False)
    assert png and info["motion"] and cv.motion_obj is not None
    g = info["gif"]
    assert "motion" not in g and g["loop_ms"] == C.MARK["lead_ms"] + C.MARK["frames"] * C.MARK["frame_ms"] + C.MARK["hold_ms"]
    assert _gif_blocks(info["motion"])[2] == 0
    assert getattr(cv, "motion_fx", None) is None and getattr(cv, "gif_colors", None) in (None, [], ())
    assert any("动效出图出错" in r.getMessage() for r in caplog.records)
