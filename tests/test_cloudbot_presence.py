"""云端机器人状态机（cloudbot/presence.py）：用假事件序列走一遍，检查什么时候问 Riot、什么时候发战报。"""
import pytest

from cloudbot import presence as PR

G, G2 = "111111111111111111", "222222222222222222"
A, B, C = "300000000000000001", "300000000000000002", "300000000000000003"
VC1, VC2 = "400000000000000001", "400000000000000002"
LA = {"riot_id": "Alpha#NA1", "puuid": "puuid-a", "region": "na1"}
LB = {"riot_id": "Beta#NA1", "puuid": "puuid-b", "region": "na1"}
LC = {"riot_id": "Gamma#EUW", "puuid": "puuid-c", "region": "euw1"}
LOL = [{"name": "League of Legends", "type": 0}]
SPOTIFY = [{"name": "Spotify", "type": 2, "details": "song"}]


def rich(state, start=1765900000000):
    return [{"name": "League of Legends", "type": 0, "state": state, "details": "Summoner's Rift (Ranked)", "start": start}]


def cur(game_id=5300000001, *puuids, platform="NA1"):
    return {"gameId": game_id, "platformId": platform, "gameStartTime": 1765900000000, "gameQueueConfigId": 420,
            "participants": [{"puuid": p} for p in puuids or ("puuid-a",)]}


MATCH = {"info": {"gameId": 5300000001, "participants": [{"puuid": "puuid-a"}]}}


def kinds(jobs):
    return [j.kind for j in jobs]


def test_nobody_eligible_means_no_riot_requests():
    m = PR.Machine()
    m.presence(G, A, LOL, LA, 0)                  # 在玩但不在语音
    m.voice(G, B, VC1, LB, 0)                     # 在语音但没在玩
    m.presence(G, B, SPOTIFY, LB, 0)
    for t in range(0, 7200, 30):
        assert m.due(t) == []
    m.voice(G, A, VC1, LA, 7200)                  # 进语音 → 满足条件 → 马上问一次
    assert kinds(m.due(7200)) == ["spectator"]


def test_poll_path_slow_then_fast_then_match_arrives_late():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    j = m.due(0)
    assert kinds(j) == ["spectator"] and j[0].puuid == "puuid-a" and j[0].platform == "na1"
    assert m.due(1) == []                         # 在路上：不重复问
    m.on_spectator(j[0], None, 2)                 # 还没进对局
    assert m.due(2 + 599) == []
    j = m.due(2 + 600)                            # 10 分钟后再问
    assert kinds(j) == ["spectator"]
    m.on_spectator(j[0], cur(5300000001, "puuid-a"), 602)
    assert m.due(602 + 59) == []
    j = m.due(602 + 60)                           # 进了对局：每 60 秒
    assert kinds(j) == ["poll"]
    m.on_spectator(j[0], cur(5300000001, "puuid-a"), 662)
    j = m.due(722)
    assert kinds(j) == ["poll"]
    m.on_spectator(j[0], None, 722)               # 查不到了 = 结束
    assert m.due(722 + 59) == []
    j = m.due(722 + 60)                           # 结束后 60 秒查 match-v5
    assert kinds(j) == ["match"] and j[0].match_id == "NA1_5300000001"
    assert m.on_match(j[0], None, None, 782) is None
    assert m.due(722 + 119) == []
    j = m.due(722 + 120)
    assert m.on_match(j[0], None, None, 842) is None
    j = m.due(722 + 240)                          # 第三次（240 秒）拿到了
    ready = m.on_match(j[0], MATCH, {"info": {}}, 962)
    assert ready is not None and ready.channels == {(G, VC1): [A]} and ready.puuids == ["puuid-a"]
    assert ready.game.game_id == 5300000001 and not m.games
    # 还在语音里玩：回到每 10 分钟问一次（下一局）
    assert m.due(722 + 599) == [] and kinds(m.due(722 + 600)) == ["spectator"]


def test_match_never_arrives_gives_up_after_four_tries():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    m.on_spectator(m.due(0)[0], cur(), 0)
    m.on_spectator(m.due(60)[0], None, 60)
    tries = []
    for t in range(60, 60 + 600):
        for j in m.due(t):
            if j.kind == "match":
                tries.append(t - 60)
                m.on_match(j, None, None, t)
    assert tries == [60, 120, 240, 480]
    assert len(m.gave_up) == 1 and m.gave_up[0].game_id == 5300000001 and not m.games


def test_lol_disappearing_in_game_checks_right_away():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    m.on_spectator(m.due(0)[0], cur(), 0)
    m.presence(G, A, [], LA, 10)                  # 英雄联盟从在线状态里消失
    j = m.due(10)
    assert kinds(j) == ["poll"]
    m.on_spectator(j[0], None, 10)
    assert kinds(m.due(70)) == ["match"]


def test_lol_disappearing_outside_a_game_checks_once_then_stops():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    m.on_spectator(m.due(0)[0], None, 0)
    m.presence(G, A, [], LA, 100)
    j = m.due(100)
    assert kinds(j) == ["spectator"]
    m.on_spectator(j[0], None, 100)
    for t in range(100, 3000, 60):
        assert m.due(t) == []


