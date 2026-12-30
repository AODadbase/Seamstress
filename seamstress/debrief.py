"""组队战报 / Party Debrief 的后端（E.9b，P8）。

- `Debriefs`：今日（07:00 界）组排局的战报存储 `debriefs.json`（≤ 20 局，原子写，换日清空，坏 JSON 备份后重建）。
  每局存：`game_detail(rep, with_thread=True)` 副本（**`thread` 只存在这里**，v6 MJ3）、我方开黑成员表、
  我自己的战报内容、队友发来的 `debrief` 消息、币榜 before、双人统计前后。
- 只对开黑 ≥ 2 人的对局生成（单排局只有回顾页）。
- 等待队友：本机结算完就生成；装了 Seamstress 的队友 `waiting`，`WAIT_SECS`（90 秒）后仍没收到 → `missing`；
  之后再收到 → `ok`。生成 / 收到消息 / 等待超时 → `debrief_rev` +1（超时在 `state_view()` 里判定）。
- 降级：`no_app`（房间里没有他）、`old`（旧版本 / 旧中转）、`offline`（中转没配 / 没连上），概要块（summary）
  在任何状态下都来自本机 eog。
- 本机 `debrief` 消息按字段白名单生成（不带 puuid、欠款、路径、整局记录），≤ 6000 码元，超长先删白银再删黄金。
- 接口：`list_view()`（A.4 #24）、`view(round)`（#25，错误码 `none` / `unknown` → `DebriefError`），
  `state_view()`（#1′ 的 `debrief_rev` / `debrief_new`）。
"""
from __future__ import annotations

import copy
import json
import logging
import os
import threading
import time
from types import SimpleNamespace

from . import bets as B
from . import postgame as P
from . import score8, sixdim
from .coins import day_key

log = logging.getLogger(__name__)

WAIT_SECS = 90              # 等队友消息的时限（E.9b §7）
KEEP = 20                   # 今日最多存 20 局
MSG_MAX = 6000              # 本机 debrief 消息 ≤ 6000 码元（E.7 中转表）
ACH_MAX = 12                # 消息 / 模型里的成就最多 12 个，其余计入 ach_more
TITLES_MAX = 20             # titles.hidden / party 各最多 20 个（发、收两边一样）
TITLE_LEN = 40
DUO_MAX = 8
RARITY_ORDER = ("prism", "gold", "silver")
DROP_ORDER = ("silver", "gold", "prism")          # 超长时先删白银、再删黄金
MSG_KEYS = ("round", "ach", "ach_more", "titles", "fame", "coin", "duo_seen")     # 发出的 debrief 消息字段白名单
ACH_KEYS = ("id", "family", "zh", "en", "rarity", "kind", "hidden", "tier", "tiers")
COIN_KEYS = ("before", "after", "delta", "fee")
V = 1


class DebriefError(LookupError):
    """接口错误码：none（今日没有组排对局）/ unknown（round 不在今日列表里）。"""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def js_len(s: str) -> int:
    return len(str(s).encode("utf-16-le")) // 2


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- 成就条目 / 消息
def ach_rows(hof, ids) -> list:
    """本局解锁的成就 id → 消息 / 模型里的条目（棱彩 → 黄金 → 白银，同档保持解锁顺序）。"""
    out = []
    for aid in ids or ():
        try:
            e = hof._entry(aid) if hof is not None else {}
        except Exception:
            e = {}
        out.append({"id": str(aid), "family": str(e.get("family") or str(aid).partition("@")[0]),
                    "zh": str(e.get("zh") or aid), "en": str(e.get("en") or aid),
                    "rarity": e.get("rarity") if e.get("rarity") in RARITY_ORDER else "silver",
                    "kind": str(e.get("kind") or "personal"), "hidden": bool(e.get("hidden")),
                    "tier": int(e.get("tier") or 1), "tiers": int(e.get("tiers") or 1)})
    out.sort(key=lambda a: RARITY_ORDER.index(a["rarity"]))
    return out


def cap_ach(rows: list, more: int = 0) -> tuple[list, int]:
    """≤ 12 个，剩下的计入 ach_more。"""
    rows = list(rows)
    return rows[:ACH_MAX], int(more) + max(0, len(rows) - ACH_MAX)


def cap_titles(titles: dict) -> dict:
    """发出的 titles.hidden / party 各 ≤ 20 个、每个 ≤ 40 字（与收到时的 clean_msg 一样，gate P8 条件 3）。"""
    t = titles if isinstance(titles, dict) else {}
    return {k: [str(x)[:TITLE_LEN] for x in (t.get(k) or []) if isinstance(x, str)][:TITLES_MAX]
            for k in ("hidden", "party")}


