"""带称号层的卡的动图精简写法（charts._gif_pack；③ 期第 5 轮审查 REVIEW5「PR 之前要改的」1–3）。

量的东西（每张卡出一次图，把它的每一次编码同时交给两种写法——同一张画布、同一条时间线、同一个倍数，只换 charts.GIF_LEAN）：
- 结构：整个文件一块一块走完——文件头、全局色表、NETSCAPE 循环块只有一个且紧跟全局色表、循环 0；每个图像前恰好一个
  图形控制扩展（处置方式 1、透明色号 255）；没有局部色表、不隔行、图像不出逻辑屏幕；每一帧的 LZW 整段解一遍（码都合法、
  解出来正好 宽 × 高 个像素、有结束码、结束码后面没有多余的字节）；结尾符之后 0 字节。解析改自审查者的
  review5/gif-strict-parse.py。
- 和 Pillow 的写法是同一段动画：帧数、循环次数、每帧时长、每帧合成出来的 RGBA 逐像素相同；每帧写的矩形和 LZW 数据也
  相同，文件正好小 768 B ×（帧数 − 1）。
- 精简写法的前提：调用方给的每帧范围（bbs）= 整帧相减的包围盒（「两帧的差出不了两帧改过的几块」）。另有一条用
  时间线上现在没有的顺序（扫光帧 → 雷达过渡帧 → 落定帧）去撞它。
- 退路：子帧是隔行存的 → _gif_image_data 抛错；_gif_pack 出错 → 整张卡按 Pillow 的写法写出来，记 warning。
卡：快档一张铂金（不带短评）+ 几条不出卡的小测试；慢档（--runslow）一张钻石、2 倍档的编码、自己那一行变体 B、最坏组合。
只用 Pillow（CI 不装 numpy）。"""
from __future__ import annotations

import io
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import test_report_diamond as T  # noqa: E402
from seamstress import charts, report_diamond as RD  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops  # noqa: E402

H = T.H
# 最坏组合（ROUND4 §3.3 / ROUND5 §4 的扫描用的那一种）：一张卡上三个钻石 + 宗师 + 铂金、最长的名字、带短评；
# 画布用 1 MB 里最紧的远古之怒
WORST = dict(fames=["hf_dragon_robe", "hf_couture", "hf_twin_souls", H.OTHER["T0"], "hf_red_thread"], names=T.LONG)
# 名字 → (第一名的称号, shot 的参数, {"own": 自己那一行的变体, "x2": 另外按 2 倍档再编一次})
CARDS = {
    "plat": ("hf_lighthouse", dict(comments=False), {}),
    "diamond": ("hf_couture", {}, {}),
    "x2": ("hf_twin_souls", {}, {"x2": True}),
    "own_b": (None, dict(fames=[None, "hf_twin_souls", None, None, None]), {"own": "B"}),
    "worst": ("hf_dragon_robe", WORST, {}),
}
FAST = ("plat",)
EVERY = [pytest.param(n, marks=() if n in FAST else pytest.mark.slow) for n in CARDS]
STUDIES: dict = {}


# ---------------------------------------------------------------- 严格的结构解析
def _sub_blocks(data: bytes, i: int) -> tuple:
    """从 i 起的子块链 → (链后面第一个字节的位置, 拼起来的数据)。"""
    out = []
    while True:
        assert i < len(data), "子块链超出文件"
        n = data[i]
        i += 1
        if n == 0:
            return i, b"".join(out)
        assert i + n <= len(data), "子块的数据超出文件"
        out.append(data[i:i + n])
        i += n


