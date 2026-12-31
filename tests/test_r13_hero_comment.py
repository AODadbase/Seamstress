"""r13 第 1 名通栏的短评：槽宽 194u（分数右线 240 − 名字竖线 46），一行放不下 → 同宽断两行，字号不变（13u = 横版最小字），
永远不截断（以前 cm_fit 一行截掉后半句：英文池 35% 的第 1 名短评被截，例如「Your game. The rest tagged along.」→「Your game.」）。

- 句子池里每一句（中文 + 英文）在真实槽宽、真实字体下都放得下（≤ 两行、每行 ≤ 194u、拼回去和原句一样、没有 …）。
- AI 短评按字数上限（commentary.MAX_LEN：中文 18 / 英文 36）的最坏情况：中文 18 个全宽字；英文 36 个字符的长单词句、
  一个 36 字符的超长单词（只能在词中断）。
- 通栏 98u（88 + 两行短评多出的一行 10u），每张卡一样高；卡高 720u = 横版上限，版式仍是 wide。"""
from __future__ import annotations

import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
pytest.importorskip("PIL")

import hof_identity as H  # noqa: E402
from seamstress import charts as C, commentary as K, postgame as P, report_flag as RF  # noqa: E402

W = RF.HERO_CM_W
_CARD0, _HERO0 = RF._card, RF._hero
U = RF.HERO_CM_U


@pytest.fixture(scope="module")
def ty():
    assert C.fonts_ok(), "随包字体子集缺失：量宽必须用卡上真实的字体"
    return C._Type(C.SCALE)


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    monkeypatch.delenv("SEAMSTRESS_REPORT_FLAG", raising=False)
    monkeypatch.delenv(C.RADAR_SPIN_ENV, raising=False)


def _fits(ty, s: str, lang: str) -> list:
    lines = RF.hero_cm_lines(ty, s, lang, W)
    norm = " ".join(s.split())
    assert 1 <= len(lines) <= 2, (s, lines)
    for ln in lines:
        assert ty.width(ln, U) <= W + 1e-6, (s, ln, ty.width(ln, U))
    joined = " ".join(lines)
    assert joined == norm or "".join(lines) == norm, (s, lines)           # 原句一个字不少（没有截断、没有 …）
    assert "…" not in joined or "…" in norm
    return lines


def test_slot_is_194_and_font_is_card_minimum():
    assert W == 194.0 == RF.R8["hero_sr"] - 46
    assert U == min(C.S["wide"]["sizes"]) == 13                            # 不缩字：13u 已经是横版最小字


def test_render_uses_the_constant_slot(monkeypatch):
    seen = []
    orig = RF.hero_cm_lines

    def spy(ty_, s, lang="zh", maxw=W, u=U):
        seen.append(maxw)
        return orig(ty_, s, lang, maxw, u)
    monkeypatch.setattr(RF, "hero_cm_lines", spy)
    P.card_bundle(copy.deepcopy(H.rift(5, True)), "en", {})
    assert seen and set(seen) == {W}                                       # 定高（hero_grow）和画字各量一次，同一个槽宽


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_every_pool_sentence_fits_the_banner(ty, lang):
    pool = K.load_pool()
    assert len(pool) > 500
    two = 0
    for ln in pool:
        s = K.render(ln, {}, lang) or ln[lang]
        assert len(s) <= K.MAX_LEN[lang]
        two += len(_fits(ty, s, lang)) == 2
    assert two > 0                                                         # 真的有句子要两行（不是空测）


def test_pm_worst_cases_keep_their_meaning(ty):
    assert _fits(ty, "Your game. The rest tagged along.", "en") == ["Your game.", "The rest tagged along."]
    assert _fits(ty, "全队最好的数据，配上一场胜利。", "zh") == ["全队最好的数据，", "配上一场胜利。"]
    for s in ("Best numbers on the team, and a win.", "Save the replay. This one's good.", "One player can't hold three lanes.",
              "Did your part. Rest wasn't yours."):
        assert len(_fits(ty, s, "en")) == 2


ZH_WORST = ["全" * 18, "龘" * 17 + "。", "ＷＷＷＷＷＷＷＷＷＷＷＷＷＷＷＷＷＷ", "这一把你打满了全场最高的伤害和承伤！",
            "（全场最高）伤害、承伤、控制都是你。"]