def fit_msg(msg: dict, limit: int = MSG_MAX) -> dict:
    """消息超过 limit 码元：先从末尾删白银，再删黄金（最后才删棱彩），删掉的计入 ach_more；
    成就删光后仍超长 → 再从末尾删称号（先组队、再隐藏；gate P8 条件 3，只为保证上限）。"""
    m = copy.deepcopy(msg)
    too_long = lambda: js_len(dumps(dict(m, type="debrief"))) > limit      # noqa: E731
    for rar in DROP_ORDER:
        while too_long():
            idx = [i for i, a in enumerate(m["ach"]) if a.get("rarity") == rar]
            if not idx:
                break
            m["ach"].pop(idx[-1])
            m["ach_more"] += 1
    for k in ("party", "hidden"):
        while too_long() and (m.get("titles") or {}).get(k):
            m["titles"][k].pop()
    return m


def make_msg(rnd, rows, more, titles, fame, coin, duo_seen) -> dict:
    """本机要发的 debrief 消息：只有白名单字段，上限与 clean_msg 一样（成就 ≤ 12、称号各 ≤ 20、duo_seen ≤ 8），
    再按 fit_msg 压到 ≤ 6000（gate P8 条件 3：发出去的 == 对方清洗后的）。"""
    rows, more = cap_ach(rows, more)
    msg = {"round": str(rnd), "ach": [{k: a.get(k) for k in ACH_KEYS} for a in rows], "ach_more": int(more),
           "titles": cap_titles(titles), "fame": fame, "coin": coin,
           "duo_seen": [str(x) for x in (duo_seen or []) if isinstance(x, str)][:DUO_MAX]}
    return fit_msg({k: msg[k] for k in MSG_KEYS})


def _int(v, default=0):
    try:
        if isinstance(v, bool):
            return default
        return int(v)
    except (TypeError, ValueError):
        return default


def _clean_fame_side(v):
    if not isinstance(v, dict):
        return None
    out = {"id": str(v.get("id") or "")[:40], "state": str(v.get("state") or "none")[:16]}
    if "hold" in v:
        out["hold"] = bool(v.get("hold"))
    return out


def clean_msg(d: dict) -> dict:
    """收到的队友消息只留白名单字段（防止别人塞进任何东西）。"""
    ach = []
    for a in (d.get("ach") or [])[:ACH_MAX]:
        if not isinstance(a, dict):
            continue
        r = {k: a.get(k) for k in ACH_KEYS}
        r["id"], r["family"] = str(r["id"] or "")[:80], str(r["family"] or "")[:80]
        r["zh"], r["en"] = str(r["zh"] or "")[:80], str(r["en"] or "")[:80]
        r["rarity"] = r["rarity"] if r["rarity"] in RARITY_ORDER else "silver"
        r["kind"], r["hidden"] = str(r["kind"] or "personal")[:16], bool(r["hidden"])
        r["tier"], r["tiers"] = max(1, _int(r["tier"], 1)), max(1, _int(r["tiers"], 1))
        ach.append(r)
    t = d.get("titles") if isinstance(d.get("titles"), dict) else {}
    titles = cap_titles(t)
    fm = d.get("fame") if isinstance(d.get("fame"), dict) else None
    fame = {"before": _clean_fame_side(fm.get("before")), "after": _clean_fame_side(fm.get("after"))} if fm else None
    c = d.get("coin") if isinstance(d.get("coin"), dict) else {}
    if c.get("hidden"):
        coin = {"hidden": True, "delta": _int(c.get("delta")), "fee": _int(c.get("fee"))}
    else:
        coin = {"before": _int(c.get("before"), None), "after": _int(c.get("after"), None),
                "delta": _int(c.get("delta")), "fee": _int(c.get("fee"))}
    return {"round": str(d.get("round") or ""), "ach": ach, "ach_more": max(0, _int(d.get("ach_more"))),
            "titles": titles, "fame": fame, "coin": coin,
            "duo_seen": [str(x) for x in (d.get("duo_seen") or []) if isinstance(x, str)][:DUO_MAX]}


# ---------------------------------------------------------------- game_detail 上的派生块（与 D.3 同一下标）
def flat(game: dict) -> list:
    return [p for t in game.get("teams") or [] for p in t.get("players") or []]


def _record_mvp(game: dict, team: int) -> int:
    """对局记录里的 MVP（`game.players[].mvp`，postgame.assign_titles 按表现分选出的人；裁定 2）在 game.players
    里的下标；这一队没有 MVP → -1。回顾页、Discord 👑、雷达王冠看的是同一个人。"""
    off = 0
    for ti, t in enumerate(game.get("teams") or []):
        ps = t.get("players") or []
        if ti == team:
            return next((off + i for i, p in enumerate(ps) if p.get("mvp")), -1)
        off += len(ps)
    return -1


