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
                "voice_when": "both"}


def load(env=None) -> Config:
    env = os.environ if env is None else env
    get = lambda k, d="": str(env.get(k) or d).strip()            # noqa: E731
    try:
        vol = max(0.0, min(1.0, float(get("VOICE_VOLUME", "0.8"))))
    except ValueError:
        vol = 0.8
    lang = get("LANGUAGE", "zh").lower()
    return Config(discord_token=get("DISCORD_TOKEN"), relay_url=get("RELAY_URL").rstrip("/"), cloud_secret=get("CLOUD_SECRET"),
                  riot_key=get("RIOT_API_KEY"), default_region=riot.platform_of(get("DEFAULT_REGION", "na1")),
                  language="zh" if lang.startswith("zh") else "en", voice=_flag(env.get("VOICE"), True), voice_volume=vol,
                  riot_limits=riot.parse_limits(get("RIOT_RATE", "20:1,100:120")),
                  members_intent=_flag(env.get("MEMBERS_INTENT"), True), log_level=get("LOG_LEVEL", "INFO").upper())
