"""评分 v4 分位表校准：OP.GG 公开对局（去名的 jsonl，每行一局 game_detail）→ seamstress/playstyle_cal.py。

用法：python3 tools/score_calib.py <games.jsonl | riot-*.jsonl.gz> [--write] [--report]
  OP.GG 的 jsonl（score-rework/opgg-games-anon.jsonl）或 Riot 的去名 jsonl.gz（calib-data 分支，tools/riot_calib_fetch.py）
  --write   重写 seamstress/playstyle_cal.py（按分路的分位表）
  --report  打印新旧分布对比（偶数局拟合、奇数局留出验证）

OP.GG 的对局数据没有减伤、视野得分、排眼、治疗护盾、推塔伤害和时间线：这些小维度按「读不到」处理
（总承伤类小维度不计），所以视野打法相关的数是临时值，等 Riot Match-V5 数据复核。
原始数据不进仓库（网络盘 score-rework/）。
"""
from __future__ import annotations

import json
import os
import statistics as st
import sys
from collections import defaultdict
from statistics import NormalDist

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import playstyle, postgame as P, score8 as S  # noqa: E402

POS = {"TOP": "TOP", "JUNGLE": "JUNGLE", "MID": "MIDDLE", "ADC": "BOTTOM", "SUPPORT": "UTILITY"}
DROP = ("damageSelfMitigated", "visionScore", "damageDealtToTurrets", "damageDealtToBuildings")


def load(path: str) -> list:
    out, seen = [], set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            sig = (g["length"], tuple(sorted((p["champion_id"], p["stats"]["kill"], p["stats"]["death"])
                                             for tm in g["teams"] for p in tm["participants"])))
            if sig not in seen:
                seen.add(sig)
                out.append(g)
    return out


def build(g: dict):
    players, parts = [], []
    for ti, tm in enumerate(g["teams"]):
        team = 200 if (tm["participants"] and tm["participants"][0].get("team_key") == "RED") else 100
        for j, p in enumerate(tm["participants"]):
            s = p["stats"]
            pl = P.PlayerLine(key=f"{team}-{j}", name=f"{team}-{j}", champion=p.get("champion_name", ""),
                              champion_id=int(p["champion_id"]), team=team, mine=False, me=False, win=s.get("result") == "WIN",
                              kills=s["kill"], deaths=s["death"], assists=s["assist"], damage=s["total_damage_dealt_to_champions"],
                              taken=s["total_damage_taken"], heal=s.get("total_heal") or 0, gold=s["gold_earned"],
                              cs=(s.get("minion_kill") or 0) + (s.get("neutral_minion_kill") or 0), cc=s.get("time_ccing_others") or 0)
            pl.pos = POS.get(p.get("position"), "")
            pl.s = {"LEVEL": s.get("champion_level")}
            players.append(pl)
            parts.append({"championId": int(p["champion_id"]), "teamId": team, "kills": s["kill"], "deaths": s["death"],
                          "assists": s["assist"], "totalDamageDealtToChampions": s["total_damage_dealt_to_champions"],
                          "totalDamageTaken": s["total_damage_taken"], "goldEarned": s["gold_earned"],
                          "totalMinionsKilled": s.get("minion_kill") or 0, "neutralMinionsKilled": s.get("neutral_minion_kill") or 0,
                          "timeCCingOthers": s.get("time_ccing_others") or 0, "wardsPlaced": s.get("ward_place") or 0,
                          "visionWardsBoughtInGame": s.get("vision_wards_bought_in_game") or 0,
                          "champLevel": s.get("champion_level") or 0, "teamPosition": pl.pos})
    q = {"SOLORANKED": 420, "FLEXRANKED": 440}.get(g.get("type"), 400)
    rep = P.Report(game_id=0, mode="CLASSIC", length=float(g["length"]), win=False, players=players)
    rep.queue_id = q
    return rep, {"info": {"queueId": q, "mapId": 11, "participants": parts}}


def gv_of(g: dict):
    rep, match = build(g)
    gv = S.GV(rep, match, None)
    for pv in gv.pvs:
        for k in DROP:
            pv.f.pop(k, None)
    gv._opgg = True
    return gv


def load_riot(path: str) -> list:
    """tools/riot_calib_fetch.py 的去名 jsonl.gz → 每行一个 (match, timeline)。"""
    import gzip
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import riot_calib_fetch as F
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [{"_riot": F.restore(json.loads(line))} for line in f]


def gv_of_riot(g: dict):
    from cloudbot import adapter
    match, tl = g["_riot"]
    rep = adapter.build_report(match, tl, [])
    return S.GV(rep, rep.match, rep.timeline)


_gv_of_opgg = gv_of


def gv_of(g: dict):  # noqa: F811
    return gv_of_riot(g) if "_riot" in g else _gv_of_opgg(g)


def indices(gv) -> tuple[dict, list]:
    """(score8.score 的结果, 每人表现指数或 None)。"""
    tank = S.TANK
    if getattr(gv, "_opgg", False):
        S.TANK = lambda pv: None                # OP.GG 数据读不到减伤：总承伤类小维度不计
    try:
        res = S.score(gv)
    finally:
        S.TANK = tank
    out = []
    for i, pv in enumerate(gv.pvs):
        if pv.afk or all(v is None for v in res["dims"][i].values()):
            out.append(None)
        else:
            out.append(playstyle.index(S, gv, res, i, pv, S.DEFAULT_BASELINES)[0])
    return res, out