EN_WORST = ["Overwhelmingly, unquestionably mine.", "Uncharacteristically overwhelming!!",
            "Mmm, momentum swung. Whatever, mmm!!", "Wow. Unwavering, unmatched momentum.",
            "Antidisestablishmentarianism? Wow!!", "Antidisestablishmentarianismwhatever"]


@pytest.mark.parametrize("s", ZH_WORST)
def test_longest_ai_comment_zh(ty, s):
    assert len(s) == K.MAX_LEN["zh"] and K.clean_comment(s, "zh") == s
    assert len(_fits(ty, s, "zh")) == 2


@pytest.mark.parametrize("s", EN_WORST)
def test_longest_ai_comment_en(ty, s):
    assert len(s) <= K.MAX_LEN["en"] and K.clean_comment(s, "en") == s
    assert len(_fits(ty, s, "en")) == 2


def test_banner_layers_stay_inside(ty):
    for titled in (True, False):
        for n in (0, 1, 2):
            for grown in (False, True):
                ys = RF.hero_ys(titled, n, grown)
                h = RF.HERO_H + (RF.HERO_GROW if grown and titled and n == 2 else 0)
                order = ["name", "champ"] + (["title"] if titled else []) + (["cm"] if n else []) + ["bar"]
                vals = [ys[k] for k in order]
                assert vals == sorted(vals)
                last_cm = ys["cm"] + RF.HERO_CM_LH * (n - 1) if n else None
                if n:
                    assert ys["bar"] - last_cm >= 10                       # 缝线不碰第二行的下伸部
                assert ys["bar"] <= h - 4.5 and ys["name"] >= 12


def _hero_case(monkeypatch, seed, win, lang, comment, title=None, name=None, fame=True):
    """整卡照常出（card_bundle），只把第 1 名那一行的短评 / 称号 / 名字换掉（在 _card 拿到行之前换：加高与否按换过的行算）。
    返回 (F, 第 1 名画完那一刻的画布图, k, info)。"""
    from seamstress import bets
    keep = {}
    ocard, ohero = _CARD0, _HERO0                                       # 原函数（同一个测试里调两次不会套两层）

    def card(rows, head, lg, curve, skin, compact=False):
        rows = [dict(r) for r in rows]
        h = next(r for r in rows if r["scored"])
        h["comment"] = comment
        if title is not None:
            h["title"] = title
        if name is not None:
            h["name"] = name
        return ocard(rows, head, lg, curve, skin, compact)

    def hero(cv, r, rows, d, lg, F, head):
        out = ohero(cv, r, rows, d, lg, F, head)
        keep.update(F=F, img=cv.img.convert("RGB"), k=cv.k)
        return out
    monkeypatch.setattr(RF, "_card", card)
    monkeypatch.setattr(RF, "_hero", hero)
    rep = copy.deepcopy(H.rift(seed, win))
    if fame:
        rep.fame = {bets.default_pid_of(P.squad(rep)[0]): "hf_dragon_robe"}
    pk = P.card_bundle(rep, lang, {})
    return keep["F"], keep["img"], keep["k"], pk["info"]


def _ink_rows(F, img, k):
    """第 1 名左列（名字竖线 → 分数右线）逐像素行有没有墨迹（和布面色差 > 28 就算，抗锯齿的淡边也算墨迹）→ 墨迹带 [(上, 下)]（u，离布片上沿）。"""
    x0, y0, x1, y1 = F["hero"]
    nx, sr = RF.hero_x(F)
    bg = F["P"]["patch"]
    px = img.load()
    out, s = [], None
    for py in range(round(y0 * k), round(y1 * k)):
        ink = any(max(abs(a - b) for a, b in zip(px[x, py], bg)) > 28 for x in range(round(nx * k), round(sr * k)))
        if ink and s is None:
            s = py
        if not ink and s is not None:
            out.append((s / k - y0, py / k - y0))
            s = None
    if s is not None:
        out.append((s / k - y0, y1 - y0))
    return out


