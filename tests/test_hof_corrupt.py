"""hall_of_fame.json 读不懂时不覆盖、先改名备份（2.4.0 压测 P-HOF）。

以前：读不懂（截断、非 UTF-8、顶层不是对象……）→ 当空存档继续 → 启动时 _save() 用 78 B 的空存档把原文件覆盖，不留备份。
现在：原文件改名为 hall_of_fame.json.corrupt-<时间>（失败就复制；复制也失败就这次运行不写盘），再按空存档继续。
不变量：任何读不懂的原文件，加载并保存之后，原字节一定还在某个文件里（OVERWRITE_NOBAK = 0）。"""
from __future__ import annotations

import glob
import json
import os
import random

import pytest

from seamstress import postgame
from seamstress.postgame import HallOfFame

GOOD = {"v": 1, "games": [{"id": i, "t": 1700000000 + i} for i in range(40)],
        "players": {"me#1": {"counters": {"games": 40, "wins": 21}, "unlocked": {f"a{i}": 1700000000 for i in range(300)}}},
        "hidden": {}, "party": {}, "titles": {}, "detail": {}}
GOOD_BYTES = json.dumps(GOOD, ensure_ascii=False).encode("utf-8")

BAD = {
    "truncated": GOOD_BYTES[: len(GOOD_BYTES) // 2],
    "empty": b"",
    "not_utf8": b"\xff\xfe\x00{" + GOOD_BYTES[10:200],
    "top_list": b"[1, 2, 3]",
    "top_string": b'"hello"',
    "top_null": b"null",
    "garbage": bytes(range(256)) * 8,
    "trailing_junk": GOOD_BYTES + b"}}}",
}


def corrupt_files(path):
    return sorted(glob.glob(path + ".corrupt-*"))


@pytest.mark.parametrize("kind", list(BAD))
def test_unreadable_file_is_set_aside_not_overwritten(tmp_path, kind):
    path = str(tmp_path / "hall_of_fame.json")
    with open(path, "wb") as f:
        f.write(BAD[kind])
    h = HallOfFame(path)
    h._save()                                              # 之后照常保存：只写新文件，不碰备份
    baks = corrupt_files(path)
    assert len(baks) == 1, baks
    with open(baks[0], "rb") as f:
        assert f.read() == BAD[kind]                       # 原字节一字不差
    with open(path, encoding="utf-8") as f:
        assert isinstance(json.load(f), dict)              # 新档是合法的空记录
    assert h.data["players"] == {}


def test_readable_file_is_not_backed_up(tmp_path):
    path = str(tmp_path / "hall_of_fame.json")
    with open(path, "wb") as f:
        f.write(GOOD_BYTES)
    HallOfFame(path)._save()
    assert corrupt_files(path) == []


def test_missing_file_is_not_an_error(tmp_path):
    path = str(tmp_path / "hall_of_fame.json")
    HallOfFame(path)._save()
    assert corrupt_files(path) == [] and os.path.exists(path)


def test_two_corrupt_loads_in_the_same_second_keep_both(tmp_path, monkeypatch):
    monkeypatch.setattr(postgame.time, "strftime", lambda *a: "20261221-120000")
    path = str(tmp_path / "hall_of_fame.json")
    for body in (b"{bad one", b"{bad two"):
        with open(path, "wb") as f:
            f.write(body)
        HallOfFame(path)._save()
    baks = corrupt_files(path)
    assert [os.path.basename(b) for b in baks] == ["hall_of_fame.json.corrupt-20261221-120000",
                                                    "hall_of_fame.json.corrupt-20261221-120000-1"]
    assert [open(b, "rb").read() for b in baks] == [b"{bad one", b"{bad two"]


def test_rename_fails_then_copy(tmp_path, monkeypatch):
    path = str(tmp_path / "hall_of_fame.json")
    with open(path, "wb") as f:
        f.write(b"{bad")
    real = os.replace

    def no_rename(src, dst):
        if src == path:
            raise PermissionError("locked")
        return real(src, dst)
    monkeypatch.setattr(postgame.os, "replace", no_rename)
    h = HallOfFame(path)
    baks = corrupt_files(path)
    assert len(baks) == 1 and open(baks[0], "rb").read() == b"{bad"
    assert not h._frozen


def test_cannot_back_up_means_no_writes(tmp_path, monkeypatch):
    """改名、复制都失败：这次运行不写盘，原文件原样留着。"""
    import shutil
    path = str(tmp_path / "hall_of_fame.json")
    with open(path, "wb") as f:
        f.write(b"{bad")
    real = os.replace

    def no_rename(src, dst):                               # 只拦「把原文件挪开」；保存时的 tmp → 正式文件照常
        if src == path:
            raise PermissionError("locked")
        return real(src, dst)
    monkeypatch.setattr(postgame.os, "replace", no_rename)
    monkeypatch.setattr(shutil, "copy2", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    h = HallOfFame(path)
    assert h._frozen
    h.data["games"].append({"id": 1})
    h._save()
    assert open(path, "rb").read() == b"{bad" and corrupt_files(path) == []


def test_unopenable_file_is_left_alone(tmp_path, monkeypatch):
    """打不开（被占用 / 没权限）：内容可能是好的，不挪、不写。"""
    path = str(tmp_path / "hall_of_fame.json")
    with open(path, "wb") as f:
        f.write(GOOD_BYTES)
    import builtins
    real_open = builtins.open

    def locked(p, *a, **k):
        if p == path and "w" not in (a[0] if a else k.get("mode", "r")):
            raise PermissionError("locked by another process")
        return real_open(p, *a, **k)
    monkeypatch.setattr(builtins, "open", locked)
    h = HallOfFame(path)
    h._save()
    monkeypatch.setattr(builtins, "open", real_open)
    assert h._frozen and open(path, "rb").read() == GOOD_BYTES and corrupt_files(path) == []


def _mutate(rnd, b: bytes) -> bytes:
    k = rnd.randrange(7)
    if k == 0:
        return b[: rnd.randrange(len(b))]                                   # 截断
    if k == 1:
        i = rnd.randrange(len(b))
        return b[:i] + bytes([rnd.randrange(256)]) + b[i + 1:]              # 翻一个字节
    if k == 2:
        i = rnd.randrange(len(b))
        return b[:i] + bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 64))) + b[i:]   # 插垃圾
    if k == 3:
        return rnd.choice([b"", b"null", b"[]", b"0", b'"x"', b"true", b"\xef\xbb\xbf"]) + b[: rnd.randrange(3)]
    if k == 4:
        return b.decode("utf-8").encode("utf-16")                           # 换编码
    if k == 5:
        i, j = sorted(rnd.randrange(len(b)) for _ in range(2))
        return b[:i] + b[j:]                                                 # 删一段
    return b + b[: rnd.randrange(1, 50)]                                     # 尾巴多出东西


def test_fuzz_never_overwrites_without_backup(tmp_path):
    """2,000 份随机变异（种子 240）：读得懂的照常加载；读不懂的，原字节一定还在某个文件里。"""
    rnd = random.Random(240)
    lost = unreadable = 0
    for n in range(2000):
        d = tmp_path / f"r{n}"
        d.mkdir()
        path = str(d / "hall_of_fame.json")
        body = _mutate(rnd, GOOD_BYTES)
        with open(path, "wb") as f:
            f.write(body)
        try:
            ok = isinstance(json.loads(body.decode("utf-8")), dict)
        except Exception:
            ok = False
        h = HallOfFame(path)
        h._save()
        if not ok:
            unreadable += 1
            kept = [p for p in [path] + corrupt_files(path) if open(p, "rb").read() == body]
            lost += not kept
    assert unreadable > 1000 and lost == 0, (unreadable, lost)
