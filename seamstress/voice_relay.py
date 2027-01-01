"""海克斯大乱斗这类"Riot 不给对局详情"的模式：语音播报的结构化素材（George 2026-12-19，方案甲）。

云端机器人平时靠 match-v5 的对局详情生成战报再念；海克斯大乱斗（队列 2400）的详情 Riot 回 403，云端什么都念不出来。
这时由客户端（官方机器人模式）在发战报时顺带一小包**结构化**的结果交给中转（`voice_report`，随 `/discord/post` 一起，
同一鉴权、同一限流），云端在对局结束后去中转取（`/cloud/voice_report`，读一次即删，15 分钟过期），用经典版台词念出来。

包里只有编号，没有任何自由文本（名字、英雄、台词都不在里面）：
    {"v": 1, "w": 0 | 1, "tc": 全队一句话的 id,
     "p": [{"u": puuid, "r": 队内名次 1–n, "m": 0 | 1（MVP）, "b": "top" | "bottom" | "", "t": 短评触发词,
            "c": 短评句子 id, "h": 播报称号 id}, …]}
- 名字和英雄只用云端自己在开局时从 spectator 记下的参赛名单（`rebuild` 的 roster），名单外的 puuid 整份不念；
- 句子 id / 称号 id 在云端按同一份句子池、称号表还原成文字；认不出的 id（版本不同）只少念那一句；
- 念哪种语言按云端自己的设置（和平时一样），包里不带语言；
- 名次、人数、MVP 做合理性检查，不通过整份不念（`rebuild` 返回原因）。
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

VERSION = 1
VERSION2 = 2                          # 第 2 版（2026-12-20 快速播报）：第 1 版 + 每人击杀 / 死亡 / 助攻和八维分数（云端能跑 AI 版）
MAX_BYTES = 2048                      # 和中转的 VR_MAX 一致（两版一样）
KDA_MAX = 99                          # 击杀 / 死亡 / 助攻：0–99 的整数
SCORE_MAX = 100                       # 八维分数：0–100 的整数（score8 的 six）
PROFILES = ("sr", "aram", "generic")  # 第 2 版带的评分档案（斗魂不走这一路）
MAX_PLAYERS = 5                       # 我们这一队最多 5 人
# 客户端给除斗魂外的所有队列带包（George 2026-12-20「打完很久才播」）：海克斯大乱斗这类 Riot 不给详情的模式靠它才能念；
# 其他模式云端先用它念（结算后十几秒），不用再等 match-v5 的 1–3 分钟。斗魂按小队名次另算，不走这一路
SKIP_QUEUES = frozenset({1700, 1710, 1750})
PUUID_RE = re.compile(r"[A-Za-z0-9_-]{40,100}\Z")      # 和中转的正则一样整串匹配（re.match + \Z：不放过结尾换行）
ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,48}\Z")
TRIG_RE = re.compile(r"[a-z_]{1,32}\Z")
BANDS = ("top", "bottom", "")


RID_PREFIX = "rid-"                   # "u" 的第二种写法：rid- + Riot ID 的 sha256 前 40 位十六进制（44 字符，中转的正则照样认）


def rid_key(name, tag) -> str:
    """Riot ID（名字 + tag）→ 素材里用来对人的键；名字或 tag 缺一个 → ""。
    2026-12-28：本机客户端结算数据里的 puuid 是 36 位 UUID，云端 spectator 名单里是 Riot 接口按密钥加密的 78 位串，两边永远对不上
    （以前素材整包作废、没有日志）。Riot ID 两边一样：按它对人，只传哈希，包里仍然没有名字。
    规整：NFKC（全角字母 / 数字和半角算同一个）+ casefold（大小写不分，和 Riot 一样）+ 去掉所有空白；tag 也算进去（同名不同 tag 是两个人）。"""
    def norm(x) -> str:
        return "".join(unicodedata.normalize("NFKC", str(x or "")).casefold().split())
    n, t = norm(name), norm(tag).lstrip("#")
    if not n or not t:
        return ""
    return RID_PREFIX + hashlib.sha256(f"{n}#{t}".encode("utf-8")).hexdigest()[:40]


def rid_of_riot_id(riot_id) -> str:
    """"名字#tag"（spectator 的 riotId）→ rid_key；没有 # → ""。"""
    s = str(riot_id or "")
    if "#" not in s:
        return ""
    name, tag = s.rsplit("#", 1)
    return rid_key(name, tag)


