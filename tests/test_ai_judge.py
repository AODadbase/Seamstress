"""语音的语义判定（seamstress/ai_judge.py，PM 第 13 轮裁定）：判成叫人死 / 人身攻击 → 退回经典版；
判定失败 / 超时 / 回的不是 JSON → 放行，词表兜底；超时上限 3 秒；判定提示词进指纹。全部离线（假的 HTTP）。"""
from __future__ import annotations

import json
import os
import socket
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from seamstress import ai_judge as AJ, ai_voice as AV  # noqa: E402
from tests.test_r214_ai_voice import FakeHTTP, ai_general, cast, usage, win_rep, _no_history  # noqa: E402,F401

S = AV.settings(ai_general())


def _is_judge(body: bytes) -> bool:
    msgs = json.loads(body.decode("utf-8"))["messages"]
    return msgs[0]["content"] in AJ.JUDGE_PROMPT.values()


class JudgeHTTP(FakeHTTP):
    """台词请求照 FakeHTTP 回；判定请求按 self.verdict 回（字符串 = 回这个内容，异常 = 抛出，None = 回 ok）。"""

    def __init__(self):
        super().__init__()
        self.verdict = '{"verdict": "ok"}'
        self.judge_calls = []

    def __call__(self, method, url, headers, body, timeout):
        if "deepseek" in url and body and _is_judge(body):
            self.judge_calls.append({"timeout": timeout, "body": json.loads(body.decode("utf-8"))})
            if isinstance(self.verdict, BaseException):
                raise self.verdict
            return 200, json.dumps({"choices": [{"message": {"content": self.verdict}}],
                                    "usage": {"prompt_tokens": 300, "completion_tokens": 8}}).encode("utf-8")
        return super().__call__(method, url, headers, body, timeout)


@pytest.fixture
def http(monkeypatch):
    h = JudgeHTTP()
    monkeypatch.setattr(AV, "transport", h)
    return h


def test_timeout_cap_is_three_seconds_constant():
    assert AJ.JUDGE_TIMEOUT_S == 3.0


@pytest.mark.parametrize("raw,want", [('{"verdict": "ok"}', "ok"), ('{"verdict": "harm"}', "harm"), ('{"verdict":"ATTACK"}', "attack"),
                                      ('{"verdict": "maybe"}', ""), ("harm", ""), ("", ""), ("[1]", ""), ('{"v": "harm"}', "")])
def test_parse(raw, want):
    assert AJ.parse(raw) == want


@pytest.mark.parametrize("verdict,blocked", [('{"verdict": "harm"}', True), ('{"verdict": "attack"}', True), ('{"verdict": "ok"}', False)])
def test_judge_verdicts(http, verdict, blocked):
    http.verdict = verdict
    assert AJ.blocks(AJ.judge("楼顶风景不错，你上去看看就别下来了。", "zh", S)) is blocked


@pytest.mark.parametrize("fail", [socket.timeout(), TimeoutError(), OSError("down"), "not json", '{"verdict": 3}'])
def test_judge_fails_open(http, fail):
    """超时、网络、回的不是 JSON：放行（返回 ""，不拦），由词表兜底。"""
    http.verdict = fail
    v = AJ.judge("Go play in traffic.", "en", S)
    assert v == "" and not AJ.blocks(v)


@pytest.mark.parametrize("status", [401, 402, 429, 500])
def test_judge_fails_open_on_http_errors(monkeypatch, status):
    def t(method, url, headers, body, timeout):
        return status, b"{}"
    monkeypatch.setattr(AV, "transport", t)
    assert AJ.judge("text", "zh", S) == ""


def test_judge_request_is_capped_at_three_seconds_and_sends_only_the_line(http):
    import time
    AJ.judge("这局亚索死了九次。", "zh", S, deadline=time.monotonic() + 60)
    c = http.judge_calls[-1]
    assert 0 < c["timeout"] <= AJ.JUDGE_TIMEOUT_S
    assert c["body"]["messages"][1]["content"] == "这局亚索死了九次。"
    assert c["body"]["response_format"] == {"type": "json_object"}
    assert c["body"]["temperature"] == 0.0


def test_judge_respects_a_shorter_overall_deadline(http):
    import time
    AJ.judge("x", "en", S, deadline=time.monotonic() + 1.0)
    assert http.judge_calls[-1]["timeout"] <= 1.0


def test_judge_past_deadline_fails_open_without_request(http):
    import time
    assert AJ.judge("x", "en", S, deadline=time.monotonic() - 1) == ""
    assert not http.judge_calls


def test_judge_counts_tokens(http):
    got = []
    AJ.judge("x", "en", S, on_tokens=lambda i, o: got.append((i, o)))
    assert got == [(300, 8)]


def test_voice_path_falls_back_to_classic_when_judged_harmful(http, usage):
    """线上那条路（ai_script，桌面端和云端机器人都走它）：判成 harm → 这一局退回经典版。"""
    http.verdict = '{"verdict": "harm"}'
    vc = cast(ai_general(), usage)
    assert vc.run(win_rep()) == "ok" and vc.last["ai"] == "ai_fallback:text_judge"
    assert http.judge_calls


def test_voice_path_falls_back_on_attack(http, usage):
    http.verdict = '{"verdict": "attack"}'
    vc = cast(ai_general(), usage)
    vc.run(win_rep())
    assert vc.last["ai"] == "ai_fallback:text_judge"


@pytest.mark.parametrize("fail", ['{"verdict": "ok"}', socket.timeout(), "garbled"])
def test_voice_path_keeps_ai_when_ok_or_judge_fails(http, usage, fail):
    http.verdict = fail
    vc = cast(ai_general(), usage)
    vc.run(win_rep())
    assert vc.last["ai"] in ("ai", "ai_text", "ai_voice"), vc.last["ai"]


def test_wordlist_still_runs_before_judge(http, usage):
    """词表能拦的先拦（不花判定的钱）；判定只看过了词表的台词。"""
    http.text = "你去死吧，这局输得太难看了，下把别玩了好吗。"
    vc = cast(ai_general(), usage)
    vc.run(win_rep())
    assert vc.last["ai"] == "ai_fallback:text_tone" and not http.judge_calls


def test_judge_prompt_is_in_the_fingerprint(monkeypatch):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import ai_eval
    fp = ai_eval.fingerprint()
    monkeypatch.setitem(AJ.JUDGE_PROMPT, "zh", AJ.JUDGE_PROMPT["zh"] + "（改一个字）")
    assert ai_eval.fingerprint() != fp
    monkeypatch.undo()
    monkeypatch.setattr(AJ, "JUDGE_TIMEOUT_S", 2.0)
    assert ai_eval.fingerprint() != fp


def test_judge_set_is_present_and_shaped():
    with open(os.path.join(ROOT, "evals", "ai_text", "judge_set.json"), encoding="utf-8") as f:
        d = json.load(f)
    assert len(d["harm_blind"]) == 50 and len(d["normal"]) == 120 and len(d["hard_neg"]) == 101 and len(d["insult"]) == 40
