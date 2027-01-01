"""注册官方 Seamstress 机器人的斜杠命令：/绑定 /link（riot_id、region 两个可选项）、/解绑 /unlink、/连接软件 /connect、/最近对战 /recent、
/语音 /voice、/代称 /nickname（后两个只有「管理服务器」的人看得到）。

命令由中转处理（官方应用的交互端点 = <官方中转>/discord/interactions，见 relay/src/index.js 的 slashCommand）；这里告诉 Discord
"有这几个命令"，并且 env 里有 RELAY_URL 时顺手把官方应用的交互端点（Interactions Endpoint URL）指到中转——没指过去的话
/绑定 和战报上的按钮都没反应。改了命令的定义才需要再跑一次（PUT 整组覆盖，重复跑没有副作用）。

用法（在服务器上，install.sh 装好之后）：
    sudo /opt/seamstress/cloudbot/register.sh            # 读 /etc/seamstress-cloudbot.env 里的 DISCORD_TOKEN
或者在任何装了 Python + requests 的电脑上（仓库根目录）：
    DISCORD_TOKEN=… python -m cloudbot.register_commands [--guild 服务器id] [--dry-run]
--guild：只注册到这个服务器（立刻生效，测试用）；不带 = 全局命令（所有服务器）。
--no-endpoint：不动交互端点。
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
        {"type": 3, "name": "riot_id", "required": True, "max_length": 40,
         "description": "名字#tag，例如 Faker#KR1（英雄联盟客户端右上角）" if zh else
                        "Name#TAG, e.g. Faker#KR1 (top right of the League client)",
         **({} if zh else {"description_localizations": {"zh-CN": "名字#tag，例如 Faker#KR1（英雄联盟客户端右上角）",
                                                           "zh-TW": "名字#tag，例如 Faker#KR1（英雄聯盟客戶端右上角）"}})},
        {"type": 3, "name": "region", "required": False,
         "description": "服务器（不填会自动判断）" if zh else "Server (detected automatically if empty)",
         "choices": [{"name": r.upper(), "value": r} for r in REGIONS]},
    ]


def _choice(zh: bool, value: str, zh_n: str, en_n: str, tw_n: str) -> dict:
    return {"name": zh_n, "value": value} if zh else {"name": en_n, "value": value, "name_localizations": {"zh-CN": zh_n, "zh-TW": tw_n}}


def _recent_options(zh: bool, max_count: int = 30) -> list:
    """/最近对战 /recent 的选项。模式表和 cloudbot/recent.py 的 MODES、中转的 RECENT_MODES 对应（海克斯大乱斗：Riot 不开放详情，不提供）。
    count 的上限 = RECENT_MAX（环境变量，默认 30；换生产密钥后可以调到 100）。"""
    def d(zh_text, en_text, tw_text):
        return {"description": zh_text} if zh else {"description": en_text,
                                                    "description_localizations": {"zh-CN": zh_text, "zh-TW": tw_text}}
    return [
        {"type": 3, "name": "mode", "required": True, **d("排位（单双 + 灵活一起算）/ 单双排 / 灵活排位 / 大乱斗",
                                                          "Ranked (solo + flex together) / Solo/Duo / Flex / ARAM",
                                                          "排位（單雙 + 彈性一起算）/ 單雙排 / 彈性排位 / 大亂鬥"),
         "choices": [_choice(zh, v, zh_n, en_n, tw_n) for v, zh_n, en_n, tw_n in
                     (("rank", "排位（单双 + 灵活）", "Ranked (solo + flex)", "排位（單雙 + 彈性）"),
                      ("solo", "单双排", "Solo/Duo", "單雙排"), ("flex", "灵活排位", "Flex", "彈性排位"),
                      ("aram", "大乱斗", "ARAM", "大亂鬥"))]},
        {"type": 6, "name": "player", "required": False, **d("查谁（要已经 /绑定）；不填 = 你自己", "Whose games (must have used /link); empty = you",
                                                               "查誰（要已經 /綁定）；不填 = 你自己")},
        {"type": 3, "name": "riot_id", "required": False, "max_length": 40, **d("或者直接填 Riot ID：名字#tag", "Or a Riot ID: Name#TAG",
                                                                                  "或者直接填 Riot ID：名字#tag")},
        {"type": 4, "name": "count", "required": False, "min_value": 5, "max_value": int(max_count),
         **d(f"查多少场（5–{max_count}，默认 10）", f"How many games (5–{max_count}, default 10)", f"查多少場（5–{max_count}，預設 10）")},
        {"type": 5, "name": "with_me", "required": False, **d("只看他和你同队的场次，算契合度（你要先 /绑定）",
                                                               "Only games where you were on their team, with a synergy score (link yourself first)",
                                                               "只看他和你同隊的場次，算契合度（你要先 /綁定）")},
        {"type": 5, "name": "public", "required": False, **d("发到频道让大家看（默认只有你自己看得到）", "Post it for everyone (default: only you can see it)",
                                                               "發到頻道讓大家看（預設只有你自己看得到）")},
    ]


MANAGE_GUILD = str(1 << 5)      # default_member_permissions：只有「管理服务器」的人在命令列表里看得到（中转再验一次）


def _voice_options(zh: bool) -> list:
    """/语音 /voice：动作（开 / 关 / 状态 / 上限 / 取消上限）+ 上限条数（1–200，只在「上限」时用）。"""
    def d(zh_text, en_text, tw_text):
        return {"description": zh_text} if zh else {"description": en_text, "description_localizations": {"zh-CN": zh_text, "zh-TW": tw_text}}
    return [
        {"type": 3, "name": "action", "required": True, **d("开 / 关 / 看状态 / 设每日 AI 语音上限 / 取消上限",
                                                             "On / off / status / set daily AI voice limit / remove limit",
                                                             "開 / 關 / 看狀態 / 設每日 AI 語音上限 / 取消上限"),
         "choices": [_choice(zh, "on", "开", "On", "開"), _choice(zh, "off", "关", "Off", "關"),
                     _choice(zh, "status", "状态", "Status", "狀態"), _choice(zh, "cap", "上限", "Daily limit", "上限"),
                     _choice(zh, "nocap", "取消上限", "Remove limit", "取消上限")]},
        {"type": 4, "name": "count", "required": False, "min_value": 1, "max_value": 200,
         **d("每天最多几条 AI 语音（只在「上限」时填），超过的念经典台词", "AI voice lines per day (for Daily limit); after that, classic lines",
             "每天最多幾條 AI 語音（只在「上限」時填），超過的念經典台詞")},
    ]


def _alias_options(zh: bool) -> list:
    """/代称 /nickname 的子命令：设置（词 + 最多 3 个加重英雄）/ 查看 / 关闭 / 试一句。子命令名在中文命令里直接写中文，
    英文命令里用英文名 + name_localizations（中转两种都认）；选项名两边一样（term / hero1–3），中文界面显示本地化的名字。"""
    def d(zh_text, en_text, tw_text):
        return {"description": zh_text} if zh else {"description": en_text, "description_localizations": {"zh-CN": zh_text, "zh-TW": tw_text}}

    def n(en_name, zh_name, tw_name):
        return {"name": zh_name} if zh else {"name": en_name, "name_localizations": {"zh-CN": zh_name, "zh-TW": tw_name}}

    def opt(name, zh_name, tw_name, required, *desc, max_length):
        o = {"type": 3, "name": name, "required": required, "max_length": max_length, **d(*desc)}
        o["name_localizations"] = {"zh-CN": zh_name, "zh-TW": tw_name}
        return o
    heroes = [opt(f"hero{i}", f"加重英雄{i}", f"加重英雄{i}", False, "用这个英雄打差了说得更重（英雄名，例如 Bard）",
                  "Champion that gets the heavier lines when played badly (e.g. Bard)", "用這個英雄打差了說得更重（英雄名，例如 Bard）",
                  max_length=24) for i in (1, 2, 3)]
    return [
        {"type": 1, **n("set", "设置", "設定"), **d("设一个代称：后段数据确实差的人会被说「打得像 它」，一局最多一次",
                                                   "Set a nickname: a bottom player with bad stats may be told they played like it (once a game at most)",
                                                   "設一個代稱：後段數據確實差的人會被說「打得像 它」，一局最多一次"),
         "options": [opt("term", "词", "詞", True, "1–8 个字：汉字、字母、数字、_ 或 -", "1–8 characters: letters, CJK, digits, _ or -",
                         "1–8 個字：漢字、字母、數字、_ 或 -", max_length=8)] + heroes},
        {"type": 1, **n("view", "查看", "查看"), **d("看现在的代称和加重英雄", "Show the current nickname and heavy champions", "看現在的代稱和加重英雄")},
        {"type": 1, **n("off", "关闭", "關閉"), **d("关掉代称", "Turn the nickname off", "關掉代稱")},
        {"type": 1, **n("try", "试一句", "試一句"), **d("给你看一句示例（只有你看得到）", "Show a sample line (only you can see it)", "給你看一句示例（只有你看得到）")},
    ]


def commands(max_count: int = 30) -> list:
    return [
        {"name": "link", "type": 1, "description": "Link your Riot ID so match reports are posted automatically",
         "description_localizations": {"zh-CN": "绑定 Riot ID：在语音频道里打完英雄联盟自动发战报", "zh-TW": "綁定 Riot ID：在語音頻道裡打完自動發戰報"},
         "options": _options(False), **GUILD_ONLY},
        {"name": "绑定", "type": 1, "description": "绑定 Riot ID：在语音频道里打完英雄联盟自动发战报", "options": _options(True), **GUILD_ONLY},
        {"name": "unlink", "type": 1, "description": "Stop automatic match reports for you",
         "description_localizations": {"zh-CN": "解绑：不再为你自动发战报", "zh-TW": "解除綁定：不再為你自動發戰報"}, **GUILD_ONLY},
        {"name": "解绑", "type": 1, "description": "解绑：不再为你自动发战报", **GUILD_ONLY},
        # 机器人已经在服务器里：成员在要发战报的频道里发命令，把自己的 Seamstress 软件连上官方机器人（不用管理员再授权；只绑这个频道）
        {"name": "connect", "type": 1, "description": "Connect your Seamstress app; reports go to this channel",
         "description_localizations": {"zh-CN": "把你的 Seamstress 软件连到机器人，战报发到这个频道", "zh-TW": "把你的 Seamstress 軟體連到機器人，戰報發到這個頻道"},
         "options": [{"type": 3, "name": "code", "required": True, "min_length": 32, "max_length": 32,
                      "description": "Code from Seamstress › Settings › Reports",
                      "description_localizations": {"zh-CN": "Seamstress 设置 › 战报 里复制的连接码", "zh-TW": "Seamstress 設定 › 戰報 裡複製的連接碼"}}],
         **GUILD_ONLY},
        {"name": "连接软件", "type": 1, "description": "把你的 Seamstress 软件连到机器人，战报发到这个频道",
         "options": [{"type": 3, "name": "code", "required": True, "min_length": 32, "max_length": 32,
                      "description": "Seamstress 设置 › 战报 里复制的连接码"}], **GUILD_ONLY},
        {"name": "recent", "type": 1, "description": "Someone's recent ranked or ARAM games: record, ratings, trend chart",
         "description_localizations": {"zh-CN": "最近的排位 / 大乱斗：胜负、八维评分、走势图", "zh-TW": "最近的排位 / 大亂鬥：勝負、八維評分、走勢圖"},
         "options": _recent_options(False, max_count), **GUILD_ONLY},
        {"name": "最近对战", "type": 1, "description": "最近的排位 / 大乱斗：胜负、八维评分、走势图", "options": _recent_options(True, max_count), **GUILD_ONLY},
        # 下载最新版：中转直接回一条只有本人可见的消息，按钮指向中转的 /dl（按设备给安装包，国内经中转代下）
        {"name": "download", "type": 1, "description": "Get the latest Seamstress for your computer",
         "description_localizations": {"zh-CN": "下载最新版 Seamstress（自动识别 Windows / Mac）", "zh-TW": "下載最新版 Seamstress（自動識別 Windows / Mac）"},
         **GUILD_ONLY},
        {"name": "下载", "type": 1, "description": "下载最新版 Seamstress（自动识别 Windows / Mac）", **GUILD_ONLY},
        # 2027-01-01：管理员按服务器开关云端语音播报、设每日 AI 语音上限（中转存、云端读；关着文字战报照发）
        {"name": "voice", "type": 1, "description": "Turn the bot's voice announcements on or off for this server",
         "description_localizations": {"zh-CN": "开关这个服务器的语音播报、设每日 AI 语音上限", "zh-TW": "開關這個伺服器的語音播報、設每日 AI 語音上限"},
         "options": _voice_options(False), "default_member_permissions": MANAGE_GUILD, **GUILD_ONLY},
        {"name": "语音", "type": 1, "description": "开关这个服务器的语音播报、设每日 AI 语音上限",
         "options": _voice_options(True), "default_member_permissions": MANAGE_GUILD, **GUILD_ONLY},
        # 2027-01-01：服务器自定义代称（「打得菜」的圈内说法；中转存、云端读，只进这个服务器的短评）
        {"name": "nickname", "type": 1, "description": "Set this server's in-group word for \"played badly\" used in short comments",
         "description_localizations": {"zh-CN": "设这个服务器的自定义代称（短评里「打得菜」的说法）", "zh-TW": "設這個伺服器的自訂代稱（短評裡「打得菜」的說法）"},
         "options": _alias_options(False), "default_member_permissions": MANAGE_GUILD, **GUILD_ONLY},
        {"name": "代称", "type": 1, "description": "设这个服务器的自定义代称（短评里「打得菜」的说法）",
         "options": _alias_options(True), "default_member_permissions": MANAGE_GUILD, **GUILD_ONLY},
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


def recent_max(env: dict) -> int:
    try:
        return max(5, min(100, int(os.environ.get("RECENT_MAX") or env.get("RECENT_MAX") or 30)))
    except ValueError:
        return 30


def register(token: str, guild: str = "", session=None, max_count: int = 30) -> list:
    s = session or requests
    h = {"Authorization": "Bot " + token}
    r = s.get(API + "/applications/@me", headers=h, timeout=15)
    r.raise_for_status()
    app = str(r.json()["id"])
    url = f"{API}/applications/{app}" + (f"/guilds/{guild}" if guild else "") + "/commands"
    r = s.put(url, headers=h, json=commands(max_count), timeout=15)
    if r.status_code >= 400:
        raise RuntimeError(f"Discord HTTP {r.status_code}: {r.text[:500]}")
    return r.json()


def set_endpoint(token: str, relay_url: str, session=None) -> tuple[bool, str]:
    """把官方应用的交互端点指到 <中转>/discord/interactions。已经是 → (True, "already")；改成功 → (True, "set")；
    失败 → (False, 原因)。Discord 保存前会向这个地址发一次签名 PING，中转（OFFICIAL_APP_ID / OFFICIAL_BOT_TOKEN 已设）会回 PONG。"""
    s = session or requests
    relay = str(relay_url or "").strip().rstrip("/")
    if not relay.startswith("https://"):
        return False, "RELAY_URL 不是 https:// 开头"
    endpoint = relay + "/discord/interactions"
    h = {"Authorization": "Bot " + token}
    r = s.get(API + "/applications/@me", headers=h, timeout=15)
    r.raise_for_status()
    if str(r.json().get("interactions_endpoint_url") or "") == endpoint:
        return True, "already"
    r = s.patch(API + "/applications/@me", headers=h, json={"interactions_endpoint_url": endpoint}, timeout=30)
    if r.status_code >= 400:
        return False, f"Discord HTTP {r.status_code}: {r.text[:300]}"
    return True, "set"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--guild", default="", help="只注册到这个服务器（立即生效）")
    ap.add_argument("--dry-run", action="store_true", help="只打印要注册的命令")
    ap.add_argument("--env-file", default=ENV_FILE)
    ap.add_argument("--no-endpoint", action="store_true", help="不设置交互端点（Interactions Endpoint URL）")
    a = ap.parse_args(argv)
    if a.dry_run:
        print(json.dumps(commands(), ensure_ascii=False, indent=2))
        return 0
    env = read_env_file(a.env_file)
    token = os.environ.get("DISCORD_TOKEN") or env.get("DISCORD_TOKEN", "")
    if not token:
        print(f"没有 DISCORD_TOKEN（环境变量或 {a.env_file}）", file=sys.stderr)
        return 2
    done = register(token, a.guild, max_count=recent_max(env))
    print("已注册：" + "、".join("/" + c.get("name", "?") for c in done))
    relay = os.environ.get("RELAY_URL") or env.get("RELAY_URL", "")
    if a.no_endpoint or not relay:
        if not a.no_endpoint:
            print("没有 RELAY_URL：交互端点没动。到开发者后台 › General Information › Interactions Endpoint URL 填 <官方中转>/discord/interactions")
        return 0
    try:
        ok, why = set_endpoint(token, relay)
    except Exception as e:   # noqa: BLE001 — 命令已经注册好了，端点失败只提示
        ok, why = False, str(e)[:300]
    endpoint = relay.rstrip("/") + "/discord/interactions"
    if ok:
        print(("交互端点已经是 " if why == "already" else "交互端点已设为 ") + endpoint)
        return 0
    print(f"交互端点没设上（{why}）。确认中转已经 wrangler deploy、OFFICIAL_APP_ID / OFFICIAL_BOT_TOKEN 都设了，"
          f"再跑一次；或者到开发者后台 › General Information › Interactions Endpoint URL 手动填 {endpoint}", file=sys.stderr)
    return 3


if __name__ == "__main__":
    sys.exit(main())
