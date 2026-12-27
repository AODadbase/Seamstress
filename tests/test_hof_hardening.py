"""名人堂 ③ 期加固（seamstress-design/hof-report-skins/phase3/hardening/HARDENING.md）：常驻的那一部分。

- 随机逐字节对照（L5）：tests/tools/hof_fuzz.py 的 200 组随机数据，同一分支上「开关关着」和「report_diamond 整包不在」
  出的 PNG / 动图 / info 逐项相同（PM 12-22 起的阻塞项）。和 main 上冻结的参照（tests/fixtures/hof_fuzz_main.json，CI 现场冻结）
  的对比只出报告、不判红绿（tests.yml 的 hof-identity 贴进 job summary）。开关关着时钻石层的钩子不起作用：test_diamond_off_inert。
- 随机暴力（L3）：另 100 组随机数据开关打开（手动触发 Tests 勾 full_brute 跑 200 组），过 tests/tools/hof_brute.check 的全部不变量（字不出画布、对比度、
  称号层离字 ≥ 1u、体积 ≤ IMG_MAX、尺寸、动图结构、档位不比关着差、不走退路）。
- 量法自检：故意弄坏一处（字压在装饰上 / 字和底同色 / 字出画布 / 超体积），检查器必须报出来（变异检查）。
- 故障注入（L5）：report_diamond 每个绘制入口抛一次异常、整包 / 单个画法文件导不进来、字体文件缺失：图照出、有日志、
  画布级的故障、以及主角行的版式 / 字底下的面 / 名次组合出错（HARDENING.md F1 / F2，已修），整张卡回到开关关着的样子。
大规模（2,000 组、500 张连续、对抗清单全集）的跑法在 tests/tools/，命令见 HARDENING.md。"""
from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "tools"), HERE, os.path.join(HERE, "..")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PIL = pytest.importorskip("PIL")

import hof_brute as B  # noqa: E402
import hof_faults as FT  # noqa: E402
import hof_fuzz as F  # noqa: E402
import hof_identity as H  # noqa: E402
from seamstress import charts, postgame as P, report_diamond as RD  # noqa: E402
from seamstress.report_diamond import core  # noqa: E402

# PR 上跑 100 组（PM 12-21：CI 时间减半）；打开开关之前手动触发 Tests 工作流、勾 full_brute 跑完整 200 组
# （SEAMSTRESS_HOF_BRUTE_N=200）。必须是 10 的倍数（分 10 段跑）。
BRUTE_SEED0 = 910000
BRUTE_N = int(os.environ.get("SEAMSTRESS_HOF_BRUTE_N") or 100)
assert BRUTE_N > 0 and BRUTE_N % 10 == 0, BRUTE_N


@pytest.fixture(autouse=True)
def _restore():
    old = (RD.ENABLED, RD.OWN_ROW, dict(RD.OWN_ROW_BY_TITLE))
    keep = core.KEEP.set(False)
    yield
    # 雷达状态帧缓存（charts._RADAR_CACHE，180 s）：量法自检里换掉了 _Type.draw 出的卡会把「字挪过」的雷达帧留在缓存里，
    # 之后 180 s 内同一队同一组数据的卡直接拿它——故障注入那几条比动图字节时，参照和结果一张命中一张没命中就对不上
    charts._RADAR_CACHE.clear()
    RD.ENABLED, RD.OWN_ROW = old[0], old[1]
    RD.OWN_ROW_BY_TITLE.clear()
    RD.OWN_ROW_BY_TITLE.update(old[2])
    core.KEEP.reset(keep)


