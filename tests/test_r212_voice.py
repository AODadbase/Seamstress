"""R212（2.1.2）赛后语音播报：台词（voice_script）、系统语音适配（tts，假引擎）、Discord 语音流程（voice，假 discord 模块 /
假网关 / 假语音客户端）、本机 Discord 客户端读用户 ID（假 IPC）、设置默认值与清洗、打包。全部离线：不连 Discord、不调系统语音。"""
from __future__ import annotations

import array
import asyncio
import io
import json
import math
import os
import shutil
import re
import struct
import subprocess
import sys
import threading
import time
import types
import wave

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ws3_games as G  # noqa: E402
from seamstress import commentary as C, config as config_mod, postgame as P, tts, voice as V, voice_script as VS  # noqa: E402
from tests import r210_sim as SIM  # noqa: E402

TOKEN = "MTA4NjE2MjQ1MTQ2NzY0MDg2Mg." + "G" * 6 + "." + "x" * 27
USER = "234567890123456789"


@pytest.fixture(autouse=True)
def _no_history():
    C.set_history(None)
    yield
    C.set_history(None)


def rift(seed=3, win=None):
    g = SIM.simulate(seed=seed, v5=True, win100=win)
    rep = P.parse(g["eog"])
    P.attach_match(rep, {"match": g["match"], "timeline": g["timeline"], "rank": None})
    P.assign_titles(rep)
    return rep


def other(seed, mode):
    rep = G.game(seed, mode)
    P.assign_titles(rep)
    return rep


def games():
    out = [("sr", rift(s)) for s in range(1, 9)]
    out += [("aram", other(s, "ARAM")) for s in range(1, 6)]
    out += [("arena", other(s, "CHERRY")) for s in range(1, 6)]
    return out


@pytest.fixture(scope="module")
def reps():
    return games()


CONNECTIVE = ("open", "mvp", "roast", "roast2", "weak", "dragged", "close", "team")


# ================================================================ 串场词文件
def test_lines_file_is_valid_and_big_enough():
    lines = VS.load_lines()
    raw = json.load(open(os.path.join(ROOT, "seamstress", "voice_lines.json"), encoding="utf-8"))
    assert len(lines) == len(raw) and len({ln["id"] for ln in raw}) == len(raw)
    assert all(VS.valid_line(ln) == "" for ln in raw)
    for lg in ("zh", "en"):
        assert len({ln[lg] for ln in lines}) >= 20                           # ≥ 20 句串场词 / 语言
    for slot in ("open", "mvp", "roast", "dragged", "title", "team", "close"):
        assert len([ln for ln in lines if ln["slot"] == slot]) >= 5, slot
    for res in ("win", "loss"):
        assert len([ln for ln in lines if ln["slot"] == "open" and ln["result"] in (res, "any")]) >= 10


def test_lines_respect_mode_vocabulary_and_tone():
    for ln in VS.load_lines():
        txt = ln["zh"] + " " + ln["en"]
        assert not VS.has_score_words(txt), ln["id"]
        if ln["mode"] in ("aram", "arena", "not_arena", "any") and ln["mode"] != "sr":
            sr = C.sr_worded(ln["zh"], ln["en"]) or "峡谷" in ln["zh"] or re.search(r"\bRift\b", ln["en"])
            assert not sr or ln["mode"] == "sr", ln["id"]
        if ln["mode"] in ("arena", "any"):
            assert not VS.ARENA_COUNT_ZH.search(ln["zh"]) and not VS.ARENA_COUNT_EN.search(ln["en"]), ln["id"]
        # 不幼稚、不像机器写的
        assert not re.search(r"让我们|总而言之|值得一提|小可爱|宝宝|哈哈|～|~", ln["zh"]), ln["id"]
        assert not re.search(r"let's dive|in conclusion|it's worth noting|delve|!!|lol\b", ln["en"], re.I), ln["id"]
        assert len(ln["zh"]) <= 24 and len(ln["en"]) <= 48, ln["id"]


def test_mode_filter():
    sr_line = {"id": "x", "slot": "open", "result": "any", "mode": "any", "zh": "峡谷见。", "en": "See you."}
    assert VS.mode_ok(sr_line, "sr") and not VS.mode_ok(sr_line, "aram") and not VS.mode_ok(sr_line, "arena")
    duo = {"id": "y", "slot": "open", "result": "any", "mode": "any", "zh": "你们俩辛苦了。", "en": "Nice."}
    assert VS.mode_ok(duo, "sr") and not VS.mode_ok(duo, "arena")
    nexus = {"id": "z", "slot": "open", "result": "any", "mode": "not_arena", "zh": "水晶炸了。", "en": "Nexus down."}
    assert VS.mode_ok(nexus, "aram") and not VS.mode_ok(nexus, "arena")


# ================================================================ 名字
@pytest.mark.parametrize("name,champ,lang,want", [
    ("AOD#NA1", "亚索", "zh", "AOD"),
    ("xX_Faker_Xx", "Ahri", "en", "xX Faker Xx"),
    ("🔥缝纫机🔥", "格温", "zh", "缝纫机"),
    ("★彡", "阿狸", "zh", "阿狸"),
    ("123456", "Lux", "en", "Lux"),
    ("@everyone", "Lux", "en", "Lux"),
    ("a", "Garen", "en", "Garen"),
    ("这个名字实在是太长了念不完吧", "盖伦", "zh", "盖伦"),
    ("<@123> hi", "Lux", "en", "hi"),
])
def test_speakable_names(name, champ, lang, want):
    assert VS.speakable(name, champ, lang) == want


