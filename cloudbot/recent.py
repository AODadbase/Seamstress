"""/最近对战（/recent）：某人最近 10 场排位 / 大乱斗的汇总（George 2026-12-19；PM 评估过的方案见 relay/src/index.js 的 recentCommand）。

流程：中转收斜杠命令 → 回 deferred → 经 "cloudjobs" 那条 WebSocket（GET <RELAY_URL>/cloud/jobs，Bearer CLOUD_SECRET）把任务推到这里 →
这里冷却 / 额度检查 → 找人（Riot ID 才要 account-v1）→ match-v5 最近 10 场 id → 10 场详情（不取 timeline）→ 每场
`adapter.build_report` 跑八维评分 → 只取这个人那一行 → 汇总排版 → 用交互 token 改写那条回复 → 回中转 {"t":"done"}。

- **不落库**：数据即取即丢；对局详情在内存里缓存 5 分钟（同一局重复查不再打 Riot）。交互 token 不写日志。
- **自动战报优先**：Riot 请求一个一个排进和自动战报同一条工作线程（riot_pool），之前排着的自动战报请求先跑；每发一个请求前看
  限流器的余量，余量不到最大窗口额度的一半（RESERVE）就停下、回"稍后再试"。
  最坏情况：每次最多 PER_JOB = 12 个请求（account 1 + ids 1 + 详情 10；@成员 / 自己 不要 account）；全局每个窗口最多
  jobs_per_window = ⌊(n / 2) / 12⌋ 次（个人密钥 100 次 / 2 分钟 → 4 次，48 个请求；生产密钥按 RIOT_RATE 自动放大），
  所以 /最近对战 在任何窗口里最多用掉一半额度，另一半永远留给自动战报。
- **冷却**（内存，重启清零）：每人 60 秒一次；全局每个最大窗口 jobs_per_window 次。
- 收尾时限 20 秒（中转那边 25 秒兜底）。
"""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import random
import time
from collections import Counter

import requests

from . import adapter, riot as riot_mod

log = logging.getLogger(__name__)

DISCORD_API = "https://discord.com/api/v10"
F_EPHEMERAL = 1 << 6
F_V2 = 1 << 15
COUNT = 10
PER_JOB = 2 + COUNT                 # account + ids + 详情（最坏情况）
USER_COOLDOWN_S = 60.0
DEADLINE_S = 20.0
CACHE_S = 300.0
CACHE_MAX = 300
PING_S = 30.0
SILENT_S = 75.0                     # 这么久没收到任何消息（含 pong）→ 重连

# 模式表（和中转的 RECENT_MODES、register_commands 的选项对应）。海克斯大乱斗（queue 2400）：Personal key 读详情 403，
# 换上生产密钥后用 tools/riot_probe_match.py 复测，200 再加一行 "mayhem": {"queue": 2400, …}。
MODES = {
    "rank": {"type": "ranked", "zh": "排位", "en": "Ranked"},
    "aram": {"queue": 450, "zh": "大乱斗", "en": "ARAM"},
}
DIM_ORDER = ("kda", "dmg", "tank", "farm", "support", "cc", "map", "survive")
DIM_NAMES = {"zh": {"kda": "KDA", "dmg": "输出", "tank": "承伤", "farm": "发育", "support": "支援", "cc": "控制",
                    "map": "地图控制", "survive": "存活"},
             "en": {"kda": "KDA", "dmg": "Damage", "tank": "Tank", "farm": "Economy", "support": "Support", "cc": "Control",
                    "map": "Map", "survive": "Survival"}}
ROLE_NAMES = {"zh": {"TOP": "上路", "JUNGLE": "打野", "MIDDLE": "中路", "BOTTOM": "下路", "UTILITY": "辅助"},
              "en": {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "Bot", "UTILITY": "Support"}}

TEXT = {
    "cool_user": ("每人 60 秒只能查一次，请 {s} 秒后再试。", "One lookup per minute. Try again in {s}s."),
    "cool_all": ("现在查的人太多了，请 {s} 秒后再试。", "Too many lookups right now. Try again in {s}s."),
    "busy": ("Riot 查询正在给自动战报让路，请 1 分钟后再试。", "Riot lookups are busy with match reports. Try again in a minute."),
    "auth": ("Riot 密钥无效，管理员更新后就能用。", "The Riot API key is invalid. It will work again once the admin updates it."),
    "down": ("Riot 暂时查不了，请稍后再试。", "Riot is not answering right now. Try again later."),
    "notfound": ("找不到 {rid}。检查一下名字和 # 后面的 tag。", "Can't find {rid}. Check the name and tag."),
    "none": ("{who} 最近没有{mode}对局。", "{who} has no recent {mode} games."),
    "timeout": ("这次查得太久了，请稍后再试。", "That took too long. Try again later."),
    "error": ("出了点问题，请稍后再试。", "Something went wrong. Try again later."),
}