def lzw_pixels(raw: bytes, mcs: int, want: int) -> dict:
    """把一帧的 LZW 码流整段解一遍（只记每个码代表几个像素）→ {"px", "eoi", "after"（结束码后面剩下的整字节数）,
    "first_clear"}；码不合法 / 解出来的像素比图像多 → AssertionError。"""
    clear, eoi = 1 << mcs, (1 << mcs) + 1
    size, nxt = mcs + 1, eoi + 1
    length = [1] * clear + [0, 0]
    bits = nb = pos = px = 0
    prev, first, done = None, None, False
    while True:
        while nb < size and pos < len(raw):
            bits |= raw[pos] << nb
            nb += 8
            pos += 1
        if nb < size:
            break
        code = bits & ((1 << size) - 1)
        bits >>= size
        nb -= size
        if first is None:
            first = code == clear
        if code == clear:
            size, nxt, prev = mcs + 1, eoi + 1, None
            del length[eoi + 1:]
            continue
        if code == eoi:
            done = True
            break
        if prev is None:
            assert code < clear, "清表之后的第一个码不是单个色号"
            px += 1
            prev = code
            continue
        if code < nxt:
            ln = length[code]
            if nxt < 4096:
                length.append(length[prev] + 1)
                nxt += 1
        elif code == nxt and nxt < 4096:
            ln = length[prev] + 1
            length.append(ln)
            nxt += 1
        else:
            raise AssertionError(f"不合法的 LZW 码 {code}（下一个该是 {nxt}）")
        px += ln
        assert px <= want, "LZW 解出来的像素比图像多"
        if nxt == (1 << size) and size < 12:
            size += 1
        prev = code
    return {"px": px, "eoi": done, "after": len(raw) - pos, "first_clear": bool(first)}


def parse(data: bytes) -> dict:
    """整个 GIF 文件一块一块走完，哪里不合规就 AssertionError。→ {"w", "h", "gct", "loop", "netscape", "frames": [...]}；
    每帧 {"box", "lct", "interlace", "gce": {"disposal", "transp", "tidx", "delay"}, "lzw": 数据, "eoi", "after"}。"""
    n = len(data)
    assert data[:6] == b"GIF89a", "文件头"
    w, h, packed, _bg, _aspect = struct.unpack("<HHBBB", data[6:13])
    gct = (2 << (packed & 7)) if packed & 0x80 else 0
    i = 13 + 3 * gct
    out = {"w": w, "h": h, "gct": gct, "loop": None, "netscape": 0, "frames": []}
    gce, trailer = None, False
    while i < n:
        b = data[i]
        if b == 0x3B:
            trailer = True
            i += 1
            break
        if b == 0x21:
            label = data[i + 1]
            if label == 0xF9:
                assert gce is None, f"第 {len(out['frames'])} 个图像前有两个图形控制扩展"
                assert data[i + 2] == 4 and data[i + 7] == 0, "图形控制扩展的长度 / 结尾"
                p, delay, tidx = struct.unpack("<BHB", data[i + 3:i + 7])
                assert p & 0xE0 == 0 and (p >> 2) & 7 <= 3, "图形控制扩展的保留位 / 处置方式"
                gce = {"disposal": (p >> 2) & 7, "transp": bool(p & 1), "tidx": tidx, "delay": delay}
                i += 8
            elif label == 0xFF:
                assert data[i + 2] == 11, "应用扩展的长度"
                ident = data[i + 3:i + 14]
                j, body = _sub_blocks(data, i + 14)
                if ident == b"NETSCAPE2.0":
                    assert not out["frames"] and i == 13 + 3 * gct, "NETSCAPE 循环块不是紧跟全局色表"
                    assert data[i + 14] == 3 and body[:1] == b"\x01" and len(body) == 3, "NETSCAPE 循环块的子块"
                    out["netscape"] += 1
                    out["loop"] = struct.unpack("<H", body[1:3])[0]
                i = j
            elif label == 0xFE:
                i, _body = _sub_blocks(data, i + 2)
            else:
                raise AssertionError(f"位置 {i}：没见过的扩展 {label:#x}")
        elif b == 0x2C:
            k = len(out["frames"])
            x, y, fw, fh, fl = struct.unpack("<HHHHB", data[i + 1:i + 10])
            assert fw > 0 and fh > 0 and x + fw <= w and y + fh <= h, f"第 {k} 帧的图像出了逻辑屏幕"
            assert fl & 0x18 == 0, "图像描述的保留位"
            lct = (2 << (fl & 7)) if fl & 0x80 else 0
            j = i + 10 + 3 * lct
            mcs = data[j]
            assert 2 <= mcs <= 8 and (lct or gct) >= 1 << mcs, f"第 {k} 帧的 LZW 最小码长 / 色表大小"
            end, raw = _sub_blocks(data, j + 1)
            got = lzw_pixels(raw, mcs, fw * fh)
            assert got["px"] == fw * fh, f"第 {k} 帧的 LZW 解出 {got['px']} 个像素，应为 {fw * fh}"
            assert gce is not None, f"第 {k} 个图像前没有图形控制扩展"
            out["frames"].append({"box": (x, y, fw, fh), "lct": lct, "interlace": bool(fl & 0x40), "gce": gce, "lzw": raw,
                                  "eoi": got["eoi"], "after": got["after"], "first_clear": got["first_clear"]})
            gce = None
            i = end
        else:
            raise AssertionError(f"位置 {i}：没见过的块 {b:#x}")
    assert trailer, "没有结尾符"
    assert gce is None, "结尾符前面悬着一个图形控制扩展"
    assert i == n, f"结尾符之后还有 {n - i} 个字节"
    return out