def test_who_skips_champion_when_name_falls_back():
    p = types.SimpleNamespace(name="★", champion="阿狸")
    assert VS.who(p, "zh") == "阿狸"
    p = types.SimpleNamespace(name="AOD", champion="阿狸")
    assert VS.who(p, "zh") == "AOD的阿狸" and VS.who(types.SimpleNamespace(name="AOD", champion="Ahri"), "en") == "AOD on Ahri"


# ================================================================ 时长估计
def test_estimate_rates():
    zh = "一" * 45
    assert abs(VS.estimate(zh, "zh") - 10.0) < 0.01                       # 4.5 字 / 秒
    en = " ".join(["word"] * 27)
    assert abs(VS.estimate(en, "en") - 10.0) < 0.01                       # 2.7 词 / 秒
    assert VS.estimate("一。" * 9, "zh") > VS.estimate("一" * 9, "zh")       # 句号有停顿
    assert VS.estimate(zh, "zh", speed=2.0) == pytest.approx(5.0)


# ================================================================ 台词
def test_script_structure_and_accuracy(reps):
    for kind, rep in reps:
        cs = VS.cast(rep)
        for lang in ("zh", "en"):
            s = VS.build(rep, lang)
            assert s["skip"] == "" and s["text"], (kind, lang)
            txt, kinds = s["text"], [k for k, _t in s["parts"]]
            assert kinds[0] == "open"
            mvp, worst = cs["mvp"], cs["worst"]
            team = (rep.team_comment or {}).get(lang) if not rep.win else ""
            if rep.win:
                assert VS.who(mvp, lang) in txt and kinds.index("mvp") < kinds.index("roast")
                assert P.comment_of(mvp, rep, lang) in txt
            elif team:
                assert team.rstrip("。.") in txt and kinds.index("team") < kinds.index("roast")
            else:
                assert "dragged" in kinds and VS.who(mvp, lang) in txt
                # R212 fix S4：后两名都挨骂时，心疼 MVP 的短评放得下才念
                assert P.comment_of(mvp, rep, lang) in txt or "roast2" in kinds
            wc = P.comment_of(worst, rep, lang)
            assert VS.who(worst, lang) in txt and (wc in txt or VS.has_score_words(wc))   # 带评分类词的短评语音里不念
            assert not VS.has_score_words(txt), txt
            for k, t in s["parts"]:                                             # 串场词：模式用词
                if k in CONNECTIVE and kind != "sr":
                    assert not C.sr_worded(t, t) and "峡谷" not in t and "Rift" not in t, (kind, t)
                if k in CONNECTIVE and kind == "arena":
                    assert not VS.ARENA_COUNT_ZH.search(t) and not VS.ARENA_COUNT_EN.search(t), t
            if kind == "arena":
                me = next(p for p in rep.players if p.me)
                if me.place:
                    assert s["parts"][0][1]                                     # 开场可以带名次
            ids = list(s["ids"].values())
            assert len(ids) == len(set(ids))


def test_script_duration_window(reps):
    for kind, rep in reps:
        for lang in ("zh", "en"):
            s = VS.build(rep, lang)
            assert VS.MIN_S <= s["est"] <= VS.MAX_S, (kind, lang, s["est"], s["text"])
            assert s["est"] == pytest.approx(VS.estimate(s["text"], lang), abs=0.6)


def test_script_tighter_budget_drops_optional_parts(reps):
    _k, rep = reps[0]
    full = VS.build(rep, "zh")
    short = VS.build(rep, "zh", budget_s=9.0)
    assert short["est"] <= full["est"] and {k for k, _ in short["parts"]} <= {k for k, _ in full["parts"]}
    assert {"open", "roast_line"} <= {k for k, _ in short["parts"]}                   # 主角那几句不去


def test_script_is_deterministic_and_varies_between_games(reps):
    for _k, rep in reps[:4]:
        assert VS.build(rep, "zh")["text"] == VS.build(rep, "zh")["text"]
    openers = {VS.build(rep, "zh")["parts"][0][1] for _k, rep in reps}
    assert len(openers) >= 5


def test_recent_openers_are_avoided(tmp_path):
    C.set_history(str(tmp_path / "commentary_history.json"))
    seen = []
    for i in range(6):
        rep = rift(11, win=True)
        rep.game_id = 9000 + i
        s = VS.build(rep, "zh")
        seen.append(s["ids"]["voice|open"])
        VS.remember(rep, s)
        assert VS.build(rep, "zh")["text"] == s["text"]                     # 同一局重算不换句
    assert len(set(seen)) == 6                                              # 6 局连赢：开场白各不相同


def test_unrated_games_are_skipped():
    rep = rift(4)
    rep.score8 = dict(rep.score8, remake=True)
    assert VS.build(rep, "zh")["skip"] == "remake"
    rep = rift(4)
    rep.mode = "PRACTICETOOL"
    assert VS.build(rep, "zh")["skip"] == "mode"
    rep = rift(4)
    rep.score8 = dict(rep.score8, unrated=True)
    assert VS.build(rep, "en")["skip"] == "unrated"


def test_whole_team_bad_uses_the_team_line():
    rep = rift(6, win=False)
    rep.team_comment = {"zh": "这把没有人是无辜的。", "en": "Nobody here is innocent.", "id": "tr-all-bad-01"}
    s = VS.build(rep, "zh")
    kinds = [k for k, _ in s["parts"]]
    assert kinds[:2] == ["open", "team"] and "这把没有人是无辜的。" in s["text"] and "roast" in kinds