def axes_of(game: dict) -> list:
    """记录的轴：R210 起写在 game["axes"]（八维）；旧记录（2.0.3 及更早）是六维 LEGACY_SIX。"""
    ax = (game or {}).get("axes")
    return [str(k) for k in ax] if isinstance(ax, list) and ax else list(P.LEGACY_SIX)


def six_block(game: dict) -> dict:
    """A.4 #25 的 six：axes / values / norm（postgame.six_norm 同口径，最小 0.06）/ ranks / first / mvp / est；
    R210：total / trank（总分与全场名次）、na（读不到的维度）、s8（数据来源 / 对线期 / 段位）、curve（全队评分曲线）。"""
    ps = flat(game)
    axes = axes_of(game)
    vals = [[(p.get("six") or {}).get(k, 0) for k in axes] for p in ps]
    shells = [SimpleNamespace(six=dict(p.get("six") or {})) for p in ps]
    top = {k: max((float(s.six.get(k, 0) or 0) for s in shells), default=0.0) for k in axes}
    # 半径：八维评分（sv ≥ 3）是 0–100 的绝对分 → 分数 / 100；旧记录（原始数值 / 2.0.3 六维）仍按全场最高归一
    den = {k: (100.0 if int(game.get("sv") or 0) >= score8.SV else top[k]) for k in axes}
    norm = [[0.0 if top[k] <= 0 or den[k] <= 0 else round(max(0.06, min(1.0, float(s.six.get(k, 0) or 0) / den[k])), 3) for k in axes]
            for s in shells]
    ranks = [[int((p.get("ranks") or {}).get(k, 0) or 0) for k in axes] for p in ps]
    first = {}
    for j, k in enumerate(axes):
        best = [i for i, r in enumerate(ranks) if r[j] == 1]
        if best:
            first[k] = best[0] if len(best) == 1 else best
    mode = game.get("mode", "")
    sv = int(game.get("sv") or 0)
    s8 = game.get("s8") or {}
    new = sv >= score8.SV
    scored = [new and not s8.get("unrated") and not p.get("afk") for p in ps]
    # round 3：名次一律按显示的分（显示的分相同 = 同一名次）——全场名次、队内名次都在这里按记录重算，旧记录也一致
    trank = score8.rank_display([p.get("tot") or 0 for p in ps], scored) if new else [int(p.get("trk") or 0) for p in ps]
    grank, off = [], 0
    for t in game.get("teams") or []:
        k = len(t.get("players") or [])
        grank += score8.rank_display([p.get("tot") or 0 for p in ps[off:off + k]], scored[off:off + k]) if new else [0] * k
        off += k
    # round 3：每个大维度下的小项（名称 · 原始值 · 小项分，显示量纲）；每人走势（每分钟一点，终点 = 这个人的总分）
    dims = None
    if new and not s8.get("unrated") and not s8.get("remake"):
        app = score8.applicable_subs([p.get("sub") or {} for p in ps])
        dims = {lg: [score8.dims_detail(p.get("sub") or {}, p.get("six") or {}, axes, s8.get("na") or (), lg, app, ok, 100.0,
                                        counts={k: p.get(k) for k in ("k", "d", "a")})
                     for p, ok in zip(ps, scored)] for lg in ("zh", "en")}
    # round 4（ui-spec v6.3）：玩家色（同一局同一个人在所有图里同一个色）+ 走势图的 12 条线（一张图、一个坐标系；面板自己画 SVG）
    color, trend = [""] * len(ps), None
    try:
        from . import charts
        rows = charts.rank_rows_from_game(game, "all", None, "zh")
        by_key = {r.get("key"): r for r in rows}
        color = [(by_key.get(p.get("key") or "") or {}).get("color", "") for p in ps]
        v = charts.trend_view(game.get("curve"), rows, "zh") if new and mode != "CHERRY" else None
        if v:
            if not any(ln["ys"] for ln in v["lines"] if ln["cls"] == "them"):      # round 3 存的记录只有我方的曲线：不摆一排点不亮的敌方开关
                v["lines"] = [ln for ln in v["lines"] if ln["side"] != "them"]
                v["default"] = [ln["slot"] for ln in v["lines"]]
            idx = {p.get("key"): i for i, p in enumerate(ps)}
            trend = {"minutes": v["ts"], "y_range": [v["lo"], v["hi"]], "default": list(v["default"]),
                     "step": charts.trend_step(v["lo"], v["hi"]), "events": v["events"],
                     "lines": [{"slot": ln["slot"], "cls": ln["cls"], "side": ln["side"], "color": ln["color"], "me": ln["me"],
                                "name": ln["name"] if ln["row"] is not None else "", "final": ln["final"], "gold": bool(ln["gold"]),
                                "ys": ln["ys"], "order": ln["order"], "role": (ln["row"] or {}).get("role", ""),
                                "idx": idx.get((ln["row"] or {}).get("key"), -1)} for ln in v["lines"]]}
    except Exception:
        log.warning("面板走势 / 玩家色算不出来", exc_info=True)
    return {"axes": axes, "labels": {lg: [P.six_label(k, mode, lg) for k in axes] for lg in ("zh", "en")},
            "values": vals, "norm": norm, "ranks": ranks, "first": first,
            "mvp": _record_mvp(game, 0),
            # 斗魂有 7 支对手队，写哪一个都没有意义 → -1（裁定 2）
            "mvp_enemy": -1 if mode == "CHERRY" or len(game.get("teams") or []) != 2 else _record_mvp(game, 1),
            "est": [i for i, p in enumerate(ps) if p.get("dead_est")],
            # WS3：六维是复合评分时为 True；subs = 每人每轴的子指标拆解 [[id, 显示文字, 条长 0–100]]（原值本身是内部分的几项不给）
            "rated": bool(game.get("sv")),
            "subs": [{k: [[r[0], _fmt(sv, r[0], r[1]), int(r[2])] for r in rows if len(r) >= 3 and r[0] not in score8.PUBLIC_HIDE]
                      for k, rows in (p.get("sub") or {}).items()} for p in ps],
            "sub_names": {lg: {**{m: sixdim.label(m, lg) for m in sixdim.BY_ID}, **{m: score8.label(m, lg) for m in score8.BY_ID}}
                          for lg in ("zh", "en")},
            # R210（sv 3）：总分 / 总分名次 / 分路、读不到的维度、数据来源、全队评分曲线
            "sv": sv, "total": [p.get("tot") for p in ps], "trank": [int(r or 0) for r in trank], "grank": [int(r or 0) for r in grank],
            "dims": dims, "trend": trend, "color": color,
            # 评分 v4（scv 4，只有峡谷）：每人一行「打法：输出核心 · 强项 +1.8（全场分均伤害最高）· 短板 −2.4（死得太多）」；旧记录 / 其他模式 → ""
            "brk": {lg: [_brk_text(p.get("brk"), lg) for p in ps] for lg in ("zh", "en")},
            "role": [p.get("role") or "" for p in ps], "na": list(s8.get("na") or []),
            "s8": {"src": dict(s8.get("src") or {}), "lane_end": s8.get("lane_end"), "fights": int(s8.get("fights") or 0),
                   "rank": s8.get("rank")},
            # round 4：全队一句话（输了而且全队都差才有；和整卡页眉、语音播报同一句）
            "team_comment": dict(game.get("team_comment") or {}) or None,
            "curve": game.get("curve"), "gank": [p.get("gl") or {} for p in ps],
            # WS3：播报称号（每人一个，全场不重复）：{id, icon, zh, en, dzh, den}；旧记录没有 → None
            "bt": [_bt(p.get("bt")) for p in ps]}


