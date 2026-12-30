"""名人堂分层战报 ③ 期第 3 轮：铂金 / 钻石基座（seamstress/report_diamond/；规格 BASE.md）。

量的东西：
- 开关（report_diamond.ENABLED，默认关）：关着时任何出图都不进新画法（所有平台都跑），PNG / GIF 和 origin/main 逐字节
  相同（只在钉住 Pillow 版本的那个 CI job 里比字节，见 .github/workflows/tests.yml 的 hof-identity）；
- 范围：只有 Discord 横版整卡；竖版 / 本机小窗 / 斗魂开着开关也和关着逐字节相同；
- 五个称号各一个冒烟测试；注册表（一处登记）；D4 遮罩灰度结构量；装饰离字 ≥ 1u、零压字；对比度；金色规则；搭档规则；
  主角行的字号例外只在钻石主角行；高度余量（加高不能让一张卡丢短评）；三级退路；动图的时间线和硬线。
跑得久的（整套状态的扫、动图、字节比对）标了 slow：PR 上的 Windows / macOS 不跑，hof-identity job 用 --runslow 跑。
每张卡只渲染一次（模块级缓存 SHOTS）。只用 Pillow（CI 不装 numpy）。"""
from __future__ import annotations

import contextlib
import dataclasses
import gc
import io
import math
import os
import sys
import weakref

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import hof_identity as H  # noqa: E402
from seamstress import charts, report_diamond as RD, report_skin as RS, title_visual as V  # noqa: E402
from seamstress.report_diamond import art, core, hf_couture, hf_dragon_robe, hf_twin_souls, metric, platinum  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

DEFAULT_SWITCH = RD.ENABLED                                # 模块刚导入时的值
DIAMOND = tuple(t for t in RD.CANVAS if t in V.DIAMOND)    # 称号从注册表里来：加一个称号不用改这个文件里的名单和个数
# 宗师画布（整张卡自己画，契约不同：没有名牌 / 金属框 / 行模块 / 本 PR 不带动效）在 tests/test_hf_fleece.py 等各自的文件里测
GRANDMASTER = tuple(t for t in RD.CANVAS if t in V.GRANDMASTER)
PLAT = tuple(RD.PLATINUM)
FIVE = PLAT + DIAMOND
LONG = ["Thunderlord Malzahar", "xX Shadow Reaper Xx", "Bartholomew the 3rd", "Quintessential Mid", "NoFlashNoProblem77"]
# 降部多的名字（g j p q y、ç ğ）、16 字符的 Riot ID + 5 位 tag、全角 / 中日韩的名字；一句带降部的短评
DESCENDERS = ("gjpqy gjpq", "Gumayusi", "Tyler1", "imaqtpie", "Çağlar Öz", "ygjpqy")
EDGE_NAMES = ("QQQQQQQQgggggggg#12345", "ＡＢＣｇｊｐｑｙ", "一二三四五六七", "格温宝宝", "Ångström", "ミッドレーンの")
DESC_CM = "A win that actually means something, gjpqy."
ENTRY = ("ground", "canvas", "plaque", "row_hero", "under_box", "row_under", "row_deco", "capsule_motif", "capsule_punch",
         "plat_frame", "finish")                           # 新画法的全部入口（开关关着：一个都调不到）
NAVY = charts._rgb(charts.S["surface3"])[:3]
# 字节比对的参照：origin/main 在下面这个环境里对 hof_identity.cases() 的输出（python tests/hof_identity.py 生成；0909de6 上生成，
# 第四轮变基到 e3a4ec6 后在 main 上重新生成过一遍，43 项一项不差，所以这张表没有动）
# 合并以后这张表不再是「main 的输出」，而是一张冻结的快照（REVIEW3 9.6）：它只保证「开关关着的输出没有被无意改动」。
# 以后哪个 PR 正当地改了默认卡 / 原来的铂金画法的卡面，这个 job 会红——那时由改卡面的 PR 作者在钉住的环境里重新生成
# （python tests/hof_identity.py），在 PR 说明里写明哪几项变了、为什么，由审这个 PR 的人对着前后图确认；不要为了让它变绿
# 而顺手重生成。
# 2026-12-28（PR 153，两行胶囊字小一号）：重新生成，变了 12 项，全是英文卡（只有英文称号会折两行），中文 31 项不变。
# 2026-12-28（动图调色板给雷达图例 / 叠图线的混色留格，charts._radar_keep）：重新生成，变了 6 项，全是峡谷 GIF 的动图那一半
# （默认卡 + 5 张铂金 / 钻石卡的 GIF）；所有 PNG、斗魂的 2 张 GIF（没有雷达）不变。
# 2026-12-28（PR 155，内置短评换句子池和抽句，又按名次 / 人数核查改写了一批句子）：重新生成。和 main 比变了 20 项，全是带短评的卡
# （短评那一列文字不同；卡是调色板 PNG，换了文字整张调色板会微调，所以其余像素有 1–10 级的细小差），不带短评的 base 卡一项不变。
# 2026-12-30（PR 149，评分 v4）：重新生成。变了 39 项：峡谷卡分数 / 名次 / 称号随 v4 变（含 local / tall 两张峡谷样卡）；斗魂、大乱斗 4 项不变。
# 2026-12-30（雷达叠放，George 12-30：面积大的在下、小的在上，GIF 里雷达不再轮换）：在 PR 155 / 149 之后重新生成。变了 39 项，全是带本队雷达的卡
# （峡谷 35 项 + 竖版 / 大乱斗 4 项）；本机小窗、斗魂 4 项不变。charts.RADAR_SPIN = True 时 43 项全部等于 main 3cc28cf 的参照（只有雷达变了）。
# 叠放的 GIF 调色板给 PNG 上的线色各留格（charts._stack_png_tones，评审 PR 183 的名人堂卡线色）：峡谷 6 张 GIF 的动图那一半又变了，PNG 不变。
MAIN_ENV = ('linux', '13.0.0', '2.14.3', '1.3')
MAIN_SHA = {
    "rift|None|win|cm|zh|gif": "e12a89160c70496ea4f6+8cc507e0ae83520c64ad",
    "rift|None|win|base|zh|": "430c9ad2d511ae20ec44",
    "rift|None|lose|cm|en|": "eb4ba2a3013893860114",
    "rift|None|lose|base|en|": "c470467f49c4125fb178",
    "rift|hf_thimble|win|cm|zh|": "9c61c6f7201afd17b207",
    "rift|hf_thimble|win|base|zh|": "b2f016e668574693f798",
    "rift|hf_thimble|lose|cm|zh|": "2eedb3e4b5ddc1b9c5d4",
    "rift|hf_brocade|win|cm|en|": "f687095537f5593a07df",
    "rift|hf_brocade|win|base|en|": "ef4785eb7a97b4bc7547",
    "rift|hf_brocade|lose|cm|zh|": "b111b48d170e618d30e3",
    "rift|hf_brocade|lose|base|zh|": "80bd31c9e4650dee0f90",
    "rift|hf_loom|win|cm|zh|": "dadbce7151783c578133",
    "rift|hf_loom|win|base|zh|": "8ce27d6db09532e344a0",
    "rift|hf_loom|lose|cm|en|": "9735c2935da11189b5ae",
    "rift|hf_spindle|win|cm|zh|": "b18bd8f44560ae022275",
    "rift|hf_spindle|win|base|zh|": "152fe18164afa1457bfb",
    "rift|hf_spindle|lose|cm|zh|": "0120909083721e6fd877",
    "rift|hf_spindle|lose|base|zh|": "98875b40f2264f6e1f39",
    "rift|hf_red_thread|win|cm|en|gif": "e0a22ec124084442c96c+a165cc0b5a65a43d7d31",
    "rift|hf_red_thread|win|base|en|": "d2dc05c0c7c810a0c7d6",
    "rift|hf_red_thread|lose|cm|zh|": "f320f6a8ef4e47b1d8d8",
    "rift|hf_lighthouse|win|cm|zh|gif": "7ba52dd576d5feebda8a+c812d54736e5b7b69042",
    "rift|hf_lighthouse|win|base|zh|": "8d7563a42b517f56e390",
    "rift|hf_lighthouse|lose|cm|en|": "092f9ae2365e13165d63",
    "rift|hf_lighthouse|lose|base|en|": "f2c6f94c881a067ff930",
    "rift|hf_couture|win|cm|zh|gif": "f218404c1019b80db3f5+5cc29309f28c69f6606d",
    "rift|hf_couture|win|base|zh|": "78aec918a12b8a10b996",
    "rift|hf_couture|lose|cm|zh|": "347c958a2eb7e7cab075",
    "rift|hf_twin_souls|win|cm|en|gif": "f7857ed6e720778d506d+bc9d7c05f19941e83c5f",
    "rift|hf_twin_souls|win|base|en|": "80202575243ebde794f3",
    "rift|hf_twin_souls|lose|cm|zh|": "157dc173ee24b2603e8e",
    "rift|hf_twin_souls|lose|base|zh|": "759ef57315e4fa512a14",
    "rift|hf_dragon_robe|win|cm|zh|gif": "373a0b1968a6b81f236d+87148be8d68b0832f5f7",
    "rift|hf_dragon_robe|win|base|zh|": "bc6432d7058331266094",
    "rift|hf_dragon_robe|lose|cm|en|": "f815d18abd3e3934fa67",
    "tall|hf_couture": "a7025f1af940606c30fe",
    "local|hf_couture": "21cf89be2c435ba52206",
    "arena|hf_couture": "9b84f75fb6f9d273c14d+45c437566934617ceceb",
    "aram|hf_couture": "36f4670e379aac8dac5a",
    "tall|hf_red_thread": "a7025f1af940606c30fe",
    "local|hf_red_thread": "a65f5eae56e986b27db9",
    "arena|hf_red_thread": "8084bcea51734de7e757+5b86b813cfce91d85def",
    "aram|hf_red_thread": "751ec4e21c9a6942d4ff",
}


REPS: dict = {}
SHOTS: dict = {}
RENDERS = [0]
SHOTS_MAX = 24             # 一张缓存的卡带着整张画布（3300 × 4000 的 RGBA，约 50 MB）：只留最近用过的这么多张，文件跑完清空


def rep_of(name: str):
    if name not in REPS:
        REPS[name] = {"win": lambda: H.rift(3, True), "lose": lambda: H.rift(5, False), "arena": lambda: H.mode(3, "CHERRY"),
                      "aram": lambda: H.mode(7, "ARAM")}[name]()
    return REPS[name]


def lose_tie(rep: str, rows: list) -> list:
    """拼旗测试用的负局（rift(5, False)）本来本队名次是 1 / 2 / 2 / 4 / 5（并列第 2，测「=2」那一组靠它）。main 的评分 v4
    （PR 149）改了分数，这一局不再并列：这里把本队第 3 个计分的人的名次写回 2，还原原来的并列（只改名次，分数不动）。"""
    if rep != "lose":
        return rows
    mine = [r for r in rows if r["mine"] and r["scored"]]
    if len(mine) >= 3 and [r["rank"] for r in mine[:3]] == [1, 2, 3]:
        mine[2]["rank"] = 2
    return rows


@contextlib.contextmanager
def switch(on: bool):
    old = RD.ENABLED
    RD.ENABLED = on
    try:
        yield
    finally:
        RD.ENABLED = old


@contextlib.contextmanager
def first_comment(text):
    """这一段里出的卡，本队第一名那一行的短评换成 text（夹具自带的短评没有降部；None = 不换）。"""
    if text is None:
        yield
        return
    rows_of = H.rows_of

    def patched(*a, **k):
        rows = rows_of(*a, **k)
        own = RS.owner_row(rows)
        if own is not None:
            own["comment"] = text
        return rows
    H.rows_of = patched
    try:
        yield
    finally:
        H.rows_of = rows_of


def shot(tid, rep: str = "win", *, on: bool = True, fames=None, lang: str = "zh", motion: str = "", comments: bool = True,
         layout: str = "wide", names=None, kw=None, budget=None, probe=None, cache: bool = True, comment=None) -> dict:
    """一张卡（缓存）：{"png", "info", "rows", "cv"（出图用的画布）, "img"（画布像素，6 px/u）}。
    comment = 第一名那一行的短评换成这一句。"""
    fames = tuple(fames) if fames is not None else (tid, None, H.OTHER["T3"], None, None)
    key = (fames, rep, on, lang, motion, comments, layout, tuple(names or ()), tuple(sorted((kw or {}).items())), budget, probe,
           comment, RD.OWN_ROW, tuple(sorted(RD.OWN_ROW_BY_TITLE.items())), charts.RADAR_SPIN)   # 轮换开关（conftest.spin_on）另记
    if cache and key in SHOTS:
        SHOTS[key] = SHOTS.pop(key)                         # 最近用过的排到最后
        return SHOTS[key]
    got = {}
    framed = charts._framed

    def spy(cv, *a, **k):
        got["cv"] = cv
        return framed(cv, *a, **k)
    charts._framed = spy
    tok = core.PROBE.set(probe)
    keep = core.KEEP.set(True)                              # 测试要在出图之后再调瞬间的画法
    try:
        with switch(on), first_comment(comment):
            k2 = dict(H.DIMS if kw is None else kw)
            if budget:
                k2["gif_budget"] = budget
            png, info, rows = H.render(rep_of(rep), list(fames), lang, motion, comments, layout, names, k2)
    finally:
        core.KEEP.reset(keep)
        core.PROBE.reset(tok)
        charts._framed = framed
    out = {"png": png, "info": info, "rows": rows, "cv": got.get("cv")}
    if cache:
        SHOTS[key] = out
        while len(SHOTS) > SHOTS_MAX:
            SHOTS.pop(next(iter(SHOTS)))
    RENDERS[0] += 1
    if RENDERS[0] % 6 == 0:                                # 测试里留着瞬间的闭包（KEEP）→ 画布是循环垃圾，隔几张收一次
        gc.collect()
    return out


def canvas_rgb(s: dict):
    return s["cv"].img.convert("RGB")


def contrast(a: tuple, b: tuple) -> float:
    la, lb = V.luminance(a), V.luminance(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


@pytest.fixture(scope="module", autouse=True)
def _shots_released():
    yield
    SHOTS.clear()
    REPS.clear()


@pytest.fixture(autouse=True)
def _switch_restored():
    old, table = RD.ENABLED, dict(RD.OWN_ROW_BY_TITLE)
    yield
    RD.ENABLED = old
    RD.OWN_ROW_BY_TITLE.clear()
    RD.OWN_ROW_BY_TITLE.update(table)


# ---------------------------------------------------------------- 开关、注册表
def test_switch_is_off_by_default():
    assert DEFAULT_SWITCH is False
    assert RD.enabled() is False
    with switch(True):
        assert RD.enabled() is True
        with RD.suspended():
            assert RD.enabled() is False                   # 硬线重出那一遍：按开关关着
    assert RD.row_plan(H.rows_of(rep_of("win"), ["hf_couture", "hf_twin_souls", None, None, None])) == {}


def test_registries_are_one_place():
    """一处登记：钻石画布在 CANVAS（每个称号一个文件），铂金基座在 PLATINUM；title_visual.DIAMOND 的每一项这里都有画法。"""
    assert set(RD.CANVAS) == set(V.DIAMOND) | set(V.GRANDMASTER) and RD.PILOT == tuple(RD.CANVAS)
    assert set(DIAMOND) == set(V.DIAMOND) and set(GRANDMASTER) == set(V.GRANDMASTER) and not set(V.DIAMOND) & set(V.GRANDMASTER)
    assert set(RD.PLATINUM) == set(PLAT)
    for tid in GRANDMASTER:                                 # 宗师：T0，整张卡自己画（两个入口都在自己的文件里）
        spec = RD.CANVAS[tid]
        assert V.TITLES[tid].tier == "T0" and spec.tid == tid and RD.whole_card(tid)
        assert spec.paint_ground.__module__.endswith(tid) and spec.paint_canvas.__module__.endswith(tid)
        assert "full" in spec.states and set(spec.ground) == {"win", "lose"} and spec.own is None
    assert not [t for t in DIAMOND if RD.whole_card(t)]
    for tid in DIAMOND:
        spec = RD.CANVAS[tid]
        assert V.TITLES[tid].tier == "T1" and spec.tid == tid
        assert spec.hero.__module__.endswith(tid) and spec.build.__module__.endswith(tid)
        for fn in (spec.hero, spec.under, spec.over, spec.header, spec.build, spec.row_under, spec.row_deco, spec.motif):
            assert callable(fn)
        assert spec.plaque in art.PLAQUE_ENDS and "full" in spec.states and set(spec.ground) == {"win", "lose"}
        assert V.DIAMOND[tid]["metal"] in core.METAL
    n = len(DIAMOND)                                        # 每个称号自己的名牌收头和母题，没有两个撞的（不写死有几个称号）
    assert n >= 1 and len({RD.CANVAS[t].plaque for t in DIAMOND}) == n and len({RD.CANVAS[t].motif for t in DIAMOND}) == n
    for tid, base in RD.PLATINUM.items():
        assert V.TITLES[tid].tier == "T2" and base.family == V.TITLES[tid].family and callable(base.punch) and callable(base.frame)
    assert len({b.family for b in RD.PLATINUM.values()}) == len(RD.PLATINUM)
    # 公共文件里不出现称号的名字（REVIEW3 B5）：入口都按注册表上的字段走。唯一的例外是包的 __init__ 里那一条写死的
    # `from . import <画法模块>`（打包程序要靠它找到这些文件，见 test_every_diamond_module_is_a_static_import）——比的时候把它去掉
    import ast
    import inspect
    for mod in (RD, core, metric):
        src = inspect.getsource(mod)
        if mod is RD:
            drop = {ln for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom) and n.level == 1 and not n.module
                    for ln in range(n.lineno, n.end_lineno + 1)}
            src = "\n".join(line for i, line in enumerate(src.splitlines(), 1) if i not in drop)
        assert not [tid for tid in V.TITLES if tid in src], mod.__name__
    # 版式对齐的线都从 charts 的几何推，不写死
    g = charts._geo_wide(charts.S["wide"]["margin"][0], charts.S["wide"]["rank_col"][1], False)
    assert (core.RANK_CX, core.NAME_X, core.STRIP) == (g["rank_cx"], g["name_x"], g["strip"]) and core.DIV_X == charts.S["wide"]["seam_x"]


@pytest.mark.parametrize("case", ["five", "tall", "local", "arena", "aram"])
def test_switch_off_never_enters_new_code(monkeypatch, case):
    """开关关着：新画法的入口一个都调不到（所有平台都跑；和 main 逐字节相同在钉版本的 job 里另比）。"""
    def boom(*a, **k):
        raise AssertionError("开关关着却进了 report_diamond 的画法")
    for name in ENTRY:
        monkeypatch.setattr(RD, name, boom)
    for t in RD.CANVAS.values():
        monkeypatch.setattr(core.Layer, "commit", boom)
    monkeypatch.setattr(charts, "_gif_pack", boom)                         # 动图的精简写法也只给带称号层的卡用
    monkeypatch.setattr(charts, "_gif_changed", boom)
    with switch(False):
        if case == "five":
            assert H.render(rep_of("win"), ["hf_couture", "hf_twin_souls", "hf_lighthouse", None, None], motion="gif", kw=H.DIMS)[1]["motion"]
        if case == "five":
            for fames in (["hf_couture", "hf_twin_souls", "hf_lighthouse", "hf_dragon_robe", "hf_red_thread"],
                          ["hf_red_thread", "hf_dragon_robe", "hf_couture", "hf_lighthouse", "hf_twin_souls"]):
                png, info, _ = H.render(rep_of("win"), fames)
                assert png and "diamond_state" not in info
        elif case == "tall":
            assert H.render(rep_of("win"), ["hf_couture", "hf_red_thread", None, None, None], layout="tall")[0]
        elif case == "local":
            assert H.render(rep_of("win"), ["hf_twin_souls", "hf_lighthouse", None, None, None],
                            kw={"dims": False, "me_mark": True, "mark": False})[0]
        elif case == "arena":
            assert H.render(rep_of("arena"), ["hf_dragon_robe", "hf_red_thread"])[0]
        else:
            assert H.render(rep_of("aram"), ["hf_couture", "hf_lighthouse", None, None, None])[0]


