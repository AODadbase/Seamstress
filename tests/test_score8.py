"""R210：八维评分（score8）、赛后数据管线（matchdata）、排名图 / 曲线（charts）、Discord 图片与按钮。

① 单元：每个小维度的归一化、分区、时间权重、对线期、团战聚类、支援归因（George 规则）、分路权重 / 对位放大、基线钩子
② 性质：模拟对局（V4 / V5 时间线、没时间线、只有结算）+ ws3 各模式 → 分数有界、没有 NaN、权重合理
③ 端到端：tests/fixtures/r210_game.json（模拟器固定种子的 LCU 原样数据）→ 战报 / 图 / bot 消息 / 旧中转降级
"""
from __future__ import annotations

import base64
import json
import math
import os
from types import SimpleNamespace

import pytest

from seamstress import charts, matchdata as MD, postgame as P, score8 as S
from tests import r210_sim as SIM
from tests import ws3_games

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "r210_game.json")
PNG = b"\x89PNG\r\n\x1a\n"
RANK = {"tier": "EMERALD", "division": "IV", "n": 9}


def rated(g, *, match=True, timeline=True, rank=RANK):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"] if match else None, "timeline": g["timeline"] if timeline else None,
                         "rank": rank})
    P.assign_titles(rep)
    return rep


def gv_of(g, **kw):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"]})
    return S.GV(rep, rep.match, rep.timeline)


@pytest.fixture(scope="module")
def fx():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


# ================================================================ ① 单元
def test_role_weights_sum_to_one_and_are_role_shaped():
    for role, w in S.ROLE_W.items():
        assert set(w) == set(S.DIMS) and abs(sum(w.values()) - 1) < 1e-9, role
    W = S.ROLE_W
    assert W["UTILITY"]["support"] == max(W["UTILITY"].values()) and W["UTILITY"]["map"] > W["BOTTOM"]["map"]
    assert W["BOTTOM"]["dmg"] > W["UTILITY"]["dmg"] and W["BOTTOM"]["farm"] > W["UTILITY"]["farm"]
    assert W["TOP"]["tank"] > W["BOTTOM"]["tank"] and W["JUNGLE"]["support"] > W["TOP"]["support"]


def test_metric_weights_per_dim_and_role():
    """每一维的主小维度权重（含分路覆盖）合计 1；每个小维度都有显示名 / 单位；副维度系数 ≤ SECONDARY。"""
    for role in (*S.ROLES, ""):
        for d in S.DIMS:
            tot = sum(m.weight(role) for m in S.METRICS if m.dim == d)
            assert tot > 0, (role, d)
    for m in S.METRICS:
        assert m.kind in ("hi", "lo", "diff") and m.zh and m.en and m.dim in S.DIMS
        assert all(d2 in S.DIMS and d2 != m.dim and 0 < k <= 1 for d2, k in m.also)
    # 共享小维度：死亡同时进存活（降权），击杀同时进发育
    assert dict(S.BY_ID["deaths"].also)["survive"] == S.SECONDARY
    assert S.BY_ID["heal_shield"].weight("UTILITY") > S.BY_ID["heal_shield"].weight("TOP")


@pytest.mark.parametrize("kind,base,v,want", [
    ("hi", (10, 20), 10, 50), ("hi", (10, 20), 20, 90), ("hi", (10, 20), 0, 0), ("hi", (10, 20), 5, 25),
    ("hi", (10, 20), 99, 100), ("lo", (5, 2), 5, 50), ("lo", (5, 2), 2, 90), ("lo", (5, 2), 10, 0),
    ("lo", (5, 2), 0, 100), ("diff", (0, 10), 0, 50), ("diff", (0, 10), 10, 90), ("diff", (0, 10), -10, 10),
    ("diff", (0, 10), -99, 0),
])
def test_to100_piecewise(kind, base, v, want):
    assert S.to100(kind, v, base) == pytest.approx(want)


def test_to100_never_nan():
    for kind in ("hi", "lo", "diff"):
        for base in ((0, 0), (0, 1), (1, 1), (5, 2)):
            for v in (0, -1, 1e9, float("inf"), float("nan")):
                s = S.to100(kind, v, base)
                assert math.isfinite(s) and 0 <= s <= 100, (kind, base, v)


def test_game_base_median_and_spread():
    a, b = S._game_base("hi", [1, 2, 3, 4, 5])
    assert a == 3 and b > a
    assert S.to100("hi", 3, (a, b)) == 50
    lo = S._game_base("lo", [1, 2, 3, 4, 5])
    assert lo[0] == 3 and lo[1] < 3
    assert S._game_base("hi", [0, 0, 0])[0] > 0                   # 全 0 也不除零


def test_baselines_hook_and_fallbacks():
    class Mine(S.Baselines):
        def lookup(self, mid, role, champ=0, rank=None, opp=0):
            return (1.0, 2.0) if (mid, champ) == ("cs_pm", 887) else None
    b = Mine()
    assert b.get("cs_pm", "MIDDLE", 887) == (1.0, 2.0)               # 英雄 / 段位 / 对位钩子优先
    assert b.get("cs_pm", "MIDDLE") == S.BASE["cs_pm"]["MIDDLE"]      # 否则分路表
    gen = b.get("cs_pm", "")                                          # 分路未知 → 各分路平均
    assert gen[0] == pytest.approx(sum(v[0] for v in S.BASE["cs_pm"].values()) / len(S.BASE["cs_pm"]))
    assert b.get("no_such_metric", "TOP") is None
    assert S.champ_factor("cs_pm", 887, "TOP") == 1.0 and S.matchup_bonus(None, None) == 0.0   # 2.1.1 才接 OP.GG
    for mid, rows in S.BASE.items():
        m = S.BY_ID[mid]
        for role, row in rows.items():
            p50, good = row[0], row[1]                                    # 第三项（可选）= p10 锚点
            assert role in S.ROLES
            assert (good > p50) if m.kind in ("hi", "diff") else (good < p50), (mid, role)


