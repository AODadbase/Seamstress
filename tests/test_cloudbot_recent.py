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
    assert R.budget_limits(riot_mod.PERSONAL_LIMITS, (50, 120.0)) == ((10, 1.0), (50, 120.0))   # 短窗口也只用一半
    # RECENT_BUDGET 设得再大 / 窗口再短，每个全局窗口也只用一半（自动战报永远有一半）
    assert R.budget_limits(riot_mod.PERSONAL_LIMITS, (50, 60.0)) == ((10, 1.0), (50, 120.0), (50, 60.0))
    assert R.Recent(FakeRiot(), None, None, riot_mod.PERSONAL_LIMITS, budget=(80, 120.0)).budget == (50, 120.0)
    now = [0.0]
    lim = riot_mod.RateLimiter(R.budget_limits(riot_mod.PERSONAL_LIMITS, (200, 120.0)), clock=lambda: now[0])
    sent = 0
    for step in range(1200):                       # 两分钟里每 0.1 秒抢一次
        now[0] = step * 0.1
        sent += lim.try_acquire() == 0
    assert sent == 50
    assert R.reserve_of(riot_mod.PERSONAL_LIMITS) == 10                        # 每秒 20 次里留 10 给自动战报
    prod = riot_mod.parse_limits("500:10,30000:600")
    assert R.budget_limits(prod, (15000, 600.0)) == ((250, 10.0), (15000, 600.0))
    s = R.Recent(FakeRiot(), None, None, riot_mod.PERSONAL_LIMITS)
    assert s.budget == (50, 120.0) and s.max_count == 30                       # 不给 budget：最长窗口的一半


def test_config_budget_and_max_from_env():
    from cloudbot import config
    c = config.load({})
    assert c.recent_budget == (50, 120.0) and c.recent_max == 30
    assert config.load({"RIOT_RATE": "500:10,30000:600"}).recent_budget == (15000, 600.0)
    assert config.load({"RECENT_BUDGET": "80:120"}).recent_budget == (80, 120.0)
    assert config.load({"RECENT_MAX": "200"}).recent_max == 100 and config.load({"RECENT_MAX": "1"}).recent_max == 5
    assert RC.recent_max({"RECENT_MAX": "50"}) == 50 and RC.recent_max({}) == 30


def test_eta_and_tiers():
    assert R.eta_of(20, 50, (50, 120.0)) < R.FIRST_REPLY_S                     # 10 场（20 个请求）几秒钟
    assert 120 <= R.eta_of(60, 50, (50, 120.0)) <= 160                         # 30 场：多等一个窗口
    assert R.eta_text(130, "zh") == " 3 分钟左右" and R.eta_text(12, "en") == "15 seconds"
    assert [R.cooldown_of(n) for n in (5, 10, 11, 20, 30, 50, 100)] == [60, 60, 120, 120, 300, 600, 1200]


def test_cooldown_tiers_inflight_and_big_jobs():
    now = [0.0]
    c = R.Cooldown(clock=lambda: now[0])
    assert c.check("u1", 10) == ("", {})
    assert c.check("u1", 10)[0] == "inflight"                                 # 上一次还没完
    c.release("u1")
    why, kw = c.check("u1", 10)
    assert why == "cool_user" and kw["s"] == 60 and kw["cd"] == 60
    assert c.check("u2", 30) == ("", {})
    assert c.check("u3", 25) == ("big_busy", {"b": R.BIG})                     # 大任务全局同时一个
    assert c.check("u3", 20) == ("", {})                                       # 20 场以内不算大任务
    assert c.check("u4", 5) == ("", {}) and c.check("u5", 5) == ("", {})
    assert c.check("u6", 5) == ("cool_all", {})                                # 同时最多 MAX_ACTIVE 个
    c.release("u2")
    now[0] = 61.0
    assert c.check("u1", 10) == ("", {})
    c.release("u1")
    now[0] = 200.0
    assert c.check("u2", 30)[0] == "cool_user"                                 # 30 场冷却 5 分钟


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
        self.asked = 0

    def headroom(self):
        self.asked += 1
        return self.room() if callable(self.room) else self.room


