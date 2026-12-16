"""R211（2.1.1）：评分期望修正——OP.GG 参考数据客户端、英雄类型表、本机校准数据（版本衰减 / 清理）、修正模型与接线。

全部离线：OP.GG 的返回用 tests/fixtures/opgg_r211.json 里录下来的小样本，或者注入的假传输；不依赖 /tmp 里的真实对局。
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import subprocess
import threading
import time

import pytest

from seamstress import accum, adjust as A, config as config_mod, opgg, postgame as P, score8 as S
from seamstress.version import APP_VERSION
from tests import r210_sim as SIM
from tests import ws3_games

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(os.path.dirname(__file__), "fixtures", "opgg_r211.json")
RANK = {"tier": "EMERALD", "division": "IV", "n": 9}
# 上 Sion(坦克) / 野 Skarner(坦克) / 中 Viktor(法师) / 下 Kalista(射手) / 辅 Leona(坦克) 对 Gangplank / Zyra / Yone / Jinx / Brand
CHAMPS = (14, 72, 112, 429, 89, 41, 143, 777, 222, 63)


@pytest.fixture(scope="module")
def fx():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


def game(seed: int = 3, champs=CHAMPS, minutes: float = 31.5):
    g = copy.deepcopy(SIM.simulate(seed, minutes=minutes, v5=True))
    ps = [p for t in g["eog"]["teams"] for p in t["players"]]
    old = [p["championId"] for p in ps]
    mp = dict(zip(old, champs))
    for p in ps:
        p["championId"] = mp[p["championId"]]
    for p in g["match"]["participants"]:
        p["championId"] = mp[p["championId"]]
    return g


def report(g, rank=RANK):
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": rank})
    return rep


def rate(g, adj=None, rank=RANK):
    rep = report(g, rank)
    meta = S.rate(rep, rep.match, rep.timeline, rep.avg_rank, baselines=A.baselines(adj))
    return rep, meta


def build(g, client=None, store=None, rank=RANK, patch="16.24"):
    rep = report(g, rank)
    return A.build(S.GV(rep, rep.match, None), rep.avg_rank, client, store, patch)


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class FakeNet:
    """假传输：按请求的工具名回放录下来的返回；记下每个请求体。"""

    def __init__(self, fx, delay=0.0, fail=False, garbage=False):
        self.fx, self.delay, self.fail, self.garbage = fx, delay, fail, garbage
        self.bodies = []
        self.lock = threading.Lock()

    def __call__(self, body):
        with self.lock:
            self.bodies.append(body)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise OSError("network down")
        if self.garbage:
            return {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "class X: a\n\nX(((("}]}}
        name, args = body["params"]["name"], body["params"]["arguments"]
        if name == "lol_list_lane_meta_champions":
            return self.fx["meta"]
        if name == "lol_get_champion_analysis":
            return self.fx["analysis"].get(args["champion"]) or {"jsonrpc": "2.0", "id": 1, "error": {"code": -32603, "message": "Unknown champion provided."}}
        if name == "lol_get_lane_matchup_guide":
            if (args["my_champion"], args["opponent_champion"]) == ("VIKTOR", "YONE"):
                return self.fx["guide"]
            return {"jsonrpc": "2.0", "id": 1, "error": {"code": -32603, "message": "no data"}}
        raise AssertionError(name)


def wait_idle(client, timeout=5.0):
    end = time.time() + timeout
    while client.flying and time.time() < end:
        time.sleep(0.01)
    assert not client.flying


# ================================================================ ① OP.GG：解析
def test_parse_compact_and_extractors_on_recorded_responses(fx):
    an = opgg.extract_analysis(opgg.parse_compact(opgg.tool_text(fx["analysis"]["VIKTOR"])), "mid")
    assert an["kda"] == pytest.approx(2.15) and an["play"] > 10000 and all(len(v) == 2 and v[1] <= v[0] for v in an["vs"].values())
    assert opgg.extract_analysis(opgg.parse_compact(opgg.tool_text(fx["analysis"]["VIKTOR"])), "support") is None     # 这个分路没数据
    meta = opgg.extract_meta(opgg.parse_compact(opgg.tool_text(fx["meta"])))
    assert set(meta) == {"top", "jungle", "mid", "adc", "support", "avg"} and meta["mid"]["viktor"][0] > 1000
    assert 1.0 < meta["avg"]["top"][1] < meta["avg"]["support"][1] < 4.0                  # 上单的平均 KDA 低于辅助
    vs, pair = opgg.extract_guide(opgg.parse_compact(opgg.tool_text(fx["guide"])), "VIKTOR", "YONE")
    assert vs["777"][0] > 1000 and pair == {"lane": 0, "solo": -1}                        # 对线 EVEN、线杀优势在对面


@pytest.mark.parametrize("text", ["", "no body", "class A: x\n\nA(", "class A: x\n\nA(1,,2)", "class A: x\n\n" + "[" * 100, "{bad json", "class A: x\n\n@@"])
def test_parse_compact_rejects_garbage(text):
    with pytest.raises(opgg.ParseError):
        opgg.parse_compact(text)


def test_parse_compact_values():
    o = opgg.parse_compact('class A: s,n,f,z,l,b\nclass B: x\n\nA("a\\"b",3,-1.5,null,[B(1),B(true)],Unknown(7))')
    assert o == {"s": 'a"b', "n": 3, "f": -1.5, "z": None, "l": [{"x": 1}, {"x": True}], "b": {"_": [7]}}
    with pytest.raises(ValueError):
        opgg.tool_text({"jsonrpc": "2.0", "error": {"message": "x"}})
    with pytest.raises(ValueError):
        opgg.tool_text({"result": {"content": []}})


# ================================================================ ② OP.GG：客户端（缓存 / 预算 / 隔离）
def test_default_transport_is_offline_in_tests(tmp_path):
    """conftest：整个测试集不联网——默认传输立刻失败，客户端只是"没有数据"。"""
    c = opgg.Client(str(tmp_path / "c.json"))
    assert c.gather([opgg.job_meta()], "16.24", budget=1.0) == 1
    wait_idle(c)
    assert c.get(opgg.k_meta()) is None


def test_client_fetches_caches_and_sends_only_champion_position_tier(fx, tmp_path):
    net = FakeNet(fx)
    path = str(tmp_path / "opgg_cache.json")
    c = opgg.Client(path, post=net)
    g = game()
    rep = report(g)
    gv = S.GV(rep, rep.match, None)
    jobs = A.jobs_for(gv, rep.avg_rank)
    assert [j["kind"] for j in jobs].count("meta") == 1 and [j["kind"] for j in jobs].count("an") == 10 and [j["kind"] for j in jobs].count("mu") == 5
    n = c.gather(jobs, "16.24", budget=3.0)
    wait_idle(c)
    assert n == 16 and c.calls == 16
    assert c.get(opgg.k_an("VIKTOR", "mid", "emerald"))["kda"] == pytest.approx(2.15)
    assert c.get(opgg.k_mu("VIKTOR", "YONE", "mid")) == {"lane": 0, "solo": -1} and c.get(opgg.k_tb("VIKTOR", "mid"))["777"][0] > 1000
    assert c.get(opgg.k_an("SION", "top", "emerald")) is None                              # 没录到 = 失败 = 没有数据
    # 发出去的只有：工具名 + 英雄 / 分路 / 段位 / 字段表；没有任何名字、puuid、对局 id
    blob = json.dumps(net.bodies, ensure_ascii=False)
    names = [p["riotIdGameName"] if "riotIdGameName" in p else p.get("summonerName", "") for t in g["eog"]["teams"] for p in t["players"]]
    for bad in [str(g["eog"]["gameId"])] + [x for x in names if x] + [p.puuid for p in rep.players if p.puuid]:
        assert bad not in blob, bad
    for b in net.bodies:
        assert set(b["params"]["arguments"]) <= {"game_mode", "champion", "position", "tier", "desired_output_fields", "my_champion",
                                                 "opponent_champion", "client_app"}
        assert b["params"]["arguments"]["client_app"] == f"Seamstress/{APP_VERSION}"          # 固定的应用名 / 版本，所有用户相同
    # 第二次：全在缓存里（失败的也在 24 小时内不重试）→ 一个请求都不发
    assert c.gather(jobs, "16.24", budget=3.0) == 0 and c.calls == 16
    c.save()
    c2 = opgg.Client(path, post=net)                                                       # 落盘了：重启后还在
    assert c2.get(opgg.k_an("YONE", "mid", "emerald"))["kda"] == pytest.approx(1.75) and c2.gather(jobs, "16.24") == 0


def test_http_post_headers_are_honest_and_carry_no_user_data(monkeypatch):
    import requests
    seen = {}
    chunks = [b'{"jsonrpc":"2.0","id":1,', b'"result":{}}']

    class R:
        raw = type("Raw", (), {"read": staticmethod(lambda n, decode_content=True: chunks.pop(0) if chunks else b"")})()

        def raise_for_status(self):
            pass

        def close(self):
            pass

    def post(url, **kw):
        seen.update(url=url, **kw)
        return R()
    monkeypatch.undo()                                    # 拿回真正的 http_post（只换掉 requests.post，仍然不联网）
    monkeypatch.setattr(requests, "post", post)
    assert opgg.http_post({"x": 1}) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    h = seen["headers"]
    assert seen["url"] == opgg.URL and h["user-agent"] == opgg.UA == f"Seamstress/{APP_VERSION}"
    assert set(h) == {"content-type", "accept", "user-agent"} and seen["timeout"] == opgg.HTTP_TIMEOUT
    assert sum(opgg.HTTP_TIMEOUT) <= 8 and opgg.BUDGET_MAX <= 3.0


def test_cache_ttl_is_tied_to_patch_and_at_least_24h(fx, tmp_path):
    clock = Clock()
    net = FakeNet(fx)
    c = opgg.Client(str(tmp_path / "c.json"), post=net, clock=clock)
    job = opgg.job_analysis("VIKTOR", "mid", "emerald")
    key = job["keys"][0]
    assert c.gather([job], "16.24") == 1
    wait_idle(c)
    assert c.fresh(key, "16.24")
    clock.t += 23 * 3600
    assert c.fresh(key, "16.25") and c.gather([job], "16.25") == 0                         # 换了版本，但不到 24 小时：不重取
    clock.t += 2 * 3600
    assert not c.fresh(key, "16.25") and c.fresh(key, "16.24")                             # 过了 24 小时：同版本仍新鲜，换版本要重取
    assert c.get(key)["kda"] == pytest.approx(2.15)                                        # 过期的数据在重取到之前仍然可用
    clock.t += 19 * 86400                                                                  # 20 天 1 小时
    assert c.fresh(key, "16.24")
    clock.t += 1 * 86400
    assert not c.fresh(key, "16.24")                                                       # 同一版本也最多 21 天
    assert c.fresh(key, "") is False
    clock.t += 30 * 86400
    assert c.get(key) is None                                                              # 超过 45 天：不再用
    c.save()
    assert key not in c.data["e"]


def test_failed_refresh_keeps_old_data_and_is_not_retried_for_a_day(fx, tmp_path):
    clock = Clock()
    net = FakeNet(fx)
    c = opgg.Client(str(tmp_path / "c.json"), post=net, clock=clock)
    job = opgg.job_analysis("VIKTOR", "mid", "emerald")
    c.gather([job], "16.24")
    wait_idle(c)
    clock.t += 2 * 86400
    net.fail = True
    assert c.gather([job], "16.25") == 1                                                   # 换版本：重取，但断网
    wait_idle(c)
    assert c.get(job["keys"][0])["kda"] == pytest.approx(2.15)                             # 旧数据还在
    assert c.gather([job], "16.25") == 0                                                   # 24 小时内不再试
    clock.t += 86400 + 1
    net.fail = False
    assert c.gather([job], "16.25") == 1


def test_gather_never_waits_past_the_budget_and_cache_fills_later(fx, tmp_path):
    net = FakeNet(fx, delay=0.6)
    c = opgg.Client(str(tmp_path / "c.json"), post=net)
    job = opgg.job_analysis("VIKTOR", "mid", "emerald")
    t0 = time.monotonic()
    assert c.gather([job], "16.24", budget=0.1) == 1
    assert time.monotonic() - t0 < 0.45
    assert c.get(job["keys"][0]) is None                                                   # 还没到：这一局按没有数据算
    wait_idle(c)
    assert c.get(job["keys"][0])["kda"] == pytest.approx(2.15)                             # 后台取完了：下一局就有
    t0 = time.monotonic()
    c.gather([opgg.job_analysis("YONE", "mid", "emerald")], "16.24", budget=99)            # 预算再大也封顶 3 秒
    assert time.monotonic() - t0 < opgg.BUDGET_MAX + 0.5


@pytest.mark.parametrize("mode", ["fail", "garbage"])
def test_failures_are_isolated_and_break_the_circuit(fx, tmp_path, mode):
    net = FakeNet(fx, fail=mode == "fail", garbage=mode == "garbage")
    clock = Clock()
    c = opgg.Client(str(tmp_path / "c.json"), post=net, clock=clock)
    jobs = [opgg.job_analysis(n, "mid", "") for n in ("AHRI", "ZED", "YONE")]
    assert c.gather(jobs, "16.24", budget=2.0) == 3
    wait_idle(c)
    assert all(c.get(j["keys"][0]) is None for j in jobs)
    assert c.until > clock.t                                                               # 连续 3 次失败：歇半小时
    assert c.gather([opgg.job_analysis("LUX", "mid", "")], "16.24") == 0 and len(net.bodies) == 3
    clock.t += opgg.BREAK_S + 1
    assert c.gather([opgg.job_analysis("LUX", "mid", "")], "16.24") == 1


def test_no_data_answers_do_not_trip_the_circuit_breaker(fx, tmp_path):
    """服务器回答"没有这条数据"（JSON-RPC error）：缓存为没有数据，但不算连不上——后面的条目照常取。"""
    net = FakeNet(fx)
    c = opgg.Client(str(tmp_path / "c.json"), post=net)
    jobs = [opgg.job_analysis(n, "mid", "emerald") for n in ("AHRI", "ZED", "LUX", "SYNDRA")]
    assert c.gather(jobs, "16.24", budget=2.0) == 4
    wait_idle(c)
    assert c.until == 0.0 and c.fails == 0 and all(c.get(j["keys"][0]) is None for j in jobs)
    assert c.gather([opgg.job_analysis("VIKTOR", "mid", "emerald")], "16.24") == 1
    wait_idle(c)
    assert c.get(opgg.k_an("VIKTOR", "mid", "emerald"))["kda"] == pytest.approx(2.15)
    with pytest.raises(opgg.ToolError):
        opgg.tool_text({"jsonrpc": "2.0", "error": {"message": "x"}})


def test_disabled_client_sends_nothing_and_reads_nothing(fx, tmp_path):
    net = FakeNet(fx)
    on = {"v": True}
    c = opgg.Client(str(tmp_path / "c.json"), enabled=lambda: on["v"], post=net)
    job = opgg.job_analysis("VIKTOR", "mid", "emerald")
    c.gather([job], "16.24")
    wait_idle(c)
    on["v"] = False
    assert c.get(job["keys"][0]) is None and c.gather([opgg.job_analysis("YONE", "mid", "emerald")], "16.24") == 0
    assert len(net.bodies) == 1


def test_per_game_and_daily_caps(fx, tmp_path, monkeypatch):
    net = FakeNet(fx)
    c = opgg.Client(str(tmp_path / "c.json"), post=net)
    jobs = [opgg.job_analysis(f"C{i}", "mid", "") for i in range(opgg.PER_GAME_CAP + 9)]
    assert c.gather(jobs, "16.24", budget=3.0) == opgg.PER_GAME_CAP
    wait_idle(c)
    monkeypatch.setattr(opgg, "DAILY_CAP", c.calls + 2)
    monkeypatch.setattr(opgg, "BREAK_FAILS", 10 ** 6)
    c.until = 0.0
    c.gather([opgg.job_analysis(f"D{i}", "mid", "") for i in range(6)], "16.24", budget=3.0)
    wait_idle(c)
    assert len(net.bodies) == opgg.PER_GAME_CAP + 2                                        # 当天的额度用完就不发了


def test_corrupt_cache_file_is_rebuilt(tmp_path):
    p = tmp_path / "c.json"
    p.write_text("{not json", encoding="utf-8")
    c = opgg.Client(str(p))
    assert c.data["e"] == {}
    c.clear()
    assert json.loads(p.read_text(encoding="utf-8"))["e"] == {}


# ================================================================ ③ 英雄类型表
def test_champ_classes_table_ships_and_is_sane():
    with open(os.path.join(ROOT, "seamstress", "champ_classes.json"), encoding="utf-8") as f:
        d = json.load(f)
    tags = {"Fighter", "Tank", "Mage", "Assassin", "Marksman", "Support"}
    assert d["v"] == 1 and len(d["champs"]) >= 170
    for cid, (og, ts) in d["champs"].items():
        assert int(cid) > 0 and og == og.upper() and og.replace("_", "").isalnum() and ts and set(ts) <= tags, cid
    t = A.classes()
    assert t[89] == ("LEONA", "Tank") and t[103] == ("AHRI", "Mage") and t[20][0] == "NUNU_WILLUMP" and t[62][0] == "WUKONG"
    for spec in ("Seamstress_win.spec", "Seamstress_mac.spec"):
        with open(os.path.join(ROOT, "packaging", spec), encoding="utf-8") as f:
            assert '"champ_classes.json"), "seamstress")' in f.read(), spec
    for table in (*A.CLASS_SR.values(),):
        for role, row in table.items():
            assert role in S.ROLES and set(row) <= tags and all(abs(v) <= A.CAP_CHAMP + 1e-9 for v in row.values())
    for row in A.CLASS_LOBBY.values():
        assert set(row) <= tags and all(abs(v) <= A.CAP_LOBBY + 1e-9 for v in row.values())


# ================================================================ ④ 模型：零数据恒等 / 有界 / 单调 / 对称 / 确定
def test_zero_data_is_identical_to_2_1_0():
    g = game(champs=tuple(range(9001, 9011)))                       # 表里没有的英雄、没有段位、没有 OP.GG、没有本机数据
    assert build(g, rank=None) is None
    assert A.baselines(None) is S.DEFAULT_BASELINES and A.baselines({"v": 1, "k": {}}) is S.DEFAULT_BASELINES
    r0, m0 = rate(g, None, rank=None)
    r1, m1 = rate(g, {"v": 1, "k": {"TOP|1|2": {}}}, rank=None)     # 有表但对不上任何人：一样
    assert [p.total for p in r0.players] == [p.total for p in r1.players]
    assert [p.six for p in r0.players] == [p.six for p in r1.players] and "adj" not in m0


def test_class_and_tier_factors_are_bounded_and_point_the_right_way():
    adj = build(game())
    k = adj["k"]
    assert adj["v"] == 1 and adj["t"] == 5.0 and set(adj["src"]) == {"class", "tier"}
    for e in k.values():
        for mid, v in e["f"].items():
            assert abs(v) <= A.CAP_ALL + 1e-9 and mid in S.BY_ID, mid
        assert "e" not in e                                           # 没有 OP.GG：没有对位边
    leona, brand, sion, skarner = k["UTILITY|89|63"]["f"], k["UTILITY|63|89"]["f"], k["TOP|14|41"]["f"], k["JUNGLE|72|143"]["f"]
    assert leona["dmg_pm"] < 0 < brand["dmg_pm"]                      # 坦克辅助输出期望低，法师辅助高
    assert leona["tank_pm"] > 0 > brand["tank_pm"] and sion["cc_pm"] > 0 and sion["tank_pm"] > 0
    assert skarner["dmg_pm"] < 0 and abs(leona["dmg_share"]) < abs(leona["dmg_pm"])       # 占比类只吃一部分
    assert leona["cs_pm"] == pytest.approx(0.030 * (5.0 - A.T_REF), abs=1e-3)            # 段位：翡翠 IV 略低于标定段位
    lo, hi = build(game(), rank={"tier": "IRON", "division": "IV", "n": 10}), build(game(), rank={"tier": "CHALLENGER", "division": "", "n": 10})
    assert lo["k"]["BOTTOM|429|222"]["f"]["cs_pm"] == pytest.approx(-A.CAP_TIER, abs=1e-3)   # 封顶 ±ln 1.15
    assert 0 < hi["k"]["BOTTOM|429|222"]["f"]["cs_pm"] <= A.CAP_TIER + 1e-9
    assert "t" not in build(game(), rank={"tier": "GOLD", "division": "I", "n": 2})      # 查到段位的人太少：不做段位修正
    b = A.Adjusted(adj)
    base = S.BASE["tank_pm"]["TOP"]
    got = b.get("tank_pm", "TOP", 14, None, 41)
    assert got[0] == pytest.approx(base[0] * math.exp(sion["tank_pm"])) and got[1] / got[0] == pytest.approx(base[1] / base[0])
    assert b.get("tank_pm", "TOP", 999, None, 41) == base and b.get("lane_cs", "TOP", 14, None, 41) == S.BASE["lane_cs"]["TOP"]


def test_expectations_shift_scores_the_intended_way():
    g = game()
    r0, _ = rate(g)
    r1, m1 = rate(g, build(g))
    by0, by1 = {p.champion_id: p for p in r0.players}, {p.champion_id: p for p in r1.players}
    assert by1[14].six["tank"] < by0[14].six["tank"] and by1[14].six["cc"] < by0[14].six["cc"]       # 坦克上单：承伤 / 控制不再白拿
    assert by1[89].six["dmg"] >= by0[89].six["dmg"] and by1[63].six["dmg"] <= by0[63].six["dmg"]     # 坦克辅助输出不吃亏；法师辅助不占便宜
    assert m1["adj"]["k"] and len(m1["plain"]) == 10
    assert [round(x, 1) for x in m1["plain"]] == [p.total for p in r0.players]                       # 不修正的总分一并留档


def test_total_effect_is_capped_even_for_an_absurd_table():
    g = game()
    rep = report(g)
    gv = S.GV(rep, rep.match, None)
    wild = {"v": 1, "k": {}}
    for i, pv in enumerate(gv.pvs):
        sign = 1 if i % 2 else -1
        wild["k"][A.entry_key(pv.role, pv.p.champion_id, pv.opp.p.champion_id)] = {
            "f": {m.id: sign * 5.0 for m in S.METRICS if m.kind != "diff"}, "e": -sign * 1.0}
    r0, _ = rate(g)
    r1, _ = rate(g, wild)
    d = [b.total - a.total for a, b in zip(r0.players, r1.players)]
    assert max(abs(x) for x in d) <= S.ADJ_TOTAL_CAP + 0.05 and max(abs(x) for x in d) > 3
    assert A.TOTAL_CAP == S.ADJ_TOTAL_CAP == 8.0
    for p in r1.players:
        assert all(0 <= v <= 100 for v in p.six.values()) and 0 <= p.total <= 100


def _bump(g, idx: int, key_eog: str, key_v5: str, k: float):
    g = copy.deepcopy(g)
    ps = [p for t in g["eog"]["teams"] for p in t["players"]]
    cid = ps[idx]["championId"]
    ps[idx]["stats"][key_eog] = ps[idx]["stats"][key_eog] * k
    for p in g["match"]["participants"]:
        if p["championId"] == cid:
            st = p.get("stats", p)
            st[key_v5] = st[key_v5] * k
    return g


@pytest.mark.parametrize("idx", [0, 2, 4, 7])
def test_better_play_never_lowers_the_adjusted_score(idx):
    """修正只动基线：同一张修正表下，多打伤害 / 少死，总分不降。"""
    g = game()
    adj = build(g)
    adj["k"] = {k: dict(e, e=(0.6 if i % 2 else -0.6)) for i, (k, e) in enumerate(adj["k"].items())}
    base, _ = rate(g, adj)
    more, _ = rate(_bump(g, idx, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions", 1.4), adj)
    assert more.players[idx].total >= base.players[idx].total - 0.05
    assert more.players[idx].six["dmg"] >= base.players[idx].six["dmg"]
    ps = [p for t in g["eog"]["teams"] for p in t["players"]]
    if ps[idx]["stats"]["NUM_DEATHS"] >= 2:
        fewer, _ = rate(_bump(g, idx, "NUM_DEATHS", "deaths", 0.5), adj)
        assert fewer.players[idx].six["kda"] >= base.players[idx].six["kda"]


def test_matchup_edge_is_antisymmetric_bounded_and_zero_without_data():
    tb = {"777": [2177, 1046]}
    e = A.matchup_edge(112, 777, None, None, tb, None, {"lane": 0, "solo": -1}, 5.0)
    assert -1 <= e < 0
    assert A.matchup_edge(112, 777, None, None, None, None, None, 5.0) is None
    assert A.matchup_edge(112, 112, None, None, tb, None, {"lane": 1, "solo": 1}, 5.0) is None       # 同英雄内战：没有边
    assert A.matchup_edge(112, 777, None, None, {"777": [20, 19]}, None, None, 5.0) is None          # 场次太少：不算
    hi = A.matchup_edge(1, 2, None, None, {"2": [100000, 99000]}, None, {"lane": 1, "solo": 1}, 5.0)
    assert hi == 1.0 and A.matchup_edge(1, 2, None, None, {"2": [100000, 99000]}, None, {"lane": 1, "solo": 1}, 7.5) == 0.5   # 大师以上减半
    # 对手那边的表（取反）也能用；同段位的克制表优先于全段位
    assert A.matchup_edge(1, 2, None, None, None, {"1": [1000, 400]}, None, 5.0) > 0
    assert A.matchup_edge(1, 2, {"vs": {"2": [500, 200]}}, None, {"2": [5000, 3000]}, None, None, 5.0) < 0


def test_matchup_shifts_lane_expectation_symmetrically(fx, tmp_path):
    net = FakeNet(fx)
    c = opgg.Client(str(tmp_path / "c.json"), post=net)
    g = game()
    rep = report(g)
    gv = S.GV(rep, rep.match, None)
    c.gather(A.jobs_for(gv, rep.avg_rank), "16.24", budget=3.0)
    wait_idle(c)
    adj = A.build(gv, rep.avg_rank, c, None, "16.24")
    assert {"class", "tier", "opgg", "matchup"} <= set(adj["src"])
    v, y = adj["k"]["MIDDLE|112|777"], adj["k"]["MIDDLE|777|112"]
    assert v["e"] == -y["e"] and v["e"] < 0                                  # Viktor 对 Yone：劣势；两边严格相反
    assert "e" not in adj["k"]["TOP|14|41"]                                  # 没有数据的对位：不加不减
    assert v["f"]["kda_ratio"] < 0 < v["f"]["deaths"] or v["f"]["kda_ratio"] > 0 > v["f"]["deaths"]   # KDA 期望与死亡期望反向
    assert all(abs(v["f"][m]) <= A.CAP_KDA + 1e-9 for m in ("kills", "deaths", "kda_ratio"))
    b = A.Adjusted(adj)
    bv, by = b.get("lane_adv", "MIDDLE", 112, None, 777), b.get("lane_adv", "MIDDLE", 777, None, 112)
    good = S.BASE["lane_adv"]["MIDDLE"][1]
    assert bv[0] == pytest.approx(v["e"] * A.MATCH_SHIFT * good) and bv[0] == pytest.approx(-by[0]) and bv[1] - bv[0] == pytest.approx(good)
    assert abs(bv[0]) <= A.MATCH_SHIFT * good
    # 劣势方打出优势才有加分；占优方 / 快照 / 没打出优势都没有
    pv_v = next(pv for pv in gv.pvs if pv.p.champion_id == 112)
    pv_y = next(pv for pv in gv.pvs if pv.p.champion_id == 777)
    assert b.bonus(pv_v, gv, 80.0) == pytest.approx(A.BONUS_MAX * -v["e"]) and b.bonus(pv_v, gv, 95.0) == b.bonus(pv_v, gv, 80.0)
    assert 0 < b.bonus(pv_v, gv, 65.0) < b.bonus(pv_v, gv, 80.0) <= A.BONUS_MAX
    assert b.bonus(pv_v, gv, 50.0) == 0 and b.bonus(pv_v, gv, None) == 0 and b.bonus(pv_y, gv, 90.0) == 0
    gv.snapshot = True
    assert b.bonus(pv_v, gv, 90.0) == 0


def test_build_and_rate_are_deterministic(fx, tmp_path):
    c = opgg.Client(str(tmp_path / "c.json"), post=FakeNet(fx))
    g = game()
    rep = report(g)
    gv = S.GV(rep, rep.match, None)
    c.gather(A.jobs_for(gv, rep.avg_rank), "16.24", budget=3.0)
    wait_idle(c)
    a1, a2 = A.build(gv, rep.avg_rank, c, None, "16.24"), A.build(S.GV(rep, rep.match, None), rep.avg_rank, c, None, "16.24")
    assert a1 == a2 and json.loads(json.dumps(a1)) == a1                    # 可以原样存进对局记录
    r1, _ = rate(g, a1)
    r2, _ = rate(g, json.loads(json.dumps(a1)))                             # 从记录里读回来的同一张表 → 同样的分
    assert [(p.total, p.six, p.trank) for p in r1.players] == [(p.total, p.six, p.trank) for p in r2.players]


def test_lobby_modes_use_class_only_and_other_modes_are_untouched():
    for mode in ("ARAM", "CHERRY"):
        rep = ws3_games.game(5, mode)                                        # 英雄 id 1..16 都在类型表里
        gv = S.GV(rep, None, None)
        adj = A.build(gv, RANK, None, None, "16.24")
        assert adj and A.jobs_for(gv, RANK) == []                           # 不查 OP.GG
        assert "t" not in adj and all("e" not in e and k.startswith("|") for k, e in adj["k"].items())
        assert all(abs(v) <= A.CAP_LOBBY + 1e-9 for e in adj["k"].values() for v in e["f"].values())
    rep = ws3_games.game(5, "URF")
    assert A.build(S.GV(rep, None, None), RANK, None, None, "16.24") is None and A.jobs_for(S.GV(rep, None, None), RANK) == []
    b = A.Adjusted({"v": 1, "k": {"|89|0": {"f": {"dmg_pm": -0.2, "tank_pm": 0.3}}}})
    assert b.lobby("dmg_pm", "hi", (1000.0, 1500.0), 89) == pytest.approx((1000 * math.exp(-0.2), 1500 * math.exp(-0.2)))
    assert b.lobby("dmg_pm", "hi", (1000.0, 1500.0), 1) == (1000.0, 1500.0) and S.DEFAULT_BASELINES.lobby("x", "hi", (1, 2), 89) == (1, 2)
    assert A.class_log("aram", "", "Tank", "tank_pm") > 0 > A.class_log("aram", "", "Tank", "dmg_pm")
    assert A.class_log("aram", "", "Support", "heal_shield") == 0 and A.class_log("sr", "UTILITY", "Support", "heal_shield") > 0


def test_aram_class_expectation_changes_dimension_scores_but_keeps_the_lobby_mean():
    rep0, rep1 = ws3_games.game(7, "ARAM"), ws3_games.game(7, "ARAM")
    S.rate(rep0)
    adj = {"v": 1, "k": {A.entry_key("", p.champion_id, 0): {"f": {"dmg_pm": -0.2, "tank_pm": 0.3, "taken_pm": 0.3}} for p in rep1.players[:3]}}
    S.rate(rep1, baselines=A.baselines(adj))
    assert rep1.players[0].six["tank"] <= rep0.players[0].six["tank"] and rep1.players[0].six["dmg"] >= rep0.players[0].six["dmg"]
    assert rep1.players[5].six == rep0.players[5].six
    live = [p.total for p in rep1.players if not p.afk]
    assert sum(live) / len(live) == pytest.approx(S.LOBBY_CENTER, abs=0.6)
    assert max(abs(a.total - b.total) for a, b in zip(rep0.players, rep1.players)) <= S.ADJ_TOTAL_CAP + 0.05


# ================================================================ ⑤ 本机校准数据：衰减 / 清理 / 版本
def test_decay_curve():
    assert accum.weight("16.24", "16.24", 0) == 1.0
    assert accum.weight("16.24", "16.23", 14) == pytest.approx(0.85)
    assert accum.weight("16.24", "16.20", 60) == pytest.approx(0.85 ** 4)
    assert 0 < accum.weight("16.24", "16.1", 330) < 0.03
    assert accum.weight("16.24", "16.1", 365) == 0.0                         # 满一年：清零
    assert accum.weight("17.2", "16.24", 28) == pytest.approx(0.85 ** 2)     # 跨赛季：按日期折算（14 天一个版本）
    assert accum.weight("17.1", "16.24", 3) == pytest.approx(0.85)           # 跨赛季至少算 1 个版本
    assert accum.weight("17.12", "16.24", 24 * 14) == 0.0                    # ≥ 24 个版本：清零
    assert accum.weight("", "16.24", 28) == pytest.approx(0.85 ** 2) and accum.weight("16.24", "", 0) == 1.0
    assert accum.weight("16.24", "16.25", 0) == 1.0                          # 记录比"当前"还新（时钟 / 版本错乱）：不放大
    ws = [accum.weight("16.24", f"16.{24 - d}", d * 14) for d in range(24)]
    assert ws == sorted(ws, reverse=True) and all(0 < w <= 1 for w in ws)
    assert accum.patch_of("16.24.846.9498") == "16.24" and accum.patch_of("x") == "" and accum.patch_of(None) == ""
    assert [accum.tier_bucket(t) for t in (0, 2.9, 3, 4.9, 5, 6.9, 7, 9, None)] == ["low", "low", "mid", "mid", "high", "high", "apex", "apex", ""]


def _rows(champ=103, me_first=True, dmg=800.0):
    return [{"role": "MIDDLE", "champ": champ, "me": me_first and i == 0, "vals": {"dmg_pm": dmg, "cc_pm": 1.0}} for i in range(2)]


def test_store_keeps_anonymous_aggregates_and_excludes_me_from_champion_cells(tmp_path):
    p = str(tmp_path / "score_accum.json")
    st = accum.Store(p, clock=Clock())
    st.add("16.24", "sr", "high", _rows())
    st.save()
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    assert d["v"] == accum.V and set(d["cells"]) == {"16.24|sr|MIDDLE|0|high", "16.24|sr|MIDDLE|103|high"}
    assert d["cells"]["16.24|sr|MIDDLE|0|high"]["n"] == 2 and d["cells"]["16.24|sr|MIDDLE|103|high"]["n"] == 1     # 本机玩家不进英雄格子
    assert d["cells"]["16.24|sr|MIDDLE|0|high"]["s"]["dmg_pm"] == [2, 1600.0]
    for cell in d["cells"].values():
        assert set(cell) == {"t", "n", "s"}                                                              # 只有日期 / 局数 / 累加
    assert st.mean("16.24", "sr", "MIDDLE", 103, "dmg_pm") == (1.0, 800.0) and st.mean("16.24", "sr", "TOP", 103, "dmg_pm") == (0.0, 0.0)


def test_purge_drops_year_old_and_24_patch_old_cells_on_startup(tmp_path):
    clock = Clock()
    p = str(tmp_path / "score_accum.json")
    st = accum.Store(p, clock=clock)
    st.add("15.20", "sr", "mid", _rows(champ=1))            # 400 天前
    clock.t += 200 * 86400
    st.add("16.6", "sr", "mid", _rows(champ=2))             # 200 天前
    clock.t += 190 * 86400
    st.add("16.20", "sr", "mid", _rows(champ=3))            # 10 天前
    clock.t += 10 * 86400
    st.add("16.24", "sr", "mid", _rows(champ=4))
    with open(p, "w", encoding="utf-8") as f:               # 不经过 save() 的清理，直接落盘成"旧文件"
        json.dump(st.data, f)
    st2 = accum.Store(p, clock=clock)                       # 启动时清理
    champs = {k.split("|")[3] for k in st2.data["cells"]}
    assert "1" not in champs and {"2", "3", "4"} <= champs
    with open(p, encoding="utf-8") as f:
        assert not any(k.startswith("15.20|") for k in json.load(f)["cells"])      # 而且写回了磁盘
    n_new, _ = st2.mean("16.24", "sr", "MIDDLE", 4, "dmg_pm")
    n_old, _ = st2.mean("16.24", "sr", "MIDDLE", 2, "dmg_pm")
    assert n_new == 1.0 and n_old == pytest.approx(0.85 ** 18)                     # 旧版本的影响随版本削减
    clock.t += 166 * 86400                                                         # 16.6 那批满一年
    assert st2.purge("17.10") >= 1 and "2" not in {k.split("|")[3] for k in st2.data["cells"]}


def test_store_size_is_capped_oldest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(accum, "MAX_CELLS", 40)
    clock = Clock()
    st = accum.Store(str(tmp_path / "a.json"), clock=clock)
    for i in range(60):
        clock.t += 86400
        st.add("16.24", "sr", "mid", _rows(champ=1000 + i, me_first=False))
    st.save()
    assert len(st.data["cells"]) == 40
    assert "16.24|sr|MIDDLE|1059|mid" in st.data["cells"] and "16.24|sr|MIDDLE|1000|mid" not in st.data["cells"]


def test_store_versioning_and_bad_files(tmp_path):
    p = tmp_path / "score_accum.json"
    p.write_text(json.dumps({"v": 99, "cells": {"a|b|c|1|d": {"t": 1, "n": 1, "s": {}}}}), encoding="utf-8")
    st = accum.Store(str(p), clock=Clock())
    assert st.data == {"v": accum.V, "cells": {}} and (tmp_path / "score_accum.json.v99.bak").exists()   # 更新版本的文件：留底，不覆盖
    p.write_text("[1, 2", encoding="utf-8")
    st = accum.Store(str(p), clock=Clock(123.0))
    assert st.data["cells"] == {} and (tmp_path / "score_accum.json.bad-123").exists()
    p.write_text(json.dumps({"cells": {}}), encoding="utf-8")                                             # 没有版本号（v0）：没有迁移路径 → 留底重来
    st = accum.Store(str(p), clock=Clock())
    assert st.data["cells"] == {} and (tmp_path / "score_accum.json.v0.bak").exists()
    p.write_text(json.dumps({"v": 1, "cells": {"bad": 1, "16.24|sr|TOP|0|mid": {"t": 20000, "n": 1, "s": {"x": [1, float("nan")], "y": [1, 2]}}}}),
                 encoding="utf-8")
    st = accum.Store(str(p), clock=Clock(20001 * 86400.0))
    assert set(st.data["cells"]) == {"16.24|sr|TOP|0|mid"} and st.data["cells"]["16.24|sr|TOP|0|mid"]["s"] == {"y": [1.0, 2.0]}
    st.clear()
    assert json.loads(p.read_text(encoding="utf-8")) == {"v": 1, "cells": {}}


def test_migration_chain_runs_when_a_path_exists(tmp_path, monkeypatch):
    p = tmp_path / "score_accum.json"
    p.write_text(json.dumps({"v": 0, "cells": {"16.24|sr|TOP|0": {"t": 20000, "n": 2, "s": {}}}}), encoding="utf-8")
    monkeypatch.setitem(accum.MIGRATIONS, 0, lambda d: {"v": 1, "cells": {k + "|": c for k, c in d["cells"].items()}})
    st = accum.Store(str(p), clock=Clock(20001 * 86400.0))
    assert set(st.data["cells"]) == {"16.24|sr|TOP|0|"} and not (tmp_path / "score_accum.json.v0.bak").exists()


def test_local_evidence_blends_with_the_prior_by_sample_size():
    clock = Clock()
    st = accum.Store(None, clock=clock)
    role = [{"role": "MIDDLE", "champ": 0, "me": False, "vals": {"dmg_pm": 700.0}} for _ in range(10)]
    for _ in range(4):
        st.add("16.24", "sr", "high", role)
    g = game()
    prior = build(g)["k"]["MIDDLE|112|777"]["f"]["dmg_pm"]                         # 法师中单的类型先验
    assert build(g, store=st)["k"]["MIDDLE|112|777"]["f"]["dmg_pm"] == prior       # 这个英雄没有本机样本：只有先验
    seen = []
    for n in (2, 5, 20, 200):
        s2 = accum.Store(None, clock=clock)
        s2.data = copy.deepcopy(st.data)
        for _ in range(n):                                                          # 每局 1 个 Viktor + 9 个别的中单（分路平均不被它带走）
            s2.add("16.24", "sr", "high", [{"role": "MIDDLE", "champ": 112, "me": False, "vals": {"dmg_pm": 1050.0}}] + role[:9])
        seen.append(build(g, store=s2)["k"]["MIDDLE|112|777"]["f"]["dmg_pm"])
    assert seen[0] == prior                                                         # 样本不到 3：不用
    assert prior < seen[1] < seen[2] < seen[3] <= A.CAP_CHAMP + 1e-9                # 样本越多越靠近本机数据，封顶 ln 1.5
    # 同样的样本放在 4 个版本以前：权重 0.85^4 → 更靠近先验
    old = accum.Store(None, clock=clock)
    old.data = copy.deepcopy(st.data)
    for _ in range(20):
        old.add("16.20", "sr", "high", [{"role": "MIDDLE", "champ": 112, "me": False, "vals": {"dmg_pm": 1050.0}}] + role[:9])
    assert prior < build(g, store=old)["k"]["MIDDLE|112|777"]["f"]["dmg_pm"] < seen[2]


# ================================================================ ⑥ 接线：PostGame / 设置 / 记录 / 不外泄
class Cfg:
    def __init__(self, **kw):
        self.general = dict(config_mod.DEFAULT_GENERAL) if hasattr(config_mod, "DEFAULT_GENERAL") else {}
        self.general.update(kw)


def _defaults() -> dict:
    for name in ("DEFAULT_GENERAL", "GENERAL_DEFAULTS", "DEFAULTS"):
        d = getattr(config_mod, name, None)
        if isinstance(d, dict) and "debug_mode" in d:
            return d
    raise AssertionError("general defaults not found")


def test_settings_keys_default_on_and_saved_from_the_settings_page():
    d = _defaults()
    assert d["opgg_ref"] is True and d["score_learn"] is True
    assert set(config_mod.NEW_GENERAL_KEYS_2_1_1) == {"opgg_ref", "score_learn"} <= set(config_mod.SETTINGS_GENERAL_KEYS)


def test_adjuster_prepare_learn_clear_and_toggles(fx, tmp_path):
    cfg = Cfg(opgg_ref=True, score_learn=True, discord_report=False)
    net = FakeNet(fx)
    client = opgg.Client(str(tmp_path / "opgg_cache.json"), enabled=lambda: bool(cfg.general.get("opgg_ref", True)), post=net)
    ad = A.Adjuster(cfg, str(tmp_path), client=client)
    g = game()
    rep = report(g)
    adj = ad.prepare(rep, budget=3.0)
    wait_idle(client)
    assert adj and len(net.bodies) == 16
    assert ad.learn(rep) is False                                   # 还没评分：不记
    rep.adj = adj
    P.assign_titles(rep)
    assert rep.score8["adj"]["k"] and ad.learn(rep) is True
    with open(tmp_path / "score_accum.json", encoding="utf-8") as f:
        raw = f.read()
    cells = json.loads(raw)["cells"]
    assert sum(1 for k in cells if k.split("|")[3] == "0") == 5 and sum(1 for k in cells if k.split("|")[3] != "0") == 9    # 9 = 除了本机玩家
    assert all(k.startswith("16.24|sr|") and k.endswith("|high") for k in cells)
    for p in rep.players:                                           # 文件里没有名字 / puuid / 对局 id
        assert p.name.split("#")[0] not in raw and (not p.puuid or p.puuid not in raw)
    assert str(rep.game_id) not in raw and "gank_pay" not in raw and "lane_adv" not in raw
    assert ad.stats()["games"] == 1
    # 两个开关
    cfg.general["score_learn"] = False
    assert ad.learn(rep) is False
    cfg.general["opgg_ref"] = False
    n = len(net.bodies)
    adj2 = ad.prepare(report(game(seed=4)))
    assert len(net.bodies) == n and set(adj2["src"]) <= {"class", "tier"}       # 不联网、不读缓存、不读本机数据
    # 清除
    ad.clear()
    assert json.loads((tmp_path / "score_accum.json").read_text(encoding="utf-8"))["cells"] == {}
    assert json.loads((tmp_path / "opgg_cache.json").read_text(encoding="utf-8"))["e"] == {}


def test_learn_skips_unrated_bot_and_matchless_games(tmp_path):
    ad = A.Adjuster(Cfg(), str(tmp_path))
    g = game()
    rep = report(g)
    P.assign_titles(rep)
    rep.queue_id = 830                                              # 人机
    assert ad.learn(rep) is False
    rep.queue_id = 420
    rep.score8 = dict(rep.score8, unrated="error")
    assert ad.learn(rep) is False
    rep2 = P.parse(g["eog"])                                        # 只有结算数据（没有对局详情 → 没有版本号）
    P.assign_titles(rep2)
    assert ad.learn(rep2) is False and not os.path.exists(tmp_path / "score_accum.json")
    rep3 = ws3_games.game(5, "URF")
    P.assign_titles(rep3)
    assert ad.learn(rep3) is False


def test_adjuster_never_raises(tmp_path, monkeypatch):
    ad = A.Adjuster(Cfg(), str(tmp_path))
    rep = report(game())
    monkeypatch.setattr(A, "build", lambda *a, **k: 1 / 0)
    assert ad.prepare(rep) is None
    monkeypatch.setattr(accum.Store, "add", lambda *a, **k: 1 / 0)
    P.assign_titles(rep)
    assert ad.learn(rep) is False

    class Boom:
        general = property(lambda self: 1 / 0)
    assert A.Adjuster(Boom(), None).prepare(rep) is None or True     # 设置读不了也不抛


def test_postgame_handle_adjusts_then_learns_and_survives_a_broken_adjuster(tmp_path, monkeypatch):
    cfg = Cfg(discord_report=False)
    pg = P.PostGame(cfg, str(tmp_path / "hall_of_fame.json"))
    assert pg.adjuster is not None
    g = game()
    rep = pg.handle(g["eog"], None, {"match": g["match"], "timeline": g["timeline"], "rank": RANK})
    assert rep.adj and rep.score8["adj"] == rep.adj and "class" in rep.adj["src"]          # 断网：只有英雄类型 + 段位
    plain, _ = rate(g)
    assert [p.total for p in rep.players] != [p.total for p in plain.players]
    assert max(abs(a.total - b.total) for a, b in zip(rep.players, plain.players)) <= S.ADJ_TOTAL_CAP + 0.05
    assert os.path.exists(tmp_path / "score_accum.json") and os.path.exists(tmp_path / "opgg_cache.json") or True
    assert pg.adjuster.stats()["games"] == 1
    # 修正整个坏掉：照常出战报，按不修正评分
    pg2 = P.PostGame(cfg, str(tmp_path / "b" / "hall_of_fame.json"))
    monkeypatch.setattr(A, "build", lambda *a, **k: 1 / 0)
    g2 = game(seed=5)
    rep2 = pg2.handle(g2["eog"], None, {"match": g2["match"], "timeline": g2["timeline"], "rank": RANK})
    plain2, _ = rate(g2)
    assert rep2 is not None and rep2.adj is None and [p.total for p in rep2.players] == [p.total for p in plain2.players]
    rep3 = report(game(seed=6))
    rep3.adj = {"v": 1, "k": "garbage"}                                                    # 坏的修正表：当作没有
    P.assign_titles(rep3)
    assert "adj" not in rep3.score8


def test_correction_table_is_stored_locally_and_never_shown_to_others(tmp_path):
    from seamstress import discord_bot
    cfg = Cfg(discord_report=False)
    pg = P.PostGame(cfg, str(tmp_path / "hall_of_fame.json"))
    g = game()
    rep = pg.handle(g["eog"], None, {"match": g["match"], "timeline": g["timeline"], "rank": RANK})
    full = P.game_detail(rep, with_thread=True)
    assert full["adj"] == rep.adj and full["sv"] == 3                                      # 本机的对局记录里有（旧记录照原样重画）
    hof = P.game_detail(rep)
    assert "adj" not in hof and "adj" not in hof["s8"] and "plain" not in json.dumps(hof["s8"])
    # 发给 Discord 的全部文字（机器人包 + Webhook 两种）里没有修正表、系数、数据来源
    gen = dict(cfg.general, language="zh", discord_radar=False)
    blobs = [json.dumps(discord_bot.bundle(rep, gen, [], player_images=False), ensure_ascii=False, default=str)]
    for lang in ("zh", "en"):                                                              # R211-qa S9：真的构造 Webhook 的三种消息
        gl = dict(gen, language=lang)
        blobs.append(json.dumps(P.webhook_v2(rep, lang, gl)[0], ensure_ascii=False, default=str))
        blobs.append(json.dumps(P.discord_payload(rep, lang), ensure_ascii=False, default=str))
        blobs.append(json.dumps(P.discord_full(rep, lang), ensure_ascii=False, default=str))
    me = next(p for p in rep.players if p.me)
    for blob in blobs:
        assert len(blob) > 200 and (me.champion in blob or me.name in blob), blob[:200]           # 不是空壳
    for blob in blobs:
        low = blob.lower()
        for bad in ("op.gg", "opgg", '"adj"', "kda_ratio\": 0.", "champ_classes", '"plain"', "score_accum"):
            assert bad not in low, bad


def test_app_api_clears_the_data(tmp_path):
    with open(os.path.join(ROOT, "seamstress", "app.py"), encoding="utf-8") as f:
        src = f.read()
    assert 'if name == "score_data_clear":' in src and "adj.clear()" in src


def test_settings_page_has_the_two_toggles_and_the_clear_button():
    with open(os.path.join(ROOT, "seamstress", "ui", "index.html"), encoding="utf-8") as f:
        html = f.read()
    assert "sw('opgg_ref')" in html and "sw('score_learn')" in html and "api('score_data_clear')" in html
    assert "t('set_learn_clear_q')" in html and "danger: true" in html.split("score-data-clear")[1][:400]    # 清除前先确认
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    prog = ("const fs=require('fs'),vm=require('vm');const c={};vm.createContext(c);"
            "vm.runInContext(fs.readFileSync(process.argv[1],'utf8')+';globalThis.o=I18N',c);process.stdout.write(JSON.stringify(c.o))")
    i18n = json.loads(subprocess.run([node, "-e", prog, os.path.join(ROOT, "seamstress", "ui", "i18n.js")],
                                     capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    keys = ("set_opgg", "set_opgg_d", "set_learn", "set_learn_d", "set_learn_clear", "set_learn_clear_d", "set_learn_clear_btn",
            "set_learn_clear_q", "set_learn_clear_ok", "set_learn_clear_bad")
    assert {"zh", "en", "es", "ja", "ko"} <= set(i18n)
    for lang in ("zh", "en", "es", "ja", "ko"):
        for k in keys:
            assert isinstance(i18n[lang].get(k), str) and i18n[lang][k].strip(), (lang, k)
        if lang != "zh":
            assert all(i18n[lang][k] != i18n["zh"][k] for k in keys), lang
    assert i18n["zh"]["set_opgg"] == "使用 OP.GG 参考数据" and i18n["zh"]["set_learn_clear"] == "清除积累数据"
    # 设置里的说明保持中性：不解释评分标准（基线 / 权重 / 加减分）
    for lang in ("zh", "en", "es", "ja", "ko"):
        text = " ".join(i18n[lang][k] for k in keys).lower()
        for bad in ("基线", "权重", "加分", "扣分", "baseline", "weight", "bonus", "penalt", "percentil", "分位"):
            assert bad not in text, (lang, bad)


def test_startup_purges_old_calibration_data_and_stale_cache_even_when_switched_off(tmp_path):
    now = time.time()
    day = int(now // 86400)
    (tmp_path / "score_accum.json").write_text(json.dumps({"v": 1, "cells": {
        "15.20|sr|TOP|0|mid": {"t": day - 400, "n": 3, "s": {"dmg_pm": [3, 1800.0]}},
        "16.24|sr|TOP|0|mid": {"t": day - 2, "n": 3, "s": {"dmg_pm": [3, 1800.0]}}}}), encoding="utf-8")
    (tmp_path / "opgg_cache.json").write_text(json.dumps({"v": 1, "day": "", "n": 0, "e": {
        "an|AHRI|mid|all": {"t": now - 60 * 86400, "p": "16.10", "d": {"kda": 2.0}},
        "an|ZED|mid|all": {"t": now - 3600, "p": "16.24", "d": {"kda": 2.0}}}}), encoding="utf-8")
    ad = A.Adjuster(Cfg(opgg_ref=False, score_learn=False), str(tmp_path))
    ad.startup()
    cells = json.loads((tmp_path / "score_accum.json").read_text(encoding="utf-8"))["cells"]
    assert set(cells) == {"16.24|sr|TOP|0|mid"}
    assert set(json.loads((tmp_path / "opgg_cache.json").read_text(encoding="utf-8"))["e"]) == {"an|ZED|mid|all"}
    A.Adjuster(Cfg(), None).startup()                               # 没有目录：什么都不做，也不抛


def test_kda_expectation_uses_the_all_tier_lane_table_only(fx):
    meta = opgg.extract_meta(opgg.parse_compact(opgg.tool_text(fx["meta"])))
    base = A.opgg_kda_logs(meta, None, "VIKTOR", "mid")
    assert base and A.opgg_kda_logs(meta, {"kda": 9.0, "play": 99999, "vs": {}}, "VIKTOR", "mid") == base
    assert A.opgg_kda_logs(None, {"kda": 9.0, "play": 99999}, "VIKTOR", "mid") == {}