def test_zone_and_time_weight():
    assert S.zone(500, 500) == "BASE" and S.zone(14500, 14500) == "BASE"
    assert S.zone(1500, 10500) == "TOP" and S.zone(4500, 14000) == "TOP"
    assert S.zone(10500, 1500) == "BOT" and S.zone(14000, 4500) == "BOT"
    assert S.zone(7400, 7400) == "MID" and S.zone(4200, 6800) == "JG" and S.zone(9866, 4414) == "JG"
    assert S.time_weight(0) == pytest.approx(1.6) and S.time_weight(900) == pytest.approx(1.2)
    assert S.time_weight(1800) == pytest.approx(0.8) and S.time_weight(3600) == pytest.approx(0.8)


def test_lane_end_first_tower_else_fallback(fx):
    gv = gv_of(fx)
    ev = [e for f in gv.tl["info"]["frames"] for e in f["events"]]
    first = min(e["timestamp"] for e in ev if e.get("type") == "BUILDING_KILL" and e.get("buildingType") == "TOWER_BUILDING")
    assert gv.lane_end == pytest.approx(first / 1000) and gv.lane_src == "first_tower"
    for f in fx["timeline"]["frames"]:
        f["events"] = [e for e in f["events"] if e.get("type") != "BUILDING_KILL"]
    gv2 = gv_of(fx)
    assert gv2.lane_end == S.LANE_FALLBACK and gv2.lane_src == "fallback_14"


# ---------- 团战聚类 / 支援归因：在真实 GV 上换一组手写击杀
def _kill(t_s, killer, victim, pos, *assists):
    return {"t": t_s * 1000.0, "killer": killer, "victim": victim, "assists": list(assists), "pos": pos}


@pytest.fixture
def lanes(fx):
    gv = gv_of(fx)
    by = {(pv.p.team, pv.role): pv for pv in gv.pvs}
    assert len(by) == 10
    gv.kills, gv.fights, gv.monsters = [], [], []
    gv.lane_end = 840.0
    return gv, by


def test_fights_cluster_by_time_distance_people(lanes):
    gv, by = lanes
    b, r = (lambda role: by[(100, role)]), (lambda role: by[(200, role)])
    mid = (7400, 7400)
    gv.kills = [
        # 3 次击杀、15 秒内、同一处 → 团战
        _kill(600, b("MIDDLE"), r("MIDDLE"), mid), _kill(608, b("JUNGLE"), r("JUNGLE"), (7600, 7300)),
        _kill(620, r("TOP"), b("TOP"), (7900, 7700)),
        # 2 次击杀但 6 人卷入 → 团战
        _kill(900, b("BOTTOM"), r("BOTTOM"), (10500, 1500), b("UTILITY"), b("JUNGLE")),
        _kill(905, r("UTILITY"), b("UTILITY"), (10400, 1600), r("JUNGLE")),
        # 2 次击杀、只有 4 人 → 不是
        _kill(1200, b("TOP"), r("TOP"), (1500, 10500)), _kill(1210, r("JUNGLE"), b("TOP"), (1600, 10400)),
        # 时间近但相隔很远 → 各算各的（单杀，不是团战）
        _kill(1500, b("MIDDLE"), r("MIDDLE"), mid), _kill(1505, b("TOP"), r("TOP"), (1500, 10500)),
        _kill(1510, b("BOTTOM"), r("BOTTOM"), (10500, 1500)),
    ]
    S._fights(gv)
    assert [(f["kills"], f["t0"], f["t1"]) for f in gv.fights] == [
        (3, 600_000 - S.TF_PAD[0], 620_000 + S.TF_PAD[1]), (2, 900_000 - S.TF_PAD[0], 905_000 + S.TF_PAD[1])]
    assert id(b("UTILITY")) in gv.fights[1]["who"] and id(r("MIDDLE")) not in gv.fights[0]["who"]


