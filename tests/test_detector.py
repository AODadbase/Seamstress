import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seamstress import config
from seamstress.detector import GameDetector, Moment
from seamstress.director import Director

ME = "Me#CN1"


def players(dead=()):
    names = ["Me", "A1", "A2", "A3", "A4", "E1", "E2", "E3", "E4", "E5"]
    out = []
    for n in names:
        team = "ORDER" if not n.startswith("E") else "CHAOS"
        out.append({"riotId": f"{n}#CN1", "riotIdGameName": n, "summonerName": f"{n}#CN1",
                    "team": team, "isDead": n in dead})
    return out


def ev(i, name, **kw):
    return {"EventID": i, "EventName": name, **kw}


def ids(ms):
    return [m.id for m in ms]


def test_fresh_game_events():
    d = GameDetector()
    evs = [ev(0, "GameStart")]
    assert d.update(evs, players(), ME) == []
    evs += [ev(1, "FirstBlood", Recipient="E2"),
            ev(2, "DragonKill", DragonType="Fire", KillerName="A1", Stolen="False"),
            ev(3, "HordeKill", KillerName="E1"),
            ev(4, "DragonKill", DragonType="Elder", KillerName="Me"),
            ev(5, "BaronKill", KillerName="E3"),
            ev(6, "Multikill", KillerName="Me", KillStreak=4),
            ev(7, "Multikill", KillerName="Me", KillStreak=5)]
    ms = d.update(evs, players(), ME)
    assert ids(ms) == ["first_blood", "dragon", "voidgrubs", "elder_dragon", "baron", "quadra_kill", "pentakill"]
    assert ms[0].team == "enemy"
    assert ms[1].team == "ally" and ms[1].detail == "Fire"
    assert ms[2].team == "enemy"
    assert ms[3].is_self
    assert ms[6].is_self and ms[6].team == "ally"
    # 不重复
    assert d.update(evs, players(), ME) == []


def test_midgame_join_skips_history():
    d = GameDetector()
    evs = [ev(0, "GameStart"), ev(1, "FirstBlood", Recipient="A1"), ev(2, "BaronKill", KillerName="A1")]
    assert d.update(evs, players(), ME) == []
    evs.append(ev(3, "GameEnd", Result="Win"))
    assert ids(d.update(evs, players(), ME)) == ["victory"]


def test_game_end_lose():
    d = GameDetector()
    d.update([ev(0, "GameStart")], players(), ME)
    assert ids(d.update([ev(0, "GameStart"), ev(1, "GameEnd", Result="Lose")], players(), ME)) == ["defeat"]


def test_wipes_and_last_alive():
    d = GameDetector()
    base = [ev(0, "GameStart")]
    assert d.update(base, players(), ME) == []
    assert ids(d.update(base, players(dead=("A1", "A2", "A3")), ME)) == []
    assert ids(d.update(base, players(dead=("A1", "A2", "A3", "A4")), ME)) == ["last_alive"]
    assert ids(d.update(base, players(dead=("A1", "A2", "A3", "A4", "Me")), ME)) == ["ally_wipe"]
    assert ids(d.update(base, players(dead=("E1", "E2", "E3", "E4", "E5")), ME)) == ["enemy_wipe"]
    # 保持团灭状态不会重复触发
    assert ids(d.update(base, players(dead=("E1", "E2", "E3", "E4", "E5")), ME)) == []


def test_ace_event():
    d = GameDetector()
    base = [ev(0, "GameStart")]
    d.update(base, players(), ME)
    ms = d.update(base + [ev(1, "Ace", Acer="A1", AcingTeam="ORDER")], players(), ME)
    assert "enemy_wipe" in ids(ms)
    ms = d.update(base + [ev(1, "Ace", Acer="A1", AcingTeam="ORDER"), ev(2, "Ace", Acer="E1", AcingTeam="CHAOS")], players(), ME)
    assert "ally_wipe" in ids(ms)


def test_killer_name_without_tag():
    d = GameDetector()
    d.update([ev(0, "GameStart")], players(), "Me#CN1")
    ms = d.update([ev(0, "GameStart"), ev(1, "BaronKill", KillerName="E1#CN1")], players(), "Me#CN1")
    assert ms[0].team == "enemy"


class FakeEngine:
    def __init__(self, clock):
        self.clock = clock
        self.played, self.stopped, self.current_id, self.started_at, self.busy = [], 0, None, 0.0, False
        self.modes = []

    def play(self, m, at_cut=False, deadline=None, drop_on_timeout=False):
        self.played.append(m.id)
        self.modes.append("cut" if at_cut else "now")
        self.current_id = m.id
        self.started_at = self.clock()

    def stop_music(self, notify=False):
        self.stopped += 1
        self.current_id = None


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make_director():
    cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    clk = Clock()
    eng = FakeEngine(clk)
    return Director(cfg, eng, clock=clk), eng, cfg, clk


def test_phase_changes_wait_for_song_end():
    """2.4.2：阶段变化不再马上切——当前这首放完（这里用 current_id=None 模拟）或等满上限才换。"""
    d, eng, cfg, clk = make_director()
    d.on_phase("Lobby"); d.tick()
    assert eng.played == ["lobby"]
    clk.t += 5; d.on_phase("Matchmaking"); d.tick()
    assert eng.played == ["lobby"]                     # 匹配：大厅这首接着放
    clk.t += 5; d.on_phase("ChampSelect"); d.tick()
    assert eng.played == ["lobby"]
    eng.current_id = None; d.tick()                    # 放完了：直接接 BP（匹配那首跳过）
    assert eng.played == ["lobby", "champ_select"]
    # 加载界面仍是 BP
    clk.t += 70; d.on_phase("GameStart"); d.tick(); d.on_phase("InProgress"); d.tick()
    assert eng.played[-1] == "champ_select"
    d.on_loaded(True); d.tick()
    assert eng.played[-1] == "champ_select"            # 进峡谷：BP 这首放完再换
    clk.t += cfg.general["phase_cut_max_wait"]; d.tick()
    assert eng.played[-1] == "rift" and eng.modes[-1] == "cut"   # 等满上限：小节开头切


