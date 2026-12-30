"""R212 fix: one broadcast per game per voice channel (relay voice claim, card de-dup on old relays), voice only after the
main Discord message, and the claim helper's answers. Offline: fake discord module, fake relay session."""
from __future__ import annotations

import types

from seamstress import commentary as C, discord_bot as D, postgame as P, voice as V
from tests import r210_sim as SIM
from tests.test_r212_voice import USER, cast, rift


def joined(vc) -> bool:
    return any(e[0] == "join" for e in vc.lib.log)


def relay_cast(general=None, voice=True):
    vc = cast(dict({"party_relay": "https://relay.example.workers.dev"}, **(general or {})))
    vc.caps = lambda relay: {"v": 5, "late": True, "voice": voice}
    return vc


def test_the_first_claim_speaks_the_others_stay_silent(monkeypatch, tmp_path):
    C.set_history(str(tmp_path / "h.json"))
    seen = []
    answers = iter([True, False])

    def claim(relay, token, ch, match_id, timeout=4.0, session=None, guild_id=""):
        seen.append((relay, ch, match_id))
        return next(answers)
    monkeypatch.setattr(D, "voice_claim", claim)
    rep = rift(8, win=True)
    a, b = relay_cast(), relay_cast()
    assert a.run(rep) == "ok" and joined(a)
    assert b.run(rep) == "not_first" and not joined(b) and b.last["code"] == "not_first"
    assert seen == [("https://relay.example.workers.dev", "777", str(rep.game_id))] * 2
    names = [e[0] for e in b.lib.log]
    assert names[-1] == "close"                                                # silent, but the gateway is still closed


def test_claim_errors_or_an_old_relay_keep_the_old_behaviour(monkeypatch, tmp_path):
    C.set_history(str(tmp_path / "h.json"))
    monkeypatch.setattr(D, "voice_claim", lambda *a, **k: None)                # relay could not answer → speak
    assert relay_cast().run(rift(8, win=True)) == "ok"

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(D, "voice_claim", boom)
    assert relay_cast().run(rift(9, win=True)) == "ok"
    called = []
    monkeypatch.setattr(D, "voice_claim", lambda *a, **k: called.append(1) or False)
    assert relay_cast(voice=False).run(rift(10, win=True)) == "ok" and not called   # old relay: no claim at all


def test_old_relay_the_card_winner_speaks(monkeypatch, tmp_path):
    C.set_history(str(tmp_path / "h.json"))
    rep = rift(8, win=True)
    rep.report_msg = {"t0": 0, "dup": True}                                   # another client posted this game's card first
    vc = relay_cast(voice=False)
    assert vc.run(rep) == "not_first" and not vc.lib.log                       # skipped before connecting
    rep.report_msg = {"t0": 0, "bot": True}
    assert relay_cast(voice=False).run(rep) == "ok"


def test_test_broadcasts_never_claim(monkeypatch):
    monkeypatch.setattr(D, "voice_claim", lambda *a, **k: False)
    rep = rift(8, win=True)
    rep.report_msg = {"dup": True}
    assert relay_cast().run(rep, test=True) == "ok"


def test_voice_claim_answers():
    class R:
        def __init__(self, code, j):
            self.status_code, self._j = code, j

        def json(self):
            if isinstance(self._j, Exception):
                raise self._j
            return self._j

    class S:
        def __init__(self, r):
            self.r, self.calls = r, []

        def post(self, url, **kw):
            self.calls.append((url, kw))
            if isinstance(self.r, Exception):
                raise self.r
            return self.r
    relay, ch = "https://relay.example.workers.dev/", "456789012345678901"
    s = S(R(200, {"ok": True, "speak": True}))
    assert D.voice_claim(relay, "tok", ch, "42", session=s) is True
    url, kw = s.calls[0]
    assert url == "https://relay.example.workers.dev/discord/voice" and kw["json"] == {"channel_id": ch, "match_id": "42"}
    assert kw["headers"] == {"Authorization": "Bot tok"}
    assert D.voice_claim(relay, "tok", ch, "42", session=S(R(200, {"ok": True, "speak": False}))) is False
    assert D.voice_claim(relay, "tok", ch, "42", session=S(R(404, ValueError()))) is None                # old relay
    assert D.voice_claim(relay, "tok", ch, "42", session=S(OSError("down"))) is None
    assert D.voice_claim(relay, "tok", "777", "42", session=S(R(200, {"ok": True, "speak": False}))) is None   # not a snowflake
    assert D.voice_claim("http://plain", "tok", ch, "42", session=S(R(200, {"ok": True, "speak": False}))) is None


