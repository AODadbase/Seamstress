"""R210 rework：评审 / 测试提出的必修项的回归测试，加上模式档案（大乱斗 / 海克斯大乱斗 / 斗魂 / 其他 / 重开）、
一句话评价（commentary.py）、赛后数据管线（不占关键路径、形状宽容、调试转存）。

数据全部来自确定性的模拟器（tests/r210_sim.py）；真实对局的分布在 gates/R210.md 里（原始数据不进仓库）。
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from seamstress import broadcast, charts, commentary, discord_bot as D, matchdata as MD, postgame as P, radar, score8 as S  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

BASE = SIM.simulate(seed=3, v5=True)
PNG = b"\x89PNG\r\n\x1a\n"


def rep_of(g, match=True, timeline=True, mut=None, queue=0):
    g = copy.deepcopy(g)
    if mut:
        mut(g)
    if queue:
        g["eog"]["queueId"] = queue
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"] if match else None, "timeline": g["timeline"] if timeline else None, "rank": None})
    P.assign_titles(rep)
    return rep


def both(g, i):
    """(结算块里的 stats, 对局详情里的 stats)：第 i 个玩家（0–4 我方，5–9 敌方）。"""
    e = [q for t in g["eog"]["teams"] for q in t["players"]][i]["stats"]
    return e, g["match"]["participants"][i]["stats"]


def set_stat(g, i, eog_key, v4_key, fn):
    e, m = both(g, i)
    if eog_key in e:
        e[eog_key] = fn(e[eog_key])
    if v4_key in m:
        m[v4_key] = fn(m[v4_key])


def set_mode(mode, queue=0):
    def mut(g):
        g["eog"]["gameMode"] = mode
        g["match"]["gameMode"] = mode
        if queue:
            g["eog"]["queueId"] = queue
            g["match"]["queueId"] = queue
    return mut


# ================================================================ 评分：必修项
def feed(i, deaths, taken_x):
    def mut(g):
        set_stat(g, i, "NUM_DEATHS", "deaths", lambda _v: deaths)
        set_stat(g, i, "TOTAL_DAMAGE_TAKEN", "totalDamageTaken", lambda v: v * taken_x)
    return mut


@pytest.mark.parametrize("timeline", [True, False])
@pytest.mark.parametrize("i", [0, 3, 4])
def test_more_deaths_and_more_damage_taken_never_raise_tank(i, timeline):
    """必修 4：多死 + 多挨打不能让承伤分 / 承伤名次 / 总分变好（以前 1/13/6 的 ADC 承伤 81 分）。"""
    a = rep_of(BASE, timeline=timeline, mut=feed(i, 5, 1.0))
    b = rep_of(BASE, timeline=timeline, mut=feed(i, 13, 1.5))
    pa, pb = a.players[i], b.players[i]
    assert pb.six["tank"] <= pa.six["tank"]
    assert pb.ranks["tank"] >= pa.ranks["tank"]
    assert pb.total < pa.total


def test_feeding_adc_does_not_get_a_tank_score():
    def mut(g):
        set_stat(g, 3, "CHAMPIONS_KILLED", "kills", lambda _v: 1)
        set_stat(g, 3, "NUM_DEATHS", "deaths", lambda _v: 13)
        set_stat(g, 3, "ASSISTS", "assists", lambda _v: 6)
        set_stat(g, 3, "TOTAL_DAMAGE_TAKEN", "totalDamageTaken", lambda v: v * 1.6)
    base, rep = rep_of(BASE).players[3], rep_of(BASE, mut=mut)
    p = rep.players[3]
    assert p.role == "BOTTOM" and p.six["tank"] <= 55 and p.six["tank"] <= base.six["tank"] and p.total < base.total - 5
    assert p.ranks["tank"] >= base.ranks["tank"]
    gv = S.GV(rep, rep.match, rep.timeline)
    f = [S.tank_factor(pv, gv, S.DEFAULT_BASELINES, None) for pv in gv.pvs]
    assert 0.5 <= f[3] <= 0.85 and all(0.5 <= x <= 1.0 for x in f) and max(f) == 1.0             # 死亡系数只打折、不加分


def test_heal_and_save_are_bonus_only():
    """必修 2：治疗 / 护盾、救人只加分——不奶的辅助 / 打野不因为 0 而被拉低。"""
    for mid in ("heal_shield", "save_ally"):
        assert S.BY_ID[mid].bonus, mid

    def heal(v, save=None):
        def mut(g):
            for i in range(10):
                for ek, mk in (("TOTAL_HEAL_ON_TEAMMATES", "totalHealsOnTeammates"), ("TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES", "totalDamageShieldedOnTeammates")):
                    set_stat(g, i, ek, mk, lambda _v: 0)
                ch = g["match"]["participants"][i]["stats"]["challenges"]
                ch["effectiveHealAndShielding"] = v if i == 4 else 0
                if save is not None:
                    ch["saveAllyFromDeath"] = save if i == 4 else 0
        return mut
    none, some, big = (rep_of(BASE, mut=heal(v, 0)).players[4] for v in (0, 3000, 30000))
    assert none.role == "UTILITY"
    assert big.six["support"] > none.six["support"]                                       # 奶得多 → 加分
    assert some.six["support"] == none.six["support"]                                     # 奶得少（低于自己其余小维度）→ 不拉低
    rest = [n for m, _v, n in none.subs["support"] if m not in ("heal_shield", "save_ally")]
    w = [S.BY_ID[m].weight("UTILITY") for m, _v, _n in none.subs["support"] if m not in ("heal_shield", "save_ally")]
    assert none.six["support"] == pytest.approx(100 * sum(a * b for a, b in zip(rest, w)) / sum(w), abs=1.0)   # 0 治疗 = 只看其余小维度


def test_economy_has_no_low_gold_rewards_and_cs_team_is_role_centred():
    """必修 3 / 5：发育维度不再有"伤害 ÷ 金币 / 承伤 ÷ 金币"（金币越少分越高）；cs_team 按分路基线居中。"""
    farm = {m.id for m in S.METRICS if m.dim == "farm"}
    assert not farm & {"dmg_gold", "tank_gold"} and {"gold_pm", "cs_pm", "cs_team"} <= farm
    assert S.BY_ID["cs_team"].kind == "diff" and all(row[0] == 0 for row in S.BASE["cs_team"].values())
    rep = rep_of(BASE)
    gv = S.GV(rep, rep.match, rep.timeline)
    for pv in gv.pvs:                                         # 每个人的补刀都正好是自己分路的中位数
        pv.f["totalMinionsKilled"], pv.f["neutralMinionsKilled"] = S.BASE["cs_pm"][pv.role][0] * gv.mins, 0
    vals = {(pv.p.team, pv.role): S._cs_vs_team(pv, gv) for pv in gv.pvs}
    assert all(v == pytest.approx(0, abs=1e-6) for v in vals.values())                    # 平均水平的打野和平均水平的 ADC 都是 0（50 分）
    jg = next(pv for pv in gv.pvs if pv.role == "JUNGLE")
    jg.f["totalMinionsKilled"] *= 1.2
    assert S._cs_vs_team(jg, gv) == pytest.approx(0.4, abs=1e-6)                           # 比分路中位数多 20% → 两项各 +0.2
    sup = next(pv for pv in gv.pvs if pv.role == "UTILITY" and pv.p.team == jg.p.team)
    assert S._cs_vs_team(sup, gv) == pytest.approx(S._cs_vs_team(sup.adc, gv))            # 辅助用自家 ADC 的值，不因为不补刀垫底
    lo = rep_of(BASE, mut=lambda g: set_stat(g, 0, "GOLD_EARNED", "goldEarned", lambda v: v * 0.6))
    assert lo.players[0].six["farm"] < rep_of(BASE).players[0].six["farm"]                # 金币更少 → 发育分更低


def test_support_dim_belongs_to_junglers_and_supports():
    """必修 1：支援维度的权重 / 基线让打野和辅助领先，ADC 不领先（真实数据的统计在 gates/R210.md）。"""
    W = S.ROLE_W
    assert W["UTILITY"]["support"] > W["JUNGLE"]["support"] > W["BOTTOM"]["support"]
    lead = {}
    for seed in range(1, 13):
        rep = rep_of(SIM.simulate(seed=seed, v5=True))
        for team in (rep.mine, rep.others):
            r = max(team, key=lambda p: p.six["support"]).role
            lead[r] = lead.get(r, 0) + 1
    assert lead.get("JUNGLE", 0) + lead.get("UTILITY", 0) > lead.get("BOTTOM", 0) + lead.get("TOP", 0)


def test_objective_fights_count_for_junglers_and_gank_only_before_lane_tower():
    rep = rep_of(BASE)
    gv = S.GV(rep, rep.match, rep.timeline)
    assert S.LANE_MIN <= gv.lane_end <= S.LANE_MAX
    for pv in gv.pvs:
        for t, z, _w, _h in pv.tf["gank_ev"]:
            assert t / 1000.0 < gv.lane_ends.get(z, gv.lane_end), (pv.role, z, t)        # 该路一塔之后不算 Gank
        assert all(z == "OBJ" for _t, z, _w, _h in pv.tf["obj_ev"])
    jg = [pv for pv in gv.pvs if pv.role == "JUNGLE"]
    assert any(pv.tf["obj_ev"] for pv in gv.pvs) and all("gank" in pv.tf for pv in jg)


# ================================================================ 评分永不拖垮赛后流程
@pytest.mark.parametrize("bad", [
    {"info": {"frames": [{"timestamp": "x", "events": [{"type": "CHAMPION_KILL", "position": None, "killerId": "a"}]}]}},
    {"info": {"frames": [{"timestamp": 60000, "participantFrames": None, "events": None}, None, 5]}},
    {"info": {"frames": []}}, {"frames": "nope"}, {"info": None}, [], "x", 7,
])
def test_broken_timeline_falls_back_and_still_rates(bad, caplog):
    g = copy.deepcopy(BASE)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": bad, "rank": None})
    rep.timeline = bad                                         # 即使形状检查放过了坏时间线
    P.assign_titles(rep)                                       # 不抛
    assert P.rated(rep) and all(1 <= p.trank <= 10 for p in rep.players)
    assert rep.score8["src"]["timeline"] is False and rep.score8["curve"] is None
    assert sum(1 for p in rep.mine if p.mvp) == 1
    assert D.message(rep, "zh")["components"] and P.discord_payload(rep, "zh")["embeds"]


def test_stage_fallback_logs_and_last_resort_is_unrated(monkeypatch, caplog):
    g = copy.deepcopy(BASE)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    real = S.score
    calls = []

    def flaky(gv, *a, **k):
        calls.append((gv.tl is not None, bool(gv.has_match) if hasattr(gv, "has_match") else True))
        if gv.tl is not None:
            raise KeyError("participantFrames")
        return real(gv, *a, **k)
    monkeypatch.setattr(S, "score", flaky)
    caplog.set_level("WARNING", logger="seamstress.score8")
    meta = S.rate(rep, rep.match, rep.timeline)
    assert calls[0] == (True, True) and calls[1] == (False, True)        # 带时间线失败 → 不带时间线重算
    assert meta["src"] == {"match": True, "timeline": False} and not meta["unrated"]
    assert any("退到下一级" in r.getMessage() for r in caplog.records)
    monkeypatch.setattr(S, "score", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    meta = S.rate(rep, rep.match, rep.timeline)
    assert meta["unrated"] == "error" and not P.rated(rep) and all(p.total == 0 and p.trank == 0 for p in rep.players)
    P.assign_titles(rep)                                       # 整个流程照走：没有 MVP、没有评分图，文字照发
    assert not any(p.mvp for p in rep.players) and D.game_pngs(rep, "zh") == {}
    assert P.discord_payload(rep, "zh")["embeds"][0]["description"]


def test_afk_and_remake():
    def afk(g):
        e, m = both(g, 2)
        for st in (e, m):
            for k, v in list(st.items()):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    st[k] = 0
    rep = rep_of(BASE, mut=afk)
    p = rep.players[2]
    assert p.afk and p.total == 0 and p.six["survive"] <= 30 and P.squad(rep)[-1] is p and not p.mvp
    rows = charts.rank_rows_from_report(rep)
    assert rows[-1]["name"] == p.name and not rows[-1]["scored"] and rows[-1]["rank"] == 0
    assert "挂机" in P.discord_payload(rep, "zh")["embeds"][0]["description"]
    rm = rep_of(SIM.simulate(seed=5, minutes=4.2, v5=True))
    assert rm.score8["remake"] and not P.rated(rm) and not any(q.mvp for q in rm.players)
    e = P.discord_payload(rm, "zh")["embeds"][0]
    assert e["description"].startswith("**重开** · ") and e["description"].endswith("\n" + P.DTEXT["zh"]["remake_line"])
    assert P.with_images(rm, P.discord_payload(rm, "zh"), "zh")[1] == []


# ================================================================ 模式档案
def test_profile_table():
    f = S.profile_of
    assert f("CLASSIC", 420, 11, [5, 5]) == "sr" and f("SWIFTPLAY", 480, 11, [5, 5]) == "sr" and f("", 0) == "sr"
    assert f("ARAM", 450, 12) == "aram" and f("KIWI", 2400) == "aram" and f("", 450) == "aram" and f("X", 0, 12) == "aram"
    assert f("CHERRY", 1700) == "arena" and f("", 1750) == "arena" and f("CHERRY") == "arena"
    assert f("URF", 1900) == "generic" and f("NEXUSBLITZ") == "generic" and f("TFT") == "generic" and f("BRAWL") == "generic"
    assert f("CLASSIC", 0, 11, [3, 5]) == "generic"                              # 人数不齐的自定义：不套分路基线
    for pid in ("aram", "arena", "generic"):
        assert S.PROFILES[pid].lobby and not S.PROFILES[pid].curve
    assert not S.PROFILES["sr"].lobby and S.PROFILES["sr"].curve


@pytest.mark.parametrize("mode,queue", [("ARAM", 450), ("KIWI", 2400)])
def test_aram_and_mayhem_are_lobby_relative_without_lane_or_map(mode, queue):
    rep = rep_of(BASE, mut=set_mode(mode, queue))
    m = rep.score8
    assert m["profile"] == "aram" and m["na"] == ["map"] and m["curve"] is None and not m["role_based"]
    assert P.curve_of(rep) is None and P.rated(rep)
    used = {mid for p in rep.players for rows in p.subs.values() for mid, _v, _n in rows}
    assert not used & set(S.LANE_METRICS) and not used & {"gank", "gank_pay", "obj_part", "neutral", "vis_pm", "wards_pm", "pinks_pm"}
    assert all(p.role == "" and p.six["map"] == 0 and p.ranks["map"] == 0 for p in rep.players)
    tot = [p.total for p in rep.players]
    assert 40 <= sum(tot) / len(tot) <= 62 and max(tot) - min(tot) >= 15              # 全场互相比较：有区分度、不整体偏科
    assert radar.axes_for(rep) == [k for k in S.DIMS if k != "map"]
    head = charts.head_from_report(rep, "zh")
    assert head["axes"] == [k for k in S.DIMS if k != "map"] and ("大乱斗" in head["info"])
    imgs = D.game_pngs(rep, "zh")
    assert set(imgs) == {"card", "matrix"} and all(b[:8] == PNG for b in imgs.values())
    msg = D.message(rep, "zh", images=tuple(imgs))
    assert "curve" not in json.dumps(msg) and D.line_count(msg) == 0
    assert [b["label"] for c in msg["components"][0]["components"] if c["type"] == 1 for b in c["components"] if b["type"] == 2][1] == "七维对比"
    ok = broadcast.valid_ids("aram", set(m["na"]))
    assert all(p.btitle in ok for p in rep.players)                                    # 称号只发本模式成立的


def arena(g, teams=8):
    """把 10 人局改成斗魂：2 人一队（最后一队 2 人），带小队名次。"""
    g["eog"]["gameMode"] = g["match"]["gameMode"] = "CHERRY"
    g["eog"]["queueId"] = g["match"]["queueId"] = 1700
    ps = [q for t in g["eog"]["teams"] for q in t["players"]]
    for i, p in enumerate(ps):
        sub = i // 2 + 1
        p["playerSubteamId"] = sub
        p.pop("selectedPosition", None)
        p["stats"]["PLAYER_SUBTEAM_PLACEMENT"] = sub
        g["match"]["participants"][i]["stats"]["playerSubteamId"] = sub
        g["match"]["participants"][i]["stats"]["subteamPlacement"] = sub


def test_arena_ranks_by_placement_and_shows_duo_and_lobby():
    rep = rep_of(BASE, mut=arena)
    m = rep.score8
    assert m["profile"] == "arena" and set(m["na"]) == {"farm", "map"} and m["curve"] is None
    me = next(p for p in rep.players if p.me)
    assert me.sub and [p.sub for p in P.squad(rep)] == [me.sub] * 2 and me.place == me.sub
    by_place = {}
    for p in rep.players:
        by_place.setdefault(p.place, []).append(p.total)
    avg = {k: sum(v) / len(v) for k, v in by_place.items()}
    assert avg[1] > avg[5] and avg[1] > avg[3] - 5                                    # 名次占总分 35%：冠军队高于垫底队
    assert all(p.grank in (1, 2) for p in rep.players) and all(1 <= p.trank <= 10 for p in rep.players)
    used = {mid for p in rep.players for rows in p.subs.values() for mid, _v, _n in rows}
    assert "dmg_duo" in used and not used & set(S.LANE_METRICS) and not used & {"cs_pm", "gold_pm", "vis_pm", "obj_part"}
    head = charts.head_from_report(rep, "zh")
    assert head["result"] == "place" and head["place"] == me.place and len(head["axes"]) == 6
    imgs = D.game_pngs(rep, "zh")
    assert set(imgs) == {"card", "matrix"}
    msg = D.message(rep, "zh", images=tuple(imgs))
    labels = [b["label"] for c in msg["components"][0]["components"] if c["type"] == 1 for b in c["components"] if b["type"] == 2]
    assert labels[0] == "六维对比" and not any("全场" in x for x in labels)             # 斗魂：整卡已经是全场，没有"全场"按钮
    assert P.result_title(rep, "zh").split("·")[0].strip().endswith(f"第 {me.place} 名")
    ok = broadcast.valid_ids("arena", set(m["na"]))
    assert all(p.btitle in ok for p in rep.players)
    b = D.bundle(rep, {"language": "zh", "discord_channel_id": "1" * 18}, with_images=False)
    assert len(b["players"]) == len(rep.players) and b["board"] == ""                 # 下拉框 = 全场（队伍名次 → 队内名次）
    assert sum(1 for x in b["players"] if x["comment"]) == 2                          # 一句话只说自家两个人


@pytest.mark.parametrize("mode", ["URF", "ARURF", "NEXUSBLITZ", "ONEFORALL", "ULTBOOK", "STRAWBERRY", "TFT", "BRAWL", "SOMETHING_NEW"])
@pytest.mark.parametrize("match", [True, False])
def test_other_modes_use_generic_lobby_profile_and_never_crash(mode, match):
    rep = rep_of(BASE, match=match, timeline=False, mut=set_mode(mode))
    m = rep.score8
    assert m["profile"] == "generic" and not m["role_based"] and m["curve"] is None and P.rated(rep)
    assert all(0 <= p.total <= 100 and 1 <= p.trank <= 10 for p in rep.players)
    assert D.message(rep, "en")["components"] and D.game_pngs(rep, "en").get("card", b"")[:8] == PNG
    ok = broadcast.valid_ids("generic", set(m["na"]))
    assert all(p.btitle in ok for p in rep.players)


def test_titles_are_filtered_per_mode():
    assert len(broadcast.TITLES) == 215
    sr = broadcast.valid_ids("sr", set())
    aram = broadcast.valid_ids("aram", {"map"})
    arena_ok = broadcast.valid_ids("arena", {"farm", "map"})
    assert len(sr) == 215 and len(aram) < len(sr) and len(arena_ok) < len(aram)
    for tid in ("cs_machine", "counter_jungler", "roaming_mid", "turret_pressure"):
        assert tid in sr and tid not in aram and tid not in arena_ok
    by = broadcast.BY_ID
    assert not any(by[t].cat in broadcast.SR_CATS for t in aram)
    assert not any(by[t].cat == "farm" for t in arena_ok) and "economy_core" not in arena_ok
    assert not any(broadcast.title_dim(t) in ("farm", "map") for t in arena_ok)


# ================================================================ 一句话评价
def test_commentary_templates_volume_length_and_hygiene():
    assert len(commentary.T) >= 150
    ids = [t[0] if isinstance(t, (tuple, list)) else t for t in commentary.T]
    assert len(ids) == len(commentary.T)
    banned = ("傻", "蠢", "废物", "垃圾", "脑残", "智障", "狗", "妈", "爹", "滚", "死全家", "女", "男", "胖", "丑", "穷", "学历", "年龄",
              "idiot", "stupid", "trash", "retard", "noob", "dumb", "loser", "kys", "girl", "boy", "fat", "ugly")
    for rep in (rep_of(SIM.simulate(seed=s, v5=True)) for s in range(1, 9)):
        zh, en = rep.comments["zh"], rep.comments["en"]
        assert set(zh) == set(en) == {p.key for p in rep.players}
        assert len(set(zh.values())) == len(zh) and len(set(en.values())) == len(en)          # 同一局不重复
        for s in zh.values():
            assert 0 < len(s) <= commentary.MAX_ZH and "{" not in s and "\n" not in s and not any(b in s for b in banned), s
        for s in en.values():
            low = s.lower()
            assert s and "{" not in s and "\n" not in s and not any(re.search(rf"\b{b}\b", low) for b in banned if b.isascii()), s
        assert all(p.comment == zh[p.key] for p in rep.players)                              # 语音播报读同一句
        assert rep.comments["by"] == "template"


def test_commentary_all_templates_render_within_limit():
    rep = rep_of(BASE)
    g = commentary.game_context(rep, "zh")
    worst = 0
    for i in range(len(commentary.T)):
        for p in rep.players[:3]:
            c = commentary.player_context(p, rep)
            zh, en = commentary.render(i, c, "zh"), commentary.render(i, c, "en")
            assert zh and en and "{" not in zh and "{" not in en, i
            worst = max(worst, len(zh))
    assert worst <= commentary.MAX_ZH and g["lang"] == "zh"


def test_commentary_provider_interface_and_ai_stub_falls_back():
    rep = rep_of(BASE)
    g, c = commentary.game_context(rep, "zh"), commentary.player_context(rep.players[0], rep)
    try:
        assert isinstance(commentary.generate(g, c, "roast"), str) and commentary.generate(g, c, "roast")
        commentary.set_provider("ai")                       # 2.1.0：AI 接口只有空实现（不联网、不读 key）→ 退回模板
        assert commentary.AIProvider().generate(g, c, "roast") == ""
        out = commentary.assign(rep)
        assert out["by"] == "template" and all(out["zh"].values())
        assert "AI" not in json.dumps(D.message(rep, "zh", ai=P.ai_line(rep, "zh")), ensure_ascii=False)
        assert out["team"]["zh"] and len(out["team"]["zh"]) <= commentary.TEAM_MAX["zh"] and len(out["team"]["en"]) <= commentary.TEAM_MAX["en"]

        class Fake(commentary.Provider):
            name = "ai"

            def generate(self, game_ctx, player_ctx, tone="roast"):
                return "这是模型写的一句话。" if game_ctx.get("lang") == "zh" else "A line from the model."
        commentary.PROVIDERS["ai"] = Fake
        out = commentary.assign(rep)
        assert out["by"] == "ai" and set(out["zh"].values()) == {"这是模型写的一句话。"}
        # round 2（ui-spec v5）：可见文字里一律不写"AI 点评"之类的署名；只有整卡的替代文字带前缀
        vis = json.dumps([D.message(rep, "zh", ai=P.ai_line(rep, "zh")), P.discord_payload(rep, "zh")], ensure_ascii=False)
        assert "AI" not in vis and "这是模型写的一句话。" in vis
        pack = P.card_bundle(rep, "zh", {})
        assert "AI 点评：" in pack["alt"] and "这是模型写的一句话。" in pack["alt"]
        commentary.PROVIDERS["ai"] = type("Long", (commentary.Provider,), {"name": "ai", "generate": lambda self, g, c, tone="roast": "长" * 80})
        assert commentary.assign(rep)["by"] == "template" or all(len(s) <= 40 for s in rep.comments["zh"].values())
        commentary.set_provider("nope")
        assert commentary.assign(rep)["by"] == "template"
    finally:
        commentary.PROVIDERS["ai"] = commentary.AIProvider
        commentary.set_provider("template")


# ================================================================ 图：同一个顺序、并列、绝对刻度
def test_one_order_everywhere():
    rep = rep_of(BASE)
    names = [p.name for p in P.squad(rep)]
    assert names == [r["name"] for r in charts.rank_rows_from_report(rep)] == [p.name for p in radar.members_for(rep)]
    assert names == [p.name for p in D.members(rep)] == [p["name"] for p in D.bundle(rep, {"language": "zh"}, with_images=False)["players"]]
    g = P.game_detail(rep, with_thread=True)
    assert names == [r["name"] for r in charts.rank_rows_from_game(g, "mine")]
    tot = [p.total for p in P.squad(rep)]
    assert tot == sorted(tot, reverse=True) and P.squad(rep)[0].mvp


def test_lead_curve_shape_and_scale():
    rep = rep_of(BASE)
    c = P.curve_of(rep)
    assert set(c) == {"minutes", "lead", "final", "snap", "y_half", "us", "them", "events", "status"} and c["status"] == "ok"
    assert len(c["us"]) == len(c["them"]) == len(c["snap"]) and c["minutes"][0] == S.CURVE_START
    assert len(c["minutes"]) == len(c["lead"]) in (len(c["snap"]), len(c["snap"]) + 1)
    for a, b in zip(c["us"], c["them"]):
        assert abs((a + b) / 2 - S.disp(50)) <= 0.11                                # 每分钟全场平均不随时间上涨
    # 终点 = 排名上看得到的评分手算的两队平均差（一位小数）；最后一个时刻 = 对局时长
    a = [S.disp(p.total) for p in rep.mine]
    b = [S.disp(p.total) for p in rep.others]
    assert c["final"] == round(sum(a) / 5 - sum(b) / 5, 1) == c["lead"][-1]
    assert c["minutes"][-1] == pytest.approx(rep.length / 60, abs=0.01)
    # 线性校正：每一点 = 快照 + Δ × 进度；末段不跳变
    d = c["final"] - c["snap"][-1]
    t0, t1 = c["minutes"][0], c["minutes"][-1]
    for t, v, sn in zip(c["minutes"], c["lead"], c["snap"]):
        assert v == pytest.approx(sn + d * (t - t0) / (t1 - t0), abs=0.011)
    half = c["y_half"]
    assert half in P.LEAD_HALVES == (2, 3, 4, 6, 8, 10, 13) and half >= max(abs(v) for v in c["lead"]) and half == charts.lead_half(c["lead"])
    assert P.lead_range([0.4, -1.2])[0] == 2 and P.lead_range([3.6])[0] == 6 and P.lead_range([500])[0] == 13
    kinds = {e["kind"] for e in c["events"]}
    assert kinds <= set(P.CURVE_EVENTS) == {"first_tower", "dragon", "herald", "baron", "elder"} and "first_tower" in kinds
    assert all(isinstance(e["mine"], bool) and e["t"] > 0 for e in c["events"])
    for lang in ("zh", "en"):
        assert charts.render_curve(c, lang, rep.score8["lane_end"])[:8] == PNG
    flat = dict(c, lead=[0.0] * len(c["minutes"]), events=[])
    assert charts.render_curve(flat, "zh")[:8] == PNG and charts.render_curve(dict(c, minutes=[5], lead=[1.0]), "zh") is None
    # round 1 存下来的旧曲线（内部分的差、键是 t / lead）照样画得出来，换算成显示量纲
    old = {"t": [5, 6, 7, 8], "lead": [0.0, 10.0, -20.0, 30.0], "mine": [50] * 4, "enemy": [50] * 4, "events": [], "range": [40, 20], "final": 30.0}
    v = charts.curve_view(old)
    assert v["lead"] == [0.0, 1.3, -2.6, 3.9] and v["half"] == 6 and charts.render_curve(old, "zh")[:8] == PNG


def test_rank_matrix_and_arena_images_render_with_odd_names():
    def mut(g):
        for i, p in enumerate(q for t in g["eog"]["teams"] for q in t["players"]):
            p["riotIdGameName"] = ["Nguyễn Văn Ánh", "مرحبا بالعالم", "🔥🔥🔥", "W" * 16, "", "**md** `x`", "名" * 16, "ไทยไทย", "a", "Ω"][i]
    rep = rep_of(BASE, mut=mut)
    for lang in ("zh", "en"):
        head = charts.head_from_report(rep, lang)
        for scope in ("mine", "all"):
            rows = charts.rank_rows_from_report(rep, scope, lang)
            assert charts.render_rank(rows, lang, 10, scope, head)[:8] == PNG
        assert charts.render_matrix(charts.rank_rows_from_report(rep, "mine", lang), head["axes"], lang)[:8] == PNG
    ar = rep_of(BASE, mut=arena)
    png = charts.render_arena(charts.rank_rows_from_report(ar, "all", "zh"), "zh", charts.head_from_report(ar, "zh"))
    assert png[:8] == PNG and len(png) < 1024 * 1024


# ================================================================ 赛后数据管线
class FakeLcu:
    def __init__(self, match=None, timeline=None, delay=0.0, fail=0):
        self.match, self.timeline, self.delay, self.fail = match, timeline, delay, fail
        self.calls = []
        self.lock = threading.Lock()

    def get(self, path):
        with self.lock:
            self.calls.append(path)
        if self.delay:
            time.sleep(self.delay)
        if "game-timelines" in path:
            if self.timeline is None:
                raise RuntimeError("404")
            return self.timeline
        if "/games/" in path:
            if self.fail > 0:
                self.fail -= 1
                raise RuntimeError("not ready")
            if self.match is None:
                raise RuntimeError("404")
            return self.match
        raise RuntimeError("404 " + path)


def test_non_rift_modes_do_not_wait_retry_or_fetch_timeline_and_ranks():
    g = copy.deepcopy(BASE)
    waits = []
    for mode, queue in (("ARAM", 450), ("KIWI", 2400), ("CHERRY", 1700), ("URF", 1900)):
        lcu = FakeLcu(match=None)
        out = MD.fetch_lcu(lcu, 1, ["pu"] * 10, wait=waits.append, mode=mode, queue_id=queue)
        assert out == {"match": None, "timeline": None, "rank": None}
        assert lcu.calls == ["/lol-match-history/v1/games/1"], (mode, lcu.calls)      # 一次，不重试、不取时间线 / 段位
    assert waits == []
    lcu = FakeLcu(match=g["match"], timeline=g["timeline"], fail=2)                 # 峡谷：重试、取时间线
    out = MD.fetch_lcu(lcu, 1, [], wait=waits.append, mode="CLASSIC", queue_id=420)
    assert out["match"] and out["timeline"] and waits == [MD.MATCH_WAIT] * 2
    assert sum(MD.MATCH_WAIT for _ in range(MD.MATCH_TRIES - 1)) <= 6                # 关键路径上最多等几秒，不是 15 秒


def test_prefetch_runs_off_the_critical_path_and_is_bounded():
    g = copy.deepcopy(BASE)
    lcu = FakeLcu(match=g["match"], timeline=g["timeline"], delay=0.4)
    t0 = time.perf_counter()
    pre = MD.Prefetch(lcu, 1, [], mode="CLASSIC", queue_id=420)
    assert time.perf_counter() - t0 < 0.2                                            # 启动不阻塞
    assert pre.result(timeout=0.05) == {}                                            # 没取完 → 空（评分退回结算数据），不等
    out = pre.result(timeout=5)
    assert out["match"] and out["timeline"]
    assert MD.PREFETCH_WAIT["sr"] <= 10 and pre.game_id == 1
    slow = MD.Prefetch(FakeLcu(match=g["match"], delay=1.0), 2, [], mode="ARAM", queue_id=450)
    t0 = time.perf_counter()
    slow.result()                                                                    # 大乱斗：最多等 1.5 秒
    assert time.perf_counter() - t0 < 2.5


def test_timeline_shapes_v5_lcu_v4_are_all_accepted():
    g = copy.deepcopy(BASE)
    v5 = MD.normalize_timeline(g["timeline"])
    assert v5 and v5["info"]["frames"]
    n_ev = sum(len(f["events"]) for f in v5["info"]["frames"])
    frames = copy.deepcopy(v5["info"]["frames"])
    shapes = {"top": {"frames": frames}, "timeline": {"timeline": {"frames": frames}}, "info": {"info": {"frames": frames, "frameInterval": 60000}}}
    for name, shape in shapes.items():
        out = MD.normalize_timeline(copy.deepcopy(shape))
        assert out and len(out["info"]["frames"]) == len(frames), name
        assert sum(len(f["events"]) for f in out["info"]["frames"]) == n_ev, name
    lcu = copy.deepcopy(frames)                                                      # LCU / V4：participantFrames 是列表、击杀叫别的名字
    for f in lcu:
        pf = f.get("participantFrames")
        if isinstance(pf, dict):
            f["participantFrames"] = list(pf.values())
        for e in f["events"]:
            if e.get("type") == "CHAMPION_KILL":
                e["assistingParticipantIds"] = e.get("assistingParticipantIds") or []
    out = MD.normalize_timeline({"frames": lcu})
    assert out and isinstance(out["info"]["frames"][-1]["participantFrames"], dict)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": {"frames": lcu}, "rank": None})
    P.assign_titles(rep)
    assert rep.score8["src"]["timeline"] and P.curve_of(rep)
    for bad in (None, {}, {"frames": []}, {"info": {"frames": None}}, "x", 3, []):
        assert MD.normalize_timeline(bad) is None


def test_debug_dump_is_local_json(tmp_path):
    path = str(tmp_path / "debug" / "last_game_lcu.json")
    assert MD.dump_raw(path, {"gameId": 1}, {"match": {"a": 1}, "timeline": {"frames": []}})
    d = json.load(open(path, encoding="utf-8"))
    assert d["eog"] == {"gameId": 1} and d["match"] == {"a": 1} and d["timeline"] == {"frames": []} and "kept on this machine" in d["note"]
    assert MD.dump_raw(path, {"gameId": 2}, None) and json.load(open(path, encoding="utf-8"))["match"] is None
    assert MD.dump_raw(str(tmp_path / "debug" / "last_game_lcu.json" / "x.json"), {}, {}) is False      # 写不了只记日志
