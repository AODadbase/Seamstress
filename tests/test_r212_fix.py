"""R212 fix 4+: QA should-fix items (abort, lead-ins by band, bottom-two roast, names in the spoken language, macOS voices,
IPC timeout, no-zh note, invite permissions). Offline: fake discord module, fake TTS engine, fake IPC pipe."""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import test_r212_voice as T  # noqa: E402
from seamstress import commentary as C, tts, voice as V, voice_script as VS  # noqa: E402


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


def _wait_for(pred, t=5.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


# ================================================================ S1：中止
def _start(vc, rep):
    th = threading.Thread(target=vc.run, args=(rep,), daemon=True)
    th.start()
    return th


def test_abort_mid_play_stops_leaves_and_closes():
    lib = T.lib_with(hang=True)                     # 放不完：只有中止能让它停
    vc = T.cast(lib=lib)
    th = _start(vc, T.rift(8, win=True))
    assert _wait_for(lambda: any(e[0] == "play" for e in lib.log))
    t0 = time.monotonic()
    assert vc.abort("phase:ChampSelect", wait=3.0) is True
    th.join(3)
    assert not th.is_alive() and time.monotonic() - t0 < 2.0
    names = [e[0] for e in lib.log]
    assert names[-3:] == ["stop", "leave", "close"]
    assert vc.last["code"] == "aborted" and not vc.running


def test_abort_during_connect_and_during_stagger():
    lib = T.lib_with(connect_hang=True)
    vc = T.cast(lib=lib)
    th = _start(vc, T.rift(8, win=True))
    assert _wait_for(lambda: any(e[0] == "join" for e in lib.log))
    vc.abort("phase:GameStart", wait=3.0)
    th.join(3)
    assert vc.last["code"] == "aborted" and lib.log[-1][0] == "close"

    lib = T.lib_with()
    vc = T.cast(lib=lib)
    rep = T.rift(8, win=True)
    me = next(p for p in rep.players if p.me)
    rep.peers = {"0000", me.key}                     # 我排第二 → 先等 3 秒
    assert sorted(rep.peers).index(me.key) == 1
    th = _start(vc, rep)
    assert _wait_for(lambda: vc.running)
    time.sleep(0.3)
    t0 = time.monotonic()
    vc.abort("phase:ChampSelect", wait=3.0)
    th.join(3)
    assert time.monotonic() - t0 < 1.0 and vc.last["code"] == "aborted"
    assert not any(e[0] == "login" for e in lib.log)     # 还没连网关就停了


def test_quit_abort_finishes_within_about_two_seconds_even_if_leave_hangs():
    lib = T.lib_with(hang=True)

    class SlowVC(T.FakeVC):
        async def disconnect(self, force=False):
            self.lib.log.append(("leave",))
            await asyncio.sleep(30)
    lib.vc = SlowVC(lib, hang=True)
    vc = T.cast(lib=lib)
    th = _start(vc, T.rift(8, win=True))
    assert _wait_for(lambda: any(e[0] == "play" for e in lib.log))
    t0 = time.monotonic()
    vc.abort("quit", wait=2.5, quick=True)
    took = time.monotonic() - t0
    th.join(1)
    assert not th.is_alive() and took < 2.3
    assert [e[0] for e in lib.log][-2:] == ["leave", "close"]


def test_abort_without_a_broadcast_is_a_no_op_and_phases_filter():
    vc = T.cast()
    assert vc.abort("quit", wait=1.0) is False
    hits = []
    vc.abort = lambda why="", wait=0.0, quick=False: hits.append(why)
    for ph in ("Lobby", "Matchmaking", "ReadyCheck", "EndOfGame", "ChampSelect", "GameStart", "InProgress"):
        vc.on_phase(ph)
    assert hits == ["phase:ChampSelect", "phase:GameStart", "phase:InProgress"]


def test_broadcast_cancel_before_start_and_after_end():
    ev = threading.Event()
    ev.set()
    lib = T.lib_with()
    assert V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 5, lib=lib, ctl={"abort": ev}) == "aborted"
    assert V.cancel({}, "x") is False
    ctl = {"abort": threading.Event()}
    assert V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 5, lib=T.lib_with(), ctl=ctl) == "ok"
    assert V.cancel(ctl, "late") is False                 # 已经结束：什么也不做