class FakeRiot:
    def __init__(self, ids=None, matches=None, accounts=None, auth=False, down=False, forbid=(), timelines=None):
        self.limiter = FakeLimiter()
        self.ids = ids if ids is not None else []
        self.matches = matches or {}
        self.accounts = accounts or {}
        self.auth, self.down, self.forbid = auth, down, set(forbid)
        self.timelines = timelines                          # None → 每局都给样例时间线；dict → 只给里面有的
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

    def timeline(self, mid, platform):
        self.calls.append(("timeline", mid))
        if self.timelines is None:
            return copy.deepcopy(FIX["timeline"]) if mid in self.matches else None
        return copy.deepcopy(self.timelines.get(mid))


class FakeDiscord:
    def __init__(self):
        self.edits, self.notes = [], []

    def edit(self, app, token, text, v2=True, image=None):
        self.edits.append((app, token, text, v2, image)); return True

    def private_note(self, app, token, text):
        self.notes.append((app, token, text)); return True


class Clock:
    """假时钟：sleep 只把时间往前拨（额度等待、分段回复、13 分钟收尾都能瞬间跑完）。"""
    def __init__(self):
        self.now = 1000.0
        self.slept = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, s):
        self.now += s
        self.slept += s
        await asyncio.sleep(0)


def svc(riot, budget=None, max_count=30, clock=None, per_req=0.0):
    pool = ThreadPoolExecutor(max_workers=1)
    clock = clock or Clock()
    s = R.Recent(riot, pool, pool, riot_mod.PERSONAL_LIMITS, discord=FakeDiscord(), clock=clock, sleep=clock.sleep,
                 budget=budget, max_count=max_count)
    s.clock_obj = clock
    if per_req:                                   # 每个 Riot 请求假装花 per_req 秒
        real = s._call

        async def slow(until, fn, *a):
            clock.now += per_req
            return await real(until, fn, *a)
        s._call = slow
    return s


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
    (app, tok, text, v2, image), = s.discord.edits                 # 10 场：几秒钟，直接一条结果（不先回"正在查"）
    assert tok == "tok" and v2 and "Ahri#NA1 · 排位 · 最近 10 场" in text and "6 胜 4 负" in text and "综合评分" in text
    # 第一张 = 走势 + 雷达，后面 = 维度明细（峡谷两页）；每张 ≤ 1 MB
    assert isinstance(image, list) and len(image) == 3 and all(x[:8] == b"\x89PNG\r\n\x1a\n" and len(x) <= 1 << 20 for x in image)
    assert ("ids", ME, "na1", 10, None, "ranked") in riot.calls and not any(c[0] == "account" for c in riot.calls)
    assert len([c for c in riot.calls if c[0] == "timeline"]) == 10            # 每局都取时间线（和战报同一份输入）
    # 同一局再查（任何人）：不再打 Riot
    before = len([c for c in riot.calls if c[0] in ("match", "timeline")])
    run(s.compute(job()))
    assert len([c for c in riot.calls if c[0] in ("match", "timeline")]) == before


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
    assert "最近 2 场" in text and "⬛🟩 最新" in text and "⬛ 1 场拿不到详情" in text and "1 胜 0 负" in text


def test_yields_to_auto_reports_when_budget_is_low():
    """全局余量低于 reserve：等（不占 Riot 线程），余量回来再发；等到 13 分钟还不行 → 收尾说太久了。"""
    ms = {"NA1_5300000001": match()}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot)
    low = R.reserve_of(riot_mod.PERSONAL_LIMITS) - 1
    riot.limiter.room = lambda: low if s.clock_obj.now < 1010 else 100
    text = run(s.compute(job()))
    assert "最近 1 场" in text and s.clock_obj.slept >= 10
    riot2 = FakeRiot(ids=list(ms), matches=ms)
    riot2.limiter.room = low
    s2 = svc(riot2)
    assert run(s2.compute(job())) == R.t("timeout", "zh") and riot2.calls == []


