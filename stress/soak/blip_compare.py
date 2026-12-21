"""LCU 阶段读一次失败（半截 JSON）、Watcher 按产品节奏 1 秒后才再问：组排这一轮押注会不会被取消。两个版本各跑一次（独立进程）。

    SEAMSTRESS_ROOT=/home/user/seamstress-233 python -I stress/soak/blip_compare.py
"""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ["SEAMSTRESS_ROOT"]
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), HERE]
import sandbox as S
sb = S.Sandbox(prefix="ss-blip-")
a = sb.boot()
sb.set_phase("Lobby", 3)
sb.wait(lambda: len(a.party.proto2_peers()) >= 2, 10)
w = sb.world
w.gid, w.mode = 7_700_000_020, "CLASSIC"
w.game = S.make_game(20, "CLASSIC", w.gid)
sb.set_phase("ChampSelect", 3)
sb.wait(lambda: bool(a.party.round), 8)
a.party.bet_place("dmg", 20, False)
sb.bob.bet_place("dmg", 30, False) if False else None
sb.wait(lambda: False, 2)
before = {"round": a.party.round, "escrow": dict(a.coinhub.coins.escrow_view()), "bal": a.coinhub.coins.data.get("balance")}
w.half_json.add("/lol-gameflow/v1/gameflow-phase")
a.watcher._poll_phase()
w.half_json.clear()
time.sleep(1.05)
sb.poll(1)
sb.wait(lambda: False, 3)
from seamstress.version import APP_VERSION
after = {"round": a.party.round, "escrow": dict(a.coinhub.coins.escrow_view()), "bal": a.coinhub.coins.data.get("balance"),
         "bet_state": a.party.bet_state()}
lines = [x for x in sb.collector.tail if "取消" in x or "客户端阶段" in x]
print("RESULT " + json.dumps({"version": APP_VERSION, "file": S.__file__, "before": before, "after": after, "log": lines[-8:]}, ensure_ascii=False), flush=True)
os._exit(0)