@pytest.mark.slow
def test_switch_off_is_byte_identical_to_main():
    """开关关着：43 张卡（默认 / 黑铁 / 铂金 / 钻石 / 宗师 × 胜负 × 有无短评，含 8 张 GIF：峡谷 6 + 斗魂 2，竖版 / 本机小窗 / 斗魂 / 大乱斗）
    的 PNG 和 GIF 与 origin/main 逐字节相同。PNG / GIF 的字节跟 Pillow、FreeType、zlib 的版本走（Pillow 的 Linux 轮子用的是
    系统的 libz，所以 zlib 的版本跟着系统镜像走，不跟着 Pillow 走）：环境和生成参照时不同 → 跳过；设了
    SEAMSTRESS_REQUIRE_IDENTITY=1（CI 的 hof-identity job）→ 不跳过，照样比，保证这条测试真的在 CI 里跑——字节相同就过
    （环境不同但出的字节一样，不算问题），不同就失败并把环境的差别一起报出来。"""
    env = H.environment()
    require = os.environ.get("SEAMSTRESS_REQUIRE_IDENTITY") == "1"
    if env != MAIN_ENV and not require:
        pytest.skip(f"参照是在 {MAIN_ENV} 上生成的，现在是 {env}")
    note = "" if env == MAIN_ENV else f"（参照的环境 {MAIN_ENV}，现在是 {env}：先把 workflow 里钉的系统镜像 / Pillow 版本对上）"
    with switch(False):
        got = H.digests()
    assert set(got) == set(MAIN_SHA) and len(got) >= 40
    bad = [k for k in MAIN_SHA if got[k] != MAIN_SHA[k]]
    assert not bad, f"{len(bad)} / {len(MAIN_SHA)} 张卡和 main 不同：{bad[:6]}{note}"


def test_every_diamond_module_is_a_static_import():
    """title_visual.DIAMOND 里的每个称号，画法模块都必须在 report_diamond/__init__.py 里用写死的 `from . import <id>` 导入。
    按 id 算出模块名再 importlib 的写法，PyInstaller 的静态分析看不到，打包后的桌面软件里那个文件不会进包：整个包导不进来，
    桌面端静默按铂金画法出图、只有云端画钻石，而且没有别的测试会红（PM 审 PR 120）。两个 spec 也没有替它们写 hiddenimports。"""
    import ast
    import pathlib
    src = pathlib.Path(RD.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    static = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 1 and not n.module for a in n.names}
    missing = sorted((set(V.DIAMOND) | set(V.GRANDMASTER)) - static)
    assert not missing, f"这些钻石 / 宗师称号的画法模块没有写死的 import，打包后进不了包：{missing}"
    dyn = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
           and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("import_module", "__import__")]
    assert not dyn, "report_diamond/__init__.py 里不要按名字动态导入画法模块"
    assert set(RD.CANVAS) == set(V.DIAMOND) | set(V.GRANDMASTER)


# ---------------------------------------------------------------- 每个称号一个冒烟测试
@pytest.mark.parametrize("tid", FIVE)
def test_smoke(tid):
    s, d = shot(tid), shot(None)
    assert s["png"] and s["png"] != d["png"] and Image.open(io.BytesIO(s["png"])).size[0] == 1650
    cv = s["cv"]
    if tid in DIAMOND:
        assert s["info"]["diamond_state"] == "full" and cv.ground["tid"] == tid and cv.hero_slot["row"]["name"] == RS.owner_row(s["rows"])["name"]
        assert cv.frame_line_off and callable(cv.sig_main) and cv.sig.main and cv.sig.tid == tid
        assert s["info"]["h"] <= charts.S["wide"]["dims"]["max_h"]
        assert cv.skin_tag["u"] == RD.PLAQUE["u"][0]                       # 称号名 21u（显示级），不是铂金织唛的 15u
    else:
        assert "diamond_state" not in s["info"] and not hasattr(cv, "ground") and cv.plat
        assert s["info"]["h"] == d["info"]["h"]                            # 铂金不动卡高
        assert [x["box"] for x in cv.row_slots] == [x["box"] for x in d["cv"].row_slots]      # 不动任何一行
        assert getattr(cv, "sig", None) is None                            # 没有自己的动效


@pytest.mark.parametrize("layout", ["tall", "local", "arena"])
def test_out_of_scope_layouts_fall_back_cleanly(layout):
    """竖版 / 本机小窗 / 斗魂：开着开关也和关着逐字节相同（新东西只画在 Discord 横版整卡上）。"""
    for fames in (["hf_couture", "hf_red_thread", "hf_twin_souls", "hf_lighthouse", "hf_dragon_robe"],
                  ["hf_lighthouse", "hf_dragon_robe", "hf_red_thread", None, None])[:1 if layout == "tall" else 2]:
        kw = {"layout": "tall"} if layout == "tall" else ({"kw": {"dims": False, "me_mark": True, "mark": False}} if layout == "local"
                                                          else {"rep": "arena"})
        if layout == "arena":
            fames = fames[:2]
        a, b = shot(None, fames=fames, on=True, **kw), shot(None, fames=fames, on=False, **kw)
        assert a["png"] and a["png"] == b["png"] and "diamond_state" not in a["info"]


def test_holder_not_first_gets_row_decoration_only():
    """持有者不是第一名：没有画布（卡高、底色、页眉都不变），自己那一行有行装饰（评分条 + 起头的小件 + 名字底托），
    别的行一个像素不动。铂金不是第一名：只有胶囊（带冲孔）。"""
    d = shot(None, fames=[None] * 5)
    for fames in ([None, "hf_couture", None, "hf_twin_souls", None], [None, None, "hf_dragon_robe", None, None]):
        s = shot(None, fames=fames)
        cv, k = s["cv"], s["cv"].k
        assert not hasattr(cv, "ground") and s["info"]["h"] == d["info"]["h"] and s["png"] != d["png"]
        assert cv.sig.main is False and len(cv.sig.rows) == sum(1 for f in fames if f)      # 只有行内小动效，没有主瞬间
        diff = ImageChops.difference(canvas_rgb(s), canvas_rgb(d))
        for i, slot in enumerate(cv.row_slots):
            y0, y1 = round((slot["box"][1] - 2) * k), round((slot["box"][3] + 2) * k)
            band = diff.crop((0, y0 + 5 * k, diff.width, y1 - 5 * k)).getbbox()
            if fames[i]:
                assert slot["deco"]["mode"] == "full" and slot["name_u"] == charts.S["wide"]["sm"] and band
            else:
                assert "deco" not in slot and band is None
    fames = [None, "hf_red_thread", "hf_lighthouse", None, None]
    s, d = shot(None, fames=fames), shot(None, fames=fames, on=False)
    diff, k = ImageChops.difference(canvas_rgb(s), canvas_rgb(d)), s["cv"].k
    assert diff.getbbox()
    caps = [ImageChops.constant(diff.convert("L"), 0) for _ in s["cv"].cap_boxes]
    for x0, y0, x1, y1 in s["cv"].cap_boxes:                                # 两枚胶囊以外没有不同
        diff.paste((0, 0, 0), (round((x0 - 8) * k), round((y0 - 2) * k), round((x1 + 8) * k), round((y1 + 2) * k)))
    assert diff.getbbox() is None and len(caps) >= 2


def test_crowded_rows_go_quiet():
    rows = H.rows_of(rep_of("win"), ["hf_couture", "hf_twin_souls", "hf_dragon_robe", "hf_couture", None])
    with switch(True):
        plan = RD.row_plan(rows)
    assert sorted(plan.values()) == ["hero", "quiet", "quiet", "quiet"]
    with switch(True):
        assert sorted(RD.row_plan(rows[:3] + [dict(r, fame=None) for r in rows[3:]]).values()) == ["full", "full", "hero"]


# ---------------------------------------------------------------- 行模块（变体 B；report_diamond.OWN_ROW）
@contextlib.contextmanager
def own_row(v: str):
    old = RD.OWN_ROW
    RD.OWN_ROW = v
    try:
        yield
    finally:
        RD.OWN_ROW = old


def _row_share(s: dict, d: dict, i: int, **kw) -> float:
    """第 i 行的遮罩灰度占比（%，占整张卡）：这张卡和同一局的默认卡在这一行的范围里差了多少（量法同 metric；
    kw 可以换门槛：threshold = 灰度差多少级算数）。"""
    m = metric.of_canvas(canvas_rgb(s), s["cv"], canvas_rgb(d), d["cv"], **kw)
    sl, k = s["cv"].row_slots[i], metric.WIDTH / 550
    box = (0, round((sl["y"] - 3) * k), round(core.DIV_X * k), round((sl["y"] + sl["full"] + 1) * k))
    return 100.0 * m["mask"].crop(box).histogram()[255] / (m["size"][0] * m["size"][1])


def test_own_row_variant_is_one_constant_and_defaults_to_a():
    """自己那一行用哪一种做法：全局默认 RD.OWN_ROW 是 A（owner 还没挑），按称号的表是空的；每个钻石称号都登记了行模块（B）。"""
    assert RD.OWN_ROW == "A" and RD.OWN_ROW_BY_TITLE == {}
    assert all(isinstance(RD.CANVAS[t].own, core.Own) for t in DIAMOND)
    fames = [None, "hf_couture", None, None, None]
    a = shot(None, fames=fames)
    assert a["cv"].row_slots[1]["deco"] == {"mode": "full", "variant": "A"}
    with own_row("B"):
        b = shot(None, fames=fames)
        assert b["cv"].row_slots[1]["deco"] == {"mode": "full", "variant": "B"} and b["png"] != a["png"]
    with own_row("A"):
        assert shot(None, fames=fames, cache=False)["png"] == a["png"]


def test_own_row_variant_can_be_picked_per_title():
    """6b：盲测的线是「没过的那个称号退回 A」——按称号各选各的。RD.OWN_ROW_BY_TITLE 里有的称号用表里的，没有的用全局
    默认 RD.OWN_ROW；两个方向都行（默认 A、个别 B；默认 B、个别 A）。表只管哪一行走哪一种，别的行一个像素不动。"""
    one, two = DIAMOND[0], DIAMOND[1]
    fames = [None, one, two, None, None]
    all_a = shot(None, fames=fames)
    with own_row("B"):
        all_b = shot(None, fames=fames)

    def variants(s):
        return [s["cv"].row_slots[i]["deco"]["variant"] for i in (1, 2)]
    assert RD.own_variant(one) == RD.own_variant(None) == "A"
    RD.OWN_ROW_BY_TITLE[one] = "B"
    assert (RD.own_variant(one), RD.own_variant(two)) == ("B", "A")
    mixed = shot(None, fames=fames)
    assert variants(mixed) == ["B", "A"] and mixed["png"] not in (all_a["png"], all_b["png"])
    k = mixed["cv"].k
    rows = [tuple(round(v * k) for v in (0, sl["y"] - 1, core.DIV_X, sl["y"] + sl["full"] - 1)) for sl in mixed["cv"].row_slots]
    M, A, B = canvas_rgb(mixed), canvas_rgb(all_a), canvas_rgb(all_b)
    assert ImageChops.difference(M.crop(rows[1]), B.crop(rows[1])).getbbox() is None       # 表里的那一行 = 全 B 的那一行
    assert ImageChops.difference(M.crop(rows[2]), A.crop(rows[2])).getbbox() is None       # 不在表里的 = 全局默认
    with own_row("B"):                                                         # 反过来：默认 B，个别称号退回 A
        RD.OWN_ROW_BY_TITLE.clear()
        RD.OWN_ROW_BY_TITLE[two] = "A"
        assert variants(shot(None, fames=fames)) == ["B", "A"]
        RD.OWN_ROW_BY_TITLE[one] = "A"
        assert shot(None, fames=fames)["png"] == all_a["png"]
    RD.OWN_ROW_BY_TITLE.clear()
    assert shot(None, fames=fames)["png"] == all_a["png"]
    RD.OWN_ROW_BY_TITLE.update({t: "B" for t in DIAMOND})                         # 安静版不看表：≥ 3 行带装饰照旧都降成同一个
    crowded = [None, DIAMOND[0], DIAMOND[1], DIAMOND[2], None]
    q = shot(None, fames=crowded)
    assert all(sl["deco"] == {"mode": "quiet", "variant": "A"} for sl in q["cv"].row_slots[1:4])


# 行模块的遮罩灰度占比。第 5 轮是整卡的 2.4–3.9 %、主角行模块的 37–53 %；第 6 轮两个深色的是「一整条只深 13 级的垫板」
# （24 级的门槛量不到，8 级的门槛下 3.3 %）。两次盲测里持有称号的第二名都比没有称号的第一名先被看到，点名的是整条垫板和
# 包边的绳。6b 起三个称号同一种构成：名次牌 + 名字底下的一小件 + 本族的评分条，没有整条的面。
# min = 至少占整卡这么多 %；over_a = 至少是 A 的几倍；under_hero = 至多是主角行模块的几成；cover = 这一行信息带（名次栏
# 到评分栏、评分条以上）里和默认卡不同的像素至多占几成（第 5–6 轮是 1.0：整条都垫着）
OWN_SHARE = {"min": .2, "over_a": 1.2, "under_hero": .25, "cover": .4}


@pytest.mark.parametrize("tid", DIAMOND)
def test_own_row_b_is_a_reduced_hero_module(tid):
    """变体 B：持有者不是第一名时，自己那一行的名次坐在本族的一枚名次牌里、名字底下一小件、评分条是本族的做法。
    不加高、字号和几条基线都不动、别的行一个像素不动；没有整条的面，左页边里什么都没有；遮罩灰度里比 A 重、比第一名的
    主角行模块轻得多。"""
    fames = [None, tid, None, None, None]
    d, a = shot(None, fames=[None] * 5), shot(None, fames=fames)
    with own_row("B"):
        s = shot(None, fames=fames)
    cv, k = s["cv"], s["cv"].k
    slot, ds = cv.row_slots[1], d["cv"].row_slots[1]
    assert not hasattr(cv, "ground") and s["info"]["h"] == d["info"]["h"]
    assert slot["deco"] == {"mode": "full", "variant": "B"} and slot["name_u"] == charts.S["wide"]["sm"]
    for key in ("row", "gap", "y_rank", "y1", "y2", "y_mid", "y_cm", "y_seam", "y_score", "y_field", "sm", "md", "xs", "cm_u"):
        assert slot["q"][key] == ds["q"][key], key
    assert (slot["y"], slot["full"], slot["bar"][:3]) == (ds["y"], ds["full"], ds["bar"][:3])
    assert cv.sig.main is False and len(cv.sig.rows) == 1                   # 行内小动效还在
    diff = ImageChops.difference(canvas_rgb(s), canvas_rgb(d))
    for i, sl in enumerate(cv.row_slots):
        if i != 1:
            assert diff.crop((0, round((sl["box"][1] + 3) * k), diff.width, round((sl["box"][3] - 3) * k))).getbbox() is None, i
    y = slot["y"]
    box = diff.crop((0, round((y - 4) * k), diff.width, round((y + slot["full"]) * k))).getbbox()
    assert box[0] >= platinum.LANE_R * k and box[2] <= (core.COL_R + 4) * k      # 左页边空着；不过分栏线
    assert (box[1] / k - 4) >= -1.0 and (box[3] / k - 4) <= slot["bar"][3] - y + 5.8   # 不碰上一行、不压到维度条的字
    band = tuple(round(v * k) for v in (core.LANE[1] - 4, y, core.COL_R + 8, slot["bar"][3] - 4))
    changed = diff.crop(band).convert("L").point(lambda v: 255 if v else 0).histogram()[255]
    cover = changed / ((band[2] - band[0]) * (band[3] - band[1]))
    assert cover <= OWN_SHARE["cover"], cover                              # 没有整条的面
    sb, sa = _row_share(s, d, 1), _row_share(a, d, 1)
    hero = _d4(tid)["hero"]
    assert sb >= OWN_SHARE["min"] and sb >= OWN_SHARE["over_a"] * sa and sb <= OWN_SHARE["under_hero"] * hero, (sa, sb, hero)


# 291 px 宽（Discord 桌面端的缩略图）里和没有称号的同一张卡比，灰度差 ≥ metric.THRESHOLD 的像素数。rank = 名次栏，
# bar = 评分条那一道；B 两处都要读得出，A 只有评分条（名次栏 / 左页边里要么读得出要么不出现：现在是不出现）
READS_291 = {"rank": 40, "bar": 120}


@pytest.mark.parametrize("tid", DIAMOND)
def test_own_row_reads_at_291_or_is_absent(tid):
    """6b：A 在左页边的小记号（峡谷之星的小旗、远古之怒的小补子、更早灵魂羁绊的绳圈）盲测里「挤在卡左缘、认不出、像被
    裁掉」——去掉了：A 和 B 在名次数字墨迹左边（左页边）都一个像素不画。291 px 宽里：B 的名次牌和评分条两处都读得出
    （和没有称号的行不一样）；A 只有评分条读得出，名次栏里没有东西。"""
    fames = [None, tid, None, None, None]
    d, a = shot(None, fames=[None] * 5), shot(None, fames=fames)
    with own_row("B"):
        b = shot(None, fames=fames)
    slot, kk = a["cv"].row_slots[1], 291 / 550
    y = slot["y"]
    small = lambda s: Image.open(io.BytesIO(s["png"])).convert("L").resize((291, round(s["info"]["h"] * kk)), Image.LANCZOS)   # noqa: E731
    D = small(d)
    reg = {"rank": (core.LANE[1] - 5, y, core.STRIP[0] - 1, y + 34), "bar": (core.STRIP[0] + 1, y + slot["q"]["y_seam"] - 5,
                                                                             core.COL_R + 2, y + slot["q"]["y_seam"] + 5.5)}
    got = {}
    for name, s in (("A", a), ("B", b)):
        x = ImageChops.difference(small(s), D).point(lambda v: 255 if v >= metric.THRESHOLD else 0)
        got[name] = {r: x.crop(tuple(round(v * kk) for v in bx)).histogram()[255] for r, bx in reg.items()}
        k = s["cv"].k
        lane = (0, round((y - 3) * k), round(platinum.LANE_R * k), round((y + slot["full"]) * k))
        assert ImageChops.difference(canvas_rgb(s).crop(lane), canvas_rgb(d).crop(lane)).getbbox() is None, name
    assert got["B"]["rank"] >= READS_291["rank"] and got["B"]["bar"] >= READS_291["bar"], got
    assert got["A"]["rank"] == 0 and got["A"]["bar"] >= READS_291["bar"], got


@pytest.mark.parametrize("lose", [False, True])
def test_own_row_b_contrast(lose):
    """行模块里的对比度。两个深色的称号没有垫在字底下的面了（字照旧在卡的底色上）；峡谷之星的织标压暗了一档（灰度约
    187，主角行的是 232）：上面的名字 / 英雄行 ≥ 7 : 1，「我」的名字 ≥ 4.5 : 1。名次数字不换色（和别的行一样的 text2），
    它底下的名次牌：吊牌 / 补子比卡底深——数字在上面的对比不低于默认行的名次数字对卡底的对比；小旗 ≥ 4.5。
    图形（绳的两股、鳞、软尺）对卡底 ≥ 3。"""
    S = charts.S
    text2 = charts._rgb(S["text2"])[:3]
    ivory = hf_couture.own_ivory(NAVY, lose)
    tint = {n: charts._rgb(hf_couture.LABEL_TINT[n])[:3] for n in hf_couture.LABEL_TINT}
    assert all(contrast(tint[n], ivory) >= 7.0 for n in ("text", "text2", "muted")) and contrast(tint["gwen_hi"], ivory) >= 4.5
    assert 175 <= core.grey(ivory) <= 195 and core.grey(hf_couture.IVORY[lose]) - core.grey(ivory) >= 35
    assert hf_couture.rank_ink() == text2 and contrast(text2, RS.cloth_colors("hf_couture", lose)["band"]) >= 4.5     # 小旗上的名次
    tok = RS.tokens("hf_couture", lose)
    assert contrast(RS._mix(NAVY, tok["ink"], .8), NAVY) >= 3.0                                     # 软尺（在卡的底上，配色同行装饰）
    plain = contrast(text2, NAVY)
    assert contrast(text2, hf_twin_souls.own_face(NAVY, lose)) >= plain                             # 吊牌里的名次
    cols = hf_twin_souls._cols(None, lose)
    assert all(contrast(ply, NAVY) >= 3.0 and contrast(ply, hf_twin_souls.own_face(NAVY, lose)) >= 3.0 for ply in (cols["a"], cols["b"]))
    tok = RS.tokens("hf_dragon_robe", lose)
    assert contrast(text2, hf_dragon_robe.own_field(tok)) >= plain                                  # 小补子里的名次
    assert contrast(hf_dragon_robe.bar_colors(tok, lose)["body"], NAVY) >= 3.0


