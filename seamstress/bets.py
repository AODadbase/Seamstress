"""压注与两两结算（E.7 / E.7b，P3）。纯函数，无 IO；所有客户端对同一份锁定快照 + eog 算出同一结果。

- `settle_market(stakes, winners, k)`：E.7 第 4 步（两两最小索取 + 最大余数比例分配 + 手续费），
  结算、预览、每人 `win_if_right / lose_max` 全部走这一个函数（"settle / preview 同一函数"）。
- `settle(snapshot, rep, pid_of)`：E.7 结算 6 步里的 1–5（第 6 步"记回余额"在 `coins.settle_round`，
  好友累加在 `friends.Friends.record_pairs`）。输出带 `pairs` 与 `digest`。
- `preview(stakes, me, market, add)`：A.4 #3 的计算部分（`borrow / loan_room` 由 coins 补）。
- `mode_reason(...)` / `cherry_split(rep)`：E.7 模式边界表。

常量 `MIN_STAKE / MAX_STAKE / BET_FEE / BET_FEE_MIN` 从 coins 导入（E.6 Amendment 7 / gate P2 第 5 条），
`BOTH_CLAIM` 在本文件。全部整数运算。
"""
from __future__ import annotations

import hashlib
import json

from .coins import BET_FEE, BET_FEE_MIN, MARKETS, MAX_STAKE, MIN_STAKE, bet_fee  # noqa: F401（再导出给调用方）

BOTH_CLAIM = 2                    # both 盘：押中的人对每个押错的人最多索取 2 × 自己本金（E.7 v4，零和）
CLAIM = {"dmg": 1, "tank": 1, "both": BOTH_CLAIM}

# ---------------------------------------------------------------- 模式边界（E.7 表）
OPEN_MODES = frozenset({"CLASSIC", "ARAM", "KIWI", "URF", "ARURF", "NEXUSBLITZ", "ONEFORALL", "SWIFTPLAY", "CHERRY"})
CLOSED_MODES = frozenset({"STRAWBERRY", "PRACTICETOOL", "TUTORIAL"})
EARLY_SURRENDER_KEYS = ("GAME_ENDED_IN_EARLY_SURRENDER", "gameEndedInEarlySurrender")


def mode_reason(mode: str, queue_type: str = "", queue_id=None) -> str:
    """模式边界：开 → ""；关 → "mode"。自定义（queue.type == CUSTOM 或 queueId == 0）、无尽狂潮、
    训练 / 教程关；表里没有的模式按关处理（保守，见 gates/P3 偏离）。"""
    if str(queue_type or "").upper() == "CUSTOM":
        return "mode"
    if queue_id is not None and not isinstance(queue_id, bool):
        try:
            if int(queue_id) == 0:
                return "mode"
        except (TypeError, ValueError):
            pass
    m = str(mode or "").upper()
    if m in CLOSED_MODES or m not in OPEN_MODES:
        return "mode"
    return ""


def _me(rep):
    return next((p for p in rep.players if p.me), None)


def side(rep) -> list:
    """"我方"：普通模式 = 我这一队（eog mine）；斗魂竞技场 = 与我同一小队（`sub` 相同；拿不到小队 id 时退回整队）。"""
    me = _me(rep)
    if me is None:
        return []
    if str(rep.mode or "").upper() == "CHERRY" and getattr(me, "sub", 0):
        return [p for p in rep.players if getattr(p, "sub", 0) == me.sub]
    return [p for p in rep.players if p.mine]


def cherry_split(rep) -> bool:
    """斗魂竞技场：有开黑成员不在我这一小队 → True（本局压注关闭，reason "mode"）。"""
    if str(rep.mode or "").upper() != "CHERRY":
        return False
    me = _me(rep)
    if me is None or not getattr(me, "sub", 0):
        return False
    return any(p.party and getattr(p, "sub", 0) != me.sub for p in rep.players)


