"""评分 v4（playstyle.py）：打法 / 强项加成 / 致命短板 / 分位校准 / 门槛换算 / 分解显示。

① 单元：打法归类、不封顶分、全场第一加分、短板与「死亡换产出」、分位表单调与压缩、输方折半、门槛换算
② 性质：模拟对局（固定种子，V4 / V5 / 没时间线）全部不变量；斗魂 / 大乱斗 / 其他模式和 v3 完全一样
③ 显示：分解文字、KDA 显示总数（打分仍按每 10 分钟）
"""
from __future__ import annotations

import math
import os
import sys
import random
import types

import pytest

from seamstress import ach_expand2 as AX, commentary as C, playstyle as PS, playstyle_cal as CAL, postgame as P, score8 as S
from tests import r210_sim as SIM
from tests import ws3_games


def rated(g, *, match=True, timeline=True):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"] if match else None, "timeline": g["timeline"] if timeline else None,
                         "rank": {"tier": "GOLD", "division": "II", "n": 9}})
    P.assign_titles(rep)
    return rep


# ================================================================ ① 单元
def test_arch_weights_sum_to_one_and_cores_are_dims():
    for name, (core, w) in PS.ARCH.items():
        assert set(w) == set(PS.DIMS) and abs(sum(w.values()) - 1) < 1e-9, name
        assert set(core) <= set(PS.DIMS) and core, name
        assert all(w[k] >= max(w[d] for d in PS.DIMS if d not in core) - 1e-9 for k in core[:1]), name   # 第一核心维是最重的之一
        assert name in PS.ARCH_NAMES["zh"] and name in PS.ARCH_NAMES["en"]


@pytest.mark.parametrize("dims, want", [
    ({"kda": 80, "dmg": 95, "tank": 40, "farm": 90, "support": 50, "cc": 30, "map": 20, "survive": 70}, "carry"),
    ({"kda": 50, "dmg": 40, "tank": 90, "farm": 40, "support": 60, "cc": 85, "map": 30, "survive": 60}, "frontline"),
    ({"kda": 60, "dmg": 30, "tank": 40, "farm": 20, "support": 90, "cc": 40, "map": 95, "survive": 55}, "vision"),
    ({"kda": 60, "dmg": 30, "tank": 40, "farm": 20, "support": 92, "cc": 40, "map": 50, "survive": 85}, "enchanter"),
    ({"kda": 60, "dmg": 30, "tank": 40, "farm": 20, "support": 80, "cc": 95, "map": 50, "survive": 50}, "engage"),
    ({"kda": 60, "dmg": 90, "tank": 88, "farm": 50, "support": 40, "cc": 40, "map": 30, "survive": 60}, "bruiser"),
])
def test_archetype_by_strengths_not_role(dims, want):
    assert PS.archetype(dims) == want


def test_taking_damage_without_surviving_is_not_a_strength():
    """光挨打不算强项：承伤 95 但存活 20 → 不归前排 / 战士。"""
    d = {"kda": 30, "dmg": 50, "tank": 95, "farm": 45, "support": 40, "cc": 35, "map": 30, "survive": 20}
    assert PS.archetype(d) not in ("frontline", "bruiser")
    d["survive"] = 60
    assert PS.archetype(d) in ("frontline", "bruiser")


def test_uncapped_extrapolates_only_above_median():
    assert PS._uncapped("hi", 30, (10, 20)) == pytest.approx(130)
    assert PS._uncapped("hi", 5, (10, 20)) is None
    assert PS._uncapped("lo", 0.5, (2.0, 1.0)) == pytest.approx(110)
    assert PS._uncapped("diff", -5, (0, 10)) is None


def test_cal_tables_monotone_and_cover_every_role():
    for role in S.ROLES:
        k = CAL.CAL[role]
        assert len(k) == len(PS.CAL_PCTS)
        xs, ys = [x for x, _ in k], [y for _, y in k]
        assert xs == sorted(xs) and ys == sorted(ys), role
        assert abs(ys[7] - PS.CAL_MU) < 1e-6                       # 第 50 百分位 → 目标均值
    resc = CAL.RESCALE
    assert [x for x, _ in resc] == sorted(x for x, _ in resc) and [y for _, y in resc] == sorted(y for _, y in resc)
    assert 1.0 < CAL.GAP_K < 2.0


def test_calibrate_monotone_bounded_and_compressed_below():
    for role in S.ROLES:
        prev = -1.0
        for x in [i * 0.5 for i in range(-400, 400)]:
            y = PS.calibrate(role, x)
            assert 0.0 <= y <= 100.0 and y >= prev - 1e-9 and math.isfinite(y)
            prev = y
        lo = CAL.CAL[role][0]
        # 最低一档以下：不是直接夹到 0（同局并列 3.0 的来源），而是逐步压缩
        assert 0 < PS.calibrate(role, lo[0] - 5) < lo[1]
        assert PS.calibrate(role, lo[0] - 10) < PS.calibrate(role, lo[0] - 5)


def test_losers_above_14_are_halved():
    x = CAL.CAL["MIDDLE"][-1][0] + 50
    hi = PS.final("MIDDLE", x, True)
    assert PS.LOSE_KNEE < hi < 100.0                                    # 上尾压缩：不顶到 16.0
    lose = PS.final("MIDDLE", x, False)
    assert lose == pytest.approx(PS.LOSE_KNEE + 0.5 * (hi - PS.LOSE_KNEE))
    mid = CAL.CAL["MIDDLE"][7][0]
    assert PS.final("MIDDLE", mid, True) == PS.final("MIDDLE", mid, False)   # 14 分以下不受影响


def test_threshold_rescale_only_for_rift():
    for t in (12.0, 40.0, 43.0, 52.0, 58.0, 68.0):
        assert PS.th(t, "aram") == t and PS.th(t, "arena") == t and PS.th(t, "generic") == t
        assert 0 <= PS.th(t, "sr") <= 100
    assert PS.th(40, "sr") < PS.th(43, "sr") < PS.th(58, "sr") < PS.th(68, "sr")
    assert PS.gap(6.0, "sr") == pytest.approx(6.0 * CAL.GAP_K) and PS.gap(6.0, "aram") == 6.0


