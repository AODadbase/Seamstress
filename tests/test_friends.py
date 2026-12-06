"""E.1 / E.2 / E.5：pid、friends.json、组排统计与亲和度、位置回退、资料缓存。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hashlib
import json
import time

from seamstress import friends, postgame
from test_postgame import eog  # noqa: E402

PEERS = {friends.pid("pu-sona"), friends.pid("pu-jinx")}


def test_pid_formula_stable_and_hides_puuid():
    puuid = "4f1c9a2e-77aa-4c1b-9d00-123456789abc"
    p = friends.pid(puuid)
    assert p == hashlib.sha256(("seamstress-pid:" + puuid).encode()).hexdigest()[:16]
    assert p == friends.pid(puuid) and len(p) == 16 and puuid not in p
    assert friends.pid("") == "" and friends.pid(None) == ""
    assert friends.pid("a") != friends.pid("b")


def test_js_len_counts_utf16():
    assert friends.js_len("abc") == 3 and friends.js_len("缝纫") == 2 and friends.js_len("🧵") == 2


def test_affinity_formula():
    # E.5 例：86 局、组排胜率比总胜率高 10 个百分点 → 56.6 + 30 = 87（例子里的 62% / 52% 是取整后的写法）
    total, parts = friends.affinity(86, 53, 53 / 86 - 0.10)
    assert total == 87 and parts == {"games": 57, "synergy": 30}
    assert friends.affinity(0, 0, 0.5) == (20, {"games": 0, "synergy": 20})
    assert friends.affinity(4, 4, 0.1)[1]["synergy"] == 20            # games < 5：默契分固定 20
    assert friends.affinity(30, 0, 0.9)[1]["synergy"] == 0            # clamp 下限
    assert friends.affinity(1000, 1000, 0.0) == (100, {"games": 60, "synergy": 40})   # clamp 上限，封顶 100


def test_affinity_parts_sum_to_total():
    # Amendment 7 / gate P1 条件 1：总分 = 两个取整后的部分之和；5–200 局 × 全部胜场
    assert friends.affinity(7, 4, 0.5) == (39, {"games": 12, "synergy": 27})     # 旧实现给 40，部分和是 39
    for g in range(5, 201):
        for w in range(g + 1):
            for wr_me in (0.0, 0.37, 0.5, 0.61, 1.0):
                total, parts = friends.affinity(g, w, wr_me)
                assert parts["games"] + parts["synergy"] == total and 0 <= total <= 100


def test_reads_are_safe_during_concurrent_writes(tmp_path):
    # gate P1 条件 4：读接口在锁内拷贝；并发写的同时读不能抛异常
    import threading
    fr = friends.Friends(str(tmp_path / "friends.json"))
    fr._save = lambda: None                     # 只测内存并发，不测磁盘
    errors, stop = [], threading.Event()

    def writer():
        i = 0
        try:
            while not stop.is_set():
                i += 1
                with fr.lock:                  # 字典大小保持在 ~40 以内，反复增删
                    fr.data["friends"][f"p{i % 40:015d}"] = friends._new_friend()
                    fr.data["friends"].pop(f"p{(i + 20) % 40:015d}", None)
                time.sleep(0)
        except Exception as e:                 # pragma: no cover
            errors.append(e)

    def reader():
        try:
            for _ in range(200):
                fr.list_view()
                fr.profile_view("p000000000000001")
                fr.get("p000000000000002")
        except Exception as e:
            errors.append(e)

    w = threading.Thread(target=writer)
    rs = [threading.Thread(target=reader) for _ in range(3)]
    w.start()
    for r in rs:
        r.start()
    for r in rs:
        r.join()
    stop.set()
    w.join()
    assert errors == []


def _game(gid, win=True, mode="CLASSIC", party=("pu-sona", "pu-jinx"), pos=True):
    e = eog(game_id=gid, win=win, mode=mode)
    if pos:
        for p, r in zip(e["teams"][0]["players"], ("MIDDLE", "UTILITY", "TOP", "BOTTOM", "JUNGLE")):
            p["teamPosition"] = r
    rep = postgame.parse(e)
    postgame.mark_party(rep, {"puuids": list(party)})
    postgame.assign_titles(rep)
    rep.party_titles = ["comeback"]
    return rep


def test_record_game_updates_duo(tmp_path):
    fr = friends.Friends(str(tmp_path / "friends.json"))
    t0 = time.mktime((2026, 12, 4, 12, 0, 0, 0, 0, -1))
    done = fr.record_game(_game(1), PEERS, wr_me=0.5, t=t0, ver={friends.pid("pu-sona"): "2.0.2"})
    assert set(done) == PEERS
    fr.record_game(_game(2, win=False), PEERS, t=t0 + 3600)
    fr.record_game(_game(3, mode="ARAM", pos=False), PEERS, t=t0 + 86400)
    s = fr.get(friends.pid("pu-sona"))
    d = s["duo"]
    assert (s["name"], s["tag"], s["ver"]) == ("sona", "CN1", "2.0.2")
    assert d["games"] == 3 and d["wins"] == 2 and d["days"] == ["2026-12-04", "2026-12-05"]
    assert d["roles_me"] == {"MIDDLE": 2} and d["roles_them"] == {"UTILITY": 2} and d["pairs"] == {"MIDDLE+UTILITY": 2}
    assert d["modes"] == {"CLASSIC": 2, "ARAM": 1} and d["ptitles"] == ["comeback"]
    assert [r["game"] for r in d["recent"]] == [3, 2, 1] and d["recent"][0]["them"]["champion"]
    assert s["first_t"] == int(t0) and s["last_t"] == int(t0 + 86400)
    # 重启后还在；文件里没有 puuid
    raw = (tmp_path / "friends.json").read_text(encoding="utf-8")
    assert "pu-sona" not in raw and "pu-me" not in raw
    fr2 = friends.Friends(str(tmp_path / "friends.json"))
    assert fr2.data["me"] == friends.pid("pu-me") and fr2.get(friends.pid("pu-jinx"))["duo"]["games"] == 3


def test_only_party_mates_seen_in_room_become_friends(tmp_path):
    fr = friends.Friends(str(tmp_path / "f.json"))
    # malph 在房间 peers 里但不是开黑成员；garen 是开黑成员但没装 Seamstress（不在 peers）；敌方永远不算
    peers = PEERS | {friends.pid("pu-malph"), friends.pid("pu-e0")}
    done = fr.record_game(_game(1, party=("pu-sona", "pu-garen")), peers)
    assert done == [friends.pid("pu-sona")]
    assert fr.record_game(_game(2, party=()), PEERS) == []                 # 单排：没人是开黑成员


def test_streaks(tmp_path):
    fr = friends.Friends(str(tmp_path / "f.json"))
    for i, w in enumerate([True, True, True, False, False, True]):
        fr.record_game(_game(i, win=w), PEERS)
    d = fr.get(friends.pid("pu-sona"))["duo"]
    assert (d["cur_streak"], d["best_streak"], d["worst_streak"]) == (1, 3, 2)


def test_recent_and_days_caps(tmp_path):
    fr = friends.Friends(str(tmp_path / "f.json"))
    t0 = time.mktime((2025, 1, 1, 12, 0, 0, 0, 0, -1))
    for i in range(25):
        fr.record_game(_game(i), PEERS, t=t0 + i * 86400)
    d = fr.get(friends.pid("pu-sona"))["duo"]
    assert len(d["recent"]) == 20 and d["recent"][0]["game"] == 24 and len(d["days"]) == 25
    d2 = fr.data["friends"][friends.pid("pu-sona")]["duo"]
    d2["days"] = [f"d{i}" for i in range(400)]
    fr.record_game(_game(99), PEERS, t=t0 + 99 * 86400)
    assert len(fr.data["friends"][friends.pid("pu-sona")]["duo"]["days"]) == 400


def test_day_key_7am_boundary():
    before = time.mktime((2026, 12, 4, 6, 59, 0, 0, 0, -1))
    after = time.mktime((2026, 12, 4, 7, 0, 0, 0, 0, -1))
    assert friends.day_key(before) == "2026-12-03" and friends.day_key(after) == "2026-12-04"


def test_position_fallback_chain_feeds_roles(tmp_path):
    """位置回退：eog 没有 → 选人会话 → Live Client；都没有就不计位置统计。"""
    e = eog(game_id=5)
    e["teams"][0]["players"][0]["teamPosition"] = "MID"                # 我：eog 有
    hint = {"cs": {"pu-sona": "SUPPORT"}, "live": {"jinx#cn1": "BOT"}}  # sona：选人会话；jinx：Live Client
    rep = postgame.parse(e, pos_hint=hint)
    postgame.mark_party(rep, {"puuids": ["pu-sona", "pu-jinx", "pu-garen"]})
    postgame.assign_titles(rep)
    fr = friends.Friends(str(tmp_path / "f.json"))
    fr.record_game(rep, PEERS | {friends.pid("pu-garen")})
    roles = {fp: fr.get(fp)["duo"]["roles_them"] for fp in fr.data["friends"]}
    assert roles[friends.pid("pu-sona")] == {"UTILITY": 1} and roles[friends.pid("pu-jinx")] == {"BOTTOM": 1}
    assert roles[friends.pid("pu-garen")] == {}                       # 三级都没有 → 不计
    assert fr.get(friends.pid("pu-garen"))["duo"]["pairs"] == {}


def test_views_profile_cache_and_offline(tmp_path):
    fr = friends.Friends(str(tmp_path / "f.json"))
    t0 = time.mktime((2026, 12, 4, 12, 0, 0, 0, 0, -1))
    fr.record_game(_game(1), PEERS, wr_me=0.5, t=t0)
    sona = friends.pid("pu-sona")
    assert fr.set_profile(sona, {"type": "profile", "pid": sona, "name": "Sona酱", "tag": "0001", "ver": "2.0.2",
                                 "games": 540, "debt": 99, "puuid": "pu-sona"}, t=t0)
    assert not fr.set_profile("ffffffffffffffff", {"name": "x"})        # 不是好友 → 不缓存
    lv = fr.list_view(online={sona}, wr_me=0.5)["friends"]
    row = next(r for r in lv if r["pid"] == sona)
    assert row["online"] and row["name"] == "Sona酱" and row["games"] == 1 and row["main_role"] == "UTILITY"
    assert set(row) == {"pid", "name", "tag", "online", "games", "wins", "wr", "affinity", "aff_parts", "main_role",
                        "party_titles", "last_t", "ver"}
    pv = fr.profile_view(sona, online=(), day="2026-12-04")
    assert pv["online"] is False and pv["cached_t"] == int(t0) and pv["profile"]["games"] == 540
    assert "debt" not in pv["profile"] and "puuid" not in pv["profile"]   # 欠款 / puuid 不进缓存
    assert pv["duo"]["bet_today"] == {"won": 0, "lost": 0} and fr.profile_view("nope") is None
    assert fr.log_view() == 1 and fr.log_view() == 2


def test_bad_json_backed_up_and_rebuilt(tmp_path):
    p = tmp_path / "friends.json"
    p.write_text("{not json", encoding="utf-8")
    fr = friends.Friends(str(p))
    assert fr.data["friends"] == {} and fr.data["v"] == 1
    assert any(f.name.startswith("friends.json.bad-") for f in tmp_path.iterdir())
    fr.record_game(_game(1), PEERS)
    assert json.loads(p.read_text(encoding="utf-8"))["friends"]


# ---------------------------------------------------------------- 结算 pairs → bet_won / bet_lost / bet_day（P3，E.7b）

def _fr_with(tmp_path, name, others):
    fr = friends.Friends(str(tmp_path / f"{name}.json"))
    from seamstress.friends import _new_friend
    for o in others:
        fr.data["friends"][o] = _new_friend()
    return fr


def test_pairs_accumulate_won_lost_net_and_today(tmp_path):
    me, a, b, c = "a" * 16, "b" * 16, "c" * 16, "d" * 16
    fr = _fr_with(tmp_path, "me", [a, b])                      # c 不是好友 → 不记
    t = time.mktime((2026, 12, 4, 12, 0, 0, 0, 0, -1))
    got = fr.record_pairs(me, [[a, me, 50], [b, me, 30], [me, b, 20], [c, me, 9], [a, b, 70]], t=t)
    assert got == {a: 50, b: 10}
    da, db = fr.get(a)["duo"], fr.get(b)["duo"]
    assert (da["bet_won"], da["bet_lost"], da["bet_net"]) == (50, 0, 50)
    assert (db["bet_won"], db["bet_lost"], db["bet_net"]) == (30, 20, 10)
    assert db["bet_day"] == {"2026-12-04": {"won": 30, "lost": 20}}
    fr.record_pairs(me, [[me, a, 15]], t=t + 3600)
    assert fr.get(a)["duo"]["bet_net"] == 35
    assert fr.profile_view(a, day="2026-12-04")["duo"]["bet_today"] == {"won": 50, "lost": 15}
    assert json.loads((tmp_path / "me.json").read_text(encoding="utf-8"))["friends"][a]["duo"]["bet_won"] == 50


def test_bet_day_keeps_only_7_days_and_uses_0700_line(tmp_path):
    me, a = "a" * 16, "b" * 16
    fr = _fr_with(tmp_path, "me", [a])
    t0 = time.mktime((2026, 12, 1, 6, 59, 0, 0, 0, -1))        # 06:59 还算 11-30
    for i in range(10):
        fr.record_pairs(me, [[a, me, 10 + i]], t=t0 + i * 86400)
    bd = fr.get(a)["duo"]["bet_day"]
    assert len(bd) == 7 and min(bd) == "2026-12-03" and max(bd) == "2026-12-09"
    assert fr.get(a)["duo"]["bet_won"] == sum(10 + i for i in range(10))     # 累计不受 7 天裁剪影响


def test_two_clients_reconcile_as_opposites(tmp_path):
    """同一份结算输出，两个客户端各自累加：我对 Sona 的净额 = −(Sona 对我的净额)。"""
    import random
    from seamstress import bets
    me, sona, jinx = "a1b2c3d4e5f60718", "5b0a7e11c2d3f405", "9c8d7e6f5a4b3c21"
    A = _fr_with(tmp_path, "A", [sona, jinx])
    B = _fr_with(tmp_path, "B", [me, jinx])
    rng = random.Random(9)
    for _ in range(50):
        for m in ("dmg", "tank", "both"):
            st = {p: rng.choice([0, 10, 30, 50, 100]) for p in (me, sona, jinx)}
            _, _, pairs = bets.settle_market(st, {rng.choice([me, sona, jinx])}, bets.CLAIM[m])
            A.record_pairs(me, pairs)
            B.record_pairs(sona, pairs)
    assert A.get(sona)["duo"]["bet_net"] == -B.get(me)["duo"]["bet_net"]
    assert A.get(sona)["duo"]["bet_won"] == B.get(me)["duo"]["bet_lost"]


def test_record_pairs_ignores_garbage(tmp_path):
    me, a = "a" * 16, "b" * 16
    fr = _fr_with(tmp_path, "me", [a])
    assert fr.record_pairs(me, [[a, me, 0], [a, me, -5], [me, me, 9], ["x"], None and [], [a, me, "z"]]) == {}
    assert fr.record_pairs("", [[a, me, 5]]) == {}


def test_p7_friend_tag_sources_priority(tmp_path):
    """gate P6 裁定 2：profile.tag → eog riotIdTagLine → hello tag → lobby gameTag；空值不覆盖已有 tag。"""
    fr = friends.Friends(str(tmp_path / "friends.json"))
    sona = friends.pid("pu-sona")
    rep = _game(1)
    for p in rep.players:
        p.tag = ""                                         # eog 没有 riotIdTagLine
    fr.record_game(rep, PEERS, tags={sona: {"hello": "HELLO", "lobby": "LOBBY"}})
    assert fr.get(sona)["tag"] == "HELLO"                  # 没有 profile、eog 为空 → hello
    fr.set_tag(sona, "LOBBY2", "lobby")
    assert fr.get(sona)["tag"] == "HELLO"                  # 低优先级不覆盖
    rep2 = _game(2)
    for p in rep2.players:
        p.tag = "EOG" if p.puuid == "pu-sona" else ""
    fr.record_game(rep2, PEERS)
    assert fr.get(sona)["tag"] == "EOG"
    fr.set_profile(sona, {"pid": sona, "name": "Sona", "tag": "PROF"})
    assert fr.get(sona)["tag"] == "PROF"                   # 收到 profile → 改用 profile 的 tag
    fr.set_profile(sona, {"pid": sona, "name": "Sona", "tag": ""})
    fr.set_tag(sona, "", "hello")
    rep3 = _game(3)
    for p in rep3.players:
        p.tag = ""
    fr.record_game(rep3, PEERS)
    assert fr.get(sona)["tag"] == "PROF"                   # 空值不覆盖
    fr.record_game(_game(4), PEERS)                        # eog 有 tag，但 profile 优先
    assert fr.get(sona)["tag"] == "PROF"
    assert fr.list_view()["friends"][0]["tag"] in ("PROF", "")
    assert fr.profile_view(sona)["tag"] == "PROF"
    assert friends.Friends(str(tmp_path / "friends.json")).get(sona)["tag"] == "PROF"     # 落盘