# ---------------------------------------------------------------- L5：随机逐字节对照（关着 = 包不在）
def test_fuzz_generator_is_deterministic_and_covers_the_matrix():
    """同一个种子两次生成同样的输入；200 组里五种版式、四种模式、钻石 / 铂金 / 黑铁 / 宗师 / 已下架 id、中英文都有。"""
    a, b = F.build(12345), F.build(12345)
    assert json.dumps(a["desc"], default=str) == json.dumps(b["desc"], default=str)
    assert [r["name"] for r in a["rows"]] == [r["name"] for r in b["rows"]]
    seen = {"layout": set(), "mode": set(), "lang": set(), "fame": set(), "result": set()}
    tiers = F.titles()
    tier_of = {t: k for k, v in tiers.items() for t in v}
    for s in range(BRUTE_SEED0, BRUTE_SEED0 + 200):
        d = F.build(s)["desc"]
        seen["layout"].add(d["layout"])
        seen["mode"].add(d["mode"])
        seen["lang"].add(d["lang"])
        seen["result"].add(d["result"])
        seen["fame"].update("canvas" if t in F.CANVAS else tier_of.get(t, "retired" if t else "none") for t in d["fames"])
    assert seen["layout"] == {"wide", "tall", "local", "arena", "classic"}
    assert seen["mode"] == {"CLASSIC", "ARAM", "URF", "CHERRY"}
    assert seen["lang"] == {"zh", "en"} and {"win", "lose"} <= seen["result"]
    assert {"canvas", "T3", "T2", "T1", "T0", "retired", "none"} <= seen["fame"]


def _selfdiff(n: int, seed0: int, tmp, extra_env=None) -> tuple:
    """同一份代码，a = 开关关着、b = report_diamond 整包导不进来（tests/tools/hof_identity_fuzz.py run --block-b）。→ (退出码, 摘要)。"""
    log = str(tmp / "selfdiff")
    cmd = [sys.executable, os.path.join(HERE, "tools", "hof_identity_fuzz.py"), "run", "--a", os.path.join(HERE, ".."),
           "--b", os.path.join(HERE, ".."), "--block-b", "--n", str(n), "--seed0", str(seed0), "--jobs", "2", "--log", log]
    env = dict(os.environ, **(extra_env or {}))
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=3600)
    try:
        with open(os.path.join(log, "summary.json"), encoding="utf-8") as f:
            return p.returncode, json.load(f), p.stderr[-2000:]
    except OSError:
        return p.returncode, None, p.stderr[-2000:]


@pytest.mark.slow
def test_fuzz_switch_off_equals_package_absent(tmp_path):
    """200 组随机数据，同一分支上「开关关着」和「report_diamond 整包不在」出的 PNG / 动图 / info 逐项相同（PM 12-22：这条是阻塞项；
    以前比的是 main 上冻结的参照，任何有意的样式改动都会把它打红——PR 133、140 两次——现在和 main 的对比只出不阻塞的报告，
    见 tests.yml 的 hof-identity）。同一台机器、同一份代码、两个子进程，所以系统字体回退之类的环境差异碰不到它。"""
    code, summ, err = _selfdiff(200, 900000, tmp_path)
    assert summ is not None, err
    assert summ["env_a"]["switch"] == "off" and summ["env_b"]["switch"] == "absent", (summ["env_a"], summ["env_b"])
    assert summ["errors"] == 0 and not any(summ["worker_exit"]), (summ["error_list"], err)
    assert summ["different"] == 0, [b["seed"] for b in summ["bad"]]
    assert code == 0


@pytest.mark.slow
def test_fuzz_selfdiff_catches_switch_left_on(tmp_path):
    """量法的变异证明：a 那一边故意打开开关（HOF_FUZZ_MUTATE_REPO），对照必须报出不同。"""
    code, summ, err = _selfdiff(20, 900000, tmp_path, {"HOF_FUZZ_MUTATE_REPO": os.path.abspath(os.path.join(HERE, ".."))})
    assert summ is not None, err
    assert summ["env_a"]["switch"] == "on(mutation)" and summ["different"] > 0 and code != 0, summ


# ---------------------------------------------------------------- L3：随机暴力（开着）
@pytest.mark.slow
@pytest.mark.parametrize("chunk", range(10))
def test_fuzz_switch_on_invariants(chunk):
    """开关打开，BRUTE_N 组随机数据（种子从 910000 起，PR 上 100 组、手动完整跑 200 组，分 10 段）：hof_brute.check 的全部不变量。"""
    step = BRUTE_N // 10
    fails = {}
    for s in range(BRUTE_SEED0 + chunk * step, BRUTE_SEED0 + (chunk + 1) * step):
        r = B.check(s, None, None, clearance=True)
        if r["fails"]:
            fails[s] = r["fails"]
    assert not fails, fails


