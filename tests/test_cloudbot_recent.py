"""/最近对战（cloudbot/recent.py）：每局一行、汇总（不足 10 场、0 场、并列英雄、重开局）、冷却和额度推算、给自动战报让路、
各种错误的大白话、命令注册表（不提供海克斯大乱斗）。"""
import asyncio
import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from cloudbot import recent as R, register_commands as RC, riot as riot_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = json.load(open(os.path.join(ROOT, "tests", "fixtures", "match_v5_sample.json"), encoding="utf-8"))
ME = "puuid-5-3"            # 样例里的 Ahri（中路，赢）


def match(i=0, win=None, champ=None, remake=False):
    m = copy.deepcopy(FIX["match"])
    m["metadata"]["matchId"] = f"NA1_{5300000001 + i}"
    m["info"]["gameId"] = 5300000001 + i
    for p in m["info"]["participants"]:
        if p["puuid"] == ME:
            if champ:
                p["championName"] = champ
            if remake:
                p["gameEndedInEarlySurrender"] = True
    if win is not None:
        mine = next(p["teamId"] for p in m["info"]["participants"] if p["puuid"] == ME)
        for p in m["info"]["participants"]:
            p["win"] = (p["teamId"] == mine) == win
        for t in m["info"].get("teams", []):
            t["win"] = (t["teamId"] == mine) == win
    return m


def row(win=True, champ="Ahri", k=5, d=2, a=7, role="MIDDLE", total=60.0, six=None, remake=False):
    return {"win": win, "k": k, "d": d, "a": a, "champ": champ, "role": role, "total": total,
            "six": six if six is not None else ({"kda": total, "dmg": total - 10} if total is not None else {}), "remake": remake}


# ---------------------------------------------------------------- 每局一行
def test_row_of_scores_with_the_same_8_dims():
    r = R.row_of(match(), ME)
    assert r["champ"] == "Ahri" and r["role"] == "MIDDLE" and r["win"] is True
    assert r["total"] and 0 < r["total"] <= 100
    assert set(r["six"]) <= set(R.DIM_ORDER) and len(r["six"]) >= 6