def _own_b_clearance(tid, canvas=None, row: int = 1, **kw) -> dict:
    fames = [canvas, None, None, None, None]
    fames[row] = tid
    with own_row("B"):
        return _clearance(canvas, fames=fames, **kw)


@pytest.mark.parametrize("tid", DIAMOND)
def test_own_row_b_keeps_one_unit_from_text(tid):
    assert _own_b_clearance(tid) == {0: 0, .5: 0, 1.0: 0}
    assert _own_b_clearance(tid, **DESC_KW) == {0: 0, .5: 0, 1.0: 0}       # 降部最多的英文名和短评


def _ink_rows(im, box_u: tuple, k: float, ground: tuple) -> tuple | None:
    """box（u）里不是底色的像素的包围盒（u）；没有 → None。"""
    px = tuple(round(v * k) for v in box_u)
    bb = ImageChops.difference(im.crop(px), Image.new("RGB", (px[2] - px[0], px[3] - px[1]), ground)).getbbox()
    return None if bb is None else ((px[0] + bb[0]) / k, (px[1] + bb[1]) / k, (px[0] + bb[2]) / k, (px[1] + bb[3]) / k)


def _tag_room(tid, cv, slot) -> dict:
    """名次牌里数字能用的那一块（u）：牌的左右缘、上沿，和牌里数字下面的那样东西（旗的燕尾口 / 牌脚的绳 / 立水）的上沿。"""
    y = slot["y"]
    if tid == "hf_couture":
        g = hf_couture._tab_geo(cv, slot)
        return {"x0": g["x0"], "x1": g["x1"], "top": g["yt"], "floor": g["yb"] - g["notch"]}
    if tid == "hf_twin_souls":
        x0, yt, x1, yb = hf_twin_souls._tag_box(slot)
        cy, w, _inset = hf_twin_souls.OWN["tie"]
        return {"x0": x0, "x1": x1, "top": yt, "floor": min(y + cy, yb - w / 2 - 1.6) - w / 2}
    x0, y0, x1, y1 = hf_dragon_robe._badge_box(slot)
    return {"x0": x0, "x1": x1, "top": y0, "floor": y1 - hf_dragon_robe.OWN["edge"] - hf_dragon_robe.OWN["water"]}


@pytest.mark.parametrize("tid", DIAMOND)
def test_own_row_b_breathing_room(tid):
    """盲测（BLIND2 §3、6b 的 blind3）说的几处「贴」，量的是持有者在第 2 行、默认卡：
    - 名次数字的墨迹离名次牌的左右缘、上沿、和牌里它下面的那样东西（燕尾口 / 牌脚的绳 / 立水）都 ≥ core.OWN_GAP["rank"]；
    - 名次牌的右缘离身份色条 ≥ 2u，上沿不高出行顶 1u（不伸向上一行）；
    - 评分条离这一行信息带里的字（名次数字、名字、评分、短评）≥ 1.67u（不带降部的字；带降部的英文仍守 ≥ 1u，在
      test_own_row_b_keeps_one_unit_from_text 里）。"""
    fames = [None, tid, None, None, None]
    with own_row("B"):
        s = shot(None, fames=fames)
    cv, k = s["cv"], s["cv"].k
    slot = cv.row_slots[1]
    y, room, gap = slot["y"], _tag_room(tid, cv, slot), core.OWN_GAP["rank"]
    px = tuple(round(v * k) for v in (room["x0"], room["top"], room["x1"], y + 31))
    bb = core.exact(canvas_rgb(s).crop(px), charts._rgb(charts.S["text2"])[:3]).getbbox()
    ink = ((px[0] + bb[0]) / k, (px[1] + bb[1]) / k, (px[0] + bb[2]) / k, (px[1] + bb[3]) / k)
    assert ink[0] - room["x0"] >= gap and room["x1"] - ink[2] >= gap, (ink, room)
    assert ink[1] - room["top"] >= gap and room["floor"] - ink[3] >= gap, (ink, room)
    assert core.STRIP[0] - room["x1"] >= 2.0 and room["x0"] >= platinum.LANE_R and room["top"] >= y - 1.0
    band = lambda c: (0, c.row_slots[1]["y"] - 2, core.DIV_X, c.row_slots[1]["bar"][3] - 1.0)    # noqa: E731（信息带：评分条以上）
    with own_row("B"):
        assert _clearance(None, us=(gap,), within=band, fames=fames) == {gap: 0}


# 峡谷之星行模块的织标：名字最宽的几种（TEST6 P1：原来只量了默认名字，16 个宽字符 + tag 时织标离胶囊只有 0.5u）
WIDE_NAMES = {"default": {}, "long_en": {"names": LONG, "lang": "en"}, "long_zh": {"names": LONG},
              "id16": {"names": ["QQQQQQQQgggggggg#12345"] * 5}, "id16_en": {"names": ["QQQQQQQQgggggggg#12345"] * 5, "lang": "en"},
              "full_width": {"names": ["ＡＢＣＤＥＦＧＨＩＪＫＬ", "我是一个很长很长的全角名字啊啊啊", "ＷＷＷＷＷＷＷＷＷＷＷＷ", "测试测试测试测试测试测试", "全角全角全角全角全角"]}}
LABEL_GAP = {"cap": 2.0, "tape": 2.5, "tab": 2.0, "ink": 1.0, "share": .45}


@pytest.mark.parametrize("names", list(WIDE_NAMES))
def test_couture_label_keeps_its_gaps_for_the_widest_names(names):
    """峡谷之星的行模块（B）里那枚织标，对默认名字、最长的英文名（中 / 英界面）、16 字符 ID + 5 位 tag（中 / 英界面）、
    全角名，带短评和不带短评（两层行）都量：右缘离胶囊的框 ≥ 2u；下沿离软尺的上沿 ≥ 2.5u（没有短评的两层行原来只有
    1.9u）、带短评时离短评最高的升部 ≥ 1u；左缘离小旗 ≥ 2u（旗和标之间隔着身份色条，色条在卡的底色上）；名字 / 英雄
    两层的墨迹整个在织标里面（右边 ≥ 1u）；织标不超过信息带的 45 %。"""
    kw = WIDE_NAMES[names]
    for cm in (True, False):
        with own_row("B"):
            s = shot(None, fames=[None, "hf_couture", None, None, None], comments=cm, **kw)
        cv = s["cv"]
        slot = cv.row_slots[1]
        q, y = slot["q"], slot["y"]
        x0, _yt, x1, yb = hf_couture.label_box(cv, slot)
        cap = next(b for b in cv.cap_boxes if y <= (b[1] + b[3]) / 2 <= y + q["row"])
        h, _k, dy = hf_couture.OWN["tape"]
        assert cap[0] - x1 >= LABEL_GAP["cap"], (names, cm, x1, cap)
        assert slot["bar"][3] + dy - h - yb >= LABEL_GAP["tape"], (names, cm, yb, slot["bar"])
        assert x0 - hf_couture.OWN["tab"][1] >= LABEL_GAP["tab"] and x0 >= core.STRIP[1] + 1.0 and x0 <= q["name_x"] - 2.0
        assert x1 - x0 <= LABEL_GAP["share"] * (core.BAND["x1"] - core.BAND["x0"]), (names, cm, x0, x1)
        if cm:
            assert yb <= y + q["y_cm"] - 6.17 - 1.0                          # 下沿离短评最高的升部 ≥ 1u
        k = cv.k                                                             # 名字 / 英雄两层的深色字整个在织标里
        dark = charts._rgb(hf_couture.LABEL_TINT["text"])[:3]
        row = tuple(round(v * k) for v in (q["name_x"] - 1, y, core.COL_R, y + q["y2"] + 9))
        bb = core.exact(canvas_rgb(s).crop(row), dark).getbbox()
        assert bb and x1 - (row[0] + bb[2]) / k >= LABEL_GAP["ink"], (names, cm, x1, (row[0] + bb[2]) / k)


@pytest.mark.parametrize("tid", DIAMOND)
def test_own_row_b_rank_keeps_the_row_colour(tid):
    """盲测：第 5 轮行模块里名次数字变成了白色，和别的行、和八维图图例对不上。名次数字的颜色不换（不是第一名的行都是
    text2；对比度不够时给它垫底——旗 / 补子 / 垫板），紧挨着它右边的身份色条原样留着（和默认卡上同一个位置、同一个颜色、
    同样多的像素）。"""
    fames = [None, tid, None, None, None]
    d = shot(None, fames=[None] * 5)
    with own_row("B"):
        s = shot(None, fames=fames)
    cv, k = s["cv"], s["cv"].k
    slot = cv.row_slots[1]
    y = slot["y"]
    text2 = charts._rgb(charts.S["text2"])[:3]
    ident = charts._rgb(charts.S[slot["row"]["color"]])[:3]

    def count(im, box, color):
        px = tuple(round(v * k) for v in box)
        return core.exact(im.crop(px), color).histogram()[255]
    digit = (core.BAND["x0"] - 1, y + 2, core.STRIP[0] - 1, y + 30)
    S_, D_ = canvas_rgb(s), canvas_rgb(d)
    assert count(S_, digit, text2) >= .5 * count(D_, digit, text2) > 200, tid         # 数字的墨迹还是 text2（实心的那部分）
    strip = (core.STRIP[0], y + 1, core.STRIP[1], y + slot["q"]["y2"] + 8)
    n = count(D_, strip, ident)
    assert n >= 3 * 25 * k * k * .8 and count(S_, strip, ident) == n, tid
    assert core.STRIP[0] - (core.RANK_CX + 7) <= 3.0                        # 色条离数字的墨迹不到 3u：一眼是同一个人的记号


@pytest.mark.slow
@pytest.mark.parametrize("tid", DIAMOND)
@pytest.mark.parametrize("state", ["lose", "base", "long", "desc_base", "row5", "plat", "canvas", "aram_long"])
def test_own_row_b_keeps_one_unit_from_text_every_state(tid, state):
    other = next(t for t in DIAMOND if t != tid)
    kw = {"lose": {"rep": "lose"}, "base": {"comments": False}, "long": {"names": LONG, "lang": "en"},
          "desc_base": dict(DESC_KW, comments=False), "row5": {"row": 4}, "plat": {"canvas": PLAT[DIAMOND.index(tid) % 2], "row": 2},
          "canvas": {"canvas": other}, "aram_long": {"rep": "aram", "lang": "en", "names": LONG}}[state]
    assert _own_b_clearance(tid, **kw) == {0: 0, .5: 0, 1.0: 0}


def _own_b_under(canvas, tid, row: int) -> None:
    """canvas 这张画布（None = 默认卡）上，第 row 行（0 起）的持有者用行模块：画成了（没有走退路）、不加高，并且除了这一行
    的信息带以外，和「这一行没有称号」的同一张卡没有不同——画布主人的构造、左页边一个像素不碰（行模块整个在页边右边）。"""
    fames = [canvas, None, None, None, None]
    fames[row] = tid
    plain = shot(canvas, fames=[canvas, None, None, None, None])
    with own_row("B"):
        s = shot(canvas, fames=fames, cache=False)
    cv, k = s["cv"], s["cv"].k
    slot = cv.row_slots[row]
    assert slot["deco"]["variant"] == "B" and s["info"]["h"] == plain["info"]["h"], (canvas, tid, row)
    assert slot["deco"]["mode"] == ("nolane" if canvas in PLAT else "full")
    x0, yt, x1, yb = core.band_box(cv, slot)
    diff = ImageChops.difference(canvas_rgb(s), canvas_rgb(plain))
    left = platinum.LANE_R + .5                                            # 6b 起行模块在左页边里什么都不画（页边空不空都一样）
    keep = (round(left * k), round((yt - 1) * k), round((x1 + 2.5) * k), round((slot["bar"][3] + 5.9) * k))
    diff.paste((0, 0, 0), keep)
    assert "tail" not in slot                                              # 引线（6 轮）去掉了
    for bx in cv.cap_boxes:                                                # 胶囊（带外辉）不在这条的范围里
        diff.paste((0, 0, 0), (round((bx[0] - 8) * k), round((bx[1] - 3) * k), round((bx[2] + 8) * k), round((bx[3] + 3) * k)))
    assert diff.getbbox() is None, (canvas, tid, row, [v / k for v in diff.getbbox()])


@pytest.mark.parametrize("canvas", (None,) + FIVE)
def test_own_row_b_does_not_touch_the_canvas_owner(canvas):
    """行模块在五张画布和默认卡上都不碰画布主人的构造（每张画布量一个称号、一行；全部组合在慢测试里）。"""
    i = ((None,) + FIVE).index(canvas)
    tid = next(t for t in DIAMOND[i % len(DIAMOND):] + DIAMOND if t != canvas)
    _own_b_under(canvas, tid, 1 + i % 4)


@pytest.mark.slow
@pytest.mark.parametrize("canvas", (None,) + FIVE)
@pytest.mark.parametrize("row", [1, 2, 3, 4])
def test_own_row_b_under_every_canvas_every_row(canvas, row):
    for tid in DIAMOND:
        if tid != canvas:                                                  # 同一个称号：那是搭档 / 同称号的状态，主人的构造本来就会变
            _own_b_under(canvas, tid, row)


def test_own_row_b_same_title_as_the_canvas():
    """画布主人和下面一行是同一个称号（灵魂羁绊 = 搭档）：行模块照画，绳从平结那里起。"""
    with own_row("B"):
        for tid in DIAMOND:
            s = shot(tid, fames=[tid, tid, None, None, None])
            slot = s["cv"].row_slots[1]
            assert slot["deco"]["variant"] == "B" and s["info"].get("diamond_state") in RD.CANVAS[tid].states
            assert slot["deco"]["mode"] == ("nolane" if tid == "hf_twin_souls" else "full")
    assert _own_b_clearance("hf_twin_souls", canvas="hf_twin_souls") == {0: 0, .5: 0, 1.0: 0}


def test_own_row_b_goes_quiet_when_crowded():
    """≥ 3 行带装饰：A 和 B 都降成同一个安静版（逐字节相同）。"""
    fames = [None, "hf_couture", "hf_twin_souls", "hf_dragon_robe", None]
    a = shot(None, fames=fames)
    with own_row("B"):
        b = shot(None, fames=fames)
    assert a["png"] == b["png"] and all(sl["deco"]["mode"] == "quiet" for sl in b["cv"].row_slots[1:4])
    assert all(sl["deco"]["variant"] == "A" for sl in b["cv"].row_slots[1:4])


@pytest.mark.parametrize("tid", DIAMOND)
@pytest.mark.parametrize("part", ["under", "deco"])
def test_own_row_b_failure_leaves_no_residue(tid, part, monkeypatch):
    """行模块画完再出错（面 / 名次组合和评分条）：这一行和从来没排过行装饰一样——名次数字、默认的评分条、字的颜色都回到
    默认版式，逐字节相同。"""
    fames = [None, tid, None, None, None]
    with monkeypatch.context() as m:
        m.setattr(RD, "row_plan", lambda rows: {})
        ref = shot(None, fames=fames, cache=False)
    spec = RD.CANVAS[tid]
    bad = dataclasses.replace(spec.own, **{part: _late(getattr(spec.own, part))})
    with monkeypatch.context() as m, own_row("B"):
        m.setitem(RD.CANVAS, tid, dataclasses.replace(spec, own=bad))
        s = shot(None, fames=fames, cache=False)
    assert s["png"] == ref["png"]
    assert "deco" not in s["cv"].row_slots[1] and not getattr(s["cv"], "row_fx", None)


@pytest.mark.parametrize("variant", ["A", "B"])
def test_row_motion_starts_on_the_settled_card_under_a_canvas(variant):
    """行内小动效的每一帧只动它自己的小组合：进度 0 的那一帧和落定的卡逐像素相同——在别人的钻石画布上也是（外框是画完
    各行以后才画的，动效那一块不能把外框盖掉）；动起来以后改到的范围在左页边右边、不出小件的右缘、不碰外框。"""
    with own_row(variant):
        for canvas, tid in ((None, DIAMOND[0]), (DIAMOND[0], DIAMOND[1]), (DIAMOND[1], DIAMOND[2]), (DIAMOND[2], DIAMOND[0])):
            s = shot(canvas, fames=[canvas, tid, None, None, None])
            cv = s["cv"]
            base = cv.img.convert("RGB").resize((round(cv.w * 3), round(cv.img.height / cv.k * 3)), Image.LANCZOS)
            assert len(cv.sig.rows) == 1, (canvas, tid)
            for p, moved in ((0.0, False), (.25, True)):
                f = base.copy()
                for (x, y), im in cv.sig.patches("r", p, 3, cv.sig.rows[0]):
                    f.paste(im, (x, y))
                box = ImageChops.difference(f, base).getbbox()
                assert bool(box) is moved, (canvas, tid, p, box)
                if box:                                                # A 动的是评分条起头那一截（在名字栏底下），B 动的是名次牌
                    right = core.NAME_X + 16 + 5 if variant == "A" else 36
                    assert box[0] >= platinum.LANE_R * 3 and box[2] <= right * 3, (canvas, tid, box)


# ---------------------------------------------------------------- D4 遮罩灰度结构量
def _d4(tid, rep="win", **kw):
    s = shot(tid, rep, **kw)
    d = shot(None, rep, **{k: v for k, v in kw.items() if k in ("comments", "lang", "names")})
    return metric.of_canvas(canvas_rgb(s), s["cv"], canvas_rgb(d), d["cv"])


@pytest.mark.parametrize("tid", DIAMOND)
def test_structure_metric_diamond(tid):
    m = _d4(tid)
    assert m["share"] >= metric.NEED["share"], m
    assert m["hero_ratio"] >= metric.NEED["hero"], m


@pytest.mark.slow
@pytest.mark.parametrize("tid", DIAMOND)
@pytest.mark.parametrize("state", ["lose", "base", "long", "en", "not_alone"])
def test_structure_metric_every_state(tid, state):
    kw = {"lose": {"rep": "lose"}, "base": {"comments": False}, "long": {"names": LONG, "lang": "en"}, "en": {"lang": "en"},
          "not_alone": {"fames": [tid, tid, "hf_red_thread", None, None]}}[state]
    m = _d4(tid, **kw)
    assert m["share"] >= metric.NEED["share"] and m["hero_ratio"] >= metric.NEED["hero"], m


PLAT_SHARE = (1.0, 3.0)    # 铂金左页边那一条的遮罩灰度占比（%）：第 3 轮是 0.06 / 0.61（盲测里看不见），上限是 PM 定的 3 %


def test_structure_metric_platinum_families_separable():
    """铂金的两个家族：遮住页眉和胶囊之后，各自和默认卡分得开、彼此也分得开（差异像素落在左页边）；胜负都量。"""
    for rep in ("win", "lose"):
        d, a, b = shot(None, rep), shot("hf_red_thread", rep), shot("hf_lighthouse", rep)
        ma = metric.of_canvas(canvas_rgb(a), a["cv"], canvas_rgb(d), d["cv"])
        mb = metric.of_canvas(canvas_rgb(b), b["cv"], canvas_rgb(d), d["cv"])
        mab = metric.of_canvas(canvas_rgb(a), a["cv"], canvas_rgb(b), b["cv"])
        assert PLAT_SHARE[0] <= ma["share"] <= PLAT_SHARE[1] and PLAT_SHARE[0] <= mb["share"] <= PLAT_SHARE[1], (ma, mb)
        assert mab["share"] >= .8, mab
        for m in (ma, mb):
            box = m["mask"].getbbox()
            assert box[2] <= 20 * metric.WIDTH / 550                      # 都在左页边（x < 20u）
        if rep == "win":
            assert max(ma["share"], mb["share"]) < 3.0 < min(_d4(t)["share"] for t in DIAMOND)      # 铂金远在钻石的门槛之下


