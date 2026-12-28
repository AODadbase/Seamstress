"""George 2026-12-19（方案甲）：海克斯大乱斗（队列 2400）Riot 不给对局详情（403），云端机器人以前什么都念不出来。
现在：官方机器人模式的客户端随战报带一小包结构化结果（voice_report，只有 puuid 和编号）→ 中转存 15 分钟、读一次即删 →
云端在对局结束后去取，名字 / 英雄只用自己开局时从 spectator 记下的名单，经典版台词念出来。

PM 的底线和补充（都在这里有测试）：
- 结构化 id、名字只用云端名单、名单外整份丢弃；
- 先写为准（中转一侧见 relay_official_test.mjs）；名次 / 人数 / MVP 合理性检查，不通过整份不念；
- 时序：发现结束后 10 秒就去取，取不到短间隔重试，最坏情况仍在 3 分钟新鲜度门槛内，取不到安静放弃；
- 本机客户端（自带机器人）已经念过 → voice_claim 认领不到 → 云端不念；
- 日志里不打 puuid 和名次。"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import sys
import time
import types

import pytest
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from cloudbot import adapter, main as M, presence as PR  # noqa: E402
import test_cloudbot_main as TM  # noqa: E402
import test_r212_voice as RV  # noqa: E402
from mock_relay import FakeHttpRelay, state_of  # noqa: E402
from seamstress import config as config_mod, discord_bot as D, tts, voice as V, voice_relay as VR, voice_script as VS  # noqa: E402

G, A, B, VC = TM.G, TM.A, TM.B, TM.VC
ORIGIN = "https://relay.example.workers.dev"
CH = "234567890123456789"
SECRET = FakeHttpRelay.cloud_secret
GAME = 5701314065


def LP(n) -> str:                       # 和真 puuid 一样长（78 字符）
    return f"puuid-5-{n}".rjust(78, "Q")


def _fix():
    """测试对局（峡谷样例）改成海克斯大乱斗：队列 2400、puuid 换成真长度。"""
    raw = json.dumps(TM.FIX)
    for n in range(10, 0, -1):
        raw = raw.replace(f'"puuid-5-{n}"', json.dumps(LP(n)))
    fx = json.loads(raw)
    fx["match"]["info"]["queueId"] = 2400
    fx["match"]["info"]["gameId"] = GAME
    return fx


FX = _fix()
PARTS = FX["match"]["info"]["participants"]
PA = LP(1)


def client_rep():
    return adapter.build_report(copy.deepcopy(FX["match"]), copy.deepcopy(FX["timeline"]), [PA])


def roster(rename=None):
    out = {}
    for p in PARTS:
        name = (rename or {}).get(p["puuid"], p["riotIdGameName"])
        out[p["puuid"]] = {"champ": p["championId"], "team": p["teamId"], "name": f"{name}#NA1"}
    return out


def spectator_game():
    return {"gameId": GAME, "platformId": "NA1", "gameQueueConfigId": 2400, "gameStartTime": int(time.time() * 1000) - 900_000,
            "participants": [{"puuid": p["puuid"], "championId": p["championId"], "teamId": p["teamId"],
                              "riotId": p["riotIdGameName"] + "#NA1", "bot": False} for p in PARTS]}


# ======================================================================= 客户端：打包
def test_pack_skips_arena_and_carries_only_ids():
    rep = client_rep()
    assert rep.queue_id == 2400
    d = VR.pack(rep)
    assert d is not None and d["v"] == 1 and d["w"] in (0, 1)
    raw = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    assert len(raw) <= VR.MAX_BYTES
    # 没有任何名字 / 英雄 / 台词文字
    for p in rep.players:
        assert p.name not in raw and (not p.champion or p.champion not in raw)
    for lg in ("zh", "en"):
        for text in (rep.comments.get(lg) or {}).values():
            assert text not in raw
    assert {k for p in d["p"] for k in p} == {"u", "r", "m", "b", "t", "c", "h"}
    assert [p["r"] for p in d["p"]] == list(range(1, len(d["p"]) + 1)) and sum(p["m"] for p in d["p"]) == 1
    assert VR.parse(d) == d
    # 2026-12-20：其他队列也带（云端先用它念）；斗魂 / 示例局 / 没评分：不带
    rep.queue_id = 420
    assert VR.pack(rep) is not None
    rep.queue_id = 1700
    assert VR.pack(rep) is None
    rep.queue_id = 2400
    rep.queue_id, rep.sample = 2400, True
    assert VR.pack(rep) is None
    rep.sample = False
    rep.score8 = dict(rep.score8, remake=True)
    assert VR.pack(rep) is None


def test_bundle_carries_it_only_in_official_mode():
    rep = client_rep()
    g = {"discord_mode": "official", "discord_link_key": "a" * 32, "discord_official_channel_id": CH,
         "discord_official_guild_id": "111122223333444455", "language": "zh"}
    data = D.bundle(rep, g, dedup=True, player_images=False)
    assert data["voice_report"] == VR.pack(rep) and data["match_id"] == str(GAME)
    assert "voice_report" not in D.bundle(rep, dict(g, discord_mode="bot", discord_channel_id=CH), dedup=True, player_images=False)
    assert "voice_report" not in D.bundle(rep, g, dedup=False, player_images=False)      # 手动重发不带
    for v in (1, 2, 3, 4):                                                                # 旧中转不认识：去掉
        assert "voice_report" in D.V_DROP[v]


# ======================================================================= 云端：校验与还原
def _good():
    """老写法的包（"u" 是云端名单里的 puuid）：下面这些合理性检查按 puuid 写。2026-12-28 起客户端改按 Riot ID 的哈希对人
    （test_voice_phase1.py），云端两种都认。"""
    d = VR.pack(client_rep())
    to_puuid = {VR.rid_key(p["riotIdGameName"], "NA1"): p["puuid"] for p in PARTS}
    for q in d["p"]:
        q["u"] = to_puuid.get(q["u"], q["u"])
    return d


@pytest.mark.parametrize("mut", [
    lambda d: d.update(v=2), lambda d: d.update(w=2), lambda d: d.update(w=True), lambda d: d.update(p=[]),
    lambda d: d.update(p=d["p"] * 2),                                       # 超过 5 人 / puuid 重复
    lambda d: d["p"][0].update(u="short"), lambda d: d["p"][0].update(u=d["p"][1]["u"]),
    lambda d: d["p"][0].update(r=d["p"][1]["r"]), lambda d: d["p"][0].update(r=0), lambda d: d["p"][0].update(r=9),
    lambda d: d["p"][0].update(r=True), lambda d: d["p"][0].update(r="1"),
    lambda d: [p.update(m=1) for p in d["p"]], lambda d: d["p"][0].update(m=2),
    lambda d: d["p"][0].update(b="mid"), lambda d: d["p"][0].update(t="Not A Trigger"), lambda d: d["p"][0].update(c="x" * 60),
    lambda d: d["p"][0].update(h="<@everyone>"), lambda d: d.update(tc={"zh": "x"}),
    lambda d: d["p"][0].update(pad="x" * 3000),                            # 超过 2KB
    lambda d: d.update(p="x"),
])
def test_parse_rejects_malformed(mut):
    d = _good()
    mut(d)
    assert VR.parse(d) is None
    assert VR.parse(None) is None and VR.parse([]) is None and VR.parse("x") is None


def test_rebuild_names_come_only_from_the_cloud_roster():
    vr = VR.parse(_good())
    ros = roster(rename={LP(1): "Cloud Ally", LP(4): "Bottom Gun"})
    rep, why = VR.rebuild(vr, ros, GAME, 2400, linked=[PA])
    assert why == "" and rep.mode == "KIWI" and rep.score8["profile"] == "aram"
    names = {p.name for p in rep.players}
    assert "Cloud Ally#NA1" in names and "Sona酱" not in " ".join(names)
    text = VS.build(rep, "en")["text"]
    assert text and ("Cloud Ally" in text or "Bottom Gun" in text)
    # 英雄名来自英雄 id（随包的表），不是客户端给的
    assert {p.champion for p in rep.players} >= {"Aatrox", "Lee Sin"}


def test_rebuild_plausibility_checks():
    vr = VR.parse(_good())
    full = roster()
    mvp = next(p["u"] for p in vr["p"] if p["m"])
    # MVP 对不上名单（PM 复核 1）：只丢他，剩下的人照念，但这一局不点 MVP（不拿第一个人顶替）
    rep, why = VR.rebuild(vr, {k: v for k, v in full.items() if k != mvp}, GAME, 2400, [PA])
    assert why == "" and rep.score8.get("no_mvp") and not any(p.mvp for p in rep.players)
    assert VS.cast(rep)["mvp"] is None and VS.eligible(rep) == ""
    # 不是 MVP 的人对不上名单：只丢他一个（2026-12-28），其余照念、名次往前补
    other = next(p["u"] for p in vr["p"] if not p["m"] and p["u"] != PA)
    rep, why = VR.rebuild(vr, {k: v for k, v in full.items() if k != other}, GAME, 2400, [PA])
    assert why == "" and len(rep.players) == 4
    mixed = copy.deepcopy(full)
    mixed[LP(2)]["team"] = 200
    assert VR.rebuild(vr, mixed, GAME, 2400, [PA])[1] == "mixed_teams"
    # 名单里只有包里这 3 个人在我们这一队 → 3 人的包没问题
    trimmed = {k: v for k, v in full.items() if v["team"] == 200}
    trimmed.update({p["u"]: full[p["u"]] for p in vr["p"][:3]})
    vr3 = dict(vr, p=vr["p"][:3])
    assert VR.rebuild(vr3, trimmed, GAME, 2400, [vr["p"][0]["u"]])[1] == ""
    assert VR.rebuild(vr, dict(full), GAME, 2400, ["someone-else"])[1] == "not_ours"
    # 包里多一个不在我们这一队的人（敌方 puuid）→ mixed_teams
    enemy = dict(vr, p=vr["p"][:4] + [dict(vr["p"][4], u=LP(6))])
    assert VR.rebuild(enemy, full, GAME, 2400, [PA])[1] == "mixed_teams"


def test_too_many_players_for_the_team():
    vr = VR.parse(_good())
    full = roster()
    # 我们这一队在名单里只剩 4 人（第 5 人当成机器人没进名单）→ 包里 5 人 → 只丢名单外那一个（2026-12-28 起；MVP 不在名单才整份不念）
    ros = {k: v for k, v in full.items() if k != vr["p"][4]["u"]}
    rep, why = VR.rebuild(vr, ros, GAME, 2400, [PA])
    assert why == "" and len(rep.players) == 4
    # 名单人数对不上：把 100 队一人挪到 200 队，同时包里还写着他 → mixed_teams；人数上限按 roster 里这一队的人数
    vr2 = dict(vr, p=vr["p"][:2])
    ros2 = {vr["p"][0]["u"]: full[vr["p"][0]["u"]], vr["p"][1]["u"]: full[vr["p"][1]["u"]]}
    assert VR.rebuild(vr2, ros2, GAME, 2400, [vr["p"][0]["u"]])[1] == ""
    ros1 = {vr["p"][0]["u"]: full[vr["p"][0]["u"]], vr["p"][1]["u"]: dict(full[vr["p"][1]["u"]], team=200)}
    assert VR.rebuild(vr2, ros1, GAME, 2400, [vr["p"][0]["u"]])[1] == "mixed_teams"


def test_unknown_ids_only_drop_that_line():
    d = _good()
    for p in d["p"]:
        p["c"], p["h"] = "no-such-line", "no_such_title"
    rep, why = VR.rebuild(VR.parse(d), roster(), GAME, 2400, [PA])
    assert why == "" and not rep.comments["zh"] and all(not p.btitle for p in rep.players)
    s = VS.build(rep, "zh")
    assert s["text"] and not s["skip"]


# ======================================================================= 状态机：时序
def _machine_game(queue=2400, vr_queues=frozenset({2400}), fast=False):
    m = PR.Machine(vr_queues=vr_queues, fast=fast)
    link = {"puuid": PA, "region": "na1"}
    m.voice(G, A, VC, link, 0)
    m.presence(G, A, [{"name": "League of Legends"}], link, 0)
    [job] = m.due(0)
    cur = spectator_game()
    cur["gameQueueConfigId"] = queue
    m.on_spectator(job, cur, 1)
    [poll] = m.due(1 + PR.FAST_S)
    m.on_spectator(poll, None, 1 + PR.FAST_S)                 # 查不到了 = 结束
    return m, 1 + PR.FAST_S


def _machine_game_off():
    m = PR.Machine(vr_on=False)
    link = {"puuid": PA, "region": "na1"}
    m.voice(G, A, VC, link, 0)
    m.presence(G, A, [{"name": "League of Legends"}], link, 0)
    [job] = m.due(0)
    m.on_spectator(job, spectator_game(), 1)
    [poll] = m.due(1 + PR.FAST_S)
    m.on_spectator(poll, None, 1 + PR.FAST_S)
    g = next(iter(m.games.values()))
    assert not g.vr
    return m, 1 + PR.FAST_S


def test_hextech_goes_straight_to_the_relay_and_gives_up_quietly():
    m, t = _machine_game()
    g = next(iter(m.games.values()))
    assert g.vr and g.roster[PA]["name"] == "Sona酱#NA1" and g.roster[PA]["team"] == 100
    assert m.due(t + PR.VR_FIRST_S - 1) == []
    [job] = m.due(t + PR.VR_FIRST_S)
    assert job.kind == "vr" and job.guilds == (str(G),) and job.match_id == str(GAME)
    now = t + PR.VR_FIRST_S
    for i in range(PR.VR_TRIES):
        assert m.on_vr(job, {}, now) is None
        if i < PR.VR_TRIES - 1:
            now += PR.VR_RETRY_S
            [job] = m.due(now)
            assert job.kind == "vr"
    assert m.games == {} and [x.reason for x in m.gave_up] == ["no_vr"]
    # PM 条件 3：最坏情况（轮询晚一个间隔才发现结束 + 最后一次才取到）也在 3 分钟门槛内，留 20 秒给合成和进频道
    worst = PR.FAST_S + PR.VR_FIRST_S + (PR.VR_TRIES - 1) * PR.VR_RETRY_S
    assert worst + 20 <= M.VOICE_FRESH_S


def test_vr_found_gives_a_ready_without_match():
    m, t = _machine_game()
    [job] = m.due(t + PR.VR_FIRST_S)
    vr = VR.parse(_good())
    ready = m.on_vr(job, {str(G): {"vr": vr, "t": 1}}, t + PR.VR_FIRST_S)
    assert ready.match is None and ready.vr == {str(G): {"vr": vr, "t": 1}} and ready.channels == {(str(G), str(VC)): [str(A)]}
    assert ready.puuids == [PA] and m.games == {}


def test_forbidden_on_other_queues_switches_to_the_relay():
    m, t = _machine_game(queue=450, vr_queues=frozenset())          # 不在表里：先查 match-v5
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    assert job.kind == "match"
    assert m.on_match(job, PR.FORBIDDEN, None, t + PR.MATCH_DELAYS[0]) is None
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    assert job.kind == "vr"                                            # 403 → 马上去中转取
    # 斗魂：403 按 404 的节奏（不走语音素材）
    m, t = _machine_game(queue=1700, vr_queues=frozenset())
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    m.on_match(job, PR.FORBIDDEN, None, t + PR.MATCH_DELAYS[0])
    assert m.due(t + PR.MATCH_DELAYS[0] + 1) == [] and next(iter(m.games.values())).attempts == 1


def test_voice_relay_queues_env():
    assert TM.cfg().voice_relay_queues == frozenset({2400})
    assert TM.cfg(VOICE_RELAY_QUEUES="").voice_relay_queues == frozenset()
    assert TM.cfg(VOICE_RELAY_QUEUES="2400, 450,x,-1").voice_relay_queues == frozenset({2400, 450})
    m, t = _machine_game(vr_queues=frozenset())                       # 关掉：2400 也先查 match-v5
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    assert job.kind == "match"


# ======================================================================= 完整流程：客户端 → 中转 → 云端 → 语音
@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setattr(config_mod, "OFFICIAL_RELAY", ORIGIN + "/")
    r = FakeHttpRelay(ORIGIN, guilds={str(G): {"name": "Tea", "channels": [{"id": CH, "name": "general"}]}})
    for name in ("request", "get", "post"):
        monkeypatch.setattr(requests, name, getattr(r, name))
    return r


def _client_posts(relay):
    key = relay.authorize(state_of("0" * 64), str(G))
    g = {"discord_mode": "official", "discord_link_key": key, "discord_official_channel_id": CH,
         "discord_official_guild_id": str(G), "language": "zh"}
    data = D.bundle(client_rep(), g, dedup=True, player_images=False)
    ok, err, info = D.post_info(g, data)
    assert ok and err == "" and (str(G), str(GAME)) in relay.vr
    return data


class Riot(TM.FakeRiot):
    def match(self, mid, platform):
        raise AssertionError("2400 不该查 match-v5")


def _cloud(monkeypatch, members=(A,), claim=True):
    spoken, claims = [], []
    links = TM.FakeLinks({str(G): {str(A): {"riot_id": "Sona#NA1", "puuid": PA, "region": "na1"}}})
    bot = M.CloudBot(TM.cfg(VOICE="1", CLOUD_SECRET=SECRET, VOICE_CLEAR_ONLY="0"), lib=TM.fake_lib(), riot=Riot(), links=links)
    lib = RV.make_lib()
    ch = RV.FakeChannel(lib, VC)
    ch.members = [types.SimpleNamespace(id=u, bot=False) for u in members]
    guild = RV.FakeGuild({})
    guild.id = G
    guild.get_channel = lambda cid: ch if cid == VC else None
    bot.lib = lib
    bot.client.get_guild = lambda gid: guild if gid == G else None
    clip = tts.Clip(pcm=b"\0" * 3840, seconds=0.05, voice=tts.Voice("x", "x", "zh-CN", "fake"), text="hi")

    def classic(g, rep, engine=None):
        s = VS.build(rep, g.get("language") or "zh")
        spoken.append(s["text"])
        return s, clip
    monkeypatch.setattr(V, "classic_clip", classic)

    def cloud(g, rep, usage=None, engine=None):          # 2026-12-20：第 2 版素材（带数字）走和平时一样的 cloud_clip（可以是 AI 版）
        bot.paths.append("cloud")
        s, c = classic(g, rep)
        return s, c, (lambda code: None)
    bot.paths = []
    monkeypatch.setattr(V, "cloud_clip", cloud)
    monkeypatch.setattr(D, "voice_claim", lambda relay, token, ch_id, mid, **kw: claims.append((ch_id, mid)) or claim)
    return bot, lib.log, spoken, claims


async def _run_game(bot, riot_game, t0):
    """A 进语音、开着英雄联盟 → spectator 有这局 → 之后查不到（结束）→ 结束后 10 秒的那一轮。"""
    me = TM.member(A, [TM.LOL])
    await bot.client.on_voice_state_update(me, None, types.SimpleNamespace(channel=types.SimpleNamespace(id=VC)))
    t0 = max(t0, time.monotonic() + 1)                  # 事件用的是 time.monotonic()：第一轮要在它之后
    bot.t0 = t0
    bot.riot.game = riot_game
    await bot.tick(t0)
    bot.riot.game = None
    await bot.tick(t0 + PR.FAST_S)
    out = await bot.tick(t0 + PR.FAST_S + PR.VR_FIRST_S)
    for _ in range(200):
        if not bot.tasks:
            break
        await asyncio.sleep(0.01)
    return out


def test_full_flow_client_relay_cloud_voice(relay, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _client_posts(relay)
    assert (str(G), str(GAME)) in relay.vr
    bot, log, spoken, claims = _cloud(monkeypatch)
    # 云端开局时的名单里，MVP（下路炮台）写成 "下路 炮台"、垫底的 Lux 写成全角 "ＬＵＸ"、tag 小写：按 Riot ID 规整后还是同一个人
    # （2026-12-28 起素材按 Riot ID 对人），念的一定是云端名单里的写法
    game = spectator_game()
    names = {p["puuid"]: p for p in game["participants"]}
    names[LP(4)]["riotId"], names[LP(3)]["riotId"] = "下路 炮台#na1", "ＬＵＸ#NA1"
    t0 = time.monotonic()
    ready = asyncio.run(_run_game(bot, game, t0))
    assert len(ready) == 1 and ready[0].match is None
    assert bot.paths == ["cloud"]                                      # 第 2 版带数字：和平时一样走 cloud_clip（配了密钥就是 AI 版）
    assert [e[0] for e in log] == ["join", "play", "leave"]
    assert claims == [(str(VC), str(GAME))]                            # 念之前照样认领（和客户端同一个 key）
    assert spoken and "下路 炮台" in spoken[0] and "LUX" in spoken[0]          # 全角在念之前转成了半角
    assert "下路炮台" not in spoken[0] and "Lux的" not in spoken[0]
    assert (str(G), str(GAME)) not in relay.vr                         # 读一次即删
    msgs = " ".join(r.getMessage() for r in caplog.records)
    for p in PARTS:                                                     # 日志里不打 puuid
        assert p["puuid"] not in msgs
    print("\n[完整流程] 念的台词：", spoken[0])


def test_client_bot_already_spoke_cloud_stays_quiet(relay, monkeypatch):
    _client_posts(relay)
    bot, log, spoken, claims = _cloud(monkeypatch, claim=False)
    asyncio.run(_run_game(bot, spectator_game(), time.monotonic()))
    assert claims == [(str(VC), str(GAME))] and log == []


def test_no_vr_in_the_relay_is_quiet(relay, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    bot, log, spoken, claims = _cloud(monkeypatch)                     # 没人开着软件：中转里没有
    asyncio.run(_run_game(bot, spectator_game(), time.monotonic()))
    t0 = bot.t0

    async def rest():
        for i in range(1, PR.VR_TRIES):
            await bot.tick(t0 + PR.FAST_S + PR.VR_FIRST_S + i * PR.VR_RETRY_S)
    asyncio.run(rest())
    assert log == [] and spoken == [] and bot.machine.games == {}
    assert "这一局不念" in " ".join(r.getMessage() for r in caplog.records)
    assert sum(1 for c in relay.calls if c[1] == "/cloud/voice_report") == PR.VR_TRIES


def test_bad_vr_is_not_spoken(relay, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    _client_posts(relay)
    # 名单里没有包里的人（比如有人伪造了别的对局的包）→ 整份不念
    bot, log, spoken, claims = _cloud(monkeypatch)
    game = spectator_game()
    for p in game["participants"][1:5]:
        p["puuid"] = p["puuid"][:-1] + "Z"
    asyncio.run(_run_game(bot, game, time.monotonic()))
    assert log == [] and spoken == []
    assert "not_in_roster" in " ".join(r.getMessage() for r in caplog.records)


def test_stale_vr_is_not_spoken(relay, monkeypatch):
    _client_posts(relay)
    bot, log, spoken, claims = _cloud(monkeypatch)
    vr1, vr2 = relay.vr.pop((str(G), str(GAME)))
    vr = vr2 or vr1
    g = PR.Game(key=("na1", GAME), platform="na1", game_id=GAME, queue_id=2400, roster=roster())
    g.ended = time.monotonic() - M.VOICE_FRESH_S - 5
    ready = PR.Ready(g, None, None, {(str(G), str(VC)): [str(A)]}, [PA], vr={str(G): {"vr": vr, "t": 0}})
    asyncio.run(bot.deliver(ready))
    assert log == [] and claims == []


def test_vr_written_before_the_game_ended_is_not_spoken(relay, monkeypatch, caplog):
    """审查 S1：同服务器里有 Link key 的人在对局中按 spectator 的公开数据伪造一份、抢在真软件之前写进去 → 写入时刻早于结束 → 不念。"""
    caplog.set_level(logging.INFO)
    _client_posts(relay)
    bot, log, spoken, claims = _cloud(monkeypatch)
    vr1, vr2 = relay.vr.pop((str(G), str(GAME)))
    vr = vr2 or vr1
    g = PR.Game(key=("na1", GAME), platform="na1", game_id=GAME, queue_id=2400, roster=roster(), mode="poll")
    g.last_alive = g.ended = time.monotonic() - 20
    early = int((time.time() - 20 - M.VR_EARLY_S - 60) * 1000)       # 结束前 90 秒写的
    ready = PR.Ready(g, None, None, {(str(G), str(VC)): [str(A)]}, [PA], vr={str(G): {"vr": vr, "t": early}})
    asyncio.run(bot.deliver(ready))
    assert log == [] and claims == [] and "结束前就写进来" in " ".join(r.getMessage() for r in caplog.records)
    # 结束之后写的（正常情况）→ 念
    ready.vr[str(G)]["t"] = int((time.time() - 5) * 1000)
    asyncio.run(bot.deliver(ready))
    assert [e[0] for e in log] == ["join", "play", "leave"]


def test_mvp_in_the_last_two_is_rejected():
    d = _good()
    for p in d["p"]:
        p["m"] = 1 if p["r"] == 4 else 0
    assert VR.parse(d) is None                                        # 5 人：第 4 名是"倒数第二"，会被点名
    for p in d["p"]:
        p["m"] = 1 if p["r"] == 3 else 0
    assert VR.parse(d) is not None
    two = dict(_good(), p=[dict(p) for p in _good()["p"][:2]])
    two["p"][0]["m"], two["p"][1]["m"] = 0, 1
    assert VR.parse(two) is None


def test_two_guilds_second_one_keeps_being_fetched():
    """审查 S3：两个服务器各有人在语音：一个先取到就先念，另一个接着取，取到再念。"""
    m = PR.Machine()
    G2, VC2, B2 = "222222222222222222", "400000000000000002", "300000000000000009"
    for gid, vc, uid, pu in ((G, VC, A, PA), (G2, VC2, B2, LP(2))):
        link = {"puuid": pu, "region": "na1"}
        m.voice(gid, uid, vc, link, 0)
        m.presence(gid, uid, [{"name": "League of Legends"}], link, 0)
    jobs = m.due(0)
    m.on_spectator(jobs[0], spectator_game(), 1)
    for j in jobs[1:]:
        m.on_spectator(j, spectator_game(), 1)
    [poll] = m.due(1 + PR.FAST_S)
    m.on_spectator(poll, None, 1 + PR.FAST_S)
    t = 1 + PR.FAST_S + PR.VR_FIRST_S
    [job] = m.due(t)
    assert set(job.guilds) == {str(G), G2}
    r1 = m.on_vr(job, {str(G): {"vr": 1, "t": 0}}, t)
    assert list(r1.channels) == [(str(G), str(VC))]
    [job] = m.due(t + PR.VR_RETRY_S)
    assert job.guilds == (G2,)
    r2 = m.on_vr(job, {G2: {"vr": 2, "t": 0}}, t + PR.VR_RETRY_S)
    assert list(r2.channels) == [(G2, VC2)] and m.games == {} and m.gave_up == []


def test_voice_off_does_not_consume_the_vr():
    m, t = _machine_game_off()
    assert m.due(t + PR.VR_FIRST_S) == []                             # 云端不念：不去中转取（取了就删）
    [job] = m.due(t + PR.MATCH_DELAYS[0])
    assert job.kind == "match"
    assert m.on_match(job, PR.FORBIDDEN, None, t + PR.MATCH_DELAYS[0]) is None and m.due(t + PR.MATCH_DELAYS[0] + 1) == []


def test_fetch_vr_rejects_bad_payload_from_the_relay(monkeypatch):
    bot = M.CloudBot(TM.cfg(CLOUD_SECRET=SECRET), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))

    class R:
        def __init__(self, code, body):
            self.status_code, self.body = code, body

        def json(self):
            return self.body
    seen = []
    replies = iter([R(200, {"ok": True, "vr": {"v": 1, "w": 1, "p": [{"u": "x", "r": 1}]}}), R(500, {}), R(200, {"ok": True, "vr": _good()})])
    monkeypatch.setattr(requests, "get", lambda url, **kw: seen.append((url, kw["headers"]["Authorization"])) or next(replies))
    job = PR.Job("vr", match_id=str(GAME), guilds=("1" * 18, "2" * 18, "3" * 18))
    got = bot.fetch_vr(job)
    assert list(got) == ["3" * 18] and got["3" * 18]["vr"]["v"] == 1 and got["3" * 18]["t"] == 0
    assert all(a == "Bearer " + SECRET for _u, a in seen) and "guild=111111111111111111&match=5701314065" in seen[0][0]
