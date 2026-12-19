"""名人堂分层战报 ③a 期（钻石档试点，第 2 轮）：峡谷之星 / 灵魂羁绊 / 远古之怒 的四层——胶囊母题、自己那一行的装饰、
第一名时的钻石画布（底色 + 金属外框 + 页眉旗尾 / 接缝 + 称号自己的构造）、动图里的标志性瞬间。

量的东西：
- 开关（report_diamond.ENABLED，默认关）：关着时任何出图都不进钻石画法，PNG / GIF 和 origin/main 逐字节相同；
- 哪些卡不碰钻石画法（无称号 / 黑铁 / 铂金 / 宗师 / 非试点钻石 / 竖版 / 本机小窗 / 斗魂）；
- 三个称号各自的构造在不在、是不是只换了颜色；装饰离字 ≥ 1u；金色规则；搭档规则；
- 出错怎么退（画布 → 铂金画法 → 默认卡；行装饰只退那一行；瞬间的某一帧出错 → 不播瞬间、雷达和扫光照常）；
- 动图：时间线（一圈时长不变）、第 0 帧 = 静态图的落定状态、每帧动多少、1 MB 上限、掉档时整张卡退回不带钻石层。
只用 Pillow（CI 不装 numpy）。夹具同 test_report_skin：r210_sim seed 3 胜、seed 5 负；斗魂 / 大乱斗用 ws3_games。"""
from __future__ import annotations

import hashlib
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import ws3_games as G  # noqa: E402
from seamstress import bets, charts, fame_catalog as F, postgame as P, report_diamond as RD, report_skin as RS, title_visual as V  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageChops, ImageFilter, features  # noqa: E402

DEFAULT_SWITCH = RD.ENABLED                                # 模块刚导入时的值（下面的夹具会把它打开）
PILOT = ("hf_couture", "hf_twin_souls", "hf_dragon_robe")
TIER_OF = {t: V.TITLES[t].tier for t in V.TITLES}
OTHER = {x: next(t for t in F.IDS if TIER_OF[t] == x and t not in PILOT) for x in V.TIERS}     # 每档一个非试点称号
DIMS = {"dims": True, "me_mark": False}                    # Discord 横版整卡
LONG = ["Thunderlord Malzahar", "xX Shadow Reaper Xx", "Bartholomew the 3rd", "Quintessential Mid", "NoFlashNoProblem77"]
# 钻石画法的全部入口（开关关着 / 不该碰的卡：一个都调不到）
DRAW = ("ground", "frame", "seam", "head_tail", "structure", "row_under", "row_deco", "capsule_motif", "tag_slot", "under_box")
NAVY = charts._rgb(charts.S["surface3"])[:3]
K = charts.SCALE


def rift(seed: int, win: bool):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def mode(seed: int, m: str):
    rep = G.game(seed, m)
    P.assign_titles(rep)
    for i, p in enumerate(rep.players):
        p.puuid = p.puuid or f"pu-{i}"
    return rep


@pytest.fixture(scope="module")
def reps():
    return {"win": rift(3, True), "lose": rift(5, False), "arena": mode(3, "CHERRY"), "aram": mode(7, "ARAM")}


@pytest.fixture(autouse=True)
def switch_on(monkeypatch):
    """试点的出图和测试都在开关打开时跑；要测「关着」的用例自己再关掉。"""
    monkeypatch.setattr(RD, "ENABLED", True)


def equip(rep, fames: list) -> dict:
    return {bets.default_pid_of(p): t for p, t in zip(P.squad(rep), fames) if t}


def rows_of(rep, fames, lang="zh", names=None):
    scope = "all" if rep.mode == "CHERRY" else "mine"
    rows = charts.rank_rows_from_report(rep, scope, lang, fame=equip(rep, fames) if fames else None)
    if names:
        rows = [dict(r, name=n) if n else r for r, n in zip(rows, names)]
    return rows


def render(rep, fames, lang="zh", layout="wide", info=None, skin=None, names=None, motion="", rows=None, comments=True, **kw):
    """→ (png, rows)。skin=None：按行上的称号选皮（和 postgame.card_bundle 一样）。kw 默认 = Discord 横版整卡。"""
    rows = rows if rows is not None else rows_of(rep, fames, lang, names)
    budget = kw.pop("gif_budget", None)
    kw = kw or DIMS
    curve = None if rep.mode in ("CHERRY", "ARAM") else P.curve_of(rep)
    png = charts.render_card(rows, charts.head_from_report(rep, lang), lang, curve, layout, info if info is not None else {},
                             comments=comments, motion=motion, skin=(RS.skin_for(rows) or False) if skin is None else skin,
                             gif_budget=budget, **kw)
    return png, rows


@pytest.fixture
def canvases(monkeypatch):
    """每次出卡的画布（charts._result_mark 被调时记下；整卡重画时最后一张才是导出的那张）。"""
    cvs = []
    mark0 = charts._result_mark

    def mark(cv, *a):
        cvs.append(cv)
        return mark0(cv, *a)
    monkeypatch.setattr(charts, "_result_mark", mark)
    return cvs


def boom(*a, **k):
    raise RuntimeError("x")


def _u(box, k=K):
    return tuple(round(v * k) for v in box)


def _sha(b) -> str:
    return hashlib.sha256(b or b"").hexdigest()[:16]


def _frames(gif: bytes) -> list:
    im = Image.open(io.BytesIO(gif))
    out = []
    for i in range(im.n_frames):
        im.seek(i)
        out.append((im.convert("RGB"), im.info.get("duration", 0)))
    return out


def _moved(a, b, w=291, thr=24) -> int:
    """两帧在 Discord 桌面预览宽度（291 px）下有多少像素变了（任一通道差 ≥ thr 级；REVIEW 必改 3 的量法）。"""
    size = (w, round(a.height * w / a.width))
    d = ImageChops.difference(a.resize(size, Image.LANCZOS), b.resize(size, Image.LANCZOS))
    r, g, bl = d.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v >= thr else 0).histogram()[255]


def _slot(cv, row):
    return next(s for s in cv.row_slots if s["row"]["name"] == row["name"])


FAMS = {"hf_couture": ["hf_couture"], "hf_twin_souls": ["hf_twin_souls", None, None, "hf_twin_souls"], "hf_dragon_robe": ["hf_dragon_robe"]}


# ================================================================ 开关（PM 12-19 第 3 条）
# origin/main cd085ed 上同样的调用出的图的 sha256 前 16 位（PNG, GIF）：tests 里的 render(rep, 称号, motion="gif")，
# seed 3 胜 / seed 5 负。字体栅格化和 zlib 跟着环境走，所以只在记下它们的那个环境（Linux + 下面这组版本）里逐字节比；
# 别的环境（CI 的 Windows / macOS）跳过这一条，由 test_switch_off_never_reaches_diamond 兜着。
MAIN_ENV = ("linux", "13.0.0", "2.14.3", "1.3")
MAIN_SHA = {
    "win-none": ("2f076d950c724e6c", "2a3b6d1d9ba23bd8"),
    "win-platinum": ("da71b4f79562f3e9", "e6994e8423134e1e"),
    "win-couture": ("f539abd6c700b362", "da1d58c75426c15e"),
    "win-twin": ("58398cf304280ea5", "3d5f0045e0c2ceb9"),
    "win-dragon": ("3ffbfea2f8c476d5", "c692c63f1fcdfab1"),
    "win-row": ("1aa2729b0441f72e", "2102b578118d123e"),
    "lose-none": ("ab2b7d0dbd216842", "f8a1d62d3ea9e6ba"),
    "lose-platinum": ("9ba79e97ad8cb82f", "a4ac6c88dd5e0c28"),
    "lose-couture": ("ec373b595d388115", "7070134e18839fcf"),
    "lose-twin": ("1ef6a1d94ff7aecf", "968e9284abeb61ac"),
    "lose-dragon": ("e3d523aecde7a1ff", "db147fcec48890e0"),
    "lose-row": ("8e671d47a5158639", "bb13e5f626bad5ba"),
}
SWITCH_CASES = {"none": None, "platinum": [OTHER["T2"]], "couture": ["hf_couture"], "twin": ["hf_twin_souls", None, "hf_twin_souls"],
                "dragon": ["hf_dragon_robe"], "row": [None, "hf_couture", "hf_twin_souls", "hf_dragon_robe"]}