def test_cooldown_reply_goes_only_to_the_user():
    ms = {"NA1_5300000001": match()}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.handle(job()))
    run(s.handle(job()))                                   # 60 秒内第二次：公开的 → 删掉思考中，仅自己可见一句
    assert len(s.discord.edits) == 1 and len(s.discord.notes) == 1
    assert s.discord.notes[0][2] == "你刚查过 10 场，冷却 1 分钟，请 1 分钟后再试。"
    run(s.handle(job(private=True)))                       # 仅自己可见的 → 直接改写
    assert "1 分钟后再试" in s.discord.edits[-1][2] and s.discord.edits[-1][3] is False
    assert R.t("cool_user", "en", n=30, cd=R._dur(300, "en"), wait=R._wait(172, "en")) == \
        "You just looked up 30 games (5-minute cooldown). Try again in 2m 52s."
    assert R._wait(172, "zh") == " 2 分 52 秒" and R._wait(45, "zh") == " 45 秒"


def test_unexpected_error_still_answers(monkeypatch):
    s = svc(FakeRiot())

    async def boom(_job, _ack=None):
        raise RuntimeError("x")
    s.run = boom
    run(s.handle(job()))
    assert s.discord.edits[-1][2] == R.t("error", "zh") and not s.cool.active   # 出错也会放掉"进行中"


def test_jobs_url():
    assert R.jobs_url("https://relay.example.workers.dev/") == "wss://relay.example.workers.dev/cloud/jobs"


# ---------------------------------------------------------------- 命令注册表
def test_register_recent_commands():
    cmds = {c["name"]: c for c in RC.commands()}
    for name in ("recent", "最近对战"):
        c = cmds[name]
        opts = {o["name"]: o for o in c["options"]}
        assert set(opts) == {"mode", "player", "riot_id", "count", "with_me", "public"} and opts["mode"]["required"]
        assert [x["value"] for x in opts["mode"]["choices"]] == list(R.MODES) == ["rank", "solo", "flex", "aram"]   # 没有海克斯大乱斗
        assert opts["count"]["type"] == 4 and opts["count"]["min_value"] == 5 and opts["count"]["max_value"] == 30
        assert all(len(x["name"]) <= 100 for x in opts["mode"]["choices"])
        assert opts["player"]["type"] == 6 and opts["public"]["type"] == 5 and c["contexts"] == [0]
        assert all(len(o["description"]) <= 100 for o in c["options"]) and len(c["description"]) <= 100


# ---------------------------------------------------------------- 端到端：真 WebSocket（本机 aiohttp 服务器扮中转）
def test_run_jobs_end_to_end_over_websocket():
    from aiohttp import web

    got = {"auth": None, "done": None, "acks": []}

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
                if d.get("t") == "ack":
                    got["acks"].append(d)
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
    assert got["acks"] and all(a["id"] == "a" * 16 and a["ms"] >= 25000 for a in got["acks"])   # 每个任务开头先 ack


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
    assert "🟥🟥🟥🟩 latest" in R.render(s, "X#1", "rank", "en")


# ---------------------------------------------------------------- v2：口径、模式、场次、分段回复、13 分钟收尾
def test_same_scores_as_the_auto_report():
    """PM 条件 2：同一局走 /最近对战 和走自动战报（adapter.build_report(match, timeline, 绑定的人)），八维和总分必须完全一样。"""
    m, tl = FIX["match"], FIX["timeline"]
    rows = R.rows_of(copy.deepcopy(m), copy.deepcopy(tl), "zh")
    for viewer in [p["puuid"] for p in m["info"]["participants"]][:10:3]:
        rep = R.adapter.build_report(copy.deepcopy(m), copy.deepcopy(tl), [viewer], "zh")
        for pl in rep.players:
            r = rows[pl.puuid]
            if getattr(pl, "afk", False) or not pl.total:
                continue
            assert r["total"] == pl.total
            assert r["six"] == {k: v for k, v in pl.six.items() if k in R.DIM_ORDER and v is not None}
    # 带时间线和不带时间线不一样（所以必须取时间线）
    assert R.rows_of(copy.deepcopy(m), None, "zh")[ME]["six"] != rows[ME]["six"]