def test_row_of_not_in_game_and_scoring_failure(monkeypatch):
    assert R.row_of(match(), "someone-else") is None
    monkeypatch.setattr(R.adapter, "build_report", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    r = R.row_of(match(), ME)
    assert r["total"] is None and r["k"] >= 0 and r["champ"] == "Ahri"


# ---------------------------------------------------------------- 汇总
def test_summary_under_ten_games_and_ties():
    rows = [row(champ="Ahri"), row(win=False, champ="Zed", total=40.0), row(champ="Zed"), row(champ="Ahri", win=False, total=None),
            row(champ="Lux", role="UTILITY")]
    s = R.summarize(rows)
    assert s["n"] == 5 and s["wins"] == 3 and s["losses"] == 2
    # Ahri 2 场 1 胜、Zed 2 场 1 胜 → 并列看最近：Ahri 在前；Lux 第三
    assert [c for c, _n, _w in s["champs"]] == ["Ahri", "Zed", "Lux"]
    assert s["roles"][0] == ("MIDDLE", 4)
    assert s["scored"] == 4 and s["total"] == pytest.approx((60 + 40 + 60 + 60) / 4)
    assert s["best"]["total"] == 60 and s["worst"]["total"] == 40
    assert s["streak"] == ["W", "L", "W", "L", "W"]
    text = R.render(s, "Sona#NA1", "rank", "zh")
    assert "Sona#NA1 · 排位 · 最近 5 场" in text and "3 胜 2 负" in text and "胜率 60%" in text
    assert "Ahri 2 场 1 胜" in text and "综合评分 " + R.score8.disp_text(55) in text and "（4 场的平均）" in text and "中路 4" in text


def test_summary_tie_prefers_more_wins():
    s = R.summarize([row(champ="Zed", win=False), row(champ="Ahri"), row(champ="Zed", win=False), row(champ="Ahri")])
    assert s["champs"][0][0] == "Ahri"


def test_summary_remakes_and_no_scores():
    s = R.summarize([row(remake=True), row(total=None), row(win=False, total=None)])
    assert s["n"] == 2 and s["remakes"] == 1 and s["streak"][0] == "R" and s["total"] is None and s["best"] is None
    text = R.render(s, "X#1", "aram", "en")
    assert "last 3 games" in text and "1W 1L" in text and "Overall" not in text


def test_aram_has_no_roles_line():
    s = R.summarize([row(role="")] * 3)
    assert s["roles"] == [] and "分路" not in R.render(s, "X#1", "aram", "zh")


def test_render_notes_missing_games():
    assert "2 场拿不到详情" in R.render(R.summarize([row()]), "X#1", "rank", "zh", missing=2)


# ---------------------------------------------------------------- 冷却 / 额度
def test_budget_follows_riot_rate():
    assert R.jobs_per_window(riot_mod.PERSONAL_LIMITS) == (4, 120.0)          # 100 / 2 分钟 → 一半 50 → 4 次 × 12
    assert R.reserve_of(riot_mod.PERSONAL_LIMITS) == 10                        # 每秒 20 次里留 10
    prod = riot_mod.parse_limits("500:10,30000:600")
    assert R.jobs_per_window(prod) == (1250, 600.0)
    # 最坏情况：/最近对战 一个窗口里最多用最长窗口额度的一半
    n, s = max(riot_mod.PERSONAL_LIMITS, key=lambda x: x[1])
    assert R.jobs_per_window(riot_mod.PERSONAL_LIMITS)[0] * R.PER_JOB <= n // 2


def test_cooldown_per_user_and_global():
    now = [0.0]
    c = R.Cooldown(riot_mod.PERSONAL_LIMITS, clock=lambda: now[0])
    assert c.check("u1") == ("", 0)
    why, wait = c.check("u1")
    assert why == "cool_user" and 59 <= wait <= 61
    for u in ("u2", "u3", "u4"):
        assert c.check(u) == ("", 0)
    why, wait = c.check("u5")
    assert why == "cool_all" and 119 <= wait <= 121
    now[0] = 121.0
    assert c.check("u5") == ("", 0) and c.check("u1") == ("", 0)


def test_limiter_headroom():
    now = [0.0]
    lim = riot_mod.RateLimiter(((3, 1.0), (5, 10.0)), clock=lambda: now[0], sleep=lambda s: None)
    assert lim.headroom() == 3
    lim.acquire(); lim.acquire()
    assert lim.headroom() == 1
    now[0] = 2.0
    assert lim.headroom() == 3                     # 秒窗口过了；10 秒窗口还剩 3
    lim.pause(5)
    assert lim.headroom() == 0


# ---------------------------------------------------------------- 整条流程（假 Riot + 假 Discord）
class FakeLimiter:
    def __init__(self, room=100):
        self.room = room
        self.limits = riot_mod.PERSONAL_LIMITS

    def headroom(self):
        return self.room


class FakeRiot:
    def __init__(self, ids=None, matches=None, accounts=None, auth=False, down=False, forbid=()):
        self.limiter = FakeLimiter()
        self.ids = ids if ids is not None else []
        self.matches = matches or {}
        self.accounts = accounts or {}
        self.auth, self.down, self.forbid = auth, down, set(forbid)
        self.calls = []

    def _chk(self):
        if self.auth:
            raise riot_mod.RiotAuthError("x: HTTP 401")
        if self.down:
            raise riot_mod.RiotUnavailable("x")

    def account(self, name, tag):
        self.calls.append(("account", name, tag)); self._chk()
        return self.accounts.get(f"{name}#{tag}".lower())

    def lol_region(self, puuid):
        self.calls.append(("region", puuid))
        return "na1"

    def match_ids(self, puuid, platform, count=10, queue=None, type_=""):
        self.calls.append(("ids", puuid, platform, count, queue, type_)); self._chk()
        return list(self.ids)

    def match(self, mid, platform):
        self.calls.append(("match", mid))
        if mid in self.forbid:
            raise riot_mod.RiotAuthError("match: HTTP 403")
        return copy.deepcopy(self.matches.get(mid))


class FakeDiscord:
    def __init__(self):
        self.edits, self.notes = [], []

    def edit(self, app, token, text, v2=True):
        self.edits.append((app, token, text, v2)); return True

    def private_note(self, app, token, text):
        self.notes.append((app, token, text)); return True


def svc(riot):
    pool = ThreadPoolExecutor(max_workers=1)
    return R.Recent(riot, pool, pool, riot_mod.PERSONAL_LIMITS, discord=FakeDiscord())


def job(**kw):
    j = {"t": "job", "id": "a" * 16, "app": "500000000000000001", "token": "tok", "lang": "zh", "guild": "1" * 18, "user": "7" * 18,
         "mode": "rank", "target": {"puuid": ME, "region": "na1", "riot_id": "Ahri#NA1"}, "private": False}
    j.update(kw)
    return j


def run(coro):
    return asyncio.run(coro)


def test_full_lookup_member():
    ms = {f"NA1_{5300000001 + i}": match(i, win=(i % 3 != 0)) for i in range(10)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot)
    run(s.handle(job()))
    (app, tok, text, v2), = s.discord.edits
    assert tok == "tok" and v2 and "Ahri#NA1 · 排位 · 最近 10 场" in text and "6 胜 4 负" in text and "综合评分" in text
    assert ("ids", ME, "na1", 10, None, "ranked") in riot.calls and not any(c[0] == "account" for c in riot.calls)
    # 同一局 5 分钟内再查：不再打 Riot
    before = len([c for c in riot.calls if c[0] == "match"])
    run(s.compute(job()))
    assert len([c for c in riot.calls if c[0] == "match"]) == before


def test_aram_uses_queue_450_and_riot_id_resolves():
    riot = FakeRiot(ids=["NA1_5300000001"], matches={"NA1_5300000001": match()},
                    accounts={"ahri#na1": {"puuid": ME, "gameName": "Ahri", "tagLine": "NA1"}})
    text = run(svc(riot).compute(job(mode="aram", target={"riot_id": "ahri#na1"})))
    assert ("ids", ME, "na1", 10, 450, "") in riot.calls and "Ahri#NA1 · 大乱斗 · 最近 1 场" in text


def test_errors_in_plain_words():
    assert "找不到 Nope#1" in run(svc(FakeRiot()).compute(job(target={"riot_id": "Nope#1"})))
    assert "最近没有排位对局" in run(svc(FakeRiot(ids=[])).compute(job()))
    assert run(svc(FakeRiot(auth=True)).compute(job())) == R.t("auth", "zh")
    assert "24" not in R.t("auth", "zh")                                       # 长期个人密钥：通用文案，不说 24 小时
    assert run(svc(FakeRiot(down=True)).compute(job(lang="en"))) == R.t("down", "en")
    assert run(svc(FakeRiot()).compute(job(mode="mayhem"))) == R.t("error", "zh")


def test_forbidden_match_is_skipped():
    ms = {"NA1_5300000001": match(0), "NA1_5300000002": match(1)}
    riot = FakeRiot(ids=list(ms), matches=ms, forbid={"NA1_5300000002"})
    text = run(svc(riot).compute(job()))
    assert "最近 1 场" in text and "1 场拿不到详情" in text


def test_yields_to_auto_reports_when_budget_is_low():
    ms = {"NA1_5300000001": match()}
    riot = FakeRiot(ids=list(ms), matches=ms)
    riot.limiter.room = R.reserve_of(riot_mod.PERSONAL_LIMITS) - 1
    assert run(svc(riot).compute(job())) == R.t("busy", "zh") and riot.calls == []


def test_cooldown_reply_goes_only_to_the_user():
    ms = {"NA1_5300000001": match()}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.handle(job()))
    run(s.handle(job()))                                   # 60 秒内第二次：公开的 → 删掉思考中，仅自己可见一句
    assert len(s.discord.edits) == 1 and len(s.discord.notes) == 1 and "60 秒" in s.discord.notes[0][2]
    run(s.handle(job(private=True)))                       # 仅自己可见的 → 直接改写
    assert "60 秒" in s.discord.edits[-1][2] and s.discord.edits[-1][3] is False


