"""注册官方 Seamstress 机器人的斜杠命令：/绑定 /link（riot_id、region 两个可选项）、/解绑 /unlink。

命令由中转处理（官方应用的交互端点 = <官方中转>/discord/interactions，见 relay/src/index.js 的 slashCommand）；这里只是告诉 Discord
"有这几个命令"。改了命令的定义才需要再跑一次（PUT 整组覆盖，重复跑没有副作用）。

用法（在服务器上，install.sh 装好之后）：
    sudo /opt/seamstress/cloudbot/register.sh            # 读 /etc/seamstress-cloudbot.env 里的 DISCORD_TOKEN
或者在任何装了 Python + requests 的电脑上（仓库根目录）：
    DISCORD_TOKEN=… python -m cloudbot.register_commands [--guild 服务器id] [--dry-run]
--guild：只注册到这个服务器（立刻生效，测试用）；不带 = 全局命令（所有服务器）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

API = "https://discord.com/api/v10"
ENV_FILE = "/etc/seamstress-cloudbot.env"
REGIONS = ("na1", "euw1", "eun1", "kr", "jp1", "br1", "la1", "la2", "oc1", "tr1", "ru", "me1", "ph2", "sg2", "th2", "tw2", "vn2")
GUILD_ONLY = {"contexts": [0], "integration_types": [0]}          # 只在服务器里（不在私信里）


def _options(zh: bool) -> list:
    return [
        {"type": 3, "name": "riot_id", "required": False, "max_length": 40,
         "description": "名字#tag，例如 Faker#KR1；不填 = 用 Discord 里关联的 Riot 账号" if zh else
                        "Name#TAG, e.g. Faker#KR1. Leave empty to use the Riot account connected to your Discord",
         **({} if zh else {"description_localizations": {"zh-CN": "名字#tag，例如 Faker#KR1；不填 = 用 Discord 里关联的 Riot 账号",
                                                           "zh-TW": "名字#tag，例如 Faker#KR1；不填 = 用 Discord 裡連結的 Riot 帳號"}})},
        {"type": 3, "name": "region", "required": False,
         "description": "服务器（不填会自动判断）" if zh else "Server (detected automatically if empty)",
         "choices": [{"name": r.upper(), "value": r} for r in REGIONS]},
    ]


def commands() -> list:
    return [
        {"name": "link", "type": 1, "description": "Link your Riot ID so match reports are posted automatically",
         "description_localizations": {"zh-CN": "绑定 Riot ID：在语音频道里打完英雄联盟自动发战报", "zh-TW": "綁定 Riot ID：在語音頻道裡打完自動發戰報"},
         "options": _options(False), **GUILD_ONLY},
        {"name": "绑定", "type": 1, "description": "绑定 Riot ID：在语音频道里打完英雄联盟自动发战报", "options": _options(True), **GUILD_ONLY},
        {"name": "unlink", "type": 1, "description": "Stop automatic match reports for you",
         "description_localizations": {"zh-CN": "解绑：不再为你自动发战报", "zh-TW": "解除綁定：不再為你自動發戰報"}, **GUILD_ONLY},
        {"name": "解绑", "type": 1, "description": "解绑：不再为你自动发战报", **GUILD_ONLY},
    ]


def read_env_file(path: str) -> dict:
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def register(token: str, guild: str = "", session=None) -> list:
    s = session or requests
    h = {"Authorization": "Bot " + token}
    r = s.get(API + "/applications/@me", headers=h, timeout=15)
    r.raise_for_status()
    app = str(r.json()["id"])
    url = f"{API}/applications/{app}" + (f"/guilds/{guild}" if guild else "") + "/commands"
    r = s.put(url, headers=h, json=commands(), timeout=15)
    if r.status_code >= 400:
        raise RuntimeError(f"Discord HTTP {r.status_code}: {r.text[:500]}")
    return r.json()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--guild", default="", help="只注册到这个服务器（立即生效）")
    ap.add_argument("--dry-run", action="store_true", help="只打印要注册的命令")
    ap.add_argument("--env-file", default=ENV_FILE)
    a = ap.parse_args(argv)
    if a.dry_run:
        print(json.dumps(commands(), ensure_ascii=False, indent=2))
        return 0
    token = os.environ.get("DISCORD_TOKEN") or read_env_file(a.env_file).get("DISCORD_TOKEN", "")
    if not token:
        print(f"没有 DISCORD_TOKEN（环境变量或 {a.env_file}）", file=sys.stderr)
        return 2
    done = register(token, a.guild)
    print("已注册：" + "、".join("/" + c.get("name", "?") for c in done))
    return 0


if __name__ == "__main__":
    sys.exit(main())