def test_gank_rules(lanes):
    gv, by = lanes
    jg, top, mid = by[(100, "JUNGLE")], by[(100, "TOP")], by[(100, "MIDDLE")]
    etop, emid = by[(200, "TOP")], by[(200, "MIDDLE")]
    top_spot = (1500, 10500)
    tw = S.time_weight(300)
    # a) 打野 5 分钟上路抓下：上单参与 → 全额；上单自己在本路 → 不算支援
    gv.kills = [_kill(300, jg, etop, top_spot, top)]
    S._gank(gv)
    assert jg.tf["gank"] == pytest.approx(tw) and top.tf["gank"] == 0
    assert jg.tf["gank_lanes"] == {"TOP": 1} and jg.tf["roam"] == 1          # 对线期内 → 也记一次游走（地图控制）
    assert jg.tf["gank_ev"][0][3] == [top.i]                                   # 被支援的人（gank_pay 用他的表现）
    # b) 本路没人参与 → 减半
    gv.kills = [_kill(300, jg, etop, top_spot)]
    S._gank(gv)
    assert jg.tf["gank"] == pytest.approx(tw * 0.5)
    # c) 被支援的上单 15 秒内阵亡 → 再减半
    gv.kills = [_kill(300, jg, etop, top_spot, top), _kill(310, etop, top, top_spot)]
    S._gank(gv)
    assert jg.tf["gank"] == pytest.approx(tw * 0.5)
    # d) 打野自己在附近阵亡 → 减半，并记进"支援阵亡"（发育扣分）
    gv.kills = [_kill(300, jg, etop, top_spot, top), _kill(305, etop, jg, (1700, 10300))]
    S._gank(gv)
    assert jg.tf["gank"] == pytest.approx(tw * 0.5) and jg.tf["roam_death"] == pytest.approx(tw)
    # e) 对线期后的离线击杀不再算 Gank（D8：它们在参团率 / 团战参与率里）
    gv.lane_ends = {}
    gv.kills = [_kill(1310, mid, emid, (1500, 10500), top)]
    S._gank(gv)
    assert mid.tf["gank"] == 0 and mid.tf["gank_ev"] == [] and mid.tf["roam"] == 0
    # f) 龙团（史诗野怪 60 秒、3500 码内）：任何时间都算、×1.5、不看本区——打野在龙坑的击杀同样算；每个目标每人只记一次
    dragon = (9866, 4414)
    gv.monsters = [{"t": 1300_000.0, "team": 100, "type": "DRAGON", "who": [jg], "pos": dragon, "assists_known": True}]
    gv.kills = [_kill(1310, mid, emid, (9600, 4300), jg), _kill(1315, jg, etop, (9700, 4350), mid)]
    S._gank(gv)
    w = S.time_weight(1310) * 1.5
    assert mid.tf["gank"] == pytest.approx(w) and jg.tf["gank"] == pytest.approx(w)
    assert mid.tf["gank_lanes"] == {"OBJ": 1} and jg.tf["gank_lanes"] == {"OBJ": 1}
    assert mid.tf["gank_ev"] == [] and len(mid.tf["obj_ev"]) == 1 and mid.tf["roam"] == 0
    # g) 该路一塔掉了之后，这条路上的离线击杀不算 Gank；别的路还在对线期 → 照算
    gv.monsters = []
    gv.lane_ends = {"TOP": 240.0}
    gv.kills = [_kill(300, jg, etop, top_spot, top), _kill(300, jg, emid, (7400, 7400), mid)]
    S._gank(gv)
    assert jg.tf["gank_lanes"] == {"MID": 1}
    # 基地里的击杀不算
    gv.kills = [_kill(300, jg, etop, (500, 500), top)]
    S._gank(gv)
    assert jg.tf["gank"] == 0


def test_lane_opponent_boost_and_unknown_role_weights():
    def pv(role):
        return SimpleNamespace(role=role, opp=None)
    a, b = pv("MIDDLE"), pv("MIDDLE")
    a.opp, b.opp = b, a
    gv = SimpleNamespace(pvs=[a, b], profile=S.PROFILES["sr"], profile_id="sr")
    a.afk = b.afk = False
    base = {d: 50.0 for d in S.DIMS}
    da = dict(base, dmg=100.0)                               # 输出比对位高 50 分 → 输出权重 ×1.5
    tots, ws = S._totals(gv, [da, dict(base)])
    w0 = S.ROLE_W["MIDDLE"]
    boosted = w0["dmg"] * 1.5
    assert ws[0]["dmg"] == pytest.approx(boosted / (1 - w0["dmg"] + boosted), abs=1e-4)
    assert ws[1]["dmg"] == pytest.approx(w0["dmg"], abs=1e-4)
    assert tots[0] == pytest.approx(50 + 50 * boosted / (1 - w0["dmg"] + boosted)) and tots[1] == pytest.approx(50)
    # 只高 15 分 → 不放大；n/a 维度不进总分，其余权重重新归一
    tots, ws = S._totals(gv, [dict(base, dmg=65.0), dict(base, map=None)])
    assert ws[0]["dmg"] == pytest.approx(w0["dmg"], abs=1e-4) and "map" not in ws[1]
    assert sum(ws[1].values()) == pytest.approx(1, abs=1e-3)


def test_rank_ties_and_na():
    assert S._rank([50, 70, 70, None, 10]) == [3, 1, 1, 0, 4]


# ================================================================ ② 性质
def _check_rep(rep, *, role_based=True):
    m = rep.score8
    assert set(m["axes"]) == set(S.DIMS)
    for p in rep.players:
        assert set(p.six) == set(S.DIMS)
        for k, v in p.six.items():
            assert isinstance(v, int) and 0 <= v <= 100, (p.name, k, v)
            assert (v == 0 and p.ranks[k] == 0) if k in m["na"] else 1 <= p.ranks[k] <= len(rep.players)
        assert isinstance(p.total, float) and math.isfinite(p.total) and 0 <= p.total <= 100
        assert 1 <= p.trank <= len(rep.players)
        for d, rows in p.subs.items():
            assert d not in m["na"]
            for mid, raw, n in rows:
                assert S.BY_ID[mid].dim == d and math.isfinite(raw) and 0 <= n <= 1
    for w in m["weights"]:
        assert not w or abs(sum(w.values()) - 1) < 1e-3
    assert sorted(p.trank for p in rep.players)[0] == 1
    for team in rep.ctx.teams.values():                     # MVP = 队内总分最高（斗魂按 100 / 200 两边，同 2.0.3）
        mvp = [p for p in team if p.mvp]
        assert len(mvp) == 1 and mvp[0].total == max(p.total for p in team)
    json.dumps(P.game_detail(rep, with_thread=True), allow_nan=False)        # 存档里没有 NaN / inf


