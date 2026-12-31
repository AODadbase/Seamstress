"""战报 UI 翻新：线上整卡 = r13 拼旗（report_skin.card_skin），以及它的总开关。

- 开关开着（默认）：真实出卡的入口（postgame.card_bundle；称号试穿预览同一条路）传给 render_card 的是
  FlagSkin(skin_for(rows))，出来的卡是 r13：胜局第 1 名有 #F7C54A 金框。称号皮肤当 inner 套在里面。
- 运维开关：环境变量 SEAMSTRESS_REPORT_FLAG=0 一个就是整卡回滚（skin_for + 雷达轮换），card_bundle 的静态 PNG 和 GIF 和 main
  逐字节相同（钉住的环境）。SEAMSTRESS_RADAR_SPIN=1 只回滚雷达。代码常量 report_skin.FLAG_CARD = False 只关拼旗，
  再加 charts.RADAR_SPIN = True 才等于 main。"""
from __future__ import annotations

import copy
import hashlib
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PIL = pytest.importorskip("PIL")

import hof_identity as H  # noqa: E402
from seamstress import bets, charts as C, fame_preview as FP, postgame as P, report_flag as RF, report_skin as RS  # noqa: E402

# main（3cc28cf，含 PR 155 / 149）上 postgame.card_bundle(rep, lang, {})["card"] / ["motion"] 的 sha256 前 20 位，环境同
# test_report_diamond.MAIN_ENV（在 main 的 worktree 里跑同样三局生成；SEAMSTRESS_REPORT_FLAG=0 时本分支出同样的字节）
MAIN_ENV = ('linux', '13.0.0', '2.14.3', '1.3')
MAIN_BUNDLE = {
    "default-win-zh": ('786770962df230fb8940', '95486f587ce0a2d65042'),
    "couture-lose-en": ('7be391c109463206c511', '8f293c371f2ce54d3a84'),
    "dragon-win-en": ('97d5aeb9736f61aabdfe', '50f633bd5fa245e07f3d'),
}
CASES = {"default-win-zh": (3, True, "zh", [None] * 5),
         "couture-lose-en": (5, False, "en", ["hf_couture", None, "hf_thimble", None, None]),
         "dragon-win-en": (3, True, "en", ["hf_dragon_robe", None, None, None, None])}


def _rep(name):
    seed, win, lang, fames = CASES[name]
    rep = copy.deepcopy(H.rift(seed, win))
    rep.fame = {bets.default_pid_of(p): t for p, t in zip(P.squad(rep), fames) if t}
    return rep, lang


def _bundle(name, monkeypatch, keep=None):
    """card_bundle 出一张；keep（dict）里记下传给 render_card 的 skin 和画布。"""
    rep, lang = _rep(name)
    if keep is not None:
        rc, framed = C.render_card, C._framed

        def spy_rc(*a, **k):
            keep["skin"] = k.get("skin")
            return rc(*a, **k)

        def spy_framed(cv, *a, **k):
            keep["cv"] = cv
            return framed(cv, *a, **k)
        monkeypatch.setattr(C, "render_card", spy_rc)
        monkeypatch.setattr(C, "_framed", spy_framed)
    return P.card_bundle(rep, lang, {})


@pytest.fixture(autouse=True)
def _no_spin_env(monkeypatch):
    monkeypatch.delenv(C.RADAR_SPIN_ENV, raising=False)


@pytest.fixture
def off_env(monkeypatch):
    monkeypatch.setenv(RS.FLAG_ENV, "0")


@pytest.fixture
def off_const(monkeypatch):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    monkeypatch.setattr(RS, "FLAG_CARD", False)


def _sk(v):
    return (type(v).__name__, v.tid) if v else None


# ---------------------------------------------------------------- 开关本身
def test_switch_is_on_by_default(monkeypatch):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    assert RS.FLAG_CARD is True and RS.flag_on()
    for v in ("1", "on", "yes", ""):
        monkeypatch.setenv(RS.FLAG_ENV, v)
        assert RS.flag_on(), v
    for v in ("0", "off", "OFF", "false", "no", " 0 "):
        monkeypatch.setenv(RS.FLAG_ENV, v)
        assert not RS.flag_on(), v


@pytest.mark.parametrize("fames", [[None] * 5, ["hf_couture"] + [None] * 4, ["hf_thimble"] + [None] * 4,
                                   ["hf_dragon_robe"] + [None] * 4, [None, "hf_couture", None, None, None]])