GIF_CASES = ("none", "platinum", "couture")                  # 这三张连 GIF 一起比；其余只比 PNG（GIF 在下一条和 main 的摘要比）


def test_switch_is_off_by_default():
    """钻石层不得早于宗师上线：模块常量默认关，只有一个读法（enabled()）；suspended() 里按关着算。"""
    assert DEFAULT_SWITCH is False
    assert RD.enabled() is True
    with RD.suspended():
        assert RD.enabled() is False and not RS.Skin("hf_couture").diamond and RD.row_plan([{"fame": "hf_couture", "scored": True}]) == {}
    assert RD.enabled() is True and RS.Skin("hf_couture").diamond


@pytest.mark.parametrize("which", ["win", "lose"])
def test_switch_off_never_reaches_diamond(reps, monkeypatch, which):
    """开关关着：无称号 / 铂金 / 试点钻石持有者（第一名、非第一名）的 PNG 和 GIF 都一步不进钻石画法——入口全换成抛错，
    出图逐字节不变；试点钻石第一名的卡 = 同一称号的铂金画法；info 里没有钻石层的任何键。"""
    monkeypatch.setattr(RD, "ENABLED", False)
    rep = reps[which]
    base = {}
    for name, fam in SWITCH_CASES.items():
        info: dict = {}
        png, _ = render(rep, fam, info=info, motion="gif" if name in GIF_CASES else "")
        assert png and (info["motion"] if name in GIF_CASES else True)
        assert "diamond" not in info and not {"sig", "echo", "sig_error"} & set(info.get("gif") or {})
        base[name] = (png, info.get("motion"))
    for tid, name in (("hf_couture", "couture"), ("hf_dragon_robe", "dragon")):
        assert render(rep, SWITCH_CASES[name], skin=RS.Skin(tid, plain=True))[0] == base[name][0]
    for fn in DRAW:
        monkeypatch.setattr(RD, fn, boom)
    for name, fam in SWITCH_CASES.items():
        info = {}
        png, _ = render(rep, fam, info=info, motion="gif" if name in GIF_CASES else "")
        assert (png, info.get("motion")) == base[name], name


@pytest.mark.parametrize("which", ["win", "lose"])
def test_switch_off_is_byte_identical_to_main(reps, monkeypatch, which):
    """开关关着：PNG 和 GIF 与 origin/main 逐字节相同（无称号、铂金、三个试点钻石第一名、三个试点钻石都不是第一名）。"""
    env = (sys.platform, PIL.__version__, features.version("freetype2"), features.version("zlib"))
    if env != MAIN_ENV:
        pytest.skip(f"main 的参考摘要是在 {MAIN_ENV} 上记的，这里是 {env}")
    monkeypatch.setattr(RD, "ENABLED", False)
    rep = reps[which]
    for name, fam in SWITCH_CASES.items():
        info: dict = {}
        png, _ = render(rep, fam, info=info, motion="gif")
        assert (_sha(png), _sha(info["motion"])) == MAIN_SHA[f"{which}-{name}"], name


# ================================================================ 注册表（REVIEW 必改 15）
def test_registries_cover_every_pilot():
    """每个试点称号在每张表里都有一项：母题 / 金属（title_visual.DIAMOND）、底布材质、族线迹、页眉旗尾、接缝、画布构造。"""
    assert set(RD.PILOT) == set(PILOT) == set(V.DIAMOND) == set(RD.CANVAS) == set(RD.SEAM)
    assert {V.TITLES[t].family for t in PILOT} == {"rally", "bond", "epic"}
    for tid in PILOT:
        t = V.TITLES[tid]
        assert t.tier == "T1" and t.material in RD.GROUND and set(RD.GROUND[t.material]) == {"win", "lose"}
        assert V.DIAMOND[tid]["motif"] in RD.MOTIF and callable(RD.MOTIF[V.DIAMOND[tid]["motif"]]["draw"])
        assert V.DIAMOND[tid]["metal"] in RD.METAL
        assert t.family in RD.STITCH and V.HEADER[t.family] in RD.HEAD_TAIL
        assert callable(RD.CANVAS[tid]["build"]) and set(RD.CANVAS[tid]) <= {"under", "build", "lane", "foot"}
        assert RS.Skin(tid).diamond and not RS.Skin(tid, plain=True).diamond
        fb = RS.Skin(tid).fallback()
        assert fb is not None and not fb.diamond and fb.tid == tid and fb.fallback() is None
    assert len({V.DIAMOND[t]["motif"] for t in PILOT}) == 3 and len({V.DIAMOND[t]["metal"] for t in PILOT}) == 3
    assert not RS.Skin(OTHER["T1"]).diamond and not RS.Skin(OTHER["T0"]).diamond and not RS.Skin(OTHER["T2"]).diamond
    assert V.DIAMOND["hf_couture"]["inlay"] == (0xFF, 0xE6, 0xA8)             # 峡谷之星：冷铂金 + 淡金嵌线（REVIEW 必改 8）


def test_unknown_kind_raises(reps, monkeypatch):
    """表里没有的种类直接抛错（不悄悄用默认值）；出图时由外面那一层接住：这一枚胶囊退回纯文字，整卡照出。"""
    monkeypatch.setitem(V.DIAMOND, "hf_couture", dict(V.DIAMOND["hf_couture"], motif="nope", metal="tin"))
    with pytest.raises(KeyError):
        RD.motif_of("hf_couture")
    with pytest.raises(KeyError):
        RD.metal("hf_couture", False)
    with pytest.raises(KeyError):
        RD.STITCH["blade"]
    with pytest.raises(KeyError):
        RD.ground_base(OTHER["T2"], False) if V.TITLES[OTHER["T2"]].material not in RD.GROUND else RD.GROUND["nope"]
    assert render(reps["win"], [None, "hf_couture"])[0]


def test_pilot_check_failure_means_not_pilot(monkeypatch):
    """report_diamond 读不了（导入 / 开关出错）= 不是试点：皮肤按铂金画法，不抛。"""
    monkeypatch.setattr(RD, "enabled", boom)
    assert RS._pilot("hf_couture") is False and not RS.Skin("hf_couture").diamond
    assert charts._row_plan([{"fame": "hf_couture", "scored": True}]) == {}


# ================================================================ 不该变的卡
@pytest.mark.parametrize("which", ["win", "lose", "aram", "arena"])
def test_other_titles_are_untouched_with_switch_on(reps, monkeypatch, which):
    """开关开着：无称号 / 黑铁 / 铂金 / 宗师 / 非试点钻石的卡和开关关着时逐字节相同，一步不进钻石画法。"""
    rep = reps[which]
    sets = [None, [OTHER["T2"], OTHER["T1"], OTHER["T0"], OTHER["T3"], OTHER["T1"]]]
    if which == "win":
        sets += [[OTHER[x]] for x in V.TIERS]
    on = [render(rep, f)[0] for f in sets]
    assert all(on)
    with monkeypatch.context() as m:
        m.setattr(RD, "ENABLED", False)
        assert [render(rep, f)[0] for f in sets] == on
    for name in DRAW:
        monkeypatch.setattr(RD, name, boom)
    assert [render(rep, f)[0] for f in sets] == on


