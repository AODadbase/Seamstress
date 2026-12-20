"""George 2026-12-20：斗魂竞技场里小队早出局、离开游戏 → Discord 富状态的「游戏中」消失，但整场（8 个小队）还没打完，
match-v5 要整场结束才有。以前云端当场判结束、按 MATCH_DELAYS 查，480 秒内整场没打完就放弃，这一局完全不念。
现在斗魂改用 spectator 确认整场结束（查到还在 → 普通轮询），结束后才查 match-v5。"""
from cloudbot import presence as PR
from test_cloudbot_presence import G, A, VC1, LA, LOL, MATCH, cur, kinds, rich


def _arena(game_id=5300000001):
    c = cur(game_id, "puuid-a")
    c["gameQueueConfigId"] = 1700
    return c


def test_arena_leaving_early_waits_for_the_whole_lobby():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 600)              # 第 600 秒小队出局、离开
    g = next(iter(m.games.values()))
    assert g.ended is None and g.mode == "poll"
    [j] = m.due(600)
    assert kinds([j]) == ["poll"]                            # 马上问 spectator：整场还在打
    now = 600.0
    while now < 600 + 15 * 60:                               # 其他小队又打了 15 分钟
        m.on_spectator(j, _arena(), now)
        now += PR.FAST_S
        [j] = m.due(now)
        assert j.kind == "poll"
    m.on_spectator(j, None, now)                             # 整场打完
    assert g.ended == now
    [j] = m.due(now + PR.MATCH_DELAYS[0])
    assert j.kind == "match"
    assert m.on_match(j, MATCH, None, now + PR.MATCH_DELAYS[0]) is not None


def test_other_queues_still_end_on_rich_presence():
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, rich("In Game"), LA, 0)
    m.on_spectator(m.due(0)[0], cur(), 1)
    m.presence(G, A, rich("In Lobby"), LA, 600)
    assert next(iter(m.games.values())).ended == 600


def test_early_leaver_starts_next_game_old_game_waits_longer():
    """PM 4：早出局的人开了下一局 → 按他问 spectator 得到新的一局：旧局结束、match-v5 查到结束后 30 分钟；新局马上开始跟踪。"""
    m = PR.Machine()
    m.voice(G, A, VC1, LA, 0)
    m.presence(G, A, LOL, LA, 0)
    [j] = m.due(0)
    m.on_spectator(j, _arena(), 1)
    [j] = m.due(1 + PR.FAST_S)
    m.on_spectator(j, cur(5300000002, "puuid-a"), 1 + PR.FAST_S)   # 已经在下一局（峡谷）
    old = m.games[("na1", 5300000001)]
    new = m.games[("na1", 5300000002)]
    assert old.ended == 1 + PR.FAST_S and new.ended is None and m.members[(G, A)].game == new.key
    t = old.ended
    delays = PR.MATCH_DELAYS + PR.ARENA_TAIL
    for d in delays[:-1]:                                    # 整场又打了很久：一直 404
        js = [x for x in m.due(t + d) if x.kind == "match" and x.game == old.key]
        assert js, d
        assert m.on_match(js[0], None, None, t + d) is None
        for x in m.due(t + d):                               # 新局的轮询照常（这里不关心）
            m.on_spectator(x, cur(5300000002, "puuid-a"), t + d) if x.kind == "poll" else None
    js = [x for x in m.due(t + delays[-1]) if x.kind == "match" and x.game == old.key]
    ready = m.on_match(js[0], MATCH, None, t + delays[-1])   # 结束后 30 分钟终于有了：文字照发
    assert ready is not None and old.key not in m.games and new.key in m.games


def test_next_game_check_only_looks_at_the_reported_squad(monkeypatch):
    """PM：一个频道里两个小队——「都开了下一局就不念」只看战报那个小队的人。"""
    import types
    import test_cloudbot_main as TM
    from cloudbot import main as M
    from seamstress import postgame as P
    bot = M.CloudBot(TM.cfg(VOICE="1"), lib=TM.fake_lib(), riot=TM.FakeRiot(), links=TM.FakeLinks({}))
    LB = {"riot_id": "Beta#NA1", "puuid": "puuid-b", "region": "na1"}
    B = "300000000000000002"
    bot.machine.voice(G, A, VC1, LA, 0)
    bot.machine.voice(G, B, VC1, LB, 0)
    monkeypatch.setattr(P, "squad", lambda rep: [types.SimpleNamespace(puuid="puuid-b")])
    assert bot.squad_users(object(), G, [A, B]) == [B]
    bot.machine.members[(G, A)].game = ("na1", 1)              # 另一个小队的 A 开了下一局
    ch = types.SimpleNamespace(members=[types.SimpleNamespace(id=A, bot=False), types.SimpleNamespace(id=B, bot=False)])
    assert bot.stale(ch, G, [B], None) == ""                   # B 那队还在：照念
    bot.machine.members[(G, B)].game = ("na1", 2)
    assert bot.stale(ch, G, [B], None) == "next_game"