def test_app_wires_abort_into_phase_changes_and_shutdown():
    src = open(os.path.join(os.path.dirname(HERE), "seamstress", "app.py"), encoding="utf-8").read()
    assert "v.on_phase(ph)" in src
    assert 'self.voice.abort("quit", wait=2.5, quick=True)' in src
    assert src.index('self.voice.abort("quit"') < src.index("self.director.shutdown()")
    assert "aborted" in V.RESULTS


# ================================================================ S3 / S4：串场词跟着档位走；后两名都打得差 → 两个都点名
def _slot_of(text, lines, who_s, lang="zh"):
    for ln in lines:
        try:
            if ln[lang].format(who=who_s) == text:
                return ln["slot"]
        except (KeyError, IndexError):
            pass
    return ""


def _set(rep, p, band, trig):
    rep.comments["meta"][p.key] = {"band": band, "trigger": trig}


def test_decent_but_last_gets_a_mild_lead_in_and_no_roast_title():
    from seamstress import broadcast
    lines = VS.load_lines()
    for seed in range(1, 9):
        for win in (True, False):
            rep = T.rift(seed, win=win)
            cs = VS.cast(rep)
            w = cs["worst"]
            _set(rep, w, "bottom", "decent_but_last")
            for lang in ("zh", "en"):
                s = VS.build(rep, lang)
                lead = [t for k, t in s["parts"] if k == "roast"][0]
                assert _slot_of(lead, lines, VS.who(w, lang), lang) == "weak", (seed, lead)
                assert "反省" not in lead
                if "roast_title" in [k for k, _ in s["parts"]]:
                    assert not broadcast.is_roast(w.btitle)


def test_genuinely_poor_worst_gets_a_roast_lead_in_and_no_praise_title():
    from seamstress import broadcast
    lines = VS.load_lines()
    for seed in range(1, 9):
        rep = T.rift(seed, win=True)
        w = VS.cast(rep)["worst"]
        _set(rep, w, "bottom", "feed")
        s = VS.build(rep, "zh")
        lead = [t for k, t in s["parts"] if k == "roast"][0]
        assert _slot_of(lead, lines, VS.who(w, "zh")) == "roast"
        if "roast_title" in [k for k, _ in s["parts"]]:
            assert broadcast.is_roast(w.btitle)


def test_arena_squad_that_placed_well_is_not_roasted():
    rep = T.other(2, "CHERRY")
    me = next(p for p in rep.players if p.me)
    w = VS.cast(rep)["worst"]
    if w is None:
        pytest.skip("solo arena squad")
    _set(rep, w, "bottom", "arena_passenger")
    me.place = 1
    assert VS.poor(rep, w) is False
    me.place = 8
    assert VS.poor(rep, w) is True


def test_both_bottom_players_are_roasted_when_both_played_poorly():
    hits = misses = 0
    for seed in range(1, 9):
        for win in (True, False):
            rep = T.rift(seed, win=win)
            cs = VS.cast(rep)
            w, w2 = cs["worst"], cs["worst2"]
            assert w2 is not None and w2 is not cs["mvp"]
            _set(rep, w, "bottom", "feed")
            _set(rep, w2, "bottom", "no_damage")
            rep.team_comment = {}
            for lang in ("zh", "en"):
                s = VS.build(rep, lang)
                kinds = [k for k, _ in s["parts"]]
                assert VS.MIN_S <= s["est"] <= VS.MAX_S, s["text"]
                assert "roast2_line" not in kinds or "roast2" in kinds             # 不会只念短评不念名字
                if "roast2" not in kinds:                                          # 倒数第二是档 1：放不下才不念
                    misses += 1
                    continue
                assert kinds.index("roast") < kinds.index("roast2")             # 最差的先念
                assert VS.who(w2, lang) in s["text"]
                hits += "roast2_line" in kinds
                if not win:
                    assert "dragged" in kinds
            # 倒数第二打得不差 → 不点名
            _set(rep, w2, "bottom", "decent_but_last")
            assert "roast2" not in [k for k, _ in VS.build(rep, "zh")["parts"]]
    assert hits >= 16 and misses <= 2                                          # 大多数时候点名和他那句短评都放得下


def test_small_squads():
    rep = T.other(3, "CHERRY")
    from seamstress import postgame as P
    team = [p for p in P.squad(rep) if not p.afk and not getattr(p, "bot", False)]
    cs = VS.cast(rep)
    if len(team) == 2:
        assert cs["worst"] is team[1] and cs["worst2"] is None
    for p in team[1:]:
        p.afk = True                                                           # 只剩一个人：只念 MVP
    cs = VS.cast(rep)
    assert cs["worst"] is None and cs["worst2"] is None and cs["mvp"] is team[0]