@pytest.mark.parametrize("tid", PILOT)
def test_tall_local_and_arena_fall_back_to_platinum(reps, monkeypatch, tid):
    """钻石层只做 Discord 横版整卡：竖版（不换皮）、本机小窗（不带维度条 / 不画字标）、斗魂 → 同一称号的铂金画法
    （逐字节 = Skin(tid, plain=True) / 开关关着出的那张），一步都不进钻石画法，也没有行装饰和胶囊母题。"""
    rep = reps["win"]
    fam = [tid, None, tid]
    cases = {"tall": dict(layout="tall", **DIMS), "local": {"dims": False}, "local-dims-nomark": {"dims": True, "mark": False},
             "nomark": dict(DIMS, mark=False)}
    base = {k: render(rep, fam, **kw)[0] for k, kw in cases.items()}
    plat = {k: render(rep, fam, skin=RS.Skin(tid, plain=True), **kw)[0] for k, kw in cases.items()}
    ar = render(reps["arena"], [tid])[0]
    with monkeypatch.context() as m:
        m.setattr(RD, "ENABLED", False)
        off = {k: render(rep, fam, **kw)[0] for k, kw in cases.items()}
        ar_off = render(reps["arena"], [tid])[0]
        ar_plat = render(reps["arena"], [tid], skin=RS.Skin(tid, plain=True))[0]
    for name in DRAW:
        monkeypatch.setattr(RD, name, boom)
    for k, kw in cases.items():
        assert render(rep, fam, **kw)[0] == base[k], k
        assert base[k] == plat[k] == off[k], k                 # 就是铂金画法
    assert ar and render(reps["arena"], [tid])[0] == ar == ar_off == ar_plat      # 斗魂 = 铂金画法那张图
    assert base["tall"] == render(rep, None, layout="tall", **DIMS)[0]      # 竖版：和无称号逐字节相同


# ================================================================ 第三层：钻石画布（第一名）
def _structure_box(cv, tid):
    """这个称号的构造占的那一块（u）。"""
    if tid == "hf_couture":
        return cv.plate["box"]
    if tid == "hf_twin_souls":
        return cv.rope["box"]
    return cv.hem["box"]


@pytest.mark.parametrize("which", ["win", "lose", "aram"])
@pytest.mark.parametrize("tid", PILOT)
def test_canvas_has_a_structure_of_its_own(reps, canvases, monkeypatch, tid, which):
    """钻石画布 = 底色 + 金属外框 + 称号自己的构造，胜 / 负 / 大乱斗都有：
    - 底色对默认藏青 ΔE 胜 ≥ .04、负 ≥ .03（REVIEW 必改 2），平涂；
    - 构造不是换色：盖住页眉以后，和「同一张卡不画构造」相比，构造那一块里至少 12 % 的像素明暗变了（不只是色相）；
      三个称号的构造在卡上三个不同的位置（第一名整行 / 左页边 + 两条评分条 / 卡底）；
    - 远古之怒的卡比铂金高出一截下摆；标志性瞬间的协议（Moment）记在画布上。"""
    rep = reps[which]
    fam = FAMS[tid]
    png, rows = render(rep, fam)
    cv = canvases[-1]
    lose = RS.lost(cv.head)
    assert cv.skin["diamond"] and cv.ground["tid"] == tid and cv.diamond_layers and cv.frame_line_off
    base = RD.ground_base(tid, lose)
    assert cv.ground["base"] == base and RD.delta_e(base, NAVY) >= (.03 if lose else .04)
    out = cv.out.convert("RGB")
    box = _structure_box(cv, tid)
    assert isinstance(cv.sig, RD.Moment) and cv.sig.tid == tid and cv.sig.tiers == RD.SIG["tiers"]
    plat_h = Image.open(io.BytesIO(render(rep, fam, skin=RS.Skin(tid, plain=True))[0])).height
    assert out.height - plat_h == (round(RD.HEM["foot"] * K) if tid == "hf_dragon_robe" else 0)
    # 不画构造的同一张卡（底色、外框、页眉照旧）
    with monkeypatch.context() as m:
        m.setitem(RD.CANVAS, tid, dict(RD.CANVAS[tid], build=lambda *a, **k: None, under=None))
        render(rep, fam)
    bare = canvases[-1].out.convert("RGB")
    assert bare.size == out.size
    d = ImageChops.difference(out.convert("L"), bare.convert("L")).point(lambda v: 255 if v >= 10 else 0)
    below = _u((0, RS.HEAD["h"] + 4, cv.w, out.height / K))                 # 盖住页眉
    sb = _u(box)
    sb = (sb[0], max(sb[1], below[1]), sb[2], sb[3])
    area = (sb[2] - sb[0]) * (sb[3] - sb[1])
    hit = d.crop(sb).histogram()[255]
    assert hit / area >= .12, (hit, area)
    assert hit >= 9000                                                          # 至少 1000 u²（第 1 轮整张卡加的都是细边）
    # 构造之外、页眉以下：和不画构造的那张逐像素相同（构造不往别处洒东西）
    rest = d.crop(below)
    rest.paste(0, (sb[0] - 3 - below[0], sb[1] - 3 - below[1], sb[2] + 3 - below[0], sb[3] + 3 - below[1]))
    for s in cv.row_slots:                                                      # 行装饰（评分条线迹的抗锯齿随行底色变）不算
        rb = _u(s["box"])
        rest.paste(0, (rb[0] - below[0] - 3, rb[1] - below[1] - 3, rb[2] - below[0] + 3, rb[3] - below[1] + 3))
    assert rest.getbbox() is None


def test_structures_sit_in_three_different_places(reps, canvases):
    """三个称号的构造不在同一个地方：铭牌 = 第一名整行；绳 = 左页边一竖条，跨两个人的行；下摆 = 卡底整条。"""
    rep = reps["win"]
    boxes = {}
    for tid in PILOT:
        render(rep, FAMS[tid])
        cv = canvases[-1]
        boxes[tid] = (_structure_box(cv, tid), cv)
    plate, cvp = boxes["hf_couture"]
    rope, cvr = boxes["hf_twin_souls"]
    hem, cvh = boxes["hf_dragon_robe"]
    first = cvp.row_slots[0]["box"]
    assert plate[2] - plate[0] >= 290 and abs(plate[1] - first[1]) <= 3 and abs(plate[3] - first[3]) <= 3
    assert rope[3] - rope[1] >= 2.5 * (first[3] - first[1]) and rope[0] < charts.S["wide"]["margin"][0]
    assert hem[2] - hem[0] >= cvh.w - 2 * RD.FW - 2 and hem[1] >= cvh.row_slots[-1]["box"][3]


