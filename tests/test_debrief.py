"""E.9b 组队战报后端（P8，debrief.py）：§9 ①–⑪ + gate P7 条件 3–6（thread 只在 debriefs.json、summary 与
存活估算、中转消息不带 puuid、名字是主体）。真实路径：eog（带 puuid）→ PostGame.handle → PartySync.settle_game →
HallOfFame.record → CoinHub.after_game → Debriefs.on_game。"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from debrief_env import PID, PU, Clock, Env, T0, peer                    # noqa: E402
from seamstress import app as app_mod, debrief as D, friends as F, postgame as P   # noqa: E402
from test_postgame import _arena_eog                                      # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(ROOT, "tests", "fixtures", "ui")
GID = 7302948811
BETS = {"me": {"dmg": 50}, "sona": {"dmg": 30}, "jinx": {"dmg": 100}}


def fx(name):
    with open(os.path.join(FX, name + ".json"), encoding="utf-8") as f:
        return json.load(f)["data"]


# 键名随数据变化的块（按轴 / 下标 / pid 做键）只比外层
DYNAMIC = {"first", "kp", "scores", "names", "obj", "labels", "fame", "sub", "subs", "gank", "gl", "dims", "trend", "players"}   # R210：sub 的键 = 本局读得到的维度
EXTRA = {"names"}                                   # gate P7 条件 6 新增的顶层查名表（gates/P8.md 偏离）


def same_keys(mine, want, path="data"):
    if mine is None or want is None:
        return
    extra = EXTRA if path == "data" else set()
    assert set(mine) - extra == set(want), (path, sorted((set(mine) - extra) ^ set(want)))
    for k, v in want.items():
        if k in DYNAMIC:
            continue
        if isinstance(v, dict) and isinstance(mine.get(k), dict):
            same_keys(mine[k], v, f"{path}.{k}")
        if isinstance(v, list) and v and isinstance(v[0], dict) and isinstance(mine.get(k), list) and mine[k]:
            same_keys(mine[k][0], v[0], f"{path}.{k}[0]")


def mate(v, name):
    return next(m for m in v["mates"] if m["name"] == name)


def played(tmp_path, *, msgs=("sona", "jinx"), bets=True, **kw):
    e = Env(tmp_path, **kw)
    e.p._on_bal({"from": PID["sona"], "bal": 1210, "today": 0, "day": e.coins.day()})
    e.p._on_bal({"from": PID["jinx"], "bal": 2310, "today": 0, "day": e.coins.day()})
    if bets:
        e.stake(GID, BETS, snap=kw.get("relay", "ok") == "ok")
    e.play()
    for n in msgs:
        e.msg(n, coin={"before": 1210 if n == "sona" else 2310, "after": 1180 if n == "sona" else 2386,
                       "delta": -30 if n == "sona" else 76, "fee": 0 if n == "sona" else 4},
              ach=[{"id": "kills_1000", "family": "kills", "zh": "千人斩", "en": "A Thousand Cuts", "rarity": "gold",
                    "kind": "personal", "hidden": False, "tier": 3, "tiers": 7}], ach_more=1,
              titles={"hidden": [], "party": ["comeback"]},
              fame={"before": {"id": "hf_shears", "state": "contested"},
                    "after": {"id": "hf_shears", "state": "lost", "hold": False}})
    return e


# ① 生成：six.first / mvp（含并列）、mates 顺序、名字、与 P0 夹具 full5 逐层同键
def test_1_build_six_first_mvp_and_fixture_keys(tmp_path):
    e = played(tmp_path)
    v = e.d.view(None)
    ps = D.flat(v["game"])
    six = v["six"]
    assert len(six["values"]) == len(ps) == 10 and six["axes"] == list(P.SIX)
    for j, k in enumerate(P.SIX):
        ones = [i for i, p in enumerate(ps) if p["ranks"][k] == 1]
        assert six["first"][k] == (ones[0] if len(ones) == 1 else ones)
    assert all(len(f) > 1 for f in six["first"].values() if isinstance(f, list))            # 并列 → 数组
    assert six["sv"] == 3 and len(six["total"]) == 10 and min(six["trank"]) == 1
    n_mine = len(v["game"]["teams"][0]["players"])
    # 裁定 2（gate P8 / P9 条件 1）：王冠 = 对局记录里的 MVP（game.players[].mvp），不再用 rank_sum 链
    assert six["mvp"] == next(i for i in range(n_mine) if ps[i]["mvp"])
    assert six["mvp_enemy"] == next(i for i in range(n_mine, 10) if ps[i]["mvp"])
    top = [max(r[j] for r in six["values"]) for j in range(6)]
    for r, nr in zip(six["values"], six["norm"]):
        for j in range(6):
            assert nr[j] == (0.0 if top[j] <= 0 else round(max(0.06, min(1.0, r[j] / 100.0)), 3))     # 半径 = 分数 / 100（D3）
    assert six["labels"]["zh"][six["axes"].index("map")] == "地图控制" and v["kp"] == {str(i): ps[i]["kp"] for i in range(n_mine)}
    same_keys(v, fx("debrief.full5"))
    # R211：评分期望修正表只在本机记录里（旧局照原样重画），不进界面数据
    assert "adj" not in v["game"] and any("adj" in r["game"] for r in e.d.data["games"].values())
    assert [m["name"] for m in v["mates"]] == ["me", "sona", "jinx", "malph"]                 # 我 → lobby 顺序
    assert [m["slot"] for m in v["mates"]] == [0, 1, 2, 3] and v["round"] == str(GID) and (v["index"], v["of"]) == (1, 1)


# ② thread：随战报进 debriefs.json（kill 数 == kill_tl、≤ 300），hall_of_fame.json / hof_game 没有（gate P7 条件 3）
def test_2_thread_only_in_debriefs_json(tmp_path):
    e = played(tmp_path)
    v = e.d.view(None)
    th = v["game"]["thread"]
    assert th and len(th) <= 300
    assert len([x for x in th if x[1] == "kill"]) == len(v["game"]["kill_tl"])
    assert {x[1] for x in th} >= {"kill", "fb", "multi", "drake", "baron", "tower", "ace"}
    hof_raw = (tmp_path / "hall_of_fame.json").read_text(encoding="utf-8")
    assert '"thread"' not in hof_raw
    assert "thread" not in e.pg.hof.game(GID)
    db = json.loads((tmp_path / "debriefs.json").read_text(encoding="utf-8"))
    assert len(db["games"][str(GID)]["game"]["thread"]) == len(th) <= 300
    assert all("thread" not in json.dumps(m) for m in e.sent())          # 中转消息里也没有


# ③ 降级矩阵：每行一个用例
def test_3_no_app(tmp_path):
    e = played(tmp_path)
    v = e.d.view(None)
    m = mate(v, "malph")                                  # 开黑但不在房间里
    assert (m["state"], m["source"], m["coin"], m["ach"]) == ("no_app", "none", None, [])
    assert m["summary"]["kda"] == "5/5/22" and m["summary"]["ach_n"] == 0
    same_keys(v, fx("debrief.no_app"))


def test_3_old(tmp_path):
    e = played(tmp_path, old_room=("malph",))
    v = e.d.view(None)
    assert mate(v, "malph")["state"] == "old" and mate(v, "malph")["summary"]
    same_keys(v, fx("debrief.old"))
    (tmp_path / "x").mkdir()
    e2 = played(tmp_path / "x", relay="old", msgs=())
    v2 = e2.d.view(None)
    assert {m["state"] for m in v2["mates"] if not m["me"]} == {"old"} and v2["board"] is None


def test_3_offline(tmp_path):
    e = played(tmp_path, relay="offline", msgs=())
    v = e.d.view(None)
    others = [m for m in v["mates"] if not m["me"]]
    assert {m["state"] for m in others} == {"offline"} and all(m["coin"] is None for m in others)
    assert all(m["summary"] and m["summary"]["kda"] for m in others)                    # 概要仍完整（gate P7 条件 6）
    assert v["board"] is None and v["missing"] == ["relay", "board"] and v["relay"] == {"connected": False, "proto": 0}
    assert all(mk["refund"] and mk["void"] for mk in v["bets"]["markets"])           # 没有锁定快照 → 全退
    same_keys(v, fx("debrief.offline"))
    assert not [m for m in e.sent() if m.get("type") == "debrief"]                     # 离线不发


def test_3_no_timeline(tmp_path):
    e = Env(tmp_path)
    e.play(timeline=False)
    v = e.d.view(None)
    assert v["game"]["thread"] is None and v["missing"] == ["timeline"]
    assert all(0 <= x <= 1 for x in v["kp"].values())                                   # 参团率条仍有（eog）
    same_keys(v, fx("debrief.no_timeline"))


def test_3_share_balance_hidden(tmp_path):
    e = Env(tmp_path)
    e.stake(GID, BETS)
    e.p._on_bal({"from": PID["sona"], "hidden": True})
    e.play()
    e.msg("sona", coin={"hidden": True, "delta": -30, "fee": 0})
    v = e.d.view(None)
    s = mate(v, "sona")
    assert s["coin"] == {"before": None, "after": None, "delta": -30, "fee": 0, "hidden": True}
    row = lambda side: next(r for r in v["board"][side] if r["pid"] == PID["sona"])     # noqa: E731
    assert row("before")["bal"] is None and row("after")["bal"] is None
    same_keys(v, fx("debrief.share_hidden"))
    # 我关了 share_balance：发出的消息只有 hidden / delta / fee
    (tmp_path / "me").mkdir()
    e2 = Env(tmp_path / "me", share=False)
    e2.play()
    msg = next(m for m in e2.sent() if m["type"] == "debrief")
    assert msg["coin"] == {"hidden": True, "delta": 0, "fee": 0}
    assert e2.d.view(None)["board"]["before"][0]["bal"] is None


def test_3_no_bets(tmp_path):
    e = played(tmp_path, bets=False)
    v = e.d.view(None)
    assert v["bets"] is None and v["duels"] is None and v["board"] is not None            # 币榜仍显示
    assert mate(v, "me")["coin"]["delta"] == 0 and mate(v, "me")["summary"]["net"] == 0
    same_keys(v, fx("debrief.no_bets"))


def test_3_arena_my_subteam(tmp_path):
    e = Env(tmp_path, room=())
    pid_a4 = F.pid("pu-a4")
    e.p.lobby = [{"pid": PID["me"], "name": "me"}, {"pid": pid_a4, "name": "a4"}]
    e.p.peers = [peer("me"), {"id": "x", "name": "a4", "pid": pid_a4, "proto": 2, "version": "2.0.2"}]
    eg = _arena_eog(False)
    eg["gameId"] = GID
    e.play(eog=eg, puuids=["pu-me", "pu-a4", "pu-a10"], timeline=False)
    v = e.d.view(None)
    assert [m["name"] for m in v["mates"]] == ["me", "a4"]                              # 只算我的小队
    assert len(v["game"]["teams"][0]["players"]) == 2 and set(v["kp"]) == {"0", "1"}
    assert v["six"]["mvp"] in (0, 1) and v["six"]["mvp_enemy"] == -1                  # 斗魂没有"敌方 MVP"（裁定 2）
    ax = v["six"]["axes"]
    assert v["six"]["labels"]["zh"][ax.index("survive")] == "存活" and "map" in v["six"]["na"]   # 斗魂没有地图控制
    same_keys(v, fx("debrief.arena"))


# ④ 等待：89 秒 waiting、91 秒 missing、之后收到 → ok 且 debrief_rev +1
def test_4_waiting_missing_then_late_ok(tmp_path):
    clk = Clock()
    e = Env(tmp_path, clock=clk)
    e.play()
    r0 = e.d.state_view()["debrief_rev"]
    assert mate(e.d.view(None), "sona")["state"] == "waiting"
    assert e.d.list_view()["items"][0]["ready"] is False
    same_keys(e.d.view(None), fx("debrief.waiting"))
    clk.t += 89
    assert e.d.state_view()["debrief_rev"] == r0 and mate(e.d.view(None), "sona")["state"] == "waiting"
    clk.t += 2
    r1 = e.d.state_view()["debrief_rev"]
    v = e.d.view(None)
    assert r1 == r0 + 1 and mate(v, "sona")["state"] == "missing" and e.d.list_view()["items"][0]["ready"]
    same_keys(v, fx("debrief.missing"))
    assert mate(v, "sona")["coin"]["before"] is None and mate(v, "sona")["summary"]
    e.msg("sona")
    r2 = e.d.state_view()["debrief_rev"]
    assert r2 == r1 + 1 and mate(e.d.view(None), "sona")["state"] == "ok"
    assert e.d.state_view()["debrief_rev"] == r2                       # 只加一次


def test_4_message_before_local_build_is_merged(tmp_path):
    """队友先结算：消息先到（party.debriefs 缓存），本机生成时直接是 ok。"""
    e = Env(tmp_path)
    e.msg("sona")
    e.play()
    assert mate(e.d.view(None), "sona")["state"] == "ok"


# ⑤ 消息 ≤ 6000：先删白银、再删黄金，计入 ach_more
def test_5_message_size_drops_silver_then_gold():
    rows = [{"id": f"a{i}", "family": "f", "zh": "长" * 500, "en": "L" * 500, "kind": "personal", "hidden": False,
             "tier": 1, "tiers": 1, "rarity": r} for i, r in enumerate(["prism"] * 2 + ["gold"] * 5 + ["silver"] * 7)]
    rows, more = D.cap_ach(rows)
    assert len(rows) == 12 and more == 2
    msg = {"round": "1", "ach": rows, "ach_more": more, "titles": {"hidden": [], "party": []}, "fame": None,
           "coin": {"before": 1, "after": 1, "delta": 0, "fee": 0}, "duo_seen": []}
    out = D.fit_msg(msg)
    assert D.js_len(D.dumps(dict(out, type="debrief"))) <= 6000
    kept = [a["rarity"] for a in out["ach"]]
    assert "silver" not in kept and kept.count("prism") == 2 and 0 < kept.count("gold") < 5
    assert out["ach_more"] == 2 + (12 - len(out["ach"]))
    small = D.fit_msg(dict(msg, ach=[dict(a, zh="x", en="x") for a in rows]))
    assert small["ach_more"] == 2 and len(small["ach"]) == 12


def test_5_sent_message_within_limit(tmp_path):
    e = played(tmp_path)
    msg = next(m for m in e.sent() if m["type"] == "debrief")
    assert D.js_len(json.dumps(msg, ensure_ascii=False, separators=(",", ":"))) <= 6000
    assert len(msg["ach"]) <= 12 and msg["ach_more"] >= 0


# ⑥ 只存今日、≤ 20 局、换日清空、原子写、坏 JSON 备份重建
def test_6_today_store_cap_roll_atomic_and_bad_json(tmp_path):
    clk = Clock()
    e = Env(tmp_path, clock=clk)
    for i in range(22):
        clk.t = T0 + i * 60
        e.play(gid=1000 + i)
    lst = e.d.list_view()["items"]
    assert len(lst) == 20 and lst[0]["round"] == "1021" and lst[-1]["round"] == "1002"     # 新到旧，最早 2 局丢掉
    assert not (tmp_path / "debriefs.json.tmp").exists()
    raw = json.loads((tmp_path / "debriefs.json").read_text(encoding="utf-8"))
    assert len(raw["games"]) == 20 and raw["day"] == "2026-12-04"
    with pytest.raises(D.DebriefError) as ei:
        e.d.view("1000")
    assert ei.value.code == "unknown"
    clk.t = T0 + 19 * 3600 + 60                          # 次日 07:01
    assert e.d.list_view() == {"day": "2026-12-05", "items": []}
    assert json.loads((tmp_path / "debriefs.json").read_text(encoding="utf-8"))["games"] == {}
    (tmp_path / "debriefs.json").write_text("{bad json", encoding="utf-8")
    d2 = D.Debriefs(str(tmp_path / "debriefs.json"), clock=clk)
    assert d2.data["games"] == {} and any(f.name.startswith("debriefs.json.bad-") for f in tmp_path.iterdir())


def test_6_atomic_write_keeps_old_file_on_error(tmp_path, monkeypatch):
    e = played(tmp_path)
    before = (tmp_path / "debriefs.json").read_text(encoding="utf-8")

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(D.os, "replace", boom)
    e.msg("sona")                                         # 保存失败：旧文件完好（先写 .tmp 再 replace）
    assert (tmp_path / "debriefs.json").read_text(encoding="utf-8") == before


# ⑦ 单排局 / 开黑 1 人不生成
def test_7_solo_not_generated(tmp_path):
    e = Env(tmp_path, party_names=("me",))
    e.play()
    assert e.d.list_view()["items"] == [] and not [m for m in e.sent() if m.get("type") == "debrief"]
    with pytest.raises(D.DebriefError):
        e.d.view(None)


# ⑧ 接口：none / unknown 走外壳；打开后 debrief_new 清空；state 字段
def test_8_api_envelope_and_read(tmp_path):
    e = Env(tmp_path)
    env = lambda name, a: app_mod.envelope(app_mod.debrief_api, e.d, name, a)    # noqa: E731
    assert env("debrief", {}) == {"ok": False, "error": "none"}
    assert env("debrief_list", {}) == {"ok": True, "data": {"day": "2026-12-04", "items": []}}
    e.play()
    st = e.d.state_view()
    assert st["debrief_new"] == str(GID) and st["debrief_rev"] >= 1
    same_keys(st, {k: fx("state.debrief_new")[k] for k in ("debrief_rev", "debrief_new")})
    assert e.d.list_view()["items"][0]["unread"] is True
    assert env("debrief", {"round": "999"}) == {"ok": False, "error": "unknown"}
    assert e.d.state_view()["debrief_new"] == str(GID)                  # 打开别的（失败）不算已读
    out = env("debrief", {"round": str(GID)})
    assert out["ok"] and out["data"]["round"] == str(GID)
    assert e.d.state_view()["debrief_new"] == "" and e.d.list_view()["items"][0]["unread"] is False
    same_keys(e.d.list_view(), fx("debrief_list.one"))
    assert "debrief" in app_mod.DEBRIEF_APIS and "debrief_list" in app_mod.DEBRIEF_APIS


# R210：debrief_chart（排名图 / 全场排名图 / 评分曲线）走同一个外壳；旧记录 / 没有时间线 → png None
def test_r210_debrief_chart_api(tmp_path):
    e = Env(tmp_path)
    env = lambda name, a: app_mod.envelope(app_mod.debrief_api, e.d, name, a)    # noqa: E731
    e.play()
    rnd = str(GID)
    for kind in ("rank", "rank_all"):
        out = env("debrief_chart", {"round": rnd, "kind": kind, "lang": "zh"})
        assert out["ok"] and out["data"]["png"].startswith("data:image/png;base64,iVBORw0KGgo")
        same_keys(out["data"], fx("debrief_chart.png"))
    assert env("debrief_chart", {"round": rnd, "kind": "curve"}) == {"ok": True, "data": fx("debrief_chart.none")}   # 没有时间线
    assert env("debrief_chart", {"round": "999", "kind": "rank"}) == {"ok": False, "error": "unknown"}
    assert env("debrief_chart", {"round": rnd, "kind": "nope"}) == {"ok": False, "error": "unknown"}
    assert "debrief_chart" in app_mod.DEBRIEF_APIS
    # 2.0.3 的旧记录（sv 2）→ 不画
    g = e.d.data["games"][rnd]["game"]
    g["sv"] = 2
    e.d._charts.clear()
    assert env("debrief_chart", {"round": rnd, "kind": "rank"})["data"]["png"] is None


# ⑨ 消息字段白名单：不含 puuid / 欠款 / 路径；带 puuid 的 eog 走真实发送路径，消息确实发出（gate P7 条件 5）
def test_9_message_whitelist_no_puuid_no_debt_actually_sent(tmp_path):
    e = played(tmp_path, msgs=())
    sent = [m for m in e.sent() if m.get("type") == "debrief"]
    assert len(sent) == 1, "debrief 必须发出（不是被 _send 的 puuid 守卫拒掉）"
    msg = sent[0]
    assert set(msg) == set(D.MSG_KEYS) | {"type"}
    assert all(set(a) == set(D.ACH_KEYS) for a in msg["ach"])
    assert set(msg["coin"]) == set(D.COIN_KEYS) and set(msg["titles"]) == {"hidden", "party"}
    raw = json.dumps(msg, ensure_ascii=False)
    assert "pu-" not in raw and '"key"' not in raw and "players" not in raw
    assert not any(w in raw for w in ("debt", "loan", "owe", str(tmp_path), "app_dir"))
    assert msg["round"] == str(GID) and msg["duo_seen"] == sorted([PID["sona"], PID["jinx"]])
    assert e.p._puuid and e.p._puuids >= {PU["sona"], PU["jinx"]}               # 守卫仍在（P6 条件 4）
    # 收到的消息也只留白名单字段
    e.msg("sona", key=PU["sona"], debt=500, path="/home/x", players=[{"key": PU["sona"]}])
    got = json.loads((tmp_path / "debriefs.json").read_text(encoding="utf-8"))["games"][str(GID)]["msgs"][PID["sona"]]
    assert set(got) == set(D.MSG_KEYS) and "pu-" not in json.dumps(got)


# ⑩ 双人统计 before / after 与 friends.json 的实际变化一致
def test_10_duo_before_after_matches_friends(tmp_path):
    e = Env(tmp_path)
    e.play(gid=1)
    f1 = e.friends.get(PID["sona"])["duo"]
    e.play(gid=2, win=False)
    f2 = e.friends.get(PID["sona"])["duo"]
    d = mate(e.d.view("2"), "sona")["duo"]
    assert (d["before"]["games"], d["before"]["wins"], d["before"]["streak"]) == (f1["games"], f1["wins"], f1["cur_streak"])
    assert (d["after"]["games"], d["after"]["wins"], d["after"]["streak"]) == (f2["games"], f2["wins"], f2["cur_streak"])
    assert d["after"]["games"] == d["before"]["games"] + 1 and d["after"]["streak"] == -1
    assert d["after"]["wr"] == round(f2["wins"] / f2["games"], 3)
    assert mate(e.d.view("2"), "me")["duo"] is None and mate(e.d.view("2"), "malph")["duo"] is None   # 不是好友


# ⑪ summary 与 six.est：客户端没给 TOTAL_TIME_SPENT_DEAD → 估算，存活不再全员并列
def test_11_summary_and_survival_estimate(tmp_path):
    e = played(tmp_path)
    (tmp_path / "aram").mkdir()
    e2 = Env(tmp_path / "aram")
    e2.play(mode="ARAM")
    v = e2.d.view(None)
    ps = D.flat(v["game"])
    me_i = next(i for i, p in enumerate(ps) if p["me"])
    assert v["six"]["est"] == [i for i, p in enumerate(ps) if p["dead_est"]] and me_i not in v["six"]["est"]
    assert len(v["six"]["est"]) == 9
    j = v["six"]["axes"].index("survive")
    alive = [r[j] for r in v["six"]["values"]]
    assert len(set(alive)) > 1 and v["six"]["labels"]["zh"][j] == "存活"            # 不再全员并列
    for m in v["mates"]:
        p = ps[m["idx"]]
        s = m["summary"]
        assert set(s) == {"kda", "kp", "rank_sum", "alive", "alive_est", "net", "ach_n", "title_n"}
        assert s["kda"] == f"{p['k']}/{p['d']}/{p['a']}" and s["kp"] == p["kp"]
        assert s["rank_sum"] == sum(p["ranks"].values()) and s["alive"] == v["game"]["len"] - p["dead"]
        assert s["alive_est"] == p["dead_est"]
        # WS3 / R210：存活轴是**评分**（0–100），存活秒数只在概要块里；它的"存活时间占比"子指标与概要块同一来源
        sub = dict((r[0], r[1]) for r in p["sub"]["survive"])
        assert abs(sub["alive"] - s["alive"] / v["game"]["len"]) < 0.01
    me = mate(v, "me")
    assert me["summary"]["ach_n"] == len(me["ach"]) + me["ach_more"]
    assert me["summary"]["title_n"] == len(me["titles"]["hidden"]) + len(me["titles"]["party"])
    ok = mate(e.d.view(None), "sona")
    assert (ok["summary"]["ach_n"], ok["summary"]["title_n"], ok["summary"]["net"]) == (2, 1, -30)


# gate P7 条件 6：名字是主体——每个提到玩家的结构都能拿到名字，英雄名是单独字段
def test_names_everywhere_champion_separate(tmp_path):
    e = played(tmp_path)
    v = e.d.view(None)
    ps = D.flat(v["game"])
    for m in v["mates"]:
        assert m["name"] == ps[m["idx"]]["name"] and ps[m["idx"]]["champion"] not in m["name"]
    for side in ("before", "after"):
        assert all(r["name"] for r in v["board"][side])
    for mk in v["bets"]["markets"]:
        assert all(ln["name"] for ln in mk["lines"])
        assert all(a in v["names"] and b in v["names"] for a, b, _n in mk["pairs"])
    assert all(p["name"] and "champion" in p for p in ps)


# 币榜 before = 下注前最后一条 bal（m13）；after = 队友战报的 coin.after
def test_board_before_is_pre_bet_bal(tmp_path):
    e = Env(tmp_path, bal=1290)
    e.p._on_bal({"from": PID["sona"], "bal": 1210, "today": 0, "day": e.coins.day()})
    e.stake(GID, BETS)
    e.p._on_bal({"from": PID["sona"], "bal": 1180, "today": -30, "day": e.coins.day()})   # 下注后的 bal 不算
    e.play()
    e.msg("sona", coin={"before": 1210, "after": 1150, "delta": -30, "fee": 0})
    b = e.d.view(None)["board"]
    row = lambda side, n: next(r for r in b[side] if r["pid"] == PID[n])     # noqa: E731
    assert row("before", "sona")["bal"] == 1210 and row("after", "sona")["bal"] == 1150
    assert row("before", "me")["bal"] == 1290 and row("after", "me")["bal"] == e.coins.balance
    assert mate(e.d.view(None), "me")["coin"]["before"] == 1290
    assert b["fees"] == sum(ln["fee"] for mk in e.d.view(None)["bets"]["markets"] for ln in mk["lines"])
    assert [r["rank"] for r in b["before"]] == list(range(1, len(b["before"]) + 1))


def test_app_wiring_state_and_on_recorded(tmp_path, monkeypatch):
    """App：state 带 debrief_rev / debrief_new；on_recorded 先发币再生成战报；party.on_debrief 接到 Debriefs。"""
    src = open(app_mod.__file__, encoding="utf-8").read()
    assert "**self._debrief_state()" in src and "self.party.on_debrief = self.debrief.on_msg" in src
    assert "self.postgame.on_recorded = self._on_recorded" in src
    calls = []
    fake = type("A", (), {})()
    fake.coinhub = type("H", (), {"after_game": lambda self, rep: calls.append("coins")})()
    fake.debrief = type("Dd", (), {"on_game": lambda self, rep: calls.append("debrief")})()
    app_mod.App._on_recorded(fake, object())
    assert calls == ["coins", "debrief"]
    fake.debrief = Env(tmp_path).d
    assert app_mod.App._debrief_state(fake) == {"debrief_rev": 0, "debrief_new": ""}


# gate P7 条件 8：Discord 币段落的作废原因与 bets.settle 同一来源（bets.void_reason）
@pytest.mark.parametrize("case", ["aram", "arena_split", "early", "first_zero", "normal"])
def test_void_reason_same_source_as_settle(case):
    from seamstress import bets as B
    from test_postgame import eog
    mode = {"aram": "ARAM", "arena_split": "CHERRY"}.get(case, "CLASSIC")
    if case == "arena_split":
        e = _arena_eog(True)                                          # 两大队 + playerSubteamId
        party = {"puuids": ["pu-me", "pu-a0"]}                       # a0 在另一个小队
    else:
        e = eog(game_id=5, mode=mode)
        party = {"puuids": ["pu-me", "pu-sona", "pu-jinx"]}
        if case == "first_zero":
            for p in e["teams"][0]["players"]:
                p["stats"]["TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"] = 0
        if case == "early":
            e["teams"][0]["players"][0]["stats"]["GAME_ENDED_IN_EARLY_SURRENDER"] = 1
    rep = P.parse(e)
    P.mark_party(rep, party)
    P.assign_titles(rep)
    pids = [B.default_pid_of(p) for p in rep.players if p.party]
    snap = {"round": "5", "locked": True, "bets": {x: {"name": "n", "dmg": 10 + i, "tank": 10, "both": 5}
                                                   for i, x in enumerate(pids)}}
    res = B.settle(snap, rep)
    by = {m["id"]: m for m in res["markets"]}
    for m in B.MARKETS:
        why = B.void_reason(rep, m)
        if m not in by:
            continue
        assert by[m]["void"] == (why != ""), (case, m, why)
    want = {"aram": "", "arena_split": "whole", "early": "whole", "first_zero": "zero", "normal": ""}[case]
    assert B.void_reason(rep, "dmg") == want
    rep.bets = res
    lines = P._coin_lines(rep, "zh", {})
    tx = P.DTEXT["zh"]
    for (first, _d), m in zip(lines, B.MARKETS):
        if by.get(m, {}).get("void"):
            assert first.endswith(tx["void0"] if B.void_reason(rep, m) == "zero" else tx["void_all"])


# ---------------------------------------------------------------- gate P8 → P9 条件 1–3
def _capture(e):
    reps = []
    orig = e.pg.on_recorded

    def hook(rep):
        reps.append(rep)
        orig(rep)
    e.pg.on_recorded = hook
    return reps


def test_p9_crown_is_record_mvp_everywhere(tmp_path, monkeypatch):
    """P9 条件 1：真实夹具里 rank_sum 链与记录 MVP 选出的人不同；#25 six.mvp、game_detail mvp:true、
    雷达王冠、Discord 👑 是同一个人；敌方 MVP 是对方记录里的 MVP。"""
    from seamstress import radar
    e = Env(tmp_path)
    reps = _capture(e)
    e.play()
    rep = reps[0]
    v = e.d.view(None)
    ps = D.flat(v["game"])
    n_mine = len(v["game"]["teams"][0]["players"])
    mvp = v["six"]["mvp"]
    assert ps[mvp]["mvp"] is True and [i for i in range(n_mine) if ps[i]["mvp"]] == [mvp]
    # R210：记录 MVP = 我方八维总分最高（不再是 rank_sum 链）
    assert mvp == max(range(n_mine), key=lambda i: ps[i]["tot"]) and ps[mvp]["trk"] <= min(ps[i]["trk"] for i in range(n_mine))
    assert ps[v["six"]["mvp_enemy"]]["mvp"] and v["six"]["mvp_enemy"] >= n_mine
    assert not hasattr(D, "_mvp")
    name = ps[mvp]["name"]
    # 雷达：画王冠的面板 = 记录 MVP
    crowned, cur = [], {}
    real_panel, real_crown = radar._panel, radar._crown

    def panel(img, d, fonts, rep_, p, *a):
        cur["p"] = p
        return real_panel(img, d, fonts, rep_, p, *a)

    def crown(*a):
        crowned.append(cur["p"].name)
        return real_crown(*a)
    monkeypatch.setattr(radar, "_panel", panel)
    monkeypatch.setattr(radar, "_crown", crown)
    assert radar.render(rep, [p for p in rep.mine][:5], "zh")
    assert crowned == [name]
    # Discord：带 👑 的名字标题 = 记录 MVP
    def strings(o):
        if isinstance(o, str):
            yield o
        elif isinstance(o, dict):
            for x in o.values():
                yield from strings(x)
        elif isinstance(o, list):
            for x in o:
                yield from strings(x)
    lines = [ln for s_ in strings(P.discord_full(rep, "zh")) for ln in s_.split("\n")]
    heads = [ln for ln in lines if ln.startswith("### ") and "👑" in ln]
    assert len(heads) == 1 and heads[0].startswith("### " + name)
    # R210 rework：排名图 / 默认消息的第 1 行 = 记录 MVP（同一个顺序）
    assert P.squad(rep)[0].name == name and P.discord_payload(rep, "zh")["embeds"][0]["description"].split("\n")[1].startswith(f"`1` **{name}**")


def test_p9_no_app_narrowed_by_friends_ver(tmp_path):
    """P9 条件 2：不在房间、但 friends.json 有 ver（装过、只是掉线）→ 先 waiting 再 missing；从没装过 → no_app。"""
    clk = Clock()
    e = Env(tmp_path, clock=clk, party_names=("me", "sona", "jinx", "malph", "garen"))
    e.friends.data["friends"][PID["malph"]] = dict(F._new_friend(), name="malph", ver="2.0.2")
    e.friends.data["friends"][PID["garen"]] = dict(F._new_friend(), name="garen", ver="")
    e.play()
    v = e.d.view(None)
    assert {m["name"] for m in v["mates"]} >= {"malph", "garen"}
    assert mate(v, "malph")["state"] == "waiting" and mate(v, "garen")["state"] == "no_app"
    clk.t += 91
    v = e.d.view(None)
    assert mate(v, "malph")["state"] == "missing" and mate(v, "garen")["state"] == "no_app"
    e.msg("malph")
    assert mate(e.d.view(None), "malph")["state"] == "ok"


def test_p9_no_app_rule_unchanged_when_relay_old_or_offline(tmp_path):
    for relay, want in (("old", "old"), ("offline", "offline")):
        (tmp_path / relay).mkdir()
        e = Env(tmp_path / relay, relay=relay)
        e.friends.data["friends"][PID["malph"]] = dict(F._new_friend(), name="malph", ver="2.0.2")
        e.play()
        assert mate(e.d.view(None), "malph")["state"] == want


def test_p9_message_caps_symmetric():
    """P9 条件 3：30 个称号 + 12 个棱彩成就 → ≤ 6000，发出的 == 对方 clean_msg 之后的。"""
    rows = [{"id": f"p{i}", "family": "f", "zh": "长" * 80, "en": "L" * 80, "kind": "personal", "hidden": False,
             "tier": 1, "tiers": 1, "rarity": "prism"} for i in range(12)]
    titles = {"hidden": [f"h{i:02d}" + "x" * 30 for i in range(30)], "party": [f"t{i:02d}" + "y" * 30 for i in range(30)]}
    coin = {"before": 100, "after": 120, "delta": 20, "fee": 1}
    fame = {"before": {"id": "hf_shears", "state": "active"}, "after": {"id": "hf_shears", "state": "active", "hold": True}}
    out = D.make_msg("42", rows, 3, titles, fame, coin, ["a", "b"])
    assert D.js_len(D.dumps(dict(out, type="debrief"))) <= 6000
    assert len(out["titles"]["hidden"]) <= 20 and len(out["titles"]["party"]) <= 20
    assert out["ach_more"] == 3 + (12 - len(out["ach"]))
    assert D.clean_msg(dict(out, type="debrief", **{"from": "x"})) == out
    # fit_msg 删光成就后仍超长 → 再从末尾删称号（先组队）
    big = D.fit_msg({"round": "1", "ach": [], "ach_more": 0, "titles": {"hidden": ["h" * 40] * 20, "party": ["p" * 40] * 20},
                     "fame": None, "coin": coin, "duo_seen": []}, limit=900)
    assert D.js_len(D.dumps(dict(big, type="debrief"))) <= 900
    assert not big["titles"]["party"] and 0 < len(big["titles"]["hidden"]) < 20
