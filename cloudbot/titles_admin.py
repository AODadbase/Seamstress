"""离线称号的申诉处理（George 手动，在云端服务器上跑）：核对诊断码属于这个 Riot 账号，再把锁换给本人。

    set -a; . /etc/seamstress-cloudbot.env; set +a
    cd /opt/seamstress && python3 -m cloudbot.titles_admin 名字 tag 诊断码            # 只核对
    cd /opt/seamstress && python3 -m cloudbot.titles_admin 名字 tag 诊断码 --lock     # 核对通过后锁给他

诊断码 = 软件里显示的 `pid.kh`：pid 16 位（puuid 的哈希，公开），kh 64 位（他本机钥匙的哈希，不是钥匙本身）。
pid 是公开的，所以一定要先用 Riot ID 算出 pid 和诊断码前 16 位比对，防止有人拿别人的 pid 配上自己的 kh 来申诉。
「对方就是这个 Riot 账号的主人」这一点脚本核实不了，要你自己确认（例如他在你的 Discord 里、平时就用这个号）。
"""
from __future__ import annotations

import os
import re
import sys

CODE_RE = re.compile(r"^([0-9a-f]{16})\.([0-9a-f]{64})$")


def parse_code(code: str) -> tuple[str, str] | None:
    m = CODE_RE.match(str(code or "").strip().lower())
    return (m.group(1), m.group(2)) if m else None


def run(name: str, tag: str, code: str, lock: bool, riot, post, out=print) -> int:
    """riot = 有 account(name, tag) 的对象；post(path, body) → (状态码, JSON)。返回进程退出码。"""
    from seamstress.friends import pid as pid_of
    got = parse_code(code)
    if not got:
        out("诊断码格式不对：应该是 16 位 + 点 + 64 位（只含 0-9a-f）。")
        return 2
    pid, kh = got
    acc = riot.account(name, tag.lstrip("#"))
    if not acc or not acc.get("puuid"):
        out(f"找不到 Riot 账号 {name}#{tag}。")
        return 3
    if pid_of(acc["puuid"]) != pid:
        out(f"不一致：{name}#{tag} 的 pid 和诊断码前 16 位对不上。这个诊断码不是这个账号的，不要处理。")
        return 4
    out(f"一致：诊断码属于 {name}#{tag}。")
    if not lock:
        out("确认对方就是这个账号的主人后，加 --lock 再跑一次。")
        return 0
    status, body = post("/cloud/titles/clear", {"pid": pid, "kh": kh})
    if status == 200 and (body or {}).get("locked"):
        out("已锁给他。让他重开 Seamstress，称号会重新写入。")
        return 0
    out(f"中转回 {status}：{body}")
    return 5


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    lock = "--lock" in args
    args = [a for a in args if a != "--lock"]
    if len(args) != 3:
        print(__doc__)
        return 2
    import requests

    from . import riot as riot_mod
    relay, secret = os.environ.get("RELAY_URL", "").rstrip("/"), os.environ.get("CLOUD_SECRET", "")
    if not relay or not secret or not os.environ.get("RIOT_API_KEY"):
        print("缺 RELAY_URL / CLOUD_SECRET / RIOT_API_KEY：先 set -a; . /etc/seamstress-cloudbot.env; set +a")
        return 2

    def post(path, body):
        r = requests.post(relay + path, json=body, headers={"Authorization": "Bearer " + secret}, timeout=10)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text[:200]
    return run(args[0], args[1], args[2], lock, riot_mod.RiotClient(os.environ["RIOT_API_KEY"]), post)


if __name__ == "__main__":
    sys.exit(main())