def _fmt(sv: int, mid: str, v) -> str:
    return score8.fmt(mid, v) if sv >= score8.SV else sixdim.fmt(mid, v)


def _brk_text(brk, lang: str) -> str:
    from . import playstyle
    return playstyle.breakdown_text(brk, lang) if isinstance(brk, dict) else ""


def _bt(tid) -> dict | None:
    from . import broadcast
    t = broadcast.lookup(tid)
    return None if t is None else {"id": t.id, "icon": t.icon, "zh": t.zh, "en": t.en, "dzh": t.dzh, "den": t.den,
                                   "roast": t.cat == "roast"}


def pid_net(game: dict, pid: str) -> tuple[int, int]:
    """这个人本局压注 + 单挑的净额与手续费（来自本机结算结果，人人可见）。"""
    d = f = 0
    for m in ((game.get("bets") or {}).get("markets") or []):
        for ln in m.get("lines") or []:
            if ln.get("pid") == pid:
                d += int(ln.get("delta") or 0)
                f += int(ln.get("fee") or 0)
    for r in game.get("duels") or []:
        for ln in r.get("lines") or []:
            if ln.get("pid") == pid:
                d += int(ln.get("delta") or 0)
                f += int(ln.get("fee") or 0)
    return d, f


def all_fees(game: dict) -> int:
    n = 0
    for m in ((game.get("bets") or {}).get("markets") or []):
        n += sum(int(ln.get("fee") or 0) for ln in m.get("lines") or [])
    for r in game.get("duels") or []:
        n += sum(int(ln.get("fee") or 0) for ln in r.get("lines") or [])
    return n


