"""用 v2.3.3 的代码真跑出三份存档（新号 / 中度 / 重度）。必须在只有 2.3.3 的进程里跑：
    STRESS_SRC=/home/user/seamstress-233 python -I stress/saves/gen_233.py [--profiles new,mid,heavy]
输出 /tmp/stress-saves/golden/<profile>/（数据目录）+ manifest.json（2.3.3 自己读出来的事实，供 2.4.0 核对）。

管线 = 2.3.3 的 App 接线：config.load → PostGame → wire_catalog（缓存的 170 个英雄）→ Friends → CoinHub(Coins).start()；
每局 postgame.parse → mark_party → apply_timeline → assign_titles（tests/hof_fixtures.report）→ HallOfFame.record → CoinHub.after_game；
其间发牌、听歌、押注结算、借还款、买名人堂称号都走 2.3.3 的公开方法。重度号最后把目录里还没解锁的成就 / 隐藏称号 / 组排称号
按 2.3.3 自己的 _ach_rec 格式补齐并用 coins.unlocks 发币（= 「全部成就」），并买下全部名人堂称号。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _boot as B  # noqa: E402

sys.path.insert(0, os.path.join(B.SRC, "tests"))

SPEC = {   # 局数、其中海克斯大乱斗占比、押注轮数、是否补齐全部成就 / 称号
    "new": dict(games=1, kiwi=0.0, bets=0, full=False, buy=0),
    "mid": dict(games=150, kiwi=0.3, bets=12, full=False, buy=6),
    "heavy": dict(games=1200, kiwi=0.35, bets=80, full=True, buy=999),
}
T0 = time.mktime((2026, 10, 1, 9, 0, 0, 0, 0, -1))      # 2.3.x 时代的开局时间
VERSIONS = ("16.22.700.1", "16.23.780.5", "16.24.846.9498", "16.25.900.2")   # 16.22/16.23 → 季 "16"，16.24+ → "k16.24"


def kiwi_ify(rep, rnd, version):
    rep.mode = "KIWI"
    rep.queue_id = 2400
    pool = B.AUG_IDS
    for p in rep.players:
        k = rnd.choice((3, 4, 4))
        p.augments = rnd.sample(pool[:60] if p.me else pool, k)   # 我常用前 60 个：重度号能把图鉴 / 档位攒起来
    rep.match = {"info": {"gameId": rep.game_id, "gameVersion": version, "participants": []}}
    rep.ctx = None


def run(profile: str) -> dict:
    spec = SPEC[profile]
    d = os.path.join(B.GOLDEN, profile)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    shutil.copyfile(os.path.join(B.SRC, "config.toml"), os.path.join(d, "config.toml"))
    import logging
    if not os.environ.get("STRESS_DEBUG"):
        logging.disable(logging.CRITICAL)
    B.point_app_dir(d)
    from seamstress import achgen as A
    from seamstress import champs as CH
    from seamstress import config
    from seamstress import fame
    from seamstress import fame_catalog as FC
    from seamstress import titles as T
    from seamstress import version
    import hof_fixtures as F
    assert version.APP_VERSION == "2.3.3", version.APP_VERSION
    rows = A.synthetic_champs(170).rows + [{"id": 887, "alias": "Gwen", "name": "格温", "roles": ["Fighter"]}]
    CH.save_cache(os.path.join(d, "champions.json"), CH.Catalog(rows, "lcu", int(T0)))   # 圣雾之心要 cs:Gwen
    clk = B.Clock(T0)
    real_time = time.time
    time.time = clk                          # 成就首次记录的 t、换日都跟着假时钟（确定、可复现）
    real_fsync = os.fsync
    os.fsync = lambda fd: None               # 只为省时间：不改写出的字节
    try:
        cfg = config.load()
        config.save_settings(cfg, {"player_confirmed": True, "onboard_v": 1, "language": "zh", "music_volume": 0.65,
                                   "bets_enabled": True, "ui_theme": "", "manage_hint_v": 1})
        parts = B.boot(d, clk, quiet=not os.environ.get("STRESS_DEBUG"))
        hof, hub, coins = parts["hof"], parts["hub"], parts["coins"]
        real_save = hof._save
        hof._save = lambda: None             # 同 tests/ui/sw_env.big_hof：批量对局不每局写 2 MB，最后写一次
        rnd = random.Random(f"gen-{profile}")
        pool = [F.report(10 + i, seed=i, win=i % 3 != 0, party=("sona", "jinx"), kills=40, me_penta=int(i == 3))
                for i in range(12)]
        bets_at = set(rnd.sample(range(spec["games"]), min(spec["bets"], spec["games"])))
        for i in range(spec["games"]):
            clk.t += rnd.randint(1800, 9000)
            rep = F.report(2_000_000 + i, seed=i % 40, win=rnd.random() < 0.52, party=("sona", "jinx") if i % 2 else (),
                           kills=40, me_penta=int(i % 97 == 3), t=clk.t) if i < 40 else pool[i % len(pool)]
            rep.game_id, rep.t, rep.new_party = 2_000_000 + i, clk.t, []
            for p in rep.players:
                p.unlocked, p.new_hidden = [], []
                if p.mine and p.me:
                    p.champion_id = 887 if i % 5 == 0 else 1 + (i * 7) % 170
            if rnd.random() < spec["kiwi"]:
                kiwi_ify(rep, rnd, VERSIONS[min(3, i * 4 // max(1, spec["games"]))])
            else:
                rep.mode, rep.queue_id, rep.match = "CLASSIC", 420, None
            from seamstress.postgame import GameCtx
            rep.ctx = GameCtx(rep)           # 模式 / 海克斯改过：按 2.3.3 的 GameCtx 重建（record 用 rep.ctx 判定）
            if any(p.party for p in rep.players if p.mine and not p.me):   # 开黑局：好友（party.py 在 record 之前调）
                from seamstress.friends import pid as _pid
                parts["friends"].record_game(rep, {_pid(p.puuid) for p in rep.players if p.mine and p.party},
                                             hof.win_rate(), t=clk.t)
            hof.record(rep)
            hub.after_game(rep)
            if i % 3 == 0:
                hub.tarot(rnd.sample(range(22), 3))
            if i % 2 == 0:
                coins.music_tick(700)
            if i in bets_at:
                rid = f"r{i}"
                coins.take_stake(rid, "dmg", 300 if coins.balance >= 300 else max(10, min(300, coins.balance)),
                                 borrow=coins.balance < 10)
                win = rnd.random() < 0.55
                coins.settle_round(rid, {"dmg": rnd.randint(50, 600) if win else -300}, {"dmg": 5 if win else 0})
        hof._save = real_save
        hof._save()
        if spec["full"]:
            fill_everything(hof, hub, clk)
        # 买名人堂称号（2.3.3 fame.buy 校验目录与条件）；钱不够时用真实押注结算赢回来
        bought = []
        for tid in FC.IDS[: spec["buy"]]:
            if tid in (coins.fame_state().get("owned") or ()):
                continue
            t = FC.get(tid)
            k = 0
            while coins.balance < t["price"] and k < 400:
                k += 1
                rid = f"top{tid}{k}"
                st = max(10, min(300, coins.balance))
                coins.take_stake(rid, "dmg", st, borrow=coins.balance < st)
                coins.settle_round(rid, {"dmg": 6000}, {"dmg": 300})
            try:
                fame.buy(coins, fame.AchCtx.of(hof), tid)
                bought.append(tid)
            except Exception as e:                 # 条件不满足（中度号）就不买
                if spec["full"]:
                    raise AssertionError(f"重度号买不了 {tid}: {e!r}")
        if bought:
            fame.equip(coins, bought[-1])
        if profile == "heavy":                   # 重度号：买完全部称号后再赢几盘，留一个像样的余额
            for k in range(4):
                coins.take_stake(f"win{k}", "dmg", max(10, min(300, coins.balance)), borrow=coins.balance < 10)
                coins.settle_round(f"win{k}", {"dmg": 4321}, {"dmg": 216})
        if profile == "mid":                     # 输到余额不够、再借款押一盘输掉 → 留一笔欠款（贷款流水）
            k = 0
            while coins.balance >= 300 and k < 200:
                k += 1
                coins.take_stake(f"lose{k}", "dmg", 300)
                coins.settle_round(f"lose{k}", {"dmg": -300}, {})
            clk.t += 3600
            coins.take_stake("loanr", "dmg", 300, borrow=True)
            coins.settle_round("loanr", {"dmg": -300}, {})
            clk.t += 86400 * 2                   # 过两天：利息入账
            coins.launch()
        coins.flush()
        # 2.3.3 自己读回来的事实
        me = hof._me() or {}
        man = {"profile": profile, "app_version": version.APP_VERSION, "clock": clk.t,
               "games": int((me.get("counters") or {}).get("games", 0) or 0),
               "ach": sorted((me.get("ach") or {}).keys()), "n_ach": len(me.get("ach") or {}),
               "catalog_n": len(hof.cat.entries),
               "hidden": sorted(hof.data["hidden"]), "party": sorted(hof.data["party"]),
               "balance": coins.balance, "debt": coins.debt(), "owned": sorted(coins.fame_state().get("owned") or []),
               "equipped": coins.fame_state().get("equipped"), "log_len": len(coins.data["log"]),
               "friends": len(parts["friends"].data["friends"]),
               "kx": me.get("kx"), "hidden_all": len(T.HIDDEN), "party_all": len(T.PARTY), "fame_all": len(FC.IDS)}
    finally:
        time.time = real_time
        os.fsync = real_fsync
    with open(os.path.join(B.GOLDEN, f"{profile}.manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False)
    return man


def fill_everything(hof, hub, clk):
    """重度号：目录里每一条成就（含英雄 170 个 × 每英雄条目、隐藏、手写）、每个隐藏称号、每个组排称号都解锁，并按 2.3.3 的
    奖励表一次发币（coins.unlocks，source=meta，和非对局解锁同一条路径）。"""
    from seamstress import postgame as P
    from seamstress import titles as T
    t = int(clk.t)
    with hof.lock:
        me = hof._me()
        got = me.setdefault("ach", {})
        new = [e["id"] for e in hof.cat.entries if e["id"] not in got]
        for aid in new:
            got[aid] = P._ach_rec(t, 0)
        rec = {"t": t, "game": 0, "mode": "CLASSIC", "win": True, "len": 1800, "name": me.get("name", "me"),
               "champion": "Champ1", "cid": 1, "mvp": False, "k": 1, "d": 1, "a": 1}
        for h in T.HIDDEN:
            hof.data["hidden"].setdefault(h[0], {"first": {**rec, "key": next(k for k, v in hof.data["players"].items() if v is me)},
                                                 "count": 1})
        for pt in T.PARTY:
            hof.data["party"].setdefault(pt[0], {"first": {"t": t, "game": 0, "mode": "CLASSIC", "win": True, "len": 1800,
                                                           "members": [rec]}, "count": 1})
        hof._save()
    items = [hof.unlock_item(a) for a in new]
    for i in range(0, len(items), 500):
        hub.coins.unlocks(items[i:i + 500], source="meta")
    hub.settle()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", default="new,mid,heavy")
    a = ap.parse_args()
    for p in a.profiles.split(","):
        t = time.time()
        m = run(p)
        print(f"[gen_233] {p}: games={m['games']} ach={m['n_ach']}/{m['catalog_n']} balance={m['balance']} "
              f"debt={m['debt']} owned={len(m['owned'])}/{m['fame_all']} hidden={len(m['hidden'])}/{m['hidden_all']} "
              f"party={len(m['party'])}/{m['party_all']} kx={'yes' if m['kx'] else 'no'} ({time.time() - t:.1f}s)", flush=True)