def decoded(data: bytes) -> tuple:
    """Pillow 解码 → ([(RGBA, 时长)], 循环次数)。"""
    im = Image.open(io.BytesIO(data))
    out = []
    for i in range(im.n_frames):
        im.seek(i)
        out.append((im.convert("RGBA"), im.info.get("duration")))
    return out, im.info.get("loop")


# ---------------------------------------------------------------- 出卡：每一次编码同时交给两种写法
def both_writers(cv, plan, order, scale: int, kinds=None) -> dict:
    """同一张画布、同一条时间线、同一个倍数，两种写法各编一次 → {"scale", "lean", "ref", "frames", "bad"}。
    bad = 调用方给 _gif_pack 的范围和整帧相减的包围盒不一样的帧：[(第几帧, 给的, 实际的)]。"""
    enc = getattr(charts._gif_encode, "real", charts._gif_encode)
    pack, old = charts._gif_pack, charts.GIF_LEAN
    seen: dict = {}

    def spy(frames, durs, bbs):
        seen["frames"] = len(frames)
        seen["bad"] = [] if bbs[0] is None else [(0, bbs[0], None)]
        for i in range(1, len(frames)):
            full = ImageChops.subtract_modulo(frames[i], frames[i - 1]).getbbox()
            if full is None or tuple(bbs[i] or ()) != full:
                seen["bad"].append((i, bbs[i], full))
        return pack(frames, durs, bbs)
    charts._gif_pack = spy
    try:
        charts.GIF_LEAN = True
        lean = enc(cv, plan, order, scale, kinds)
        charts._gif_pack = pack
        charts.GIF_LEAN = False
        ref = enc(cv, plan, order, scale)
    finally:
        charts._gif_pack, charts.GIF_LEAN = pack, old
    assert seen, "这张画布没有走精简写法"
    return {"scale": scale, "lean": lean, "ref": ref, **seen}