def test_weakest_with_a_normal_comment_is_not_roasted():
    rep = rift(7, win=True)
    worst = VS.cast(rep)["worst"]
    rep.comments["meta"][worst.key]["band"] = "top"
    s = VS.build(rep, "zh")
    weak = [t for k, t in s["parts"] if k == "roast"][0]
    assert any(weak == ln["zh"].format(who=VS.who(worst, "zh")) for ln in VS.load_lines() if ln["slot"] == "weak")


# ================================================================ 语音合成（假引擎）
def sine_wav(seconds: float, rate: int = 22050, ch: int = 1, amp: float = 0.3) -> bytes:
    n = int(seconds * rate)
    a = array.array("h", (int(amp * 32767 * math.sin(i * 2 * math.pi * 220 / rate)) for i in range(n) for _c in range(ch)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())
    return buf.getvalue()


class FakeEngine(tts.Engine):
    """念多快：中文 cps 字 / 秒、英文 wps 词 / 秒；可以指定某些声音合成失败。"""
    name = "fake"

    def __init__(self, vs=None, cps=4.5, wps=2.7, fail=()):
        self.vs = vs if vs is not None else [tts.Voice("zh1", "Huihui", "zh-CN", "fake"), tts.Voice("en1", "Zira", "en-US", "fake")]
        self.cps, self.wps, self.fail = cps, wps, set(fail)
        self.calls = []

    def available(self):
        return True

    def voices(self):
        return list(self.vs)

    def synth(self, text, voice, rate=0):
        self.calls.append((text, voice.id, rate))
        if voice.id in self.fail:
            raise RuntimeError("boom")
        if tts.lang_group(voice.lang) == "zh":
            sec = VS.estimate(text, "zh") * 4.5 / self.cps
        else:
            sec = VS.estimate(text, "en") * 2.7 / self.wps
        return sine_wav(sec / (1 + 0.08 * rate), 22050)


def test_to_pcm48_format_volume_and_padding():
    pcm = tts.to_pcm48(sine_wav(1.0, 22050), volume=1.0)
    secs = tts.pcm_seconds(pcm)
    assert secs == pytest.approx(1.0 + tts.LEAD_S + tts.TAIL_S, abs=0.01)
    a = array.array("h")
    a.frombytes(pcm)
    assert a[0::2] == a[1::2]                                                 # 双声道相同
    peak = max(abs(x) for x in a)
    assert abs(peak / 32767 - tts.PEAK) < 0.02                                 # 峰值归一化
    half = array.array("h")
    half.frombytes(tts.to_pcm48(sine_wav(1.0, 22050), volume=0.5))
    assert abs(max(abs(x) for x in half) / peak - 0.5) < 0.02
    lead = int(tts.RATE * tts.LEAD_S) * 2
    assert not any(a[:lead])                                                  # 开头留白
    st = tts.to_pcm48(sine_wav(0.5, 48000, ch=2))
    assert tts.pcm_seconds(st) == pytest.approx(0.5 + tts.LEAD_S + tts.TAIL_S, abs=0.01)


def test_resample_without_audioop(monkeypatch):
    monkeypatch.setattr(tts, "_audioop", lambda: None)
    pcm = tts.to_pcm48(sine_wav(0.5, 22050), volume=0.8)
    assert tts.pcm_seconds(pcm) == pytest.approx(0.5 + tts.LEAD_S + tts.TAIL_S, abs=0.01)


def test_read_wav_rejects_8_bit():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(8000)
        w.writeframes(b"\x80" * 100)
    with pytest.raises(ValueError):
        tts.read_wav(buf.getvalue())


def test_pick_voice_prefers_mandarin_and_respects_language():
    vs = [tts.Voice("hk", "Sinji", "zh-HK", "x"), tts.Voice("tw", "Meijia", "zh-TW", "x"), tts.Voice("cn", "Tingting", "zh-CN", "x"),
          tts.Voice("us", "Samantha", "en-US", "x")]
    assert tts.pick(vs, "zh").id == "cn"
    assert tts.pick(vs, "zh", "tw").id == "tw"
    assert tts.pick(vs, "zh", "us").id == "cn"                                # 选了英文声音但台词是中文 → 不用它
    assert tts.pick(vs, "en").id == "us"
    assert tts.pick([v for v in vs if v.id == "us"], "zh") is None


def test_say_voice_list_parsing():
    out = ("Samantha            en_US    # Hello! My name is Samantha.\n"
           "Tingting            zh_CN    # 你好！我叫婷婷。\n"
           "Eddy (Chinese (China mainland)) zh_CN    # 你好！我叫Eddy。\n"
           "garbage line\n")
    vs = tts.SayEngine.parse(out)
    assert [(v.id, v.lang) for v in vs] == [("Samantha", "en-US"), ("Tingting", "zh-CN"), ("Eddy (Chinese (China mainland))", "zh-CN")]


def test_engine_detection_never_raises(monkeypatch):
    class Broken(tts.Engine):
        def available(self):
            raise RuntimeError("x")
    monkeypatch.setattr(tts, "ENGINES", (Broken,))
    assert tts.engine() is None and tts.voices(None) == []


# ================================================================ 假 discord 模块
class FakePerms:
    def __init__(self, connect=True, speak=True):
        self.connect, self.speak = connect, speak


class FakeVC:
    def __init__(self, lib, play_s=0.05, play_err=None, hang=False):
        self.lib, self.play_s, self.play_err, self.hang = lib, play_s, play_err, hang
        self._connection = types.SimpleNamespace(dave_protocol_version=1, can_encrypt=True)

    def play(self, source, after=None):
        self.lib.log.append(("play", len(source.stream.getvalue())))
        if self.hang:
            return
        threading.Timer(self.play_s, lambda: after(self.play_err)).start()

    def stop(self):
        self.lib.log.append(("stop",))

    async def disconnect(self, force=False):
        self.lib.log.append(("leave",))


class FakeChannel:
    def __init__(self, lib, cid=555, perms=None, connect_hang=False, connect_err=None):
        self.lib, self.id, self.perms = lib, cid, perms or FakePerms()
        self.connect_hang, self.connect_err = connect_hang, connect_err

    def permissions_for(self, member):
        return self.perms

    async def connect(self, timeout=30.0, reconnect=True, self_deaf=False, **kw):
        self.lib.log.append(("join", self.id, self_deaf, reconnect))
        if self.connect_hang:
            await asyncio.sleep(3600)
        if self.connect_err:
            raise self.connect_err
        return self.lib.vc


class FakeGuild:
    def __init__(self, states):
        self.states = states
        self.me = object()

    def _voice_state_for(self, uid):
        ch = self.states.get(uid)
        return types.SimpleNamespace(channel=ch) if ch is not None else None


class FakeIntents:
    @classmethod
    def none(cls):
        return cls()


class FakeLoginFailure(Exception):
    pass


def make_lib(guilds=None, ready=True, bad_token=False, vc=None, opus=True):
    lib = types.SimpleNamespace(log=[], Intents=FakeIntents, LoginFailure=FakeLoginFailure)
    lib.vc = vc or FakeVC(lib)
    lib.opus = types.SimpleNamespace(is_loaded=lambda: opus, load_opus=lambda p: None)

    class PCMAudio:
        def __init__(self, stream):
            self.stream = stream
    lib.PCMAudio = PCMAudio

    class Client:
        def __init__(self, intents=None):
            lib.log.append(("client", bool(intents.guilds), bool(intents.voice_states)))
            self._ready = asyncio.Event()
            self._closed = asyncio.Event()
            self.guilds = []
            self.user = types.SimpleNamespace(id=999)

        async def start(self, token):
            lib.log.append(("login", token))
            if bad_token:
                raise FakeLoginFailure("bad")
            if ready:
                if guilds is not None:
                    self.guilds = guilds
                self._ready.set()
            await self._closed.wait()

        async def wait_until_ready(self):
            await self._ready.wait()

        async def close(self):
            lib.log.append(("close",))
            self._closed.set()
    lib.Client = Client
    return lib


def run_session(lib, seconds=0.1, deadline_s=5.0):
    return V.broadcast(TOKEN, int(USER), b"\0" * 3840, seconds, time.monotonic() + deadline_s, lib=lib)


def lib_with(**kw):
    lib = make_lib(**{k: v for k, v in kw.items() if k in ("ready", "bad_token", "opus")})
    ch = FakeChannel(lib, 777, perms=kw.get("perms"), connect_hang=kw.get("connect_hang", False), connect_err=kw.get("connect_err"))
    states = {} if kw.get("absent") else {int(USER): ch}
    if kw.get("busy"):
        states[999] = FakeChannel(lib, 888)
    guilds = [FakeGuild(states)]
    lib.vc = FakeVC(lib, play_err=kw.get("play_err"), hang=kw.get("hang", False))
    orig = lib.Client

    class Client(orig):
        async def start(self, token):
            if kw.get("ready", True) and not kw.get("bad_token"):
                self.guilds = guilds
            await orig.start(self, token)
    lib.Client = Client
    return lib


def test_session_joins_plays_and_leaves():
    lib = lib_with()
    assert run_session(lib) == "ok"
    names = [e[0] for e in lib.log]
    assert names == ["client", "login", "join", "play", "leave", "close"]
    assert lib.log[0] == ("client", True, True)                              # 只要 GUILDS + GUILD_VOICE_STATES
    assert lib.log[2] == ("join", 777, True, False)                          # 闭麦进频道、不自动重连
    assert lib.log[3] == ("play", 3840)


@pytest.mark.parametrize("kw,code", [
    ({"absent": True}, "not_in_voice"),
    ({"busy": True}, "busy"),
    ({"perms": FakePerms(connect=True, speak=False)}, "no_permission"),
    ({"bad_token": True}, "bad_token"),
    ({"connect_err": RuntimeError("4017")}, "connect_failed"),
    ({"play_err": RuntimeError("x")}, "play_failed"),
    ({"opus": False}, "no_opus"),
])
def test_session_failures_are_reported_and_cleaned_up(kw, code, monkeypatch):
    monkeypatch.setattr(V, "_opus_candidates", lambda: [])
    lib = lib_with(**kw)
    assert run_session(lib) == code
    names = [e[0] for e in lib.log]
    if code != "no_opus":
        assert names[-1] == "close"                                          # 网关连接总是关掉
    else:
        assert names == []                                                   # 没有编码库：根本不连
    if code in ("not_in_voice", "busy", "no_permission", "bad_token"):
        assert "join" not in names
    if code == "play_failed":
        assert "leave" in names


def test_session_timeouts_respect_the_deadline(monkeypatch):
    monkeypatch.setattr(V, "READY_S", 0.3)
    lib = lib_with(ready=False)
    t = time.monotonic()
    assert run_session(lib) == "timeout" and time.monotonic() - t < 2.0
    lib = lib_with(connect_hang=True)
    monkeypatch.setattr(V, "CONNECT_S", 0.3)
    t = time.monotonic()
    assert run_session(lib) == "timeout" and time.monotonic() - t < 2.0
    lib = lib_with(hang=True)                                                 # 放了但 after 永远不来：按时长 + 3 秒或截止时刻收
    t = time.monotonic()
    assert run_session(lib, seconds=0.1, deadline_s=1.5) == "timeout" and time.monotonic() - t < 2.5
    assert ("leave",) in lib.log and ("close",) in lib.log


def test_real_discord_py_has_the_api_we_use():
    """CI 装着 discord.py（requirements.txt）：核对我们用到的接口都在（接口变了会在这里先坏，而不是在用户那里）。"""
    discord = pytest.importorskip("discord")
    import inspect
    assert tuple(int(x) for x in re.findall(r"\d+", discord.__version__)[:2]) >= (2, 7)
    it = discord.Intents.none()
    it.guilds = True
    it.voice_states = True
    assert it.guilds and it.voice_states and not it.members and not it.message_content and not it.presences
    for name in ("start", "wait_until_ready", "close"):
        assert inspect.iscoroutinefunction(getattr(discord.Client, name))
    assert issubclass(discord.LoginFailure, Exception) and hasattr(discord, "PCMAudio")
    assert callable(discord.opus.load_opus) and callable(discord.opus.is_loaded)
    sig = inspect.signature(discord.VoiceChannel.connect)
    assert {"timeout", "reconnect", "self_deaf"} <= set(sig.parameters)
    assert hasattr(discord.Guild, "_voice_state_for")
    from discord import voice_state
    assert hasattr(voice_state.VoiceConnectionState, "can_encrypt") and hasattr(voice_state.VoiceConnectionState, "max_dave_protocol_version")
    assert all(V.deps().values()), V.deps()                                  # discord + PyNaCl + davey + libopus（pygame-ce 里那份）


def test_find_channel_falls_back_to_member_voice():
    ch = object()
    g = types.SimpleNamespace(get_member=lambda uid: types.SimpleNamespace(voice=types.SimpleNamespace(channel=ch)))
    assert V.find_channel([g], 1) == (g, ch)
    assert V.find_channel([], 1) == (None, None)


# ================================================================ 本机 Discord 客户端（IPC）
class FakePipe:
    def __init__(self, reply: bytes):
        self.buf = io.BytesIO(reply)
        self.sent = []

    def write(self, b):
        self.sent.append(b)

    def read(self, n):
        b = self.buf.read(n)
        if len(b) < n:
            raise EOFError
        return b

    def close(self):
        pass


def frame(op, d):
    b = json.dumps(d).encode()
    return struct.pack("<II", op, len(b)) + b


def test_ipc_user_reads_the_signed_in_account():
    ready = frame(1, {"cmd": "DISPATCH", "evt": "READY", "data": {"v": 1, "user": {"id": USER, "username": "aod", "global_name": "AOD"}}})
    pipes = []

    def opener(path):
        p = FakePipe(ready)
        pipes.append(p)
        return p
    assert V.ipc_user("123456789012345678", opener=opener) == {"id": USER, "name": "AOD"}
    op, n = struct.unpack("<II", pipes[0].sent[0][:8])
    hello = json.loads(pipes[0].sent[0][8:8 + n])
    assert op == 0 and hello["v"] == 1 and hello["client_id"] == "123456789012345678"


def test_ipc_user_handles_errors():
    close = frame(2, {"code": 4000, "message": "Invalid Client ID"})
    assert V.ipc_user("123456789012345678", opener=lambda p: FakePipe(close)) == {}
    assert V.ipc_user("not-an-id", opener=lambda p: FakePipe(b"")) == {}

    def nothing(path):
        raise FileNotFoundError(path)
    assert V.ipc_user("123456789012345678", opener=nothing, timeout=0.5) == {}


@pytest.mark.skipif(sys.platform == "win32", reason="Unix socket")
def test_ipc_user_over_a_real_unix_socket(tmp_path, monkeypatch):
    import socket
    import tempfile
    short = tempfile.mkdtemp(prefix="sq", dir="/tmp")                          # macOS: AF_UNIX paths are capped at ~104 bytes
    path = os.path.join(short, "discord-ipc-0")
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)

    def serve():
        c, _ = srv.accept()
        hdr = c.recv(8)
        _op, n = struct.unpack("<II", hdr)
        c.recv(n)
        c.sendall(frame(1, {"evt": "READY", "data": {"user": {"id": USER, "username": "aod"}}}))
        time.sleep(0.2)
        c.close()
    th = threading.Thread(target=serve, daemon=True)
    th.start()
    for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", short)
    try:
        assert V.ipc_user("123456789012345678") == {"id": USER, "name": "aod"}
    finally:
        srv.close()
        shutil.rmtree(short, ignore_errors=True)


