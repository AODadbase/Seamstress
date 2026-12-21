"""名人堂称号商店与单挑（E.10 / E.11，P5）。

- 目录与解锁条件 DSL 在 `fame_catalog.py`；钱（扣款、escrow、借款、round 级收尾）在 `coins.py`；
  数据落在 `coins.json.fame`（与余额同一个文件同一把锁）。
- 本文件：条件求值与 `fame_view`（A.4 #12）、购买 / 装备（#13 #14）、重赛注（#15 的 `rematch_cost`）、
  冲突判定 `resolve`、单挑结算 `duel_settle`（纯函数，所有客户端结果一致）、当天占有记录 holds。
- 接口接线在 `app.FameHub`；中转消息（`duel` / `hof_equip` / `hof_sync`）与锁定快照在 P6。
"""
from __future__ import annotations

from . import achgen as A
from . import bets
from . import coins as C
from . import fame_catalog as FC

PRICE, DUEL_BASE, REMATCH_CAP = FC.PRICE, FC.DUEL_BASE, FC.REMATCH_CAP
TIER_IX = {A.SIL: 0, A.GLD: 1, A.PRM: 2}
HIDDEN_ZH, HIDDEN_EN = "一个隐藏成就（解锁后显示）", "A hidden achievement (shown once unlocked)"
COUNT_NAMES = {"personal": ("个人成就", "personal achievements"), "team": ("组排成就", "party achievements"),
               "champion": ("英雄成就", "champion achievements"), "hidden": ("隐藏成就", "hidden achievements"), "gold": ("黄金成就", "Gold achievements"),
               "prism": ("棱彩成就", "Prismatic achievements"), "all": ("成就", "achievements")}
TIER_NAMES = {A.SIL: ("白银", "Silver"), A.GLD: ("黄金", "Gold"), A.PRM: ("棱彩", "Prismatic")}
FAME_TIER_NAMES = {FC.T3: ("黑铁", "Iron"), FC.T2: ("铂金", "Platinum"), FC.T1: ("钻石", "Diamond"), FC.T0: ("宗师", "Master")}


# ---------------------------------------------------------------- 成就状态（条件求值的输入）
class AchCtx:
    """"我"的成就状态快照：cat = achgen.Catalog，st = players[me]（没有时 {}），entry(aid) → 元数据。"""

    def __init__(self, cat, st: dict | None, entry=None):
        self.cat = cat
        self.st = st or {}
        self.got = A.got_of(self.st)
        self._entry = entry or (lambda aid: cat.get(aid) or {})
        self._counts = None

    @classmethod
    def of(cls, hof) -> "AchCtx":
        with hof.lock:
            me = hof._me() or {}
            st = {"ach": dict(me.get("ach") or {}), "counters": dict(me.get("counters") or {}),
                  "champ_c": {k: dict(v) for k, v in (me.get("champ_c") or {}).items() if isinstance(v, dict)}}
            return cls(hof.cat, st, hof._entry)

    def counts(self) -> dict:
        """`n:` 条件的计数：personal / team / champion 按种类，hidden = 隐藏成就，prism = 棱彩，
        all = 全部已解锁（与贷款额度同口径，不含每好友里程碑）。"""
        if self._counts is None:
            n = dict.fromkeys(FC.COUNT_KINDS, 0)
            for aid in self.got:
                e = self._entry(aid) or {}
                k = e.get("kind", "")
                if k == "friend":
                    continue
                n["all"] += 1
                if k in n:
                    n[k] += 1
                if e.get("hidden"):
                    n["hidden"] += 1
                r0 = A.econ_rarity(e)              # 按原档位（主线 3 ①：改标签不改名人堂条件难度）
                if r0 == A.PRM:
                    n["prism"] += 1
                elif r0 == A.GLD:
                    n["gold"] += 1
            self._counts = n
        return self._counts


def owned_tiers(owned) -> tuple[int, int, int]:
    """拥有的名人堂称号按 E.10 旧三档 (白银, 黄金, 棱彩)（FC.rarity，老称号保持原值）：贷款额度的称号部分（E.6b）。"""
    out = [0, 0, 0]
    for tid in owned or ():
        r = FC.rarity(tid)
        if r in TIER_IX:
            out[TIER_IX[r]] += 1
    return out[0], out[1], out[2]


