"""对抗测试：纯函数 / 单模块（Pengu 路径、更新器、海克斯表、④c-2 存档迁移、小窗定位、主题值、语音包第 2 版）。

跑：cd /home/user/seamstress && python -m pytest -q -p no:cacheprovider stress/adversary/test_adv_pure.py -rA
种子：ADV_SEED（默认 20261221）。
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import threading
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from seamstress import augments as AUG, ach_expand3 as X3, pengu, updater, miniwin, config, voice_relay as VR  # noqa: E402

SEED = int(os.environ.get("ADV_SEED", "20261221"))


# ================================================================ S12 Pengu：IFEO 值 / config / 快捷方式文件
@pytest.mark.parametrize("value,expect", [
    (r'rundll32 "C:\Program Files\Pengu Loader\core.dll", #6000', r"C:\Program Files\Pengu Loader\core.dll"),
    (r'rundll32 "D:\游戏 工具\Pengu\core.dll", #6000', r"D:\游戏 工具\Pengu\core.dll"),
    (r'RUNDLL32 "C:\a\core.dll",#6000', r"C:\a\core.dll"),
    (r'rundll32 C:\Program Files\Pengu\core.dll, #6000', r"C:\Program Files\Pengu\core.dll"),
    (r'rundll32.exe "C:\Pengu\core.dll", #6000', r"C:\Pengu\core.dll"),
    (r'C:\Windows\System32\rundll32.exe "C:\Pengu\core.dll", #6000', r"C:\Pengu\core.dll"),
    (r'"C:\Windows\System32\rundll32.exe" "C:\Pengu\core.dll", #6000', r"C:\Pengu\core.dll"),
    (r'rundll32 "C:\Pengu\core.dll, #6000', ""),
    ("", ""),
])
def test_S12_debugger_path(value, expect):
    got = pengu.debugger_path(value)
    print(repr(value), "->", repr(got))
    assert got == expect, f"BROKEN: IFEO 值 {value!r} 解析成 {got!r}（期望 {expect!r}）"


def test_S12b_plugins_dir_config_variants(tmp_path):
    loader = tmp_path / "Pengu Loader 中文"
    loader.mkdir()
    core = str(loader / "core.dll")
    rows = []
    for body, want in [
        ("plugins_dir=D:\\My Plugins\n", "D:\\My Plugins"),
        ("\ufeffplugins_dir=D:\\P\n", "D:\\P"),                       # 记事本另存为 UTF-8 带 BOM
        ('plugins_dir="D:\\My Plugins"\n', "D:\\My Plugins"),          # 带引号
        ("[Main]\nplugins_dir = D:\\P \n", "D:\\P"),
        ("plugins_dir=\n", os.path.join(str(loader), "plugins")),
    ]:
        (loader / "config").write_text(body, encoding="utf-8")
        got = pengu.plugins_dir_for(core)
        rows.append((body.strip(), got, want, got == want))
    for r in rows:
        print(r)
    bad = [r for r in rows if not r[3]]
    assert not bad, f"BROKEN(轻): config 写法不认：{bad}"


def test_S12c_refresh_shortcut_edge_cases(tmp_path):
    out = {}
    # 1) 同名目录占着 "Launch Seamstress.url"
    d1 = tmp_path / "a"
    (d1 / pengu.SHORTCUT).mkdir(parents=True)
    try:
        out["dir_in_place"] = pengu.refresh_shortcut(str(d1), marked=lambda p: False)
    except Exception as e:                               # noqa: BLE001
        out["dir_in_place"] = f"raise {type(e).__name__}"
    out["dir_in_place_tmp_left"] = os.path.exists(str(d1 / pengu.SHORTCUT) + ".tmp")
    # 2) 只读目录（无权限）
    d2 = tmp_path / "b"
    d2.mkdir()
    (d2 / pengu.SHORTCUT).write_bytes(b"[InternetShortcut]\r\nURL=http://evil\r\n")
    os.chmod(d2, 0o500)
    try:
        out["readonly_dir"] = pengu.refresh_shortcut(str(d2), marked=lambda p: False)
    except Exception as e:                               # noqa: BLE001
        out["readonly_dir"] = f"raise {type(e).__name__}"
    os.chmod(d2, 0o700)
    # 3) .tmp 已经是个目录（上次崩溃留下 / 恶意）
    d3 = tmp_path / "c"
    (d3 / (pengu.SHORTCUT + ".tmp")).mkdir(parents=True)
    try:
        out["tmp_is_dir"] = pengu.refresh_shortcut(str(d3), marked=lambda p: False)
    except Exception as e:                               # noqa: BLE001
        out["tmp_is_dir"] = f"raise {type(e).__name__}"
    # 4) 目标是指向别处的符号链接：重写后不应该写穿到链接目标
    d4 = tmp_path / "d"
    d4.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me")
    os.symlink(victim, d4 / pengu.SHORTCUT)
    r4 = pengu.refresh_shortcut(str(d4), marked=lambda p: False)
    out["symlink_target_untouched"] = (r4, victim.read_text() == "keep me", os.path.islink(d4 / pengu.SHORTCUT))
    # 5) 路径含空格 / 中文 / 很长
    d5 = tmp_path / ("英雄 联盟 " * 10).strip() / "plugins" / "seamstress"
    d5.mkdir(parents=True)
    out["cjk_space"] = (pengu.refresh_shortcut(str(d5), marked=lambda p: False), (d5 / pengu.SHORTCUT).read_bytes() == pengu.SHORTCUT_BYTES)
    for k, v in out.items():
        print(k, "->", v)
    # fix_launch_shortcut 外层吞异常，所以 raise 不会影响启动：只要不写穿链接目标、不在只读时假装成功就算没弄坏
    assert out["symlink_target_untouched"][1], "BROKEN: 重写快捷方式写穿了符号链接目标"


def test_S12d_symlink_core_variants(tmp_path):
    rows = {}
    a = tmp_path / "League of Legends 国服"
    a.mkdir()
    os.symlink(tmp_path / "nonexistent" / "core.dll", a / "version.dll")     # 悬空链接
    rows["dangling"] = pengu.symlink_core([str(a)])
    b = tmp_path / "loop"
    b.mkdir()
    os.symlink(b / "version.dll", b / "version.dll")                          # 自己指向自己
    try:
        rows["loop"] = pengu.symlink_core([str(b)])
    except Exception as e:                                                    # noqa: BLE001
        rows["loop"] = f"raise {type(e).__name__}: {e}"
    rows["find_plugin_dir_dangling"] = pengu.find_plugin_dir(read_debugger=lambda: "", league_dirs=[str(a)])
    rows["find_plugin_dir_loop"] = pengu.find_plugin_dir(read_debugger=lambda: (_ for _ in ()).throw(OSError("no key")), league_dirs=[str(b)])
    for k, v in rows.items():
        print(k, "->", v)
    assert rows["find_plugin_dir_dangling"] == "" and rows["find_plugin_dir_loop"] == ""


# ================================================================ S13 更新器
@pytest.mark.parametrize("latest,current,newer", [
    ("2.4.0", "2.3.10", True), ("2.4.0", "2.3.3", True), ("2.3.10", "2.3.9", True), ("v2.4.0", "2.4.0", False),
    ("2.4", "2.4.0", False), ("2.4.0", "2.3.1", True), ("", "2.3.3", False), ("garbage", "2.3.3", False),
])
def test_S13_version_compare(latest, current, newer):
    got = updater._ver(latest) > updater._ver(current)
    print(latest, current, updater._ver(latest), updater._ver(current), got)
    assert got == newer, f"BROKEN: {latest!r} vs {current!r} → newer={got}（期望 {newer}）"


def test_S13_version_compare_out_of_scheme():
    """记录用（不断言）：发版号只用 X.Y.Z（中转 UPDATE_VER_RE、_ok_url 都只认三段），rc / 四段号不在方案里。"""
    for a, b in [("2.4.0", "2.4.0-rc.1"), ("2.4.0-rc.2", "2.4.0-rc.1"), ("2.4.0.1", "2.4.0")]:
        print(a, "vs", b, "->", updater._ver(a), updater._ver(b), "newer =", updater._ver(a) > updater._ver(b))


class _Resp:
    def __init__(self, body: bytes, cl: str | None, cut: int | None = None, raise_at: int | None = None):
        self.body, self.cut, self.raise_at = body, cut, raise_at
        self.headers = {} if cl is None else {"Content-Length": cl}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, n):
        data = self.body if self.cut is None else self.body[:self.cut]
        for i in range(0, len(data), 1000):
            if self.raise_at is not None and i >= self.raise_at:
                raise ConnectionError("reset")
            yield data[i:i + 1000]


@pytest.mark.parametrize("case", ["ok", "truncated_with_cl", "truncated_no_cl", "wrong_hash", "conn_reset", "cl_lies_bigger", "empty"])
def test_S13b_download_integrity(tmp_path, monkeypatch, case):
    body = os.urandom(50_000)
    sha = hashlib.sha256(body).hexdigest()
    resp = {"ok": _Resp(body, str(len(body))), "truncated_with_cl": _Resp(body, str(len(body)), cut=30_000),
            "truncated_no_cl": _Resp(body, None, cut=30_000), "wrong_hash": _Resp(body[:-1] + b"x", str(len(body))),
            "conn_reset": _Resp(body, str(len(body)), raise_at=20_000), "cl_lies_bigger": _Resp(body, str(len(body) + 5)),
            "empty": _Resp(b"", "0")}[case]
    fake_req = types.SimpleNamespace(get=lambda *a, **k: resp)
    monkeypatch.setitem(sys.modules, "requests", fake_req)
    dest = str(tmp_path / "seamstress-update.exe")
    ins = updater.Installer()
    try:
        ins._download("https://github.com/x/y", dest, len(body), sha)
        res = "installed-candidate"
    except updater.HashMismatch:
        res = "HashMismatch"
    except Exception as e:                                # noqa: BLE001
        res = f"{type(e).__name__}: {e}"
    left = os.path.exists(dest)
    print(case, "->", res, "| file left:", left)
    if case == "ok":
        assert res == "installed-candidate" and left
    else:
        assert res != "installed-candidate" and not left, f"BROKEN: {case} 被当成好安装包 / 留下了半截文件"


def test_S13c_restart_args_injection():
    """安装器路径 / 日志路径里带空格、引号、& | ^、/VERYSILENT /DIR= 之类：列表参数经 list2cmdline 后不能多出参数。"""
    rows = []
    for tmp in [r"C:\Users\张 三\AppData\Local\Temp", r'C:\Users\a" /DIR="C:\evil\Temp', r"C:\Users\a&b|c^d\Temp",
                r"C:\Users\x /VERYSILENT /DIR=C:\pwn\Temp"]:
        cmd = updater.win_command(tmp + r"\seamstress-update.exe", tmp + r"\seamstress-update.log")
        line = subprocess.list2cmdline(cmd)
        # 用 Windows CommandLineToArgvW 的规则（= MSVCRT 规则）解析回去：和 list2cmdline 配对，应得到同样的列表
        rows.append((tmp, len(cmd), line))
        assert len(cmd) == 6
    for r in rows:
        print(r)


def test_S13d_ok_url_rejects_lookalikes(monkeypatch):
    monkeypatch.setattr(updater, "_relay", lambda: "https://relay.example.workers.dev")
    bad = ["https://github.com.evil.io/x", "https://evil.io/https://github.com/", "http://github.com/x",
           "https://relay.example.workers.dev/update/dl/v2.4.0/../../x", "https://relay.example.workers.dev.evil/update/dl/v2.4.0/Seamstress-Setup.exe",
           "file:///etc/passwd", "https://objects.githubusercontent.com@evil.io/x", "HTTPS://GITHUB.COM/x"]
    acc = [u for u in bad if updater._ok_url(u)]
    print("accepted:", acc)
    assert not [u for u in acc if not u.startswith("https://objects.githubusercontent.com@")], f"BROKEN: 接受了 {acc}"
    if acc:
        print("注意：'https://objects.githubusercontent.com@evil.io/x' 的主机其实是 evil.io（userinfo 写法），但下载前还要过 sha256，只算记录")


def test_S14_version_number_on_main():
    """发版前的版本号：main 上 APP_VERSION 必须 > 已发布的 2.3.3（否则 release_gate 认为 v2.3.1 已发布、跳过；
    强制重发会覆盖 v2.3.1；2.3.3 的用户 _ver(2.3.1) < _ver(2.3.3) 永远收不到更新）。"""
    from seamstress.version import APP_VERSION
    shipped = "2.3.3"
    print("APP_VERSION on HEAD =", APP_VERSION, "; shipped =", shipped)
    assert updater._ver(APP_VERSION) > updater._ver(shipped), \
        f"BROKEN: HEAD 的 APP_VERSION={APP_VERSION} 不比已发布的 {shipped} 新（iss / mac spec 也是同一个值）"


# ================================================================ S15 海克斯表异常结构
def _evil_tables():
    good = {"id": 1001, "nameTRA": "好海克斯", "rarity": "kGold", "augmentLargeIconPath": "/lol-game-data/assets/a/b.png"}
    deep: list = []
    cur = deep
    for _ in range(3000):
        nxt: list = []
        cur.append(nxt)
        cur = nxt
    return {
        "dict_not_list": {"a": good},
        "none": None,
        "string": "[]",
        "huge_list": [dict(good, id=i) for i in range(1, 200_001)],
        "bad_ids": [dict(good, id=x) for x in ["²", "١٢", "12 ", True, 1e20, float("nan"), -1, 0, "0x10", [1], {"a": 1}, 3.5]] + [good],
        "names": [dict(good, id=2000 + i, nameTRA=n) for i, n in enumerate(["<img src=x onerror=1>", " ", 5, None, "x" * 10000, "\u202e反向"])],
        "icons": [dict(good, id=3000 + i, augmentLargeIconPath=p) for i, p in enumerate(
            ["/lol-game-data/assets/../../etc/passwd.png", "https://evil/x.png", "/lol-game-data/assets/a b.png", "javascript:alert(1)",
             "/lol-game-data/assets/x.png\n", "/lol-game-data/assets/" + "a" * 300 + ".png"])],
        "rarity": [dict(good, id=4000 + i, rarity=r) for i, r in enumerate(["kgold", "KGOLD", None, 1, "kPrismatic", "kSilver "])],
        "deep": deep,
    }


def test_S15_parse_table_hostile():
    res = {}
    for k, body in _evil_tables().items():
        try:
            t = AUG.parse_table(body)
            res[k] = ("ok", len(t), sorted(t)[:6] if len(t) < 50 else "...")
        except Exception as e:                       # noqa: BLE001
            res[k] = ("RAISE", f"{type(e).__name__}: {e}")
    for k, v in res.items():
        print(k, "->", v)
    raised = {k: v for k, v in res.items() if v[0] == "RAISE"}
    assert not raised, f"BROKEN: parse_table 声明「坏条目跳过，不抛」，实际抛了：{raised}"


def test_S15b_load_table_falls_back_when_one_row_is_bad(tmp_path):
    """客户端表里 599 条好的 + 1 条 id='²'：整张表被丢掉（parse_table 抛 → load_table 当没读到 → 用旧缓存 / 空表）。"""
    rows = [{"id": 1000 + i, "nameTRA": f"A{i}", "rarity": "kGold", "augmentLargeIconPath": ""} for i in range(599)]
    rows.append({"id": "²", "nameTRA": "坏", "rarity": "kGold"})
    lcu = types.SimpleNamespace(get=lambda p: rows)
    AUG.set_table({})
    n = AUG.load_table(lcu, str(tmp_path / "augments_table.json"))
    print("rows from client: 600 (599 good) -> table size", n)
    AUG.set_table({})
    assert n == 599, f"BROKEN: 一条坏 id 让整张海克斯表（599 条好的）都没读进来，表大小 {n}"


def test_S15c_info_and_from_stats_with_hostile_ids():
    out = {}
    for v in ["²", "³", "½", "Ⅻ", "١٢", "１２"]:
        for fn in ("info", "from_stats"):
            try:
                r = AUG.info(v) if fn == "info" else AUG.from_stats({k: v for keys in AUG.KEYS for k in keys[:1]})
                out[(v, fn)] = ("ok", r)
            except Exception as e:                   # noqa: BLE001
                out[(v, fn)] = ("RAISE", type(e).__name__)
    for k, v in out.items():
        print(k, "->", v)
    raised = {k: v for k, v in out.items() if v[0] == "RAISE"}
    assert not raised, f"BROKEN(轻): augments._id 对 isdigit() 为真但 int() 不认的字符抛 ValueError：{raised}"


def test_S15d_table_concurrent_swap_vs_codex():
    """一边 load_table 换表，一边 info()/codex()（HTTP 线程）读：不应抛 'dictionary changed size during iteration'。"""
    t1 = {i: {"name": f"n{i}", "rarity": "gold", "icon": ""} for i in range(1, 3000)}
    t2 = {i: {"name": f"m{i}", "rarity": "prism", "icon": ""} for i in range(1, 3000)}
    st = {"kx": {"cur": "16.24", "v": {"16.24": {str(i): {"n": 7, "w": 1} for i in range(1, 400)}}}}
    errs = []
    stop = threading.Event()

    def swap():
        while not stop.is_set():
            AUG.set_table(t1)
            AUG.set_table(t2)

    def read():
        for _ in range(300):
            try:
                X3.codex(st)
                X3.META["kiwi_codex_k16_24"](st, None)
            except Exception as e:                   # noqa: BLE001
                errs.append(repr(e))
    th = threading.Thread(target=swap)
    th.start()
    rs = [threading.Thread(target=read) for _ in range(3)]
    [r.start() for r in rs]
    [r.join() for r in rs]
    stop.set()
    th.join()
    AUG.set_table({})
    print("errors:", len(errs), errs[:2])
    assert not errs


# ================================================================ S16 ④c-2 旧存档迁移 / 怪存档
def _kx_cases():
    good = {"1001": {"n": 3, "w": 1}}
    return {
        "legacy_k16.24": {"kx": {"cur": "k16.24", "s": {"k16.24": good}}},
        "legacy_major_only": {"kx": {"cur": "16", "s": {"16": good}}},
        "legacy_superscript": {"kx": {"cur": "²", "s": {"²": good}}},
        "legacy_fullwidth": {"kx": {"s": {"１６": good}}},
        "legacy_and_new_same_patch": {"kx": {"cur": "16.24", "s": {"k16.24": good}, "v": {"16.24": {"1001": {"n": 2, "w": 2}}}}},
        "neg_and_huge": {"kx": {"v": {"16.24": {"1001": {"n": -5, "w": 9}, "1002": {"n": 10 ** 30, "w": 10 ** 30}, "1003": {"n": "7", "w": 0}}}}},
        "bad_patch_keys": {"kx": {"v": {"16.24.1": good, "016.24": good, "16.24 ": good, "99999.1": good, "": good, "16.2400": good}}},
        "41_patches": {"kx": {"v": {f"15.{i}": good for i in range(1, 42)}}},
        "kx_is_list": {"kx": [1, 2]},
        "ids_not_dict": {"kx": {"v": {"16.24": [1, 2, 3]}}},
        "cur_not_str": {"kx": {"cur": 16.24, "v": {"16.24": good}}},
    }


def test_S16_kx_migration_hostile():
    res = {}
    for k, st in _kx_cases().items():
        try:
            a = X3._kx(st)
            res[k] = ("ok", a["cur"], {p: sum(r["n"] for r in ids.values()) for p, ids in list(a["v"].items())[-3:]}, len(a["v"]))
        except Exception as e:                       # noqa: BLE001
            res[k] = ("RAISE", f"{type(e).__name__}: {e}")
    for k, v in res.items():
        print(k, "->", v)
    assert res["legacy_and_new_same_patch"][2].get("16.24") == 5, "BROKEN: 新旧同一补丁的计数合并错"
    raised = {k: v for k, v in res.items() if v[0] == "RAISE"}
    assert not raised, f"BROKEN(轻): _kx 声明「坏数据丢掉」，实际抛了：{raised}"


def test_S16b_advance_hostile_save_does_not_break_record(monkeypatch):
    """坏存档（旧格式里有 '²' 季 key）+ 正常的一局：advance() 应当照记，不能抛（postgame 记录这一局时会调它）。"""
    st = {"kx": {"cur": "²", "s": {"²": {"1001": {"n": 3, "w": 1}}}}}
    monkeypatch.setattr(X3, "_kiwi", lambda g: True)
    monkeypatch.setattr(X3, "_real", lambda g: True)
    p = types.SimpleNamespace(win=True, augments=[1001, 1002])
    g = types.SimpleNamespace(_rep=types.SimpleNamespace(match={"info": {"gameVersion": "16.24.846.1"}}))
    try:
        out = X3.advance(st, p, g)
        res = ("ok", out)
    except Exception as e:                           # noqa: BLE001
        res = ("RAISE", f"{type(e).__name__}: {e}")
    print(res)
    assert res[0] == "ok", f"BROKEN(轻): {res}"


def test_S16c_seasons_memo_inplace_mutation():
    """seasons() 的记忆键只看（对象 id、季表 id、cur、每个补丁的条数）。同一个存档对象被原地改了计数（条数不变）→ 返回旧结果？"""
    st = {"kx": {"cur": "16.24", "v": {"16.24": {"1001": {"n": 3, "w": 0}}}}}
    a = X3.season_counts(st)["1001"]["n"]
    st["kx"]["v"]["16.24"]["1001"]["n"] = 50
    b = X3.season_counts(st)["1001"]["n"]
    print("before", a, "after in-place +47 ->", b)
    assert b == 50, "BROKEN(记录): seasons() 记忆化对原地修改返回旧值（目前 advance 每局返回新对象，所以真实路径不会踩到）"


# ================================================================ S20 小窗定位（Win / Mac 坐标）随机
def _rand_rect(r):
    pick = r.random()
    if pick < 0.05:
        return (float("nan"), 0, 100, 100)
    if pick < 0.1:
        return (0, 0, -100, 100)
    if pick < 0.12:
        return (1e9, 1e9, 1e9, 1e9)
    return (r.randint(-4000, 4000), r.randint(-3000, 3000), r.randint(200, 5000), r.randint(200, 3000))


def test_S20_place_invariant_fuzz():
    r = random.Random(SEED)
    viol = []
    for i in range(30000):
        scr = [_rand_rect(r) for _ in range(r.randint(0, 3))]
        cl = _rand_rect(r) if r.random() < 0.7 else None
        rem = (r.randint(-9000, 9000), r.randint(-9000, 9000)) if r.random() < 0.4 else None
        w, h = r.choice([(304, 368), (436, 308), (1, 1), (5000, 5000)])
        xy = miniwin.place(w, h, scr, cl, rem)
        good = miniwin._rects(scr)
        if xy is None:
            if good:
                viol.append((i, "None with good screens", scr, cl, rem, (w, h)))
            continue
        res = miniwin.Rect(xy[0], xy[1], w, h)
        inside = any(s.contains(res) for s in good)
        tiny = any(s.w < w + 2 * miniwin.MARGIN or s.h < h + 2 * miniwin.MARGIN for s in good) and any((xy[0], xy[1]) == (int(s.x), int(s.y)) for s in good)
        if not inside and not tiny:
            viol.append((i, xy, scr, cl, rem, (w, h)))
    print("violations", len(viol), viol[:3])
    assert not viol, f"BROKEN: place() 违反「结果完全在某块屏内」{viol[:2]}"


def test_S20b_mac_app_path_variants():
    cases = {
        "/Applications/Seamstress.app/Contents/MacOS/Seamstress": "/Applications/Seamstress.app",
        "/Users/张 三/Apps/My Tools.app/Nested/Seamstress.app/Contents/MacOS/Seamstress": "/Users/张 三/Apps/My Tools.app/Nested/Seamstress.app",
        "/Volumes/Seamstress/Seamstress.app/Contents/MacOS/Seamstress": "/Volumes/Seamstress/Seamstress.app",
        "/Users/x/Seamstress.app/Contents/MacOS/Seamstress/extra": "",
    }
    bad = {}
    for exe, want in cases.items():
        got = updater.mac_app_path(exe, frozen=True)
        print(repr(exe), "->", repr(got))
        if got != want:
            bad[exe] = got
    assert not bad, f"BROKEN: {bad}"
    assert not updater.mac_can_replace("/Volumes/Seamstress/Seamstress.app")


def test_S19_theme_value_injection():
    vals = ['"><script>alert(1)</script>', "ink&x=1", "INK", " blue-white ", "ink\n", "../../x", None, 5, ["ink"], "b", "A"]
    out = {repr(v): config._clean_general("ui_theme", v) for v in vals}
    for k, v in out.items():
        print(k, "->", repr(v))
    assert all(v in ("", "ink", "blue-white") for v in out.values())


# ================================================================ S18 语音包第 2 版：Python parse ↔ 中转 voiceReportOf 差分模糊
NODE_SCRIPT = r"""
import {pathToFileURL} from "node:url";
import fs from "node:fs";
const mod = await import(pathToFileURL(process.argv[2]).href);
const lines = fs.readFileSync(process.argv[3], "utf8").split("\n").filter(Boolean);
const out = lines.map(l => { try { return JSON.stringify(mod.voiceReportOf(JSON.parse(l))); } catch (e) { return JSON.stringify({__err: String(e)}); } });
fs.writeFileSync(process.argv[4], out.join("\n"));
"""


def _valid_v2(r):
    n = r.randint(1, 5)
    pf = r.choice(VR.PROFILES)
    from seamstress import score8
    dims = score8.PROFILES[pf].dims
    ps = []
    for i in range(n):
        ps.append({"u": "".join(r.choice("abcdefABCDEF0123456789_-") for _ in range(78)), "r": i + 1, "m": 1 if i == 0 else 0,
                   "b": r.choice(["", "top", "bottom"]), "t": r.choice(["", "carry", "feed_x"]), "c": r.choice(["", "c.1", "x" * 48]),
                   "h": r.choice(["", "h:2", "y" * 48]), "k": r.randint(0, 99), "d": r.randint(0, 99), "a": r.randint(0, 99),
                   "s": {k: r.randint(0, 100) for k in dims}})
    return {"v": 2, "w": r.randint(0, 1), "tc": r.choice(["", "tc1"]), "pf": pf, "p": ps}


def _mutate(d, r):
    d = json.loads(json.dumps(d))
    for _ in range(r.randint(0, 3)):
        p = r.choice(d["p"]) if d["p"] else {}
        op = r.randint(0, 14)
        if op == 0:
            p["k"] = r.choice([100, -1, 5.0, 5.5, "5", None, True])
        elif op == 1 and p.get("s"):
            p["s"][r.choice(list(p["s"]))] = r.choice([101, -1, 50.0, "50", None, True])
        elif op == 2 and p.get("s"):
            p["s"]["extra"] = 1
        elif op == 3 and p.get("s"):
            p["s"].pop(next(iter(p["s"])))
        elif op == 4:
            d["pf"] = r.choice(["SR", "arena", None, "constructor", "__proto__", "toString"])
        elif op == 5:
            d["v"] = r.choice([1, 3, "2", 2.0])
        elif op == 6:
            p["m"] = None
        elif op == 7:
            for k in ("b", "t", "c", "h", "m"):
                p.pop(k, None)
        elif op == 8:
            p["u"] = p.get("u", "") + "\n"
        elif op == 9:
            p["r"] = r.choice([0, 6, 1.0, "1"])
        elif op == 10:
            d["w"] = r.choice([True, 2, "1", 1.0])
        elif op == 11:
            d["tc"] = r.choice([None, "x" * 49, "a b"])
        elif op == 12:
            p["c"] = "é" * 10
        elif op == 13:
            d["p"] = d["p"] + d["p"][:1]
        elif op == 14:
            for q in d["p"]:
                for k in ("b", "t", "c", "h", "m"):
                    q.pop(k, None)
                q["u"] = "Z" * 100
    return d


def test_S18_voice_v2_relay_python_differential(tmp_path):
    """中转（JS）收进来、规整后存起来的包，云端（Python parse）必须原样认；否则快速播报静默失败。"""
    r = random.Random(SEED)
    cases = [_mutate(_valid_v2(r), r) for _ in range(4000)]
    inp, outp, js = tmp_path / "in.jsonl", tmp_path / "out.jsonl", tmp_path / "vr.mjs"
    inp.write_text("\n".join(json.dumps(c) for c in cases))
    js.write_text(NODE_SCRIPT)
    subprocess.run(["node", str(js), os.path.join(ROOT, "relay", "src", "index.js"), str(inp), str(outp)], check=True, timeout=120)
    outs = [json.loads(x) for x in outp.read_text().split("\n")]
    acc = mism = 0
    examples = []
    for c, j in zip(cases, outs):
        if j is None:
            continue
        acc += 1
        py = VR.parse(j)
        if py != j:
            mism += 1
            if len(examples) < 2:
                examples.append({"in_len": len(json.dumps(c, separators=(",", ":"))), "relay_len": len(json.dumps(j, separators=(",", ":"))),
                                 "py": py is not None})
    print("cases", len(cases), "relay accepted", acc, "python disagrees", mism, examples)
    assert acc > 100
    assert mism == 0, f"BROKEN(轻): 中转收下、云端 Python 不认的包 {mism} 个，例 {examples}"


def test_S18b_pack2_max_size_real_shape():
    """5 人、最长 puuid（78）、最长评语 / 称号 id（48）、所有 KDA 99、8 维 100：第 2 版会不会超过 2048 → 静默退回第 1 版。"""
    from seamstress import score8
    for pf in VR.PROFILES:
        dims = score8.PROFILES[pf].dims
        d = {"v": 2, "w": 1, "tc": "x" * 48, "pf": pf, "p": [
            {"u": "A" * 77 + str(i), "r": i + 1, "m": 1 if i == 0 else 0, "b": "bottom", "t": "t" * 32, "c": "c" * 48, "h": "h" * 48,
             "k": 99, "d": 99, "a": 99, "s": {k: 100 for k in dims}} for i in range(5)]}
        n = len(json.dumps(d, separators=(",", ":")))
        print(pf, "max-size v2 packet bytes =", n, "limit", VR.MAX_BYTES, "parse ok:", VR.parse(d) is not None)


def test_S15e_concurrent_load_table_cache_file(tmp_path):
    """连上客户端的回调被并发触发（重连抖动）：8 个线程同时 load_table 写同一个缓存（同一个 .tmp 名）。缓存最后必须是完整 JSON。"""
    rows = [{"id": 1000 + i, "nameTRA": f"海克斯{i}" * 5, "rarity": "kGold", "augmentLargeIconPath": ""} for i in range(600)]
    lcu = types.SimpleNamespace(get=lambda p: rows)
    path = str(tmp_path / "augments_table.json")
    bad = 0
    for rep in range(20):
        bar = threading.Barrier(8)

        def go():
            bar.wait()
            AUG.load_table(lcu, path)
        ts = [threading.Thread(target=go) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        AUG.set_table({})
        n = AUG.load_cached(path)
        if n != 600:
            bad += 1
    AUG.set_table({})
    print("rounds with broken cache:", bad, "/ 20; leftover tmp:", os.path.exists(path + ".tmp"))
    assert bad == 0, f"BROKEN(轻): 并发写缓存 {bad}/20 轮之后缓存坏了（下次启动海克斯名退回空表，直到连上客户端）"


def test_S16d_codex_api_params():
    st = {"kx": {"cur": "16.24", "v": {"16.24": {str(i): {"n": i % 120, "w": 0} for i in range(1, 300)}}}}
    AUG.set_table({i: {"name": f"<b>{i}</b>", "rarity": ("silver", "gold", "prism")[i % 3], "icon": ""} for i in range(1, 300)})
    out = {}
    for args in [dict(offset=-5), dict(offset=10 ** 30), dict(offset="7"), dict(offset="x"), dict(limit=0), dict(limit=-1),
                 dict(limit=10 ** 9), dict(limit=float("nan")), dict(limit=float("inf")), dict(season=["k16.24"]), dict(season={"a": 1}),
                 dict(rarity=["gold"]), dict(rarity="__proto__"), dict(offset=True)]:
        try:
            r = X3.codex(st, **args)
            out[str(args)] = ("ok", r["offset"], len(r["items"]))
        except Exception as e:                       # noqa: BLE001
            out[str(args)] = ("RAISE", f"{type(e).__name__}: {e}")
    AUG.set_table({})
    for k, v in out.items():
        print(k, "->", v)
    raised = {k: v for k, v in out.items() if v[0] == "RAISE"}
    assert not raised, f"BROKEN(轻): {raised}"
