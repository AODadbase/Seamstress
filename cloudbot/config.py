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
- VOICE_VOLUME    0–1（默认 0.8）
- RIOT_RATE       Riot 限流窗口，"次数:秒,次数:秒"（默认个人密钥 "20:1,100:120"；换生产密钥后改大）
- MEMBERS_INTENT  1 = 申请 Server Members 意图（默认 1；在线状态要靠成员缓存才收得到）。
                  0 时进语音事件里的成员常常没有在线状态：main 只在有 activity 时才顺手喂（空列表不当成"关了游戏"，REVIEW-1 建议 1）
- AI 版语音（和软件里"播报版本 = AI 版"同一套；不填 = 经典版）：
  DEEPSEEK_API_KEY     DeepSeek 写这一局的台词（sk-…）
  AZURE_SPEECH_KEY     Azure 语音资源的密钥（F0 免费档够用）
  AZURE_SPEECH_REGION  Azure 语音资源的区域（eastus / eastasia …）
  AZURE_VOICE          可选：Azure 声音名（例如 zh-CN-XiaoxiaoNeural；默认按语言挑）
  AI_DAILY_CAP         可选：每天最多几局用 AI（默认 30，0 = 不限，最多 200；用量记在数据目录的 ai_usage.json）
  VOICE_AI             可选：0 = 填了密钥也只用经典版
  只填 DeepSeek → AI 台词、espeak-ng 念；只填 Azure → 题库台词、Azure 念；都填 → 全 AI。AI 出错 → 这一局用经典版。
- VOICE_RELAY_QUEUES  Riot 不给对局详情的队列（逗号分隔，默认 "2400" = 海克斯大乱斗）：这些对局结束后不等 match-v5，直接去中转取
                  客户端交的语音素材来念（方案甲）。哪天密钥能读这些对局的详情了，设成空（VOICE_RELAY_QUEUES=）就恢复完整战报。
                  不在表里的队列碰到 403 也会退到这一路（只是晚一分钟）
- LOG_LEVEL       INFO / DEBUG（默认 INFO）。DEBUG 只放开 cloudbot.* 自己的日志；discord.py（含 'discord.gateway' 的原始网关事件）
                  和 urllib3 固定 INFO 以上，不会把没绑定的人的事件 / 带 puuid 的请求地址写进日志（main.setup_logging，REVIEW-1 S3）
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from . import riot

REQUIRED = ("DISCORD_TOKEN", "RELAY_URL", "CLOUD_SECRET", "RIOT_API_KEY")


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
    voice_volume: float = 0.8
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
    # /最近对战：Riot 额度（次, 秒）。不设 RECENT_BUDGET = RIOT_RATE 最长窗口的一半（个人密钥 → 50 次 / 120 秒）；
    # 换生产密钥时改 RIOT_RATE（或直接设 RECENT_BUDGET）就能提速。RECENT_MAX = 场次上限（命令选项的 max_value 要一起改）。
    recent_budget: tuple = (50, 120.0)
    recent_max: int = 30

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
                "ai_daily_cap": self.ai_daily_cap}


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
        vol = max(0.0, min(1.0, float(get("VOICE_VOLUME", "0.8"))))
    except ValueError:
        vol = 0.8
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
                  voice_ai=_flag(env.get("VOICE_AI"), True), voice_relay_queues=_queues(env.get("VOICE_RELAY_QUEUES")))