def test_app_id_from_token():
    assert V.app_id_from_token(TOKEN) == "1086162451467640862"
    assert V.app_id_from_token("garbage") == ""


# ================================================================ 设置
def test_settings_defaults_and_cleaning(tmp_path, monkeypatch):
    d = config_mod.DEFAULT_GENERAL
    assert d["voice_enabled"] is False and d["voice_when"] == "both" and d["voice_lang"] == "auto"
    assert d["voice_volume"] == 0.8 and d["voice_user_id"] == "" and d["voice_name"] == ""
    assert set(config_mod.NEW_GENERAL_KEYS_2_1_2) <= set(config_mod.SETTINGS_GENERAL_KEYS)
    monkeypatch.setattr(config_mod, "app_dir", lambda: str(tmp_path))
    (tmp_path / "settings.json").write_text(json.dumps({"general": {"language": "zh"}}), encoding="utf-8")
    cfg = config_mod.load(str(tmp_path / "config.toml"))                     # 旧设置文件没有这些键 → 默认值
    assert cfg.general["voice_enabled"] is False and cfg.general["voice_volume"] == 0.8
    config_mod.save_settings(cfg, {"voice_volume": 7, "voice_when": "sometimes", "voice_lang": "fr", "voice_user_id": f" {USER} ",
                                   "voice_enabled": 1})
    g = cfg.general
    assert g["voice_volume"] == 1.0 and g["voice_when"] == "both" and g["voice_lang"] == "auto"
    assert g["voice_user_id"] == USER and g["voice_enabled"] is True
    s = V.settings({"voice_volume": "x", "voice_when": "win"})
    assert s["volume"] == 0.8 and s["when"] == "win" and s["on"] is False