def test_breakdown_text():
    b = {"arch": "carry", "peak": 1.8, "pen": 2.4}
    assert PS.breakdown_text(b, "zh") == "打法：输出核心 · 强项 +1.8 · 短板 −2.4"
    assert PS.breakdown_text(b, "en") == "Style: Carry · Strengths +1.8 · Weak spots −2.4"
    assert PS.breakdown_text({"arch": "none", "peak": 0, "pen": 0}, "zh") == "打法：无明显强项"
    assert PS.breakdown_text({}, "zh") == "" and PS.breakdown_text(None, "en") == ""


def test_breakdown_text_says_why():
    """George 2026-12-30：详情里写清楚为什么加分、为什么扣分。"""
    b = {"arch": "engage", "peak": 1.8, "pen": 0.7, "firsts": ["kills", "kda_ratio"], "why": ["deaths", "kda"],
         "lane": -0.3, "lane_dims": [("farm", -1.0), ("kda", -0.6), ("dmg", -0.07), ("tank", 0.4)]}
    assert PS.breakdown_text(b, "zh") == ("打法：开团 · 强项 +1.8（全场击杀最多、KDA 最高） · 短板 −0.7（死得太多、KDA 太低）"
                                          " · 对位 −0.3（发育、KDA、输出被对手压）")
    assert PS.breakdown_text(b, "en") == ("Style: Engage · Strengths +1.8 (most kills, best KDA in the lobby)"
                                          " · Weak spots −0.7 (too many deaths, KDA too low) · Matchup −0.3 (farm, KDA, damage behind opponent)")
    # 没有全场第一 → 写拿了加成的核心维；全场第一是 ASCII 开头 → 中间留空格
    assert PS.breakdown_text({"arch": "engage", "peak": 0.5, "peak_dims": ["survive"]}, "zh") == "打法：开团 · 强项 +0.5（生存突出）"
    assert "全场 KDA 最高" in PS.breakdown_text({"arch": "carry", "peak": 0.5, "firsts": ["kda_ratio"]}, "zh")
    # 三种加成都有：一组一句，组间「；」；每项都写（不截断）
    full = {"arch": "carry", "peak": 1.3, "firsts": ["kills", "kda_ratio", "dmg_pm", "cs_pm"], "seconds": ["kp", "cc_pm"],
            "peak_dims": ["farm", "dmg"]}
    assert PS.breakdown_text(full, "zh") == ("打法：输出核心 · 强项 +1.3（全场击杀最多、KDA 最高、分均伤害最高、补刀最多；"
                                             "参团率、控制全场前二；发育、输出突出）")
    assert PS.breakdown_text(full, "en") == ("Style: Carry · Strengths +1.3 (most kills, best KDA, most damage/min, most CS in the lobby; "
                                             "kill participation, CC: top 2 in the lobby; strong farm, damage)")
    # 对位写和总方向一致的全部维度（反方向的承伤不写）；旧分解（没有原因字段）照旧只写数字
    assert "承伤" not in PS.breakdown_text(b, "zh")
    assert PS.breakdown_text({"arch": "carry", "peak": 1.8, "pen": 2.4}, "zh") == "打法：输出核心 · 强项 +1.8 · 短板 −2.4"


def test_breakdown_reasons_match_real_games():
    """真实模拟局：每个出现的加分 / 扣分都有原因（强项有第一或核心维，短板有死亡 / KDA）。"""
    import hof_identity as H
    from seamstress import postgame as P
    seen = 0
    for seed, win in ((3, True), (5, False), (7, True)):
        for p in P.squad(H.rift(seed, win)):
            t = PS.breakdown_text(p.brk, "zh")
            for tag in ("强项 +", "短板 −"):
                if tag in t:
                    seen += 1
                    assert t.split(tag, 1)[1].split(" · ")[0].endswith("）"), t
    assert seen >= 8


def test_kda_shows_totals_but_scores_per_10():
    name, text = S.sub_text("kills", 2.3, "zh", {"k": 7, "d": 3, "a": 12})
    assert (name, text) == ("击杀", "7")
    assert S.sub_text("deaths", 1.0, "en", {"k": 7, "d": 3, "a": 12}) == ("Deaths", "3")
    assert S.sub_text("kills", 2.3, "zh") == (S.label("kills", "zh"), S.fmt("kills", 2.3, "zh"))   # 没给总数：旧写法
    assert S.sub_text("dmg_pm", 900, "zh", {"k": 1}) == (S.label("dmg_pm", "zh"), S.fmt("dmg_pm", 900, "zh"))
    # 打分口径不变：同样的 K/D/A，局越长每 10 分钟越少
    assert S.BY_ID["kills"].zh.startswith("击杀 / 10 分钟")


def test_achievement_thresholds_v4_only_for_v4_games():
    class G:
        def __init__(self, scv):
            self._rep = type("R", (), {"score8": {"scv": scv}})()
    assert AX._v4(G(4), 1.0, 2.0) == 2.0 and AX._v4(G(3), 1.0, 2.0) == 1.0 and AX._v4(None, 1.0, 2.0) == 1.0
    # 现在两套取同一个数（Riot 数据复核后）：峡谷 v4 前 ~1% / 赢方最低 ~0.5%
    assert AX.SCORE_TOP_V4 == 15.4 and AX.LOSER_FLOOR_V4 == 5.0


# ================================================================ ② 性质（模拟对局）
SEEDS = list(range(1, 61))


@pytest.fixture(scope="module")
def sims():
    out = []
    for seed in SEEDS:
        for v5, tl in ((False, True), (True, True), (True, False)):
            g = SIM.simulate(seed, v5=v5, win100=bool(seed % 2), minutes=random.Random(seed).uniform(16, 45))
            out.append(rated(g, timeline=tl))
    return out