# ---------------------------------------------------------------- 量法自检（变异检查）：故意弄坏，检查器必须报
def _case():
    import hof_adversarial as A
    return A.case(["hf_couture", "hf_dragon_robe", None, None, None])


def _kinds(r):
    return {f.split(":")[0] for f in r["fails"]}


def test_checker_catches_ornament_on_text(monkeypatch):
    """钻石画布画完以后在主角行名字上压一块实心色块：clear 必须报。"""
    spec = RD.CANVAS["hf_couture"]

    def build(cv, w, h, tok, lose):
        out = spec.build(cv, w, h, tok, lose)
        s = cv.hero_slot
        L = core.layer(cv, (40, s["y"], 140, s["y"] + 24))              # 装饰图层（probe="bare" 时不落到画布上）
        m, d = L.new()
        L.rect(d, 60, s["y"] + 4, 120, s["y"] + 16)
        L.paint(m, (200, 30, 30))
        L.commit()
        core.redraw(cv)
        return out
    monkeypatch.setitem(RD.CANVAS, "hf_couture", dataclasses.replace(spec, build=build))
    assert "clear" in _kinds(B.check_case(_case(), "mut-clear"))


def test_checker_catches_low_contrast(monkeypatch):
    """钻石底色换成接近正文白：contrast 必须报。"""
    monkeypatch.setattr(RD, "ground_base", lambda spec, lose: (236, 238, 242))
    assert "contrast" in _kinds(B.check_case(_case(), "mut-contrast", clearance=False))


def test_checker_catches_text_off_canvas(monkeypatch):
    """开关打开时把名字那一栏往左挪出画布（_geo_wide 的 name_x − 100u）：text_in 必须报。"""
    geo0 = charts._geo_wide

    def geo(*a, **k):
        g = geo0(*a, **k)
        return dict(g, name_x=g["name_x"] - 100) if RD.ENABLED else g
    monkeypatch.setattr(charts, "_geo_wide", geo)
    assert "text_in" in _kinds(B.check_case(_case(), "mut-text", clearance=False))


def test_checker_catches_size_and_same(monkeypatch):
    """体积上限压到 100 KB：size 必须报；开关打开但这张卡没有任何称号层、字节却变了：same 必须报。"""
    monkeypatch.setattr(P, "IMG_MAX", 100 * 1024)
    assert "size" in _kinds(B.check_case(_case(), "mut-size", clearance=False))
    monkeypatch.undo()
    import hof_adversarial as A
    plain = A.case([None, None, None, None, None])
    draw0 = charts._Type.draw

    def draw(self, d, x, y, s, u, fill, *a, **k):              # 开着开关时所有字往右挪 0.5u（没有任何称号层）
        return draw0(self, d, x + (.5 if RD.ENABLED else 0), y, s, u, fill, *a, **k)
    monkeypatch.setattr(charts._Type, "draw", draw)
    assert "same" in _kinds(B.check_case(plain, "mut-same", clearance=False))


# ---------------------------------------------------------------- L5：故障注入
POINTS = FT.points()
# 画布级：主人那张卡整张回到开关关着的样子（= main 上的铂金画法）
CANVAS_LEVEL = {"RD.ground", "RD.canvas", "RD.plaque", "RD.legend_dim", "core.frame", "core.state", "core.gif_keep", "core.redraw",
                "core.Layer.commit"} | {f"{t}.{f}" for t in RD.CANVAS for f in ("header", "header+late", "build", "build+late", "over",
                                                                                 "over+late", "foot")}
PLAT_LEVEL = {"RD.plat_frame"} | {f"platinum.{t}.{f}" for t in RD.PLATINUM for f in ("frame", "frame+late")}
OWNER_CARD = {"hf_fleece": "fleece_first", "hf_couture": "dia_first", "hf_twin_souls": "twin_first", "hf_dragon_robe": "dragon_first",
              "hf_red_thread": "plat_first", "hf_lighthouse": "lamp_first"}