def owned_at_least(owned, tier: str) -> int:
    """拥有的名人堂称号里档位 ≥ tier 的个数（`own:` 条件）。"""
    k = FC.FAME_TIERS.index(tier)
    return sum(1 for tid in set(owned or ()) if FC.tier(tid) and FC.FAME_TIERS.index(FC.tier(tid)) >= k)


def _ach_row(e: dict, ctx: AchCtx, **head) -> dict:
    got = e["id"] in ctx.got
    have = A.have_of(e, ctx.st) if not e.get("template") else 0
    return {**head, "id": e["id"], "zh": e["zh"], "en": e["en"], "got": got,
            "have": max(have, e["need"]) if got else min(have, e["need"]), "need": e["need"]}


def req_row(cond: str, ctx: AchCtx, owned=()) -> dict:
    """一条条件 → A.4 #12 `req` 的一行（`kind` = family | ach | hidden | count | own | secret，都带 got / have / need）。
    没触发的隐藏成就只给"一个隐藏成就（解锁后显示）"，不给 id、名字和提示（E.10 / B.0.9）。"""
    q = FC.parse(cond)
    k = q["kind"]
    if k == "any":
        # 任一组（主线 3 ①b）：options = 每个可选项自己的行；got = 任一满足；have / need / best = 离完成最近的那一项
        opts = [req_row(c, ctx, owned) for c in q["conds"]]
        best = max(range(len(opts)), key=lambda i: (opts[i]["got"], opts[i]["have"] / max(1, opts[i]["need"])))
        b = opts[best]
        return {"kind": "any", "options": opts, "of": opts,     # of：界面 fame.js 读这个名字
                "best": best, "got": any(o["got"] for o in opts),
                "have": b["have"], "need": b["need"], "zh": "任一：" + " / ".join(o["zh"] for o in opts),
                "en": "Any of: " + " / ".join(o["en"] for o in opts)}
    if k == "family":
        e = FC.family_first(ctx.cat, q["family"], q["tier"])
        if e is None:                       # 目录里没有（不会发生：import 时已核对）→ 当作不满足
            return {"kind": "family", "family": q["family"], "tier": q["tier"], "id": "", "zh": "", "en": "",
                    "got": False, "have": 0, "need": 1}
        if e.get("hidden") and e["id"] not in ctx.got:
            return {"kind": "hidden", "zh": HIDDEN_ZH, "en": HIDDEN_EN, "got": False, "have": 0, "need": 1}
        return _ach_row(e, ctx, kind="family", family=q["family"], tier=q["tier"])
    if k == "ach":
        e = ctx.cat.get(q["id"])
        got = q["id"] in ctx.got
        if e is None or (A.is_hidden(q["id"]) and not got):
            return {"kind": "hidden", "zh": HIDDEN_ZH, "en": HIDDEN_EN, "got": got, "have": int(got), "need": 1}
        return _ach_row(e, ctx, kind="ach")
    if k == "count":
        have = ctx.counts()[q["what"]]
        zh, en = COUNT_NAMES[q["what"]]
        return {"kind": "count", "what": q["what"], "zh": f"解锁 {q['need']:,} 个{zh}", "en": f"Unlock {q['need']:,} {en}",
                "got": have >= q["need"], "have": min(have, q["need"]), "need": q["need"]}
    if k == "own":
        have = owned_at_least(owned, q["tier"])
        zh, en = FAME_TIER_NAMES[q["tier"]]
        return {"kind": "own", "tier": q["tier"], "zh": f"拥有 {q['need']} 个{zh}或更高档的名人堂称号",
                "en": f"Own {q['need']} {en}-tier or higher Hall of Fame titles", "got": have >= q["need"],
                "have": min(have, q["need"]), "need": q["need"]}
    # cs:<alias> —— 某英雄的彩蛋（按 alias 找 cid；没有英雄目录时不满足，名字退回 alias）
    cid = ctx.cat.champs.cid_of(q["alias"]) if ctx.cat.champs is not None else 0
    name = ctx.cat.champs.name(cid) if cid else q["alias"]
    got = bool(cid) and f"{A.EGG}@{cid}" in ctx.got
    return {"kind": "secret", "alias": q["alias"], "cid": int(cid or 0), "zh": f"{name}的彩蛋", "en": f"{q['alias']}'s secret",
            "got": got, "have": int(got), "need": 1}


