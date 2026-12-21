"""gaps2 第 3 项的工作进程：在**只装了一个版本**的进程里，用固定种子生成 N 局模拟对局，逐局写出
名人堂变化 / SS 币流水 / 战报数据（card_bundle 的非图片部分）/ 中转消息（discord_bot.bundle，含按中转代数降级后的包）。
图片只记 sha256（像素级对比不在范围内）。

必须分进程、隔离跑（python -I，不吃 PYTHONPATH / 用户 site）：
  STRESS_SRC=/home/user/seamstress-233 python3 -I stress/gaps2/equiv_worker.py --seed 1 --n 2000 --out /tmp/x233.jsonl
  STRESS_SRC=/home/user/seamstress     python3 -I stress/gaps2/equiv_worker.py --seed 1 --n 2000 --out /tmp/x240.jsonl
开关：bets_mini=False（2.4.0 默认）、ui_theme=""（老用户默认，格温深蓝）；数据目录预先放 settings.json（= 老用户，不走 2.4.0 的新装墨白）。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("STRESS_SRC") or sys.exit("要 STRESS_SRC")
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "saves"))
import _boot as B  # noqa: E402   （按 STRESS_SRC 选代码）

T0 = time.mktime((2026, 11, 1, 9, 0, 0, 0, 0, -1))
VERSIONS = ("16.22.700.1", "16.23.780.5", "16.24.846.9498", "16.25.900.2")


def h(b) -> str:
    if isinstance(b, str):
        b = b.encode()
    return "sha256:" + hashlib.sha256(b or b"").hexdigest()[:16]


def scrub(x):
    """图片 / 动图（base64）→ 哈希；其余原样。"""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            if k in ("images",) and isinstance(v, dict):
                out[k] = {kk: h(vv) for kk, vv in v.items()}
            elif k in ("motion", "png", "card_png") and isinstance(v, (str, bytes)) and v:
                out[k] = h(v)
            elif isinstance(v, (bytes, bytearray)):
                out[k] = h(bytes(v))
            else:
                out[k] = scrub(v)
        return out
    if isinstance(x, (list, tuple)):
        return [scrub(v) for v in x]
    if isinstance(x, (bytes, bytearray)):
        return h(bytes(x))
    return x


def diff(a, b, path="", out=None):
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            diff(a.get(k, "<无>"), b.get(k, "<无>"), f"{path}/{k}", out)
    elif a != b:
        out.append([path, a, b])
    return out


def gen_inputs(seed, n, modes=("CLASSIC", "ARAM", "KIWI")):
    rng = random.Random(f"equiv-{seed}")
    wts = {"CLASSIC": 5, "ARAM": 2, "KIWI": 3}
    out = []
    t = T0
    for i in range(n):
        t += rng.randint(1200, 9000)
        mode = rng.choices(list(modes), [wts[m] for m in modes])[0]
        out.append({"i": i, "gid": 5_000_000 + i, "t": t, "seed": rng.randint(0, 10 ** 6), "win": rng.random() < 0.5,
                    "party": rng.choice([(), ("sona",), ("sona", "jinx"), ("sona", "jinx", "ahri")]),
                    "kills": rng.choice([20, 40, 80, 210]), "penta": int(rng.random() < 0.02),
                    "length": rng.choice([240, 900, 1500, 1854, 2400, rng.randint(200, 3000)]),
                    "cid": rng.choice([887, 887, rng.randint(1, 170)]), "mode": mode,
                    "ver": rng.choice(VERSIONS), "aug_seed": rng.randint(0, 10 ** 6),
                    "lang": rng.choice(["zh", "zh", "en"]), "dmode": rng.choice(["webhook", "bot", "official"]),
                    "coins": rng.random() < 0.8, "fame": rng.random() < 0.8, "radar": rng.random() < 0.5,
                    "tarot": rng.random() < 0.3, "music": rng.choice([0, 0, 59, 600])})
    return out


def kiwi_ify(rep, a):
    rnd = random.Random(a["aug_seed"])
    rep.mode = "KIWI"
    rep.queue_id = 2400
    pool = B.AUG_IDS
    for p in rep.players:
        p.augments = rnd.sample(pool[:60] if p.me else pool, rnd.choice((3, 4, 4)))
    rep.match = {"info": {"gameId": rep.game_id, "gameVersion": a["ver"], "participants": []}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--out", required=True)
    ap.add_argument("--modes", default="CLASSIC,ARAM,KIWI", help="逗号分隔；去掉 KIWI = 不碰 2.4.0 的海克斯季成就")
    args = ap.parse_args()
    import logging
    if os.environ.get("EQ_DEBUG"):
        logging.basicConfig(level=logging.WARNING)
    else:
        logging.disable(logging.CRITICAL)
    # 省时间（两个版本同样处理）：整卡 GIF 动图不生成（→ 报告里写「未测」）；PNG 不真编码，写成「原始像素的 sha256」——
    # 比 PNG 字节更严格（逐像素），又省掉 zlib。
    import io
    from PIL import Image as _Img
    _save = _Img.Image.save

    def _fast_save(self, fp, format=None, **kw):
        if str(format or "").upper() == "PNG" and isinstance(fp, io.BytesIO):
            fp.write(b"RAWPX:" + self.mode.encode() + repr(self.size).encode() + hashlib.sha256(self.tobytes()).digest())
            return None
        return _save(self, fp, format, **kw)
    _Img.Image.save = _fast_save
    from seamstress import charts as _CH
    _CH._motion_gif = lambda cv, budget=None: (None, None)
    d = tempfile.mkdtemp(prefix="equiv-", dir="/dev/shm" if os.path.isdir("/dev/shm") else None)
    shutil.copyfile(os.path.join(SRC, "config.toml"), os.path.join(d, "config.toml"))
    with open(os.path.join(d, "settings.json"), "w", encoding="utf-8") as f:     # 老用户：settings.json 早就在
        json.dump({"general": {"player_confirmed": True, "onboard_v": 1, "language": "zh", "ui_theme": "",
                               "manage_hint_v": 1}}, f)
    clk = B.Clock(T0)
    real_time = time.time
    time.time = clk
    os.fsync = lambda fd: None
    from seamstress import achgen as A
    from seamstress import champs as CH
    from seamstress import version
    rows = A.synthetic_champs(170).rows + [{"id": 887, "alias": "Gwen", "name": "格温", "roles": ["Fighter"]}]
    CH.save_cache(os.path.join(d, "champions.json"), CH.Catalog(rows, "lcu", int(T0)))
    is240 = hasattr(__import__("seamstress.augments", fromlist=["x"]), "set_table")
    parts = B.boot(d, clk, with_table=B.aug_rows(B.AUG_IDS) if is240 else None)
    hof, hub, coins, cfg = parts["hof"], parts["hub"], parts["coins"], parts["cfg"]
    hof._save = lambda: None                  # 不每局写盘（比的是内存里的记录；最后单独比一次落盘字节）
    from seamstress import config
    from seamstress import discord_bot as DB
    from seamstress import postgame as P
    from seamstress.friends import pid as _pid
    import hof_fixtures as F
    _cb = P.card_bundle
    cap_box = {"cur": None}

    def _cb_wrap(*a_, **k_):                     # 战报数据 = bundle 里那一次 card_bundle 的返回（不多画一遍）
        r = _cb(*a_, **k_)
        if cap_box["cur"] is not None:
            cap_box["cur"].append(r)
        return r
    P.card_bundle = _cb_wrap
    g0 = cfg.general
    g0.update(ui_theme="", bets_mini=False)
    if "bets_mini" not in config.DEFAULT_GENERAL:
        g0.pop("bets_mini", None)
    meta = {"src": SRC, "app_version": version.APP_VERSION, "is240": is240, "python": sys.version.split()[0],
            "ui_theme": g0.get("ui_theme"), "bets_mini": g0.get("bets_mini", "<无此键>")}
    fo = open(args.out, "w", encoding="utf-8")
    fo.write(json.dumps({"meta": meta}, ensure_ascii=False) + "\n")
    t0 = real_time()
    prev = json.loads(json.dumps(hof.data, sort_keys=True, default=str))
    for a in gen_inputs(args.seed, args.n, tuple(args.modes.split(","))):
        clk.t = a["t"]
        rep = F.report(a["gid"], seed=a["seed"], win=a["win"], party=a["party"], kills=a["kills"], me_penta=a["penta"],
                       length=a["length"], t=a["t"])
        rep.game_id, rep.t, rep.new_party = a["gid"], a["t"], []
        for p in rep.players:
            if p.mine and p.me:
                p.champion_id = a["cid"]
        if a["mode"] == "KIWI":
            kiwi_ify(rep, a)
        elif a["mode"] == "ARAM":
            rep.mode, rep.queue_id, rep.match = "ARAM", 450, None
        else:
            rep.mode, rep.queue_id, rep.match = "CLASSIC", 420, None
        rep.ctx = P.GameCtx(rep)
        rec = {"i": a["i"], "in": {k: a[k] for k in ("gid", "mode", "win", "party", "length", "ver", "lang", "dmode")}}
        try:
            if any(p.party for p in rep.players if p.mine and not p.me):
                parts["friends"].record_game(rep, {_pid(p.puuid) for p in rep.players if p.mine and p.party}, hof.win_rate(), t=a["t"])
            hof.record(rep)
            n0 = len(coins.data["log"])
            got = hub.after_game(rep)
            if a["tarot"]:
                hub.tarot(random.Random(a["seed"]).sample(range(22), 3))
            if a["music"]:
                coins.music_tick(a["music"])
            # 流水有条数上限（满了以后 len 不再变），所以每局记最后 8 条，而不是按下标切
            rec["coins"] = {"got": got, "balance": coins.balance, "log_tail": coins.data["log"][-8:], "log_len": len(coins.data["log"])}
        except Exception as e:                       # noqa: BLE001
            rec["pipeline_err"] = f"{type(e).__name__}: {e}"
        rec["unlocked"] = [[p.name, sorted(p.unlocked or []), sorted(p.new_hidden or [])] for p in rep.players]
        cur = json.loads(json.dumps(hof.data, sort_keys=True, default=str))
        rec["hof_delta"] = diff(prev, cur)
        prev = cur
        g = dict(g0, language=a["lang"], discord_mode=a["dmode"], discord_coins=a["coins"], fame_announce=a["fame"],
                 discord_radar=a["radar"])
        cap = []
        cap_box["cur"] = cap
        try:
            random.seed(f"bundle-{a['gid']}")
            rep3 = copy.deepcopy(rep)
            bd = DB.bundle(rep3, dict(g), hof.found(), with_images=a["radar"], dedup=True, player_images=False)
            pack = cap[0] if cap else {}
            rec["card"] = scrub({k: v for k, v in pack.items() if k not in ("card", "trends", "motion")})
            rec["card_img"] = {k: h(pack.get(k) or b"") for k in ("card", "trends")}
            rec["relay"] = scrub(DB._for_relay("", bd, caps={"v": bd.get("v", 1), "gif": False}))
            rec["relay_old"] = {str(v): scrub(DB.downgrade(json.loads(json.dumps(bd)), v)) for v in (1, 2, 3, 4)}
        except Exception as e:                       # noqa: BLE001
            rec["relay_err"] = f"{type(e).__name__}: {e}"
        fo.write(json.dumps(rec, ensure_ascii=False, sort_keys=True, default=str) + "\n")
        if a["i"] % 200 == 0:
            print(f"  [{os.path.basename(SRC)}] {a['i']}/{args.n} {real_time() - t0:.0f}s", flush=True)
    # 最后：名人堂 / SS 币落盘字节
    hof._save = type(hof)._save.__get__(hof)
    hof._save()
    coins.flush()
    fin = {}
    for n in ("hall_of_fame.json", "coins.json", "friends.json"):
        p = os.path.join(d, n)
        if os.path.exists(p):
            with open(p, "rb") as f:
                fin[n] = json.loads(f.read())
    fo.write(json.dumps({"final": fin, "secs": round(real_time() - t0, 1)}, ensure_ascii=False, sort_keys=True) + "\n")
    fo.close()
    shutil.rmtree(d, ignore_errors=True)
    print(f"[{os.path.basename(SRC)}] 完成 {args.n} 局 {real_time() - t0:.0f}s → {args.out}")


if __name__ == "__main__":
    main()
