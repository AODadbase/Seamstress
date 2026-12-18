"""客户端 → 中转一致性（2026-12-18 线上 bug 回归）：中转 /ping 报 discord_gif = 1 时，客户端把整卡地址写成 `{IMG}/card.gif`
（编辑换成 `{IMG}/cardcm.gif`）。官方机器人（Authorization: Link）的主消息白名单必须收下客户端真实生成的主消息，否则
发战报 / 换短评整卡都会 400 bad_payload（设置页"战报格式无效"）。这里拿 discord_bot 真正发出去的 message，
在 node 里过一遍 relay/src/index.js 的 linkMessage()；caps 报了什么能力，白名单就得放行什么。没有 node 时 skip。"""
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ws3_games as G  # noqa: E402

from seamstress import discord_bot as D  # noqa: E402
from seamstress import postgame as P  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
NODE = shutil.which("node")
BOT = {"discord_mode": "bot", "discord_bot_token": "MTA" + "a" * 40 + ".Gx_yz-1", "discord_app_id": "123456789012345678",
       "discord_public_key": "ab" * 32, "discord_channel_id": "234567890123456789",
       "party_relay": "https://seamstress-relay.example.workers.dev", "language": "zh"}
CHECK = """
import {pathToFileURL} from "node:url";
import {readFileSync} from "node:fs";
const {linkMessage} = await import(pathToFileURL(process.argv[1]).href);
const msgs = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(msgs.map(m => linkMessage(m))));
"""


def link_check(msgs):
    r = subprocess.run([NODE, "--input-type=module", "-e", CHECK, JS], input=json.dumps(msgs), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def urls(o):
    if isinstance(o, dict):
        if isinstance(o.get("media"), dict):
            yield str(o["media"].get("url") or "")
        for v in o.values():
            yield from urls(v)
    elif isinstance(o, list):
        for v in o:
            yield from urls(v)


@pytest.mark.skipif(not NODE, reason="no node")
def test_link_whitelist_accepts_what_the_client_sends_for_every_cap():
    rep = G.game(7)
    P.assign_titles(rep)
    data = D.bundle(rep, dict(BOT))
    assert data["images"].get("card"), "fixture needs a full card"
    data["motion"] = data["motion"] or "R0lGODlh"                 # 有没有真动图都行：只看主消息里的地址
    first, edit = [], []
    for caps in ({"v": 5, "gif": False}, {"v": 5, "gif": True}):
        out = D._for_relay(BOT["party_relay"], dict(data), caps=caps)
        first.append(out["message"])
        # 编辑：客户端换成 cardcm；有 gif 能力时再换成 .gif（discord_bot.edit 的同一步）
        cm = json.loads(json.dumps(out["message"]).replace('"{IMG}/card.gif"', '"{IMG}/card.png"').replace('"{IMG}/card.png"', '"{IMG}/cardcm.png"'))
        edit.append(D.gif_card(cm, "cardcm") if caps["gif"] else cm)
    assert any(u.endswith("/card.gif") for u in urls(first[1])), "gif caps → client asks for card.gif"
    assert any(u.endswith("/cardcm.gif") for u in urls(edit[1]))
    res = link_check(first + edit)
    for name, msg, got in zip(("post png", "post gif", "edit png", "edit gif"), first + edit, res):
        assert got is not None, f"Link whitelist rejects the client's {name} message (bad_payload): {sorted(set(urls(msg)))}"
        assert sorted(urls(got)) == sorted(urls(msg)), name
