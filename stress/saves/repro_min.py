"""报告里每个问题的最小复现（手写的最小坏文件，不依赖 fuzz 的随机样本）。每条在独立临时目录、独立子进程里跑。
    python -I stress/saves/repro_min.py                    # main
    STRESS_SRC=/home/user/seamstress-233 python -I stress/saves/repro_min.py   # 对照 2.3.3
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("STRESS_SRC", "/home/user/seamstress")

CASES = {
    "R1 名人堂截断一半 → 被空存档覆盖、无备份": ("hof_trunc", None),
    "R2 config.toml 一行写坏（music_volume = ）→ 启动抛异常": ("config.toml", b"[general]\nmusic_volume = \n"),
    "R3 config.toml 存成 GBK（中文注释）→ 启动抛异常": ("config.toml", "# 配置\n[general]\nmusic_volume = 0.8\n".encode("gbk")),
    "R4 settings.json 存成 UTF-16 → 启动抛异常": ("settings.json", json.dumps({"general": {"language": "zh"}}).encode("utf-16")),
    "R5 settings.json general 是数字 → 启动抛异常": ("settings.json", b'{"general": 1}'),
    "R6 settings.json rules_v 是字符串 → 启动抛异常": ("settings.json", b'{"general": {"rules_v": "x"}}'),
    "R7 coins.json loan 是数字 → 启动抛异常": ("coins.json", b'{"balance": 5, "loan": 1.5}'),
    "R8 friends.json 一个好友是字符串 → 启动抛异常": ("friends.json", b'{"friends": {"a": "x"}}'),
    "R9 hall_of_fame.json v 是字符串 → 启动抛异常": ("hall_of_fame.json", b'{"v": "x"}'),
    "R10 hall_of_fame.json party 是列表 → 之后每一局都记不上": ("hof_party_list", b'{"v": 2, "party": []}'),
}

CHILD = r'''
import os, sys, json, traceback
sys.path.insert(0, os.environ["STRESS_SRC"])
sys.path.insert(0, os.path.join(os.environ["STRESS_SRC"], "tests"))
import logging; logging.disable(logging.CRITICAL)
d, case = sys.argv[1], sys.argv[2]
from seamstress import config
config.app_dir = lambda: d
try:
    if case == "hof_trunc":
        from seamstress.postgame import HallOfFame
        p = os.path.join(d, "hall_of_fame.json")
        n0 = os.path.getsize(p)
        HallOfFame(p)
        print(f"启动前 {n0}B → 启动后 {os.path.getsize(p)}B；目录：{sorted(os.listdir(d))}")
    elif case == "hof_party_list":
        from seamstress.postgame import HallOfFame, GameCtx
        import hof_fixtures as F
        h = HallOfFame(os.path.join(d, "hall_of_fame.json"))
        for gid in (1, 2):
            rep = F.report(gid, seed=gid, party=("sona",), kills=20); rep.ctx = GameCtx(rep)
            try:
                h.record(rep); print(f"第 {gid} 局记上了")
            except Exception as e:
                print(f"第 {gid} 局 record 抛 {type(e).__name__}: {e}")
    else:
        from seamstress import coins, friends, postgame
        cfg = config.load()
        h = postgame.HallOfFame(os.path.join(d, "hall_of_fame.json"))
        friends.Friends(os.path.join(d, "friends.json"))
        coins.Coins(os.path.join(d, "coins.json"))
        print("没抛异常；目录：", sorted(os.listdir(d)))
except Exception as e:
    tb = traceback.extract_tb(e.__traceback__)[-1]
    print(f"抛 {type(e).__name__}: {str(e)[:120]}  @ {os.path.basename(tb.filename)}:{tb.lineno}")
'''


def main():
    print(f"代码：{SRC}")
    for title, (name, data) in CASES.items():
        d = tempfile.mkdtemp(prefix="repro-", dir=os.environ.get("STRESS_TMP", "/tmp/stress-saves"))
        if name == "hof_trunc":
            src = open(os.path.join(os.environ.get("STRESS_TMP", "/tmp/stress-saves"), "golden", "heavy", "hall_of_fame.json"), "rb").read()
            open(os.path.join(d, "hall_of_fame.json"), "wb").write(src[: len(src) // 2])
        elif name == "hof_party_list":
            open(os.path.join(d, "hall_of_fame.json"), "wb").write(data)
        else:
            open(os.path.join(d, name), "wb").write(data)
        r = subprocess.run([sys.executable, "-I", "-c", CHILD, d, name], capture_output=True, text=True,
                           env={**os.environ, "STRESS_SRC": SRC})
        print(f"{title}\n    {(r.stdout + r.stderr).strip()[-400:]}")
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main()