FREE_HOW = {FC.FREE_INSTALL: ("install", "装上 Seamstress 就有", "Yours from install"),
            FC.FREE_TUTORIAL: ("tutorial", "走完新手教程获得（可在 设置 › 通用 › 再看一遍）", "Finish the tutorial (Settings › General › Replay)"),
            FC.FREE_FIRST_GAME: ("first_game", "记录到第 1 局对局时获得", "Play your first recorded game")}


def req_rows(tid: str, ctx: AchCtx, owned=()) -> list:
    """免费称号只有一行 `kind = free`（how = install / tutorial / first_game），got = 已经发到；不能买。"""
    t = FC.get(tid)
    if t and t["free"]:
        how, zh, en = FREE_HOW[tid]
        got = tid in set(owned or ())
        return [{"kind": "free", "how": how, "zh": zh, "en": en, "got": got, "have": int(got), "need": 1}]
    rows = [req_row(c, ctx, owned) for c in (t["req"] if t else ())]
    if t and t["pending"]:                     # 条件待开放：占位条件照常显示进度，另加一行永远不满足的说明
        rows.append({"kind": "pending", "zh": "条件待开放", "en": "Requirements coming soon", "got": False, "have": 0, "need": 1})
    return rows


def is_unlocked(tid: str, ctx: AchCtx, owned=()) -> bool:
    """解锁条件全部满足 = 可以买（免费称号不卖：发到了就是已拥有）。"""
    t = FC.get(tid)
    if t and t["free"]:
        return False
    return all(r["got"] for r in req_rows(tid, ctx, owned))


# ---------------------------------------------------------------- 称号详情页「解锁路线」（fame_route，按需：点进一个称号才算）
# 设计：seamstress-design/hof-title-detail/DESIGN.md r2；PM 审稿 pm-review/REVIEW-hof-title-detail-r1/r2.md。
# 每个条件一列：line = 指向一条成就时，目标档 + 同族门槛更低的各档（里程碑）+ 再往上各档是哪些称号的条件；
# any = 任一组；sealed = 没达成的隐藏成就（不带 id / 族 / 门槛 / 图标，前端拿不到就泄不了）；count / own / secret / free / pending = 没有线。
def _node(e: dict, ctx: AchCtx) -> dict:
    r = _ach_row(e, ctx)
    # 待结算（只给显示用，购买判据不变）：非隐藏的计数类成就，计数器已到门槛、成就还没发（对局外涨的计数器要等下一局结算才发）
    settle = bool(not r["got"] and not e.get("hidden") and not e.get("template") and e.get("counter") and r["have"] >= r["need"] > 0)
    return {"id": r["id"], "zh": r["zh"], "en": r["en"], "dzh": e.get("dzh", ""), "den": e.get("den", ""),
            "need": r["need"], "have": r["have"], "got": r["got"], "settle": settle, "rarity": e.get("rarity", ""),
            "family": e.get("family", ""), "cat": e.get("cat", ""), "hidden": bool(e.get("hidden"))}


def _sealed(ctx: AchCtx, aid: str) -> bool:
    return A.is_hidden(aid) and aid not in ctx.got


def _users_of(cat) -> dict:
    """成就 id → 以它为条件的称号 id（a: 和 f: 都算；f: 用 FC.target 取它指向的那一条）。按目录对象缓存。"""
    idx = getattr(cat, "_fame_users", None)
    if idx is None:
        idx = {}
        for tid, _zh, _en, _t, conds in FC.TITLES:
            for c in conds:
                q = FC.parse(c)
                for sub in (q["items"] if q["kind"] == "any" else [q]):
                    e = FC.target(cat, sub)
                    if e and tid not in idx.setdefault(e["id"], []):
                        idx[e["id"]].append(tid)
        try:
            cat._fame_users = idx
        except AttributeError:
            pass
    return idx


def _chain(cat, e: dict) -> list:
    """同族、同计数器、同英雄（cid，英雄族才有）、非模板的各档，按门槛升序。按目录对象缓存索引（目录换了英雄表会是新对象）。"""
    idx = getattr(cat, "_fame_chains", None)
    if idx is None:
        idx = {}
        for x in cat.entries:
            if not x.get("template"):
                idx.setdefault((x.get("family"), x.get("counter"), x.get("cid")), []).append(x)
        for v in idx.values():
            v.sort(key=lambda x: (x.get("need", 0), x["id"]))
        try:
            cat._fame_chains = idx
        except AttributeError:
            pass
    return idx.get((e.get("family"), e.get("counter"), e.get("cid")), [])


