"""/最近对战（/recent）：某人最近 N 场（5–RECENT_MAX，默认 10）排位 / 单双 / 灵活 / 大乱斗的汇总 + 走势图（George 2026-12-19；
v2 方案经 PM 评估：/mnt/project-files/recent-matches/plan-v2.md）。

流程：中转收斜杠命令 → 回 deferred → 经 "cloudjobs" 那条 WebSocket（GET <RELAY_URL>/cloud/jobs，Bearer CLOUD_SECRET）把任务推到这里 →
这里冷却检查 → 找人（Riot ID 才要 account-v1）→ match-v5 最近 N 场 id → 每场**详情 + 时间线**（和自动战报同一份输入）→
`adapter.build_report` 跑八维评分（同一局十个人的行一起算好、按对局 id 缓存）→ 汇总排版 + 合成图 → 用交互 token 改写那条回复 →
回中转 {"t":"done"}。

- **不落库**：数据只在内存里。按对局 id 缓存这局十个人的评分行（LRU，最多 CACHE_MAX 局；对局结束后不会再变，不设过期）。交互 token 不写日志。
- **额度**：/最近对战 自己一个限流器（RECENT_BUDGET，默认 = RIOT_RATE 最长窗口的一半 → 个人密钥 50 次 / 2 分钟；短窗口也只用一半），
  在 asyncio 里等，不占 Riot 工作线程；另外全局限流器余量低于 reserve 时也等 → 自动战报永远有一半额度。换生产密钥只改环境变量。
- **慢的任务分段回复**：预计超过 FIRST_REPLY_S 秒 → 先改成"正在查，预计 …"（超过 1 分钟写明分钟数）；之后每 PROGRESS_S 秒
  把已算完的部分（标"已算 x/N 场"）发一次；最长 CAP_S（13 分钟，交互 token 15 分钟失效）就收尾。每次都给中转发 ack 延长兜底计时。
- **冷却**（内存，重启清零）：按场次分档（COOLDOWN_TIERS）；每人同时只能有一个任务；超过 BIG 场的任务全局同时一个；全局同时 MAX_ACTIVE 个。
"""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import math
import random
import time
from collections import Counter

import requests

from seamstress import score8

from . import adapter, recent_chart, riot as riot_mod

log = logging.getLogger(__name__)

DISCORD_API = "https://discord.com/api/v10"
F_EPHEMERAL = 1 << 6
F_V2 = 1 << 15
COUNT = 10                          # 默认场次（旧中转不带 count）
COUNT_MIN = 5
PER_REQ_S = 0.35                    # 估算：一个 Riot 请求的往返
FIRST_REPLY_S = 20.0                # 预计超过这么久 → 先回"正在查"
PROGRESS_S = 120.0                  # 分段结果的间隔
CAP_S = 13 * 60.0                   # 最长查这么久（交互 token 15 分钟失效）
ACK_PAD_MS = 60_000                 # 告诉中转"还要多久"时多给的余量
ACK_EVERY_S = 60.0                  # 任务进行中每隔这么久 ack 一次（不管有没有进度）
COOLDOWN_TIERS = ((10, 60), (20, 120), (30, 300), (50, 600), (100, 1200))   # 场次 ≤ n → 冷却秒数
BIG = 20                            # 超过这么多场 = 大任务（全局同时一个）
MAX_ACTIVE = 4
CACHE_MAX = 600                     # 每局十个人的行（含小维度，实测约 70 KB / 局）→ 最多约 42 MB
STREAK_MAX = 20                     # 胜负条最多画几格
PING_S = 30.0
SILENT_S = 75.0                     # 这么久没收到任何消息（含 pong）→ 重连

# 模式表（和中转的 RECENT_MODES、register_commands 的选项对应）。rank = 单双 + 灵活一起算。
# 海克斯大乱斗（queue 2400）：Personal key 读详情 403，George 12-19 决定不做。
MODES = {
    "rank": {"type": "ranked", "zh": "排位", "en": "Ranked"},
    "solo": {"queue": 420, "zh": "单双排", "en": "Solo/Duo"},
    "flex": {"queue": 440, "zh": "灵活排位", "en": "Flex"},
    "aram": {"queue": 450, "zh": "大乱斗", "en": "ARAM"},
}
DIM_ORDER = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
DIM_NAMES = score8.NAMES              # 和战报同一套维度名
ROLE_NAMES = {"zh": {"TOP": "上路", "JUNGLE": "打野", "MIDDLE": "中路", "BOTTOM": "下路", "UTILITY": "辅助"},
              "en": {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}}

DUO_MIN = 3                         # 共同场次少于这么多不出组排对比
TEXT = {
    "duo_few": ("在 {who} 最近 {n} 场{mode}里，你们同队只有 {k} 场（{w} 胜），太少了，算不出组排对比。",
                "In {who}'s last {n} {mode} games you were teammates in only {k} ({w} won). That's too few for a comparison."),
    "duo_more": ("把场次调大再试试。", " Try a larger count."),
    "duo_none": ("在 {who} 最近 {n} 场{mode}里，你们没有同队过。", "You weren't on {who}'s team in any of their last {n} {mode} games."),
    "duo_self": ("查的就是你自己，选另一个人再用「只看和我组排」。", "That's you. Pick another player for \"with me\"."),
    "cool_user": ("你刚查过 {n} 场，冷却{cd}，请{wait}后再试。", "You just looked up {n} games ({cd} cooldown). Try again in {wait}."),
    "inflight": ("你上一次查询还没完成，等它出结果再查。", "Your last lookup is still running. Wait for it to finish."),
    "big_busy": ("现在有人在查大量对局，请稍后再试，或者查 {b} 场以内。", "Someone is running a large lookup. Try later, or ask for {b} games or fewer."),
    "cool_all": ("现在查的人太多了，请 1 分钟后再试。", "Too many lookups right now. Try again in a minute."),
    "auth": ("Riot 密钥无效，管理员更新后就能用。", "The Riot API key is invalid. It will work again once the admin updates it."),
    "down": ("Riot 暂时查不了，请稍后再试。", "Riot is not answering right now. Try again later."),
    "notfound": ("找不到 {rid}。检查一下名字和 # 后面的 tag。", "Can't find {rid}. Check the name and tag."),
    "none": ("{who} 最近没有{mode}对局。", "{who} has no recent {mode} games."),
    "timeout": ("这次查得太久了，请稍后再试。", "That took too long. Try again later."),
    "error": ("出了点问题，请稍后再试。", "Something went wrong. Try again later."),
    "working": ("正在查 {who} 最近 {n} 场{mode}，预计{eta}。查完会更新这条消息。",
                "Looking up {who}'s last {n} {mode} games, about {eta}. This message will update when it's done."),
    "working_cap": ("正在查 {who} 最近 {n} 场{mode}。额度不够一次查完，最多查 13 分钟，到时先给已算完的部分。",
                    "Looking up {who}'s last {n} {mode} games. That needs more quota than 13 minutes allow; you'll get what's done by then."),
    "capped": ("查询时间到了，先给已算完的 {a}/{b} 场。", "Time's up. Showing the {a} of {b} games done so far."),
    "down_mid": ("Riot 中途出错了，先给已算完的 {a}/{b} 场。", "Riot stopped answering partway. Showing the {a} of {b} games done so far."),
    "noaccess": ("Riot 不开放这些对局的详情，查不了。", "Riot doesn't share the details of these games."),
    "all_out": ("这 {k} 场都是重开局或拿不到详情，没有可统计的对局。", "All {k} games were remakes or unavailable, so there's nothing to rate."),
}