def t(key: str, lang: str, **kw) -> str:
    zh, en = TEXT[key]
    return (zh if lang == "zh" else en).format(**kw)


def jobs_per_window(limits) -> tuple[int, float]:
    """→ (全局每个窗口最多几次, 窗口秒数)：取最长的那个窗口，只用它一半的额度。"""
    n, s = max(limits, key=lambda x: x[1])
    return max(1, (int(n) // 2) // PER_JOB), float(s)


def reserve_of(limits) -> int:
    """自动战报保底额度：每个窗口都至少留一半；返回最紧的那个（headroom 是各窗口里剩得最少的）。"""
    return max(1, min(int(n) for n, _s in limits) // 2)


class Cooldown:
    def __init__(self, limits, clock=time.monotonic, user_s: float = USER_COOLDOWN_S):
        self.clock, self.user_s = clock, user_s
        self.max_jobs, self.window = jobs_per_window(limits)
        self.users: dict = {}
        self.hist = collections.deque()

    def check(self, user: str) -> tuple[str, int]:
        """→ ("", 0) 放行（并记一次）；("cool_user" | "cool_all", 还要等几秒)。"""
        now = self.clock()
        last = self.users.get(user)
        if last is not None and now - last < self.user_s:
            return "cool_user", int(self.user_s - (now - last)) + 1
        while self.hist and self.hist[0] <= now - self.window:
            self.hist.popleft()
        if len(self.hist) >= self.max_jobs:
            return "cool_all", int(self.hist[0] + self.window - now) + 1
        self.users[user] = now
        self.hist.append(now)
        if len(self.users) > 5000:
            self.users = {u: x for u, x in self.users.items() if now - x < self.user_s}
        return "", 0


# ---------------------------------------------------------------- 每局 → 一行
def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _raw_row(p: dict) -> dict:
    return {"win": bool(p.get("win")), "k": int(p.get("kills") or 0), "d": int(p.get("deaths") or 0), "a": int(p.get("assists") or 0),
            "champ": str(p.get("championName") or "?"), "role": str(p.get("teamPosition") or p.get("individualPosition") or ""),
            "total": None, "six": {}}


def row_of(match: dict, puuid: str, lang: str = "zh") -> dict | None:
    """一局 MatchDto → 这个人的一行 {win, k, d, a, champ, role, total, six, remake}；不在这局里 → None。
    评分失败 → 只有基础数据（total = None）。"""
    info = (match or {}).get("info") or {}
    part = next((p for p in info.get("participants") or [] if isinstance(p, dict) and p.get("puuid") == puuid), None)
    if part is None:
        return None
    row = _raw_row(part)
    row["remake"] = bool(part.get("gameEndedInEarlySurrender"))
    row["t"] = int(info.get("gameEndTimestamp") or info.get("gameCreation") or 0)
    if row["role"] in ("", "Invalid", "NONE"):
        row["role"] = ""
    try:
        rep = adapter.build_report(match, None, [puuid], lang)
    except Exception:
        log.warning("/最近对战：评分出错，这一局只用基础数据", exc_info=True)
        rep = None
    pl = next((x for x in getattr(rep, "players", None) or [] if getattr(x, "puuid", "") == puuid or getattr(x, "key", "") == puuid), None)
    if pl is not None and not getattr(pl, "afk", False):
        six = {k: _num(v) for k, v in (getattr(pl, "six", None) or {}).items() if k in DIM_ORDER and _num(v) is not None}
        total = _num(getattr(pl, "total", None))
        if total and total > 0:
            row["total"], row["six"] = total, six
        if getattr(pl, "role", "") and not row["role"]:
            row["role"] = pl.role
    return row


# ---------------------------------------------------------------- 汇总 + 排版
def summarize(rows: list) -> dict:
    """rows（新的在前）→ 汇总。重开局（提前投降）不计胜负 / 均分，只占一格。"""
    games = [r for r in rows if not r.get("remake")]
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
    return {"n": n, "remakes": len(rows) - n, "wins": wins, "losses": n - wins,
            "k": k / n if n else 0, "d": d / n if n else 0, "a": a / n if n else 0,
            "kda": (k + a) / max(1, d), "champs": [(c, x["n"], x["w"]) for c, x in top],
            "roles": roles.most_common(3), "streak": ["R" if r.get("remake") else ("W" if r["win"] else "L") for r in rows],
            "total": sum(r["total"] for r in scored) / len(scored) if scored else None, "scored": len(scored),
            "dims": dims, "best": best, "worst": worst}


def _game(r: dict) -> str:
    return f"{r['champ']} {r['k']}/{r['d']}/{r['a']}"


def render(s: dict, who: str, mode: str, lang: str, missing: int = 0) -> str:
    zh = lang == "zh"
    mname = MODES[mode]["zh" if zh else "en"]
    marks = "".join({"W": "🟩", "L": "🟥", "R": "⬜"}[x] for x in s["streak"])
    rate = round(100 * s["wins"] / s["n"]) if s["n"] else 0
    lines = [f"### {who} · {mname} · {'最近' if zh else 'last'} {s['n'] + s['remakes']} {'场' if zh else 'games'}",
             (f"**{s['wins']} 胜 {s['losses']} 负** · 胜率 {rate}%" if zh else f"**{s['wins']}W {s['losses']}L** · {rate}% win rate"),
             f"{marks}  {'← 最新' if zh else '← newest'}",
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
        lines.append(f"**{'综合评分' if zh else 'Overall'} {s['total']:.0f}**"
                     + (f"（{s['scored']} 场的平均）" if zh and s["scored"] < s["n"] else
                        f" (avg of {s['scored']})" if s["scored"] < s["n"] else ""))
        dn = DIM_NAMES["zh" if zh else "en"]
        lines.append(" · ".join(f"{dn[k]} {v:.0f}" for k, v in s["dims"].items()))
        if s["best"]:
            lines.append((f"最佳：{_game(s['best'])}（{s['best']['total']:.0f}）" if zh else
                          f"Best: {_game(s['best'])} ({s['best']['total']:.0f})")
                         + ((f" · 最差：{_game(s['worst'])}（{s['worst']['total']:.0f}）" if zh else
                             f" · Worst: {_game(s['worst'])} ({s['worst']['total']:.0f})") if s["worst"] else ""))
    foot = "数据来自 Riot · 评分和战报同一套八维" if zh else "Data from Riot · same 8-dimension scoring as match reports"
    if missing:
        foot += f" · {missing} 场拿不到详情" if zh else f" · {missing} game(s) unavailable"
    lines.append(f"-# {foot}")
    return "\n".join(lines)


# ---------------------------------------------------------------- Discord（交互 token 改写回复）
class Discord:
    def __init__(self, session=None):
        self.s = session or requests.Session()

    def edit(self, app: str, token: str, text: str, v2: bool = True) -> bool:
        url = f"{DISCORD_API}/webhooks/{app}/{token}/messages/@original"
        body = ({"flags": F_V2, "components": [{"type": 17, "components": [{"type": 10, "content": text[:3900]}]}]} if v2
                else {"content": text[:1990]})
        body["allowed_mentions"] = {"parse": []}
        try:
            r = self.s.patch(url, json=body, timeout=10)
            if r.status_code == 400 and v2:              # 万一 deferred 消息不让改成 Components v2：退回纯文字
                return self.edit(app, token, text, v2=False)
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


class Busy(Exception):
    """额度不够，给自动战报让路。"""


class Recent:
    def __init__(self, riot, riot_pool, work_pool, limits, discord=None, clock=time.monotonic):
        self.riot, self.riot_pool, self.work_pool = riot, riot_pool, work_pool
        self.cool = Cooldown(limits, clock=clock)
        self.reserve = reserve_of(limits)
        self.discord = discord or Discord()
        self.cache: dict = {}
        self.clock = clock

    # ---- Riot（每个请求单独排进 riot_pool：之前排着的自动战报先跑）
    async def _call(self, fn, *args):
        if self.riot.limiter.headroom() < self.reserve:
            raise Busy()
        return await asyncio.get_running_loop().run_in_executor(self.riot_pool, fn, *args)

    async def _match(self, mid: str, platform: str):
        now = self.clock()
        hit = self.cache.get(mid)
        if hit and now - hit[0] < CACHE_S:
            return hit[1]
        try:
            m = await self._call(self.riot.match, mid, platform)
        except riot_mod.RiotAuthError:
            return None                       # 账号和列表都查到了，只有这一局 403：这个模式 / 这一局不开放，跳过
        if m:
            if len(self.cache) >= CACHE_MAX:
                self.cache = {k: v for k, v in self.cache.items() if now - v[0] < CACHE_S}
            self.cache[mid] = (now, m)
        return m

    async def compute(self, job: dict) -> str:
        """→ 要显示的文字（结果或者大白话错误）。"""
        lang = "zh" if job.get("lang") == "zh" else "en"
        mode = job.get("mode")
        if mode not in MODES:
            return t("error", lang)
        tgt = job.get("target") or {}
        puuid, region, rid = str(tgt.get("puuid") or ""), str(tgt.get("region") or ""), str(tgt.get("riot_id") or "")
        try:
            if not puuid:
                name, _, tag = rid.rpartition("#")
                acc = await self._call(self.riot.account, name, tag)
                if not acc or not acc.get("puuid"):
                    return t("notfound", lang, rid=rid)
                puuid = str(acc["puuid"])
                rid = f"{acc.get('gameName') or name}#{acc.get('tagLine') or tag}"
                region = await self._call(self.riot.lol_region, puuid)
            platform = riot_mod.platform_of(region)
            spec = MODES[mode]
            ids = await self._call(self.riot.match_ids, puuid, platform, COUNT, spec.get("queue"), spec.get("type", ""))
            who = rid or "?"
            if not ids:
                return t("none", lang, who=who, mode=spec["zh" if lang == "zh" else "en"])
            matches = []
            for mid in ids:
                matches.append(await self._match(mid, platform))
        except Busy:
            return t("busy", lang)
        except riot_mod.RiotAuthError:
            return t("auth", lang)
        except riot_mod.RiotUnavailable:
            return t("down", lang)
        loop = asyncio.get_running_loop()
        rows = await loop.run_in_executor(self.work_pool, self._rows, matches, puuid, lang)
        if not rid:
            rid = who
        if not rows:
            return t("down", lang)
        s = summarize(rows)
        return render(s, rid, mode, lang, missing=len(ids) - len(rows))

    @staticmethod
    def _rows(matches: list, puuid: str, lang: str) -> list:
        out = []
        for m in matches:
            r = row_of(m, puuid, lang) if m else None
            if r is not None:
                out.append(r)
        return out

    async def handle(self, job: dict) -> None:
        app, token = str(job.get("app") or ""), str(job.get("token") or "")
        lang = "zh" if job.get("lang") == "zh" else "en"
        loop = asyncio.get_running_loop()
        why, wait = self.cool.check(str(job.get("user") or ""))
        if why:
            text = t(why, lang, s=wait)
            if job.get("private"):
                await loop.run_in_executor(self.work_pool, self.discord.edit, app, token, text, False)
            else:
                await loop.run_in_executor(self.work_pool, self.discord.private_note, app, token, text)
            return
        try:
            text = await asyncio.wait_for(self.compute(job), DEADLINE_S)
        except asyncio.TimeoutError:
            text = t("timeout", lang)
        except Exception:
            log.warning("/最近对战 出错", exc_info=True)
            text = t("error", lang)
        await loop.run_in_executor(self.work_pool, self.discord.edit, app, token, text, True)


# ---------------------------------------------------------------- 领任务的 WebSocket
def jobs_url(relay: str) -> str:
    r = str(relay or "").rstrip("/")
    return ("wss://" + r[len("https://"):] if r.startswith("https://") else r) + "/cloud/jobs"


async def run_jobs(recent: Recent, relay: str, secret: str, session_factory=None) -> None:
    """常驻：连上中转领任务；断线退避重连（1 → 60 秒，带抖动）。心跳：每 PING_S 秒发 ping，SILENT_S 秒没消息就重连。"""
    import aiohttp
    url, back = jobs_url(relay), 1.0
    tasks: set = set()
    while True:
        try:
            async with (session_factory or aiohttp.ClientSession)() as http:
                async with http.ws_connect(url, headers={"Authorization": "Bearer " + secret}, autoping=True) as ws:
                    log.info("/最近对战：已连上中转领任务")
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
                        if not isinstance(job, dict) or job.get("t") != "job" or not job.get("id"):
                            continue

                        async def one(j=job, sock=ws):
                            try:
                                await recent.handle(j)
                            finally:
                                try:
                                    await sock.send_str(json.dumps({"t": "done", "id": j["id"]}))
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