def test_card_skin_on_wraps_skin_for_in_r13(fames, monkeypatch):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    rows = H.rows_of(H.rift(3, True), fames)
    sk, inner = RS.card_skin(rows), RS.skin_for(rows)
    assert isinstance(sk, RF.FlagSkin)
    assert (sk.palette, sk.best, sk.mark, sk.tweak) == ("r8", "A", "game", "r13")
    assert _sk(sk.inner) == _sk(inner)                           # 称号皮肤（铂金及以上第一名）当 inner；默认 / 黑铁 = None


@pytest.mark.parametrize("off", ["off_env", "off_const"])
def test_card_skin_off_is_skin_for(off, request):
    request.getfixturevalue(off)
    for fames in ([None] * 5, ["hf_couture"] + [None] * 4, ["hf_thimble"] + [None] * 4):
        rows = H.rows_of(H.rift(3, True), fames)
        assert _sk(RS.card_skin(rows)) == _sk(RS.skin_for(rows))


# ---------------------------------------------------------------- 真实入口出的是 r13
def test_production_entry_renders_r13_with_gold_frame(monkeypatch):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    keep: dict = {}
    pk = _bundle("default-win-zh", monkeypatch, keep)
    sk, cv = keep["skin"], keep["cv"]
    assert isinstance(sk, RF.FlagSkin) and sk.tweak == "r13" and sk.inner is None
    assert cv.flag["tweak"] == "r13" and not cv.flag["lose"] and "frame" in cv.flag      # 拼旗版式真的画了（没有退回原卡）
    from PIL import Image
    im = Image.open(io.BytesIO(pk["card"])).convert("RGBA").convert("RGB")      # 发出去的 PNG 上，第 1 名金框左边的中点 = #F7C54A
    x0, y0, x1, y1 = cv.flag["frame"]
    px = im.getpixel((round((x0 + RF.R12["frame"] / 2) * C.SCALE), round((y0 + y1) / 2 * C.SCALE)))
    assert max(abs(a - b) for a, b in zip(px, RF.R13["frame_win"])) <= 4, px
    assert pk["motion"] and pk["info"]["h"] <= C.S["wide"]["dims"]["max_h"]


def test_production_entry_titled_first_place_keeps_title_inside_flag(monkeypatch):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    keep: dict = {}
    pk = _bundle("couture-lose-en", monkeypatch, keep)
    sk, cv = keep["skin"], keep["cv"]
    assert isinstance(sk, RF.FlagSkin) and sk.tweak == "r13" and _sk(sk.inner) == ("Skin", "hf_couture")
    assert cv.flag["fam"] == "hf_couture" and cv.flag["lose"] and "frame" not in cv.flag   # 负局没有金框
    assert pk["card"] and pk["motion"]


def test_title_preview_uses_the_same_skin(monkeypatch):
    """称号试穿预览和真实发送拿同一个皮肤：开着 = r13 拼旗，关着 = skin_for。"""
    seen = []
    monkeypatch.setattr(FP.charts, "render_card", lambda *a, skin=None, **k: seen.append(skin) or b"\x89PNG")
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    FP.render("hf_couture", True, "zh")
    assert isinstance(seen[-1], RF.FlagSkin) and seen[-1].tweak == "r13" and seen[-1].inner.tid == "hf_couture"
    monkeypatch.setenv(RS.FLAG_ENV, "0")
    FP.render("hf_couture", True, "zh")
    assert _sk(seen[-1]) == ("Skin", "hf_couture")


# ---------------------------------------------------------------- 关着 = 原来的卡
@pytest.mark.parametrize("off", ["off_env", "off_const"])
def test_switch_off_entry_passes_the_old_skin(off, request, monkeypatch):
    request.getfixturevalue(off)
    keep: dict = {}
    pk = _bundle("couture-lose-en", monkeypatch, keep)
    assert _sk(keep["skin"]) == ("Skin", "hf_couture") and not hasattr(keep["cv"], "flag")
    keep.clear()
    pk = _bundle("default-win-zh", monkeypatch, keep)
    assert keep["skin"] is False and not hasattr(keep["cv"], "flag") and pk["card"]


@pytest.mark.slow
@pytest.mark.usefixtures("spin_on")                     # 常量那条路：FLAG_CARD = False 只关拼旗，再加 RADAR_SPIN = True = main
@pytest.mark.parametrize("off", ["off_env", "off_const"])
def test_switch_off_is_byte_identical_to_main(off, request, monkeypatch):
    env = H.environment()
    if env != MAIN_ENV and os.environ.get("SEAMSTRESS_REQUIRE_IDENTITY") != "1":
        pytest.skip(f"参照是在 {MAIN_ENV} 上生成的，现在是 {env}")
    request.getfixturevalue(off)
    bad = []
    for name, want in MAIN_BUNDLE.items():
        pk = _bundle(name, monkeypatch)
        got = tuple(hashlib.sha256(pk[k] or b"").hexdigest()[:20] for k in ("card", "motion"))
        if got != want:
            bad.append((name, got, want))
    assert not bad, f"{bad}（参照环境 {MAIN_ENV}，现在 {env}）"