def fit(games: list) -> dict:
    by = defaultdict(list)
    for g in games:
        gv = gv_of(g)
        if gv.profile_id != "sr":
            continue
        _res, xs = indices(gv)
        for pv, x in zip(gv.pvs, xs):
            if x is not None:
                by[pv.role].append(x)
                by[""].append(x)                 # 无分路（自定义 / 分路缺失）用全体合并的表
    tab = {}
    for role, xs in sorted(by.items()):
        xs.sort()
        n = len(xs)
        tab[role] = [(round(xs[min(n - 1, max(0, round(p / 100 * (n - 1))))], 3),
                      round(playstyle.CAL_TARGET.get(p, playstyle.CAL_MU + playstyle.CAL_SD * NormalDist().inv_cdf(p / 100)), 3))
                     for p in playstyle.CAL_PCTS]
        tab[role + "#n"] = n
    return tab


def rescale_table(games: list) -> tuple[list, float]:
    """旧分（v3）阈值 → 同百分位的新分：[(旧, 新)]（旧分 0, 5, …, 100），以及两者 σ 之比（分差类阈值用）。"""
    old, new = [], []
    for g in games:
        gv = gv_of(g)
        if gv.profile_id != "sr":
            continue
        res, xs = indices(gv)
        for o, y, x in zip(res.get("v3", res["totals"]), res["totals"], xs):
            if x is not None:                      # res["totals"] 就是 playstyle.apply 的最终分（含对线对比）
                old.append(o)
                new.append(y)
    old.sort()
    new.sort()
    n = len(old)
    pairs = []
    for t in range(0, 101, 5):
        k = sum(1 for v in old if v < t)
        pairs.append((float(t), round(new[min(n - 1, k)] if k < n else 100.0, 1)))
    for j in range(1, len(pairs)):                 # 单调
        if pairs[j][1] < pairs[j - 1][1]:
            pairs[j] = (pairs[j][0], pairs[j - 1][1])
    return pairs, round(st.pstdev(new) / st.pstdev(old), 3)


def write(tab: dict, path: str, note: str, resc=None) -> None:
    lines = ['"""评分 v4 分位表（tools/score_calib.py 生成，不要手改）。', note, '"""', "", "CAL: dict = {"]
    for role in ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY", ""):
        if role in tab:
            lines.append(f"    {role!r}: (  # n = {tab[role + '#n']}")
            lines.extend(f"        ({x}, {y})," for x, y in tab[role])
            lines.append("    ),")
    lines.append("}")
    if resc:
        lines.append("")
        lines.append("# 旧（v3）总分阈值 → 同百分位的 v4 总分（commentary / roast 的门槛用，playstyle.th）")
        lines.append(f"RESCALE: tuple = {tuple(resc[0])!r}")
        lines.append(f"GAP_K: float = {resc[1]!r}                # v4 / v3 的 σ 之比（分差类门槛用）")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def report(games: list) -> None:
    rows = defaultdict(list)
    for g in games:
        gv = gv_of(g)
        if gv.profile_id != "sr":
            continue
        res, xs = indices(gv)
        old = res.get("v3", res["totals"])
        new = [0.0 if x is None else y for y, x in zip(res["totals"], xs)]
        for pv, o, n, x in zip(gv.pvs, old, new, xs):
            if x is not None:
                rows[g.get("id") or id(g)].append((S.disp(o), S.disp(n), pv.p.win))
    for k, label in ((0, "v3"), (1, "v4")):
        ts = [r[k] for v in rows.values() for r in v]
        span = [max(r[k] for r in v) - min(r[k] for r in v) for v in rows.values()]
        print(f"{label}: n={len(ts)} mean={st.mean(ts):.2f} sd={st.pstdev(ts):.2f} in9-12={sum(9 <= t <= 12 for t in ts) / len(ts):.0%} "
              f">=14={sum(t >= 14 for t in ts) / len(ts):.1%} <=7={sum(t <= 7 for t in ts) / len(ts):.1%} span={st.mean(span):.2f}")


if __name__ == "__main__":
    games = load_riot(sys.argv[1]) if sys.argv[1].endswith(".gz") else load(sys.argv[1])
    if "--write" in sys.argv:
        tab = fit(games[0::2])                 # 偶数局拟合，奇数局留出给 --report
        path = os.path.join(os.path.dirname(playstyle.__file__), "playstyle_cal.py")
        src = "Riot Match-V5 去名对局（calib-data 分支，NA，铁到王者）" if sys.argv[1].endswith(".gz") else "OP.GG 公开对局（铁到钻石）"
        note = f"样本：{src} {len(games)} 局，偶数局 {len(games[0::2])} 局拟合（2026-12-27）；目标：显示均值 10.0、σ 2.5。"
        write(tab, path, note)
        import importlib
        from seamstress import playstyle_cal
        importlib.reload(playstyle_cal)
        playstyle.CAL = playstyle_cal.CAL
        write(tab, path, note, rescale_table(games))
        print("written", {k: v for k, v in tab.items() if k.endswith("#n")})
    if "--report" in sys.argv:
        import importlib
        from seamstress import playstyle_cal
        importlib.reload(playstyle_cal)
        playstyle.CAL = playstyle_cal.CAL
        report(games[1::2])
