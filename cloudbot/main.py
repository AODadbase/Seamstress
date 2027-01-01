"""云端机器人入口：python -m cloudbot.main（在仓库根目录；install.sh 装成 systemd 服务 seamstress-cloudbot）。

一条常驻的 Discord 网关连接（discord.py），意图：GUILDS、GUILD_VOICE_STATES、GUILD_PRESENCES（特权）、GUILD_MEMBERS（特权，
MEMBERS_INTENT=0 可关；关了以后只有缓存里的成员的在线状态收得到）。

- 语音状态 / 在线状态推送 → 先查绑定表（links.py，60 秒缓存）：**没绑定的人直接丢掉，不进状态机、不写日志**；
  绑定了的 → presence.Machine。
- 每 `TICK_S` 秒取一次 `Machine.due()`：Riot 请求在一条工作线程里排队（riot.py 自己限流 / 退避），结果喂回状态机。
- 日志（REVIEW-1 S3）：LOG_LEVEL=DEBUG 只作用于 cloudbot.*；discord.py（尤其 'discord.gateway'，DEBUG 时会把每个网关事件的
  完整 payload——包括没绑定的人的在线状态 / 语音状态——写进日志）和 urllib3（DEBUG 时记请求地址，里面有 puuid）固定 INFO 以上。
- 对局详情到了 → adapter.build_report → 每个语音频道：`discord_bot.bundle(dedup=True)` → 中转 /discord/post（Bot <官方 token>，
  按钮 / 交互 / 去重都由中转处理）→ 每人的图后补（/discord/players）→ 语音播报（voice.play_in，用这条常驻连接，不另开）。
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

if __package__ in (None, ""):                         # python cloudbot/main.py 也能跑
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "cloudbot"                          # noqa: A001

from . import adapter, config as config_mod, links as links_mod, presence, recent as recent_mod, riot as riot_mod  # noqa: E402

log = logging.getLogger("cloudbot")

TICK_S = 5.0
VOICE_DEADLINE_S = 40.0
# George 2026-12-20：通用规则是「只要还没开下一局（人也还在频道里），数据一到就照常念」——不念只看 next_game / left。
# 这里只是兜底上限（服务器停过 / Riot 长时间出错后隔很久突然念）。为什么是 45：斗魂早出局的小队，整场要等其他小队打完，
# match-v5 的重试尾巴拉到结束后 30 分钟（presence.ARENA_TAIL 最后一次 1800 秒；早出局的人开了下一局时，旧局「结束」≈ 他离开后不久），
# 再留 15 分钟余量，保证尾巴里拿到的数据还能念。
# 从「这一局对这位玩家结束」算（player_end_ms：斗魂早出局 = 他离开游戏的时刻）；env VOICE_FRESH_S 可调
VOICE_FRESH_S = 45 * 60.0
S4_TEXT_WAIT_S = 60.0          # 云端文字战报最早在结束后这么久才发：给开着软件的客户端先发（S4 让路），语音不等
POSTED, GUILD_POSTED = "posted", "guild_posted"
# 方案甲：语音素材的写入时刻早于"对局结束"这么多秒 → 当成伪造（对局中就写好的）不念。结束时刻按最后一次确认还在打算
# （偏早），富状态有几秒延迟，两台机器的时钟也有差：给 30 秒余量
VR_EARLY_S = 30
MY_CLAIM_KEEP_S = 2 * 3600.0     # 自己认领过的语音频道记多久（快速通道没念成，对局详情那条最晚在这之前来）
CLAIM_REUSE = ("connect_failed", "no_e2ee")   # 只有这些「还没出声就失败」的结果，下一条路才能复用自己的认领


def outcome(code: str, queue=0, path: str = "", end_ms=None) -> None:
    """每一局（每个要念的语音频道）最后一行固定格式的结果（2026-12-28，PM 要求）：
        播报结果：<原因码> 队列=<队列号> 路径=<match|vr|-> 结束后=<秒|?>
    只有原因码、队列号和秒数：不写玩家名、puuid、对局号、频道 / 服务器号、密钥。统计：
        journalctl -u seamstress-cloudbot | grep -oE "播报结果：[a-z0-9_]+" | sort | uniq -c
    原因码见 OUTCOME_CODES（ok 和 voice.play_in 的结果码之外）。"""
    log.info("播报结果：%s 队列=%s 路径=%s 结束后=%s", code, int(queue or 0), path or "-", late_s(end_ms) if end_ms else "?")


_log_outcome = outcome                 # _speak 里同名的局部函数要调到它


# 「播报结果」里 ok / not_first / busy / no_permission / timeout / connect_failed / no_e2ee / play_failed / no_opus / error 之外的原因码
VOICE_OFF_FILE = "voice_off.json"     # 关着语音的服务器（/语音 关），上一次已知值；权限 600，不进仓库、不进日志

OUTCOME_CODES = {
    "voice_off": "这个服务器用 /语音 关掉了语音播报（文字战报照发）",
    "no_listener": "对局结束时这一局绑定的人都不在机器人所在服务器的语音频道里",
    "riot_error": "Riot 连续 30 分钟出错（多半是密钥过期 / 没权限）",
    "no_data": "对局详情一直没出来",
    "no_material": "Riot 不给详情，也没有软件交的语音素材",
    "unreadable": "对局数据认不出来 / 战报生成出错",
    "practice": "训练模式 / 新手教程",
    "remake": "重开局",
    "vr_early": "语音素材写在对局结束前（不像软件发的）",
    "vr_bad": "语音素材和云端名单对不上",
    "no_channel": "语音频道不在机器人缓存里",
    "empty": "语音频道里没有真人了",
    "stale": "对局结束超过 VOICE_FRESH_S",
    "left": "这一局的人都离开了那个语音频道",
    "next_game": "这一局的人都进了下一局",
    "voiced": "这个服务器已经用软件交的素材念过",
    "no_azure": "服务器没配 Azure（只用听得懂的声音）",
    "no_clear_voice": "只有 espeak-ng，Azure 这次没念成或到了每日字数上限",
    "tts_failed": "语音合成出错",
    "skip": "这一局按规则不播（不计分 / 没人 / 模式），细分见 skip_*",
}


def late_s(end_ms) -> str:
    """对局结束到现在多少秒（日志用：看 VOICE_FRESH_S 设得合不合适）；不知道结束时刻 → "?"。"""
    return str(int(time.time() - end_ms / 1000.0)) if end_ms else "?"


def match_end_ms(match) -> int:
    """MatchDto → 对局结束的 epoch 毫秒（gameEndTimestamp；没有就 gameStartTimestamp + gameDuration 秒）；都没有 → 0。"""
    info = (match or {}).get("info") or {}
    try:
        end = int(info.get("gameEndTimestamp") or 0)
        if not end and info.get("gameStartTimestamp"):
            end = int(info["gameStartTimestamp"]) + int(info.get("gameDuration") or 0) * 1000
        return end
    except (TypeError, ValueError):
        return 0


def mono_ms(t: float) -> int:
    """time.monotonic() 的某一刻 → epoch 毫秒。"""
    return int((time.time() - max(0.0, time.monotonic() - t)) * 1000)


def player_end_ms(g, fallback_ms: int) -> int:
    """45 分钟兜底（VOICE_FRESH_S）从「这一局对这些玩家结束」算起（PM 2026-12-20）：斗魂早出局的小队 = 离开游戏的时刻
    （left_at），比整场结束早；其他 = fallback（match-v5 的 gameEndTimestamp / 状态机发现结束的时刻）。"""
    left = getattr(g, "left_at", None)
    if left is None:
        return fallback_ms
    mine = mono_ms(left)
    return min(mine, fallback_ms) if fallback_ms else mine


def squad_end(g, guild_id, users):
    """这一局对 users 这些人什么时候结束（time.monotonic）：斗魂里他们都早早离开了游戏（g.left_by）→ 他们中最后离开的那一刻
    （同一服务器两个小队各算各的，审查：别拿另一队的离开时刻）；否则 = 整场结束（g.ended）。"""
    left = getattr(g, "left_by", None) or {}
    ts = [left.get((str(guild_id), str(u))) for u in users or ()]
    if ts and all(t is not None for t in ts):
        return min(max(ts), g.ended) if g.ended is not None else max(ts)
    return g.ended


def vr_mismatch(rep, vr) -> str:
    """快速播报：先念的软件素材和随后到的 match-v5 战报比一比（PM 条件 3：只记日志，不纠正）。→ "" = 一致；否则原因（不带 puuid）。"""
    from seamstress import postgame as P
    if not isinstance(vr, dict) or not vr.get("p"):
        return ""
    try:
        order = [str(getattr(p, "puuid", "") or "") for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]
        mvp = next((str(getattr(p, "puuid", "") or "") for p in rep.players if getattr(p, "mvp", False)), "")
    except Exception:
        return ""
    mine = [p["u"] for p in sorted(vr["p"], key=lambda p: p["r"])]
    out = []
    if [u for u in order if u in set(mine)] != mine:
        out.append("名次")
    vm = next((p["u"] for p in vr["p"] if p.get("m")), "")
    if vm and vm != mvp:
        out.append("MVP")
    return "、".join(out)


def act_dict(a) -> dict:
    """discord.py 的 Activity → 状态机认的 dict（只取判断要用的几个字段）。"""
    start = None
    try:
        ts = getattr(a, "timestamps", None) or {}
        start = ts.get("start") if isinstance(ts, dict) else None
        if start is None and getattr(a, "start", None) is not None:
            start = a.start.timestamp() * 1000
    except Exception:
        start = None
    return {"name": str(getattr(a, "name", "") or ""), "type": int(getattr(getattr(a, "type", None), "value", 0) or 0),
            "state": str(getattr(a, "state", "") or ""), "details": str(getattr(a, "details", "") or ""),
            "application_id": str(getattr(a, "application_id", "") or ""), "start": start}


class CloudBot:
    def __init__(self, cfg: config_mod.Config, lib=None, riot=None, links=None, machine=None, poster=None, titles_get=None):
        self.cfg = cfg
        self.titles_get = titles_get or self._titles_get           # 离线称号：(pids) → 中转回的 JSON（测试里换成假的）
        if lib is None:
            import discord as lib
        self.lib = lib
        self.riot = riot or riot_mod.RiotClient(cfg.riot_key, limiter=riot_mod.RateLimiter(cfg.riot_limits))
        self.links = links or links_mod.LinkCache(cfg.relay_url, cfg.cloud_secret, off_file=os.path.join(
            (os.environ.get("STATE_DIRECTORY") or os.environ.get("HOME") or "/tmp").split(":")[0], VOICE_OFF_FILE))
        self.machine = machine or presence.Machine(cfg.default_region, getattr(cfg, "voice_relay_queues", frozenset({2400})),
                                                   vr_on=bool(cfg.voice), fast=bool(getattr(cfg, "voice_fast", True)),
                                                   match_delays=getattr(cfg, "match_delays", ()) or None)
        self.riot_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="riot")      # 一条线程：限流好算
        self.work_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="report")
        self._my_claims: dict = {}               # (服务器, 语音频道, 对局) → 时刻：这台云端自己认领过的（快速通道念失败后，对局详情那条还能念）
        self.vr_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vr")      # 方案甲：取素材不和合成抢线程
        self.poster = poster or self._post
        # /最近对战：中转经 WebSocket 推任务，Riot 请求和自动战报共用 riot_pool + 限流器（recent.py 说明了让路规则）
        self.recent = recent_mod.Recent(self.riot, self.riot_pool, self.work_pool,
                                        getattr(getattr(self.riot, "limiter", None), "limits", riot_mod.PERSONAL_LIMITS),
                                        budget=getattr(cfg, "recent_budget", None), max_count=getattr(cfg, "recent_max", 30))
        self.voice_lock: dict = {}
        self.s4_wait = S4_TEXT_WAIT_S
        self._ai_usage = None
        self.auth_failed = False
        self.spectator_ok = False                # 同一把密钥最近查进行中对局成功过（区分"密钥坏了"和"只有这一局 403"）
        self.tasks: set = set()                       # 建议 2：后台任务留着引用（asyncio 只弱引用任务，没人引用可能被回收）
        self.held_text: dict = {}                     # 快速播报没念成、留给对局详情的文字版：{对局 id: [(rep, 服务器, 频道, 频道 id, 稿子, 原因)]}
        self.details_pending: set = set()             # 正在跑对局详情那一路的对局 id（只在内存：重启时留着的文字版会丢）
        # REVIEW-2 R5：从什么时候开始"看不见"（断线 / 某个服务器 unavailable）。重连后才发现离开语音的人，离开时刻按这个算
        self.disconnected_at: float | None = None
        self.unavailable_at: dict = {}
        intents = lib.Intents.none()
        intents.guilds = True
        intents.voice_states = True
        intents.presences = True
        intents.members = bool(cfg.members_intent)
        self.client = lib.Client(intents=intents, chunk_guilds_at_startup=bool(cfg.members_intent))
        self._wire()

    # ---------------------------------------------------------------- Discord 事件
    def _wire(self) -> None:
        c = self.client

        @c.event
        async def on_ready():
            log.info("已连上 Discord：%s，%d 个服务器", c.user, len(c.guilds))
            cfg = self.cfg
            if cfg.voice:
                ai = [n for n, v in (("DeepSeek 写词", cfg.deepseek_key), ("Azure 配音", cfg.azure_key and cfg.azure_region)) if v]
                if cfg.silent:
                    log.warning("语音播报：没配 Azure（AZURE_SPEECH_KEY / AZURE_SPEECH_REGION），云端不会念，只发文字"
                                "（VOICE_CLEAR_ONLY=0 可改回用 espeak-ng 念，但中文基本听不懂）")
                else:
                    log.info("语音播报：%s", ("AI 版（" + " + ".join(ai) + "）") if cfg.ai_on else "经典版（espeak-ng）")
            for g in c.guilds:
                if getattr(g, "unavailable", False) and self.disconnected_at is not None:
                    self.unavailable_at.setdefault(str(g.id), self.disconnected_at)   # 恢复时离开时刻还按断线的时刻算
                await self.scan_guild(g)               # N1：还 unavailable 的服务器跳过，等 on_guild_available
            self.disconnected_at = None
            if not getattr(self, "_ticker", None):
                self._ticker = asyncio.ensure_future(self.tick_loop())
            if not getattr(self, "_jobs", None):
                self._jobs = asyncio.ensure_future(recent_mod.run_jobs(self.recent, cfg.relay_url, cfg.cloud_secret,
                                                                         on_note=self.on_note))

        @c.event
        async def on_disconnect():
            if self.disconnected_at is None:
                self.disconnected_at = time.monotonic()

        @c.event
        async def on_resumed():
            self.disconnected_at = None                # RESUME 成功：Discord 会补发断线期间的事件，不用重建

        @c.event
        async def on_guild_join(guild):
            await self.scan_guild(guild)

        @c.event
        async def on_guild_unavailable(guild):
            self.unavailable_at.setdefault(str(guild.id), time.monotonic())

        @c.event
        async def on_guild_available(guild):
            # N1：服务器从 unavailable 恢复（Discord 部分故障，或者 READY 之后迟到的 GUILD_CREATE）：这时才有它的语音 / 在线状态
            await self.scan_guild(guild)

        @c.event
        async def on_voice_state_update(member, before, after):
            if getattr(member, "bot", False):
                return
            link = await self.link_of(member.guild.id, member.id)
            if link is None:
                return                                  # 没绑定：不处理、不记日志
            ch = getattr(after, "channel", None)
            self.machine.voice(member.guild.id, member.id, getattr(ch, "id", "") or "", link, time.monotonic())
            # 进语音时顺手带上他现在的在线状态（之前的 PRESENCE_UPDATE 可能是在进语音之前来的）。
            # 建议 1：只在缓存里**有** activity 时才喂：MEMBERS_INTENT=0 时成员缓存里常常没有在线状态，空列表不代表他关了游戏，
            # 喂进去会把富状态的对局提前结束；真的关了游戏会有自己的 PRESENCE_UPDATE。
            acts = [act_dict(a) for a in getattr(member, "activities", ()) or ()]
            if acts:
                self.machine.presence(member.guild.id, member.id, acts, link, time.monotonic())

        @c.event
        async def on_presence_update(before, after):
            if getattr(after, "bot", False):
                return
            link = await self.link_of(after.guild.id, after.id)
            if link is None:
                return
            self.machine.presence(after.guild.id, after.id, [act_dict(a) for a in getattr(after, "activities", ()) or ()],
                                  link, time.monotonic())

    async def link_of(self, guild_id, user_id) -> dict | None:
        """绑定记录；没绑定 → None（之前绑定过、状态机里还有他 → 让状态机忘掉他）。"""
        links = self.links.peek(guild_id)
        if links is None:
            links = await asyncio.get_running_loop().run_in_executor(self.work_pool, self.links.get, guild_id)
        rec = links.get(str(user_id))
        if rec is None and (str(guild_id), str(user_id)) in self.machine.members:
            self.machine.voice(guild_id, user_id, "", None, time.monotonic())
        return rec

    async def scan_guild(self, guild) -> None:
        """启动 / 新加入服务器 / Gateway 完整重连（RESUME 失败后重新 READY，discord.py 会再调 on_ready）时：按 GUILD_CREATE 带来的
        voice_states / presences（discord.py 的缓存）重建这个服务器的状态（只看绑定了的）：
        语音频道里有的人 → 补上频道和在线状态；S5：状态机以为在语音、现在不在的人 → 当成离开了语音，再按缓存里的在线状态喂一次。
        REVIEW-2 N1：unavailable 的服务器（READY 里的空壳，没有频道）什么都不做——否则会把这个服务器里所有人当成离开了语音；
        它恢复时 discord.py 触发 on_guild_available，再扫。
        R6：和 on_voice_state_update 一样，缓存里没有 activity 就不喂在线状态（空列表不代表关了游戏，会提前结束富状态对局）。"""
        if getattr(guild, "unavailable", False):
            return
        gid = str(guild.id)
        blind = [t for t in (self.disconnected_at, self.unavailable_at.get(gid)) if t is not None]
        blind_since = min(blind) if blind else None
        present = set()
        for ch in list(getattr(guild, "voice_channels", ()) or ()) + list(getattr(guild, "stage_channels", ()) or ()):
            for m in list(getattr(ch, "members", ()) or ()):
                if getattr(m, "bot", False):
                    continue
                present.add(str(m.id))
                link = await self.link_of(guild.id, m.id)
                if link is None:
                    continue
                now = time.monotonic()
                self.machine.voice(guild.id, m.id, ch.id, link, now)
                acts = [act_dict(a) for a in getattr(m, "activities", ()) or ()]
                if acts:
                    self.machine.presence(guild.id, m.id, acts, link, now)
        for uid in self.machine.left_voice_except(guild.id, present, time.monotonic(), blind_since=blind_since):
            get = getattr(guild, "get_member", None)
            mem = get(int(uid)) if get else None
            rec = self.machine.members.get((gid, uid))
            acts = [act_dict(a) for a in getattr(mem, "activities", ()) or ()] if mem is not None else []
            if rec is not None and acts:
                self.machine.presence(guild.id, uid, acts, rec.link, time.monotonic())
        self.unavailable_at.pop(gid, None)

    # ---------------------------------------------------------------- 调度
    def on_note(self, note: dict) -> None:
        """中转经 /cloud/jobs 推来的通知（快速播报）：{"t": "vr", "guild": 服务器, "match": gameId}——这一局有软件交的素材了。
        只理会正在跟踪的对局（machine.nudge 判断），别的丢掉；不带 puuid。"""
        if not isinstance(note, dict) or note.get("t") != "vr":
            return
        what = self.machine.nudge(str(note.get("guild") or ""), str(note.get("match") or ""), time.monotonic())
        if what:
            log.info("对局 %s：中转说软件交了语音素材（%s）", note.get("match"), {"fetch": "马上去取", "poll": "马上确认对局结束",
                                                                       "wait": "已经在处理"}.get(what, what))

    async def tick_loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.warning("调度出错", exc_info=True)
            await asyncio.sleep(TICK_S)

    async def tick(self, now: float | None = None) -> list:
        """跑一轮到期的任务（测试可以直接调）。→ 这一轮发出去的 Ready。"""
        fixed = now is not None
        now = now if fixed else time.monotonic()
        loop = asyncio.get_running_loop()
        out = []
        jobs = self.machine.due(now)
        self._log_gave_up()                        # 在线状态事件里结束的对局（谁都不在语音里）也在这里写「播报结果」
        for job in [j for j in jobs if j.kind == "vr"] + [j for j in jobs if j.kind != "vr"]:   # 取素材不排在 Riot 请求（可能在等限流）后面
            if job.kind == "vr":                   # 方案甲：问中转，不占 Riot 线程
                got = await loop.run_in_executor(self.vr_pool, self.fetch_vr, job)
                t = now if fixed else time.monotonic()
                ready = self.machine.on_vr(job, got, t)
                if ready is not None:
                    out.append(ready)
                    if ready.vr is None:            # 详情那一路：交出的这一刻就算在跑（任务还没开始时核对也别补发留给它的文字）
                        self.details_pending.add(str(ready.game.game_id))
                    task = asyncio.ensure_future(self.deliver(ready))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)
                self._log_gave_up()
                continue
            res = await loop.run_in_executor(self.riot_pool, self.run_job, job)
            t = now if fixed else time.monotonic()
            if job.kind == "match":
                ready = self.machine.on_match(job, res[0], res[1], t)
                if ready is not None:
                    out.append(ready)
                    if ready.vr is None:            # 详情那一路：交出的这一刻就算在跑（任务还没开始时核对也别补发留给它的文字）
                        self.details_pending.add(str(ready.game.game_id))
                    task = asyncio.ensure_future(self.deliver(ready))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)
            else:
                self.machine.on_spectator(job, res, t)
            self._log_gave_up()
        return out

    def _log_gave_up(self) -> None:
        if self.cfg.voice:
            for q in self.machine.no_listener:
                outcome("no_listener", q, "-")
            for q in self.machine.no_material:
                outcome("no_material", q, "vr")
        self.machine.no_listener.clear()
        self.machine.no_material.clear()
        for g in self.machine.gave_up:
            voiced = any(self.machine.was_voiced(g.platform, g.game_id, c[0]) for c in g.channels)
            if self.cfg.voice:
                code = {"unknown": "riot_error", "no_vr": "no_material"}.get(g.reason, "no_data")
                for c in (g.channels or {(): None}):           # 按频道：有的服务器用素材念过（那边写过结果），其余照写
                    if not (c and self.machine.was_voiced(g.platform, g.game_id, c[0])):
                        outcome(code, g.queue_id, "vr" if g.reason == "no_vr" else "match")
            if g.reason == "unknown":
                log.warning("对局 %s（队列 %s）：Riot 连续 30 分钟出错（不是 404），放弃这一局", g.game_id or "?", g.queue_id)
            elif g.reason == "no_vr":
                log.info("对局 %s（队列 %s）：Riot 不给详情，中转里也没有软件交的语音素材（没人开着软件 / 旧版本），这一局不念",
                         g.game_id or "?", g.queue_id)
            elif voiced:
                log.warning("对局 %s（队列 %s）对局详情一直没出来，不发文字战报（语音已经用软件交的素材念过）",
                            g.game_id or "?", g.queue_id)
            else:
                log.warning("对局 %s（队列 %s）对局详情一直没出来（查到结束后 %d 分钟），放弃这一局的战报", g.game_id or "?", g.queue_id,
                            int(self.machine.match_delays[-1] / 60))
        self.machine.gave_up.clear()
        self._flush_held_text()

    def _flush_held_text(self) -> None:
        """留给对局详情的文字版（快速播报没念成）：这一局已经不在状态机里、详情那一路也没在跑（Riot 403 转成只靠素材后结束、
        放弃、详情读不出来）→ 补发（PM / reviewer 12-30：不许静默失败）。详情读出来时 deliver 自己会拿走，这里不看 delivered
        （只靠素材的那一路也会写 delivered，复审 7/10）。补发前 text_instead 还会查一次语音认领：已经有人念过就不发。"""
        if not self.held_text:
            return
        live = {str(int(g.game_id)) for g in self.machine.games.values() if g.game_id}
        for gid in list(self.held_text):
            if gid not in live and gid not in self.details_pending:
                for rep, guild, ch, cid, script, why in self.held_text.pop(gid):
                    log.info("对局 %s 没等到能用的对局详情，补发快速播报没念成的文字", gid)
                    self.text_later(rep, guild, ch, cid, script=script, why=why)

    def fetch_vr(self, job: presence.Job) -> dict:
        """方案甲：到中转取这一局在各服务器的语音素材（GET /cloud/voice_report，读一次即删）→ {服务器: {"vr": 规整后的包, "t": 写入毫秒}}。
        取不到 / 出错 → 那个服务器不在结果里（状态机按节奏再取）。日志里不写 puuid 和名次。"""
        from urllib.parse import urlencode

        import requests
        from seamstress import voice_relay
        out = {}
        for gid in job.guilds:
            try:
                q = urlencode({"guild": gid, "match": job.match_id, "v": 2})   # 新中转：有第 2 版（带数字）给第 2 版；旧中转忽略 v
                r = requests.get(self.cfg.relay_url + "/cloud/voice_report?" + q,
                                 headers={"Authorization": "Bearer " + self.cfg.cloud_secret}, timeout=4)
                if r.status_code == 404:
                    continue
                if r.status_code != 200:
                    log.info("取语音素材：中转回 %s", r.status_code)
                    continue
                body = r.json() or {}
                got = voice_relay.parse(body.get("vr"))
                t = body.get("t")
                t = int(t) if type(t) in (int, float) and t > 0 else 0
            except Exception as e:
                log.info("取语音素材失败（%s）", e.__class__.__name__)
                continue
            if got is None:
                log.info("对局 %s 的语音素材格式不对，丢掉", job.match_id)
                continue
            out[str(gid)] = {"vr": got, "t": t}
        return out

    def fetch_titles(self, rep) -> dict:
        """离线称号（offline-titles）：本队绑定者装备的名人堂称号 → {pid: 称号}（GET /cloud/titles，一次 ≤ 10 个）。
        只查绑定者（他们自己 /绑定 过），路人一律不查。中转没有这个接口 / 连不上 / 超时 / 回乱码 → {}（照发默认卡）。
        日志里不写 pid 和称号。"""
        from seamstress import fame, fame_catalog as FC
        from seamstress.friends import pid as pid_of
        bound = list(dict.fromkeys(pid_of(p.key) for p in rep.mine if p.key and p.key in (rep.bound or ())))[:10]   # 本队显示顺序，≤ 10
        if not bound or not self.cfg.relay_url or not self.cfg.cloud_secret:
            return {}
        try:
            body = self.titles_get(bound)
            got = body.get("titles") if isinstance(body, dict) else None
        except Exception as e:
            log.info("取离线称号失败（%s）", e.__class__.__name__)
            return {}
        if not isinstance(got, dict):
            return {}
        got = {str(k): str(v) for k, v in got.items() if str(k) in bound and isinstance(v, str) and FC.get(v)}
        return fame.merge_offline({}, got, {})

    def _titles_get(self, pids: list) -> dict | None:
        import requests
        r = requests.get(self.cfg.relay_url + "/cloud/titles", params={"pids": ",".join(pids)},
                         headers={"Authorization": "Bearer " + self.cfg.cloud_secret}, timeout=2)
        if r.status_code != 200:                       # 旧中转（404）/ 没开（501）/ 机密不对（403）：当作没有
            log.info("取离线称号：中转回 %s", r.status_code)
            return None
        return r.json()

    def run_job(self, job: presence.Job):
        """在 Riot 工作线程里：spectator → CurrentGameInfo | None（404）| UNKNOWN；
        match → (MatchDto | None（404）| UNKNOWN, TimelineDto | None)。
        B1：只有 Riot 明确 404 才是 None；5xx / 连不上 / 429 用完 / 密钥失效 / 其他异常一律 UNKNOWN（状态机按原节奏再问）。"""
        unknown = (presence.UNKNOWN, None) if job.kind == "match" else presence.UNKNOWN
        try:
            if job.kind == "match":
                mid = job.match_id
                if not mid and job.puuid:            # 富状态的对局没问到 gameId：找这个人在对局开始之后的最近一局
                    start = job.start_epoch or (time.time() - job.age - 300)
                    mid = self.riot.last_match_id(job.puuid, job.platform, start - 120)
                if not mid:
                    return None, None
                try:
                    m = self.riot.match(mid, job.platform)
                except riot_mod.RiotAuthError as e:
                    if "403" not in str(e) or not self.spectator_ok:
                        raise
                    # 同一把密钥查进行中对局是好的，只有这一局的详情 403：Riot 不开放这一局（某些轮换模式等），不是密钥问题。
                    # 方案甲：状态机改去中转取软件交的语音素材（取不到再按 404 的节奏放弃），不刷"密钥过期"的错误日志
                    log.warning("Riot 不给对局 %s 的详情（403，密钥查进行中对局正常）：可能是这个模式不开放数据，改用软件交的语音素材", mid)
                    return presence.FORBIDDEN, None
                if not m:
                    return None, None
                try:
                    tl = self.riot.timeline(mid, job.platform)
                except riot_mod.RiotUnavailable:
                    tl = None                        # 时间线拿不到：战报照发（adapter 只用对局详情）
                return m, tl
            got = self.riot.active_game(job.puuid, job.platform)
            self.auth_failed = False
            self.spectator_ok = True
            return got
        except riot_mod.RiotUnavailable:
            return unknown
        except riot_mod.RiotAuthError as e:
            if not self.auth_failed:
                if "403" in str(e):
                    # 403 不一定是过期：已批准的 Personal key 也会因为没有某个接口的权限被拒（2026-12 Riot 收紧了 Development / Personal key 的接口）
                    log.error("Riot 拒绝了这个请求（%s）：可能是开发密钥过期，也可能是这把密钥没有这个接口的权限。"
                              "到 developer.riotgames.com 你的应用页 › APIS 看有没有 MATCH-V5；换密钥：改 /etc/seamstress-cloudbot.env 的 "
                              "RIOT_API_KEY，再 sudo systemctl restart seamstress-cloudbot", e)
                else:
                    log.error("Riot 密钥无效或过期（%s）：在 /etc/seamstress-cloudbot.env 里换新的 RIOT_API_KEY，再 "
                              "sudo systemctl restart seamstress-cloudbot", e)
            self.auth_failed = True
            if job.kind != "match":
                self.spectator_ok = False
            return unknown
        except Exception:
            log.warning("Riot 请求出错", exc_info=True)
            return unknown

    # ---------------------------------------------------------------- 发战报 + 语音
    async def deliver(self, ready: presence.Ready) -> None:
        if ready.vr is not None:
            await self.deliver_vr(ready)
            return
        key = str(ready.game.game_id)
        self.details_pending.add(key)                       # 留给详情的文字版：这一路在跑，核对时先别补发
        try:
            await self._deliver(ready, key)
        finally:
            self.details_pending.discard(key)

    async def _deliver(self, ready: presence.Ready, key: str) -> None:
        loop = asyncio.get_running_loop()
        try:
            rep = await loop.run_in_executor(self.work_pool, adapter.build_report, ready.match, ready.timeline, ready.puuids,
                                             self.cfg.language, sorted({str(gid) for gid, _vc in (ready.channels or {})}))
        except Exception:
            log.warning("对局 %s 的战报生成出错", ready.game.game_id, exc_info=True)
            self._outcome_all(ready, "unreadable")
            return                                          # 详情读不出：留给详情的文字版不丢，下一轮核对时补发
        if rep is None:
            log.info("对局 %s 的数据认不出来，不发", ready.game.game_id)
            self._outcome_all(ready, "unreadable")
            return
        self.held_text.pop(key, None)                       # 详情读出来了：念不念 / 发不发文字都由这一路定（训练模式 / 重开局本来就不念）
        if rep.mode in ("PRACTICETOOL", "TUTORIAL"):
            self._outcome_all(ready, "practice")
            return
        try:                                                      # 离线称号：只加 rep.fame（整卡胶囊 / 皮肤），出错照发默认卡
            rep.fame = await loop.run_in_executor(self.work_pool, self.fetch_titles, rep)
        except Exception:
            log.warning("对局 %s 取离线称号出错", rep.game_id, exc_info=True)
        remake = bool((getattr(rep, "score8", None) or {}).get("remake"))
        match_ms = match_end_ms(ready.match)
        for gid, vr in sorted((ready.vr_seen or {}).items()):
            why = vr_mismatch(rep, vr)
            if why:
                log.info("对局 %s：服务器 %s 先念的软件素材和对局详情不一致（%s），不纠正", rep.game_id, gid, why)
        g0 = ready.game
        arena = g0.queue_id in presence.ARENA_QUEUES or getattr(rep, "mode", "") == "CHERRY"
        if arena and g0.left_at is not None:
            log.info("竞技场：对局 %s 玩家离开后 %d 秒数据才到", rep.game_id, int(time.monotonic() - g0.left_at))
        plat = g0.platform
        talk = self.cfg.voice and not remake                      # 建议 9：重开局不念
        if self.cfg.voice and remake:
            self._outcome_all(ready, "remake", match_end_ms(ready.match))
        jobs = []
        for (guild_id, channel_id), users in sorted(ready.channels.items()):
            if arena:
                users = self.squad_users(rep, guild_id, users)
            ended = squad_end(g0, guild_id, users)                # 这一频道的人这一局什么时候结束（斗魂早出局 = 他们离开游戏的时刻）
            end_ms = min(mono_ms(ended), match_ms) if (ended is not None and match_ms) else (
                mono_ms(ended) if ended is not None else match_ms)
            jobs.append((guild_id, channel_id, users, ended, end_ms))

        def skip(gid):
            return lambda: self.machine.was_voiced(plat, rep.game_id, gid)

        async def say(guild_id, channel_id, users, end_ms):
            if skip(guild_id)():
                return                                            # 快速播报已经用软件素材念过（那一路写过「播报结果」）：不再念、不再写
            try:                                                  # 语音出什么错都不能挡文字战报
                await self.speak(rep, guild_id, channel_id, users=users, end_ms=end_ms, skip_if=skip(guild_id))
            except Exception:
                log.warning("对局 %s 的语音播报出错", rep.game_id, exc_info=True)

        # S4：MATCH_DELAYS 提前到 20 秒后，云端可能比开着软件的客户端还早拿到数据。客户端发过的服务器云端要让路（dg 记号），
        # 所以云端文字一律不早于结束后 S4_TEXT_WAIT_S 秒（不管念不念）。离结束不到这么久的频道先全部念完，再按各自的时刻发文字；
        # 其他频道和以前一样先发再念。
        now = time.monotonic()
        early = [j for j in jobs if j[3] is not None and 0 <= now - j[3] < self.s4_wait]
        if talk:
            for guild_id, channel_id, users, _e, end_ms in early:
                await say(guild_id, channel_id, users, end_ms)
        early_keys = {(j[0], j[1]) for j in early}
        for guild_id, channel_id, users, ended, end_ms in sorted(jobs, key=lambda j: (j[0], j[1]) not in early_keys):
            if (guild_id, channel_id) in early_keys:
                wait = self.s4_wait - (time.monotonic() - ended)
                if wait > 0:
                    await asyncio.sleep(wait)
            try:
                res = await loop.run_in_executor(self.work_pool, self.poster, rep, channel_id, guild_id)
            except Exception:
                log.warning("对局 %s 的战报发送出错", rep.game_id, exc_info=True)
                res = ""
            if (guild_id, channel_id) in early_keys:
                continue
            # 2026-12-19：客户端（官方机器人模式）已经在这个服务器发过这一局 → 云端不发文字（不会有两份战报），但照样念：
            # 官方模式的客户端自己进不了语音，以前这里一起让路，结果开着软件反而没人念。重复念靠 voice_claim 去重。
            # 2026-12-28：文字战报没发出去、或这个频道已经有人发过，语音也照样念（以前跟着文字一起不念）。
            # 重复念靠 voice_claim（按 服务器 + 语音频道 + 对局 认领，谁先认领谁念），和文字发没发无关。
            if talk:
                # 快速播报：这个服务器已经用软件交的素材念出来了 → 只发文字（在 speak 里拿到锁之后再查一次，防两条路同时到）
                await say(guild_id, channel_id, users, end_ms)

    async def deliver_vr(self, ready: presence.Ready) -> None:
        """方案甲：Riot 不给详情的一局，用软件交的语音素材念（文字战报软件已经发了，云端不发）。
        名字 / 英雄只用开局时 spectator 的名单；素材没通过合理性检查 → 这个服务器不念（voice_relay.rebuild）。
        对局结束时刻：状态机发现结束的那一刻（真正结束最多早一个轮询间隔），时效照样按 VOICE_FRESH_S 查。"""
        from seamstress import voice_relay
        if not self.cfg.voice:
            return
        g = ready.game
        # 对局结束时刻（epoch 毫秒）：轮询的对局 = 最后一次确认还在打的时刻（真正结束在它之后一个轮询间隔内，按早的算，时效更严）；
        # 富状态 = 富状态说结束的时刻
        base = g.last_alive if (g.mode == "poll" and g.last_alive is not None) else g.ended
        end_ms = player_end_ms(g, mono_ms(base) if base is not None else 0)
        for (guild_id, channel_id), users in sorted(ready.channels.items()):
            item = (ready.vr or {}).get(str(guild_id)) or {}
            vr = item.get("vr")
            if not vr:
                if g.vr_only:                                  # 只能靠素材的模式：这个服务器没人交素材 → 不念（以前不写日志）
                    outcome("no_material", g.queue_id, "vr", end_ms)
                continue
            # 审查 S1：对局还没结束就写进来的包不是真软件发的（软件结算后才发）→ 不念。留 VR_EARLY_S 的余量
            if end_ms and item.get("t") and item["t"] < end_ms - VR_EARLY_S * 1000:
                log.info("对局 %s 的语音素材在对局结束前就写进来了，不念", g.game_id)
                if g.vr_only:                                  # 不是只靠素材的模式：后面还有对局详情，不算结局
                    outcome("vr_early", g.queue_id, "vr", end_ms)
                continue
            if not g.vr_only and not voice_relay.has_numbers(vr) and self.cfg.ai_on:
                # 只有第 1 版（旧中转 / 打不出第 2 版）而云端开着 AI 版：不拿经典版顶替，语音照旧交给 match-v5（AI 版）。
                # 海克斯大乱斗这类 Riot 不给详情的（vr_only）不在此列：交给 match-v5 等于不念，照今天一样用经典版
                log.info("对局 %s：只有第 1 版语音素材，云端开着 AI 版，语音交给对局详情", g.game_id)
                continue
            rep, why = voice_relay.rebuild(vr, g.roster, g.game_id, g.queue_id, linked=ready.puuids)
            if rep is None:
                log.info("对局 %s 的语音素材没通过检查（%s），不念", g.game_id, why)
                if g.vr_only:
                    outcome("vr_bad_" + why, g.queue_id, "vr", end_ms)
                continue
            no_mvp = bool((rep.score8 or {}).get("no_mvp"))
            if no_mvp and not g.vr_only:
                # MVP 对不上名单（PM 复核 1）：后面还有对局详情，那边名单全、MVP 准 → 交给它，不念缺 MVP 的版本
                log.info("对局 %s 的语音素材里 MVP 对不上名单，交给对局详情", g.game_id)
                continue
            if no_mvp:
                log.info("对局 %s 的语音素材里 MVP 对不上名单，念不点 MVP 的经典版", g.game_id)
            # 第 2 版素材带了击杀 / 死亡 / 助攻和八维分数 → 和平时一样可以走 AI 版；第 1 版只有编号 → 经典版；MVP 对不上 → 经典版
            try:                                           # 一个服务器出错不挡其余服务器（speak 已经写过 error）
                code = await self.speak(rep, guild_id, channel_id, users=users, end_ms=end_ms,
                                        classic=no_mvp or not voice_relay.has_numbers(vr),
                                        path="vr", emit=g.vr_only)
            except Exception:
                log.warning("对局 %s 的语音播报出错", g.game_id, exc_info=True)
                continue
            if code in ("ok", "not_first") and not g.vr_only:
                self.machine.mark_voiced(g.platform, g.game_id, guild_id, time.monotonic())

    def _outcome_all(self, ready, code: str, end_ms=None) -> None:
        """这一局每个要念的语音频道各写一行「播报结果」（deliver 提前结束时用）。"""
        if not self.cfg.voice:
            return
        g = ready.game
        for key in sorted((ready.channels or {}) or {(): None}):
            if key and self.machine.was_voiced(g.platform, g.game_id, key[0]):
                continue                                     # 快速播报已经念过、写过结果
            outcome(code, getattr(g, "queue_id", 0), "match", end_ms)

    def squad_users(self, rep, guild_id, users) -> list:
        """斗魂：「人都走了 / 都开了下一局就不念」只看战报里那个小队的人（同一频道里别的小队开了下一局不影响）。
        对不上（没有绑定信息）→ 原样返回。"""
        from seamstress import postgame as P
        try:
            squad = {str(getattr(p, "puuid", "") or "") for p in P.squad(rep)}
        except Exception:
            return users
        def puuid_of(u) -> str:
            m = self.machine.members.get((str(guild_id), str(u)))
            return m.puuid if m is not None else ""
        mine = [u for u in users if puuid_of(u) in squad]
        return mine or users

    def _post(self, rep, channel_id: str, guild_id: str = "") -> str:
        """一个语音频道发一份（和客户端同一个 bundle；中转按 match_id + 频道去重）。→ POSTED（发出去了）/ GUILD_POSTED（这个服务器里
        客户端已经发过：不发文字，但调用方照样念）/ ""（没发出去、或这个频道已经有人发过；2026-12-28 起调用方也照样念，去重交给 voice_claim）。
        S4：带 guild_id + skip_if_guild_posted：同一服务器里客户端已经发过这一局（中转记了 dg:<服务器>:<局>）→ 中转回
        {ok, dup: true, reason: "guild_posted"}，云端让路（不发文字；语音照常，见 deliver）。客户端结算时立刻发，云端最早结束后 60 秒，时序天然支持。"""
        from seamstress import commentary, discord_bot
        g = self.cfg.report_settings(channel_id, alias=self.guild_alias(guild_id))
        if g.get("comment_alias"):                         # /代称：只有这个服务器的战报换句（rep 的拷贝；别的服务器、语音都用原来那份）
            rep = commentary.with_alias(rep, g["comment_alias"])
        data = discord_bot.bundle(rep, g, None, dedup=True, player_images=False)
        if str(guild_id or "").isdigit():
            data["guild_id"] = str(guild_id)
        data["skip_if_guild_posted"] = True
        ok, err, info = discord_bot.post_info(g, data, players=lambda: discord_bot.player_pack(rep, g))
        if not ok:
            log.warning("对局 %s 的战报没发出去（%s）", rep.game_id, err)
            return ""
        if err == "duplicate":
            if info.get("reason") == "guild_posted":
                log.info("对局 %s 这个服务器里已经有软件发过了，云端不再发文字（语音照常）", rep.game_id)
                return GUILD_POSTED
            log.info("对局 %s 已经有人发到这个频道了，不重复发", rep.game_id)
            return ""
        log.info("对局 %s 的战报已发出", rep.game_id)
        if info.get("late"):
            ok2, err2 = discord_bot.upload_players(g, rep, info)
            if not ok2:
                log.info("每人图片补发失败（%s）", err2)
        return POSTED

    def stale(self, ch, guild_id, users, end_ms) -> str:
        """念之前的时效检查（PM 条件 2）→ 原因（不念）/ ""（照常念）：
        对局结束超过 VOICE_FRESH_S → "stale"；这一局的人都不在这个语音频道了 → "left"；他们都已经进了下一局 → "next_game"。
        「已开下一局」= 状态机已经在跟踪他的新一局（进了游戏内：富状态「游戏中」或 spectator 问到新的 gameId）。
        选英雄 / 排队 / 结算页不算，照常念。只用状态机已有的信息，不为这个多问 Riot（没有富状态、只靠轮询的人，
        新一局最晚一个 SLOW_S 轮询后才知道，这段时间里数据到了仍会念）。
        users = None（老调用方）→ 只看时间。"""
        if end_ms and time.time() - end_ms / 1000.0 > float(getattr(self.cfg, "voice_fresh_s", 0) or VOICE_FRESH_S):
            return "stale"
        if users is None:
            return ""
        here = {str(getattr(m, "id", "")) for m in getattr(ch, "members", ()) or () if not getattr(m, "bot", False)}
        still = [str(u) for u in users if str(u) in here]
        if not still:
            return "left"
        recs = [self.machine.members.get((str(guild_id), u)) for u in still]
        if all(r is not None and r.game is not None for r in recs):
            return "next_game"
        return ""

    async def text_instead(self, rep, guild_id, ch, channel_id, g=None, script=None, why: str = "setup") -> bool:
        """念不了（没配 Azure / 这次 Azure 失败）→ 把播报稿发成这个语音频道里的文字（George 2026-12-27「AI 说不出话」）。
        稿子：已经写好的（script）或经典版句子池台词（不调 DeepSeek，不占每日局数）。认领用单独的键（"txt-" + 对局），
        不占语音的认领：队友桌面端能念的照样念（reviewer：别让文字顶掉真语音）；云端重复发文字才去重。
        发之前先等 `voice_text_wait` 秒再只读查一次语音认领（`discord_bot.voice_peek`）：这一局这个频道已经有人念了 → 不发
        （PM：念过又发一遍文字、还说「没配好」是误导）。由 speak 放到后台任务里跑，不占语音锁。稿子里只有播报台词，原因码只进日志。
        why：setup = 没配 Azure；failed = 配了但这次没念成（说法不同）。VOICE_TEXT=0 关掉。任何错误只记日志。→ 发出去了没有。"""
        if not getattr(self.cfg, "voice_text", True) or not hasattr(ch, "send"):
            return False
        if not await self.voice_on(guild_id):              # /语音 关了（可能是留着的文字版，这期间管理员关的）：「念不了改发文字」也不发
            log.info("对局 %s 的「念不了改发文字」不发：服务器 %s 关了语音播报", getattr(rep, "game_id", "?"), links_mod.guild_tag(guild_id))
            return False
        from seamstress import discord_bot, voice_script as VS
        loop = asyncio.get_running_loop()
        try:
            text = str((script or {}).get("text") or "").strip()
            lang = "zh"
            if not text:
                gg = g or {}
                lang = "en" if str(gg.get("voice_lang") or gg.get("language") or "zh").startswith("en") else "zh"
                text = str((await loop.run_in_executor(self.work_pool, VS.build, rep, lang)).get("text") or "").strip()
            elif not any("\u4e00" <= c <= "\u9fff" for c in text):
                lang = "en"
            if not text:
                return False
            wait = float(getattr(self.cfg, "voice_text_wait", 20.0) or 0.0)
            if wait > 0:
                await asyncio.sleep(wait)
            closed = getattr(self.client, "is_closed", None)
            if callable(closed) and closed():               # 等的时候机器人关了：不再往频道发（关停时剩下的任务也会被 asyncio.run 取消）
                return False
            real = str(adapter.match_id(rep) or "")
            if not real or real == "0":                     # 没有对局 id：认领键会变成同一个 "txt-"，干脆不发
                return False
            heard = await loop.run_in_executor(self.work_pool, lambda: discord_bot.voice_peek(
                self.cfg.relay_url, self.cfg.discord_token, str(channel_id), real, guild_id=str(guild_id)))
            if heard:
                log.info("对局 %s 这个频道已经有人念过，不再发文字版", rep.game_id)
                return False
            mid = "txt-" + real[:36]
            ok = await loop.run_in_executor(self.work_pool, lambda: discord_bot.voice_claim(
                self.cfg.relay_url, self.cfg.discord_token, str(channel_id), mid, guild_id=str(guild_id)))
            if ok is False:
                log.info("对局 %s 这个频道已经有人播过，不再发文字版", rep.game_id)
                return False
            head = {("zh", "setup"): "-# 🔇 语音没配好，改发文字", ("en", "setup"): "-# 🔇 Voice isn't set up, so here it is as text",
                    ("zh", "failed"): "-# 🔇 这次没念出来，改发文字", ("en", "failed"): "-# 🔇 Couldn't play it this time, so here it is as text"}[
                lang, "failed" if why == "failed" else "setup"]
            await ch.send(head + "\n" + text[:1900])
            log.info("对局 %s 念不了，播报稿已改发文字", rep.game_id)
            return True
        except Exception as e:
            log.info("对局 %s 文字版播报没发出去（%s）", rep.game_id, e.__class__.__name__)
            return False

    def text_later(self, *a, **k) -> None:
        """text_instead 放到后台（要先等一会儿再查认领，不能占着语音锁等）。任务留个引用，免得被回收。"""
        tasks = self.__dict__.setdefault("text_tasks", set())
        t = asyncio.get_running_loop().create_task(self.text_instead(*a, **k))
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    async def speak(self, rep, guild_id, channel_id, users=None, end_ms=None, classic=False, skip_if=None,
                    path: str = "match", emit: bool = True) -> str:
        """见 _speak。外面这层保证每次调用最多一行「播报结果」：emit=False（快速播报那一路，后面还有对局详情兜底）时
        只有念出来了（ok / not_first）才写；里面抛异常 → 写 error 再往外抛。"""
        box = {"done": False, "emit": emit, "path": path}
        # 2027-01-01 /语音：总入口。关着的服务器在这里就停：不写 AI 稿、不合成、不认领、不进频道、不发「念不了改发文字」
        if not await self.voice_on(guild_id):
            log.info("对局 %s 不念：服务器 %s 关了语音播报", getattr(rep, "game_id", "?"), links_mod.guild_tag(guild_id))
            if emit:
                outcome("voice_off", getattr(rep, "queue_id", 0), path, end_ms)
            return "voice_off"
        try:
            code = await self._speak(rep, guild_id, channel_id, users=users, end_ms=end_ms, classic=classic, skip_if=skip_if, box=box)
        except Exception:
            if emit and not box["done"]:
                outcome("error", getattr(rep, "queue_id", 0), path, end_ms)
            raise
        if not emit and code in ("ok", "not_first"):
            outcome(code, getattr(rep, "queue_id", 0), path, end_ms)
        return code

    def guild_alias(self, guild_id):
        """这个服务器的 /代称（中转的 alias 字段，和绑定表一起缓存）。读不到 / 没配 / 不合格 / 最近 5 分钟没从中转拿到过 → None（短评照常）。
        在线程池里调（可能要等一次绑定表请求）。词不进日志。"""
        fn = getattr(self.links, "fresh_settings", None)      # 只认最近 5 分钟内真从中转拿到的（中转连不上太久 = 没有代称）
        if fn is None or not str(guild_id or "").isdigit():
            return None
        try:
            from seamstress import comment_alias
            return comment_alias.clean((fn(guild_id) or {}).get("alias"))
        except Exception:
            log.info("读不到服务器 %s 的代称，短评照常", links_mod.guild_tag(guild_id))
            return None

    async def voice_on(self, guild_id) -> bool:
        """这个服务器开着语音播报吗（/语音）。绑定表缓存里有就不等网络；出错当开（和以前一样）。"""
        fn = getattr(self.links, "voice_on", None)
        if fn is None:                                       # 测试里的假绑定表 / 旧接口：当开
            return True
        try:
            return bool(await asyncio.get_running_loop().run_in_executor(self.work_pool, fn, guild_id))
        except Exception:
            log.warning("读不到语音开关，当开", exc_info=True)
            return True

    def voice_quota(self, guild_id, match: str = "", peek: bool = False) -> dict | None:
        """进频道之前问中转（/语音）：关了没有；要写 AI 语音稿时（peek=False）顺便问今天还能不能用，能 → 中转记一条
        （同一局只记一次：快速通道、对局详情、几个语音频道都算这一条）。peek=True 只看开关、不记。
        → {"ok": True} | {"ok": False, "off": True} | {"ok": False, "used", "cap"}；中转连不上 / 旧中转 → None（照常）。"""
        import requests
        relay, secret = str(self.cfg.relay_url or "").rstrip("/"), str(getattr(self.cfg, "cloud_secret", "") or "")
        if not relay.startswith("https://") or not secret:
            return None
        t0 = time.monotonic()
        try:
            r = requests.post(relay + "/cloud/voice_quota", json={"guild": str(guild_id), "match": str(match or ""), "peek": bool(peek)}, timeout=4,
                              headers={"Authorization": "Bearer " + secret})
            j = r.json() if r.status_code == 200 else None
        except (requests.RequestException, ValueError):
            j = None
        finally:
            took = time.monotonic() - t0
            if took > 1.0:                                   # PM：每次开口前多了这一次请求，慢了记一行（不写服务器号）
                log.info("问中转语音开关 / 上限用了 %.1f 秒（开口前）", took)
        return j if isinstance(j, dict) and "ok" in j else None

    async def _speak(self, rep, guild_id, channel_id, users=None, end_ms=None, classic=False, skip_if=None, box=None) -> str:
        """语音播报：用这条常驻网关连接进频道念完离开（voice.play_in）。同一服务器同一时间只播一个。
        env 里填了 DeepSeek / Azure 密钥 → AI 版（voice.cloud_clip；出错这一局退回经典版），否则经典版（espeak-ng）。
        users / end_ms（可选）：这一局在这个频道里的成员、对局结束的 epoch 毫秒 → 合成前和进频道前各查一次 `stale`。
        classic = True（方案甲的语音素材）：只用经典版台词——素材里没有对局数据，AI 版写不出东西。"""
        from seamstress import discord_bot, voice
        guild = self.client.get_guild(int(guild_id))
        ch = guild.get_channel(int(channel_id)) if guild else None
        box = box if box is not None else {"done": False, "emit": True, "path": "match"}
        q, path = int(getattr(rep, "queue_id", 0) or 0), box["path"]

        def outcome(code, q_, path_, end_):                      # 只在这一层：记下已经写过，emit=False 时不写
            box["done"] = True
            if box["emit"]:
                _log_outcome(code, q_, path_, end_)
        if ch is None:
            outcome("no_channel", q, path, end_ms)
            return "no_channel"
        if not any(not getattr(m, "bot", False) for m in getattr(ch, "members", ()) or ()):
            outcome("empty", q, path, end_ms)
            return "empty"                              # 人都走了：不进去对着空频道念
        why = self.stale(ch, guild_id, users, end_ms)
        if why:
            log.info("对局 %s 不念（%s，结束后 %s 秒）", rep.game_id, why, late_s(end_ms))
            outcome(why, q, path, end_ms)
            return why
        lock = self.voice_lock.setdefault(str(guild_id), asyncio.Lock())
        loop = asyncio.get_running_loop()
        async with lock:
            why = self.stale(ch, guild_id, users, end_ms)   # 等锁 / 合成期间可能过了时限或人走了
            if not why and skip_if is not None and skip_if():
                log.info("对局 %s 这个服务器已经用软件交的素材念过了，不再念", rep.game_id)
                return "voiced"                                 # 那一路已经写过「播报结果」
            if why:
                log.info("对局 %s 不念（%s，结束后 %s 秒）", rep.game_id, why, late_s(end_ms))
                outcome(why, q, path, end_ms)
                return why
            ai_next = not classic and self.cfg.ai_on and not getattr(self.cfg, "silent", False)
            # 缓存还说开的时候，再问中转一次（它为准）：要写 AI 稿 → 顺便记一条；不写（经典版 / 没配 Azure）→ 只看开关、不记
            qt = await loop.run_in_executor(self.work_pool, self.voice_quota, guild_id, adapter.match_id(rep), not ai_next)
            if qt and qt.get("off"):
                log.info("对局 %s 不念：服务器 %s 关了语音播报", rep.game_id, links_mod.guild_tag(guild_id))
                outcome("voice_off", q, path, end_ms)
                return "voice_off"
            if ai_next and qt and not qt.get("ok"):
                log.info("对局 %s：服务器 %s 今天的 AI 语音到了上限，念经典台词（ai_fallback:guild_cap）",
                         rep.game_id, links_mod.guild_tag(guild_id))
                classic = True
            if getattr(self.cfg, "silent", False):
                # 只用听得懂的声音而没配 Azure：怎么合成都念不出来 → 合成前就不念（不白让 DeepSeek 写词、不占 AI 每日局数）
                log.info("对局 %s 不念：没配 Azure，只用听得懂的声音（VOICE_CLEAR_ONLY）", rep.game_id)
                self.text_later(rep, guild_id, ch, channel_id, g=self.cfg.report_settings(channel_id))
                outcome("no_azure", q, path, end_ms)
                return "no_voice"
            g = self.cfg.report_settings(channel_id)
            try:
                if classic:
                    script, clip = await loop.run_in_executor(self.work_pool, voice.classic_clip, g, rep)
                    settle = (lambda code: None)
                else:
                    script, clip, settle = await loop.run_in_executor(self.work_pool, voice.cloud_clip, g, rep, self.ai_usage())
            except Exception:
                log.warning("语音合成出错", exc_info=True)
                outcome("tts_failed", q, path, end_ms)
                return "tts_failed"
            if (clip is not None and getattr(getattr(clip, "voice", None), "engine", "") == "espeak"
                    and getattr(self.cfg, "voice_clear_only", True)):
                # George 2026-12-20「只用能听懂的声音」：espeak-ng（服务器上的系统声音）的中文基本听不懂 → 同一段台词交给 Azure 念；
                # Azure 没配 / 这次失败 → 这一局不念（文字战报照发）
                clip = await loop.run_in_executor(self.work_pool, self.azure_clip, g, script)
                if clip is None:
                    await loop.run_in_executor(self.work_pool, settle, "skip")
                    log.info("对局 %s 不念：没有能听懂的声音（只有 espeak-ng，Azure 没配或这次没念成）", rep.game_id)
                    why_t = "failed" if self.cfg.azure_on else "setup"
                    if box["emit"]:
                        self.text_later(rep, guild_id, ch, channel_id, script=script, why=why_t)
                    else:
                        # 快速播报那一路（emit=False，后面还有对局详情再念一次）这次 Azure 没念成：不发「没念出来」，交给详情那一路定
                        # （PM 12-30：别先说没念成、过一会儿又念了）。详情一直没来（放弃这一局）→ _log_gave_up 补发这条文字，不静默失败。
                        # 没配 Azure 的情况在上面 silent 那里就发了，两路一样，认领去重
                        self.held_text.setdefault(str(rep.game_id), []).append((rep, guild_id, ch, channel_id, script, why_t))
                        log.info("对局 %s 快速播报没念成，文字留给对局详情那一路", rep.game_id)
                    outcome("no_clear_voice", q, path, end_ms)
                    return "no_voice"
            if clip is None:
                await loop.run_in_executor(self.work_pool, settle, "skip")
                log.info("这一局不播（%s）", script.get("skip") or "no_clip")
                outcome("skip_" + re.sub(r"[^a-z0-9_]", "", str(script.get("skip") or "no_clip"))[:24], q, path, end_ms)
                return "skip"
            mid = adapter.match_id(rep)

            def claim(ch_id, gid=""):
                # 第 2 轮 reviewer 小意见：快速通道认领了、但没念成（TTS / 进频道失败）→ 对局详情那条再来时，中转说「已经有人认领」，
                # 其实是自己。自己认领过的直接算自己的（只在这台云端的内存里，2 小时后忘掉）
                k = (str(gid or guild_id), str(ch_id), str(mid))
                now = time.monotonic()
                for kk, t in list(self._my_claims.items()):
                    if now - t > MY_CLAIM_KEEP_S:
                        self._my_claims.pop(kk, None)
                mine.append(k)
                if k in self._my_claims:
                    return True
                ok = discord_bot.voice_claim(self.cfg.relay_url, self.cfg.discord_token, ch_id, mid, guild_id=gid)
                if ok:
                    self._my_claims[k] = now
                return ok
            code, mine = "error", []
            try:
                code = await voice.play_in(self.lib, guild, ch, self.client.user.id, clip.pcm, clip.seconds,
                                           time.monotonic() + VOICE_DEADLINE_S, claim=claim)
            finally:
                if code not in CLAIM_REUSE:              # 念出来了、或者可能已经念了一部分（timeout / play_failed / 出错）：自己的认领不再复用
                    for k in mine:
                        self._my_claims.pop(k, None)
                await loop.run_in_executor(self.work_pool, settle, code)     # 写用量文件（可能等文件锁）：不占事件循环
            ai = script.get("ai") or "classic"
            log.info("语音播报：%s（%s%s，结束后 %s 秒）", code, ai, "，" + script["ai_error"] if script.get("ai_error") else "",
                     late_s(end_ms))
            outcome(re.sub(r"[^a-z0-9_]", "", str(code))[:24] or "error", q, path, end_ms)
            return code

    def azure_clip(self, g: dict, script: dict):
        """经典版 / 退回的台词改用 Azure 念（只花 Azure 字数，不占 DeepSeek 的每日局数）。→ tts.Clip | None。
        字数记进 AI 用量文件的 chars；这一路每天最多 cfg.azure_daily_chars 字（0 = 不限），到了写日志、不念。"""
        from seamstress import ai_voice as AI, voice as V
        text = (script or {}).get("text") or ""
        if not text:
            return None
        s = AI.settings(g)                                   # VOICE_AI=0（只用题库台词）也照样交给 Azure 念：它只关 AI 写词
        if not AI.tts_ready(s):
            return None
        usage = self.usage_file()
        cap = int(getattr(self.cfg, "azure_daily_chars", 0) or 0)
        if usage is not None and cap > 0:
            try:
                used = int(usage.day().get("chars", 0) or 0)
            except Exception:
                used = 0
            if used + AI.billable_tts(text) > cap:                 # 计费字符：汉字 × 2、转义算进去（和用量文件同一口径）
                log.warning("Azure 今天已经念了 %d 计费字符，到了 AZURE_DAILY_CHARS=%d 的上限：经典台词这一局不念", used, cap)
                return None
        spend = (lambda n: usage.add("", chars=n)) if usage is not None else None
        lang = "zh" if str(g.get("language") or "zh").startswith("zh") else "en"
        try:
            return AI.ai_clip(text, lang, s, V.settings(g)["volume"], time.monotonic() + AI.TTS_TIMEOUT_S, on_chars=spend)
        except Exception as e:
            log.info("Azure 念经典版台词失败（%s）", e.__class__.__name__)
            return None

    def ai_usage(self):
        """AI 版每日用量：记在服务的数据目录（systemd StateDirectory = /var/lib/seamstress-cloudbot）。经典版 → None。"""
        if not self.cfg.ai_on:
            return None
        return self.usage_file()

    def usage_file(self):
        """用量文件本身（ai_usage.json）。经典台词改 Azure 念那一路（azure_clip）不管开没开 AI 都要记字数、查上限（PM：VOICE_AI=0 时也算）。"""
        if self._ai_usage is None:
            from seamstress import ai_voice
            d = os.environ.get("STATE_DIRECTORY") or os.environ.get("HOME") or "/tmp"
            self._ai_usage = ai_voice.shared_usage(os.path.join(d.split(":")[0], ai_voice.USAGE_FILE))
        return self._ai_usage

    def run(self) -> None:
        self.client.run(self.cfg.discord_token, log_handler=None)


# S3：这些 logger 无论 LOG_LEVEL 是什么都不低于 INFO（DEBUG 时它们会写原始网关事件 / 请求地址）
QUIET_LOGGERS = ("discord", "discord.gateway", "discord.client", "discord.state", "discord.http", "discord.voice_state",
                 "urllib3", "requests")


def setup_logging(level_name: str) -> None:
    level = getattr(logging, str(level_name or "INFO").upper(), logging.INFO)
    if not isinstance(level, int):
        level = logging.INFO
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger().setLevel(max(level, logging.INFO))          # 根 logger（第三方库）最低 INFO
    logging.getLogger("cloudbot").setLevel(level)                    # DEBUG 只给自己的代码
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(max(level, logging.INFO))


def scrub_env(env=None) -> None:
    """建议 6：密钥读进 Config 以后从环境变量里删掉，子进程（espeak-ng、ffmpeg）不继承。"""
    env = os.environ if env is None else env
    for k in config_mod.REQUIRED:
        env.pop(k, None)


CODE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def code_dir_problem(root: str = CODE_ROOT) -> str:
    """REVIEW-2 N3：代码目录能被服务用户（运行这个进程的用户）改，或者关键文件不归 root → 返回说明；没问题 → ""。
    老版本 install.sh（db44a06）把 /opt/seamstress 交给了服务用户，老 update.sh 拉了新代码以后也还是这样：
    启动时在日志里喊一声，让管理员重跑安装命令。"""
    if os.name != "posix" or os.geteuid() == 0:
        return ""                                       # 开发机 / root 直接跑：不适用
    paths = [root, os.path.join(root, "cloudbot"), os.path.join(root, "cloudbot", "update.sh"), os.path.join(root, ".venv", "bin")]
    for p in paths:
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if st.st_uid != 0:
            return f"{p} 不归 root"
        if os.access(p, os.W_OK):
            return f"{p} 可以被服务用户写入"
    return ""


def warn_voice(cfg) -> bool:
    """AZURE_VOICE 不在声音白名单里（ai_voice.VOICE_WHITELIST）：启动时写一条 WARNING，实际按默认声音念。→ 写了没有。"""
    try:
        from seamstress import ai_voice
        v = str(getattr(cfg, "azure_voice", "") or "")
        if v and ai_voice.voice_replaced(ai_voice.settings({"ai_azure_voice": v})):
            log.warning("AZURE_VOICE=%s 不在声音白名单里（只用标准普通话、美式 / 英式英语的 Neural 声音），按默认声音念", v)
            return True
    except Exception:
        log.debug("声音白名单检查失败", exc_info=True)
    return False


COMMENT_KEEP = 30                       # 短评频道历史：每个服务器留几局
COMMENT_SERVERS = 1000                  # 最多记多少个服务器


def main() -> int:
    cfg = config_mod.load()
    scrub_env()
    setup_logging(cfg.log_level)
    bad = code_dir_problem()
    if bad:
        log.error("代码目录可被服务用户写入（%s）：这是老版本安装脚本留下的，不安全。请按 cloudbot/README.zh-CN.md 第 3 步"
                  "重新运行安装命令（curl … | sudo bash），不要运行本地的 update.sh", bad)
    miss = cfg.missing()
    if miss:
        log.error("缺少设置：%s（写在 /etc/seamstress-cloudbot.env 里，见 cloudbot/README.zh-CN.md）", "、".join(miss))
        return 2
    try:
        from seamstress import voice
        import discord
        if cfg.voice and not voice.load_opus(discord):
            log.warning("找不到 libopus：语音播报会跳过（sudo apt install libopus0）")
        if cfg.voice and not voice.davey_ok():
            log.error("davey 版本和 discord.py 不配：机器人会进频道但没有声音。请运行 sudo /opt/seamstress/cloudbot/update.sh 重装依赖")
    except Exception:
        log.warning("语音组件检查失败", exc_info=True)
    warn_voice(cfg)
    try:                                                    # 短评的频道历史（只存加盐散列 + 句子 id）：服务数据目录，重启后保留
        from seamstress import commentary
        d = (os.environ.get("STATE_DIRECTORY") or os.environ.get("HOME") or "/tmp").split(":")[0]
        # 每个服务器留 COMMENT_KEEP 局（云端重画只发生在刚发出的战报上），最多 COMMENT_SERVERS 个服务器，超过按最久没出战报的
        # 先忘：文件最多约 1000 × 30 × 5 行 ≈ 7 MB。盐可以放进 secret（SEAMSTRESS_COMMENT_SALT），不和数据存在一起。
        commentary.set_history(os.path.join(d, "commentary_history.json"), keep=COMMENT_KEEP, keys_max=COMMENT_SERVERS,
                               salt=os.environ.pop("SEAMSTRESS_COMMENT_SALT", "") or None)   # 读完就删：子进程（espeak-ng / ffmpeg）拿不到
    except Exception:
        log.warning("短评历史文件设置失败，这次不避重复", exc_info=True)
    CloudBot(cfg).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