def summary(game: dict, idx: int, net: int, ach_n: int, title_n: int) -> dict:
    """E.9b §3a 概要块：任何降级状态下都有（来自本机 eog）。"""
    p = flat(game)[idx]
    return {"kda": f"{p.get('k', 0)}/{p.get('d', 0)}/{p.get('a', 0)}", "kp": p.get("kp", 0.0),
            "rank_sum": int(sum((p.get("ranks") or {}).values())),
            "alive": max(0, int(round(game.get("len") or 0)) - int(p.get("dead") or 0)),
            "alive_est": bool(p.get("dead_est")), "net": int(net), "ach_n": int(ach_n), "title_n": int(title_n)}


def _ranked(rows: list) -> list:
    pub = sorted([r for r in rows if r["bal"] is not None], key=lambda r: -r["bal"])
    rest = [r for r in rows if r["bal"] is None]
    return [{"pid": r["pid"], "name": r["name"], "bal": r["bal"], "rank": i + 1} for i, r in enumerate(pub + rest)]


# ---------------------------------------------------------------- 存储 + 接口
class Debriefs:
    """`debriefs.json`（config.app_dir()）；party / hof / coins / cfg 都可以为 None（测试）。"""

    def __init__(self, path: str, party=None, hof=None, coins=None, cfg=None, clock=time.time):
        self.path = path
        self.party, self.hof, self.coins, self.cfg = party, hof, coins, cfg
        self.clock = clock
        self.lock = threading.RLock()
        self._charts: dict = {}                    # (局, 图, 语言) → data URL | None；最多 12 张（self.lock 保护）
        self.data = self._load()

    # ---- 存储 ----
    def _empty(self) -> dict:
        return {"v": V, "day": day_key(self.clock()), "rev": 0, "new": "", "games": {}}

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("games"), dict):
                raise ValueError("bad debriefs.json")
        except FileNotFoundError:
            return self._empty()
        except Exception:
            log.warning("debriefs.json 读不了，备份后重建", exc_info=True)
            try:
                os.replace(self.path, self.path + f".bad-{int(self.clock())}")
            except OSError:
                pass
            return self._empty()
        base = self._empty()
        base.update(d)
        base["rev"] = int(base.get("rev") or 0)
        return base

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            log.warning("保存组队战报失败", exc_info=True)

    def _roll(self) -> None:
        """换日（07:00）整份清空。"""
        today = day_key(self.clock())
        if self.data.get("day") != today:
            had = bool(self.data["games"])
            self.data.update(day=today, games={}, new="")
            if had:
                self.data["rev"] += 1
            self._save()

    def _bump(self) -> None:
        self.data["rev"] += 1

    def _order(self) -> list:
        """今日的局，旧 → 新。"""
        return sorted(self.data["games"], key=lambda r: (self.data["games"][r]["t"], r))

    # ---- 生成 ----
    def on_game(self, rep) -> dict | None:
        """赛后（HallOfFame.record 与 CoinHub.after_game 之后）调用：开黑 ≥ 2 人才生成；生成后发本机 debrief 消息。"""
        me = next((p for p in rep.players if p.me), None)
        if me is None or not me.party or len(rep.party) < 2 or not rep.game_id or getattr(rep, "sample", False):
            return None
        if rep.mode in ("PRACTICETOOL", "TUTORIAL"):
            return None
        gid = str(rep.game_id)
        ctx = {}
        if self.party is not None:
            ctx = dict((getattr(self.party, "settle_ctx", {}) or {}).get(gid) or {})
        rec, msg = self.build(rep, ctx)
        with self.lock:
            self._roll()
            if gid in self.data["games"]:
                return self.data["games"][gid]
            pend = {}
            if self.party is not None:
                for (rnd, frm), d in list((getattr(self.party, "debriefs", {}) or {}).items()):
                    if rnd == gid:
                        pend[frm] = d
            for frm, d in pend.items():
                self._put_msg(rec, frm, d)
            self.data["games"][gid] = rec
            for r in self._order()[:-KEEP]:
                del self.data["games"][r]
            self.data["new"] = gid
            self._bump()
            self._save()
        self.send(msg)
        return rec

    def build(self, rep, ctx: dict) -> tuple[dict, dict]:
        """(存储记录, 本机要发的 debrief 消息)。"""
        game = P.game_detail(rep, with_thread=True)
        groups = P.detail_teams(rep)
        lines = [p for _t, ps in groups for p in ps]
        index = {id(p): i for i, p in enumerate(lines)}
        ours = [p for p in B.side(rep) if p.party]
        me_line = next(p for p in rep.players if p.me)
        me_pid = ctx.get("me") or B.default_pid_of(me_line)
        rstate = ctx.get("rstate") or "none"
        room = ctx.get("room") or {}
        lobby = list(ctx.get("lobby") or [])

        def order(p):
            if p.me:
                return (0, 0)
            x = B.default_pid_of(p)
            return (1, lobby.index(x)) if x in lobby else (2, index.get(id(p), 99))
        mates = []
        for slot, p in enumerate(sorted(ours, key=order)):
            x = B.default_pid_of(p)
            if p.me:
                app = "local"
            elif rstate in ("none", "offline"):
                app = "offline"
            elif rstate == "old":
                app = "old"
            elif x and room.get(x) == 2:
                app = "app"
            elif x and x in room:
                app = "old"
            elif x and self._known_app(x):
                app = "app"          # 装过 Seamstress（friends.json 有 ver）、只是结算前掉线了 → 等他（gate P8 条件 2）
            else:
                app = "no_app"
            mates.append({"idx": index.get(id(p), -1), "pid": x, "name": p.name, "me": p.me, "slot": slot, "app": app})
        # 我自己的内容
        rows, more = cap_ach(ach_rows(self.hof, me_line.unlocked))
        titles = cap_titles({"hidden": list(me_line.new_hidden), "party": list(rep.new_party) if me_line.party else []})
        cc = ctx.get("coin") or {}
        delta, fee = pid_net(game, me_pid)
        after = int(self.coins.balance) if self.coins is not None else None
        before = cc.get("before")
        if before is None and after is not None:
            before = after - delta
        share = bool(ctx.get("share", True))
        mine = {"ach": rows, "ach_more": more, "titles": titles, "fame": ctx.get("fame"),
                "coin": {"before": before, "after": after, "delta": delta, "fee": fee, "hidden": False}}
        duo = {}
        db, da = ctx.get("duo_before") or {}, ctx.get("duo_after") or {}
        for m in mates:
            x = m["pid"]
            if not m["me"] and x in da and da[x]["games"] > 0:
                duo[x] = {"before": db.get(x), "after": da[x]}
        t = int(ctx.get("t") or self.clock())
        rec = {"round": str(rep.game_id), "t": t, "game": game, "me_pid": me_pid,
               "relay": dict(ctx.get("relay") or {"connected": False, "proto": 0}), "rstate": rstate,
               "mates": mates, "mine": mine, "msgs": {}, "duo": duo,
               "board_before": ctx.get("board_before") or [], "deadline": t + WAIT_SECS, "expired": False}
        coin_msg = {"before": before, "after": after, "delta": delta, "fee": fee} if share else \
            {"hidden": True, "delta": delta, "fee": fee}
        return rec, make_msg(rep.game_id, rows, more, titles, ctx.get("fame"), coin_msg, ctx.get("duo_seen"))

    def _known_app(self, fpid: str) -> bool:
        fr = getattr(self.party, "friends", None) if self.party is not None else None
        try:
            f = fr.get(fpid) if fr is not None else None
        except Exception:
            f = None
        return bool((f or {}).get("ver"))

    def send(self, msg: dict) -> bool:
        """发本机 debrief：只在连上 proto 2 中转时发（每局一次）。"""
        pt = self.party
        if pt is None or getattr(pt, "ws", None) is None or getattr(pt, "proto", 0) != 2:
            return False
        try:
            return bool(pt.send_debrief(msg))
        except Exception:
            log.warning("发送组队战报失败", exc_info=True)
            return False

    # ---- 队友消息 ----
    def _put_msg(self, rec: dict, frm: str, d: dict) -> bool:
        if not any(m["pid"] == frm and not m["me"] for m in rec["mates"]):
            return False
        rec["msgs"][frm] = clean_msg(d)
        return True

    def on_msg(self, d: dict) -> None:
        """party 线程：收到队友的 debrief（已带 from）。本局还没生成时 party.debriefs 里有缓存，生成时补上。"""
        frm, rnd = str(d.get("from") or ""), str(d.get("round") or "")
        with self.lock:
            self._roll()
            rec = self.data["games"].get(rnd)
            if rec is None or not self._put_msg(rec, frm, d):
                return
            self._bump()
            self._save()

    # ---- 状态 / 接口 ----
    def poll(self) -> None:
        """等待超时（90 秒）→ debrief_rev +1（每局一次）；换日清空。"""
        with self.lock:
            self._roll()
            now = self.clock()
            changed = False
            for rec in self.data["games"].values():
                if rec.get("expired") or now < rec["deadline"]:
                    continue
                rec["expired"] = True
                if any(m["app"] == "app" and m["pid"] not in rec["msgs"] for m in rec["mates"]):
                    self._bump()
                changed = True
            if changed:
                self._save()

    def state_view(self) -> dict:
        self.poll()
        with self.lock:
            return {"debrief_rev": int(self.data["rev"]), "debrief_new": str(self.data.get("new") or "")}

    def _mate_state(self, rec: dict, m: dict, now: float) -> str:
        if m["me"]:
            return "ok"
        if m["app"] == "app":
            if m["pid"] in rec["msgs"]:
                return "ok"
            return "waiting" if now < rec["deadline"] else "missing"
        if m["pid"] in rec["msgs"]:            # 判成 old / no_app 的人也发来了：照样用
            return "ok"
        return m["app"]

    def list_view(self) -> dict:
        """A.4 #24：今日组排局，新到旧，≤ 20。"""
        self.poll()
        with self.lock:
            now = self.clock()
            items = []
            for r in reversed(self._order()):
                rec = self.data["games"][r]
                g = rec["game"]
                ps = flat(g)
                me = next((m for m in rec["mates"] if m["me"]), None)
                mp = ps[me["idx"]] if me and 0 <= me["idx"] < len(ps) else {}
                states = [self._mate_state(rec, m, now) for m in rec["mates"]]
                items.append({"round": r, "t": rec["t"], "mode": g.get("mode", ""), "len": g.get("len", 0),
                              "win": bool(g.get("win")), "score": list(g.get("score") or [0, 0]),
                              "me": {"champion": mp.get("champion", ""), "cid": mp.get("cid", 0), "k": mp.get("k", 0),
                                     "d": mp.get("d", 0), "a": mp.get("a", 0)},
                              "mates": sum(1 for m in rec["mates"] if not m["me"]),
                              "my_delta": pid_net(g, rec["me_pid"])[0],
                              "ready": "waiting" not in states, "unread": r == self.data.get("new")})
            return {"day": self.data["day"], "items": items}

    CHARTS = ("rank", "rank_all", "curve", "matrix", "trends")

    def chart(self, rnd, kind: str, lang: str = "zh") -> dict:
        """R210 接口 debrief_chart：{"png": "data:image/png;base64,…" | None}。与 Discord 同一个渲染器（charts.py），
        数据来自存下的 game 记录（sv 3）；旧记录 / 没有时间线（曲线）→ None。按 (局, 图, 语言) 缓存在内存里。"""
        import base64
        from . import charts
        if kind not in self.CHARTS:
            raise DebriefError("unknown")
        with self.lock:
            rec = self.data["games"].get(str(rnd or ""))
            if rec is None:
                raise DebriefError("unknown")
            game = rec["game"]
            slots = {m["idx"]: m["slot"] for m in rec.get("mates") or []}
        key = (str(rnd), kind, lang)
        with self.lock:
            hit = key in self._charts
            val = self._charts.get(key)
        if not hit:
            png = None
            try:
                if int(game.get("sv") or 0) >= score8.SV:
                    n = len(flat(game))
                    head = charts.head_from_game(game, lang)
                    if kind == "curve":
                        png = charts.render_curve(game.get("curve"), lang, (game.get("s8") or {}).get("lane_end"))
                    elif kind == "trends":              # 每人走势（与 Discord 第二张图同一张）
                        png = charts.render_trends(charts.rank_rows_from_game(game, "all", slots, lang), game.get("curve"), lang)
                    elif kind == "matrix":
                        png = charts.render_matrix(charts.rank_rows_from_game(game, "mine", slots, lang), head["axes"], lang)
                    else:
                        scope = "all" if kind == "rank_all" else "mine"
                        png = charts.render_rank(charts.rank_rows_from_game(game, scope, slots, lang), lang, n, scope, head)
            except Exception:
                log.warning("组队战报图 %s 生成失败", kind, exc_info=True)
            val = ("data:image/png;base64," + base64.b64encode(png).decode()) if png else None
            with self.lock:
                self._charts[key] = val
                while len(self._charts) > 12:
                    self._charts.pop(next(iter(self._charts)))
        return {"png": val}

    def view(self, rnd=None) -> dict:
        """A.4 #25。round=None → 最新一局。打开即已读（debrief_new 清空）。"""
        self.poll()
        with self.lock:
            order = self._order()
            if not order:
                raise DebriefError("none")
            rnd = str(rnd) if rnd not in (None, "") else order[-1]
            rec = self.data["games"].get(rnd)
            if rec is None:
                raise DebriefError("unknown")
            if self.data.get("new") == rnd:
                self.data["new"] = ""
                self._save()
            return self._model(rec, order.index(rnd) + 1, len(order))

    def _model(self, rec: dict, index: int, of: int) -> dict:
        now = self.clock()
        game = copy.deepcopy(rec["game"])
        game.pop("adj", None)                  # R211：评分期望修正表只留在本机记录里，不进界面数据
        ps = flat(game)
        mates = []
        for m in rec["mates"]:
            st = self._mate_state(rec, m, now)
            delta, fee = pid_net(game, m["pid"]) if m["pid"] else (0, 0)
            if m["me"]:
                src, body = "local", copy.deepcopy(rec["mine"])
            elif st == "ok":
                msg = rec["msgs"][m["pid"]]
                c = msg["coin"]
                coin = {"before": None, "after": None, "delta": c["delta"], "fee": c["fee"], "hidden": True} \
                    if c.get("hidden") else {"before": c.get("before"), "after": c.get("after"), "delta": c["delta"],
                                             "fee": c["fee"], "hidden": False}
                src, body = "relay", {"ach": msg["ach"], "ach_more": msg["ach_more"], "titles": msg["titles"],
                                      "fame": msg["fame"], "coin": coin}
            else:
                coin = {"before": None, "after": None, "delta": delta, "fee": fee, "hidden": False} \
                    if st in ("waiting", "missing") else None
                src, body = "none", {"ach": [], "ach_more": 0, "titles": {"hidden": [], "party": []},
                                     "fame": None, "coin": coin}
            if st == "ok":
                ach_n = len(body["ach"]) + int(body["ach_more"])
                title_n = len(body["titles"].get("hidden") or []) + len(body["titles"].get("party") or [])
            else:
                ach_n = title_n = 0
            net = body["coin"]["delta"] if body.get("coin") else delta
            row = {"idx": m["idx"], "pid": m["pid"], "name": m["name"], "me": m["me"], "slot": m["slot"],
                   "state": st, "source": src, **body,
                   "duo": None if m["me"] else copy.deepcopy(rec["duo"].get(m["pid"])),
                   "summary": summary(game, m["idx"], net, ach_n, title_n) if 0 <= m["idx"] < len(ps) else None}
            mates.append(row)
        rstate = rec.get("rstate") or "none"
        missing = []
        if game.get("thread") is None:
            missing.append("timeline")
        board = None
        if rstate == "ok":
            board = self._board(rec, mates)
        else:
            missing += ["relay", "board"]
        n_mine = len((game.get("teams") or [{}])[0].get("players") or [])
        return {"round": rec["round"], "rev": int(self.data["rev"]), "t": rec["t"], "index": index, "of": of,
                "game": game, "me_pid": rec["me_pid"], "relay": dict(rec["relay"]), "mates": mates,
                "six": six_block(game), "kp": {str(i): ps[i].get("kp", 0.0) for i in range(n_mine)},
                "bets": game.get("bets"), "duels": game.get("duels"), "board": board, "missing": missing,
                # gate P7 条件 6：凡提到玩家的结构都能拿到名字——pairs / 单挑 lines 只有 pid，用这张表查（名字不拼英雄名）
                "names": {p["pid"]: p.get("name", "") for p in ps if p.get("pid")}}

    def _board(self, rec: dict, mates: list) -> dict:
        """币榜两份：before = 每人下注前最后一条 bal（m13）；after = 队友战报的 coin.after，没有就用结算后收到的 bal。"""
        by = {m["pid"]: m for m in mates}
        live = dict(getattr(self.party, "board", {}) or {}) if self.party is not None else {}
        before, after = [], []
        for r in rec.get("board_before") or []:
            x = r["pid"]
            before.append({"pid": x, "name": r.get("name") or (by.get(x) or {}).get("name", ""),
                           "bal": None if r.get("hidden") else r.get("bal")})
            m = by.get(x)
            if r.get("hidden"):
                bal = None
            elif m is not None and m["me"]:
                bal = (m.get("coin") or {}).get("after")
            elif m is not None and m["state"] == "ok" and not (m.get("coin") or {}).get("hidden"):
                bal = (m.get("coin") or {}).get("after")
            else:
                b = live.get(x) or {}
                bal = b.get("bal") if not b.get("hidden") and int(b.get("t") or 0) >= rec["t"] else None
            after.append({"pid": x, "name": before[-1]["name"], "bal": bal})
        return {"before": _ranked(before), "after": _ranked(after), "fees": all_fees(rec["game"])}