def test_deadline(monkeypatch):
    monkeypatch.setattr(R, "DEADLINE_S", 0.05)
    s = svc(FakeRiot())

    async def slow(_job):
        await asyncio.sleep(1)
    s.compute = slow
    run(s.handle(job()))
    assert s.discord.edits[-1][2] == R.t("timeout", "zh")


def test_jobs_url():
    assert R.jobs_url("https://relay.example.workers.dev/") == "wss://relay.example.workers.dev/cloud/jobs"


# ---------------------------------------------------------------- 命令注册表
def test_register_recent_commands():
    cmds = {c["name"]: c for c in RC.commands()}
    for name in ("recent", "最近对战"):
        c = cmds[name]
        opts = {o["name"]: o for o in c["options"]}
        assert set(opts) == {"mode", "player", "riot_id", "public"} and opts["mode"]["required"]
        assert [x["value"] for x in opts["mode"]["choices"]] == list(R.MODES) == ["rank", "aram"]   # 没有海克斯大乱斗
        assert opts["player"]["type"] == 6 and opts["public"]["type"] == 5 and c["contexts"] == [0]
        assert all(len(o["description"]) <= 100 for o in c["options"]) and len(c["description"]) <= 100


# ---------------------------------------------------------------- 端到端：真 WebSocket（本机 aiohttp 服务器扮中转）
def test_run_jobs_end_to_end_over_websocket():
    from aiohttp import web

    got = {"auth": None, "done": None}

    async def main():
        done = asyncio.Event()

        async def ws_handler(request):
            got["auth"] = request.headers.get("Authorization")
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            await ws.send_str(json.dumps({"t": "junk"}))
            await ws.send_str(json.dumps(job()))
            async for msg in ws:
                d = json.loads(msg.data)
                if d.get("t") == "done":
                    got["done"] = d["id"]
                    done.set()
                    break
            return ws

        app = web.Application()
        app.router.add_get("/cloud/jobs", ws_handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        ms = {"NA1_5300000001": match()}
        s = svc(FakeRiot(ids=list(ms), matches=ms))
        task = asyncio.ensure_future(R.run_jobs(s, f"http://127.0.0.1:{port}", "sek"))
        try:
            await asyncio.wait_for(done.wait(), 10)
        finally:
            task.cancel()
            await runner.cleanup()
        return s

    s = asyncio.run(main())
    assert got["auth"] == "Bearer sek" and got["done"] == "a" * 16
    assert "Ahri#NA1" in s.discord.edits[0][2]


def test_scores_use_the_report_display_scale():
    s = R.summarize([row(total=60.0, six={"kda": 60.0, "dmg": 40.0}), row(total=20.0, six={"kda": 20.0, "dmg": 80.0})])
    text = R.render(s, "X#1", "rank", "zh")
    assert "综合评分 " + R.score8.disp_text(40.0) in text                   # 战报的 3.0–16.0，不是内部 0–100
    assert "KDA " + R.score8.disp_text(40.0) in text and "输出 " + R.score8.disp_text(60.0) in text
    assert "（" + R.score8.disp_text(60.0) + "）" in text and " 40" not in text
    assert R.DIM_NAMES is R.score8.NAMES


def test_streak_reads_oldest_to_newest():
    # rows 是新的在前：最新一局赢、之前三局输 → 显示「🟥🟥🟥🟩 最新」（最右是最新）
    s = R.summarize([row(win=True), row(win=False), row(win=False), row(win=False)])
    assert "🟥🟥🟥🟩 最新" in R.render(s, "X#1", "rank", "zh")
    assert "older 🟥🟥🟥🟩 latest" in R.render(s, "X#1", "rank", "en")