def test_solo_flex_queues_and_count_clamp():
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(5)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot)
    run(s.compute(job(mode="solo", count=3)))
    run(s.compute(job(mode="flex", count=99)))
    run(s.compute(job(mode="rank", count="x")))
    ids = [c for c in riot.calls if c[0] == "ids"]
    assert ids[0][3:] == (5, 420, "") and ids[1][3:] == (30, 440, "") and ids[2][3:] == (10, None, "ranked")
    assert "单双排" in R.render(R.summarize([row()]), "X#1", "solo", "zh") and "Flex" in R.render(R.summarize([row()]), "X#1", "flex", "en")


def test_old_relay_job_without_count_is_ten_games():
    """旧中转（没有 count、不认 ack）+ 新云端：照旧查 10 场；ack 发出去被忽略也不影响。"""
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(10)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot)
    j = job()
    j.pop("count", None)

    async def ack(ms_):
        raise RuntimeError("old relay closed?")             # 就算发 ack 出错也不影响结果
    run(s.handle(j, ack))
    assert [c for c in riot.calls if c[0] == "ids"][0][3] == 10 and "最近 10 场" in s.discord.edits[-1][2]


def test_long_lookup_replies_in_stages_and_acks():
    """30 场、每个请求 2 秒（Riot 慢）：先回"正在查，预计 …"，之后每 2 分钟发一次"已算 x/N 场"，最后一条是完整结果；
    每次都 ack 中转。"""
    ms = {f"NA1_{5300000001 + i}": match(i, win=i % 2 == 0) for i in range(30)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot, per_req=2.0)
    acks = []

    async def ack(ms_):
        acks.append(ms_)
    run(s.handle(job(count=30), ack))
    texts = [e[2] for e in s.discord.edits]
    assert "正在查 Ahri#NA1 最近 30 场排位，预计" in texts[0] and "分钟左右" in texts[0] and s.discord.edits[0][4] is None
    mids = texts[1:-1]
    assert mids and all("已算 " in x and "/30 场" in x for x in mids)
    assert all(e[4] for e in s.discord.edits[1:])                      # 分段结果也带图
    assert "最近 30 场" in texts[-1] and "已算" not in texts[-1]
    assert len(acks) >= 2 and all(a <= R.CAP_S * 1000 + R.ACK_PAD_MS for a in acks)


def test_thirteen_minute_cap_shows_what_is_done():
    """额度很紧（每 10 分钟 6 次）：13 分钟到了就把已算的发出来，标"时间到了"。"""
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(30)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot, budget=(6, 600.0))
    run(s.handle(job(count=30)))
    last = s.discord.edits[-1][2]
    assert "查询时间到了，先给已算完的" in last and "/30 场" in last and s.clock_obj.now - 1000 <= R.CAP_S + 1
    assert not s.cool.active


def test_missing_timeline_scores_anyway_but_is_not_cached():
    ms = {"NA1_5300000001": match(0)}
    riot = FakeRiot(ids=list(ms), matches=ms, timelines={})
    s = svc(riot)
    assert "综合评分" in run(s.compute(job()))
    assert not s.cache                                                  # 下次再试着取时间线
    riot.timelines = None
    run(s.compute(job()))
    assert len(s.cache) == 1


def test_cache_is_lru_and_shared_between_players(monkeypatch):
    monkeypatch.setattr(R, "CACHE_MAX", 2)
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(3)}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.compute(job()))
    assert list(s.cache) == ["NA1_5300000002", "NA1_5300000003"]
    other = next(p["puuid"] for p in FIX["match"]["info"]["participants"] if p["puuid"] != ME)
    assert other in s.cache["NA1_5300000003"]                           # 同一局十个人都算好了