def test_dragon_without_room_has_no_hem(reps, canvases, monkeypatch):
    """卡已经顶到高度上限、留不出下摆：不画下摆、没有瞬间，卡照出（底色、外框、接缝还在）。"""
    rep = reps["win"]
    plat_h = Image.open(io.BytesIO(render(rep, ["hf_dragon_robe"], skin=RS.Skin("hf_dragon_robe", plain=True))[0])).height
    monkeypatch.setitem(charts.S["wide"]["dims"], "max_h", plat_h // K + 5)
    png, _ = render(rep, ["hf_dragon_robe"])
    cv = canvases[-1]
    assert png and Image.open(io.BytesIO(png)).height == plat_h
    assert cv.skin["diamond"] and not hasattr(cv, "hem") and not hasattr(cv, "sig")


# ---------------------------------------------------------------- 搭档规则（PM 12-19 第 4 条）
def test_partner_rule(reps):
    """灵魂羁绊牵谁：行上的搭档字段指的人在本队 → 他；否则本队另一个羁绊族称号的人；都没有 → 不牵（没有「第二名」这种兜底）。"""
    rep = reps["win"]
    rows = rows_of(rep, ["hf_twin_souls", None, None, "hf_twin_souls"])
    own = RS.owner_row(rows)
    assert own is rows[0] and RD.partner_row(rows, own) is rows[3]
    rows[0]["partner"] = rows[2]["key"]
    assert RD.partner_row(rows, own) is rows[2]                              # 搭档字段优先
    rows[0]["partner"] = "nobody-on-this-team"
    assert RD.partner_row(rows, own) is rows[3]                              # 那个人不在本队 → 看羁绊族
    solo = rows_of(rep, ["hf_twin_souls", "hf_couture", OTHER["T2"]])
    assert RD.partner_row(solo, solo[0]) is None                             # 第二名戴的是别的称号：不牵
    bond = next(t for t in F.IDS if V.TITLES[t].family == "bond" and t != "hf_twin_souls")
    mixed = rows_of(rep, ["hf_twin_souls", None, bond])
    assert RD.partner_row(mixed, mixed[0]) is mixed[2]                       # 另一个羁绊族称号也算


def test_rope_ties_the_two_score_bars(reps, canvases):
    """有搭档：绳从页眉沿左页边垂下来，在两个人评分条的高度各分一股接到评分条起点；经过的行，页边让给绳（不画布边）。"""
    rep = reps["win"]
    png, rows = render(rep, ["hf_twin_souls", None, None, "hf_twin_souls"])
    cv = canvases[-1]
    geo = cv.rope["geo"]
    so, sm = _slot(cv, rows[0]), _slot(cv, rows[3])
    assert cv.rope["mate"]["name"] == rows[3]["name"] and not hasattr(cv, "rope_eye")
    assert abs(geo["ya"] - so["bar"][3]) <= 1 and abs(geo["yb"] - sm["bar"][3]) <= 1
    assert geo["x"] < charts.S["wide"]["margin"][0] and all(abs(e - so["bar"][0]) <= 1 for e in geo["ends"])
    assert [s["deco"]["edge"] for s in (so, sm)] == [False, False]


def test_no_partner_keeps_the_rope_in_the_header(reps, canvases, monkeypatch):
    """没有搭档：绳只走页眉，绳头在字标右边收成一个绳圈；页眉以下没有一根牵到别人行上的绳（和不画构造的那张比，
    页眉 + 第一名自己那一行以外逐像素相同）；动图照样有瞬间。"""
    rep = reps["win"]
    fam = ["hf_twin_souls", "hf_couture", OTHER["T2"]]
    info: dict = {}
    png, rows = render(rep, fam, info=info, motion="gif")
    cv = canvases[-1]
    assert cv.rope["mate"] is None and "geo" not in cv.rope and cv.rope_eye
    assert cv.rope["box"][3] <= RS.HEAD["h"] + RD.ROPE["w"] + 2               # 绳圈在页眉里
    out = cv.out.convert("RGB")
    with monkeypatch.context() as m:
        m.setitem(RD.CANVAS, "hf_twin_souls", dict(RD.CANVAS["hf_twin_souls"], build=lambda *a, **k: None))
        render(rep, fam)
    d = ImageChops.difference(out, canvases[-1].out.convert("RGB"))
    assert d.crop(_u((0, RS.HEAD["h"] + RD.ROPE["w"] + 2, cv.w, out.height / K))).getbbox() is None
    assert d.getbbox() is not None
    g = info["gif"]
    assert info["motion"] and len(info["motion"]) <= P.IMG_MAX and g["plan"] == 0 and g["sig"] == RD.SIG["tiers"][0]["m"], g


# ---------------------------------------------------------------- 金色规则（REVIEW 必改 6）
def test_gold_rule():
    """评分条 / 布边 / 绳的主体色离金色（= 本队该维最高）太近（OKLab ΔE < .15 或色相差 < 40°）→ 主体改用称号的 ink，
    accent 只留在端点。远古之怒胜负都触发；峡谷之星不触发。"""
    gold = RD.GOLD
    assert RD.GOLD_NEAR == {"de": .15, "hue": 40.0}
    assert RD.gold_like(gold) and RD.gold_like((232, 190, 110)) and not RD.gold_like((119, 183, 244))
    assert RD.gold_like((200, 170, 60))                                       # ΔE 够远但色相差 < 40°：也算
    for lose in (False, True):
        tok = RS.tokens("hf_dragon_robe", lose)
        rc = RD.row_colors(tok)
        assert RD.gold_like(tok["accent"]) and rc["near_gold"] and rc["body"] == tuple(tok["ink"]) and rc["end"] == tuple(tok["accent"])
        tok = RS.tokens("hf_couture", lose)
        rc = RD.row_colors(tok)
        assert not rc["near_gold"] and rc["body"] == tuple(tok["accent"])
        for tid in PILOT:
            tok = RS.tokens(tid, lose)
            rc = RD.row_colors(tok)
            assert rc["body"] == tuple(tok["ink"] if RD.gold_like(tok["accent"]) else tok["accent"]), (tid, lose)
            cols = RD._rope_cols(tok)
            assert cols["body"] == rc["body"] and cols["second"] == rc["second"]         # 绳和评分条线迹走同一条规则
        for c in RD.hem_colors(RS.tokens("hf_dragon_robe", lose), lose):               # 下摆：大面积的深铜 / 褐，离金色都远
            assert RD.delta_e(c, gold) >= .2


@pytest.mark.parametrize("which", ["win", "lose"])
def test_dragon_row_is_not_a_gold_bar(reps, canvases, monkeypatch, which):
    """远古之怒那一行的评分条线迹（端点以外）里没有一个像素落在金色附近（ΔE < .08）：不会被读成「本队该维最高」。"""
    rep = reps[which]
    png, rows = render(rep, [None, None, "hf_dragon_robe"])
    cv = canvases[-1]
    s = _slot(cv, rows[2])
    a, xe, _b, sy = s["bar"]
    strip = cv.out.convert("RGB").crop(_u((a, sy - 2.5, xe - RD.ROW["end"] - 1, sy + 3)))
    near = sum(n for n, c in strip.getcolors(strip.width * strip.height) if RD.delta_e(c, RD.GOLD) < .08)
    assert near == 0
    ink = tuple(RS.tokens("hf_dragon_robe", RS.lost(cv.head))["ink"])
    assert any(RD.delta_e(c, ink) < .03 for _n, c in strip.getcolors(strip.width * strip.height))


# ---------------------------------------------------------------- 对比度（每个称号 × 胜负）
@pytest.mark.parametrize("tid", PILOT)
def test_contrast_on_diamond_ground(tid):
    """换了底色以后重新量（WCAG）：正文 ≥ 12、次要文字（muted）≥ 4.5、置顶雷达线 / 领先曲线 / 称号 accent ≥ 3、ink ≥ 4.5。
    峡谷之星的铭牌：受光面上的字、星旗上的名次数字和身份色条同样过线。"""
    text, muted = charts._rgb(charts.S["text"])[:3], charts._rgb(charts.S["muted"])[:3]
    for lose in (False, True):
        base = RD.ground_base(tid, lose)
        tok = RS.tokens(tid, lose)
        assert V.contrast(text, base) >= 12 and V.contrast(muted, base) >= 4.5
        assert V.contrast(charts._rgb(charts.S["team_us"])[:3], base) >= 3
        assert V.contrast(tok["ink"], base) >= 4.5 and V.contrast(tok["accent"], base) >= 3
        assert all(v % 4 == 0 for v in base)                                   # 落在动图调色板的格子上（平涂不抖）
        if tid == "hf_couture":
            face = RD.plate_face(tid, lose)
            assert V.contrast(text, face) >= 9 and V.contrast(muted, face) >= 4.5
            assert V.contrast(RD.GOLD, face) >= 4.5 and RD.delta_e(face, base) >= .05     # 牌面看得出抬起来了


# ================================================================ 第二层：自己那一行的装饰（不是第一名也有）
def _deco_pair(reps, canvases, monkeypatch, fames, which="win", names=None, lang="zh"):
    """同一份行：带行装饰 / 胶囊母题 vs 都不画 → (带的导出图, 不带的导出图, 带的那张画布, 胶囊框列表, rows)。"""
    rep = reps[which]
    caps = []
    motif0 = RD.capsule_motif

    def motif(cv, lay, X0, Y0, X1, Y1, tok):
        caps.append((X0, Y0, X1, Y1))
        return motif0(cv, lay, X0, Y0, X1, Y1, tok)
    monkeypatch.setattr(RD, "capsule_motif", motif)
    png, rows = render(rep, fames, names=names, lang=lang)
    cv = canvases[-1]
    with monkeypatch.context() as m:
        m.setattr(RD, "row_deco", lambda *a, **k: None)
        m.setattr(RD, "capsule_motif", lambda *a, **k: None)
        render(rep, fames, names=names, lang=lang)
    return cv.out.convert("RGB"), canvases[-1].out.convert("RGB"), cv, caps, rows


def _clearance_ok(a, b, holes, u=1.0) -> bool:
    """a 比 b 多画的装饰（差 ≥ 40 级的像素）离 b 里的字形墨迹（亮像素，外扩 u）有没有重叠。holes = 不算字的框（评分条 / 胶囊）。"""
    ink = b.convert("L").point(lambda v: 255 if v > 150 else 0)
    for h in holes:
        ink.paste(0, h)
    r = round(u * K)
    ink = ink.filter(ImageFilter.MaxFilter(2 * r + 1))
    deco = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v >= 40 else 0)
    return ImageChops.multiply(deco, ink).getbbox() is None