def test_script_language(monkeypatch):
    zh = [tts.Voice("zh1", "Huihui", "zh-CN", "x")]
    en = [tts.Voice("en1", "Zira", "en-US", "x")]
    assert V.script_lang({"language": "zh"}, zh + en) == ("zh", "")
    assert V.script_lang({"language": "en"}, zh + en) == ("en", "")
    assert V.script_lang({"language": "ja"}, zh + en) == ("en", "")
    assert V.script_lang({"language": "zh"}, en) == ("en", "no_zh")          # 没有中文声音 → 英文，并说明
    assert V.script_lang({"language": "zh", "voice_lang": "zh"}, en) == ("zh", "")   # 明确要中文：不偷偷换


# ================================================================ 编排（VoiceCast）
def cast(general=None, engine=None, lib=None, saved=None):
    g = {"language": "zh", "voice_enabled": True, "voice_user_id": USER, "discord_bot_token": TOKEN, "voice_volume": 0.8}
    g.update(general or {})
    cfg = types.SimpleNamespace(general=g)
    return V.VoiceCast(cfg, lib=lib if lib is not None else lib_with(), engine=engine or FakeEngine(),
                       save=(lambda d: saved.update(d)) if saved is not None else None)


def test_after_game_end_to_end(tmp_path):
    C.set_history(str(tmp_path / "h.json"))
    vc = cast()
    rep = rift(8, win=True)
    th = vc.after_game(rep)
    assert th is not None
    th.join(10)
    last = vc.last
    assert last["code"] == "ok" and last["game_id"] == rep.game_id and VS.MIN_S - 1 <= last["seconds"] <= VS.MAX_S
    assert VS.build(rep, "zh")["text"] == last["text"]
    assert C._history.last(rep.game_id + 1, "voice|open")                    # 播出去了才记进历史
    names = [e[0] for e in vc.lib.log]
    assert names[-4:] == ["join", "play", "leave", "close"]


