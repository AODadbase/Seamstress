"""生成 tests/fixtures/ui/*.json（P0 合同夹具，A.4 每个接口每个状态）。

每个文件是 `POST /api/<name>` 的**完整外壳**（A.4 v4）：
    成功 {"ok": true, "data": …}；业务错误 {"ok": false, "error": "<code>", "extra": {…}}；其他异常 {"ok": false, "error": "<message>"}。
文件名 `<接口>.<状态>.json`；`_index.json` 列出每个接口的全部状态，Tester 的 `page.route('**/api/**')` 按它取用。

数据是确定的假数据（固定随机种子），与代码无关；改合同时改这里再运行：
    python3 tests/make_ui_fixtures.py          # 重写
    python3 tests/make_ui_fixtures.py --check  # 只检查（tests/test_ui_fixtures.py 也会检查）
"""
from __future__ import annotations

import copy
import json
import os
import random
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ui")
T0 = 1733300000                 # 示例时间戳（与 plan 示例一致）
DAY = "2026-12-04"
ROUND = "7302948811"
LAST_ROUND = "7302948000"           # 上一局（已结算）
SIX = ("kda", "dmg", "tank", "farm", "cc", "vision")
SIX_LABELS = {"zh": ["KDA", "输出", "承伤", "发育", "控制", "视野"], "en": ["KDA", "Damage", "Tank", "Farm", "CC", "Vision"]}
SIX_LABELS_NV = {"zh": ["KDA", "输出", "承伤", "发育", "控制", "存活"], "en": ["KDA", "Damage", "Tank", "Farm", "CC", "Survival"]}
KILL_GOLD, ASSIST_GOLD = 300, 150
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from seamstress import sixdim as SIXDIM  # noqa: E402  WS3：子指标 id / 名字 / 显示格式只取自 sixdim（不跑评分）
SUB_IDS = {k: [m.id for m in SIXDIM.METRICS[k]] for k in SIX}
# R210（sv 3）：八维轴 / 子指标 id 只取自 score8（不跑评分）；数值是夹具自己的确定假数据
from seamstress import score8 as S8  # noqa: E402
AXES8 = tuple(S8.DIMS)
SUB_IDS8 = {k: [m.id for m in S8.METRICS if m.dim == k] for k in AXES8}
# WS3：播报称号（broadcast.py 的 id；夹具按下标轮流取）
BT = ("main_carry", "the_wall", "lifeline", "tempo_player", "cs_machine", "map_awareness", "engage_tank", "kda_master",
      "siege_engine", "assist_master", "glass_cannon", "rampage", "sustain", "cc_core", "economy_core", "ward_hunter")
# R210 rework：一句话评价（夹具自己的固定句子，不跑 commentary）
# 每人一句短评（ui-spec v6：中文 ≤ 18 字 / 英文 ≤ 36 字符；只有自家人有）
CM = (("下路收费站开张，过路先交人头。", "Bot lane toll booth: pay in kills."),
      ("野区常客，龙坑比自家泉水还熟。", "Lives in the dragon pit now."),
      ("护盾不要钱，全队血条焊死了。", "Shields so thick nobody saw HP move."),
      ("被单杀四次还在硬打，下把换个英雄吧。", "Solo-killed 4x, still forcing top."),
      ("最后离开泉水，最先交出闪现。", "Last out of base, first to Flash."))
assert all(len(z) <= 18 and len(e) <= 36 for z, e in CM)


def _raw8(mid, role, score):
    """小维度的示例原值：分路基线的中位数 × 与得分相称的倍数（50 分 = 中位数），量级和真实对局一致。"""
    rows = S8.BASE.get(mid) or {}
    row = rows.get(role) or (next(iter(rows.values())) if rows else None)
    p50 = float(row[0]) if row else 1.0
    good = float(row[1]) if row else 2.0
    v = p50 + (good - p50) * (score - 50) / 40.0
    return round(v if S8.BY_ID[mid].kind == "diff" else max(0.0, v), 3)


WR_ME = 0.566                   # 夹具里"我"的总胜率（使 86 局 / 53 胜 → 场次 57 + 默契 25 = 82，A.4 #6 例子）


def aff(games, wins, wr_me=WR_ME):
    """E.5 亲和度（Amendment 7 / gate P1）：两部分各自 half-up 取整，总分 = 两部分之和。夹具独立实现，不 import 代码。"""
    import math
    g = math.floor(60 * (1 - math.exp(-games / 30)) + 0.5)
    syn = 20 if games < 5 else math.floor(40 * min(1.0, max(0.0, 0.5 + 2.5 * (wins / games - wr_me))) + 0.5)
    return g + syn, {"games": g, "synergy": syn}


def fr(games, wins):
    """party_view.members[].friend：{games, wins, affinity}。"""
    return {"games": games, "wins": wins, "affinity": aff(games, wins)[0]}

# ---------------------------------------------------------------- 外壳


def ok(data):
    return {"ok": True, "data": data}


def err(code, **extra):
    e = {"ok": False, "error": code}
    if extra:
        e["extra"] = extra
    return e


# ---------------------------------------------------------------- 人物

P_ME, P_SONA, P_JINX, P_MU, P_FAR = "a1b2c3d4e5f60718", "5b0a7e11c2d3f405", "9c8d7e6f5a4b3c21", "0f1e2d3c4b5a6978", "77aa88bb99cc00dd"
PEOPLE = {
    P_ME: {"name": "George", "tag": "CN1", "level": 212, "role": "MIDDLE"},
    P_SONA: {"name": "Sona酱", "tag": "0001", "level": 88, "role": "UTILITY"},
    P_JINX: {"name": "金克斯大王", "tag": "JINX", "level": 340, "role": "BOTTOM"},
    P_MU: {"name": "阿木", "tag": "MU", "level": 57, "role": "JUNGLE"},
    P_FAR: {"name": "Faraway", "tag": "EUW", "level": 120, "role": "TOP"},
}
LONG20 = "缝纫机大师傅之金剪刀与银针线的传说"           # 17 个汉字 + 下面补到 20
LONG20 = (LONG20 + "一二三")[:20]
LONG60 = "Extremely Long Summoner Name That Keeps Going And Going Fine"[:60]


def nm(pid):
    return PEOPLE[pid]["name"]


def member(pid, *, me=False, seamstress=True, version="2.0.2", old=False, friend=None, fame=None):
    p = PEOPLE[pid]
    return {"pid": pid, "name": p["name"], "tag": p["tag"], "level": p["level"], "role": p["role"], "me": me,
            "seamstress": seamstress, "version": version, "old": old, "friend": friend, "fame": fame}


def stranger(name="路人甲", role="TOP"):
    return {"pid": "", "name": name, "tag": "", "level": 0, "role": role, "me": False, "seamstress": False,
            "version": "", "old": False, "friend": None, "fame": None}


def members_full():
    return [member(P_ME, me=True, fame={"id": "hf_shears", "state": "active"}),
            member(P_SONA, friend=fr(86, 53), fame={"id": "hf_shears", "state": "contested"}),
            member(P_JINX, friend=fr(41, 22), fame={"id": "hf_velvet", "state": "active"}),
            member(P_MU, version="2.0.1", old=True),
            stranger()]


# ---------------------------------------------------------------- 压注计算（E.7 预览公式，夹具自洽用）

