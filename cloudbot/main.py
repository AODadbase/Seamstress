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
VOICE_FRESH_S = 180.0          # 对局结束超过这么久就不念了（云端发现结束可能比客户端晚；人早散了 / 开下一局了）
POSTED, GUILD_POSTED = "posted", "guild_posted"
# 方案甲：语音素材的写入时刻早于"对局结束"这么多秒 → 当成伪造（对局中就写好的）不念。结束时刻按最后一次确认还在打算
# （偏早），富状态有几秒延迟，两台机器的时钟也有差：给 30 秒余量
VR_EARLY_S = 30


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
    def __init__(self, cfg: config_mod.Config, lib=None, riot=None, links=None, machine=None, poster=None):
        self.cfg = cfg
        if lib is None:
            import discord as lib
        self.lib = lib
        self.riot = riot or riot_mod.RiotClient(cfg.riot_key, limiter=riot_mod.RateLimiter(cfg.riot_limits))
        self.links = links or links_mod.LinkCache(cfg.relay_url, cfg.cloud_secret)
        self.machine = machine or presence.Machine(cfg.default_region, getattr(cfg, "voice_relay_queues", frozenset({2400})),
                                                   vr_on=bool(cfg.voice))
        self.riot_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="riot")      # 一条线程：限流好算
        self.work_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="report")
        self.vr_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vr")      # 方案甲：取素材不和合成抢线程
        self.poster = poster or self._post
        # /最近对战：中转经 WebSocket 推任务，Riot 请求和自动战报共用 riot_pool + 限流器（recent.py 说明了让路规则）
        self.recent = recent_mod.Recent(self.riot, self.riot_pool, self.work_pool,
                                        getattr(getattr(self.riot, "limiter", None), "limits", riot_mod.PERSONAL_LIMITS),
                                        budget=getattr(cfg, "recent_budget", None), max_count=getattr(cfg, "recent_max", 30))
        self.voice_lock: dict = {}
        self._ai_usage = None
        self.auth_failed = False
        self.spectator_ok = False                # 同一把密钥最近查进行中对局成功过（区分"密钥坏了"和"只有这一局 403"）
        self.tasks: set = set()                       # 建议 2：后台任务留着引用（asyncio 只弱引用任务，没人引用可能被回收）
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
                log.info("语音播报：%s", ("AI 版（" + " + ".join(ai) + "）") if cfg.ai_on else "经典版（espeak-ng）")
            for g in c.guilds:
                if getattr(g, "unavailable", False) and self.disconnected_at is not None:
                    self.unavailable_at.setdefault(str(g.id), self.disconnected_at)   # 恢复时离开时刻还按断线的时刻算
                await self.scan_guild(g)               # N1：还 unavailable 的服务器跳过，等 on_guild_available
            self.disconnected_at = None
            if not getattr(self, "_ticker", None):
                self._ticker = asyncio.ensure_future(self.tick_loop())
            if not getattr(self, "_jobs", None):
                self._jobs = asyncio.ensure_future(recent_mod.run_jobs(self.recent, cfg.relay_url, cfg.cloud_secret))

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
        for job in self.machine.due(now):
            if job.kind == "vr":                   # 方案甲：问中转，不占 Riot 线程
                got = await loop.run_in_executor(self.vr_pool, self.fetch_vr, job)
                t = now if fixed else time.monotonic()
                ready = self.machine.on_vr(job, got, t)
                if ready is not None:
                    out.append(ready)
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
                    task = asyncio.ensure_future(self.deliver(ready))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)
            else:
                self.machine.on_spectator(job, res, t)
            self._log_gave_up()
        return out

    def _log_gave_up(self) -> None:
        for g in self.machine.gave_up:
            if g.reason == "unknown":
                log.warning("对局 %s（队列 %s）：Riot 连续 30 分钟出错（不是 404），放弃这一局", g.game_id or "?", g.queue_id)
            elif g.reason == "no_vr":
                log.info("对局 %s（队列 %s）：Riot 不给详情，中转里也没有软件交的语音素材（没人开着软件 / 旧版本），这一局不念",
                         g.game_id or "?", g.queue_id)
            else:
                log.warning("对局 %s（队列 %s）结束 8 分钟了还查不到对局详情，放弃这一局的战报", g.game_id or "?", g.queue_id)
        self.machine.gave_up.clear()

    def fetch_vr(self, job: presence.Job) -> dict:
        """方案甲：到中转取这一局在各服务器的语音素材（GET /cloud/voice_report，读一次即删）→ {服务器: {"vr": 规整后的包, "t": 写入毫秒}}。
        取不到 / 出错 → 那个服务器不在结果里（状态机按节奏再取）。日志里不写 puuid 和名次。"""
        from urllib.parse import urlencode

        import requests
        from seamstress import voice_relay
        out = {}
        for gid in job.guilds:
            try:
                q = urlencode({"guild": gid, "match": job.match_id})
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
        loop = asyncio.get_running_loop()
        try:
            rep = await loop.run_in_executor(self.work_pool, adapter.build_report, ready.match, ready.timeline, ready.puuids,
                                             self.cfg.language)
        except Exception:
            log.warning("对局 %s 的战报生成出错", ready.game.game_id, exc_info=True)
            return
        if rep is None:
            log.info("对局 %s 的数据认不出来，不发", ready.game.game_id)
            return
        if rep.mode in ("PRACTICETOOL", "TUTORIAL"):
            return
        remake = bool((getattr(rep, "score8", None) or {}).get("remake"))
        end_ms = match_end_ms(ready.match)
        for (guild_id, channel_id), users in sorted(ready.channels.items()):
            res = await loop.run_in_executor(self.work_pool, self.poster, rep, channel_id, guild_id)
            # 2026-12-19：客户端（官方机器人模式）已经在这个服务器发过这一局 → 云端不发文字（不会有两份战报），但照样念：
            # 官方模式的客户端自己进不了语音，以前这里一起让路，结果开着软件反而没人念。重复念靠 voice_claim 去重。
            if (res is True or res in (POSTED, GUILD_POSTED)) and self.cfg.voice and not remake:   # 建议 9：重开局不念
                await self.speak(rep, guild_id, channel_id, users=users, end_ms=end_ms)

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
        end_ms = int((time.time() - max(0.0, time.monotonic() - base)) * 1000) if base is not None else 0
        for (guild_id, channel_id), users in sorted(ready.channels.items()):
            item = (ready.vr or {}).get(str(guild_id)) or {}
            vr = item.get("vr")
            if not vr:
                continue
            # 审查 S1：对局还没结束就写进来的包不是真软件发的（软件结算后才发）→ 不念。留 VR_EARLY_S 的余量
            if end_ms and item.get("t") and item["t"] < end_ms - VR_EARLY_S * 1000:
                log.info("对局 %s 的语音素材在对局结束前就写进来了，不念", g.game_id)
                continue
            rep, why = voice_relay.rebuild(vr, g.roster, g.game_id, g.queue_id, linked=ready.puuids)
            if rep is None:
                log.info("对局 %s 的语音素材没通过检查（%s），不念", g.game_id, why)
                continue
            await self.speak(rep, guild_id, channel_id, users=users, end_ms=end_ms, classic=True)

    def _post(self, rep, channel_id: str, guild_id: str = "") -> str:
        """一个语音频道发一份（和客户端同一个 bundle；中转按 match_id + 频道去重）。→ POSTED（发出去了）/ GUILD_POSTED（这个服务器里
        客户端已经发过：不发文字，但调用方照样念）/ ""（没发出去、或这个频道已经有人发过，不念）。
        S4：带 guild_id + skip_if_guild_posted：同一服务器里客户端已经发过这一局（中转记了 dg:<服务器>:<局>）→ 中转回
        {ok, dup: true, reason: "guild_posted"}，云端让路（不发文字；语音照常，见 deliver）。客户端结算时立刻发，云端最早结束后 60 秒，时序天然支持。"""
        from seamstress import discord_bot
        g = self.cfg.report_settings(channel_id)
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
        users = None（老调用方）→ 只看时间。"""
        if end_ms and time.time() - end_ms / 1000.0 > VOICE_FRESH_S:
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

    async def speak(self, rep, guild_id, channel_id, users=None, end_ms=None, classic=False) -> str:
        """语音播报：用这条常驻网关连接进频道念完离开（voice.play_in）。同一服务器同一时间只播一个。
        env 里填了 DeepSeek / Azure 密钥 → AI 版（voice.cloud_clip；出错这一局退回经典版），否则经典版（espeak-ng）。
        users / end_ms（可选）：这一局在这个频道里的成员、对局结束的 epoch 毫秒 → 合成前和进频道前各查一次 `stale`。
        classic = True（方案甲的语音素材）：只用经典版台词——素材里没有对局数据，AI 版写不出东西。"""
        from seamstress import discord_bot, voice
        guild = self.client.get_guild(int(guild_id))
        ch = guild.get_channel(int(channel_id)) if guild else None
        if ch is None:
            return "no_channel"
        if not any(not getattr(m, "bot", False) for m in getattr(ch, "members", ()) or ()):
            return "empty"                              # 人都走了：不进去对着空频道念
        why = self.stale(ch, guild_id, users, end_ms)
        if why:
            log.info("对局 %s 不念（%s，结束后 %s 秒）", rep.game_id, why, late_s(end_ms))
            return why
        lock = self.voice_lock.setdefault(str(guild_id), asyncio.Lock())
        loop = asyncio.get_running_loop()
        async with lock:
            why = self.stale(ch, guild_id, users, end_ms)   # 等锁 / 合成期间可能过了时限或人走了
            if why:
                log.info("对局 %s 不念（%s，结束后 %s 秒）", rep.game_id, why, late_s(end_ms))
                return why
            g = self.cfg.report_settings(channel_id)
            try:
                if classic:
                    script, clip = await loop.run_in_executor(self.work_pool, voice.classic_clip, g, rep)
                    settle = (lambda code: None)
                else:
                    script, clip, settle = await loop.run_in_executor(self.work_pool, voice.cloud_clip, g, rep, self.ai_usage())
            except Exception:
                log.warning("语音合成出错", exc_info=True)
                return "tts_failed"
            if clip is None:
                await loop.run_in_executor(self.work_pool, settle, "skip")
                log.info("这一局不播（%s）", script.get("skip") or "no_clip")
                return "skip"
            mid = adapter.match_id(rep)

            def claim(ch_id, gid=""):
                return discord_bot.voice_claim(self.cfg.relay_url, self.cfg.discord_token, ch_id, mid, guild_id=gid)
            code = "error"
            try:
                code = await voice.play_in(self.lib, guild, ch, self.client.user.id, clip.pcm, clip.seconds,
                                           time.monotonic() + VOICE_DEADLINE_S, claim=claim)
            finally:
                await loop.run_in_executor(self.work_pool, settle, code)     # 写用量文件（可能等文件锁）：不占事件循环
            ai = script.get("ai") or "classic"
            log.info("语音播报：%s（%s%s，结束后 %s 秒）", code, ai, "，" + script["ai_error"] if script.get("ai_error") else "",
                     late_s(end_ms))
            return code

    def ai_usage(self):
        """AI 版每日用量：记在服务的数据目录（systemd StateDirectory = /var/lib/seamstress-cloudbot）。经典版 → None。"""
        if not self.cfg.ai_on:
            return None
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
    CloudBot(cfg).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