def test_relay_caps_reads_the_voice_flag():
    class S:
        def __init__(self, j):
            self.j = j

        def get(self, url, timeout=5):
            return types.SimpleNamespace(json=lambda: self.j)
    assert D.relay_caps("https://r", S({"discord": True, "discord_v": 5, "discord_late": 1, "discord_voice": 1}))["voice"] is True
    assert D.relay_caps("https://r", S({"discord": True, "discord_v": 5, "discord_late": 1}))["voice"] is False


def test_voice_starts_only_after_the_main_message_is_sent(tmp_path):
    pg = P.PostGame(types.SimpleNamespace(general={"discord_report": True}), str(tmp_path / "hof.json"))
    order = []

    def send(rep, auto=False):
        order.append("send:start")
        rep.report_msg = {"dup": True}
        order.append("send:done")
        return True, ""
    pg.send = send

    class Voice:
        def after_game(self, rep):
            order.append(("voice", (rep.report_msg or {}).get("dup")))
    pg.voice = Voice()
    g = SIM.simulate(seed=9, v5=True)
    pg.handle(g["eog"], live={"match": g["match"], "timeline": g["timeline"]})
    assert order == ["send:start", "send:done", ("voice", True)]


def test_send_marks_a_lost_card_de_dup(monkeypatch, tmp_path):
    g = {"discord_report": True, "discord_bot_token": "x" * 30, "party_relay": "https://r", "discord_channel_id": USER}
    pg = P.PostGame(types.SimpleNamespace(general=g), str(tmp_path / "hof.json"))
    monkeypatch.setattr(D, "configured", lambda g: True)
    monkeypatch.setattr(D, "bundle", lambda *a, **k: {})
    monkeypatch.setattr(D, "post_info", lambda g, data, players=None: (True, "duplicate", {"key": "", "message_id": ""}))
    rep = rift(8, win=True)
    assert pg.send(rep, auto=True) == (True, "")
    assert rep.report_msg.get("dup") is True


def test_ci_installs_the_voice_libraries_on_both_runners_and_the_specs_ship_them():
    import os
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    yml = open(os.path.join(root, ".github", "workflows", "build.yml"), encoding="utf-8").read()
    for job in ("windows", "mac"):
        body = yml.split(f"\n  {job}:", 1)[1].split("\n  release:", 1)[0].split("\n  mac:", 1)[0]
        steps = body.split("- name: ")
        inst = next(s for s in steps if s.startswith("Install dependencies"))
        assert "pip install -r requirements.txt" in inst, job
        assert body.index("Install dependencies") < body.index("- name: Tests") < body.index("pyinstaller --noconfirm")
    req = open(os.path.join(root, "requirements.txt"), encoding="utf-8").read()
    assert re.search(r"^discord\.py>=2\.7", req, re.M) and re.search(r"^PyNaCl>=1\.5", req, re.M) and re.search(r"^davey==0\.1\.", req, re.M)
    assert re.search(r"^pygame-ce>=2\.5", req, re.M)
    for name in ("Seamstress_win.spec", "Seamstress_mac.spec"):
        spec = open(os.path.join(root, "packaging", name), encoding="utf-8").read()
        for mod in ('"discord"', '"nacl.secret"', '"davey"', "VOICE_BINS", "libopus", "voice_lines.json", "VOICE-THIRD-PARTY.txt"):
            assert mod in spec, (name, mod)


def test_voice_peek_only_on_a_relay_that_knows_it():
    """2026-12-27：只读查语音认领。旧中转（discord_voice = 1）会把 peek 当成认领，所以不发请求、直接 None。"""
    class S:
        def __init__(self, ping, reply=None):
            self.ping, self.reply, self.posts = ping, reply, []

        def get(self, url, timeout=5):
            return types.SimpleNamespace(json=lambda: self.ping)

        def post(self, url, json=None, timeout=None, headers=None):
            self.posts.append(json)
            return types.SimpleNamespace(status_code=200, json=lambda: self.reply)
    ch = "456789012345678901"
    old = S({"discord": True, "discord_v": 5, "discord_voice": 1})
    assert D.voice_peek("https://r", "tok", ch, "42", session=old) is None and old.posts == []
    new = S({"discord": True, "discord_v": 5, "discord_voice": 2}, {"ok": True, "claimed": True})
    assert D.voice_peek("https://r", "tok", ch, "42", session=new) is True and new.posts[0]["peek"] is True
    new.reply = {"ok": True, "claimed": False}
    assert D.voice_peek("https://r", "tok", ch, "42", session=new) is False
    new.reply = {"ok": True}
    assert D.voice_peek("https://r", "tok", ch, "42", session=new) is None
    assert D.relay_caps("https://r", S({"discord": True, "discord_v": 5, "discord_voice": 2}))["voice_v"] == 2