def t(key: str, lang: str, **kw) -> str:
    zh, en = TEXT[key]
    return (zh if lang == "zh" else en).format(**kw)


def eta_text(sec: float, lang: str) -> str:
    if sec < 60:
        return f" {max(5, int(math.ceil(sec / 5.0)) * 5)} 秒左右" if lang == "zh" else f"{max(5, int(math.ceil(sec / 5.0)) * 5)} seconds"
    m = int(math.ceil(sec / 60.0))
    return f" {m} 分钟左右" if lang == "zh" else f"{m} minute{'s' if m > 1 else ''}"


def cooldown_of(n: int) -> int:
    for top, sec in COOLDOWN_TIERS:
        if n <= top:
            return sec
    return COOLDOWN_TIERS[-1][1]


def _games_en(k: int) -> str:
    return f"{k} game" if k == 1 else f"{k} games"


def _wait(sec: int, lang: str) -> str:
    """还要等多久：≥ 1 分钟写成 "2 分 52 秒" / "2m 52s"。"""
    sec = max(1, int(sec))
    m, x = divmod(sec, 60)
    if lang == "zh":
        return f" {sec} 秒" if not m else (f" {m} 分钟" if not x else f" {m} 分 {x} 秒")
    return f"{sec}s" if not m else (f"{m}m" if not x else f"{m}m {x}s")


def _dur(sec: int, lang: str) -> str:
    if sec % 60 == 0:
        m = sec // 60
        return f" {m} 分钟" if lang == "zh" else f"{m}-minute"
    return f" {sec} 秒" if lang == "zh" else f"{sec}-second"


