"""test_debrief 的共用夹具（不是测试文件）：一个带 coins / friends / hof / PartySync 的"本机"，
用 test_postgame 的真实 eog（带 puuid）走 PostGame.handle → settle_game → HallOfFame.record → after_game → Debriefs.on_game。"""
import datetime as _dt
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from seamstress import coins as C, config, debrief as D, friends as F, party, postgame  # noqa: E402
from seamstress.app import CoinHub                                                       # noqa: E402
from test_postgame import LIVE_PLAYERS, _timeline, eog_v2                                # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PU = {n: "pu-" + n for n in ("me", "sona", "malph", "jinx", "garen")}
PID = {n: F.pid(p) for n, p in PU.items()}
T0 = _dt.datetime(2026, 12, 4, 12, 0).timestamp()           # 本地 12:00（07:00 日的中间）


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def peer(name, proto=2, version="2.0.2"):
    return {"id": "id-" + name, "name": name, "pid": PID[name], "proto": proto, "version": version, "hof": ""}


class Env:
    """relay: ok | old | offline | none；room: 房间里（proto 2）的队友名；party: 开黑成员（含 me）。"""

    def __init__(self, tmp, *, relay="ok", room=("sona", "jinx"), party_names=("me", "sona", "jinx", "malph"),
                 share=True, bal=1290, clock=None, old_room=()):
        self.tmp = tmp
        self.clock = clock or Clock()
        cfg = config.load(os.path.join(ROOT, "config.toml"))
        cfg.general.update(party_relay="" if relay == "none" else "https://relay.example", party_sync=False,
                           share_balance=share, language="zh")
        self.cfg = cfg
        self.coins = C.Coins(str(tmp / "coins.json"))
        self.coins.welcome(None)
        self.coins.data["balance"] = bal
        self.coins._save()
        self.friends = F.Friends(str(tmp / "friends.json"))
        self.pg = postgame.PostGame(types.SimpleNamespace(general={}), str(tmp / "hall_of_fame.json"))
        p = party.PartySync(cfg, None, types.SimpleNamespace(current=None), types.SimpleNamespace(phase="EndOfGame"),
                            lambda: None, "2.0.2", coins=self.coins, friends=self.friends, hof=self.pg.hof,
                            clock=self.clock)
        p._set_puuid(PU["me"])
        p.name, p.party_id = "me", "party"
        p.lobby = [{"pid": PID[n], "name": n, "tag": "CN1", "level": 30, "role": ""} for n in party_names]
        if relay in ("ok", "old"):
            p.ws, p.proto = object(), (2 if relay == "ok" else 1)
            p.peers = [peer("me", 2 if relay == "ok" else 1)] + \
                [peer(n, 2 if relay == "ok" else 1) for n in room] + [peer(n, 1, "2.0.1") for n in old_room]
        self.p = p
        self.hub = CoinHub(self.coins, self.pg.hof, friends=self.friends)
        p.hub = self.hub
        self.d = D.Debriefs(str(tmp / "debriefs.json"), party=p, hof=self.pg.hof, coins=self.coins, cfg=cfg,
                            clock=self.clock)
        p.on_debrief = self.d.on_msg
        self.pg.before_record = p.settle_game

        def after(rep):
            self.hub.after_game(rep)
            self.d.on_game(rep)
        self.pg.on_recorded = after
        self.party_names = party_names

    def play(self, gid=7302948811, mode="CLASSIC", timeline=True, eog=None, win=True, puuids=None):
        e = eog or eog_v2(game_id=gid, mode=mode, win=win)
        live = {"party": {"puuids": puuids or [PU[n] for n in self.party_names]}}
        if timeline:
            live.update(events=_timeline(), players=LIVE_PLAYERS)
        return self.pg.handle(e, None, live)

    def stake(self, gid, bets_by_name, locked=True, snap=True):
        """锁定快照：{name: {market: amount}}；我的注先扣进本机 escrow。"""
        g = str(gid)
        self.p._note_pre()
        for m, a in (bets_by_name.get("me") or {}).items():
            self.coins.take_stake(g, m, a)
        if not snap:                       # 中转离线：只有本机 escrow，没有锁定快照
            return
        self.p.round = g
        self.p.locked_snaps[g] = {"round": g, "locked": locked, "lock_ts": 1, "ts": 1, "equip": {}, "duels": {},
                                  "bets": {PID[n]: {"name": n, **b} for n, b in bets_by_name.items()}}
        self.p.snap = self.p.locked_snaps[g]

    def msg(self, name, gid=7302948811, **kw):
        d = {"type": "debrief", "from": PID[name], "round": str(gid), "ach": [], "ach_more": 0,
             "titles": {"hidden": [], "party": []}, "fame": None,
             "coin": {"before": 1210, "after": 1150, "delta": -60, "fee": 0}, "duo_seen": [PID["me"]]}
        d.update(kw)
        self.p._on_debrief(d)
        return d

    def sent(self):
        import json
        out = []
        while not self.p.out.empty():
            out.append(json.loads(self.p.out.get_nowait()))
        return out