# 主角行级：主角行的版式（F1）/ 字底下的面（F2）/ 名次组合出错 → 这张钻石画布不成立，整张卡回到开关关着的样子（= 同一
# 称号原来的铂金画法），日志写明退到了哪。修之前「这一行按默认画」只退了一半：画布还在按主角行画（象牙色织标上写白字、
# 字色仍是压在浅色面上用的深色），字读不出来、装饰压字
HERO_LEVEL = {"RD.row_hero", "RD.under_box", "RD.row_under", "core.hero_geo", "core.name_big", "core.note_under"} | {
    f"{t}.{f}" for t in RD.CANVAS for f in ("hero", "under", "under+late")}
BROKEN = {(p, c) for c, pts in {"dia_first": ("RD.row_hero", "hf_couture.hero", "core.hero_geo", "core.name_big",          # F1
                                                 "RD.under_box", "RD.row_under", "hf_couture.under", "hf_couture.under+late",
                                                 "core.note_under"),                                                         # F2
                                   "twin_first": ("RD.row_hero", "hf_twin_souls.hero", "core.hero_geo", "core.name_big",   # F1
                                                  "RD.under_box", "hf_twin_souls.under", "hf_twin_souls.under+late"),
                                   "dragon_first": ("RD.row_hero", "hf_dragon_robe.hero", "core.hero_geo", "core.name_big",
                                                    "RD.under_box", "hf_dragon_robe.under", "hf_dragon_robe.under+late")}.items()
          for p in pts}
WHOLE = "整张卡按同一称号原来的铂金画法重画"
# 宗师整卡（hf_fleece）：铺底 / 卡底 / 主角行出错，整张卡回到开关关着的样子（宗师没有铂金画法，退下来就是默认卡）
GM_WHOLE = {"RD.ground", "RD.canvas", "RD.row_hero", "hf_fleece.hero"} | {
    f"hf_fleece.{f}" for f in ("paint_ground", "paint_ground+late", "paint_canvas", "paint_canvas+late")}
REFS: dict = {}


def _ref(c):
    if c not in REFS:
        REFS[c] = {k: (lambda p: (p[0], p[1].get("motion")))(FT.card(c, k == "on")) for k in ("off", "on")}
    return REFS[c]


def _pick(name: str, cards: tuple) -> str:
    owner = next((OWNER_CARD[t] for t in OWNER_CARD if name.startswith(t) or name.startswith(f"platinum.{t}")), None)
    return owner if owner in cards else cards[0]


FAST_POINTS = {"RD.canvas", "hf_dragon_robe.build+late", "RD.row_deco", "platinum.hf_lighthouse.frame", "core.Layer.commit",
               "hf_couture.under+late", "core.hero_geo"}


@pytest.mark.parametrize("name", [pytest.param(n, marks=() if n in FAST_POINTS else pytest.mark.slow) for n in POINTS])
def test_fault_injection_still_renders_and_logs(name):
    """每个绘制入口抛一次异常（先抛 / 画完再抛）：PNG 和动图都照出；结果和没注入不同就必须有一条 warning；
    画布级的故障（页眉、名牌、外框、贯穿线、主角行组合）整张回到开关关着的样子（= main）。"""
    apply, cards = POINTS[name]
    c = _pick(name, cards)
    ref = _ref(c)
    got = FT.run_point(name, apply, (c,), {c: ref})[0]
    assert got["png"] and got["mcat"] != "none", got
    if got["cat"] != "on" or got["mcat"] != "on":
        assert got["warn"], f"{name}@{c}：结果变了却没有日志"
    if name in (CANVAS_LEVEL | HERO_LEVEL) and c in ("dia_first", "twin_first", "dragon_first"):
        assert got["cat"] == "off" and got["mcat"] == "off", f"{name}@{c}：画布级 / 主角行的故障没有整张退回关着的样子（{got}）"
        assert any(WHOLE in w for w in got["warn"]), f"{name}@{c}：日志没写退到了铂金画法（{got['warn']}）"   # F7：不再写「按默认卡出图」
        assert not any("按默认卡出图" in w for w in got["warn"]), got["warn"]
    if c == "fleece_first" and name in GM_WHOLE:
        assert got["cat"] == "off" and got["mcat"] == "off", f"{name}@{c}：宗师整卡出错没有整张退回关着的样子（{got}）"
    if name in PLAT_LEVEL and c in ("plat_first", "lamp_first"):
        assert got["cat"] == "off", got