@pytest.mark.parametrize("which", ["win", "lose"])
@pytest.mark.parametrize("tid", PILOT)
def test_row_decoration_without_canvas(reps, canvases, monkeypatch, tid, which):
    """戴试点钻石但不是第一名（第一名没称号 → 默认卡）：那一行有评分条线迹 + 端点母题、行左缘的布边、名字后的记号，
    胶囊尖角里有母题；装饰全在这一行的行框和它左边的页边里，不越行；离字形墨迹 ≥ 1u；字和维度条的像素一个都没动。"""
    a, b, cv, caps, rows = _deco_pair(reps, canvases, monkeypatch, [None, None, tid], which)
    assert RS.skin_for(rows) is None and getattr(cv, "ground", None) is None and not hasattr(cv, "sig")
    assert RD.row_plan(rows) == {id(rows[2]): "full"}
    slot = _slot(cv, rows[2])
    d = ImageChops.difference(a, b)
    x0, y0, x1, y1 = slot["box"]
    box = _u((0, y0, x1, y1))
    box = (box[0], box[1] - 2, box[2] + 2, box[3] + 2)
    assert d.getbbox() is not None
    outside = d.copy()
    outside.paste((0, 0, 0), box)
    assert outside.getbbox() is None                                           # 不越行
    assert len(caps) == 1 and slot["deco"] == {"mode": "full", "mark": slot["deco"]["mark"], "edge": True}
    # 四样都在：评分条线迹、端点、布边、名字后的记号
    aa, xe, _b, sy = slot["bar"]
    assert d.crop(_u((aa + 2, sy - 2, xe - 4, sy + 3))).getbbox() is not None
    assert d.crop(_u((xe - 3, sy, xe + 3, sy + 5))).getbbox() is not None
    ex = RD.ROW["edge_x"]
    assert d.crop(_u((ex - 2.5, y0 + 4, ex + 2.5, y1 - 4))).getbbox() is not None
    mx, my = slot["deco"]["mark"]
    assert abs(mx - (slot["name_end"] + RD.ROW["mark_gap"] + RD.ROW["mark"])) < .01
    assert d.crop(_u((mx - 3, my - 3, mx + 3, my + 3))).getbbox() is not None
    # 离字 ≥ 1u（评分条那一道和胶囊框不算字）
    holes = [_u((0, sy - 1.2, cv.w, sy + 1.2))] + [_u((c[0] - 1, c[1] - 1, c[2] + 1, c[3] + 1)) for c in caps]
    assert _clearance_ok(a, b, holes)
    # 维度条（数据）不改
    dx0, dy0, dx1, dy1 = slot["dims"]
    assert d.crop(_u((dx0, dy0, dx1, dy1))).getbbox() is None


def test_owner_row_is_not_plainer_than_others(reps, canvases, monkeypatch):
    """REVIEW 必改 7：画布主人自己那一行的装饰面积不能比别人的行少（峡谷之星第一名 + 远古之怒第三名）。"""
    rep = reps["win"]
    fam = ["hf_couture", None, "hf_dragon_robe"]
    render(rep, fam)
    cv = canvases[-1]
    out = cv.out.convert("L")
    with monkeypatch.context() as m:
        m.setattr(RD, "row_deco", lambda *a, **k: None)
        m.setattr(RD, "capsule_motif", lambda *a, **k: None)
        m.setitem(RD.CANVAS, "hf_couture", dict(RD.CANVAS["hf_couture"], build=lambda *a, **k: None, under=None))
        render(rep, fam)
    d = ImageChops.difference(out, canvases[-1].out.convert("L")).point(lambda v: 255 if v >= 10 else 0)
    px = [d.crop(_u((0, s["box"][1], s["box"][2], s["box"][3]))).histogram()[255] for s in cv.row_slots]
    assert px[0] >= 3 * px[2] > 0 and px[1] == 0


