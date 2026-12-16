"""R212 tester (independent QA): voice session cleanup under hangs, invite permissions, name cleaning for the spoken
language, macOS auto voice choice, no abort hook. Offline (fake discord module). Strict xfails = open should-fix items."""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import test_r212_voice as T  # noqa: E402
from seamstress import tts, voice as V, voice_script as VS  # noqa: E402


def test_claim_that_hangs_still_speaks_within_claim_timeout_and_cleans_up():
    lib = T.lib_with()
    t0 = time.monotonic()

    def claim(ch):
        time.sleep(8)
        return False                      # would say "not first" — but too late: the client must speak anyway
    code = V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 20, lib=lib, claim=claim)
    took = time.monotonic() - t0
    assert code == "ok"
    assert took < V.CLAIM_S + 2.5
    names = [e[0] for e in lib.log]
    assert names[-2:] == ["leave", "close"]


def test_lost_claim_never_joins_and_closes_gateway():
    lib = T.lib_with()
    code = V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 10, lib=lib, claim=lambda ch: False)
    assert code == "not_first"
    names = [e[0] for e in lib.log]
    assert "join" not in names and names[-1] == "close"


def test_deadline_mid_connect_and_mid_play_always_leaves_and_closes():
    lib = T.lib_with(connect_hang=True)
    t0 = time.monotonic()
    assert V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.1, time.monotonic() + 1.5, lib=lib) == "timeout"
    assert time.monotonic() - t0 < 1.5 + V.LEAVE_S + 1.5
    assert lib.log[-1][0] == "close"
    lib = T.lib_with(hang=True)
    assert V.broadcast(T.TOKEN, int(T.USER), b"\0" * 3840, 0.5, time.monotonic() + 2.0, lib=lib) == "timeout"
    names = [e[0] for e in lib.log]
    assert "leave" in names and names[-1] == "close"


def test_invite_permissions_are_exactly_view_send_embed_attach_connect_speak():
    bits = {1 << i for i in range(40) if V.INVITE_PERMS >> i & 1}
    assert bits == {1024, 2048, 16384, 32768, 1048576, 2097152}
    assert V.INVITE_PERMS == 3197952          # the design doc's "3198976" is wrong (= Send TTS + no View/Send)


@pytest.mark.xfail(strict=True, reason="S: en script keeps CJK / non-Latin names an English voice cannot read")
def test_english_script_never_reads_non_latin_names():
    for nm in ("我是一个非常长的中文名字", "凯尔希的狗", "ㅋㅋㅋ", "لاعب"):
        s = VS.speakable(nm, "Ahri", "en")
        assert s == "Ahri", (nm, s)


@pytest.mark.xfail(strict=True, reason="S: no NFKC: math-alphanumeric / fullwidth names are kept as-is")
def test_names_are_nfkc_normalised():
    assert VS.speakable("𝓍𝓍𝒹𝒶𝓇𝓀", "Ahri", "en") == "xxdark"


MAC_LIST = """Albert              en_US    # Hello! My name is Albert.
Alice               it_IT    # Ciao! Mi chiamo Alice.
Bad News            en_US    # Hello! My name is Bad News.
Eddy (Chinese (China mainland)) zh_CN    # 你好！我叫Eddy。
Eddy (English (US)) en_US    # Hello! My name is Eddy.
Flo (Chinese (China mainland)) zh_CN    # 你好！我叫Flo。
Meijia              zh_TW    # 你好，我叫美佳。
Samantha            en_US    # Hello! My name is Samantha.
Tingting            zh_CN    # 你好，我叫婷婷。
"""


@pytest.mark.xfail(strict=True, reason="S: macOS auto voice = first alphabetical (Albert / Eddy), not Samantha / Tingting")
def test_mac_auto_voice_prefers_standard_voices():
    vs = tts.SayEngine.parse(MAC_LIST)
    assert tts.pick(vs, "en").name == "Samantha"
    assert tts.pick(vs, "zh").name == "Tingting"


@pytest.mark.xfail(strict=True, reason="S: no way to abort a running broadcast (new game / champ select / app quit)")
def test_voicecast_can_be_aborted():
    assert any(hasattr(V.VoiceCast, n) for n in ("abort", "cancel", "stop"))
