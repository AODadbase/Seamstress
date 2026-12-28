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
同一局只按其中一个人的 puuid 问。

**战报发到哪里（REVIEW-1 B2）**——对局结束时，对每个挂在这局上的 Discord 用户（同一个人可能在几个服务器里都绑定了）：
1. 他**此刻**在某个语音频道里 → 发到这个频道（一个人同一时间只能在一个语音频道里，所以这也就是"他当前所在的服务器"）；
2. 否则，他在**结束前 `REPORT_WINDOW_S`（10 分钟）内**离开过某个语音频道 → 发到最后离开的那个（同样只取他最近待过的那一个服务器）；
3. 都不是（这局根本没进语音、或者早就走了）→ 他**不触发**发送，也不算进"本局已绑定的人"。
"最后待过的频道"带离开时刻，只在它自己的服务器里有效，超过 `LAST_CHANNEL_TTL_S`（15 分钟）直接清掉，永远不会拿几天前的频道
（REVIEW-2 N2：挂在**还没结束**的对局上的人不清，等对局结束判定完再清）。
"结束前 10 分钟"的"结束"（REVIEW-2 N2）：轮询的对局 = 最后一次 spectator 确认这局还在打的时刻 + `FAST_S`（Riot 长时间出错、
很晚才发现结束时，窗口不会被出错的那段时间吃掉）；富状态 = 富状态说结束的时刻。
所有人都不满足 → 这局不查 match-v5、不发。每个语音频道发一份（中转按 match_id + 频道去重）。
同一个人结束前从服务器 G 的语音跳到 G2 的语音：按"此刻在哪就发哪"，G2 发他一份；G 里还在语音的队友照样触发 G 的那一份。

**Riot 出错（REVIEW-1 B1）**：只有 Riot 明确回 404 才算"不在对局里 / 对局结束"。5xx、连不上、429 重试用完 = `UNKNOWN`：
什么都不改，按原来的节奏再问（对局中 60 秒，没在对局里 10 分钟）；连续 `UNKNOWN` 超过 `UNKNOWN_MAX_S`（30 分钟）才放弃
（对局 → `gave_up`，reason = "unknown"，调用方写日志）。

对局结束后按结束时刻 + `MATCH_DELAYS`（20、40、70、120、240、480 秒；云端 env MATCH_DELAYS 可调）查 match-v5（+ timeline），拿到就返回 `Ready`；
`MATCH_DELAYS` 全是 404（斗魂再加 `ARENA_TAIL`）→ 放弃（`on_match` 返回 None，`gave_up` 里记下，调用方写日志）；查的时候 Riot 出错不算次数，60 秒后再查（同样 30 分钟上限）。
同一局（平台 + gameId）6 小时内只交出一次 `Ready`（富状态下两个队友各自没问到 gameId 时会各查一遍，REVIEW-1 建议 3）。

云顶之弈（TFT）也挂在英雄联盟客户端下面：富状态文字里有 TFT / 云顶 → 当成没在玩英雄联盟（spectator-v5 查不到它，白花请求）。
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