def test_v4_invariants_on_simulated_games(sims):
    for rep in sims:
        m = rep.score8
        assert m["profile"] == "sr" and m["scv"] == 4
        ps = [p for p in rep.players if not p.afk]
        disp = [S.disp(p.total) for p in ps]
        assert all(3.0 <= x <= 16.0 and math.isfinite(x) for x in disp)
        assert sum(1 for x in disp if x <= 3.0) <= 1                                   # 不会一堆人并列 3.0
        best = max(ps, key=lambda p: p.total)
        assert not (best.deaths >= 10 and best.kills + best.assists <= 5)              # MVP 不是 0/10
        losers = [p for p in ps if not p.win]
        assert sum(1 for p in losers if S.disp(p.total) >= 14.0) < 4                   # 输方不会一起被拉到 14+
        for p in ps:
            assert p.brk and p.brk["arch"] in (*PS.ARCH, "none") and p.brk["peak"] >= 0 and p.brk["pen"] >= 0
            assert set(p.brk["why"]) <= {"deaths", "kda"}


def test_v4_is_deterministic(sims):
    g = SIM.simulate(7, v5=True, win100=True)
    a, b = rated(g), rated(g)
    assert [p.total for p in a.players] == [p.total for p in b.players]
    assert [p.brk for p in a.players] == [p.brk for p in b.players]


def test_v4_spreads_more_than_v3(sims):
    """同一批模拟局：v4 同局最高 − 最低比 v3 大（v3 = 同一次评分里留下的 res["v3"]）。"""
    span3, span4 = [], []
    for seed in SEEDS[:30]:
        g = SIM.simulate(seed, v5=True, win100=bool(seed % 2))
        rep = P.parse(g["eog"])
        P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"]})
        gv = S.GV(rep, rep.match, rep.timeline)
        res = S.score(gv)
        span3.append(max(res["v3"]) - min(res["v3"]))
        span4.append(max(res["totals"]) - min(res["totals"]))
    assert sum(span4) / len(span4) > 1.15 * sum(span3) / len(span3)


@pytest.mark.parametrize("seed", range(1, 9))
@pytest.mark.parametrize("mode", ["ARAM", "CHERRY", "URF"])
def test_other_modes_untouched(seed, mode):
    """斗魂 / 大乱斗 / 其他模式：总分 = v3 原逻辑，没有分解、scv 3。"""
    rep = ws3_games.game(seed, mode)
    S.rate(rep)
    assert rep.score8.get("scv", 3) == 3
    assert all(not p.brk for p in rep.players)
    # PM：斗魂 / 大乱斗 / 其他模式这次不动——总分和 main（0a33dfc）逐个一致（夹具由 main 上同一段代码生成）
    import json
    import os
    ref = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "score_v4_other_modes_main.json")))
    assert [round(p.total, 4) for p in rep.players] == ref[f"{mode}:{seed}"]