def study(name: str) -> dict:
    """出一张卡（缓存结果，不留画布）：{"png", "info", "enc": [both_writers 的结果，一次编码一项], "keep"}。
    keep（只有快档那一张留着）= (画布, 时间线, 置顶顺序)：给不走整张卡的测试直接调 _gif_encode 用。"""
    key = (name, charts.RADAR_SPIN)                                # 轮换开关（conftest.spin_on）开着出的卡另记一份
    if key in STUDIES:
        return STUDIES[key]
    tid, kw, opt = CARDS[name]
    real, encs, args = charts._gif_encode, [], []

    def spy(cv, plan, order, scale, kinds=None):
        if not getattr(cv, "diamond_layers", False):               # 硬线上「不带层再出一遍」的那一张：不走精简写法
            return real(cv, plan, order, scale, kinds)
        got = both_writers(cv, plan, order, scale, kinds)
        encs.append(got)
        args.append((cv, plan, order))
        return got["lean"]
    spy.real = real
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(charts, "_gif_encode", spy)
        if opt.get("own"):                                         # 自己那一行的变体：只有 report_diamond.OWN_ROW 这一处开关
            mp.setattr(RD, "OWN_ROW", opt["own"])
        s = T.shot(tid, motion="gif", cache=False, **kw)
        if opt.get("own"):                                         # 持有者在第 2 行，那一行真的是这个变体的行模块
            assert s["cv"].row_slots[1]["deco"] == {"mode": "full", "variant": opt["own"]}
    assert encs and s["info"]["motion"], name
    if opt.get("x2"):                                              # 2 倍档：_motion_gif 的档里第一个 2 倍的（时间线同它排的）
        cv, _plan, order = args[0]
        c = next(c for c in (getattr(cv, "gif_tiers", None) or charts.SPIN["fallback"]) if c["scale"] == 2)
        plan = charts.spin_plan(len(order), c["tr"], c["sweeps"], c["sweep_n"], bool(getattr(cv, "mark", None)))
        encs.append(both_writers(cv, plan, order, 2))
    out = {"png": s["png"], "info": s["info"], "enc": encs, "keep": args[0] if name in FAST else None}
    del s, args
    STUDIES[key] = out
    return out


@pytest.fixture(scope="module", autouse=True)
def _released():
    yield
    STUDIES.clear()
    T.SHOTS.clear()


@pytest.fixture(autouse=True)
def _restored():
    old = (RD.ENABLED, RD.OWN_ROW, charts.GIF_LEAN)
    yield
    RD.ENABLED, RD.OWN_ROW, charts.GIF_LEAN = old


# ---------------------------------------------------------------- 整张卡
def test_cards_cover_what_the_review_asked_for():
    """名单本身：默认档 3 倍的铂金和钻石各一张、一次 2 倍档的编码、自己那一行变体 B（持有者在第 2 行）、最坏组合
    （三个钻石 + 宗师 + 铂金、最长的名字、带短评）；快档只留一张。"""
    assert CARDS["plat"][0] in RD.PLATINUM and CARDS["diamond"][0] in RD.CANVAS and CARDS["x2"][2] == {"x2": True}
    own = CARDS["own_b"]
    assert own[2] == {"own": "B"} and own[1]["fames"][0] is None and own[1]["fames"][1] in RD.CANVAS and RD.OWN_ROW == "A"
    fames = WORST["fames"]
    assert sum(t in RD.CANVAS for t in fames) == 3 and fames[0] in RD.CANVAS and H.TIER_OF[fames[3]] == "T0"
    assert fames[4] in RD.PLATINUM and WORST["names"] == T.LONG and CARDS["worst"][1].get("comments", True)
    assert [p.values[0] for p in EVERY if not p.marks] == list(FAST) and len(FAST) == 1


