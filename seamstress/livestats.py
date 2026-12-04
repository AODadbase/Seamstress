"""对局中实时估算自己的承伤和治疗（给透明小窗用）。

官方对局接口（Live Client Data API，127.0.0.1:2999）在对局中只给出自己英雄的当前血量、最大血量和回血速度，
没有伤害 / 治疗 / 承伤的累计值。这里每 0.2 秒读一次血量：
- 掉血累计为承伤；
- 回血超出自然回血的部分累计为治疗；
- 升级 / 出装加的最大生命值、死亡后复活不算。
护盾吸收的伤害读不到；同一瞬间又挨打又回血会互相抵消，所以是估算值。精确数据看赛后战报。
"""
from __future__ import annotations

import logging
import threading
import time

import requests

log = logging.getLogger(__name__)

LIVE = "https://127.0.0.1:2999/liveclientdata"


class LiveStats:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        with getattr(self, "lock", threading.Lock()):
            self.taken = 0.0
            self.healed = 0.0
            self.hp: float | None = None
            self.max_hp: float | None = None
            self.t: float | None = None
            self.dead = False
            self.deaths_seen = 0
            self.game_time = 0.0
            self.champion = ""
            self.score: dict = {}
            self.team_kills = 0
            self.active = False

    def feed(self, hp: float, max_hp: float, regen: float, now: float) -> None:
        """喂一次血量采样。regen 是每秒自然回血。"""
        with self.lock:
            self.active = True
            if self.hp is None or self.t is None:
                self.hp, self.max_hp, self.t = hp, max_hp, now
                self.dead = hp <= 0
                return
            dt = max(0.0, min(2.0, now - self.t))
            prev, prev_max = self.hp, self.max_hp or max_hp
            self.hp, self.max_hp, self.t = hp, max_hp, now
            if hp <= 0:
                if not self.dead and prev > 0:
                    self.taken += prev          # 最后一下
                self.dead = True
                return
            if self.dead or prev <= 0:          # 刚复活：满血是复活给的，不算治疗
                self.dead = False
                return
            delta = hp - prev
            if max_hp > prev_max:               # 升级 / 出装：最大生命值涨多少，当前生命值也跟着涨多少
                delta -= (max_hp - prev_max)
            if delta < 0:
                self.taken += -delta
            else:
                natural = max(0.0, regen) * dt if prev < prev_max else 0.0
                extra = delta - natural - 1.0   # 留 1 点余量，躲开取整误差
                if extra > 0:
                    self.healed += extra

    def feed_active(self, active: dict, now: float | None = None) -> None:
        cs = (active or {}).get("championStats") or {}
        try:
            hp, mx = float(cs["currentHealth"]), float(cs["maxHealth"])
        except (KeyError, TypeError, ValueError):
            return
        self.feed(hp, mx, float(cs.get("healthRegenRate") or 0), time.monotonic() if now is None else now)

    def feed_players(self, players: list, me: str, game_time: float = 0.0) -> None:
        """从 playerlist 里拿自己的 KDA、补刀和英雄名，算参团率用全队击杀。"""
        me_n = (me or "").lower().split("#")[0]
        mine, team = None, None
        for p in players or []:
            names = {str(p.get(k) or "").lower().split("#")[0] for k in ("riotId", "riotIdGameName", "summonerName")}
            if me_n and me_n in names:
                mine, team = p, p.get("team")
        with self.lock:
            if game_time:
                self.game_time = game_time
            if mine:
                self.champion = str(mine.get("championName") or "")
                self.score = dict(mine.get("scores") or {})
                self.team_kills = sum(int((p.get("scores") or {}).get("kills") or 0) for p in players if p.get("team") == team)

    def to_json(self) -> dict:
        with self.lock:
            mins = self.game_time / 60 if self.game_time else 0
            k, d, a = (int(self.score.get(x) or 0) for x in ("kills", "deaths", "assists"))
            return {"active": self.active, "taken": round(self.taken), "healed": round(self.healed),
                    "taken_pm": round(self.taken / mins) if mins >= 1 else 0, "healed_pm": round(self.healed / mins) if mins >= 1 else 0,
                    "hp": round(self.hp or 0), "max_hp": round(self.max_hp or 0), "dead": self.dead,
                    "k": k, "d": d, "a": a, "cs": int(self.score.get("creepScore") or 0),
                    "kp": round((k + a) / self.team_kills * 100) if self.team_kills else 0,
                    "time": round(self.game_time), "champion": self.champion}


class LiveSampler(threading.Thread):
    """对局进行中每 0.2 秒读一次自己的血量，每秒读一次玩家列表和游戏时间。"""

    def __init__(self, stats: LiveStats, in_game):
        super().__init__(daemon=True, name="live-sampler")
        self.stats, self.in_game = stats, in_game
        self.s = requests.Session()
        self.s.verify = False
        self.s.trust_env = False
        self._halt = threading.Event()
        self.was = False

    def stop(self):
        self._halt.set()

    def run(self):
        last_players = 0.0
        while not self._halt.is_set():
            if not self.in_game():
                if self.was:
                    self.was = False
                self._halt.wait(1.0)
                continue
            if not self.was:
                self.was = True
                self.stats.reset()
            try:
                self.stats.feed_active(self.s.get(f"{LIVE}/activeplayer", timeout=1).json())
                now = time.monotonic()
                if now - last_players >= 1.0:
                    last_players = now
                    players = self.s.get(f"{LIVE}/playerlist", timeout=1).json()
                    me = self.s.get(f"{LIVE}/activeplayername", timeout=1).json()
                    gt = float((self.s.get(f"{LIVE}/gamestats", timeout=1).json() or {}).get("gameTime") or 0)
                    if isinstance(players, list):
                        self.stats.feed_players(players, str(me), gt)
            except Exception:
                pass
            self._halt.wait(0.2)