@pytest.mark.parametrize("seed", range(1, 9))
@pytest.mark.parametrize("v5", [False, True])
def test_simulated_games_bounded(seed, v5):
    g = SIM.simulate(seed, v5=v5, win100=bool(seed % 2))
    rep = rated(g)
    _check_rep(rep)
    m = rep.score8
    assert m["src"] == {"match": True, "timeline": True} and m["na"] == [] and m["role_based"]
    assert m["lane_end"] is not None and m["curve"] and len(m["curve"]["t"]) >= 20
    roles = {(p.team, p.role) for p in rep.players}
    assert len(roles) == 10
    for vals in m["curve"]["teams"].values():
        assert all(math.isfinite(v) and 0 <= v <= 100 for v in vals)


TL_DMG = {"dmg_tf", "tank_tf", "cc_tf", "dmg_late", "tank_late"}      # 要每分钟 damageStats（V5 帧）
TL_ANY = {"lane_cs", "gank", "roam"}                                  # V4 / V5 时间线都有


def _subs(rep):
    return {mid for p in rep.players for rows in p.subs.values() for mid, _r, _n in rows}


def test_v4_timeline_skips_damage_frame_metrics():
    """V4（LCU 老客户端）帧里没有 damageStats：团战 / 对线期后伤害这些小维度不计（不是按 0 分），V5 有。"""
    v4, v5 = rated(SIM.simulate(5)), rated(SIM.simulate(5, v5=True))
    assert TL_ANY <= _subs(v4) and not (TL_DMG & _subs(v4))
    assert (TL_ANY | TL_DMG) <= _subs(v5)


def test_missing_timeline_and_eog_only_paths(fx):
    full = rated(fx)
    no_tl = rated(fx, timeline=False)
    eog = rated(fx, match=False, timeline=False, rank=None)
    for rep in (no_tl, eog):
        _check_rep(rep)
        assert rep.score8["lane_end"] is None and rep.score8["curve"] is None and rep.score8["fights"] == 0
    assert no_tl.score8["src"] == {"match": True, "timeline": False}
    assert eog.score8["src"] == {"match": False, "timeline": False} and eog.score8["rank"] is None
    # 只有时间线才有的小维度（对线期 / 支援 / 游走）不出现；结算有的仍在
    for rep in (no_tl, eog):
        assert not (_subs(rep) & (TL_ANY | TL_DMG)) and {"dmg_pm", "cs_pm", "vis_pm", "alive"} <= _subs(rep)
    assert TL_ANY <= _subs(full)
    # 对局详情不是本局 → 丢掉，退回结算
    g = json.loads(json.dumps(fx))
    g["match"]["gameId"] = 1
    rep = rated(g)
    assert rep.match is None and rep.score8["src"]["match"] is False


@pytest.mark.parametrize("seed", range(1, 7))
@pytest.mark.parametrize("mode", ["CLASSIC", "ARAM", "CHERRY", None])
def test_ws3_modes_bounded(seed, mode):
    rep = ws3_games.game(seed, mode)
    P.assign_titles(rep)
    _check_rep(rep)
    if rep.mode in ("ARAM", "CHERRY"):
        assert "map" in rep.score8["na"] or not rep.score8["role_based"]


