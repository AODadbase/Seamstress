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
        if mo.smax > 1:
            assert want == [500, 70, 70, 200, 90, 90, 200, 70, 70]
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
        assert M.GREY in have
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
        assert bb[0] >= M.CLIP and bb[1] >= M.CLIP and bb[2] <= W - M.CLIP_R and bb[3] <= mo.ban_b, (i, bb)
        assert ImageChops.difference(fr.crop(box), frames[0].crop(box)).getbbox() is None
    assert sum(_diff(fr, frames[0]).getbbox() is not None for fr in frames) >= len(frames) - 3


@pytest.mark.parametrize("rep,lang,worst", CASES, ids=IDS)
def test_header_luminance_at_271(rep, lang, worst):
    """271 宽（LANCZOS）下刊头平均线性亮度逐帧比第 0 帧多 ≤ 15 %（没有闪白 / 变黑 / 一片洗白）。"""
    cv, info, png, frames, _ = _got(rep, lang, worst)
    hb = cv.motion_obj.v1_b
    y0 = M.head_y(frames[0], hb)
    for i, fr in enumerate(frames):
        r = M.head_y(fr, hb) / y0 - 1
        assert -0.15 <= r <= 0.15, (i, r)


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
    assert mo.need == M.LOSE["clear"] == 9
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
    near = lambda c, t: max(abs(u - v) for u, v in zip(c, M.GREY)) <= t     # noqa: E731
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
    ext.paste(M.Slam.extrude(hard, 18), mo.box[:2])
    out = ImageChops.subtract(gm, M.grow(ext, 2))
    assert _px(out) <= 20, (_px(out), out.getbbox())                       # 灰只在字的右下挤出去的地方
    up = Image.new("L", a.size, 0)                                         # 反方向（左上）挤：不该有灰
    up.paste(M.Slam.extrude(hard.transpose(Image.Transpose.ROTATE_180), 18).transpose(Image.Transpose.ROTATE_180), mo.box[:2])
    up = ImageChops.subtract(up, M.grow(ext, 2))
    assert _px(up) > 2000 and _px(ImageChops.multiply(gm, up)) <= 20, _px(ImageChops.multiply(gm, up))
    # 字面白：静态里是白字的像素这一帧还是白（灰块在字后面）
    A = mo.A.point([255 if v >= 250 else 0 for v in range(256)])
    face = Image.new("L", fr.size[:1] + (mo.ban_b,), 0)
    face.paste(A, mo.box[:2])
    for kb in mo.keep:                                                     # 胶囊（织唛）后画、盖在字上：那一块每帧是静态
        face.paste(0, kb)
    for xy in list(_sample(face, 400)):
        assert min(fr.getpixel(xy)) >= 245, xy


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


@pytest.mark.parametrize("lang,worst", [("zh", False), ("en", True)])
def test_no_grey_under_punctuation(lang, worst):
    """「，。, .」这些贴着行底的小标点不挤灰块：只有标点会挤到的地方（别的字的灰块和字外扩 2 px 都不碰）这一帧和静态相同。"""
    cv, mo, frames = _lose("lose", lang, worst)
    assert mo.punct, "样张里有标点"
    fr = frames[_frame_at(mo, _got("lose", lang, worst)[4], _home(mo))]
    hard = lambda m: m.point([255 if v >= 128 else 0 for v in range(256)])  # noqa: E731
    pm = hard(ImageChops.subtract(mo.A, mo.Anp))
    assert _px(pm) > 30
    only = ImageChops.subtract(M.Slam.extrude(pm, 18), M.grow(M.Slam.extrude(hard(mo.Anp), 18), 3))
    only = ImageChops.subtract(only, M.grow(hard(mo.A), 3))
    assert _px(only) > 50                                                  # 确实有一块只有标点会挤到的地方
    full = Image.new("L", fr.size, 0)
    full.paste(only, mo.box[:2])
    full = full.crop((0, 0, fr.width, mo.ban_b))
    a, b = fr.crop((0, 0, fr.width, mo.ban_b)), frames[0].crop((0, 0, fr.width, mo.ban_b))
    greyish = [i for i, (pa, pb, m) in enumerate(zip(a.getdata(), b.getdata(), full.getdata()))
               if m and pa != pb and max(abs(u - v) for u, v in zip(pa, M.GREY)) <= 40]
    assert not greyish, [(i % a.width, i // a.width) for i in greyish[:10]]


def test_lose_lift_slam_geometry():
    """默认样张：抬到 ≥ 1.12（封顶 1.15）、砸成 1.03 × 0.88、下沉 12 px；抬手两帧按 ease 0.4 / 0.8。"""
    cv, mo, frames = _lose()
    assert 1.12 <= mo.smax <= 1.15 and mo.sq == (1.03, 0.88) and mo.land == 12
    s = mo.schedule(0)
    assert [round(p["sx"], 4) for p, _ in s[1:4]] == [round(1 + e * (mo.smax - 1), 4) for e in (0.4, 0.8, 1.0)]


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
    y0 = M.head_y(frames[0], cv.motion_obj.v1_b)
    assert max(abs(M.head_y(f, cv.motion_obj.v1_b) / y0 - 1) for f in frames) <= 0.15