SLOW_S = 600.0                 # 满足条件、还没进对局：每 10 分钟问一次 spectator
FAST_S = 60.0                  # 在对局里：每 60 秒问一次，直到查不到
# 对局结束后这些时刻查 match-v5（拿到就停）。2026-12-20 George「打完很久才播」：以前是 60、120、240、480——第一次就要等 1 分钟，
# Riot 常在结束后 30–90 秒出详情，结果多等一轮到 2 分钟。现在前面密一些；每局最多多查 2 次，个人密钥额度见 cloudbot/README
MATCH_DELAYS = (20.0, 40.0, 70.0, 120.0, 240.0, 480.0)
RICH_RETRY_S = 60.0            # 富状态说"游戏中"但 spectator 还没有这局（载入中）：隔这么久再问
RICH_LOOKUPS = 5
GAME_MAX_S = 2 * 3600.0        # 一局最长算 2 小时：超过还没结束 → 当它结束了（防止某个状态卡住一直轮询）
UNKNOWN_MAX_S = 30 * 60.0      # Riot 连续出错（不是 404）这么久才放弃
MATCH_RETRY_S = 60.0           # 查 match-v5 时 Riot 出错：隔这么久再查（不算次数）
REPORT_WINDOW_S = 10 * 60.0    # 结束前这么久之内还在语音里的人才算"在语音里打的"
LAST_CHANNEL_TTL_S = 15 * 60.0 # 离开语音超过这么久：忘掉他最后待过的频道
DELIVERED_KEEP_S = 6 * 3600.0  # 同一局只交出一次 Ready
NL_WAIT_S = 90.0         # 没人听的对局：等这么久看队友那份有没有人听，再写「播报结果：no_listener」
# 方案甲（2026-12-19）：Riot 不给对局详情的模式（海克斯大乱斗 403）→ 去中转取客户端交的语音素材（vr）。
# 时间线（PM 条件 3）：发现结束（富状态 = 当场；轮询 ≤ FAST_S）→ +VR_FIRST_S 第一次取 → 之后每 VR_RETRY_S 再取，共 VR_TRIES 次
# （最后一次在发现结束后 85 秒）→ 合成 + 进频道几秒。客户端结算后几秒到几十秒内发战报，所以一般第一、二次就取到；
# 最坏（轮询晚 60 秒发现 + 第 6 次才取到）≈ 结束后 150 秒（有中转通知时不靠轮询，见 NUDGE_GAPS）。取不到 → 安静放弃。
ARENA_QUEUES = frozenset({1700, 1710, 1750})   # 斗魂（小队名次另算）：不走语音素材这一路
# 斗魂：match-v5 要整场 8 个小队打完才有。结束一般由 spectator 确认，但早出局的人开了下一局时，按他的 puuid 问到的是新的一局，
# 旧的那局只能当结束处理——其他小队可能还在打，所以斗魂的 match-v5 在 MATCH_DELAYS 之后再稀疏地查到结束后 30 分钟
ARENA_TAIL = (720.0, 960.0, 1200.0, 1500.0, 1800.0)
VR_FIRST_S = 10.0
VR_RETRY_S = 15.0
VR_TRIES = 6
# 快速播报（George 2026-12-20「打完很久才播」，PM 裁决 RULING-voice-delay.md）：其他队列以前一律等 match-v5（发现结束后 60 秒
# 才第一次查，Riot 常要 1–3 分钟才出详情），开口常在结束后 1.5–3 分钟。现在（fast=True，云端 VOICE_FAST 默认开）：
# - 发现结束后和海克斯大乱斗一样按 VR_FIRST_S / VR_RETRY_S 取软件交的素材，取到就念——**只抢语音**；
# - match-v5 照原来的节奏查、照常发文字战报，只是素材已经念出来的服务器不再念第二遍（Machine.mark_voiced / was_voiced）；
# - 取不到（没人开着软件 / 旧版本 / 国内连不上中转）= 和以前完全一样。
# 中转收到素材时经 /cloud/jobs 推一条通知（nudge）：对局还没判结束 → 立刻问一次 spectator（最多 NUDGE_GAPS 这几次，
# 不信客户端，结束由云端自己确认）；已经结束 → 立刻去取。通知只认正在跟踪的对局，别的丢掉。
NUDGE_GAPS = (0.0, 20.0, 40.0)   # 通知后第几秒问 spectator（spectator 有时比真正结束晚二三十秒才查不到）；之后回到 FAST_S 的轮询


class _Unknown:
    """Riot 这次没有给出确定的答案（5xx / 连不上 / 429 重试用完）。和 None（= 404，确定没有）区分开。"""
    def __repr__(self):
        return "UNKNOWN"

    def __bool__(self):
        return False


UNKNOWN = _Unknown()


class _Forbidden:
    """match-v5 回 403（密钥查进行中对局正常）：Riot 不开放这一局的详情。on_match 收到它 → 改去中转取语音素材。"""
    def __repr__(self):
        return "FORBIDDEN"

    def __bool__(self):
        return False


FORBIDDEN = _Forbidden()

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
# 云顶之弈 / 其他不是峡谷类对局的模式（同一个 Riot 客户端、同一个 Discord activity）：spectator-v5（LoL）查不到，忽略
NOT_LOL_RE = re.compile(r"teamfight|\btft\b|云顶|雲頂|전략적 팀 전투|チームファイト|combate tático|combates tácticos", re.I)