# ================================================================ S2：名字只念这门语言的声音念得出来的
@pytest.mark.parametrize("name,champ,lang,want", [
    ("我是一个非常长的中文名字", "Ahri", "en", "Ahri"),
    ("凯尔希的狗", "Ahri", "en", "Ahri"),
    ("凯尔希的狗", "阿狸", "zh", "凯尔希的狗"),
    ("ㅋㅋㅋ", "阿狸", "zh", "阿狸"),
    ("لاعب", "阿狸", "zh", "阿狸"),
    ("Ｌｅｅ　Ｓｉｎ", "Ahri", "en", "Lee Sin"),
    ("𝓍𝓍𝒹𝒶𝓇𝓀", "阿狸", "zh", "xxdark"),
    ("Léa", "Lux", "en", "Léa"),
    ("αβγ", "Lux", "en", "Lux"),
    ("AOD凯", "Lux", "en", "Lux"),
    ("AOD凯", "拉克丝", "zh", "AOD凯"),
])
def test_names_follow_the_voice_language(name, champ, lang, want):
    assert VS.speakable(name, champ, lang) == want


def test_chinese_champion_names_in_english_scripts(monkeypatch):
    from seamstress import ach_hidden, champs
    p = types.SimpleNamespace(name="凯尔希的狗", champion="孙悟空", champion_id=62)
    monkeypatch.setitem(ach_hidden._CFG, "champs", None)
    # 12-30：没有客户端目录（云端）时用打包的英雄名表（seamstress/champ_names.json），念官方英文名，不再退成 a teammate
    assert VS.who(p, "en") == "Wukong"
    assert VS.who(p, "zh") == "凯尔希的狗的孙悟空"
    assert VS.who(types.SimpleNamespace(name="AOD", champion="孙悟空", champion_id=62), "en") == "AOD on Wukong"
    cat = champs.Catalog([{"id": 62, "alias": "MonkeyKing", "name": "孙悟空", "roles": ["fighter"]}], "cache", 0)
    monkeypatch.setitem(ach_hidden._CFG, "champs", cat)
    assert VS.who(p, "en") == "Monkey King"
    assert VS.who(types.SimpleNamespace(name="AOD", champion="孙悟空", champion_id=0), "en") == "AOD on Monkey King"


def test_english_scripts_with_cjk_names_stay_in_the_window():
    names = ["凯尔希的狗", "我是一个非常非常长的中文名字啊", "ㅋㅋㅋ", "لاعب", "𝓍𝓍𝒹𝒶𝓇𝓀"]
    for seed in range(1, 9):
        rep = T.rift(seed)
        for i, p in enumerate(rep.players):
            if not p.me:
                p.name = names[i % len(names)]
        s = VS.build(rep, "en")
        assert VS.MIN_S <= s["est"] <= VS.MAX_S
        assert not any(VS.unicodedata.name(ch, "").startswith(("CJK", "HANGUL", "ARABIC")) for ch in s["text"]
                       if ch.isalpha() and not any(ch in (q.champion or "") for q in rep.players)), s["text"]


# ================================================================ S2b：macOS 自动选标准声音
MAC_FULL = """Albert              en_US    # Hello! My name is Albert.
Bad News            en_US    # Hello! My name is Bad News.
Bells               en_US    # Hello! My name is Bells.
Daniel              en_GB    # Hello! My name is Daniel.
Eddy (Chinese (China mainland)) zh_CN    # 你好！我叫Eddy。
Eddy (English (US)) en_US    # Hello! My name is Eddy.
Flo (Chinese (Taiwan)) zh_TW    # 你好！我叫Flo。
Grandma (English (US)) en_US    # Hello! My name is Grandma.
Meijia              zh_TW    # 你好，我叫美佳。
Sinji               zh_HK    # 你好，我叫善怡。
Zarvox              en_US    # Hello! My name is Zarvox.
"""


def test_mac_auto_voice_ranking():
    vs = tts.SayEngine.parse(MAC_FULL)
    assert tts.pick(vs, "zh").name == "Meijia"                      # 没有 Tingting：Meijia，不是 Eddy
    assert tts.pick(vs, "en").name == "Daniel"                      # 没有 Samantha / Alex：标准声音优先于趣味声音
    alex = tts.Voice("Alex", "Alex", "en-US", "say")
    assert tts.pick(vs + [alex], "en").name == "Alex"
    only_fun = [v for v in vs if v.name in ("Albert", "Zarvox", "Eddy (English (US))")]
    assert tts.pick(only_fun, "en").name == "Eddy (English (US))"   # 实在没别的：家族声音也比 Albert / Zarvox 强
    assert tts.pick(vs, "en", "Zarvox").name == "Zarvox"            # 自己在设置里选的照用