@pytest.mark.slow
@pytest.mark.parametrize("point,card", sorted(BROKEN))
def test_hero_fallback_keeps_text_readable(point, card):
    """主角行的版式 / 字底下的面出错（F1 / F2）以后出来的卡也要过不变量（字的对比度、装饰离字 ≥ 1u）：现在它整张就是
    开关关着的样子。"""
    r = FT.audit(point, POINTS[point][0], card)
    assert not r["fails"], r


@pytest.mark.slow
@pytest.mark.parametrize("point,card", [("RD.row_deco", "dia_first"), ("hf_dragon_robe.row_deco+late", "dia_first"),
                                        ("platinum.hf_red_thread.punch", "plat_first"), ("RD.finish", "dia_first"),
                                        ("hf_couture.moment_frames", "dia_first"), ("core.reframe", "twin_first")])
def test_partial_fallback_that_holds(point, card):
    """这几条局部退路成立：退出来的卡照样过不变量。"""
    r = FT.audit(point, POINTS[point][0], card)
    assert not r["fails"], r


_IMPORT_PROBE = r"""
import hashlib, json, logging, sys
sys.path[:0] = [{tests!r}, {repo!r}]
broken = {broken!r}
if broken == "package":
    sys.modules["seamstress.report_diamond"] = None
elif broken:
    sys.modules["seamstress.report_diamond." + broken] = None
n = []
class G(logging.Handler):
    def emit(self, r):
        n.append(r.getMessage())
logging.getLogger("seamstress").addHandler(G(logging.WARNING))
import hof_identity as H
from seamstress import charts
on = {on!r}
if on:
    try:
        from seamstress import report_diamond as RD
        RD.ENABLED = True
    except ImportError:
        pass
out = []
for fames in (["hf_couture", "hf_red_thread", "hf_dragon_robe", None, None], ["hf_lighthouse", "hf_twin_souls", None, None, None]):
    png, info, _ = H.render(H.rift(3, True), fames, "zh", "gif")
    out.append(hashlib.sha256(png).hexdigest()[:16] + "+" + hashlib.sha256(info.get("motion") or b"").hexdigest()[:16])
print(json.dumps({{"out": out, "warn": n, "pkg": charts._DIAMOND_PKG[0] is not None}}))
"""


def _probe(broken, on):
    code = _IMPORT_PROBE.format(tests=HERE, repo=os.path.join(HERE, ".."), broken=broken, on=on)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600, cwd=HERE)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.mark.slow
@pytest.mark.parametrize("broken", ["package", "hf_dragon_robe", "platinum", "core"])
def test_import_failure_with_switch_on_falls_back_to_main(broken):
    """开关打开，但整个包 / 一个画法文件导不进来（打包漏文件、语法错）：每张卡都和开关关着逐字节相同，整个进程只有一条 warning。"""
    ref = _probe(None, False)
    got = _probe(broken, True)
    assert not got["pkg"] and got["out"] == ref["out"], (got, ref)
    assert len([w for w in got["warn"] if "导不进来" in w]) == 1 and len(got["warn"]) == 1, got["warn"]