def test_after_game_respects_switch_and_filters():
    rep = rift(8, win=True)
    assert cast({"voice_enabled": False}).after_game(rep) is None
    assert cast({"voice_when": "loss"}).after_game(rep) is None
    assert cast({"voice_when": "win"}).wanted(rep) == ""
    rep.score8 = dict(rep.score8, remake=True)
    assert cast().after_game(rep) is None


def test_run_failures_are_isolated(tmp_path):
    rep = rift(8, win=True)
    assert cast({"discord_bot_token": ""}).run(rep) == "no_token"
    assert cast(engine=FakeEngine(vs=[])).run(rep) == "no_voice"
    assert cast(engine=FakeEngine(fail={"zh1"})).run(rep) == "tts_failed"
    vc = cast(lib=lib_with(absent=True))
    assert vc.run(rep) == "not_in_voice" and vc.last["code"] == "not_in_voice"
    assert vc.run(rep) == "too_soon"                                          # 两次之间至少隔 MIN_GAP_S


def test_failing_voice_falls_back_to_the_next_voice_of_the_same_language():
    eng = FakeEngine(vs=[tts.Voice("zh1", "OneCore Huihui", "zh-CN", "fake"), tts.Voice("zh2", "Huihui Desktop", "zh-CN", "fake")],
                     fail={"zh1"})
    vc = cast(engine=eng)
    assert vc.run(rift(8, win=True)) == "ok"
    assert {c[1] for c in eng.calls} == {"zh1", "zh2"}


def test_missing_user_id_is_learned_from_the_discord_client(monkeypatch):
    saved = {}
    monkeypatch.setattr(V, "ipc_user", lambda cid, timeout=2.0, opener=None: {"id": USER, "name": "AOD"} if cid else {})
    vc = cast({"voice_user_id": ""}, saved=saved)
    assert vc.run(rift(8, win=True)) == "ok" and saved == {"voice_user_id": USER}
    monkeypatch.setattr(V, "ipc_user", lambda cid, timeout=2.0, opener=None: {})
    assert cast({"voice_user_id": ""}).run(rift(8, win=True)) == "no_user"


def test_long_clip_is_rebuilt_shorter():
    eng = FakeEngine(cps=2.6, wps=1.6)                                       # 这个声音念得很慢
    vc = cast(engine=eng)
    script, clip = vc.make_clip(rift(8, win=True), "zh", eng, eng.vs[0], 0.8)
    assert clip.seconds <= VS.MAX_S + 0.5
    assert len(eng.calls) >= 2                                               # 量出来太长 → 重排 / 加快
    assert vc.speed["zh1"] < 1.0                                             # 记住了这个声音偏慢