def test_voice_list_errors_are_not_cached():
    class Flaky(tts.Engine):
        name = "flaky-test"
        n = 0

        def voices(self):
            Flaky.n += 1
            if Flaky.n == 1:
                raise OSError("busy")
            return [tts.Voice("a", "A", "en-US", "flaky-test")]
    tts._voice_cache.pop("flaky-test", None)
    e = Flaky()
    assert tts.voices(e) == []
    assert [v.id for v in tts.voices(e)] == ["a"]


# ================================================================ S5："从 Discord 读取"有超时，卡住也不挡播报
def _ready_pipe():
    return T.FakePipe(T.frame(1, {"evt": "READY", "data": {"user": {"id": T.USER, "username": "aod"}}}))


def test_ipc_lookup_that_hangs_returns_within_the_timeout_and_recovers():
    release = threading.Event()

    def hanging(path):                       # Windows：open() 在被占着的管道上一直不返回
        release.wait(10)
        raise OSError("gone")
    t0 = time.monotonic()
    assert V.ipc_user("123456789012345678", opener=hanging, timeout=5.0) == {}
    assert time.monotonic() - t0 < V.IPC_TIMEOUT_S + 0.5                   # 超时上限 2 秒（传更大的也不行）
    t0 = time.monotonic()
    assert V.ipc_user("123456789012345678", opener=lambda p: _ready_pipe()) == {}   # 上一次还卡着：立刻返回
    assert time.monotonic() - t0 < 0.2
    release.set()
    assert _wait_for(lambda: not V._ipc_busy.is_set())
    assert V.ipc_user("123456789012345678", opener=lambda p: _ready_pipe()) == {"id": T.USER, "name": "aod"}


def test_hanging_auto_lookup_never_blocks_later_broadcasts(monkeypatch):
    release = threading.Event()
    real = V.ipc_user

    def hanging(path):
        release.wait(10)
        raise OSError("gone")
    monkeypatch.setattr(V, "ipc_user", lambda cid, timeout=V.IPC_TIMEOUT_S, opener=None: real(cid, timeout, opener=hanging))
    vc = T.cast({"voice_user_id": ""})
    t0 = time.monotonic()
    assert vc.run(T.rift(8, win=True)) == "no_user"
    assert time.monotonic() - t0 < V.IPC_TIMEOUT_S + 1.0 and not vc.running
    vc.state["t_last"] = 0.0
    assert vc.view({"voice_user_id": T.USER}).run(T.rift(7, win=True)) == "ok"      # 锁已经放了：下一局照常播
    release.set()
    _wait_for(lambda: not V._ipc_busy.is_set())


# ================================================================ S6：认领带上服务器（中转按 服务器 + 频道 + 对局 核对）
def test_claim_sends_the_guild_of_the_voice_channel(monkeypatch):
    from seamstress import discord_bot as D
    seen = []
    real = D.voice_claim

    def fake(relay, token, ch, match_id, timeout=4.0, session=None, guild_id=""):
        seen.append((ch, guild_id))
        return True
    monkeypatch.setattr(D, "voice_claim", fake)
    monkeypatch.setattr(T.FakeGuild, "id", 444455556666777788, raising=False)
    lib = T.lib_with()
    vc = T.cast({"party_relay": "https://relay.example.workers.dev"}, lib=lib)
    vc.caps = lambda relay: {"voice": True}
    assert vc.run(T.rift(8, win=True)) == "ok"
    assert seen == [("777", "444455556666777788")]
    assert V._call_claim(lambda ch: ch, "1", "2") == "1"                      # 只收一个参数的旧 claim 照常能用

    class R:
        status_code = 200

        def json(self):
            return {"ok": True, "speak": True}

    class S:
        calls = []

        def post(self, url, **kw):
            S.calls.append(kw)
            return R()
    assert real("https://r.example", "tok", "456789012345678901", "42", session=S(), guild_id="444455556666777788")
    assert S.calls[-1]["json"]["guild_id"] == "444455556666777788"
    real("https://r.example", "tok", "456789012345678901", "42", session=S(), guild_id="nope")
    assert "guild_id" not in S.calls[-1]["json"]