def lol_activity(activities) -> dict | None:
    """在线状态里英雄联盟那一项（dict：name / type / state / details / application_id / start）；没有 → None。"""
    for a in activities or ():
        if not isinstance(a, dict):
            continue
        name = str(a.get("name") or "").strip().lower()
        if name in LOL_NAMES or str(a.get("application_id") or "") in LOL_APP_IDS:
            if NOT_LOL_RE.search(" ".join(str(a.get(k) or "") for k in ("state", "details"))):
                return None                     # 云顶之弈：不是英雄联盟对局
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
    joined_at: float = 0.0        # 进 channel 的时刻
    last_channel: str = ""        # 最后离开的语音频道（只在这个服务器里；结束前 10 分钟内离开的才用，15 分钟后清掉）
    left_at: float | None = None  # 离开 last_channel 的时刻
    seen_at: float = 0.0          # 最后一次确认他在语音里的时刻（重连后才发现他走了：left_at 用这个，REVIEW-2 R5）
    unknown_since: float | None = None   # spectator 连续"不确定"从什么时候开始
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
    linked: set = field(default_factory=set)      # 结束时这一局里已绑定、且触发了发送（在语音里）的人的 puuid
    queue_id: int = 0
    unknown_since: float | None = None            # Riot 连续"不确定"从什么时候开始
    last_alive: float | None = None               # REVIEW-2 N2：spectator 最后一次确认这局还在打的时刻（轮询的对局）
    reason: str = ""                              # 放弃的原因："no_match"（MATCH_DELAYS 全 404）/ "unknown"（Riot 一直出错）/ "no_vr"（没取到语音素材）
    roster: dict = field(default_factory=dict)    # 方案甲：spectator 的参赛名单 {puuid: {champ, name, team}}（只在内存里）
    vr: bool = False                              # 方案甲：这一局不查 match-v5，去中转取语音素材
    vr_tries: int = 0
    vr_done: set = field(default_factory=set)     # 方案甲：已经取到素材的服务器（多个服务器时其余的接着取）
    vr_only: bool = False                         # True = Riot 不给详情（2400 / 403）：只靠素材，不查 match-v5
    next_vr: float | None = None                  # 下一次去中转取素材的时刻（和 next_fetch 分开：快速播报时两边都在走）
    vr_seen: dict = field(default_factory=dict)   # 快速播报：{服务器: 素材}（match-v5 到了比对名次 / MVP，只记日志）
    hinted: float | None = None                   # 中转通知"素材到了"的时刻（第一次）
    nudges: int = 0                               # 通知触发的 spectator 查询已经排了几次（≤ len(NUDGE_GAPS)）
    nudging: bool = False                         # 下一次 poll 是通知触发的（查到还在 → 不更新 last_alive）
    left_at: float | None = None                  # 斗魂：第一个人富状态里「游戏中」消失的时刻（小队早出局离开）
    left_by: dict = field(default_factory=dict)   # 斗魂：{成员键: 他离开游戏的时刻}（一个服务器里两个小队各算各的）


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
    guilds: tuple = ()            # kind = vr：去哪几个服务器取语音素材
    nudge: bool = False           # kind = poll：中转通知触发的这一次


@dataclass
class Ready:
    game: Game
    match: dict
    timeline: dict | None
    channels: dict                # (服务器, 语音频道) → [用户 id]
    puuids: list                  # 这一局里已绑定的人
    vr: dict | None = None        # 方案甲：{服务器: 规整后的语音素材}（这时 match = None）
    vr_seen: dict | None = None   # 快速播报：{服务器: 素材}（和 match-v5 比对名次 / MVP，只记日志）