def player_uid(p) -> str:
    """客户端一行玩家 → 素材里的 "u"：有名字和 tag 用 rid_key；没有 tag 时退回 puuid（要合规）；都没有 → ""。"""
    r = rid_key(getattr(p, "name", ""), getattr(p, "tag", ""))
    if r:
        return r
    u = str(getattr(p, "puuid", "") or "")
    return u if PUUID_RE.match(u) else ""


def _id(v) -> str:
    s = str(v or "")
    return s if ID_RE.match(s) else ""


# ---------------------------------------------------------------- 客户端：打包
def pack2(rep, base: dict | None = None) -> dict | None:
    """第 2 版：第 1 版的包 + "pf"（评分档案）+ 每人 "k" / "d" / "a"（击杀 / 死亡 / 助攻）和 "s"（{维度名: 分数}，维度名单
    = 这个档案的维度，一个不多一个不少）。仍然没有任何自由文本。打不出来 / 超过 MAX_BYTES → None（第 1 版照发）。"""
    from . import score8
    try:
        base = base if base is not None else pack(rep)
        pf = str((getattr(rep, "score8", None) or {}).get("profile") or "")
        if not base or pf not in PROFILES:
            return None
        dims = score8.PROFILES[pf].dims
        by = {player_uid(p): p for p in rep.players}
        ps = []
        for q in base["p"]:
            p = by.get(q["u"])
            six = getattr(p, "six", None) or {}
            if p is None or any(k not in six for k in dims):
                return None
            num = {"k": int(getattr(p, "kills", 0) or 0), "d": int(getattr(p, "deaths", 0) or 0), "a": int(getattr(p, "assists", 0) or 0),
                   "s": {k: max(0, min(SCORE_MAX, int(round(float(six[k] or 0))))) for k in dims}}
            num.update({x: min(KDA_MAX, max(0, num[x])) for x in ("k", "d", "a")})
            ps.append(dict(q, **num))
        d = dict(base, v=VERSION2, pf=pf, p=ps)
        return d if parse(d) == d else None
    except Exception:
        return None


def has_numbers(vr) -> bool:
    """规整后的包是不是第 2 版（带数字：云端可以走 AI 版）。"""
    return isinstance(vr, dict) and vr.get("v") == VERSION2