def _line(e: dict, ctx: AchCtx, drawn: set, tid: str) -> dict:
    if _sealed(ctx, e["id"]):
        return {"kind": "sealed", "got": False}
    fam = _chain(ctx.cat, e)
    steps = []
    if e.get("family") not in drawn:                   # 同一称号里两条件同族：线只画一次
        steps = [_node(x, ctx) for x in fam if x.get("need", 0) < e["need"] and not _sealed(ctx, x["id"])]
        needs = [x["need"] for x in steps] + [e["need"]]
        if any(b <= a for a, b in zip(needs, needs[1:])):
            steps = []                                 # 门槛不严格递增 → 只给目标
    drawn.add(e.get("family"))
    users, up = _users_of(ctx.cat), []
    for x in fam:
        if x.get("need", 0) <= e["need"]:
            continue
        if _sealed(ctx, x["id"]):
            break                                      # 再往上一档还没揭晓：不提
        ts = [u for u in users.get(x["id"], []) if u != tid]
        if ts:
            up.append({"id": x["id"], "zh": x["zh"], "en": x["en"], "need": x["need"],
                       "titles": [{"id": u, "zh": FC.BY_ID[u]["zh"], "en": FC.BY_ID[u]["en"]} for u in ts]})
    t = _node(e, ctx)
    # 同族各档单调（只作用于显示，is_unlocked 走 req_rows 不经过这里）：上一档已达成，下面各档一律显示已达成
    # （计数器会回落的连续类、或者目录后来才加的低档，都不能出现「上层达成、下层没达成」）
    done = t["got"]
    for x in reversed(steps):
        if done and not x["got"]:
            x["got"], x["have"], x["settle"] = True, max(x["have"], x["need"]), False
        done = done or x["got"]
    return {"kind": "line", "target": t, "steps": steps, "up": up, "got": t["got"]}


def _col(cond: str, q: dict, ctx: AchCtx, owned, drawn: set, tid: str) -> dict:
    e = FC.target(ctx.cat, q)
    if e is not None:
        return _line(e, ctx, drawn, tid)
    r = req_row(cond, ctx, owned)
    if r["kind"] == "hidden":                          # 目录里找不到的 a:（不会发生）按封缄处理
        return {"kind": "sealed", "got": bool(r.get("got"))}
    return r


def route(tid: str, ctx: AchCtx, owned=()) -> dict:
    """`fame_route`：一个称号的解锁路线（见上）。不认识的 id → KeyError。"""
    t = FC.BY_ID[str(tid or "")]
    if t["free"]:
        return {"id": t["id"], "cols": req_rows(t["id"], ctx, owned)}
    cols, drawn = [], set()
    for c in t["req"]:
        q = FC.parse(c)
        if q["kind"] == "any":
            of = [_col(raw, sub, ctx, owned, set(drawn), t["id"]) for raw, sub in zip(q["conds"], q["items"])]
            cols.append({"kind": "any", "of": of, "got": any(o["got"] for o in of)})
        else:
            cols.append(_col(c, q, ctx, owned, drawn, t["id"]))
    if t["pending"]:
        cols.append({"kind": "pending", "zh": "条件待开放", "en": "Requirements coming soon", "got": False, "have": 0, "need": 1})
    return {"id": t["id"], "cols": cols}


# ---------------------------------------------------------------- 商店（A.4 #12–#14）
def view(fame: dict, balance: int, debt: int, day: str, ctx: AchCtx, status: dict | None = None) -> dict:
    """`fame_view`。fame = coins.json.fame；status = 组排页的当前单挑状态（P6 由锁定快照给出，没有时 null）。"""
    owned = list(fame.get("owned") or [])
    own = set(owned)
    catalog, n_unlocked = [], 0
    for tid in FC.IDS:
        t = FC.BY_ID[tid]
        req = req_rows(tid, ctx, owned)
        unlocked = all(r["got"] for r in req)            # 免费称号：发到了才算解锁
        n_unlocked += unlocked
        catalog.append({"id": tid, "zh": t["zh"], "en": t["en"], "tier": t["tier"], "rarity": t["rarity"], "price": t["price"],
                        "free": t["free"],
                        "owned": tid in own, "unlocked": unlocked, "req": req})
    return {"balance": int(balance), "day": day, "equipped": str(fame.get("equipped") or ""),
            "blocked": "debt" if debt > 0 else "",
            "counts": {"owned": len(own), "unlocked": n_unlocked, "total": len(FC.IDS)},
            "catalog": catalog, "status": status}


