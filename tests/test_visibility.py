"""B.0.9 / B.0.10 可见性（P4a：纯函数；ach_list / ach_get / hall_of_fame.ach 接线在 P4c，届时复用这些函数）。

- ACH_HIDDEN == B.0.10 手写名单（98）∪ {cs_secret@*}；
- 未触发的隐藏成就完全不出现（列表、按名字搜索、分类计数、分母）；触发后出现；页头只有"已发现 N 个"；
- 隐藏称号同一规则；2.0.1 原来隐藏的阶梯现在可见且有进度；
- 英雄专属开启前 sealed、开启后可见；彩蛋开启前即使条件满足也不触发。
"""
import json

import pytest

from seamstress import achgen as A
from seamstress import champs as C
from seamstress import titles as T
from seamstress.postgame import HallOfFame

# B.0.10 名单，按规格逐条写出（不从代码推）
B7_H = ["sp_hexagon", "sp_all_last", "sp_penta_loss", "sp_penta_steal", "sp_penta_b2b", "sp_grinder", "sp_midnight_penta",
        "sp_no_kill_mvp", "sp_palindrome", "sp_round_dmg", "sp_carried", "sp_dmg_no_kill", "sp_double_steal",
        "sp_alpha_omega", "sp_fall", "sp_five_titles"]
OTHER_H = ["fr_lstreak_5", "coin_bust", "coin_allin", "coin_refund_10", "loan_max", "loan_capped", "loan_comeback"]
S4_H = ["hx_double_quadra", "hx_midnight_quadra", "hx_double_baron", "loan_comeback_3",       # 主线 3 ④a
        "hx_aram_pacifist", "hx_aram_cold", "hx_aram_snowstorm"]
S5_H = ["hx_rk_promo", "rs_lucky_win", "rs_lucky_win_10", "rs_lane_bully", "rs_again_3", "rs_again_5",   # 主线 3 ④b
        "rs_dragon_gone", "rs_first_in_3x", "rs_grey", "rs_fb_then", "rs_no_ult"]
S6_H = ["hx_kiwi_four_same"]                                            # 主线 3 ④c-1
TX_H = ["tx_valentine", "tx_copy_paste", "tx_golden_five", "tx_penta_interrupted", "tx_five_supports", "tx_five_marksmen",
        "tx_misery_convoy", "tx_all_nighter", "tx_marathon_session", "tx_avengers"]
OLD_HIDDEN_LADDERS = ["losses", "lstreak", "bsteal", "dsteal", "thrown", "surrl", "deaths", "fbv", "feeds", "tdeath", "mdeath",
                      "zero", "night", "tspec"]


@pytest.fixture(scope="module")
def cat():
    return A.build(A.synthetic_champs(6))


def hx_ids():
    return [e["id"] for e in A.build().entries if e["src"] == "B.12.4"]


def test_hidden_list_is_exactly_b0_10():
    hx = hx_ids()
    assert len(B7_H) == 16 and len(hx) == 65 and len(TX_H) == 10
    want = set(B7_H) | set(OTHER_H) | set(hx) | set(TX_H) | set(S4_H) | set(S5_H) | set(S6_H)
    assert len(want) == 98 + 7 + 11 + 1 and A.HIDDEN_LIST == want
    assert all(i.startswith("hx_") for i in hx)


def test_ach_hidden_equals_list_union_eggs(cat):
    eggs = {f"cs_secret@{cid}" for cid in cat.champs.ids()}
    assert cat.hidden_ids() == set(A.HIDDEN_LIST) | eggs
    assert all(A.is_hidden(i) for i in eggs) and A.is_hidden("cs_secret@99999")
    assert not A.is_hidden("cs_sig@1") and not A.is_hidden("games_10")
    assert {e["rarity"] for e in cat.entries if e["hidden"]} == {"silver", "gold", "prism"}     # 隐藏 ≠ 棱彩


def test_untriggered_hidden_never_appear(cat):
    vis = A.visible(cat, set())
    assert not [e for e in vis if e["hidden"]]
    assert all(A.status(e, set()) == "absent" for e in cat.entries if e["hidden"])
    # 按名字搜索也搜不到（模拟 ach_list 的 q）
    for q in ("六边形", "Penta Thief", "圆周率", "Avengers", "孤军", "贷款翻身"):
        assert not [e for e in vis if q in e["zh"] or q in e["en"]], q
    # 分类计数 / 分母不含未触发的隐藏
    cats: dict = {}
    for e in vis:
        cats[e["cat"]] = cats.get(e["cat"], 0) + 1
    assert cats.get("a_special", 0) == 40 - 16 + 11 + 1                      # 名场面：24 个可见 + ④a 11 个 + ④c-1 三个就够；65 个 hx_* 都不算
    # 559 / 1157（A.4 m2；主线 3 ① +20 新手首档；④a +34 个人其中 7 个隐藏、+1 组队；④b +69 个人其中 11 个隐藏；④c-1 +6 个人其中 1 个隐藏；④c-2 每季 +11 个人）
    assert A.totals(cat, set()) == {"personal": 665 - 106, "team": 1168 - 11, "champion": 23}
    assert A.hidden_found(set()) == 0


