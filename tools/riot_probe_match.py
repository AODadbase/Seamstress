"""复测某一局的 match-v5 详情是否开放（例如海克斯大乱斗，queue 2400）：只读一局，只打印状态码和模式，不打印密钥。

在服务器上（密钥只从 /etc/seamstress-cloudbot.env 读，不要贴到命令行或讨论串）：
    sudo /opt/seamstress/.venv/bin/python /opt/seamstress/tools/riot_probe_match.py NA1_5300000001
输出：
    200 → 详情开放（同时显示 gameMode / queueId）：可以把这个模式加回 /最近对战 的模式表
    403 → 这把密钥读不到这类对局
"""
from __future__ import annotations

import re
import sys

import requests

ENV_FILE = "/etc/seamstress-cloudbot.env"
REGIONAL = {"NA1": "americas", "BR1": "americas", "LA1": "americas", "LA2": "americas", "EUW1": "europe", "EUN1": "europe",
            "TR1": "europe", "RU": "europe", "ME1": "europe", "KR": "asia", "JP1": "asia", "OC1": "sea", "PH2": "sea",
            "SG2": "sea", "TH2": "sea", "TW2": "sea", "VN2": "sea"}


def key_from_env(path: str = ENV_FILE) -> str:
    with open(path, encoding="utf-8") as f:
        for line in f:
            k, _, v = line.strip().partition("=")
            if k.strip() == "RIOT_API_KEY":
                return v.strip().strip('"').strip("'")
    return ""


def main(argv: list) -> int:
    if len(argv) != 2 or not re.fullmatch(r"[A-Z0-9]{2,4}_\d{6,20}", argv[1].upper()):
        print("用法：riot_probe_match.py <对局 id，例如 NA1_5300000001>")
        return 2
    mid = argv[1].upper()
    host = REGIONAL.get(mid.split("_")[0])
    if not host:
        print("认不出这个对局 id 的服务器前缀")
        return 2
    key = key_from_env()
    if not key:
        print(f"{ENV_FILE} 里没有 RIOT_API_KEY")
        return 2
    r = requests.get(f"https://{host}.api.riotgames.com/lol/match/v5/matches/{mid}", headers={"X-Riot-Token": key}, timeout=15)
    print(f"HTTP {r.status_code}")
    if r.status_code == 200:
        info = (r.json() or {}).get("info") or {}
        print(f"gameMode={info.get('gameMode')} queueId={info.get('queueId')}  → 详情开放")
    elif r.status_code == 403:
        print("→ 这把密钥读不到这一局（模式不开放，或密钥失效）")
    return 0 if r.status_code == 200 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
