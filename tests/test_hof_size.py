"""B.0.13 存储预算（P4c，F.1 test_hof_size v6）：真实 v2 夹具（10 人、kill_tl 200、events 80、满 items/casts/summ），
N=170、我 + 4 个队友、随机英雄，2,000 局后 hall_of_fame.json < 3 MB；hx 填到上限后仍 < 3 MB（gate P4b 条件 4）。"""
import json
import os
import random
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hof_fixtures as F  # noqa: E402

from seamstress import ach_hidden as H  # noqa: E402
from seamstress import achgen as A  # noqa: E402
from seamstress import champs as C  # noqa: E402
from seamstress import postgame  # noqa: E402
from seamstress.postgame import DETAIL_KEEP, KEPT_MAX, HallOfFame  # noqa: E402

LIMIT = 3 * 1024 * 1024
GAMES = 2000
T0 = F.ts(2025, 1, 1, 12)


def compact(o) -> int:
    return len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def test_single_game_bytes_measured():
    """关口要求：实测单局字节数写进 gates/P4c.md。满额约 12.5 KB > 12 KB → 普通局上限按 B.0.13 从 120 降到 100。"""
    full = postgame.game_detail(F.report(1, seed=1))
    assert len(full["kill_tl"]) == 200 and len(full["events"]) == 80 and "thread" not in full
    assert all(len(p["items"]) == 7 and len(p["casts"]) == 4 and len(p["summ"]) == 2 for p in postgame.detail_players(full))
    typical = postgame.game_detail(F.report(2, seed=2, kills=55))
    b_full, b_typ = compact(full), compact(typical)
    slim = json.loads(json.dumps(full))
    HallOfFame._slim(slim)
    b_slim = compact(slim)
    print(f"\n单局 game_detail 紧凑 JSON：满额 {b_full} B，常见（55 杀）{b_typ} B，瘦身保留局 {b_slim} B")
    assert b_full > 12 * 1024 and DETAIL_KEEP == 100            # 实测 > 12 KB → 上限 100（B.0.13 规则）
    assert b_slim <= 3 * 1024                                  # 规格估 2 KB；真实管线每人带隐藏称号列表，实测见关口
    assert DETAIL_KEEP * b_full + KEPT_MAX * b_slim < 2.5 * 1024 * 1024


def _pool(n=24):
    """预先跑好的真实对局（parse / timeline / 称号全走一遍），循环里只换 game_id / 时间 / 英雄。"""
    out = []
    for i in range(n):
        out.append(F.report(10 + i, seed=i, win=i % 3 != 0, party=("sona", "jinx", "lee", "garen"),
                            me_penta=1 if i % 11 == 0 else 0))
    return out


def test_two_thousand_games_under_3mb(tmp_path):
    rnd = random.Random(7)
    cat = A.synthetic_champs(170)
    path = str(tmp_path / "hall_of_fame.json")
    hof = HallOfFame(path, champs=cat)
    real_save = hof._save
    hof._save = lambda: None             # 2,000 局只在最后写一次盘（内容相同；单局计时见下面带写盘的部分）
    pool = _pool()
    for i in range(GAMES):
        rep = pool[i % len(pool)]
        rep.game_id = 100_000 + i
        rep.t = T0 + i * 2400
        rep.new_party = []
        for p in rep.players:
            p.unlocked, p.new_hidden = [], []
            if p.mine:
                p.champion_id = rnd.randint(1, 170)
                p.champion = cat.name(p.champion_id)
        hof.record(rep)
    real_save()
    size = os.path.getsize(path)
    d = json.load(open(path, encoding="utf-8"))
    print(f"\n2,000 局后 hall_of_fame.json = {size:,} B（detail {len(d['detail'])} 局）")
    assert size < LIMIT

    det = d["detail"]
    full = [g for g in det.values() if not g.get("slim")]
    slim = [g for g in det.values() if g.get("slim")]
    assert len(full) <= DETAIL_KEEP and len(slim) <= KEPT_MAX and slim
    assert not [g for g in det.values() if "thread" in g]
    for g in slim:
        assert not ({"kill_tl", "events"} & set(g))
        assert not [p for p in postgame.detail_players(g) if {"items", "casts", "summ", "key", "six"} & set(p)]
    players = d["players"]
    me = next(st for st in players.values() if st.get("me"))
    mates = [st for st in players.values() if not st.get("me")]
    assert len(mates) == 4
    old_ids = {a[0] for a in postgame.T.ACHIEVEMENTS}
    for st in mates:
        assert not ({"hx", "hist", "champ_c", "days"} & set(st))            # 队友只有 2.0.1 的东西
        assert st["ach"] and {a.partition("@")[0] for a in st["ach"]} <= old_ids   # 不出现 2.0.2 新成就 id
        for cc in st["champ"].values():
            assert set(cc) <= {"cid", "games", "wins", "kills", "dmg", "mvps", "pentas"}
    for st in players.values():
        assert all(set(v) == {"t", "game"} for v in st["ach"].values())   # first 只存 {t, game}
    assert len(me["hist"]) == 12 and len(me["days"]) <= 21
    assert all(set(cc) <= set(C.CHAMP_COUNTERS) for cc in me["champ_c"].values())     # 按英雄只 15 键

    # 白银成就引用的局照常过期：ach_get 返回 pruned:true
    silver = [(a, v) for a, v in me["ach"].items()
              if hof.cat.get(a) and hof.cat.get(a)["rarity"] == "silver" and v["game"] and str(v["game"]) not in det]
    assert silver
    g = hof.ach_get(silver[0][0])
    assert g["first"]["pruned"] is True and "detail" not in g["first"]

    # gate P4b 条件 4：hx 填到上限（met 1000、pact 64 × 10 天、win_days 7）后仍 < 3 MB
    hx = me["hx"]
    hx["met"] = [f"{i:016x}" for i in range(H.HX_MET_MAX)]
    hx["pact"] = {f"{i:016x}": [f"2026-01-{d + 1:02d}" for d in range(10)] for i in range(H.HX_PACT_MAX)}
    hx["win_days"] = [f"2026-02-{d + 1:02d}" for d in range(7)]
    for st in hof.data["players"].values():
        if st.get("me"):
            st["hx"] = hx
    real_save()
    size2 = os.path.getsize(path)
    print(f"hx 填满后 = {size2:,} B（hx {compact(hx):,} B）")
    assert size2 < LIMIT and compact(hx) < 40 * 1024

    # N=170、文件已是 2,000 局规模：单局 record()（含写盘）中位数 < 150 ms
    hof._save = real_save
    times = []
    for i in range(11):
        rep = F.report(900_000 + i, seed=i, t=T0 + (GAMES + i) * 2400, party=("sona", "jinx", "lee", "garen"))
        t = time.perf_counter()
        hof.record(rep)
        times.append(time.perf_counter() - t)
    med = statistics.median(times)
    print(f"record() 中位数 {med * 1000:.1f} ms（含写盘）")
    assert med < 0.150
    assert os.path.getsize(path) < LIMIT
