"""评分校准用的 Riot 对局抽样：League-V4 按段位抽玩家 → Match-V5 对局 + 时间线 → **去名**的 jsonl.gz。

只在 GitHub Actions 里跑（.github/workflows/calib-fetch.yml，手动触发），密钥只从环境变量 RIOT_API_KEY 读。
Seamstress 是公开仓库，**日志只打印计数和进度**：不打印密钥、玩家名、puuid、对局 id。
输出只留段位、位置、英雄和数值（`anonymize` 白名单；tests/test_riot_calib.py 扫描输出的每一个键）。

    RIOT_API_KEY=… python3 tools/riot_calib_fetch.py --out calib.jsonl.gz [--per-tier 60] [--platform na1]

开发密钥限速 20 次 / 秒、100 次 / 2 分钟：这里固定每 1.25 秒最多一次（0.8 次 / 秒），遇到 429 按 Retry-After 等。
开发密钥 24 小时过期：开头先打一次 status 接口，401 / 403 → 报「key 过期或无效」并退出 3。
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import sys
import time

TIERS = ("IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND")
APEX = ("MASTER", "GRANDMASTER", "CHALLENGER")
REGIONAL = {"na1": "americas", "br1": "americas", "la1": "americas", "la2": "americas", "euw1": "europe", "eun1": "europe",
            "tr1": "europe", "kr": "asia", "jp1": "asia", "oc1": "sea"}
QUEUE = 420                                    # 单排
SPACING = 1.25
MIN_LEN = 15 * 60                              # 15 分钟以下（投降 / 重开）不要

# ---------------------------------------------------------------- 去名（白名单）
DROP_KEYS = frozenset({"puuid", "summonerId", "summonerName", "riotIdGameName", "riotIdName", "riotIdTagline", "riotIdTagLine",
                       "profileIcon", "summonerLevel", "matchId", "gameId", "platformId", "gameName", "tournamentCode",
                       "gameCreation", "gameStartTimestamp", "gameEndTimestamp", "endOfGameResult", "perks", "missions"})
PART_STR = frozenset({"teamPosition", "individualPosition", "championName", "lane", "role"})
INFO_KEEP = frozenset({"gameDuration", "gameMode", "gameType", "gameVersion", "mapId", "queueId"})
EVENT_STR = frozenset({"type", "monsterType", "monsterSubType", "buildingType", "laneType", "towerType", "wardType",
                       "killType", "levelUpType", "transformType"})


def _num(v) -> bool:
    return isinstance(v, (int, float, bool))


def _clean(d: dict, keep_str: frozenset) -> dict:
    out = {}
    for k, v in d.items():
        if k in DROP_KEYS:
            continue
        if _num(v):
            out[k] = v
        elif isinstance(v, str) and k in keep_str:
            out[k] = v
        elif isinstance(v, dict) and k in ("position",):
            out[k] = {kk: vv for kk, vv in v.items() if _num(vv)}
        elif isinstance(v, list) and k in ("assistingParticipantIds",):
            out[k] = [x for x in v if _num(x)]
    return out


def anonymize(match: dict, timeline: dict | None, tier: str) -> dict:
    """MatchDto + TimelineDto → 去名的一行：{"tier", "match": {"info": …}, "timeline": {"info": {"frames": …}} | None}。
    参与者只留数值、位置、英雄名；challenges 只留数值；时间线只留帧数值和事件的数值 / 类型字段。"""
    info = (match or {}).get("info") or {}
    parts = []
    for p in info.get("participants") or []:
        if not isinstance(p, dict):
            continue
        q = _clean(p, PART_STR)
        ch = p.get("challenges")
        if isinstance(ch, dict):
            q["challenges"] = {k: v for k, v in ch.items() if _num(v) and k not in DROP_KEYS}
        parts.append(q)
    teams = []
    for t in info.get("teams") or []:
        if isinstance(t, dict):
            tt = {k: v for k, v in t.items() if _num(v)}
            obj = t.get("objectives")
            if isinstance(obj, dict):
                tt["objectives"] = {k: {kk: vv for kk, vv in (v or {}).items() if _num(vv)} for k, v in obj.items() if isinstance(v, dict)}
            teams.append(tt)
    out = {"tier": tier, "match": {"info": {**{k: info[k] for k in INFO_KEEP if k in info}, "participants": parts, "teams": teams}},
           "timeline": None}
    tinfo = (timeline or {}).get("info") or {}
    if tinfo.get("frames"):
        frames = []
        for f in tinfo["frames"]:
            pf = {}
            for pid, v in (f.get("participantFrames") or {}).items():
                if isinstance(v, dict):
                    w = _clean(v, frozenset())
                    for sub in ("championStats", "damageStats", "position"):
                        if isinstance(v.get(sub), dict):
                            w[sub] = {k: x for k, x in v[sub].items() if _num(x)}
                    pf[str(pid)] = w
            ev = [_clean(e, EVENT_STR) for e in f.get("events") or [] if isinstance(e, dict)]
            frames.append({"timestamp": f.get("timestamp"), "participantFrames": pf, "events": ev})
        out["timeline"] = {"info": {"frameInterval": tinfo.get("frameInterval"), "frames": frames}}
    return out


def restore(row: dict) -> tuple[dict, dict | None]:
    """去名的一行 → 能交给 cloudbot.adapter.build_report 的 (match, timeline)：补上假的 puuid / 名字 / 对局 id（只在本机内存里）。"""
    match = json.loads(json.dumps(row["match"]))
    info = match["info"]
    info.setdefault("gameId", 0)
    for i, p in enumerate(info["participants"]):
        p["puuid"] = f"anon-{i + 1}"
        p["riotIdGameName"] = f"P{i + 1}"
        p["riotIdTagline"] = "CAL"
        p.setdefault("participantId", i + 1)
    tl = row.get("timeline")
    if tl:
        tl = json.loads(json.dumps(tl))
        tl["info"]["participants"] = [{"participantId": i + 1, "puuid": f"anon-{i + 1}"} for i in range(len(info["participants"]))]
    return match, tl


FORBIDDEN = DROP_KEYS
ID_LIKE = __import__("re").compile(r"^[A-Za-z0-9_-]{30,}$|^[A-Z]{2,4}\d?_\d{6,}$")


def scan(obj, path="") -> list:
    """输出里不该有的东西：DROP_KEYS 里的键、像 puuid / 对局 id 的字符串、白名单外的字符串键。返回问题列表（空 = 干净）。"""
    bad = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN:
                bad.append(f"{path}.{k}")
            if isinstance(v, str) and k not in PART_STR | EVENT_STR | {"tier", "gameMode", "gameType", "gameVersion"}:
                bad.append(f"{path}.{k}=str")
            bad += scan(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            bad += scan(v, f"{path}[{i}]")
    elif isinstance(obj, str) and ID_LIKE.match(obj):
        bad.append(f"{path}=id-like")
    return bad


def scan_files(paths: list) -> int:
    n = 0
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                n += 1
                bad = scan(json.loads(line))
                if bad:
                    print(f"第 {n} 行有不该出现的字段（{len(bad)} 处，例如 {bad[0].split('=')[0]}）。停止，不推送。")
                    return 6
    print(f"检查通过：{n} 行，没有名字 / puuid / 对局 id")
    return 0


# ---------------------------------------------------------------- 抓取
class _Fail:
    status_code = 599
    headers: dict = {}

    def json(self):
        return None


def _json(r, default):
    """响应体解析失败（截断 / 不是 JSON）→ default，不抛（异常文字可能带 URL）。"""
    try:
        v = r.json()
    except Exception:
        return default
    return default if v is None else v


class Riot:
    def __init__(self, key: str, platform: str, get=None, sleep=time.sleep, clock=time.monotonic):
        import requests
        self.key, self.platform, self.regional = key, platform, REGIONAL.get(platform, "americas")
        self._get = get or (lambda url: requests.get(url, headers={"X-Riot-Token": key}, timeout=20))
        self.sleep, self.clock = sleep, clock
        self.last = -1e9
        self.calls = 0

    def get(self, host: str, path: str):
        for _ in range(5):
            w = SPACING - (self.clock() - self.last)
            if w > 0:
                self.sleep(w)
            self.last = self.clock()
            self.calls += 1
            try:
                r = self._get(f"https://{host}.api.riotgames.com{path}")
            except Exception as e:                       # 超时 / 连接错误：异常里带 URL（puuid / 对局 id）→ 只打类型名
                print(f"请求出错（{type(e).__name__}），稍后重试", flush=True)
                self.sleep(5)
                r = None
                continue
            if r.status_code == 429:
                self.sleep(float(r.headers.get("Retry-After") or 10))
                continue
            if r.status_code in (500, 502, 503, 504):
                self.sleep(5)
                continue
            return r
        return r if r is not None else _Fail()

    def plat(self, path):
        return self.get(self.platform, path)

    def reg(self, path):
        return self.get(self.regional, path)


def check_key(api: Riot) -> int:
    r = api.plat("/lol/status/v4/platform-data")
    if r.status_code in (401, 403):
        print("RIOT_API_KEY 过期或无效（status 接口 %d）。开发密钥 24 小时过期，请到 developer.riotgames.com 重新生成后更新 secret。" % r.status_code)
        return 3
    if r.status_code != 200:
        print(f"status 接口返回 {r.status_code}，先不跑")
        return 4
    return 0


def players_of(api: Riot, tier: str, rng: random.Random) -> list:
    """这一档的一批 puuid（不打印）。"""
    if tier in APEX:
        path = {"MASTER": "masterleagues", "GRANDMASTER": "grandmasterleagues", "CHALLENGER": "challengerleagues"}[tier]
        r = api.plat(f"/lol/league/v4/{path}/by-queue/RANKED_SOLO_5x5")
        v = _json(r, {}) if r.status_code == 200 else {}
        ents = (v.get("entries") or []) if isinstance(v, dict) else []
    else:
        ents = []
        for div in rng.sample(("I", "II", "III", "IV"), 2):
            r = api.plat(f"/lol/league/v4/entries/RANKED_SOLO_5x5/{tier}/{div}?page={rng.randint(1, 3)}")
            if r.status_code == 200:
                v = _json(r, [])
                ents += v if isinstance(v, list) else []
    ids = [e.get("puuid") for e in ents if isinstance(e, dict) and e.get("puuid")]
    rng.shuffle(ids)
    return ids


def fetch(api: Riot, per_tier: dict, out_path: str, seed: int = 20261227) -> dict:
    rng = random.Random(seed)
    got = {t: 0 for t in per_tier}
    seen = set()
    with gzip.open(out_path, "wt", encoding="utf-8") as out:
        for tier, want in per_tier.items():
            for puuid in players_of(api, tier, rng):
                if got[tier] >= want:
                    break
                r = api.reg(f"/lol/match/v5/matches/by-puuid/{puuid}/ids?queue={QUEUE}&count=5")
                if r.status_code != 200:
                    continue
                v = _json(r, [])
                ids = [m for m in (v if isinstance(v, list) else []) if isinstance(m, str) and m not in seen]
                if not ids:
                    continue
                mid = ids[0]
                seen.add(mid)
                rm = api.reg(f"/lol/match/v5/matches/{mid}")
                if rm.status_code != 200:
                    continue
                match = _json(rm, {})
                if not isinstance(match, dict):
                    continue
                info = match.get("info") or {}
                if int(info.get("queueId") or 0) != QUEUE or float(info.get("gameDuration") or 0) < MIN_LEN \
                        or len(info.get("participants") or []) != 10:
                    continue
                rt = api.reg(f"/lol/match/v5/matches/{mid}/timeline")
                tl = _json(rt, None) if rt.status_code == 200 else None
                tl = tl if isinstance(tl, dict) else None
                out.write(json.dumps(anonymize(match, tl, tier), ensure_ascii=False, separators=(",", ":")) + "\n")
                got[tier] += 1
            print(f"{tier}: {got[tier]} 局（累计请求 {api.calls} 次）", flush=True)
    return got


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--scan"]:
        return scan_files(argv[1:])
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--per-tier", type=int, default=60)
    ap.add_argument("--apex", type=int, default=30, help="大师 / 宗师 / 王者每档局数")
    ap.add_argument("--platform", default="na1")
    a = ap.parse_args(argv)
    key = os.environ.get("RIOT_API_KEY", "").strip()
    if not key:
        print("没有 RIOT_API_KEY（secret 没配，或名字不对）。停止。")
        return 2
    api = Riot(key, a.platform.lower())
    rc = check_key(api)
    if rc:
        return rc
    per = {t: a.per_tier for t in TIERS} | {t: a.apex for t in APEX}
    got = fetch(api, per, a.out)
    print(f"完成：共 {sum(got.values())} 局，{api.calls} 次请求", flush=True)
    return 0 if sum(got.values()) else 5


def safe_main() -> int:
    """最外层兜底：任何没想到的异常只打印类型名（traceback 会带 URL / 数据，日志是公开的）。"""
    try:
        return main()
    except SystemExit:
        raise
    except BaseException as e:                       # noqa: BLE001
        print(f"抓取中断（{type(e).__name__}）", flush=True)
        return 7


if __name__ == "__main__":
    sys.exit(safe_main())
