"""云端机器人的状态机：Discord 推送（语音状态 / 在线状态）→ 什么时候问 Riot、什么时候发战报。

纯逻辑，不做网络请求、不读时钟（时间都由调用方传进来，测试用假事件序列）。调用方（main.py）负责：
把 VOICE_STATE_UPDATE / PRESENCE_UPDATE 喂进 `voice()` / `presence()`（**只喂已绑定的用户**，其他人的事件在调用方直接丢掉），
定时取 `due(now)` 里的任务去查 Riot，把结果喂回 `on_spectator()` / `on_match()`；`on_match()` 返回 `Ready` 时去发战报。

一个人"满足条件"= 已绑定 Riot ID **且**在语音频道里 **且** Discord 在线状态里有英雄联盟。只有满足条件的人才会触发 Riot 请求；
没人满足条件时 `due()` 永远是空的。

两种判断对局开始 / 结束的方式（每个人各自选，看他的在线状态长什么样）：

1. **富状态**（Discord 关联了 Riot 账号时，英雄联盟的 activity 带 state / details，例如 "In Game"、"In Champion Select"）：
   - state/details 认出是"游戏中"（`IN_GAME_RE`）→ 对局开始：问一次 spectator 拿 gameId 和参赛名单（拿不到就每 60 秒再问，
     最多 `RICH_LOOKUPS` 次）；之后**不轮询**；
   - 从"游戏中"变成别的（回到房间 / 结算）或者英雄联盟从在线状态里消失 → 对局结束。
   - 富状态的文字认不出来（既不像"游戏中"也不像"选人 / 排队 / 房间"）→ 当成没有富状态，走第 2 种。
2. **轮询**（只有 "League of Legends" 这个名字，没有可用的 state）：满足条件后立刻问一次 spectator，之后每 `SLOW_S`（10 分钟）
   问一次；问到在对局里 → 每 `FAST_S`（60 秒）问一次直到查不到（= 结束）；对局中英雄联盟从在线状态里消失 → 立刻问一次。
   没在对局里时英雄联盟消失 → 也立刻问一次（George 的方案），之后不再问。

**组排**：spectator 返回的参赛名单（participants[].puuid）里所有已绑定的人（任何服务器）都挂到同一局上，不各自再轮询；
同一局只按其中一个人的 puuid 问。对局结束时按每个人**当时所在**的语音频道（不在语音 → 对局中最后待过的那个）分组，
每个语音频道发一份（中转按 match_id + 频道去重）。

对局结束后按结束时刻 + `MATCH_DELAYS`（60、120、240、480 秒）查 match-v5（+ timeline），拿到就返回 `Ready`；
四次都没有 → 放弃（`on_match` 返回 None，`gave_up` 里记下，调用方写日志）。
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

SLOW_S = 600.0                 # 满足条件、还没进对局：每 10 分钟问一次 spectator
FAST_S = 60.0                  # 在对局里：每 60 秒问一次，直到查不到
MATCH_DELAYS = (60.0, 120.0, 240.0, 480.0)   # 对局结束后这些时刻查 match-v5
RICH_RETRY_S = 60.0            # 富状态说"游戏中"但 spectator 还没有这局（载入中）：隔这么久再问
RICH_LOOKUPS = 5
GAME_MAX_S = 2 * 3600.0        # 一局最长算 2 小时：超过还没结束 → 当它结束了（防止某个状态卡住一直轮询）

LOL_NAMES = ("league of legends", "英雄联盟", "英雄聯盟", "리그 오브 레전드", "リーグ・オブ・レジェンド")
# Discord 给英雄联盟的应用 id（未验证：只作为名字之外的补充判断）
LOL_APP_IDS = frozenset({"401518684763586560"})
# 富状态文字（未验证真实样子：按 Riot 客户端各语言的说法猜的；认不出 → 退回轮询，不会漏）
IN_GAME_RE = re.compile(r"\bin[ -]?game\b|游戏中|遊戲中|对局中|對戰中|ゲーム中|게임 중|en partida|en jeu|im spiel|in partita|"
                        r"em partida|w grze|в игре|oyunda", re.I)
PRE_GAME_RE = re.compile(r"champ(ion)? ?select|in queue|in lobby|lobby|looking for|searching|selecting|"
                         r"选择英雄|英雄选择|队列|排队|房间|大厅|選擇英雄|伫列|佇列|대기열|챔피언 선택|チャンピオン選択|"
                         r"selección de campeón|en cola|sélection|file d'attente|warteschlange|champion-auswahl|"
                         r"seleção|na fila|w kolejce|выбор чемпиона|в очереди|şampiyon seçimi|sırada", re.I)


def lol_activity(activities) -> dict | None:
    """在线状态里英雄联盟那一项（dict：name / type / state / details / application_id / start）；没有 → None。"""
    for a in activities or ():
        if not isinstance(a, dict):
            continue
        name = str(a.get("name") or "").strip().lower()
        if name in LOL_NAMES or str(a.get("application_id") or "") in LOL_APP_IDS:
            return a
    return None


def rich_phase(act: dict | None) -> str:
    """"ingame" / "pregame" / ""（没有富状态，或文字认不出来）。"""
    if not act:
        return ""
    text = " ".join(str(act.get(k) or "") for k in ("state", "details")).strip()
    if not text:
        return ""
    if IN_GAME_RE.search(text):
        return "ingame"
    if PRE_GAME_RE.search(text):
        return "pregame"
    return ""


@dataclass
class Member:
    guild: str
    user: str
    link: dict
    channel: str = ""             # 现在所在的语音频道（"" = 不在语音）
    last_channel: str = ""        # 最后待过的语音频道（对局结束时人已经离开语音 → 发到这里）
    lol: bool = False
    rich: str = ""                # "ingame" / "pregame" / ""
    next_check: float | None = None
    inflight: bool = False
    oneshot: bool = False         # 英雄联盟刚消失：再问最后一次
    act_start: float = 0.0        # 英雄联盟那一项的 timestamps.start（epoch 毫秒；富状态找最近一局时用）
    rich_done: bool = False       # 富状态还写着"游戏中"但这一局已经按超时结束了：别再当新的一局
    game: object = None           # 所在对局的键

    @property
    def key(self) -> tuple:
        return (self.guild, self.user)

    @property
    def puuid(self) -> str:
        return str(self.link.get("puuid") or "")

    def eligible(self) -> bool:
        return bool(self.puuid and self.channel and self.lol)


@dataclass
class Game:
    key: object
    platform: str
    game_id: int = 0              # 0 = 还不知道（富状态刚说"游戏中"，spectator 还没问到）
    mode: str = "poll"            # "poll" / "rich"
    members: set = field(default_factory=set)
    puuids: set = field(default_factory=set)      # spectator 的参赛名单
    started: float = 0.0
    start_epoch: float = 0.0      # 对局开始的 epoch 秒（找最近一局时用）
    next_poll: float | None = None
    lookups: int = 0
    inflight: bool = False
    ended: float | None = None
    attempts: int = 0
    next_fetch: float | None = None
    channels: dict = field(default_factory=dict)  # (服务器, 语音频道) → [用户]
    linked: set = field(default_factory=set)      # 结束时这一局里已绑定的人的 puuid
    queue_id: int = 0


@dataclass
class Job:
    kind: str                     # "spectator"（成员：要不要开局）/ "poll"（对局中：结束了没）/ "lookup"（富状态：找 gameId）/ "match"
    puuid: str = ""
    platform: str = ""
    member: tuple = ()
    game: object = None
    match_id: str = ""            # kind = match：要查的 match-v5 id；"" = 不知道 gameId，按 puuid 找最近一局
    start_epoch: float = 0.0      # 对局开始（epoch 秒；0 = 不知道 → 调用方用 age 推算）
    age: float = 0.0              # 状态机看到对局开始到现在过了多少秒


@dataclass
class Ready:
    game: Game
    match: dict
    timeline: dict | None
    channels: dict                # (服务器, 语音频道) → [用户 id]
    puuids: list                  # 这一局里已绑定的人


class Machine:
    def __init__(self, default_region: str = "na1"):
        self.default_region = default_region
        self.members: dict = {}
        self.games: dict = {}
        self.gave_up: list = []                 # 放弃的对局（调用方写日志）
        self._seq = itertools.count(1)

    # ---------------------------------------------------------------- 输入：Discord 推送
    def _member(self, guild, user, link: dict | None) -> Member | None:
        key = (str(guild), str(user))
        if not link or not link.get("puuid"):
            m = self.members.pop(key, None)                 # 解绑了：忘掉这个人（隐私：不留他的状态）
            if m is not None and m.game in self.games:
                self.games[m.game].members.discard(key)
            return None
        m = self.members.get(key)
        if m is None:
            m = self.members[key] = Member(str(guild), str(user), dict(link))
        else:
            m.link = dict(link)
        return m

    def voice(self, guild, user, channel, link: dict | None, now: float) -> None:
        """VOICE_STATE_UPDATE：channel = 现在所在的语音频道 id（离开语音 = "" / None）。"""
        m = self._member(guild, user, link)
        if m is None:
            return
        m.channel = str(channel or "")
        if m.channel:
            m.last_channel = m.channel
        self._reeval(m, now)

    def presence(self, guild, user, activities, link: dict | None, now: float) -> None:
        """PRESENCE_UPDATE：activities = [{name, type, state, details, application_id, start}]（main.act_dict）。"""
        m = self._member(guild, user, link)
        if m is None:
            return
        act = lol_activity(activities)
        was_lol, was_rich = m.lol, m.rich
        m.lol = act is not None
        m.rich = rich_phase(act)
        try:
            m.act_start = float((act or {}).get("start") or 0)
        except (TypeError, ValueError):
            m.act_start = 0.0
        if m.rich != "ingame":
            m.rich_done = False
        g = self.games.get(m.game) if m.game is not None else None
        if g is not None and g.ended is None:
            if g.mode == "rich" and was_rich == "ingame" and m.rich != "ingame":
                self._end(g, now)                            # 富状态：离开"游戏中" = 结束
            elif g.mode == "poll" and was_lol and not m.lol:
                g.next_poll = now                            # 轮询：英雄联盟消失 → 立刻问一次
            return
        if was_lol and not m.lol and m.puuid and m.next_check is not None:
            m.next_check = now                               # 英雄联盟消失：再问最后一次（之后 _reeval 不再排）
            m.oneshot = True
            return
        self._reeval(m, now)

    def _reeval(self, m: Member, now: float) -> None:
        if m.game is not None:
            return
        if m.eligible():
            if m.rich == "ingame" and not m.rich_done:      # 富状态"游戏中"（刚开局，或者打到一半才进语音）
                self._rich_start(m, now)
                return
            if m.rich:                                       # 有富状态：等它说"游戏中"，不轮询
                m.next_check = None
            elif m.next_check is None and not m.inflight:
                m.next_check = now                           # 刚满足条件：立刻问一次
        elif not m.oneshot:
            m.next_check = None

    def _rich_start(self, m: Member, now: float) -> None:
        key = ("pending", next(self._seq))
        g = self.games[key] = Game(key=key, platform=self._platform(m), mode="rich", started=now, next_poll=now)
        g.start_epoch = m.act_start / 1000.0              # activity 的 timestamps.start（epoch 毫秒）；0 = 不知道
        g.members.add(m.key)
        m.game, m.next_check = key, None

    def _platform(self, m: Member) -> str:
        from .riot import platform_of
        return platform_of(m.link.get("region"), self.default_region)

    # ---------------------------------------------------------------- 输出：要做的 Riot 请求
    def due(self, now: float) -> list:
        jobs: list = []
        asked: set = set()
        for g in list(self.games.values()):
            if g.inflight:
                continue
            if g.ended is None and now - g.started > GAME_MAX_S:
                self._end(g, now)
            if g.ended is None and g.next_poll is not None and g.next_poll <= now:
                who = self._asker(g)
                if who is None:
                    if g.mode == "rich" and not g.game_id:
                        self.games.pop(g.key, None)          # 人都走了（解绑）：这局不管了
                    continue
                kind = "lookup" if not g.game_id else "poll"
                if kind == "poll" and g.mode == "rich":
                    continue                                  # 富状态的对局知道 gameId 后不轮询
                g.inflight, g.next_poll = True, None
                jobs.append(Job(kind, puuid=who.puuid, platform=g.platform, game=g.key))
                asked.add(who.puuid)
            elif g.ended is not None and g.next_fetch is not None and g.next_fetch <= now:
                g.inflight, g.next_fetch = True, None
                from .riot import match_id_of
                who = self._asker(g, any_member=True)
                jobs.append(Job("match", puuid=who.puuid if who else next(iter(g.linked), ""), platform=g.platform, game=g.key,
                                match_id=match_id_of(g.platform, g.game_id) if g.game_id else "", start_epoch=g.start_epoch,
                                age=now - g.started))
        for m in self.members.values():
            if m.game is None and not m.inflight and m.next_check is not None and m.next_check <= now:
                m.next_check = None
                if m.puuid in asked:
                    continue
                asked.add(m.puuid)
                m.inflight = True
                jobs.append(Job("spectator", puuid=m.puuid, platform=self._platform(m), member=m.key))
        return jobs

    def _asker(self, g: Game, any_member: bool = False) -> Member | None:
        ms = [self.members[k] for k in sorted(g.members) if k in self.members]
        return ms[0] if ms else None

    # ---------------------------------------------------------------- 输入：Riot 的结果
    def on_spectator(self, job: Job, cur: dict | None, now: float) -> None:
        """cur = spectator-v5 的 CurrentGameInfo；None = 不在对局里（404）或查失败。"""
        if job.kind == "spectator":
            m = self.members.get(job.member)
            if m is None:
                return
            m.inflight = False
            m.oneshot = False
            if cur and cur.get("gameId"):
                self._start(cur, now, m)
            elif m.eligible() and not m.rich:
                m.next_check = now + SLOW_S
            else:
                m.next_check = None
            return
        g = self.games.get(job.game)
        if g is None:
            return
        g.inflight = False
        if job.kind == "lookup":
            g.lookups += 1
            if cur and cur.get("gameId"):
                self._identify(g, cur, now)
            elif g.ended is None:
                g.next_poll = now + RICH_RETRY_S if g.lookups < RICH_LOOKUPS else None
            return
        # poll
        if g.ended is not None:
            return
        if cur and int(cur.get("gameId") or 0) == g.game_id:
            self._attach(g, cur)
            g.next_poll = now + FAST_S
        else:
            self._end(g, now)

    def _game_key(self, cur: dict, fallback: str) -> tuple:
        plat = str(cur.get("platformId") or fallback).lower()
        return (plat, int(cur.get("gameId") or 0))

    def _start(self, cur: dict, now: float, m: Member) -> None:
        key = self._game_key(cur, self._platform(m))
        g = self.games.get(key)
        if g is None:
            g = self.games[key] = Game(key=key, platform=key[0], game_id=key[1], mode="poll", started=now)
            g.start_epoch = float(cur.get("gameStartTime") or 0) / 1000.0
            g.queue_id = int(cur.get("gameQueueConfigId") or 0)
        if g.ended is not None:
            return
        g.next_poll = now + FAST_S
        g.members.add(m.key)
        m.game = key
        self._attach(g, cur)

    def _identify(self, g: Game, cur: dict, now: float) -> None:
        """富状态的对局问到了 gameId：换成真正的键；同一局已经有了（队友先问到）→ 合并。"""
        key = self._game_key(cur, g.platform)
        real = self.games.get(key)
        self.games.pop(g.key, None)
        if real is None:
            g.key, g.platform, g.game_id = key, key[0], key[1]
            g.start_epoch = float(cur.get("gameStartTime") or 0) / 1000.0
            g.queue_id = int(cur.get("gameQueueConfigId") or 0)
            self.games[key] = real = g
        else:
            real.members |= g.members
            if g.ended is not None and real.ended is None:
                real.ended, real.next_fetch, real.mode = g.ended, g.next_fetch, g.mode
        for k in real.members:
            if k in self.members:
                self.members[k].game = key if real.ended is None else None
        if real.ended is None:
            self._attach(real, cur)

    def _attach(self, g: Game, cur: dict) -> None:
        """参赛名单里所有已绑定的人（任何服务器）挂到这一局上（组排），他们不再各自轮询。"""
        g.puuids = {str(p.get("puuid")) for p in cur.get("participants") or [] if isinstance(p, dict) and p.get("puuid")}
        for m in self.members.values():
            if m.puuid in g.puuids and m.game is None:
                m.game, m.next_check = g.key, None
                g.members.add(m.key)
            elif m.puuid in g.puuids and m.game == g.key:
                g.members.add(m.key)

    def _end(self, g: Game, now: float) -> None:
        if g.ended is not None:
            return
        g.ended = now
        g.attempts = 0
        g.next_fetch = now + MATCH_DELAYS[0]
        g.next_poll = None
        chans: dict = {}
        for k in sorted(g.members):
            m = self.members.get(k)
            if m is None:
                continue
            g.linked.add(m.puuid)
            ch = m.channel or m.last_channel
            if ch:
                chans.setdefault((m.guild, ch), []).append(m.user)
            m.game = None
            m.rich_done = m.rich == "ingame"
            m.next_check = (now + SLOW_S) if (m.eligible() and not m.rich) else None
        g.channels = chans

    def on_match(self, job: Job, match: dict | None, timeline: dict | None, now: float) -> Ready | None:
        g = self.games.get(job.game)
        if g is None:
            return None
        g.inflight = False
        if match and (match.get("info") or {}).get("participants"):
            self.games.pop(g.key, None)
            if not g.game_id:
                g.game_id = int((match.get("info") or {}).get("gameId") or 0)
            return Ready(g, match, timeline, dict(g.channels), sorted(g.linked))
        g.attempts += 1
        if g.attempts < len(MATCH_DELAYS):
            g.next_fetch = g.ended + MATCH_DELAYS[g.attempts]
        else:
            self.games.pop(g.key, None)
            self.gave_up.append(g)
        return None

    # ---------------------------------------------------------------- 给日志 / 测试看
    def snapshot(self) -> dict:
        return {"members": {f"{k[0]}/{k[1]}": {"eligible": m.eligible(), "rich": m.rich, "next": m.next_check,
                                                "game": m.game is not None} for k, m in self.members.items()},
                "games": [{"game_id": g.game_id, "mode": g.mode, "ended": g.ended is not None, "attempts": g.attempts,
                           "members": len(g.members)} for g in self.games.values()]}