def pack(rep, why: list | None = None) -> dict | None:
    """一局 → 结构化包；这一局不需要（斗魂 / 没评分 / 重开 / 示例）或打不出来 → None。
    why（可选）：没打出来时往里放一个原因码（日志用，2026-12-28：以前全部静默）：sample / arena / <eligible 的原因> / team / no_mvp /
    no_id / invalid / error。"""
    from . import broadcast, commentary as C, postgame as P, voice_script as V
    def no(code):
        if why is not None:
            why.append(code)
        return None
    try:
        if rep is None or getattr(rep, "sample", False):
            return no("sample")
        if int(getattr(rep, "queue_id", 0) or 0) in SKIP_QUEUES:
            return no("arena")
        e = V.eligible(rep)
        if e:
            return no(str(e))
        cs = V.cast(rep)
        team = [p for p in P.squad(rep) if not getattr(p, "afk", False) and not getattr(p, "bot", False)]
        if not team or len(team) > MAX_PLAYERS:
            return no("team")
        if cs["mvp"] is None:
            return no("no_mvp")
        cm = getattr(rep, "comments", None) or {}
        ids = cm.get("ids") or {}
        meta = cm.get("meta") or {}
        out = []
        for p in team:
            u = player_uid(p)
            if not u:
                if p is cs["mvp"]:
                    return no("no_id")           # MVP 既没有 Riot ID 也没有 puuid：云端对不上，整份不发
                continue                         # 别人缺 tag：只少这一个（2026-12-28），名次往前补
            i = len(out)
            m = meta.get(p.key) or {}
            band = str(m.get("band") or "")
            trig = str(m.get("trigger") or "")
            bt = str(getattr(p, "btitle", "") or "")
            out.append({"u": u, "r": i + 1, "m": 1 if p is cs["mvp"] else 0,
                        "b": band if band in BANDS else "", "t": trig if TRIG_RE.match(trig) else "",
                        "c": _id(C.voice_line_id(rep, p) if cm.get("alias") else ids.get(p.key)), "h": bt if ID_RE.match(bt) and broadcast.lookup(bt) is not None else ""})
        tc = getattr(rep, "team_comment", None) or {}
        d = {"v": VERSION, "w": 1 if rep.win else 0,
             "tc": _id(tc.get("id")) if not rep.win else "", "p": out}
        return d if parse(d) == d else no("invalid")     # 和中转同一套规则：中转会整包丢掉的，这里就不带
    except Exception:
        return no("error")


# ---------------------------------------------------------------- 云端：校验
def parse(d) -> dict | None:
    """中转给回来的包 → 规整后的包；格式不对 → None（和中转的 voiceReportOf 同一套规则；中转已经校验过，这里再查一遍）。"""
    if not isinstance(d, dict) or d.get("v") not in (VERSION, VERSION2) or type(d.get("w")) is not int or d.get("w") not in (0, 1):
        return None
    v2 = d["v"] == VERSION2
    pf = d.get("pf")
    if v2 and pf not in PROFILES:
        return None
    try:
        if len(json.dumps(d, separators=(",", ":"))) > MAX_BYTES:
            return None
    except (TypeError, ValueError):
        return None
    ps = d.get("p")
    if not isinstance(ps, list) or not 1 <= len(ps) <= MAX_PLAYERS:
        return None
    tc = d.get("tc", "")
    if tc not in ("", None) and not (isinstance(tc, str) and ID_RE.match(tc)):
        return None
    out = []
    for p in ps:
        if not isinstance(p, dict):
            return None
        u, r, m = p.get("u"), p.get("r"), p.get("m", 0)
        b, t, c, h = p.get("b", ""), p.get("t", ""), p.get("c", ""), p.get("h", "")
        if not (isinstance(u, str) and PUUID_RE.match(u)):
            return None
        if type(r) is not int or not 1 <= r <= len(ps) or m not in (0, 1) or type(m) is not int:
            return None
        if b not in BANDS or not isinstance(t, str) or (t and not TRIG_RE.match(t)):
            return None
        if not all(isinstance(x, str) and (x == "" or ID_RE.match(x)) for x in (c, h)):
            return None
        row = {"u": u, "r": r, "m": m, "b": b, "t": t, "c": c, "h": h}
        if v2:
            nums = _numbers(p, pf)
            if nums is None:
                return None
            row.update(nums)
        out.append(row)
    if len({p["u"] for p in out}) != len(out) or sorted(p["r"] for p in out) != list(range(1, len(out) + 1)):
        return None
    if sum(p["m"] for p in out) > 1:
        return None
    n = len(out)
    mvp = next((p for p in out if p["m"]), None)
    if mvp is not None and n >= 2 and mvp["r"] > max(1, n - 2):
        return None                          # MVP 排在最后两名：会同时被夸和被点名垫底
    res = {"v": d["v"], "w": d["w"], "tc": tc or "", "p": sorted(out, key=lambda p: p["r"])}
    if v2:
        res = {"v": d["v"], "w": d["w"], "tc": tc or "", "pf": pf, "p": res["p"]}
    return res