def buy(coins, ctx: AchCtx, tid: str) -> int:
    """购买（#13）：目录与解锁条件在这里校验，扣款 + owned + 流水由 `Coins.buy_title()` 一次原子写。
    错误码：unknown / owned / locked / in_debt / insufficient（附 need；购买不能借款）。返回新余额。"""
    t = FC.get(tid)
    if t is None:
        raise C.CoinError("unknown")
    fame = coins.fame_state()
    if tid in (fame.get("owned") or ()):
        raise C.CoinError("owned")
    if not is_unlocked(tid, ctx, fame.get("owned") or ()):
        raise C.CoinError("locked")
    return coins.buy_title(tid, t["price"], t["zh"], t["en"])


def equip(coins, tid: str) -> str:
    """装备（#14）：`""` = 卸下；没有拥有 → not_owned。锁定后换装只对下一局生效（锁定快照里的 equip 已冻结，P6）。"""
    tid = str(tid or "")

    def fn(f):
        if tid and tid not in (f.get("owned") or ()):
            raise C.CoinError("not_owned")
        f["equipped"] = tid
        return tid
    return coins.fame_tx(fn)


# ---------------------------------------------------------------- 占有记录（E.11）
def holds_today(holds: dict, day: str) -> dict:
    return dict((holds or {}).get(day) or {})


def _gid(r) -> int:
    try:
        return int(r)
    except (TypeError, ValueError):
        return -1


def merge_hold(holds: dict, day: str, title: str, rec: dict) -> bool:
    """`hof_sync` 合并：同一 (day, title) 取 eog `gameId`（round）最大的那条（v6，m20 / B1）。返回是否改了。"""
    rec = {"pid": str(rec.get("pid") or ""), "round": _gid(rec.get("round")), "stake": max(0, int(rec.get("stake") or 0))}
    if not rec["pid"] or rec["round"] < 0:
        return False
    cur = (holds.get(day) or {}).get(title)
    if cur and _gid(cur.get("round")) >= rec["round"]:
        return False
    holds.setdefault(day, {})[title] = rec
    return True


def prune_holds(holds: dict, today: str) -> dict:
    """只留今天和昨天（E.6 `fame.holds`）。"""
    import datetime as _dt
    y = (_dt.date.fromisoformat(today) - _dt.timedelta(days=1)).isoformat()
    return {d: v for d, v in (holds or {}).items() if d in (today, y)}


def rematch_cost(title: str, hold: dict | None) -> int:
    """重赛注 = min(2 × 今天这个称号上一次的最高注, 300)：每输一次翻倍（30 → 60 → 120 → 240 → 300），封顶 300
    （单盘上限）。上一次是 0 注参赛（双方余额都为 0 / 关了压注）时重赛注也是 0（与 econ_sim.run_duels 一致）。"""
    last = max(0, int((hold or {}).get("stake") or 0))
    return min(2 * last, REMATCH_CAP)


def auto_stake(title: str, balance: int, enabled: bool = True) -> int:
    """强制单挑的自动注 = min(基础注(稀有度), 余额)；`bets_enabled=false` 或余额 0 → 0（照样参加争夺）。不借款。"""
    if not enabled:
        return 0
    return max(0, min(DUEL_BASE.get(FC.tier(title), 0), int(balance or 0)))


# ---------------------------------------------------------------- 冲突判定（E.11 resolve）
def _rematch(v) -> bool:
    return bool(v.get("rematch")) if isinstance(v, dict) else bool(v)