@pytest.mark.slow
@pytest.mark.parametrize("missing", ["family", "all"])
def test_missing_fonts_with_switch_on_still_render(missing, tmp_path, monkeypatch):
    """字体缺失：族字体（称号名牌 / 胶囊用的 report-serif / report-kai）缺 → 钻石卡照出、仍是钻石画布；
    整套报告字体都缺 → 退到系统字体，照出。都要有日志，同一个缺的文件 / 目录只记一次（HARDENING.md F6 / F7：族字体缺失
    原来一条日志都没有；字体子集缺失原来每张小画布记一次，一张卡 20 多条）。"""
    import shutil
    src = charts.font_dir()
    if missing == "family":
        for n in os.listdir(src):
            if n not in ("report-serif.otf", "report-kai.ttf"):
                shutil.copy(os.path.join(src, n), tmp_path / n)
    monkeypatch.setattr(charts, "font_dir", lambda: str(tmp_path))
    RD.ENABLED = True
    seen = []
    for fames in (["hf_twin_souls", "hf_red_thread", None, None, None], ["hf_couture", "hf_lighthouse", None, None, None]):
        with FT.grabbed() as w:
            png, info, _ = H.render(H.rift(3, True), fames, "en", "gif")
        assert png and info.get("motion") and len(png) <= P.IMG_MAX and len(info["motion"]) <= P.IMG_MAX
        assert info.get("diamond_state"), info
        seen += w
    fam = [x for x in seen if "称号族字体缺失" in x]
    assert fam and len(fam) == len(set(fam)), seen                     # 有日志，每个缺的文件一条
    if missing == "all":
        assert len([x for x in seen if "字体子集缺失" in x]) == 1, seen


# ---------------------------------------------------------------- 对抗清单（HARDENING.md 第 4 节）
def _adv_names():
    import hof_adversarial as A
    return list(A.scenarios())


ADV_KNOWN: dict = {}            # 原来有一条（all_same_diamond_twin_lose，F3：绳头扎线贴着英文短评的降部），已修


@pytest.mark.slow
@pytest.mark.parametrize("name", [pytest.param(n, marks=pytest.mark.xfail(strict=True, reason=ADV_KNOWN[n]) if n in ADV_KNOWN else ())
                                  for n in _adv_names()])
def test_adversarial(name):
    import hof_adversarial as A
    r = A.run_one(name)
    assert r["ok"], r


# 2,000 组随机暴力（tests/tools/hof_brute.py，种子 0–1999）里红过的那几类（HARDENING.md F3–F5，已修），各钉几个种子
KNOWN_SEEDS = {1617: "F3：灵魂羁绊绳尾扎线贴着英文短评 “…lasted ages.” 的降部",
               20: "F3：峡谷之星行装饰评分条的星头贴着短评降部",
               1483: "F3：灵魂羁绊主角行起头的扎线贴着整句降部的短评（变体 B 那一组）",
               1145: "F3：两层行（没有短评）里灵魂羁绊绳尾扎线贴着上面那一行字",
               1851: "F3：灵魂羁绊行模块（变体 B）的绳",
               152: "F4：第一行没计分、第二行是峡谷之星主人：旗盖住第一行名次的「–」",
               625: "F4：同上，第二行是远古之怒主人",
               999: "F5：远古之怒卡底浪头贴着右栏最后一行的降部（大乱斗、16 字符名字）"}


@pytest.mark.slow
@pytest.mark.parametrize("seed", list(KNOWN_SEEDS))
def test_known_random_findings(seed):
    r = B.check(seed, None, None)
    assert not r["fails"], (KNOWN_SEEDS[seed], r["fails"])


# ---------------------------------------------------------------- 审查 PR 120 加固以后补的（REVIEW-hardening.md 第 3 / 4 / 5 条）
DESC_EN = ["Jumpy, gappy, gloppy, yuppy guy.", "gg jg pq yy jj gg qq pp yy", "jjjjjjjjjjjjjjjjjjjjjjjjjjjjjj",
           "Quietly carrying, quietly happy."]


def _comments(texts):
    def m(rows):
        for i, r in enumerate(rows):
            if r.get("comment") is not None:
                r["comment"] = texts[i % len(texts)]
    return m


