"""R210 final pass：QA-final 的 should-fix。

1. "有人带"的句子 / 称号只在队里真有人明显高于全场平均时用（`requires: has_carry`）；
2. 大乱斗后段：伤害前两名 / 占比高的人、扛伤最多的人不拿"隐身 / 躺 / 不参团 / 没输出"；
3. 带边上显示同分的人进前段；
4. 毒舌称号 / 全队一句话也避开最近用过的（和短评同一个本机历史文件）；
10. 写了位置的句子 / 称号只给对得上位置的人（`requires: role_*`）。
"""
import json
import re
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


# ================================================================ 5 / 6：主消息先发、每一步互不拖累
import threading  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402

from seamstress import charts, discord_bot as D  # noqa: E402

TOKEN = "x" * 30 + ".yy-zz"
CHAN, APP, PK = "234567890123456789", "123456789012345678", "ab" * 32
RELAY = "https://seamstress-relay.example.workers.dev"
BOT = {"discord_mode": "bot", "discord_bot_token": TOKEN, "discord_app_id": APP, "discord_public_key": PK,
       "discord_channel_id": CHAN, "party_relay": RELAY, "language": "zh"}
MID = "345678901234567890"


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class Relay:
    """假中转：/ping 按给定的能力回答，记下每次 POST。"""

    def __init__(self, ping, on_post=None):
        self.ping, self.calls, self.on_post = ping, [], on_post

    def get(self, url, timeout=None):
        self.calls.append(("GET", url, None))
        return Resp(200, self.ping)

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append(("POST", url, json))
        if self.on_post:
            self.on_post(url, json)
        return Resp(200, {"ok": True, "key": "a" * 24, "message_id": MID})


@pytest.fixture(scope="module")
def rift_rep():
    rep = rift(3)
    P.assign_titles(rep)
    return rep


def selects(msg):
    out = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("type") == 3:
                out.append(str(o.get("custom_id", ""))[-1:])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(msg)
    return out


def test_trend_pack_failure_sends_the_report_without_the_line_select(rift_rep, monkeypatch):
    good = D.bundle(rift_rep, BOT, player_images=False)
    assert "trend" in good and "l" in selects(good["message"]) and good["images"].get("trends")
    monkeypatch.setattr(charts, "trend_pack", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    b = D.bundle(rift_rep, BOT, player_images=False)
    assert "trend" not in b and "l" not in selects(b["message"])                      # 没有图层包 → 不出选线下拉
    assert "s" in selects(b["message"])                                               # "查看某人"照常
    assert b["images"].get("card") and b["images"].get("trends")                      # 整卡和默认走势图照发
    assert len(b["players"]) == len(good["players"]) and b["board"] == good["board"] and b["ach"] == good["ach"]
    assert D.enforce(b["message"]) == b["message"]


def test_player_stage_failures_cost_only_that_image(rift_rep, monkeypatch):
    n = len(D.bundle(rift_rep, BOT, player_images=False)["players"])
    # 维度明细的数据算不出来：没有明细图，其他照发
    with monkeypatch.context() as m:
        m.setattr(P, "player_dims", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("dims")))
        b = D.bundle(rift_rep, BOT)
        assert len(b["players"]) == n and b["images"].get("card") and all(pl["short"] for pl in b["players"])
        assert all(not pl["pages"] for pl in b["players"]) and any(pl["png"] for pl in b["players"])
    # 雷达卡 / 明细图画不出来：那个人的回执是文字版
    with monkeypatch.context() as m:
        m.setattr(charts, "render_radar_card", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("radar")))
        m.setattr(charts, "render_subdims", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("pages")))
        pack = D.player_pack(rift_rep, BOT)
        assert len(pack) == n and all(pl == {"png": "", "pages": [], "reply": None} for pl in pack)
        b = D.bundle(rift_rep, BOT)
        assert b["images"].get("card") and all(pl["reply"] and "{IMG}" not in json.dumps(pl["reply"]) for pl in b["players"] if pl["reply"])
    # 回执排不出来：没有回执（中转退回文字详情）
    with monkeypatch.context() as m:
        m.setattr(D, "reply", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("reply")))
        b = D.bundle(rift_rep, BOT, player_images=False)
        assert len(b["players"]) == n and all(pl["reply"] == [] for pl in b["players"])