def test_chart_renders_for_all_sizes():
    from cloudbot import recent_chart
    for n in (5, 30, 100):
        rows = [row(total=30 + (i * 7) % 50, win=i % 3 != 0, six={d: 40 + i % 30 for d in R.DIM_ORDER}) for i in range(n)]
        png = recent_chart.render([R.series_of(rows, "X#1")], "zh", (n // 2, n) if n == 30 else None)
        assert png and len(png) <= 1 << 20
    aram = [row(total=50, six={"kda": 50, "dmg": 60, "tank": 40, "cc": 30, "survive": 70}) for _ in range(5)]
    assert recent_chart.render([R.series_of(aram, "X#1")], "en")


# ---------------------------------------------------------------- reviewer / 测试者找出的问题（12-19）
def test_newest_game_unavailable_keeps_its_slot():
    """最新一局拿不到详情：胜负条最右边是 ⬛，"最新"不会落到更早那一局上（George 12-19 的疑问）。"""
    ms = {f"NA1_{5300000001 + i}": match(i, win=False) for i in range(5)}
    riot = FakeRiot(ids=list(ms), matches=ms, forbid={"NA1_5300000001"})
    text = run(svc(riot).compute(job()))
    assert "🟥🟥🟥🟥⬛ 最新" in text and "最近 5 场" in text and "0 胜 4 负" in text


def test_all_forbidden_says_riot_does_not_share_and_refunds_cooldown():
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(3)}
    s = svc(FakeRiot(ids=list(ms), matches=ms, forbid=set(ms)))
    run(s.handle(job()))
    assert s.discord.edits[-1][2] == R.t("noaccess", "zh") and "u" not in s.cool.users and job()["user"] not in s.cool.users


def test_typo_riot_id_does_not_cost_a_cooldown():
    s = svc(FakeRiot())
    run(s.handle(job(target={"riot_id": "Nope#1"}, count=30)))
    run(s.handle(job(target={"riot_id": "Nope#2"}, count=30)))
    assert all("找不到" in e[2] for e in s.discord.edits) and not s.discord.notes


def test_cooldown_counts_from_the_end_of_the_job():
    now = [0.0]
    c = R.Cooldown(clock=lambda: now[0])
    c.check("u", 30)
    now[0] = 600.0                                  # 查了 10 分钟
    c.release("u")
    now[0] = 700.0
    why, kw = c.check("u", 5)
    assert why == "cool_user" and kw["s"] == 200 and kw["n"] == 30


def test_key_dies_midway_says_key_invalid():
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(6)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    real = riot.match

    def match_(mid, platform):
        if len([c for c in riot.calls if c[0] == "match"]) >= 3:
            riot.calls.append(("match", mid))
            raise riot_mod.RiotAuthError("match: HTTP 401")
        return real(mid, platform)
    riot.match = match_
    assert run(svc(riot).compute(job())) == R.t("auth", "zh")


def test_riot_down_midway_shows_what_is_done():
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(6)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    real = riot.match

    def match_(mid, platform):
        if len([c for c in riot.calls if c[0] == "match"]) >= 3:
            raise riot_mod.RiotUnavailable("match")
        return real(mid, platform)
    riot.match = match_
    s = svc(riot)
    run(s.handle(job()))
    text, image = s.discord.edits[-1][2], s.discord.edits[-1][4]
    assert "Riot 中途出错了，先给已算完的 3/6 场" in text and "最近 3 场" in text and image


def test_all_remakes_is_one_sentence_and_no_image():
    ms = {f"NA1_{5300000001 + i}": match(i, remake=True) for i in range(5)}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.handle(job()))
    text, image = s.discord.edits[-1][2], s.discord.edits[-1][4]
    assert "这 5 场都是重开局或拿不到详情" in text and "0 胜" not in text and "KDA" not in text and image is None


def test_english_singular_and_quota_too_small_message():
    s = R.summarize([row()])
    assert "last 1 game\n" in R.render(s, "X#1", "rank", "en") + "\n"
    assert "1 game unavailable" in R.render(s, "X#1", "rank", "en", missing=1)
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(30)}
    sv = svc(FakeRiot(ids=list(ms), matches=ms), budget=(2, 900.0))
    run(sv.handle(job(count=30)))
    first, last = sv.discord.edits[0][2], sv.discord.edits[-1][2]
    assert "最多查 13 分钟" in first and "预计" not in first
    assert "查询时间到了" in last or last == R.t("timeout", "zh")