class Machine:
    def __init__(self, default_region: str = "na1", vr_queues=frozenset({2400}), vr_on: bool = True, fast: bool = False,
                 match_delays=None):
        self.default_region = default_region
        self.vr_queues = frozenset(vr_queues or ())
        self.vr_on = bool(vr_on)                  # 云端不念（VOICE=0）→ 不去取素材（取了就删，别白白吃掉）
        self.vr_fast = bool(fast)                 # 快速播报：其他队列也先取素材（只抢语音，match-v5 照常），见 NUDGE_GAPS 上面
        self.match_delays = tuple(match_delays or MATCH_DELAYS)
        self.voiced: dict = {}                    # 快速播报：(平台, gameId) → (时刻, {已经用素材念出来的服务器})
        self.members: dict = {}
        self.games: dict = {}
        self.gave_up: list = []                 # 放弃的对局（调用方写日志；Game.reason）
        self.no_listener: list = []             # 结束时谁都不在语音里、这一局不发的对局的队列号（调用方写「播报结果：no_listener」）
        self.no_material: list = []             # 只靠素材的对局里没等到素材的频道（每个一项：队列号；调用方写「播报结果：no_material」）
        self._unheard: dict = {}                # (平台, 对局) → 时刻：同一局几个人的 Game 只记一次 no_listener
        self._heard: dict = {}                  # (平台, 对局) → 时刻：结束时有人在语音里的对局（有自己的频道结果行）
        self._nl_wait: dict = {}                # (平台, 对局) → (时刻, 队列号)：没人听、等队友那份有没有人听再写 no_listener
        self.delivered: dict = {}               # (平台, gameId) → 交出 Ready 的时刻（同一局只交一次）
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

    def voice(self, guild, user, channel, link: dict | None, now: float, left_at: float | None = None) -> None:
        """VOICE_STATE_UPDATE：channel = 现在所在的语音频道 id（离开语音 = "" / None）。
        left_at：真正离开的时刻不是 now 时（重连后才发现他走了）由调用方给出。"""
        m = self._member(guild, user, link)
        if m is None:
            return
        new = str(channel or "")
        if m.channel and not new:                            # 离开语音：记下离开的频道和时刻（B2：带时间戳，只在这个服务器里）
            m.last_channel, m.left_at = m.channel, (now if left_at is None else min(now, left_at))
        elif new and new != m.channel:
            m.joined_at = now
        if new:
            m.last_channel, m.left_at = "", None             # 在语音里：用 channel，不看 last_channel
            m.seen_at = now
        m.channel = new
        self._reeval(m, now)

    def left_voice_except(self, guild, present, now: float, blind_since: float | None = None) -> list:
        """S5：Gateway 重连后（新的 READY + GUILD_CREATE）：这个服务器里状态机以为在语音、但现在不在 present（用户 id 集合）里的人
        → 当成离开了语音。返回这些人的用户 id。
        REVIEW-2 R5：离开时刻不是 now（那是重连的时刻），而是最后一次确认他还在语音里的时刻：他自己的 seen_at，
        和 blind_since（断线 / 服务器 unavailable 的时刻：在那之前没收到他离开的事件 = 他那时还在）里较晚的那个。"""
        gone = []
        for m in list(self.members.values()):
            if m.guild == str(guild) and m.channel and m.user not in present:
                gone.append(m.user)
                t = max(m.seen_at, m.joined_at, blind_since or 0.0)
                self.voice(m.guild, m.user, "", m.link, now, left_at=t)
        return gone

    def in_game(self, guild, user) -> bool:
        m = self.members.get((str(guild), str(user)))
        return bool(m is not None and m.game is not None)

    def presence(self, guild, user, activities, link: dict | None, now: float) -> None:
        """PRESENCE_UPDATE：activities = [{name, type, state, details, application_id, start}]（main.act_dict）。"""
        m = self._member(guild, user, link)
        if m is None:
            return
        if m.channel:
            m.seen_at = now                                  # 连接正常、没收到离开事件 → 他此刻还在语音里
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
                if g.queue_id in ARENA_QUEUES and g.game_id:
                    # 斗魂（George 2026-12-20）：小队出局后离开游戏 ≠ 整场结束（其他小队可能还要打很久，match-v5 要整场打完才有）。
                    # 当场判结束的话，MATCH_DELAYS 跑完（480 秒）整场还没完就放弃，这一局完全不念 → 改成用 spectator 确认整场结束
                    g.mode = "poll"
                    if g.left_at is None:
                        g.left_at = now
                    g.left_by.setdefault(m.key, now)
                    self._burst(g, now)
                else:
                    self._end(g, now)                        # 富状态：离开"游戏中" = 结束
            elif g.mode == "poll" and ((was_lol and not m.lol) or (was_rich == "ingame" and m.rich != "ingame")):
                g.next_poll = now                            # 轮询：英雄联盟消失 / 富状态离开「游戏中」→ 立刻问一次
                if g.left_at is not None and was_rich == "ingame" and m.rich != "ingame":
                    g.left_by.setdefault(m.key, now)         # 斗魂：另一个小队的人也离开了（可能是最后一队 = 整场结束）
                    self._burst(g, now)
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
    def _flush_unheard(self, now: float) -> None:
        """没人听的对局：等 NL_WAIT_S，同一局再没有别的 Game 在跟（队友那份）→ 交出过、或队友那份结束时有人在听（它自己写频道结果）
        就不写，否则写 no_listener。"""
        if not self._nl_wait:
            return
        live = {(str(g.platform).lower(), int(g.game_id or 0)) for g in self.games.values() if g.game_id}
        for k, (t, q) in list(self._nl_wait.items()):
            if now - t < NL_WAIT_S or (k in live and now - t < DELIVERED_KEEP_S):
                continue
            self._nl_wait.pop(k, None)
            if k not in self.delivered and k not in self._heard:
                self.no_listener.append(q)
        for k, t in list(self._heard.items()):
            if now - t > DELIVERED_KEEP_S:
                self._heard.pop(k, None)

    def due(self, now: float) -> list:
        self._flush_unheard(now)
        jobs: list = []
        asked: set = set()
        pending_chans: set = set()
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
                jobs.append(Job(kind, puuid=who.puuid, platform=g.platform, game=g.key, nudge=kind == "poll" and g.nudging))
                g.nudging = False
                asked.add(who.puuid)
            elif g.ended is not None and g.vr and g.next_vr is not None and g.next_vr <= now:
                g.inflight, g.next_vr = True, None
                jobs.append(Job("vr", platform=g.platform, game=g.key, match_id=str(g.game_id),
                                guilds=tuple(sorted({c[0] for c in g.channels} - g.vr_done))))
            elif g.ended is not None and g.next_fetch is not None and g.next_fetch <= now and not g.vr_only:
                if not g.game_id and set(g.channels) & pending_chans:
                    g.next_fetch = now + 30.0                 # 建议 3：同频道的另一份 pending 正在查：等它查到就并进去
                    continue
                if not g.game_id:
                    pending_chans |= set(g.channels)
                g.inflight, g.next_fetch = True, None
                from .riot import match_id_of
                who = self._asker(g, any_member=True)
                jobs.append(Job("match", puuid=who.puuid if who else next(iter(g.linked), ""), platform=g.platform, game=g.key,
                                match_id=match_id_of(g.platform, g.game_id) if g.game_id else "", start_epoch=g.start_epoch,
                                age=now - g.started))
        for m in self.members.values():
            if m.left_at is not None and now - m.left_at > LAST_CHANNEL_TTL_S and m.game is None:
                m.last_channel, m.left_at = "", None         # B2：离开语音 15 分钟以上 → 忘掉（N2：还在对局里的等结束判定完）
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
    def on_spectator(self, job: Job, cur, now: float) -> None:
        """cur = spectator-v5 的 CurrentGameInfo；None = 不在对局里（Riot 明确 404）；UNKNOWN = 这次查失败（5xx / 连不上 / 429 用完）。"""
        if job.kind == "spectator":
            m = self.members.get(job.member)
            if m is None:
                return
            m.inflight = False
            if cur is UNKNOWN:                               # B1：不确定 → 什么都不改，按原节奏再问
                if m.unknown_since is None:
                    m.unknown_since = now
                if now - m.unknown_since > UNKNOWN_MAX_S:
                    m.unknown_since, m.oneshot = None, False # 30 分钟都不确定：最后一次检查不做了，回到普通节奏
                if m.oneshot:
                    m.next_check = now + FAST_S
                elif m.eligible() and not m.rich:
                    m.next_check = now + SLOW_S
                else:
                    m.next_check = None
                return
            m.unknown_since = None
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
        if cur is UNKNOWN:                                   # B1：不确定 ≠ 结束
            if g.unknown_since is None:
                g.unknown_since = now
            if g.ended is not None:
                return
            if now - g.unknown_since > UNKNOWN_MAX_S:
                if job.kind == "lookup":
                    g.next_poll = None                       # 富状态：不再找 gameId（结束时按 puuid 找最近一局）
                else:
                    self._give_up(g, now, "unknown")
                return
            g.next_poll = now + (RICH_RETRY_S if job.kind == "lookup" else FAST_S)
            if job.kind == "poll" and g.nudges and g.hinted is not None and g.nudges < len(NUDGE_GAPS):
                g.next_poll = max(now, g.hinted + NUDGE_GAPS[g.nudges])   # 通知后的这几次：出错也按通知的节奏接着问
                g.nudges += 1
                g.nudging = True
            return
        g.unknown_since = None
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
            if g.nudges and g.hinted is not None and g.nudges <= len(NUDGE_GAPS):
                # 通知说素材到了，spectator 却还说在打：可能只是 spectator 晚几十秒才更新。不更新 last_alive（否则软件结算后
                # 写的素材会被当成"结束前写入"丢掉），隔一会儿再问；问完 NUDGE_GAPS 还在 → 回到普通轮询（那时照常更新 last_alive，
                # 对局中伪造的包仍会被丢掉）
                if g.nudges < len(NUDGE_GAPS):
                    g.next_poll = max(now, g.hinted + NUDGE_GAPS[g.nudges])
                    g.nudging = True
                else:
                    g.next_poll = now + FAST_S                   # 问完了还在：回到普通轮询（下一次起照常更新 last_alive）
                g.nudges += 1
                return
            g.last_alive = now
            g.next_poll = now + FAST_S
        else:
            self._end(g, now)
            if cur and cur.get("gameId"):
                # 问到的是这个人的另一局（早出局后开了下一把）：旧局照常结束、等数据，新局马上开始跟踪，两边互不覆盖
                who = next((x for x in self.members.values() if x.puuid == job.puuid and x.game is None), None)
                if who is not None and who.eligible():
                    self._start(cur, now, who)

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
        if g.ended is not None:                             # S6：这局已经结束、在等 match-v5 → 别把他挂住，按普通节奏接着检测
            m.next_check = (now + SLOW_S) if (m.eligible() and not m.rich) else None
            return
        g.next_poll = now + FAST_S
        g.last_alive = now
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
            g.last_alive = now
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
        parts = [p for p in cur.get("participants") or [] if isinstance(p, dict) and p.get("puuid")]
        g.puuids = {str(p.get("puuid")) for p in parts}
        g.roster = {str(p["puuid"]): {"champ": int(p.get("championId") or 0), "team": int(p.get("teamId") or 0),
                                      "name": str(p.get("riotId") or p.get("summonerName") or "")}
                    for p in parts if not p.get("bot")}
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
        g.next_fetch = now + self.match_delays[0]
        g.next_poll = None
        g.nudging = False
        by_user: dict = {}
        for k in sorted(g.members):
            m = self.members.get(k)
            if m is None:
                continue
            by_user.setdefault(m.user, []).append(m)
            m.game = None
            # 斗魂早出局（left_at）：他早就离开了这一局，现在的「游戏中」是下一局 → 不算这一局的，马上按富状态开始跟踪下一局
            m.rich_done = m.rich == "ingame" and m.key not in g.left_by
            m.next_check = (now + SLOW_S) if (m.eligible() and not m.rich) else None
            if not m.rich_done and m.rich == "ingame":
                self._reeval(m, now)
        # N2："结束前 10 分钟"从哪一刻往前算：轮询的对局 = 最后一次确认还在打 + 一个轮询间隔（Riot 长时间出错时，
        # 发现结束的 now 可能比真正结束晚很多）；富状态 = 富状态说结束的这一刻
        base = now
        if g.mode == "poll" and g.last_alive is not None:
            base = min(now, g.last_alive + FAST_S)
        if g.left_at is not None:
            base = min(base, g.left_at + FAST_S)             # 斗魂早出局：从他离开的时刻往前算（之后离开语音也照发文字）
        chans: dict = {}
        for user, ms in sorted(by_user.items()):
            pick = self.report_channel(ms, base)
            if pick is None:
                continue                                     # B2：这局没在语音里（或早就走了）→ 他不触发发送
            g.linked.add(pick[2])
            chans.setdefault((pick[0], pick[1]), []).append(user)
        g.channels = chans
        k = (str(g.platform).lower(), int(g.game_id or 0))
        if chans and k[1]:
            self._heard[k] = now                             # 这一局有人在听（这份 Game 自己会写频道结果）：别的那份不写 no_listener
        if not chans:                                        # 谁都不在语音里：不查、不发
            self.games.pop(g.key, None)
            for kk, t in list(self._unheard.items()):
                if now - t > DELIVERED_KEEP_S:
                    self._unheard.pop(kk, None)
            if not k[1]:
                self.no_listener.append(int(g.queue_id or 0))
            elif k not in self._unheard:                   # 同一局（队友各自的 Game）只记一次
                # 先不写：队友的 Game 可能还有人在听、正在等对局详情（第 2 轮 reviewer 小意见）。
                # _flush_unheard：同一局没人再跟、也没交出过 → 才写 no_listener；交出过（有人听到了）→ 不写
                self._unheard[k] = now
                self._nl_wait[k] = (now, int(g.queue_id or 0))
        elif self.vr_on and g.queue_id in self.vr_queues and g.game_id and g.roster:
            g.vr, g.vr_only, g.next_fetch = True, True, None # 方案甲：已知 Riot 不给详情的模式，不等 match-v5
            g.next_vr = now if g.hinted is not None else now + VR_FIRST_S
        elif self.vr_on and self.vr_fast and g.queue_id not in ARENA_QUEUES and g.game_id and g.roster:
            g.vr = True                                      # 快速播报：素材只抢语音，match-v5（next_fetch）照常
            g.next_vr = now if g.hinted is not None else now + VR_FIRST_S

    @staticmethod
    def report_channel(ms: list, now: float):
        """B2：同一个 Discord 用户在几个服务器里的 Member → (服务器, 语音频道, puuid) | None。
        现在在语音里 → 那个频道；否则结束前 REPORT_WINDOW_S 内离开的、最近离开的那个；都没有 → None。"""
        cur = [m for m in ms if m.channel]
        if cur:
            m = max(cur, key=lambda x: x.joined_at)
            return m.guild, m.channel, m.puuid
        recent = [m for m in ms if m.last_channel and m.left_at is not None and now - m.left_at <= REPORT_WINDOW_S]
        if recent:
            m = max(recent, key=lambda x: x.left_at)
            return m.guild, m.last_channel, m.puuid
        return None

    def _give_up(self, g: Game, now: float, reason: str) -> None:
        """放弃这一局（不发）：成员回到可检测状态，调用方从 gave_up 里写日志。"""
        g.reason = reason
        self.games.pop(g.key, None)
        self.gave_up.append(g)
        for k in g.members:
            m = self.members.get(k)
            if m is not None and m.game == g.key:
                m.game = None
                m.next_check = (now + SLOW_S) if (m.eligible() and not m.rich) else None
        self._release(g, now)

    def _release(self, g: Game, now: float) -> None:
        """S6：一局处理完（发了 / 放弃了）以后，名单里还空着没人排检查的人 → 马上可以再检测。"""
        for m in self.members.values():
            if (m.puuid in g.puuids and m.game is None and not m.inflight and m.next_check is None
                    and m.eligible() and not m.rich):
                m.next_check = now

    def on_match(self, job: Job, match, timeline: dict | None, now: float) -> Ready | None:
        """match = MatchDto；None = 404（还没有）；UNKNOWN = Riot 出错（不算次数）。"""
        g = self.games.get(job.game)
        if g is None:
            return None
        g.inflight = False
        if match is FORBIDDEN and self.vr_on and g.game_id and g.roster and g.queue_id not in ARENA_QUEUES:
            # 方案甲：Riot 不给这一局的详情 → 马上去中转取语音素材（快速播报已经念过的服务器不会再念：vr_done）
            g.vr, g.vr_only, g.vr_tries, g.next_vr, g.next_fetch = True, True, 0, now, None
            if {c[0] for c in g.channels} <= g.vr_done:
                self.games.pop(g.key, None)
                self._release(g, now)
            return None
        if match is FORBIDDEN:
            match = None                                     # 不知道 gameId / 没名单 / 斗魂：按 404 的节奏
        if match is UNKNOWN:
            if g.unknown_since is None:
                g.unknown_since = now
            if now - g.unknown_since > UNKNOWN_MAX_S:
                self._give_up(g, now, "unknown")
            else:
                g.next_fetch = now + MATCH_RETRY_S
            return None
        g.unknown_since = None
        info = (match or {}).get("info") or {} if isinstance(match, dict) else {}
        if info.get("participants"):
            self.games.pop(g.key, None)
            if not g.game_id:
                g.game_id = int(info.get("gameId") or 0)
            self._release(g, now)
            for k, (t, _c) in list(self.delivered.items()):
                if now - t > DELIVERED_KEEP_S:
                    self.delivered.pop(k, None)
            chans = {c: list(u) for c, u in g.channels.items()}
            linked = set(g.linked)
            seen = dict(g.vr_seen)
            # 建议 3：队友各自的 pending 富状态对局（没问到 gameId）也是这一局 → 并进来，不再各查一遍 match-v5
            pp = {str(p.get("puuid")) for p in info.get("participants") or [] if isinstance(p, dict)}
            for og in list(self.games.values()):
                if og.ended is None or og.game_id or og.inflight or not og.linked or not og.linked <= pp:
                    continue
                self.games.pop(og.key, None)
                linked |= og.linked
                seen.update(og.vr_seen)
                for c, us in og.channels.items():
                    chans.setdefault(c, [])
                    chans[c] += [u for u in us if u not in chans[c]]
            g.linked = linked
            dk = (str(info.get("platformId") or g.platform).lower(), int(info.get("gameId") or g.game_id or 0))
            if dk[1]:
                done = self.delivered.get(dk, (now, set()))[1]
                chans = {c: u for c, u in chans.items() if c not in done}
                if not chans:
                    return None                              # 建议 3：同一局已经交出过（队友那份 pending 也查到了它），频道也一样
                self.delivered[dk] = (now, done | set(chans))
            return Ready(g, match, timeline, chans, sorted(g.linked), vr_seen=seen or None)
        g.attempts += 1
        delays = self.match_delays + (ARENA_TAIL if g.queue_id in ARENA_QUEUES else ())
        if g.attempts < len(delays):
            g.next_fetch = g.ended + delays[g.attempts]
        else:
            self._give_up(g, now, "no_match")
        return None

    def on_vr(self, job: Job, got, now: float) -> Ready | None:
        """方案甲 / 快速播报：got = {服务器: 素材}（这次取到的）；None / {} / UNKNOWN = 这次一个都没取到。
        取到的服务器 → Ready(match=None, vr=got)（只念，不发文字）；还有服务器没取到 → 接着按节奏取（共 VR_TRIES 次）。
        vr_only（Riot 不给详情）：全取到或次数用完 → 这一局结束（一个都没取到 → reason = "no_vr"）。
        快速播报：素材只抢语音——这一局留着，match-v5 照原节奏查、照常发文字；真念出来的服务器由 CloudBot 记 mark_voiced，match-v5 那份不再念。"""
        g = self.games.get(job.game)
        if g is None:
            return None
        g.inflight = False
        got = {k: v for k, v in (got or {}).items() if k not in g.vr_done} if isinstance(got, dict) else {}
        ready = None
        if got:
            g.vr_done |= set(got)
            dk = (g.platform, int(g.game_id or 0))
            done = self.delivered.get(dk, (now, set()))[1]
            chans = {c: list(u) for c, u in g.channels.items() if c not in done and c[0] in got}
            if chans:
                if g.vr_only:
                    self.delivered[dk] = (now, done | set(chans))
                else:
                    # 快速播报：真念出来以后 CloudBot 才 mark_voiced（取到但没念成——没通过检查 / 人走了 / 合成失败——match-v5 照常念）
                    for k in {c[0] for c in chans}:
                        g.vr_seen[k] = (got[k] or {}).get("vr")
                ready = Ready(g, None, None, chans, sorted(g.linked), vr=dict(got))
        if {c[0] for c in g.channels} <= g.vr_done:
            g.vr = False                                     # 每个服务器都取到了
            if g.vr_only:
                self.games.pop(g.key, None)
                self._release(g, now)
            return ready
        g.vr_tries += 1
        if g.vr_tries < VR_TRIES:
            g.next_vr = now + VR_RETRY_S
            return ready
        g.vr = False
        if not g.vr_only:
            return ready                                     # 快速播报没等到：match-v5 照常（next_fetch 一直在走）
        if g.vr_done:
            self.games.pop(g.key, None)                      # 有的服务器念了，其余的没等到：结束（没等到的频道各写一行 no_material）
            for c in g.channels:
                if c[0] not in g.vr_done:                    # 取到素材的服务器自己写过结果（只靠素材的模式不记 mark_voiced）
                    self.no_material.append(int(g.queue_id or 0))
            self._release(g, now)
        else:
            self._give_up(g, now, "no_vr")
        return ready

    def mark_voiced(self, platform: str, game_id: int, guild: str, now: float) -> None:
        """快速播报：这一局在这个服务器已经用素材念出来了（CloudBot 在 speak 返回 ok / not_first 后调）→ match-v5 那份不再念。"""
        for k, (t, _gs) in list(self.voiced.items()):
            if now - t > DELIVERED_KEEP_S:
                self.voiced.pop(k, None)
        k = (str(platform).lower(), int(game_id or 0))
        self.voiced[k] = (now, self.voiced.get(k, (now, set()))[1] | {str(guild)})

    def was_voiced(self, platform: str, game_id: int, guild: str) -> bool:
        return str(guild) in self.voiced.get((str(platform).lower(), int(game_id or 0)), (0, set()))[1]

    def _burst(self, g: Game, now: float) -> None:
        """斗魂有人离开游戏：spectator 常比真正结束晚二三十秒才查不到，只问一次的话下一次要等 FAST_S（打到最后的小队结束判定
        晚 60 秒）→ 按 NUDGE_GAPS（0、20、40 秒）问，之后回到 FAST_S；和中转通知同一套机制（这几次查到还在不更新 last_alive）。
        每次有人离开最多多 2 次 spectator。正在问的那一次算第一次。"""
        g.hinted, g.nudges = now, 1
        if g.inflight:
            return
        g.next_poll = now
        g.nudging = True

    def nudge(self, guild: str, match_id: str, now: float) -> str:
        """中转通知：某服务器（guild）的某一局（match_id = gameId 字符串）有素材了。→ 做了什么（日志 / 测试用）：
        "" = 不是正在跟踪的对局（或这个服务器不在这局里），丢掉；"fetch" = 已结束，马上去取；"poll" = 还没判结束，马上问 spectator；
        "wait" = 已经在问 / 次数用完，不额外做。通知不带 puuid；同一局通知触发的 spectator 查询最多 len(NUDGE_GAPS) 次。"""
        if not self.vr_on or not str(match_id or "").isdigit():
            return ""
        gid = int(match_id)
        g = next((x for x in self.games.values() if x.game_id == gid), None)
        if g is None or g.queue_id in ARENA_QUEUES:
            return ""                                        # 斗魂不走素材这一路（软件也不交）
        guild = str(guild or "")
        guilds = {str(c[0]) for c in g.channels} if g.ended is not None else \
            {str(self.members[k].guild) for k in g.members if k in self.members}
        if guild not in guilds:
            return ""
        if g.hinted is None:
            g.hinted = now
        if g.ended is not None:
            if g.vr and guild not in g.vr_done and not g.inflight and (g.next_vr is None or g.next_vr > now):
                g.next_vr = now
                return "fetch"
            return "wait"
        if g.mode != "poll" or g.nudges:
            return "wait"                                    # 富状态：结束由富状态当场判；已经在按通知问了
        g.hinted, g.nudges = now, 1                          # 以第一次真正开始问的通知为准
        if g.inflight:
            return "poll"                                    # 正在问的这一次就算通知后的第一次（结果按通知的规则处理）
        g.next_poll = now
        g.nudging = True
        return "poll"

    # ---------------------------------------------------------------- 给日志 / 测试看
    def snapshot(self) -> dict:
        return {"members": {f"{k[0]}/{k[1]}": {"eligible": m.eligible(), "rich": m.rich, "next": m.next_check,
                                                "game": m.game is not None} for k, m in self.members.items()},
                "games": [{"game_id": g.game_id, "mode": g.mode, "ended": g.ended is not None, "attempts": g.attempts,
                           "members": len(g.members)} for g in self.games.values()]}