def budget_limits(limits, budget) -> tuple:
    """/最近对战 自己的限流窗口：**每个**全局窗口都只用一半（RECENT_BUDGET 设多大都越不过这条线，自动战报永远有一半），
    再加上 budget 本身（只能更紧）；budget 放最后（room() / ETA 按它算）。"""
    n_b, s_b = int(budget[0]), float(budget[1])
    out = [(max(1, int(n) // 2), float(s)) for n, s in limits]
    out = [w for w in out if w != (max(1, n_b), s_b)]
    out.append((max(1, n_b), s_b))
    return tuple(out)


def reserve_of(limits) -> int:
    """全局限流器里给自动战报留的底：最紧的窗口的一半（headroom 低于它 /最近对战 就等）。"""
    return max(1, min(int(n) for n, _s in limits) // 2)


def eta_of(reqs: int, room: int, budget) -> float:
    """reqs 个请求大概要多久：room = 预算窗口现在还剩几次；超出的按整窗口等。"""
    n, s = int(budget[0]), float(budget[1])
    if reqs <= room:
        return reqs * PER_REQ_S
    return math.ceil((reqs - room) / max(1, n)) * s + reqs * PER_REQ_S


class Cooldown:
    """按场次分档的个人冷却 + 每人同时一个任务 + 大任务全局一个 + 全局同时 MAX_ACTIVE 个。"""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.users: dict = {}               # user → (开始 / 结束时间, 冷却秒数, 场次)
        self.active: set = set()
        self.big = None

    def check(self, user: str, n: int) -> tuple[str, dict]:
        """→ ("", {}) 放行（记一次，之后必须 release）；否则 (文案 key, 参数)。"""
        now = self.clock()
        if user in self.active:
            return "inflight", {}
        last = self.users.get(user)
        if last is not None and now - last[0] < last[1]:
            return "cool_user", {"s": max(1, int(math.ceil(last[1] - (now - last[0])))), "cd": last[1], "n": last[2]}
        if len(self.active) >= MAX_ACTIVE:
            return "cool_all", {}
        if n > BIG and self.big is not None:
            return "big_busy", {"b": BIG}
        self.users[user] = (now, cooldown_of(n), n)
        self.active.add(user)
        if n > BIG:
            self.big = user
        if len(self.users) > 5000:
            self.users = {u: x for u, x in self.users.items() if now - x[0] < x[1]}
        return "", {}

    def release(self, user: str, refund: bool = False) -> None:
        """任务结束：冷却从**结束**时算起（13 分钟的任务结束后也有完整冷却）；refund = 名字打错 / 没有对局，不扣冷却。"""
        self.active.discard(user)
        if self.big == user:
            self.big = None
        last = self.users.get(user)
        if refund:
            self.users.pop(user, None)
        elif last is not None:
            self.users[user] = (self.clock(), last[1], last[2])


# ---------------------------------------------------------------- 每局 → 一行
def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _raw_row(p: dict) -> dict:
    return {"win": bool(p.get("win")), "k": int(p.get("kills") or 0), "d": int(p.get("deaths") or 0), "a": int(p.get("assists") or 0),
            "champ": str(p.get("championName") or "?"), "role": str(p.get("teamPosition") or p.get("individualPosition") or ""),
            "total": None, "six": {}, "subs": {}, "team": int(p.get("playerSubteamId") or p.get("teamId") or 0)}


def rows_of(match: dict, timeline: dict | None = None, lang: str = "zh") -> dict:
    """一局 MatchDto（+ TimelineDto）→ {puuid: 行}，十个人一起算（缓存按对局存，谁再查这局都不用再算）。
    行 = {win, k, d, a, champ, role, total, six, remake, t}。评分和自动战报同一条路：`adapter.build_report(match, timeline, …)`；
    评分失败 → 只有基础数据（total = None）。"""
    info = (match or {}).get("info") or {}
    parts = [p for p in info.get("participants") or [] if isinstance(p, dict) and p.get("puuid")]
    out = {}
    end = int(info.get("gameEndTimestamp") or info.get("gameCreation") or 0)
    for part in parts:
        row = _raw_row(part)
        row["remake"] = bool(part.get("gameEndedInEarlySurrender"))
        row["t"] = end
        if row["role"] in ("", "Invalid", "NONE"):
            row["role"] = ""
        out[str(part["puuid"])] = row
    if not out:
        return out
    try:
        # 视角（linked）不影响评分（12-19 实测：同一局换视角总分 / 八维完全一样），这里随便取第一个人
        rep = adapter.build_report(match, timeline, [next(iter(out))], lang)
    except Exception:
        log.warning("/最近对战：评分出错，这一局只用基础数据", exc_info=True)
        rep = None
    for pl in getattr(rep, "players", None) or []:
        row = out.get(getattr(pl, "puuid", "")) or out.get(getattr(pl, "key", ""))
        if row is None or getattr(pl, "afk", False):
            continue
        six = {k: _num(v) for k, v in (getattr(pl, "six", None) or {}).items() if k in DIM_ORDER and _num(v) is not None}
        total = _num(getattr(pl, "total", None))
        psubs = getattr(pl, "subs", None) or {}
        if psubs:                                     # 这个模式不适用的维度（大乱斗的地图控制等）six 里是 0，subs 里没有 → 去掉
            six = {k: v for k, v in six.items() if k in psubs}
        if total and total > 0:
            row["total"], row["six"] = total, six
            # 小维度（维度明细图用）：{维: ((id, 原值, 0–1 分), …)}，元组省内存（缓存里每局十个人都存）
            row["subs"] = {d: tuple((str(m), float(v), float(sc)) for m, v, sc in rows_)
                           for d, rows_ in (getattr(pl, "subs", None) or {}).items() if d in DIM_ORDER and rows_}
        if getattr(pl, "role", "") and not row["role"]:
            row["role"] = pl.role
    return out


def row_of(match: dict, puuid: str, lang: str = "zh", timeline: dict | None = None) -> dict | None:
    """这个人在这局的一行；不在这局里 → None。"""
    return rows_of(match, timeline, lang).get(puuid)


# ---------------------------------------------------------------- 汇总 + 排版
def summarize(rows: list) -> dict:
    """rows（新的在前）→ 汇总。重开局（提前投降）不计胜负 / 均分，只占一格。"""
    games = [r for r in rows if not r.get("remake") and not r.get("skip")]
    skipped = sum(1 for r in rows if r.get("skip"))
    n = len(games)
    wins = sum(1 for r in games if r["win"])
    k = sum(r["k"] for r in games)
    d = sum(r["d"] for r in games)
    a = sum(r["a"] for r in games)
    champs: dict = {}
    for i, r in enumerate(games):
        c = champs.setdefault(r["champ"], {"n": 0, "w": 0, "first": i})
        c["n"] += 1
        c["w"] += 1 if r["win"] else 0
    # 并列：场次多 → 胜场多 → 最近玩过的在前
    top = sorted(champs.items(), key=lambda kv: (-kv[1]["n"], -kv[1]["w"], kv[1]["first"]))[:3]
    roles = Counter(r["role"] for r in games if r["role"])
    scored = [r for r in games if r.get("total") is not None]
    dims = {}
    for dim in DIM_ORDER:
        vals = [r["six"][dim] for r in scored if dim in r.get("six", {})]
        if vals:
            dims[dim] = sum(vals) / len(vals)
    best = max(scored, key=lambda r: r["total"]) if scored else None
    worst = min(scored, key=lambda r: r["total"]) if len(scored) > 1 else None
    return {"n": n, "remakes": len(rows) - n - skipped, "skipped": skipped, "wins": wins, "losses": n - wins,
            "k": k / n if n else 0, "d": d / n if n else 0, "a": a / n if n else 0,
            "kda": (k + a) / max(1, d), "champs": [(c, x["n"], x["w"]) for c, x in top],
            "roles": roles.most_common(3), "streak": ["X" if r.get("skip") else "R" if r.get("remake") else ("W" if r["win"] else "L") for r in rows],
            "total": sum(r["total"] for r in scored) / len(scored) if scored else None, "scored": len(scored),
            "dims": dims, "best": best, "worst": worst}


def _game(r: dict) -> str:
    return f"{r['champ']} {r['k']}/{r['d']}/{r['a']}"


def render(s: dict, who: str, mode: str, lang: str, missing: int = 0, partial: tuple | None = None, capped=False) -> str:
    """partial = (已算, 总数)：分段结果 / 提前收尾；capped = 收尾原因（"capped" 13 分钟到了 / "down_mid" Riot 中途出错；
    True 当 "capped"），这是最后一次，不再更新。拿不到详情的场次（skip 行）在胜负条里占一格 ⬛，不计入统计。"""
    if capped is True:
        capped = "capped"
    zh = lang == "zh"
    mname = MODES[mode]["zh" if zh else "en"]
    # 左旧右新（和走势图同一方向；George 12-19 真机反馈：原来最新在最左边；只标右端「最新」）
    # 超过 STREAK_MAX 场只画最近的（手机上一行放得下；完整走势看图）
    marks = "".join({"W": "🟩", "L": "🟥", "R": "⬜", "X": "⬛"}[x] for x in reversed(s["streak"][:STREAK_MAX]))
    if len(s["streak"]) > STREAK_MAX:
        marks = "… " + marks
    rate = round(100 * s["wins"] / s["n"]) if s["n"] else 0
    k = s["n"] + s["remakes"] + s.get("skipped", 0)
    lines = [f"### {who} · {mname} · " + (f"最近 {k} 场" if zh else f"last {_games_en(k)}")]
    if partial:
        lines.append("-# " + (t(capped, lang, a=partial[0], b=partial[1]) if capped else
                              (f"已算 {partial[0]}/{partial[1]} 场，还在继续，算完会更新这条消息" if zh else
                               f"{partial[0]}/{partial[1]} games so far, still going. This message will update.")))
    streak = f"{marks} 最新" if zh else f"{marks} latest"
    if not s["n"]:                                       # 全是重开 / 拿不到：不报 0 胜 0 负、0.0 KDA
        lines += [streak, t("all_out", lang, k=k)]
        return "\n".join(lines)
    lines += [(f"**{s['wins']} 胜 {s['losses']} 负** · 胜率 {rate}%" if zh else f"**{s['wins']}W {s['losses']}L** · {rate}% win rate"),
              streak,
              (f"平均 KDA **{s['k']:.1f} / {s['d']:.1f} / {s['a']:.1f}**（{s['kda']:.2f}）" if zh else
               f"Avg KDA **{s['k']:.1f} / {s['d']:.1f} / {s['a']:.1f}** ({s['kda']:.2f})")]
    if s["champs"]:
        sep = "，" if zh else ", "
        items = [(f"{c} {n} 场 {w} 胜" if zh else f"{c} {n} games {w}W") for c, n, w in s["champs"]]
        lines.append(("常用英雄：" if zh else "Most played: ") + sep.join(items))
    if s["roles"]:
        names = ROLE_NAMES["zh" if zh else "en"]
        sep = "，" if zh else ", "
        lines.append(("分路：" if zh else "Roles: ") + sep.join(f"{names.get(r, r)} {n}" for r, n in s["roles"]))
    if s["total"] is not None:
        lines.append(f"**{'综合评分' if zh else 'Overall'} {score8.disp_text(s['total'])}**"
                     + (f"（{s['scored']} 场的平均）" if zh and s["scored"] < s["n"] else
                        f" (avg of {s['scored']})" if s["scored"] < s["n"] else ""))
        dn = DIM_NAMES["zh" if zh else "en"]
        lines.append(" · ".join(f"{dn[k]} {score8.disp_text(v)}" for k, v in s["dims"].items()))
        if s["best"]:
            lines.append((f"最佳：{_game(s['best'])}（{score8.disp_text(s['best']['total'])}）" if zh else
                          f"Best: {_game(s['best'])} ({score8.disp_text(s['best']['total'])})")
                         + ((f" · 最差：{_game(s['worst'])}（{score8.disp_text(s['worst']['total'])}）" if zh else
                             f" · Worst: {_game(s['worst'])} ({score8.disp_text(s['worst']['total'])})") if s["worst"] else ""))
    foot = "数据来自 Riot · 评分和战报同一套八维" if zh else "Data from Riot · same 8-dimension scoring as match reports"
    if missing:
        foot += f" · ⬛ {missing} 场拿不到详情" if zh else f" · ⬛ {_games_en(missing)} unavailable"
    lines.append(f"-# {foot}")
    return "\n".join(lines)


# ---------------------------------------------------------------- Discord（交互 token 改写回复）
IMG = "recent-{i}.png"
MAX_IMAGES = 4


class Discord:
    def __init__(self, session=None):
        self.s = session or requests.Session()

    def edit(self, app: str, token: str, text: str, v2: bool = True, image=None) -> bool:
        """改写 deferred 回复。image = 一张 PNG 或几张的列表（第一张 = 走势 + 雷达，后面 = 维度明细），一起上传，
        Components v2 的媒体画廊按顺序引用 attachment://recent-<i>.png（一张一行，竖着排）；每次改写都带完整的
        attachments 列表 = 换掉上一次的图。"""
        url = f"{DISCORD_API}/webhooks/{app}/{token}/messages/@original"
        imgs = [x for x in (image if isinstance(image, (list, tuple)) else [image]) if x][:MAX_IMAGES]
        names = [IMG.format(i=i) for i in range(len(imgs))]
        if v2:
            inner = [{"type": 10, "content": text[:3900]}]
            for nm in names:                              # 每张单独一个画廊：竖着一张一张排（同一个画廊会拼成网格）
                inner.append({"type": 12, "items": [{"media": {"url": f"attachment://{nm}"}}]})
            body = {"flags": F_V2, "components": [{"type": 17, "components": inner}]}
        else:
            body = {"content": text[:1990]}
        body["allowed_mentions"] = {"parse": []}
        body["attachments"] = [{"id": i, "filename": nm} for i, nm in enumerate(names)]
        try:
            if imgs:
                files = {f"files[{i}]": (nm, b, "image/png") for i, (nm, b) in enumerate(zip(names, imgs))}
                r = self.s.patch(url, data={"payload_json": json.dumps(body)}, files=files, timeout=30)
            else:
                r = self.s.patch(url, json=body, timeout=10)
            if r.status_code == 400 and v2:              # 万一 deferred 消息不让改成 Components v2：退回纯文字 + 图
                return self.edit(app, token, text, v2=False, image=image)
            return r.status_code < 300
        except requests.RequestException:
            return False

    def private_note(self, app: str, token: str, text: str) -> bool:
        """公开的 deferred 回复上只给本人看一句话（冷却等）：删掉"正在思考"，再发一条仅自己可见的跟进消息。"""
        base = f"{DISCORD_API}/webhooks/{app}/{token}"
        try:
            self.s.delete(base + "/messages/@original", timeout=10)
            r = self.s.post(base, json={"content": text, "flags": F_EPHEMERAL, "allowed_mentions": {"parse": []}}, timeout=10)
            return r.status_code < 300
        except requests.RequestException:
            return False


class Fail(Exception):
    """查不下去了：args[0] = 要显示的文字；refund = 不扣冷却（名字打错 / 没有对局 / Riot 不开放）。"""

    def __init__(self, text: str, refund: bool = False):
        super().__init__(text)
        self.refund = refund


FORBIDDEN = {"__forbidden__": True}           # _game：这一局 403


class Recent:
    def __init__(self, riot, riot_pool, work_pool, limits, discord=None, clock=time.monotonic, budget=None, max_count=30,
                 sleep=None):
        self.riot, self.riot_pool, self.work_pool = riot, riot_pool, work_pool
        limits = tuple(limits)
        n, s = max(limits, key=lambda x: x[1])
        b = (int(budget[0]), float(budget[1])) if budget else (max(1, int(n) // 2), float(s))
        # 估算 ETA 用的有效额度：RECENT_BUDGET 设得比"一半"还大时以一半为准（budget_limits 里真正卡住的就是它）
        cap = min([int(x) // 2 for x, sx in limits if float(sx) >= b[1]] or [b[0]])
        self.budget = (max(1, min(b[0], cap)), b[1])
        self.lim = riot_mod.RateLimiter(budget_limits(limits, b), clock=clock)
        self.reserve = reserve_of(limits)
        self.max_count = max(COUNT_MIN, int(max_count))
        self.cool = Cooldown(clock=clock)
        self.discord = discord or Discord()
        self.cache: collections.OrderedDict = collections.OrderedDict()
        self.clock = clock
        self.sleep = sleep or asyncio.sleep

    # ---- Riot：先在 asyncio 里等到 /最近对战 的额度和全局余量都够，再排进 riot_pool（之前排着的自动战报先跑）
    async def _slot(self, until: float) -> None:
        while True:
            if self.riot.limiter.headroom() < self.reserve:
                w = 1.0
            else:
                w = self.lim.try_acquire()
                if w <= 0:
                    return
            if self.clock() + w > until:
                raise asyncio.TimeoutError()
            await self.sleep(min(w, 5.0))

    async def _call(self, until: float, fn, *args):
        """额度到手后排进 riot_pool；连同排队、429 暂停、重试在内都不能超过 until（13 分钟收尾，交互 token 15 分钟失效）。
        超时只是不再等这个结果（线程里那次请求会自己做完、结果丢掉）。"""
        await self._slot(until)
        fut = asyncio.get_running_loop().run_in_executor(self.riot_pool, fn, *args)
        return await asyncio.wait_for(fut, max(1.0, until - self.clock()))

    def room(self) -> int:
        lim = self.lim
        with lim.lock:
            now = lim.clock()
            n, s = lim.limits[-1]
            return max(0, n - sum(1 for x in lim.hist if x > now - s))

    def _cached(self, mid: str):
        hit = self.cache.get(mid)
        if hit is not None:
            self.cache.move_to_end(mid)
        return hit

    def _store(self, mid: str, rows: dict) -> None:
        self.cache[mid] = rows
        self.cache.move_to_end(mid)
        while len(self.cache) > CACHE_MAX:
            self.cache.popitem(last=False)

    async def _game(self, mid: str, platform: str, lang: str, until: float):
        """→ 这一局十个人的行（缓存）；这一局拿不到（403 / 404）→ None。"""
        hit = self._cached(mid)
        if hit is not None:
            return hit
        try:
            m = await self._call(until, self.riot.match, mid, platform)
        except riot_mod.RiotAuthError as e:
            if "401" in str(e):
                raise                         # 密钥中途失效：整体按"密钥无效"收尾，不当成这一局拿不到
            return FORBIDDEN                  # 账号和列表都查到了，只有这一局 403：这个模式 / 这一局不开放，跳过
        if not m:
            return None
        tl, tl_ok = None, True
        try:
            tl = await self._call(until, self.riot.timeline, mid, platform)
        except (riot_mod.RiotAuthError, riot_mod.RiotUnavailable):
            tl_ok = False
        if tl is None:
            tl_ok = False                     # 没时间线 → 照样算（和战报一样退回只用详情），但不缓存，下次再试
        rows = await asyncio.get_running_loop().run_in_executor(self.work_pool, rows_of, m, tl, lang)
        if tl_ok and rows:
            self._store(mid, rows)
        return rows

    # ---- 一次查询
    async def run(self, job: dict, ack=None) -> bool:
        """查 + 分段改写回复。ack(ms) = 告诉中转还要多久（旧中转不认，忽略）。→ True = 不扣冷却。"""
        app, token = str(job.get("app") or ""), str(job.get("token") or "")
        lang = "zh" if job.get("lang") == "zh" else "en"
        loop = asyncio.get_running_loop()
        t0 = self.clock()
        until = t0 + CAP_S

        async def edit(text, image=None):
            await loop.run_in_executor(self.work_pool, self.discord.edit, app, token, text, True, image)

        async def tell(ms):
            if ack:
                try:
                    await ack(int(ms))
                except Exception:
                    pass

        async def keepalive():                # 不管进度如何，每 ACK_EVERY_S 秒告诉中转"还在算"（排队等额度时也一样）
            while True:
                await asyncio.sleep(ACK_EVERY_S)
                await tell(2 * ACK_EVERY_S * 1000 + ACK_PAD_MS)

        mode = job.get("mode")
        if mode not in MODES:
            await edit(t("error", lang))
            return True
        spec = MODES[mode]
        mname = spec["zh" if lang == "zh" else "en"]
        n = count_of(job, self.max_count)
        tgt = job.get("target") or {}
        me_job = job.get("me") or {}
        me, me_name = str(me_job.get("puuid") or ""), str(me_job.get("riot_id") or "") or ("你" if lang == "zh" else "you")
        puuid, region, rid = str(tgt.get("puuid") or ""), str(tgt.get("region") or ""), str(tgt.get("riot_id") or "")
        await tell(FIRST_REPLY_S * 1000 + ACK_PAD_MS)
        pinger = asyncio.ensure_future(keepalive())
        hits = 0
        try:
            if not puuid:
                name, _, tag = rid.rpartition("#")
                acc = await self._call(until, self.riot.account, name, tag)
                if not acc or not acc.get("puuid"):
                    raise Fail(t("notfound", lang, rid=rid), refund=True)
                puuid = str(acc["puuid"])
                rid = f"{acc.get('gameName') or name}#{acc.get('tagLine') or tag}"
                region = await self._call(until, self.riot.lol_region, puuid)
            if me and puuid == me:
                raise Fail(t("duo_self", lang), refund=True)
            platform = riot_mod.platform_of(region)
            who = rid or "?"
            ids = await self._call(until, self.riot.match_ids, puuid, platform, n, spec.get("queue"), spec.get("type", ""))
            ids = list(ids or [])[:n]
            if not ids:
                raise Fail(t("none", lang, who=who, mode=mname), refund=True)
            todo = [x for x in ids if x not in self.cache]
            eta = eta_of(2 * len(todo), self.room(), self.budget)
            long_job = eta > FIRST_REPLY_S
            if long_job:
                await edit(t("working", lang, who=who, n=len(ids), mode=mname, eta=eta_text(eta, lang)) if eta < CAP_S else
                           t("working_cap", lang, who=who, n=len(ids), mode=mname))
            await tell(min(eta, CAP_S) * 1000 + ACK_PAD_MS)
            rows, missing, forbidden, last = [], 0, 0, self.clock()
            mates: list = []                         # 和 rows 一一对应：发命令的人这一局同队的行 | None（只在 with_me 时）
            cut = None
            for i, mid in enumerate(ids):
                if mid in self.cache:
                    hits += 1
                try:
                    g = await self._game(mid, platform, lang, until)
                except asyncio.TimeoutError:
                    cut = "capped"
                    break
                except riot_mod.RiotUnavailable:
                    if not any(not x.get("skip") for x in rows):
                        raise
                    cut = "down_mid"          # 已经算了一些：先给这些
                    break
                if g is FORBIDDEN:
                    forbidden += 1
                r = None if g is FORBIDDEN else (g or {}).get(puuid)
                mr = None if (g is FORBIDDEN or r is None or not me) else (g or {}).get(me)
                mates.append(mr if mr is not None and mr.get("team") == r.get("team") else None)
                if r is None:
                    missing += 1
                    rows.append({"skip": True})          # 胜负条里占一格（⬛），"最新"不会落到更早的那局上
                else:
                    rows.append(r)
                if long_job and self.clock() - last >= PROGRESS_S and i + 1 < len(ids) and len(rows) > missing:
                    last = self.clock()
                    await self._show(edit, rows, who, mode, lang, missing, (i + 1, len(ids)), False, mates if me else None, me_name)
            if forbidden == len(ids):
                raise Fail(t("noaccess", lang), refund=True)
            if len(rows) == missing:
                raise Fail(t("timeout" if cut == "capped" else "down", lang))
            shared = [(a_, b_) for a_, b_ in zip(rows, mates) if b_ is not None and not a_.get("remake")]
            if me and len(shared) < DUO_MIN:          # 重开局不算（不然 3 场重开也能算出"契合度"）
                if not shared:
                    raise Fail(t("duo_none", lang, who=who, n=len(rows), mode=mname))
                more = "" if (cut or n >= self.max_count or len(ids) < n) else t("duo_more", lang)
                raise Fail(t("duo_few", lang, who=who, n=len(rows), mode=mname, k=len(shared),
                             w=sum(1 for a_, _b in shared if a_["win"])) + more)
            await self._show(edit, rows, who, mode, lang, missing, (len(rows), len(ids)) if cut else None, cut or False,
                             mates if me else None, me_name)
            log.info("/最近对战：%s %d 场（%d 局缓存命中）用时 %.1f 秒%s", mode, len(ids), hits, self.clock() - t0,
                     {"capped": "（时间到，收尾）", "down_mid": "（Riot 中途出错，收尾）"}.get(cut, ""))
        except Fail as e:
            await edit(str(e.args[0]))
            return e.refund
        except asyncio.TimeoutError:
            await edit(t("timeout", lang))
        except riot_mod.RiotAuthError:
            await edit(t("auth", lang))
        except riot_mod.RiotUnavailable:
            await edit(t("down", lang))
        finally:
            pinger.cancel()
        return False

    async def _show(self, edit, rows, who, mode, lang, missing, partial, capped, mates=None, me_name=""):
        loop = asyncio.get_running_loop()
        if mates is not None:                         # 组排模式：永远不出单人结果（中途还没找到同队的局 → 这次先不更新）
            pairs = [(a, b) for a, b in zip(rows, mates) if b is not None]
            if not any(not a.get("remake") for a, _b in pairs):
                return
            text = render_duo(pairs, rows, who, me_name, mode, lang, partial=partial, capped=capped, missing=missing)
            main = await loop.run_in_executor(self.work_pool, recent_chart.render, duo_series(pairs, who, me_name), lang,
                                              partial if partial and not capped else None)
            await edit(text, [main] if main else None)
            return
        s = summarize(rows)
        text = render(s, who, mode, lang, missing=missing, partial=partial, capped=capped)
        images = []
        if s["n"]:                                        # 全是重开 / 拿不到：只发一句话，不发空图
            main = await loop.run_in_executor(self.work_pool, recent_chart.render, [series_of(rows, who)], lang,
                                              partial if partial and not capped else None)
            images = ([main] if main else []) + await loop.run_in_executor(self.work_pool, subdims_png, rows, who, mode, lang)
        await edit(text, images or None)

    async def compute(self, job: dict) -> str:
        """测试 / 调试用：跑一遍，返回最后一次改写的文字。"""
        seen = []
        real = self.discord

        class _Cap:
            def edit(self, app, token, text, v2=True, image=None):
                seen.append(text)
                return True
        self.discord = _Cap()
        try:
            await self.run(job)
        finally:
            self.discord = real
        return seen[-1] if seen else ""

    async def handle(self, job: dict, ack=None) -> None:
        app, token = str(job.get("app") or ""), str(job.get("token") or "")
        lang = "zh" if job.get("lang") == "zh" else "en"
        user = str(job.get("user") or "")
        loop = asyncio.get_running_loop()
        why, kw = self.cool.check(user, count_of(job, self.max_count))
        if why:
            if why == "cool_user":
                kw["cd"], kw["wait"] = _dur(int(kw["cd"]), lang), _wait(kw.pop("s"), lang)
            text = t(why, lang, **kw)
            if job.get("private"):
                await loop.run_in_executor(self.work_pool, self.discord.edit, app, token, text, False)
            else:
                await loop.run_in_executor(self.work_pool, self.discord.private_note, app, token, text)
            return
        refund = False
        try:
            refund = await self.run(job, ack)
        except Exception:
            log.warning("/最近对战 出错", exc_info=True)
            await loop.run_in_executor(self.work_pool, self.discord.edit, app, token, t("error", lang), True)
        finally:
            self.cool.release(user, refund=bool(refund))


def count_of(job: dict, max_count: int) -> int:
    """任务里的场次 → 夹到 COUNT_MIN..max_count；没有（旧中转）/ 认不出 → COUNT。"""
    try:
        n = int(job.get("count") or COUNT)
    except (TypeError, ValueError):
        n = COUNT
    return max(COUNT_MIN, min(int(max_count), n))


def subs_avg(rows: list) -> dict:
    """rows → 每个小维度在有这一项的那些局里的平均：{维: [(id, 平均原值, 平均 0–1 分)]}（score8.METRICS 的顺序）。"""
    acc: dict = {}
    for r in rows:
        if r.get("skip") or r.get("remake") or r.get("total") is None:
            continue
        for d, items in (r.get("subs") or {}).items():
            for mid, v, sc in items:
                a = acc.setdefault(d, {}).setdefault(mid, [0.0, 0.0, 0])
                a[0] += v
                a[1] += sc
                a[2] += 1
    order = {m.id: i for i, m in enumerate(score8.METRICS)}
    return {d: [(mid, a[0] / a[2], a[1] / a[2]) for mid, a in sorted(ms.items(), key=lambda kv: order.get(kv[0], 99))]
            for d, ms in acc.items()}


def dims_of(rows: list, lang: str) -> list:
    """维度明细图的输入（和战报的 players[].dims 同一个结构，score8.dims_detail 生成）：维度分 = 八维均分，小项 = 各局平均。"""
    s = summarize(rows)
    subs = subs_avg(rows)
    axes = [d for d in score8.DIMS if d in s["dims"] and subs.get(d)]
    return score8.dims_detail(subs, s["dims"], axes, (), lang)


def subdims_png(rows: list, who: str, mode: str, lang: str) -> list:
    """维度明细图（charts.render_subdims，和战报同一套版式）：峡谷一般 2 页、大乱斗 1 页；画不出来 → []。"""
    from seamstress import charts
    dims = dims_of(rows, lang)
    if not dims:
        return []
    n = sum(1 for r in rows if not r.get("skip") and not r.get("remake"))
    head = {"rank": None, "scored": False, "me": False, "name": who, "role": "",
            "champion": (f"{MODES[mode]['zh']} · 最近 {n} 场均值" if lang == "zh" else f"{MODES[mode]['en']} · avg of {_games_en(n)}")}
    try:
        return charts.render_subdims(head, dims, lang) or []
    except Exception:
        log.warning("/最近对战：维度明细图出错", exc_info=True)
        return []


def series_of(rows: list, name: str, color: str = "gwen_hi") -> dict:
    """rows（新的在前）→ 合成图的一组：games 旧 → 新（重开局、拿不到的不画），dims = 八维均分。"""
    s = summarize(rows)
    games = [{"total": r.get("total"), "win": r["win"]} for r in reversed(rows) if not r.get("remake") and not r.get("skip")]
    return {"name": name, "color": color, "games": games, "dims": s["dims"]}


# ---------------------------------------------------------------- 第二期：只看和我组排 + 契合度
def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def synergy(pairs: list, rows: list) -> dict:
    """契合度（0–100）。pairs = [(目标那一局的行, 发命令的人同一局的行)]（新的在前），rows = 目标这 N 场全部的行。
    三项（权重 0.4 / 0.3 / 0.3）：
    - win：组排胜率，往 50% 收 5 场（贝叶斯平滑），30% → 0、70% → 1；
    - lift：目标组排时的平均分 − 同一批里没和你同队时的平均分（内部 0–100 分），−15 → 0、+15 → 1；没有对照局 → 0.5；
    - fit：分工互补，两人八维均分各自减去自己的平均后的余弦相似度 c，(1 − c) / 2（一人弱的维度另一人强 → 高）。
    → {"score", "win", "lift", "fit", "wr", "wr_s", "delta", "few"}。"""
    games = [(a, b) for a, b in pairs if not a.get("remake")]
    k = len(games)
    w = sum(1 for a, _b in games if a["win"])
    wr = w / k if k else 0.0
    wr_s = (w + 2.5) / (k + 5)
    win = _clamp01((wr_s - 0.3) / 0.4)
    duo_ids = {id(a) for a, _b in games}
    tot_duo = [a["total"] for a, _b in games if a.get("total") is not None]
    tot_solo = [r["total"] for r in rows if id(r) not in duo_ids and not r.get("skip") and not r.get("remake")
                and r.get("total") is not None]
    delta = (sum(tot_duo) / len(tot_duo) - sum(tot_solo) / len(tot_solo)) if tot_duo and tot_solo else None
    lift = 0.5 if delta is None else _clamp01((delta + 15) / 30)
    da = summarize([a for a, _b in games])["dims"]
    db = summarize([b for _a, b in games])["dims"]
    keys = [d for d in DIM_ORDER if d in da and d in db]
    fit = 0.5
    if len(keys) >= 3:
        ma, mb = sum(da[d] for d in keys) / len(keys), sum(db[d] for d in keys) / len(keys)
        va, vb = [da[d] - ma for d in keys], [db[d] - mb for d in keys]
        na_, nb_ = math.sqrt(sum(x * x for x in va)), math.sqrt(sum(x * x for x in vb))
        if na_ > 1e-6 and nb_ > 1e-6:
            fit = _clamp01((1 - sum(x * y for x, y in zip(va, vb)) / (na_ * nb_)) / 2)
    score = round(100 * (0.4 * win + 0.3 * lift + 0.3 * fit))
    return {"score": score, "win": win, "lift": lift, "fit": fit, "wr": wr, "wr_s": wr_s, "delta": delta, "few": k < 5}


def synergy_word(score: int, lang: str) -> str:
    zh = ("很合拍", "挺合拍", "还行", "一般", "不太搭")
    en = ("great duo", "good duo", "decent", "so-so", "not a great fit")
    i = 0 if score >= 80 else 1 if score >= 65 else 2 if score >= 50 else 3 if score >= 35 else 4
    return (zh if lang == "zh" else en)[i]


def duo_series(pairs: list, who: str, me_name: str) -> list:
    """合成图的两组：目标（p1 色）和发命令的人（p2 色），只取这些共同场次。"""
    a = series_of([x for x, _y in pairs], who, "p1")
    b = series_of([y for _x, y in pairs], me_name, "p2")
    return [a, b]


def render_duo(pairs: list, rows: list, who: str, me_name: str, mode: str, lang: str, partial=None, capped=False,
               missing: int = 0) -> str:
    zh = lang == "zh"
    if capped is True:
        capped = "capped"
    mname = MODES[mode]["zh" if zh else "en"]
    sa, sb = summarize([a for a, _b in pairs]), summarize([b for _a, b in pairs])
    syn = synergy(pairs, rows)
    k = sa["n"] + sa["remakes"]
    n_all = len(rows)
    rate = round(100 * sa["wins"] / sa["n"]) if sa["n"] else 0
    marks = "".join({"W": "🟩", "L": "🟥", "R": "⬜"}[x] for x in reversed(sa["streak"][:STREAK_MAX]))
    if len(sa["streak"]) > STREAK_MAX:
        marks = "… " + marks
    lines = [f"### {who} × {me_name} · {mname} · " + (f"组排 {k} 场" if zh else f"together in {_games_en(k)}")]
    if partial:
        lines.append("-# " + (t(capped, lang, a=partial[0], b=partial[1]) if capped else
                              (f"已算 {partial[0]}/{partial[1]} 场，还在继续，算完会更新这条消息" if zh else
                               f"{partial[0]}/{partial[1]} games so far, still going. This message will update.")))
    lines.append(f"-# 从 {who} 最近 {n_all} 场{mname}里挑出你们同队的场次" if zh else
                 f"-# Games where you were on {who}'s team, out of their last {_games_en(n_all)}")
    lines += [(f"**{sa['wins']} 胜 {sa['losses']} 负** · 胜率 {rate}%" if zh else f"**{sa['wins']}W {sa['losses']}L** · {rate}% win rate"),
              (f"{marks} 最新" if zh else f"{marks} latest")]
    word = synergy_word(syn["score"], lang)
    lines.append((f"**契合度 {syn['score']}** · {word}" if zh else f"**Synergy {syn['score']}** · {word}")
                 + ((" · 样本少，仅供参考" if zh else " · small sample, take it lightly") if syn["few"] else ""))
    parts = [(f"组排胜率 {round(syn['wr'] * 100)}%" if zh else f"win rate together {round(syn['wr'] * 100)}%")]
    if syn["delta"] is not None:
        dv = score8.disp_diff(syn["delta"])
        sign = "+" if dv >= 0 else "−"
        parts.append((f"{who.split('#')[0]} 和你同队时评分 {sign}{abs(dv):.1f}" if zh else
                      f"{who.split('#')[0]} rates {sign}{abs(dv):.1f} with you"))
    else:
        parts.append(("没有不同队的局可对比，评分变化按中间值算" if zh else "no games apart to compare, rating change counted as neutral"))
    parts.append((f"分工互补 {round(syn['fit'] * 100)}" if zh else f"role fit {round(syn['fit'] * 100)}"))
    lines.append("-# " + " · ".join(parts))
    dn = DIM_NAMES["zh" if zh else "en"]
    for nm, s in ((who, sa), (me_name, sb)):
        if s["total"] is None:
            continue
        top = sorted(s["dims"].items(), key=lambda kv: -kv[1])[:2]
        champs = ("，" if zh else ", ").join(c for c, _n, _w in s["champs"][:2])
        lines.append(f"**{nm}** " + (f"综合 {score8.disp_text(s['total'])} · KDA {s['k']:.1f}/{s['d']:.1f}/{s['a']:.1f}" if zh else
                                    f"overall {score8.disp_text(s['total'])} · KDA {s['k']:.1f}/{s['d']:.1f}/{s['a']:.1f}")
                     + (f" · 强项 " if zh else " · best at ") + ("、" if zh else ", ").join(f"{dn[d]} {score8.disp_text(v)}" for d, v in top)
                     + (f" · {champs}" if champs else ""))
    foot = ("契合度 = 组排胜率（往 50% 收 5 场）40% + 同队时的评分变化 30% + 八维分工互补 30%" if zh else
            "Synergy = win rate together (smoothed toward 50% by 5 games) 40% + rating change with you 30% + 8-dim role fit 30%")
    if missing:
        foot += f" · ⬛ {missing} 场拿不到详情" if zh else f" · {_games_en(missing)} unavailable"
    lines.append("-# " + foot)
    return "\n".join(lines)


# ---------------------------------------------------------------- 领任务的 WebSocket
def jobs_url(relay: str) -> str:
    r = str(relay or "").rstrip("/")
    return ("wss://" + r[len("https://"):] if r.startswith("https://") else r) + "/cloud/jobs"


async def run_jobs(recent: Recent, relay: str, secret: str, session_factory=None, on_note=None) -> None:
    """常驻：连上中转领任务；断线退避重连（1 → 60 秒，带抖动）。心跳：每 PING_S 秒发 ping，SILENT_S 秒没消息就重连。
    on_note：中转顺带推的通知（{"t": "vr", ...}，快速播报：软件交了语音素材）交给它；它出错不影响领任务。"""
    import aiohttp
    url, back = jobs_url(relay), 1.0
    tasks: set = set()
    conn = {"ws": None}                       # 当前那条连接：断线重连后，进行中的任务把 ack / done 发到新连接上
    while True:
        try:
            async with (session_factory or aiohttp.ClientSession)() as http:
                async with http.ws_connect(url, headers={"Authorization": "Bearer " + secret}, autoping=True) as ws:
                    log.info("/最近对战：已连上中转领任务")
                    conn["ws"] = ws
                    back = 1.0
                    last = time.monotonic()
                    while True:
                        try:
                            msg = await ws.receive(timeout=PING_S)
                        except asyncio.TimeoutError:
                            if time.monotonic() - last > SILENT_S:
                                log.info("/最近对战：中转 %d 秒没回应，重连", int(SILENT_S))
                                break
                            await ws.send_str('{"t":"ping"}')
                            continue
                        if msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.ERROR):
                            break
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        last = time.monotonic()
                        try:
                            job = json.loads(msg.data)
                        except ValueError:
                            continue
                        if isinstance(job, dict) and job.get("t") == "vr" and on_note is not None:
                            try:
                                on_note(job)
                            except Exception:
                                log.warning("处理中转通知出错", exc_info=True)
                            continue
                        if not isinstance(job, dict) or job.get("t") != "job" or not job.get("id"):
                            continue

                        async def one(j=job):
                            async def ack(ms, jid=j["id"]):
                                await conn["ws"].send_str(json.dumps({"t": "ack", "id": jid, "ms": int(ms)}))
                            try:
                                await recent.handle(j, ack)
                            finally:
                                try:
                                    await conn["ws"].send_str(json.dumps({"t": "done", "id": j["id"]}))
                                except Exception:
                                    pass
                        task = asyncio.ensure_future(one())
                        tasks.add(task)
                        task.add_done_callback(tasks.discard)
                    if ws.close_code == 4000:
                        log.info("/最近对战：这条连接被新的连接顶掉了")
        except asyncio.CancelledError:
            raise
        except Exception as e:     # noqa: BLE001 — 连不上 / 握手被拒：退避重试
            log.info("/最近对战：连中转失败（%s），%.0f 秒后重试", e.__class__.__name__, back)
        await asyncio.sleep(back * (0.8 + 0.4 * random.random()))
        back = min(60.0, back * 2)