# ---------------------------------------------------------------- 运维开关：SEAMSTRESS_REPORT_FLAG=0 一个就回到 main
def test_env_switch_values(monkeypatch):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    assert C.radar_spin() is False                                 # 线上默认叠放
    for v in ("0", "off", "False", " no "):
        monkeypatch.setenv(RS.FLAG_ENV, v)
        assert C.radar_spin() is True and not RS.flag_on(), v       # 总开关关着：雷达也回到轮换
        monkeypatch.setenv(C.RADAR_SPIN_ENV, "0")
        assert C.radar_spin() is False and not RS.flag_on(), v      # 雷达开关写明了就听它
        monkeypatch.delenv(C.RADAR_SPIN_ENV)
    monkeypatch.delenv(RS.FLAG_ENV)
    for v in ("1", "on", "TRUE", "yes"):
        monkeypatch.setenv(C.RADAR_SPIN_ENV, v)
        assert C.radar_spin() is True and RS.flag_on(), v           # 只回滚雷达，拼旗照旧
    for v in ("", "2", "maybe"):
        monkeypatch.setenv(C.RADAR_SPIN_ENV, v)
        assert C.radar_spin() is False, v                           # 不认得的值 = 没设


def test_radar_only_switch_keeps_the_flag_card(monkeypatch):
    """SEAMSTRESS_RADAR_SPIN=1：拼旗卡照旧，雷达回到置顶 + 轮换（GIF 里有雷达帧）。"""
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)
    monkeypatch.setenv(C.RADAR_SPIN_ENV, "1")
    keep: dict = {}
    pk = _bundle("default-win-zh", monkeypatch, keep)
    assert isinstance(keep["skin"], RF.FlagSkin) and keep["cv"].flag["tweak"] == "r13"
    assert keep["cv"].radar["stack"] is False and pk["motion"]


def test_documented_off_switch_alone_is_byte_identical_to_main(monkeypatch):
    """只设 SEAMSTRESS_REPORT_FLAG=0（不动任何常量）：三局 card_bundle 的 PNG 和 GIF 和 main 逐字节相同。"""
    env = H.environment()
    if env != MAIN_ENV and os.environ.get("SEAMSTRESS_REQUIRE_IDENTITY") != "1":
        pytest.skip(f"参照是在 {MAIN_ENV} 上生成的，现在是 {env}")
    assert C.RADAR_SPIN is False and RS.FLAG_CARD is True
    monkeypatch.setenv(RS.FLAG_ENV, "0")
    bad = []
    for name, want in MAIN_BUNDLE.items():
        pk = _bundle(name, monkeypatch)
        got = tuple(hashlib.sha256(pk[k] or b"").hexdigest()[:20] for k in ("card", "motion"))
        if got != want:
            bad.append((name, got, want))
    assert not bad, f"{bad}（参照环境 {MAIN_ENV}，现在 {env}）"


# ---------------------------------------------------------------- 超高：先去掉短评按拼旗再排，不先丢版式
def _flag_card(monkeypatch, fames=None, comments=True, lang="zh", rows_hook=None):
    keep: dict = {}
    framed = C._framed

    def spy(cv, *a, **k):
        keep["cv"] = cv
        return framed(cv, *a, **k)
    monkeypatch.setattr(C, "_framed", spy)
    if rows_hook is not None:
        rr = C.rank_rows_from_report
        monkeypatch.setattr(C, "rank_rows_from_report", lambda *a, **k: rows_hook(rr(*a, **k)))
    png, info, rows = H.render(H.rift(3, True), fames or [None] * 5, lang, comments=comments, skin=RF.FlagSkin(None))
    return png, info, keep["cv"]


def _long_comments(rows):
    for r in rows:
        r["comment"] = "这一局打得很扎实，团战站位、视野、资源都照顾到了，后期也没有掉链子。"
    return rows


