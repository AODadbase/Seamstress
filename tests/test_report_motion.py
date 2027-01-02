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
import math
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


def _pixels(im) -> list:
    """逐像素的值（L → int，RGB → 元组），同 Image.getdata（Pillow 14 删掉）；Pillow ≥ 10 都能用。"""
    raw, n = im.tobytes(), len(im.getbands())
    return list(raw) if n == 1 else [tuple(raw[i:i + n]) for i in range(0, len(raw), n)]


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
    d = _pixels(im.crop(box))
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
        d = _pixels(st.crop(box))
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


# 胶囊（织唛）框：Motion.__init__ 把整框记成「后画的」（fixed.paste(255, kb)）→ live 不含这一框，每帧从静态图贴回。
# 去掉那一行：框里和重画那一条碰巧一样的像素（FIX_PAD 边、胶囊底色）就进了 live，胜局扫光带扫过去（423 / 1 334 px）、
# 负局一句话压着胶囊（字框和织唛框重叠），砸下 / 下沉那几帧改到框里；别的测试都量不出（字形 vis 已经不进胶囊）。
# 负局那张：PR 197 以后最坏样张（和真句子池 152 张带胶囊的卡）的字框都不再碰织唛框（英文最坏卡胶囊挪到「全队」那一行，字框顶 89 >
# 织唛框底 83），换成一句第一行排满整条宽、第二行短的英文：胶囊留在原处（不挪），第二行在它左边，字框把织唛框整个罩住，
# 块印的灰块往右下挤、抬手放大都改到织唛框里。Pillow 带不带 libraqm（Windows / macOS 的 wheel）都是 28u、同样断成两行。
# （胶囊挪到「全队」那一行、字框只靠抬手余量碰到织唛框的那种句子抓不到去掉这一行：框里没有一帧改到。）
_CAPSULE = [("win", "en", None), ("lose", "en", "no sense: no one ever came across once."), ("win", "zh", None)]


@pytest.mark.parametrize("rep,lang,roast", _CAPSULE, ids=["win-en", "lose-en-overlap", "win-zh"])
def test_capsule_box_is_static_in_every_frame(rep, lang, roast):
    """胶囊卡（最坏样张）：每一帧织唛框里的像素和静态卡逐像素相同（编码前的 RGB 帧对 cv.out；解码后的 GIF 帧对第 0 帧，
    第 0 帧 = 静态 PNG 见 test_frame0_and_tail_are_the_static_png）。"""
    if roast is None:
        cv, info, png, frames, _ = _got(rep, lang, True)
    else:
        cv, info, png = MC.card(rep, lang, True, roast=roast, cache=False)
        frames, _ = MC.gif_frames(info["motion"])
    mo = cv.motion_obj
    assert mo is not None and mo.keep
    if rep == "lose":                                                      # 这一张的一句话就在胶囊旁边动：字框和织唛框重叠
        assert not cv.flag.get("cap_moved")
        kb, b = mo.keep[0], mo.box
        assert b[0] < kb[2] and kb[0] < b[2] and b[1] < kb[3] and kb[1] < b[3], (b, kb)
    raw = [fr for fr, _ in mo.seq[mo.tier] if fr is not None]
    assert len(raw) >= 8
    for name, seq, ref in (("raw", raw, mo.static), ("gif", frames, frames[0])):
        for i, fr in enumerate(seq):
            for kb in mo.keep:
                assert ImageChops.difference(fr.crop(kb), ref.crop(kb)).getbbox() is None, (name, i, kb)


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
    for i, (pa, pb) in enumerate(zip(_pixels(a), _pixels(b))):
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
    # 编码前的这一帧（出帧的结果）：整块字面逐像素 ≥ 250（全量，不抽样）
    k = _home(mo)
    raw = [mo.static if f is None else f for f, _ in mo.frames(0)][k]
    fb = face.getbbox()
    rl, fl = raw.load(), face.load()
    low = [(x, y) for y in range(fb[1], fb[3]) for x in range(fb[0], fb[2]) if fl[x, y] and min(rl[x, y]) < 250]
    assert not low, low[:10]
    # 解码后的 GIF 帧：抽样的字面 ≥ 245。编码的近色沿用（charts.GIF_CARRY = 10：过渡帧里和上一帧差 ≤ 10 的像素沿用上一帧的色号）
    # 会把上一帧（砸下 / 下沉）字面里的 244 留在这里：那样的点必须和上一帧逐位相同、离编码前 ≤ 10，且只占抽样的 5 % 以内。
    # （PR 197 以后英文最坏卡抽样正好落到一个：(1239, 162) 编码前 254、GIF 244，上一帧 244。）
    i = _frame_at(mo, _got("lose", lang, worst)[4], k)
    prev = frames[i - 1]
    pts = list(_sample(face, 400))
    carried = []
    for xy in pts:
        px = fr.getpixel(xy)
        if min(px) >= 245:
            continue
        assert px == prev.getpixel(xy) and all(abs(a - b) <= 10 for a, b in zip(px, raw.getpixel(xy))), (xy, px, prev.getpixel(xy))
        carried.append(xy)
    assert len(carried) * 20 <= len(pts), carried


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


PUNCT = [("zh", False, None, [(1067, 215, 1087, 245), (1499, 205, 1527, 235)]),    # 同两块（，。）；PR 197 以后这一句 30u 一行（原型 / PR 193：
         #   32u 两行，test6f 找到的 (875, 261, 905, 292)、(1106, 162, 1127, 194)）
         ("en", True, None, 3),                                                  # it. / you. 的句号、away, 的逗号
         ("zh", False, "输！！！", 3), ("zh", False, "？", 1), ("en", False, "?!", 2),
         ("zh", False, "为什么？！答：不知道；算了。", 5),
         # 连字符、间隔号顶边在行高 51 % 处（punct_low 0.45 以下才算标点：PR 189 第三轮审查的 K6 把它改成 0.6 没被发现）
         ("zh", False, "他说·好-吧～", 2), ("en", False, "x - y · z ~ w", 2)]