def resolve(equip: dict, holds_day: dict, duels_round: dict | None = None) -> dict:
    """`{pid: state}`（所有客户端结果一致）。

    equip = 锁定快照里本局我方的 `{pid: 称号}`（空串 = 没装 → none）；holds_day = 今天的 `{称号: {pid,round,stake}}`；
    duels_round = 快照里的 `{称号: {pid: {"amount", "rematch"}}}`（只看 rematch）。
      1. 这个称号只有 1 人装 → active；
      2. ≥ 2 人且今天的占有者 h 在其中：没人押重赛 → h active、其余 lost；有输家押了重赛 → h contested、
         押了的 challenging、没押的 lost（本局 T 对 h 和挑战者都不生效）；
      3. ≥ 2 人且没有有效占有者（今天第一次撞 / 占有者不在本局）→ 全员 contested，强制单挑。"""
    duels_round = duels_round or {}
    groups: dict = {}
    out = {}
    for pid, t in (equip or {}).items():
        t = str(t or "")
        if not t:
            out[pid] = "none"
            continue
        groups.setdefault(t, []).append(pid)
    for t, pids in groups.items():
        if len(pids) == 1:
            out[pids[0]] = "active"
            continue
        h = ((holds_day or {}).get(t) or {}).get("pid")
        if h in pids:
            d = duels_round.get(t) or {}
            ch = {p for p in pids if p != h and _rematch(d.get(p, False))}
            for p in pids:
                out[p] = ("contested" if ch else "active") if p == h else "challenging" if p in ch else "lost"
        else:
            for p in pids:
                out[p] = "contested"
    return out


def merge_offline(active: dict, offline: dict, holds_day: dict | None = None) -> dict:
    """离线称号（offline-titles/PLAN.md §3.3，PM 裁定同意）：没开软件的开黑队友 / 云端绑定者，从中转取来的称号**只用来显示**。
    active = 本局已生效的 `{pid: 称号}`（rep.fame，在线的人）；offline = `{pid: 称号}`（不在房间里的人，已排除在线者）；
    holds_day = 今天的 `{称号: {pid…}}`。返回要**加进** rep.fame 的 `{pid: 称号}`（不改入参）：
      1. 这个称号本局已经有人 active → 离线的不显示（在线的优先）；
      2. 离线的只有 1 人装 → 显示；
      3. ≥ 2 个离线的人撞同一称号 → 今天的占有者在其中就只显示他，否则都不显示。
    不进 resolve / 单挑 / 占有记录 / 币：纯函数，所有客户端（和云端）结果一致。"""
    taken = {str(t) for t in (active or {}).values() if t}
    groups: dict = {}
    for pid, t in (offline or {}).items():
        t = str(t or "")
        if not pid or not t or t in taken or pid in (active or {}):
            continue
        groups.setdefault(t, []).append(pid)
    out = {}
    for t, pids in groups.items():
        if len(pids) == 1:
            out[pids[0]] = t
            continue
        h = ((holds_day or {}).get(t) or {}).get("pid")
        if h in pids:
            out[h] = t
    return out


def duelists(states: dict, equip: dict) -> dict:
    """本局要打的单挑：`{称号: [pid…]}`（contested + challenging，≥ 2 人才算）。"""
    out: dict = {}
    for pid, s in states.items():
        if s in ("contested", "challenging"):
            out.setdefault(str(equip.get(pid) or ""), []).append(pid)
    return {t: sorted(p) for t, p in out.items() if t and len(p) >= 2}


# ---------------------------------------------------------------- 单挑结算（E.11 duel_settle）
def _kp(p, ours) -> float:
    """D.3 口径（postgame.kp_of：封顶 1、2 位小数；Amendment 7 / gate P5）。"""
    from .postgame import kp_of
    return kp_of(p, sum(q.kills for q in ours if q.team == p.team and q.sub == p.sub))


def _void(title: str, rnd: str, stakes: dict) -> dict:
    return {"title": title, "round": rnd, "winner": "", "scores": {},
            "lines": [{"pid": p, "stake": s, "delta": 0, "fee": 0} for p, s in sorted(stakes.items())],
            "pairs": [], "void": True}


