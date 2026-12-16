"""R210 final pass：QA-final 的 should-fix。

1. "有人带"的句子 / 称号只在队里真有人明显高于全场平均时用（`requires: has_carry`）；
2. 大乱斗后段：伤害前两名 / 占比高的人、扛伤最多的人不拿"隐身 / 躺 / 不参团 / 没输出"；
3. 带边上显示同分的人进前段；
4. 毒舌称号 / 全队一句话也避开最近用过的（和短评同一个本机历史文件）；
10. 写了位置的句子 / 称号只给对得上位置的人（`requires: role_*`）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import broadcast as B, commentary as C, postgame as P, roast as R, score8  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402
from tests.test_commentary_pool import ctx  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARRY_IDS = ("any-bot-dragged-down-02", "any-bot-dragged-down-03", "any-bot-dragged-down-05", "any-bot-dragged-down-08",
             "any-bot-dragged-down-09", "any-bot-dragged-down-12", "sr-bot-dragged-down-01", "aram-bot-dragged-down-01",
             "aram-bot-dragged-down-02")


def rift(seed=3):
    g = SIM.simulate(seed=seed, v5=True)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    return rep


def picks(c, n=60, lang="zh"):
    """这名玩家在 n 个不同对局 id 下挑到的句子（池里的条目）。"""
    out = []
    for gid in range(1, n + 1):
        g = {"lang": lang, "game_id": gid, "profile": c["profile"], "used": set(), "used_triggers": set(), "history": {}}
        out.append(C.TemplateProvider().pick(g, c))
    return out


# ---------------------------------------------------------------- 1：有人带
def test_carry_lines_are_gated_in_the_pool_files():
    pool = {o["id"]: o for o in C.load_pool()}
    for i in CARRY_IDS:
        assert "has_carry" in pool[i]["requires"], i
    free = [o for o in pool.values() if o["trigger"] == "dragged_down" and not o["requires"]]
    for prof in ("sr", "aram", "arena"):
        assert sum(1 for o in free if C.usable(o, prof, "loss")) >= 2, prof           # 没人带的队伍也有得挑
    titles = {o["id"]: o for o in R.load_titles()}
    assert "has_carry" in titles["rt-carried-02"]["requires"] and "has_carry" in titles["rt-carried-05"]["requires"]
    assert C.valid_line(dict(id="x", mode="any", band="top", result="any", trigger="solid", zh="a", en="b", requires=["nope"])) == "bad requires"


def test_dragged_down_never_claims_a_carry_when_nobody_carried():
    low = ctx(band="bottom", pos=4, win=False, total=30.0, lobby_avg=50.0, k=1, d=6, a=2, share=0.2, kp=0.5, team_kills=8,
              dims={}, triggers=["dragged_down"], facts=set())
    got = picks(low)
    assert {ln["trigger"] for ln in got} == {"dragged_down"}
    assert not {ln["id"] for ln in got} & set(CARRY_IDS)
    with_carry = picks(dict(low, facts={"has_carry"}))
    assert {ln["id"] for ln in with_carry} & set(CARRY_IDS)                           # 真有人带：这些句子照常能用


def test_has_carry_fact_follows_the_best_teammate():
    rep = rift(3)
    P.assign_titles(rep)
    sq = P.squad(rep)
    last = sq[-1]
    avg = C.lobby_avg(rep)
    for q in sq:
        q.total = avg - 8.0                                                           # 全队都低于平均：没人带
    assert "has_carry" not in C.player_context(last, rep)["facts"]
    sq[0].total = avg + C.CARRY_GAP + 1.0
    assert "has_carry" in C.player_context(last, rep)["facts"]
    assert "has_carry" not in C.player_context(sq[0], rep)["facts"]                   # 自己不算自己的大腿
    assert "has_carry" in R.title_facts(last, C.player_context(last, rep), rep)       # 称号用同一份事实


# ---------------------------------------------------------------- 2：大乱斗后段
GENERIC = {"invisible", "carried", "absent", "no_damage", "dragged_down"}
LOW = dict(kda=30, dmg=35, tank=35, farm=35, support=35, cc=30, map=35, survive=25)


def aram(**kw):
    base = dict(profile="aram", band="bottom", pos=4, n=5, total=38.0, lobby_avg=50.0, med_deaths=12.0, mins=20.0, team_kills=60,
                role="", dims=LOW, facts=set(), dmg_rank=4, taken_rank=4)
    base.update(kw)
    return ctx(**base)


def test_aram_high_damage_players_are_not_called_invisible_or_carried():
    kat = aram(k=25, d=17, a=24, share=0.25, kp=0.8, dmg_rank=2, win=True)            # QA：Katarina 25/17/24 "记得谢谢带你的人"
    t = C.triggers_for(kat)
    assert "decent_but_last" in t and not set(t) & GENERIC
    assert R.title_triggers(dict(kat, triggers=t)) == []                              # 保留普通称号
    third = aram(k=9, d=14, a=20, share=0.27, kp=0.5, dmg_rank=3, win=False)          # 不是前两名，但占到 24% 以上
    assert not set(C.triggers_for(third)) & GENERIC and "decent_but_last" in C.triggers_for(third)
    quiet = aram(k=2, d=9, a=10, share=0.08, kp=0.2, dmg_rank=5, taken_rank=5, tshare=0.1, win=True)   # 真的没输出：照旧
    assert set(C.triggers_for(quiet)) & {"no_damage", "carried", "absent"} and "decent_but_last" not in C.triggers_for(quiet)


def test_aram_tanks_are_not_told_they_did_no_damage():
    sej = aram(k=6, d=11, a=43, share=0.09, tshare=0.34, mshare=0.4, kp=0.8, dmg_rank=5, taken_rank=1, win=False)   # QA：Sejuani 6/11/43
    t = C.triggers_for(sej)
    assert "no_damage" not in t and "invisible" not in t and "decent_but_last" in t
    # 峡谷不受影响：同样的数据在峡谷照旧
    sr = ctx(band="bottom", pos=4, total=38.0, share=0.08, dims=LOW, role="MIDDLE", dmg_rank=5, taken_rank=1, tshare=0.34)
    assert "no_damage" in C.triggers_for(sr) and "decent_but_last" not in C.triggers_for(sr)


# ---------------------------------------------------------------- 3：带边上的并列
def test_players_tied_on_the_shown_score_with_the_top_band_join_it():
    rep = rift(3)
    P.assign_titles(rep)
    sq = P.squad(rep)
    assert len(sq) == 5
    for q, v in zip(sq, (70.0, 60.0, 50.04, 50.0, 30.0)):                             # 第 3、4 名显示同分
        q.total = v
    assert score8.disp(sq[2].total) == score8.disp(sq[3].total)
    b = C.bands(rep)
    assert [b[q.key] for q in P.squad(rep)] == ["top", "top", "top", "top", "bottom"]
    assert C.player_context(sq[3], rep)["band"] == "top"
    assert R.title_triggers(C.player_context(sq[3], rep)) == []                       # 正常评价、普通称号
    sq[3].total = 49.0                                                                # 不并列：回到后段
    assert C.bands(rep)[sq[3].key] == "bottom"
    for q in sq:                                                                      # 五个人全并列：没有后段
        q.total = 50.0
    assert set(C.bands(rep).values()) == {"top"}


# ---------------------------------------------------------------- 4：不重复
def test_fresh_prefers_unused_then_least_recently_used():
    a, b, c = ({"id": x} for x in "abc")
    assert C.fresh([a, b, c], []) == [a, b, c]
    assert C.fresh([a, b, c], ["b"]) == [a, c]
    assert C.fresh([a, b, c], ["c", "a", "b"]) == [c]                                 # 都用过：最久没用的那一条
    assert C.fresh([], ["a"]) == []


def test_team_line_avoids_recent_lines(tmp_path):
    base = dict(profile="sr", roast=True, triggers=["stomped"], facts=set())          # 不是短局：峡谷只有少数几句 stomped 可用
    lines = [o for o in R.load_team() if o["trigger"] == "stomped" and R._mode_ok(o, "sr") and not o["requires"]]
    assert 2 <= len(lines) <= 6
    recent, seen = [], []
    for gid in range(100, 100 + 2 * len(lines)):
        ln = R.TeamPool().pick(dict(base, game_id=gid, recent=list(recent)))
        seen.append(ln["id"])
        recent.append(ln["id"])
    n = len(lines)
    assert set(seen[:n]) == {o["id"] for o in lines}                                  # 先把每一句都轮一遍
    assert all(seen[i] != seen[i - 1] for i in range(1, len(seen)))                   # 永远不连着两局同一句
    # 没有历史：行为和以前一样（同一局同一句）
    assert R.TeamPool().pick(dict(base, game_id=7)) == R.TeamPool().pick(dict(base, game_id=7))


def test_titles_and_team_line_use_the_comment_history_file(tmp_path, monkeypatch):
    path = str(tmp_path / "commentary_history.json")
    C.set_history(path)
    try:
        rep = None
        for seed in range(1, 40):
            rep = rift(seed)
            P.assign_titles(rep)
            if any(B.is_roast(p.btitle) for p in rep.players):
                break
        hit = [p for p in rep.players if B.is_roast(p.btitle)]
        assert hit
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for p in hit:
            assert data[R.HIST_TITLE + p.key][-1] == [str(rep.game_id), p.btitle]
        first = {p.key: p.btitle for p in hit}
        P.assign_titles(rep)                                                          # 同一局重算：自己不算进历史，称号不变
        assert {p.key: p.btitle for p in hit} == first
        rep.game_id = int(rep.game_id) + 1                                            # "下一局"同样的数据：这个人不会再拿同一个称号
        P.assign_titles(rep)
        for p in hit:
            if B.is_roast(p.btitle):
                assert p.btitle != first[p.key]
        # 全队一句话：记在同一个文件里
        c = dict(profile="sr", roast=True, triggers=["all_bad"], facts=set(), game_id=1)
        monkeypatch.setattr(R, "team_context", lambda _rep: dict(c))
        one = R.assign_team(rep)["id"]
        with open(path, encoding="utf-8") as f:
            assert json.load(f)[R.HIST_TEAM][-1] == [str(rep.game_id), one]
        rep.game_id = int(rep.game_id) + 1
        assert R.assign_team(rep)["id"] != one
    finally:
        C.set_history(None)


def test_sample_reports_do_not_write_history(tmp_path):
    path = str(tmp_path / "h.json")
    C.set_history(path)
    try:
        P.assign_titles(P.sample_report())
        assert not os.path.exists(path)
    finally:
        C.set_history(None)


# ---------------------------------------------------------------- 10：位置
ROLE_TITLES = {"rt-absent-10": "role_laner", "rt-absent-11": "role_laner", "rt-no-farm-10": "role_jungle", "rt-no-farm-12": "role_laner",
               "rt-no-farm-08": "role_laner", "rt-no-farm-09": "role_laner"}
ROLE_LINES = {"sr-bot-no-farm-01": "role_laner", "sr-bot-no-farm-02": "role_laner", "sr-bot-no-farm-03": "role_laner",
              "sr-bot-absent-02": "role_laner", "sr-bot-feed-03": "role_in_lane", "sr-bot-feed-04": "role_in_lane",
              "sr-bot-invisible-01": "role_in_lane", "sr-top-solid-01": "role_in_lane", "sr-top-mediocre-01": "role_in_lane"}


def test_role_bound_copy_carries_a_role_fact():
    titles = {o["id"]: o for o in R.load_titles()}
    for i, fact in ROLE_TITLES.items():
        assert titles[i]["requires"] == [fact] and titles[i]["mode"] == "sr", i
    pool = {o["id"]: o for o in C.load_pool()}
    for i, fact in ROLE_LINES.items():
        assert pool[i]["requires"] == [fact] and pool[i]["mode"] == "sr", i
    assert set(C.FACTS) <= set(R.TITLE_FACTS)


def test_role_facts_and_selection():
    rep = rift(3)
    P.assign_titles(rep)
    want = {"JUNGLE": {"role_jungle"}, "TOP": {"role_laner", "role_in_lane"}, "MIDDLE": {"role_laner", "role_in_lane"},
            "BOTTOM": {"role_laner", "role_in_lane"}, "UTILITY": {"role_in_lane"}}
    seen = set()
    for p in P.squad(rep):
        c = C.player_context(p, rep)
        if c["role"] in want:
            seen.add(c["role"])
            assert {f for f in c["facts"] if f.startswith("role_")} == want[c["role"]], c["role"]
    assert len(seen) == 5
    # 选句：打野永远挑不到"漏炮车 / 单带"，线上的人永远挑不到要求打野的
    jg = ctx(band="bottom", pos=4, win=False, total=30.0, role="JUNGLE", triggers=["no_farm"], facts={"role_jungle"})
    assert not {ln["id"] for ln in picks(jg)} & {"sr-bot-no-farm-01", "sr-bot-no-farm-02", "sr-bot-no-farm-03"}
    top = dict(jg, role="TOP", facts={"role_laner", "role_in_lane"})
    assert {ln["id"] for ln in picks(top)} & {"sr-bot-no-farm-01", "sr-bot-no-farm-02", "sr-bot-no-farm-03"}
    unknown = dict(jg, role="", facts=set())                                          # 读不到位置：带位置的句子都不用
    assert not {ln["id"] for ln in picks(unknown)} & set(ROLE_LINES)
    assert {ln["trigger"] for ln in picks(unknown)} == {"no_farm"}


def test_role_titles_only_reach_the_matching_role():
    rep = rift(3)
    P.assign_titles(rep)
    pool = [ln for ln in R.load_titles() if R._mode_ok(ln, "sr")]
    for role, banned in (("JUNGLE", {"rt-absent-10", "rt-absent-11", "rt-no-farm-12", "rt-no-farm-08", "rt-no-farm-09"}),
                         ("UTILITY", set(ROLE_TITLES)), ("TOP", {"rt-no-farm-10"})):
        p = next(q for q in P.squad(rep) if q.role == role)
        facts = R.title_facts(p, C.player_context(p, rep), rep)
        ok = {ln["id"] for ln in pool if set(ln["requires"]) <= facts}
        assert not ok & banned, role
    p = next(q for q in P.squad(rep) if q.role == "TOP")
    facts = R.title_facts(p, C.player_context(p, rep), rep)
    assert {"rt-absent-10", "rt-absent-11", "rt-no-farm-12"} <= {ln["id"] for ln in pool if set(ln["requires"]) <= facts | {"team_last"}}