@pytest.mark.parametrize("tid", PLAT)
@pytest.mark.parametrize("rep", ["win", "lose"])
def test_platinum_strip_reads_by_value(tid, rep):
    """左页边那一条靠明度读得出（盲测：三个人在 570 px 的遮罩灰度图里都没看出第 3 轮的绗缝带）：缩到 570 px、转灰度，
    它那几列的平均灰度比卡底亮 ≥ 30 级、连着 ≥ 5 列；缩到 291 px 仍有 ≥ 2 列亮 ≥ 24 级。并且守着 PM 给它的框：
    宽 6–10u、整条在左页边（右缘 ≤ platinum.LANE_R）、不加卡高、带子自己有明暗（不是一块平涂）。"""
    s, d = shot(tid, rep), shot(None, rep)
    assert s["info"]["h"] == d["info"]["h"]
    x0, y0, x1, y1 = s["cv"].plat["strip"]
    assert 6.0 <= x1 - x0 <= 10.0 and x1 <= platinum.LANE_R and x0 >= RS.METAL["w"]
    im = Image.open(io.BytesIO(s["png"])).convert("RGB")
    ground = round(core.grey(NAVY))
    for width, need, cols in ((570, 30, 5), (291, 24, 2)):
        g = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS).convert("L")
        k = width / 550
        band = g.crop((0, round((y0 + 20) * k), round(20 * k), round((y1 - 20) * k)))
        means = [sum(band.crop((x, 0, x + 1, band.height)).tobytes()) / band.height for x in range(round(4 * k), band.width)]
        run = best = 0
        for m in means:
            run = run + 1 if m - ground >= need else 0
            best = max(best, run)
        assert best >= cols, (width, [round(m - ground) for m in means])
    strip = im.crop((round((x0 + .5) * 3), round((y0 + 30) * 3), round((x1 - .5) * 3), round((y0 + 130) * 3))).convert("L")
    lo, hi = strip.getextrema()
    assert hi - lo >= 90                                                   # 带子里有明有暗（线迹 / 缝线 / 钉），不是一块平涂


def test_platinum_strips_are_two_different_things():
    """同是左页边的一条，两个家族形态不同：誓约是一条窄缎带、一道平针、主人那一行一道打结针；烽火是更宽的绗缝带。
    誓约的线不碰任何一行的字和评分条：打结针整枚在左页边里，离主人那一行的名次数字 ≥ 4u。"""
    a, b = shot("hf_red_thread")["cv"], shot("hf_lighthouse")["cv"]
    wa, wb = (c.plat["strip"][2] - c.plat["strip"][0] for c in (a, b))
    assert wb - wa >= 1.5
    tx0, ty0, tx1, ty1 = a.plat["tack"]
    own = a.row_slots[0]
    assert a.plat["owner"] is own["row"] and own["y"] < ty0 and ty1 < own["y"] + own["q"]["y_seam"] - 6      # 在主人那一行，离评分条远
    assert tx1 <= platinum.LANE_R and tx1 <= own["rank_cx"] - 4 - 6       # 名次数字（15u 字，半宽 ≈ 4u）左边再留 ≥ 6u
    assert a.plat["strip"][3] > a.row_slots[-1]["box"][3]                  # 缎带是整卡高的一条边（不是只到第一行的挂件）


def _hsl_sat(c: tuple) -> float:
    return (max(c) - min(c)) / max(1, max(c) + min(c))


def test_quilt_strip_is_calm():
    """REVIEW5：烽火的绗缝带太艳（带身饱和度 .77）、白钉每 7u 一颗、两道亮虚线——291 px 里是青色条上一串白点，读成灯带 /
    胶片齿孔。第 6 轮：钉不用 ink（用包边的颜色：比带身深的一颗扣），带身明度不动（灰度 85–100）、饱和度 ≤ .46，包边上
    的明线只留一道；带子的格子那一幅里没有比带身亮 40 级以上的像素（亮点没有了）。"""
    assert len(platinum.QUILT["seam"]) == 1
    for rep in ("win", "lose"):
        lose = rep == "lose"
        tok = RS.tokens("hf_lighthouse", lose)
        c = platinum.quilt_colors(tok, lose)
        assert c["stud"] != tok["ink"] and core.grey(c["stud"]) < core.grey(c["mid"]) - 15, c
        assert 85 <= core.grey(c["mid"]) <= 100 and _hsl_sat(c["mid"]) <= .46, (c["mid"], _hsl_sat(c["mid"]))
        assert _hsl_sat(c["bind"]) <= .52 and _hsl_sat(c["thread"]) <= .34
        s = shot("hf_lighthouse", rep)
        x0, y0, x1, y1 = s["cv"].plat["strip"]
        im = Image.open(io.BytesIO(s["png"])).convert("L")
        field = im.crop((round((x0 + .5) * 3), round((y0 + 60) * 3), round((x1 - platinum.QUILT["bind"] - .5) * 3), round((y1 - 30) * 3)))
        assert field.getextrema()[1] <= core.grey(c["mid"]) + 40, field.getextrema()
    assert platinum.calm((16, 122, 122), .45) != (16, 122, 122) and platinum.calm((72, 111, 111), .45) == (72, 111, 111)


def test_ribbon_end_tack_gives_way_to_the_owner_tack(monkeypatch):
    """REVIEW5：誓约的主人在第 1 行时，带头那道小打结针和主人行的宽打结针只隔 17u，原大看是两道乱线。规则：主人行的
    打结针离端头的打结针不到 RIBBON["near"]（20u）→ 端头那一道不画。把这条规则关掉（near = 0）才会画出两头两道。"""
    s = shot("hf_red_thread")
    pl = s["cv"].plat
    ty = (pl["tack"][1] + pl["tack"][3]) / 2
    top = pl["strip"][1] + 2.6
    assert abs(top - ty) < platinum.RIBBON["near"] == 20.0
    assert len(pl["ends"]) == 1 and all(abs(e - ty) >= platinum.RIBBON["near"] for e in pl["ends"])
    monkeypatch.setitem(platinum.RIBBON, "near", 0.0)
    old = shot("hf_red_thread", cache=False)
    assert len(old["cv"].plat["ends"]) == 2
    k = s["cv"].k
    box = ImageChops.difference(canvas_rgb(s), canvas_rgb(old)).getbbox()
    assert box and box[1] >= (top - 3) * k and box[3] <= (top + 4) * k and box[2] <= platinum.LANE_R * k      # 只差带头那一道


# ---------------------------------------------------------------- 装饰离字 ≥ 1u、零压字
def _clearance(tid, us: tuple = (0, .5, 1.0), within=None, **kw) -> dict:
    """装饰的像素（正常出图 ≠ 只留字底下的面的那一遍）和别人的字（照着每一次写字再画一遍的遮罩）之间的距离。
    返回 {距离(u): 进到这个距离以内的装饰像素数}。称号自己的字（名次组合、称号名牌）不算别人的字。
    us = 量哪几个距离；within(cv) → (x0, y0, x1, y1) u：只量落在这个框里的字。"""
    mirror: dict = {}
    draw0 = charts._Type.draw
    init0 = charts._Cv.__init__

    def draw(self, d, x, y, s, u, fill, *a, **k):
        w = draw0(self, d, x, y, s, u, fill, *a, **k)
        m = mirror.get("d")
        if m is not None and d is not m and not core.OWN.get() and getattr(d, "im", None) is not None and d.im.size == m.im.size:
            draw0(self, m, x, y, s, u, 255, *a, **k)
        return w

    def init(self, *a, **k):
        init0(self, *a, **k)
        if self.img.width > 3000:                                         # 整卡的画布（雷达小画布不算）：每建一张就换一张新的遮罩
            mirror["im"] = Image.new("L", self.img.size, 0)
            mirror["d"] = ImageDraw.Draw(mirror["im"])
    charts._Type.draw, charts._Cv.__init__ = draw, init
    try:
        a = shot(tid, cache=False, **kw)
        text = mirror["im"]
    finally:
        charts._Type.draw, charts._Cv.__init__ = draw0, init0
    b = shot(tid, probe="bare", cache=False, **kw)
    A, B = canvas_rgb(a), canvas_rgb(b)
    assert A.size == B.size
    orn = ImageChops.difference(A, B).convert("L").point(lambda v: 255 if v > 2 else 0)
    T = text.crop((0, 0) + A.size).point(lambda v: 255 if v > 40 else 0)
    k = round(a["cv"].k)
    if within is not None:
        only = Image.new("L", T.size, 0)
        only.paste(255, tuple(round(v * k) for v in within(a["cv"])))
        T = ImageChops.multiply(T, only)
    assert orn.getbbox() and T.getbbox()
    def grown(u):                                                         # 字的遮罩往外长 u（方形；BoxBlur 后非零 = 邻域里有字）
        return T.filter(ImageFilter.BoxBlur(round(u * k))).point(lambda v: 255 if v else 0) if u else T
    return {u: ImageChops.multiply(orn, grown(u)).histogram()[255] for u in us}


@pytest.mark.parametrize("tid", FIVE)
def test_ornaments_keep_one_unit_from_text(tid):
    assert _clearance(tid) == {0: 0, .5: 0, 1.0: 0}


DESC_KW = {"lang": "en", "comment": DESC_CM, "names": [DESCENDERS[0], "gjpqy", "yyyyy", "pqpqpq", "jjjggg"]}


@pytest.mark.parametrize("tid", DIAMOND)
def test_ornaments_keep_one_unit_from_descenders(tid):
    """夹具自带的名字和短评都没有降部：换成降部最多的再量一遍（TEST3 缺陷 2：英文短评的降部离软尺 0.67u）。"""
    assert _clearance(tid, **DESC_KW) == {0: 0, .5: 0, 1.0: 0}


@pytest.mark.parametrize("tid", DIAMOND)
def test_row_decoration_keeps_one_unit_from_descenders(tid):
    """行装饰（变体 A）的评分条离自己那一行短评的降部 ≥ 1u：大乱斗的英文短评里有带降部的（第 5 轮量出来 0.83u）。"""
    assert _clearance(None, fames=[None, tid, None, None, None], rep="aram", lang="en", names=LONG) == {0: 0, .5: 0, 1.0: 0}


@pytest.mark.slow
@pytest.mark.parametrize("tid", FIVE)
@pytest.mark.parametrize("state", ["lose", "base", "long", "en", "not_alone", "not_alone_base", "row_only", "desc", "desc_base",
                                   "desc_rows", "aram_long"])
def test_ornaments_keep_one_unit_from_text_every_state(tid, state):
    kw = {"lose": {"rep": "lose"}, "base": {"comments": False}, "long": {"names": LONG, "lang": "en"}, "en": {"lang": "en"},
          "desc": dict(DESC_KW, rep="lose"), "desc_base": dict(DESC_KW, comments=False),
          "desc_rows": dict(DESC_KW, fames=[None, tid, "hf_dragon_robe", "hf_couture", "hf_twin_souls"]),
          "aram_long": {"rep": "aram", "lang": "en", "names": LONG},
          "not_alone": {"fames": [tid, tid, "hf_twin_souls", "hf_couture", "hf_dragon_robe"]},
          "not_alone_base": {"fames": [tid, None, tid, None, None], "comments": False},
          "row_only": {"fames": [None, tid, "hf_dragon_robe", "hf_couture", "hf_twin_souls"]}}[state]
    assert _clearance(tid, **kw) == {0: 0, .5: 0, 1.0: 0}


# ---------------------------------------------------------------- 字离字（主角行的名字大一号以后）
INK_LIM = 5.0              # 只量到这么远（u）


def _row_texts(tid, row: int = 0, **kw) -> tuple:
    """(这张卡, 第 row 行的槽位, 这一行左栏里每一次写字的墨迹 [{"s", "u", "x", "y"（相对行顶）, "m"（L 遮罩）, "box"}])。
    墨迹是照着每一次写字在一张空图上重画出来的（画布分辨率），所以量的是字对字，和底下有什么装饰无关。"""
    rec = []
    draw0 = charts._Type.draw

    def draw(self, d, x, y, s, u, fill, *a, **k):
        w = draw0(self, d, x, y, s, u, fill, *a, **k)
        if getattr(d, "im", None) is not None and d.im.size[0] > 3000 and str(s).strip():
            rec.append((x, y, str(s), u, a, k))
        return w
    card0 = charts._card_wide

    def card(*a, **k):
        rec.clear()                                                       # 卡高到上限时整张卡换成不加高的版式再排一遍：只量发出去的那一遍
        return card0(*a, **k)
    charts._Type.draw, charts._card_wide = draw, card
    try:
        s = shot(tid, cache=False, **kw)
    finally:
        charts._Type.draw, charts._card_wide = draw0, card0
    cv = s["cv"]
    slot, k = cv.row_slots[row], cv.k
    y0, y1 = slot["y"] - 6, slot["y"] + slot["full"] + 6
    size = (round(core.DIV_X * k), round((y1 - y0) * k))
    out = []
    for x, y, t, u, a, kk in rec:
        if not (y0 <= y <= y1 and x < core.DIV_X):
            continue
        m = Image.new("L", size, 0)
        draw0(cv.ty, ImageDraw.Draw(m), x, y - y0, t, u, 255, *a, **kk)
        m = m.point(lambda v: 255 if v > 60 else 0)
        if m.getbbox():
            out.append({"s": t, "u": u, "x": x, "y": round(y - slot["y"], 3), "m": m, "box": m.getbbox()})
    return s, slot, out


def _ink_gap(a: dict, b: dict, k: float) -> float:
    """两次写字的墨迹之间的距离（u；按方形邻域一圈圈长出去量，不大于真实的直线距离；> INK_LIM 记成 INK_LIM）。"""
    lim = round(INK_LIM * k)
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a["box"], b["box"]
    if max(bx0 - ax1, ax0 - bx1) >= lim or max(by0 - ay1, ay0 - by1) >= lim:
        return INK_LIM
    box = (max(0, min(ax0, bx0) - lim), max(0, min(ay0, by0) - lim), max(ax1, bx1) + lim, max(ay1, by1) + lim)
    A, B = a["m"].crop(box), b["m"].crop(box)
    for n in range(lim + 1):
        if ImageChops.multiply(A, B).getbbox():
            return n / k
        A = A.filter(ImageFilter.MaxFilter(3))
    return INK_LIM


def _text_gaps(tid, **kw) -> dict:
    """第一名那一行里字对字的墨迹距离：{"near"（墨迹相距不到 1u 的每一对写字）, "name_champ", "champ_cm"（u）, "name_u"}。"""
    s, slot, items = _row_texts(tid, **kw)
    k, q = s["cv"].k, slot["q"]
    r = math.ceil(k) - 1                                                  # 长出 r 像素后相交 = 相距不到 1u
    near = []
    for i, a in enumerate(items):
        x0, y0, x1, y1 = a["box"]
        box = (max(0, x0 - r - 1), max(0, y0 - r - 1), x1 + r + 1, y1 + r + 1)
        A = None
        for b in items[i + 1:]:
            bx0, by0, bx1, by1 = b["box"]
            if bx0 > box[2] or bx1 < box[0] or by0 > box[3] or by1 < box[1]:
                continue
            if A is None:
                A = a["m"].crop(box).filter(ImageFilter.MaxFilter(2 * r + 1))
            if ImageChops.multiply(A, b["m"].crop(box)).getbbox():
                near.append((a["s"], b["s"]))

    def line(y):
        return next((t for t in items if t["x"] == q["name_x"] and abs(t["y"] - y) < .01), None)
    name, champ, cm = line(q["y1"]), line(q["y2"]), line(q["y_cm"]) if slot["three"] else None
    assert name and champ and name["u"] == slot["name_u"]
    return {"near": near, "name_champ": _ink_gap(name, champ, k), "champ_cm": _ink_gap(champ, cm, k) if cm else None,
            "name_u": slot["name_u"], "state": s["info"].get("diamond_state")}


GAPS: dict = {}


def _gap_case(tid, name, state):
    if (tid, name, state) not in GAPS:                                    # 默认卡的那几张三个称号共用
        kw = {"cm": {"lang": "en", "comment": DESC_CM}, "base": {"lang": "en", "comments": False},
              "lose": {"rep": "lose", "comment": DESC_CM}}[state]
        GAPS[tid, name, state] = _text_gaps(tid, names=[name, None, None, None, None], **kw)
    return GAPS[tid, name, state]


def _assert_text_clear(tid, names, states) -> None:
    md = charts.S["wide"]["md"]
    for state in states:
        got = {n: _gap_case(tid, n, state) for n in names}
        ref = {n: _gap_case(None, n, state) for n in names}
        for n, g in got.items():
            assert not g["near"] and g["name_champ"] >= 1.0, (tid, state, n, g)      # 任意两次写字之间 ≥ 1u（不止名字和英雄行）
        # 和默认卡比：同一批名字里最坏的那一对，主角行不比默认卡差（默认卡上最坏的是降部压在升部正上方的那几个名字）
        for pair in ("name_champ", "champ_cm"):
            if got[names[0]][pair] is None:
                continue
            assert min(g[pair] for g in got.values()) >= min(g[pair] for g in ref.values()) - 1e-6, (tid, state, pair)
        assert any(g["name_u"] == md for g in got.values())               # 量到的确实有放大了的名字


@pytest.mark.parametrize("tid", DIAMOND)
def test_hero_row_text_keeps_clear_of_text(tid):
    """TEST3 B1：主角行的名字大一号（21u）以后，降部不能碰到下面的英雄行——量的是字对字的墨迹（装饰离字另有测试）。
    降部最多的名字 × 有 / 没有短评：任意两次写字之间 ≥ 1u，并且名字到英雄行、英雄行到短评最坏的一对不比默认卡差。"""
    _assert_text_clear(tid, DESCENDERS[:1], ("cm", "base"))


@pytest.mark.slow
@pytest.mark.parametrize("tid", DIAMOND)
def test_hero_row_text_keeps_clear_of_text_every_name(tid):
    """全量：降部多的名字、ç ğ、16 字符 Riot ID + 5 位 tag、全角拉丁字母、中日韩，胜 / 负、有 / 没有短评。"""
    _assert_text_clear(tid, DESCENDERS + EDGE_NAMES, ("cm", "base", "lose"))
    sm, md = charts.S["wide"]["sm"], charts.S["wide"]["md"]
    size = {n: _gap_case(tid, n, "cm")["name_u"] for n in DESCENDERS + EDGE_NAMES}
    assert size["Gumayusi"] == md and size["格温宝宝"] == md and size["一二三四五六七"] == sm           # 放得下才放大
    assert size["Çağlar Öz"] == sm and size["Ångström"] == sm           # 下加符 / 叠上加符的字形出了这一行留的空：不放大
    assert size["QQQQQQQQgggggggg#12345"] == sm
    for kw in ({}, {"comments": False}):                                 # 卡高到上限（不加高的版式）也一样
        with height_limit(tid, lang="en", **kw):
            for n in DESCENDERS[:2] + EDGE_NAMES[:2]:
                g = _text_gaps(tid, names=[n, None, None, None, None], lang="en", comment=DESC_CM if not kw else None, **kw)
                assert not g["near"] and g["name_champ"] >= 1.0, (tid, kw, n, g)


def test_hero_line_spacing_follows_the_name_size():
    """主角行的行距是从字形量出来的数推的，不是凑的：21u 名字最深的降部到 13u 英雄行最高的升部，在最坏的对齐下也 ≥ 1u；
    每个称号的评分条上沿离上一行字的降部 ≥ 1u。"""
    cv = charts._Cv(60, 60)
    wt = charts.REPORT_FONTS["name_weight"]
    md, xs = charts.S["wide"]["md"], charts.S["wide"]["xs"]
    down = max(core.ink_span(cv, n, md, weight=wt)[1] for n in ("gjpqy", "Gumayusi", "ｇｊｐｑｙ"))
    up = max(core.ink_span(cv, c, xs)[0] for c in ("Champ5 · Sup", "阿狸 · 辅助", "Kha'Zix"))
    low = max(core.ink_span(cv, c, xs)[1] for c in ("gjpqy", DESC_CM))
    assert down <= core.HERO_TEXT["down"] and core.ink_span(cv, "格温宝宝", md, weight=wt)[0] <= core.HERO_TEXT["up"]
    assert core.ink_span(cv, "Çağlar", md, weight=wt)[1] > core.HERO_TEXT["down"]
    for three in (True, False):
        assert core.HERO_TEXT["name"][three] - down - up >= 1.0
    for mod, bar_top in ((hf_couture, hf_couture.TAPE["h"]), (hf_twin_souls, hf_twin_souls.ROPE["w"] / 2 + .55), (hf_dragon_robe, hf_dragon_robe.BAR["r"])):
        for key, g in mod.GEO.items():
            last = g["y_cm"] if key == "three" else g["y2"]
            assert g["y2"] - g["y1"] == core.HERO_TEXT["name"][key == "three"]
            assert g["y_seam"] - bar_top - (last + low) >= 1.0, (mod.TID, key)
            if key == "three":
                assert g["y_cm"] - g["y2"] >= 16                         # 英雄行到短评：和默认卡一样