def test_card_titles_and_coins_survive_failures_in_the_new_stages(tmp_path, monkeypatch):
    """走势 / 雷达 / 明细 / 毒舌 / 短评任何一步出错：称号、MVP、记账（hof.record → on_recorded）、整卡都还在。"""
    from seamstress import commentary, roast
    boom = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom"))               # noqa: E731
    monkeypatch.setattr(commentary, "assign", boom)
    monkeypatch.setattr(roast, "assign_titles", boom)
    monkeypatch.setattr(roast, "assign_team", boom)
    rep = rift(3)
    P.assign_titles(rep)
    assert all(p.title for p in rep.players) and all(p.btitle for p in rep.players) and sum(1 for p in rep.players if p.mvp) == 2
    for name in ("trend_layers", "render_trends", "render_radar_card", "render_subdims", "render_matrix", "trend_pack"):
        monkeypatch.setattr(charts, name, boom)
    pack = P.card_bundle(rep, "zh", dict(BOT))
    assert pack["card"] and pack["trends"] is None and pack["matrix"] is None
    b = D.bundle(rep, BOT)
    assert b["images"].get("card") and "trend" not in b and len(b["players"]) == 5 and all(not pl["png"] for pl in b["players"])
    # 整条机器人打包都出错：退回 Webhook；连发送本身出错，handle() 也照样记账并把这一局交回去
    g = SIM.simulate(seed=3, v5=True)
    recorded = []
    pg = P.PostGame(types.SimpleNamespace(general={**BOT, "discord_report": True, "discord_hooks": [{"name": "x", "url": "https://discord.com/api/webhooks/1/abc"}]}),
                    str(tmp_path / "hof.json"))
    pg.on_recorded = recorded.append
    hooked = []
    monkeypatch.setattr(D, "bundle", boom)
    monkeypatch.setattr(P, "post_discord", lambda url, pl, png=None, **kw: (hooked.append(url), (True, ""))[1])
    got = pg.handle(g["eog"], None, {"match": g["match"], "timeline": g["timeline"]})
    assert got is not None and recorded == [got] and len(hooked) == 1 and pg.last is got
    monkeypatch.setattr(pg, "send", boom)
    g2 = SIM.simulate(seed=4, v5=True, game_id=7000000002)
    got2 = pg.handle(g2["eog"], None, {"match": g2["match"], "timeline": g2["timeline"]})
    assert got2 is not None and recorded == [got, got2] and pg.last is got2


def test_unreadable_match_detail_still_gives_a_report(tmp_path, monkeypatch):
    """对局详情 / 时间线解析抛异常：这一局按只有结算数据处理，称号、记账、战报都还在。"""
    from seamstress import matchdata
    monkeypatch.setattr(matchdata, "normalize_match", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("shape")))
    g = SIM.simulate(seed=5, v5=True, game_id=7000000005)
    recorded = []
    pg = P.PostGame(types.SimpleNamespace(general={}), str(tmp_path / "hof.json"))
    pg.on_recorded = recorded.append
    rep = pg.handle(g["eog"], None, {"match": g["match"], "timeline": g["timeline"]})
    assert rep is not None and recorded == [rep] and rep.match is None and rep.timeline is None
    assert P.rated(rep) and all(p.title and p.btitle for p in rep.players)
    assert P.card_bundle(rep, "zh", {})["card"]