def test_twin_knot_follows_partner_cord_drop(monkeypatch):
    """灵魂羁绊：搭档那一行的细绳为了让开短评的降部往下让过（cord_dy > 0）时，主角行的平结跟着它——平结的 y 等于那根细绳
    的 y（审查第 3 条，变异 M6：删掉 _geo 里的 + cord_dy，平结和细绳差 1–6 px，原来没有测试变红）。"""
    import hof_adversarial as A
    from seamstress.report_diamond import hf_twin_souls as TS
    RD.ENABLED = True
    cords, geos = [], []
    drop0, geo0 = TS._cord_drop, TS._geo

    def drop(cv, slot, x0, end, by, *a, **k):
        dy = drop0(cv, slot, x0, end, by, *a, **k)
        cords.append((slot["row"], by + dy, dy))
        return dy

    def geo(*a, **k):
        g = geo0(*a, **k)
        geos.append(g)
        return g
    monkeypatch.setattr(TS, "_cord_drop", drop)
    monkeypatch.setattr(TS, "_geo", geo)
    c = A.case(["hf_twin_souls", "hf_twin_souls", None, None, None], "win", "en", mutate=_comments(DESC_EN[2:] + DESC_EN[:2]))
    png, _info = F.render(c)
    assert png and geos and geos[-1] and geos[-1]["mate"], "这组数据必须是灵魂羁绊主角行 + 被绳系住的搭档"
    g = geos[-1]
    mate = g["mate"]["slot"]["row"]
    got = [(y, dy) for r, y, dy in cords if r is mate]
    assert got and got[-1][1] > 0, f"这组数据里搭档那一行的细绳必须让过位，测试才有意义（{cords}）"
    assert g["knots"][1][1] == pytest.approx(got[-1][0], abs=1e-9), (g["knots"], got)
    assert g["mate"]["by"] == pytest.approx(got[-1][0], abs=1e-9)


def test_hero_row_check_error_counts_as_hero(monkeypatch):
    """主角行的版式出错、而「这一行是不是主角行」的判断本身也出错（owns_canvas 抛）：按主角行算，整张卡按同一称号原来的
    铂金画法重画（= 开关关着），日志写明（审查建议第 5 条，变异 M7：按「否」算时只退这一行，原来没有测试变红）。"""
    ref = _ref("dia_first")
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(RD, "owns_canvas", FT.boom)
        got = FT.run_point("owns+row_hero", lambda m: m.setattr(RD, "row_hero", FT.boom), ("dia_first",), {"dia_first": ref})[0]
    finally:
        mp.undo()
    assert got["png"] and got["mcat"] != "none", got
    assert got["cat"] == "off" and got["mcat"] == "off", got
    assert any("钻石主角行的版式出错" in w and WHOLE in w for w in got["warn"]), got["warn"]


ZALGO = "g\u0316\u0317\u0318\u0319\u031c\u031d\u031e\u031f\u0320\u0324\u0325\u0326\u0329\u032a\u032b"


def test_cm_drop_gives_up_logs_once_per_card(caplog, monkeypatch):
    """行装饰让到 2u 还碰字：原地不动，图照出，记一条 info——每张卡只记一次，不刷屏（审查建议第 4 条）。
    「让到底还碰」靠把这一行的字墨迹换成整块（哪里都是字）造出来，不靠某种字体画下加符的样子：下加符在 macOS / Windows
    的系统字体里画得不一样，原来用 ZALGO 短评造的这条在那两个平台上一次都没让到底（PR 120 CI）。"""
    import logging
    from PIL import Image
    import hof_adversarial as A
    RD.ENABLED = True
    calls = []
    real = core.cm_drop

    def spy(*a, **k):
        calls.append(1)
        return real(*a, **k)
    monkeypatch.setattr(core, "cm_drop", spy)                  # 三个钻石都按 core.cm_drop 调
    monkeypatch.setattr(core, "row_ink", lambda cv, slot, px: Image.new("L", (px[2] - px[0], px[3] - px[1]), 255))
    c = A.case(["hf_twin_souls"] * 5, "win", "en", mutate=_comments(["x"]))
    with caplog.at_level(logging.INFO, logger="seamstress.report_diamond.core"):
        png, _info = F.render(c)
    assert png
    assert len(calls) >= 2, calls                               # 一张卡里不止一处会让：「只记一次」才有意义
    gave_up = [r for r in caplog.records if "仍离这一行的字不到" in r.getMessage()]
    assert len(gave_up) == 1, [r.getMessage() for r in gave_up]


