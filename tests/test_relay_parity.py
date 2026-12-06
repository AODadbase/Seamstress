"""中转 parity（P6，F.1 relay JS 行 / tests/relay_parity.md）：同一份消息脚本分别喂给 node 里的
relay/src/index.js 和 tests/mock_relay.py 的 RoomCore，逐步比较每个连接收到的消息。没有 node 时 skip
（`node --check` 也在这里）。"""
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_relay import RoomCore     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
HARNESS = os.path.join(ROOT, "tests", "relay_harness.mjs")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="no node")

PA, PB, PC = "a" * 16, "b" * 16, "c" * 16


def run_py(steps):
    t = [1700000000000]
    k = [0]

    def rand(n):
        b = bytes((k[0] + i) & 255 for i in range((n + 1) // 2))
        k[0] += len(b)
        return b.hex()[:n]
    core = RoomCore(clock=lambda: t[0], rand=rand)
    res = []
    for st in steps:
        out = []
        if st["op"] == "time":
            t[0] += st["ms"]
        elif st["op"] == "connect":
            core.connect(st["c"])
        elif st["op"] == "close":
            out += [[w, m] for w, m in core.close(st["c"])]
        else:
            for w, m in core.msg(st["c"], st["text"]):
                if w == "close":
                    out.append(["close", m])
                    out += [[w2, m2] for w2, m2 in core.close(m)]
                else:
                    out.append([w, m])
        res.append(json.loads(json.dumps(out, ensure_ascii=False)))
    return res


def run_js(steps):
    p = subprocess.run([NODE, HARNESS, JS], input=json.dumps({"steps": steps}), capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def M(c, **d):
    return {"op": "msg", "c": c, "text": json.dumps(d, ensure_ascii=False)}


def hello(c, pid, name, **kw):
    return M(c, type="hello", id="id" + c, name=name, setup="s", player="netease", version="2.0.2", pid=pid,
             tag="T" + c, level=30, proto=2, **kw)


BASE = [{"op": "connect", "c": "A"}, {"op": "connect", "c": "B"}, {"op": "connect", "c": "C"},
        hello("A", PA, "Ann", hof="hf_shears"), hello("B", PB, "Bob"), hello("C", PC, "Cat", hof="hf_shears")]

SCRIPTS = {
    "round_open_and_bets": BASE + [
        M("A", type="round_open", hint="", prev=""),
        M("B", type="round_open", hint="", prev=""),                     # 已有 cur：只回发送者
        M("A", type="bet", round="cs-000102030405", market="dmg", amount=50),
        M("B", type="bet", round="cs-000102030405", market="dmg", amount=30),
        M("B", type="bet", round="cs-000102030405", market="dmg", amount=20),   # 变小：忽略
        M("B", type="bet", round="cs-ffffffffffff", market="dmg", amount=40),   # round ≠ cur
        M("B", type="bet", round="bad", market="dmg", amount=40),               # 格式非法
        M("B", type="bet", round="cs-000102030405", market="nope", amount=40),
        M("B", type="bet", round="cs-000102030405", market="tank", amount=1000001),
        M("C", type="duel", round="cs-000102030405", title="hf_shears", amount=30, rematch=False),
        M("A", type="duel", round="cs-000102030405", title="hf_shears", amount=60, rematch=True),
        M("A", type="duel", round="cs-000102030405", title="hf_shears", amount=10),   # 变小
        M("A", type="hof_equip", hof="hf_velvet"),                              # 未锁：equip 实时
        M("A", type="bet_rebind", old="cs-000102030405", new="7302948811"),
        M("A", type="bet_rebind", old="cs-000102030405", new="7302948812"),     # cur 已不是 old：忽略
        M("C", type="lock", round="cs-000102030405"),                           # round 不匹配：忽略
        M("C", type="lock", round="7302948811"),
        M("B", type="lock", round="7302948811"),                                # 已锁：忽略
        M("B", type="bet", round="7302948811", market="dmg", amount=60),        # 已锁 → bet_err locked
        M("B", type="bet", round="7302948811", market="dmg", amount=0),         # 已锁：amount 0 不删
        M("A", type="hof_equip", hof="hf_thimble"),                             # 已锁：equip 冻结
        M("B", type="round_open", hint="7302948899", prev="7302948811"),        # prev == cur → 新 round = hint
        M("C", type="bet", round="7302948811", market="dmg", amount=0),         # 旧 round 已锁：忽略
    ],
    "late_cancel_does_not_switch": BASE + [
        M("A", type="round_open", hint="", prev=""),
        M("A", type="bet", round="cs-000102030405", market="dmg", amount=50),
        M("B", type="bet", round="cs-000102030405", market="both", amount=20),
        M("B", type="round_open", hint="", prev="cs-000102030405"),             # 新 round
        M("C", type="bet", round="cs-060708090a0b", market="dmg", amount=40),   # B：新下注
        M("A", type="bet", round="cs-000102030405", market="dmg", amount=0),    # A：迟到的取消（旧 round）
        M("B", type="bet", round="cs-000102030405", market="both", amount=0),
        M("B", type="duel", round="cs-000102030405", title="hf_shears", amount=0),   # 没有记录：忽略
        M("C", type="bet", round="cs-060708090a0b", market="dmg", amount=0),    # cur 上的取消：广播
        M("C", type="bet", round="cs-060708090a0b", market="dmg", amount=0),    # 已删：忽略
    ],
    "stale_rounds_and_hint": BASE + [
        M("A", type="round_open", hint="123", prev=""),
        M("A", type="round_open", hint="456", prev=""),
        {"op": "time", "ms": 2 * 3600 * 1000 + 1},
        M("A", type="round_open", hint="456", prev=""),                         # 未锁超 2 小时 → 新
        M("A", type="lock", round="456"),
        {"op": "time", "ms": 29 * 60 * 1000},
        M("B", type="round_open", hint="", prev=""),
        {"op": "time", "ms": 60 * 1000 + 1},
        M("B", type="round_open", hint="xyz", prev=""),                         # 已锁超 30 分钟 → 新 cs-
        M("C", type="round_open", hint="123", prev=""),
    ],
    "forward_hold_dup": BASE + [
        M("A", type="profile", pid=PA, name="Ann", games=3),
        M("B", type="bal", bal=1200, today=-50, day="2026-12-06"),
        M("B", type="bal", hidden=True),
        M("C", type="settle", round="1", digest="abc"),
        M("C", type="debrief", round="1", ach=[]),
        M("A", type="hof_sync", day="2026-12-06", holds=[{"title": "hf_shears", "pid": PA, "round": 100, "stake": 30},
                                                         {"title": "hf_bad!", "pid": PA, "round": 1, "stake": 1}]),
        M("B", type="hof_sync", day="2026-12-06", holds=[{"title": "hf_shears", "pid": PB, "round": 99, "stake": 60}]),
        M("B", type="hof_sync", day="2026-12-06", holds=[{"title": "hf_shears", "pid": PB, "round": 101, "stake": 60}]),
        M("A", type="hof_sync", day="2026-12-05", holds=[{"title": "hf_velvet", "pid": PA, "round": 5, "stake": 0}]),
        M("A", type="hof_sync", day="2026-12-04", holds=[{"title": "hf_velvet", "pid": PA, "round": 4, "stake": 0}]),
        M("A", type="round_open", hint="", prev=""),
        {"op": "connect", "c": "D"},
        hello("D", PB, "Bob2"),                                                  # 同一 pid → hello_err 并关闭
        {"op": "connect", "c": "E"},
        hello("E", "e" * 16, "Eve"),                                              # 新人：peers + 快照 + holds
        M("E", type="ping"),
        {"op": "close", "c": "A"},
        {"op": "close", "c": "B"},
        {"op": "close", "c": "C"},
        {"op": "close", "c": "E"},                                                # 房间空 → 清掉
        {"op": "connect", "c": "F"},
        hello("F", "f" * 16, "Fay"),
    ],
    "b1_hint_equals_cur_and_prev": BASE + [                                      # P7 条件 1 ②④
        M("A", type="round_open", hint="111", prev=""),
        M("A", type="lock", round="111"),
        M("A", type="round_open", hint="111", prev="111"),                      # hint == cur == prev → cs-
        M("B", type="round_open", hint="111", prev="111"),                      # 已有新 cur：只回发送者
        M("B", type="bet", round="cs-000102030405", market="dmg", amount=20),
        M("C", type="round_open", hint="111", prev="cs-000102030405"),          # hint 已在 rounds 里 → cs-
        M("A", type="round_open", hint="222", prev="cs-060708090a0b"),          # 新 gameId → 照用
        M("A", type="hof_sync", day="2026-12-06", holds=[
            {"title": "hf_shears", "pid": PA, "round": 9007199254740991, "stake": 30},
            {"title": "hf_velvet", "pid": PA, "round": 9007199254740992, "stake": 30},
            {"title": "hf_thimble", "pid": PA, "round": "99999999999999999999", "stake": 30}]),
    ],
    "old_client_and_music": [
        {"op": "connect", "c": "A"}, {"op": "connect", "c": "O"},
        hello("A", PA, "Ann"),
        M("O", type="hello", id="old", name="Old", setup="s", player="netease", version="2.0.1"),
        M("O", type="bet", round="1", market="dmg", amount=10),                  # 没有 pid：忽略
        M("O", type="bal", bal=1),
        M("O", type="round_open", hint="", prev=""),
        M("A", type="leader", id="old"),
        M("O", type="play", scene="rift", kind="song", id="1"),
        M("A", type="play", scene="rift", kind="song", id="2"),                  # 不是领队
        M("A", type="hello", id="idA", name="A" * 100, pid=PA, proto=2, level=1.0, tag=7, hof="x" * 30, wh="0" * 12),
        {"op": "msg", "c": "A", "text": "x" * 8193},
        {"op": "msg", "c": "A", "text": "[1,2]"},
        {"op": "msg", "c": "A", "text": "not json"},
    ],
}


@needs_node
def test_node_check():
    assert subprocess.run([NODE, "--check", JS]).returncode == 0


@needs_node
@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_js_and_mock_agree(name):
    steps = SCRIPTS[name]
    py, js = run_py(steps), run_js(steps)
    assert len(py) == len(js)
    for i, (a, b) in enumerate(zip(py, js)):
        assert a == b, f"step {i} {steps[i]}"


def test_mock_scripts_behave():
    """不依赖 node：关键行为直接断言 RoomCore 的输出。"""
    out = run_py(SCRIPTS["late_cancel_does_not_switch"])
    snaps = [m for step in out for _w, m in step if m.get("type") == "bet_snapshot"]
    last = snaps[-1]
    assert last["round"] == "cs-060708090a0b" and last["bets"] == {}
    # 迟到的旧 round 取消没有广播（旧 round 不是 cur）
    assert out[-5] == [] and out[-4] == [] and out[-3] == []
    rows = run_py(SCRIPTS["round_open_and_bets"])
    errs = [m for step in rows for _w, m in step if m.get("type") == "bet_err"]
    assert [e["reason"] for e in errs] == ["round", "locked"]
    dup = run_py(SCRIPTS["forward_hold_dup"])
    assert any(m == {"type": "hello_err", "reason": "dup_pid"} for step in dup for _w, m in step)
    b1 = run_py(SCRIPTS["b1_hint_equals_cur_and_prev"])
    rounds = [m["round"] for step in b1 for _w, m in step if m.get("type") == "bet_snapshot"]
    assert "111" in rounds and rounds[-1] == "222" and "cs-000102030405" in rounds and "cs-060708090a0b" in rounds
    hs = [m for step in b1 for _w, m in step if m.get("type") == "hof_sync"]
    assert [h["title"] for h in hs[-1]["holds"]] == ["hf_shears"]          # > MAX_SAFE_INTEGER 的 round 不收