@pytest.mark.parametrize("tid", DIAMOND)
def test_row_marker_gives_way_to_the_platinum_strip(tid):
    """TEST3 缺陷 1：铂金第一名时左页边整卡高是它的家族边带（烽火的绗缝带；第 5 轮起誓约的缎带也是整卡高）——别的行上
    钻石持有者的小组合不再画在页边（原来被布带盖掉一半）。"""
    for plat in PLAT:
        s = shot(None, fames=[plat, tid, None, None, None])
        assert s["cv"].row_slots[1]["deco"]["mode"] == "nolane"
        strip = s["cv"].plat["strip"]
        plain = shot(None, fames=[plat, None, None, None, None])
        k = s["cv"].k
        lane = tuple(round(v * k) for v in (0, s["cv"].row_slots[1]["y"] - 2, strip[2] + 3, s["cv"].row_slots[1]["y"] + 40))
        assert ImageChops.difference(canvas_rgb(s).crop(lane), canvas_rgb(plain).crop(lane)).getbbox() is None


# ---------------------------------------------------------------- 对比度、金色规则
@pytest.mark.parametrize("tid", DIAMOND)
@pytest.mark.parametrize("lose", [False, True])
def test_contrast(tid, lose):
    """字 ≥ 4.5、图形 ≥ 3、主角行的 muted ≥ 6.0（都按实际用的底色算）。"""
    spec = RD.CANVAS[tid]
    base = core.ground_base(spec, lose)
    S = charts.S
    for name in ("text", "text2", "muted", "gold"):
        assert contrast(charts._rgb(S[name]), base) >= (6.0 if name == "muted" else 4.5), (name, base)
    for name in ("p1", "p2", "p3", "p4", "p5", "team_us"):
        assert contrast(charts._rgb(S[name]), base) >= 3.0, (name, base)
    tok = RS.tokens(tid, lose)
    if tid == "hf_couture":
        face, apron = hf_couture.IVORY[lose], hf_couture.APRON[lose]
        for name in ("text", "text2", "muted", "gold"):
            assert contrast(charts._rgb(hf_couture.TINT[name]), face) >= (6.0 if name in ("muted", "gold") else 4.5), name
        assert contrast(tok["enamel"], face) >= 3.0                        # 软尺拉出来的那一段
        assert contrast(charts._rgb(S["muted"]), apron) >= 6.0
        assert contrast(core.GOLD, RS.cloth_colors(tid, lose)["band"]) >= 4.5             # 旗上的名次
        case = charts._rgb(hf_couture.STRIP_CASE["color"])[:3]              # 身份色条压在织标上：垫一圈深色的衬
        assert contrast(case, face) >= 3.0
        for name in ("p1", "p2", "p3", "p4", "p5"):
            assert contrast(charts._rgb(S[name])[:3], case) >= 3.0, name
    else:
        face = (hf_twin_souls.PANEL if tid == "hf_twin_souls" else hf_dragon_robe.PANEL)[lose]
        assert contrast(charts._rgb(S["muted"]), face) >= 6.0 and contrast(core.GOLD, face) >= 4.5
        if tid == "hf_dragon_robe":
            assert contrast(hf_dragon_robe.bar_colors(tok, lose)["body"], face) >= 3.0
            assert contrast(core.GOLD, RS._mix(core.DEEP, tok["enamel"], .5)) >= 4.5      # 补子里的名次
    # D2：主角行里每一种字的对比度 ≥ 同一种字在默认卡（藏青底）上的 0.9 倍——名字栏的面和维度条的面都算
    tint = {n: charts._rgb(hf_couture.TINT[n])[:3] for n in hf_couture.TINT} if tid == "hf_couture" else {}
    for name in ("text", "text2", "muted", "gold", "silver"):
        need = .9 * contrast(charts._rgb(S[name])[:3], NAVY)
        assert contrast(tint.get(name) or charts._rgb(S[name])[:3], face) >= need, (name, need)
        if tid == "hf_couture":
            assert contrast(charts._rgb(S[name])[:3], apron) >= need, (name, need)
    assert core.grey(base) - core.grey(face if tid != "hf_couture" else hf_couture.APRON[lose]) >= metric.THRESHOLD + 2
    assert abs(core.grey(base) - core.grey(NAVY)) >= 2                     # D5：底色的明度和默认卡不同
    # 雷达图例上没轮到的名次数字（正文色压到 legend_dim 成）：对这块底 ≥ 4.5（TEST3：峡谷之星胜场原来 4.42）
    dim = RD.legend_dim(base)
    assert contrast(charts._mix(charts._rgb(S["text"])[:3], dim or .5, base)[:3], base) >= 4.5 and (dim or .5) <= .7
    body = RS._mix(core.DEEP, tok["enamel"], .62)
    assert contrast(tok["ink"], body) >= 4.5                               # 称号名牌
    if tid == "hf_twin_souls":                                             # 绳的两股对底色、对垫板都 ≥ 3
        cols = hf_twin_souls._cols(None, lose)
        for ply in (cols["a"], cols["b"]):
            assert contrast(ply, base) >= 3.0 and contrast(ply, hf_twin_souls.PANEL[lose]) >= 3.0


def test_gold_rule():
    """「本队该维最高」的金色旁边不放会被读成金色的线：远古之怒的评分条条身用浅色；烽火的暖黄只在胶囊的灯窗里一点，负场压灰。"""
    tok = RS.tokens("hf_dragon_robe", False)
    assert core.gold_like(tok["accent"]) and core.delta_e(core.row_colors(tok)["body"], core.GOLD) >= core.GOLD_NEAR["de"] and core.row_colors(tok)["near_gold"]
    for lose in (False, True):                             # 远古之怒的条身：不贴着界线过（第三轮 ΔE 0.154 对 0.15）——色相、色差都离得开
        body = hf_dragon_robe.bar_colors(RS.tokens("hf_dragon_robe", lose), lose)["body"]
        assert not core.gold_like(body) and core.delta_e(body, core.GOLD) >= core.GOLD_NEAR["de"] + .03
        assert abs((core.hue(body) - core.hue(core.GOLD) + 180) % 360 - 180) >= 90
    for tid in ("hf_couture", "hf_twin_souls", "hf_red_thread", "hf_lighthouse"):
        assert not core.gold_like(RS.tokens(tid, False)["accent"]), tid
    for lose in (False, True):                             # 灵魂羁绊绳头的扎线（标评分位置，就在金色维度条上面）：不是玫瑰金了
        wrap = hf_twin_souls._cols(None, lose)["wrap"]
        assert not core.gold_like(wrap) and core.delta_e(wrap, core.GOLD) >= .16
        assert abs((core.hue(wrap) - core.hue(core.GOLD) + 180) % 360 - 180) >= 90
    lamp = platinum.lamp_color(False)
    assert core.gold_like(lamp) and lamp == V._rgb(V.TITLES["hf_lighthouse"].palette[0])
    assert core.delta_e(platinum.lamp_color(True), core.GOLD) > core.delta_e(lamp, core.GOLD)      # 负场离金色更远
    s = shot("hf_lighthouse")
    im, k = canvas_rgb(s), s["cv"].k
    def lamp_px(img):
        return ImageChops.difference(img, Image.new("RGB", img.size, lamp)).convert("L").point(lambda v: 255 if v < 12 else 0)
    # 开关关着时卡上本来就有的暖黄（结果字标）不算：只看基座新画上去的
    near = ImageChops.subtract(lamp_px(im), lamp_px(canvas_rgb(shot("hf_lighthouse", on=False))))
    box = near.getbbox()
    x0, y0, x1, y1 = s["cv"].cap_boxes[0]
    assert box and box[0] >= x0 * k and box[2] <= x1 * k and box[1] >= y0 * k and box[3] <= y1 * k      # 只在主人的胶囊里
    assert near.histogram()[255] <= (6 * k) ** 2                                              # 只是一点
    assert not hasattr(s["cv"], "sig") or s["cv"].sig is None


# ---------------------------------------------------------------- 出完图画布就释放
@pytest.mark.parametrize("tid", DIAMOND)
def test_canvas_is_released_after_render(tid):
    """钻石画布上的瞬间画法是捕获了画布的闭包（互相引用）。线上出完图要拆开：不等循环垃圾回收，整张画布（约 50 MB）
    在 render_card 返回时就释放——否则连着出几张钻石卡，内存要等回收器碰巧跑到才降下来。"""
    seen = []
    framed = charts._framed

    def spy(cv, *a, **k):
        seen.append(weakref.ref(cv))
        return framed(cv, *a, **k)
    gc.collect()
    gc.disable()
    charts._framed = spy
    try:
        with switch(True):
            png = H.render(rep_of("win"), [tid, None, H.OTHER["T3"], None, None], "zh", "", True, "wide", None, dict(H.DIMS))[0]
        assert png and seen and all(r() is None for r in seen)
    finally:
        charts._framed = framed
        gc.enable()


# ---------------------------------------------------------------- 第二轮审稿的两处接缝（REVIEW2 bug 1、bug 2）
def test_hem_reaches_both_frame_edges():
    """bug 1：下摆两侧不留缝——立水那一段在左右两头都贴到外框内沿（内沿往里 0.5u 处已经是下摆的颜色，不是底色）。"""
    s = shot("hf_dragon_robe")
    cv, im = s["cv"], canvas_rgb(s)
    g = hf_dragon_robe._hem_geo(cv, cv.w, s["info"]["h"])
    assert g["x0"] == core.FW and g["x1"] == cv.w - core.FW and not g["low"]
    base = tuple(cv.ground["base"])
    k = im.width / cv.w
    for y in (g["ys"] + 1.5, (g["ys"] + g["yb"]) / 2, g["yb"] - 1.5):
        for x in (g["x0"] + .5, g["x1"] - .5):
            px = im.getpixel((round(x * k), round(y * k)))
            assert sum(abs(a - b) for a, b in zip(px, base)) > 40, (x, y, px)


def test_hem_waves_come_in_groups_and_the_rock_has_no_outline():
    """第三轮审稿 A2：浪头不是等距的一排花边——分 3–5 组，一组里大小不等、互相压着，越靠近山石越密越大；左页边不再有
    一股往上爬的水（每一行的页边照常可用）；山石只用卡上自己的古铜和石青，没有浅色的描边；立水每一行像素是上一行平移
    1 px（缩小不出摩尔纹，动图几乎不为它多花字节）。"""
    s = shot("hf_dragon_robe")
    cv, im = s["cv"], canvas_rgb(s)
    g = hf_dragon_robe._hem_geo(cv, cv.w, s["info"]["h"])
    groups = g["groups"]
    assert 3 <= len(groups) <= 5 and groups[-1]["rock"] and g["rock"]
    gaps = [b["x0"] - a["x1"] for a, b in zip(groups, groups[1:])]         # 两组之间空着的水面
    assert all(b < a for a, b in zip(gaps, gaps[1:])), gaps                  # 越往山石越密
    tops = [max(c["h"] for c in a["curls"]) for a in groups]
    assert all(b > a for a, b in zip(tops, tops[1:])), tops                  # 越往山石越大
    for a in groups:
        hs = sorted(c["h"] for c in a["curls"])
        assert len(hs) >= 2 and hs[-1] >= hs[0] * 1.3                        # 一组里大小不等
        cs = sorted(a["curls"], key=lambda c: c["x"])
        assert all(n["x"] < m["x"] + m["h"] * 1.5 for m, n in zip(cs, cs[1:]) if not a["rock"])      # 互相压着
    assert RD.CANVAS["hf_dragon_robe"].lane is None
    pal = hf_dragon_robe._pal(RS.tokens("hf_dragon_robe", False), False, cv.ground["base"])
    cols = hf_dragon_robe._rock_cols(pal)
    light = max(core.grey(pal["c3"]), core.grey(pal["k2"]))
    for c in [c for name in ("back", "mid", "fore") for c in cols[name]] + [cols["edge"]]:
        assert core.grey(c) <= light and c != pal["c4"]                      # 没有比称号色 / 浅石青更亮的颜色（没有白边）
    cx, rise = g["rock"]
    k = im.width / cv.w
    top = im.crop((round((cx - 20) * k), round((g["ys"] - rise - 1) * k), round((cx + 20) * k), round((g["ys"] - rise * .55) * k)))
    ink = ImageChops.difference(top, Image.new("RGB", top.size, tuple(pal["c4"]))).convert("L").point(lambda v: 255 if v < 40 else 0)
    assert ink.histogram()[255] == 0                                        # 山石上半截（浪够不着的地方）没有墨色的线
    png = Image.open(io.BytesIO(s["png"])).convert("RGB")
    y0, x0, x1 = round((g["ys"] + 2) * 3), round(g["x0"] * 3) + 6, round(g["x1"] * 3) - 6
    for y in range(y0, y0 + 24):
        a, b = png.crop((x0, y, x1 - 1, y + 1)), png.crop((x0 + 1, y - 1, x1, y))
        assert ImageChops.difference(a, b).getbbox() is None, y


def test_rope_runs_into_the_bar_in_one_piece():
    """bug 2：垂下来的绳和评分条之间不断开——新做法里它们是同一根绳（没有分股、没有另画的影子）。左页边上的一点和
    评分条绳头前的一点在垫板上连成一片（名字、名次和绳之间隔着 ≥ 1u，不会把两头搭起来）。"""
    s = shot("hf_twin_souls")
    cv, im = s["cv"], canvas_rgb(s)
    g, k = cv.rope, im.width / cv.w
    face = tuple(cv.hero["face"])
    x0, y0 = 6.0, cv.hero_slot["y"] + 10.0                  # 垫板里面：不含外框、垫板的边和页眉
    x1 = max(240.0, g["xe"] + 6)                          # 评分条绳头按分数走（v4 分数高的人绳头过 240）：裁到绳头外面
    crop = im.crop((round(x0 * k), round(y0 * k), round(x1 * k), round((g["by"] + 6) * k)))
    mask = Image.eval(ImageChops.difference(crop, Image.new("RGB", crop.size, face)).convert("L"), lambda v: 255 if v > 30 else 0)
    mask = mask.filter(ImageFilter.MaxFilter(5))            # 一节节之间的深色勾线（1/3u）算绳；≥ 2/3u 的空当才算断
    lane = (round((g["lx"] - x0) * k), round((cv.hero_slot["y"] + 30 - y0) * k))
    bar = (round((g["xe"] - 3 - x0) * k), round((g["by"] - y0) * k))
    assert mask.getpixel(lane) == 255 and mask.getpixel(bar) == 255
    ImageDraw.floodfill(mask, lane, 128)
    assert mask.getpixel(bar) == 128


# ---------------------------------------------------------------- 搭档规则、家族的界线
def test_partner_rule():
    """搭档只认同队另一位灵魂羁绊持有者；别的羁绊家族称号（誓约）不算。没有搭档 = 线上的默认状态。"""
    T = "hf_twin_souls"
    rows = H.rows_of(rep_of("win"), [T, "hf_red_thread", None, T, None])
    own = RS.owner_row(rows)
    assert hf_twin_souls.partner_row(rows, own) is rows[3]
    lone = H.rows_of(rep_of("win"), [T, "hf_red_thread", "hf_couture", None, None])
    assert hf_twin_souls.partner_row(lone, RS.owner_row(lone)) is None
    assert hf_twin_souls.partner_row(rows, rows[1]) is None                          # 主人不是灵魂羁绊：没有搭档这回事
    alone, tied = shot(T), shot(T, fames=[T, None, None, T, None])
    ga, gt = alone["cv"].rope, tied["cv"].rope
    assert ga["loop"] and not ga.get("knots") and ga["mate"] is None      # 没有搭档：等人的绳圈，不打结
    assert 2 * ga["loop"][2] + hf_twin_souls.ROPE["loop_w"] >= 10          # 绳圈 ≥ 10u
    assert gt["loop"] is None and len(gt["knots"]) == 2 and gt["mate"]["slot"]["row"]["name"] == tied["rows"][3]["name"]
    assert 2.3 * hf_twin_souls.ROPE["knot"] >= 8                           # 平结 ≥ 8u
    assert hf_twin_souls.ROPE["w"] >= 6 and hf_twin_souls.ROPE["turn"] >= 6
    other = shot(T, fames=[T, "hf_red_thread", None, None, None])
    assert other["cv"].rope["loop"] and not other["cv"].rope.get("knots")
    # 同家族的界线：铂金 = 一道 ≤ 2u 的线迹缝在一条平的缎带上，待在左页边里、不变成评分条；钻石 = ≥ 6u 的两股绳，
    # 从页眉拐下来变成主角行的评分条
    p = shot("hf_red_thread")["cv"]
    assert platinum.RIBBON["stitch"][2] <= 2.0 and p.plat["strip"][2] <= platinum.LANE_R < p.row_slots[0]["bar"][0]
    assert not hasattr(p, "rope") and not hasattr(p, "hero_slot")


# ---------------------------------------------------------------- 字号例外、高度余量、退路
def test_name_size_exception_is_only_the_diamond_hero_row():
    """字号阶梯里的唯一例外（D2）：钻石画布主人那一行的名字用 md（21u）——放不下就不放大。别的行、别的卡一律 sm；
    没有别的字号例外。名次数字仍在阶梯上（21 / 30）。"""
    sm, md = charts.S["wide"]["sm"], charts.S["wide"]["md"]
    for tid in DIAMOND:
        s = shot(tid)
        assert [x["name_u"] for x in s["cv"].row_slots] == [md] + [sm] * 4
        assert s["cv"].row_slots[0]["row"]["name"] == RS.owner_row(s["rows"])["name"]
    long = shot("hf_couture", names=LONG, lang="en")
    assert long["cv"].row_slots[0]["name_u"] == sm and "name_sm" in [n["state"] for n in long["info"]["diamond_notes"]]
    for tid in (None,) + PLAT:
        assert {x["name_u"] for x in shot(tid)["cv"].row_slots} == {sm}
    assert {x["name_u"] for x in shot("hf_couture", on=False)["cv"].row_slots} == {sm}
    two = shot(None, fames=[None, "hf_couture", None, "hf_twin_souls", None])              # 行装饰不改字号
    assert {x["name_u"] for x in two["cv"].row_slots} == {sm}
    assert set(RD.PLAQUE["u"]) <= {13, 15, 21, 30}


@pytest.mark.slow
@pytest.mark.parametrize("tid", DIAMOND)
def test_name_size_exception_other_cards(tid):
    sm, md = charts.S["wide"]["sm"], charts.S["wide"]["md"]
    s = shot(tid, fames=[tid, tid, None, None, None])
    assert [x["name_u"] for x in s["cv"].row_slots] == [md] + [sm] * 4
    long = shot(tid, names=LONG, lang="en")
    assert long["cv"].row_slots[0]["name_u"] == sm and "name_sm" in [n["state"] for n in long["info"]["diamond_notes"]]
    for other in (H.OTHER["T1"], H.OTHER["T0"]):
        assert {x["name_u"] for x in shot(other)["cv"].row_slots} == {sm}


