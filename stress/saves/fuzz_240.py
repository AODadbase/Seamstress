"""损坏存档喂给 2.4.0（main）：截断 / 空文件 / 非 UTF-8 / 错类型 / 缺键 / 超大数 / 顶层错类型 / 深嵌套 / 字节翻转 / 全 NUL（断电），
每种存档文件各 N 份（固定种子），底稿 = gen_233.py 用 2.3.3 真跑出来的 new / mid / heavy 存档。

每一份：把同目录的好存档全部放好，只坏这一个文件 → 按 App.__init__ 的顺序启动（_boot.boot）→ 继续用（记一局 + 赛后发币 + 发牌 +
改一个设置）→ 读回全部 JSON → 再启动一次。断言（违反即记一条结果，按「文件 × 签名」去重）：
  CRASH            启动或继续用时抛了没被产品代码接住的异常（真 App 里 = 崩溃对话框 / 起不来）
  OVERWRITE_NOBAK  读不懂的坏文件被覆盖 / 删掉了，目录里没有任何一份和它字节相同的备份（缓存文件除外）
  LOST_NOBAK       坏文件里还读得出来的好数据（成就集合 / 对局数 / 余额 / 拥有的称号 / 好友 / 设置值）没了，且没有备份
  LOST_BAK         同上，但坏文件有备份（整份重置：好数据只能手工从备份里捞）
  NEIGHBOR         同目录别的好存档的数据少了
  STATE            继续用 / 读回 / 再启动失败（写出的文件读不回、新的一局没记上、设置没保存）
    python -I stress/saves/fuzz_240.py --n 10000 --workers 2 --seed 240
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import multiprocessing as mp
import os
import random
import re
import shutil
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _boot as B  # noqa: E402

OUT = os.environ.get("STRESS_FUZZ_OUT", os.path.join(B.TMP, "fuzz"))
TARGETS = ("hall_of_fame.json", "coins.json", "settings.json", "config.toml", "friends.json",
           "augments_table.json", "champions.json")
CACHES = set(B.CACHE_FILES)
KINDS_JSON = ("truncate", "empty", "nonutf8", "wrongtype", "missingkey", "hugenum", "toptype", "deepnest", "flip", "nul")
KINDS_TOML = ("truncate", "empty", "nonutf8", "tomlval", "tomldel", "tomldup", "flip", "nul", "hugenum")
HUGE = [10 ** 400, -(10 ** 400), 1e308, -1e308, float("inf"), float("-inf"), float("nan"), 2 ** 63, -(2 ** 63) - 1,
        2 ** 64, 10 ** 5000, 1e-320, -1]
ODD = [None, True, False, 0, -1, 1.5, "", "x", "😀", [], [1, "a"], {}, {"a": 1}, [[[]]], "9" * 50, 10 ** 30, float("nan")]


# ---------------------------------------------------------------- 底稿
def base_files():
    """{profile: {文件名: bytes}}；augments_table.json 来自 upgrade_240 带表跑出来的那份（2.4.0 自己写的）。"""
    out = {}
    for p in B.PROFILES:
        snap = B.snapshot(os.path.join(B.GOLDEN, p))
        tab = os.path.join(B.TMP, "upgrade", f"{p}-t", "augments_table.json")
        if not os.path.exists(tab):
            raise SystemExit(f"缺 {tab}：先跑 upgrade_240.py")
        with open(tab, "rb") as f:
            snap["augments_table.json"] = f.read()
        out[p] = {k: v for k, v in snap.items() if k != "commentary_history.json"}
    return out


# ---------------------------------------------------------------- 变异
def _paths(obj, path=(), out=None, depth=0):
    out = [] if out is None else out
    if depth > 12:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append(path + (k,))
            _paths(v, path + (k,), out, depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:30]):
            out.append(path + (i,))
            _paths(v, path + (i,), out, depth + 1)
    return out


def _pick_path(rng, obj, scalar=False):
    ps = _paths(obj)
    if scalar:
        ps = [p for p in ps if not isinstance(_get(obj, p), (dict, list))] or ps
    if not ps:
        return None
    # 一半挑浅层（顶层 / 第二层：最可能整份读不了），一半全树随机
    if rng.random() < 0.5:
        shallow = [p for p in ps if len(p) <= 2]
        if shallow:
            return rng.choice(shallow)
    if rng.random() < 0.3:              # 偏向"我"的成就 / 计数 / 海克斯（升级重点）
        hot = [p for p in ps if len(p) >= 3 and p[0] == "players" and p[2] in ("ach", "counters", "kx", "me", "champ_c", "hx")]
        if hot:
            return rng.choice(hot)
    return rng.choice(ps)


def _get(obj, p):
    for k in p:
        obj = obj[k]
    return obj


def _set(obj, p, v):
    _get(obj, p[:-1])[p[-1]] = v


def _del(obj, p):
    par = _get(obj, p[:-1])
    del par[p[-1]]


def _dumps_like(raw: bytes, obj) -> bytes:
    """尽量按原文件的写法写回（紧凑 / 缩进），让变异只在一处。"""
    compact = b"\n" not in raw[:200]
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else None, indent=None if compact else 2)
    return s.encode("utf-8")


def mutate(name: str, raw: bytes, rng: random.Random):
    """→ (kind, 变异后的 bytes, 变异路径或 None)"""
    is_toml = name.endswith(".toml")
    kind = rng.choice(KINDS_TOML if is_toml else KINDS_JSON)
    if kind == "truncate":
        return kind, raw[: rng.randrange(0, max(1, len(raw)))], None
    if kind == "empty":
        return kind, b"", None
    if kind == "nul":                                  # 断电：文件长度在，内容是 0（NTFS 常见）
        return kind, b"\x00" * (len(raw) if rng.random() < 0.7 else rng.randrange(1, 4096)), None
    if kind == "flip":
        b = bytearray(raw)
        for _ in range(rng.choice((1, 1, 2, 5, 40))):
            if b:
                i = rng.randrange(len(b))
                b[i] = rng.randrange(256)
        return kind, bytes(b), None
    if kind == "nonutf8":
        sub = rng.choice(("insert", "utf16", "gbk", "bom", "latin1", "cesu"))
        text = raw.decode("utf-8")
        if sub == "insert":
            i = rng.randrange(len(raw) + 1)
            return f"{kind}:{sub}", raw[:i] + rng.choice((b"\xff", b"\xfe\xff", b"\xc3", b"\xe4\xb8", b"\x80\x80", b"\xed\xa0\x80")) + raw[i:], None
        if sub == "utf16":                              # 记事本「另存为 Unicode」
            return f"{kind}:{sub}", text.encode("utf-16"), None
        if sub == "gbk":                                # 记事本 / 旧编辑器存成 ANSI（中文 Windows = GBK）
            return f"{kind}:{sub}", text.encode("gbk", "replace"), None
        if sub == "bom":                                # 记事本「UTF-8 带 BOM」
            return f"{kind}:{sub}", b"\xef\xbb\xbf" + raw, None
        if sub == "latin1":
            return f"{kind}:{sub}", text.encode("latin-1", "replace"), None
        return f"{kind}:{sub}", text.encode("utf-8", "surrogatepass").replace(b"\xe4", b"\xed\xa0\x80\xe4", 1), None
    if is_toml:
        lines = raw.decode("utf-8").splitlines(keepends=True)
        kv = [i for i, ln in enumerate(lines) if re.match(r"^\s*[A-Za-z_]+\s*=", ln)]
        i = rng.choice(kv)
        key = lines[i].split("=", 1)[0]
        if kind == "tomlval":
            v = rng.choice(('"abc"', "[1, 2]", "{a = 1}", "1e999", "99999999999999999999999", "-1", "true", '""',
                            "nan", "inf", '"\\u0000"', "[[1]]", "1979-05-27T07:32:00Z", "'''x'''"))
            lines[i] = f"{key}= {v}\n"
            return f"{kind}", "".join(lines).encode("utf-8"), None
        if kind == "tomldel":
            del lines[i]
            return kind, "".join(lines).encode("utf-8"), None
        if kind == "tomldup":
            lines.insert(i + 1, lines[i])
            return kind, "".join(lines).encode("utf-8"), None
        if kind == "hugenum":
            lines[i] = f"{key}= {rng.choice(('1' + '0' * 400, '1e308', '-1e308', '9223372036854775808', '1' * 5000))}\n"
            return kind, "".join(lines).encode("utf-8"), None
    obj = json.loads(raw)
    if kind == "toptype":
        return kind, json.dumps(rng.choice((None, [], [obj], "x", 0, 1.5, True, "{}"))).encode(), ()
    if kind == "deepnest":
        n = rng.choice((1000, 5000, 100000))
        if rng.random() < 0.5:
            return kind, (b"[" * n) + (b"]" * n), ()
        p = _pick_path(rng, obj) or ()
        if p:
            _set(obj, p, "@@NEST@@")
            s = _dumps_like(raw, obj)
            return kind, s.replace(b'"@@NEST@@"', b"[" * n + b"]" * n), p
        return kind, (b"[" * n) + (b"]" * n), ()
    if kind == "wrongtype":
        p = _pick_path(rng, obj)
        if p is None:
            return "toptype", b"[]", ()
        cur = _get(obj, p)
        choices = [v for v in ODD if type(v) is not type(cur)]
        _set(obj, p, rng.choice(choices))
        return kind, _dumps_like(raw, obj), p
    if kind == "missingkey":
        ps = [p for p in _paths(obj) if isinstance(p[-1], str)]
        if not ps:
            return "toptype", b"{}", ()
        shallow = [p for p in ps if len(p) <= 2]
        p = rng.choice(shallow if shallow and rng.random() < 0.6 else ps)
        _del(obj, p)
        return kind, _dumps_like(raw, obj), p
    if kind == "hugenum":
        p = _pick_path(rng, obj, scalar=True)
        if p is None:
            return "toptype", b"1e999", ()
        v = rng.choice(HUGE)
        if isinstance(v, int) and v > 10 ** 4000:          # 超过 int 的 4300 位上限：json.dumps 写不出来，直接拼字节
            _set(obj, p, "@@HUGE@@")
            return kind, _dumps_like(raw, obj).replace(b'"@@HUGE@@"', b"1" * 5000), p
        _set(obj, p, v)
        return kind, _dumps_like(raw, obj), p
    raise AssertionError(kind)


# ---------------------------------------------------------------- 事实（"好数据"）
def facts(name, obj):
    """{事实名: (路径前缀, 值)}；值用来比较"之后还在不在"。"""
    out = {}
    if not isinstance(obj, dict):
        return out
    if name == "hall_of_fame.json":
        pl = obj.get("players")
        if isinstance(pl, dict):
            for k, st in pl.items():
                if isinstance(st, dict) and st.get("me") is True:
                    if isinstance(st.get("ach"), dict):
                        out["ach"] = (("players", k, "ach"), frozenset(st["ach"]))
                    c = st.get("counters")
                    if isinstance(c, dict) and isinstance(c.get("games"), int) and not isinstance(c.get("games"), bool):
                        out["games"] = (("players", k, "counters", "games"), c["games"])
                    break
        if isinstance(obj.get("hidden"), dict):
            out["hidden"] = (("hidden",), frozenset(obj["hidden"]))
    elif name == "coins.json":
        if isinstance(obj.get("balance"), int) and not isinstance(obj.get("balance"), bool):
            out["balance"] = (("balance",), obj["balance"])
        f = obj.get("fame")
        if isinstance(f, dict) and isinstance(f.get("owned"), list):
            out["owned"] = (("fame", "owned"), frozenset(x for x in f["owned"] if isinstance(x, str)))
    elif name == "friends.json":
        if isinstance(obj.get("friends"), dict):
            out["friends"] = (("friends",), frozenset(obj["friends"]))
    elif name == "settings.json":
        g = obj.get("general")
        if isinstance(g, dict):
            for k in ("language", "music_volume", "player_confirmed", "onboard_v"):
                if k in g:
                    out[f"general.{k}"] = (("general", k), g[k])
    return out


def related(p, q):
    if p is None or q is None:
        return False
    n = min(len(p), len(q))
    return tuple(p[:n]) == tuple(q[:n])


def survives(fname, key, before, after_obj):
    """事实 key 在 after_obj 里还在吗（集合 ⊆、数值：余额 / 对局数不变少、设置值相等）。"""
    now = facts(fname, after_obj).get(key)
    if now is None:
        return False
    a, b = before[1], now[1]
    if isinstance(a, frozenset):
        return a <= b
    if key in ("balance", "games"):
        return isinstance(b, int) and b >= a
    if key == "general.player_confirmed":         # 设置文件里布尔会被收成 bool
        return bool(b) == bool(a)
    return b == a or (isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isclose(a, b))


def load_json(path):
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


# ---------------------------------------------------------------- 单个用例
def sig_of(exc: BaseException) -> str:
    tb = traceback.extract_tb(exc.__traceback__)
    prod = [f for f in tb if "/seamstress/" in f.filename and "/stress/" not in f.filename]
    fr = prod[-1] if prod else (tb[-1] if tb else None)
    where = f"{os.path.basename(fr.filename)}:{fr.lineno}:{fr.name}" if fr else "?"
    return f"{type(exc).__name__}@{where}"


def continue_use(parts, d, gid, clk):
    """继续用：记一局普通局 + 赛后发币 + 发牌 + 改设置。"""
    import hof_fixtures as F
    from seamstress import config
    from seamstress.postgame import GameCtx
    clk.t += 1800
    rep = F.report(gid, seed=gid % 7, party=("sona",), kills=40, t=clk.t)
    rep.ctx = GameCtx(rep)
    parts["hof"].record(rep)
    parts["hub"].after_game(rep)
    parts["hub"].tarot([1, 2, 3])
    config.save_settings(parts["cfg"], {"music_volume": 0.33})


def snap(d):
    return {n: open(os.path.join(d, n), "rb").read() for n in os.listdir(d) if os.path.isfile(os.path.join(d, n))}


def run_case(case_dir, base, target, mut, clk_t, baseline, gid):
    """→ (结果列表[(类别, 签名, 说明)], 元数据)"""
    res = []
    shutil.rmtree(case_dir, ignore_errors=True)
    os.makedirs(case_dir)
    for n, b in base.items():
        with open(os.path.join(case_dir, n), "wb") as f:
            f.write(mut if n == target else b)
    try:
        before_obj = json.loads(mut.decode("utf-8")) if target.endswith(".json") else None
    except Exception:
        before_obj = None
    parsable = isinstance(before_obj, dict)
    clk = B.Clock(clk_t)
    stage = "boot"
    booted = None
    try:
        parts = B.boot(case_dir, clk)
        stage = "after-boot"
        booted = snap(case_dir)                     # 启动刚完成时的磁盘（好数据 / 邻居检查看这一刻，不受下面"继续用"影响）
        games0 = int(((B.me_of(parts["hof"].data).get("counters") or {}).get("games", 0)) or 0)
        stage = "continue"
        continue_use(parts, case_dir, gid, clk)
        stage = "readback"
        for n in ("hall_of_fame.json", "coins.json", "settings.json"):
            o = load_json(os.path.join(case_dir, n))
            if not isinstance(o, dict):
                raise AssertionError(f"{n} 读回不是对象")
        stage = "reboot"
        p2 = B.boot(case_dir, B.Clock(clk.t + 60))
        g2 = int(((B.me_of(p2["hof"].data).get("counters") or {}).get("games", 0)) or 0)
        if g2 != games0 + 1:
            res.append(("STATE", f"{target}:games {games0}->{g2}", f"再启动后对局数 {games0} → {g2}（应 +1）"))
        if abs(float(p2["cfg"].general.get("music_volume", -1)) - 0.33) > 1e-9:
            res.append(("STATE", f"{target}:settings-not-saved", f"改的设置没保存：music_volume={p2['cfg'].general.get('music_volume')}"))
    except Exception as e:                         # noqa: BLE001
        cat = "CRASH" if stage == "boot" else "STATE"
        res.append((cat, f"{target}:{stage}:{sig_of(e)}", "".join(traceback.format_exception_only(type(e), e)).strip()[:300]))
    # ---- 备份 / 覆盖（看最后的磁盘：继续用之后坏文件也得有备份）
    final = snap(case_dir)
    new_files[:] = sorted(n for n in final if n not in base and not n.endswith(".tmp") and n != "commentary_history.json")
    for when, files in (("启动后", booted), ("继续用后", final)):
        if files is None:
            continue
        cur = files.get(target)
        backed = any(v == mut for n, v in files.items() if n != target)
        if target not in CACHES and cur != mut and not backed and not parsable and mut.strip(b"\x00 \r\n\t"):
            res.append(("OVERWRITE_NOBAK", f"{target}:overwrite", f"{when}：读不懂的坏文件被{'删掉' if cur is None else '覆盖'}，没有备份"))
            break
    if booted is None:
        return res
    backed = any(v == mut for n, v in final.items() if n != target)
    # ---- 坏文件里还读得出来的好数据（启动后那一刻）
    if parsable:
        fs = facts(target, before_obj)
        try:
            after = json.loads(booted[target].decode("utf-8"))
        except Exception:
            after = None
        for k, fv in fs.items():
            if related(fv[0], mut_path_holder[0]):
                continue
            if not survives(target, k, fv, after):
                cat = "LOST_BAK" if backed else "LOST_NOBAK"
                res.append((cat, f"{target}:{k}", f"好数据 {k} 没了（变异在 {mut_path_holder[0]}）"))
    # ---- 邻居（启动后那一刻）
    for n, fb in baseline.items():
        if n == target:
            continue
        try:
            after = json.loads(booted[n].decode("utf-8"))
        except Exception as e:
            res.append(("NEIGHBOR", f"{target}->{n}:unreadable", repr(e)[:200]))
            continue
        for k, fv in fb.items():
            if not survives(n, k, fv, after):
                res.append(("NEIGHBOR", f"{target}->{n}:{k}", f"坏 {target} 让好的 {n} 的 {k} 少了"))
    return res


mut_path_holder = [None]
new_files: list = []


# ---------------------------------------------------------------- worker
def worker(args):
    wid, jobs, seed, bases, mans = args
    sys.path.insert(0, os.path.join(B.SRC, "tests"))
    import logging
    logging.disable(logging.CRITICAL)
    case_dir = os.path.join(OUT, f"w{wid}", "case")
    # 每个底稿的"干净启动"基线（邻居检查用）
    baselines = {}
    for p, base in bases.items():
        d = os.path.join(OUT, f"w{wid}", f"clean-{p}")
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        for n, b in base.items():
            with open(os.path.join(d, n), "wb") as f:
                f.write(b)
        B.boot(d, B.Clock(mans[p] + 3600))
        baselines[p] = {}
        for n in ("hall_of_fame.json", "coins.json", "friends.json", "settings.json"):
            if n not in base:
                continue
            g, c = facts(n, json.loads(base[n])), facts(n, load_json(os.path.join(d, n)))
            fb = {}
            for k in g.keys() & c.keys():          # 基线 = golden 和干净启动之后两者里"更弱"的那个（启动本身可能还款 / 补解锁）
                a, b = g[k][1], c[k][1]
                v = (a & b) if isinstance(a, frozenset) else (min(a, b) if k in ("balance", "games") else a)
                fb[k] = (g[k][0], v)
            baselines[p][n] = fb
    out_path = os.path.join(OUT, f"results-w{wid}.jsonl")
    with open(out_path, "w", encoding="utf-8") as out:
        for target, i in jobs:
            rng = random.Random(f"{seed}:{target}:{i}")
            prof = "heavy" if i % 40 == 0 else ("mid" if i % 6 == 0 else "new")   # 2.5% 重度 / 15% 中度 / 其余新号（省 CPU）
            if target not in bases[prof]:                    # 新号没有 friends.json（没开过黑）
                prof = "mid"
            base = bases[prof]
            raw = base[target]
            try:
                kind, mut, path = mutate(target, raw, rng)
            except Exception as e:                          # 变异器自己的问题：记下来，不算产品问题
                out.write(json.dumps({"t": target, "i": i, "err": repr(e)}) + "\n")
                continue
            mut_path_holder[0] = path
            t0 = time.perf_counter()
            res = run_case(case_dir, base, target, mut, mans[prof] + 3600, baselines[prof], 8_000_000 + i)
            rec = {"t": target, "i": i, "p": prof, "k": kind, "path": [str(x) for x in path] if path else path, "new": list(new_files),
                   "n": len(mut), "ms": round((time.perf_counter() - t0) * 1000), "r": res}
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if res:                                          # 每个签名留最小的一份复现
                for cat, sig, _ in res:
                    fn = os.path.join(OUT, "repro", re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{cat}-{sig}")[:150])
                    if not os.path.exists(fn + ".bin") or os.path.getsize(fn + ".bin") > len(mut):
                        with open(fn + ".bin", "wb") as f:
                            f.write(mut)
                        with open(fn + ".json", "w", encoding="utf-8") as f:
                            json.dump({"target": target, "i": i, "profile": prof, "kind": kind,
                                       "path": [str(x) for x in path] if path else path, "seed": seed}, f, ensure_ascii=False)
    return out_path


def replay(meta_path):
    """单独重放一份复现（tests 用 STRESS_SRC 选版本：main 或 2.3.3），打印结果签名。"""
    sys.path.insert(0, os.path.join(B.SRC, "tests"))
    import logging
    logging.disable(logging.CRITICAL)
    with open(meta_path, encoding="utf-8") as f:
        m = json.load(f)
    with open(meta_path[:-5] + ".bin", "rb") as f:
        mut = f.read()
    bases = base_files()
    base = bases[m["profile"]]
    clk = json.load(open(os.path.join(B.GOLDEN, f"{m['profile']}.manifest.json")))["clock"]
    d = os.path.join(B.TMP, "replay", os.path.basename(meta_path)[:-5])
    gold = os.path.join(B.TMP, "replay", "clean-" + m["profile"])
    shutil.rmtree(gold, ignore_errors=True)
    os.makedirs(gold)
    for n, b in base.items():
        open(os.path.join(gold, n), "wb").write(b)
    B.boot(gold, B.Clock(clk + 3600))
    bl = {}
    for n in ("hall_of_fame.json", "coins.json", "friends.json", "settings.json"):
        if n in base:
            g, c = facts(n, json.loads(base[n])), facts(n, load_json(os.path.join(gold, n)))
            bl[n] = {k: (g[k][0], (g[k][1] & c[k][1]) if isinstance(g[k][1], frozenset) else
                         (min(g[k][1], c[k][1]) if k in ("balance", "games") else g[k][1])) for k in g.keys() & c.keys()}
    mut_path_holder[0] = tuple(int(x) if str(x).isdigit() and False else x for x in m["path"]) if m["path"] is not None else None
    res = run_case(d, base, m["target"], mut, clk + 3600, bl, 8_000_000 + int(m["i"]))
    print("REPLAY:" + json.dumps({"src": B.SRC, "res": res}, ensure_ascii=False))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--replay":
        return replay(sys.argv[2])
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10000, help="每种文件的变异份数")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seed", default="240")
    ap.add_argument("--targets", default=",".join(TARGETS))
    a = ap.parse_args()
    t0 = time.time()
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(os.path.join(OUT, "repro"))
    bases = base_files()
    mans = {p: json.load(open(os.path.join(B.GOLDEN, f"{p}.manifest.json")))["clock"] for p in B.PROFILES}
    jobs = [(t, i) for t in a.targets.split(",") for i in range(a.n)]
    random.Random(0).shuffle(jobs)                 # 打散：否则贵的（中度 / 重度底稿 = 偶数 i）全落到同一个进程
    chunks = [jobs[k::a.workers] for k in range(a.workers)]
    with mp.get_context("spawn").Pool(a.workers) as pool:
        paths = pool.map(worker, [(k, chunks[k], a.seed, bases, mans) for k in range(a.workers)])
    summarize(paths, a, time.time() - t0)


def summarize(paths, a, secs):
    per = collections.Counter()
    kinds = collections.Counter()
    bad = collections.defaultdict(lambda: collections.Counter())
    examples = {}
    errs = 0
    for p in paths:
        for line in open(p, encoding="utf-8"):
            r = json.loads(line)
            if "err" in r:
                errs += 1
                continue
            per[r["t"]] += 1
            kinds[(r["t"], r["k"].split(":")[0])] += 1
            for cat, sig, msg in r["r"]:
                bad[cat][sig] += 1
                examples.setdefault((cat, sig), (r, msg))
    total = sum(per.values())
    print(f"[fuzz_240] 种子 {a.seed}，共 {total} 份变异（{dict(per)}），变异器跳过 {errs}，用时 {secs:.0f}s")
    print("每种文件 × 变异类别的份数：")
    for t in a.targets.split(","):
        print(f"  {t}: " + ", ".join(f"{k}={kinds[(t, k)]}" for k in sorted({k for (tt, k) in kinds if tt == t})))
    n_bad = sum(sum(c.values()) for c in bad.values())
    print(f"违反不变量：{n_bad} 次，{sum(len(c) for c in bad.values())} 个签名")
    for cat in ("CRASH", "OVERWRITE_NOBAK", "LOST_NOBAK", "LOST_BAK", "NEIGHBOR", "STATE"):
        for sig, c in sorted(bad[cat].items(), key=lambda x: -x[1]):
            r, msg = examples[(cat, sig)]
            print(f"  {cat:15s} ×{c:<5d} {sig}\n      例：#{r['i']} {r['p']} {r['k']} path={r['path']} {r['n']}B → {msg}")
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump({"total": total, "per": per, "bad": {k: dict(v) for k, v in bad.items()}, "secs": secs}, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