def test_triggered_hidden_appear(cat):
    got = {"sp_hexagon", "hx_pi", "tx_avengers"}
    vis = {e["id"] for e in A.visible(cat, got)}
    assert got <= vis
    assert A.totals(cat, got) == {"personal": 559 + 2, "team": 1157 + 1, "champion": 23}
    assert A.hidden_found(got | {"games_10"}) == 3                          # 只有数，没有分母


def test_champion_denominator_and_sealed(cat):
    assert A.totals(cat, set(), appeared={1, 2}) == {"personal": 559, "team": 1157, "champion": 23 + 42}
    sig, feat, egg = cat.get("cs_sig@1"), cat.get("cs_feat@1"), cat.get("cs_secret@1")
    assert A.status(sig, set()) == "sealed" and A.status(feat, set()) == "sealed" and A.status(egg, set()) == "absent"
    four = {f"{b}@1" for b in C.GENERIC_IDS[:4]}
    assert not A.opened(four, 1) and A.status(sig, four) == "sealed"
    five = four | {f"{C.GENERIC_IDS[4]}@1"}
    assert A.opened(five, 1) and A.opened_champs(five) == {1}
    assert A.status(sig, five) == "visible" and A.status(feat, five) == "visible"
    assert A.status(egg, five) == "absent"                                  # 开启了也还是隐藏，直到触发
    t = A.totals(cat, five, appeared={1})
    assert t["champion"] == 23 + 21 + 2
    t = A.totals(cat, five | {"cs_secret@1"}, appeared={1})
    assert t["champion"] == 23 + 21 + 2 + 1
    assert A.status(egg, {"cs_secret@1"}) == "visible"


def test_egg_and_specials_cannot_trigger_before_open():
    assert not A.can_trigger("cs_secret@1", set()) and not A.can_trigger("cs_sig@1", set())
    five = {f"{b}@1" for b in C.GENERIC_IDS[:5]}
    assert A.can_trigger("cs_secret@1", five) and A.can_trigger("cs_feat@1", five)
    assert not A.can_trigger("cs_secret@2", five)                           # 按英雄分开
    assert A.can_trigger("games_10", set()) and A.can_trigger("champ_games_10@1", set())


def test_hidden_titles_same_rule():
    assert A.visible_hidden_titles(set()) == []
    vis = A.visible_hidden_titles({"penta", "lucky_7"})
    assert [t[0] for t in vis] == ["penta", "lucky_7"]


def test_old_hidden_ladders_now_visible_with_progress(cat):
    for base in OLD_HIDDEN_LADDERS:
        es = [e for e in cat.entries if e["family"] == base]
        assert es and all(not e["hidden"] and A.status(e, set()) == "visible" for e in es), base
    assert not (set(T.ACH_HIDDEN) & {a[0] for a in T.ACHIEVEMENTS})
    grey = [e for e in cat.entries if e["family"] == "grey"]
    assert grey and not any(e["hidden"] for e in grey)
    hid = [e for e in cat.entries if e["family"] == "hidden"]                # 隐藏称号收集阶梯：可见，只说"发现 n 个"
    assert hid and not any(e["hidden"] for e in hid) and all("发现" in e["dzh"] for e in hid)


def test_legacy_hall_of_fame_json_never_lists_new_hidden(tmp_path):
    """hall_of_fame 接口（#10 v3）里 2.0.2 的未触发隐藏成就一个都不会出现。"""
    hof = HallOfFame(str(tmp_path / "h.json"))
    hof.data["players"]["pu-me"] = {"name": "me", "me": True, "counters": {"games": 3}, "champ": {}, "ach": {}}
    text = json.dumps(hof.to_json(), ensure_ascii=False)
    leaked = [i for i in A.HIDDEN_LIST if f'"{i}"' in text] + [i for i in ("cs_secret", "hx_", "tx_") if i in text]
    assert leaked == []
    assert "achievements" not in hof.to_json()["players"][0]                    # M4：#10 不再带 2.0.1 成就全表
