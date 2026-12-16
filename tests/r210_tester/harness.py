"""R210 tester harness: feed real Riot Match-V5 + Timeline-V5 JSON through the app's own path
(postgame.parse -> attach_match -> assign_titles -> score8.rate).

Raw data is NOT in the repo (it holds real names / puuids). Put files as
  $R210_REAL_DIR/m_<matchId>.json  and  $R210_REAL_DIR/t_<matchId>.json   (default /tmp/riot)
"""
from __future__ import annotations

import copy
import glob
import json
import os

from seamstress import matchdata as MD, postgame as P

REAL_DIR = os.environ.get("R210_REAL_DIR", "/tmp/riot")
INV = {v5: keys[0] for v5, keys in MD.EOG_TO_V5.items()}


def v5_to_eog(match: dict, me: int = 0, with_pos: bool = True) -> dict:
    """Build the client's end-of-game block from a V5 match (upper-case stat names, like the LCU)."""
    info = match["info"]
    parts = info["participants"]
    my_team = parts[me]["teamId"]
    teams = {}
    for p in parts:
        st = {eog: p[v5] for v5, eog in INV.items() if v5 in p}
        st["WIN"] = 1 if p.get("win") else 0
        for a, b in (("pentaKills", "PENTA_KILLS"), ("quadraKills", "QUADRA_KILLS"), ("tripleKills", "TRIPLE_KILLS"),
                     ("largestKillingSpree", "LARGEST_KILLING_SPREE")):
            st[b] = p.get(a, 0)
        q = {"puuid": p.get("puuid", ""), "riotIdGameName": p.get("riotIdGameName", ""),
             "riotIdTagLine": p.get("riotIdTagline", ""), "championId": p.get("championId", 0),
             "championName": p.get("championName", ""), "teamId": p["teamId"], "stats": st,
             "spell1Id": p.get("summoner1Id", 0), "spell2Id": p.get("summoner2Id", 0),
             "items": [p.get(f"item{i}", 0) for i in range(7)]}
        if with_pos and p.get("teamPosition"):
            q["selectedPosition"] = p["teamPosition"]
        if p.get("playerSubteamId"):
            q["playerSubteamId"] = p["playerSubteamId"]
        teams.setdefault(p["teamId"], []).append(q)
    return {"gameId": info["gameId"], "gameMode": info["gameMode"], "gameLength": info["gameDuration"], "queueId": info.get("queueId", 0),
            "localPlayer": {"puuid": parts[me].get("puuid", "")},
            "teams": [{"teamId": t, "isPlayerTeam": t == my_team,
                       "isWinningTeam": bool(ps and next(x for x in parts if x["teamId"] == t).get("win")),
                       "players": ps} for t, ps in teams.items()]}


def anonymize(match: dict, timeline: dict | None = None):
    """Replace names / puuids with placeholders (in place on copies)."""
    match = copy.deepcopy(match)
    mp = {}
    for i, p in enumerate(match["info"]["participants"]):
        mp[p.get("puuid", "")] = f"puuid-{i + 1}"
        p["puuid"] = f"puuid-{i + 1}"
        p["riotIdGameName"] = f"Player{i + 1}"
        p["riotIdTagline"] = "T"
        for k in ("summonerName", "summonerId", "profileIcon", "missions", "perks"):
            p.pop(k, None)
    match["metadata"]["participants"] = [mp.get(x, x) for x in match["metadata"].get("participants", [])]
    if timeline is not None:
        timeline = copy.deepcopy(timeline)
        timeline["metadata"]["participants"] = [mp.get(x, x) for x in timeline["metadata"].get("participants", [])]
        for p in timeline["info"].get("participants", []):
            p["puuid"] = mp.get(p.get("puuid", ""), "x")
    return match, timeline


def real_ids() -> list:
    return sorted(os.path.basename(f)[2:-5] for f in glob.glob(os.path.join(REAL_DIR, "m_*.json")))


def load(mid: str, anon: bool = True):
    with open(os.path.join(REAL_DIR, f"m_{mid}.json"), encoding="utf-8") as f:
        m = json.load(f)
    tp = os.path.join(REAL_DIR, f"t_{mid}.json")
    t = None
    if os.path.exists(tp):
        with open(tp, encoding="utf-8") as f:
            t = json.load(f)
    return anonymize(m, t) if anon else (m, t)


def rated(match, timeline=None, me: int = 0, rank=None, party=(), with_pos=True, use_match=True, eog=None):
    eog = eog or v5_to_eog(match, me, with_pos)
    rep = P.parse(eog)
    P.attach_match(rep, {"match": match if use_match else None, "timeline": timeline, "rank": rank})
    if party:
        P.mark_party(rep, {"puuids": [match["info"]["participants"][i]["puuid"] for i in party]})
    P.assign_titles(rep)
    return rep
