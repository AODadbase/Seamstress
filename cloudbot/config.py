"""云端机器人的设置：全部来自环境变量（systemd 从 /etc/seamstress-cloudbot.env 读，权限 600，见 install.sh）。

必填：
- DISCORD_TOKEN   官方 Seamstress 机器人的 token（和中转里的 OFFICIAL_BOT_TOKEN 是同一个）
- RELAY_URL       官方中转地址（https://….workers.dev，不带结尾斜杠）
- CLOUD_SECRET    和中转的 CLOUD_SECRET（wrangler secret）相同的一串随机字符：调 /cloud/links 用
- RIOT_API_KEY    Riot 开发者后台的密钥（RGAPI-…）
可选：
- DEFAULT_REGION  绑定记录里没写服务器时用的平台（na1 / euw1 / kr …，默认 na1）
- LANGUAGE        战报 / 播报语言（zh / en，默认 zh）
- VOICE           1 = 战报发完进语音念一段（经典版，espeak-ng）；0 = 不念（默认 1）
- VOICE_VOLUME    0–1（默认 1.0 = 峰值约 -1 dBFS；George 2026-12-20 嫌 0.8 小）
- RIOT_RATE       Riot 限流窗口，"次数:秒,次数:秒"（默认个人密钥 "20:1,100:120"；换生产密钥后改大）
- MEMBERS_INTENT  1 = 申请 Server Members 意图（默认 1；在线状态要靠成员缓存才收得到）。
                  0 时进语音事件里的成员常常没有在线状态：main 只在有 activity 时才顺手喂（空列表不当成"关了游戏"，REVIEW-1 建议 1）
- AI 版语音（和软件里"播报版本 = AI 版"同一套；不填 = 经典版）：
  DEEPSEEK_API_KEY     DeepSeek 写这一局的台词（sk-…）
  AZURE_SPEECH_KEY     Azure 语音资源的密钥（F0 免费档够用）
  AZURE_SPEECH_REGION  Azure 语音资源的区域（eastus / eastasia …）
  AZURE_VOICE          可选：Azure 声音名（例如 zh-CN-XiaoxiaoNeural；默认按语言挑）
  AI_DAILY_CAP         可选：每天最多几局用 AI（默认 30，0 = 不限，最多 200；用量记在数据目录的 ai_usage.json）
  VOICE_AI             可选：0 = 填了密钥也只用题库台词（配了 Azure 仍用 Azure 念）
  AI_VOICE_V2          可选：AI 语音 v2（每人都点到、最强最坑压轴、最长 40 秒；默认 1）。0 = 一键回到 v1（约 10 秒一段、播放时限固定 40 秒）
  AI_VOICE_V2_LANGS    可选：哪些语言用 AI 语音 v2（默认 zh,en）。设成 zh = 英文局回到 v1、中文照常 v2（英文单独过不了评测线时用）
  AI_VOICE_PROFANITY   可选：AI 语音里放行感叹用的「卧槽 / 我靠 / 妈的」和 damn / holy shit 这一档（后面不能直接接人；默认 1；0 = 不带脏字；只管语音，短评不受影响）
  只填 DeepSeek → AI 台词、espeak-ng 念；只填 Azure → 题库台词、Azure 念；都填 → 全 AI。AI 出错 → 这一局用经典版。
- VOICE_RELAY_QUEUES  Riot 不给对局详情的队列（逗号分隔，默认 "2400" = 海克斯大乱斗）：这些对局结束后不等 match-v5，直接去中转取
                  客户端交的语音素材来念（方案甲）。哪天密钥能读这些对局的详情了，设成空（VOICE_RELAY_QUEUES=）就恢复完整战报。
- VOICE_FAST          其他队列（斗魂除外）也先取软件交的语音素材（结束后 10 秒起，每 15 秒一次，共 6 次），取到马上念——只抢语音，
                  match-v5 照常查、照常发文字（默认 1）。设 0 = 回到以前：一律等 match-v5。
- VOICE_FRESH_S       对局结束超过这么久就不念（兜底，默认 2700 = 45 分钟）。平时不念只看「人都开了下一局 / 都离开了语音频道」。
- VOICE_CLEAR_ONLY    只用听得懂的声音（默认 1，George 2026-12-20）：本来要用 espeak-ng 念的（海克斯大乱斗、AI 当日额度用完、AI 出错），
                  同一段台词改用 Azure 念；没配 Azure / Azure 这次失败 / 今天 Azure 字数到上限 → 这一局不念，只发文字。设 0 = 回到以前（用 espeak-ng）。
- AZURE_DAILY_CHARS   上面这条路每天最多花多少 Azure 计费字符（汉字一个算 2 个，和 Azure 账单同一口径；默认 15000，0 = 不限）。
                  2027-01-01 起按计费字符记：同样 15000，中文能念的局数是以前的一半。
                  只管经典台词改 Azure 念的这一路；AI 版本身已经被 AI_DAILY_CAP 限住。到上限会写一条日志。
- MATCH_DELAYS        对局结束后第几秒查 match-v5（逗号分隔、递增，默认 "20,40,70,120,240,480"，拿到就停）。旧节奏是 "60,120,240,480"。
                  不在表里的队列碰到 403 也会退到这一路（只是晚一分钟）
- LOG_LEVEL       INFO / DEBUG（默认 INFO）。DEBUG 只放开 cloudbot.* 自己的日志；discord.py（含 'discord.gateway' 的原始网关事件）
                  和 urllib3 固定 INFO 以上，不会把没绑定的人的事件 / 带 puuid 的请求地址写进日志（main.setup_logging，REVIEW-1 S3）
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from . import riot

REQUIRED = ("DISCORD_TOKEN", "RELAY_URL", "CLOUD_SECRET", "RIOT_API_KEY")


def _wait(v) -> float:
    """VOICE_TEXT_WAIT：秒，0–120；没填 / 不是数 → 20。"""
    try:
        return max(0.0, min(120.0, float(v)))
    except (TypeError, ValueError):
        return 20.0


def _flag(v, default: bool) -> bool:
    if v is None or str(v).strip() == "":
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    discord_token: str
    relay_url: str
    cloud_secret: str
    riot_key: str
    default_region: str = "na1"
    language: str = "zh"
    voice: bool = True
    voice_volume: float = 1.0
    riot_limits: tuple = riot.PERSONAL_LIMITS
    members_intent: bool = True
    log_level: str = "INFO"
    deepseek_key: str = ""
    azure_key: str = ""
    azure_region: str = ""
    azure_voice: str = ""
    ai_daily_cap: int = 30
    voice_ai: bool = True
    voice_relay_queues: frozenset = frozenset({2400})
    voice_fast: bool = True
    match_delays: tuple = ()          # 空 = presence.MATCH_DELAYS
    voice_fresh_s: float = 0.0        # 0 = main.VOICE_FRESH_S（45 分钟兜底）
    voice_clear_only: bool = True     # 只用听得懂的声音：espeak-ng → Azure，没有就不念（VOICE_CLEAR_ONLY=0 退回）
    voice_text: bool = True           # 念不了（没配 Azure / 这次失败）→ 把播报稿发成语音频道里的文字（VOICE_TEXT=0 关）
    voice_text_wait: float = 20.0     # 发文字前先等这么久，再查这一局这个频道有没有人（队友桌面端）念过；念过就不发（VOICE_TEXT_WAIT）
    azure_daily_chars: int = 15000    # 经典台词改 Azure 念：每天的字数上限（0 = 不限）
    ai_voice_v2: bool | None = None   # AI 语音 v2（每人都点到、最长 40 秒）：None = 没写 env，按代码默认（开）；AI_VOICE_V2=0 一键回到 v1
    ai_voice_v2_langs: str = ""       # AI 语音 v2 开哪些语言（AI_VOICE_V2_LANGS，"zh,en" / "zh"）：空 = 按代码默认（两种都开）
    ai_voice_profanity: bool = True   # AI 语音里放行感叹（默认开，AI_VOICE_PROFANITY=0 关；只管语音，短评不受影响）
    # /最近对战：Riot 额度（次, 秒）。不设 RECENT_BUDGET = RIOT_RATE 最长窗口的一半（个人密钥 → 50 次 / 120 秒）；
    # 换生产密钥时改 RIOT_RATE（或直接设 RECENT_BUDGET）就能提速。RECENT_MAX = 场次上限（命令选项的 max_value 要一起改）。
    recent_budget: tuple = (50, 120.0)
    recent_max: int = 30

    @property
    def azure_on(self) -> bool:
        return bool(self.azure_key and self.azure_region)

    @property
    def silent(self) -> bool:
        """只用听得懂的声音（默认）而没配 Azure：云端不会念，只发文字。"""
        return bool(self.voice_clear_only and not self.azure_on)

    @property
    def ai_on(self) -> bool:
        return bool(self.voice_ai and (self.deepseek_key or (self.azure_key and self.azure_region)))

    def missing(self) -> list:
        out = [k for k, v in (("DISCORD_TOKEN", self.discord_token), ("RELAY_URL", self.relay_url),
                              ("CLOUD_SECRET", self.cloud_secret), ("RIOT_API_KEY", self.riot_key)) if not v]
        if self.relay_url and not self.relay_url.startswith("https://"):
            out.append("RELAY_URL（要以 https:// 开头）")
        return out

    def report_settings(self, channel_id: str) -> dict:
        """交给 seamstress.discord_bot.bundle / post_info 的"设置"：自带机器人模式（Authorization: Bot <官方 token>），
        频道 = 语音频道 id（发到它自带的文字聊天），中转 = RELAY_URL。没有名人堂 / SS币：这两段关掉。"""
        return {"discord_mode": "bot", "discord_bot_token": self.discord_token, "discord_channel_id": str(channel_id),
                "relay_mode": "custom", "party_relay": self.relay_url, "language": self.language,
                "discord_radar": True, "discord_coins": False, "fame_announce": False, "discord_comments": True,
                "discord_card_layout": "wide", "commentary_provider": "template",
                # voice.classic_clip 读的语音设置
                "voice_enabled": self.voice, "voice_lang": "auto", "voice_name": "", "voice_volume": self.voice_volume,
                "voice_when": "both",
                # voice.cloud_clip 读的 AI 版设置（ai_voice.settings）
                "voice_engine_mode": "ai" if self.ai_on else "classic", "ai_deepseek_key": self.deepseek_key,
                "ai_azure_key": self.azure_key, "ai_azure_region": self.azure_region, "ai_azure_voice": self.azure_voice,
                "ai_daily_cap": self.ai_daily_cap, "ai_voice_profanity": self.ai_voice_profanity,
                **({} if self.ai_voice_v2 is None else {"ai_voice_v2": self.ai_voice_v2}),
                **({"ai_voice_v2_langs": self.ai_voice_v2_langs} if self.ai_voice_v2_langs else {})}


def _fresh(v) -> float:
    """VOICE_FRESH_S（秒，60–7200）：对局结束超过这么久就不念的兜底上限；不填 / 写错 → 0 = 默认 45 分钟。"""
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return 0.0
    return x if 60 <= x <= 7200 else 0.0


def _chars(v) -> int:
    """AZURE_DAILY_CHARS（0–500000）；不填 / 写错 → 15000。"""
    try:
        x = int(str(v).strip())
    except (TypeError, ValueError):
        return 15000
    return x if 0 <= x <= 500000 else 15000


def _delays(v) -> tuple:
    """MATCH_DELAYS="20,40,70,120,240,480"（对局结束后第几秒查 match-v5，递增，1–1800 秒，最多 10 个）；不填 / 写错 → () = 默认。"""
    if v is None or not str(v).strip():
        return ()
    try:
        out = tuple(float(x) for x in str(v).replace(" ", "").split(","))
    except ValueError:
        return ()
    if not 1 <= len(out) <= 10 or any(not 1 <= x <= 1800 for x in out) or list(out) != sorted(set(out)):
        return ()
    return out


def _queues(v) -> frozenset:
    if v is None:
        return frozenset({2400})
    out = set()
    for x in str(v).replace(" ", "").split(","):
        if x.isdigit() and 0 < int(x) < 100000:
            out.add(int(x))
    return frozenset(out)


def load(env=None) -> Config:
    env = os.environ if env is None else env
    get = lambda k, d="": str(env.get(k) or d).strip()            # noqa: E731
    try:
        vol = max(0.0, min(1.0, float(get("VOICE_VOLUME", "1.0"))))
    except ValueError:
        vol = 1.0
    lang = get("LANGUAGE", "zh").lower()
    try:
        cap = max(0, min(200, int(get("AI_DAILY_CAP", "30"))))
    except ValueError:
        cap = 30
    limits = riot.parse_limits(get("RIOT_RATE", "20:1,100:120"))
    n, s = max(limits, key=lambda x: x[1])
    budget = (max(1, int(n) // 2), float(s))
    b = riot.parse_limits(get("RECENT_BUDGET", "")) if get("RECENT_BUDGET") else None
    if b and len(b) == 1:
        budget = (int(b[0][0]), float(b[0][1]))
    try:
        rmax = max(5, min(100, int(get("RECENT_MAX", "30"))))
    except ValueError:
        rmax = 30
    return Config(discord_token=get("DISCORD_TOKEN"), relay_url=get("RELAY_URL").rstrip("/"), cloud_secret=get("CLOUD_SECRET"),
                  riot_key=get("RIOT_API_KEY"), default_region=riot.platform_of(get("DEFAULT_REGION", "na1")),
                  language="zh" if lang.startswith("zh") else "en", voice=_flag(env.get("VOICE"), True), voice_volume=vol,
                  riot_limits=limits, recent_budget=budget, recent_max=rmax,
                  members_intent=_flag(env.get("MEMBERS_INTENT"), True), log_level=get("LOG_LEVEL", "INFO").upper(),
                  deepseek_key=get("DEEPSEEK_API_KEY"), azure_key=get("AZURE_SPEECH_KEY"),
                  azure_region=get("AZURE_SPEECH_REGION").lower(), azure_voice=get("AZURE_VOICE"), ai_daily_cap=cap,
                  voice_ai=_flag(env.get("VOICE_AI"), True), voice_relay_queues=_queues(env.get("VOICE_RELAY_QUEUES")),
                  voice_fast=_flag(env.get("VOICE_FAST"), True), match_delays=_delays(env.get("MATCH_DELAYS")),
                  voice_fresh_s=_fresh(env.get("VOICE_FRESH_S")),
                  voice_clear_only=_flag(env.get("VOICE_CLEAR_ONLY"), True), voice_text=_flag(env.get("VOICE_TEXT"), True), voice_text_wait=_wait(env.get("VOICE_TEXT_WAIT")), azure_daily_chars=_chars(env.get("AZURE_DAILY_CHARS")),
                  ai_voice_v2=_flag(env.get("AI_VOICE_V2"), None), ai_voice_profanity=_flag(env.get("AI_VOICE_PROFANITY"), True),
                  ai_voice_v2_langs=str(env.get("AI_VOICE_V2_LANGS") or "").strip())