def duel_settle(duel: dict | None, rep, pid_of=None) -> dict:
    """单挑结算（纯函数）。duel = 锁定快照里这个称号的单挑 `{"title","round","stakes":{pid: 注}}`（`members` 也认）；
    rep = postgame.Report（已排好六维名次）；pid_of(PlayerLine) -> pid。

    - 分数 = 六维名次之和（越小越好）；平局依次比 对英雄伤害 round(damage) 高 → 参团率 kp 高 → 死亡少 → pid 字典序小。
    - 不在本局我方 eog 的单挑者 = 弃权：不参与比较，delta 0（注由他自己的客户端退还）；只剩 1 人 → 他直接占有，不转币。
    - 没有锁定快照 / 提前投降重开 / 模式关闭（无尽狂潮、自定义）/ 没人在场 → 作废：全部退还，占有记录不变。
    - 币：每个输家付 min(s_l, s_w) 给赢家；赢家对毛赢付 5% 手续费（最少 1，coins.bet_fee），Σdelta = −fee。

    输出 `{"title","round","winner","scores":{pid:[rank_sum,damage,kp,deaths]},"lines":[{pid,stake,delta,fee}],
    "pairs":[[from,to,amount]],"void":bool}`（写进 game_detail.duels）。"""
    pid_of = pid_of or bets.default_pid_of
    duel = duel if isinstance(duel, dict) else {}
    title, rnd = str(duel.get("title") or ""), str(duel.get("round") or "")
    raw = duel.get("stakes")
    if not isinstance(raw, dict):
        raw = {str(m.get("pid")): m.get("stake", m.get("amount", 0)) for m in (duel.get("members") or ()) if isinstance(m, dict)}
    stakes = {str(p): max(0, min(C.MAX_STAKE, int(s or 0))) for p, s in raw.items() if p}
    if (not duel or not stakes or rep is None or duel.get("void") or duel.get("locked") is False
            or bets.early_surrender(rep) or bets.mode_reason(rep.mode)):
        return _void(title, rnd, stakes)
    ours = bets.side(rep)
    by_pid = {}
    for p in ours:
        k = pid_of(p)
        if k:
            by_pid[k] = p
    here = sorted(p for p in stakes if p in by_pid)
    if not here:
        return _void(title, rnd, stakes)
    scores = {}
    for pid in here:
        p = by_pid[pid]
        scores[pid] = [int(sum((p.ranks or {}).values())), int(round(p.damage)), _kp(p, ours), int(p.deaths)]
    winner = min(here, key=lambda q: (scores[q][0], -scores[q][1], -scores[q][2], scores[q][3], q))
    s_w = stakes[winner]
    pairs, delta = [], dict.fromkeys(stakes, 0)
    if len(here) >= 2:
        for q in here:
            if q == winner:
                continue
            amt = min(stakes[q], s_w)
            if amt > 0:
                pairs.append([q, winner, amt])
                delta[q] -= amt
    gross = sum(a for _f, _t, a in pairs)
    fee = C.bet_fee(gross)
    delta[winner] += gross - fee
    lines = [{"pid": p, "stake": s, "delta": delta[p], "fee": fee if p == winner else 0} for p, s in sorted(stakes.items())]
    return {"title": title, "round": rnd, "winner": winner, "scores": scores, "lines": lines, "pairs": pairs,
            "void": False}


def my_line(result: dict, me: str) -> dict | None:
    return next((ln for ln in (result or {}).get("lines") or () if ln.get("pid") == me), None)


def apply_result(coins, result: dict, me: str, day: str, *, finish: bool = True) -> dict:
    """把一场单挑的结果落到本机：我的注 → `Coins.settle_duel`（作废 / 我弃权 = 退还），然后（同一 round 的压注已用
    finish=False 结算过时）做 round 级借款收尾；占有记录（赢家今天独占，stake = 这场的最高注，供重赛翻倍）与
    `fame.stats`（won / lost / hold_days）在同一次 fame_tx 里写。"""
    rnd = str(result.get("round") or "")
    ln = my_line(result, me)
    void = bool(result.get("void"))
    forfeit = ln is not None and me not in (result.get("scores") or {})
    out = coins.settle_duel(rnd, (ln or {}).get("delta", 0), (ln or {}).get("fee", 0), void=void or forfeit or ln is None,
                            finish=finish)
    title, winner = str(result.get("title") or ""), str(result.get("winner") or "")

    def fn(f):
        if void or not winner or not title:
            return
        here = result.get("scores") or {}            # 只算在场的单挑者，弃权者的注不算（gate P5 条件 4）
        top = max([int(x.get("stake") or 0) for x in result.get("lines") or () if x.get("pid") in here] + [0])
        merge_hold(f.setdefault("holds", {}), day, title, {"pid": winner, "round": rnd, "stake": top})
        f["holds"] = prune_holds(f["holds"], day)
        st = f.setdefault("stats", {"won": 0, "lost": 0, "hold_days": [], "bought": 0})
        if me == winner:
            if len(result.get("scores") or {}) >= 2:
                st["won"] = int(st.get("won", 0)) + 1
            days = list(st.get("hold_days") or [])
            if day not in days:
                days.append(day)
            st["hold_days"] = days[-400:]
        elif me in (result.get("scores") or {}):
            st["lost"] = int(st.get("lost", 0)) + 1
    coins.fame_tx(fn)
    return out