@pytest.mark.parametrize("tid", DIAMOND)
def test_hero_row_is_its_own_module(tid):
    """D2：主角行是另一个模块——行高最多 +10u；模块的下沿（垫板 / 围布的直边）到下一行 ≥ 6u；维度条块只是整体下移，
    横向位置、条距、块高都不变；名次不再由默认版式画（称号自己的名次组合）。"""
    s, d = shot(tid), shot(None)
    a, b = s["cv"].row_slots[0], d["cv"].row_slots[0]
    assert 0 < a["full"] - b["full"] <= 10.0
    assert s["cv"].row_slots[1]["y"] - s["cv"].hero["edge"] >= 6.0
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a["dims"], b["dims"]
    assert (ax0, ax1) == (bx0, bx1) and abs((ay1 - ay0) - (by1 - by0)) < 1e-6
    assert a["q"]["rank"] is False and a["q"]["bar"] is False and "rank" not in b["q"]
    def geo(q):
        return {k: v for k, v in q.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    for i in (1, 2, 3, 4):                                                # 其余四行的版式不动，只是整体下移
        x, y = s["cv"].row_slots[i], d["cv"].row_slots[i]
        assert x["full"] == y["full"] and geo(x["q"]) == geo(y["q"]) and x["y"] - y["y"] == s["cv"].row_slots[1]["y"] - d["cv"].row_slots[1]["y"]


# 卡高到上限的替代状态（compact）量到的 D4 下限。三个都差一截：不加高时只剩垫板 / 织标 / 补子和贯穿线（峡谷之星 5.8 / 6.1 %，
# 灵魂羁绊 4.8 / 4.8 %，远古之怒 5.3 %——第四轮删了沿左页边往上爬的那一股水，这个状态下它原先靠那一股水过 6 %）。今天的
# 版式下这个状态出不来（最高的默认卡 662u，最多加高 30u，上限 720u），所以如实记成「这个状态没过 D4」，不把别的状态的
# 门槛跟着降。
COMPACT_D4 = {"hf_dragon_robe": 5.0, "hf_couture": 5.5, "hf_twin_souls": 4.4}


@contextlib.contextmanager
def height_limit(tid, rep: str = "win", **kw):
    """把横版维度条卡的高度上限压到「这张卡开关关着时的高度」：一 u 都不能加高。"""
    off = shot(tid, rep, on=False, **kw)
    old = charts.S["wide"]["dims"]
    charts.S["wide"]["dims"] = dict(old, max_h=off["info"]["h"])
    try:
        yield off
    finally:
        charts.S["wide"]["dims"] = old


@pytest.mark.parametrize("tid", DIAMOND)
def test_height_headroom(tid):
    """主角行加高不能让一张卡丢短评 / 出不来：默认卡刚好放得下的高度上限下，钻石画布改用不加高的版式（替代状态 compact：
    行高、评分条槽、维度条的位置都和默认行一样），短评行数和卡高与开关关着时一样；远古之怒的下摆收成贴底的一窄条（hem_low）。"""
    with height_limit(tid) as off:
        s = shot(tid, cache=False)
    assert s["png"] and s["info"]["comment_rows"] == off["info"]["comment_rows"] and s["info"]["h"] == off["info"]["h"]
    states = [n["state"] for n in s["info"]["diamond_notes"]]
    assert "compact" in states and (tid != "hf_dragon_robe" or "hem_low" in states)
    assert set(states) <= set(RD.CANVAS[tid].states)
    a, b = s["cv"].row_slots[0], off["cv"].row_slots[0]
    assert a["full"] == b["full"] and a["dims"] == b["dims"] and s["cv"].hero_grow == 0
    m = metric.of_canvas(canvas_rgb(s), s["cv"], canvas_rgb(shot(None)), shot(None)["cv"])
    assert m["share"] >= COMPACT_D4[tid] and m["hero_ratio"] >= metric.NEED["hero"], m


@pytest.mark.slow
@pytest.mark.parametrize("tid", DIAMOND)
@pytest.mark.parametrize("kw", [{}, {"rep": "lose"}, {"comments": False}, {"names": LONG, "lang": "en"}], ids=["win", "lose", "base", "long"])
def test_height_limit_states_stay_clear_of_text(tid, kw):
    with height_limit(tid, **kw):
        assert _clearance(tid, **kw) == {0: 0, .5: 0, 1.0: 0}


def test_fallback_chain(monkeypatch, caplog):
    """三级退路：钻石画布出错 → 同一称号原来的铂金画法；铂金基座出错 → 原来的铂金画法；行装饰出错 → 只退那一行。"""
    def boom(*a, **k):
        raise RuntimeError("boom")
    plain = shot("hf_couture", on=False)
    monkeypatch.setitem(RD.CANVAS, "hf_couture", __import__("dataclasses").replace(RD.CANVAS["hf_couture"], build=boom))
    s = shot("hf_couture", fames=["hf_couture", None, None, None, None], cache=False)
    assert s["png"] and not hasattr(s["cv"], "ground") and "diamond_state" not in s["info"]
    assert s["png"] == shot("hf_couture", fames=["hf_couture", None, None, None, None], on=False)["png"]
    del plain
    monkeypatch.setitem(RD.PLATINUM, "hf_lighthouse", __import__("dataclasses").replace(RD.PLATINUM["hf_lighthouse"], frame=boom))
    s = shot("hf_lighthouse", fames=["hf_lighthouse", None, None, None, None], cache=False)
    assert s["png"] and not getattr(s["cv"], "plat", None)
    monkeypatch.setitem(RD.CANVAS, "hf_dragon_robe", __import__("dataclasses").replace(RD.CANVAS["hf_dragon_robe"], row_deco=boom))
    s = shot(None, fames=[None, "hf_dragon_robe", "hf_twin_souls", None, None], cache=False)
    slots = s["cv"].row_slots
    assert s["png"] and "deco" not in slots[1] and slots[2]["deco"]["mode"] == "full"
    assert len(slots) == 5 and [x["row"]["name"] for x in slots] == [r["name"] for r in s["rows"][:5]]   # 重画的那一行不记两遍


def _late(fn):
    """画完再出错（REVIEW3 9.5-1：回滚要把已经画上去的都退掉）。"""
    def boom(*a, **k):
        fn(*a, **k)
        raise RuntimeError("boom after painting")
    return boom


@pytest.mark.parametrize("tid", [pytest.param(t, marks=() if t == "hf_dragon_robe" else pytest.mark.slow) for t in DIAMOND])
def test_row_deco_failure_leaves_no_residue(tid, monkeypatch):
    """行装饰画完再出错：这一行和从来没排过行装饰一样——左页边的小组合、名字底托、评分条都不留，逐字节相同；
    别的行、短评行数、行的记账都不受影响。"""
    fames = [None, tid, None, None, None]
    with monkeypatch.context() as m:
        m.setattr(RD, "row_plan", lambda rows: {})
        ref = shot(None, fames=fames, cache=False)
    good = shot(None, fames=fames)
    assert good["png"] != ref["png"] and good["cv"].row_slots[1]["deco"]["mode"] == "full"
    spec = RD.CANVAS[tid]
    with monkeypatch.context() as m:
        m.setitem(RD.CANVAS, tid, __import__("dataclasses").replace(spec, row_deco=_late(spec.row_deco)))
        s = shot(None, fames=fames, cache=False)
    assert s["png"] == ref["png"]
    assert s["info"]["comment_rows"] == ref["info"]["comment_rows"] and len(s["cv"].row_slots) == len(ref["cv"].row_slots) == 5
    assert "deco" not in s["cv"].row_slots[1] and not getattr(s["cv"], "row_fx", None)


def test_hero_row_failure_falls_back_whole_card(monkeypatch):
    """主角行的组合画到一半出错：这张画布不成立 → 整张卡走退路（同一称号的铂金画法），不留半张主角行。"""
    fames = ["hf_couture", None, None, None, None]
    plat = shot("hf_couture", fames=fames, on=False)["png"]
    spec = RD.CANVAS["hf_couture"]
    monkeypatch.setitem(RD.CANVAS, "hf_couture", __import__("dataclasses").replace(spec, over=_late(spec.over)))
    s = shot("hf_couture", fames=fames, cache=False)
    assert s["png"] == plat and not hasattr(s["cv"], "ground")


def test_import_failure_is_logged_once(monkeypatch, caplog):
    """report_diamond 包导不进来：图照出（和开关关着逐字节相同），整个进程只记一条 warning——不是每枚胶囊一条（REVIEW3 9.4）。"""
    import seamstress
    fames = ["hf_couture", "hf_red_thread", "hf_lighthouse", "hf_twin_souls", None]
    ref = shot("hf_couture", fames=fames, on=False)["png"]
    monkeypatch.setattr(charts, "_DIAMOND_PKG", [])
    monkeypatch.delattr(seamstress, "report_diamond")
    monkeypatch.setitem(sys.modules, "seamstress.report_diamond", None)
    caplog.set_level("WARNING", logger=charts.log.name)
    for _ in range(2):
        png, _info, _rows = H.render(rep_of("win"), list(fames), "zh", "", True, "wide", None, dict(H.DIMS))
        assert png == ref
    assert charts._DIAMOND_PKG == [None]
    assert len([r for r in caplog.records if r.levelname == "WARNING"]) == 1


def test_text_on_uses_this_threads_fonts():
    """动图帧在雷达线程池里画：帧里写字用当前线程自己的字体对象，不碰主线程画布上的那一份（REVIEW3 9.5-2）；字一样。"""
    import threading
    s = shot("hf_couture")
    cv = s["cv"]
    assert core.type_here(cv.k)._fonts is cv.ty._fonts          # 主线程：同一份缓存
    got = {}

    def work():
        ty = core.type_here(cv.k)
        im = Image.new("RGBA", (120, 120), (0, 0, 0, 255))
        core.text_on(im, cv, (0, 0), 10, 10, "3", 9, (255, 255, 255))
        got.update(ty=ty, im=im)
    t = threading.Thread(target=work)
    t.start()
    t.join()
    assert got["ty"]._fonts is not cv.ty._fonts and got["ty"] is not core.type_here(cv.k)
    here = Image.new("RGBA", (120, 120), (0, 0, 0, 255))
    core.text_on(here, cv, (0, 0), 10, 10, "3", 9, (255, 255, 255))
    assert here.tobytes() == got["im"].tobytes() and here.getbbox() and here.convert("L").getextrema()[1] > 200


def test_states_are_declared():
    for tid in DIAMOND:
        assert {n["state"] for n in shot(tid)["info"]["diamond_notes"]} <= set(RD.CANVAS[tid].states)


@pytest.mark.slow
@pytest.mark.parametrize("tid", DIAMOND)
def test_states_are_declared_every_state(tid):
    for kw in ({"names": LONG, "lang": "en"}, {"comments": False}, {"rep": "lose"}, {"fames": [tid, None, tid, None, None]}):
        s = shot(tid, **kw)
        assert {n["state"] for n in s["info"]["diamond_notes"]} <= set(RD.CANVAS[tid].states)


# ---------------------------------------------------------------- 标志性瞬间
def test_sig_plan_timeline():
    """时间线：一圈时长不变；默认档 = 主瞬间 + 回到第一名前的呼应；放宽预算的那一档每次换人都呼应，一圈 ≥ 4 次事件；
    行内小动效排在雷达落到那位持有者身上之后。"""
    plan = charts.spin_plan(5, charts.SPIN["fallback"][0]["tr"], charts.SPIN["fallback"][0]["sweeps"],
                            charts.SPIN["fallback"][0]["sweep_n"], True)
    sg = core.moment("hf_couture", lambda *a: [], rows=(2,))
    total = sum(d for _e, _t, d in plan)
    base = charts.sig_plan(plan, core.SIG["tiers"][0], sg, [0, 1, 2, 3, 4])
    rich = charts.sig_plan(plan, core.SIG["rich"], sg, [0, 1, 2, 3, 4])
    for p in (base, rich):
        assert sum(d for _e, _t, d in p) == total
    eb, er = charts._sig_events(base), charts._sig_events(rich)
    assert eb == {"m": 1, "e": 1, "r": 1} and er["m"] == 1 and er["e"] >= 4 and sum(er.values()) >= 4
    assert charts.sig_plan(plan, None, sg, [0, 1, 2, 3, 4]) == plan
    only_rows = core.moment("hf_couture", lambda *a: [], rows=(2,), main=False)
    assert charts._sig_events(charts.sig_plan(plan, core.SIG["rich"], only_rows, [0, 1, 2, 3, 4])) == {"m": 0, "e": 0, "r": 1}
    assert core.SIG["rich_at"] == 3 * 512 * 1024
    # 第四轮：主瞬间约 2 秒（体积不够时先减帧数，不减时长）；放宽预算的那一档不比默认档帧率高出一倍去。
    # 第五轮：不播之前多一档 1.2 秒的（只有这最后一档短；再往下才是不播）
    live = tuple(c for c in core.SIG["tiers"] if c)
    for c in (core.SIG["rich"],) + live[:-1]:
        assert 1800 <= c["m"] * c["step"] <= 2100, c
    assert live[-1]["m"] * live[-1]["step"] == 1200 and live[-1]["m"] < live[-2]["m"] and not live[-1]["echo"]
    assert [c["m"] for c in live] == sorted((c["m"] for c in live), reverse=True)
    for c in (core.SIG["rich"],) + live:
        assert core.SIG["gap"] + c["m"] * c["step"] + core.SIG["tail"] <= 3800
    assert core.SIG["rich"]["step"] >= 80 and core.SIG["tiers"][-1] is None


@pytest.mark.parametrize("tid", DIAMOND)
def test_moment_starts_and_ends_on_the_settled_card(tid):
    """帧 0 = 落定状态：进度趋近 0 / 1 时每一块都回到静态图（没有跳变）；中间确实在动，动的形状不止是换颜色。"""
    s = shot(tid)
    cv = s["cv"]
    out = cv.img.convert("RGB").resize((round(cv.w * 3), round(cv.h * 3)), Image.LANCZOS)

    def moved(kind, p):
        n = 0
        for (x, y), im in cv.sig.patches(kind, p, 3):
            ref = out.crop((x, y, x + im.width, y + im.height))
            n += ImageChops.difference(im, ref).convert("L").point(lambda v: 255 if v > 24 else 0).histogram()[255]
        return n
    mid = max(moved("m", p) for p in (.3, .5, .7))
    assert mid >= 300
    assert moved("m", .001) <= mid * .04 and moved("m", .999) <= mid * .04
    assert moved("e", .001) <= 12 and moved("e", .999) <= 12 and moved("e", .5) >= 60


@pytest.mark.parametrize("tid", DIAMOND)
def test_echo_swells_from_zero(tid):
    """第四轮量出来呼应的第一帧已经是峰值的 29–67 %（TEST3 非阻塞 8）：幅度曲线换成 core.swell（sin⁴），起止那两帧贴着 0。
    量法：这一帧和落定帧相差的总量（逐像素差的和）÷ 峰值那一帧的。"""
    s = shot(tid)
    cv = s["cv"]
    out = cv.img.convert("RGB").resize((round(cv.w * 3), round(cv.h * 3)), Image.LANCZOS)

    def amount(p):
        tot = 0
        for (x, y), im in cv.sig.patches("e", p, 3):
            h = ImageChops.difference(im.convert("RGB"), out.crop((x, y, x + im.width, y + im.height))).convert("L").histogram()
            tot += sum(i * c for i, c in enumerate(h))
        return tot
    n = core.SIG["echo_n"]
    got = [amount(q / (n + 1)) for q in range(1, n + 1)]
    peak = max(got)
    assert peak > 0 and got[0] <= peak * .25 and got[-1] <= peak * .25, got
    assert got[0] < got[1] < got[2] and got[-1] < got[-2] < got[-3], got           # 一帧比一帧大地起来、一帧比一帧小地落回去
    assert core.swell(0) == 0 and core.swell(1) < 1e-12 and abs(core.swell(.5) - 1) < 1e-12
    assert core.swell(1 / (n + 1)) < .05 < core.bump(1 / (n + 1), 0, 1)


def test_dragon_moment_has_no_invisible_opening():
    """第四轮：远古之怒主瞬间开头 0.4 秒只有补子里的浪抬一下，291 px 宽里看不见（峰值的 2 %）。第五轮去掉：瞬间从涌浪开始，
    默认档前 4 帧里就有帧在 291 px 宽里改到 ≥ 100 个像素；补子在整个瞬间里不动。"""
    got = _moved_frames("hf_dragon_robe", core.SIG["tiers"][0]["m"])
    assert max(b for _a, b in got[:4]) >= 100, got
    assert got[1][0] >= .2 * max(a for a, _b in got), got
    s = shot("hf_dragon_robe")
    cv = s["cv"]
    b = hf_dragon_robe.BADGE
    y0 = cv.hero_slot["y"] + b["top"]
    box = (b["x0"] * 3, y0 * 3, (b["x0"] + b["size"]) * 3, (y0 + b["size"]) * 3)
    for p in (.05, .1, .5, .9):
        for (x, y), im in cv.sig.patches("m", p, 3):
            assert x >= box[2] or x + im.width <= box[0] or y >= box[3] or y + im.height <= box[1], (p, x, y)


@pytest.mark.parametrize("tid", DIAMOND)
def test_short_moment_still_reads(tid):
    """不播之前的最后一档（1.2 秒、6 帧）：缩到 291 px 宽峰值仍有 ≥ 300 个像素在变，6 帧里 ≥ 3 帧每帧 ≥ 100 个、
    每一帧都 ≥ 50 个——不是一闪，也没有哪一帧是空的。"""
    c = [c for c in core.SIG["tiers"] if c][-1]
    got = _moved_frames(tid, c["m"])
    assert max(b for _a, b in got) >= 300 and sum(1 for _a, b in got if b >= 100) >= 3 and min(b for _a, b in got) >= 50, got


# 字标扫光（默认卡就有的动作）峰值改到的面积：原大约 8,500–9,600 px（REVIEW3 §6 的量法：和落定帧相差 > 24 级的像素数）
SWEEP_PEAK = 9000


def _moved_frames(tid, m: int, kind: str = "m") -> list:
    """主瞬间按 m 帧播时每一帧改到多少：[(原大的像素数, 缩到 291 px 宽以后的像素数)]，都是和落定帧相差 > 24 级的像素。"""
    s = shot(tid)
    cv = s["cv"]
    out = cv.img.convert("RGB").resize((round(cv.w * 3), round(cv.h * 3)), Image.LANCZOS)
    small = (291, round(out.height * 291 / out.width))
    ref = out.resize(small, Image.LANCZOS)

    def count(a, b):
        ch = ImageChops.difference(a, b).split()
        return ImageChops.lighter(ImageChops.lighter(ch[0], ch[1]), ch[2]).point(lambda v: 255 if v > 24 else 0).histogram()[255]
    res = []
    for j in range(1, m + 1):
        fr = out.copy()
        for (x, y), im in cv.sig.patches(kind, j / (m + 1), 3):
            fr.paste(im, (x, y))
        res.append((count(out, fr), count(ref, fr.resize(small, Image.LANCZOS))))
    return res


@pytest.mark.parametrize("tid", DIAMOND)
def test_moment_is_big_enough_to_see(tid):
    """REVIEW3 A1：标志性瞬间不能是整张卡上最小的动作。峰值改到的面积 ≥ 字标扫光；缩到 291 px 宽（Discord 手机缩略图）
    峰值仍有几百个像素在变、而且不是一闪——连着 ≥ 6 帧（默认档 16 帧里）每帧都有 ≥ 100 个像素和落定帧不同。"""
    got = _moved_frames(tid, core.SIG["tiers"][0]["m"])
    assert max(a for a, _b in got) >= SWEEP_PEAK, got
    assert max(b for _a, b in got) >= 300, got
    run = best = 0
    for _a, b in got:
        run = run + 1 if b >= 100 else 0
        best = max(best, run)
    assert best >= 6, got


def test_moment_travel_is_continuous():
    """REVIEW3 §6：1 MB 版的灵魂羁绊读成三下闪——张力段每帧跳的距离比段长还长。每一档（帧最疏的也算）每帧走的距离
    都短于动的那一段：灵魂羁绊的张力段、远古之怒的涌浪。"""
    s = shot("hf_twin_souls")
    total = s["cv"].rope["main"].total
    seg = 2 * hf_twin_souls.ROPE["pulse"]
    d = shot("hf_dragon_robe")
    g = hf_dragon_robe._hem_geo(d["cv"], d["cv"].w, d["info"]["h"])
    win = hf_dragon_robe.HEM["window"]
    for c in (core.SIG["rich"],) + tuple(c for c in core.SIG["tiers"] if c):
        m = c["m"]
        assert (total + seg) / (.76 * (m + 1)) < seg, c                      # 张力从页眉右端走到绳头用掉进度的 0–.76
        sw = hf_dragon_robe.MOMENT["swell"]
        assert (g["rock"][0] - 30 - g["x0"] + win) / ((sw[1] - sw[0]) * (m + 1)) < win * 1.85, c      # 涌浪走完下摆用的那段进度


def test_small_fixes_are_on_the_card():
    """第四轮的几处小修在画面上：峡谷之星的身份色条四周有深色的衬；灵魂羁绊的评分条从绳头到满分位置有一段槽
    （没上色的细绳，不是空的），雷达图例的名次数字按 legend_dim 压。"""
    s = shot("hf_couture")
    cv, im = s["cv"], canvas_rgb(s)
    k = cv.k
    sb = hf_couture.strip_box(cv.hero_slot)
    case = charts._rgb(hf_couture.STRIP_CASE["color"])[:3]
    ym = round((sb[1] + sb[3]) / 2 * k)
    for x in (sb[0] - hf_couture.STRIP_CASE["edge"] / 2, sb[2] + hf_couture.STRIP_CASE["edge"] / 2):
        assert im.getpixel((round(x * k), ym)) == case
    assert im.getpixel((round((sb[0] + sb[2]) / 2 * k), ym)) == charts._rgb(charts.S[cv.hero_slot["row"]["color"]])[:3]
    assert cv.legend_dim == RD.legend_dim(cv.ground["base"]) and cv.legend_dim > .5
    s = shot("hf_twin_souls")
    cv, im = s["cv"], canvas_rgb(s)
    k = cv.k
    a, xe, b, by = cv.hero_slot["bar"]
    assert b - xe > 20
    face = hf_twin_souls.PANEL[False]
    tc = hf_twin_souls._track_cols(hf_twin_souls._cols(cv, False), False)
    for t in (.25, .5, .75):                               # 槽上每一处都有绳股（两股的颜色都在）、都压得很暗（不抢评分那一截）
        x = xe + (b - xe) * t
        got = {c for _n, c in im.crop((round((x - 3) * k), round((by - 1) * k), round((x + 3) * k), round((by + 1) * k))).getcolors(9999)}
        assert tc["a"] in got and tc["b"] in got
        assert all(contrast(c, face) < 3.0 for c in got)
    beyond = im.crop((round((b + 2) * k), round((by - 1) * k), round((b + 5) * k), round((by + 1) * k))).getcolors(9999)
    assert len(beyond) == 1 and beyond[0][1] == face       # 槽到满分位置为止


def _kept(s: dict, color: tuple, box=None) -> tuple:
    """静态图上这个颜色（差 ≤ 2 级）的像素，在动图第 0 帧里有多少还是它（差 ≤ 12 级）：→ (像素数, 留住的比例)。"""
    png = Image.open(io.BytesIO(s["png"])).convert("RGB")
    gif = Image.open(io.BytesIO(s["info"]["motion"]))
    gif.seek(0)
    gif = gif.convert("RGB")
    if box:
        png, gif = png.crop(box), gif.crop(box)
    flat = Image.new("RGB", png.size, tuple(color))
    is_c = ImageChops.difference(png, flat).convert("L").point(lambda v: 255 if v <= 2 else 0)     # 缩图会差一两级
    same = ImageChops.difference(gif, flat).convert("L").point(lambda v: 255 if v <= 12 else 0)
    n = is_c.histogram()[255]
    return n, (ImageChops.multiply(is_c, same).histogram()[255] / n if n else 0.0)


@pytest.mark.slow
def test_gif_keeps_the_small_title_colours():
    """面积小的称号色在动图的调色板里留了格（TEST3 B3、非阻塞 4 / 9）：誓约的粉线不变成米色；峡谷之星负场织标上的
    深赭评分数字不变成藏青，外框那一圈压暗的嵌线不变回亮金；雷达里没轮到的人的身份色不偏。"""
    s = shot("hf_red_thread", motion="gif")
    n, kept = _kept(s, RS.tokens("hf_red_thread", False)["accent"])
    assert n > 3000 and kept > .98
    s = shot("hf_couture", "lose", motion="gif")
    n, kept = _kept(s, charts._rgb(hf_couture.TINT["gold"])[:3])
    assert n > 500 and kept > .98
    base = s["cv"].ground["base"]
    for p in ("p1", "p2", "p3", "p4", "p5"):
        n, kept = _kept(s, charts._mix(charts._rgb(charts.S[p]), .7, base)[:3])
        assert n == 0 or kept > .85, p                     # 留格以前是 0（整条偏色）；剩下的是抗锯齿边上差一两级的像素


def test_estimate_keeps_the_three_kinds_of_moment_frames_apart():
    """掉档前的估算：主瞬间 / 呼应 / 行内小动效三种帧分开取平均（主瞬间的帧大几倍，混着平均会把「只留主瞬间」估小，
    挑中以后放不下、瞬间整个丢掉）；主瞬间减帧不减时长时每帧更大（总字节 ≈ 帧数比的 0.6 次方），估算要算进去。"""
    own = ((0, 1.0),)
    assert [charts._frame_kind((own, ("sig", k, .5)), (own, None)) for k in "mer"] == ["sigm", "sige", "sigr"]
    assert charts._frame_kind((own, None), (own, ("sig", "m", .9))) == "sigm"          # 播完回到落定状态的那一帧也算它的
    assert charts._frame_kind((own, .5), (own, None)) == "mark" and charts._frame_kind((((1, 1.0),), None), (own, None)) == "radar"
    plan = charts.spin_plan(5, charts.SPIN["fallback"][0]["tr"], charts.SPIN["fallback"][0]["sweeps"],
                            charts.SPIN["fallback"][0]["sweep_n"], True)
    sg = core.moment("hf_couture", lambda *a: [], rows=(2,))
    assert len(core.SIG["tiers"]) == 6
    t0, t1, t2, t3, t4 = (charts.sig_plan(plan, c, sg, [0, 1, 2, 3, 4]) for c in core.SIG["tiers"][:5])
    k0 = charts._plan_kinds(t0)
    cost = {"head": 400000, "radar": 20000, "mark": 4000, "sigm": 6000, "sige": 1000, "sigr": 500}
    sizes = [cost[k] for k in k0]
    plain = sum(cost[k] for k in charts._plan_kinds(plan))
    est = [charts.gif_estimate(k0, sizes, sum(sizes), 3, p, 3) for p in (t0, t1, t2, t3, t4, plan)]
    assert est[0] == sum(sizes) and est[5] == plain
    n = [charts._plan_kinds(p).count("sigm") for p in (t1, t2, t3, t4)]
    assert est[1] == plain + n[0] * 6000                                               # 同样的 16 帧：一帧不多估、不少估
    assert est[1] > est[2] > est[3] > est[4] > plain                                   # 1.2 秒那一档（第五轮）比 8 帧的再小一截
    for e, m in zip(est[2:5], n[1:]):                                                  # 减帧：比按帧数比例多（每帧更大），比不减少
        assert plain + m * 6000 < e < est[1]
        assert abs((e - plain) / (est[1] - plain) - (m / n[0]) ** (1 - charts.GIF_SIG_EXP)) < 1e-6
    assert charts.GIF_SIG_MARGIN < 1 < charts.GIF_SIG_LAST < charts.GIF_SIG_TRY


def _fake_ladder(monkeypatch, budget: int, actual: dict, moment: int = 6000, main: bool = True, plans: list | None = None):
    """charts._motion_gif 在一张假卡上怎么走档：编码换成假的（字节数 = 各种帧的固定价钱加总；主瞬间减帧的几档再乘上
    actual[帧数]，模拟估计和实际的出入）。→ (info, 实际编过的几档各播几帧主瞬间)。main = 这张卡有没有主瞬间（False =
    只有行内小动效）；plans = 一个表：每次编码记一笔 (时间线, 倍数)。"""
    import types
    cost = {"head": 400000, "radar": 20000, "mark": 4000, "sigm": moment, "sige": 1000, "sigr": 500}
    buf = io.BytesIO()
    Image.new("P", (1, 1)).save(buf, "GIF")
    tiny, sizes, tried = buf.getvalue(), {}, []

    def encode(cv, plan, order, scale, kinds=None):
        ks = charts._plan_kinds(plan)
        c = ks.count("sigm")                                   # 主瞬间 m 帧 + 播完回到落定状态的那一帧
        m = max(0, c - 1)
        per = [cost[k] for k in ks]
        if 0 < c < 17:                                         # 减帧：每帧更大（估算里的那条规律），再乘上「实际」的出入
            per = [b * (17 / c) ** charts.GIF_SIG_EXP * actual.get(m, 1.0) if k == "sigm" else b for b, k in zip(per, ks)]
        n = round(sum(per))
        if kinds is not None:
            kinds[:] = ks
        data = tiny + bytes(n - len(tiny))
        sizes[n] = per
        tried.append(m)
        if plans is not None:
            plans.append((tuple(map(repr, plan)), scale, ks.count("sigr")))
        return data
    monkeypatch.setattr(charts, "_gif_encode", encode)
    monkeypatch.setattr(charts, "_gif_frame_bytes", lambda data: sizes[len(data)])
    cv = types.SimpleNamespace(mark=True, out=object(), radar={"rows": [{"scored": True}] * 5, "top": 0}, gif_tiers=None,
                               sig=core.moment("hf_couture", lambda *a: [], rows=(2,), main=main))
    data, info = charts._motion_gif(cv, budget)
    assert (data is None) == (info["bytes"] > budget)
    return info, tried


def test_moment_ladder_walk(monkeypatch):
    """只减瞬间的几档怎么走（第五轮多了 1.2 秒那一档）：按估计挑一档；估计略超（1 % 以内）的 8 帧档也试；挑中的档实际
    放不下 → 还有更省的瞬间档就试最省的那一档（只试一次），再放不下才不播；不播放得下时雷达的档不动。"""
    plan = charts.spin_plan(5, charts.SPIN["fallback"][0]["tr"], charts.SPIN["fallback"][0]["sweeps"],
                            charts.SPIN["fallback"][0]["sweep_n"], True)
    sg = core.moment("hf_couture", lambda *a: [], rows=(2,))
    cost = {"head": 400000, "radar": 20000, "mark": 4000}
    plain = sum(cost[k] for k in charts._plan_kinds(plan))
    assert [c["m"] for c in sg.tiers if c] == [16, 16, 12, 8, 6]

    def at(m):                                                 # 主瞬间 m 帧那一档的字节数（估计 = 实际时）
        return plain + round(6000 * (m + 1) * (17 / (m + 1)) ** charts.GIF_SIG_EXP)
    assert sg.rich_at > at(16) + 50000
    info, tried = _fake_ladder(monkeypatch, at(16) + 50000, {})
    assert tried == [16] and info["encodes"] == 1 and info["sig_tier"] == 0 and info["echo"] == "owner"
    pct = at(16) // 100                                        # 预算的 1 % 上下（估计的余量按预算的百分比算）
    info, tried = _fake_ladder(monkeypatch, at(12) + 2 * pct, {})                      # 估得准：直接挑中放得下的那一档
    assert tried == [16, 12] and info["sig"] == 12 and info["plan"] == 0
    info, tried = _fake_ladder(monkeypatch, at(6) - pct // 2, {6: .9})                 # 1.2 秒那一档估计略超、实际放得下
    assert tried == [16, 6] and info["sig"] == 6 and info["sig_tier"] == 4 and info["loop_ms"] == sum(d for _e, _t, d in plan)
    info, tried = _fake_ladder(monkeypatch, at(8) - pct // 2, {8: .9})                 # 8 帧档估计略超、实际放得下：试了、留住 2 秒
    assert tried == [16, 8] and info["sig"] == 8
    info, tried = _fake_ladder(monkeypatch, at(8) + pct, {8: 1.3, 6: .9})              # 挑中 8 帧、实际超了 → 试 1.2 秒那一档
    assert tried == [16, 8, 6] and info["sig"] == 6 and info["encodes"] == 3
    info, tried = _fake_ladder(monkeypatch, at(12) + 2 * pct, {12: 1.4, 6: 2.0})        # 两次都超 → 不播；雷达的档没有动
    assert tried == [16, 12, 6, 0] and info["sig"] == 0 and info["plan"] == 0 and info["encodes"] == 4
    info, tried = _fake_ladder(monkeypatch, at(12) + 2 * pct, {12: 2.4})               # 超得太多：校过的估计说 1.2 秒也放不下 → 不白编
    assert tried == [16, 12, 0] and info["sig"] == 0
    info, tried = _fake_ladder(monkeypatch, at(6) - pct // 2, {})                      # 最省的瞬间档也超 → 不播
    assert tried == [16, 6, 0] and info["sig"] == 0 and info["plan"] == 0
    info, tried = _fake_ladder(monkeypatch, plain - 3 * pct, {})                       # 不播也放不下 → 才去减雷达 / 扫光的档
    assert tried[0] == 16 and 0 in tried and info["plan"] >= 1 and info["encodes"] <= 6


def test_row_only_ladder_never_encodes_the_same_timeline_twice(monkeypatch):
    """REVIEW6「PR 之前必须」1：没有主瞬间的卡（第一名没有钻石、别的行的持有者带行内小动效；cv.sig.main 是 False）在
    「只减瞬间」的几档里只有两条不同的时间线——带行内小动效、不播。6b 之前它照样排 6 档，中间 4 档和「不播」是同一条
    时间线，不带小动效的那一条略超预算时会原样重编 3 次（这一次调用编 5 次，按代码路径最坏 6 次）。现在：任何预算下
    同一条时间线 + 同一个倍数只编一次，这一次调用最多 4 次（带小动效 → 不播 → 估算档 → 最省档）。"""
    plan = charts.spin_plan(5, charts.SPIN["fallback"][0]["tr"], charts.SPIN["fallback"][0]["sweeps"],
                            charts.SPIN["fallback"][0]["sweep_n"], True)
    cost = {"head": 400000, "radar": 20000, "mark": 4000}
    plain = sum(cost[k] for k in charts._plan_kinds(plan))
    worst = 0
    for budget in (plain * 2, round(plain / .999), round(plain / 1.005), round(plain / 1.015), round(plain / 1.05), plain // 2, 1):
        seen: list = []
        info, tried = _fake_ladder(monkeypatch, budget, {}, main=False, plans=seen)
        assert len(set(seen)) == len(seen) == info["encodes"], (budget, [(len(p), s, r) for p, s, r in seen])
        assert seen[0][2] > 0 and all(r == 0 for _p, _s, r in seen[1:])        # 第 0 档带行内小动效，之后的都不带
        assert tried == [0] * len(seen) and info["sig"] == 0 and info["sig_tier"] <= 1
        worst = max(worst, info["encodes"])
    assert 3 <= worst <= 4                                 # 假编码器上估计 = 实际，走不到「估算档也超」的第 4 次
    info, tried = _fake_ladder(monkeypatch, plain * 2, {}, main=False)
    assert info["encodes"] == 1 and info["sig_tier"] == 0 and info["plan"] == 0
    seen = []
    info, tried = _fake_ladder(monkeypatch, round(plain / 1.005), {}, main=False, plans=seen)   # 不带小动效的那一条略超预算
    assert info["encodes"] <= 4 and info["plan"] >= 1
    seen = []
    info, tried = _fake_ladder(monkeypatch, 1, {}, plans=seen)                                  # 带主瞬间的卡不受影响：最坏仍是 6 次
    assert info["encodes"] <= 6 and len(set(seen)) == len(seen)


def test_plain_cards_call_the_gif_writer_the_way_main_does(monkeypatch):
    """不带称号层的卡（开关关着，或者开着但卡上没有铂金 / 钻石的层）调 charts._motion_gif 的样子和 main 一样：两个位置
    参数，没有别的——tests/test_report_dims.py 里有测试拿只收这两个参数的函数替换它（第五轮全套里红过两条）。带层的卡
    另用关键字参数 plain 传「不带层出一遍」。"""
    real, seen = charts._motion_gif, []

    def mg(cv, budget=charts.MAX_BYTES, **kw):
        seen.append(sorted(kw))
        return real(cv, budget, **kw)
    monkeypatch.setattr(charts, "_motion_gif", mg)
    assert shot(None, motion="gif", comments=False, on=False, cache=False)["info"]["motion"]
    assert shot(None, motion="gif", comments=False, cache=False)["info"]["motion"]
    assert seen == [[], []]
    assert shot("hf_lighthouse", motion="gif", comments=False, cache=False)["info"]["motion"]
    assert seen[-1] == ["plain"]


def test_gif_smoke_and_hard_line_fields():
    s = shot("hf_couture", motion="gif", comments=False)
    g = s["info"]["gif"]
    assert s["info"]["motion"] and len(s["info"]["motion"]) <= charts.MAX_BYTES and g["plan"] == 0
    assert g["sig"] == core.SIG["tiers"][0]["m"] and g["events"]["m"] == 1 and g["frames"] > shot(None, motion="gif", comments=False)["info"]["gif"]["frames"]
    first = Image.open(io.BytesIO(s["info"]["motion"]))
    first.seek(0)
    png = Image.open(io.BytesIO(s["png"])).convert("RGB")
    d = ImageChops.difference(first.convert("RGB"), png).convert("L")
    assert d.point(lambda v: 255 if v > 40 else 0).histogram()[255] <= first.width * first.height * .002      # 帧 0 = 静态图


@pytest.mark.parametrize("tid", ["hf_twin_souls", "hf_lighthouse"])
def test_lean_gif_is_the_same_animation_as_pillows(tid, monkeypatch):
    """带称号层的卡的动图用 charts._gif_pack 写：和 Pillow 的 save_all 帧数相同、每帧时长相同、每帧合成出来逐像素相同、
    循环次数相同；只少了每帧一份和全局色表相同的局部色表（768 B × 帧数 − 1）。不带称号层的卡（开关开着也一样）不走它。
    线上的叠放路径（雷达不轮换）：帧数只剩扫光 + 主瞬间（twin_souls 37 帧、lighthouse 19 帧），下限按 NOTES §9 放到 > 1 帧。"""
    lean = shot(tid, motion="gif", comments=False)["info"]["motion"]
    monkeypatch.setattr(charts, "GIF_LEAN", False)
    ref = shot(tid, motion="gif", comments=False, cache=False)["info"]["motion"]
    a, b = Image.open(io.BytesIO(lean)), Image.open(io.BytesIO(ref))
    assert a.n_frames == b.n_frames > 1 and a.info.get("loop") == b.info.get("loop") == 0
    for i in range(a.n_frames):
        a.seek(i)
        b.seek(i)
        assert a.info.get("duration") == b.info.get("duration"), i
        assert ImageChops.difference(a.convert("RGBA"), b.convert("RGBA")).getbbox() is None, i
    assert len(ref) - len(lean) == 768 * (a.n_frames - 1)
    sizes = charts._gif_frame_bytes(lean)
    assert sizes and len(sizes) == a.n_frames and sum(sizes) + 1 == len(lean)          # 降档估算用的逐帧字节照样解析得出来
    monkeypatch.setattr(charts, "GIF_LEAN", True)
    monkeypatch.setattr(charts, "_gif_pack", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不带称号层的卡进了精简写法")))
    assert shot(None, motion="gif", comments=False, cache=False)["info"]["motion"]
    assert shot(H.OTHER["T2"], motion="gif", comments=False, cache=False)["info"]["motion"]


@pytest.mark.usefixtures("spin_on")                    # 旧的轮换路径（RADAR_SPIN，运维回滚时走它）：帧多，只跑一张
def test_lean_gif_is_the_same_animation_as_pillows_when_spinning(monkeypatch):
    lean = shot("hf_lighthouse", motion="gif", comments=False)["info"]["motion"]
    monkeypatch.setattr(charts, "GIF_LEAN", False)
    ref = shot("hf_lighthouse", motion="gif", comments=False, cache=False)["info"]["motion"]
    a, b = Image.open(io.BytesIO(lean)), Image.open(io.BytesIO(ref))
    assert a.n_frames == b.n_frames >= 40
    for i in range(a.n_frames):
        a.seek(i)
        b.seek(i)
        assert a.info.get("duration") == b.info.get("duration"), i
        assert ImageChops.difference(a.convert("RGBA"), b.convert("RGBA")).getbbox() is None, i
    assert len(ref) - len(lean) == 768 * (a.n_frames - 1)


def test_lean_gif_falls_back_to_pillow(monkeypatch, caplog):
    """精简写法出错 → 这张卡照 Pillow 的写法写出来（记一条 warning），不丢动图。"""
    ref = shot("hf_lighthouse", motion="gif", comments=False)["info"]["motion"]

    def boom(*a, **k):
        raise ValueError("boom")
    monkeypatch.setattr(charts, "_gif_image_data", boom)
    with caplog.at_level("WARNING"):
        got = shot("hf_lighthouse", motion="gif", comments=False, cache=False)["info"]["motion"]
    assert got and len(got) == len(ref) + 768 * (Image.open(io.BytesIO(ref)).n_frames - 1)
    assert any("精简写法" in r.getMessage() for r in caplog.records)


@pytest.mark.slow
@pytest.mark.parametrize("tid", FIVE)
@pytest.mark.usefixtures("spin_on")                    # 只有雷达轮换才有的行为（RADAR_SPIN，见 conftest.spin_on）：呼应 / 行内小动效挂在换人上
def test_gif_budgets(tid):
    """默认预算 1 MB：带称号层的卡不比 main 掉档（掉了就整张退回不带称号层的画法，记在 info["diamond"]）。
    放宽到 1.5 MB：钻石画布播最完整的一档（25 帧 × 80 ms、每次换人都呼应，一圈 ≥ 4 次事件）。"""
    for rep in ("win", "lose"):
        s, off = shot(tid, rep, motion="gif"), shot(tid, rep, motion="gif", on=False)
        mv = s["info"]["motion"]
        assert mv and len(mv) <= charts.MAX_BYTES
        assert s["info"]["gif"]["plan"] <= off["info"]["gif"]["plan"]
    if tid in DIAMOND:
        r = shot(tid, motion="gif", budget=core.SIG["rich_at"])
        g = r["info"]["gif"]
        assert len(r["info"]["motion"]) <= core.SIG["rich_at"] and g["plan"] == 0
        assert g["sig"] == core.SIG["rich"]["m"] and sum(g["events"].values()) >= 4


@pytest.mark.slow
@pytest.mark.parametrize("tid", FIVE)
def test_gif_budgets_stacked(tid):
    """雷达叠放（默认）：默认预算 1 MB 照样不比 main 掉档；放宽到 1.5 MB 时钻石画布的主瞬间播最完整的一档。呼应 / 行内小动效
    挂在雷达换人上，叠放以后不播（radar-stack NOTES §4，要不要接在主瞬间后面等设计定）：events 只有主瞬间那一次。"""
    for rep in ("win", "lose"):
        s, off = shot(tid, rep, motion="gif"), shot(tid, rep, motion="gif", on=False)
        mv = s["info"]["motion"]
        assert mv and len(mv) <= charts.MAX_BYTES
        assert s["info"]["gif"]["plan"] <= off["info"]["gif"]["plan"]
    if tid in DIAMOND:
        r = shot(tid, motion="gif", budget=core.SIG["rich_at"])
        g = r["info"]["gif"]
        assert len(r["info"]["motion"]) <= core.SIG["rich_at"] and g["plan"] == 0
        assert g["sig"] == core.SIG["rich"]["m"] and g["events"] == {"m": 1, "e": 0, "r": 0}, g


@pytest.mark.slow
def test_hard_line_drops_layers_rather_than_a_tier(caplog):
    """预算紧到带称号层的动图要掉档时：整张卡按开关关着重出，档不比 main 差，并且记日志、写进 info（不是悄悄丢）。"""
    off = shot("hf_dragon_robe", motion="gif", on=False)
    tight = len(off["info"]["motion"]) + 2000
    with caplog.at_level("INFO"):
        s = shot("hf_dragon_robe", motion="gif", budget=tight)
    assert s["info"]["motion"] and len(s["info"]["motion"]) <= tight
    if s["info"].get("diamond") == "dropped":
        assert s["png"] == off["png"] and any("不带钻石层" in r.getMessage() for r in caplog.records)
    else:
        assert s["info"]["gif"]["plan"] == 0


@pytest.mark.slow
def test_hard_line_asks_for_the_plain_card_before_walking_down(monkeypatch):
    """带称号层的卡第一次要掉出默认档时，先出不带层的那一张：它留在默认档 → 带层的不再往下一档一档编。
    编码次数：带层 1 次（+ 只减瞬间的档最多 2 次）+ 不带层 1 次（原来带层还要再编 1–2 次低档，白编）。"""
    off = shot("hf_dragon_robe", motion="gif", on=False, comments=False)
    tight = len(off["info"]["motion"]) + 2000
    calls = []
    enc = charts._gif_encode

    def spy(cv, plan, order, scale, kinds=None):
        calls.append((bool(getattr(cv, "diamond_layers", False)), scale))
        return enc(cv, plan, order, scale, kinds)
    monkeypatch.setattr(charts, "_gif_encode", spy)
    s = shot("hf_dragon_robe", motion="gif", budget=tight, comments=False, cache=False)
    assert s["info"].get("diamond") == "dropped" and s["info"]["motion"] == off["info"]["motion"]
    layered = [c for c in calls if c[0]]
    assert 1 <= len(layered) <= 3 and all(sc == charts.SCALE for _l, sc in layered) and len(calls) - len(layered) == 1, calls


# ---------------------------------------------------------------- 动图：雷达图例色签 / 叠图线的混色（GIF 调色板）
# 线上 bug（2026-12-28）：_semantic_rgb() 只给纯身份色 p1–p5 留了格，没置顶的人的图例色签是 _mix(身份色, .7, 底)、
# 叠图线是 _mix(身份色, rest_mix, 底)；面积小，中位切分把它们并进邻近的大色块（线上 14 张卡 11 张色签 ΔE2000 > 5，
# 最坏 hf_crowned 胜 · 英 ΔE 12）。charts._radar_keep 给这些混色各留一格。test_report_gif.test_gif_keeps_semantic_colours
# 只认和 token 完全相同的像素，所以漏了混色；这里按图例几何量。
# 卡：默认卡（快档，所有平台都跑）+ 慢档（hof-identity job）：默认卡英文 / 负局，每个名人堂称号当本队第一名的那张卡
# （开关关着 = 线上），以及钻石 / 宗师画布（开关打开）。
LEGEND_DE = 3.0                                            # CIEDE2000：≤ 2 看不出，> 5 在 3u 宽的色签上就能看出不是一个颜色
LEGEND_CARDS = ([pytest.param(None, "win", "zh", False, id="default-win-zh"),
                 pytest.param(None, "win", "en", False, id="default-win-en", marks=pytest.mark.slow),
                 pytest.param(None, "lose", "zh", False, id="default-lose-zh", marks=pytest.mark.slow)]
                + [pytest.param(t, "win", "en" if i % 2 else "zh", False, id=f"{t}-off", marks=pytest.mark.slow)
                   for i, t in enumerate(H.F.IDS)]
                + [pytest.param(t, "win", "zh", True, id=f"{t}-on", marks=pytest.mark.slow) for t in RD.CANVAS])


def _de(a: tuple, b: tuple) -> float:
    """两个 8 位 sRGB 色的 CIEDE2000（seamstress.palette 的实现，Sharma 2005）。"""
    from seamstress import palette as PAL
    return PAL.de2000(*(PAL.lab(tuple(PAL._lin(v / 255) for v in c[:3])) for c in (a, b)))


def _mode(im, box) -> tuple:
    return max(im.crop(box).getcolors(1 << 16))[1][:3]


def _pal_map(pal: list, c: tuple) -> tuple:
    """c 在这张 GIF 的色表里映射到的颜色（和编码时一样：Pillow 取 RGB 最近的那一格、不抖动）。"""
    p = Image.new("P", (1, 1))
    p.putpalette(pal)
    return Image.new("RGB", (1, 1), c[:3]).quantize(palette=p, dither=Image.Dither.NONE).convert("RGB").getpixel((0, 0))


@pytest.mark.parametrize("tid,rep,lang,on", LEGEND_CARDS)
@pytest.mark.usefixtures("spin_on")                    # 只有雷达轮换才有的行为（RADAR_SPIN，见 conftest.spin_on）
def test_gif_keeps_legend_mixes(tid, rep, lang, on):
    """GIF 第 0 帧和每个停留帧（每个人置顶的那一段）里：
    - 雷达图例每枚色签（内部众数色）和同一状态的全彩图（第 0 帧 = 导出图 cv.out）ΔE2000 ≤ 3；全彩图上的色签本身 = 设计值
      _mix(身份色, .7 + .3e, 底)（量的确实是色签，不是底）；
    - 每条叠图线的设计色 _mix(身份色, rest_mix + (1 − rest_mix)e, 底) 经这张 GIF 的色表映射后 ΔE2000 ≤ 3（所有帧共用一张
      色表，线芯的像素就落在这一格；细线抗锯齿、互相压，逐像素量不稳，所以量映射）。
    底 = radar_stack 画这一状态时画布的 face（spy 记下）。"""
    faces: dict = {}
    stack = charts.radar_stack

    def spy(cv, rows, axes, geo, emph, lang_):
        faces[tuple(sorted((k, round(v, 4)) for k, v in emph.items()))] = tuple(cv.face[:3])
        return stack(cv, rows, axes, geo, emph, lang_)
    charts.radar_cache_clear()                             # 每个雷达状态都真画一遍，spy 才记得到它的底
    charts.radar_stack = spy
    try:
        s = shot(tid, rep, on=on, lang=lang, motion="gif", cache=False)
    finally:
        charts.radar_stack = stack
    cv, gif = s["cv"], s["info"]["motion"]
    assert gif and cv.radar, "这张卡应该出带雷达的动图"
    rd = cv.radar
    gi = Image.open(io.BytesIO(gif))
    scale = gi.width / cv.w
    x0, y0, x1, y1 = rd["box"]
    rbox = (round(x0 * scale), round(y0 * scale), round(x0 * scale) + round((x1 - x0) * scale),
            round(y0 * scale) + round((y1 - y0) * scale))
    base = cv.out.convert("RGB")
    if base.size != gi.size:
        base = base.resize(gi.size, Image.LANCZOS)
    tops = [i for i, r in enumerate(rd["rows"]) if r["scored"]]
    src = charts._radar_states(cv, [{i: 1.0} for i in tops if i != rd["top"]], scale)      # 编码时画过的，缓存里取
    src = {i: src[((i, 1.0),)] for i in tops if i != rd["top"]}
    src[rd["top"]] = base.crop(rbox)                       # 首个置顶 = 导出图上的那一块（编码时也这样取）
    faces.setdefault(((rd["top"], 1.0),), tuple(cv.face[:3]))
    g, rows = rd["geo"], rd["rows"][:5]
    side = g.get("legend") == "side"
    cw, gap = (g["chip_w"], 5) if side else (g["lw"] / 5, 6)
    rest = charts.S["wide"]["dims"]["radar"]["rest_mix"]
    pal = gi.getpalette()                                  # 全局色表（所有帧共用，test_report_gif 卡着）
    bad, seen = [], set()
    for f in range(gi.n_frames):
        gi.seek(f)
        if f and gi.info.get("duration", 0) < 500:
            continue
        fr = gi.convert("RGB").crop(rbox)
        top = min(src, key=lambda i: ImageChops.difference(fr, src[i]).convert("L").resize((48, 48), Image.BOX).getextrema()[1])
        seen.add(top)
        face = faces[((top, 1.0),)]
        for i, r in enumerate(rows):
            e = 1.0 if i == top else 0.0
            col = charts._rgb(charts.S[r.get("color") or "p1"])
            x = g["lx"] + i * cw
            box = tuple(round(v * scale) for v in (x + 1.2 - x0, g["ly"] - .6 - y0, x + cw - gap - 1.2 - x0, g["ly"] + .6 - y0))
            want, got = _mode(src[top], box), _mode(fr, box)
            assert _de(want, charts._mix(col, .7 + .3 * e, face)) <= LEGEND_DE, (f, i, want)      # 量的是色签
            if _de(want, got) > LEGEND_DE:
                bad.append(f"帧 {f} 置顶 {top} 色签 {i}：{want} → {got} ΔE {_de(want, got):.1f}")
            if r["scored"]:
                lc = charts._mix(col, rest + (1 - rest) * e, face)
                m = _pal_map(pal, lc)
                if _de(lc, m) > LEGEND_DE:
                    bad.append(f"帧 {f} 置顶 {top} 线 {i}：{lc} → {m} ΔE {_de(lc, m):.1f}")
    assert len(seen) == len(tops) or len(seen) == 1, f"停留帧只置顶过 {sorted(seen)}（应该每个人都轮到）"
    assert not bad, f"{len(bad)} 处超过 ΔE {LEGEND_DE}：" + "；".join(bad[:8])


LINE_P90 = 3.0                                             # 叠图线（PNG 上离身份色 ΔE ≤ 2 的像素）GIF 第 0 帧和 PNG 的 ΔE2000，90 分位


def _stack_colour_check(png: bytes, gif: bytes, cv, face) -> list:
    """线上的叠放路径（雷达不轮换）：GIF 每个停留帧和第 0 帧里，
    - 图例每枚色签（内部众数色）和导出图 cv.out 上同一处 ΔE2000 ≤ 3；导出图上的色签本身 = 设计值：计分的人身份色原色，
      没计分的 _mix(身份色, .7, 底)；
    - 每条叠图线的身份色经这张 GIF 的色表映射后 ΔE2000 ≤ 3；
    - 逐像素：PNG 雷达框里离某个身份色 ΔE ≤ 2 的像素（线芯和压在上层面底下的线），GIF 第 0 帧同一像素和 PNG 的 ΔE2000
      90 分位 ≤ 3（评审 PR 183：hf_lighthouse 负局的 r13 卡 p3 线 90 分位 5.5，最大 8.9）。返回超标的条目。"""
    rd = cv.radar
    assert rd and rd["stack"], "这张卡应该走叠放"
    gi = Image.open(io.BytesIO(gif))
    scale = gi.width / cv.w
    x0, y0, x1, y1 = rd["box"]
    rbox = (round(x0 * scale), round(y0 * scale), round(x0 * scale) + round((x1 - x0) * scale),
            round(y0 * scale) + round((y1 - y0) * scale))
    base = cv.out.convert("RGB")
    if base.size != gi.size:
        base = base.resize(gi.size, Image.LANCZOS)
    src = base.crop(rbox)
    g, rows = rd["geo"], rd["rows"][:5]
    side = g.get("legend") == "side"
    cw, gap = (g["chip_w"], 5) if side else (g["lw"] / 5, 6)
    pal = gi.getpalette()
    bad = []
    for f in range(gi.n_frames):
        gi.seek(f)
        if f and gi.info.get("duration", 0) < 500:
            continue
        fr = gi.convert("RGB").crop(rbox)
        for i, r in enumerate(rows):
            col = charts._rgb(charts.S[r.get("color") or "p1"])
            x = g["lx"] + i * cw
            box = tuple(round(v * scale) for v in (x + 1.2 - x0, g["ly"] - .6 - y0, x + cw - gap - 1.2 - x0, g["ly"] + .6 - y0))
            want, got = _mode(src, box), _mode(fr, box)
            assert _de(want, col if r["scored"] else charts._mix(col, .7, face)) <= LEGEND_DE, (f, i, want)    # 量的是色签
            if _de(want, got) > LEGEND_DE:
                bad.append(f"帧 {f} 色签 {i}：{want} → {got} ΔE {_de(want, got):.1f}")
            if r["scored"] and f == 0:
                m = _pal_map(pal, col)
                if _de(col, m) > LEGEND_DE:
                    bad.append(f"线 {i}：{col} → {m} ΔE {_de(col, m):.1f}")
    gi.seek(0)
    pa = Image.open(io.BytesIO(png)).convert("RGB")
    if pa.size != gi.size:
        pa = pa.resize(gi.size, Image.LANCZOS)
    a, b = pa.crop(rbox), gi.convert("RGB").crop(rbox)
    from seamstress import palette as PAL
    lab: dict = {}

    def L(c):
        if c not in lab:
            lab[c] = PAL.lab(tuple(PAL._lin(v / 255) for v in c[:3]))
        return lab[c]
    have = [c for _n, c in a.getcolors(1 << 20)]
    pix = lambda im: zip(*[iter(im.tobytes())] * 3)        # noqa: E731（逐像素的 (r, g, b)）
    for i, r in enumerate(rows):
        if not r["scored"]:
            continue
        Lw = L(charts._rgb(charts.S[r.get("color") or "p1"]))
        near = {c for c in have if PAL.de2000(L(c), Lw) <= 2.0}
        ds = sorted(PAL.de2000(L(p), L(q)) for p, q in zip(pix(a), pix(b)) if p in near)
        if ds and ds[int(len(ds) * .9)] > LINE_P90:
            bad.append(f"线 {i}（{r.get('color')}）逐像素 90 分位 ΔE {ds[int(len(ds) * .9)]:.2f}（{len(ds)} 像素，最大 {ds[-1]:.1f}）")
    return bad


@pytest.mark.parametrize("tid,rep,lang,on", LEGEND_CARDS)
def test_gif_keeps_legend_and_line_colours_stacked(tid, rep, lang, on):
    """test_gif_keeps_legend_mixes 的叠放版（线上路径）：色签和线都是身份色原色，GIF 里 ΔE ≤ 3（见 _stack_colour_check）。"""
    faces: list = []
    stack = charts.radar_stack

    def spy(cv, rows, axes, geo, emph, lang_):
        faces.append(tuple(cv.face[:3]))
        return stack(cv, rows, axes, geo, emph, lang_)
    charts.radar_stack = spy
    try:
        s = shot(tid, rep, on=on, lang=lang, motion="gif", cache=False)
    finally:
        charts.radar_stack = stack
    assert s["info"]["motion"] and faces
    bad = _stack_colour_check(s["png"], s["info"]["motion"], s["cv"], faces[-1])
    assert not bad, f"{len(bad)} 处超过 ΔE {LEGEND_DE}：" + "；".join(bad[:8])


R13_TITLED = ([pytest.param("hf_lighthouse", 11, False, "zh", id="hf_lighthouse-lose-zh"),
               pytest.param("hf_couture", 3, True, "en", id="hf_couture-win-en")]
              + [pytest.param(t, 3 if w else 11, w, "en" if w else "zh", id=f"{t}-{'win' if w else 'lose'}", marks=pytest.mark.slow)
                 for t in FIVE for w in (True, False)])


@pytest.mark.parametrize("tid,seed,win,lang", R13_TITLED)
def test_r13_titled_card_gif_keeps_line_colours(tid, seed, win, lang, monkeypatch):
    """线上入口（postgame.card_bundle → r13 拼旗，称号皮肤当 inner）的名人堂第一名卡：同一套色签 / 线色检查。
    hf_lighthouse 负局中文是评审找到的那一张（GIF 和 PNG 两个量化器把压在面底下的线色各并各的格；charts._stack_png_tones）。"""
    import copy
    from seamstress import bets, postgame as P
    for k in ("SEAMSTRESS_REPORT_FLAG", "SEAMSTRESS_RADAR_SPIN"):
        monkeypatch.delenv(k, raising=False)
    rep = copy.deepcopy(H.rift(seed, win))
    rep.fame = {bets.default_pid_of(p): t for p, t in zip(P.squad(rep), [tid, None, None, None, None]) if t}
    keep: dict = {}
    framed, stack = charts._framed, charts.radar_stack

    def spy_framed(cv, *a, **k):
        keep["cv"] = cv
        return framed(cv, *a, **k)

    def spy(cv, rows, axes, geo, emph, lang_):
        keep["face"] = tuple(cv.face[:3])
        return stack(cv, rows, axes, geo, emph, lang_)
    monkeypatch.setattr(charts, "_framed", spy_framed)
    monkeypatch.setattr(charts, "radar_stack", spy)
    pk = P.card_bundle(rep, lang, {})
    cv = keep["cv"]
    assert getattr(cv, "flag", {}).get("tweak") == "r13" and pk["motion"]
    bad = _stack_colour_check(pk["card"], pk["motion"], cv, keep["face"])
    assert not bad, f"{len(bad)} 处超过：" + "；".join(bad[:8])