def test_party_one_poll_for_everyone_and_one_post_per_voice_channel():
    m = PR.Machine()
    for u, link, vc in ((A, LA, VC1), (B, LB, VC1)):
        m.voice(G, u, vc, link, 0)
    m.presence(G, A, LOL, LA, 0)
    first = m.due(0)
    assert kinds(first) == ["spectator"]           # 只有 A 满足条件
    m.presence(G, B, LOL, LB, 1)
    m.presence(G2, C, LOL, LC, 1)                  # C 在另一个服务器里也绑定了
    m.voice(G2, C, VC2, LC, 1)
    m.on_spectator(first[0], cur(5300000001, "puuid-a", "puuid-b", "puuid-c", "puuid-x"), 2)
    assert m.due(2) == []                          # B / C 已经挂到这一局上，不各自问
    j = m.due(62)
    assert kinds(j) == ["poll"]                    # 一局只问一次
    m.voice(G, B, "", LB, 100)                     # B 中途离开语音：发到他最后待过的频道
    m.on_spectator(j[0], None, 120)
    jm = m.due(180)
    ready = m.on_match(jm[0], MATCH, None, 180)
    assert ready.channels == {(G, VC1): [A, B], (G2, VC2): [C]}
    assert ready.puuids == ["puuid-a", "puuid-b", "puuid-c"]


def test_rich_presence_no_polling():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Champion Select"), LA, 0)
    for t in range(0, 1200, 30):
        assert m.due(t) == []                      # 有富状态：不轮询
    m.presence(G, A, rich("In Game"), LA, 1200)
    j = m.due(1200)
    assert kinds(j) == ["lookup"]                  # 开局问一次 spectator（拿 gameId + 名单）
    m.on_spectator(j[0], None, 1201)               # 还在载入：60 秒后再问
    assert m.due(1250) == []
    j = m.due(1261)
    assert kinds(j) == ["lookup"]
    m.on_spectator(j[0], cur(5300000001, "puuid-a"), 1261)
    for t in range(1261, 1261 + 3000, 30):
        assert m.due(t) == []                      # 知道是哪一局以后不再问
    m.presence(G, A, rich("In Lobby"), LA, 4300)   # 离开"游戏中" = 结束
    j = m.due(4360)
    assert kinds(j) == ["match"] and j[0].match_id == "NA1_5300000001"
    ready = m.on_match(j[0], MATCH, None, 4360)
    assert ready.channels == {(G, VC1): [A]}
    assert m.due(5000) == []                       # 富状态：结束后也不轮询


def test_rich_presence_lol_closed_ends_game():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("游戏中"), LA, 0)
    m.on_spectator(m.due(0)[0], cur(), 0)
    m.presence(G, A, [], LA, 1800)
    assert kinds(m.due(1860)) == ["match"]


def test_rich_lookup_never_resolves_falls_back_to_last_match():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game", start=1765900000000), LA, 0)
    for t in range(0, 600, 1):
        for j in m.due(t):
            assert j.kind == "lookup"
            m.on_spectator(j, None, t)
    assert m.games and next(iter(m.games.values())).lookups == PR.RICH_LOOKUPS
    m.presence(G, A, rich("In Lobby"), LA, 1500)
    j = m.due(1560)
    assert kinds(j) == ["match"] and j[0].match_id == "" and j[0].puuid == "puuid-a"
    assert j[0].start_epoch == 1765900000.0 and j[0].age == 1560
    ready = m.on_match(j[0], MATCH, None, 1560)
    assert ready.game.game_id == 5300000001


def test_unrecognised_rich_text_falls_back_to_polling():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("Doing something new"), LA, 0)
    assert kinds(m.due(0)) == ["spectator"]


def test_unlinked_user_is_forgotten():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    m.voice(G, A, VC1, None, 1)                    # 解绑了
    assert not m.members and m.due(1) == []


def test_lol_activity_and_rich_phase():
    assert PR.lol_activity(SPOTIFY + LOL)["name"] == "League of Legends"
    assert PR.lol_activity([{"name": "Spotify", "application_id": "401518684763586560"}]) is not None
    assert PR.lol_activity(SPOTIFY) is None
    assert PR.rich_phase(None) == "" and PR.rich_phase(LOL[0]) == ""
    for s in ("In Game", "in game", "In-Game", "游戏中", "對戰中"):
        assert PR.rich_phase({"state": s}) == "ingame", s
    for s in ("In Champion Select", "In Queue", "In Lobby", "选择英雄", "队列中"):
        assert PR.rich_phase({"state": s}) == "pregame", s
    assert PR.rich_phase({"state": "Summoner's Rift"}) == ""


@pytest.mark.parametrize("hours", [3])
def test_stuck_game_is_ended_after_two_hours(hours):
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    m.on_spectator(m.due(0)[0], cur(), 0)
    t = PR.GAME_MAX_S + 1
    assert m.due(t) == []                          # 到时间 → 当它结束了
    assert kinds(m.due(t + 60)) == ["match"]