def test_better_player_scores_higher(fx):
    """单调性：把一个人的结算数据整体调好（多杀少死、多伤害 / 补刀 / 视野）→ 总分上升。"""
    rep0 = rated(fx, match=False, timeline=False)
    g = json.loads(json.dumps(fx))
    s = g["eog"]["teams"][0]["players"][0]["stats"]
    for k in ("CHAMPIONS_KILLED", "ASSISTS", "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "MINIONS_KILLED", "GOLD_EARNED", "VISION_SCORE"):
        s[k] = int(s.get(k, 0) * 1.5) + 1
    s["NUM_DEATHS"] = 0
    rep1 = rated(g, match=False, timeline=False)
    name = g["eog"]["teams"][0]["players"][0]["riotIdGameName"]
    t0 = next(p.total for p in rep0.players if p.name == name)
    t1 = next(p.total for p in rep1.players if p.name == name)
    assert t1 > t0


# ================================================================ 数据管线（matchdata）
def test_normalize_match_v4_to_v5(fx):
    m = MD.normalize_match(fx["match"])
    info = m["info"]
    assert info["gameId"] == fx["match"]["gameId"] and len(info["participants"]) == 10
    p = info["participants"][0]
    assert p["puuid"] and p["teamPosition"] in S.ROLES and isinstance(p["win"], bool)
    assert "totalTimeCCDealt" in p and "totalTimeCrowdControlDealt" not in p
    assert {t["teamId"] for t in info["teams"]} == {100, 200} and sum(t["win"] for t in info["teams"]) == 1
    assert MD.normalize_match(m) == m                                     # V5 原样
    assert MD.normalize_match({"metadata": {}, "info": m["info"]})["info"] is not None
    for bad in (None, {}, [], "x", {"participants": "x"}):
        assert MD.normalize_match(bad) is None


def test_normalize_timeline_v4_and_v5(fx):
    t4 = MD.normalize_timeline(fx["timeline"])
    t5 = MD.normalize_timeline(SIM.simulate(21, win100=True, v5=True)["timeline"])
    for t in (t4, t5):
        fr = t["info"]["frames"]
        assert t["info"]["frameInterval"] == 60000 and len(fr) >= 30
        assert set(fr[1]["participantFrames"]) == {str(i) for i in range(1, 11)}
        mons = [e for f in fr for e in f["events"] if e.get("type") == "ELITE_MONSTER_KILL"]
        assert mons and all(e.get("killerTeamId") in (100, 200) for e in mons)
    assert MD.normalize_timeline(t5) == t5
    for bad in (None, {}, {"frames": []}, "x"):
        assert MD.normalize_timeline(bad) is None


def test_eog_field_map():
    f = MD.from_eog_stats({"CHAMPIONS_KILLED": 7, "NUM_DEATHS": 2, "TOTAL_TIME_CROWD_CONTROL_DEALT": 90,
                           "VISION_SCORE": 33, "LEVEL": 16, "junk": "x"})
    assert f == {"kills": 7.0, "deaths": 2.0, "totalTimeCCDealt": 90.0, "visionScore": 33.0, "champLevel": 16.0}
    assert MD.from_eog_stats({"kills": 3})["kills"] == 3.0                # 驼峰版本客户端


def test_average_rank():
    assert MD.tier_value("GOLD", "II") == 14 and MD.tier_value("MASTER") == 28 and MD.tier_value("x") is None
    r = MD.average_rank([("GOLD", "II"), ("PLATINUM", "IV"), None])
    assert r == {"tier": "GOLD", "division": "I", "n": 2}
    assert MD.average_rank([None, None]) is None and MD.average_rank([]) is None
    assert MD.average_rank([("MASTER", ""), ("CHALLENGER", "I")])["tier"] == "GRANDMASTER"
    assert MD.rank_text(r) == "黄金 I" and MD.rank_text(r, "en") == "Gold I"
    assert MD.rank_text(None) == "未知" and MD.rank_text(None, "en") == "unknown"
    assert MD.solo_rank({"queueMap": {"RANKED_SOLO_5x5": {"tier": "SILVER", "division": "III"}}}) == ("SILVER", "III")
    assert MD.solo_rank({"queues": [{"queueType": "RANKED_FLEX_SR", "tier": "GOLD", "division": "I"}]}) == ("GOLD", "I")
    assert MD.solo_rank({"queueMap": {"RANKED_SOLO_5x5": {"tier": "NONE"}}}) is None


class FakeLCU:
    def __init__(self, fx, *, late=1, timeline=True):
        self.fx, self.late, self.tl, self.calls = fx, late, timeline, []

    def get(self, path):
        self.calls.append(path)
        if path.startswith("/lol-match-history/v1/games/"):
            if self.late > 0:
                self.late -= 1
                raise RuntimeError("404")
            return self.fx["match"]
        if path.startswith("/lol-match-history/v1/game-timelines/"):
            if not self.tl:
                raise RuntimeError("404")
            return self.fx["timeline"]
        if path.startswith("/lol-ranked/v1/ranked-stats/"):
            pu = path.rsplit("/", 1)[1]
            if pu.endswith("-1"):                                    # 一个人查不到段位 → 不算进平均
                raise RuntimeError("boom")
            return {"queueMap": {"RANKED_SOLO_5x5": {"tier": "GOLD", "division": "II"}}}
        raise AssertionError(path)


def test_fetch_lcu_retries_and_falls_back(fx):
    waits = []
    gid = fx["match"]["gameId"]
    lcu = FakeLCU(fx, late=2)
    out = MD.fetch_lcu(lcu, gid, wait=waits.append)
    assert waits == [MD.MATCH_WAIT, MD.MATCH_WAIT] and out["match"]["info"]["gameId"] == gid
    assert out["timeline"]["info"]["frames"] and out["rank"] == {"tier": "GOLD", "division": "II", "n": 9}
    out = MD.fetch_lcu(FakeLCU(fx, late=99, timeline=False), gid, wait=waits.append, tries=3)
    assert out == {"match": None, "timeline": None, "rank": None}
    assert MD.fetch_lcu(FakeLCU(fx), 0) == {"match": None, "timeline": None, "rank": None}


# ================================================================ ③ 端到端（夹具）
def test_e2e_report_images_and_order(fx):
    """Webhook：Components V2 版 = 整卡 + 剧透（全场列表 / 对比图 / 各维最高）+ 剧透（成就）；embed 降级版 = 分图，顺序 排名 → 一句话 → 曲线。"""
    rep = rated(fx)
    assert rep.avg_rank == RANK and rep.score8["rank"] == RANK
    rep.mine[0].unlocked = ["games_100"]
    squad = P.squad(rep)
    assert [p.total for p in squad] == sorted((p.total for p in squad), reverse=True)
    cms = [P.comment_of(p, rep, "zh") for p in squad]
    assert all(cms) and max(map(len, cms)) <= 18 and len(set(cms)) == 5 and not any(P.comment_of(p, rep, "zh") for p in rep.others)
    # ---- V2
    v2, files = P.webhook_v2(rep, "zh", {})
    assert v2["flags"] == P.F_V2 and v2["allowed_mentions"] == {"parse": []}
    tr = f"trends-{rep.game_id}.png"                                        # round 3：每人走势 = 第二张图
    # 2.2.x：整卡附件是动图（胜 / 负字标扫光）；其余仍是 PNG
    assert [n for n, _b in files] == [f"card-{rep.game_id}.gif", tr] and all(len(b) < 1024 * 1024 for _n, b in files)
    assert files[0][1][:6] == b"GIF89a" and all(b[:8] == PNG for _n, b in files[1:])
    card = f"card-{rep.game_id}.gif"
    assert [(x["id"], x["filename"]) for x in v2["attachments"]] == [(0, card), (1, tr)]
    a, b, c = v2["components"]
    assert a["accent_color"] == P.accent(rep) and not any("spoiler" in x for x in (a, b, c))   # 2026-12-18：不再剧透
    sign = P.sent_line(rep, "zh")                                            # 2026-12-19：走势图下一行小字署名（不画进图里）
    assert [x["type"] for x in a["components"]] == [12, 12] + ([10] if sign else []) and a["components"][0]["items"][0]["media"]["url"] == "attachment://" + card
    assert not sign or (a["components"][2]["content"] == sign and sign.startswith("-# 由 ") and sign.endswith(" 的 Seamstress 发出"))
    assert a["components"][1]["items"][0]["media"]["url"] == "attachment://" + tr
    alt = a["components"][0]["items"][0]["description"]
    assert all(f"「{c}」" in alt for c in cms) and len(alt) <= 1000 and all(S.disp_text(p.total) in alt for p in squad)
    assert v2["attachments"][0]["description"] == alt and "AI" not in json.dumps(v2, ensure_ascii=False)
    assert [x["type"] for x in b["components"]] == [10]                      # 2026-12-19：只剩全场排名（没有对比图 / 各维最高）
    board = b["components"][0]["content"].split("\n")
    assert board[0] == "**全场排名**" and board[1].startswith("-# **粗体** = ") and len(board) == 13
    assert board[-1].startswith("-# 人头 ") and " · 经济 " in board[-1]
    top = sorted(rep.players, key=P.team_order_key)[0]
    assert board[2].startswith(f"`#1   {S.disp_text(top.total):>4}` ") and all(len(ln.split("`")[1]) == 9 for ln in board[2:12])
    assert "各维最高" not in json.dumps(v2, ensure_ascii=False)
    assert c["components"][0]["content"].startswith("**本局成就 · ")
    assert v2["components"][-1] is c                                         # 成就永远最后
    s = json.dumps(v2, ensure_ascii=False)
    assert '"type": 2' not in s and '"type": 3' not in s                     # Webhook 发不了按钮 / 下拉框
    assert not P.EMOJI_RE.search(json.dumps(v2["components"][:-1], ensure_ascii=False))   # emoji 只在成就段（2026-12-18 例外）
    assert len(P.webhook_v2(rep, "zh", {"discord_achievements": "off"})[0]["components"]) == 2
    # ---- embed 降级
    pl = P.discord_payload(rep, "zh")
    assert pl["allowed_mentions"] == {"parse": []} and len(pl["embeds"]) == 3
    lines = pl["embeds"][0]["description"].split("\n")
    assert lines[0].startswith("**胜利**") or lines[0].startswith("**失利**")
    assert len(lines) == 1 + len(squad)
    for p, ln, cm in zip(squad, lines[1:], cms):                            # 名次顺序；称号、评分、短评都在
        assert ln.startswith(f"`{p.grank}` **{P.name_text(p.name)}**") and ln.endswith(f" · {S.disp_text(p.total)} · 「{P.md_escape(cm)}」")
    assert pl["embeds"][1]["title"] == "全场排名" and pl["embeds"][1]["description"].split("\n")[1].startswith("`#1 ")   # 不再剧透
    assert pl["embeds"][2]["title"].startswith("本局成就 · ") and "||" not in pl["embeds"][2]["description"]
    assert not any("footer" in e or "author" in e for e in pl["embeds"])
    full = P.discord_full(rep, "zh")                                        # 完整分段只给按钮用：成就永远最后
    assert [x.get("title") for x in full["embeds"]][-2:] == ["📋 全场评分排名", "✨ 本局高光"]
    pl, files = P.with_images(rep, pl, "zh")
    assert [n for n, _b in files] == ["rank.png", "curve.png"]
    assert all(b[:8] == PNG and len(b) < 1024 * 1024 for _n, b in files)
    assert pl["embeds"][0] == {"color": P.accent(rep), "image": {"url": "attachment://rank.png"}}
    assert pl["embeds"][1]["image"]["url"] == "attachment://curve.png" and pl["embeds"][1]["description"].split("\n") == [
        f"`{p.grank}` {P.riot_id(p)}：{P.md_escape(cm)}" for p, cm in zip(squad, cms)]
    assert len(pl["embeds"]) == 4 and sum(P._embed_len(e) for e in pl["embeds"]) <= 2200
    # 没有时间线 → 没有曲线图，E2 只有一句话
    r2 = rated(fx, timeline=False)
    pl2, files = P.with_images(r2, P.discord_payload(r2, "en"), "en")
    assert [n for n, _b in files] == ["rank.png"] and "image" not in pl2["embeds"][1] and pl2["embeds"][1]["description"].startswith("`1` ")
    # 关了图 → 纯文字（完整核心）
    pl3, files = P.with_images(rep, P.discord_payload(rep, "zh"), "zh", radar_on=False)
    assert files == [] and "attachments" not in pl3 and len(pl3["embeds"][0]["description"].split("\n")) == 1 + len(squad)
    assert "_plain" not in P._strip_radar(pl)
    assert len(pl["_plain"]["embeds"]) == 3 and len(pl["_plain"]["embeds"][0]["description"].split("\n")) == 1 + len(squad)


def test_e2e_game_detail_record(fx):
    rep = rated(fx)
    g = P.game_detail(rep, with_thread=True)
    assert g["sv"] == S.SV and g["axes"] == list(S.DIMS)
    assert g["s8"]["src"] == {"match": True, "timeline": True} and g["s8"]["lane_end"] and g["s8"]["fights"] >= 1
    c = g["curve"]
    assert len(c["minutes"]) == len(c["lead"]) and c["minutes"][0] == S.CURVE_START and len(c["us"]) == len(c["them"]) == len(c["snap"])
    assert "line" not in g                                  # 没有全队那一句了：短评在每个人的 cm 里
    mine_cm = [p.get("cm") for p in g["teams"][0]["players"]]
    assert all(c and 0 < len(c["zh"]) <= 18 and 0 < len(c["en"]) <= 36 for c in mine_cm)
    assert not any(p.get("cm") for t in g["teams"][1:] for p in t["players"])
    ps = [p for t in g["teams"] for p in t["players"]]
    assert all({"tot", "trk", "role", "sub"} <= set(p) for p in ps)
    assert any(p.get("gl") for p in ps if p["role"] == "JUNGLE")
    slim = P.game_detail(rep)                                               # 名人堂那份：没有子指标 / 曲线
    assert "curve" not in slim and all("sub" not in p for t in slim["teams"] for p in t["players"])
    rows = charts.rank_rows_from_game(g, "all")
    assert len(rows) == 10 and [r["total"] for r in rows] == sorted((r["total"] for r in rows), reverse=True)
    assert charts.render_rank(rows, "en", 10, "all")[:8] == PNG
    assert charts.render_curve(c, "zh", g["s8"]["lane_end"])[:8] == PNG
    assert charts.render_curve(None, "zh") is None


def test_e2e_bot_message_buttons_gallery_and_old_relay(fx):
    from seamstress import discord_bot as D
    rep = rated(fx)
    rep.mine[0].unlocked = ["games_100"]
    b = D.bundle(rep, {"bot_token": "t", "channel_id": "1", "app_id": "2", "public_key": "a" * 64, "language": "zh"})
    assert b["v"] == 5 and set(b["images"]) == {"card", "trends"} and b["has_ach"] is True
    assert all(base64.b64decode(x)[:8] == PNG for x in b["images"].values())
    assert b["board"].split("\n")[0] == "**全场排名**" and b["board"].split("\n")[2].startswith("`#1 ") and b["ach"].startswith("**本局成就 · ") and "games_100" not in b["ach"]
    assert "###" not in b["board"] + b["ach"] + b["mtext"]
    msg = b["message"]
    comps = msg["components"][0]["components"]
    # 主消息只有：整卡 → 每人走势（round 3）→ 选线下拉 → 一行小字署名（2026-12-19）→ 下拉框 → 按钮（没有别的文字、没有页脚）
    sign = P.sent_line(rep, "zh")
    assert [c["type"] for c in comps] == [12, 12, 1] + ([10] if sign else []) + [1, 1]
    assert D.text_total(msg) == len(sign) and (not sign or "我" not in sign)
    assert comps.pop(1)["items"][0]["media"]["url"] == "{IMG}/trends.png"
    line = comps.pop(1)["components"][0]                                       # round 4：走势图下面的选线下拉（12 项，可多选）
    assert line["type"] == 3 and line["custom_id"] == "ss|{K}|0|l" and (line["min_values"], line["max_values"]) == (0, len(line["options"]))
    assert sum(1 for o in line["options"] if o.get("default")) == 7 and not P.EMOJI_RE.search(json.dumps(line, ensure_ascii=False))
    if sign:
        assert comps.pop(1)["content"] == sign
    assert comps[0]["items"][0]["media"]["url"] == "{IMG}/card.png" and len(comps[0]["items"]) == 1
    squad = P.squad(rep)
    assert all(str(p.name).split("#")[0] in comps[0]["items"][0]["description"] for p in squad)
    sel = comps[1]["components"][0]
    assert sel["type"] == 3 and sel["custom_id"] == "ss|{K}|0|s"
    assert [o["label"] for o in sel["options"]] == [f"{p.grank} · {p.name}" for p in squad]
    assert [o["description"].split(" · ")[-1] for o in sel["options"]] == [S.disp_text(p.total) for p in squad]
    assert [x["custom_id"][-1] for x in comps[2]["components"]] == ["t", "a"]           # 2026-12-19：没有八维对比按钮
    assert [x["label"] for x in comps[2]["components"]][:1] == ["全场排名"]
    assert [p["name"] for p in b["players"]] == [p.name for p in squad]       # 同一个顺序
    s = json.dumps(msg, ensure_ascii=False)
    assert "本局高光" not in s and "敌方" not in s and not P.EMOJI_RE.search(s)
    assert D.count_components(msg["components"]) <= D.MAX_COMPONENTS and D.text_total(msg) <= D.MAX_TEXT
    # 2.0.3 的中转：没有图、没有下拉框 / 全场 / 成就按钮；文字版带称号和评分；仍在上限内
    old = D.downgrade(b)
    so = json.dumps(old["message"], ensure_ascii=False)
    assert old["v"] == 1 and "alt" not in old and "images" not in old and "match_id" not in old
    assert '"type": 12' not in so and '"type": 3,' not in so and "{IMG}" not in so and "|0|t" not in so and "|0|a" not in so
    assert all(f" · {S.disp_text(p.total)}" in so and f"ss|{{K}}|{i}|d" in so for i, p in enumerate(squad))
    assert D.count_components(old["message"]["components"]) <= D.MAX_COMPONENTS and D.text_total(old["message"]) <= D.MAX_TEXT
    # R210 初版的中转（discord_v 2）：有图和全场 / 成就按钮，没有下拉框 / 八维对比
    v2 = D.downgrade(b, 2)
    s2 = json.dumps(v2["message"], ensure_ascii=False)
    assert v2["v"] == 2 and "{IMG}/card.png" in s2 and "|0|t" in s2 and "|0|a" in s2 and "|0|m" not in s2 and "|0|s" not in s2
    assert set(v2["images"]) == {"card"} and "extra" not in v2

    class Sess:
        def __init__(self, j):
            self.j = j

        def get(self, url, timeout=0):
            return SimpleNamespace(json=lambda: self.j)
    assert D._for_relay("https://r", b, Sess({"ok": True, "discord": True})) == old          # 2.0.3 的中转（没有 discord_v）
    assert D._for_relay("https://r", b, Sess({"ok": True, "discord": True, "discord_v": 2})) == v2
    new = D._for_relay("https://r", b, Sess({"ok": True, "discord": True, "discord_v": 5}))
    assert new["message"] == b["message"] and "alt" not in new and new["v"] == 5
    v4 = D._for_relay("https://r", b, Sess({"ok": True, "discord": True, "discord_v": 4}))     # round 3 的中转：有走势图，没有选线下拉
    s4 = json.dumps(v4["message"], ensure_ascii=False)
    assert v4["v"] == 4 and "alt" not in v4 and "trend" not in v4 and "{IMG}/trends.png" in s4 and "|0|l" not in s4 and "|0|s" in s4
    v3 = D._for_relay("https://r", b, Sess({"ok": True, "discord": True, "discord_v": 3}))     # round 2 的中转：旧回执，不带明细图
    assert v3["v"] == 3 and "alt" not in v3 and all("pages" not in pl and "reply" not in pl for pl in v3["players"])
    assert D.relay_v("https://r", Sess({"ok": True, "discord": True, "discord_v": 2})) == 2
    # 硬性保证：别处拼的超长消息（没有 alt）降级 / 直发都被压回上限
    big = {"v": 3, "message": {"flags": D.F_V2, "components": [{"type": 17, "components":
           [D._text("x" * 3000), D._text("y" * 3000)] + [{"type": 1, "components": [D._btn("b", f"ss|{{K}}|{i}|d")]} for i in range(30)]}]}}
    for out in (D.downgrade(big), D.downgrade(big, 2), D._for_relay("https://r", big, Sess({"ok": True, "discord": True, "discord_v": 3}))):
        assert D.count_components(out["message"]["components"]) <= D.MAX_COMPONENTS and D.text_total(out["message"]) <= D.MAX_TEXT


def test_broadcast_titles_on_eight_dims(fx):
    from seamstress import broadcast as B
    assert len(B.TITLES) == 215 and len({t.id for t in B.TITLES}) == 215
    rep = rated(fx)
    ids = [p.btitle for p in rep.players if p.btitle]
    assert len(ids) == len(set(ids)) == 10                                # 全场每人一个、不重复


# ---------- 自定义峡谷：客户端不给位置 → 按对线期站位补齐整队，对不上就退回通用档案
def _no_pos(fx, keep=()):
    import copy
    rep = P.parse(fx["eog"])
    P.attach_match(rep, {"match": fx["match"], "timeline": fx["timeline"]})
    for i, p in enumerate(rep.players):
        if i not in keep:
            p.pos = ""
    m = copy.deepcopy(rep.match)
    for q in m["info"]["participants"]:
        q.pop("teamPosition", None)
        q.pop("individualPosition", None)
    return rep, m


def test_custom_rift_infers_lanes_from_timeline(fx):
    want = [pv.role for pv in gv_of(fx).pvs]
    for keep in ((), (0, 3), (4, 9)):
        rep, m = _no_pos(fx, keep)
        gv = S.GV(rep, m, rep.timeline)
        assert [pv.role for pv in gv.pvs] == want and gv.role_based and gv.profile_id == "sr", keep


def test_custom_rift_unclear_positions_fall_back_to_generic(fx):
    import copy
    rep, m = _no_pos(fx)
    tl = copy.deepcopy(rep.timeline)
    for f in tl["info"]["frames"]:                     # 所有人整个对线期都挤在中路：分不出位置
        for pf in (f.get("participantFrames") or {}).values():
            pf["position"] = {"x": 7400, "y": 7400}
    gv = S.GV(rep, m, tl)
    assert not gv.role_based and gv.profile_id == "generic"
    rep, m = _no_pos(fx)
    gv = S.GV(rep, m, None)                            # 没时间线：老规则只补打野 / 辅助 → 不够 8 人
    assert not gv.role_based and gv.profile_id == "generic"
