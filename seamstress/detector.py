"""把 Live Client Data API 的原始数据翻译成“关键节点”。纯逻辑，不依赖 Windows，可单测。"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class Moment:
    id: str
    team: str | None = None      # "ally" / "enemy" / None(未知或中立)
    is_self: bool = False
    detail: str = ""
    involved: bool = False       # 自己是击杀者、被击杀者或助攻者


def _norm(name: str | None) -> str:
    return (name or "").strip().lower()


@dataclass
class GameDetector:
    """每局游戏新建一个实例。"""
    last_event_id: int = -1
    initialized: bool = False
    my_name: str = ""
    my_team: str = ""
    name_to_team: dict[str, str] = field(default_factory=dict)
    prev_ally_all_dead: bool | None = None
    prev_enemy_all_dead: bool | None = None
    prev_last_alive: bool | None = None
    result_emitted: bool = False
    unknown_events: set[str] = field(default_factory=set)
    first_kill: dict | None = None

    # ---------- 玩家信息 ----------
    def _register_players(self, players: list[dict], active_name: str) -> None:
        self.my_name = _norm(active_name)
        mapping: dict[str, str] = {}
        for p in players:
            team = p.get("team", "")
            for key in ("riotId", "riotIdGameName", "summonerName"):
                v = _norm(p.get(key))
                if v:
                    mapping[v] = team
                    mapping[v.split("#")[0]] = team
        self.name_to_team = mapping
        me = mapping.get(self.my_name) or mapping.get(self.my_name.split("#")[0])
        if me:
            self.my_team = me

    def _team_of(self, name: str | None) -> str | None:
        n = _norm(name)
        t = self.name_to_team.get(n) or self.name_to_team.get(n.split("#")[0])
        if not t or not self.my_team:
            return None
        return "ally" if t == self.my_team else "enemy"

    def _is_me(self, name: str | None) -> bool:
        n = _norm(name)
        return bool(n) and (n == self.my_name or n.split("#")[0] == self.my_name.split("#")[0])

    # ---------- 主入口 ----------
    def update(self, events: list[dict], players: list[dict], active_name: str) -> list[Moment]:
        out: list[Moment] = []
        if players and active_name:
            self._register_players(players, active_name)

        new_events = [e for e in events if int(e.get("EventID", -1)) > self.last_event_id]
        if events:
            self.last_event_id = max(self.last_event_id, max(int(e.get("EventID", -1)) for e in events))

        if not self.initialized:
            # 程序中途启动时，跳过已经发生过的事件，避免一次性全部触发
            self.initialized = True
            if any(e.get("EventName") not in ("GameStart", "MinionsSpawning") for e in events):
                log.info("中途接入对局，跳过 %d 个历史事件", len(events))
                new_events = []

        if self.first_kill is None:
            self.first_kill = next((e for e in events if e.get("EventName") == "ChampionKill"), None)

        for e in new_events:
            m = self._from_event(e)
            if m:
                out.append(m)

        if players and self.my_team:
            out.extend(self._from_players(players))
        return out

    def _from_event(self, e: dict) -> Moment | None:
        name = e.get("EventName", "")
        killer = e.get("KillerName")
        if name == "FirstBlood":
            who = e.get("Recipient")
            fk = self.first_kill or {}
            victim = fk.get("VictimName")
            assisters = fk.get("Assisters") or []
            role = ("击杀" if self._is_me(who) else "被杀" if self._is_me(victim)
                    else "助攻" if any(self._is_me(a) for a in assisters) else "")
            # 只有自己击杀或助攻才算“与自己有关的优势”；自己被杀不算
            return Moment("first_blood", self._team_of(who), self._is_me(who),
                          f"我{role}" if role else str(who or ""), involved=role in ("击杀", "助攻"))
        if name == "DragonKill":
            dtype = str(e.get("DragonType", ""))
            mid = "elder_dragon" if dtype.lower() == "elder" else "dragon"
            return Moment(mid, self._team_of(killer), self._is_me(killer), dtype)
        if name == "HordeKill":
            return Moment("voidgrubs", self._team_of(killer), self._is_me(killer))
        if name == "BaronKill":
            return Moment("baron", self._team_of(killer), self._is_me(killer))
        if name == "Multikill":
            n = int(e.get("KillStreak", 0))
            mid = {2: "double_kill", 3: "triple_kill", 4: "quadra_kill"}.get(n, "pentakill" if n >= 5 else None)
            if mid:
                return Moment(mid, self._team_of(killer), self._is_me(killer), str(killer or ""))
            return None
        if name == "ChampionKill":
            # 单杀：自己击杀、没有任何人助攻
            if self._is_me(killer) and not (e.get("Assisters") or []):
                return Moment("solo_kill", self._team_of(killer), True, str(e.get("VictimName") or ""))
            return None
        if name == "Ace":
            acing = e.get("AcingTeam", "")
            if not self.my_team or not acing:
                return None
            if acing == self.my_team:
                return Moment("enemy_wipe", "ally", detail="Ace")
            return Moment("ally_wipe", "enemy", detail="Ace")
        if name == "GameEnd":
            if self.result_emitted:
                return None
            self.result_emitted = True
            res = str(e.get("Result", "")).lower()
            return Moment("victory" if res == "win" else "defeat")
        if name not in ("GameStart", "MinionsSpawning", "ChampionKill", "TurretKilled", "InhibKilled",
                        "InhibRespawningSoon", "InhibRespawned", "FirstBrick", "HeraldKill") \
                and name not in self.unknown_events:
            self.unknown_events.add(name)
            log.info("未处理的游戏事件类型：%s %s", name, e)
        return None

    def _from_players(self, players: list[dict]) -> list[Moment]:
        out: list[Moment] = []
        allies = [p for p in players if p.get("team") == self.my_team]
        enemies = [p for p in players if p.get("team") and p.get("team") != self.my_team]
        if not allies or not enemies:
            return out
        me = next((p for p in allies if self._is_me(p.get("riotId") or p.get("summonerName"))
                   or self._is_me(p.get("riotIdGameName"))), None)
        others = [p for p in allies if p is not me]

        ally_dead = all(p.get("isDead") for p in allies)
        enemy_dead = all(p.get("isDead") for p in enemies)
        last_alive = bool(me and not me.get("isDead") and others and all(p.get("isDead") for p in others))

        if self.prev_ally_all_dead is False and ally_dead:
            out.append(Moment("ally_wipe", "enemy", detail="allplayers"))
        if self.prev_enemy_all_dead is False and enemy_dead:
            out.append(Moment("enemy_wipe", "ally", detail="allplayers"))
        if self.prev_last_alive is False and last_alive:
            out.append(Moment("last_alive", "ally", True))

        self.prev_ally_all_dead = ally_dead
        self.prev_enemy_all_dead = enemy_dead
        self.prev_last_alive = last_alive
        return out


PHASE_TO_MOMENT = {
    "Home": "lobby",                 # 客户端主页也放大厅音乐
    "Lobby": "lobby",
    "Matchmaking": "matchmaking",
    "ReadyCheck": "matchmaking",
    "ChampSelect": "champ_select",
    "GameStart": "champ_select",     # 加载界面也算 BP
}
IN_GAME_PHASES = {"GameStart", "InProgress", "Reconnect"}