CLEAR = 3.0
# 有称号（胶囊）/ 没有称号 × 中英 × 胜负，含最长的名字、最长的称号（中文「地图控制评分第一」104u，英文「Damage Leader in Victory」
# 154u）、按字数上限的 AI 短评（中文 18 个全宽字；英文带降部最多的 36 字符）；短评都折两行
LONG_NAME = {"zh": "龘" * 16, "en": "W" * 16}
LONG_TITLE = {"zh": "地图控制评分第一", "en": "Damage Leader in Victory"}
GAP_CASES = [
    (3, True, "zh", "全队最好的数据，配上一场胜利。", None, None),
    (3, True, "zh", ZH_WORST[1], LONG_TITLE["zh"], LONG_NAME["zh"]),
    (5, False, "zh", "对面打过来的，不少落在你身上。", LONG_TITLE["zh"], LONG_NAME["zh"]),
    (3, True, "en", "Your game. The rest tagged along.", None, None),
    (3, True, "en", "Jumpy, gappy, gloppy, yuppy pygmy.", LONG_TITLE["en"], LONG_NAME["en"]),
    (5, False, "en", "Did your part. Rest wasn't yours.", "Held Through the Deficit", LONG_NAME["en"]),
    (5, False, "en", EN_WORST[2], LONG_TITLE["en"], None),
]


@pytest.mark.parametrize("titled", [True, False], ids=["titled", "untitled"])
@pytest.mark.parametrize("case", GAP_CASES, ids=lambda c: f"{c[2]}-{'win' if c[1] else 'lose'}-{c[3][:8]}")
def test_two_line_banner_keeps_3u_between_every_layer(ty, monkeypatch, case, titled):
    """[r13 胶囊间距 12-31] 有称号（胶囊）+ 两行短评时五层（名字 / 分数、英雄 · 分路 / 全场名次、胶囊、两行短评、评分缝线）叠在一起：
    每两层墨迹之间、第一层和通栏上沿、缝线和通栏下沿都至少 3u（量真画出来的像素）。没有称号的两行同样。"""
    seed, win, lang, cm, title, name = case
    F, img, k, info = _hero_case(monkeypatch, seed, win, lang, cm, title if titled else "", name, fame=titled)
    assert info["h"] <= 720 and info["layout"] == "wide"
    assert len(F["hero_cm"]) == 2
    x0, y0, x1, y1 = F["hero"]
    assert y1 - y0 == RF.HERO_H + (RF.HERO_GROW if titled else 0)
    assert bool(F.get("hero_title")) is titled
    ys = F["hero_y"]
    bands = _ink_rows(F, img, k)
    cm_lo, cm_hi = ys["cm"] - 9, ys["cm"] + RF.HERO_CM_LH + 10           # 两行短评算一层：两行之间的行距不算层间空
    merged = []
    for b in bands:
        if merged and cm_lo <= merged[-1][0] and b[1] <= cm_hi:
            merged[-1] = (merged[-1][0], b[1])
        else:
            merged.append(b)
    layers = 5 if titled else 4
    assert len(merged) == layers, (merged, ys)                          # 少了 = 两层墨迹粘在一起
    gaps = [merged[0][0]] + [merged[i + 1][0] - merged[i][1] for i in range(len(merged) - 1)] + [(y1 - y0) - merged[-1][1]]
    assert min(gaps) >= CLEAR, (gaps, merged)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_grown_banner_keeps_card_and_rows_fixed(monkeypatch, lang):
    """加高只往上长（吃 v1 横幅铺到通栏上沿的那 8u）：通栏下沿、第 2 名起的布带、卡高（720u）、版式（wide）都和不加高时一样；
    字标墨迹仍在金框外沿上边之上 ≥ 3u。"""
    cm = {"zh": "全队最好的数据，配上一场胜利。", "en": "Your game. The rest tagged along."}[lang]
    Fa, _, _, ia = _hero_case(monkeypatch, 3, True, lang, cm)
    Fb, _, _, ib = _hero_case(monkeypatch, 3, True, lang, "Clean game.")
    assert Fa["hero_grow"] == RF.HERO_GROW and Fb["hero_grow"] == 0
    assert Fa["hero"][3] == Fb["hero"][3] and Fa["hero"][1] == Fb["hero"][1] - RF.HERO_GROW
    assert ia["h"] == ib["h"] == 720 and ia["layout"] == ib["layout"] == "wide"
    assert Fa["H"] == Fb["H"]                                           # 横幅高不变（横幅里的字照旧排）
    if Fa.get("mark_box"):
        assert Fa["mark_box"][3] <= Fa["hero"][1] - RF.R12["frame"] - RF.R13["mark_gap"] + .5