def test_concurrent_runs_are_refused():
    vc = cast()
    vc.lock.acquire()
    try:
        assert vc.run(rift(8, win=True)) == "running"
    finally:
        vc.lock.release()


def test_stagger_follows_the_peer_order():
    vc = cast()
    rep = rift(8, win=True)
    me = next(p for p in rep.players if p.me)
    rep.peers = {"aaa", me.key, "zzz"}
    assert vc._stagger(rep) == sorted(rep.peers).index(me.key) * V.STAGGER_S
    rep.peers = None
    assert vc._stagger(rep) == 0.0


def test_status_names_what_is_missing():
    st = cast({"discord_bot_token": "", "voice_user_id": ""}, engine=FakeEngine(vs=[tts.Voice("en1", "Zira", "en-US", "x")])).status()
    assert set(st["missing"]) == {"token", "user"} and not st["ready"] and st["no_zh"] and st["lang"] == "en"
    assert st["lang_note"] == "no_zh"
    st = cast(engine=FakeEngine(vs=[])).status()
    assert st["missing"] == ["voice"]
    st = cast().status()
    assert st["ready"] and st["voice"]["name"] == "Huihui" and st["lang"] == "zh"
    assert st["invite_perms"] & (1 << 20) and st["invite_perms"] & (1 << 21)           # 连接 + 说话


def test_status_reports_missing_components(monkeypatch):
    vc = V.VoiceCast(types.SimpleNamespace(general={"voice_enabled": True, "voice_user_id": USER, "discord_bot_token": TOKEN}),
                     engine=FakeEngine())
    monkeypatch.setattr(V, "deps", lambda: {"discord": True, "nacl": True, "davey": False, "opus": True})
    st = vc.status()
    assert "deps" in st["missing"] and not st["ready"]
    assert vc.run(rift(8, win=True)) == "no_deps"


def test_deps_never_raise_without_the_libraries(monkeypatch):
    for m in ("discord", "nacl", "nacl.secret", "davey"):
        monkeypatch.setitem(sys.modules, m, None)
    assert V.deps() == {"discord": False, "nacl": False, "davey": False, "opus": False}
    assert V.broadcast(TOKEN, USER, b"", 0.1, time.monotonic() + 1) == "no_discord"


def test_preview_and_test_buttons(monkeypatch):
    played = []
    monkeypatch.setattr(tts, "play_local", lambda pcm: played.append(len(pcm)) or True)
    vc = cast()
    r = vc.preview(None)
    assert r["ok"] and r["text"] == V.SAMPLE["zh"] and played
    r = vc.preview(rift(8, win=True))
    assert r["ok"] and r["text"] == VS.build(rift(8, win=True), "zh")["text"]
    assert vc.test(None)["ok"]
    for _ in range(100):
        if vc.last.get("code"):
            break
        time.sleep(0.05)
    assert vc.last["code"] == "ok" and vc.last["text"] == V.SAMPLE["zh"]


def test_view_uses_unsaved_settings_and_shares_state():
    vc = cast({"voice_user_id": ""})
    v = vc.view({"voice_user_id": USER, "voice_lang": "en", "party_relay": "ignored"})
    assert v.cfg.general["voice_user_id"] == USER and vc.cfg.general["voice_user_id"] == ""
    assert "party_relay" not in v.cfg.general or v.cfg.general.get("party_relay") == vc.cfg.general.get("party_relay")
    assert v.status()["lang"] == "en"
    assert v.run(rift(8, win=True)) == "ok" and vc.last["code"] == "ok"      # 结果写在共享状态里
    assert vc.view(None) is vc


def test_voice_api(monkeypatch):
    from seamstress import app as A
    vc = cast()
    pg = types.SimpleNamespace(last=None)
    st = A.voice_api(vc, pg, "voice_status", {"general": {"voice_user_id": ""}})
    assert "user" in st["missing"]
    assert A.voice_api(None, pg, "voice_status", {})["error"] == "unavailable"
    monkeypatch.setattr(V, "ipc_user", lambda cid, timeout=2.0, opener=None: {"id": USER, "name": "AOD"})
    assert A.voice_api(vc, pg, "voice_detect_user", {}) == {"ok": True, "id": USER, "name": "AOD"}
    assert {"voice_status", "voice_preview", "voice_test", "voice_detect_user"} <= set(A.VOICE_APIS)     # R214 加了 AI 版的两个


def test_postgame_starts_voice_and_survives_its_errors(tmp_path):
    pg = P.PostGame(types.SimpleNamespace(general={}), str(tmp_path / "hof.json"))
    calls = []

    class Boom:
        def after_game(self, rep):
            calls.append(rep.game_id)
            raise RuntimeError("voice broke")
    pg.voice = Boom()
    g = SIM.simulate(seed=9, v5=True)
    rep = pg.handle(g["eog"], live={"match": g["match"], "timeline": g["timeline"]})
    assert rep is not None and calls == [rep.game_id] and pg.last is rep


def test_invite_link_with_voice_permissions():
    from seamstress import discord_bot as D
    url = D.invite_url("123456789012345678", V.INVITE_PERMS)
    perms = int(re.search(r"permissions=(\d+)", url).group(1))
    assert perms & 1048576 and perms & 2097152 and perms & D.INVITE_PERMS == D.INVITE_PERMS
    assert D.invite_url("123456789012345678").endswith(f"permissions={D.INVITE_PERMS}")