def test_joining_voice_in_the_middle_of_a_rich_game():
    m = PR.Machine()
    m.presence(G, A, rich("In Game"), LA, 0)       # 在打，但还没进语音：什么都不做
    assert m.due(0) == []
    m.voice(G, A, VC1, LA, 300)                    # 打到一半进了语音
    m.presence(G, A, rich("In Game"), LA, 300)     # （main.py 进语音时会再喂一次在线状态）
    j = m.due(300)
    assert kinds(j) == ["lookup"] and len(m.games) == 1
    m.on_spectator(j[0], cur(), 300)
    m.presence(G, A, rich("In Lobby"), LA, 1500)
    assert kinds(m.due(1560)) == ["match"]


def test_stuck_rich_game_is_not_restarted_while_still_in_game():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    m.on_spectator(m.due(0)[0], cur(), 0)
    t = PR.GAME_MAX_S + 1
    m.due(t)
    m.voice(G, A, VC1, LA, t + 1)                   # 还写着"游戏中"：不当新的一局
    assert [j.kind for j in m.due(t + 2)] == []
    m.presence(G, A, rich("In Lobby"), LA, t + 3)
    m.presence(G, A, rich("In Game"), LA, t + 4)    # 真的新开了一局
    assert kinds(m.due(t + 4)) == ["lookup"]


# ---------------------------------------------------------------- voice_poll：Discord 不显示"正在玩"也能触发
def test_voice_poll_without_presence_full_game():
    m = PR.Machine(voice_poll=True)
    m.voice(G, A, VC1, LA, 0)                     # 只进语音，在线状态里没有英雄联盟
    j = m.due(0)
    assert kinds(j) == ["spectator"]
    m.on_spectator(j[0], None, 1)                 # 还没开局
    assert m.due(1 + PR.VOICE_POLL_S - 1) == []
    j = m.due(1 + PR.VOICE_POLL_S)                # 5 分钟后再问
    assert kinds(j) == ["spectator"]
    t = 1 + PR.VOICE_POLL_S
    m.on_spectator(j[0], cur(5300000001, "puuid-a"), t)
    j = m.due(t + PR.FAST_S)                      # 进了对局：每 60 秒
    assert kinds(j) == ["poll"]
    m.on_spectator(j[0], None, t + PR.FAST_S)     # 结束
    j = m.due(t + 2 * PR.FAST_S)
    assert kinds(j) == ["match"]
    ready = m.on_match(j[0], MATCH, {"info": {}}, t + 2 * PR.FAST_S)
    assert ready is not None and ready.channels == {(G, VC1): [A]}
    tn = t + 2 * PR.FAST_S
    assert kinds(m.due(tn + PR.VOICE_POLL_S)) == ["spectator"]     # 还在语音：接着每 5 分钟看下一局


def test_voice_poll_stops_when_leaving_voice():
    m = PR.Machine(voice_poll=True)
    m.voice(G, A, VC1, LA, 0)
    j = m.due(0)
    m.on_spectator(j[0], None, 1)
    m.voice(G, A, "", LA, 10)                     # 离开语音
    for t in range(10, 7200, 30):
        assert m.due(t) == []


def test_voice_poll_off_keeps_old_behaviour():
    m = PR.Machine()                              # 默认关：没在线状态就不查
    m.voice(G, A, VC1, LA, 0)
    assert m.due(0) == [] and m.due(3600) == []


def test_voice_poll_presence_still_uses_slow_gap_and_rich():
    m = PR.Machine(voice_poll=True)
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)                  # 有"正在玩"：还是 10 分钟一次
    j = m.due(0)
    m.on_spectator(j[0], None, 1)
    assert m.due(1 + PR.VOICE_POLL_S) == [] and kinds(m.due(1 + PR.SLOW_S)) == ["spectator"]
    m2 = PR.Machine(voice_poll=True)
    m2.voice(G, B, VC1, LB, 0)
    m2.presence(G, B, rich("In Lobby"), LB, 0)    # 富状态房间里：等它说"游戏中"，不轮询
    assert m2.due(0) == []
    m2.presence(G, B, rich("In Game"), LB, 5)
    assert kinds(m2.due(5)) == ["lookup"]


def test_voice_poll_ten_people_one_request_per_game():
    """组排：一个人查到对局后，名单里其他人挂上去，不各自再问。"""
    m = PR.Machine(voice_poll=True)
    m.voice(G, A, VC1, LA, 0)
    m.voice(G, B, VC1, LB, 0)
    j = m.due(0)
    assert sorted(x.puuid for x in j) == ["puuid-a", "puuid-b"]
    m.on_spectator(j[0], cur(5300000001, "puuid-a", "puuid-b"), 1)
    m.on_spectator(j[1], cur(5300000001, "puuid-a", "puuid-b"), 1)
    assert len(m.games) == 1
    assert kinds(m.due(1 + PR.FAST_S)) == ["poll"]