@pytest.mark.parametrize("name", EVERY)
def test_lean_gif_structure(name):
    """精简写法出的文件逐块合规（见文件头的说明）；Pillow 的写法过同一个解析（它每帧带一份局部色表：解析没有放水）。"""
    st = study(name)
    if CARDS[name][2].get("x2"):
        assert [e["scale"] for e in st["enc"]][-1] == 2
    for n, e in enumerate(st["enc"]):
        g = parse(e["lean"])
        fr = g["frames"]
        assert (g["w"], g["h"]) == Image.open(io.BytesIO(e["lean"])).size and g["gct"] == 256, (name, n)
        assert g["netscape"] == 1 and g["loop"] == 0, (name, n)
        assert len(fr) == e["frames"] >= 15 and fr[0]["box"] == (0, 0, g["w"], g["h"]), (name, n)
        for k, f in enumerate(fr):
            assert not f["lct"] and not f["interlace"], (name, n, k)
            assert f["gce"]["disposal"] == 1 and f["gce"]["transp"] and f["gce"]["tidx"] == 255, (name, n, k)
            assert f["eoi"] and f["after"] == 0 and f["first_clear"], (name, n, k)
        ref = parse(e["ref"])
        assert all(f["lct"] == 256 for f in ref["frames"][1:]) and not ref["frames"][0]["lct"], (name, n)
    assert st["info"]["motion"] in [e["lean"] for e in st["enc"]]          # 发出去的那一份就是量过的其中一次


@pytest.mark.parametrize("name", EVERY)
def test_lean_gif_is_pillows_animation_frame_by_frame(name):
    """同一组帧两种写法：帧数、循环、每帧时长、每帧 RGBA 逐像素相同；每帧写的矩形和 LZW 数据相同，只少了局部色表。"""
    st = study(name)
    for n, e in enumerate(st["enc"]):
        (a, la), (b, lb) = decoded(e["lean"]), decoded(e["ref"])
        assert len(a) == len(b) == e["frames"] and la == lb == 0, (name, n)
        for k, ((fa, da), (fb, db)) in enumerate(zip(a, b)):
            assert da == db and da and da % 10 == 0, (name, n, k)
            assert ImageChops.difference(fa, fb).getbbox() is None, (name, n, k)
        ga, gb = parse(e["lean"])["frames"], parse(e["ref"])["frames"]
        assert [(f["box"], f["gce"], f["lzw"]) for f in ga] == [(f["box"], f["gce"], f["lzw"]) for f in gb], (name, n)
        assert len(e["ref"]) - len(e["lean"]) == 768 * (len(a) - 1), (name, n)
    first = Image.open(io.BytesIO(st["info"]["motion"])).convert("RGB")     # 帧 0 = 静态图（量化后的差只在零星像素上）
    d = ImageChops.difference(first, Image.open(io.BytesIO(st["png"])).convert("RGBA").convert("RGB")).convert("L")
    assert d.point(lambda v: 255 if v > 40 else 0).histogram()[255] <= first.width * first.height * .002


@pytest.mark.parametrize("name", EVERY)
def test_frame_boxes_are_the_whole_frame_difference(name):
    """精简写法的前提：每一帧给 _gif_pack 的范围 = 这一帧和上一帧整帧相减的包围盒（不大不小），没有一帧是空的。
    （被并掉的帧不在这里面——并错了帧数 / 时长就和 Pillow 的写法对不上，上一条测试管。）"""
    st = study(name)
    for n, e in enumerate(st["enc"]):
        assert e["bad"] == [], (name, n, e["scale"], e["bad"][:3])


@pytest.mark.usefixtures("spin_on")                    # 只有雷达轮换才有的行为（RADAR_SPIN，见 conftest.spin_on）
def test_frame_boxes_hold_for_an_order_the_timeline_never_makes():
    """「两帧的差出不了两帧改过的几块」不靠时间线怎么排：近色沿用（_carry）会改写这一帧没贴过的块——字标扫光帧后面直接跟
    雷达过渡帧时，过渡帧的字标框里沿用了扫光帧的色号，再后面的落定帧要把它们换回来，而这两帧谁都没往字标框里贴过东西
    （REVIEW5 PR 之前要改的 2；spin_plan 今天总在中间隔一张落定帧，所以线上没有出过）。"""
    cv, _plan, order = study("plat")["keep"]
    assert len(order) >= 2 and cv.mark and cv.radar
    plan = [({0: 1.0}, None, 400), ({0: 1.0}, .3, 40), ({0: 1.0}, .5, 40), ({0: .5, 1: .5}, None, 60), ({1: 1.0}, None, 400),
            ({1: .5, 0: .5}, None, 60)]
    carried = []
    carry = charts._carry

    def spy(fr, shown, box):
        before = fr.crop(box).tobytes()
        carry(fr, shown, box)
        carried.append(fr.crop(box).tobytes() != before)
    charts._carry = spy
    try:
        got = both_writers(cv, plan, order, charts.SCALE)
    finally:
        charts._carry = carry
    assert any(carried)                                                    # 这条时间线上沿用确实改了像素
    assert got["frames"] == len(plan) and got["bad"] == [], got["bad"]
    (a, _la), (b, _lb) = decoded(got["lean"]), decoded(got["ref"])
    assert len(a) == len(b) == len(plan)
    for k, ((fa, da), (fb, db)) in enumerate(zip(a, b)):
        assert da == db and ImageChops.difference(fa, fb).getbbox() is None, k