def test_hero_comment_line_height_literal():
    assert RF.HERO_CM_LH == 14                                          # 两行短评的行距：改小了第二行会压到第一行上


# 两行短评第一行墨迹下沿 → 第二行墨迹上沿（像素，k = 6）：下限 = 现在量到的值减一点余量，字面数（不从 HERO_CM_LH 推）。
# 现在量到：中文 10px；英文「Best numbers on the team, / and a win.」6px；「Your game. / The rest tagged along.」1px（y / g 下伸部对 T / h / d 上伸部，最紧的一句）
LINE_GAP_CASES = [
    ("zh", "全队最好的数据，配上一场胜利。", 8),
    ("en", "Best numbers on the team, and a win.", 4),
    ("en", "Your game. The rest tagged along.", 1),
]


@pytest.mark.parametrize("titled", [True, False], ids=["titled", "untitled"])
@pytest.mark.parametrize("case", LINE_GAP_CASES, ids=lambda c: f"{c[0]}-{c[1][:8]}")
def test_two_comment_lines_do_not_touch_in_pixels(monkeypatch, case, titled):
    """[PM 变异 12-31] 两行短评之间的空要量真画出来的像素：第一行、第二行各自是一道墨迹带，中间至少隔 floor 个像素行。
    HERO_CM_LH 改小（14 → 10）第二行就压到第一行上（两道带粘成一道），上面「层间 3u」的测试把两行短评算成一层，抓不到。"""
    lang, cm, floor_px = case
    F, img, k, info = _hero_case(monkeypatch, 3, True, lang, cm, None if titled else "", None, fame=titled)
    assert k == 6 and info["layout"] == "wide"
    assert len(F["hero_cm"]) == 2 and bool(F.get("hero_title")) is titled
    ys = F["hero_y"]
    lo, hi = ys["cm"] - 9, ys["bar"] - 3                                # 短评区：胶囊 / 英雄行之下、评分缝线之上
    cm_bands = [(round(a * k), round(b * k)) for a, b in _ink_rows(F, img, k) if lo <= (a + b) / 2 <= hi]
    assert len(cm_bands) == 2, (cm_bands, F["hero_cm"])                 # 一道 = 两行粘在一起
    (_, l1_bot), (l2_top, _) = cm_bands
    assert l2_top - l1_bot >= floor_px, (cm_bands, l2_top - l1_bot)


# ---------------------------------------------------------------- 选句：第 1 名的短评按胜负和名次挑
def test_cited_sentences_are_tagged_for_their_context():
    """盲测 pair-12 / pair-08 的两句是渲染脚本硬塞的（不是线上挑出来的）：池里「配上一场胜利」只给赢的 MVP，
    「Someone shone more」是斗魂后段（队内垫底那两名）的句子。"""
    pool = {ln["id"]: ln for ln in K.load_pool()}
    a = next(ln for ln in pool.values() if ln["zh"] == "全队最好的数据，配上一场胜利。")
    assert (a["band"], a["result"], a["trigger"]) == ("top", "win", "mvp") and "mvp" in K.WIN_ONLY
    b = next(ln for ln in pool.values() if ln["en"] == "Decent numbers. Someone shone more.")
    assert (b["band"], b["mode"]) == ("bottom", "arena")
    assert not K.usable(a, "sr", "loss") and K.usable(a, "sr", "win")