def test_event_priorities():
    d, eng, cfg, clk = make_director()
    d.phase = "InProgress"; d.loaded = True; d.tick()
    assert eng.played == ["rift"]
    clk.t += 3
    d.on_moment(Moment("dragon", "ally")); d.tick()
    assert eng.played[-1] == "rift"         # 2.4.2：小事件不打断底色，排队等这首放完
    clk.t += 61; d.tick()
    assert d.event is None                  # 排队超过 60 秒，作废
    d.on_moment(Moment("enemy_wipe", "ally")); d.tick()
    assert eng.played[-1] == "enemy_wipe"   # 大事件立刻打断
    clk.t += 1
    d.on_moment(Moment("baron", "ally")); d.tick()
    assert eng.played[-1] == "enemy_wipe"   # 不如团灭重要：等它放完
    d.on_moment(Moment("pentakill", "ally", True)); d.tick()
    assert eng.played[-1] == "pentakill"    # 五杀更重要：立刻打断
    clk.t += 30; d.tick()
    assert eng.played[-1] == "pentakill"    # 事件歌放着，底色没变，不切回 rift
    eng.current_id = None; d.tick()         # 事件歌放完：排队的大龙已被五杀顶掉（只留最新一个），回到峡谷常态
    assert eng.played[-1] == "rift"


def test_victory_immediate_and_held():
    d, eng, cfg, clk = make_director()
    d.phase = "InProgress"; d.loaded = True; d.tick()
    clk.t += 5
    d.on_moment(Moment("victory")); d.tick()
    assert eng.played[-1] == "victory" and eng.modes[-1] == "now"
    d.on_phase("EndOfGame"); clk.t += 10; d.on_phase("Lobby"); d.tick()
    assert eng.played[-1] == "victory"      # 回到大厅：胜利歌不切
    clk.t += 600; d.on_phase("Matchmaking"); d.tick()
    assert eng.played[-1] == "victory"      # 开始匹配：仍然放完整首（WS3 规则 6），不管放了多久
    eng.current_id = None; d.tick()         # 放完了：接回当前阶段
    assert eng.played[-1] == "matchmaking"


def test_director_team_filter():
    d, eng, cfg, clk = make_director()
    d.on_moment(Moment("pentakill", "enemy"))      # 默认只要我方五杀
    assert d.event is None
    d.on_moment(Moment("first_blood", "ally", detail="A1"))
    assert d.event is None
    d.on_moment(Moment("first_blood", "enemy", involved=False, detail="我被杀"))
    assert d.event is None
    d.on_moment(Moment("first_blood", "ally", involved=True, detail="我助攻"))
    assert d.event[0] == "first_blood"


def test_first_blood_involvement():
    from seamstress.director import Director
    base = [ev(0, "GameStart")]
    cases = [
        (dict(KillerName="Me", VictimName="E1", Assisters=[]), "Me", True, "我击杀"),
        (dict(KillerName="E1", VictimName="Me", Assisters=[]), "E1", False, "我被杀"),
        (dict(KillerName="A1", VictimName="E1", Assisters=["Me"]), "A1", True, "我助攻"),
        (dict(KillerName="A1", VictimName="E1", Assisters=["A2"]), "A1", False, "A1"),
    ]
    for kill, recip, involved, detail in cases:
        d = GameDetector()
        d.update(base, players(), ME)
        # FirstBlood 排在 ChampionKill 前面也要能对上
        ms = d.update(base + [ev(1, "FirstBlood", Recipient=recip), ev(2, "ChampionKill", **kill)], players(), ME)
        fb = [m for m in ms if m.id == "first_blood"][0]
        assert fb.involved == involved and fb.detail == detail


def test_event_without_music_is_ignored_and_requests_debounced():
    d, eng, cfg, clk = make_director()
    eng.has_music = lambda m: m.id != "first_blood"
    d.on_moment(Moment("first_blood", "ally", involved=True, detail="我助攻"))
    assert d.event is None                  # 没设音乐的场景不占位置
    eng.play = lambda *a, **k: eng.played.append("x")
    d._play("lobby", "", now_mode=True); d._play("lobby", "", now_mode=True)
    assert eng.played.count("x") == 1       # 重复请求被合并


def test_solo_and_multikills():
    d = GameDetector()
    evs = [ev(0, "GameStart")]
    d.update(evs, players(), ME)
    evs += [ev(1, "ChampionKill", KillerName="Me", VictimName="E1", Assisters=[]),        # 单杀
            ev(2, "ChampionKill", KillerName="Me", VictimName="E2", Assisters=["A1"]),    # 有助攻：不算单杀
            ev(3, "ChampionKill", KillerName="A2", VictimName="E3", Assisters=[]),        # 队友的：不算
            ev(4, "Multikill", KillerName="Me", KillStreak=2),
            ev(5, "Multikill", KillerName="A1", KillStreak=3),
            ev(6, "Multikill", KillerName="E1", KillStreak=4)]
    ms = d.update(evs, players(), ME)
    assert ids(ms) == ["solo_kill", "double_kill", "triple_kill", "quadra_kill"]
    assert ms[0].is_self and ms[1].is_self
    assert ms[2].team == "ally" and not ms[2].is_self
    assert ms[3].team == "enemy"
    cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.toml"))
    assert cfg.moments["solo_kill"].team == "self" and cfg.moments["double_kill"].team == "self"