@pytest.mark.parametrize("lang,worst,roast,want", PUNCT, ids=["base-zh", "worst-en", "zh-bang", "zh-q", "en-qbang", "zh-mixed", "zh-dash-dot",
                                                               "en-dash-dot"])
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
    greyish = [i for i, (pa, pb, m) in enumerate(zip(_pixels(a), _pixels(b), _pixels(full)))
               if m and pa != pb and max(abs(u - v) for u, v in zip(pa, GREY)) <= 40]
    assert not greyish, [(i % a.width, i // a.width) for i in greyish[:10]]


# 规格 §3.3 / §4 的三张负局样张：(smax, 压扁, 下沉, 灰块深度, 271 下刊头 ΔY % 顶点 / 砸下 / 下沉 / 原位 / 退场 1 / 退场 2)
SPEC_LOSE = {("zh", False): (1.137, (1.03, 0.88), 12, 18, (14.5, 9.8, 13.2, 12.0, 9.7, 6.6)),
             ("zh", True): (1.149, (1.03, 0.88), 12, 18, (14.2, 8.5, 11.5, 10.3, 8.3, 5.7)),
             ("en", True): (1.146, (1.04, 1.0), 0, 18, (12.1, 11.9, 10.4, 10.2, 7.8, 5.0))}
# 实现量出来的（钉住）：(smax, (压扁, 下沉, 灰块), 刊头 ΔY)。smax 比原型低一点的那张是刊头亮度封顶（14 %）先到；原型的字层是从导出图
# 抠的、比重画的略暗。PR 197（一句话离「全队」≥ 32 px）以后两张中文卡都是 30u（基本一行、最坏两行；原型 32u 两行），
# 砸下 / 下沉 / 灰块还是规格值（PR 193 时 smax 1.129 / 1.139）。英文最坏卡：PR 193（一句话让开织唛）排成两行 23u 顶齐、
# 整句在胶囊左边；PR 197 以后胶囊挪到「全队」那一行右端、一句话 28u 两行，版面和原型（28u 两行、胶囊压在第一行上 → 没有下沉、
# 砸下 1.04 × 1.0）不同了，砸下 / 下沉照常（1.03 × 0.88、下沉 12，PR 193 时 11），只有 smax 和 < 15 % 还和规格比。
GOT_LOSE = {("zh", False): (1.132, ((1.03, 0.88), 12, 18), (14.04, 11.13, 13.22, 12.68, 10.49, 7.47)),
            ("zh", True): (1.149, ((1.03, 0.88), 12, 18), (14.09, 9.33, 11.41, 10.9, 9.03, 6.47)),
            ("en", True): (1.15, ((1.03, 0.88), 12, 18), (13.79, 9.39, 12.12, 11.65, 8.99, 5.83))}
PROTO_LAYOUT = {("zh", False), ("zh", True)}                               # 版面和原型一样的样张（砸下 / 下沉 / 亮度逐拍和规格比）
# （PR 197 以后两张中文卡的字号 / 行数和原型不同了，砸下 / 下沉 / 灰块和亮度逐拍仍在规格的范围里，照样和规格比）


@pytest.mark.parametrize("lang,worst", list(SPEC_LOSE), ids=["base-zh", "worst-zh", "worst-en"])
def test_lose_reference_cards_match_the_spec(lang, worst):
    """MOTION.md 的三张负局样张：smax 在规格 ± 0.01 以内（钉住实测值）、压扁 / 下沉 / 灰块深度和规格一样；抬手两帧按 ease
    0.4 / 0.8；271 下刊头 ΔY 每一拍离钉住的值 ≤ 0.3 个点、离规格 ≤ 2 个点、都 < 15 %。英文最坏卡：PR 193 / 197 以后一句话让开了胶囊，
    版面和原型不同（见 GOT_LOSE），压扁 / 下沉 / 刊头 ΔY 钉实现的值，只有 smax 和 < 15 % 还和规格比。"""
    cv, info, png, frames, durs = _got("lose", lang, worst)
    mo = cv.motion_obj
    smax, sq, land, n, lum_spec = SPEC_LOSE[lang, worst]
    got_s, got_geo, lum_got = GOT_LOSE[lang, worst]
    proto = (lang, worst) in PROTO_LAYOUT
    if proto:
        assert got_geo == (sq, land, n)
    if not PINNED:
        assert abs(mo.smax - smax) <= 0.015 and mo.n >= 12 and mo.sq in M.LOSE["squash"] and 0 <= mo.land <= 12, (mo.smax, mo.sq, mo.land, mo.n)
        if lang == "zh":                                                   # 中文两张离障碍余量大（13–16 px），压扁 / 下沉 / 灰块各平台都是规格值
            assert (mo.sq, mo.land, mo.n) == (sq, land, n), (mo.sq, mo.land, mo.n)
        hb = round(cv.flag["v1"][3] * 3)
        y0 = _head_lum(frames[0], hb)
        assert max(_head_lum(f, hb) / y0 - 1 for f in frames) < 0.15
        return
    assert mo.smax == got_s and abs(mo.smax - smax) <= 0.0105, mo.smax
    assert (mo.sq, mo.land, mo.n) == got_geo, (mo.sq, mo.land, mo.n)
    sq, land, n = got_geo
    s = mo.schedule(0)
    assert [round(p["sx"], 4) for p, _ in s[1:4]] == [round(1 + e * (got_s - 1), 4) for e in (0.4, 0.8, 1.0)]
    assert s[4][0]["sx"] == sq[0] and s[4][0]["sy"] == sq[1] and s[4][0]["dy"] == land and s[5][0]["dy"] == land
    hb = round(cv.flag["v1"][3] * 3)
    y0 = _head_lum(frames[0], hb)
    lum = [(_head_lum(frames[i], hb) / y0 - 1) * 100 for i in range(3, 9)]
    assert all(abs(a - b) <= 0.3 for a, b in zip(lum, lum_got)), [round(v, 2) for v in lum]
    assert max(lum) < 15 and (not proto or all(abs(a - b) <= 2.0 for a, b in zip(lum, lum_spec))), [round(v, 2) for v in lum]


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
        avg = lambda im, b: tuple(sum(c) / len(c) for c in zip(*_pixels(im.crop(b))))   # noqa: E731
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


_N11 = "团战没人来，推塔没人去，经济落后一万二，这把真的是集体送的。"
# 胶囊卡都要有粗拒（rejected > 0）。_LONG_EN 带胶囊原来在这里：PR 193 以后这一句排在胶囊左边，粗一档一次都不拒了，换成
# 「Your lead became their highlight reel.」（真句子池那一句加了一个词，带胶囊：257 次粗拒，170 次是胶囊那一项拒的）
_INV = [("zh", False, None), ("en", True, None), ("en", True, "Your lead became their highlight reel."), ("zh", True, _N11),
        ("en", True, "Every objective. No line, no wait.")]
_INV_SLOW = [("zh", True, None), ("en", True, "Not one objective. Not a taste."),
             ("zh", True, "这把不是对面赢的，是你们送的。" * 3), ("zh", True, "WWWWWWWWWWWWWWWWWWWWWWWW"), ("en", True, "W" * 60),
             ("en", True, "jjjjjjj ggggggg yyyyyy qqqqq pppp"), ("zh", True, "ÅÉÎ ąę 測試 テスト 테스트"), ("en", False, _LONG_EN),
             ("zh", False, "龙和先锋，对面全收，不用排队。")]


def _coarse_sound(lang, worst, roast, dense):
    """粗一档（÷ 3）拒掉的 ⇒ 导出 px 也放不下：支点网格（dense：隔一个取一个，否则斜着五个取一个：每一列、每一行都有）× 抬手 s（dense：梯子的每一档、
    抬手两帧、中间值）/ 压扁表 × 下沉 / 整句下沉，r = need、need + 3（dense 再加 need + 12）。→ 粗拒次数。"""
    if roast is None:
        cv, *_ = _got("lose", lang, worst)
    else:
        cv, *_ = MC.card("lose", lang, worst, roast=roast, cache=False)
    mo = cv.motion_obj
    if mo is None:                                                         # 太弱（照 PR 1）的卡：关掉下限再解一遍
        import unittest.mock as um
        with um.patch.dict(M.LOSE, {"floor": None}):
            cv, *_ = MC.card("lose", lang, worst, roast=roast, cache=False)
        mo = cv.motion_obj
    pts = [P for i, ((fx, fy), P) in enumerate(mo.grid()) if (i % 2 == 0 if dense else (round(fx * 20) + 2 * round(fy * 10)) % 5 == 0)]
    lift = sorted({1.001, 1.02, 1.05, 1.1, 1.15} | (set(M.LADDER) | {1 + (a - 1) * e for a in (1.1, 1.15) for e in M.LOSE["ease"]}
                                                    | {1.0 + k / 200 for k in range(1, 30, 4)} if dense else set()))
    shapes = [(v, v, 0) for v in lift] + [(a, b, d) for a, b in M.LOSE["squash"] for d in ((0, 6, 12) if dense else (0, 12))] + \
        [(1.0, 1.0, d) for d in ((3, 6, 9, 12) if dense else (6, 12))]
    rejected = 0
    for r in ((mo.need, mo.need + 3, mo.need + 12) if dense else (mo.need, mo.need + 3)):
        for P in pts:
            for sx, sy, d in shapes:
                if not mo.fits(sx, sy, P, d, r=r, coarse=True):
                    rejected += 1
                    assert not mo.fits(sx, sy, P, d, r=r), (r, P, sx, sy, d)
    return mo, rejected


@pytest.mark.parametrize("lang,worst,roast", _INV, ids=["base-zh", "worst-en", "worst-en-reel", "worst-zh-n11", "worst-en-objective"])
def test_coarse_prefilter_never_rejects_what_fits(lang, worst, roast):
    """粗一档只会放过、不会错杀（solve_lift / drop 的剪枝靠它）。PR 189 第一轮审查：胶囊在粗一档按「有墨就算」取，英文最坏卡
    所有支点在 s = 1.001 就被拒；第二轮：胶囊往里只收 1 格不够（胶囊卡 147 / 138 841 次错杀，「团战没人来…」带胶囊 300 次），
    现在收 KEEP_IN = 2 格。"""
    mo, rejected = _coarse_sound(lang, worst, roast, dense=False)
    assert rejected > 0 if mo.keep else True


@pytest.mark.parametrize("roast", ["五个人合力浪输一把优势局。", "集体刮痧，对面通体舒畅。"])
def test_coarse_prefilter_short_line_every_pivot(roast):
    """短的一行中文（没有胶囊）：全部 231 个支点 × 抬手顶点 / 第二帧附近的 s × 两种 r。障碍那一侧少算的半径（COARSE_R = 2 格）
    少一格就会错杀（压测 60 张卡 6 次，都在 r = need + 3、s 1.12–1.15）：粗一档拒掉的导出 px 也一定放不下。"""
    cv, *_ = MC.card("lose", "zh", False, roast=roast, cache=False)
    mo = cv.motion_obj
    rejected = 0
    for _f, P in mo.grid():
        for v in (1.1, 1.12, 1.125, 1.15):
            for r in (mo.need, mo.need + 3):
                if not mo.fits(v, v, P, r=r, coarse=True):
                    rejected += 1
                    assert not mo.fits(v, v, P, r=r), (r, P, v)
    assert rejected > 0


@pytest.mark.slow
@pytest.mark.parametrize("lang,worst,roast", _INV + _INV_SLOW)
def test_coarse_prefilter_never_rejects_what_fits_dense(lang, worst, roast):
    """同上，全部支点 × 密的 s / 下沉 / 余量（慢档，Linux 的 hof-identity job 跑）：胶囊卡、对抗文本、两种 r 都 0 次错杀。"""
    mo, rejected = _coarse_sound(lang, worst, roast, dense=True)
    assert rejected > 0


def _brute_lift(mo):
    """fine-only：231 个支点每个都按导出 px 解（r0 = need + pad，都抬不起来再按 need），取最大的 s。"""
    for r0 in (mo.need + M.LOSE["pad"], mo.need):
        mo.r0, mo._last = r0, None
        b = max(mo.lift(P, M.LOSE["s_cap"], False) for _f, P in mo.grid())
        if b > 1.0 + 1e-3:
            return b, r0
    return 1.0, mo.need


def _brute_drop(mo):
    pts = sorted(mo.grid(), key=lambda t: (-t[0][1], abs(t[0][0] - .5)))
    return next(((sq, P) for sq in M.LOSE["squash"] for _f, P in pts if mo.fits(sq[0], sq[1], P, mo.land)), ((1.0, 1.0), None))


_BRUTE = [("zh", False, "龙和先锋，对面全收，不用排队。"), ("en", True, "Not one objective. Not a taste."), ("zh", True, _N11)]
_BRUTE_SLOW = [("zh", False, None), ("zh", True, None), ("en", True, None), ("en", True, "Over so fast the loading screen felt longer."),
               ("en", True, "Every objective. No line, no wait."), ("zh", False, "进场挨打，出场挨骂，中间在复活。"),
               ("zh", True, "这把不是对面赢的，是你们送的。" * 3), ("en", True, "W" * 60), ("en", False, _LONG_EN)]


def _solver_vs_brute(lang, worst, roast):
    import unittest.mock as um
    with um.patch.dict(M.LOSE, {"floor": None}):                          # 太弱的卡也解完（压扁 / 下沉照样比）
        cv, *_ = MC.card("lose", lang, worst, roast=roast, cache=False) if roast is not None else _got("lose", lang, worst)
    mo = cv.motion_obj
    got = (mo.smax_geo, mo.r0, mo.sq, mo.sq_pivot, mo.land)
    b, r0 = _brute_lift(mo)
    assert (got[0], got[1]) == (b, r0), (got, b, r0)
    mo.r0 = got[1]
    sq, P = _brute_drop(mo)
    assert sq == got[2] and (P is None or P == got[3]), (got, sq, P)
    return mo


@pytest.mark.parametrize("lang,worst,roast", _BRUTE, ids=["pool-zh-longhe", "pool-en-objective", "worst-zh-n11"])
def test_solver_matches_fine_only_brute_force(lang, worst, roast):
    """分支定界解出来的抬手 s、压扁形状 / 支点，和 231 个支点全按导出 px 穷举（审查的 fine-only 暴力）逐位相同。
    前两张是 PR 189 第二轮审查找到的、原来只验前 18 个候选而错过 1.10 / 1.13 的真句子池卡。"""
    mo = _solver_vs_brute(lang, worst, roast)
    if roast in ("龙和先锋，对面全收，不用排队。", "Not one objective. Not a taste."):
        assert mo.smax_geo >= 1.10 and not mo.weak(), (mo.smax_geo, mo.weak())


@pytest.mark.slow
@pytest.mark.parametrize("lang,worst,roast", _BRUTE_SLOW)
def test_solver_matches_fine_only_brute_force_more(lang, worst, roast):
    _solver_vs_brute(lang, worst, roast)


def _solver_stub(grid, fine, coarse_extra=lambda P, s: False, rmax=lambda P, s: 8):
    """solve_lift 用的假 Slam：fine(P, s) = 导出 px 放不放得下；粗一档 = 导出 px ∨ coarse_extra（只会多放过，同真粗一档）；
    余量：r ≤ r0 + rmax(P, s) 放得下（粗一档多 2）。"""
    from types import SimpleNamespace
    o = SimpleNamespace(r0=9)
    o.grid = lambda: iter(grid)

    def fits(sx, sy, P, dy=0, r=None, coarse=False):
        s, r = round(sx, 6), (o.r0 if r is None else r)
        if coarse:
            return (fine(P, s) or coarse_extra(P, s)) and r <= o.r0 + rmax(P, s) + 2
        return fine(P, s) and r <= o.r0 + rmax(P, s)
    o.fits = fits
    o.lift = lambda P, hi, coarse, n=8, bound=False: M.Slam.lift(o, P, hi, coarse, n, bound)
    o.room = lambda s, P, coarse=False: M.Slam.room(o, s, P, coarse)
    return o


def _exhaustive(o):
    """fine-only 穷举：每个支点按导出 px 解 s 和余量，同 solve_lift 的键取最大。"""
    best = None
    for i, (f, P) in enumerate(o.grid()):
        s = M.Slam.lift(o, P, M.LOSE["s_cap"], False)
        if s <= 1.001:
            continue
        k = (s, M.Slam.room(o, s, P), -abs(f[0] - .5) - abs(f[1] - .5), -i)
        best = max(best, (k, P)) if best else (k, P)
    return best


def test_solve_lift_keeps_pivots_that_fail_just_above_1():
    """支点 B 在 s = 1.001 放不下、1.03 … 1.12 放得下（贴着胶囊的字：一放大就离开胶囊）；支点 A 只能到 1.02。解出来要选 B。"""
    okA = lambda s: s <= 1.02                                              # noqa: E731
    okB = lambda s: s <= 1.0 + 1e-9 or 1.03 <= s <= 1.12                   # noqa: E731
    o = _solver_stub([((0.0, 0.0), (0.0, 0.0)), ((1.0, 0.0), (1.0, 0.0))], lambda P, s: (okB if P[0] else okA)(s))
    (s, _room, _c, _i), P = M.Slam.solve_lift(o)
    assert P == (1.0, 0.0) and 1.115 <= s <= 1.12, (P, s)


def test_solve_lift_finds_the_best_pivot_however_low_coarse_ranks_it():
    """分支定界（PR 189 第二轮审查：只验粗一档前 12 + 6 名，真句子池里最好的支点排在第 62 名，8 张卡因此退回 PR 1）。
    粗一档对 80 个支点都乐观（说 1.15 放得下），导出 px 只有网格最后一个支点能到 1.12，其余 ≤ 1.03：照样选中它；
    随机的非单调放得下 / 粗一档乐观 / 余量：结果和 fine-only 穷举逐位相同；粗一档的上界分得开时不用把支点都验一遍。"""
    import random
    grid = [((i / 9, j / 7), (float(i), float(j))) for i in range(10) for j in range(8)]
    last = grid[-1][1]
    o = _solver_stub(grid, lambda P, s: s <= (1.12 if P == last else 1.03), coarse_extra=lambda P, s: True)
    best = M.Slam.solve_lift(o)
    assert best[1] == last and 1.115 <= best[0][0] <= 1.12 and best == _exhaustive(o), best
    rng = random.Random(189)
    for t in range(60):
        cuts = {P: sorted(rng.uniform(1.0, 1.16) for _ in range(rng.randint(0, 5))) for _f, P in grid}
        opt = {P: rng.random() < (0.2, 0.6, 1.0)[t % 3] for _f, P in grid}
        rm = {P: rng.randint(-1, 20) for _f, P in grid}
        fine = lambda P, s: s <= 1.0 + 1e-9 or sum(s >= x for x in cuts[P]) % 2 == 1   # noqa: E731
        o = _solver_stub(grid, fine, coarse_extra=lambda P, s: opt[P] and int(s * 997) % 3 == 0, rmax=lambda P, s: rm[P])
        assert M.Slam.solve_lift(o) == _exhaustive(o), t
    # 上界得是粗一档最后那个区间的上沿，不是下沿：A、B 粗一档的区间一样（1.1016 … 1.1031），B 居中先验出 1.102；A 导出 px 能到
    # 1.103（> 1.102），按下沿 1.1016 就被剪掉了
    A, B = (0.0, 0.0), (5.0, 5.0)
    o = _solver_stub([((0.0, 0.0), A), ((0.5, 0.5), B)], lambda P, s: s <= (1.1031 if P == A else 1.1028))
    best = M.Slam.solve_lift(o)
    assert best[1] == A and best[0][0] == 1.103 and best == _exhaustive(o), best
    # 剪枝真的在剪：每个支点导出 px 能到的 s 各不相同、粗一档的上界也分得开 → 验第一个就够
    o = _solver_stub(grid, lambda P, s: s <= 1.0 + (P[0] * 8 + P[1]) / 600)
    best = M.Slam.solve_lift(o)
    assert best == _exhaustive(o) and o.fine_n <= 3, o.fine_n


def test_lum_cap_returns_a_geometry_checked_scale():
    """刊头亮度封顶把 s 压下来以后，再按 lift 的同一条路重解：亮度压到的 s 放不下（不单调）时退到放得下的那一档，
    返回的 s 几何量过、亮度也 ≤ lum（PR 189 第二轮审查：原来二分完直接用，几何没再量）。"""
    from types import SimpleNamespace
    lim = M.LOSE["lum"]
    for hole in [(1.09, 1.125), (1.0, 1.2), (1.05, 1.11), (1.0, 1.03)]:
        ok = lambda s, h=hole: s <= 1.0 + 1e-9 or not (h[0] < s < h[1])       # noqa: E731
        o = SimpleNamespace(pivot=(0, 0), r0=9, lum_dy=lambda sx, P: (sx - 1) * 1.2)   # 1.2 × (s − 1) ≤ 0.14 ⇔ s ≤ 1.1167
        o.fits = lambda sx, sy, P, dy=0, r=None, coarse=False, ok=ok: ok(round(sx, 6))
        o.lift = lambda P, hi, coarse, n=8, bound=False, o=o: M.Slam.lift(o, P, hi, coarse, n, bound)
        s = M.Slam.lum_cap(o, 1.15)
        assert s == 1.0 or (ok(s) and all(ok(1 + e * (s - 1)) for e in M.LOSE["ease"]) and o.lum_dy(s, None) <= lim), (hole, s)
        assert s <= 1.117, s
    o.fits = lambda sx, sy, P, dy=0, r=None, coarse=False: True
    assert M.Slam.lum_cap(o, 1.15) == math.floor(1000 * (1 + lim / 1.2)) / 1000 or abs(M.Slam.lum_cap(o, 1.15) - (1 + lim / 1.2)) < 2e-3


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
             ("en", False, "Before blaming, look at yourself.", dict(n=18, land=6)),   # PR 197 之前下沉 3
             ("zh", True, "W" * 24, dict(smax=1.11, land=12, n=18)),    # PR 193 之前胶囊压在这一行上：下沉 0；现在让开了（PR 197 前 smax 1.099）
             ("zh", False, _R * 2, dict(n=10, land=12))]


@pytest.mark.parametrize("lang,worst,roast,want", _DEGRADED, ids=["n17", "land6", "w24-capsule", "n10"])
def test_degraded_cards_keep_the_geometry(lang, worst, roast, want, monkeypatch):
    """解几何退让过的卡（灰块 < 18、下沉 < 12 / 0）：先关掉退化下限，量帧——每帧改到的像素离障碍 ≥ 9 px、只在横幅里、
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


@pytest.mark.parametrize("lang,worst,roast,edge", [("zh", False, _R * 2, False), ("zh", False, _N11, True), ("en", False, _LONG_EN, True)],
                         ids=["n10", "n11-zh", "n11-en"])
def test_weak_slams_fall_back_to_the_pr1_gif(lang, worst, roast, edge, caplog):
    """块印太弱（灰块 < 12 px：字多、灰块面积大，刊头亮度先到 14 %）：不做动效，照 PR 1 出动图（扫光 + 停留、一直循环），记日志。
    真句子池（中英 × 有没有胶囊 304 张）现在一张都不退：这几张是对抗文本（整句重复、超长句）。灰块 11 px 的两张正好在线下一格，
    Windows / macOS 光栅化差一两 px 可能过线：那边过线了就照常出动效（灰块 ≥ 12），不算错。"""
    import logging
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    cv, info, png = MC.card("lose", lang, worst, roast=roast, cache=False)
    if edge and not PINNED and cv.motion_obj is not None:
        assert cv.motion_obj.n >= M.LOSE["floor"]["n"] and not cv.motion_obj.weak() and info["gif"].get("motion") == "lose"
        return
    assert cv.flag["slot"]["kind"] == "roast" and cv.motion_obj is None
    g = info["gif"]
    assert info["motion"] and "motion" not in g and g["loop_ms"] == C.MARK["lead_ms"] + C.MARK["frames"] * C.MARK["frame_ms"] + C.MARK["hold_ms"]
    assert _gif_blocks(info["motion"])[2] == 0
    assert any("块印太弱" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- 静态卡里就离障碍不到 9 px：照 PR 1（规格 §3.2 的 9 px 不放宽）
# PR 189 第三轮审查的两张反例：原来 need = min(9, 静止时的余量) 悄悄放宽到 5 / 1 px（第一张照样出了动效，改到的像素离障碍 5 px），
# 低 need 还让粗一档的上界失效（第二张 solver 1.085、穷举 1.095）。那两句（「ÅÅÅ… ggg…」带胶囊、「送ÅÅ。。QgÔÔ…」seed 901 第 31 句）
# PR 197 以后一句话离「全队」≥ 32 px、换了排法的离横幅下沿 ≥ 26 px，静止时都够 9 px 了。换成这两句：一整个词（不断行）字号阶梯
# 挑到刚好排满整条宽，行尾的 ĺ 尖音符比字宽往右多出约 5u，墨迹伸到卡右内沿（障碍）跟前；排版按字宽量，不看这一截。
# 用数字 0（等宽、没有字偶距）和 i：Pillow 带不带 libraqm（Windows / macOS 的 wheel 不带）字宽一样，余量 Linux 0 / 1、不带 raqm 1 / 2。
# 第一张带胶囊（32u 一行排满，胶囊挪到「全队」那一行），第二张没有胶囊（32u 一行）。clear0 钉 Linux 实测（余量按外扩 2.5 px 的字量）。
_TIGHT = [("zh", True, "0" * 21 + "i" * 6 + "ĺ", 0), ("zh", False, "0" * 23 + "iĺ", 1)]


@pytest.mark.parametrize("lang,worst,roast,clear0", _TIGHT, ids=["zeros-lacute-capsule", "zeros-lacute"])
def test_static_clearance_below_9_falls_back_to_the_pr1_gif(lang, worst, roast, clear0, monkeypatch, caplog):
    """这一句（外扩 2 px 的抗锯齿边）在静态卡里离障碍就 < 9 px：不解几何，照 PR 1 出动图，和 SEAMSTRESS_REPORT_MOTION=0 逐字节相同，记日志。"""
    import logging
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    got = {}
    real = M.Slam.__init__

    def init(self, cv):
        got["mo"] = self
        real(self, cv)
    monkeypatch.setattr(M.Slam, "__init__", init)
    cv, info, png = MC.card("lose", lang, worst, roast=roast, cache=False)
    mo = got["mo"]
    assert cv.motion_obj is None and mo.need == 9 and mo.clear0 < 9 and mo.why == f"static clearance {mo.clear0} < 9"
    assert not hasattr(mo, "smax") and mo.work == 0                       # 几何一步都没解
    if PINNED:
        assert mo.clear0 == clear0, mo.clear0
    assert any("不到 9 px" in r.getMessage() for r in caplog.records)
    # 独立量一遍：静态的字（alpha > 8）离障碍的欧氏距离 < 9 + 2.5 的像素对确实存在（逐像素，不用 grow）
    ink = [(x + mo.box[0], y + mo.box[1]) for y in range(mo.A.height) for x in range(mo.A.width) if mo.A.getpixel((x, y)) > 8]
    ob = mo.obs.load()
    near = any(ob[x + dx, y + dy] for x, y in ink[::3] for dx in range(-11, 12) for dy in range(-11, 12)
               if dx * dx + dy * dy < 11.5 ** 2 and 0 <= x + dx < mo.obs.width and 0 <= y + dy < mo.obs.height)
    assert near
    monkeypatch.setenv(M.MOTION_ENV, "0")
    cv0, info0, png0 = MC.card("lose", lang, worst, roast=roast, cache=False)
    assert png == png0 and info["motion"] == info0["motion"] and info["gif"] == info0["gif"]


def test_coarse_radius_is_sound_for_every_r_the_solver_uses():
    """粗一档半径 r / 3 − COARSE_R ≥ 1 格才只会放过（need 恒为 9 → r0 = 12 / 9）。不满足时 fits(coarse) 直接报错，不再偷偷 max(1, …)。"""
    assert M.LOSE["clear"] == 9 and M.coarse_sound(9) and M.coarse_sound(12)
    assert not any(M.coarse_sound(r) for r in range(1, 9))
    cv, *_ = _got("lose", "zh", False)
    mo = cv.motion_obj
    assert mo.need == 9 and mo.r0 in (9, 12) and mo.clear0 == 9
    P = next(mo.grid())[1]
    with pytest.raises(AssertionError):
        mo.fits(1.05, 1.05, P, r=5, coarse=True)


def test_solve_lift_without_a_sound_coarse_bound_does_not_prune():
    """守着的那条路：r0 的粗一档半径不到 1 格（上界不成立）→ 不剪枝（上界 = 封顶），结果和 fine-only 穷举相同。
    这里的粗一档故意全错杀：剪枝的话一个支点都剩不下。"""
    grid = [((i / 4, j / 2), (float(i), float(j))) for i in range(5) for j in range(3)]
    best_P = grid[7][1]
    fine = lambda P, s: s <= (1.12 if P == best_P else 1.04)              # noqa: E731
    o = _solver_stub(grid, fine)

    def fits(sx, sy, P, dy=0, r=None, coarse=False, o=o):
        if coarse:
            assert M.coarse_sound(o.r0 if r is None else r)
            return False
        return fine(P, round(sx, 6)) and (o.r0 if r is None else r) <= o.r0 + 8
    o.fits = fits
    o.r0 = 9
    assert M.Slam.solve_lift(o) is None                                   # 粗一档成立时照它剪（这里它是错的，所以什么都不剩）
    o.r0 = 5
    best = M.Slam.solve_lift(o)
    assert best == _exhaustive(o) and best[1] == best_P and o.fine_n == len(grid), (best, o.fine_n)


# ---------------------------------------------------------------- 几何求解的工作量上限（确定性：数单位，不看钟）
def test_work_budget_literal_and_reference_cards_are_far_below_it():
    """WORK_MAX 是真句子池 304 张最多用量（3 681，Linux，PR 193 以后）的 1.6 倍（Windows / macOS 同一张卡能多数 35 %；PR 197 以后
    最多 1 381，上限不动）；定稿样张远在下面；
    同一张卡每次数出来一样（不看钟）。"""
    assert M.WORK_MAX == 6000
    for lang, worst, want in (("zh", False, 103), ("en", True, 276)):      # 钉 Linux 实测：量距离 + 合成都算进去（PR 197 前 301 / 619，英文 PR 193 前 1 030）
        cv, *_ = MC.card("lose", lang, worst, cache=False)                 # 新出的卡：缓存里的卡被别的测试量过（出帧以后的量距离也记数）
        mo = cv.motion_obj
        assert 0 < mo.work < M.WORK_MAX // 3, mo.work
        assert mo.work == want if PINNED else True, mo.work
        assert MC.card("lose", lang, worst, cache=False)[0].motion_obj.work == mo.work


@pytest.mark.parametrize("cap", [1, 50])                                  # 50：解到一半（这张卡 work_solve 95，PR 197 前 293 时用 150）
def test_work_budget_exhausted_falls_back_to_the_pr1_gif(cap, monkeypatch, caplog):
    """几何求解超过 WORK_MAX：这张卡照 PR 1 出动图（和 SEAMSTRESS_REPORT_MOTION=0 逐字节相同），记日志；不看钟，结果确定。"""
    import logging
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    monkeypatch.setattr(M, "WORK_MAX", cap)
    cv, info, png = MC.card("lose", "zh", cache=False)
    assert cv.motion_obj is None
    assert any("工作量上限" in r.getMessage() and f"> {cap}" in r.getMessage() for r in caplog.records)
    monkeypatch.setenv(M.MOTION_ENV, "0")
    cv0, info0, png0 = MC.card("lose", "zh", cache=False)
    assert png == png0 and info["motion"] == info0["motion"]


# ---------------------------------------------------------------- 每张卡一行结果日志（INFO，只有数）
_OUTCOME = [("lose", "shipped", {}), ("win", "shipped", {}), ("lose", "work fallback", {"WORK_MAX": 50}),
            ("win", "error fallback", {"boom": True})]


@pytest.mark.parametrize("rep,want,patch", _OUTCOME, ids=["lose-shipped", "win-shipped", "work", "error"])
def test_one_outcome_log_line_per_card(rep, want, patch, monkeypatch, caplog):
    """每张做动效的卡正好一行「战报动效 result=… ms=… work=…」（INFO，现有 logger）：结果对、毫秒和工作单位是整数，
    不带名字 / 一句话 / id。"""
    import logging
    import re
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    if "WORK_MAX" in patch:
        monkeypatch.setattr(M, "WORK_MAX", patch["WORK_MAX"])
    if patch.get("boom"):
        def boom(*a, **k):
            raise RuntimeError("boom")
        monkeypatch.setattr(M.Push, "__init__", boom)
    cv, info, png = MC.card(rep, "zh", cache=False)
    lines = [r for r in caplog.records if r.name == "seamstress.report_motion" and r.getMessage().startswith("战报动效 result=")]
    assert len(lines) == 1, [r.getMessage() for r in lines]
    rec = lines[0]
    assert rec.levelno == logging.INFO
    m = re.fullmatch(r"战报动效 result=([a-z ]+) ms=(\d+) work=(\d+)", rec.getMessage())
    assert m and m.group(1) == want, rec.getMessage()
    work = int(m.group(3))
    if want == "shipped":
        assert cv.motion_obj is not None and work == cv.motion_obj.work and (work > 0) == (rep == "lose")
    elif want == "work fallback":
        assert cv.motion_obj is None and work == patch["WORK_MAX"] + 1
    else:
        assert cv.motion_obj is None and work == 0
    text = rec.getMessage()
    assert all(n not in text for n in MC.NAMES) and MC.ROAST["zh"] not in text and "boom" not in text


def test_motion_render_has_no_pillow_deprecations():
    """出动效的整条路（准备、解几何、出帧、编码）不用 Pillow 要废的接口（Image.getdata 在 Pillow 14 删掉）。"""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        for rep in ("lose", "win"):
            cv, info, png = MC.card(rep, "zh", roast="这把不是对面赢的，是你们送的。" if rep == "lose" else None, cache=False)
            assert cv.motion_obj is not None and info["gif"].get("motion") == rep


# PR 189 第二轮审查：这几张真句子池的卡原来解成 1.027 / 1.0 退回 PR 1，fine-only 穷举能到 1.10 / 1.13（钉住 Linux 实测）
# （英文那张 PR 193 以后一句话让开了胶囊：1.131 → 1.15；中文那张 PR 197 以后离「全队」≥ 32 px、排法换了：1.101 → 1.143）
_WAS_WEAK = [("zh", False, "龙和先锋，对面全收，不用排队。", 1.143), ("en", True, "Not one objective. Not a taste.", 1.15)]


@pytest.mark.parametrize("lang,worst,roast,s", _WAS_WEAK, ids=["pool-zh-longhe", "pool-en-objective"])
def test_formerly_weak_pool_cards_get_the_full_slam(lang, worst, roast, s):
    """原来「太弱」的真句子池卡：现在整套块印（抬手 ≥ 1.10、18 px 灰块、压扁），尾帧 = 第 0 帧，循环 3 次。"""
    cv, info, png = MC.card("lose", lang, worst, roast=roast, cache=False)
    mo = cv.motion_obj
    assert mo is not None and not mo.weak() and mo.n == 18 and mo.sq != (1.0, 1.0), (mo and (mo.smax, mo.n, mo.sq, mo.land))
    assert mo.smax == s if PINNED else abs(mo.smax - s) <= 0.015, mo.smax
    assert info["gif"].get("motion") == "lose" and _gif_blocks(info["motion"])[2] == M.LOOPS
    frames, durs = MC.gif_frames(info["motion"])
    assert ImageChops.difference(frames[0], frames[-1]).getbbox() is None and sum(durs) == M.LOOP_MS


# ---------------------------------------------------------------- 两档都超预算：照 PR 1 出动图（PR 1 也放不下才只发 PNG）
@pytest.mark.parametrize("rep", ["win", "lose"])
def test_both_motion_tiers_over_budget_fall_back_to_the_pr1_gif(rep, monkeypatch, caplog):
    """动效第 0 档、lean 都超预算（这里把 DROP 压到 0 强制）：不直接只发静态 PNG，照 PR 1 出动图（扫光 + 停留、一直循环），
    PNG 不变，记日志；PR 1 的动图也超（编码出来的都塞成 2 MB）→ 只发静态 PNG。"""
    import logging
    caplog.set_level(logging.INFO, logger="seamstress.charts")
    cv0, info0, png0 = MC.card(rep, "zh")
    monkeypatch.setattr(M, "DROP", 0.0)
    tried = []
    real = C._gif_encode

    def enc(cv, *a, **k):
        tried.append(getattr(cv, "motion_fx", None) is not None)
        return real(cv, *a, **k)
    monkeypatch.setattr(C, "_gif_encode", enc)
    cv, info, png = MC.card(rep, "zh", cache=False)
    assert png == png0 and cv.motion_obj is not None and tried[:2] == [True, True] and not any(tried[2:])
    g = info["gif"]
    assert info["motion"] and "motion" not in g and g["loop_ms"] == C.MARK["lead_ms"] + C.MARK["frames"] * C.MARK["frame_ms"] + C.MARK["hold_ms"]
    assert _gif_blocks(info["motion"])[2] == 0 and len(info["motion"]) <= C.MAX_BYTES
    assert any("两档都超预算" in r.getMessage() for r in caplog.records)
    monkeypatch.setattr(C, "_gif_encode", lambda cv, *a, **k: b"GIF89a" + b"\0" * (2 << 20))
    cv, info, png = MC.card(rep, "zh", cache=False)
    assert png == png0 and info["motion"] is None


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


# ---------------------------------------------------------------- 重画对不上静态卡（STRAY_MAX）：照 PR 1 出动图
# (胜 / 负, 最坏样张 = 带胶囊, 涂在重画那一条上的块：导出 px (x0, y0, x1, y1))。小块几个像素就该退（STRAY_MAX = 0）；大块 > 9 999 px。
# 胶囊卡（worst）那两条原来抓不到：stray 先把整个织唛框记成后画的再减，减掉整框面积（-1 929 / -1 717），胶囊卡织唛框外差一千多
# px 照样出动效。
_STRAY = [("win", False, (300, 60, 302, 62)), ("lose", True, (300, 40, 302, 42)), ("win", True, (200, 40, 450, 90)),
          ("lose", False, (200, 200, 450, 250))]


@pytest.mark.parametrize("rep,worst,blot", _STRAY, ids=["win-base-2px", "lose-worst-2px", "win-worst-big", "lose-base-big"])
def test_redraw_mismatch_falls_back_to_the_pr1_gif(rep, worst, blot, monkeypatch, caplog):
    """重画的横幅（静止）和静态卡对不上：这张卡不做动效，GIF 照 PR 1（和 SEAMSTRESS_REPORT_MOTION=0 逐字节相同），记 warning。
    对不上是造出来的（静止那一次 banner_strip 的结果上涂一块，静态卡本身不动），量对不上、和 STRAY_MAX 比的是真代码。"""
    import logging
    from PIL import ImageDraw
    from seamstress import report_flag as RF
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    real_strip, real_init, got = RF.banner_strip, M.Motion.__init__, {}

    def strip(cv, rows, **kw):
        out = real_strip(cv, rows, **kw)
        if not kw:                                                         # 只动「静止重画」那一次（扫光 / 字层 / 底版不动）
            out = out.copy()
            ImageDraw.Draw(out).rectangle([v * C.SS for v in blot[:2]] + [v * C.SS - 1 for v in blot[2:]], fill=(255, 0, 255, 255))
        return out

    def init(self, cv):
        got["mo"] = self
        real_init(self, cv)
    monkeypatch.setattr(RF, "banner_strip", strip)
    monkeypatch.setattr(M.Motion, "__init__", init)
    cv, info, png = MC.card(rep, "zh", worst, cache=False)
    mo = got["mo"]
    area = (blot[2] - blot[0]) * (blot[3] - blot[1])
    assert cv.motion_obj is None and mo.stray >= area > M.STRAY_MAX, (mo.stray, area)
    if area < 10:
        assert mo.stray <= (blot[2] - blot[0] + 6) * (blot[3] - blot[1] + 6), mo.stray   # LANCZOS 2× 的支撑每边 3 px
    else:
        assert mo.stray > 9999
    assert any("对不上" in r.getMessage() and f"（{mo.stray} px）" in r.getMessage() for r in caplog.records)
    assert "motion" not in info["gif"] and _gif_blocks(info["motion"])[2] == 0
    monkeypatch.setattr(RF, "banner_strip", real_strip)
    monkeypatch.setenv(M.MOTION_ENV, "0")
    cv0, info0, png0 = MC.card(rep, "zh", worst, cache=False)
    assert png == png0 and info["motion"] == info0["motion"] and info["gif"] == info0["gif"]


def test_unpatched_redraw_matches_the_static_card_exactly():
    """对照：不涂的时候四张定稿样张（含胶囊卡）stray 正好 0（织唛框里的差异不算，也不会减成负数）。"""
    for rep, lang, worst in CASES:
        mo = MC.card(rep, lang, worst, cache=False)[0].motion_obj
        assert mo is not None and mo.stray == 0, (rep, lang, worst, mo and mo.stray)


# ---------------------------------------------------------------- WORK_MAX 的边界（> 不是 ≥）和出帧不抛
def test_work_budget_boundary_is_exclusive_and_build_never_raises(monkeypatch, caplog):
    """WORK_MAX 正好等于几何求解用掉的单位数（work_solve）：不算超，整套动效照出（和不限逐字节相同）；出帧的合成照样记进
    self.work（超过 WORK_MAX），但不抛（self._built）。少 1：照 PR 1 出动图（和 SEAMSTRESS_REPORT_MOTION=0 逐字节相同），记日志。"""
    import logging
    caplog.set_level(logging.INFO, logger="seamstress.report_motion")
    cv, info, png = MC.card("lose", "zh", cache=False)
    mo = cv.motion_obj
    ws = mo.work_solve
    assert 0 < ws < mo.work, (ws, mo.work)                                 # 出帧的合成记进了 self.work
    if PINNED:
        assert (ws, mo.work) == (95, 103), (ws, mo.work)                  # PR 197 前 (293, 301)
    monkeypatch.setattr(M, "WORK_MAX", ws)
    cv1, info1, png1 = MC.card("lose", "zh", cache=False)
    mo1 = cv1.motion_obj
    assert mo1 is not None and mo1.work_solve == ws == M.WORK_MAX < mo1.work == mo.work and mo1._built
    assert png1 == png and info1["motion"] == info["motion"] and info1["gif"] == info["gif"]
    assert not any("工作量上限" in r.getMessage() or "准备出错" in r.getMessage() for r in caplog.records)
    monkeypatch.setattr(M, "WORK_MAX", ws - 1)
    cv2, info2, png2 = MC.card("lose", "zh", cache=False)
    assert cv2.motion_obj is None
    assert any("工作量上限" in r.getMessage() and f"work {ws} > {ws - 1}" in r.getMessage() for r in caplog.records)
    monkeypatch.setenv(M.MOTION_ENV, "0")
    cv0, info0, png0 = MC.card("lose", "zh", cache=False)
    assert png2 == png0 and info2["motion"] == info0["motion"] and info2["gif"] == info0["gif"]


# ---------------------------------------------------------------- 墙钟上限（WALL_S / SEAMSTRESS_REPORT_MOTION_WALL）
class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_wall_cap_default_on_and_env(monkeypatch):
    """默认开着：6 秒；SEAMSTRESS_REPORT_MOTION_WALL = 秒数改、0 / off / 负数关、认不出的值用默认；WALL_S 常量关掉 = 不限。"""
    monkeypatch.delenv(M.WALL_ENV, raising=False)
    assert M.WALL_S == 6.0 and M.wall_s() == 6.0
    for v, want in (("2.5", 2.5), (" 10 ", 10.0), ("0", None), ("off", None), ("No", None), ("-1", None),
                    ("junk", 6.0), ("nan", 6.0), ("inf", 6.0), ("", 6.0)):
        monkeypatch.setenv(M.WALL_ENV, v)
        assert M.wall_s() == want, v
    monkeypatch.delenv(M.WALL_ENV)
    monkeypatch.setattr(M, "WALL_S", None)
    assert M.wall_s() is None


@pytest.mark.parametrize("rep,where", [("lose", "solve"), ("win", "frames"), ("lose", "encode"), ("win", "encode")])
def test_wall_cap_exceeded_falls_back_to_the_pr1_gif(rep, where, monkeypatch, caplog):
    """动效这一段墙钟超过上限（假钟：解几何 / 出帧 / 编码的时候钟跳过 6 秒）：GIF 照 PR 1（和 SEAMSTRESS_REPORT_MOTION=0
    逐字节相同），记日志；正好 6 秒不算超，照出动效（和不限逐字节相同）。"""
    import logging
    caplog.set_level(logging.INFO)
    monkeypatch.setenv(M.WALL_ENV, "off")
    cv_ref, info_ref, png_ref = MC.card(rep, "zh", cache=False)            # 不限：整套动效
    assert cv_ref.motion_obj is not None and info_ref["gif"].get("motion") == rep
    monkeypatch.delenv(M.WALL_ENV)
    clk = _Clock()
    monkeypatch.setattr(M, "_clock", clk)
    jump = {"to": 0.0}
    got, real_init, real_put = {}, M.Motion.__init__, M.Motion.put

    def init(self, cv):
        got["mo"], got["put"] = self, 0
        real_init(self, cv)

    def put(self, *a, **k):
        got["put"] += 1
        return real_put(self, *a, **k)
    monkeypatch.setattr(M.Motion, "__init__", init)
    monkeypatch.setattr(M.Motion, "put", put)
    if where == "solve":
        real = M.Slam.solve

        def hook(self, *a, **k):
            clk.t = self.t0 + jump["to"]
            return real(self, *a, **k)
        monkeypatch.setattr(M.Slam, "solve", hook)
    elif where == "frames":
        real = M.Push.frames

        def hook(self, *a, **k):
            clk.t = self.t0 + jump["to"]
            return real(self, *a, **k)
        monkeypatch.setattr(M.Push, "frames", hook)
    else:
        real = C._gif_encode

        def hook(cv, *a, **k):
            out = real(cv, *a, **k)
            if getattr(cv, "motion_fx", None) is not None:
                clk.t = cv.motion_fx.t0 + jump["to"]
            return out
        monkeypatch.setattr(C, "_gif_encode", hook)
    jump["to"] = 6.0                                                       # 正好等于上限：不算超
    cv1, info1, png1 = MC.card(rep, "zh", cache=False)
    assert cv1.motion_obj is not None and png1 == png_ref and info1["motion"] == info_ref["motion"]
    assert not any("墙钟" in r.getMessage() for r in caplog.records)
    jump["to"] = 6.01
    cv2, info2, png2 = MC.card(rep, "zh", cache=False)
    assert (cv2.motion_obj is None) == (where != "encode")                 # 编码完才超的：准备好了，但不发
    if where == "solve":                                                   # 超了马上停：解几何的第一次 spend 就抛，一帧没出
        assert got["mo"].work == 1 and got["put"] == 0 and not hasattr(got["mo"], "smax"), (got["mo"].work, got["put"])
    elif where == "frames":                                                # 胜局第一帧出之前就停
        assert got["put"] == 0, got["put"]
    assert any("墙钟超过上限" in r.getMessage() and "> 6 s" in r.getMessage() for r in caplog.records)
    assert not any("两档都超预算" in r.getMessage() or "出错" in r.getMessage() for r in caplog.records)
    assert "motion" not in info2["gif"] and _gif_blocks(info2["motion"])[2] == 0
    monkeypatch.setenv(M.WALL_ENV, "7")                                    # 环境变量改上限：7 秒内照出动效
    cv3, info3, png3 = MC.card(rep, "zh", cache=False)
    assert cv3.motion_obj is not None and info3["motion"] == info_ref["motion"]
    monkeypatch.setenv(M.WALL_ENV, "off")
    jump["to"] = 1e6
    assert MC.card(rep, "zh", cache=False)[1]["motion"] == info_ref["motion"]
    monkeypatch.setenv(M.MOTION_ENV, "0")
    cv0, info0, png0 = MC.card(rep, "zh", cache=False)
    assert png2 == png0 == png_ref and info2["motion"] == info0["motion"] and info2["gif"] == info0["gif"]
