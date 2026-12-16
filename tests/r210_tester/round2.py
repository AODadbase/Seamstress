"""R210 round-2 tester: run every cached real match through the app path, dump scores / comments, render cards.

    python -m tests.r210_tester.round2 dump   [out.json]     scores + comments for all matches in the data dirs
    python -m tests.r210_tester.round2 card <matchId> <out.png> [lang] [layout] [anon]

Data dirs: $R210_DIRS (":"-separated; default /tmp/riot_george:/tmp/riot). Raw data never enters the repo.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

from seamstress import charts, postgame as P, score8 as S
from tests.r210_tester import harness as H

DIRS = os.environ.get("R210_DIRS", "/tmp/riot_george:/tmp/riot").split(":")
OWNER = ""
for _f in (os.environ.get("R210_OWNER_PUUID_FILE", ""), "/home/user/.george_puuid", os.path.expanduser("~/.george_puuid")):
    if _f and os.path.exists(_f):
        OWNER = open(_f).read().strip()
        break


def ids():
    out = {}
    for d in DIRS:
        for f in sorted(glob.glob(os.path.join(d, "m_*.json"))):
            out.setdefault(os.path.basename(f)[2:-5], d)
    return out


def load(mid, d):
    m = json.load(open(os.path.join(d, f"m_{mid}.json"), encoding="utf-8"))
    tp = os.path.join(d, f"t_{mid}.json")
    t = json.load(open(tp, encoding="utf-8")) if os.path.exists(tp) else None
    return m, t


def rep_of(mid, d, timeline=True, me=None, party=None):
    m, t = load(mid, d)
    parts = m["info"]["participants"]
    if me is None:
        me = next((i for i, p in enumerate(parts) if p.get("puuid") == OWNER), 0)
    rep = H.rated(m, t if timeline else None, me=me,
                  rank={"tier": "EMERALD", "division": "IV", "n": 9} if m["info"].get("queueId") in (420, 440) else None,
                  party=party if party is not None else ())
    return rep, m, t


def dump(out="/tmp/r2/dump.json"):
    rows = []
    for mid, d in ids().items():
        try:
            rep, m, t = rep_of(mid, d)
        except Exception as e:                       # a crash here is itself a finding
            rows.append({"mid": mid, "error": repr(e)})
            continue
        info = m["info"]
        byp = {p.get("puuid"): p for p in info["participants"]}
        g = {"mid": mid, "mode": rep.mode, "queue": info.get("queueId"), "len": info["gameDuration"], "tl": bool(t), "win": rep.win,
             "profile": (rep.score8 or {}).get("profile"), "remake": (rep.score8 or {}).get("remake"),
             "comments": {k: v for k, v in (rep.comments or {}).items() if k in ("status", "by")}, "players": []}
        for p in rep.players:
            raw = byp.get(p.key, {})
            g["players"].append({
                "name": p.name, "champ": p.champion, "role": getattr(p, "role", ""), "mine": p in rep.mine, "me": p.me, "win": bool(p.win),
                "k": p.kills, "d": p.deaths, "a": p.assists, "dmg": p.damage, "cs": p.cs, "total": p.total, "disp": S.disp_text(p.total),
                "trank": getattr(p, "trank", 0), "grank": getattr(p, "grank", 0), "mvp": p.mvp, "afk": getattr(p, "afk", False),
                "six": dict(p.six or {}), "title": p.title, "btitle": getattr(p, "btitle", ""), "place": getattr(p, "place", 0),
                "sub": getattr(p, "sub", 0), "cm_zh": (rep.comments or {}).get("zh", {}).get(p.key, ""),
                "cm_en": (rep.comments or {}).get("en", {}).get(p.key, ""), "gold": raw.get("goldEarned", 0),
                "placement": raw.get("placement", 0)})
        rows.append(g)
    json.dump(rows, open(out, "w"), ensure_ascii=False)
    print(len(rows), "matches ->", out)


def card(mid, out, lang="zh", layout="wide", anon="1", timeline="1"):
    d = ids()[mid]
    rep, m, t = rep_of(mid, d, timeline=timeline == "1")
    if anon == "1":
        k = 0
        for p in rep.players:
            if not p.me:
                k += 1
                p.name = f"Player{k}"
    t0 = time.perf_counter()
    pack = P.card_bundle(rep, lang, {"discord_card_layout": layout, "language": lang})
    dt = time.perf_counter() - t0
    if pack["card"]:
        open(out, "wb").write(pack["card"])
    print(mid, rep.mode, lang, layout, "card", len(pack["card"] or b""), "B", pack["info"], f"bundle {dt * 1000:.0f} ms")
    return rep, pack


if __name__ == "__main__":
    {"dump": dump, "card": card}[sys.argv[1]](*sys.argv[2:])