@pytest.mark.parametrize("win", [True, False], ids=["win", "lose"])
def test_first_place_gets_a_sentence_valid_for_result_and_rank(win):
    """线上选句（commentary.assign → TemplateProvider.pick）给第 1 名（通栏那一行）的句子：档位 = top（不会拿到说
    「别人更亮 / 垫底」的后段句），胜负对得上（赢的句子不进输的卡），本句的触发词在这一局对这个人成立。"""
    pool = {ln["id"]: ln for ln in K.load_pool()}
    res = "win" if win else "loss"
    seen = 0
    for seed in range(12):
        rep = copy.deepcopy(H.rift(seed, win))
        rep.no_history = True
        K.assign(rep)
        first = P.squad(rep)[0]
        lid = (rep.comments.get("ids") or {}).get(first.key)
        if not lid:
            continue
        ln = pool.get(lid) or next(f for f in K.FALLBACK if f["id"] == lid)
        ctx = K.player_context(first, rep)
        assert ctx["pos"] == 0 and ctx["band"] == "top"
        assert ln["band"] == "top", (seed, ln)
        assert ln["result"] in ("any", res), (seed, ln)
        assert ln["trigger"] in ctx["triggers"], (seed, ln, ctx["triggers"])
        assert not (win and ln["trigger"] in K.LOSS_ONLY) and not (not win and ln["trigger"] in K.WIN_ONLY)
        seen += 1
    assert seen >= 10


@pytest.mark.parametrize("case", [(5, True, "en"), (9, False, "en"), (4, True, "zh")])
def test_card_height_constant_and_two_lines_drawn(case, monkeypatch):
    seed, win, lang = case
    keep = {}
    orig = RF._hero

    def spy(cv, r, rows, d, lg, F, head):
        out = orig(cv, r, rows, d, lg, F, head)
        keep.update(F=F, r=r)
        return out
    monkeypatch.setattr(RF, "_hero", spy)
    pk = P.card_bundle(copy.deepcopy(H.rift(seed, win)), lang, {})
    F, r = keep["F"], keep["r"]
    x0, y0, x1, y1 = F["hero"]
    assert RF.HERO_H == 98 and y1 - y0 == RF.HERO_H + (RF.HERO_GROW if r.get("title") else 0)   # 有称号 + 两行：往上加高
    assert pk["info"]["h"] == 720 and pk["info"]["layout"] == "wide"
    assert len(F["hero_cm"]) == 2 and " ".join(F["hero_cm"]) == " ".join(r["comment"].split()) or \
        "".join(F["hero_cm"]) == r["comment"]


@pytest.mark.parametrize("win", [True, False], ids=["win", "lose"])
def test_growth_only_touches_banner_bottom_and_first_place(monkeypatch, win):
    """同一张卡加高 / 不加高逐像素比：差别只在通栏（连金框 / 衬布）、它往上长进去的那一段横幅、字标（胜局字标按金框上沿让位）里；
    第 2 名起、右栏、横幅里的字一像素不动。"""
    from PIL import ImageChops, ImageDraw
    cm = "Your game. The rest tagged along." if win else "Did your part. Rest wasn't yours."
    seed = 3 if win else 5
    cvs = {}
    oframed = C._framed

    def framed(cv, *a, **k):
        cvs["cv"] = cv
        return oframed(cv, *a, **k)
    monkeypatch.setattr(C, "_framed", framed)
    got = []
    for grow in (RF.HERO_GROW, 0):
        monkeypatch.setattr(RF, "HERO_GROW", grow)
        F, _, k, info = _hero_case(monkeypatch, seed, win, "en", cm)
        got.append((F, cvs["cv"].img.convert("RGB"), info))
    (Fa, a, ia), (Fb, b, ib) = got
    assert Fa["hero_grow"] == 8 and Fb["hero_grow"] == 0 and ia["h"] == ib["h"]
    m = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v else 0)
    d = ImageDraw.Draw(m)
    o = RF.R12["frame"]
    x0, y0, x1, y1 = Fa["hero"]
    d.rectangle([0, (y0 - o) * k - 1, m.width, (y1 + 5) * k + 1], fill=0)   # 通栏 + 金框 / 错位衬布 + 长进去的那一段横幅
    for F in (Fa, Fb):
        if F.get("mark_box"):
            mx0, my0, mx1, my1 = F["mark_box"]
            d.rectangle([mx0 * k - 2, my0 * k - 2, mx1 * k + 2, my1 * k + 2], fill=0)
    assert m.getbbox() is None, m.getbbox()