def test_reconnect_sends_ack_and_done_on_the_new_socket():
    """任务进行中断线重连：done 发到新连接（中转靠它收尾）。"""
    from aiohttp import web

    got = {"done": [], "conns": 0}

    async def main():
        done = asyncio.Event()
        gate = asyncio.Event()

        async def ws_handler(request):
            got["conns"] += 1
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            if got["conns"] == 1:
                await ws.send_str(json.dumps(job()))
                await asyncio.sleep(0.2)
                await ws.close()                       # 第一条连接在任务进行中断掉
                return ws
            gate.set()
            async for msg in ws:
                d = json.loads(msg.data)
                if d.get("t") == "done":
                    got["done"].append(d["id"])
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
        real = s.handle

        async def slow(j, ack=None):
            await gate.wait()                          # 等到重连上了才收尾
            await real(j, ack)
        s.handle = slow
        task = asyncio.ensure_future(R.run_jobs(s, f"http://127.0.0.1:{port}", "sek"))
        try:
            await asyncio.wait_for(done.wait(), 15)
        finally:
            task.cancel()
            await runner.cleanup()

    asyncio.run(main())
    assert got["done"] == ["a" * 16] and got["conns"] == 2


# ---------------------------------------------------------------- 雷达标分 + 小维度明细（George 12-19 晚）
def test_subdims_are_averaged_over_games():
    m, tl = FIX["match"], FIX["timeline"]
    r1 = R.rows_of(copy.deepcopy(m), copy.deepcopy(tl), "zh")[ME]
    r2 = copy.deepcopy(r1)
    d0 = next(iter(r2["subs"]))
    mid, v, sc = r2["subs"][d0][0]
    r2["subs"][d0] = ((mid, v * 3, min(1.0, sc / 2)),) + tuple(r2["subs"][d0][1:])
    avg = R.subs_avg([r1, r2, {"skip": True}, row(remake=True)])
    got = next(x for x in avg[d0] if x[0] == mid)
    assert got[1] == pytest.approx(v * 2) and got[2] == pytest.approx((sc + min(1.0, sc / 2)) / 2)
    dims = R.dims_of([r1, r2], "zh")
    assert [d["axis"] for d in dims] == [d for d in R.score8.DIMS if d in r1["subs"]]
    assert all(sb["score_display"] is not None and sb["raw_text"] for d in dims for sb in d["subs"])


def test_discord_edit_uploads_every_image_in_order():
    class S:
        def __init__(self):
            self.calls = []

        def patch(self, url, **kw):
            self.calls.append(kw)

            class Res:
                status_code = 200
            return Res()
    sess = S()
    assert R.Discord(sess).edit("1", "tok", "hi", True, [b"a", b"b", b"c"])
    kw = sess.calls[0]
    body = json.loads(kw["data"]["payload_json"])
    assert [f[0] for f in kw["files"].values()] == ["recent-0.png", "recent-1.png", "recent-2.png"]
    assert body["attachments"] == [{"id": i, "filename": f"recent-{i}.png"} for i in range(3)]
    gal = [c for c in body["components"][0]["components"] if c["type"] == 12]
    assert [g["items"][0]["media"]["url"] for g in gal] == [f"attachment://recent-{i}.png" for i in range(3)]


# ---------------------------------------------------------------- 第二期：只看和我组排 + 契合度
MATE = next(p["puuid"] for p in FIX["match"]["info"]["participants"]
            if p["puuid"] != ME and p["teamId"] == next(q["teamId"] for q in FIX["match"]["info"]["participants"] if q["puuid"] == ME))
FOE = next(p["puuid"] for p in FIX["match"]["info"]["participants"]
           if p["teamId"] != next(q["teamId"] for q in FIX["match"]["info"]["participants"] if q["puuid"] == ME))


def test_with_me_keeps_only_same_team_games_and_scores_synergy():
    ms = {f"NA1_{5300000001 + i}": match(i, win=i % 2 == 0) for i in range(8)}
    riot = FakeRiot(ids=list(ms), matches=ms)
    s = svc(riot)
    run(s.handle(job(me={"puuid": MATE, "riot_id": "Mate#NA1"})))
    text, image = s.discord.edits[-1][2], s.discord.edits[-1][4]
    assert "Ahri#NA1 × Mate#NA1" in text and "组排 8 场" in text and "契合度 " in text and "4 胜 4 负" in text
    assert isinstance(image, list) and len(image) == 1                     # 组排只发对比图
    assert "40%" not in text and "契合度 =" not in text                    # 不公布计算公式（George 12-21）