# ---------------------------------------------------------------- 退路
def _toy_frames() -> tuple:
    """三张 96 × 64 的 P 图（同一张色表，色号 255 留给透明）+ 时长 + 每帧的范围。"""
    pal = [v for i in range(256) for v in (i, (i * 7) % 256, 255 - i)]
    frames = []
    for n in range(3):
        im = Image.new("P", (96, 64), 3)
        im.putpalette(pal)
        im.paste(40 + n, (8, 8, 60, 40))
        for y in range(10 + n, 30 + n):                                     # 一块逐行不同的东西：行序错了一眼看得出
            im.paste(60 + y, (20 + 5 * n, y, 50 + 5 * n, y + 1))
        frames.append(im)
    bbs = [None] + [ImageChops.subtract_modulo(b, a).getbbox() for a, b in zip(frames, frames[1:])]
    return frames, [100, 60, 250], bbs


def _force_interlace(monkeypatch) -> list:
    """让 Pillow 的单帧 GIF 存成隔行的（哪天它的单帧输出变了的样子）；多帧存盘（Pillow 自己的写法）不动。→ 记次数的表。"""
    save, hits = Image.Image.save, []

    def forced(self, fp, format=None, **kw):
        if format == "GIF" and not kw.get("save_all"):
            kw["interlace"] = True
            hits.append(1)
        return save(self, fp, format, **kw)
    monkeypatch.setattr(Image.Image, "save", forced)
    return hits


def test_pack_writes_a_valid_file_from_plain_frames():
    """不出卡的最小例子：三张 P 图 → 结构合规、时长和循环对、每帧解出来就是给它的那一帧。"""
    frames, durs, bbs = _toy_frames()
    data = charts._gif_pack(frames, durs, bbs)
    g = parse(data)
    assert g["netscape"] == 1 and g["loop"] == 0 and [f["gce"]["delay"] * 10 for f in g["frames"]] == durs
    assert [f["box"] for f in g["frames"][1:]] == [(b[0], b[1], b[2] - b[0], b[3] - b[1]) for b in bbs[1:]]
    assert not any(f["lct"] or f["interlace"] for f in g["frames"]) and all(f["eoi"] and not f["after"] for f in g["frames"])
    got, loop = decoded(data)
    assert loop == 0 and [d for _f, d in got] == durs
    for (im, _d), src in zip(got, frames):
        assert ImageChops.difference(im.convert("RGB"), src.convert("RGB")).getbbox() is None