def _numbers(p: dict, pf: str) -> dict | None:
    """第 2 版每人的数字：k / d / a 是 0–KDA_MAX 的整数；s 的维度名正好是这个档案的维度（多了少了都不合规），分数 0–SCORE_MAX 的整数。"""
    from . import score8
    k, dd, a, sc = p.get("k"), p.get("d"), p.get("a"), p.get("s")
    if not all(type(x) is int and 0 <= x <= KDA_MAX for x in (k, dd, a)):
        return None
    dims = score8.PROFILES[pf].dims
    if not isinstance(sc, dict) or set(sc) != set(dims):
        return None
    if not all(type(sc[x]) is int and 0 <= sc[x] <= SCORE_MAX for x in dims):
        return None
    return {"k": k, "d": dd, "a": a, "s": {x: sc[x] for x in dims}}


# ---------------------------------------------------------------- 云端：还原成能念的 Report
def _comment(cid: str) -> dict | None:
    from . import commentary as C
    if not cid:
        return None
    return next((ln for ln in list(C.load_pool()) + list(C.FALLBACK) if ln["id"] == cid), None)


def _team_line(tid: str) -> dict | None:
    from . import roast
    if not tid:
        return None
    return next((ln for ln in roast.load_team() if ln["id"] == tid), None)


def _champ(cid: int) -> str:
    """英雄 id → 英文名（随包的 champ_classes.json：OP.GG 写法 TWISTED_FATE → "Twisted Fate"）；不认识 → ""。"""
    from . import adjust
    try:
        row = adjust.classes().get(int(cid or 0))
    except Exception:
        row = None
    name = str((row or ("",))[0] or "")
    return " ".join(w.capitalize() for w in name.split("_")) if name else ""


MVP_DROPPED = "mvp_dropped"     # match_roster：不是失败，只是 MVP 对不上被丢了（rebuild 记 no_mvp）


def match_roster(ps: list, roster: dict) -> tuple:
    """素材里的人 → 云端名单里的 puuid。→ (换成名单 puuid 的人, "") / ([], 原因)。
    "u" 先按 puuid 原样找（老客户端 / 测试），找不到再按 rid_key 对名单里的 "名字#tag"；名单里规整后撞成同一个 Riot ID 的两个人都不认。
    对不上的人（改了名、名单里没有）只丢那一个，后面的人名次往前补；一个都对不上、两个人对上同一个 → not_in_roster；
    MVP 对不上（而且只有他对不上、剩下至少 2 人）→ 也只丢他，原因返回 MVP_DROPPED（rebuild 记 no_mvp，念不点 MVP 的经典版，
    PM 复核 1：退路，不整局不念）；
    丢人以后 MVP 落进最后两名 → mvp_rank。"""
    by_rid, dup = {}, set()
    for puuid, info in roster.items():
        r = rid_of_riot_id((info or {}).get("name"))
        if not r:
            continue
        if r in by_rid:
            dup.add(r)
        by_rid[r] = puuid
    for r in dup:
        by_rid.pop(r, None)
    out, seen, miss, mvp_miss = [], set(), 0, False
    for p in ps:
        u = p["u"] if p["u"] in roster else by_rid.get(p["u"], "")
        if not u:
            miss += 1
            mvp_miss = mvp_miss or bool(p["m"])
            continue
        if u in seen:
            return [], "not_in_roster"
        seen.add(u)
        out.append(dict(p, u=u))
    if not out or (mvp_miss and (miss > 1 or len(out) < 2)):
        return [], "not_in_roster"                  # MVP 和别人一起对不上（更像别的对局的包）/ 丢了 MVP 只剩一个人（没什么可念）：不念
    for i, p in enumerate(out):
        p["r"] = i + 1
    n = len(out)
    mvp = next((p for p in out if p["m"]), None)
    if mvp is not None and n >= 2 and mvp["r"] > max(1, n - 2):
        return [], "mvp_rank"                # 丢人以后 MVP 落进最后两名：会被同时夸和点名垫底（和 parse 同一条规则）
    return out, (MVP_DROPPED if mvp_miss else "")