def fee_of(gross):
    return min(gross, max(1, gross // 20)) if gross > 0 else 0


def k_of(market):
    return 2 if market == "both" else 1


def stake_line(market, stakes, pid, me_pid=P_ME, synced=True):
    s = stakes[pid]
    k = k_of(market)
    others = {q: v for q, v in stakes.items() if q != pid and v > 0}
    gross = sum(min(k * s, v) for v in others.values())
    lose = min(s, sum(k * v for v in others.values()))
    return {"pid": pid, "name": nm(pid), "amount": s, "me": pid == me_pid, "synced": synced,
            "win_if_right": gross - fee_of(gross), "lose_max": lose}


def market_view(market, stakes, me_pid=P_ME, unsynced=()):
    k = k_of(market)
    mine = stakes.get(me_pid, 0)
    others = [(q, v) for q, v in stakes.items() if q != me_pid and v > 0]
    gross = sum(min(k * mine, v) for _, v in others) if mine else 0
    return {"id": market, "pool": sum(stakes.values()), "mine": mine,
            "stakes": [stake_line(market, stakes, q, me_pid, synced=q not in unsynced) for q in stakes],
            "win_if_right": gross - fee_of(gross), "gross_if_right": gross, "fee_if_right": fee_of(gross),
            "from": [{"pid": q, "name": nm(q), "amount": min(k * mine, v)} for q, v in others] if mine else [],
            "lose_max": min(mine, sum(k * v for _, v in others))}


STAKES = {"dmg": {P_ME: 50, P_SONA: 30, P_JINX: 100}, "tank": {P_ME: 20, P_MU: 40}, "both": {P_JINX: 30}}

def settle_digest(result: dict) -> str:
    """E.7 第 5 步 digest 的独立实现（不 import bets；gate P3 条件 1）：去掉全部 name / digest，
    json.dumps(sort_keys, 紧凑分隔, ensure_ascii=False)，sha1 前 12 位。"""
    import hashlib

    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in ("name", "digest")}
        if isinstance(o, list):
            return [strip(v) for v in o]
        return o
    s = json.dumps(strip(result), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def with_digest(result: dict) -> dict:
    result["digest"] = settle_digest(result)
    return result


def refunded(result: dict) -> dict:
    """整局退还（没有锁定快照 / 中转离线）：每个有注的盘口 refund + void、winners / pairs 空、delta / fee 全 0
    （E.7 Amendment 7 / gate P3 第 2 条），digest 重算。"""
    out = copy.deepcopy(result)
    for m in out["markets"]:
        m.update({"winners": [], "refund": True, "void": True, "pairs": []})
        for l in m["lines"]:
            l.update({"delta": 0, "fee": 0})
    return with_digest(out)


# 本局（ROUND）结算：dmg 金克斯第一；tank 第一是没装 Seamstress 的路人 → 全退；both 只有一人押 → 不动币。
# 与 bets.settle 的真实输出逐字段相同（gate P3 条件 1）：lines 按 pid、pairs 按 (from, to) 排好，digest 是真值。
SETTLE = with_digest({"round": ROUND, "markets": [
    {"id": "dmg", "winners": [P_JINX], "refund": False, "void": False,
     "lines": sorted([{"pid": P_JINX, "name": nm(P_JINX), "stake": 100, "delta": 76, "fee": 4},
                      {"pid": P_ME, "name": nm(P_ME), "stake": 50, "delta": -50, "fee": 0},
                      {"pid": P_SONA, "name": nm(P_SONA), "stake": 30, "delta": -30, "fee": 0}], key=lambda l: l["pid"]),
     "pairs": sorted([[P_ME, P_JINX, 50], [P_SONA, P_JINX, 30]])},
    {"id": "tank", "winners": [], "refund": True, "void": False,
     "lines": sorted([{"pid": P_ME, "name": nm(P_ME), "stake": 20, "delta": 0, "fee": 0},
                      {"pid": P_MU, "name": nm(P_MU), "stake": 40, "delta": 0, "fee": 0}], key=lambda l: l["pid"]),
     "pairs": []},
    {"id": "both", "winners": [], "refund": True, "void": False,
     "lines": [{"pid": P_JINX, "name": nm(P_JINX), "stake": 30, "delta": 0, "fee": 0}], "pairs": []}]})

DUEL = {"title": "hf_shears", "round": ROUND, "winner": P_ME,
        "scores": {P_ME: [18, 41200, 0.71, 2], P_SONA: [31, 9800, 0.66, 5]},
        "lines": [{"pid": P_ME, "stake": 30, "delta": 29, "fee": 1}, {"pid": P_SONA, "stake": 30, "delta": -30, "fee": 0}],
        "pairs": [[P_SONA, P_ME, 30]], "void": False}


def last_block():
    out = {"round": "7302948000", "t": T0 - 2400, "my_delta": -50, "markets": []}
    for m in SETTLE["markets"]:
        out["markets"].append({"id": m["id"], "winners": m["winners"], "refund": m["refund"],
                               "lines": [{"pid": l["pid"], "name": l["name"], "delta": l["delta"], "fee": l["fee"]}
                                         for l in m["lines"]]})
    return out


# ---------------------------------------------------------------- party_view

def relay(configured=True, connected=True, proto=2, error="", sync=False):
    return {"configured": configured, "connected": connected, "proto": proto, "error": error, "sync": sync}


def bets(state, reason="", markets=(), timer=None, rnd=ROUND, loan_room=420):
    return {"state": state, "reason": reason, "round": rnd if state != "closed" else "", "timer": timer,
            "max_stake": 300, "min_stake": 10, "loan_room": loan_room, "markets": list(markets)}


def party_view(phase="ChampSelect", rel=None, mem=None, bt=None, last=None, duels=(), balance=1240, board_rev=5, in_lobby=True):
    return {"relay": rel or relay(), "phase": phase, "me_pid": P_ME, "board_rev": board_rev, "in_lobby": in_lobby,
            "members": mem if mem is not None else members_full(),
            "bets": bt or bets("open", timer=72, markets=[market_view(m, s) for m, s in STAKES.items()]),
            "last": last, "balance": balance, "duels": list(duels), "fame_day": DAY}


def duel_view(state, result=None, rematch=False, holder=None, cost=60):
    return {"title": "hf_shears", "state": state, "round": ROUND, "rematch": rematch,
            "members": [{"pid": P_ME, "name": nm(P_ME), "stake": 30, "me": True},
                        {"pid": P_SONA, "name": nm(P_SONA), "stake": 30, "me": False}],
            "holder": holder, "result": result, "rematch_cost": cost}


def party_view_states():
    open_markets = [market_view(m, s) for m, s in STAKES.items()]
    me_only = [member(P_ME, me=True)]
    lit = [member(P_ME, me=True), member(P_SONA, friend=fr(86, 53)),
           member(P_MU, version="2.0.1", old=True), stranger()]
    no_relay_members = [member(P_ME, me=True)] + [dict(stranger(nm(p), PEOPLE[p]["role"]), level=PEOPLE[p]["level"],
                                                       tag=PEOPLE[p]["tag"]) for p in (P_SONA, P_JINX)]
    won = {"winner": P_ME, "scores": DUEL["scores"], "lines": [{"pid": l["pid"], "delta": l["delta"]} for l in DUEL["lines"]]}
    lost = {"winner": P_SONA, "scores": {P_ME: [31, 9800, 0.66, 5], P_SONA: [18, 41200, 0.71, 2]},
            "lines": [{"pid": P_SONA, "delta": 29}, {"pid": P_ME, "delta": -30}]}
    fame_states = members_full()
    fame_states[0]["fame"] = {"id": "hf_shears", "state": "challenging"}
    fame_states[1]["fame"] = {"id": "hf_shears", "state": "lost"}
    fame_states[2]["fame"] = {"id": "hf_prism_crown", "state": "active"}
    fame_states[3]["fame"] = {"id": "hf_velvet", "state": "none"}
    return {
        # E.9 组排页 11 个状态
        "no_relay": party_view("Lobby", relay(False, False, 0), no_relay_members, bets("closed", "no_relay"), board_rev=0),
        # UI 刷新 2.2 §3.3：没连中转、也没进大厅（George 截图的状态）：只有自己，in_lobby = false
        "no_relay_nolobby": party_view("None", relay(False, False, 0), [member(P_ME, me=True)], bets("closed", "no_relay"), board_rev=0,
                                       in_lobby=False),
        "old_relay": party_view("ChampSelect", relay(proto=1), [member(P_ME, me=True), member(P_SONA, version="2.0.1", old=True)],
                                bets("closed", "old_relay")),
        "solo": party_view("Lobby", mem=me_only, bt=bets("closed", "solo")),
        "lobby": party_view("Lobby", mem=lit, bt=bets("closed", "phase")),     # Amendment 7：阶段不在窗口内
        "open": party_view(),
        "open_unsynced": party_view(bt=bets("open", timer=41, markets=[market_view("dmg", STAKES["dmg"], unsynced=(P_ME,)),
                                                                        market_view("tank", STAKES["tank"]),
                                                                        market_view("both", {})])),
        "open_empty": party_view(bt=bets("open", timer=88, markets=[market_view(m, {}) for m in ("dmg", "tank", "both")])),
        "locked": party_view("InProgress", bt=bets("locked", markets=open_markets)),
        "settling": party_view("WaitingForStats", bt=bets("settling", markets=open_markets)),
        "settled": party_view("EndOfGame", bt=bets("settled", markets=open_markets), last=last_block(), balance=1190),
        "cancelled": party_view("Matchmaking", bt=bets("cancelled", markets=[market_view(m, {}) for m in ("dmg", "tank", "both")])),
        "reconnecting": party_view("ChampSelect", relay(connected=False, proto=2, error="reconnecting"),
                                   bt=bets("closed", "offline")),
        # 其余关闭原因（A.4 #2 reason 全集）
        "closed_not_party": party_view("ChampSelect", mem=[member(P_ME, me=True), stranger()], bt=bets("closed", "not_party")),
        "closed_mode": party_view("ChampSelect", bt=bets("closed", "mode")),
        "closed_disabled": party_view("ChampSelect", bt=bets("closed", "disabled")),
        "temp_round": party_view(bt=bets("open", timer=60, rnd="cs-0a1b2c3d4e5f", markets=open_markets)),
        "in_debt": party_view(bt=bets("open", timer=50, loan_room=0, markets=open_markets), balance=35),
        # 2′ 名人堂称号与单挑
        "fame_ribbons": party_view(mem=fame_states),
        "duel_pending": party_view(duels=[duel_view("pending")]),
        "duel_locked": party_view("InProgress", bt=bets("locked", markets=open_markets), duels=[duel_view("locked")]),
        "duel_won": party_view("EndOfGame", bt=bets("settled", markets=open_markets), last=last_block(),
                               duels=[duel_view("settled", won, holder={"pid": P_ME, "name": nm(P_ME)})]),
        "duel_lost": party_view("EndOfGame", bt=bets("settled", markets=open_markets), last=last_block(),
                                duels=[duel_view("settled", lost, holder={"pid": P_SONA, "name": nm(P_SONA)}, cost=60)]),
        "duel_rematch": party_view(duels=[duel_view("pending", rematch=True, holder={"pid": P_SONA, "name": nm(P_SONA)}, cost=120)]),
        "duel_void": party_view("EndOfGame", bt=bets("settled", markets=open_markets), last=last_block(),
                                duels=[duel_view("void")]),
        "long_names": party_view(mem=[dict(member(P_ME, me=True), name=LONG20),
                                      dict(member(P_SONA, friend=fr(3, 1)), name=LONG60),
                                      stranger(LONG20)]),
    }


# ---------------------------------------------------------------- coins / loan

def loan(debt=0, principal=0, interest=0, cap=0, pending=None, nxt=0, total=None):
    # Amendment 7 / gate P2：interest_total = 这笔欠款累计计过的利息（还掉利息不减），"最多再加" = cap − total
    return {"limit": 620, "debt": debt, "principal": principal, "interest": interest,
            "interest_total": interest if total is None else total, "interest_cap": cap, "rate": 0.10,
            "next_charge_t": nxt, "pending": pending, "parts": {"base": 200, "titles": 180, "achievements": 240}}


UNLOCK_AMOUNTS = {"personal": {"silver": 2, "gold": 6, "prism": 30}, "team": {"silver": 1, "gold": 4, "prism": 20},
                  "champion": {"silver": 0, "gold": 2, "prism": 12}, "hidden": {"silver": 5, "gold": 15, "prism": 60},
                  "flagship": 100}


def coins(balance=1240, earned=(10, 0, 6, 16, 12), ln=None, log=None, bets_net=-50):
    e = list(earned)
    return {"balance": balance, "day": DAY, "reset_hour": 7, "today_net": sum(e) + bets_net,   # UI 刷新 2.2 §3.7：今日赚币 + 押注 / 单挑净额
            "rules": [{"id": "launch", "amount": 10, "cap": 10, "earned": e[0]},
                      {"id": "tarot", "amount": 5, "cap": 5, "earned": e[1]},
                      {"id": "music", "amount": 2, "per_min": 10, "cap": 10, "earned": e[2]},
                      {"id": "party_game", "amount": 8, "cap": 40, "earned": e[3]},
                      {"id": "unlock", "amounts": UNLOCK_AMOUNTS, "earned": e[4]}],
            "loan": ln or loan(),
            "log": log if log is not None else [
                # 显示行（E.6 Amendment 7 / gate P2 第 2 条）：一个 round 一行，amount = 净输赢（毛赢 80），fee 另给
                {"t": T0, "kind": "bet_settle", "amount": 80, "fee": 4, "round": LAST_ROUND, "bal": 1240,
                 "zh": "押注结算", "en": "Bets settled"},
                {"t": T0 - 3600, "kind": "launch", "amount": 10, "bal": 1160, "zh": "每日启动", "en": "Daily launch"},
                {"t": T0 - 7200, "kind": "unlock", "amount": 12, "bal": 1150, "zh": "解锁 3 个成就", "en": "3 achievements unlocked"}]}


# ---------------------------------------------------------------- friends

def friend_row(pid, online, games, wins, role, pt, last_t, ver="2.0.2"):
    p = PEOPLE[pid]
    total, parts = aff(games, wins)
    return {"pid": pid, "name": p["name"], "tag": p["tag"], "online": online, "games": games, "wins": wins,
            "wr": round(wins / games, 3) if games else 0, "affinity": total, "aff_parts": parts, "main_role": role,
            "party_titles": pt, "last_t": last_t, "ver": ver}


FRIENDS = [friend_row(P_SONA, True, 86, 53, "UTILITY", 23, T0),
           friend_row(P_JINX, True, 41, 22, "BOTTOM", 9, T0 - 86400),
           friend_row(P_MU, False, 4, 1, "", 0, T0 - 3 * 86400, "2.0.1")]


def profile(pid):
    p = PEOPLE[pid]
    return {"type": "profile", "pid": pid, "name": p["name"], "tag": p["tag"], "ver": "2.0.2", "level": p["level"],
            "games": 540, "wins": 290, "main_role": p["role"], "roles": {p["role"]: 300},
            "top_champs": [{"cid": 37, "name": "娑娜", "games": 120, "wins": 70}, {"cid": 117, "name": "璐璐", "games": 60, "wins": 31}],
            "ach_found": 180, "ach_total": 1617, "titles_found": 61,
            "showcase": ["pentas_10", "sp_hexagon", "streak_10", "fr_games_100", "coin_both_1", "champ_pentas@887"],
            "t": T0 - 600}


def duo(games=86, wins=53, recent=True):
    return {"games": games, "wins": wins, "wr": round(wins / games, 3) if games else 0, "affinity": aff(games, wins)[0],
            "aff_parts": aff(games, wins)[1], "roles_me": {"MIDDLE": 40, "TOP": 6}, "roles_them": {"UTILITY": 70},
            "modes": {"CLASSIC": 36, "ARAM": 50}, "party_titles": ["comeback", "stomp"],
            "bet_net": 120, "bet_won": 300, "bet_lost": 180, "bet_today": {"won": 30, "lost": 0},
            "recent": [{"game": int(ROUND), "t": T0, "win": True, "mode": "CLASSIC",
                        "me": {"champion": "格温", "cid": 887, "k": 12, "d": 2, "a": 20},
                        "them": {"champion": "娑娜", "cid": 37, "k": 1, "d": 5, "a": 27}}] if recent else []}


# ---------------------------------------------------------------- 对局（game_detail v2）

# 我方：金克斯大王 / George / 阿木 / 路人甲 / Sona酱；敌方 5 人。数值：k d a dmg taken mitig heal gold cs lvl cc vision
ROSTER = [
    # name, pid, champion, cid, pos, me, party, k, d, a, dmg, taken, mitig, heal, gold, cs, lvl, cc, vision
    ("金克斯大王", P_JINX, "金克斯", 222, "BOTTOM", False, True, 14, 3, 9, 45012, 18200, 6100, 3100, 17650, 262, 18, 21, 22),
    ("George", P_ME, "格温", 887, "MIDDLE", True, True, 12, 2, 20, 41200, 24100, 15300, 8900, 16420, 231, 18, 34, 31),
    ("阿木", P_MU, "李青", 64, "JUNGLE", False, True, 8, 6, 17, 24800, 33900, 21400, 9600, 13900, 168, 17, 58, 47),
    ("路人甲", "", "盖伦", 86, "TOP", False, True, 4, 7, 10, 22100, 41000, 26000, 7400, 12480, 205, 17, 19, 18),
    ("Sona酱", P_SONA, "娑娜", 37, "UTILITY", False, True, 1, 7, 27, 9800, 12900, 3400, 15200, 9620, 31, 15, 41, 88),
    ("亚索不快乐", "", "亚索", 157, "MIDDLE", False, False, 9, 9, 6, 31000, 26400, 9000, 4200, 14210, 240, 17, 12, 19),
    ("Teemo4Life", "", "提莫", 17, "TOP", False, False, 6, 8, 7, 27500, 22800, 7100, 1900, 12700, 211, 17, 26, 25),
    ("中单小王子", "", "阿狸", 103, "BOTTOM", False, False, 5, 7, 9, 20300, 15900, 4300, 2300, 12100, 225, 16, 17, 21),
    ("KoreanJungler", "", "赵信", 5, "JUNGLE", False, False, 4, 8, 11, 17700, 29800, 14800, 8100, 11850, 151, 16, 31, 40),
    ("辅助不送", "", "锤石", 412, "UTILITY", False, False, 1, 7, 16, 7600, 21300, 9400, 1100, 8340, 38, 14, 64, 96),
]


def _ranks(vals):
    s = sorted(vals, reverse=True)
    return [s.index(v) + 1 for v in vals]


def build_game(*, mode="CLASSIC", length=1854, with_thread=True, v=3, arena=False, timeline=True, penta=False,
               bets_out=None, duels_out=None, roster=None):
    """game_detail v2（D.3）。`players` 下标 = teams[0].players + teams[1].players 依次展开。"""
    rng = random.Random(7)
    roster = roster or ROSTER
    no_vision = mode in ("ARAM", "KIWI", "URF", "CHERRY", "STRAWBERRY", "ULTBOOK", "ONEFORALL")
    players = []
    for i, r in enumerate(roster):
        (name, pid, champ, cid, pos, me, party, k, d, a, dmg, taken, mitig, heal, gold, cs, lvl, cc, vis) = r
        # 峡谷 / 大乱斗：前一半 100、后一半 200；斗魂竞技场：两人一队，100、200 … 800
        team = 100 * (i // 2 + 1) if arena else (100 if i < len(roster) // 2 else 200)
        dead = d * (8 + lvl * 1.6) * 0.75
        players.append({"name": name, "pid": pid, "champion": champ, "cid": cid, "pos": "" if no_vision else pos,
                        "me": me, "party": party, "team": team, "k": k, "d": d, "a": a, "dmg": dmg, "taken": taken,
                        "mitigated": mitig, "heal": heal, "gold": gold, "cs": cs, "level": lvl, "cc": cc, "vision": vis,
                        "dead": round(dead), "dead_est": True})
    # game.players 的下标 = teams 依次展开（我方在前，队内按伤害降序，与 v1 game_detail 一致）
    players.sort(key=lambda p: (p["team"] != 100, p["team"], -p["dmg"]))
    teams_ids = sorted({p["team"] for p in players})
    tkills = {t: sum(p["k"] for p in players if p["team"] == t) for t in teams_ids}
    # 六维
    six_vals = []
    for p in players:
        alive = max(0, length - p["dead"])
        six_vals.append({"kda": round((p["k"] + p["a"]) / max(1, p["d"]), 2), "dmg": p["dmg"], "tank": p["taken"] + p["mitigated"],
                         "farm": max(0, p["gold"] - KILL_GOLD * p["k"] - ASSIST_GOLD * p["a"]), "cc": p["cc"],
                         "vision": alive if no_vision else p["vision"]})
    ranks = {k: _ranks([s[k] for s in six_vals]) for k in SIX}
    axes, na = SIX, []
    tot = trk = None
    if v == 2:      # WS3：2.0.3 的记录（sv = 2）六维是 0–100 复合评分；名次不变（同序换算）
        top = {k: max(s[k] for s in six_vals) or 1 for k in SIX}
        six_vals = [{k: int(round(100 * s[k] / top[k])) for k in SIX} for s in six_vals]
    elif v >= 3:    # R210（sv 3）：八维内部分；读不到的维度 = 0 分、名次 0
        axes, na = AXES8, (["farm", "map"] if mode == "CHERRY" else ["map"] if no_vision else [])
        top = {k: max(s[k] for s in six_vals) or 1 for k in SIX}
        sc = lambda x, k: int(round(25 + 65 * x / top[k]))                       # noqa: E731
        tsup = max((p["k"] + 2 * p["a"]) / max(1, p["d"]) + p["heal"] / 4000 for p in players) or 1
        six_vals = [{"kda": sc(s["kda"], "kda"), "dmg": sc(s["dmg"], "dmg"), "tank": sc(s["tank"], "tank"),
                     "farm": sc(s["farm"], "farm"),
                     "support": int(round(25 + 65 * ((p["k"] + 2 * p["a"]) / max(1, p["d"]) + p["heal"] / 4000) / tsup)),
                     "cc": sc(s["cc"], "cc"), "map": 0 if no_vision else sc(p["vision"], "vision"),
                     "survive": int(round(30 + 60 * max(0, length - p["dead"]) / length))}
                    for p, s in zip(players, six_vals)]
        for s in six_vals:                        # 本模式不适用的维度：0 分、名次 0（score8 的 na）
            for k in na:
                s[k] = 0
        ranks = {k: ([0] * len(players) if k in na else _ranks([s[k] for s in six_vals])) for k in axes}
        tot = [round(sum(s[k] for k in axes if k not in na) / (len(axes) - len(na)), 1) for s in six_vals]
        trk = _ranks(tot)
    tdmg = {t: sum(p["dmg"] for p in players if p["team"] == t) or 1 for t in teams_ids}
    out_players = []
    for i, p in enumerate(players):
        team_k = tkills[p["team"]] or 1
        out_players.append({
            "key": p["pid"] or f"name:{p['name']}", "name": p["name"], "champion": p["champion"], "cid": p["cid"],
            "me": p["me"], "party": p["party"], "mvp": False, "title": "carry" if i == 0 else "helper",
            "hidden": ["penta"] if (penta and i == 0) else [],
            "k": p["k"], "d": p["d"], "a": p["a"], "dmg": p["dmg"], "taken": p["taken"], "heal": p["heal"],
            "gold": p["gold"], "cs": p["cs"], "level": p["level"],
            "six": six_vals[i], "ranks": {k: ranks[k][i] for k in axes},
            # v2
            "pos": p["pos"], "tag": PEOPLE.get(p["pid"], {}).get("tag", ""), "kp": round(min(1.0, (p["k"] + p["a"]) / team_k), 2),
            "share": round(p["dmg"] / tdmg[p["team"]], 2), "vision": p["vision"], "wards": p["vision"] // 3,
            "wkills": p["vision"] // 8, "cs_min": round(p["cs"] / (length / 60), 1), "turrets": rng.randint(0, 3),
            "magic": round(p["dmg"] * 0.45), "phys": round(p["dmg"] * 0.45), "true": p["dmg"] - 2 * round(p["dmg"] * 0.45),
            "heal_team": p["heal"] // 4, "shield": p["heal"] // 5, "cc": p["cc"], "dead": p["dead"], "dead_est": p["dead_est"],
            "crit": rng.randint(0, 1400), "multi": [2, 1, 0, 1 if (penta and i == 0) else 0] if p["k"] >= 8 else [1, 0, 0, 0],
            "mitigated": p["mitigated"], "pid": p["pid"],
            "items": [3078, 3053, 6333, 3047, 3065, 3742, 3364],
            "casts": [212, 88, 140, 9], "summ": [[4, 3], [14 if p["pos"] != "JUNGLE" else 11, 2]],
            "bt": BT[i % len(BT)]})
        if tot is not None:          # R210：总分 / 总分全场名次 / 评分用的分路
            out_players[-1].update({"tot": tot[i], "trk": trk[i], "role": p["pos"], "grk": 0})
    if tot is not None:              # R210 rework：队内名次（斗魂 = 小队内）
        for t in teams_ids:
            idxs = [i for i, p in enumerate(players) if p["team"] == t]
            for i in idxs:
                out_players[i]["grk"] = 1 + sum(1 for j in idxs if round(tot[j]) > round(tot[i]))
    # MVP：每队 rank_sum 最小（R210 起：每队总分最高）
    for t in teams_ids:
        idxs = [i for i, p in enumerate(players) if p["team"] == t]
        if idxs:
            best = (max(idxs, key=lambda i: (tot[i], -i)) if tot is not None
                    else min(idxs, key=lambda i: (sum(out_players[i]["ranks"].values()), i)))
            out_players[best]["mvp"] = True
    teams = [{"team": t, "mine": t == 100, "win": t == 100, "kills": tkills[t],
              "gold": sum(p["gold"] for p in players if p["team"] == t),
              "players": [out_players[i] for i, p in enumerate(players) if p["team"] == t]} for t in teams_ids]
    g = {"id": int(ROUND), "t": T0, "mode": mode, "len": length, "win": True, "no_vision": no_vision,
         "party_titles": ["comeback"], "teams": teams}
    if v == 1:
        for t in g["teams"]:
            for p in t["players"]:
                for k in list(p):
                    if k not in ("key", "name", "champion", "cid", "me", "party", "mvp", "title", "hidden", "k", "d", "a",
                                 "dmg", "taken", "heal", "gold", "cs", "level", "six", "ranks"):
                        del p[k]
        return g
    g["sv"] = v
    if v >= 3:
        g["scv"] = 4 if mode == "CLASSIC" else 3          # 评分 v4（playstyle.py）只用于峡谷
        g["axes"] = list(axes)
        g["s8"] = {"na": list(na), "rank": None if no_vision else {"tier": "EMERALD", "division": "IV", "n": 9},
                   "src": {"match": timeline, "timeline": timeline}, "lane_end": 812 if timeline and not no_vision else None,
                   "fights": 4 if timeline else 0}
        if mode != "CLASSIC":                     # 非峡谷：模式档案（score8.PROFILES）
            g["s8"]["profile"] = "arena" if mode == "CHERRY" else "aram" if mode in ("ARAM", "KIWI") else "generic"
    # 击杀事件 → kill_tl / thread
    kills = []
    for team in teams_ids:
        actors = [i for i, p in enumerate(players) if p["team"] == team for _ in range(p["k"])]
        victims = [i for i, p in enumerate(players) if p["team"] != team for _ in range(p["d"])]
        rng.shuffle(actors)
        rng.shuffle(victims)
        for a_, v_ in zip(actors, victims):
            kills.append({"t": 0.0, "team": team, "actor": a_, "victim": v_, "assist": []})
    times = sorted(round(rng.uniform(150, length - 30), 1) for _ in kills)
    rng.shuffle(kills)
    for kv, t in zip(kills, times):
        kv["t"] = t
    kills.sort(key=lambda e: e["t"])
    for i, p in enumerate(players):
        mine = [kv for kv in kills if kv["team"] == p["team"] and kv["actor"] != i]
        rng.shuffle(mine)
        for kv in mine[:p["a"]]:
            if len(kv["assist"]) < 4:
                kv["assist"].append(i)
    for kv in kills:
        kv["assist"].sort()
    thread = []
    for kv in kills:
        thread.append([kv["t"], "kill", kv["team"], kv["actor"], kv["assist"], kv["victim"], {}])
    if kills:
        thread.insert(1, [kills[0]["t"], "fb", kills[0]["team"], kills[0]["actor"], [], kills[0]["victim"], {}])
    # 多杀：金克斯（下标 0）最后三次击杀之后一个三杀（或五杀）
    j = [kv for kv in kills if kv["actor"] == 0]
    if j:
        thread.append([j[-1]["t"], "multi", 100, 0, [], -1, {"n": 5 if penta else 3}])
    objs = [(420.0, "drake", 100, 2, {"type": "infernal"}), (780.5, "herald", 200, 8, {}), (905.0, "tower", 100, 3, {}),
            (1010.2, "drake", 200, 8, {"type": "ocean"}), (1203.4, "baron", 100, 2, {"steal": True}),
            (1288.0, "tower", 200, -1, {"by": "minion"}), (1420.9, "inhib", 100, 0, {}), (1502.3, "elder", 100, 2, {}),
            (1611.0, "ace", 100, -1, {}), (1700.0, "horde", 100, 2, {})]
    for t, kind, team, actor, fl in objs:
        thread.append([t, kind, team, actor, [], -1, fl])
    # 被塔击杀（actor = -1）
    thread.append([640.0, "kill", 200, -1, [], 3, {"by": "turret"}])
    thread.sort(key=lambda e: (e[0], e[1] != "kill"))
    g.update({"v": 2, "score": [tkills[100], max(v for t, v in tkills.items() if t != 100)],
              "obj": {"100": {"towers": 9, "inhibs": 2, "drakes": 3, "barons": 1, "heralds": 1, "first_blood": kills[0]["team"] == 100 if kills else False, "first_tower": True},
                      "200": {"towers": 4, "inhibs": 0, "drakes": 1, "barons": 0, "heralds": 1, "first_blood": kills[0]["team"] == 200 if kills else False, "first_tower": False}},
              "kill_tl": sorted([[kv["t"], kv["team"]] for kv in kills] + [[640.0, 200]]),   # 含被塔击杀那一次（与 thread 的 kill 数一致）
              "events": [[t, kind, team] for t, kind, team, _a, _f in objs if kind in ("drake", "elder", "baron", "herald", "tower", "inhib", "ace")],
              "bets": bets_out, "fame": {P_ME: "hf_shears", P_SONA: "hf_shears", P_JINX: "hf_velvet"}, "duels": duels_out})
    if with_thread:
        g["thread"] = thread if timeline else None
        for ti, t in enumerate(g["teams"]):       # WS3：子指标拆解只在战报副本里
            for pi, p in enumerate(t["players"]):
                ids = SUB_IDS8 if v >= 3 else SUB_IDS
                if v >= 3:                        # 原值取真实量级（score8 的分路基线 × 与得分相称的倍数；D21）
                    p["sub"] = {k: [[m, _raw8(m, p.get("pos") or "", max(0, p["six"][k] - 7 * j)), max(0, p["six"][k] - 7 * j)]
                                    for j, m in enumerate(ids[k]) if m not in S8.ARENA_ONLY or mode == "CHERRY"]
                                for k in axes if k not in na}
                    if ti == 0:
                        p["cm"] = {"zh": CM[pi % len(CM)][0], "en": CM[pi % len(CM)][1]}
                else:
                    p["sub"] = {k: [[m, round(p["six"][k] * 1.7 / (j + 1), 3), max(0, p["six"][k] - 7 * j)]
                                    for j, m in enumerate(ids[k])] for k in axes if k not in na}
                if v >= 3 and p.get("pos") == "JUNGLE":
                    p["gl"] = {"TOP": 3, "MID": 2, "BOT": 4}
        if v >= 3:                                # R210：全队评分曲线（5 分钟起，每分钟一点）
            n = int(length // 60) - 4
            g["curve"] = None                     # 领先曲线：只有峡谷 + 时间线（大乱斗 / 斗魂没有）
            if timeline and mode == "CLASSIC" and n >= 2:        # round 2：显示量纲（3.0–16.0）的评分差；末项 = final，末时刻 = 时长
                us = [round(9.5 + (-0.4 + 1.2 * j / n) + ((j % 3) - 1) * 0.13, 1) for j in range(n)]
                them = [round(19.0 - x, 1) for x in us]
                snap = [round(a - b, 2) for a, b in zip(us, them)]
                final = round(snap[-1] + 0.3, 1)
                t_end = round(length / 60, 3)
                lead = [round(v + 0.3 * j / max(1, (t_end - 5)), 2) for j, v in enumerate(snap)]
                minutes = [float(x) for x in range(5, 5 + n)]
                if t_end > minutes[-1]:
                    minutes.append(t_end)
                    lead.append(final)
                else:
                    lead[-1] = final
                half = next(h for h in (2, 3, 4, 6, 8, 10, 13) if h >= max(abs(x) for x in lead) * 1.15 or h == 13)
                g["curve"] = {"minutes": minutes, "lead": lead, "final": final, "snap": snap, "y_half": half, "us": us, "them": them,
                              "events": [{"t": 560, "kind": "dragon", "mine": True},
                                         {"t": 771, "kind": "first_tower", "mine": True}, {"t": 1195, "kind": "herald", "mine": True},
                                         {"t": 1510, "kind": "baron", "mine": False}][:max(1, n // 5)],
                              "status": "ok"}
                # round 3：每人走势（我方每人一条，显示量纲；终点 = 这个人的总分）+ 共享纵向范围
                # round 4（v6.3）：全场十个人都有曲线 + 两条队伍平均；纵向范围按全部线
                mine_ps = [p for t in g["teams"] for p in t["players"]]
                pc = {}
                for j, p in enumerate(mine_ps):
                    end = S8.disp(p.get("tot") or 0)
                    ys = [round(max(3.0, min(16.0, end - 1.6 + 1.6 * i / max(1, len(minutes) - 1) + (((i + j) % 4) - 1.5) * 0.2)), 1)
                          for i in range(len(minutes))]
                    ys[-1] = end
                    pc[p["key"]] = ys
                from seamstress import postgame as _PG
                avg = {side: [round(sum(pc[p["key"]][i] for p in t["players"]) / len(t["players"]), 2) for i in range(len(minutes))]
                       for side, t in zip(("us", "them"), g["teams"])}
                g["curve"]["players"], g["curve"]["avg"] = pc, avg
                g["curve"]["y_range"] = _PG.trend_range(list(pc.values()) + list(avg.values()))
    if not timeline:
        g["kill_tl"], g["events"] = [], []
    return g


def flat_players(game):
    return [p for t in game["teams"] for p in t["players"]]


def six_block(game, est=True):
    ps = flat_players(game)
    axes = list(game.get("axes") or SIX)
    vals = [[p["six"][k] for k in axes] for p in ps]
    mx = [max(v[i] for v in vals) for i in range(len(axes))]
    den = [100.0 if int(game.get("sv") or 0) >= 3 else mx[i] for i in range(len(axes))]      # 八维评分：半径 = 分数 / 100
    norm = [[0.0 if mx[i] <= 0 else round(max(0.06, min(1.0, v[i] / den[i])), 3) for i in range(len(axes))] for v in vals]
    rk = [[p["ranks"][k] for k in axes] for p in ps]
    first = {}
    for i, k in enumerate(axes):
        best = [j for j, r in enumerate(rk) if r[i] == 1]
        if best:
            first[k] = best[0] if len(best) == 1 else best
    n_mine = len(game["teams"][0]["players"])          # teams[0] 是我方
    mvp = next(i for i, p in enumerate(ps) if p["mvp"] and i < n_mine)
    others = [i for i, p in enumerate(ps) if p["mvp"] and i >= n_mine]
    mvp_e = min(others, key=lambda i: (sum(rk[i]), i)) if others else -1
    if game.get("axes"):
        labels = {lg: [S8.NAMES[lg][k] for k in axes] for lg in ("zh", "en")}
    else:
        labels = SIX_LABELS_NV if game.get("no_vision") else SIX_LABELS
    sv = int(game.get("sv") or 0)
    s8 = game.get("s8") or {}
    from seamstress import debrief as _D          # round 3 的三块（名次按显示分、小项明细、每人走势）直接用后端的算法
    real = _D.six_block(game)
    return {"axes": axes, "labels": labels, "values": vals, "norm": norm, "ranks": rk, "first": first,
            "grank": real["grank"], "dims": real["dims"], "trend": real["trend"], "color": real["color"], "team_comment": real["team_comment"],
            "mvp": mvp, "mvp_enemy": mvp_e, "est": [i for i, p in enumerate(ps) if p.get("dead_est")] if est else [],
            "rated": bool(game.get("sv")),
            "subs": [{k: [[r[0], (S8.fmt if sv >= 3 else SIXDIM.fmt)(r[0], r[1]), int(r[2])] for r in rows if r[0] not in S8.PUBLIC_HIDE]
                      for k, rows in (p.get("sub") or {}).items()} for p in ps],
            "sub_names": {lg: {**{m: SIXDIM.label(m, lg) for m in SIXDIM.BY_ID}, **{m: S8.label(m, lg) for m in S8.BY_ID}}
                          for lg in ("zh", "en")},
            "sv": sv, "total": [p.get("tot") for p in ps], "trank": real["trank"],
            "role": [p.get("role") or "" for p in ps], "na": list(s8.get("na") or []),
            "s8": {"src": dict(s8.get("src") or {}), "lane_end": s8.get("lane_end"), "fights": int(s8.get("fights") or 0),
                   "rank": s8.get("rank")},
            "curve": game.get("curve"), "gank": [p.get("gl") or {} for p in ps],
            "brk": {lg: [_brk(p.get("brk"), lg) for p in ps] for lg in ("zh", "en")},
            "bt": [_bt(p.get("bt")) for p in ps]}


def _brk(brk, lang):
    from seamstress import playstyle
    return playstyle.breakdown_text(brk, lang) if isinstance(brk, dict) else ""


def _bt(tid):
    from seamstress import broadcast
    t = broadcast.lookup(tid)
    return None if t is None else {"id": t.id, "icon": t.icon, "zh": t.zh, "en": t.en, "dzh": t.dzh, "den": t.den,
                                   "roast": t.cat == "roast"}


# ---------------------------------------------------------------- 战报（E.9b）

ACH = [  # id, family, zh, en, rarity, kind, hidden, tier, tiers
    ("pentas_10", "pentas", "五杀十连", "Ten Pentas", "prism", "personal", False, 4, 5),
    ("kills_1000", "kills", "千人斩", "A Thousand Cuts", "gold", "personal", False, 3, 7),
    ("hx_needle", "hx_needle", "针尖对麦芒", "Needle Point", "gold", "personal", True, 1, 1),
    ("champ_games@887", "champ_games", "格温 · 50 局", "Gwen · 50 Games", "silver", "champion", False, 1, 3),
    ("fr_games_100", "fr_games", "百局之交", "Hundred-Game Friends", "gold", "team", False, 2, 4),
    ("assists_500", "assists", "穿针引线", "Threading the Needle", "silver", "personal", False, 2, 6),
    ("wards_1000", "wards", "千里眼", "Thousand Eyes", "silver", "personal", False, 2, 5),
    ("cs_50k", "cs", "五万补刀", "Fifty Thousand Minions", "gold", "personal", False, 4, 6),
    ("drakes_100", "drakes", "屠龙百次", "Hundred Drakes", "silver", "team", False, 2, 4),
    ("party_wins_50", "party_wins", "五十场胜利", "Fifty Party Wins", "silver", "team", False, 2, 5),
    ("coin_both_1", "coin_both", "双冠押中", "Double Crown", "gold", "personal", False, 1, 1),
    ("champ_pentas@887", "champ_pentas", "格温 · 五杀", "Gwen · Pentakill", "prism", "champion", False, 1, 2),
    ("deaths_1000", "deaths", "千次漏针", "Thousand Dropped Stitches", "silver", "personal", False, 3, 6),
]


def ach_items(n):
    return [{"id": a[0], "family": a[1], "zh": a[2], "en": a[3], "rarity": a[4], "kind": a[5], "hidden": a[6],
             "tier": a[7], "tiers": a[8]} for a in ACH[:n]]


def mate(idx, pid, name, *, me=False, slot=0, state="ok", source="relay", ach=3, coin=None, fame=None, duo_=None,
         titles=None, summary=None):
    return {"idx": idx, "pid": pid, "name": name, "me": me, "slot": slot, "state": state, "source": source,
            "ach": ach_items(min(ach, 12)) if state == "ok" else [], "ach_more": max(0, ach - 12) if state == "ok" else 0,
            "titles": titles if titles is not None else ({"hidden": [], "party": ["comeback"]} if state == "ok" else {"hidden": [], "party": []}),
            "fame": fame, "coin": coin, "duo": duo_, "summary": summary}


def summary_of(game, idx, net, ach_n, title_n):
    p = flat_players(game)[idx]
    alive = game["len"] - p["dead"]
    return {"kda": f"{p['k']}/{p['d']}/{p['a']}", "kp": p["kp"], "rank_sum": sum(p["ranks"].values()),
            "alive": alive, "alive_est": p["dead_est"], "net": net, "ach_n": ach_n, "title_n": title_n}


def board(hidden_pid=None, relay_ok=True):
    if not relay_ok:
        return None
    before = [(P_JINX, 2310, 1), (P_ME, 1290, 2), (P_SONA, 1210, 3), (P_MU, 80, 4)]
    after = [(P_JINX, 2386, 1), (P_ME, 1269, 2), (P_SONA, 1150, 3), (P_MU, 80, 4)]
    def rows(lst):
        return [{"pid": p, "name": nm(p), "bal": None if p == hidden_pid else b, "rank": r} for p, b, r in lst]
    return {"before": rows(before), "after": rows(after), "fees": 5}


def debrief(variant="full5"):
    """一个变体 = 一种降级状态 / 展示状态。"""
    arena = variant == "arena"
    timeline = variant != "no_timeline"
    no_bets = variant == "no_bets"
    mode = "CHERRY" if arena else ("ARAM" if variant == "aram" else "CLASSIC")
    roster = ROSTER
    if arena:
        roster = ROSTER[:2] + ROSTER[5:7] + [(f"斗魂{i}", "", "安妮", 1, "", False, False, 3, 4, 2, 9000 + i * 500, 8000, 2000,
                                              500, 6000, 0, 12, 5, 0) for i in range(12)]
    if variant == "long_names":               # 名字长的是 George（20 字）与 Sona酱（60 字），game 与 mates 一致
        roster = [tuple([{P_ME: LONG20, P_SONA: LONG60}.get(r[1], r[0])] + list(r[1:])) for r in roster]
    game = build_game(mode=mode, timeline=timeline, arena=arena, penta=(variant == "penta"), roster=roster,
                      bets_out=None if no_bets else SETTLE, duels_out=None if no_bets else [DUEL])
    ps = flat_players(game)
    idx = {p["pid"]: i for i, p in enumerate(ps) if p["pid"]}
    me_i = idx[P_ME]
    my_net = {"offline": 0, "refund_all": 0, "void": 0, "no_bets": 0, "only_duel": 29}.get(variant, -21)   # dmg −50 + 单挑 +29
    coin_me = {"before": 1290, "after": 1290 + my_net, "delta": my_net, "fee": 1 if my_net else 0, "hidden": False}
    mates = [mate(me_i, P_ME, ps[me_i]["name"], me=True, slot=0, source="local", ach=6 if variant != "ach0" else 0, coin=coin_me,
                  fame={"before": {"id": "hf_shears", "state": "contested"}, "after": {"id": "hf_shears", "state": "active", "hold": True}},
                  summary=summary_of(game, me_i, my_net, 0 if variant == "ach0" else 6, 1))]
    others = [(P_SONA, "Sona酱", 1), (P_JINX, "金克斯大王", 2), (P_MU, "阿木", 3)]
    if variant == "full2" or arena:
        others = others[:1]
    if arena:
        others = [(P_JINX, "金克斯大王", 1)]
    for pid, name, slot in others:
        i = idx[pid]
        state = {"waiting": "waiting", "missing": "missing", "offline": "offline"}.get(variant, "ok")
        if variant == "no_app" and pid == P_MU:
            state = "no_app"
        if variant == "old" and pid == P_MU:
            state = "old"
        coin = {P_SONA: {"before": 1210, "after": 1150, "delta": -60, "fee": 0, "hidden": False},
                P_JINX: {"before": 2310, "after": 2386, "delta": 76, "fee": 4, "hidden": False},
                P_MU: {"before": 80, "after": 80, "delta": 0, "fee": 0, "hidden": False}}[pid]
        if variant == "share_hidden" and pid == P_SONA:
            coin = {"before": None, "after": None, "delta": -60, "fee": 0, "hidden": True}
        if state != "ok":
            coin = {"before": None, "after": None, "delta": coin["delta"] if not no_bets else 0, "fee": coin["fee"], "hidden": False} \
                if state in ("waiting", "missing") else None
        n_ach = {"ach12": 14, "ach0": 0}.get(variant, {P_SONA: 2, P_JINX: 12, P_MU: 1}[pid])
        d = None
        if pid in (P_SONA, P_JINX):
            d = {"before": {"games": 85, "wins": 52, "wr": 0.612, "affinity": aff(85, 52)[0], "streak": 2},
                 "after": {"games": 86, "wins": 53, "wr": 0.616, "affinity": aff(86, 53)[0], "streak": 3}}
        fame = {"before": {"id": "hf_shears", "state": "contested"}, "after": {"id": "hf_shears", "state": "lost", "hold": False}} \
            if pid == P_SONA and state == "ok" else None
        net = 0 if no_bets else coin["delta"] if coin else 0
        mates.append(mate(i, pid, ps[i]["name"], slot=slot, state=state, source="relay" if state == "ok" else "none", ach=n_ach,
                          coin=coin, fame=fame, duo_=d, summary=summary_of(game, i, net, n_ach if state == "ok" else 0,
                                                                            1 if state == "ok" else 0)))
    if variant in ("full5", "no_app", "old", "offline", "waiting", "missing", "share_hidden", "no_bets", "no_timeline",
                   "penta", "ach0", "ach12", "aram", "refund_all", "void", "only_duel"):
        i = next(i for i, p in enumerate(ps) if p["name"] == "路人甲")
        mates.append(mate(i, "", "路人甲", slot=4, state="no_app", source="none", ach=0, coin=None,
                          summary=summary_of(game, i, 0, 0, 0)))
    missing = []
    if not timeline:
        missing.append("timeline")
    if variant == "offline":
        missing += ["relay", "board"]
    bets_ = game["bets"]
    if variant in ("refund_all", "offline", "void"):    # 中转离线 / 没有锁定快照 → 整局退还（E.9b §7、E.7 A7/P3 第 2 条）
        bets_ = refunded(SETTLE)
    if variant == "only_duel":
        bets_ = None
    game["bets"] = bets_
    if variant == "offline":
        game["duels"] = None
    kp = {str(i): p["kp"] for i, p in enumerate(game["teams"][0]["players"])}
    return {"round": ROUND, "rev": 4, "t": T0, "index": 3, "of": 5, "game": game, "me_pid": P_ME,
            "relay": {"connected": variant != "offline", "proto": 2 if variant != "offline" else 0},
            "mates": mates, "six": six_block(game), "kp": kp,
            "bets": bets_, "duels": game["duels"] if variant != "no_bets" else None,
            "board": board(P_SONA if variant == "share_hidden" else None, variant != "offline"),
            "missing": missing}


def debrief_list(n=5, waiting=False):
    champs = [("格温", 887), ("阿狸", 103), ("娑娜", 37), ("金克斯", 222), ("李青", 64)]
    items = []
    for i in range(n):
        ch, cid = champs[i % len(champs)]
        win = i % 3 != 1
        items.append({"round": str(int(ROUND) - 1000 * i), "t": T0 - 2400 * i, "mode": "ARAM" if i % 4 == 3 else "CLASSIC",
                      "len": 1500 + 37 * i, "win": win, "score": [39 - i, 25 + i] if win else [18, 31],
                      "me": {"champion": ch, "cid": cid, "k": 12 - i % 7, "d": 2 + i % 5, "a": 20 - i % 9},
                      "mates": 3 if i % 2 == 0 else 1, "my_delta": [-29, 76, 0, -50, 12][i % 5],
                      "ready": not (waiting and i == 0), "unread": i == 0})
    return {"day": DAY, "items": items}


# ---------------------------------------------------------------- 针织成就（#10、#18–#21）

def ach_entry(id_, family, kind, cat, rarity, tier, tiers, zh, en, dzh, den, have, need, got, t=0, hidden=False,
              special=False, reward=6, cid=0, ladder=None, unit=""):
    e = {"id": id_, "family": family, "kind": kind, "cat": cat, "rarity": rarity, "tier": tier, "tiers": tiers,
         "zh": zh, "en": en, "dzh": dzh, "den": den, "have": have, "need": need, "got": got, "t": t,
         "hidden": hidden, "special": special, "reward": reward, "cid": cid, "unit": unit}   # unit "s" = 以秒计（界面写成小时，U4 r2）
    if ladder is not None:
        e["ladder"] = ladder
    return e


KILLS_LADDER = [{"id": f"kills_{n}", "need": n, "rarity": r, "got": n <= 812}
                for n, r in ((100, "silver"), (500, "silver"), (1000, "gold"), (2500, "gold"), (5000, "gold"),
                             (10000, "prism"), (25000, "prism"))]


def ach_items_list():
    return [
        ach_entry("kills_1000", "kills", "personal", "a_kill", "gold", 3, 7, "千人斩", "A Thousand Cuts",
                  "击杀 1,000 名英雄", "Kill 1,000 champions", 812, 1000, False, ladder=KILLS_LADDER),
        ach_entry("pentas_10", "pentas", "personal", "a_kill", "prism", 4, 5, "五杀十连", "Ten Pentas",
                  "拿下 10 次五杀", "Get 10 pentakills", 10, 10, True, t=T0 - 86400, reward=30,
                  ladder=[{"id": f"pentas_{n}", "need": n, "rarity": r, "got": True}
                          for n, r in ((1, "silver"), (3, "gold"), (5, "gold"), (10, "prism"))]
                  + [{"id": "pentas_25", "need": 25, "rarity": "prism", "got": False}]),
        ach_entry("hx_needle", "hx_needle", "personal", "a_special", "gold", 1, 1, "针尖对麦芒", "Needle Point",
                  "对线期单杀同一个对手 3 次", "Solo-kill the same laner 3 times", 1, 1, True, t=T0 - 600, hidden=True,
                  special=True, reward=15, ladder=[]),
        ach_entry("assists_500", "assists", "personal", "a_team", "silver", 2, 6, "穿针引线", "Threading the Needle",
                  "累计 500 次助攻", "500 assists", 0, 500, False, reward=2, ladder=[]),
    ]


def ach_list(items, total=None, offset=0):
    facets = {"cat": {"a_kill": 61, "a_team": 40, "a_special": 9}, "rarity": {"silver": 200, "gold": 90, "prism": 22},
              "status": {"got": 180, "progress": 120, "locked": 12}}
    if not items:
        facets = {"cat": {}, "rarity": {"silver": 0, "gold": 0, "prism": 0}, "status": {"got": 0, "progress": 0, "locked": 0}}
    return {"total": len(items) if total is None else total, "offset": offset, "items": items, "facets": facets}


CHAMP_NAMES = [("Aatrox", "亚托克斯", 266, ["fighter", "tank"]), ("Ahri", "阿狸", 103, ["mage", "assassin"]),
               ("Gwen", "格温", 887, ["fighter"]), ("Jinx", "金克斯", 222, ["marksman"]), ("LeeSin", "李青", 64, ["fighter", "assassin"]),
               ("Sona", "娑娜", 37, ["support", "mage"]), ("Garen", "盖伦", 86, ["fighter", "tank"]),
               ("Yasuo", "亚索", 157, ["fighter", "assassin"]), ("Teemo", "提莫", 17, ["marksman", "assassin"]),
               ("XinZhao", "赵信", 5, ["fighter", "assassin"]), ("Thresh", "锤石", 412, ["support", "fighter"]),
               ("Yone", "永恩", 777, ["assassin", "fighter"])]


def champ_row(i):
    if i < len(CHAMP_NAMES):
        alias, name, cid, tags = CHAMP_NAMES[i]
    else:
        alias, name, cid, tags = f"Champ{i:03d}", f"英雄{i:03d}", 1000 + i, ["fighter"]
    games = max(0, 60 - i)
    return {"cid": cid, "alias": alias, "name": name, "tags": tags, "games": games, "found": min(21, games // 3),
            "visible": 21 + (2 if games >= 5 else 0) + (1 if i == 2 else 0),
            "gate": {"need": 5, "have": min(games, 99), "open": games >= 5}, "sig": i in (2, 11), "secrets": 1 if i == 2 else 0}


def ach_champs(n):
    return {"total": n, "items": [champ_row(i) for i in range(n)]}


def generic_21(cid, champ_zh, champ_en):
    out = []
    for j in range(21):
        rar = "silver" if j < 5 else ("gold" if j < 15 else "prism")
        out.append(ach_entry(f"champ_g{j:02d}@{cid}", f"champ_g{j:02d}", "champion", "a_champ", rar, 1, 1,
                             f"{champ_zh} · 第 {j + 1} 针", f"{champ_en} · Stitch {j + 1}", "", "", min(j * 3, 40), 40,
                             j < 7, t=T0 - j * 1000 if j < 7 else 0, reward=0 if rar == "silver" else 2, cid=cid))
    return out


def ach_champ(open_=True, secret=False):
    special = [ach_entry("cs_gwen_snip@887", "cs_gwen_snip", "champion", "a_champ", "gold", 1, 1, "千针万剪", "A Thousand Snips",
                         "一局 Q 释放 200 次", "Cast Q 200 times in one game", 212, 200, True, t=T0, cid=887, special=True),
               ach_entry("cs_gwen_mist@887", "cs_gwen_mist", "champion", "a_champ", "prism", 1, 1, "神圣雾气", "Hallowed Mist",
                         "一局 W 释放 60 次", "Cast W 60 times in one game", 41, 60, False, cid=887, special=True)] \
        if open_ else [{"sealed": True, "need": 5, "have": 3}]
    sec = ach_entry("cs_secret@887", "cs_secret", "champion", "a_champ", "prism", 1, 1, "格温的裁缝店", "Gwen's Tailor Shop",
                    "用格温在一局里拿到全场六项第一", "Top all six stats as Gwen", 1, 1, True, t=T0 - 50, hidden=True,
                    special=True, reward=60, cid=887) if secret else None
    return {"cid": 887, "name": "格温", "tags": ["fighter"], "override": True, "generic": generic_21(887, "格温", "Gwen"),
            "special": special, "secret": sec}


def ach_get(kind="ladder"):
    if kind == "ladder":
        e = ach_items_list()[0]
        e["first"] = None
    elif kind == "got":
        e = ach_items_list()[1]
        e["first"] = {"t": T0 - 86400, "game": int(ROUND) - 5000, "pruned": False,
                      "detail": build_game(with_thread=False)}
    elif kind == "pruned":
        e = ach_items_list()[1]
        e["first"] = {"t": T0 - 86400 * 400, "game": 6000000001, "pruned": True}
    else:   # hidden，已发现
        e = ach_items_list()[2]
        e["first"] = {"t": T0 - 600, "game": int(ROUND), "pruned": False, "detail": build_game(with_thread=False)}
    return e


def hall_of_fame(empty=False):
    titles = [{"id": t, "icon": "", "zh": zh, "en": en, "dzh": "", "den": "", "count": 0 if empty else c}
              for t, zh, en, c in [("carry", "输出机器", "Damage Machine", 41), ("tank", "人肉沙包", "Meat Shield", 22),
                                   ("healer", "奶妈", "Healer", 9), ("slayer", "屠夫", "Slayer", 30), ("helper", "僚机", "Wingman", 51),
                                   ("rich", "富翁", "Moneybags", 17), ("cc", "控制狂", "Control Freak", 26), ("wrecker", "拆迁队", "Wrecker", 14),
                                   ("eyes", "千里眼", "All-Seeing", 19), ("farmer", "农场主", "Farmer", 23), ("jungle", "野区之王", "Jungle King", 8),
                                   ("shield", "护盾", "Shield", 5), ("crit", "暴击", "Crit", 11), ("spammer", "技能狂", "Spammer", 13),
                                   ("survivor", "不死鸟", "Survivor", 20), ("courier", "快递", "Courier", 3), ("spectator", "观众", "Spectator", 2),
                                   ("vibes", "气氛组", "Vibes", 7)]]
    hidden = [] if empty else [{"id": "penta", "kind": "hidden", "rarity": "prism", "cat": "h_kill", "catzh": "击杀", "caten": "Kills",
                                "unlocked": True, "count": 2, "icon": "", "zh": "五杀传说", "en": "Pentakill Legend",
                                "dzh": "拿下五杀", "den": "Get a pentakill", "first": {"t": T0 - 86400, "game": int(ROUND) - 5000}}]
    party = [] if empty else [{"id": "comeback", "kind": "party", "rarity": "gold", "cat": "p_game", "catzh": "对局", "caten": "Game",
                               "unlocked": True, "count": 4, "icon": "", "zh": "大翻盘", "en": "The Comeback",
                               "dzh": "落后 8 个人头以上后翻盘获胜", "den": "Won after being 8+ kills behind",
                               "first": {"t": T0 - 3 * 86400, "game": int(ROUND) - 9000}}]
    players = [] if empty else [{"key": P_ME, "name": "George", "me": True, "games": 212, "wins": 118},
                                {"key": P_SONA, "name": "Sona酱", "me": False, "games": 86, "wins": 53}]
    ach = {"kinds": [{"id": "personal", "found": 0 if empty else 180, "total": 438},
                     {"id": "team", "found": 0 if empty else 95, "total": 1156},
                     {"id": "champion", "found": 0 if empty else 260, "total": 23 if empty else 1205}],
           "hidden_found": 0 if empty else 9,
           "tiers": {"silver": {"found": 0 if empty else 400, "total": 1390}, "gold": {"found": 0 if empty else 120, "total": 1010},
                     "prism": {"found": 0 if empty else 24, "total": 399}},
           "cats": [{"id": "a_kill", "kind": "personal", "zh": "击杀", "en": "Kills", "found": 0 if empty else 30, "total": 61}]}
    if empty:
        ach["tiers"] = {"silver": {"found": 0, "total": 800}, "gold": {"found": 0, "total": 500}, "prism": {"found": 0, "total": 317}}
    recent = [] if empty else hidden + party
    return {"titles": titles, "hidden": hidden, "hidden_found": len(hidden), "party": party, "players": players,
            "recent": recent, "ach": ach}


# ---------------------------------------------------------------- 名人堂（#12–#15）

def fame_catalog(owned=(), unlocked_all=False):
    rows = []
    specs = [("hf_shears", "行刑者", "Executioner", "silver", 300, True),
             ("hf_velvet", "奥术之手", "Arcane Hand", "silver", 300, True),
             ("hf_first_stitch", "嗜血者", "Bloodletter", "gold", 800, False),
             ("hf_throne_week", "加冕者", "The Crowned", "gold", 800, False),
             ("hf_prism_crown", "虚空之冠", "Crown of the Void", "prism", 2400, False)]
    for id_, zh, en, rar, price, start in specs:
        req = [] if start else [{"kind": "family", "family": "kills", "tier": "gold", "id": "kills_1000", "zh": "千人斩",
                                 "en": "A Thousand Cuts", "got": unlocked_all, "have": 1000 if unlocked_all else 812, "need": 1000}]
        if id_ == "hf_prism_crown":
            req.append({"kind": "hidden", "zh": "？？？", "en": "???", "got": unlocked_all, "have": 1 if unlocked_all else 0, "need": 1})
        tier = {"silver": "T3", "gold": "T2", "prism": "T1"}[rar]      # 名人堂分层：tier 是四档，rarity 是 E.10 旧三档
        rows.append({"id": id_, "zh": zh, "en": en, "tier": tier, "rarity": rar, "price": price, "free": False,
                     "owned": id_ in owned, "unlocked": start or unlocked_all, "req": req})
    return rows


def fame_view(owned=("hf_shears",), equipped="hf_shears", balance=1240, blocked="", status=None, unlocked_all=False):
    cat = fame_catalog(owned, unlocked_all)
    return {"balance": balance, "day": DAY, "equipped": equipped, "blocked": blocked,
            "counts": {"owned": len(owned), "unlocked": sum(1 for c in cat if c["unlocked"]) + 26, "total": 105},
            "catalog": cat, "status": status}


# ---------------------------------------------------------------- 预设（#16–#17）

def preset(i):
    return {"id": f"p{i}", "name": "我的预设" if i == 1 else f"预设 {i}", "t": T0 - i * 3600, "ver": "2.0.2",
            "sizes": {"general": 14, "moments": 24, "scenes": 24}}


# ---------------------------------------------------------------- coin_board（#23）

def board_row(pid, bal, today, me=False, mark="", hidden=False, name=None):
    r = {"pid": pid, "name": name or nm(pid), "bal": None if hidden else bal, "today": None if hidden else today,
         "me": me, "mark": mark}
    if hidden:
        r["hidden"] = True
    return r


VS = [{"pid": P_SONA, "name": "Sona酱", "today_won": 30, "today_lost": 0, "today_net": 30, "all_won": 300, "all_lost": 180,
       "all_net": 120, "games": 86},
      {"pid": P_JINX, "name": "金克斯大王", "today_won": 0, "today_lost": 50, "today_net": -50, "all_won": 40, "all_lost": 130,
       "all_net": -90, "games": 41}]


def coin_board(rows, vs=(), share=True, fees=7, relay_="ok", stale_t=None):
    """relay_（Amendment 7）：ok | old | offline | none；stale_t 只在 offline 时出现。"""
    d = {"day": DAY, "share": share, "relay": relay_, "rows": rows, "vs": list(vs), "fees_today": fees}
    if relay_ == "offline":
        d["stale_t"] = stale_t or 0
    return d


# ---------------------------------------------------------------- state（#1、#1′）

def state(**over):
    base = {"lcu": True, "phase": "ChampSelect", "game": False, "playing": "", "paused": False, "track": "", "level": 0,
            "bpm": 0, "waiting": "", "update": None, "install": {"stage": "idle", "done": 0, "total": 0, "error": ""}, "sync": {"active": False, "seq": 0, "name": "", "done": 0,
                                                                             "total": 0, "error": "", "result": None},
            "party": {"enabled": True, "connected": True, "role": "follower", "me": "c1", "leader": "", "leader_name": "",
                      "same": True, "peers": [], "error": ""},
            "seq": 0, "logs": [],
            "coins": 1240, "debt": 0, "party_rev": 37, "coin_seq": 12, "coin_events": [],
            "debrief_rev": 3, "debrief_new": ""}
    base.update(over)
    return base


# ---------------------------------------------------------------- 汇总

def build() -> dict[str, dict]:
    F: dict[str, dict] = {}

    def put(api, st, env):
        F[f"{api}.{st}"] = env

    # 1 / 1′ state
    put("state", "idle", ok(state()))
    put("state", "coin_event", ok(state(coin_seq=13, coin_events=[{"seq": 13, "amount": 20, "kind": "launch"}])))
    put("state", "coin_spend", ok(state(coins=1190, coin_seq=14, coin_events=[{"seq": 14, "amount": -50, "kind": "bet"}])))
    put("state", "debt", ok(state(coins=0, debt=132)))
    put("state", "debrief_new", ok(state(phase="EndOfGame", debrief_rev=4, debrief_new=ROUND)))
    put("state", "in_game", ok(state(phase="InProgress", game=True, playing="teamfight", track="Lost in the Echo", level=0.62,
                                     bpm=128)))
    # 2 / 2′ party_view
    for st, v in party_view_states().items():
        put("party_view", st, ok(v))
    put("party_view", "error", err("party_view: relay snapshot unavailable"))
    # 3 bet_preview
    put("bet_preview", "ok", ok({"stake": 60, "gross_if_right": 90, "fee_if_right": 4, "win_if_right": 86, "net_if_right": 86,
                                 "delta": 10, "lose_max": 60, "borrow": 0, "loan_room": 420,
                                 "from": [{"pid": P_SONA, "name": "Sona酱", "amount": 30}, {"pid": P_JINX, "name": "金克斯大王", "amount": 60}]}))
    put("bet_preview", "borrow", ok({"stake": 60, "gross_if_right": 90, "fee_if_right": 4, "win_if_right": 86, "net_if_right": 86,
                                     "delta": 10, "lose_max": 60, "borrow": 40, "loan_room": 420,
                                     "from": [{"pid": P_SONA, "name": "Sona酱", "amount": 30}, {"pid": P_JINX, "name": "金克斯大王", "amount": 60}]}))
    put("bet_preview", "alone", ok({"stake": 10, "gross_if_right": 0, "fee_if_right": 0, "win_if_right": 0, "net_if_right": 0,
                                    "delta": 0, "lose_max": 0, "borrow": 0, "loan_room": 420, "from": []}))
    # 4 bet_place
    pv = party_view()
    put("bet_place", "ok", ok({"balance": 1230, "loan": {"round": ROUND, "amount": 0}, "view": pv}))
    put("bet_place", "borrowed", ok({"balance": 0, "loan": {"round": ROUND, "amount": 40}, "view": party_view(balance=0)}))
    for code in ("closed", "locked", "bad_amount", "max_stake", "old_relay", "offline", "in_debt", "loan_limit"):
        put("bet_place", code, err(code))
    put("bet_place", "insufficient", err("insufficient", need=40, loan_room=420))
    # 5 coins
    put("coins", "normal", ok(coins()))
    put("coins", "new_user", ok(coins(balance=1200, earned=(10, 0, 0, 0, 0),
                                      log=[{"t": T0, "kind": "start", "amount": 1200, "bal": 1200, "zh": "初始赠礼", "en": "Welcome gift"}])))
    put("coins", "all_done", ok(coins(earned=(10, 5, 10, 40, 48))))
    put("coins", "none_done", ok(coins(earned=(0, 0, 0, 0, 0))))
    put("coins", "debt", ok(coins(balance=0, ln=loan(debt=132, principal=120, interest=12, cap=60, nxt=T0 + 3600 * 5))))
    put("coins", "loan_pending", ok(coins(balance=0, ln=loan(pending={"round": ROUND, "amount": 40}))))
    # 6 friends
    put("friends", "list", ok({"friends": FRIENDS}))
    put("friends", "empty", ok({"friends": []}))
    # 7 friend_profile
    put("friend_profile", "online", ok({"pid": P_SONA, "name": "Sona酱", "tag": "0001", "online": True, "cached_t": T0,
                                        "profile": profile(P_SONA), "duo": duo()}))
    put("friend_profile", "cached_offline", ok({"pid": P_MU, "name": "阿木", "tag": "MU", "online": False,
                                                "cached_t": T0 - 3 * 86400, "profile": profile(P_MU), "duo": duo(4, 1)}))
    put("friend_profile", "no_data", ok({"pid": P_JINX, "name": "金克斯大王", "tag": "JINX", "online": False, "cached_t": 0,
                                         "profile": None, "duo": duo(1, 1, recent=False)}))
    put("friend_profile", "unknown", err("unknown"))
    # 9 hof_game（game_detail v2；v1 旧记录）
    put("hof_game", "v2", ok(build_game(with_thread=False, bets_out=SETTLE, duels_out=[DUEL])))
    put("hof_game", "v2_no_bets", ok(build_game(with_thread=False)))
    put("hof_game", "v1", ok(build_game(v=1)))
    put("hof_game", "sv2", ok(build_game(v=2, with_thread=False)))      # 2.0.3 六维复合评分的旧记录（R210 前）
    put("hof_game", "aram", ok(build_game(mode="ARAM", with_thread=False)))
    arena_roster = ROSTER[:2] + ROSTER[5:7] + [(f"斗魂{i}", "", "安妮", 1, "", False, False, 3, 4, 2, 9000 + i * 500, 8000,
                                                  2000, 500, 6000, 0, 12, 5, 0) for i in range(12)]
    put("hof_game", "arena", ok(build_game(mode="CHERRY", with_thread=False, arena=True, roster=arena_roster)))
    long_roster = [tuple([LONG20 if i == 1 else LONG60 if i == 4 else r[0]] + list(r[1:])) for i, r in enumerate(ROSTER)]
    put("hof_game", "long_names", ok(build_game(with_thread=False, roster=long_roster)))
    # 10 hall_of_fame
    put("hall_of_fame", "normal", ok(hall_of_fame()))
    put("hall_of_fame", "empty", ok(hall_of_fame(empty=True)))
    put("hall_of_fame", "error", err("hall_of_fame: failed to read hall_of_fame.json"))
    # 11 friend_view_log
    put("friend_view_log", "ok", ok({}))
    # 12–15 名人堂
    put("fame_view", "partial", ok(fame_view()))
    put("fame_view", "none_owned", ok(fame_view(owned=(), equipped="")))
    put("fame_view", "all_owned", ok(fame_view(owned=tuple(c["id"] for c in fame_catalog()), unlocked_all=True)))
    put("fame_view", "poor", ok(fame_view(balance=120)))
    put("fame_view", "debt", ok(fame_view(balance=0, blocked="debt")))
    put("fame_view", "lost", ok(fame_view(status={"state": "lost", "title": "hf_shears", "holder": {"pid": P_SONA, "name": "Sona酱"},
                                                  "rematch_cost": 60})))
    put("fame_view", "contested", ok(fame_view(status={"state": "contested", "title": "hf_shears", "holder": None, "rematch_cost": 0})))
    put("fame_buy", "ok", ok({"balance": 640, "view": fame_view(owned=("hf_shears", "hf_first_stitch"), balance=640, unlocked_all=True)}))
    for code in ("owned", "locked", "in_debt", "unknown"):
        put("fame_buy", code, err(code))
    put("fame_buy", "insufficient", err("insufficient", need=560))
    put("fame_equip", "ok", ok({"view": fame_view(equipped="hf_velvet", owned=("hf_shears", "hf_velvet"))}))
    put("fame_equip", "unequip", ok({"view": fame_view(equipped="")}))
    put("fame_equip", "not_owned", err("not_owned"))
    put("fame_rematch", "ok", ok({"balance": 1180, "view": party_view(duels=[duel_view("pending", rematch=True,
                                                                                         holder={"pid": P_SONA, "name": "Sona酱"},
                                                                                         cost=120)], balance=1180)}))
    for code in ("no_duel", "in_debt", "loan_limit", "closed", "locked"):
        put("fame_rematch", code, err(code))
    put("fame_rematch", "insufficient", err("insufficient", need=20, loan_room=420))
    # 16–17 预设
    put("preset_list", "empty", ok({"presets": [], "max": 5}))
    put("preset_list", "one", ok({"presets": [preset(1)], "max": 5}))
    put("preset_list", "full", ok({"presets": [preset(i) for i in range(1, 6)], "max": 5}))
    put("preset_save", "ok", ok({"id": "p2"}))
    put("preset_save", "full", err("full"))
    put("preset_save", "bad_name", err("bad_name"))
    put("preset_save", "unknown", err("unknown"))
    put("preset_diff", "ok", ok({"changes": [
        {"area": "general", "key": "music_volume", "now": 0.6, "preset": 0.8},
        {"area": "general", "key": "fade_in_ms", "now": 2500, "preset": 1500},
        {"area": "general", "key": "motion_level", "now": "full", "preset": "lite"},
        {"area": "moments", "key": "pentakill.enabled", "now": False, "preset": True},       # gate P9 偏离 3：<场景>.<字段>
        {"area": "moments", "key": "first_blood.cooldown", "now": 30, "preset": 60},
        {"area": "scenes", "key": "victory", "now": "playlist:1", "preset": "playlist:4"},
        {"area": "scenes", "key": "lobby", "now": "song:5", "preset": "song:6"}], "count": 7}))
    put("preset_diff", "unknown", err("unknown"))
    put("preset_apply", "ok", ok({"skipped": 2, "undo": f"u_{T0}"}))
    put("preset_apply", "unknown", err("unknown"))
    put("preset_undo", "ok", ok({}))
    put("preset_undo", "unknown", err("unknown"))
    put("preset_delete", "ok", ok({}))
    put("preset_delete", "unknown", err("unknown"))
    put("preset_rename", "ok", ok({}))                     # gate P9 裁定 4
    put("preset_rename", "unknown", err("unknown"))
    put("preset_rename", "bad_name", err("bad_name"))
    put("reset", "ok", ok({"undo": f"u_{T0 + 1}"}))
    # 18–21 针织成就
    items = ach_items_list()
    put("ach_list", "personal", ok(ach_list(items, total=312)))
    put("ach_list", "flat", ok(ach_list([{k: v for k, v in e.items() if k != "ladder"} for e in items], total=438)))
    put("ach_list", "team", ok(ach_list([ach_entry("fr_games_100", "fr_games", "team", "a_friend", "gold", 2, 4, "百局之交",
                                                   "Hundred-Game Friends", "和同一个好友开黑 100 局", "100 games with one friend",
                                                   86, 100, False, reward=4, ladder=[])], total=1156)))
    put("ach_list", "champion", ok(ach_list(generic_21(887, "格温", "Gwen")[:6], total=21)))
    put("ach_list", "search_hit", ok(ach_list([items[1]], total=1)))
    put("ach_list", "search_none", ok(ach_list([], total=0)))
    put("ach_list", "empty", ok(ach_list([], total=0)))
    put("ach_list", "page_past_end", ok(ach_list([], total=312, offset=360)))
    put("ach_list", "error", err("ach_list: failed to read hall_of_fame.json"))
    put("ach_champs", "zero", ok(ach_champs(0)))
    put("ach_champs", "twelve", ok(ach_champs(12)))
    put("ach_champs", "all", ok(ach_champs(170)))
    put("ach_champ", "open", ok(ach_champ(open_=True, secret=True)))
    put("ach_champ", "sealed", ok(ach_champ(open_=False)))
    put("ach_champ", "open_no_secret", ok(ach_champ(open_=True, secret=False)))
    put("ach_champ", "unknown", err("unknown"))
    put("ach_get", "ladder", ok(ach_get("ladder")))
    put("ach_get", "got", ok(ach_get("got")))
    put("ach_get", "pruned", ok(ach_get("pruned")))
    put("ach_get", "hidden_found", ok(ach_get("hidden")))
    put("ach_get", "unknown", err("unknown"))
    # 22 loan_repay
    put("loan_repay", "full", ok({"balance": 868, "loan": loan()}))
    put("loan_repay", "partial", ok({"balance": 950, "loan": loan(debt=82, principal=70, interest=12, cap=60, nxt=T0 + 3600 * 5)}))
    for code in ("nothing_owed", "insufficient", "bad_amount"):
        put("loan_repay", code, err(code))
    # 23 coin_board
    me_row = board_row(P_ME, 1240, -50, me=True)
    put("coin_board", "only_me", ok(coin_board([me_row])))
    put("coin_board", "three", ok(coin_board([board_row(P_SONA, 2310, 120, mark="most"), me_row,
                                              board_row(P_MU, 80, -140, mark="least")], VS)))
    put("coin_board", "hidden", ok(coin_board([board_row(P_SONA, 2310, 120, mark="most"), me_row,
                                               board_row(P_MU, 80, -140, mark="least"), board_row(P_JINX, 0, 0, hidden=True)], VS)))
    put("coin_board", "all_loss", ok(coin_board([board_row(P_SONA, 2310, -30, mark="most"), board_row(P_ME, 1240, -50, me=True),
                                                 board_row(P_MU, 80, -140, mark="least")], VS, fees=12)))
    put("coin_board", "ties", ok(coin_board([board_row(P_SONA, 1500, 0, mark="most"), board_row(P_ME, 1500, 0, me=True, mark="most"),
                                             board_row(P_MU, 80, 0, mark="least"), board_row(P_JINX, 80, 0, mark="least")], VS, fees=0)))
    put("coin_board", "me_hidden", ok(coin_board([board_row(P_SONA, 2310, 120), board_row(P_ME, 0, 0, me=True, hidden=True)],
                                                 VS[:1], share=False)))
    put("coin_board", "old_relay", ok(coin_board([me_row], fees=0, relay_="old")))
    put("coin_board", "no_relay", ok(coin_board([me_row], fees=0, relay_="none")))
    # 断线：保留断线前最后一份榜（E.7b"显示最后数据 + 离线"），vs 照常来自本机好友库
    put("coin_board", "offline", ok(coin_board([board_row(P_SONA, 2310, 120, mark="most"), me_row,
                                                board_row(P_MU, 80, -140, mark="least")], VS, fees=7,
                                               relay_="offline", stale_t=T0 - 600)))
    put("coin_board", "long_names", ok(coin_board([board_row(P_SONA, 2310, 120, mark="most", name=LONG60),
                                                   board_row(P_ME, 1240, -50, me=True, name=LONG20),
                                                   board_row(P_MU, 80, -140, mark="least")], VS)))
    # 24–25 组队战报
    put("debrief_list", "one", ok(debrief_list(1)))
    put("debrief_list", "five", ok(debrief_list(5)))
    put("debrief_list", "twenty", ok(debrief_list(20)))
    put("debrief_list", "waiting", ok(debrief_list(3, waiting=True)))
    put("debrief_list", "empty", ok({"day": DAY, "items": []}))
    for v in ("full5", "full2", "waiting", "missing", "no_app", "old", "offline", "no_timeline", "share_hidden", "no_bets",
              "arena", "aram", "penta", "refund_all", "void", "only_duel", "ach0", "ach12", "long_names"):
        put("debrief", v, ok(debrief(v)))
    put("debrief", "none", err("none"))
    put("debrief", "unknown", err("unknown"))
    put("debrief", "error", err("debrief: failed to read debriefs.json"))
    # R210 debrief_chart（排名图 / 全场排名图 / 评分曲线）：{"png": data URL | None}；1×1 透明 PNG 当占位
    put("debrief_chart", "png", ok({"png": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="}))
    put("debrief_chart", "none", ok({"png": None}))
    put("debrief_chart", "unknown", err("unknown"))
    return F


def index(F):
    out: dict[str, list[str]] = {}
    for key in sorted(F):
        api, st = key.split(".", 1)
        out.setdefault(api, []).append(st)
    return {"v": 1, "note": "A.4 contract fixtures; file = <api>.<state>.json; full {ok,data}/{ok,error,extra} envelope",
            "apis": out}


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def render() -> dict[str, str]:
    F = build()
    files = {f"{k}.json": dump(v) for k, v in F.items()}
    files["_index.json"] = dump(index(F))
    return files


def main(argv):
    files = render()
    check = "--check" in argv
    os.makedirs(OUT, exist_ok=True)
    have = {f for f in os.listdir(OUT) if f.endswith(".json")}
    stale = sorted(f for f, txt in files.items()
                   if not os.path.exists(os.path.join(OUT, f)) or open(os.path.join(OUT, f), encoding="utf-8").read() != txt)
    extra = sorted(have - set(files))
    if check:
        for f in stale + extra:
            print("out of date:", f)
        return 1 if stale or extra else 0
    for f in stale:
        with open(os.path.join(OUT, f), "w", encoding="utf-8") as fh:
            fh.write(files[f])
    for f in extra:
        os.remove(os.path.join(OUT, f))
    print(f"{len(files)} fixtures ({len(stale)} written, {len(extra)} removed) -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