def test_main_message_goes_out_before_the_player_images(rift_rep, monkeypatch):
    order = []
    real = D.player_pack
    monkeypatch.setattr(D, "player_pack", lambda rep, g: (order.append("draw players"), real(rep, g))[1])
    relay = Relay({"ok": True, "discord": True, "discord_v": 5, "discord_late": 1}, lambda url, body: order.append(url.rsplit("/", 1)[1]))
    data = D.bundle(rift_rep, BOT, player_images=False)
    assert all(pl["png"] == "" and pl["pages"] == [] for pl in data["players"])
    assert all("{IMG}" not in json.dumps(pl["reply"]) for pl in data["players"])      # 首发的回执是文字版（不引用还没有的图）
    ok, err, info = D.post_info(BOT, data, session=relay, players=lambda: D.player_pack(rift_rep, BOT))
    assert ok and err == "" and info == {"key": "a" * 24, "message_id": MID, "v": 5, "late": True, "channel_id": data["channel_id"]}
    assert order == ["post"]                                                          # 主消息发出去的时候，每人的图还没开始画
    main = relay.calls[-1][2]
    assert main["images"].get("card") and main["images"].get("trends") and "trend" in main and "alt" not in main
    assert all(pl["png"] == "" for pl in main["players"])
    assert [c[1] for c in relay.calls if c[0] == "GET"] == [RELAY + "/ping"]          # 只问一次
    assert D.upload_players(BOT, rift_rep, info, session=relay) == (True, "")
    assert order == ["post", "draw players", "players"]
    kind, url, body = relay.calls[-1]
    assert url == RELAY + "/discord/players" and body["key"] == "a" * 24 and body["message_id"] == MID and body["channel_id"] == CHAN
    assert len(body["players"]) == len(main["players"]) == 5
    for pl in body["players"]:
        assert pl["png"] and len(pl["pages"]) == 2 and json.dumps(pl["reply"]).count("{IMG}") == 3
    assert TOKEN not in json.dumps(body) and "puuid" not in json.dumps(body)
    # 和一次画完的包是同一批图
    full = D.bundle(rift_rep, BOT)
    assert [(pl["png"], pl["pages"], pl["reply"]) for pl in full["players"]] == [(pl["png"], pl["pages"], pl["reply"]) for pl in body["players"]]