def test_snapshots_keep_v3(sims):
    """领先曲线的分钟快照不走 v4（快照没有存活 / 视野等整局数据）。"""
    g = SIM.simulate(3, v5=True, win100=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"]})
    gv = S.GV(rep, rep.match, rep.timeline)
    gv.snapshot = True
    gv.cut = 15 * 60000
    res = S.score(gv)
    assert res["scv"] == 3 and "v3" not in res


def test_afk_scores_zero_and_no_breakdown():
    g = SIM.simulate(11, v5=True, win100=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"]})
    gv = S.GV(rep, rep.match, rep.timeline)
    gv.pvs[3].afk = True
    res = S.score(gv)
    assert res["totals"][3] == 0.0 and res["brk"][3] == {}


def test_commentary_thresholds_follow_rescale():
    """峡谷的 MVP 门槛 = v3 的 58 按同百分位换算后的值。"""
    c = {"profile": "sr", "n": 5, "total": PS.th(C.HI, "sr") + 0.01, "lobby_avg": 40.0, "dims": {}, "mins": 30.0, "role": "MIDDLE",
         "place": 0, "pos": 0, "win": True, "kda": 3.0, "share": 0.1, "d": 3, "k": 5, "a": 5, "tshare": 0.1, "med_deaths": 4,
         "cc": 0, "heal": 0, "kp": 0.5, "ganks": 0, "obj": None, "vis": None, "lane_cs": None, "lane_adv": None, "teams": 2}
    assert any(t == "mvp" for _s, t in C._top_triggers(c))
    c["total"] = PS.th(C.HI, "sr") - 0.5
    assert not any(t == "mvp" for _s, t in C._top_triggers(c))


# ================================================================ ④ 复审后补（R212）
def _res(raw: dict, dims=None, n=10):
    """最小的 score8 结果：raw = {小维度: [10 人的原始值]}。"""
    dims = dims or [{k: 50.0 for k in PS.DIMS} for _ in range(n)]
    return {"raw": raw, "dims": dims, "norms": {}}


def _lobby(me: dict, others: dict):
    return {mid: [me.get(mid, others[mid])] + [others[mid]] * 9 for mid in others}


BASE_RAW = {"dmg_pm": 700.0, "gold_pm": 420.0, "kills": 2.0, "tank_pm": 1500.0, "cc_pm": 1.0,
            "heal_shield": 100.0, "vis_pm": 1.0, "assists": 2.5}


@pytest.mark.parametrize("me, want", [
    ({"dmg_pm": 1400, "gold_pm": 560, "kills": 3.0}, "carry"),                         # 输出 + 经济
    ({"kills": 6.0, "assists": 4.0, "dmg_pm": 800, "gold_pm": 380}, "assassin"),       # 击杀为主（派克）
    ({"dmg_pm": 1100, "tank_pm": 2800}, "bruiser"),                                    # 输出 + 承伤
    ({"tank_pm": 3200, "cc_pm": 2.6, "dmg_pm": 500}, "frontline"),                     # 承伤 + 控制（女坦）
    ({"cc_pm": 2.8, "assists": 6.0, "dmg_pm": 350, "gold_pm": 300}, "engage"),         # 控制 + 助攻
    ({"heal_shield": 450, "assists": 6.0, "dmg_pm": 300, "gold_pm": 290}, "enchanter"),  # 治疗护盾（露露）
])
def test_archetype_reads_what_was_done_in_this_lobby(me, want):
    sig = PS.signature(S, _res(_lobby(me, BASE_RAW)), 0)
    assert PS.archetype({}, sig) == want


def test_low_economy_support_is_not_a_carry():
    """复审 M2：辅助按分路归一化后各维都在 50 附近，旧算法 59% 被认成输出核心。现在看全场占比。"""
    me = {"dmg_pm": 330, "gold_pm": 280, "kills": 0.7, "assists": 5.5, "cc_pm": 1.6}
    p = PS.mix(PS.signature(S, _res(_lobby(me, BASE_RAW)), 0))
    assert max(p, key=p.get) != "carry" and p.get("carry", 0) < 0.1


def test_tank_without_surviving_does_not_count_as_tank_signature():
    dims = [{k: 50.0 for k in PS.DIMS} for _ in range(10)]
    dims[0]["survive"] = 20.0
    sig = PS.signature(S, _res(_lobby({"tank_pm": 3500}, BASE_RAW), dims), 0)
    assert sig["tank"] <= 1.0


def test_mix_is_a_distribution_and_continuous():
    """边界上不跳分：特征微调，混合比例只微动。"""
    sig = {"dmg": 1.3, "gold": 1.2, "kill": 1.25, "tank": 1.28, "cc": 1.0, "ast": 1.0, "heal": 0.2, "vis": 0.5}
    p = PS.mix(sig)
    assert abs(sum(p.values()) - 1) < 1e-9 and all(v >= PS.SOFT_MIN - 1e-9 for v in p.values())
    q = PS.mix({**sig, "tank": 1.29})
    assert all(abs(p.get(a, 0) - q.get(a, 0)) < 0.1 for a in set(p) | set(q))
    assert PS.mix({}) == {"carry": 1.0}


def test_lobby_best_ties_split_the_bonus():
    S0 = S
    raw = {"kills": [10.0, 10.0] + [2.0] * 8}
    a, fa = PS.lobby_best(S0, {"raw": raw}, 0, "carry")
    raw1 = {"kills": [10.0, 5.0] + [2.0] * 8}
    b, fb = PS.lobby_best(S0, {"raw": raw1}, 0, "carry")
    assert fa == [] and fb == ["kills"]
    assert a == pytest.approx(PS.BEST_SECOND) and b == pytest.approx(PS.BEST_FIRST * 2)   # 并列 = 第二名的加分
    # 连续：领先一点点只多一点点
    prev = a
    for k in (10.01, 10.05, 10.1, 10.5, 12, 15, 20, 30):
        v, _ = PS.lobby_best(S0, {"raw": {"kills": [k, 10.0] + [2.0] * 8}}, 0, "carry")
        assert v >= prev - 1e-9 and v - prev < 2.0
        prev = v


def test_calibrate_nan_and_no_role_table():
    assert PS.calibrate("MIDDLE", float("nan")) == 0.0
    assert "" in CAL.CAL and len(CAL.CAL[""]) == len(PS.CAL_PCTS)
    mid = CAL.CAL[""][7][0]
    assert PS.calibrate("", mid) == pytest.approx(PS.CAL_MU)          # 无分路的人不会堆在 3.0
    assert PS.calibrate("SOMETHING_ELSE", mid) == pytest.approx(PS.CAL_MU)


def test_upper_tail_compressed_not_tied_at_16():
    for role in S.ROLES:
        top = CAL.CAL[role][-1][0]
        ys = [PS.calibrate(role, top + d) for d in (0, 10, 20, 40, 80)]
        assert ys == sorted(ys) and len(set(round(y, 3) for y in ys)) == len(ys) and ys[-1] < 100.0


class _PV:
    def __init__(self, opp=None, afk=False):
        self.opp, self.afk = opp, afk


class _GV:
    def __init__(self, pvs):
        self.pvs = pvs


def test_lane_edge_rewards_crushing_and_punishes_being_crushed():
    a, b = _PV(), _PV()
    a.opp, b.opp = b, a
    gv = _GV([a, b])
    me = {"farm": 85, "kda": 80, "dmg": 80, "tank": 50}
    op = {"farm": 40, "kda": 35, "dmg": 45, "tank": 50}
    res = {"dims": [me, op]}
    ea, da = PS.lane_edge(gv, res, 0, a)
    eb, _ = PS.lane_edge(gv, res, 1, b)
    assert 0.5 < ea <= 1.0 and eb == pytest.approx(-ea) and {k for k, _ in da} == {"farm", "kda", "dmg"}
    # 差距很小不算
    assert PS.lane_edge(gv, {"dims": [{"farm": 52, "kda": 50}, {"farm": 48, "kda": 51}]}, 0, a) == (0.0, [])
    # 没有对手 / 对手挂机 → 0
    assert PS.lane_edge(gv, res, 0, _PV()) == (0.0, [])
    b.afk = True
    assert PS.lane_edge(gv, res, 0, a) == (0.0, [])
    # 影响有界：中段约 +0.8 / −0.6 显示分
    mid = CAL.CAL["MIDDLE"][7][0]
    up = (PS.final("MIDDLE", mid, True, 1.0) - PS.final("MIDDLE", mid, True)) * S.DISP_K
    dn = (PS.final("MIDDLE", mid, True) - PS.final("MIDDLE", mid, True, -1.0)) * S.DISP_K
    assert 0.5 < up < 1.1 and 0.35 < dn < 0.85 and up > dn


def test_tank_per_gold_is_back_and_bonus_only():
    m = S.BY_ID["tank_gold"]
    assert m.dim == "tank" and m.bonus and m.weight("TOP") <= 0.10 + 1e-9
    assert "tank_gold" not in S.RETIRED and S.SUB_NAMES["tank_gold"][0] == "每千金币承伤"
    assert S.fmt("tank_gold", 4.71) == "4,710"


def test_tank_per_gold_never_lowers_a_rating(monkeypatch):
    """只加分：基线抬到够不着（这一项分数最低）时，承伤维和没有这一项一样；正常基线下只会更高。"""
    def sims_tank():
        out = []
        for seed in SEEDS[:10]:
            g = SIM.simulate(seed, v5=True, win100=bool(seed % 2), minutes=random.Random(seed).uniform(16, 45))
            out.append([p.six.get("tank") for p in rated(g).players])
        return out
    normal = sims_tank()
    monkeypatch.setitem(S.BASE, "tank_gold", {r: (1e9, 2e9) for r in S.BASE["tank_pm"]})
    floor = sims_tank()
    pairs = [(a, b) for ra, rb in zip(normal, floor) for a, b in zip(ra, rb) if a is not None and b is not None]
    assert pairs and all(a >= b - 1e-9 for a, b in pairs) and any(a > b + 1e-6 for a, b in pairs)


def test_breakdown_reports_actual_effect_and_lane(sims):
    for rep in sims:
        for p in rep.players:
            if not p.brk:
                continue
            assert abs(p.brk["lane"]) <= 1.2 and p.brk["peak"] <= 13 and p.brk["pen"] <= 13
            assert ("对位 " in PS.breakdown_text(p.brk, "zh")) == (abs(p.brk["lane"]) >= 0.2)


def test_mutation_mix_matters(sims, monkeypatch):
    """变异：打法权重关掉（MIX = 0），至少有人分数变化——说明打法确实在起作用。"""
    rep = sims[0]
    before = [p.total for p in rep.players]
    monkeypatch.setattr(PS, "MIX", 0.0)
    after = [p.total for p in rated(SIM.simulate(SEEDS[0], v5=False, win100=bool(SEEDS[0] % 2),
                                                 minutes=random.Random(SEEDS[0]).uniform(16, 45))).players]
    assert max(abs(a - b) for a, b in zip(before, after)) > 0.5


# ================================================================ ⑤ 第三轮（复审 7.0 / 测试 7 分的意见）
def _kda_pen(k, d, a):
    """index() 里 KDA 那部分（未乘 FATAL_K / 抵消）。"""
    class PV:
        role = "MIDDLE"
    pen = 0.0
    for lim, span, full in PS.KDA_PEN:
        short = lim * max(1.0, d) - (k + a)
        if short > 0:
            pen += full * min(1.0, short / (span * max(d, 5.0))) * min(1.0, d / PS.KDA_DEATHS_FULL)
    return pen


@pytest.mark.parametrize("deaths", [1, 2, 3, 4, 7, 12])
def test_kda_penalty_moves_little_per_assist(deaths):
    """复审 M-B（第三轮）：按「每加一个助攻」测——死得少时多一个助攻也不会跳分（以前 0/2/1 → 0/2/2 跳 1.3）。"""
    steps = [_kda_pen(0, deaths, a) - _kda_pen(0, deaths, a + 1) for a in range(0, 20)]
    assert all(st >= -1e-9 for st in steps)                       # 多助攻不会多扣
    assert max(steps) * PS.FATAL_K * S.DISP_K < 0.5                # 校准前 < 0.5，校准中段斜率约 0.7 → 一个助攻最多约 0.35 显示分
    assert _kda_pen(0, deaths, 20) == 0.0


def test_feeding_does_not_make_a_frontliner():
    """复审 M-A：一直送的人挨打最多，但不算承伤强项：承伤特征按存活渐变到 0。"""
    assert PS.tank_gate(10) == 0.0 and PS.tank_gate(60) == 1.0 and 0 < PS.tank_gate(42) < 1
    dims = [{k: 50.0 for k in PS.DIMS} for _ in range(10)]
    dims[0]["survive"] = 15.0
    me = {"tank_pm": 3200, "dmg_pm": 500, "gold_pm": 330, "kills": 0.5, "assists": 1.0, "cc_pm": 0.9}
    sig = PS.signature(S, _res(_lobby(me, BASE_RAW), dims), 0)
    assert sig["tank"] == 0.0 and PS.archetype({}, sig) not in ("frontline", "bruiser")
    raw = {"tank_pm": [3200.0] + [1500.0] * 9, "taken_pm": [2000.0] + [900.0] * 9}
    b, firsts = PS.lobby_best(S, {"raw": raw}, 0, "frontline", PS.tank_gate(15.0))
    assert b == 0.0 and not set(firsts) & {"tank_pm", "taken_pm"}
    # 存活越过门槛附近时承伤的「全场第一」按比例给，不一刀切
    vals = [PS.lobby_best(S, {"raw": raw}, 0, "frontline", PS.tank_gate(sv))[0] for sv in range(25, 61)]
    assert vals == sorted(vals) and max(b - a for a, b in zip(vals, vals[1:])) < 1.0


def test_lobby_best_needs_more_than_the_role_norm():
    """辅助的插眼 / 助攻在全场本来就最多：小维度分不到 60 不算「全场第一」。"""
    raw = {"wards_pm": [1.5] + [0.4] * 9}
    assert PS.lobby_best(S, {"raw": raw, "norms": {"wards_pm": [55.0] + [50.0] * 9}}, 0, "vision")[0] == 0.0
    assert PS.lobby_best(S, {"raw": raw, "norms": {"wards_pm": [85.0] + [50.0] * 9}}, 0, "vision")[0] > 0


def test_calibrate_inf():
    assert PS.calibrate("TOP", float("inf")) == 100.0 and PS.calibrate("TOP", float("-inf")) == 0.0


def test_lane_effect_capped_after_calibration():
    for role in S.ROLES:
        for x in [CAL.CAL[role][j][0] for j in range(len(PS.CAL_PCTS))]:
            up = PS.final(role, x, True, 1.0) - PS.final(role, x, True)
            dn = PS.final(role, x, True) - PS.final(role, x, True, -1.0)
            assert -1e-9 <= up <= PS.LANE_CAP[0] + 1e-9 and -1e-9 <= dn <= PS.LANE_CAP[1] + 1e-9


def test_strength_bonus_does_not_depend_on_style_mix(monkeypatch):
    """强项加成取所有打法里最强的一组：打法占比变了，强项加成不变（测试 7 分：多拿助攻反掉 1 分）。"""
    g = SIM.simulate(3, v5=True, win100=True, minutes=30)
    rep = rated(g)
    before = [(p.brk or {}).get("peak") for p in rep.players]
    monkeypatch.setattr(PS, "mix", lambda sig, fit=None: {"vision": 1.0})
    after = [(p.brk or {}).get("peak") for p in rated(g).players]
    # 分解里的 peak 是校准后的实际影响，基准分变了会略动；但不会因为打法换成「视野」就整体塌掉
    pairs = [(a, b) for a, b in zip(before, after) if a is not None and b is not None]
    assert pairs and all(abs(a - b) <= 0.3 for a, b in pairs)        # 强项加成与打法无关，只随基准分的校准斜率微动


def test_more_assists_or_kills_rarely_cost_points():
    """单调性抽查：模拟局里给一个人 +3 助攻 / +3 击杀，掉分的人不多，最多掉一点点（打法权重变了的余量）。"""
    import copy
    worst = 0.0
    for seed in SEEDS[:8]:
        g = SIM.simulate(seed, v5=True, win100=bool(seed % 2), minutes=random.Random(seed).uniform(20, 40))
        base = rated(g)
        for idx in (0, 4, 7):
            for key in ("assists", "kills"):
                g2 = copy.deepcopy(g)
                for blob in (g2["eog"], g2["match"]):
                    _bump(blob, idx, key, 3)
                after = rated(g2)
                assert getattr(after.players[idx], key) == getattr(base.players[idx], key) + 3
                worst = min(worst, S.disp(after.players[idx].total) - S.disp(base.players[idx].total))
    assert worst > -0.5


def _bump(blob, idx, key, n):
    """在 eog / match 两份原始数据里给第 idx 个人的 key 加 n（找到哪种字段名就改哪种）。"""
    names = {"assists": ("assists", "ASSISTS"), "kills": ("kills", "CHAMPIONS_KILLED")}[key]
    seen = [0]

    def walk(o):
        if isinstance(o, dict):
            for k in names:
                if k in o and isinstance(o[k], (int, float)):
                    if seen[0] == idx:
                        o[k] += n
                    seen[0] += 1
                    return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(blob)


def test_frontline_needs_both_tank_and_cc_and_assassin_is_not_just_kills():
    """第三轮：控制高的法师辅助（承伤低）不是前排；击杀多但输出更突出 / 很能扛的不是刺客。"""
    mage = {"tank": 0.6, "cc": 2.1, "dmg": 0.9, "gold": 0.8, "kill": 0.7, "ast": 1.2, "heal": 0.2, "vis": 0.9}
    assert PS.archetype({}, mage) != "frontline"
    garen = {"tank": 1.8, "cc": 0.8, "dmg": 2.0, "gold": 1.6, "kill": 2.4, "ast": 1.0, "heal": 0.1, "vis": 0.5}
    assert PS.archetype({}, garen) != "assassin"
    pyke = {"tank": 0.5, "cc": 1.2, "dmg": 0.9, "gold": 0.9, "kill": 2.2, "ast": 1.6, "heal": 0.0, "vis": 1.0}
    assert PS.archetype({}, pyke) == "assassin"


def test_more_cc_or_damage_rarely_costs_points():
    """单调性抽查（控制 / 输出）：模拟局里加 40 秒控制或伤害 ×1.3，掉分不超过 0.3 显示分。"""
    import copy
    worst = 0.0
    keys = {"cc": ("timeCCingOthers", "TIME_CCING_OTHERS"), "dmg": ("totalDamageDealtToChampions", "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS")}
    for seed in SEEDS[:8]:
        g = SIM.simulate(seed, v5=True, win100=bool(seed % 2), minutes=random.Random(seed).uniform(20, 40))
        base = rated(g)
        for idx in (1, 4, 8):
            for kind, names in keys.items():
                g2 = copy.deepcopy(g)
                for blob in (g2["eog"], g2["match"]):
                    _scale(blob, idx, names, (lambda v: v + 40) if kind == "cc" else (lambda v: v * 1.3))
                worst = min(worst, S.disp(rated(g2).players[idx].total) - S.disp(base.players[idx].total))
    assert worst > -0.3


def _scale(blob, idx, names, fn):
    seen = [0]

    def walk(o):
        if isinstance(o, dict):
            for k in names:
                if k in o and isinstance(o[k], (int, float)):
                    if seen[0] == idx:
                        o[k] = fn(o[k])
                    seen[0] += 1
                    return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(blob)


# ================================================================ ⑥ PM 复审 PR 149
class _FS:
    """fatal() 只用到 S._n：从 pv.stats 里取数。"""
    @staticmethod
    def _n(pv, key):
        return float(pv.stats.get(key, 0))


class _FB:
    @staticmethod
    def get(mid, role):
        return (1.9, 1.0)


def _fat(role, k, d, a, dmg_death=50.0, kp=50.0, mins=30.0):
    pv = types.SimpleNamespace(role=role, stats={"kills": k, "deaths": d, "assists": a})
    res = {"norms": {"dmg_death": [dmg_death], "kp": [kp]}}
    return PS.fatal(_FS, types.SimpleNamespace(mins=mins), res, 0, pv, _FB)[0]


def test_dying_a_lot_but_trading_well_is_punished_less():
    """PM 要求的机制：同样死 10 次，每条命打出很多输出（刺客）比没产出的人扣得轻；辅助只看每条命输出，参团率不算。"""
    low = _fat("MIDDLE", 3, 10, 2, dmg_death=40, kp=40)
    trade = _fat("MIDDLE", 12, 10, 4, dmg_death=95, kp=60)
    assert 0 < trade < low * 0.75
    assert _fat("MIDDLE", 3, 10, 2, dmg_death=40, kp=95) < low                  # 非辅助：参团率高也减轻
    assert _fat("UTILITY", 3, 10, 2, dmg_death=40, kp=95) == pytest.approx(_fat("UTILITY", 3, 10, 2, dmg_death=40, kp=40))
    assert _fat("UTILITY", 3, 10, 2, dmg_death=95, kp=40) < _fat("UTILITY", 3, 10, 2, dmg_death=40, kp=40)
    assert _fat("MIDDLE", 5, 2, 5) == 0.0                                       # 没死多少：不扣


def test_offset_switch_matters(monkeypatch):
    """变异：OFFSET_K = 0（取消减轻）必须被测试抓到。"""
    a = _fat("MIDDLE", 12, 10, 4, dmg_death=95, kp=60)
    monkeypatch.setattr(PS, "OFFSET_K", 0.0)
    assert _fat("MIDDLE", 12, 10, 4, dmg_death=95, kp=60) > a * 1.3


def _golden():
    import gzip
    import json
    import os
    import sys
    here = os.path.dirname(__file__)
    sys.path.insert(0, os.path.join(here, "..", "tools"))
    import riot_calib_fetch as F
    with gzip.open(os.path.join(here, "fixtures", "score_v4_golden.jsonl.gz"), "rt", encoding="utf-8") as f:
        games = [F.restore(json.loads(line)) for line in f]
    return games, json.load(open(os.path.join(here, "fixtures", "score_v4_golden.json"), encoding="utf-8"))


def _rate_riot(m, tl):
    from cloudbot import adapter
    rep = adapter.build_report(m, tl, [])
    S.rate(rep, rep.match, rep.timeline)
    return rep


def test_more_of_anything_never_costs_more_than_0_13_on_real_games():
    """PM：单项正向增加（击杀 / 助攻 +10%（至少 +1）、输出 / 控制 / 视野 +10%）本人回落 ≤ 0.13 显示分。
    这里用仓库里的 25 个金样本玩家；全部 510 局的扫描在 PR 描述里（工具同法）。"""
    import copy
    fields = {"kills": "kills", "assists": "assists", "dmg": "totalDamageDealtToChampions", "cc": "timeCCingOthers",
              "vision": "visionScore"}
    games, want = _golden()
    worst = []
    for w in want:
        m, tl = games[w["game"]]
        base = S.disp(_rate_riot(m, tl).players[w["idx"]].total)
        for k, f in fields.items():
            m2 = copy.deepcopy(m)
            pp = m2["info"]["participants"][w["idx"]]
            v = pp.get(f) or 0
            pp[f] = v + max(1, round(v * 0.1)) if k in ("kills", "assists") else int(round(v * 1.1 + (1 if v == 0 else 0)))
            got = S.disp(_rate_riot(m2, tl).players[w["idx"]].total)
            worst.append((round(got - base, 2), w["champion"], k))
    assert min(worst)[0] >= -0.13 - 1e-9, sorted(worst)[:5]


def test_golden_games_hold_within_0_3():
    """PM：金样本回归。25 个真实对局里的玩家（Riot 去名数据：PR 149 的 10 个典型局 + 各位置高 / 中 / 低各一），
    显示分必须落在 ±0.3 内。谁动了系数这里就红：确认是有意的改动后，用 tools/score_golden_update.py 重算
    tests/fixtures/score_v4_golden.json，并在 PR 里写清哪些人变了多少。"""
    import gzip
    import json
    import os
    import sys
    here = os.path.dirname(__file__)
    sys.path.insert(0, os.path.join(here, "..", "tools"))
    import riot_calib_fetch as F
    from cloudbot import adapter
    with gzip.open(os.path.join(here, "fixtures", "score_v4_golden.jsonl.gz"), "rt", encoding="utf-8") as f:
        games = [F.restore(json.loads(line)) for line in f]
    want = json.load(open(os.path.join(here, "fixtures", "score_v4_golden.json"), encoding="utf-8"))
    reps = {}
    bad = []
    for w in want:
        if w["game"] not in reps:
            m, tl = games[w["game"]]
            rep = adapter.build_report(m, tl, [])
            S.rate(rep, rep.match, rep.timeline)            # 和 postgame 同一条路（带对局详情 + 时间线）
            reps[w["game"]] = rep
        p = reps[w["game"]].players[w["idx"]]
        got = S.disp(p.total)
        assert p.champion == w["champion"] or str(w["champion"]) in str(p.champion), w
        if abs(got - w["v4"]) > 0.3 + 1e-9:
            bad.append((w["champion"], w["kda"], w["v4"], got))
    assert not bad, bad


def test_lead_curve_snapshots_stay_v3_and_only_the_endpoint_follows_v4():
    """PM 复审：v4 只改领先曲线的终点（两队 v4 显示分平均差），分钟快照仍按 v3 算；中段的变化全部来自 main 原有的终点校正
    lead[i] = snap[i] + Δ·(t_i − t_0)/(t_end − t_0)，Δ = 终点 − 最后一个快照。"""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import hof_identity as H
    from seamstress import postgame as P
    rep = H.rift(3, True)
    c = P.curve_of(rep)
    assert rep.score8["scv"] == 4
    cv = rep.score8["curve"]
    mine = str(next(p.team for p in rep.players if p.mine))
    other = next(k for k in cv["teams"] if k != mine)
    assert c["snap"] == [round(S.disp_diff(a - b), 2) for a, b in zip(cv["teams"][mine], cv["teams"][other])]
    assert c["final"] == P.final_lead(rep)                          # 终点 = v4 总分的两队平均差
    ts, t0 = c["minutes"], c["minutes"][0]
    t_end = max(ts[len(c["snap"]) - 1], float(rep.length) / 60.0)
    d = c["final"] - c["snap"][-1]
    for i, (t, v) in enumerate(zip(ts, c["snap"])):
        if i < len(c["snap"]) - 1 or t_end > t + 1e-9:
            assert c["lead"][i] == pytest.approx(v + d * (t - t0) / (t_end - t0), abs=0.011)
    assert c["lead"][-1] == c["final"]


def test_minute_snapshots_never_go_through_v4(monkeypatch):
    called = []
    real = PS.apply
    monkeypatch.setattr(PS, "apply", lambda *a, **k: called.append(a[1].snapshot) or real(*a, **k))
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    import hof_identity as H
    H.rift(3, True)
    assert called and not any(called)                               # 只有整局那一次（snapshot=False）进了 v4


def _brk_games():
    import hof_identity as H
    for seed in range(1, 13):
        yield H.rift(seed, seed % 2 == 0)


def test_breakdown_reasons_are_the_real_items():
    """原因和实际加减分项一一对应（PM 2026-12-30）：强项有加分就一定有原因，原因都来自分解里拿了加分的那几项；
    原因是真的——「全场击杀 / 助攻最多」就是全场最多，「死得太多」的人死亡数 ≥ 5，「对位」写的维度方向和对位分一致。"""
    checked = {"firsts": 0, "seconds": 0, "pdims": 0, "why": 0, "lane": 0}
    for rep in _brk_games():
        for p in (q for q in rep.players if q.brk):
            b, t = p.brk, PS.breakdown_text(p.brk, "zh")
            seg = {s[:2]: s for s in t.split(" · ")}
            if b["peak"] >= 0.3:
                assert b["firsts"] or b["seconds"] or b["peak_dims"], ("强项加分却没有原因", b)
                body = seg["强项"].split("（", 1)[1][:-1]
                groups = body.split("；")
                want = [g for g in ("firsts", "seconds", "peak_dims") if b[g]]
                assert len(groups) == len(want), (t, b)                # 每份加成一组，不多不少
                for g, kind in zip(groups, want):
                    items = g.removeprefix("全场").strip().removesuffix("全场前二").removesuffix("突出").strip().split("、")
                    names = {"firsts": PS.FIRST_NAMES, "seconds": PS.SUB_NAMES, "peak_dims": PS.DIM_NAMES}[kind]["zh"]
                    assert items == [names[m] for m in b[kind]], (t, kind)      # 每一项都写了，一项不丢
                    assert g.endswith({"firsts": "高", "seconds": "全场前二", "peak_dims": "突出"}[kind]) or kind == "firsts", g
                for k in ("firsts", "seconds"):
                    checked[k] += bool(b[k])
                checked["pdims"] += bool(b["peak_dims"])
                # 同一局分钟数相同：分均伤害 / 经济 / 补刀的名次 = 总量的名次
                for m, attr in (("kills", "kills"), ("assists", "assists"), ("dmg_pm", "damage"), ("gold_pm", "gold"), ("cs_pm", "cs")):
                    if m in b["firsts"]:
                        assert getattr(p, attr) == max(getattr(q, attr) for q in rep.players), (t, m)
                    if m in b["seconds"]:
                        assert sorted((getattr(q, attr) for q in rep.players), reverse=True).index(getattr(p, attr)) <= 1, (t, m)
            else:
                assert "强项" not in seg
            if b["pen"] >= 0.1:
                assert seg["短板"].split("（", 1)[1][:-1].split("、") == [PS.WHY_NAMES["zh"][w] for w in b["why"]], (t, b)
                assert b["why"], b
                checked["why"] += 1
                if "deaths" in b["why"]:                 # 「死得太多」= 死亡数高于全场中位数
                    ds = sorted(q.deaths for q in rep.players)
                    assert p.deaths > (ds[4] + ds[5]) / 2, (t, p.deaths)
            else:
                assert "短板" not in seg
            if abs(b["lane"]) >= 0.2:
                same = sorted((d for d in b["lane_dims"] if (d[1] > 0) == (b["lane"] > 0)), key=lambda d: -abs(d[1]))
                s = seg["对位"]
                assert s.startswith("对位 " + ("+" if b["lane"] > 0 else "−")), t
                if same:
                    got = s.split("（", 1)[1][:-1].replace(" ", "")
                    assert got == "、".join(PS.DIM_NAMES["zh"][k] for k, _ in same) + ("压过对手" if b["lane"] > 0 else "被对手压"), (t, b)
                else:
                    assert "（" not in s
                checked["lane"] += 1
            else:
                assert "对位" not in seg
            assert PS.breakdown_text(p.brk, "en").count("(") == t.count("（"), t
    assert all(v >= 2 for v in checked.values()), checked


def test_peak_dims_are_the_dims_that_earned_the_peak(monkeypatch):
    """「X 突出」里的每一维，确实是拿到核心维加成的那一维（不封顶分 > PEAK_AT，承伤按存活打折），且同一打法的核心维里排前二。"""
    import hof_identity as H
    seen = []
    real = PS.apply

    def spy(S, gv, res, baselines):
        out = real(S, gv, res, baselines)
        seen.append((S, gv, res, baselines, out[1]))
        return out
    monkeypatch.setattr(PS, "apply", spy)
    for seed in range(1, 9):
        H.rift(seed, seed % 2 == 0)
    n = 0
    for S, gv, res, baselines, brks in seen:
        for i, (pv, b) in enumerate(zip(gv.pvs, brks)):
            for k in (b or {}).get("peak_dims", []):
                d = res["dims"][i]
                u = PS.uncapped_dim(S, gv, res, i, pv, k, baselines) or d[k]
                if k == "tank":
                    u *= PS.tank_gate(d.get("survive"))
                assert u > PS.PEAK_AT, (k, u)
                n += 1
    assert n >= 5, n