def test_image_data_refuses_interlaced_and_local_table():
    """_gif_image_data 取出来的数据要接在我们自己写的图像描述后面（标志位 0）：单帧是隔行存的 / 带局部色表 → 抛错，
    不能悄悄接上去（隔行的数据按逐行解，行序整块错位而且不报错）。"""
    frames, _durs, _bbs = _toy_frames()
    plain, inter = io.BytesIO(), io.BytesIO()
    frames[1].save(plain, "GIF", optimize=False, interlace=False)
    frames[1].save(inter, "GIF", optimize=False, interlace=True)
    plain, inter = plain.getvalue(), inter.getvalue()

    def flags_at(data):                                                    # 单帧（GIF87a，没有扩展块）：图像描述紧跟全局色表
        i = 13 + 3 * (2 << (data[10] & 7))
        assert data[10] & 0x80 and data[i:i + 1] == b","
        return i + 9
    at = flags_at(plain)
    assert plain[at] == 0 and inter[flags_at(inter)] == 0x40               # Pillow 真的写了隔行位，别的位没动
    body = charts._gif_image_data(plain)
    assert body[0] == 8 and body[-1] == 0 and plain[at + 1:] == body + b";"
    assert lzw_pixels(_sub_blocks(body, 1)[1], 8, 96 * 64) == {"px": 96 * 64, "eoi": True, "after": 0, "first_clear": True}
    with pytest.raises(ValueError, match="隔行"):
        charts._gif_image_data(inter)
    for bit in (0x40, 0x80):
        with pytest.raises(ValueError):
            charts._gif_image_data(plain[:at] + bytes((bit,)) + plain[at + 1:])


def test_pack_refuses_interlaced_parts(monkeypatch):
    """Pillow 给的子帧要是隔行的，_gif_pack 整个抛错（由 _gif_encode 退回 Pillow 的写法），不出一个行序错乱的文件。"""
    frames, durs, bbs = _toy_frames()
    hits = _force_interlace(monkeypatch)
    with pytest.raises(ValueError, match="隔行"):
        charts._gif_pack(frames, durs, bbs)
    assert hits


def test_interlaced_parts_fall_back_to_pillows_writer(monkeypatch, caplog):
    """走真的编码：子帧隔行 → 这一次编码按 Pillow 的写法写（和关着 GIF_LEAN 逐字节相同），记一条 warning。"""
    st = study("plat")
    cv, plan, order = st["keep"]
    ref = st["enc"][0]["ref"]
    hits = _force_interlace(monkeypatch)
    with caplog.at_level("WARNING"):
        got = charts._gif_encode(cv, plan, order, charts.SCALE)
    assert hits and got == ref
    assert any("精简写法" in r.getMessage() and r.exc_info and "隔行" in str(r.exc_info[1]) for r in caplog.records)


def test_whole_card_falls_back_when_pack_raises(monkeypatch, caplog):
    """_gif_pack 抛任何异常 → 整张卡照常出：动图是 Pillow 的写法（和关着 GIF_LEAN 逐字节相同：每帧各带局部色表），
    静态图不变，帧 0 = 静态图，info 里的帧数 / 字节照实写，日志里有一条 warning。"""
    st = study("plat")
    tid, kw, _opt = CARDS["plat"]
    calls = []

    def boom(frames, durs, bbs):
        calls.append(len(frames))
        raise RuntimeError("boom")
    monkeypatch.setattr(charts, "_gif_pack", boom)
    with caplog.at_level("WARNING"):
        s = T.shot(tid, motion="gif", cache=False, **kw)
    mv, ref = s["info"]["motion"], st["enc"][-1]["ref"]
    assert calls == [st["enc"][-1]["frames"]] and mv == ref and s["png"] == st["png"]
    assert any("精简写法" in r.getMessage() and r.levelname == "WARNING" for r in caplog.records)
    g = s["info"]["gif"]
    assert (g["frames"], g["bytes"], g["plan"]) == (calls[0], len(ref), st["info"]["gif"]["plan"]) and len(mv) <= charts.MAX_BYTES
    assert all(f["lct"] == 256 for f in parse(mv)["frames"][1:])
    (a, la), (b, lb) = decoded(mv), decoded(st["info"]["motion"])
    assert la == lb == 0 and len(a) == len(b)
    for k, ((fa, da), (fb, db)) in enumerate(zip(a, b)):
        assert da == db and ImageChops.difference(fa, fb).getbbox() is None, k
