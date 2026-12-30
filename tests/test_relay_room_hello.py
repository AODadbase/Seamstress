"""中转 Room 的 hello 去重（2026-12-27，PR 146）：真的 relay/src/index.js 在 node 里跑（tests/relay_harness.mjs）。

同 pid + 同 sk（那台电脑的密钥，重启不变）＝断线 / 重启前的幽灵 → 踢掉旧的（4010）收下新的；sk 不同仍 dup_pid；
peers 里不带 sk；不带 sk 的旧客户端逐条和以前一样；被踢的旧连接关闭回调不广播空成员、不抛错。"""
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "relay", "src", "index.js")
HARNESS = os.path.join(ROOT, "tests", "relay_harness.mjs")
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="no node")
PA, PB = "a" * 16, "b" * 16
SK1, SK2 = "1" * 32, "2" * 32


def run(steps):
    p = subprocess.run([NODE, HARNESS, JS], input=json.dumps({"steps": steps}), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def hello(c, pid, name, cid=None, **kw):
    return {"op": "msg", "c": c, "text": json.dumps(dict(type="hello", id=cid or "id" + c, name=name, setup="s",
                                                         player="netease", version="2.5", pid=pid, proto=2, **kw))}


def conn(*cs):
    return [{"op": "connect", "c": c} for c in cs]


def peers_of(step, to):
    ms = [m for w, m in step if w == to and isinstance(m, dict) and m.get("type") == "peers"]
    return ms[-1]["peers"] if ms else None


def test_same_pid_same_key_replaces_ghost_even_after_restart():
    # A = 旧连接（幽灵），A2 = 同一台电脑重启后（新的进程 id，同一把 sk）
    out = run(conn("A", "B") + [hello("A", PA, "Ann", sk=SK1), hello("B", PB, "Bob")]
              + conn("A2") + [hello("A2", PA, "Ann", cid="idNEW", sk=SK1)])
    last = out[-1]
    assert ["close", "A"] in last                                              # 旧的被关（4010）
    assert not any(w == "A2" and m.get("type") == "hello_err" for w, m in last if isinstance(m, dict))
    pb = peers_of(last, "B")
    assert [p["id"] for p in pb] == ["idB", "idNEW"]                           # 没有空成员、没有重复的 Ann
    for step in out:
        for w, m in step:
            if isinstance(m, dict) and m.get("type") == "peers":
                assert all("sk" not in p for p in m["peers"])                  # sk 不出中转
                assert all(p.get("id") for p in m["peers"])


def test_different_key_still_dup_pid():
    out = run(conn("A", "X") + [hello("A", PA, "Ann", sk=SK1), hello("X", PA, "Ann", cid="idA", sk=SK2)])
    last = out[-1]
    assert ["X", {"type": "hello_err", "reason": "dup_pid"}] in last and ["close", "X"] in last
    assert ["close", "A"] not in last                                          # 拿得到 pid / id 也踢不掉人


def test_old_clients_without_key_unchanged():
    # 不带 sk：同 pid 同 id 也照旧 dup_pid（和改之前逐条一样）
    out = run(conn("A", "X") + [hello("A", PA, "Ann"), hello("X", PA, "Ann", cid="idA")])
    # （和 origin/main 0a33dfc 的 index.js 跑同一脚本逐条比过，完全一样）
    last = out[-1]
    assert last[:2] == [["X", {"type": "hello_err", "reason": "dup_pid"}], ["close", "X"]]
    assert [w for w, _m in last[2:]] == ["A"] and [p["id"] for p in peers_of(last, "A")] == ["idA"]
    # 旧客户端撞上新客户端的 pid（新的带 sk、旧的不带）：也只是拒绝，不踢
    out = run(conn("A", "X") + [hello("A", PA, "Ann", sk=SK1), hello("X", PA, "Ann")])
    assert ["close", "A"] not in out[-1] and ["close", "X"] in out[-1]


def test_kicked_close_callback_quiet():
    out = run(conn("A", "B") + [hello("A", PA, "Ann", sk=SK1), hello("B", PB, "Bob")]
              + conn("A2") + [hello("A2", PA, "Ann", sk=SK1), {"op": "close", "c": "A"}])
    assert out[-1] == []                                                       # 已经回收过：再关一次什么也不发