def test_with_me_enemy_games_do_not_count():
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(6)}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.handle(job(me={"puuid": FOE, "riot_id": "Foe#NA1"})))
    assert "你们没有同队过" in s.discord.edits[-1][2]


def test_synergy_parts():
    a = [row(win=True, total=70.0, six={"kda": 80, "dmg": 30, "tank": 50}) for _ in range(6)]
    b = [row(win=True, total=60.0, six={"kda": 30, "dmg": 80, "tank": 50}) for _ in range(6)]
    solo = [row(win=False, total=50.0) for _ in range(6)]
    syn = R.synergy(list(zip(a, b)), a + solo)
    assert syn["wr"] == 1.0 and syn["wr_s"] == pytest.approx(8.5 / 11) and syn["delta"] == pytest.approx(20.0)
    assert syn["lift"] == 1.0 and syn["fit"] > 0.9 and syn["score"] >= 90 and not syn["few"]
    same = R.synergy([(row(win=False, six={"kda": 80, "dmg": 30, "tank": 50}), row(win=False, six={"kda": 80, "dmg": 30, "tank": 50}))] * 3,
                     [])
    assert same["fit"] < 0.05 and same["lift"] == 0.5 and same["few"] and same["score"] < 40
    assert R.synergy_word(85, "zh") == "很合拍" and R.synergy_word(20, "en") == "not a great fit"


def test_duo_review_fixes():
    # 自己查自己（Riot ID 进来，中转没法判断）→ 一句话、不扣冷却
    riot = FakeRiot(ids=["NA1_5300000001"], matches={"NA1_5300000001": match()},
                    accounts={"ahri#na1": {"puuid": ME, "gameName": "Ahri", "tagLine": "NA1"}})
    s = svc(riot)
    run(s.handle(job(target={"riot_id": "ahri#na1"}, me={"puuid": ME, "riot_id": "Ahri#NA1"})))
    assert s.discord.edits[-1][2] == R.t("duo_self", "zh") and not s.cool.users
    # 共同场次都是重开 → 不算契合度
    ms = {f"NA1_{5300000001 + i}": match(i, remake=True) for i in range(4)}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.handle(job(me={"puuid": MATE, "riot_id": "Mate#NA1"})))
    assert "你们没有同队过" in s.discord.edits[-1][2] and "契合度" not in s.discord.edits[-1][2]
    # 3 场里 2 场重开 → 不够
    ms = {f"NA1_{5300000001 + i}": match(i, remake=i > 0) for i in range(3)}
    s = svc(FakeRiot(ids=list(ms), matches=ms))
    run(s.handle(job(me={"puuid": MATE, "riot_id": "Mate#NA1"}, count=30)))
    assert "只有 1 场" in s.discord.edits[-1][2] and "调大" not in s.discord.edits[-1][2]      # 只有 3 场可查：调大也没用
    # 拿不到详情的那局写进脚注
    ms = {f"NA1_{5300000001 + i}": match(i) for i in range(5)}
    s = svc(FakeRiot(ids=list(ms), matches=ms, forbid={"NA1_5300000002"}))
    run(s.handle(job(me={"puuid": MATE, "riot_id": "Mate#NA1"})))
    assert "组排 4 场" in s.discord.edits[-1][2] and "⬛ 1 场拿不到详情" in s.discord.edits[-1][2]
    # 没有不同队的对照局：说明按中间值
    assert "按中间值" in s.discord.edits[-1][2]


def test_aram_drops_dims_that_do_not_apply():
    m = copy.deepcopy(FIX["match"])
    m["info"]["gameMode"], m["info"]["queueId"] = "ARAM", 450
    r = R.rows_of(m, copy.deepcopy(FIX["timeline"]), "zh")[ME]
    assert set(r["six"]) == set(r["subs"]) and "map" not in r["six"]