def test_tall_flag_card_drops_comments_before_dropping_the_layout(monkeypatch):
    _p, cm, cv_cm = _flag_card(monkeypatch, rows_hook=_long_comments)
    _p, base, cv_base = _flag_card(monkeypatch, comments=False)
    assert hasattr(cv_cm, "flag") and hasattr(cv_base, "flag")
    assert cm["h"] > base["h"], (cm["h"], base["h"])           # 有短评的拼旗卡更高
    cap = (cm["h"] + base["h"]) // 2                           # 上限卡在两者之间：带短评放不下，去掉短评放得下
    monkeypatch.setitem(C.S["wide"]["dims"], "max_h", cap)
    png, info, cv = _flag_card(monkeypatch, rows_hook=_long_comments)
    assert png and hasattr(cv, "flag") and cv.flag["tweak"] == "r13", "超高时退回了原来的版式（应该先去掉短评）"
    assert info["h"] == base["h"] <= cap
    monkeypatch.setitem(C.S["wide"]["dims"], "max_h", base["h"] - 1)       # 去掉短评也放不下 → 原来的版式（或者整张不出）
    png, info, cv = _flag_card(monkeypatch, rows_hook=_long_comments)
    assert not hasattr(cv, "flag")


def test_team_with_nobody_scored_keeps_the_flag_layout(monkeypatch):
    """本队没有人计分：照样是拼旗版式；通栏（本队第一行）名次 / 分数写「–」、没有金框、没有「全场 #」，雷达空着、维度条全「–」。"""
    def nobody(rows):
        for r in rows:
            r["scored"] = False
        return rows
    texts = []
    rt = C._Cv.text
    monkeypatch.setattr(C._Cv, "text", lambda self, x, y, s, *a, **k: (texts.append(s), rt(self, x, y, s, *a, **k))[1])
    for lang in ("zh", "en"):
        texts.clear()
        png, info, cv = _flag_card(monkeypatch, lang=lang, rows_hook=nobody)
        assert png and hasattr(cv, "flag") and cv.flag["tweak"] == "r13"
        assert "frame" not in cv.flag and "hero_trk" not in cv.flag
        assert info["h"] <= C.S["wide"]["dims"]["max_h"]
        assert not any(str(s).startswith("#") for s in texts) and texts.count("–") >= 8 + 2
        assert "3.0" not in texts                              # 没计分的人不出分数（曲线刻度的「0」不算）


# ---------------------------------------------------------------- 拼旗哪一处出错：照样出卡和动图，记一条 warning
@pytest.mark.parametrize("name", ["_card", "_hero", "_banner", "_radar_under", "frame", "_r8_hooks"])
def test_flag_errors_still_send_a_card_and_a_gif(name, monkeypatch, caplog):
    monkeypatch.delenv(RS.FLAG_ENV, raising=False)

    def boom(*a, **k):
        raise RuntimeError(f"boom in {name}")
    monkeypatch.setattr(RF, name, boom)
    keep: dict = {}
    with caplog.at_level("WARNING"):
        pk = _bundle("default-win-zh", monkeypatch, keep)
    assert pk["card"] and pk["motion"], name
    assert pk["info"]["h"] <= C.S["wide"]["dims"]["max_h"]
    warn = [r for r in caplog.records if r.levelname == "WARNING" and r.name.startswith("seamstress")]
    assert warn and any(r.exc_info and f"boom in {name}" in str(r.exc_info[1]) for r in warn), [r.getMessage() for r in warn]
    from PIL import Image
    assert Image.open(io.BytesIO(pk["motion"])).n_frames > 1


def test_flagskin_defaults_are_the_production_card():
    sk = RF.FlagSkin(None)
    assert (sk.palette, sk.best, sk.mark, sk.tweak) == ("r8", "A", "game", "r13") == RF.FlagSkin.ARGS
    assert sk.theme is None and sk.P is RF.PALETTE


def test_flagskin_accepts_only_the_r13_args():
    """设计稿变体（r5–r12）已删：旧的四个参数只收 r13 那一组（旧调用照样能用），别的值明确报错，不静默换成另一张卡。"""
    for args, kw in ((("r8", "A", "game", "r13"), {}), (("r8",), {}), ((), {"tweak": "r13"}),
                     (("r8", "A"), {"mark": "game", "tweak": "r13"})):
        sk = RF.FlagSkin(None, *args, **kw)
        assert sk.tweak == "r13" and sk.inner is None
    for args, kw in ((("navy", "A", "game", "r13"), {}), (("r8", "B", "game", "r13"), {}), (("r8", "A", "flat", "r13"), {}),
                     (("r8", "A", "game", "r11"), {}), (("r8", "A", "game", ""), {}), ((), {"tweak": "v3b"}),
                     ((), {"palette": None})):
        with pytest.raises(ValueError, match="r13"):
            RF.FlagSkin(None, *args, **kw)
    with pytest.raises(TypeError):
        RF.FlagSkin(None, "r8", "A", "game", "r13", "extra")
    with pytest.raises(TypeError):
        RF.FlagSkin(None, "r8", palette="r8")
    with pytest.raises(TypeError):
        RF.FlagSkin(None, colour="r8")