def early_surrender(rep) -> bool:
    """提前投降重开（`GAME_ENDED_IN_EARLY_SURRENDER`）：Report 上的属性或任一玩家原始统计里有这个标记。"""
    if getattr(rep, "early_surrender", False):
        return True
    for p in rep.players:
        s = getattr(p, "s", None) or {}
        if any(s.get(k) for k in EARLY_SURRENDER_KEYS):
            return True
    return False


def default_pid_of(p) -> str:
    from .friends import pid
    return pid(getattr(p, "puuid", "") or "")


# ---------------------------------------------------------------- 单个盘口（E.7 第 4 步）

def clamp_stake(v) -> int:
    """结算前把快照里的注码钳到 [0, MAX_STAKE]（中转接受 0–1e6；非整数按 0）。"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return 0
        v = int(v)
    return max(0, min(MAX_STAKE, int(v)))


def settle_market(stakes: dict, winners, k: int = 1):
    """一个盘口。stakes：{pid: 本金}（≤ 0 的忽略）；winners：押中者判定集合（"第一"的 pid）；k：索取倍数。

    返回 (delta, fee, pairs)：delta / fee 是 {pid: int}（每个有注的人都有），pairs 是 [(from, to, amount)]，
    按 (from, to) 排序。规则（E.7 v4）：
    - W = 押中且本金 > 0，L = 押错且本金 > 0；W 或 L 为空 → 没有人动币。
    - 对每个 l：c_w = min(k·s_w, s_l)，C = Σc_w；C ≤ s_l → 各得 c_w；否则 l 失 s_l，按最大余数法分：
      pay_w = floor(c_w·s_l / C)，余下的 r 枚按 (c_w·s_l) mod C 从大到小、相同时 pid 小者优先各补 1。
    - 手续费：每个 w 的毛赢 g_w = Σ_l pay(l→w)，fee = coins.bet_fee(g_w)，delta_w = g_w − fee；输家不收。
    """
    st = {str(p): int(s) for p, s in stakes.items() if int(s) > 0}
    win = {str(p) for p in winners}
    W = sorted(p for p in st if p in win)
    L = sorted(p for p in st if p not in win)
    delta = {p: 0 for p in st}
    fee = {p: 0 for p in st}
    pairs: list = []
    if not W or not L:
        return delta, fee, pairs
    gross = {w: 0 for w in W}
    for l in L:
        sl = st[l]
        claims = {w: min(k * st[w], sl) for w in W}
        C = sum(claims.values())
        if C <= sl:
            pays = claims
        else:
            num = {w: claims[w] * sl for w in W}
            pays = {w: num[w] // C for w in W}
            rest = sl - sum(pays.values())
            for w in sorted(W, key=lambda w: (-(num[w] % C), w))[:rest]:
                pays[w] += 1
        for w in W:
            if pays[w] > 0:
                pairs.append((l, w, pays[w]))
                gross[w] += pays[w]
        delta[l] -= sum(pays.values())
    for w in W:
        f = bet_fee(gross[w])
        fee[w] = f
        delta[w] += gross[w] - f
    pairs.sort()
    return delta, fee, pairs


# ---------------------------------------------------------------- 结算（E.7 第 1–5 步）

def _tops(players, value) -> tuple[set, int]:
    vals = [(p, round(value(p))) for p in players]
    if not vals:
        return set(), 0
    top = max(v for _, v in vals)
    return {id(p) for p, v in vals if v == top}, top


def _party_tops(rep):
    """第 3 步的"第一"：我方（side）开黑成员里伤害 / 承伤最高的人（id 集合）与最高值。settle 与 void_reason 共用。"""
    party = [p for p in side(rep) if p.party]
    top_d, vd = _tops(party, lambda q: q.damage)
    top_t, vt = _tops(party, lambda q: q.taken + q.mitigated)
    return top_d, vd, top_t, vt


def whole_refund(rep) -> bool:
    """整局退还（与快照无关的部分）：提前投降 / 模式关闭 / 斗魂开黑不同小队。没有锁定快照另由 settle 判定。"""
    return rep is None or early_surrender(rep) or bool(mode_reason(rep.mode)) or cherry_split(rep)


def void_reason(rep, market: str) -> str:
    """一个盘口为什么作废（gate P7 条件 8：Discord 币段落与 settle 同一来源）：
    "whole" = 整局退还（提前投降 / 模式关闭 / 斗魂分队）；"zero" = 第一为 0（单盘作废）；"" = 不作废。"""
    if whole_refund(rep):
        return "whole"
    _d, vd, _t, vt = _party_tops(rep)
    return "zero" if {"dmg": vd <= 0, "tank": vt <= 0, "both": vd <= 0 or vt <= 0}[market] else ""


def digest(result: dict) -> str:
    """sha1(规范 JSON)[:12]：去掉所有 `name` 与 `digest` 字段，sort_keys、紧凑分隔、ensure_ascii=False（v6 m10）。"""
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in ("name", "digest")}
        if isinstance(o, (list, tuple)):
            return [strip(v) for v in o]
        return o
    s = json.dumps(strip(result), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def _refund_all(rnd: str, bets: dict) -> dict:
    markets = []
    for m in MARKETS:
        lines = [{"pid": p, "name": str((b or {}).get("name", "")), "stake": clamp_stake((b or {}).get(m)),
                  "delta": 0, "fee": 0} for p, b in sorted(bets.items())]
        lines = [ln for ln in lines if ln["stake"] > 0]
        if lines:
            markets.append({"id": m, "winners": [], "refund": True, "void": True, "lines": lines, "pairs": []})
    out = {"round": rnd, "markets": markets}
    out["digest"] = digest(out)
    return out


def settle(snapshot: dict | None, rep, pid_of=None) -> dict:
    """E.7 结算（纯函数）。snapshot = 最后一个 `locked=true` 的 `bet_snapshot`；rep = postgame.Report
    （已 mark_party）；pid_of(PlayerLine) -> pid（默认 friends.pid(puuid)）。

    输出 `{"round","markets":[{"id","winners","refund","void","lines":[{"pid","name","stake","delta","fee"}],
    "pairs":[[from,to,amount]]}],"digest"}`。整局退还（没有锁定快照 / 提前投降 / 模式关闭 / 斗魂开黑不同小队）
    时每个有注的盘口都是 refund = void = True、delta 全 0。"""
    pid_of = pid_of or default_pid_of
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    rnd = str(snapshot.get("round") or "")
    raw = snapshot.get("bets") if isinstance(snapshot.get("bets"), dict) else {}
    ours = side(rep) if rep is not None else []
    our_pids = {pid_of(p) for p in ours} - {""}
    bets = {str(p): b for p, b in raw.items() if str(p) in our_pids and isinstance(b, dict)}     # 第 1 步
    if not snapshot.get("locked") or whole_refund(rep):                                             # 第 2 步 / 无锁定快照
        return _refund_all(rnd, bets)
    by_pid = {pid_of(p): p for p in ours}                                                          # 第 3 步
    top_d, _vd, top_t, _vt = _party_tops(rep)
    void = {m: void_reason(rep, m) == "zero" for m in MARKETS}
    top_both = top_d & top_t

    def is_top(m, p):
        line = by_pid.get(p)
        if line is None:
            return False
        return id(line) in {"dmg": top_d, "tank": top_t, "both": top_both}[m]

    markets = []
    for m in MARKETS:                                                                              # 第 4 步
        stakes = {p: clamp_stake(b.get(m)) for p, b in sorted(bets.items())}
        stakes = {p: s for p, s in stakes.items() if s > 0}
        if not stakes:
            continue
        right = {p for p in stakes if is_top(m, p)}
        if void[m]:
            delta, fee, pairs = {p: 0 for p in stakes}, {p: 0 for p in stakes}, []
        else:
            delta, fee, pairs = settle_market(stakes, right, CLAIM[m])
        W = sorted(right)
        refund = void[m] or not W or not (set(stakes) - right)
        lines = [{"pid": p, "name": str(bets[p].get("name", "")), "stake": s, "delta": delta[p], "fee": fee[p]}
                 for p, s in stakes.items()]
        markets.append({"id": m, "winners": [] if void[m] else W, "refund": bool(refund), "void": bool(void[m]),
                        "lines": lines, "pairs": [list(x) for x in pairs]})
    out = {"round": rnd, "markets": markets}                                                       # 第 5 步
    out["digest"] = digest(out)
    return out


def mine(result: dict, me: str) -> dict:
    """第 6 步的输入：本机自己的 {market: delta} / {market: fee}，给 coins.settle_round。"""
    deltas, fees = {}, {}
    for mk in (result or {}).get("markets", []):
        for ln in mk["lines"]:
            if ln["pid"] == me:
                deltas[mk["id"]] = ln["delta"]
                if ln["fee"]:
                    fees[mk["id"]] = ln["fee"]
    return {"deltas": deltas, "fees": fees}


def my_pairs(result: dict, me: str) -> list:
    """`pairs` 里 from 或 to 是我的条目（好友库累加用，E.7b）。"""
    out = []
    for mk in (result or {}).get("markets", []):
        out += [list(x) for x in mk.get("pairs", []) if me in (x[0], x[1])]
    return out


# ---------------------------------------------------------------- 预览（E.7 预览 / A.4 #3 / M12）

def _if_right(stakes: dict, who: str, s: int, k: int):
    """把 who 的本金设为 s 且设为唯一押中者，用 settle_market 算：返回 (gross, fee, win, pairs)。"""
    st = {p: v for p, v in stakes.items() if p != who and v > 0}
    if s <= 0:
        return 0, 0, 0, []
    st[who] = s
    delta, fee, pairs = settle_market(st, {who}, k)
    gross = sum(a for f, t, a in pairs if t == who)
    return gross, fee[who], delta[who], pairs


def _lose_max(stakes: dict, who: str, s: int, k: int) -> int:
    """别人押中、我押错时我最多输多少：把除我以外的人都设为押中者，用同一个函数算（= min(s', Σ k·s_l)）。"""
    others = {p for p, v in stakes.items() if p != who and v > 0}
    if s <= 0 or not others:
        return 0
    st = {p: stakes[p] for p in others}
    st[who] = s
    delta, _, _ = settle_market(st, others, k)
    return -delta[who]


def preview(stakes: dict, me: str, market: str, add: int = 0, names: dict | None = None) -> dict:
    """我在 market 的本金变为 s' = s_me + add，假设只有我押中。stakes：{pid: 本金}（该盘口）。
    返回 {"stake","gross_if_right","fee_if_right","win_if_right","net_if_right","delta","lose_max","from"}。"""
    k = CLAIM[market]
    st = {str(p): clamp_stake(v) for p, v in (stakes or {}).items()}
    s0 = st.get(me, 0)
    s1 = s0 + max(0, int(add or 0))
    gross, fee, win, pairs = _if_right(st, me, s1, k)
    _, _, win0, _ = _if_right(st, me, s0, k)
    names = names or {}
    frm = [{"pid": f, "name": str(names.get(f, "")), "amount": a} for f, t, a in pairs if t == me]
    return {"stake": s1, "gross_if_right": gross, "fee_if_right": fee, "win_if_right": win, "net_if_right": win,
            "delta": win - win0, "lose_max": _lose_max(st, me, s1, k), "from": frm}


def stake_lines(stakes: dict, market: str) -> dict:
    """`party_view.markets[].stakes[]` 每个人的 {pid: {"win_if_right","lose_max"}}（M12），本机即可确定。"""
    k = CLAIM[market]
    st = {str(p): clamp_stake(v) for p, v in (stakes or {}).items()}
    return {p: {"win_if_right": _if_right(st, p, s, k)[2], "lose_max": _lose_max(st, p, s, k)}
            for p, s in st.items() if s > 0}