def rebuild(vr: dict, roster: dict, game_id: int, queue_id: int = 0, linked=()) -> tuple:
    """规整后的包 + 云端自己的参赛名单 → (postgame.Report | None, 原因)。原因非空 = 整份不念：
    not_in_roster（有名单外的 puuid）、mixed_teams（不是同一队）、too_many（比那一队人还多）、not_ours（这一队里没有绑定的人）。
    roster = {puuid: {"champ": 英雄 id, "name": "名字#tag", "team": teamId}}（spectator 的 participants，只在内存里）。"""
    from . import broadcast, commentary as C, postgame as P, score8
    ps, why = match_roster(vr["p"], roster)
    no_mvp = why == MVP_DROPPED                         # MVP 对不上名单：这一局不点 MVP（PM 复核 1 的退路）
    if why and not no_mvp:
        return None, why
    teams = {roster[p["u"]].get("team") for p in ps}
    if len(teams) != 1:
        return None, "mixed_teams"
    team = next(iter(teams))
    if len(ps) > sum(1 for r in roster.values() if r.get("team") == team):
        return None, "too_many"
    if linked and not set(linked) & {p["u"] for p in ps}:
        return None, "not_ours"
    win = bool(vr["w"])
    players, zh, en, meta = [], {}, {}, {}
    for p in ps:
        info = roster[p["u"]]
        cid = int(info.get("champ") or 0)
        name = str(info.get("name") or "")
        pl = P.PlayerLine(key=p["u"], name=name, champion=_champ(cid), champion_id=cid,
                          team=int(team or 0), mine=True, me=False, win=win, puuid=p["u"])
        pl.total = float(100 - p["r"])                     # squad() 按总分排：名次就是顺序（总分本身不念）
        pl.mvp = bool(p["m"])
        pl.six = {"kda": 0}
        if "s" in p:                                       # 第 2 版：击杀 / 死亡 / 助攻和八维分数（AI 版的事实用）
            pl.kills, pl.deaths, pl.assists = p["k"], p["d"], p["a"]
            pl.six = {k: int(p["s"].get(k, 0)) for k in score8.DIMS}
        h = p["h"]
        pl.btitle = h if h and broadcast.lookup(h) is not None else ""
        ln = _comment(p["c"])
        if ln is not None:
            zh[pl.key] = C.clean_comment(ln["zh"], "zh")
            en[pl.key] = C.clean_comment(ln["en"], "en")
        meta[pl.key] = {"band": p["b"], "trigger": p["t"]}
        players.append(pl)
    profile = score8.profile_of("", queue_id)
    pf = vr.get("pf")
    if pf:
        # 第 2 版：档案以软件算的为准（无限火力这类云端只看队列认不出），但不能和队列明显矛盾（大乱斗队列却说是峡谷）
        if (profile == "aram") != (pf == "aram"):
            return None, "profile"
        profile = pf
    rep = P.Report(game_id=int(game_id or 0), mode="KIWI" if int(queue_id or 0) == 2400 else ("ARAM" if profile == "aram" else ""),
                   length=0.0, win=win, players=players, queue_id=int(queue_id or 0))
    rep.score8 = {"profile": profile, "remake": False, "unrated": "", "na": []}
    if no_mvp:
        rep.score8["no_mvp"] = True
    rep.comments = {"zh": zh, "en": en, "meta": meta, "status": "ok", "by": "template"}
    tl = _team_line(vr["tc"]) if not win else None
    rep.team_comment = {"zh": tl["zh"], "en": tl["en"], "id": tl["id"]} if tl else {}
    return rep, ""