def test_older_relays_still_get_everything_in_one_post(rift_rep):
    for ping in ({"ok": True, "discord": True, "discord_v": 5}, {"ok": True, "discord": True, "discord_v": 4, "discord_late": 1}):
        relay = Relay(ping)
        data = D.bundle(rift_rep, BOT, player_images=False)
        ok, _err, info = D.post_info(BOT, data, session=relay, players=lambda: D.player_pack(rift_rep, BOT))
        assert ok and info["late"] is False
        posts = [c for c in relay.calls if c[0] == "POST"]
        assert len(posts) == 1 and posts[0][1].endswith("/discord/post")
        assert all(pl["png"] for pl in posts[0][2]["players"])                        # 图和主消息一起发（和以前一样）
    # 画图的函数出错：主消息照发
    relay = Relay({"ok": True, "discord": True, "discord_v": 5})
    data = D.bundle(rift_rep, BOT, player_images=False)
    ok, _err, info = D.post_info(BOT, data, session=relay, players=lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert ok and [c[1] for c in relay.calls if c[0] == "POST"] == [RELAY + "/discord/post"]


def test_postgame_send_posts_first_and_uploads_in_the_background(rift_rep, tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    real = D.player_pack

    def slow_pack(rep, g):
        started.set()
        assert release.wait(20)
        return real(rep, g)
    monkeypatch.setattr(D, "player_pack", slow_pack)
    relay = Relay({"ok": True, "discord": True, "discord_v": 5, "discord_late": 1})
    monkeypatch.setattr(D.requests, "get", relay.get)
    monkeypatch.setattr(D.requests, "post", relay.post)
    threads = []
    later = D.upload_players_later
    monkeypatch.setattr(D, "upload_players_later", lambda *a, **kw: (threads.append(later(*a, **kw)), threads[-1])[1])
    pg = P.PostGame(types.SimpleNamespace(general=dict(BOT)), str(tmp_path / "hof.json"))
    assert pg.send(rift_rep) == (True, "")                                            # 返回时每人的图还卡着没画完
    assert rift_rep.report_msg["id"] == MID and rift_rep.report_msg["bot"] is True
    assert [c[1].rsplit("/", 1)[1] for c in relay.calls if c[0] == "POST"] == ["post"]
    assert started.wait(20)
    release.set()
    threads[0].join(60)
    assert [c[1].rsplit("/", 1)[1] for c in relay.calls if c[0] == "POST"] == ["post", "players"]
    # 上传失败只记日志
    relay2 = Relay({})
    relay2.post = lambda *a, **kw: Resp(500, None)
    assert D.upload_players(BOT, rift_rep, {"key": "a" * 24, "message_id": MID}, session=relay2) == (False, "HTTP 500")
    assert D.upload_players(BOT, rift_rep, {}, session=relay2) == (False, "bad_settings")


# ================================================================ 8 / 9：文案、README、对比图列头
def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_stale_relay_copy_is_gone_and_panel_english_says_you():
    src = _read("seamstress", "ui", "i18n.js")
    # 2.2 flow：旧的机器人 6 步指南（含 dc_bot_guide_sub / dc_mode_d）整段删了（自带机器人只要一个 Token）
    assert "dc_bot_guide_sub" not in src and "dc_mode_d:" not in src
    assert "2.0.3 deployment" not in src and "中转必须是 2.0.3" not in src
    assert not re.search(r"dc_mode_d: '[^']*(Ocho estadísticas|8 項目図|8대 지표)", src)   # 西 / 日 / 韩不再描述旧的按钮布局
    assert "db_tr_me: 'You'" in src and "db_me_net: 'You {x}'" in src and "rc_you: 'You'" in src


def test_readme_states_what_the_relay_keeps_and_does_not_publish_the_scoring_standard():
    for name, days, old in (("README.md", f"{D.TTL_DAYS} days", "stores nothing once the room is empty"),
                            ("README.zh-CN.md", f"{D.TTL_DAYS} 天", "房间空了就什么都不留")):
        s = _read(name)
        assert old not in s and days in s, name
        a = s.index("### Post-game report on Discord" if name == "README.md" else "### Discord 赛后战报")
        sec = s[a:s.index("\n### ", a + 5)]
        assert "2.1.0" in sec
        assert not re.search(r"3\.0|16\.0|0\s*[–-]\s*100|weight|baseline|权重|基线|量纲|满分|平均线", sec), name   # 不公布评分口径
        assert 'Seamstress was created under Riot Games\' "Legal Jibber Jabber" policy using assets owned by Riot Games. ' \
               'Riot Games does not endorse or sponsor this project.' in s
    assert 'DISCORD_V = 5' in _read("relay", "src", "index.js") and "TTL_DAYS_DEFAULT = 14" in _read("relay", "src", "index.js")


def test_matrix_header_keeps_a_short_name_on_one_line():
    """"Player7" 只比列宽多出一点：缩一号放一行（以前在字母和数字之间断成两行）；真的长的名字照旧两行。"""
    pytest.importorskip("PIL")
    from PIL import Image
    import io
    rep = rift(3)
    P.assign_titles(rep)
    head = charts.head_from_report(rep, "en")
    rows = charts.rank_rows_from_report(rep, "squad", "en")
    assert len(rows) == 5
    ty = charts._Type(charts.SCALE * charts.SS)
    S = charts.REPORT_STYLE
    cw = S["mx_col_w"] - 8
    assert ty.width("Player7", S["xs"]) > cw >= ty.width("Player7", S["xs"] - 2)          # 正是"差一点"的情况
    for r, nm in zip(rows, ("Player7", "Player9", "Player6", "AOD", "Player8")):
        r["name"] = nm
    short = Image.open(io.BytesIO(charts.render_matrix(rows, head["axes"], "en", head)))
    rows[0]["name"] = "SuperLongSummonerNameThatNeverEnds"
    long = Image.open(io.BytesIO(charts.render_matrix(rows, head["axes"], "en", head)))
    assert long.size[1] - short.size[1] == 16 * charts.SCALE                              # 短名字：列头没有加高成两行