# ================================================================ 打包 / 懒加载
def test_voice_modules_import_without_discord():
    code = ("import sys; sys.modules['discord'] = None; sys.modules['nacl'] = None; sys.modules['davey'] = None\n"
            "import seamstress.voice, seamstress.tts, seamstress.voice_script, seamstress.app\n"
            "print('ok')")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr
    code = "import sys, seamstress.voice, seamstress.tts, seamstress.voice_script; print('discord' in sys.modules)"
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.stdout.strip() == "False"


def test_specs_ship_voice_files():
    from test_packaging import SPECS, run_spec
    for name, path in SPECS.items():
        spec = run_spec(path)
        dests = {(os.path.relpath(src, ROOT).replace(os.sep, "/"), to) for src, to in spec["datas"]}
        assert ("seamstress/voice_lines.json", "seamstress") in dests, name
        assert ("packaging/licenses/VOICE-THIRD-PARTY.txt", "licenses") in dests, name
        assert {"discord", "nacl.secret", "davey"} <= set(spec["hiddenimports"]), name
        lic = open(os.path.join(ROOT, "packaging", "licenses", "VOICE-THIRD-PARTY.txt"), encoding="utf-8").read()
        for word in ("Xiph.Org", "ISC License", "discord.py", "davey", "Apache License"):
            assert word in lic
    import importlib.util
    pg = importlib.util.find_spec("pygame")
    if pg is not None:                                                        # pygame-ce 装着（CI 一定装着）：本平台的 spec 能找到 libopus
        own = SPECS["win"] if sys.platform == "win32" else SPECS["mac"] if sys.platform == "darwin" else None
        if own:
            bins = run_spec(own)["binaries"]
            assert any("opus" in os.path.basename(src).lower() and to == "voice" for src, to in bins)
        assert V._opus_candidates()


# ================================================================ 2026-12-19：进了频道却没声音（davey 0.2 + discord.py 2.7.1）
def test_dave_not_ready_does_not_play_plaintext(monkeypatch):
    """频道要端到端加密、等到时限还没就绪 → 不放（放出去是不加密的声音，客户端直接丢掉），尽快离开，结果 no_e2ee。"""
    monkeypatch.setattr(V, "DAVE_WAIT_S", 0.3)
    lib = lib_with()
    lib.vc._connection = types.SimpleNamespace(dave_protocol_version=1, can_encrypt=False)
    t0 = time.monotonic()
    assert run_session(lib) == "no_e2ee"
    assert time.monotonic() - t0 < 2.0                                      # 不在频道里干坐
    names = [e[0] for e in lib.log]
    assert "play" not in names and names[-2:] == ["leave", "close"]
    assert "no_e2ee" in V.RESULTS


def test_dave_ready_late_still_plays(monkeypatch):
    monkeypatch.setattr(V, "DAVE_WAIT_S", 2.0)
    lib = lib_with()
    conn = types.SimpleNamespace(dave_protocol_version=1, can_encrypt=False)
    lib.vc._connection = conn
    threading.Timer(0.3, lambda: setattr(conn, "can_encrypt", True)).start()
    assert run_session(lib) == "ok"
    assert "play" in [e[0] for e in lib.log]


def test_no_dave_channel_plays_without_waiting():
    lib = lib_with()
    lib.vc._connection = types.SimpleNamespace(dave_protocol_version=0, can_encrypt=False)
    assert run_session(lib) == "ok"


def _fake_davey(with_transition: bool):
    cls = type("DaveSession", (), {"process_commit": lambda self, b: None})
    if with_transition:
        cls.prepare_transition = lambda self, t: None
    return types.SimpleNamespace(DaveSession=cls, __version__="0.2.1" if with_transition else "0.1.7")


def _fake_discord_mod(calls_prepare: bool):
    import types as T
    m = T.ModuleType("fake_voice_state")
    src = ("class VoiceConnectionState:\n"
           "    async def _execute_transition(self, tid):\n"
           + ("        self.dave_session.prepare_transition(tid)\n" if calls_prepare else "        self.x = tid\n"))
    exec(compile(src, "fake_voice_state", "exec"), m.__dict__)
    for v in m.__dict__.values():
        if isinstance(v, type):
            v.__module__ = m.__name__
    return m


def test_davey_ok_by_capability():
    """davey 0.1（没有 prepare_transition）→ 能用；davey 0.2 + 不调 prepare_transition 的 discord.py → 不能用；
    以后 discord.py 调了 → 能用。看字节码，不看版本号。"""
    assert V.davey_ok(_fake_davey(False), [_fake_discord_mod(False)])
    assert not V.davey_ok(_fake_davey(True), [_fake_discord_mod(False)])
    assert V.davey_ok(_fake_davey(True), [_fake_discord_mod(True)])


def test_davey_ok_check_error_does_not_block(monkeypatch):
    """检查本身出错 → 当能用（不把能播的环境误判成缺组件）。"""
    monkeypatch.setattr(V, "_code_names", lambda m: (_ for _ in ()).throw(RuntimeError("boom")))
    assert V.davey_ok(_fake_davey(True), [object()])


def test_installed_davey_works_with_installed_discord():
    """CI 的打包环境（和 pyinstaller 同一个）里装的 davey 必须和 discord.py 配：装成 0.2 这里就红，打不出没声音的安装包。"""
    pytest.importorskip("discord")
    davey = pytest.importorskip("davey")
    import discord.gateway
    import discord.voice_state
    assert V.davey_ok(davey, [discord.gateway, discord.voice_state]), getattr(davey, "__version__", "?")
    req = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read()
    if not V._code_names(discord.voice_state) & {"prepare_transition"}:
        assert re.search(r"^davey==0\.1\.", req, re.M)
