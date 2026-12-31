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
    assert seen == [W]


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
            ys = RF.hero_ys(titled, n)
            order = ["name", "champ"] + (["title"] if titled else []) + (["cm"] if n else []) + ["bar"]
            vals = [ys[k] for k in order]
            assert vals == sorted(vals)
            last_cm = ys["cm"] + RF.HERO_CM_LH * (n - 1) if n else None
            if n:
                assert ys["bar"] - last_cm >= 10                           # 缝线不碰第二行的下伸部
            assert ys["bar"] <= RF.HERO_H - 6 and ys["name"] >= 15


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
    assert y1 - y0 == RF.HERO_H == 98
    assert pk["info"]["h"] == 720 and pk["info"]["layout"] == "wide"
    assert len(F["hero_cm"]) == 2 and " ".join(F["hero_cm"]) == " ".join(r["comment"].split()) or \
        "".join(F["hero_cm"]) == r["comment"]
