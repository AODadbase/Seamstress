"""云端机器人入口：python -m cloudbot.main（在仓库根目录；install.sh 装成 systemd 服务 seamstress-cloudbot）。

一条常驻的 Discord 网关连接（discord.py），意图：GUILDS、GUILD_VOICE_STATES、GUILD_PRESENCES（特权）、GUILD_MEMBERS（特权，
MEMBERS_INTENT=0 可关；关了以后只有缓存里的成员的在线状态收得到）。

- 语音状态 / 在线状态推送 → 先查绑定表（links.py，5 分钟缓存）：**没绑定的人直接丢掉，不进状态机、不写日志**；
  绑定了的 → presence.Machine。
- 每 `TICK_S` 秒取一次 `Machine.due()`：Riot 请求在一条工作线程里排队（riot.py 自己限流 / 退避），结果喂回状态机。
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

from . import adapter, config as config_mod, links as links_mod, presence, riot as riot_mod  # noqa: E402

log = logging.getLogger("cloudbot")

TICK_S = 5.0
VOICE_DEADLINE_S = 40.0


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
        self.machine = machine or presence.Machine(cfg.default_region)
        self.riot_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="riot")      # 一条线程：限流好算
        self.work_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="report")
        self.poster = poster or self._post
        self.voice_lock: dict = {}
        self.auth_failed = False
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
            for g in c.guilds:
                await self.scan_guild(g)
            if not getattr(self, "_ticker", None):
                self._ticker = asyncio.ensure_future(self.tick_loop())

        @c.event
        async def on_guild_join(guild):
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
            # 进语音时顺手带上他现在的在线状态（之前的 PRESENCE_UPDATE 可能是在进语音之前来的）
            self.machine.presence(member.guild.id, member.id, [act_dict(a) for a in getattr(member, "activities", ()) or ()],
                                  link, time.monotonic())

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
        """启动 / 新加入服务器时：语音频道里已经有人的，按现在的状态补一遍（只看绑定了的）。"""
        for ch in list(getattr(guild, "voice_channels", ()) or ()) + list(getattr(guild, "stage_channels", ()) or ()):
            for m in list(getattr(ch, "members", ()) or ()):
                if getattr(m, "bot", False):
                    continue
                link = await self.link_of(guild.id, m.id)
                if link is None:
                    continue
                now = time.monotonic()
                self.machine.voice(guild.id, m.id, ch.id, link, now)
                self.machine.presence(guild.id, m.id, [act_dict(a) for a in getattr(m, "activities", ()) or ()], link, now)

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
            res = await loop.run_in_executor(self.riot_pool, self.run_job, job)
            t = now if fixed else time.monotonic()
            if job.kind == "match":
                ready = self.machine.on_match(job, res[0], res[1], t)
                if ready is not None:
                    out.append(ready)
                    asyncio.ensure_future(self.deliver(ready))
                for g in self.machine.gave_up:
                    log.warning("对局 %s 结束 8 分钟了还查不到对局详情，放弃这一局的战报", g.game_id or "?")
                self.machine.gave_up.clear()
            else:
                self.machine.on_spectator(job, res, t)
        return out

    def run_job(self, job: presence.Job):
        """在 Riot 工作线程里：spectator → CurrentGameInfo | None；match → (MatchDto | None, TimelineDto | None)。"""
        try:
            if job.kind == "match":
                mid = job.match_id
                if not mid and job.puuid:            # 富状态的对局没问到 gameId：找这个人在对局开始之后的最近一局
                    start = job.start_epoch or (time.time() - job.age - 300)
                    mid = self.riot.last_match_id(job.puuid, job.platform, start - 120)
                if not mid:
                    return None, None
                m = self.riot.match(mid, job.platform)
                if not m:
                    return None, None
                return m, self.riot.timeline(mid, job.platform)
            return self.riot.active_game(job.puuid, job.platform)
        except riot_mod.RiotAuthError as e:
            if not self.auth_failed:
                log.error("Riot 密钥无效或过期（%s）：在 /etc/seamstress-cloudbot.env 里换新的 RIOT_API_KEY，再 "
                          "sudo systemctl restart seamstress-cloudbot", e)
            self.auth_failed = True
            return (None, None) if job.kind == "match" else None
        except Exception:
            log.warning("Riot 请求出错", exc_info=True)
            return (None, None) if job.kind == "match" else None

    # ---------------------------------------------------------------- 发战报 + 语音
    async def deliver(self, ready: presence.Ready) -> None:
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
        for (guild_id, channel_id), users in sorted(ready.channels.items()):
            ok = await loop.run_in_executor(self.work_pool, self.poster, rep, channel_id)
            if ok and self.cfg.voice:
                await self.speak(rep, guild_id, channel_id)

    def _post(self, rep, channel_id: str) -> bool:
        """一个语音频道发一份（和客户端同一个 bundle；中转按 match_id + 频道去重）。→ 发出去了（不含 dup）。"""
        from seamstress import discord_bot
        g = self.cfg.report_settings(channel_id)
        data = discord_bot.bundle(rep, g, None, dedup=True, player_images=False)
        ok, err, info = discord_bot.post_info(g, data, players=lambda: discord_bot.player_pack(rep, g))
        if not ok:
            log.warning("对局 %s 的战报没发出去（%s）", rep.game_id, err)
            return False
        if err == "duplicate":
            log.info("对局 %s 已经有人发到这个频道了，不重复发", rep.game_id)
            return False
        log.info("对局 %s 的战报已发出", rep.game_id)
        if info.get("late"):
            ok2, err2 = discord_bot.upload_players(g, rep, info)
            if not ok2:
                log.info("每人图片补发失败（%s）", err2)
        return True

    async def speak(self, rep, guild_id, channel_id) -> str:
        """经典版语音播报：用这条常驻网关连接进频道念完离开（voice.play_in）。同一服务器同一时间只播一个。"""
        from seamstress import discord_bot, voice
        guild = self.client.get_guild(int(guild_id))
        ch = guild.get_channel(int(channel_id)) if guild else None
        if ch is None:
            return "no_channel"
        if not any(not getattr(m, "bot", False) for m in getattr(ch, "members", ()) or ()):
            return "empty"                              # 人都走了：不进去对着空频道念
        lock = self.voice_lock.setdefault(str(guild_id), asyncio.Lock())
        loop = asyncio.get_running_loop()
        async with lock:
            g = self.cfg.report_settings(channel_id)
            try:
                script, clip = await loop.run_in_executor(self.work_pool, voice.classic_clip, g, rep)
            except Exception:
                log.warning("语音合成出错", exc_info=True)
                return "tts_failed"
            if clip is None:
                log.info("这一局不播（%s）", script.get("skip") or "no_clip")
                return "skip"
            mid = adapter.match_id(rep)

            def claim(ch_id, gid=""):
                return discord_bot.voice_claim(self.cfg.relay_url, self.cfg.discord_token, ch_id, mid, guild_id=gid)
            code = await voice.play_in(self.lib, guild, ch, self.client.user.id, clip.pcm, clip.seconds,
                                       time.monotonic() + VOICE_DEADLINE_S, claim=claim)
            log.info("语音播报：%s", code)
            return code

    def run(self) -> None:
        self.client.run(self.cfg.discord_token, log_handler=None)


def main() -> int:
    cfg = config_mod.load()
    logging.basicConfig(level=getattr(logging, cfg.log_level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    miss = cfg.missing()
    if miss:
        log.error("缺少设置：%s（写在 /etc/seamstress-cloudbot.env 里，见 cloudbot/README.zh-CN.md）", "、".join(miss))
        return 2
    try:
        from seamstress import voice
        import discord
        if cfg.voice and not voice.load_opus(discord):
            log.warning("找不到 libopus：语音播报会跳过（sudo apt install libopus0）")
    except Exception:
        log.warning("语音组件检查失败", exc_info=True)
    CloudBot(cfg).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