def test_dilate_equals_maxfilter():
    """core.dilate（cm_drop 用来代替 13×13 MaxFilter 的先横后竖两遍取最大值）逐像素等于 MaxFilter：随机遮罩，含贴着图边的
    像素、1 px 宽 / 高的图、灰度不只 0 / 255（审查第 1 条：换成更便宜的做法，结果必须逐字节相同）。"""
    import random
    from PIL import Image, ImageFilter
    rng = random.Random(120)
    for _ in range(600):
        w, h, r = rng.randint(1, 90), rng.randint(1, 40), rng.randint(1, 7)
        m = Image.new("L", (w, h), 0)
        for _ in range(rng.randint(0, 12)):
            m.putpixel((rng.choice([0, w - 1, rng.randrange(w)]), rng.choice([0, h - 1, rng.randrange(h)])), rng.choice([255, 255, 41, 128]))
        assert core.dilate(m, r).tobytes() == m.filter(ImageFilter.MaxFilter(2 * r + 1)).tobytes(), (w, h, r)


def test_alpha_lut_equals_point_lambda():
    """core.alpha_lut（图层乘不透明度的查找表）和原来的 m.point(lambda v: round(v * alpha)) 逐字节相同。"""
    import random
    from PIL import Image
    rng = random.Random(121)
    m = Image.new("L", (256, 1))
    m.putdata(list(range(256)))
    for a in [0.0, 1 / 3, .5, .62 * .5, .999] + [rng.random() for _ in range(200)]:
        assert m.point(core.alpha_lut(a)).tobytes() == m.point(lambda v: round(v * a)).tobytes(), a


def test_twin_trial_clip_draws_the_same(monkeypatch):
    """灵魂羁绊主角行的试画只画落在小块里的那一截长绳（_draw(clip=True)）：和整根画（clip=None）出来的小块逐字节相同。"""
    import hof_adversarial as A
    from seamstress.report_diamond import hf_twin_souls as TS
    RD.ENABLED = True
    draw0, seen = TS._draw, []

    def draw(cv, img, origin, g, *a, clip=None, **k):
        if clip:
            ref = img.copy()
            draw0(cv, ref, origin, g, *a, clip=None, **k)
            draw0(cv, img, origin, g, *a, clip=True, **k)
            seen.append(ref.tobytes() == img.tobytes())
            return None
        return draw0(cv, img, origin, g, *a, clip=clip, **k)
    monkeypatch.setattr(TS, "_draw", draw)
    c = A.case(["hf_twin_souls", "hf_twin_souls", None, None, None], "win", "en", mutate=_comments(DESC_EN))
    assert F.render(c)[0]
    assert seen and all(seen), seen


@pytest.mark.parametrize("dx,dy,want", [(0, 6, 1), (6, 0, 0), (6, 6, 1), (0, 7, 0), (7, 3, 0), (-6, -6, 0)])
def test_cm_drop_reach_counts_the_full_1u(monkeypatch, dx, dy, want):
    """cm_drop 的预判（装饰的墨迹框和「字的墨迹框往外长 1u」不相交就不量）不能比量法本身更松：装饰离字的切比雪夫距离
    正好 1u（6 px）时也算碰，要往下让；7 px 不算。合成的一小块：字是一个像素，装饰是一个像素，每往下让一步挪 1 px。
    want = 要让几步（1 = 让 1 px；0 = 不让；装饰在字的上方时往下让只会更近，让满也不够 → 原地不动、记日志）。"""
    import types
    from PIL import Image
    k = 6
    cv = types.SimpleNamespace(img=Image.new("RGB", (60, 60), (20, 20, 40)), k=k)
    tx, ty = 20, 20

    def ink(_cv, _slot, px):
        m = Image.new("L", (px[2] - px[0], px[3] - px[1]), 0)
        m.putpixel((tx - px[0], ty - px[1]), 255)
        return m

    def paint(img, origin, d):
        img.putpixel((tx + dx - round(origin[0] * k), ty + dy + round(d * k) - round(origin[1] * k)), (250, 250, 250))
    monkeypatch.setattr(core, "row_ink", ink)
    got = core.cm_drop(cv, {"row": {"rank": 1}}, (0, 0, 10, 10), paint, most=1.0)
    assert round(got * k) == want, (dx, dy, got)