def test_short_score_bar_survives(reps, canvases):
    """评分很低、条短到放不下一针（< 4u）：画一小截实心条 + 端点，条不会消失（第 1 轮的 bug 2）。"""
    rep = reps["win"]
    for tid in PILOT:
        rows = rows_of(rep, [None, None, tid])
        span = charts.S["wide"]["col_r"] - charts.S["wide"]["content_x"]
        short = [t / 100 for t in range(0, 600) if 0 < span * (charts._disp(t / 100) - 3.0) / 13.0 < 4.0]
        assert len(short) >= 3
        for total in (short[0], short[len(short) // 2], short[-1]):
            rows[2] = dict(rows[2], total=total)
            png, _ = render(rep, None, rows=rows)
            cv = canvases[-1]
            s = _slot(cv, rows[2])
            a, xe, _b, sy = s["bar"]
            assert 0 < xe - a < 4.5, (xe - a)
            out = cv.out.convert("RGB")
            body = RD.row_colors(RS.tokens(tid, False))["body"]
            strip = out.crop(_u((a - .3, sy - 1, max(xe, a + .7), sy + 2.2)))
            assert any(RD.delta_e(c, body) < .06 for _n, c in strip.getcolors(strip.width * strip.height)), (tid, total)
            end = out.crop(_u((xe - 3, sy - 1.5, xe + 3, sy + 5)))
            assert len(end.getcolors(end.width * end.height)) > 8                 # 端点母题在


@pytest.mark.parametrize("which", ["win", "lose"])
def test_long_name_mark_moves_to_the_margin(reps, canvases, monkeypatch, which):
    """名字太长、后面放不下记号（英文长名 + 两行胶囊，第 1 轮 30 行里 29 行没有记号）：记号挪到这一行的左页边、名字那一层的
    高度。规则：记号不挤字；页边被别的东西占着（灵魂羁绊的绳 / 峡谷之星的星旗）或这一行是安静版 → 这一行不画记号。"""
    for tid in PILOT:
        a, b, cv, caps, rows = _deco_pair(reps, canvases, monkeypatch, [None, None, tid], which, names=LONG, lang="en")
        s = _slot(cv, rows[2])
        mx, my = s["deco"]["mark"]
        assert mx < charts.S["wide"]["margin"][0] and abs(my - s["name_cy"]) < .01, (tid, mx)
        d = ImageChops.difference(a, b)
        assert d.crop(_u((mx - 3, my - 3, mx + 3, my + 3))).getbbox() is not None
    # 短名：就在名字后面
    a, b, cv, caps, rows = _deco_pair(reps, canvases, monkeypatch, [None, None, "hf_couture"], which)
    assert _slot(cv, rows[2])["deco"]["mark"][0] > charts.S["wide"]["content_x"]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_capsule_motif_stays_in_the_tips(reps, canvases, monkeypatch, lang):
    """胶囊母题只画在两头的尖角里，离字的左 / 右缘 ≥ 0.9u（实际留 1.2u；英文两行的胶囊尖角更深、字更靠边，也一样）。"""
    rep = reps["win"]
    lays = []
    motif0 = RD.capsule_motif

    def motif(cv, lay, X0, Y0, X1, Y1, tok):
        lays.append((lay, (X0, Y0, X1, Y1)))
        return motif0(cv, lay, X0, Y0, X1, Y1, tok)
    monkeypatch.setattr(RD, "capsule_motif", motif)
    monkeypatch.setattr(RD, "row_deco", lambda *a, **k: None)
    fam = [None, "hf_couture", "hf_twin_souls", "hf_dragon_robe"]
    render(rep, fam, lang=lang, names=LONG if lang == "en" else None)
    a = canvases[-1].out.convert("RGB")
    monkeypatch.setattr(RD, "capsule_motif", lambda *a_, **k_: None)
    render(rep, fam, lang=lang, names=LONG if lang == "en" else None)
    d = ImageChops.difference(a, canvases[-1].out.convert("RGB")).convert("L").point(lambda v: 255 if v > 8 else 0)   # 缩小的拖尾不算
    assert len(lays) == 3 and (lang == "zh" or any(len(lay["lines"]) == 2 for lay, _b in lays))
    for lay, (X0, Y0, X1, Y1) in lays:
        assert d.crop(_u((X0, Y0, X1, Y1))).getbbox() is not None
        text = _u((X0 + lay["left"] - .3, Y0, X1 - lay["right"] + .3, Y1))
        assert d.crop(text).getbbox() is None, lay["lines"]
        d.paste(0, _u((X0 - 1, Y0, X1 + 1, Y1)))              # 母题压在尖角的轮廓线上：缩小后最多带出去 1u
    assert d.getbbox() is None                               # 母题不出胶囊框


def test_three_decorated_rows_go_quiet(reps, canvases, monkeypatch):
    """防杂：≥ 3 行带装饰 → 非画布主人的行只留评分条线迹 + 端点（没有布边和记号）；2 行时都是完整版。"""
    rep = reps["win"]
    rows = rows_of(rep, ["hf_couture", "hf_twin_souls", None, "hf_dragon_robe"])
    assert list(RD.row_plan(rows).values()) == ["full", "quiet", "quiet"]
    rows2 = rows_of(rep, ["hf_couture", None, "hf_dragon_robe"])
    assert list(RD.row_plan(rows2).values()) == ["full", "full"]
    rows3 = rows_of(rep, [None, "hf_couture", "hf_twin_souls", "hf_dragon_robe"])
    assert list(RD.row_plan(rows3).values()) == ["quiet", "quiet", "quiet"]   # 第一名没戴：三行都安静
    a, b, cv, caps, rows = _deco_pair(reps, canvases, monkeypatch, ["hf_couture", "hf_twin_souls", None, "hf_dragon_robe"])
    d = ImageChops.difference(a, b)
    for i in (1, 3):
        slot = _slot(cv, rows[i])
        assert slot["deco"] == {"mode": "quiet", "mark": None, "edge": False}
        _a, _xe, bx, sy = slot["bar"]
        row = d.crop(_u(slot["box"]))
        off = _u(slot["box"])
        keep = Image.new("L", row.size, 255)
        strip = _u((0, sy - 3.2, cv.w, sy + 5.4))
        keep.paste(0, (0, strip[1] - off[1], row.width, strip[3] - off[1]))
        for c in caps:
            cb = _u((c[0] - 1, c[1] - 1, c[2] + 1, c[3] + 1))
            keep.paste(0, (cb[0] - off[0], cb[1] - off[1], cb[2] - off[0], cb[3] - off[1]))
        assert ImageChops.multiply(row.convert("L"), keep).getextrema()[1] == 0, i
        assert d.crop(strip).getbbox() is not None


@pytest.mark.parametrize("which", ["win", "lose", "aram"])
@pytest.mark.parametrize("tid", PILOT)
def test_canvas_decoration_keeps_clear_of_text(reps, canvases, monkeypatch, tid, which):
    """钻石画布上后画的东西（接缝、绳、下摆、刻度、行装饰、胶囊母题）离字形墨迹 ≥ 1u：和「只有底色 + 外框 + 行底」的同一张卡比。
    最坏组合（英文长名、5 枚胶囊、三种行装饰）也一样。"""
    rep = reps[which]
    others = [t for t in PILOT if t != tid]
    for fam, lang, names in ((FAMS[tid], "zh", None), ([tid, others[0], OTHER["T0"], others[1], OTHER["T2"]], "en", LONG)):
        caps = []
        motif0 = RD.capsule_motif

        def motif(cv, lay, X0, Y0, X1, Y1, tok, _c=caps, _f=motif0):
            _c.append((X0, Y0, X1, Y1))
            return _f(cv, lay, X0, Y0, X1, Y1, tok)
        with monkeypatch.context() as m:
            m.setattr(RD, "capsule_motif", motif)
            render(rep, fam, lang=lang, names=names)
        cv = canvases[-1]
        a = cv.out.convert("RGB")
        with monkeypatch.context() as m:
            m.setattr(RD, "row_deco", lambda *a_, **k_: None)
            m.setattr(RD, "capsule_motif", lambda *a_, **k_: None)
            m.setattr(RD, "seam", lambda cv_, *a_, **k_: setattr(cv_, "seam_spans", []))
            m.setitem(RD.CANVAS, tid, dict(RD.CANVAS[tid], build=lambda *a_, **k_: None))
            render(rep, fam, lang=lang, names=names)
        b = canvases[-1].out.convert("RGB")
        assert a.size == b.size
        holes = [_u((0, s["bar"][3] - 1.2, cv.w, s["bar"][3] + 1.2)) for s in cv.row_slots if s.get("deco")]
        holes += [_u((c[0] - 1, c[1] - 1, c[2] + 1, c[3] + 1)) for c in caps]
        mk = cv.mark
        f = 1 / (charts.SS * 1.0)
        holes.append((0, 0, round((mk["pos"][0] + mk["img"].width) * f) + 2, round((mk["pos"][1] + mk["img"].height) * f) + 2))  # 结果字标（外发光）不是正文
        assert _clearance_ok(a, b, holes), (tid, which, lang)


def test_row_decoration_error_only_that_row(reps, canvases, monkeypatch):
    """一行的装饰画到一半出错：只有这一行回到没装饰的样子，别的行照常带装饰，整卡照出。"""
    rep = reps["win"]
    fam = [None, "hf_couture", None, "hf_dragon_robe"]
    good, plain, cv, _caps, rows = _deco_pair(reps, canvases, monkeypatch, fam)
    deco0 = RD.row_deco

    def flaky(cv_, slot, mode_, lose):
        deco0(cv_, slot, mode_, lose)                       # 先画完再抛：回滚的是画了一半的那一行
        if slot["row"]["name"] == rows[1]["name"]:
            raise RuntimeError("x")
    monkeypatch.setattr(RD, "row_deco", flaky)
    png, _ = render(rep, fam)
    assert png
    out = canvases[-1].out.convert("RGB")
    monkeypatch.setattr(RD, "capsule_motif", lambda *a, **k: None)
    render(rep, fam)                                        # 同样出错、但不画胶囊母题：和 plain 比行框
    nocap = canvases[-1].out.convert("RGB")
    bad, ok = _slot(cv, rows[1]), _slot(cv, rows[3])
    assert nocap.crop(_u(bad["box"])).tobytes() == plain.crop(_u(bad["box"])).tobytes()
    assert out.crop(_u(ok["box"])).tobytes() == good.crop(_u(ok["box"])).tobytes()
    # 排布本身出错：这张卡不画行装饰，照出
    monkeypatch.setattr(RD, "row_plan", boom)
    assert render(rep, fam)[0]


# ================================================================ 出错怎么退
@pytest.mark.parametrize("where,which", [("ground", "win"), ("ground", "lose"), ("frame", "win"), ("seam", "lose"),
                                         ("structure", "win"), ("head_tail", "lose")])
def test_canvas_error_falls_back_to_platinum(reps, monkeypatch, where, which):
    """钻石画布任何一步出错 → 整卡按同一称号的铂金画法重画（逐字节 = 直接用铂金画法出的那张）；铂金也出错 → 默认卡。"""
    rep = reps[which]
    tid = "hf_dragon_robe"
    fam = [tid, None, "hf_couture"]
    plat = render(rep, fam, skin=RS.Skin(tid, plain=True))[0]
    dia = render(rep, fam)[0]
    assert plat and dia and plat != dia
    monkeypatch.setattr(RD, where, boom)
    assert render(rep, fam)[0] == plat
    monkeypatch.setattr(RS, "_tag", boom)                   # 铂金画法也坏了
    assert render(rep, fam)[0] == render(rep, fam, skin=False)[0]


def test_row_under_error_rolls_back_the_plate(reps, canvases, monkeypatch):
    """峡谷之星的铭牌（画在第一名那一行的字底下）出错：把画了一半的那一块回滚，这一行照普通行画，卡照出、仍是钻石画布。"""
    rep = reps["win"]
    under0 = RD.row_under

    def flaky(cv, slot, mode_, lose):
        under0(cv, slot, mode_, lose)
        raise RuntimeError("x")
    monkeypatch.setattr(RD, "row_under", flaky)
    png, rows = render(rep, ["hf_couture"])
    cv = canvases[-1]
    assert png and cv.skin["diamond"]
    s = cv.row_slots[0]
    spot = cv.out.convert("RGB").crop(_u((200, s["box"][1] + 2, 204, s["box"][1] + 5)))       # 名字和总分之间的空底
    assert spot.getcolors() == [(spot.width * spot.height, RD.ground_base("hf_couture", False))]


def test_capsule_motif_error_falls_back_to_text(reps, monkeypatch):
    """胶囊母题出错：这一枚退回纯文字（同 ② 期胶囊出错的退法），整卡照出。"""
    rep = reps["win"]
    monkeypatch.setattr(RD, "capsule_motif", boom)
    png, rows = render(rep, [None, "hf_couture"])
    assert png
    with monkeypatch.context() as m:
        m.setattr(RD, "row_deco", lambda *a, **k: None)
        a = render(rep, [None, "hf_couture"])[0]
        m.setattr(RS, "capsule", boom)
        assert render(rep, [None, "hf_couture"])[0] == a


# ================================================================ 动图
def _moment(**kw):
    base = dict(tid="x", patches=lambda kind, p, scale: [], mate=None, **{n: RD.SIG[n] for n in RD._MOMENT_SIG})
    base.update(kw)
    return RD.Moment(**base)


def test_sig_plan_timeline():
    """标志性瞬间怎么排进时间线：首帧永远是静态图；主瞬间在第一名那一段里、字标扫完再停 gap 之后；呼应紧挨在雷达转回
    第一名的过渡帧之前；一圈时长在任何一档、任何人数下都不变（第 1 轮的 bug 3），没有一帧的时长 ≤ 0。"""
    sg = _moment()
    for n in (2, 3, 4, 5):
        for tr in (4, 2):
            for sweeps in (1, 2):
                plan = charts.spin_plan(n, tr, sweeps, 18, True)
                total = sum(d for _e, _t, d in plan)
                for cfg in list(RD.SIG["tiers"]) + [RD.SIG["rich"]]:
                    out = charts.sig_plan(plan, cfg, sg)
                    if cfg is None:
                        assert out is plan
                        continue
                    assert sum(d for _e, _t, d in out) == total, (n, tr, sweeps, cfg)
                    assert all(d > 0 for _e, _t, d in out)
                    assert out[0][1] is None or charts._sig_key(out[0][1]) is None      # 首帧不是瞬间帧
                    keys = [charts._sig_key(t) for _e, t, _d in out]
                    main = [i for i, k in enumerate(keys) if k and k[0] == "m"]
                    echo = [i for i, k in enumerate(keys) if k and k[0] == "e"]
                    assert len(main) == cfg["m"] and main == list(range(main[0], main[0] + cfg["m"]))
                    assert [keys[i][1] for i in main] == [j / (cfg["m"] + 1) for j in range(1, cfg["m"] + 1)]
                    assert all(out[i][0] == {0: 1.0} and out[i][2] == cfg["step"] for i in main)
                    sweep_end = max(i for i, (_e, t, _d) in enumerate(out[:main[0]]) if t is not None)
                    assert sum(d for _e, _t, d in out[sweep_end + 1:main[0]]) >= sg.gap   # 扫光 → 停 → 瞬间
                    assert out[main[-1] + 1][0] == {0: 1.0} and out[main[-1] + 1][2] >= sg.tail
                    if cfg["echo"] == "owner":
                        assert len(echo) == sg.echo_n and echo[-1] + 1 < len(out)
                        assert len(out[echo[-1] + 1][0]) == 2 and 0 in out[echo[-1] + 1][0]      # 紧接着就是转回第一名的过渡帧
                    elif cfg["echo"] == "every":
                        assert len(echo) == sg.echo_n * n
                    else:
                        assert not echo
    # 停留太短放不下：那一项不排，时长仍不变；没有雷达轮换（只有字标）的卡原样
    short = [({0: 1.0}, None, 500), ({0: 1.0}, .5, 40), ({0: 1.0}, None, 700), ({0: .5, 1: .5}, None, 60), ({1: 1.0}, None, 300),
             ({1: .5, 0: .5}, None, 60)]
    out = charts.sig_plan(short, RD.SIG["tiers"][0], sg)
    assert out == short
    only_mark = [(None, None, 1000), (None, .5, 40), (None, None, 3000)]
    assert charts.sig_plan(only_mark, RD.SIG["tiers"][0], sg) is only_mark
    assert charts._sig_key(.5) is None and charts._sig_key(None) is None and charts._sig_key(("sig", "m", .25)) == ("m", .25)


@pytest.mark.parametrize("which", ["win", "lose"])
@pytest.mark.parametrize("tid", PILOT)
def test_gif_plays_the_moment(reps, canvases, tid, which):
    """带钻石画布的动图：主瞬间 + 呼应都播、雷达过渡帧不减（tr = 4）、一圈 25 s 不变、≤ 1 MB（postgame.IMG_MAX 不放宽）；
    第 0 帧 = 静态 PNG（落定状态，不是擦掉重画）；瞬间的每一帧都真的在动（没有死帧），在 291 px 预览宽度下中位 ≥ 150 px；
    播完回到落定状态。"""
    rep = reps[which]
    info: dict = {}
    png, rows = render(rep, FAMS[tid], info=info, motion="gif")
    g = info["gif"]
    plain: dict = {}
    with RD.suspended():
        render(rep, FAMS[tid], info=plain, motion="gif")
    cfg = RD.SIG["tiers"][0]
    assert png and info["motion"] and len(info["motion"]) <= P.IMG_MAX == charts.MAX_BYTES == 1048576, g
    assert "diamond" not in info
    assert (g["plan"], g["sig"], g["echo"], g["tr"]) == (0, cfg["m"], "owner", 4) and plain["gif"]["plan"] == 0, g
    assert g["loop_ms"] == plain["gif"]["loop_ms"] == 25000
    fs = _frames(info["motion"])
    assert sum(d for _f, d in fs) == g["loop_ms"]
    # 第 0 帧 = 静态图
    b = Image.open(io.BytesIO(png)).convert("RGBA")
    d = ImageChops.difference(fs[0][0], b.convert("RGB")).convert("L")
    d = ImageChops.multiply(d, b.getchannel("A").point(lambda v: 255 if v > 250 else 0))
    assert d.getextrema()[1] <= 90
    # 瞬间帧：时长 = step 的那些帧
    sig = [i for i, (_f, dur) in enumerate(fs) if dur == cfg["step"]]
    assert len(sig) == cfg["m"] + RD.SIG["echo_n"]                              # 每一帧都是独立的一帧（和前一帧相同的会被并掉）
    main = sig[:cfg["m"]]
    moved = [_moved(fs[i - 1][0], fs[i][0]) for i in main]
    assert sorted(moved)[len(moved) // 2] >= 150 and min(moved) >= 40, moved
    assert min(_moved(fs[i - 1][0], fs[i][0]) for i in sig[cfg["m"]:]) >= 40
    # 播完回到落定状态：瞬间之后的那一帧（停留）和瞬间之前的那一帧逐像素相同
    assert ImageChops.difference(fs[main[0] - 1][0], fs[main[-1] + 1][0]).getbbox() is None
    # 称号 accent（接缝 / 评分条线迹这些细线）在调色板里原样留着一格
    tok = RS.tokens(tid, RS.lost(canvases[-1].head))
    assert tuple(tok["accent"]) in {c for _n, c in fs[0][0].getcolors(fs[0][0].width * fs[0][0].height)}


@pytest.mark.parametrize("tid", PILOT)
def test_moment_starts_and_ends_at_the_settled_state(reps, canvases, tid):
    """瞬间作用在落定状态上：进度贴近 0 / 1 时每一小块和静态图的同一块几乎相同，中段明显不同；小块都在卡内。"""
    rep = reps["win"]
    render(rep, FAMS[tid])
    cv = canvases[-1]
    out = cv.out.convert("RGB")

    def off(kind, p):
        worst = 0
        for (x, y), im in cv.sig.patches(kind, p, K):
            assert x >= 0 and y >= 0 and x + im.width <= out.width and y + im.height <= out.height
            d = ImageChops.difference(im.convert("RGB"), out.crop((x, y, x + im.width, y + im.height))).convert("L")
            worst = max(worst, d.point(lambda v: 255 if v >= 24 else 0).histogram()[255])
        return worst
    for kind in ("m", "e"):
        mid = max(off(kind, p) for p in (.3, .5, .7))
        assert mid >= 600, (kind, mid)
        assert off(kind, .002) <= mid * .12 and off(kind, .998) <= mid * .12, (kind, off(kind, .002), off(kind, .998), mid)


def test_moment_frame_error_keeps_radar_and_sweep(reps, canvases, monkeypatch):
    """瞬间的某一帧画不出来（第 1 轮的 bug 1：整张动图没了）：这张卡不播瞬间，雷达轮换和字标扫光照常，GIF = 不排瞬间的那张。"""
    rep = reps["win"]
    plain: dict = {}
    with monkeypatch.context() as m:
        m.setattr(RD, "SIG", dict(RD.SIG, tiers=(None,)))
        render(rep, ["hf_dragon_robe"], info=plain, motion="gif")
    structure0 = RD.structure

    def flaky(cv, *a, **k):
        structure0(cv, *a, **k)
        good = cv.sig.patches

        def patches(kind, p, scale):
            if kind == "m" and p > .5:
                raise RuntimeError("x")
            return good(kind, p, scale)
        cv.sig = _moment(tid=cv.sig.tid, patches=patches)
    monkeypatch.setattr(RD, "structure", flaky)
    info: dict = {}
    png, _ = render(rep, ["hf_dragon_robe"], info=info, motion="gif")
    g = info["gif"]
    assert png and info["motion"] and g["sig_error"] is True
    assert (g["sig"], g["echo"], g["plan"], g["tr"]) == (0, None, 0, 4), g
    assert g["frames"] == plain["gif"]["frames"] and g["loop_ms"] == plain["gif"]["loop_ms"]
    assert info["motion"] == plain["motion"]


def test_moment_tiers_drop_before_radar(reps):
    """体积卡得紧时：先减标志性瞬间（呼应 → 帧数 → 不播），雷达过渡帧这时还没动；不播时卡停在静态图的落定状态上。"""
    rep = reps["win"]
    full: dict = {}
    render(rep, ["hf_couture"], info=full, motion="gif")
    assert full["gif"]["sig"] == RD.SIG["tiers"][0]["m"] and full["gif"]["encodes"] == 1
    tight: dict = {}
    png, _ = render(rep, ["hf_couture"], info=tight, motion="gif", gif_budget=len(full["motion"]) - 2000, **DIMS)
    g = tight["gif"]
    assert tight["motion"] and len(tight["motion"]) <= len(full["motion"]) - 2000, g
    assert g["plan"] == 0 and g["tr"] == full["gif"]["tr"] and g["echo"] is None and g["encodes"] <= 3, g
    assert "diamond" not in tight


def test_gif_budget_is_a_parameter(reps):
    """动图的字节上限是编码路径的参数（PM 12-19：只用来量 2 MB 能换来什么）；默认仍是 1 MB，postgame.IMG_MAX 不动。
    2 MB：用更密的一档（主瞬间帧数翻倍、每次雷达换人都呼应）。"""
    assert P.IMG_MAX == charts.MAX_BYTES == 1048576 and RD.SIG["rich_at"] == 2 * 1048576
    rep = reps["win"]
    rich: dict = {}
    png, _ = render(rep, ["hf_dragon_robe"], info=rich, motion="gif", gif_budget=2 * 1048576, **DIMS)
    g = rich["gif"]
    assert rich["motion"] and len(rich["motion"]) <= 2 * 1048576
    assert (g["sig"], g["echo"], g["plan"], g["loop_ms"]) == (RD.SIG["rich"]["m"], "every", 0, 25000), g


def test_diamond_layers_never_cost_a_tier(reps, monkeypatch):
    """硬线（PM 12-19 第 2 条）：带钻石层的卡动图掉出默认档，而不带钻石层的同一张卡留在默认档 → 整张卡用不带钻石层的那一遍
    （PNG / GIF = 开关关着出的），info["diamond"] = "dropped"；两遍一样差 → 保留钻石层。"""
    rep = reps["win"]
    off: dict = {}
    with RD.suspended():
        png_off, _ = render(rep, ["hf_couture"], info=off, motion="gif")
    real = charts._motion_gif

    def squeezed(cv, budget=charts.MAX_BYTES):
        data, gi = real(cv, budget)
        if getattr(cv, "diamond_layers", False):
            gi = dict(gi, plan=1)
        return data, gi
    monkeypatch.setattr(charts, "_motion_gif", squeezed)
    info: dict = {}
    png, _ = render(rep, ["hf_couture"], info=info, motion="gif")
    assert info["diamond"] == "dropped" and png == png_off and info["motion"] == off["motion"] and info["gif"]["plan"] == 0
    # 行装饰（不是第一名）也算钻石层
    info = {}
    png, _ = render(rep, [None, "hf_couture"], info=info, motion="gif")
    assert info["diamond"] == "dropped" and info["gif"]["plan"] == 0
    # 不带钻石层也一样掉档：保留钻石层的那一张
    monkeypatch.setattr(charts, "_motion_gif", lambda cv, budget=charts.MAX_BYTES: (lambda r: (r[0], dict(r[1], plan=1)))(real(cv, budget)))
    info = {}
    png, _ = render(rep, ["hf_couture"], info=info, motion="gif")
    assert "diamond" not in info and png != png_off and info["gif"]["plan"] == 1


def test_radar_cache_key_follows_ground(reps, canvases):
    """雷达状态缓存的键带底色：同一局同一组行，默认卡和钻石画布的雷达不共用（底色不同）。"""
    rep = reps["win"]
    render(rep, None)
    k0 = charts.radar_cache_key(canvases[-1], K)
    render(rep, ["hf_couture"])
    k1 = charts.radar_cache_key(canvases[-1], K)
    render(rep, ["hf_dragon_robe"])
    k2 = charts.radar_cache_key(canvases[-1], K)
    assert k0[-1] is None and k1[-1][:3] == ("diamond", "hf_couture", False) and k2[-1][:3] == ("diamond", "hf_dragon_robe", False)
    assert len({k0, k1, k2}) == 3
